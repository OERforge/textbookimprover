"""
config -- the plug-in's settings: where TextbookImprover is, and how a book
is remediated.

Copyright 2026 Robert Szarka. This program is free software, under version 3
or any later version of the GNU General Public License: see __init__.py.
"""

import os
import threading

from calibre.gui2 import error_dialog, info_dialog, sanitize_env_vars
from calibre.utils.config import JSONConfig
from calibre_plugins.textbookimprover import TextbookImproverPlugin, talk
from qt.core import (QApplication, QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit,
                     QPushButton, Qt, QWidget, pyqtSignal)

prefs = JSONConfig("plugins/textbookimprover")
prefs.defaults.update({
    "folder": "",               # TextbookImprover's, as its own system names it; "" for $T
    "projects": "",             # where the books' projects are kept; "" for its own default
    "distribution": "",         # on Windows, WSL's distribution; "" for the default one
    "form": "copy",             # or "rebuilt"
    "strip": False,             # take out what can run in a reader
    "strip_metadata": True,     # and what a picture's file says of who made it, and where
    "sandbox": True,
    "reviewer": "",             # the name on the answers a person gives
    "keep_original": True,      # as the book's ORIGINAL_EPUB
})
FORMS = (("copy", "Keep the publisher's pages and styles, and write corrections into them"),
         ("rebuilt", "Rebuild the book in TextbookImprover's own markup and styles"))


def command():
    """What starts TextbookImprover, as the settings have it."""
    return talk.command(prefs["folder"], prefs["projects"], prefs["distribution"])


def environment():
    """Calibre's environment without what it sets for its own libraries,
    which another program would load in place of its own."""
    with sanitize_env_vars():
        return dict(os.environ)


class Settings(QWidget):
    """The settings, as Preferences and the plug-in's own menu show them."""

    checked = pyqtSignal(object)

    def __init__(self):
        QWidget.__init__(self)
        form = QFormLayout(self)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        def line(name, label, placeholder, tip):
            box = QLineEdit(prefs[name], self)
            box.setPlaceholderText(placeholder)
            box.setToolTip(tip)
            box.setAccessibleDescription(tip)
            form.addRow(label, box)
            return box
        self.distribution = None
        if talk.ON_WINDOWS:
            self.distribution = QComboBox(self)
            self.distribution.addItem("The default one", "")
            for name in talk.distributions():
                self.distribution.addItem(name, name)
            if prefs["distribution"] and self.distribution.findData(prefs["distribution"]) < 0:
                self.distribution.addItem(prefs["distribution"], prefs["distribution"])
            self.distribution.setCurrentIndex(
                max(self.distribution.findData(prefs["distribution"]), 0))
            form.addRow("&WSL distribution:", self.distribution)
        self.folder = line(
            "folder", "&TextbookImprover's folder:", "$T",
            "The folder that holds TextbookImprover's bin and lib"
            + (", as WSL names it: ~/tools/textbookimprover, say." if talk.ON_WINDOWS else ".")
            + " Left empty, it's $T, which TextbookImprover's installation page has you set.")
        self.projects = line(
            "projects", "&Books' projects:", "~/epub-projects",
            "The folder where each book's project is kept, with every answer you've given for it.")
        self.reviewer = line("reviewer", "Your &name or initials:", "",
                             "Kept beside each answer you give, with the day.")
        self.form = QComboBox(self)
        for name, said in FORMS:
            self.form.addItem(said, name)
        self.form.setCurrentIndex(max(self.form.findData(prefs["form"]), 0))
        self.form.setAccessibleDescription(
            "The Remediate EPUB button does this. The menu beside the button has both choices.")
        form.addRow("Kind of &remediation:", self.form)
        self.keep_original = self._box(
            form, "keep_original", "When replacing an EPUB, &keep the old one in the same book, as "
            "ORIGINAL_EPUB",
            "Calibre lists ORIGINAL_EPUB beside EPUB under Formats. While a book has one, "
            "Calibre's Convert books and Polish books work from it, and not from the remediated "
            "EPUB. The publisher's EPUB is in the book's project folder too.")
        self.strip = self._box(
            form, "strip", "Take &scripts and other active content out of the book",
            "A quiz or an animation that needs a script stops working.")
        self.strip_metadata = self._box(
            form, "strip_metadata", "Take private &details out of pictures, such as where a photo "
            "was taken",
            "TextbookImprover does this in every format it writes. The rights, the credit, and "
            "the picture itself stay. Turn it off to keep each picture's file as the publisher "
            "made it.")
        self.sandbox = self._box(
            form, "sandbox", "Convert in TextbookImprover's sandbo&x",
            "Turn this off only for books you trust, on a machine where the sandbox can't work.")
        self.check = QPushButton("&Check the set-up", self)
        self.check.clicked.connect(self.start_check)
        form.addRow(self.check)
        self.state = QLabel("", self)
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setWordWrap(True)
        form.addRow(self.state)
        self.checked.connect(self.say_checked)
        self.stopped = threading.Event()
        self.destroyed.connect(self.stopped.set)

    def _box(self, form, name, label, tip):
        box = QCheckBox(label, self)
        box.setChecked(prefs[name])
        box.setToolTip(tip)
        box.setAccessibleDescription(tip)
        form.addRow(box)
        return box

    def chosen(self):
        """The settings as the window has them now."""
        return {"folder": self.folder.text().strip(), "projects": self.projects.text().strip(),
                "distribution": self.distribution.currentData() if self.distribution
                else prefs["distribution"],
                "form": self.form.currentData(), "reviewer": self.reviewer.text().strip(),
                "keep_original": self.keep_original.isChecked(), "strip": self.strip.isChecked(),
                "strip_metadata": self.strip_metadata.isChecked(),
                "sandbox": self.sandbox.isChecked()}

    def save(self):
        """Keep the settings, on disk too: Calibre writes them there as the
        block ends, or as each is set by name, and never for an update()."""
        self.stopped.set()
        with prefs:
            for name, value in self.chosen().items():
                prefs[name] = value

    # -- the check ----------------------------------------------------------

    def start_check(self):
        """Ask TextbookImprover what's here, in a thread, since starting WSL
        can take a while."""
        chosen = self.chosen()
        arguments = talk.command(chosen["folder"], chosen["projects"], chosen["distribution"])
        self.check.setEnabled(False)
        self.state.setText("Looking for TextbookImprover…")
        stopped, answer, around = self.stopped, self.checked, environment()

        def ask():
            try:
                found = talk.Talk(arguments, stopped=stopped, environment=around).hold(
                    {"do": "hello"})["setup"]
            except talk.Stopped:
                return
            except (talk.Failed, KeyError) as why:
                found = str(why)
            try:
                answer.emit(found)
            except RuntimeError:
                pass            # the window was closed first
        threading.Thread(target=ask, daemon=True).start()

    def say_checked(self, found):
        self.check.setEnabled(True)
        if isinstance(found, str):
            self.state.setText("TextbookImprover wasn't found.")
            first, _, rest = found.partition("\n")
            error_dialog(self, "TextbookImprover wasn't found", talk.as_html(first), rest.strip(),
                         show=True)
            return
        said = [f"TextbookImprover {found.get('version')} is there, with Python "
                f"{found.get('python')} and Pandoc {found.get('pandoc') or '(none)'}.",
                f"Books' projects are kept in {found.get('projects')}."]
        if not found.get("epubcheck"):
            said.append("epubcheck isn't installed there. A book is remediated without it, but "
                        "its check is a shorter one.")
        newer = talk.plug_in_said(found.get("plug_in"), TextbookImproverPlugin.version)
        if newer:
            said.append(newer)
        problems = [str(one) for one in found.get("problems") or ()]
        self.state.setText("\n".join(said + problems))
        QApplication.alert(self)
        if problems:
            error_dialog(self, "TextbookImprover can't work yet",
                         "<br>".join(map(talk.as_html, problems)), "\n".join(said), show=True)
        else:
            info_dialog(self, "TextbookImprover is ready", "<br>".join(map(talk.as_html, said)),
                        show=True, show_copy_button=False)

"""
action -- what the plug-in adds to Calibre's window: a button that has
TextbookImprover remediate the selected books, each as one of Calibre's
jobs, and what's asked of the person when a job is done.

The library isn't touched until the person says so. A job works on a copy
of the book's EPUB, and what it gives back is put into the library only
then, the EPUB as it was kept as the book's ORIGINAL_EPUB.

Copyright 2026 Robert Szarka. This program is free software, under version 3
or any later version of the GNU General Public License: see __init__.py.
"""

import hashlib
import os
import shutil

from calibre.gui2 import Dispatcher, error_dialog, info_dialog, question_dialog
from calibre.gui2.actions import InterfaceAction
from calibre.gui2.threaded_jobs import ThreadedJob
from calibre.ptempfile import PersistentTemporaryDirectory
from calibre_plugins.textbookimprover import book, talk
from calibre_plugins.textbookimprover.config import command, environment, prefs
from calibre_plugins.textbookimprover.done import DECIDE, PUT, Done, Questions
from calibre_plugins.textbookimprover.review import Review
from qt.core import QModelIndex, QToolButton

# How far along each step begins, for the job's progress: rough, since what
# takes the time is the conversion, whose length is the book's.
STEPS = (("Unpacking", 0.1), ("Going on", 0.15), ("Checking", 0.2), ("Remediating", 0.4))


def digest_of(path):
    found = hashlib.sha256()
    with open(path, "rb") as fh:
        for piece in iter(lambda: fh.read(2 ** 20), b""):
            found.update(piece)
    return found.hexdigest()


def work(arguments, around, request, epub, made, log=None, abort=None, notifications=None):
    """The job, in a thread of Calibre's: the talk with TextbookImprover."""
    def heard(event, text):
        log(("\n" if event == "step" else "") + text)
        if event == "step":
            begins = next((at for start, at in STEPS if text.startswith(start)), None)
            if begins is not None:
                notifications.put((begins, text))
    notifications.put((0.02, "Starting TextbookImprover"))
    held = talk.Talk(arguments, heard, abort, around)
    try:
        return held.hold(request, epub, made), held.lines
    except talk.Stopped:
        return None             # by the person, and Calibre asks nothing more of the job


class RemediateAction(InterfaceAction):
    name = "TextbookImprover"
    # With a key of its own, free in Calibre 6.0 and in 9.21: Tab never comes
    # to Calibre's toolbar. Preferences > Shortcuts changes it.
    action_spec = ("Remediate EPUB", None,
                   "Make the selected books' EPUBs more accessible with TextbookImprover",
                   "Alt+Shift+R")
    popup_type = QToolButton.ToolButtonPopupMode.MenuButtonPopup
    action_add_menu = True
    action_type = "current"
    dont_add_to = frozenset(["toolbar-device", "context-menu-device", "menubar-device"])

    def genesis(self):
        self.qaction.setIcon(get_icons("images/icon.png", self.name))    # noqa: F821
        self.qaction.triggered.connect(lambda *_checked: self.remediate())
        menu = self.qaction.menu()
        self.create_menu_action(
            menu, "textbookimprover-copy", "Remediate and &keep the publisher's styles",
            description="Write corrections into the publisher's own pages",
            triggered=lambda *_checked: self.remediate("copy"))
        self.create_menu_action(
            menu, "textbookimprover-rebuilt", "Remediate and &use TextbookImprover's styles",
            description="Rebuild the book's pages in TextbookImprover's own markup",
            triggered=lambda *_checked: self.remediate("rebuilt"))
        menu.addSeparator()
        self.create_menu_action(
            menu, "textbookimprover-settings", "&Settings…",
            triggered=lambda *_checked: self.interface_action_base_plugin.do_user_config(
                parent=self.gui))

        self.questions = Questions(self.gui)

    def shutting_down(self):
        self.questions.end()

    def location_selected(self, loc):
        self.qaction.setEnabled(loc == "library")

    # -- starting -----------------------------------------------------------

    def remediate(self, form=None):
        """A job for each selected book that has an EPUB."""
        if self.gui.current_view() is not self.gui.library_view:
            return
        ids = [self.gui.library_view.model().id(row) for row in
               self.gui.library_view.selectionModel().selectedRows()]
        if not ids:
            error_dialog(self.gui, "No book is selected", "Select a book, or several, first.",
                         show=True)
            return
        db = self.gui.current_db.new_api
        with_epub = [book_id for book_id in ids if db.has_format(book_id, "EPUB")]
        without = [db.field_for("title", book_id) for book_id in ids if book_id not in with_epub]
        if not with_epub:
            error_dialog(self.gui, "No EPUB",
                         "The selected book has no EPUB." if len(ids) == 1 else
                         "None of the selected books has an EPUB.", show=True)
            return
        if without and not question_dialog(
                self.gui, "Some have no EPUB",
                f"{book.counted(len(without), 'selected book has', 'selected books have')} no "
                f"EPUB. Remediate the other{'s' if len(with_epub) > 1 else ''}?",
                "\n".join(without)):
            return
        if len(with_epub) > 10 and not question_dialog(
                self.gui, "Many books", f"Remediate {len(with_epub)} books? They're done one after "
                "another, and each asks what to do with it when it's done."):
            return
        for book_id in with_epub:
            folder = PersistentTemporaryDirectory("-textbookimprover")
            epub = os.path.join(folder, "book.epub")
            with open(epub, "wb") as fh:
                db.copy_format_to(book_id, "EPUB", fh)
            self.start({"id": book_id, "library": db.library_id, "epub": epub, "folder": folder,
                        "title": db.field_for("title", book_id) or "", "digest": digest_of(epub),
                        "form": form or prefs["form"]})

    def start(self, one, answers=None):
        """Put a book's job on Calibre's list: the first, or the next with a
        person's answers."""
        request = {"do": "remediate", "title": one["title"][:1000], "form": one["form"],
                   "active_content": "strip" if prefs["strip"] else "allow",
                   "metadata": "strip" if prefs["strip_metadata"] else "keep",
                   "sandbox": bool(prefs["sandbox"]), "by": prefs["reviewer"][:200]}
        if answers:
            request["answers"] = answers
        made = os.path.join(one["folder"], "remediated.epub")
        job = ThreadedJob("textbookimprover", f"Remediate {one['title']}", work,
                          (command(), environment(), request, one["epub"], made), {},
                          Dispatcher(self.done), max_concurrent_count=1, killable=True)
        job.remediated = dict(one, made=made, answers=answers)
        self.gui.job_manager.run_threaded_job(job)
        self.gui.status_bar.show_message(f"Remediating {one['title']}", 3000)

    # -- when it's done -----------------------------------------------------

    def done(self, job):
        one = job.remediated
        if getattr(job, "killed", False) or not job.failed and job.result is None:
            self.forget(one)
            return
        if job.failed:
            self.forget(one)
            if not isinstance(job.exception, talk.Failed):
                self.gui.job_exception(job, dialog_title="The book wasn't remediated")
                return
            first, _, rest = str(job.exception).partition("\n")
            error_dialog(self.gui, "The book wasn't remediated",
                         f"<b>{talk.as_html(one['title'])}</b><p>{talk.as_html(first)}",
                         rest.strip(), show=True)
            return
        said, lines = job.result
        one["asked"] = said.get("asked") or {}
        one["report"] = book.report(one["title"], said, lines)
        left = book.left(one["asked"])
        one["said"] = [
            f"TextbookImprover has made a remediated EPUB of {one['title']}.", book.summary(said),
            f"It leaves {left} for you to decide." if left else ""]
        self.ask(one)

    def ask(self, one):
        """What came of the book, and what the person wants done with it."""
        def window():
            # The setting is read here and not again in put_in_library, which
            # then does with the old EPUB what this window says it will, even
            # if someone changes the setting while the window is open.
            one["keep"] = bool(prefs["keep_original"])
            api, said = self.gui.current_db.new_api, list(one["said"])
            if api.library_id == one["library"] and api.has_id(one["id"]):
                said.append(book.replacing(api.has_format(one["id"], "EPUB"),
                                           api.has_format(one["id"], "ORIGINAL_EPUB"),
                                           one["keep"]))
            return Done(one["title"], said, one["report"], bool(book.left(one["asked"])), self.gui)
        self.questions.ask(
            window,
            lambda answer: {DECIDE: self.review, PUT: self.put_in_library}.get(
                answer, self.leave)(one))

    def leave(self, one):
        self.gui.status_bar.show_message(
            f"The EPUB of {one['title']} in the library hasn't changed.", 5000)
        self.forget(one)

    def forget(self, one):
        shutil.rmtree(one["folder"], ignore_errors=True)

    def review(self, one):
        """Ask the person what the book leaves to decide, and remediate it
        again with what they answer."""
        window = Review(one["title"], one["asked"], one["epub"], self.gui)
        if window.exec() == window.DialogCode.Accepted:
            self.start(one, window.answers())
        else:
            self.ask(one)           # back to where the person came from

    def put_in_library(self, one):
        """The remediated EPUB in the library, in place of the one it was made
        from, which is kept as the book's ORIGINAL_EPUB unless it has one."""
        db = self.gui.current_db
        api = db.new_api
        if api.library_id != one["library"] or not api.has_id(one["id"]):
            self.save_elsewhere(one, "The library it came from isn't the one that's open, or no "
                                     "longer has the book.")
            return
        now = os.path.join(one["folder"], "now.epub")
        has = api.has_format(one["id"], "EPUB")
        if has:
            with open(now, "wb") as fh:
                api.copy_format_to(one["id"], "EPUB", fh)
        if has and digest_of(now) != one["digest"] and not question_dialog(
                self.gui, "The EPUB has changed", f"<b>{talk.as_html(one['title'])}</b>'s EPUB has "
                "changed in the library since this was made from it. Replace it all the same?",
                default_yes=False):
            self.save_elsewhere(one, "")
            return
        kept = ""
        if has and one["keep"]:
            if api.has_format(one["id"], "ORIGINAL_EPUB"):
                kept = " The book's ORIGINAL_EPUB hasn't changed."
            else:
                db.save_original_format(one["id"], "EPUB", notify=False)
                kept = " The old EPUB is now the book's ORIGINAL_EPUB."
        with open(one["made"], "rb") as fh:
            db.add_format(one["id"], "EPUB", fh, index_is_id=True)
        self.forget(one)
        view = self.gui.library_view
        view.model().refresh_ids((one["id"],))
        if view.currentIndex().isValid():
            view.model().current_changed(view.currentIndex(), QModelIndex())
        self.gui.tags_view.recount()
        self.gui.status_bar.show_message(
            f"The remediated EPUB of {one['title']} is in the library.{kept}", 8000)

    def save_elsewhere(self, one, why):
        """The remediated EPUB, where the library can't take it."""
        from calibre.gui2 import choose_save_file
        path = choose_save_file(self.gui, "textbookimprover-save", "Save the remediated EPUB",
                                filters=[("EPUB", ["epub"])], all_files=False,
                                initial_filename="remediated.epub")
        if path:
            shutil.copyfile(one["made"], path)
            info_dialog(self.gui, "Saved", talk.as_html(f"{why} The remediated EPUB is {path}."
                                                        .strip()), show=True)
        self.forget(one)

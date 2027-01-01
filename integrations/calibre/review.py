"""
review -- the window where a person answers what a book leaves to decide:
what its pictures show, which cells of its tables are headers, and what to
call its links. A list of them on one side, and the one chosen on the other,
so that all of it can be done from the keyboard and read by a screen reader.

What's shown is the book's own text, so it's shown as plain text wherever Qt
would otherwise look in it for markup.

Copyright 2026 Robert Szarka. This program is free software, under version 3
or any later version of the GNU General Public License: see __init__.py.
"""

from calibre.gui2 import question_dialog
from calibre.gui2.widgets2 import Dialog
from calibre_plugins.textbookimprover import book
from qt.core import (QAbstractItemView, QCheckBox, QColor, QComboBox, QDialogButtonBox,
                     QFormLayout, QImage, QLabel, QLineEdit, QListWidget, QPainter, QPixmap,
                     QPlainTextEdit, QPushButton, QScrollArea, QSize, QSplitter, Qt,
                     QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
                     pyqtSignal)

PREVIEW = QSize(560, 260)


def plain(parent):
    """A label that shows what it's given and nothing more, whose text a
    person can select and copy. Tab passes it by, so what it says is told
    with the first thing to fill in too (tell)."""
    label = QLabel("", parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                  | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    return label


def tell(widget, *said):
    """Have a screen reader say this of a widget after its name."""
    widget.setAccessibleDescription(" ".join(filter(None, said)))


class Kind(QWidget):
    """One kind of thing to decide: its list, and the one chosen."""

    changed = pyqtSignal()

    def __init__(self, entries, titles, parent=None):
        QWidget.__init__(self, parent)
        self.entries, self.answers = entries, [None] * len(entries)
        self.titles = titles
        self.showing = False
        layout = QVBoxLayout(self)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        layout.addWidget(self.splitter)
        self.list = QListWidget(self)
        self.list.setAccessibleName(self.LIST)
        self.list.setUniformItemSizes(True)
        self.list.addItems([self.named(n) for n in range(len(entries))])
        self.splitter.addWidget(self.list)
        area = QScrollArea(self)
        area.setWidgetResizable(True)
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        side = QWidget(area)
        beside = QVBoxLayout(side)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        beside.addLayout(self.form)
        beside.addStretch(1)            # what's left over is below, not between the rows
        self.build()
        area.setWidget(side)
        self.splitter.addWidget(area)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        for widget in self.below():
            layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignLeft)
        self.list.currentRowChanged.connect(self.show_row)
        self.list.setCurrentRow(0)

    def below(self):
        """What goes under the list, for all of it."""
        return []

    def named(self, n):
        """What the list calls an entry: a number, its name, and, in words, not
        a color or a mark, whether it's decided."""
        name = " ".join(self.name_of(self.entries[n]).split())
        return f"{n + 1}. {name[:80]}" + (" (decided)" if self.answers[n] is not None else "")

    def pages(self, names):
        """The pages something is on, by the book's titles for them."""
        said = [self.titles.get(name) or name for name in names[:4]]
        more = len(names) - len(said)
        return ", ".join(said) + (f", and {more} more" if more else "")

    def show_row(self, n):
        if 0 <= n < len(self.entries):
            self.showing = True
            self.show_entry(self.entries[n], self.answers[n])
            self.showing = False

    def edited(self, *_whatever):
        """What the person did to the entry shown, kept."""
        n = self.list.currentRow()
        if not self.showing and n >= 0:
            self.answers[n] = self.answer_of(self.entries[n])
            self.list.item(n).setText(self.named(n))
            self.changed.emit()

    def decided(self):
        return [answer for answer in self.answers if answer is not None]

    def undecided_from(self, start):
        """The first entry with no answer from one on, or None."""
        return next((n for n in range(start, len(self.entries)) if self.answers[n] is None), None)

    def go_to(self, n):
        """Show an entry, and put the person where it's answered."""
        self.list.setCurrentRow(n)
        self.first.setFocus(Qt.FocusReason.OtherFocusReason)


class PictureKind(Kind):
    """Pictures with no description, or one that says nothing of them."""

    LIST, TITLE = "Pictures to describe", "&Pictures"

    def __init__(self, entries, titles, pictures, parent=None):
        self.pictures = pictures
        Kind.__init__(self, entries, titles, parent)

    def name_of(self, one):
        return one["file"].rsplit("/", 1)[-1] or one["file"] or "in the page itself"

    def build(self):
        self.picture = QLabel(self)
        self.picture.setMinimumSize(QSize(200, 120))
        self.picture.setTextFormat(Qt.TextFormat.PlainText)
        self.form.addRow(self.picture)
        self.where = plain(self)
        self.form.addRow("Where it is:", self.where)
        self.now = plain(self)
        self.form.addRow("What's asked:", self.now)
        self.text = self.first = QPlainTextEdit(self)
        self.text.setTabChangesFocus(True)
        self.text.setMaximumHeight(80)
        self.text.textChanged.connect(self.edited)
        self.form.addRow("&Description:", self.text)
        self.decorative = QCheckBox("It's decorati&ve: it says nothing a reader needs", self)
        self.decorative.toggled.connect(self.edited)
        self.form.addRow(self.decorative)
        self.keep = QCheckBox("What it says &now is right", self)
        self.keep.toggled.connect(self.edited)
        self.form.addRow(self.keep)

    def show_entry(self, one, answer):
        self.show_picture(one)
        what = book.called(one)
        around = " ".join(filter(None, (one["before"], f"[the {what}]", one["after"])))
        caption = f"\nIts caption: {one['caption']}" if one["caption"] else ""
        self.where.setText(f"{self.pages(one['pages'])}: {around}{caption}")
        said = f"It says now: {one['alt']}\n({one['why']})" if one["alt"] else \
            "It has no description." if not one.get("cover") else \
            "It's the cover, which is called by the book's title unless you describe it."
        self.now.setText(said)
        tell(self.text, said, self.where.text())
        self.text.setPlaceholderText(
            "What the sound is, in a sentence or two" if what == "sound" else
            f"What the {what} shows a reader here, in a sentence or two")
        self.decorative.setVisible(what == "picture")
        alt = (answer or {}).get("alt")
        self.text.setPlainText("" if alt in (None, book.DECORATIVE) else alt)
        self.decorative.setChecked(alt == book.DECORATIVE)
        self.keep.setVisible(bool(one["alt"]))
        self.keep.setChecked(alt == "")
        self.enable()

    def show_picture(self, one):
        data = self.pictures.shown(one) if book.called(one) == "picture" else None
        kind = book.raster(data or b"")
        image = QImage.fromData(data, kind) if kind else QImage()
        if image.isNull():
            self.picture.setText(book.unseen(one, bool(data)))
            self.picture.setAccessibleName("")
            return
        ratio = self.devicePixelRatioF()
        size = QSize(round(PREVIEW.width() * ratio), round(PREVIEW.height() * ratio))
        if image.width() > size.width() or image.height() > size.height():
            image = image.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        # On white: a drawing in black on nothing is lost on a dark window.
        shown = QPixmap(image.size())
        shown.fill(QColor("white"))
        painter = QPainter(shown)
        painter.drawImage(0, 0, image)
        painter.end()
        shown.setDevicePixelRatio(ratio)
        self.picture.setPixmap(shown)
        self.picture.setAccessibleName(f"The picture {self.name_of(one)}")

    def enable(self):
        """A picture is described, or decorative, or right as it is."""
        text = bool(self.text.toPlainText().strip())
        self.text.setEnabled(not self.decorative.isChecked() and not self.keep.isChecked())
        self.decorative.setEnabled(not text and not self.keep.isChecked())
        self.keep.setEnabled(not text and not self.decorative.isChecked())

    def edited(self, *_whatever):
        if not self.showing:
            self.enable()
        Kind.edited(self)

    def answer_of(self, one):
        text = " ".join(self.text.toPlainText().split())
        alt = text or (book.DECORATIVE if self.decorative.isChecked() else
                       "" if self.keep.isChecked() else None)
        return None if alt is None else {"key": one["key"], "alt": alt}


class TableKind(Kind):
    """Tables whose headers are a guess, or that have no description."""

    LIST, TITLE = "Tables to decide about", "&Tables"

    def name_of(self, one):
        first = next((cell for row in one["rows"] for cell in row if cell), "")
        return one["label"] or first or "a table"

    def build(self):
        self.table = QTableWidget(self)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAccessibleName("The table's first rows")
        self.table.setTabKeyNavigation(False)
        self.table.setFixedHeight(250)
        self.table.horizontalHeader().setVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.form.addRow(self.table)
        self.where = plain(self)
        self.form.addRow("Where it is:", self.where)
        self.headers = self.first = QComboBox(self)
        for value, said in book.HEADERS:
            self.headers.addItem(said, value)
        self.headers.currentIndexChanged.connect(self.edited)
        self.form.addRow("Its &headers:", self.headers)
        self.guess = plain(self)
        self.form.addRow("", self.guess)
        self.caption = QLineEdit(self)
        self.caption.setPlaceholderText("What the table shows, in a line, as a caption says it")
        self.caption.textEdited.connect(self.edited)
        self.form.addRow("&Description:", self.caption)

    def below(self):
        guessed = sum(one["by"] == "guess" for one in self.entries)
        self.every = QPushButton(f"&Accept TextbookImprover's guess for every table ({guessed})",
                                 self)
        self.every.setToolTip("The headers of each table you haven't decided about are what it "
                              "guesses they are")
        self.every.setEnabled(bool(guessed))
        self.every.clicked.connect(self.accept_every)
        return [self.every]

    def show_entry(self, one, answer):
        rows, answer = one["rows"], answer or {}
        self.table.clear()
        self.table.setRowCount(len(rows))
        self.table.setColumnCount(max((len(row) for row in rows), default=0))
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(cell))
        self.table.resizeColumnsToContents()
        size = f", {one['size'][0]} rows by {one['size'][1]} columns" if one["size"] else ""
        self.where.setText(self.pages([one["page"]]) + size + (
            f"\nIts caption: {one['label']}" if one["label"] else ""))
        said = dict(book.HEADERS).get(one["headers"], "")
        said = said[:1].lower() + said[1:]
        self.guess.setText(
            f"The page marks them itself: {said}. Choose another only where it's wrong."
            if one["by"] == "page"
            else f"TextbookImprover's guess: {said}. Why: {one['why']}."
            if one["headers"] else f"TextbookImprover makes no guess. {one['why']}".strip()
            if one["key"] else "Only its description is asked for.")
        tell(self.headers, self.guess.text(), self.where.text())
        self.headers.setEnabled(bool(one["key"]))
        self.headers.setCurrentIndex(max(self.headers.findData(answer.get("headers", "")), 0))
        self.caption.setEnabled(bool(one["caption_key"]))
        self.caption.setText(answer.get("caption", ""))

    def answer_of(self, one):
        answer = {"key": one["key"], "caption_key": one["caption_key"]}
        if one["key"] and self.headers.currentData():
            answer["headers"] = self.headers.currentData()
        caption = " ".join(self.caption.text().split())
        if one["caption_key"] and caption:
            answer["caption"] = caption
        return answer if "headers" in answer or "caption" in answer else None

    def accept_every(self):
        for n, one in enumerate(self.entries):
            if one["by"] == "guess" and not (self.answers[n] or {}).get("headers"):
                self.answers[n] = dict(self.answers[n] or {
                    "key": one["key"], "caption_key": one["caption_key"]},
                    headers=one["headers"])
                self.list.item(n).setText(self.named(n))
        self.show_row(self.list.currentRow())
        self.changed.emit()


class LinkKind(Kind):
    """Links whose text is their own address."""

    LIST, TITLE = "Links to name", "&Links"

    def name_of(self, one):
        return one["url"]

    def build(self):
        self.where = plain(self)
        self.form.addRow("Where it is:", self.where)
        self.address = QLineEdit(self)
        self.address.setReadOnly(True)
        self.form.addRow("&Address:", self.address)
        self.text = self.first = QLineEdit(self)
        self.text.setPlaceholderText("What the link leads to")
        self.text.textEdited.connect(self.edited)
        self.form.addRow("&Words to show instead:", self.text)
        self.keep = QCheckBox("Leave the address as it &is", self)
        self.keep.toggled.connect(self.edited)
        self.form.addRow(self.keep)

    def show_entry(self, one, answer):
        self.where.setText(f"{self.pages(one['pages'])}: {one['context']} [the link]")
        self.address.setText(one["url"])
        self.address.setCursorPosition(0)
        tell(self.text, self.where.text(), one["url"])
        text = (answer or {}).get("replacement", "")
        self.text.setText(text)
        self.keep.setChecked(answer is not None and not text)
        self.text.setEnabled(not self.keep.isChecked())

    def edited(self, *_whatever):
        if not self.showing:
            self.text.setEnabled(not self.keep.isChecked())
            self.keep.setEnabled(not self.text.text().strip())
        Kind.edited(self)

    def answer_of(self, one):
        text = " ".join(self.text.text().split())
        if not text and not self.keep.isChecked():
            return None
        return {"url": one["url"], "replacement": text}


class Review(Dialog):
    """What one book leaves to decide. answers() is what was decided, once
    the window is accepted."""

    def __init__(self, title, asked, epub, parent=None):
        self.title, self.asked, self.pictures = title, asked, book.Pictures(epub)
        self.kinds = {}
        Dialog.__init__(self, "What the book leaves to decide", "textbookimprover-review", parent)

    def sizeHint(self):
        return QSize(980, 700)

    def setup_ui(self):
        layout = QVBoxLayout(self)
        heading = plain(self)
        heading.setText(
            f"{self.title}\nDecide as many as you like: the rest are left as they are, and asked "
            "about again the next time.")
        layout.addWidget(heading)
        self.tabs = QTabWidget(self)
        layout.addWidget(self.tabs, 1)
        titles = self.asked.get("titles") or {}
        for name, make in (
                ("pictures", lambda entries: PictureKind(entries, titles, self.pictures, self)),
                ("tables", lambda entries: TableKind(entries, titles, self)),
                ("links", lambda entries: LinkKind(entries, titles, self))):
            entries = self.asked.get(name)
            if entries:
                kind = self.kinds[name] = make(entries)
                kind.changed.connect(self.count)
                self.tabs.addTab(kind, f"{kind.TITLE} ({len(entries)})")
        self.state = plain(self)
        layout.addWidget(self.state)
        layout.addWidget(self.bb)
        self.bb.setStandardButtons(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        self.ok = self.bb.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("&Remediate with these answers")
        self.further = self.bb.addButton("Next &undecided",
                                         QDialogButtonBox.ButtonRole.ActionRole)
        self.further.setShortcut("Ctrl+Return")
        self.further.setToolTip("Go to the next one with no answer (Ctrl+Enter)")
        self.further.clicked.connect(self.next_undecided)
        # Enter in a line of text is the end of the line, not of the work.
        for button in self.bb.buttons():
            button.setAutoDefault(False)
            button.setDefault(False)
        self.count()
        if self.kinds:
            self.tabs.currentWidget().list.setFocus(Qt.FocusReason.OtherFocusReason)

    def count(self):
        decided = sum(len(kind.decided()) for kind in self.kinds.values())
        self.state.setText(f"{decided} of {sum(len(k.entries) for k in self.kinds.values())} "
                           "decided.")
        tell(self.ok, self.state.text())
        tell(self.further, self.state.text())
        self.ok.setEnabled(decided > 0)

    def next_undecided(self):
        """The next with no answer: after the one shown, and then in the
        other tabs, and then from this one's first."""
        now, count = self.tabs.currentIndex(), self.tabs.count()
        shown = self.tabs.widget(now)
        for kind, start in [(shown, shown.list.currentRow() + 1),
                            *((self.tabs.widget((now + step) % count), 0)
                              for step in range(1, count + 1))]:
            n = kind.undecided_from(start)
            if n is not None:
                self.tabs.setCurrentWidget(kind)
                kind.go_to(n)
                return

    def answers(self):
        return {name: kind.decided() for name, kind in self.kinds.items() if kind.decided()}

    def reject(self):
        if self.answers() and not question_dialog(
                self, "Leave the answers?", "The answers you've given here will be lost. Close "
                "the window all the same?", default_yes=False):
            return
        Dialog.reject(self)

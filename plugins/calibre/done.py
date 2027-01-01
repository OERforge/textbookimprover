"""
done -- the window a finished job asks its question in: what came of a
book, and whether it goes into the library.

Calibre has a pop-up of its own for this, in the corner of its window
(gui.proceed_question), and each part of it refuses the keyboard's focus,
so nobody can reach it without a mouse and a screen reader says nothing of
it. This is a window like any other: it has the focus when it opens, its
words are read, and Tab goes round it.

Copyright 2026 Robert Szarka. This program is free software, under version 3
or any later version of the GNU General Public License: see __init__.py.
"""

from calibre.gui2.dialogs.message_box import ViewLog
from calibre_plugins.textbookimprover import talk
from qt.core import (QAbstractButton, QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, Qt,
                     QTimer, QVBoxLayout, pyqtSignal)

DECIDE, PUT, LEAVE = "decide", "put", "leave"
LOOK = 500                      # milliseconds between looks at whether a question can be asked


class Done(QDialog):
    """What came of one book. chosen says what the person wants done with
    it: DECIDE, PUT, or LEAVE, which closing the window is too."""

    chosen = pyqtSignal(str)

    def __init__(self, title, said, report, to_decide, parent=None):
        QDialog.__init__(self, parent)
        self.report, self.answer = report, LEAVE
        self.setWindowTitle(f"Remediated: {title[:80]}")
        self.setModal(False)
        layout = QVBoxLayout(self)
        self.said = QLabel("\n\n".join(filter(None, said)), self)
        self.said.setTextFormat(Qt.TextFormat.PlainText)
        self.said.setWordWrap(True)
        self.said.setMinimumWidth(460)
        self.said.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                          | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        # Tab stops at it, and it has the focus first, so that it's read, and
        # so that what someone is typing when a job ends presses no button.
        self.said.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout.addWidget(self.said, 1)
        # In a row of their own and not a QDialogButtonBox, which has each
        # system's order for buttons, and so for Tab: what's left comes first.
        row = QHBoxLayout()
        layout.addLayout(row)
        self.buttons = {}
        for name, label, does in (
                (DECIDE, "&Decide what's left…", lambda: self.choose(DECIDE)),
                (PUT, "&Put it in the library", lambda: self.choose(PUT)),
                (LEAVE, "&Leave the library as it is", lambda: self.choose(LEAVE)),
                ("view", "&View what changed", self.view)):
            if name != DECIDE or to_decide:
                button = self.buttons[name] = QPushButton(label, self)
                button.setAutoDefault(False)    # none looks to be Enter's (keyPressEvent)
                button.clicked.connect(lambda _checked=False, does=does: does())
                row.addWidget(button)
        row.addStretch(1)
        self.said.setFocus(Qt.FocusReason.OtherFocusReason)

    def choose(self, name):
        self.answer = name
        self.close()

    def view(self):
        """Every file and statement changed, and what the check found."""
        shown = "<pre style=\"white-space: pre-wrap\">" + talk.as_html(self.report).replace(
            "<br>", "\n") + "</pre>"
        window = ViewLog("What TextbookImprover did", shown, parent=self)
        window.raise_()
        window.activateWindow()

    def keyPressEvent(self, event):     # noqa: N802
        """Enter presses the button that has the focus, and none from the
        words, where someone typing when a job ends would be."""
        if event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            QDialog.keyPressEvent(self, event)
            return
        event.accept()
        if isinstance(self.focusWidget(), QAbstractButton):
            self.focusWidget().click()

    def reject(self):                   # Escape
        self.close()

    def closeEvent(self, event):        # noqa: N802
        event.accept()
        self.chosen.emit(self.answer)


class Questions:
    """The windows, one at a time, each once nothing else in Calibre is
    waiting for the person: a window opened over one that's modal could be
    seen and not used."""

    def __init__(self, gui):
        self.gui, self.waiting, self.open = gui, [], None
        self.timer = QTimer(gui)
        self.timer.timeout.connect(self.look)
        QApplication.instance().applicationStateChanged.connect(self.came_back)

    def ask(self, make, then):
        """Have a window asked its question: make gives the window, and then
        is called with what was chosen."""
        self.waiting.append((make, then))
        self.timer.start(LOOK)
        self.look()

    def look(self):
        if not self.waiting:
            self.timer.stop()
        elif self.open is None and QApplication.activeModalWidget() is None:
            make, then = self.waiting.pop(0)
            window = self.open = make()
            window.chosen.connect(lambda answer: self.chose(window, answer, then))
            here = QApplication.applicationState() == Qt.ApplicationState.ApplicationActive
            # Over what the person is doing in another program it only shows.
            window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, not here)
            window.show()
            if here:
                window.raise_()
                window.activateWindow()
            else:
                QApplication.alert(window)

    def came_back(self, state):
        """Calibre is the program in use again: to the question that came
        while it wasn't."""
        if state == Qt.ApplicationState.ApplicationActive and self.open is not None \
                and QApplication.activeModalWidget() is None \
                and self.open.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating):
            self.open.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
            self.open.raise_()
            self.open.activateWindow()

    def chose(self, window, answer, then):
        self.open = None
        window.deleteLater()
        # Once the window's own closing is over, since what's next may open
        # another.
        QTimer.singleShot(0, lambda: then(answer))

    def end(self):
        """Calibre is closing: nothing more is asked."""
        self.waiting.clear()
        self.timer.stop()
        if self.open is not None:
            window, self.open = self.open, None
            window.chosen.disconnect()
            window.close()

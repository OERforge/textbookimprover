"""
talk -- the plug-in's end of the talk with TextbookImprover: starting
bin/remediate-epub.py, wherever it is, and giving it a book and a person's
answers, and taking back the remediated book and what's left to decide. The
other end is TextbookImprover's lib/frontend.py, which says how they talk.

Nothing here is Calibre's or Qt's, so it's tested without either.

Copyright 2026 Robert Szarka

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import base64
import binascii
import hashlib
import html
import json
import os
import queue
import re
import shlex
import subprocess
import sys
import threading

PROTOCOL = 1
NAME = "textbookimprover"
PROGRAM = "bin/remediate-epub.py"
PIECE = 3 * 16384
LONGEST_LINE = 64 * 2 ** 20     # one event: what's left to decide in a large book
LINES_KEPT = 4000               # of what the programs say, for the job's details
WAIT = 90                       # seconds for a shell, and WSL, to start and get to the program
LEFT = 30                       # seconds a stopped program has before its door is shut on it
QUIET = 2                       # seconds of nothing after its end, and there's no more to come
ON_WINDOWS = sys.platform == "win32"


class Failed(Exception):
    """Why there's no remediated book, in words for a person."""


class Stopped(Exception):
    """The person stopped the job."""


# --------------------------------------------------------------------------
# where TextbookImprover is, and how it's started
# --------------------------------------------------------------------------

def quoted(path):
    """A path as a shell takes it, one in the person's home folder that
    begins with ~/ as the shell finds that; $T, or nothing, is the variable
    TextbookImprover's installation page has a person set."""
    path = (path or "").strip().rstrip("/") or "$T"
    if path == "$T":
        return '"${T:?}"'
    if path == "~" or path.startswith("~/"):
        # The ~ and its slash bare: a shell takes neither for the home folder
        # inside quotation marks.
        return path if len(path) < 3 else "~/" + shlex.quote(path[2:])
    return shlex.quote(path)


def shell_line(folder, projects):
    """The line a shell runs to start the program: TextbookImprover's
    folder, and the one the books' projects are kept in."""
    line = f"exec python3 {quoted(folder)}/{PROGRAM} --front-end"
    if (projects or "").strip():
        line += " --projects " + quoted(projects)
    return line


def command(folder, projects="", distribution="", windows=ON_WINDOWS, environ=os.environ):
    """The program and its arguments that start remediate-epub.py --front-end,
    by way of the person's own shell, as a terminal starts one, so that what
    their shell's files set (Pandoc's folder on the path, EPUBCHECK_JAR, T)
    is set for it. On Windows that's the shell inside WSL."""
    line = shell_line(folder, projects)
    if windows:
        system = os.path.join(environ.get("SystemRoot", r"C:\Windows"), "System32", "wsl.exe")
        return [system, *(["-d", distribution] if distribution else []), "--exec", "bash",
                "-lic", line]
    shell = environ.get("SHELL") or "/bin/bash"
    if os.path.basename(shell) not in ("bash", "zsh"):
        shell = "/bin/bash"
    return [shell, "-lic", line]


def started(arguments, environment=None):
    """The program, running, its input and output ours. In a session of its
    own, since an interactive shell would otherwise reach for the terminal
    Calibre may have been started from; on Windows, with no window."""
    environment = dict(os.environ if environment is None else environment)
    options = {}
    if ON_WINDOWS:
        environment["WSL_UTF8"] = "1"       # wsl.exe's own messages, else in UTF-16
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        options["start_new_session"] = True
    return subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, env=environment, **options)


def distributions(run=subprocess.run):
    """The names of the Linux distributions WSL has, the default first; none
    where there's no WSL."""
    system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wsl.exe")
    try:
        done = run([system, "--list", "--quiet"], capture_output=True, timeout=30,
                   env=dict(os.environ, WSL_UTF8="1"),
                   **({"creationflags": subprocess.CREATE_NO_WINDOW} if ON_WINDOWS else {}))
    except (OSError, subprocess.SubprocessError):
        return []
    if done.returncode:
        return []
    names = [one.strip() for one in readable(done.stdout).splitlines()]
    # Docker's own aren't anybody's to work in.
    return [one for one in names if one and not one.startswith("docker-desktop")]


def plug_in_said(theirs, ours):
    """What to say of the plug-in that's in TextbookImprover's folder, of
    version theirs, as it says it, beside this one, ours, (0, 1, 2), or ""
    where they're the same or the other's isn't known."""
    numbers = str(theirs or "").split(".")
    if len(numbers) != len(ours) or not all(one.isascii() and one.isdigit() and len(one) < 9
                                            for one in numbers):
        return ""
    theirs = tuple(map(int, numbers))
    names = [".".join(map(str, one)) for one in (theirs, ours)]
    if theirs > ours:
        return (f"A newer plug-in, {names[0]}, is in TextbookImprover's folder; this is {names[1]}. "
                "Load integrations/calibre/textbookimprover-calibre.zip from there as you loaded "
                "this one.")
    if theirs < ours:
        return (f"This plug-in, {names[1]}, is newer than TextbookImprover's own, {names[0]}, so "
                "update TextbookImprover if something's wrong.")
    return ""


def as_html(text):
    """Text as one of Calibre's message windows takes it, which reads what
    it's given as markup: a book's title or a program's words are neither
    ours nor markup."""
    return html.escape(str(text)).replace("\n", "<br>")


def readable(data):
    """Bytes a program said, as text: UTF-8, or UTF-16, which wsl.exe writes
    where it's too old to be asked for the other."""
    if data.count(b"\0") > len(data) // 4:
        return data.decode("utf-16-le", "replace").replace("\ufeff", "")
    return data.decode("utf-8", "replace")


# --------------------------------------------------------------------------
# the talk
# --------------------------------------------------------------------------

# A terminal's colors and titles, which a shell may write, and any other
# character that isn't text.
_ESCAPES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
                      r"|[\x00-\x08\x0b-\x1f\x7f]")


class Talk:
    """One request, and what came of it. heard is called with each step and
    each line said, as (event, text); stopped, a threading.Event, ends it
    from another thread."""

    def __init__(self, arguments, heard=None, stopped=None, environment=None):
        self.arguments, self.environment = arguments, environment
        self.heard = heard or (lambda event, text: None)
        self.stopped = stopped or threading.Event()
        self.lines, self.said = [], {}
        self.greeting = []      # what the shell said on the way to the program
        self.ready = threading.Event()      # it's there, or there's no more to wait for
        self.ending = threading.Event()     # nothing more is to be sent
        self.over = threading.Event()       # nor listened for
        self.heard_all = threading.Event()  # what it says has ended
        self.waiting = queue.Queue(64)      # the lines it has said that nobody has taken yet
        self.process, self.late = None, False

    # -- the two ends -------------------------------------------------------

    def _write(self, request, book):
        """The request and the book, once the program's ready for them. In a
        thread of its own, so that neither side waits on the other."""
        self.ready.wait()
        if self.ending.is_set():
            return
        try:
            pipe = self.process.stdin
            pipe.write((json.dumps(request) + "\n").encode("ascii"))
            if book:
                with open(book, "rb") as fh:
                    for piece in iter(lambda: fh.read(PIECE), b""):
                        pipe.write(base64.b64encode(piece) + b"\n")
            pipe.flush()
        except (OSError, ValueError):
            pass            # it ended, or was stopped: what it says tells which

    def _read(self):
        """Each line the program says, for _next, till its output ends or
        nobody listens. In a thread of its own, since its output needn't end
        with it: something the shell's files started may hold it open."""
        pipe = self.process.stdout
        try:
            while not self.over.is_set():
                line = pipe.readline(LONGEST_LINE)
                if not line:
                    break
                while not self.over.is_set():
                    try:
                        self.waiting.put(line, timeout=0.25)
                        break
                    except queue.Full:
                        pass
        except (OSError, ValueError):
            pass
        self.heard_all.set()
        self._close(pipe)

    def _next(self):
        """The next line the program says, or b"" where there's no more: its
        output has ended, or it has, and nothing has come for a while."""
        quiet = 0
        while True:
            last = self.heard_all.is_set() or quiet > QUIET
            try:
                return self.waiting.get(timeout=0 if last else 0.25)
            except queue.Empty:
                if last:
                    return b""
                quiet += 0.25 if self.process.poll() is not None else 0

    def _watch(self):
        """End the program where the person stops the job, or where it
        doesn't get to where it's going: its input closed, which is how it's
        told to stop, and then the door to it shut."""
        waited = 0
        while not self.over.wait(0.25):
            waited += 0.25
            self.late = not self.ready.is_set() and waited > WAIT
            if self.stopped.is_set() or self.late:
                self._tell_to_stop()
                if not self.over.wait(LEFT if not self.late else 2):
                    self.process.kill()
                return

    def _tell_to_stop(self):
        """Close the program's input. In a thread of its own: where the
        program has stopped reading, a write that waits for it holds the
        pipe till it's killed, and what kills it mustn't wait for that."""
        self.ending.set()
        self.ready.set()
        threading.Thread(target=self._close, args=(self.process.stdin,), daemon=True).start()

    @staticmethod
    def _close(pipe):
        try:
            pipe.close()
        except (OSError, ValueError):
            pass

    # -- all of it ----------------------------------------------------------

    def hold(self, request, book=None, into=None):
        """Make a request, sending the book at that path, and return what was
        said: {event: what it said}. into: where the remediated book is
        written. Raises Failed, or Stopped."""
        request = dict({NAME: PROTOCOL}, **request)
        if book:
            digest = hashlib.sha256()
            with open(book, "rb") as fh:
                for piece in iter(lambda: fh.read(2 ** 20), b""):
                    digest.update(piece)
            request.update(size=os.path.getsize(book), sha256=digest.hexdigest())
        try:
            self.process = started(self.arguments, self.environment)
        except OSError as error:
            raise Failed(f"{self.arguments[0]} can't be started: {error.strerror or error}") \
                from None
        threads = [threading.Thread(target=self._write, args=(request, book), daemon=True),
                   threading.Thread(target=self._read, daemon=True),
                   threading.Thread(target=self._watch, daemon=True)]
        for thread in threads:
            thread.start()
        try:
            with open(into, "wb") if into else open(os.devnull, "wb") as made:
                ended = self._listen(made)
        finally:
            self.over.set()
            self._tell_to_stop()
            try:
                self.process.wait(LEFT)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.stopped.is_set():
            raise Stopped
        if ended == "failed":
            raise Failed(self.said["failed"].get("why") or "TextbookImprover gave no reason.")
        if ended != "done":
            raise Failed(self._no_end())
        return self.said

    def _listen(self, made):
        """Every line, till the last. Returns the event that ended it."""
        digest, size, ended = hashlib.sha256(), 0, None
        for line in iter(self._next, b""):
            event = self._event(line)
            if event is None:
                if not line.startswith(b'{"' + NAME.encode()):
                    self._keep("said", readable(line))
                continue
            what = event.pop("event")
            if what == "ready":
                self.said[what] = event
                self.ready.set()
            elif what == "data":
                try:
                    piece = base64.b64decode(event.get("data", ""), validate=True)
                except (binascii.Error, TypeError, ValueError):
                    raise Failed("The remediated book didn't come back whole.") from None
                made.write(piece)
                digest.update(piece)
                size += len(piece)
            elif what == "step":
                self._keep(what, str(event.get("say", "")))
            elif what == "said":
                self._keep(what, str(event.get("line", "")))
            else:
                self.said[what] = event
                if what in ("done", "failed"):
                    ended = what
                    break
        sent = self.said.get("book")
        if ended == "done" and sent and (size, digest.hexdigest()) != (
                sent.get("size"), sent.get("sha256")):
            raise Failed("The remediated book didn't come back whole.")
        return ended

    @staticmethod
    def _event(line):
        """A line as one of the program's events, or None: another's."""
        if not line.startswith(b"{"):
            return None
        try:
            event = json.loads(line.decode("utf-8"))
        except ValueError:
            return None
        return event if isinstance(event, dict) and event.pop(NAME, None) == PROTOCOL \
            and isinstance(event.get("event"), str) else None

    def _keep(self, what, text):
        text = _ESCAPES.sub("", text.rstrip()).strip("\r")
        kept = self.lines if "ready" in self.said else self.greeting
        if text and len(kept) < LINES_KEPT:
            kept.append(("== " if what == "step" else "") + text)
        if text and kept is self.lines:
            self.heard(what, text)

    def _no_end(self):
        """Why the program ended without saying so: most often it was never
        got to."""
        last = "\n".join((self.lines or [
            line for line in self.greeting if "job control" not in line
            and "terminal process group" not in line])[-8:])
        said = f"\n\nWhat was said:\n{last}" if last else ""
        if "ready" in self.said:
            return "TextbookImprover ended without giving the book back." + said
        if self.late:
            return (f"TextbookImprover wasn't there after {WAIT} seconds. A shell that asks a "
                    "question as it starts would do this." + said)
        if re.search(r"can't open file .*remediate-epub\.py", last):
            return ("There's no bin/remediate-epub.py in the folder the plug-in's settings give "
                    "for TextbookImprover. Either that isn't its folder, or this copy of it is "
                    "older than the plug-in, which came with a later one." + said)
        if re.search(r"\bT: ", last):
            return ("The plug-in's settings give no folder for TextbookImprover, and the shell "
                    "has no T, which its installation page has you set. Give the folder in the "
                    "settings." + said)
        return "TextbookImprover couldn't be started." + said

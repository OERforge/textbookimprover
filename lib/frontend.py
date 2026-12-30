"""
frontend -- how a front end, a program that puts a run's questions to a
person, talks with one of TextbookImprover's: in lines, over the program's
standard input and output.

A front end may not share a folder with TextbookImprover: Calibre runs on
Windows and TextbookImprover in WSL, and a web page's server may be another
machine. So the book goes in and comes back through the same two streams as
what's said about it, and neither side is told a path it has to read.

The front end starts the program, waits for its first event, "ready", and
writes one request, a line of JSON:

    {"textbookimprover": 1, "do": "hello"}
    {"textbookimprover": 1, "do": "remediate", "size": 81234, "sha256": "...", ...}

1 is this protocol's number (PROTOCOL). A request with a size is followed by
that many bytes in base64, in lines of PIECE bytes or fewer. The front end
then leaves the program's input open: closing it, or writing another line,
stops the work, whatever it's at. That way a front end that's closed, or
that crashes, leaves nothing running behind it, even where the program it
started was only a door to the one that does the work, as wsl.exe is.

The program answers in lines of JSON, in ASCII, each with the same first
key, and an "event" that says what it is. A line that isn't one is somebody
else's, a login shell's greeting say, and is passed over. Lines with a
"data" event after a file's own event hold the file, in base64. The last
event is "done" or "failed", and the program ends.

Whatever a line says of a book is a stranger's text: a front end shows it as
plain text.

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
import json
import os
import select
import selectors
import signal
import subprocess
import time

PROTOCOL = 1
NAME = "textbookimprover"
PIECE = 3 * 16384               # bytes to a line of base64: a multiple of three
LONGEST_REQUEST = 32 * 2 ** 20  # a request's own line, with a person's answers in it
LARGEST_FILE = 2 ** 31          # a file sent, before any of it is taken
LONGEST_SAID = 2000             # one line of what a program said, as it's passed on
GRACE = 20                      # seconds a stopped program has to end by itself


class Refused(Exception):
    """Why a request isn't one, or what was sent with it isn't what it says."""


class Stopped(Exception):
    """The front end stopped the work: it closed the program's input, or
    wrote in it."""


class Incoming:
    """What the front end sends, read from a file descriptor a line at a
    time, with nothing read past the line asked for but what's kept for the
    next."""

    def __init__(self, descriptor):
        self.descriptor, self.held = descriptor, b""

    def line(self, longest):
        """The next line, without its end. Refused where it's longer than
        longest, or the input ends first."""
        while b"\n" not in self.held:
            if len(self.held) > longest:
                raise Refused("a line of the request is longer than one can be")
            read = os.read(self.descriptor, 2 ** 20)
            if not read:
                raise Refused("the request ended before its end")
            self.held += read
        line, self.held = self.held.split(b"\n", 1)
        if len(line) > longest:
            raise Refused("a line of the request is longer than one can be")
        return line.rstrip(b"\r")

    def request(self):
        """The request, as a dictionary."""
        try:
            request = json.loads(self.line(LONGEST_REQUEST).decode("utf-8"))
        except (ValueError, RecursionError):    # the second, of one nested without end
            raise Refused("the request isn't a line of JSON") from None
        if not isinstance(request, dict) or NAME not in request:
            raise Refused("the request isn't one of a front end's")
        if request[NAME] != PROTOCOL:
            raise Refused(f"the front end speaks protocol {request[NAME]!r} and this copy of "
                          f"TextbookImprover speaks {PROTOCOL}, so one of the two is older "
                          "than the other and is to be brought up to date")
        return request

    def file(self, request, destination):
        """Write the file a request sends to destination. Refused where it
        isn't of the size and the digest the request gives."""
        size, digest = request.get("size"), request.get("sha256")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= LARGEST_FILE:
            raise Refused(f"the size of the file sent, {size!r}, isn't one this takes")
        taken, found = 0, hashlib.sha256()
        with open(destination, "wb") as fh:
            while taken < size:
                try:
                    data = base64.b64decode(self.line(2 * PIECE), validate=True)
                except binascii.Error:
                    raise Refused("the file sent isn't in base64") from None
                if not data:
                    raise Refused("the file sent ends before its end")
                taken += len(data)
                if taken > size:
                    raise Refused("the file sent is longer than its size")
                found.update(data)
                fh.write(data)
        if found.hexdigest() != digest:
            raise Refused("the file sent isn't the one the request describes: its digest "
                          "differs")


class Outgoing:
    """What's told the front end: events, a line of JSON each, on a file
    descriptor of its own."""

    def __init__(self, descriptor):
        self.descriptor = descriptor

    def __call__(self, event, **said):
        line = (json.dumps({NAME: PROTOCOL, "event": event, **said}) + "\n").encode("ascii")
        while line:
            try:
                line = line[os.write(self.descriptor, line):]
            except BrokenPipeError:
                raise Stopped from None

    def file(self, event, path, **said):
        """A file: its event, with its size and digest, then its data."""
        found = hashlib.sha256()
        with open(path, "rb") as fh:
            for piece in iter(lambda: fh.read(2 ** 20), b""):
                found.update(piece)
        self(event, size=os.path.getsize(path), sha256=found.hexdigest(), **said)
        with open(path, "rb") as fh:
            for piece in iter(lambda: fh.read(PIECE), b""):
                self("data", data=base64.b64encode(piece).decode("ascii"))


def own_output():
    """A descriptor for what's told the front end, standard output's, and
    standard output itself given to standard error, so that nothing another
    module prints comes between two events."""
    ours = os.dup(1)
    os.dup2(2, 1)
    return ours


def end(process):
    """End a program started in a session of its own, and what it started:
    asked to, and after GRACE seconds made to."""
    for how in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, how)
        except (ProcessLookupError, PermissionError):
            pass
        until = time.monotonic() + GRACE
        while time.monotonic() < until:
            if process.poll() is not None:
                return
            time.sleep(0.05)


def still_there(lifeline):
    """Raise Stopped where the front end has closed its input, or written in
    it, for work that's done here and not in a program attend runs."""
    if lifeline is not None and select.select([lifeline], [], [], 0)[0]:
        raise Stopped


def attend(command, heard, lifeline=None, environment=None):
    """Run a program to its end, each line it says given to heard, and
    return its exit code. lifeline: the descriptor of the front end's input,
    which nothing more comes on: where it closes, or anything does, the
    program is ended and Stopped raised."""
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, start_new_session=True,
                               env=environment)
    waiting = selectors.DefaultSelector()
    waiting.register(process.stdout, selectors.EVENT_READ)
    if lifeline is not None:
        waiting.register(lifeline, selectors.EVENT_READ)
    held = b""
    try:
        while True:
            ready = [key.fileobj for key, _events in waiting.select()]
            if lifeline is not None and lifeline in ready:
                raise Stopped
            if process.stdout not in ready:
                continue
            read = os.read(process.stdout.fileno(), 65536)
            held += read
            *lines, held = held.split(b"\n") if read else [*held.split(b"\n"), b""]
            for line in lines:
                line = line.decode("utf-8", "replace").rstrip()
                if line:
                    heard(line[:LONGEST_SAID])
            if len(held) > 2 ** 20:         # a line with no end: its start is enough
                held = held[:LONGEST_SAID]
            if not read:
                return process.wait()
    except BaseException:
        end(process)
        raise
    finally:
        waiting.close()
        process.stdout.close()

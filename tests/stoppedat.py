"""An unpacker killed at a file it's about to write, for the suites that
hold a run to unpacking a part again where that happened.

An unpacker writes a book a file at a time into the part's folder, and one
killed partway left part of a book there, which the next run read as the
book. Killed by a clock, it would stop somewhere else on each machine; a
few lines on Python's path (a sitecustomize) count the files the unpacker
opens to write, by Python's own audit events, and end it, as SIGKILL would,
at the one asked for:

    stops = stoppedat.Stops(work, project, "unpack-epub.py", UPSTREAM)
    left = stops.at(3)          # what the third file found in src/

adopt-pages.py writes a part by the same rules, and is ended the same way,
its own command given.

Copyright (C) 2026 Robert Szarka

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

import os
import shutil
import subprocess
import sys

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")
HOOK = """import os, sys
if os.environ.get("STOP_AT") and os.path.basename((getattr(sys, "orig_argv", None)
                                                   or sys.argv or [""])[1]).startswith(
                                                       ("unpack-", "adopt-pages")):
    seen = [0]
    def hook(event, args):
        if event != "open" or not isinstance(args[2], int):
            return
        if args[2] & (os.O_WRONLY | os.O_RDWR) and not str(args[0]).startswith("/dev/") \\
                and not str(args[0]).endswith(".pyc"):
            seen[0] += 1
            if seen[0] == int(os.environ["STOP_AT"]):
                if os.environ.get("STOP_HOLD"):
                    seen[0] = -1 << 40
                    with open(os.environ["STOP_HOLD"] + ".new", "w") as fh:
                        fh.write(str(os.getpid()))
                    os.rename(os.environ["STOP_HOLD"] + ".new", os.environ["STOP_HOLD"])
                    import time
                    time.sleep(120)
                os._exit(9)
    sys.addaudithook(hook)
"""


def files(folder):
    """{path from folder: bytes} of each file under it."""
    found = {}
    for here, _folders, names in os.walk(folder):
        for name in names:
            path = os.path.join(here, name)
            with open(path, "rb") as fh:
                found[os.path.relpath(path, folder).replace(os.sep, "/")] = fh.read()
    return found


class Stops:
    """A project with one empty part, book, whose upstream file or folder
    is upstream, and the unpacker a run would start for it, killed; or
    another program that writes the part, command its whole command."""

    def __init__(self, work, project, unpacker="", upstream="", *options, command=None):
        self.project, self.work = project, work
        self.command = command or [sys.executable, os.path.join(BIN, unpacker),
                        os.path.join(project, *upstream.split("/")), *options, "-o", project,
                        "--part", "book", "--from-run", "--no-sandbox"]
        self.hook = os.path.join(work, "stop-hook")
        os.makedirs(self.hook, exist_ok=True)
        with open(os.path.join(self.hook, "sitecustomize.py"), "w", encoding="utf-8") as fh:
            fh.write(HOOK)

    def part(self):
        """What the part's folder and its sidecars hold."""
        return {top: files(os.path.join(self.project, top, "book"))
                for top in ("src", "sidecars")}

    def environment(self, number, hold=None):
        """The environment an unpacker, or a run that starts one, is killed
        in at the number-th file the unpacker opens to write; or held there
        for two minutes, its process's number written to hold."""
        paths = [self.hook] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
        return dict(os.environ, STOP_AT=str(number), STOP_HOLD=hold or "",
                    PYTHONPATH=os.pathsep.join(paths))

    def partway(self, least=1, cut=False):
        """at() the first file by which the part's folder holds least of
        the book's, the mark of an unpacking beside them."""
        for number in range(1, 200):
            code, left = self.at(number, cut)
            if code != 9 or len(left["src"]) > least:
                return code, left
        return None, left

    def at(self, number, cut=False):
        """The unpacker started on the project's empty part and killed at
        the number-th file it opens to write, with cut the last file it
        wrote cut in half, as one is that's killed while it writes it:
        its exit code, and what it left."""
        for top in ("src", "sidecars", "output"):
            shutil.rmtree(os.path.join(self.project, top), ignore_errors=True)
        os.makedirs(os.path.join(self.project, "src", "book"))
        done = subprocess.run(self.command, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env=self.environment(number))
        if cut:
            written = [os.path.join(here, name) for top in ("src", "sidecars")
                       for here, _folders, names in os.walk(
                           os.path.join(self.project, top, "book"))
                       for name in names if not name.startswith(".")]
            if written:
                last = max(written, key=lambda path: os.stat(path).st_mtime_ns)
                os.truncate(last, os.path.getsize(last) // 2)
        return done.returncode, self.part()

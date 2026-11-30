"""
progress.py -- a suite's output as a line of letters, for run-all.sh.

Read on standard input, a suite's lines become one letter a check as
each comes: P for one that passed, S for one skipped, F for one that
failed or a case that stopped with an error. When the suite ends, the
letters' line ends too, and under it come the lines a person needs:
each failed check's own line, whatever the suite printed about it (an
indented line, or a traceback), and what the suite printed after its
last check, which is its count of what passed or failed. A case's
heading and a passed check's line aren't shown.

    python3 tests/run-unit-tests.py | python3 tests/progress.py

run-all.sh shows each suite this way unless it's given --verbose, and
reads the suite's whole output itself for the list of failed and skipped
checks at the run's end.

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

import io
import re
import sys

# How many letters to a line.
WIDTH = 72

# A check's line, as every suite prints one, and the skips run-all.sh
# counts: a line that begins with skip, and a passed check named
# "skip: ...".
CHECK = re.compile(r"\s*(ok|skip|FAIL|ERROR)\b")
SKIP = re.compile(r"\s*skip\b|.*\bskip: ")


def letter(line):
    """P, S, or F for a check's line; None for any other."""
    found = CHECK.match(line)
    if not found:
        return None
    if found.group(1) in ("FAIL", "ERROR"):
        return "F"
    return "S" if SKIP.match(line) else "P"


def show(lines, out):
    """Write the letters for `lines` to `out` as they come, then the
    lines to keep."""
    kept = []          # failed checks' lines and what was printed about them
    since = []         # the lines since the last check that aren't kept yet
    traceback = False  # in a traceback, whose lines aren't all indented
    letters = 0
    for line in lines:
        line = line.rstrip("\n")
        what = letter(line)
        if what:
            out.write(what)
            letters += 1
            if letters % WIDTH == 0:
                out.write("\n")
            out.flush()
            if what == "F":
                kept.append(line)
            since, traceback = [], False
        elif not line.strip():
            traceback = False
        elif line.startswith("Traceback"):
            traceback = True
            kept.append(line)
        elif traceback or line[:1].isspace():
            kept.append(line)
        else:
            # A heading, unless nothing follows it but the suite's end.
            since.append((len(kept), line))
    if letters % WIDTH:
        out.write("\n")
    # What followed the last check is the suite's own summary: its lines
    # go back where they were among the kept ones.
    for place, line in reversed(since):
        kept.insert(place, line)
    for line in kept:
        out.write(line + "\n")
    out.flush()


def main():
    lines = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
    try:
        show(lines, sys.stdout)
    except (KeyboardInterrupt, BrokenPipeError):
        # The run stopped: its last line of letters ended, nothing more.
        try:
            sys.stdout.write("\n")
            sys.stdout.flush()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

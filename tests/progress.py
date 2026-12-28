"""
progress.py -- a suite's output as a line of letters, for run-all.sh.

Read on standard input, a suite's lines become one letter a check as
each comes: P for one that passed, S for one skipped, F for one that
failed or a case that stopped with an error. A skip line that stands
for several checks ("skip  12 checks of ...") is that many letters, as
run-all.sh counts it. When the suite ends, the letters' line ends too,
and under it come the lines a person needs: each failed check's own
line, whatever the suite printed about it (an indented line, or a
traceback), anything the suite printed after its last check, and then
the count, in one form for every suite:

    60 passed, 0 failed, 0 skipped

The suites word their own last lines each in its own way ("all unit
checks passed", "3 check(s) failed across 12 case(s)"), and those lines
are left out for the count. A case's heading and a passed check's line
aren't shown either.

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

# A check's line, as every suite prints one, at most two spaces in, since
# deeper is what a check said (checkprint.py), and the skips run-all.sh
# counts: a line that begins with skip, and a passed check named
# "skip: ...".
CHECK = re.compile(r" {0,2}(ok|skip|FAIL|ERROR)\b")
SKIP = re.compile(r" {0,2}skip\b|.*\bskip: ")
SEVERAL = re.compile(r"\s*skip +([0-9]+) checks ")

# A suite's own last line, in the forms the suites have: all passed, or
# how many failed. The count below takes its place. One that says checks
# failed is left out only when a failed check's line was seen, so that a
# suite never has its failure hidden by a count of lines that missed it.
ALL_PASSED = re.compile(r"all (\d+ )?\S.* (passed|are portable to Python [0-9.]+)"
                        r"( \(\d+ skipped\))?\.?$")
SOME_FAILED = re.compile(r"\d+ (check\(s\) )?failed( across \d+ case\(s\))?\.?$"
                         r"|\d+ of \d+ \S.* failed\.$")
COUNTED = re.compile(r"\d+ passed, \d+ failed$")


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
    counts = {"P": 0, "F": 0, "S": 0}
    for line in lines:
        line = line.rstrip("\n")
        what = letter(line)
        if what:
            several = SEVERAL.match(line) if what == "S" else None
            for _ in range(max(int(several.group(1)), 1) if several else 1):
                out.write(what)
                letters += 1
                counts[what] += 1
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
    # What followed the last check goes back where it was among the kept
    # lines, but for the suite's own count.
    for place, line in reversed(since):
        if (ALL_PASSED.match(line) or COUNTED.match(line)
                or (counts["F"] and SOME_FAILED.match(line))):
            continue
        kept.insert(place, line)
    for line in kept:
        out.write(line + "\n")
    out.write("%d passed, %d failed, %d skipped\n" % (counts["P"], counts["F"], counts["S"]))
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

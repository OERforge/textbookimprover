#!/usr/bin/env python3
"""
compare-projects.py -- say what differs between two versions of a
project: two project archives (.tiproj), an archive and a project's
folder, or two folders.

    python3 bin/compare-projects.py econ-1.2.tiproj econ-1.3.tiproj
    python3 bin/compare-projects.py econ-1.2.tiproj ~/books/econ
    python3 bin/compare-projects.py --report changes.csv econ-1.2.tiproj econ-1.3.tiproj
    python3 bin/compare-projects.py --diff src/book/ch1.md econ-1.2.tiproj econ-1.3.tiproj

It says which release each names and how the two are related, by their
manifests' lineage (one a revision or an adaptation of the other, or both
from a third); then each file added, removed, or changed among the inputs,
the files parts, and an archive's outputs, and inside a changed file what
changed: a sidecar's rows, each known by its key, a settings file's keys,
or how many lines of other text. A folder is compared as packing would
see it, so only what TextbookImprover reads of it counts. --report writes
every difference to a CSV; --diff shows the lines of one text file that
differ. What's compared, and how an archive someone else made is read,
are in lib/compareprojects.py. Python and PyYAML are all it needs.

Exits 0 when nothing differs, 1 when something does, and 2 when one side
can't be compared: not there, not a valid project archive, or a folder
whose settings can't be read.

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

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import compareprojects  # noqa: E402
import projectarchive  # noqa: E402
import projectpaths  # noqa: E402


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Say what differs between two versions of a project.")
    parser.add_argument("first", help="a project archive (.tiproj), a bag's folder, or a "
                                      "project's folder")
    parser.add_argument("second", help="the same, to compare with the first")
    parser.add_argument("--report", metavar="FILE", default=None,
                        help="write every difference to this CSV")
    parser.add_argument("--diff", metavar="PATH", action="append", default=[],
                        help="show the lines that differ in this text file, by its path from "
                             "the project's folder (repeatable)")
    args = parser.parse_args()
    labels = [os.path.basename(os.path.abspath(p).rstrip(os.sep)) for p in
              (args.first, args.second)]
    if labels[0] == labels[1]:
        labels = ["first: " + labels[0], "second: " + labels[1]]
    try:
        with compareprojects.Opened(args.first, labels[0]) as a, \
                compareprojects.Opened(args.second, labels[1]) as b:
            found = compareprojects.compare(a, b)
            for line in compareprojects.lines(found):
                print(line)
            for path in args.diff:
                said = compareprojects.diff(a, b, path)
                if said is None:
                    print(f"--diff {projectarchive.shown(path)}: neither holds it as text to "
                          "compare by lines (not there, not text, not held, or too long).")
                elif not said:
                    print(f"--diff {projectarchive.shown(path)}: its lines are the same.")
                else:
                    print("\n".join(said))
            if args.report:
                written = compareprojects.write_report(found, args.report)
                print(f"Every difference is in {written}.")
            return 1 if compareprojects.differs(found) else 0
    except compareprojects.Stop as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

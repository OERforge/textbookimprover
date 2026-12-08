#!/usr/bin/env python3
"""
compare-projects.py -- say what differs between two versions of a
project: two project archives (.tiproj), an archive and a project's
folder, or two folders.

    python3 bin/compare-projects.py econ-1.2.tiproj econ-1.3.tiproj
    python3 bin/compare-projects.py econ-1.2.tiproj ~/books/econ
    python3 bin/compare-projects.py --report changes.csv econ-1.2.tiproj econ-1.3.tiproj
    python3 bin/compare-projects.py --diff src/book/ch1.md econ-1.2.tiproj econ-1.3.tiproj
    python3 bin/compare-projects.py --merge ~/books/econ econ-1.3.tiproj --base econ-1.2.tiproj \
        -o econ-merged

It says which release each names and how the two are related, by their
manifests' lineage (one a revision or an adaptation of the other, or both
from a third); then each file added, removed, or changed among the inputs,
the files parts, and an archive's outputs, and inside a changed file what
changed: a sidecar's rows, each known by its key, a settings file's keys,
or how many lines of other text. A folder is compared as packing would
see it, so only what TextbookImprover reads of it counts. --report writes
every difference to a CSV; --diff shows the lines of one text file that
differ. What's compared, and how an archive someone else made is read,
are in lib/compareprojects.py. Python and PyYAML are all comparing needs.

--merge writes the two merged into a new folder (-o, which must not be
there or must be empty), the first, OURS, kept where the two conflict,
and the second, THEIRS, merged into it: against --base, the release both
came from, three ways, or without it, two ways, which takes what only
one side has as added. Nothing given is changed. A conflict's copies are
in the new folder's merge/, every conflict listed in merge/conflicts.csv
(lib/mergeprojects.py). What it takes from THEIRS, which may be someone
else's book, is checked as import-pages.py checks a page, at
--trust-latex LEVEL, onlysafe by default (lib/latextrust.py): each file
THEIRS changed, as THEIRS has it, and what each merged file holds that
OURS' doesn't; a file LaTeX reads by its name, and a setting naming the
book's own LaTeX, are refused below yes too. What's refused stops the
merge, each named, and nothing is written; --trust-latex yes takes them,
for a THEIRS you trust. What THEIRS brings that can run in a reader's
browser or a document's reader is found as the import finds it
(--active-content: allow, the default, names it; refuse stops the
merge). The check reads each page with Pandoc, in a sandbox
(bubblewrap, or Landlock) as the import does, --no-sandbox without one;
where neither can be had, or Pandoc can't be found, the merge stops
before reading, but at --trust-latex yes with --active-content allow,
which reads only to name what can run. --paranoid and --dont-blame-ti
set these three as convert.py's presets do (lib/presets.py).

Exits 0 when nothing differs, or a merge has no conflict; 1 when
something does, or a merge has one; and 2 when one side can't be
compared or merged: not there, not a valid project archive, a folder
whose settings can't be read, two sides given by one path, or -o a
folder that isn't empty.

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
import latextrust  # noqa: E402
import limits  # noqa: E402
import mergeprojects  # noqa: E402
import presets  # noqa: E402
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
    parser.add_argument("--merge", action="store_true",
                        help="merge the second (THEIRS) into the first (OURS), written to -o")
    parser.add_argument("--base", metavar="PATH", default=None,
                        help="with --merge: the release both came from, an archive or a folder")
    parser.add_argument("-o", "--output", metavar="FOLDER", default=None,
                        help="with --merge: the new folder to write the merged project into, "
                             "which mustn't hold anything")
    presets.add_options(parser)
    latextrust.add_option(
        parser,
        help="with --merge: how far what THEIRS brings is trusted, as import-pages.py's "
             "option: onlysafe (the default) takes formulas held to what math uses and raw "
             "LaTeX the layout list takes, onlymath (or no) formulas alone, yes everything; "
             "below yes, a file LaTeX reads by its name and a setting naming the book's own "
             "LaTeX are refused, and what's refused stops the merge, nothing written")
    parser.add_argument("--active-content", choices=("refuse", "allow"), default=None,
                        metavar="HOW",
                        help="with --merge: refuse what THEIRS brings that can run in a "
                             "reader's browser or a document's reader, as import-pages.py "
                             "does, stopping the merge with nothing written; or allow it (the "
                             "default), each named")
    parser.add_argument("--no-sandbox", action="store_true", default=None,
                        help="with --merge: read the pages and files THEIRS brings where "
                             "neither bubblewrap nor Landlock can keep Pandoc and the check "
                             "apart from the rest of the computer")
    parser.add_argument("--max-memory", metavar="SIZE",
                        help="the memory this program and each program it starts may use "
                             "(6G, 6000M; 0 for no limit); by default three quarters of the "
                             "machine's")
    parser.add_argument("--max-time", metavar="TIME",
                        help="the processor time each program it starts may use (7200, 90m, "
                             "2h; 0 for no limit); by default 2h")
    parser.add_argument("--max-file-size", metavar="SIZE",
                        help="the largest file each program it starts may write (8G, 500M; "
                             "0 for no limit); by default 8G")
    parser.add_argument("--max-processes", metavar="N",
                        help="how many more processes and threads than you have now its "
                             "programs may start (0 for no limit); by default 2048")
    args = parser.parse_args()
    settled = presets.settle(args, {"trust_latex": "onlysafe"})
    # The limits first, before anything is read: the projects and archives given may come from
    # anyone (lib/limits.py).
    try:
        limits.Limits.given(args.max_memory, args.max_time, None, args.max_file_size,
                            args.max_processes).apply()
    except ValueError as error:
        print(f"{error}. Nothing was compared.", file=sys.stderr)
        return 2
    if args.merge:
        if not args.output:
            print("--merge writes a new folder: give it with -o.", file=sys.stderr)
            return 2
        if args.report or args.diff:
            print("--report and --diff are for comparing; give them without --merge.",
                  file=sys.stderr)
            return 2
        for line in settled.lines():
            print(line, file=sys.stderr)
        return merge(args, settled)
    if args.base or args.output or settled.explicit & {"trust_latex", "active_content",
                                                          "no_sandbox"}:
        print("--base, -o, --trust-latex, --active-content, and --no-sandbox are for --merge; "
              "give them with it.", file=sys.stderr)
        return 2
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


def merge(args, settled):
    labels = ["OURS", "THEIRS", "BASE"]
    try:
        with compareprojects.Opened(args.first, labels[0]) as ours, \
                compareprojects.Opened(args.second, labels[1]) as theirs:
            base = compareprojects.Opened(args.base, labels[2]) if args.base else None
            try:
                if base is not None:
                    base.__enter__()
                done = mergeprojects.merge(
                    ours, theirs, base, args.output, trust=args.trust_latex,
                    active=args.active_content, sandboxed=not args.no_sandbox,
                    said={"trust": settled.named(args, "trust_latex"),
                          "active": settled.named(args, "active_content")})
            finally:
                if base is not None:
                    base.close()
            for line in mergeprojects.lines(done):
                print(line)
            return 1 if done.conflicts else 0
    except (compareprojects.Stop, mergeprojects.Stop) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

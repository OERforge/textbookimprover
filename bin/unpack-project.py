#!/usr/bin/env python3
"""
unpack-project.py -- check and extract a project archive (.tiproj), or
any BagIt bag, zipped, tarred, or as a folder, and any RO-Crate.

    python3 bin/unpack-project.py econ-1.2.tiproj            # makes ./econ-1.2/
    python3 bin/unpack-project.py econ-1.2.tiproj -o econ    # makes ./econ/
    python3 bin/unpack-project.py --check econ-1.2.tiproj    # checks it, extracts nothing

A project archive becomes a working folder, the project as it was packed,
which convert.py builds; any other bag is extracted whole, still a bag.
Nothing is written where the archive or its folder is refused, or where
the check finds a problem: what an archive may hold, and what it's
checked for, are in lib/bags.py and lib/archives.py. Python and PyYAML
are all it needs.

Exits 0 when the archive is valid (and, without --check, extracted), 1
when it isn't, and 2 when it can't be read as a bag or a crate at all.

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
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import archives  # noqa: E402
import projectpaths  # noqa: E402

KINDS = {"project": "project archive", "bag": "BagIt bag", "crate": "RO-Crate"}


def report(checked, label):
    """Say what the check found; True where it found no problem."""
    kind = KINDS[checked.kind]
    for warning in checked.warnings:
        print(f"WARNING: {warning}")
    if checked.incomplete:
        print(f"NOTE: {len(checked.incomplete)} file(s) its fetch.txt lists aren't in it, so "
              "it's incomplete.")
    if checked.unheld:
        print(f"NOTE: {len(checked.unheld)} file(s) its manifest records aren't in it: "
              + ", ".join(archives.projectarchive.shown(p) for p in checked.unheld[:5])
              + (", and more" if len(checked.unheld) > 5 else "")
              + " (packed with --with-upstream, an archive holds them).")
    if checked.problems:
        print(f"{label} is {'an' if kind[0] in 'AEIOU' else 'a'} {kind}, and isn't valid:")
        for problem in checked.problems:
            print(f"  {problem}")
        return False
    if checked.kind == "project" and checked.manifest:
        project = checked.manifest["project"]
        print(f"{label} is a valid project archive of {archives.projectarchive.shown(project.get('identifier', ''))} "
              f"version {archives.projectarchive.shown(project.get('version', ''))}, "
              f"{len(checked.manifest['files'])} file(s).")
    else:
        print(f"{label} is a valid {kind}"
              + (" that isn't complete" if checked.incomplete else "") + ".")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Check and extract a project archive, or any BagIt bag or RO-Crate.")
    parser.add_argument("archive", help="a .tiproj, a zipped or tarred bag, or a bag's folder")
    parser.add_argument("-o", "--output", default=None,
                        help="the folder to extract into, which mustn't hold anything "
                             "(a folder named after the bag, here)")
    parser.add_argument("--check", action="store_true", help="check it; extract nothing")
    args = parser.parse_args()
    label = os.path.basename(os.path.abspath(args.archive).rstrip(os.sep))
    if args.check:
        work = projectpaths.mkdtemp(prefix="checking-")
        try:
            checked = archives.check(archives.opened(os.path.abspath(args.archive), work))
        except archives.Stop as error:
            print(f"{label}: {error}", file=sys.stderr)
            return 2
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return 0 if report(checked, label) else 1
    try:
        checked, made = archives.extract(os.path.abspath(args.archive), args.output)
    except archives.Stop as error:
        print(f"{label}: {error}", file=sys.stderr)
        return 1
    report(checked, label)
    shown = os.path.relpath(made)
    if checked.kind == "project":
        print(f"Extracted into {shown}/, the project as it was packed: python3 bin/convert.py "
              f"-d {shown} builds it.")
    else:
        print(f"Extracted into {shown}/, the bag whole.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

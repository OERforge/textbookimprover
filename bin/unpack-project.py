#!/usr/bin/env python3
"""
unpack-project.py -- check and extract a project archive (.tiproj), or
any BagIt bag, zipped, tarred, or as a folder, and any RO-Crate.

    python3 bin/unpack-project.py econ-1.2.tiproj            # makes ./econ-1.2/
    python3 bin/unpack-project.py econ-1.2.tiproj -o econ    # makes ./econ/
    python3 bin/unpack-project.py --check econ-1.2.tiproj    # checks it, extracts nothing
    python3 bin/unpack-project.py --replicate econ-1.2.tiproj           # builds it again
    python3 bin/unpack-project.py --replicate econ-1.2.tiproj -o again  # and keeps ./again/

A project archive becomes a working folder, the project as it was packed,
which convert.py builds; any other bag is extracted whole, still a bag.
Nothing is written where the archive or its folder is refused, or where
the check finds a problem: what an archive may hold, and what it's
checked for, are in lib/bags.py and lib/archives.py. Python and PyYAML
are all it needs.

Exits 0 when the archive is valid (and, without --check, extracted), 1
when it isn't, and 2 when it can't be read as a bag or a crate at all.

--replicate builds a project archive again from the build record it
holds (ti-build.yaml, packed after a build): it extracts it into a
folder of its own (-o, which is kept, or one in the current folder
that's deleted after), sets SOURCE_DATE_EPOCH to the moment the record gives,
and the variables that stand for a setting as it gives them, runs
convert.py there, in its sandbox, with the options of the recorded
command line that change what a build writes and loosen nothing
(lib/replicate.py), and says how the software differs from what's
recorded and whether each output the record lists came out the same.
The archive may be someone else's, so every other option the record
names is left out, and named. Exits 0 when every output came out the
same, the run's reports aside, which say how a run went, 1 when one
differs or is missing, and 2 when the build couldn't be made again: no
record, an archive that isn't valid, a record of a build in which LaTeX
read outside the project (--allow-read), or a run that failed. That needs
what building the book needs (Pandoc, and LaTeX for a PDF).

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
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import archives  # noqa: E402
import buildrecord  # noqa: E402
import projectarchive  # noqa: E402
import projectpaths  # noqa: E402
import replicate  # noqa: E402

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


def _record(folder, what):
    """The build record at folder's top, read as a record, or None, said."""
    path = os.path.join(folder, what)
    try:
        made = projectarchive.read_yaml(path, "a build record")
    except projectarchive.Problem as error:
        print(f"Its build record can't be read: {error}.", file=sys.stderr)
        return None
    if not isinstance(made, dict) or made.get("record") != buildrecord.FORMAT:
        print("Its build record isn't one this version of TextbookImprover reads.",
              file=sys.stderr)
        return None
    return made


def _listed(paths):
    shown = ", ".join(replicate.printable(p) for p in paths[:8])
    return shown + (f", and {len(paths) - 8} more" if len(paths) > 8 else "")


def replicate_build(path, label, dest):
    """--replicate: the archive at path extracted into dest (or a folder
    in the current one, deleted after), built again from its record, and
    compared with it. The exit status, as the module's description says."""
    keep = dest is not None
    work = None
    if not keep:
        work = projectpaths.mkdtemp(prefix=".replicating-", dir=os.getcwd())
        dest = os.path.join(work, "project")
    try:
        try:
            checked, made_at = archives.extract(path, dest)
        except archives.Stop as error:
            print(f"{label}: {error}", file=sys.stderr)
            return 2
        if checked.kind != "project":
            print(f"{label} isn't a project archive, so it has no build to replicate.",
                  file=sys.stderr)
            return 2
        if not os.path.isfile(os.path.join(made_at, buildrecord.NAME)):
            print(f"{label} holds no build record ({buildrecord.NAME}), so there's no build to "
                  "replicate: an archive packed after a build that ended well holds one.",
                  file=sys.stderr)
            return 2
        old = _record(made_at, buildrecord.NAME)
        if old is None:
            return 2
        if replicate.read_outside(old):
            print(f"{label}'s record is of a build in which LaTeX read outside the project "
                  "(--allow-read), which the archive can't hold, so it can't be replicated. "
                  "Nothing was built.", file=sys.stderr)
            return 2
        kept, left, notes = replicate.options(old, made_at)
        changes, env_notes = replicate.environment(old)
        when = replicate.moment(old)
        env = dict(os.environ)
        for name, value in changes.items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = value
        if when:
            env["SOURCE_DATE_EPOCH"] = when
        else:
            env.pop("SOURCE_DATE_EPOCH", None)
            notes.append("the record gives no moment, so the build is dated now")
        print(f"Replicating the build {label}'s record describes, in {os.path.relpath(made_at)}/"
              + (f", at its moment ({when})" if when else "") + ", with "
              + (" ".join(kept) if kept else "no options") + ".")
        if left:
            print("Left out, since an archive may be someone else's and a replication takes "
                  "only what changes what a build writes: " + ", ".join(left) + ".")
        for note in notes + env_notes:
            print(f"NOTE: {note}.")
        sys.stdout.flush()
        done = subprocess.run([sys.executable, os.path.join(HERE, "convert.py"), "-d", made_at]
                              + kept, env=env, stdin=subprocess.DEVNULL)
        new_path = os.path.join(projectpaths.of(made_at).run_output(), buildrecord.NAME)
        new = _record(os.path.dirname(new_path), buildrecord.NAME) \
            if os.path.isfile(new_path) else None
        if new is not None:
            differ = replicate.software_differences(old, new)
            if not differ:
                print("The software is the same as the record's.")
            else:
                print(f"The software differs from the record's in {len(differ)} value(s):")
                for what, then, now in differ[:replicate.MOST_SAID]:
                    print(f"  {what}: {then} then, {now} now")
                if len(differ) > replicate.MOST_SAID:
                    print(f"  and {len(differ) - replicate.MOST_SAID} more")
        if done.returncode != 0 or new is None:
            print(f"The build couldn't be made again: convert.py ended with exit status "
                  f"{done.returncode}.", file=sys.stderr)
            return 2
        found = replicate.compare_outputs(old, new)
        built = {k: [p for p in v if not replicate.is_report(p)] for k, v in found.items()}
        reports = sum(1 for k in ("different", "missing", "new") for p in found[k]
                      if replicate.is_report(p))
        if built["different"]:
            print(f"Different from the record's: {_listed(built['different'])}.")
        if built["missing"]:
            print(f"Not built again: {_listed(built['missing'])}.")
        if built["new"]:
            print(f"Built, and not in the record: {_listed(built['new'])}.")
        if reports:
            print(f"{reports} of the run's reports differ from the record's, are new, or are "
                  "missing; they say how a run went, the checkers' versions among it, and "
                  "aren't compared.")
        same = len(built["same"])
        if built["different"] or built["missing"]:
            print(f"Replicated in part: {same} of the "
                  f"{same + len(built['different']) + len(built['missing'])} output(s) the "
                  "record lists, the reports aside, came out the same"
                  + (f"; {os.path.relpath(made_at)}/ holds the build" if keep
                     else "; give -o to keep the build and see how it differs") + ".")
            return 1
        print(f"Replicated: each of the {same} output(s) the record lists, the reports aside, "
              "came out the same.")
        return 0
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project()
    parser = argparse.ArgumentParser(
        description="Check and extract a project archive, or any BagIt bag or RO-Crate.")
    parser.add_argument("archive", help="a .tiproj, a zipped or tarred bag, or a bag's folder")
    parser.add_argument("-o", "--output", default=None,
                        help="the folder to extract into, which mustn't hold anything "
                             "(a folder named after the bag, here)")
    parser.add_argument("--check", action="store_true", help="check it; extract nothing")
    parser.add_argument("--replicate", action="store_true",
                        help="build a project archive again from its build record, and say "
                             "whether each output came out the same (-o keeps the build)")
    args = parser.parse_args()
    label = os.path.basename(os.path.abspath(args.archive).rstrip(os.sep))
    if args.check and args.replicate:
        print("--check and --replicate: give one.", file=sys.stderr)
        return 2
    if args.replicate:
        return replicate_build(os.path.abspath(args.archive), label, args.output)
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

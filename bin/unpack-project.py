#!/usr/bin/env python3
"""
unpack-project.py -- check and extract a project archive (.tiproj), or
any BagIt bag, zipped, tarred, or as a folder, and any RO-Crate.

    python3 bin/unpack-project.py econ-1.2.tiproj            # makes ./econ-1.2/
    python3 bin/unpack-project.py econ-1.2.tiproj -o econ    # makes ./econ/
    python3 bin/unpack-project.py --check econ-1.2.tiproj    # checks it, extracts nothing
    python3 bin/unpack-project.py --replicate econ-1.2.tiproj           # builds it again
    python3 bin/unpack-project.py --replicate econ-1.2.tiproj -o again  # and keeps ./again/
    python3 bin/unpack-project.py --replicate --active-content refuse econ-1.2.tiproj
    python3 bin/unpack-project.py --replicate --trust-latex yes econ-1.2.tiproj
    python3 bin/unpack-project.py --fetch econ-1.2.tiproj    # a thin archive, completed

A project archive becomes a working folder, the project as it was packed,
which convert.py builds; any other bag is extracted whole, still a bag.
Nothing is written where the archive or its folder is refused, or where
the check finds a problem: what an archive may hold, and what it's
checked for, are in lib/bags.py and lib/archives.py. Python and PyYAML
are all extracting needs; the report reads the pages with Pandoc too.

Exits 0 when the archive is valid (and, without --check, extracted), 1
when it isn't, and 2 when it can't be read as a bag or a crate at all.

A project archive's report says what a PDF's build at --trust-latex
onlysafe would refuse of it, whether or not its targets build one
(lib/latextrust.py, the check the import and a merge make): a page's
formulas and raw LaTeX the layout list doesn't take, a file LaTeX reads
by its name, and a setting naming the book's own LaTeX. A build of the
folder is at yes, which runs the book's LaTeX where it builds a PDF or a
latex target, or holds a LaTeX book, so the report is there to read
before building one or adding files of your own; nothing is refused
for it. It reads each page with Pandoc in a sandbox, as the
import does (bubblewrap, or Landlock; --no-sandbox without one), and
where that or Pandoc can't be had, says its pages weren't read, and why.

A thin project archive lists some of its files by URL instead of
holding them, and is extracted only with --fetch, which says first which
hosts it will ask, for how much, and that each sees this computer's
address, then fetches each file into a store kept by hash
(~/.cache/textbookimprover/fetched/, or --store), checks it by the hash
the manifest gives, and lays it in at its path before the project is
checked again whole and put in place: a file whose hash differs stops
it, with no way past. The download runs in a sandbox with the network
and one folder to write, https: alone and never to a private address
(lib/fetching.py and lib/fetchnet.py); --insecure-urls takes http: and
a certificate that isn't valid, and --no-sandbox fetches where neither
bubblewrap nor Landlock can be used. Nothing of the archive is run, and
nothing is fetched without --fetch. --paranoid takes the strictest of
these options (the sandbox, https: alone, and --active-content refuse
for --replicate's build), and --dont-blame-ti the loosest, as
convert.py's presets do (lib/presets.py).

--replicate builds a project archive again from the build record it
holds (ti-build.yaml, packed after a build): it extracts it into a
folder of its own (-o, which is kept, or one in the current folder
that's deleted after), sets SOURCE_DATE_EPOCH to the moment the record gives,
and the variables that stand for a setting as it gives them, runs
convert.py there, in its sandbox, with the options of the recorded
command line that change what a build writes and loosen nothing
(lib/replicate.py), at --trust-latex onlysafe or the record's level
where that's stricter, and says how the software differs from what's
recorded and whether each output the record lists came out the same.
The archive may be someone else's, so every other option the record
names is left out, and named; --toc gives the outline the recorded
build read where the archive holds a stub of it (pack-project.py
--toc-stub), its SHA-256 checked against the record's; and
--active-content refuse adds that option to the build, so that one
whose pages, files, or template hold what can run in a reader's browser
is refused, where the record's own build didn't refuse it. It changes
nothing a build writes, so the outputs are compared as before; a
record's own --active-content strip is kept. The level is read from the
record, or an older record's command line, and is yes where it names
none. Where the replication's is stricter, a line at the start says the
build may be refused or its outputs differ, and --trust-latex given the
record's level builds it as it was built, or, where the recorded build
made no PDF, latex target, or LaTeX book, which is all the level holds,
that it changes nothing the build makes; --trust-latex names another
level, one looser than the default said at the start, and --paranoid
gives no, at which a record whose build needed TeX (a PDF, a latex
target, or a LaTeX book) stops before anything is built. Exits 0 when
every output came out the same, the run's reports aside, which say how
a run went, 1 when one differs or is missing, and 2 when the build
couldn't be made again: no record, an archive that isn't valid, a record
of a build in which LaTeX read outside the project (--allow-read), a
record whose build needed TeX replicated at --trust-latex no, or a run
that failed. That needs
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
import fetching  # noqa: E402
import limits  # noqa: E402
import presets  # noqa: E402
import projectarchive  # noqa: E402
import projectpaths  # noqa: E402
import replicate  # noqa: E402

KINDS = {"project": "project archive", "bag": "BagIt bag", "crate": "RO-Crate"}


def report(checked, label):
    """Say what the check found; True where it found no problem."""
    kind = KINDS[checked.kind]
    for warning in checked.warnings:
        print(f"WARNING: {warning}")
    if checked.kind == "project" and checked.fetchable:
        print(f"NOTE: it's a thin archive: {len(checked.fetchable)} of its files are listed "
              "by URL, to be fetched (--fetch).")
    elif checked.incomplete:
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


def trust_report(top, manifest, level="onlysafe", sandboxed=True):
    """Say what a PDF's build at level would refuse of the project at top,
    whatever its targets, as its manifest lists its files
    (latextrust.project_refused), so a book of HTML alone, whose build
    runs no TeX, is told what a PDF of it would refuse; each page read by
    Pandoc in the import's sandbox, or without one where not sandboxed
    (--no-sandbox); where that can't be had, the pages are said to be
    unread, and why. True where it refuses nothing it read."""
    import importpages
    import latextrust
    import mergeprojects
    import renaming

    def read(path):
        try:
            return renaming.read_below(top, path, mergeprojects.MOST_CHECKED)
        except (renaming.Refused, OSError) as error:
            raise importpages.Stop(f"it can't be read as a file of its own ({error})")
    found, (count, why) = latextrust.project_refused(manifest.get("files") or [], read,
                                                     level, sandboxed)
    unread = (f"Its {count} page(s) weren't read, so this says nothing of their LaTeX: "
              f"{why}.") if why else None
    if not found:
        print(f"At --trust-latex {level}, a PDF's build would refuse none of its LaTeX"
              + (" that was read." if unread else "."))
        if unread:
            print(unread)
        return not unread
    print(f"At --trust-latex {level}, a PDF's build would refuse {len(found)} thing(s) of it, "
          "whether or not its targets build one; a build of the folder runs its LaTeX (yes) "
          "where it builds a PDF or a latex target, or holds a LaTeX book, so read these "
          "before you build it or add files of your own:")
    for line in latextrust.finding_lines(found):
        print(line)
    if unread:
        print(unread)
    return False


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


def fetcher(args):
    """The fetch archives.extract completes a thin archive with, as the
    options give it, or None without --fetch: it says what it will ask of
    whom, then fetches and lays out each file."""
    if not args.fetch:
        return None

    def fetch(data, manifest):
        wanted = fetching.wanted(data, manifest)
        for line in fetching.plan_lines(wanted, args.store, args.insecure_urls):
            print(line)
        try:
            fetching.complete(data, wanted, store=args.store, sandboxed=not args.no_sandbox,
                              insecure=args.insecure_urls)
        except fetching.Stop as error:
            raise archives.Stop(str(error))
        print(f"Fetched and checked {len(wanted)} file(s).")
    return fetch


def original_outline(made_at, made, given):
    """--toc with --replicate: the outline the recorded build read (given,
    a PDF or an EPUB), put in place of what the archive holds beside the
    record, a stub (pack-project.py --toc-stub) or the outline itself,
    where its SHA-256 is the one the record gives the outline read. A
    sentence for a note, or (None, why it can't be)."""
    held = [n for n in archives.OUTLINE_NAMES
            if os.path.isfile(os.path.join(made_at, n))
            and not os.path.islink(os.path.join(made_at, n))]
    if not held:
        return None, ("the archive holds no outline beside its record, so no build of it "
                      "ordered pages by one")
    name = held[0]
    if os.path.splitext(given)[1].lower() != os.path.splitext(name)[1]:
        return None, f"it isn't {'an EPUB' if name.endswith('.epub') else 'a PDF'}, as the " \
            "outline the build read is"
    if not os.path.isfile(given):
        return None, "it isn't a file"
    read = {str(outline["sha256"]) for count, outline, _ in
            buildrecord.placed_by_options(made).values()
            if count and isinstance(outline, dict) and outline.get("sha256")}
    if buildrecord.digest(given) not in read:
        return None, "it isn't the outline the build read: its SHA-256 isn't the record's"
    shutil.copyfile(given, os.path.join(made_at, name))
    return (f"--toc: the outline the build read is used in place of the archive's {name}, "
            "its SHA-256 the record's"), None


def latex_books(top, parts):
    """The parts of parts the project at top holds a LaTeX book in
    (replicate.latex_books), from the project's conversion.yaml and each
    part's files at any depth, each read below top, never through a link,
    and no more than mergeprojects.MOST_CHECKED."""
    import mergeprojects
    import renaming
    paths = ["conversion.yaml"]
    for part in parts:
        folder = os.path.join(top, "src", str(part))
        if not replicate.PART_NAME.match(str(part)) or os.path.islink(folder):
            continue
        for here, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
            below = os.path.relpath(here, top).replace(os.sep, "/")
            paths += [f"{below}/{name}" for name in files]

    def read(path):
        try:
            return renaming.read_below(top, path, mergeprojects.MOST_CHECKED)
        except (renaming.Refused, OSError):
            return None
    return replicate.latex_books(paths, read, set(map(str, parts)))


def replicate_level(old, made_at, label, given, said, preset=None):
    """(the level the replication builds at, or None where it stops before
    building): given, the level --trust-latex or a preset gave (said, as
    the option says it), else the record's where it's stricter than
    onlysafe, else onlysafe (lib/replicate.py's replication_level). Says
    at the start where it's looser than that default, given without a
    preset (whose own warnings say so, lib/presets.py), and where it's
    stricter than the record's, that the build may be refused or its
    outputs differ, or, where the record's build made nothing the level
    holds (replicate.tex_parts), that it changes nothing; stops where it's
    no and the record's build needs TeX, saying why."""
    import latextrust
    recorded, _ = replicate.recorded_trust(old)
    default = replicate.replication_level(recorded)
    level = given or default
    said = said if given else f"{latextrust.OPTION} {level}"
    rank = replicate.LEVELS.index
    if given and not preset and rank(level) > rank(default):
        print(f"WARNING: {said} loosens a replication's default, which is "
              f"{latextrust.OPTION} {default}, since an archive may be anyone's: an option "
              "given wins over it.", file=sys.stderr)
    parts = old.get("parts") if isinstance(old.get("parts"), dict) else {}
    books = latex_books(made_at, list(parts))
    if level == "no":
        needed = replicate.needs_tex(old, books)
        if needed:
            book = any(n.endswith(", a LaTeX book") for n in needed)
            print(f"{label}'s record is of a build that needs TeX, for {_listed(needed)}, and "
                  f"{said} runs none, so it can't be replicated at that level: "
                  + (f"{latextrust.OPTION} yes runs a LaTeX book's own LaTeX"
                     if book else f"{latextrust.OPTION} onlymath or above runs TeX")
                  + ", for an archive you trust. Nothing was built.", file=sys.stderr)
            return None
    if rank(level) < rank(recorded) and not replicate.tex_parts(old, books):
        print(f"NOTE: The recorded build ran at {latextrust.OPTION} {recorded}, and this one "
              f"runs at {said}, which is stricter; the level holds only a PDF, a latex "
              "target, and a LaTeX book, and the recorded build made none, so it changes "
              "nothing this one builds.")
    elif rank(level) < rank(recorded):
        print(f"NOTE: The recorded build ran at {latextrust.OPTION} {recorded}, and this one "
              f"runs at {said}, which is stricter: where the archive holds what it refuses, "
              "the build is refused, and its outputs may differ from the record's. "
              f"{latextrust.OPTION} {recorded} builds it as it was built.")
    return level


def replicate_build(path, label, dest, differences=None, refuse_active=False, fetch=None,
                    outline=None, level=None, level_said=None, preset=None):
    """--replicate: the archive at path extracted into dest (or a folder
    in the current one, deleted after), built again from its record, and
    compared with it; outline, the original outline the record's build
    read, in place of the stub the archive holds (original_outline); of an archive with outputs, each output that
    differs left in differences (<archive>-differences in the current
    folder) as the archive holds it and as built again; refuse_active,
    --active-content refuse added to the build, as said (the option, or the
    preset that set it); level, the --trust-latex level given or a
    preset's (level_said, as said; preset, the preset given), else the
    replication's own (replicate_level). The exit status, as the module's
    description says."""
    keep = dest is not None
    # A folder of the run's own beside the build, for the archive's
    # outputs while the build makes its own; deleted after.
    work = projectpaths.mkdtemp(prefix=".replicating-", dir=os.path.dirname(
        os.path.abspath(dest)) if keep else os.getcwd())
    if not keep:
        dest = os.path.join(work, "project")
    stem = os.path.splitext(os.path.basename(path.rstrip(os.sep)))[0] or "archive"
    try:
        try:
            checked, made_at = archives.extract(path, dest, fetch=fetch)
        except archives.Stop as error:
            print(f"{label}: " + str(error), file=sys.stderr)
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
        given_note = None
        if outline:
            given_note, why = original_outline(made_at, old, outline)
            if why:
                print(f"--toc {replicate.printable(outline)}: {why}. Nothing was built.",
                      file=sys.stderr)
                return 2
        level = replicate_level(old, made_at, label, level, level_said, preset)
        if level is None:
            return 2
        kept, left, notes = replicate.options(old, made_at)
        kept += ["--trust-latex", level]
        if given_note:
            notes.append(given_note)
        recorded = kept[kept.index("--active-content") + 1] \
            if "--active-content" in kept[:-1] else None
        if refuse_active and recorded == "strip":
            # The record's build took what can run out of the pages and
            # files, which refusing it instead would change.
            notes.append(f"{refuse_active} wasn't added: the recorded build was made with "
                         "--active-content strip, which takes what can run in a reader's "
                         "browser out of the pages and files")
        elif refuse_active and recorded != "refuse":
            kept += ["--active-content", "refuse"]
        archived = None
        output = projectpaths.of(made_at).run_output()
        if os.path.isdir(output) and not os.path.islink(output):
            where = os.path.abspath(differences or stem + "-differences")
            if os.path.lexists(where):
                print(f"{replicate.printable(where)} is there already, where the outputs that "
                      "differ would be left; give --differences another folder. Nothing was "
                      "built.", file=sys.stderr)
                return 2
            # The archive's outputs set aside, so the build makes its own
            # and the two can be compared.
            archived = os.path.join(work, "archived")
            shutil.move(output, archived)
        elif differences:
            notes.append("--differences: the archive holds no outputs, only their hashes in "
                         "its record, so no copies of the outputs that differ are left")
        # A build made before the project's first packing had no manifest
        # at its top, and the colophon says whether there was one: the
        # archive's is set aside while it's built again, as the record has it.
        said_inputs = old.get("inputs") if isinstance(old.get("inputs"), dict) else {}
        manifest_at = projectpaths.of(made_at).top(archives.projectarchive.NAME)
        hidden = None
        if str(said_inputs.get("manifest")) == "none" and os.path.isfile(manifest_at):
            hidden = os.path.join(work, archives.projectarchive.NAME)
            shutil.move(manifest_at, hidden)
            notes.append(f"the recorded build had no {archives.projectarchive.NAME} at the "
                         "project's top, so the archive's is set aside while it's built again")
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
        try:
            done = subprocess.run([sys.executable, os.path.join(HERE, "convert.py"), "-d",
                                   made_at] + kept, env=env, stdin=subprocess.DEVNULL)
        finally:
            if hidden:
                shutil.move(hidden, manifest_at)
        new_path = os.path.join(projectpaths.of(made_at).run_output(), buildrecord.NAME)
        new = _record(os.path.dirname(new_path), buildrecord.NAME) \
            if os.path.isfile(new_path) else None
        differ = []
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
        aside = []
        if archived and differ:
            # With newer software the colophon, which names it, differs:
            # set aside, what else differs is what the software changed.
            held = _held(archived)
            aside = [p for p in built["different"] if p.startswith("output/")
                     and p.split("/", 1)[1] in held and replicate.colophon_only(
                         _in(archived, p, True), _in(made_at, p))]
            built["different"] = [p for p in built["different"] if p not in aside]
        reports = sum(1 for k in ("different", "missing", "new") for p in found[k]
                      if replicate.is_report(p))
        if aside:
            print(f"Different only in the colophon, which names the software: "
                  f"{_listed(aside)}.")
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
        if archived and (built["different"] or built["missing"] or aside):
            copied = _leave_differences(archived, made_at, where, built["different"]
                                        + built["missing"] + aside)
            print(f"The archive's copy and the rebuilt copy of each output that differs are in "
                  f"{replicate.printable(where)}/ (archived/ and rebuilt/, {copied} file(s)); "
                  "util/compare-output.py says how two pages differ.")
        same = len(built["same"]) + len(aside)
        if built["different"] or built["missing"]:
            print(f"Replicated in part: {same} of the "
                  f"{same + len(built['different']) + len(built['missing'])} output(s) the "
                  "record lists, the reports aside, came out the same"
                  + (f"; {os.path.relpath(made_at)}/ holds the build" if keep
                     else "; give -o to keep the build and see how it differs") + ".")
            return 1
        print(f"Replicated: each of the {same} output(s) the record lists, the reports aside, "
              "came out the same" + (", but for the colophon, which names the software"
                                     if aside else "") + ".")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _in(top, path, set_aside=False):
    """An output's file, for its path from the project's folder
    (output/...): under top, the project's folder, or, set_aside, the
    folder the archive's output/ was moved to."""
    if set_aside and path.startswith("output/"):
        path = path.split("/", 1)[1]
    return os.path.join(top, *path.split("/"))


def _held(top):
    """The paths, from the folder top, of the files under it, through no
    link: what the archive's output/ held, set aside."""
    found = set()
    for here, dirs, names in os.walk(top):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
        for name in names:
            if not os.path.islink(os.path.join(here, name)):
                found.add(os.path.relpath(os.path.join(here, name), top).replace(os.sep, "/"))
    return found


def _leave_differences(archived, made_at, where, paths):
    """Copy each output in paths, as the archive holds it (archived) and as
    built again (made_at), into where/archived/ and where/rebuilt/, at its
    path below output/. Only an output the archive's output/ holds is
    copied, since a record's paths are the archive's to give, and a file
    that isn't there, or is a link, is passed over. The number of files
    copied."""
    copied = 0
    held = _held(archived)
    for path in sorted(set(paths)):
        below = path.split("/", 1)[1] if path.startswith("output/") else path
        if below not in held:
            continue
        for source, side in ((_in(archived, path, True), "archived"),
                             (_in(made_at, path), "rebuilt")):
            if os.path.islink(source) or not os.path.isfile(source):
                continue
            target = os.path.join(where, side, *below.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(source, target, follow_symlinks=False)
            copied += 1
    return copied


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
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
    parser.add_argument("--differences", metavar="FOLDER", default=None,
                        help="with --replicate, of an archive with outputs: where to leave "
                             "the archive's copy and the rebuilt copy of each output that "
                             "differs (<archive>-differences, here)")
    parser.add_argument("--fetch", action="store_true",
                        help="fetch what a thin archive lists by URL, saying from where first, "
                             "each file checked by its hash")
    parser.add_argument("--store", metavar="FOLDER", default=None,
                        help="with --fetch: where fetched files are kept by hash "
                             "(~/.cache/textbookimprover/fetched)")
    presets.add_options(parser)
    parser.add_argument("--insecure-urls", action="store_true", default=None,
                        help="with --fetch: take http: addresses and certificates that "
                             "aren't valid; each file is still checked by its hash")
    parser.add_argument("--no-sandbox", action="store_true", default=None,
                        help="fetch (with --fetch), and read the pages for the report, where "
                             "neither bubblewrap nor Landlock can keep the download and "
                             "Pandoc from the rest of the computer")
    parser.add_argument("--toc", metavar="OUTLINE", default=None,
                        help="with --replicate: the outline the recorded build read (a PDF "
                             "or an EPUB), used in place of the stub the archive holds; its "
                             "SHA-256 must be the record's")
    parser.add_argument("--trust-latex", choices=replicate.LEVELS, default=None,
                        metavar="LEVEL",
                        help="with --replicate: how far the build trusts the book's LaTeX "
                             "(lib/latextrust.py): onlysafe by default, or the record's level "
                             "where that's stricter, since an archive may be anyone's; the "
                             "record's level builds it as it was built, and --paranoid gives "
                             "no")
    parser.add_argument("--active-content", choices=("refuse", "allow"), default=None,
                        metavar="HOW",
                        help="with --replicate: refuse builds it with --active-content "
                             "refuse, refusing one whose pages, files, or template hold what "
                             "can run in a reader's browser, since an archive may be someone "
                             "else's; allow (the default) as its record has it")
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
    # --trust-latex's default is the replication's own, which the record
    # decides (replicate_level): a preset's, or None.
    settled = presets.settle(args, {"trust_latex": None})
    # The limits first, before anything is read: the archive may come from
    # anyone (lib/limits.py).
    try:
        limits.Limits.given(args.max_memory, args.max_time, None, args.max_file_size,
                            args.max_processes).apply()
    except ValueError as error:
        print(f"{error}. Nothing was extracted.", file=sys.stderr)
        return 2
    label = os.path.basename(os.path.abspath(args.archive).rstrip(os.sep))
    if args.check and args.replicate:
        print("--check and --replicate: give one.", file=sys.stderr)
        return 2
    if "trust_latex" in settled.explicit and not args.replicate:
        print("--trust-latex is for the build --replicate makes; give it with --replicate.",
              file=sys.stderr)
        return 2
    if "active_content" in settled.explicit and not args.replicate:
        print("--active-content is for the build --replicate makes; give it with "
              "--replicate.", file=sys.stderr)
        return 2
    if args.toc and not args.replicate:
        print("--toc is the outline --replicate's build reads; give it with --replicate.",
              file=sys.stderr)
        return 2
    if args.differences and not args.replicate:
        print("--differences is where --replicate leaves the outputs that differ; give it with "
              "--replicate.", file=sys.stderr)
        return 2
    for given, name in ((args.store, "--store"),
                        ("insecure_urls" in settled.explicit, "--insecure-urls")):
        if given and not args.fetch:
            print(f"{name} is for what --fetch fetches; give it with --fetch.",
                  file=sys.stderr)
            return 2
    if "no_sandbox" in settled.explicit and args.replicate and not args.fetch:
        print("--no-sandbox is for what --fetch fetches and what the report reads, and "
              "--replicate makes no report; give it with --fetch.", file=sys.stderr)
        return 2
    for line in settled.lines():
        print(line, file=sys.stderr)
    if args.fetch and args.check:
        print("--check and --fetch: --check fetches nothing; give one.", file=sys.stderr)
        return 2
    if args.store:
        args.store = os.path.abspath(args.store)
    if args.replicate:
        return replicate_build(os.path.abspath(args.archive), label, args.output,
                               args.differences,
                               settled.named(args, "active_content")
                               if args.active_content == "refuse" else None, fetcher(args),
                               os.path.abspath(args.toc) if args.toc else None,
                               args.trust_latex, settled.named(args, "trust_latex")
                               if args.trust_latex else None, settled.preset)
    if args.check:
        work = projectpaths.mkdtemp(prefix="checking-")
        try:
            checked = archives.check(archives.opened(os.path.abspath(args.archive), work))
            valid = report(checked, label)
            if valid and checked.kind == "project" and checked.manifest:
                trust_report(os.path.join(checked.root, "data"), checked.manifest,
                             sandboxed=not args.no_sandbox)
        except archives.Stop as error:
            print(f"{label}: " + str(error), file=sys.stderr)
            return 2
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return 0 if valid else 1
    try:
        checked, made = archives.extract(os.path.abspath(args.archive), args.output,
                                         fetch=fetcher(args))
    except archives.Stop as error:
        print(f"{label}: " + str(error), file=sys.stderr)
        return 1
    report(checked, label)
    if checked.kind == "project" and checked.manifest:
        trust_report(made, checked.manifest, sandboxed=not args.no_sandbox)
    shown = os.path.relpath(made)
    if checked.kind == "project" and os.path.isdir(os.path.join(made, "output")):
        print(f"Extracted into {shown}/, the project as it was packed, with its build's outputs "
              f"in {shown}/output/, which a run won't write over: move that folder away, then "
              f"python3 bin/convert.py -d {shown} builds it.")
    elif checked.kind == "project":
        print(f"Extracted into {shown}/, the project as it was packed: python3 bin/convert.py "
              f"-d {shown} builds it.")
    else:
        print(f"Extracted into {shown}/, the bag whole.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

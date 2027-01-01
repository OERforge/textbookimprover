"""
unpacking -- what the unpackers share: where each writes (a part of a
project, book unless --part names another), a project.yaml holding a book's
metadata and its outline as contents, and unpack-report.csv. Standard
library only.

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

import atexit
import filecmp
import hashlib
import os
import re
import shutil
import sys

import bags
import licenses
import people as people_module
import sidecars
import projectpaths

P = projectpaths.of

# What a book kept in one folder has at its top, by which a folder is
# known not to be a project.
FLAT_SOURCES = (".docx", ".md", ".html", ".adoc", ".asciidoc", ".tex", ".pptx", ".odp",
                ".ppt", ".key")


# The head of a record made again, the first one gone, beside sources that
# aren't what the settings unpack to now.
MADE_AGAIN = "made again"

# The head of a record of a repository that holds one book: its slug.
ONLY_BOOK = "only book"


def record_path(out, part):
    """Where the record of what a part was unpacked to is kept."""
    return P(out).top("output", "work", "unpacked", part + ".txt")


def hashes(folder):
    """{path from folder: SHA-256} of every file under it, but what
    Windows leaves beside a file saved into WSL (name:Zone.Identifier),
    which is no file of the book's."""
    found = {}
    for directory, dirs, names in os.walk(folder):
        dirs.sort()
        for name in sorted(names):
            if name.endswith(":Zone.Identifier"):
                continue
            path = os.path.join(directory, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            digest = hashlib.sha256()
            with open(path, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    digest.update(block)
            found[os.path.relpath(path, folder).replace(os.sep, "/")] = digest.hexdigest()
    return found


def part_folders(folder, nothing="Nothing was converted."):
    """Make the folder of each part project.yaml names with a from, in a
    project that has no src/ yet: a project of settings and an upstream
    file or a repository's address alone is laid out by the first run,
    or the first fetch, so that it's a project whose output/ is the
    run's own (projectpaths.claim_output) and which one run at a time
    writes (projectpaths.lock). Nothing where the folder holds a book's
    sources itself, as a book kept in one folder does. Returns the
    parts' names, none where nothing was made. A folder that can't be
    made (a project folder that can't be written) stops the program
    (projectpaths.Refused, ending with nothing), the folders made before
    it taken away again, so a later run finds the project as it was."""
    import oerconfig
    import yaml
    project = projectpaths.of(folder)
    if os.path.lexists(project.top("src")):
        return []
    try:
        with open(project.project_file(), encoding="utf-8") as fh:
            parts = (oerconfig.safe_load(fh) or {})["project"]["parts"]
        named = [str(name) for name, value in parts.items()
                 if isinstance(value, dict) and value.get("from")
                 and projectpaths.PART_NAME.match(str(name))]
    except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError):
        return []
    try:
        flat = any(n.lower().endswith(FLAT_SOURCES)
                   for n in os.listdir(project.top()) if os.path.isfile(project.top(n)))
    except OSError:
        flat = False
    if not named or flat:
        return []
    made = []
    try:
        for wanted in [project.top("src")] + [project.top("src", name) for name in named]:
            os.mkdir(wanted)
            made.append(wanted)
    except OSError as error:
        for path in reversed(made):
            try:
                os.rmdir(path)
            except OSError:
                pass
        raise projectpaths.Refused(
            f"{wanted} couldn't be made ({error.strerror or error}), where a project keeps the "
            f"part's sources: is the project's folder one you can write? {nothing}") from None
    projectpaths.forget(folder)
    return named


def write_record(out, part, unpacker, options, source, folder=None, only_book=None):
    """Record what a part's upstream file was unpacked to: each file of
    the part's sources (or of folder, a fresh unpacking elsewhere) and
    its hash, under the unpacker, its options, the file it read, and,
    where that's a repository's commit as fetched, the commit; and
    only_book, the slug of the book of a repository that holds one, which
    needs no --book and may be given it (ONLY_BOOK). A record
    of folder that isn't what the part's sources hold says it was made
    again (MADE_AGAIN): what those were unpacked from isn't known."""
    path = record_path(out, part)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    found = hashes(folder or P(out).sources(part))
    lines = ["# What " + (source or "the part's upstream file") + " was unpacked to, for "
             "telling later what has changed in src/" + part + "/. Written by a run; "
             "deleting it is safe.",
             "# unpacker: " + str(unpacker or ""),
             "# options: " + " ".join(options or ()),
             "# from: " + str(source or "")]
    if str(source or "").startswith("output/"):
        import fetchsettings
        top = P(out).top()
        if os.path.join(top, *source.split("/")) == fetchsettings.fetched_folder(top, part):
            commit = fetchsettings.fetched_commit(top, part)
            lines += ["# commit: " + commit] if commit else []
    if only_book:
        lines.append(f"# {ONLY_BOOK}: {only_book}")
    if folder and found != hashes(P(out).sources(part)):
        lines.append(f"# {MADE_AGAIN}: from the settings, beside sources that differ")
    lines += [f"{digest}  {name}" for name, digest in sorted(found.items())]
    with projectpaths.open_below(P(out).top(), path, encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def read_record(out, part):
    """({key: value} of the record's head, {path: hash}), or None when
    there is no record. Raises projectpaths.Refused for a named pipe, a
    socket, or a device in its place, which an unpacker taken over by what
    it read can leave there: a run that opened a pipe waited for it
    without end (measured, 2026-12-29)."""
    import filekinds
    path = record_path(out, part)
    why = filekinds.special(path)
    if why:
        raise projectpaths.Refused(
            f"{path} can't be read as the record of what the part {part} was unpacked to: "
            f"{why}, and no run makes one. Delete it and run this again. Nothing was converted.")
    try:
        with open(path, encoding="utf-8") as fh:
            return parsed_record(fh.read())
    except OSError:
        return None


def parsed_record(text):
    """read_record's two, of a record's text."""
    head, found = {}, {}
    for line in text.splitlines():
        if line.startswith("# ") and ": " in line:
            key, value = line[2:].split(": ", 1)
            head.setdefault(key, value)
        elif not line.startswith("#") and "  " in line:
            digest, name = line.split("  ", 1)
            found[name] = digest
    return head, found


# How much of a part's options a message quotes: longer than any a person
# gives an unpacker, and short enough for a line. Neither a record nor
# project.yaml holds them to a length, and a project can be a stranger's.
OPTIONS_QUOTED = 200


def _quoted(options):
    """Options as a message gives them, whole to OPTIONS_QUOTED
    characters, and past that cut there, saying so."""
    said = " ".join(options) or "no options"
    if len(said) <= OPTIONS_QUOTED:
        return said
    return f"{said[:OPTIONS_QUOTED]}... (cut here, of {len(said)} characters)"


def unpacked_otherwise(head, options, commit):
    """(what a part was unpacked by, what its settings name now), each a
    list of phrases, where a record's head and the settings differ in the
    commit or in the options; two empty lists where they don't. A record
    that gives no commit says nothing of one. The order of the options
    doesn't count, nor does --update-exercises, which a run leaves out,
    nor --book where it names the only book the repository held, given or
    left out: the same is unpacked.
    All of them are compared, and _quoted gives what's said of them."""
    was, now = [], []
    then = head.get("commit") or ""
    if commit and then != commit and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", then):
        was.append(f"from the commit {then[:12]}")
        now.append(f"the commit {commit[:12]}")

    def given(words):
        return [word for word in words.split() if word != "--update-exercises"]
    before, asked = given(head.get("options", "")), given(" ".join(options))
    only = f"--book={head.get(ONLY_BOOK, '')}"

    def matter(words):
        return sorted(word for word in words if ONLY_BOOK not in head or word != only)
    if matter(before) != matter(asked):
        was.append("with " + _quoted(before))
        now.append(_quoted(asked))
    return was, now


def changed(recorded, now):
    """(added, changed, removed), each a sorted list of paths: what the
    part's sources hold now against what was unpacked."""
    return (sorted(set(now) - set(recorded)),
            sorted(n for n in now if n in recorded and now[n] != recorded[n]),
            sorted(set(recorded) - set(now)))


def outside_part(relative):
    """True where relative, a path below a part's sources made from an
    archive's own names (an EPUB's manifest, a cartridge's resources),
    would land outside that folder: an absolute path, a drive, or a ..
    among its parts, a backslash read as a slash as Windows reads one.
    The rule convert.py's extract_zip refuses an entry by."""
    name = str(relative).replace("\\", "/")
    return (not name or name.startswith("/") or "\0" in name
            or re.match(r"^[A-Za-z]:", name) is not None
            or ".." in name.split("/"))


# The kind, in an unpacker's report, of a file left out as one a program
# run in the part's folder may take for its own settings.
SETTINGS_NAME = "settings-name"
# Why a file of a name a coding assistant reads isn't written, for a
# report (bags.instruction_file).
INSTRUCTION_WHY = ("it has a name a coding assistant takes for its instructions (CLAUDE.md, "
                   "AGENTS.md, AGENT.md, GEMINI.md) when it opens a file in the folder")


def settings_names(relatives):
    """{relative: why it isn't written} for those of relatives, paths below
    a part's sources made from an archive's own names, that a program run
    in the part's folder may take for its own settings: one under a name
    beginning with a dot (.git/config, .envrc), and a file named HEAD that
    Git would take its folder for a repository by, no dot needed
    (bags.repository_heads, among those left once the dot names are out).
    An EPUB whose manifest named .git/HEAD, .git/config, and a file in
    each of .git/objects/ and .git/refs/ had them written among the
    sources, where git status ran the command its config named (measured,
    2026-12-18); a project archive refuses a dot name for the same reason
    (archives.check). And a file a coding assistant takes for its
    instructions (bags.instruction_file): a zip's CLAUDE.md and AGENTS.md
    were written among the sources, where an assistant that opens a page
    beside them is given them as instructions (measured, 2026-12-18)."""
    refused = {}
    for relative in relatives:
        if bags.dot_name(relative):
            refused[relative] = ("it's under a name beginning with a dot, which a program run "
                                 "in the folder may take for its own settings (Git's can name "
                                 "a command to run); not written")
        elif bags.instruction_file(relative):
            refused[relative] = (INSTRUCTION_WHY + "; not written")
    for relative in bags.repository_heads([r for r in relatives if r not in refused]):
        refused[relative] = ("with objects and refs beside it, or a commondir, Git would take "
                             "its folder for a repository and run what the folder's config "
                             "names; not written")
    return refused


def write_file(out, relative, data):
    """data, bytes, written to relative below the part's sources, through
    no link (projectpaths.open_below); returns the file's path. A path
    outside_part refuses, one under a name beginning with a dot, or a file
    a coding assistant takes for its instructions, raises ValueError, so
    an unpacker that didn't ask first (outside_part, settings_names)
    writes nothing outside the part, and neither of those in it."""
    if outside_part(relative):
        raise ValueError(f"{relative} would land outside the part's folder")
    if bags.dot_name(relative):
        raise ValueError(f"{relative} is under a name beginning with a dot")
    if bags.instruction_file(relative):
        raise ValueError(f"{relative} has a name a coding assistant takes for its instructions")
    dest = P(out).source(*str(relative).split("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with projectpaths.open_below(P(out).top(), dest, "wb") as fh:
        fh.write(data)
    return dest


def over_limits(label, files, total, packed=None):
    """Why an archive of files files and total bytes in all is more than
    an unpacker takes, or None: the limits a project archive is held to
    (bags.MOST_FILES, bags.MOST_BYTES), and for a tar, whose file is
    packed bytes, how far it may expand (bags.tar_expands)."""
    if files > bags.MOST_FILES:
        return f"{label} holds more than {bags.MOST_FILES} files"
    if total > bags.MOST_BYTES:
        return f"{label} holds more than {bags.MOST_BYTES >> 30} GB"
    if packed is not None and bags.tar_expands(total, packed):
        return f"{label} expands more than {bags.MOST_RATIO} times"
    return None


def zip_problem(path):
    """Why the zip at path is refused before an unpacker reads a member,
    or None: more files or bytes than over_limits takes, or a member that
    expands more than a project archive's may (bags.MOST_RATIO times, past
    bags.RATIO_FROM). These are what the zip says of its members,
    checked before any is read; bags.read_member then holds each member
    to the size its entry gives as it's read (ZipFile.read decompresses
    up to 2 GB before it does). A file that isn't a zip that can be read
    is None, left for the unpacker to say so."""
    import zipfile
    label = os.path.basename(path)
    try:
        with zipfile.ZipFile(path) as archive:
            members = [info for info in archive.infolist() if not info.is_dir()]
    except bags.UNREAD_ZIP:
        return None
    problem = over_limits(label, len(members), sum(info.file_size for info in members))
    if problem:
        return problem
    for info in members:
        if info.file_size > bags.RATIO_FROM \
                and info.file_size > bags.MOST_RATIO * max(info.compress_size, 1):
            return (f"{label} holds {info.filename}, which expands more than "
                    f"{bags.MOST_RATIO} times")
    return None


def lost_pages(archive, paths, by, notes):
    """Of the paths by names as pages, those the archive, an open zip,
    lacks, or holds and can't be read: {path: why}, each in notes. Every
    page is read, and none kept, so an unpacker knows what it can't have
    before it names a page, or writes one."""
    lost = {}
    for path in dict.fromkeys(paths):
        why = bags.member_unread(archive, path)
        if why:
            lost[path] = why
            note_unread(archive, path, why, by, notes)
    return lost


def note_unread(archive, path, why, by, notes):
    """The report's line on a file by names that the archive lacks, or
    holds and can't be read, for the reason why (bags.why_unread)."""
    if path in archive.NameToInfo:
        notes.append((path, "unreadable-in-archive", f"{why}; left out"))
    else:
        notes.append((path, "missing-from-archive",
                      f"{by} names a file the archive lacks"))


def say_lost(lost):
    """The warning on the pages lost_pages found: said while the rest are
    unpacked, since a book short of a chapter still reads as a book."""
    if lost:
        first = next(iter(lost.values()))
        print(f"WARNING: {len(lost)} page(s) couldn't be read and are left out: {first}"
              + (", and more" if len(lost) > 1 else "")
              + ". unpack-report.csv names each.", file=sys.stderr)


# In a part's folder of sources from before an unpacker writes the first
# of them until it has written the last: a file that says the folder holds
# part of a book. One is left where the unpacker was stopped, or killed.
# There, not in output/, so that it goes with what it's about: --clean
# empties output/, and whoever empties the folder takes it out too. No
# unpacker writes a book's own file under a name beginning with a dot.
UNFINISHED = ".unpacking"
UNPACKING = ("An unpacker is writing a book into this folder. If you find this file when none is\n"
             "running, it was stopped and the folder holds part of the book: a run of convert.py\n"
             "unpacks it again.\n")
# Its line for a sidecar the unpacker began to draft.
_DRAFTS = "drafts: "
# Its line where adopt-pages.py leaves it. A project names no pages a run
# could adopt again, so the person does what a run does for an unpacker.
_ADOPTING = "by: adopt-pages.py"


def _mark_text(sources):
    """What the mark in the folder sources says, read through no link."""
    import renaming
    try:
        return renaming.read_below(sources, UNFINISHED, 1 << 16).decode("utf-8", "replace")
    except renaming.Refused:
        return ""


def half_adopted(out, part):
    """None, or for a part whose folder holds some of a book's pages, since
    adopt-pages.py was stopped while it wrote them there, (a sentence that
    says so, one that says what to do). Nothing in the project says which
    pages they were, so no run can write the rest."""
    left = unfinished(out, part)
    if not left or not left[0] \
            or _ADOPTING not in _mark_text(P(out).sources(part)).splitlines():
        return None
    return (f"src/{part}/ holds part of a book: adopt-pages.py was stopped while it wrote it.",
            f"Empty src/{part}/, the hidden file {UNFINISHED} in it too, and adopt the pages "
            "again with bin/adopt-pages.py.")


def unfinished(out, part):
    """None, or for a part whose folder holds part of a book, since an
    unpacker was stopped while it wrote it (UNFINISHED): (the names of the
    files there, by their paths from it, the names of the sidecars that
    unpacker began). A link is no less there."""
    sources = P(out).sources(part)
    if not os.path.lexists(os.path.join(sources, UNFINISHED)):
        return None
    begun = [line[len(_DRAFTS):] for line in _mark_text(sources).splitlines()
             if line.startswith(_DRAFTS)]
    found = []
    for here, folders, names in os.walk(sources):
        # A link to a folder is among the folders, and isn't walked into.
        links = [name for name in folders if os.path.islink(os.path.join(here, name))]
        found += [os.path.relpath(os.path.join(here, name), sources).replace(os.sep, "/")
                  for name in names + links]
    return (sorted(name for name in found if name != UNFINISHED),
            [name for name in begun if re.match(r"[a-z][a-z-]*\.csv\Z", name)])


def _begins(path, whole):
    """Whether the file at path is the one at whole, or its beginning, as
    one is that was being written when its writer was stopped."""
    try:
        if os.path.islink(path) or not os.path.isfile(path) or not os.path.isfile(whole):
            return False
        with open(path, "rb") as one, open(whole, "rb") as other:
            for block in iter(lambda: one.read(1 << 20), b""):
                if other.read(len(block)) != block:
                    return False
    except OSError:
        return False
    return True


def not_unpacked(out, part, again):
    """Of the files an unpacker that was stopped left in a part's folder
    (unfinished), those it didn't write: each that isn't a file the same
    unpacking writes in again, a project of its own, or the beginning of
    one. A person may have put a file there since, or changed one, and
    what's found so is theirs."""
    sources, whole = P(out).sources(part), os.path.join(again, "src", part)
    return [name for name in unfinished(out, part)[0]
            if not _begins(os.path.join(sources, *name.split("/")),
                           os.path.join(whole, *name.split("/")))]


def empty_unfinished(out, part, again=None):
    """Empty a part's folder an unpacker was stopped in, its mark last, so
    that this stopped halfway leaves the mark; and take out a sidecar the
    unpacker was stopped drafting, where the one in again goes on from it,
    since one that's there is never drafted anew."""
    sources = P(out).sources(part)
    for name in unfinished(out, part)[1] if again else ():
        path = P(out).sidecar(name, part)
        whole = os.path.join(again, "sidecars", part, name)
        if _begins(path, whole) and os.path.getsize(path) < os.path.getsize(whole):
            os.remove(path)
    _emptied(sources, os.listdir(sources))


def _unmark_empty(sources):
    """As an unpacker ends: its mark taken out where there's nothing beside
    it, for one that stopped before it wrote any of the book (a page it
    refuses), which leaves the part's folder as it found it."""
    try:
        if os.listdir(sources) == [UNFINISHED]:
            os.remove(os.path.join(sources, UNFINISHED))
    except OSError:
        pass


def _emptied(sources, names):
    """Take names out of the folder sources, the mark of an unpacking last;
    a link is removed, never followed."""
    for name in sorted(names, key=lambda name: name == UNFINISHED):
        path = os.path.join(sources, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)


# The sources' folder of each part an unpacker has begun to write in this
# process, each of them empty when it began (Unpacker refuses another).
BEGUN = []


def take_out():
    """Empty again the sources' folder of each part this process began to
    unpack, and give a sentence that says so: for an unpacker a limit
    stopped (limits.held). What's half written there would be taken for
    the book by the next run, or keep the part from being unpacked again.
    A link in it is removed, never followed."""
    return emptied_again(BEGUN)


def holding(out):
    """The parts of the project in out whose sources' folder (src/NAME)
    holds anything, by name."""
    src = os.path.join(out, "src")
    try:
        return {name for name in os.listdir(src)
                if os.path.isdir(os.path.join(src, name))
                and not os.path.islink(os.path.join(src, name))
                and os.listdir(os.path.join(src, name))}
    except OSError:
        return set()


def emptied_again(folders):
    """Empty each of folders, parts' sources' folders, and give the
    sentence that says so (take_out)."""
    emptied = []
    for sources in folders:
        try:
            names = os.listdir(sources)
        except OSError:
            continue
        for name in sorted(names, key=lambda name: name == UNFINISHED):
            try:
                _emptied(sources, [name])
            except OSError:
                pass
        emptied.append(sources)
    if not emptied:
        return "Nothing was unpacked."
    return (f"{' and '.join(emptied)} {'is' if len(emptied) == 1 else 'are'} emptied again, "
            "since what was written there was part of a book. Anything else it wrote, a "
            "report or a copy in upstream/, is left.")


def started_inside(args):
    """Whether this unpacker is the one it started again inside its
    sandbox (confined): given --inside, and inside one, as the sandbox
    itself shows (sandbox.within). --inside alone, given by hand, isn't."""
    import sandbox
    return bool(getattr(args, "inside", False)) and sandbox.within() is not None


def confined(script, args, given, out, also=()):
    """An unpacker reads what may be anyone's with Python's and libxml2's
    parsers, and starts Pandoc on it, so it does its work in a sandbox, by
    hand and in a run, which unpacks a part before it starts its own:
    having read its options and nothing of what it's given, it starts
    itself again inside (sandbox.unpack_inside), where it sees the
    system's programs, TextbookImprover, and given (the files and folders
    it's to read, and also, a cache), read-only, can write out, the
    project's folder, and nothing else, and has no network. Returns the
    exit code of the unpacker inside, or None to go on here: inside
    already, its own sandbox or a run's; or given --no-sandbox, which a
    run without one gives it. Where no sandbox can be had it stops, as a
    run does. An unpacker that has something to do first asks
    sandbox_for, and then start_inside, itself."""
    kind = sandbox_for(args, given, out)
    return None if kind is None else start_inside(kind, script, given, out, also)


def sandbox_for(args, given, out):
    """The kind of sandbox this unpacker is to start itself in, which it
    says by hand, or None to go on here (confined). Stops where none can
    be had, or where given can't be shown inside or out be written."""
    import limits
    import sandbox
    if sandbox.within() is not None:
        if started_inside(args):
            # Under Landlock, the programs it starts see no /proc.
            sandbox.narrow_started()
        # Where the unpacking is done, in a sandbox or not, it's held to
        # the processor time a program may use, as what it starts is.
        limits.hold_own_time()
        return None
    by_hand = not args.from_run
    if args.no_sandbox:
        if by_hand:
            print("WARNING: --no-sandbox: this unpacking isn't sandboxed, so what it reads can "
                  "make the programs that read it open any file you can, write where you "
                  "can, and reach the network, where one of them has a fault. Use it only "
                  "for a book you trust.", file=sys.stderr)
        limits.hold_own_time()
        return None
    kind, why = sandbox.available()
    if kind is None:
        sys.exit(f"No sandbox can be had here: {why}, and the kernel has no Landlock. An "
                 "unpacker reads what it's given in a sandbox, so that a file from elsewhere "
                 "can't make the programs that read it open your files or reach the "
                 "network. Install bubblewrap (sudo apt install bubblewrap; on Ubuntu 24.04, "
                 "AppArmor's bwrap-userns-restrict profile from apparmor-profiles too), or "
                 "give --no-sandbox, for a book you trust. Nothing was unpacked.")
    refuse_folder(out, by_hand)
    left = sandbox.unpacker_shown(given)[1]
    if left:
        sys.exit(f"{left[0]} can't be shown to the unpacker in its sandbox: "
                 f"{sandbox.left_why(left[0])}. Unpack a copy of it from another folder, or "
                 "give --no-sandbox, for a book you trust. Nothing was unpacked.")
    if by_hand:
        print(sandbox.landlock_warning(why, "this unpacking is sandboxed", browser=False)
              if kind == "landlock" else
              "Unpacking in a sandbox (bubblewrap): the unpacker and the programs it starts "
              "see what you gave it, the system's programs, and nothing else of yours, write "
              "only the project's folder, and have no network.", file=sys.stderr)
    return kind


def refuse_folder(out, by_hand=True):
    """Stop where out, or None, can't be a project's folder to show an
    unpacker in its sandbox."""
    why = projectpaths.refused_root(out) if by_hand and out else None
    if why:
        sys.exit(f"{out} can't be a project's folder: {why}. Nothing was unpacked.")
    if out and os.path.lexists(out) and not os.path.isdir(out):
        sys.exit(f"{out} is a file; -o names the project's folder. Nothing was unpacked.")


def start_inside(kind, script, given, out, also=(), more=(), variables=None):
    """Start script, an unpacker, again in a sandbox of kind (sandbox_for's)
    with the options this one was given and more: its exit code. variables
    are the environment's besides those the sandbox keeps. out is made
    where it isn't there, since the sandbox shows a folder that is, and
    taken away again where the unpacker inside left it empty; None is an
    unpacker that writes nothing.

    The unpacker inside may write the project's folder whole, and what it
    read may have taken it over, so the project's folders are asked for
    links before anything's done with what it left (projectpaths.own_links).
    One that put a link in place of src/ and was then killed had this empty
    each folder where the link led, out of the project, as the part it had
    begun (measured with a stand-in, 2026-12-29)."""
    import limits
    import sandbox
    paths, _ = sandbox.unpacker_shown(given, also)
    made = bool(out) and not os.path.lexists(out)
    if made:
        os.makedirs(out)
    # The parts that hold something already: should a signal end the
    # unpacker inside, what it began is known by them.
    before = holding(out) if out else set()
    linked = projectpaths.own_links(out) if out else set()
    # A name that goes through a link, which bubblewrap makes too; of also,
    # only what's shown, since what can't be is left out without a word.
    named = [os.path.abspath(name)
             for name in list(given) + ([out] if out else [])
             + [name for name in also if sandbox.is_shown(name, paths)]
             if os.path.exists(name) and os.path.abspath(name) != os.path.realpath(name)]
    try:
        code = sandbox.unpack_inside(
            kind, [sys.executable, os.path.abspath(script), "--inside", *more] + sys.argv[1:],
            out, paths, named, variables)
        left = sorted(projectpaths.own_links(out) - linked) if out else []
        if left:
            print(_link_left(out, left), file=sys.stderr)
            return 1
        why = limits.ended_by_signal(code, "the unpacker in its sandbox")
        if why is None:
            return code
        # Killed, as the kernel kills one that goes on past its processor
        # time, it couldn't take out what it had begun, as one that hears
        # the limit's signal does (limits.held): done here, for the parts
        # it filled.
        begun = [os.path.join(out, "src", name)
                 for name in sorted(holding(out) - before)] if out else []
        print(f"ERROR: Stopped: {why}. {emptied_again(begun)}", file=sys.stderr)
        return 1
    except sandbox.Unavailable as error:
        sys.exit(f"{error}. Nothing was unpacked.")
    finally:
        if made:
            try:
                os.rmdir(out)
            except OSError:
                pass


def _link_left(out, left):
    """What to say of the links an unpacker in its sandbox left among the
    project's own folders (projectpaths.own_links)."""
    first = os.path.join(out, *left[0].split("/"))
    more = f" (and {len(left) - 1} more)" if len(left) > 1 else ""
    return (f"ERROR: Stopped: the unpacker in its sandbox left a link at {first}{more}, to "
            f"{projectpaths.shown(os.readlink(first))[:200]}, and an unpacker makes none: what "
            "it read may have had it do so. Nothing was read, written, or taken out through "
            "it. Take the link out, and don't build what's in the folder unless you know "
            "where the book came from.")


def refuse_occupied(out, part):
    """Stop where the part's folder of the project out holds something:
    part of a book, an unpacker having been stopped while it wrote it
    (UNFINISHED), or anything else. Its mark alone is an empty folder; a
    folder of the mark's name is no mark, and an unpacker that took it for
    one ended in Python's words when it went to take it out."""
    sources = os.path.join(out, "src", part)
    there = os.listdir(sources) if os.path.isdir(sources) else []
    if UNFINISHED in there and len(there) > 1:
        adopted = half_adopted(out, part)
        sys.exit(f"{sources} holds part of a book: "
                 + ("adopt-pages.py" if adopted else "an unpacker")
                 + " was stopped while it wrote it. Empty the folder, the hidden file "
                 f"{UNFINISHED} in it too, and {'adopt the pages' if adopted else 'unpack'} "
                 "again, or name another part with --part. Nothing was unpacked.")
    if there and (there != [UNFINISHED] or os.path.isdir(os.path.join(sources, UNFINISHED))):
        sys.exit(f"{sources} exists and is not empty; unpacking would mix two sets of "
                 "sources. Move or empty the folder to unpack again, or name another "
                 "part with --part. Nothing was unpacked.")


def add_part_option(parser):
    import argparse
    import limits
    # Run by hand, an unpacker gives itself a run's limits (limits.by_hand),
    # and holds itself to the time as well (sandbox_for).
    limits.add_options(parser, own_time=True)
    # convert.py's own way of starting an unpacker, in a project it holds
    # the lock of, or in a folder of its own for making the record again.
    parser.add_argument("--from-run", action="store_true", help=argparse.SUPPRESS)
    # The unpacker's own sandbox (confined): --inside is what it gives
    # itself when it starts again inside, and a run without a sandbox gives
    # it --no-sandbox.
    parser.add_argument("--no-sandbox", action="store_true",
                        help="unpack without the sandbox (bubblewrap, or Landlock) that keeps "
                             "the unpacker and the programs it starts to what it's given and "
                             "the project's folder, with no network; for a book you trust, on "
                             "a machine where neither works")
    parser.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--part", metavar="NAME", default="book",
        help="the part of the project to write (default: book). -o names the project's "
             "folder: the sources go to src/NAME/, a drafted sidecar to sidecars/NAME/, "
             "the report to output/reports/NAME/, and project.yaml to the top, with the "
             "file this was unpacked from as the part's from")


# A name the project's upstream/ takes for a file or folder copied there.
UPSTREAM_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ ()+-]*\Z")


def copied_in(out, path):
    """Whether Placed copies the file at path into the upstream/ of the
    project whose folder is out: a file outside that folder, with a name
    upstream/ takes."""
    root, real = os.path.realpath(out), os.path.realpath(path)
    if not os.path.isfile(real) or os.path.commonpath([root, real]) == root:
        return False
    name = os.path.basename(real)
    return not name.startswith(".") and bool(UPSTREAM_NAME.match(name))


def copy_folder(source, dest):
    """Copy a folder of sources to dest, which isn't there: its files and
    folders, without a link (which could lead anywhere, and would lead
    there from the copy), anything that is neither file nor folder, or
    what an unpacker never writes among a part's sources (settings_names):
    a name beginning with a dot, a version-control folder above all, a
    HEAD that makes its folder a repository to Git, and a file a coding
    assistant takes for its instructions. A Jekyll site's folder had its
    CLAUDE.md, AGENTS.md, and .claude/skills/ copied into upstream/, where
    Claude Code reads the first two once it opens a file beside them, and
    the skills once it opens one below their folder's (measured and read,
    2026-12-18); an unpacker reads none of them, so a later unpacking of
    the copy is the same. Returns how many files were copied and what was
    left out, as phrases."""
    found, folders, links, others, kept_out = [], [], 0, 0, set()
    for directory, dirs, names in os.walk(source):
        here = os.path.relpath(directory, source).replace(os.sep, "/")
        here = "" if here == "." else here + "/"
        kept_out |= {here + d for d in dirs if d.startswith(".")}
        links += sum(1 for d in dirs if os.path.islink(os.path.join(directory, d)))
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and not os.path.islink(os.path.join(directory, d)))
        folders.extend(here + d for d in dirs)
        for name in sorted(names):
            path = os.path.join(directory, name)
            if os.path.islink(path):
                links += 1
            elif not os.path.isfile(path):
                others += 1
            else:
                found.append(here + name)
    refused = settings_names(found)
    # The folders count too: extracting made each, and an empty objects/
    # and refs/ are all Git asks beside a HEAD.
    refused.update((head, "") for head in bags.repository_heads(
        [f for f in found if f not in refused], folders))
    files = 0
    for relative in found:
        if relative in refused:
            continue
        to = os.path.join(dest, *relative.split("/"))
        os.makedirs(os.path.dirname(to), exist_ok=True)
        shutil.copyfile(os.path.join(source, *relative.split("/")), to)
        files += 1
    os.makedirs(dest, exist_ok=True)
    for folder in folders:
        os.makedirs(os.path.join(dest, *folder.split("/")), exist_ok=True)
    return files, left_out_said(refused, kept_out, links, others)


def left_out_said(refused, kept_out=(), links=0, others=0):
    """What copy_folder left out, as phrases: the names it refused
    (settings_names' and the repository's heads), the folders under a dot
    name it never opened, and how many links and other things. Each of
    refused is said once, under a name beginning with a dot first, then a
    file a coding assistant reads, then a HEAD; which of the three a name
    is, is looked up in a set, since each name sought in the two lists
    before it cost the square of the names refused: 1.8 s for 20,000 empty
    files under dot names, 0.1 s now (measured, 2026-12-19)."""
    def some(paths):
        return ", ".join(paths[:5]) + (f", and {len(paths) - 5} more" if len(paths) > 5 else "")

    dotted = sorted(r for r in refused if bags.dot_name(r))
    left = []
    if kept_out or dotted:
        left.append(some(sorted(f"{name}/" for name in kept_out) + dotted)
                    + " (a name beginning with a dot)")
    told = sorted(r for r in refused if not bags.dot_name(r) and bags.instruction_file(r))
    if told:
        left.append(some(told) + " (a coding assistant takes each for its instructions)")
    named = set(dotted) | set(told)
    heads = sorted(r for r in refused if r not in named)
    if heads:
        left.append(some(heads) + " (Git would take its folder for a repository)")
    if links:
        left.append(f"{links} link(s)")
    if others:
        left.append(f"{others} thing(s) that are neither file nor folder")
    return left


class Placed:
    """Where an unpacker writes: a part of a project, whose folder out
    is. The sources go to a missing or empty src/<part>/ and nothing
    else of the project's is replaced. A settings file goes to the top
    when there is none of its name, and beside the report as a sample
    when there is; a sidecar is written only where there is none.

    upstream is the file or folder unpacked, unpacker its name among a
    part's from's, options the options given that change what's written.
    A file or a folder from outside the project is copied into upstream/
    once the unpacking is done, so the project holds what it was made
    from, and every path it was read by is inside it. Where the unpacker
    made upstream itself, a copy of the file made_from names (a web
    archive without its browser's sign-ins), it's moved there rather than
    copied, said to be that copy (copy_said), and made_from is named in
    place of its own path, which is a temporary one.

    adopting is adopt-pages.py's: the folder is marked as an unpacker's is
    until written() is called."""

    def __init__(self, out, part, upstream=None, unpacker=None, options=(),
                 from_run=False, made_from=None, adopting=False):
        self.out, self.part, self.from_run = out, part, from_run
        self.unpacker, self.options = unpacker, list(options)
        self.made_from, self.copy_said = made_from, None
        self.kept, self.copy, self.source, self.unrecorded = [], None, None, None
        # The slug of the one book a repository holds, for the record.
        self.only_book = None
        # What the record names as read, where it isn't the part's from:
        # a folder in output/, such as a repository a fetch wrote there.
        self.read_from = None
        if not part or not projectpaths.PART_NAME.match(part):
            sys.exit(f"--part {part}: a part's name is a lowercase letter, then lowercase "
                     "letters, digits, - and _ (book, for a book).")
        why = None if from_run else projectpaths.refused_root(out)
        above = None if from_run else projectpaths.inside_project(out)
        if why or above:
            sys.exit(f"{out} can't be a project's folder: "
                     + (why or f"it's among the sources or outputs of the project {above}")
                     + ". Nothing was unpacked.")
        why = projectpaths.refused_link(out, [part])
        if why:
            sys.exit(f"{why}. Nothing was unpacked.")
        if os.path.lexists(out) and not os.path.isdir(out):
            sys.exit(f"{out} is a file; -o names the project's folder. Nothing was unpacked.")
        held = sorted(os.listdir(out)) if os.path.isdir(out) else []
        if os.path.lexists(os.path.join(out, "src")):
            if not projectpaths.is_tree(out) and any(
                    not n.startswith(".") for n in os.listdir(os.path.join(out, "src"))):
                sys.exit(f"{out}/src holds files of its own, so {out} isn't a project laid "
                         "out with a folder for each part under src/. Name a new folder "
                         "with -o, or move the book there into the layout first with "
                         "util/move-to-src.py. Nothing was unpacked.")
        else:
            flat = [n for n in held if n.lower().endswith(FLAT_SOURCES)
                    and os.path.isfile(os.path.join(out, n))]
            if flat:
                sys.exit(f"{out} holds sources at its top ({', '.join(flat[:3])}"
                         + (", ..." if len(flat) > 3 else "") + "), as a book kept in one "
                         "folder does. Name a new folder with -o, or move the book there "
                         "into the layout first with util/move-to-src.py. Nothing was "
                         "unpacked.")
        sources = os.path.join(out, "src", part)
        refuse_occupied(out, part)
        if upstream:
            self._upstream(upstream)
        if from_run:
            # The run names the file itself and copies nothing.
            self.copy, self.unrecorded = None, None
        os.makedirs(sources, exist_ok=True)
        projectpaths.set_part(part, out)
        try:
            projectpaths.claim_output(out)
            if not from_run:
                projectpaths.lock(out)
        except projectpaths.Refused as exc:
            if not os.listdir(sources):
                os.rmdir(sources)
            sys.exit(str(exc).replace("Nothing was converted.", "Nothing was unpacked."))
        # What's written is named from the project's folder: the one a
        # run named, when a run started the unpacker.
        projectpaths.name_from_project(None if from_run else out, stdout=True)
        BEGUN.append(sources)
        self.mark = os.path.join(sources, UNFINISHED)
        if os.path.lexists(self.mark):
            os.remove(self.mark)
        if adopting:
            self._mark("w", "adopt-pages.py is writing a book's pages into this folder. If you "
                       "find this file when it\nisn't running, it was stopped and the folder "
                       "holds part of the book: empty the folder,\nthis file too, and adopt "
                       f"the pages again.\n{_ADOPTING}\n")
        elif unpacker:
            self._mark("w", UNPACKING)
        if adopting or unpacker:
            atexit.register(_unmark_empty, sources)

    def _mark(self, mode, text):
        """text into the mark that says the part's folder isn't whole yet
        (UNFINISHED), written before anything it speaks of."""
        with projectpaths.open_below(P(self.out).top(), self.mark, mode,
                                     encoding="utf-8") as fh:
            fh.write(text)

    def _upstream(self, upstream):
        """Settle where the part's upstream file is in the project,
        before anything is written."""
        root = os.path.realpath(self.out)
        real = os.path.realpath(upstream)
        if real != root and os.path.commonpath([root, real]) == root:
            inside = os.path.relpath(real, root).replace(os.sep, "/")
            if inside.split("/")[0].lower() == "output":
                # What a run wrote, or holds for the moment (an archive's
                # pages extracted to be unpacked), is no part's upstream.
                self.unrecorded = (f"{upstream} is in the project's output/, which a "
                                   "part's from can't name, so the part's from isn't "
                                   "written.")
                self.read_from = inside
                return
            self.source = inside
            return
        name = os.path.basename(real)
        if not os.path.isfile(real) and not os.path.isdir(real):
            self.unrecorded = (f"{upstream} is neither a file nor a folder, so it isn't "
                               "copied to the project's upstream/ and the part's from isn't "
                               "written.")
            return
        if name.startswith(".") or not UPSTREAM_NAME.match(name):
            self.unrecorded = (f"{upstream} has a name the project's upstream/ doesn't take, "
                               "so it isn't copied there and the part's from isn't written.")
            return
        dest = os.path.join(self.out, "upstream", name)
        if os.path.isdir(real):
            # A folder is copied whole or not at all: one of its name
            # there already is another copy, whose files may have changed.
            if os.path.commonpath([real, root]) == real:
                sys.exit(f"{upstream} holds the project's folder, {self.out}, so it can't "
                         "be copied into it. Name a project's folder outside it with -o. "
                         "Nothing was unpacked.")
            if os.path.lexists(dest):
                sys.exit(f"{dest} is there already: a part's upstream folder is never "
                         f"replaced or added to. Unpack from {dest} itself, or move or "
                         "rename it. Nothing was unpacked.")
            self.copy = (real, dest)
        elif os.path.lexists(dest):
            if os.path.islink(dest) or not os.path.isfile(dest) \
                    or not filecmp.cmp(real, dest, shallow=False):
                what = (f"the copy of {self.made_from} unpacking writes there"
                        if self.made_from else upstream)
                sys.exit(f"{dest} is there already and isn't {what}: a part's upstream "
                         "file is never replaced. Move or rename one of them. Nothing was "
                         "unpacked.")
        else:
            self.copy = (real, dest)
        self.source = "upstream/" + name

    @property
    def where(self):
        """The folder the sources went to, for a message."""
        return P(self.out).sources()

    def settings(self, name):
        """The path to write a settings file of this name to: the top,
        or beside the report as a sample when the project has one."""
        top = P(self.out).top(name)
        if not os.path.lexists(top):
            return top
        stem, ext = os.path.splitext(name)
        # Not -sample: the run writes a project-sample.yaml of its own there.
        sample = P(self.out).report(f"{stem}-unpacked{ext}")
        self.kept.append((name, sample))
        return sample

    def sidecar(self, name):
        """The path to write a drafted sidecar to, or None when the part
        has one of that name, which is left as it is."""
        path = P(self.out).sidecar(name)
        if os.path.lexists(path):
            self.kept.append((os.path.join("sidecars", self.part, name), None))
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if self.unpacker:
            self._mark("a+", _DRAFTS + name + "\n")
        return path

    def from_lines(self, indent=2):
        """project.yaml's lines that declare the part and what it was
        unpacked from, under project:."""
        pad = " " * indent
        lines = [f"{pad}parts:", f"{pad}  {self.part}:", f"{pad}    kind: book"]
        if self.source:
            lines += [f"{pad}    from:", f"{pad}      file: {yaml_string(self.source)}",
                      f"{pad}      unpacker: {self.unpacker}"]
            if self.options:
                lines.append(f"{pad}      options: ["
                             + ", ".join(yaml_string(o) for o in self.options) + "]")
        return lines

    def write_project(self, text):
        """Write project.yaml's text, with the part declared in it."""
        block = "\n".join(self.from_lines()) + "\n"
        if "\n  contents:" in text:
            text = text.replace("\n  contents:", "\n" + block + "  contents:", 1)
        elif "\nproject:\n" in "\n" + text:
            text = ("\n" + text).replace("\nproject:\n", "\nproject:\n" + block, 1)[1:]
        else:
            text += "project:\n" + block
        with open(self.settings(projectpaths.PROJECT_NAME), "w", encoding="utf-8") as fh:
            fh.write(text)

    def written(self):
        """The part's sources are all written: the mark that says they
        aren't is taken out."""
        if os.path.lexists(self.mark):
            os.remove(self.mark)

    def finish(self):
        """Copy the upstream file in, record what was unpacked, and say
        what was left as it was. The part's sources are all written, so
        the mark that says they aren't goes first."""
        self.written()
        write_record(self.out, self.part, self.unpacker, self.options,
                     self.source or self.read_from, only_book=self.only_book)
        if self.copy and os.path.isdir(self.copy[0]):
            files, left = copy_folder(*self.copy)
            print(f"{os.path.basename(self.copy[1])}/ copied to "
                  f"{os.path.dirname(self.copy[1])}/, the part's upstream folder: "
                  f"{files} file(s)"
                  + (f"; left out: {', '.join(left)}" if left else "") + ".")
        elif self.copy and self.made_from:
            os.makedirs(os.path.dirname(self.copy[1]), exist_ok=True)
            shutil.move(*self.copy)
            print(f"{os.path.basename(self.copy[1])} written to "
                  f"{os.path.dirname(self.copy[1])}/, the part's upstream file: "
                  + (self.copy_said or f"a copy of {self.made_from}") + ".")
        elif self.copy:
            os.makedirs(os.path.dirname(self.copy[1]), exist_ok=True)
            shutil.copyfile(*self.copy)
            print(f"{os.path.basename(self.copy[1])} copied to "
                  f"{os.path.dirname(self.copy[1])}/, the part's upstream file.")
        if self.unrecorded:
            print(self.unrecorded)
        self.say_kept()

    def say_kept(self):
        """Say what of the project's was left as it was, and the lines
        that add the part where its project.yaml was. A run that started
        the unpacker has the part in its project.yaml already, and passes
        on only notes: it's told where the settings it kept its own in
        place of were written, which is all it would otherwise hear of
        an outline the upstream file gave."""
        if self.from_run:
            for name, sample in self.kept:
                if sample:
                    print(f"NOTE: {name} is left as it is; the settings unpacking would "
                          f"have written there are in {sample}, to copy from.",
                          file=sys.stderr)
            return
        for name, sample in self.kept:
            if sample:
                print(f"{name} is there already and is left as it is; what this would have "
                      f"written is {sample}.")
            else:
                print(f"{name} is there already and is left as it is.")
        if any(name == projectpaths.PROJECT_NAME for name, _ in self.kept):
            print(projectpaths.lines(
                f"Add the part to {projectpaths.PROJECT_NAME}, under project:",
                *self.from_lines()))


def xml_name(text):
    """A project identifier has to be an XML name with no colon; a
    package's is usually a URL or a UUID."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "-",
                  re.sub(r"^[a-z]+:/*", "", text.strip())).strip("-.")
    return name if re.match(r"[A-Za-z_]", name or "") else "book-" + name


def yaml_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


# A page's name that YAML reads as itself, written bare: one that begins
# with a letter or an underscore, but for the few words that mean a
# setting's yes, no, or nothing, or that begins with a digit and has a
# letter no number is written with, and holds nothing a name can't
# (names.safe_stem).
_BARE_NAME = re.compile(r"(?!(?:true|false|yes|no|on|off|null|[yn])\Z)"
                        r"(?:[a-z_]|[0-9](?=[a-f0-9ox._-]*[g-npq-wyz]))[a-z0-9._-]*\Z", re.I)


def page_name(name):
    """A page's name as project.yaml's contents give it, quoted where YAML
    would read it as something else: 0010, an EPUB's 0010.xhtml, is eight
    to it, and 1.10 is 1.1, so a book lost its tenth chapter for want of a
    page called 8 (measured, 2026-12-30). oerconfig.SafeLoader reads one
    with no quotes as it's written too; the quotes are for any other
    reader, an earlier release's among them."""
    return name if _BARE_NAME.match(name) else yaml_string(name)


# How deep a book's contents may nest as an unpacker writes them. A
# stranger's menus, navigation, or listings nest as deep as they like, the
# readers and writers of contents call themselves at each level, and
# project.yaml takes two levels of YAML for each (oerconfig.MAX_NESTING).
# A book's nest five or six.
CONTENTS_DEPTH = 16


def contents_tree(outline, names, notes, inside_page=None):
    """The navigation's entries as a contents tree. An entry that names a
    page is that page; one with entries beneath it is a group, opened by
    its own page when it has one. An entry that points inside a page
    (a fragment, after the page has already been named, or one that
    inside_page(path, fragment), where it's given, says is past the page's
    start) is not a page and is reported: that is the split's work. An
    entry deeper than CONTENTS_DEPTH is kept at that depth, after the
    entry above it, and said."""
    tree, stack, seen, inside, deep = [], [], set(), 0, 0
    for depth, title, path, fragment in outline:
        if depth >= CONTENTS_DEPTH:
            depth, deep = CONTENTS_DEPTH - 1, deep + 1
        page = names.get(path)
        if page is None or page in seen or inside_page and inside_page(path, fragment):
            if page is not None:
                inside += 1
            node = {"title": title, "items": []}
        else:
            seen.add(page)
            node = {"title": title, "page": page, "items": []}
        del stack[depth:]
        (stack[-1]["items"] if stack else tree).append(node)
        stack.append(node)
    if deep:
        notes.append(("navigation", "contents-too-deep",
                      f"{deep} navigation entries nest more than {CONTENTS_DEPTH} "
                      f"levels deep; each is kept at the {CONTENTS_DEPTH}th, after the "
                      "entry above it"))
    if inside:
        notes.append(("navigation", "entries-inside-pages",
                      f"{inside} navigation entries point inside a page, not at its start; "
                      "pages.split_level in conversion.yaml cuts a page at its headings"))

    def prune(nodes):
        out = []
        for node in nodes:
            node["items"] = prune(node["items"])
            if "page" in node or node["items"]:
                out.append(node)
        return out
    return prune(tree), seen


def _goes_on(page, before):
    """Whether page's name says it goes on with the page named before:
    the same but for the number it ends in, as Calibre's pieces of a file
    are (book_split_003, book_split_004), or that one's with more after
    it (ch02, ch02b)."""
    def unnumbered(name):
        return name.rstrip("0123456789")
    return page.startswith(before) or (
        unnumbered(page) == unnumbered(before) and unnumbered(page) != "")


def place_unnamed(tree, order, named):
    """The contents tree with each page of order, the book's pages as
    they're read, that the navigation didn't name (named holds those it
    did) put where it's read: after the page before it, first of what a
    group holds after the group's own page, and before everything where no
    page is before it. Where the page before it is a group's last, it's in
    the group if its name says that it goes on with that page (_goes_on),
    and after the group if not. Such an entry has no title.

    A navigation needn't name every file: Calibre cuts a long chapter into
    several and names the first alone, and a title page, or a page between
    two parts, is often left out. Listed after all the rest, as they were,
    the end of every such chapter came at the end of the book (measured,
    on a book Calibre made). Returns the pages placed."""
    runs, before = {}, None
    for page in order:
        if page in named:
            before = page
        else:
            runs.setdefault(before, []).append({"page": page, "items": []})

    def placed(nodes):
        """(nodes with what follows each, what follows the last of them
        and isn't the group's)."""
        out, rest = [], []
        for node in nodes:
            out += rest
            out.append(node)
            rest = runs.get(node["page"], []) if node.get("page") else []
            if node["items"]:
                inside, after = placed(node["items"])
                node["items"], rest = rest + inside, after
        # The last one's, up to the first that doesn't go on with it.
        last = out[-1]["page"] if out and not out[-1]["items"] else None
        n = 0
        while last is not None and n < len(rest) and _goes_on(rest[n]["page"], last):
            last, n = rest[n]["page"], n + 1
        return out + rest[:n], rest[n:]
    inside, after = placed(tree)
    tree[:] = runs.get(None, []) + inside + after
    return [node["page"] for run in runs.values() for node in run]


def going_on(tree, goes_on):
    """Each page of the tree that the navigation didn't name (place_unnamed)
    and that goes_on(page, the page before it, the page the chapter they'd be
    in begins with) says is the rest of it marked as one that continues it,
    where that one is named, or is such a page itself. Returns [(page, the
    page before it)]."""
    marked, before = [], None       # the page before: (its name, its chapter's first, or None)
    waiting = list(reversed(tree))
    while waiting:
        node = waiting.pop()
        page = node.get("page")
        if page is not None:
            rest = node.get("title") is None and bool(
                before and before[1] and goes_on(page, *before))
            if rest:
                node["continues"] = True
                marked.append((page, before[0]))
            before = page, before[1] if rest else page if node.get("title") is not None else None
        elif node.get("generate"):
            before = None
        waiting += reversed(node["items"])
    return marked


def generated_contents(tree, name, title=None):
    """The entry of the tree that's the page called name made one that a run
    writes, the book's contents: with the title the navigation gives it, else
    title, else none, which is the run's own word for it. One that opens a
    group is the first of what's in it."""
    nodes = list(tree)
    while nodes:
        node = nodes.pop()
        nodes += node["items"]
        if node.get("page") != name:
            continue
        entry = {"generate": "toc", "name": name, "title": node.get("title") or title}
        if node["items"]:
            del node["page"]
            node["items"].insert(0, dict(entry, items=[]))
        else:
            node.clear()
            node.update(entry, items=[])
        return


def write_contents(nodes, lines, indent, flagged, top=True):
    """No group around the whole book: it would push every page a level
    down in the cartridge and the EPUB's contents. An entry may say its
    role and type, and an entry with generate is a page the run writes
    (a contents page), under name."""
    pad = " " * indent
    for node in nodes:
        page, items = node.get("page"), node.get("items") or []
        extra = [f"{pad}  {key}: {node[key]}" for key in ("role", "type")
                 if node.get(key)]
        if node.get("generate"):
            lines.append(f"{pad}- generate: {node['generate']}")
            if node.get("name"):
                lines.append(f"{pad}  name: {page_name(node['name'])}")
            if node.get("title") is not None:
                lines.append(f"{pad}  title: {yaml_string(node['title'])}")
            lines += extra
        elif items:
            lines.append(f"{pad}- title: {yaml_string(node['title'])}")
            if node.get("role"):
                lines.append(f"{pad}  role: {node['role']}")
            lines.append(f"{pad}  items:")
            if page:
                lines.append(f"{pad}    - page: {page_name(page)}")
                lines.append(f"{pad}      title: {yaml_string(node['title'])}")
                if node.get("type"):
                    lines.append(f"{pad}      type: {node['type']}")
            write_contents(items, lines, indent + 4, flagged, False)
        else:
            lines.append(f"{pad}- page: {page_name(page)}" + (
                "        # " + flagged[page] if page in flagged else ""))
            # One the navigation didn't name has no title (place_unnamed).
            if node.get("title") is not None:
                lines.append(f"{pad}  title: {yaml_string(node['title'])}")
            if node.get("continues"):
                lines.append(f"{pad}  continues: true")
            lines += extra


# Where a role puts a person in the settings (lib/schema-project.yaml).
# Any other relator makes a contributor in that role.
ROLE_SETTINGS = {"aut": "authors", "adp": "adapters", "edt": "editors", "fnd": "funding"}


def sort_people(found, notes):
    """The settings a package's people go under, {setting: [entry]}, from
    (element, name, role) as lib/epubsource.py reads them: a role that
    is a MARC relator, by its code or its term, puts its person where
    ROLE_SETTINGS says, or among the contributors in that role. A creator
    with no role is an author and a contributor with none is a
    contributor (ctb), as EPUB has it; a role that is no relator is
    reported and taken as no role. A name holding a control character,
    which a setting refuses, is reported and left out."""
    sorted_people = {}
    for element, name, role in found:
        if people_module.CONTROL.search(name):
            notes.append(("package", "name-not-kept",
                          f"a {element}'s name holds a control character: "
                          + repr(name[:60])))
            continue
        code = people_module.relator(role)
        if role and code is None:
            notes.append(("package", "role-not-a-relator",
                          f"{name}, a {element}, has the role {role[:40]!r}, which isn't a "
                          "MARC relator; taken as "
                          + ("an author" if element == "creator" else "a contributor (ctb)")))
        code = code or ("aut" if element == "creator" else "ctb")
        setting = ROLE_SETTINGS.get(code, "contributors")
        entry = {"name": name, "role": code} if setting == "contributors" else name
        if entry not in sorted_people.setdefault(setting, []):
            sorted_people[setting].append(entry)
    return sorted_people


def project_yaml(source, meta, tree, flagged, unnamed, title):
    """project.yaml's text. meta holds lists under title, language,
    identifier, isbn (the EPUB's), doi, publisher, description, and rights, whose first Creative
    Commons deed's address is the license's (lib/licenses.py); the
    authors' names under creator; or, in place of creator, people: the
    settings sort_people gives."""
    lines = ["# Written by " + source + "; yours to edit.", "project:",
             "  identifier: " + xml_name((meta.get("identifier") or [title])[0]),
             "  title: " + yaml_string(title),
             "  language: " + yaml_string((meta.get("language") or ["en"])[0])]
    if meta.get("isbn"):
        lines += ["  isbn:", "    epub: " + yaml_string(meta["isbn"][0])]
    for key in ("doi", "description", "publisher"):
        if meta.get(key):
            lines.append(f"  {key}: " + yaml_string(meta[key][0]))
    spdx = next((s for s in map(licenses.from_address, meta.get("rights") or []) if s), None)
    if spdx:
        lines.append(f"  license: {spdx}")
    found = meta["people"] if "people" in meta else {"authors": meta.get("creator") or []}
    for setting in ("authors", "adapters", "editors", "contributors", "funding"):
        if not found.get(setting):
            continue
        lines.append(f"  {setting}:")
        for entry in found[setting]:
            if isinstance(entry, dict):
                lines += ["    - name: " + yaml_string(entry["name"]),
                          "      role: " + entry["role"]]
            else:
                lines.append("    - " + yaml_string(entry))
    lines += ["  contents:"]
    write_contents(tree, lines, 4, flagged)
    for page in unnamed:
        lines.append(f"    - page: {page_name(page)}" + (
            "        # " + flagged[page] if page in flagged else ""))
    return "\n".join(lines) + "\n"


def write_report(path, notes, top):
    """unpack-report.csv at path, in output/ under the project's folder
    top, written through no link (projectpaths.open_below): a program a
    run started in the sandbox may have left one there."""
    with projectpaths.open_below(top, path, newline="",
                                 encoding=sidecars.CSV_ENCODING) as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(["Where", "Check", "Detail"])
        writer.writerows(notes)


def summarize(notes, out, pages, placed=None):
    if placed is not None and placed.part:
        print(f"{pages} page(s) written to {placed.where}/, a part of the project {out}/")
    else:
        print(f"{pages} page(s) and project.yaml written to {out}/")
    counts = {}
    for _where, check, _detail in notes:
        counts[check] = counts.get(check, 0) + 1
    for check, count in sorted(counts.items()):
        print(f"  {count:5d}  {check}")
    if notes:
        print(f"Details in {P(out).report('unpack-report.csv')}.")
    if placed is not None:
        placed.finish()

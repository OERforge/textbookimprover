"""A plain zip or tar of a book's files, named as a part's from and
unpacked by convert.py itself, where a package, a saved site, or a
repository has an unpacker of its own.

The archive may be anyone's, and a run unpacks a part before its sandbox
starts, so what reads one is a program of its own in a sandbox
(sandbox.python_apart): it sees the archive read-only, writes a folder
the run made for it, and has no network. The run then asks what's in that
folder what it asked of the archive's entries (files_written), and moves
it into the part's folder (place), so a run that's stopped halfway leaves
nothing there that the next would take for the book.

Run only by unpack, as plainarchive.py --inside FOLDER ARCHIVE.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys

import bags
import unpacking

# A tar, compressed or not, which a plain archive of a book's files can be
# as well as a zip.
TAR_ENDINGS = (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")
# In the folder the run makes: what the archive held, and what the program
# that read it says.
FILES, RESULT = "pages", "result.json"
# How many rows of the report the program gives, and how much of a name in
# one, an archive's names being as many and as long as it likes.
MOST_ROWS, LONGEST_NAME = 10000, 300
# The report's word for a file left out because of how its name is written.
NAME_UNREAD = "name-unreadable"


class Stopped(Exception):
    """An archive that wasn't unpacked: the message says why, to follow
    "failed: "."""


def entry_parts(name):
    """An archive entry's path as parts, None for what a system leaves
    behind (macOS's __MACOSX and ._ files, .DS_Store, Thumbs.db), or
    "unsafe" for one that would land outside the book: an absolute path,
    or one with .. in it."""
    name = name.replace("\\", "/")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if name.startswith("__MACOSX/") or (parts and (
            parts[-1] in (".DS_Store", "Thumbs.db", "desktop.ini")
            or parts[-1].startswith("._"))):
        return None
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in parts:
        return "unsafe"
    return parts


def unwrapped(entries):
    """How many leading folders every entry shares and nothing else sits
    beside ("My Book/..."), which extraction drops."""
    strip = 0
    while entries and all(len(parts) > strip + 1 for _, parts in entries) \
            and len({parts[strip] for _, parts in entries}) == 1:
        strip += 1
    return strip


def _kept_dot(parts):
    return parts[-1] == ".latexmkrc" and not any(p.startswith(".") for p in parts[:-1])


def without_settings_names(entries, strip, notes):
    """entries, [(info, parts)] of an archive's files, less those a program
    run in the book's folder may take for its own settings, which aren't
    extracted (unpacking.settings_names): one under a name beginning with
    a dot, a .git/ above all, whose config can name a command for Git to
    run, a file named HEAD that Git would take its folder for a
    repository by, and a file a coding assistant takes for its
    instructions (CLAUDE.md, AGENTS.md). A zip whose book held a .git/ had
    it written among the sources, and one holding a CLAUDE.md had it
    written beside the pages (measured, 2026-12-18). notes gets a row for
    each dot name at the place it begins, with how many files it held,
    since a folder zipped with its repository holds thousands, and one
    for each HEAD and each instruction file. A LaTeX book's .latexmkrc
    beside its sources is kept: a run reads it only with
    --trust-latexmkrc."""
    relative = {id(info): "/".join(parts[strip:]) for info, parts in entries}
    refused = unpacking.settings_names(
        [relative[id(info)] for info, parts in entries if not _kept_dot(parts[strip:])])
    dotted, kept = {}, []
    for info, parts in entries:
        why = refused.get(relative[id(info)])
        if why is None or _kept_dot(parts[strip:]):
            kept.append((info, parts))
            continue
        first = next((i for i, p in enumerate(parts) if p.startswith(".")), None)
        if first is None:
            notes.append(("/".join(parts), unpacking.SETTINGS_NAME,
                          why.replace("not written", "not extracted")))
        else:
            shown = "/".join(parts[:first + 1]) + ("/" if len(parts) > first + 1 else "")
            dotted[shown] = dotted.get(shown, 0) + 1
    for shown, count in sorted(dotted.items()):
        notes.append((shown, unpacking.SETTINGS_NAME,
                      f"{count} file(s) under a name beginning with a dot, which a program "
                      "run in the folder may take for its own settings (Git's can name a "
                      "command to run); not extracted"))
    return kept


def _writable(path):
    """Whether path can be a file's name everywhere a run writes it: in
    UTF-8, which a tar made on an older system needn't have (tarfile
    gives such a name's bytes as lone surrogates), with no NUL."""
    try:
        path.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\0" not in path


def _write(entries, notes, into, opened):
    """The files of entries, [(info, parts)], written into into, but for
    those left out, each with its row in notes; opened(info) gives a
    file's bytes to read."""
    strip = unwrapped(entries)
    named = []
    for info, parts in entries:
        if _writable("/".join(parts[strip:])):
            named.append((info, parts))
        else:
            notes.append(("/".join(parts), NAME_UNREAD,
                          "its name isn't UTF-8, or holds a NUL; not extracted"))
    for info, parts in without_settings_names(named, strip, notes):
        dest = os.path.join(into, *parts[strip:])
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with opened(info) as source, open(dest, "wb") as out:
            shutil.copyfileobj(source, out)
    return notes


UNSAFE = ("unsafe-path", "would land outside the book; not extracted")
NOT_A_FILE = ("not-a-file", "a link or a special file, not a file; not extracted")


def extract_zip(path, into):
    """A plain zip's files, written into into. Folders that wrap everything
    ("My Book/...") are dropped, so the sources sit at the top where
    convert.py finds them; what macOS and Windows leave behind is left out;
    and an entry that would land outside the book -- an absolute path, or
    one with .. in it -- is refused rather than written. One holding more
    than a project archive may (unpacking.zip_problem) raises Stopped
    before anything is written. Returns the report's rows."""
    import zipfile
    problem = unpacking.zip_problem(path)
    if problem:
        raise Stopped(f"{problem}, more than a run unpacks")
    notes, entries = [], []
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            parts = entry_parts(info.filename)
            if parts == "unsafe":
                notes.append((info.filename, *UNSAFE))
                continue
            if info.is_dir() or not parts:
                continue
            # A link, which a zip made on Unix can hold, as a tar can: its
            # target is a path on someone else's machine, not a file.
            if stat.S_ISLNK(info.external_attr >> 16):
                notes.append((info.filename, *NOT_A_FILE))
                continue
            entries.append((info, parts))
        return _write(entries, notes, into, archive.open)


def extract_tar(path, into):
    """A tar's files, compressed or not, written into into as a zip's are
    (extract_zip). Only files: a link, a device, or a pipe is nothing a
    book is made of, and a link could point anywhere, so each is left out
    and reported. One holding more files or bytes than a project archive
    may (unpacking.over_limits), or more entries of any kind than it may
    files, raises Stopped as soon as its headers say so, before anything
    is written. Returns the report's rows."""
    import tarfile
    label = os.path.basename(path)
    notes, entries = [], []
    files = total = 0
    with tarfile.open(path) as archive:
        for count, info in enumerate(archive, 1):
            problem = None
            if info.isfile():
                files, total = files + 1, total + info.size
                problem = unpacking.over_limits(label, files, total, os.path.getsize(path))
            if not problem and count > bags.MOST_FILES:
                # Folders and links have no bytes to count, and pack to
                # nearly nothing.
                problem = f"{label} holds more than {bags.MOST_FILES} entries"
            if problem:
                raise Stopped(f"{problem}, more than a run unpacks")
            parts = entry_parts(info.name)
            if parts == "unsafe":
                notes.append((info.name, *UNSAFE))
                continue
            if info.isdir() or not parts:
                continue
            if not info.isfile():
                notes.append((info.name, *NOT_A_FILE))
                continue
            entries.append((info, parts))
        return _write(entries, notes, into, archive.extractfile)


def _shown(text):
    """A name or a reason for the report, on one line, printable, and no
    longer than LONGEST_NAME; a byte that isn't UTF-8 as \\xe9."""
    return bags._shown(re.sub("[\udc80-\udcff]", lambda m: f"\\x{ord(m[0]) - 0xdc00:02x}",
                              str(text)), LONGEST_NAME)


def extract(path, into):
    """The archive at path, a tar by its name or a zip, written into into,
    a folder that's there and empty, and the report's rows, MOST_ROWS at
    most and one that counts the rest. Raises Stopped where it isn't one,
    is damaged, or holds more than a run unpacks, or where a limit is
    reached."""
    import tarfile
    import limits
    a_tar = path.lower().endswith(TAR_ENDINGS)
    why = None
    try:
        notes = (extract_tar if a_tar else extract_zip)(path, into)
    except (tarfile.TarError, MemoryError, ValueError, OverflowError,
            *bags.UNREAD_ZIP) as error:
        why = limits.reached(error)
        if why is None and isinstance(error, OSError) and error.errno:
            why = f"it can't be unpacked here ({error.strerror})"
        elif why is None:
            why = "it isn't a tar, or it's damaged" if a_tar else bags.why_unread(error)
    if why is not None:
        raise Stopped(_shown(why))
    rows = [[_shown(name), check, _shown(detail)] for name, check, detail in notes[:MOST_ROWS]]
    if len(notes) > MOST_ROWS:
        rows.append(["", "more", f"{len(notes) - MOST_ROWS} more left out, not listed"])
    return rows


def files_written(top):
    """The files in top, by their paths from it with / between names.
    Raises Stopped for what extract writes none of: a link, or anything
    but a file or a folder, a file under another name as well, and a name
    a program may take for its own settings; and where top itself is no
    folder any more. The program that wrote them read an archive that may
    be anyone's, so what it left is asked, where its word would do for an
    archive it only read."""
    found = []
    # The folder itself first: the program can write the folder around it,
    # and a link in its place would be walked, and another folder's files
    # moved into the part as the archive's (measured, 2026-12-28).
    if not stat.S_ISDIR(os.lstat(top).st_mode):
        raise Stopped("the program that read it left a link or a file in place of the "
                      "folder it was to fill")

    def fault(error):
        raise error
    for here, folders, names in os.walk(top, onerror=fault):
        for name in folders + names:
            path = os.path.join(here, name)
            status = os.lstat(path)
            relative = os.path.relpath(path, top).replace(os.sep, "/")
            if stat.S_ISDIR(status.st_mode):
                continue
            if not stat.S_ISREG(status.st_mode) or status.st_nlink > 1:
                raise Stopped(f"the program that read it left {_shown(relative)}, a link or "
                              "a special file, which it writes none of")
            found.append(relative)
    held = [name for name in found if not _writable(name)] or list(unpacking.settings_names(
        [name for name in found if not _kept_dot(name.split("/"))]))
    if held:
        raise Stopped(f"the program that read it left {_shown(held[0])}, a name it writes "
                      "none of")
    return found


def _rows(work):
    """What the program run apart said (RESULT), read as data: the report's
    rows, or Stopped with its reason."""
    import renaming
    try:
        said = json.loads(renaming.read_below(work, RESULT).decode("utf-8"))
    except (renaming.Refused, ValueError, RecursionError):
        said = None
    if not isinstance(said, dict):
        raise Stopped("the program that read it left nothing to say what it did")
    if said.get("why"):
        raise Stopped(_shown(said["why"]))
    rows = said.get("rows")
    return [[_shown(cell) for cell in row] for row in rows[:MOST_ROWS + 1]
            if isinstance(row, list) and len(row) == 3] if isinstance(rows, list) else []


def unpack(path, work, kind, seconds=None):
    """The archive at path unpacked into work's FILES, work being a folder
    of the caller's own, and the report's rows. By a program run apart in
    the sandbox kind, "bwrap" or "landlock", for no longer than seconds,
    or here with None, a run with no sandbox. Raises Stopped."""
    import filekinds
    import sandbox
    # A pipe opens, and never ends where nobody writes to it.
    why = filekinds.special(path)
    if why:
        raise Stopped(why)
    into = os.path.join(work, FILES)
    os.makedirs(into)
    if kind is None:
        rows = extract(path, into)
        files_written(into)
        return rows
    command = [os.path.realpath(sys.executable), os.path.abspath(__file__), "--inside",
               os.path.realpath(work), os.path.realpath(path)]
    try:
        code, said = sandbox.python_apart(command, work, kind, seconds, also=[path])
    except subprocess.TimeoutExpired:
        raise Stopped(f"it took longer than the {seconds} seconds a program may (--max-time)") \
            from None
    if code != 0:
        lines = [line for line in (said or "").splitlines() if line.strip()]
        raise Stopped("the program that read it stopped"
                      + (f" ({_shown(lines[-1])})" if lines else ""))
    rows = _rows(work)
    try:
        files_written(into)
    except OSError as error:
        raise Stopped(f"what it held can't be read ({error.strerror})") from None
    return rows


def place(work, sources):
    """What unpack wrote, moved into sources, the part's folder, which
    holds nothing, made if it isn't there. By names at its top, each moved
    at once on one file system, and the lot taken out again where that
    stops halfway, for a disk that's full or a run told to stop. A run
    killed outright takes nothing out, so the folder holds an unpacker's
    mark (unpacking.UNFINISHED) from before the first is moved until the
    last is, and the next run unpacks the archive again. Raises Stopped."""
    os.makedirs(sources, exist_ok=True)
    mark = os.path.join(sources, unpacking.UNFINISHED)
    begun = []
    try:
        with open(os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666), "w",
                  encoding="utf-8") as fh:
            begun.append(mark)
            fh.write(unpacking.UNPACKING)
        # A folder still, as files_written found it: no link is moved from.
        if not stat.S_ISDIR(os.lstat(os.path.join(work, FILES)).st_mode):
            raise NotADirectoryError(20, "Not a directory")
        for name in sorted(os.listdir(os.path.join(work, FILES))):
            begun.append(os.path.join(sources, name))
            shutil.move(os.path.join(work, FILES, name), begun[-1])
        os.remove(mark)
    except BaseException as error:
        # The mark last, should this be stopped as well.
        for path in reversed(begun):
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            elif os.path.lexists(path):
                os.remove(path)
        if isinstance(error, OSError):
            raise Stopped(f"it can't be written into the part's folder ({error.strerror})") \
                from None
        raise


def inside(work, path):
    """The program unpack runs apart: the archive at path into work's
    FILES, and what came of it into RESULT."""
    try:
        said = {"rows": extract(path, os.path.join(work, FILES))}
    except Stopped as why:
        said = {"why": str(why)}
    with open(os.path.join(work, RESULT), "w", encoding="utf-8") as fh:
        json.dump(said, fh)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--inside":
        inside(sys.argv[2], sys.argv[3])
    else:
        sys.exit("plainarchive.py --inside FOLDER ARCHIVE: convert.py runs it.")

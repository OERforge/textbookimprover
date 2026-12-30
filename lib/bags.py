"""
bags -- BagIt bags (RFC 8493): writing one as the zip a project archive
is, unpacking a zipped or tarred one into a folder with nothing let
through that could land outside it, and checking a bag in a folder,
whoever made it. Standard library only.

    import bags
    bags.write_zip(target, top, payload, info)     # a project archive
    folder = bags.unpack(archive, into)            # a new folder, checked as it's written
    found = bags.check(bags.bag_root(folder))      # Found(problems, incomplete, ...)

WRITING

A bag is one folder, named top, holding bagit.txt, bag-info.txt, the
payload in data/, a payload manifest in SHA-256 and one in SHA-512
(BagIt's default), and a tag manifest in each, which lists the other
files beside data/ with their hashes. Every path is in Unicode NFC, with
% and line ends percent-encoded as BagIt writes them, and the lines of
each manifest are sorted by the paths' UTF-8 bytes, so that the same
payload makes the same manifests. The zip's members are dated as
lib/archivedates.py dates them, by the moment given, and are written
in that order too, so the same payload under the same moment makes the
same bytes.

UNPACKING

What arrives is data someone else wrote. A zip or a tar, compressed or
not, is written into a new folder only after every name is read and
found to be a relative path of printable names in NFC, with no . or ..,
no backslash, and no name twice, even in another normalization; no
link, device, or pipe; nothing encrypted; no more than MOST_FILES files
or MOST_BYTES bytes in all, a zip's member no more than MOST_RATIO times
its compressed size, and a tar's members together no more than that many
times its file (tar_expands); no path longer than LONGEST_PATH characters
or deeper than DEEPEST. A tar is read once, as a stream, so a compressed
one is never expanded past what its headers say. Any of those refuses
the whole archive, writing nothing: a project archive missing a file
isn't the project. Each file is written through a new name that a link
can't stand in for (O_EXCL, O_NOFOLLOW), and the folder is put in place
only when every file is in it.

CHECKING

check() reads a bag in a folder as RFC 8493 has it: bagit.txt, its
version and encoding; each payload manifest and tag manifest in an
algorithm hashlib has, every file each names hashed and compared; every
payload file in every payload manifest, and no manifest naming a file
outside data/; Payload-Oxum where bag-info.txt gives it; and fetch.txt's
files, which a bag may not hold yet, making it incomplete rather than
invalid; what fetch.txt lists is returned, each line's URL, size, and
path, for a reader that knows how to complete the bag (a project
archive's, lib/archives.py and lib/fetching.py). A bag whose only manifests are MD5 or SHA-1 is said to be one.
A link in the folder is a problem, since what it leads to isn't the
bag's.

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

import collections
import collections.abc
import contextlib
import copy
import hashlib
import os
import re
import shutil
import stat
import tarfile
import unicodedata
import zipfile
import zlib

try:
    import lzma
except ImportError:     # a Python built without it, whose zipfile doesn't unpack it
    lzma = None

import archivedates
import filekinds

BAGIT_VERSION = "1.0"
# The algorithms a bag is written with, SHA-512 being BagIt's default and
# SHA-256 the one TextbookImprover's manifest gives.
WRITTEN = ("sha256", "sha512")
# BagIt's names for algorithms, as a manifest's file is named: those
# hashlib has always.
KNOWN = ("md5", "sha1", "sha224", "sha256", "sha384", "sha512")
WEAK = ("md5", "sha1")
TAG_FILES_FIRST = ("bagit.txt", "bag-info.txt")
CHUNK = 1 << 20

# What unpacking takes, at most.
MOST_FILES = 200000
MOST_BYTES = 16 << 30
MOST_RATIO = 1000
RATIO_FROM = 1 << 20
LONGEST_PATH = 1024
LONGEST_NAME = 255
DEEPEST = 64
# A tag file read whole (bagit.txt, bag-info.txt, a manifest) is no larger.
LONGEST_TAG = 64 << 20
# What reading a zip that isn't one, or one of its members, raises: zipfile's
# own errors, a decompressor's, a member that's encrypted (RuntimeError)
# or packed a way Python doesn't unpack (NotImplementedError), and a name
# marked as UTF-8 that isn't (UnicodeError), in the zip's directory or in
# the member's own header.
UNREAD_ZIP = (OSError, zipfile.BadZipFile, zlib.error, EOFError, RuntimeError,
              NotImplementedError, UnicodeError) + ((lzma.LZMAError,) if lzma else ())


class Refused(Exception):
    """An archive unpack() won't write, or a bag write_zip() won't make:
    the message says why."""


class Unread(ValueError):
    """A stranger's package, or a file in one, that can't be read: the
    message says which and why, in words that follow "can't be read as an
    EPUB: "."""


Found = collections.namedtuple("Found", "problems incomplete warnings info payload fetch files",
                               defaults=((),))


def nfc(path):
    return unicodedata.normalize("NFC", path)


def encode(path):
    """A path as a manifest's line writes it: %, CR, and LF encoded."""
    return path.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def decode(path):
    """A manifest's path as the file's: %0D, %0A, and %25 decoded, the
    only encodings BagIt makes."""
    return re.sub(r"%(0[dD]|0[aA]|25)",
                  lambda m: {"0d": "\r", "0a": "\n", "25": "%"}[m.group(1).lower()], path)


def manifest_text(hashes):
    """A manifest's text from {path: hexadecimal digest}: a line each,
    sorted by the path's UTF-8 bytes."""
    return "".join(f"{hashes[p]}  {encode(p)}\n"
                   for p in sorted(hashes, key=lambda p: p.encode("utf-8")))


# -- writing ------------------------------------------------------------------

def _hash_file(path):
    found = {name: hashlib.new(name) for name in WRITTEN}
    size = 0
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            size += len(block)
            for one in found.values():
                one.update(block)
    return size, {name: one.hexdigest() for name, one in found.items()}


def _hash_bytes(data):
    return len(data), {name: hashlib.new(name, data).hexdigest() for name in WRITTEN}


def info_text(info):
    """bag-info.txt from [(label, value)]: a line each, a value's line
    ends made spaces, as BagIt's continuation lines would have to be
    indented."""
    lines = []
    for label, value in info:
        value = " ".join(str(value).split())
        if value:
            lines.append(f"{label}: {value}\n")
    return "".join(lines)


def write_zip(target, top, payload, info, environ=None, seconds=None, fetched=()):
    """The bag, as a zip at target: one folder, top, holding data/ with
    payload, [(path in data/, file's path or bytes)], and the tag files,
    bag-info.txt from info, [(label, value)], with Payload-Oxum and
    Bag-Size added. fetched, [(path in data/, URL, file's path or
    bytes)], are files the bag lists and doesn't hold: hashed for its
    manifests, counted in Payload-Oxum, and each a line of fetch.txt
    (URL, size, path), as RFC 8493 has a bag leave a file to be fetched.
    Members dated by seconds where given, else as archivedates dates
    them. Written through a new file beside target, so a link at target
    is replaced and a half-written zip never left. Returns {path in
    data/: (size, {algorithm: digest})}, each file hashed as it was read
    for the zip, a fetched file as it was read to be hashed."""
    if environ is None:
        environ = dict(os.environ)
    if seconds is not None:
        environ = dict(environ, SOURCE_DATE_EPOCH=str(int(seconds)))
    names = [nfc(path) for path, _ in payload]
    left = [(nfc(path), url, source) for path, url, source in fetched]
    if len(set(names + [n for n, _, _ in left])) != len(names) + len(left):
        raise Refused("two files of the payload have one name")
    folder = os.path.dirname(os.path.abspath(target))
    import projectpaths
    fd, temporary = projectpaths.mkstemp(prefix=".packing-", suffix=".zip", dir=folder)
    hashed = {}
    try:
        with os.fdopen(fd, "wb") as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED,
                                                          allowZip64=True) as archive:
            ordered = sorted(zip(names, payload), key=lambda item: item[0].encode("utf-8"))
            for name, (_, source) in ordered:
                member = f"{top}/data/{name}"
                if isinstance(source, (bytes, bytearray)):
                    archivedates.write_bytes(archive, member, bytes(source), environ)
                    hashed[name] = _hash_bytes(bytes(source))
                    continue
                info_ = archivedates.zip_info(member, source, environ)
                digests = {n: hashlib.new(n) for n in WRITTEN}
                size = 0
                fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                             | getattr(os, "O_BINARY", 0))
                with os.fdopen(fd, "rb") as fh, archive.open(info_, "w", force_zip64=True) as out:
                    for block in iter(lambda: fh.read(CHUNK), b""):
                        size += len(block)
                        for one in digests.values():
                            one.update(block)
                        out.write(block)
                hashed[name] = (size, {n: one.hexdigest() for n, one in digests.items()})
            fetch_lines = []
            for name, url, source in sorted(left, key=lambda item: item[0].encode("utf-8")):
                if isinstance(source, (bytes, bytearray)):
                    hashed[name] = _hash_bytes(bytes(source))
                else:
                    hashed[name] = _hash_file(source)
                fetch_lines.append(f"{url} {hashed[name][0]} {encode('data/' + name)}\n")
            octets = sum(size for size, _ in hashed.values())
            tags = collections.OrderedDict()
            tags["bagit.txt"] = (f"BagIt-Version: {BAGIT_VERSION}\n"
                                 "Tag-File-Character-Encoding: UTF-8\n").encode("utf-8")
            tags["bag-info.txt"] = info_text(
                list(info) + [("Payload-Oxum", f"{octets}.{len(hashed)}"),
                              ("Bag-Size", human_size(octets))]).encode("utf-8")
            if fetch_lines:
                tags["fetch.txt"] = "".join(fetch_lines).encode("utf-8")
            for algorithm in WRITTEN:
                tags[f"manifest-{algorithm}.txt"] = manifest_text(
                    {"data/" + p: d[algorithm] for p, (_, d) in hashed.items()}).encode("utf-8")
            for algorithm in WRITTEN:
                tags[f"tagmanifest-{algorithm}.txt"] = manifest_text(
                    {name: hashlib.new(algorithm, data).hexdigest()
                     for name, data in tags.items()
                     if not name.startswith("tagmanifest-")}).encode("utf-8")
            for name, data in tags.items():
                archivedates.write_bytes(archive, f"{top}/{name}", data, environ)
        # A new file is its owner's alone; the archive is for handing on,
        # so it's given the mode the umask allows, as any file written.
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(temporary, 0o666 & ~mask)
        os.replace(temporary, target)
    except BaseException:
        if os.path.lexists(temporary):
            os.remove(temporary)
        raise
    return hashed


def human_size(octets):
    """A size as bag-info.txt's Bag-Size gives one: 12.3 MB."""
    for unit, scale in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if octets >= scale:
            return f"{octets / scale:.1f} {unit}"
    return f"{octets} bytes"


# -- unpacking ----------------------------------------------------------------

# What a file system may leave out of a name before it compares it with
# another: HFS+ passes over these characters wherever they stand, so a
# name with one in it finds the file without it. The list is Git's own,
# which reads a tree's names so before it takes one for .git
# (next_hfs_char in its utf8.c, read at 2.98-rc2, 2026-12-19); none was
# tried on such a file system here.
PASSED_OVER = dict.fromkeys([0x200c, 0x200d, 0x200e, 0x200f, *range(0x202a, 0x202f),
                             *range(0x206a, 0x2070), 0xfeff])


def dot_name(path):
    """True where a name in path, a file's from an archive's top with /
    between its names, begins with a dot: a name a program run in the
    folder extracted may take for its own settings, as Git takes .git,
    whose config can name a command to run. A character a file system
    passes over (PASSED_OVER) before the dot doesn't hide it."""
    return any(name.translate(PASSED_OVER).startswith(".")
               for name in str(path).replace("\\", "/").split("/"))


# The names a coding assistant takes a file for its instructions by, in
# the folder it was started in or above it, and in a folder below once it
# reads a file there: Claude Code's CLAUDE.md and CLAUDE.local.md, and its
# AGENTS.md where a folder has no CLAUDE.md (since 2.1.277); Codex's
# AGENTS.md and AGENTS.override.md; Gemini CLI's GEMINI.md (each tool's
# documentation, read 2026-12-18). Each tool's other files are under a
# name beginning with a dot (.claude/, .cursor/, .github/), dot_name's; a
# skill's SKILL.md is read only inside one, or in a plugin's folder,
# which a dot name marks too. And two more that Devin's command-line
# tool reads in any folder as it reads AGENTS.md, AGENT.md and
# AGENTS.local.md, the first of which Zed reads too at a project's top
# (each tool's documentation, read 2026-12-19). Compared as a file system
# that folds a name finds them (folded).
INSTRUCTION_NAMES = ("agent.md", "agents.md", "agents.local.md", "agents.override.md",
                     "claude.md", "claude.local.md", "gemini.md")


def folded(name):
    """name as a file system that folds names may compare it, so that two
    names it would take for one file come out the same: without the
    characters HFS+ passes over (PASSED_OVER), without the dots and spaces
    at its end, which NTFS drops (the note above is_ntfs_dotgit in Git's
    path.c, read at 2.98-rc2, 2026-12-19), and without case, by way of its
    capitals too: Unicode gives a dotless i the capital I and a long s
    the capital S, and a file system that compares names by their
    capitals would take either for the letter (a precaution: which file
    system does wasn't read or tried). Wider than any one file system:
    it's for refusing a name, never for finding a file."""
    return name.translate(PASSED_OVER).rstrip(". ").upper().casefold()


def instruction_file(path):
    """True where the last name in path, a file's from an archive's top
    with / between its names, is one a coding assistant takes for its
    instructions (INSTRUCTION_NAMES), or one a file system may find as it
    (folded): a book from someone else that put one among a project's
    files would instruct the assistant of whoever works on it."""
    return folded(str(path).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]) \
        in INSTRUCTION_NAMES


def written_stem(stem, extension, taken=(), empty="page", numbers=None):
    """(the stem to write a file under, why it isn't stem or ""), for a
    file TextbookImprover names itself, with extension after it, from a
    name in someone else's book: a page an unpacker or a target writes as
    Markdown, whatever the book called it. An unpacker's rule for a file
    is asked of the book's own name for it (unpacking.settings_names),
    and a name made here needs asking too: a Jekyll site's CLAUDE.markdown
    was written as CLAUDE.md, and a target written as Markdown gave a
    page named CLAUDE.html the same name (measured, 2026-12-19). So the
    stem loses the dots at its start (dot_name; empty where nothing is
    left), gets "-page" after it where it and extension make a file a
    coding assistant takes for its instructions (instruction_file), and
    where either changed it, a number while taken, the stems already
    given, holds it. A stem that needs neither comes back as it is,
    whatever taken holds.

    numbers, {a changed stem: the number its next search begins at}, is
    kept by a caller that names many files with one taken, adding each
    name given to it, so a stem's number goes on from the last one given:
    begun at 2 each time, 8,000 pages that come to one name took 4.2 s,
    the square of them (measured, 2026-12-21), as a Word file's kept media
    had (convert.kept_names)."""
    plain, why = stem, ""
    if dot_name(stem):
        why = "written without the dot its name began with"
        plain = stem.translate(PASSED_OVER).lstrip(".") or empty
    if instruction_file(plain + extension):
        why = (why + ", and " if why else "") + (
            f"written under another name, since a coding assistant takes a file named "
            f"{plain}{extension} for its instructions")
        plain = plain.rstrip(". ") + "-page"
    if not why:
        return stem, ""
    base = plain
    n = 2 if numbers is None else numbers.get(base, 2)
    while plain in taken:
        plain, n = f"{base}-{n}", n + 1
    if numbers is not None:
        numbers[base] = n
    return plain, why


def repository_heads(files, folders=()):
    """The paths among files that Git would take their folder for a
    repository by, sorted: a file named HEAD that has beside it folders or
    files named objects and refs, or a file named commondir, which names
    where those are. files and folders are paths from one top, / between
    their names; folders, those that may hold no file (a zip can hold a
    folder alone, and extracting makes it).

    Git needs no .git to take a folder so (is_git_directory, in its
    setup.c): any command run in such a folder, or below it, reads the
    folder's config, which can name a command for git status to run
    (core.fsmonitor), unless the person's safe.bareRepository is
    "explicit", which isn't Git's default. Git 2.43 ran one in a folder
    extracted from a project archive whose names passed every other rule
    here (measured, 2026-12-18). A shell's prompt or an editor may run git
    status unasked. So an archive from elsewhere is held to this as it is
    to dot names: without the HEAD the folder isn't a repository. Names
    are compared as a file system that folds names may compare them
    (folded), a folder's too, as a dot name and an instruction file are:
    such a file system finds a HEAD by the name "HEAD." or by one with a
    character HFS+ passes over in it."""
    def names_of(path):
        return [folded(n) for n in str(path).replace("\\", "/").split("/") if n not in ("", ".")]

    beside = {}
    for path in list(files) + list(folders):
        names = names_of(path)
        for depth, name in enumerate(names):
            beside.setdefault("/".join(names[:depth]), set()).add(name)
    heads = []
    for path in files:
        names = names_of(path)
        if names and names[-1] == "head":
            here = beside.get("/".join(names[:-1]), set())
            if {"objects", "refs"} <= here or "commondir" in here:
                heads.append(path)
    return sorted(heads)


def member_name(name):
    """A member's name with the ./ a tar made of . puts first taken off."""
    while name.startswith("./"):
        name = name[2:]
    return name


def name_problem(name):
    """Why a member's name can't be written inside a folder, or None: a
    relative path of printable names in NFC, no . or .., no backslash,
    within LONGEST_PATH and DEEPEST, each name within LONGEST_NAME bytes."""
    if not isinstance(name, str) or not name:
        return "it has no name"
    path = name[:-1] if name.endswith("/") else name
    if path != nfc(path):
        return "its name isn't in Unicode NFC"
    if not path.isprintable() or "\\" in path or path.startswith("/") \
            or re.match(r"^[A-Za-z]:", path):
        return "its name isn't a relative path of printable names"
    pieces = path.split("/")
    if any(p in ("", ".", "..") for p in pieces):
        return "its name has an empty part, . or .."
    return length_problem(path)


def length_problem(path):
    """Why a relative path is too long to write inside a folder, or None:
    past LONGEST_PATH or DEEPEST, or a name in it past LONGEST_NAME bytes."""
    pieces = path.split("/")
    if len(path) > LONGEST_PATH or len(pieces) > DEEPEST:
        return f"its name is longer than {LONGEST_PATH} characters or deeper than {DEEPEST}"
    if any(len(p.encode("utf-8", "surrogateescape")) > LONGEST_NAME for p in pieces):
        return f"a part of its name is longer than {LONGEST_NAME} bytes"
    return None


def _shown(text, longest=120):
    text = "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(text))
    return text if len(text) <= longest else text[:longest - 1] + "…"


class _Members:
    """The names an archive holds, checked as they're met: no name twice
    (in NFC and in case alike, so that a folder on Windows or a Mac can
    hold them all), no file where a folder of the same name is, and the
    counts within the limits."""

    def __init__(self, label):
        self.label, self.files, self.folders, self.folded = label, {}, set(), {}
        self.total = 0

    def refuse(self, name, why):
        raise Refused(f"{self.label} holds {_shown(name)}, and {why}; nothing was unpacked")

    def add(self, name, size, is_folder=False):
        problem = name_problem(name)
        if problem:
            self.refuse(name, problem)
        path = name.rstrip("/")
        folded = path.casefold()
        other = self.folded.get(folded)
        if other is not None and not (is_folder and other in self.folders):
            self.refuse(name, f"so does {_shown(other)}, a name the same in another case "
                        "or form, which a folder on Windows or a Mac can't hold both of")
        pieces = path.split("/")
        for depth in range(1, len(pieces)):
            above = "/".join(pieces[:depth])
            if above in self.files:
                self.refuse(name, f"{_shown(above)} is a file, not a folder")
            known = self.folded.get(above.casefold())
            if known is None:
                self.folded[above.casefold()] = above
                self.folders.add(above)
            elif known != above:
                self.refuse(name, f"so does {_shown(known)}, a folder named the same in "
                            "another case or form")
        if is_folder:
            if path in self.files:
                self.refuse(name, "a file has that name")
            self.folders.add(path)
            self.folded.setdefault(folded, path)
            return
        if path in self.folders:
            self.refuse(name, "a folder has that name")
        self.files[path] = size
        self.folded[folded] = path
        if len(self.files) > MOST_FILES:
            raise Refused(f"{self.label} holds more than {MOST_FILES} files; nothing was "
                          "unpacked")
        self.total += size
        if self.total > MOST_BYTES:
            raise Refused(f"{self.label} holds more than {MOST_BYTES >> 30} GB; nothing was "
                          "unpacked")


def _write_member(into, path, source, size):
    """source's bytes, no more than size, written to path in into through
    a new file. Raises Refused where source holds more or fewer."""
    dest = os.path.join(into, *path.split("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) \
        | getattr(os, "O_BINARY", 0)
    fd = os.open(dest, flags, 0o644)
    written = 0
    with os.fdopen(fd, "wb") as out:
        while True:
            block = source.read(min(CHUNK, size - written + 1))
            if not block:
                break
            written += len(block)
            if written > size:
                raise Refused(f"{_shown(path)} holds more than its archive says; nothing was "
                              "unpacked")
            out.write(block)
    if written != size:
        raise Refused(f"{_shown(path)} holds less than its archive says; nothing was unpacked")


def _and_one(info):
    """A zip member's entry with a size one byte past the one the zip
    declares, to open it by, so that a member that holds more can be told.
    zipfile ends a member at its size, and the checksum it then compares
    is the zip's word too: a member whose size and checksum were given as
    those of its first bytes was read as those alone, without a word,
    where a reader that goes to the end of what's compressed (Pandoc's,
    notes/PANDOC-NOTES.md) reads the rest."""
    longer = copy.copy(info)
    longer.file_size = info.file_size + 1
    return longer


def read_member(archive, info):
    """A member of a zip, read whole but never decompressed past the size
    the zip declares for it, but for the byte that says it goes on; every
    reader of a zip's members reads
    through it or member_pieces, whoever wrote the zip
    (tests/run-unit-tests.py's check_zip_reads_bounded holds that).
    ZipFile.read decompresses a
    member in one call, up to 2 GB, and only then holds the result to
    that size, so a member declaring little could cost far more memory
    than its zip says; read with a count, a member's stream decompresses
    no more than it's asked for. Raises zipfile.BadZipFile
    where the member holds more, whatever checksum the zip gives it
    (_and_one). The declared size itself is each reader's to bound."""
    if not isinstance(info, zipfile.ZipInfo):
        info = archive.getinfo(info)
    with archive.open(_and_one(info)) as fh:
        data = fh.read(info.file_size + 1)
    if len(data) > info.file_size:
        raise zipfile.BadZipFile(f"{_shown(info.filename)} holds more than its zip says")
    return data


def read_stream(stream, most):
    """A PDF stream's data as its filter unpacks it, held to most bytes:
    (the bytes, no more than most of them; whether that's all of them).
    stream is pikepdf's. pikepdf's own read_bytes unpacks a stream whole,
    whatever it comes to, and a megabyte of /FlateDecode can say a
    gigabyte: a PDF of 522 KB whose XMP stream is 512 MB of spaces cost a
    first run 1.7 GB, and the same PDF in a zip of 1.8 KB as much
    (measured, 2026-12-23, dummy bytes). So the stream's bytes are taken
    as the file holds them, which the file's size bounds, and unpacked
    here, no further than asked.

    That's done for a stream with no filter and for /FlateDecode alone
    with no predictor, which is how an XMP packet and an attached file are
    written. Any other packing raises ValueError, as do bytes zlib can't
    read and a stream that ends before its data does, for the caller to
    treat as a stream it can't read: none of the others can be held to a
    size a piece at a time here, and filters one after another multiply."""
    import zlib
    import pikepdf
    names = stream.get("/Filter")
    names = [] if names is None else list(names) if isinstance(names, pikepdf.Array) else [names]
    parms = stream.get("/DecodeParms")
    parms = [] if parms is None else list(parms) if isinstance(parms, pikepdf.Array) else [parms]
    if [str(name) for name in names] not in ([], ["/FlateDecode"]) or any(
            isinstance(parm, pikepdf.Dictionary) and parm.get("/Predictor", 1) != 1
            for parm in parms):
        raise ValueError("a stream packed in a way that isn't unpacked to a limit")
    raw = stream.read_raw_bytes()
    if not names:
        return raw[:most], len(raw) <= most
    unpacker = zlib.decompressobj()
    try:
        data = unpacker.decompress(raw, most + 1)
    except zlib.error as exc:
        raise ValueError(f"a stream zlib can't read ({exc})") from exc
    if len(data) > most:
        return data[:most], False
    if not unpacker.eof:
        raise ValueError("a stream that ends before its data does")
    return data, True


def why_unread(error, name=None):
    """What reading a zip raised (UNREAD_ZIP), or a name it doesn't have
    (KeyError), as words for a message: of the zip itself, or of the
    member name. zipfile's own words for some of these are its ZipInfo's,
    printed, or a codec's. A ValueError of this project's own says why
    already."""
    what = "it" if name is None else _shown(name)
    if isinstance(error, ValueError) and not isinstance(error, UnicodeError):
        return str(error)
    if isinstance(error, zipfile.BadZipFile) and "not a zip file" in str(error):
        return "it isn't a zip"
    if isinstance(error, KeyError):
        return f"{what} isn't in it"
    if isinstance(error, NotImplementedError):
        return f"{what} is packed in a way that can't be unpacked here"
    if isinstance(error, UnicodeError):
        return ("the name of a file in it is marked as UTF-8 and isn't" if name is None
                else f"{what} has a name marked as UTF-8 that isn't")
    if isinstance(error, RuntimeError):
        return f"{what} is encrypted"
    if isinstance(error, OSError) and error.errno:
        return f"{what} can't be read ({error.strerror})"
    if name is None:
        return f"it's damaged ({error})"
    return f"{what} is damaged ({error})"


@contextlib.contextmanager
def opened_zip(path):
    """A stranger's zip, a path or an open file, opened to be read (with),
    raising Unread where it can't be: its directory is read, and none of
    its members, which member() reads."""
    # A pipe opens, and never ends where nobody writes to it.
    why = filekinds.special(path) if isinstance(path, (str, bytes, os.PathLike)) else None
    if why:
        raise Unread(why)
    try:
        archive = zipfile.ZipFile(path)
    except UNREAD_ZIP as error:
        raise Unread(why_unread(error)) from None
    with archive:
        yield archive


def zip_unread(path):
    """Why the zip at path can't be opened, in why_unread's words, or ""
    where it can."""
    try:
        with opened_zip(path):
            return ""
    except Unread as why:
        return str(why)


def utf8_names(archive):
    """An open EPUB's zip with its members' names read as UTF-8, which they
    have to be in (EPUB's container format), whether or not the zip says
    so. One the zip command made with -X, as an EPUB is by hand, doesn't,
    and a zip reader then takes such a name for an old PC's code page: a
    page été.xhtml wasn't found in its archive (measured, zip 3.0,
    2026-12-29). Returns archive."""
    for info in archive.infolist():
        if info.flag_bits & 0x800 or info.filename.isascii():
            continue
        try:
            name = info.filename.encode("cp437").decode("utf-8")
        except UnicodeError:
            continue
        if archive.NameToInfo.get(info.filename) is info:
            del archive.NameToInfo[info.filename]
        info.filename = name
        archive.NameToInfo[name] = info
    return archive


def member(archive, info):
    """read_member of a member of a stranger's package, given by its name
    or its entry, raising Unread where it isn't there or can't be read."""
    try:
        return read_member(archive, info)
    except (KeyError, *UNREAD_ZIP) as error:
        raise Unread(why_unread(error, getattr(info, "filename", info))) from None


def member_unread(archive, name):
    """Why the member name can't be read, in why_unread's words, or "":
    read whole, and none of it kept."""
    try:
        for _piece in member_pieces(archive, archive.getinfo(name)):
            pass
    except (KeyError, *UNREAD_ZIP) as error:
        return why_unread(error, name)
    return ""


def member_pieces(archive, info):
    """read_member's bytes in turn, no more than 64 KiB at a time, for a
    reader that needn't hold a member whole. Raises zipfile.BadZipFile
    as read_member does, once the pieces before the end are given."""
    left = info.file_size
    with archive.open(_and_one(info)) as fh:
        for piece in iter(lambda: fh.read(65536), b""):
            left -= len(piece)
            if left < 0:
                raise zipfile.BadZipFile(
                    f"{_shown(info.filename)} holds more than its zip says")
            yield piece


class Members(collections.abc.Mapping):
    """An open zip's members as {name: bytes}, each read as it's asked for
    (read_member) and none kept, for a reader that goes through them one
    at a time and needn't hold the zip whole. Of two members of one name
    it's the last, as ZipFile.getinfo has it."""

    def __init__(self, archive):
        self.archive = archive
        self.names = {info.filename: info for info in archive.infolist()}

    def __getitem__(self, name):
        return read_member(self.archive, self.names[name])

    def __iter__(self):
        return iter(self.names)

    def __len__(self):
        return len(self.names)


def declared(archive, wanted=None):
    """What reading every member of an open zip comes to, or every member
    whose name wanted takes, by what its directory says of each: (bytes in
    all, the largest member's name, its bytes). The directory alone is
    read. A name the zip gives twice is
    its last member wherever it's read by name (ZipFile.getinfo), so each
    entry counts as the larger of its own size and that member's: no
    reader that goes through the directory once, by entry or by name,
    reads more than the total, and a thousand entries of one name, the
    last of them large, count as a thousand large ones. An entry named as
    a folder counts too, since it can hold bytes. read_member and
    member_pieces then hold each member to the size counted here."""
    infos = archive.infolist()
    last = {info.filename: info.file_size for info in infos}
    total, name, most = 0, "", 0
    for info in infos:
        if wanted is not None and not wanted(info.filename):
            continue
        size = max(info.file_size, last[info.filename])
        total += size
        if size > most:
            name, most = info.filename, size
    return total, name, most


def own_copy(archive, out):
    """Write to out the zip archive's members as they're read here, one
    after another and nothing else: each under the name, the time, and
    the attributes it has, compressed unless it was stored, and one of
    each name, the last, which ZipFile.getinfo gives. What's read of the
    copy is then what any other reader reads of it. Two readers needn't
    agree on a zip as it came: zipfile finds its members from the
    directory at its end, and one that reads from its front (Pandoc's,
    notes/PANDOC-NOTES.md) finds others where two zips stand end to end.
    Raises what member_pieces does."""
    members = {info.filename: info for info in archive.infolist()}
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as written:
        for name, info in members.items():
            own = zipfile.ZipInfo(name, info.date_time)
            own.external_attr = info.external_attr
            own.file_size = info.file_size
            own.compress_type = zipfile.ZIP_STORED \
                if info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
            with written.open(own, "w") as fh:
                for piece in member_pieces(archive, info):
                    fh.write(piece)


def _unpack_zip(path, into, label):
    with zipfile.ZipFile(path) as archive:
        seen = _Members(label)
        members = []
        for info in archive.infolist():
            info.filename = member_name(info.filename)
            if info.filename in ("", "."):
                continue
            kind = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
            if info.flag_bits & 0x1:
                seen.refuse(info.filename, "it's encrypted")
            if info.is_dir():
                seen.add(info.filename, 0, is_folder=True)
                continue
            if kind not in (0, stat.S_IFREG):
                seen.refuse(info.filename, "it's a link or a special file, not a file")
            if info.file_size > RATIO_FROM and \
                    info.file_size > MOST_RATIO * max(info.compress_size, 1):
                seen.refuse(info.filename, f"it expands more than {MOST_RATIO} times")
            seen.add(info.filename, info.file_size)
            members.append(info)
        for folder in sorted(seen.folders):
            os.makedirs(os.path.join(into, *folder.split("/")), exist_ok=True)
        for info in members:
            with archive.open(info) as source:
                _write_member(into, info.filename, source, info.file_size)


def tar_expands(total, packed):
    """Whether total, the bytes a tar's members hold so far by its headers,
    is more than a tar of packed bytes is let expand to: MOST_RATIO times
    its file, once past RATIO_FROM, the rule a zip's member is held to. A
    tar's compression is of the whole, so the whole is what's compared: a
    gigabyte of zeros is 785 bytes in bzip2 (measured, 2026-12-18), so 12
    KB would otherwise write MOST_BYTES."""
    return total > RATIO_FROM and total > MOST_RATIO * max(packed, 1)


def _unpack_tar(path, into, label):
    seen = _Members(label)
    packed = os.path.getsize(path)
    # As a stream, read once: a member's bytes are written as its header
    # is met, so a compressed tar is never expanded past what the headers
    # say, and nothing is written until the folder it lands in is checked
    # for being the archive's own.
    with tarfile.open(path, "r|*") as archive:
        for info in archive:
            info.name = member_name(info.name)
            if info.name in ("", "."):
                continue
            if info.isdir():
                seen.add(info.name + "/", 0, is_folder=True)
                os.makedirs(os.path.join(into, *info.name.rstrip("/").split("/")),
                            exist_ok=True)
                continue
            if not info.isreg():
                seen.refuse(info.name, "it's a link or a special file, not a file")
            seen.add(info.name, info.size)
            if tar_expands(seen.total, packed):
                raise Refused(f"{label} expands more than {MOST_RATIO} times; nothing was "
                              "unpacked")
            source = archive.extractfile(info)
            _write_member(into, info.name, source, info.size)


def unpack(path, into):
    """The zip or tar at path written into into, a folder made here,
    which must not exist; returns into. Raises Refused for an archive
    unpacking refuses (as this module's description says), having
    written nothing that's kept."""
    label = os.path.basename(path)
    os.makedirs(into)
    try:
        if zipfile.is_zipfile(path):
            _unpack_zip(path, into, label)
        else:
            try:
                is_tar = tarfile.is_tarfile(path)
            except (OSError, tarfile.TarError):
                is_tar = False
            if not is_tar:
                raise Refused(f"{label} is neither a zip nor a tar")
            _unpack_tar(path, into, label)
    except BaseException as error:
        shutil.rmtree(into, ignore_errors=True)
        if isinstance(error, (OSError, UnicodeError, RuntimeError)) \
                and not isinstance(error, Refused):
            raise Refused(f"{label} can't be unpacked ({error}); nothing was unpacked")
        if isinstance(error, (tarfile.TarError, *UNREAD_ZIP)):
            raise Refused(f"{label} can't be read whole ({error}); nothing was unpacked")
        raise
    return into


def bag_root(folder):
    """The bag's folder: folder itself where it holds bagit.txt, or the
    one folder it holds where that does; None where neither."""
    if os.path.isfile(os.path.join(folder, "bagit.txt")):
        return folder
    held = [e for e in os.listdir(folder)] if os.path.isdir(folder) else []
    if len(held) == 1:
        inner = os.path.join(folder, held[0])
        if os.path.isdir(inner) and not os.path.islink(inner) \
                and os.path.isfile(os.path.join(inner, "bagit.txt")):
            return inner
    return None


# -- checking -----------------------------------------------------------------

def _read_tag(path, problems, name):
    if os.path.islink(path) or not os.path.isfile(path):
        problems.append(f"{name} isn't a file")
        return None
    if os.path.getsize(path) > LONGEST_TAG:
        problems.append(f"{name} is larger than {LONGEST_TAG >> 20} MB")
        return None
    with open(path, "rb") as fh:
        data = fh.read()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        problems.append(f"{name} isn't UTF-8")
        return None


def read_info(text):
    """bag-info.txt's [(label, value)], a continuation line (one that
    begins with white space) joined to the line before."""
    found = []
    for line in text.splitlines():
        if line[:1] in (" ", "\t") and found:
            found[-1] = (found[-1][0], found[-1][1] + " " + line.strip())
        elif ":" in line:
            label, value = line.split(":", 1)
            found.append((label.strip(), value.strip()))
    return found


def _files_in(root):
    """Every file under root, as a path from it with / between names,
    and every link and special file, as problems."""
    files, odd = [], []
    for here, dirs, names in os.walk(root):
        for name in list(dirs):
            if os.path.islink(os.path.join(here, name)):
                odd.append(os.path.relpath(os.path.join(here, name), root).replace(os.sep, "/"))
                dirs.remove(name)
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(here, name)
            relative = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full) or not os.path.isfile(full):
                odd.append(relative)
            else:
                files.append(nfc(relative))
    return files, odd


def _digest(path, algorithm):
    one = hashlib.new(algorithm)
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            one.update(block)
    return one.hexdigest()


def _manifest(text, name, problems):
    """{path: digest} from a manifest's text, its paths decoded."""
    out = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        found = re.match(r"^([0-9A-Fa-f]+)[ \t]+(.+)$", line)
        if not found:
            problems.append(f"{name}, line {number}, isn't a digest and a path")
            continue
        path = nfc(decode(found.group(2)))
        if path.startswith("./"):
            path = path[2:]
        if name_problem(path):
            problems.append(f"{name}, line {number}, names {_shown(path)}, which isn't a "
                            "path inside the bag")
            continue
        if path in out:
            problems.append(f"{name} names {_shown(path)} twice")
        out[path] = found.group(1).lower()
    return out


def check(root):
    """Found(problems, incomplete, warnings, info, payload, fetch, files)
    for the bag in the folder root: problems, why it isn't a valid bag;
    incomplete, the files fetch.txt lists that it doesn't hold; warnings,
    what's worth saying of a valid one; info, bag-info.txt's [(label,
    value)]; payload, its files in data/, paths from root; fetch, its
    fetch.txt's lines; files, every file it holds, its tag files beside
    bagit.txt and below among them, paths from root."""
    problems, warnings, incomplete = [], [], []
    text = _read_tag(os.path.join(root, "bagit.txt"), problems, "bagit.txt")
    if text is not None:
        declared = dict(read_info(text))
        version = declared.get("BagIt-Version", "")
        if not re.fullmatch(r"\d+\.\d+", version):
            problems.append("bagit.txt gives no BagIt-Version")
        encoding = declared.get("Tag-File-Character-Encoding", "")
        if encoding.upper().replace("_", "-") not in ("UTF-8", "UTF8"):
            problems.append(f"bagit.txt's Tag-File-Character-Encoding is {_shown(encoding) or 'missing'}, "
                            "and only UTF-8 is read")
    info = []
    if os.path.isfile(os.path.join(root, "bag-info.txt")):
        said = _read_tag(os.path.join(root, "bag-info.txt"), problems, "bag-info.txt")
        info = read_info(said) if said is not None else []
    files, odd = _files_in(root)
    problems.extend(f"{_shown(p)} is a link or a special file, which a bag doesn't hold"
                    for p in odd)
    payload = [p for p in files if p.startswith("data/")]
    present = set(files)
    if not os.path.isdir(os.path.join(root, "data")):
        problems.append("there's no data/ folder, which holds a bag's payload")
    fetched, fetch = set(), []
    if "fetch.txt" in present:
        said = _read_tag(os.path.join(root, "fetch.txt"), problems, "fetch.txt")
        for line in (said or "").splitlines():
            pieces = line.split(None, 2)
            if len(pieces) == 3:
                path = nfc(decode(pieces[2]))
                fetched.add(path)
                fetch.append((pieces[0], pieces[1], path))
            elif line.strip():
                problems.append(f"fetch.txt has a line that isn't a URL, a size, and a path: "
                                f"{_shown(line)}")
    manifests = {}
    for name in sorted(present):
        found = re.fullmatch(r"(tag)?manifest-([a-z0-9]+)\.txt", name)
        if not found:
            continue
        algorithm = found.group(2)
        if algorithm not in hashlib.algorithms_available:
            warnings.append(f"{name} is in {algorithm}, which this Python can't check")
            continue
        said = _read_tag(os.path.join(root, name), problems, name)
        if said is not None:
            manifests[name] = (bool(found.group(1)), algorithm, _manifest(said, name, problems))
    payload_manifests = {n: m for n, m in manifests.items() if not m[0]}
    if not payload_manifests:
        problems.append("there's no payload manifest (manifest-sha512.txt, say) in an "
                        "algorithm this Python has")
    elif all(m[1] in WEAK for m in payload_manifests.values()):
        warnings.append("its payload manifests are only in "
                        + " and ".join(sorted({m[1].upper().replace("SHA", "SHA-")
                                                for m in payload_manifests.values()}))
                        + ", which no longer tell a changed file from the one listed "
                        "against someone who means to")
    for name, (is_tag, algorithm, listed) in manifests.items():
        for path, value in sorted(listed.items()):
            if not is_tag and not path.startswith("data/"):
                problems.append(f"{name} names {_shown(path)}, which isn't in data/")
                continue
            if is_tag and (path.startswith("data/") or path.startswith("tagmanifest-")):
                continue
            if path not in present:
                if path in fetched:
                    incomplete.append(path)
                else:
                    problems.append(f"{name} names {_shown(path)}, which the bag doesn't hold")
                continue
            if _digest(os.path.join(root, *path.split("/")), algorithm) != value:
                problems.append(f"{_shown(path)} doesn't have the {algorithm} digest "
                                f"{name} gives")
    for name, (_, _, listed) in payload_manifests.items():
        missing = [p for p in payload if p not in listed]
        for path in missing[:20]:
            problems.append(f"{_shown(path)} is in data/ and not in {name}")
        if len(missing) > 20:
            problems.append(f"and {len(missing) - 20} more files aren't in {name}")
    oxum = dict(info).get("Payload-Oxum")
    if oxum and not incomplete:
        found = re.fullmatch(r"(\d+)\.(\d+)", oxum.strip())
        sizes = sum(os.path.getsize(os.path.join(root, *p.split("/"))) for p in payload)
        if not found:
            problems.append(f"bag-info.txt's Payload-Oxum, {_shown(oxum)}, isn't "
                            "octets.files")
        elif (int(found.group(1)), int(found.group(2))) != (sizes, len(payload)):
            problems.append(f"bag-info.txt's Payload-Oxum says {found.group(1)} bytes in "
                            f"{found.group(2)} files, and data/ holds {sizes} in "
                            f"{len(payload)}")
    return Found(problems, sorted(set(incomplete)), warnings, info, payload, fetch, files)


def payload_digests(root, algorithm="sha256"):
    """{path from data/: digest} as the bag's payload manifest in algorithm
    gives them, or {} where it has none."""
    path = os.path.join(root, f"manifest-{algorithm}.txt")
    problems = []
    text = _read_tag(path, problems, os.path.basename(path)) if os.path.isfile(path) else None
    if text is None:
        return {}
    return {p[5:]: d for p, d in _manifest(text, os.path.basename(path), problems).items()
            if p.startswith("data/")}

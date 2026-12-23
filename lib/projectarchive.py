"""
projectarchive -- TextbookImprover's manifest of a project, ti-archive.yaml,
and the identity check a run makes against it.

    import projectarchive
    now = projectarchive.manifest(root)       # what the folder holds now
    projectarchive.write(root, now)           # ti-archive.yaml at its top
    kept = projectarchive.read(root)          # None where there's none
    said = projectarchive.check(kept, now)    # what a run does

The manifest says what a book is: every file of the inventory of inputs
(lib/inputs.py) with its size, its SHA-256 as stored, its role and part,
and for a file TextbookImprover reads as text the SHA-256 of that text
without a byte-order mark and with LF line ends; the identifier and
version the files are released under; and digests over them. Packing
(lib/archives.py) writes one into an archive and leaves a copy at the
project's top, and extracting an archive leaves the archive's;
util/write-manifest.py writes the copy without packing. An archive's
manifest marks a file it records and doesn't hold held: "no", and gives
the release's day as project.published. A thin archive's lists such a
file by URL too, for the fetch step (lib/fetching.py): url, an https:
or http: address, and member, the file's path in an archive at that
address, where it's one of an archive's files, with commit, a commit's
full hash, where the address is a repository's, fetched with git; only a book's content
(FETCHED_ROLES) is listed so, and with its size.

DIGESTS

Each digest is the SHA-256 of a list in the form of a BagIt manifest: a
line for each file, its hash in hexadecimal, two spaces, and its path
from the project's folder, / between its names, in Unicode NFC, with %,
CR, and LF written %25, %0D, and %0A; the lines sorted by the paths'
UTF-8 bytes. A digest so made doesn't depend on how the files were
copied or zipped. The digests are over these roles:

  inputs    settings, source, sidecar, and named files, each by its text
            hash where it has one, so a change of line ends or a
            byte-order mark alone changes no release
  files     a part of kind files, each as stored
  sources, sidecars, config (settings and named), and upstream, each
            by the hash inputs uses, to say at a glance what changed
  archive   every file listed, as stored, those project.include names
            (extra) among them, and in an archive with outputs, the
            build's outputs (output, a role only an archive's manifest
            gives; lib/archives.py)

THE IDENTITY CHECK

A project's identifier names the book for life, and its version names
a release; each identifier and version name one set of inputs. Where
ti-archive.yaml is at the project's top, a run that writes outputs
compares the folder with it (check): the same inputs and files, the
same release built again; different ones under a new version, a
revision, or a new identifier, an adaptation, built with a note; different
ones under the manifest's own identifier and version, a stop, naming the
files changed, unless --draft, which builds and says so in the build
record and the colophon. The default identifier, book, stops a run
where there's a manifest, since a book released under it can't be told
from any other.

The manifest is read as data a project's sender wrote: no more than
LONGEST bytes, YAML without anchors or aliases, every field checked, and
no path it names is opened; the run hashes the files its own inventory
lists and compares the lists. Its digests must be those of its own list
of files, and its paths printable. What it records is said in a
message only made printable and cut short (shown).

LINEAGE

An archive's manifest gives the releases its project came from, nearest
first, as lineage: each one's relation to the release after it
(revision, a version raised under the same identifier; adaptation or
new-work, as project.based_on says of an original), its identifier,
version, title, and day where known, and its inputs digest, which tells
it from any other set of inputs released under the same name. Packing
writes it (lineage): from the manifest at the project's top, which names
the release packed before, and from project.based_on where that names
originals the manifest doesn't. Comparing two archives finds in it
whether one came from the other, or both from a third
(lib/compareprojects.py). An older manifest has none, and reads as one
with no lineage.

THE FORMAT'S VERSION

A manifest says which format it's in, textbookimprover-archive/N, and
which program wrote it, by its name and version (written_by), any
program's: this one writes WRITER. A field added that an
older reader can pass over leaves N as it is, and a reader passes over a
field it doesn't know; a change to what a field means, or to how a
digest is made, raises it. A reader takes a manifest of its own N or
lower and refuses a higher one (Newer), naming the program that wrote
it, since a digest made another way would read as every file changed.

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
import hashlib
import os
import re
import stat
import unicodedata
import urllib.parse

import inputs
import oerconfig
import projectpaths
import tiversion

# The format, and the version of it this TextbookImprover reads and writes.
FORMAT_NAME = "textbookimprover-archive"
FORMAT_VERSION = 1
FORMAT = f"{FORMAT_NAME}/{FORMAT_VERSION}"
FORMAT_FORM = re.compile(re.escape(FORMAT_NAME) + r"/([1-9][0-9]{0,5})")
# What this program writes as written_by: its name and version.
WRITER = f"TextbookImprover {tiversion.VERSION}"
# How much of another's written_by a message gives.
WRITER_SHOWN = 80
NAME = "ti-archive.yaml"
# A manifest larger than this isn't read: a book of tens of thousands of
# files makes one of a few megabytes.
LONGEST = 16 << 20
MOST_FILES = 200000
DEFAULT_IDENTIFIER = "book"
# The kinds of file a run reads as text, by their endings: a page, a
# LaTeX book's files, a setting, a sidecar. Others are bytes.
TEXT_ENDINGS = (".md", ".markdown", ".html", ".htm", ".xhtml", ".tex", ".ltx", ".latex",
                ".sty", ".cls", ".bib", ".adoc", ".asciidoc", ".yaml", ".yml", ".csv",
                ".css", ".txt")
TEXT_ROLES = ("settings", "source", "sidecar", "named")
INPUT_ROLES = ("settings", "source", "sidecar", "named")
# A role only an archive's manifest gives, never a project's: a file a
# build made, which an archive with outputs holds (lib/archives.py),
# outside every digest but the archive's.
OUTPUT_ROLE = "output"
ARCHIVE_ROLES = (OUTPUT_ROLE,)
DIGEST_ROLES = collections.OrderedDict([
    ("inputs", INPUT_ROLES), ("files", ("files",)), ("sources", ("source",)),
    ("sidecars", ("sidecar",)), ("config", ("settings", "named")),
    ("upstream", ("upstream",)),
])
HEX = re.compile(r"[0-9a-f]{64}")
DIGEST_FORM = re.compile(r"sha256:[0-9a-f]{64}")
DAY_FORM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# A lineage's relations, the keys an entry may give, and how many entries
# a manifest's lineage may hold: a release a week for twenty years, and
# its originals.
LINEAGE_RELATIONS = ("revision", "adaptation", "new-work")
LINEAGE_KEYS = ("relation", "identifier", "version", "title", "published", "inputs")
MOST_LINEAGE = 1000
LONGEST_LINEAGE_TEXT = 2000
CHUNK = 1 << 20
# A file a thin archive lists by URL (held: "no" with a url, and a member
# where it's a file of an archive at that URL): only a book's content,
# never settings, sidecars, or the files settings name; an address no
# longer than LONGEST_URL, http: or https:.
FETCHED_ROLES = ("source", "files", "upstream", "extra")
COMMIT_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
URL_SCHEMES = ("https", "http")
LONGEST_URL = 2048
# How many changed files a stop's message names before the report.
NAMED = 3


class Problem(Exception):
    """A manifest that can't be read as one: the message says why."""


class Newer(Problem):
    """A manifest in a later version of the format than this
    TextbookImprover reads: version, the format's version it gives, and
    written_by, the program it names, made printable, or ""."""

    def __init__(self, version, written_by):
        self.version, self.written_by = version, written_by
        super().__init__(
            f"it's in version {version} of the format"
            + (f", which {written_by} wrote," if written_by else ",")
            + f" and {WRITER} reads version {FORMAT_VERSION}")


def nfc(path):
    """A path as the manifest gives it: / between its names, in NFC."""
    return unicodedata.normalize("NFC", path.replace(os.sep, "/"))


def bag_path(path):
    """A path as a line of a BagIt manifest writes it."""
    return path.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def text_of(data):
    """Text's bytes with LF line ends, as a run reads them."""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def _inside(path, root):
    real = os.path.realpath(path)
    top = os.path.realpath(root)
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)


def file_entry(root, entry):
    """The manifest's line for one of the inventory's files, or None for
    one that isn't there: its path, size, SHA-256, text hash where it's
    read as text, role, and part. A link is given by where it points; it's
    read only where it leads to a file inside the project."""
    full = os.path.join(root, *entry.path.split("/"))
    out = collections.OrderedDict(path=nfc(entry.path))
    if os.path.islink(full):
        out["link"] = os.readlink(full)
        if not (_inside(full, root) and os.path.isfile(full)):
            out.update(size="0", sha256=hashlib.sha256(
                ("link:" + out["link"]).encode("utf-8", "surrogateescape")).hexdigest())
            return _finish(out, entry)
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | (
        0 if os.path.islink(full) else getattr(os, "O_NOFOLLOW", 0))
    try:
        fd = os.open(full, flags)
    except OSError:
        return None
    text = entry.role in TEXT_ROLES and entry.path.lower().endswith(TEXT_ENDINGS)
    stored, read_as = hashlib.sha256(), hashlib.sha256()
    size, first, after_cr = 0, True, False
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            return None
        while True:
            chunk = fh.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            stored.update(chunk)
            if text:
                if first and chunk.startswith(b"\xef\xbb\xbf"):
                    chunk = chunk[3:]
                if after_cr and chunk.startswith(b"\n"):
                    chunk = chunk[1:]
                after_cr = chunk.endswith(b"\r")
                read_as.update(text_of(chunk))
            first = False
    out["size"] = str(size)
    out["sha256"] = stored.hexdigest()
    if text:
        out["text"] = read_as.hexdigest()
    return _finish(out, entry)


def _finish(out, entry):
    out["role"] = entry.role
    if entry.part:
        out["part"] = entry.part
    return out


def files_of(root, roles=None):
    """The manifest's files for the project at root as it is now, those
    in roles alone where they're given."""
    root = os.path.abspath(root)
    found = []
    leave_out = () if roles is None else tuple(r for r in ("files", "upstream", "extra")
                                               if r not in roles)
    for entry in inputs.inventory(root, leave_out=leave_out):
        if entry.missing or (roles is not None and entry.role not in roles):
            continue
        made = file_entry(root, entry)
        if made is not None:
            found.append(made)
    return sorted(found, key=lambda f: f["path"].encode("utf-8"))


def _hash_for(entry, by_text):
    return entry.get("text") if by_text and entry.get("text") else entry["sha256"]


def digest(files, roles=None, by_text=True):
    """The digest of those of files in roles (all where None), in BagIt's
    form, each by its text hash where by_text and it has one."""
    lines = sorted((f["path"].encode("utf-8"),
                    f"{_hash_for(f, by_text)}  {bag_path(f['path'])}\n")
                   for f in files if roles is None or f["role"] in roles)
    return "sha256:" + hashlib.sha256("".join(line for _, line in lines)
                                      .encode("utf-8")).hexdigest()


def digests(files):
    """Every digest the manifest gives: by role, and the archive's."""
    out = collections.OrderedDict()
    for name, roles in DIGEST_ROLES.items():
        out[name] = digest(files, roles, by_text=(name != "files"))
    out["archive"] = digest(files, None, by_text=False)
    return out


def input_digest(root):
    """The inputs digest of the project at root as it is now, reading
    neither its upstream files nor its files parts', which a run without
    a manifest has no need to."""
    return digest(files_of(root, INPUT_ROLES), INPUT_ROLES)


# What a manifest records of the book's credits besides its identifier,
# version, title, and license, for an adaptation's based_on entry
# (convert.py --new-adapter): each as its settings give it, and left out
# where they give none. A reader passes over them, and a manifest
# without them reads as before.
CREDIT_KEYS = ("authors", "adapters", "editors", "publisher", "copyright", "doi", "url",
               "based_on")


def settings(root):
    """The project's settings, as settled from project.yaml and
    conversion.yaml's project: block. Raises oerconfig.ConfigError where
    they can't be read."""
    schema, project_schema = inputs.schemas()
    return oerconfig.resolve(schema, project_schema,
                             inputs._documents(root, schema, project_schema),
                             allow_unknown=True).project


def identity(root, project=None):
    """The project's identifier, version, title, and license, as settled
    from project.yaml and conversion.yaml's project: block, and the
    credits an adaptation of it gives it (CREDIT_KEYS) where they're
    set. project, the settings where they're settled already."""
    if project is None:
        project = settings(root)
    out = collections.OrderedDict(
        (key, str(project.get(key) or "")) for key in ("identifier", "version", "title",
                                                        "license"))
    for key in CREDIT_KEYS:
        if project.get(key) not in (None, "", [], {}):
            out[key] = project[key]
    return out


def manifest(root):
    """The manifest the project at root has now."""
    files = files_of(root)
    return collections.OrderedDict([
        ("format", FORMAT), ("written_by", WRITER), ("book", "."),
        ("project", identity(root)),
        ("digests", digests(files)), ("files", files)])


def path_of(root):
    return projectpaths.of(root).top(NAME)


def dump(made):
    """A manifest's text: every value quoted, a comment first."""
    import yaml

    def plain(value):
        if isinstance(value, dict):
            return {str(k): plain(v) for k, v in value.items()}
        if isinstance(value, list):
            return [plain(v) for v in value]
        return str(value)
    return ("# What this book is made of (lib/projectarchive.py): its files, their "
            "hashes and roles,\n# and the identifier and version they're released "
            "under. Written when the project is packed; not a setting.\n"
            + yaml.safe_dump(plain(made), default_style='"', sort_keys=False,
                             allow_unicode=True, width=100))


def write(root, made):
    """made written to ti-archive.yaml at the project's top, every value
    quoted, through a new file that a link can't stand in for."""
    text = dump(made)
    path = path_of(root)
    new = path + ".new"
    if os.path.lexists(new):
        os.remove(new)
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(new, path)
    return path


class _Loader(oerconfig.SafeLoader):
    """The safe loader, refusing an anchor or an alias, which a manifest
    never needs and which can make a small file a large structure."""

    def compose_node(self, parent, index):
        import yaml
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
            raise Problem("it uses a YAML anchor or alias, which a manifest never has")
        return super().compose_node(parent, index)


def _string(value, where):
    if not isinstance(value, str):
        raise Problem(f"{where} isn't text")
    return value


def _safe_path(path):
    names = path.split("/")
    return (path == nfc(path) and path.isprintable() and "\\" not in path
            and not path.startswith("/") and all(n not in ("", ".", "..") for n in names))


def dashed(path):
    """Whether a name in path, a member or a within, begins with -: git
    reads a repository's path as one, and a program may take such a name
    for an option, so a repository's is refused."""
    return isinstance(path, str) and any(n.startswith("-") for n in path.split("/"))


def url_problem(url):
    """Why url can't be an address a manifest lists a file by, or None: an
    http: or https: address in printable ASCII with no space, LONGEST_URL
    characters at most, with a host, no name or password, and no fragment.
    Whether it may be fetched is the fetch step's (lib/fetching.py)."""
    if not isinstance(url, str):
        return "isn't text"
    if len(url) > LONGEST_URL:
        return f"is longer than {LONGEST_URL} characters"
    if not url.isascii() or not url.isprintable() or " " in url:
        return "isn't printable ASCII with no space"
    try:
        parts = urllib.parse.urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        return "can't be read as an address"
    if parts.scheme.lower() not in URL_SCHEMES:
        return "isn't an https: or http: address"
    if not host:
        return "has no host"
    if parts.username is not None or parts.password is not None:
        return "holds a name or a password"
    if parts.fragment or url.endswith("#"):
        return "has a fragment (#…), which no server is sent"
    return None


def _fetched_problem(entry, path, seen_urls):
    """Why an entry listed by URL can't be, or None (FETCHED_ROLES,
    url_problem); seen_urls, {url: (member or None, sha256)} of those met
    before, so that one address doesn't stand for two different files,
    or for a file and an archive."""
    if entry.get("held") != "no":
        return (f"{shown(path)} gives a url, and only a file the archive doesn't hold "
                '(held: "no") is listed by one')
    if entry.get("role") not in FETCHED_ROLES:
        return (f"{shown(path)} is listed by URL, and only a book's content is ("
                + ", ".join(FETCHED_ROLES) + "), never settings, sidecars, or the files "
                "settings name")
    url = entry.get("url")
    problem = url_problem(url)
    if problem:
        return f"{shown(path)}'s url {problem}"
    member = entry.get("member")
    if member is not None and not (isinstance(member, str) and _safe_path(member)):
        return (f"{shown(path)}'s member isn't a path in an archive, printable, in NFC, "
                "with / between names and no . or ..")
    commit = entry.get("commit")
    if commit is not None and not (member is not None and isinstance(commit, str)
                                   and COMMIT_RE.match(commit)
                                   and url.lower().startswith("https://")):
        return (f"{shown(path)}'s commit isn't a commit's full hash (40 or 64 lowercase hex "
                "digits) of a repository's file, with its member and an https: address")
    if commit is not None and dashed(member):
        return (f"{shown(path)}'s member has a name beginning with -, which git could take "
                "for an option")
    size = entry.get("size")
    if not (isinstance(size, str) and size.isascii() and size.isdigit() and len(size) <= 15):
        return f"{shown(path)} is listed by URL with no size in bytes"
    before = seen_urls.setdefault(url, (member, entry["sha256"]))
    if (before[0] is None) != (member is None):
        return f"{shown(url)} is listed both as a file and as an archive"
    if member is None and before[1] != entry["sha256"]:
        return f"{shown(url)} is listed for two different files"
    return None


def shown(value, longest=120):
    """A value a manifest gives, for a message: its characters that aren't
    printable written as escapes, cut to longest."""
    text = "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(value))
    return text if len(text) <= longest else text[:longest - 1] + "…"


def read_yaml(path, what):
    """The YAML file at path, read as TextbookImprover's own files are:
    not through a link, a file of at most LONGEST bytes, in UTF-8, with
    no anchor or alias, nested no deeper than Python allows. Raises
    Problem, saying why, where it can't be; what names the kind of file,
    for the message ("a manifest")."""
    import yaml
    if os.path.islink(path):
        raise Problem("it's a link")
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as error:
        raise Problem(f"it can't be opened ({error.strerror})")
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise Problem("it isn't a file")
        data = fh.read(LONGEST + 1)
    if len(data) > LONGEST:
        raise Problem(f"it's larger than {LONGEST >> 20} MB")
    try:
        return yaml.load(data.decode("utf-8"), Loader=_Loader)
    except UnicodeDecodeError:
        raise Problem("it isn't UTF-8")
    except Problem as error:
        raise Problem(str(error).replace("a manifest", what))
    except oerconfig.TooDeep:
        raise Problem(f"it's nested deeper than {what} is")
    except yaml.YAMLError as error:
        raise Problem(f"it isn't YAML ({shown(str(error).splitlines()[0])})")
    except RecursionError:
        raise Problem(f"it's nested deeper than {what} is")


def read(root, path=None):
    """The manifest at the project's top (or at path), checked, or None
    where there's none. Raises Problem where it can't be read as one."""
    path = path or path_of(root)
    if not os.path.lexists(path):
        return None
    made = read_yaml(path, "a manifest")
    if not isinstance(made, dict):
        raise Problem("it isn't a mapping")
    form = made.get("format")
    found = FORMAT_FORM.fullmatch(form) if isinstance(form, str) else None
    if not found:
        raise Problem(f"its format isn't {FORMAT_NAME}/ and a version")
    if int(found.group(1)) > FORMAT_VERSION:
        written = made.get("written_by")
        raise Newer(int(found.group(1)),
                    shown(written, WRITER_SHOWN) if isinstance(written, str) else "")
    if not isinstance(made.get("written_by", ""), str):
        raise Problem("its written_by isn't text")
    if made.get("book") != ".":
        raise Problem("its book isn't ., the folder it's in")
    project = made.get("project")
    if not isinstance(project, dict):
        raise Problem("its project isn't a mapping")
    for key in ("identifier", "version"):
        _string(project.get(key, ""), f"project.{key}")
    said = made.get("digests")
    if not isinstance(said, dict):
        raise Problem("its digests aren't a mapping")
    files = made.get("files")
    if not isinstance(files, list) or len(files) > MOST_FILES:
        raise Problem(f"its files aren't a list of at most {MOST_FILES}")
    seen, seen_urls = set(), {}
    for number, entry in enumerate(files, 1):
        where = f"file {number}"
        if not isinstance(entry, dict):
            raise Problem(f"{where} isn't a mapping")
        path = _string(entry.get("path"), f"{where}'s path")
        if not _safe_path(path):
            raise Problem(f"{where}'s path isn't one from the project's folder, printable, "
                          "in NFC, with / between names and no . or ..")
        if path in seen:
            raise Problem(f"{shown(path)} is listed twice")
        seen.add(path)
        if "sha256" not in entry:
            raise Problem(f"{shown(path)} has no sha256")
        for key in ("sha256", "text"):
            if key in entry and not (isinstance(entry[key], str) and HEX.fullmatch(entry[key])):
                raise Problem(f"{shown(path)}'s {key} isn't 64 hexadecimal digits")
        if entry.get("role") not in inputs.ROLES + ARCHIVE_ROLES:
            raise Problem(f"{shown(path)}'s role isn't one of "
                          + ", ".join(inputs.ROLES + ARCHIVE_ROLES))
        if "url" in entry or "member" in entry:
            problem = _fetched_problem(entry, path, seen_urls)
            if problem:
                raise Problem(problem)
    lineage_problem = _lineage_problem(made.get("lineage", []))
    if lineage_problem:
        raise Problem(lineage_problem)
    # Its digests are its list's: the check compares the run's files with
    # the list, so a digest that says otherwise is a damaged manifest.
    for name, value in digests(files).items():
        if name not in said and name == "upstream":
            continue
        if said.get(name) != value:
            raise Problem(f"its digest {name} isn't that of its own list of files")
    return made


def _lineage_problem(lineage):
    """What's wrong with a manifest's lineage, or None."""
    if not isinstance(lineage, list) or len(lineage) > MOST_LINEAGE:
        return f"its lineage isn't a list of at most {MOST_LINEAGE}"
    for number, entry in enumerate(lineage, 1):
        where = f"lineage entry {number}"
        if not isinstance(entry, dict):
            return f"{where} isn't a mapping"
        if entry.get("relation") not in LINEAGE_RELATIONS:
            return f"{where}'s relation isn't one of " + ", ".join(LINEAGE_RELATIONS)
        for key in LINEAGE_KEYS:
            value = entry.get(key, "")
            if not isinstance(value, str) or len(value) > LONGEST_LINEAGE_TEXT \
                    or not value.isprintable():
                return f"{where}'s {key} isn't printable text"
        if entry.get("inputs") and not DIGEST_FORM.fullmatch(entry["inputs"]):
            return f"{where}'s inputs isn't sha256: and 64 hexadecimal digits"
        if not (entry.get("identifier") or entry.get("inputs")):
            return f"{where} gives neither an identifier nor an inputs digest"
    return None


def release_entry(made, relation):
    """A lineage entry for the release the manifest made records."""
    project = made.get("project") or {}
    out = collections.OrderedDict(relation=relation)
    for key in ("identifier", "version", "title", "published"):
        value = project.get(key)
        if isinstance(value, str) and value:
            out[key] = value
    out["inputs"] = made["digests"]["inputs"]
    return out


def _plain_text(value):
    return value if isinstance(value, str) and value.isprintable() else ""


def from_based_on(based_on, depth=0):
    """Lineage entries for the originals project.based_on names, each
    before its own originals: its relation (adaptation unless it says
    new-work), identifier, version, title, and inputs digest where
    given. Entries that give neither an identifier nor a digest, which
    nothing could match, are left out."""
    out = []
    if depth > 8 or not isinstance(based_on, list):
        return out
    for original in based_on:
        if not isinstance(original, dict):
            continue
        entry = collections.OrderedDict(
            relation="new-work" if original.get("relation") == "new-work" else "adaptation")
        for key in ("identifier", "version", "title"):
            value = _plain_text(original.get(key))
            if value:
                entry[key] = value[:LONGEST_LINEAGE_TEXT]
        digest_ = original.get("inputs")
        if isinstance(digest_, str) and DIGEST_FORM.fullmatch(digest_):
            entry["inputs"] = digest_
        if entry.get("identifier") or entry.get("inputs"):
            out.append(entry)
        out.extend(from_based_on(original.get("based_on"), depth + 1))
    return out


def _same_release(one, other):
    """Whether two lineage entries name one release: by the inputs digest
    where both give one, else by identifier and version."""
    if one.get("inputs") and other.get("inputs"):
        return one["inputs"] == other["inputs"]
    return bool(one.get("identifier")) and (one.get("identifier"), one.get("version")) == (
        other.get("identifier"), other.get("version"))


def uncredited(kept, now, state):
    """The identifier of the release the manifest at the project's top
    records where this project is built as an adaptation of it (a new
    identifier, check()'s state) and project.based_on names it nowhere,
    so that no output credits it: an identifier changed by hand rather
    than by convert.py --new-adapter. Otherwise None."""
    if kept is None or state != "adaptation":
        return None
    theirs = (kept.get("project") or {}).get("identifier")
    if not isinstance(theirs, str) or not theirs:
        return None
    named = from_based_on((now.get("project") or {}).get("based_on"))
    if any(entry.get("identifier") == theirs for entry in named):
        return None
    return theirs


def lineage(kept, now, state):
    """The lineage packing writes into the manifest of a release of now,
    given the manifest at the project's top (kept, or None) and what
    check() found (state): the release packed before, as a revision of
    it or an adaptation, before its own lineage; then the originals
    project.based_on names that aren't in it already."""
    based_on = from_based_on((now.get("project") or {}).get("based_on"))
    if kept is None or state == "none":
        chain = []
    elif state == "release":
        chain = list(kept.get("lineage") or [])
    else:
        relation = "revision"
        if state == "adaptation":
            relation = "adaptation"
            kept_id = (kept.get("project") or {}).get("identifier")
            for entry in based_on:
                if entry.get("identifier") == kept_id:
                    relation = entry["relation"]
                    break
        chain = [release_entry(kept, relation)] + list(kept.get("lineage") or [])
    for entry in based_on:
        if not any(_same_release(entry, known) for known in chain):
            chain.append(entry)
    return chain[:MOST_LINEAGE]


def changed_files(kept, now):
    """(added, changed, removed): the paths, among the inputs and the files
    parts' files, that differ between two manifests' lists, each compared
    as the digest it's in compares it."""
    def table(files):
        return {f["path"]: _hash_for(f, f["role"] != "files") for f in files
                if f["role"] in INPUT_ROLES + ("files",)}
    before, after = table(kept["files"]), table(now["files"])
    added = sorted(p for p in after if p not in before)
    removed = sorted(p for p in before if p not in after)
    changed = sorted(p for p in after if p in before and after[p] != before[p])
    return added, changed, removed


CHANGES = "archive-changes.csv"
NONE = ((), (), ())
Said = collections.namedtuple("Said", "state stop note changes")


def check(kept, now, draft=False, carries=True):
    """What a run that writes outputs does, given the manifest at the
    project's top (kept, or None) and the project as it is now (now):
    Said(state, stop, note, changes). state is none (no manifest),
    release (the inputs the manifest records), revision, adaptation,
    draft (built with --draft where it would stop), or changed (a stop);
    stop is the message to stop with, or None; note a line to say, or
    None; changes the (added, changed, removed) of changed_files. carries
    says a target carries the identifier (an EPUB, or a cartridge from
    an html target's pages), which the default one stops."""
    if kept is None:
        return Said("none", None, None, NONE)
    mine, theirs = now["project"], kept["project"]
    identifier, version = mine.get("identifier", ""), mine.get("version", "")
    released = (f"{shown(theirs.get('identifier', ''))} version "
                f"{shown(theirs.get('version', '')) or '(none)'}")
    same = (now["digests"]["inputs"] == kept["digests"]["inputs"]
            and now["digests"]["files"] == kept["digests"]["files"])
    changes = NONE if same else changed_files(kept, now)
    if identifier == DEFAULT_IDENTIFIER and carries:
        if draft:
            return Said("draft", None, (
                f"--draft: the identifier is the default, {DEFAULT_IDENTIFIER}, which names no "
                "book of its own, so this build is a draft, not a release; the build record "
                "and the colophon say so."), changes)
        return Said("changed", (
            f"This project has a manifest ({NAME}), and its identifier is the default, "
            f"{DEFAULT_IDENTIFIER}, which names no book of its own: an LMS would take its "
            "cartridge for any other book's, and a reading system its EPUB. Give it one "
            "no other book uses, as project.identifier in project.yaml; to build it "
            "anyway, not as a release, run again with --draft. Nothing was built."),
            None, changes)
    if same:
        return Said("release", None, None, NONE)
    if identifier != theirs.get("identifier", ""):
        # A new work says so where based_on names the release as one.
        new_work = any(isinstance(o, dict) and o.get("relation") == "new-work"
                       and o.get("identifier") == theirs.get("identifier")
                       for o in mine.get("based_on") or [])
        return Said("adaptation", None, (
            f"NOTE: {NAME} records {released}; this is {identifier} version "
            f"{version or '(none)'}, so it's built as "
            f"{'a new work based on it' if new_work else 'an adaptation of it'}."), changes)
    if version != theirs.get("version", ""):
        return Said("revision", None, (
            f"NOTE: {NAME} records {released}; this is version {version or '(none)'}, "
            "so it's built as a revision of it."), changes)
    names = [shown(n) for n in list(changes[1]) + list(changes[0]) + list(changes[2])]
    listed = ", ".join(names[:NAMED]) + (f", and {len(names) - NAMED} more"
                                         if len(names) > NAMED else "")
    if draft:
        return Said("draft", None, (
            f"--draft: the inputs differ from {released} as {NAME} records it "
            f"({len(names)} file(s): {listed}), so this build is a draft, not a release; "
            "the build record and the colophon say so."), changes)
    try:
        import proposal
        raised = proposal.next_version(theirs.get("version", ""))
        yours = (f"run again with --new-version to make it version {shown(raised)}, which "
                 "writes the settings for it to project-revised.yaml for you to copy in")
    except ValueError:
        yours = ("run again with --new-version and the version to make it, which writes "
                 "the settings for it to project-revised.yaml for you to copy in")
    adapting = ['    --new-adapter "Your Name" [--publisher "Your Institution"]',
                "or, if your changes make it a new work of your own, with --new-author "
                "instead; either writes project-adapted.yaml, with an identifier of its own "
                "and the original in project.based_on."]
    credits = credits_changed(theirs, mine)
    if credits:
        # Another publisher or other authors under the recorded identifier
        # are most often an adapter's: say that first.
        advice = [f"Its {'; and its '.join(credits)}. That's most often someone adapting "
                  "another's book. If you're adapting it, run again with your name as its "
                  "adapter:", *adapting, f"If this is your own book, {yours}."]
    else:
        advice = [f"If this is your book, {yours}.",
                  "If you're adapting someone else's book, run again with your name as its "
                  "adapter:", *adapting]
    return Said("changed", projectpaths.lines(
        f"The book's inputs have changed since {released} was recorded in {NAME} "
        f"({len(names)} file(s): {listed}; all of them in output/reports/{CHANGES}).", *advice,
        "To build it anyway, not as a release, run again with --draft. Nothing was built."),
        None, changes)


def _credited_names(value):
    """A credit's names as a reader sees them, for a message: a name, or a
    list of names or of mappings with a name."""
    if isinstance(value, dict):
        value = value.get("name")
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(_credited_names(item))
        return out
    return []


def credits_changed(theirs, mine):
    """What of the publisher and the authors the manifest records (theirs,
    its project block) the settings (mine) no longer give, as phrases for
    the identity check's stop ("publisher is Example College, where the
    release has Shepherd University"); none where the manifest records
    neither, as one written before it recorded credits doesn't."""
    out = []
    for key, noun in (("publisher", "publisher"), ("authors", "authors")):
        if key not in theirs:
            continue
        before, after = _credited_names(theirs.get(key)), _credited_names(mine.get(key))
        if before == after:
            continue
        was = ", ".join(shown(n) for n in before) or "none"
        now = ", ".join(shown(n) for n in after) or "none"
        verb = "is" if key == "publisher" else "are"
        out.append(f"{noun} {verb} {now}, where the release has {was}")
    return out


def write_changes(root, changes):
    """output/reports/archive-changes.csv: each file added, changed, or
    removed since the manifest, a row each, or no file where none is.
    Written before the sandbox, so through no link (projectpaths.open_below,
    which raises Refused naming one), and an old one removed only where
    neither it nor its folder is a link."""
    import sidecars
    folder = os.path.join(projectpaths.of(root).run_output(), "reports")
    path = os.path.join(folder, CHANGES)
    if not any(changes):
        if not os.path.islink(folder) and os.path.isfile(path) and not os.path.islink(path):
            os.remove(path)
        return None
    os.makedirs(folder, exist_ok=True)
    with projectpaths.open_below(projectpaths.of(root).top(), path, encoding="utf-8-sig",
                                 newline="") as fh:
        writer = sidecars.csv_writer(fh, lineterminator="\n")
        writer.writerow(["path", "change"])
        for label, names in zip(("added", "changed", "removed"), changes):
            for name in names:
                writer.writerow([name, label])
    return path


# -- what a run tells the programs it starts ----------------------------------

# "<state> <inputs digest>", which a run that checked sets for the programs
# it starts (announce), so that a colophon written in the sandbox says what
# the check found, as tiversion's RUN_COMMIT does for the commit; and, for
# a release, " <day>", the day the manifest records it was published, which
# dates its outputs where project.published isn't set (dated).
RUN_INPUTS = "TEXTBOOKIMPROVER_RUN_INPUTS"
SAID_STATES = ("none", "release", "revision", "adaptation", "draft")


def real_day(value):
    """value where it's a day the calendar has, written YYYY-MM-DD, else
    "". A manifest comes with an archive, which may be anyone's."""
    if not (isinstance(value, str) and DAY_FORM.fullmatch(value)):
        return ""
    import datetime
    try:
        datetime.date(int(value[:4]), int(value[5:7]), int(value[8:]))
    except ValueError:
        return ""
    return value


def release_day(kept, now):
    """The day the manifest at the project's top (kept) records its
    release was published, where the project as it is now (now) is that
    release under the same identifier and version, else "". Whether the
    inputs are the release's is check's to say."""
    if not kept:
        return ""
    theirs, mine = kept.get("project") or {}, now.get("project") or {}
    if theirs.get("identifier") != mine.get("identifier") \
            or theirs.get("version") != mine.get("version"):
        return ""
    return real_day(theirs.get("published"))


def announce(state, inputs_digest, environ=None, day=""):
    """Set RUN_INPUTS in environ (os.environ by default) for the programs
    a run starts: with day, a release's, where state is release."""
    environ = os.environ if environ is None else environ
    day = real_day(day) if state == "release" else ""
    environ[RUN_INPUTS] = f"{state} {inputs_digest}" + (f" {day}" if day else "")


def announce_by_hand(root, environ=None):
    """For a tool that builds (build-epub.py, build-pdf.py,
    build-cartridge.py) run by hand, not started by a run, which sets
    RUN_INPUTS itself: the identity check made here, and a release
    announced with its day, so that dated gives its builds the day the
    version was first packed and the colophon names the release's inputs,
    as convert.py's run does. Nothing else is announced, and nothing stops
    here: a tool run by hand doesn't stop for changed inputs. Returns the
    notes to print: one where the manifest can't be read."""
    environ = os.environ if environ is None else environ
    if RUN_INPUTS in environ:
        return []
    try:
        kept = read(root)
    except (Newer, Problem) as exc:
        return [f"NOTE: {NAME} at the project's top can't be read as its manifest ({exc}), "
                "so this build isn't dated by its release."]
    if kept is None:
        return []
    try:
        now = manifest(root)
    except oerconfig.ConfigError:
        return []           # the settings stop the tool once it reads them, saying why
    if check(kept, now).state == "release":
        announce("release", now["digests"]["inputs"], environ, day=release_day(kept, now))
    return []


def _said(environ):
    environ = os.environ if environ is None else environ
    said = environ.get(RUN_INPUTS, "").split()
    if len(said) in (2, 3) and said[0] in SAID_STATES and said[1].startswith("sha256:") \
            and HEX.fullmatch(said[1][7:]) \
            and (len(said) == 2 or (said[0] == "release" and real_day(said[2]))):
        return said
    return None


def run_inputs(environ=None):
    """(state, inputs digest) as the run that started this one set them,
    or None where it set none or what's set isn't of their form."""
    said = _said(environ)
    return (said[0], said[1]) if said else None


def announced_day(environ=None):
    """The release's day the run that started this one set, or "" where
    it set none: where it found no release, or a release whose manifest
    records no day."""
    said = _said(environ)
    return said[2] if said and len(said) == 3 else ""


def dated(project, environ=None):
    """project, the settings as resolved, given the release's day as
    published where it isn't set and the run that started this one found
    the release the manifest records (announced_day): the day the version
    was first packed, so that every build of it is dated alike. Changed in
    place, and returned."""
    if not str(project.get("published") or "").strip():
        day = announced_day(environ)
        if day:
            project["published"] = day
    return project

"""
importpages -- chosen pages of another book taken into a part of this
project, for bin/import-pages.py: a remix made an ordinary book of one
folder.

The other book is a project archive or a project's folder, someone
else's. An archive is checked and extracted as unpack-project.py extracts
one (a thin one completed only by the fetch step), into a folder of its
own that's removed after; a folder is refused where one of its own
folders is a link, as a run refuses it. Only a book's content is taken
from it: the chosen pages, their variants, the files they name inside the
part they're read from, and the files those files name (a stylesheet's
pictures, an SVG's), never its settings, templates, filters, fonts, or
sidecars as files, and no name beginning with a dot.

Every page imported is named with the prefix (ch03 is P-ch03, its
variant ch03.instructors P-ch03.instructors), and every file under a
folder P/ at its own path (media/fig1.png is P/media/fig1.png), so
nothing lands beside the project's own files. Each reference in an
imported page is rewritten as it's copied: to its file's new place, to
another imported page's new name, and a link to a page not imported is
made its words. A file's own references aren't rewritten, since the
files move together; one that leads to a page or out of the part refuses
the import of that file. A page is read with Pandoc before and after,
and the page as read after must be the page as read before with exactly
those references changed: anything else, a reference left as it was or
text changed that wasn't one, refuses the page. Pandoc reads a copy of
each page in a sandbox of the machine's that shows it nothing else, under
the import's limits (read_json); the files copied with the pages are
checked for active content in the same kind of sandbox, by a program of
TextbookImprover's own (files_findings); a Word page's zip is held to a
bag's limits before it's read, and its relationships read with no entity
declared. Markdown, HTML, and Word pages are imported; a LaTeX or an AsciiDoc page, whose \\input and
include:: make it several files, is refused.

The sidecars' rows for the imported pages come too, keyed for their new
names (image-alt.csv by the picture's new path, table-captions.csv by the
page's new name and the label, so that a "Table 2.1" row can't describe
the project's own Table 2.1), each appended where the project's sidecar
has no row of its key, and one that has reported. Settings are never
changed: project-imported.yaml beside project.yaml proposes the book in
based_on, the pages as a group at the end of contents where contents is
declared, and their license where it isn't the project's, a part's own
license and licenses read, and written, in place of the project's. An
entry of the other book's that names a page cut from an imported one
(pages.split_level) comes with it, for the piece where this book cuts its
pages the same way and for the whole page otherwise. The plan is
made whole before anything is written, and nothing is written where any
of it is refused.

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

import bisect
import collections
import copy
import fnmatch
import html
import io
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import urllib.parse
import zipfile

import activecontent
import archives
import bags
import bookcontents
import compareprojects
import htmlparse
import inputs
import licenses
import lineage
import oerconfig
import pandocrun
import people
import projectarchive
import projectpaths
import proposal
import renaming
import sandbox
import sidecars
import xmltext
import yamlsplice
from projectpaths import Refused

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MARKDOWN_READER = os.path.join(ROOT, "bin", "markdown-reader.lua")
# What that reader loads as it starts, shown in the sandbox with it.
MESSAGES = os.path.join(ROOT, "bin", "messages.lua")
# And what html-raw.lua loads.
PLAYERS = os.path.join(ROOT, "bin", "players.lua")
# How each kind of page is read, as a run reads it.
READERS = {".md": MARKDOWN_READER, ".html": "html+raw_html", ".docx": "docx"}
# The filters a run reads each with, which make its raw HTML what a run
# cuts, or drop it (read_as_cut).
HTML_FILTERS = {ext: [os.path.join(ROOT, "bin", name) for name in names] for ext, names in (
    (".md", ("markdown-html.lua",)), (".html", ("html-raw.lua", "html-source.lua")))}
REFUSED_KINDS = {".tex": "a LaTeX source", ".adoc": "an AsciiDoc source",
                 ".asciidoc": "an AsciiDoc source"}
SOURCE_EXTENSIONS = tuple(READERS) + tuple(REFUSED_KINDS)
REPOSITORY_FILES = ("readme.md", "license.md", "contributing.md", "changelog.md",
                    "code_of_conduct.md", "security.md")
# Files whose own references are followed, for the files they name.
REFERRERS = (".css", ".svg", ".html", ".htm", ".xhtml")
SIDECARS = ("image-alt.csv", "table-captions.csv", "table-headers.csv", "languages.csv",
            "page-names.csv", "math-keep.csv", "bare-links.csv")

# A link to unwrap, and where one ends, read through htmlparse.opened_matches.
UNWRAPPED = re.compile(r"""(<a\b[^>]*?\bhref\s*=\s*)("[^"]*"|'[^']*'|[^\s>"']+)[^>]*>"""
                       r"""((?:(?!</?a\b).)*)</a\s*>""", re.I | re.S)
UNWRAPPED_CLOSE = re.compile(r"</a\s*>", re.I)
# UNWRAPPED's parts, which _Unwrapped reads by position.
UNWRAPPED_HREF = re.compile(r"\bhref\s*=\s*", re.I)
UNWRAPPED_EDGE = re.compile(r"</?a\b", re.I)
VALUE_BREAK = re.compile(r"[\s>\"']")


class _Unwrapped:
    """UNWRAPPED's match at a place, for htmlparse.opened_sub, worked out by
    position. The pattern tried each href in an opening's tag in turn and,
    for each, read the words after the tag's end on to the next anchor, so
    a stranger's tag of thousands of hrefs before words that meet another
    anchor cost their product. Here each href's value and the first ">"
    after it are found by bisection, and whether the words after a ">"
    reach an anchor's end is asked once for each ">": the pattern's match,
    the first href in order that gives one."""

    def __init__(self, text):
        self.ends = [m.start() for m in re.finditer(">", text)]
        self.quotes = {q: [m.start() for m in re.finditer(q, text)] for q in "\"'"}
        self.breaks = [m.start() for m in VALUE_BREAK.finditer(text)]
        self.edges = [m.start() for m in UNWRAPPED_EDGE.finditer(text)]
        self.hrefs = [(m.start(), m.end()) for m in UNWRAPPED_HREF.finditer(text)]
        self.starts = [start for start, _ in self.hrefs]

    @staticmethod
    def _after(places, pos):
        """The first of places at or after pos, or None."""
        k = bisect.bisect_left(places, pos)
        return places[k] if k < len(places) else None

    def match(self, text, pos, endpos):
        """UNWRAPPED.match(text, pos, endpos), pos an opening's place."""
        tag_end = self._after(self.ends, pos)
        if tag_end is None or tag_end >= endpos:
            return None
        closed = {}
        for k in range(bisect.bisect_left(self.starts, pos + 2),
                       bisect.bisect_left(self.starts, tag_end)):
            value = self.hrefs[k][1]
            quote = text[value:value + 1]
            if quote in ("\"", "'"):
                last = self._after(self.quotes[quote], value + 1)
                if last is None or last >= endpos:
                    continue
                stop = last + 1
            elif value < endpos and not VALUE_BREAK.match(text, value):
                stop = self._after(self.breaks, value)
                stop = endpos if stop is None else min(stop, endpos)
            else:
                continue
            end = self._after(self.ends, stop)
            if end is None or end >= endpos:
                continue
            if end not in closed:
                edge = self._after(self.edges, end + 1)
                close = UNWRAPPED_CLOSE.match(text, edge, endpos) \
                    if edge is not None and edge < endpos else None
                closed[end] = (edge, close.end()) if close else None
            if closed[end]:
                return _Anchor(text, pos, value, stop, end, *closed[end])
        return None


class _Anchor:
    """_Unwrapped's match: an anchor from pos to finish, its href's value
    from value to stop, its tag ending at end, its words to edge."""
    __slots__ = ("text", "pos", "value", "stop", "end_at", "edge", "finish")

    def __init__(self, text, pos, value, stop, end_at, edge, finish):
        self.text, self.pos, self.value, self.stop = text, pos, value, stop
        self.end_at, self.edge, self.finish = end_at, edge, finish

    def start(self):
        return self.pos

    def end(self):
        return self.finish

    def group(self, number=0):
        start, stop = {0: (self.pos, self.finish), 1: (self.pos, self.value),
                       2: (self.value, self.stop), 3: (self.end_at + 1, self.edge)}[number]
        return self.text[start:stop]


PREFIX = re.compile(r"[a-z](?:[a-z0-9]|-(?=[a-z0-9]))*\Z")
LONGEST_PREFIX = 40
PANDOC_SECONDS = 300
# A Word page's zip, held to the limits a bag's members are (lib/bags.py).
DOCX_MOST = 1 << 30
# What an import may copy in all, pages and files: every byte is held in
# memory until the plan is whole, and a folder, unlike an archive, comes
# with no limit of its own.
MOST_PLANNED = 4 << 30
# The most of Pandoc's reading of a page, as JSON, read back.
MOST_JSON = 512 << 20
REPORT = "import-pages.csv"
REPORT_COLUMNS = ("page", "what", "before", "after", "note")
PROPOSAL = "project-imported.yaml"
SCHEME = re.compile(r"^[a-zA-Z][\w+.-]*:")
# Raw LaTeX that reads a file: never rewritten, so the page is refused.
# Raw LaTeX is held to --trust-latex's level (page_problems, lib/latextrust.py):
# TeX can build a command's name as it runs, so no list of what reads a
# file is whole. This list refuses a page even then, and a formula that
# holds one of these, which a PDF's LaTeX runs as it runs raw LaTeX; it's
# what --trust-latex yes refuses of an import's page.
LATEX_READ_NAMES = (
    "input", "include", "includegraphics", "includepdf", "includesvg", "includestandalone",
    "includeonly", "lstinputlisting", "verbatiminput", "VerbatimInput", "BVerbatimInput",
    "LVerbatimInput", "inputminted", "import", "subimport", "InputIfFileExists", "IfFileExists",
    "addbibresource", "bibliography", "usepackage", "RequirePackage", "documentclass",
    "LoadClass", "openin", "read", "readline", "directlua", "luaexec", "luadirect", "csname",
    "catcode", "scantokens", "everyeof", "immediate", "write", "openout", "special",
    "pdffiledump", "pdfobj", "filedump", "pdfextension", "pdfvariable", "latelua",
    "lateluafunction", "luafunction", "luafunctioncall", "luabytecode", "luabytecodecall",
    "saveimageresource", "useimageresource", "begincsname", "lastnamedcs", "ifcsname",
    "newenvironment", "renewenvironment", "provideenvironment", "NewDocumentEnvironment",
    "RenewDocumentEnvironment", "ProvideDocumentEnvironment", "DeclareDocumentEnvironment",
    "NewEnvironmentCopy", "RenewEnvironmentCopy", "DeclareEnvironmentCopy",
    # Commands that change a name as TeX runs, or build one: an environment's
    # name lowercased into one refused here, expl3's \use:c, and LaTeX's own.
    "lowercase", "uppercase", "lccode", "uccode", "MakeLowercase", "MakeUppercase",
    "MakeTitlecase", "ExplSyntaxOn", "ProvidesExplPackage", "ProvidesExplClass",
    "ProvidesExplFile", "UseName", "ExpandArgs", "@nameuse", "csuse", "label",
    # Commands that make a command's name characters, which TeX reads back
    # as the command where they're rescanned or written to a file it reads
    # again (a heading's line in the contents), the rescanning itself, and
    # etoolbox's commands that copy a command named by its characters.
    "string", "detokenize", "meaning", "csstring", "Uchar", "Ucharcat", "luaescapestring",
    "@backslashchar", "scantextokens", "letcs", "cslet", "csletcs")
# A name ends where a letter doesn't follow, as TeX reads it: \openin1 is
# \openin and a 1, where a word boundary would see none.
LATEX_READS = re.compile(r"\\(?:" + "|".join(map(re.escape, LATEX_READ_NAMES))
                         + r")(?![^\W\d_])")
# Environments that run Lua or write a file, refused in raw LaTeX kept
# at --trust-latex yes as LATEX_READS's own names are (\begin{X} runs \X).
LATEX_RUNS_ENVIRONMENTS = ("luacode", "luacode*", "luacodestar", "filecontents",
                           "filecontents*", "VerbatimOut", "verbatimwrite", "scontents",
                           "luadraw", "directluaenv")
# TeX's notation for a character by its code (^^75 is u), which can spell
# a command no list sees; a formula has no use for two carets in a row.
CARETS = "^^"
# A control sequence as TeX reads it: a backslash and the letters after it
# (LuaTeX's letters are Unicode's), or one character that isn't a letter.
CONTROL = re.compile(r"\\([^\W\d_]+|.)", re.S)
# \begin{name} runs \name, so an environment is held to texmath's. In
# a formula, \begin and \end are each followed by a tab or space, at most
# one line's end, and the name in braces, nothing else: TeX finds the
# name past a comment and past what it ignores (U+FEFF) too.
ENVIRONMENT_NAME = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?\{([^{}]*)\}")
# Raw LaTeX's \begin and \end, once comments are taken out: the name
# braced after white space, or nothing a name can be read from.
RAW_ENVIRONMENT = re.compile(r"\\(?:begin|end)(?![^\W\d_])\s*(?:\{\s*([^{}]*?)\s*\})?")
PLAIN_NAME = re.compile(r"[A-Za-z0-9@*:._-]+")
RAW_COMMENT = re.compile(r"(\\.)|%[^\n]*(?:\n[ \t]*)?", re.S)
# Characters TeX ignores (U+FEFF, ^^@) or takes for invalid (the vertical
# tab, DEL) and other control characters, which no formula needs and which
# TeX reads otherwise than a check does.
UNREAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufeff]")
MATH_ENVIRONMENTS = frozenset(
    name + star for name in ("array", "eqnarray", "align", "aligned", "alignat", "alignedat",
                             "flalign", "flaligned", "cases", "matrix", "smallmatrix",
                             "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "split",
                             "multline", "multlined", "gather", "gathered", "equation",
                             "subarray")
    for star in ("", "*"))
_MATH_COMMANDS = []
# Front matter that names a file a run or Pandoc reads.
FILE_KEYS = ("bibliography", "csl", "css", "cover-image", "epub-cover-image",
             "include-in-header", "include-before-body", "include-after-body",
             "reference-doc", "template", "citation-abbreviations")
NAMING_KEYS = ("src", "href", "data", "poster")
REMOVE = object()


class Stop(Exception):
    """The import can't go on; the message says why."""


def prefix_problem(prefix):
    """Why prefix can't name imported pages, or None."""
    if not isinstance(prefix, str) or not PREFIX.match(prefix) \
            or len(prefix) > LONGEST_PREFIX:
        return (f"--prefix {projectpaths.shown(prefix)} isn't a prefix: a lowercase letter, then "
                f"lowercase letters and digits, single hyphens between them, {LONGEST_PREFIX} "
                "characters at most (econ, soc-3e)")
    import latextrust
    if prefix in latextrust.JOB_NAMES:
        # Its pages, input-mathml.html among them, would be named as a
        # build's LaTeX names its own job's files, which it looks for at
        # a part's top and reads, latex-lab's -mathml.html as TeX.
        return (f"--prefix {prefix} names pages as LaTeX names a build's own files "
                f"({prefix}-mathml.html, which LaTeX reads as TeX), whatever --trust-latex "
                "says; give another")
    return None


# ---------------------------------------------------------------------------
# The other book
# ---------------------------------------------------------------------------

class Source:
    """The other book, opened: top its folder (extracted, for an
    archive), kept its manifest or None, project its settings, label how
    a message names it. close() removes what was extracted."""

    def __init__(self, top, kept, project, label, work=None):
        self.top, self.kept, self.project, self.label, self.work = \
            top, kept, project, label, work

    def close(self):
        if self.work:
            shutil.rmtree(self.work, ignore_errors=True)
            self.work = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def open_source(path, fetch=None):
    """The book at path, an archive or a project's folder, opened as the
    module's description has it. fetch(data, manifest), as
    archives.extract takes it, completes a thin archive. Raises Stop."""
    label = projectpaths.shown(path)
    if os.path.isdir(path):
        top = os.path.abspath(path)
        if not projectpaths.is_tree(top):
            raise Stop(f"{label} isn't a project laid out with a folder for each part under "
                       "src/.")
        why = projectpaths.refused_link(top)
        if not why:
            try:
                parts = sorted(e.name for e in os.scandir(os.path.join(top, "src")))
            except OSError:
                parts = []
            why = projectpaths.refused_link(top, parts)
        if why:
            raise Stop(f"{label}: {why}. Nothing was imported.")
        try:
            kept = projectarchive.read(top)
        except projectarchive.Problem as error:
            raise Stop(f"{label}'s {projectarchive.NAME} can't be read: {error}")
        return Source(top, kept, _settings(top, label), label)
    if not os.path.isfile(path):
        raise Stop(f"{label} isn't there.")
    work = projectpaths.mkdtemp(prefix="importing-")
    try:
        try:
            checked, top = archives.extract(path, os.path.join(work, "book"), fetch=fetch,
                                            outputs=False)
        except archives.Stop as error:
            raise Stop((f"{label}: " + str(error)).replace("Nothing was extracted.",
                                                           "Nothing was imported."))
        if checked.kind != "project":
            raise Stop(f"{label} isn't a project archive, so it has no pages to import.")
        return Source(top, checked.manifest, _settings(top, label), label, work)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


def _settings(top, label):
    try:
        return projectarchive.settings(top)
    except oerconfig.ConfigError as error:
        raise Stop(f"{label}'s settings can't be read: " + str(error))


def of_part(project, part):
    """The settings with the part's own license and licenses in place of
    the project's, where it gives them, as a run of the part has them
    (oerconfig.resolve)."""
    parts = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    block = parts.get(part) if isinstance(parts.get(part), dict) else {}
    own = {key: block[key] for key in ("license", "licenses") if block.get(key) is not None}
    if "licenses" in own:
        own["licenses"] = licenses.check_entries(own["licenses"], "licenses")[0]
    return dict(project, **own)


def split_levels(top, part, must=False):
    """The levels the part's targets cut its pages at (pages.split_level,
    0 where a target cuts none). Where the settings can't be read: an
    empty set, or with must oerconfig.ConfigError, for a caller that
    can't go on without them."""
    try:
        return {int(resolved["pages.split_level"])
                for _, resolved, own in inputs.targets(top) if own == part}
    except (oerconfig.ConfigError, TypeError, ValueError) as error:
        if must:
            raise oerconfig.ConfigError(str(error)) from None
        return set()


def part_kind(project, part):
    parts = project.get("parts") if isinstance(project, dict) else None
    block = parts.get(part) if isinstance(parts, dict) else None
    return str((block or {}).get("kind") or "book") if isinstance(block, dict) else "book"


def passthrough(project):
    value = str(project.get("passthrough", "_pt") or "").strip("/") \
        if isinstance(project, dict) else "_pt"
    return value if value and projectarchive._safe_path(value) and "/" not in value else ""


def _plain_file(full):
    return os.path.isfile(full) and not os.path.islink(full)


class Pages:
    """A part's pages: pages {stem: path from the part's folder}, the
    pass-through folder's among them ("_pt/about.html"); variants {stem:
    [path]} (ch03.instructors.md for ch03)."""

    def __init__(self, folder, pt):
        self.folder, self.pt = folder, pt
        self.pages, self.variants = collections.OrderedDict(), collections.defaultdict(list)
        top = []
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            names = []
        for name in names:
            if name.startswith(".") or name.lower() in REPOSITORY_FILES \
                    or not name.lower().endswith(SOURCE_EXTENSIONS) \
                    or not _plain_file(os.path.join(folder, name)):
                continue
            top.append(name)
        stems = {os.path.splitext(n)[0] for n in top}
        for name in top:
            stem = os.path.splitext(name)[0]
            first = stem.split(".", 1)[0]
            if "." in stem and first in stems and first != stem:
                self.variants[first].append(name)
            else:
                self.pages[stem] = name
        if pt and os.path.isdir(os.path.join(folder, pt)) \
                and not os.path.islink(os.path.join(folder, pt)):
            for name in sorted(os.listdir(os.path.join(folder, pt))):
                if name.startswith(".") or not name.lower().endswith((".html", ".md")) \
                        or not _plain_file(os.path.join(folder, pt, name)):
                    continue
                stem = os.path.splitext(name)[0]
                self.pages.setdefault(stem, f"{pt}/{name}")

    def choose(self, names):
        """The stems names choose, in the pages' order: a page's name, its
        file's name, or a pattern (ch03-*). Every page where names is
        empty. Raises Stop naming each that chooses nothing."""
        if not names:
            return list(self.pages)
        chosen, unknown = set(), []
        for name in names:
            hit = set()
            if any(c in name for c in "*?["):
                hit = {s for s in self.pages if fnmatch.fnmatchcase(s, name)}
            elif name in self.pages:
                hit = {name}
            else:
                hit = {s for s, p in self.pages.items() if name in (p, posixpath.basename(p))}
            if not hit:
                unknown.append(name)
            chosen |= hit
        if unknown:
            listed = ", ".join(projectpaths.shown(n) for n in unknown[:10])
            raise Stop(f"No page of the part is named {listed}"
                       + (f", and {len(unknown) - 10} more" if len(unknown) > 10 else "")
                       + ". Nothing was imported.")
        return [s for s in self.pages if s in chosen]


# ---------------------------------------------------------------------------
# Reading a page
# ---------------------------------------------------------------------------

# Where Pandoc reads another book's pages: "bwrap" or "landlock" (confine
# sets it), or "none" with --no-sandbox. None until confine is called, and
# read_json then calls it as the import does by default.
CONFINED = None


def confine(sandboxed=True, whose="the other book's", ending="Nothing was imported."):
    """Say how Pandoc reads the pages: in a sandbox of its own where
    sandboxed, bubblewrap's or else Landlock's (sandbox.available), and
    Stop where neither can be had, its message saying whose pages and
    ending as the program's do; without one where not (--no-sandbox).
    The limits are the program's own, which every program it starts
    inherits (limits.Limits.apply)."""
    global CONFINED
    if not sandboxed:
        CONFINED = "none"
        return
    kind, why = sandbox.available()
    if kind is None:
        raise Stop("Neither bubblewrap nor Landlock can be used here, so Pandoc can't read "
                   f"{whose} pages kept from the rest of the computer ({why}); "
                   f"--no-sandbox reads them without it. {ending}")
    if kind == "landlock":
        print(sandbox.landlock_warning(why, f"{whose} pages and files are read",
                                       browser=False),
              file=sys.stderr)
    CONFINED = kind


def pandoc_problem():
    """Why Pandoc can't read a page here, or None."""
    return None if shutil.which(pandocrun.PANDOC[0]) else "Pandoc isn't on the path"


def _pandoc_readable(pandoc):
    """What Pandoc reads beside the system's: its own folder, the run's
    Markdown reader, and HTML_FILTERS, by sandbox.apart_shown's rules."""
    return sandbox.apart_shown([os.path.dirname(os.path.realpath(pandoc)), MARKDOWN_READER,
                                MESSAGES, PLAYERS,
                                *(f for names in HTML_FILTERS.values() for f in names)])


def read_json(path, ext):
    """A page read by Pandoc as a run reads it, as JSON. Pandoc reads a copy
    of the page in a folder of its own, in its own sandbox (--sandbox: it
    reads the page and nothing else), and, unless --no-sandbox, in a
    sandbox of the machine's (confine) that shows it that folder alone,
    writable, besides the system's, its own folder, and the reader; with
    no network; under the import's limits. Raises Stop."""
    return _read_sandboxed(path, "page" + ext, lambda page: ["-f", READERS[ext], page])


def read_as_cut(path, ext):
    """A Markdown or HTML page as read_json reads it, with a run's own
    filters over its HTML, for the headings a run finds in it: <h2> with
    its end tag a heading, its <br> a space and its picture its alt text;
    one in a comment or a script, or with no end tag, none. Raises Stop."""
    return _read_sandboxed(path, "page" + ext, lambda page: [
        "-f", READERS[ext], *("--lua-filter=" + name for name in HTML_FILTERS[ext]), page])


def read_metadata_json(path):
    """A page file's metadata, the file pdf.metadata names, read by Pandoc
    as a PDF's build reads it (build-pdf.py's metadata_of), as JSON: a
    YAML file as --metadata-file, beside no page, and any other as a
    Markdown page, its metadata the YAML blocks in it; each value
    Markdown, as Pandoc's markdown reader reads it. In read_json's
    sandboxes, which show Pandoc the copy alone. Raises Stop."""
    if path.lower().endswith((".yaml", ".yml")):
        def arguments(page):
            empty = os.path.join(os.path.dirname(page), "empty.md")
            with open(empty, "w", encoding="utf-8"):
                pass
            return ["-f", "markdown", "--metadata-file", page, empty]
        return _read_sandboxed(path, "page.yaml", arguments)
    return _read_sandboxed(path, "page.md", lambda page: ["-f", "markdown", page])


def _read_sandboxed(path, name, arguments):
    """A copy of the file at path, named name in a folder of its own, read
    by Pandoc in read_json's sandboxes, as JSON: arguments(the copy's
    path) gives the reader and what it reads. Raises Stop."""
    if CONFINED is None:
        confine()
    pandoc = shutil.which(pandocrun.PANDOC[0])
    if not pandoc:
        raise Stop("Pandoc couldn't be found")
    pandoc = os.path.realpath(pandoc)
    work = projectpaths.mkdtemp(prefix="import-read-")
    try:
        page = os.path.join(work, name)
        shutil.copyfile(path, page)
        os.makedirs(os.path.join(work, "data"))
        # pandocrun's command, its empty data folder one inside what the
        # sandbox shows.
        command = pandocrun.command(pandoc)
        command[command.index("--data-dir") + 1] = os.path.join(work, "data")
        command += ["--sandbox", "-t", "json", "-o", os.path.join(work, "page.json"),
                    *arguments(page)]
        env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
        if os.environ.get("GHCRTS"):
            env["GHCRTS"] = os.environ["GHCRTS"]
        try:
            if CONFINED == "bwrap":
                done = sandbox.apart(command, _pandoc_readable(pandoc), work, env,
                                     PANDOC_SECONDS)
                code, said = done.returncode, done.stderr
            else:
                preexec = None
                if CONFINED == "landlock":
                    # No /proc, which Pandoc doesn't read
                    # (sandbox.narrow_started).
                    readable = ["/usr", "/dev/urandom", "/dev/random"] \
                        + [os.path.join(os.sep, n) for n in sandbox.TOP_SYSTEM] \
                        + sandbox.etc_shown() + _pandoc_readable(pandoc)
                    writable = [os.path.realpath(work), "/dev/null"]
                    preexec = lambda: sandbox.landlock_restrict(  # noqa: E731
                        readable, writable)
                done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL,
                                      timeout=PANDOC_SECONDS, cwd=work, env=env,
                                      start_new_session=True, preexec_fn=preexec)
                code, said = done.returncode, done.stderr.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            raise Stop(f"Pandoc took longer than {PANDOC_SECONDS} seconds to read it")
        except OSError as error:
            raise Stop(f"Pandoc couldn't be started ({error.strerror or error})")
        if code != 0:
            lines = said.strip().splitlines()
            raise Stop("Pandoc couldn't read it" + (f" ({lines[-1][:200]})" if lines else ""))
        # Read as data the sandboxed Pandoc wrote, through no link, bounded.
        try:
            return pandocrun.loads(renaming.read_below(work, "page.json", MOST_JSON)
                                   .decode("utf-8"))
        except (renaming.Refused, OSError, ValueError):
            raise Stop("Pandoc's reading of it isn't JSON, or isn't a file of its own")
        except pandocrun.TooDeep:
            # The walks here call themselves at each level.
            raise Stop(f"Pandoc reads it nested more than {pandocrun.MAX_JSON_DEPTH} levels "
                       "deep, deeper than a book's pages nest and than the import reads")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _attr_of(node):
    kind, content = node.get("t"), node.get("c")
    if kind in ("Header",):
        return content[1]
    if kind in ("Image", "Link", "Span", "Div", "Code", "CodeBlock", "Table", "Figure"):
        return content[0]
    return None


def raw_html(node):
    return node.get("t") in ("RawBlock", "RawInline") and \
        str(node["c"][0]).lower() in ("html", "html5", "html4")


def raw_latex(node):
    return node.get("t") in ("RawBlock", "RawInline") and \
        str(node["c"][0]).lower() in ("latex", "tex", "context")


# What markup names a file by: an element's src, href, data, and poster,
# SVG's xlink:href, each candidate of a srcset, and a style's url().
ATTRIBUTE = re.compile(r"""(\b(?:src|href|data|poster)\s*=\s*)("[^"]*"|'[^']*'|[^\s>"']+)""",
                       re.I)
SRCSET = re.compile(r"""(\bsrcset\s*=\s*)("[^"]*"|'[^']*')""", re.I)
CSS_URL = re.compile(r"""(url\(\s*)("[^"]*"|'[^']*'|[^)\s"']*)(\s*\))""", re.I)
# A stylesheet's @import given as a bare string, which a browser follows
# as it follows url().
CSS_IMPORT = re.compile(r"""(@import\s+)("[^"]*"|'[^']*')()""", re.I)
ANCHOR_OPEN = re.compile(r"""^<a\b[^>]*?\bhref\s*=\s*("[^"]*"|'[^']*'|[^\s>"']+)[^>]*>$""", re.I)
ANCHOR_CLOSE = re.compile(r"^</a\s*>$", re.I)


def _unquote(value):
    return value[1:-1] if value[:1] in "\"'" and value[-1:] == value[:1] else value


def markup_refs(text, links=True):
    """[(value, link)] of every reference in markup: an attribute's value
    unescaped, as Pandoc's reader takes it; link where it's an href."""
    found = []
    for name, value in ATTRIBUTE.findall(text or ""):
        found.append((html.unescape(_unquote(value)), "href" in name.lower()))
    for _, value in SRCSET.findall(text or ""):
        for candidate in html.unescape(_unquote(value)).split(","):
            if candidate.strip():
                found.append((candidate.strip().split()[0], False))
    for pattern in (CSS_URL, CSS_IMPORT):
        for _, value, _ in pattern.findall(text or ""):
            found.append((html.unescape(_unquote(value)), False))
    return [(v, link) for v, link in found if v and (links or not link)]


def rewrite_markup(text, change, removes=()):
    """markup with each reference change(value, link) gives anew written
    so, and each anchor whose href is in removes made its contents."""
    def value_of(raw):
        return html.unescape(_unquote(raw))

    def written(raw, new):
        quote = raw[:1] if raw[:1] in "\"'" else ""
        escaped = html.escape(new, quote=False).replace('"', "&quot;") if quote != "'" \
            else html.escape(new, quote=False).replace("'", "&#x27;")
        return f"{quote}{escaped}{quote}"

    if removes:
        def unwrap(m):
            return m.group(3) if value_of(m.group(2)) in removes else m.group(0)
        # The words up to the anchor's end, never past another anchor's
        # start, so that unclosed anchors can't make it quadratic; each
        # opening tried once for its tag's end, none after the last closing;
        # and each tried by position (_Unwrapped), the pattern's match.
        text = htmlparse.opened_sub(_Unwrapped(text), unwrap, text, UNWRAPPED_CLOSE)

    def attribute(m):
        old = value_of(m.group(2))
        new = change(old, "href" in m.group(1).lower())
        return m.group(0) if new in (None, old, REMOVE) else m.group(1) + written(m.group(2), new)

    def srcset(m):
        raw = m.group(2)
        quote = raw[:1]
        parts = []
        for candidate in html.unescape(_unquote(raw)).split(","):
            bits = candidate.strip().split(None, 1)
            if not bits:
                parts.append(candidate)
                continue
            new = change(bits[0], False)
            if new not in (None, REMOVE):
                bits[0] = new
            parts.append(" ".join(bits))
        joined = ", ".join(parts)
        return m.group(1) + quote + html.escape(joined, quote=False).replace(quote, html.escape(
            quote)) + quote if joined != html.unescape(_unquote(raw)) else m.group(0)

    def url(m):
        old = value_of(m.group(2))
        new = change(old, False)
        return m.group(0) if new in (None, old, REMOVE) else \
            m.group(1) + written(m.group(2), new) + m.group(3)
    text = ATTRIBUTE.sub(attribute, text)
    text = SRCSET.sub(srcset, text)
    return CSS_IMPORT.sub(url, CSS_URL.sub(url, text))


def page_refs(doc, docx=False):
    """[(value, link)] of every reference in a page's JSON: a picture, a
    link, what raw HTML and an element's attributes and style name. A Word
    page's pictures are inside it, and aren't references."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            kind, content = node.get("t"), node.get("c")
            try:
                if kind == "Image" and not docx:
                    found.append((content[2][0], False))
                elif kind == "Link":
                    found.append((content[2][0], True))
                elif raw_html(node):
                    found.extend(markup_refs(content[1]))
                attr = _attr_of(node)
                if attr and len(attr) > 2:
                    for key, value in attr[2]:
                        if key.lower() in NAMING_KEYS:
                            found.append((value, key.lower() == "href"))
                        elif key.lower() == "style":
                            found.extend(markup_refs(f'style="{html.escape(value)}"'))
            except (KeyError, IndexError, TypeError):
                pass
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(doc.get("blocks"))
    walk(doc.get("meta"))
    return found


def raw_latex_blocks(doc):
    """Each raw LaTeX block or inline in a page's JSON, its front matter's
    (header-includes) among them, as text, in order."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if raw_latex(node):
                found.append(str(node["c"][1]))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(doc.get("blocks"))
    walk(doc.get("meta"))
    return found


def math_commands():
    """The control sequences a formula may hold, from
    lib/math-commands.txt (texmath's), read once."""
    if not _MATH_COMMANDS:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "math-commands.txt")
        with open(path, encoding="utf-8") as fh:
            _MATH_COMMANDS.append(frozenset(
                line.rstrip("\n") for line in fh
                if line.rstrip("\n") and not line.startswith("# ")) | {" "})
    return _MATH_COMMANDS[0]


def formula_problem(tex):
    """Why a formula's TeX can't come in, or None: TeX's ^^ notation, a
    control sequence texmath doesn't know (math_commands), or an
    environment it doesn't; braces that don't balance, or an environment
    begun and not ended in it, since LaTeX would take what follows the
    formula (the next table cell's code, say) into it; or a backtick
    before a brace, which \\char reads as a number where a check counts
    a brace. Held to what math uses, not to a list of what reads a file
    or runs code, since TeX can name a command in more ways than any such
    list holds."""
    tex = str(tex)
    if CARETS in tex:
        return "it writes a character as ^^ and its code, which can spell any command"
    unread = UNREAD.search(tex)
    if unread:
        return (f"it holds a character TeX ignores or refuses (U+{ord(unread.group()):04X}), "
                "which can hide what it reads")
    bare = CONTROL.sub("", tex)
    if "%" in bare:
        return "it holds a comment (%), which can hide what TeX reads after it"
    if "`{" in bare or "`}" in bare:
        return "it holds a backtick before a brace, which TeX can read as a number"
    depth = 0
    for character in bare:
        depth += {"{": 1, "}": -1}.get(character, 0)
        if depth < 0:
            break
    if depth:
        return ("its braces don't balance, so LaTeX could read what's around it as part "
                "of it")
    controls = list(CONTROL.finditer(tex))
    allowed = math_commands()
    unknown = sorted({m.group(1) for m in controls} - allowed)
    if unknown:
        return ("it holds " + ", ".join("\\" + projectpaths.shown(n) for n in unknown[:3])
                + ", outside math as texmath reads it")
    for m in controls:
        if m.group(1) not in ("begin", "end"):
            continue
        named = ENVIRONMENT_NAME.match(tex, m.end())
        if not named:
            return (f"its \\{m.group(1)} isn't followed by an environment's name in braces, "
                    "so what it runs can't be told")
        if named.group(1) not in MATH_ENVIRONMENTS:
            return ("it begins an environment, " + projectpaths.shown(named.group(1))
                    + ", that isn't one of math's")
    opened = []
    for m in controls:
        if m.group(1) == "begin":
            opened.append(ENVIRONMENT_NAME.match(tex, m.end()).group(1))
        elif m.group(1) == "end":
            name = ENVIRONMENT_NAME.match(tex, m.end()).group(1)
            if not opened or opened.pop() != name:
                return ("it ends an environment, " + projectpaths.shown(name)
                        + ", it didn't begin")
    if opened:
        return ("it begins an environment, " + projectpaths.shown(opened[-1])
                + ", it doesn't end, so LaTeX would read what follows it as part of it")
    return None


def raw_latex_problem(tex):
    """Why raw LaTeX an import keeps at --trust-latex yes is still refused:
    TeX's ^^ notation, a character TeX ignores or refuses, a command
    LATEX_READS names, or a \\begin or \\end whose environment is one of
    them or one that runs Lua or writes a file (LATEX_RUNS_ENVIRONMENTS),
    or that has no plain name in braces after it (as where \\begin is
    given another name, or the name is a command's, which TeX expands),
    comments taken out first, since TeX reads past them."""
    tex = str(tex)
    if CARETS in tex or UNREAD.search(tex) or LATEX_READS.search(tex):
        return True
    bare = RAW_COMMENT.sub(lambda m: m.group(1) or "", tex)
    if LATEX_READS.search(bare):
        return True
    for m in RAW_ENVIRONMENT.finditer(bare):
        name = m.group(1)
        if name is None or not PLAIN_NAME.fullmatch(name) \
                or name.rstrip("*") in LATEX_READ_NAMES or name in LATEX_RUNS_ENVIRONMENTS:
            return True
    return False


def page_problems(doc, level="onlysafe"):
    """What in a page's JSON the import refuses: what --trust-latex's level
    refuses of its formulas and raw LaTeX (latextrust.refused, the one
    check the merge, an unpacked project's report, and a build make too;
    at yes, raw LaTeX held to raw_latex_problem and formulas to
    formula_problem, since no later build checks the project's own pages
    that way; no, which runs no TeX, is onlymath here), each named with
    its text; and front matter that names a file."""
    import latextrust
    found = []
    refusals = latextrust.refused(doc, level, denylist=level == "yes")
    for refusal in refusals[:3]:
        text = " ".join(refusal.text.split())
        found.append(f"{refusal.what} of it, {projectpaths.shown(text[:60])}"
                     + ("..." if len(text) > 60 else "") + f", can't come in at --trust-latex "
                     f"{level}: {refusal.why}")
    if len(refusals) > 3:
        found.append(f"and {len(refusals) - 3} more of its formulas or raw LaTeX")
    for key in FILE_KEYS:
        if key in (doc.get("meta") or {}):
            found.append(f"its front matter names a file ({key}), which the import doesn't "
                         "rewrite")
    return found


def expected(doc, change, removes, docx=False):
    """The page's JSON as it should read once each reference is rewritten:
    change(value, link) gives a new value, or REMOVE for a link made its
    words."""
    doc = copy.deepcopy(doc)

    def inlines(items):
        out, drop_close = [], 0
        for node in items:
            if isinstance(node, dict) and node.get("t") == "Link" \
                    and change(node["c"][2][0], True) is REMOVE:
                out.extend(inlines(node["c"][1]))
                continue
            if isinstance(node, dict) and node.get("t") == "RawInline" and raw_html(node):
                opened = ANCHOR_OPEN.match(node["c"][1].strip())
                if opened and html.unescape(_unquote(opened.group(1))) in removes:
                    drop_close += 1
                    continue
                if drop_close and ANCHOR_CLOSE.match(node["c"][1].strip()):
                    drop_close -= 1
                    continue
            out.append(walk(node))
        return out

    def walk(node):
        if isinstance(node, list):
            if node and all(isinstance(n, dict) and "t" in n for n in node):
                return inlines(node)
            return [walk(n) for n in node]
        if not isinstance(node, dict):
            return node
        kind = node.get("t")
        node = {k: (walk(v) if k == "c" else v) for k, v in node.items()}
        content = node.get("c")
        try:
            if kind == "Image" and not docx:
                new = change(content[2][0], False)
                if new not in (None, REMOVE):
                    content[2][0] = new
            elif kind == "Link":
                new = change(content[2][0], True)
                if new not in (None, REMOVE):
                    content[2][0] = new
            elif raw_html(node):
                content[1] = rewrite_markup(content[1], change, removes)
            attr = _attr_of(node)
            if attr and len(attr) > 2:
                for pair in attr[2]:
                    if pair[0].lower() in NAMING_KEYS:
                        new = change(pair[1], pair[0].lower() == "href")
                        if new not in (None, REMOVE):
                            pair[1] = new
                    elif pair[0].lower() == "style":
                        pair[1] = html.unescape(rewrite_markup(
                            f'style="{html.escape(pair[1])}"', change)[len('style="'):-1])
        except (KeyError, IndexError, TypeError):
            pass
        return node
    return {"blocks": walk(doc.get("blocks")), "meta": walk(doc.get("meta"))}


def _forms(old, new):
    """(written, rewritten) pairs: a value as Pandoc's reader gives it may
    be written escaped as HTML, or with a space where it gives %20."""
    pairs = [(old, new)]
    if "&" in old:
        pairs.append((html.escape(old, quote=False), html.escape(new, quote=False)))
    if "%20" in old:
        pairs.append((old.replace("%20", " "), new.replace("%20", " ")))
    return pairs


TEXT = r"((?:[^\[\]\\]|\\.|\[(?:[^\[\]\\]|\\.)*\])*)"


# Where Markdown names a file or a page: a link's opening up to its target,
# after which a removed link's tail is matched; a target's opening (a link's
# or a picture's); a reference's definition's.
LINK_OPENING = re.compile(r"(?<!!)\[" + TEXT + r"\]\(\s*<?")
LINK_TAIL = re.compile(r""">?(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)(?:\{[^{}\n]*\})?""")
TARGET_OPENING = re.compile(r"\]\(\s*<?")
TARGET_END = re.compile(r">?(?:\s|\))")
DEFINITION_OPENING = re.compile(r"^[ ]{0,3}\[[^\]\n]+\]:[ \t]*<?", re.M)
DEFINITION_END = re.compile(r">?(?:[ \t]|$)", re.M)


def _form_at(text, at, forms, lengths, end):
    """The longest of forms (a set, its lengths given longest first) that
    text holds at at, with end matching after it, or None."""
    for length in lengths:
        form = text[at:at + length]
        if form in forms and end.match(text, at + length):
            return form
    return None


def rewrite_markdown(text, changes, removes):
    """A Markdown page's text with each reference in changes {value: new}
    rewritten where Markdown names a file or a page (a link's or a
    picture's target, a reference's definition) and in its raw HTML, and
    each link whose target is in removes made its words. One pass for each
    kind of place, each target looked up by its length among the forms
    (_forms), so a page of many links is rewritten in time near its
    length."""
    gone = {form for old in removes for form, _ in _forms(old, old)}
    if gone:
        lengths = sorted({len(f) for f in gone}, reverse=True)
        out, at = [], 0
        while True:
            m = LINK_OPENING.search(text, at)
            if not m:
                break
            form = _form_at(text, m.end(), gone, lengths, LINK_TAIL)
            if form is None:
                out.append(text[at:m.end()])
                at = m.end()
                continue
            tail = LINK_TAIL.match(text, m.end() + len(form))
            out.append(text[at:m.start()] + m.group(1))
            at = tail.end()
        text = "".join(out) + text[at:]
    renamed = {}
    for old, new in sorted(changes.items(), key=lambda kv: len(kv[0]), reverse=True):
        for form, to in _forms(old, new):
            renamed.setdefault(form, to)
    if renamed:
        lengths = sorted({len(f) for f in renamed}, reverse=True)
        for opening, end in ((TARGET_OPENING, TARGET_END), (DEFINITION_OPENING, DEFINITION_END)):
            out, at = [], 0
            while True:
                m = opening.search(text, at)
                if not m:
                    break
                form = _form_at(text, m.end(), renamed, lengths, end)
                out.append(text[at:m.end()] + (renamed[form] if form is not None else ""))
                at = m.end() + (len(form) if form is not None else 0)
            text = "".join(out) + text[at:]
    return rewrite_markup(text, lambda v, link: changes.get(v), set(removes))


def rewrite_html(text, changes, removes):
    return rewrite_markup(text, lambda v, link: changes.get(v), set(removes))


RELATIONSHIP = re.compile(r"<Relationship\b[^<>]*?/?>", re.S)


def _refuse_entity(*args):
    raise ValueError("declare an entity, which a Word file's relationships don't")


def _xml_root(text):
    """The root element of XML read by expat with no entity declared and
    none fetched, or ValueError: a .rels part comes in another's book, and
    an entity declared in it could make the reading take the memory."""
    import xml.etree.ElementTree as ET
    from xml.parsers import expat
    builder = ET.TreeBuilder()
    parser = expat.ParserCreate(namespace_separator="}")
    parser.buffer_text = True
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.EntityDeclHandler = _refuse_entity
    parser.UnparsedEntityDeclHandler = _refuse_entity
    parser.ExternalEntityRefHandler = _refuse_entity
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    try:
        parser.Parse(text.encode("utf-8") if isinstance(text, str) else text, True)
    except expat.ExpatError as error:
        raise ValueError(f"aren't XML ({error})") from None
    return builder.close()


def relationships_problem(text):
    """Why a Word page's relationships (a .rels part's text) can't be
    taken, read as XML, or None: a picture or a file linked from outside
    the page, which isn't the page's to carry, whatever its address is
    rewritten to; or a relationship the text's own reading (RELATIONSHIP)
    doesn't find, such as one under a prefix, which it wouldn't rewrite."""
    try:
        root = _xml_root(text)
    except ValueError as error:
        return f"its relationships {error}"
    found = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "Relationship"]
    if len(found) != len(RELATIONSHIP.findall(text)):
        return "its relationships are written in a form the import doesn't read"
    for element in found:
        if element.get("TargetMode") != "External" \
                or element.get("Type", "").endswith("/hyperlink"):
            continue
        target = element.get("Target", "")
        if not SCHEME.match(target):
            return (f"it links a picture or a file from outside itself "
                    f"({projectpaths.shown(target)}), which isn't the page's to carry")
    return None


def docx_problem(data):
    """Why a Word page's zip can't be read, or would expand past what a
    bag's members may (lib/bags.py), or None; asked before Pandoc reads
    it, as before it's rewritten."""
    try:
        infos = zipfile.ZipFile(io.BytesIO(data)).infolist()
    except bags.UNREAD_ZIP as error:
        return f"it isn't a Word file ({bags.why_unread(error)})"
    if sum(i.file_size for i in infos) > DOCX_MOST or any(
            i.file_size > bags.RATIO_FROM
            and i.file_size > bags.MOST_RATIO * max(i.compress_size, 1) for i in infos):
        return (f"it would expand past {DOCX_MOST >> 30} GB, or a part of it more than "
                f"{bags.MOST_RATIO} times")
    return None


# A Word page's hyperlink, empty or holding its words (Word nests none),
# and the relationship its r:id names.
HYPERLINK = re.compile(r"<w:hyperlink\b([^<>]*?)(/>|>(.*?)</w:hyperlink>)", re.S)
HYPERLINK_ID = re.compile(r"""\br:id\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def rewrite_docx(data, change):
    """A Word page's bytes with each link to a file outside it rewritten:
    a relationship whose target leads out of the file, given its new
    value, and a link to a page not imported unwrapped, its words kept.
    Returns (bytes, problems). A picture linked from outside the file is a
    problem: it isn't the page's to carry; so is a part that holds more
    than the zip says, or is damaged, which bags.read_member refuses."""
    problem = docx_problem(data)
    if problem:
        return data, [problem]
    try:
        return _rewritten_docx(data, change)
    except bags.UNREAD_ZIP as error:
        return data, [f"a part of it can't be read ({bags.why_unread(error, 'it')})"]


def _rewritten_docx(data, change):
    """rewrite_docx's work, on a zip docx_problem has passed."""
    problems = []
    zf = zipfile.ZipFile(io.BytesIO(data))
    infos = zf.infolist()
    # Only the relationships and the parts they belong to are read whole
    # and changed; every other member is copied through as it streams.
    members = {}
    unwrap = collections.defaultdict(set)
    for info in infos:
        name = info.filename
        if not re.match(r"word/_rels/[^/]+\.xml\.rels\Z", name):
            continue
        # As a parser reads it (xmltext.plain): a stranger's comment of
        # thousands of tags cost the patterns their square.
        text = xmltext.plain(bags.read_member(zf, info).decode("utf-8", "replace"))
        part = "word/" + name[len("word/_rels/"):-len(".rels")]
        problem = relationships_problem(text)
        if problem:
            problems.append(problem)
            continue

        def relation(m):
            attrs = dict((key, a if a or not b else b) for key, a, b in re.findall(
                r"""(?<!\w)(\w+)\s*=\s*(?:"([^"]*)"|'([^']*)')""", m.group(0)))
            if attrs.get("TargetMode") != "External":
                return m.group(0)
            target = html.unescape(attrs.get("Target", ""))
            link = attrs.get("Type", "").endswith("/hyperlink")
            new = change(target, link)
            if new is REMOVE:
                unwrap[part].add(attrs.get("Id", ""))
                return m.group(0)
            if new in (None, target):
                return m.group(0)
            return re.sub(r"""(\bTarget\s*=\s*)(?:"[^"]*"|'[^']*')""",
                          lambda t: t.group(1) + f'"{html.escape(new)}"', m.group(0), count=1)
        new_text = RELATIONSHIP.sub(relation, text)
        if new_text != text:
            members[name] = new_text.encode("utf-8")
    names = {i.filename for i in infos}
    for part, ids in unwrap.items():
        if part not in names:
            continue
        text = xmltext.plain(bags.read_member(zf, part).decode("utf-8", "replace"))

        def unwrapped(m, ids=ids):
            rid = HYPERLINK_ID.search(m.group(1))
            if not rid or (rid.group(1) if rid.group(1) is not None else rid.group(2)) not in ids:
                return m.group(0)
            return m.group(3) or ""
        # Every link of the part in one pass, its relationship looked up.
        members[part] = HYPERLINK.sub(unwrapped, text).encode("utf-8")
    if not members:
        return data, problems
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as written:
        for info in infos:
            made = zipfile.ZipInfo(info.filename, info.date_time)
            made.compress_type = info.compress_type
            made.external_attr = info.external_attr
            if info.filename in members:
                written.writestr(made, members[info.filename])
            else:
                with zf.open(info) as source, written.open(made, "w") as dest:
                    shutil.copyfileobj(source, dest, 1 << 20)
    return out.getvalue(), problems


# ---------------------------------------------------------------------------
# The plan
# ---------------------------------------------------------------------------

class Plan:
    """What an import would do, made whole before anything is written:
    files {path from the project's top: bytes}; refused [(page, why)];
    rows, the report's; appends {sidecar's path: (header, rows, new)};
    proposal, project-imported.yaml's text (or None); notes, for the
    person; active {page: [(what, count, example)]}."""

    def __init__(self):
        self.files = collections.OrderedDict()
        self.refused, self.rows, self.notes = [], [], []
        self.appends = collections.OrderedDict()
        self.proposal = None
        self.active = collections.OrderedDict()
        self.pages, self.copied = [], []
        # The license the imported pages take, where it isn't the other
        # book's, and the statement of the right to adapt them, for
        # based_on and the pages' licenses: entry (Rights).
        self.relicense, self.permission = "", ""
        self.page_permissions = {}
        # The bytes files holds, held to MOST_PLANNED.
        self.planned = 0


class _Context:
    def __init__(self, source_part, dest_part, pages, chosen, prefix, src_pt, dest_pt):
        self.source_part, self.dest_part = source_part, dest_part
        self.pages, self.chosen, self.prefix = pages, set(chosen), prefix
        self.src_pt, self.dest_pt = src_pt, dest_pt
        # Each file a page or another file names: its path from the part's
        # folder, with the page or file that first named it.
        self.files = collections.OrderedDict()
        # The names of the pages the other book cuts from its own (Cuts),
        # once the chosen pages are read.
        self.cuts = None

    def page_dest(self, rel):
        folder, name = posixpath.split(rel)
        if folder == self.src_pt and folder:
            folder = self.dest_pt
        return posixpath.join(folder, f"{self.prefix}-{name}")

    def file_dest(self, rel):
        return f"{self.prefix}/{rel}"

    def page_of(self, real):
        """The stem a path from the part's folder names as a page, or None:
        the page's file, or its name with .html or .md, as pages link."""
        for stem, rel in self.pages.pages.items():
            if real == rel:
                return stem
        folder, name = posixpath.split(real)
        stem, ext = posixpath.splitext(name)
        if ext.lower() in (".html", ".md", ".docx", ".htm", "") and stem in self.pages.pages \
                and posixpath.dirname(self.pages.pages[stem]) == folder:
            return stem
        return None

    def resolve(self, value, referrer, dest_referrer, link):
        """(new value, or REMOVE, or None for as it is; a problem or None)
        for a reference in the file at referrer (a path from the source
        part's folder), which will be at dest_referrer."""
        if value.strip().lower().startswith("file:"):
            return None, (f"it names {projectpaths.shown(value)}, a file on a computer, by a "
                          "file: address")
        if not value or SCHEME.match(value) or value.startswith(("//", "#")):
            return None, None
        if "\\" in value:
            return None, (f"it names {projectpaths.shown(value)} with a backslash, which the "
                          "import doesn't rewrite")
        path, suffix = re.match(r"([^#?]*)(.*)", value, re.S).groups()
        if not path:
            return None, None
        if path.startswith("/"):
            return None, f"it names {projectpaths.shown(value)} by a full path"
        joined = posixpath.normpath(posixpath.join(posixpath.dirname(referrer), path))
        if joined == ".." or joined.startswith("../") or joined == ".":
            return None, (f"it names {projectpaths.shown(value)}, which leads out of the part's "
                          "folder")
        real = urllib.parse.unquote(joined)
        start = posixpath.dirname(dest_referrer) or "."
        stem = self.page_of(real)
        if stem is not None:
            if not link:
                return None, f"it shows a page ({projectpaths.shown(value)}) as a picture or file"
            if stem not in self.chosen:
                return REMOVE, None
            name = posixpath.basename(joined)
            new_place = posixpath.join(posixpath.dirname(self.page_dest(self.pages.pages[stem])),
                                       f"{self.prefix}-{name}")
            return posixpath.relpath(new_place, start) + suffix, None
        if any(n.startswith(".") for n in real.split("/")) or not projectarchive._safe_path(real) \
                or not _plain_file(os.path.join(self.pages.folder, *real.split("/"))):
            return None, (f"it names {projectpaths.shown(value)}, which isn't one of the part's "
                          "files")
        # One of a name a coding assistant takes for its instructions, which
        # no unpacker writes (bags.instruction_file), isn't brought in.
        if bags.instruction_file(real):
            return None, (f"it names {projectpaths.shown(value)}, a file a coding assistant takes "
                          "for its instructions")
        self.files.setdefault(real, referrer)
        return posixpath.relpath(self.file_dest(joined), start) + suffix, None


def plan(source, dest_top, source_part, dest_part, chosen, prefix, no_active=False,
         relicense="", permission="", trust="onlysafe"):
    """The import of chosen (stems of source's part source_part) into
    dest_part of the project at dest_top, prefixed, as a Plan. relicense
    and permission are --relicense and --holder or --permission as
    lineage.rights_statement makes them; trust, --trust-latex's level;
    no_active, --active-content refuse (as said: the option, or a string
    naming the preset that set it). Raises Stop where the projects or the
    parts can't be used, or the other book's license doesn't allow it
    (rights)."""
    refusing = no_active if isinstance(no_active, str) else "--active-content refuse"
    out = Plan()
    src_folder = os.path.join(source.top, "src", source_part)
    pages = Pages(src_folder, passthrough(source.project))
    dest_project = of_part(_settings(dest_top, projectpaths.shown(dest_top)), dest_part)
    # The other book as its part's pages are licensed.
    theirs = Source(source.top, source.kept, of_part(source.project, source_part), source.label)
    dest_pt = passthrough(dest_project) or "_pt"
    ctx = _Context(source_part, dest_part, pages, chosen, prefix, pages.pt, dest_pt)
    out.pages = list(chosen)
    rights(out, theirs, dest_project, chosen, pages, relicense, permission)
    if out.refused:
        return out
    dest_sources = f"src/{dest_part}"
    texts = {}
    names_for = {}
    for stem in chosen:
        for rel in [pages.pages[stem]] + list(pages.variants.get(stem, ())):
            ext = posixpath.splitext(rel)[1].lower()
            names_for[rel] = stem
            if ext in REFUSED_KINDS:
                out.refused.append((rel, f"it's {REFUSED_KINDS[ext]}, whose \\input or "
                                    "include:: make it several files; the import takes "
                                    "Markdown, HTML, and Word pages"))
                continue
            full = os.path.join(src_folder, *rel.split("/"))
            try:
                data = renaming.read_below(src_folder, rel)
            except Refused as error:
                out.refused.append((rel, str(error)))
                continue
            if ext == ".docx":
                problem = docx_problem(data)
                if problem:
                    out.refused.append((rel, problem))
                    continue
            try:
                before = read_json(full, ext)
            except Stop as error:
                out.refused.append((rel, str(error)))
                continue
            figures = []
            if ext == ".md":
                text, before, figures = raw_figures(data.decode("utf-8", "surrogateescape"),
                                                    before, src_folder, rel)
                data = text.encode("utf-8", "surrogateescape")
            problems = page_problems(before, trust)
            if ext == ".md":
                import rawfigure
                left = rawfigure.pieces(before)
                if left:
                    # A run would read it as its picture, but the picture
                    # wasn't copied with the page, nor its path rewritten.
                    problems.append(f"a picture written as raw LaTeX ({len(left)}) couldn't be "
                                    "written as a Markdown one, its text being elsewhere on "
                                    "the page too, so its picture wouldn't come with it")
            if problems:
                out.refused.append((rel, "; ".join(problems)))
                continue
            kept_latex = raw_latex_blocks(before)
            dest_rel = ctx.page_dest(rel)
            import latextrust
            named = latextrust.tagpdf_problem(dest_rel) if "/" not in dest_rel else None
            if named:
                # At every level, as the prefixes a build's job is named by.
                out.refused.append((rel, f"imported, it would be {dest_rel}, and {named}; "
                                    "give another --prefix"))
                continue
            found, changes, removes = [], {}, set()
            for value, link in page_refs(before, docx=ext == ".docx"):
                new, problem = ctx.resolve(value, rel, dest_rel, link)
                if problem:
                    found.append(problem)
                elif new is REMOVE:
                    removes.add(value)
                elif new is not None and new != value:
                    changes[value] = new
            if found:
                out.refused.append((rel, "; ".join(sorted(set(found))[:3])))
                continue
            rows = active_rows(before)
            if rows:
                out.active[rel] = rows
                if no_active:
                    out.refused.append((rel, f"it {activecontent.holds([r[0] for r in rows])} "
                                        f"({refusing}): " + ", ".join(
                                            f"{what} ({count})" for what, count, _ in rows[:3])))
                    continue

            def change(v, link, changes=changes, removes=removes):
                return REMOVE if v in removes else changes.get(v)
            if ext == ".docx":
                after_bytes, problems = rewrite_docx(data, change)
                if problems:
                    out.refused.append((rel, "; ".join(problems[:3])))
                    continue
            elif ext == ".md":
                after_bytes = rewrite_markdown(data.decode("utf-8", "surrogateescape"),
                                               changes, removes).encode("utf-8",
                                                                        "surrogateescape")
            else:
                after_bytes = rewrite_html(data.decode("utf-8", "surrogateescape"),
                                           changes, removes).encode("utf-8", "surrogateescape")
            problem = _check(before, after_bytes, ext, change, removes)
            if problem:
                out.refused.append((rel, problem))
                continue
            _hold(out, after_bytes)
            out.files[f"{dest_sources}/{dest_rel}"] = after_bytes
            texts[rel] = before
            out.rows.append((rel, "page imported", rel, dest_rel, ""))
            for raw, picture in figures:
                out.rows.append((rel, "raw figure made a picture", " ".join(raw.split())[:200],
                                 picture, "the picture LaTeX would show, as Markdown, so HTML "
                                 "and EPUB show it too"))
            for old, new in sorted(changes.items()):
                out.rows.append((rel, "reference rewritten", old, new, ""))
            for old in sorted(removes):
                out.rows.append((rel, "link made its words", old, "",
                                 "a link to a page not imported"))
            for what, count, example in rows:
                out.rows.append((rel, "active content", what, str(count), example))
            for block in kept_latex:
                out.rows.append((rel, "raw LaTeX kept", " ".join(block.split())[:200], "",
                                 "taken at --trust-latex yes: it can still run Lua or "
                                 "read a file, whatever is refused" if trust == "yes" else
                                 f"taken at --trust-latex {trust}: on the layout list or a "
                                 "formula's environment"))
    # What a page is cut into is asked of its headings where an entry's
    # pattern may take in a piece by its name (Cuts.made).
    patterns = any(_wild(p) for entry in theirs.project.get("licenses") or []
                   if isinstance(entry, dict) for p in _patterns(entry))
    read = collections.defaultdict(list)
    for rel, doc in texts.items():
        ext = posixpath.splitext(rel)[1].lower()
        if patterns and ext in HTML_FILTERS:
            try:
                doc = read_as_cut(os.path.join(src_folder, *rel.split("/")), ext)
            except Stop as error:
                out.refused.append((rel, f"its headings can't be read, as a run reads them: "
                                         f"{error}"))
                continue
        read[names_for[rel]].append(doc)
    # With the other book's targets unread, its headings would be taken
    # for no pieces, and a pattern for a piece under a NoDerivatives
    # license for naming nothing (measured, 2026-12-24).
    try:
        ctx.cuts = Cuts(source.top, source_part, pages, read, must=True)
    except oerconfig.ConfigError as error:
        raise Stop(f"{source.label}'s targets can't be read, so what its pages are cut into "
                   "isn't known: " + str(error)) from None
    piece_rights(out, theirs, dest_project, ctx)
    # The files the pages name, and the files those name, until none is new;
    # then what each can do besides be read, all of them checked at once,
    # apart from this program (files_findings).
    queue = list(ctx.files)
    done = set()
    gathered = []
    while queue:
        real = queue.pop(0)
        if real in done:
            continue
        done.add(real)
        try:
            data = renaming.read_below(src_folder, real)
        except Refused as error:
            out.refused.append((real, str(error)))
            continue
        gathered.append((real, data))
        if real.lower().endswith(REFERRERS):
            text = data.decode("utf-8", "replace")
            for value, link in markup_refs(text):
                if not value or SCHEME.match(value) or value.startswith(("//", "#")):
                    continue
                written = re.match(r"([^#?]*)", value).group(1)
                if not written:
                    continue
                joined = posixpath.normpath(posixpath.join(posixpath.dirname(real), written))
                if not (joined == ".." or joined.startswith("../")) and \
                        ctx.page_of(urllib.parse.unquote(joined)) is not None:
                    out.refused.append((real, f"it names a page ({projectpaths.shown(value)}), "
                                        "which moves apart from it"))
                    continue
                before_files = set(ctx.files)
                _, problem = ctx.resolve(value, real, ctx.file_dest(real), link)
                if problem:
                    out.refused.append((real, problem))
                    continue
                queue.extend(f for f in ctx.files if f not in before_files)
    findings = files_findings(gathered)
    for real, data in gathered:
        found = findings.get(real, [])
        if found:
            out.active[real] = found
            # A notice (a player of another site's) stops nothing here, as
            # it stops no build.
            stops = [row for row in found if row[0] not in activecontent.NOTICES]
            if no_active and stops:
                out.refused.append((real, f"it {activecontent.holds([r[0] for r in stops])} "
                                    f"({refusing}): " + ", ".join(
                                        f"{what} ({count})" for what, count, _ in stops[:3])))
                continue
        _hold(out, data)
        out.files[f"{dest_sources}/{ctx.file_dest(real)}"] = data
        out.copied.append(real)
        out.rows.append((ctx.files.get(real, ""), "file copied", real, ctx.file_dest(real), ""))
        for what, count, example in found:
            out.rows.append((real, "active content", what, str(count), example))
    # A folder of the other book's that Git would take for a repository is
    # refused in a folder as it is in an archive (bags.repository_heads):
    # the files a page names can be a HEAD, an objects, and a refs, and the
    # config beside them can name a command for git status to run.
    placed = {f"{dest_sources}/{ctx.file_dest(real)}": real for real in out.copied}
    for head in bags.repository_heads(out.files):
        out.refused.append((placed.get(head, head), "it's a HEAD with objects and refs beside "
                            "it among the files to import, or a commondir: Git would take "
                            "their folder for a repository, with no name starting with a dot, "
                            "and its config can name a command to run"))
    if out.refused:
        return out
    _plan_sidecars(out, source, dest_top, ctx, texts, names_for)
    _plan_proposal(out, source, theirs, dest_top, dest_project, ctx)
    return out


def _hold(out, data):
    """Count data among what the plan holds, and Stop where that passes
    MOST_PLANNED."""
    out.planned += len(data)
    if out.planned > MOST_PLANNED:
        raise Stop(f"The import would copy more than {MOST_PLANNED >> 30} GB, more than an "
                   "import takes at once; choose fewer pages")


def _listed(value):
    """A setting's list as written, a lone item a list of it."""
    return list(value) if isinstance(value, list) else [] if value in (None, "") else [value]


def _patterns(entry):
    """The names and patterns an entry of licenses: gives its pages."""
    return [str(p) for p in _listed(entry.get("pages"))]


def _wild(pattern):
    return any(c in pattern for c in "*?[")


class Cuts:
    """What the pages of the other book's part are cut into, by name
    (pages.split_level; split-pages.py), as far as its settings, its
    page-names.csv, and its headings say: levels, its targets' (0 where
    one cuts none); renamed, {page: the names page-names.csv gives its
    pieces}; and made, {page: the names its headings could give}, for the
    pages read (docs, {page: its document and its variants', each as
    read_as_cut reads it}), every heading's at whatever level, since what
    a run's filter does to a level isn't known here."""

    def __init__(self, top, part, pages, docs, must=False):
        self.pages = pages
        self.levels = split_levels(top, part, must)
        self.renamed = collections.defaultdict(list)
        path = os.path.join(top, "sidecars", part, "page-names.csv")
        if _plain_file(path) and not sidecars.unreadable(path):
            header, body = _read_csv(path)
            lower = [h.strip().lower() for h in header]
            if "source" in lower and "name" in lower:
                at, name = lower.index("source"), lower.index("name")
                for row in body:
                    # A run takes a name only where it's a usable one
                    # (split-pages.py), and the heading's otherwise; and a
                    # name goes into a proposed entry's pages, where a run
                    # reads a pattern.
                    if len(row) > max(at, name) \
                            and bookcontents.SAFE_NAME.match(row[name].strip()):
                        self.renamed[row[at].strip()].append(row[name].strip())
        self.given = {name for names in self.renamed.values() for name in names}
        # No name of a page is longer, so no piece's page is looked for
        # past it (owner).
        self.longest = max(map(len, pages.pages), default=0)
        self.made = {stem: set().union(*(self._made(stem, doc) for doc in given))
                     if any(self.levels) else set() for stem, given in docs.items()}

    @staticmethod
    def _made(stem, doc):
        apart, out = bookcontents.PIECE_SEPARATOR, set()
        # A piece may have the name of the heading above it in its own, and
        # only one a run cuts at is above it: a page's own headings, or in
        # a deck those in a div too. The last, a heading in anything, is
        # for one a run's filter brings out (a layout table's).
        for inside in ((), ("Div",), None):
            seen, stack = collections.Counter(), []
            for level, text in _headings(doc.get("blocks"), inside):
                slug = bookcontents.slugify(text) or "part"
                while stack and stack[-1][0] >= level:
                    stack.pop()
                for name in [stem + apart + slug] + [stem + apart + above + apart + slug
                                                     for _, above in stack[-1:]]:
                    seen[name] += 1
                    # One name again is numbered from 2.
                    out.add(name if seen[name] == 1 else f"{name}-{seen[name]}")
                stack.append((level, slug))
        return out

    def owner(self, name):
        """The page whose piece the name (or a pattern's start) says it is,
        chapter-7 for chapter-7--economies, or None."""
        at = name.rfind(bookcontents.PIECE_SEPARATOR, 0,
                        self.longest + len(bookcontents.PIECE_SEPARATOR))
        while at > 0:
            if name[:at] in self.pages.pages:
                return name[:at]
            # Three hyphens in a row hold the mark twice.
            at = name.rfind(bookcontents.PIECE_SEPARATOR, 0, at + 1)
        return None

    def named(self, pattern, stem):
        """Whether the name or the pattern names a page cut from stem, and
        not stem itself."""
        if pattern in self.pages.pages or fnmatch.fnmatchcase(stem, pattern):
            return False
        if not _wild(pattern):
            return pattern in self.renamed.get(stem, ()) or self.owner(pattern) == stem
        return self.owner(re.split(r"[*?\[]", pattern)[0]) == stem or any(
            fnmatch.fnmatchcase(name, pattern)
            for name in [*self.renamed.get(stem, ()), *self.made.get(stem, ())])

    def unknown(self, pattern):
        """Whether the name is of no page of the part, nor of a piece of
        one, that can be told."""
        return not _wild(pattern) and pattern not in self.pages.pages \
            and self.owner(pattern) is None and pattern not in self.given

    def unmet(self, pattern):
        """Whether the pattern takes in no page of the part, nor any piece
        that can be told of the pages read, nor begins with a page's name."""
        return _wild(pattern) and self.owner(re.split(r"[*?\[]", pattern)[0]) is None \
            and not any(fnmatch.fnmatchcase(stem, pattern) for stem in self.pages.pages) \
            and not any(self.named(pattern, stem) for stem in self.made)


def _headings(node, inside=None):
    """(level, text) of each heading of a document's that has words, in
    order: a run cuts at no other, nor names a piece for one. inside: the
    kinds of block looked for one in, every kind for None."""
    if isinstance(node, dict):
        if node.get("t") == "Header":
            text = " ".join("".join(_heading_words(node["c"][2])).split())
            if text:
                yield node["c"][0], text
        elif inside is None or node.get("t") in inside:
            for value in node.values():
                yield from _headings(value, inside)
    elif isinstance(node, list):
        for value in node:
            yield from _headings(value, inside)


def _heading_words(node):
    if isinstance(node, dict):
        kind = node.get("t")
        if kind == "Str":
            yield node.get("c", "")
        elif kind in ("Space", "SoftBreak", "LineBreak"):
            yield " "
        elif kind in ("Code", "Math"):
            yield node["c"][1]
        elif kind not in ("Note", "RawInline"):
            yield from _heading_words(node.get("c"))
    elif isinstance(node, list):
        for value in node:
            yield from _heading_words(value)


def nd_pages(project, chosen):
    """[(stem, license, entry)] for each chosen page a licenses: entry puts
    under a NoDerivatives license."""
    found = []
    for own in project.get("licenses") or []:
        if not isinstance(own, dict) or not lineage.no_derivatives(own.get("license")):
            continue
        for stem in chosen:
            if any(fnmatch.fnmatchcase(stem, p) for p in _patterns(own)) \
                    and stem not in (f[0] for f in found):
                found.append((stem, licenses.one_line(own.get("license")), own))
    return found


NOT_ADVICE = "(A reading of the license, not legal advice.)"
SAY_HOW = ("If you hold the copyright in it (its holder written another way here, say), "
           "give --holder NAME; if you have its holder's permission, --permission TEXT, as "
           "it should be printed. With either, --relicense LICENSE gives its pages another "
           "license in this book.")


def rights(out, source, dest_project, chosen, pages, relicense="", permission=""):
    """Whether the other book's license lets its pages into this one, on
    out: a NoDerivatives book, or pages its licenses: put under one, are
    the holder's to adapt where their rights holders are this book's
    (lineage.rights_match), or where the person states a permission
    (--holder or --permission); otherwise the book stops the import,
    naming both books' holders and licenses, and a page is refused. The
    pages keep the other book's license unless --relicense names
    another. Raises Stop."""
    theirs = licenses.one_line(source.project.get("license"))
    out.relicense = licenses.one_line(relicense)
    out.permission = " ".join(str(permission or "").split())
    if out.permission:
        out.rows.append(("", "rights stated", out.permission, out.relicense or theirs,
                         "as the person running the import says"))
    elif lineage.no_derivatives(theirs):
        pairs = lineage.rights_match(source.project, dest_project)
        if not pairs:
            raise Stop(projectpaths.lines(
                f"{source.label} is under {theirs}, a NoDerivatives license, which doesn't "
                "allow sharing an adaptation of it, and a book with its pages in is one; its "
                "rights holders aren't this book's, as the two books' settings give them:",
                "  " + lineage.rights_summary(source.label, source.project),
                "  " + lineage.rights_summary("this book", dest_project),
                f"{SAY_HOW} {NOT_ADVICE}"))
        out.permission = lineage.holder_statement([mine for _, mine in pairs])
        out.notes.append(f"{source.label} is under {theirs}, a NoDerivatives license, and its "
                         "rights holders are this book's ("
                         + "; ".join(t if t == m else f"{t} as {m}" for t, m in pairs)
                         + "), so its pages are the holder's to adapt. based_on and the "
                         f"pages' licenses: entry say so: \"{out.permission}\" {NOT_ADVICE}")
        out.rows.append(("", "rights matched", out.permission, theirs,
                         "the other book's holders are this book's"))
    for stem, license_id, entry in nd_pages(source.project, chosen):
        _entry_rights(out, entry, license_id, dest_project, pages.pages[stem], "it")


def _entry_rights(out, entry, license_id, dest_project, page, what):
    """A page an entry of the other book's puts under a NoDerivatives
    license, or a piece of one (what), on out: the holder's to adapt
    where its holders are this book's or a permission is stated, and
    otherwise refused."""
    if out.permission:
        return
    pairs = lineage.rights_match(entry, dest_project)
    if pairs:
        out.page_permissions[id(entry)] = lineage.holder_statement([mine for _, mine in pairs])
        return
    out.refused.append((page, (
        f"the other book's licenses: entry puts {what} under {license_id}, a NoDerivatives "
        "license, which doesn't allow sharing an adaptation of it, and its holders "
        "aren't this book's ("
        + lineage.rights_summary("the entry", entry).split(": ", 1)[1] + "; "
        + lineage.rights_summary("this book", dest_project) + "). " + SAY_HOW
        + " " + NOT_ADVICE).rstrip(".")))


def piece_rights(out, source, dest_project, ctx):
    """rights, for a page an entry names a piece of (Cuts) and not the
    page: the import takes the page whole, and the piece in it. An entry
    whose name can't be told for a page's or a piece's is said, and a
    pattern of a NoDerivatives entry's that takes in neither, since the
    pages imported may hold what it covers."""
    unknown = collections.OrderedDict()
    for entry in source.project.get("licenses") or []:
        if not isinstance(entry, dict):
            continue
        patterns = _patterns(entry)
        unknown.update((p, None) for p in patterns if ctx.cuts.unknown(p))
        if not lineage.no_derivatives(entry.get("license")):
            continue
        unknown.update((p, None) for p in patterns if ctx.cuts.unmet(p))
        for stem in ctx.pages.pages:
            if stem not in ctx.chosen or any(fnmatch.fnmatchcase(stem, p) for p in patterns):
                continue
            named = [p for p in patterns if ctx.cuts.named(p, stem)]
            if named:
                _entry_rights(out, entry, licenses.one_line(entry.get("license")), dest_project,
                              ctx.pages.pages[stem], f"what's cut from it ({', '.join(named)})")
    parts = source.project.get("parts") if isinstance(source.project.get("parts"), dict) else {}
    if unknown and len(parts) < 2:
        out.notes.append("The other book's licenses: entries name "
                         + licenses.names_joined(list(unknown))
                         + ", no page of the part and no piece of one that can be told, so "
                         "whether the pages imported hold it isn't known: look there before "
                         "you share them.")


# How long the check of the copied files may take, in seconds.
FILES_SECONDS = 600
# What the sandboxed check says of a file, held to: rows, and a row's text.
MOST_FOUND_ROWS, MOST_FOUND_TEXT = 200, 500


def _found_text(value):
    return "".join(ch for ch in str(value) if ch.isprintable())[:MOST_FOUND_TEXT]


def files_findings(gathered):
    """{path: file_findings' rows} for each (path, bytes) of gathered, the
    files copied with the pages. Read as the pages are: each copied, as
    bytes, into a folder of its own and checked there by
    activecontent.check_inside, in bubblewrap or under Landlock as
    confine says (sandbox.python_apart), no more than FILES_SECONDS for
    them all; what it writes read back as data, each row's text printable
    and bounded; here, with --no-sandbox. Raises Stop."""
    if not gathered:
        return {}
    if CONFINED is None:
        confine()
    if CONFINED == "none":
        return {real: file_findings(real, data) for real, data in gathered}
    work = projectpaths.mkdtemp(prefix="import-files-")
    try:
        folder = os.path.join(work, activecontent.FINDINGS_FILES)
        os.makedirs(folder)
        names = {}
        for number, (real, data) in enumerate(gathered):
            name = f"{number}-{posixpath.basename(real)}"
            with open(os.path.join(folder, name), "wb") as fh:
                fh.write(data)
            names[name] = real
        with open(os.path.join(work, activecontent.FINDINGS_JOB), "w", encoding="utf-8") as fh:
            json.dump({"files": sorted(names)}, fh)
        command = [os.path.realpath(sys.executable),
                   os.path.join(os.path.dirname(os.path.abspath(__file__)), "activecontent.py"),
                   "--inside", os.path.realpath(work)]
        try:
            code, said = sandbox.python_apart(command, work, CONFINED, FILES_SECONDS)
        except subprocess.TimeoutExpired:
            raise Stop(f"The check of the files copied with the pages took longer than "
                       f"{FILES_SECONDS} seconds")
        if code != 0:
            lines = [line for line in (said or "").splitlines() if line.strip()]
            raise Stop("The check of the files copied with the pages stopped"
                       + (f" ({_found_text(lines[-1])[:200]})" if lines else ""))
        raw = renaming.read_below(work, activecontent.FINDINGS_RESULT) \
            if os.path.isfile(os.path.join(work, activecontent.FINDINGS_RESULT)) else None
        try:
            result = json.loads(raw.decode("utf-8")) if raw is not None else None
        except (UnicodeDecodeError, ValueError):
            result = None
        if not isinstance(result, dict):
            raise Stop("The check of the files copied with the pages left nothing to read")
        out = {}
        for name, real in names.items():
            rows = result.get(name)
            found = []
            for row in rows if isinstance(rows, list) else [["", "not read", 1, ""]]:
                if not (isinstance(row, list) and len(row) == 4):
                    continue
                inside, what, count, example = row
                count = count if isinstance(count, int) and not isinstance(count, bool) \
                    and count >= 0 else 1
                found.append(((f"{_found_text(inside)}: " if inside else "")
                              + _found_text(what), count, _found_text(example)))
                if len(found) >= MOST_FOUND_ROWS:
                    break
            out[real] = found
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def file_findings(real, data):
    """[(what, count, example)]: what can run in a reader's browser in a
    file copied with the pages, as a build checks a target's files
    (activecontent.check: SVG, PDF, a file served as a page, an Office
    file), read from a copy of its bytes under its own name."""
    name = posixpath.basename(real)
    work = projectpaths.mkdtemp(prefix="import-file-")
    try:
        path = os.path.join(work, name)
        with open(path, "wb") as fh:
            fh.write(data)
        if not activecontent.checked(name, path):
            return []
        found = activecontent.check(path)
    except Exception as error:  # noqa: BLE001 -- said, never a traceback
        found = [("", f"not read ({type(error).__name__})", 1, "")]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return [((f"{inside}: " if inside else "") + what, count, example)
            for inside, what, count, example in found]


# How many bytes of the files a merge brings brought_active holds at once
# to check apart (files_findings): more are checked in another go, so a
# THEIRS of many large PDFs isn't all in memory together.
BROUGHT_BATCH = 256 << 20


def read_by_check(name):
    """Whether activecontent.check may read a file of this name: not one
    named as a picture, a medium, or a source (filekinds' names that
    aren't its own), which it never reads whatever it holds (markup_kind),
    so that its bytes needn't be read to be checked."""
    import filekinds
    return activecontent.checked(name) or filekinds.expected(name) is None


def brought_active(whole, added, read, document, kind):
    """[(path, what, count, example)]: what can run in a reader's browser
    or a document's reader in the files a project brings in (a merge's,
    from THEIRS), checked as the import checks the pages it imports and
    the files it copies: a page as Pandoc reads it (active_rows), any other
    file apart from this program (files_findings), in goes of no more than
    BROUGHT_BATCH bytes, a file the check never reads by its name
    (read_by_check) not read at all. whole: [(path, side)], each checked
    whole as side holds it; added: the paths whose merged copy ("new") is
    checked for what it holds that OURS' ("ours") doesn't, kind by kind,
    counted. read(path, side) gives a file's bytes or None;
    document(path, side) a page as Pandoc reads it, or None; kind(path)
    "read" for a page the check reads, "unread" for one it can't (an
    AsciiDoc page), else None. Raises Stop where one can't be read."""
    sides = collections.OrderedDict()
    for path, side in whole:
        sides.setdefault(path, []).append(side)
    for path in added:
        sides.setdefault(path, []).append("new")
    found, gathered, ours_of, held = [], [], {}, [0]

    def less(rows, had):
        counts = collections.Counter()
        for what, count, _ in had:
            counts[what] += int(count)
        out = []
        for what, count, example in rows:
            left = int(count) - counts[what]
            counts[what] = max(0, counts[what] - int(count))
            if left > 0:
                out.append((what, left, example))
        return out

    def check_gathered():
        # What's gathered, checked in one go and let go of: a merged
        # file's copy with OURS', beside it.
        if not gathered:
            return
        checked = files_findings(gathered)
        for key, _ in gathered:
            side, path = key.split("/", 1)
            if side == "ours":
                continue
            rows = checked.get(key, [])
            if side == "new" and path in ours_of:
                rows = less(rows, checked.get(ours_of[path], []))
            found.extend((path, what, count, example) for what, count, example in rows)
        del gathered[:]
        ours_of.clear()
        held[0] = 0
    for path, wanted in sides.items():
        how = kind(path)
        if how == "unread":
            raise Stop(f"{projectpaths.shown(path)} is an AsciiDoc page, which the check of what "
                       "can run in a reader's browser doesn't read")
        for side in wanted:
            if how == "read":
                try:
                    page = document(path, side)
                except Stop as error:
                    raise Stop(f"{projectpaths.shown(path)} can't be read: {error}")
                if page is None:
                    continue
                rows = active_rows(page)
                if side == "new" and rows:
                    try:
                        old = document(path, "ours")
                    except Stop:
                        old = None
                    rows = less(rows, active_rows(old) if old is not None else [])
                found.extend((path, what, count, example) for what, count, example in rows)
                continue
            if not read_by_check(posixpath.basename(path)):
                continue
            data = read(path, side)
            if data is None:
                continue
            gathered.append((f"{side}/{path}", data))
            held[0] += len(data)
            if side == "new":
                mine = read(path, "ours")
                if mine is not None:
                    gathered.append((f"ours/{path}", mine))
                    ours_of[path] = f"ours/{path}"
                    held[0] += len(mine)
            if held[0] >= BROUGHT_BATCH:
                check_gathered()
    check_gathered()
    # Said once, where THEIRS' copy and the merged one hold the same.
    out, seen = [], set()
    for row in found:
        if (row[0], row[1]) not in seen:
            seen.add((row[0], row[1]))
            out.append(row)
    return out


def active_rows(doc):
    try:
        return activecontent.page_rows(doc)
    except Exception:  # noqa: BLE001 -- a report, never a reason to stop reading
        return []


def _check(before, after_bytes, ext, change, removes):
    """Why the rewritten page isn't the page with exactly its references
    changed, as Pandoc reads both, or None."""
    work = projectpaths.mkdtemp(prefix="import-check-")
    try:
        path = os.path.join(work, "page" + ext)
        with open(path, "wb") as fh:
            fh.write(after_bytes)
        try:
            after = read_json(path, ext)
        except Stop as error:
            return f"rewritten, it can't be read back: {error}"
    finally:
        shutil.rmtree(work, ignore_errors=True)
    wanted = expected(before, change, removes, docx=ext == ".docx")
    if json.dumps(_joined(wanted), sort_keys=True) != json.dumps(_joined(
            {"blocks": after.get("blocks"), "meta": after.get("meta")}), sort_keys=True):
        return ("its references couldn't all be rewritten exactly, so the page as rewritten "
                "isn't the page with only its references changed (a reference written in a "
                "form the import doesn't rewrite, such as a reference link to a page not "
                "imported, or text that looks like one); edit it in the other book, or leave "
                "it out")
    return None


def raw_figures(text, before, folder, rel):
    """(text, before, [(raw, picture)]): a Markdown page's text and its
    JSON with each raw figure (lib/rawfigure.py) written as the Markdown
    picture it stands for, as a run reads it, so the picture is then
    copied and renamed as any Markdown picture is; its path without an
    extension given the one LaTeX would find beside the page in folder,
    the part's. A raw piece written in the text other than once for each
    time Pandoc reads it is left as it is, as is every one if the page as
    rewritten isn't the page with only its raw figures changed, as Pandoc
    reads both; so is a page holding none."""
    import rawfigure  # which reads latextrust, which reads this
    found = rawfigure.pieces(before)
    if not found:
        return text, before, []
    counts = collections.Counter(raw for raw, _ in found)

    def beside(name):
        return _plain_file(os.path.join(folder, *posixpath.join(
            posixpath.dirname(rel), name).split("/")))
    # The longest first, so a piece inside another (a picture alone and
    # the same in center) is counted once that one is written.
    pictures, written = {}, text
    for raw in sorted(counts, key=len, reverse=True):
        if written.count(raw) == counts[raw]:
            figure = next(f for r, f in found if r == raw)
            pictures[raw] = rawfigure.markdown(figure, rawfigure.resolve(figure.path, beside))
            written = written.replace(raw, pictures[raw])
    if not pictures:
        return text, before, []
    work = projectpaths.mkdtemp(prefix="import-figure-")
    try:
        def read(name, markdown):
            path = os.path.join(work, name)
            with open(path, "w", encoding="utf-8", errors="surrogateescape") as fh:
                fh.write(markdown)
            return read_json(path, ".md")
        # Each picture alone, as the rewritten page should read it.
        made = read("pictures.md", "\n\n".join(pictures.values()) + "\n").get("blocks") or []
        if len(made) != len(pictures):
            return text, before, []
        block_of = dict(zip(pictures, made))
        wanted = copy.deepcopy(before)
        rawfigure.replace(wanted, lambda figures: [
            copy.deepcopy(block_of[raw]) if raw in block_of else None for raw, _ in found])
        after = read("page.md", written)
    except Stop:
        return text, before, []
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if json.dumps(_joined({"blocks": wanted.get("blocks"), "meta": wanted.get("meta")}),
                  sort_keys=True) != json.dumps(_joined(
            {"blocks": after.get("blocks"), "meta": after.get("meta")}), sort_keys=True):
        return text, before, []
    return written, after, [(raw, pictures[raw]) for raw, _ in found if raw in pictures]


def _joined(node):
    """node with neighboring words joined, as Pandoc joins them once a
    link between them is gone ("trade" and "," read back as "trade,")."""
    if isinstance(node, list):
        out = []
        for item in (_joined(n) for n in node):
            if isinstance(item, dict) and item.get("t") == "Str" and out \
                    and isinstance(out[-1], dict) and out[-1].get("t") == "Str":
                out[-1] = {"t": "Str", "c": out[-1]["c"] + item["c"]}
            else:
                out.append(item)
        return out
    if isinstance(node, dict):
        return {k: _joined(v) for k, v in node.items()}
    return node


# ---------------------------------------------------------------------------
# Sidecars
# ---------------------------------------------------------------------------

def _read_csv(path):
    with sidecars.opened(path) as fh:
        rows = list(sidecars.csv_rows(fh))
    if not rows:
        return [], []
    header, body = rows[0], []
    first = (header[0] if header else "").strip().lower()
    for row in rows[1:]:
        if row and first and row[0].strip().lower() == first:
            continue
        if any(cell.strip() for cell in row):
            body.append(row)
    return header, body


def _plan_sidecars(out, source, dest_top, ctx, texts, names_for):
    src_dir = os.path.join(source.top, "sidecars", ctx.source_part)
    dest_dir = os.path.join(dest_top, "sidecars", ctx.dest_part)
    stems = {}
    kinds = {}
    for stem in ctx.chosen:
        for rel in [ctx.pages.pages[stem]] + list(ctx.pages.variants.get(stem, ())):
            own = posixpath.splitext(posixpath.basename(rel))[0]
            stems[own] = f"{ctx.prefix}-{own}"
            kinds[own] = posixpath.splitext(rel)[1].lower()
    files = {}
    for real in out.copied:
        files[os.path.splitext(real)[0]] = real

    def page_name(value):
        v = (value or "").strip()
        if v in stems:
            return stems[v]
        for stem in ctx.chosen:
            for rel in [ctx.pages.pages[stem]] + list(ctx.pages.variants.get(stem, ())):
                if v in (rel, posixpath.basename(rel)):
                    return ctx.page_dest(rel) if "/" in v else posixpath.basename(
                        ctx.page_dest(rel))
        return None

    def picture(key):
        k = key.strip()
        head, _, rest = k.partition("/")
        if rest and head in stems:
            if kinds.get(head) == ".docx":
                return f"{stems[head]}/{rest}"
            if os.path.splitext(urllib.parse.unquote(rest))[0] in files or \
                    urllib.parse.unquote(rest) in out.copied:
                return f"{ctx.prefix}/{rest}"
            return None
        plain = urllib.parse.unquote(k)
        if plain.startswith("media/"):
            # A run keys every media/ picture by its page's name
            # (sidecars.page_media_key): a row without one never applied.
            return None
        if plain in out.copied or os.path.splitext(plain)[0] in files:
            return f"{ctx.prefix}/{k}"
        return None
    words = {}
    for rel, doc in texts.items():
        own = posixpath.splitext(posixpath.basename(rel))[0]
        words[own] = "".join(_strings(doc))
    linked = set()
    for doc in texts.values():
        linked |= {v for v, link in page_refs(doc) if link}
    for name in SIDECARS:
        path = os.path.join(src_dir, name)
        if not _plain_file(path):
            continue
        unread = sidecars.unreadable(path)
        if unread:
            out.notes.append(f"The other book's {name} isn't read: {unread}")
            continue
        header, body = _read_csv(path)
        if not header:
            continue
        lower = [h.strip().lower() for h in header]

        def col(row, label):
            return row[lower.index(label)] if label in lower and lower.index(label) < len(row) \
                else ""

        def put(row, label, value):
            if label in lower:
                while len(row) <= lower.index(label):
                    row.append("")
                row[lower.index(label)] = value
        rows = []
        for row in body:
            row = list(row)
            key = row[0] if row else ""
            made = []
            if name == "image-alt.csv":
                new = picture(key)
                if new:
                    row[0] = new
                    made.append(row)
            elif name == "table-captions.csv":
                if "#" in key:
                    head, rest = key.split("#", 1)
                    if head in stems:
                        row[0] = f"{stems[head]}#{rest}"
                        made.append(row)
                else:
                    for own, text in sorted(words.items()):
                        if key.strip() and re.search(r"(?<!\w)" + re.escape(key.strip())
                                                     + r"(?!\w)", text):
                            made.append([f"{stems[own]}#{key.strip()}"] + row[1:])
            elif name in ("table-headers.csv",):
                named = page_name(col(row, "source"))
                if named:
                    put(row, "source", named)
                    made.append(row)
            elif name in ("languages.csv", "page-names.csv"):
                named = page_name(key)
                given = col(row, "name").strip() if name == "page-names.csv" else ""
                if named and given and not bookcontents.SAFE_NAME.match(given):
                    # A run says so of it each time, and names the page by
                    # its heading (split-pages.py).
                    out.rows.append(("", "sidecar row not added", name, given,
                                     f"cut from {named}: not a name a run takes for a page "
                                     "(letters, digits, . _ - only), so the heading's is used"))
                elif named:
                    row[0] = named
                    made.append(row)
            elif name == "math-keep.csv":
                page = row[1].strip() if len(row) > 1 else ""
                if not page:
                    for stem in sorted(ctx.chosen):
                        made.append([row[0], f"{ctx.prefix}-{stem}"] + row[2:])
                elif page in stems:
                    row[1] = stems[page]
                    made.append(row)
            elif name == "bare-links.csv":
                if key.strip() in linked:
                    made.append(row)
            for new_row in made:
                if name in ("image-alt.csv", "bare-links.csv"):
                    named = page_name(col(new_row, "source"))
                    if named:
                        put(new_row, "source", named)
                rows.append(new_row)
        if rows:
            _plan_append(out, dest_top, dest_dir, name, header, rows)


def _strings(node):
    if isinstance(node, dict):
        if node.get("t") == "Str":
            yield node.get("c", "")
        elif node.get("t") in ("Space", "SoftBreak", "LineBreak"):
            yield " "
        else:
            for value in node.values():
                yield from _strings(value)
            if node.get("t") in ("Para", "Plain", "Header", "LineBlock"):
                yield "\n"
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def _plan_append(out, dest_top, dest_dir, name, header, rows):
    width = min(compareprojects.KEY_COLUMNS.get(name, 1), len(header))
    path = os.path.join(dest_dir, name)
    lower = [h.strip().lower() for h in header]
    mine_header, mine = [], []
    if os.path.lexists(path):
        if not _plain_file(path):
            out.notes.append(f"sidecars/{os.path.basename(dest_dir)}/{name} is a link or isn't "
                             "a file, so its rows from the other book aren't added")
            return
        unread = sidecars.unreadable(path)
        if unread:
            out.notes.append(f"sidecars/{os.path.basename(dest_dir)}/{name} isn't read, so "
                             f"its rows from the other book aren't added: {unread}")
            return
        mine_header, mine = _read_csv(path)
    target = mine_header or header
    target_lower = [h.strip().lower() for h in target]
    if target_lower[:1] != lower[:1]:
        out.notes.append(f"sidecars/{os.path.basename(dest_dir)}/{name}'s first column isn't "
                         f"the other book's ({target[0]} and {header[0]}), so its rows aren't "
                         "added")
        return
    keys = {tuple(c.strip() for c in row[:width]) for row in mine}
    added, seen = [], set()
    for row in rows:
        key = tuple(c.strip() for c in row[:width])
        if key in keys:
            out.rows.append(("", "sidecar row kept as it was", name, " / ".join(key),
                             "the project's own row has the key; the other book's isn't added"))
            continue
        if key in seen:
            continue
        seen.add(key)
        aligned = [row[lower.index(h)] if h in lower and lower.index(h) < len(row) else ""
                   for h in target_lower]
        added.append(aligned)
        out.rows.append(("", "sidecar row added", name, " / ".join(key), ""))
    if added:
        out.appends[path] = (target, added, not mine_header)


# ---------------------------------------------------------------------------
# The proposal
# ---------------------------------------------------------------------------

def _plan_proposal(out, source, theirs, dest_top, dest_project, ctx):
    try:
        text = renaming.read_below(dest_top, projectpaths.PROJECT_NAME, 1 << 20).decode(
            "utf-8")
        document = oerconfig.safe_load(text) or {}
    except (Refused, UnicodeDecodeError, oerconfig.ConfigError) as error:
        out.notes.append(f"{projectpaths.PROJECT_NAME} can't be read ({error}), so nothing is "
                         "proposed: add the book to based_on, the pages to contents, and "
                         "their license by hand.")
        return
    project = document.get("project") if isinstance(document, dict) else None
    if not isinstance(project, dict):
        out.notes.append(f"{projectpaths.PROJECT_NAME} has no project: block, so nothing is "
                         "proposed.")
        return
    changes = []
    try:
        entry, said = proposal.original(source.top, source.kept, source.project)
    except proposal.Refused as error:
        entry, said = None, ""
        out.notes.append(f"The other book can't be credited in based_on: {error}")
    if entry:
        listed = list(project.get("based_on") or [])
        if not any(isinstance(e, dict) and e.get("identifier") == entry.get("identifier")
                   and e.get("version") == entry.get("version") for e in listed):
            changes.append((("project", "based_on"), listed + [entry]))
        if said:
            out.notes.append("based_on:" + said)
        if out.permission:
            entry["permission"] = out.permission
        for problem in lineage.license_problems(dict(dest_project, based_on=[entry])):
            out.notes.append(problem + ". (A reading of the license, not legal advice.)")
    order = _contents_order(source.project, ctx)
    new_names = [f"{ctx.prefix}-{stem}" for stem in order
                 if not ctx.pages.pages[stem].startswith(f"{ctx.pages.pt}/") or not ctx.pages.pt]
    parts = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    block = parts.get(ctx.dest_part) if isinstance(parts.get(ctx.dest_part), dict) else {}
    title = str(source.project.get("title") or source.label)
    group = {"title": title, "items": new_names}
    if new_names:
        if block.get("contents"):
            changes.append((("project", "parts", ctx.dest_part, "contents"),
                            list(block["contents"]) + [group]))
        elif project.get("contents"):
            changes.append((("project", "contents"), list(project["contents"]) + [group]))
        else:
            out.notes.append("The project's contents aren't declared, so the run guesses the "
                             "order, the imported pages among the rest.")
    added = _license_entries(theirs, ctx, dest_project, out, dest_top)
    if added:
        # A part's own list is read in place of the project's.
        if block.get("licenses") is not None:
            changes.append((("project", "parts", ctx.dest_part, "licenses"),
                            _listed(block["licenses"]) + added))
        else:
            changes.append((("project", "licenses"), _listed(project.get("licenses")) + added))
    if not changes:
        return
    try:
        out.proposal = yamlsplice.edit(text, changes)
    except yamlsplice.Unspliced as why:
        import yaml
        made = copy.deepcopy(document)
        try:
            for keys, value in changes:
                yamlsplice._apply(made, keys, value)
        except yamlsplice.Unspliced as still:
            out.notes.append(f"Nothing is proposed, since {projectpaths.PROJECT_NAME}'s "
                             f"{still}: add the book to based_on, the pages to contents, and "
                             "their license by hand.")
            return
        out.proposal = yaml.safe_dump(made, sort_keys=False, allow_unicode=True, width=1000)
        out.notes.append(f"{PROPOSAL} is written afresh, without {projectpaths.PROJECT_NAME}'s "
                         f"comments, since {why}.")


def _contents_order(project, ctx):
    order = []

    def walk(node):
        if isinstance(node, str):
            if node in ctx.chosen and node not in order:
                order.append(node)
        elif isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            walk(node.get("page") if isinstance(node.get("page"), str) else None)
            walk(node.get("items"))
    parts = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    block = parts.get(ctx.source_part) if isinstance(parts.get(ctx.source_part), dict) else {}
    walk(block.get("contents") or project.get("contents"))
    return order + [s for s in ctx.pages.pages if s in ctx.chosen and s not in order]


def _license_entries(source, ctx, dest_project, out, dest_top):
    """The licenses: entries for the imported pages: one for the other
    book where the pages' license isn't this book's or a permission is
    stated, with it; and the other book's own entries for them, renamed,
    each with --relicense and the permission where one was stated, or
    the holder's own where its holders are this book's. An entry that
    names a piece of a page (Cuts) names it here where this book's
    targets all cut the part at the one level the other book's do, and
    the whole page otherwise, which a run could find no piece of."""
    entries = []
    levels = split_levels(dest_top, ctx.dest_part)
    alike = len(levels) == 1 and any(levels) and levels == ctx.cuts.levels - {0}
    # The names this book has given its own pages, which a renamed piece
    # that comes in can't have.
    taken = set(Pages(os.path.join(dest_top, "src", ctx.dest_part), ctx.dest_pt).pages)
    taken |= {n for given in Cuts(dest_top, ctx.dest_part, ctx.pages, {}).renamed.values()
              for n in given}
    whole = collections.OrderedDict()
    names = [f"{ctx.prefix}-{stem}" for stem in ctx.pages.pages if stem in ctx.chosen]
    theirs = out.relicense or str(source.project.get("license") or "")
    if theirs and (theirs != str(dest_project.get("license") or "") or out.permission):
        entry = collections.OrderedDict(pages=names)
        entry["title"] = str(source.project.get("title") or "")
        people_ = source.project.get("authors") or source.project.get("publisher")
        named = people.names(people_ if isinstance(people_, list) else [people_]) \
            if people_ else []
        if named:
            # An entry's author is text (licenses.tasl_parts), never a
            # person's block with an ORCID.
            entry["author"] = named
        address = source.project.get("doi") or source.project.get("url")
        if address:
            entry["source"] = (f"https://doi.org/{address}" if source.project.get("doi")
                               and not str(address).startswith("http") else str(address))
        entry["license"] = theirs
        entry["permission"] = out.permission
        entries.append({k: v for k, v in entry.items() if v not in ("", None, [])})
    for own in source.project.get("licenses") or []:
        if not isinstance(own, dict):
            continue
        patterns = _patterns(own)
        matched = []
        for stem in ctx.pages.pages:
            if stem not in ctx.chosen:
                continue
            page = f"{ctx.prefix}-{stem}"
            if any(fnmatch.fnmatchcase(stem, p) for p in patterns):
                matched.append(page)
            for pattern in patterns:
                if not ctx.cuts.named(pattern, stem):
                    continue
                renamed = [n for n in ctx.cuts.renamed.get(stem, ())
                           if fnmatch.fnmatchcase(n, pattern)]
                if alike and not taken & set(renamed):
                    matched += renamed
                    if _wild(pattern) or not renamed:
                        matched.append(f"{ctx.prefix}-{pattern}")
                elif page not in matched:
                    matched.append(page)
                    whole.setdefault(page, []).append(pattern)
        matched = list(collections.OrderedDict.fromkeys(matched))
        if matched:
            copied = dict(own)
            copied["pages"] = matched
            if out.permission:
                if out.relicense:
                    copied["license"] = out.relicense
                copied["permission"] = out.permission
            elif id(own) in out.page_permissions:
                copied["permission"] = out.page_permissions[id(own)]
            entries.append(copied)
    for page, named in whole.items():
        why = "this book has a page of that name" if alike else \
            "this book's targets don't all cut their pages as the other book's do " \
            "(pages.split_level)"
        out.notes.append(f"The other book's licenses: entry for {licenses.names_joined(named)}, "
                         f"cut from what is {page} here, is proposed for the whole page, since "
                         f"{why}. A page two entries name has both their licenses.")
    return entries


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def existing_prefix(dest_top, dest_part, prefix, dest_pt):
    """A file or folder of the part's already named with the prefix, or
    None."""
    for folder in (os.path.join(dest_top, "src", dest_part),
                   os.path.join(dest_top, "src", dest_part, dest_pt)):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            key = renaming._key(name)
            if key == renaming._key(prefix) or key.startswith(renaming._key(prefix + "-")):
                return os.path.join(folder, name)
    return None


def write(out, dest_top, dest_part):
    """Write a Plan: the files, then the sidecars' rows, the proposal,
    and the report. Raises Refused, writing nothing, where any file's path
    is refused (renaming.NewFiles)."""
    planned = renaming.NewFiles(dest_top)
    for path, data in out.files.items():
        planned.add(path, data)
    planned.write("Nothing was imported.")
    for path, (header, rows, new) in out.appends.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        buffer = io.StringIO(newline="")
        writer = sidecars.csv_writer(buffer, lineterminator="\n")
        if new:
            buffer.write(sidecars.BOM)
            writer.writerow(header)
        else:
            existing = renaming.read_below(os.path.dirname(path), os.path.basename(path))
            if existing and not existing.endswith(b"\n"):
                buffer.write("\n")
        for row in rows:
            writer.writerow(row)
        with projectpaths.open_below(dest_top, path, "a+", encoding="utf-8",
                                     newline="") as fh:
            fh.write(buffer.getvalue())
    if out.proposal is not None:
        with projectpaths.open_below(dest_top, os.path.join(dest_top, PROPOSAL),
                                     encoding="utf-8") as fh:
            fh.write(out.proposal)
    report = os.path.join(dest_top, "output", "reports", dest_part, REPORT)
    os.makedirs(os.path.dirname(report), exist_ok=True)
    buffer = io.StringIO(newline="")
    buffer.write(sidecars.BOM)
    writer = sidecars.csv_writer(buffer, lineterminator="\n")
    writer.writerow(REPORT_COLUMNS)
    for row in out.rows:
        writer.writerow(row)
    with projectpaths.open_below(dest_top, report, encoding="utf-8", newline="") as fh:
        fh.write(buffer.getvalue())
    return report

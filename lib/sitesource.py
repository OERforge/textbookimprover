"""
sitesource -- a book saved from the web, read as what it was: a set of
URLs, each with bytes.

However the pages arrived, the first step makes them the same thing. A
browser's "complete" save is an .html per page that says in a comment
which URL it was, and a <name>_files directory beside it holding what
the page used, under names the browser chose. An .mhtml is one message
per page, each resource a part that names its URL. A WARC, which every
archiving crawler writes (wget, Browsertrix, ArchiveWeb.page, Heritrix),
is the best of the three: each URL with the bytes the server sent,
before any script ran. A WACZ is WARCs in a zip. From there on, one
pipeline:

  - every reference in every page is resolved: against the saved file's
    directory when the browser rewrote it to a local copy, otherwise
    against the page's own URL;
  - a reference to a page of the book becomes a reference to its file,
    one to a resource we hold becomes one to its copy, and one to
    anything else is left as it is. A reference to the book's own site
    that we don't hold is reported, since it will be broken offline; one
    to a host the project lists as third-party (a CDN serving a
    framework) is expected and isn't;
  - the generator is recognized from what the pages say about
    themselves, and its profile says where the content is and what
    around it is chrome;
  - the order is read from the pages' own menus.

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
import base64
import binascii
import codecs
import email
import glob
import gzip
import hashlib
import itertools
import zlib
import zipfile
import os
import posixpath
import re
import shutil
import uuid
from urllib.parse import quote, unquote, unquote_to_bytes

import bags
import htmlparse as hp
import projectpaths
import unpacking
from addresses import urldefrag, urljoin, urlsplit
from names import LONGEST_NAME, cut_stem, told_apart  # noqa: F401 -- LONGEST_NAME, for its readers

REFERENCE_ATTRIBUTES = ("href", "src", "poster", "data",
                        "{http://www.w3.org/1999/xlink}href", "xlink:href")

# A profile: how to recognize a generator from a page's text, where its
# content is, and what inside the content is chrome. Selectors are one
# simple part each (see htmlparse.matches). Recognition is by what the
# generator writes about itself, never by asking.
PROFILES = [
    {"name": "just-the-docs",
     "detect": [r'<meta name="generator" content="Jekyll', r"just-the-docs"],
     "content": ["main"],
     "chrome": ["nav.js-toc", "a.anchor-heading", "nav.breadcrumb-nav",
                "footer", "div.search"]},
    {"name": "scribble",
     "detect": [r'class="navsettop"'],
     "transform": "scribble_tables",
     "content": ["div.main"],
     "authors": ["p.author"],
     "chrome": ["div.navsettop", "div.navsetbottom", "span.button-group",
                "a.heading-anchor", "div.tocset", "div.versionbox"]},
    {"name": "oercommons",
     "detect": [r'class="js-courseware-ct"'],
     "content": ["article.lesson-task-slide", "div.js-courseware-ct"],
     "title": "h2.lesson-task-title",
     "chrome": ["div.lesson-task-slides-controls"]},
    {"name": "asciidoctor",
     "detect": [r'<meta name="generator" content="Asciidoctor'],
     "content": ["div#content"],
     "chrome": ["div#toc", "div#footer", "a.anchor"]},
    {"name": "wordpress",
     "detect": [r'<meta name="generator" content="WordPress'],
     "content": ["main", "div#content", "article"],
     "chrome": ["nav", "footer", "aside", "div.sharedaddy"]},
    # LibreTexts (NICE CXone Expert, formerly MindTouch): libretexts.py
    # reads the book's order, its scripted pages, and its formulas.
    {"name": "libretexts",
     "detect": [r'<meta name="generator" content="MindTouch"',
                r'<meta property="og:site_name" content="[^"]*LibreTexts"'],
     "content": ["section.mt-content-container"],
     "chrome": ["span.mt-icon-article-topic", "span.mt-icon-article-topic-guide",
                "span.mt-sortable-listing-image", "div#librelens-list",
                "div#librelens-attribution-list", "canvas"],
     "names": "leaf",
     "book": "libretexts"},
    {"name": "generic",
     "detect": [],
     "content": ["main", "[role=main]", "article", "body"],
     "chrome": ["nav", "footer"]},
]

# Elements whose reference is fetched to show the page; anything else
# with an href (a link, an RDFa property on a span) is only a pointer.
FRAME_TAGS = ("iframe", "embed", "object")
RESOURCE_TAGS = ("img", "script", "link", "source", "video", "audio",
                 "track", "iframe", "embed", "object", "input", "image")

def _replace(element, replacements, parent_of):
    """Put replacements where element was, keeping its tail."""
    parent = parent_of.get(element)
    if parent is None:
        return
    index = list(parent).index(element)
    tail = element.tail
    parent.remove(element)
    for offset, new in enumerate(replacements):
        parent.insert(index + offset, new)
        parent_of[new] = parent
    if replacements:
        last = replacements[-1]
        last.tail = (last.tail or "") + (tail or "")
    elif tail:
        if index > 0:
            before = parent[index - 1]
            before.tail = (before.tail or "") + tail
        else:
            parent.text = (parent.text or "") + tail


def _owner(element, parent_of):
    """The table an element (a row) belongs to: its nearest table."""
    node = parent_of.get(element)
    while node is not None and hp.local(node.tag) != "table":
        node = parent_of.get(node)
    return node


def scribble_tables(content):
    """Scribble lays out things that aren't tables as tables. Of DCIC's
    335: a REPL interaction (prompt, code, result) is its cells' contents;
    a section's local table of contents (nothing but toclink links) is
    navigation, and goes; a verbatim block or a Racket block (one line a
    row) is one <pre>; and a Python/Pyret comparison, the one kind that
    is data, gets its language labels as header cells: the first row
    when the languages are columns (TwoColumn), each row's first cell
    when they are rows (TwoColumnAsRows).

    Three more have no class to go by, only their shape: code a line a
    row (each line a span.stt) is one <pre>; the book's contents, a link
    a row and nothing else, is a list; and a derivation laid out to line
    up its equals signs (T(k) | = | T(k-1) + c, and a relation alone in
    the middle column of every row) is marked a layout table.

    A REPL interaction nests: its result can hold another. So its cells
    are moved, not copied, and an inner table keeps a parent in the tree
    to be rewritten in turn. Returns how many of each were changed."""
    parent_of = hp.parents(content)
    counts = {"repl": 0, "local-toc": 0, "verbatim": 0, "comparison": 0,
              "code": 0, "contents": 0, "derivation": 0}
    relations = {"=", "<", ">", "\u2264", "\u2265", "\u2248", "\u2261",
                 "\u2192", "\u21d2", "<=", ">="}

    def own_rows(table):
        return [[c for c in r if hp.local(c.tag) in ("td", "th")]
                for r in table.iter() if hp.local(r.tag) == "tr"
                and _owner(r, parent_of) is table]

    def spaced_text(element):
        return "".join(element.itertext()).replace("\u00a0", " ")

    def short_label(cell):
        return len(hp.text_of(cell)) <= 20 and not any(
            hp.local(x.tag) in ("pre", "code", "table") for x in cell.iter())
    for table in [e for e in content.iter() if hp.local(e.tag) == "table"]:
        classes = (table.get("class") or "").split()
        cells = [c for c in table.iter() if hp.local(c.tag) in ("td", "th")]
        links = [a for a in table.iter() if hp.local(a.tag) == "a"]
        if "PyretReplInteraction" in classes:
            own = [c for row in table.iter() if hp.local(row.tag) == "tr"
                   and _owner(row, parent_of) is table
                   for c in row if hp.local(c.tag) in ("td", "th")]
            for cell in own:
                cell.tag = "div"
                cell.attrib.clear()
            _replace(table, own, parent_of)
            counts["repl"] += 1
        elif links and all("toclink" in (a.get("class") or "").split()
                           for a in links) and not classes:
            _replace(table, [], parent_of)
            counts["local-toc"] += 1
        elif "SVerbatim" in classes or "RktBlk" in classes:
            pre = table.makeelement("pre", {})
            # A line of code keeps its indentation, which Scribble writes
            # as non-breaking spaces.
            pre.text = "\n".join(
                "".join(row.itertext()).replace("\u00a0", " ").rstrip()
                for row in table.iter() if hp.local(row.tag) == "tr")
            _replace(table, [pre], parent_of)
            counts["verbatim"] += 1
        elif not classes and own_rows(table) and all(
                len(r) == 1 for r in own_rows(table)) and all(
                "".join(t for s in r[0].iter()
                        if hp.local(s.tag) == "span"
                        and "stt" in (s.get("class") or "").split()
                        for t in s.itertext()).strip()
                == spaced_text(r[0]).strip() != ""
                for r in own_rows(table)):
            pre = table.makeelement("pre", {})
            pre.text = "\n".join(spaced_text(r[0]).rstrip()
                                  for r in own_rows(table))
            _replace(table, [pre], parent_of)
            counts["code"] += 1
        elif not classes and own_rows(table) and all(
                not spaced_text(r[0]).strip() and len(r) == 1
                or len(r) == 1 and len([a for a in r[0].iter()
                                        if hp.local(a.tag) == "a"]) == 1
                and " ".join(spaced_text(r[0]).split()) == " ".join(
                    spaced_text(next(a for a in r[0].iter()
                                     if hp.local(a.tag) == "a")).split())
                for r in own_rows(table)):
            listing = table.makeelement("ul", {"class": "contents"})
            for r in own_rows(table):
                if not spaced_text(r[0]).strip():
                    continue                     # a spacer between parts
                item = listing.makeelement("li", {})
                link = next(a for a in r[0].iter() if hp.local(a.tag) == "a")
                link.tail = None
                item.append(link)
                listing.append(item)
            _replace(table, [listing], parent_of)
            counts["contents"] += 1
        elif not classes and own_rows(table) and all(
                len(r) == 3 and spaced_text(r[1]).strip() in relations
                for r in own_rows(table)):
            table.set("role", "presentation")
            counts["derivation"] += 1
        elif "TwoColumn" in classes or "TwoColumnAsRows" in classes:
            rows = [r for r in table.iter() if hp.local(r.tag) == "tr"
                    and _owner(r, parent_of) is table]
            grid = [[c for c in r if hp.local(c.tag) in ("td", "th")]
                    for r in rows]
            if "TwoColumn" in classes:
                labels, scope = (grid[0] if grid else []), "col"
            else:
                labels, scope = [r[0] for r in grid if r], "row"
            if labels and all(short_label(c) for c in labels):
                for cell in labels:
                    cell.tag = "th"
                    cell.set("scope", scope)
                counts["comparison"] += 1
    return counts


# Words that say where a link goes rather than what is there. "Home" and
# "Contents" are left out: they are what a page is called as often as
# they are a direction to it.
NAVIGATION_WORDS = {"up", "prev", "previous", "next", "top", "back"}

MATH_SCRIPT = re.compile(r"math/(tex|mml)", re.I)


def detect_profile(texts):
    """The profile whose every detection pattern appears in most pages."""
    for profile in PROFILES:
        if not profile["detect"]:
            continue
        hits = sum(1 for t in texts
                   if all(re.search(p, t) for p in profile["detect"]))
        if hits * 2 > len(texts):
            return profile
    return PROFILES[-1]


def canonical(url):
    """A page's URL for comparing: no fragment, and a directory named for
    its index file. The query stays, since some sites tell their pages
    apart by nothing else (OER Commons's ?section=3); page_key() tries a
    reference without it when it matches no page with it."""
    base, _, query = urldefrag(url)[0].partition("?")
    if base.endswith("/"):
        base += "index.html"
    return base + ("?" + query if query else "")


def resource_address(url):
    """A resource's URL for looking it up: no fragment, and its path
    percent-encoded as a browser sends it. A page names an image as
    "Exec summary 1.png"; the archive holds it as "Exec%20summary%201.png",
    because that is what the browser asked for."""
    from urllib.parse import quote, unquote, urlunsplit
    parts = urlsplit(urldefrag(url)[0])
    path = quote(unquote(parts.path), safe="/:@!$&'()*+,;=-._~")
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def page_key(site, url):
    """The page a reference names, or None: its canonical URL, or that
    URL without its query (a tracking parameter, or ?section=0 naming the
    lesson page that holds section 0)."""
    key = canonical(url)
    if key in site.pages:
        return key
    bare = key.split("?", 1)[0]
    return bare if bare in site.pages else None


class Page:
    def __init__(self, url, text, path=None, local=None):
        self.url = canonical(url)
        self.text = text
        self.path = path            # the saved file, when there is one
        self.local = local or {}    # local reference -> resource key
        self.root = None
        self.name = None


class Spooled:
    """A resource's bytes in a file rather than in memory: one the site
    wrote as a web archive was read (own, in its spool folder), or a
    browser's saved file where it is."""

    def __init__(self, path, size, own):
        self.path, self.size, self.own = path, size, own

    def head(self, count):
        with open(self.path, "rb") as fh:
            return fh.read(count)

    def read(self):
        with open(self.path, "rb") as fh:
            return fh.read()


class Site:
    """Pages by canonical URL; resources by key (a URL, or a content hash
    for a browser's local copy), each (bytes or a Spooled, suggested file
    name). spool is the folder a web archive's resources are written to
    as they're read; one is made, and taken out when the program ends,
    where none is given."""

    def __init__(self, spool=None):
        self.pages = {}
        self.resources = {}
        self.by_url = {}            # resource URL -> key
        self.redirects = {}         # URL -> where it redirected
        self.asked = {}             # key -> the name a page asked for it by
        self.notes = []
        self.unwrapped = {}         # page URL -> what it was taken out of
        self.data_pictures = {}     # page name -> pictures written out
        self.kind = ""
        self.held = {}              # a web archive's name -> its Held
        self.spool = spool
        self.text_held = 0          # what of a web archive is held as text

    def add_resource(self, data, name, url=None):
        key = "sha1:" + hashlib.sha1(data).hexdigest()
        self.resources.setdefault(key, (data, name))
        if url:
            self.by_url[resource_address(url)] = key
        return key

    def _spool_folder(self):
        if self.spool is None:
            self.spool = projectpaths.mkdtemp(prefix="sitesource-")
            atexit.register(shutil.rmtree, self.spool, True)
        return self.spool

    def add_pieces(self, pieces, name, url=None):
        """add_resource for bytes given in pieces, written to a file in the
        spool folder as they come and hashed as they're written, never
        held whole. What reading pieces raises passes on, the file taken
        out; a file that can't be written is Unwritten."""
        folder = self._spool_folder()
        try:
            handle, path = projectpaths.mkstemp(prefix="resource-", dir=folder)
        except OSError as exc:
            raise Unwritten(f"a resource couldn't be written in {folder}: "
                            f"{exc.strerror or exc}") from None
        digest, size = hashlib.sha1(), 0
        try:
            with os.fdopen(handle, "wb") as fh:
                for piece in pieces:
                    try:
                        fh.write(piece)
                    except OSError as exc:
                        raise Unwritten(f"a resource couldn't be written in {folder}: "
                                        f"{exc.strerror or exc}") from None
                    digest.update(piece)
                    size += len(piece)
                try:
                    fh.flush()
                except OSError as exc:
                    raise Unwritten(f"a resource couldn't be written in {folder}: "
                                    f"{exc.strerror or exc}") from None
        except BaseException:
            os.remove(path)
            raise
        key = "sha1:" + digest.hexdigest()
        if key in self.resources:
            os.remove(path)
        else:
            self.resources[key] = (Spooled(path, size, own=True), name)
        if url:
            self.by_url[resource_address(url)] = key
        return key

    def add_file(self, path, name, url=None):
        """add_resource for a file on disk, read in pieces to be hashed and
        read again where it is when it's written out."""
        digest, size = hashlib.sha1(), 0
        with open(path, "rb") as fh:
            for piece in iter(lambda: fh.read(PIECE), b""):
                digest.update(piece)
                size += len(piece)
        key = "sha1:" + digest.hexdigest()
        self.resources.setdefault(key, (Spooled(path, size, own=False), name))
        if url:
            self.by_url[resource_address(url)] = key
        return key

    def resource_bytes(self, key):
        """A resource's bytes, read from its file where it's in one."""
        data = self.resources[key][0]
        return data.read() if isinstance(data, Spooled) else data

    def resource_head(self, key, count):
        """A resource's first count bytes."""
        data = self.resources[key][0]
        return data.head(count) if isinstance(data, Spooled) else data[:count]

    def write_resource(self, key, path):
        """Write a resource to path: its bytes, or its file copied there,
        or moved where the site wrote it, given the mode a file written
        plainly has."""
        data = self.resources[key][0]
        if isinstance(data, Spooled) and data.own:
            shutil.move(data.path, path)
            data.path = path
            projectpaths.as_written(path)
        elif isinstance(data, Spooled):
            shutil.copyfile(data.path, path)
        else:
            with open(path, "wb") as fh:
                fh.write(data)


# What a browser's archive can keep of its maker's sign-ins
# (docs/making-warcs.md): the cookies each request sent, the same cookies
# beside each response, where ArchiveWeb.page keeps them so that replay
# can send them again, the cookies a response set, a request's
# authorization header, and a token in a response's body, in an address,
# or in where a response redirected. Each is counted by the host it went
# to or came from, and no value is kept.
HELD_KINDS = (
    ("cookies", "request-cookie", "request(s) sending cookies"),
    ("cookies", "preset-cookie", "response(s) carrying the browser's cookies for replay"),
    ("cookies", "set-cookie", "response(s) setting cookies"),
    ("tokens", "authorization", "request(s) with an authorization header"),
    ("tokens", "token", "response(s) or address(es) holding a token"),
)
TOKEN_NAME = re.compile(r"[?#&](?:access|refresh|id)_token=", re.I)
TOKEN_BODY = re.compile(rb'"(?:access|refresh|id)_token"\s*:|'
                        rb'(?:^|&)(?:access|refresh|id)_token=', re.I)


class Held:
    """What of the recording browser's cookies and tokens one web archive
    holds: for each of HELD_KINDS, the records counted and the hosts
    they went to or came from."""

    def __init__(self):
        self.counts = {kind: 0 for _, kind, _ in HELD_KINDS}
        self.hosts = {kind: set() for _, kind, _ in HELD_KINDS}

    def add(self, kind, url):
        self.counts[kind] += 1
        try:
            host = urlsplit(url).hostname or ""
        except ValueError:
            host = ""
        self.hosts[kind].add(host or "(no host)")

    def __bool__(self):
        return any(self.counts.values())

    def hosts_of(self, group=None):
        """Every host counted, or those of one group (cookies, tokens)."""
        return sorted(set().union(*(self.hosts[kind] for g, kind, _ in HELD_KINDS
                                    if group in (None, g))))

    def said(self, group=None):
        """The counts, as words: "3 request(s) sending cookies, ..."."""
        return ", ".join(f"{self.counts[kind]} {words}" for g, kind, words in HELD_KINDS
                         if group in (None, g) and self.counts[kind])

    def notes(self, name):
        """unpack-report.csv's rows: cookies-held and tokens-held, each
        with its counts and every host."""
        return [(name, f"{group}-held", self.said(group) + "; hosts: "
                 + ", ".join(self.hosts_of(group)))
                for group in ("cookies", "tokens") if self.said(group)]


def _head_fields(block):
    """An HTTP request's or response's header fields as a WARC record's
    block holds them, [(lowercase name, value)], the first line left out;
    read as bytes, so a record that isn't readable HTTP gives what it can,
    and only the head copied, never a response's body."""
    end = block.find(b"\r\n\r\n")
    head = block[:end] if end >= 0 else block[:LONGEST_LINE]
    fields = []
    for line in head.split(b"\r\n")[1:]:
        name, sep, value = line.partition(b":")
        if sep:
            fields.append((name.strip().lower().decode("iso-8859-1"),
                           value.strip().decode("iso-8859-1")))
    return fields


def _count_held(held, kind_of_record, url, block):
    """Count in held what a request, response, or revisit record carries of
    the browser's cookies and tokens (HELD_KINDS); a response's body is
    _count_body's."""
    names = dict(_head_fields(block))
    if kind_of_record == "request":
        if "cookie" in names:
            held.add("request-cookie", url)
        if "authorization" in names or "proxy-authorization" in names:
            held.add("authorization", url)
    else:
        if "x-wabac-preset-cookie" in names:
            held.add("preset-cookie", url)
        if "set-cookie" in names:
            held.add("set-cookie", url)
    if TOKEN_NAME.search(url) or (kind_of_record != "request"
                                  and TOKEN_NAME.search(names.get("location", ""))):
        held.add("token", url)


def _count_body(held, url, kind, body):
    """Count a response whose body, JSON or a form's encoding, names a
    token (access_token and the like), as a sign-in's answer does."""
    if ("json" in kind or kind == "application/x-www-form-urlencoded") \
            and TOKEN_BODY.search(body):
        held.add("token", url)


SAVED_FROM = re.compile(r"<!--\s*saved from url=\(\d+\)(\S+?)\s*-->")
CANONICAL = re.compile(r'<link[^>]*rel="canonical"[^>]*href="([^"]+)"', re.I)

# The encodings a page is read in: those a browser decodes (the Encoding
# Standard's), by Python's names for their codecs. A page's header can
# name any codec Python has, and some aren't for a stranger's text:
# punycode costs the square of what it's given (30 s for a page of 400 KB;
# measured, 2026-12-18), undefined raises whatever it's given, and a name
# Python doesn't know raised LookupError and ended the unpacking. A page
# whose encoding isn't here is read as UTF-8, and said (page_text).
PAGE_CODECS = frozenset((
    "utf-8", "cp866", "iso8859-2", "iso8859-3", "iso8859-4", "iso8859-5", "iso8859-6",
    "iso8859-7", "iso8859-8", "iso8859-10", "iso8859-13", "iso8859-14", "iso8859-15",
    "iso8859-16", "koi8-r", "koi8-u", "mac-roman", "mac-cyrillic", "cp874", "cp1250",
    "cp1251", "cp1252", "cp1253", "cp1254", "cp1255", "cp1256", "cp1257", "cp1258", "gbk",
    "gb18030", "big5", "big5hkscs", "euc_jp", "iso2022_jp", "cp932", "cp949", "utf-16",
    "utf-16-le", "utf-16-be"))
# A label the Encoding Standard takes and Python doesn't, and Python's
# codec for an encoding a browser reads as a wider one of its own.
PAGE_LABELS = {
    "unicode-1-1-utf-8": "utf-8", "unicode11utf8": "utf-8", "unicode20utf8": "utf-8",
    "x-unicode20utf8": "utf-8", "x-sjis": "cp932", "windows-31j": "cp932", "ms_kanji": "cp932",
    "x-euc-jp": "euc_jp", "x-gbk": "gbk", "chinese": "gbk", "csgb2312": "gbk",
    "gb_2312-80": "gbk", "iso-ir-58": "gbk", "x-big5": "big5hkscs", "cn-big5": "big5hkscs",
    "big5": "big5hkscs", "csbig5": "big5hkscs", "big5-hkscs": "big5hkscs",
    "x-x-big5": "big5hkscs", "ks_c_5601-1987": "cp949", "ks_c_5601-1989": "cp949",
    "ksc_5601": "cp949", "ksc5601": "cp949", "korean": "cp949", "windows-949": "cp949",
    "macintosh": "mac-roman", "x-mac-roman": "mac-roman", "csmacintosh": "mac-roman",
    "x-mac-cyrillic": "mac-cyrillic", "x-mac-ukrainian": "mac-cyrillic", "dos-874": "cp874",
    "iso-8859-8-i": "iso8859-8", "logical": "iso8859-8", "visual": "iso8859-8",
    "x-cp1250": "cp1250", "x-cp1251": "cp1251", "x-cp1252": "cp1252", "x-cp1253": "cp1253",
    "x-cp1254": "cp1254", "x-cp1255": "cp1255", "x-cp1256": "cp1256", "x-cp1257": "cp1257",
    "x-cp1258": "cp1258"}
PAGE_WIDER = {"ascii": "cp1252", "iso8859-1": "cp1252", "iso8859-9": "cp1254",
              "iso8859-11": "cp874", "tis-620": "cp874", "gb2312": "gbk", "euc_kr": "cp949",
              "shift_jis": "cp932", "big5": "big5hkscs"}


def page_codec(label):
    """Python's codec for the encoding a page's header names (PAGE_CODECS),
    or None where it names none a browser decodes. A label is read without
    case, and without the spaces around it."""
    label = str(label or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_:+-]{1,40}", label):
        return None
    try:
        name = codecs.lookup(PAGE_LABELS.get(label, label)).name
    except (LookupError, ValueError, TypeError):
        return None
    name = PAGE_WIDER.get(name, name)
    return name if name in PAGE_CODECS else None


def page_text(site, where, data, label):
    """A page's bytes as text, in the encoding its header names where
    that's one a browser decodes (page_codec), and otherwise as UTF-8,
    with a note for where: a name is never given to Python's decoder as
    it came."""
    name = page_codec(label) if label else "utf-8"
    if name is None:
        site.notes.append((where, "encoding-not-known",
                           f"it says it's in {projectpaths.shown(str(label)[:40])}, which "
                           "isn't an encoding a browser reads; read as UTF-8"))
        name = "utf-8"
    return data.decode(name, errors="replace")


def _saved_files(site, folder, shown):
    """The files under a saved page's X_files/, sorted, no link followed
    and none taken: a link, a folder that is one, and a name beginning
    with a dot are left, and said once for the folder. A folder of saved
    pages from elsewhere can hold a link that leads out of it, and the file
    there would become a file of the book's (a page's notes.txt was copied
    from outside the folder so; measured, 2026-12-18)."""
    found, links = [], 0
    for root, dirs, files in os.walk(folder):
        links += sum(1 for d in dirs if os.path.islink(os.path.join(root, d)))
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and not os.path.islink(os.path.join(root, d)))
        for name in sorted(files):
            path = os.path.join(root, name)
            if os.path.islink(path):
                links += 1
            elif not name.startswith(".") and os.path.isfile(path):
                found.append(path)
    if links:
        site.notes.append((shown, "link-left-out",
                           f"{links} link(s) among its files, which could lead anywhere; "
                           "not read"))
    return sorted(found)


def load_saved(directory):
    """A browser's "complete" saves: X.html beside X_files/."""
    site = Site()
    site.kind = "browser save"
    for path in sorted(glob.glob(os.path.join(directory, "*.htm*"))):
        if os.path.islink(path) or not os.path.isfile(path):
            site.notes.append((os.path.basename(path), "link-left-out",
                               "a link or a folder, not a file; not read"))
            continue
        with open(path, "rb") as fh:
            raw = fh.read()
        text = raw.decode("utf-8", errors="replace")
        m = SAVED_FROM.search(text[:2000]) or CANONICAL.search(text[:20000])
        url = m.group(1) if m else "file:///" + os.path.basename(path)
        if not m:
            site.notes.append((os.path.basename(path), "no-url",
                               "the file says nowhere what URL it was saved "
                               "from; links to it from other pages won't "
                               "find it"))
        page = Page(url, text, path)
        files = os.path.splitext(path)[0] + "_files"
        if os.path.islink(files):
            site.notes.append((os.path.basename(files), "link-left-out",
                               "a link, not a folder; not read"))
        elif os.path.isdir(files):
            for resource in _saved_files(site, files, os.path.basename(files)):
                relative = os.path.relpath(resource, directory).replace(
                    os.sep, "/")
                name = os.path.basename(resource)
                if name.endswith(".download"):     # Chrome's name for a script
                    name = name[:-len(".download")]
                # A file of a name a coding assistant reads (CLAUDE.md) isn't
                # read, so a page's link to it is to a file the save doesn't
                # hold: its folder's copy in upstream/ hasn't it either
                # (unpacking.copy_folder).
                if bags.instruction_file(relative):
                    site.notes.append((relative, unpacking.SETTINGS_NAME,
                                       unpacking.INSTRUCTION_WHY + "; not read"))
                    continue
                # Read where it is when it's written out, never held whole.
                page.local[relative] = site.add_file(resource, name)
        if page.url in site.pages:
            site.notes.append((os.path.basename(path), "duplicate-page",
                               f"saved twice as {page.url}; the first is used"))
            continue
        site.pages[page.url] = page
    return site


def _mhtml_header(part, name):
    """A header's value as text, its folded lines joined, or ""."""
    return re.sub(r"[\r\n]+", "", str(part[name] or "")).strip()


def load_mhtml(paths):
    """One .mhtml per page, as Chrome writes it."""
    site = Site()
    site.kind = "MHTML"
    for path in sorted(paths):
        shown = os.path.basename(path)
        # Read under the email package's older policy, which keeps a header
        # as the text it is. Under policy.default each header is parsed as
        # it's asked for, at a cost that grows faster than its length (22 s
        # for 489 KB of a Content-Type's parameters, 4.6 s for a 400 KB
        # Content-Location, against 0.05 s and under 0.01 s read this way;
        # measured, 2026-12-18), and nothing here needs what that parse
        # gives: an address is written as it is, on one line.
        try:
            with open(path, "rb") as fh:
                message = email.message_from_binary_file(fh)
            parts = list(message.walk())
        except RecursionError:
            site.notes.append((shown, "unreadable-mhtml", "its parts nest deeper than a "
                               "saved page's do; not read"))
            continue
        url = _mhtml_header(message, "Snapshot-Content-Location")
        html = None
        for part in parts:
            if part.is_multipart():
                continue
            location = _mhtml_header(part, "Content-Location")
            data = part.get_payload(decode=True) or b""
            if part.get_content_type() == "text/html" and location == url \
                    and html is None:
                html = page_text(site, shown, data, part.get_content_charset())
            elif location:
                name = posixpath.basename(urlsplit(location).path) or "file"
                site.add_resource(data, name, location)
        if html is None:
            site.notes.append((os.path.basename(path), "no-page",
                               "no HTML part at the snapshot's own URL"))
            continue
        page = Page(url, html, path)
        if page.url in site.pages:
            site.notes.append((os.path.basename(path), "duplicate-page",
                               f"saved twice as {page.url}; the first is used"))
            continue
        site.pages[page.url] = page
    return site


# The longest line a WARC record's headers may have; a longer one isn't
# a WARC's.
LONGEST_LINE = 1 << 16


class TooMuch(ValueError):
    """A web archive that holds more than an unpacker takes: what it says
    names the file and the limit, as unpacking.over_limits says of a zip."""


class Unreadable(ValueError):
    """A file taken for a web archive whose records can't be read: its gzip
    cut short or broken, a WACZ member that isn't what its zip says, or a
    record that isn't one. What it says names the file."""


def _unreadable(label, error):
    """The Unreadable for what reading a web archive raised. zipfile's
    words for a WACZ's member that's encrypted are its entry's, printed."""
    if isinstance(error, (RuntimeError, UnicodeError)):
        error = bags.why_unread(error, "one of its files")
    return Unreadable(f"{label} can't be read as a web archive: {error}")


class _Budget:
    """What a web archive may expand to as its records are read, the
    limits a project archive's zip is held to (unpacking.over_limits): no
    more than bags.MOST_BYTES read and decoded in all, nor bags.MOST_FILES
    response and revisit records; and gzip, the archive's or a response's
    own, no more than bags.MOST_RATIO times what it was compressed to,
    past bags.RATIO_FROM (_most)."""

    def __init__(self, label):
        self.label = label
        self.read = 0
        self.records = 0

    def _check(self):
        problem = unpacking.over_limits(self.label, self.records, self.read)
        if problem:
            raise TooMuch(problem)

    def add(self, count):
        self.read += count
        self._check()

    def record(self):
        self.records += 1
        self._check()


def _most(compressed):
    """The most bytes gzip of compressed bytes may expand to."""
    return max(bags.RATIO_FROM, bags.MOST_RATIO * max(compressed, 1))


class _Counted:
    """A WARC's records as they're read from a stream, gzipped or not,
    each byte counted (_Budget), and a gzipped one's no more than _most
    of what it was compressed to (compressed, None for a plain file)."""

    def __init__(self, stream, budget, name, compressed=None):
        self._stream = stream
        self._budget = budget
        self._name = name
        self._most = None if compressed is None else _most(compressed)
        self._read = 0

    def _count(self, count):
        self._read += count
        if self._most is not None and self._read > self._most:
            raise TooMuch(f"{self._name} expands more than {bags.MOST_RATIO} times")
        self._budget.add(count)

    def readline(self):
        line = self._stream.readline(LONGEST_LINE + 1)
        if len(line) > LONGEST_LINE:
            raise ValueError(f"not a WARC record: a line longer than {LONGEST_LINE} bytes")
        self._count(len(line))
        return line

    def read(self, length):
        pieces, left = [], length
        while left > 0:
            piece = self._stream.read(min(left, 1 << 20))
            if not piece:
                break
            self._count(len(piece))
            pieces.append(piece)
            left -= len(piece)
        return b"".join(pieces)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._stream.close()


def _zlib_header(data):
    """Whether data starts as zlib's wrapper of deflate's data does."""
    return len(data) >= 2 and data[0] & 0x0F == 8 and data[0] >> 4 <= 7 \
        and ((data[0] << 8) | data[1]) % 31 == 0


def _inflated(pieces, encoding, budget, url, encoded):
    """The content of a gzip body (every member of it, zeros after the last
    let be, as gzip reads them) or a deflate one (zlib's wrapper or bare,
    as its first two bytes say), given in pieces, decoded in pieces of no
    more than PIECE: no more than _most of encoded, the body's length, in
    all (TooMuch past it), each piece counted in budget. zlib.error where
    it can't be read, or ends before its compressed data does."""
    most, total = _most(encoded), 0

    def made(data):
        nonlocal total
        total += len(data)
        if total > most:
            raise TooMuch(f"{budget.label} holds a response for {url} whose content "
                          f"expands more than {bags.MOST_RATIO} times")
        budget.add(len(data))
        return data
    if encoding in ("gzip", "x-gzip"):
        inflater, fed = zlib.decompressobj(16 + zlib.MAX_WBITS), False
        for piece in pieces:
            data = piece
            while data:
                if inflater.eof:
                    if not data.strip(b"\x00"):
                        break
                    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
                fed = True
                out = inflater.decompress(data, PIECE)
                if out:
                    yield made(out)
                data = inflater.unused_data if inflater.eof else inflater.unconsumed_tail
        if fed and not inflater.eof:
            raise zlib.error("Compressed file ended before the end-of-stream marker was "
                             "reached")
        return
    inflater, start = None, b""
    for piece in pieces:
        data = piece
        if inflater is None:
            start += data
            if len(start) < 2:
                continue
            inflater = zlib.decompressobj(zlib.MAX_WBITS if _zlib_header(start)
                                          else -zlib.MAX_WBITS)
            data = start
        while data and not inflater.eof:
            out = inflater.decompress(data, PIECE)
            if out:
                yield made(out)
            data = inflater.unconsumed_tail
    if inflater is None and start:
        inflater = zlib.decompressobj(-zlib.MAX_WBITS)
        out = inflater.decompress(start, PIECE)
        if out:
            yield made(out)
    if inflater is not None and not inflater.eof:
        raise zlib.error("its content ends before its compressed data does")


def _dechunked(pieces):
    """A chunked body's content, from its pieces, as a whole one is read:
    each chunk's size line to its CRLF, the chunks to one of size 0, and a
    body that ends partway giving what it holds. Read by position within a
    piece, never by slicing what's left each time, which took a body of
    many small chunks in time its length squared."""
    buffer, at, left, state = b"", 0, 0, "size"
    for piece in pieces:
        buffer, at = buffer[at:] + piece, 0
        while at < len(buffer):
            if state == "size":
                end = buffer.find(b"\r\n", at)
                if end < 0:
                    if len(buffer) - at > LONGEST_LINE:
                        raise ValueError(f"a chunk's size line longer than {LONGEST_LINE} "
                                         "bytes")
                    break
                size = int(buffer[at:end].split(b";")[0].strip() or b"0", 16)
                at = end + 2
                if size == 0:
                    return
                left, state = size, "data"
            elif state == "data":
                take = min(left, len(buffer) - at)
                yield buffer[at:at + take]
                at, left = at + take, left - take
                if not left:
                    state = "end"
            else:
                if len(buffer) - at < 2:
                    break
                at, state = at + 2, "size"
    if state == "size" and buffer[at:].strip():
        int(buffer[at:].split(b";")[0].strip(), 16)


def _decoded(headers, pieces, budget, url, encoded):
    """A response's content from its body's pieces: chunked transfer
    undone, gzip or deflate content decoded within the archive's limits;
    ValueError for an encoding the standard library can't decode, and
    zlib.error, as _inflated raises it, as the pieces are read."""
    if "chunked" in headers.get("transfer-encoding", "").lower():
        pieces = _dechunked(pieces)
    encoding = headers.get("content-encoding", "").lower()
    if encoding in ("gzip", "x-gzip", "deflate"):
        return _inflated(pieces, encoding, budget, url, encoded)
    if encoding and encoding != "identity":
        raise ValueError(f"content encoded as {encoding}, which the standard library can't "
                         "decode")
    return pieces


def _parsed_head(head):
    """(status, headers) of an HTTP head, to its blank line: the status a
    number, 0 where it isn't one; each header by its lowercased name, the
    last of a name kept."""
    lines = head.split(b"\r\n\r\n", 1)[0].decode("iso-8859-1").split("\r\n")
    parts = lines[0].split(" ", 2)
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    return status, headers


def _http_response(block, budget=None, url=""):
    """(status, headers, body) from an HTTP response as a WARC holds it,
    whole: chunked transfer undone, gzip or deflate content decoded within
    the archive's limits (budget, a _Budget), as load_warc reads one in
    pieces."""
    budget = budget or _Budget("the archive")
    head, _, body = block.partition(b"\r\n\r\n")
    status, headers = _parsed_head(head)
    encoding = headers.get("content-encoding", "").lower()
    try:
        body = b"".join(_decoded(headers, [body], budget, url, len(body)))
    except zlib.error as exc:
        raise ValueError(f"its {encoding} content can't be read: {exc}")
    return status, headers, body


def _warc_streams(path, budget):
    """Each WARC in path, as a _Counted stream: the file itself, or a
    WACZ's archive/*.warc*, read as it's needed, not whole (the zip's own
    sizes are unpacking.zip_problem's to check)."""
    label = os.path.basename(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            for info in sorted(archive.infolist(), key=lambda info: info.filename):
                name = info.filename
                if name.startswith("archive/") and ".warc" in name:
                    with archive.open(info) as member:
                        called = f"{label}'s {name}"
                        yield name, (_Counted(gzip.GzipFile(fileobj=member), budget,
                                              called, info.file_size)
                                     if name.endswith(".gz")
                                     else _Counted(member, budget, called))
        return
    with open(path, "rb") as fh:
        head = fh.read(2)
    if head == b"\x1f\x8b":
        yield path, _Counted(gzip.open(path), budget, label, os.path.getsize(path))
    else:
        yield path, _Counted(open(path, "rb"), budget, label)


def _text_kind(kind):
    """Whether a response of this media type is read as a page or as data
    (HTML, XHTML, JSON, a form's encoding), and so held in memory."""
    return kind in ("text/html", "application/xhtml+xml",
                    "application/x-www-form-urlencoded") or "json" in kind


def _held_text(site, label, url, pieces):
    """A response's content read as text, held in memory: None, with a
    note, past TEXT_MOST; TooMuch where what the archive's text comes to
    passes TEXT_TOTAL_MOST."""
    held, size = [], 0
    for piece in pieces:
        size += len(piece)
        if size > TEXT_MOST:
            most = f"{TEXT_MOST >> 20} MB" if TEXT_MOST >= 1 << 20 else f"{TEXT_MOST} bytes"
            site.notes.append((url, "response-too-large",
                               f"more than {most}, more than a page or its data is read "
                               "for; left out"))
            return None
        held.append(piece)
    site.text_held += size
    if site.text_held > TEXT_TOTAL_MOST:
        most = (f"{TEXT_TOTAL_MOST >> 30} GB" if TEXT_TOTAL_MOST >= 1 << 30
                else f"{TEXT_TOTAL_MOST} bytes")
        raise TooMuch(f"{label} holds more than {most} of pages and data")
    return b"".join(held)


def load_warc(paths, spool=None):
    """Response records from one or more WARC or WACZ files. An HTML
    response on the host of the first page is a page; anything else a
    resource. A redirect is followed when a reference is looked up. Each
    record is read in pieces: a page or data held in memory to its limits
    (TEXT_MOST, TEXT_TOTAL_MOST), any other resource written to a file in
    spool (Site's), never whole."""
    site = Site(spool)
    site.kind = "WARC"
    htmls, aliases, seeds, parts, edtech = [], [], [], [], []
    for path in sorted(paths):
        label = os.path.basename(path)
        budget = _Budget(label)
        held = site.held.setdefault(label, Held())
        try:
            seeds += _recorded_pages(path)
            for _, stream in _warc_streams(path, budget):
                with stream:
                    for _, _, headers, block in _record_heads(stream):
                        _read_record(site, label, budget, held, headers, block, htmls,
                                     aliases, parts, edtech)
        except (TooMuch, Unwritten):
            raise
        except _Broken as exc:
            raise Unreadable(f"{label} can't be read as a web archive: {exc.args[0]}") \
                from None
        except (ValueError, *bags.UNREAD_ZIP) as exc:
            raise _unreadable(label, exc) from None
    for url, earlier in aliases:
        key = site.by_url.get(resource_address(earlier))
        if key:
            site.by_url.setdefault(resource_address(url), key)
    # The book's site: the first page the archive says was recorded (a
    # WACZ lists them), or else the first HTML fetched, which for a crawl
    # is where it started. A browser fetches other sites' HTML first
    # often enough (a sign-in relay, a share widget).
    host = next((host for host in (urlsplit(url).netloc for url in seeds) if host), "") or (
        urlsplit(htmls[0][0]).netloc if htmls else "")
    for url, text in htmls:
        if urlsplit(url).netloc == host:
            page = Page(url, text)
            site.pages.setdefault(page.url, page)
        else:
            site.add_resource(text.encode("utf-8"),
                              posixpath.basename(urlsplit(url).path)
                              or "page.html", url)
    # HTML delivered as JSON is a page only when it's part of a page the
    # archive holds: the same address with another query, as a lesson
    # fetches its sections. Anything else carrying HTML in JSON (an
    # oEmbed answer, a widget) is a resource like any JSON.
    for url, fragment, body in parts:
        bare = canonical(url).split("?", 1)[0]
        if bare in site.pages and canonical(url) not in site.pages:
            page = Page(url, fragment)
            site.pages[page.url] = page
        else:
            site.add_resource(body, posixpath.basename(urlsplit(url).path)
                              or "data.json", url)
    _edtech_pages(site, edtech)
    return site


def _read_record(site, label, budget, held, headers, block, htmls, aliases, parts,
                 edtech):
    """Read one record of a web archive into site, as load_warc says."""
    kind_of_record = headers.get("warc-type")
    url = headers.get("warc-target-uri", "").strip("<>")
    if kind_of_record not in ("request", "response", "revisit"):
        return
    head, rest = _http_head(block)
    _count_held(held, kind_of_record, url, head if head is not None else rest)
    if kind_of_record == "request":
        return
    budget.record()
    if not url.startswith(("http://", "https://")) or not urlsplit(url).netloc:
        return
    if head is None:
        if kind_of_record == "response":
            site.notes.append((url, "unreadable-response", "its HTTP head is longer than "
                               f"{HEAD_MOST >> 20} MB"))
        return
    status, http = _parsed_head(head)
    if kind_of_record == "revisit":
        # A browser's archive stores a redirect, and a payload it has
        # already recorded, as a revisit: the HTTP headers, and a pointer
        # to the earlier record in place of the body.
        if 300 <= status < 400 and http.get("location"):
            site.redirects[urldefrag(url)[0]] = urljoin(url, http["location"])
        elif 200 <= status < 300:
            earlier = headers.get("warc-refers-to-target-uri", "").strip("<>")
            if earlier and earlier != url:
                aliases.append((url, earlier))
        return
    if 300 <= status < 400 and http.get("location"):
        site.redirects[urldefrag(url)[0]] = urljoin(url, http["location"])
        return
    if status != 200:
        return
    kind = http.get("content-type", "").split(";")[0].strip()
    encoding = http.get("content-encoding", "").lower()
    try:
        pieces = _decoded(http, itertools.chain((rest,) if rest else (), block.pieces()),
                          budget, url, block.length - len(head))
        if not _text_kind(kind.lower()):
            # Named as the site names it, not as it was encoded for the
            # request: "Exec summary 1.png".
            leaf = unquote(posixpath.basename(urlsplit(url).path))
            site.add_pieces(pieces, leaf or "file", url)
            return
        body = _held_text(site, label, url, pieces)
    except (TooMuch, Unwritten):
        raise
    except zlib.error as exc:
        site.notes.append((url, "unreadable-response",
                           f"its {encoding} content can't be read: {exc}"))
        return
    except ValueError as exc:
        site.notes.append((url, "unreadable-response", str(exc)))
        return
    if body is None:
        return
    _count_body(held, url, kind.lower(), body)
    record = _edtech_record(url, body) if "json" in kind else None
    if record:
        edtech.append(record)
        return
    fragment = _html_in_json(body) if "json" in kind else None
    if fragment is not None:
        parts.append((url, fragment, body))
    elif kind in ("text/html", "application/xhtml+xml"):
        charset = re.search(r"charset=([\w-]+)", http.get("content-type", ""))
        text = page_text(site, url, body, charset.group(1) if charset else None)
        inner = apps_script_page(url, text)
        if inner:
            site.unwrapped[canonical(url)] = "apps-script"
            text = inner
        elif inner == "":
            site.notes.append((url, "apps-script-unread", (
                "a Google Apps Script page whose own HTML couldn't be read from its "
                "goog.script.init; only the wrapper is here")))
        htmls.append((url, text))
    else:
        leaf = unquote(posixpath.basename(urlsplit(url).path))
        site.add_resource(body, leaf or "file", url)


# ---------------------------------------------------------------------------
# A web archive's copy without its recorder's sign-ins

# What the project's upstream/ is given of a web archive (cut_down): its
# response and revisit records alone, the records an unpacker reads, each
# as it was but for what the recording browser's sign-ins can be in. A
# request record holds the cookies the browser sent, its authorization
# header, and the body of any form it posted, a sign-in's password among
# them; a response's Set-Cookie, and the x-wabac-preset-cookie that
# ArchiveWeb.page adds, hold cookies; and a response or an address can
# carry a token (TOKEN_NAME, TOKEN_BODY). Of a kept record's WARC headers,
# those the standard names are kept, but WARC-Concurrent-To and
# WARC-Filename, which name records and files the copy hasn't. A
# warcinfo, metadata, or resource record, which can name the machine
# and the person that recorded the archive, isn't copied; the copy's own
# warcinfo record says what it was made from, and names the pages a WACZ
# says were recorded (RECORDED_PAGE). Each record is its own gzip member,
# read and written in pieces, never whole.
KEPT_WARC_HEADERS = frozenset((
    "warc-type", "warc-record-id", "warc-date", "warc-target-uri", "content-type",
    "content-length", "warc-block-digest", "warc-payload-digest", "warc-ip-address",
    "warc-refers-to", "warc-refers-to-target-uri", "warc-refers-to-date", "warc-profile",
    "warc-truncated", "warc-identified-payload-type", "warc-segment-number",
    "warc-segment-origin-id", "warc-segment-total-length", "warc-warcinfo-id"))
DROPPED_HTTP_HEADERS = frozenset((b"set-cookie", b"set-cookie2", b"x-wabac-preset-cookie"))
# A site's own text can repeat a cookie's value: LibreTexts' MindTouch
# writes its session cookie's into every page's script as "sessionId". So
# each value the archive's records carry in their headers (a request's
# Cookie, a response's Set-Cookie, Set-Cookie2, and x-wabac-preset-cookie)
# is looked for in the content of each page, script, style sheet, and data
# the copy keeps (_searched_kind), to TEXT_MOST, by each of its runs of
# COOKIE_RUN_SHORTEST or more letters and digits, and so no short value (a
# flag, a language) is: counted where found (CutDown.in_bodies), and
# overwritten with x's, the value whole where it's there whole, where
# cut_down is asked to blank them. No more than MOST_COOKIE_VALUES values,
# nor COOKIE_VALUES_MOST bytes of them, are looked for (TooMuch).
COOKIE_RUN_SHORTEST = 12
MOST_COOKIE_VALUES = 100000
COOKIE_VALUES_MOST = 64 << 20
_COOKIE_RUN = re.compile(rb"[A-Za-z0-9]{%d,}" % COOKIE_RUN_SHORTEST)
# What a blanked response's head loses, its content written as decoded,
# and given anew: its length.
IDENTITY_HTTP_HEADERS = frozenset((b"content-encoding", b"transfer-encoding",
                                   b"content-length"))
# The most of a record's block read for its HTTP head, of a JSON or form
# response read for a token, as it's held and as it's decoded, and of a
# warcinfo record read for the pages it names; the most header lines one
# record may have.
HEAD_MOST = 1 << 20
TOKEN_READ_MOST = 64 << 20
# What of a web archive's responses load_warc holds in memory: one read as
# a page or as data (_text_kind) to TEXT_MOST, and all of those together
# to TEXT_TOTAL_MOST; any other resource is written to a file as it's
# read, never held whole.
TEXT_MOST = 64 << 20
TEXT_TOTAL_MOST = 2 << 30
WARCINFO_MOST = 64 << 20
MOST_HEADER_LINES = 4096
PIECE = 1 << 20
# What of a changed record is held in memory before it's spooled to the
# copy's folder, and the gzip level each record's member is written at.
SPOOLED = 8 << 20
COPY_LEVEL = 6
RECORDED_PAGE = "recorded-page"
_WARC_DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?Z\Z")


class Unwritten(OSError):
    """The copy cut_down writes couldn't be written: what it says names
    it and why."""


class _Broken(Exception):
    """What a web archive's own stream raised as a record's block was read
    in pieces (its gzip, a WACZ's member), told apart from what a
    response's content raises as it's decoded."""


class _Block:
    """A record's block, read in pieces from its stream: no more than its
    Content-Length, short when the stream ends first."""

    def __init__(self, stream, length):
        self._stream = stream
        self.length = self.left = length
        self.short = False

    def read(self, most=PIECE):
        count = min(most, self.left)
        try:
            data = self._stream.read(count) if count else b""
        except TooMuch:
            raise
        except (ValueError, *bags.UNREAD_ZIP) as exc:
            raise _Broken(str(exc)) from None
        self.left -= len(data)
        if len(data) < count:
            self.short, self.left = True, 0
        return data

    def pieces(self):
        while self.left:
            piece = self.read()
            if not piece:
                return
            yield piece

    def skip(self):
        for _ in self.pieces():
            pass


def _record_heads(stream):
    """(version line, header lines, headers, block) for each record of a
    WARC read from a _Counted stream, gzipped per record or not: a version
    line, headers, a blank line, and Content-Length bytes, the block a
    _Block to read in pieces; what's left of it is skipped before the next
    record is read."""
    while True:
        line = stream.readline()
        if not line:
            return
        if not line.strip():
            continue
        if not line.startswith(b"WARC/"):
            raise ValueError(f"not a WARC record: {line[:40]!r}")
        lines, headers = [], {}
        while True:
            field = stream.readline()
            if not field or not field.strip():
                break
            if len(lines) == MOST_HEADER_LINES:
                raise ValueError(f"not a WARC record: more than {MOST_HEADER_LINES} "
                                 "header lines")
            lines.append(field)
            name, _, value = field.decode("utf-8", "replace").partition(":")
            headers[name.strip().lower()] = value.strip()
        length = headers.get("content-length", "0")
        if not length.isdigit():
            raise ValueError(f"not a WARC record: a Content-Length of {length[:40]!r}")
        block = _Block(stream, int(length))
        yield line, lines, headers, block
        block.skip()


def _warcinfo_pages(path):
    """The pages a WARC's first record, a warcinfo record, names in its
    RECORDED_PAGE fields; none where it has none, or where the file can't
    be read so far."""
    try:
        for _, stream in _warc_streams(path, _Budget(os.path.basename(path))):
            with stream:
                for _, _, headers, block in _record_heads(stream):
                    if headers.get("warc-type") != "warcinfo" or block.length > WARCINFO_MOST:
                        return []
                    text = b"".join(block.pieces()).decode("utf-8", "replace")
                    pages = []
                    for line in text.splitlines():
                        name, _, value = line.partition(":")
                        if name.strip().lower() == RECORDED_PAGE and value.strip():
                            pages.append(value.strip())
                    return pages
    except (EOFError, OSError, zlib.error, ValueError, _Broken):
        return []
    return []


def _http_head(block):
    """(head, rest): the HTTP head at the start of a record's block, to
    its blank line, and what was read past it. Within HEAD_MOST, or the
    whole block where it ends first (a revisit's head alone); head is
    None where neither, rest what was read."""
    data = block.read(HEAD_MOST)
    end = data.find(b"\r\n\r\n")
    if end >= 0:
        return data[:end + 4], data[end + 4:]
    if not block.left:
        return data, b""
    return None, data


def _without(head, names):
    """An HTTP head without the lines of the headers names names, and a
    line folded onto one of them; and whether any was taken out."""
    lines = head.split(b"\r\n")
    kept, dropping = lines[:1], False
    for line in lines[1:]:
        if line[:1] in (b" ", b"\t") and line.strip():
            if not dropping:
                kept.append(line)
            continue
        name, sep, _ = line.partition(b":")
        dropping = bool(sep) and name.strip().lower() in names
        if not dropping:
            kept.append(line)
    return b"\r\n".join(kept), len(kept) != len(lines)


def _without_cookies(head):
    """An HTTP head without DROPPED_HTTP_HEADERS' lines, and a line folded
    onto one of them; and whether any was taken out."""
    return _without(head, DROPPED_HTTP_HEADERS)


def _identity_head(head, length):
    """An HTTP head for content written as it was decoded: no
    Content-Encoding or Transfer-Encoding, and its Content-Length given."""
    head = _without(head, IDENTITY_HTTP_HEADERS)[0].rstrip(b"\r\n")
    return head + b"\r\nContent-Length: %d\r\n\r\n" % length


def _kept_headers(lines, info_id, length=None, digest=None, payload=None):
    """A copied record's WARC header lines: those KEPT_WARC_HEADERS names,
    in their order, ending in CRLF; WARC-Warcinfo-ID the copy's own; where
    the block changed, its Content-Length and WARC-Block-Digest given
    anew; and where its payload changed, WARC-Payload-Digest."""
    kept, digested, payload_given = [], False, False
    for line in lines:
        name, sep, _ = line.partition(b":")
        key = name.strip().lower().decode("ascii", "replace")
        if not sep or key not in KEPT_WARC_HEADERS:
            continue
        line = line.rstrip(b"\r\n") + b"\r\n"
        if key == "warc-warcinfo-id":
            line = b"WARC-Warcinfo-ID: " + info_id + b"\r\n"
        elif key == "content-length" and length is not None:
            line = b"Content-Length: %d\r\n" % length
        elif key == "warc-block-digest" and digest is not None:
            line, digested = b"WARC-Block-Digest: " + digest + b"\r\n", True
        elif key == "warc-payload-digest" and payload is not None:
            line, payload_given = b"WARC-Payload-Digest: " + payload + b"\r\n", True
        kept.append(line)
    if digest is not None and not digested:
        kept.append(b"WARC-Block-Digest: " + digest + b"\r\n")
    if payload is not None and not payload_given:
        kept.append(b"WARC-Payload-Digest: " + payload + b"\r\n")
    return kept


def cut_name(name):
    """The copy's name: the archive's, without .wacz, .warc.gz, .warc,
    or .gz, as a .warc.gz."""
    for suffix in (".wacz", ".warc.gz", ".warc", ".gz"):
        if name.lower().endswith(suffix):
            name = name[:-len(suffix)]
            break
    return (name or "archive") + ".warc.gz"


class CutDown:
    """What cut_down wrote: the copy (path, name) and what it was made
    from (label, size, sha256); held, what the original held of the
    recording browser's sign-ins, counted as load_warc counts them; how
    many records were copied, taken out, or copied with their cookie
    headers taken off; and of the responses kept, how many hold a cookie's
    value in their content (in_bodies, by host), overwritten where blank,
    and how many of the kinds searched weren't (unsearched)."""

    def __init__(self, path, folder, blank=False):
        self.label = os.path.basename(path)
        self.name = cut_name(self.label)
        self.path = os.path.join(folder, self.name)
        self.size = os.path.getsize(path)
        self.sha256 = ""
        self.held = Held()
        self.kept = self.requests = self.uncookied = self.tokens = self.others = 0
        self.blank = blank
        self.values = {}
        self.in_bodies = self.unsearched = 0
        self.body_hosts = set()
        # A blanked response's new payload digest and length, by its
        # record's id and its old payload digest (_digest_key), for a
        # revisit after it. A revisit before it, written before its
        # response is read, keeps the old: the copy is written in the
        # archive's order, and nothing but a replay reads the digest.
        self.blanked = {}

    def row(self):
        """unpack-report.csv's upstream-copy row: what the copy holds and
        what it left out."""
        said = (f"a copy of {self.label} ({self.size} bytes, SHA-256 {self.sha256}), its "
                f"{self.kept} response and revisit record(s) alone, {self.uncookied} of them "
                f"without their cookie headers; left out: {self.requests} request "
                f"record(s), {self.tokens} record(s) holding a token, {self.others} other "
                "record(s)")
        if self.in_bodies:
            said += (f"; {self.in_bodies} response(s) kept repeat the value of one of its "
                     "cookies in their own content, "
                     + ("each value overwritten with x's" if self.blank else "kept as it was")
                     + f", for {len(self.body_hosts)} host(s): "
                     + ", ".join(sorted(self.body_hosts)))
        if self.unsearched:
            said += (f"; {self.unsearched} page(s), script(s), style sheet(s), or data not "
                     f"searched for its cookies' values (more than {TEXT_MOST >> 20} MB, or "
                     "content that can't be decoded)")
        return said


def _unwritten(cut, exc):
    return Unwritten(f"the copy of {cut.label} couldn't be written in "
                     f"{os.path.dirname(cut.path)}: {exc.strerror or exc}")


class _Out:
    """The copy's file, written through; a write that fails is Unwritten."""

    def __init__(self, fh, cut):
        self._fh, self._cut = fh, cut

    def write(self, data):
        try:
            return self._fh.write(data)
        except OSError as exc:
            raise _unwritten(self._cut, exc) from None

    def flush(self):
        try:
            self._fh.flush()
        except OSError as exc:
            raise _unwritten(self._cut, exc) from None

    def tell(self):
        return self._fh.tell()

    def back_to(self, where):
        """Take back what was written since where (a record cut short)."""
        try:
            self._fh.seek(where)
            self._fh.truncate()
        except OSError as exc:
            raise _unwritten(self._cut, exc) from None


def _member(out, pieces):
    """Write pieces, bytes, to out as one gzip member, the same bytes every
    time (no time or name in its header)."""
    with gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0,
                       compresslevel=COPY_LEVEL) as member:
        for piece in pieces:
            member.write(piece)


def _spooled(cut, pieces):
    """(spool, length, digest) of pieces, held in memory to SPOOLED and in
    a file beside the copy past it, read back from its start."""
    spool = projectpaths.SpooledTemporaryFile(max_size=SPOOLED,
                                              dir=os.path.dirname(cut.path))
    digest, length = hashlib.sha256(), 0
    try:
        for piece in pieces:
            try:
                spool.write(piece)
            except OSError as exc:
                raise _unwritten(cut, exc) from None
            digest.update(piece)
            length += len(piece)
        try:
            spool.seek(0)
        except OSError as exc:
            raise _unwritten(cut, exc) from None
    except BaseException:
        spool.close()
        raise
    return spool, length, b"sha256:" + digest.hexdigest().encode()


def _spool_pieces(spool):
    with spool:
        while True:
            piece = spool.read(PIECE)
            if not piece:
                return
            yield piece


def _field(value):
    """A warcinfo field's value, on one line."""
    return re.sub(r"[\x00-\x1f\x7f]", "?", value)


def _warcinfo(cut, date, info_id, pages):
    """The copy's warcinfo record: what it is, what it was made from, and
    the pages the original says were recorded."""
    fields = [("software", "TextbookImprover unpack-site.py"),
              ("format", "WARC File Format 1.1"),
              ("description", f"A copy of {_field(cut.label)} ({cut.size} bytes, SHA-256 "
               f"{cut.sha256}) holding only its response and revisit records, without the "
               "requests its browser sent, the cookies its responses set or carried, the "
               "records that hold a token, and its other records"
               + ("; the value of any of its cookies in a response's own content "
                  "overwritten with x's, that content written as decoded."
                  if cut.blank else "."))]
    fields += [(RECORDED_PAGE, page) for page in pages]
    block = "".join(f"{name}: {value}\r\n" for name, value in fields).encode("utf-8")
    head = (f"WARC/1.1\r\nWARC-Type: warcinfo\r\nWARC-Record-ID: {info_id.decode()}\r\n"
            f"WARC-Date: {date}\r\nWARC-Filename: {_field(cut.name)}\r\n"
            f"Content-Type: application/warc-fields\r\nContent-Length: {len(block)}\r\n"
            f"WARC-Block-Digest: sha256:{hashlib.sha256(block).hexdigest()}\r\n\r\n")
    return [head.encode("utf-8"), block, b"\r\n\r\n"]


def _first_date(path):
    """The WARC-Date of the archive's first record, which the copy's
    warcinfo record is dated by (the same copy every time), or the
    epoch's start where it gives none that reads."""
    date = ""
    for _, stream in _warc_streams(path, _Budget(os.path.basename(path))):
        with stream:
            for _, _, headers, _ in _record_heads(stream):
                date = headers.get("warc-date", "")
                break
        break
    return date if _WARC_DATE.match(date) else "1970-01-01T00:00:00Z"


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for piece in iter(lambda: fh.read(PIECE), b""):
            digest.update(piece)
    return digest.hexdigest()


def _cookie_strings(name, value):
    """The values a cookie header gives: each name=value pair's of a
    Cookie or an x-wabac-preset-cookie, the first pair's of a Set-Cookie
    or Set-Cookie2, quotes taken off."""
    pairs = value.split(";")
    if name in ("set-cookie", "set-cookie2"):
        pairs = pairs[:1]
    for pair in pairs:
        _, sep, given = pair.partition("=")
        given = (given if sep else pair).strip()
        if len(given) > 1 and given[0] == given[-1] == '"':
            given = given[1:-1]
        if given:
            yield given


def _cookie_values(path):
    """{run: [(value, where the run starts in it)]}: each value the web
    archive at path's records carry in a cookie header, and the same
    percent-decoded where that differs, by each of its runs of
    COOKIE_RUN_SHORTEST or more letters and digits (_COOKIE_RUN), a value
    without one left out. Read within the limits load_warc reads within;
    TooMuch past MOST_COOKIE_VALUES or COOKIE_VALUES_MOST."""
    label = os.path.basename(path)
    found, values, size = {}, set(), 0
    for _, stream in _warc_streams(path, _Budget(label)):
        with stream:
            for _, _, headers, block in _record_heads(stream):
                if headers.get("warc-type") not in ("request", "response", "revisit"):
                    continue
                head, rest = _http_head(block)
                for name, value in _head_fields(head if head is not None else rest):
                    if name not in ("cookie", "set-cookie", "set-cookie2",
                                    "x-wabac-preset-cookie"):
                        continue
                    for given in _cookie_strings(name, value):
                        for form in {given.encode("iso-8859-1"),
                                     unquote(given).encode("utf-8", "replace")}:
                            if form in values or not _COOKIE_RUN.search(form):
                                continue
                            values.add(form)
                            size += len(form)
                            if len(values) > MOST_COOKIE_VALUES or size > COOKIE_VALUES_MOST:
                                raise TooMuch(
                                    f"{label}'s records carry more than "
                                    f"{MOST_COOKIE_VALUES} cookie values, or more than "
                                    f"{COOKIE_VALUES_MOST >> 20} MB of them, more than its "
                                    "copy is searched for")
                            for run in _COOKIE_RUN.finditer(form):
                                found.setdefault(run.group(), []).append(
                                    (form, run.start()))
    return found


def _searched_kind(kind):
    """Whether a response of this media type is text a site can repeat a
    cookie's value in: a page, a script, a style sheet, or data."""
    return (kind.startswith("text/") or "json" in kind or "javascript" in kind
            or "ecmascript" in kind or kind.endswith("xml")
            or kind == "application/x-www-form-urlencoded")


def _content_within(head, body, budget, url):
    """(content, why): a response's content, from its head and its body as
    the archive holds it, decoded within budget, held to TEXT_MOST; None
    and why ("large", or "unreadable" where it can't be decoded) where
    not."""
    _, http = _parsed_head(head)
    held, size = [], 0
    try:
        for piece in _decoded(http, [body] if body else [], budget, url, len(body)):
            size += len(piece)
            if size > TEXT_MOST:
                return None, "large"
            held.append(piece)
    except TooMuch:
        raise
    except (zlib.error, ValueError):
        return None, "unreadable"
    return b"".join(held), None


def _cookie_spans(content, values):
    """[(start, end)] of each cookie value found in content (values as
    _cookie_values gives them): where one of a value's runs is a run of
    letters and digits there whole, the value itself where it's there in
    full, else that run alone."""
    spans = []
    for match in _COOKIE_RUN.finditer(content):
        given = values.get(match.group())
        if not given:
            continue
        for value, at in given:
            start = match.start() - at
            if start >= 0 and content[start:start + len(value)] == value:
                spans.append((start, start + len(value)))
                break
        else:
            spans.append(match.span())
    return spans


def _digest_key(given):
    """A WARC digest as compared: its algorithm's name lowercased without
    hyphens or underscores, so that sha256 and sha-256 are one, as
    ArchiveWeb.page writes a response's and a revisit's; and its value
    decoded from hex or base32 where it's either, else as written. None
    where there's none."""
    algorithm, sep, value = (given or "").strip().partition(":")
    value = value.strip()
    if not sep or not value:
        return None
    algorithm = algorithm.strip().lower().replace("-", "").replace("_", "")
    for decode in (bytes.fromhex,
                   lambda v: base64.b32decode(v.upper() + "=" * (-len(v) % 8))):
        try:
            return ("digest", algorithm, decode(value))
        except ValueError:
            continue
    return ("digest", algorithm, value)


def _blanked(content, spans):
    """content with each span overwritten with x's, its length kept."""
    out = bytearray(content)
    for start, end in spans:
        out[start:end] = b"x" * (end - start)
    return bytes(out)


def cut_down(path, folder, blank=False):
    """Write into folder, as cut_name names it, a WARC holding what an
    unpacker reads of the web archive at path, a WARC or a WACZ, without
    what its recording browser's sign-ins can be in (KEPT_WARC_HEADERS'
    comment), and return what was written (a CutDown). A cookie's value
    found in a kept response's content is counted, and with blank
    overwritten (COOKIE_RUN_SHORTEST's comment). Read within the limits
    load_warc reads within: TooMuch past them, Unreadable where its
    records can't be read, and Unwritten where the copy can't be written."""
    label = os.path.basename(path)
    if os.path.getsize(path) > bags.MOST_BYTES:
        raise TooMuch(f"{label} holds more than {bags.MOST_BYTES >> 30} GB")
    cut, budget = CutDown(path, folder, blank), _Budget(label)
    try:
        pages = [page for page in _recorded_pages(path)
                 if not TOKEN_NAME.search(page) and page == _field(page)
                 and len(page) < LONGEST_LINE]
        date = _first_date(path)
        cut.sha256 = _sha256(path)
        cut.values = _cookie_values(path)
        info_id = b"<urn:uuid:%s>" % str(uuid.uuid5(
            uuid.NAMESPACE_URL, "textbookimprover:" + cut.sha256)).encode()
        try:
            fh = open(cut.path, "wb")
        except OSError as exc:
            raise _unwritten(cut, exc) from None
        # Closed by hand, not by with: what close writes of the buffer
        # can fail, and that failure is the copy's, said as Unwritten.
        try:
            out = _Out(fh, cut)
            _member(out, _warcinfo(cut, date, info_id, pages))
            for _, stream in _warc_streams(path, budget):
                with stream:
                    for version, lines, headers, block in _record_heads(stream):
                        _copy_record(cut, out, budget, info_id, version, lines, headers,
                                     block)
            out.flush()
        finally:
            try:
                fh.close()
            except OSError:
                pass
    except (TooMuch, Unwritten):
        raise
    except _Broken as exc:
        raise Unreadable(f"{label} can't be read as a web archive: {exc.args[0]}") from None
    except (ValueError, *bags.UNREAD_ZIP) as exc:
        raise _unreadable(label, exc) from None
    return cut


def _host(url):
    try:
        return urlsplit(url).hostname or "(no host)"
    except ValueError:
        return "(no host)"


def _copy_record(cut, out, budget, info_id, version, lines, headers, block):
    """Copy one record of the original to out, as cut_down says, or count
    it as left out."""
    kind = headers.get("warc-type")
    url = headers.get("warc-target-uri", "").strip("<>")
    if kind == "request":
        head, rest = _http_head(block)
        _count_held(cut.held, kind, url, head if head is not None else rest)
        cut.requests += 1
        return
    if kind not in ("response", "revisit"):
        cut.others += 1
        return
    budget.record()
    head, rest = _http_head(block)
    _count_held(cut.held, kind, url, head if head is not None else rest)
    if head is None or not head.startswith(b"HTTP/") or block.short \
            or not url.startswith(("http://", "https://")):
        cut.others += 1
        return
    fields = dict(_head_fields(head))
    if TOKEN_NAME.search(url) or TOKEN_NAME.search(fields.get("location", "")) \
            or TOKEN_NAME.search(headers.get("warc-refers-to-target-uri", "")):
        cut.tokens += 1
        return
    head, uncookied = _without_cookies(head)
    changed, payload = uncookied, None
    media = fields.get("content-type", "").split(";")[0].strip().lower()
    if kind == "revisit" and cut.blank:
        given = (cut.blanked.get(_digest_key(headers.get("warc-payload-digest")))
                 or cut.blanked.get(("id", headers.get("warc-refers-to"))))
        if given:
            # A revisit of a response whose content was blanked: its head
            # says what's written there now.
            payload, length = given
            head, changed = _identity_head(head, length), True
    token_kind = kind == "response" and ("json" in media
                                         or media == "application/x-www-form-urlencoded")
    searched = kind == "response" and bool(cut.values) and _searched_kind(media)
    whole = content = None
    if token_kind or searched:
        if block.length > (TOKEN_READ_MOST if token_kind else TEXT_MOST):
            if token_kind:
                # Too large to read for a token, and no page of a book.
                cut.others += 1
                return
            cut.unsearched += 1
        else:
            whole = rest + b"".join(block.pieces())
            if block.short:
                cut.others += 1
                return
            content, why = _content_within(head, whole, budget, url)
            if token_kind and why == "large":
                cut.others += 1
                return
            if token_kind and content is not None:
                if _parsed_head(head)[0] == 200:
                    _count_body(cut.held, url, media, content)
                if TOKEN_BODY.search(content):
                    cut.tokens += 1
                    return
            if searched and content is None:
                cut.unsearched += 1
    if searched and content is not None:
        spans = _cookie_spans(content, cut.values)
        if spans:
            cut.in_bodies += 1
            cut.body_hosts.add(_host(url))
            if cut.blank:
                whole = _blanked(content, spans)
                payload = b"sha256:" + hashlib.sha256(whole).hexdigest().encode()
                for key in (("id", headers.get("warc-record-id")),
                            _digest_key(headers.get("warc-payload-digest"))):
                    if key and key[-1]:
                        cut.blanked[key] = (payload, len(whole))
                head, changed = _identity_head(head, len(whole)), True
    pieces = ([head, whole] if whole is not None
              else itertools.chain((head, rest), block.pieces()))
    start = out.tell()
    if changed:
        spool, length, digest = _spooled(cut, pieces)
        if block.short:
            spool.close()
            cut.others += 1
            return
        _member(out, itertools.chain(
            [version], _kept_headers(lines, info_id, length, digest, payload), [b"\r\n"],
            _spool_pieces(spool), [b"\r\n\r\n"]))
        cut.uncookied += uncookied
    else:
        _member(out, itertools.chain([version], _kept_headers(lines, info_id), [b"\r\n"],
                                     pieces, [b"\r\n\r\n"]))
        if block.short:
            out.back_to(start)
            cut.others += 1
            return
    cut.kept += 1


# ---------------------------------------------------------------------------
# Google Apps Script

# A web app made with Google Apps Script is served from script.google.com
# as a wrapper: an empty frame that Google's script fills, in a sandbox on
# another host, with the author's page. The page itself is in the wrapper,
# as the userHtml of the JSON that the wrapper hands to goog.script.init
# as a JavaScript string. A browser's archive holds the wrapper, so the
# author's page is read from there, as Google's script reads it.
_APPS_SCRIPT_PATH = re.compile(r"^(?:/a/[^/]+)?/macros/s/[\w-]+/(?:exec|dev)$")
_APPS_SCRIPT_INIT = re.compile(r'goog\.script\.init\("((?:[^"\\]|\\.)*)"', re.S)
_JS_ESCAPE = re.compile(r"\\(x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]{1,6}\}|u[0-9a-fA-F]{4}"
                        r"|\r\n|.)", re.S)
_JSON_KEPT = {"\"": "\\\"", "\\": "\\\\", "/": "/", "b": "\\b", "f": "\\f",
              "n": "\\n", "r": "\\r", "t": "\\t"}


def _js_string(literal):
    """The value of a double-quoted JavaScript string's body, by way of a
    JSON string, so that a character written as two \\u escapes (a
    surrogate pair) comes out whole. ValueError if it can't be read."""
    import json

    def escape(match):
        e = match.group(1)
        if e[0] == "x":
            return "\\u00" + e[1:]
        if e.startswith("u{"):
            code = int(e[2:-1], 16)
            if code > 0x10FFFF:
                raise ValueError("a \\u{} escape past U+10FFFF")
            return json.dumps(chr(code))[1:-1]
        if e[0] == "u" and len(e) == 5:
            return "\\" + e
        if e in ("\n", "\r\n", "\r", "\u2028", "\u2029"):
            return ""                   # a line continuation
        if e in _JSON_KEPT:
            return _JSON_KEPT[e]
        if e == "v":
            return "\\u000b"
        if e == "0":
            return "\\u0000"
        return json.dumps(e)[1:-1]      # any other escaped character is itself
    return json.loads('"' + _JS_ESCAPE.sub(escape, literal) + '"', strict=False)


def apps_script_page(url, text):
    """The author's own HTML of a Google Apps Script web app's page: None
    where the page isn't one, and "" where it is but the HTML can't be
    read from it."""
    import json
    parts = urlsplit(url)
    if parts.hostname != "script.google.com" or \
            not _APPS_SCRIPT_PATH.match(parts.path):
        return None
    match = _APPS_SCRIPT_INIT.search(text)
    if not match:
        return None
    try:
        config = json.loads(_js_string(match.group(1)))
    except (ValueError, RecursionError):
        return ""
    page = config.get("userHtml") if isinstance(config, dict) else None
    if not isinstance(page, str) or not page.strip():
        return ""
    # Half of a surrogate pair, written alone, is no character, and would
    # stop the page being written as UTF-8.
    return re.sub("[\ud800-\udfff]", "\ufffd", page)


# ---------------------------------------------------------------------------
# EdTech Books
# ---------------------------------------------------------------------------
# EdTech Books (open.byu.edu, edtechbooks.org) draws every page by script:
# the one HTML page an archive holds is an empty shell, and the book is two
# kinds of JSON record the page fetches. /book/<name>/view has the book's
# title, subtitle, authors, abstract, and chapter_links, its chapters in
# order with a chapter_level each (a chapter nests under the nearest one
# before it at a lower level; "children" misses some); /chapter/<id>/view
# has a chapter's HTML in settings.text. So the pages are made from the
# records: one per chapter at its own address, and a cover whose contents
# list is the book's order, which order() then reads like any menu.

_EDTECH_BOOK = re.compile(r"^/book/([^/]+)/view/?$")
_EDTECH_CHAPTER = re.compile(r"^/chapter/(\d+)/view/?$")


def _edtech_record(url, body):
    """("book" or "chapter", url, entity) for an EdTech Books record;
    None for any other JSON."""
    path = urlsplit(url).path
    kind = ("book" if _EDTECH_BOOK.match(path) else
            "chapter" if _EDTECH_CHAPTER.match(path) else None)
    if not kind:
        return None
    import json
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return None
    entity = data.get("entity") if isinstance(data, dict) else None
    if not isinstance(entity, dict) or not isinstance(entity.get("settings"), dict):
        return None
    if kind == "book" and not isinstance(entity.get("chapter_links"), list):
        return None
    return kind, url, entity


class _Found:
    """What video() reads of a match: the opening tag, and the whole."""
    def __init__(self, tag):
        self.tag = tag

    def group(self, n):
        return self.tag if n == 1 else None


_WORD = re.compile(r"\w")


def _each_element(text, opening, holding, closing, made):
    """Each element whose opening tag begins `opening` (a whole name), holds
    `holding`, and is closed by the first `closing` after it, replaced by
    made(opening tag, what's inside), as re.sub with
    `opening\\b[^>]*holding[^>]*>(.*?)closing` would, but in one pass: that
    pattern scans to a stranger's page's end from every opening it meets
    where no '>' or no closing follows, the square of the page's length.
    The next '>', the next `holding`, and the next `closing` are each
    found once and kept until passed."""
    out, at, start = [], 0, 0
    gt = hold = close = -2
    while True:
        i = text.find(opening, start)
        if i == -1:
            break
        after = i + len(opening)
        start = i + 1
        if after < len(text) and _WORD.match(text, after):
            continue                            # <divx, <h66: another name
        if gt < after:
            gt = text.find(">", after)
        if gt == -1:
            break                               # no tag closes here or after
        if holding:
            if hold < after:
                hold = text.find(holding, after)
            if hold == -1:
                break
            if hold >= gt:
                continue                        # not in this tag
        if close <= gt:
            close = text.find(closing, gt + 1)
        if close == -1:
            break                               # nothing closes here or after
        out.append(text[at:i])
        new = made(text[i:gt + 1], text[gt + 1:close])
        out.append(text[i:close + len(closing)] if new is None else new)
        at = start = close + len(closing)
    out.append(text[at:])
    return "".join(out)


def _without_tags(text):
    """Each <...> a space, as re.sub(r"<[^>]+>", " ", text), in one pass:
    that pattern scans to the end from every '<' with no '>' after it."""
    out, at, gt = [], 0, -2
    while True:
        lt = text.find("<", at)
        if lt == -1 or lt + 1 >= len(text):
            break
        if text[lt + 1] == ">":                 # <> isn't one
            out.append(text[at:lt + 1])
            at = lt + 1
            continue
        if gt <= lt:
            gt = text.find(">", lt + 1)
        if gt == -1:
            break
        out.append(text[at:lt] + " ")
        at = gt + 1
    out.append(text[at:])
    return "".join(out)


def _first_heading(value):
    """What's inside the first h1, h2, or h3, as
    re.search(r"<h[1-3][^>]*>(.*?)</h[1-3]>", value, re.S) finds it, in one
    pass; None where there's none. Only the first opening can match: a
    later one has no '>' or no closing after it if the first hasn't."""
    m = re.search(r"<h[1-3]", value)
    if not m:
        return None
    gt = value.find(">", m.end())
    if gt == -1:
        return None
    close = re.compile(r"</h[1-3]>").search(value, gt + 1)
    return value[gt + 1:close.start()] if close else None


def _edtech_markup(text):
    """A chapter's HTML as the site shows it, not as it's stored.

    A video is a placeholder the page's script fills in,
    <div data-template="youtube" data-youtube-id="...">, and becomes the
    player's frame. An h6 is the site's label style ("Story", "Agenda",
    "Further Reading", and many left empty), not a heading, and becomes a
    paragraph classed label. And a chapter's headings start below the
    page's title: when the highest is below h2, they move up to it."""
    def video(match):
        found = re.search(r'data-youtube-id="([\w-]+)"', match.group(1))
        if not found:
            return match.group(0)
        return ('<iframe src="https://www.youtube.com/embed/%s" '
                'title="YouTube video" allowfullscreen></iframe>' % found.group(1))
    text = _each_element(text, "<div", 'data-template="youtube"', "</div>",
                         lambda tag, inner: video(_Found(tag)))
    text = _each_element(text, "<h6", "", "</h6>",
                         lambda tag, inner: '<p class="label">' + inner + "</p>")
    levels = [int(n) for n in re.findall(r"<h([1-5])\b", text)]
    if levels and min(levels) > 2:
        shift = min(levels) - 2
        text = re.sub(r"(</?h)([1-5])\b",
                      lambda m: m.group(1) + str(int(m.group(2)) - shift), text)
    return text


def _edtech_pages(site, records):
    """The book's pages, made from its records, in place of the shell and
    its templates. Nothing happens without a book record."""
    import html as html_module
    esc = html_module.escape
    books = [(u, e) for kind, u, e in records if kind == "book"]
    if not books:
        return False
    book_url, book = books[0]
    chapters = {str(e.get("id")): e for kind, u, e in records if kind == "chapter"}
    parts = urlsplit(book_url)
    root = "%s://%s/%s" % (parts.scheme, parts.netloc, book.get("short_name", ""))
    cover_url = root + "/"                  # a directory: its page is index

    tree, stack, deep = [], [], 0
    for link in book["chapter_links"]:
        if not isinstance(link, dict):
            continue
        node = {"link": link, "children": []}
        try:
            level = int(link.get("chapter_level") or 0)
        except (TypeError, ValueError):
            level = 0
        while stack and stack[-1][0] >= level:
            stack.pop()
        # No deeper than the contents an unpacker writes: the pages below
        # call themselves at each level, and a stranger's levels can climb
        # without end. A deeper chapter is kept at that depth.
        if len(stack) >= unpacking.CONTENTS_DEPTH:
            del stack[unpacking.CONTENTS_DEPTH - 1:]
            deep += 1
        (stack[-1][1]["children"] if stack else tree).append(node)
        stack.append((level, node))
    if deep:
        site.notes.append(("book", "contents-too-deep",
                           "%d chapter(s) nest more than %d levels deep; each is kept at "
                           "the %dth, after the chapter above it"
                           % (deep, unpacking.CONTENTS_DEPTH, unpacking.CONTENTS_DEPTH)))

    def address(link):
        return root + "/" + str(link.get("short_name") or link.get("id"))

    def title_of(link):
        record = chapters.get(str(link.get("id")), {})
        return " ".join(str(link.get("title") or record.get("title") or "").split())

    def listing(nodes):
        items = []
        for node in nodes:
            inner = listing(node["children"]) if node["children"] else ""
            items.append('<li><a href="%s">%s</a>%s</li>'
                         % (esc(address(node["link"])), esc(title_of(node["link"])), inner))
        return "<ul>" + "".join(items) + "</ul>"

    def document(title, body, head=""):
        return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
                "<title>%s</title>%s</head><body><main>%s</main></body></html>"
                % (esc(title), head, body))

    made = {}
    def make(nodes):
        for node in nodes:
            link = node["link"]
            record = chapters.get(str(link.get("id")))
            title = title_of(link)
            if record is None:
                site.notes.append((address(link), "chapter-not-captured", title))
            else:
                text = _edtech_markup(str(record.get("settings", {}).get("text") or ""))
                if not re.sub(r"<[^>]+>|\s|&nbsp;", "", text):
                    # A section with no text of its own: a list of what's in
                    # it, as the site shows.
                    text = listing(node["children"]) if node["children"] else ""
                if text:
                    page = Page(address(link), document(
                        title, "<h1>%s</h1>%s" % (esc(title), text)))
                    made[page.url] = page
                else:
                    site.notes.append((address(link), "chapter-empty", title))
            make(node["children"])
    make(tree)

    title = " ".join(str(book.get("title") or "").split())
    authors = [str(a.get("name")).strip() for a in book.get("authorships") or []
               if isinstance(a, dict) and a.get("name")]
    head = '<meta property="og:title" content="%s">' % esc(title)
    head += "".join('<meta name="author" content="%s">' % esc(a) for a in authors)
    body = "<h1>%s</h1>" % esc(title)
    if book.get("subtitle"):
        body += '<p class="subtitle">%s</p>' % esc(" ".join(str(book["subtitle"]).split()))
    if authors:
        body += "<p>By %s</p>" % esc(", ".join(authors))
    cover = book.get("cover_image_lg")
    if cover:
        found = [u for u in site.by_url if u.endswith("/" + str(cover))]
        if found:
            body += '<img src="%s" alt="">' % esc(found[0])
    abstract = str(book.get("abstract") or "").strip()
    if abstract:
        body += abstract if abstract.startswith("<") else "<p>%s</p>" % esc(" ".join(abstract.split()))
    # The cover heads its own contents, so the book's order starts with it.
    body += '<nav><h2>Contents</h2><ul><li><a href="%s">%s</a></li></ul>%s</nav>' % (
        esc(cover_url), esc(title), listing(tree))
    cover_page = Page(cover_url, document(title, body, head))

    # The shell and the templates it fetched (/ui/.../*.html) are no pages.
    site.pages.clear()
    site.pages[cover_page.url] = cover_page
    site.pages.update(made)
    site.kind = "WARC (EdTech Books)"
    return True


def _recorded_pages(path):
    """The pages a WACZ says were recorded, in order, or the pages a
    WARC's first record names as recorded: a warcinfo record's
    recorded-page fields, as the copy cut_down makes of a WACZ has them."""
    if not zipfile.is_zipfile(path):
        return _warcinfo_pages(path)
    import json
    with zipfile.ZipFile(path) as archive:
        if "pages/pages.jsonl" not in archive.namelist():
            return []
        urls = []
        for line in bags.read_member(archive, "pages/pages.jsonl").decode(
                "utf-8", "replace").splitlines():
            try:
                entry = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if isinstance(entry, dict) and isinstance(entry.get("url"), str):
                urls.append(entry["url"])
        return [url for url in urls if url]


def _html_in_json(body):
    """A page of HTML delivered as JSON, as a site that draws its pages
    by script fetches them (OER Commons: {"template": "<div ...>"}), as
    a document with its first heading for a title; None for any other
    JSON."""
    import json
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    for key in ("template", "html", "content"):
        value = data.get(key)
        if isinstance(value, str) and value.lstrip().startswith("<"):
            heading = _first_heading(value)
            title = " ".join(_without_tags(heading).split()) \
                if heading is not None else ""
            return ("<!DOCTYPE html><html><head><title>" + title +
                    "</title></head><body>" + value + "</body></html>")
    return None


def follow(site, url):
    """A URL after any redirects the archive recorded."""
    seen = set()
    while url in site.redirects and url not in seen:
        seen.add(url)
        url = site.redirects[url]
    return url


def is_warc(path):
    """Whether a file holds WARC records, by its first bytes rather than
    its name: an upload or a download may have renamed it
    (cs168_warc.gz), and a WACZ is a zip of them."""
    if not os.path.isfile(path):
        return False
    if zipfile.is_zipfile(path):
        try:
            with zipfile.ZipFile(path) as archive:
                return any(name.startswith("archive/") and ".warc" in name
                           for name in archive.namelist())
        except bags.UNREAD_ZIP:     # bags.zip_unread says why
            return False
    with open(path, "rb") as fh:
        head = fh.read(2)
    try:
        if head == b"\x1f\x8b":
            with gzip.open(path) as fh:
                return fh.read(5) == b"WARC/"
        with open(path, "rb") as fh:
            return fh.read(5) == b"WARC/"
    except OSError:
        return False


def load(inputs, spool=None):
    """A directory of saves, a directory of .mhtml, .mhtml files, or WARC
    and WACZ files, whatever they are called; a web archive's resources
    written to spool as they're read (load_warc)."""
    if all(is_warc(p) for p in inputs):
        return load_warc(inputs, spool)
    if len(inputs) == 1 and os.path.isdir(inputs[0]):
        mhtml = glob.glob(os.path.join(inputs[0], "*.mhtml")) + \
            glob.glob(os.path.join(inputs[0], "*.mht"))
        if mhtml:
            return load_mhtml(mhtml)
        return load_saved(inputs[0])
    return load_mhtml(inputs)


# ---------------------------------------------------------------- naming

def page_names(site, leaf=False):
    """A file name for each page: its URL's path below what every page
    shares, made safe for a link and flat, since convert.py reads the
    sources of one directory. With leaf, the path's last part alone, for
    a site whose addresses spell out every level (LibreTexts'
    .../14%3A_Applications/14.04%3A_Quantitative_Applications, which is
    14.04-Quantitative_Applications: a colon and the underscores beside
    it one hyphen)."""
    from names import safe_stem
    if leaf:
        taken = set()
        for url, page in site.pages.items():
            last = unquote(posixpath.basename(urlsplit(url).path.rstrip("/")))
            stem = safe_stem(re.sub(r"_*:_*", "-", last)) or "page"
            base, n = stem, 2
            while stem in taken:
                stem, n = f"{base}-{n}", n + 1
            taken.add(stem)
            page.name = stem
        paths = [posixpath.dirname(urlsplit(u).path) or "/" for u in site.pages]
        site.root = posixpath.commonpath(paths) if paths else "/"
        return
    paths = [urlsplit(u).path for u in site.pages]
    dirs = [posixpath.dirname(p) or "/" for p in paths]
    common = posixpath.commonpath(dirs) if dirs else "/"
    # A landing page above the book (a site root offering editions) would
    # make every name carry the edition's directory; the directory most
    # pages share is the book's, when nearly all of them share it.
    if dirs:
        top = max(set(dirs), key=dirs.count)
        if dirs.count(top) >= 0.8 * len(dirs):
            common = top
    site.root = common
    one_path = len({urlsplit(u).path for u in site.pages}) == 1
    # The page with no query, among pages numbered by one (?section=1,
    # ?section=2), is the one a menu calls ?section=0: named so.
    numbered = {m.group(1) for u in site.pages for m in
                [re.fullmatch(r"(\w+)=\d+", urlsplit(u).query)] if m}
    zero = numbered.pop() + "=0" if one_path and len(numbered) == 1 else ""
    taken, numbers = set(), {}
    for url, page in site.pages.items():
        path = urlsplit(url).path
        rest = posixpath.relpath(path, common) if (
            path + "/").startswith(common.rstrip("/") + "/") \
            else path.lstrip("/")
        stem = re.sub(r"\.x?html?$", "", rest).replace("/", "-")
        # Pages told apart by their query take it into their names; when
        # every page has one path, the query alone names them.
        query = urlsplit(url).query or zero
        if query:
            stem = query if one_path else stem + "-" + query
        stem = safe_stem(stem) or "page"
        stem, changed = plain_name(stem, ".html", "")
        if changed:
            site.notes.append((url[:200], "name-changed", changed + f": {stem}.html"))
        page.name = told_apart(stem, taken, numbers)


def plain_name(stem, extension, tail):
    """(a stem to write a file under, what was changed or ""): stem with
    no dot at its start, as no unpacker writes a name beginning with one
    (a program run in the folder may take it for its own settings), and
    cut, with tail put after it, where it's too long for a file's name
    (names.cut_stem)."""
    changed = ""
    plain = stem.lstrip(".")
    if plain != stem:
        changed = "written without the dot its name began with"
        stem = plain or "file"
    cut = cut_stem(stem, extension, tail)
    if cut != stem:
        stem = cut
        changed = (changed + ", and " if changed else "") + "its name cut to a length a file can have"
    return stem, changed


def resource_names(site, used):
    """A file under assets/ for each resource a page uses: its own name,
    unless two different files share it, or it's one a coding assistant
    reads (bags.instruction_file)."""
    import filekinds
    from names import safe_stem
    from epubsource import sniff
    extensions = {"image/png": ".png", "image/jpeg": ".jpg",
                  "image/gif": ".gif", "image/webp": ".webp",
                  "image/svg+xml": ".svg"}
    names, taken = {}, {}
    for key in sorted(used):
        name = site.resources[key][1]
        stem, ext = os.path.splitext(name)
        # Bytes that came by a redirect to a name with no extension (an
        # image of LibreTexts' at .../files/187981/Figure12.72.png, served
        # from files.mtstatic.com/site_4334/187981/0/webview?...) take
        # the name the page asked for them by.
        asked = site.asked.get(key, "")
        if not ext and os.path.splitext(asked)[1]:
            name = asked
            stem, ext = os.path.splitext(name)
        # An image served under another format's name (a JPEG as .png)
        # takes the name its bytes have; a reading system trusts the
        # extension, and epubcheck says so. One with no extension at all
        # takes its bytes' extension too.
        right = extensions.get(sniff(site.resource_head(key, filekinds.HEAD)) or "")
        if right and ext.lower() in extensions.values() and \
                ext.lower() not in (right, ".jpeg" if right == ".jpg" else ""):
            site.notes.append((name, "extension-corrected",
                               f"the file is {right[1:].upper()}; written "
                               f"as {stem}{right}"))
            ext = right
        elif right and not ext:
            ext = right
        if len(ext.encode("utf-8")) > 20:
            stem, ext = stem + ext, ""    # no extension is that long
        stem, changed = plain_name(safe_stem(stem) or "file", ext, key[5:13])
        if changed:
            site.notes.append((name[:80], "name-changed", changed + f": {stem}{ext.lower()}"))
        candidate = stem + ext.lower()
        # A name a coding assistant takes a file for its instructions by
        # (CLAUDE.md) is given as two different files' names would be: an
        # address's last name in a web archive or an MHTML is a stranger's.
        if bags.instruction_file(candidate):
            candidate = f"{stem}-{key[5:13]}{ext.lower()}"
            site.notes.append((name[:80], "name-changed",
                               "written under another name, since a coding assistant takes "
                               f"one of its own for its instructions: {candidate}"))
        elif candidate in taken and taken[candidate] != key:
            candidate = f"{stem}-{key[5:13]}{ext.lower()}"
        taken[candidate] = key
        names[key] = "assets/" + candidate
    return names


# ----------------------------------------------------------------- order

def _href(element):
    return element.get("href")


USES_MATHJAX = re.compile(r"mathjax|math/tex", re.I)
TEX = re.compile(r"\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
NO_MATH_IN = ("pre", "code", "script", "style", "textarea", "kbd", "samp")


# What a break MathJax reads into a string is in it (includeHtmlTags'
# default).
BREAKS = {"br": "\n", "wbr": "", "#comment": ""}
TEX_OPENING = re.compile(r"\\[(\[]")


def _tex_matches(text):
    """TEX.finditer(text)'s matches, each delimiter tried only where one of
    its kind closes after it: the pattern read on from each \\( or \\[ to
    the text's end where none closed it, the square of a stranger's run."""
    last = {"(": text.rfind("\\)"), "[": text.rfind("\\]")}
    found, after = [], 0
    for opening in TEX_OPENING.finditer(text):
        start = opening.start()
        if start < after or last[text[start + 1]] < start + 3:
            continue
        match = TEX.match(text, start)
        if match:
            found.append(match)
            after = match.end()
    return found


def _tex_parts(text):
    """[(literal, tex, display)]: the text split at MathJax's delimiters."""
    parts, last = [], 0
    for m in _tex_matches(text):
        parts.append((text[last:m.start()], m.group(1) or m.group(2),
                      m.group(1) is None))
        last = m.end()
    if parts:
        parts.append((text[last:], None, False))
    return parts


def _break_name(child):
    return hp.local(child.tag) if isinstance(child.tag, str) else "#comment"


def _join_breaks(element):
    """A <br>, <wbr>, or comment inside a formula, joined into the text
    around it, a <br> as a newline. MathJax reads the text on either side
    of one as one string (FindTeX, with includeHtmlTags' default), so a
    formula may span it: on LibreTexts, an editor's line break after a
    long reaction's \\\\, \\( A \\rightleftharpoons \\\\<br>B \\). Each
    such string, the text and the breaks up to the next other element,
    is read once, as MathJax reads it, and a break joined where a formula
    in it holds it: read again up to each break, as the text so far, a
    stranger's thousands of breaks in one cost their square."""
    children = list(element)
    owner, at, taken = None, 0, set()
    while at <= len(children):
        end = at
        while end < len(children) and _break_name(children[end]) in BREAKS:
            end += 1
        if end > at:
            taken.update(_join_run(element, owner, children[at:end]))
        if end < len(children):
            owner = children[end]
        at = end + 1
    if taken:
        element[:] = [child for child in children if id(child) not in taken]


def _join_run(element, owner, breaks):
    """Join each of breaks, which follow owner (the element's own text
    where None), that a formula holds into the text before it; returns
    the ids of those joined, for _join_breaks to take out."""
    base = (element.text if owner is None else owner.tail) or ""
    pieces, places, size = [], [], len(base)
    for child in breaks:
        piece = BREAKS[_break_name(child)] + (child.tail or "")
        places.append(size)
        pieces.append(piece)
        size += len(piece)
    formulas = _tex_matches(base + "".join(pieces))
    taken, holder, kept, k = [], owner, [base], 0

    def keep():
        if len(kept) > 1:
            if holder is None:
                element.text = "".join(kept)
            else:
                holder.tail = "".join(kept)
    for child, place, piece in zip(breaks, places, pieces):
        while k < len(formulas) and formulas[k].end() <= place:
            k += 1
        if k < len(formulas) and formulas[k].start() < place:
            kept.append(piece)
            taken.append(id(child))
            continue
        keep()
        holder, kept = child, [child.tail or ""]
    keep()
    return taken


def mathjax_math(content):
    """MathJax's delimiters, as the page's own HTML carries them before
    any script has run, written as the <script type="math/tex"> Pandoc's
    HTML reader takes for math. A browser's save has the rendering and
    not the TeX; an archive of the site has the TeX, which is the whole
    reason to prefer one.

    Only text is looked at, and never inside code: \\( is a character
    pair a programming book may print, and Pandoc's own
    tex_math_single_backslash extension would read it as math there too
    (measured). A line break inside a formula is joined into it, as
    MathJax reads it (_join_breaks). Returns how many formulas were
    found."""
    found = 0

    def script(tex, display):
        el = content.makeelement(
            "script", {"type": "math/tex; mode=display" if display
                       else "math/tex"})
        # A blank line, which MathJax reads as a space and LaTeX as the
        # end of a paragraph, stopping it inside a formula ("Missing $
        # inserted"): one line end. A page's HTML may hold one, laid out
        # across lines, and a formula joined across a <br> did.
        el.text = re.sub(r"\n[ \t]*(?:\n[ \t]*)+", "\n", tex)
        return el

    def walk(element):
        nonlocal found
        if hp.local(element.tag) in NO_MATH_IN:
            return
        for child in list(element):
            walk(child)
        _join_breaks(element)
        # Each part holds the text before a formula, so that text is the
        # tail of whatever was inserted for the formula before it.
        def append(parts, into):
            nonlocal found
            for index, (literal, tex, display) in enumerate(parts):
                if index and into:
                    into[-1].tail = literal
                if tex is not None:
                    into.append(script(tex, display))
                    found += 1

        children = []
        parts = _tex_parts(element.text or "")
        if parts:
            element.text = parts[0][0]
            append(parts, children)
        for child in list(element):
            children.append(child)
            parts = _tex_parts(child.tail or "")
            if parts:
                child.tail = parts[0][0]
                append(parts, children)
        if children:
            element[:] = children
    walk(content)
    return found


def order(site, titles=None):
    """The book's order from its own menus, as (depth, title, url) for
    each page the menu names, and a note on where it came from.

    Every element holding links to at least three pages is a candidate,
    on every page. What separates a table of contents from an index,
    which may reach every page too, isn't how often it links a page: a
    detailed contents links a chapter once and each of its sections
    again. It's that a contents keeps a page's links together (the
    chapter, then its sections) and an index scatters them through the
    alphabet. So the links, read in order with repeats of the same page
    collapsed, must come to not much more than one run per page. Among
    the candidates left, the one reaching most pages wins; a tie goes to
    the smaller element."""
    best = None
    seen = {}
    containers = ("nav", "ul", "ol", "div", "table", "aside", "section",
                  "header", "main", "body", "dl")
    for url, page in site.pages.items():
        for element in page.root.iter():
            if hp.local(element.tag) not in containers:
                continue
            links, sequence = [], []
            for a in element.iter():
                if hp.local(a.tag) != "a" or not _href(a):
                    continue
                target = page_key(site, urljoin(url, _href(a)))
                if target:
                    links.append(target)
                    if target not in sequence:
                        sequence.append(target)
            if len(sequence) < 3:
                continue
            runs = sum(1 for i, t in enumerate(links)
                       if i == 0 or links[i - 1] != t)
            if runs > 1.25 * len(sequence) + 1:
                continue
            key = tuple(sequence)
            seen[key] = seen.get(key, 0) + 1
            size = sum(1 for _ in element.iter())
            rank = (len(sequence), size)
            if best is None or rank[0] > best[0][0] or \
                    (rank[0] == best[0][0] and rank[1] < best[0][1]):
                best = (rank, element, url)
    if best is None:
        return [], "no menu reaching three pages; pages are in file order"
    (reach, _), container, where = best
    entries, placed = [], set()
    parent_of = hp.parents(container)
    for a in container.iter():
        if hp.local(a.tag) != "a" or not _href(a):
            continue
        target = page_key(site, urljoin(where, _href(a)))
        if target is None or target in placed:
            continue
        placed.add(target)
        depth, node = 0, parent_of.get(a)
        while node is not None and node is not container:
            if hp.local(node.tag) in ("ul", "ol"):
                depth += 1
            node = parent_of.get(node)
        title = hp.text_of(a)
        if not re.search(r"\w", title) or \
                title.strip("←→«»<> ").lower() in NAVIGATION_WORDS:
            title = (titles or {}).get(target) or title
            # An icon (🔗, a heading's anchor) or a word that says where
            # the link goes rather than what's there: the page's own title.
            title = next((hp.text_of(e) for e in
                          site.pages[target].root.iter()
                          if hp.local(e.tag) == "title"), title)
        entries.append([depth, title, target])
    if entries and len({e[0] for e in entries}) == 1:
        # One level of list, or none: read depth from numbering, "5.2 …",
        # with a part numbered in roman numerals above the chapters.
        roman = re.compile(r"^[IVXLC]+\s")
        parts = any(roman.match(e[1]) for e in entries)
        for entry in entries:
            m = re.match(r"^(\d+(?:\.\d+)*)\.?\s", entry[1])
            entry[0] = (m.group(1).count(".") + parts) if m else 0
    else:
        low = min(e[0] for e in entries)
        for entry in entries:
            entry[0] -= low
        # A site's name, linking home, above a menu that is otherwise one
        # level deeper: the home page is the menu's first entry, not the
        # parent of everything.
        if entries[0][0] == 0 and all(e[0] > 0 for e in entries[1:]):
            entries[0][0] = min(e[0] for e in entries[1:])
            low = min(e[0] for e in entries)
            for entry in entries:
                entry[0] -= low
    note = (f"from a {hp.local(container.tag)} on "
            f"{site.pages[where].name}.html reaching {reach} of "
            f"{len(site.pages)} pages")
    return [tuple(e) for e in entries], note


# ------------------------------------------------------------ rewriting

def rewrite(site, page, keep_hosts, resource_key_names, used, missing):
    """Point every reference in the page at what we hold."""
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(page.url))
    base_dir = os.path.dirname(page.path) if page.path else ""
    for element in page.root.iter():
        if not isinstance(element.tag, str):
            continue
        for attribute in REFERENCE_ATTRIBUTES:
            value = element.get(attribute)
            tag = hp.local(element.tag)
            if value and (tag, attribute.rsplit("}", 1)[-1]) in PICTURE_ATTRIBUTES \
                    and value.lstrip()[:5].lower() == "data:":
                new = data_picture(site, page, value, used)
                if new:
                    element.set(attribute, new)
                continue
            if not value or value.startswith(("#", "data:", "mailto:",
                                              "javascript:", "tel:")):
                continue
            if tag in FRAME_TAGS and attribute in ("src", "data"):
                # A frame shows something that lives elsewhere (a video's
                # player) and stays pointed there, even when the archive
                # recorded what it showed; it's never reported missing.
                absolute = urljoin(page.url, value)
                if absolute != value and not value.startswith("//"):
                    element.set(attribute, absolute)
                continue
            is_link = tag not in RESOURCE_TAGS or (
                tag == "link" and "stylesheet" not in (element.get("rel")
                                                       or "")
                and "icon" not in (element.get("rel") or ""))
            new = localize(site, page, value, origin, base_dir, keep_hosts,
                           used, missing, is_link)
            if new is not None:
                element.set(attribute, new)
        srcset = element.get("srcset")
        if srcset:
            parts = []
            # A data: address may hold a comma (data:image/png;base64,...),
            # so a candidate is read up to the first comma after a space
            # or after the address itself.
            for candidate in _srcset_candidates(srcset):
                bits = [b for b in re.split(r"[ \t\n\r\f]+", candidate) if b]
                if not bits:
                    continue
                if bits[0][:5].lower() == "data:":
                    new = data_picture(site, page, bits[0], used)
                else:
                    new = localize(site, page, bits[0], origin, base_dir,
                                   keep_hosts, used, missing, False)
                parts.append(" ".join([new or bits[0]] + bits[1:]))
            element.set("srcset", ", ".join(parts))


# Where a picture is a picture: an attribute whose data: address a browser
# shows as one, which is written out to assets/ like any other picture.
# An LMS may not show one left in the page: Brightspace rewrites a data:
# address as a path in the course (data_image/...?ou=...), and the
# picture doesn't show (measured, 2026-12-04; notes/LMS-NOTES.md).
PICTURE_ATTRIBUTES = {("img", "src"), ("input", "src"), ("video", "poster"),
                      ("image", "href"), ("image", "xlink:href")}
DATA_PICTURE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg",
                      "image/jpg": ".jpg", "image/gif": ".gif",
                      "image/webp": ".webp", "image/svg+xml": ".svg"}
DATA_ADDRESS = re.compile(r"data:([\w.+/-]*)((?:;[^;,]*)*),(.*)\Z", re.I | re.S)


# White space in a srcset, as HTML reads one: ASCII's alone, so a no-break
# space is part of an address.
SRCSET_SPACE = " \t\n\r\f"


def _srcset_candidates(srcset):
    """A srcset's candidates: an address, then its descriptors, up to a
    comma. An address ends at white space (SRCSET_SPACE), so a data:
    address's own comma doesn't end it."""
    out, rest = [], srcset
    while True:
        rest = rest.lstrip(SRCSET_SPACE + ",")
        if not rest:
            break
        address = re.match(r"[^ \t\n\r\f]+", rest).group(0)
        rest = rest[len(address):]
        if address.endswith(",") and address[:5].lower() != "data:":
            out.append(address[:-1])
            continue
        descriptors, _, rest = rest.partition(",")
        out.append(address + descriptors)
    return out


def data_picture(site, page, value, used):
    """The placeholder for a picture given as a data: address, its bytes
    now a resource written to assets/ with the others; None, with a note,
    where it isn't a picture this writes out or can't be read."""
    m = DATA_ADDRESS.match(value.strip())
    if not m:
        return None
    kind = m.group(1).lower() or "text/plain"
    extension = DATA_PICTURE_TYPES.get(kind)
    where = page.name + ".html"
    if not extension:
        site.notes.append((where, "data-picture-left",
                           f"a data: address of type {kind} where a picture "
                           "goes, left as it is"))
        return None
    try:
        if m.group(2).lower().split(";")[-1] == "base64":
            data = base64.b64decode(re.sub(r"\s+", "", m.group(3)),
                                    validate=True)
        else:
            data = unquote_to_bytes(m.group(3))
    except (ValueError, binascii.Error):
        data = b""
    if not data:
        site.notes.append((where, "data-picture-unread",
                           f"a {kind} picture given as a data: address that "
                           "couldn't be read, left as it is"))
        return None
    count = site.data_pictures.get(page.name, 0) + 1
    site.data_pictures[page.name] = count
    key = site.add_resource(data, f"{page.name}-picture-{count}{extension}")
    used.add(key)
    return PLACEHOLDER + key


def localize(site, page, value, origin, base_dir, keep_hosts, used, missing,
             is_link):
    """The reference to use for value, or None to leave it. What can't be
    held is recorded in missing as (page, kind, url): a link to a page of
    the book's own site that wasn't saved, or a resource (an image, a
    stylesheet, a script) on any host but a listed third party."""
    plain, fragment = urldefrag(value)
    # A browser's local copy, named relative to the saved file.
    local = unquote(plain).lstrip("./") if plain.startswith("./") or \
        not re.match(r"^[a-z][a-z0-9+.-]*:|^//|^/", plain, re.I) else None
    if local is not None and page.local:
        for candidate in (unquote(plain)[2:] if plain.startswith("./")
                          else unquote(plain), local):
            key = page.local.get(candidate)
            if key:
                used.add(key)
                return PLACEHOLDER + key
    absolute = urljoin(page.url, value)
    target, fragment = urldefrag(absolute)
    asked = target
    # A redirect may have been recorded for the URL as written or for its
    # canonical form (a directory, before index.html was added).
    target = follow(site, target)
    absolute = target + ("#" + fragment if fragment else "")
    key = page_key(site, absolute) or page_key(
        site, follow(site, canonical(absolute)))
    target_page = site.pages.get(key) if key else None
    if target_page is not None:
        return target_page.name + ".html" + ("#" + fragment_href(fragment)
                                             if fragment else "")
    key = site.by_url.get(resource_address(target))
    if key:
        used.add(key)
        if asked != target:
            site.asked.setdefault(key, unquote(posixpath.basename(
                urlsplit(asked).path)))
        return PLACEHOLDER + key + ("#" + fragment if fragment else "")
    host = urlsplit(target).netloc
    if is_link:
        if absolute.startswith(origin + "/") and re.search(
                r"(/|\.x?html?)$", urlsplit(target).path):
            missing.append((page.name + ".html", "page-not-saved", target))
    elif host and host not in keep_hosts:
        missing.append((page.name + ".html", "resource-not-held", target))
    return absolute if absolute != value and urlsplit(value).scheme == "" \
        and not value.startswith("//") else None


PLACEHOLDER = "oer-resource:"


def fragment_id(fragment):
    """An id, from a fragment or a name, in the one form both sides use.
    Scribble writes <a name="(part._x)"> and links to #%28part._x%29: a
    browser decodes the fragment before looking, epubcheck and our own
    check don't. And a name may hold a space ("section 5.2"), which an
    id can't. So: decoded, whitespace made underscores, and in a link
    only what a URL can't hold is encoded again."""
    return re.sub(r"\s+", "_", unquote(fragment).strip())


def fragment_href(fragment):
    return quote(fragment_id(fragment), safe="!$&'()*+,;=:@/?-._~")


def finish_references(markup, names):
    """Replace each placeholder with the resource's file."""
    return re.sub(re.escape(PLACEHOLDER) + r"(sha1:[0-9a-f]{40})",
                  lambda m: names.get(m.group(1), m.group(0)), markup)

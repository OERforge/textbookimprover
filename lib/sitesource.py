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

import base64
import binascii
import email
import glob
import gzip
import hashlib
import io
import zlib
import zipfile
import os
import posixpath
import re
from email import policy
from urllib.parse import (quote, unquote, unquote_to_bytes, urldefrag, urljoin,
                          urlsplit)

import bags
import htmlparse as hp
import unpacking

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


class Site:
    """Pages by canonical URL; resources by key (a URL, or a content hash
    for a browser's local copy), each (bytes, suggested file name)."""

    def __init__(self):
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

    def add_resource(self, data, name, url=None):
        key = "sha1:" + hashlib.sha1(data).hexdigest()
        self.resources.setdefault(key, (data, name))
        if url:
            self.by_url[resource_address(url)] = key
        return key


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


def load_saved(directory):
    """A browser's "complete" saves: X.html beside X_files/."""
    site = Site()
    site.kind = "browser save"
    for path in sorted(glob.glob(os.path.join(directory, "*.htm*"))):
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
        if os.path.isdir(files):
            for resource in sorted(glob.glob(os.path.join(files, "**", "*"),
                                             recursive=True)):
                if not os.path.isfile(resource):
                    continue
                relative = os.path.relpath(resource, directory).replace(
                    os.sep, "/")
                with open(resource, "rb") as fh:
                    data = fh.read()
                name = os.path.basename(resource)
                if name.endswith(".download"):     # Chrome's name for a script
                    name = name[:-len(".download")]
                page.local[relative] = site.add_resource(data, name)
        if page.url in site.pages:
            site.notes.append((os.path.basename(path), "duplicate-page",
                               f"saved twice as {page.url}; the first is used"))
            continue
        site.pages[page.url] = page
    return site


def load_mhtml(paths):
    """One .mhtml per page, as Chrome writes it."""
    site = Site()
    site.kind = "MHTML"
    for path in sorted(paths):
        with open(path, "rb") as fh:
            message = email.message_from_binary_file(fh, policy=policy.default)
        url = message["Snapshot-Content-Location"] or ""
        html = None
        for part in message.walk():
            if part.is_multipart():
                continue
            location = part["Content-Location"] or ""
            data = part.get_payload(decode=True) or b""
            if part.get_content_type() == "text/html" and location == url \
                    and html is None:
                charset = part.get_content_charset() or "utf-8"
                html = data.decode(charset, errors="replace")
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


def _readable(records, path):
    """records, a WARC's (_warc_records), with an error reading them raised
    as Unreadable, naming the file at path; TooMuch passed on as it is."""
    try:
        yield from records
    except TooMuch:
        raise
    except (EOFError, OSError, zlib.error, zipfile.BadZipFile, ValueError) as exc:
        raise Unreadable(f"{os.path.basename(path)} can't be read as a web archive: "
                         f"{exc}") from None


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


def _warc_records(stream):
    """(headers, block) for each record of a WARC, gzipped per record or
    not: a version line, headers, a blank line, Content-Length bytes,
    read from a _Counted stream."""
    while True:
        line = stream.readline()
        if not line:
            return
        if not line.strip():
            continue
        if not line.startswith(b"WARC/"):
            raise ValueError(f"not a WARC record: {line[:40]!r}")
        headers = {}
        while True:
            line = stream.readline()
            if not line or not line.strip():
                break
            name, _, value = line.decode("utf-8", "replace").partition(":")
            headers[name.strip().lower()] = value.strip()
        length = headers.get("content-length", "0")
        if not length.isdigit():
            raise ValueError(f"not a WARC record: a Content-Length of {length[:40]!r}")
        yield headers, stream.read(int(length))


def _inflate(body, wbits, budget, url):
    """body's gzip content (every member of it, as gzip.decompress
    takes) or deflate content decoded, no more than _most of its size
    (_Budget's limits). Read in pieces from a stream, which a body of
    many small members takes in time its length, and a piece at a time,
    since a buffered reader makes room for all it's asked for."""
    most, pieces, total = _most(len(body)), [], 0
    if wbits > zlib.MAX_WBITS:
        reader = gzip.GzipFile(fileobj=io.BytesIO(body))
        try:
            while total <= most:
                piece = reader.read(min(most + 1 - total, 1 << 20))
                if not piece:
                    break
                pieces.append(piece)
                total += len(piece)
        except (EOFError, OSError) as exc:
            raise zlib.error(str(exc))
    else:
        inflater = zlib.decompressobj(wbits)
        pieces.append(inflater.decompress(body, most + 1))
        total = len(pieces[0])
        if total <= most and not inflater.eof:
            raise zlib.error("its content ends before its compressed data does")
    if total > most:
        raise TooMuch(f"{budget.label} holds a response for {url} whose content "
                      f"expands more than {bags.MOST_RATIO} times")
    data = b"".join(pieces)
    budget.add(len(data))
    return data


def _http_response(block, budget=None, url=""):
    """(status, headers, body) from an HTTP response as a WARC holds it:
    chunked transfer undone, gzip or deflate content decoded within the
    archive's limits (budget, a _Budget)."""
    budget = budget or _Budget("the archive")
    head, _, body = block.partition(b"\r\n\r\n")
    lines = head.decode("iso-8859-1").split("\r\n")
    parts = lines[0].split(" ", 2)
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    if "chunked" in headers.get("transfer-encoding", "").lower():
        # Read by position, not by slicing what's left each time, which
        # took a body of many small chunks in time its length squared.
        pieces, at = [], 0
        while at < len(body):
            end = body.find(b"\r\n", at)
            end = len(body) if end < 0 else end
            size = int(body[at:end].split(b";")[0].strip() or b"0", 16)
            if size == 0:
                break
            pieces.append(body[end + 2:end + 2 + size])
            at = end + 2 + size + 2
        body = b"".join(pieces)
    encoding = headers.get("content-encoding", "").lower()
    try:
        if encoding in ("gzip", "x-gzip"):
            body = _inflate(body, 16 + zlib.MAX_WBITS, budget, url)
        elif encoding == "deflate":
            try:
                body = _inflate(body, zlib.MAX_WBITS, budget, url)
            except zlib.error:
                body = _inflate(body, -zlib.MAX_WBITS, budget, url)
        elif encoding and encoding != "identity":
            raise ValueError(f"content encoded as {encoding}, which the "
                             "standard library can't decode")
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


def load_warc(paths):
    """Response records from one or more WARC or WACZ files. An HTML
    response on the host of the first page is a page; anything else a
    resource. A redirect is followed when a reference is looked up."""
    site = Site()
    site.kind = "WARC"
    htmls, aliases, seeds, parts, edtech = [], [], [], [], []
    for path in sorted(paths):
        seeds += _recorded_pages(path)
        budget = _Budget(os.path.basename(path))
        held = site.held.setdefault(os.path.basename(path), Held())
        for name, stream in _warc_streams(path, budget):
            with stream:
                for headers, block in _readable(_warc_records(stream), path):
                    kind_of_record = headers.get("warc-type")
                    url = headers.get("warc-target-uri", "").strip("<>")
                    if kind_of_record in ("request", "response", "revisit"):
                        _count_held(held, kind_of_record, url, block)
                    if kind_of_record not in ("response", "revisit"):
                        continue
                    budget.record()
                    if not url.startswith(("http://", "https://")):
                        continue
                    if kind_of_record == "revisit":
                        # A browser's archive stores a redirect, and a
                        # payload it has already recorded, as a revisit:
                        # the HTTP headers, and a pointer to the earlier
                        # record in place of the body.
                        try:
                            status, http, _ = _http_response(block, budget, url)
                        except TooMuch:
                            raise
                        except ValueError:
                            continue
                        if 300 <= status < 400 and http.get("location"):
                            site.redirects[urldefrag(url)[0]] = urljoin(
                                url, http["location"])
                        elif 200 <= status < 300:
                            earlier = headers.get("warc-refers-to-target-uri",
                                                  "").strip("<>")
                            if earlier and earlier != url:
                                aliases.append((url, earlier))
                        continue
                    try:
                        status, http, body = _http_response(block, budget, url)
                    except TooMuch:
                        raise
                    except ValueError as exc:
                        site.notes.append((url, "unreadable-response",
                                           str(exc)))
                        continue
                    if 300 <= status < 400 and http.get("location"):
                        site.redirects[urldefrag(url)[0]] = urljoin(
                            url, http["location"])
                        continue
                    if status != 200:
                        continue
                    kind = http.get("content-type", "").split(";")[0].strip()
                    _count_body(held, url, kind.lower(), body)
                    record = _edtech_record(url, body) if "json" in kind else None
                    if record:
                        edtech.append(record)
                        continue
                    fragment = _html_in_json(body) if "json" in kind else None
                    if fragment is not None:
                        parts.append((url, fragment, body))
                    elif kind in ("text/html", "application/xhtml+xml"):
                        charset = re.search(r"charset=([\w-]+)",
                                            http.get("content-type", ""))
                        text = body.decode(charset.group(1) if charset
                                           else "utf-8", errors="replace")
                        inner = apps_script_page(url, text)
                        if inner:
                            site.unwrapped[canonical(url)] = "apps-script"
                            text = inner
                        elif inner == "":
                            site.notes.append((url, "apps-script-unread", (
                                "a Google Apps Script page whose own HTML "
                                "couldn't be read from its goog.script.init; "
                                "only the wrapper is here")))
                        htmls.append((url, text))
                    else:
                        # Named as the site names it, not as it was encoded
                        # for the request: "Exec summary 1.png".
                        leaf = unquote(posixpath.basename(urlsplit(url).path))
                        site.add_resource(body, leaf or "file", url)
    for url, earlier in aliases:
        key = site.by_url.get(resource_address(earlier))
        if key:
            site.by_url.setdefault(resource_address(url), key)
    # The book's site: the first page the archive says was recorded (a
    # WACZ lists them), or else the first HTML fetched, which for a crawl
    # is where it started. A browser fetches other sites' HTML first
    # often enough (a sign-in relay, a share widget).
    host = urlsplit(seeds[0]).netloc if seeds else (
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
    """The pages a WACZ says were recorded, in order."""
    if not zipfile.is_zipfile(path):
        return []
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
            if isinstance(entry, dict) and entry.get("url"):
                urls.append(entry["url"])
        return urls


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
        with zipfile.ZipFile(path) as archive:
            return any(name.startswith("archive/") and ".warc" in name
                       for name in archive.namelist())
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


def load(inputs):
    """A directory of saves, a directory of .mhtml, .mhtml files, or WARC
    and WACZ files, whatever they are called."""
    if all(is_warc(p) for p in inputs):
        return load_warc(inputs)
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
    taken = set()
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
        base, n = stem, 2
        while stem in taken:
            stem, n = f"{base}-{n}", n + 1
        taken.add(stem)
        page.name = stem


def resource_names(site, used):
    """A file under assets/ for each resource a page uses: its own name,
    unless two different files share it."""
    from names import safe_stem
    from epubsource import sniff
    extensions = {"image/png": ".png", "image/jpeg": ".jpg",
                  "image/gif": ".gif", "image/webp": ".webp",
                  "image/svg+xml": ".svg"}
    names, taken = {}, {}
    for key in sorted(used):
        data, name = site.resources[key]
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
        right = extensions.get(sniff(data) or "")
        if right and ext.lower() in extensions.values() and \
                ext.lower() not in (right, ".jpeg" if right == ".jpg" else ""):
            site.notes.append((name, "extension-corrected",
                               f"the file is {right[1:].upper()}; written "
                               f"as {stem}{right}"))
            ext = right
        elif right and not ext:
            ext = right
        stem = safe_stem(stem) or "file"
        candidate = stem + ext.lower()
        if candidate in taken and taken[candidate] != key:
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

"""
epubsource -- read an EPUB as what it is: a zip of XHTML pages, a package
document that orders them, and a navigation document that names them.

Pandoc's own EPUB reader is not used, for reasons read from its source
(Readers/EPUB.hs at 3.11; see PANDOC-NOTES.md): it concatenates the spine
into one document, rewrites every id to "<file>_<id>" on some elements
and every internal link to match, so a link to a figure or a table dies;
it drops each file's title and language; and it reads none of the
navigation document. Unpacked here instead, each content document is a
page Pandoc's HTML reader takes as it takes any other, ids as the
publisher wrote them, and a link between two files of the book is a link
between two pages.

Nothing here parses a content document. One of the three EPUBs this was
built against is not well-formed XML (an unclosed <br>, which epubcheck
calls fatal and every reading system shrugs at), so references are
rewritten in the text, attribute by attribute, and the page is otherwise
byte for byte what the publisher shipped. The package and navigation
documents are parsed as XML; a book whose package is not XML is not an
EPUB any reading system opens.

Standard library only.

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

import codecs
import html
import itertools
import posixpath
import re
import zipfile
from urllib.parse import quote, unquote

import bags
import filekinds
import identifiers
import projectpaths
import xmltext
from addresses import urldefrag
from names import cut_stem, safe_stem, told_apart

NS = {"c": "urn:oasis:names:tc:opendocument:xmlns:container",
      "opf": "http://www.idpf.org/2007/opf",
      "dc": "http://purl.org/dc/elements/1.1/",
      "x": "http://www.w3.org/1999/xhtml",
      "epub": "http://www.idpf.org/2007/ops",
      "ncx": "http://www.daisy.org/z3986/2005/ncx/"}
PAGE_TYPES = ("application/xhtml+xml", "text/html")
# The two ways META-INF/encryption.xml has a font changed so that it can't
# be taken out and used alone, which hide no page: EPUB's own, and Adobe's.
OBFUSCATED = ("http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC")
ENCRYPTED = "{http://www.w3.org/2001/04/xmlenc#}"

# What the first bytes of a file say it is, for the resources a page
# shows. A manifest's media-type is the publisher's claim; an exporter
# that could not fetch an image has been seen to package the server's
# error page under an image's name and declare it text/html.


def followed(folder, target):
    """The path in the archive of what a file in folder names, as a reading
    system follows it (EPUB 3.3, 4.2.5): a target that begins with / is at
    the archive's top, and no .. leads above that. Followed as a path on a
    disk, /images/a.png was as many folders up as the folder the unpacker
    ran in was deep, and a run stopped at a page that named it."""
    return posixpath.normpath("/" + posixpath.join(folder, target)).lstrip("/") or "."


# The folder of a part for what's outside the package document's, where the
# book has none of that name (Package.outside).
OUTSIDE = "outside"


def placed(path, root, outside=None):
    """Where a file of an archive goes in a part's folder: at its path from
    root, the folder its package document is in, or, where outside names a
    folder of the part and the file isn't in root, at its path from the
    archive's top in that. A page of the part may name nothing outside it,
    and a book may keep its pictures beside its package document's folder,
    or link to a page of the site it came from (/wiki/Supply), which is
    then missing from the part as it is from the archive."""
    relative = posixpath.relpath(path, root or ".")
    return posixpath.join(outside, path) if outside and (relative + "/").startswith("../") \
        else relative


def taken_from(place, root, outside=None):
    """The path in the archive of what placed() puts at place in the part's
    folder."""
    top, _slash, rest = place.partition("/")
    return followed("", rest) if outside and rest and top == outside else followed(root, place)


def people(meta):
    """Each dc:creator and dc:contributor, in the package's order, as
    (element, name, role): element "creator" or "contributor", the name
    with its whitespace collapsed, and the role as the package gives it,
    or None. EPUB 3 gives a role in a meta that refines the element's id
    (the first such, where there are several); EPUB 2 in an opf:role
    attribute. Nothing here says what the role means (lib/unpacking.py)."""
    roles = {}
    for item in meta.findall("opf:meta", NS):
        target = item.get("refines") or ""
        text = " ".join((item.text or "").split())
        if target.startswith("#") and item.get("property") == "role" and text:
            roles.setdefault(target[1:], text)
    found = []
    for item in meta:
        element = {"{%s}creator" % NS["dc"]: "creator",
                   "{%s}contributor" % NS["dc"]: "contributor"}.get(item.tag)
        name = " ".join((item.text or "").split())
        if element and name:
            role = item.get("{%s}role" % NS["opf"]) or roles.get(item.get("id") or "")
            found.append((element, name, " ".join(role.split()) if role else None))
    return found


# What an identifier's type is called: by an EPUB 2's opf:scheme, or by an
# EPUB 3's refinement, in words or as ONIX's code list 5 has it.
_IDENTIFIER_TYPES = {"doi": "doi", "06": "doi", "isbn": "isbn", "isbn-13": "isbn", "isbn13": "isbn",
                     "isbn-10": "isbn", "isbn10": "isbn", "15": "isbn", "02": "isbn"}


def registered(meta, unique=None):
    """({"isbn": [each of the package's ISBNs, as its 13 digits], "doi":
    [each DOI, bare]}, [each identifier that says it's one and isn't]): the
    package's own identifier (the one whose id is unique) first. One is told
    by how it's written (urn:isbn:, doi:, a DOI's address, 13 digits that
    are an ISBN's) or by the type the package gives it. Anyone may have
    written it, so each is checked as a setting's is (lib/identifiers.py),
    and an ISBN's hyphens, which needn't be where its agency puts them, are
    taken out."""
    types = {}
    for item in meta.findall("opf:meta", NS):
        target = item.get("refines") or ""
        if target.startswith("#") and item.get("property") == "identifier-type":
            types.setdefault(target[1:], (item.text or "").strip().lower())
    given = sorted(meta.findall("dc:identifier", NS),
                   key=lambda one: unique is None or one.get("id") != unique)
    # As a dictionary's keys, whose order is theirs: a package may give any number.
    found, wrong = {"isbn": {}, "doi": {}}, []
    for one in given:
        value = "".join((one.text or "").split())
        said = (one.get("{%s}scheme" % NS["opf"]) or types.get(one.get("id") or "") or "")
        kind = _IDENTIFIER_TYPES.get(said.strip().lower())
        bare = re.sub(r"^urn:(?=(?:isbn|doi):)", "", value, flags=re.I)
        prefix = re.match(r"isbn(?:-1[03])?(?::|(?=[\dX-]+$))", bare, re.I)
        if prefix:
            kind, bare = "isbn", bare[prefix.end():]
        elif identifiers.DOI_RE.match(bare):
            kind = "doi"
        try:
            if kind == "doi":
                taken = identifiers.doi(bare)
            elif kind == "isbn" or re.fullmatch(r"97[89][\d-]{10,14}", bare):
                taken = identifiers.isbn(bare.replace("-", ""))
            else:
                continue
        except ValueError:
            if kind:
                wrong.append(value)
            continue
        found[kind or "isbn"][taken] = True
    return {kind: list(taken) for kind, taken in found.items()}, wrong


class Package:
    """What the package document says: metadata, manifest, spine, and
    where the navigation is. Paths are as the archive names them."""

    def __init__(self, path):
        self.path = path
        try:
            self.archive = bags.utf8_names(zipfile.ZipFile(path))
        except bags.UNREAD_ZIP as error:
            raise bags.Unread(bags.why_unread(error)) from None
        container = xmltext.root_of(self.archive, "META-INF/container.xml")
        rootfile = container.find(".//c:rootfile", NS)
        self.opf_path = rootfile.get("full-path") if rootfile is not None else None
        if not self.opf_path:
            raise bags.Unread("META-INF/container.xml names no package document")
        self.root = posixpath.dirname(self.opf_path)
        opf = xmltext.root_of(self.archive, self.opf_path)
        self.version = opf.get("version", "")

        meta, manifest, spine = (opf.find("opf:" + tag, NS)
                                 for tag in ("metadata", "manifest", "spine"))
        for tag, found in (("metadata", meta), ("manifest", manifest), ("spine", spine)):
            if found is None:
                raise bags.Unread(f"{self.opf_path}, its package document, has no {tag}")

        def every(tag):
            return [" ".join((e.text or "").split())
                    for e in meta.findall("dc:" + tag, NS)
                    if (e.text or "").strip()]
        self.metadata = {key: every(key) for key in
                         ("title", "language", "creator", "identifier",
                          "publisher", "description", "rights", "date")}
        self.people = people(meta)
        self.registered, self.misnumbered = registered(meta, opf.get("unique-identifier"))

        self.manifest = {}                 # id -> (archive path, type, props)
        for item in manifest:
            if not isinstance(item.tag, str):
                continue
            href = unquote(item.get("href", ""))
            self.manifest[item.get("id")] = (
                followed(self.root, href),
                item.get("media-type", ""),
                (item.get("properties") or "").split())

        # The book's own folders, as a disk that ignores case tells them.
        tops = {placed(path, self.root).split("/")[0].lower()
                for path, _type, _props in self.manifest.values()}
        self.outside = next(name for name in itertools.chain(
            [OUTSIDE], (f"{OUTSIDE}-{n}" for n in itertools.count(2))) if name not in tops)

        self.spine = []                    # (archive path, linear)
        for ref in spine:
            entry = self.manifest.get(ref.get("idref"))
            if entry and entry[1] in PAGE_TYPES:
                self.spine.append((entry[0], ref.get("linear") != "no"))
        self.nav_path = next((p for p, _, props in self.manifest.values()
                              if "nav" in props), None)
        ncx = self.manifest.get(spine.get("toc") or "")
        self.ncx_path = ncx[0] if ncx else next(
            (p for p, kind, _ in self.manifest.values()
             if kind == "application/x-dtbncx+xml"), None)
        # The cover's picture: an EPUB 3 marks its item, and an EPUB 2 names
        # the item in its metadata.
        named = [self.manifest.get(one.get("content")) for one in meta
                 if one.tag == "{%s}meta" % NS["opf"] and one.get("name") == "cover"]
        self.cover = next((entry[0] for entry in [
            *(entry for entry in self.manifest.values() if "cover-image" in entry[2]),
            *filter(None, named)] if entry[1].startswith("image/")), None)

    def read(self, name):
        """A file of the package, whole. Raises bags.Unread where it isn't
        there or can't be read."""
        return bags.member(self.archive, name)

    def locked(self):
        """The files META-INF/encryption.xml says are encrypted, as a
        store's DRM leaves a book, by their paths in the archive: a font
        that's only obfuscated (OBFUSCATED) isn't. Their bytes are read as
        any file's are, and mean nothing. An empty set where there's no
        such file, or it isn't XML."""
        try:
            said = xmltext.root_of(self.archive, "META-INF/encryption.xml")
        except bags.Unread:
            return set()
        found = set()
        for data in said.iter(ENCRYPTED + "EncryptedData"):
            method = data.find(ENCRYPTED + "EncryptionMethod")
            if method is not None and method.get("Algorithm") in OBFUSCATED:
                continue
            found.update(followed("", unquote(one.get("URI") or ""))
                         for one in data.iter(ENCRYPTED + "CipherReference"))
        return found

    def unread(self, name):
        """Why a file of the package can't be read, or ""."""
        return bags.member_unread(self.archive, name)

    def _navigation(self, name, problems):
        """The root of the navigation document or of toc.ncx, or None where
        there is none or it can't be read, which problems is told."""
        if not name:
            return None
        try:
            return xmltext.root_of(self.archive, name)
        except bags.Unread as why:
            if problems is None:
                raise
            problems.append((name, str(why)))
            return None

    def page_list(self):
        """The printed book's pages as the navigation lists them, [(what it
        calls one, archive path, fragment)], from the navigation document's
        page-list or toc.ncx's."""
        nav, found = self._navigation(self.nav_path, []), []
        base = posixpath.dirname(self.nav_path or "")
        # Each element is asked about once, and a link's words are read once:
        # lists in lists, or links in links, each read for its own, would
        # cost a navigation document the square of their number.
        waiting = [] if nav is None else [(nav, False)]
        while waiting:
            one, inside = waiting.pop()
            if inside and one.tag == "{%s}a" % NS["x"]:
                found.append(("".join(one.itertext()), one.get("href")))
                continue
            inside = inside or one.tag == "{%s}nav" % NS["x"] \
                and "page-list" in (one.get("{%s}type" % NS["epub"]) or "").split()
            waiting += [(child, inside) for child in reversed(one)]
        if not found:
            ncx = self._navigation(self.ncx_path, [])
            base = posixpath.dirname(self.ncx_path or "")
            for one in ncx.iterfind("ncx:pageList/ncx:pageTarget", NS) if ncx is not None else ():
                text, content = one.find("ncx:navLabel/ncx:text", NS), one.find("ncx:content", NS)
                found.append((text.text or "" if text is not None else "",
                              content.get("src") if content is not None else None))
        out = []
        for said, address in found:
            if address:
                href, fragment = urldefrag(address)
                out.append((" ".join(said.split()), followed(base, unquote(href)), fragment))
        return out

    def contents_title(self):
        """What the navigation document calls the table of contents: the
        words of its toc nav's own heading, or of the heading over it where
        it has none, or None."""
        nav = self._navigation(self.nav_path, [])
        if nav is None:
            return None
        before = None
        waiting = [(nav, False)]        # an element, and whether it's in a heading
        while waiting:
            element, headed = waiting.pop()
            name = element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""
            waiting += [(child, headed or name in _HEADINGS) for child in reversed(element)]
            if name in _HEADINGS:
                if not headed:          # one in another is the other's words
                    before = " ".join("".join(element.itertext()).split()) or before
            elif name == "nav" and element.get("{%s}type" % NS["epub"]) == "toc":
                own = next((one for one in element if isinstance(one.tag, str)
                            and one.tag.rpartition("}")[2] in _HEADINGS), None)
                return " ".join("".join(own.itertext()).split()) or before \
                    if own is not None else before
        return None

    def outline(self, problems=None):
        """The table of contents as (depth, title, archive path, fragment),
        from the navigation document, or from toc.ncx when there is none
        or it names nothing. Titles have their whitespace collapsed and
        are otherwise as the publisher wrote them. One of the two that
        can't be read is told to problems, a list, as (its path, why), and
        passed over; without the list it raises bags.Unread."""
        entries = []
        nav = self._navigation(self.nav_path, problems)
        if nav is not None:
            base = posixpath.dirname(self.nav_path)
            toc = next((n for n in nav.iter("{%s}nav" % NS["x"])
                        if n.get("{%s}type" % NS["epub"]) == "toc"), None)
            if toc is None:
                toc = next(nav.iter("{%s}nav" % NS["x"]), None)

            def walk(ol, depth):
                # In the document's order, without calling itself: a
                # stranger's navigation can nest past Python's limit.
                level = [(iter(ol.findall("x:li", NS)), depth)]
                while level:
                    items, depth = level[-1]
                    li = next(items, None)
                    if li is None:
                        level.pop()
                        continue
                    label = li.find("x:a", NS)
                    if label is None:
                        label = li.find("x:span", NS)
                    if label is not None:
                        href, fragment = urldefrag(label.get("href") or "")
                        target = followed(base, unquote(href)) if href else None
                        entries.append((depth, " ".join(
                            "".join(label.itertext()).split()), target,
                            fragment))
                    level += [(iter(sub.findall("x:li", NS)), depth + 1)
                              for sub in reversed(li.findall("x:ol", NS))]
            if toc is not None and toc.find("x:ol", NS) is not None:
                walk(toc.find("x:ol", NS), 0)
        ncx = None if entries else self._navigation(self.ncx_path, problems)
        if ncx is not None:
            base = posixpath.dirname(self.ncx_path)

            def walk_points(node, depth):
                # As walk(), in order and without calling itself.
                level = [(iter(node.findall("ncx:navPoint", NS)), depth)]
                while level:
                    points, depth = level[-1]
                    point = next(points, None)
                    if point is None:
                        level.pop()
                        continue
                    text = point.find("ncx:navLabel/ncx:text", NS)
                    content = point.find("ncx:content", NS)
                    href, fragment = urldefrag(
                        (content.get("src") if content is not None else "") or "")
                    entries.append((depth, " ".join(
                        (text.text or "").split()) if text is not None else "",
                        followed(base, unquote(href)) if href else None,
                        fragment))
                    level.append((iter(point.findall("ncx:navPoint", NS)), depth + 1))
            nav_map = ncx.find("ncx:navMap", NS)
            if nav_map is not None:
                walk_points(nav_map, 0)
        return entries


def sniff(data):
    """The media type the bytes have, or None when they are not something
    a page can show: PNG, JPEG, GIF, WebP, or SVG, by lib/filekinds.py's
    reading of their first bytes."""
    return filekinds.media_type(data[:filekinds.HEAD])


# The encoding a page's XML declaration names, and what a page of HTML's
# says of it in a <meta>.
DECLARED = re.compile(r"""^(\ufeff?<\?xml\b[^>]{0,200}?\sencoding\s*=\s*["'])([^"'>]{1,60})(["'])""")
META_CHARSET = re.compile(r"""(<meta\b[^>]{0,400}?\bcharset\s*=\s*["']?)([\w.:-]{1,60})""", re.I)
UTF8_MARK = codecs.BOM_UTF8.decode("latin-1")       # as its bytes read
REPLACED = "\ufffd"


def page_text(data):
    """(a content document's bytes as text, what to report of it or None).
    An EPUB's pages are in UTF-8, or in UTF-16, which begins with a mark
    that says so. An older one, or one a program got wrong, may be in
    another encoding, which its XML declaration names, or a <meta>. Read
    as UTF-8 whatever they said, as they were, such a page lost each
    accented letter, dash, and curly quote, with nothing said. One whose
    bytes are UTF-8 is read so, whatever it names: another encoding's
    accented letters are hardly ever UTF-8 by chance. The text says it's
    in UTF-8, as the page made of it is."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        codec, label = "utf-16", "UTF-16"
    elif data.startswith((b"<\0?\0", b"\0<\0?")):
        codec, label = "utf-16-le" if data[1:2] == b"\0" else "utf-16-be", "UTF-16"
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        head = data[:4096].decode("latin-1")
        declared = DECLARED.match(head.replace(UTF8_MARK, "", 1))
        label = declared.group(2).strip() if declared else ""
        # But one in Japan's e-mail encoding, whose bytes are all ASCII's,
        # an escape before each run of Japanese.
        if text is not None and "\x1b" not in text:
            if label.lower() not in ("", "utf-8", "utf8"):
                text = DECLARED.sub(r"\g<1>UTF-8\3", text, count=1)
            return text, None
        if text is None and label.lower() in ("", "utf-8", "utf8"):
            meta = META_CHARSET.search(head)
            label = meta.group(2) if meta else label
        if label.lower() in ("", "utf-8", "utf8"):
            if text is not None:
                return text, None
            text = data.decode("utf-8", errors="replace")
            return text, ("not-utf-8", f"{text.count(REPLACED)} character(s) in it aren't "
                          "UTF-8, which it has to be in; each is a mark in the page "
                          f"({REPLACED})")
        import sitesource
        codec = sitesource.page_codec(label)
        if codec is None:
            text = data.decode("utf-8", errors="replace")
            why = ("encoding-not-known", f"it says it's in {projectpaths.shown(label[:40])}, "
                   "which isn't an encoding a browser reads; read as UTF-8")
    if codec is not None:
        text = data.decode(codec, errors="replace").lstrip("\ufeff")
        why = ("encoding-changed", f"it was in {label}; written in UTF-8")
    text = DECLARED.sub(r"\g<1>UTF-8\3", text, count=1)
    return META_CHARSET.sub(r"\g<1>UTF-8", text, count=1), why


# A page's references: the attributes, of any prefix (xlink:href, data-src),
# that name a file.
REFERRING = ("src", "href", "poster", "data")
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", re.I)
# What begins a tag, or what holds none though it can look as though it
# does, with what ends each: a comment, a CDATA section, a processing
# instruction, and a script's or a stylesheet's own text.
OPENS = re.compile(r"<(?:!--|!\[CDATA\[|\?|(/?[A-Za-z_][^\s/>]*))")
ENDS = {"<!--": "-->", "<![CDATA[": "]]>", "<?": "?>"}
RAW_TEXT = re.compile(r"</(script|style)\s*>", re.I)
# In a start tag: its end, or the mark that opens an attribute's value,
# which runs to the next such mark whatever is between.
TAG_ENDS = re.compile(r"""=\s*(["'])|>""")
# An attribute whose value is quoted: its name, tried from its first
# character alone, what's between, and the value.
ATTRIBUTE = re.compile(r"""(?<![^\s"'=<>/])([^\s"'=<>/]+)(\s*=\s*)(?:"([^"]*)"|'([^']*)')""")


def tags(markup):
    """(start, end, name) of each tag in a page's markup, in order, an end
    tag's name after its slash (/p), each read to its own ">" past any in
    a quoted value. What a comment, a CDATA section, a script, or a
    stylesheet holds isn't a tag, nor is one a page about HTML shows as its
    text (&lt;img src="..."&gt;). The markup is read through once: a mark
    that opens a value and has no fellow after it is looked for once, and
    the tag then ends at the first ">"."""
    at, alone = 0, set()
    while True:
        opened = OPENS.search(markup, at)
        if not opened:
            return
        if opened.group(1) is None:
            closed = markup.find(ENDS[opened.group(0)], opened.end())
            if closed < 0:
                return
            at = closed + len(ENDS[opened.group(0)])
            continue
        name = opened.group(1).lower()
        if name.startswith("/"):
            closed = markup.find(">", opened.end())
            if closed < 0:
                return
            at = closed + 1
            yield opened.start(), at, name
            continue
        inside = opened.end()
        while True:
            found = TAG_ENDS.search(markup, inside)
            if not found:
                return
            mark = found.group(1)
            if mark is None:
                break
            closed = -1 if mark in alone else markup.find(mark, found.end())
            if closed < 0:
                alone.add(mark)
            inside = found.end() if closed < 0 else closed + 1
        at = found.end()
        yield opened.start(), at, name
        if name in ("script", "style") and markup[at - 2] != "/":
            for closed in RAW_TEXT.finditer(markup, at):
                if closed.group(1).lower() == name:
                    at = closed.end()
                    break
            else:
                return


# What says more than where a page starts: a heading, or more words than a
# line or two, a publisher's or a book's name over a chapter's title.
_HEADINGS = {f"h{level}" for level in range(1, 7)}
A_LINE_OR_TWO = 20


def places_inside(markup):
    """The ids of a page's places that are inside it, past a heading or
    more words than A_LINE_OR_TWO: what an entry of the navigation that
    names one is the title of is that place, and not the page. The number
    of a printed page isn't counted, nor a picture, since an ornament often
    stands over a chapter's title."""
    found, past = set(), False
    words, heading = 0, None        # so far, and [its name, its words] of one that's open
    number = None                   # the element that holds a printed page's number
    last = None if "<body" in markup.lower() else 0
    for start, end, name in tags(markup):
        if last is None:
            last = end if name == "body" else None
            if last is None:
                continue
        elif not past and number is None:
            said = len(markup[last:start].split())
            words += said
            if heading:
                heading[1] += said
            past = words > A_LINE_OR_TWO
        last = end
        if name.startswith("/"):
            if number == name[1:]:
                number = None
            elif heading and heading[0] == name[1:]:
                past, heading = past or heading[1] > 0, None
            continue
        if name in _HEADINGS:
            heading = [name, 0]
        for match in ATTRIBUTE.finditer(markup, start, end):
            attribute = match.group(1).lower()
            value = match.group(3) if match.group(3) is not None else match.group(4)
            if past and (attribute == "id" or attribute == "name" and name == "a"):
                found.add(html.unescape(value))
            elif number is None and markup[end - 2] != "/" and attribute in ("epub:type", "role") \
                    and {"pagebreak", "doc-pagebreak"}.intersection(value.split()):
                number = name
    return found


def headings_of(markup):
    """(the level of a page's first heading, whether it opens the page, no
    word being before it, whether any of them is an h1), the first None in
    a page with none."""
    first, opens, top, words = None, False, False, 0
    last = None if "<body" in markup.lower() else 0
    for start, end, name in tags(markup):
        if last is None:
            last = end if name == "body" else None
            continue
        words += len(markup[last:start].split())
        last = end
        if name in _HEADINGS:
            if first is None:
                first, opens = int(name[1]), not words
            top = top or name == "h1"
    return first, opens, top


# What Calibre calls the files it cuts one into: the file's name, and the
# piece's number.
_CUT = re.compile(r"(.+_split_)(\d+)\Z")


def cut_from(piece, before, first, headings):
    """Whether the page piece is the rest of a chapter in a file Calibre
    cut, which begins with the page first, the last of it being the page
    before: its name is the next number's, and it begins in the middle of
    what the chapter's about, with no h1 in it nor a heading at its start as
    high as the chapter's own, its first, or its h1. A piece of one may
    begin with a section's heading where the piece before it begins lower.
    headings is {page: headings_of it}."""
    ours, theirs = _CUT.match(piece), _CUT.match(before)
    if not ours or not theirs or ours[1] != theirs[1] or int(ours[2]) != int(theirs[2]) + 1:
        return False
    level, opens, top = headings[piece]
    above = 1 if headings[first][2] else headings[first][0]
    return not top and not (opens and (above is None or level <= above))


def shows_only(markup, path, picture):
    """Whether a page, path, shows a picture of the package and nothing
    else: no other picture, and no word but the names of its drawing."""
    aside, last, shown = None, None, []
    for start, end, name in tags(markup):
        if last is None:
            last = end if name == "body" else None
            continue
        if aside is None and markup[last:start].strip():
            return False
        last = end
        if aside is None and name in _UNSEEN and markup[end - 2] != "/":
            aside = name
        elif name == "/" + str(aside):
            aside = None
        if name in ("img", "image", "video", "audio", "object", "iframe", "math", "table"):
            shown += [named_by(match.group(3) if match.group(3) is not None else match.group(4))
                      for match in ATTRIBUTE.finditer(markup, start, end)
                      if match.group(1).lower() in ("src", "href", "xlink:href", "data")] or [None]
    return len(shown) == 1 and shown[0] is not None \
        and followed(posixpath.dirname(path), shown[0][0]) == picture


# Elements whose words nobody sees on the page.
_UNSEEN = ("title", "desc", "metadata", "style", "script")


def names_page(markup, name):
    """Whether a page's markup, its references rewritten, has one to the
    page of this name."""
    found = []

    def one(value):
        named = named_by(value)
        if named and named[0] == name + ".html":
            found.append(value)
        return value
    each_reference(markup, one)
    return bool(found)


def each_reference(markup, change):
    """markup with each reference in its start tags (REFERRING), as the
    page writes it, made change(reference), and nothing else touched."""
    pieces, last = [], 0

    def one(match):
        name = re.split("[:-]", match.group(1).lower())[-1]
        if name not in REFERRING:
            return match.group(0)
        mark, value = ('"', match.group(3)) if match.group(3) is not None \
            else ("'", match.group(4))
        return f"{match.group(1)}{match.group(2)}{mark}{change(value)}{mark}"
    for start, end, name in tags(markup):
        tag = markup[start:end]
        if "=" in tag and not name.startswith("/"):
            pieces += [markup[last:start], ATTRIBUTE.sub(one, tag)]
            last = end
    return "".join(pieces) + markup[last:]


def page_names(package, contents=False):
    """{archive path: page name} for the spine, the navigation document
    left out. A name is the file's own, made safe for a link; two files
    of one name in different directories take their directory as well.
    With contents, the navigation document has one too, its own or a
    numbered one where a page has that: the name of the contents page a run
    writes in its place, which the pages that link to it link to."""
    names, taken, numbers = {}, set(), {}
    paths = [path for path, _linear in package.spine if path != package.nav_path]
    if contents and package.nav_path:
        # Last, so that no page is called otherwise for it.
        paths.append(package.nav_path)
    for path in paths:
        stem = safe_stem(posixpath.splitext(posixpath.basename(path))[0])
        if stem in taken:
            stem = safe_stem(posixpath.splitext(
                posixpath.relpath(path, package.root or "."))[0]
                .replace("/", "-"))
        stem = cut_stem(stem, ".html")
        # Two files of one name but for the extension, in one directory
        # (chapter1.xhtml and chapter1.html), still meet: number them.
        names[path] = told_apart(stem, taken, numbers)
    return names


def named_by(value):
    """(path, fragment) a reference as a page writes it names, both as
    they are: read as a reading system reads it, its character references
    first (R&amp;D.png names R&D.png) and then the address's own escapes.
    None for one that names no file of the package: empty, an address
    elsewhere, or a place on its own page."""
    address = html.unescape(value).strip()
    if not address or EXTERNAL.match(address):
        return None
    target, fragment = urldefrag(address)
    return unquote(target), fragment


def _written(path, fragment):
    """A path and a fragment as a page writes them in an attribute."""
    return quote(path) + ("#" + html.escape(fragment, quote=True) if fragment else "")


def _moved(value, doc_path, page_names, root, outside, contents=None):
    """A content document's reference as its page has it: to another
    content document, that one's page; to contents, the navigation
    document, the page that's in its place, and no place on it, since
    none of its ids is there; to any other file of the package,
    where placed() puts it; anything else as it is. A place on
    the page itself is named by its id alone: InDesign names the page's
    own file in a note's reference (href="ch1.xhtml#fn-1"), which a reader
    of notes takes for a link to another page."""
    named = named_by(value)
    if named is None:
        return value
    target, fragment = named
    resolved = followed(posixpath.dirname(doc_path), target) if target else doc_path
    if resolved in page_names:
        if resolved == contents:
            return _written(page_names[resolved] + ".html", "")
        here_on = not target or resolved == doc_path and fragment
        return _written("" if here_on else page_names[resolved] + ".html", fragment)
    return _written(placed(resolved, root, outside), fragment)


def rewrite_references(markup, doc_path, page_names, root, outside=None, contents=None):
    """A content document's references, rewritten for where the page now
    sits: at the top of the unpacked directory, with the book's other
    files where placed() puts them. A reference to another content
    document becomes a reference to its page, and one to contents, the
    navigation document's path, to the contents page, where page_names
    has it (page_names)."""
    return each_reference(markup, lambda value: _moved(
        value, doc_path, page_names, root, outside, contents))


def restore_references(page, original, doc_path, page_names, root, outside=None, contents=None):
    """page, a page's markup as a run copied it, with every reference as
    the content document at doc_path has it in the archive: the inverse
    of rewrite_references. One that original, that document's markup, holds
    is written as it writes it, and where it writes one place in two ways
    (href="ch1.xhtml#a", href="#a"), the first of the page's as its first
    and so on, so a page nobody changed is the document again, byte for
    byte. One it doesn't hold, which a person has written in the page since,
    is worked out from where the file is. Returns (markup, the archive
    paths the new references name)."""
    came = {}                   # as the page has it -> as the document writes it, in turn

    def learn(value):
        came.setdefault(_moved(value, doc_path, page_names, root, outside, contents),
                        []).append(value)
        return value
    each_reference(original, learn)
    for ways in came.values():
        ways.reverse()
    documents = {name + ".html": path for path, name in page_names.items()}
    here = posixpath.dirname(doc_path) or "."
    new = []

    def back(value):
        if value in came:
            # The last for any more of them than the document had.
            ways = came[value]
            return ways.pop() if len(ways) > 1 else ways[0]
        named = named_by(value)
        if named is None:
            return value
        target, fragment = named
        path = documents.get(target) or taken_from(target, root, outside)
        new.append(path)
        return _written(posixpath.relpath(path, here), fragment)
    return each_reference(page, back), new

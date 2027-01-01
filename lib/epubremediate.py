"""
epubremediate -- the publisher's own EPUB given back, remediated: what a
person decided about its pages, and what the book itself says, written into
a copy of the file, everything else in it as it was.

A source target writes a remediated copy of each of a book's own files, and
an EPUB's own file is the EPUB, not the pages unpack-epub.py took out of it.
Built again as an epub3 target, a book has TextbookImprover's markup, its
styles, and its file names, and loses the publisher's fonts, layout, and
narration; this keeps them all. Each page the run remediated
(lib/htmlremediate.py) goes back where it came from, its references as the
publisher wrote them (epubsource.restore_references), so a page nobody
decided anything about is the publisher's byte for byte, and so is every
file but the package document.

What's written besides a person's decisions is what the book says already,
in a place where a reading system or a checker looks for it:

- Each page's language, lang and xml:lang alike, where it has none, and a
  title where it has none, or its file's name: the navigation's for that
  page, else its first heading, else the book's.
- The cover's name, the book's title, where its picture has none.
- In the package document, the accessibility metadata that a count of the
  copy's own pages supports, where the publisher says nothing; never that
  the book meets a standard, which nobody here has evaluated, nor that its
  images have alternative text while a person is still asked whether one's
  says anything about it. A claim of the publisher's stays, but for
  alternative text on every image where one has none. And when the copy was
  made.

The archive is a stranger's. It's read under the unpacker's limits
(unpacking.zip_problem), a locked one is refused, nothing in it is run or
fetched, and nothing is written but the one file, whose members' names are
the ones it had, but for one that leads out of the folder it's unpacked in,
which is left out. A page that was well-formed XML and wouldn't be after the
changes stays as it was, and is reported, since a reading system may refuse
to open one that isn't.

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

import html
import mimetypes
import os
import posixpath
import re
import shutil
import time
import xml.etree.ElementTree as ET
import xml.parsers.expat
import zipfile
from html.entities import entitydefs
from urllib.parse import quote

import alttext
import bags
import epubsource
import filekinds
import htmlremediate
import htmlrepair
import projectpaths
import unpacking
import xmltext

XHTML = "{http://www.w3.org/1999/xhtml}"
SVG = "{http://www.w3.org/2000/svg}"
MATHML = "{http://www.w3.org/1998/Math/MathML}"
OPF = "http://www.idpf.org/2007/opf"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
SIGNATURES = "META-INF/signatures.xml"
PAGE_KIND = "application/xhtml+xml"
# A run of white space is tried from its start alone, here and below: from
# each place in it, a long one costs its square.
_ARIA = re.compile(r"(?<!\s)\s+(?:role|aria-[a-z]+)\s*=\s*(?:\"[^\"]*\"|'[^']*')", re.I)
_TITLE = re.compile(r"<title\b[^<>]*?(?:/>|>([^<]*)</title\s*>)", re.I)
# What a GIF's bytes hold for each frame, and what makes a page or a drawing
# move by a stylesheet or by itself.
_FRAME = b"\x21\xf9\x04"
_MOVES = re.compile(
    rb"@(?:-\w+-)?keyframes|<(?:\w+:)?animate|<(?:\w+:)?set\b|<blink|<marquee", re.I)


class Refused(Exception):
    """Why there's no copy: the archive is more than an unpacker takes, is
    locked, or can't be read."""


# --------------------------------------------------------------------------
# a page
# --------------------------------------------------------------------------

def _first_tag(markup, name):
    """(start, end) of a page's first start tag of that name, or None."""
    for start, end, found in epubsource.tags(markup):
        if found.rsplit(":", 1)[-1] == name:
            return start, end
    return None


def _attribute(tag, name):
    """An attribute's value in a start tag, or None."""
    for match in epubsource.ATTRIBUTE.finditer(tag):
        if match.group(1).lower() == name:
            return html.unescape(match.group(3) if match.group(3) is not None
                                 else match.group(4)).strip()
    return None


def _with_attributes(tag, added):
    """A start tag with attributes added at its end."""
    end = len(tag) - (2 if tag.endswith("/>") else 1)
    return tag[:end].rstrip() + "".join(
        f' {name}="{html.escape(value, quote=True)}"' for name, value in added) + tag[end:]


def _html_tag(markup):
    """A page's <html> as it's written, or "" where it has none."""
    place = _first_tag(markup, "html")
    return markup[place[0]:place[1]] if place else ""


def _languages(tag):
    """(lang, xml:lang) of a start tag, each None where it has none."""
    return _attribute(tag, "lang"), _attribute(tag, "xml:lang")


def language_said(markup, original, language, version):
    """A page with its language on its <html> as an EPUB's page says it:
    xml:lang, and lang too with the same value but in an EPUB 2, whose
    pages' HTML has no lang. The page's own, as its copy has it, where it
    gives one, xml:lang's where the two differ, since that's the one a
    reading system reads in XML; else language, the book's. Where the
    original said the same, in one of the two or both, its <html> is as it
    was: the run writes lang beside an xml:lang."""
    place, was = _first_tag(markup, "html"), _first_tag(original, "html")
    if not place:
        return markup
    tag = markup[place[0]:place[1]]
    plain, qualified = _languages(tag)
    said = qualified or plain or language
    if was:
        had = {value for value in _languages(original[was[0]:was[1]]) if value is not None}
        if had == {said}:
            return markup[:place[0]] + original[was[0]:was[1]] + markup[place[1]:]
    if not said:
        return markup
    new = tag
    for name, value in (("lang", plain), ("xml:lang", qualified)):
        if value is not None and (value != said or name == "lang" and version == "2"):
            new = htmlrepair.without_attributes(new, (name,))
            if new is None:         # a tag that isn't read to its end is left alone
                return markup
            value = None
        if value is None and not (name == "lang" and version == "2"):
            new = _with_attributes(new, [(name, said)])
    return markup[:place[0]] + new + markup[place[1]:]


def _is_file_name(title, path):
    """Whether a page's title is only its file's name, with its extension or
    without."""
    base = posixpath.basename(path)
    return title in (base, posixpath.splitext(base)[0])


def title_said(markup, name, title):
    """A page with title in its <title> where that's empty, missing, or
    only its file's name (name, a path). It's the one in the page's
    <head>: a drawing in its body has one of its own."""
    if not title:
        return markup
    written = f"<title>{html.escape(title, quote=False)}</title>"
    head, begins, ends = None, 0, len(markup)
    for start, end, found in epubsource.tags(markup):
        said = found.lstrip("/").rsplit(":", 1)[-1]
        if said == "body" or said == "head" and found.startswith("/"):
            ends = start
            break
        if said == "head" and not head:
            head, begins = markup[start:end], end
    found = _TITLE.search(markup, begins, ends)
    if found:
        said = " ".join(html.unescape(found.group(1) or "").split())
        if said and not _is_file_name(said, name):
            return markup
        return markup[:found.start()] + written + markup[found.end():]
    if not head or head.endswith("/>") \
            or re.compile(r"<(?:\w+:)?title\b", re.I).search(markup, begins, ends):
        return markup
    return markup[:begins] + written + markup[begins:]


def cover_said(markup, name, cover, title):
    """A page with its cover picture named by title, the book's, where it
    has no name: an SVG that frames it, or an <img>. cover is the picture's
    path in the archive, and name the page's."""
    if not cover or not title:
        return markup
    here = posixpath.dirname(name)

    def is_cover(address):
        named = epubsource.named_by(html.escape(address))
        return bool(named and named[0]) and epubsource.followed(here, named[0]) == cover
    pieces, last = [], 0
    for one in htmlrepair.svg_pictures(markup):
        said = htmlremediate.svg_said(markup, one, title) if not one.name and not one.hidden \
            and is_cover(html.unescape(one.src)) else None
        if said is not None:
            pieces += [markup[last:one.start], said]
            last = one.end
    markup = "".join(pieces) + markup[last:]
    pieces, last = [], 0
    for start, end, found in epubsource.tags(markup):
        tag = markup[start:end]
        if found == "img" and _attribute(tag, "alt") is None \
                and is_cover(_attribute(tag, "src") or ""):
            pieces += [markup[last:start], _with_attributes(tag, [("alt", title)])]
            last = end
    return "".join(pieces) + markup[last:]


def without_aria(markup):
    """A page without the roles and ARIA attributes a remediation gives one,
    which the HTML of an EPUB 2 has none of."""
    pieces, last = [], 0
    for start, end, name in epubsource.tags(markup):
        if not name.startswith("/"):
            tag = markup[start:end]
            new = _ARIA.sub("", tag)
            if new != tag:
                pieces += [markup[last:start], new]
                last = end
    return "".join(pieces) + markup[last:]


# --------------------------------------------------------------------------
# what the pages hold
# --------------------------------------------------------------------------

def parsed(data):
    """A page's root element, or None where it isn't well-formed XML; a
    character HTML has a name for is read by it."""
    parser = ET.XMLParser()
    parser.entity.update(entitydefs)
    try:
        return ET.fromstring(data, parser)
    except (ET.ParseError, ValueError, LookupError):
        return None


def may_move(kind, read):
    """Whether a file of the book beside its pages may move or flash: a
    stylesheet or a drawing that says so, a picture of more than one frame,
    or a picture of a kind not known here. kind is its media type, and
    read() gives its bytes, which nobody asks for where the kind says it."""
    if kind in ("text/css", "image/svg+xml"):
        return bool(_MOVES.search(read()))
    if kind == "image/gif":
        return read().count(_FRAME) > 1
    if kind == "image/png":             # an animated one says so before its first picture
        return b"acTL" in read().split(b"IDAT", 1)[0]
    if kind == "image/webp":
        return b"ANIM" in read()[:4096]
    return kind.startswith(("image/", "video/", "audio/")) and kind != "image/jpeg"


def _local(element):
    return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""


def heading_text(root):
    """The text of a page's first heading that has any."""
    # Each piece of text is looked at once, and the first that's in a
    # heading is in the first one with any: headings in headings, each
    # read for its own, would cost a page the square of their number.
    stack = [(root, None)]      # an element, or its text, and the outermost heading it's in
    while stack:
        one, heading = stack.pop()
        if isinstance(one, str):
            if one.strip():
                return " ".join("".join(heading.itertext()).split())
            continue
        if heading is None and one.tag in _HEADINGS:
            heading = one
        for child in reversed(one):
            if heading is not None and child.tail:
                stack.append((child.tail, heading))
            stack.append((child, heading))
        if heading is not None and one.text:
            stack.append((one.text, heading))
    return ""


def lists_pages(root):
    """Whether a navigation document, parsed, or None, lists the printed
    book's pages: a link in a <nav> whose type says so. Each element is
    asked about once, as for a heading."""
    stack = [] if root is None else [(root, False)]
    while stack:
        one, inside = stack.pop()
        if inside and one.tag == XHTML + "a":
            return True
        inside = inside or one.tag == XHTML + "nav" and "page-list" in (
            one.get("{http://www.idpf.org/2007/ops}type") or "").split()
        stack.extend((child, inside) for child in one)
    return False


def _named(drawing):
    """What an SVG is called, by its aria-label, or by the words of its
    <title>, in it or in what it holds: no deeper, so that one drawing in
    another's title costs no more. "" where something else on the page names
    it (aria-labelledby), and None where nothing does."""
    if drawing.get("aria-label"):
        return drawing.get("aria-label")
    for child in drawing:
        if _local(child) == "title":
            words = "".join([child.text or "", *(
                (one.text or "") + (one.tail or "") for one in child)])
            if words.strip():
                return words
    return "" if drawing.get("aria-labelledby") else None


_HEADINGS = {XHTML + f"h{level}": level for level in range(1, 7)}


class Facts:
    """What the copy's pages hold, counted, for what the package document
    may say of them. doubted: the alternative texts a person is asked about
    for what they say (alttext.doubted)."""

    def __init__(self, doubted=()):
        self.doubted = doubted
        self.pages = self.unread = self.words = 0
        self.images = self.undescribed = self.doubtful = 0
        self.formulas = self.videos = self.sounds = self.captioned = 0
        self.embedded = False       # another page, a program, a drawing by script
        self.moves = False          # what may move, flash, or make a sound
        self.headed = self.skips = 0
        self.breaks = 0

    def count(self, root):
        """Count one page of the copy."""
        self.pages += 1
        if root is None:
            self.unread += 1
            return
        level, headed = 0, False
        body = root.find(XHTML + "body")
        self.words += sum(len(piece.split())
                          for piece in (root if body is None else body).itertext())
        for element in root.iter():
            name = _local(element)
            if element.tag in _HEADINGS:
                now, headed = _HEADINGS[element.tag], True
                self.skips += level > 0 and now > level + 1
                level = now
            elif name == "img" or element.tag == SVG + "svg":
                self.images += 1
                said = element.get("alt") if name == "img" else _named(element)
                if element.get("role") not in ("presentation", "none") \
                        and element.get("aria-hidden") != "true":
                    self.undescribed += said is None
                    self.doubtful += alttext.compared(said) in self.doubted
            elif element.tag == MATHML + "math":
                self.formulas += 1
            elif name in ("video", "audio"):
                self.moves = True
                if name == "video":
                    self.videos += 1
                    self.captioned += any(_local(child) == "track"
                                          and child.get("kind") == "captions" for child in element)
                else:
                    self.sounds += 1
            elif name in ("object", "embed", "iframe", "canvas", "applet"):
                self.embedded = self.moves = True
            elif name == "script" and "math" not in (element.get("type") or "") \
                    and "json" not in (element.get("type") or ""):
                self.moves = True
            kinds = (element.get("{http://www.idpf.org/2007/ops}type") or "").split()
            self.breaks += "pagebreak" in kinds or element.get("role") == "doc-pagebreak"
        self.headed += headed

    def described(self):
        """Whether each picture has a text alternative that nobody's asked
        about, or is marked as having nothing to say."""
        return not (self.undescribed or self.doubtful or self.unread)


# --------------------------------------------------------------------------
# the package document
# --------------------------------------------------------------------------

_TAG_END = re.compile(rb"""(?:[^<>"']|"[^"]*"|'[^']*')*>""")


class PackageDocument:
    """A package document's bytes, and where in them what's written goes:
    the metadata's end and the manifest's, by their byte, each <meta>, and
    the prefix its own elements' names have. Raises ValueError where it
    can't be edited as text: another encoding than UTF-8, entities of its
    own, or a shape no EPUB 2 or 3 has."""

    def __init__(self, data):
        self.data, self.edits = data, []
        self.metas = []             # {name, said, start, end, inner} of each
        self.items = {}             # an item's href -> (where its start tag is, its end)
        self.ends = {}              # metadata and manifest: where their end tags are
        self.prefix = ""
        self.old_form = False
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            raise ValueError("it isn't in UTF-8")
        parser = xml.parsers.expat.ParserCreate(namespace_separator=" ")
        parser.namespace_prefixes = True
        path, text, opened = [], [], []

        def start(name, attributes):
            # "address name prefix", or "address name", or "name".
            parts = name.split(" ")
            local = parts[1] if len(parts) > 1 else name
            at = parser.CurrentByteIndex
            path.append(local if parts[0] == OPF else "")
            if path == ["package"] and len(parts) > 2:
                self.prefix = parts[2] + ":"
            if path[1:2] == ["metadata"] and local == "dc-metadata":
                self.old_form = True
            if path == ["package", "metadata", "meta"]:
                opened.append((at, attributes))
                text.clear()
            if path == ["package", "manifest", "item"]:
                self.items[attributes.get("href")] = (at, _TAG_END.match(data, at + 1).end())

        def end(name):
            at = parser.CurrentByteIndex
            if path == ["package", "metadata", "meta"]:
                began, attributes = opened.pop()
                tag_ends = _TAG_END.match(data, began + 1).end()
                empty = at == began
                self.metas.append({
                    "name": attributes.get("property") or attributes.get("name") or "",
                    "refines": attributes.get("refines"),
                    "said": "".join(text).strip() or attributes.get("content") or "",
                    "start": began, "inner": None if empty else (tag_ends, at),
                    "end": tag_ends if empty else data.index(b">", at) + 1})
            if path in (["package", "metadata"], ["package", "manifest"]):
                self.ends[path[1]] = at
            path.pop()

        def characters(piece):
            if opened:
                text.append(piece)

        def declared(_version, encoding, _standalone):
            if encoding and encoding.lower() not in ("utf-8", "us-ascii"):
                raise ValueError("it isn't in UTF-8")

        def typed(_name, _system, _public, has_subset):
            if has_subset:          # before any entity in it is read
                raise ValueError("it declares entities of its own")
        parser.StartElementHandler, parser.EndElementHandler = start, end
        parser.CharacterDataHandler = characters
        parser.XmlDeclHandler, parser.StartDoctypeDeclHandler = declared, typed
        try:
            parser.Parse(data, True)
        except xml.parsers.expat.ExpatError as error:
            raise ValueError(f"it isn't well-formed XML ({error})") from None
        if set(self.ends) != {"metadata", "manifest"} or self.old_form \
                or any(not data.startswith(b"</", at) for at in self.ends.values()):
            raise ValueError("its metadata or its manifest isn't in the form EPUB gives it")

    def said(self, name):
        """What each <meta> of that name says, one that refines another
        aside."""
        return [one["said"] for one in self.metas if one["name"] == name and not one["refines"]]

    def add(self, where, element):
        """An element, as text without a prefix, which has no other inside
        it, at the end of metadata or manifest."""
        at = self.ends[where]
        line = self.data.rfind(b"\n", 0, at) + 1
        indent = self.data[line:at] if not self.data[line:at].strip() else b"  "
        element = re.sub("<(/?)", rf"<\1{self.prefix}", element)
        self.edits.append((at, at, b"  " + element.encode("utf-8") + b"\n" + indent))

    def replace(self, name, value):
        """The text of the first <meta> of that name, value; False where
        there's none with text."""
        for one in self.metas:
            if one["name"] == name and not one["refines"] and one["inner"]:
                self.edits.append((*one["inner"], html.escape(value, quote=False).encode("utf-8")))
                return True
        return False

    def drop(self, name, value):
        """Each <meta> of that name that says value, taken out."""
        found = [one for one in self.metas if one["name"] == name and one["said"] == value]
        for one in found:
            end, begins = one["end"], one["start"]
            while self.data[begins - 1:begins] in (b" ", b"\t"):
                begins -= 1
            if self.data[end:end + 1] == b"\n" and self.data[begins - 1:begins] == b"\n":
                self.edits.append((begins, end + 1, b""))
            else:
                self.edits.append((one["start"], end, b""))
        return bool(found)

    def without_property(self, href, name):
        """An item's properties without one of them."""
        start, end = self.items[href]
        tag = self.data[start:end].decode("utf-8")
        for found in epubsource.ATTRIBUTE.finditer(tag):
            if found.group(1) == "properties":
                rest = html.escape(" ".join(one for one in _attribute(
                    found.group(0), "properties").split() if one != name), quote=True)
                new = tag[:found.start()].rstrip() + (f' properties="{rest}"' if rest else "") \
                    + tag[found.end():]
                self.edits.append((start, end, new.encode("utf-8")))
                return

    def written(self):
        """The document with its edits, or None where they'd leave it no
        XML."""
        pieces, last = [], 0
        for start, end, new in sorted(self.edits, key=lambda edit: edit[:2]):
            pieces += [self.data[last:start], new]
            last = end
        made = b"".join(pieces) + self.data[last:]
        return None if xmltext.ill_formed(made) else made


def claims(facts, package, moving, listed, overlaid):
    """What a count of the copy's pages lets the package document say of
    it: {property: [values]} of schema.org's accessibility vocabulary.
    moving: whether a stylesheet or a picture of the book's may move;
    listed: whether its navigation lists the printed book's pages; overlaid:
    whether it has narration, synchronized with its text."""
    said = {"accessMode": ["textual"] if facts.words or facts.unread else [],
            "accessModeSufficient": [], "accessibilityFeature": [], "accessibilityHazard": []}
    if facts.images or facts.videos or facts.embedded:
        said["accessMode"].append("visual")
    if facts.videos or facts.sounds:
        said["accessMode"].append("auditory")
    complete = facts.described() and not (facts.videos or facts.sounds or facts.embedded)
    enough = "textual" if complete else ",".join(said["accessMode"])
    # A page nobody could read may hold a picture, so a book with one isn't
    # said to need its words alone.
    if complete or enough != "textual":
        said["accessModeSufficient"].append(enough)
    features = said["accessibilityFeature"]
    if package.nav_path or package.ncx_path:
        features.append("tableOfContents")
    if facts.headed and not facts.skips and not facts.unread:
        features.append("structuralNavigation")
    if facts.images and facts.described():
        features.append("alternativeText")
    if facts.formulas:
        features.append("MathML")
    if listed:
        features.append("pageNavigation")
    if facts.breaks:
        features.append("pageBreakMarkers")
    if overlaid:
        features.append("synchronizedAudioText")
    if facts.videos and facts.captioned == facts.videos:
        features.append("closedCaptions")
    # Nothing here can tell whether what moves flashes, or what sounds
    # startles, so anything that may do either is unknown.
    said["accessibilityHazard"].append(
        "unknown" if facts.moves or moving or facts.unread else "none")
    return said


def summary(facts):
    """The accessibility summary, for a book whose publisher gives none: what
    was counted, that a program counted it, and what nobody has done."""
    parts = [alttext.counted(facts.images, facts.undescribed, facts.doubtful)]
    if facts.images and facts.described():
        parts.append("Every image has alternative text or is marked decorative.")
    if facts.unread:
        parts.append(f"The images of {facts.unread} of its {facts.pages} pages couldn't be "
                     "counted.")
    if facts.formulas:
        parts.append("Formulas are MathML.")
    if facts.videos:
        parts.append(f"{facts.captioned} of {facts.videos} "
                     + ("videos have captions." if facts.videos > 1 else "video has captions."))
    parts.append("This was counted by a program, TextbookImprover, and the book hasn't been "
                 "evaluated against an accessibility standard.")
    return " ".join(part for part in parts if part)


def _moment():
    """The run's moment, SOURCE_DATE_EPOCH's where it's set."""
    try:
        return time.gmtime(int(os.environ.get("SOURCE_DATE_EPOCH", "")))
    except (ValueError, OverflowError, OSError):
        return time.gmtime()


def describe(document, version, said, words, language, lacking=False):
    """Write into a package document what claims() and summary() give that
    it doesn't say. Returns what was written, for the report: [(property,
    value)]. A property the publisher gives stays theirs, but that a
    feature they don't list is added, and "alternativeText" taken out
    where a picture has none (lacking). Where one has a text that's only
    doubted, theirs stays: the rules that doubt it can be wrong, and the
    publisher may have looked."""
    added = []

    def add(name, value, attributes=""):
        text = html.escape(value, quote=True)
        document.add("metadata", f'<meta name="{name}" content="{text}"/>' if version == "2"
                     else f'<meta property="{name}"{attributes}>'
                          f'{html.escape(value, quote=False)}</meta>')
        added.append((name, value))
    for name, values in said.items():
        name = "schema:" + name
        already = document.said(name)
        if name == "schema:accessibilityFeature":
            if lacking and document.drop(name, "alternativeText"):
                added.append((name, "alternativeText, taken out"))
            for nothing in ("none", "unknown"):
                if nothing in already and values:
                    document.drop(name, nothing)
            values = [value for value in values if value not in already]
        elif already:
            continue
        for value in values:
            add(name, value)
    if not document.said("schema:accessibilitySummary"):
        # English, in a book that isn't.
        add("schema:accessibilitySummary", words, "" if version == "2" or (
            language or "en").lower().split("-")[0] == "en" else ' xml:lang="en"')
    return added


def dated(document, moment):
    """When the copy was made, in an EPUB 3's package document: (the
    property, what it says), for the report."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", moment)
    if not document.replace("dcterms:modified", now):
        document.add("metadata", f'<meta property="dcterms:modified">{now}</meta>')
    return "dcterms:modified", now


# --------------------------------------------------------------------------
# the copy
# --------------------------------------------------------------------------

class Copy:
    """An EPUB being given back: what changes in it, and what's said of
    it. rows are the report's, (where, what, detail). own: it's a copy the
    run wrote, read again (redated), and not a stranger's file, so it isn't
    asked the unpacker's limits a second time: the publisher's was within
    them, and a member with something taken out of it since can pack
    further than they allow."""

    def __init__(self, upstream, doubted=(), own=False):
        self.upstream, self.rows, self.changed, self.added = upstream, [], {}, {}
        self.doubted = doubted
        self.unscripted = set()
        problem = None if own else unpacking.zip_problem(upstream)
        if problem:
            raise Refused(problem + ", more than an unpacker takes")
        try:
            self.package = epubsource.Package(upstream)
        except bags.Unread as why:
            raise Refused(f"it can't be read as an EPUB: {why}") from None
        package = self.package
        if {path for path, _ in package.spine} & package.locked():
            raise Refused("its pages are encrypted, as a store's DRM leaves them")
        # The pages as the unpacker names them, one it can't read left out
        # before any is named.
        package.spine = [(path, linear) for path, linear in package.spine
                         if path == package.nav_path or not package.unread(path)]
        self.names = epubsource.page_names(package)
        # With the contents page's, which a page's link to the navigation
        # document leads to in the part's folder.
        self.linked = epubsource.page_names(package, contents=True)
        self.version = "2" if package.version.startswith("2") else "3"
        self.title = (package.metadata["title"] or [""])[0]
        self.held = {info.filename for info in package.archive.infolist()}
        # A name that leads out of the folder an archive's unpacked in is no
        # book's, whatever a program that unpacks the copy would do with it.
        self.outside = {name for name in self.held if unpacking.outside_part(name)}
        for name in sorted(self.outside):
            self.say(name[:200], "file-left-out",
                     "its name leads out of the folder a book is unpacked in")

    def say(self, where, what, detail=""):
        self.rows.append((where, what, detail))

    def titles(self, pages):
        """{page's path: the navigation's title for it}, of an entry that
        names where it starts, and not by its file's name alone."""
        found, inside = {}, {}
        for _depth, title, path, fragment in self.package.outline([]):
            if path not in pages or path in found or not title or _is_file_name(title, path):
                continue
            if fragment:
                if path not in inside:
                    inside[path] = epubsource.places_inside(pages[path])
                if fragment in inside[path]:
                    continue
            found[path] = title
        return found

    def read(self):
        """{path: markup} of each page, the navigation document, and any
        other the manifest names that the spine doesn't, as the archive has
        them, and the paths of those that can't be written again: one whose
        letters couldn't all be read."""
        pages, whole = {}, set()
        for path in dict.fromkeys([*self.names, *(
                path for path, kind, _properties in self.package.manifest.values()
                if kind == PAGE_KIND)]):
            try:
                data = self.package.read(path)
            except bags.Unread:
                continue
            markup, why = epubsource.page_text(data)
            pages[path] = markup
            if why and why[0] in ("not-utf-8", "encoding-not-known"):
                whole.add(path)
        return pages, whole

    def title_of(self, path, markup, titles):
        """What a page with no title is called: the navigation's for it,
        else its first heading, else the book's."""
        if titles.get(path):
            return titles[path]
        root = parsed(markup.encode("utf-8"))
        return root is not None and heading_text(root) or self.title

    def write_pages(self, copies, language):
        """Each page the run remediated, in copies under its name, put back,
        with what the book says of it written where it isn't."""
        pages, whole = self.read()
        titles, cover = self.titles(pages), self.package.cover
        for path, original in pages.items():
            name = self.names.get(path)
            markup, new = original, []
            source = os.path.join(copies, name + ".html") if name else None
            if source and os.path.isfile(source):
                with open(source, encoding="utf-8", newline="") as fh:
                    markup, new = epubsource.restore_references(
                        fh.read(), original, path, self.linked, self.package.root,
                        self.package.outside, self.package.nav_path)
            if path in whole:
                self.say(path, "page-left-as-it-was", "some of its characters are in no "
                         "encoding it says, so it can't be written again without losing them")
                continue
            if self.version == "2" and not _ARIA.search(original):
                markup = without_aria(markup)
            markup = language_said(markup, original, language, self.version)
            tags = [_html_tag(markup), _html_tag(original)]
            said = ["its language"] if _languages(tags[0]) != _languages(tags[1]) else []
            if markup.replace(tags[0], tags[1], 1) != original:
                said.insert(0, "what was decided in it")
            for what, change in (
                    ("its title", lambda text: title_said(text, path, self.title_of(
                        path, text, titles))),
                    ("its cover's name", lambda text: cover_said(text, path, cover, self.title))):
                was, markup = markup, change(markup)
                if markup != was:
                    said.append(what)
            if markup == original:
                continue
            data = markup.encode("utf-8")
            was = self.package.read(path)
            why = xmltext.ill_formed(data)
            if why and not xmltext.ill_formed(was):
                self.say(path, "page-left-as-it-was",
                         f"with what was decided in it, it wouldn't be well-formed XML: {why}")
                continue
            self.changed[path] = data
            self.say(path, "page-changed", ", ".join(said))
            if said[-1:] == ["its cover's name"]:
                self.say(cover, "cover-named", self.title)
            for one in dict.fromkeys(new):
                if one not in self.held:
                    self.added.setdefault(one, path)

    def strip(self):
        """What can run taken out of each page the archive has, in the
        reading order or not (--active-content strip), and the manifest's
        word that a page has a script with the page's last. One it can't
        be taken out of stays, and stops the run, which reads the copy
        again. A page the manifest doesn't name is a page all the same to
        whatever opens it, and to the run, which reads the copy's pages by
        their names: left as it was, it stopped a run that had been asked
        to take such things out. Each is read as an EPUB's reader reads
        it, as XML, whatever its name, as well as how its name has a
        browser read it (activecontent.strip_page_bytes' xml)."""
        import activecontent
        files = list(self.package.manifest.values())
        named = {path for path, _kind, _properties in files}
        files += [(path, "", "") for path in sorted(self.held - named - self.outside)]
        for path, kind, properties in files:
            if path not in self.held or not (kind == PAGE_KIND or path.lower().endswith(
                    activecontent.PAGE_EXTENSIONS)):
                continue
            data, taken, _why = activecontent.strip_page_bytes(path, self.content(path),
                                                               xml=True)
            if taken:
                self.changed[path] = data
                self.say(path, "active-content-taken-out", "; ".join(
                    f"{what} ({count})" for what, count, _example in taken))
            if taken and "scripted" in properties:
                self.unscripted.add(path)

    def write_files(self, folder):
        """Each file but a page that the part's folder has with other
        contents, put in its place; and each a page names now that the
        archive hasn't, added. A link in the folder isn't followed, nor a
        path out of it, and a file of another kind than its name or the
        manifest says isn't taken."""
        root = os.path.realpath(folder)
        pages = {*self.names, self.package.nav_path, self.package.ncx_path, self.package.opf_path}

        def local(path):
            """The part's own copy of a file of the archive, or None."""
            place = os.path.join(folder, *epubsource.placed(
                path, self.package.root, self.package.outside).split("/"))
            real = os.path.realpath(place)
            return place if os.path.isfile(place) and real == os.path.join(
                root, os.path.relpath(place, folder)) else None
        for path, kind, _properties in list(self.package.manifest.values()):
            place = local(path) if path in self.held and path not in pages else None
            if not place:
                continue
            if self.same(path, place):
                continue
            with open(place, "rb") as fh:
                data = fh.read()
            if kind.startswith("image/") and epubsource.sniff(data) is None:
                self.say(path, "file-left-as-it-was", "the one in the part's folder is no picture")
                continue
            self.changed[path] = data
            self.say(path, "file-replaced", "by the part's own, which differs")
        for path, page in list(self.added.items()):
            place = local(path)
            kind = mimetypes.guess_type(path)[0] or ""
            if path.lower().endswith(".vtt"):
                kind = "text/vtt"
            if not place or not kind or filekinds.special(place):
                del self.added[path]
                self.say(page, "names-no-file", path)
                continue
            with open(place, "rb") as fh:
                self.changed[path] = fh.read()
            self.added[path] = kind
            self.say(path, "file-added", f"named by {page}")

    def same(self, path, place):
        """Whether a member and a file hold the same bytes."""
        info = self.package.archive.getinfo(path)
        if info.file_size != os.path.getsize(place):
            return False
        with open(place, "rb") as fh:
            try:
                return all(piece == fh.read(len(piece))
                           for piece in bags.member_pieces(self.package.archive, info))
            except bags.UNREAD_ZIP:
                return True         # damaged there: nothing to compare

    def pieces(self, info):
        """A member's bytes in turn, bags.Unread raised, with its name,
        where it's damaged; what goes wrong in writing them isn't its
        fault."""
        try:
            yield from bags.member_pieces(self.package.archive, info)
        except bags.UNREAD_ZIP as error:
            raise bags.Unread(bags.why_unread(error, info.filename)) from None

    def content(self, path):
        """A file's bytes as the copy has them."""
        return self.changed[path] if path in self.changed else self.package.read(path)

    def parsed(self, path):
        """A page as the copy has it, parsed, in whatever encoding it says
        it's in: a parser of its own reads few."""
        return parsed(epubsource.page_text(self.content(path))[0].encode("utf-8"))

    def count(self):
        """(Facts, whether anything beside the pages may move, whether the
        navigation lists printed pages, whether there's narration)."""
        facts, moving = Facts(self.doubted), False
        for path in self.names:
            facts.count(self.parsed(path))
        for path, kind, _properties in self.package.manifest.values():
            if not moving and path in self.held:
                try:
                    moving = may_move(kind, lambda path=path: self.content(path))
                except bags.Unread:
                    moving = True       # nobody can say
        listed = False
        if self.package.nav_path in self.held:
            listed = lists_pages(self.parsed(self.package.nav_path))
        overlaid = any(kind == "application/smil+xml"
                       for _path, kind, _properties in self.package.manifest.values())
        return facts, moving, listed, overlaid

    def write_package(self, language, moment):
        """The package document, saying what the copy supports."""
        path = self.package.opf_path
        try:
            document = PackageDocument(self.package.read(path))
        except (ValueError, bags.Unread) as why:
            self.say(path, "package-left-as-it-was", f"{why}, so its metadata isn't written")
            return
        facts, moving, listed, overlaid = self.count()
        ids = set(self.package.manifest)
        for n, (added, kind) in enumerate(sorted(self.added.items()), 1):
            ident = f"textbookimprover-{n}"
            while ident in ids:
                ident += "x"
            href = quote(posixpath.relpath(added, self.package.root or "."))
            document.add("manifest", f'<item id="{ident}" href="{href}" media-type="{kind}"/>')
        for href in list(document.items):
            named = epubsource.named_by(html.escape(href or ""))
            if named and epubsource.followed(self.package.root, named[0]) in self.unscripted:
                document.without_property(href, "scripted")
        said = describe(document, self.version,
                        claims(facts, self.package, moving, listed, overlaid),
                        summary(facts), language, lacking=facts.undescribed)
        if not said and not self.changed and not self.outside:
            return
        if self.version != "2":
            said.append(dated(document, moment))
        new = document.written()
        if new is None:
            self.say(path, "package-left-as-it-was", "with what's said of the copy in it, it "
                     "wouldn't be well-formed XML, so its metadata isn't written")
            for added in self.added:
                self.changed.pop(added, None)
                self.say(added, "names-no-file", "the package document couldn't be given it")
        elif new != document.data:
            self.changed[path] = new
            for name, value in said:
                self.say(path, "metadata", f"{name}: {value}")

    def save(self, destination, moment):
        """Write the copy: each member where it was, as it was packed, its
        date kept where its bytes are, the mimetype first and stored, and
        one of each name, the last, which is the one a reader reads. The
        publisher's signature of the files, if any changed, is of others,
        and is left out."""
        archive = self.package.archive
        when = max(moment[:6], (1980, 1, 1, 0, 0, 0))
        last = {info.filename: info for info in archive.infolist()}
        members = [info for info in archive.infolist() if last[info.filename] is info]
        for name in sorted({info.filename for info in archive.infolist()
                            if last[info.filename] is not info} - self.outside):
            self.say(name[:200], "file-left-out", "the EPUB holds another of its name after it, "
                     "which is the one a reader reads")
        members.sort(key=lambda info: info.filename != "mimetype")
        signed = SIGNATURES in last
        if signed:
            self.say(SIGNATURES, "signature-left-out", "it signs the files as they were")
        handle, temporary = projectpaths.mkstemp(
            suffix=".epub", dir=os.path.dirname(os.path.abspath(destination)))
        os.close(handle)
        try:
            with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as made:
                for info in members:
                    if info.is_dir() or info.filename in self.outside \
                            or signed and info.filename == SIGNATURES:
                        continue
                    new = zipfile.ZipInfo(info.filename, info.date_time)
                    new.compress_type = zipfile.ZIP_STORED if info.filename == "mimetype" \
                        or info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                    new.external_attr = 0o644 << 16
                    if info.filename in self.changed:
                        new.date_time = when
                        made.writestr(new, self.changed[info.filename])
                        continue
                    new.file_size = info.file_size
                    with made.open(new, "w") as fh:
                        for piece in self.pieces(info):
                            fh.write(piece)
                for path in sorted(self.added):
                    if path in self.changed:
                        made.writestr(zipfile.ZipInfo(path, when), self.changed[path],
                                      zipfile.ZIP_DEFLATED)
        except BaseException:
            os.remove(temporary)
            raise
        projectpaths.as_written(temporary)
        shutil.move(temporary, destination)


def redated(path):
    """An EPUB given back as it was, at path, a file of which is changed
    after all, as pictures' metadata is taken out of every output: dated
    as the copy it is now, and without the publisher's signature, if it
    has one, which is of other files. Returns the report's rows. It's
    opened as the run's own (Copy's own): a drawing that's 4 MB of spaces
    and a script packs 755 times, and 1,005 times with the script out, past
    the 1,000 an unpacker takes of a stranger's zip, and the copy read as
    one was refused (measured, 2026-12-31, dummy bytes)."""
    copy, moment = Copy(path, own=True), _moment()
    place = copy.package.opf_path
    if copy.version != "2":
        try:
            document = PackageDocument(copy.package.read(place))
        except ValueError:
            document = None             # one that couldn't be edited, which was said
        name, now = dated(document, moment) if document else ("", "")
        new = document.written() if document else None
        if new and new != document.data:
            copy.changed[place] = new
            copy.say(place, "metadata", f"{name}: {now}")
    if copy.changed or SIGNATURES in copy.held:
        copy.save(path, moment)
    return copy.rows


def remediated(upstream, folder, copies, destination, language=None, strip=False, doubted=()):
    """Write destination, upstream, an EPUB, given back remediated: folder
    is the part's sources, unpacked from it, and copies the folder the
    run's copies of its pages are in; language the book's, for a page that
    says none, where the book declares one; strip, whether what can run is
    taken out of its pages; doubted, the alternative texts a person is
    asked about (alttext.doubted). Returns (rows, the names of the pages in
    it). Raises Refused where there's no copy to write."""
    moment = _moment()
    copy = Copy(upstream, doubted)
    language = language or (copy.package.metadata["language"] or [None])[0]
    try:
        copy.write_pages(copies, language)
        copy.write_files(folder)
        if strip:
            copy.strip()
        copy.write_package(language, moment)
        if copy.changed or copy.outside:
            copy.save(destination, moment)
        else:
            shutil.copyfile(upstream, destination)
    except bags.Unread as why:
        # A copy of what can be read would be the book without the rest.
        raise Refused(f"a file in it can't be read: {why}") from None
    return copy.rows, set(copy.names.values())

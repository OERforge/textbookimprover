"""
outputcheck.py -- find what is well-formed and wrong in the pages and
EPUBs this pipeline writes, with nothing but the standard library.

The checks are the class of defect that has actually reached this
project's output: a link or fragment that resolves to nothing, an image
with no alt attribute, a heading level that skips, an id used twice, a
table with neither header cells nor a caption, a page with no language
or no title, an EPUB whose manifest and archive disagree. Each is
something a validator would report and no one notices by looking at a
page. And, as a note for a person to judge, media set to start by
itself, which may play sound over a screen reader's speech.

This is not epubcheck, the Nu HTML checker, or Ace, all of which know
their specifications in full and two of which need Java. It is what can
be checked here, every run, on every machine that can run the pipeline.
The findings are a list to work through, not a reason to stop the run.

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

import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from html.entities import entitydefs
from html.parser import HTMLParser
from urllib.parse import parse_qsl, unquote

import bags
import filekinds
import alttext
import epubsource
import limits
import projectpaths
from addresses import urlsplit

# What a link names that isn't a file of the set, a scheme in any case
# ("Http://", as a source typed it) compared lowercased.
EXTERNAL = ("http:", "https:", "mailto:", "tel:", "data:", "javascript:",
            "//")
XHTML = "{http://www.w3.org/1999/xhtml}"


class Finding:
    """One thing wrong: where, which check, and what; and what kind of
    output it's in, "html" or "epub"."""

    __slots__ = ("where", "check", "detail", "kind")

    def __init__(self, where, check, detail, kind="html"):
        self.where, self.check, self.detail, self.kind = where, check, detail, kind

    def row(self):
        return [self.where, self.check, self.detail]


# --------------------------------------------------------------------------
# what a page says about itself
# --------------------------------------------------------------------------

# A layout table, which only lines things up: role="presentation", or
# role="none", ARIA's other name for it. Checked for neither headers nor a
# scroll region, which only a data table needs.
LAYOUT_ROLES = ("presentation", "none")


def is_decorative(attributes):
    """Declared decorative: aria-hidden="true", which is what the filter
    writes, or role="presentation", which it used to and which some
    other pipeline may."""
    return attributes.get("aria-hidden") == "true" \
        or attributes.get("role") == "presentation"


class Page:
    """The facts the checks need from one HTML or XHTML document."""

    def __init__(self, name):
        self.name = name
        self.lang = None
        self.title = None
        self.ids = []               # in document order, duplicates kept
        self.links = []             # href values of <a>
        self.dropped_files = []     # files an EPUB's links named, kept as text
        self.lost_formulas = 0      # MathJax renderings nothing could read
        self.tex_formulas = []      # formulas Pandoc couldn't make MathML of
        self.text_formulas = []     # formulas Pandoc couldn't read, kept as
                                    # their text
        self.scripts = 0            # <script> elements, any of which may
                                    # render TeX the page holds as text
        self.images = []            # (has_alt, alt, decorative, src)
        self.headings = []          # (level, text)
        self.tables = []            # (has_th, has_caption, role, wrapped)
        self.labeled_links = []     # (aria-label, visible text) of <a>
        self.nameless_links = []    # the href of each <a> that has no name
        self.formula_headers = []   # (table number, TeX) of a th holding
                                    # only formulas
        self.presentation = False   # a reveal.js presentation (its div)
        self.autoplays = []         # media set to start by itself (plays_itself)
        # Each video with no captions (text_track): its address, and
        # whether it has subtitles.
        self.uncaptioned = []
        self.parse_error = None
        self.authored = False       # a copy of a page of the book's own


# A player's address asking it to start by itself: autoplay=1 as
# YouTube's, Vimeo's, and Dailymotion's take it, autoPlay=true as Wistia's,
# Kaltura's flashvars[autoPlay], and JW Player's autostart. Unless it asks
# to start muted too (mute=1, muted=1, or Vimeo's background=1), which
# plays no sound.
AUTOPLAY_NAMES = ("autoplay", "autostart")
MUTED_NAMES = ("mute", "muted", "background")
TRUE_VALUES = ("1", "true", "yes", "on")


def _asks_to_play(src):
    """Whether a frame's address asks its player to start by itself, with
    sound (AUTOPLAY_NAMES)."""
    query = urlsplit(src or "").query
    plays = muted = False
    for name, value in parse_qsl(query, keep_blank_values=True):
        name = name.lower().rstrip("]").rsplit("[", 1)[-1]
        if value.strip().lower() in TRUE_VALUES:
            plays = plays or name in AUTOPLAY_NAMES
            muted = muted or name in MUTED_NAMES
    return plays and not muted


def plays_itself(tag, attributes):
    """What a start tag sets to start by itself, sound and all, as a
    finding's detail, or None: a <video> or <audio> with autoplay, a video
    with muted aside, or a frame whose address asks its player to
    (_asks_to_play). WCAG 1.4.2 asks for a way to stop such a sound, which
    a player's own controls may be; a reader hears it over a screen
    reader's speech before finding them, so it's a note, for a person."""
    if tag in ("video", "audio") and "autoplay" in attributes \
            and not (tag == "video" and "muted" in attributes):
        src = attributes.get("src") or ""
        return f"<{tag}>" + (f" {src[:80]}" if src else "")
    if tag == "iframe":
        # A presentation's frame has its address in data-src, loaded when
        # its slide is shown.
        for address in (attributes.get("src"), attributes.get("data-src")):
            if _asks_to_play(address):
                return address[:120]
    return None


def text_track(tag, attributes):
    """The kind of the <track> a start tag is, "captions" or "subtitles",
    which is what one with no kind is; or "" for any other tag or kind.
    Captions are for a reader who can't hear the video, and say its sounds
    and who speaks as well as what's said; subtitles are for one who can
    hear it and doesn't know the language (HTML's definitions of the two),
    so subtitles alone aren't a video's captions, whatever they're in."""
    kind = (attributes.get("kind", "subtitles") or "").lower()
    return kind if tag == "track" and kind in ("captions", "subtitles") else ""


def is_math_span(classes):
    """Pandoc's span around a formula: class "math inline" or "math
    display". Written as MathML, a formula has no such span; it has one
    only when texmath couldn't read its TeX, or under another math method."""
    tokens = (classes or "").split()
    return "math" in tokens and ("inline" in tokens or "display" in tokens)


def is_text_formula(classes):
    """The span Pandoc's HTML reader keeps a formula in when texmath can't
    read its MathML, a script or a fraction of the wrong number of parts
    or an element it doesn't know: class "math" and no other, holding the
    formula's text (pMath, Readers/HTML.hs), with no word of it in the
    run's output. The writer's own spans are "math inline" and "math
    display", and Sphinx's "math notranslate nohighlight"."""
    return (classes or "").split() == ["math"]


MATHML = "{http://www.w3.org/1998/Math/MathML}"
TEX = "application/x-tex"


def header_formula(cell):
    """The TeX of a header cell's formulas, joined, when formulas are all
    it holds ("" when they carry none), or None. NVDA takes a column's
    header from the cell's text in its buffer, where a formula is a single
    space (gecko_ia2.cpp, adobeAcrobat.cpp), so such a header is never
    announced, while words beside a formula are; an image's alt text is
    text there too."""
    words, tex, found = [], [], False

    def visit(element):
        nonlocal found
        tag = element.tag.replace(XHTML, "").replace(MATHML, "")
        if tag == "math":
            found = True
            tex.extend(" ".join("".join(a.itertext()).split())
                       for a in element.iter()
                       if a.tag.replace(MATHML, "") == "annotation"
                       and a.get("encoding") == TEX)
            return
        if tag == "img":
            words.append(element.get("alt") or "")
        words.append(element.text or "")
        for child in element:
            visit(child)
            words.append(child.tail or "")

    visit(cell)
    if found and not "".join(words).strip():
        return " ".join(t for t in tex if t)
    return None


def own_header_cells(table):
    """A table's th elements, not a nested table's."""
    for child in table:
        tag = child.tag.replace(XHTML, "")
        if tag == "table":
            continue
        if tag == "th":
            yield child
        else:
            yield from own_header_cells(child)


def add_formula(page, text):
    """A math span's text, kept when it's TeX between dollar signs, the
    form Pandoc's MathML writer falls back to (Writers/Math.hs,
    mkFallback): MathJax's own form is \\( \\) or \\[ \\], and a
    formula written as MathML has no span at all."""
    text = text.strip()
    if len(text) > 1 and text.startswith("$") and text.endswith("$"):
        page.tex_formulas.append(text)


def add_text_formula(page, text):
    """A formula kept as its text, its spaces evened out; one with no text
    shows nothing."""
    text = " ".join(text.split())
    if text:
        page.text_formulas.append(text)


# The elements that can have a name of their own, and so can give a name to
# the link around them: a drawing, a formula, a player, a frame, a control.
NAMING = ("svg", "math", "object", "video", "audio", "iframe", "canvas", "input", "button")


def names_link(tag, attributes):
    """Whether an element, the link itself or one inside it, can give the
    link a name: it has a label or a title, it's a picture with alt text,
    or it can have a name of its own (NAMING). The answer is yes in any
    doubtful case, so that the check reports a link only if nothing in it
    could be announced."""
    if attributes.get("aria-hidden") == "true":
        return tag == "a"           # a link that's hidden isn't announced
    return tag in NAMING or bool(tag == "img" and (attributes.get("alt") or "").strip()) \
        or any((attributes.get(name) or "").strip()
               for name in ("aria-label", "aria-labelledby", "title"))


def link_named(link):
    """Whether a link's element has text, or an element that can name it
    (names_link). The content of a link inside this one counts for the
    inner link alone, as it does in _Collector. So the time this takes
    grows with the page's length, however deeply its links are nested."""
    todo = [link]
    while todo:
        element = todo.pop()
        tag = element.tag.rsplit("}", 1)[-1]
        if names_link(tag, element.attrib) or (element.text or "").strip():
            return True
        for child in element:
            if (child.tail or "").strip():
                return True
            if child.tag.rsplit("}", 1)[-1] != "a":
                todo.append(child)
    return False


class _Collector(HTMLParser):
    """Tolerant collection from HTML5, where a page need not be XML."""

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.page = page
        self._heading = None
        self._title = None
        self._table = None
        self._link = None
        self._unnamed = None        # the href of the link being read, until
                                    # something in it gives it a name
        self._math = None           # [text parts, depth of spans inside,
                                    # what to do with the text]
        self._header = None         # a th being read: its words, its
                                    # formulas' TeX, and how deep in a math
                                    # element the parser is
        self._video = None          # a video being read: its address, and
                                    # the kinds of its tracks (text_track)

    def _end_link(self):
        """Record the link being read if nothing gave it a name. A link ends
        at its end tag, or, as in a browser, where the next link starts."""
        if self._unnamed is not None:
            self.page.nameless_links.append(self._unnamed)
            self._unnamed = None

    def _end_header(self):
        """A th ends: a formula and nothing else in it is a finding."""
        header, self._header = self._header, None
        if header["found"] and not "".join(header["words"]).strip():
            tex = " ".join(" ".join(t.split()) for t in header["tex"] if t.strip())
            self.page.formula_headers.append((len(self.page.tables) + 1, tex))

    def _read_header(self, tag, a):
        if self._header is not None and tag in ("th", "td", "tr"):
            self._end_header()
        if tag == "th":
            if not (self._table and self._table[2] in LAYOUT_ROLES):
                self._header = {"words": [], "tex": [], "math": 0,
                                "found": False, "annotation": False}
        elif self._header is None:
            return
        elif tag == "math":
            self._header["math"] += 1
            self._header["found"] = True
        elif tag == "annotation" and self._header["math"] and a.get("encoding") == TEX:
            self._header["annotation"] = True
            self._header["tex"].append("")
        elif tag == "img" and not self._header["math"]:
            self._header["words"].append(a.get("alt") or "")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self._read_header(tag, a)
        played = plays_itself(tag, a)
        if played:
            self.page.autoplays.append(played)
        if tag == "video":
            self._video = [a.get("src") or "", set()]
        elif self._video:
            self._video[0] = self._video[0] or (tag == "source" and a.get("src")) or ""
            self._video[1].add(text_track(tag, a))
        if a.get("id"):
            self.page.ids.append(a["id"])
        if tag == "a":
            self._end_link()
            self._unnamed = a.get("href")
        if self._unnamed is not None and names_link(tag, a):
            self._unnamed = None
        if tag == "span" and self._math is not None:
            self._math[1] += 1
        elif tag == "span" and is_math_span(a.get("class")):
            self._math = [[], 0, add_formula]
        elif tag == "span" and is_text_formula(a.get("class")):
            self._math = [[], 0, add_text_formula]
        if tag == "script":
            self.page.scripts += 1
        if tag == "div" and "reveal" in (a.get("class") or "").split():
            self.page.presentation = True
        if tag == "html":
            self.page.lang = a.get("lang") or a.get("xml:lang")
        elif tag == "title":
            self._title = []
        elif tag == "a" and a.get("href") is not None:
            self.page.links.append(a["href"])
            if a.get("aria-label") is not None:
                self._link = [a["aria-label"], []]
        elif tag == "span" and a.get("data-file"):
            self.page.dropped_files.append(a["data-file"])
        elif tag == "span" and "math-lost" in (a.get("class") or "").split():
            self.page.lost_formulas += 1
        elif tag == "img":
            self.page.images.append(("alt" in a, a.get("alt") or "",
                                     is_decorative(a), a.get("src", "")))
            # An image's alt text is part of a heading's accessible name,
            # so a heading holding only a described image isn't empty.
            if self._heading is not None:
                self._heading[1].append(" " + (a.get("alt") or "") + " ")
            if self._link is not None:
                self._link[1].append(" " + (a.get("alt") or "") + " ")
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._heading = [int(tag[1]), []]
        elif tag == "div" and "table-wrapper" in (a.get("class") or ""):
            self._in_wrapper = True
        elif tag == "table":
            self._table = [False, False, a.get("role"),
                           getattr(self, "_in_wrapper", False), False]
        elif tag == "th" and self._table:
            self._table[0] = True
        elif tag == "td" and self._table:
            self._table[4] = True
        elif tag == "caption" and self._table:
            self._table[1] = True

    def handle_endtag(self, tag):
        if tag == "video" and self._video:
            if "captions" not in self._video[1]:
                self.page.uncaptioned.append((self._video[0], "subtitles" in self._video[1]))
            self._video = None
        if self._header is not None:
            if tag == "annotation":
                self._header["annotation"] = False
            elif tag == "math" and self._header["math"]:
                self._header["math"] -= 1
            elif tag in ("th", "tr", "thead", "tbody", "tfoot", "table"):
                self._end_header()
        if tag == "span" and self._math is not None:
            if self._math[1]:
                self._math[1] -= 1
            else:
                self._math[2](self.page, "".join(self._math[0]))
                self._math = None
        if tag == "a":
            self._end_link()
        if tag == "a" and self._link is not None:
            self.page.labeled_links.append((self._link[0], " ".join(
                "".join(self._link[1]).split())))
            self._link = None
        elif tag == "title" and self._title is not None:
            self.page.title = " ".join("".join(self._title).split())
            self._title = None
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self._heading:
            level, parts = self._heading
            self.page.headings.append((level, " ".join(
                "".join(parts).split())))
            self._heading = None
        elif tag == "table" and self._table:
            self.page.tables.append(tuple(self._table))
            self._table = None
            self._in_wrapper = False

    def handle_data(self, data):
        if data.strip():
            self._unnamed = None
        if self._header is not None:
            if not self._header["math"]:
                self._header["words"].append(data)
            elif self._header["annotation"]:
                self._header["tex"][-1] += data
        if self._math is not None:
            self._math[0].append(data)
        if self._title is not None:
            self._title.append(data)
        if self._heading:
            self._heading[1].append(data)
        if self._link is not None:
            self._link[1].append(data)


def read_html(name, markup):
    page = Page(name)
    collector = _Collector(page)
    try:
        collector.feed(markup)
        collector.close()
    except Exception as exc:          # html.parser is lenient; be safe
        page.parse_error = str(exc)
    return page


def shown(element):
    """An element's text as it reads on screen, each image's alt text in
    its place, as the HTML collector gathers a link's."""
    parts = [element.text or ""]
    for child in element:
        if child.tag.replace(XHTML, "") == "img":
            parts.append(" " + (child.get("alt") or "") + " ")
        else:
            parts.append(shown(child))
        parts.append(child.tail or "")
    return "".join(parts)


def read_xhtml(name, markup):
    """Strict: an EPUB's content documents must be XML. One that isn't is
    read as HTML for what it holds, and says why it isn't. A character's
    name HTML has (&nbsp;) is one an EPUB 2's page may use, its document
    type naming the DTD that defines it, which nothing here reads; a page
    with no such document type may not, and the parser says so."""
    parser = ET.XMLParser()
    parser.entity.update(entitydefs)
    try:
        root = ET.fromstring(markup, parser)
    except ET.ParseError as exc:
        page = read_html(name, markup)
        page.parse_error = str(exc)
        return page
    page = Page(name)
    xml_lang = "{http://www.w3.org/XML/1998/namespace}lang"
    page.lang = root.get("lang") or root.get(xml_lang)
    for el in root.iter():
        tag = el.tag.replace(XHTML, "")
        if el.get("id"):
            page.ids.append(el.get("id"))
        played = plays_itself(tag, el.attrib)
        if played:
            page.autoplays.append(played)
        if tag == "video":
            inner = [(i.tag.replace(XHTML, ""), i.attrib) for i in (el, *el)]
            kinds = {text_track(name, a) for name, a in inner}
            if "captions" not in kinds:
                page.uncaptioned.append((next((
                    a["src"] for name, a in inner
                    if name in ("video", "source") and a.get("src")), ""), "subtitles" in kinds))
        if tag == "title" and page.title is None:
            page.title = " ".join("".join(el.itertext()).split())
        elif tag == "a" and el.get("href") is not None:
            page.links.append(el.get("href"))
            if not link_named(el):
                page.nameless_links.append(el.get("href"))
            if el.get("aria-label") is not None:
                page.labeled_links.append((el.get("aria-label"), " ".join(shown(el).split())))
        elif tag == "span" and el.get("data-file"):
            page.dropped_files.append(el.get("data-file"))
        elif tag == "span" and "math-lost" in (el.get("class") or "").split():
            page.lost_formulas += 1
        elif tag == "span" and is_math_span(el.get("class")):
            add_formula(page, "".join(el.itertext()))
        elif tag == "span" and is_text_formula(el.get("class")):
            add_text_formula(page, "".join(el.itertext()))
        elif tag == "script":
            page.scripts += 1
        elif tag == "img":
            page.images.append(("alt" in el.attrib, el.get("alt") or "",
                                is_decorative(el.attrib), el.get("src", "")))
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            alts = " ".join(i.get("alt") or "" for i in el.iter()
                            if i.tag.replace(XHTML, "") == "img")
            page.headings.append((int(tag[1]), " ".join(
                ("".join(el.itertext()) + " " + alts).split())))
        elif tag == "table":
            if el.get("role") not in LAYOUT_ROLES:
                for cell in own_header_cells(el):
                    tex = header_formula(cell)
                    if tex is not None:
                        page.formula_headers.append((len(page.tables) + 1, tex))
            has_th = any(c.tag.replace(XHTML, "") == "th" for c in el.iter())
            has_caption = any(c.tag.replace(XHTML, "") == "caption"
                              for c in el.iter())
            has_td = any(c.tag.replace(XHTML, "") == "td" for c in el.iter())
            page.tables.append((has_th, has_caption, el.get("role"), None, has_td))
    return page


# --------------------------------------------------------------------------
# the checks
# --------------------------------------------------------------------------

def check_page(page, findings):
    """Everything about one page that needs no other page."""
    where = page.name
    for name in page.dropped_files:
        findings.append(Finding(where, "link-to-file-dropped", name))
    if page.lost_formulas:
        findings.append(Finding(where, "formula-lost",
                                f"{page.lost_formulas} formula(s)"))
    # A formula shown as its TeX, unless a script on the page may be there
    # to render it: Pandoc couldn't convert it, and says so only in a
    # warning among the run's output.
    if not page.scripts:
        for tex in page.tex_formulas:
            findings.append(Finding(where, "formula-shown-as-tex",
                                    tex if len(tex) <= 80 else tex[:79] + "\u2026"))
        # And one Pandoc couldn't read from its MathML, kept as its text,
        # the parts of a fraction or a script run together, of which
        # Pandoc says nothing at all.
        for text in page.text_formulas:
            findings.append(Finding(where, "formula-kept-as-text",
                                    text if len(text) <= 80 else text[:79] + "\u2026"))
    if page.parse_error:
        findings.append(Finding(where, "not-well-formed", page.parse_error))
    for played in page.autoplays:
        findings.append(Finding(where, "media-autoplay", played))
    for src, subtitled in page.uncaptioned:
        findings.append(Finding(where, "media-no-captions", (src[:120] or "<video>") + (
            " (subtitles alone)" if subtitled else "")))
    if not page.lang:
        findings.append(Finding(where, "no-lang",
                                "the html element declares no language"))
    if not page.title:
        findings.append(Finding(where, "no-title", "the page has no title"))
    # A title that is the page's file name, as one with no heading of its
    # own gets: OpenIntro Statistics's chapters were titled ch_intro_to_data
    # while their headings sat inside a box. Only a name that reads as one,
    # with an underscore, a hyphen, a dot, or a capital inside a word, and
    # that no H1 says, as a page named for its heading does (Self-Assessment).
    stem = os.path.splitext(os.path.basename(where))[0]
    if page.title and page.title == stem and " " not in stem \
            and re.search(r"[_.\-]|[a-z][A-Z]", stem) \
            and not any(level == 1 and text == page.title for level, text in page.headings):
        findings.append(Finding(where, "title-is-file-name", page.title))
    seen = set()
    for identifier in page.ids:
        if identifier in seen:
            findings.append(Finding(where, "duplicate-id", identifier))
        seen.add(identifier)
        if any(c.isspace() for c in identifier):
            findings.append(Finding(where, "invalid-id", identifier))
    for has_alt, alt, decorative, src in page.images:
        if not has_alt:
            findings.append(Finding(where, "image-without-alt", src))
        elif not alt.strip() and not decorative and not page.authored:
            findings.append(Finding(where, "image-empty-alt-not-decorative",
                                    src))
        elif alt_is_file_name(alt, src):
            findings.append(Finding(where, "image-alt-is-file-name",
                                    f"{src}: {alt!r}"))
        elif not decorative:
            # By the rules a deck's pictures are judged by (alttext.py).
            found = alttext.problem(alt, limit=None)
            if found:
                findings.append(Finding(where, "image-alt-" + found[0], f"{src}: {alt!r}" + (
                    f" ({found[1]})" if found[0] == "placeholder" else "")))
    for label, text in page.labeled_links:
        # WCAG 2.5.3: a speech user says what's on screen, so the name has
        # to contain it. An aria-label replaces the name a link's text
        # would give it. Text used as a symbol, with no letter or digit in
        # it (a note's way back, ↩︎), isn't a visible label to the
        # criterion (W3C's Understanding 2.5.3), and its name says what it
        # does: notes.py names it "Back to reference 1".
        if text and any(unicodedata.category(c)[0] in "LN" for c in text) \
                and text.casefold() not in " ".join(label.split()).casefold():
            findings.append(Finding(where, "link-label-without-text",
                                    f"{text[:60]!r} named {label[:80]!r}"))
    for href in page.nameless_links:
        findings.append(Finding(where, "link-without-text", href[:200]))
    last = 0
    for level, text in page.headings:
        if not text:
            findings.append(Finding(where, "empty-heading", f"h{level}"))
        if last and level > last + 1:
            findings.append(Finding(where, "heading-skips-level",
                                    f"h{last} to h{level}: {text}"))
        last = level
    for index, (has_th, has_caption, role, wrapped, has_td) in enumerate(page.tables, 1):
        if role in LAYOUT_ROLES:
            continue
        if not has_th and not has_caption:
            findings.append(Finding(where, "table-without-headers-or-caption",
                                    f"table {index}"))
        # Every cell a header: a table with no body, as Pandoc's reader
        # made one whose <thead> held every row before htmlrepair.py gave
        # it one, which an accessibility checker reports.
        if has_th and not has_td:
            findings.append(Finding(where, "table-without-data-cells",
                                    f"table {index}"))
        if wrapped is False:
            # The filter's own invariant, checked on the output: a data
            # table sits in the focusable scroll region (WCAG 1.4.10).
            findings.append(Finding(where, "table-not-in-scroll-region",
                                    f"table {index}"))
    # A header cell holding only a formula: right as it stands, but NVDA
    # announces no header on moving into its column (heard so in a browser
    # and in Acrobat), and words beside the formula it does.
    for index, tex in page.formula_headers:
        findings.append(Finding(where, "table-header-is-formula",
                                f"table {index}: {tex}" if tex else f"table {index}"))


def route(page, fragment):
    """A link's fragment as an id: in a reveal.js presentation, a link
    within it is reveal.js's route, #/ and the id of what it shows (and
    perhaps a step, #/name/2), as Pandoc's writer writes one so a browser
    doesn't scroll the slides to it; a route of numbers names a slide by
    its place, and needs no id (None)."""
    if not page.presentation or not fragment.startswith("/"):
        return fragment
    name = fragment[1:].split("/")[0]
    return None if re.fullmatch(r"[\d/]*", fragment[1:]) else name


def check_links(pages, findings, base_of=None):
    """Every internal link resolves to a file in the set, and every
    fragment to an id in that file."""
    ids = {page.name: set(page.ids) for page in pages.values()}
    for page in pages.values():
        for href in page.links:
            if href.lower().startswith(EXTERNAL) or not href:
                continue
            target, _, fragment = href.partition("#")
            if not target:
                fragment = route(page, fragment)
            target = unquote(target)
            if target:
                here = posixpath.dirname(page.name)
                name = posixpath.normpath(posixpath.join(here, target))
                if name not in ids:
                    # A file that isn't a page -- a PDF or Word file a
                    # page offers -- counts when it's on disk: page names
                    # are paths from where the run works.
                    if os.path.isfile(name):
                        continue
                    findings.append(Finding(page.name, "link-to-missing-file",
                                            href))
                    continue
            else:
                name = page.name
            if fragment and not names_id(fragment, ids[name]):
                findings.append(Finding(page.name, "link-to-missing-fragment",
                                        href))


def names_id(fragment, ids):
    """Whether a link's fragment names one of ids, as a browser finds it:
    as written, else percent-decoded (HTML's "find a potential indicated
    element"), so #caf%C3%A9 names the id café."""
    return fragment in ids or unquote(fragment) in ids


def check_shared_alt(pages, findings, locate, identity):
    """One alt text on different images among pages checked together
    (image-alt-shared, a note): an img's alt that no other check names,
    and that an img showing another image has too. locate(page, src) is
    the image's key, its file, and identity(key) what tells two apart,
    its bytes' digest, so two files holding one picture are one
    (alttext.shared). An image in a data: address or at another site is
    its address."""
    items, places = [], []
    for page in pages.values():
        for has_alt, alt, decorative, src in page.images:
            if not has_alt or decorative or not alt.strip() or alt_is_file_name(alt, src) \
                    or alttext.problem(alt, limit=None):
                continue
            local = src and not src.lower().startswith(EXTERNAL)
            items.append((locate(page, src) if local else src, alt))
            places.append((page.name, src, alt))
    said = set()
    for index, others in sorted(alttext.shared(items, identity).items()):
        where, src, alt = places[index]
        if (where, src) not in said:
            said.add((where, src))
            findings.append(Finding(where, "image-alt-shared", "%s: %r (%s)" % (
                src, alt, alttext.shared_reason(others))))


def unopened(path):
    """Why the file at path, one a check was given by name, can't be
    checked, or None: it isn't there, or can't be opened."""
    if not os.path.exists(path):
        return "it's a link to nothing" if os.path.islink(path) else "there's no such file"
    # A pipe opens, and never ends where nobody writes to it.
    special = filekinds.special(path)
    if special:
        return special
    if os.path.isfile(path):
        try:
            with open(path, "rb"):
                pass
        except OSError as error:
            return f"it can't be opened ({error.strerror or error})"
    return None


def page_name(path):
    """A page as findings name it: by its path below the working
    directory, so a run with several targets can tell print/tables.html
    from tables.html, and a page elsewhere by its file name alone."""
    relative = os.path.relpath(path)
    return relative.replace(os.sep, "/") if not relative.startswith("..") \
        else os.path.basename(path)


def check_html_files(paths, documents=None, authored=()):
    """The pages a run wrote, checked as a set so links between them
    count. Names are the file names, so a link to another page is
    resolved among them. documents: {path: name} of the document each
    page is part of, a deck's in a run of decks, within which one alt
    text on different images is looked for; the pages are one without
    it. authored: those of the pages that are copies of the book's own,
    where an empty alt is the author's word that a picture is decorative,
    as HTML has it, and not one a conversion lost."""
    findings = []
    pages, folders, parts = {}, {}, {}
    for path in paths:
        name = page_name(path)
        with open(path, encoding="utf-8", errors="replace") as fh:
            pages[name] = read_html(name, fh.read())
        pages[name].authored = path in authored
        folders[name] = os.path.dirname(os.path.abspath(path))
        parts.setdefault((documents or {}).get(path, ""), {})[name] = pages[name]
    for page in pages.values():
        check_page(page, findings)
    check_links(pages, findings)
    for part in parts.values():
        check_shared_alt(
            part, findings,
            lambda page, src: os.path.normpath(os.path.join(
                folders[page.name], unquote(urlsplit(src).path))),
            lambda key: alttext.digest(key, key))
    return findings


# --------------------------------------------------------------------------
# an EPUB
# --------------------------------------------------------------------------

OPF_NS = "{http://www.idpf.org/2007/opf}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"


def epub_documents(path):
    """An EPUB's XHTML content documents, as entries of its archive: the
    manifest's, in the order of its spine, then the rest (the navigation
    document among them, unless the spine has it). Nothing for an EPUB
    whose package can't be read, which check_epub reports."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(bags.utf8_names(archive).namelist())
            container = ET.fromstring(bags.read_member(archive, "META-INF/container.xml"))
            rootfile = container.find(
                ".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
            opf_name = rootfile.get("full-path") if rootfile is not None else None
            if not opf_name or opf_name not in names:
                return []
            opf = ET.fromstring(bags.read_member(archive, opf_name))
    except (LookupError, ET.ParseError, ValueError, *bags.UNREAD_ZIP):
        return []
    opf_dir = posixpath.dirname(opf_name)
    manifest = {}
    for item in opf.iter(OPF_NS + "item"):
        href = posixpath.normpath(posixpath.join(opf_dir, unquote(item.get("href", ""))))
        if item.get("media-type") == "application/xhtml+xml" and href in names:
            manifest[item.get("id")] = href
    spine = [manifest[ref.get("idref")] for ref in opf.iter(OPF_NS + "itemref")
             if ref.get("idref") in manifest]
    rest = [href for href in manifest.values() if href not in spine]
    return list(dict.fromkeys(spine + rest))


def check_epub(path, authored=False):
    """What an EPUB's own archive, package, and pages show wrong. One that
    can't be read as a zip, or a member of which can't be, is that one
    finding, so that an audit of a folder goes on to its other files.
    authored: whether it's a copy of a publisher's own (check_html_files)."""
    try:
        findings = _epub_findings(path, authored)
    except bags.UNREAD_ZIP as exc:
        if isinstance(exc, OSError):
            raise
        findings = [Finding(os.path.basename(path), "not-a-zip", str(exc))]
    for finding in findings:
        finding.kind = "epub"
    return findings


def _epub_findings(path, authored=False):
    findings = []
    where = os.path.basename(path)
    with zipfile.ZipFile(path) as archive:
        names = bags.utf8_names(archive).namelist()
        infos = archive.infolist()
        if not names or names[0] != "mimetype":
            findings.append(Finding(where, "mimetype-not-first",
                                    "the first entry must be mimetype"))
        elif infos[0].compress_type != zipfile.ZIP_STORED:
            findings.append(Finding(where, "mimetype-compressed", ""))
        elif bags.read_member(archive, "mimetype") != b"application/epub+zip":
            findings.append(Finding(where, "mimetype-wrong",
                                    bags.read_member(archive, "mimetype")[:40].decode(
                                        "ascii", "replace")))
        try:
            container = ET.fromstring(bags.read_member(archive, "META-INF/container.xml"))
        except (LookupError, ET.ParseError) as exc:     # none there, or in no known encoding
            return findings + [Finding(where, "no-container", str(exc))]
        rootfile = container.find(
            ".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
        opf_name = rootfile.get("full-path") if rootfile is not None else None
        if not opf_name or opf_name not in names:
            return findings + [Finding(where, "no-package-document",
                                       str(opf_name))]
        try:
            opf = ET.fromstring(bags.read_member(archive, opf_name))
        except (LookupError, ET.ParseError) as exc:
            return findings + [Finding(opf_name, "not-well-formed", str(exc))]
        opf_dir = posixpath.dirname(opf_name)

        metadata = opf.find(OPF_NS + "metadata")
        for element in ("title", "identifier", "language"):
            if metadata is None or metadata.find(DC_NS + element) is None \
                    or not (metadata.find(DC_NS + element).text or "").strip():
                findings.append(Finding(opf_name, "no-dc-" + element, ""))
        # An EPUB 2 gives its metadata a name and its content.
        props = {m.get("property") or m.get("name") for m in (metadata or []) if m.tag
                 == OPF_NS + "meta"}
        for wanted in ("schema:accessMode", "schema:accessModeSufficient",
                       "schema:accessibilityFeature",
                       "schema:accessibilityHazard",
                       "schema:accessibilitySummary"):
            if wanted not in props:
                findings.append(Finding(opf_name, "no-accessibility-metadata",
                                        wanted))

        manifest = {}
        for item in opf.iter(OPF_NS + "item"):
            href = posixpath.normpath(posixpath.join(opf_dir,
                                                     unquote(item.get("href",
                                                                      ""))))
            manifest[item.get("id")] = (href, item.get("media-type", ""),
                                        item.get("properties", ""))
            if href not in names:
                findings.append(Finding(opf_name, "manifest-item-missing",
                                        item.get("href", "")))
        listed = {h for h, _, _ in manifest.values()}
        for name in names:
            if name in ("mimetype", opf_name) or name.startswith("META-INF/"):
                continue
            if name not in listed:
                findings.append(Finding(where, "file-not-in-manifest", name))
        if not any("nav" in p.split() for _, _, p in manifest.values()) \
                and not opf.get("version", "").startswith("2"):
            findings.append(Finding(opf_name, "no-nav-document", ""))
        for ref in opf.iter(OPF_NS + "itemref"):
            if ref.get("idref") not in manifest:
                findings.append(Finding(opf_name, "spine-idref-unknown",
                                        ref.get("idref", "")))

        pages = {}
        for name, media, _ in manifest.values():
            if media == "application/xhtml+xml" and name in names:
                # In the encoding it says it's in, as a reader takes it.
                pages[name] = read_xhtml(name, epubsource.page_text(
                    bags.read_member(archive, name))[0])
                pages[name].authored = authored
        for page in pages.values():
            check_page(page, findings)
        # Links may also point at non-XHTML files (images, CSS); those
        # count as files without ids.
        all_files = {n: set() for n in names}
        all_files.update({n: set(p.ids) for n, p in pages.items()})
        check_links_among(pages, all_files, findings)
        members = set(names)

        def identity(key):
            if key not in members:
                return key
            try:
                return hashlib.sha256(bags.read_member(archive, key)).hexdigest()
            except Exception:       # a damaged member; the archive's checks name it
                return key
        check_shared_alt(
            pages, findings,
            lambda page, src: posixpath.normpath(posixpath.join(
                posixpath.dirname(page.name), unquote(urlsplit(src).path))),
            identity)
    return findings


def check_links_among(pages, files, findings):
    for page in pages.values():
        for href in page.links:
            if href.lower().startswith(EXTERNAL) or not href:
                continue
            target, _, fragment = href.partition("#")
            target = unquote(urlsplit(target).path)
            if target:
                name = posixpath.normpath(posixpath.join(
                    posixpath.dirname(page.name), target))
                if name not in files:
                    findings.append(Finding(page.name, "link-to-missing-file",
                                            href))
                    continue
            else:
                name = page.name
            if fragment and not names_id(fragment, files[name]):
                findings.append(Finding(page.name, "link-to-missing-fragment",
                                        href))


def summarize(findings):
    """check -> count, most frequent first."""
    counts = {}
    for finding in findings:
        counts[finding.check] = counts.get(finding.check, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


def alt_is_file_name(alt, src):
    """True when the alt text says only what the file is called
    (alttext.is_file_name, which the report of a run's pictures uses too)."""
    return alttext.is_file_name(alt, src)


# Kept for callers that only have a regex to hand: what a check name means.
DESCRIPTIONS = {
    "link-to-missing-file": "a link names a file that is not in the set",
    "link-to-missing-fragment": "a link's #fragment matches no id",
    "image-without-alt": "an img element has no alt attribute",
    "link-label-without-text":
        "a link's aria-label doesn't contain its visible text (WCAG 2.5.3)",
    "link-without-text":
        "a link has no text and no picture with alt text, so nothing describes where it goes",
    "image-empty-alt-not-decorative":
        "alt is empty but the image is not marked aria-hidden=\"true\"",
    "image-alt-is-file-name": "an img's alt repeats its file name, or holds a file name or "
                              "extension",
    "image-alt-placeholder": "an img's alt says nothing: punctuation, a word such as "
                             "\"image\", a camera's name for a file, a default name",
    "image-alt-auto-generated": "an img's alt is a description Office generated",
    "image-alt-page-title": "an img's alt looks copied from a web page with the picture",
    "image-alt-credit": "an img's alt is only a credit: who made the picture, its license, "
                        "or where it's from",
    "image-alt-shared": "one alt text on different images",
    "heading-skips-level": "a heading is more than one level below the last",
    "empty-heading": "a heading with no text",
    "duplicate-id": "an id used more than once in one document",
    "invalid-id": "an id containing whitespace, which no id may",
    "table-without-headers-or-caption":
        "a data table with no th and no caption",
    "table-not-in-scroll-region":
        "a data table outside the focusable scroll wrapper (HTML pages)",
    "table-without-data-cells":
        "a data table whose every cell is a header (th), with no body",
    "no-lang": "the html element declares no language",
    "no-title": "no title element, or an empty one",
    "title-is-file-name": "the page's title is its file's name",
    "not-well-formed": "the document could not be parsed",
    "formula-shown-as-tex": "a formula Pandoc couldn't convert, shown as its TeX",
    "formula-kept-as-text": "a formula Pandoc couldn't read from its MathML, kept as its text",
    "table-header-is-formula":
        "a header cell holding only a formula, which NVDA doesn't announce as its column's header",
}


# --------------------------------------------------------------------------
# the full validators, when they are installed
# --------------------------------------------------------------------------
#
# epubcheck and the Nu HTML checker know their specifications in full and
# need Java, so they are optional: found through an environment variable
# naming the jar, or a command on the path, and skipped otherwise. Their
# findings are folded into the same report in the same shape, with the
# tool's own message id as the check name, so one file lists everything.

VALIDATORS = {
    "epubcheck": ("EPUBCHECK_JAR", "epubcheck"),
    "vnu": ("VNU_JAR", "vnu"),
    # veraPDF installs a launcher script, not a jar, so its variable names
    # the script (VERAPDF=/opt/verapdf/verapdf).
    "verapdf": ("VERAPDF", "verapdf"),
}


def find_validator(name):
    """The command to run, as a list, or None.

    An environment variable naming the tool wins (EPUBCHECK_JAR, VNU_JAR,
    VERAPDF); otherwise a command of that name on the path, which is what
    a package manager's epubcheck provides. A jar is run with java; any
    other file the variable names is run as it is.
    """
    variable, command = VALIDATORS[name]
    named = os.environ.get(variable, "").strip()
    if named:
        if not os.path.isfile(named):
            return None
        if named.lower().endswith(".jar"):
            return (["java"] + limits.java_options() + ["-jar", named]
                    if shutil.which("java") else None)
        return [named]
    found = shutil.which(command)
    return [found] if found else None


def run_epubcheck(command, path):
    """epubcheck's messages as findings, or a finding that it failed."""
    findings = []
    with projectpaths.TemporaryDirectory() as work:
        report = os.path.join(work, "epubcheck.json")
        try:
            subprocess.run(command + ["--json", report, path],
                           capture_output=True, text=True, timeout=600,
                           env=limits.java_environment())
            with open(report, encoding="utf-8") as fh:
                result = json.load(fh)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            return [Finding(os.path.basename(path), "epubcheck:failed",
                            str(exc), "epub")]
    for message in result.get("messages", []):
        severity = str(message.get("severity", "")).upper()
        if severity not in ("FATAL", "ERROR", "WARNING"):
            continue
        locations = message.get("locations") or [{}]
        for location in locations[:5]:
            where = location.get("path") or os.path.basename(path)
            line = location.get("line")
            detail = message.get("message", "")
            if line and line > 0:
                detail = f"line {line}: {detail}"
            findings.append(Finding(where, f"epubcheck:{message.get('ID')}",
                                    f"{severity.lower()}: {detail}", "epub"))
    return findings


def run_vnu(command, paths):
    """The Nu HTML checker's errors and warnings as findings, in order of
    page, line, and column, since it checks pages side by side and gives
    their messages in whatever order they're found.

    Its "info" messages -- Pandoc's trailing slashes on void elements,
    mostly -- are counted, not listed; they change nothing for a reader.
    """
    if not paths:
        return [], 0
    try:
        # --stdout: the checker writes its report to stderr otherwise,
        # where Java's own notices ("Picked up JAVA_TOOL_OPTIONS") land
        # too. The report is the first { onward, whatever precedes it.
        result = subprocess.run(
            command + ["--format", "json", "--stdout", "--exit-zero-always"]
            + paths, capture_output=True, text=True, timeout=600,
            env=limits.java_environment())
        text = result.stdout if "{" in result.stdout else result.stderr
        parsed = json.loads(text[text.index("{"):])
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        detail = str(exc)
        if isinstance(exc, ValueError):
            # The tool crashed before reporting. Its exception line says
            # why -- a Java too old for it, a jar that is not a jar -- so
            # that is what to show, in full. The JVM's own notes of its
            # options say nothing of that, and are longer than what's
            # shown of anything else.
            output = "\n".join(
                line for line in (result.stdout + result.stderr).splitlines()
                if not limits.JVM_NOTE.match(line))
            crash = next((line for line in output.splitlines()
                          if "Exception" in line or "Error" in line), "")
            detail = ("the checker produced no report; it said: "
                      + (crash.strip() or repr(output[:200])))
        return [Finding("", "vnu:failed", detail)], 0
    found, infos = [], 0
    for message in parsed.get("messages", []):
        kind = message.get("type")
        if kind == "error":
            check = "vnu:error"
        elif message.get("subType") == "warning":
            check = "vnu:warning"
        else:
            infos += 1
            continue
        where = os.path.basename(message.get("url", "").replace("file:", ""))
        line = message.get("lastLine")
        detail = message.get("message", "")
        if line:
            detail = f"line {line}: {detail}"
        place = tuple(value if isinstance(value, int) else 0 for value in (
            line, message.get("lastColumn"), message.get("firstLine", line),
            message.get("firstColumn")))
        found.append(((where,) + place + (check, detail), Finding(where, check, detail)))
    found.sort(key=lambda item: item[0])
    return [finding for _key, finding in found], infos


def run_validators(pages, epubs):
    """Run whichever of the two is installed. Returns (findings, notes),
    notes being one line per tool saying whether it ran."""
    findings, notes = [], []
    if epubs:
        command = find_validator("epubcheck")
        if command:
            for path in epubs:
                findings += run_epubcheck(command, path)
            notes.append(f"epubcheck ran on {len(epubs)} EPUB(s).")
        else:
            notes.append("epubcheck not found (set EPUBCHECK_JAR, or put "
                         "epubcheck on the path); skipped.")
    if pages:
        command = find_validator("vnu")
        if command:
            found, infos = run_vnu(command, pages)
            findings += found
            if any(f.check == "vnu:failed" for f in found):
                notes.append("The Nu HTML checker was found but failed to "
                             "run; see vnu:failed in the report (it needs "
                             "Java 17 or later).")
            else:
                notes.append(f"The Nu HTML checker ran on {len(pages)} "
                             "page(s)"
                             + (f"; {infos} informational message(s) not "
                                "listed." if infos else "."))
        else:
            notes.append("The Nu HTML checker not found (set VNU_JAR, or "
                         "put vnu on the path); skipped.")
    return findings, notes

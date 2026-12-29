"""
pptxremediate.py -- write a person's decisions about a PowerPoint deck
into a copy of it, and change nothing else.

What's written is each a decision from a sidecar, never a guess, as
docxremediate.py does for Word:

- alt text into a picture's or object's description (`descr`), and
  `[decorative]` as PowerPoint's decorative mark, which also clears the
  description. A picture is found by its image's SHA-256, so one row
  covers every copy of an image, on every slide and on the layouts and
  masters; an object with no image (a chart, SmartArt, an embedded
  object, a group, a shape) by its slide and shape id, as a copy of a
  picture can be too, cropped to show another part of its image;
- a table's header row and column, PowerPoint's firstRow and firstCol,
  for the table whose content hash the sidecar names, its blank rows at
  the top (pptxparse.Table.blank_rows) deleted first, so that the value
  is the headers of the rows left, as the page has them;
- a title for a slide that has none: the heading the slide shows made its
  title in place, its look kept, as PowerPoint's Set as Slide Title makes
  it (pptxtitle.py), when the title is that heading's text, or that text
  with a number added, as " (2)" is, which goes after its last run;
  otherwise placed above the slide, where it's read and not seen, as
  PowerPoint's own Add Hidden Slide Title does, an empty title
  placeholder taking the text and moving above the slide;
- a title for a slide whose title another slide has, in its place on the
  slide: what's added to the old title, as " (2)" is, goes after its last
  run, in that run's formatting;
- a slide's reading order, the shapes at the top of its tree put in the
  order given, unless that would draw two that overlap the other way
  round (pptxorder.py);
- a bare link's ScreenTip, from the bare-links sidecar's Title, and its
  Replacement as its text, and as its address when it's an address;
- each equation's characters, with math.repair_equations, as
  docxremediate.py repairs a Word file's, since PowerPoint's equations are
  the same Office math, except that a bar written as an upper limit stays
  one, a macron in place of an en dash: NVDA reads a deck's equations by
  their characters, and the limit's macron was the only bar it read; an
  equation a row of math-keep.csv names, by its TeX, as deckrun gives it,
  or by the line it's written out in (equation_text), stays as it was;
- the deck's language (lib/languages.py), on text that declares none; and,
  when languages.csv's row or a producer's property gives the deck
  another language than its own runs do, that one in their place: its
  default text style's, its masters', and every run's that said the
  language the deck's own was, so a passage marked in a third keeps it;
- the title in the file's core properties, when they have none;
- another font in place of one a license restricts, or one named for
  replacing, and the restricted font's embedded files taken out
  (pptxfonts.py);
- and, where the fonts or the titles change, the lists of the fonts the
  deck uses and of its slides' titles that PowerPoint keeps in the
  file's extended properties (docProps/app.xml), as the copy has them.

And two repairs, which lose nothing, of XML PowerPoint can't read as
written, both of which Pandoc's PowerPoint writer leaves: a shape element
with nothing in it is taken out, which stopped PowerPoint opening a deck,
and a prefix used without its namespace declared is declared on the
part's root, where PowerPoint had repaired the deck by removing content.
Each was confirmed in PowerPoint on a deck with that repair alone.

The XML is edited as text, never parsed and written again, and every part
not changed is copied byte for byte. A shape in mc:AlternateContent is
edited in both its Choice and its Fallback, which carry the same id.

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
import html
import os
import unicodedata
import posixpath
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, OrderedDict

import bags
import docxremediate
import languages
import pptxcheck
import pptxfonts
import pptxorder
import pptxparse
import pptxtitle
import sidecars
import projectpaths

DECORATIVE_EXT = ('<a:ext uri="%s"><adec:decorative xmlns:adec="%s" val="1"/></a:ext>'
                  % (pptxparse.DECORATIVE_URI, pptxparse.NS["adec"]))
# A start tag's attributes, quoted values allowed to hold ">", which XML
# permits and not every writer escapes.
ATTRS = r"((?:\s+[\w:.-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)\s*"


def start_tag(name):
    return re.compile(r"<%s%s(/?)>" % (re.escape(name), ATTRS))


CNVPR = start_tag("p:cNvPr")
TBLPR = start_tag("a:tblPr")
TR = start_tag("a:tr")
GRAPHIC_FRAME = re.compile(r"<p:graphicFrame(?=[\s>/])")
# A namespace a part declares, a table row's height, and a frame's
# height (its p:xfrm's a:ext cy, read no further than its end or another
# p:xfrm's opening; one written as one tag has none).
XMLNS = re.compile(r"""\sxmlns:([\w.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
ROW_HEIGHT = re.compile(r"""\sh\s*=\s*["'](\d+)["']""")
FRAME_EXT = re.compile(r"<p:xfrm\b[^<>]*(?<!/)>(?:(?!</p:xfrm>|<p:xfrm\b).)*?"
                       r"""<a:ext\b[^<>]*?\scy\s*=\s*["'](\d+)["']""", re.S)
# A shape with nothing in it, as Pandoc writes one for a field its layout
# has no placeholder for: written as one tag, or holding white space
# alone. A part's tags are read in turn (_without_empty_shapes), since a
# group emptied by taking out its shapes is empty too, and a pass taken
# again until nothing changed cost the square of a stranger's shapes
# nested in each other (a page's raw OpenXML in a note, 32,000 deep, 54
# seconds).
EMPTY_SHAPE = re.compile(r"<p:(sp|pic|graphicFrame|grpSp|cxnSp)%s(?:/>|>\s*</p:\1\s*>)" % ATTRS)
EMPTY_SHAPE_TAG = re.compile(r"<p:(sp|pic|graphicFrame|grpSp|cxnSp)%s(/?)>" % ATTRS)
SHAPE_OPENING = re.compile(r"<p:(sp|pic|graphicFrame|grpSp|cxnSp)(?=[\s/>])")
SHAPE_CLOSING = re.compile(r"</p:(sp|pic|graphicFrame|grpSp|cxnSp)\s*>")
TAG = re.compile(r"<[^<>]*>")
HEADERS = ("first-row", "first-column", "both", "none")
# As the header pre-pass reads a book's sidecar (table-headers.py): two
# other names for values, and two that leave a table to a person.
HEADER_ALIASES = {"matrix": "both", "grid": "none"}
HEADER_RESERVED = ("manual", "list")


# --------------------------------------------------------------------------
# keys
# --------------------------------------------------------------------------

def current_umask():
    """The process's umask, which can only be read by setting it."""
    mask = os.umask(0o022)
    os.umask(mask)
    return mask


def deck_name(path):
    """A deck's name in its sidecar keys: its file's name without .pptx,
    as it is. A key is text in a CSV, not a path, so nothing in a name
    has to be made safe; made safe as a page's name is, "Week 1" and
    "Week-1" were one deck, and a name in another script none at all."""
    return os.path.splitext(os.path.basename(path))[0].strip()


def image_key(digest, deck=None):
    """An image's key: any deck's copy, or one deck's."""
    key = "media/" + pptxparse.short_hash(digest)
    return deck + "/" + key if deck else key


def object_key(deck, slide, shape):
    return "%s/slide-%s/shape-%s" % (deck, slide.slide_id, shape.id)


def slide_key(deck, slide):
    return "%s/slide-%s" % (deck, slide.slide_id)


# The first cell of a report's header row, which pasting its rows into a
# sidecar again and again carries along each time.
HEADER_CELLS = {"image", "key", "slide", "label", "table", "file", "url", "list"}


def sidecar_rows(path):
    """A sidecar's rows by position, the key first and the value second,
    a header row anywhere skipped, as the filter reads every sidecar."""
    if not path or not os.path.exists(path):
        return
    with sidecars.opened(path) as fh:
        for row in sidecars.csv_rows(fh):
            if not row or not row[0].strip() or row[0].strip().lower() in HEADER_CELLS:
                continue
            yield [c.strip() for c in row] + ["", ""]


def alt_rows(path):
    """{key without extension: alt, None for decorative, or "" to keep
    what the deck has} from an image-alt sidecar. A blank Alt is a
    person's review, as it is for a book's image: checked, and fine as it
    is, so it's decided and not reported again."""
    found = {}
    for row in sidecar_rows(path):
        image, alt = row[0], " ".join(row[1].split())
        key = image if "/slide-" in image else os.path.splitext(image)[0]
        found[key] = None if sidecars.is_decorative(alt) else alt
    return found


def header_rows(path, unknown=None):
    """{table key: first-row, first-column, both, none, or "" to leave
    the table as it is} from a table-headers sidecar, its other names for
    values read as the header pre-pass reads them. Every row is a
    decision, as it is for a book's table: a blank value, manual, list,
    and a value this version doesn't know (added to unknown) all leave
    the table alone, and none of them sends it back to the report."""
    found = {}
    for row in sidecar_rows(path):
        key, value = row[0], row[1].lower()
        value = HEADER_ALIASES.get(value, value)
        if value and value not in HEADERS and value not in HEADER_RESERVED \
                and unknown is not None:
            unknown.add(row[1])
        found[key] = value if value in HEADERS else ""
    return found


def title_rows(path):
    """{slide key: title} from a slide-titles sidecar, and {deck: title}
    for a row keyed on a deck's name alone (deck_name(), which holds no
    slash, so no slide's key is one): the title its outputs and its copy's
    properties take, or "" for a blank row, which keeps the deck's own.
    A slide's blank row is no row."""
    found = {}
    for row in sidecar_rows(path):
        title = clean_title(row[1])
        if title or "/" not in row[0]:
            found[row[0]] = title
    return found


# The bidirectional embeddings, overrides, and isolates, which reorder
# what a title shows.
BIDI_CONTROLS = re.compile("[\u202a-\u202e\u2066-\u2069]")


def clean_title(text):
    """A title as a stranger's deck or a person's sidecar gives it, made
    one line of text: control characters and bidirectional controls out,
    and the characters XML can't hold (U+FFFE, U+FFFF, a lone surrogate),
    which a person's sidecar can give and would leave the copy's
    properties unreadable; its spaces collapsed."""
    text = BIDI_CONTROLS.sub("", text or "")
    text = "".join(" " if unicodedata.category(c) == "Cc" else c for c in text
                   if c not in "\ufffe\uffff" and unicodedata.category(c) != "Cs")
    return " ".join(text.split())


def deck_title(titles, deck):
    """The title the slide-titles sidecar gives a deck, keyed on its name;
    None where it gives none or keeps the deck's own."""
    return titles.get(deck) or None


def order_rows(path, bad=None):
    """{slide key: [shape ids], or [] to leave the slide's order as it
    is} from a reading-order sidecar. An order that isn't a list of ids
    (bad, a list, is told the key and what isn't an id) leaves its slide
    alone, as a blank one does; either is a decision, and isn't reported
    again."""
    found = {}
    for row in sidecar_rows(path):
        try:
            found[row[0]] = pptxorder.parse_order(row[1])
        except ValueError as exc:
            found[row[0]] = []
            if bad is not None:
                bad.append((row[0], str(exc)))
    return found


# The kinds a drawn-lists sidecar's row can make a list.
LIST_KINDS = ("bulleted", "numbered")


def list_rows(path, bad=None):
    """{list key (its first item's shape, object_key()): (item ids, kind,
    mark ids)} from a drawn-lists sidecar, read by position (List, Items,
    Kind, Marks): a list drawn with marks (pptxcheck.drawn_lists), its
    items the text boxes it reads as one list's items, in order, and its
    marks the shapes or numbers it leaves out. A blank Items, or one that
    isn't a list of ids, or a kind that isn't one (bad, a list, is told
    the key and why), leaves the slide as it is, as a decision, and isn't
    reported again."""
    found = {}
    for row in sidecar_rows(path):
        row = row + [""] * 4
        kind = row[2].strip().lower() or "bulleted"
        try:
            items, marks = pptxorder.parse_order(row[1]), pptxorder.parse_order(row[3])
        except ValueError as exc:
            found[row[0]] = ([], kind, [])
            if bad is not None:
                bad.append((row[0], "%r isn't a shape id" % str(exc)))
            continue
        if kind not in LIST_KINDS:
            found[row[0]] = ([], kind, [])
            if bad is not None:
                bad.append((row[0], "%r isn't a kind of list (%s)" % (kind, ", ".join(LIST_KINDS))))
            continue
        found[row[0]] = (items, kind, marks)
    return found


def link_rows(path):
    """{address: (replacement, title)} from a bare-links sidecar, read by
    position (URL, Replacement, Title), as the filter reads it. Every row
    is a decision: a blank one keeps its link as it is."""
    found = {}
    for row in sidecar_rows(path):
        found[row[0]] = (" ".join(row[1].split()), " ".join(row[2].split()))
    return found


def decided_links(links):
    """The addresses a copy's bare links can have that the sidecar
    decided: each row's, and each address it replaces one with."""
    return set(links) | {r for r, _title in links.values() if sidecars.is_address(r)}


def slide_orders(orders, deck):
    """One deck's orders, by its slides' ids, as pptxcheck.check() takes
    them."""
    prefix = deck + "/slide-"
    return {key[len(prefix):]: ids for key, ids in orders.items()
            if key.startswith(prefix) and ids}


def decision(alts, deck, slide, shape):
    """(found, alt, None for decorative, or "" to keep what it has) for a
    shape: its own row, else its image's, this deck's first. A video's or
    a sound's image is only what stands for it, one loudspeaker for all a
    deck's sounds, so its row isn't taken over alt text the shape has."""
    keys = []
    # The most particular row wins: this shape's own, then its image's in
    # this deck, then its image's anywhere.
    if slide is not None and shape.id:
        keys.append(object_key(deck, slide, shape))
    if shape.image and shape.image[1] and not (shape.media and (shape.descr or "").strip()):
        keys += [image_key(shape.image[1], deck), image_key(shape.image[1])]
    for key in keys:
        if key in alts:
            value = alts[key]
            return True, None if value is None or sidecars.is_decorative(value) else value
    return False, None


# --------------------------------------------------------------------------
# edits, as text
# --------------------------------------------------------------------------

# The characters XML 1.0 has no place for, which a description pasted
# from elsewhere can carry: a part holding one isn't XML at all.
NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _text(value):
    """Text for an element's content."""
    return html.escape(NOT_XML.sub("", value), quote=False)


def _attr(value):
    """Text for an attribute's value, in double quotes."""
    return (html.escape(NOT_XML.sub("", value), quote=True)
            .replace("\n", "&#xA;").replace("\r", "&#xD;").replace("\t", "&#x9;"))


def _set_attr(attrs, name, value):
    """A start tag's attributes with one set (None removes it), in either
    kind of quotes. The new value is given as a function, never as a
    replacement template, so a backslash in it is a backslash."""
    pattern = re.compile(r"""\s%s\s*=\s*(?:"[^"]*"|'[^']*')""" % re.escape(name))
    if value is None:
        return pattern.sub("", attrs)
    written = ' %s="%s"' % (name, _attr(value))
    if pattern.search(attrs):
        return pattern.sub(lambda _match: written, attrs, count=1)
    return attrs + written


# Where an attribute's text says id="...", at each place it does.
ID_AT = re.compile(r'(?=\sid="([^"]*)")')
CNVPR_CLOSE = "</p:cNvPr>"
FRAME_CLOSE = "</p:graphicFrame>"


def _shape_index(xml, only=None):
    """{id: [(start, end, attrs, self_closing, frame)]} of every p:cNvPr
    whose attributes' text says id="the id", Choice and Fallback alike, in
    order, as _cnvpr_spans() finds each id's; frame, (start, end) of the
    p:graphicFrame started last before it, while it's open there, its end
    where its end tag starts, or None. Read in one pass, every
    shape's at once: read again for each shape decided, a slide's 4,000
    shapes given alt text cost a slides run 27 seconds, and 4,000 tables
    given headers 103. only: the one id wanted, when only one is."""
    frames = [m.start() for m in GRAPHIC_FRAME.finditer(xml)]
    frame_closes = [m.start() for m in re.finditer(re.escape(FRAME_CLOSE), xml)]
    closes = [m.start() for m in re.finditer(re.escape(CNVPR_CLOSE), xml)]
    index, needle = {}, None if only is None else 'id="%s"' % only
    for match in CNVPR.finditer(xml):
        if needle is not None and needle not in match.group(1):
            continue
        ids = list(OrderedDict.fromkeys(m.group(1) for m in ID_AT.finditer(match.group(1))
                                        if only is None or m.group(1) == only))
        if not ids:
            continue
        end = match.end()
        if not match.group(2):
            at = bisect.bisect_left(closes, end)
            end = closes[at] + len(CNVPR_CLOSE) if at < len(closes) else end
        span = (match.start(), end, match.group(1), bool(match.group(2)),
                _frame_at(frames, frame_closes, match.start()))
        for shape_id in ids:
            index.setdefault(shape_id, []).append(span)
    return index


def _frame_at(frames, closes, start):
    """(start, end) of the p:graphicFrame started last before start, when
    it's open there, from where frames start and end, or None."""
    at = bisect.bisect_left(frames, start) - 1
    if at < 0 or bisect.bisect_left(closes, frames[at]) < bisect.bisect_left(closes, start):
        return None
    end = bisect.bisect_left(closes, start)
    return (frames[at], closes[end]) if end < len(closes) else None


def _cnvpr_spans(xml, shape_id):
    """(start, end, attrs, self_closing) of every p:cNvPr with an id,
    Choice and Fallback alike."""
    return [span[:4] for span in _shape_index(xml, str(shape_id)).get(str(shape_id), [])]


def _edited(xml, edits):
    """(xml, Counter of the edits made, by their keys): edits, (start, end,
    text, key) of the text xml had there, each made but one that overlaps
    one made before it, as no two of a shape's elements do; all in one
    pass, never the part copied for each."""
    out, at, made = [], 0, Counter()
    for start, end, text, key in sorted(edits, key=lambda e: (e[0], e[1])):
        if start < at:
            continue
        out += [xml[at:start], text]
        at = end
        made[key] += 1
    return "".join(out) + xml[at:], made


def _rewrite_cnvpr(element, alt, decorative):
    """A p:cNvPr element with its description set and the decorative
    mark added or removed."""
    match = CNVPR.match(element)
    attrs, closing = match.group(1), match.group(2)
    attrs = _set_attr(attrs, "descr", None if decorative else alt)
    inner = "" if closing else element[match.end():-len("</p:cNvPr>")]
    inner = re.sub(r'<a:ext uri="%s">.*?</a:ext>' % re.escape(pptxparse.DECORATIVE_URI),
                   "", inner, flags=re.S)
    inner = re.sub(r"<a:extLst>\s*</a:extLst>|<a:extLst/>", "", inner)
    if decorative:
        # cNvPr's own extension list is its last child; a link's, inside
        # a:hlinkClick before it, isn't the shape's.
        if inner.rstrip().endswith("</a:extLst>"):
            at = inner.rindex("</a:extLst>")
            inner = inner[:at] + DECORATIVE_EXT + inner[at:]
        else:
            inner += "<a:extLst>" + DECORATIVE_EXT + "</a:extLst>"
    if inner:
        return "<p:cNvPr%s>%s</p:cNvPr>" % (attrs, inner)
    return "<p:cNvPr%s/>" % attrs


def set_alt(xml, shape_id, alt, decorative):
    """xml with a shape's description and mark set; (xml, count)."""
    xml, made, _tables = edit_shapes(xml, {str(shape_id): (alt, decorative)})
    return xml, made[str(shape_id)]


# A tag of a part's XML: a comment, a processing instruction, or CDATA
# (group 2 None), or an element's start or end tag (group 1 "/"), empty
# when group 3 is "/".
XML_TAG = re.compile(r"<!--.*?-->|<\?.*?\?>|<!\[CDATA\[.*?\]\]>|<(/?)([\w.-]+(?::[\w.-]+)?)"
                     + ATTRS + r"(/?)>", re.S)
# A character of an element's text or an attribute's value as the XML has
# it: a reference, or one character.
CHARACTER = re.compile(r"&(?:#[0-9]+|#x[0-9a-fA-F]+|[A-Za-z]+);|[^&]", re.S)
DESCR = re.compile(r"""\sdescr\s*=\s*(?:"([^"]*)"|'([^']*)')""")
EN_DASH, MINUS_SIGN = "\u2013", "\u2212"


def paragraph_texts(xml):
    """For each a:p of a part, in document order, the spans (start, end)
    of its runs' and fields' text, each a:t of an a:r or an a:fld that's
    the paragraph's own child, which is what the reading reads as its
    words (pptxsource.Reader.pieces); an equation's text, a fallback's,
    isn't among them. None where the part's tags don't nest."""
    out, stack = [], []
    for match in XML_TAG.finditer(xml):
        name = match.group(2)
        if name is None:
            continue
        if match.group(1):
            if not stack or stack[-1][0] != name:
                return None
            _name, start = stack.pop()
            if start is not None:
                out[-1].append((start, match.start()))
            continue
        if name == "a:p":
            out.append([])
        own = (name == "a:t" and len(stack) >= 2 and stack[-1][0] in ("a:r", "a:fld")
               and stack[-2][0] == "a:p")
        if not match.group(4):
            stack.append((name, match.end() if own else None))
    return None if stack else out


def _dashes(xml, start, end):
    """The spans of the en dashes between start and end of xml, written as
    a character or as a reference."""
    return [m.span() for m in CHARACTER.finditer(xml, start, end)
            if html.unescape(m.group(0)) == EN_DASH]


def set_minus_signs(xml, wanted, expected):
    """xml with en dashes made minus signs in its paragraphs: wanted,
    {n: (the en dashes to make signs, counted from 1, how many the
    paragraph has)} for the part's n-th a:p in document order, which is
    where the reading found them; expected, how many a:p the part's parse
    has, which the text's must match, and each paragraph's en dashes the
    reading's, else that paragraph is left as it is. (xml, made, left)."""
    asked = sum(len(ordinals) for ordinals, _total in wanted.values())
    texts = paragraph_texts(xml)
    if texts is None or len(texts) != expected:
        return xml, 0, asked
    spans = []
    for n, (ordinals, total) in wanted.items():
        if n >= len(texts):
            continue
        found = [span for start, end in texts[n] for span in _dashes(xml, start, end)]
        if len(found) == total:
            spans += [found[k - 1] for k in ordinals if 1 <= k <= total]
    xml = _edited(xml, [(start, end, MINUS_SIGN, None) for start, end in spans])[0]
    return xml, len(spans), asked - len(spans)


def set_description_minus(xml, shape_id, ordinals, total):
    """xml with en dashes made minus signs in a shape's description, in its
    Choice and its Fallback alike, where it has total of them, counted
    from 1 as the reading has its alt text; (xml, how many made in one)."""
    xml, made = set_descriptions_minus(xml, {str(shape_id): (ordinals, total)})
    return xml, made[str(shape_id)]


def set_descriptions_minus(xml, wanted):
    """set_description_minus() for each shape of wanted, {shape id:
    (ordinals, total)}, in one pass: (xml, {shape id: how many made in
    one})."""
    index = _shape_index(xml, next(iter(wanted)) if len(wanted) == 1 else None)
    edits, made = [], Counter()
    for shape_id, (ordinals, total) in wanted.items():
        for start, _end, _attrs, _closing, _frame in index.get(shape_id, []):
            tag = CNVPR.match(xml, start)
            value = DESCR.search(xml, tag.start(1), tag.end(1)) if tag else None
            if value is None:
                continue
            group = 1 if value.group(1) is not None else 2
            found = _dashes(xml, value.start(group), value.end(group))
            if len(found) != total:
                continue
            chosen = [found[k - 1] for k in ordinals if 1 <= k <= total]
            edits += [(a, b, MINUS_SIGN, shape_id) for a, b in chosen]
            made[shape_id] = max(made[shape_id], len(chosen))
    return _edited(xml, edits)[0], made


def _declared(xml):
    """{prefix: namespace} of what a part declares, the first of each."""
    declared = {}
    for match in XMLNS.finditer(xml):
        declared.setdefault(match.group(1), match.group(2) if match.group(2) is not None
                            else match.group(3))
    return declared


def _blank_tr(row, declared):
    """Whether a table row's XML holds nothing, as pptxparse.blank_row says
    of it, the row read with the namespaces its part declares (_declared);
    a row that can't be read holds something."""
    wrapped = "<row %s>%s</row>" % (" ".join('xmlns:%s="%s"' % (prefix, html.escape(uri))
                                             for prefix, uri in declared.items()), row)
    try:
        tr = ET.fromstring(wrapped).find(pptxparse.q("a:tr"))
    except ET.ParseError:
        return False
    return tr is not None and pptxparse.blank_row(tr)


def delete_blank_rows(xml, shape_id, count):
    """xml with a table's first count rows deleted, its blank rows
    (pptxparse.Table.blank_rows), and its frame made as much shorter as
    their heights say, their cells' color and borders with them: in every
    copy of the frame, Choice and Fallback, or, should one not have them
    blank, or no row after them, in none. A row's height of 0, which some
    writers give every row, says nothing, and a copy whose rows say one
    gives it to them all: PowerPoint's Choice may have 0 where its
    Fallback has the heights. Returns (xml, the rows deleted from the
    table, count or 0, and why none were, or None)."""
    xml, _made, tables = edit_shapes(xml, tables={str(shape_id): (None, count)})
    deleted, why, _n = tables[str(shape_id)]
    return xml, deleted, why


def set_headers(xml, shape_id, headers):
    """xml with a table's firstRow and firstCol as decided: the value is
    the table's headers, whole, so each sets both of PowerPoint's
    checkboxes, Header Row and First Column."""
    xml, _made, tables = edit_shapes(xml, tables={str(shape_id): (headers, 0)})
    return xml, tables[str(shape_id)][2]


def _blank_rows_edits(xml, spans, count, declared):
    """(edits, rows deleted, why none were) for delete_blank_rows(), on a
    shape's spans (_shape_index())."""
    copies = []
    for start, _end, _attrs, _closing, frame in spans:
        if frame is None:
            continue
        table = start_tag("a:tbl").search(xml, start, frame[1])
        if table is None or table.group(2):
            return [], 0, "a copy of its frame holds no table"
        rows = []
        for tr in TR.finditer(xml, table.end(), frame[1]):
            close = xml.find("</a:tr>", tr.end(), frame[1])
            if tr.group(2) or close < 0:
                return [], 0, "a copy of its frame has a row that can't be read"
            rows.append((tr.start(), close + len("</a:tr>"), tr.group(1)))
            if len(rows) > count:
                break
        if not all(_blank_tr(xml[a:b], declared) for a, b, _ in rows[:count]):
            return [], 0, ("a copy of its frame, its Choice or its Fallback, has something in "
                           "those rows")
        if len(rows) <= count:
            return [], 0, ("a copy of its frame, its Choice or its Fallback, has no row after "
                           "them")
        height = sum(int(h) for _, _, attrs in rows[:count] for h in ROW_HEIGHT.findall(attrs))
        copies.append((frame, rows[0][0], rows[count - 1][1], height))
    height = max((copy[3] for copy in copies), default=0)
    edits = []
    for (frame_start, _frame_end), cut_start, cut_end, _height in copies:
        edits.append((cut_start, cut_end, ""))
        ext = FRAME_EXT.search(xml, frame_start, cut_start)
        if ext and height and int(ext.group(1)) > height:
            edits.append((ext.start(1), ext.end(1), str(int(ext.group(1)) - height)))
    return edits, count if copies else 0, None


def _headers_edits(xml, spans, headers):
    """(edits, copies changed) for set_headers(), on a shape's spans."""
    row = "1" if headers in ("first-row", "both") else None
    column = "1" if headers in ("first-column", "both") else None
    edits = []
    for _start, end, _attrs, _closing, frame in spans:
        if frame is None:
            continue
        frame_end = frame[1]
        table = start_tag("a:tbl").search(xml, end, frame_end)
        if table is None or table.group(2):
            continue
        match = TBLPR.search(xml, table.end(), frame_end)
        if match is None or xml[table.end():match.start()].strip():
            # No table properties, which come first in a table when there
            # are any: they're added, with the flags decided.
            flags = (' firstRow="1"' if row else "") + (' firstCol="1"' if column else "")
            if flags:
                edits.append((table.end(), table.end(), "<a:tblPr%s/>" % flags))
            continue
        attrs = _set_attr(_set_attr(match.group(1), "firstRow", row), "firstCol", column)
        edits.append((match.start(), match.end(), "<a:tblPr%s%s>" % (attrs, match.group(2))))
    return edits, len(edits)


# Why a table decided isn't written when another table decided names its
# frame, which no deck's table does: each would be edited over the other.
SHARED_FRAME = "a copy of its frame holds another table's id too"


def edit_shapes(xml, alts=None, tables=None):
    """xml with shapes' descriptions and tables as decided, each shape
    found by its id, Choice and Fallback alike, all in one pass over the
    part (_shape_index(), _edited()). alts: {shape id: (alt, decorative)},
    as set_alt() takes them. tables: {shape id: (headers or None, blank
    rows)}, as set_headers() and delete_blank_rows() take them, the rows
    deleted first and the headers set only when they are, or there are
    none to delete; a frame two tables' ids name, which no deck's table
    has, is left as it is (SHARED_FRAME). Returns (xml, {shape id:
    descriptions set}, {shape id: (rows deleted, why none were, headers
    set)})."""
    alts, tables = alts or {}, tables or {}
    ids = set(alts) | set(tables)
    index = _shape_index(xml, next(iter(ids)) if len(ids) == 1 else None)
    edits, done = [], {}
    for shape_id, (alt, decorative) in alts.items():
        edits += [(start, end, _rewrite_cnvpr(xml[start:end], alt, decorative), shape_id)
                  for start, end, _attrs, _closing, _frame in index.get(shape_id, [])]
    claimed = Counter(frame for shape_id in tables
                      for frame in {span[4] for span in index.get(shape_id, [])} if frame)
    declared = _declared(xml) if any(count for _headers, count in tables.values()) else {}
    for shape_id, (headers, count) in tables.items():
        spans = index.get(shape_id, [])
        if any(claimed[span[4]] > 1 for span in spans if span[4]):
            done[shape_id] = (0, SHARED_FRAME, 0)
            continue
        found, deleted, why = _blank_rows_edits(xml, spans, count, declared) if count \
            else ([], 0, None)
        if count and not deleted:
            done[shape_id] = (0, why, 0)
            continue
        set_, n = _headers_edits(xml, spans, headers) if headers else ([], 0)
        edits += [edit + ((shape_id, "table"),) for edit in found + set_]
        done[shape_id] = (deleted, why, n)
    xml, made = _edited(xml, edits)
    return xml, Counter({shape_id: made[shape_id] for shape_id in alts}), done


def _title_run(title, language):
    lang = ' lang="%s"' % _attr(language) if language else ""
    return '<a:r><a:rPr%s dirty="0"/><a:t>%s</a:t></a:r>' % (lang, _text(title))


def _fill_title(shape, off, run):
    """An empty title placeholder's XML, from its cNvPr to its end, with
    the title's run in it and its position above the slide."""
    sppr = start_tag("p:spPr").search(shape)
    if sppr is not None and sppr.group(2):
        shape = shape[:sppr.start()] + "<p:spPr%s>%s</p:spPr>" % (sppr.group(1), off) \
            + shape[sppr.end():]
    elif sppr is not None:
        close = shape.find("</p:spPr>", sppr.end())
        xfrm = re.compile(r"<a:xfrm\b[^>]*?(?:/>|>.*?</a:xfrm>)", re.S)
        found = xfrm.search(shape, sppr.end(), close)
        if found:
            shape = shape[:found.start()] + off + shape[found.end():]
        else:
            # the position comes first in spPr
            shape = shape[:sppr.end()] + off + shape[sppr.end():]
    empty = re.compile(r"<a:p>(\s*(?:<a:pPr\b[^>]*/>)?)(\s*(?:<a:endParaRPr\b[^>]*/>)?)\s*</a:p>"
                       r"|<a:p\s*/>")
    if empty.search(shape):
        return empty.sub(lambda m: "<a:p>%s%s%s</a:p>" % (m.group(1) or "", run, m.group(2) or ""),
                         shape, count=1)
    if "</p:txBody>" in shape:
        return shape.replace("</p:txBody>", "<a:p>%s</a:p></p:txBody>" % run, 1)
    body = "<p:txBody><a:bodyPr/><a:lstStyle/><a:p>%s</a:p></p:txBody>" % run
    # the text body before the shape's own extension list, its last child
    if shape.rstrip().endswith("</p:extLst>"):
        at = shape.rindex("<p:extLst")
        return shape[:at] + body + shape[at:]
    return shape + body


def add_title(xml, slide, title, width, language):
    """xml with a title read but not seen: an empty title placeholder
    filled and moved above the slide, or a new one there."""
    height = pptxparse.EMU_PER_INCH // 2
    off = '<a:xfrm><a:off x="0" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>' % (
        -2 * height, width or 9144000, height)
    shapes = list(slide.all_shapes())
    empty = next((s for s in shapes if s.is_title and not s.text.strip()), None)
    if empty is not None and empty.id and [s.id for s in shapes].count(empty.id) == 1:
        spans = _cnvpr_spans(xml, empty.id)
        for start, _end, _attrs, _closing in reversed(spans):
            sp_end = xml.find("</p:sp>", start)
            if sp_end < 0:
                continue
            xml = xml[:start] + _fill_title(xml[start:sp_end], off,
                                            _title_run(title, language)) + xml[sp_end:]
        if spans:
            return xml, 1
    ids = [int(i) for i in re.findall(r'<p:cNvPr\b[^>]*?\sid="(\d+)"', xml)]
    new_id = max(ids, default=1) + 1
    element = ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="Title %d"/><p:cNvSpPr>'
               '<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr>'
               '</p:nvSpPr><p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p>%s'
               '</a:p></p:txBody></p:sp>' % (new_id, new_id, off, _title_run(title, language)))
    # first in the tree, so it's read first: after the tree's own group
    # properties, which don't nest
    tree = xml.find("<p:spTree>")
    props = start_tag("p:grpSpPr").search(xml, tree) if tree >= 0 else None
    if props is None:
        return xml, 0
    at = props.end() if props.group(2) else xml.find("</p:grpSpPr>", props.end()) + len("</p:grpSpPr>")
    return xml[:at] + element + xml[at:], 1


# A run or a field, a run's properties, and a paragraph, none of which
# nests in its own kind; and what text shows, those and an equation.
RUN = re.compile(r"<a:(r|fld)\b[^>]*>.*?</a:\1>", re.S)
SHOWN = re.compile(r"<a:(r|fld)\b[^>]*>.*?</a:\1>|<a14:m\b[^>]*>.*?</a14:m>", re.S)
RPR = re.compile(r"<a:rPr\b[^>]*?(?:/>|>.*?</a:rPr>)", re.S)
PARAGRAPH = re.compile(r"<a:p\b[^>]*?(?:/>|>(.*?)</a:p>)", re.S)


def _retitle_body(body, old, new):
    """A title's text body with new for its text: what old lacks added
    after the last run or equation, in the last run's formatting, when new
    begins with old; otherwise one paragraph of one run in place of all of
    them, in the first paragraph's and the first run's formatting."""
    runs, shown = list(RUN.finditer(body)), list(SHOWN.finditer(body))
    if new.startswith(old) and shown:
        rpr = RPR.search(runs[-1].group(0)) if runs else None
        run = "<a:r>%s<a:t>%s</a:t></a:r>" % (rpr.group(0) if rpr else "", _text(new[len(old):]))
        return body[:shown[-1].end()] + run + body[shown[-1].end():]
    paragraphs = list(PARAGRAPH.finditer(body))
    if not paragraphs:
        return None
    inner = paragraphs[0].group(1) or ""
    ppr = re.match(r"\s*(<a:pPr\b[^>]*?(?:/>|>.*?</a:pPr>))", inner, re.S)
    end = re.search(r"<a:endParaRPr\b[^>]*?(?:/>|>.*?</a:endParaRPr>)", inner, re.S)
    rpr = RPR.search(runs[0].group(0)) if runs else None
    paragraph = "<a:p>%s<a:r>%s<a:t>%s</a:t></a:r>%s</a:p>" % (
        ppr.group(1) if ppr else "", rpr.group(0) if rpr else "", _text(new),
        end.group(0) if end else "")
    return body[:paragraphs[0].start()] + paragraph + body[paragraphs[-1].end():]


def retitle(xml, slide, title):
    """xml with a slide's title, which another slide has too, replaced by
    title, in its Choice and its Fallback alike: (xml, count)."""
    shape = slide.title_shape
    shapes = list(slide.all_shapes())
    if shape is None or not shape.id or [s.id for s in shapes].count(shape.id) != 1:
        return xml, 0
    return retitle_shape(xml, shape.id, slide.title, title)


def retitle_shape(xml, shape_id, old, title):
    """xml with the text old of the shape whose id is shape_id replaced by
    title, as _retitle_body() replaces it: (xml, count)."""
    count = 0
    for start, _end, _attrs, _closing in reversed(_cnvpr_spans(xml, shape_id)):
        close = xml.find("</p:sp>", start)
        body = start_tag("p:txBody").search(xml, start, close) if close >= 0 else None
        if body is None or body.group(2):
            continue
        end = xml.find("</p:txBody>", body.end(), close)
        changed = _retitle_body(xml[body.end():end], old, title) if end >= 0 else None
        if changed is not None:
            xml = xml[:body.end()] + changed + xml[end:]
            count = 1
    return xml, count


HLINK = start_tag("a:hlinkClick")
RELATIONSHIP = start_tag("Relationship")
TEXT = re.compile(r"(<a:t(?:\s[^>]*)?>)([^<]*)(</a:t>)")
# A Word equation is an m:oMath with nothing on its tag; PowerPoint's can
# declare its namespace there.
OMATH = r"<m:oMath\b[^>]*>(?:(?!</m:oMath>).)*</m:oMath>"
MATH_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
# What an equation's prefixes can be bound to, declared around it for
# reading it alone: PowerPoint's runs hold DrawingML properties.
EQUATION_ROOT = ('<root xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
                 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                 'xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" '
                 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
                 '%s</root>')
# The marks UnicodeMath writes a structure's parts with.
SCRIPTS = {"sSub": (("e", ""), ("sub", "_")), "sSup": (("e", ""), ("sup", "^")),
           "sSubSup": (("e", ""), ("sub", "_"), ("sup", "^")),
           "sPre": (("sub", "_"), ("sup", "^"), ("e", "")),
           "limUpp": (("e", ""), ("lim", "\u2534")), "limLow": (("e", ""), ("lim", "\u252c"))}
# One piece: a character with any marks combined with it, or a number.
ATOM = re.compile(r".[\u0300-\u036f\u20d0-\u20ff]*|\d+(?:[.,]\d+)*", re.S)


def equation_pairs(source):
    """(before, after), each an equation's OMML, for each equation on a
    slide that math.repair_equations changes, as remediate() repairs it:
    what a report names in TeX needs Pandoc to read both first
    (deckrun.equation_tex)."""
    parsed = pptxparse.read(source)
    out = []
    with zipfile.ZipFile(source) as zin:
        for slide in parsed.slides:
            xml = pptxparse.part_text(bags.read_member(zin, slide.part))[0]
            fixed, _found = docxremediate.remediate_equations(xml, pattern=OMATH,
                                                              macron_bars=True)
            out += [(old, new) for old, new in zip(re.findall(OMATH, xml, re.S),
                                                   re.findall(OMATH, fixed, re.S))
                    if old != new]
    return out


def equation_text(omml):
    """An equation written out in one line, as math-repaired.csv showed a
    deck's, and still does where Pandoc can't read it (a slides run reads
    a deck without Pandoc), and math-keep.csv may name one: a book's, and
    a deck's now, show Pandoc's TeX (deckrun.equation_tex). The line is
    near the linear format PowerPoint shows an equation in when it's
    switched to Linear (UnicodeMath): its characters as they are, so a
    repaired one shows,
    with a fraction's slash, a script's _ or ^, a root's sign, an
    accent's character after what it's over, and parentheses round a part
    of more than one piece. One that can't be read as XML alone is its
    characters in order."""
    try:
        root = ET.fromstring(EQUATION_ROOT % omml)
    except ET.ParseError:
        return _equation_characters(omml)
    return "".join(_linear(el) for el in root)


def _math_tag(el):
    return el.tag[len(MATH_NS):] if el.tag.startswith(MATH_NS) else ""


def _math_property(el, prop, name, default):
    """m:val of a structure's property, as m:<prop>/m:<name> gives it, or
    default."""
    holder = el.find(MATH_NS + prop)
    found = holder.find(MATH_NS + name) if holder is not None else None
    if found is None:
        return default
    return found.get(MATH_NS + "val", default)


def _math_flag(el, prop, name):
    """Whether a structure's on/off property is on: there, with an m:val
    that isn't 0 or off, or none."""
    holder = el.find(MATH_NS + prop)
    found = holder.find(MATH_NS + name) if holder is not None else None
    return found is not None and found.get(MATH_NS + "val", "on") not in ("0", "off", "false")


def _math_part(el, name):
    """A structure's part (m:e, m:num, ...) written out, "" when it has
    none."""
    part = el.find(MATH_NS + name)
    return "".join(_linear(kid) for kid in part) if part is not None else ""


def _math_operand(el, name):
    """A part as an operand: in parentheses when it's more than one piece
    and doesn't bring its own (a delimiter's)."""
    part = el.find(MATH_NS + name)
    text = _math_part(el, name)
    kids = [k for k in part if not _math_tag(k).endswith("Pr")] if part is not None else []
    if not text or ATOM.fullmatch(text) or (len(kids) == 1 and _math_tag(kids[0]) == "d"):
        return text
    return "(" + text + ")"


def _linear(el):
    """An element of an equation written out, as equation_text() writes
    the whole: a run's text, and any other element's what's in it, so a
    structure's properties, and a run's, give nothing."""
    tag = _math_tag(el)
    if tag == "t":
        return el.text or ""
    if tag == "f":
        bar = "\u00a6" if _math_property(el, "fPr", "type", "bar") == "noBar" else "/"
        return _math_operand(el, "num") + bar + _math_operand(el, "den")
    if tag in SCRIPTS:
        out = ""
        for name, mark in SCRIPTS[tag]:
            operand = _math_operand(el, name)
            out += mark + operand if operand else ""
        return out
    if tag == "func":
        return _math_part(el, "fName") + _math_operand(el, "e")
    if tag == "rad":
        degree = _math_part(el, "deg")
        hidden = _math_flag(el, "radPr", "degHide")
        sign = "\u221a" if hidden or not degree else {"3": "\u221b", "4": "\u221c"}.get(degree)
        if sign is None:
            return "\u221a(" + degree + "&" + _math_part(el, "e") + ")"
        return sign + _math_operand(el, "e")
    if tag == "d":
        separator = _math_property(el, "dPr", "sepChr", "|")
        return (_math_property(el, "dPr", "begChr", "(")
                + separator.join("".join(_linear(k) for k in e) for e in el.findall(MATH_NS + "e"))
                + _math_property(el, "dPr", "endChr", ")"))
    if tag == "nary":
        out = _math_property(el, "naryPr", "chr", "\u222b")
        for name, mark in (("sub", "_"), ("sup", "^")):
            operand = _math_operand(el, name)
            out += mark + operand if operand else ""
        return out + "\u2592" + _math_operand(el, "e")
    if tag == "acc":
        return _math_operand(el, "e") + _math_property(el, "accPr", "chr", "\u0302")
    if tag == "bar":
        top = _math_property(el, "barPr", "pos", "bot") == "top"
        return ("\u00af" if top else "\u2581") + _math_operand(el, "e")
    if tag == "groupChr":
        return _math_property(el, "groupChrPr", "chr", "\u23df") + _math_operand(el, "e")
    if tag == "eqArr":
        return "\u2588(" + "@".join("".join(_linear(k) for k in e)
                                   for e in el.findall(MATH_NS + "e")) + ")"
    if tag == "m":
        return "\u25a0(" + "@".join(
            "&".join("".join(_linear(k) for k in e) for e in row.findall(MATH_NS + "e"))
            for row in el.findall(MATH_NS + "mr")) + ")"
    return "".join(_linear(kid) for kid in el)


EQUATION_PIECE = re.compile(r"<m:t(?:\s[^>]*)?>([^<]*)</m:t>|<(/?)m:acc>|<m:e>"
                            r"|<m:chr\s+m:val\s*=\s*\"([^\"]*)\"")


def _equation_characters(omml):
    """An equation's characters in order, for one that isn't XML alone:
    each run's text, an accent's character after what it's over (U+0302
    where it names none, as Office takes it), and another structure's
    character where it stands."""
    out, accents = [], []    # each accent: [its character, before its base]
    for m in EQUATION_PIECE.finditer(omml):
        text, closing, character = m.group(1), m.group(2), m.group(3)
        if text is not None:
            out.append(text)
        elif closing == "":
            accents.append(["\u0302", True])
        elif closing == "/":
            if accents:
                out.append(accents.pop()[0])
        elif character is None:            # <m:e>: an accent's base begins
            if accents:
                accents[-1][1] = False
        elif accents and accents[-1][1]:
            accents[-1][0] = character
        else:
            out.append(character)
    return html.unescape("".join(out))


def _attr_value(attrs, name):
    """An attribute's value from a start tag's attributes, or None."""
    found = re.search(r"""\s%s\s*=\s*(?:"([^"]*)"|'([^']*)')""" % re.escape(name), attrs)
    if found is None:
        return None
    return html.unescape(found.group(1) if found.group(1) is not None else found.group(2))


def _external_targets(rels):
    """{relationship id: address} for a part's external relationships."""
    out = {}
    for match in RELATIONSHIP.finditer(rels):
        attrs = match.group(1)
        rid, target = _attr_value(attrs, "Id"), _attr_value(attrs, "Target")
        if rid and target is not None and _attr_value(attrs, "TargetMode") == "External":
            out[rid] = target
    return out


def _link_runs(xml):
    """Each link in a slide's text, as the runs that give it: consecutive
    runs of one paragraph whose clicks go to one relationship with one
    ScreenTip, as PowerPoint splits one link's text over runs and as
    pptxparse reads them. [(relationship id, [(start, end) of each run])]"""
    found = []
    for paragraph in re.finditer(r"<a:p\b[^>]*?(?:/>|>.*?</a:p>)", xml, re.S):
        last = None
        for start, end, name in pptxorder.children(
                xml, *pptxorder._inside(xml, paragraph.start(), paragraph.end())):
            click = HLINK.search(xml, start, end) if name == "a:r" else None
            rid = _attr_value(click.group(1), "r:id") if click else None
            key = (rid, _attr_value(click.group(1), "tooltip")) if rid is not None else None
            if key is not None and key == last:
                found[-1][1].append((start, end))
            elif key is not None:
                found.append((rid, [(start, end)]))
            last = key
    return found


def set_links(xml, rels, links):
    """A slide's XML and its relationships' with each bare link the
    bare-links sidecar decides given its Title as its ScreenTip, and its
    Replacement as its text, and as its address too when the replacement
    is one. A link given over several runs is one link: its text goes in
    the first run, and the others go. (xml, rels, titles, replacements)"""
    targets = _external_targets(rels)
    edits, readdress, titled, replaced = [], {}, 0, 0
    # A shape in mc:AlternateContent is in its Fallback too, edited alike
    # and counted once.
    fallbacks = [m.span() for m in re.finditer(
        r"<mc:Fallback\b[^>]*?(?:/>|>.*?</mc:Fallback>)", xml, re.S)]
    starts = [a for a, _b in fallbacks]
    for rid, runs in _link_runs(xml):
        at = bisect.bisect_right(starts, runs[0][0]) - 1
        counted = at < 0 or runs[0][0] >= fallbacks[at][1]
        target = targets.get(rid)
        text = "".join(html.unescape(t.group(2)) for s, e in runs for t in TEXT.finditer(xml, s, e))
        if target not in links or not text.strip() or not pptxcheck.bare(text, target):
            continue
        replacement, title = links[target]
        if replacement:
            first = TEXT.search(xml, *runs[0])
            if first is None:
                continue
            edits.append((first.start(), first.end(),
                          first.group(1) + _text(replacement) + first.group(3)))
            edits += [(s, e, "") for s, e in runs[1:]]
            if sidecars.is_address(replacement):
                readdress[rid] = replacement
            replaced += counted
        if title:
            # the runs that stay: the first, or all when the text does
            for s, e in runs[:1] if replacement else runs:
                for click in HLINK.finditer(xml, s, e):
                    edits.append((click.start(), click.end(), "<a:hlinkClick%s%s>" % (
                        _set_attr(click.group(1), "tooltip", title), click.group(2))))
            titled += counted
    # Each where it was found, in one pass: a link's runs never overlap.
    xml = _edited(xml, [edit + (None,) for edit in edits])[0]
    if readdress:
        rels = RELATIONSHIP.sub(lambda m: _readdress(m, readdress), rels)
    return xml, rels, titled, replaced


def _readdress(match, readdress):
    """A relationship's start tag with the address the sidecar gives it,
    in place of the Target every relationship has."""
    attrs = match.group(1)
    rid = _attr_value(attrs, "Id")
    if rid not in readdress:
        return match.group(0)
    return "<Relationship%s%s>" % (_set_attr(attrs, "Target", readdress[rid]), match.group(2))


def _lang_on_defaults(region, language, replace=False):
    """A text style list with a language on each default run property that
    declares none, or on every one with replace; (region, count)."""
    count = 0

    def tag(match):
        nonlocal count
        attrs, close = match.group(1), match.group(2)
        if re.search(r'\slang="', attrs):
            if not replace or _attr_value(attrs, "lang") == language:
                return match.group(0)
            count += 1
            return '<a:defRPr%s%s>' % (_set_attr(attrs, "lang", language), close)
        count += 1
        return '<a:defRPr%s lang="%s"%s>' % (attrs, _attr(language), close)

    return re.sub(r"<a:defRPr%s(/?)>" % ATTRS, tag, region), count


RUN_PROPERTIES = re.compile(r"<a:(rPr|endParaRPr|defRPr)%s(/?)>" % ATTRS)


def replace_language_marks(xml, old, new):
    """xml with the language of each run's, paragraph end's, and default's
    properties that said old (as languages.tag reads both) saying new;
    (xml, count)."""
    count = 0

    def one(match):
        nonlocal count
        name, attrs, close = match.groups()
        value = _attr_value(attrs, "lang")
        if value is None or value == new or not languages.same_tag(value, old):
            return match.group(0)
        count += 1
        return "<a:%s%s%s>" % (name, _set_attr(attrs, "lang", new), close)
    return RUN_PROPERTIES.sub(one, xml), count


def _in_elements(xml, names, edit):
    """xml with edit applied inside each element named; (xml, count)."""
    total = 0
    for name in names:
        out, at = [], 0
        for match in start_tag(name).finditer(xml):
            if match.start() < at or match.group(2):
                continue
            end = xml.find("</%s>" % name, match.end())
            if end < 0:
                continue
            region, n = edit(xml[match.end():end])
            out.append(xml[at:match.end()] + region)
            at = end
            total += n
        xml = "".join(out) + xml[at:]
    return xml, total


# What may come between a presentation's notes size and its default text
# style, in the schema's order.
BEFORE_DEFAULT_STYLE = ("p:smartTags", "p:embeddedFontLst", "p:custShowLst", "p:photoAlbum",
                        "p:custDataLst", "p:kinsoku")


def _after_notes_size(xml):
    """Where a default text style goes in presentation.xml: after
    p:notesSz and the elements the schema puts between, or -1."""
    def past(match, name):
        """Where an element that starts at match ends."""
        if match.group(2):
            return match.end()
        close = xml.find("</%s>" % name, match.end())
        return close + len("</%s>" % name) if close >= 0 else -1

    size = start_tag("p:notesSz").search(xml)
    at = past(size, "p:notesSz") if size is not None else -1
    for name in BEFORE_DEFAULT_STYLE:
        if at < 0:
            break
        found = start_tag(name).match(xml, len(xml) - len(xml[at:].lstrip()))
        if found is not None:
            at = past(found, name)
    return at


def set_default_language(xml, language, replace=False):
    """presentation.xml with the deck's default language where PowerPoint
    writes it, on the default text style's defPPr, added when the style
    has none; and on each level's defaults that declare none, or on every
    one with replace. (xml, count)"""
    lang = _attr(language)
    match = start_tag("p:defaultTextStyle").search(xml)
    if match is None:
        # No default text style at all: one with the language alone, where
        # the schema's order puts it, after the notes' size and whichever
        # of the elements between them the presentation has.
        at = _after_notes_size(xml)
        if at < 0:
            return xml, 0
        return (xml[:at] + '<p:defaultTextStyle><a:defPPr><a:defRPr lang="%s"/></a:defPPr>'
                '</p:defaultTextStyle>' % lang + xml[at:]), 1
    if match.group(2):
        return (xml[:match.start()] + '<p:defaultTextStyle%s><a:defPPr><a:defRPr lang="%s"/>'
                '</a:defPPr></p:defaultTextStyle>' % (match.group(1), lang)
                + xml[match.end():]), 1
    end = xml.find("</p:defaultTextStyle>", match.end())
    region = xml[match.end():end]
    count = 0
    pp = start_tag("a:defPPr").search(region)
    if pp is None:
        region = '<a:defPPr><a:defRPr lang="%s"/></a:defPPr>' % lang + region
        count += 1
    elif pp.group(2):
        region = (region[:pp.start()] + '<a:defPPr%s><a:defRPr lang="%s"/></a:defPPr>'
                  % (pp.group(1), lang) + region[pp.end():])
        count += 1
    else:
        close = region.find("</a:defPPr>", pp.end())
        if not start_tag("a:defRPr").search(region, pp.end(), close):
            # defRPr comes last but for an extension list
            ext = region.find("<a:extLst", pp.end(), close)
            at = ext if ext >= 0 else close
            region = region[:at] + '<a:defRPr lang="%s"/>' % lang + region[at:]
            count += 1
    region, n = _lang_on_defaults(region, language, replace)
    return xml[:match.end()] + region + xml[end:], count + n


def set_master_language(xml, language, replace=False):
    """A slide master's or notes master's text styles with the language on
    each default that declares none, or on every one with replace; (xml,
    count)."""
    return _in_elements(xml, ("p:txStyles", "p:notesStyle"),
                        lambda region: _lang_on_defaults(region, language, replace))


def first_title(parsed, deck, titles):
    """The title a deck with none in its properties is given there: its
    first slide's, the slide-titles sidecar's where that slide has none of
    its own; None where neither gives one. The copy writes it into the
    file's properties, and a conversion takes it for the deck's title in
    its outputs' metadata, so the two say the same (pptxsource.Reader)."""
    first = parsed.slides[0] if parsed.slides else None
    return (first and (first.title or titles.get(slide_key(deck, first)))) or None


DC = "http://purl.org/dc/elements/1.1/"
# The most of a deck's properties set_core_title parses: a deck's are a few
# kilobytes, and minidom holds a part in four times the memory
# ElementTree does and reads it twenty times as slowly (1.3 MB, 2.2
# seconds and 34 MB).
MOST_CORE = 1 << 20


def set_core_title(xml, title, replace=False):
    """core.xml with its title, the Dublin Core title under whatever
    prefix the part binds it to: added where it has none, and with replace
    given where it has another. (xml, 1 if changed else 0, why it was left
    as it was or None). The part is parsed, never matched by pattern, so a
    title in a comment isn't taken for its own, and a second title is never
    added beside one under another prefix, which OPC doesn't allow: a part
    that holds a document type declaration, which OPC doesn't allow, that
    doesn't parse, or that's larger than MOST_CORE, is left as it is, and
    why said."""
    from xml.dom import minidom
    from xml.parsers.expat import ExpatError
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        return xml, 0, "its properties declare a document type, so their title is left as it is"
    if len(xml) > MOST_CORE:
        return xml, 0, "its properties (docProps/core.xml) are more than %d MB, more than a " \
            "deck's hold, so their title is left as it is" % (MOST_CORE >> 20)
    head = re.match(r"\s*(<\?xml[^>]*\?>)", xml)
    try:
        doc = minidom.parseString(xml[head.end():] if head else xml)
    except (ExpatError, ValueError):
        return xml, 0, "its properties (docProps/core.xml) can't be read as XML, so their title " \
            "is left as it is"
    root = doc.documentElement
    title = clean_title(title)
    found = [n for n in root.childNodes
             if n.nodeType == n.ELEMENT_NODE and n.namespaceURI == DC and n.localName == "title"]
    now = clean_title("".join(t.data for n in found[:1] for t in n.childNodes
                              if t.nodeType in (t.TEXT_NODE, t.CDATA_SECTION_NODE)))
    if not title or (now and not replace) or (now == title and len(found) == 1):
        return xml, 0, None
    if found:
        element = found[0]
        for extra in found[1:]:
            root.removeChild(extra)
        for child in list(element.childNodes):
            element.removeChild(child)
    else:
        prefix = next((name.split(":", 1)[1] for name, value in root.attributes.items()
                       if name.startswith("xmlns:") and value == DC), None)
        element = doc.createElementNS(DC, prefix + ":title" if prefix else "title")
        if not prefix:
            element.setAttribute("xmlns", DC)
        root.insertBefore(element, root.firstChild)
    element.appendChild(doc.createTextNode(title))
    try:
        written = root.toxml()
    except RecursionError:
        return xml, 0, "its properties (docProps/core.xml) nest deeper than a deck's do, so " \
            "their title is left as it is"
    return (head.group(1) if head else "") + written, 1, None


# PowerPoint's names for the lists in docProps/app.xml it keeps of the
# fonts a deck uses and of its slides' titles, in English.
APP_FONTS, APP_TITLES = "Fonts Used", "Slide Titles"
APP_HEADING = re.compile(r"(<vt:variant>\s*<vt:lpstr>)(.*?)(</vt:lpstr>\s*</vt:variant>\s*"
                         r"<vt:variant>\s*<vt:i4>)(\d+)(</vt:i4>\s*</vt:variant>)", re.S)
APP_ENTRY = re.compile(r"<vt:lpstr\s*/>|<vt:lpstr>(.*?)</vt:lpstr>", re.S)


def set_app_properties(xml, fonts=None, titles=None):
    """docProps/app.xml with the lists PowerPoint keeps there of the fonts
    a deck uses and of its slides' titles as the copy has them: (xml,
    entries changed). fonts: {typeface: its replacement}, named in the
    typeface's place in the list of fonts used, or the typeface taken out
    where its replacement is listed already. titles: each slide's title in
    order, None for one whose title the copy didn't write, put in the list
    of slide titles when it has one for each slide. PowerPoint writes both
    afresh when it saves a deck; a file whose lists don't add up, or name
    them in another language, is left as it is."""
    pairs = re.search(r"(<HeadingPairs>\s*<vt:vector\b[^>]*>)(.*?)(</vt:vector>\s*</HeadingPairs>)",
                      xml, re.S)
    named = re.search(r"(<TitlesOfParts>\s*<vt:vector\b[^>]*>)(.*?)(</vt:vector>\s*"
                      r"</TitlesOfParts>)", xml, re.S)
    if not pairs or not named:
        return xml, 0
    groups = [[html.unescape(m.group(2)), int(m.group(4))]
              for m in APP_HEADING.finditer(pairs.group(2))]
    entries = [html.unescape(m.group(1) or "") for m in APP_ENTRY.finditer(named.group(2))]
    if not groups or sum(n for _name, n in groups) != len(entries):
        return xml, 0
    lists, at = [], 0
    for _name, n in groups:
        lists.append(entries[at:at + n])
        at += n
    changes = 0
    for group, items in zip(groups, lists):
        if group[0] == APP_FONTS:
            for old, new in (fonts or {}).items():
                if old in items and new:
                    if new in items:
                        items.remove(old)
                    else:
                        items[items.index(old)] = new
                    changes += 1
        elif group[0] == APP_TITLES and titles is not None and len(items) == len(titles):
            for index, title in enumerate(titles):
                if title is not None and items[index] != title:
                    items[index] = title
                    changes += 1
        group[1] = len(items)
    if not changes:
        return xml, 0
    counts = iter(n for _name, n in groups)
    heading = APP_HEADING.sub(lambda m: m.group(1) + m.group(2) + m.group(3) + str(next(counts))
                              + m.group(5), pairs.group(2))
    flat = [entry for items in lists for entry in items]
    start = re.sub(r'\bsize="\d+"', 'size="%d"' % len(flat), named.group(1), count=1)
    body = "".join("<vt:lpstr>%s</vt:lpstr>" % _text(e) if e else "<vt:lpstr/>" for e in flat)
    # The later of the two first, so the earlier's place in the text holds.
    for match, replacement in sorted(((named, start + body + named.group(3)),
                                      (pairs, pairs.group(1) + heading + pairs.group(3))),
                                     key=lambda item: -item[0].start()):
        xml = xml[:match.start()] + replacement + xml[match.end():]
    return xml, changes


def repair_part(xml):
    """A part with what PowerPoint can't read put right, where nothing is
    lost by it: (xml, empty shapes taken out, prefixes declared). Each
    prefix is declared first among the root's attributes, as the deck
    PowerPoint opened had it; a part that still wouldn't parse keeps its
    prefixes as they were, and its copy's check names it."""
    xml, removed = _without_empty_shapes(xml)
    fixed, declared = pptxparse.declare_unbound(xml)
    if fixed is None:
        return xml, removed, []
    return fixed, removed, declared


def _without_empty_shapes(xml):
    """(xml, how many taken out): each shape EMPTY_SHAPE matches taken out,
    and each it matches once those inside it are, as taking it out again
    until nothing changed did, read once. xml is a part as a parser reads
    it (pptxparse.part_text), in which a "<" always opens a tag."""
    out, open_shapes, at, removed = [], [], 0, 0
    for tag in TAG.finditer(xml):
        between = xml[at:tag.start()]
        at = tag.end()
        if between:
            out.append(between)
            if open_shapes and not between.isspace():
                open_shapes[-1][2] = False
        text = tag.group(0)
        closing = SHAPE_CLOSING.fullmatch(text)
        if closing and open_shapes and open_shapes[-1][0] == closing.group(1):
            name, start, empty, removable = open_shapes.pop()
            if empty and removable:
                del out[start:]
                removed += 1
                continue
        elif not closing and SHAPE_OPENING.match(text):
            one = EMPTY_SHAPE_TAG.fullmatch(text)
            if one and one.group(3):
                removed += 1
                continue
            if not text.endswith("/>"):
                open_shapes.append([SHAPE_OPENING.match(text).group(1), len(out), True,
                                    one is not None])
                out.append(text)
                continue
        out.append(text)
        if open_shapes:
            open_shapes[-1][2] = False
    out.append(xml[at:])
    return "".join(out), removed


# --------------------------------------------------------------------------
# the copy
# --------------------------------------------------------------------------

def remediate(source, destination, alts=None, tables=None, titles=None, language=None,
              core_title=True, deck=None, orders=None, problems=None, links=None,
              equations=False, fonts=None, replaced=None, keep_equations=(),
              repairs=None, replace_language=None, describe=None, minus=None):
    """Write source's decisions into destination; counts of what was
    written. alts, tables, titles, orders, links as alt_rows(),
    header_rows(), title_rows(), order_rows(), and link_rows() read them;
    deck, the name keys use (deck_name()). The file's properties get
    core_title as their title when they have none, or, when it's True, the
    title the slide-titles sidecar gives the deck (keyed on its name),
    which replaces theirs, else the first slide's title, the sidecar's if
    the slide has none of its own.
    problems, a list, is told each order not written, by its slide's key,
    and each font not replaced and each table decided and not written, by
    the deck's name, and why. equations:
    whether each equation gets the characters it means, as
    math.repair_equations gives a Word file's, its bars kept limits
    (docxremediate.BAR). fonts: {typeface: the font in its place, or None
    for the nearest the deck uses, when the deck doesn't embed it with a
    license that lets it be edited}, for the fonts to replace where the
    deck uses or embeds them; replaced, a list, is told (typeface, the font in
    its place, the elements changed, whether the deck embedded it) for
    each one replaced. keep_equations: equations to leave as they are,
    each as describe() writes it out, or as equation_text() does, where
    equations would change them; repairs, a list, is told (before, after),
    as describe() writes them, for each equation repaired, and (before,
    None) for each kept. describe: an equation's OMML as its report and
    the keep sidecar name it, equation_text() when it's None; deckrun gives
    the TeX Pandoc's Word reader reads, a book's form (equation_tex).
    language: the
    deck's, written where it declares none; replace_language, the language
    its own runs say ("" for none), when language replaces it
    (languages.for_copy). minus: the minus signs the deck's page has in
    its text and its pictures' descriptions, as deckrun.minus_signs finds
    them, {"paragraphs": {part: {n: (en dashes, total)}}, "pictures":
    {part: {shape id: (en dashes, total)}}}, each made where its text is
    the reading's (set_minus_signs, set_description_minus)."""
    alts, tables, titles, orders = alts or {}, tables or {}, titles or {}, orders or {}
    links = links or {}
    describe = describe or equation_text
    deck = deck or deck_name(source)
    parsed = pptxparse.read(source)
    # The deck's own row of the slide-titles sidecar, which replaces the
    # title its properties have.
    own_title = deck_title(titles, deck)
    if core_title is True:
        core_title = own_title or first_title(parsed, deck, titles)
    counts = {"described": 0, "decorative": 0, "header_rows": 0, "header_columns": 0,
              "titles": 0, "titles_in_place": 0, "language": 0, "core_title": 0,
              "core_title_own": 0, "repaired": 0,
              "skipped": 0, "orders": 0, "orders_refused": 0, "retitled": 0, "titles_kept": 0,
              "links": 0, "replaced": 0, "equations_repaired": 0, "equation_characters": 0,
              "equations_kept": 0, "relanguaged": 0, "blank_rows": 0, "blank_tables": 0,
              "blank_refused": 0, "text_minus": 0, "text_minus_left": 0,
              "fonts_replaced": 0, "fonts_unembedded": 0}
    # A titled slide's row replaces its title only when another slide in
    # the deck has it too: a title the author gave since stands.
    shared = Counter(pptxcheck.same_title(s.title) for s in parsed.slides if s.title)
    with zipfile.ZipFile(source) as zin:
        infos = zin.infolist()
        parts = {info.filename: bags.read_member(zin, info.filename) for info in infos}
        # Each layout's master, which a heading made a title in place
        # inherits from, as its layout does, and each master's theme, which
        # a heading styled by the theme refers to.
        masters, themes = {}, {}
        for slide in parsed.slides:
            if slide.layout_part and slide.layout_part not in masters:
                masters[slide.layout_part] = pptxparse.rel_target(
                    pptxparse.relationships(zin, slide.layout_part), "slideMaster")
                master = masters[slide.layout_part]
                if master and master not in themes and master in parts:
                    themes[master] = pptxparse.rel_target(
                        pptxparse.relationships(zin, master), "theme")
    texts, encodings = {}, {}

    def text_of(part):
        """A part's XML as text, UTF-8 or UTF-16 as OPC allows, written
        back as it was found."""
        if part not in texts:
            texts[part], encodings[part] = pptxparse.part_text(parts[part])
        return texts[part]

    def is_text(part):
        """Whether a part's bytes are the text they say. Every part the
        copy edits is, or the reading above would have refused the deck,
        but its properties, which it passes over where they can't be
        read."""
        try:
            text_of(part)
        except UnicodeError:
            return False
        return True

    # A page's minus signs in the deck's text, first, in the paragraphs
    # as the deck has them, which is where the reading numbered them.
    minus = minus or {}
    for part, wanted in sorted((minus.get("paragraphs") or {}).items()):
        if part not in parts:
            counts["text_minus_left"] += sum(len(o) for o, _total in wanted.values())
            continue
        try:
            expected = sum(1 for _p in pptxparse.parse_xml(parts[part]).iter(pptxparse.q("a:p")))
        except ET.ParseError:
            expected = -1
        xml, made, left = set_minus_signs(text_of(part), wanted, expected)
        texts[part] = xml
        counts["text_minus"] += made
        counts["text_minus_left"] += left
    # What PowerPoint can't read as written is put right first, so the
    # decisions go into XML it reads.
    for part in sorted({part for part, _problem in parsed.malformed}):
        if not is_text(part):
            continue
        xml, removed, declared = repair_part(text_of(part))
        if removed or declared:
            texts[part] = xml
            counts["repaired"] += removed + len(declared)

    written = {}    # slide part: the title the copy gives it
    inherited = {}  # what titles made in place read of layouts and masters (pptxtitle.kept)
    shapes_by_part = [(slide.part, slide, list(slide.all_shapes())) for slide in parsed.slides]
    shapes_by_part += [(part, None, [s for top in tops for s in top.walk()])
                       for part, tops in parsed.masters]
    for part, slide, shapes in shapes_by_part:
        done = set()
        # A shape is found by its id, which PowerPoint keeps unique on a
        # slide; a file that repeats one would have the edit land on
        # every shape with it, so a decision for such a shape is skipped.
        repeated = {i for i, n in Counter(s.id for s in shapes if s.id).items() if n > 1}
        # The part's decisions, made in one pass over it (edit_shapes).
        described, tabled = OrderedDict(), OrderedDict()
        for shape in shapes:
            if not shape.id or shape.id in done:
                continue
            done.add(shape.id)
            if shape.id in repeated:
                found = decision(alts, deck, slide, shape)[0] or (
                    shape.table is not None and shape.table.key() in tables)
                counts["skipped"] += 1 if found else 0
                continue
            found, alt = decision(alts, deck, slide, shape)
            if found and alt != "":
                described[str(shape.id)] = (alt, alt is None)
            if shape.table is not None:
                headers = tables.get(shape.table.key())
                if headers in HEADERS:
                    # Its blank rows go first, so the value is the
                    # headers of the rows left, as the page has them.
                    tabled[str(shape.id)] = (headers, shape.table.blank_rows, shape)
        if described or tabled:
            xml, made, table_done = edit_shapes(
                text_of(part), described,
                OrderedDict((i, (h, rows)) for i, (h, rows, _shape) in tabled.items()))
            texts[part] = xml
        for shape_id, (alt, _decorative) in described.items():
            if made[shape_id]:
                counts["decorative" if alt is None else "described"] += 1
        for shape_id, (headers, blank_rows, shape) in tabled.items():
            deleted, why, n = table_done[shape_id]
            if why == SHARED_FRAME:
                if problems is not None:
                    problems.append((deck, "%s's table %s is left as it is in the copy, its "
                                     "table-headers.csv row not written there, since %s" % (
                                         "slide %d" % slide.number if slide is not None
                                         else part, shape.name or shape.id, why)))
                continue
            if blank_rows and not deleted:
                # The value is for the table without those rows, so none
                # of it is written.
                counts["blank_refused"] += 1
                if problems is not None:
                    problems.append((deck, "%s's table %s is left as it is in the copy, "
                                     "its table-headers.csv row not written there, since "
                                     "%s; the page leaves its blank rows at the top out, "
                                     "and has the row's headers" % (
                                         "slide %d" % slide.number if slide is not None
                                         else part, shape.name or shape.id, why)))
                continue
            counts["blank_rows"] += deleted
            counts["blank_tables"] += bool(deleted)
            if n:
                counts["header_rows"] += headers in ("first-row", "both")
                counts["header_columns"] += headers in ("first-column", "both")
        if slide is not None and links:
            folder, name = posixpath.split(part)
            rels = posixpath.join(folder, "_rels", name + ".rels")
            if rels in parts:
                xml, rels_xml, n_titles, n_replaced = set_links(text_of(part), text_of(rels),
                                                                links)
                if n_titles or n_replaced:
                    texts[part], texts[rels] = xml, rels_xml
                    counts["links"] += n_titles
                    counts["replaced"] += n_replaced
        if slide is not None and equations:
            # An equation math-keep.csv names is kept only where it would
            # change, as a book's is: a row naming one that needs nothing
            # keeps nothing.
            old_xml = text_of(part)
            xml, found = docxremediate.remediate_equations(old_xml, pattern=OMATH,
                                                           macron_bars=True)
            pairs = list(zip(re.findall(OMATH, old_xml, re.S), re.findall(OMATH, xml, re.S)))
            skip = {n for n, (old, new) in enumerate(pairs)
                    if old != new and (describe(old) in keep_equations
                                       or equation_text(old) in keep_equations)}
            if skip:
                xml, found = docxremediate.remediate_equations(old_xml, skip=skip, pattern=OMATH,
                                                               macron_bars=True)
            counts["equations_kept"] += len(skip)
            if repairs is not None:
                repairs += [(describe(old), None if n in skip else describe(new),
                             equation_text(old))
                            for n, (old, new) in enumerate(pairs) if old != new]
            if found["equations_repaired"]:
                texts[part] = xml
                for key, n in found.items():
                    counts[key] += n
        # The reading order, before a title is added first in the tree: the
        # shapes the order names take their places in it, unless that would
        # draw two that overlap the other way round.
        ids = orders.get(slide_key(deck, slide)) if slide is not None else None
        if ids:
            xml = text_of(part)
            kids = pptxorder.tree(xml, slide)
            arrangement, why = pptxorder.arrange(kids, ids) if kids else (
                None, "the slide has no shapes to put in order")
            if why:
                counts["orders_refused"] += 1
                if problems is not None:
                    problems.append((slide_key(deck, slide), why))
            elif arrangement != list(range(len(kids))):
                texts[part] = pptxorder.rewrite(xml, kids, arrangement)
                counts["orders"] += 1
        if slide is not None and slide.title:
            # A title another slide has too, replaced on the slide
            title = titles.get(slide_key(deck, slide))
            shape = slide.title_shape
            if not title or title == slide.title:
                pass
            elif shared[pptxcheck.same_title(slide.title)] < 2:
                counts["titles_kept"] += 1
            elif shape.id in repeated:
                counts["skipped"] += 1
            else:
                xml, n = retitle(text_of(part), slide, title)
                if n:
                    texts[part] = xml
                    counts["retitled"] += 1
                    written[part] = title
        if slide is not None and not slide.title:
            title = titles.get(slide_key(deck, slide))
            n = 0
            if title:
                # The heading the slide shows, when the title is its text,
                # made the title in place; else a title above the slide.
                shape, added = pptxtitle.heading_for(slide, title)
                if shape is not None and shape.id not in repeated:
                    master = masters.get(slide.layout_part)
                    xml, n = pptxtitle.set_as_title(
                        text_of(part), shape.id, *[text_of(p) if p in parts else None for p in (
                            slide.layout_part, master, parsed.presentation_part,
                            themes.get(master))], memo=inherited)
                    if n and added:
                        xml, n = retitle_shape(xml, shape.id, pptxtitle.collapsed(shape.text),
                                               title)
                    if n:
                        texts[part] = xml
                        counts["titles_in_place"] += 1
                        written[part] = title
            if title and not n:
                xml, n = add_title(text_of(part), slide, title, parsed.width,
                                   language or parsed.language)
                if n:
                    texts[part] = xml
                    counts["titles"] += 1
                    written[part] = title
    # A page's minus signs in pictures' descriptions, in the description
    # each now has, the sidecar's or its own, as the page's alt text.
    shapes_of = {p: found for p, _slide, found in shapes_by_part}
    for part, wanted in sorted((minus.get("pictures") or {}).items()):
        shapes = shapes_of.get(part, [])
        repeated = {i for i, n in Counter(s.id for s in shapes if s.id).items() if n > 1}
        signed = OrderedDict((str(shape_id), value) for shape_id, value in sorted(wanted.items())
                             if part in parts and shape_id not in repeated)
        made = Counter()
        if signed:
            texts[part], made = set_descriptions_minus(text_of(part), signed)
        for shape_id, (ordinals, total) in sorted(wanted.items()):
            n = made[str(shape_id)] if part in parts and shape_id not in repeated else 0
            counts["text_minus"] += n
            counts["text_minus_left"] += len(ordinals) - n
    # The language goes where PowerPoint declares a deck's, its default
    # text style and its masters' text styles, which every run that says
    # nothing of its own inherits, and only when the deck has no default:
    # a run that names a language is the author's. Unless another language
    # replaces the deck's own: then every default says it, and every run
    # that said the deck's own.
    if language and replace_language is not None:
        edits = 0
        for part in sorted(parts):
            if not re.match(r"ppt/(presentation|(slides|slideLayouts|slideMasters|notesSlides|"
                            r"notesMasters|handoutMasters)/[^/]+)\.xml$", part):
                continue
            xml, n = text_of(part), 0
            if replace_language:
                xml, n = replace_language_marks(xml, replace_language, language)
            if part == parsed.presentation_part:
                xml, m = set_default_language(xml, language, replace=True)
                n += m
            elif re.match(r"ppt/(slideMasters|notesMasters)/[^/]+\.xml$", part):
                xml, m = set_master_language(xml, language, replace=True)
                n += m
            if n:
                texts[part] = xml
                edits += n
        counts["relanguaged"] += 1 if edits else 0
    elif language and not parsed.default_language:
        edits = 0
        for part in sorted(parts):
            if part == parsed.presentation_part:
                xml, n = set_default_language(text_of(part), language)
            elif re.match(r"ppt/(slideMasters|notesMasters)/[^/]+\.xml$", part):
                xml, n = set_master_language(text_of(part), language)
            else:
                continue
            if n:
                texts[part] = xml
                edits += n
        counts["language"] += 1 if edits else 0
    core = parsed.core_part
    if core_title and core in parts and (own_title or not parsed.core_title):
        xml, n, why = set_core_title(text_of(core), core_title, replace=bool(own_title)) \
            if is_text(core) else (None, 0, "its properties (docProps/core.xml) can't be read "
                                   "as text, so their title is left as it is")
        if n:
            texts[core] = xml
            counts["core_title"] += 1
            # The slide-titles sidecar's row for the deck, not its first
            # slide's title, which the run's summary says apart.
            counts["core_title_own"] += 1 if own_title else 0
        if why and problems is not None:
            problems.append((deck, why))
    gone, swapped, steps = set(), {}, []
    # The nearest to each font to replace with it, the deck's fonts read
    # once for all of them (pptxfonts.nearest_all).
    near = pptxfonts.nearest_all(parsed.fonts, [old for old, new in (fonts or {}).items()
                                                if not new], avoid=fonts) if fonts else {}
    for old, new in (fonts or {}).items():
        embedded = parsed.fonts.embedded.get(old)
        if not parsed.fonts.used.get(old) and not embedded:
            continue
        # One to replace with the nearest because it's restricted isn't,
        # where the deck embeds it with a license that lets it be edited.
        if new is None and embedded and not embedded.restricted:
            continue
        new = new or near.get(old)
        if not new:
            if problems is not None and old in getattr(near, "unsearched", ()):
                problems.append((deck, "%s isn't replaced: the deck names more fonts than the "
                                       "search for the nearest by PANOSE compares (%s "
                                       "comparisons); fonts.replacements can name one"
                                       % (old, "{:,}".format(pptxfonts.NEAREST_WORK))))
            elif problems is not None:
                problems.append((deck, "%s isn't replaced: no font the deck uses is near it by "
                                       "PANOSE; fonts.replacements can name one" % old))
            continue
        steps.append((old, new))
    # Every font replaced in one pass over each part, each in turn taking
    # what those before it made, and every embedded one's files taken out
    # at once (pptxfonts.retypefaces, unembed).
    changed = Counter()
    traits = {new: parsed.fonts.traits.get(new) for _old, new in steps}
    for part in sorted(parts) if steps else ():
        if part.endswith(".xml") and not part.startswith("["):
            xml, found = pptxfonts.retypefaces(text_of(part), steps, traits)
            if found:
                texts[part] = xml
                changed.update(found)
    unembedding = [old for old, _new in steps if old in parsed.fonts.embedded]
    if unembedding:
        rels = pptxfonts.relationships_part(parsed.presentation_part)
        pres, rels_xml, unused = pptxfonts.unembed(
            text_of(parsed.presentation_part), text_of(rels) if rels in parts else "",
            unembedding, parsed.presentation_part)
        texts[parsed.presentation_part] = pres
        if rels in parts:
            texts[rels] = rels_xml
        gone.update(unused)
    for k, (old, new) in enumerate(steps):
        counts["fonts_unembedded"] += old in parsed.fonts.embedded
        counts["fonts_replaced"] += 1
        swapped[old] = new
        if replaced is not None:
            replaced.append((old, new, changed[k], old in parsed.fonts.embedded))
    if gone and "[Content_Types].xml" in parts:
        texts["[Content_Types].xml"] = re.sub(
            r"<Override\b[^>]*\bPartName=\"/(%s)\"[^>]*/>" % "|".join(
                re.escape(p) for p in sorted(gone)), "", text_of("[Content_Types].xml"))
    # The lists PowerPoint keeps of the fonts used and the slides' titles,
    # as the copy now has them, until PowerPoint saves it and writes its own.
    if (written or swapped) and "docProps/app.xml" in parts:
        xml, n = set_app_properties(text_of("docProps/app.xml"), swapped,
                                    [written.get(s.part) for s in parsed.slides])
        if n:
            texts["docProps/app.xml"] = xml
    for part, xml in texts.items():
        if xml != pptxparse.part_text(parts[part])[0]:
            parts[part] = pptxparse.encode_part(xml, encodings[part])
    folder = os.path.dirname(os.path.abspath(destination))
    os.makedirs(folder, exist_ok=True)
    fd, temp = projectpaths.mkstemp(suffix=".pptx", dir=folder)
    os.close(fd)
    try:
        with zipfile.ZipFile(temp, "w") as zout:
            for info in infos:
                if info.filename not in gone:
                    zout.writestr(info, parts[info.filename])
        # mkstemp's file is the owner's alone; a copy is for handing on
        os.chmod(temp, 0o666 & ~current_umask())
        shutil.move(temp, destination)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    return counts

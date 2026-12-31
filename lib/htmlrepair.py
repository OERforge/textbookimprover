"""
htmlrepair -- what an HTML source needs done to it before Pandoc reads it,
on a copy. The HTML counterpart of docxrepair.py, and for the same reason:
the reader loses things a book's links depend on, and nothing downstream
can put back what it never saw.

**An id survives reading only on an element the AST can hang it on.**
Pandoc's HTML reader keeps the id of a div, a section, a span, a heading,
a link, an image, a figure, a table, and code. It builds a paragraph, a
list item, a definition, a table cell, a caption, a block quote, and
every inline mark from their contents alone (pPara and its neighbors in
Readers/HTML.hs take the tag's contents and none of its attributes), so
`<p id="fs-id1167">` comes back as a paragraph with no name and every
link to it is dead. Measured; it is how publishers anchor footnotes
(`<li id="footnote-3">`), glossary terms (`<dt id=…>`), and every
cross-referenced paragraph in an OpenStax book.

The repair: the id moves to an empty `<span>` opening the element, or the
paragraph the element opens with, which the reader keeps and the writers
write, and the link lands on the same spot. For a list, where a span
cannot open the element, the anchor is an empty `<div>` before it. The
file is edited as text, tag by tag: an EPUB's pages are not reliably
well-formed and a saved web page is not reliably anything, and an opening
tag is an opening tag in both.

So is the id of an element whose tags the reader hands over as raw markup,
which goes (html-raw.lua), or that it reads without its attributes: an
<article>, a <footer>, a <pre>, an <hr>, a <time>, the page's <body>. Such
an id is most often there for a stylesheet or a script, so it's kept, on an
empty anchor before the element (in a <body>, first), only where a link of
the book's names it.

One id is left where it is: the one a note reference names. The reader
turns a footnote into a real note when it can match a reference
(role="doc-noteref", or epub:type="noteref") to the element holding the
note by that element's own id (eNoteref and eFootnote), which is how it
reads the endnotes Pandoc writes and the ones a careful EPUB carries.
Moving such an id turned every note on a page into an empty one, with
the text gone; a fixed-point test on a page with footnotes is what
showed it. Which elements the reader makes notes of, and what else it
takes out of a page for its type, is epubtypes.py's.

The source is never touched. Standard library only.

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
import posixpath
import re
import xml.parsers.expat
from urllib.parse import unquote, urlsplit

import epubtypes
import headercells

INSIDE = ("p|li|dt|dd|td|th|caption|figcaption|blockquote|em|strong|b|i|u|s|"
          "cite|q|sup|sub|small|mark|abbr|dfn|kbd|samp|var|ins|del|summary")
BEFORE = "ul|ol|dl"
_ID = r"""\sid\s*=\s*("[^"]*"|'[^']*')"""
# What a start tag says, to its own ">". The tag is read whole before its
# id is looked for in it (_ids_moved): one pattern for both tried each id of
# a tag as the one, reading on to the tag's end from each, so a tag of ten
# thousand ids and no ">" took minutes (measured, 2026-12-30).
_SAYS = r"((?:[^<>\"']|\"[^\"]*\"|'[^']*')*)"
_INSIDE = re.compile(rf"<({INSIDE})\b{_SAYS}>", re.I)
_BEFORE = re.compile(rf"<({BEFORE})\b{_SAYS}>", re.I)
_TO_ID = re.compile(rf"((?:[^<>\"']|\"[^\"]*\"|'[^']*')*?){_ID}", re.I)
# The elements whose ids are lost whatever they hold, blocks and what
# stands in a line of text (measured, Pandoc 3.15).
DROPPED_BLOCKS = ("address|article|center|dir|fieldset|footer|form|hgroup|hr|menu|nav|pre|"
                  "search")
DROPPED_INLINES = ("acronym|bdi|bdo|big|br|button|canvas|data|font|label|map|math|meter|"
                   "object|output|progress|ruby|strike|svg|time|wbr")
_DROPPED = re.compile(rf"<({DROPPED_BLOCKS}|{DROPPED_INLINES})\b{_SAYS}>", re.I)
# The page's own body, none of whose attributes the reader keeps.
_BODY = re.compile(rf"<(body)\b{_SAYS}>", re.I)
# The anchors made for an element's id, before the paragraph it opens with,
# a run of them tried from its first alone.
_BEFORE_P = re.compile(r"""(?<!></span>)((?:<span id=(?:"[^"]*"|'[^']*')></span>)+)"""
                       r"""(\s*<p\b(?:[^<>"']|"[^"]*"|'[^']*')*(?<!/)>)""", re.I)


def _ids_moved(pattern, moved, markup, once=False):
    """markup with each start tag pattern matches that has an id made
    moved(the tag, its name, what it says before its id, the id as written,
    and what it says after); once, the first of them alone. The search goes
    on from inside a tag with no id, not past it: one with a stray quote in
    it (<p class="a"">) seems to run on over the tags that follow."""
    pieces, last, at = [], 0, 0
    while True:
        match = pattern.search(markup, at)
        if not match:
            break
        tag, says = match.groups()
        found = _TO_ID.match(says)
        if not found:
            at = match.start() + 1
            continue
        pieces += [markup[last:match.start()],
                   moved(match.group(0), tag, *found.groups(), says[found.end():])]
        last = at = match.end()
        if once:
            break
    return "".join(pieces) + markup[last:]


_FRAGMENT = re.compile(r"""\shref\s*=\s*(?:"[^"#]*#([^"]+)"|'[^'#]*#([^']+)')""", re.I)


def linked_ids(markup):
    """The ids a page's links name, on its own page or another."""
    found = set()
    for match in _FRAGMENT.finditer(markup):
        name = html.unescape(match.group(1) or match.group(2))
        found.update((name, unquote(name)))
    return found


_ADDRESS = re.compile(r"""\shref\s*=\s*(?:"([^"#]+#[^"]+)"|'([^'#]+#[^']+)')""", re.I)


def linked_pages(markup, name):
    """The (page, id) that each link from a page to a place on another
    names, the other's name as name, this page's, is written."""
    found = set()
    for match in _ADDRESS.finditer(markup):
        try:
            address = urlsplit(html.unescape(match.group(1) or match.group(2)))
        except ValueError:                  # a stranger's, no address at all
            continue
        if not address.scheme and not address.netloc and address.path:
            page = posixpath.normpath(posixpath.join(posixpath.dirname(name),
                                                     unquote(address.path)))
            found.update(((page, address.fragment), (page, unquote(address.fragment))))
    return found


_HEADERS = re.compile(r"""\sheaders\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)


def header_ids(markup):
    """The ids a table's cells name their header cells by (headers="a b"),
    which stay on those cells, as the attribute has to name a cell."""
    return {name for match in _HEADERS.finditer(markup)
            for name in (match.group(1) or match.group(2) or "").split()}


# SSML's namespace, whose ph attribute says how a word sounds, in the
# alphabet its alphabet attribute names.
SSML = "http://www.w3.org/2001/10/synthesis"
_SSML_PREFIX = re.compile(r"""\sxmlns:([\w.-]+)\s*=\s*(["'])""" + re.escape(SSML) + r"\2")


def alphabets_said(markup):
    """An XHTML page's markup with the alphabet each word's sounds are
    written in (ssml:alphabet) on the element that gives them (ssml:ph). A
    page most often names it once, on its <html>, whose attributes the
    reader keeps none of, so "b&s", which is "bass" in X-SAMPA, was left
    with nothing to say so. A page that isn't well-formed XML, whose
    elements can't be told from it, loses both, and so does one that
    declares entities of its own, which a parser would expand."""
    declared = _SSML_PREFIX.search(markup)
    if not declared:
        return markup
    prefix = declared.group(1)
    data, places, alphabets = markup.encode("utf-8", "replace"), [], [None]
    parser = xml.parsers.expat.ParserCreate("utf-8", " ")

    def start(_name, attributes):
        own = attributes.get(SSML + " alphabet")
        if own is None and alphabets[-1] is not None and SSML + " ph" in attributes:
            places.append((parser.CurrentByteIndex, alphabets[-1]))
        alphabets.append(own if own is not None else alphabets[-1])

    def end(_name):
        alphabets.pop()
    parser.StartElementHandler, parser.EndElementHandler = start, end
    try:
        if "<!ENTITY" in markup:
            raise xml.parsers.expat.ExpatError
        parser.Parse(data, True)
    except xml.parsers.expat.ExpatError:
        return re.sub(rf"""(?<!\s)\s+{re.escape(prefix)}:(?:ph|alphabet)\s*=\s*"""
                      r"""(?:"[^"]*"|'[^']*')""", "", markup)
    pieces, last = [], 0
    for at, alphabet in places:
        after = at + re.compile(rb"<[^\s/>]+").match(data, at).end() - at
        pieces += [data[last:after], f' {prefix}:alphabet="{html.escape(alphabet)}"'.encode("utf-8")]
        last = after
    return (b"".join(pieces) + data[last:]).decode("utf-8")


def repaired(markup, linked=(), elsewhere=(), held=None):
    """(markup, count): the page with every id the reader would lose moved
    onto an empty span (or, for a list, a div before it). linked: the ids
    the book's other pages link to, for an element whose own goes unless a
    link names it (DROPPED_BLOCKS, DROPPED_INLINES); elsewhere: those of
    them that are this page's (linked_pages), for a note's. A table
    cell's spans are held to what a browser shows first (spans_held), and
    held, a list, is given how many were written again."""
    count = 0
    markup, spans = spans_held(markup)
    if held is not None:
        held.append(spans)
    markup = alphabets_said(markup)
    markup, keep = epubtypes.kept(markup, elsewhere)
    named = linked_ids(markup).union(linked)
    heading = header_ids(markup)

    def inside(whole, tag, lead, name, rest):
        nonlocal count
        if name[1:-1] in keep or tag.lower() in ("td", "th") and name[1:-1] in heading:
            return whole
        count += 1
        if rest.rstrip().endswith("/"):          # <p id="x"/>, in XHTML
            return f"<{tag}{lead}{rest.rstrip()[:-1]}><span id={name}>" \
                   f"</span></{tag}>"
        return f"<{tag}{lead}{rest}><span id={name}></span>"

    def before(_whole, tag, lead, name, rest):
        nonlocal count
        count += 1
        return f"<div id={name}></div><{tag}{lead}{rest}>"

    def named_before(whole, tag, lead, name, rest):
        nonlocal count
        ident = html.unescape(name[1:-1])
        if ident not in named or name[1:-1] in keep:
            return whole
        count += 1
        anchor = "div" if re.fullmatch(DROPPED_BLOCKS, tag, re.I) else "span"
        return f"<{anchor} id={name}></{anchor}><{tag}{lead}{rest}>"

    def named_in_body(whole, tag, lead, name, rest):
        nonlocal count
        if html.unescape(name[1:-1]) not in named:
            return whole
        count += 1
        return f"<{tag}{lead}{rest}><div id={name}></div>"

    markup = _ids_moved(_INSIDE, inside, markup)
    markup = _BEFORE_P.sub(r"\2\1", markup)
    markup = _ids_moved(_BEFORE, before, markup)
    markup = _ids_moved(_DROPPED, named_before, markup)
    markup = _ids_moved(_BODY, named_in_body, markup, once=True)
    markup = svg_pictures_shown(markup)[0]
    markup, marked = decorative_images(markup)
    markup, titled = title_block_id(markup)
    markup = NOTES_HEADING.sub("", markup)
    markup = words_as_text(markup)[0]
    markup = body_out_of_head(markup)[0]
    markup = empty_headers_back(markup)[0]
    return auto_id_headings(markup), count + marked + titled


_IMG = re.compile(r"<img\b((?:[^<>\"']|\"[^\"]*\"|'[^']*')*)>", re.I)
_ATTR = r"""\b%s\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+)"""


def decorative_images(markup):
    """(markup, count): each image its author marked decorative given the
    class the pipeline reads as that. In HTML an empty alt says so (it
    isn't an omission, as it is in a Word file), and so does
    role="presentation" or role="none" with no alt, which is how Canvas
    marks one. Pandoc's reader can't tell an empty alt from none, so without
    the class the image came out with no alt at all, and a screen reader
    read its file name. The role goes: an image with alt="" may carry
    none."""
    count = 0

    def mark(match):
        nonlocal count
        attrs = match.group(1)
        alt = re.search(_ATTR % "alt", attrs, re.I)
        role = re.search(_ATTR % "role", attrs, re.I)
        role_value = role.group(1).strip("\"'").strip().lower() if role else ""
        if alt is not None and alt.group(1).strip("\"'").strip():
            return match.group(0)              # a description: not decorative
        if alt is None and role_value not in ("presentation", "none"):
            return match.group(0)              # an omission: reported, not decided
        if role is not None:
            attrs = attrs[:role.start()] + attrs[role.end():]
        cls = re.search(_ATTR % "class", attrs, re.I)
        if cls is not None:
            value = cls.group(1).strip("\"'")
            if "decorative" in value.split():
                return "<img" + attrs + ">"
            attrs = attrs[:cls.start()] + 'class="%s decorative"' % value + attrs[cls.end():]
        else:
            attrs = ' class="decorative"' + attrs
        count += 1
        return "<img" + attrs + ">"
    return _IMG.sub(mark, markup), count


# An SVG that draws one picture file and nothing else, and what it says of
# it: its start tag, any title and description, and its <image>, the names
# with a prefix or without (<svg:svg>), as XHTML may give them one.
_TAG = r"((?:[^<>\"']|\"[^\"]*\"|'[^']*')*)"
_SVG_PICTURE = re.compile(
    rf"<((?:[A-Za-z_][\w.-]*:)?)svg\b{_TAG}>\s*"
    r"(?:<\1title\b[^<>]*>([^<]*)</\1title\s*>\s*)?(?:<\1desc\b[^<>]*>[^<]*</\1desc\s*>\s*)?"
    rf"<\1image\b{_TAG}(?:(?<=/)>|>\s*</\1image\s*>)\s*</\1svg\s*>", re.I)


class SvgPicture:
    """An SVG in a page that draws one picture file and nothing else: start
    and end, where it is in the page; opened, where its start tag ends;
    prefix, its names' (svg:) or ""; attributes, its start tag's, as
    written; titled, where its title is, or None; src, the picture's
    address as the page writes it; name, the text it gives a reader who
    can't see it, or ""; and hidden, whether it says there's nothing to
    miss."""

    __slots__ = ("start", "end", "opened", "prefix", "attributes", "titled", "src", "name",
                 "hidden")


def svg_pictures(markup):
    """Each SvgPicture in a page, in order. Calibre, and other programs
    that make EPUBs, put a book's cover, and a picture that fills the
    screen, in an SVG so that it's fitted to the screen's size."""
    found = []
    for match in _SVG_PICTURE.finditer(markup):
        src = re.search(_ATTR % r"(?:xlink:)?href", match.group(4), re.I)
        if not src:
            continue
        one = SvgPicture()
        one.start, one.end = match.span()
        one.opened = match.end(2) + 1
        one.prefix, one.attributes = match.group(1), match.group(2)
        one.titled = match.span(3) if match.group(3) is not None else None
        one.src = src.group(1).strip("\"'").strip()

        def said(name):
            value = re.search(_ATTR % name, one.attributes, re.I)
            return html.unescape(value.group(1).strip("\"'")).strip() if value else ""
        one.name = " ".join((said("aria-label")
                             or html.unescape(match.group(3) or "")).split())
        one.hidden = said("aria-hidden").lower() == "true" \
            or said("role").lower() in ("presentation", "none")
        found.append(one)
    return found


def svg_pictures_shown(markup):
    """(markup, count): each SVG that draws one picture and nothing else
    (svg_pictures) made the <img> it stands for, with the name it gives,
    so that the picture is read as any other is. With raw HTML on, Pandoc's
    reader gives an <svg>'s tags as raw markup, which the conversion drops
    (html-raw.lua), and what they draw goes with them: a cover as Calibre
    writes it was an empty page in every output, and in no report
    (measured, Pandoc 3.15)."""
    pieces, last, count = [], 0, 0
    for one in svg_pictures(markup):
        alt = ' alt=""' if one.hidden else \
            f' alt="{html.escape(one.name, quote=True)}"' if one.name else ""
        kept = re.search(_ID, " " + one.attributes, re.I)
        mark = "'" if '"' in one.src else '"'
        pieces += [markup[last:one.start],
                   f"<img{kept.group(0) if kept else ''} src={mark}{one.src}{mark}{alt} />"]
        last = one.end
        count += 1
    return "".join(pieces) + markup[last:], count


_TITLE_H1 = re.compile(
    r'(<header\s+id="title-block-header"\s*>\s*<h1\b)((?:(?!\bid=)[^>])*>)', re.I)


def title_block_id(markup):
    """(markup, count): the title in the title block of a page Pandoc wrote,
    given an id. Pandoc's reader makes one from a heading's text when it has
    none, and a book's page title is usually its first heading's text too:
    DCIC's "6.2 Collections of Structured Data" became
    collections-of-structured-data, the id its h3 already had, and Pandoc
    warned of a duplicate on 79 of 80 pages. The title block becomes the
    page's metadata on reading, so the id goes no further."""
    new, n = _TITLE_H1.subn(r'\1 id="title-block-title"\2', markup, count=1)
    return new, n


# The heading the run gives a page's notes (notes.py), which Pandoc's
# reader would keep, with the section around it, on a page converted
# again: the page's own notes come back as notes, and get the heading the
# run gives them, so converting the run's pages changes nothing.
NOTES_HEADING = re.compile(
    r"""<(h[1-6])\b(?:[^<>"']|"[^"]*"|'[^']*')*\bclass\s*=\s*["']footnotes-title["']"""
    r"""(?:[^<>"']|"[^"]*"|'[^']*')*>.*?</\1\s*>\s*""", re.I | re.S)


AUTO_ID = "data-ti-auto-id"
_HEADING = re.compile(r"<(h[1-6])\b((?:[^<>\"']|\"[^\"]*\"|'[^']*')*)>", re.I)
_ATTRIBUTE = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'=<>`]+))?""")


def auto_id_headings(markup):
    """The page with each heading that has no id of its own marked
    data-ti-auto-id. Pandoc's reader makes such a heading's id from its
    words, checking only the headings before it (registerHeader, in
    Parsing/General.hs), so a table or a div after it can carry the same
    one: <h1>Money</h1> over <table id="money">. Nothing on an HTML page
    can have meant an id its author never wrote, so the filter's
    uniqueness pass renames the heading, wherever it stands, and the id
    stays where the author's link points. The mark goes there too, and
    html-source.lua takes it off a heading it gives an id of the page's
    own. Not counted: nothing has moved."""
    def mark(match):
        tag, attributes = match.groups()
        for name, value in _ATTRIBUTE.findall(attributes):
            if name.lower() == "id" and value.strip("\"'").strip():
                return match.group(0)
        return f'<{tag} {AUTO_ID}=""{attributes}>'
    return _HEADING.sub(mark, markup)


# The names texmath, Pandoc's math reader, keeps whole in an <mi>: LaTeX's
# named operators, which it writes as \sin, \log, and the rest.
OPERATOR_NAMES = frozenset(
    "arccos arcsin arctan arg cos cosh cot coth csc deg det dim exp gcd hom "
    "inf ker lg lim liminf limsup ln log max min Pr sec sin sinh sup tan "
    "tanh".split())
_MI = re.compile(r"<((?:[A-Za-z_][\w.-]*:)?)mi(\s(?:[^<>\"']|\"[^\"]*\"|'[^']*')*)?>"
                 r"([^<]*)</\1mi\s*>", re.I)
# A function applied: MathML's U+2061 in an <mo> after its name, written
# as the character or a reference to it.
_APPLIED = re.compile(r"\s*<((?:[A-Za-z_][\w.-]*:)?)mo(?:\s(?:[^<>\"']|\"[^\"]*\"|'[^']*')*)?>"
                      r"\s*(?:\u2061|&#x0*2061;|&#0*8289;|&ApplyFunction;|&af;)\s*"
                      r"</\1mo\s*>", re.I)


def words_as_text(markup):
    """(markup, count): each word or unit a formula holds as an identifier
    (<mi>Value</mi>, <mi>MeV</mi>) made the text it is, an <mtext>. MathML
    sets an <mi> of more than one letter whole and upright, but Pandoc's
    reader reads it as letters and writes each back as an italic identifier
    of its own, which a screen reader spells out: "Value = Benefits/Price",
    in Principles of Marketing, came out as italic letters. An <mtext> is
    \\text{Value}, whole and upright.

    Only an <mi> of more than two letters, and of nothing but letters and
    spaces: one of two is as likely a product (dx, xy) as a unit (cm), and
    stays as it is, unless the source sets it upright (mathvariant="normal"),
    as a unit or an element's symbol is and a product of variables isn't, or
    applies it as a function (the Polish tg, before U+2061). So do a name
    the reader keeps whole (sin, log, lim), one letter over and over
    (xxxxx, x to the fifth written out, in College Algebra with Corequisite
    Support) but for two set upright (mm), and an <mi> styled other than
    normal or bold, which would be \\textit{} or the like, and
    \\textit{\\textbf{}} is TeX the reader can't read back.
    In sixteen of OpenStax's math and physics books and Marketing, 1,528 in
    1,130 formulas: units (MeV, mol, rad, atm), names the reader doesn't
    know (cis, the Polish arctg), words (Revenue, the Polish rok), and
    labels (net, the y-intercept's int). The one product among them was the
    repeated letter. Of two letters, in OpenStax's 49 public repositories,
    4,154 set upright and 17 applied, all in Fizyka dla szkół wyższych but
    14: units (cm, kg, eV, µF, the Polish zł), elements' symbols (He), and
    words (or, in); of the 988 others, most are products (rω, mc, w = mg in
    College Physics), and some are units (mg, mL, and cm in the nursing and
    math books), which nothing tells from a product, and stay."""
    count = 0

    def mark(match):
        nonlocal count
        prefix, attributes, text = match.group(1), match.group(2) or "", match.group(3)
        upright = False
        for name, value in _ATTRIBUTE.findall(attributes):
            if name.lower() == "mathvariant":
                style = value.strip("\"'").strip().lower()
                if style not in ("normal", "bold"):
                    return match.group(0)
                upright = style == "normal"
        words = html.unescape(text).strip()
        letters = [c for c in words if c.isalpha()]
        if words in OPERATOR_NAMES \
                or not all(c.isalpha() or c.isspace() for c in words):
            return match.group(0)
        if len(letters) == 2:
            if not upright and not _APPLIED.match(match.string, match.end()):
                return match.group(0)
        elif len(letters) < 3 or len({c.lower() for c in letters}) < 2:
            return match.group(0)
        count += 1
        return f"<{prefix}mtext{attributes}>{text}</{prefix}mtext>"
    return _MI.sub(mark, markup), count


# A table's head that the table ends with: no body after it, nor rows of
# its own. The head's contents stop at its first </thead>, and a head read
# no further than another's opening, which a stranger's page can nest by
# the thousand.
_HEAD_ONLY = re.compile(r"(<thead\b(?:[^<>\"']|\"[^\"]*\"|'[^']*')*>)"
                        r"((?:(?!</thead\s*>|<thead\b).)*)(</thead\s*>)(?=\s*</table\s*>)",
                        re.I | re.S)
_ROW = re.compile(r"<tr\b", re.I)
_CELL = re.compile(r"<(td|th)\b(?:[^<>\"']|\"[^\"]*\"|'[^']*')*>", re.I)
# What a cell shows besides its text.
_SHOWN = re.compile(r"<(?:img|math|svg|object|embed|video|audio|iframe|canvas|input)\b", re.I)


def _data_row(row):
    """Whether a row holds a data cell (a <td>) with something in it."""
    cells = list(_CELL.finditer(row))
    for cell, after in zip(cells, cells[1:] + [None]):
        if cell.group(1).lower() != "td":
            continue
        content = row[cell.end():after.start() if after else len(row)]
        if _SHOWN.search(content) or html.unescape(re.sub(r"<[^<>]*>", "", content)).strip():
            return True
    return False


def body_out_of_head(markup):
    """(markup, count): each table whose <thead> holds every row, its data
    rows too, given a body of them. Pandoc's reader makes every row in a
    <thead> a header row, whatever its cells (pTableHead, in
    Readers/HTML/Table.hs), so every cell of such a table came out a
    header: a <th> in a page's or an EPUB's table with no body, which an
    accessibility checker reports as a table missing its body, a TH in a
    PDF, and a row Word repeats as a header on every page. LibreTexts'
    editor writes tables so, 63 of Instrumental Analysis's. The rows from
    the first holding a data cell (a <td> with something in it) go into a
    <tbody> after the head, and the rows before it, of header cells, an
    empty <td> in a corner among them, stay the head; a head whose first
    row holds data is all body. Only a head the table ends with: a head
    with a body after it, or rows of the table's own, is its author's
    division, and a row of <td> in it a header written so (Table 26.4.1's
    row of values of α, under its columns for each resolution), which
    stays. A head holding a table of its own is left as it is."""
    count = 0

    def divide(match):
        nonlocal count
        opening, inside, closing = match.groups()
        if re.search(r"<table\b", inside, re.I):
            return match.group(0)
        starts = [m.start() for m in _ROW.finditer(inside)]
        first = next((n for n, (a, b) in enumerate(zip(starts, starts[1:] + [len(inside)]))
                      if _data_row(inside[a:b])), None)
        if first is None:
            return match.group(0)
        count += 1
        if first == 0:              # all body: the head becomes one, attributes and all
            return re.sub(r"^<thead", "<tbody", opening, flags=re.I) + inside + "</tbody>"
        return (opening + inside[:starts[first]] + closing
                + "<tbody>" + inside[starts[first]:] + "</tbody>")
    return _HEAD_ONLY.sub(divide, markup), count


# A data cell the run wrote for an empty header cell (lib/headercells.py),
# known by its class: its attributes, then nothing but white space.
_EMPTY_HEADER = re.compile(
    r"<td\b((?:[^<>\"']|\"[^\"]*\"|'[^']*')*)>((?:\s|\u00a0|&nbsp;|&#160;|&#x0*a0;)*)</td\s*>",
    re.I)
_CLASS = re.compile(r"""\sclass\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.I)


def empty_headers_back(markup):
    """(markup, count): each empty data cell of class empty-header made a
    header cell again, the class taken off. A page the run wrote has one
    wherever a header cell was empty (lib/headercells.py), in a head row
    or down a header column, and read as a data cell it breaks the
    column: Pandoc's reader takes a column for row heads only when every
    row's cell in it is a <th>, so a table labeled down its first column,
    one label empty, came back with no header column at all, its labels
    data cells. The writer makes the cell a data cell again."""
    count = 0

    def cell(match):
        nonlocal count
        attributes = match.group(1)
        found = _CLASS.search(attributes)
        names = next((g for g in found.groups() if g is not None), "").split() if found else []
        if headercells.MARK not in names:
            return match.group(0)
        count += 1
        names.remove(headercells.MARK)
        kept = attributes[:found.start()] + (
            ' class="%s"' % " ".join(names) if names else "") + attributes[found.end():]
        return "<th%s>%s</th>" % (kept, match.group(2))
    return _EMPTY_HEADER.sub(cell, markup), count


# The most columns and rows a cell spans, as a browser reads colspan and
# rowspan (HTML clamps them so), and the most columns the cells of one
# row span together. Pandoc reads a span as the number written: one cell
# with colspan="1000000", in a page of 300 bytes, is a table of a
# million columns, and a run on it took over two minutes (measured,
# 2026-12-30). It reads more than a browser does, too: 0x10 is sixteen
# to it, (13) thirteen, and a number past 2^64 what's left of it.
MOST_COLSPAN = 1000
MOST_ROWSPAN = 65534
MOST_ROW = 1000

_SPACE = "\t\n\f\r "
_SPAN_SAID = re.compile(r"(?<!data-)(?:col|row)span", re.I)
_CELL_AT = re.compile(r"<(?:td|th)(?=[\t\n\f\r />]|\Z)", re.I)
# One attribute of a start tag, or the tag's end, as HTML's tokenizer
# reads them: a name runs to white space, "/", ">", or "=", and a value
# with no quotes to white space or ">", a quotation mark in either being
# one more character of it.
_ATTRIBUTE_AT = re.compile(
    r"[\t\n\f\r /]*(?:(?P<end>>)|(?P<name>[^\t\n\f\r />][^\t\n\f\r />=]*)[\t\n\f\r ]*"
    r"(?:=[\t\n\f\r ]*(?:\"(?P<double>[^\"]*)(?:\"|\Z)|'(?P<single>[^']*)(?:'|\Z)"
    r"|(?P<bare>[^\t\n\f\r >]*)))?)")
_AS_WRITTEN = re.compile(r"[\t\n\f\r ]*([0-9]+)[\t\n\f\r ]*\Z")
_AS_BROWSER = re.compile(r"[\t\n\f\r ]*\+?([0-9]+)")
# What a strict reading of a page is made of, for where a row begins: a
# comment as HTML ends one, a CDATA section, a declaration or a
# processing instruction, and a tag's name.
_PIECE = re.compile(r"<!--(?:-?>|.*?(?:--!?>|\Z))|<!\[CDATA\[.*?(?:\]\]>|\Z)|<[!?][^>]*(?:>|\Z)"
                    r"|<(/?)([A-Za-z][^\t\n\f\r />]*)", re.S)
# Elements Pandoc reads to their end tag as one thing, so that a <tr>
# inside one begins no row of the table around it (tried with each
# element's name, 2026-12-30), and those whose contents aren't markup.
_HOLDS_ROWS = frozenset(("aside", "blockquote", "body", "div", "figure", "head", "header",
                         "html", "pre", "script", "section", "ol", "ul", "style", "textarea",
                         "math"))
_NOT_MARKUP = {name: re.compile(r"</%s(?=[\t\n\f\r />]|\Z)" % name, re.I)
               for name in ("script", "style", "textarea")}


class _Tangled(Exception):
    """A page whose "<td"s stand inside one another's tags, so that reading
    each as a cell would read the page many times over (_spans_once)."""


def _attributes(markup, at):
    """The attributes of the start tag whose name ends at at, each (name,
    where its value begins, where it ends, the value), a value with no
    "=" being None; and where the tag ends."""
    found = []
    while True:
        one = _ATTRIBUTE_AT.match(markup, at)
        if not one or one.end() == at:
            return found, at
        at = one.end()
        if one.group("end"):
            return found, at
        for kind in ("double", "single", "bare"):
            if one.group(kind) is not None:
                found.append((one.group("name"), one.start(kind), one.end(kind),
                              one.group(kind)))
                break
        else:
            found.append((one.group("name"), at, at, None))


_TAG_BEGINS = re.compile(r"<[^\t\n\f\r />]*")


def without_attributes(tag, names):
    """A start tag without its attributes of those names, given in lower
    case, each read as a browser reads the tag (_ATTRIBUTE_AT), so that
    a word inside another attribute's value is that value's, and stays.
    None for a tag that isn't read to its last character, one that a ">"
    inside a value ended early, which is then best left alone. A pattern
    that looked for " alt=" anywhere in the tag took one out of a title
    that held the words, and the mark that ended the title with it: what
    followed the title was then read as attributes, an event handler
    among them where the page had none."""
    at, pieces, last = _TAG_BEGINS.match(tag).end(), [], 0
    while True:
        one = _ATTRIBUTE_AT.match(tag, at)
        if not one or one.end() == at:
            return None
        if one.group("end"):
            return "".join(pieces) + tag[last:] if one.end() == len(tag) else None
        if one.group("name").lower() in names:
            pieces.append(tag[last:one.start()])
            last = one.end()
        at = one.end()


def _span_read(value, most, least):
    """A span as a browser reads it, from least to most: the digits a
    value begins with, after white space and a plus sign, and 1 where
    there are none. None for a value with no digit in it, which no
    reader takes for a number, and which is left as it is."""
    meant = html.unescape(value)
    if not re.search("[0-9]", value + meant):
        return None
    digits = _AS_BROWSER.match(meant)
    if not digits:
        return 1
    number = digits.group(1).lstrip("0")
    return max(least, most if len(number) > 6 else min(most, int(number or "0")))


def _row_starts(markup):
    """Where each row of a table certainly begins, for spans_held: the
    <tr> tags that stand in no comment, CDATA section, declaration, or
    other tag, and in no element opened since their table's own tag that
    Pandoc reads to its end as one thing (_HOLDS_ROWS), an end tag
    closing only what its own name opened. Each is (where, how deep its
    table is), with (where, None) where a table ends. A <tr> this passes
    over costs a row nothing but room in the count of the row before."""
    starts, tables, opened, at = [], [], {}, 0
    while True:
        piece = _PIECE.search(markup, at)
        if not piece:
            return starts
        at = piece.end()
        if piece.group(2) is None:
            continue
        closing, name = piece.group(1), piece.group(2).lower()
        at = _attributes(markup, at)[1]
        if closing:
            if opened.get(name):
                opened[name] -= 1
            elif name == "table" and tables:
                opened = tables.pop()
                starts.append((piece.start(), None))
        elif name == "table":
            tables.append(opened)
            opened = {}
            starts.append((piece.start(), len(tables)))
        elif name == "tr":
            if tables and not any(opened.values()):
                starts.append((piece.start(), len(tables)))
        elif name in _HOLDS_ROWS:
            opened[name] = opened.get(name, 0) + 1
            if name in _NOT_MARKUP:
                ends = _NOT_MARKUP[name].search(markup, at)
                if not ends:
                    return starts
                at = ends.start()


def spans_held(markup):
    """(markup, count): the page with each table cell's spans held
    (_spans_once), read again until nothing more is written. Writing a
    value again can change what follows it for a reader: a quoted value
    is replaced to its closing mark, and a "<td" that stood in one, read
    here as a cell of its own, may have had a value that ran on past
    that mark, over a <tr>. A page that's still changing after eight
    readings, or whose "<td"s stand inside one another's tags so that
    reading each would read the page many times over, which only a page
    made for it is, has every span taken out of it by name, so that
    every cell spans one."""
    count = 0
    try:
        for _ in range(8):
            held, written = _spans_once(markup)
            if held == markup:
                return markup, count
            markup, count = held, count + written
    except _Tangled:
        pass
    return _SPAN_SAID.sub(lambda said: "data-" + said.group(0), markup), count + 1


def _spans_once(markup):
    """(markup, count): the page with each table cell's colspan and
    rowspan written as a browser reads them, a number from 1 to
    MOST_COLSPAN columns and from 0 to MOST_ROWSPAN rows, and with the
    cells of one row spanning MOST_ROW columns together at most, a cell
    past that spanning one; count is how many spans were written again.
    A span of digits within those bounds is left as it's written.

    Every "<td" and "<th" in the page is read as a cell, in a comment or
    a script too, and its attributes as HTML's tokenizer reads them, so
    that no cell Pandoc reads is missed where the two read a page
    otherwise; a row begins only where it certainly does (_row_starts),
    so what's missed there is a row's beginning, and the row before is
    held the sooner. A value that's written again is replaced whole, a
    quoted one to its closing mark, which is where every reader ends
    it."""
    if not _SPAN_SAID.search(markup):
        return markup, 0
    cells, total, read_most = [], 0, 4 * len(markup) + 100000
    for cell in _CELL_AT.finditer(markup):
        spans = []
        attributes, ends_at = _attributes(markup, cell.end())
        read_most -= ends_at - cell.start()
        if read_most < 0:
            raise _Tangled
        for name, begins, ends, value in attributes:
            kind = name.lower()
            if value is None or kind not in ("colspan", "rowspan"):
                continue
            most, least = (MOST_COLSPAN, 1) if kind == "colspan" else (MOST_ROWSPAN, 0)
            read = _span_read(value, most, least)
            if read is not None:
                spans.append((kind, begins, ends, value, read))
        across = max([read for kind, _, _, _, read in spans if kind == "colspan"], default=1)
        total += across
        cells.append((cell.start(), spans, across))
    rows = _row_starts(markup) if total > MOST_ROW else []
    changes, row, widths, width = [], 0, [], 0
    for where, spans, across in cells:
        while row < len(rows) and rows[row][0] < where:
            table = rows[row][1]
            if table is None:               # a table's end: the row around it goes on
                width = max(width, widths.pop()) if widths else width
            elif table > len(widths):       # a table's beginning: its cells are the
                widths.append(width)        # row's own where Pandoc can't read it as
            else:                           # a table, until a row of its own begins
                width = 0
            row += 1
        room = max(1, MOST_ROW - width) if rows else MOST_COLSPAN
        width += min(across, room)
        for kind, begins, ends, value, read in spans:
            if kind == "colspan":
                read = min(read, room)
            written = _AS_WRITTEN.match(value) if "&" not in value else None
            if not (written and len(written.group(1)) < 7 and int(written.group(1)) == read):
                changes.append((begins, ends, str(read)))
    out, done, count = [], 0, 0
    for begins, ends, read in sorted(changes):
        if begins >= done:                  # not inside a value that's written again
            out.append(markup[done:begins] + read)
            done, count = ends, count + 1
    return "".join(out) + markup[done:], count


def repaired_copy(source, destination, linked=(), elsewhere=(), held=None):
    """Write the repaired page to destination; returns how many ids moved.
    held, a list, is given how many spans were written again."""
    with open(source, encoding="utf-8", errors="replace") as fh:
        markup, count = repaired(fh.read(), linked, elsewhere, held)
    with open(destination, "w", encoding="utf-8") as fh:
        fh.write(markup)
    return count

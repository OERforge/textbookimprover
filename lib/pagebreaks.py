"""
pagebreaks.py -- where the pages of a printed book begin, in an
electronic one: the marks in its pages, and the list of them that a
reader goes to a printed page by.

A mark is an element typed pagebreak (epub:type, or the role
doc-pagebreak), with the printed page's number as its title, its
aria-label, or its text. An EPUB built from pages that have them lists
them in its navigation document (add_list), in the order they're read.

A publisher's EPUB may list the printed pages by places that aren't
marked, as older ones do (<a id="page_12"></a>). unpack-epub.py writes
those to page-list.csv, beside the pages, which are left as the publisher
wrote them, and a run marks each place in the copy it reads (marked).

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
import html
import io
import os
import re

import epubsource
import htmlrepair
import sidecars

NAME = "page-list.csv"
COLUMNS = ("File", "Place", "Page")
KINDS = {"pagebreak", "doc-pagebreak"}

# How a mark's label may say what it is, before the number and after it:
# aria-label=" page 12. ", as DAISY advises for a screen reader's pause.
_LABEL = re.compile(r"(?:page|pg\.?|p\.)\s*(\S+)", re.I)
# A page's number is short; anything longer is some other text.
LONGEST = 60

# Where a mark can be put: in the element with the place's id, as a span
# where that holds a line's words and as a div where it holds blocks, or
# before it: a link's, and one that's a mark already, of a page that begins
# with another. One in a heading is a block after it once the page is read
# (html-source.lua), where a page cut at the heading has it.
_WORDS = {"a", "span", "em", "strong", "i", "b", "small",
          "cite", "q", "sup", "sub", "abbr", "code", "mark", "u", "s"}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_IN_LINES = {"p", "li", "td", "th", "dt", "dd", "caption", "figcaption", "summary", "legend",
             *_HEADINGS, *_WORDS}
_IN_BLOCKS = {"body", "main", "article", "section", "div", "blockquote", "aside", "header",
              "footer", "figure", "nav", "address", "details"}
_BEFORE_IN_LINE = {"img", "br", "wbr", "math", "svg"}
_BEFORE = {"table", "ul", "ol", "dl", "pre", "hr"}
# Those of which Pandoc's HTML reader keeps no attribute, so that a mark of
# one is made an element before it.
_BARE = {"p": "div", "hr": "div", "br": "span"}


def label(text):
    """A printed page's number as a mark or a list gives it, or ""."""
    text = " ".join(text.split())
    found = _LABEL.fullmatch(text.rstrip("."))
    text = found.group(1) if found else text
    return text if len(text) <= LONGEST else ""


def _attributes(markup, start, end):
    """{attribute, in lower case: its value} of a start tag."""
    return {m.group(1).lower(): html.unescape(m.group(3) if m.group(3) is not None else m.group(4))
            for m in epubsource.ATTRIBUTE.finditer(markup, start, end)}


def _is_mark(given):
    return bool(KINDS & {*given.get("epub:type", "").split(), *given.get("role", "").split()})


def _named(given, name):
    """The ids a start tag gives its place, its own first."""
    return [ident for ident in dict.fromkeys((given.get("id"), given.get("name") if name == "a"
                                              else None)) if ident]


def marks(markup):
    """{id: label} of each mark in a page's markup that has an id, "" for
    one that says no number. The words after a mark that's one tag
    (<span .../>), as an EPUB's page may write one, are none of its own."""
    found, last, at = {}, None, 0
    for start, end, name in epubsource.tags(markup):
        if last:
            # The words up to the next tag, where the tag had no label.
            found[last] = label(html.unescape(markup[at:start]))
            last = None
        if name.startswith("/"):
            continue
        given = _attributes(markup, start, end)
        if given.get("id") and _is_mark(given):
            found[given["id"]] = label(given.get("title") or given.get("aria-label") or "")
            last, at = None if found[given["id"]] or markup[end - 2] == "/" else given["id"], end
    return found


def unmarked(listed, marks):
    """Those of the printed pages a navigation lists in a page of the book,
    [(place, or "" for the page as a whole, printed page)], that the page
    doesn't mark, in order; marks are the page's (marks()). Where several
    are listed at one place, a blank page with the one after it, a mark
    there is of one of them, and each is given, for marked() to tell which."""
    listed = [(place, page) for place, page in dict.fromkeys(listed) if page]
    numbers, several = set(marks.values()), collections.Counter(place for place, _page in listed)
    return [(place, page) for place, page in listed
            if (several[place] > 1 or not marks.get(place) if place else page not in numbers)]


def written(rows):
    """page-list.csv's bytes, of rows (the page's file, its place, or "",
    and the printed page)."""
    out = io.StringIO()
    sidecars.csv_writer(out).writerows([COLUMNS, *rows])
    return out.getvalue().encode(sidecars.CSV_ENCODING)


def read(path):
    """{page's file: [(place, printed page)]} of a page-list.csv, or {}
    where there's none."""
    found = {}
    if not os.path.isfile(path):
        return found
    with sidecars.opened(path) as fh:
        for row in sidecars.dict_rows(fh):
            row = {(key or "").strip().lower(): value or "" for key, value in row.items()
                   if isinstance(value, str)}
            page = label(row.get("page", ""))
            if row.get("file", "").strip() and page:
                found.setdefault(row["file"].strip(), []).append((row.get("place", "").strip(), page))
    return found


def marked(markup, places=()):
    """(markup with a mark at each of places, [(id, or "" for the page as a
    whole, printed page)], those that aren't there or where none can be
    put). An empty <a> or <span> there is made the mark, and a mark with no
    label given one; otherwise one is put in the element, or before it; and
    so is each more where several pages begin at one place. A mark that's an
    <a> is made a <span>, whatever places has, since Pandoc's HTML reader
    keeps an anchor's id and type and not its title, and one that's a <p>,
    an <hr>, or a <br> an element before that (_BARE)."""
    wanted, whole = {}, []
    for place, page in dict.fromkeys(places):
        (wanted.setdefault(place, []) if place else whole).append(page)
    if not wanted and not whole and not any(kind in markup for kind in KINDS):
        return markup, []
    tags, pieces, last, lost = list(epubsource.tags(markup)), [], 0, []
    has = marks(markup)
    taken, number = None, 0

    def typed(page):
        return f' epub:type="pagebreak" role="doc-pagebreak" title="{html.escape(page)}"'

    def mark(tag, page):
        nonlocal taken, number
        if taken is None:
            taken = {ident for start, end, name in tags if not name.startswith("/")
                     for ident in _named(_attributes(markup, start, end), name)}
        number += 1
        while f"printed-page-{number}" in taken:
            number += 1
        return f'<{tag} id="printed-page-{number}"{typed(page)}></{tag}>'
    main = "main" if any(name == "main" for _start, _end, name in tags) else "body"
    for index, (start, end, name) in enumerate(tags):
        if name.startswith("/"):
            continue
        if whole and name == main:
            pieces += [markup[last:end], *(mark("div", page) for page in whole)]
            last, whole = end, []
        tag = markup[start:end]
        if not wanted and not any(kind in tag for kind in KINDS):
            continue
        given = _attributes(markup, start, end)
        here = [place for place in _named(given, name) if place in wanted]
        pages = list(dict.fromkeys(page for place in here for page in wanted.pop(place)))
        # Where the element ends, if it holds no other.
        after = tags[index + 1] if index + 1 < len(tags) else None
        shut = (end, end) if tag.endswith("/>") else after[:2] \
            if after and after[2] == "/" + name else None
        placed = name in ("a", "span") and shut and "href" not in given
        if _is_mark(given) and last <= start:       # and not a <body> with the page's marks in it
            # It's of one of them: the one it's labeled for, or the first.
            says = has.get(given.get("id"))
            its = pages.pop(pages.index(says) if says in pages else 0) if pages else says
            own = label(given.get("title") or given.get("aria-label") or "")
            unsaid = its if its != says and not own else None
            kind = "span" if name in _WORDS else "div" if name in _IN_BLOCKS | _BEFORE | _HEADINGS | {"p"} \
                and name not in ("body", "main") else None
            if pages and kind:
                pieces += [markup[last:start], *(mark(kind, page) for page in pages)]
                last = start
            elif pages:
                lost += [(here[0], page) for page in pages]
            said = f' aria-label="{html.escape(unsaid)}"' if unsaid else ""
            bare = htmlrepair.without_attributes(tag, ("id", "epub:type", "role", "title", "aria-label")) \
                if name in _BARE and (own or its) else None
            if bare:
                kind, ident = _BARE[name], given.get("id")
                pieces += [markup[last:start], f'<{kind} id="{html.escape(ident)}"{typed(own or its)}></{kind}>'
                           if ident else mark(kind, own or its), bare]
                last = end
            elif placed and name == "a":
                pieces += [markup[last:start], "<span", said, tag[len("<a"):].removesuffix("/>")
                           .removesuffix(">"), ">", markup[end:shut[0]], "</span>"]
                last = shut[1]
            elif said:
                pieces += [markup[last:start + 1 + len(name)], said]
                last = start + 1 + len(name)
        elif not pages:
            continue
        elif placed and not markup[end:shut[0]].strip() and len(_named(given, name)) == 1 \
                and not {"epub:type", "role", "title"} & set(given):
            pieces += [markup[last:start], f'<span id="{html.escape(here[0])}"{typed(pages[0])}></span>',
                       *(mark("span", page) for page in pages[1:])]
            last = shut[1]
        elif name in _BEFORE or name in _BEFORE_IN_LINE or "href" in given or tag.endswith("/>"):
            pieces += [markup[last:start], *(mark("div" if name in _BEFORE else "span", page)
                                             for page in pages)]
            last = start
        elif name in _IN_LINES or name in _IN_BLOCKS:
            pieces += [markup[last:end], *(mark("span" if name in _IN_LINES else "div", page)
                                           for page in pages)]
            last = end
        else:
            lost += [(here[0], page) for page in pages]
    lost += [*((place, page) for place, pages in wanted.items() for page in pages),
             *(("", page) for page in whole)]
    return "".join(pieces) + markup[last:], lost


def _is_attr(value):
    return isinstance(value, list) and len(value) == 3 and isinstance(value[0], str) \
        and isinstance(value[1], list) and isinstance(value[2], list)


def _words(node):
    """The text of a piece of a page, in order, as far as it could be a
    printed page's number, and no further than a thousand pieces in: marks
    in marks, each read whole, would cost the square of their number."""
    out, waiting, length, looked = [], [node], 0, 0
    while waiting and length <= 2 * LONGEST and looked < 1000:
        node, looked = waiting.pop(), looked + 1
        if isinstance(node, list):
            waiting += reversed(node)
        elif isinstance(node, dict):
            if node.get("t") == "Str":
                out.append(node["c"])
                length += len(node["c"])
            elif node.get("t") in ("Space", "SoftBreak", "LineBreak"):
                out.append(" ")
            elif node.get("t") != "Note":
                waiting.append(node.get("c"))
    return "".join(out)


def out_of_headings(blocks):
    """Each mark in a heading of a book's blocks made a block of its own
    after it: a heading's words are its entry in the contents, where the
    mark would be again, and an empty one is an error in a navigation
    document. After it, since a chapter's file begins with its heading."""
    waiting = [blocks]
    while waiting:
        node = waiting.pop()
        if isinstance(node, dict):
            waiting.append(node.get("c"))
        if not isinstance(node, list):
            continue
        for at in range(len(node) - 1, -1, -1):
            if isinstance(node[at], dict) and node[at].get("t") == "Header":
                node[at + 1:at + 1] = _taken_out(node[at]["c"][2])
            else:
                waiting.append(node[at])


def _taken_out(inlines):
    """The marks in a heading's words, in order, each a Div, taken out of
    them."""
    marks, lists, waiting = [], [], [inlines]
    while waiting:
        node = waiting.pop()
        if isinstance(node, list):
            lists.append(node)
            waiting += reversed(node)
        elif isinstance(node, dict):
            if node.get("t") == "Span" and _is_mark(
                    dict(pair for pair in node["c"][0][2] if len(pair) == 2)):
                marks.append(node)
            else:
                waiting.append(node.get("c"))
    if marks:
        taken = {id(mark) for mark in marks}
        for node in lists:
            node[:] = [one for one in node if id(one) not in taken]
    return [{"t": "Div", "c": [attributes, [{"t": "Plain", "c": words}] if words else []]}
            for attributes, words in (mark["c"] for mark in marks)]


def listed(blocks):
    """(how many marks a book's blocks hold, [(id, printed page)] of those
    with a label, in order), each given an id where it has none."""
    count, found, waiting = 0, [], [blocks]
    while waiting:
        node = waiting.pop()
        if isinstance(node, list):
            waiting += reversed(node)
            continue
        if not isinstance(node, dict):
            continue
        content = node.get("c")
        if node.get("t") == "Figure":       # its caption, which comes first here, is read last
            waiting += [content[1], content[2]]
            continue
        if node.get("t") in ("Span", "Div") and _is_attr(content[0]):
            given = dict(pair for pair in content[0][2] if len(pair) == 2)
            if _is_mark(given):
                count += 1
                page = label(given.get("title") or given.get("aria-label") or _words(content[1]))
                if page:
                    content[0][0] = content[0][0] or f"printed-page--{count}"
                    found.append((content[0][0], page))
        waiting.append(content)
    return count, found


_ID = re.compile(r'(?<=\sid=")[^"]+(?=")')


def navigation(pages, files):
    """The navigation document's list of pages, [(id, printed page)], or ""
    where none is in files, {the file's address from there: its markup}."""
    where = {}
    for address, markup in files.items():
        for ident in _ID.findall(markup):
            where.setdefault(html.unescape(ident), address)
    items = [f'    <li><a href="{html.escape(where[ident])}#{html.escape(ident)}">'
             f"{html.escape(page)}</a></li>\n" for ident, page in pages if ident in where]
    return ('\n<nav epub:type="page-list" role="doc-pagelist" id="page-list" hidden="hidden">\n'
            "  <ol>\n" + "".join(items) + "  </ol>\n</nav>") if items else ""

"""
epubtypes -- what an EPUB's types would have Pandoc's HTML reader leave out
of a page, kept on the copy it reads (lib/htmlrepair.py).

An epub:type, and some of ARIA's roles, say what an element is in its book: a
chapter, a title page, a note, the reference to one. With epub_html_exts on,
which is what makes an EPUB's notes notes again, Pandoc's reader acts on some
of them before it reads the element (block and inline, in Readers/HTML.hs,
read and measured at 3.15), and each costs a page something of its author's:

- An element typed footnote or rearnote, and each item of a numbered list in
  one typed footnotes or rearnotes or with role="doc-endnotes", is put by
  under its id, and comes back as a note where a reference on the same page
  names it. One that none there names is gone, and a book's notes are most
  often in a file of their own: it came out as its headings, every reference
  to it leading nowhere.
- A reference (a link typed noteref, or with role="doc-noteref") to what the
  reader doesn't take for a note, a paragraph or an element typed endnote,
  is a note with nothing in it.
- A reference's own id is gone, and the note's. Nearly every EPUB's notes
  link back to where they were called, so each had a link to no place in it,
  the number it was the text of standing beside the one Pandoc gives.
- An element whose type holds "titlepage" (a half title page's does) is
  gone, its picture with it, and so is one typed toc.
- A section, an article, an aside, or a nav whose type holds "chapter" gives
  what it holds and not its id, which is what a book's own links to the
  chapter name.

So on the copy a note is one the reader will put back, or it isn't one: a
reference and the element it names on the same page are typed as the reader
wants them, whichever of the types and roles that mean a note the page has,
and any other is passed by, its type and its role under names the reader
doesn't look at (data-ti-type, data-ti-role), which html-source.lua turns
back. A list of notes is read as notes only where each of its items is named,
since the reader takes all of them or none. A note's link back to its
reference, and the number or mark it starts with where that's such a link,
go, since every writer gives a note both; a link back that says something
stays. An id a link still names is on an empty anchor.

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

import bisect
import html
import re
from urllib.parse import unquote

from epubsource import tags

# The types and roles that mean a note, what holds a list of them, and the
# reference to one: EPUB's own, with rearnote, which endnote replaced, and
# ARIA's for publishing.
NOTE = {"footnote", "rearnote", "endnote", "doc-footnote", "doc-endnote"}
NOTES = {"footnotes", "rearnotes", "endnotes", "doc-endnotes"}
REFERENCE = {"noteref", "doc-noteref"}
# Those of them the reader acts on, by the whole of a type or a role.
READ_TYPES = {"footnote", "rearnote", "footnotes", "rearnotes", "noteref", "toc"}
READ_ROLES = {"doc-endnotes", "doc-noteref", "doc-backlink"}
SECTIONS = {"article", "aside", "nav", "section"}
# The elements that the reader reads as part of another, or in a line of
# text, where a type makes no note of them.
NOT_NOTES = set("li dt dd td th tr thead tbody tfoot caption colgroup col figcaption summary "
                "a abbr acronym b bdi bdo big br cite code data dfn em font i img input kbd label "
                "mark math q rp rt ruby s samp small span strike strong sub sup time tt u var "
                "wbr".split())
# An element that only sets off a note's mark, which goes with it.
WRAPPERS = {"b", "bdi", "em", "i", "small", "span", "strong", "sub", "sup"}
# A type worth reading a page for.
_TYPED = re.compile(r"""\b(?:type|role)\s*=\s*["']?[^"'<>]{0,200}(?:note|titlepage|toc|chapter)""",
                    re.I)
_ATTRIBUTE = re.compile(r"""([^\s"'<>/=]+)(?:(\s*=\s*)("[^"]*"|'[^']*'|[^\s"'=<>`]+))?""")
_SHOWN = re.compile(r"[^\s\u00a0]")
# What stands between a note's mark and its text, a no-break space, which
# XHTML most often writes as a reference, among it.
_SPACES = r"(?:[\s\u00a0]|&(?:nbsp|#0{0,5}160|#x0{0,5}a0);)*"
_AFTER_MARK = re.compile(rf"{_SPACES}[.:)\]]?{_SPACES}", re.I)
# The words of a link that only leads back, in English; an arrow or any
# other sign says as much in every language.
_LEADS_BACK = re.compile(r"(?:(?:go |jump )?back|return|jump up)(?: to .{1,40})?", re.I)


def _said(tag):
    """A start tag's attributes, {name: value}, names in lowercase and the
    first of each kept, as the reader looks them up."""
    found = {}
    for match in _ATTRIBUTE.finditer(tag, len(re.match(r"<[^\s/>]*", tag).group(0))):
        value = match.group(3) or ""
        if value[:1] in ("'", '"'):
            value = value[1:-1]
        found.setdefault(match.group(1).lower(), html.unescape(value))
    return found


class _Tag:
    """One tag of a page: where it starts and ends, its name (/p for an end
    tag), what a start tag says, and where the tag that ends its element is
    among the page's, or None."""

    __slots__ = ("start", "end", "name", "said", "closed")

    def __init__(self, start, end, name, said):
        self.start, self.end, self.name, self.said, self.closed = start, end, name, said, None

    def kinds(self):
        """The types and the role it gives its element."""
        said = self.said
        return set((said.get("epub:type", "") + " " + said.get("type", "") + " "
                    + said.get("role", "")).lower().split())

    def read_as(self):
        """The type the reader goes by, an attribute named type before an
        epub:type, and the role."""
        return self.said.get("type", self.said.get("epub:type", "")), self.said.get("role", "")


def _page_tags(markup):
    """A page's tags, each start tag's end tag found: the next of its name
    with none of its name open between them. An item of a list that isn't
    closed, as HTML lets one be, ends where the next begins, or the list
    does. A link another opens in, which HTML has none of, isn't closed: a
    browser ends it there, and links one in another, each read for its
    words, would cost a page the square of their number."""
    found, opened = [], {}
    for start, end, name in tags(markup):
        place = len(found)
        if name.startswith("/"):
            found.append(_Tag(start, end, name, {}))
            if opened.get(name[1:]):
                found[opened[name[1:]].pop()].closed = place
        else:
            found.append(_Tag(start, end, name, _said(markup[start:end])))
            if markup[end - 2] != "/":
                if name == "a":
                    opened.pop(name, None)
                opened.setdefault(name, []).append(place)
    after = None
    for place in range(len(found) - 1, -1, -1):
        one = found[place]
        if one.name == "li" and one.closed is None:
            one.closed = after
        if one.name in ("li", "/ol", "/ul"):
            after = place
    return found


class _Note:
    """An element the reader may take for a note: where its start tag and
    its end are among the page's tags, its id, and whether it's an item of a
    list of notes."""

    __slots__ = ("place", "closed", "ident")

    def __init__(self, place, closed, ident):
        self.place, self.closed, self.ident = place, closed, ident


def _notes(page):
    """(notes, lists): each _Note of a page, in order, and each element
    that holds a list of them, {its place: its items}. An item of a numbered
    list is one, not in another, and nor is an element typed as one that the
    reader reads by itself."""
    notes, lists, end = [], {}, len(page)
    box = done = -1                 # the box being read, and where it ends
    within = -1                     # where the note being read ends
    kept = []                       # the lists open in the box, by name
    for place, one in enumerate(page):
        if box >= 0 and place >= done:
            box, kept = -1, []
        if one.name.startswith("/"):
            if box >= 0 and one.name in ("/ol", "/ul") and kept:
                kept.pop()
            continue
        kinds = one.kinds() if "type" in one.said or "epub:type" in one.said \
            or "role" in one.said else ()
        if box < 0 and place >= within and NOTES.intersection(kinds):
            box, done, kept = place, one.closed or end, []
            lists[box] = []
        elif box >= 0 and one.name in ("ol", "ul"):
            kept.append(one.name)
        elif NOTE.intersection(kinds) and one.name not in NOT_NOTES:
            notes.append(_Note(place, one.closed or end, one.said.get("id", "")))
            within = max(within, one.closed or end)
        elif box >= 0 and one.name == "li" and kept[-1:] == ["ol"] and place >= within:
            notes.append(_Note(place, one.closed or end, one.said.get("id", "")))
            lists[box].append(notes[-1])
            within = one.closed or end
    return notes, lists


def _words(markup):
    """What a piece of a page says, its tags out of it."""
    return " ".join(html.unescape(re.sub(r"<[^<>]*>", "", markup)).split())


def _bare(words):
    return words.strip(" []().:")


class _Copy:
    """A page's markup and the changes to make to it."""

    def __init__(self, markup):
        self.markup, self.page, self.changes = markup, _page_tags(markup), []

    def text(self, one):
        return self.markup[one.start:one.end]

    def pass_by(self, one):
        """Have the reader pass a start tag's type and role by."""
        kind, role = one.read_as()

        def renamed(match):
            name = match.group(1).lower()
            if name in ("type", "epub:type") and self.acted(one, kind):
                return "data-ti-type" + match.group(0)[len(name):]
            if name == "role" and role in READ_ROLES:
                return "data-ti-role" + match.group(0)[len(name):]
            return match.group(0)
        self.write(one, renamed)

    def acted(self, one, kind):
        """Whether the reader acts on an element for its type."""
        return kind in READ_TYPES or "titlepage" in kind \
            or "chapter" in kind and one.name in SECTIONS

    def typed(self, one, kind):
        """Give a start tag the one type the reader goes by."""
        if one.read_as()[0] == kind:
            return
        self.write(one, lambda match: "" if match.group(1).lower() in ("type", "epub:type")
                   else match.group(0), f' epub:type="{kind}"')

    def write(self, one, change, added=""):
        text = self.text(one)
        name = len(re.match(r"<[^\s/>]*", text).group(0))
        self.changes.append((one.start, one.end,
                             text[:name] + added + _ATTRIBUTE.sub(change, text[name:])))

    def anchor(self, at, ident):
        self.changes.append((at, at, f'<span id="{html.escape(ident, quote=True)}"></span>'))

    def written(self):
        pieces, last = [], 0
        for start, end, text in sorted(self.changes, key=lambda change: change[:2]):
            if start < last:
                continue            # in what another change takes out
            pieces += [self.markup[last:start], text]
            last = end
        return "".join(pieces) + self.markup[last:]


def _own_ids(copy, place):
    """(lost, near): the ids of a reference the reader leaves out, its own
    and any in it, and those that stand for the same spot: of what it's the
    whole of, and of an empty anchor before it."""
    page = copy.page
    one = page[place]
    lost = {one.said["id"]} if one.said.get("id") else set()
    lost.update(inner.said["id"] for inner in page[place + 1:one.closed or place + 1]
                if inner.said.get("id"))
    near, at, before = set(), one.start, place - 1
    for _ in range(4):
        if before < 0 or copy.markup[page[before].end:at].strip():
            break
        outer = page[before]
        if outer.name.startswith("/"):
            # An empty element, <a id="r1"></a>, or something else's end.
            before -= 1
            inner = page[before] if before >= 0 else None
            if inner is None or inner.name != outer.name[1:] \
                    or copy.markup[inner.end:outer.start].strip():
                break
            outer = inner
        elif outer.name not in WRAPPERS and outer.name != "a":
            break
        if outer.said.get("id"):
            near.add(outer.said["id"])
        at, before = outer.start, before - 1
    return lost, near


def _first_shown(copy, note):
    """Where a note's text starts, past its tags and the white space
    between them."""
    page, place = copy.page, note.place
    while place < note.closed:
        start = page[place].end
        end = page[place + 1].start if place + 1 < len(page) else len(copy.markup)
        shown = _SHOWN.search(copy.markup, start, end)
        if shown:
            return shown.start()
        place += 1
    return len(copy.markup)


def _mark(copy, place, first):
    """(start, end) of a note's mark or its way back, the link at place in
    the page's tags, with what only sets it off: brackets, a superscript,
    and, where the note starts with it (first is where its text does), the
    point and the space after it."""
    page, markup = copy.page, copy.markup
    ended = page[place].closed
    start, end = page[place].start, page[ended].end
    before, after = place - 1, ended + 1
    while True:
        if start and markup[start - 1] in "[(" and markup[end:end + 1] in ("]", ")"):
            start, end = start - 1, end + 1
        elif before >= 0 and after < len(page) and page[before].end == start \
                and page[after].start == end and page[before].name in WRAPPERS \
                and page[after].name == "/" + page[before].name \
                and not page[before].said.get("id"):
            start, end = page[before].start, page[after].end
            before, after = before - 1, after + 1
        else:
            break
    if start <= first < end:
        end = _AFTER_MARK.match(markup, end).end()
    return start, end


def _settle(copy, elsewhere):
    """Decide a page's notes, and return the ids of those the reader will
    make notes of, which have to stay on their elements."""
    page = copy.page
    notes, lists = _notes(page)
    reach, inside = -1, set()       # the references in a note, which isn't in the page then
    wanted, references = {}, []
    ends = {}
    for note in notes:
        ends[note.place] = note.closed
    for place, one in enumerate(page):
        reach = max(reach, ends.get(place, -1))
        if one.name == "a" and REFERENCE.intersection(one.kinds()):
            references.append(place)
            target = one.said.get("href", "")
            if place < reach:
                inside.add(place)
            elif target.startswith("#") and one.closed is not None:
                wanted.setdefault(target[1:], []).append(place)
    given = {}
    for note in notes:
        given[note.ident] = given.get(note.ident, 0) + 1

    def named(note):
        return note.ident != "" and given[note.ident] == 1 and note.ident in wanted
    real, listed = {}, {note.place for items in lists.values() for note in items}
    for note in notes:
        if note.place in listed:
            continue
        if named(note):
            real[note.ident] = note
            if page[note.place].read_as()[0] not in ("footnote", "rearnote"):
                copy.typed(page[note.place], "footnote")
        else:
            copy.pass_by(page[note.place])
    apart = sorted(note.place for note in real.values())
    for box, items in lists.items():
        if items and all(map(named, items)):
            real.update((note.ident, note) for note in items)
            if not set(page[box].read_as()) & {"footnotes", "rearnotes", "doc-endnotes"}:
                copy.typed(page[box], "footnotes")
        else:
            # One whose notes are each typed as one is read either way,
            # and is left to the reader, which takes it out once it has
            # nothing else in it.
            next_one = bisect.bisect(apart, box)
            if items or next_one == len(apart) or apart[next_one] >= (page[box].closed or len(page)):
                copy.pass_by(page[box])
    for place in references:
        one = page[place]
        target = one.said.get("href", "")
        if not target.startswith("#"):
            continue
        if place in inside or one.closed is None or target[1:] not in real:
            copy.pass_by(one)
        elif one.read_as()[0] != "noteref" and one.read_as()[1] != "doc-noteref":
            copy.typed(one, "noteref")

    # The links that stay, for what they name; a note's own way back, which
    # goes; and the ids that a link still names, on anchors.
    marks, spots, lost = {}, {}, {}
    for ident, note in real.items():
        for place in wanted[ident]:
            own, near = _own_ids(copy, place)
            lost[place] = own
            marks.setdefault(note.place, set()).add(
                _bare(_words(copy.markup[page[place].end:page[page[place].closed].start])))
            for name in own | near:
                spots.setdefault(name, set()).add(note.place)
    linked, reach, note = set(elsewhere), -1, None
    of = {n.place: n for n in real.values()}
    first = {}
    for place, one in enumerate(page):
        if place in of and place >= reach:
            note, reach = of[place], of[place].closed
            first[place] = _first_shown(copy, note)
        within = note is not None and place < reach
        if one.name == "span" and within \
                and "footnote-number" in one.said.get("class", "").split() \
                and one.closed is not None and one.start <= first[note.place] < page[one.closed].end:
            # The number this pipeline writes on a note of an EPUB's.
            copy.changes.append((one.start, _AFTER_MARK.match(
                copy.markup, page[one.closed].end).end(), ""))
        target = one.said.get("href", "")
        if one.name != "a" or not target.startswith("#") or place in lost:
            continue
        words = _bare(_words(copy.markup[one.end:page[one.closed].start])) \
            if within and one.closed is not None and note.place in spots.get(target[1:], ()) \
            else None
        if words is not None and (
                words in marks[note.place] or not any(c.isalnum() for c in words)
                or _LEADS_BACK.fullmatch(words)):
            copy.changes.append((*_mark(copy, place, first[note.place]), ""))
        else:
            linked.update((target[1:], unquote(target[1:])))
            if one.said.get("role") == "doc-backlink" and place not in references:
                copy.pass_by(one)
    for place, idents in lost.items():
        for ident in sorted(idents & linked):
            copy.anchor(page[place].start, ident)
    for ident, note in real.items():
        if ident in linked:
            at = note.place
            inner = page[at + 1] if at + 1 < note.closed else None
            if inner is not None and inner.name == "p" \
                    and not copy.markup[page[at].end:inner.start].strip():
                at += 1
            copy.anchor(page[at].end, ident)
    return set(real)


def kept(markup, elsewhere=()):
    """(markup, ids): a page's markup with what its types would have the
    reader leave out kept, and the ids of the notes the reader makes, which
    stay on the elements that have them. elsewhere: the ids of this page
    that the book's other pages link to."""
    if not _TYPED.search(markup):
        return markup, set()
    copy = _Copy(markup)
    ids = _settle(copy, elsewhere)
    settled = {change[0] for change in copy.changes}
    for one in copy.page:
        kind = one.read_as()[0]
        if one.start not in settled and (
                kind == "toc" or "titlepage" in kind
                or "chapter" in kind and one.name in SECTIONS):
            copy.pass_by(one)
    return copy.written(), ids

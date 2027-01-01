"""
joinpages.py -- a page that goes on with the one before it, made one page
with it.

A program that makes an EPUB may cut a long chapter into several files:
Calibre does where one is over 260 kB, or its styles start a new page,
and names the pieces chapter_split_000.html, chapter_split_001.html, and
on. Its contents names the first alone, so the rest of the chapter was a page of its own,
with no title but the book's. An entry of contents that says
"continues: true" is such a piece (bookcontents.joined_pages), and it's
joined to its page here, for every target but one that gives the sources
back.

After the filter, as the split is (bin/split-pages.py), and for its
reason: the sidecars' rows and the reports are keyed by the source a
table or an image is in, and each piece is one. A piece's headings are
placed under the ones open where the page before it ends, which the
filter is told (HEADINGS_BEFORE, figures-and-tables.lua).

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

import json
import os
import re

# A link to a page of the book, as an intermediate has it.
_TO_PAGE = re.compile(r"([^/#?:]+)\.html(?:#(.*))?\Z", re.S)
_RAW_LINK = re.compile(r"""(\b(?:xlink:)?href\s*=\s*)(["'])([^"'<>]*)\2""", re.I)


def _is_attr(value):
    return (isinstance(value, list) and len(value) == 3 and isinstance(value[0], str)
            and isinstance(value[1], list) and isinstance(value[2], list)
            and all(isinstance(one, str) for one in value[1])
            and all(isinstance(one, list) and len(one) == 2 for one in value[2]))


def _each(node):
    """Every dict and list of a page's blocks, without calling itself."""
    waiting = [node]
    while waiting:
        node = waiting.pop()
        yield node
        waiting.extend(one for one in (node.values() if isinstance(node, dict) else node)
                       if isinstance(one, (dict, list)))


def _ids(blocks):
    return {node[0] for node in _each(blocks) if isinstance(node, list) and _is_attr(node)
            and node[0]}


def _links(blocks, change):
    """Each link's address in blocks, a raw one's too, made change(address)."""
    for node in _each(blocks):
        if not isinstance(node, dict):
            continue
        if node.get("t") == "Link":
            node["c"][2][0] = change(node["c"][2][0])
        elif node.get("t") in ("RawInline", "RawBlock") and node["c"][0].startswith("html"):
            node["c"][1] = _RAW_LINK.sub(
                lambda m: f"{m[1]}{m[2]}{change(m[3])}{m[2]}", node["c"][1])


def _title_id(doc):
    """The id of the H1 the filter made a page's title, or ""."""
    ident = (doc.get("meta", {}).get("title-id") or {}).get("c")
    return ident if isinstance(ident, str) else ""


def _headed(doc):
    """A piece's blocks, under its own H1, where it had one that the filter
    made its title, as the heading of a section of the page it's joined
    to."""
    own = doc.get("meta", {}).get("title-heading")
    if own and own.get("t") == "MetaInlines":
        doc["blocks"].insert(0, {"t": "Header", "c": [2, [_title_id(doc), [], []], own["c"]]})
    return doc["blocks"]


def join(pages, joined, suffix):
    """Join each page of joined, [(page, the page it's joined to)] in the
    order they're read, to its page, among pages, the paths of the filtered
    pages, each its page's name and suffix. Every link of the book to one
    leads to where it is now. Returns the paths that are left; the others'
    files are deleted."""
    paths = {os.path.basename(path)[:-len(suffix)]: path for path in pages}
    joined = [(page, to) for page, to in joined if page in paths and to in paths]
    if not joined:
        return pages
    docs = {}
    for name, path in paths.items():
        with open(path, encoding="utf-8") as fh:
            docs[name] = json.load(fh)
    to, renamed = dict(joined), {page: {} for page, _to in joined}
    # A piece's id that its page has already is the piece's alone, under
    # another name; and the place a piece starts at has one of its own, if
    # a link leads to the piece as a whole.
    taken = {whole: {_title_id(docs[whole]), *_ids(docs[whole]["blocks"])}
             for whole in set(to.values())}

    def free(name, whole):
        while name in taken[whole]:
            name += "-"
        taken[whole].add(name)
        return name
    for page, whole in joined:
        for ident in sorted(_ids(_headed(docs[page]))):
            if ident in taken[whole]:
                renamed[page][ident] = free(f"{page}--{ident}", whole)
            taken[whole].add(ident)
        for node in _each(docs[page]["blocks"]):
            if isinstance(node, list) and _is_attr(node) and node[0] in renamed[page]:
                node[0] = renamed[page][node[0]]
    starts = {}

    def moved(address, here):
        """A link's address in the page here, as it's to be."""
        if address.startswith("#"):
            return "#" + renamed.get(here, {}).get(address[1:], address[1:])
        found = _TO_PAGE.match(address)
        name, place = found.groups() if found else (None, None)
        whole = to.get(name)
        if whole is None:
            # To the page it's joined to now, from a piece of it.
            return "#" + place if here in to and name == to[here] and place else address
        if place:
            place = renamed[name].get(place, place)
        else:
            place = starts.setdefault(name, None) or free(name, whole)
            starts[name] = place
        return f"#{place}" if to.get(here, here) == whole else f"{whole}.html#{place}"
    changed = set()
    for name, doc in docs.items():
        def change(address, here=name):
            new = moved(address, here)
            if new != address:
                changed.add(here)
            return new
        _links(doc["blocks"], change)
    for page, whole in joined:
        start = [{"t": "Div", "c": [[starts[page], [], []], []]}] if starts.get(page) else []
        docs[whole]["blocks"] += start + docs[page]["blocks"]
        changed.add(whole)
    for name in changed - set(to):
        with open(paths[name], "w", encoding="utf-8") as fh:
            json.dump(docs[name], fh, ensure_ascii=False)
    for page in to:
        os.remove(paths[page])
    return [path for name, path in paths.items() if name not in to]

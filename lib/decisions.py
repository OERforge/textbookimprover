"""
decisions -- what a part's last run left for a person to decide, as data a
program can show, and a person's answers written into the part's sidecars.

A run writes its questions as reports and reads the answers from sidecars,
both CSV files for a spreadsheet (docs/sidecar-reference.md). A program that puts the
questions to a person itself, a front end, needs more than a report's row to
put one well: the words around a picture, and a table's cells. asked() gives
them, from the reports and from the pages as the run read them; answer()
writes the answers where the next run reads them, each in place of the row
that had its key, everything else in the file as it was.

Three kinds of thing are asked about, those a person can answer from what
they're shown:

- a picture with no alt text, or with alt text that says nothing about it;
- a table's header cells, which the run guessed or the page marks, and a
  description where it has none;
- a link whose text is its own address.

What's asked holds a stranger's text, so whoever shows it shows it as plain
text, never as markup. Each piece of it is cut at SAID characters, a table
at ROWS rows and COLUMNS columns, and each list at MOST entries, "more"
saying how many were left out.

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
import shutil
import time
from urllib.parse import unquote

import players
import projectpaths
import sidecars
import tablecensus

DECORATIVE = "[decorative]"
# What a table's headers cell may say here (docs/sidecar-reference.md).
HEADERS = ("first-row", "first-column", "both", "none", "layout")
MOST, SAID, AROUND, ROWS, COLUMNS = 1000, 400, 160, 12, 10

# Each sidecar's columns, in the order every reader takes them, which are its
# report's; the first is its key.
COLUMNS_OF = {
    "image-alt.csv": ["Image", "Alt", "Source", "Reason", "CurrentAlt", "Drafted by", "Reviewed"],
    "table-headers.csv": ["key", "headers", "split-at", "caption-rows", "part-captions",
                          "source", "label", "preview", "drafted-by", "reviewed"],
    "table-captions.csv": ["Label", "Description", "Source", "Excerpt", "Drafted by", "Reviewed"],
    "bare-links.csv": ["URL", "Replacement", "Title", "Source", "Context", "Drafted by",
                       "Reviewed"],
}
REPORT_OF = {"image-alt.csv": "image-alt-missing.csv",
             "table-headers.csv": "table-headers-new.csv",
             "table-captions.csv": "table-captions-missing.csv",
             "bare-links.csv": "bare-links-new.csv"}


def _rows(path, columns):
    """A sidecar's or a report's rows as {column: value}, by place, as every
    reader takes them, a header row wherever it is left out."""
    if not os.path.isfile(path):
        return []
    rows = []
    with sidecars.opened(path) as fh:
        for row in sidecars.csv_rows(fh):
            if not row or not row[0].strip() or row[0].strip().lower() == columns[0].lower():
                continue
            row = row + [""] * (len(columns) - len(row))
            rows.append(dict(zip(columns, row), beyond=row[len(columns):]))
    return rows


def _report(project, sidecar, part):
    return _rows(project.report(REPORT_OF[sidecar], part), COLUMNS_OF[sidecar])


def cut(text, most=SAID):
    """Text on one line, no longer than most, for showing."""
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


# --------------------------------------------------------------------------
# a page, as the run read it
# --------------------------------------------------------------------------

class Page:
    """One page's intermediate: its words in order, where in them each
    picture comes, and its tables. A page that isn't there, or can't be
    read, has none of either."""

    def __init__(self, path):
        self.pieces, self.length = [], 0
        self.pictures = {}          # its address: (where in the words, its caption, its kind)
        self.tables = []            # as the header pre-pass counts them
        self._captions = []
        self.places = {"by key": {}, "by place": {}}
        try:
            with open(path, encoding="utf-8") as fh:
                self._walk(json.load(fh)["blocks"])
            self._place()
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            pass                    # not there, or nested past what Python reads
        self.words = "".join(self.pieces)

    def _say(self, text):
        self.pieces.append(text)
        self.length += len(text)

    def _walk(self, node):
        # A stack of its own, so a page nested deep can't end the program:
        # what's to be walked, last first. A string in it is an attribute's
        # or an address, never a word of the page.
        stack = [node]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(reversed(node))
            elif isinstance(node, dict):
                kind, held = node.get("t"), node.get("c")
                if kind == "Str":
                    self._say(held)
                elif kind in ("Space", "SoftBreak", "LineBreak"):
                    self._say(" ")
                elif kind in ("Code", "CodeBlock", "Math"):
                    self._say(held[1])
                elif kind == "Image":
                    self.pictures.setdefault(held[2][0], (
                        self.length, self._captions[-1] if self._captions else "",
                        players.kind(node) or "picture"))
                elif kind == "_caption ends":
                    self._captions.pop()
                elif kind in ("RawInline", "RawBlock", "Note"):
                    continue
                elif kind == "Figure":
                    self._captions.append(cut(tablecensus._stringify(held[1])))
                    stack += [{"t": "_caption ends"}, _SPACE, held[2]]
                elif kind == "Table":
                    self.tables.append(node)
                    stack += [_SPACE, held[3:]]
                elif held is not None:
                    stack += [_SPACE, held] if kind in _BLOCKS else [held]

    def _place(self):
        """The page's tables, by their keys, and by their places as the
        filter names them ("table-1"), one it makes a figure not counted."""
        n = 0
        for table in self.tables:
            self.places["by key"].setdefault(tablecensus.key_from_pandoc(table), table)
            if not _is_figure(table):
                n += 1
                self.places["by place"][f"table-{n}"] = table

    def around(self, at):
        """(the words before a place in the page, the words after)."""
        before = " ".join(self.words[max(0, at - 4 * AROUND):at].split())
        after = " ".join(self.words[at:at + 4 * AROUND].split())
        return (("…" + before[-AROUND:]) if len(before) > AROUND else before,
                (after[:AROUND] + "…") if len(after) > AROUND else after)


_SPACE = {"t": "Space"}
_BLOCKS = {"Para", "Plain", "Header", "LineBlock"}


def _cells(table):
    """A table's rows for showing, and its size: [[text]], cut, a cell that
    spans others once with blanks after it, and [rows, columns]."""
    grid = tablecensus.view_from_pandoc(table).grid
    shown = []
    for row in grid[:ROWS]:
        cells = []
        for n, cell in enumerate(row[:COLUMNS]):
            cells.append("" if n and row[n - 1] is cell else cut(cell.text, 120))
        shown.append(cells)
    return shown, [len(grid), max((len(row) for row in grid), default=0)]


def _is_figure(table):
    """Whether a table holds pictures and no word of its own, which the
    filter makes a figure and doesn't count among its page's tables."""
    cells = [cell for row in tablecensus.view_from_pandoc(table).grid for cell in row]
    return any(cell.image for cell in cells) and not any(cell.text.strip() for cell in cells)


# --------------------------------------------------------------------------
# what's asked
# --------------------------------------------------------------------------

def asked(folder=".", part=None):
    """What the part's reports leave to decide: {"pictures": [...],
    "tables": [...], "links": [...], "more": {...}, "titles": {...}}, titles
    the book's own for the pages the rest name.

    A picture is {key, kind, file, pages, why, alt, before, after, caption}:
    kind "picture", "video", or "audio", since what plays needs a
    description too; file its path in the part's folder, or "" for one held
    in the page's own markup (a data: address, which is its key); alt what
    it says now, before and after the words around it on the first of its
    pages. A table is {key,
    caption_key, page, label, headers, by, why, rows, size}: headers the
    value drafted for it and by whom, "page" for the page's own marked cells
    or "guess"; key None where only a description is asked for, and
    caption_key None where only its headers are. A table whose headers the
    page marks, and that has a description, isn't asked about. A link is
    {url, pages, context}."""
    project = projectpaths.of(folder)
    pages = {}

    def page(stem):
        if stem not in pages:
            pages[stem] = Page(project.page(stem, part))
        return pages[stem]
    found = {"pictures": _pictures(project, part, page), "tables": _tables(project, part, page),
             "links": [{"url": cut(row["URL"], 2000), "context": cut(row["Context"]),
                        "pages": [name.strip() for name in row["Source"].split(";")]}
                       for row in _report(project, "bare-links.csv", part)]}
    titles = _titles(project)
    order = {stem: n for n, stem in enumerate(titles)}
    more, named = {}, set()
    for name, entries in found.items():
        # As a reader comes to them: a page's in the book's order, and on a
        # page in its own.
        entries.sort(key=lambda one: (order.get((one.get("pages") or [one["page"]])[0],
                                                len(order)), one.pop("at", 0)))
        if len(entries) > MOST:
            more[name] = len(entries) - MOST
            del entries[MOST:]
        named.update(stem for one in entries for stem in one.get("pages") or [one["page"]])
    return dict(found, more=more, titles={stem: title for stem, title in titles.items()
                                          if title and stem in named})


def _titles(project):
    """{page: its title, or ""} of each page project.contents names, in its
    order."""
    import oerconfig
    found = {}
    stack = [(oerconfig.inline_project(project.project_file()) or {}).get("contents")]
    while stack:
        entry = stack.pop()
        if isinstance(entry, str):
            found.setdefault(entry, "")
        elif isinstance(entry, list):
            stack.extend(reversed(entry))
        elif isinstance(entry, dict):
            if entry.get("page"):
                found.setdefault(str(entry["page"]), cut(entry.get("title") or "", 200))
            stack.extend(value for value in entry.values() if isinstance(value, list))
    return found


def _pictures(project, part, page):
    pictures = {}
    for row in _report(project, "image-alt.csv", part):
        one = pictures.get(row["Image"])
        if one:
            one["pages"][row["Source"]] = True
            continue
        one = {"key": row["Image"], "kind": "picture", "file": unquote(row["Image"]),
               "pages": {row["Source"]: True},
               "why": cut(row["Reason"]), "alt": cut(row["CurrentAlt"], 2000),
               "before": "", "after": "", "caption": ""}
        # A page's own media/ is keyed under the page's name.
        shown, own = page(row["Source"]), row["Source"] + "/"
        for address in (row["Image"], row["Image"][len(own):] if row["Image"].startswith(own)
                        else None):
            if address in shown.pictures:
                at, one["caption"], one["kind"] = shown.pictures[address]
                one["file"], one["at"] = unquote(address), at
                one["before"], one["after"] = shown.around(at)
                break
        if row["Image"].lower().startswith("data:"):
            one["file"] = ""
        pictures[row["Image"]] = one
    return [dict(one, pages=list(one["pages"])) for one in pictures.values()]


def _tables(project, part, page):
    by_page, tables = {}, []
    for row in _report(project, "table-headers.csv", part):
        stem = os.path.splitext(row["source"])[0]
        one = {"key": row["key"], "caption_key": None, "page": stem,
               "label": cut(row["label"]), "headers": row["headers"].strip(),
               "by": "guess" if row["headers"].strip() else "", "why": "", "rows": [], "size": []}
        by_page.setdefault(stem, []).append(one)
        tables.append(one)
    said = {row["key"]: row for row in _rows(
        project.report("table-headers-report.csv", part),
        ["key", "source", "label", "preview", "declared", "supplier", "guess", "reason",
         "status", "note"])}
    # The tables with no description's row yet, by their page and their key,
    # and by their page and their label, the next to be given one last.
    waiting = {}
    for stem, ones in by_page.items():
        places = page(stem).places
        order = {key: n for n, key in enumerate(places["by key"])}
        for one in ones:
            one["at"] = order.get(one["key"], len(order))
            row = said.get(one["key"], {})
            one["why"] = cut(row.get("reason", ""))
            if row.get("supplier") == "source":
                one["by"] = "page"
            table = places["by key"].get(one["key"])
            if table:
                one["rows"], one["size"] = _cells(table)
        for one in reversed(ones):
            for by in ("key", "label"):
                waiting.setdefault((stem, by, one[by]), []).append(one)
    for row in _report(project, "table-captions.csv", part):
        stem = row["Source"]
        # The table it's of: by its place on the page, where it's named by
        # that, and by its label; and either way only where the words the
        # report gives are the ones the table begins with.
        table = page(stem).places["by place"].get(row["Label"].split("#")[-1])
        by = ("key", tablecensus.key_from_pandoc(table)) if table else ("label", row["Label"])
        ones = waiting.get((stem, *by), [])
        while ones and ones[-1]["caption_key"] is not None:
            ones.pop()          # given one by the other of the two
        if ones and _begins(ones[-1]["rows"], row["Excerpt"]):
            ones.pop()["caption_key"] = row["Label"]
            continue
        one = {"key": None, "caption_key": row["Label"], "page": stem, "label": cut(row["Label"]),
               "headers": "", "by": "", "why": "", "rows": [], "size": [], "at": 0}
        if table and _begins(_cells(table)[0], row["Excerpt"]):
            one["rows"], one["size"] = _cells(table)
        elif row["Excerpt"].strip():
            one["rows"] = [[cut(row["Excerpt"])]]
        tables.append(one)
    return [one for one in tables if one["caption_key"] or one["by"] != "page"]


def _begins(rows, excerpt):
    """Whether a table shown as rows begins with the words a report gives of
    it, which it cuts at sixty characters."""
    first = next((cell for row in rows for cell in row if cell), "")
    excerpt = " ".join(excerpt.split())
    if excerpt.endswith("..."):
        return first.startswith(excerpt[:-3].rstrip())
    return first == excerpt or first.endswith("…") and excerpt.startswith(first[:-1])


# --------------------------------------------------------------------------
# what's answered
# --------------------------------------------------------------------------

def _named(value, what, most=4000):
    """An answer's value: text on one line, or a ValueError."""
    if not isinstance(value, str):
        raise ValueError(f"{what} isn't text")
    if len(value) > most:
        raise ValueError(f"{what} is longer than {most} characters")
    return " ".join(value.split())


def answer(answers, by="", folder=".", part=None, when=None):
    """Write a person's answers into the part's sidecars, for the next run:
    answers as {"pictures": [{key, alt}], "tables": [{key, headers,
    caption_key, caption}], "links": [{url, replacement, title}]}, by the
    reviewer's name or initials. An alt of "[decorative]" marks a picture so,
    and a blank one keeps what the picture says now; a table's headers is one
    of HEADERS, and either of its two answers may be left out. Each row keeps
    what its report says of it, and says who reviewed it and the day (when),
    and whether TextbookImprover drafted what stands. Returns {sidecar's
    name: how many rows were written}. Raises ValueError for an answer that
    isn't in this form, with nothing written."""
    project = projectpaths.of(folder)
    reviewed = " ".join([*_named(by, "the reviewer's name", 200).split(),
                         when or time.strftime("%Y-%m-%d")])
    written = {name: {} for name in COLUMNS_OF}
    reports = {name: {row[columns[0]]: row for row in reversed(_report(project, name, part))}
               for name, columns in COLUMNS_OF.items()}

    def row(name, key, reviewer="Reviewed", **values):
        columns = COLUMNS_OF[name]
        written[name][key] = dict({column: "" for column in columns},
                                  **reports[name].get(key, {}))
        written[name][key].update({columns[0]: key, reviewer: reviewed}, **values)
    for one in answers.get("pictures", ()):
        alt = _named(one.get("alt"), "a picture's alt text")
        row("image-alt.csv", _key(one.get("key"), reports["image-alt.csv"]), Alt=DECORATIVE if sidecars.is_decorative(alt)
            else alt)
    for one in answers.get("tables", ()):
        if one.get("headers"):
            key, headers = _key(one.get("key")), one["headers"]
            if headers not in HEADERS:
                raise ValueError(f"{headers!r} isn't a way a table's headers can be")
            drafted = reports["table-headers.csv"].get(key, {}).get("headers", "").strip()
            row("table-headers.csv", key, reviewer="reviewed", headers=headers,
                **{"drafted-by": "TI" if drafted == headers else ""})
        if one.get("caption"):
            row("table-captions.csv", _key(one.get("caption_key")),
                Description=_named(one["caption"], "a table's description"))
    for one in answers.get("links", ()):
        row("bare-links.csv", _key(one.get("url")),
            Replacement=_named(one.get("replacement") or "", "a link's text"),
            Title=_named(one.get("title") or "", "a link's title"))
    for name, rows in written.items():
        if rows:
            merge(project.sidecar(name, part), name, rows)
    return {name: len(rows) for name, rows in written.items() if rows}


def _key(value, asked=()):
    """An answer's key. One longer than any name is only taken where it was
    asked about: a picture's address is the picture, held in the page."""
    if not isinstance(value, str) or not value.strip() \
            or len(value) > 4000 and value not in asked:
        raise ValueError("an answer names nothing it's an answer to")
    return value


def merge(path, name, rows):
    """A sidecar with rows ({key: {column: value}}) in it, each in place of
    the last that had its key, or after them all, a row that repeats a key
    left out, and everything else as it was, and written whole beside the
    file before it takes its place. One that isn't UTF-8 is made so first,
    as a run makes it, the file as it was kept beside it."""
    columns = COLUMNS_OF[name]
    _said, why = sidecars.rewrite_as_utf8(path)
    if why:
        raise ValueError(why)
    left, kept = dict(rows), []
    for row in reversed(_rows(path, columns)):
        key = row[columns[0]].strip()
        if key not in rows:
            kept.append(row)
        elif key in left:
            kept.append(left.pop(key))
    kept.reverse()
    kept += left.values()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, temporary = projectpaths.mkstemp(suffix="-" + name, dir=os.path.dirname(path))
    with os.fdopen(handle, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(columns)
        for row in kept:
            writer.writerow([row.get(column) or "" for column in columns]
                            + row.get("beyond", []))
    if os.path.isfile(path):
        shutil.copymode(path, temporary)
    else:
        projectpaths.as_written(temporary)
    os.replace(temporary, path)

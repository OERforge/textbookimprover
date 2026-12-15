"""
reviewcounts.py -- how many of the values a part's sidecars supply were
drafted by TextbookImprover or a model, kind by kind and drafter by
drafter, and how many of those a person has checked, for the colophon an
entry asks to say so (contents' review: true).

A sidecar's last two columns say who drafted a value (Drafted by: blank
for a person, TI for TextbookImprover, a model's name) and who checked
it (Reviewed: blank until a person has). The sidecars are inputs, so
every build of a release counts the same. A part's run counts them once
(counts) and leaves them for the EPUB's and the PDF's builders (write,
read), which read them back as data: a drafter's name is text from the
sidecar, cut to a line of printable characters.

    counts(paths)        # [(kind, drafter, drafted, checked)]
    write(path, found)   # as JSON, for the builders
    read(path)           # back, checked; None where there's none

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

import languages
import sidecars

NAME = "review-counts.json"

# Where each sidecar keeps its value, and its Drafted by and Reviewed
# columns, by position, since the readers read by position: the report
# a sidecar's rows are pasted from puts them last.
COLUMNS = {
    "image_alt": ((1,), 5, 6),
    "table_captions": ((1,), 4, 5),
    "table_headers": ((1,), 8, 9),
    "bare_links": ((1, 2), 5, 6),
    "slide_titles": ((1,), 3, 4),
    "reading_order": ((1,), 5, 6),
    "drawn_lists": ((1, 2), 6, 7),
    "languages": languages.REVIEW,
}
# A row whose first cell is one of these is a header row.
HEADER_WORDS = {"image", "label", "table", "file", "key", "url", "slide", "source", "list"}
# What a value of each kind is, for the colophon: (what of, one, many).
KINDS = {
    "image_alt": ("the descriptions of", "image", "images"),
    "table_captions": ("the descriptions of", "table", "tables"),
    "table_headers": ("the header cells of", "table", "tables"),
    "bare_links": ("the text of", "link", "links"),
    "languages": ("the language of", "page", "pages"),
    "slide_titles": ("the titles of", "slide", "slides"),
    "reading_order": ("the reading order of", "slide", "slides"),
    "drawn_lists": ("the items of", "list drawn with marks", "lists drawn with marks"),
}
LONGEST_NAME = 80


def drafter_name(value):
    """A Drafted by cell as the colophon names it: TI as
    TextbookImprover, any other on one line of printable characters, cut
    to LONGEST_NAME."""
    text = " ".join("".join(ch if ch.isprintable() else " " for ch in str(value)).split())
    if text.upper() == "TI":
        return "TextbookImprover"
    return text[:LONGEST_NAME]


def rows(path, columns):
    """(drafter, checked) for each row of a sidecar whose value is drafted
    (Drafted by filled in); a row without the columns is a person's."""
    values, drafted, reviewed = columns
    if not path or not os.path.isfile(path):
        return
    with sidecars.opened(path) as fh:
        for row in sidecars.csv_rows(fh):
            if not row or row[0].strip().lower() in HEADER_WORDS:
                continue
            row = row + [""] * (max(values + (drafted, reviewed)) + 1 - len(row))
            if any(row[i].strip() for i in values) and row[drafted].strip():
                yield drafter_name(row[drafted]), bool(row[reviewed].strip())


def counts(paths):
    """[(kind, drafter, drafted, checked)] over the sidecars paths names
    by their setting's key, in KINDS' order and each drafter as first
    met."""
    found = []
    for kind in KINDS:
        tally = {}
        for drafter, checked in rows(paths.get(kind), COLUMNS[kind]):
            done = tally.setdefault(drafter, [0, 0])
            done[0] += 1
            done[1] += int(checked)
        found += [(kind, drafter, n, k) for drafter, (n, k) in tally.items()]
    return found


def write(path, found):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump([list(item) for item in found], fh)


def read(path):
    """What write left, checked as data: None where there's none or it
    isn't of that form."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    out = []
    for item in data:
        if not (isinstance(item, list) and len(item) == 4 and item[0] in KINDS
                and isinstance(item[1], str) and all(isinstance(v, int) and v >= 0
                                                    for v in item[2:])
                and item[3] <= item[2]):
            return None
        out.append((item[0], drafter_name(item[1]), item[2], item[3]))
    return out

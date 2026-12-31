"""A remediated copy of an author's own HTML page: the decisions made about
it in the sidecars, written back into the page as text edits, the rest of
it as the author wrote it. For a book kept as hand-maintained HTML; a page
saved from a platform is better fixed in the platform.

- **Tables.** A header declaration from the table-headers sidecar, never a
  guess (see docxremediate): a header row's cells become <th scope="col">,
  a header column's <th scope="row">. A table the sidecar says is a layout
  table gets role="presentation", and one it gives headers, or none, loses
  a layout role the page had given it. A table is found by its position
  among the page's tables, as Pandoc numbers them, and changed only when
  its row count and first cell are what the pre-pass saw.
- **Images.** Alt text from the image-alt sidecar, matched by the image's
  path, extension aside; `[decorative]` gives alt="". An SVG that draws one
  picture and nothing else (htmlrepair.svg_pictures) is given the text as
  its name, or hidden.
- **Links.** From the bare-links sidecar, a bare link's title, and its
  replacement address, which replaces both the address and the text.
- **Captions.** A description from the table-captions sidecar: for a table
  with no label anywhere, as its <caption>; for one whose label is a
  paragraph beside it, joined to the end of that paragraph, where it
  stands, as the rendered page joins it; for one whose own <caption> is
  its label alone, joined to the end of the caption. The filter records
  which table it gave each description to, by position (the sidecar's key
  names the table as the filter sees the page, which can differ from the
  file), and the copy finds that table as it does for headers.
- **Language.** The page's language (lib/languages.py) as lang on <html>,
  when it has none; and languages.csv's row, when it gives another, in
  place of the page's own, its <html>'s and its <body>'s, lang and
  xml:lang alike.

Copyright 2026 Robert Szarka
"""

import bisect
import html as htmllib
import os
import re
import shutil
from urllib.parse import unquote

import headercells
import htmlparse
import htmlrepair
import sidecars
from names import case_match
import projectpaths

P = projectpaths.of

TABLE_TAG = re.compile(r"<table\b[^>]*>|</table\s*>", re.I)
ROW_TAG = re.compile(r"<table\b[^>]*>|</table\s*>|<tr\b[^>]*>|</tr\s*>", re.I)
# A tag's attributes, up to its ">" or to the "/>" that closes it. A page
# from an EPUB is XHTML, where <td/> is an empty cell and <a id="x"/> an
# anchor, each closed, as Pandoc reads them in any page. Taken for an
# opening, the first was written <th/ scope="col"> with the cell after it
# inside, and the second hid every link up to the next </a>.
ATTRIBUTES = r"((?:[^>/]|/(?!>))*)"
# A link and where one ends, read through htmlparse.opened_matches.
LINK = re.compile(r"<a\b" + ATTRIBUTES + r">(.*?)</a\s*>", re.I | re.S)
LINK_CLOSE = re.compile(r"</a\s*>", re.I)
# A picture, read through htmlparse.opened_matches.
IMAGE = re.compile(r"<img\b[^>]*>", re.I)
IMAGE_OPENING = re.compile(r"<img\b", re.I)
# A video's or a sound's own tag, where one ends, and the files it names
# within it, read through htmlparse.opened_matches as a picture is.
MEDIUM = re.compile(r"<(video|audio)\b[^>]*>", re.I)
MEDIUM_OPENING = re.compile(r"<(?:video|audio)\b", re.I)
MEDIUM_CLOSE = re.compile(r"</(video|audio)\b", re.I)
MEDIUM_FILE = re.compile(r"<source\b[^>]*>", re.I)
MEDIUM_FILE_OPENING = re.compile(r"<source\b", re.I)
# A cell: its name, its attributes, and what it holds, None for <td/>.
CELL = re.compile(r"<(td|th)\b" + ATTRIBUTES + r"(?:/>|>(.*?)</\1\s*>)", re.I | re.S)
CELL_OPENING = re.compile(r"<(?:td|th)\b", re.I)
CELL_CLOSE = re.compile(r"</t[dh]\s*>", re.I)
# A table's role, any, and a layout table's: presentation, or none, ARIA's
# other name for it.
ROLE = re.compile(r"""\srole\s*=\s*("[^"]*"|'[^']*'|[^\s"'=<>`]+)""", re.I)
LAYOUT_ROLE = re.compile(r"""\srole\s*=\s*(["']?)\s*(?:presentation|none)\s*\1(?=[\s/>])""", re.I)


def table_spans(page):
    """[(start, end)] of every <table>, nested ones included, in document
    order, which is the order Pandoc numbers them in."""
    spans, stack = [], []
    for m in TABLE_TAG.finditer(page):
        if m.group(0).lower().startswith("<table"):
            stack.append(len(spans))
            spans.append([m.start(), None])
        elif stack:
            spans[stack.pop()][1] = m.end()
    return [tuple(s) for s in spans if s[1] is not None]


def _own_rows(table):
    rows, depth, start = [], 0, None
    for m in ROW_TAG.finditer(table):
        tag = m.group(0).lower()
        if tag.startswith("<table"):
            depth += 1
        elif tag.startswith("</table"):
            depth -= 1
        elif depth == 1 and tag.startswith("<tr"):
            start = m.start()
        elif depth == 1 and tag.startswith("</tr") and start is not None:
            rows.append((start, m.end()))
            start = None
    return rows


def _text(fragment):
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _begins_as(cell, first):
    """Whether a table's first cell, CELL's match or None, is the one the
    pre-pass saw, by the first of its words."""
    return bool(cell) and _text(cell.group(3) or "").startswith(first[:30])


def _header_cell(match, scope):
    """The cell as a header cell of the scope, or, holding nothing but
    white space, as a data cell, as the pages write one
    (lib/headercells.py). One closed as it opens (<td/>) holds nothing."""
    if match.group(3) is None:
        return match.group(0)
    attrs = re.sub(r'\sscope\s*=\s*("[^"]*"|\'[^\']*\'|\S+)', "", match.group(2))
    header = '<th%s scope="%s">%s</th>' % (attrs, scope, match.group(3))
    return headercells.empty_as_data(header)[0]


def _first_cell(row):
    """CELL.search(row), each cell's opening tried once at most for its
    tag's end (htmlparse.opened_matches): the search read on to the row's
    end from each <td> in a run with no </td>."""
    cells = htmlparse.opened_matches(CELL, row, CELL_CLOSE, CELL_OPENING)
    return cells[0] if cells else None


def _row_cells(row, scope, first_only):
    count = 0

    def one(m):
        nonlocal count
        count += 1
        if first_only and count > 1:
            return m.group(0)
        return _header_cell(m, scope)
    return htmlparse.opened_sub(CELL, one, row, CELL_CLOSE, CELL_OPENING)


def _with_role(table, layout):
    """A table's markup with role="presentation" on its start tag, any
    other role it had gone, or, not layout, with a layout role gone."""
    tag = TABLE_TAG.match(table).group(0)
    if layout:
        new = re.sub(r"^<table\b", '<table role="presentation"', ROLE.sub("", tag), flags=re.I)
    else:
        new = LAYOUT_ROLE.sub("", tag)
    return new + table[len(tag):]


def remediate_tables(page, resolved):
    """Each table's sidecar declaration written into its cells, or for
    layout, its start tag. Returns (page, counts)."""
    counts = {"header_rows": 0, "header_columns": 0, "skipped": 0, "undecided": 0,
              "layout_tables": 0, "layout_undone": 0}
    spans = table_spans(page)
    edits = []
    for entry in resolved:
        value = entry.get("headers")
        if entry.get("supplier") != "sidecar":
            counts["undecided"] += entry.get("supplier") == "guess" and value in (
                "first-row", "first-column", "both")
            continue
        if value not in ("first-row", "first-column", "both", "none", "layout"):
            continue
        index = entry.get("index")
        if not isinstance(index, int) or index >= len(spans):
            counts["skipped"] += 1
            continue
        start, end = spans[index]
        table = page[start:end]
        rows = _own_rows(table)
        first = _first_cell(table[rows[0][0]:rows[0][1]]) if rows else None
        if len(rows) != entry.get("rows") or (
                entry.get("first") and not _begins_as(first, entry["first"])):
            counts["skipped"] += 1
            continue
        if value == "layout":
            new = _with_role(table, True)
            if new != table:
                counts["layout_tables"] += 1
                edits.append((start, end, new))
            continue
        head = len(entry.get("caption_rows") or [])
        new = _with_role(table, False)
        counts["layout_undone"] += new != table
        for i, (r_start, r_end) in reversed(list(enumerate(rows))):
            row = new[r_start:r_end]
            if value in ("first-row", "both") and i == head:
                row = _row_cells(row, "col", False)
            elif value in ("first-column", "both") and i > head - (value == "first-column"):
                row = _row_cells(row, "row", True)
            new = new[:r_start] + row + new[r_end:]
        counts["header_rows"] += value in ("first-row", "both")
        counts["header_columns"] += value in ("first-column", "both")
        if new != table:
            edits.append((start, end, new))
    for start, end, new in sorted(edits, reverse=True):
        page = page[:start] + new + page[end:]
    return page, counts


def remediate_captions(page, applied, resolved):
    """applied: [(position, how, key, description)] the filter recorded for the
    page; resolved: the pre-pass's entries for it, which give each table's
    shape. Returns (page, counts)."""
    counts = {"captions": 0, "captions_left": 0, "labels_joined": 0}
    shapes = {e.get("index"): e for e in resolved}
    spans = table_spans(page)
    edits = []
    for position, how, key, description in applied:
        if how in ("label-after", "label-before") and position < len(spans):
            start, end = spans[position]
            if how == "label-after":
                para = re.compile(r"\s*(?:<!--.*?-->\s*)*(<p\b[^>]*>)(.*?)(</p\s*>)",
                                  re.I | re.S).match(page, end)
            else:
                # The paragraph's content bounded: never across a </p>.
                paras = list(re.finditer(r"(<p\b[^>]*>)((?:(?!</p\s*>).)*)(</p\s*>)"
                                         r"\s*(?:<!--.*?-->\s*)*\Z", page[:start], re.I | re.S))
                para = paras[-1] if paras else None
            if para and _text(para.group(2)) == " ".join(key.split()):
                edits.append((para.start(3), " " + htmllib.escape(description, quote=False)))
                counts["labels_joined"] += 1
            else:
                counts["captions_left"] += 1
            continue
        if how == "caption" and position < len(spans):
            # The table's own caption, its label alone: the description
            # joins it, inside the caption.
            start, end = spans[position]
            table = page[start:end]
            opening = TABLE_TAG.match(table)
            cap = re.compile(r"\s*(?:<!--.*?-->\s*)*(<caption\b[^>]*>)(.*?)"
                             r"(</caption\s*>)", re.I | re.S).match(
                                 table, opening.end()) if opening else None
            if cap and _text(cap.group(2)) == " ".join(key.split()):
                edits.append((start + cap.start(3),
                              " " + htmllib.escape(description, quote=False)))
                counts["labels_joined"] += 1
            else:
                counts["captions_left"] += 1
            continue
        if how != "position":
            counts["captions_left"] += 1
            continue
        entry = shapes.get(position)
        if entry is None or position >= len(spans):
            counts["captions_left"] += 1
            continue
        start, end = spans[position]
        table = page[start:end]
        rows = _own_rows(table)
        first = _first_cell(table[rows[0][0]:rows[0][1]]) if rows else None
        opening = TABLE_TAG.match(table)
        if len(rows) != entry.get("rows") or not opening \
                or re.match(r"\s*<caption\b", table[opening.end():], re.I) \
                or (entry.get("first") and not _begins_as(first, entry["first"])):
            counts["captions_left"] += 1
            continue
        at = start + opening.end()
        edits.append((at, "<caption>%s</caption>" % htmllib.escape(description, quote=False)))
        counts["captions"] += 1
    for at, text in sorted(edits, reverse=True):
        page = page[:at] + text + page[at:]
    return page, counts


def image_key(src, base=None):
    """The image-alt sidecar's key for an image's src: decoded, without
    ./ or the extension. With base, the folder the page is in, a path
    naming no file there is the file it names in another case, if one
    does, as the conversion reads it."""
    path = unquote(src.replace("\\", "/"))
    path = path[2:] if path.startswith("./") else path
    if base and "://" not in path and not os.path.isabs(path) \
            and not os.path.isfile(P(base).referenced(path)):
        path = path.replace("\\", "/")         # one written as %5C
        cased = next(filter(None, (case_match(folder, path)
                                   for folder in P(base).reference_folders())), None)
        if cased:
            path = cased.replace(os.sep, "/")
    return os.path.splitext(path)[0]


# What an SVG's start tag says of it to a reader who can't see it.
SVG_NAMING = ("role", "aria-label", "aria-labelledby", "aria-hidden")


def svg_said(page, one, alt):
    """An SVG that draws one picture (htmlrepair.SvgPicture), given the
    alternative text alt as its name and its title, or, alt None, hidden
    from a reader who can't see it. None for one whose start tag can't be
    read to its end (htmlrepair.without_attributes), which is left as it
    is."""
    tag = htmlrepair.without_attributes(f"<svg {one.attributes.strip()}>", SVG_NAMING)
    if tag is None:
        return None
    attributes = tag[len("<svg"):-1].rstrip()
    after = page[one.opened:one.end]
    if alt is None:
        said = ' aria-hidden="true"'
    else:
        said = ' role="img" aria-label="%s"' % htmllib.escape(alt, quote=True)
        text = htmllib.escape(alt, quote=False)
        if one.titled:
            start, end = (at - one.opened for at in one.titled)
            after = after[:start] + text + after[end:]
        else:
            after = f"<{one.prefix}title>{text}</{one.prefix}title>" + after
    return f"<{one.prefix}svg{attributes}{said}>{after}"


def _src(tag):
    """A tag's src, or None."""
    src = re.search(r'\ssrc\s*=\s*("([^"]*)"|\'([^\']*)\')', tag, re.I)
    if not src:
        return None
    return htmllib.unescape(src.group(2) if src.group(2) is not None else src.group(3))


def media_files(page):
    """[(match, address)] of each video and sound in the page: its own
    tag, and the file it's known by, as the conversion reads one
    (bin/players.lua): its src, or else the first <source> before it ends."""
    files = [(m.start(), _src(m.group(0))) for m in htmlparse.opened_matches(
        MEDIUM_FILE, page, None, MEDIUM_FILE_OPENING)]
    starts = [start for start, _address in files]
    ends, found = {"video": [], "audio": []}, []
    for m in MEDIUM_CLOSE.finditer(page):
        ends[m.group(1).lower()].append(m.start())
    for m in htmlparse.opened_matches(MEDIUM, page, None, MEDIUM_OPENING):
        address = _src(m.group(0))
        if not address and not m.group(0).endswith("/>"):
            closings = ends[m.group(1).lower()]
            first, end = bisect.bisect(starts, m.start()), bisect.bisect(closings, m.start())
            if first < len(files) and end < len(closings) and files[first][0] < closings[end]:
                address = files[first][1]
        if address:
            found.append((m, address if "://" in address else address.split("#", 1)[0]))
    return found


def remediate_images(page, alts, base=None, stem=None):
    """alts: {path without extension: alt, or None for decorative}; base,
    the page's folder (image_key); stem, the page's name, which a picture
    in media/ is keyed under, as the pages key it (sidecars.page_media_key).
    A video or a sound gets its description as its aria-label, where a
    page's is read first; one marked decorative is left as it is. Returns
    (page, counts)."""
    counts = {"described": 0, "decorative": 0}
    if not alts:
        return page, counts

    def key_of(path):
        """The path's key in alts, or None."""
        for key in (sidecars.page_media_key(stem, sidecars.pandoc_uri(path)),
                    os.path.splitext(path[2:] if path.startswith("./") else path)[0]):
            if key in alts:
                return key
        key = image_key(path, base)
        return key if key in alts else None

    def one(m):
        tag = m.group(0)
        src = _src(tag)
        key = None if src is None else key_of(src)
        if key is None:
            return tag
        alt = alts[key]
        tag = htmlrepair.without_attributes(tag, ("alt",))
        if tag is None:
            return m.group(0)
        end = -2 if tag.endswith("/>") else -1
        counts["decorative" if alt is None else "described"] += 1
        return tag[:end].rstrip() + ' alt="%s"' % htmllib.escape(alt or "", quote=True) \
            + (" />" if end == -2 else ">")
    page = htmlparse.opened_sub(IMAGE, one, page, None, IMAGE_OPENING)
    pieces, last = [], 0
    for m, address in media_files(page):
        key = key_of(address)
        if key is None or alts[key] is None:
            continue
        tag = htmlrepair.without_attributes(m.group(0), ("aria-label",))
        if tag is None:
            continue
        end = -2 if tag.endswith("/>") else -1
        pieces += [page[last:m.start()], tag[:end].rstrip(),
                   ' aria-label="%s"' % htmllib.escape(alts[key], quote=True), tag[end:]]
        last = m.end()
        counts["described"] += 1
    page, pieces, last = "".join(pieces) + page[last:], [], 0
    for picture in htmlrepair.svg_pictures(page):
        key = key_of(htmllib.unescape(picture.src))
        if key is None:
            continue
        said = svg_said(page, picture, alts[key])
        if said is None:
            continue
        pieces += [page[last:picture.start], said]
        last = picture.end
        counts["decorative" if alts[key] is None else "described"] += 1
    return "".join(pieces) + page[last:], counts


def remediate_links(page, links):
    """links: {address: (replacement, title)}. A bare link, its text its
    own address, gets its title, and its replacement as its text, and as
    its address too when the replacement is one. Returns (page, counts)."""
    counts = {"links": 0, "replaced": 0}
    if not links:
        return page, counts

    def one(m):
        attrs, text = m.group(1), m.group(2)
        href = re.search(r'\shref\s*=\s*("([^"]*)"|\'([^\']*)\')', attrs, re.I)
        if not href:
            return m.group(0)
        address = htmllib.unescape(href.group(2) if href.group(2) is not None else href.group(3))
        if address not in links or _text(text) != address:
            return m.group(0)
        replacement, title = links[address]
        if replacement:
            if sidecars.is_address(replacement):
                attrs = attrs.replace(href.group(0),
                                      ' href="%s"' % htmllib.escape(replacement, quote=True))
            text = htmllib.escape(replacement, quote=False)
            counts["replaced"] += 1
        if title and not re.search(r"\stitle\s*=", attrs, re.I):
            attrs += ' title="%s"' % htmllib.escape(title, quote=True)
            counts["links"] += 1
        return "<a%s>%s</a>" % (attrs, text)
    return htmlparse.opened_sub(LINK, one, page, LINK_CLOSE), counts


def replace_language_of(page, language):
    """The page's language, language, in place of its own: lang and
    xml:lang on <html>, lang added there where it has none, and on <body>
    where it says one. Returns (page, 1 or 0)."""
    changed = page
    for name in ("html", "body"):
        tag = re.search(r"<%s\b[^>]*>" % name, changed, re.I)
        if not tag:
            continue
        start = tag.group(0)
        new = re.sub(r"""(\s(?:xml:)?lang\s*=\s*)(?:"[^"]*"|'[^']*')""",
                     lambda m: m.group(1) + '"%s"' % htmllib.escape(language, quote=True), start,
                     flags=re.I)
        if name == "html" and not re.search(r"\slang\s*=", new, re.I):
            new = new[:-1].rstrip() + ' lang="%s">' % htmllib.escape(language, quote=True)
        changed = changed[:tag.start()] + new + changed[tag.end():]
    return changed, int(changed != page)


def remediate_language(page, language):
    """lang on <html>, when it has none. Returns (page, 1 or 0)."""
    if not language:
        return page, 0
    tag = re.search(r"<html\b[^>]*>", page, re.I)
    if not tag or re.search(r"\slang\s*=", tag.group(0), re.I):
        return page, 0
    new = tag.group(0)[:-1].rstrip() + ' lang="%s">' % htmllib.escape(language, quote=True)
    return page[:tag.start()] + new + page[tag.end():], 1


def alt_rows(path):
    """{image path without its extension: alt, or None for decorative}
    from an image-alt sidecar."""
    found = {}
    if not path or not os.path.exists(path):
        return found
    with sidecars.opened(path) as fh:
        for row in sidecars.dict_rows(fh):
            image, alt = (row.get("Image") or "").strip(), (row.get("Alt") or "").strip()
            if image and alt:
                found[os.path.splitext(image)[0]] = None if sidecars.is_decorative(alt) else alt
    return found


def caption_rows(path):
    """{page: [(position, how, key, description)]} from the file the filter
    writes (CAPTIONS_APPLIED), each table once."""
    import csv
    found, seen = {}, set()
    if not path or not os.path.exists(path):
        return found
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) < 5 or not row[1].strip().isdigit():
                continue
            stem, position = row[0], int(row[1])
            if (stem, position) in seen:
                continue
            seen.add((stem, position))
            found.setdefault(stem, []).append((position, row[2], row[3], row[4]))
    return found


def link_rows(path):
    """{address: (replacement, title)} from a bare-links sidecar."""
    found = {}
    if not path or not os.path.exists(path):
        return found
    with sidecars.opened(path) as fh:
        for row in sidecars.dict_rows(fh):
            url = (row.get("URL") or "").strip()
            replacement, title = (row.get("Replacement") or "").strip(), (row.get("Title") or "").strip()
            if url and (replacement or title):
                found[url] = (replacement, title)
    return found


def remediate(source, destination, tables=None, alts=None, links=None, language=None,
              captions=None, replace_language=False):
    """Write destination, a copy of source with the decisions applied:
    language the page's lang where it has none, or in place of its own
    with replace_language. Returns a dict of counts."""
    with open(source, "rb") as fh:
        raw = fh.read()
    page = raw.decode("utf-8")
    counts = {}
    new, found = remediate_tables(page, tables or [])
    counts.update(found)
    new, found = remediate_captions(new, captions or [], tables or [])
    counts.update(found)
    new, found = remediate_images(new, alts or {}, os.path.dirname(os.path.abspath(source)),
                                  os.path.splitext(os.path.basename(source))[0])
    counts.update(found)
    new, found = remediate_links(new, links or {})
    counts.update(found)
    counts["relanguaged"] = 0
    if language and replace_language:
        new, counts["relanguaged"] = replace_language_of(new, language)
        counts["language"] = 0
    else:
        new, counts["language"] = remediate_language(new, language)
    handle, temporary = projectpaths.mkstemp(suffix=".html",
                                         dir=os.path.dirname(os.path.abspath(destination)))
    os.close(handle)
    with open(temporary, "wb") as fh:
        fh.write(raw if new == page else new.encode("utf-8"))
    projectpaths.as_written(temporary)
    shutil.move(temporary, destination)
    counts["changed"] = int(new != page)
    return counts

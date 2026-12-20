"""A remediated copy of an author's own Pandoc Markdown file: the decisions
made about it in the sidecars, written into the text where each element
is, the rest of the file exactly as the author wrote it. Nothing is
parsed and written again, so every construct Pandoc Markdown has survives
as written; what's found and changed is confirmed against Pandoc's own
reading of the file, and anything that can't be confirmed is left alone
and counted.

- **Images.** Alt text from the image-alt sidecar, between ![ and ];
  `[decorative]` empties it and adds .decorative to the image's
  attributes. Each image's syntax is found by a scanner that follows
  Pandoc's rules (a destination runs to the parenthesis that balances the
  opening one, spaces and all), and a path is changed only when the
  scanner finds it as many times as Pandoc reads it, which rules out
  syntax inside code.
- **Links.** From the bare-links sidecar, a bare link, <url> or
  [url](url), becomes [replacement](replacement "title"), since <url>
  can't carry a title; counted the same way.
- **Captions.** A description from the table-captions sidecar, found as
  the filter recorded it (see htmlremediate): a Table: line for a table
  with none, inside its div if it's in one, as far in as the table in a
  list item, a definition, or a block quote, read back as the table's
  caption or taken out again and counted, or joined to the end of a label
  paragraph beside it, or of a caption that is the label alone, before
  any attributes the caption ends with. A table is found as a stretch of
  lines that Pandoc's Markdown reader reads as exactly that table, by its
  place among the tables the filter numbers, which a note's table isn't
  among. A table written in HTML gets none, a raw block holding one:
  markdown-html.lua reads it into as many tables as its header rows split
  it into, or none. The tables after one are found all the same, the
  filter's positions read from the file as the run reads it, with
  markdown-html.lua (filtered_tables), each Markdown table in order among
  them and the rest the HTML's; where they can't be lined up so, nor are
  the tables after it.
- **Language.** The page's language (lib/languages.py) as lang in the
  front matter, when it has none; and languages.csv's row, when it gives
  another, in place of its own.

Copyright 2026 Robert Szarka
"""

import json
import os
import re
import subprocess
from collections import Counter
from urllib.parse import unquote

import sidecars
import pandocrun
from names import case_match
import projectpaths

P = projectpaths.of

ESC = re.compile(r"\\([^A-Za-z0-9\s])")
SPLIT = "<!-- TIQ-SPLIT -->"


def unescape(text):
    return ESC.sub(r"\1", text)


def escape_inline(text):
    return re.sub(r"([\\\[\]*_`<])", r"\\\1", text)


HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(os.path.dirname(HERE), "bin")
MARKDOWN_READER = os.path.join(BIN, "markdown-reader.lua")
MARKDOWN_HTML_FILTER = os.path.join(BIN, "markdown-html.lua")


def read(text):
    """Pandoc's reading of Markdown, as the conversion reads it."""
    result = subprocess.run([*pandocrun.PANDOC, "-f", "markdown", "-t", "json"], input=text,
                            capture_output=True, text=True)
    if result.returncode != 0:
        return {"blocks": []}
    try:
        return pandocrun.loads(result.stdout)
    except pandocrun.TooDeep:
        # Nested deeper than _all and the walks here go by calling
        # themselves, nothing found; the run that reads the page stops on
        # it, saying so.
        return {"blocks": []}


def _all(node, out):
    if isinstance(node, dict):
        out.append(node)
        _all(node.get("c"), out)
    elif isinstance(node, list):
        for item in node:
            _all(item, out)
    return out


def elements(blocks, kind):
    return [e for e in _all(blocks, []) if e.get("t") == kind]


def _plain(inlines):
    return "".join(x.get("c", "") if x.get("t") == "Str" else " " if x.get("t") == "Space" else ""
                   for x in inlines)


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

def scan_images(text):
    """Each image's syntax: {"alt": (start, end), "dest": destination as
    Pandoc reads it, "end": just past it, "attr": (start, end) of an
    attribute block after it, or None}."""
    refs = {k.lower(): unescape(v) for k, v in
            re.findall(r"^\s{0,3}\[((?:[^][\\]|\\.)+)\]:\s*<?([^\s>]+)>?", text, re.M | re.S)}
    found, i = [], 0
    while True:
        i = text.find("![", i)
        if i < 0:
            return found
        if i > 0 and text[i - 1] == "\\":
            i += 2
            continue
        j, depth = i + 2, 1
        while j < len(text) and depth:
            if text[j] == "\\":
                j += 2
                continue
            depth += {"[": 1, "]": -1}.get(text[j], 0)
            j += 1
        if depth:
            return found
        alt = (i + 2, j - 1)
        dest, end = None, j
        if text[j:j + 1] == "(":
            k, p = j + 1, 1
            while k < len(text) and p:
                if text[k] == "\\":
                    k += 2
                    continue
                p += {"(": 1, ")": -1}.get(text[k], 0)
                k += 1
            inner = re.sub(r'(?<!\s)\s+("[^"]*"|\'[^\']*\')\s*$', "", text[j + 1:k - 1]).strip()
            if inner.startswith("<") and inner.endswith(">"):
                inner = inner[1:-1]
            dest, end = unescape(inner), k
        elif text[j:j + 1] == "[":
            close = text.find("]", j)
            key = (text[j + 1:close] or text[alt[0]:alt[1]]).lower()
            dest, end = refs.get(key), close + 1
        if dest is not None:
            attr = re.compile(r"\{[^}\n]*\}").match(text, end)
            found.append({"alt": alt, "dest": dest, "end": end,
                          "attr": (attr.start(), attr.end()) if attr else None})
        i = j


def sidecar_key(target, base=None):
    """The image-alt sidecar's key for a Markdown image's path: forward
    slashes, as the conversion makes it (portable_media_paths), decoded,
    without the extension. With base, the folder the source is in, a path
    naming no file there is the file it names in another case, if one
    does, as the conversion reads it."""
    path = unquote(target.replace("\\", "/"))
    path = path[2:] if path.startswith("./") else path
    if base and not os.path.isabs(path) and not os.path.isfile(P(base).referenced(path)):
        cased = next(filter(None, (case_match(folder, path)
                                   for folder in P(base).reference_folders())), None)
        if cased:
            path = cased.replace(os.sep, "/")
    return os.path.splitext(path)[0]


def remediate_images(text, doc, alts, base=None, stem=None):
    """alts: {path without extension: alt, or None for decorative}; base,
    the source's folder (sidecar_key); stem, the source's name, which a
    picture in media/ is keyed under, as the pages key it
    (sidecars.page_media_key). Returns (text, counts)."""
    counts = {"described": 0, "decorative": 0, "images_skipped": 0}
    if not alts:
        return text, counts
    wanted, read_as = Counter(), {}
    for e in elements(doc["blocks"], "Image"):
        # The path as Pandoc's reader writes it, which the pages' key is
        # made from, and decoded, as the author's text has it.
        target = unquote(e["c"][2][0])
        wanted[target] += 1
        read_as.setdefault(target, e["c"][2][0])
    scanned = scan_images(text)
    written = Counter(unquote(o["dest"]) for o in scanned)
    edits = []
    for target, n in wanted.items():
        key = sidecars.page_media_key(stem, read_as[target])
        if key not in alts:
            key = sidecar_key(target, base)
        if key not in alts:
            continue
        if written[target] != n:
            counts["images_skipped"] += n
            continue
        alt = alts[key]
        for o in scanned:
            if unquote(o["dest"]) != target:
                continue
            edits.append((o["alt"][0], o["alt"][1], "" if alt is None else escape_inline(alt)))
            if alt is None:
                counts["decorative"] += 1
                if o["attr"] is None:
                    edits.append((o["end"], o["end"], "{.decorative}"))
                elif ".decorative" not in text[o["attr"][0]:o["attr"][1]]:
                    # After the last attribute, keeping the author's spacing
                    # before the brace: { width=50% } -> { width=50% .decorative }.
                    attr = text[o["attr"][0]:o["attr"][1]]
                    inner = attr[1:-1]
                    trailing = inner[len(inner.rstrip()):]
                    edits.append((o["attr"][0], o["attr"][1],
                                  "{" + inner.rstrip() + " .decorative" + trailing + "}"))
            else:
                counts["described"] += 1
    for start, end, new in sorted(edits, key=lambda e: e[0], reverse=True):
        text = text[:start] + new + text[end:]
    return text, counts


# ---------------------------------------------------------------------------
# Bare links
# ---------------------------------------------------------------------------

def remediate_links(text, doc, links):
    """links: {address: (replacement, title)}. Returns (text, counts)."""
    counts = {"links": 0, "replaced": 0, "links_skipped": 0}
    if not links:
        return text, counts
    bare = Counter(e["c"][2][0] for e in elements(doc["blocks"], "Link")
                   if _plain(e["c"][1]) == e["c"][2][0])
    edits = []
    for url, n in bare.items():
        if url not in links:
            continue
        pattern = re.compile(r"<" + re.escape(url) + r">|\[" + re.escape(url) + r"\]\(\s*<?"
                             + re.escape(url) + r'>?(?:\s+("[^"]*"|\'[^\']*\'))?\s*\)')
        spots = list(pattern.finditer(text))
        if len(spots) != n:
            counts["links_skipped"] += n
            continue
        replacement, title = links[url]
        # An address replaces the link's address and its text; other text,
        # its text alone.
        address = replacement if sidecars.is_address(replacement) else url
        shown = escape_inline(replacement) if replacement and address == url else address
        for m in spots:
            kept = m.group(1)[1:-1] if m.group(1) else ""
            label = title or kept
            new = "[%s](%s%s)" % (shown, address,
                                  ' "%s"' % label.replace('"', '\\"') if label else "")
            edits.append((m.start(), m.end(), new))
            counts["replaced"] += bool(replacement)
            counts["links"] += bool(title)
    for start, end, new in sorted(edits, key=lambda e: e[0], reverse=True):
        text = text[:start] + new + text[end:]
    return text, counts


# ---------------------------------------------------------------------------
# Tables and their captions
# ---------------------------------------------------------------------------

def _shape(node):
    return re.sub(r'\["[^"]*", \[', '["", [', json.dumps(node, sort_keys=True))


# A raw HTML table's opening tag, which markdown-html.lua reads into tables,
# anywhere in a raw block: a <figure> or a <div> written as one block, as
# the markdown target writes a figure with an id, holds its table.
HTML_TABLE = re.compile(r"<table[\s>/]", re.I)


# A table's rule: a pipe table's line of dashes, a simple or multiline
# table's, or a grid table's border, after a list item's or a quote's own
# marks and spaces.
TABLE_RULE = re.compile(r"^[ \t>]*(?:\+[-=:]|\|[ \t]*:?-|:?-{3,})")


def read_as_run(text):
    """The blocks of Pandoc's reading of Markdown as a run reads a page
    (convert.py's read_markdown_to_json): its own reader, and raw HTML
    read as HTML by markdown-html.lua, a table written in HTML made the
    tables the filter numbers; None where that reading fails."""
    result = subprocess.run([*pandocrun.PANDOC, "-f", MARKDOWN_READER, "-t", "json",
                             "--lua-filter=" + MARKDOWN_HTML_FILTER],
                            input=text, capture_output=True, text=True)
    if result.returncode != 0:
        return None
    try:
        blocks = pandocrun.loads(result.stdout).get("blocks", [])
    except pandocrun.TooDeep:
        return None
    return _raw_read(blocks)


# A raw block that opens with a table or a figure, which
# figures-and-tables.lua's RawBlock reads as HTML before it numbers a
# page's tables, as a Markdown target writes either.
RAW_TABLE_OR_FIGURE = re.compile(r"\s*<[tf][ai][bg]")


class _Unread(Exception):
    """A raw block the figures filter would read that Pandoc couldn't."""


def _raw_read(blocks):
    """blocks with each raw HTML block the figures filter reads as a table
    or a figure (RAW_TABLE_OR_FIGURE: one block, a Table or a Figure) so
    read, as the filter numbers it; None where one can't be read."""
    def walk(node):
        if isinstance(node, list):
            out = []
            for item in node:
                if (isinstance(item, dict) and item.get("t") == "RawBlock"
                        and item["c"][0] in ("html", "html5")
                        and RAW_TABLE_OR_FIGURE.match(item["c"][1])):
                    done = subprocess.run([*pandocrun.PANDOC, "-f", "html", "-t", "json"],
                                          input=item["c"][1], capture_output=True, text=True)
                    if done.returncode != 0:
                        raise _Unread()
                    try:
                        read_blocks = pandocrun.loads(done.stdout).get("blocks", [])
                    except pandocrun.TooDeep:
                        raise _Unread() from None
                    if len(read_blocks) == 1 and read_blocks[0].get("t") in ("Table", "Figure"):
                        item = read_blocks[0]
                    out.append(item)
                else:
                    out.append(walk(item))
            return out
        if isinstance(node, dict) and "c" in node:
            return dict(node, c=walk(node["c"]))
        return node
    try:
        return walk(blocks)
    except _Unread:
        return None


def _table_words(table):
    """A table's words and its shape in rows, to tell one table from
    another across two readings: the filters a run reads with can change
    a cell's markup, not its words."""
    rows = list(table["c"][3][1])
    for body in table["c"][4]:
        rows.extend(body[2])
        rows.extend(body[3])
    rows.extend(table["c"][5][1])
    words = [_letters("".join(x.get("c", "") for x in _all(cell[4], [])
                              if x.get("t") in ("Str", "Code") and isinstance(x.get("c"), str)))
             for row in rows for cell in row[1]]
    return len(rows), tuple(words)


def filtered_tables(text, doc):
    """[index or None] for each table the filter numbers on the page, in
    its order: the index, in numbered_tables(doc, through=True), of the
    Markdown table it is, or None for one of a table written in HTML, or
    for one that can't be told from one; or None where the two readings
    can't be lined up, each Markdown table in order and each once, or
    text holds no table written in HTML.

    A Markdown table is given a place only where it has one place alone:
    a table written in HTML with the rows and words of a Markdown table
    beside it can take that table's place, and taking each Markdown
    table's first place gave the HTML table's description to the
    Markdown table and left the Markdown table's own out (measured,
    2026-12-20). The first place a table can take, with each table before
    it in its first, and the last, with each after it in its last, are
    the same where it has one alone; where they aren't, neither table
    gets a description, and the tables that have one place still do."""
    plain, cut = numbered_tables(doc["blocks"], through=True)
    if not cut:
        return None
    blocks = read_as_run(text)
    if blocks is None:
        return None
    run, _ = numbered_tables(blocks, through=True)
    keys = [_table_words(t) for t in plain]
    found = [_table_words(t) for t in run]
    first, j = [], 0
    for place, key in enumerate(found):
        if j < len(keys) and key == keys[j]:
            first.append(place)
            j += 1
    if j != len(keys):
        return None
    last, j = [], len(keys) - 1
    for place in range(len(found) - 1, -1, -1):
        if j >= 0 and found[place] == keys[j]:
            last.append(place)
            j -= 1
    last.reverse()
    out = [None] * len(found)
    for index, place in enumerate(first):
        if place == last[index]:
            out[place] = index
    return out


def numbered_tables(blocks, through=False):
    """(tables, cut): the tables figures-and-tables.lua numbers, in its
    order (number_tables: a table, then those in its head's and bodies'
    cells; a div's, a block quote's, a figure's, a list item's, a
    definition's), the filter's position of each its index here; up to
    the first table written in HTML, where cut is True. markdown-html.lua
    reads that one into as many tables as its header rows split it into,
    or none (html-source.lua), so the filter's positions past it aren't
    the reading's. Before, a description for the table after one was
    written under the table after that (2026-11-01). through: every table
    Pandoc's reader reads as one, past a table written in HTML too, cut
    saying whether there was one; filtered_tables lines them up with the
    filter's positions."""
    tables = []
    seen = []

    def walk(blocks):
        for block in blocks:
            kind, c = block.get("t"), block.get("c")
            if kind == "RawBlock" and c[0] in ("html", "html5") and HTML_TABLE.search(c[1]):
                if not through:
                    return True
                seen.append(True)
                continue
            if kind == "Table":
                tables.append(block)
                rows = list(c[3][1])
                for body in c[4]:
                    rows.extend(body[3])
                if any(walk(cell[4]) for row in rows for cell in row[1]):
                    return True
            elif kind in ("Div", "Figure"):
                if walk(c[-1]):
                    return True
            elif kind == "BlockQuote":
                if walk(c):
                    return True
            elif kind in ("BulletList", "OrderedList"):
                if any(walk(item) for item in (c if kind == "BulletList" else c[1])):
                    return True
            elif kind == "DefinitionList":
                if any(walk(d) for _, definitions in c for d in definitions):
                    return True
        return False

    cut = walk(blocks)
    return tables, cut or bool(seen)


def table_stretches(text, doc, order=False):
    """([(first line, end line, wrapped)] for each table the filter numbers
    (numbered_tables), in its order, or None where it can't be found: the
    stretch of lines between blank lines, up to six together, that
    Pandoc's reader reads as exactly that table, alone or inside one div;
    and which positions are a table written in HTML's, a set, or True
    where one ended the list. Past a table written in HTML, the list goes
    on where filtered_tables lines the two readings up: order, its
    answer where the caller has it already, since it reads the file
    again with Pandoc, and each raw block the figures filter reads."""
    lines = text.split("\n")
    if order is False:
        order = filtered_tables(text, doc)
    if order is not None:
        tables, _ = numbered_tables(doc["blocks"], through=True)
        found = _stretches(lines, tables)
        return ([found[i] if i is not None else None for i in order],
                {k for k, i in enumerate(order) if i is None})
    tables, cut = numbered_tables(doc["blocks"])
    return _stretches(lines, tables), cut


def _stretches(lines, tables):
    """table_stretches' stretches for tables, Pandoc's tables in the
    filter's order."""
    if not tables:
        return []
    stretches, start = [], None
    for i, line in enumerate(lines + [""]):
        if line.strip() and start is None:
            start = i
        elif not line.strip() and start is not None:
            stretches.append((start, i))
            start = None
    candidates = []
    for k in range(len(stretches)):
        for width in range(1, 7):
            if k + width > len(stretches):
                break
            a, b = stretches[k][0], stretches[k + width - 1][1]
            chunk = "\n".join(lines[a:b])
            # A stretch with an unclosed div or code fence would swallow
            # the rest of the batch, and can't be a whole table anyway.
            if len(re.findall(r"^:{3,}\s*\S", chunk, re.M)) != len(re.findall(r"^:{3,}\s*$", chunk, re.M)) \
                    or len(re.findall(r"^[^\S\n]*(```|~~~)", chunk, re.M)) % 2:
                continue
            if "|" in chunk or "--" in chunk or "+-" in chunk:
                candidates.append((a, b, chunk))
    parsed = read(("\n\n" + SPLIT + "\n\n").join(c[2] for c in candidates))["blocks"]
    segments, current = [], []
    for block in parsed:
        if block.get("t") == "RawBlock" and SPLIT in block["c"][1]:
            segments.append(current)
            current = []
        else:
            current.append(block)
    segments.append(current)
    places = {}
    for (a, b, _), segment in zip(candidates, segments):
        inside = elements(segment, "Table")
        if len(segment) != 1 or len(inside) != 1:
            continue
        places.setdefault(_shape(inside[0]), []).append((a, b, segment[0].get("t") != "Table"))
    out, used = [], Counter()
    for table in tables:
        options = places.get(_shape(table), [])
        # The shortest stretch for each table, in order: a longer one
        # holds the same table with a neighbor.
        options = sorted(options, key=lambda o: (o[0], o[1] - o[0]))
        chosen = None
        for option in options:
            if used[option[:2]] == 0 and (not out or out[-1] is None or option[0] >= out[-1][1]):
                chosen = option
                break
        if chosen:
            used[chosen[:2]] += 1
        out.append(chosen)
    return out


# A table's caption line as Pandoc's reader takes one (tableCaption,
# Readers/Markdown.hs): up to three spaces, then "Table:", "table:", or
# ":", the caption, and the attributes that may end it ({#tbl:costs}),
# which the reader takes off the caption.
CAPTION_LINE = re.compile(r"^ {0,3}(?:[Tt]able)?:\s*(.*?)\s*(\{[^{}]*\})?\s*$")


def _same_words(markdown, key):
    """Whether Markdown's words are key's, the label the filter saw: as
    written, or as Pandoc reads them where markup is in the way, a label
    in bold or italics (**Table 1.1**) being the label it reads as."""
    want = " ".join(key.split())
    if " ".join(markdown.split()) == want:
        return True
    if not re.search(r"[*_`\\]", markdown):
        return False
    words = []
    for node in _all(read(markdown).get("blocks", []), []):
        if node.get("t") == "Str":
            words.append(node["c"])
        elif node.get("t") in ("Space", "SoftBreak", "LineBreak"):
            words.append(" ")
    return " ".join("".join(words).split()) == want


def remediate_captions(text, doc, applied):
    """applied: [(position, how, key, description)] the filter recorded for
    the page. Returns (text, counts)."""
    counts = {"captions": 0, "labels_joined": 0, "captions_left": 0, "captions_html": 0}
    if not applied:
        return text, counts
    order = filtered_tables(text, doc)
    places, cut = table_stretches(text, doc, order)
    lines = text.split("\n")
    inserts = []                      # (line index, lines to insert)
    appends = []                      # (line index, text, where in it or None for the end)
    for position, how, key, description in applied:
        place = places[position] if position < len(places) else None
        if place is None:
            html = position in cut if isinstance(cut, set) else cut and position >= len(places)
            counts["captions_html" if html else "captions_left"] += 1
            continue
        a, b, wrapped = place
        if how == "position":
            at = b - 1 if wrapped and re.match(r"^[ \t>]*:{3,}\s*$", lines[b - 1]) else b
            # Inside a div, the caption line directly before the closing
            # fence, as a book written by hand has it. In a list item, a
            # definition, or a block quote, as far in as the table's rule
            # (its last line of dashes, or a grid table's border), which
            # starts where the table does, the stretch's last table being
            # the table, and after a quote's own blank line: at
            # the margin, it was a paragraph after the list or the quote,
            # its table still without a caption (2026-11-01). The table's
            # last line had been the measure, which a lazy line of a quote
            # or a simple table's right-aligned first cell isn't.
            rule = next((line for line in reversed(lines[a:at]) if TABLE_RULE.match(line)),
                        lines[at - 1])
            prefix = re.match(r"[ \t>]*", rule).group(0)
            inserts.append((at, [prefix.rstrip() if ">" in prefix else "",
                                 prefix + "Table: " + description], position, description))
            counts["captions"] += 1
            continue
        if how == "caption":
            # The table's own caption line, its label alone: the
            # description joins it, before its attributes if it has any.
            hit = None
            for i in range(a, min(b, len(lines))):
                m = CAPTION_LINE.match(lines[i])
                if m and _same_words(m.group(1), key):
                    hit = (i, m.end(1) if m.group(2) else None)
            if hit is not None:
                appends.append((hit[0], " " + description, hit[1]))
                counts["labels_joined"] += 1
            else:
                counts["captions_left"] += 1
            continue
        # A label paragraph: the next stretch after the table, or the one
        # before it, whose text is the label.
        if how == "label-after":
            s = b
            while s < len(lines) and not lines[s].strip():
                s += 1
            e = s
            while e < len(lines) and lines[e].strip():
                e += 1
        else:
            e = a
            while e > 0 and not lines[e - 1].strip():
                e -= 1
            s = e
            while s > 0 and lines[s - 1].strip():
                s -= 1
        if s < e and _same_words(" ".join(lines[s:e]), key):
            appends.append((e - 1, " " + description, None))
            counts["labels_joined"] += 1
        else:
            counts["captions_left"] += 1
    for index, extra, at in appends:
        line = lines[index]
        lines[index] = line.rstrip() + extra if at is None else line[:at] + extra + line[at:]

    def written(chosen):
        out = list(lines)
        for index, block, _, _ in sorted(chosen, key=lambda i: i[0], reverse=True):
            out[index:index] = block
        return "\n".join(out)
    # Each Table: line read back as its table's caption, or taken out and
    # counted: where the stretch held more than the table, a div's next
    # paragraph, the line went after it, and read as a paragraph.
    # Past a table written in HTML, a position is the filter's, which
    # order turns into the Markdown table's own among Pandoc's reading's.
    if not inserts:
        tables = []
    elif order is not None:
        tables, _ = numbered_tables(read(written(inserts))["blocks"], through=True)
    else:
        tables, _ = numbered_tables(read(written(inserts))["blocks"])

    def index(position):
        return order[position] if order is not None else position
    kept = [i for i in inserts if index(i[2]) is not None and index(i[2]) < len(tables)
            and _letters(description_of(tables[index(i[2])])) == _letters(i[3])]
    counts["captions"] -= len(inserts) - len(kept)
    counts["captions_left"] += len(inserts) - len(kept)
    return written(kept), counts


def _letters(text):
    return re.sub(r"[\W_]+", "", text).lower()


def description_of(table):
    """A table's caption's words, as Pandoc read it."""
    return " ".join(e["c"] for e in _all(table["c"][1][1], []) if e.get("t") == "Str")


# ---------------------------------------------------------------------------
# Language, and the file
# ---------------------------------------------------------------------------

def remediate_language(text, language):
    """lang in the front matter when it has none. Returns (text, 1 or 0)."""
    if not language:
        return text, 0
    front = re.match(r"---[ \t]*\n(.*?)\n(---|\.\.\.)[ \t]*(\n|$)", text, re.S)
    if front:
        if re.search(r"^lang\s*:", front.group(1), re.M):
            return text, 0
        at = front.end(1)
        return text[:at] + "\nlang: " + language + text[at:], 1
    return "---\nlang: " + language + "\n---\n\n" + text, 1


def replace_language(text, language):
    """language in place of the front matter's lang, or added where it has
    none. Returns (text, 1 or 0)."""
    front = re.match(r"---[ \t]*\n(.*?)\n(---|\.\.\.)[ \t]*(\n|$)", text, re.S)
    if front:
        line = re.search(r"^lang\s*:.*$", front.group(1), re.M)
        if line:
            start, end = front.start(1) + line.start(), front.start(1) + line.end()
            new = "lang: " + language
            return (text, 0) if text[start:end] == new else (text[:start] + new + text[end:], 1)
    return remediate_language(text, language)


def remediate(source, destination, alts=None, links=None, captions=None, language=None,
              replace=False):
    """Write destination, a copy of source with the decisions applied:
    language the front matter's lang where it has none, or in place of its
    own with replace. Returns a dict of counts."""
    with open(source, "rb") as fh:
        raw = fh.read()
    text = raw.decode("utf-8")
    counts = {}
    # Captions first, while the lines are the author's: the table stretches
    # are found in the text as read.
    new, found = remediate_captions(text, read(text), captions or [])
    counts.update(found)
    new, found = remediate_images(new, read(new), alts or {},
                                  os.path.dirname(os.path.abspath(source)),
                                  os.path.splitext(os.path.basename(source))[0])
    counts.update(found)
    new, found = remediate_links(new, read(new), links or {})
    counts.update(found)
    counts["relanguaged"] = 0
    if language and replace:
        new, counts["relanguaged"] = replace_language(new, language)
        counts["language"] = 0
    else:
        new, counts["language"] = remediate_language(new, language)
    os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
    with open(destination, "wb") as fh:
        fh.write(raw if new == text else new.encode("utf-8"))
    counts["changed"] = int(new != text)
    return counts

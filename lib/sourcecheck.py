"""
sourcecheck.py -- what a source document says about itself, read from
the JSON Pandoc makes of it, before any filter has fixed anything.

An audit looks at the author's file as Pandoc sees it, so it reports
what is there to fix: images with no alt text and no decorative
marker, tables with no header row and no marker, links whose text is
their own URL, headings that skip a level, raw HTML the conversion
would pass through untouched, math that cannot be written back. A
Word source adds what the table census can say, since the census
reads OOXML, which a Markdown file has none of.

The filter reports some of the same things on a conversion, from its
own reading. Both come from the same document, and the fixture test
holds their counts equal, because two implementations drift.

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
import os
import re
import shutil
import subprocess
import zipfile
from urllib.parse import unquote

import bags
import alttext
import pandocrun
import projectpaths
from findings import Finding

EXTERNAL = ("http://", "https://", "mailto:", "tel:", "#", "//")


def own_copy(path, out):
    """Write to out the Word file at path as a run would give it to Pandoc
    but for the run's repairs: its parts as they're read here
    (bags.own_copy), since Pandoc finds a zip's members from its front and
    Python from the directory at its end, so that of two Word files end to
    end an audit gave Pandoc one and a run converts the other (measured,
    2026-12-22). Raises RuntimeError, saying why, for a file a run
    refuses to read: one that isn't a zip Python can read, or a part of
    which declares a document type (docxrepair.refuse_typed)."""
    import docxrepair
    try:
        with zipfile.ZipFile(path) as z:
            bags.own_copy(z, out)
        with zipfile.ZipFile(out) as z:
            docxrepair.refuse_typed(bags.Members(z))
    except bags.UNREAD_ZIP as error:
        raise RuntimeError("it can't be read as a Word file ("
                           + bags.why_unread(error, "a part of it") + ")")
    except ValueError as error:
        raise RuntimeError(str(error))


def read(path, kind):
    """Pandoc's JSON of a source, with no filter, read under Pandoc's
    --sandbox, so that the reader opens no file but the source itself. A
    Word file is read from a copy of the audit's own (own_copy)."""
    if kind != "source-docx":
        return _pandoc(path, "markdown")
    work = projectpaths.mkdtemp(prefix="audit-source-")
    try:
        own = os.path.join(work, "source.docx")
        own_copy(path, own)
        doc = _pandoc(own, "docx")
        # Word's decorative marker, which Pandoc's reader doesn't read.
        import docxrepair
        docxrepair.mark_decorative(doc, docxrepair.decorative_media(own))
        return doc
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _pandoc(path, reader):
    result = subprocess.run([*pandocrun.PANDOC, "-f", reader, "-t", "json", "--sandbox",
                             projectpaths.argument(path)], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(" ".join(result.stderr.split())[:300])
    try:
        return pandocrun.loads(result.stdout)
    except pandocrun.TooDeep:
        # The walks here call themselves at each level.
        raise RuntimeError(f"Pandoc reads it nested more than {pandocrun.MAX_JSON_DEPTH} levels "
                           "deep, deeper than a book's pages nest and than the audit reads")


def text_of(inlines):
    out = []
    for i in inlines:
        if not isinstance(i, dict):
            continue
        t = i.get("t")
        if t == "Str":
            out.append(i["c"])
        elif t in ("Space", "SoftBreak", "LineBreak"):
            out.append(" ")
        elif t in ("Emph", "Strong", "Underline", "Strikeout", "SmallCaps",
                   "Superscript", "Subscript"):
            out.append(text_of(i["c"]))
        elif t in ("Link", "Image", "Span"):
            out.append(text_of(i["c"][1]))
        elif t == "Quoted":
            out.append(text_of(i["c"][1]))
        elif t in ("Code", "Math"):
            out.append(i["c"][1])
    return "".join(out)


def alt_of(image):
    """A picture's alt text as a run gives it (figures-and-tables.lua's
    Image): Quarto's fig-alt attribute where it has one, else an alt
    attribute, which Pandoc's Markdown reader leaves on a picture that
    isn't a figure, else its description."""
    attrs = image["c"][0][2]
    for key in ("fig-alt", "alt"):
        given = next((value for name, value in attrs if name == key), None)
        if given is not None:
            return given
    return text_of(image["c"][1])


def caption_inlines(blocks):
    """A caption's blocks as one run of inlines, a space between blocks."""
    out = []
    for block in blocks:
        if isinstance(block, dict) and block.get("t") in ("Plain", "Para"):
            if out:
                out.append({"t": "Space"})
            out.extend(block["c"])
    return out


def walk(node, on_block=None, on_inline=None):
    if isinstance(node, dict):
        t = node.get("t")
        if on_inline and t in ("Image", "Link", "Math", "Span", "Str",
                               "RawInline"):
            on_inline(node)
        if on_block and t in ("Header", "Table", "RawBlock", "Figure", "Div"):
            on_block(node)
        for value in node.values():
            walk(value, on_block, on_inline)
    elif isinstance(node, list):
        for item in node:
            walk(item, on_block, on_inline)


def table_has_header_row(table):
    head = table["c"][3]
    return bool(head[1])




def picture(path, kind):
    """What tells a source's images apart (alttext.shared): a digest of
    the file an image names, in a Word file's archive (Pandoc's
    media/image1.png is its word/media/image1.png) or beside a Markdown
    file, or the name when there's no file to read."""
    def identity(src):
        if kind == "source-docx":
            try:
                with zipfile.ZipFile(path) as archive:
                    return hashlib.sha256(bags.read_member(archive, "word/" + src)).hexdigest()
            except (KeyError, *bags.UNREAD_ZIP):
                return src
        if src.lower().startswith(EXTERNAL):
            return src
        return alttext.digest(os.path.join(os.path.dirname(os.path.abspath(path)),
                                           unquote(src)), src)
    return identity


def book_language(path):
    """The language the book declares, project.language, if it does: in
    the project.yaml or conversion.yaml of the project the file is in the
    sources of (projectpaths.inside_project), as a run reads them, or of
    the folder it's in, a book kept in one folder. Read as a run reads
    them (oerconfig.inline_project), so a language: of another block
    isn't taken for the book's."""
    import oerconfig
    import projectpaths
    here = os.path.dirname(os.path.abspath(path))
    top = projectpaths.inside_project(here)
    for folder in ([top] if top else []) + [here]:
        for name in (projectpaths.PROJECT_NAME, projectpaths.CONFIG_NAME):
            block = oerconfig.inline_project(os.path.join(folder, name))
            language = (block or {}).get("language")
            if isinstance(language, str) and language.strip():
                return language.strip()
    return ""


def check(path, kind, markers=("matrix", "row-headers")):
    """Findings for one source. kind is source-docx or source-md."""
    name = os.path.basename(path)
    out = []
    try:
        doc = read(path, kind)
    except RuntimeError as exc:
        out.append(Finding(name, "source-unreadable", str(exc), file=name,
                           kind=kind, severity="error", fix="manual"))
        return out
    meta = doc.get("meta", {})
    h1s = [b for b in doc["blocks"] if isinstance(b, dict)
           and b.get("t") == "Header" and b["c"][0] == 1]
    if "title" not in meta and len(h1s) != 1:
        out.append(Finding(name, "source-no-title", "no title metadata and, "
                           "for a Word file, no Title-styled paragraph",
                           file=name, kind=kind))
    if kind == "source-md" and "lang" not in meta and not book_language(path):
        out.append(Finding(name, "source-no-language",
                           "no lang: in the YAML header and no language in the "
                           "project's settings (the run's default, en, "
                           "applies)", file=name, kind=kind, severity="note"))

    marked_tables = set()
    headings = []
    table_index = [0]

    def on_block(node):
        t = node["t"]
        if t == "Div":
            classes = node["c"][0][1]
            if any(c in markers for c in classes):
                for inner in node["c"][1]:
                    if isinstance(inner, dict) and inner.get("t") == "Table":
                        marked_tables.add(id(inner))
        elif t == "Header":
            headings.append((node["c"][0], text_of(node["c"][2])))
        elif t == "Table":
            table_index[0] += 1
            n = table_index[0]
            caption = node["c"][1]
            has_caption = bool(caption[1]) or bool(caption[0])
            if not table_has_header_row(node) and id(node) not in marked_tables:
                first_col = []
                for body in node["c"][4]:
                    for row in body[3]:
                        cells = row[1]           # Row: [attr, cells]
                        blocks = cells[0][4] if cells else []
                        first = blocks[0] if blocks else None
                        first_col.append(text_of(first["c"]).strip()
                                         if first and first.get("t") in
                                         ("Plain", "Para") else "")
                keyed = (len(first_col) > 1 and all(first_col)
                         and len(set(first_col)) == len(first_col))
                if not keyed:
                    out.append(Finding(f"table {n}", "source-table-no-headers",
                                       "no header row and no marker; first "
                                       "column does not key the rows",
                                       file=name, kind=kind))
            if not has_caption and kind == "source-md":
                out.append(Finding(f"table {n}", "source-table-no-caption",
                                   "no caption line", file=name, kind=kind,
                                   severity="note"))
        elif t == "RawBlock":
            fmt, body = node["c"]
            if fmt in ("html", "html5"):
                head = body.strip().split("\n", 1)[0][:60]
                out.append(Finding(name, "source-raw-html", head, file=name,
                                   kind=kind))
        elif t == "Figure":
            # A figure's image whose alt text is the caption, word for
            # word: Pandoc's Markdown reader gives a figure's image its
            # caption for alt text when it has none of its own
            # (![caption](file)), and a tagged PDF then says it twice, as
            # the Caption and as the Figure's /Alt; a page hides the
            # caption from a screen reader (aria-hidden), as Pandoc's HTML
            # writer does. Alt text after the image, {alt="..."}, is the
            # image's description: Pandoc's reader puts it there. Quarto's
            # {fig-alt="..."} is its alt text in a run, as alt_of reads it.
            caption = " ".join(text_of(caption_inlines(node["c"][1][1])).split())
            if caption:
                def same(image):
                    if isinstance(image, dict):
                        if image.get("t") == "Image" and \
                                " ".join(alt_of(image).split()) == caption:
                            alt_is_caption[id(image)] = caption
                        for value in image.values():
                            same(value)
                    elif isinstance(image, list):
                        for item in image:
                            same(item)
                same(node["c"][2])

    image_index = [0]
    described = []      # (image n, src, alt) for alt text no rule names
    alt_is_caption = {}     # id(image node): its alt text, the caption's

    def on_inline(node):
        t = node["t"]
        if t == "Image":
            image_index[0] += 1
            attr, _, (src, _) = node["c"]
            alt = alt_of(node)
            decorative = "decorative" in attr[1]
            if not alt.strip() and not decorative:
                out.append(Finding(f"image {image_index[0]}",
                                   "source-image-no-alt", os.path.basename(src),
                                   file=name, kind=kind))
            elif not decorative:
                # By the rules a deck's pictures are judged by (alttext.py).
                found = alttext.problem(alt, limit=None)
                if found:
                    out.append(Finding(f"image {image_index[0]}",
                                       "source-image-alt-" + found[0],
                                       "%s: %r%s" % (os.path.basename(src), alt.strip(),
                                                     " (%s)" % found[1]
                                                     if found[0] == "placeholder" else ""),
                                       file=name, kind=kind))
                else:
                    described.append((image_index[0], src, alt.strip()))
                    # Its caption's words, where no rule finds more to say
                    # of them: a rule that does names what's wrong, and the
                    # caption is that too (a review).
                    if id(node) in alt_is_caption:
                        out.append(Finding(f"image {image_index[0]}",
                                           "source-image-alt-is-caption", "%s: %r" % (
                                               os.path.basename(src), alt_is_caption[id(node)]),
                                           file=name, kind=kind))
        elif t == "Link":
            attr, inner, (target, _) = node["c"]
            label = text_of(inner).strip()
            if label and label == target or label.rstrip("/") == target.rstrip("/"):
                # A scheme in any case: "HTTPS://", as an author may type it.
                if target.lower().startswith(("http://", "https://")) and \
                        "aria-label" not in dict(attr[2]):
                    out.append(Finding(name, "source-link-bare-url", target[:80],
                                       file=name, kind=kind))
        elif t == "Math":
            body = node["c"][1]
            if re.search(r"\\\s*$", body):
                out.append(Finding(name, "source-math-trailing-space",
                                   body[-40:], file=name, kind=kind))

    walk(doc["blocks"], on_block, on_inline)
    shared = alttext.shared([(src, alt) for _n, src, alt in described], picture(path, kind))
    for index, others in sorted(shared.items()):
        number, src, alt = described[index]
        out.append(Finding(f"image {number}", "source-image-alt-shared", "%s: %r (%s)" % (
            os.path.basename(src), alt, alttext.shared_reason(others)), file=name, kind=kind))

    last = None
    for level, text in headings:
        if last is not None and level > last + 1:
            out.append(Finding(name, "source-heading-skips-level",
                               f"h{last} to h{level}: {text[:60]}", file=name,
                               kind=kind))
        last = level
    return out


def census_findings(path, tc):
    """A Word source's tables as the census sees them: the guess it
    would make for each data table, and the ones it could not settle."""
    name = os.path.basename(path)
    out = []
    try:
        body = tc.read_body(path)
    except Exception as exc:
        return [Finding(name, "source-unreadable", f"census: {exc}"[:200],
                        file=name, kind="source-docx", severity="note",
                        fix="manual")]
    if body is None:
        return out
    for index, (tbl, depth) in enumerate(tc.all_tables(body), 1):
        kind, ev, nrows, ncols = tc.classify(tbl)
        value, reason = tc.explain(tbl, kind, ev)
        if value is None:                # a layout table, or empty
            continue
        where = f"table {index} ({nrows}x{ncols})"
        if value in ("none", "unknown"):
            out.append(Finding(where, "source-table-no-headers",
                               f"{kind}: {reason}"[:160], file=name,
                               kind="source-docx"))
        else:
            out.append(Finding(where, "source-table-headers-guessed",
                               f"{value}: {reason}"[:160], file=name,
                               kind="source-docx"))
    return out

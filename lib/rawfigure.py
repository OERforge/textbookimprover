"""A picture a page writes as raw LaTeX, read as the Markdown picture it
stands for.

A book written in R Markdown or Quarto and knitted to Markdown keeps its
figures as raw LaTeX, knitr's form:

    \\begin{figure}
    {\\centering \\includegraphics[width=1\\linewidth,alt={...}]{path} }
    \\caption{...}(\\#fig:label)
    \\end{figure}

which Pandoc's HTML and EPUB writers drop, the figure lost, and which a
PDF's build runs as the book's own LaTeX. Where a raw piece is exactly
one of three forms, it's read as the picture it stands for, and no LaTeX
of the book's reaches LaTeX:

- \\includegraphics[K]{P} alone in its block or its paragraph;
- the same inside center;
- \\begin{figure}, an optional placement, the picture alone, in
  {\\centering ...}, or after \\centering, an optional \\caption{W}, an
  optional \\label{L} or bookdown's (\\#fig:L), and \\end{figure}.

K is keys from width and height (a length of at most the text's width,
6.5 inches, or height, 9, as a number with pt, mm, cm, in, or em, or a
width as a fraction of \\linewidth or \\textwidth), keepaspectratio, and
alt={W}. P is a relative path of letters, digits, spaces, ., _, -, and
/, with no .. in it; one that names no file is the file LaTeX would find
with one of graphicx's extensions after it. W is words alone, as the
layout list has them (latextrust): no command but TeX's escapes, none of
TeX's other special characters, braces balanced. L is letters, digits,
-, _, and :.

The picture is written as Markdown (markdown()), which a run reads where
the raw piece stood (convert.py, as a Markdown page is read) and the
import writes into a page's source in its place (importpages), so both
make the same picture of it, a picture like any other from there: its
path held to the part, its alt text checked.

Copyright (C) 2026 Robert Szarka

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
import posixpath
import re

import latextrust

Figure = collections.namedtuple("Figure", "path width height alt caption ident")

# The formats Pandoc's readers give raw LaTeX.
RAW_FORMATS = latextrust.RAW_FORMATS
SPACE = re.compile(r"\s*")
# A path a figure may name: relative, plain characters, no step up.
PATH = re.compile(r"[A-Za-z0-9 ._/-]+")
LABEL = re.compile(r"[A-Za-z0-9_:-]+")
PLACEMENT = re.compile(r"\[[htbpH!]+\]")
NUMBER = r"(\d+(?:\.\d*)?|\.\d+)"
# A width or height with a unit Pandoc's attributes and LaTeX both read,
# in inches for the bound.
UNIT_INCHES = {"pt": 1 / 72.27, "mm": 1 / 25.4, "cm": 1 / 2.54, "in": 1.0, "em": 12 / 72.27}
LENGTH = re.compile(r"\s*" + NUMBER + r"\s*(" + "|".join(UNIT_INCHES) + r")\s*")
FRACTION = re.compile(r"\s*" + NUMBER + r"\s*\\(linewidth|textwidth)\s*")
MOST = {"width": 6.5, "height": 9.0}
# graphicx's extensions for LuaLaTeX, in the order it tries them
# (luatex.def's \Gin@extensions), and its .eps where epstopdf is loaded.
EXTENSIONS = (".pdf", ".png", ".jpg", ".mps", ".jpeg", ".jbig2", ".jb2",
              ".PDF", ".PNG", ".JPG", ".JPEG", ".JBIG2", ".JB2", ".eps")
INCLUDE = re.compile(r"\\includegraphics(?![^\W\d_])")
CENTERING = re.compile(r"\\centering(?![^\W\d_])")
# TeX's escapes in words alone, and the characters they print.
ESCAPED = re.compile(r"\\([&%$#_{}])")


def _size(key, value):
    """A width's or height's value as Pandoc's attribute writes it, or None
    where it isn't one the form takes."""
    m = LENGTH.fullmatch(value)
    if m:
        number = float(m.group(1))
        if number <= 0 or number * UNIT_INCHES[m.group(2)] > MOST[key]:
            return None
        return f"{number:g}{m.group(2)}"
    m = FRACTION.fullmatch(value)
    if m and key == "width":
        number = float(m.group(1))
        if 0 < number <= 1:
            return f"{number * 100:g}%"
    return None


def _split_keys(text):
    """The keys of an \\includegraphics's options, split at commas outside
    braces, or None where its braces don't balance."""
    parts, depth, start, at = [], 0, 0, 0
    while at < len(text):
        character = text[at]
        if character == "\\":
            at += 2
            continue
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth < 0:
                return None
        elif character == "," and not depth:
            parts.append(text[start:at])
            start = at + 1
        at += 1
    if depth:
        return None
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def _options(text):
    """{"width": ..., "height": ..., "alt": ...} from an \\includegraphics's
    options, or None where one isn't the form's."""
    keys = _split_keys(text)
    if keys is None:
        return None
    found = {}
    for key in keys:
        name, equals, value = key.partition("=")
        name = name.strip()
        if name in found or (name == "keepaspectratio") != (not equals):
            return None
        if name == "keepaspectratio":
            found[name] = True
        elif name in ("width", "height"):
            size = _size(name, value)
            if size is None:
                return None
            found[name] = size
        elif name == "alt":
            value = value.strip()
            braced = latextrust._braced(value, 0)
            if not braced or braced[1] != len(value) or not latextrust._words(braced[0]):
                return None
            found[name] = braced[0]
        else:
            return None
    return found


def _bracketed(text, at):
    """(what's between [ and its ], where it ends) at text[at:], the ]
    outside braces, or None."""
    if not text.startswith("[", at):
        return None
    depth, i = 0, at + 1
    while i < len(text):
        character = text[i]
        if character == "\\":
            i += 2
            continue
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
        elif character == "]" and not depth:
            return text[at + 1:i], i + 1
        i += 1
    return None


def _path(value):
    if value != value.strip() or not PATH.fullmatch(value) or value.startswith("/"):
        return None
    if ".." in value.split("/") or "//" in value:
        return None
    return value


def _include(text, at):
    """(options, path, where it ends) for an \\includegraphics at
    text[at:], or None."""
    m = INCLUDE.match(text, at)
    if not m:
        return None
    at = SPACE.match(text, m.end()).end()
    options = {}
    if text.startswith("[", at):
        bracketed = _bracketed(text, at)
        if not bracketed:
            return None
        options = _options(bracketed[0])
        if options is None:
            return None
        at = SPACE.match(text, bracketed[1]).end()
    braced = latextrust._braced(text, at)
    if not braced:
        return None
    path = _path(braced[0])
    if path is None:
        return None
    return options, path, braced[1]


def _figure(options, path, caption="", ident=""):
    return Figure(posixpath.normpath(path), options.get("width", ""), options.get("height", ""),
                  options.get("alt", ""), caption, ident)


def _environment(text, at, name, begin=True):
    m = re.compile(r"\\" + ("begin" if begin else "end") + r"\s*\{" + name + r"\}").match(text, at)
    return SPACE.match(text, m.end()).end() if m else None


def parse(text):
    """The Figure a raw piece stands for, or None where it isn't exactly
    one of the three forms."""
    text = str(text)
    if latextrust.importpages.CARETS in text or latextrust.importpages.UNREAD.search(text):
        return None
    at = SPACE.match(text).end()
    # \includegraphics alone.
    found = _include(text, at)
    if found:
        options, path, end = found
        return _figure(options, path) if SPACE.match(text, end).end() == len(text) else None
    # The same inside center.
    inside = _environment(text, at, "center")
    if inside is not None:
        found = _include(text, inside)
        if not found:
            return None
        options, path, end = found
        end = _environment(text, SPACE.match(text, end).end(), "center", begin=False)
        return _figure(options, path) if end == len(text) else None
    # knitr's figure.
    at = _environment(text, at, "figure")
    if at is None:
        return None
    placed = PLACEMENT.match(text, at)
    if placed:
        at = SPACE.match(text, placed.end()).end()
    found = None
    if text.startswith("{", at):
        braced = latextrust._braced(text, at)
        if not braced:
            return None
        body = braced[0]
        start = SPACE.match(body).end()
        centered = CENTERING.match(body, start)
        if not centered:
            return None
        found = _include(body, SPACE.match(body, centered.end()).end())
        if not found or SPACE.match(body, found[2]).end() != len(body):
            return None
        at = SPACE.match(text, braced[1]).end()
    else:
        centered = CENTERING.match(text, at)
        if centered:
            at = SPACE.match(text, centered.end()).end()
        found = _include(text, at)
        if not found:
            return None
        at = SPACE.match(text, found[2]).end()
    options, path = found[0], found[1]
    caption = ""
    if text.startswith("\\caption", at) and not re.match(r"\\caption[^\W\d_]", text[at:]):
        braced = latextrust._braced(text, at + len("\\caption"))
        if not braced or not latextrust._words(braced[0]):
            return None
        caption = braced[0]
        at = SPACE.match(text, braced[1]).end()
    ident = ""
    label = re.compile(r"\\label\s*\{(" + LABEL.pattern + r")\}|\(\\#fig:("
                       + LABEL.pattern + r")\)").match(text, at)
    if label:
        ident = label.group(1) or "fig:" + label.group(2)
        at = SPACE.match(text, label.end()).end()
    end = _environment(text, at, "figure", begin=False)
    if end != len(text):
        return None
    return _figure(options, path, caption, ident)


def words(text):
    """Words alone as the reader sees them: TeX's escapes made their
    characters, the braces that group them taken out, the spaces one."""
    plain = ESCAPED.sub(lambda m: "\x00" + m.group(1), text)
    plain = plain.replace("{", "").replace("}", "")
    return " ".join(plain.replace("\x00", "").split())


def _markdown_text(text):
    """Text written so Pandoc's Markdown reads it back as itself."""
    return re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", text)


def _attribute(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def resolve(path, found):
    """path as it names a file: as it is where found(path) says it's one,
    or with the first of graphicx's extensions after it that makes one,
    as LaTeX finds a picture named without its extension; as it is where
    neither does, for the run to report as any missing picture."""
    if posixpath.splitext(path)[1].lower() in {e.lower() for e in EXTENSIONS} and found(path):
        return path
    for extension in EXTENSIONS:
        if found(path + extension):
            return path + extension
    return path


def markdown(figure, path=None):
    """The figure as Markdown: a picture, in a figure where it has a
    caption, with its identifier, width, height, and alt text."""
    attributes = []
    if figure.ident:
        attributes.append("#" + figure.ident)
    if figure.width:
        attributes.append("width=" + figure.width)
    if figure.height:
        attributes.append("height=" + figure.height)
    if figure.alt:
        attributes.append("alt=" + _attribute(words(figure.alt)))
    caption = _markdown_text(words(figure.caption))
    shown = "{" + " ".join(attributes) + "}" if attributes else ""
    return f"![{caption}](<{path or figure.path}>){shown}"


def _whole(node):
    """The raw LaTeX a block holds whole, a raw block's or a raw inline's
    alone in its paragraph, or None."""
    def raw_text(item):
        if isinstance(item, dict) and item.get("t") in ("RawBlock", "RawInline"):
            content = item.get("c")
            if isinstance(content, list) and len(content) == 2 \
                    and str(content[0]).lower() in RAW_FORMATS:
                return str(content[1])
        return None
    if not isinstance(node, dict):
        return None
    if node.get("t") == "RawBlock":
        return raw_text(node)
    if node.get("t") in ("Para", "Plain") and isinstance(node.get("c"), list):
        inlines = [i for i in node["c"] if not (
            isinstance(i, dict) and i.get("t") in ("Space", "SoftBreak"))]
        if len(inlines) == 1 and inlines[0].get("t") == "RawInline":
            return raw_text(inlines[0])
    return None


def _places(document):
    """[(list, index, text, Figure)] for each block of a Pandoc document
    that holds a figure's whole form, in order."""
    found = []

    def walk(node):
        if isinstance(node, list):
            for index, item in enumerate(node):
                text = _whole(item)
                figure = parse(text) if text is not None else None
                if figure:
                    found.append((node, index, text, figure))
                else:
                    walk(item)
        elif isinstance(node, dict):
            for value in node.values():
                if isinstance(value, (dict, list)):
                    walk(value)
    walk(document.get("blocks"))
    return found


def pieces(document):
    """[(text, Figure)] for each raw piece of a Pandoc document's blocks
    that is a figure's whole form: a raw block, or a raw inline alone in
    its paragraph, in order."""
    return [(text, figure) for _, _, text, figure in _places(document)]


def replace(document, made):
    """Each block of a Pandoc document that holds a figure's whole form
    replaced, in place, by the block made([Figure, ...]) gives for it,
    one block each, in order (a paragraph where the raw piece stood in a
    tight list's item made Plain, as Pandoc reads a picture there), or
    left as it is where made gives None. Returns how many were found."""
    places = _places(document)
    if not places:
        return 0
    blocks = made([figure for _, _, _, figure in places])
    if len(blocks) != len(places):
        raise ValueError(f"{len(places)} figures were read as {len(blocks)} blocks")
    for (container, index, _, _), block in zip(places, blocks):
        if block is None:
            continue
        if container[index].get("t") == "Plain" and isinstance(block, dict) \
                and block.get("t") == "Para":
            # A tight list's item: Pandoc reads a picture there as Plain.
            block = {"t": "Plain", "c": block["c"]}
        container[index] = block
    return len(places)

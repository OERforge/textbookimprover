"""
decks.py -- decks written in Markdown, as a slides run reads and writes
them.

A deck in Markdown is Pandoc's slide Markdown: a slide begins at each
heading of the slide level, and the slides' notes are ::: notes divs.
Nothing in the file says it's a deck; the folder does (project.kind:
slides). It's read and filtered as a page is, and what it needs beyond a
page is here:

- Its slide level, recorded in the intermediate when it's read
  (deck-slide-level), which is also what marks the intermediate as a
  deck's. Pandoc works the level out for itself (the shallowest heading
  that something other than a heading follows: getSlideLevel in
  Slides.hs) unless it's told, and the deck can tell it with its own
  slide-level. The page's filter reads the recorded level, and the PDF's
  writer is given it, so a filter can't change which headings are
  slides.
- One-item lists where Pandoc wants a value: a title given as a YAML list
  is lost by Pandoc's PowerPoint, HTML, and beamer writers alike, and
  half of the decks this was built on give one.
- The slides with no title: one a horizontal rule begins, and what comes
  before the first slide, which Pandoc's slide writers make a slide of
  its own (prepSlides).
- Its PDF, through ltx-talk, a presentation class built for LaTeX's
  tagging: its headings renumbered so its sections are LaTeX's (renumber),
  Pandoc's beamer writer with a template of ours, its LaTeX put right
  where ltx-talk differs from beamer (talkify), LuaLaTeX run until the
  cross-references settle, and the tagged result repaired as a book's PDF
  is (pdfretag, pdfparagraphs, pdfheadings).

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
import json
import os
import re
import shutil
import subprocess
from urllib.parse import unquote

import downsample
import highlighting
import latexbuild
import pandocrun
import pdfsave
import projectpaths
import texreads

P = projectpaths.of

# The intermediate's record of the slide level, which also says the page
# is a deck. target-blocks.lua takes it out of everything a target
# writes; the PDF's writer is given it as --slide-level.
LEVEL_KEY = "deck-slide-level"

# Where Pandoc wants one value and a deck's YAML may give a list of one
# ("title:\n- Macroeconomics: 30. Money"): Pandoc's writers take the list
# for something else, and lose it (docTitle gives nothing for a list).
SINGLE_VALUES = ("title", "subtitle", "date", "lang", "title-meta", "subtitle-meta")

# A beamer deck's aspectratio, as beamer's class option codes it, as
# ltx-talk's aspect-ratio takes it (width:height, any numbers).
BEAMER_RATIOS = {"43": "4:3", "169": "16:9", "1610": "16:10", "149": "14:9",
                 "141": "1.41:1", "54": "5:4", "32": "3:2", "11": "1:1"}
# What a deck that says nothing about its shape gets: PowerPoint's
# default, and ltx-talk's.
DEFAULT_RATIO = "16:9"
# Variables beamer reads and Pandoc's other slide writers don't: a deck
# naming one was written for beamer, whose slides are 4:3 unless it says
# otherwise, so that's what its author saw. reveal.js reads theme too, so
# a theme that's one of reveal.js's own doesn't count.
BEAMER_ONLY = ("theme", "colortheme", "fonttheme", "innertheme", "outertheme",
               "themeoptions", "navigation", "beamerarticle", "titlegraphic",
               "section-titles")
REVEAL_THEMES = ("beige", "black", "black-contrast", "blood", "dracula", "league",
                 "moon", "night", "serif", "simple", "sky", "solarized", "white",
                 "white-contrast")
BEAMER_RATIO = "4:3"
RATIO = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*$")


# --------------------------------------------------------------------------
# reading
# --------------------------------------------------------------------------

def slide_level(blocks, notes=True):
    """The slide level Pandoc works out for a deck: the shallowest heading
    level some heading followed directly by something other than a heading
    or a horizontal rule has (getSlideLevel, Slides.hs, 3.12.1), looking
    inside divs, the ::: notes divs too unless notes is off; 6 when
    there's none."""
    def go(least, blocks):
        i = 0
        while i < len(blocks):
            block = blocks[i]
            if block.get("t") == "Div" and not notes and is_notes(block):
                i += 1
                continue
            if block.get("t") == "Div":
                return min(go(least, block["c"][1]), go(least, blocks[i + 1:]))
            if (block.get("t") == "Header" and i + 1 < len(blocks)
                    and block["c"][0] < least
                    and blocks[i + 1].get("t") not in ("Header", "HorizontalRule")):
                least = block["c"][0]
                i += 2
                continue
            i += 1
        return least
    return go(6, blocks)


def meta_text(value):
    """A metadata value's text, whatever its form."""
    if not isinstance(value, dict):
        return ""
    kind, content = value.get("t"), value.get("c")
    if kind == "MetaString":
        return str(content)
    if kind == "MetaBool":
        return "true" if content else "false"
    if kind == "MetaList":
        return " ".join(meta_text(v) for v in content)
    return " ".join(inline_text(content).split())


def inline_text(node):
    if isinstance(node, dict):
        kind = node.get("t")
        if kind == "Str":
            return node["c"]
        if kind in ("Space", "SoftBreak", "LineBreak"):
            return " "
        if kind in ("Code", "Math"):
            return node["c"][1]
        if kind in ("RawInline", "Note"):
            return ""
        return inline_text(node.get("c", []))
    if isinstance(node, list):
        return "".join(inline_text(child) for child in node)
    return ""


def declared_level(meta):
    """The slide level the deck gives itself (slide-level in its YAML, as
    Pandoc's --slide-level takes it, 0 to 6), or None."""
    text = meta_text(meta.get("slide-level")).strip()
    return int(text) if re.fullmatch(r"[0-6]", text) else None


def single_values(meta):
    """Each of SINGLE_VALUES the YAML gives as a list of one item, made
    that item. Returns the keys changed."""
    changed = []
    for key in SINGLE_VALUES:
        value = meta.get(key)
        if isinstance(value, dict) and value.get("t") == "MetaList" \
                and len(value.get("c") or []) == 1:
            meta[key] = value["c"][0]
            changed.append(key)
    return changed


def mark(doc):
    """Record the deck's slide level in its intermediate, the one it
    declares or the one Pandoc would work out. Returns it."""
    meta = doc.setdefault("meta", {})
    level = declared_level(meta)
    if level is None:
        level = slide_level(doc.get("blocks", []))
    meta[LEVEL_KEY] = {"t": "MetaString", "c": str(level)}
    return level


def level_of(doc):
    """The slide level an intermediate records, or None for a page that
    isn't a deck's."""
    text = meta_text((doc.get("meta") or {}).get(LEVEL_KEY)).strip()
    return int(text) if text.isdigit() else None


def notes_level(meta, blocks, level):
    """The slide level a deck would have without the headings in its
    ::: notes divs, when they make it shallower and the deck doesn't give
    its own: Pandoc counts them, so a cue written # in the notes made a
    deck's sections slides. None otherwise."""
    if declared_level(meta) is not None:
        return None
    without = slide_level(blocks, notes=False)
    return without if without > level else None


def untitled_slides(blocks, level):
    """How many slides have no title: one a horizontal rule begins without
    a slide's heading after it, and what comes before the first heading of
    the slide level or above, which Pandoc's slide writers make a slide
    with no title (prepSlides, Slides.hs)."""
    count = 0
    if level <= 0:
        return 0
    first = next((b for b in blocks if b.get("t") != "Null"), None)
    if first is not None and not (first.get("t") == "Header" and first["c"][0] <= level) \
            and not (first.get("t") == "Div" and first["c"][1]
                     and first["c"][1][0].get("t") == "Header"
                     and first["c"][1][0]["c"][0] <= level):
        count += 1
    for i, block in enumerate(blocks):
        if block.get("t") == "HorizontalRule":
            after = blocks[i + 1] if i + 1 < len(blocks) else None
            if not (after and after.get("t") == "Header" and after["c"][0] == level):
                count += 1
    return count


def language_key(meta):
    """Whether the deck names its language language:, which Pandoc doesn't
    read (its name is lang)."""
    return "language" in meta and "lang" not in meta


# --------------------------------------------------------------------------
# the PDF
# --------------------------------------------------------------------------

def aspect_ratio(meta, setting):
    """The PDF's slide shape and why: (ratio, reason). setting is
    slides.aspect_ratio: a ratio, or auto for the deck's own, which is its
    aspectratio as beamer reads it, else 4:3 when it names a variable of
    beamer's (BEAMER_ONLY), else 16:9."""
    setting = str(setting or "auto").strip()
    if setting != "auto":
        return setting, "slides.aspect_ratio"
    own = meta_text(meta.get("aspectratio")).strip()
    if own in BEAMER_RATIOS:
        return BEAMER_RATIOS[own], "its aspectratio"
    if RATIO.match(own):
        return own.replace(" ", ""), "its aspectratio"
    named = [key for key in BEAMER_ONLY if key in meta
             and not (key == "theme"
                      and meta_text(meta[key]).strip().lower() in REVEAL_THEMES)]
    if named:
        return BEAMER_RATIO, f"its {named[0]}, which is beamer's"
    return DEFAULT_RATIO, "the default"


def is_notes(node):
    """Whether a block is a ::: notes div, which the PDF leaves out."""
    return node.get("t") == "Div" and "notes" in node["c"][0][1]


def visit(node, function):
    """function on each element of a deck in reading order, a ::: notes
    div's aside."""
    if isinstance(node, dict):
        if is_notes(node):
            return
        function(node)
        for value in node.values():
            if isinstance(value, (dict, list)):
                visit(value, function)
    elif isinstance(node, list):
        for value in node:
            visit(value, function)


# The class that hides a slide or a section (bin/deck-hidden.lua, whose
# drop this is, for split-pages.py, and whose count the run says).
HIDDEN_CLASS = "hidden"
# The elements of Pandoc's JSON with an identifier, and where its attr is.
ATTR_AT = {"Header": 1, "Div": 0, "CodeBlock": 0, "Figure": 0, "Table": 0, "Span": 0,
           "Code": 0, "Link": 0, "Image": 0}


def _slide_heading(block, level):
    return block.get("t") == "Header" and (level <= 0 or block["c"][0] <= level)


def _holds_slides(blocks, level):
    return any(_slide_heading(b, level) or b.get("t") == "HorizontalRule"
               or (b.get("t") == "Div" and not is_notes(b) and _holds_slides(b["c"][1], level))
               for b in blocks)


def _ids(node, found):
    """Every identifier in node, into found."""
    if isinstance(node, list):
        for item in node:
            _ids(item, found)
    elif isinstance(node, dict):
        at = ATTR_AT.get(node.get("t"))
        content = node.get("c")
        if at is not None and isinstance(content, list) and len(content) > at \
                and isinstance(content[at], list) and content[at] and content[at][0]:
            found.add(content[at][0])
        if isinstance(content, (list, dict)):
            _ids(content, found)


def _unlinked(node, ids):
    """node with each link to one of ids made its words."""
    if isinstance(node, list):
        out = []
        for item in node:
            if isinstance(item, dict) and item.get("t") == "Link":
                target = item["c"][2][0]
                if target.startswith("#") and target[1:] in ids:
                    out.extend(_unlinked(item["c"][1], ids))
                    continue
            out.append(_unlinked(item, ids))
        return out
    if isinstance(node, dict):
        return {k: _unlinked(v, ids) if isinstance(v, (list, dict)) else v
                for k, v in node.items()}
    return node


def hidden_slides(blocks, level):
    """A deck's blocks without its slides and sections headed {.hidden},
    as deck-hidden.lua's drop leaves them, each link to a place in them
    made its words; and how many headings hid one. A heading of the slide
    level or above (any, at level 0) with the class hides its slide, up to
    the next such heading or a horizontal rule, or its section, up to the
    next heading of its level or above, as Pandoc's slide writers find
    them, in the deck's blocks and its divs, its notes aside."""
    def any_hidden(blocks):
        return any((_slide_heading(b, level) and HIDDEN_CLASS in b["c"][1][1])
                   or (b.get("t") == "Div" and not is_notes(b) and any_hidden(b["c"][1]))
                   for b in blocks)
    if not any_hidden(blocks):
        return blocks, 0
    state = {"hiding": None, "count": 0}
    ids = set()

    def go(blocks):
        out = []
        for block in blocks:
            hiding = state["hiding"]
            if _slide_heading(block, level):
                if hiding is not None and (level <= 0 or block["c"][0] <= hiding):
                    hiding = None
                if hiding is None and HIDDEN_CLASS in block["c"][1][1]:
                    hiding = block["c"][0]
                    state["count"] += 1
            elif block.get("t") == "HorizontalRule" and hiding is not None \
                    and (level <= 0 or hiding >= level):
                hiding = None
            state["hiding"] = hiding
            if block.get("t") == "Div" and not is_notes(block) \
                    and _holds_slides(block["c"][1], level):
                inner = go(block["c"][1])
                if inner:
                    out.append({"t": "Div", "c": [block["c"][0], inner]})
                elif block["c"][0][0]:
                    ids.add(block["c"][0][0])
            elif hiding is not None:
                _ids(block, ids)
            else:
                out.append(block)
        return out
    kept = go(blocks)
    return _unlinked(kept, ids), state["count"]


def section_levels(blocks, level):
    """The levels of the headings above the slide level, the sections',
    shallowest first: headings as Pandoc finds slides, in the deck's own
    blocks and its divs."""
    found = set()

    def walk(blocks):
        for block in blocks:
            if block.get("t") == "Header" and block["c"][0] < level:
                found.add(block["c"][0])
            elif block.get("t") == "Div" and not is_notes(block):
                walk(block["c"][1])
    walk(blocks)
    return sorted(found)


def renumber(blocks, level):
    """The headings renumbered as ltx-talk numbers sections: the levels of
    the sections above the slide level 1, 2, 3 in order, the slides one
    below the deepest, and what's in a slide moved with it. Pandoc's beamer
    writer makes a level-1 heading \\section and a level-2 \\subsection
    whatever the slide level, and ltx-talk tags and bookmarks each at its
    own depth, so a deck whose sections are ## had \\subsections tagged H2
    under no H1, and one that skips a level a heading tagged two below the
    last. Returns the slide level now; a slide level of 0, no slides at
    headings, is left as it is."""
    if level <= 0:
        return level
    levels = section_levels(blocks, level)
    order = {old: new for new, old in enumerate(levels, 1)}
    shift = len(levels) + 1 - level

    def one(node):
        if node.get("t") == "Header":
            old = node["c"][0]
            node["c"][0] = order[old] if old in order else max(1, min(6, old + shift))
    visit(blocks, one)
    return len(levels) + 1


def frame_tag(blocks, level):
    """The heading a slide's title is tagged as when the template can't
    tag each at its own level (ltx-talk's code for a slide's title isn't
    the code it knows): H1 when nothing is above the slide level, one
    more for each level of sections above it."""
    return "H%d" % min(6, len(section_levels(blocks, level)) + 1)


def captioned_tables(blocks):
    """For each table the PDF shows, in order, whether it has a caption:
    a table in a ::: notes div isn't in the PDF."""
    found = []
    visit(blocks, lambda n: found.append(bool(n["c"][1][1]))
          if n.get("t") == "Table" else None)
    return found


# What ltx-talk reads differently from beamer, in the LaTeX Pandoc's beamer
# writer gives (Writers/LaTeX.hs, 3.12.1).
#
# A code block's or code's text, set aside while the rest is rewritten,
# so code on a slide that shows LaTeX is shown as written and its
# \end{frame} doesn't end the frame: a code block without highlighting
# is verbatim (or Verbatim, with attributes), one with it Highlighting.
VERBATIM_TEXT = re.compile(
    r"\\begin\{(verbatim|Verbatim|lstlisting|Highlighting)\}.*?\\end\{\1\}", re.S)
VERBATIM_BEGIN = re.compile(r"\\begin\{(verbatim|Verbatim|lstlisting|Highlighting)\}")


def verbatim_spans(tex):
    """VERBATIM_TEXT's matches in tex, as (start, end), as its sub finds
    them: each begin's end found among the ends found once, where the
    pattern read on for each begin never closed to the text's end, the
    square of a stranger's thousands."""
    ends, found, last = {}, [], 0
    for m in VERBATIM_BEGIN.finditer(tex):
        if m.start() < last:
            continue
        name = m.group(1)
        if name not in ends:
            close = "\\end{%s}" % name
            ends[name] = [e.start() for e in re.finditer(re.escape(close), tex)]
        k = bisect.bisect_left(ends[name], m.end())
        if k < len(ends[name]):
            last = ends[name][k] + len("\\end{%s}" % name)
            found.append((m.start(), last))
    return found


# Where a piece of code stood while it's set aside.
HELD = "\x00%d\x00"
HELD_MARK = re.compile("\x00(\\d+)\x00")
# What makes a frame need ltx-talk's frame*, which reads its body
# verbatim: a code block, set aside above, highlighted (in Shaded) or not,
# and inline code the writer highlights (fancyvrb's \VERB).
VERBATIM = re.compile(r"\x00\d+\x00|\\begin\{Shaded\}|\\VERB\b")
# A frame as the writer opens one: its options, and whether a title
# follows (a slide a horizontal rule begins has none).
FRAME = re.compile(r"\\begin\{frame\}")
# beamer's frame options ltx-talk has a key for.
FRAME_KEYS = {"allowframebreaks": "auto-break=true",
              "t": "vertical-alignment=top", "c": "vertical-alignment=center",
              "b": "vertical-alignment=bottom"}
# ltx-talk's frame keys, 0.6.9's to 0.6.12's: a key=value option naming one
# of them stays, its value of the form the key takes (TALK_FRAME_FORMS).
TALK_FRAME_KEYS = ("action-spec", "auto-break", "auto-break-coverage", "label", "name",
                   "supplementary-frame", "tag-slides", "vertical-alignment")
# The attributes Pandoc's beamer writer writes as they are, unescaped (read
# in its Writers/LaTeX.hs, and measured with Pandoc 3.14, 49 attribute names
# on 15 kinds of element): a slide heading's beamer frame options as
# key=value, and its frameoptions whole; the columns' totalwidth and align;
# a column's width, as the number of \linewidth its argument is, and its
# align. A value holding a ] or a } closes what the writer put it in, and
# LaTeX runs what follows at any level; and ltx-talk expands a columns'
# width and a frame's auto-break-coverage, which talkify makes of
# totalwidth and allowframebreaks: measured, a column's width, a
# totalwidth, and an allowframebreaks each ran a deck's Lua at
# --trust-latex onlysafe. So each is held to its form before the writer
# sees it (held_attributes), and taken out where it isn't, named, at
# every level, as what talkify drops is; talkify holds the keys it keeps
# to ltx-talk's forms too.
FRAME_ATTRIBUTES = ("allowdisplaybreaks", "allowframebreaks", "fragile", "b", "c", "t",
                    "environment", "label", "plain", "shrink", "standout",
                    "noframenumbering", "containsverbatim")
# A word as an option's value: a label, or an overlay's specification.
OPTION_WORD = re.compile(r"[A-Za-z0-9:_.+|<>-]{1,200}")
# A number from 0 to 1, the share of a slide filled before a break.
FRACTION = re.compile(r"0?\.[0-9]{1,8}|[01](?:\.[0-9]{0,8})?")
# A column's width: a percentage, or a number of \linewidth.
COLUMN_WIDTH = re.compile(r"(?:[0-9]{1,4}(?:\.[0-9]{0,8})?|\.[0-9]{1,8})%?")
# The columns' total width, a length: a number and one of TeX's units, or
# a share of a width LaTeX names.
LENGTH = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,8})?(?:pt|mm|cm|in|bp|pc|dd|cc|sp|em|ex)"
                    r"|(?:[0-9]{1,2}(?:\.[0-9]{0,8})?|\.[0-9]{1,8})?"
                    r"\\(?:textwidth|linewidth|columnwidth|paperwidth)")
# The alignments the writer makes columns' options of.
ALIGNMENTS = ("top", "top-baseline", "center", "bottom")


def fraction(value):
    """Whether value is a number from 0 to 1 (FRACTION)."""
    return bool(FRACTION.fullmatch(value)) and float(value) <= 1


# ltx-talk's forms for the values of its frame keys that it reads: a
# number from 0 to 1, which fp_set expands, the true or false bool_set
# reads, and a choice. The rest (action-spec, label, name, tag-slides)
# str_set keeps as they are, unexpanded, so any value stays.
TALK_FRAME_FORMS = {
    "auto-break-coverage": fraction,
    "auto-break": lambda v: v in ("true", "false"),
    "supplementary-frame": lambda v: v in ("true", "false"),
    "vertical-alignment": lambda v: v in ("bottom", "center", "stretch", "top"),
}


def _frame_attribute(key, value):
    """Whether a heading's attribute that the writer makes a frame option
    is of its form: an allowframebreaks a number from 0 to 1; frameoptions
    a list of words and key=word, which talkify reads (frame_options); any
    other a word."""
    value = value.strip()
    if key == "allowframebreaks":
        return fraction(value)
    if key == "frameoptions":
        return all(re.fullmatch(r"[A-Za-z0-9-]{1,64}(?:=%s)?" % OPTION_WORD.pattern,
                                item.strip()) for item in value.split(",") if item.strip())
    return bool(OPTION_WORD.fullmatch(value))


def held_attributes(doc):
    """Each attribute of doc, a deck's document as JSON, that the beamer
    writer writes as it is (FRAME_ATTRIBUTES), held to its form, one that
    isn't taken out, in place: a slide heading's frame options and
    frameoptions; the columns' totalwidth and align; a column's width and
    align. Returns what was taken out, each named once ("a column's
    width"), in the document's order. Walked with a list of where it is."""
    taken = []
    stack = [doc.get("blocks")]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(reversed(node))
            continue
        if not isinstance(node, dict):
            continue
        kind, content = node.get("t"), node.get("c")
        attr, rules = None, {}
        if kind == "Header" and isinstance(content, list) and len(content) == 3:
            attr = content[1]
            rules = {key: ("a slide's " + key, lambda v, k=key: _frame_attribute(k, v))
                     for key in FRAME_ATTRIBUTES + ("frameoptions",)}
        elif kind == "Div" and isinstance(content, list) and len(content) == 2:
            attr = content[0]
            classes = attr[1] if isinstance(attr, list) and len(attr) == 3 else []
            if "columns" in classes:
                rules["totalwidth"] = ("the columns' totalwidth",
                                       lambda v: bool(LENGTH.fullmatch(v.strip())))
                rules["align"] = ("the columns' align", lambda v: v.strip() in ALIGNMENTS)
            if "column" in classes:
                rules["width"] = ("a column's width",
                                  lambda v: bool(COLUMN_WIDTH.fullmatch(v.strip())))
                rules["align"] = ("a column's align", lambda v: v.strip() in ALIGNMENTS)
        if isinstance(attr, list) and len(attr) == 3 and isinstance(attr[2], list):
            kept = []
            for pair in attr[2]:
                key, value = (pair + [None, None])[:2] if isinstance(pair, list) else (None, None)
                if key in rules and not (isinstance(value, str) and rules[key][1](value)):
                    if rules[key][0] not in taken:
                        taken.append(rules[key][0])
                    continue
                kept.append(pair)
            attr[2][:] = kept
        stack.extend(reversed([v for v in node.values() if isinstance(v, (list, dict))]))
    return taken


# Columns as the writer opens them (wrapDiv in Writers/LaTeX/Util.hs):
# columns with an alignment, beamer's T by default, and perhaps
# totalwidth and onlytextwidth; a column with an alignment if it has one.
# Its options read in one pass, with no bracket but inside braces
# (latexsource.OPTION): [^\]]* read each of a stranger's thousands of
# \begin{column}[ never closed to the text's end.
COLUMNS = re.compile(r"\\begin\{(columns|column)\}"
                     r"\[((?:[^][{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\]")
# beamer's alignments as ltx-talk's keys, which have no baseline variant.
COLUMN_KEYS = {"T": "t", "t": "t", "c": "c", "b": "b"}
# ltx-talk's vertical-alignment for each.
COLUMN_ALIGNMENTS = {"t": "top", "c": "center", "b": "bottom"}
# A footnote as the writer writes one for beamer (inlineToLaTeX's Note,
# Writers/LaTeX.hs): from the current overlay on, and on the frame rather
# than a column. ltx-talk takes the overlay for an action and stops on
# beamer's counter, and takes [frame] for the footnote's number.
BEAMER_FOOTNOTE = re.compile(r"\\footnote(?:<\\value\{beamerpauses\}->|<\.->)\[frame\]")
# A numbered list's style as the writer gives beamer one, beamer's own
# template on the line after \begin{enumerate} ([a.], [(i)], [1)]), which
# ltx-talk, whose optional argument is an action, sets as text before the
# first \item. LaTeX's \labelenumi does it, as the writer has it for any
# other class.
LIST_STYLE = re.compile(
    r"(\\begin\{enumerate\}(?:\[<\+->\])?)\n([ \t]*)\[(\()?([1aAiI])([.)])\]\n")
LIST_COUNTERS = {"1": "arabic", "a": "alph", "A": "Alph", "i": "roman", "I": "Roman"}
# A section as the writer writes one. ltx-talk reads a section's optional
# argument as keys when it holds an = and as its short title otherwise,
# and with none given takes the title for it: a title with an = in it
# ("Profit: MR = MC") stopped LaTeX. A short title given as the key
# shorttitle is read as written.
SECTION = re.compile(r"\\(section|subsection|subsubsection)(\*?)(?=[\[{])")
SECTION_KEYS = ("bookmark", "label", "nameref", "numbered", "unnumbered", "quote",
                "running", "shorttitle", "subtitle", "toc")
# beamer's modes as ltx-talk names them (header-includes'
# \mode<presentation>{...}): ltx-talk has projector, handout, and article,
# one at a time, and took presentation, or beamer|handout, for an overlay
# and set it as text. The PDF is ltx-talk's projector mode, so a mode
# beamer would show there is projector, and any other article, which
# isn't shown. \mode*, which ltx-talk took for \mode with * to show, goes.
MODES = re.compile(r"\\mode\s*<([^<>]*)>")
SHOWN_MODES = ("presentation", "beamer", "projector", "all")


def group_end(tex, at, opening="{", closing="}"):
    """The index just past the group that opens at tex[at], braces inside
    it counted and escaped characters skipped, or -1 if it doesn't
    close. For [ ], what's in braces inside is skipped too."""
    asked = _asked_groups(tex)
    if asked is None or (opening, closing) not in (("{", "}"), ("[", "]")):
        return _scanned_group_end(tex, at, opening, closing)
    if asked.index is not None:
        end = asked.index.end(at, opening)
        if end is not None:
            return end
    end = _scanned_group_end(tex, at, opening, closing)
    asked.read((end if end > 0 else len(tex)) - at)
    return end


class _Groups:
    """Where each group of one text ends, as _scanned_group_end finds it
    from a { or [ the scan from the text's start doesn't take as escaped:
    the text's backslash pairs, braces, and brackets read once, each
    opening closed by the close that ends it, a bracket by one among the
    same braces."""

    def __init__(self, tex):
        self.places = {"{": [], "[": []}
        self.ends = {"{": [], "[": []}
        braces, brackets = [], {}
        level = 0
        for m in GROUP_TOKEN.finditer(tex):
            c = m.group()
            if c == "{" or c == "[":
                if c == "{":
                    braces.append(len(self.places[c]))
                else:
                    brackets.setdefault(level, []).append(len(self.places[c]))
                self.places[c].append(m.start())
                self.ends[c].append(-1)
                level += c == "{"
            elif c == "}":
                level -= 1
                if braces:
                    self.ends["{"][braces.pop()] = m.end()
            elif c == "]":
                if brackets.get(level):
                    self.ends["["][brackets[level].pop()] = m.end()

    def end(self, at, opening):
        """The index past the close of the group opening at at, -1 if it
        doesn't close, or None for a place no group opens."""
        places = self.places[opening]
        k = bisect.bisect_left(places, at)
        return self.ends[opening][k] if k < len(places) and places[k] == at else None


GROUP_TOKEN = re.compile(r"\\.|[][{}]", re.S)
# How long a text is before group_end keeps count of how much of it it
# reads, and the texts it keeps count for, by id, the last 16 asked of.
GROUPS_LONG = 4096
_ASKED_GROUPS = {}


class _AskedGroups:
    """What group_end has read of one long text, and its _Groups once that's
    twice the text's length: each scan of a stranger's thousands of
    \\section{ never closed, or nested, read on to the text's end or the
    close of all, and the scan, asking of each, paid the square of their
    number."""

    def __init__(self, tex):
        self.tex, self.spent, self.index = tex, 0, None

    def read(self, length):
        self.spent += length
        if self.index is None and self.spent > 2 * len(self.tex):
            self.index = _Groups(self.tex)


def _asked_groups(tex):
    """The _AskedGroups kept for tex, made if need be; None for a short
    text."""
    if len(tex) < GROUPS_LONG:
        return None
    asked = _ASKED_GROUPS.get(id(tex))
    if asked is None or asked.tex is not tex:
        if len(_ASKED_GROUPS) >= 16:
            _ASKED_GROUPS.clear()
        asked = _ASKED_GROUPS[id(tex)] = _AskedGroups(tex)
    return asked


def _scanned_group_end(tex, at, opening="{", closing="}"):
    """group_end's answer, read from at."""
    depth, braces, i = 0, 0, at
    while i < len(tex):
        char = tex[i]
        if char == "\\":
            i += 2
            continue
        if opening != "{" and char in "{}":
            braces += 1 if char == "{" else -1
        elif braces == 0 and char == opening:
            depth += 1
        elif braces == 0 and char == closing:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def top_level_split(text):
    """Options split at the commas outside braces."""
    parts, depth, current = [], 0, []
    for char in text:
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts]


def frame_options(options, counts):
    """beamer's frame options as ltx-talk's keys, the rest named in
    counts."""
    keys = []
    for option in top_level_split(options):
        key, _, value = option.partition("=")
        key = key.strip()
        if not option or option in ("fragile", "containsverbatim"):
            continue
        if option in FRAME_KEYS:
            keys.append(FRAME_KEYS[option])
        elif key == "allowframebreaks" and fraction(value.strip()):
            # beamer's fraction of the slide filled before a break.
            keys += ["auto-break=true", "auto-break-coverage=" + value.strip()]
        elif value and key in TALK_FRAME_KEYS and (
                key not in TALK_FRAME_FORMS or TALK_FRAME_FORMS[key](value.strip())):
            keys.append(option)
        elif option not in counts["dropped"]:
            counts["dropped"].append(option)
    return keys


def list_styles(tex):
    """beamer's numbered-list templates as LaTeX's \\labelenumi, ii, ...,
    by how deep the list is: the lists begun before it and not ended,
    found once (counted again from the start for each, 32,000 lists cost
    20 seconds)."""
    begins = [m.start() for m in re.finditer(re.escape("\\begin{enumerate}"), tex)]
    ends = [m.start() for m in re.finditer(re.escape("\\end{enumerate}"), tex)]

    def one(m):
        depth = (bisect.bisect_left(begins, m.start()) - bisect.bisect_left(ends, m.start())
                 + 1)
        if not 1 <= depth <= 4:
            return m.group(1) + "\n"
        counter = "enum" + ("i", "ii", "iii", "iv")[depth - 1]
        number = "\\%s{%s}" % (LIST_COUNTERS[m.group(4)], counter)
        label = "(%s)" % number if m.group(3) else number + m.group(5)
        return "%s\n%s\\def\\label%s{%s}\n" % (m.group(1), m.group(2), counter, label)
    return LIST_STYLE.sub(one, tex)


# A section's footnotes, which only its slide sets (deck-pdf.lua): marks
# and texts the short title, which bookmarks and contents take, leaves out.
SECTION_NOTES = re.compile(r"\\oersection(?:mark|notes)(?=\{)")


def without_section_notes(title):
    """A section's title without its footnotes' marks and texts."""
    out, pos = [], 0
    for m in SECTION_NOTES.finditer(title):
        if m.start() < pos:
            continue
        end = group_end(title, m.end())
        if end < 0:
            break
        out.append(title[pos:m.start()])
        pos = end
    out.append(title[pos:])
    return "".join(out)


def section_titles(tex):
    """Each section's short title given as ltx-talk's shorttitle key."""
    out, pos = [], 0
    while True:
        m = SECTION.search(tex, pos)
        if not m:
            out.append(tex[pos:])
            return "".join(out)
        i, short = m.end(), None
        if tex[i] == "[":
            j = group_end(tex, i, "[", "]")
            if j < 0:
                out.append(tex[pos:i])
                pos = i
                continue
            short, i = tex[i + 1:j - 1], j
        k = group_end(tex, i) if i < len(tex) and tex[i] == "{" else -1
        if k < 0:
            out.append(tex[pos:i])
            pos = i
            continue
        title = tex[i + 1:k - 1]
        if short is not None and short.split("=", 1)[0].strip() in SECTION_KEYS \
                and "=" in short:
            keys = short
        else:
            keys = "shorttitle={%s}" % without_section_notes(title if short is None else short)
        out.append(tex[pos:m.start()] + "\\%s%s[%s]{%s}" % (m.group(1), m.group(2), keys, title))
        pos = k


# Pandoc's beamer writer links to a heading's, a div's, or a span's id
# with \hyperlink, which names a destination beamer makes of a \label;
# ltx-talk's \label makes none, so such a link landed on the PDF's last
# page. \hyperref goes to the anchor the label records. A name a
# \hypertarget makes is left to \hyperlink.
HYPERLINK = re.compile(r"\\hyperlink\{([^{}\]]*)\}")
LABEL = re.compile(r"\\label\{([^{}]*)\}")
HYPERTARGET = re.compile(r"\\hypertarget\{([^{}]*)\}")


def hyperlinks(tex):
    """Each \\hyperlink to a label as a \\hyperref to it."""
    labels = set(LABEL.findall(tex)) - set(HYPERTARGET.findall(tex))
    return HYPERLINK.sub(lambda m: "\\hyperref[%s]" % m.group(1) if m.group(1) in labels
                         else m.group(0), tex)


# ltx-talk's \label takes an overlay, and writes the label only on the
# steps it names. From 0.6.14 (2026-11-20) it names the current step, "."
# by default, where it had named the first: measured with 0.6.14, a label
# in a frame without steps, or outside a frame, was written on none, so
# every \hyperref to it was undefined and made no link. Each label names
# the first step, as before 0.6.14, which the earlier releases read alike.
LABEL_CALL = re.compile(r"\\label(?=\{)")


def first_step_labels(tex):
    """Each \\label{…} as \\label<1>{…}; one with an overlay stays."""
    return LABEL_CALL.sub(lambda m: "\\label<1>", tex)


def talkify(tex):
    """Pandoc's beamer LaTeX as ltx-talk with frame-title-arg builds it.
    ltx-talk reads a frame's options as keys only when they hold an =, and
    otherwise as an overlay specification; it can't take a verbatim body in
    a frame, only in frame*; and a frame without a title takes the first
    token of its body as one. So: a frame holding code becomes frame*,
    beamer's fragile and containsverbatim go, allowframebreaks and t, c,
    and b become ltx-talk's keys, a key=value option naming one of
    ltx-talk's keys stays, any other is dropped, and a frame with no title
    gets an empty one, which ltx-talk neither shows nor tags. Frames don't
    nest, so each \\begin{frame} is closed by the next \\end{frame} that
    isn't code. Columns' alignments become ltx-talk's t, c, and b, and
    their totalwidth its width; a footnote loses beamer's overlay and
    [frame]; a numbered list's style is LaTeX's \\labelenumi; a
    section's short title is given as a key; beamer's modes are
    ltx-talk's; a link to a label is a \\hyperref (hyperlinks); and a
    label is written on a frame's first step (first_step_labels). Code
    is set aside first, so none of this touches it.
    Returns the LaTeX and counts: verbatim frames, untitled frames, and
    the options dropped."""
    counts = {"verbatim": 0, "untitled": 0, "dropped": []}
    held, pieces, last = [], [], 0
    for start, end in verbatim_spans(tex):
        held.append(tex[start:end])
        pieces += [tex[last:start], HELD % (len(held) - 1)]
        last = end
    tex = "".join(pieces + [tex[last:]])

    def columns(m):
        keys, aligned = [], ""
        for option in m.group(2).split(","):
            option = option.strip()
            if option in COLUMN_KEYS and m.group(1) == "columns":
                # The columns' alignment, each column's that names none:
                # set on ltx-talk's column keys, not given to columns,
                # whose t, c, and b it inherits from column, which l3keys
                # of 2026-11-16 refuses (the key 'talk/column/vertical-
                # alignment' unknown, measured with l3kernel r81255).
                aligned = "\\SetKeys[talk/column]{vertical-alignment=%s}" % (
                    COLUMN_ALIGNMENTS[COLUMN_KEYS[option]])
            elif option in COLUMN_KEYS:
                keys.append(COLUMN_KEYS[option])
            elif option.startswith("totalwidth=") and m.group(1) == "columns" \
                    and LENGTH.fullmatch(option.split("=", 1)[1].strip()):
                keys.append("width=" + option.split("=", 1)[1].strip())
            elif option and option != "onlytextwidth" and option not in counts["dropped"]:
                counts["dropped"].append(option)
        return "\\begin{%s}%s%s" % (m.group(1), "[%s]" % ",".join(keys) if keys else "",
                                   aligned)
    tex = COLUMNS.sub(columns, tex)
    tex = BEAMER_FOOTNOTE.sub(lambda m: "\\footnote", tex)
    tex = list_styles(tex)
    tex = section_titles(tex)
    tex = MODES.sub(lambda m: "\\mode<%s>" % (
        "projector" if any(mode.strip() in SHOWN_MODES for mode in m.group(1).split("|"))
        else "article"), tex)
    tex = re.sub(r"\\mode\*", "", tex)
    tex = first_step_labels(hyperlinks(tex))
    out, pos = [], 0
    while True:
        m = FRAME.search(tex, pos)
        if not m:
            out.append(tex[pos:])
            break
        out.append(tex[pos:m.start()])
        i, options = m.end(), ""
        if tex.startswith("[", i):
            j = group_end(tex, i, "[", "]")
            if j > 0:
                options, i = tex[i + 1:j - 1], j
        titled = tex.startswith("{", i)
        if titled:
            i += 1
        end = tex.find("\\end{frame}", i)
        if end < 0:
            out.append(tex[m.start():])
            break
        body = tex[i:end]
        keys = frame_options(options, counts)
        star = bool(VERBATIM.search(body))
        counts["verbatim"] += star
        if not titled:
            counts["untitled"] += 1
        environment = "frame*" if star else "frame"
        out.append("\\begin{%s}%s%s%s\\end{%s}" % (
            environment, "[%s]" % ",".join(keys) if keys else "",
            "{" if titled else "{}", body, environment))
        pos = end + len("\\end{frame}")
    tex = "".join(out)
    return HELD_MARK.sub(lambda m: held[int(m.group(1))], tex), counts


def is_svg(src):
    """Whether an image's address is a local SVG file."""
    return src.lower().split("?")[0].endswith(".svg") and "://" not in src


def svg_images(doc):
    """The local SVG images the deck's PDF would show."""
    found = []
    visit(doc.get("blocks", []), lambda n: found.append(n["c"][2][0])
          if n.get("t") == "Image" and is_svg(n["c"][2][0]) else None)
    return found


def svgs_to_pdf(doc, base, out_dir):
    """Each local SVG image made a PDF in out_dir with rsvg-convert, and
    the image pointed at it by its absolute path: Pandoc's LaTeX writer
    gives an SVG \\includesvg, which needs Inkscape and takes no alt text,
    and the template doesn't load it. Returns the SVGs that couldn't be
    made PDFs, each with why."""
    failed, made = [], {}

    def one(node):
        if node.get("t") != "Image" or not is_svg(node["c"][2][0]):
            return
        target = node["c"][2]
        src = target[0]
        if src not in made:
            out = os.path.join(out_dir, "svg-%d.pdf" % len(made))
            # The address as Markdown gives it, a space as %20.
            source = P(base).referenced(unquote(src))
            why = None
            if not os.path.isfile(source):
                why = "there's no such file"
            elif shutil.which("rsvg-convert") is None:
                why = "rsvg-convert isn't installed"
            else:
                done = subprocess.run(["rsvg-convert", "-f", "pdf", "-o", out, source],
                                      capture_output=True, text=True, errors="replace",
                                      stdin=subprocess.DEVNULL)
                if done.returncode:
                    why = "rsvg-convert: " + (" ".join(done.stderr.split())[:120]
                                              or "exit %d" % done.returncode)
            made[src] = None if why else out
            if why:
                failed.append((src, why))
        if made[src]:
            target[0] = made[src]
    visit(doc.get("blocks", []), one)
    return failed


RERUN = re.compile(r"Warning:.*Rerun", re.I)
# ltx-talk (0.6.9 to 0.6.12) stops on an older LaTeX, and loads the font and the math
# package below, which TinyTeX doesn't install with it, and hyperref, which
# loads nameref, a package of its own since hyperref 7.01t, which updating
# TeX Live doesn't install where an older hyperref was.
LTX_TALK_LATEX = "2026-06-01"
LTX_TALK_FILES = (("ltx-talk.cls", "ltx-talk"),
                  ("lua-unicode-math.sty", "lua-unicode-math"),
                  ("NewCMSans10-Regular.otf", "newcomputermodern"),
                  ("nameref.sty", "nameref"))


def ltx_talk_problem():
    """Why a deck's PDF can't be built here, or None: LuaLaTeX missing,
    ltx-talk or what it loads not installed, or a LaTeX older than it
    takes."""
    if shutil.which(latexbuild.ENGINE) is None:
        return (f"{latexbuild.ENGINE} is not on the path, and a deck's PDF is built "
                "with it (see docs/installation.md).")
    if shutil.which("kpsewhich"):
        missing = []
        for name, package in LTX_TALK_FILES:
            found = subprocess.run(["kpsewhich", name], capture_output=True, text=True,
                                   stdin=subprocess.DEVNULL).stdout.strip()
            if not found:
                missing.append(package)
        if missing:
            return ("A deck's PDF is built with the ltx-talk class, and TeX doesn't have "
                    + ", ".join(missing) + ": `" + latexbuild.tlmgr_command(
                        "install " + " ".join(missing)) + "` installs "
                    + ("it" if len(missing) == 1 else "them")
                    + " (see docs/installation.md).")
    release = latexbuild.latex_release()
    if release and release < LTX_TALK_LATEX:
        return (f"{latexbuild.ENGINE} runs the LaTeX release of {release}, and the "
                f"ltx-talk class a deck's PDF is built with needs {LTX_TALK_LATEX} or "
                "later (TeX Live 2026); docs/installation.md says how to update.")
    return None


# How long one LuaLaTeX run may take: a long deck takes seconds, and
# LaTeX caught in a loop, as ltx-talk 0.6.9 is by a \footnotetext the
# template hadn't fixed, never finishes.
LATEX_TIMEOUT = 300
# How many times LuaLaTeX may run on a deck: twice at least, and again
# while the log asks for it or the .aux changes, up to this.
LATEX_RUNS = 4
# beamer's commands a deck's header-includes may give, which ltx-talk
# hasn't: the template makes them do nothing, and the run names them.
BEAMER_COMMANDS = re.compile(
    r"\\(setbeamertemplate|setbeamercolor|setbeamerfont|setbeamersize|setbeamercovered"
    r"|setbeameroption|addtobeamertemplate|defbeamertemplate|usebeamercolor"
    r"|usebeamerfont|usebeamertemplate|usetheme|usecolortheme|usefonttheme"
    r"|useinnertheme|useoutertheme|beamertemplate[a-z]+|logo|titlegraphic"
    r"|AtBeginSection|AtBeginSubsection|AtBeginPart)(?![A-Za-z@])")
# What the template writes to the log when ltx-talk's code for a slide's
# title isn't the code it knows, and every slide's title is tagged at one
# level.
ONE_LEVEL = "oer: every frame title tagged at one level"
# And when LaTeX's footnote code isn't the code it knows, and a footnote's
# mark given apart from its text is a number, not tied to the text.
UNLINKED = "oer: footnote marks given apart not linked"
# And when ltx-talk's code for a block isn't the code it knows, and a
# block's title stays a paragraph.
UNTAGGED_BLOCKS = "oer: block titles not tagged as headings"


def raw_text(value):
    """The LaTeX in a metadata value: raw blocks and inlines, and text."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") in ("RawBlock", "RawInline"):
                found.append(node["c"][1])
            elif node.get("t") in ("Str", "MetaString"):
                found.append(node["c"])
            else:
                walk(node.get("c"))
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(value)
    return " ".join(found)


def tidy(path):
    """What LaTeX leaves in a deck's PDF, put right in place, and a count
    of what it can't put right:

    - Links in content LaTeX left untagged, which tagpdf gathers in a
      structure element of their own ("Ignored link annotations", an
      Artifact holding a Link holding only the annotations), taken out with
      it: a slide's earlier steps' links (ltx-talk tags a frame's last slide
      only), those in what a step hasn't shown yet too, which a screen
      reader in Acrobat met as links saying "artifact" and keyboard focus
      landed on unseen. veraPDF failed a step with two, which share one Link
      element (8.2.5.20-2). Any other Artifact is left alone.
    - A /Ref to a structure element the tree doesn't hold: a table's head
      that LaTeX sets again to repeat it gives its marks structure elements
      no page holds, and the captions' repair takes out the artifact the
      repeat is (8.2.5.14-3).
    - A footnote's mark with no /Ref to a note that refers back to it,
      counted, as PDF/UA-2 asks for one (8.2.5.14): the template ties each
      mark to its note, and one that isn't means LaTeX's footnote code isn't
      the code it was written for.

    Returns {"step_links": n, "ghost_refs": n, "untied_marks": n}."""
    import pikepdf
    counts = {"step_links": 0, "ghost_refs": 0, "untied_marks": 0}
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None:
            return counts

        def kids_of(node):
            kids = node.get("/K")
            if kids is None:
                return []
            return list(kids) if isinstance(kids, pikepdf.Array) else [kids]

        def refs_of(elem):
            refs = elem.get("/Ref")
            if refs is None:
                return []
            return [r for r in (list(refs) if isinstance(refs, pikepdf.Array) else [refs])
                    if isinstance(r, pikepdf.Dictionary)]

        def annotations(node, found, structs):
            """The link annotations under a link bin, its structure
            elements gathered in structs, or None if it holds anything else:
            content, or an annotation other than a link."""
            for kid in kids_of(node):
                if not isinstance(kid, pikepdf.Dictionary):
                    return None
                if kid.get("/Type") == "/OBJR":
                    if kid.get("/Obj") is None or kid.Obj.get("/Subtype") != "/Link":
                        return None
                    found.append(kid.Obj)
                elif "/S" in kid and kid.get("/Type") != "/MCR":
                    if kid.is_indirect:
                        structs.add(kid.objgen)
                    if annotations(kid, found, structs) is None:
                        return None
                else:
                    return None
            return found

        def walk(node, parent, seen, bins):
            if isinstance(node, pikepdf.Array):
                for kid in node:
                    walk(kid, parent, seen, bins)
                return
            if not isinstance(node, pikepdf.Dictionary) or "/S" not in node:
                return
            if node.is_indirect:
                if node.objgen in seen:
                    return
                seen.add(node.objgen)
            if node.get("/S") == "/Artifact" and bins is not None:
                structs = {node.objgen} if node.is_indirect else set()
                found = annotations(node, [], structs)
                if found:
                    bins.append((node, parent, found, structs))
                    return
            kids = node.get("/K")
            if kids is not None:
                walk(kids, node, seen, bins)

        bins = []
        walk(root.get("/K"), root, set(), bins)
        gone, annots = set(), []
        for node, parent, found, structs in bins:
            annots += found
            gone |= structs
            kids = parent.get("/K")
            if isinstance(kids, pikepdf.Array):
                parent.K = pikepdf.Array([k for k in kids if not (
                    isinstance(k, pikepdf.Dictionary) and k.is_indirect
                    and k.objgen == node.objgen)])
            elif isinstance(kids, pikepdf.Dictionary) and kids.is_indirect \
                    and kids.objgen == node.objgen:
                del parent["/K"]
        if annots:
            listed_gone = {a.objgen for a in annots if a.is_indirect}
            keys = {int(a.StructParent) for a in annots if "/StructParent" in a}
            for page in pdf.pages:
                listed = page.obj.get("/Annots")
                if listed is None:
                    continue
                kept = [a for a in listed if not (a.is_indirect and a.objgen in listed_gone)]
                if len(kept) != len(listed):
                    counts["step_links"] += len(listed) - len(kept)
                    page.obj.Annots = pikepdf.Array(kept)
            tree = root.get("/ParentTree")
            if tree is not None and keys:
                numbers = pikepdf.NumberTree(tree)
                for key in keys:
                    if key in numbers:
                        del numbers[key]
        if gone and root.get("/IDTree") is not None:
            names = pikepdf.NameTree(root.IDTree)
            for key in [k for k, v in names.items()
                        if isinstance(v, pikepdf.Dictionary) and v.is_indirect
                        and v.objgen in gone]:
                del names[key]
        # What the tree holds now, the bins out of it.
        reachable = set()
        walk(root.get("/K"), root, reachable, None)
        for objgen in list(reachable):
            elem = pdf.get_object(objgen)
            refs = elem.get("/Ref")
            if refs is None:
                continue
            listed = list(refs) if isinstance(refs, pikepdf.Array) else [refs]
            kept = [r for r in refs_of(elem) if r.is_indirect and r.objgen in reachable]
            if len(kept) != len(listed):
                counts["ghost_refs"] += len(listed) - len(kept)
                if kept:
                    elem.Ref = pikepdf.Array(kept)
                else:
                    del elem["/Ref"]
        for objgen in reachable:
            mark = pdf.get_object(objgen)
            if mark.get("/S") != "/footnotemark":
                continue
            notes = [r for r in refs_of(mark) if r.get("/S") == "/footnote"]
            if not notes or not all(objgen in [m.objgen for m in refs_of(n) if m.is_indirect]
                                    for n in notes):
                counts["untied_marks"] += 1
        if bins or counts["ghost_refs"]:
            pdfsave.save(pdf, path)
    return counts


def build_pdf(intermediate, base, out_pdf, *, template, filters, language,
              standards=("ua-2",), ua1_math="office", ratio="auto", title=None,
              repair_captions=True, remove_empty_paragraphs=True, env=None,
              keep=None, trace=None, picture_paths=True, code_wrap=None, footer="",
              record=None, trust="yes"):
    """One deck's tagged PDF, through ltx-talk: the deck's filtered
    intermediate, its headings renumbered (renumber), written by
    Pandoc's beamer writer with template and filters, talkified, and
    built by LuaLaTeX in a folder of its own, at least twice (ltx-talk's
    first run leaves a placeholder page) and again while the log asks
    for it or the .aux file changed, up to LATEX_RUNS times (unsettled:
    still asking, or changed, after the last), each run stopped after
    LATEX_TIMEOUT seconds; then the tables' captions retagged, the
    empty paragraph elements taken out, and each heading's marked content
    given as plain MCIDs, as for a book's PDF. title names
    the PDF when the deck has none. keep: a folder the LaTeX is copied
    to. picture_paths: whether picture mode is drawn with pict2e
    (latexbuild.PICTURE_PATHS). code_wrap: how far a block of code too
    wide for its slide is set smaller before its lines wrap, the fit
    macros' own default where None. footer: text for every slide's foot,
    the deck's license with slides.license_footer, which ltx-talk's
    footer sets as an element of its own (ltx-talk.latex). record: the
    build record's key for what LaTeX built the deck with (lib/texrecord.py,
    "slides (intro)"), written where a run builds beside. An SVG that
    can't be made a PDF stops it
    before LaTeX, which can't show one. Returns a dict: ok, pages, log
    (the last run's), timeout (LaTeX stopped), unsettled, ratio and why,
    level, frame tag, whether each slide's title was tagged at its own
    level, talkify's counts, the SVGs that couldn't be converted and
    why, the beamer commands header-includes gives, and the repairs'
    counts. trust: --trust-latex, below yes the deck's formulas and raw
    LaTeX held to the level (lib/latextrust.py), a refusal stopping the
    deck's PDF, and LaTeX run without shell escape; it runs in a folder
    of its own, which its pictures are extracted into, at every level."""
    with open(intermediate, encoding="utf-8") as fh:
        doc = json.load(fh)
    meta = doc.get("meta") or {}
    level = level_of(doc)
    if level is None:
        level = slide_level(doc.get("blocks", []))
    shape, why = aspect_ratio(meta, ratio)
    result = {"ok": False, "pages": 0, "log": "", "timeout": False, "unsettled": False,
              "ratio": shape, "ratio_why": why, "level": level, "tag": None, "own_levels": True,
              "linked_marks": True, "block_headings": True, "tidied": None,
              "talkify": None, "svg_failed": [], "retag": None, "paragraphs": None, "headings": None,
              "held": [],
              "beamer_commands": sorted(set(BEAMER_COMMANDS.findall(
                  raw_text(meta.get("header-includes"))))),
              "pdf": out_pdf}
    level = renumber(doc.get("blocks", []), level)
    result["tag"] = tag = frame_tag(doc.get("blocks", []), level)
    # The deck's own raw LaTeX, formulas, and front matter, read for the
    # files they name before LaTeX runs (texreads): one leading outside
    # what the part reads stops the deck's PDF; what can't be followed is
    # noted.
    deck = os.path.splitext(os.path.basename(intermediate))[0]
    found = texreads.scan_document(doc, f"the deck {deck}'s raw LaTeX",
                                   [P(base).run_dir(), P(base).sources()], texreads.rule(P(base)),
                                   f"the deck {deck}'s formula")
    result["scan_notes"] = found.notes
    if found.stops:
        result["refused"] = texreads.stop_message(
            found.stops, texreads.part_of(P(base)), "The deck's PDF wasn't built.")
        return result
    loads = ""
    if trust != "yes":
        import latextrust
        used = set()
        name = deck[:-len(".filtered")] if deck.endswith(".filtered") else deck
        lines = latextrust.refusal_lines(latextrust.refused(doc, trust, used=used),
                                         f"the deck {name}")
        if not lines:
            try:
                loads = latextrust.package_latex(latextrust.package_paths(used))
            except ValueError as exc:
                lines.append(f"  {exc}")
        if lines:
            result["refused"] = projectpaths.lines(
                f"--trust-latex {trust} refuses what the deck supplies:", *lines,
                "The deck's PDF wasn't built.")
            return result
    work = projectpaths.mkdtemp(prefix="deck-pdf-")
    try:
        result["svg_failed"] = svgs_to_pdf(doc, base, work)
        if result["svg_failed"]:
            result["log"] = "".join(
                f"! An SVG image couldn't be made a PDF, which LaTeX can't show: {src}: "
                f"{reason}.\n" for src, reason in result["svg_failed"])
            return result
        # What the beamer writer writes as it is, held to its form first.
        result["held"] = held_attributes(doc)
        source = os.path.join(work, "deck.json")
        with open(source, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        # A photograph whose EXIF orientation turns it, which LaTeX doesn't
        # read: a copy drawn the way a browser shows it, found first.
        scaled = (env or os.environ).get("DOWNSAMPLED") or None
        upright = downsample.upright(base, [doc], os.path.join(work, "upright"), scaled)
        tex = os.path.join(work, "deck.tex")
        standards = [str(s).strip() for s in standards if str(s).strip()] or ["ua-2"]
        # The font setting first, read before the template's faces.
        macros = latexbuild.STATIC_FONTS + latexbuild.PDF_MACROS
        if code_wrap is not None:
            macros = latexbuild.code_wrap_latex(code_wrap) + macros
        # Picture mode in LaTeX's own fonts, where picture_paths is off.
        if not picture_paths:
            macros += latexbuild.PICTURE_FONTS
        ua1 = latexbuild.is_ua1(standards)
        if ua1:
            macros += latexbuild.UA1_LINKS
        macros += "\\ifdefined\\directlua\n" + latexbuild.UM_ALIASES + "\\fi\n"
        # A layout entry's package, by its path in TeX's tree.
        macros += loads
        # The macros go to Pandoc in a defaults file, which takes a variable
        # as -V does: as one argument on the command line they had grown
        # past the 128 KiB Linux takes in one ("Argument list too long").
        defaults = os.path.join(work, "deck-defaults.yaml")
        with open(defaults, "w", encoding="utf-8") as fh:
            json.dump({"variables": {"oer-macros": macros}}, fh)
        command = [*pandocrun.PANDOC, "-f", "json", "-t", "beamer", "-s", source, "-o", tex,
                   "--template", template, "--slide-level", str(level),
                   "--extract-media", os.path.join(work, "media"),
                   *downsample.resource_args(scaled, upright,
                                             originals=P(base).originals()),
                   "-M", f"lang={language}",
                   "-V", f"aspect-ratio={shape}", "-V", f"frametitle-tag={tag}",
                   "-V", "math-setup=" + latexbuild.math_setup(standards, ua1_math),
                   "-d", defaults, "-V", "code-spaces=" + latexbuild.CODE_SPACES
                   ] + highlighting.ARGS
        for standard in standards:
            command += ["-M", f"pdfstandard={standard}"]
        if ua1:
            # PDF/UA-1 wants a /Contents on every link, and a footnote's
            # mark, which LaTeX makes a link, gets none; ltx-talk loads
            # hyperref itself, so the option goes before the class.
            command += ["-V", "hyperfootnotes-off=true"]
        if title and not meta.get("title") and not meta.get("title-meta"):
            command += ["-M", f"title-meta={title}"]
        # Metadata, not a variable, so the writer escapes it as LaTeX.
        footer = " ".join(str(footer or "").split())
        if footer:
            command += ["-M", f"oer-license-footer={footer}"]
        for path in filters:
            command += ["--lua-filter", path]
        if trace:
            trace(command)
        done = pandocrun.captured(command, cwd=P(base).run_dir(),
                                  env=dict(env or os.environ, DECK_SLIDE_LEVEL=str(level)))
        if done.returncode:
            result["log"] = projectpaths.pandoc_said(done.stderr, command)
            return result
        with open(tex, encoding="utf-8") as fh:
            text, result["talkify"] = talkify(fh.read())
        with open(tex, "w", encoding="utf-8") as fh:
            fh.write(text)
        if keep:
            os.makedirs(keep, exist_ok=True)
            shutil.copy(tex, os.path.join(keep, os.path.splitext(
                os.path.basename(out_pdf))[0] + ".tex"))
        log_path = os.path.join(work, "deck.log")
        aux_path, aux = os.path.join(work, "deck.aux"), None
        result["unsettled"] = True
        # Every run's list, as each writes its own afresh (texreads.Runs).
        runs = texreads.Runs()
        for run in range(1, LATEX_RUNS + 1):
            try:
                done = subprocess.run(
                    [latexbuild.ENGINE, *(["-no-shell-escape"] if trust != "yes" else []),
                     texreads.RECORDER, "-interaction=nonstopmode",
                     "-halt-on-error", "-file-line-error", "deck.tex"],
                    cwd=work, capture_output=True, text=True, errors="replace",
                    stdin=subprocess.DEVNULL, env=env, timeout=LATEX_TIMEOUT)
            except subprocess.TimeoutExpired:
                done = None
            runs.add(os.path.join(work, "deck.fls"))
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as fh:
                    log = fh.read()
            if done is None:
                result["timeout"] = True
                result["log"] = log
                return result
            result["log"] = log or done.stdout
            if done.returncode or not latexbuild.whole_pdf(os.path.join(work, "deck.pdf")):
                return result
            # LaTeX asks for no run where a label is defined twice, as
            # ltx-talk defines a frame's on each page of a frame it breaks,
            # though a footnote's link target has changed: ltx-talk tags a
            # frame's last step, which a first run doesn't know.
            previous, aux = aux, None
            if os.path.exists(aux_path):
                with open(aux_path, encoding="utf-8", errors="replace") as fh:
                    aux = fh.read()
            if run >= 2 and not RERUN.search(log) and aux == previous:
                result["unsettled"] = False
                break
        result["own_levels"] = ONE_LEVEL not in result["log"]
        result["linked_marks"] = UNLINKED not in result["log"]
        result["block_headings"] = UNTAGGED_BLOCKS not in result["log"]
        outside = runs.outside(texreads.rule(P(base), also=[work]))
        if outside:
            result["refused"] = texreads.recorder_stop(
                outside, lambda path: texreads.shown(P(base).top(), path),
                f"the deck {deck}'s PDF", part=texreads.part_of(P(base)))
            return result
        if record and projectpaths.builds_beside():
            import texrecord
            try:
                texrecord.write(base, record, runs.write(os.path.join(work, "deck-runs.fls")),
                                os.path.join(work, "deck.pdf"), result["log"], latexbuild.ENGINE)
            except OSError as exc:
                result["unrecorded"] = str(exc)
        os.makedirs(os.path.dirname(os.path.abspath(out_pdf)), exist_ok=True)
        shutil.copyfile(os.path.join(work, "deck.pdf"), out_pdf)
        result["pages"] = latexbuild.pages_written(result["log"]) or 0
        result["ok"] = True
    finally:
        shutil.rmtree(work, ignore_errors=True)
    import pdfretag
    import pdfparagraphs
    import pdfheadings
    if pdfretag.pikepdf is not None:
        captioned = captioned_tables(doc.get("blocks", []))
        if repair_captions and captioned:
            result["retag"] = pdfretag.retag(out_pdf, captioned)
        if remove_empty_paragraphs:
            result["paragraphs"] = pdfparagraphs.remove_from(out_pdf)
        result["tidied"] = tidy(out_pdf)
        result["headings"] = pdfheadings.plain_from(out_pdf)
    # LuaLaTeX ran in a folder named at random, which its ID takes in.
    if result["ok"]:
        latexbuild.steady_id(out_pdf, env)
    return result

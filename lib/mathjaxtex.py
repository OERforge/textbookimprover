"""
mathjaxtex -- what a page's MathJax reads in its TeX and texmath and
LaTeX don't, written as what they do, as MathJax reads it.

A site that typesets its formulas with MathJax writes them for MathJax,
and some of what MathJax reads the run's readers refuse: the import
takes a formula only in the commands texmath knows
(importpages.formula_problem), so a formula holding one of these was
dropped from the book. Each is done here as MathJax does it on the
page, from the page's own HTML, after sitesource.mathjax_math has made
its formulas scripts:

  - each display formula numbered as the page's MathJax setup says
    (tags_of): "none", MathJax's default, numbers none but those with a
    \\tag; "ams" numbers each row of equation, align, gather, and their
    kin, unless starred or marked \\nonumber or \\notag; "all" numbers
    every display formula too. A formula with a number or a \\label is
    written as a LaTeX book's numbered formula is read (an equation
    span: its labels' anchors, the formula with its number as a \\tag,
    the number), so every target sets the number where a LaTeX book's
    goes; the formula is a <math> carrying its TeX as an annotation,
    which Pandoc's reader takes as the formula (3.4 and later), where a
    <script> would close the span around it;
  - each \\ref{key} and \\eqref{key} in the text, which MathJax resolves
    on the page (processRefs), a link to its formula, its number and
    for \\eqref the number in parentheses; one to a label no numbered
    formula on the page has is left as it was, where MathJax shows
    "???", and reported;
  - mhchem's \\ce rewritten as the plain TeX it stands for (mhchem.py),
    and one mhchem.py doesn't read left as it was, and reported;
  - a % inside \\text{...} escaped (text_percent).

LibreTexts' pages put the page's number before each count, and their
setup is read in libretexts.py, which calls these with it.

A page is a stranger's: each pass reads a formula's text a bounded
number of times, and formulas are put in place once for each parent,
so a page of thousands of formulas, or a formula of thousands of
labels, costs no more than its length.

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

import re

import htmlparse as hp
import latexsource
import mhchem
import sitesource

REF = re.compile(r"\\(eq)?ref\s*\{([^{}]*)\}")
STRIP = re.compile(r"\\(?:nonumber|notag)(?![A-Za-z@])")
# MathJax's environments that take tags: one numbered among them suppresses
# the display formula's own number (AllTags.finalize), and each numbers its
# rows, or not when it's starred, as LaTeX does.
TAGGABLE = re.compile(r"\\begin\s*\{(equation|align|gather|multline|alignat|"
                      r"flalign|eqnarray|xalignat|xxalignat)\*?\}")
LABELED = re.compile(r"\\(?:label|tag)(?![A-Za-z@])")
# MathJax 3's and 4's setting (tex: {tags: "ams"}), and MathJax 2's
# (TeX: {equationNumbers: {autoNumber: "AMS"}}), in a page's own script.
TAGS_SETTING = re.compile(r"""\b(?:tags|autoNumber)\s*:\s*(["'])(none|ams|all)\1""",
                          re.I)
TEXT_MODE = re.compile(r"\\(?:text|textrm|textit|textbf|textsf|texttt|textup|"
                       r"textnormal|mbox)\s*\{")
COUNTS = {
    "numbered-formulas": "display formula(s) numbered or labeled as MathJax "
                         "does it, set as a LaTeX book's numbered formula is",
    "references": "\\ref or \\eqref in the text made a link to its formula",
    "mhchem": "\\ce written as plain TeX (mhchem.py)",
}


def tags_of(text):
    """How the page's own MathJax setup numbers display formulas: "none",
    "ams", or "all", the last setting the page's HTML gives; None where it
    gives none, which MathJax reads as "none". A setup in a script the
    page loads from a file isn't read."""
    found = None
    for m in TAGS_SETTING.finditer(text):
        found = m.group(2).lower()
    return found


class Tally:
    """What was done on a site's pages, for the unpack report: counts by
    kind, and notes on single formulas, each kind named with prefix."""

    def __init__(self, notes, prefix="mathjax"):
        self.notes, self.prefix, self.counts = notes, prefix, {}

    def count(self, kind, n=1):
        self.counts[kind] = self.counts.get(kind, 0) + n

    def summary(self):
        return [("site", self.prefix + "-" + kind, f"{count} {COUNTS[kind]}")
                for kind, count in sorted(self.counts.items()) if count]


def read_page(name, content, tally, tags, front="", offset=0):
    """Everything above, on one page's content, in place: name is its
    file's, tags how its setup numbers formulas (tags_of; None as
    "none"), front what goes before each count and offset what is added
    to it."""
    if tags is None and any(
            LABELED.search(e.text or "") for e in content.iter()
            if hp.local(e.tag) == "script" and "mode=display" in (e.get("type") or "")):
        tally.notes.append((name, tally.prefix + "-numbering",
                            "the page's HTML doesn't say how its MathJax numbers "
                            "formulas (tags), so it's read as MathJax's default, "
                            "which numbers only a formula with a \\tag; a setup "
                            "in a file the page loads isn't read"))
    for element in content.iter():
        if hp.local(element.tag) == "script" and "%" in (element.text or ""):
            element.text = text_percent(element.text)
    chemistry(name, content, tally)
    labels = number(name, content, tally, tags or "none", front, offset)
    references(name, content, labels, tally)


def chemistry(name, content, tally):
    """Each formula's \\ce written as plain TeX (mhchem.py)."""
    for element in content.iter():
        if hp.local(element.tag) == "script" and "\\ce" in (element.text or ""):
            found = len(mhchem.CE.findall(element.text))
            element.text, unread = mhchem.rewrite(element.text)
            tally.count("mhchem", found - len(unread))
            for argument in unread:
                tally.notes.append((name, "mhchem-unread",
                                    "\\ce{%s} is left as it was: mhchem.py doesn't "
                                    "read it" % argument))


def number(name, content, tally, tags, front="", offset=0):
    """Each display formula numbered as MathJax numbers it with the
    page's tags, each count front and the count plus offset: returns
    {label: number}, the number "" for a label on a formula with none.
    Under "none" a formula with neither \\label nor \\tag is left as it
    was, as there's nothing in it to do."""
    counter = [0]
    labels = {}

    def auto():
        counter[0] += 1
        n = counter[0] + offset
        return front + str(n)

    parent_of = hp.parents(content)
    changes = {}
    for script in [e for e in content.iter() if hp.local(e.tag) == "script"
                   and "mode=display" in (e.get("type") or "")]:
        tex = script.text or ""
        if tags == "none" and not LABELED.search(tex):
            continue
        edits, keys, shown = [], [], []
        found = TAGGABLE.search(tex)
        rows = latexsource.display_rows(tex, found.start()) if found else None
        if found and rows:
            env, starred, row_spans, stop = rows
            if not starred:
                # Numbered by \tag from here on, starred, so LaTeX's
                # own count never runs.
                ends = list(re.finditer(r"\\end\s*\{%s\}" % env, tex[:stop]))
                edits.append((found.start(), found.end(), "\\begin{%s*}" % env))
                if ends:
                    edits.append((ends[-1].start(), ends[-1].end(), "\\end{%s*}" % env))
            for start, end in row_spans:
                _row(tex, start, end, starred or tags == "none", auto, edits, keys,
                     labels, shown)
        elif found:
            tally.notes.append((name, tally.prefix + "-unnumbered",
                                "a formula's %s environment isn't read; it has "
                                "no number" % found.group(1)))
        else:
            _row(tex, 0, len(tex), tags != "all", auto, edits, keys, labels, shown)
        tex = STRIP.sub("", _edited(tex, edits))
        if not keys and not any(s for s in shown):
            script.text = tex
            continue
        tally.count("numbered-formulas")
        parent = parent_of.get(script)
        if parent is not None:
            changes.setdefault(parent, {})[script] = _equation(content, tex, keys, shown)
    for parent, changed in changes.items():
        hp.lay_out(parent, changed)
    return labels


def _edited(tex, edits):
    """tex with each (start, stop, new) in edits made, in one pass, so a
    formula of thousands of rows costs no more than its length. They don't
    overlap but where a stranger's formula is malformed (an \\end inside a
    label's name); there one that starts inside another is passed over."""
    out, at = [], 0
    for start, stop, new in sorted(edits):
        if start < at:
            continue
        out.append(tex[at:start])
        out.append(new)
        at = stop
    out.append(tex[at:])
    return "".join(out)


def _row(tex, start, stop, unnumbered, auto, edits, keys, labels, shown):
    """One row's number, as its \\tag gives it, or none where it's
    unnumbered or says \\nonumber or \\notag, or the next count."""
    commands = latexsource.row_commands(tex, start, stop)
    names = [c[0] for c in commands]
    tag = next((c for c in commands if c[0].startswith("tag")), None)
    if tag:
        number = tag[1]
        shown.append(number if tag[0] == "tag*" else "(%s)" % number)
    elif unnumbered or "nonumber" in names or "notag" in names:
        number = None
        shown.append(None)
    else:
        number = auto()
        shown.append("(%s)" % number)
        edits.append((stop, stop, " \\tag{%s}" % number))
    for command, argument, cstart, cstop in commands:
        if command == "label":
            labels[argument] = number or ""
            keys.append(argument)
            edits.append((cstart, cstop, ""))
    return number


def references(name, content, labels, tally):
    """\\ref{key} and \\eqref{key} written in the text, which MathJax
    resolves on the page (processRefs), as links to the formula: its
    number, and for \\eqref the number in parentheses. One to a label
    the page doesn't number is left as it was, and reported."""
    def make(m):
        key = m.group(2)
        number = labels.get(key)
        if not number:
            tally.notes.append((name, tally.prefix + "-reference",
                                f"{m.group(0)}: no numbered formula on the page "
                                "has this label; left as it was"))
            return None
        link = content.makeelement("a", {"href": "#" + anchor(key)})
        link.text = "(%s)" % number if m.group(1) else number
        tally.count("references")
        return link
    replace_in_text(content, REF, make)


def text_percent(tex):
    """A % inside \\text{...} escaped: \\%. MathJax reads the argument
    with its braces counted before anything else, so the % hides neither
    the brace that closes it nor what follows (a \\nonumber after it still
    counts), and then leaves the % and the rest of the argument out of
    what it shows (4.1.3: \\text{yield (%)} shows "yield ("). LaTeX and
    texmath take it as a comment to the end of the line, the closing brace
    and all, and the import refuses the formula. Escaped, it shows the %
    the author wrote. On Instrumental Analysis, \\text{confidence interval
    (%)} \\nonumber was numbered for want of it."""
    out, at, closes = [], 0, None
    for m in TEXT_MODE.finditer(tex):
        if m.start() < at:
            continue
        if closes is None:
            closes = brace_closes(tex)
        close = closes.get(m.end() - 1, -1)
        if close < 0:
            continue
        inner = re.sub(r"(?<!\\)%", r"\\%", tex[m.end():close - 1])
        out.append(tex[at:m.end()] + inner + "}")
        at = close
    out.append(tex[at:])
    return "".join(out)


def brace_closes(tex):
    """{i: j} for each { at i whose group closes, j just past its }, as
    latexsource.matching_brace(tex, i) gives it, for the whole text in
    one pass: a character a backslash escapes passed over with it."""
    closes, opened, i, n = {}, [], 0, len(tex)
    while i < n:
        c = tex[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            opened.append(i)
        elif c == "}" and opened:
            closes[opened.pop()] = i + 1
        i += 1
    return closes


def anchor(key):
    """A label's anchor: MathJax's mjx-eqn:key, as an id that needs no
    escaping in a link."""
    return "eq-" + "-".join(key.replace("{}", "").split())


def _equation(content, tex, keys, shown):
    """A numbered display formula as a LaTeX book's is read: a span of
    class equation holding its labels' anchors, the formula, and its
    numbers, a row's under the row before's."""
    span = content.makeelement("span", {"class": "equation"})
    for key in keys:
        span.append(content.makeelement("span", {"id": anchor(key)}))
    math = content.makeelement("math", {"display": "block"})
    semantics = content.makeelement("semantics", {})
    annotation = content.makeelement("annotation", {"encoding": "application/x-tex"})
    annotation.text = tex
    semantics.append(annotation)
    math.append(semantics)
    span.append(math)
    while shown and shown[-1] is None:
        shown.pop()
    if shown:
        number = content.makeelement("span", {"class": "equation-number"})
        last = None
        for index, text in enumerate(shown):
            if index:
                last = content.makeelement("br", {})
                number.append(last)
            if text:
                if last is None:
                    number.text = (number.text or "") + text
                else:
                    last.tail = (last.tail or "") + text
        span.append(number)
    return span


def replace_in_text(root, pattern, make):
    """Each match of pattern in the text under root (outside code and
    scripts) replaced by the element make returns, or left when it
    returns None."""
    skip = sitesource.NO_MATH_IN

    def split(text):
        parts, last = [], 0
        for m in pattern.finditer(text):
            new = make(m)
            if new is None:
                continue
            parts.append((text[last:m.start()], new))
            last = m.end()
        return parts, text[last:]

    def walk(element):
        if hp.local(element.tag) in skip:
            return
        for child in list(element):
            walk(child)
        children = []
        if element.text:
            parts, rest = split(element.text)
            if parts:
                element.text = parts[0][0]
                for index, (before, new) in enumerate(parts):
                    if index:
                        children[-1].tail = before
                    children.append(new)
                children[-1].tail = rest
        for child in list(element):
            children.append(child)
            if child.tail:
                parts, rest = split(child.tail)
                if parts:
                    child.tail = parts[0][0]
                    for index, (before, new) in enumerate(parts):
                        if index:
                            children[-1].tail = before
                        children.append(new)
                    children[-1].tail = rest
        if children:
            element[:] = children
    walk(root)

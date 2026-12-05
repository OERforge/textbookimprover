"""How far a run trusts a book's LaTeX: the check each level makes.

A PDF's build runs whatever LaTeX the book supplies, and LuaLaTeX's Lua
can open files, so what may run is a level (--trust-latex):

- no: TeX never runs. Of a page, a formula is held as at onlymath, since
  the HTML, EPUB, and Word targets that still build make it MathML or an
  equation, which runs nothing; which targets are refused is the run's.
- onlymath: every formula held to what math uses
  (importpages.formula_problem, lib/math-commands.txt), a raw piece that
  is one bare display-math environment among the formulas, and any other
  raw LaTeX refused.
- onlysafe: onlymath, and raw LaTeX taken where every command and
  environment in it is on the layout list (lib/latex-layout-commands.txt)
  in the form the list gives, and the rest of it words alone.
- yes: the book's LaTeX runs. Nothing is refused here, but for a page an
  import keeps (denylist=True), whose raw LaTeX is held to what
  importpages.raw_latex_problem refuses, and whose formulas still to
  formula_problem, as --keep-raw-latex held them, since no later build
  checks the project's own pages that way.

Every route that takes a book's LaTeX asks one function, refused(), so
the import, a merge, a build's scan, and an unpacked archive's report
can't hold the same page to different rules:

    for refusal in latextrust.refused(document, "onlysafe"):
        print(f"the page {stem}: {refusal.what}: {refusal.why}")

A list of what's refused can't be complete, since TeX names a command
in more ways than any list holds (TeX's ^^ notation, \\csname, a heading
written to a file and read back); a list of what's allowed can be held
to forms that stay inert, so the levels below yes are allow-lists.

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
import os
import re

import importpages
import projectpaths

LEVELS = ("no", "onlymath", "onlysafe", "yes")
# The formats Pandoc's LaTeX and Beamer writers write as they are.
RAW_FORMATS = ("latex", "tex", "beamer")
# A raw piece that is one of these environments whole is a formula:
# Pandoc 3.14's HTML writer makes it MathML (isMathEnvironment in
# Writers/HTML.hs), and LaTeX sets it as math. CD and prooftree aren't
# among importpages.MATH_ENVIRONMENTS, so one is read as a formula and
# refused as one.
DISPLAY_MATH = frozenset((
    "align", "align*", "alignat", "alignat*", "aligned", "alignedat", "array", "Bmatrix",
    "bmatrix", "cases", "CD", "eqnarray", "eqnarray*", "equation", "equation*", "gather",
    "gather*", "gathered", "matrix", "multline", "multline*", "pmatrix", "prooftree",
    "smallmatrix", "split", "subarray", "Vmatrix", "vmatrix"))
BARE_MATH = re.compile(r"\\begin\{([^{}]*)\}.*\\end\{\1\}", re.S)
# A control word as LuaTeX reads one (its letters are Unicode's), or a
# control symbol, a backslash and one other character.
CONTROL_WORD = re.compile(r"\\([^\W\d_]+)")
# What a control symbol may be in words alone: one of TeX's special
# characters, escaped to print as itself.
ESCAPES = frozenset("&%$#_{}")
# TeX's special characters, each of which changes how TeX reads what
# follows: a command, a group, math, an alignment, a parameter, a
# superscript or subscript, a comment, a tie.
SPECIAL = frozenset("\\{}$&#^_%~")
# An argument in braces after a command, at most one line's end before
# it, as TeX takes it, holding no brace of its own.
ARGUMENT = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?\{([^{}]*)\}")
# An argument after \end, which takes none: the economics draft's typo,
# \end{hangparas}{1em}{1}, printed "1em1".
AFTER_END = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?\{")
ENVIRONMENT = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?\{([^{}\\]*)\}")
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
# Lengths in inches: the units as TeX defines them, and, for a unit that
# depends on the font or the page, TextbookImprover's own PDF at its
# largest (12pt type, 14.5pt lines, a 6.5in line, a 9in page).
UNITS = {"pt": 1 / 72.27, "bp": 1 / 72, "pc": 12 / 72.27, "mm": 1 / 25.4, "cm": 1 / 2.54,
         "in": 1.0, "em": 12 / 72.27, "ex": 6 / 72.27}
DIMENS = {"baselineskip": 14.5 / 72.27, "linewidth": 6.5, "textwidth": 6.5, "textheight": 9.0}
LENGTH = re.compile(r"\s*(" + NUMBER + r")\s*(?:(" + "|".join(UNITS) + r")|\\("
                    + "|".join(DIMENS) + r"))\s*")
# The most a length may move text, either way: no further than this, so
# a page's text can't be put off its page or over other text.
MOST_INCHES = 1.0
WHOLE = re.compile(r"\s*([+-]?\d{1,3})\s*")
COUNTERS = ("enumi", "enumii", "enumiii", "enumiv")
LIST_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "latex-layout-commands.txt")
LIST_LINE = re.compile(r"\\(?:begin\{([A-Za-z]+\*?)\}|([A-Za-z]+\*?))((?:\{[a-z]+\})*)"
                       r"((?:[ \t]+\S+)*)")
_LIST = []

Entry = collections.namedtuple("Entry", "name environment forms alone package")
Refusal = collections.namedtuple("Refusal", "what text why")


def _length(value):
    m = LENGTH.fullmatch(value)
    if not m:
        return False
    inches = abs(float(m.group(1))) * (UNITS[m.group(2)] if m.group(2) else DIMENS[m.group(3)])
    return inches <= MOST_INCHES


def _whole(low, high):
    def check(value):
        m = WHOLE.fullmatch(value)
        return bool(m) and low <= int(m.group(1)) <= high
    return check


# Each argument form the list names: what it accepts, and how it's said.
FORMS = {
    "length": (_length, "a length of at most an inch, as 1em, 10mm, or 0.5\\baselineskip"),
    "lines": (_whole(0, 99), "a whole number from 0 to 99"),
    "count": (_whole(-999, 999), "a whole number from -999 to 999"),
    "counter": (lambda v: v.strip() in COUNTERS,
                "a list's counter (" + ", ".join(COUNTERS) + ")"),
}


def layout_list():
    """The layout list, from lib/latex-layout-commands.txt, read once:
    {name: Entry}, an environment's name as \\begin{name} names it."""
    if not _LIST:
        entries = {}
        with open(LIST_FILE, encoding="utf-8") as fh:
            for number, line in enumerate(fh, 1):
                line = line.rstrip("\n")
                if not line.strip() or line.startswith("#"):
                    continue
                m = LIST_LINE.fullmatch(line)
                forms = re.findall(r"\{([a-z]+)\}", m.group(3)) if m else []
                words = m.group(4).split() if m else []
                if not m or any(f not in FORMS for f in forms) \
                        or any(w != "alone" and not re.fullmatch(r"package=[a-z]+", w)
                               for w in words):
                    raise ValueError(f"{LIST_FILE}, line {number}: not an entry: {line}")
                name = m.group(1) or m.group(2)
                package = next((w.split("=", 1)[1] for w in words if w.startswith("package=")),
                               None)
                entries[name] = Entry(name, bool(m.group(1)), tuple(forms), "alone" in words,
                                      package)
        _LIST.append(entries)
    return _LIST[0]


def bare_math(text):
    """Whether a raw piece is one of Pandoc's display-math environments,
    whole: \\begin{E} at its start and \\end{E} at its end."""
    m = BARE_MATH.fullmatch(text.strip())
    return bool(m) and m.group(1) in DISPLAY_MATH


def _arguments(entry, text, at):
    """(where the entry's arguments end, why they're refused or None)."""
    for number, form in enumerate(entry.forms):
        m = ARGUMENT.match(text, at)
        accepts, said = FORMS[form]
        if not m or not accepts(m.group(1)):
            if len(entry.forms) == 1:
                return at, f"\\{_named(entry)} takes, in braces, {said}"
            return at, (f"\\{_named(entry)}'s {('first', 'second', 'third')[number]} "
                        f"argument is, in braces, {said}")
        at = m.end()
    return at, None


def _named(entry):
    return ("begin{" + entry.name + "}") if entry.environment else entry.name


def layout_problem(text, opened, used=None):
    """Why a raw piece isn't layout the list allows, or None. opened is the
    page's environments begun and not yet ended, in order, which a piece
    may leave open for a later one to end, the page's Markdown between
    them; used, a set, is given each entry the piece uses."""
    entries = layout_list()
    if importpages.CARETS in text:
        return "it writes a character as ^^ and its code, which can spell any command"
    unread = importpages.UNREAD.search(text)
    if unread:
        return (f"it holds a character TeX ignores or refuses (U+{ord(unread.group()):04X}), "
                "which can hide what it reads")
    depth, at = 0, 0
    while at < len(text):
        character = text[at]
        if character == "\\":
            word = CONTROL_WORD.match(text, at)
            if not word:
                symbol = text[at + 1:at + 2]
                if symbol in ESCAPES:
                    at += 2
                    continue
                return ("it holds \\" + projectpaths.shown(symbol)
                        + ", which isn't on the layout list")
            name, at = word.group(1), word.end()
            if name in ("begin", "end"):
                named = ENVIRONMENT.match(text, at)
                if not named:
                    return (f"its \\{name} isn't followed by an environment's name in braces, "
                            "so what it runs can't be told")
                environment, at = named.group(1).strip(), named.end()
                entry = entries.get(environment)
                if not entry or not entry.environment:
                    return (f"it {name}s an environment, " + projectpaths.shown(environment)
                            + ", that isn't on the layout list")
                if name == "end":
                    if not opened or opened[-1] != environment:
                        return ("it ends an environment, " + projectpaths.shown(environment)
                                + ", the page didn't begin")
                    if AFTER_END.match(text, at):
                        return (f"\\end{{{environment}}} takes no argument, and LaTeX would "
                                "print what follows it")
                    opened.pop()
                    continue
                at, why = _arguments(entry, text, at)
                if why:
                    return why
                opened.append(environment)
            else:
                entry = entries.get(name + "*") if text.startswith("*", at) else None
                if entry:
                    at += 1
                else:
                    entry = entries.get(name)
                if not entry or entry.environment:
                    return ("it holds \\" + projectpaths.shown(name)
                            + ", which isn't on the layout list")
                # A star before a command's argument makes its starred form.
                if entry.forms and text.startswith("*", at):
                    return ("it holds \\" + projectpaths.shown(name)
                            + "*, which isn't on the layout list")
                if entry.alone and text.strip() != "\\" + entry.name:
                    return f"\\{entry.name} stands alone in its raw block, as the PDF reads it"
                at, why = _arguments(entry, text, at)
                if why:
                    return why
            if used is not None:
                used.add(entry.name)
            continue
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth < 0:
                return "its braces don't balance, so LaTeX could read what's around it as part of it"
        elif character in SPECIAL:
            return ("it holds " + projectpaths.shown(character)
                    + ", which LaTeX reads as more than a character")
        at += 1
    if depth:
        return "its braces don't balance, so LaTeX could read what's around it as part of it"
    return None


def _pieces(node, found, meta=False):
    """[(kind, text, in_meta)] of a document's formulas and raw LaTeX, in
    order: kind "formula" or "raw"."""
    if isinstance(node, dict):
        kind = node.get("t")
        content = node.get("c")
        if kind == "Math" and isinstance(content, list) and len(content) == 2:
            found.append(("formula", str(content[1]), meta))
            return found
        if kind in ("RawBlock", "RawInline") and isinstance(content, list) and len(content) == 2:
            if str(content[0]).lower() in RAW_FORMATS:
                found.append(("raw", str(content[1]), meta))
            return found
        for value in node.values():
            if isinstance(value, (dict, list)):
                _pieces(value, found, meta)
    elif isinstance(node, list):
        for value in node:
            _pieces(value, found, meta)
    return found


def pieces(document):
    """[(kind, text, in_meta)] of a Pandoc document's formulas and raw
    LaTeX, its blocks' in order, then its metadata's (header-includes,
    a title's formula)."""
    found = _pieces(document.get("blocks"), [])
    return _pieces(document.get("meta"), found, meta=True)


def refused(document, level, denylist=False, used=None):
    """[Refusal(what, text, why)] for what level refuses of a Pandoc
    document's JSON (a page, or the PDF's metadata file), each with what
    it is ("a formula", "raw LaTeX", "raw LaTeX in the front matter", "an
    environment"), its text, and why. denylist: an import's page at yes,
    its raw LaTeX held to importpages.raw_latex_problem. used, a set, is
    given each layout list entry the document uses, for the packages
    they need (packages())."""
    if level not in LEVELS:
        raise ValueError(f"not a level: {level}")
    found = []
    if level == "yes" and not denylist:
        return found
    opened = []
    for kind, text, meta in pieces(document):
        if kind == "formula":
            why = importpages.formula_problem(text)
            if why:
                found.append(Refusal("a formula", text, why))
            continue
        if level == "yes":
            if importpages.raw_latex_problem(text):
                found.append(Refusal("raw LaTeX", text, "it reads a file or builds a command, "
                                     "which the import doesn't take"))
            continue
        if bare_math(text) and not meta:
            why = importpages.formula_problem(text.strip())
            if why:
                found.append(Refusal("a formula", text, why))
            continue
        if meta:
            found.append(Refusal("raw LaTeX in the front matter", text,
                                 f"--trust-latex {level} takes no LaTeX in the front matter"))
            continue
        if level != "onlysafe":
            found.append(Refusal("raw LaTeX", text, f"--trust-latex {level} takes no raw LaTeX "
                                 "but a formula's environment"))
            continue
        why = layout_problem(text, opened, used)
        if why:
            found.append(Refusal("raw LaTeX", text, why))
    for environment in reversed(opened):
        found.append(Refusal("an environment", "\\begin{" + environment + "}",
                             "the page begins it and doesn't end it, so LaTeX would read "
                             "what follows the page as part of it"))
    return found


def packages(used):
    """The packages the layout list's entries in used need, which the run
    loads from TeX's tree, never the book's."""
    entries = layout_list()
    return sorted({entries[name].package for name in used
                   if name in entries and entries[name].package})

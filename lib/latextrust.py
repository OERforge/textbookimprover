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
  in the form the list gives, and the rest of it words alone: a running
  head's words, the contents' depth in one form, an index entry held to
  a grammar that stays inert once an index is built; and a page file,
  the file pdf.metadata names, whose every field is on the page list,
  each value of its field's form (page_refused).
- yes: the book's LaTeX runs. Nothing is refused here, but for a page
  import-pages.py takes at yes (denylist=True): its raw LaTeX is held to
  what importpages.raw_latex_problem refuses (TeX's ^^ notation, a
  character TeX ignores or refuses, a command that reads a file, runs
  Lua, or builds a command's name, as \\csname does, and an environment
  that reads, runs, or writes, or has no plain name), and
  its formulas still to formula_problem, since once imported the pages
  are the project's own, and no later build checks them that way.

A picture written as raw LaTeX in one of the forms lib/rawfigure.py reads
is read as that picture when a page is read, at every level, so it's
taken at each; any other \\includegraphics is refused below yes.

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
import posixpath
import re
import subprocess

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
# What may come before a command's argument in braces: at most one
# line's end, as TeX takes it.
BEFORE_ARGUMENT = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?\{")
# An argument after \end, which takes none: the economics draft's typo,
# \end{hangparas}{1em}{1}, printed "1em1".
AFTER_END = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?\{")
ENVIRONMENT = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?\{([^{}\\]*)\}")
# A number in the digits 0 to 9, and the spaces around it TeX's own: Python's
# \d and \s take any script's digits and spaces, where LaTeX reads 0 to 9
# alone ("Missing number") and takes U+2003 for a character, not a space.
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
TEX_SPACE = r"[ \t\r\n]*"
TEX_SPACES = " \t\r\n"
# Lengths in inches: the units as TeX defines them, and, for a unit that
# depends on the font or the page, TextbookImprover's own PDF at its
# largest (12pt type, 14.5pt lines, a 6.5in line, a 9in page).
UNITS = {"pt": 1 / 72.27, "bp": 1 / 72, "pc": 12 / 72.27, "mm": 1 / 25.4, "cm": 1 / 2.54,
         "in": 1.0, "em": 12 / 72.27, "ex": 6 / 72.27}
DIMENS = {"baselineskip": 14.5 / 72.27, "linewidth": 6.5, "textwidth": 6.5, "textheight": 9.0}
LENGTH = re.compile(TEX_SPACE + r"(" + NUMBER + r")" + TEX_SPACE + r"(?:(" + "|".join(UNITS)
                    + r")|\\(" + "|".join(DIMENS) + r"))" + TEX_SPACE)
# The most one length may move text, either way. Lengths aren't summed:
# books close a figure's gap with \vspace{-5mm} a dozen times a chapter,
# and several lengths together can move text over other text, as the
# book's own layout, never off a page LaTeX breaks or out of its sandbox.
MOST_INCHES = 1.0
WHOLE = re.compile(TEX_SPACE + r"([+-]?[0-9]{1,3})" + TEX_SPACE)
COUNTERS = ("enumi", "enumii", "enumiii", "enumiv")
# The one form of \addtocontents taken, the books' own: how deep the
# contents go, from -1 (parts alone) to 5 (subparagraphs).
CONTENTS_DEPTH = re.compile(TEX_SPACE.join(("", r"\\protect", r"\\setcounter", r"\{tocdepth\}",
                                            r"\{", r"(-?[0-9])", r"\}", "")))
# What an index entry's key, text, or a see's target may wrap words in.
INDEX_STYLES = re.compile(r"\\(texttt|textit|textbf|emph)(?![^\W\d_])")
# What may follow an index entry's |, makeindex's encapsulator, made a
# command when an index is built: only these, never a word of the book's.
INDEX_PAGE_STYLES = ("(", ")", "textbf", "textit", "emph")
INDEX_SEE = ("see", "seealso")
# The characters makeindex reads in an entry, each taken as itself after
# its quote, ".
INDEX_ACTUAL = "!@|\""
LIST_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "latex-layout-commands.txt")
LIST_LINE = re.compile(r"\\(?:begin\{([A-Za-z]+\*?)\}|([A-Za-z]+\*?))((?:\{[a-z]+\})*)"
                       r"((?:[ \t]+\S+)*)")
_LIST = []

Entry = collections.namedtuple("Entry", "name environment forms alone package")
Refusal = collections.namedtuple("Refusal", "what text why")


def _braced(text, at):
    """(an argument in braces at text[at:], after at most one line's end,
    its braces balanced; where it ends), or None. An escaped brace (\\{,
    \\}) is a character, as TeX reads it."""
    m = BEFORE_ARGUMENT.match(text, at)
    if not m:
        return None
    depth, i = 1, m.end()
    while i < len(text):
        character = text[i]
        if character == "\\":
            i += 2
            continue
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if not depth:
                return text[m.end():i], i + 1
        i += 1
    return None


def _words(value):
    """Whether value is words alone: no character TeX reads as more than
    a character, but TeX's escapes (\\& \\% \\$ \\# \\_ \\{ \\}), each
    whole, and braces, balanced; and no character TeX ignores or refuses.
    Nothing in it can become a command, typeset now or written to a file
    and read back."""
    if importpages.CARETS in value or importpages.UNREAD.search(value):
        return False
    depth, at = 0, 0
    while at < len(value):
        character = value[at]
        if character == "\\":
            if value[at + 1:at + 2] not in ESCAPES:
                return False
            at += 2
            continue
        if character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth < 0:
                return False
        elif character in SPECIAL:
            return False
        at += 1
    return not depth


def _index_text(part):
    """Whether part of an index entry (a key, the text shown, a see's
    target) is words alone, words wrapped in \\texttt, \\textit, \\textbf,
    or \\emph, or a formula $...$ held to what math uses; each run of
    words between them words alone by itself."""
    if not part:
        return False
    runs, run, at = [], "", 0
    while at < len(part):
        if part[at] == "\\" and part[at + 1:at + 2] in ESCAPES:
            run, at = run + part[at:at + 2], at + 2
            continue
        style = INDEX_STYLES.match(part, at)
        if style or part[at] == "$":
            runs.append(run)
            run = ""
            if style:
                braced = _braced(part, style.end())
                if not braced or not _words(braced[0]):
                    return False
                at = braced[1]
            else:
                end = part.find("$", at + 1)
                if end <= at + 1 or importpages.formula_problem(part[at + 1:end]):
                    return False
                at = end + 1
            continue
        run, at = run + part[at], at + 1
    runs.append(run)
    return all(_words(r) for r in runs)


def _split(characters, mark):
    """characters, [(character, quoted)], split where mark stands
    unquoted."""
    parts = [[]]
    for character, quoted in characters:
        if character == mark and not quoted:
            parts.append([])
        else:
            parts[-1].append((character, quoted))
    return parts


def _index_entry(value):
    """Whether value is an index entry held to the grammar that stays
    inert when an index is built: up to three levels joined by !, each a
    sort key with an optional @ and the text shown, and at most one |
    with one of see{...}, seealso{...}, (, ), textbf, textit, and emph;
    no \\{ or \\}; makeindex's " quoting one of !, @, |, and " alone."""
    # LaTeX reads an entry with a backslash a character like any other, so
    # \{ and \} count as braces there, and an entry holding more of one
    # than of the other would take in text this check didn't read.
    if "\\{" in value or "\\}" in value:
        return False
    characters, at = [], 0
    while at < len(value):
        if value[at] == '"':
            if not value[at + 1:at + 2] or value[at + 1] not in INDEX_ACTUAL:
                return False
            characters.append((value[at + 1], True))
            at += 2
            continue
        characters.append((value[at], False))
        at += 1
    halves = _split(characters, "|")
    if len(halves) > 2:
        return False
    if len(halves) == 2:
        encap = "".join(c for c, _ in halves[1])
        if encap not in INDEX_PAGE_STYLES:
            see = re.match(r"(seealso|see)(?=[ \t]*\{)", encap)
            braced = _braced(encap, see.end()) if see else None
            if not braced or braced[1] != len(encap) or not _index_text(braced[0]):
                return False
    levels = _split(halves[0], "!")
    if len(levels) > 3:
        return False
    for level in levels:
        parts = _split(level, "@")
        if len(parts) > 2 or not all(_index_text("".join(c for c, _ in p)) for p in parts):
            return False
    return True


def _contents_depth(value):
    m = CONTENTS_DEPTH.fullmatch(value)
    return bool(m) and -1 <= int(m.group(1)) <= 5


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
    "counter": (lambda v: v.strip(TEX_SPACES) in COUNTERS,
                "a list's counter (" + ", ".join(COUNTERS) + ")"),
    "words": (_words, "words alone: no command but TeX's escapes (\\& \\% \\$ \\# \\_ \\{ "
              "\\}), no other of TeX's special characters, and braces balanced"),
    "toc": (lambda v: v.strip(TEX_SPACES) == "toc", "toc, the contents"),
    "tocdepth": (_contents_depth, "\\protect\\setcounter{tocdepth}{N}, N from -1 to 5"),
    "entry": (_index_entry, "an index entry: up to three levels joined by !, each a key "
              "with an optional @ and the text shown, and at most one | with see{...}, "
              "seealso{...}, (, ), textbf, textit, or emph; each key, text, or see's "
              "target words alone, words in \\texttt, \\textit, \\textbf, or \\emph, or a "
              "formula; no \\{ or \\}; and \" quoting only !, @, |, or \""),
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
        braced = _braced(text, at)
        accepts, said = FORMS[form]
        if not braced or not accepts(braced[0]):
            if len(entry.forms) == 1:
                return at, f"\\{_named(entry)} takes, in braces, {said}"
            return at, (f"\\{_named(entry)}'s {('first', 'second', 'third')[number]} "
                        f"argument is, in braces, {said}")
        at = braced[1]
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
                environment, at = named.group(1).strip(TEX_SPACES), named.end()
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
    they need (packages()). A raw piece that is a picture's whole form
    (lib/rawfigure.py) is taken at every level, since it's read as the
    picture it stands for, and no LaTeX of it reaches LaTeX."""
    import rawfigure
    if level not in LEVELS:
        raise ValueError(f"not a level: {level}")
    found = []
    if level == "yes" and not denylist:
        return found
    opened = []
    figures = collections.Counter(text for text, _ in rawfigure.pieces(document))
    for kind, text, meta in pieces(document):
        if kind == "formula":
            why = importpages.formula_problem(text)
            if why:
                found.append(Refusal("a formula", text, why))
            continue
        if not meta and figures[text]:
            figures[text] -= 1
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
        if why and rawfigure.INCLUDE.search(text):
            why = ("it holds \\includegraphics in a form a picture isn't read from: alone in "
                   "its block, in center, or in a figure, as lib/rawfigure.py gives them")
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


# -- the build ---------------------------------------------------------------

# A run's level, as convert.py and the builders take it.
OPTION = "--trust-latex"
HELP = ("how far LaTeX the book supplies is trusted: no, TeX never runs (a PDF, a deck's "
        "PDF, a LaTeX book, and a latex target are refused); onlymath, every formula held "
        "to what math uses and other LaTeX refused; onlysafe, onlymath and the raw LaTeX "
        "the layout list takes (lib/latex-layout-commands.txt); yes, the book's LaTeX runs "
        "(the default). Below yes, LaTeX runs without shell escape, never in or from the "
        "book's folders, and a pdf.template, front matter's LaTeX, and a LaTeX book are "
        "refused, and so is a pdf.metadata file, but for one at onlysafe whose every "
        "field is on the page list (docs/configuration.md)")

# Every LaTeX run below yes: TeX Live's default lets LaTeX run the
# programs shell_escape_commands lists (shell_escape = p), each of which
# is a program reading a file, and a book's LaTeX can name one.
NO_SHELL_ESCAPE = "-no-shell-escape"


def add_option(parser, help=HELP):
    """--trust-latex, as convert.py and build-pdf.py take it (by default
    yes, onlysafe for an archive), and the import and the merge
    (onlysafe, with help of their own). Its default is None, so that one
    given can be told from one a preset sets (lib/presets.py), which then
    gives it its value."""
    parser.add_argument(OPTION, choices=LEVELS, default=None, metavar="LEVEL", help=help)


def engine_options(level):
    """What a LaTeX run at level is started with, ahead of its own."""
    return [] if level == "yes" else [NO_SHELL_ESCAPE]


# A path a package is loaded by: one a file name reads as it's written,
# with nothing TeX reads as a command, a group, or a space.
PLAIN_PATH = re.compile(r"[A-Za-z0-9/._+-]+")


def package_paths(used):
    """{package: its .sty's path in TeX's tree, without .sty} for the
    packages the layout list's entries in used need (packages()): found
    by kpsewhich from an empty folder, with no TEXINPUTS but TeX's own,
    and held to TeX's trees (texreads.tex_trees). Raises ValueError where
    one isn't there, or its path isn't one LaTeX takes as it's written."""
    import shutil
    import subprocess
    import texreads
    wanted = packages(used)
    if not wanted:
        return {}
    env = {name: value for name, value in os.environ.items()
           if name not in ("TEXINPUTS", "TEXMFHOME", "TEXMFLOCAL")}
    trees = [os.path.realpath(t) for t in texreads.tex_trees() or []]
    found = {}
    with projectpaths.TemporaryDirectory(prefix="ti-kpse-") as empty:
        for package in wanted:
            try:
                done = subprocess.run(["kpsewhich", package + ".sty"], cwd=empty, env=env,
                                      capture_output=True, text=True, timeout=60,
                                      stdin=subprocess.DEVNULL)
                path = done.stdout.strip() if done.returncode == 0 else ""
            except (OSError, subprocess.SubprocessError):
                path = "" if shutil.which("kpsewhich") else None
            if path is None:
                raise ValueError(f"kpsewhich, which finds the {package} package in TeX's tree, "
                                 "isn't installed")
            real = os.path.realpath(path) if path else ""
            if not real or not any(real.startswith(t.rstrip(os.sep) + os.sep) for t in trees):
                raise ValueError(f"the {package} package isn't in TeX's tree (tlmgr install "
                                 f"{package}; see docs/installation.md)")
            if not PLAIN_PATH.fullmatch(real) or not real.endswith(".sty"):
                raise ValueError(f"the {package} package's path in TeX's tree, {real}, holds a "
                                 "character LaTeX doesn't take in a package's name as written")
            found[package] = real[:-len(".sty")]
    return found


def package_latex(paths):
    """The LaTeX that loads each package of package_paths() by its path in
    TeX's tree, for the preamble. LaTeX warns that a package loaded by a
    path provides a name of its own (\\ProvidesPackage); that warning
    alone, a line given no line number, is passed over while it loads."""
    if not paths:
        return ""
    return ("\\makeatletter\n\\let\\oer@trust@warning\\@latex@warning@no@line\n"
            "\\def\\@latex@warning@no@line#1{}\n"
            + "".join(f"\\usepackage{{{paths[p]}}}\n" for p in sorted(paths))
            + "\\let\\@latex@warning@no@line\\oer@trust@warning\n\\makeatother\n")


def refusal_lines(refusals, where, most=5):
    """Lines that say what was refused of where (a page, a deck), the
    first `most` of them, each with its text cut to a line."""
    lines = []
    for refusal in refusals[:most]:
        text = " ".join(refusal.text.split())
        if len(text) > 60:
            text = text[:57] + "..."
        lines.append(f"  {where}: {refusal.what}, {text}: {refusal.why}")
    if len(refusals) > most:
        lines.append(f"  {where}: and {len(refusals) - most} more")
    return lines


# -- a PDF's page below yes ---------------------------------------------------

# The page list: the fields a book's page file, the file pdf.metadata
# names, may set at onlysafe, and each value's form. Pandoc reads the
# file's values as Markdown, so \foo{...} in one is raw LaTeX, which the
# template writes into the preamble as it stands, and a face's fields
# the build writes as its file gives them (build-pdf.py's
# raw_face_fields); header-includes is LaTeX outright. So a field is
# taken only where its value is true or false, or words alone, Pandoc's
# Str and Space and nothing else, matched whole by its form, and no form
# holds a backslash, a brace, a bracket, a comma, or a %: nothing in a
# value can become a command or end its option early. The forms take
# what TextbookImprover's default page and its page for WCAG 1.4.8 give,
# and the copies unpack-cnx.py writes. Any other field, documentclass,
# classoption, header-includes, a title, and the rest of Pandoc's
# variables among them, is a book's own LaTeX to build at yes.
# A number in the digits 0 to 9 alone: Python's \d takes any script's,
# which float() reads, and LaTeX doesn't ("Missing number").
PAGE_NUMBER = r"(?:[0-9]{1,6}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})"
PAGE_UNITS = ("pt", "bp", "pc", "mm", "cm", "in")
PAGE_LENGTH = re.compile(r"(" + PAGE_NUMBER + r")(" + "|".join(PAGE_UNITS) + r")")
# The space between paragraphs may be given in the type's own units, as
# the page for WCAG 1.4.8 gives it (1em), each in inches at the largest
# type the list takes, 20pt, an ex taken as half an em.
TYPE_UNITS = {"em": 20 / 72.27, "ex": 10 / 72.27}
PAGE_SPACE = re.compile(r"(" + PAGE_NUMBER + r")(" + "|".join(PAGE_UNITS + tuple(TYPE_UNITS))
                        + r")")
# The most a margin, a space, or the space between paragraphs may be,
# which keeps text on the page: TeX takes far more, and a page with
# none left stops LaTeX.
PAGE_MOST_INCHES = 3.0
PAGE_SIZE = re.compile(r"([0-9]{1,2}(?:\.[0-9]{1,3})?)pt", re.I | re.A)
PAGE_STRETCH = re.compile(r"[0-9](?:\.[0-9]{1,4})?")
PAPER_SIZES = ("letter", "a4", "a5", "b5", "legal", "executive")
# geometry's margins and spaces, each a length.
GEOMETRY_KEYS = ("left", "right", "top", "bottom", "inner", "outer", "margin", "hmargin",
                 "vmargin", "footskip", "headsep", "headheight", "bindingoffset",
                 "marginparwidth", "marginparsep")
GEOMETRY_ITEM = re.compile(r"(" + "|".join(GEOMETRY_KEYS) + r")=(.+)")
# A color by its name, as xcolor knows it or TextbookImprover's own LaTeX
# defines it (oerlink, oerlinkaaa): a name nothing defines stops LaTeX.
PAGE_COLOR = re.compile(r"[A-Za-z][A-Za-z0-9]{0,63}")
# A face by its family, any TeX or the system has: words of letters and
# digits, a space or a hyphen between two, so nothing in it reads as a
# file, a path, or a feature (luaotfload's file: and :+liga, fontspec's
# extension, a Path), and with no options beside it (page_refused).
# luaotfload looks it up in the list of fonts the run's own TeX folders
# hold (sandbox.use_own_tex), never in a folder of the book's. fontspec
# also reads the family's name without its spaces, .fontspec added, as
# TeX where TeX finds one on its input path (traced in the folder LaTeX
# runs in and TeX's trees; its picture folders are on it too), which
# below yes holds nothing of the book's (latexbuild.own_run).
FACE_FAMILY = re.compile(r"[A-Za-z0-9]+(?:[ -][A-Za-z0-9]+)*")
FAMILY_MOST = 100
# The faces TextbookImprover names by their files, as unpack-cnx.py
# writes them (lib/cnx/project.py's FACES), and the options that name
# the files from a face's stem.
FACE_FILES = ("IBMPlexSerif", "IBMPlexSans", "IBMPlexMono", "NotoSans",
              "IBMPlexMath-Regular.otf", "NotoSansMath-Regular.ttf")
FACE_OPTIONS = ("Extension=.otf", "Extension=.ttf", "UprightFont=*-Regular", "BoldFont=*-Bold",
                "ItalicFont=*-Italic", "BoldItalicFont=*-BoldItalic")
PAGE_FLAGS = ("ragged-right", "wcag-aaa", "colorlinks", "underline-links")
# ragged-right, which the build reads itself, takes no and off as false
# too, words to YAML 1.2 (build-pdf.py's meta_truth).
RAGGED_WORDS = ("no", "off")
PAGE_COLORS = ("linkcolor", "urlcolor", "citecolor", "filecolor", "toccolor")
PAGE_FACES = ("mainfont", "sansfont", "monofont", "mathfont")
PAGE_FACE_OPTIONS = tuple(face + "options" for face in PAGE_FACES)
PAGE_FIELDS = (("fontsize", "papersize", "geometry", "linestretch") + PAGE_FLAGS + PAGE_COLORS
               + PAGE_FACES + PAGE_FACE_OPTIONS + ("paragraph-space", "note-spacing"))
PAGE_FORMS = {
    "fontsize": "a size in points from 8 to 20 (12pt, 13.5pt)",
    "papersize": "one of " + ", ".join(PAPER_SIZES[:-1]) + ", and " + PAPER_SIZES[-1],
    "geometry": ("a list of key=length, the key one of geometry's margins and spaces ("
                 + ", ".join(GEOMETRY_KEYS) + ") and the length a number with a unit ("
                 + ", ".join(PAGE_UNITS) + ") of at most 3 inches, or an empty list"),
    "linestretch": "a number from 1 to 3",
    "note-spacing": "a number from 1 to 3",
    "paragraph-space": ("a number with a unit (" + ", ".join(PAGE_UNITS + tuple(TYPE_UNITS))
                        + ") of at most 3 inches, an em counted as at 20 points"),
    "ragged-right": "true or false, or no or off",
    "color": "a color's name, letters and digits, as xcolor or TextbookImprover's own LaTeX "
             "defines it",
    "flag": "true or false",
    "face": ("a family's name, words of letters and digits with a space or a hyphen between "
             "two, or one of TextbookImprover's own faces by its files ("
             + ", ".join(FACE_FILES) + ")"),
    "options": "a list from " + ", ".join(FACE_OPTIONS[:-1]) + ", and " + FACE_OPTIONS[-1],
}


def _page_words(value):
    """A page file's value as words alone, its text: a MetaString's, or a
    MetaInlines' of Str and Space and nothing else; None for any other."""
    if not isinstance(value, dict):
        return None
    if value.get("t") == "MetaString":
        return value.get("c") if isinstance(value.get("c"), str) else None
    if value.get("t") != "MetaInlines" or not isinstance(value.get("c"), list):
        return None
    out = []
    for node in value["c"]:
        if not isinstance(node, dict):
            return None
        if node.get("t") == "Str" and isinstance(node.get("c"), str):
            out.append(node["c"])
        elif node.get("t") == "Space":
            out.append(" ")
        else:
            return None
    return "".join(out)


def _page_items(value):
    """A list's values as words alone (_page_words), one value as a list of
    one, as Pandoc's template writes either; None where any isn't."""
    items = value.get("c") if isinstance(value, dict) and value.get("t") == "MetaList" \
        else [value]
    if not isinstance(items, list):
        return None
    words = [_page_words(item) for item in items]
    return None if any(w is None for w in words) else words


def _length_inches(text, pattern):
    """A length's text, matched whole by pattern, in inches, or None."""
    m = pattern.fullmatch(text or "")
    if not m:
        return None
    return float(m.group(1)) * (UNITS[m.group(2)] if m.group(2) in PAGE_UNITS
                                else TYPE_UNITS[m.group(2)])


def _page_margin(item):
    """Whether a geometry item's words are key=length, the key one of
    GEOMETRY_KEYS and the length no more than PAGE_MOST_INCHES."""
    m = GEOMETRY_ITEM.fullmatch(item)
    inches = _length_inches(m.group(2), PAGE_LENGTH) if m else None
    return inches is not None and inches <= PAGE_MOST_INCHES


def page_form(field, value):
    """The form the page list holds a page file's field to, said, where
    value (Pandoc's metadata) isn't of it; None where it is, or where the
    field isn't on the list (page_refused says so)."""
    words = _page_words(value)
    if field == "fontsize":
        m = PAGE_SIZE.fullmatch(words or "")
        ok = bool(m) and 8 <= float(m.group(1)) <= 20
    elif field == "papersize":
        ok = words in PAPER_SIZES
    elif field == "geometry":
        items = _page_items(value)
        ok = items is not None and all(_page_margin(item) for item in items)
    elif field in ("linestretch", "note-spacing"):
        ok = bool(PAGE_STRETCH.fullmatch(words or "")) and 1 <= float(words) <= 3
    elif field == "paragraph-space":
        inches = _length_inches(words, PAGE_SPACE)
        ok = inches is not None and inches <= PAGE_MOST_INCHES
    elif field in PAGE_FLAGS:
        flag = isinstance(value, dict) and value.get("t") == "MetaBool" \
            and isinstance(value.get("c"), bool)
        ok = flag or (field == "ragged-right" and (words or "").lower() in RAGGED_WORDS)
        return None if ok else PAGE_FORMS.get(field, PAGE_FORMS["flag"])
    elif field in PAGE_COLORS:
        ok = bool(PAGE_COLOR.fullmatch(words or ""))
        return None if ok else PAGE_FORMS["color"]
    elif field in PAGE_FACES:
        ok = words in FACE_FILES or (bool(FACE_FAMILY.fullmatch(words or ""))
                                     and len(words) <= FAMILY_MOST)
        return None if ok else PAGE_FORMS["face"]
    elif field in PAGE_FACE_OPTIONS:
        items = _page_items(value)
        ok = items is not None and all(item in FACE_OPTIONS for item in items)
        return None if ok else PAGE_FORMS["options"]
    else:
        return None
    return None if ok else PAGE_FORMS[field]


def page_refused(meta):
    """[Refusal] for what --trust-latex onlysafe refuses of a page file,
    the file pdf.metadata names, by its metadata as a PDF's build reads it
    (meta, Pandoc's, as build-pdf.py's metadata_of gives it): each field
    not on the page list (PAGE_FIELDS), and each of its fields whose value
    isn't of the field's form (page_form). [] where it takes the file,
    which the build then takes whole."""
    found = []
    if not isinstance(meta, dict):
        return [Refusal("the file", "", "Pandoc's reading of it holds no fields")]
    for field, value in meta.items():
        if field not in PAGE_FIELDS:
            found.append(Refusal(f"the field {field}", meta_shown(value),
                                 "it isn't on the page list of fields --trust-latex onlysafe "
                                 "takes from a pdf.metadata file (the type's size, the paper, "
                                 "the margins, the line spacing, the links' colors, the "
                                 "faces, and TextbookImprover's own fields)"))
            continue
        form = page_form(field, value)
        if form:
            found.append(Refusal(f"the field {field}", meta_shown(value),
                                 f"--trust-latex onlysafe takes it as {form}"))
    # A face's options name its files from its stem, so they're taken
    # beside a face TextbookImprover names by its files: beside a family's
    # name, Extension=.otf made it a file's name, looked for where TeX
    # looks for a face's file, the folder LaTeX runs in first (traced),
    # then TeX's trees.
    for face, options in zip(PAGE_FACES, PAGE_FACE_OPTIONS):
        if face in meta and options in meta and page_form(face, meta[face]) is None \
                and _page_words(meta[face]) not in FACE_FILES \
                and page_form(options, meta[options]) is None and _page_items(meta[options]):
            found.append(Refusal(f"the field {options}", meta_shown(meta[options]),
                                 "--trust-latex onlysafe takes a face's options beside one of "
                                 "TextbookImprover's own faces by its files, which they name, "
                                 f"and not beside a family's name, as {face} gives"))
    return found


def meta_shown(value):
    """A metadata value's text, to say what was refused: its words, raw
    LaTeX, code, and a formula as written, a list's items and a map's
    values with a comma between, true and false as they're written."""
    out, stack = [], [value]
    while stack:
        node = stack.pop()
        if isinstance(node, tuple):
            out.append(node[0])
            continue
        if isinstance(node, list):
            stack.extend(reversed(node))
            continue
        if not isinstance(node, dict):
            continue
        kind, content = node.get("t"), node.get("c")
        if kind in ("Str", "MetaString"):
            out.append(str(content))
        elif kind in ("Space", "SoftBreak", "LineBreak"):
            out.append(" ")
        elif kind == "MetaBool":
            out.append("true" if content else "false")
        elif kind in ("RawInline", "RawBlock", "Code", "CodeBlock", "Math") \
                and isinstance(content, list) and len(content) == 2:
            out.append(str(content[1]))
        elif kind in ("MetaList", "MetaMap"):
            items = list(content.values()) if isinstance(content, dict) else content \
                if isinstance(content, list) else []
            joined = []
            for i, item in enumerate(items):
                joined += [(", ",)] if i else []
                joined.append(item)
            stack.extend(reversed([("[",)] + joined + [("]",)]))
        elif kind in ("Para", "Plain"):
            stack.extend(reversed([content, (" ",)]))
        else:
            stack.append(content)
    return "".join(out).strip()


# -- what a project's files bring ---------------------------------------------

# The extensions of what LaTeX, LuaTeX's Lua, BibTeX, and makeindex look
# for by name, where a book's file of that name is read: kpathsea's
# formats whose paths begin with the folder LaTeX runs in, a part's top
# at a build at yes (a package, a class, a configuration file, a
# driver's .def, a font's .fd and metrics, a Lua module), the files LaTeX
# writes for its job and reads back (.aux, .toc), a LaTeX book's
# sources, and a Pandoc LaTeX template or partial (.latex). A font's own
# file (.otf, .ttf) isn't among them: it's no code, and a book names its
# faces in pdf.metadata, held below.
TEX_NAMED = frozenset((
    ".tex", ".ltx", ".sty", ".cls", ".clo", ".cfg", ".def", ".fd", ".ldf", ".dtx", ".ins",
    ".aux", ".toc", ".lof", ".lot", ".loa", ".out", ".nav", ".snm", ".vrb", ".bbl", ".idx",
    ".ind", ".ist", ".bst", ".bbx", ".cbx", ".lbx", ".dbx", ".lua", ".luc", ".texlua", ".so",
    ".dll", ".dylib", ".tfm", ".vf", ".enc", ".map", ".pfb", ".pfa", ".afm", ".fmt", ".fea",
    ".cmap", ".mkii", ".mkiv", ".mkxl", ".latex"))
# latexmk's own settings, Perl it runs where a run is given --trust-latexmkrc.
LATEXMKRC = ("latexmkrc", ".latexmkrc")
# Settings naming a file of LaTeX or Pandoc's variables of the book's
# own, which a build reads at yes: the PDF's metadata file, its template
# and the partials beside it, and a LaTeX book's macros.
LATEX_SETTINGS = ("pdf.metadata", "pdf.template", "latex.macros")
# The setting whose Markdown a PDF's build writes as LaTeX at the foot of
# every page, its formulas as they come back from its round trip through
# MathML (pagefooter.latex_document): its words, or the file it names.
FOOTER_SETTING = "footer"
# The pages a check reads, as the import reads them (importpages.READERS);
# an AsciiDoc page's formulas are read by asciidoctor, which a check
# doesn't run.
PAGE_READ = tuple(importpages.READERS)
PAGE_UNREAD = (".adoc", ".asciidoc")
# A built part's top is on LaTeX's search path at a build at yes, the
# first folder it looks in for a file it or a package reads by its name,
# and kpathsea's tex format takes any name there: measured on layout with
# TinyTeX's LuaLaTeX (2026-12-08), a default build looked for 275 names
# at src/book/, among them each face's .fontspec (IBMPlexSerif.fontspec),
# which fontspec reads as TeX, luaotfload.conf, which luaotfload reads,
# babel-en.ini, language.dat, and input-mathml.html, which latex-lab reads
# as TeX at the document's start, a page of the book's though it would be.
# A list of extensions can't hold them all, so below yes nothing is taken
# there but a page the check reads and what LaTeX looks for by no name of
# its own: a picture, a medium, or a deck (filekinds.EXPECTED's roles).
TOP_ROLES = ("picture", "medium", "deck")
# The jobs a build's LaTeX runs are given (build-pdf.py's LATEX_JOB, and
# the run that measures a page), whose own files, input.aux and
# input-mathml.html, LaTeX looks for before it has written them; and the
# import's prefix may not be one, since its pages are named with it.
JOB_NAMES = ("input", "measure")
JOB_FILE = re.compile(r"(?:" + "|".join(JOB_NAMES) + r")(?:[.-]|\Z)")
# The style files tagpdf attaches to a tagged PDF, which LaTeX finds by
# name, a part's top first at a build at yes (latex-list-css.html,
# latex-align-css.html; tagpdf.sty's \g__tag_css_prop, which a document
# can add to): a page of such a name there is attached in place of
# LaTeX's copy, as it is, for a processor to put in an HTML page's head.
TAGPDF_CSS = re.compile(r"latex-[a-z0-9-]*css\.html\Z")
# A LaTeX book's sources, by which a part is known to be one.
LATEX_BOOK = (".tex", ".ltx")

Finding = collections.namedtuple("Finding", "path what text why")


def named_problem(path):
    """Why a file at path (from the project's top) is one LaTeX or latexmk
    reads by its name, or None."""
    name = path.rsplit("/", 1)[-1].lower()
    if name in LATEXMKRC:
        return "it's latexmk's settings, Perl a LaTeX book's build runs with --trust-latexmkrc"
    ext = os.path.splitext(name)[1]
    if ext in TEX_NAMED:
        return (f"a file named {ext} is one LaTeX or LuaTeX reads by its name, in place of "
                "TeX's own at a part's top, or as a LaTeX book's source")
    return None


def top_problem(path, files_parts=()):
    """Why a file at path (from the project's top) is one a build at yes
    may have LaTeX read by its name at a part's top, or None: a file
    there named as a job's own (JOB_NAMES), a page among them, and any
    other but a page or of TOP_ROLES' kinds; a Markdown or Word page,
    which LaTeX reads by no name, may be named so. A part of kind files
    (files_parts) isn't built."""
    import filekinds
    parts = path.split("/")
    if len(parts) != 3 or parts[0] != "src" or parts[1] in files_parts:
        return None
    name = parts[2].lower()
    ext = os.path.splitext(name)[1]
    if JOB_FILE.match(name) and ext not in (".md", ".docx"):
        return ("it's named as LaTeX names a build's own files (" + ", ".join(
            f"{j}.aux, {j}-mathml.html" for j in JOB_NAMES) + "), which LaTeX looks for "
            "at a part's top at a build at yes, and latex-lab reads -mathml.html as TeX, "
            "a page or not")
    why = tagpdf_problem(name)
    if why:
        return why
    if ext in PAGE_READ or ext in PAGE_UNREAD \
            or filekinds.EXPECTED.get(ext, ("",))[0] in TOP_ROLES:
        return None
    return ("it's at a part's top, where a build at yes has LaTeX and its packages look for "
            "what they read by name, which no list holds whole (a face's .fontspec, read as "
            "TeX; luaotfload.conf; babel's .ini); only a page, a picture, a medium, or a deck "
            "is taken there, so it belongs in a folder of the part")


def tagpdf_problem(name):
    """Why a file of this name at a built part's top would be attached to
    a tagged PDF in place of LaTeX's own, or None (TAGPDF_CSS)."""
    if TAGPDF_CSS.match(name.lower()):
        return ("it's named as tagpdf names the style files it attaches to a tagged PDF "
                "(latex-list-css.html, latex-align-css.html), which LaTeX finds at a part's "
                "top first at a build at yes and attaches in place of its own, for a "
                "processor to put in an HTML page's head")
    return None


def _built_parts(settings, present):
    """(the parts of kind files, the parts holding a LaTeX book's source,
    {upstream path: part} of each part a run would unpack: its from names
    a file or folder in the project and src/<part>/ holds nothing), as the
    settings and the files present after say."""
    data = settings.get("project.yaml")
    project = data.get("project") if isinstance(data, dict) else None
    blocks = project.get("parts") if isinstance(project, dict) else None
    blocks = blocks if isinstance(blocks, dict) else {}
    files_parts = {str(n) for n, b in blocks.items()
                   if isinstance(b, dict) and b.get("kind") == "files"}
    held, latex = set(), set()
    for path in present:
        parts = path.split("/")
        if len(parts) >= 3 and parts[0] == "src":
            held.add(parts[1])
            if os.path.splitext(path)[1].lower() in LATEX_BOOK:
                latex.add(parts[1])
    unpacked = {}
    for name, block in blocks.items():
        source = block.get("from") if isinstance(block, dict) else None
        if isinstance(source, dict):
            source = source.get("file")
        if isinstance(source, str) and source.strip() and str(name) not in held:
            path = "/".join(p for p in source.replace("\\", "/").split("/") if p not in ("", "."))
            unpacked[path] = str(name)
    return files_parts, latex - files_parts, unpacked


def page_kind(path, passthrough="_pt"):
    """"read" where path is a part's page the check reads (Markdown, HTML,
    or Word, at the part's top or in its pass-through folder), "unread"
    for an AsciiDoc page there, or None."""
    parts = path.split("/")
    if len(parts) < 3 or parts[0] != "src":
        return None
    rest = parts[2:]
    if len(rest) == 2 and passthrough and rest[0] == passthrough:
        rest = rest[1:]
    if len(rest) != 1:
        return None
    name = rest[0].lower()
    if name.startswith(".") or name in importpages.REPOSITORY_FILES:
        return None
    ext = os.path.splitext(name)[1]
    return "read" if ext in PAGE_READ else "unread" if ext in PAGE_UNREAD else None


def latex_settings(data):
    """{dotted name: value} of a settings file's settings that name LaTeX
    of the book's own (LATEX_SETTINGS), wherever in it they're set (a
    target's, the defaults'), given a value; data as YAML reads it."""
    import compareprojects
    out = collections.OrderedDict()
    if not isinstance(data, dict):
        return out
    for key, value in compareprojects._settings_keys(data).items():
        if any(key == s or key.endswith("." + s) for s in LATEX_SETTINGS) \
                and str(value if value is not None else "").strip():
            out[key] = str(value).strip()
    return out


def page_setting(key):
    """Whether a setting's dotted name is a pdf.metadata setting, a
    target's or the defaults', which names a page file."""
    return key == "pdf.metadata" or key.endswith(".pdf.metadata")


def page_metadata(data, path):
    """A page file's metadata, the file pdf.metadata names: its bytes read
    by Pandoc as a PDF's build reads them (importpages.read_metadata_json:
    a copy in a folder of its own, sandboxed), Pandoc's metadata. path
    says whether it's YAML or a Markdown page. Raises importpages.Stop."""
    import projectpaths as paths
    import shutil
    ext = ".yaml" if path.lower().endswith((".yaml", ".yml")) else ".md"
    work = paths.mkdtemp(prefix="trust-page-file-")
    try:
        full = os.path.join(work, "page" + ext)
        with open(full, "wb") as fh:
            fh.write(data)
        read = importpages.read_metadata_json(full)
        meta = read.get("meta") if isinstance(read, dict) else None
        return meta if isinstance(meta, dict) else {}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def footer_settings(data):
    """{dotted name: value} of a settings file's footer settings (each
    target's, the defaults'), given a value; data as YAML reads it."""
    import compareprojects
    out = collections.OrderedDict()
    if not isinstance(data, dict):
        return out
    for key, value in compareprojects._settings_keys(data).items():
        if (key == FOOTER_SETTING or key.endswith("." + FOOTER_SETTING)) \
                and isinstance(value, str) and value.strip():
            out[key] = value
    return out


def footer_document(text):
    """A footer's Markdown, text, as the document a PDF's build writes its
    LaTeX from (pagefooter.text_latex_document): Pandoc's own readers and
    writers, in its sandbox (--sandbox), which read nothing but the text
    given them. Raises importpages.Stop where it can't be read."""
    import pagefooter
    try:
        return pagefooter.text_latex_document(text)
    except (OSError, subprocess.SubprocessError) as error:
        raise importpages.Stop(str(error)) from None


def _footer_findings(path, what, text, level, footer):
    """[Finding] for what level refuses of a footer's Markdown, text, the
    setting's words or the file it names (path, what it is there)."""
    try:
        doc = footer(text)
    except importpages.Stop as error:
        return [Finding(path, what, " ".join(text.split())[:200],
                        f"it can't be read as a PDF's build reads it: {error}")]
    if doc is None:
        return []
    return [Finding(path, f"{r.what} in {what}", r.text, r.why) for r in refused(doc, level)]


def settings_data(data):
    """A settings file's bytes read as YAML (oerconfig.safe_load), or None
    where they can't be."""
    import oerconfig
    try:
        return oerconfig.safe_load(data.decode("utf-8-sig"))
    except Exception:
        return None


def page_document(data, path):
    """The page's bytes read by Pandoc as the import reads them
    (importpages.read_json: in a folder of its own, sandboxed), as JSON.
    Raises importpages.Stop."""
    import projectpaths as paths
    import shutil
    ext = os.path.splitext(path)[1].lower()
    work = paths.mkdtemp(prefix="trust-page-")
    try:
        full = os.path.join(work, "page" + ext)
        with open(full, "wb") as fh:
            fh.write(data)
        return importpages.read_json(full, ext)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _setting_names(value, path):
    """Whether path (from the project's top) is the file a setting's value
    names, from the project's top or a part's folder."""
    named = os.path.normpath(value.replace("\\", "/")).replace(os.sep, "/").lstrip("./")
    if not named or os.path.isabs(value):
        return False
    return path == named or path.endswith("/" + named)


def files_refused(level, whole, added, read, settings, ours=None, base=None,
                  theirs=None, passthrough="_pt", present=None, document=None, footer=None,
                  metadata=None):
    """[Finding] for what level refuses of the files a project brings in:
    an unpacked project's every file, or what a merge takes from THEIRS.
    One rule for the import, the merge, and an unpacked project's report,
    each page through refused(). Below yes:

    - an upstream file a run would unpack into a part whose folder holds
      nothing, and then build, which the check can't read;
    - a file LaTeX or latexmk reads by its name (named_problem);
    - a page, read by Pandoc as the import reads it, through refused(); an
      AsciiDoc page, whose formulas the check can't read;
    - a setting naming LaTeX of the book's own (LATEX_SETTINGS) whose value
      is new: not OURS', nor, for one of THEIRS', BASE's; but at onlysafe,
      a new pdf.metadata setting is taken where the page file it names
      passes the page list (page_refused), as it'll be read after (OURS'
      own fields in it, the person's, taken, as a page's are);
    - a footer setting whose value is new, so, its words read as a PDF's
      build writes them at the foot of every page (footer_document),
      through refused(); and a file brought that a footer setting names,
      read the same way;
    - a file brought that such a setting names, OURS' own settings among
      them, or that's beside a pdf.template it names, the partials; but at
      onlysafe, a page file a pdf.metadata setting names is held to the
      page list, as each side brings it;
    - a file of a LaTeX book's part but a picture, which its LaTeX reads by
      whatever name it gives (a .bib, whose fields BibTeX gives LaTeX);
    - and at a built part's top, a file named as a job's own, and any but a
      page, a picture, a medium, or a deck (top_problem).

    whole: [(path, side)], each file checked whole as side holds it ("new"
    for an unpacked project's; "theirs" for a file THEIRS changed). added:
    [path], merged files checked for what refused() says of them that it
    doesn't of OURS' copy (each refusal by its kind and text, counted),
    since OURS' own pages are the person's. read(path, side) gives a
    file's bytes as side ("new", "theirs", "ours") holds it, or None.
    settings: {path: data as YAML} of the settings as they'd be after (the
    merged ones, an unpacked project's); ours, base, and theirs the same of
    those sides, for a merge. present: every file's path after, by which a
    part is known to be a LaTeX book or to hold nothing (by default, those
    checked). document(path, side): a page read by Pandoc, or None, where
    the caller keeps what's read (by default page_document of read's).
    footer(text): a footer's Markdown read as a PDF's build writes it, or
    None where the caller reads none (by default footer_document).
    metadata(data, path): a page file's metadata as a PDF's build reads
    it, raising importpages.Stop where it can't be (by default
    page_metadata). At yes nothing is refused."""
    if level == "yes":
        return []
    found = []
    if present is None:
        present = [p for p, _ in whole] + list(added)
    files_parts, latex_parts, unpacked = _built_parts(settings, present)
    known = collections.Counter()
    for data in (ours or {}).values():
        known.update(latex_settings(data).items())
    from_base = collections.Counter()
    for data in (base or {}).values():
        from_base.update(latex_settings(data).items())
    named = []
    for spath, data in sorted(settings.items()):
        for key, value in latex_settings(data).items():
            named.append((key, value))
    checked = [(spath, data, False) for spath, data in sorted(settings.items())] + [
        (spath, data, True) for spath, data in sorted((theirs or {}).items())]
    said = set()
    # At onlysafe, a page file's new pdf.metadata settings, each taken where
    # the file it names passes the page list, read after the files below.
    page_named = []
    for spath, data, theirs_own in checked:
        for key, value in latex_settings(data).items():
            if (ours is not None and known[(key, value)]) \
                    or (theirs_own and from_base[(key, value)]) or (spath, key, value) in said:
                continue
            said.add((spath, key, value))
            if level == "onlysafe" and page_setting(key):
                page_named.append((spath, key, value))
                continue
            found.append(Finding(spath, "a setting", f"{key}: {value}",
                                 "it names LaTeX or Pandoc's variables of the book's own, "
                                 f"which --trust-latex {level} doesn't take from it"))
    # A footer's words, each new value read as the build writes it; the
    # file one names, where it's brought, read the same way below.
    footer = footer or footer_document
    known_footers = collections.Counter()
    for data in (ours or {}).values():
        known_footers.update(footer_settings(data).items())
    base_footers = collections.Counter()
    for data in (base or {}).values():
        base_footers.update(footer_settings(data).items())
    footers = []
    for spath, data, theirs_own in checked:
        for key, value in footer_settings(data).items():
            if not theirs_own:
                footers.append((key, value))
            if (ours is not None and known_footers[(key, value)]) \
                    or (theirs_own and base_footers[(key, value)]) \
                    or (spath, key, value) in said:
                continue
            said.add((spath, key, value))
            found.extend(_footer_findings(spath, f"the setting {key}", value, level, footer))
    sides = collections.OrderedDict()
    for path, side in whole:
        sides.setdefault(path, []).append(side)
    for path in added:
        sides.setdefault(path, []).append(None)
    metadata = metadata or page_metadata
    paged = set()
    for path in sorted(sides):
        part = next((p for u, p in unpacked.items()
                     if path == u or path.startswith(u.rstrip("/") + "/")), None)
        if part is not None:
            found.append(Finding(path, "a file", path,
                                 f"src/{part}/ holds nothing, so a run unpacks the part from "
                                 "it and builds what it holds, which the check doesn't read"))
            continue
        why = named_problem(path)
        if why:
            found.append(Finding(path, "a file", path, why))
            continue
        hits = []
        for key, value in named:
            folder = value.rsplit("/", 1)[0] if "/" in value else ""
            here = path.rsplit("/", 1)[0] if "/" in path else ""
            if _setting_names(value, path) or (key.endswith("pdf.template") and folder and (
                    here == folder or here.endswith("/" + folder))):
                hits.append(key)
        hit = next((key for key in hits if not (level == "onlysafe" and page_setting(key))),
                   None)
        if hit:
            found.append(Finding(path, "a file", path,
                                 f"{hit} names it, or the template beside it: LaTeX or "
                                 "Pandoc's variables of the book's own, which "
                                 f"--trust-latex {level} doesn't take"))
            continue
        if hits:
            # A page file, held to the page list as each side brings it,
            # and read for the rest below where it passes.
            paged.add(path)
            refused_page = _page_file_findings(path, hits[0], read, sides[path], metadata)
            if refused_page:
                found.extend(refused_page)
                continue
        footer_key = next((key for key, value in footers
                           if "\n" not in value.strip() and _setting_names(value.strip(), path)),
                          None)
        if footer_key:
            # Said once, where THEIRS' file and the merged one hold the same.
            footed = []
            for side in sides[path]:
                data = read(path, side or "new")
                if data is not None:
                    footed += [f for f in _footer_findings(
                        path, f"the footer {footer_key} names",
                        data.decode("utf-8", errors="replace"), level, footer)
                        if f not in footed]
            found.extend(footed)
        segments = path.split("/")
        if len(segments) >= 3 and segments[0] == "src" and segments[1] in latex_parts:
            import filekinds
            if filekinds.EXPECTED.get(os.path.splitext(path)[1].lower(),
                                      ("",))[0] != "picture":
                found.append(Finding(path, "a file", path,
                                     f"src/{segments[1]}/ is a LaTeX book, whose LaTeX reads "
                                     "its files by whatever names it gives (a .bib's fields "
                                     "BibTeX gives LaTeX), and a picture alone is taken"))
                continue
        why = top_problem(path, files_parts)
        if why:
            found.append(Finding(path, "a file", path, why))
            continue
        kind = page_kind(path, passthrough)
        if kind == "unread":
            found.append(Finding(path, "a page", path,
                                 "an AsciiDoc page's formulas reach LaTeX, and the check "
                                 "reads Markdown, HTML, and Word pages"))
        elif kind == "read":
            found.extend(_page_findings(path, level, read, sides[path], document))
    # A new pdf.metadata setting's page file that isn't among the files
    # brought, as it'll be after: in a merge, OURS' own fields in it taken.
    # One that names no file the project holds is refused, since nothing
    # can be held to the page list.
    for spath, key, value in page_named:
        named_paths = [path for path in sorted(present) if _setting_names(value, path)]
        if not named_paths:
            found.append(Finding(spath, "a setting", f"{key}: {value}",
                                 "it names a page file the project doesn't hold, so --trust-latex "
                                 "onlysafe can't hold the file to its page list"))
        for path in named_paths:
            if path not in paged:
                paged.add(path)
                found.extend(_page_file_findings(path, key, read,
                                                 ["new" if ours is None else None], metadata))
    if ours is not None:
        flagged = {f.path for f in found}
        found.extend(_read_by_ours(
            [p for p in sorted(sides) if p not in flagged and page_kind(p, passthrough) is None],
            present, read, document, ours, level, files_parts, passthrough))
    return found


def _read_by_ours(brought, present, read, document, ours, level, files_parts, passthrough):
    """[Finding] for each file of brought, what a merge takes from THEIRS
    that isn't a page, that OURS' own LaTeX reads by its name: a raw
    LaTeX block or formula of OURS' pages (\\input{extra/notes.txt}), or a
    file of LaTeX OURS' settings name (LATEX_SETTINGS). OURS' pages are
    the person's, taken whole, and a build at yes, a project folder's
    default, reads such a name from the part's folder, so what THEIRS
    puts there reaches LaTeX as OURS' own. A picture is taken, as a page's
    is; a name a macro makes isn't followed. A page of OURS' is read by
    Pandoc only where its text holds a brought file's name; a Word page,
    whose reading holds no raw LaTeX, isn't read."""
    import texreads
    wanted = {}
    for path in brought:
        segments = path.split("/")
        if len(segments) < 3 or segments[0] != "src" or segments[1] in files_parts \
                or texreads.is_picture(path):
            continue
        # The words of its name but its extension, which TeX may add.
        wanted[path] = set(re.findall(rb"\w+", (os.path.splitext(segments[-1])[0]
                                                or segments[-1]).encode("utf-8")))
    if not wanted:
        return []

    def doc(path):
        if document is not None:
            return document(path, "ours")
        data = read(path, "ours")
        return None if data is None else page_document(data, path)

    def reads(text, starts, where):
        out = []
        for command, name, kind in texreads.read_names(text):
            if kind in ("picture", "folder") or os.path.isabs(name):
                continue
            for start in starts:
                place = posixpath.normpath(posixpath.join(start, name.replace("\\", "/")))
                for candidate in [place] + [place + e for e in texreads.EXTENSIONS.get(kind, ())]:
                    if candidate in wanted:
                        out.append((candidate, f"\\{command}{{{name}}} in {where}"))
        return out

    reader = re.compile(rb"\\(?:" + b"|".join(re.escape(c.encode("utf-8"))
                                              for c in texreads.READERS) + rb")(?![A-Za-z@])")
    hits = []
    for path in present:
        if page_kind(path, passthrough) != "read" or path.lower().endswith(".docx"):
            continue
        data = read(path, "ours")
        if data is None:
            continue
        # Read by Pandoc only where the page's text holds a reading
        # command and a brought file's name's words: its words found once,
        # each name looked up.
        if not reader.search(data):
            continue
        words = set(re.findall(rb"\w+", data))
        if not any(name <= words for name in wanted.values()):
            continue
        try:
            page = doc(path)
        except importpages.Stop:
            continue
        if page is None:
            continue
        segments = path.split("/")
        starts = ["/".join(segments[:2]), posixpath.dirname(path)]
        for text in [t for _, t in texreads.raw_latex(page)] + texreads.formulas(page):
            hits += reads(text, starts, path)
    parts = sorted({"/".join(p.split("/")[:2]) for p in present
                    if p.startswith("src/") and p.count("/") >= 2})
    for spath, data in sorted(ours.items()):
        for key, value in latex_settings(data).items():
            for path in present:
                if not _setting_names(value, path):
                    continue
                data = read(path, "ours")
                if data is not None:
                    hits += reads(data.decode("utf-8", errors="replace"),
                                  [posixpath.dirname(path)] + parts, f"{path} ({key})")
    out, said = [], set()
    for path, how in hits:
        if path not in said:
            said.add(path)
            out.append(Finding(path, "a file", path,
                               f"OURS' own LaTeX reads it ({how}), and THEIRS changes it: a "
                               "build at yes, a project folder's default, runs it as OURS' own, "
                               f"which --trust-latex {level} doesn't take from THEIRS"))
    return out


def _page_findings(path, level, read, sides, documents=None):
    """A page's findings: each side in sides checked whole, and None, the
    merged page, for what it holds that OURS' doesn't."""
    def document(side):
        if documents is not None:
            return documents(path, side)
        data = read(path, side)
        return None if data is None else page_document(data, path)

    def check(side):
        new = document(side)
        return None if new is None else refused(new, level)
    return _side_findings(path, sides, check, "a page")


def _page_file_findings(path, key, read, sides, metadata):
    """A page file's findings, the file the setting key names
    (pdf.metadata), read as a PDF's build reads it (metadata): what
    page_refused says of each side in sides, whole, and of None, the
    merged file, what it says that it doesn't of OURS' copy."""
    def check(side):
        data = read(path, side)
        if data is None:
            return None
        return [Refusal(f"{r.what} of the file {key} names", r.text, r.why)
                for r in page_refused(metadata(data, path))]
    return _side_findings(path, sides, check, f"the file {key} names")


def _side_findings(path, sides, check, what):
    """A file's findings, check(side) giving a side's refusals, None where
    it holds no such file, and raising importpages.Stop where it can't be
    read (what the file is, for that): each side in sides checked whole,
    and None, the merged file, for what it holds that OURS' doesn't; each
    said once, where THEIRS' and the merged one hold the same."""
    out, seen = [], collections.Counter()
    for side in sides:
        try:
            found = check(side or "new")
        except importpages.Stop as error:
            out.append(Refusal(what, path, f"it can't be read: {error}"))
            continue
        if found is None:
            continue
        if side is None and found:
            try:
                old = check("ours")
            except importpages.Stop:
                old = None
            if old is not None:
                had = collections.Counter((r.what, r.text) for r in old)
                kept = []
                for refusal in found:
                    if had[(refusal.what, refusal.text)]:
                        had[(refusal.what, refusal.text)] -= 1
                    else:
                        kept.append(refusal)
                found = kept
        # Said once, where THEIRS' file and the merged one hold the same.
        now = collections.Counter()
        for refusal in found:
            now[(refusal.what, refusal.text)] += 1
            if now[(refusal.what, refusal.text)] > seen[(refusal.what, refusal.text)]:
                out.append(refusal)
        seen |= now
    return [Finding(path, r.what, r.text, r.why) for r in out]


def project_refused(files, read, level="onlysafe", sandboxed=True, whose="the archive's",
                    parts=None):
    """What level would refuse of a whole project, as files_refused finds
    it: files, the manifest's entries ({"path", "role", "part", ...}) of
    the files a run would read, a merge's roles (mergeprojects.
    MERGED_ROLES), each held and not a link; read(path) its bytes, raising
    importpages.Stop where it can't be read. parts: where given, only the
    settings and the files of these parts are checked (their own, those a
    setting names, their upstream files), the rest counted as present.
    Each page is read by Pandoc in the import's sandbox, or without one
    where not sandboxed (--no-sandbox), and at onlysafe the page file a
    pdf.metadata setting names; where that or Pandoc can't be had, no page
    is read, and the page file is refused, saying why. Returns (findings,
    how many pages weren't read, and why, or (0, None))."""
    import importpages
    import mergeprojects
    files = [f for f in files if f.get("role") in mergeprojects.MERGED_ROLES
             and f.get("held") != "no" and "link" not in f]

    def part_of(entry):
        segments = entry["path"].split("/")
        return entry.get("part") or (segments[1] if len(segments) >= 3
                                     and segments[0] == "src" else None)
    checked = files if parts is None else [
        f for f in files if f.get("role") == "settings"
        or (f.get("role") not in ("files", "extra") and part_of(f) in parts)]
    settings = {}
    for entry in files:
        if mergeprojects._is_settings(entry["path"], entry):
            try:
                settings[entry["path"]] = settings_data(read(entry["path"]))
            except importpages.Stop:
                settings[entry["path"]] = None
    project = settings.get("project.yaml")
    folder = importpages.passthrough(project.get("project") if isinstance(project, dict)
                                     else None)
    pages = [f["path"] for f in checked if page_kind(f["path"], folder) == "read"]
    # A page file, which onlysafe reads for the page list, is read as a
    # page is.
    paging = level == "onlysafe" and any(
        page_setting(key) for data in settings.values() for key in latex_settings(data))
    why = importpages.pandoc_problem() if pages or paging else None
    if (pages or paging) and not why:
        try:
            importpages.confine(sandboxed, whose, "")
        except importpages.Stop as error:
            why = str(error).strip().rstrip(".")

    def unread(data, path):
        raise importpages.Stop(why)
    found = files_refused(
        level, [(f["path"], "new") for f in checked], [], lambda path, side: read(path),
        settings, passthrough=folder, present=[f["path"] for f in files],
        # Where the pages can't be read here, none is, nor a footer, and
        # that's said; a page file that can't be is refused, saying why.
        document=(lambda path, side: None) if why else None,
        footer=(lambda text: None) if why else None,
        metadata=unread if why else None)
    return found, (len(pages), why) if why and pages else (0, None)


def finding_lines(findings, most=20):
    """Lines that say each finding, the first `most` of them."""
    lines = []
    for f in findings[:most]:
        text = " ".join(str(f.text).split())
        if len(text) > 60:
            text = text[:57] + "..."
        shown = projectpaths.shown(f.path)
        said = f", {projectpaths.shown(text)}" if text != f.path else ""
        lines.append(f"  {shown}: {f.what}{said}: {f.why}")
    if len(findings) > most:
        lines.append(f"  and {len(findings) - most} more")
    return lines

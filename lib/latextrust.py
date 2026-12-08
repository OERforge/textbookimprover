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
  a grammar that stays inert once an index is built.
- yes: the book's LaTeX runs. Nothing is refused here, but for a page an
  import keeps (denylist=True), whose raw LaTeX is held to what
  importpages.raw_latex_problem refuses, and whose formulas still to
  formula_problem, as --keep-raw-latex held them, since no later build
  checks the project's own pages that way.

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
# What may come before a command's argument in braces: at most one
# line's end, as TeX takes it.
BEFORE_ARGUMENT = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?\{")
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
# The most one length may move text, either way. Lengths aren't summed:
# books close a figure's gap with \vspace{-5mm} a dozen times a chapter,
# and several lengths together can move text over other text, as the
# book's own layout, never off a page LaTeX breaks or out of its sandbox.
MOST_INCHES = 1.0
WHOLE = re.compile(r"\s*([+-]?\d{1,3})\s*")
COUNTERS = ("enumi", "enumii", "enumiii", "enumiv")
# The one form of \addtocontents taken, the books' own: how deep the
# contents go, from -1 (parts alone) to 5 (subparagraphs).
CONTENTS_DEPTH = re.compile(r"\s*\\protect\s*\\setcounter\s*\{tocdepth\}\s*\{\s*(-?\d)\s*\}\s*")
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
    "counter": (lambda v: v.strip() in COUNTERS,
                "a list's counter (" + ", ".join(COUNTERS) + ")"),
    "words": (_words, "words alone: no command but TeX's escapes (\\& \\% \\$ \\# \\_ \\{ "
              "\\}), no other of TeX's special characters, and braces balanced"),
    "toc": (lambda v: v.strip() == "toc", "toc, the contents"),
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
        "book's folders, and a pdf.metadata file, a pdf.template, front matter's LaTeX, "
        "and a LaTeX book are refused")

# Every LaTeX run below yes: TeX Live's default lets LaTeX run the
# programs shell_escape_commands lists (shell_escape = p), each of which
# is a program reading a file, and a book's LaTeX can name one.
NO_SHELL_ESCAPE = "-no-shell-escape"


def add_option(parser):
    """--trust-latex, as convert.py and build-pdf.py take it."""
    parser.add_argument(OPTION, choices=LEVELS, default="yes", metavar="LEVEL", help=HELP)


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

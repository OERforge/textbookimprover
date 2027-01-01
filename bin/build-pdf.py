#!/usr/bin/env python3
"""
build-pdf.py -- assemble a book's pages into one tagged PDF.

    build-pdf.py                  # build every pdf target in conversion.yaml
    build-pdf.py --target pdf     # build one of them
    build-pdf.py --keep           # leave book.json and book.tex beside it
    build-pdf.py --latex-only     # write book.json and book.tex, and stop

Reads the filtered intermediates convert.py writes, as the EPUB
assembler does, and places the pages by the same tree (lib/bookassembly.py
does both). Pandoc's LaTeX writer and LuaLaTeX then write the PDF, with
LaTeX's tagging switched on by the PDF/UA standard the target declares.

Three things differ from the EPUB, and each is LaTeX's to do rather than
ours. LaTeX numbers the book: titles carry no numbers, and numbersections
follows the book's numbering setting. A page's role becomes the division
command it came from (\\frontmatter, \\mainmatter, \\appendix,
\\backmatter), written where the role changes. And a contents page that
project.contents generates is \\tableofcontents, where the entry sits.

What the writer can't be told -- row headers, decorative images, a
link's /Contents -- is pdf-target.lua's job, with the macros it needs
written into the header here; a code block in a footnote, which LaTeX
can't read as the footnote's text, is footnote-code.lua's. A source's
own division commands, read
into the roles when the book was converted, are dropped here, where the
roles are written.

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

import argparse
import json
import math
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import projectpaths  # noqa: E402
import tiversion  # noqa: E402

P = projectpaths.of

try:
    import downsample
    import oerconfig
    import pandocrun
except ImportError:
    sys.exit("Cannot find the configuration library. It should be in a "
             "lib/ directory beside bin/.")
from bookassembly import (  # noqa: E402
    INTERMEDIATE, api_problem, Assembly, inlines, load_documents, targets_of, plan_book,
    load_page, page_id, page_title, stringify, wants_title_page, cut_edition,
)
from bookcontents import (flatten_pages, is_generated, generated_kinds, leave_out,  # noqa: E402
                          before_groups, role_of, number_tree, number_value, joined)
import colophon  # noqa: E402
import coverpage  # noqa: E402
import editions  # noqa: E402
import highlighting  # noqa: E402
import languages  # noqa: E402
import latexbuild  # noqa: E402
import latextrust  # noqa: E402
from latexbuild import (  # noqa: E402
    ENGINE, PDF_MACROS as HEADER, UA1_LINKS, is_ua1, label_prefixes, math_setup,
)
import pagefooter  # noqa: E402
import identifiers  # noqa: E402
import people  # noqa: E402
import players  # noqa: E402
import pdfparagraphs  # noqa: E402
import pdfheadings  # noqa: E402
import pdfretag  # noqa: E402
import texreads  # noqa: E402
from names import safe_stem  # noqa: E402

DIVISIONS = {"front": "\\frontmatter", "main": "\\mainmatter",
             "appendix": "\\appendix", "back": "\\backmatter"}
# The classes Pandoc's LaTeX writer knows to have \frontmatter and its
# kin (frontmatterClasses in Writers/LaTeX.hs, 3.11). In any other the
# roles write only \appendix.
FRONTMATTER_CLASSES = ("memoir", "book", "scrbook", "extbook", "tufte-book",
                       "ctexbook", "elegantbook")
# The classes Pandoc's LaTeX writer knows to have chapters (chaptersClasses in
# Writers/LaTeX.hs, 3.12.1), where a top-level heading is a \chapter.
CHAPTER_CLASSES = ("memoir", "book", "report", "scrreprt", "scrreport", "scrbook",
                   "extreport", "extbook", "tufte-book", "ctexrep", "ctexbook",
                   "elegantbook")
# Pandoc's template brackets the title and contents with \frontmatter and
# \mainmatter and puts \backmatter after the body, so a front page in
# the body would begin the front matter a second time and number its
# pages from i again. The template's are switched off (has-frontmatter),
# and the book opens in the front matter here instead; the roles say the
# rest.
OPEN_FRONT = "\\AddToHook{begindocument/end}{\\frontmatter}\n"

# A numbered book's front and back matter have no numbers. The book class
# leaves them off a chapter there and counts a section all the same, from
# a chapter 0 or the last one numbered: "0.1 Foreword", "9.1 Glossary". So
# the depth headings are numbered to (secnumdepth) is none there, and what
# it was, the book's own where it sets one, in the main matter and the
# appendices. In LaTeX 3's syntax, since Pandoc reads a latex target's
# preamble again and stops on a conditional it can't follow.
NUMBERS = r"""\ExplSyntaxOn
\int_new:N \g__oer_secnumdepth_int
\int_gset_eq:NN \g__oer_secnumdepth_int \c_max_int
\cs_new_protected:Npn \OERNumbersOff
  {
    \int_compare:nNnT { \value { secnumdepth } } > { -2 }
      { \int_gset:Nn \g__oer_secnumdepth_int { \value { secnumdepth } } }
    \setcounter { secnumdepth } { -2 }
  }
\cs_new_protected:Npn \OERNumbersOn
  {
    \int_compare:nNnF { \g__oer_secnumdepth_int } = { \c_max_int }
      { \setcounter { secnumdepth } { \int_use:N \g__oer_secnumdepth_int } }
  }
\ExplSyntaxOff
"""
# Where a class has the commands for its divisions, they do it, an author's
# own added to a latex target's book among them; a class with none is told
# in the text, where the role changes (PdfAssembly.numbers). An appendix
# after the back matter is numbered as one before it is, where the class,
# still in the back matter, gave it no letter and its sections none ("1").
NUMBERS_BY_DIVISION = (r"\AddToHook{cmd/frontmatter/after}{\OERNumbersOff}" "\n"
                       r"\AddToHook{cmd/backmatter/after}{\OERNumbersOff}" "\n"
                       r"\AddToHook{cmd/mainmatter/after}{\OERNumbersOn}" "\n"
                       r"\AddToHook{cmd/appendix/after}{\csname @mainmattertrue\endcsname"
                       r"\OERNumbersOn}" "\n")

# The page every book's PDF has unless its pdf.metadata file says
# otherwise, a field at a time, or it's a LaTeX book, whose own layout it
# keeps (book_layout): Pandoc's LaTeX variables, and ragged-right.
DEFAULT_LAYOUT = os.path.join(HERE, "pdf-layout.yaml")
# The classes whose type sizes are 10pt, 11pt, and 12pt alone, as their
# options: another size goes to KOMA-Script's scrextend, which sets it for
# any class, with the sizes of the class's other type, its space around a
# display formula, a float, and a footnote, and its lists' spacing. Its
# one check of another package, that \@footnotemark is still LaTeX's own,
# is for an option of its own nothing here uses, and LaTeX's tagging
# changes \@footnotemark, so it would warn on every build: it's skipped.
# What it leaves, the class set at the size it loaded with: a list's
# indents and its label's space (book.cls, in ems), the space above a
# page's first line (\topskip, the type's size), and a paragraph's indent,
# which are set again as the class sets them, at this size. parskip, which
# Pandoc's template loads before, set the space between paragraphs from
# the class's size (half a line), and the lists' spacing to match, none
# above a list or between its items but that, which scrextend replaced
# with its own: at 13.5pt, a list had 14 points more above it and below
# it than a paragraph, and its items were indented as at 10pt. Both are
# set again as parskip sets them.
STANDARD_CLASSES = ("book", "report", "article")
CLASS_SIZES = ("10pt", "11pt", "12pt")
TYPE_SIZE = re.compile(r"\d+(?:\.\d+)?pt", re.I)
SIZE_PACKAGE = ("\\makeatletter\\let\\OER@CheckCommand\\CheckCommand"
                "\\let\\CheckCommand\\providecommand\n"
                "\\RequirePackage[fontsize=%s]{scrextend}\n"
                "\\let\\CheckCommand\\OER@CheckCommand\n"
                "\\if@twocolumn\\leftmargini2em\\leftmarginv.5em\\leftmarginvi.5em"
                "\\ifdim\\parindent>\\z@\\parindent1em\\fi\n"
                "\\else\\leftmargini2.5em\\leftmarginv1em\\leftmarginvi1em"
                "\\ifdim\\parindent>\\z@\\parindent1.5em\\fi\\fi\n"
                "\\leftmarginii2.2em\\leftmarginiii1.87em\\leftmarginiv1.7em\\labelsep.5em\n"
                "\\labelwidth\\leftmargini\\advance\\labelwidth-\\labelsep"
                "\\tabbingsep\\labelsep\n"
                "\\topskip\\f@size\\p@\\maxdepth.5\\topskip\n"
                "\\@ifpackageloaded{parskip}{\\parskip=.5\\baselineskip plus 2pt\\relax\n"
                "\\def\\@listI{\\leftmargin\\leftmargini\\topsep\\z@\\parsep\\parskip\\itemsep\\z@}"
                "\\let\\@listi\\@listI\\@listi\n"
                "\\def\\@listii{\\leftmargin\\leftmarginii\\labelwidth\\leftmarginii"
                "\\advance\\labelwidth-\\labelsep\\topsep\\z@\\parsep\\parskip\\itemsep\\z@}\n"
                "\\def\\@listiii{\\leftmargin\\leftmarginiii\\labelwidth\\leftmarginiii"
                "\\advance\\labelwidth-\\labelsep\\topsep\\z@\\parsep\\parskip\\itemsep\\z@}\n"
                "\\partopsep\\z@}{}\\makeatother\n")
# Ragged right, breaking no word at a line's end: the right margin given
# all the stretch, as LaTeX's \raggedright gives it, from the start of the
# text and in what LaTeX sets apart from it, a footnote, a float's
# caption, a minipage, each of which begins by setting its lines justified
# again (\@parboxrestore). Not \raggedright itself, whose \\ ends the
# paragraph: LaTeX's tagging made a line break's two lines two paragraphs,
# and a caption's line break, set in a box first, stopped LaTeX ("Not
# allowed in LR mode"). ragged2e's \RaggedRight hyphenates. And without
# microtype's font expansion, which draws a line's letters up to 2%
# narrower or wider to justify it, and which a ragged line, which needs
# none, used to fit more on it: in the PDF suite's footer book, a
# caption's lines had been drawn at 11.75 points of 11.96, and a
# footnote's at 9.77 of 9.96.
RAGGED_RIGHT = ("\\makeatletter\n"
                "\\AtBeginDocument{\\@rightskip\\@flushglue\\rightskip\\@rightskip}\n"
                "\\g@addto@macro\\@parboxrestore{\\@rightskip\\@flushglue\\rightskip\\@rightskip}\n"
                "\\ifdefined\\microtypesetup\\microtypesetup{expansion=false}\\fi\n"
                "\\makeatother\n")
# The default page's link color (bin/pdf-layout.yaml's linkcolor and the
# rest): #005AC8, 3.3:1 against black text and 6.4:1 against white, where
# Pandoc's own blue is 2.4:1 against black, short of the 3:1 WCAG's G183
# asks of a link known from the text by its color alone. \providecolor,
# so a book's own LaTeX, which comes first, can define it otherwise.
# And the page for WCAG 1.4.8's (bin/pdf-layout-wcag-aaa.yaml), a darker
# one, oerlinkaaa: #0050B4, 7.5:1 against white, over the 7:1 1.4.6 (AAA)
# asks of text, and 2.8:1 against black, so that page's links are
# underlined too (LINK_LINES).
LINK_COLOR = ("\\RequirePackage{xcolor}\n\\providecolor{oerlink}{HTML}{005AC8}\n"
              "\\providecolor{oerlinkaaa}{HTML}{0050B4}\n")
# A color as a metadata file can name one for the contents (toccolor):
# xcolor's name, or a mix of names and percentages (blue!60!black).
COLOR_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:!\d+(?:\.\d+)?(?:![A-Za-z][A-Za-z0-9]*)?)*")
# Room for a page number of four digits, as a book of a thousand pages
# has, in the contents and a list of figures: the standard classes leave
# 1.55em, three digits' room, and a fourth ran into the margin (62 lines
# of Sociology's contents in 13.5pt type), or over a chapter's title.
PAGE_NUMBER_ROOM = ("\\makeatletter\\ifdefined\\@pnumwidth"
                    "\\def\\@pnumwidth{2.5em}\\def\\@tocrmarg{3.5em}\\fi\\makeatother\n")
# An optional argument's text, read in one pass (latexsource.OPTION).
_OPTION = r"(?:[^][{}]|\{(?:[^{}]|\{[^{}]*\})*\})*"
# A metadata file's own LaTeX that sets what the page's geometry or
# linestretch would: loading geometry, and loading setspace or setting the
# line spacing (book_metadata).
OWN_GEOMETRY = re.compile(r"\\(?:usepackage|RequirePackage)\s*(?:\[" + _OPTION + r"\])?\s*"
                          r"\{[^{}]*\bgeometry\b")
OWN_SPACING = re.compile(r"\\(?:usepackage|RequirePackage)\s*(?:\[" + _OPTION + r"\])?\s*"
                         r"\{[^{}]*\bsetspace\b|\\(?:linespread|setstretch|onehalfspacing"
                         r"|doublespacing|singlespacing)(?![A-Za-z@])")
# And one that sets a math font, as a range of symbols from another font
# is set (\setmathfont[range=...]), which unicode-math takes only after a
# main math font (book_metadata).
OWN_MATH_FONT = re.compile(r"\\setmathfont(?![A-Za-z@])")

# A character its font lacks is drawn blank (.notdef): gone from the page
# and from the text a screen reader gets. Latin Modern, the template's
# fonts when none is chosen, and the default's where IBM Plex isn't
# installed (FAMILIES), has no small Greek letters and few mathematical
# symbols, so a book that uses them as text (a statistics book's mu,
# sigma, and less-than-or-equal) lost them; IBM Plex Serif has those, but
# not, say, the circled digits below. Latin Modern Math has Greek and the
# symbols, so it fills in for each of the three families, and for a face
# the metadata file names for one, unless the file gives the face
# fallbacks of its own (Pandoc's mainfontfallback, say): Noto Sans, an
# OpenStax book's face, has no less-than-or-equal either. What it can't
# supply is reported after the build, because veraPDF catches only some
# of it: a character an equation falls back to one of LaTeX's older math
# fonts for is dropped with no trace at all.
# DejaVu Sans comes after it when it's installed, as it is with most Linux
# desktops: it has what Latin Modern Math doesn't, such as the circled
# digits an AsciiDoc book's code callouts are (58 of them in the security
# textbook, all drawn blank without it). New Computer Modern's math font
# comes after them when it's installed, as it is wherever decks are built:
# it has the circled letters OpenStax's math books letter a question's parts
# with (1,391 in the first chapter of College Algebra), which neither has.
# Noto Emoji, the black-and-white one TeX Live's noto-emoji package has,
# comes last when it's installed: it has the emoji a book's text holds, as
# a video's title does in a link's words (Principles of Marketing's 2.2
# ends one with a globe, books, and a smiling face), which none of the
# others has but DejaVu Sans's faces (the smiling one); without it, each
# was the font's .notdef, which PDF/UA-2 forbids (veraPDF's 8.4.5.9-1).
# A sans-serif face has those fallbacks in another order (oersansfallback):
# DejaVu Sans first, then New Computer Modern Sans, before Latin Modern
# Math, whose symbols are drawn in the serif design of TeX's own, so that
# a symbol the face lacks is drawn sans-serif where one of them has it.
# It's the sans-serif family's, and the text's where its face's name says
# Sans (SANS_FACE), as OpenStax's are, IBM Plex Sans and Noto Sans: TeX
# Live's Noto Sans has no minus sign, less-than-or-equal, element-of, or
# implies, and each was drawn from Latin Modern Math, as IBM Plex Sans's
# element-of and implies were (measured with fontTools and a book in Noto
# Sans, 2026-12-10). New Computer Modern Sans, which TeX Live has where
# DejaVu Sans isn't installed, as on Windows and macOS, has the minus sign
# and the arrows, not the rest. And the monospaced family's fallbacks
# (oermonofallback) begin with DejaVu Sans Mono, then New Computer Modern
# Mono, before the serif order, so that a symbol its face lacks takes a
# character's width as the face's own do and a block of code keeps its
# columns: IBM Plex Mono has no Greek, element-of, implies, or star, each
# drawn from Latin Modern Math or DejaVu Sans, 0.56 to 1 em wide (an
# alpha 0.641, implies 1) where Plex Mono's characters are 0.6, and DejaVu
# Sans Mono's are 0.602 (measured with fontTools, 2026-12-10). New Computer
# Modern Mono, for a TeX without DejaVu, has the Greek, its letters 0.525
# of an em, each as wide as the next. Each name is written with the comma
# after it, which Lua's table takes after its last.
FALLBACK = ("\\def\\OERFallbackRest{}\n"
            "\\IfFontExistsTF{NewCMMath-Book.otf}\n"
            "  {\\edef\\OERFallbackRest{\\OERFallbackRest "
            "\"NewCMMath-Book.otf:mode=harf;\",}}{}\n"
            "\\IfFontExistsTF{NotoEmoji-Regular.ttf}\n"
            "  {\\edef\\OERFallbackRest{\\OERFallbackRest "
            "\"NotoEmoji-Regular.ttf:mode=harf;\",}}{}\n"
            "\\def\\OERFallbackDejaVu{}\n"
            "\\IfFontExistsTF{DejaVu Sans}\n"
            "  {\\def\\OERFallbackDejaVu{\"DejaVu Sans:mode=harf;\",}}{}\n"
            "\\def\\OERFallbackSans{}\n"
            "\\IfFontExistsTF{NewCMSans10-Regular.otf}\n"
            "  {\\def\\OERFallbackSans{\"NewCMSans10-Regular.otf:mode=harf;\",}}{}\n"
            "\\def\\OERFallbackMono{}\n"
            "\\IfFontExistsTF{DejaVu Sans Mono}\n"
            "  {\\def\\OERFallbackMono{\"DejaVu Sans Mono:mode=harf;\",}}{}\n"
            "\\IfFontExistsTF{NewCMMono10-Regular.otf}\n"
            "  {\\edef\\OERFallbackMono{\\OERFallbackMono "
            "\"NewCMMono10-Regular.otf:mode=harf;\",}}{}\n"
            "\\directlua{luaotfload.add_fallback(\"oerfallback\", "
            "{\"Latin Modern Math:mode=harf;\", \\OERFallbackDejaVu\\OERFallbackRest})}\n"
            "\\directlua{luaotfload.add_fallback(\"oersansfallback\", "
            "{\\OERFallbackDejaVu\\OERFallbackSans\"Latin Modern Math:mode=harf;\", "
            "\\OERFallbackRest})}\n"
            "\\directlua{luaotfload.add_fallback(\"oermonofallback\", "
            "{\\OERFallbackMono\"Latin Modern Math:mode=harf;\", "
            "\\OERFallbackDejaVu\\OERFallbackRest})}\n")
# A face whose name says it's sans-serif: Sans, sans, or SANS, not
# followed by a small letter, so NotoSans, IBM Plex Sans, NotoSansDisplay,
# and opensans-regular.ttf, not Sansita. A face named otherwise, Arial
# say, keeps the serif order.
SANS_FACE = re.compile(r"(?:Sans|sans|SANS)(?![a-z])")


def fallback_of(field, name=""):
    """The fallback a family's face is given: oermonofallback for the
    monospaced family's, oersansfallback for the sans-serif family's, and
    the text's where its face's name (name) says Sans; oerfallback
    otherwise."""
    sans = field == "sansfont" or (field == "mainfont" and SANS_FACE.search(name))
    chain = "oermonofallback" if field == "monofont" else "oersansfallback" if sans \
        else "oerfallback"
    return "RawFeature={fallback=" + chain + "}"


# The default's faces: IBM Plex, its Serif for the text, its Sans and Mono
# for the sans-serif and monospaced families, and IBM Plex Math for
# formulas, whose letters are Plex Serif's (the default since 2026-10-27,
# Plex with Plex Math, where Latin Modern had been). Of the serif
# faces with a math font made for them, its small letters are the largest at
# a given size, the measure research on reading uses (2.18 mm at 12 points,
# where Latin Modern's are 1.82), its thinnest strokes are two and a half
# times as thick as Latin Modern's, and it draws Greek and Cyrillic itself
# (docs/configuration.md, "The faces"). Each is named by its files, as the
# CNX unpacker names an OpenStax design's (cnx.project), since a face named
# by its family can be matched by another of its weights without a word. A
# family the metadata file doesn't name is set in Plex, and formulas in Plex
# Math where it names neither them nor the text's face, since Plex Math's
# letters are Plex Serif's, wherever TeX has every file they take. Where it
# lacks any, they're all set in Latin Modern, as they were before, and
# LaTeX writes a line for each file it lacks (FACE_MISSING), which the run
# gives as one warning (face_warning): a face that isn't available falls
# back to Latin Modern with a warning. TeX Live's plex has every file.
# Plex Mono is scaled to the text face's small letters, as Pandoc's
# template scales every face but the text's (Scale=MatchLowercase), which
# beside Plex Serif, whose small letters are as tall, is the text's size,
# as chosen (2026-10-27), since code is worth setting at the text's size
# with its lines fitted to the line the way tables are: 65 characters
# fill the default page's 6.5 inches at 12 points, and a block of code
# with a longer line is set smaller to fit it, as a table too wide is
# (latexbuild.FIT_MACROS). It had been set at 0.858 of the text's size,
# each character as wide as Latin Modern Mono's, so that a line held as
# many, since nothing fitted a line of code.
FAMILIES = (("mainfont", "\\setmainfont", "IBMPlexSerif", "Latin Modern Roman"),
            ("sansfont", "\\setsansfont", "IBMPlexSans", "Latin Modern Sans"),
            ("monofont", "\\setmonofont", "IBMPlexMono", "Latin Modern Mono"))
PLEX_MATH = "IBMPlexMath-Regular.otf"
PLEX_SHAPES = (("UprightFont", "Regular"), ("BoldFont", "Bold"), ("ItalicFont", "Italic"),
               ("BoldItalicFont", "BoldItalic"))
FACE_MISSING = re.compile(r"^TextbookImprover face: no (\S+)$", re.M)
# A math font the metadata file names (mathfont) is set by the build, not
# the template (math_font_latex), where TeX has it: where it hasn't, LaTeX
# writes a line (MATH_MISSING), and where its font has no math table,
# unicode-math warns (NOT_MATH); either way formulas are set in Latin
# Modern Math, unicode-math's own, and the run says why (math_font_said).
# The metadata's field is kept under MATH_NAMED, which the template
# doesn't read, for the warnings. Noto Sans Math, the CNX unpacker's for a
# book in Noto Sans, has the table from notofonts' 3.000 (their release
# notes say from 2.539), where Debian's and Ubuntu's fonts-noto-core have
# 2.001: LuaTeX finds a copy the user installs in place of the system's
# only once luaotfload-tool --update has listed it (measured 2026-10-29),
# and where fonts-noto-core is installed, luaotfload 3.29 keeps the
# system's copy even then, until a blacklist in TEXMFHOME names it and
# luaotfload-tool --update --force reads it (measured 2026-11-22). A run's
# own cache is a copy of a warm one (lib/texwarm.py), made again with
# --force once the fonts fontconfig lists or the blacklist change.
# MATH_MISSING's first group is "file " for a font its options give a Path.
MATH_MISSING = re.compile(r"^TextbookImprover math font: no (file )?(.+)$", re.M)
NOT_MATH = re.compile(r"Package unicode-math Warning: The first font loaded by unicode-math "
                      r"must\s+be")
MATH_NAMED = "textbookimprover-mathfont"
NOTO_MATH = "NotoSansMath-Regular.ttf"
# The fields Pandoc's template writes into fontspec's commands as they are
# (font-settings.latex, and common.latex's \babelfont; 3.9, by its source,
# 3.12.1, and 3.13): a face's name, its options, and its fallbacks. The
# writer escapes a field's text for LaTeX, a MetaString's too, so an
# underscore in a face's file or in the folder its Path names was \_
# there, and LaTeX stopped at the template's \setmainfont: "Missing
# \begin{document}" for Path=fonts/Open\_Sans/, a folder of the kind
# a downloaded face often comes in, and "Missing \endcsname inserted"
# for a file so named (measured with fontspec 2.9g and LaTeX 2026-06-01),
# where the faces set again below, which the build writes itself, had the
# underscore as it is. The PDF suite's CFF2 book stopped so wherever
# tempfile named its folder with one. Each is raw LaTeX, its text as the
# file gives it, in the document Pandoc writes (raw_face_fields).
FACE_FIELDS = ("mainfont", "sansfont", "monofont", "mathfont", "CJKmainfont", "CJKsansfont",
               "CJKmonofont", "mainfontoptions", "sansfontoptions", "monofontoptions",
               "mathfontoptions", "CJKoptions", "mainfontfallback", "sansfontfallback",
               "monofontfallback")


# What Pandoc's smart reading of a metadata file makes of what it was
# given, a face's name or a Path's folder too: an apostrophe, a single
# quote, two hyphens and three, and three periods.
SMART_MARKS = str.maketrans({"’": "'", "‘": "'", "–": "--", "—": "---",
                             "…": "..."})


def written(value):
    """A metadata field's text as its file gives it, as near as Pandoc's
    reading of the file leaves it: meta_plain's, but raw LaTeX in it as
    written, where meta_plain leaves it out, a quotation with its marks,
    and the marks smart reading made as they were typed (SMART_MARKS), a
    face's folder "author's_fonts" where it had been "author’s_fonts"."""
    def text(node):
        if isinstance(node, list):
            return "".join(text(child) for child in node)
        if not isinstance(node, dict):
            return ""
        kind = node.get("t")
        if kind == "Str":
            return node["c"].translate(SMART_MARKS)
        if kind in ("Space", "SoftBreak", "LineBreak"):
            return " "
        if kind in ("RawInline", "Code", "Math"):
            return node["c"][1]
        if kind == "Quoted":
            mark = '"' if node["c"][0].get("t") == "DoubleQuote" else "'"
            return mark + text(node["c"][1]) + mark
        if kind == "Note":
            return ""
        return text(node.get("c", []))
    if value.get("t") == "MetaString":
        return " ".join(str(value["c"]).split())
    return " ".join(text(value.get("c", [])).split())


def raw_face_fields(meta):
    """A copy of the metadata (meta) for Pandoc, each of FACE_FIELDS in it,
    and each item of one that's a list, raw LaTeX of its text (written),
    which the template writes into fontspec's commands as the file gives
    it. The build's own reading of the fields is meta's."""
    def raw(value):
        return {"t": "MetaInlines", "c": [{"t": "RawInline", "c": ["latex", written(value)]}]}
    fixed = dict(meta)
    for field in FACE_FIELDS:
        value = meta.get(field)
        if not isinstance(value, dict):
            continue
        if value.get("t") == "MetaList":
            fixed[field] = {"t": "MetaList", "c": [
                raw(item) if isinstance(item, dict)
                and item.get("t") in ("MetaString", "MetaInlines") else item
                for item in value["c"]]}
        elif value.get("t") in ("MetaString", "MetaInlines"):
            fixed[field] = raw(value)
    return fixed


def named(meta, field):
    """Whether the metadata (meta) names a face for the field: one empty,
    as `mainfont:` with nothing after it is, names none, as the template
    takes it ($if(mainfont)$), where it had kept the default's faces out
    and set none in their place."""
    return bool(meta_plain(meta.get(field)))


def defaults_of(meta):
    """(FAMILIES' entries for the families the metadata (meta) doesn't
    name, whether the formulas are the default's too: where it names
    neither them nor the text's face). A math font it names is one the
    build has taken from it to set itself (MATH_NAMED) too."""
    return ([f for f in FAMILIES if not named(meta, f[0])],
            not named(meta, "mainfont") and not named(meta, "mathfont")
            and not named(meta, MATH_NAMED))


def latin_modern_said(families, math):
    """(the default's faces, what's set in Latin Modern where TeX lacks
    them), for the warnings: the book, where every family and the
    formulas are the default's, and otherwise each the metadata doesn't
    name, the text, its sans-serif or monospaced type, or its formulas."""
    faces = "IBM Plex and IBM Plex Math" if math else "IBM Plex"
    fields = [field for field, _command, _stem, _latin in families]
    if len(fields) == len(FAMILIES) and math:
        return faces, "the book is set in Latin Modern"
    kinds = [kind for field, kind in (("mainfont", "text"), ("sansfont", "sans-serif type"),
                                      ("monofont", "monospaced type")) if field in fields]
    kinds += ["formulas"] if math else []
    said = kinds[0] if len(kinds) == 1 else " and ".join(kinds) if len(kinds) == 2 \
        else ", ".join(kinds[:-1]) + ", and " + kinds[-1]
    plural = len(kinds) > 1 or kinds == ["formulas"]
    return faces, f"its {said} {'are' if plural else 'is'} set in Latin Modern"


def default_faces(meta):
    """The LaTeX that sets each family the metadata (meta) doesn't name,
    and the formulas where it names neither them nor the text's face, in
    the default's faces (FAMILIES): IBM Plex where TeX has every file they
    take, and Latin Modern where it lacks any, a line in LaTeX's log for
    each file it lacks (FACE_MISSING) and a warning for one who builds the
    LaTeX by hand. '' where the metadata names them all. A file TeX lacks
    defines \\OERPlexLacks, and \\ifdefined chooses after: a \\newif switch
    set false inside the check's braces, as this set it, makes Pandoc's
    LaTeX reader (3.14, and 3.1.3) run to the end of the file wherever a
    conditional it doesn't know follows, so the latex target's master
    didn't read back where SOURCE_DATE_EPOCH put Pandoc's trailer ID after
    it."""
    families, math = defaults_of(meta)
    if not families:
        return ""
    files = [f"{stem}-{shape}.otf" for _field, _command, stem, _latin in families
             for _key, shape in PLEX_SHAPES] + ([PLEX_MATH] if math else [])
    options = ",".join(["Extension=.otf"] + [f"{key}=*-{shape}" for key, shape in PLEX_SHAPES])
    faces, said = latin_modern_said(families, math)
    return ("".join(f"\\IfFontExistsTF{{{name}}}{{}}"
                    f"{{\\def\\OERPlexLacks{{}}\\typeout{{TextbookImprover face: no {name}}}}}\n"
                    for name in files)
            + "\\ifdefined\\OERPlexLacks\n"
            + "".join(f"  {command}{{{latin}}}[{fallback_of(field)}]\n"
                      for field, command, _stem, latin in families)
            + f"  \\PackageWarningNoLine{{TextbookImprover}}{{TeX lacks the default's faces, "
              f"{faces},\\MessageBreak so {said}}}\n"
            + "\\else\n"
            + "".join(f"  {command}{{{stem}}}[{options},{fallback_of(field)}]\n"
                      for field, command, stem, _latin in families)
            + (f"  \\setmathfont{{{PLEX_MATH}}}\n" if math else "")
            + "\\fi\n")


def math_font_latex(name, options):
    """The LaTeX that sets the math font the metadata file names, name,
    with its options (a list of strings), where TeX has it: for a font its
    options give a Path, where the file is, its Path, name, and Extension
    run together, as fontspec runs them together to load it, since
    fontspec's test of a name takes no options, and a font in the book's
    own folder was set in Latin Modern Math with a warning that TeX lacked
    it (a review); for any other, the name with its Extension. Where TeX
    hasn't it, a line in LaTeX's log (MATH_MISSING), and a warning for one
    who builds the LaTeX by hand, the formulas set in Latin Modern Math,
    unicode-math's own, as unicode-math sets it where nothing does, so that
    a range of symbols the metadata's own LaTeX sets from another font
    still has a main math font to add to (book_metadata)."""
    def option(key):
        given = [o.split("=", 1)[1].strip() for o in options
                 if o.replace(" ", "").lower().startswith(key.lower() + "=")]
        value = given[-1] if given else ""
        return value[1:-1] if value.startswith("{") and value.endswith("}") else value
    path, extension = option("Path"), option("Extension")
    if path:
        test, missing = f"\\IfFileExists{{{path}{name}{extension}}}", \
            f"file {path}{name}{extension}"
    else:
        test, missing = f"\\IfFontExistsTF{{{name}{extension}}}", f"{name}{extension}"
    return (f"{test}\n"
            f"  {{\\setmathfont[{','.join(options)}]{{{name}}}}}\n"
            f"  {{\\typeout{{TextbookImprover math font: no {missing}}}%\n"
            "   \\setmathfont{latinmodern-math.otf}[BoldFont={latinmodern-math.otf}]%\n"
            f"   \\PackageWarningNoLine{{TextbookImprover}}{{TeX lacks the math font {name},"
            f"\\MessageBreak so formulas are set in Latin Modern Math}}}}\n")


def math_font_said(said, meta):
    """The run's warning that the math font the metadata file names gave
    way to Latin Modern Math, from what LaTeX said (said): where TeX lacks
    it (MATH_MISSING), or a font its options give a Path isn't there, or
    the copy TeX finds has no math table (NOT_MATH); for Noto Sans Math,
    how to install the version with the table. None where it didn't give
    way, or none is named."""
    name = meta_plain(meta.get(MATH_NAMED))
    if not name:
        return None
    missing = MATH_MISSING.search(said)
    if missing and missing.group(1):
        return (f"WARNING: The formulas are set in Latin Modern Math, not in {name}, the math "
                f"font the pdf.metadata file names (mathfont): there's no file "
                f"{missing.group(2)}, where its Path option (mathfontoptions) puts it. Put the "
                "font's file there, or correct the Path.")
    if missing:
        found = f"TeX has no {missing.group(2)}"
    elif NOT_MATH.search(said):
        found = (f"the copy of {name} TeX finds has no math table (OpenType's MATH), which "
                 "LaTeX sets a formula by")
    else:
        return None
    if name == NOTO_MATH:
        older = "" if MATH_MISSING.search(said) else \
            ": it's an older version, as the 2.001 of Debian's and Ubuntu's fonts-noto-core is"
        return (f"WARNING: The formulas are set in Latin Modern Math, not in the Noto Sans "
                f"Math the pdf.metadata file names (mathfont), whose letters are Noto Sans's: "
                f"{found}{older}. Its version 3.000 has the table: download "
                "NotoSansMath-v3.000.zip from https://github.com/notofonts/math/releases, copy "
                "NotoSansMath/hinted/ttf/NotoSansMath-Regular.ttf from it into "
                "~/.local/share/fonts, and run luaotfload-tool --update, without which "
                "luaotfload-tool and your own LaTeX keep finding an older copy, as a run "
                "doesn't, its list of fonts made again for them. Where luaotfload-tool "
                "--find=file:NotoSansMath-Regular.ttf still names another copy then, as "
                "fonts-noto-core's /usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf, put "
                "that copy's path in a file luaotfload-blacklist.cnf in tex/luatex/luaotfload/ "
                "under the folder kpsewhich -var-value=TEXMFHOME names, run mktexlsr on that "
                "folder where it has an ls-R, and run luaotfload-tool --update --force "
                "(docs/installation.md, \"Noto Sans Math\"). To keep Latin Modern Math without "
                "this warning, take the mathfont line out of the file.")
    return (f"WARNING: The formulas are set in Latin Modern Math, not in {name}, the math "
            f"font the pdf.metadata file names (mathfont): {found}. Install it, or a "
            "version with the table, which a run finds from then on; or name another.")


def face_warning(lacking, meta, aaa=None):
    """The run's warning that the default's faces gave way to Latin
    Modern (default_faces): the first of the files LaTeX lacked
    (FACE_MISSING), how many more, and what to do; and, on a page meant to
    meet WCAG 1.4.8 (AAA), aaa, (the average of the text's full lines, the
    type's size), where they then hold more than the criterion allows."""
    faces, said = latin_modern_said(*defaults_of(meta))
    more = len(lacking) - 1
    over = ""
    if aaa:
        over = (f" On this page, which is meant to meet WCAG 1.4.8 (AAA), the text's full "
                f"lines then hold about {aaa[0]:.0f} characters, more than the "
                f"{latexbuild.LINE_MOST} the criterion allows, so the PDF doesn't meet it.")
    return (f"WARNING: TeX lacks the PDF's default faces, {faces}, so {said}: LaTeX found "
            f"no {lacking[0]}" + (f", nor {more} more of their files" if more else "")
            + "." + over + " TeX Live's plex package has them: for TinyTeX or TeX Live from "
            "tug.org, " + latexbuild.tlmgr_command("install plex")
            + ", and for Debian's or Ubuntu's texlive packages, sudo apt install "
            "texlive-fonts-extra. To keep Latin Modern without this warning, name Latin "
            "Modern's faces in the pdf.metadata file (docs/configuration.md, \"The faces\")"
            + (f", and set fontsize: {size_for(*aaa)}pt there" if aaa else "") + ".")


def size_for(average, size):
    """The type's size, to the half point above, at which full lines that
    average average characters at size would hold no more than
    latexbuild.LINE_MOST, as a string: 13.5 for 86 at 12.5."""
    half = math.ceil(size * average / latexbuild.LINE_MOST * 2 - 1e-9) / 2
    return f"{half:g}"


def faces_said(lacking, meta, aaa, finished):
    """The run's warnings of the faces and of the lines: that the default's
    faces gave way to Latin Modern, where TeX lacked a file of theirs
    (lacking), and, on a page meant to meet WCAG 1.4.8 (AAA) whose full
    lines hold more than the criterion allows (aaa), that the PDF doesn't
    meet it: in the fallback's warning where the text's face is one that
    gave way, and otherwise in a warning of its own (line_warning), where
    LaTeX finished, since then the book's own face set the lines. A
    review found the fallback of a book's monospaced type blamed for the
    lines of a text face the book named."""
    text = any(field == "mainfont" for field, *_rest in defaults_of(meta)[0])
    said = [face_warning(lacking, meta, aaa if text else None)] if lacking else []
    if aaa and finished and not (lacking and text):
        said.append(line_warning(aaa))
    return said


def line_warning(aaa):
    """The run's warning that a page meant to meet WCAG 1.4.8 (AAA) holds
    more to a full line than the criterion allows, aaa (the average, the
    type's size), its faces being TeX's: a face a book names, say."""
    return (f"WARNING: The PDF's page is meant to meet WCAG 1.4.8 (AAA), but the text's "
            f"full lines hold about {aaa[0]:.0f} characters, more than the "
            f"{latexbuild.LINE_MOST} the criterion allows: at {size_for(*aaa)} points "
            f"(fontsize: {size_for(*aaa)}pt in the pdf.metadata file) they'd hold no more "
            f"than {latexbuild.LINE_MOST} (docs/configuration.md, \"WCAG 1.4.8 (AAA)\").")


def rescaled(options):
    """A face's options (a list of strings) for setting it again after the
    default's text face, with a scale last: the last one they give, or the
    template's own, MatchLowercase. fontspec keeps a face it has loaded
    with the same options at the size it worked out then, so a face set
    again as the template had set it kept Latin Modern's measure."""
    scales = [o for o in options if o.replace(" ", "").startswith("Scale=")]
    return options + (scales[-1:] or ["Scale=MatchLowercase"])


# Where figures are printed (pdf.figures): each placed H, where the text
# has it (in_place); floating, but not past the next section's heading
# (section); or where LaTeX floats it (float). Under each, a float's tags
# are where the text has it (latexbuild.FLOATS_HERE), not where it's
# printed: LaTeX's tagging had gathered them at the end of the document,
# a figure's that floated and a table's of the class float, which the
# writer sets in a table float under every placement; flushed when a
# section began, as section had them, they followed the section, in its
# chapter.
FIGURE_PLACEMENT = {
    "in_place": "\\usepackage{float}\\floatplacement{figure}{H}\n",
    "section": "\\usepackage[section]{placeins}\n",
    "float": "",
}

# A running head no wider than the line leaves beside the page number: the
# book class sets a chapter's or section's title there in one line, however
# long, and FINC 308's longest titles ran into the number and off the
# page's edge. A longer one is scaled down to fit. Wrapped around the
# kernel's mark commands, which every chapter and section mark goes
# through, whatever the class; a copy (\NewCommandCopy), since they're
# robust. An empty mark stays empty, as the kernel tells them apart
# (2e-right-nonempty). The head is an artifact, so its text is the
# reader's no matter its size. A line break in a title, \\ or \newline,
# star and space and all, is a space in the head, which is one line: it
# had set nothing there, and a chapter "Chapter one<br>second line" ran
# "CHAPTER ONESECOND LINE" across the top of its pages.
RUNNING_HEADS = r"""\RequirePackage{graphicx}
\makeatletter
\newsavebox\oer@headbox
\protected\def\oer@headcr{\@ifstar\oer@headcr@\oer@headcr@}
\def\oer@headcr@{\@ifnextchar[\oer@headcr@@{\unskip\space\ignorespaces}}
\def\oer@headcr@@[#1]{\unskip\space\ignorespaces}
\DeclareRobustCommand\oerfithead[1]{%
  \sbox\oer@headbox{\let\\\oer@headcr\let\newline\oer@headcr#1}%
  \ifdim\wd\oer@headbox>\dimexpr\textwidth-3em\relax
    \resizebox{\dimexpr\textwidth-3em\relax}{!}{\usebox\oer@headbox}%
  \else\usebox\oer@headbox\fi}
\NewCommandCopy\oer@markboth\markboth
\NewCommandCopy\oer@markright\markright
\ExplSyntaxOn
\cs_new:Npn \__oer_fit_mark:n #1
  { \tl_if_blank:nF {#1} { \exp_not:n { \oerfithead {#1} } } }
\DeclareRobustCommand*\markboth[2]
  { \exp_args:Nee \oer@markboth { \__oer_fit_mark:n {#1} } { \__oer_fit_mark:n {#2} } }
\DeclareRobustCommand*\markright[1]
  { \exp_args:Ne \oer@markright { \__oer_fit_mark:n {#1} } }
\ExplSyntaxOff
\makeatother
"""


def svg_images(blocks):
    """The SVG images the book holds."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Image" and node["c"][2][0].lower().split("?")[0].endswith(".svg"):
                found.append(node["c"][2][0])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(blocks)
    return found


def rendered_originals(blocks, base):
    """Each image a LaTeX book's reading made an SVG of a PDF or EPS image,
    or of a drawing, rendered/<path>.svg, pointed at the PDF its reading
    kept beside it, rendered/<path>.pdf (latexsource.convert_graphic and
    latexsource.render), the PDF a LaTeX build of the book includes, or
    the page LaTeX made of the drawing: its text text, which the SVG makes
    outlines, and its pictures as they are, which the SVG made into new
    ones, resampled. Only in a book a LaTeX source wrote, whose rendered/
    holds the reading's record. Returns how many."""
    import latexsource
    if not os.path.isfile(P(base).media(latexsource.RENDERED, ".rendered.json")):
        return 0
    count = [0]

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Image":
                target = node["c"][2]
                src = target[0]
                if src.startswith(latexsource.RENDERED + "/") and src.lower().endswith(".svg"):
                    pdf = src[:-4] + ".pdf"
                    if os.path.isfile(P(base).media(pdf)):
                        target[0] = pdf
                        count[0] += 1
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(blocks)
    return count[0]


def latex_problem():
    """Why the LuaLaTeX on the path can't tag a PDF, or None."""
    return latexbuild.latex_problem(lambda m: print(m, file=sys.stderr))


def raw_latex(text):
    return {"t": "RawBlock", "c": ["latex", text]}


def raw_inline(text):
    return {"t": "RawInline", "c": ["latex", text]}


# Where a file of the latex target begins, in the LaTeX the writer gives:
# the run's token and a name, or none for what the master keeps. The
# token is made fresh for each run (PdfAssembly.mark_token), so no page
# can write a mark: Pandoc writes a code block in no language as
# verbatim, each line as it is, and such a line that was a mark split the
# target there and named the file what followed was written to, at any
# path, since os.path.join keeps an absolute name whole (measured: a
# page's code wrote a .tex in a folder outside the project, at
# --no-sandbox). split_book reads only the run's marks, each naming a
# file file_name gave.
FILE_MARK = "%%TextbookImproverFile:%s:%s"


def file_mark_line(token):
    """The pattern of a line that is a mark of the run whose token this
    is, the name it gives its group."""
    return re.compile(r"^%TextbookImproverFile:" + re.escape(token) + r":(\S*)\n", re.M)


def split_book(text, own=None, token="", files_named=None):
    """The writer's one file as a master and a file per top-level entry:
    (master, {name: body}), split at the run's marks (token's). The master
    keeps the preamble, what stands between the entries (division
    commands, the contents), and an \\include for each file, in its
    place. A file named as the master, own, is named apart, own-text: a
    single LaTeX file's page has its name, as the book's identifier does
    when project.yaml gives none (book.tex's book), and the master was
    written over it and \\include-d itself. Raises ValueError for a mark
    naming a file that isn't one of files_named, where given."""
    mark_line = file_mark_line(token)
    names = set(mark_line.findall(text))
    if files_named is not None and not names - {""} <= set(files_named):
        raise ValueError("the LaTeX's marks name a file that isn't one of the book's: "
                         + ", ".join(sorted(repr(n) for n in names - {""} - set(files_named))[:3]))
    apart = (own or "") + "-text"
    while apart in names:
        apart += "-text"
    files, master, last, current = {}, [], 0, None
    for m in mark_line.finditer(text):
        piece = text[last:m.start()]
        if current:
            files[current] = files.get(current, "") + piece
        else:
            master.append(piece)
        current = m.group(1) or None
        if current and current == own:
            current = apart
        if current:
            master.append("\\include{%s}\n" % current)
        last = m.end()
    end = text.rfind("\\end{document}")
    if current and end > last:
        files[current] = files.get(current, "") + text[last:end]
        master.append(text[end:])
    else:
        master.append(text[last:])
    return "".join(master), files


def svg_to_pdf(blocks, base, out_dir):
    """Each SVG image made a PDF beside where it goes in out_dir, with
    rsvg-convert as Pandoc's own PDF route does, and the image pointed at
    it: the LaTeX writer gives an SVG \\includesvg, which needs Inkscape
    and takes no alt text. Returns how many, and the SVGs it couldn't."""
    made, failed = [0], []

    def walk(value):
        if isinstance(value, dict):
            if value.get("t") == "Image":
                target = value["c"][2]
                src = target[0]
                if src.lower().endswith(".svg") and "://" not in src:
                    pdf = os.path.splitext(src)[0] + ".pdf"
                    out = os.path.join(out_dir, pdf)
                    os.makedirs(os.path.dirname(out) or out_dir, exist_ok=True)
                    done = subprocess.run(["rsvg-convert", "-f", "pdf", "-o", out,
                                           P(base).referenced(src)],
                                          capture_output=True) \
                        if shutil.which("rsvg-convert") else None
                    if done is not None and done.returncode == 0:
                        target[0] = pdf
                        made[0] += 1
                    else:
                        failed.append(src)
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    walk(blocks)
    return made[0], failed


def copy_images(blocks, base, out_dir):
    """Every local image the book shows, copied to out_dir at its own
    relative path, so the folder builds on its own, but not a video or a
    sound, which the LaTeX has as its description. Returns how many."""
    count = [0]

    def walk(value):
        if isinstance(value, dict):
            if value.get("t") == "Image":
                src = value["c"][2][0]
                source = P(base).referenced(src)
                out = os.path.join(out_dir, src)
                if "://" not in src and os.path.isfile(source) \
                        and not os.path.exists(out) \
                        and not players.kind(value):
                    os.makedirs(os.path.dirname(out) or out_dir, exist_ok=True)
                    shutil.copy(source, out)
                    count[0] += 1
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    walk(blocks)
    return count[0]


def is_division(block):
    return (block.get("t") == "RawBlock"
            and block["c"][0] in ("latex", "tex")
            and " ".join(block["c"][1].split()) in DIVISIONS.values())


class PdfAssembly(Assembly):
    """The book as LaTeX wants it: numbers and the contents are LaTeX's,
    and a role is a division command."""

    def __init__(self, *args, title_page=None, book_title="",
                 divisions=True, toc_depth=2, mark_files=False, contents=True,
                 book_language=None, chapters=True, toc_color=None, toc_title=None,
                 numbers=False, **kwargs):
        super().__init__(*args, **kwargs)
        # The contents' link color (contents_color), as the template gives
        # its own contents; None for the links' own.
        self.toc_color = toc_color
        # The contents' name, toc-title's inlines (meta_inlines), as the
        # template gives its own contents; none for LaTeX's own name.
        self.toc_title = toc_title or []
        # The book's language, the PDF's: a page in another is a div in its
        # own (in_language), which pdf-target.lua tags.
        self.book_language = book_language
        # The book opens in the front matter (OPEN_FRONT): its title
        # page, and the contents when the template places them.
        self.division = "front"
        self.divisions = divisions
        self.toc_depth = toc_depth
        self.toc_placed = False
        # Whether the book has a contents page: not when the metadata
        # file says toc: false, which a generated contents page in
        # project.contents gives way to too (toc_dropped).
        self.contents = contents
        self.toc_dropped = False
        # The generated title page or verso that opens the book, the last
        # of them, which the contents follow where no generate: toc
        # places them; the template put them before the book's first page,
        # which was the title page.
        self.contents_after = None
        # The page made from the metadata file, when its title is the
        # book's: that title is the title block LaTeX draws, so the page
        # gets no heading of its own. A page whose title is its own --
        # a lone heading promoted to the title -- keeps it.
        self.title_page = title_page
        self.book_title = book_title
        self.mark_files = mark_files
        self.file_names = set()
        # The latex target's marks' token, made fresh, which no page knows.
        self.mark_token = secrets.token_hex(16) if mark_files else ""
        # Whether a generated page placed holds the production statement,
        # whose line of faces the preamble counts (colophon.FACES).
        self.production_placed = False
        # What generates the top-level entry before this one and this one,
        # for a verso after the title page (add_generated).
        self.previous_top = self.current_top = None
        # Whether the headings being placed are numbered, for a numbered
        # book in a class with no divisions of its own, whose text says so
        # where a role changes it (NUMBERS); None where nothing need be.
        self.numbers = True if numbers else None
        # The entry last placed at each depth, the groups around the next
        # one among them; and what generates the entry just placed inside
        # a group, which what follows doesn't share a page with (own_page).
        self.around = {}
        self.just_placed = None
        # The counters of a top-level entry's heading and of a page's under
        # it, for an edition that skips numbers (before_entry).
        self.counters = ("chapter", "section") if chapters else ("section", "subsection")

    def add_page(self, stem, title_override, depth, heading=True,
                 number=None):
        if stem == self.title_page and self.book_title and \
                page_title(load_page(self.base, stem), stem) == self.book_title:
            heading = False
        start = len(self.blocks)
        super().add_page(stem, title_override, depth, heading=heading,
                         number=number)
        # The source's own division commands were read into the roles
        # when the book was converted, and before_entry writes them from
        # the roles; the copies in the page would say them twice.
        self.blocks[start:] = [b for b in self.blocks[start:]
                               if not is_division(b)]
        # A group's opening page has the group's heading, which is its own
        # title, before it (add_tree).
        before = self.blocks[start - 1] if start else None
        if not heading and before and before.get("t") == "Header" \
                and before["c"][1][0] == page_id(stem):
            start -= 1
        self.in_language(stem, start)

    def add_single_page(self, stem, title_override):
        start = len(self.blocks)
        super().add_single_page(stem, title_override)
        self.in_language(stem, start)

    def in_language(self, stem, start):
        """The blocks from start, a page's, in a div with its language
        when it isn't the book's. pdf-target.lua tags the blocks between
        its headings in that language and the headings' words, so no
        section's element, which goes on past the div, takes it; and the
        LaTeX writer gives babel the div's language."""
        own = self.languages.get(stem)
        if own and self.book_language and not languages.same_tag(own, self.book_language) \
                and len(self.blocks) > start:
            self.blocks[start:] = [{"t": "Div", "c": [["", [], [["lang", own]]],
                                                      self.blocks[start:]]}]

    def before_entry(self, entry, depth):
        self.around[depth] = entry
        if depth == 1:
            self.previous_top, self.current_top = self.current_top, is_generated(entry)
        self.own_page(entry, depth)
        # For the latex target, each top-level entry is a file of its own,
        # and what comes between them (a division command, the contents)
        # stays in the master; marks say which is which.
        if depth == 1 and self.mark_files:
            self.blocks.append(raw_latex(FILE_MARK % (self.mark_token, "")))
        self._division(entry, depth)
        if depth == 1 and self.mark_files and not is_generated(entry):
            self.blocks.append(raw_latex(FILE_MARK % (self.mark_token, self.file_name(entry))))
        # An edition that skips numbers (keep_counts): the heading's
        # counter set to one less than its number, so LaTeX gives it the
        # number it has in the book, after the division command, since
        # \appendix sets the chapter's to none.
        count = getattr(entry, "latex_count", None)
        if count and depth <= len(self.counters):
            self.blocks.append(raw_latex("\\setcounter{%s}{%d}" % (self.counters[depth - 1],
                                                                    count - 1)))

    def own_page(self, entry, depth):
        """A generated page inside a group on a page of its own, as it has
        at the top level, where its heading, a chapter's, begins one: a
        title page, verso, or colophon begins a page, unless it's the
        group's first and so stands under the group's heading, and what
        follows one, or the contents, begins the next. The contents' own
        heading puts their name in the running heads, so the group's are
        set again after them. Nothing where the class has no chapters,
        whose top-level entries share pages too, and nothing in the latex
        target's source, which reads back as the book."""
        after, self.just_placed = self.just_placed, None
        if depth == 1 or self.mark_files or self.counters[0] != "chapter":
            return
        begins = is_generated(entry) in self.generated \
            and entry is not self.around[depth - 1][2][0]
        if not (begins or after):
            return
        self.blocks.append(raw_latex(TITLE_OPEN if is_generated(entry) == "title"
                                     else "\\clearpage"))
        if after == "toc":
            for level, mark in enumerate(("chaptermark", "sectionmark")[:depth - 1], 1):
                self.blocks.append({"t": "Plain", "c": [
                    raw_inline(f"\\{mark}{{"), *inlines(self.around[level][1]),
                    raw_inline("}")]})

    def file_name(self, entry):
        """A top-level entry's file, without .tex: a page's own stem, a
        group's first page's, or its title's; never two the same."""
        kind, a, b = entry
        stem = a if kind == "page" else next(
            (s for s in flatten_pages([entry]) if s), safe_stem(a) or "part")
        stem = safe_stem(stem) or "part"
        name, n = stem, 2
        while name in self.file_names:
            name, n = f"{stem}-{n}", n + 1
        self.file_names.add(name)
        return name

    def _division(self, entry, depth):
        # A generated contents page belongs to whatever division it sits
        # in; it has no role of its own to change it. A colophon is back
        # matter, as its type says, but for the latex target, which
        # writes none (add_generated).
        if depth != 1 or is_generated(entry) == "toc" or (is_generated(entry)
                                                          and self.mark_files):
            return
        role = role_of(entry)
        if self.numbers is not None and self.numbers != (role in ("main", "appendix")):
            self.numbers = not self.numbers
            self.blocks.append(raw_latex("\\OERNumbersOn" if self.numbers
                                         else "\\OERNumbersOff"))
        if role == self.division:
            return
        if self.divisions or role == "appendix":
            self.blocks.append(raw_latex(DIVISIONS[role]))
        self.division = role

    def add_generated(self, entry, depth):
        if entry.generate in colophon.KINDS:
            # Not in the latex target's source (mark_files), which reads
            # back as the book: a title page, a verso, or a colophon there
            # would come back a page of it, out of date.
            if not self.mark_files and entry.generate in self.generated:
                # A verso right after the title page is on its back, the
                # book class otherwise starting each on a right-hand page:
                # its openright off for the verso's heading alone
                # (VERSO_OPEN, VERSO_CLOSE).
                after_title = depth == 1 and entry.generate == "verso" \
                    and self.previous_top == "title" and "title" in self.generated
                if after_title:
                    self.blocks.append(raw_latex(VERSO_OPEN))
                start = len(self.blocks)
                super().add_generated(entry, depth)
                if entry.generate == "verso":
                    self.verso_unlisted(start, depth)
                if after_title:
                    self.blocks.append(raw_latex(VERSO_CLOSE))
                if entry.generate == "title":
                    # No page number on the title page, as on Pandoc's.
                    self.blocks.append(raw_latex("\\thispagestyle{empty}"))
                self.production_placed = self.production_placed or (
                    entry.generate in self.generated and "production" in colophon.parts(
                        entry.generate, self.placed))
                self.just_placed = entry.generate
        elif entry.generate == "toc" and not self.contents:
            self.toc_dropped = True
        elif entry.generate == "toc":
            self.blocks.append(self.contents_block())
            self.toc_placed = True
            self.just_placed = entry.generate
        if entry is self.contents_after and self.contents and not self.toc_placed:
            self.blocks.append(self.contents_block())
            self.toc_placed = True

    def verso_unlisted(self, start, depth):
        """The verso's heading, the block at start, out of the contents, as
        the title page's is, and still in the bookmarks: unlisted and
        unnumbered, and given a bookmark at its heading's level, hyperref's
        (a chapter's 0), which \\addcontentsline had made with its line in
        the contents."""
        block = self.blocks[start]
        if block.get("t") != "Header":
            return
        block["c"][1][1] = ["unnumbered", "unlisted"]
        level = depth - 1 if self.counters[0] == "chapter" else depth
        self.blocks.insert(start + 1, {"t": "Plain", "c": [
            raw_inline(f"\\pdfbookmark[{level}]{{"),
            {"t": "Str", "c": " ".join(stringify(block["c"][2]).split())},
            raw_inline("}{verso.bookmark}")]})

    def contents_block(self):
        """The contents, as the template writes its own: toc-title as their
        name, its inlines escaped by the writer as any text is, their
        links' color (contents_color), and their depth."""
        color = "" if self.toc_color is None \
            else f"\\hypersetup{{linkcolor={self.toc_color}}}"
        contents = raw_inline(f"{{{color}\\setcounter{{tocdepth}}{{{self.toc_depth}}}"
                              "\\tableofcontents}")
        if not self.toc_title:
            return {"t": "Plain", "c": [contents]}
        return {"t": "Plain", "c": [raw_inline("\\renewcommand*\\contentsname{"),
                                    *json.loads(json.dumps(self.toc_title)), raw_inline("}"),
                                    contents]}


# --------------------------------------------------------------------------
# metadata
# --------------------------------------------------------------------------

def meta_string(text):
    return {"t": "MetaString", "c": str(text)}


def meta_bool(value):
    return {"t": "MetaBool", "c": bool(value)}


def own_template(base, resolved):
    """The absolute path of the LaTeX template pdf.template names, or None;
    a path that doesn't exist stops the build."""
    setting = str(resolved["pdf.template"] or "").strip()
    if not setting:
        return None
    path = os.path.abspath(P(base).named(setting, setting="pdf.template"))
    if not os.path.isfile(path):
        sys.exit(f"pdf.template is set to {setting}, which does not exist "
                 f"(looked at {path}).")
    return path


# The page file's metadata, read once in a build, by its path: what's
# held to the page list below --trust-latex yes (trusted) is what the
# build takes (book_metadata), however the file changes meanwhile.
READ_PAGE_FILES = {}


def metadata_file(base, setting):
    """The metadata of the file pdf.metadata names, as Pandoc reads it: a
    copy of the build's one reading of it."""
    # Whole, since Pandoc runs in the book's folder: a path relative to a
    # folder given relative to where the build runs (-d book) had Pandoc
    # look for book/book/meta.yaml.
    path = os.path.abspath(P(base).named(setting, setting="pdf.metadata"))
    if not os.path.isfile(path):
        sys.exit(f"pdf.metadata is set to {setting}, which does not exist "
                 f"(looked at {path}).")
    if path not in READ_PAGE_FILES:
        READ_PAGE_FILES[path] = metadata_of(path, P(base).run_dir())
    return json.loads(json.dumps(READ_PAGE_FILES[path]))


def metadata_of(path, folder):
    """The metadata of a YAML file, or of a Markdown file's YAML block, by
    its full path, as Pandoc reads it in folder: the file pdf.metadata
    names, or the PDF target's default page, TextbookImprover's own, which
    no setting names."""
    # In Pandoc's sandbox, which reads the file given and nothing else, as
    # a check of a page file reads it (importpages.read_metadata_json).
    if path.lower().endswith((".yaml", ".yml")):
        command = [*pandocrun.PANDOC, "--sandbox", "-f", "markdown", "-t", "json",
                   "--metadata-file", path]
        stdin = ""
    else:
        command = [*pandocrun.PANDOC, "--sandbox", "-f", "markdown", "-t", "json", path]
        stdin = None
    result = pandocrun.captured(command, stdin, cwd=folder)
    if result.returncode != 0:
        sys.exit(projectpaths.lines(f"pandoc could not read {path}:",
                                    projectpaths.pandoc_said(result.stderr, command)))
    try:
        return pandocrun.loads(result.stdout).get("meta", {})
    except pandocrun.TooDeep:
        # The walks that write it out call themselves at each level.
        sys.exit(f"{path} nests more than {pandocrun.MAX_JSON_DEPTH} levels deep as Pandoc reads "
                 "it, deeper than a book's metadata nests and than this build reads.")


# A value LaTeX's XMP code reads as one in a language (pdfmanagement.ltx's
# \l__pdfmeta_xmp_lang_regex): a tag in brackets at its start.
XMP_LANGUAGE = re.compile(r"\[[A-Za-z-]+\]")


def xmp_text(value, language):
    """A setting's text as a hyperref key's value for LaTeX's XMP code: one
    line, its control characters out, since a blank line would end a
    paragraph, which the keys don't take; escaped as texremediate.escape
    does a key's, but for ^ and ~, which the XMP code wrote as
    \\textasciicircum's name, each its character, \\string's; and, where it
    starts with what the XMP code would read as a language's tag ([Draft]),
    the book's language's tag before it, so it's read as written."""
    import licenses
    import texremediate
    line = licenses.one_line(value)
    if not line:
        return ""
    escaped = texremediate.escape(line).replace(
        "\\textasciicircum{}", "\\string^").replace("\\textasciitilde{}", "\\string~")
    if XMP_LANGUAGE.match(escaped) and re.fullmatch(r"[A-Za-z-]+", language or ""):
        escaped = "[%s]%s" % (language, escaped)
    return escaped


def xmp_setup(project, own=None):
    """The book's facts as LaTeX's own XMP code takes them, through
    hyperref's keys (pdfmanagement.ltx): the title as dc:title and each
    author a dc:creator, in place of Pandoc's template's pdftitle and
    pdfauthor, which the code splits at a comma ("Principles, 3e" two
    titles) and which give every author as one (the document
    information's Author hyperref's, the names a comma apart, where
    Pandoc's had a semicolon); the subtitle as
    prism:subtitle; the publisher as dc:publisher; the PDF's own ISBN as
    dc:identifier, a urn:isbn:; the DOI as prism:doi; the address as
    prism:url; the release's date (project.published) as dc:date; the
    work as prism:aggregationType, book for a Book and other for the rest;
    the copyright line as dc:rights; and the license's deed as
    xmpRights:WebStatement. A value the code takes as a list, split at its
    commas, is braced whole. The title, the authors, and the subtitle are
    the metadata file's where it gives them (own), as Pandoc's template
    would take them, and an author-meta of its own is left to the
    template. Set as the document begins, once hyperref is
    loaded and after the template's keys, and only where
    \\DocumentMetadata loaded that code, which declares the keys. Each
    value is xmp_text's, the deed's address made of the characters a
    deed's address holds."""
    import licenses
    own = own or {}
    language = str(project.get("language") or "")
    keys = []

    def key(name, value, listed=False):
        text = xmp_text(value, language)
        if text:
            keys.append(("%s={{%s}}" if listed else "%s={%s}") % (name, text))
    own_title = own.get("title-meta") or own.get("title")
    key("pdftitle", meta_plain(own_title) if own_title else project.get("title"), listed=True)
    if "author" in own:
        names = [meta_plain(a) for a in meta_items(own["author"])]
    else:
        names = people.names(project.get("authors"))
    authors = [a for a in (xmp_text(n, language) for n in names) if a]
    if authors and "author-meta" not in own:
        keys.append("pdfauthor={%s}" % ",".join("{%s}" % a for a in authors))
    key("pdfsubtitle", meta_plain(own["subtitle"]) if "subtitle" in own
        else project.get("subtitle"))
    key("pdfpublisher", people.name(project.get("publisher")), listed=True)
    # An edition's own, project being its view of the book (editions.view).
    isbn = (project.get("isbn") or {}).get("pdf")
    # A URN's ISBN is its 13 digits, the setting's hyphens being for a
    # reader (the colophon).
    key("pdfidentifier", "urn:isbn:" + identifiers.isbn(isbn) if isbn else "")
    key("pdfdoi", project.get("doi"))
    key("pdfurl", project.get("url"))
    # The copyright line, and where some pages have a license of their
    # own, the book's "except where otherwise noted" after it, their
    # sentences being in the text (project.licenses).
    noted = licenses.exceptions(project.get("licenses"), project.get("license"))
    key("pdfcopyright", licenses.statement(project.get("copyright"), project.get("license"),
                                           project.get("published"), noted=True) if noted
        else licenses.copyright_line(project.get("copyright"), project.get("published")),
        listed=True)
    # The release's date as the XMP's dc:date, in the PDF date form the
    # code reads (D:YYYYMMDD), where it would otherwise be the build's.
    published = str(project.get("published") or "")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", published):
        keys.append("pdfdate={D:%s}" % published.replace("-", ""))
    found = licenses.known(project.get("license"))
    if found and re.fullmatch(r"[A-Za-z0-9:/._-]+", found[1]):
        keys.append("pdflicenseurl={%s}" % found[1])
    # The aggregation type PRISM names: book for a Book, other for every
    # other type of work (lib/worktypes.py).
    keys.append("pdfpubtype={%s}" % ("book" if (project.get("work_type") or "Book") == "Book"
                                     else "other"))
    return ("\\AtBeginDocument{\\IfDocumentMetadataTF{\\hypersetup{%s}}{}}\n"
            % ",".join(keys))


# A verso's heading on the back of the title page: the book class's
# openright, where it's on, off for that heading alone, so that it clears
# to the next page and not the next right-hand one. Written with \csname,
# since @ is no letter in the document, and nothing where the class has
# no openright.
VERSO_OPEN = ("\\expandafter\\ifx\\csname if@openright\\endcsname\\iftrue"
              "\\csname @openrightfalse\\endcsname"
              "\\gdef\\OERVersoOpened{\\csname @openrighttrue\\endcsname}"
              "\\else\\gdef\\OERVersoOpened{}\\fi")
VERSO_CLOSE = "\\OERVersoOpened"
# A title page after another page of its group: on a right-hand page where
# the class starts its chapters on one (openright), or else the next.
TITLE_OPEN = ("\\expandafter\\ifx\\csname if@openright\\endcsname\\iftrue"
              "\\cleardoublepage\\else\\clearpage\\fi")
# The generated pages that come before the heading of a group they open
# (before_groups). A colophon stays under its group's: it's at the end of
# the book, and the heading says so.
OPENING = frozenset(("title", "verso", "toc"))

# The labels of the people Pandoc's LaTeX title page names after the
# authors.
TITLE_LINES = (("adapters", "Adapted by"), ("editors", "Edited by"))


def title_lines(lines):
    """Lines of text as one field's inlines, a line break (\\\\) between
    each, LaTeX's own words escaped by the writer."""
    out = []
    for index, line in enumerate(lines):
        if index:
            out.append({"t": "RawInline", "c": ["latex", "\\\\"]})
        for at, word in enumerate(line.split()):
            if at:
                out.append({"t": "Space"})
            out.append({"t": "Str", "c": word})
    return {"t": "MetaInlines", "c": out}


def book_metadata(project, resolved, base, numbered, labeled=True):
    """project.yaml's facts, then this target's settings, then whatever
    the metadata file says, which wins. labeled: the title page's lines
    after the authors (TITLE_LINES), which the latex target, whose files
    read back as the book, leaves out, so that its date stays a date."""
    meta = {"title": meta_string(project["title"]),
            "lang": meta_string(project["language"]),
            # Inlines, not a MetaString: the writer decides whether the
            # class has chapters from stringify of this field, and
            # stringify finds no text in a MetaString (Shared.hs), so the
            # template would write \documentclass{book} over headings one
            # level too low.
            "documentclass": {"t": "MetaInlines",
                              "c": [{"t": "Str", "c": "book"}]}}
    # The authors' names alone: a PDF's author is its title page's and its
    # XMP's dc:creator, neither of which has a place for a role or an iD
    # (lib/people.py).
    authors = people.names(project.get("authors"))
    if authors:
        meta["author"] = {"t": "MetaList",
                          "c": [meta_string(a) for a in authors]}
    # The subtitle on the title page, after the title (Pandoc's template's
    # \subtitle), and the keywords as the PDF's (its pdfkeywords), each a
    # MetaString, which the writer escapes as LaTeX's text.
    subtitle = str(project.get("subtitle") or "").strip()
    if subtitle:
        meta["subtitle"] = meta_string(subtitle)
    keywords = [str(k).strip() for k in project.get("keywords") or [] if str(k).strip()]
    if keywords:
        meta["keywords"] = {"t": "MetaList", "c": [meta_string(k) for k in keywords]}
    # Pandoc's title page has no place for the adapters and the editors,
    # and says the release's date with no label: they go in its \date,
    # each a line, the date last as published, the metadata file's date
    # taking its place where it gives one (TITLE_LINES).
    lines = [label + " " + joined(people.names(project.get(key)))
             for key, label in TITLE_LINES if labeled and people.names(project.get(key))]
    if project.get("published"):
        lines.append(("Published " if labeled else "") + str(project["published"]))
    if lines:
        meta["date"] = title_lines(lines)
    standards = [str(s) for s in (resolved["pdf.standard"] or []) if str(s)]
    if standards:
        meta["pdfstandard"] = {"t": "MetaList",
                               "c": [meta_string(s) for s in standards]}
    meta["numbersections"] = meta_bool(numbered)
    meta["toc"] = meta_bool(True)
    # A LaTeX book's own layout, as its preamble gives it (latex_book):
    # its type size, paper, margins, line spacing, and paragraph indents,
    # where the default page would have its own. Any other book's is the
    # default page (pdf-layout.yaml). The metadata file still wins, a
    # field at a time, and the run says what of a LaTeX book's layout is
    # left.
    layout, colors = latex_book(base, resolved)
    if layout is None:
        if not os.path.isfile(DEFAULT_LAYOUT):
            sys.exit(f"The PDF target's default page, {DEFAULT_LAYOUT}, is missing; it comes "
                     "with TextbookImprover, and docs/configuration.md shows it whole.")
        page = metadata_of(DEFAULT_LAYOUT, HERE)
    else:
        page = {key: meta_value(value) for key, value in layout.items()}
    setting = str(resolved["pdf.metadata"] or "").strip()
    own = metadata_file(base, setting) if setting else {}
    # A type size or a paper the metadata file gives as a class option is
    # its choice, as its own fontsize or papersize would be, and replaces
    # the page's: the book class takes its options in the order it
    # declares them, not the order they're given, so the default's 12pt
    # had won over a file's 11pt, and its Letter over a file's a4paper. A
    # standard class takes 10pt, 11pt, and 12pt alone and ignores another
    # size, so there the option is the file's fontsize, set as one is
    # (scrextend, below).
    options = [o.strip() for o in
               ",".join(meta_plain(o) for o in meta_items(own.get("classoption"))).split(",")
               if o.strip()]
    sizes = [class_option_size(o) for o in options if class_option_size(o)]
    if "fontsize" not in own and sizes:
        if (meta_plain(own.get("documentclass")) or document_class(meta)) in STANDARD_CLASSES:
            own["fontsize"] = meta_string(sizes[-1])
            own["classoption"] = {"t": "MetaList", "c": [meta_string(o) for o in options
                                                         if not class_option_size(o)]}
        else:
            page.pop("fontsize", None)
    if "papersize" not in own and any(o.lower().endswith("paper")
                                      or o.lower().startswith("paper=") for o in options):
        page.pop("papersize", None)
    # And margins or line spacing the file's own LaTeX sets, which the
    # page's fields would load geometry or setspace for first: loaded
    # again with options of the file's, either stopped LaTeX ("Option
    # clash for package geometry"), and a spacing the file set was undone
    # by the page's \setstretch, which comes after it.
    own_tex = raw_tex(own.get("header-includes"))
    if "geometry" not in own and OWN_GEOMETRY.search(own_tex):
        page.pop("geometry", None)
    if "linestretch" not in own and OWN_SPACING.search(own_tex):
        page.pop("linestretch", None)
    meta.update(page)
    meta.update(own)
    if layout:
        carried = layout_words({k: v for k, v in layout.items()
                                if meta.get(k) == meta_value(v)})
        if carried:
            print("The LaTeX book's own layout, from its preamble: "
                  + "; ".join(carried) + ".", file=sys.stderr)
    if "toc-depth" not in meta:
        # pdf.toc_depth counts levels as the EPUB's contents do, an entry at
        # the top of project.contents being level 1, and the template hands
        # toc-depth to LaTeX's tocdepth, which counts a chapter as 0. So a
        # class with chapters takes one less, as Pandoc's writer gives its
        # own --toc-depth (Writers/LaTeX.hs), which a field set here skips:
        # at 2 a book's contents and bookmarks went three levels deep, a
        # page's subsections too (1,030 entries in Sociology's, 24 pages,
        # where its EPUB's contents have the 295 of two levels).
        depth = int(resolved["pdf.toc_depth"])
        if document_class(meta) in CHAPTER_CLASSES:
            depth -= 1
        meta["toc-depth"] = meta_string(depth)
    # Ours come after the author's, so the author's packages are loaded
    # first, but for a type size and the contents' depth, which come before
    # them; a list either way.
    includes = meta.get("header-includes")
    if includes is None:
        includes = {"t": "MetaList", "c": []}
    elif includes.get("t") != "MetaList":
        includes = {"t": "MetaList", "c": [includes]}
    authors = len(includes["c"])
    # The bookmarks go as deep as LaTeX's tocdepth when each is written
    # (hyperref's bookmarksdepth, unset), and Pandoc's template sets it
    # only where it writes the contents, inside $if(toc)$, as build-pdf's
    # own contents page does where project.contents places it: with toc:
    # false the class's own depth stood, and the bookmarks went a level
    # deeper than pdf.toc_depth says. Set from the start, ahead of the
    # author's LaTeX, which can still set its own; the contents set it
    # again to the same.
    depth = meta_plain(meta.get("toc-depth"))
    if re.fullmatch(r"-?\d+", depth):
        includes["c"].insert(0, {"t": "MetaBlocks", "c": [
            raw_latex("\\setcounter{tocdepth}{%s}\n" % depth)]})
    # The standards in effect, the metadata file's if it set them.
    claimed = meta.get("pdfstandard")
    claimed = [meta_plain(c) for c in claimed["c"]] if claimed and claimed.get("t") == "MetaList" \
        else ([meta_plain(claimed)] if claimed else [])
    # How far a block of code too wide for its line is set smaller before
    # its lines wrap (code_wrap), for the fit macros in HEADER.
    ours = ("\\ifdefined\\tagpdfsetup\n  \\tagpdfsetup{math/setup={%s}}\n\\fi\n"
            % math_setup(claimed, str(resolved["pdf.ua1_math"]))) \
        + latexbuild.code_wrap_latex(resolved["code_wrap"]) + HEADER
    # Picture mode in LaTeX's own fonts, where picture_paths is off: pict2e
    # only for a struck-out term (latexbuild.PICTURE_PATHS).
    if str(resolved["picture_paths"]) != "on":
        ours += latexbuild.PICTURE_FONTS
    if is_ua1(claimed):
        # LaTeX's own links, a footnote's mark among them, get no /Contents,
        # which PDF/UA-1 requires of every link (7.18.5); a footnote mark
        # isn't made a link. (The template loads hyperref after this.)
        ours += "\\PassOptionsToPackage{hyperfootnotes=false}{hyperref}\n" + UA1_LINKS
    ours += latexbuild.FLOATS_HERE + FIGURE_PLACEMENT[str(resolved["pdf.figures"])]
    ours += RUNNING_HEADS
    # The default page's link color (bin/pdf-layout.yaml), oerlink, where
    # links are colored: a color the book's own LaTeX defines by that name
    # comes first and is kept.
    if template_set(meta.get("colorlinks")):
        ours += LINK_COLOR
    # A type size the class doesn't have, whose option the class would
    # ignore, leaving the type 10pt: set through scrextend, ahead of the
    # author's packages, as the class's option would be. In lowercase, as
    # the class names its options, which it matches letter for letter:
    # 12PT had left the type 10pt.
    size = meta_plain(meta.get("fontsize")).replace(" ", "").lower()
    if TYPE_SIZE.fullmatch(size):
        meta["fontsize"] = meta_string(size)
    if document_class(meta) in STANDARD_CLASSES and TYPE_SIZE.fullmatch(size) \
            and size not in CLASS_SIZES:
        del meta["fontsize"]
        includes["c"].insert(0, {"t": "MetaBlocks", "c": [raw_latex(SIZE_PACKAGE % size)]})
    if document_class(meta) in STANDARD_CLASSES:
        ours += PAGE_NUMBER_ROOM
    # Ragged right, as the default page has it, unless the metadata file
    # says false.
    if meta_truth(meta.pop("ragged-right", None)):
        ours += RAGGED_RIGHT
    # TextbookImprover's own fields for the space between paragraphs and
    # the spacing of footnotes and captions, which the page for WCAG 1.4.8
    # sets (bin/pdf-layout-wcag-aaa.yaml), each written here from a value
    # held to its form at every level, so a page that sets them holds no
    # LaTeX, and is taken below --trust-latex yes.
    ours += own_spacing(meta.pop("paragraph-space", None), meta.pop("note-spacing", None))
    # And its links underlined, a cue besides their color.
    if meta_truth(meta.pop("underline-links", None)):
        ours += latexbuild.LINK_LINES
    # A page meant to meet WCAG 1.4.8 (AAA), as the metadata file says
    # (wcag-aaa, bin/pdf-layout-wcag-aaa.yaml): its lines measured
    # (latexbuild.LINE_LENGTH), and the run warns where they're too long.
    if meta_truth(meta.get("wcag-aaa")):
        ours += latexbuild.LINE_LENGTH
    # The footer setting at the foot of every page, its words alone
    # (pagefooter: LaTeX's tagging marks the foot an artifact).
    ours += pagefooter.latex_preamble(resolved["footer"], base)
    ours += xmp_setup(project, own)
    # The template loads amssymb before unicode-math, which leaves the
    # names unicode-math lacks drawn as control characters.
    ours += "\\ifdefined\\directlua\n" + latexbuild.UM_ALIASES + "\\fi\n"
    # A highlighted code block's spaces as characters (Pandoc's macros come
    # before these, and define Highlighting when there's highlighted code).
    ours += ("\\ifdefined\\directlua\\ifdefined\\Highlighting\n" + latexbuild.CODE_SPACES
             + "\\fi\\fi\n")
    # A LaTeX book's own colors (latex_book): a formula keeps its TeX as
    # the book wrote it, \color{redcards} and all, and LaTeX stops on a
    # color nothing defines (OpenIntro Statistics).
    if colors:
        ours += ("\\RequirePackage{xcolor}\n\\makeatletter\n"
                 + "\n".join(guarded_color(c) for c in colors)
                 + "\n\\makeatother\n")
    faces = [default_faces(meta)]

    def given(field):
        """The options the metadata gives the field's face, as the template
        writes them (written, raw_face_fields)."""
        value = meta.get(field + "options")
        value = value["c"] if value and value.get("t") == "MetaList" \
            else [value] if value else []
        return [written(o) for o in value if isinstance(o, dict) and written(o)]
    for field, command, _plex, _latin in FAMILIES:
        if not named(meta, field):
            continue
        name = written(meta[field])
        if field + "fallback" not in meta:
            # Set again, as the template set it, with the fallbacks: for
            # the text's face, babel's too, which the template gives the
            # language the book is in, and which is the one the text gets.
            options = ",".join(given(field) + [fallback_of(field, name)])
            faces.append(f"{command}{{{name}}}[{options}]\n")
            if field == "mainfont":
                faces.append(f"\\ifdefined\\babelfont\\babelfont{{rm}}[{options}]{{{name}}}\\fi\n")
        elif not named(meta, "mainfont"):
            # Set again with its own fallbacks after the default's text
            # face, with its scale (rescaled), as the formulas' face is
            # below: set again as the template had set it, it kept Latin
            # Modern's measure (the PDF suite's preamble book).
            options = ",".join(rescaled(given(field))
                               + [f"RawFeature={{fallback={field}fallback}}"])
            faces.append(f"{command}{{{name}}}[{options}]\n")
    if named(meta, "mathfont"):
        # A math font the file names is set here, not by the template,
        # whose \setmathfont stops LaTeX where TeX lacks the font, so that
        # TeX can be asked whether it has it first (math_font_latex); where
        # it hasn't, or the font has no math table, formulas are set in
        # Latin Modern Math, as where the file names none, and the run says
        # why (math_font_said). The template would also set it before the
        # default's text face, which default_faces sets, scaled to the
        # text's small letters as they are then, lmodern's Latin Modern:
        # IBM Plex Math named alone was set a sixth smaller than Plex Serif
        # (9.99 points to 11.96, a separate review's measure). After it,
        # with its scale (rescaled), it's scaled to the text's.
        options = given("mathfont")
        if not named(meta, "mainfont"):
            options = rescaled(options)
        name = written(meta.pop("mathfont"))
        meta.pop("mathfontoptions", None)
        meta[MATH_NAMED] = meta_string(name)
        faces.append(math_font_latex(name, options))
    if any(faces) and OWN_MATH_FONT.search(own_tex):
        # Ahead of the metadata file's own LaTeX where it sets a math font,
        # as a range of symbols from another font, which unicode-math takes
        # only after the main math font: after it, the main math font, the
        # one the file names, which the template had set before it, or the
        # default's, LaTeX stopped ("No main maths font has been set up
        # yet", a review), and a main math font it set was replaced. The
        # faces with it, since it's scaled to the text's.
        includes["c"].insert(len(includes["c"]) - authors, {"t": "MetaBlocks", "c": [
            raw_latex(FALLBACK + "".join(faces))]})
    elif any(faces):
        ours += FALLBACK + "".join(faces)
    divisions = document_class(meta) in FRONTMATTER_CLASSES
    if template_set(meta.get("numbersections")):
        ours += NUMBERS + (NUMBERS_BY_DIVISION if divisions else "")
    if divisions:
        meta["has-frontmatter"] = meta_bool(False)
        ours += OPEN_FRONT
    # A heading below a subsection is run in to the text that follows it in
    # the standard classes, and one followed by another heading instead, as
    # a page that opens with nested headings and no text between them is,
    # leaves LaTeX's paragraph tagging one paragraph short: "The number of
    # automatic begin (7286) and end (7285)" in DCIC, which stopped its PDF.
    # The template's block-headings puts each such heading on its own line,
    # and a metadata file can still say otherwise.
    if "block-headings" not in meta:
        meta["block-headings"] = meta_bool(True)
    includes["c"].append({"t": "MetaBlocks", "c": [raw_latex(ours)]})
    meta["header-includes"] = includes
    return meta


COLORLET = re.compile(r"\\colorlet\s*(?:\[" + _OPTION + r"\])?\s*\{[^{}]*\}\s*(?:\[" + _OPTION
                      + r"\])?"
                      r"\s*\{([^{}]*)\}")


def guarded_color(statement):
    """A book's color statement for the PDF from its pages, a \\colorlet
    made only when each color it's made of is defined: one a book defines
    in a style file of its own isn't among the statements convert.py
    passes on, and xcolor stopped on it ("Undefined color `brand'") where
    the book itself builds."""
    m = COLORLET.match(statement.strip())
    if not m:
        return statement
    names = [p.strip().lstrip("-") for p in m.group(1).split("!")]
    for name in reversed([n for n in names if n and not re.fullmatch(r"[\d.]+", n)]):
        statement = "\\@ifundefinedcolor{%s}{}{%s}" % (name, statement)
    return statement


def own_spacing(space, spacing):
    """The LaTeX for the page file's paragraph-space, the space between
    paragraphs, which stretches by 2pt as parskip's does, and its
    note-spacing, footnotes' and captions' line spacing (setspace's
    \\SetSinglespace, setspace loaded where linestretch hasn't): each a
    value of Pandoc's metadata, or None. A value not of its form stops the
    build, saying the form (latextrust.page_form)."""
    out = ""
    for field, value in (("paragraph-space", space), ("note-spacing", spacing)):
        if value is None or not meta_plain(value):
            continue
        form = latextrust.page_form(field, value)
        if form:
            sys.exit(f"The pdf.metadata file's {field} is {latextrust.meta_shown(value)}, "
                     f"which isn't {form}. The PDF wasn't built, and an earlier one is as it "
                     "was.")
        words = meta_plain(value)
        out += ("\\setlength{\\parskip}{%s plus 2pt}\n" % words if field == "paragraph-space"
                else "\\usepackage{setspace}\n\\SetSinglespace{%s}\n" % words)
    return out


def meta_value(value):
    """A JSON value as Pandoc's metadata: a list, a flag, or a string."""
    if isinstance(value, list):
        return {"t": "MetaList", "c": [meta_value(v) for v in value]}
    if isinstance(value, bool):
        return meta_bool(value)
    return meta_string(value)


def latex_book(base, resolved):
    """A LaTeX book's own page and colors: (the layout its preamble gives
    its pages, as Pandoc's variables, {} when it says nothing of them, or
    None for a book of any other source; its color statements, a line
    each). convert.py passes them (BOOK_LATEX_LAYOUT, JSON, and
    BOOK_LATEX_COLORS); run on its own, --latex-only say, the script
    read neither, and wrote the default page and none of the book's
    colors, on which LaTeX can stop. So it reads them as convert.py does,
    from the masters latex.main chooses (latexsource.book_page)."""
    text = os.environ.get("BOOK_LATEX_LAYOUT")
    if text is not None:
        try:
            layout = json.loads(text or "{}")
        except ValueError:
            layout = {}
        return (layout if isinstance(layout, dict) else {},
                [c for c in os.environ.get("BOOK_LATEX_COLORS", "").splitlines()
                 if c.strip()])
    import latexsource
    main = [str(entry).strip() for entry in (resolved["latex.main"] or [])
            if str(entry).strip()]
    try:
        masters, _ = latexsource.chosen_masters(base, main)
        pages = [latexsource.book_page(base, master) for master in masters]
    except OSError:
        pages = []
    if not pages:
        return None, []
    colors = []
    for _, statements in pages:
        for statement in statements:
            if statement not in colors:
                colors.append(statement)
    # A statement a line, as convert.py passes them.
    return pages[0][0], [" ".join(c.split()) for c in colors]


def layout_words(layout):
    """What a book's layout carries over, in words, for the log."""
    words = []
    if layout.get("fontsize"):
        words.append(f"{layout['fontsize']} type")
    if layout.get("papersize"):
        words.append(f"{layout['papersize']} paper")
    if layout.get("geometry"):
        words.append("geometry's " + ", ".join(layout["geometry"]))
    options = layout.get("classoption") or []
    sides = [o for o in options if o not in ("dvipsnames", "svgnames", "x11names")]
    if sides:
        words.append(", ".join(sides))
    if len(sides) < len(options):
        words.append("xcolor's " + ", ".join(o for o in options if o not in sides)
                     + " colors")
    if layout.get("linestretch"):
        words.append(f"line spacing {layout['linestretch']}")
    if layout.get("indent"):
        words.append("indented paragraphs")
    return words


def meta_items(value):
    """A metadata field's items: a list's, or the field itself, or none."""
    if not value:
        return []
    return value["c"] if value.get("t") == "MetaList" else [value]


def class_option_size(option):
    """The type size a class option names, 13.5pt or KOMA-Script's
    fontsize=13.5pt, in lowercase, or None."""
    size = option.replace(" ", "").lower()
    if size.startswith("fontsize="):
        size = size[len("fontsize="):]
    return size if TYPE_SIZE.fullmatch(size) else None


def raw_tex(value):
    """The LaTeX a metadata field holds as raw TeX, or as a string, its
    comments left out."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") in ("RawBlock", "RawInline") and isinstance(node.get("c"), list):
                if str(node["c"][0]).lower() in ("latex", "tex"):
                    found.append(str(node["c"][1]))
                return
            if node.get("t") == "MetaString":
                found.append(str(node.get("c", "")))
                return
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(value)
    return "\n".join(re.sub(r"(?<!\\)%.*", "", line)
                     for text in found for line in text.splitlines())


def meta_plain(value):
    """A metadata field's text, whichever form it has."""
    if not value:
        return ""
    if value.get("t") == "MetaString":
        return " ".join(str(value["c"]).split())
    return " ".join(stringify(value.get("c", [])).split())


def document_class(meta):
    return meta_plain(meta.get("documentclass"))


def meta_truth(value):
    """Whether a metadata field is set true: YAML's true, or a word that
    says so."""
    if not value:
        return False
    if value.get("t") == "MetaBool":
        return bool(value["c"])
    return meta_plain(value).lower() in ("true", "yes", "on")


def template_set(value):
    """Whether Pandoc's template takes a field as set ($if(...)$): any
    value but false or nothing, so `colorlinks: no` is set, YAML 1.2
    reading no as a word (docs/configuration.md)."""
    if not value:
        return False
    if value.get("t") == "MetaBool":
        return bool(value["c"])
    if value.get("t") in ("MetaList", "MetaMap"):
        return bool(value.get("c"))
    return bool(meta_plain(value))


def meta_inlines(value):
    """A metadata field as the inlines the writer gives a template for it,
    which it escapes as text: its own inlines, or its text's."""
    if not value:
        return []
    if value.get("t") == "MetaInlines":
        return json.loads(json.dumps(value["c"]))
    text = meta_plain(value)
    return [{"t": "Str", "c": text}] if text else []


def contents_color(meta):
    """The color the contents' links take, as Pandoc's template gives its
    own contents (\\hypersetup{linkcolor=$toccolor$} before
    \\tableofcontents, where links are colored and toccolor is set): the
    toccolor, or None where links aren't colored or it's unset, the
    contents' links then in the links' color. A toccolor that isn't a
    color's name is left out, with a word."""
    if not template_set(meta.get("colorlinks")):
        return None
    color = meta_plain(meta.get("toccolor"))
    if not color:
        return None
    if not COLOR_NAME.fullmatch(color):
        print(f"toccolor: {projectpaths.shown(color)} isn't the name of a color, so the "
              "contents' links are in the links' color.", file=sys.stderr)
        return None
    return color


def count_math(blocks):
    """How many equations the book holds."""
    found = [0]

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Math":
                found[0] += 1
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(blocks)
    return found[0]


def captioned_tables(blocks):
    """For each table in the book, in order, whether it has a caption. Not
    a layout table, which pdf-target.lua tags as a division of paragraphs,
    so the PDF has no Table for it; a table inside one is a table."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Table" and not any(
                    k == "role" and v in ("presentation", "none")
                    for k, v in node["c"][0][2]):
                found.append(bool(node["c"][1][1]))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(blocks)
    return found


def repair(path, resolved, blocks):
    """The repairs after LaTeX that the target's settings ask for, on a
    tagged PDF. One built to no PDF/UA standard isn't tagged, so has no
    tags to repair; the retagging had stopped the run on it."""
    if not pdfretag.tagged(path):
        return
    if resolved["pdf.repair_captions"]:
        repair_tables(path, blocks)
    if resolved["pdf.remove_empty_paragraphs"]:
        remove_empty_paragraphs(path)
    if pdfheadings.pikepdf is not None:
        pdfheadings.plain_from(path)


def repair_tables(path, blocks):
    """pdf.repair_captions, after LaTeX: see lib/pdfretag.py."""
    if pdfretag.pikepdf is None:
        return
    captioned = captioned_tables(blocks)
    counts = pdfretag.retag(path, captioned)
    if not counts["matched"]:
        print(f"WARNING: the PDF's tables don't line up with the book's "
              f"{len(captioned)}, so no caption was retagged.", file=sys.stderr)
        return
    print(f"Table captions retagged: {counts['captions']} of "
          f"{sum(captioned)}; {counts['artifacts']} empty repeated head(s) "
          "taken out of their tables"
          + (f", {counts['artifacts_left']} with content left in"
             if counts["artifacts_left"] else "") + ".", file=sys.stderr)


def remove_empty_paragraphs(path):
    """pdf.remove_empty_paragraphs, after the captions: see
    lib/pdfparagraphs.py."""
    count = pdfparagraphs.remove_from(path)
    if count is None:
        print("WARNING: the PDF's parent tree isn't the flat array LaTeX "
              "writes, so its empty paragraph elements were left.", file=sys.stderr)
    else:
        print(f"Empty paragraph elements removed: {count}.", file=sys.stderr)


def keep_counts(tree, counted, depth=1):
    """The numbers number_tree gave a tree taken off its entries, which the
    PDF doesn't write into a title, LaTeX numbering its headings; where
    an edition skips some (counted), each kept as the count its heading's
    counter is set to (PdfAssembly.before_entry): a top-level entry's,
    and a page's under it, numbered N.k. A group's opening page has the
    group's number and its heading."""
    for entry in tree:
        number = entry.number
        entry.latex_count = number_value(number) if counted and number \
            and str(number).count(".") == depth - 1 else None
        entry.number = None
        if entry[0] == "group":
            keep_counts(entry[2], counted, depth + 1)


def output_name(resolved, project, target):
    """<identifier>.pdf unless the target names a file: the identifier of
    the edition project describes (editions.view). The extension is added to a
    filename given without one, and always to an identifier, which may
    end in anything (org.example.pdf is a fine identifier)."""
    name = str(resolved["filename"] or "").strip()
    if name:
        return name if name.lower().endswith(".pdf") else name + ".pdf"
    return (project["identifier"] or target) + ".pdf"


def pdf_targets(schema, project_schema, documents, requested, allow_unknown):
    return targets_of(schema, project_schema, documents, requested,
                      allow_unknown, "pdf")


# --------------------------------------------------------------------------

# The PDF filter lays a table out by counts (pdf-target.lua): of each
# column's longest word and longest line, and of the line. They're reckoned
# in ems of the book's own page and faces where LuaLaTeX can measure them
# (measure_page): a document of the book's metadata, its preamble the
# book's, which sets nothing but bin/measure-page.lua's measures of the
# line, the faces, and count-formulas.txt's formulas, whose widths the
# filter divides its counts of them by. The counts had been in characters
# of the book class's page, 70 to a line of 10-point type, where the
# default's page, 12-point IBM Plex Serif on 6.5 inches, holds about 84:
# a table whose longest words fit its line was taken for one wider than
# it, and set smaller to fit (2026-10-29: tables, like anything else,
# aren't to be made smaller than they need to be, which works against
# accessibility). OER_MEASURES set before the run is used as it is, and
# none counts in characters, as the PDF suite's fit book does, whose cases
# are set for them. Where the page can't be measured, the counts are in
# characters, and the run warns why (unmeasured_warning).
COUNT_FORMULAS = os.path.join(HERE, "count-formulas.txt")
MEASURE_PAGE = os.path.join(HERE, "measure-page.lua")
# The lists measured, one inside another, in a minipage, as the writer sets
# a table's cell that holds a list: their margins at each depth LaTeX
# allows, itemize's four and then enumerate's.
LIST_DEPTHS = ("itemize",) * 4 + ("enumerate",) * 2
# A note's mark as LaTeX sets it, \@makefnmark, \@thefnmark set as
# \footnotemark sets it: for each of the first nine notes as the book
# numbers them, \thefootnote, and for each digit alone and twice, a
# digit's advance in a mark of more. The counts had taken a mark for two
# digits of IBM Plex Serif at 12 points, 0.8 of an em, in any face, and
# for any number of digits or symbols. And whether a chapter the book
# numbers starts its notes from 1 again (measure-page.lua's notes), which
# the filter counts each table's notes' numbers by.
NOTE_MARKS = (
    # The front matter's headings have no number (NUMBERS), and the chapters
    # asked about are the main matter's.
    "\\ifdefined\\OERNumbersOn\\OERNumbersOn\\fi"
    "\\directlua{oer_measure.notes()}\\makeatletter{\\normalfont"
    + "".join("\\setcounter{footnote}{%d}\\protected@xdef\\@thefnmark{\\thefootnote}"
              "\\setbox0\\hbox{\\@makefnmark}\\directlua{oer_measure.note(\\number\\wd0)}"
              % n for n in range(1, 10))
    + "".join("\\gdef\\@thefnmark{%d}\\setbox0\\hbox{\\@makefnmark}"
              "\\gdef\\@thefnmark{%d%d}\\setbox2\\hbox{\\@makefnmark}"
              "\\directlua{oer_measure.notedigit(\\number\\wd0, \\number\\wd2)}"
              % (d, d, d) for d in range(10))
    + "\\setcounter{footnote}{0}}\\makeatother\n")


def measure_page(document, filters, environment, base, trust="yes"):
    """(OER_MEASURES for the PDF filter, as bin/measure-page.lua writes it,
    None): the book's page and faces, measured by LuaLaTeX on a document of
    the book's metadata (document's) that sets count-formulas.txt's
    formulas, run in the book's folder, base, as Pandoc runs LaTeX, so that
    a file the metadata's LaTeX reads or a font its options give a Path
    is found; or (None, why they couldn't be measured), and the filter
    counts in characters, as before. Run in a folder of its own, the
    measuring stopped where the book's PDF built, on a header-includes'
    \\input{macros.tex} (a review). Below --trust-latex yes (trust), where
    the book supplies none of that, it runs in a folder of its own, as the
    book's own run does (latexbuild.own_run)."""
    if not (os.path.isfile(COUNT_FORMULAS) and os.path.isfile(MEASURE_PAGE)):
        return None, ("its files, bin/measure-page.lua and bin/count-formulas.txt, aren't "
                      "both installed")
    with open(COUNT_FORMULAS, encoding="utf-8") as fh:
        formulas = [line.strip() for line in fh if line.strip()]
    # The script and where it writes, by the environment, so that a path
    # isn't read as TeX.
    body = ("\\directlua{dofile(os.getenv(\"OER_MEASURE_LUA\"))}\n"
            "{\\normalfont\\directlua{oer_measure.text(\\number\\linewidth, "
            "\\number\\tabcolsep)}}\n"
            "{\\normalfont\\ttfamily\\directlua{oer_measure.mono()}}\n"
            "{\\normalfont\\bfseries\\directlua{oer_measure.bold()}}\n"
            "{\\normalfont\\begin{minipage}{\\linewidth}"
            "\\begin{description}\\item[]\\directlua{oer_measure.labelsep(\\number\\labelsep)}"
            "\\end{description}"
            + "".join("\\begin{" + name + "}\\item\\directlua{oer_measure.list(\\number\\hsize, "
                      "\\number\\linewidth)}" for name in LIST_DEPTHS)
            + "".join("\\end{" + name + "}" for name in reversed(LIST_DEPTHS))
            + "\\end{minipage}}\n"
            + NOTE_MARKS
            + "".join("\\setbox0\\hbox{\\(" + tex + "\\)}"
                      "\\directlua{oer_measure.formula(\\number\\wd0)}\n" for tex in formulas)
            + "\\directlua{oer_measure.report(os.getenv(\"OER_MEASURE_OUT\"))}\n")
    meta = {key: value for key, value in document["meta"].items()
            if key not in ("title", "title-meta", "author", "date", "subtitle")}
    meta["toc"] = meta_bool(False)
    probe = {"pandoc-api-version": document["pandoc-api-version"], "meta": meta,
             "blocks": [{"t": "RawBlock", "c": ["latex", body]}]}
    work = projectpaths.mkdtemp(prefix="measure-page-")
    try:
        source = os.path.join(work, "measure.json")
        with open(source, "w", encoding="utf-8") as fh:
            json.dump(probe, fh)
        latex = subprocess.run([*pandocrun.PANDOC, "-f", "json", "-t", "latex", "-s", source,
                                "-o", os.path.join(work, "measure.tex")] + filters,
                               cwd=P(base).run_dir(), env=environment, capture_output=True, text=True)
        if latex.returncode:
            return None, "Pandoc couldn't write its LaTeX: " + (
                latex.stderr.strip().splitlines() or ["no reason given"])[-1]
        shutil.copy(MEASURE_PAGE, work)
        out = os.path.join(work, "measure-page.txt")
        # With the sources on TeX's search paths where they aren't the
        # folder it runs in, as the book's own build has them; below yes,
        # in a folder of its own and none of the book's.
        cwd, env = (P(base).run_dir(), P(base).tex_env(environment)) if trust == "yes" \
            else latexbuild.own_run(environment, work)
        try:
            done = subprocess.run(
                [ENGINE, *latextrust.engine_options(trust), "-interaction=nonstopmode",
                 "-halt-on-error", "-output-directory", work,
                 os.path.join(work, "measure.tex")],
                cwd=cwd, env=dict(
                    env, OER_MEASURE_LUA=os.path.join(work, "measure-page.lua"),
                    OER_MEASURE_OUT=out),
                capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL,
                timeout=600)
        except OSError:
            return None, f"{ENGINE} isn't installed"
        except subprocess.TimeoutExpired:
            return None, f"{ENGINE} took more than ten minutes"
        try:
            with open(out, encoding="utf-8") as fh:
                said = fh.read().strip()
        except OSError:
            errors = latexbuild.first_errors(done.stdout, 1)
            return None, (f"{ENGINE} stopped on a document of the book's metadata and "
                          "preamble: " + (errors[0].splitlines()[0].strip() if errors
                                          else "it said nothing of why"))
        problem = measures_problem(said, len(formulas))
        if problem:
            return None, f"{ENGINE} didn't measure all of {problem}"
        return said, None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def measures_problem(said, formulas=None):
    """What OER_MEASURES, said, doesn't give all of that the PDF filter
    reads, or None: the page's measures, each a number more than none; 95
    characters' widths, and in bold; a list's margins at each of its
    depths, and its label space; a note's mark, more than none, and a
    digit's advance in it, none or more (a book's own \\@makefnmark can set
    every mark in a box of one width); and the formulas' widths, as many as
    count-formulas.txt has where formulas says so. The filter, given less,
    counts in characters, without a word: OER_MEASURES set before the run,
    as an earlier version of the measuring wrote it, had done that (a
    review)."""
    found = dict(part.split("=", 1) for part in said.split(";") if "=" in part)

    def numbers(key):
        try:
            return [float(v) for v in found.get(key, "").split(",") if v.strip()]
        except ValueError:
            return []
    if not all(len(numbers(key)) == 1 and numbers(key)[0] > 0
               for key in ("line", "gap", "lower", "space", "mono", "points")):
        return "the page's line, its space between columns, and its faces' widths"
    if len(numbers("chars")) != 95 or len(numbers("bold")) != 95:
        return "the widths of the text face's characters and of its bold"
    if len(numbers("lists")) != len(LIST_DEPTHS) or len(numbers("labelsep")) != 1:
        return "a list's margins at its depths and its label space"
    note = numbers("note")
    if len(note) != 2 or note[0] <= 0 or note[1] < 0:
        return "a note's mark"
    widths = numbers("math")
    if not widths or (formulas is not None and len(widths) != formulas):
        return "count-formulas.txt's formulas"
    return None


def given_measures():
    """(OER_MEASURES as set before the run, None), where it's none or
    holds what the PDF filter reads; else (None, why not), which the run
    warns of."""
    given = os.environ["OER_MEASURES"]
    if given == "none":
        return None, None
    problem = measures_problem(given)
    if problem:
        return None, f"OER_MEASURES, set before the run, doesn't give all of {problem}"
    return given, None


def unmeasured_warning(why):
    """The run's warning that the book's page and faces couldn't be
    measured (measure_page), and why."""
    return ("WARNING: The book's page and faces couldn't be measured for its tables, so "
            "their columns are counted in characters, 70 to a line, as for the book class's "
            "10-point type, which can set a table smaller than it needs to be: "
            + why.rstrip(".") + ".")


def latex_said(log_path):
    """(what LaTeX's last run said, the LaTeX it read) from Pandoc's JSON
    log of a PDF build (--log), its makePDF messages; empty when the log
    has neither."""
    try:
        with open(log_path, encoding="utf-8") as fh:
            messages = json.load(fh)
    except (OSError, ValueError):
        return "", ""
    said = source = ""
    for message in messages:
        if message.get("type") != "MakePDFInfo":
            continue
        if message.get("description") == "LaTeX output":
            said = message.get("contents") or ""
        elif message.get("description") == "Source:":
            source = message.get("contents") or ""
    return said, source


# The plain writer's warning of a formula, or of a part of one, it can't
# write as text, as the PDF filter's calls give it for a heading's
# bookmark (pdf-target.lua, bookmarks; math-text.lua), which says the
# formula is rendered as TeX, when the page sets it and only the bookmark
# has its TeX. Where texmath can't read the TeX, a command it doesn't
# know, the line ends with a colon, and texmath's reason follows on lines
# of their own; Pandoc indents each line of a warning after its first two
# spaces, a formula's own second line among them (showLogMessage,
# Logging.hs; logOutput, Class/IO.hs; 3.9, 3.12.1, and 3.13).
BOOKMARK_WARNING = "[WARNING] Could not convert TeX math {}, rendering as TeX\n"


def bookmark_said(stderr, record_path, where="the PDF's bookmarks"):
    """(Pandoc's stderr without the plain writer's warnings of the
    formulas in headings, or of their parts, the PDF filter warned of
    (bookmark_warned) and left as their TeX in where (bookmark_tex), from
    its record at record_path (OER_PDF_RECORD), texmath's reason with
    each where it gives one, the run's note of them, or None where there
    are none)."""
    try:
        with open(record_path, encoding="utf-8") as fh:
            record = json.load(fh)
        kept, warned = record.get("bookmark_tex"), record.get("bookmark_warned")
    except (OSError, ValueError, AttributeError):
        kept = warned = None
    kept = [str(tex) for tex in kept] if isinstance(kept, list) else []
    warned = [str(tex) for tex in warned] if isinstance(warned, list) else []
    for tex in warned:
        line = BOOKMARK_WARNING.format(tex)[:-1].replace("\n", "\n  ")
        stderr = re.sub(re.escape(line) + r"(?::\n(?:  .*\n)*|\n)", "", stderr, count=1)
    if not kept:
        return stderr, None
    shown = list(dict.fromkeys(" ".join(tex.split()) for tex in kept))
    return stderr, (f"NOTE: {len(kept)} formula(s) in headings are their TeX in {where}, "
                    "which couldn't be written as text, as the others are: "
                    + "; ".join(shown[:5]) + ("; and more" if len(shown) > 5 else "")
                    + ". The headings set them as formulas.")


# A PDF's LaTeX run here, not by Pandoc (-t pdf), so that nothing in the
# PDF depends on the run: Pandoc's -t pdf copies the images into a folder
# with a random name, which is then the alt text LaTeX gives an image
# that has none, and LuaTeX's random numbers, which name tagpdf's
# namespace, can only be seeded before it reads the file. What Pandoc
# does around LaTeX is done the same way (its PDF.hs, 3.14): SVGs made
# PDF with rsvg-convert, other pictures LaTeX can't read made PNG, LaTeX
# run again while its log asks for it or a contents file is new, and its
# log's warnings and missing characters said as Pandoc says them.
LATEX_READS = (".png", ".jpg", ".jpeg", ".pdf", ".eps")
LATEX_JOB = "input"
LATEX_RUNS = 4


def latex_images(document, base, out_dir, dpi=96, copies=None, every=None):
    """document with each local picture LaTeX can't read pointed at a copy
    it can, made under out_dir at the picture's own relative path with
    LaTeX's extension after its own (an SVG a PDF, anything else a PNG),
    from the smaller copy in copies (images.downsample) where there's one,
    or document itself where there's none; None where a picture isn't a
    local file, which only Pandoc's own route fetches, or where one
    couldn't be converted. every, below --trust-latex yes, the folder of
    upright copies (downsample.upright) or "" where there are none: each
    picture LaTeX reads as it is is pointed at a link under out_dir too,
    to the upright copy, the smaller one, or the book's own file, so that
    LaTeX looks in no folder of the book's (latexbuild.own_run); the
    links under linked/ and the copies under made/, since a copy's name
    can be a picture's own (a.svg's copy is a.svg.pdf), and the copy was
    written through the link, over the book's file."""
    todo, remote = [], []

    def walk(value):
        if isinstance(value, dict):
            # Not a video or a sound, which is words by the time LaTeX reads.
            if value.get("t") == "Image" and not players.kind(value):
                src = value["c"][2][0]
                if "://" in src or src.startswith("data:"):
                    remote.append(src)
                elif every is not None or not src.lower().endswith(LATEX_READS):
                    todo.append(value["c"][2])
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    walk(document["blocks"])
    if remote:
        return None
    if not todo:
        return document
    copy = json.loads(json.dumps(document))
    todo.clear()
    walk(copy["blocks"])
    for target in todo:
        src = target[0]
        ext = os.path.splitext(src)[1].lower()
        # The copy's name keeps the picture's own extension, since TeX
        # looks in out_dir before the book's folder, where a.png beside
        # a.gif would otherwise be drawn as a.gif's copy; and a parent
        # folder is a folder named "up", so the copy stays in out_dir.
        parts = [("up" if part == os.pardir else part)
                 for part in os.path.normpath(src).split(os.sep) if part]
        as_is = src.lower().endswith(LATEX_READS)
        if not as_is:
            parts[-1] += ".pdf" if ext == ".svg" else ".png"
        if every is not None:
            parts.insert(0, "linked" if as_is else "made")
        new = "/".join(parts)
        out = os.path.join(out_dir, *parts)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        # The smaller copy images.downsample made, which Pandoc's route
        # finds before the original, and an upright one before either.
        given = None
        for folder in (every, copies):
            if folder and os.path.isfile(os.path.join(folder, src)):
                given = os.path.join(folder, src)
                break
        given = given or P(base).referenced(src)
        try:
            if as_is:
                # A link to a file alone: a link to a folder, a page naming
                # one, would have had the next picture's link made in it.
                if not os.path.isfile(given):
                    return None
                if not os.path.lexists(out):
                    os.symlink(os.path.abspath(given), out)
            elif ext == ".svg":
                subprocess.run(["rsvg-convert", "-f", "pdf", "-a", "--dpi-x", str(dpi),
                                "--dpi-y", str(dpi), "-o", out, given],
                               capture_output=True, check=True)
            else:
                from PIL import Image
                with Image.open(given) as picture:
                    clear = picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info
                    picture.convert("RGBA" if clear else "RGB").save(out, "PNG")
        except Exception:               # the converter's absence or the file's fault alike
            return None
        target[0] = new
    return copy


def whole_paths(document, base, copies=None, upright=None):
    """A copy of document with each local picture named by its whole
    path: the upright copy's (downsample.upright), the smaller copy's
    (images.downsample), or the book's own, for Pandoc's own route below
    --trust-latex yes, which then needs no folder of the book's on its
    resource path, nor on LaTeX's, which Pandoc gives it."""
    copy = json.loads(json.dumps(document))

    def walk(value):
        if isinstance(value, dict):
            if value.get("t") == "Image":
                target = value["c"][2]
                src = target[0]
                if not ("://" in src or src.startswith("data:")):
                    given = next((os.path.join(f, src) for f in (upright, copies)
                                  if f and os.path.isfile(os.path.join(f, src))), None)
                    given = given or P(base).referenced(src)
                    if given:
                        target[0] = os.path.abspath(given)
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    walk(copy["blocks"])
    return copy


def trusted(base, resolved, pages_dir, stems, trust, as_latex=False):
    """Below --trust-latex yes (trust), what the book supplies held to the
    level: the pages' formulas and raw LaTeX (lib/latextrust.py), the
    footer setting's as it's written at the foot of every page
    (pagefooter.latex_document), a pdf.metadata file held to the page
    list at onlysafe (latextrust.page_refused) and refused at onlymath,
    and a pdf.template refused, since each is LaTeX or Pandoc's variables
    of the book's own; the build stops where any is refused. Returns the
    LaTeX that loads the packages the layout list's entries the pages use
    need, by their paths in TeX's tree, or "": for a latex target
    (as_latex), whose LaTeX is built elsewhere, and at yes, by their
    names. A LaTeX
    book is refused, as convert.py refuses it: its drawings are LaTeX's
    to render from its own preamble, and its color statements and its
    page went into the PDF's preamble as it writes them (latex_book)."""
    if trust == "yes":
        # A layout entry's package by its name: a page taken in at onlysafe
        # (import-pages.py's default) may use one the book doesn't load,
        # and loading one twice by its name loads it once.
        used = set()
        for stem in stems:
            latextrust.refused(load_page(pages_dir, stem), "onlysafe", used=used)
        return "".join(f"\\usepackage{{{p}}}\n" for p in latextrust.packages(used))
    lines = []
    if latex_book(base, resolved)[0] is not None:
        lines.append(f"  the part is a LaTeX book, and --trust-latex {trust} builds none: "
                     "its color statements and its page are LaTeX of its own")
    for setting in ("pdf.metadata", "pdf.template"):
        value = str(resolved[setting] or "").strip()
        if value and setting == "pdf.metadata" and trust == "onlysafe":
            # Its type size, paper, margins, line spacing, links' colors,
            # and faces, each held to its form, and nothing else.
            lines += latextrust.refusal_lines(
                latextrust.page_refused(metadata_file(base, value)),
                f"the pdf.metadata file {value}")
        elif value:
            lines.append(f"  {setting} is {value}: --trust-latex {trust} takes no file of LaTeX "
                         "or Pandoc's variables of the book's own"
                         + ("; onlysafe takes a pdf.metadata file whose every field is on its "
                            "page list" if setting == "pdf.metadata" else ""))
    # The footer's formulas reach LaTeX as they come back from its round
    # trip through MathML (with Pandoc 3.14, as the setting wrote them,
    # \text{^^5c...} among them, which TeX reads as a backslash): held to
    # the level as a page's are, as they'll be written.
    footer = pagefooter.latex_document(resolved["footer"], base)
    if footer is not None:
        lines += latextrust.refusal_lines(latextrust.refused(footer, trust),
                                          "the footer setting")
    used = set()
    for stem in stems:
        found = latextrust.refused(load_page(pages_dir, stem), trust, used=used)
        lines += latextrust.refusal_lines(found, f"the page {stem}")
    loads = ""
    if as_latex:
        loads = "".join(f"\\usepackage{{{p}}}\n" for p in latextrust.packages(used))
    elif not lines:
        try:
            loads = latextrust.package_latex(latextrust.package_paths(used))
        except ValueError as exc:
            lines.append(f"  {exc}")
    if lines:
        what = "The LaTeX" if as_latex else "The PDF"
        sys.exit(projectpaths.lines(
            f"--trust-latex {trust} refuses what the book supplies:", *lines,
            f"{what} wasn't built, and an earlier one is as it was. Take out what's "
            "refused, or give a level that takes it (yes runs the book's LaTeX: for a "
            "book you trust)."))
    return loads


def pandoc_warnings(log):
    """LaTeX's warnings and missing characters, from its log, as the lines
    Pandoc's -t pdf writes for them (latexWarnings and
    missingCharacterWarnings in its PDF.hs)."""
    import textwrap
    lines, held = [], None
    for line in log.split("\n"):
        if held is None:
            if line.startswith("LaTeX Warning:"):
                held = line
        elif line == "":
            wrapped = textwrap.wrap(" ".join(held.split()), 60, break_long_words=False,
                                    break_on_hyphens=False)
            lines.append("[WARNING] [makePDF] " + "\n  ".join(wrapped))
            held = None
        else:
            held += line
    for line in log.split("\n"):
        if line.startswith("Missing character:"):
            text = "".join(c if ord(c) < 128 else f"{c} (U+{ord(c):04X})" for c in line[19:])
            lines.append("[WARNING] Missing character: " + text)
    return "".join(line + "\n" for line in lines)


ORDINALS = ("first", "second", "third", "fourth")
ERROR_LINE = re.compile(r"^l\.(\d+) ?(.*)$")
# What LaTeX writes on one run and reads on the next, and what each is
# written from, for an error that first shows on a later run.
WRITTEN_FILES = (("toc", "the contents it wrote on an earlier run, from the book's headings"),
                 ("aux", "what it wrote on an earlier run of the book's headings, captions, "
                         "and labels"),
                 ("lof", "the list of figures it wrote on an earlier run, from their captions"),
                 ("lot", "the list of tables it wrote on an earlier run, from their captions"),
                 ("out", "the bookmarks it wrote on an earlier run, from the book's headings"))


# How many lines error_block gives of a log at most. An error of LaTeX's
# with its help is under a dozen; a log that names no line after its
# first error was quoted to its end, however long.
ERROR_LINES = 20


def error_block(log):
    """LaTeX's first error in a log, as Pandoc gives one: from the first
    line that opens with ! to the line that says where it was (l.123), or
    None. ERROR_LINES at most: a longer one, as a package's message or a
    raised \\errorcontextlines makes it, is its first lines and that one,
    which is what tells where to look (error_place)."""
    lines = log.split("\n")
    start = next((i for i, line in enumerate(lines) if line.startswith("!")), None)
    if start is None:
        return None
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("l.")), None)
    if end is None:
        return lines[start:start + ERROR_LINES]
    return lines[start:end + 1] if end < start + ERROR_LINES \
        else lines[start:start + ERROR_LINES - 1] + [lines[end]]


def error_place(block, source, tex_dir, pages):
    """Where an error (error_block) was, in words, or "": a line of the
    book's LaTeX, with the page it's on (pages, {label: stem}), or of a
    file an earlier run wrote. TeX names the line by its number alone,
    whatever file it was reading, and shows the line as far as it had
    read, so the file is the one whose line of that number begins so."""
    where = ERROR_LINE.match(block[-1]) if block else None
    if not where or not where.group(2).strip():
        return ""
    number, shown = int(where.group(1)), where.group(2).rstrip()

    def begins(lines):
        if not 0 < number <= len(lines):
            return False
        line = lines[number - 1]
        # A long line is shown from its last few dozen characters on.
        return shown[3:] in line if shown.startswith("...") else line.startswith(shown)

    lines = source.split("\n")
    if begins(lines):
        owner = latexbuild.line_owners(lines, pages)[number - 1]
        return f"at line {number} of the book's LaTeX" + (f", on the page {owner}" if owner else "")
    for extension, what in WRITTEN_FILES:
        try:
            with open(os.path.join(tex_dir, LATEX_JOB + "." + extension), encoding="utf-8",
                      errors="replace") as fh:
                if begins(fh.read().split("\n")):
                    return f"at line {number} of {what}"
        except OSError:
            continue
    return ""


# A page as LaTeX's log and terminal output mark one it has set: its number
# in a bracket that opens after white space or what closed before it, the
# bracket closed, or the files the page brought in after the number. The
# number is the page's own, which starts again after the front matter, so
# the pages are counted. Not fontspec's "<->s*[1]" or a bracketed decimal.
PAGE_SET = re.compile(r"(?:^|(?<=[\s)\]}>]))\[\d+(?=\s*[\]{<])", re.M)


def pages_set(log, said):
    """How many pages a run of LaTeX had set, by its log or by what it
    wrote to the terminal, whichever has more: each loses its last lines
    when LaTeX is killed, so it's a count of at least so many."""
    return max(len(PAGE_SET.findall(text or "")) for text in (log, said))


# What LuaTeX and the libraries under it say when they're refused memory,
# as under a limit on the program's address space, where the kernel doesn't
# kill it: Lua's allocator as an error that names no line of the book, and
# LuaTeX's own with no line that opens with !, on the terminal alone.
NO_MEMORY = re.compile(r"x(?:m|c|re)alloc: request for [^\n]*?failed|[Nn]ot enough memory|"
                       r"[Oo]ut of memory|[Cc]annot allocate memory")


def memory_refused(log, said):
    """What a run of LaTeX said of memory it was refused, on the terminal
    or in its log, or None."""
    for text in (said, log):
        found = NO_MEMORY.search(text or "")
        if found:
            return found.group(0)
    return None


def pages_then(log, said):
    """A sentence on how far a run that was cut short had got."""
    count = pages_set(log, said)
    return (f"By then it had set at least {count} page{'s' if count != 1 else ''}."
            if count else "It hadn't yet set a page.")


def latex_stopped(code, run, log, said, source, tex_dir, pages):
    """What to say of a LaTeX run that failed, as lines: that LaTeX was
    killed, where it was, and how many pages it had set; or its first
    error and where that was; or, where it names no error, that it was
    refused memory, if it said so, or the last of what it said. What's
    quoted of the log is two spaces in (projectpaths.log_lines)."""
    which = ORDINALS[run - 1] if run <= len(ORDINALS) else f"{run}th"
    stopped = -code if code < 0 else code - 128 if code > 128 else 0
    if stopped:
        try:
            name = f" ({signal.Signals(stopped).name})"
        except ValueError:
            name = ""
        return [f"LuaLaTeX was killed on its {which} run, by signal {stopped}{name}, before it "
                "finished the PDF"
                + (", as a system kills a program when memory runs out, and as a time limit "
                   "or a person can" if stopped == signal.SIGKILL else "")
                + (", the processor time a program of the run may use being spent (convert.py's "
                   "--max-time, two hours by default)" if stopped == signal.SIGXCPU else "")
                + ". LaTeX reported no error of its own, and what it left half written "
                "wasn't read again. " + pages_then(log, said)]
    block = error_block(log) or error_block(said)
    if block and NO_MEMORY.search(block[0]):
        # Lua's own allocator, refused: an error by its form, of no line.
        refused = block[0].lstrip("! ").strip()
    else:
        refused = None if block else memory_refused(log, said)
    if block and not refused:
        place = error_place(block, source, tex_dir, pages)
        return [f"LaTeX stopped on its {which} run" + (", " + place if place else "") + ":"] \
            + projectpaths.log_lines(block)
    if refused:
        return [f"LuaLaTeX stopped on its {which} run (exit status {code}) because it was "
                f"refused memory: it said \"{refused}\". That's a limit on what the program may "
                "use, or a machine with no more to give, and no error in the book. "
                + pages_then(log, said)]
    last = [line for line in (log or said).split("\n") if line.strip()][-12:]
    return [f"LaTeX stopped on its {which} run (exit status {code}) without naming an error; "
            "the last of what it said:"] + projectpaths.log_lines(last)


# The faces a metadata file names, each with the field of its options, as
# Pandoc's template writes them into fontspec's commands; and the fields
# of fallbacks, each entry luaotfload's request.
FACES = (("mainfont", "mainfontoptions"), ("sansfont", "sansfontoptions"),
         ("monofont", "monofontoptions"), ("mathfont", "mathfontoptions"),
         ("CJKmainfont", "CJKoptions"), ("CJKsansfont", "CJKoptions"),
         ("CJKmonofont", "CJKoptions"))
FALLBACKS = ("mainfontfallback", "sansfontfallback", "monofontfallback")


def faces_read(meta, where, starts, readable):
    """Findings for the faces a metadata file (meta) names by where their
    files are (texreads.face_files, texreads.request_file): a file that
    leads outside what the part reads stops the build, as a name in its
    LaTeX does, since LuaLaTeX reads a face set in HarfBuzz mode where
    its own list of what it opened doesn't show it. A face named by its
    name alone is the system's or TeX's."""
    def items(field):
        value = meta.get(field)
        if not isinstance(value, dict):
            return []
        if value.get("t") == "MetaList":
            return [written(v) for v in value["c"] if isinstance(v, dict)]
        return [written(value)]
    found = texreads.Findings()
    read = [(face, name) for face, options in FACES for item in items(face)
            for name in texreads.face_files(item, items(options))]
    read += [(field, texreads.request_file(item)) for field in FALLBACKS
             for item in items(field)]
    for field, name in read:
        if name is None:
            found.notes.append((where, None, "made", field))
        elif name:
            why = texreads.resolve(name, "font", starts, readable)
            if why:
                found.stops.append((where, None, field, name, why))
    return found


def scan_supplied(base, resolved, pages_dir, stems):
    """The LaTeX the book supplies, read before LaTeX runs for the files
    it names (texreads): each page's raw LaTeX, formulas, and front
    matter, the file pdf.metadata names and the faces it names (faces_read),
    and the book's own template and its partials. A name leading outside
    what the part reads stops the build; what the scan can't follow is
    warned of. TextbookImprover's own LaTeX isn't read: it names no file
    of the book's."""
    project = P(base)
    starts = [project.run_dir(), project.sources()]
    readable = texreads.rule(project)
    found = texreads.Findings()
    for stem in stems:
        found.extend(texreads.scan_document(load_page(pages_dir, stem),
                                            f"the page {stem}'s raw LaTeX", starts, readable,
                                            f"the page {stem}'s formula"))
    setting = str(resolved["pdf.metadata"] or "").strip()
    if setting:
        meta = metadata_file(base, setting)
        found.extend(texreads.scan_document({"meta": meta}, f"{setting} (pdf.metadata)",
                                            starts, readable))
        found.extend(faces_read(meta, f"{setting} (pdf.metadata)", starts, readable))
    own = own_template(base, resolved)
    if own:
        for path in texreads.template_files(own):
            found.extend(texreads.scan_file(path, texreads.shown(project.top(), path), starts, readable))
    for line in texreads.note_lines(found.notes):
        print(line, file=sys.stderr)
    if found.stops:
        sys.exit(texreads.stop_message(found.stops, texreads.part_of(project),
                                       "The PDF wasn't built, and an earlier one is as it was."))


# The exit codes of a program a signal ended: the processor time
# --max-time gives it (SIGXCPU, then SIGKILL at the hard limit), or
# another killing it (the kernel short of memory).
KILLED = {-signal.SIGXCPU, -signal.SIGKILL, 128 + signal.SIGXCPU, 128 + signal.SIGKILL}


def record_stop(base, code):
    """LaTeX ended by a signal, for the build record a run of convert.py
    writes (buildrecord.write_stop)."""
    if not projectpaths.builds_beside():
        return
    import buildrecord
    try:
        buildrecord.write_stop(base, texreads.part_of(P(base)) or "book", ENGINE, code,
                               "It may have used more than its processor time "
                               "(--max-time), or been killed.")
    except OSError:
        pass


def record_tex(base, key, fls, pdf, log, listed=None):
    """What LaTeX built the PDF with, for the build record a run of
    convert.py writes (lib/texrecord.py); listed, the files LaTeX's
    output names, where there's no recorder's list (Pandoc's own route)."""
    if not projectpaths.builds_beside():
        return
    import texrecord
    try:
        texrecord.write(base, key, fls, pdf, log, ENGINE, listed)
    except OSError as exc:
        print(f"NOTE: the build record won't say what LaTeX built {key} with: {exc}.",
              file=sys.stderr)


def pdf_via_latex(book_json, filters, searched, out_path, base, work, environment, seed,
                  pages=None, kept=None, trust="yes"):
    """Build out_path from book_json as Pandoc's -t pdf would, with LaTeX
    run here, but for a run that fails, which is the last: Pandoc runs
    LaTeX again while there's a contents file, and reports the later
    run's error, which can be one the first run's cut-off files made.
    Returns (the run as subprocess gives one: on its stderr what Pandoc
    said, with LaTeX's warnings as Pandoc writes them, and on its stdout
    what there is to say of a LaTeX that failed; what LaTeX's last run
    said; the LaTeX it read). After a failed run, LaTeX's log and the
    LaTeX it read are left in the folder kept, as book.log and book.tex,
    and pages ({label: stem}) names the page an error is on. Below
    --trust-latex yes (trust), LaTeX runs in a folder of its own and finds
    its files in TeX's tree, never in the book's folders, the pictures it
    draws being links and copies in searched (latex_images' every), and
    without shell escape."""
    tex_dir = os.path.join(work, "latex")
    os.makedirs(tex_dir, exist_ok=True)
    tex = os.path.join(tex_dir, LATEX_JOB + ".tex")
    wrote = pandocrun.captured([*pandocrun.PANDOC, "-f", "json", "-t", "latex", "-s", book_json,
                                "-o", tex] + filters, cwd=P(base).run_dir(), env=environment)
    if wrote.returncode:
        return wrote, "", ""
    with open(tex, encoding="utf-8") as fh:
        source = fh.read()
    if trust == "yes":
        cwd, env = P(base).run_dir(), dict(environment)
        # After the copies, the part's own pictures where they aren't in
        # the folder LaTeX runs in.
        originals = [os.path.abspath(os.path.join(P(base).run_dir(), folder))
                     for folder in P(base).originals() if folder != "."]
        env["TEXINPUTS"] = os.pathsep.join([tex_dir] + [d for d in searched if d] + originals
                                           + [environment.get("TEXINPUTS", "")])
        # And a face's file, which fontspec's Path names from the book's own
        # folder: LuaTeX looks for one on these paths, not on TEXINPUTS.
        if originals:
            for name in projectpaths.FONT_PATHS:
                env[name] = os.pathsep.join(originals + [environment.get(name, "")])
    else:
        cwd, env = latexbuild.own_run(environment, tex_dir, searched)
    env["TEXMFOUTPUT"] = tex_dir
    if env.get("SOURCE_DATE_EPOCH"):
        # LaTeX writes the PDF's dates in local time, with the zone's offset.
        env["TZ"] = "UTC"
    # -recorder: LaTeX's own list of the files it opened, checked after
    # (texreads), as the scan before can't follow a name a macro or Lua
    # makes.
    command = [ENGINE, *latextrust.engine_options(trust), texreads.RECORDER, "-halt-on-error",
               "-interaction", "nonstopmode", "-jobname", LATEX_JOB,
               "-output-directory", tex_dir, f"\\setrandomseed {seed} \\input{{{tex}}}"]
    log_path = os.path.join(tex_dir, LATEX_JOB + ".log")
    fls = os.path.join(tex_dir, LATEX_JOB + ".fls")
    said, log, code = "", "", 1
    # Every run's list, as each writes its own afresh (texreads.Runs).
    runs = texreads.Runs()
    for run in range(1, LATEX_RUNS + 1):
        done = subprocess.run(command, cwd=cwd, capture_output=True, env=env)
        code = done.returncode
        runs.add(fls)
        said = done.stdout.decode("utf-8", "replace")
        try:
            with open(log_path, encoding="utf-8", errors="replace") as fh:
                log = fh.read()
        except OSError:
            log = ""
        again = any("Warning:" in line and "Rerun" in line for line in log.split("\n")) \
            or (run < 3 and os.path.exists(os.path.join(tex_dir, LATEX_JOB + ".toc")))
        if code or not again:
            break
    made = os.path.join(tex_dir, LATEX_JOB + ".pdf")
    stderr = wrote.stderr
    if code in KILLED:
        record_stop(base, code)
    if code or not latexbuild.whole_pdf(made):
        lines = latex_stopped(code or 43, run, log, said, source, tex_dir, pages or {}) if code \
            else [f"LaTeX finished its {ORDINALS[run - 1]} run and "
                  + ("left its PDF cut short" if os.path.exists(made) else "made no PDF")
                  + "; the last of what it said:"] + projectpaths.log_lines([
                      line for line in (log or said).split("\n") if line.strip()][-12:])
        if kept:
            os.makedirs(kept, exist_ok=True)
            with open(os.path.join(kept, "book.log"), "w", encoding="utf-8") as fh:
                fh.write(log or said)
            shutil.copyfile(tex, os.path.join(kept, "book.tex"))
            # From the project's folder, where the person is, not the
            # folder LaTeX ran in.
            there = os.path.relpath(kept, P(base).top())
            lines.append(f"LaTeX's log is kept as {os.path.join(there, 'book.log')}, and the "
                         f"LaTeX it read, whose lines the log names, as "
                         f"{os.path.join(there, 'book.tex')}.")
        return subprocess.CompletedProcess(
            command, code or 43, projectpaths.lines(*lines), stderr), said, source
    outside = runs.outside(texreads.rule(P(base), also=[work] + [d for d in searched if d]))
    if outside:
        return subprocess.CompletedProcess(
            command, 44, texreads.recorder_stop(
                outside, lambda path: texreads.shown(P(base).top(), path),
                part=texreads.part_of(P(base))), stderr), said, source
    record_tex(base, environment.get("TARGET_NAME") or "pdf",
               runs.write(os.path.join(work, LATEX_JOB + "-runs.fls")), made, log)
    shutil.copyfile(made, out_path)
    return subprocess.CompletedProcess(command, 0, "", stderr + pandoc_warnings(log)), said, source


def build(base, name, resolved, keep, intermediates=None, latex_only=False,
          as_latex=False, trust="yes"):
    project = resolved.project
    for warning in resolved.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    pages_dir = P(base).pages(own=intermediates)
    tree, titles, placed, numbered, sources = plan_book(pages_dir, resolved, "PDF")
    withheld = set()
    if str(resolved["colophon"]) == "off":
        withheld = generated_kinds(tree) & {"colophon"}
        tree = leave_out(tree, "colophon")
    # The edition the target builds (a latex target builds none), cut once
    # the book is numbered, so that each page keeps its number: LaTeX
    # numbers the chapters and sections itself, so where the edition skips
    # a number, each counter is set before its heading (counted). Then the
    # book as that edition's files describe it.
    if numbered:
        number_tree(tree, titles)
    tree, placed, edition, skipped = cut_edition(pages_dir, tree, titles, resolved,
                                                 name, placed)
    # A title page, a verso, and the contents that open a group come
    # before its heading. A group left with nothing has no heading, and its
    # number, where it had one, is skipped as an edition's are, so that the
    # chapters after it keep theirs.
    whole, tree = tree, before_groups(tree, OPENING)
    left = {e.number for e in whole if e.number} - {e.number for e in tree if e.number}
    keep_counts(tree, bool(numbered and (skipped or left)))
    project = editions.view(project, edition)
    note = editions.isbn_note(edition, resolved.project, "pdf", "PDF")
    if note:
        print(f"NOTE: {note}", file=sys.stderr)
    audience = " ".join(edition.audience or ()) if edition else ""
    real = [s for s in placed if os.path.exists(
        os.path.join(pages_dir, s + INTERMEDIATE))]
    # Below --trust-latex yes, what the book supplies held to the level,
    # and the packages the layout list's entries it uses need.
    loads = trusted(base, resolved, pages_dir, real, trust, as_latex)

    setting = str(resolved["pdf.metadata"] or "").strip()
    title_page = safe_stem(os.path.splitext(os.path.basename(setting))[0]) \
        if setting else None
    meta = book_metadata(project, resolved, base, numbered, labeled=not as_latex)
    claimed = meta.get("pdfstandard")
    claimed = [meta_plain(c) for c in claimed["c"]] if claimed and claimed.get("t") == "MetaList" \
        else ([meta_plain(claimed)] if claimed else [])
    try:
        toc_depth = int(meta_plain(meta.get("toc-depth")))
    except ValueError:
        toc_depth = int(resolved["pdf.toc_depth"])
    # toc: false in the metadata file: no contents page, the template's or
    # one project.contents generates.
    contents = not (meta.get("toc") or {}).get("t") == "MetaBool" or bool(meta["toc"]["c"])
    assembly = PdfAssembly(
        pages_dir, placed, tree, titles, title_page=title_page,
        notes_title=" ".join(str(resolved["notes.title"] or "").split()) or "Notes",
        book_title=meta_plain(meta.get("title")),
        divisions=document_class(meta) in FRONTMATTER_CLASSES,
        numbers=template_set(meta.get("numbersections"))
        and document_class(meta) not in FRONTMATTER_CLASSES,
        chapters=document_class(meta) in CHAPTER_CLASSES,
        toc_depth=toc_depth, mark_files=as_latex, contents=contents,
        book_language=meta_plain(meta.get("lang")), toc_color=contents_color(meta),
        toc_title=meta_inlines(meta.get("toc-title")))
    assembly.withheld = withheld
    assembly.sources = sources
    if generated_kinds(tree) & set(colophon.KINDS) and not as_latex:
        # A title page, a verso, and a colophon where contents places them,
        # the production statement naming the TeX and the faces LaTeX set
        # the pages in (lib/colophon.py).
        import reviewcounts
        assembly.fill_generated(project, colophon.this_run(), latex=True,
                                edition=editions.shown(edition),
                                review=reviewcounts.read(projectpaths.of(base).work_file(
                                    reviewcounts.NAME)))
        # With no generate: toc, the contents follow the title page and the
        # verso where they open the book, as they follow Pandoc's title
        # page; the template's place, before the book's first page, put
        # them ahead of both.
        if "toc" not in generated_kinds(tree):
            for entry in tree:
                if is_generated(entry) not in ("title", "verso") \
                        or is_generated(entry) not in assembly.generated:
                    break
                assembly.contents_after = entry
    if len(tree) == 1 and tree[0][0] == "page":
        # The divisions are written where the role changes, between entries,
        # so a book of one page never reached its main matter: numbered i in
        # roman, its chapter unnumbered. Its one entry starts its division.
        assembly.before_entry(tree[0], 1)
        assembly.add_single_page(tree[0][1], tree[0][2])
    else:
        assembly.add_tree(tree)
    assembly.finish()
    # Pandoc turns an SVG into a PDF with rsvg-convert before LaTeX sees
    # it (convertImage in PDF.hs), and the image keeps its alt text; without
    # rsvg-convert the LaTeX writer falls back to \\includesvg, which needs
    # Inkscape and passes no alt text at all.
    formulas = count_math(assembly.blocks) if is_ua1(claimed) else 0
    if formulas:
        if str(resolved["pdf.ua1_math"]) == "office":
            how = ("with their TeX source as alternative text and their MathML attached "
                   "as files and as Microsoft Office's attribute, which NVDA reads; a "
                   "reader that takes only the alternative text reads the TeX as written")
        else:
            how = ("with their TeX source as alternative text, which a screen reader "
                   "reads as written, and their MathML attached as files")
        print(f"WARNING: PDF/UA-1 has no standard way to tag MathML, so the book's "
              f"{formulas} equation(s) are tagged as formulas {how}. PDF/UA-2 tags "
              "MathML properly.", file=sys.stderr)
    originals = rendered_originals(assembly.blocks, base)
    if originals:
        print(f"{originals} PDF or EPS image(s) and drawing(s) of the book's LaTeX set as the "
              "PDF its own build includes, not the SVG made for its pages.", file=sys.stderr)
    svgs = svg_images(assembly.blocks)
    if svgs and not latex_only and shutil.which("rsvg-convert") is None and not as_latex:
        sys.exit(f"The book has {len(svgs)} SVG image(s) ({svgs[0]} first), and a PDF "
                 "needs rsvg-convert to turn them into PDF: sudo apt install "
                 "librsvg2-bin (see docs/installation.md).")

    if assembly.toc_placed:
        # project.contents put the contents somewhere; it is there, and
        # not also where the template would put it.
        meta["toc"] = meta_bool(False)
    if assembly.production_placed:
        # What the colophon's line of faces is counted by, and set with.
        meta.setdefault("header-includes", {"t": "MetaList", "c": []})
        meta["header-includes"]["c"].append({"t": "MetaBlocks", "c": [
            raw_latex(colophon.FACES)]})
    if loads:
        # A layout entry's package, by its path in TeX's tree (by its
        # name at yes, and in a latex target's LaTeX).
        meta.setdefault("header-includes", {"t": "MetaList", "c": []})
        meta["header-includes"]["c"].append({"t": "MetaBlocks", "c": [raw_latex(loads)]})
    if assembly.toc_dropped:
        print("The book has no contents page: the pdf.metadata file says toc: false, and "
              "the one project.contents generates is left out too.", file=sys.stderr)
    # Without a title page the title is the PDF's metadata only (title-meta,
    # which hyperref makes its /Title and dc:title), and the book's first
    # heading says it.
    if not wants_title_page(str(resolved["title_page"]), whole, assembly) \
            and "title" in meta:
        meta["title-meta"] = meta_string(meta_plain(meta.pop("title")))
    # Pages a Pandoc newer than this one wrote stop the build here, saying
    # so, where Pandoc would stop it with "Incompatible API versions".
    problem = api_problem(pages_dir, real)
    if problem:
        sys.exit(problem + " Nothing was built.")
    document = {
        "pandoc-api-version": load_page(pages_dir,
                                        real[0])["pandoc-api-version"],
        "meta": raw_face_fields(meta),
        "blocks": assembly.blocks,
    }

    out_dir = P(base).target_dir(name, resolved["output_dir"])
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, output_name(resolved, project, name))
    if as_latex:
        return write_latex(base, name, resolved, project, document, out_dir,
                           assembly.mark_token, assembly.file_names)
    if not latex_only:
        scan_supplied(base, resolved, pages_dir, real)
    said = players.not_played(document["blocks"], name)
    if said:
        print(said, file=sys.stderr)
    # The cover, or why the one named can't be (lib/coverpage.py).
    try:
        cover = coverpage.read(resolved, P(base), project["title"])
    except coverpage.Unusable as exc:
        sys.exit(str(exc))
    for problem in coverpage.problems(cover) if cover else ():
        print(f"WARNING: {problem}", file=sys.stderr)

    work = projectpaths.mkdtemp(prefix="build-pdf-")
    try:
        book_json = os.path.join(work, "book.json")
        with open(book_json, "w", encoding="utf-8") as fh:
            json.dump(document, fh)
        filters = ["--lua-filter", os.path.join(HERE, "target-blocks.lua"),
                   "--lua-filter", os.path.join(HERE, "footnote-code.lua"),
                   "--lua-filter", os.path.join(HERE, "pdf-target.lua")] + highlighting.ARGS
        environment = dict(os.environ, TARGET_NAME=name, TARGET_AUDIENCE=audience,
                           TITLE_BLOCK=str(resolved["title_block"]),
                           **label_prefixes(resolved), **players.labels(resolved))
        # Pandoc's template, or the book's own (pdf.template), with the font
        # setting read before its faces (latexbuild.STATIC_FONTS), for the
        # LaTeX the PDF is made from; a book's own is measured with too.
        own = own_template(base, resolved)
        template = latexbuild.book_template(work, source=own)
        measures, why = given_measures() if os.environ.get("OER_MEASURES") \
            else measure_page(document, filters + (["--template", template] if own else []),
                              environment, base, trust)
        environment["OER_MEASURES"] = measures or "none"
        if not measures and why:
            print(unmeasured_warning(why), file=sys.stderr)
        filters = filters + (["--template", template] if template else [])
        # The cover's page, once the book's own is measured, its picture in
        # a folder LaTeX looks in. It's the run's own LaTeX, so it's added
        # after what the book supplies has been checked (trusted).
        covers = None
        if cover:
            covers = os.path.join(work, "cover")
            picture, said = coverpage.prepare(cover, os.path.join(covers, coverpage.FOLDER),
                                              settings=resolved)
            if said:
                print(said, file=sys.stderr)
            meta["header-includes"]["c"].append({"t": "MetaBlocks", "c": [raw_latex(
                coverpage.latex(cover, f"{coverpage.FOLDER}/{os.path.basename(picture)}"))]})
            with open(book_json, "w", encoding="utf-8") as fh:
                json.dump(document, fh)
        # What the filter records of the headings' formulas (bookmark_said).
        record_path = os.path.join(work, "pdf-record.json")
        environment["OER_PDF_RECORD"] = record_path
        if keep or latex_only:
            # The LaTeX as the PDF was made from it, for reading when
            # something needs explaining; not needed to build. What
            # Pandoc said is said by the build after it, when there's one.
            kept = pandocrun.captured([*pandocrun.PANDOC, "-f", "json", "-t", "latex", "-s",
                                       book_json, "-o",
                                       os.path.join(os.path.abspath(out_dir),
                                                    "book.tex")] + filters,
                                      cwd=P(base).run_dir(), env=environment)
            if latex_only:
                said, note = bookmark_said(kept.stderr, record_path,
                                           "the bookmarks of a PDF made from the LaTeX")
                sys.stderr.write(projectpaths.pandoc_said(said, kept.args))
                if note:
                    print(note, file=sys.stderr)
            shutil.copy(book_json, os.path.join(out_dir, "book.json"))
            if cover:
                shutil.copytree(covers, out_dir, dirs_exist_ok=True)
        if latex_only:
            print(os.path.abspath(os.path.join(out_dir, "book.tex")))
            return 0
        command = [*pandocrun.PANDOC, "-f", "json", "-t", "pdf", book_json,
                   "-o", os.path.abspath(out_path),
                   f"--pdf-engine={ENGINE}"] + filters
        # images.downsample and images.compress: smaller copies, which
        # Pandoc finds before the originals, the run's own or made here.
        plan, label = downsample.plan_for(resolved)
        try:
            scaled = downsample.folder_for_build(
                plan, base, [document], work, lambda line: print(line, file=sys.stderr), label)
        except RuntimeError as exc:
            sys.exit(str(exc))
        # A picture whose EXIF orientation turns it, which LaTeX doesn't
        # read: a copy drawn the way a browser shows it, found first.
        turned = downsample.upright(base, [document], os.path.join(work, "upright"), scaled)
        # LaTeX run here (pdf_via_latex), unless a picture is one only
        # Pandoc's own route fetches, or OER_PDF_VIA=pandoc asks for that
        # route, which is there to compare the two.
        images_dir = os.path.join(work, "images")
        for_latex = None if os.environ.get("OER_PDF_VIA") == "pandoc" \
            else latex_images(document, base, images_dir, copies=scaled,
                              every=None if trust == "yes" else turned or "")
        # A failed build's log (pdf_via_latex), which only that build leaves.
        stale = os.path.join(out_dir, "book.log")
        if os.path.exists(stale):
            os.remove(stale)
        if for_latex is not None:
            latex_json = book_json
            if for_latex is not document:
                latex_json = os.path.join(work, "latex.json")
                with open(latex_json, "w", encoding="utf-8") as fh:
                    json.dump(for_latex, fh)
            result, said, source = pdf_via_latex(
                latex_json, filters,
                ([turned, scaled, images_dir] if trust == "yes" else [images_dir])
                + ([covers] if covers else []),
                os.path.abspath(out_path), base, work,
                environment, latexbuild.latex_seed(project, name),
                pages={page_id(stem): stem for stem, _t, _d in assembly.pages},
                kept=os.path.abspath(out_dir), trust=trust)
        else:
            # Pandoc's log, as JSON: LaTeX's input and what each run of it said,
            # which names the lines it couldn't fit (overfull_lines).
            log_path = os.path.join(work, "pandoc-log.json")
            command += ["--log", log_path]
            if covers:
                environment["TEXINPUTS"] = os.pathsep.join(
                    [covers, environment.get("TEXINPUTS", "")])
            if trust == "yes":
                command += downsample.resource_args(scaled, turned,
                                                    originals=P(base).originals())
                # Run in the content directory: image paths in the
                # intermediates are relative to it.
                cwd = P(base).run_dir()
            else:
                # Pandoc puts its resource path on LaTeX's, and LaTeX runs
                # where Pandoc does: each local picture named by its whole
                # path instead, which Pandoc copies into its own folder,
                # and Pandoc run in the run's (latexbuild.own_run).
                whole = os.path.join(work, "whole.json")
                with open(whole, "w", encoding="utf-8") as fh:
                    json.dump(whole_paths(document, base, scaled, turned), fh)
                command[command.index(book_json)] = whole
                command.append("--pdf-engine-opt=" + latextrust.NO_SHELL_ESCAPE)
                cwd = work
            result = pandocrun.captured(command, cwd=cwd, env=environment)
            said, source = latex_said(log_path)
            if result.returncode == 0 and not latexbuild.whole_pdf(out_path):
                if os.path.exists(out_path):
                    os.remove(out_path)
                result = subprocess.CompletedProcess(
                    command, 43, "LaTeX ended with no error and left its PDF cut short, or made "
                    "none.", result.stderr)
            if result.returncode == 0:
                # Pandoc ran LaTeX in a folder of its own, which it took
                # away, the recorder's list with it: what LaTeX's output
                # names stands in for it.
                record_tex(base, environment.get("TARGET_NAME") or "pdf", None,
                           os.path.abspath(out_path), said, texreads.opened(said))
        # The PDF's own pages, which the last line counts beside the book's.
        printed = latexbuild.pages_written(said)
        # The default's faces given way to Latin Modern (default_faces),
        # whether LaTeX went on to finish or not.
        lacking = list(dict.fromkeys(FACE_MISSING.findall(said)))
        # On a page meant to meet WCAG 1.4.8 (AAA), full lines too long:
        # (their average, the type's size), where enough are measured.
        measured = latexbuild.line_length(said) if meta_truth(meta.get("wcag-aaa")) else None
        aaa = measured[1:] if measured and measured[0] >= 20 \
            and measured[1] > latexbuild.LINE_MOST else None
        for warning in faces_said(lacking, meta, aaa, result.returncode == 0):
            print(warning, file=sys.stderr)
        warning = math_font_said(said, meta)
        if warning:
            print(warning, file=sys.stderr)
        if result.returncode == 0:
            owners = {page_id(stem): stem for stem, _t, _d in assembly.pages}
            # What was fitted to its line, and what's still wider than it.
            for line in latexbuild.fit_report(said, source, owners):
                print(line, file=sys.stderr)
            line = latexbuild.overfull_warning(latexbuild.overfull_lines(said, source, owners))
            if line:
                print(line, file=sys.stderr)
            # Blanks kept as underscores, in a face without the measure.
            line = latexbuild.kept_blanks_warning(
                latexbuild.kept_blanks(said), "An OpenType or TrueType face (mainfont in "
                "the pdf.metadata file) has the measure.")
            if line:
                print(line, file=sys.stderr)
            # A CFF2 variable font, drawn as none of its instances.
            line = latexbuild.cff2_warning(latexbuild.cff2_faces(said),
                                           "Set one in the pdf.metadata file (mainfont).")
            if line:
                print(line, file=sys.stderr)
        said, note = bookmark_said(result.stderr, record_path)
        missing, others = latexbuild.missing_characters(
            projectpaths.pandoc_said(said, command).split("\n") + result.stdout.split("\n"))
        if others:
            print(projectpaths.passed_on("\n".join(others)), file=sys.stderr)
        if note:
            print(note, file=sys.stderr)
        if missing:
            # One line, not Pandoc's one warning per occurrence.
            print(latexbuild.missing_warning(
                missing, "Choose a font that has them in the pdf.metadata file "
                "(mainfont)."), file=sys.stderr)
        repairs = result.returncode == 0 and (
            resolved["pdf.repair_captions"] or resolved["pdf.remove_empty_paragraphs"])
        if repairs and pdfretag.pikepdf is None:
            print("WARNING: pikepdf isn't installed, so table captions keep the tags "
                  "LaTeX gives them, a first row a screen reader reads as data, and "
                  "the empty paragraph elements LaTeX leaves stay (pip install "
                  "pikepdf, or sudo apt install python3-pikepdf).", file=sys.stderr)
        elif repairs:
            repair(os.path.abspath(out_path), resolved, assembly.blocks)
        if result.returncode != 0:
            for advice in latexbuild.failure_advice(result.stderr + result.stdout):
                print(advice, file=sys.stderr)
            by = "LaTeX" if result.args and result.args[0] == ENGINE else "pandoc"
            sys.exit(f"{by} failed building {projectpaths.placed(out_path)}.")
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print(os.path.abspath(out_path))          # for whatever runs next
    found = assembly.found
    # The PDF's pages, where LaTeX said how many, and the book's, which
    # hold the images: the book's alone had been "page(s)", a PDF's 7 pages
    # said as the book's 2.
    print(f"Wrote {projectpaths.placed(out_path)}: " + (f"{printed} page(s); " if printed else "")
          + f"the book's {len(assembly.pages)} page(s) hold "
          f"{found['images']} image(s), {found['without_alt']} without "
          "alternative text.", file=sys.stderr)
    return 0


def write_latex(base, name, resolved, project, document, out_dir, token="", file_names=()):
    """The latex target: the LaTeX the PDF target builds from, as a master
    file that \\include-s a file per top-level entry, with the images it
    shows beside them, SVGs made PDFs, split at the run's marks (token's),
    each naming one of file_names, and each file written in out_dir
    itself. Prints the master's path."""
    said = players.not_played(document["blocks"], name)
    if said:
        print(said, file=sys.stderr)
    svgs, failed = svg_to_pdf(document["blocks"], base, out_dir)
    copied = copy_images(document["blocks"], base, out_dir)
    work = projectpaths.mkdtemp(prefix="build-latex-")
    try:
        book_json = os.path.join(work, "book.json")
        with open(book_json, "w", encoding="utf-8") as fh:
            json.dump(document, fh)
        filters = ["--lua-filter", os.path.join(HERE, "target-blocks.lua"),
                   "--lua-filter", os.path.join(HERE, "footnote-code.lua"),
                   "--lua-filter", os.path.join(HERE, "pdf-target.lua"),
                   "--lua-filter", os.path.join(HERE, "latex-target.lua")] + highlighting.ARGS
        environment = dict(os.environ, TARGET_NAME=name, TARGET_AUDIENCE="",
                           TITLE_BLOCK=str(resolved["title_block"]),
                           **label_prefixes(resolved), **players.labels(resolved))
        # Measured as the PDF target measures its page, where TeX is here,
        # so that its tables are laid out alike; where it isn't, counted in
        # characters, as the LaTeX's opening comment says, and the run says
        # so. Measuring had fallen back without a word (a review).
        pdf_filters = ["--lua-filter", os.path.join(HERE, "target-blocks.lua"),
                       "--lua-filter", os.path.join(HERE, "footnote-code.lua"),
                       "--lua-filter", os.path.join(HERE, "pdf-target.lua")] + highlighting.ARGS
        if os.environ.get("OER_MEASURES"):
            measures, why = given_measures()
        elif shutil.which(ENGINE):
            measures, why = measure_page(document, pdf_filters, environment, base)
        else:
            measures, why = None, None
            print(f"{ENGINE} isn't installed here to measure the book's page and faces, so the "
                  "LaTeX's tables are counted in characters, 70 to a line, as for the book "
                  "class's 10-point type, where a PDF built here would have them measured.",
                  file=sys.stderr)
        environment["OER_MEASURES"] = measures or "none"
        if why:
            print(unmeasured_warning(why), file=sys.stderr)
        # Pandoc's template, or the book's own (pdf.template), with the font
        # setting read before its faces (latexbuild.STATIC_FONTS), as the
        # PDF target's is.
        template = latexbuild.book_template(work, source=own_template(base, resolved))
        record_path = os.path.join(work, "pdf-record.json")
        # Under SOURCE_DATE_EPOCH, Pandoc's template names the PDF's ID,
        # in conditionals Pandoc's LaTeX reader stops on in this master
        # (though not in a short file of Pandoc's own): the LaTeX names it
        # only under yours, not the moment a run gives itself
        # (tiversion.one_moment), as before the run had one.
        import tiversion
        steady = [] if tiversion.given_epoch() else ["-V", "pdf-trailer-id="]
        done = pandocrun.captured([*pandocrun.PANDOC, "-f", "json", "-t", "latex", "-s", book_json]
                                  + filters + steady
                                  + (["--template", template] if template else []),
                                  cwd=P(base).run_dir(),
                                  env=dict(environment, OER_PDF_RECORD=record_path))
        said, note = bookmark_said(done.stderr, record_path,
                                   "the bookmarks of a PDF made from the LaTeX")
        sys.stderr.write(projectpaths.pandoc_said(said, done.args))
        if note:
            print(note, file=sys.stderr)
        if done.returncode:
            return done.returncode
    finally:
        shutil.rmtree(work, ignore_errors=True)
    master_name = os.path.splitext(output_name(resolved, project, name))[0] + ".tex"
    try:
        # A carriage return a page's words hold is a line end, as Python
        # reads one in a file: TeX passes over the rest of its line.
        written = done.stdout.replace("\r\n", "\n").replace("\r", "\n")
        master, files = split_book(written, os.path.splitext(master_name)[0], token,
                                   file_names)
    except ValueError as exc:
        print(f"{name}: the LaTeX wasn't written: {exc}.", file=sys.stderr)
        return 1
    # Each file in the target's folder itself, never a path a name makes.
    outside = [stem for stem in files if stem in ("", ".", "..") or os.path.dirname(
        os.path.abspath(os.path.join(out_dir, stem + ".tex"))) != os.path.abspath(out_dir)]
    if outside:
        print(f"{name}: the LaTeX wasn't written: a file's name, {outside[0]!r}, would put it "
              "outside the target's folder.", file=sys.stderr)
        return 1
    for stem, body in files.items():
        with open(os.path.join(out_dir, stem + ".tex"), "w", encoding="utf-8") as fh:
            fh.write(body.strip("\n") + "\n")
    with open(os.path.join(out_dir, master_name), "w", encoding="utf-8") as fh:
        fh.write(master)
    print(f"{name}: {master_name} and {len(files)} file(s) it \\include-s, "
          f"{copied} image(s) beside them" + (f", {svgs} SVG(s) made PDF" if svgs else "")
          + ". Build it with latexmk -lualatex.", file=sys.stderr)
    if failed:
        print(f"WARNING: {len(failed)} SVG image(s) weren't made PDF ({failed[0]} first): "
              "rsvg-convert is needed (sudo apt install librsvg2-bin); LaTeX's \\includesvg "
              "is left, which needs Inkscape and takes no alt text.", file=sys.stderr)
    print(os.path.abspath(os.path.join(out_dir, master_name)))
    return 0


def inherited_notes(environ, pdf=True):
    """A line for each thing set before the run that changes what's built
    and that nothing in the project says: OER_MEASURES, which is there for
    the suites, and, for a PDF (pdf), OER_PDF_VIA, which is there for
    comparing the two routes, and a TEXINPUTS, whose folders LaTeX
    searches after the build's own and before TeX's."""
    notes = []
    if environ.get("OER_MEASURES"):
        notes.append("NOTE: OER_MEASURES is set, so the book's page isn't measured and its "
                     "tables are laid out by the measures given; unset it for the usual build.")
    if not pdf:
        return notes
    if environ.get("OER_PDF_VIA") == "pandoc":
        notes.append("NOTE: OER_PDF_VIA=pandoc is set, so this PDF is built by Pandoc's own "
                     "run of LaTeX and not by TextbookImprover's; unset it for the usual build.")
    if environ.get("TEXINPUTS"):
        notes.append("NOTE: TEXINPUTS is set, so LaTeX also looks for its files in "
                     f"{environ['TEXINPUTS']}; a book built elsewhere won't have them.")
    return notes


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project()
    # A SOURCE_DATE_EPOCH that names no moment stops it here, before anything
    # is written (tiversion.epoch).
    tiversion.epoch()
    # Run by hand, it says itself that LuaLaTeX can't date the PDF by a moment
    # past 2038; a run that starts it has said so (latexbuild.late_moment).
    late = latexbuild.late_moment(tiversion.epoch())
    if late and not os.environ.get(latexbuild.DATE_SAID):
        print(f"WARNING: {late}.", file=sys.stderr)
        # Said once, not again by itself started inside the sandbox.
        os.environ[latexbuild.DATE_SAID] = "1"
    parser = argparse.ArgumentParser(
        description="Assemble the filtered intermediates into a tagged PDF.")
    parser.add_argument("-d", "--dir", default=".",
                        help="the project's folder (default: .)")
    parser.add_argument("--target", default=None,
                        help="build this pdf target only")
    parser.add_argument("--intermediates", default=None,
                        help="read the filtered intermediates from here "
                             "rather than from the part's work folder")
    parser.add_argument("--if-declared", action="store_true",
                        help="exit quietly when no pdf target is declared")
    parser.add_argument("--keep", action="store_true",
                        help="leave book.json and book.tex beside the PDF")
    parser.add_argument("--latex-only", action="store_true",
                        help="write book.json and book.tex beside where the "
                             "PDF would go, and don't make the PDF (LuaLaTeX "
                             "still measures the page, where it's installed)")
    parser.add_argument("--latex-target", action="store_true",
                        help="build the latex targets (format: latex): the "
                             "book's LaTeX as a master and a file per chapter")
    parser.add_argument("--allow-unknown-keys", action="store_true",
                        help="report settings this version does not know "
                             "about instead of refusing them")
    parser.add_argument("--title", default=None,
                        help="the book's title when no configuration gives "
                             "one: convert.py passes what it read from the "
                             "sources, a master file's title, and says so")
    projectpaths.add_part_option(parser)
    # From convert.py, in a run that builds each target beside its folder
    # and swaps it in: write it there.
    parser.add_argument("--beside", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--allow-read", action="append", default=[], metavar="FOLDER",
                        help="let LaTeX read the book's own LaTeX files (a package, a "
                        "class, a bibliography, an \\input) in FOLDER, outside the "
                        "project, for this run; may be given again. Not a picture, nor "
                        "the system's folders, the home folder, or a dot folder. A build "
                        "made with it can't be packed")
    parser.add_argument("--allow-read-anyway", action="append", default=[], metavar="FOLDER",
                        help="as --allow-read, for a folder it refuses (a system folder, a "
                        "drive's, one behind a dot name), with your eyes open: never the "
                        "whole file system, the home folder or one holding it, nor /root")
    latextrust.add_option(parser)
    import limits
    import sandbox
    sandbox.add_options(parser)
    limits.add_options(parser)
    args = parser.parse_args()
    # The presets, and the options they set (lib/presets.py).
    import presets
    settled = presets.settle(args)
    if args.trust_latex == "no":
        sys.exit(f"{settled.named(args, 'trust_latex')} runs no TeX, so "
                 f"{'a latex' if args.latex_target else 'a pdf'} "
                 "target isn't built; a level above it builds one, holding what the book "
                 "supplies to what that level takes. Nothing was built.")
    why = projectpaths.not_a_project(args.dir)
    if why:
        sys.exit(f"{why} Nothing was built.")
    projectpaths.name_from_project(args.dir)
    try:
        again = sandbox.started_inside(args)
    except sandbox.Unavailable as exc:
        sys.exit(f"{exc}. Nothing was built.")
    # Run by hand, the limits a run gives its programs, before the project
    # is read, and again inside the sandbox it builds in, where Pandoc is
    # given its heap's (lib/limits.py); --beside is a run's, which has its
    # own.
    limits.by_hand(args, by_run=args.beside, inside=again, undone="Nothing was built.")
    if not args.beside and not again:
        for line in settled.lines():
            print(line, file=sys.stderr)
        # Run by hand: the checks a run makes before it starts this, the
        # lock it holds, and its temporary folder.
        for note in projectpaths.by_hand(args.dir):
            print(note, file=sys.stderr)
        # A release's day, as a run would announce it (projectarchive.dated).
        import projectarchive
        for note in projectarchive.announce_by_hand(args.dir):
            print(note, file=sys.stderr)
        # The ISBNs' hyphens, as a run checks them before it starts this.
        import isbnranges
        lines, stop = isbnranges.checked(projectpaths.of(args.dir))
        for line in lines:
            print(line, file=sys.stderr)
        if stop:
            sys.exit("Stopping: an ISBN's hyphens aren't where its agency puts them, and a "
                     "colophon would show them so. Nothing was built.")
    projectpaths.set_part(args.part, args.dir)
    projectpaths.build_beside(args.dir, args.beside)
    try:
        texreads.allow(args.allow_read, anyway=args.allow_read_anyway)
    except ValueError as exc:
        sys.exit(f"{exc}. Nothing was built.")
    for program in ("pandoc",) if args.latex_only or args.latex_target else ("pandoc", ENGINE):
        if shutil.which(program) is None:
            sys.exit(f"{program} is not on the path; a pdf target needs it "
                     "(see docs/installation.md).")
    if not args.latex_only and not args.latex_target:
        problem = latex_problem()
        if problem:
            sys.exit(problem)

    try:
        schema, project_schema, documents = load_documents(
            args.dir, args.allow_unknown_keys)
        targets = targets_of(schema, project_schema, documents, args.target,
                             args.allow_unknown_keys,
                             "latex" if args.latex_target else "pdf")
    except oerconfig.ConfigError as exc:
        sys.exit(str(exc))

    if not targets:
        if args.if_declared:
            return 0
        print("No target with format: pdf in conversion.yaml. Declare one "
              "to build a PDF:", file=sys.stderr)
        print(projectpaths.lines("  targets:", "    pdf:", "      format: pdf"),
              file=sys.stderr)
        return 1

    if not args.beside:
        # Run by hand, it builds in the sandbox a run of convert.py builds
        # in, started again inside it, as the run is (sandbox.build_by_hand);
        # --beside is convert.py's, which starts it inside its own, or with
        # --no-sandbox. After the targets are found, so --if-declared stays
        # silent for a book with none.
        try:
            code = sandbox.build_by_hand(
                args.dir, __file__, sys.argv[1:], args, parser=parser,
                paths=("--intermediates", "--allow-read", "--allow-read-anyway"),
                also=texreads.ALLOWED)
        except (sandbox.Unavailable, ValueError) as exc:
            sys.exit(f"{exc}. Nothing was built.")
        if code is not None:
            return code

    for note in inherited_notes(os.environ, pdf=not args.latex_target):
        print(note, file=sys.stderr)
    status = 0
    for name, resolved in targets:
        if args.title:
            resolved.project["title"] = args.title
        status = build(args.dir, name, resolved, args.keep,
                       args.intermediates, args.latex_only,
                       as_latex=args.latex_target, trust=args.trust_latex) or status
    return status


if __name__ == "__main__":
    # Started by a run: the programs it starts get the run's processor
    # time (lib/limits.py).
    import limits
    limits.inherit()
    try:
        sys.exit(limits.held(main, "The build isn't finished."))
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

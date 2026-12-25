"""
coverpage.py -- the cover setting: a picture as an EPUB's or a PDF's first
page.

    cover:
      image: cover.jpg          # its path from the project's top
      alt: Cover of ...         # the book's title, left empty

One picture serves both formats. epub.cover_image and epub.cover_alt, the
settings an EPUB's cover had first, still say an EPUB's own, and win for
it over cover's.

What each target does with it:

    epub3     Pandoc makes the cover page from its cover-image field, and
              build-epub.py gives the page the text (cover-alt)
    pdf       LaTeX sets the picture on a page of its own ahead of
              everything else (latex), its text the tagged figure's

The picture is a JPEG or a PNG, by its first bytes and not its name: the
two kinds every reading system, bookstore, and LaTeX take. Anything else
stops the build, a PDF or an SVG among them, which can hold more than a
picture. Each target is given a copy made in the build's own folder
(prepare), named by its kind, and turned upright where its EXIF
orientation turns it, since neither LaTeX nor Pandoc's cover page reads
the tag. images.compress and images.downsample make that copy smaller, as
they do the target's other pictures (shrink), but in a LaTeX book's PDF
from its own LaTeX, where they leave every picture whole.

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

import collections
import os
import shutil

import downsample
import filekinds
import licenses

# The kinds of picture a cover may be, and the extension of each one's copy.
KINDS = {"jpeg": ".jpg", "png": ".png"}

# The fewest pixels on the longer side a cover is taken at without a
# warning: Amazon's least for a Kindle book's cover.
LEAST = 1000

# What a cover is taken to be shown at, in CSS pixels: a Letter page, the
# default PDF's, which it's fitted into whole. The book's other pictures
# are no wider than the column of text (downsample.COLUMN), and a cover
# held to that would be printed at two thirds the pixels an inch they are.
PAGE = (8.5 * 96, 11 * 96)

# Where the copy LaTeX reads is, in a folder on its search path: in a
# folder of its own, so that nothing on that path is found by a bare name.
FOLDER = "oer-cover"

Cover = collections.namedtuple("Cover", "path alt kind setting")


class Unusable(Exception):
    """A cover the settings name that can't be one, said in a sentence."""


def _text(resolved, key):
    return licenses.one_line(resolved[key])


def read(resolved, paths, title, epub=False):
    """The Cover the target's settings name, or None where they name none.
    title: the book's, the picture's text where the settings give none.
    epub: an EPUB, whose own two settings come first. Raises Unusable for
    a file that isn't there or isn't a JPEG or a PNG."""
    setting = "cover.image"
    if epub and _text(resolved, "epub.cover_image"):
        setting = "epub.cover_image"
    # The path as given, since a file's name may hold two spaces.
    named = str(resolved[setting] or "").strip()
    if not named:
        return None
    path = os.path.abspath(paths.named(named, setting=setting))
    if not os.path.isfile(path):
        raise Unusable(f"{setting} is set to {named}, which does not exist (looked at "
                       f"{path}).")
    kind = filekinds.sniff(filekinds.read_head(path) or b"")
    if kind not in KINDS:
        found = filekinds.WORDS.get(kind, kind) if kind else "something else"
        raise Unusable(f"{setting} is set to {named}, which holds {found}: a cover is a JPEG "
                       "or a PNG. Save the picture as one of those and name that file.")
    alt = (_text(resolved, "epub.cover_alt") if epub else "") or _text(resolved, "cover.alt") \
        or licenses.one_line(title)
    return Cover(path, alt, kind, setting)


def jpeg_components(path):
    """How many color components a JPEG has, 4 being CMYK, from its frame
    header; None where it has none that can be read."""
    try:
        with open(path, "rb") as fh:
            if fh.read(2) != b"\xff\xd8":
                return None
            while True:
                byte = fh.read(1)
                while byte and byte != b"\xff":
                    byte = fh.read(1)
                while byte == b"\xff":
                    byte = fh.read(1)
                if not byte:
                    return None
                marker = byte[0]
                if marker == 0x01 or 0xD0 <= marker <= 0xD8:
                    continue
                if marker in (0xD9, 0xDA):
                    return None
                size = int.from_bytes(fh.read(2), "big")
                if size < 2:
                    return None
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    frame = fh.read(6)
                    return frame[5] if len(frame) == 6 else None
                fh.seek(size - 2, os.SEEK_CUR)
    except OSError:
        return None


def problems(cover):
    """What to warn of in a cover that's used as it is, a sentence each."""
    said = []
    size = downsample.pixel_size(cover.path)
    if size and max(size) < LEAST:
        said.append(f"{cover.setting}'s picture is {size[0]} by {size[1]} pixels, small enough "
                    "to look soft filling a page: 1,600 by 2,560 is the size to aim for, made "
                    "from the original, since enlarging this one adds no detail.")
    if cover.kind == "jpeg" and jpeg_components(cover.path) == 4:
        said.append(f"{cover.setting}'s picture is in CMYK, a printer's colors, which a screen "
                    "shows in other colors, and some reading systems not at all. Save it in "
                    "RGB (sRGB).")
    return said


def shrink(cover, path, plan, label):
    """The copy of the cover at path made smaller by a target's plan
    (downsample.plan_of), as downsample.scale makes any picture: scaled
    down where it's wider than the plan's limit times the width a page
    shows it at (PAGE), and a JPEG saved at a higher quality than the
    plan's written again at it, unless that comes out larger. Returns what
    the run says of it, label naming the settings, or "" where the plan
    asks for nothing."""
    limit, quality, keep = plan
    # Without Pillow the build stops at its other pictures, saying what to
    # install (downsample.folder_for_build).
    if not downsample.makes_copies(plan) or downsample.Image is None:
        return ""
    said = f"{label}: {cover.setting}'s picture"
    size = downsample.pixel_size(path)
    if not size or not all(size):
        return f"WARNING: {said} is left as it is, since its size can't be read."
    shown = size[0] * min(PAGE[0] / size[0], PAGE[1] / size[1], 1)
    wide = bool(limit) and size[0] > limit * shown
    own = downsample.jpeg_quality(path) if cover.kind == "jpeg" else None
    if not wide and (quality is None or (own or 0) <= quality):
        return f"{said} needs nothing done, at {size[0]} by {size[1]} pixels."
    written = downsample.QUALITY if quality is None else quality
    before, smaller = os.path.getsize(path), path + ".smaller"
    try:
        after, _ = downsample.scale_one(path, smaller, limit * shown / size[0] if wide else 1,
                                        min(written, own or written), keep)
    except Exception:            # a damaged picture, whatever Pillow raises on it
        after = None
    if after is None or after >= before:
        if os.path.exists(smaller):
            os.remove(smaller)
        if after is None:
            return (f"WARNING: {said} is left as it is, since it can't be read whole: open it "
                    "and save it again.")
        return f"{said} is kept as it is, since a copy was larger."
    os.replace(smaller, path)
    now = downsample.pixel_size(path)
    how = (f"scaled from {size[0]} by {size[1]} pixels to {now[0]} by {now[1]}" if wide
           else f"written again at quality {quality}, from {own}")
    return (f"{said} {how}, {downsample.megabytes(before)} to "
            f"{downsample.megabytes(after)}.")


def prepare(cover, folder, name="image", settings=None):
    """The copy of the cover a target is made from, in folder, which is
    made: named by its kind, upright (downsample.upright_one), and as
    small as the target's settings for pictures have it, where they're
    given (shrink). Returns its path and what the run says of it."""
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, name + KINDS[cover.kind])
    if not downsample.upright_one(cover.path, out):
        shutil.copyfile(cover.path, out)
    said = shrink(cover, out, *downsample.plan_for(settings)) if settings is not None else ""
    return out, said


# The cover's page, first in the document whatever the class and whatever
# opens the book: run at \begin{document}, before the title page and the
# front matter. The picture is as large as the page takes with its shape
# kept, whole, centered, and to the paper's edges, the page's margins
# undone by moving back over them. It's a line of the text, not a page's
# background, since LaTeX's tagging makes a background an artifact, which
# has no alternative text.
#
# The page isn't one of the book's: it's named Cover in the PDF's page
# labels, and the page after it is the book's first, numbered as it is
# with no cover. A class set for two sides gets a blank page after it, the
# cover's back, so that a right-hand page is still an odd one, and falls on
# the front of a sheet where the PDF is printed on both sides. Both have a
# page style of their own with nothing in the head or the foot, since the
# footer setting is in every style's foot, empty's too (pagefooter.py).
LATEX = r"""\makeatletter
\def\ps@oercover{\let\@oddhead\@empty\let\@evenhead\@empty
  \let\@oddfoot\@empty\let\@evenfoot\@empty}
\AddToHook{begindocument/before}{\RequirePackage{graphicx}}
\AddToHook{begindocument/end}{\begingroup
  \def\thepage{Cover}\thispagestyle{oercover}%
  \parindent=0pt \parskip=0pt \parfillskip=0pt plus 1fil
  \leftskip=0pt \rightskip=0pt
  \noindent\hbox to 0pt{\kern-\dimexpr1in+\hoffset+\oddsidemargin\relax
    \vbox to 0pt{\kern-\dimexpr1in+\voffset+\topmargin+\headheight+\headsep+\topskip\relax
      \vbox to\paperheight{\vss\hbox to\paperwidth{\hss
        \includegraphics[width=\paperwidth,height=\paperheight,keepaspectratio,%
          alt={@ALT@}]{@FILE@}\hss}\vss}\vss}\hss}\par
  \clearpage
  \if@twoside\def\thepage{}\thispagestyle{oercover}\null\clearpage\fi
  \endgroup\setcounter{page}{1}}
\makeatother
"""


# What texremediate.escape writes for three characters, and each as a string.
CHARACTERS = (("\\textasciicircum{}", "\\string^"), ("\\textasciitilde{}", "\\string~"),
              ("\\textbackslash{}", "\\csname c_backslash_str\\endcsname{}"))


def latex(cover, file):
    """The preamble's LaTeX for the cover's page: file is the picture as
    LaTeX finds it, a name this module gave (prepare)."""
    import texremediate
    # LaTeX's tagging writes a command it can't expand to text into the
    # PDF's /Alt by its name (\textasciicircum), as its XMP code does
    # (build-pdf.py's xmp_text): the characters themselves, as strings.
    alt = texremediate.escape(cover.alt)
    for command, character in CHARACTERS:
        alt = alt.replace(command, character)
    return LATEX.replace("@FILE@", file).replace("@ALT@", alt)


def free_folder(folder):
    """A name for the cover's folder that nothing in folder has."""
    name, n = FOLDER, 2
    while os.path.lexists(os.path.join(folder, name)):
        name, n = f"{FOLDER}-{n}", n + 1
    return name


def add_to_master(path, cover):
    """The cover given to a LaTeX book's PDF: its picture put beside the
    master at path, a copy the build made, and its page in the master's
    preamble. Returns whether the master has a \\begin{document} to put it
    before."""
    import latexsource
    text = latexsource.read_text(path)
    begin = latexsource.code_matches(latexsource.BEGIN_DOCUMENT, text)
    if not begin:
        return False
    folder = os.path.dirname(path)
    name = free_folder(folder)
    file = os.path.basename(prepare(cover, os.path.join(folder, name))[0])
    at = begin[0].start()
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        fh.write(text[:at] + latex(cover, f"{name}/{file}") + text[at:])
    return True

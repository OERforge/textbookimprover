#!/usr/bin/env python3
"""
convert.py -- convert a directory of Word documents into accessible pages
and books, one output per target, and hand off to the packager.

    python3 convert.py                  # every target in conversion.yaml
    python3 convert.py --zip            # ... and build the cartridge archive
    python3 convert.py --toc book.pdf   # passed through to the packager
    python3 convert.py --quiet          # without the command trace
    python3 convert.py econ-1.2.tiproj  # a project archive, extracted into ./econ-1.2/
                                        # and built there

Run in the project's folder, or give it with -d: the settings at its
top, each part's sources in src/<part>/ (src/book/ for a book), its
sidecars in sidecars/<part>/, and everything a run writes under output/,
every target in a folder of its own there, output/html/ for the one
implied when no configuration says otherwise. A folder that isn't a
project stops the run (util/move-to-src.py moves a book kept in one
folder, as versions through 0.11 read it). A page the author wrote by
hand -- an .html with no .docx behind it -- is copied into every HTML
target's folder as it stands, with the local files it refers to, and
read into an intermediate so the EPUB has it too. Such a page lives in
the part's pass-through folder (_pt/ unless project.yaml says
otherwise); an .html beside the sources is a source, read like any
other.

A project archive (pack-project.py), given first, is checked as
unpack-project.py checks one and extracted into a new folder named after
it in the current one, or the folder --into names, which mustn't be
there or must be empty; the run then builds there as though given -d
with that folder, a path given to another option read from it. An
archive with outputs is extracted without them, since the run makes its
own. A thin one is completed only with --fetch (--store, --insecure-urls,
and --no-sandbox as unpack-project.py takes them), which fetches before
anything is built, saying first from where; the conversion itself never
touches the network. Another tool's bag becomes a project whose one
part, book, is its payload, refused where it's incomplete or holds a
name beginning with a dot.

THE RUN

  0.   read the configuration and resolve the sidecar paths
  0.5  the table-headers pre-pass, on the .docx files
  1.   .docx, .md, .html -> .json                 (once per document)
  2.   check every media reference resolves       (the gate)
  3.   render header and footer fragments         (per target)
  4.   filter the .json -> .filtered.json         (once per filter stage)
  4.4  join a page that goes on with another      (once per filter stage)
  4.5  cut sources into pages, when asked         (once per filter stage)
  4.7  render .filtered.json -> .html             (per html target)
  5.   write the reports                          (once per book)
  5.5  assemble the EPUBs                         (per epub3 target)
  5.7  check what was written                     (per target)
  6.   build the cartridge                        (the packager)

A folder of decks is slides (project.kind, or PowerPoint decks alone):
PowerPoint decks are checked and remediated by lib/deckrun.py, and decks
written in Markdown go through the run above a deck at a time, each a
page of its own and, through ltx-talk, a PDF of its own (lib/decks.py).

Two targets share a filtered intermediate when every setting the
schema marks stage: filter agrees between them; otherwise the filter
runs again into a directory of that target's own. Reports and sidecars
are about the source and are written once per book, whatever the
targets. This used to be convert.sh, and the comments that carried what
the shell script had learned are carried here in turn.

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
import glob
import hashlib
import json
import os
import csv
import re
import shutil
import signal
import copy
import subprocess
import sys
import zipfile
from collections import Counter, OrderedDict
from html import unescape as html_unescape
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import bags  # noqa: E402
import players  # noqa: E402
import projectpaths  # noqa: E402

# Where a project's files are is lib/projectpaths.py's to say: a function
# handed the book's folder asks P(base) for each path in it.
P = projectpaths.of
try:
    import alttext
    import archivedates
    import coverpage
    import tiversion
    import decksave
    import plainarchive
    import docxrepair
    import docxremediate
    import htmlremediate
    import htmlparse
    import mdremediate
    import texremediate
    import docxtarget
    import downsample
    import headercells
    import highlighting
    import htmlrepair
    import languages
    import latextrust
    import mathjax
    import reviewcounts
    import mathstyle
    import notes as notes_lib
    import pagefooter
    import pandocversion
    import pandocrun
    import playwrightenv
    import presets
    import oerconfig
    import joinpages
    import pagebreaks
    from bookcontents import (guess_contents, walk_contents, number_tree,
                              is_generated, toc_blocks, stem_title, declared_titles, declared_pages,
                              joined_pages,
                              expand_split_sources, contents_from_tree, opener_types,
                              flatten_pages, leave_out, passage_problems, edition_of,
                              edition_notes, edition_link_note, links_to, passage_wants,
                              page_audiences, generated_kinds, titled_pages,
                              PART_NUMBER, quotation)
    import editions
    from names import safe_path, safe_stem, is_safe, output_path, by_url
    import sidecars
    from sidecars import math_keep_rows
    import texreads
    import sandbox
    import isbnranges
    import limits
    import filekinds
    import wcag
except ImportError:
    sys.exit("Cannot find the configuration library. It should be in a "
             "lib/ directory beside bin/.")

FIGURE_FILTER = os.path.join(HERE, "figures-and-tables.lua")
MATH_FILTER = os.path.join(HERE, "math-repair.lua")
# Last at the filter stage, after math-repair.lua: the headings' formulas
# as text, for the titles made outside the filters.
TITLE_FILTER = os.path.join(HERE, "title-formulas.lua")
MEDIA_FILTER = os.path.join(HERE, "media-extensions.lua")
HEADER_FILTER = os.path.join(HERE, "header-includes.lua")
SAFE_MEDIA_FILTER = os.path.join(HERE, "safe-media.lua")
# Formats the schema names before a target can build them; none now.
NOT_YET_IMPLEMENTED = ()
# Targets whose output is written to be a source again: what the author
# decided, and not what the filter derived from it.
SOURCE_TARGETS = ("markdown", "asciidoc")
# The targets that copy the files a page names, whose names media.lowercase
# lowercases.
LOWERCASED = ("html", "revealjs", "markdown", "asciidoc")
# The targets whose images images.downsample scales and images.compress
# makes smaller: the rest write copies of the author's sources, which keep
# the author's files.
SCALED_FORMATS = ("html", "epub3", "docx", "pdf", "revealjs", "pptx")
# Each such target's folder of smaller copies, by its name, once the run
# has made them (prepare_downsampled).
DOWNSAMPLED = {}
TARGET_FILTER = os.path.join(HERE, "target-blocks.lua")
DECK_HTML_FILTER = os.path.join(HERE, "deck-html.lua")
DECK_PDF_FILTER = os.path.join(HERE, "deck-pdf.lua")
FOOTNOTE_CODE_FILTER = os.path.join(HERE, "footnote-code.lua")
DECK_PPTX_FILTER = os.path.join(HERE, "deck-pptx.lua")
DECK_REVEALJS_FILTER = os.path.join(HERE, "deck-revealjs.lua")
DECK_TEMPLATE = os.path.join(HERE, "ltx-talk.latex")
PDF_TARGET_FILTER = os.path.join(HERE, "pdf-target.lua")
MARKDOWN_FILTER = os.path.join(HERE, "markdown-source.lua")
MARKDOWN_HTML_FILTER = os.path.join(HERE, "markdown-html.lua")
# Pandoc's markdown, a raw <code>, <kbd>, <samp>, <var>, or <tt> taken as
# written, as an HTML book's is, not read as Markdown (its own comment).
MARKDOWN_READER = os.path.join(HERE, "markdown-reader.lua")
HTML_SOURCE_FILTER = os.path.join(HERE, "html-source.lua")
HTML_RAW_FILTER = os.path.join(HERE, "html-raw.lua")
ASCIIDOC_FILTER = os.path.join(HERE, "asciidoc-source.lua")
LATEX_FILTER = os.path.join(HERE, "latex-source.lua")
# Markdown files a LaTeX book's repository holds about itself (GitHub's
# community health files), which aren't pages of the book: OpenIntro
# Statistics has a LICENSE.md beside its master.
REPOSITORY_FILES = ("readme.md", "license.md", "contributing.md", "changelog.md",
                    "code_of_conduct.md", "security.md")
INCLUDE = re.compile(r"^include::([^\[\s]+\.(?:adoc|asciidoc|asc))\[", re.M)
# How many of latexmk's own lines a run repeats when a build stopped and
# LaTeX's log has no error to show.
LATEXMK_SAID = 8
SOURCE_EXTENSIONS = (".docx", ".md", ".html", ".adoc", ".asciidoc")
# Other ways one is named, by the extension it's read under (say_unread).
OTHER_EXTENSIONS = {".htm": ".html", ".xhtml": ".html", ".markdown": ".md"}
# PowerPoint decks: sources of a slides run, not a book's pages (deckrun.py).
DECK_EXTENSIONS = (".pptx",)
# Decks a slides run saves as PowerPoint before it reads them (decksave.py).
OTHER_DECK_EXTENSIONS = decksave.EXTENSIONS
PAGE_CSS = os.path.join(HERE, "page.css")
HEADERS_TOOL = os.path.join(HERE, "table-headers.py")
SPLIT_TOOL = os.path.join(HERE, "split-pages.py")
# The sidecars the filters read themselves, each by its setting's key
# upper-cased (figures-and-tables.lua's TABLE_CAPTIONS, IMAGE_ALT, and
# BARE_LINKS, math-repair.lua's MATH_KEEP), which they're given where
# sidecars.filter_copy says: a copy in UTF-8 of one the run couldn't
# rewrite. tests/run-unit-tests.py holds the list to what the filters read.
FILTER_SIDECARS = ("table_captions", "image_alt", "bare_links", "math_keep")
EPUB_TOOL = os.path.join(HERE, "build-epub.py")
PDF_TOOL = os.path.join(HERE, "build-pdf.py")
CHECK_TOOL = os.path.join(HERE, "check-output.py")
CARTRIDGE_TOOL = os.path.join(HERE, "build-cartridge.py")

CONFIG_NAME = "conversion.yaml"
PROJECT_NAME = "project.yaml"
PACKAGING_NAME = "packaging.yaml"
LEGACY_NAME = "imsmanifest.yaml"
INTERMEDIATE = ".filtered.json"

TRACE = True


def say(text):
    print(text, file=sys.stderr)


def output_check_flags(args, checkable):
    """The flags the run gives the output check: --quick, and --wcag, with
    the version, level, best practices, and experimental rules it checks
    and --verbose, only when the run made a page, an EPUB, or a PDF for
    them to check (checkable): given nothing, the check would check its
    setup."""
    asked = bool(args.wcag and checkable)
    return ((["--quick"] if args.quick else [])
            + (["--wcag"] + wcag.choice_flags(args) if asked else [])
            + (["--verbose"] if asked and args.verbose else []))


def archive_targets(targets, base):
    """Each target whose archive setting asks for it packed into one file
    beside its folder and named after it (html.zip, remediated.tar.gz),
    the folder inside it. Written whole, then put in place, so a run that
    stops leaves the last one, never half of one."""
    import zipfile
    for target in targets:
        kind = str(target["archive"] or "none")
        folder = os.path.abspath(target.output_dir)
        if kind == "none" or not os.path.isdir(folder) or target.current:
            continue
        if folder == os.path.abspath(P(base).sources()) or \
                os.path.abspath(P(base).sources()).startswith(folder + os.sep):
            say(f"NOTE: target {target.name} writes into the content directory, which "
                "isn't archived; give it an output_dir of its own.")
            continue
        path = folder + (".zip" if kind == "zip" else ".tar.gz")
        root = os.path.basename(folder)
        # A target whose filter settings differ from the first's keeps its
        # filtered pages in its own folder (load_targets): the run's, not
        # the output, so not in its archive.
        own = os.path.abspath(target.pages_dir) if target.pages_dir else None
        if own and not own.startswith(folder + os.sep):
            own = None
        files = sorted(os.path.relpath(os.path.join(here, name), folder)
                       for here, dirs, names in os.walk(folder)
                       if not (own and (here == own or here.startswith(own + os.sep)))
                       for name in names)
        handle, temp = projectpaths.of().temp_file(".archive-", beside=folder)
        os.close(handle)
        try:
            # Each member dated SOURCE_DATE_EPOCH's moment where it's set,
            # with a mode of its own and no owner (archivedates.py).
            members = [(os.path.join(folder, rel), root + "/" + rel.replace(os.sep, "/"))
                       for rel in files]
            if kind == "zip":
                with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
                    for path_in, name in members:
                        archivedates.write_file(archive, path_in, name)
            else:
                archivedates.write_tar_gz(temp, members)
            # mkstemp's file is the owner's alone; an archive is for handing on
            mask = os.umask(0o022)
            os.umask(mask)
            os.chmod(temp, 0o666 & ~mask)
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)
        say(f"{target.name}: {len(files)} file(s) packed into {os.path.relpath(path, P(base).top())}.")


def browser_save(directory):
    """Whether a directory holds pages a browser saved: an .mhtml, or a page
    whose files sit beside it in <name>_files, or one Chrome or Edge marked
    with the address it was saved from."""
    for name in os.listdir(directory):
        path = os.path.join(directory, name)
        if name.lower().endswith((".mhtml", ".mht")):
            return True
        if name.lower().endswith((".html", ".htm")) and os.path.isfile(path):
            if os.path.isdir(os.path.splitext(path)[0] + "_files"):
                return True
            with open(path, encoding="utf-8", errors="replace") as fh:
                if "saved from url=" in fh.read(2048):
                    return True
    return False


def pass_on(run):
    """An unpacker's notes and warnings, which say something worth knowing
    even when it succeeds (that lxml, not html5lib, parsed the pages; where
    the settings it would have written are, the project's being kept)."""
    for line in (run.stderr or "").splitlines():
        if line.startswith(("NOTE", "WARNING")):
            say(line)


def latex_book_here(base):
    """Whether base holds a LaTeX book: a master file at its top, or a
    conversion.yaml that names one (latex.main)."""
    import latexsource
    try:
        if latexsource.masters(base):
            return True
    except OSError:
        pass
    path = P(base).config_file()
    if os.path.isfile(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            return latexsource.names_main(fh.read())
    return False


# How many decks a run couldn't save as PowerPoint (save_other_decks),
# which makes its exit status 1, as a deck that can't be read does.
SAVE_FAILED = 0


def save_other_decks(base, alone, looks=(), check_only=False):
    """Each deck here in another format, an OpenDocument presentation
    (.odp) or a PowerPoint 97-2003 deck (.ppt), saved as PowerPoint through
    LibreOffice into the part's work folder, not among the sources, which
    the run doesn't write (decksave.py): the run reads the PowerPoint file
    in the original's place, and a later run reads it again, saving the
    original anew only once it has changed. A deck that can't be saved is
    named with the reason, and the rest go on, as a deck that can't be
    read is. alone says the folder has no PowerPoint deck besides, so a
    run left with nothing to read stops; looks are the decks' reference
    documents. Returns how many decks a --check-only run would have
    saved, having saved none."""
    global SAVE_FAILED
    found = decksave.plan(base, looks)
    kept = os.path.relpath(P(base).run_dir(), P(base).top()).replace(os.sep, "/") + "/"

    def listing(pairs):
        return ", ".join(f"{a} as {b}" for a, b in pairs[:4]) + (", ..." if len(pairs) > 4 else "")

    if found.in_place:
        say(f"NOTE: {len(found.in_place)} deck(s) here aren't read, each one's PowerPoint file "
            "beside it being the deck in its place, saved from it or its other export ("
            + ", ".join(f"{b} for {a}" for a, b in found.in_place[:4])
            + (", ..." if len(found.in_place) > 4 else "") + "). To save one as PowerPoint "
            "again, delete its PowerPoint file.")
        for name, pptx in found.in_place:
            original, saved = P(base).source(name), P(base).source(pptx)
            if os.path.getmtime(original) > os.path.getmtime(saved):
                say(f"WARNING: {name} is newer than {pptx}, which is read in its place: if {name} "
                    f"has changes {pptx} hasn't, delete {pptx} and run again, which saves it anew.")
    if found.saved:
        say(f"NOTE: {len(found.saved)} deck(s) here are read as the PowerPoint file a run saved "
            f"from each, kept in {kept} ({listing(found.saved)}), the original being as it was "
            "then: a run saves one again once its original changes, and an edit made to the "
            "PowerPoint file is lost then. To edit a deck in PowerPoint, make its PowerPoint "
            "file the deck: python3 util/swap-in-pptx.py NAME (docs/slides.md).")
    for name, look in found.looks:
        say(f"NOTE: {name} isn't read: {look}, the name it would be saved as, is the decks' "
            "reference document (slides.reference_doc), which isn't a deck.")
    for name, there in found.blocked:
        say(f"WARNING: {name} isn't saved as PowerPoint: {there} is here already, and isn't a "
            "file (a folder, or a link to nothing). Move it, and run again.")
    for target, names in sorted(found.clashes.items()):
        say(f"WARNING: {' and '.join(names)} would each be saved as {target}, so none is: keep "
            "one of them here, or save one as PowerPoint yourself.")
    to_save = []
    for name, target in found.to_save:
        why = decksave.problem(P(base).source(name))
        if why:
            say(f"ERROR: {name} couldn't be saved as PowerPoint: {why}.")
            SAVE_FAILED += 1
        else:
            to_save.append((name, target))
    nothing = "No deck here can be read, as the lines above say. Nothing was converted."
    if not to_save:
        if alone and not found.saved:
            die(nothing)
        return 0
    program = decksave.libreoffice()
    named = os.environ.get("LIBREOFFICE", "").strip()
    missing = (f"LIBREOFFICE names {named}, which isn't a program here" if named
               else "it isn't installed (soffice, or LIBREOFFICE naming it)")
    by_hand = ("sudo apt install libreoffice-impress. Or save each as PowerPoint yourself: in "
               "LibreOffice Impress, File > Save As, PowerPoint 2007-365; in PowerPoint, File > "
               "Save As, PowerPoint Presentation; from Google Slides, File > Download, Microsoft "
               "PowerPoint.")
    if check_only:
        say(f"{len(to_save)} deck(s) here would be saved as PowerPoint through LibreOffice, into "
            f"{kept} ({listing(to_save)}), and then checked; a --check-only run saves nothing." + ("" if program else f" LibreOffice is needed for that, and "
                                f"{missing}: {by_hand}"))
        return len(to_save)
    if program is None:
        why = (f"{len(to_save)} deck(s) here are read once they're saved as PowerPoint ("
               + ", ".join(name for name, _ in to_save[:4]) + (", ..." if len(to_save) > 4 else "")
               + f"), which LibreOffice does, and {missing}: {by_hand}")
        if alone and not found.saved:
            die(why + " Nothing was converted.")
        say("WARNING: " + why + " They're left out.")
        return 0
    saved = []
    for name, target in to_save:
        try:
            decksave.save(program, P(base).source(name), decksave.saved_path(base, target))
            decksave.remember(base, name, target)
        except (decksave.SaveError, OSError) as exc:
            say(f"ERROR: {name} couldn't be saved as PowerPoint: {exc}.")
            SAVE_FAILED += 1
            continue
        saved.append((name, target))
    if saved:
        again = [name for name, _ in saved if name in found.again]
        say(f"Saved {len(saved)} deck(s) as PowerPoint through LibreOffice, into {kept} "
            f"({listing(saved)}): the run reads each PowerPoint file in its original's place, "
            "and the sidecars' rows name it. Correct the original, or the sidecars; a run "
            "saves a deck again once its original changes"
            + (f", as {', '.join(again[:4])}{', ...' if len(again) > 4 else ''} had." if again
               else ".")
            + " To edit a deck in PowerPoint instead, make its PowerPoint file the deck: "
            "python3 util/swap-in-pptx.py NAME (docs/slides.md).")
    for name, target in saved:
        objects = decksave.objects_without_pictures(decksave.saved_path(base, target))
        if objects:
            say(f"NOTE: LibreOffice gave {objects} embedded object(s) in {target} no picture, "
                "so they're left out, as the run says of each"
                + (": a PowerPoint 97-2003 deck's equations are such objects. PowerPoint's own "
                   f"Save As keeps their pictures: {name} saved as PowerPoint there, and put "
                   f"beside it as {target}, is read in place of this one, and keeps them."
                   if name.lower().endswith(".ppt") else "."))
    if alone and not saved and not found.saved:
        die(nothing)
    return 0


def die(text, code=1):
    stopped_math_keep()
    say(text)
    sys.exit(code)


def stopped_math_keep():
    """A slides run of PowerPoint decks whose conversion stops after the
    copies are written, before its report says which of math-keep.csv's
    rows kept nothing in the copies or on the pages (deck_math_report):
    the rows that kept nothing in the copies, as deckrun found them."""
    if DECK_MATH and not DECK_MATH.get("reported") and DECK_MATH.get("copies_warnings"):
        DECK_MATH["reported"] = True
        say("NOTE: the conversion stopped before the decks' pages were made, so "
            "math-keep.csv's rows were tried on the copies alone:")
        for line in DECK_MATH["copies_warnings"]:
            say(line)


def run(command, env=None, cwd=None, check=True, capture=False):
    """Run a command, tracing it the way `set -x` did.

    Seeing every Pandoc invocation as it happens has been useful more
    than once, so the trace is on unless --quiet.
    """
    if TRACE:
        say("+ " + " ".join(shell_quote(c) for c in command))
    if not capture and command[:len(pandocrun.PANDOC)] == pandocrun.PANDOC:
        result = relayed(command, env, cwd)
    elif capture and command[:len(pandocrun.PANDOC)] == pandocrun.PANDOC:
        result = pandocrun.captured(command, env=env, cwd=cwd)
    else:
        result = subprocess.run(command, env=env, cwd=cwd, text=True,
                                capture_output=capture)
    reading = None if result.returncode else pandocrun.json_reading(command)
    if reading:
        stop_if_deep(os.path.join(cwd or ".", reading[1]), reading[0])
    if check and result.returncode:
        why = LIMITS.why(result.returncode, command[0])
        if why:
            record_stop(command[0], result.returncode, why)
        die(f"{os.path.basename(command[0])} failed with exit code "
            f"{result.returncode}.{why}")
    return result


def relayed(command, env=None, cwd=None):
    """Run Pandoc, each message it says said by this program as it comes,
    whose messages show a control character as its escape
    (projectpaths.shown), and a line break in a name (PandocSays): Pandoc
    warns of a page or a picture by its name, and writes the name to the
    terminal as it is. Its lines are split where it breaks them, so a
    carriage return in a name isn't read as a break. Only the next message
    or Pandoc's end tells that one is whole, so each waits for that, and
    is said too when the run is stopped."""
    says = projectpaths.PandocSays(command)
    with subprocess.Popen(command, env=env, cwd=cwd, stderr=subprocess.PIPE) as running:
        try:
            for line in running.stderr:
                sys.stderr.write(says.heard(line.decode("utf-8", "backslashreplace")))
        except BaseException:       # stopped, as subprocess.run stops what it runs
            running.kill()
            raise
        finally:
            sys.stderr.write(says.rest())
    return subprocess.CompletedProcess(command, running.returncode)


def stop_if_deep(path, source):
    """The run stopped where Pandoc read source into JSON at path nested
    deeper than the run's own readers of it go (pandocrun.MAX_JSON_DEPTH),
    which walk it by calling themselves at each level."""
    if pandocrun.too_deep(path):
        name = projectpaths.shown(os.path.basename(source)) if source else "A source"
        die(f"{name} nests more than {pandocrun.MAX_JSON_DEPTH} levels deep as Pandoc reads it, "
            "deeper than a book's pages nest and than this run reads. Nothing more was "
            "converted.")


def built_pages(target, folder):
    """What can run, as a browser reads it, in a target's pages as this run
    built them, as files and inside its EPUB (lib/activecontent.py's
    check_pages). Each was written from a page the run had checked, but a
    filter that runs as a target is written can still make markup that
    check never saw. A book's embedded player stops nothing, here as
    anywhere (activecontent.PLAYERS). A reveal.js target's pages carry
    reveal.js's scripts and TextbookImprover's, which the run wrote: each
    is read with those set aside (revealtarget.own_script), and anything
    else that can run in it stops the run as in any page."""
    import activecontent
    if target.format == "revealjs":
        import revealtarget
        return activecontent.check_pages(folder, own_script=revealtarget.own_script)
    return activecontent.check_pages(folder)


GIVEN_BACK = ("A source target's files are the book's own, given back as they are: take it out "
              "of each in the book, or run with --active-content strip, which takes out what it "
              "can.")


def stop_for_pages(target, rows, option):
    """The run stopped for what can run in a target's pages (built_pages),
    recorded (note_active), the target not put in place. What to do is
    said by where the pages are from: a source target's are the book's
    own; another's were written from pages already checked, but an
    EPUB's reader reads a page as XML, for which the content of a
    <style>, a <title>, or a <textarea> is markup, where the check of
    the page's source read it as a browser does, as text."""
    for where, member, what, count, example in rows:
        note_active(f"{target.name}: {where}" + (f", {member}" if member else ""),
                    [(what, count, example)], stopped=True)
    named = sorted({where + (f" ({member})" if member else "") for where, member, *_ in rows})
    kinds = []
    for _, _, what, _, _ in rows:
        if what not in kinds:
            kinds.append(what)
    if target.format == "source":
        how = GIVEN_BACK
    else:
        how = ("Each page was checked before the target was written from it, so this was put "
               "there after that check, by a step of TextbookImprover's: report it, with the "
               "page's source.")
        if any(member for _where, member, *_ in rows):
            how = ("An EPUB's reader reads a page as XML, for which what a <style>, a <title>, "
                   "a <textarea>, or an <xmp> holds is markup; a browser reads it as text, and "
                   "so did the check of the page's source. Where the source's raw HTML puts "
                   "markup in one, take it out. Otherwise: " + how[0].lower() + how[1:])
    die(f"{option}: {len(named)} of {target.name}'s pages hold what can run as a browser "
        "or an EPUB's reader reads them (" + ", ".join(kinds[:4]) + "): " + ", ".join(named[:6])
        + (", ..." if len(named) > 6 else "") + f". {how} {target.name} wasn't put in place.")


def refuse_active_target(target, folder):
    """Under --active-content refuse, the SVGs and PDFs in a target's folder
    as this run built it, as files and inside its EPUBs and Word and
    PowerPoint files, with whatever else an EPUB holds that's markup or a
    PDF (lib/activecontent.py's check_folder), and those Word and
    PowerPoint files themselves (check_office), checked before it's put
    in place: the run's own PDFs, where a page's raw LaTeX, or a
    link to a run: or file: address, which LaTeX writes as an action, can
    put what the pages' check doesn't see; and its pages (built_pages).
    What can run in any stops the run, recorded (note_active), the folder
    not put in place."""
    import activecontent
    pages = built_pages(target, folder)
    if pages:
        stop_for_pages(target, pages, ACTIVE_OPTION["refuse"])
    rows = activecontent.check_folder(folder) + activecontent.check_office(folder)
    # A notice (a PDF/A-4f note in plain text the list doesn't know) is
    # kept and said, and stops nothing.
    notices = [row for row in rows if row[2] in activecontent.NOTICES]
    rows = [row for row in rows if row[2] not in activecontent.NOTICES]
    for where, member, what, count, example in notices:
        shown = where + (f" ({member})" if member else "")
        note_active(f"{target.name}: {where}" + (f", {member}" if member else ""),
                    [(what, count, example)])
        say(f"WARNING: {ACTIVE_OPTION['refuse']}: {what} in {target.name}'s {shown}: "
            f"{activecontent.done(what)}.")
    if not rows:
        return
    for where, member, what, count, example in rows:
        note_active(f"{target.name}: {where}" + (f", {member}" if member else ""),
                    [(what, count, example)], stopped=True)
    named = sorted({where + (f" ({member})" if member else "") for where, member, *_ in rows})
    kinds = []
    for _, _, what, _, _ in rows:
        if what not in kinds:
            kinds.append(what)
    die(f"{ACTIVE_OPTION['refuse']}: {len(named)} of {target.name}'s files hold what can run "
        "as they're read, or can't be read to tell (" + ", ".join(kinds[:4]) + "): " + ", ".join(named[:6])
        + (", ..." if len(named) > 6 else "") + ". "
        + (GIVEN_BACK if target.format == "source" else
           "A page's raw LaTeX can put it in a PDF the run makes, and so can a link to a run: or "
           "file: address, which LaTeX writes as an action, and a page's raw Office markup in a "
           "Word or PowerPoint file: take it out of the page's source.")
        + f" {target.name} wasn't put in place."
        + pikepdf_wanted(activecontent.NO_PIKEPDF in kinds))


def strip_active_target(target, folder):
    """Under --active-content strip, what can run taken out of the SVGs
    and PDFs in a target's folder as this run built it, as files and
    inside its EPUBs and Word and PowerPoint files, and of whatever else
    an EPUB holds that's markup or a PDF (lib/activecontent.py's
    strip_folder): an author's copies, the SVGs Pandoc puts in a Word or
    PowerPoint file, and the run's own PDFs, which a page's raw LaTeX can
    give a script; and a source target's pages, copies of the book's own
    (lib/activecontent.py's strip_pages), where another target's pages
    holding what can run stop the run (built_pages). Said kind by kind
    and recorded (note_active); one that can't be stripped stops the run,
    the folder not put in place."""
    import activecontent
    taken, left = activecontent.strip_folder(folder)
    # A source target's pages are copies of the book's own, stripped as raw
    # HTML is; another target's were written from pages already stripped,
    # so what can run in one stops the run (built_pages).
    if target.format == "source":
        some, kept = activecontent.strip_pages(folder)
        taken += some
        left += kept
    else:
        pages = built_pages(target, folder)
        if pages:
            stop_for_pages(target, pages, ACTIVE_OPTION["strip"])
    # A Word or PowerPoint file can't be stripped as a whole: what's in one
    # the run wrote came from the pages, whose raw Office markup the strip
    # took out, so anything still there stops the run, but a notice (a
    # deck's video of YouTube's or Vimeo's, in a source target's copy).
    for where, member, what, count, example in activecontent.check_office(folder):
        if what in activecontent.NOTICES:
            taken.append((where, member, what, count, example))
        else:
            left.append((where, member, f"{what} ({example})" if example else what))
    found = {}
    for where, member, what, count, example in taken:
        place = f"{target.name}: {where}" + (f", {member}" if member else "")
        note_active(place, [(what, count, example)])
        found.setdefault(what, [0, []])
        found[what][0] += count
        found[what][1].append(where + (f" ({member})" if member else ""))
    gone = {what: entry for what, entry in found.items()
            if what not in activecontent.NOTICES}
    if gone and target.copied:
        by_member = {}
        for where, member, what, count, _example in taken:
            if what in gone:
                by_member.setdefault((where, member), []).append(f"{what} ({count})")
        copy_changed(target, folder, [(*place, "active-content-taken-out", "; ".join(said))
                                      for place, said in by_member.items()])
    if gone:
        say(f"{ACTIVE_OPTION['strip']}: taken out of "
            f"{len({row[0] for row in taken if row[2] in gone})} of "
            f"{target.name}'s files: "
            + ", ".join(f"{what} ({count})" for what, (count, _) in gone.items()) + ".")
    if found:
        warn_stripped({what: (count, places) for what, (count, places) in found.items()},
                      f"{target.name}'s")
    if left:
        for where, member, why in left:
            note_active(f"{target.name}: {where}" + (f", {member}" if member else ""),
                        [(why, 1, "")], stopped=True)
        named = [where + (f" ({member})" if member else "") + f": {why}"
                 for where, member, why in left]
        die(f"{ACTIVE_OPTION['strip']}: {len(named)} of {target.name}'s files hold what can run "
            "as they're read, or can't be read to tell, and can't be stripped: "
            + "; ".join(named[:6])
            + ("; ..." if len(named) > 6 else "") + ". Take it out of each, or leave the file "
            f"out of the book. {target.name} wasn't put in place."
            + pikepdf_wanted(any("pikepdf" in why for _where, _member, why in left)))


def strip_target(target, folder):
    """The pictures in a target's folder as this run built it, their
    metadata stripped at project.strip_metadata (lib/metastrip.py), as
    files and inside the EPUBs, Office files, cartridges, and PDFs it
    holds, a Word or PowerPoint target's own dates kept; what went is the
    part's metadata-stripped.csv, written again with each target, and said
    in one line, and what couldn't be taken out of, in a warning."""
    import metastrip
    level, keep = STRIP
    # A Word file or a deck's PowerPoint file a writer made here is dated
    # by the run's moment, which isn't about a person, and is kept; a
    # copy's (format: source) dates are its editors'. A pdf target's PDFs
    # are the run's, their metadata as the run wrote it; a PDF in any
    # other target is a copy of an author's file.
    rows = metastrip.strip_folder(folder, level, keep,
                                  own_dates=target.format in ("docx", "pptx"),
                                  own_pdfs=target.format == "pdf")
    STRIPPED[:] = [row for row in STRIPPED if row[0] != target.name]
    STRIPPED.extend((target.name, where, member, level, "; ".join(removed))
                    for where, member, removed in rows)
    report = P(target.base).report("metadata-stripped.csv")
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with open(report, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(["Target", "File", "Inside", "Level", "Taken out"])
        writer.writerows(STRIPPED)
    if target.copied and level != "report":
        gone = [(where, member, [what for what in removed if not isinstance(what, metastrip.Left)])
                for where, member, removed in rows]
        copy_changed(target, folder, [(where, member, "metadata-taken-out", "; ".join(what))
                                      for where, member, what in gone if what])
    taken, left = metastrip.sort_rows(rows)
    shown = os.path.relpath(report, target.base)
    if taken:
        verb = "would be taken out at private" if level == "report" else "taken out"
        say(f"{target.name}: metadata {verb} of {len(taken)} file(s) ({shown}).")
    if left:
        count = len({where for where, _member, said in rows
                     if any(isinstance(what, metastrip.Left) for what in said)})
        say(f"WARNING: {target.name}: metadata can't be taken out of {count} file(s), so anything "
            f"in each of who made it, when, and with what is still there: {by_reason(left)}. "
            f"{shown} lists them."
            + pikepdf_wanted(any(metastrip.NO_PIKEPDF in why for why in left)))


def by_reason(files):
    """{why: [name]} in a message's words, no more than six of either."""
    said = [", ".join(names[:6]) + (f", and {len(names) - 6} more" if len(names) > 6 else "")
            + f" ({why})" for why, names in list(files.items())[:6]]
    return "; ".join(said) + ("; ..." if len(files) > 6 else "")


def pikepdf_wanted(wanted=True):
    """What to do, after a message about PDFs pikepdf would have read, or
    nothing where it isn't why. The next run builds again what a target
    built without it, since a stamp holds its version (lib/stamps.py)."""
    return (" Install pikepdf (sudo apt install python3-pikepdf, or pip install pikepdf) and "
            "run again." if wanted else "")


def record_stop(program, code, why):
    """A program a limit may have stopped, for the build record."""
    if PART_BASE is not None and projectpaths.builds_beside():
        import buildrecord
        try:
            buildrecord.write_stop(PART_BASE, PART, program, code, why)
        except OSError:
            pass


def shell_quote(value):
    value = str(value)
    if re.fullmatch(r"[\w./=:@%,+-]+", value):
        return value
    return "'" + value.replace("'", "'\\''") + "'"


# --------------------------------------------------------------------------
# 0. the configuration
# --------------------------------------------------------------------------

class Target:
    """One conversion target, resolved."""

    def __init__(self, name, resolved, base):
        self.name = name
        self.resolved = resolved
        self.format = resolved["format"]
        # Where its build writes, and where its folder is kept: one
        # folder, but in a run that builds each target beside its folder
        # and swaps it in when it's built (put_in_place).
        self.output_dir = os.path.normpath(
            P(base).target_dir(name, resolved["output_dir"]))
        self.place = os.path.normpath(
            P(base).target_place(name, resolved["output_dir"]))
        self.base = base
        self.fingerprint = None      # set once every target is known
        # tables.bands: auto derives from the format, and is resolved here,
        # before targets are compared, so two targets that differ in it
        # don't share a filtered intermediate.
        self.derived = {}
        if resolved["tables.bands"] == "auto":
            self.derived["tables.bands"] = ("group" if self.format in
                                            ("markdown", "asciidoc", "docx")
                                            else "split")
        self.pages_dir = None        # where its filtered intermediates are
        # What it's built from (stamp_targets), where that's recorded, and
        # whether this run built it.
        self.stamp = None
        self.stamp_path = None
        self.swapped = False
        self.current = False         # up to date, and not built this run
        # The EPUB a source target gives back, by its name in the folder,
        # and its report's rows (give_back_epub).
        self.copied = None

    def put_in_place(self, written=()):
        """The target's folder as this run built it, its pictures' metadata
        stripped first (strip_metadata), put where it's kept
        (projectpaths.put_in_place), and written, the files the build
        named in it, as they're named there."""
        built = os.path.abspath(self.output_dir)
        if os.path.lexists(built) and projectpaths.builds_beside():
            # What's stripped and checked here, outside the sandbox, is
            # the folder the build wrote and no link put where it was.
            projectpaths.own_folder(self.base, built)
        if os.path.isdir(built) and STRIP is not None:
            strip_target(self, built)
        if os.path.isdir(built) and ACTIVE == "strip":
            strip_active_target(self, built)
        elif os.path.isdir(built) and ACTIVE == "refuse":
            refuse_active_target(self, built)
        # Built, and so swapped in: its stamp is recorded once the part's
        # run has succeeded (record_stamps), never for a folder an
        # earlier run left.
        self.swapped = self.swapped or os.path.isdir(built)
        self.output_dir = os.path.normpath(
            P(self.base).put_in_place(self.name, self.resolved["output_dir"]))
        if os.path.abspath(self.output_dir) == built:
            return list(written)
        return [os.path.join(self.output_dir, os.path.relpath(os.path.abspath(path), built))
                if os.path.abspath(path).startswith(built + os.sep) else path
                for path in written]

    def __getitem__(self, key):
        if key in self.derived:
            return self.derived[key]
        return self.resolved[key]


# --------------------------------------------------------------------------
# 0.5 what's built: each target's stamp
# --------------------------------------------------------------------------

def target_named_files(target, base, schema, latex_book=False):
    """Each file a target's settings name and its build reads, as the
    inventory of inputs gives it (lib/inputs.py), which the stamp counts
    by: its path settings in the sections it reads, a header or footer
    that names a file, and latex.macros. One the settings may not name,
    or that isn't there, is counted by its path, as missing."""
    import inputs
    return inputs.named_files(base, target.resolved, target.format, PART, schema, latex_book)


def stamp_targets(base, targets, latex_book=False):
    """Each target's stamp, its five digests (lib/stamps.py), and where
    it's recorded: settings, the part's sources, what it reads at the
    project's top, the software, and its options. latex_book for a LaTeX
    book's, every one of which TeX's programs draw for."""
    import stamps
    schema = oerconfig.load_schema(os.path.join(HERE, "schema-conversion.yaml"))
    project_schema = oerconfig.load_schema(
        os.path.join(os.path.dirname(HERE), "lib", "schema-project.yaml"))
    root = os.path.abspath(P(base).top())
    # The dot files the run reads, and no others: a LaTeX book's
    # .latexmkrc with --trust-latexmkrc.
    sources = stamps.tree_digest(P(base).sources(),
                                 allow=LATEXMKRC_NAMES[:1] if LATEXMKRC else (), root=root)
    # packaging.yaml's project: block, which conversion holds the book's
    # names to, and reads for them where project.yaml isn't there.
    packaged = oerconfig.inline_project(P(base).packaging_file()) or {}
    import projectarchive
    said_inputs = projectarchive.run_inputs()
    # A source target of an EPUB's part is made from the EPUB as well
    # (give_back_epub), a source as much as the pages.
    upstream = epub_upstream(base) if any(t.format == "source" for t in targets) else None
    with_upstream = hashlib.sha256((sources + stamps.file_digest(upstream)).encode(
        "utf-8")).hexdigest() if upstream else sources
    for target in targets:
        extra = {"derived": target.derived, "packaging_project": packaged,
                 "environment": stamps.environment_values(target.format)}
        # --allow-read's folders are what LaTeX may read, so they count
        # for a target whose build runs LaTeX with the book's files: a PDF,
        # and every target of a LaTeX book, whose drawings it sets.
        allowed = texreads.ALLOWED if ran_latex(target, latex_book) else []
        target.stamp = stamps.Stamp(
            settings=stamps.settings_digest(schema, project_schema, target.resolved, root,
                                            target.format, extra=extra),
            sources=with_upstream if target.format == "source" else sources,
            top=stamps.top_digest(root, PART, target_named_files(target, base, schema,
                                                                 latex_book)),
            software=stamps.software_digest(stamps.software(target.format, latex_book)),
            # --trust-latexmkrc changes a LaTeX book's own PDF, --allow-read
            # what a target's LaTeX may read, --allow-remote-pictures
            # whether a page's remote pictures are fetched, and
            # --trust-latex what a PDF takes; nothing else of this
            # script's changes a target: the packager's options are
            # counted in a package's stamp. The folders --allow-read gave
            # are kept in the stamp's file too, for the packager to refuse.
            options=stamps.options_digest(dict(
                {"--latexmkrc": True} if LATEXMKRC and target.format == "pdf" else {},
                **({"--allow-read": sorted(allowed)} if allowed else {}),
                **({"--allow-remote-pictures": True} if ALLOW_REMOTE else {}),
                # What a PDF's or a latex target's build takes of the
                # book's LaTeX: one built at another level is built again,
                # and held to this one.
                **({"--trust-latex": TRUST} if TRUST != "yes"
                   and target.format in TEX_FORMATS else {}),
                # Either changes what a target writes, or whether it's
                # written: a target built without it is built again.
                **({"--active-content": ACTIVE} if ACTIVE else {}),
                # What the sandbox was given besides its own: a variable by
                # its name and a hash of its value, a path by its name.
                **({"--sandbox-env": {name: hashlib.sha256(
                    os.environ.get(name, "").encode("utf-8")).hexdigest()[:16]
                    for name in sorted(SANDBOX_ENV)}} if SANDBOX_ENV else {}),
                **({"--sandbox-read": sorted(SANDBOX_READ)} if SANDBOX_READ else {}),
                # What the colophon says of the inputs: a release's digest,
                # or a draft (lib/projectarchive.py).
                **({"inputs": " ".join(said_inputs)} if said_inputs
                   and said_inputs[0] in ("release", "draft") else {}))),
            allowed=allowed)
        target.stamp_path = P(base).stamp_file(stamps.stamp_name("target", target.name))


def ran_latex(target, latex_book=False):
    """Whether a target's build runs LaTeX with the book's files, which
    --allow-read lets read outside the project: a PDF's, a LaTeX
    target's, and every target's of a LaTeX book (stamps.TEX_FORMATS)."""
    import stamps
    return target.format in stamps.TEX_FORMATS or bool(latex_book)


def target_present(target):
    """Whether what a target's last build left is where it's kept: its
    folder, and the archive its archive setting asks for."""
    if not os.path.isdir(target.place) or os.path.islink(target.place):
        return False
    kind = str(target["archive"] or "none")
    return kind == "none" or os.path.isfile(
        target.place + (".zip" if kind == "zip" else ".tar.gz"))


def targets_to_build(targets, rebuild=False, together=()):
    """The targets this run builds, and those up to date: a target whose
    stamp is the one recorded at its last successful build, and whose
    folder is there, isn't built, unless rebuild (--rebuild). A target of
    a format in together is built whenever another is, since it's made
    in the same step as the part's reports (a PowerPoint deck's copies).
    Each one built is said to be, and why; each up to date is marked
    current, and its folder left as it is."""
    import stamps
    if rebuild:
        for target in targets:
            say(f"{target.name}: built, since --rebuild asks for it.")
        return list(targets), []
    build, current, why = [], [], {}
    for target in targets:
        old = stamps.read_stamp(target.stamp_path)
        if old is not None and not stamps.changed(old, target.stamp) \
                and target_present(target):
            current.append(target)
        else:
            build.append(target)
            why[target.name] = stamps.why(old, target.stamp)
    if build:
        for target in [t for t in current if t.format in together]:
            current.remove(target)
            build.append(target)
            why[target.name] = "the part's other targets are, and its copies are made with them"
    for target in targets:
        if target.name in why:
            say(f"{target.name}: built, since {why[target.name]}.")
    for target in current:
        target.current = True
    if current:
        one = len(current) == 1
        say("Up to date, and not built: " + ", ".join(t.name for t in current)
            + (" (its stamp is its last build's; --rebuild builds it anyway)." if one else
               " (their stamps are their last builds'; --rebuild builds them anyway)."))
    return build, current


def record_stamps(targets, base=None):
    """Each stamp of a target this run built and put in place, recorded
    once the part's run has succeeded, so a build that fails records
    none and is tried again next time; and what the part's run knows for
    the build record (lib/buildrecord.py)."""
    import stamps
    for target in targets:
        if target.stamp is not None and target.swapped and target_present(target):
            stamps.write_stamp(target.stamp_path, target.stamp)
    if base is not None:
        if projectpaths.builds_beside():
            import texrecord
            for target in targets:
                if target.stamp is not None and target.swapped and target_present(target):
                    try:
                        texrecord.promote(base, target.name)
                    except OSError as exc:
                        say(f"NOTE: the build record won't say what LaTeX built {target.name} "
                            f"with: {exc}.")
        record_part(base, targets)


def record_part(base, targets):
    """This part's piece of the build record (lib/buildrecord.py)."""
    if projectpaths.builds_beside():
        import buildrecord
        try:
            buildrecord.write_part(base, PART, targets, LIMITS, SANDBOX_ENV, SANDBOX_READ,
                                   texreads.ALLOWED,
                                   len({pair for part, remote in REMOTE_SAID if part == PART
                                        for pair in remote}))
        except OSError as exc:
            say(f"NOTE: the build record won't say what the part {PART} built: {exc}.")


def kept_outputs(target):
    """What the output check reads of a target this run didn't build,
    from its folder, so the part's report still covers every target:
    its pages, EPUBs, PDFs, or PowerPoint files."""
    wanted = {"html": ".html", "revealjs": ".html", "epub3": ".epub", "pdf": ".pdf",
              "pptx": ".pptx", "source": ".epub"}.get(target.format)
    if not wanted or not os.path.isdir(target.place):
        return []
    found = []
    for here, dirs, names in os.walk(target.place):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(here, d)))
        found += [os.path.join(here, n) for n in sorted(names)
                  if n.lower().endswith(wanted) and os.path.isfile(os.path.join(here, n))]
    return found


# What the output check finds depends on, beside the outputs: its flags,
# and which validators the environment names.
CHECK_VARIABLES = ("EPUBCHECK_JAR", "VNU_JAR", "VERAPDF", "VERAPDF_WCAG")


def check_record(args):
    """What the part's output check was last run with, as recorded beside
    the stamps: a run whose targets are all up to date checks them again
    only when this has changed (recheck_outputs)."""
    return {"flags": output_check_flags(args, True),
            "environment": {name: os.environ.get(name) for name in CHECK_VARIABLES}}


def check_record_path(base):
    return P(base).stamp_file(f"check-{PART}.json")


def write_check_record(base, args):
    import stamps
    stamps._write_json(check_record_path(base), check_record(args))


def recheck_outputs(base, targets, args, slides=False):
    """A part whose targets are all up to date isn't read, and its reports
    aren't written again, but for the output check's, when it's asked
    for with other flags or other validators than it was last run with
    (--wcag after a run without, say): the targets' folders are checked
    as they are, into the part's report. A part of decks says so, and
    --rebuild checks them."""
    import stamps
    last = stamps.read_json(check_record_path(base))
    if last == check_record(args) or not os.path.isfile(CHECK_TOOL):
        return
    if slides:
        say("NOTE: the output check isn't run again on the decks' outputs, which are up to "
            "date; --rebuild builds them and checks them as asked.")
        return
    found = {fmt: [p for t in targets if (t.format if t.format != "source" else "epub3") == fmt
                   for p in kept_outputs(t)] for fmt in ("html", "epub3", "pdf")}
    report = P(base).report(targets[0]["reports.output_check"])
    command = [sys.executable, CHECK_TOOL, "--from-run", "--report", report] \
        + output_check_flags(args, any(found.values())) + found["html"]
    for epub in found["epub3"]:
        command += ["--epub", epub]
    for target in targets:
        if target.format == "source":
            command += ["--authored", target.output_dir]
    for pdf in found["pdf"]:
        command += ["--pdf", pdf]
    run(command, check=False)
    write_check_record(base, args)


def kept_losses(report, targets):
    """The rows of the fidelity report an earlier run wrote for targets
    this run didn't build, as write_fidelity takes them, so the report
    still covers them."""
    names = {t.name for t in targets}
    if not names or not os.path.isfile(report):
        return []
    with open(report, encoding=sidecars.CSV_ENCODING, newline="") as fh:
        rows = list(csv.reader(fh))
    return [tuple(row[:4]) for row in rows[1:] if len(row) >= 4 and row[0] in names]


def book_sources(base):
    """The files at the top of base a book is read from, by their
    extension, apart from a repository's files about itself (README.md and
    the rest), which a folder of decks may have too."""
    return sorted(os.path.basename(p) for p in glob.glob(P(base).source("*"))
                  if os.path.isfile(p) and p.lower().endswith(SOURCE_EXTENSIONS)
                  and os.path.basename(p).lower() not in REPOSITORY_FILES)


def unread_sources(base, pages, extensions=SOURCE_EXTENSIONS):
    """The files among the part's sources that would be pages but for their
    extension, as [(name, the name it would be read under)]: one written
    with a capital in it (chapter-2.DOCX, as some systems and cameras name
    files), or another of the format's own (chapter-2.htm), in the part's
    folder or, for a finished page or Markdown, its pass-through one. A
    run reads extensions in small letters, so each was left out of the
    book with nothing said. Not a repository's files about itself, Word's
    lock files, or one beside a page of its name (pages, the run's own),
    which is likely what that was made from."""
    found = []
    passthrough = passthrough_dir(base)
    for folder, read in ((P(base).sources(), extensions),
                         (passthrough, (".html", ".md") if extensions is SOURCE_EXTENSIONS
                          else ())):
        for name in sorted(os.listdir(folder)) if folder else []:
            path = os.path.join(folder, name)
            stem, ext = os.path.splitext(name)
            meant = OTHER_EXTENSIONS.get(ext.lower(), ext.lower())
            if ext == meant or meant not in read or name.startswith((".", "~$")) \
                    or (stem + meant).lower() in REPOSITORY_FILES \
                    or page_name_of(name) in pages or not os.path.isfile(path):
                continue
            shown = os.path.relpath(path, P(base).sources()).replace(os.sep, "/")
            found.append((shown, os.path.splitext(shown)[0] + meant))
    return found


def say_unread(base, pages, extensions=SOURCE_EXTENSIONS):
    """Warn of the files left out of the book for how their extension is
    written (unread_sources). A warning and not a stop, since a page can
    link to such a file for its readers to download."""
    found = unread_sources(base, pages, extensions)
    if found:
        say(f"WARNING: {len(found)} file(s) here are left out of the book for how their "
            "extension is written: " + ", ".join(
                f"{projectpaths.shown(name)} ({projectpaths.shown(meant)} would be read)"
                for name, meant in found[:4])
            + (", ..." if len(found) > 4 else "") + ". Rename each that's one of its pages.")


def named_as_options(base):
    """The sources at the top of the part's folder, and the LaTeX masters
    anywhere in it (latex.main), whose names begin with "-": the run
    stops on them before anything is read. A program reads such a name
    as one of its options, so Pandoc took a master named
    --lua-filter=notes.tex for an order to run notes.tex as a Lua
    program. Every name the run gives a program itself is ./NAME where it
    begins with "-" (projectpaths.argument), but a master's goes on from
    latexmk to the programs it runs, BibTeX's and makeindex's among
    them."""
    import deckrun
    found = [name for name in book_sources(base) + deckrun.deck_sources(base, saved=False)
             + decksave.other_decks(base) if name.startswith("-")]
    return found + [master for master in latex_masters(base, quiet=True)
                    if os.path.basename(master).startswith("-") and master not in found]


def slides_run(base, decks, targets, project, paths, reports, args, first, archive=True,
               math=None):
    """A folder of PowerPoint decks: each checked, the decisions it needs
    written to the reports, and each format: source target given a copy of
    each deck with the decisions made so far written in (deckrun.py), the
    copies then checked. A target of another format converts the decks
    after it (main, PPTX_RUN), which archives every target at its end;
    archive is off then. No cartridge: a package made from a book's
    pages holds the decks (package_book)."""
    import deckrun
    if not decks:
        die("project.kind is slides, but there's no deck here: no PowerPoint deck "
            "(.pptx), and nothing written in Markdown (.md).")
    others = book_sources(base)
    if others:
        say(f"NOTE: {len(others)} file(s) here are left out ("
            + ", ".join(others[:4]) + (", ..." if len(others) > 4 else "")
            + f"): the part {PART} is slides (project.kind), and a slides run reads "
            "decks, PowerPoint or Markdown.")
    say(f"Slides: {len(decks)} PowerPoint deck(s), each checked"
        + (" and remediated" if any(t.format == "source" for t in targets) else "")
        + " on its own" + (" (project.kind)." if KIND_DECLARED == "slides" else
                           f", since they're all src/{PART}/ holds."))
    import pptxremediate
    import zipfile
    # Each deck's language, decided as a book's pages' are, its sidecar
    # rows keyed on its name as its other sidecars' are, or its page's.
    match_language_rows(paths, {safe_stem(name[:-5]): [pptxremediate.deck_name(name)]
                                for name in decks})

    def copy_language(name, path, deck):
        stem = safe_stem(name[:-5])
        LANGUAGE_NAMES[stem] = pptxremediate.deck_name(path)
        PAGE_SOURCES[stem] = ("pptx", name)
        with zipfile.ZipFile(path) as archive:
            props = languages.custom_properties(archive)
        LANGUAGES[stem] = languages.decide(
            LANGUAGE_ROWS.get(stem), languages.deck_own(deck, props, name),
            project["language"])
        # Written into a copy only when the project declares it, as a book's
        # copies get it: the schema's default is nobody's decision.
        return languages.for_copy(LANGUAGES[stem], LANGUAGE_DECLARED)

    code = deckrun.run(
        base, decks, targets, paths, reports,
        language=project["language"] if LANGUAGE_DECLARED else None,
        alt_max_chars=first["images.alt_max_chars"],
        alt_placeholders=first["images.alt_placeholders"] or (),
        check_only=args.check_only, say=say, copy_language=copy_language, math=math,
        document_size=LIMITS.document_size)
    if SAVE_FAILED:
        code = code or 1
    report_languages(project, reports, paths)
    warn_unreviewed(paths)
    if not args.check_only:
        # The copies, checked where they were written, in their folders.
        for target in targets:
            if target.format == "source":
                target.put_in_place()
    if not archive:
        return code
    if not args.check_only and code == 0:
        archive_targets([t for t in targets if t.format == "source"], base)
        record_stamps(targets, base)
        if projectpaths.builds_beside():
            write_check_record(base, args)
    elif not args.check_only and any(str(t["archive"] or "none") != "none" for t in targets):
        say("NOTE: nothing was archived, since a deck couldn't be read or a copy couldn't be "
            "read back; the copies that were written are in their folders.")
    return code


def declared_kind(documents):
    """project.kind as the files give it, the later winning, or None when
    none does: a folder of decks alone is slides without saying so, but
    one that says book is a book."""
    kind = None
    for doc in documents:
        if (doc.project or {}).get("kind") is not None:
            kind = str(doc.project["kind"])
    return kind


def unread_project(base):
    """Return the message that explains why project.yaml can't be read, or
    None if it can be read or doesn't exist. load_targets prints the same
    message for a project with one part. The causes are a YAML error
    (reported with its line and column), a block that appears twice, bytes
    that aren't UTF-8, a top-level key that belongs under project:, and a
    file the operating system won't open."""
    import inputs
    try:
        oerconfig.load_document(P(base).project_file(), inputs.schemas()[1])
    except FileNotFoundError:
        return None
    except oerconfig.ConfigError as exc:
        return str(exc)
    return None


def project_parts(base):
    """A project's parts and the kind of each, in the order built, and the
    part a target with no part: is made from.

    The parts are the ones project.yaml names (project.parts). A project
    that names none has one, the folder src/ holds, which is a book or
    slides as project.kind or its sources say. If project.yaml names no
    parts and src/ holds more than one folder, this function stops the run
    and prints the parts: lines to add to project.yaml, or to create
    project.yaml with if the project has none. If project.yaml can't be
    read, it prints the reason instead (unread_project). A part of kind
    files travels with the project and is never built."""
    import yaml
    try:
        with open(P(base).project_file(), encoding="utf-8") as fh:
            data = oerconfig.safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        data = {}                 # load_targets says what's wrong with it
    block = data.get("project") if isinstance(data, dict) else None
    declared = block.get("parts") if isinstance(block, dict) else None
    if isinstance(declared, dict) and declared:
        parts = {str(name): (str(value.get("kind") or "book")
                             if isinstance(value, dict) else "book")
                 for name, value in declared.items()}
    else:
        found = [name for name in sorted(os.listdir(P(base).top("src")))
                 if os.path.isdir(P(base).top("src", name)) and not name.startswith(".")]
        if len(found) > 1:
            # An unreadable project.yaml looks here like one that names no
            # parts, so check for that first. load_targets makes the same
            # check, but it runs after this function.
            why = unread_project(base)
            if why:
                die(projectpaths.lines(
                    why, "", "Stopping: TextbookImprover can't tell what the folders in "
                    f"src/ ({', '.join(found)}) are for until {PROJECT_NAME} is fixed. "
                    "Nothing was converted."))

            def looks(name):
                # A folder that the user can't read is guessed by its name
                # alone; the run that builds the part stops for it.
                folder = P(base).top("src", name)
                files = [f for f in ([] if projectpaths.no_permission(folder) else os.listdir(folder))
                         if not f.startswith(".") and os.path.isfile(os.path.join(folder, f))]
                decks = [f for f in files if f.lower().endswith(
                    (".pptx", ".ppt", ".odp", ".key"))]
                return "slides" if name == "slides" or (decks and len(decks) == len(files)) \
                    else "book"
            named = [line for name in found
                     for line in (f"    {name}:", f"      kind: {looks(name)}")]
            folders = f"src/ holds {len(found)} folders ({', '.join(found)}), but "
            todo = (f"{PROJECT_NAME} doesn't list each folder and its kind under parts:. Add "
                    f"the parts: lines below to the project: block in {PROJECT_NAME}:"
                    if os.path.exists(P(base).project_file()) else
                    f"the project has no {PROJECT_NAME} to list each folder and its kind. Create "
                    f"{PROJECT_NAME} in the project's folder, with these lines:")
            die(projectpaths.lines(
                folders + todo, "",
                "project:", "  parts:", *named, "",
                "TextbookImprover guessed each kind from the folder's name and files. Correct "
                "any kind that is wrong: book for a book's pages, slides for slide decks, or "
                "files for a folder that should not be converted. Nothing was converted."))
        parts = {name: None for name in found}
    built = {name: kind for name, kind in parts.items() if kind != "files"}
    default = projectpaths.BOOK if projectpaths.BOOK in built or len(built) != 1 \
        else next(iter(built))
    return built, default


def old_places(base):
    """The sidecars: and reports: settings a project's conversion.yaml
    still has, as dotted names. In a project with a folder for each part
    a sidecar has its name in sidecars/<part>/ and a report in
    output/reports/<part>/, so neither setting says anything a run may
    follow."""
    import yaml
    try:
        with open(P(base).config_file(), encoding="utf-8") as fh:
            data = oerconfig.safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        return []
    found = []
    blocks = [("defaults", data.get("defaults"))] if isinstance(data, dict) else []
    targets = data.get("targets") if isinstance(data, dict) else None
    if isinstance(targets, dict):
        blocks += [(f"targets.{name}", block) for name, block in targets.items()]
    for where, block in blocks:
        if isinstance(block, dict):
            found += [f"{where}.{section}" for section in ("sidecars", "reports")
                      if block.get(section) is not None]
    return found


def isbn_hyphens(base):
    """The hyphens of the project's ISBNs checked against the ISBN
    agency's ranges, outside the sandbox, where the range message can be
    read from its cache or fetched (lib/isbnranges.py): a warning said for
    each that can't be checked, and the run stopped for each whose hyphens
    are elsewhere. A setting that isn't an ISBN is the settings check's to
    report. An ISBN written without hyphens is shown as written, and the
    run says how the agency's ranges hyphenate it, for the author to
    write in. An edition's ISBNs are checked as the book's are
    (isbnranges.checked, which build-epub.py, build-pdf.py, and
    build-cartridge.py run by hand make too)."""
    lines, stop = isbnranges.checked(P(base))
    for line in lines:
        say(line)
    if stop:
        die("Stopping: an ISBN's hyphens aren't where its agency puts them, and a colophon "
            "would show them so. Nothing was converted.")


def part_setting(base, part, key):
    """What project.yaml says for one of a part's own settings, or None."""
    import yaml
    try:
        with open(P(base).project_file(), encoding="utf-8") as fh:
            data = oerconfig.safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        return None
    try:
        return data["project"]["parts"][part].get(key)
    except (KeyError, TypeError, AttributeError):
        return None


def project_setting(base, key):
    """What project.yaml says for one of the project's settings, or None."""
    import yaml
    try:
        with open(P(base).project_file(), encoding="utf-8") as fh:
            return (oerconfig.safe_load(fh) or {})["project"].get(key)
    except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError):
        return None


# The unpacker for each name a part's from may give (oerconfig.UNPACKERS);
# "archive" is a plain zip or tar, unpacked here.
UNPACKER_SCRIPTS = {"cartridge": "unpack-cartridge.py", "cnx": "unpack-cnx.py",
                    "epub": "unpack-epub.py", "jekyll": "unpack-jekyll.py",
                    "site": "unpack-site.py"}
# A part's upstream file isn't among what a run makes or what a part is
# made of.
NOT_UPSTREAM = ("src", "output", "sidecars", "originals")


def metadata_kept(base):
    """project.keep_metadata as a list, and a sentence where it, or
    project.yaml, can't be read (else None)."""
    import metastrip
    import yaml
    try:
        with open(P(base).project_file(), encoding="utf-8") as fh:
            data = oerconfig.safe_load(fh) or {}
    except FileNotFoundError:
        data = {}
    except (OSError, yaml.YAMLError) as exc:
        return [], f"{PROJECT_NAME} can't be read ({exc})."
    block = data.get("project") if isinstance(data, dict) else None
    keep = (block or {}).get("keep_metadata") if isinstance(block, dict) else None
    keep = keep if isinstance(keep, list) else [] if keep in (None, "") else [keep]
    keep = [str(k).strip() for k in keep if str(k).strip()]
    problems = metastrip.check_keep(keep)
    if problems:
        return keep, f"{PROJECT_NAME}: project.keep_metadata: {problems[0]}."
    return keep, None


def first_run_unpacked(base):
    """Whether this is a never-packed project's first run: no manifest at
    its top (projectarchive.NAME), and no build record in output/, which
    every run writes when it ends."""
    import buildrecord
    import projectarchive
    top = P(base).top()
    return not os.path.lexists(projectarchive.path_of(top)) \
        and not os.path.lexists(os.path.join(top, "output", buildrecord.NAME))


def report_source_metadata(base, part, run=None):
    """A never-packed project's first run (first_run_unpacked): what the
    strip's default level, private, would take out of the part's own
    files, project.keep_metadata kept, listed in the part's
    source-metadata.csv and said in a line naming --strip-sources; nothing
    changed, the files parsed as --strip-sources parses them, in the
    sandbox (run). A part with a from, whose files its upstream file
    gives and --strip-sources refuses, isn't looked at, and neither is
    one whose keep_metadata the run will stop on."""
    import sourcestrip
    if part_upstream(base, part) is not None:
        return
    keep, problem = metadata_kept(base)
    if problem:
        return
    work = os.path.join(P(base).top(), "output", "work", "source-metadata", part)
    try:
        found = sourcestrip.would_strip(P(base).sources(part), work, "private", keep, run,
                                        under=os.path.join(P(base).top(), "output", "work"))
    except (sourcestrip.Stop, OSError) as exc:
        say(f"NOTE: the part's own files weren't looked at for metadata the strip would take "
            f"out ({exc}).")
        return
    report = P(base).report("source-metadata.csv")
    if not found:
        return
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with projectpaths.open_below(P(base).top(), report, encoding=sidecars.CSV_ENCODING,
                                 newline="") as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(["File", "Inside", "What would go"])
        for below, what in found:
            for member, removed in what:
                writer.writerow([below, member, removed])
    say(f"NOTE: {len(found)} of the part's own files carry metadata that every output is "
        "stripped of, at the default level, private: a camera's position or serial number, "
        f"an editor's name, and the like ({os.path.relpath(report, P(base).top())}). The "
        "sources keep it, and an archive packed from them would hold it; --strip-sources "
        f"takes it out of them, each original kept in originals/{part}/. Said on a project's "
        "first run, before it's packed.")


def strip_sources(base, part, level, run=None):
    """--strip-sources: the part's own files stripped of their metadata at
    the level, project.keep_metadata kept, each original kept in
    originals/<part>/ and each mark of a download moved there
    (lib/sourcestrip.py), a deck's sidecar keys moved to its stripped
    pictures, and said; outside the sandbox, where the sources are
    read-only, the files parsed inside it by run (None: here, with
    --no-sandbox). A part with a from is refused: its sources are what
    its upstream file unpacks to."""
    import sourcestrip
    if part_upstream(base, part) is not None:
        die(f"--strip-sources changes a part's own files, and project.parts.{part}.from "
            f"names the upstream file src/{part}/ is unpacked from, which would no longer "
            "match it. Nothing was stripped or converted.")
    keep, problem = metadata_kept(base)
    if problem:
        die(f"{problem} Nothing was stripped or converted.")
    # A deck's keys are given its stripped pictures' in sidecars made
    # UTF-8 first, as the run makes them anyway.
    make_sidecars_utf8(base)
    top = P(base).top()
    originals = os.path.join(top, "originals", part)
    work = os.path.join(top, "output", "work", "strip-sources", part)
    try:
        done = sourcestrip.strip_sources(P(base).sources(part), originals,
                                         os.path.join(top, "sidecars", part), work, level, keep,
                                         run, under=os.path.join(top, "output", "work"))
    except (sourcestrip.Stop, OSError) as exc:
        die(f"--strip-sources: {exc}. What was stripped before it stopped is in "
            f"originals/{part}/{sourcestrip.RECORD}. Nothing was converted.")
    record = f"originals/{part}/{sourcestrip.RECORD}"
    if done["files"]:
        say(f"--strip-sources: metadata taken out of {len(done['files'])} of the part's files at "
            f"{level}, each original kept in originals/{part}/ and what went in {record}.")
    else:
        say("--strip-sources: nothing " + ("was taken" if done["left"] else "to take")
            + f" out of the part's files at {level}.")
    if done["marks"]:
        say(f"--strip-sources: {len(done['marks'])} mark(s) of a download "
            f"(name:Zone.Identifier) moved to originals/{part}/, each in {record}.")
    if done["keys"]:
        say(f"--strip-sources: {len(done['keys'])} key(s) of a deck's picture in the part's "
            f"sidecars given the stripped picture's, each in {record}.")
    for name in done["unkeyed"]:
        say(f"WARNING: --strip-sources: sidecars/{part}/{name} isn't UTF-8, so its keys of a "
            f"deck's picture weren't given the stripped picture's; {record} doesn't list them. "
            "Make it UTF-8 and key its rows by the new pictures, as the run's report names them.")
    for below, why in done["left"]:
        say(f"NOTE: --strip-sources: src/{part}/{below}: {why}.")


def report_active_content(base, part):
    """What the part's files can do besides be read (lib/activecontent.py):
    macros, scripts, actions, embedded objects, and the like, each file's
    a row of the part's active-content.csv, with where a file marked as
    downloaded came from, and said in one line; the report taken away
    when there's nothing. Read in the sandbox, where the run is; nothing
    in a file is run or taken out."""
    import activecontent
    import stamps
    import zonemarks
    sources = P(base).sources(part)
    top = P(base).top()
    rows = []
    for root, dirs, names in os.walk(sources):
        dirs[:] = sorted(d for d in dirs if not stamps.skipped(d, True)
                         and not os.path.islink(os.path.join(root, d)))
        for name in sorted(names):
            path = os.path.join(root, name)
            if stamps.skipped(name) or os.path.islink(path) or not os.path.isfile(path) \
                    or not activecontent.checked(name, path) or filekinds.lock_file(path):
                continue
            found = activecontent.check(path)
            if not found:
                continue
            mark = zonemarks.read_mark(path + zonemarks.SUFFIX) \
                if os.path.isfile(path + zonemarks.SUFFIX) \
                and not os.path.islink(path + zonemarks.SUFFIX) else None
            came = ""
            if mark is not None:
                came = zonemarks.zone_name(mark["zone"]) \
                    + (f", {mark['address']}" if mark["address"] else "")
            where = os.path.relpath(path, top).replace(os.sep, "/")
            rows += [(where, inside, what, count, example, came)
                     for inside, what, count, example in found]
    report = P(base).report("active-content.csv")
    if not rows:
        if os.path.isfile(report) and not os.path.islink(report):
            os.remove(report)
        return
    with open(report, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(["File", "Inside", "What", "Count", "Example", "Downloaded"])
        writer.writerows(rows)
    # --active-content refuse stops for any but a notice, a book's embedded
    # player among them (activecontent.PLAYERS), and a deck's video of
    # YouTube's or Vimeo's (ONLINE_VIDEOS). --active-content strip takes what
    # can run out of a page as it's read (active_pages) and out of an SVG
    # or a PDF in each target's copy (strip_active_target), and stops for
    # the rest, which are copied as they are: a picture of another kind,
    # a deck, an Office file a page links to, and any file in the
    # pass-through folder.
    # A notice stops nothing: each target's copy says it (refuse_active_target,
    # strip_active_target).
    rows_stopping = [row for row in rows if row[2] not in activecontent.NOTICES]
    stopping = rows_stopping if ACTIVE == "refuse" else [
        row for row in rows_stopping
        if not ((row[0].lower().endswith(SOURCE_EXTENSIONS)
                 or activecontent.strippable(os.path.join(top, row[0])))
                and not (PASSTHROUGH and f"/{PASSTHROUGH}/" in "/" + row[0]))] \
        if ACTIVE == "strip" else []
    if stopping:
        named = sorted({row[0] for row in stopping})
        what = sorted({row[2] for row in stopping})
        for row in stopping:
            note_active(row[0] + (f", {row[1]}" if row[1] else ""), [(row[2], row[3], row[4])],
                        stopped=True)
        die(f"{ACTIVE_OPTION[ACTIVE]}: "
            f"{len(named)} of the part's files hold what can run as they're read, or "
            "can't be read to tell ("
            + ", ".join(what[:4]) + "): " + ", ".join(named[:6])
            + (", ..." if len(named) > 6 else "") + f" ({os.path.relpath(report, top)}). "
            + ("Take it out of each, or leave the file out of the book. "
               if ACTIVE == "refuse" else "The run copies these as they are and can't take "
               "it out of them: take it out of each, or leave the file out of the book. ")
            + "Nothing was converted."
            + pikepdf_wanted(activecontent.NO_PIKEPDF in what))
    left, holding, internet = {}, set(), set()
    for where, _inside, what, _count, _example, came in rows:
        if came.startswith("the internet"):
            internet.add(where)
        if not activecontent.is_unread(what):
            holding.add(where)
        elif where not in left.setdefault(what, []):
            left[what].append(where)

    def downloaded(files):
        among = len(files & internet)
        return f", {among} of them downloaded from the internet" if among else ""
    if left:
        unread = {name for names in left.values() for name in names}
        from_there = downloaded(unread)
        say(f"WARNING: {len(unread)} of the part's files{from_there}{',' if from_there else ''} "
            "can't be read to tell whether they hold macros, scripts, actions, or "
            f"embedded objects: {by_reason(left)}. {os.path.relpath(report, top)} lists them."
            + pikepdf_wanted(activecontent.NO_PIKEPDF in left))
    if not holding:
        return
    say(f"NOTE: {len(holding)} of the part's files hold what a document can do besides be read: "
        "macros, scripts, actions, or embedded objects" + downloaded(holding)
        + f" ({os.path.relpath(report, top)}). The check reads their structure and runs "
        "nothing in them, and it isn't a virus scan: look at each before you publish the "
        "book.")


# What --active-content refuse stopped the run for, or --active-content strip
# took out, in this part: (where, what, count, example, what was done),
# kept as the run goes in the part's active-content-outcome.csv and its
# piece of the build record (record_active), so what shows the book can
# say a page isn't as its source would have made it, and why.
ACTIVE_OUTCOME = []
ACTIVE_OUTCOME_HEADER = ["Where", "What", "Count", "Example", "Outcome"]


def note_active(where, rows, stopped=False):
    """rows, [(what, count, example)] found in where, added to the part's
    outcome (ACTIVE_OUTCOME) and recorded; stopped: the run stops for
    them, under either option."""
    import activecontent
    for what, count, example in rows:
        ACTIVE_OUTCOME.append((where, what, count, example,
                               "stopped the run" if stopped or (
                                   ACTIVE == "refuse" and what not in activecontent.NOTICES)
                               else activecontent.done(what)))
    record_active()


def record_active():
    """The part's active-content-outcome.csv, written again from
    ACTIVE_OUTCOME, or taken away when there's nothing in it, and its
    piece of the build record (lib/buildrecord.py's write_active)."""
    if PART_BASE is None:
        return
    report = P(PART_BASE).report("active-content-outcome.csv")
    if not ACTIVE_OUTCOME:
        if os.path.isfile(report) and not os.path.islink(report):
            os.remove(report)
    else:
        os.makedirs(os.path.dirname(report), exist_ok=True)
        with open(report, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
            writer = sidecars.csv_writer(fh)
            writer.writerow(ACTIVE_OUTCOME_HEADER)
            writer.writerows(ACTIVE_OUTCOME)
    if projectpaths.builds_beside():
        import buildrecord
        try:
            buildrecord.write_active(PART_BASE, PART,
                                     f"--active-content {ACTIVE}" if ACTIVE else None,
                                     ACTIVE_OUTCOME)
        except OSError as exc:
            say(f"NOTE: the build record won't say what was done with what can run in the "
                f"part {PART}'s pages: {exc}.")


def warn_stripped(found, where):
    """Under --active-content strip, a WARNING for each kind of thing taken
    out, saying what was done with it: found, {what: (count, [where])}."""
    import activecontent
    for what, (count, places) in found.items():
        places = sorted(set(places))
        shown = ", ".join(places[:6]) + (", ..." if len(places) > 6 else "")
        say(f"WARNING: {ACTIVE_OPTION['strip']}: {what} ({count}) in {where}"
            + (f" {shown}" if shown else "") + f": {activecontent.done(what)}.")


def report_downloads(base, part):
    """The part's files Windows marks as downloaded (name:Zone.Identifier,
    lib/zonemarks.py), its upstream file's among them, listed in the
    part's downloaded-sources.csv, and said in one line; the report taken
    away when there are none. The marks themselves are no file of the
    book's, and no output holds them."""
    import zonemarks
    top = P(base).top()
    rows = zonemarks.marks(P(base).sources(part), top)
    upstream = part_upstream(base, part)
    if upstream is not None and os.path.isdir(upstream[1]):
        rows += zonemarks.marks(upstream[1], os.path.realpath(top))
    elif upstream is not None:
        mark = upstream[1] + zonemarks.SUFFIX
        if os.path.isfile(mark) and not os.path.islink(mark):
            rows.append((upstream[0].replace(os.sep, "/"), zonemarks.read_mark(mark)
                         or {"zone": None, "address": "", "referrer": ""}))
    report = P(base).report("downloaded-sources.csv")
    if not rows:
        if os.path.isfile(report) and not os.path.islink(report):
            os.remove(report)
        return
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with projectpaths.open_below(P(base).top(), report, encoding=sidecars.CSV_ENCODING,
                                 newline="") as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(["File", "Zone", "Address", "Referrer"])
        for marked, mark in rows:
            writer.writerow([marked, zonemarks.zone_name(mark["zone"]), mark["address"],
                             mark["referrer"]])
    internet = sum(1 for _, mark in rows if mark["zone"] == 3)
    say(f"NOTE: {len(rows)} of the part's files carry Windows' mark of a download"
        + (f", {internet} from the internet" if internet else "")
        + f" ({os.path.relpath(report, top)}). The marks (name:Zone.Identifier) aren't "
        "files of the book's: no output holds them.")


def part_upstream(base, part):
    """A part's upstream file, as project.yaml's from names it: (path in
    the project, its real path, unpacker, options), or None when the part
    names none. The path is checked here, since it's read and handed to a
    program: it stays in the project, links followed, outside the folders
    a run makes and the parts' own. An unpacker left out is told from the
    file, where that can be told."""
    named = part_setting(base, part, "from")
    if not named:
        return None
    what = f"project.parts.{part}.from"
    if isinstance(named, dict) and "address" in named:
        return fetched_upstream(base, part, named, what)
    name = str(named.get("file") if isinstance(named, dict) else named)
    unpacker = named.get("unpacker") if isinstance(named, dict) else None
    options = oerconfig.from_options(named)
    pieces = [piece for piece in name.replace("\\", "/").split("/") if piece not in ("", ".")]
    root = os.path.realpath(P(base).top())
    real = os.path.realpath(os.path.join(root, *pieces))
    if os.path.isabs(name) or ".." in pieces or not pieces \
            or any(piece.startswith(".") for piece in pieces) \
            or pieces[0].lower() in NOT_UPSTREAM \
            or real == root or os.path.commonpath([root, real]) != root \
            or os.path.relpath(real, root).split(os.sep)[0].lower() in NOT_UPSTREAM:
        die(f"{what} is {name!r}, which a run doesn't read as a part's upstream file: it's a "
            "path inside the project, from its top (upstream/book.zip), that leads nowhere "
            "else when links are followed, not into src/, output/, sidecars/, or originals/, "
            "and not a name beginning with a dot. Nothing was converted.")
    # The rest of from as loading the settings checks it, now: an option
    # the unpacker isn't to take here would reach its command line, and
    # unpacking comes before the settings are loaded, and the sandbox.
    problems = oerconfig.from_problems(named, what)
    if problems:
        die(projectpaths.lines(*problems, "Nothing was unpacked or converted."))
    if not os.path.exists(real):
        # A project archive packed without --with-upstream records the
        # file and holds the part's sources, which are then the part's.
        held = os.listdir(P(base).sources(part)) if os.path.isdir(P(base).sources(part)) else []
        if held:
            return name, real, str(unpacker or ""), options
        die(f"{what} names {name}, which isn't there. Nothing was converted.")
    if unpacker is None:
        import cartridgesource
        low = real.lower()
        if os.path.isdir(real):
            unpacker = ("cnx" if os.path.isfile(os.path.join(real, "META-INF", "books.xml"))
                        else "jekyll" if os.path.isfile(os.path.join(real, "_config.yml"))
                        else None)
        elif cartridgesource.is_cartridge(real):
            unpacker = "cartridge"
        elif low.endswith(".epub"):
            unpacker = "epub"
        elif low.endswith((".warc", ".warc.gz", ".wacz", ".mhtml", ".mht")):
            unpacker = "site"
        elif low.endswith((".zip",) + plainarchive.TAR_ENDINGS):
            unpacker = "archive"
        if unpacker is None:
            die(projectpaths.lines(
                f"{what} names {name}, and what unpacks it can't be told from the file. Say "
                "which, as a block:", "", "      from:", f"        file: {name}",
                "        unpacker: cartridge    # or cnx, epub, jekyll, site, archive", "",
                "Nothing was converted."))
    return name, real, str(unpacker), options


def fetched_upstream(base, part, named, what):
    """part_upstream for a from naming a repository's address and commit:
    the commit's files as bin/fetch-project.py fetched them, in
    output/work/fetched/<part>/. A run never fetches: where they aren't
    there, the part's own folder is read as it is if it holds files (an
    archive's), and otherwise the run stops, naming the fetch."""
    import fetchsettings
    problems = oerconfig.from_problems(named, what)
    if problems:
        die(projectpaths.lines(*problems, "Nothing was unpacked or converted."))
    top = os.path.realpath(P(base).top())
    real = fetchsettings.fetched_folder(top, part)
    name = os.path.relpath(real, top).replace(os.sep, "/")
    unpacker, options = named.get("unpacker"), oerconfig.from_options(named)
    if not fetchsettings.repository_current(top, part, str(named["address"]),
                                            str(named["commit"])):
        held = os.listdir(P(base).sources(part)) if os.path.isdir(P(base).sources(part)) else []
        if held:
            return name, real, str(unpacker or ""), options
        die(f"{what} names a repository's address and commit, which a run doesn't fetch: "
            f"bin/fetch-project.py fetches the commit into {name}/, saying first from where. "
            "Nothing was converted.")
    if unpacker is None:
        unpacker = ("cnx" if os.path.isfile(os.path.join(real, "META-INF", "books.xml"))
                    else "jekyll" if os.path.isfile(os.path.join(real, "_config.yml"))
                    else None)
        if unpacker is None:
            die(f"{what} names a repository, and what unpacks it can't be told from its "
                "files: give unpacker (cnx or jekyll). Nothing was converted.")
    return name, real, str(unpacker), options


def no_sandbox(why, what="Nothing was converted."):
    """Stop where neither sandbox can be had, why bubblewrap doesn't work."""
    die(f"No sandbox can be had here: {why}, and the kernel has no Landlock. A run "
        "converts in a sandbox, so that a book can't make the programs it starts read "
        "your files or reach the network. Install bubblewrap (sudo apt install "
        "bubblewrap; on Ubuntu 24.04, AppArmor's bwrap-userns-restrict profile from "
        f"apparmor-profiles too), or run with --no-sandbox, for a book you trust. {what}")


def run_plain_archive(base, part, upstream, into=None):
    """run_unpacker for a plain zip or tar (lib/plainarchive.py): unpacked
    in the run's temporary folder by a program in a sandbox of its own,
    and moved into the part's folder once it's whole. The run read it
    itself, straight into the part's folder: outside any sandbox, a run
    unpacking a part before it starts its own; and one stopped halfway
    left half a book there, which the next run built as the book
    (measured, 2026-12-28). One that isn't an archive, or is damaged,
    stops the run."""
    import unpacking
    name, real, unpacker, options = upstream
    project = into or base
    kind = None
    if "--no-sandbox" not in UNPACK_ARGS and sandbox.within() is None:
        kind, why = sandbox.available()
        if kind is None:
            no_sandbox(why)
    held = projectpaths.mkdtemp(prefix="plain-archive-")
    try:
        try:
            notes = plainarchive.unpack(real, held, kind, LIMITS.seconds or None)
            saved = os.path.join(held, plainarchive.FILES)
            pages_saved = browser_save(saved)
            if not pages_saved:
                plainarchive.place(held, os.path.join(project, "src", part) if into
                                   else P(base).sources(part))
        except plainarchive.Stopped as stopped:
            die(f"Unpacking {name} for the part {part} failed: {stopped}. "
                + ("" if into else f"src/{part}/ holds nothing, as it did. ")
                + "Nothing was converted.")
        if pages_saved:
            # An archive of pages a browser saved is a capture of a site,
            # like a WARC: unpack-site.py strips the site's chrome and
            # names pages from their addresses, where converting the saved
            # files would keep "| Site" in every title and the browser's
            # file names.
            done = subprocess.run(
                [sys.executable, os.path.join(HERE, UNPACKER_SCRIPTS["site"]), saved]
                + options + ["-o", project, "--part", part, "--from-run", *UNPACK_ARGS],
                capture_output=True, text=True, stdin=subprocess.DEVNULL,
                **sandbox.ends_with_this())
            if done.returncode != 0:
                die(projectpaths.lines(
                    f"Unpacking the pages saved in {name} for the part {part} failed:",
                    projectpaths.passed_on(done.stderr.strip() or done.stdout.strip()),
                    "Nothing was converted."))
            pass_on(done)
    finally:
        shutil.rmtree(held, ignore_errors=True)
    if into:
        return None
    unpacking.write_record(base, part, unpacker, options, name)
    unnamed = [row[0] for row in notes if row[1] == plainarchive.NAME_UNREAD]
    if unnamed:
        say(f"WARNING: {len(unnamed)} file(s) in {name} weren't extracted, each with a name "
            f"that isn't UTF-8 or holds a NUL: {unnamed[0]}"
            + (", and more" if len(unnamed) > 1 else "")
            + ". Name them in UTF-8 and pack the archive again to have them in the book.")
    if pages_saved:
        say(f"{name} holds pages saved from a browser; they're unpacked as "
            "unpack-site.py unpacks a browser's save.")
        if notes:
            say(f"NOTE: {len(notes)} thing(s) in {name} weren't extracted: a link, "
                "or a path leading out of the folder.")
        return None
    if not notes:
        return None
    # What the archive held that wasn't written (a link, a path leading out
    # of the folder), where a person will see it.
    report = P(base).report("unpack-report.csv", part)
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with projectpaths.open_below(P(base).top(), report, newline="",
                                 encoding=sidecars.CSV_ENCODING) as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(["Where", "Check", "Detail"])
        writer.writerows(notes)
    return report


def run_unpacker(base, part, upstream, into=None):
    """Unpack a part's upstream file into its sources' folder, which is
    empty, or, with into, as a part of a project made there for the
    record's sake. Stops the run when the unpacker does. Returns the
    report, where there's one to name."""
    name, real, unpacker, options = upstream
    project = into or base
    if unpacker == "archive":
        return run_plain_archive(base, part, upstream, into)
    # The run's own options last, where no option of the part's can come
    # after them and name another folder to write.
    command = [sys.executable, os.path.join(HERE, UNPACKER_SCRIPTS[unpacker]), real] \
        + options + ["-o", project, "--part", part, "--from-run", *UNPACK_ARGS]
    if unpacker == "cnx":
        # A run asks nothing of the network: the exercises come from the
        # cache, as far as it has them, and none is asked for again.
        command = [c for c in command if c != "--update-exercises"] + ["--offline"]
    done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          **sandbox.ends_with_this())
    if done.returncode != 0:
        die(projectpaths.lines(
            f"Unpacking {name} for the part {part} failed:",
            projectpaths.passed_on(done.stderr.strip() or done.stdout.strip()),
            "Nothing was converted."))
    pass_on(done)
    return None


def latexmkrc_files(folder):
    """The latexmkrc files under folder, by their paths from it: latexmk
    runs one as Perl, in whichever folder it builds a master from."""
    found = []
    for here, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        found += sorted(os.path.relpath(os.path.join(here, n), folder).replace(os.sep, "/")
                        for n in files if n in LATEXMKRC_NAMES)
    return found


def outline_given(passthrough):
    """The file --toc names among the options passed to the packager, or
    None."""
    for i, arg in enumerate(passthrough):
        if arg == "--toc" and i + 1 < len(passthrough):
            return passthrough[i + 1]
        if arg.startswith("--toc="):
            return arg[len("--toc="):]
    return None


def outline_problem(base, passthrough):
    """Why the outline --toc names can't be read, or None: it isn't a
    file, or it's outside the project or in output/. Every file a run
    reads is inside the project (the sandbox shows the packager nothing
    else), so one outside stops the run here, before anything is built,
    where the packager would otherwise fail on it."""
    given = outline_given(passthrough)
    if given is None:
        return None
    top = P(base).top()
    path = given if os.path.isabs(given) else os.path.join(top, given)
    if not os.path.isfile(path):
        return f"--toc names {given}, which isn't a file in the project."
    real, root = os.path.realpath(path), os.path.realpath(top)
    if not real.startswith(root + os.sep):
        return (f"--toc names {given}, which is outside the project, and a run reads only "
                "files inside the project's folder. Copy it into the project, at its top "
                "say, and give --toc that copy.")
    if os.path.relpath(real, root).split(os.sep)[0] in ("output", "originals"):
        return (f"--toc names {given}, which is in a folder a run writes or a tool keeps "
                "what it took out in. Copy it to the project's top and give --toc that copy.")
    return None


def named_commit(base, part):
    """The commit a part's from names, and whether it's the one
    bin/fetch-project.py fetched: (None, True) for a part whose from
    names no repository."""
    import fetchsettings
    named = part_setting(base, part, "from")
    if not isinstance(named, dict) or "address" not in named:
        return None, True
    commit = str(named["commit"])
    return commit, fetchsettings.repository_current(
        os.path.realpath(P(base).top()), part, str(named["address"]), commit)


def upstream_here(base, part):
    """Whether what a part's from names is there to be unpacked, its file
    or the commit fetch-project.py fetched. A part it isn't there for is
    left for its own run to stop on (part_upstream)."""
    named = part_setting(base, part, "from")
    if not named or oerconfig.from_problems(named, "from"):
        return False
    if isinstance(named, dict) and "address" in named:
        return named_commit(base, part)[1]
    name = str(named.get("file") if isinstance(named, dict) else named)
    return os.path.exists(P(base).top(*name.replace("\\", "/").split("/")))


def say_changed(found):
    """The files added, changed, and removed, listed (--src-status)."""
    for label, names in zip(("added", "changed", "removed"), found):
        say(f"  {label}: {len(names)}")
        for one in names:
            say(f"    {one}")


def clear_unfinished(base, part, upstream, left):
    """A part's folder that holds part of a book, an unpacker having been
    stopped while it wrote it (unpacking.unfinished, left), emptied for
    the book to be unpacked again. Only of what that unpacker wrote: the
    upstream file is unpacked to a folder of the run's own first, and
    where something in the part's isn't what that wrote, or its beginning,
    the run stops, since it may be a person's work. It stops too where
    there's nothing to unpack again. What was there was read as the book:
    a run killed with its unpacker left 109 of an EPUB's 6,000 pages, and
    the next took them for it (measured, 2026-12-28)."""
    import unpacking
    names, begun = left
    where = f"src/{part}/"
    hidden = f"{where}{unpacking.UNFINISHED}"
    if not names and not begun:
        unpacking.empty_unfinished(base, part)
        return
    adopted = unpacking.half_adopted(base, part)
    if adopted:
        die(f"{adopted[0]} {adopted[1]} Or delete {hidden} to have the folder read as it is. "
            "Nothing was converted.")
    half = f"{where} holds part of a book: an unpacker was stopped while it wrote it."
    if upstream is None or not os.path.exists(upstream[1]) or not named_commit(base, part)[1]:
        die(f"{half} A run would unpack it again, but "
            + (f"{PROJECT_NAME} doesn't say what from (project.parts.{part}.from)"
               if upstream is None else f"{upstream[0]} isn't there to unpack")
            + f". Empty {where}, the hidden file {unpacking.UNFINISHED} in it too, and unpack "
            f"the book again; or delete {hidden} to have the folder read as it is. Nothing was "
            "converted.")
    work = projectpaths.mkdtemp(prefix="unpacked-again-")
    try:
        run_unpacker(base, part, upstream, into=work)
        others = unpacking.not_unpacked(base, part, work)
        if others:
            die(f"{half} A run would empty the folder and unpack {upstream[0]} again, but "
                f"{len(others)} file(s) there aren't what it unpacks to, so they may be yours: "
                + ", ".join(projectpaths.shown(name) for name in others[:4])
                + (", ..." if len(others) > 4 else "")
                + f". Move those you want to keep out of {where} and delete the others, and "
                f"run again; or delete {hidden} to have the folder read as it is. Nothing was "
                "converted.")
        unpacking.empty_unfinished(base, part, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    say(f"NOTE: {half} It's emptied, and {upstream[0]} unpacked again.")


def unpack_upstream(base, part, check_only=False, status=False, empty_only=False):
    """A part's upstream file and its sources. Into a part's folder that
    holds nothing, the file is unpacked, and what it held is recorded;
    one that holds its sources already is compared with the record, made
    again from the file when it's gone, and the run says when the folder
    no longer matches, and warns when it was unpacked from another commit
    or with other options than project.yaml names now, since nothing is
    unpacked over it. With status, what was added, changed, and removed
    is listed and the run ends (--src-status). Where the upstream file
    isn't there and the folder holds the sources, as in an archive packed
    without it, the folder is read as it is. With empty_only, a folder
    that holds anything is left to the part's own run, which compares it
    and says what it finds, once. Returns whether a check-only run found
    the folder empty, with nothing of the part's to check. A folder an
    unpacker was stopped in holds part of a book, and is emptied first
    (clear_unfinished), or said to by a run that writes nothing there;
    one adopt-pages.py was stopped in stops the run, --check-only too."""
    import unpacking
    upstream = part_upstream(base, part)
    sources = P(base).sources(part)
    where = os.path.join("src", part) + os.sep
    left = unpacking.unfinished(base, part)
    adopted = unpacking.half_adopted(base, part)
    if adopted and status:
        say(" ".join(adopted))
        return False
    if left is not None and not adopted and (status or check_only):
        say(f"{where} holds part of a book: an unpacker was stopped while it wrote it"
            + ("" if status else f", so the part {part} isn't checked")
            + ". A run that builds unpacks the book again.")
        return not status
    if left is not None:
        clear_unfinished(base, part, upstream, left)
    if upstream is None:
        if status:
            say(f"The part {part} names no upstream file (project.parts.{part}.from), so "
                f"everything in {where} is its own.")
        return
    name = upstream[0]
    held = [n for n in os.listdir(sources)] if os.path.isdir(sources) else []
    if held and empty_only:
        return
    commit, fetched = named_commit(base, part)
    record = unpacking.read_record(base, part) if held else None
    was, now = unpacking.unpacked_otherwise(record[0], upstream[3], commit) if record \
        else ([], [])
    if was and unpacking.MADE_AGAIN in record[0]:
        # It says what other settings unpack to, and not what the folder
        # was unpacked by: it's made once more, for these.
        record, was = None, []
    if was:
        found = unpacking.changed(record[1], unpacking.hashes(sources))
        say(f"WARNING: {where} was unpacked {' and '.join(was)}, and {PROJECT_NAME} now names "
            f"{' and '.join(now)} (project.parts.{part}.from). The run reads the folder as it "
            "is, "
            + ("with {} file(s) added, {} changed, {} removed since{}".format(
                *map(len, found), "" if status else " (--src-status lists them)")
               if any(found) else "unchanged since")
            + ". To unpack it again, "
            + ("" if fetched else "fetch the commit with bin/fetch-project.py, then ")
            + f"empty {where}, keeping the folder itself, and run again"
            + ("; what was added or changed there goes with it." if any(found) else "."))
        if status and any(found):
            say(f"{where} against what it was unpacked to:")
            say_changed(found)
        return
    if held and not os.path.exists(upstream[1]):
        say(f"{name} isn't in the project, so {where} is read as it is, its files the part's "
            "own" + (": nothing to compare them with." if status else
                     " (a project archive records the file without holding it)."))
        return
    if held and record is None and not fetched:
        say(f"{name} doesn't hold the commit {PROJECT_NAME} names, which bin/fetch-project.py "
            f"fetches, so {where} is read as it is, with nothing to compare it with.")
        return
    if not held:
        if status:
            say(f"{where} is empty: {name} would be unpacked into it.")
            return False
        if check_only:
            say(f"{where} is empty: {name} would be unpacked into it, so the part {part} "
                "isn't checked. A --check-only run unpacks nothing; a run that builds "
                "unpacks the file and checks the part as it reads it.")
            return True
        report = run_unpacker(base, part, upstream)
        count = len(unpacking.hashes(sources))
        say(f"{name} unpacked into {where} ({count} file(s)), which was empty."
            + (f" {report} lists what it held that wasn't written."
               if report else ""))
        return
    if record is None:
        work = projectpaths.mkdtemp(prefix="unpacked-again-")
        try:
            run_unpacker(base, part, upstream, into=work)
            made = unpacking.read_record(work, part)
            unpacking.write_record(base, part, upstream[2], upstream[3], name,
                                   folder=os.path.join(work, "src", part),
                                   only_book=made and made[0].get(unpacking.ONLY_BOOK))
        finally:
            shutil.rmtree(work, ignore_errors=True)
        record = unpacking.read_record(base, part)
    added, changed, removed = unpacking.changed(record[1], unpacking.hashes(sources))
    if status:
        if not (added or changed or removed):
            say(f"{where} is what {name} unpacks to, file for file ({len(record[1])}): it "
                "could be deleted and unpacked again by the next run.")
        else:
            say(f"{where} against what {name} unpacks to:")
            say_changed((added, changed, removed))
            if not (changed or removed):
                say(f"What {name} held is all there, unchanged; the added files are the "
                    "project's own.")
        return
    if added or changed or removed:
        say(f"{where} no longer matches what {name} unpacks to: {len(added)} file(s) "
            f"added, {len(changed)} changed, {len(removed)} removed (--src-status lists "
            "them). The run reads the folder as it is.")


def to_unpack(base, part):
    """Whether a run would unpack a part: its folder isn't there, holds
    nothing, or holds what an unpacker that was stopped left."""
    import unpacking
    sources = P(base).sources(part)
    return not os.path.isdir(sources) or not os.listdir(sources) \
        or unpacking.unfinished(base, part) is not None


def refuse_before_clean(base, parts, args):
    """What would stop the run whatever output/ holds, asked before
    --clean empties it: a --part the project doesn't have, settings that
    can't be read, inputs that aren't the manifest's (identity_check), and
    a part to be unpacked from a fetched commit, which is in output/ too,
    and one that holds some of the pages adopt-pages.py was to write.
    Each came once the outputs were gone, so a run that said it had built
    nothing had deleted the last build (measured, 2026-12-25). What only
    the reading of a part's sources finds still comes after."""
    import inputs
    import unpacking
    kept = " --clean emptied nothing, so output/ is as it was."
    if args.part and args.part not in parts:
        die(f"--part {args.part}: the project's parts are "
            f"{', '.join(parts) or 'none'}. Nothing was converted.{kept}")
    try:
        inputs.targets(base, *inputs.schemas(), allow_unknown=args.allow_unknown_keys)
    except oerconfig.ConfigError as exc:
        die(projectpaths.lines(exc, "", "Stopping: the configuration could not be read. "
                               f"Nothing was converted.{kept}"))
    for part in parts if not args.part else [args.part]:
        adopted = unpacking.half_adopted(base, part)
        if adopted:
            die(f"{' '.join(adopted)} Nothing was converted.{kept}")
        named = part_setting(base, part, "from")
        if isinstance(named, dict) and "address" in named and to_unpack(base, part):
            die(f"src/{part}/ holds "
                + ("part of a book, an unpacker having been stopped while it wrote it"
                   if os.path.isdir(P(base).sources(part)) and os.listdir(P(base).sources(part))
                   else "nothing") + ", and the commit it's unpacked from is in output/ "
                f"(output/work/fetched/{part}/), which --clean empties. Run without --clean, "
                "which unpacks it and builds, or with --rebuild too, to build every target "
                f"again. Nothing was converted.{kept}")
    identity_check(base, parts, args.draft, ahead=kept)


def identity_check(base, parts, draft=False, ahead=""):
    """The identity check: where a manifest (ti-archive.yaml) is at the
    project's top, the project's inputs compared with those it records,
    which stops the run where they differ under its identifier and
    version, or where the identifier is the default and a target carries
    it, unless draft. A part whose folder is empty is unpacked from its
    upstream file first, as its run would. What was found is kept for the
    build record (RUN_INPUTS) and set for the programs the run starts,
    for the colophon (projectarchive.announce).

    ahead is the check made before --clean empties output/
    (refuse_before_clean), and the words a stop ends with: it stops or
    says nothing, keeps nothing, and unpacks nothing, since the record of
    an unpacking is in output/ too. A part still to be unpacked is left
    out of that comparison, and in the one made after."""
    import inputs
    import projectarchive
    global RUN_INPUTS
    os.environ.pop(projectarchive.RUN_INPUTS, None)
    try:
        kept = projectarchive.read(base)
    except projectarchive.Newer as exc:
        die(f"{projectarchive.NAME} at the project's top is in a later version of its "
            f"format than this TextbookImprover reads: {exc}. Upgrade TextbookImprover to "
            "build this project; this one would take every file for changed. Nothing was "
            f"built.{ahead}")
    except projectarchive.Problem as exc:
        die(f"{projectarchive.NAME} at the project's top can't be read as its manifest: "
            f"{exc}. TextbookImprover writes it when a project is packed, and it's what a "
            "run compares the book's inputs with; take it out of the project's folder to "
            f"build without the comparison. Nothing was built.{ahead}")
    if kept is None and not draft or ahead and draft:
        return
    waiting = [f"src/{part}/" for part in parts if part_upstream(base, part) is not None
               and to_unpack(base, part)] if ahead else []

    def but_waiting(manifest):
        """manifest without the files of the parts still to be unpacked."""
        files = [f for f in manifest["files"] if not f["path"].startswith(tuple(waiting))]
        return dict(manifest, files=files, digests=projectarchive.digests(files))
    if waiting:
        kept = but_waiting(kept)
    for part in [] if ahead else parts:
        # Only what the manifest needs: a part that holds its sources is
        # compared with its upstream file by its own run.
        unpack_upstream(base, part, empty_only=True)
    try:
        now = projectarchive.manifest(base)
        if waiting:
            # A part an unpacker was stopped in holds some of them.
            now = but_waiting(now)
        carries = any(str(resolved["format"]) in ("epub", "html")
                      for _, resolved, _ in inputs.targets(base))
    except oerconfig.ConfigError:
        # The settings stop the run once a part reads them, saying why.
        return
    except PermissionError as exc:
        # A file of the part's own stops the part's run, or the run goes on
        # without it (check_kinds, check_sidecar). Any other, such as one in
        # upstream/, is no reason to stop.
        if not ahead:
            say(f"WARNING: {os.path.relpath(exc.filename, P(base).top())} can't be read "
                f"({exc.strerror}), so this run didn't compare the project's files with the ones "
                f"that {projectarchive.NAME} lists.")
        return
    said = projectarchive.check(kept, now, draft, carries)
    if ahead and not said.stop:
        return
    try:
        report = projectarchive.write_changes(base, said.changes)
    except OSError as exc:
        report = None
        say(f"NOTE: {projectarchive.CHANGES} wasn't written: {exc}.")
    if said.stop:
        die(said.stop + ahead)
    if said.note:
        say(said.note)
    elif draft:
        say("--draft: this build is a draft, not a release; the build record and the "
            "colophon say so.")
    if report and said.state != "changed":
        say(f"The files that differ from the manifest's are listed in "
            f"{projectpaths.placed(report)}.")
    RUN_INPUTS = (said.state, now["digests"]["inputs"], now["digests"]["files"], draft)
    # A release's day dates its outputs where project.published isn't set
    # (projectarchive.dated); a draft is dated by the build, as before.
    projectarchive.announce("draft" if draft else said.state, now["digests"]["inputs"],
                            day=projectarchive.release_day(kept, now))


def propose(base, args):
    """--new-version, --new-adapter, and --new-author: the settings a new
    release or an adaptation would have, written beside the files they'd
    replace (lib/proposal.py), and the run stopped, having built
    nothing. --publisher, --editor, --title, --relicense, --holder, and
    --permission (or --permission-file) go with the last two."""
    import proposal
    adapting = args.new_adapter or args.new_author
    extras = [flag for flag, given in (("--publisher", args.publisher),
                                       ("--editor", args.editor), ("--title", args.title),
                                       ("--relicense", args.relicense),
                                       ("--holder", args.holder),
                                       ("--permission", args.permission),
                                       ("--permission-file", args.permission_file))
              if given]
    if extras and not adapting:
        die(f"{', '.join(extras)} go with --new-adapter or --new-author, for the "
            "adaptation they describe. Nothing was converted.")
    if not adapting and args.new_version is None:
        return
    if args.check_only or args.src_status or args.draft:
        die("--new-version, --new-adapter, and --new-author write a proposal and build "
            "nothing, so they don't go with --check-only, --src-status, or --draft. "
            "Nothing was converted.")
    relicense = statement = ""
    if adapting:
        import lineage
        permission = args.permission or ""
        if args.permission_file:
            if args.permission:
                die("--permission and --permission-file both give the permission; give one "
                    "of them. Nothing was converted.")
            try:
                with open(args.permission_file, encoding="utf-8-sig") as fh:
                    permission = fh.read(1 << 16)
            except (OSError, UnicodeDecodeError) as exc:
                die(f"{projectpaths.shown(args.permission_file)} can't be read ({exc}). "
                    "Nothing was converted.")
        relicense, statement, problems = lineage.rights_statement(
            args.relicense or "", args.holder or "", permission)
        if problems:
            die("; ".join(problems) + ". Nothing was converted.")
    try:
        if adapting:
            written, said = proposal.adapt(base, args.new_adapter, args.new_author,
                                           args.editor, args.publisher or "",
                                           args.title or "", args.new_version or "",
                                           relicense=relicense, permission=statement)
        else:
            written, said = proposal.revise(base, args.new_version)
    except proposal.Refused as exc:
        die("Nothing was proposed: " + str(exc) + ". Nothing was converted.")
    except OSError as exc:
        die(f"Nothing was proposed: a proposal couldn't be written ({exc}). Nothing was "
            "converted.")
    say(said)
    sys.exit(0)


def unpacked_elsewhere(base):
    """What to say of a part with nothing to convert whose folder, or the
    project's upstream/, holds a file a run unpacks: such a file is read
    from upstream/ when project.yaml names it as the part's from, and
    never from among the sources."""
    import cartridgesource

    def unpackable(path):
        low = path.lower()
        try:
            return os.path.isfile(path) and (
                low.endswith((".zip", ".epub", ".warc", ".warc.gz", ".wacz", ".mhtml", ".mht")
                             + plainarchive.TAR_ENDINGS) or cartridgesource.is_cartridge(path))
        except OSError:
            return False

    def held(folder):
        try:
            return sorted(n for n in os.listdir(folder)
                          if not n.startswith(".") and unpackable(os.path.join(folder, n)))
        except OSError:
            return []

    def named(said, name, then):
        """said, the lines of project.yaml that name upstream/'s name as
        the part's from, and then."""
        return projectpaths.lines(
            said + f" in {PROJECT_NAME}:", "", "project:", "  parts:", f"    {PART}:",
            "      kind: book", f"      from: upstream/{name}", "",
            f"The next run unpacks it into {where}{then}.")

    def listed(names):
        return ", ".join(names[:4]) + (", ..." if len(names) > 4 else "")

    if part_setting(base, PART, "from"):
        return ""
    where = os.path.join("src", PART) + os.sep
    among = held(P(base).sources())
    if among:
        return named(f" {where} holds {len(among)} file(s) a run unpacks ({listed(among)}), but "
                     "not from among the sources: move the file to the project's upstream/ and "
                     "name it", among[0], ", which is empty by then")
    kept = held(P(base).top("upstream"))
    if kept:
        return named(f" upstream/ holds {len(kept)} file(s) a run unpacks ({listed(kept)}), and "
                     f"the part {PART} names none. Name it", kept[0], "")
    return ""


def part_folders(base):
    """Make the folder of each part project.yaml names with a from, in a
    project that has none yet (unpacking.part_folders)."""
    import unpacking
    unpacking.part_folders(P(base).top())
    projectpaths.forget(base)


# The options that name a file or a folder outside the project.
PATHS_READ = ("--allow-read", "--allow-read-anyway", "--sandbox-read")


def full_path(path):
    """path as a person gave it, in full, from the folder this process is
    in: the links in it kept, but where a .. follows one, which written
    out would name another folder."""
    path = os.path.expanduser(path)
    full = os.path.abspath(path)
    return full if os.path.realpath(full) == os.path.realpath(path) else os.path.realpath(path)


def with_full_paths(arguments):
    """A command line's arguments with each path the options of PATHS_READ
    name written in full, from the folder this process is in: the run
    inside the sandbox, and each part's, read them again in the project's
    folder, where a path given from another named nothing."""
    kept, value_next = [], False
    for argument in arguments:
        option, sign, value = argument.partition("=")
        if value_next:
            kept.append(full_path(argument))
        elif sign and option in PATHS_READ:
            kept.append(f"{option}={full_path(value)}")
        else:
            kept.append(argument)
        value_next = not value_next and argument in PATHS_READ
    return kept


def without_dir(arguments):
    """A command line's arguments less -d DIR, for a run started in the
    folder itself."""
    kept, skip = [], False
    for argument in arguments:
        if skip:
            skip = False
        elif argument in ("-d", "--dir"):
            skip = True
        elif not (argument.startswith("--dir=")
                  or (argument.startswith("-d") and not argument.startswith("--"))):
            kept.append(argument)
    return kept


def targets_parts(base, default):
    """The part each target conversion.yaml declares is made from, in the
    file's order; one target of the default part when it declares none or
    can't be read (load_targets says why)."""
    import yaml
    try:
        with open(P(base).config_file(), encoding="utf-8") as fh:
            data = oerconfig.safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        data = {}
    declared = data.get("targets") if isinstance(data, dict) else None
    if not isinstance(declared, dict) or not declared:
        return [default]
    return [(str(block.get("part") or "").strip() or default)
            if isinstance(block, dict) else default for block in declared.values()]


def load_targets(base, allow_unknown, decks_only=False, pptx_decks=False,
                 markdown_decks=False):
    """Every conversion target, resolved, plus the project block. A slides
    run of PowerPoint decks with no target declared has one implied,
    remediated, format source, where a book has html, and so do decks
    written in Markdown: decks_only says the folder's sources are
    PowerPoint decks alone, pptx_decks that it holds some, markdown_decks
    that it holds Markdown files, which are decks when project.kind says
    the folder is slides (DECK_RUN)."""
    schema = oerconfig.load_schema(os.path.join(HERE, "schema-conversion.yaml"))
    project_schema = oerconfig.load_schema(
        os.path.join(os.path.dirname(HERE), "lib", "schema-project.yaml"))

    legacy = P(base).top(LEGACY_NAME)
    config_path = P(base).config_file()
    if os.path.isfile(legacy) and not os.path.isfile(config_path):
        die(projectpaths.lines(
            f"{LEGACY_NAME} is the v0.1 configuration and is no longer read.",
            "  Split it into project.yaml, conversion.yaml and packaging.yaml:",
            "    python3 util/migrate-config.py -d .",
            "  It reports what it will do first with --dry-run, and never",
            "  changes the original."))

    documents = []
    project_path = P(base).project_file()
    try:
        if os.path.isfile(project_path):
            documents.append(oerconfig.load_document(project_path,
                                                     project_schema))
        if os.path.isfile(config_path):
            documents.append(oerconfig.load_document(config_path, schema))
    except oerconfig.ConfigError as exc:
        # A directory with no configuration converts with the defaults. A
        # configuration that exists and cannot be read is a different
        # matter, and stops the run: the alternative is converting a whole
        # book with settings the user thought they had changed, which looks
        # like success and is not. v0.2.0 tolerated both cases alike, so a
        # footer written at the top level -- where v0.1 put it -- was
        # reported and then ignored.
        die(projectpaths.lines(
            exc, "", "Stopping: the configuration could not be read.",
            "  Nothing was converted. Fix the problem above and re-run,",
            "  or move the file aside to convert with the defaults."))

    declared = oerconfig.target_names(documents)
    # Whether the book declares its language: a source target writes it
    # into the author's files only then, never the schema's default.
    global LANGUAGE_DECLARED, TITLE_DECLARED, DECLARED_PROJECT, KIND_DECLARED, DECK_RUN
    LANGUAGE_DECLARED = any((doc.project or {}).get("language") for doc in documents)
    KIND_DECLARED = PART_KIND or declared_kind(documents)
    # Markdown is a deck only where the project says the folder is slides:
    # Pandoc's slide Markdown is ordinary Markdown. A folder of both kinds
    # of deck is stopped once the targets are read.
    DECK_RUN = KIND_DECLARED == "slides" and markdown_decks and not pptx_decks
    # A folder of PowerPoint decks, slides when project.kind says so or
    # when they're all it holds: each deck checked and remediated, and
    # converted for a target of another format (pptxsource.py).
    pptx_slides = pptx_decks and not markdown_decks and (
        KIND_DECLARED == "slides" or (KIND_DECLARED is None and decks_only))
    if not declared and pptx_decks and (KIND_DECLARED == "slides"
                                        or (KIND_DECLARED is None and decks_only)):
        # The target a slides folder means when it names none: a copy of
        # each deck with its decisions written in. First, so it is the
        # weakest, and the files a message names are still the person's.
        documents.insert(0, oerconfig.Document(
            {"targets": {"remediated": {"format": "source"}}}, "(the implied target)"))
        declared = ["remediated"]
    if UNTARGETED and PART:
        # A part no target names is checked as the target it would have
        # on its own: a copy for PowerPoint decks, pages otherwise. The run
        # is a check, so nothing is built for it.
        implied = "no-target"
        while implied in declared:
            implied += "-"
        documents.append(oerconfig.Document(
            {"targets": {implied: {"format": "source" if pptx_slides else "html",
                                   "part": PART}}}, "(the target a part no target names is "
                                                     "checked as)"))
        declared = list(declared) + [implied]
    # Whether the book is named where conversion reads: an EPUB or a PDF
    # needs a title, and the schema's default, "Untitled", names nothing.
    DECLARED_PROJECT = oerconfig.declared_project(documents)
    TITLE_DECLARED = bool(DECLARED_PROJECT.get("title"))
    # A project: block in conversion.yaml names the book for conversion,
    # as one in packaging.yaml does for packaging: enough for a book that
    # uses one half. Without project.yaml, the packager's sample gets it.
    own = oerconfig.inline_project(config_path)
    if own and not os.path.isfile(project_path):
        BOOK_HINT["project"] = own
        BOOK_HINT["project_source"] = f"{CONFIG_NAME}'s project: block"
    # The book is one book in every file that describes it. resolve() has
    # held project.yaml and conversion.yaml to that; packaging.yaml's block
    # is held to it here, before anything is converted, since the packager
    # reads it only at the end.
    packaging_path = P(base).packaging_file()
    packaged = oerconfig.inline_project(packaging_path)
    if packaged:
        conflicts = oerconfig.project_conflicts(
            documents + [oerconfig.Document({"project": packaged}, packaging_path)])
        if conflicts:
            die(projectpaths.lines(
                *(f"project.{key} is {a!r} in {first} and {b!r} in {second}."
                  for key, (first, second), a, b in conflicts), "",
                "Stopping: a book is described once. Give each setting "
                "the same value in every file, or set it in one file only.",
                "  Nothing was converted."))
        if own:
            say(f"NOTE: {CONFIG_NAME} and {PACKAGING_NAME} each describe the "
                f"book in a project: block. They agree; {PROJECT_NAME}, which "
                "both halves read, would say it once, so the two can't come "
                "to disagree.")
    targets = []
    try:
        for name in declared or [None]:
            resolved = oerconfig.resolve(schema, project_schema, documents,
                                         target=name,
                                         allow_unknown=allow_unknown)
            if name is None:
                # No targets declared: one implied html target, which
                # writes into html/ like any other target would.
                name = "html"
            targets.append(Target(name, resolved, base))
    except oerconfig.ConfigError as exc:
        die(str(exc))
    if PART:
        # A run builds one part: the targets made from it.
        targets = [t for t in targets
                   if (str(t["part"] or "").strip() or DEFAULT_PART) == PART]
        if not targets:
            die(f"No target is built from the part {PART}: a target says which part it's "
                f"made from with part:, and one that doesn't is made from {DEFAULT_PART}. "
                "Nothing was converted.")
    # A PowerPoint deck's own PowerPoint file is its copy, format source,
    # which keeps its design. A pptx target rebuilds the deck from what the
    # reader keeps, through Pandoc's PowerPoint writer, which keeps none of
    # it, so it's for moving decks onto a template, and is written only on
    # one (slides.reference_doc).
    if pptx_slides and any(t.format == "pptx" for t in targets):
        for target in targets:
            if target.format == "pptx" and not str(target["slides.reference_doc"] or "").strip():
                say(f"WARNING: target {target.name} is format pptx, and nothing is written for "
                    "it: a PowerPoint deck's own PowerPoint file is a format: source target's "
                    "copy, the deck with the sidecars' decisions written in, which keeps its "
                    "design. A pptx target rebuilds each deck on a template, which "
                    "slides.reference_doc names, keeping its text, tables, pictures, equations, "
                    "and notes, and losing its design (docs/slides.md).")
        targets = [t for t in targets if t.format != "pptx"
                   or str(t["slides.reference_doc"] or "").strip()]
        if not targets:
            die("Every target here is format pptx, with no slides.reference_doc to rebuild the "
                "decks on; format: source is a copy of each deck with the sidecars' decisions "
                "written in, its design kept.")
    # A PowerPoint file and a reveal.js presentation are written of a deck:
    # a book's pages have no slides.
    if not DECK_RUN and not pptx_slides and any(t.format in ("pptx", "revealjs")
                                                for t in targets):
        for target in targets:
            if target.format in ("pptx", "revealjs"):
                say(f"WARNING: target {target.name} is format {target.format}, which is written "
                    "for decks written in Markdown, in a folder project.kind says is slides"
                    + ("; a PowerPoint deck's copy is format source" if pptx_decks else "")
                    + "; nothing is written for it.")
        targets = [t for t in targets if t.format not in ("pptx", "revealjs")]
        if not targets:
            die("Every target here is format pptx or revealjs, which are written for decks "
                "written in Markdown; add another target to conversion.yaml, or say the "
                "folder is slides (project.kind: slides).")
    # A format the schema names before a target can build it is skipped,
    # and said to be, rather than read, filtered, and then quietly never
    # written. (pdf was one until it was built.)
    for target in targets:
        if target.format in NOT_YET_IMPLEMENTED:
            say(f"WARNING: target {target.name} is format {target.format}, "
                "which is NOT YET IMPLEMENTED (see ROADMAP.md); nothing is "
                "written for it.")
    targets = [t for t in targets if t.format not in NOT_YET_IMPLEMENTED]
    if not targets:
        die("Every target here is a format that is NOT YET IMPLEMENTED "
            f"({', '.join(NOT_YET_IMPLEMENTED)}); add an html, epub3, or "
            "markdown target to conversion.yaml.")
    if TRUST == "no":
        # TeX never runs: what only LaTeX builds is refused, and with it
        # the run, rather than a book left with targets quietly unbuilt.
        refused = [t for t in targets if t.format in TEX_FORMATS]
        if refused:
            die(f"{TRUST_SAID} runs no TeX, and target(s) "
                + ", ".join(f"{t.name} ({t.format})" for t in refused)
                + " can't be built without it. Give a level above no, which holds what the "
                "book supplies to what it takes, or build the other targets in a project "
                "whose conversion.yaml has none of these. Nothing was converted.")
    if DECK_RUN or pptx_slides:
        # What a deck is written as: a page, a PDF, a PowerPoint file,
        # Markdown again, or a copy of its source. An EPUB or a Word file
        # of one isn't.
        for target in targets:
            if target.format not in DECK_FORMATS:
                say(f"WARNING: target {target.name} is format {target.format}, which "
                    "isn't written for decks (" + ", ".join(DECK_FORMATS)
                    + " are); nothing is written for it.")
            elif target.format != "html":
                # A deck's PDF, its presentation, its PowerPoint file, its
                # Markdown, and its source's copy are each the whole deck,
                # whatever cuts its pages: only its page is cut, where
                # pages.split_level says.
                target.derived["pages.split_level"] = 0
        targets = [t for t in targets if t.format in DECK_FORMATS]
        if not targets:
            die("Every target here is a format that isn't written for decks; add an html, "
                "pdf, pptx, revealjs, markdown, or source target to conversion.yaml.")
    # Most warnings are the configuration's and the same for every target;
    # a few, such as an output_dir of ".", are one target's own.
    warned = []
    for target in targets:
        for warning in target.resolved.warnings:
            if warning not in warned:
                warned.append(warning)
                say(f"WARNING: {warning}")
    # Two targets writing into one folder would each empty or overwrite
    # the other's files.
    folders = {}
    for target in targets:
        folder = str(target["output_dir"])
        if folder in (".", "./"):
            continue
        if folder in folders:
            die(f"Targets {folders[folder]} and {target.name} both write into "
                f"{folder}/. Give each an output_dir of its own, or leave "
                "output_dir out, so each writes into a folder named after it.")
        folders[folder] = target.name

    # Stage fingerprints: targets whose filter-stage settings agree share
    # a filtered intermediate. The first target with a fingerprint owns
    # the content directory; a later one with a different fingerprint gets
    # its own directory under its output directory.
    stages = {}

    def walk(node):
        if node.keys:
            for child in node.keys.values():
                walk(child)
        else:
            stages[node.path] = node.stage
    walk(schema.root)
    names = {t.name for t in targets}
    reserved = sorted(names & set(AUDIENCE_NAMES))
    if reserved:
        die(f"A target is named {reserved[0]}, a reader's name, which a variant file's name "
            f"(<page>.{reserved[0]}.docx) would then mean twice: rename the target. "
            "Nothing was converted.")
    for target in targets:
        values = {path: target[path] for path, stage in stages.items()
                  if stage == "filter"}
        # A variant source for this target -- <stem>.<target>.md -- makes
        # its intermediates its own, so it goes into the fingerprint.
        target.variants = variant_sources(base, target)
        values["variants"] = sorted(target.variants.values())
        target.fingerprint = json.dumps(values, sort_keys=True, default=str)
    # A variant for an audience is never a page of its own, whether or not
    # an edition takes it.
    all_variants = {os.path.basename(p) for t in targets
                    for p in t.variants.values()} | {
        os.path.basename(p) for files in audience_variants(base).values()
        for p in files.values()}
    for target in targets:
        target.variant_files = all_variants
    globals()["VARIANT_FILES"] = all_variants
    globals()["TARGET_NAMES"] = names
    owners = {}
    for target in targets:
        if target.fingerprint not in owners:
            owners[target.fingerprint] = target
            target.pages_dir = P(base).pages() if len(owners) == 1 else \
                P(base).target_pages(target.name, target.resolved["output_dir"])
        else:
            target.pages_dir = owners[target.fingerprint].pages_dir
    # The release's day, where the check found the release the manifest
    # records and project.published isn't set: every target's to date its
    # outputs by, and the programs the run starts find it the same way.
    import projectarchive
    for target in targets:
        projectarchive.dated(target.resolved.project)
    return targets, targets[0].resolved.project


def resolve_path(base, name, setting=None):
    """A setting's path, from the project's top, or the folder's where
    a function is handed one that isn't a project; a full path, or one
    through ../, stops the run, naming the setting (projectpaths' named).

    Resolving "$PWD/$name" unconditionally turned an absolute setting into
    "/book//home/you/sidecars/table-captions.csv", which no filter could
    read and nothing reported except an instruction to append your work
    to a path that did not exist.
    """
    name = str(name)
    return P(base).named(name, setting=setting)


# A book's own template, stylesheet, or Word reference document, kept with
# its configuration, in place of what a run would otherwise take from
# Pandoc's data folders, which it doesn't read (lib/pandocrun.py).
OWN_FILES = ("html.template", "html.css", "docx.reference_doc", "epub.css",
             "pdf.template")


def own_file(target, setting, base):
    """The absolute path of the file one of a target's OWN_FILES settings
    names, or None when it's empty. A file that doesn't exist stops the
    run, and so does one beside the book's sources, or in its pass-through
    folder, with a source's extension, which the run would read as a page
    (or a deck) of the book."""
    name = str(target[setting] or "").strip()
    if not name:
        return None
    path = os.path.abspath(resolve_path(base, name, setting))
    if not os.path.isfile(path):
        die(f"{setting} is {name} for target {target.name}, which doesn't exist "
            f"(looked at {path}). Nothing was converted.")
    folders = {os.path.abspath(P(base).sources())}
    if PASSTHROUGH:
        folders.add(os.path.abspath(P(base).source(PASSTHROUGH)))
    if os.path.dirname(path) in folders and path.lower().endswith(
            SOURCE_EXTENSIONS + DECK_EXTENSIONS + OTHER_DECK_EXTENSIONS):
        die(f"{setting} is {name} for target {target.name}, which is beside the book's "
            "sources, where a run reads it as one of them. Move it into a folder of its "
            "own, such as templates/, and name it there. Nothing was converted.")
    return path


def too_large(archive):
    """Why an open zip, a Word source or a reference document, is more
    than a run reads, in words that follow "whose parts" or "'s parts",
    or "": what its directory says its members unpack to (bags.declared)
    is past --max-document-size (lib/limits.py). Asked before a member is
    read, since the size is what the zip says and costs nothing to say: a
    megabyte's file can say a gigabyte, which a run then reads whole from
    a Word source (docxrepair.repaired_copy) and Pandoc's writers copy
    from a reference document into every file they write (measured,
    2026-12-22: a reference document of 1 MB holding a picture of a
    gigabyte of zeros, 2.1 GB of memory for a page's Word file, the
    picture in it; six such pictures, the run out of memory). A deck
    among the sources has a rule of its own (limits.deck_too_large),
    which its reader asks (pptxparse.read)."""
    return limits.document_too_large(archive, LIMITS.document_size)


def held_reference(target, setting, path, name, after=""):
    """Stop the run where the Word or PowerPoint file a reference
    document's setting names, name as the setting gives it and at path,
    says its parts unpack to more than a run reads (too_large): asked of
    the zip's directory, before a part is read for anything. One that
    can't be opened as a zip is left for its reader to say so. after
    ends the message, where the run has converted nothing yet."""
    try:
        with zipfile.ZipFile(path) as z:
            large = too_large(z)
    except bags.UNREAD_ZIP:
        return
    if large:
        die(f"{setting} is {name} for target {target.name}, whose parts {large}" + after)


def large_documents(base):
    """The Word files and decks at the top of the part's sources that
    refuse_large_documents stops the run for: for each, its name, why in
    words (too_large, limits.deck_too_large), and what was found of it
    (bytes in all, the largest member's name, its bytes, and a deck's own
    size on disk, None for a Word file). The zips' directories alone are
    read."""
    most = LIMITS.document_size
    large = []      # the file's name, why in words, and what was found of it
    for path in sorted(glob.glob(P(base).source("*.docx"))):
        try:
            with zipfile.ZipFile(path) as archive:
                found = limits.document_past(archive, most)
                why = too_large(archive) if found else ""
        except bags.UNREAD_ZIP:
            continue
        if found:
            large.append((os.path.basename(path), why, found + (None,)))
    import deckrun
    for name in deckrun.deck_sources(base, saved=False):
        try:
            with zipfile.ZipFile(P(base).source(name)) as archive:
                found = limits.deck_past(archive, most)
                why = limits.deck_too_large(archive, most) if found else ""
        except bags.UNREAD_ZIP:
            continue
        if found:
            large.append((name, why, found))
    return large


def large_document_lines(large):
    """A line for each file large_documents found, LARGE_ZIPS_NAMED of
    them at most and the rest counted."""
    said = [f"ERROR: {name}'s parts unpack to {bags.human_size(total)} ({member} alone to "
            f"{bags.human_size(largest)})"
            + ("" if packed is None else f" from a file of {bags.human_size(packed)}") + "."
            for name, _why, (total, member, largest, packed) in large[:LARGE_ZIPS_NAMED]]
    if len(large) > LARGE_ZIPS_NAMED:
        said.append(f"ERROR: and {len(large) - LARGE_ZIPS_NAMED} more such file(s).")
    return said


def refuse_large_documents(base, large=None):
    """Stop the run where a Word file at the top of the part's sources, a
    page's or a variant's, says its members unpack to more than a run
    reads (too_large), before anything opens one: every part of it is
    read whole for the copy Pandoc reads (docxrepair.repaired_copy), and
    the reports on the sources' metadata and active content read it
    before that. A file that isn't a zip Python can read is left for its
    reader to say so, and Word's lock file with it.

    And where a deck there says so and is packed tighter than two to one
    (limits.deck_too_large). A deck the run can't read is named by its
    checks and the others go on (deckrun.run), but this one stops the
    run, since that's the one place before every reader: a first run's
    look at the sources' metadata read a deck's pictures whole before
    its checks came to it (measured, 2026-12-22: a deck of 3.1 MB holding
    512 MB under a picture's name, packed 171 times, 1.1 GB of memory in
    that look alone).

    Every such file is found before the run stops, and where there's more
    than one, each is named in a line and the run says one value of the
    option that reads them all: named one a run, each with the value for
    itself alone, two decks past the size stopped two runs (measured,
    2026-12-23). large: what large_documents found, where the caller
    has asked already (refuse_large_sources)."""
    most = LIMITS.document_size
    if large is None:
        large = large_documents(base)
    if len(large) == 1:
        die(f"{large[0][0]}'s parts {large[0][1]} Nothing was converted.")
    if not large:
        return
    for line in large_document_lines(large):
        say(line)
    value = limits.enough(max(found[0] for _name, _why, found in large))
    die(f"Stopping: {len(large)} files at the top of the part's sources unpack to more than "
        f"the {bags.human_size(most)} a run reads of a Word or PowerPoint file, each deck "
        "among them to more than twice its own size too. Nothing was converted. If you trust "
        f"them, run again with --max-document-size {value}, which reads each of them, or 0 for "
        "no limit.")


# How many of the files a rule names where a run stops for more than one
# (large_zip_lines, large_document_lines).
LARGE_ZIPS_NAMED = 20


def large_zips(base, part):
    """The zips among the part's sources that refuse_large_zips stops the
    run for: for each, its path from the project's top and what was found
    of it (limits.read_too_large: the bytes a run would read whole, the
    largest such member's name, its bytes, and the file's size on disk).
    The zips' directories alone are read."""
    import metastrip
    import sourcestrip
    top, sources = P(base).top(), P(base).sources(part)
    large = []
    for _below, path in sourcestrip.files(sources)[0]:
        if not path.lower().endswith(metastrip.ZIP_EXTENSIONS):
            continue
        try:
            with zipfile.ZipFile(path) as archive:
                found = limits.read_too_large(
                    archive, LIMITS.document_size,
                    lambda member, path=path: metastrip.reads_member(path, member))
        except bags.UNREAD_ZIP:
            continue
        if found:
            large.append((os.path.relpath(path, top), found))
    return large


def large_zip_lines(large):
    """A line for each file large_zips found, LARGE_ZIPS_NAMED of them at
    most and the rest counted."""
    said = [f"ERROR: {name}: the pictures, videos, sounds, PDFs, and properties in it unpack "
            f"to {bags.human_size(total)} ({member} alone to {bags.human_size(largest)}) from "
            f"a file of {bags.human_size(packed)}."
            for name, (total, member, largest, packed) in large[:LARGE_ZIPS_NAMED]]
    if len(large) > LARGE_ZIPS_NAMED:
        said.append(f"ERROR: and {len(large) - LARGE_ZIPS_NAMED} more such file(s).")
    return said


def refuse_large_zips(base, part, large=None):
    """Stop the run where a zip anywhere among the part's sources, an
    Office file, an EPUB, or a .zip, holds pictures, videos, sounds, PDFs,
    and properties that unpack to more than --max-document-size and to
    more than twice the file's own size (limits.read_too_large), by what
    its directory says, before anything opens one: the strip of metadata
    reads each of those whole, a video or a sound onto the disk
    (metastrip.strip_zip), on a project's first run and with
    --strip-sources from the sources, and on every run from a target's
    copy of a file a page links to. Measured: a data.zip of 3.1 MB holding
    512 MB under a picture's name cost a run 1.1 GB of memory
    (2026-12-22), and one of 7 MB holding 3 GB under a video's, 3.2 GB of
    disk (2026-12-29). What else a zip holds isn't read, so it isn't
    counted, and a data set that packs well stops nothing.

    Every run asks, not a first one alone: a run that stops leaves a
    build record, after which the next isn't a first run, and would go on.
    Each file is named, and then what to do about them; a file that isn't
    a zip Python can read is left for its reader to say so. large: what
    large_zips found, where the caller has asked already
    (refuse_large_sources)."""
    top, sources = P(base).top(), P(base).sources(part)
    if large is None:
        large = large_zips(base, part)
    if not large:
        return
    for line in large_zip_lines(large):
        say(line)
    folder = os.path.relpath(sources, top)
    where = "the book's folder" if folder == os.curdir else f"{folder}/"
    value = limits.enough(max(found[0] for _name, found in large))
    die(projectpaths.lines(
        f"Stopping: {len(large)} file(s) among the part's sources hold more than the "
        f"{bags.human_size(LIMITS.document_size)} a run reads of one, and more than twice the "
        "file's own size. A run unpacks a file's pictures, videos, sounds, PDFs, and "
        "properties, for the metadata it keeps out of what it builds, so a small file that "
        "unpacks so far can use up the machine's memory or its disk. Nothing was converted. "
        "To go on, do one of these:",
        f"  - If you don't know the file, or the book doesn't need it, take it out of {where}.",
        "  - If the pictures in it are TIFF, put PNG or JPEG ones in their place, and if the "
        "sounds are WAV, FLAC or MP3 ones, which a zip hardly packs.",
        "  - If you trust it as it is, run again with "
        f"--max-document-size {value}, which reads each file found, or with 0, which "
        "reads any."))


def large_references(base, part):
    """The reference documents of the part's targets that say their parts
    unpack to more than a run reads (held_reference): for each file, its
    setting, its name as the setting gives it, the target, and what was
    found of it (limits.document_past). The settings are read as they're
    written, since a run asks this before it resolves them
    (oerconfig.target_references), and one that names no file here is left
    for the run to say so. The zips' directories alone are read."""
    large, asked = [], set()
    for setting, name, target in oerconfig.target_references(
            P(base).config_file(), part, DEFAULT_PART or part):
        try:
            path = os.path.abspath(P(base).named(name, setting=setting))
            if path in asked or not os.path.isfile(path):
                continue
            asked.add(path)
            with zipfile.ZipFile(path) as archive:
                found = limits.document_past(archive, LIMITS.document_size)
        except (projectpaths.Refused, *bags.UNREAD_ZIP):
            continue
        if found:
            large.append((setting, name, target, path, found))
    return large


def refuse_large_sources(base, part):
    """Stop the run for every file it would read that's past
    --max-document-size, by whichever rule, at once: the Word files and
    decks at the top of the part's sources (refuse_large_documents), every
    other zip there the strip of metadata reads (refuse_large_zips), and
    the targets' reference documents (large_references). Asked one after
    the other, each stopping the run for its own, a part with a deck and a
    data.zip past the size stopped two runs, the first naming a value the
    second file was past (measured, 2026-12-24: 413K, then 500K), and so
    did a Word source and a larger docx.reference_doc (907K, then 3M).
    Where one rule alone finds anything, the run stops with that rule's
    words, as before, a single reference document's where its target
    reads it (held_reference). Otherwise each file is named in a line of
    its rule's, and the run says one value of the option that reads them
    all. A file more than one rule finds is the first's."""
    documents = large_documents(base)
    top = P(base).top()
    held = {os.path.abspath(P(base).source(name)) for name, _why, _found in documents}
    zips = [(name, found) for name, found in large_zips(base, part)
            if os.path.abspath(os.path.join(top, name)) not in held]
    held |= {os.path.abspath(os.path.join(top, name)) for name, _found in zips}
    references = [entry for entry in large_references(base, part) if entry[3] not in held]
    if len([rule for rule in (documents, zips, references) if rule]) < 2 \
            and len(references) < 2:
        refuse_large_documents(base, documents)
        refuse_large_zips(base, part, zips)
        return
    for line in large_document_lines(documents) + large_zip_lines(zips):
        say(line)
    for setting, name, target, _path, (total, member, largest) in references:
        say(f"ERROR: {setting} is {name} for target {target}, whose parts unpack to "
            f"{bags.human_size(total)} ({member} alone to {bags.human_size(largest)}).")
    folder = os.path.relpath(P(base).sources(part), top)
    where = "the book's folder" if folder == os.curdir else f"{folder}/"
    value = limits.enough(max([found[0] for _name, _why, found in documents]
                              + [found[0] for _name, found in zips]
                              + [found[0] for *_named, found in references]))
    if references:
        files = "files this run would read"
        documents_held = ("a Word or PowerPoint file, a source at the top or a reference "
                          "document, whose parts unpack to more than that, a deck among the "
                          "sources to more than twice its own size too, and any other zip there")
    else:
        files = "files among the part's sources"
        documents_held = ("a Word or PowerPoint file at the top whose parts unpack to more than "
                          "that, a deck to more than twice its own size too, and any other zip")
    die(projectpaths.lines(
        f"Stopping: {len(documents) + len(zips) + len(references)} {files} are past the "
        f"{bags.human_size(LIMITS.document_size)} a run reads of one (--max-document-size): "
        f"{documents_held} whose pictures, videos, sounds, PDFs, and properties unpack to more "
        "than that and to more than twice the file's size. Nothing was converted. To go on, do "
        "one of these:",
        f"  - If you don't know a file, or the book doesn't need it, take it out of {where}"
        + (f", or a reference document's setting out of {CONFIG_NAME}." if references else "."),
        "  - If you trust them as they are, run again with "
        f"--max-document-size {value}, which reads each file found, or with 0, which "
        "reads any."))


def checked_reference(target, setting, path, name, work=None, after=""):
    """Stop the run where the Word or PowerPoint file a reference
    document's setting names (docx.reference_doc, slides.reference_doc),
    name as the setting gives it and at path, holds a part that
    declares a document type (xmltext.typed_member), or whose parts can't
    be read as a zip's, or whose parts come to more than a run reads
    (held_reference), which is asked first, of the zip's directory alone.
    Pandoc's writers parse some of a reference
    document's parts and put an entity such a part declares in place of its
    name in the file they write, and copy others as they are, the document
    type with them, under 3.14 and 3.15 alike (measured, 2026-12-21 and
    22); neither Word nor PowerPoint writes one, and a run refuses a Word
    source that holds one (docxrepair.typed_parts). after ends the
    message, where the run has converted nothing yet.

    Given work, the run's work folder, returns the path of a copy of the
    file there, which is what's checked and what Pandoc is to be given
    (bags.own_copy), never the file itself. Pandoc's reader of a zip goes
    from its front and compares no size or checksum, where zipfile goes
    from the directory at its end: of two reference documents end to end,
    the check read the second and Pandoc wrote with the first (measured,
    3.14 and 3.15, 2026-12-22)."""
    import xmltext
    kind, ending = ("PowerPoint", ".pptx") if setting.startswith("slides.") else ("Word", ".docx")
    held_reference(target, setting, path, name, after)
    try:
        if work:
            own = os.path.join(work, "references", target.name + ending)
            os.makedirs(os.path.dirname(own), exist_ok=True)
            with zipfile.ZipFile(path) as z:
                bags.own_copy(z, own)
            path = own
        with zipfile.ZipFile(path) as z:
            typed = xmltext.typed_member(z)
    except bags.UNREAD_ZIP as error:
        die(f"{setting} is {name} for target {target.name}, which can't be read as a {kind} "
            f"file ({error})." + after)
    if typed and typed.lower().endswith(".svg"):
        die(f"{setting} is {name} for target {target.name}, whose picture {typed} has a document "
            "type (<!DOCTYPE) that says more than which SVG it is, as one that declares an "
            f"entity does, for a program that opens the {kind} file to read. Save the drawing "
            "as a plain SVG, or as a PNG, and put that in its place." + after)
    if typed:
        die(f"{setting} is {name} for target {target.name}, whose part {typed} declares a "
            f"document type (<!DOCTYPE), which {kind} never writes and whose entities a "
            "program that reads it would put in place of their names." + after)
    return path


def html_template(target, base):
    """Pandoc's --template for a standalone page of an html target: the
    book's own (html.template), or nothing, for Pandoc's."""
    path = own_file(target, "html.template", base)
    if path and ACTIVE:
        copy = P(base).run_work("active", f"template-{target.name}.html")
        os.makedirs(os.path.dirname(copy), exist_ok=True)
        path = active_markup(path, copy, f"html.template for target {target.name}")
    return ["--template", path] if path else []


def page_header(target, base, work, shared):
    """The <style> a page of an html target has in its head: the run's
    (shared, page.css alone), or, where html.css names a stylesheet, one
    of the target's own with that stylesheet after page.css."""
    own = own_file(target, "html.css", base)
    if not own:
        return shared
    if ACTIVE:
        # Inside the page's <style>, where </style> would end it and begin
        # markup of the stylesheet's own.
        with open(own, encoding="utf-8", errors="replace") as fh:
            if re.search(r"</\s*style", fh.read(), re.I):
                note_active(f"html.css for target {target.name}",
                            [("the end of a stylesheet (</style)", 1, "")], stopped=True)
                die(f"{ACTIVE_OPTION[ACTIVE]}: html.css "
                    f"for target {target.name} holds </style, which in a page's <style> ends "
                    "it and begins markup of its own. Take it out. Nothing was converted.")
    path = os.path.join(work, f"head-{target.name}.html")
    with open(path, "w", encoding="utf-8") as fh, \
            open(PAGE_CSS, encoding="utf-8") as css, \
            open(own, encoding="utf-8") as book_css:
        fh.write("<style>\n" + css.read() + "\n/* From the book's html.css */\n"
                 + book_css.read() + "</style>\n")
    return path


def check_sidecar(path, setting, default, base):
    """A sidecar the config names but the filter cannot read is almost
    always a wrong path rather than a deliberately empty one, and the run
    would otherwise succeed while silently discarding every correction in
    it. The default names are exempt: not having written one yet is the
    normal starting state. Every sidecar is made UTF-8 with the byte-order
    mark before anything is converted, whether this run reads it or not:
    one that isn't UTF-8, as Excel's plain "CSV" saves one, rewritten as
    UTF-8, read in the code page Excel saved it in, the file as it was kept
    beside it, and one without the mark given it; one that doesn't read so
    stops the run (sidecars.rewrite_as_utf8). One the run doesn't rewrite,
    another user's or one read-only, is read all the same, and one it can't
    read, a link to nothing as much as one it may not read, gone without,
    the run saying so either way. One naming a folder stops it, saying
    so."""
    if os.path.isdir(path):
        die(projectpaths.lines(
            f"ERROR: {setting} is set to {path}, which is a folder, not a file.",
            f"       Name the sidecar's file, or remove the setting to use ./{default}."))
    named = os.path.abspath(path) != os.path.abspath(P(base).sidecar(default))
    # A link to nothing at the default name is gone without, said to be;
    # a setting naming one stops the run, as one naming nothing does.
    if os.path.exists(path) or (os.path.lexists(path) and not named):
        said, why = sidecars.rewrite_as_utf8(path)
        if why:
            die("ERROR: " + why)
        # In the sandbox, where sidecars/ is read-only, the run before it
        # said what it did and couldn't do (make_sidecars_utf8).
        for line in [] if os.environ.get(sandbox.INSIDE) else said:
            say(line)
        return
    if not named:
        return
    gone = f", a link to {os.readlink(path)}, which isn't there" if os.path.islink(path) else ""
    die(projectpaths.lines(
        f"ERROR: {setting} is set to {path}, which does not exist{gone}.",
        f"       A relative name resolves against {os.path.abspath(P(base).settings_folder())}.",
        f"       Create the file, or remove the setting to use ./{default}."))


# --------------------------------------------------------------------------
# 1. .docx -> .json
# --------------------------------------------------------------------------

VARIANT_FILES = set()       # every <stem>.<target>.<ext> in the directory
TARGET_NAMES = set()
# The book's word.headings and word.tracked_deletions, read once.
WORD_HEADINGS, WORD_DELETIONS = "keep", "accept"
LATEX_MAIN = []
LATEX_MACROS = "latex-conversion-macros.tex"
LANGUAGE_DECLARED = False
# Each page's source, by its name, as the readers find it: (kind, the
# file's name relative to the book's folder), kind docx, markdown, pptx,
# asciidoc, latex (the master), html, or hand; and a LaTeX book's language
# by its master, as its preamble gives it. LANGUAGES: each page's
# languages.Decision, by its name, worked out once for every target.
PAGE_SOURCES = {}
# The book's Word files, by name: (the page's name, the file's map of the
# ids the Word target hashed), for a link from one to another.
WORD_PAGES = {}
# media.fix_names: whether a name in the sources that doesn't name its file
# as every reader would is read as its file (portable_media_paths), or
# stops the run; and the names met, for the stop.
FIX_NAMES = False
NAME_SLIPS = []
# How many formulas in running text each HTML page sets in display style,
# which math.display_style_in_text keeps: by a page's stem, and by the path
# of a target's variant of one (read_variants).
DISPLAY_STYLE_KEPT = {}
DISPLAY_STYLE_VARIANTS = {}
LATEX_LANGUAGES = {}
# {master: {its \include's index in the reading's order: the page it is}}.
LATEX_PAGE_FILES = {}
LANGUAGES = {}
KIND_DECLARED = None        # project.kind as a file gives it, if one does
# In a project with a folder for each part: the part this run builds, the
# part a target with no part: is built from, the kind the part is when the
# project says (project.parts) or its folder's name does (slides), and
# the option that tells each script the run starts which part it is.
PART = None
# The project of the part this run builds, once it's chosen.
PART_BASE = None
# project.strip_metadata and keep_metadata, once the part's settings are
# read, and what each target's strip took out (strip_target).
STRIP = None
STRIPPED = []
# Each deck's license by its short name, as its page has it, for its
# slides' footer where a target's slides.license_footer asks for it.
DECK_LICENSES = {}
# Each deck's <link rel="license"> elements, as its page has them
# (license_links), for its reveal.js presentation's head.
DECK_LICENSE_LINKS = {}
DEFAULT_PART = None
PART_KIND = None
PART_ARGS = []
# Whether this run is of a part no target names, which is unpacked and
# checked, the target it would have on its own implied, nothing built.
UNTARGETED = False
# For an unpacker the run starts: --no-sandbox where the run has none, since
# an unpacker reads a part's upstream file in a sandbox of its own, before
# the run starts its own (unpacking.confined).
UNPACK_ARGS = []
# For a builder the run starts, in a run that builds each target beside
# its folder: build it there too.
BESIDE_ARGS = []
# --allow-read, passed on to build-pdf.py (texreads.ALLOWED holds the
# folders for this run).
ALLOW_ARGS = []
# --trust-latex: how far LaTeX the book supplies is trusted
# (lib/latextrust.py), passed on to build-pdf.py and a deck's PDF; at no,
# the targets only TeX builds are refused, and below yes a LaTeX book.
TRUST = "yes"
# How the level is said: --trust-latex no, or --paranoid's --trust-latex no.
TRUST_SAID = "--trust-latex yes"
# What the build record says of the run's trust (lib/buildrecord.py's
# _trust): its level, its preset, and each option looser than it.
TRUST_RECORD = {}
TEX_FORMATS = ("pdf", "latex")
# --allow-remote-pictures: a picture or a medium a page names by URL is
# left as it is, warned of once a part (REMOTE_SAID), where it otherwise
# stops the run (check_remote, which says what becomes of it).
ALLOW_REMOTE = False
REMOTE_SAID = []
# --sandbox-env NAME and --sandbox-read PATH: a variable the sandbox's
# environment keeps, and a path it shows read-only, besides its own
# (enter_sandbox); each counted in the targets' stamps.
SANDBOX_ENV = []
SANDBOX_READ = []
# The paths of PATHS_READ in full, as they were given, for a link on the
# way to one to be made inside too (sandbox.named_links).
NAMED_PATHS = []
# What each program the run starts may use, and how many run side by side
# (--max-memory, --max-time, --max-file-size, --max-processes, --jobs;
# lib/limits.py), and what a Word source, a reference document, or a deck
# packed tight may unpack to (--max-document-size).
LIMITS = limits.Limits()
# The run's one moment and where it came from (tiversion.one_moment).
MOMENT = (None, None)
# The project whose build record this run writes when it ends, or None,
# and which of the checkers its output check ran (buildrecord._checkers).
RECORD_BASE = None
RECORD_CHECKS = "full"
# What the identity check found, (state, inputs digest, files digest,
# draft), for the build record; None where it made none (identity_check).
RUN_INPUTS = None
# A slides run of decks written in Markdown: each .md a deck, read and
# filtered as a page is, and written by the formats a deck has; or of
# PowerPoint decks converted for a target of another format than source,
# each read by pptxsource.py, then likewise (PPTX_RUN).
DECK_RUN = False
PPTX_RUN = False
# Each deck's source file by its page's name, which names a PDF or a
# PowerPoint file whose deck has no title.
DECK_SOURCES = {}
DECK_FORMATS = ("html", "pdf", "pptx", "revealjs", "markdown", "source")
# The PowerPoint decks this run's checks read and its conversion couldn't
# (read_pptx_to_json), which fail the run.
DECKS_UNCONVERTED = []
# The Pandoc whose PowerPoint writer keeps a table and the text around it
# on one slide (3.10.1, #11433), which deck-pptx.lua's cutting of slides
# follows; an older one cut such a slide into slides with no title.
PPTX_PANDOC = (3, 10, 1)
# The Pandoc whose reveal.js template loads reveal.js 6's plugins (3.12),
# which the copy beside a deck's presentation is.
REVEALJS_PANDOC = (3, 12)
TITLE_DECLARED = False
DECLARED_PROJECT = {}
# What the sources say about the book, read from a master file: its title,
# authors, language, and order (master_hint).
BOOK_HINT = {}
# The targets not written for want of the book's name: the run ends with
# an error once everything else is written.
UNNAMED = []
# A LaTeX book's own \definecolor statements, for a PDF built from its
# pages, where a formula can still name one (\color{redcards}).
LATEX_COLORS = []
# The first master's page layout (latexsource.page_layout), for a PDF
# built from the pages, and whether the book is LaTeX, whose PDF keeps its
# own layout, set or not, where any other has the default page.
LATEX_LAYOUT = {}
LATEX_BOOK = []
# A LaTeX book's latexmk settings, which latexmk reads from the folder it
# runs in and runs as Perl: read only with --trust-latexmkrc (LATEXMKRC).
LATEXMKRC_NAMES = (".latexmkrc", "latexmkrc")
LATEXMKRC = False
# What the run does with what a book holds that can run in a reader's
# browser (lib/activecontent.py): None, the report alone; "refuse"
# (--active-content refuse), stop; "strip" (--active-content strip), take it
# out of what the run writes, stopping only for what it can't.
ACTIVE = None
# --active-content's values; allow, the default, is ACTIVE None.
ACTIVE_CHOICES = ("refuse", "strip", "allow")
# How each is said in a message: the option, or the preset that set it
# (main).
ACTIVE_OPTION = {"refuse": "--active-content refuse", "strip": "--active-content strip"}
# A PDF figure written with its fonts embedded (latexbuild.embed_figure_fonts),
# by its path in the book, for the next copy that needs it.
EMBEDDED_FIGURES = {}


def variant_sources(base, target):
    """{stem: path} of the files that replace a source for one target:
    <stem>.<target>.md, .docx, .html, or .adoc, and for a target whose
    edition's audience names instructors or mentors, <stem>.instructors.<ext>
    or <stem>.mentors.<ext>, or for one whose names learners,
    <stem>.learners.<ext>, where the target has none of its own. The page
    keeps the stem, so contents, links, and sidecars don't know which file
    produced it. An edition whose audience matches more than one of a
    page's variants takes the one for instructors, then the one for
    mentors, then the learners'."""
    name = target.name if hasattr(target, "name") else str(target)
    found, clashes = {}, []
    for stem, path in _named_variants(base, name):
        if stem in found:
            clashes.append((found[stem], path))
        found[stem] = path
    for one, other in clashes:
        die(f"{os.path.relpath(one, P(base).sources())} and {os.path.relpath(other, P(base).sources())} "
            f"are both target {name}'s variant of the same page. "
            "Keep one. Nothing was converted.")
    readers = variant_audience(target)
    if not readers:
        return found
    by_audience = audience_variants(base)
    for stem in sorted({s for files in by_audience.values() for s in files}):
        if stem in found:
            continue                    # the target's own variant is more specific
        for audience in AUDIENCE_ORDER:
            if audience in readers and stem in by_audience[audience]:
                found[stem] = by_audience[audience][stem]
                break
    return found


# The readers a variant file can be for, <stem>.<audience>.<ext>, in the
# order an edition for several takes them: an instructor's version holds
# a mentor's and more, and a mentor's a learner's.
AUDIENCE_ORDER = ("instructors", "mentors", "learners")
AUDIENCE_NAMES = ("learners", "instructors", "mentors")


def _variant_dirs(base):
    return [P(base).sources()] + ([P(base).source(PASSTHROUGH)] if PASSTHROUGH else [])


def _named_variants(base, name):
    """(stem, path) for each <stem>.<name>.<ext> among the sources."""
    for directory in _variant_dirs(base):
        for ext in SOURCE_EXTENSIONS:
            for path in sorted(glob.glob(os.path.join(directory, f"*.{name}{ext}"))):
                yield safe_stem(os.path.basename(path)[:-len(f".{name}{ext}")]), path


def audience_variants(base):
    """{audience: {stem: path}} of the variant files for an audience,
    <stem>.learners.<ext>, <stem>.instructors.<ext>, <stem>.mentors.<ext>.
    Two for one audience and one page (ch03.instructors.md and
    ch03.instructors.docx) stop the run."""
    out = {}
    for audience in AUDIENCE_NAMES:
        found = {}
        for stem, path in _named_variants(base, audience):
            if stem in found:
                die(f"{os.path.relpath(found[stem], P(base).sources())} and "
                    f"{os.path.relpath(path, P(base).sources())} are both the {audience}' "
                    "variant of the same page. Keep one. Nothing was converted.")
            found[stem] = path
        out[audience] = found
    return out


def kept_names(found):
    """({a medium's name as Pandoc wrote it: the name it's kept under} for
    found, paths from a Word file's media folder; those still refused,
    none unless the rounds ran out). A name no unpacker writes into a part
    (unpacking.settings_names) gets one without the dots its names begin
    with, or with -kept before its extension, and a number after that
    where the name is taken.

    Every new name is chosen before a file is moved, and the names as
    they'll be are asked the same question together: chosen one at a
    time, media/.git/ became media/git/, the repository it was, and a
    HEAD beside .objects/ and .refs/, no repository, became one once
    their dots were gone (measured, 2026-12-20). A HEAD that the new
    names make a repository's is HEAD-kept. A name is looked for among
    those taken as a file system that folds names may compare it, so that
    no medium is moved onto another; and a number goes on from the last
    one its name was given: begun at 2 each time, ten thousand media that
    come to one name once their dots are gone took 23 s, the square of
    them (measured, 2026-12-20)."""
    import unpacking

    def folded(path):
        return "/".join(bags.folded(part) for part in path.split("/"))

    refused = unpacking.settings_names(found)
    taken, named, numbers = {folded(f) for f in found}, {f: f for f in found}, {}
    for _ in range(8):
        if not refused:
            break
        first = {now: old for old, now in named.items()}
        for now in sorted(refused):
            parts = [part.translate(bags.PASSED_OVER).lstrip(".") or "file"
                     for part in now.split("/")]
            stem, extension = os.path.splitext(parts[-1])
            new = "/".join(parts)
            if new == now or folded(new) in taken or unpacking.settings_names([new]):
                new = "/".join(parts[:-1] + [stem.rstrip(". ") + "-kept" + extension.rstrip(". ")])
            base_name = new
            head, tail = os.path.splitext(base_name)
            n = numbers.get(folded(base_name), 2)
            while folded(new) in taken:
                new, n = f"{head}-{n}{tail}", n + 1
            numbers[folded(base_name)] = n
            taken.add(folded(new))
            named[first[now]] = new
        refused = unpacking.settings_names(sorted(named.values()))
    return named, sorted(refused)


def plain_media(folder, intermediate, name):
    """The media Pandoc wrote for the Word file name, under folder
    (--extract-media), with none left under a name no unpacker writes into
    a part (unpacking.settings_names): Pandoc writes each under the name
    the Word file gives it, so one stored as word/media/CLAUDE.md that no
    picture's kind could be told for stayed in the run's work folder as
    media/CLAUDE.md, where the run, stopping for it, sends whoever looks
    (measured, 2026-12-19); a name beginning with a dot and a HEAD beside
    objects and refs are written the same way (read). Each is moved to
    another name (kept_names), the reference to it in intermediate, the
    file's page as Pandoc read it, following, and the run says so. Returns
    how many were moved.

    A move that fails stops the run with a message, where it was a
    traceback: a new name a folder already held, one whose folder was a
    file, or one past a name's 255 bytes (measured, 2026-12-21). Its
    caller takes the media out of the work folder then (word_media), since
    those not yet moved are still under the names Pandoc gave them: a .git/
    left whole beside a dot name that sorts before it and failed, where
    git status ran the command its config named, or a HEAD beside the
    objects/ and refs/ moved before it (measured, 2026-12-21)."""
    found = []
    for here, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(here, d)))
        found.extend(os.path.relpath(os.path.join(here, f), folder).replace(os.sep, "/")
                     for f in sorted(files))
    named, refused = kept_names(found)
    if refused:
        die(f"{name}: its media can't be kept in the run's work folder under names a program "
            f"working there wouldn't take for its own: {projectpaths.shown(refused[0])} is "
            "still one.")
    moved = {old: new for old, new in named.items() if old != new}
    if not moved:
        return 0
    real = os.path.realpath(folder)
    for old, new in sorted(moved.items()):
        dest = os.path.join(folder, *new.split("/"))
        # A link standing where the new name's folder would be made isn't
        # followed out of the media's own folder. In a sandboxed run this
        # runs inside the sandbox, which lets it write output/ alone; with
        # --no-sandbox it runs with the person's own reach, in a folder a
        # program of an earlier, sandboxed run could have left a link in.
        where = os.path.realpath(os.path.dirname(dest))
        if where != real and not where.startswith(real.rstrip(os.sep) + os.sep):
            die(f"{name}: {projectpaths.shown(old)}, one of its media, can't be kept in the "
                f"run's work folder under another name: "
                f"{os.path.relpath(os.path.dirname(dest), os.path.dirname(folder))} leads "
                "out of it by a link. Delete output/work/, and run this again.")
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            os.replace(os.path.join(folder, *old.split("/")), dest)
        except OSError as error:
            die(f"{name}: {projectpaths.shown(old)}, one of its media, can't be kept in the "
                f"run's work folder as {projectpaths.shown(new)}: "
                f"{error.strerror or error}.")
        # A folder under a dot name that held nothing else goes too.
        emptied = os.path.dirname(old)
        while emptied:
            try:
                os.rmdir(os.path.join(folder, *emptied.split("/")))
            except OSError:
                break
            emptied = os.path.dirname(emptied)
    top = os.path.basename(folder.rstrip(os.sep))
    references = {f"{top}/{old}": f"{top}/{new}" for old, new in moved.items()}

    def follow(node):
        stack = [node]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if node.get("t") == "Image" and node["c"][2][0] in references:
                    node["c"][2][0] = references[node["c"][2][0]]
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
    with open(intermediate, encoding="utf-8") as fh:
        document = json.load(fh)
    follow(document)
    with open(intermediate, "w", encoding="utf-8") as fh:
        json.dump(document, fh)
    shown = ", ".join(f"{projectpaths.shown(old)} as {projectpaths.shown(new)}"
                      for old, new in sorted(moved.items())[:5])
    say(f"WARNING: {name}: {len(moved)} of its media "
        f"{'is' if len(moved) == 1 else 'are'} kept in the run's work folder under another "
        f"name ({shown}{', ...' if len(moved) > 5 else ''}): each had a name a program or a "
        "coding assistant working in that folder may take for its own settings or "
        "instructions.")
    return len(moved)


def word_media(base, folder, read):
    """read(), Pandoc's reading of a Word file with its media extracted
    into folder and kept by plain_media, with the folder taken out of the
    run's work folder where the run stops partway, or anything else ends
    it there. Pandoc writes the media one by one under the names the Word
    file stores them by, and plain_media moves those it refuses one by
    one: a Word file whose media are .git/'s files and a name Pandoc
    couldn't write after them, or a name plain_media couldn't move before
    them, left .git/ whole in the work folder when the run stopped, where
    git status ran the command its config named (measured, 2026-12-21).
    The folder is taken out through no link (projectpaths.linked_above),
    and left, the link named, where one is on the way to it.

    In a sandboxed run this runs inside the sandbox, as the reading does,
    so it acts only where the run inside is let to end itself: one killed,
    or ended with bubblewrap, leaves the folder, and the run outside takes
    it out then (stored_media_out)."""
    try:
        return read()
    except BaseException:
        root, here = os.path.abspath(P(base).top()), os.path.abspath(folder)
        if os.path.commonpath([root, here]) == root:
            taken_out(root, here)
        raise


def say_ending(text):
    """say, for a run that's stopping and has something left to do: a
    terminal that's gone, as when the run is told to end because it
    closed, refuses the words, and what's to be done goes on."""
    try:
        say(text)
    except OSError:
        pass


def taken_out(root, here):
    """A Word file's folder of the run's work folder, here, taken out,
    through no link: True where it's gone. Where a link is on the way to
    it, it's left and the link named; where it's still there afterward,
    that's said too, since what it holds is under the names the Word file
    stored it by."""
    link = projectpaths.linked_above(root, here, itself=True)
    shown = projectpaths.shown(os.path.relpath(here, root))
    if link:
        say_ending(f"WARNING: {projectpaths.shown(link)} is a link, so the media Pandoc wrote "
                   f"under {shown} were left as they are: delete output/work/.")
        return False
    shutil.rmtree(here, ignore_errors=True)
    if os.path.lexists(here):
        say_ending(f"WARNING: the media Pandoc wrote under {shown} couldn't all be taken out, "
                   "and are under the names their Word file stored them by: delete "
                   "output/work/.")
        return False
    return True


def stored_media_out(base):
    """Outside the sandbox, once the run inside it has ended other than
    well: each folder of the part's run folder that a Word file's media
    are written to, and that still holds a name no unpacker writes into a
    part (unpacking.settings_names), is taken out, through no link
    (taken_out), and the run says so. Returns how many.

    The reading takes its own media out where it stops (word_media), but
    it runs inside the sandbox, and a run inside that's killed, or that
    ends with bubblewrap, never gets to: Ctrl-C on a terminal, a signal to
    the run's process group, and the run inside killed each left a .git/
    whole under a page's media/, which Git took for a repository
    (measured, 2026-12-21). The folders are those of the part's Word
    files, a page's and a variant's, and no other: a build's own folder
    there is what a person reads to see why it stopped."""
    import unpacking
    project = P(base)
    if not isinstance(project, projectpaths.Tree):
        return 0
    # The part's run folder by its name, not made here: this runs outside
    # the sandbox, after a program inside it could have left a link on the
    # way, which nothing is made, listed, or taken out through.
    root = os.path.abspath(project.top())
    top = os.path.abspath(project.run_work("parts", project.part()))
    link = projectpaths.linked_above(root, top, itself=True)
    if link:
        say_ending(f"WARNING: {projectpaths.shown(link)} is a link, so the media Pandoc wrote "
                   f"under {projectpaths.shown(os.path.relpath(top, root))} were left as they "
                   "are: delete output/work/.")
        return 0
    try:
        sources = sorted(os.listdir(project.source()))
    except OSError:
        return 0
    folders = set()
    for name in sources:
        if name.lower().endswith(".docx"):
            folders.update((safe_stem(name[:-5]), variant_media(name)))
    gone = []
    for folder in sorted(folders):
        here = os.path.join(top, folder)
        if not folder or not os.path.lexists(here):
            continue
        if os.path.islink(here):
            taken_out(root, here)
            continue
        if not os.path.isdir(here):
            continue
        found = []
        for at, dirs, files in os.walk(here):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(at, d))]
            found.extend(os.path.relpath(os.path.join(at, name), here).replace(os.sep, "/")
                         for name in dirs + files)
        if unpacking.settings_names(found) and taken_out(root, here):
            gone.append(here)
    for here in gone:
        say_ending(f"NOTE: {projectpaths.shown(os.path.relpath(here, root))} held a Word "
                   "file's media under the names the file stored them by, the run having "
                   "stopped before they were kept under others, and was taken out of the "
                   "run's work folder.")
    return len(gone)


def variant_media(name):
    """The folder a Word variant's pictures are extracted into, named by
    the variant's file: ch03.instructors.docx's in ch03.instructors/media,
    beside the page's own in ch03/media."""
    return os.path.splitext(os.path.basename(name))[0]


def variant_key(path):
    """The name a variant file is known by apart from its page, its own
    without the extension (ch03.instructors): the filter's SOURCE_FILE_STEM,
    the rows a remediated copy is written from, the folder its pictures and
    its reading are in, and its own rows in table-captions.csv
    (ch03.instructors#table-2)."""
    return variant_media(path)


def every_variant(base, targets, stems):
    """[(stem, path)] of every variant file of this run's pages, each
    target's own and each audience's, once, in order of path: what a
    source target writes again beside its pages."""
    found = {}
    for target in targets:
        for stem, path in _named_variants(base, target.name):
            found[os.path.abspath(path)] = (stem, path)
    for files in audience_variants(base).values():
        for stem, path in files.items():
            found[os.path.abspath(path)] = (stem, path)
    return [pair for _, pair in sorted(found.items())
            if pair[0] in stems and not (pair[1].endswith(".html")
                                         and in_passthrough(base, pair[1]))]


def variant_alt_rows(base, variants, alt_file, work):
    """The image-alt sidecar a filter reads, with a row for each picture a
    Word variant (variants: (stem, path) pairs) holds that has none of its
    own and is the same picture, byte for byte, as one of the page's own
    that has one: the page's row, under the variant's name for it. A name
    the two files share can be another picture, so it's the bytes that
    match. alt_file itself where nothing is added: a copy in work
    otherwise."""
    variants = [(stem, path) for stem, path in variants if path.endswith(".docx")]
    if not variants or not alt_file or not os.path.isfile(alt_file):
        return alt_file
    with sidecars.opened(alt_file) as fh:
        rows = list(sidecars.dict_rows(fh))
    if not rows:
        return alt_file
    by_image = {(r.get("Image") or "").strip(): r for r in rows}
    run_dir = P(base).run_dir()

    def digests(folder):
        out = {}
        for path in sorted(glob.glob(os.path.join(run_dir, folder, "media", "*"))):
            if os.path.isfile(path) and not os.path.islink(path):
                with open(path, "rb") as fh:
                    out.setdefault(hashlib.sha256(fh.read()).hexdigest(),
                                   f"{folder}/media/{os.path.basename(path)}")
        return out
    added = []
    for stem, path in sorted(variants):
        own = digests(stem)
        mine = variant_media(path)
        for digest, image in digests(mine).items():
            if image in by_image or digest not in own:
                continue
            row = by_image.get(own[digest])
            if row and (row.get("Alt") or "").strip():
                added.append(dict(row, Image=image))
    if not added:
        return alt_file
    handle, copy = projectpaths.mkstemp(prefix="image-alt-", suffix=".csv", dir=work)
    fields = [name for name in rows[0].keys() if name is not None]
    # Guarded as the sidecar was: the filter takes the apostrophe off
    # again as it reads, so a text the rows hold unguarded, one beginning
    # with an apostrophe before a minus sign say, reads back as it was.
    with os.fdopen(handle, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(fields)
        writer.writerows([row.get(name) for name in fields] for row in rows + added)
    return copy


def variant_audience(target):
    """The readers of the edition a target builds, for its variant files:
    None for a target that builds none, or whose edition isn't one (the
    run stops on that before anything is built, edition_problems)."""
    if getattr(target, "edition", None) is not None:
        return target.edition.audience
    if not hasattr(target, "resolved"):
        return None
    try:
        edition = editions.for_target(target.resolved.project, target["edition"],
                                      target.format, bool(DECK_RUN))
    except (ValueError, KeyError):
        return None
    return edition.audience if edition is not None else None


def audience_variant_problems(base):
    """Stop a run with a variant file for an audience that stands in for no
    page, before anything is converted: ch03.instructors.docx beside no
    ch03 would be a page in no edition but the instructors'."""
    wrong = []
    for audience, files in audience_variants(base).items():
        for stem, path in files.items():
            if not any(os.path.isfile(os.path.join(d, stem + ext))
                       for d in _variant_dirs(base) for ext in SOURCE_EXTENSIONS):
                wrong.append(os.path.relpath(path, P(base).sources()))
    if wrong:
        die(f"{', '.join(wrong[:3])}{' and more' if len(wrong) > 3 else ''}: a variant for an "
            "audience stands in for a page of the same name, which isn't there. For a page in "
            "some editions alone, name it as a page and give it its audience in contents. "
            "Nothing was converted.")


def contents_names(nodes):
    """Every name contents gives a page, at any depth: an entry that's a
    name, or a mapping's page."""
    found = set()
    if isinstance(nodes, str):
        found.add(nodes)
    elif isinstance(nodes, list):
        for node in nodes:
            found |= contents_names(node)
    elif isinstance(nodes, dict):
        if isinstance(nodes.get("page"), str):
            found.add(nodes["page"])
        for value in nodes.values():
            if isinstance(value, (list, dict)):
                found |= contents_names(value)
    return found


def orphan_variant_problems(base, targets, project):
    """Stop a run with a file named as a target's variant of a page,
    <page>.<name>.<ext> beside <page>, where no target here is named
    <name> and contents doesn't name it as a page of its own: one.teach.md
    beside one.md, its teach target gone or never declared, had been a
    page, a chapter of a book whose contents is guessed, or a page beside
    one with contents. Whether it's meant for a target or for the book
    can't be told, so the run asks. <name> is one a target could have
    (oerconfig.NAME_RE), so a page named Chapter 1.Draft or 1.2 isn't
    taken for one."""
    if DECK_RUN:
        return
    declared = {t.name for t in targets} | set(AUDIENCE_NAMES)
    listed = contents_names(project.get("contents"))
    wrong = []
    for directory in _variant_dirs(base):
        if not os.path.isdir(directory):
            continue
        for name in sorted(os.listdir(directory)):
            stem, ext = os.path.splitext(name)
            if ext not in SOURCE_EXTENSIONS or "." not in stem:
                continue
            page, own = stem.rsplit(".", 1)
            if own in declared or not oerconfig.NAME_RE.match(own) or not page:
                continue
            if not any(os.path.isfile(os.path.join(directory, page + e))
                       for e in SOURCE_EXTENSIONS):
                continue
            if safe_stem(stem) in listed or stem in listed:
                continue
            wrong.append((os.path.relpath(os.path.join(directory, name), P(base).sources()),
                          safe_stem(page), own, safe_stem(stem)))
    if wrong:
        shown = wrong[:3]
        die("; ".join(f"{path} is named as target {own}'s variant of the page {page}, and no "
                      f"target here is named {own}" for path, page, own, _ in shown)
            + (f"; and {len(wrong) - 3} more" if len(wrong) > 3 else "")
            + ". Declare the target in conversion.yaml for a variant, or, for a page of its own, "
            "list it in contents (" + ", ".join(stem for *_, stem in shown) + "), or rename "
            "it. Nothing was converted.")


def in_passthrough(base, path):
    return bool(PASSTHROUGH) and os.path.dirname(os.path.abspath(path)) \
        == os.path.abspath(P(base).source(PASSTHROUGH))


def is_variant(name):
    """A file whose second-to-last name segment is a target's name."""
    return name in VARIANT_FILES


def markdown_sources(base, fragments, decks=False):
    """The .md files this run converts: a page each, the way a .docx is,
    those in the pass-through directory too (named by its path, since
    they're read from the book's directory as though they sat there).

    One with a same-named .docx beside it is what a v0.1 run left behind
    and is not a source; neither is a file the header or footer setting
    names. Everything else written in Markdown is a page of the book.
    decks: the folder is slides, and each file here a deck, but for a
    repository's files about itself (README.md and the rest)."""
    found = []
    here = sorted(glob.glob(P(base).source("*.md")))
    passthrough = passthrough_dir(base)
    if passthrough and not decks:
        here += sorted(glob.glob(os.path.join(passthrough, "*.md")))
    for path in here:
        name = os.path.relpath(path, P(base).sources()).replace(os.sep, "/")
        if os.path.abspath(path) in fragments or is_variant(name):
            continue
        if os.path.exists(P(base).source(name[:-3] + ".docx")):
            continue
        # A LaTeX book's repository files, which aren't the book's pages,
        # nor a folder of decks'.
        if name.lower() in REPOSITORY_FILES and (decks or latex_master(base, quiet=True)):
            continue
        found.append(name)
    return found


def page_name_of(name):
    """The page a source file becomes: its name without the extension,
    made safe for a link. Every format is named the same way, so this is
    where two of them can meet."""
    return safe_stem(os.path.splitext(os.path.basename(name))[0])


def check_page_names(groups):
    """Stop when two files would be one page. The leftover rules have run
    by now (an .md beside a same-named .docx is v0.1's, an .html named
    after another source is an older layout's), so what's left is two
    files someone means as sources: ch1.md and ch1.adoc, Chapter 1.docx
    and Chapter-1.html, _pt/about.md and about.docx. One would silently
    overwrite the other's intermediate, and every sidecar keyed on the
    page (page-names.csv, a table caption's fallback key) would describe
    whichever won."""
    seen = {}
    for names in groups:
        for name in names:
            seen.setdefault(page_name_of(name), []).append(name)
    clashes = sorted((page, sorted(set(names))) for page, names in seen.items()
                     if len(set(names)) > 1)
    if clashes:
        die(projectpaths.lines(
            "These files would each be the same page:",
            *(f"  {page}: " + ", ".join(names) for page, names in clashes), "",
            "A page is named after its file, without the extension and made "
            "safe for a link, so two files can't both be one page. Rename "
            "one, or move the one that isn't a source out of the "
            "directory. Nothing was converted."))


def latex_master(base, quiet=False):
    """The LaTeX book's first master file, or None (latex_masters)."""
    found = latex_masters(base, quiet)
    return found[0] if found else None


def latex_masters(base, quiet=False, skip=()):
    """The LaTeX book's master files, in order, or []: the one .tex file
    in the book's directory with \\documentclass and \\begin{document}, or
    those latex.main names, by path or pattern, when there are several:
    the textbook when one set of chapters makes a textbook and a workbook,
    or every document when the book is a set of documents each built on
    its own (FINC 308's topics). A master that only gathers PDFs with
    \\includepdf has nothing to convert, and the run says which documents
    to name instead. skip: folders a .tex file there is a copy in (a
    run's output), not a source."""
    import latexsource
    chosen, problem = latexsource.chosen_masters(base, LATEX_MAIN)
    if problem is None or quiet:
        return chosen
    found = latexsource.masters(base)
    if problem[0] == "entry":
        _, entry, matches = problem
        die(f"latex.main names {entry}, which "
            + ("isn't here" if not matches else
               "isn't a whole LaTeX document (one with \\documentclass and "
               "\\begin{document})" if len(matches) == 1 else
               "matches no whole LaTeX document (one with \\documentclass "
               "and \\begin{document})")
            + (": " + ", ".join(found) + (" is." if len(found) == 1 else " are.")
               if found else "."))
    if problem[0] == "several":
        die(f"{len(found)} files here are each a whole LaTeX document: "
            + ", ".join(found) + ". Set latex.main to the one that is the "
            "book, or list them all when each is a part of it.")
    _, master, pdfs = problem
    sources, without = latexsource.binder_sources(base, pdfs, skip)
    gathers = (f"{master} gathers {len(pdfs)} PDF(s) with \\includepdf and holds no "
               "LaTeX of its own to convert: each PDF is a document built on its "
               "own. ")
    if not sources:
        die(gathers + "None of them has a whole LaTeX document of the "
            "same name here; latex.main can name the documents to convert. "
            "Nothing was converted.")
    die(projectpaths.lines(
        gathers + f"{len(sources)} of them have the LaTeX they're built from here, a "
        "whole document of the same name. To convert those, in the order "
        f"{master} gives them, name them in conversion.yaml:", "",
        "defaults:", "  latex:", "    main:", *(f'      - "{s}"' for s in sources), "",
        (f"{len(without)} have no LaTeX here: "
         + ", ".join(os.path.basename(p) for p in without[:6])
         + (", ..." if len(without) > 6 else "") + ". "
         if without else "")
        + "Nothing was converted."))


LATEXMATH = re.compile(r"latexmath:\[((?:\\.|[^\]\\])*)\]")
LATEXMATH_OPENING = re.compile(r"latexmath:\[")
LATEXMATH_READ = re.compile(r"(?:\\.|[^\]\\])*")


def latexmath_sub(function, text):
    """LATEXMATH.sub(function, text), each macro's TeX read once: the
    pattern read on from each latexmath:[ to the next ] it doesn't escape,
    so a stranger's run of them with none after cost the run's square. A
    macro inside another's TeX is read from its [ as the other's is, a
    plain character before it, so where the other's fails it fails too."""
    pieces, last, after = [], 0, 0
    for opening in LATEXMATH_OPENING.finditer(text):
        if opening.start() < after:
            continue
        found = LATEXMATH.match(text, opening.start())
        if found:
            pieces += [text[last:found.start()], function(found)]
            last = after = found.end()
        else:
            after = LATEXMATH_READ.match(text, opening.end()).end()
    return "".join(pieces) + text[last:]


def adoc_root_index_text(path):
    """The text of an AsciiDoc file with each latexmath:[...] that holds an
    escaped bracket, \\], given its brackets as character references, or
    None when there's none. A root's index in brackets, \\sqrt[3]{2}, is
    written \\sqrt[3\\]{2}, as Asciidoctor reads it (markdown-source.lua);
    Pandoc's reader ends the macro at that \\], and in a footnote loses the
    whole footnote (GIAM's). With &#91; and &#93; it reads to the end, and
    asciidoc-source.lua turns them back into the brackets. None too for a
    file that isn't UTF-8, which Pandoc reads as Latin-1, warning of it."""
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        # Its line ends as Python reads a text file's.
        text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        return None
    if "\\]" not in text:
        return None

    def fix(m):
        tex = m.group(1)
        if "\\]" not in tex:
            return m.group(0)
        return "latexmath:[" + tex.replace("\\]", "&#93;").replace("[", "&#91;") + "]"
    fixed = latexmath_sub(fix, text)
    return fixed if fixed != text else None


def passages_left(count):
    """What the run says of a LaTeX book's inline commands that
    latexsource.inline_passages left as they were, past its work."""
    import latexsource
    return (f"{count} inline command(s) (\\foreignlanguage, \\enquote, \\textbf, \\mbox, and "
            "their kin) left as the book wrote them, their words not read for a paragraph "
            "break or a list: reading and writing again the commands inside them came to "
            f"more than {latexsource.PASSAGE_WORK} times their file's length, as commands "
            "nested hundreds deep do. Pandoc stops on one whose words hold either.")


def macro_calls_left(count):
    """What the run says of the calls of a LaTeX book's own macros that
    latexsource.macro_calls or written_calls left as they were, past
    their work."""
    import latexsource
    return (f"{count} call(s) of the book's own macros (for an image, a citation, an "
            "\\include, or a list's item) left as the book wrote them, not written out: "
            "reading their arguments or writing out the calls came to more than "
            f"{latexsource.MACRO_WORK} times the book's length, as calls nested in each "
            "other's arguments thousands deep, a macro that names its argument thousands of "
            "times, or one that calls another many times over, make them. "
            "What the copy does with such a call's picture, citation, file, or item isn't "
            "done for these.")


def definitions_unread(count):
    """What the run says of a LaTeX book's definitions that latexsource
    read as of no interest, past what reading them may cost."""
    import latexsource
    return (f"{count} of the book's own definitions of macros or environments read as of no "
            "interest, their code not read: reading the definitions' code came to more than "
            f"{latexsource.DEFINITION_WORK} times the book's length, as definitions nested "
            "hundreds deep in each other make it. What the copy does with a call of the book's "
            "macro for an image, a citation, an \\include, or a block, and with its "
            "environments, isn't done for these; Pandoc's reader expands them.")


def floats_left(count):
    """What the run says of a LaTeX book's floats that
    latexsource.split_floats left as they were, past its work."""
    import latexsource
    return (f"{count} figure or table float(s) left as the book wrote them, not read for "
            "captions of their own: reading the book's floats came to more than "
            f"{latexsource.FLOAT_WORK} times its length, as floats nested hundreds deep, or "
            "captions in as many wrappers nested around them, make it. A float of these "
            "with two captions or more is one float with the last caption, as Pandoc reads "
            "it.")


LATEX_READ_CHANGES = (
    ("ifthenelse", "\\ifthenelse on a boolean read as a toggle"),
    ("unbraced_input", "\\input without braces braced"),
    ("partial_rule", "\\cline or \\cmidrule read as a whole rule"),
    ("header_declared", "table header declaration for tagging read as the pipeline's"),
    ("layout_declared", "table tagged as a division of paragraphs read as a layout table"),
    ("longtable_head", "longtable's head of one row read as its header row"),
    ("repeated_head", "longtable's head repeated for later pages read once"),
    ("deferred_notes", "note Pandoc's LaTeX writer defers out of a table's cell, a caption, or "
     "a term (\\pandocfootnotemark) read as a note where its mark is"),
    ("description_items", "description list with code before its first \\item "
     "(\\tightlist) read with its terms, which were lost"),
    ("longtable_head_rows", "longtable's head of more than one row left to the census"),
    ("bounded", "\\pandocbounded image read as the image it holds"),
    ("highlighted_code", "block of code Pandoc highlighted read as the code it shows, "
     "numbered as it was, where the reader made it a paragraph or nothing"),
    ("highlighted_inline", "inline code Pandoc highlighted (\\VERB) read as the code it shows, "
     "where a bracket or a parenthesis in it stopped the reader"),
    ("link_contents", "link's /Contents for the PDF left out"),
    ("language_spans", "span's or link's language tag for the PDF (\\oerlang) left out, "
     "babel's command inside it read"),
    ("language_passages", "passage's language tag for the PDF (oerlanguage) left out, "
     "babel's environment around it read"),
    ("babel_tags", "babeltags' command(s) (\\textfr) read as \\foreignlanguage, which the "
     "reader dropped with its words"),
    ("babel_options", "\\foreignlanguage's option(s) ([date]) left out, which stopped the "
     "reader"),
    ("babel_names", "babel language name(s) in capitals or another of babel's names for the "
     "language (francais) read as the name Pandoc's reader knows, which gave the passage no "
     "language"),
    ("babel_environments", "otherlanguage* or babeltags' environment read as "
     "\\foreignlanguage, which the reader gave no language, printing otherlanguage*'s "
     "language's name"),
    ("babel_environment_blocks", "otherlanguage* or babeltags' environment holding a heading, "
     "code, or another block the reader reads only as one read as otherlanguage, which holds "
     "blocks, where \\foreignlanguage stopped the reader"),
    ("babel_environment_arguments", "otherlanguage* or babeltags' environment in a macro's "
     "code holding its argument read as otherlanguage, which holds blocks, as the argument may "
     "be one"),
    ("babel_environment_items", "otherlanguage* or babeltags' environment holding a list's "
     "items read as a \\foreignlanguage of each item's words, which the reader read out of "
     "the list"),
    ("language_aliases", "environment of the book's own whose code opens otherlanguage* "
     "(\\newenvironment{allemand}) read as otherlanguage*, in its language, where the reader "
     "printed the language's name and gave the passage none"),
    ("item_macro_calls", "call of the book's own command that makes a list's item (\\item) "
     "in otherlanguage* written out, so the item is in the list, in the language, where the "
     "reader read it out of the list"),
    ("own_inline_code", "use of the book's own \\Verb, \\lstinline, or \\mintinline "
     "renamed, which the copy took for inline code"),
    ("provided_inline_code", "\\providecommand of \\Verb, \\lstinline, or \\mintinline left "
     "out where the book loads the package that defines it, which LaTeX then doesn't take, "
     "and the reader would"),
    ("babel_paragraphs", "\\foreignlanguage's words holding a paragraph break read as a "
     "\\foreignlanguage in each paragraph, which stopped the reader"),
    ("babel_blocks", "\\foreignlanguage's words holding a list or another environment read "
     "with the environment in otherlanguage between a \\foreignlanguage of the words before "
     "and after it, as LaTeX sets a list, which stopped the reader"),
    ("quotation_marks", "csquotes' quotation (\\enquote) given the marks LaTeX sets it with "
     "in the book's language (« » in French), where the pages had “ ”"),
    ("color_blocks", "list or another environment in \\textcolor's words read between "
     "\\textcolor around the words before it and after it, and colored too, as LaTeX colors "
     "it, where the reader made the words before it a paragraph of their own"),
    ("quotation_paragraphs", "quotation's words holding a paragraph break (\\enquote) read in "
     "each paragraph, which stopped the reader, its opening mark in the first and its closing "
     "mark in the last, as LaTeX sets it"),
    ("box_breaks", "paragraph break in a box's words (\\mbox, \\underline) read as LaTeX sets "
     "it, on one line, which stopped the reader"),
    ("inline_blocks", "list or another environment in an inline command's words (\\textbf, "
     "\\enquote, \\mbox) read between the command around the words before and after it, "
     "which stopped the reader"),
    ("textlang_passages", "polyglossia's \\textlang read as its command for the language "
     "(\\textfrench), where the reader dropped it with its words"),
    ("polyglossia_paragraphs", "\\textlang's words holding a paragraph break read as a "
     "passage in each paragraph, which stopped the reader"),
    ("polyglossia_blocks", "polyglossia's passage's words (\\textfrench, \\textlang) holding a "
     "list or another environment read with the environment in otherlanguage between a "
     "passage of the words before and after it, as LaTeX sets a list, which stopped the "
     "reader"),
    ("soul_paragraphs", "soul's command's words (\\ul, \\st, \\hl, \\so, \\caps) holding a "
     "paragraph break read as the command in each paragraph, as LaTeX sets them, which "
     "stopped the reader"),
    ("soul_words", "soul's \\so read as its words and \\caps as small capitals, where the "
     "reader dropped them with their words"),
    ("address_forms", "\\url or \\nolinkurl between two of a character (\\url|...|) braced, "
     "which stopped the reader"),
    ("path_addresses", "url's \\path read as \\nolinkurl, code, where the reader dropped it "
     "with its words"),
    ("box_specs", "\\hbox's or \\vbox's size (to 3cm, spread 1em) left out, which the reader "
     "read as words"),
    ("vbox_paragraphs", "\\vbox holding paragraphs or a list read as a minipage of the "
     "line's width, which stopped the reader"),
    ("stacked_lines", "table cell's lines stacked in \\vtop read as lines"),
    ("minipage_breaks", "line break in a minipage read as \\newline"),
    ("multicolumn_edge", "\\multicolumn's edge spacing (@{...}) left out, so its table is read"),
    ("word_spaces", "space between words a command sets (\\hspace, \\quad, \\hfill) kept as a "
     "space, which the reader dropped, running the words together"),
    ("floatrow_boxes", "floatrow box read as the figure or table it holds, with its caption, "
     "a row of them as figures side by side"),
    ("environment_arguments", "environment of a package the reader doesn't know begun without "
     "the arguments it would print (multicols's column count), a preface before it"),
    ("artifact", "image marked artifact made decorative"),
    ("image_macro_calls", "call of the book's own macro for an image written out, "
     "so its file is found"),
    ("graphics_converted", "PDF or EPS image made SVG"),
    ("graphics_scaled", "image's scale written as the width it gives the image, where the "
     "reader dropped it and set the image at its natural size"),
    ("graphics_embedded", "PDF image written beside its SVG with its fonts embedded, which "
     "PDF/UA requires, for a PDF from the pages and the latex target"),
    ("graphics_glyphs", "figure's PDF, a PDF or EPS image's or a drawing's, with the glyphs "
     "its fonts name and map to no text given the text their names give them, which PDF/UA "
     "requires"),
    ("graphics_case", "image named in a different case from its file found as macOS and "
     "Windows find it (LaTeX on Linux may not)"),
    ("visual_title", "title set as large type read as the page's title, its "
     "sections under it"),
    ("boxes", "table of one column of prose, a box around a passage, read as a "
     "division, not a table"),
    ("column_types", "table's column type defined with \\newcolumntype "
     "written out"),
    ("item_refs", "\\ref to an enumerated item written as the item's number"),
    ("include_macro_calls", "call of the book's own macro that \\include-s a file "
     "written out, so the page begins where its file does"),
    ("environment_definitions", "environment the book defines written as the commands "
     "LaTeX makes of it, so the reader can balance its groups"),
    ("group_commands", "\\begingroup and \\endgroup read as braces"),
    ("kept_groups", "group or number after a command the reader takes whole kept "
     "apart from it, so it's read"),
    ("boxes_unwrapped", "box (\\fbox, \\makebox, \\resizebox, and the like) read as "
     "what it holds, which the reader dropped with it"),
    ("titlesec", "titlesec setting for how a heading looks left out"),
    ("colors", "color the book defines written as CSS"),
    ("nameref", "\\nameref read as a link to the label, its text the section's title"),
    ("split_floats", "float holding two captions of its own (two figures side by side) "
     "read as a float for each, as LaTeX numbers them"),
    ("subfigures", "\\subfigure or \\subfloat read as a subfigure environment, so its "
     "label and caption are kept"),
    ("wrapped_floats", "wrapfigure or wraptable read as a figure or a table, so its "
     "caption is kept"),
    ("captionof", "\\captionof read as the caption of a figure or a table around what "
     "it captions, so it's kept"),
    ("table_floats", "table float holding no table, two, or subtables read as a figure "
     "numbered as a table, so its caption is kept, once, and each subtable's"),
    ("named_refs", "\\autoref or cleveref's reference read with the name LaTeX prints "
     "before its number (Figure 1.2, figs. 1.1 to 1.3)"),
    ("bibliography", "bibliography entry written out from BibTeX's .bbl, in the book's "
     "style, where the bibliography is"),
    ("bibliography_own", "bibliography entry the book writes itself (thebibliography) "
     "written out as LaTeX sets it"),
    ("citations", "citation written as the label LaTeX prints, linked to its entry"),
    ("full_citations", "biblatex full citation (\\fullcite, \\footfullcite) written out as "
     "its entry, from BibTeX's .bbl in plain's style, where the reader dropped it"),
    ("cite_macro_calls", "call of a macro of the book's own that cites written out, so its "
     "citation is among the book's for BibTeX"),
    ("label_keys", "label or reference with whitespace in its key written without"),
    ("counter_keys", "label or reference whose key LaTeX makes of its counters "
     "(\\arabic{chapter}) written as LaTeX makes it"),
    ("counter_values", "reference or counter given the value LaTeX gives it"),
    ("equation_numbers", "display formula numbered as LaTeX numbers it, its labels "
     "anchors a reference finds"),
    ("headings_hoisted", "heading set inside a box or another environment taken out "
     "to the page's level, where its title and sections are found"),
    ("headings_raised", "page continuing a chapter, its headings below the top level, "
     "given its first heading as its H1 and title"))


def stop_alone(base, prep, master, place, env):
    """Where Pandoc stops reading a file the master reads, read alone after
    the copy's preamble, where it names the master's line, place, for the
    stop: (name, line) of the author's file, as stop_place maps the copy's
    to it, or None, where none stops alone. The files the master's line
    reads first, then the rest the document reads, in the order the master
    reaches them, but those its preamble reads, which hold its definitions."""
    import latexsource
    name, line = place
    lines = latexsource.read_text(P(base).source(name)).split("\n")
    named = [latexsource.resolve(base, m.group(2) or m.group(3), os.path.dirname(master))
             for m in latexsource.code_matches(latexsource.INPUT, lines[line - 1])] \
        if 0 < line <= len(lines) else []
    named = [n for n in named if n]
    text = latexsource.read_text(P(base).source(master))
    begin = latexsource.code_matches(latexsource.BEGIN_DOCUMENT, text)
    preamble = {piece for piece, _ in latexsource.preamble_pieces(
        base, master, text[:begin[0].start()])} if begin else set()
    candidates = named + [n for n in prep["files"]
                          if n != master and n not in named and n not in preamble]
    head = latexsource.split_master(latexsource.read_text(prep["master"]))[0] + "\n"
    probe = os.path.join(prep["copy"], "oer-stop-alone.tex")
    try:
        for candidate in candidates:
            copied = os.path.join(prep["copy"], candidate)
            if not os.path.isfile(copied):
                continue
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write(head + latexsource.read_text(copied) + "\n\\end{document}\n")
            done = run([*pandocrun.PANDOC, "-f", "latex", "-t", "json", os.path.basename(probe),
                        "-o", os.devnull, "--lua-filter=" + LATEX_FILTER], env=env,
                       cwd=prep["copy"], check=False, capture=True)
            if not done.returncode:
                continue
            m = latexsource.READER_ERROR.search(done.stderr)
            if not m:
                return None
            where, at = os.path.normpath(m.group(1)), int(m.group(2))
            if where == os.path.basename(probe):
                where, at = candidate, at - head.count("\n")
                if at < 1:
                    return None
            return latexsource.stop_place(base, prep["copy"],
                                          f'Error at "{where}" (line {at}, column 1)') \
                or (where, at)
    finally:
        if os.path.exists(probe):
            os.remove(probe)
    return None


# A LaTeX book's own packages and classes, which LaTeX finds from the
# folder it runs in whatever file loads them.
PACKAGE_EXTENSIONS = (".sty", ".cls", ".clo", ".def", ".cfg", ".fd", ".bbx", ".cbx", ".lbx")


def scan_latex_book(base, masters):
    """A LaTeX book's files read for the files they name before LaTeX or
    Pandoc's reader runs (texreads): each master and every file it reaches,
    from the master's own folder, as LaTeX finds a name from where it runs;
    the part's packages and classes; and the latex.macros file, which the
    copies are given. A name that leads outside what the part reads stops
    the run, naming the override; what the scan can't follow is warned
    of."""
    import latexsource
    project = P(base)
    readable = texreads.rule(project)
    found = texreads.Findings()
    packages = [f for f in texreads.tex_files(project.sources())
                if os.path.splitext(f)[1].lower() in PACKAGE_EXTENSIONS]
    seen = set()

    def scan(names, starts):
        for name in names:
            if (name, starts[0]) in seen or not os.path.isfile(project.source(name)):
                continue
            seen.add((name, starts[0]))
            found.extend(texreads.scan_file(project.source(name), f"src/{PART}/{name}",
                                            starts, readable))
    refused = None
    for master in masters:
        starts = [project.source(os.path.dirname(master))]
        scan([master] + packages, starts)
        try:
            files, _ = latexsource.reached(base, master)
        except projectpaths.Refused as exc:
            # A file the master reaches names one outside, which the
            # reader's resolver met first: the part's files are scanned
            # for it, to name its line, and the resolver's stop stands
            # where the scan finds nothing.
            refused = refused or exc
            files = texreads.tex_files(project.sources())
        scan([f for f in files if f != master], starts)
    macros = project.named(LATEX_MACROS, setting="latex.macros") if LATEX_MACROS else ""
    if macros and os.path.isfile(macros):
        found.extend(texreads.scan_file(
            macros, LATEX_MACROS, [project.source(os.path.dirname(masters[0]))], readable))
    try:
        texreads.report(found, say, PART, "Nothing was converted.")
    except SystemExit as exc:
        die(str(exc))
    if refused is not None:
        raise refused


def read_latex_to_json(base, masters, env, work, titles=None):
    """A LaTeX book, read whole through each of its masters by Pandoc,
    from a copy put right where Pandoc's reader can't take it
    (lib/latexsource.py), and cut into a page per \\include-d file; a
    master that \\include-s nothing is one page. titles: {page: title}, the
    ones project.yaml's contents give, for a page with no heading of its
    own. Returns (stems, order, header, parts): the pages, the book's order
    as contents entries, what the first preamble to say so says about the
    book, and [(master, its pages)], each master's in latex.main's order."""
    import latexsource
    if isinstance(masters, str):
        masters = [masters]
    scan_latex_book(base, masters)
    stems, order, header, parts, preps, counts = [], [], {}, [], [], {}
    untitled = []
    for index, master in enumerate(masters):
        _, missing = latexsource.reached(base, master)
        if missing:
            makefiles = sorted({os.path.relpath(os.path.join(d, "Makefile"), P(base).sources())
                                for d in [P(base).sources()] + [P(base).source(os.path.dirname(m))
                                                   for m in missing]
                                if os.path.isfile(os.path.join(d, "Makefile"))})
            die(f"{master} reaches {len(missing)} file(s) that aren't here: "
                + ", ".join(missing[:8]) + (", ..." if len(missing) > 8 else "")
                + ". A book's own build often makes files like these (figures "
                "drawn by another program, say), and it has to run before the "
                "book is converted, since what it makes is what the conversion "
                "reads." + (f" A Makefile is here, {makefiles[0]}: run make "
                            "there." if len(makefiles) == 1 else
                            " Makefiles are here, " + ", ".join(makefiles)
                            + ": run make in the one that makes them."
                            if makefiles else
                            " Run the book's build as its README says.")
                + " Nothing was converted.")
        prep = latexsource.prepare(base, os.path.join(work, f"latex-{index}")
                                   if len(masters) > 1 else work, master, say, LATEX_MACROS)
        preps.append(prep)
        LATEX_COLORS.extend(c for c in prep["colors"] if c not in LATEX_COLORS)
        if not LATEX_BOOK:
            LATEX_BOOK.append(master)
            LATEX_LAYOUT.update(prep["layout"])
        for key, n in prep["counts"].items():
            counts[key] = counts.get(key, 0) + n
        out = os.path.join(work, f"latex-book-{index}.json")
        done = run([*pandocrun.PANDOC, "-f", "latex", "-t", "json",
                    projectpaths.argument(os.path.relpath(prep["master"], prep["copy"])),
                    "-o", out,
                    "--lua-filter=" + LATEX_FILTER], env=env, cwd=prep["copy"], check=False,
                   capture=True)
        # What Pandoc says, as it says it: its warnings, and where it stops.
        sys.stdout.write(projectpaths.passed_on(done.stdout))
        sys.stderr.write(projectpaths.pandoc_said(done.stderr, done.args))
        if done.returncode:
            # A brace the book never closes reads to the end of the book:
            # Pandoc says only "unexpected end of input".
            braces = latexsource.brace_problems(base, prep["files"])
            # The line Pandoc names is the copy's, which the reading may
            # have moved: in a master, its definition of \centerline.
            place = latexsource.stop_place(base, prep["copy"], done.stderr)
            # Pandoc names the master's line for some stops in the first
            # paragraphs of a file the master reads: each read alone says.
            alone = stop_alone(base, prep, master, place, env) \
                if place and latexsource.reads_files(base, *place) else None
            die(f"pandoc failed with exit code {done.returncode}, reading {master}."
                + (f" Its error is at line {place[1]} of {place[0]} (line "
                   f"{latexsource.READER_ERROR.search(done.stderr).group(2)} of the copy "
                   "Pandoc read)." if place else "")
                + (f" Pandoc names that line for a stop in the first paragraphs of a file "
                   f"the master \\include-s or \\input-s, and read alone, {alone[0]} stops "
                   f"at its line {alone[1]}." if alone else
                   " Pandoc names that line for a stop in the first paragraphs of a file "
                   "the master \\include-s or \\input-s too, so it may be in one of them."
                   if place and latexsource.reads_files(base, *place) else "")
                + (" A brace isn't matched in the book's files, which Pandoc reads "
                   "to the end of the book: " + "; ".join(braces[:5])
                   + ". LaTeX can't build it as it is either, if it's in the preamble "
                   "(\"Loading a class or package in a group\"). Match it in the "
                   "book's file, and run again." if braces else "")
                + (" " + passages_left(prep["counts"]["passages_left"])
                   + " It may be where Pandoc stopped." if prep["counts"].get("passages_left")
                   else "")
                + " Nothing was converted.")
        # From Pandoc 3.15, the reader closes a group the book never closes
        # and reads on, so a book whose brace isn't matched is read; LaTeX
        # still can't build it, if the brace is in the preamble.
        braces = latexsource.brace_problems(base, prep["files"]) \
            if latexsource.braces_left(base, prep["files"]) else []
        if braces:
            say(f"WARNING: a brace isn't matched in the book's files: {'; '.join(braces[:5])}. "
                "Pandoc read the book around it, but LaTeX can't build the book as it is if "
                "it's in the preamble (\"Loading a class or package in a group\"). Match it "
                "in the book's file.")
        # A book's citations Pandoc's citeproc makes: one under biblatex, or
        # with no BibTeX here to make its bibliography as it does.
        citations = prep["citations"] or {}
        if citations.get("citeproc"):
            with open(out, encoding="utf-8") as fh:
                cites = '"t":"Cite"' in fh.read().replace(" ", "")
            if cites and latexsource.cite_with_citeproc(out, citations, env, prep["copy"]):
                counts["citeproc"] = counts.get("citeproc", 0) + 1
                if citations.get("said"):
                    say(citations["said"])
        with open(out, encoding="utf-8") as fh:
            doc = json.load(fh)
        if citations.get("found") is not None:
            made = latexsource.resolve_citations(doc["blocks"], citations)
            if made:
                counts["citations"] = counts.get("citations", 0) + made
        keys, values = latexsource.resolve_counters(doc["blocks"], prep["counters"],
                                                     counts)
        counts["counter_keys"] = counts.get("counter_keys", 0) + keys
        counts["counter_values"] = counts.get("counter_values", 0) + values
        # xcolor's svgnames and x11names, when the book loads them, for a
        # mix that names one.
        sets = latexsource.xcolor_sets(prep["layout"].get("classoption", []))
        recolored = latexsource.color_spans(
            doc["blocks"], latexsource.color_values(prep["colors"], sets), sets)
        if recolored:
            counts["colors"] = counts.get("colors", 0) + recolored
        latexsource.bibliography_heading(doc["blocks"])
        keyed = latexsource.normalize_keys(doc["blocks"])
        if keyed:
            counts["label_keys"] = counts.get("label_keys", 0) + keyed
        meta = doc.get("meta", {})
        master_stem = safe_stem(os.path.splitext(os.path.basename(master))[0])
        # The levels the reader gives a part and a chapter: one the master
        # sets between its \include-s begins a page of its own.
        levels = prep["counters"]["levels"]
        part_levels = {level for level, name in levels.items() if name == "part"}
        chapter_level = next((level for level, name in levels.items()
                              if name == "chapter"), None)
        includes = []
        pages = latexsource.cut_pages(doc, prep["order"], master_stem,
                                      prep["front_role"],
                                      part_levels | {chapter_level}, includes)
        own, empty, held, group = [], [], [], None
        # Each page a file is, by its \include's place in the master, for
        # the copy to tag the file the hooks read as that page.
        LATEX_PAGE_FILES[master] = {}
        for (stem, role, blocks, master_own), include in zip(pages, includes):
            stem = safe_stem(stem)
            blocks, hoisted = latexsource.hoist_headings(
                blocks, set(prep["counters"]["theorems"]) | {"proof"})
            if hoisted:
                counts["headings_hoisted"] = counts.get("headings_hoisted", 0) + hoisted
            # An unnumbered heading with nothing in it and no label, which a
            # book sets to start a page (OpenIntro's copyright page opens
            # with \chapter*{}), and a file with nothing to read once it's
            # gone: one the master \include-s for its definitions
            # (OpenIntro's headers.tex), or for an index the pages don't have.
            blocks = [b for b in blocks if not (
                b.get("t") == "Header" and not b["c"][2] and "unnumbered" in b["c"][1][1]
                and re.fullmatch(r"section(-\d+)?", b["c"][1][0]))]
            if not blocks:
                if not master_own:
                    empty.append(stem)
                continue
            if stem in stems:
                first = next(m for m, s in parts if stem in s)
                die(f"{master} and {first} both have a page {stem}: each file is a "
                    "page, so the documents latex.main names can't share one. Name "
                    "only one of them, or documents that don't share chapters. "
                    "Nothing was converted.")
            # A part's page, which a \part the master sets begins, or a file
            # opening with one: the contents sample groups the pages after it
            # under it, until the next part or another part of the book.
            opens_part = blocks[0].get("t") == "Header" and blocks[0]["c"][0] in part_levels
            page_meta = {}
            if stem == master_stem:
                blocks, _ = latexsource.title_heading(blocks)
                if meta.get("title"):
                    page_meta["title"] = meta["title"]
            else:
                raised = latexsource.promote_headings(blocks)
                # A chapter's page in a book with parts opens a level down,
                # by design; one continuing a chapter is worth saying.
                if raised and not (chapter_level and raised == chapter_level - 1):
                    counts["headings_raised"] = counts.get("headings_raised", 0) + 1
            # A page with no one heading at its top to be its title, none at
            # all (OpenIntro's copyright page, whose \chapter*{} holds
            # nothing) or several (an article's sections, the calculus
            # notes' 22): titled as project.yaml's contents say, by the PDF
            # title a document gives hyperref (pdftitle), or by its file's
            # name written as words, where the HTML's had been the bare name.
            first = None if "title" in page_meta or latexsource.has_title_heading(blocks) \
                else latexsource.numbered_title(blocks)
            if first:
                # The one numbered heading, first at the top: the filter
                # takes it for the title, as it takes a page's only H1.
                page_meta["title-from"] = {"t": "MetaString", "c": first}
            elif "title" not in page_meta and not latexsource.has_title_heading(blocks):
                pdftitle = latexsource.pdf_title(prep["preamble"]) if stem == master_stem \
                    else None
                title = (titles or {}).get(stem) or pdftitle or stem_title(stem)
                page_meta["title"] = {"t": "MetaInlines", "c": latexsource.tag_inlines(title)}
                untitled.append((stem, title, "declared" if stem in (titles or {}) else
                                 "pdftitle" if pdftitle else "name",
                                 latexsource.has_heading(blocks)))
            with open(P(base).raw(stem), "w",
                      encoding="utf-8") as fh:
                json.dump({"pandoc-api-version": doc["pandoc-api-version"],
                           "meta": page_meta, "blocks": blocks}, fh)
            own.append(stem)
            PAGE_SOURCES[stem] = ("latex", master)
            if include is not None:
                LATEX_PAGE_FILES[master][include] = stem
            if master_own:
                held.append(stem)
            # A bibliography the run wrote out as a page of its own is one,
            # which the sample says, so adopted it's back matter.
            bibliography = bool(blocks) and blocks[0].get("t") == "Header" \
                and "bibliography" in blocks[0]["c"][1][1]
            entry = stem
            if role != "main" or bibliography:
                entry = {"page": stem}
                # A bibliography's type places it, in the back matter at the
                # top level, out of a part or the appendices it follows; a
                # \frontmatter or \backmatter before it still does.
                if role != "main" and not (bibliography and role == "appendix"):
                    entry["role"] = role
                if bibliography:
                    entry["type"] = "bibliography"
            if opens_part:
                group = {"title": latexsource.stringify(blocks[0]["c"][2])}
                if role != "main":
                    group["role"] = role
                group["items"] = [stem]
                group_role = role
                order.append(group)
            elif group is not None and role == group_role and not bibliography:
                group["items"].append(stem)
            else:
                group = None
                order.append(entry)
        stems += own
        parts.append((master, own))
        if meta.get("title") and "title" not in header:
            header["title"] = latexsource.stringify(meta["title"]["c"])
        authors = meta.get("author")
        if authors and "authors" not in header:
            items = authors["c"] if authors.get("t") == "MetaList" else [authors]
            header["authors"] = [name for a in items
                                 for name in latexsource.author_names(a.get("c", []))]
        language = latexsource.preamble_language(prep["preamble"])
        LATEX_LANGUAGES[master] = language
        unloaded, where = latexsource.babel_main_unloaded(latexsource.preamble_pieces(
            base, master, prep["preamble"]), with_file=True)
        if unloaded:
            say(f"WARNING: babel's main= in {where} names {unloaded}, which babel takes "
                "whole, its modifier with it, for a language it hasn't: it loads none for it, "
                "saying nothing, and sets the last it loaded as its main language. Leave out "
                f"main= and give {unloaded} last among babel's options, which babel takes for "
                "its main one, its modifier taken off.")
        if language and "language" not in header:
            header["language"] = language
        if len(masters) == 1:
            if not prep["order"]:
                say(f"{master} is the book, one page: it \\include-s no chapters.")
            else:
                say(f"{master} is the book: {len(own)} page(s), one for each file "
                    "it \\include-s"
                    + ("" if not held else ", and one for what it holds itself"
                       if len(held) == 1 else
                       f", and {len(held)} for what it holds itself, each part or "
                       "chapter it sets between them a page of its own")
                    + (f"; {len(empty)} file(s) it \\include-s have nothing to read, "
                       "definitions or an index, and aren't pages: " + ", ".join(empty)
                       if empty else "") + ".")
    if len(masters) > 1:
        whole = sum(1 for (_, own), prep in zip(parts, preps) if not prep["order"])
        say(f"{len(masters)} LaTeX documents are the book, in the order latex.main "
            f"gives: {len(stems)} page(s)"
            + (", one for each document" if whole == len(masters) else
               f", {whole} document(s) a page each and the others a page for each "
               "file they \\include")
            + ".")
    for headed, what in ((False, "no heading of their own"),
                         (True, "no one heading at their top level to be their title, "
                                "but several")):
        guessed = [(s, t) for s, t, source, h in untitled if source == "name" and h == headed]
        if guessed:
            say(f"{len(guessed)} page(s) have {what}, so each is titled by its file's name, "
                "as words: " + ", ".join(f"{s} as \"{t}\"" for s, t in guessed[:5])
                + (", ..." if len(guessed) > 5 else "")
                + ". A heading or a \\title in the LaTeX, or a title for the page in "
                "project.yaml's contents, says it better.")
    for source, how in (("pdftitle", "by the PDF title the document gives hyperref "
                                     "(pdftitle)"),
                        ("declared", "as project.yaml's contents say")):
        titled = [(s, t) for s, t, found, _ in untitled if found == source]
        if titled:
            say(f"{len(titled)} page(s) have no one heading to be their title, so each is "
                f"titled {how}: " + ", ".join(f"{s} as \"{t}\"" for s, t in titled[:5])
                + (", ..." if len(titled) > 5 else "") + ".")
    if counts.get("drawings"):
        made = counts.get("drawings_made", 0)
        kept = counts.get("drawings_pdf", 0)
        detail = ""
        if made:
            detail = (", each an SVG for the pages and the PDF LaTeX made of it, which a PDF "
                      "from the pages and the latex target include" if kept == made else
                      f", {kept} with the PDF LaTeX made of it, which a PDF from the pages and "
                      "the latex target include, the rest an SVG alone")
        say(f"{made} of {counts['drawings']} drawing(s) made images by LaTeX, in "
            f"{latexsource.RENDERED}/{detail}.")
    changed = [f"{counts[k]} {what}" for k, what in LATEX_READ_CHANGES if counts.get(k)]
    if counts.get("macros_file"):
        changed.append(f"the definitions in {LATEX_MACROS} read after the "
                       "preamble")
    if changed:
        say("Read from a copy of the LaTeX: " + "; ".join(changed) + ".")
    dropped = [d for prep in preps for d in prep["dropped"]]
    if dropped:
        say(f"WARNING: {len(dropped)} list(s) or other environment(s) in an inline command's "
            "words read without the command's formatting, which the pages can't give a block, "
            "the words before and after it keeping it: "
            + "; ".join(f"\\{command} in {name}, line {line}"
                        + (f" (\"{words}\")" if words else "")
                        for name, line, command, words in dropped[:8])
            + ("; ..." if len(dropped) > 8 else "") + ".")
    if counts.get("graphics_unembedded"):
        say(f"WARNING: {counts['graphics_unembedded']} PDF image(s) draw text with fonts "
            "they don't embed, which PDF/UA requires, and couldn't be written with them "
            "embedded, so a PDF from the pages and the latex target hold them as they are, "
            f"in {latexsource.RENDERED}/.")
    if counts.get("header_other"):
        say(f"WARNING: {counts['header_other']} table header declaration(s) "
            "for tagging name rows or columns past the first, which the "
            "pipeline's declarations can't say; table-headers.csv can "
            "declare those tables.")
    if counts.get("ifthenelse_left"):
        say(f"WARNING: {counts['ifthenelse_left']} \\ifthenelse with a "
            "condition other than a boolean, which Pandoc drops, both "
            "branches with it.")
    if counts.get("passages_left"):
        say("WARNING: " + passages_left(counts["passages_left"]))
    if counts.get("macro_calls_left"):
        say("WARNING: " + macro_calls_left(counts["macro_calls_left"]))
    if counts.get("definitions_unread"):
        say("WARNING: " + definitions_unread(counts["definitions_unread"]))
    if counts.get("floats_left"):
        say("WARNING: " + floats_left(counts["floats_left"]))
    suggested, left, alt = latexsource.macro_sample(base, preps, LATEX_FILTER,
                                                    LATEX_MACROS, say)
    if suggested or left or alt:
        sample = os.path.relpath(P(base).report(latexsource.SAMPLE))
        say(f"Wrote {sample}: "
            + (f"{suggested + left} macro(s) whose formulas texmath can't make "
               f"MathML of, with a definition suggested for {suggested} and {left} "
               "for a person to define" if suggested or left else "")
            + ("; " if (suggested or left) and alt else "")
            + (f"{len(alt)} of the book's macros for an image ("
               + ", ".join("\\" + n for n in alt) + ") with an argument they don't "
               "use, which most calls give a phrase in, as alt text might be, and the "
               "definition that would pass it on" if alt else "")
            + f". Check it, then save it as {latexsource.saved_as(base, LATEX_MACROS)}.")
    return stems, order, header, parts


def asciidoc_sources(base):
    """(sources, order, attributes): the AsciiDoc files this run converts,
    the order a master file gives them, and the master's imagesdir, which
    the files it includes would have inherited.

    A master is a file that include::s others. Read through it, Pandoc's
    reader (3.11) loses each included chapter's title and ignores
    :leveloffset:, so the master isn't read. Each file it includes is a
    source in its own right, whose title is its = line, and the order
    it includes them in is the book's order."""
    sources, order, masters, imagesdir = [], [], [], ""
    header = {}
    for path in sorted(glob.glob(P(base).source("*.adoc"))
                       + glob.glob(P(base).source("*.asciidoc"))):
        name = os.path.basename(path)
        if is_variant(name):
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        included = [n for n in INCLUDE.findall(text)
                    if os.path.isfile(P(base).source(n)) and "/" not in n]
        if included:
            masters.append(name)
            m = re.search(r"^:imagesdir:\s*(\S+)\s*$", text, re.M)
            imagesdir = imagesdir or (m.group(1) if m else "")
            header = header or asciidoc_header(text)
            order += [n for n in included if n not in order]
        else:
            sources.append(name)
    for name in masters:
        say(f"{name} includes other files, so it is the book's order and "
            "not a page: each file it includes is read on its own.")
    return sources, order, imagesdir, header


def without_address(part):
    """part without the <address> it ends with and the space around it, as
    re.sub(r"\\s*<[^>]*>\\s*$", "", part) gave, found from its end: that
    pattern tried each place in a long run of space or of "<"."""
    text = part.rstrip()
    if not text.endswith(">"):
        return part
    opened = text.find("<", text.rfind(">", 0, len(text) - 1) + 1)
    return text[:opened].rstrip() if opened >= 0 else part


def asciidoc_header(text):
    """What a master file's header says about the book: its = title, the
    author line beneath it (names separated by ";", an email in angle
    brackets after each), and :lang:. None of it reaches the book any
    other way, since the master isn't read as a page."""
    found = {}
    lines = text.replace("\r\n", "\n").split("\n")
    for index, line in enumerate(lines):
        if line.startswith("= ") and "title" not in found:
            found["title"] = line[2:].strip()
            after = lines[index + 1].strip() if index + 1 < len(lines) else ""
            if after and not after.startswith((":", "//", "=")):
                names = [without_address(part).strip() for part in after.split(";")]
                found["authors"] = [n for n in names if n]
            break
    m = re.search(r"^:lang:\s*(\S+)\s*$", text, re.M)
    if m:
        found["language"] = m.group(1)
    return found


ADOC_INCLUDE = re.compile(r"^include::([^\[\n]+)\[", re.M)


def check_adoc_includes(base, paths):
    """Pandoc's AsciiDoc reader opens each file an include:: names as it
    reads, from the including file's folder, wherever the name leads; so
    each is checked first, and the files those include, against what the
    part may read (projectpaths' unreadable). A name built from an
    attribute ({chapters}/one.adoc) can't be checked before the reader
    makes it, and stops the run too, the name to be written out."""
    project = P(base)
    if not hasattr(project, "unreadable"):
        return
    problems, seen, queue = [], set(), [os.path.abspath(p) for p in paths]
    while queue:
        path = queue.pop()
        if path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        for target in ADOC_INCLUDE.findall(text):
            target = target.strip()
            if re.match(r"^[a-zA-Z][\w+.-]*://", target):
                continue                # the reader leaves a URL alone
            name = os.path.relpath(path, os.path.abspath(project.sources()))
            if "{" in target:
                problems.append(f"{name} includes {target}, a name made from an attribute, "
                                "which can't be checked before it's read; write the name "
                                "out")
                continue
            included = os.path.join(os.path.dirname(path), target)
            why = project.unreadable(included)
            if why:
                problems.append(f"{name} includes {target}, {why}")
            else:
                queue.append(os.path.abspath(included))
    if problems:
        for line in problems:
            say(f"ERROR: {line}.")
        die(f"Stopping: {len(problems)} include:: line(s) name what the part doesn't read, "
            f"its own sources (src/{PART}/). Copy each file there and include it from there. "
            "Nothing was converted.")


def read_asciidoc_to_json(base, docs, env, imagesdir=""):
    """An AsciiDoc source, read into the same intermediate a .docx gets.
    asciidoc-source.lua applies imagesdir, moves the sections below the
    title, and drops Asciidoctor's own settings from the metadata."""
    stems = []
    env = dict(env, ASCIIDOC_IMAGESDIR=imagesdir)
    check_adoc_includes(base, [P(base).source(name) for name in docs])
    for name in docs:
        stem = safe_stem(os.path.splitext(name)[0])
        fixed = adoc_root_index_text(P(base).source(name))
        if fixed is None:
            run([*pandocrun.PANDOC, "-f", "asciidoc", "-t", "json",
                 P(base).source_arg(name),
                 "-o", stem + ".json", "--lua-filter=" + MARKDOWN_HTML_FILTER,
                 "--lua-filter=" + ASCIIDOC_FILTER,
                 "--lua-filter=" + MEDIA_FILTER], env=env, cwd=P(base).run_dir())
        else:
            # The text given on stdin, read from the file's own directory,
            # where its includes are found as they would be from the file.
            folder = P(base).source(os.path.dirname(name))
            done = pandocrun.captured(
                [*pandocrun.PANDOC, "-f", "asciidoc", "-t", "json",
                 "-o", P(base).raw(stem),
                 "--lua-filter=" + MARKDOWN_HTML_FILTER,
                 "--lua-filter=" + ASCIIDOC_FILTER,
                 "--lua-filter=" + MEDIA_FILTER], fixed, env=env, cwd=folder)
            sys.stderr.write(projectpaths.pandoc_said(done.stderr, done.args))
            if done.returncode:
                die(f"pandoc couldn't read {name}.")
            stop_if_deep(P(base).raw(stem), name)
        portable_media_paths(P(base).raw(stem), base, name)
        stems.append(stem)
        PAGE_SOURCES[stem] = ("asciidoc", name)
    return stems


def fill_namerefs(base, stems):
    """Each \\nameref in a LaTeX book's pages, which the copy Pandoc reads
    wrote as a link to the label with latexsource.NAMEREF_MARK for its
    text (Pandoc's reader drops \\nameref, and the text with it: OpenIntro
    Statistics's data appendix titles its sections \\section{\\nameref{...}},
    nine headings with nothing in them), given what LaTeX prints, on
    whichever page the label is: a figure's or a table's caption for its
    label, a heading's title for one in or after it, and otherwise the
    title of the section the label is in. Returns the number filled."""
    import latexsource
    docs, titles = {}, {}

    def caption(c):
        """A caption's inlines: its short form, or its first paragraph."""
        short, long = c
        if short:
            return short
        return next((b["c"] for b in long if b.get("t") in ("Plain", "Para")), [])

    def collect(node, current):
        """The title in force after node, each id's recorded on the way."""
        if isinstance(node, dict):
            kind, c = node.get("t"), node.get("c")
            if kind == "Header":
                current = c[2]
                for ident in [c[1][0]] + [s["c"][0][0] for s in c[2]
                                          if s.get("t") == "Span" and s["c"][0][0]]:
                    if ident:
                        titles.setdefault(ident, current)
                return current
            if kind in ("Figure", "Table") and c[0][0]:
                titles.setdefault(c[0][0], caption(c[1]) or current)
            elif kind in ("Div", "Span", "CodeBlock", "Code", "Link", "Image") \
                    and c and c[0][0]:
                titles.setdefault(c[0][0], current)
            for value in node.values():
                current = collect(value, current)
            return current
        if isinstance(node, list):
            for value in node:
                current = collect(value, current)
        return current
    for stem in stems:
        with open(P(base).raw(stem), encoding="utf-8") as fh:
            docs[stem] = json.load(fh)
        collect(docs[stem]["blocks"], [])

    def plain(inlines):
        """A title's inlines as a link's text: no link in a link, no note,
        and no id, which the title keeps: a label's empty span is left out,
        and another span keeps its text."""
        out = []
        for i in inlines:
            kind = i.get("t")
            if kind == "Note":
                continue
            if kind == "Link":
                out.extend(plain(i["c"][1]))
            elif kind == "Span":
                if i["c"][1]:
                    out.append({"t": "Span", "c": [["", i["c"][0][1], i["c"][0][2]],
                                                   plain(i["c"][1])]})
            else:
                out.append(i)
        return out
    filled, unknown = 0, []

    def title_of(label, seen):
        """The label's title as a link's text, any \\nameref in it filled
        first (a heading that is itself \\section{\\nameref{...}}), or None."""
        if label in seen or not titles.get(label):
            return None
        title = json.loads(json.dumps(titles[label]))
        fill(title, seen | {label}, count=False)
        return plain(title) or None

    def fill(node, seen=frozenset(), count=True):
        nonlocal filled
        if isinstance(node, dict):
            if node.get("t") == "Link" and node["c"][1] == [
                    {"t": "Str", "c": latexsource.NAMEREF_MARK}]:
                label = node["c"][2][0][1:]
                title = title_of(label, seen)
                if title:
                    node["c"][1] = title
                    filled += count
                else:
                    node["c"][1] = [{"t": "Str", "c": label}]
                    if count:
                        unknown.append(label)
                return
            for value in node.values():
                fill(value, seen, count)
        elif isinstance(node, list):
            for value in node:
                fill(value, seen, count)
    for stem, doc in docs.items():
        before = filled + len(unknown)
        fill(doc["blocks"])
        if filled + len(unknown) != before:
            with open(P(base).raw(stem), "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
    if filled:
        say(f"{filled} \\nameref given the title of the section, or the caption, its "
            "label is in.")
    if unknown:
        say(f"WARNING: {len(unknown)} \\nameref name a label in no section of the book, "
            "and show the label: " + ", ".join(sorted(set(unknown))[:8]) + ".")
    return filled


# A cross-reference to another file as Pandoc's AsciiDoc reader leaves it,
# the file's name in the fragment: two.adoc, two.adoc#_a_section, or
# two#_a_section. No name with a colon, so that no fragment becomes an
# address with a scheme.
OTHER_FILE = re.compile(r"([^/#?:][^#?:]*?)(\.(?:adoc|asciidoc|md))?(#.*)?", re.S)


def resolve_asciidoc_xrefs(base, stems, kind="AsciiDoc"):
    """Cross-references between the chapters of an AsciiDoc book, which
    were one document when Asciidoctor built it and are pages here.

    <<Unix File Permissions>> names a section by its title; Asciidoctor
    resolves that to the section's id, and Pandoc's reader (3.11) leaves
    the title as the fragment. <<crypto_review>> names an id that may
    now be in another chapter. Each such link goes to the heading or the
    id, on whichever page holds it, when exactly one does.

    xref:two.adoc[the next chapter] names a file, and xref:two.adoc#_later[]
    or <<two#_later>> a place in it, which Asciidoctor makes a link to
    two.html; the reader (3.14 and 3.15 alike) takes the whole for a place
    on the same page. Each goes to the file's page, or, where the file is
    no page of the book, to the file, which the run then looks for as any
    other a page names. One with no words of its own, which the reader
    gives the file's name, gets the page's title. Returns the number
    resolved."""
    docs, ids, titles, title_of = {}, {}, {}, {}

    def text(inlines):
        return " ".join("".join(i.get("c", " ") if i["t"] == "Str" else " "
                                for i in inlines).split())

    def collect(node, stem):
        if isinstance(node, dict):
            kind, c = node.get("t"), node.get("c")
            if kind == "Header":
                ids.setdefault(c[1][0], set()).add(stem)
                titles.setdefault(text(c[2]), set()).add((stem, c[1][0]))
            elif kind in ("Div", "Span", "Figure", "Table", "CodeBlock",
                          "Code", "Link", "Image") and c and c[0][0]:
                ids.setdefault(c[0][0], set()).add(stem)
            for value in node.values():
                collect(value, stem)
        elif isinstance(node, list):
            for value in node:
                collect(value, stem)
    for stem in stems:
        with open(P(base).raw(stem), encoding="utf-8") as fh:
            docs[stem] = json.load(fh)
        collect(docs[stem]["blocks"], stem)
        # <<Malware>> names a chapter, whose title is its = line: metadata.
        title = docs[stem].get("meta", {}).get("title")
        if title and title.get("t") == "MetaInlines":
            titles.setdefault(text(title["c"]), set()).add((stem, ""))
            if not re.search('"(Link|Note)"', json.dumps(title["c"])):
                title_of[stem] = title["c"]
    resolved = 0

    def another_file(link, fragment):
        """Whether fragment names another file, and link then goes to it."""
        named = kind == "AsciiDoc" and OTHER_FILE.fullmatch(fragment)
        if not named:
            return False
        name, extension, anchor = named.groups()
        page = safe_stem(unquote(name)) if "/" not in name else None
        if page not in docs and not extension or not (extension or anchor):
            return False
        anchor = anchor if anchor and anchor != "#" else ""
        link["c"][2][0] = (page + ".html" if page in docs else name + extension) + anchor
        if page in title_of and text(link["c"][1]) == fragment:
            link["c"][1] = title_of[page]
        return True

    def fix(node, stem):
        nonlocal resolved
        if isinstance(node, dict):
            if node.get("t") == "Link":
                target = node["c"][2]
                if target[0].startswith("#"):
                    fragment = target[0][1:]
                    if stem not in ids.get(fragment, ()):
                        where = None
                        if len(titles.get(fragment, ())) == 1:
                            where = next(iter(titles[fragment]))
                        elif len(ids.get(fragment, ())) == 1:
                            where = (next(iter(ids[fragment])), fragment)
                        if where:
                            page, anchor = where
                            target[0] = ("" if page == stem
                                         else page + ".html") + (
                                "#" + anchor if anchor else "")
                            resolved += 1
                        elif another_file(node, fragment):
                            resolved += 1
            for value in node.values():
                fix(value, stem)
        elif isinstance(node, list):
            for value in node:
                fix(value, stem)
    for stem, doc in docs.items():
        before = resolved
        fix(doc["blocks"], stem)
        if resolved != before:
            with open(P(base).raw(stem), "w",
                      encoding="utf-8") as fh:
                json.dump(doc, fh)
    if resolved:
        say(f"{resolved} {kind} cross-reference(s) resolved to the "
            "section, id, or page they name.")
    return resolved


def master_hint(order, header=None, kind="AsciiDoc", documents=False,
                contents_declared=False):
    """What a master file says about the book -- its title, authors, and
    language, and as contents the order it includes its chapters in -- for
    project-sample.yaml, which the packager writes (or this run, when
    there's no packager), and for naming an EPUB or a PDF that nothing
    else names. Not applied as contents: the project is the author's, and
    a run with none declared goes on with the guess until it declares
    them. documents: the order is latex.main's, a book of LaTeX documents
    each built on its own, not one master's."""
    hint = dict(header or {})
    if documents:
        # The first document's \title, which isn't the book's.
        hint.pop("title", None)
    hint["source"] = ("the LaTeX documents latex.main names" if documents
                      else f"the master {kind} file")
    if not contents_declared:
        # An AsciiDoc master's order is its files', a LaTeX one's its
        # pages' names already, which may hold a dot (week1.5).
        hint["contents"] = [n if isinstance(n, dict) else
                            safe_stem(n if kind == "LaTeX" else os.path.splitext(n)[0])
                            for n in order]
    return hint


def source_documents(base):
    """The .docx files this run converts, with the ones to skip named.

    Word writes an owner file beside any document it has open: the same
    name prefixed with "~$", the same extension, and not a zip at all.
    Pandoc fails on it and takes the whole run down with it. An empty
    file on a cloud-synced drive is usually a placeholder that has not
    been downloaded yet. A .docx is a zip, so it starts with "PK"; an old
    .doc renamed to .docx does not, and neither does a placeholder.
    """
    found = []
    for path in sorted(glob.glob(P(base).source("*.docx"))):
        name = os.path.basename(path)
        if is_variant(name):
            continue                    # read for its target, below
        if name.startswith("~$"):
            say(f"Skipping {name}: Word lock file, not a document.")
            say("  Close the document in Word, or delete the file.")
            continue
        if os.path.getsize(path) == 0:
            say(f"Skipping {name}: empty file.")
            say("  On a cloud-synced drive this is usually a placeholder "
                "that has")
            say("  not been downloaded yet.")
            continue
        with open(path, "rb") as fh:
            if fh.read(2) != b"PK":
                say(f"Skipping {name}: not a .docx (no zip signature).")
                say("  An older .doc renamed to .docx looks like this. Open "
                    "it in Word")
                say("  and use Save As to convert it.")
                continue
        found.append(name)
    return found


def portable_media_paths(path, base, name):
    """A Markdown source written on Windows may name an image
    assets\\figure.png. Windows resolves that, and so does a browser;
    nothing else does, an EPUB least of all. When the same path with
    forward slashes is a file here, the intermediate takes that path and
    the run says so; the source stays the author's to fix. A backslash
    before punctuation is a Markdown escape and never reaches the path
    (assets\\_fig.png reads as assets_fig.png), so a reference that
    resolves once a separator follows a directory's name is the same
    mistake and is treated the same way.

    A name that differs from its file only in case (assets/cs168-tcp.png,
    the file CS168-TCP.png) is found the same way: macOS and Windows find
    it, where the source was likely written, and so does TeX Live on Linux
    (kpathsea's casefolding search), so a PDF built from the source has the
    image, but Pandoc looks a name up as written. Anything else is left
    for the media gate.

    A link to a local file that isn't a page (linked_file), which a target
    copies beside its pages as it does an image, is found the same way,
    its fragment or query kept: one that names no file as written was
    copied by no target, and its page linked to nothing.

    And a picture of one kind under another kind's name (a PNG named
    .jpg, filekinds), which a page or an EPUB declares by its name: copied
    into the part's work folder under its own kind's extension, where a
    target finds it before the source, and named so.

    Each is a naming slip: with media.fix_names the intermediate takes
    the name that works and the run warns; without, it's kept in
    NAME_SLIPS, and the run stops once every source is read
    (stop_on_slips)."""
    from names import case_match
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    fixed = []

    def found(ref):
        """ref as it names a file here: (path, how) or None."""
        if os.path.isfile(P(base).referenced(unquote(ref))):
            return None
        if "%" not in ref and not os.path.isabs(ref):
            for folder in P(base).reference_folders():
                cased = case_match(folder, ref)
                if cased:
                    return cased.replace(os.sep, "/"), "case"
        return None

    def candidate(ref):
        if os.path.isfile(P(base).referenced(unquote(ref))):
            return None
        swapped = ref.replace("\\", "/").replace("%5C", "/") \
                     .replace("%5c", "/")
        if swapped != ref and os.path.isfile(
                P(base).referenced(unquote(swapped))):
            return swapped, "windows"
        for entry in sorted({e for folder in P(base).reference_folders()
                             for e in os.listdir(folder)}):
            rest = ref[len(entry):]
            if ref.startswith(entry) and rest \
                    and os.path.isdir(P(base).referenced(entry)) \
                    and os.path.isfile(P(base).referenced(entry,
                                                    unquote(rest))):
                return entry + "/" + rest, "windows"
        cased = found(swapped)
        if cased:
            return cased[0], "windows" if swapped != ref else "case"
        return None

    def kind(ref):
        """ref, or the name candidate() gives it, as a picture of another
        kind: (the copy's name, "kind", what it is), the copy made under
        media.fix_names; or None."""
        named = unquote(ref)
        # A name the part may not read is check_reads' to stop on: it isn't
        # opened here, and nothing is written for it.
        if os.path.isabs(named) or named.startswith(("\\", "~")) \
                or re.match(r"^[a-zA-Z]:", named):
            return None
        path = P(base).referenced(named)
        if P(base).unreadable(path) or not os.path.isfile(path):
            return None
        found = filekinds.mismatch(path)
        if not found or not filekinds.picture_slip(found[0], found[1]):
            return None
        renamed = os.path.splitext(named)[0] + filekinds.EXTENSION_OF[found[0]]
        if FIX_NAMES:
            work = os.path.realpath(P(base).run_dir())
            copy = os.path.join(work, renamed)
            if not os.path.realpath(os.path.dirname(copy)).startswith(work + os.sep) \
                    and os.path.realpath(os.path.dirname(copy)) != work:
                NAME_SLIPS.append(
                    f"src/{PART}/{name} names {ref}, "
                    f"{filekinds.WORDS.get(found[0], found[0])} under another kind's name, "
                    "which media.fix_names can't copy under its own, the name climbing out "
                    "of the part's folder: name it from the part's folder")
                return None
            if not (os.path.exists(copy) and os.path.samefile(copy, path)):
                os.makedirs(os.path.dirname(copy), exist_ok=True)
                if os.path.lexists(copy):
                    os.remove(copy)
                shutil.copyfile(path, copy)
        return renamed.replace(os.sep, "/"), "kind", filekinds.WORDS.get(found[0], found[0])

    def better_name(ref):
        better = candidate(ref)
        sort = kind(better[0] if better else ref)
        if better and sort:
            return sort[0], better[1] + "+kind", sort[2]
        return sort or (better + (None,) if better else None)

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Image":
                ref = node["c"][2][0]
                better = None if ref.lower().startswith(EXTERNAL_REF) \
                    else better_name(ref)
                if better:
                    fixed.append(("image", ref, better[0], better[0], better[1], better[2]))
                    if FIX_NAMES:
                        node["c"][2][0] = better[0]
            elif node.get("t") == "Link":
                ref = node["c"][2][0]
                parts = linked_file(ref)
                better = better_name(parts[0]) if parts else None
                if better:
                    fixed.append(("link", ref, better[0] + parts[1], better[0], better[1],
                                  better[2]))
                    if FIX_NAMES:
                        node["c"][2][0] = better[0] + parts[1]
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(doc["blocks"])
    if not fixed:
        return []
    lines = []
    for sort, ref, better, file, how, what in fixed:
        names = f"names an image {ref}" if sort == "image" else f"links to {ref}"
        said = []
        if how.startswith("case"):
            missed = "Pandoc doesn't" if sort == "image" \
                else "a server that tells case apart doesn't"
            said.append(f"and the file is {file}, a name in another case, which macOS and "
                        f"Windows find and {missed}")
        elif how.startswith("windows"):
            said.append("a path only Windows resolves")
        if how.endswith("kind"):
            said.append(f"{what} under another kind's name, which a page or an EPUB "
                        "declares by its name")
        lines.append((f"src/{PART}/{name} {names}, " + "; and ".join(said), better))
    if not FIX_NAMES:
        NAME_SLIPS.extend(line for line, _ in lines)
        return []
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    for line, better in lines:
        say(f"WARNING: {line}; read as {better} (media.fix_names). Changing it in the "
            "source is the fix.")
    return [(ref, better) for _, ref, better, _, _, _ in fixed]


def stop_on_slips():
    """Stop, once every source is read, on the names that don't name their
    files as every reader would (portable_media_paths), unless
    media.fix_names reads each as its file."""
    if not NAME_SLIPS:
        return
    for line in dict.fromkeys(NAME_SLIPS):
        say(f"ERROR: {line}.")
    die(f"Stopping: {len(set(NAME_SLIPS))} name(s) in the sources don't name their files as "
        "every reader would. Name each file as it is in the source, or set media.fix_names: "
        f"true under defaults: in {CONFIG_NAME}, and the run reads each as its file and "
        "names its copies so, the sources as they are. Nothing was converted.")


def raw_figures(path, base, env):
    """Each picture a Markdown page writes as raw LaTeX in one of the forms
    lib/rawfigure.py reads (knitr's figure, an \\includegraphics alone or
    in center) read as the Markdown picture it stands for, in place, so
    that HTML and EPUB have it and no LaTeX of the book's reaches LaTeX: its
    picture named as a path from the part's folder, with the extension
    LaTeX would have found where it names none, its caption, identifier,
    size, and alt text kept. Pandoc reads the pictures as Markdown, as the
    import writes them into a page's source."""
    import rawfigure
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)

    def found(name):
        full = P(base).referenced(*name.split("/"))
        return not P(base).unreadable(full) and os.path.isfile(full)

    def made(figures):
        text = "\n\n".join(rawfigure.markdown(f, rawfigure.resolve(f.path, found))
                            for f in figures) + "\n"
        done = pandocrun.captured([*pandocrun.PANDOC, "-f", MARKDOWN_READER, "-t", "json",
                                   "--lua-filter=" + MARKDOWN_HTML_FILTER,
                                   "--lua-filter=" + MEDIA_FILTER], text, env=env,
                                  cwd=P(base).run_dir())
        if done.returncode:
            sys.stderr.write(projectpaths.pandoc_said(done.stderr, done.args))
            die("pandoc couldn't read the pictures written as raw LaTeX.")
        try:
            blocks = pandocrun.loads(done.stdout)["blocks"]
        except pandocrun.TooDeep:
            die(f"{projectpaths.shown(os.path.basename(path))}'s pictures written as raw LaTeX "
                f"nest more than {pandocrun.MAX_JSON_DEPTH} levels deep as Pandoc reads them. "
                "Nothing more was converted.")
        return blocks
    if rawfigure.replace(doc, made):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)


def alt_attributes(node):
    """Each picture with no description but an alt attribute, as Markdown
    writes one that isn't a figure (![](p.png){alt="..."}), given the
    attribute as its description, which is its alt text everywhere a run
    reads it: Pandoc's reader moves it so for a figure's picture and
    leaves it an attribute for any other. Returns how many."""
    count = 0
    if isinstance(node, dict):
        if node.get("t") == "Image" and isinstance(node.get("c"), list) \
                and len(node["c"]) == 3 and not node["c"][1]:
            attrs = node["c"][0][2]
            alt = next((v for k, v in attrs if k == "alt"), None)
            if alt is not None and alt.strip():
                words = alt.split()
                inlines = []
                for word in words:
                    if inlines:
                        inlines.append({"t": "Space"})
                    inlines.append({"t": "Str", "c": word})
                node["c"][1] = inlines
                node["c"][0][2] = [[k, v] for k, v in attrs if k != "alt"]
                count += 1
        for value in node.values():
            if isinstance(value, (dict, list)):
                count += alt_attributes(value)
    elif isinstance(node, list):
        for value in node:
            count += alt_attributes(value)
    return count


def settle_markdown(path, base, name, decks=False, report=True):
    """What reading a Markdown source needs after Pandoc: its images'
    paths as they name files here (portable_media_paths); a one-item YAML
    list where Pandoc wants a value (title:\\n- The Title), which Pandoc's
    writers lose, made the value; and, for a deck, its slide level recorded
    (decks.mark); a picture's alt attribute made its description
    (alt_attributes). What a deck says about itself is gathered in
    DECK_FINDINGS for the run to report once, unless report is off (a
    target's variant of a deck)."""
    import decks as decklib
    portable_media_paths(path, base, name)
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    meta = doc.setdefault("meta", {})
    changed = decklib.single_values(meta)
    if alt_attributes(doc.get("blocks")):
        changed.append("alt")
    if decks:
        level = decklib.mark(doc)
        untitled = decklib.untitled_slides(doc.get("blocks", []), level)
        if report and untitled:
            DECK_FINDINGS["untitled"].append((name, untitled))
        if report and decklib.language_key(meta):
            DECK_FINDINGS["language"].append(name)
        if report and not (meta.get("title") or {}).get("c"):
            DECK_FINDINGS["no_title"].append(name)
        hidden = decklib.hidden_slides(doc.get("blocks", []), level)[1]
        if report and hidden:
            DECK_FINDINGS["hidden"].append((name, hidden))
        without = decklib.notes_level(meta, doc.get("blocks", []), level)
        if report and without:
            DECK_FINDINGS["notes_level"].append((name, level, without))
        changed.append(decklib.LEVEL_KEY)
    if changed:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)


# What the decks a run reads say about themselves, reported once.
DECK_FINDINGS = {"untitled": [], "language": [], "no_title": [], "notes_level": [],
                 "hidden": []}


def report_decks():
    """The run's lines about its decks' own files: slides with no title,
    a language Pandoc doesn't read, a deck with no title."""
    found = DECK_FINDINGS
    if found["untitled"]:
        count = sum(n for _, n in found["untitled"])
        say(f"NOTE: {count} slide(s) in {len(found['untitled'])} deck(s) have no title ("
            + ", ".join(f"{name} {n}" for name, n in found["untitled"][:4])
            + (", ..." if len(found["untitled"]) > 4 else "")
            + "): a slide a horizontal rule begins, or what comes before the first "
            "slide's heading. A heading of the slide level gives one a title, which "
            "is what a screen reader moves between.")
    if found["language"]:
        say(f"NOTE: {len(found['language'])} deck(s) name their language language: ("
            + ", ".join(found["language"][:4])
            + (", ..." if len(found["language"]) > 4 else "")
            + "), which Pandoc doesn't read; its name is lang. The project's "
            "language is what the run writes either way.")
    if found["notes_level"]:
        say(f"WARNING: a heading in the speaker notes of {len(found['notes_level'])} "
            "deck(s) sets its slide level ("
            + ", ".join(f"{name} {level}, {without} without it"
                        for name, level, without in found["notes_level"][:4])
            + (", ..." if len(found["notes_level"]) > 4 else "")
            + "): Pandoc takes the shallowest heading that something follows, in the "
            "notes too, so the headings between are slides' contents. Bold text in "
            "the notes, or slide-level in the deck's YAML, keeps the deck's own.")
    if found["hidden"]:
        say(f"NOTE: {sum(n for _, n in found['hidden'])} slide(s) or section(s) in "
            f"{len(found['hidden'])} deck(s) are headed {{.hidden}} ("
            + ", ".join(f"{name} {n}" for name, n in found["hidden"][:4])
            + (", ..." if len(found["hidden"]) > 4 else "")
            + "): a page, a presentation, and a PDF leave each out, and make a link into "
            "it its words; a PowerPoint file hides its slides, as PowerPoint hides one; and "
            "a Markdown target keeps the class.")
    if found["no_title"]:
        say(f"NOTE: {len(found['no_title'])} deck(s) have no title ("
            + ", ".join(found["no_title"][:4])
            + (", ..." if len(found["no_title"]) > 4 else "")
            + "): a deck's page is headed by its title, and its PDF opens with "
            "it, from the YAML; without one, each is named by its file's name.")


def read_markdown_to_json(base, docs, env, decks=False):
    """A Markdown source is read as Pandoc's markdown, into the same
    intermediate a .docx gets. Its images are files it names by path,
    so there is nothing to extract; they are copied to each target with
    the page. Raw LaTeX in it -- \\frontmatter, \\chaptermark -- rides
    along and is dropped by the HTML and EPUB writers. decks: each is a
    deck (settle_markdown)."""
    stems = []
    for name in docs:
        # A page is named after its source, made safe for an href: the
        # cartridge's, the EPUB's, an LMS's. "01 BigPicture.md" is the
        # page 01-BigPicture.
        stem = safe_stem(os.path.basename(name)[:-3])
        run([*pandocrun.PANDOC, "-f", MARKDOWN_READER, "-t", "json",
             P(base).source_arg(name),
             "-o", stem + ".json", "--lua-filter=" + MARKDOWN_HTML_FILTER,
             "--lua-filter=" + MEDIA_FILTER],
            env=env, cwd=P(base).run_dir())
        raw_figures(P(base).raw(stem), base, env)
        settle_markdown(P(base).raw(stem), base, name, decks)
        stems.append(stem)
        PAGE_SOURCES[stem] = ("markdown", name)
        if decks:
            DECK_SOURCES[stem] = name
    if decks:
        report_decks()
    return stems


def read_pptx_to_json(base, decks, env, work, paths):
    """Each PowerPoint deck read into the intermediate a deck written in
    Markdown has (pptxsource.py), its pictures written to media/ under
    their keys, its equations read by Pandoc's Word reader, and the
    decisions its sidecars hold for its copy applied: alt text and the
    decorative mark, a table's headers, a slide's title, its reading
    order. A deck that can't be read was named by its checks; it's left
    out here too. One they read and this can't, which is a fault here, is
    named and fails the run (DECKS_UNCONVERTED). Returns the decks' page
    names."""
    import deckrun
    import pptxparse
    import pptxremediate
    import pptxsource
    alts = pptxremediate.alt_rows(paths.get("image_alt"))
    tables = pptxremediate.header_rows(paths.get("table_headers"))
    titles = pptxremediate.title_rows(paths.get("slide_titles"))
    orders = pptxremediate.order_rows(paths.get("reading_order"))
    lists = pptxremediate.list_rows(paths.get("drawn_lists"))
    version = pptxsource.api_version()
    stems, records = [], []
    for name in decks:
        stem = safe_stem(name[:-5])
        try:
            doc, record = pptxsource.read(deckrun.deck_path(base, name), base, work, alts, tables,
                                          titles, orders, api_version=version, env=env,
                                          lists=lists, most=LIMITS.document_size)
        except Exception as exc:
            try:
                pptxparse.read(deckrun.deck_path(base, name), most=LIMITS.document_size)
            except Exception:           # its checks said why
                continue
            why = f"the run ran out of memory reading it{limits.memory_said()}." \
                if isinstance(exc, MemoryError) else (
                    f"{type(exc).__name__}: {exc}. That's likely a fault of TextbookImprover's "
                    "and not the deck's: please report it.")
            say(f"ERROR: {name} was checked, and couldn't be converted, so no page, PDF, or "
                f"other output made from its slides was written: {why}")
            DECKS_UNCONVERTED.append(name)
            continue
        with open(P(base).raw(stem), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        DECK_SOURCES[stem] = name
        PAGE_SOURCES[stem] = ("pptx", name)
        records.append((name, record))
        stems.append(stem)
    if TRACE:
        counts = Counter()
        for _name, record in records:
            counts.update(record.counts)
        say(f"# {len(stems)} deck(s) read: {counts['slides']} slide(s), {counts['pictures']} "
            f"picture(s) and {counts['decorative']} marked decorative, {counts['media']} "
            f"video(s) and sound(s), {counts['captions']} captions file(s), {counts['tables']} "
            f"table(s), {counts['equations']} equation(s), {counts['lists']} list(s), "
            f"{counts['links']} link(s), {counts['columns']} slide(s) in two columns, and "
            f"speaker notes on {counts['notes']} slide(s)")
    for line in pptxsource.loss_lines(records):
        say(line)
    return stems


def html_sources(base, others, hand):
    """The .html files this run converts: every one beside the sources,
    except what a run left there. A page named after another source is
    the page an older layout wrote beside it; a piece's name (with --)
    is the split's; a page named after one in the pass-through
    directory is a target's copy of it. A page finished by hand belongs
    in the pass-through directory, where it's copied as it stands."""
    found = []
    for path in sorted(glob.glob(P(base).source("*.html"))):
        name = os.path.basename(path)
        stem = name[:-5]
        if is_variant(name) or stem in hand or stem in others \
                or safe_stem(stem) in others:
            continue
        if "--" in stem:
            if stem.split("--", 1)[0] not in others:
                say(f"WARNING: {name} is not read: '--' in a page's name "
                    "is reserved for the pages the split writes. Rename it "
                    "to convert it.")
            continue
        found.append(name)
    if found and others:
        say(f"Reading {len(found)} .html file(s) as sources alongside the "
            f"others. A page finished by hand belongs in {PASSTHROUGH}/, "
            "which is copied as it stands.")
    return found


def display_style_marked(path):
    """How many formulas in running text the HTML page at path, a copy
    the run reads, sets in display style, which Pandoc's reader drops, each
    marked in the copy for math-repair.lua to set so where
    math.display_style_in_text says to (lib/mathstyle.py)."""
    with open(path, encoding="utf-8") as fh:
        markup = fh.read()
    markup, marked = mathstyle.marked_in_text(markup)
    if marked:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(markup)
    return marked


def display_style_said(targets):
    """The run's line for math.display_style_in_text, or None where no
    target that sets it keeps a formula: how many formulas in running text,
    on how many pages, each such target keeps in display style, counted in
    the pages it reads, a variant of its own in place of the page it
    replaces, and the targets that keep as many said together, by name
    where not every target keeps them."""
    groups = {}
    for target in targets:
        if not target["math.display_style_in_text"]:
            continue
        counts = {stem: n for stem, n in DISPLAY_STYLE_KEPT.items()
                  if stem not in target.variants}
        counts.update({stem: DISPLAY_STYLE_VARIANTS[path]
                       for stem, path in target.variants.items()
                       if path in DISPLAY_STYLE_VARIANTS})
        total = sum(counts.values())
        if total:
            groups.setdefault((total, sum(1 for n in counts.values() if n)), []).append(
                target.name)
    if not groups:
        return None
    every = len(groups) == 1 and len(next(iter(groups.values()))) == len(targets)
    kept = [f"{total} formula(s) in running text on {pages} page(s)"
            + ("" if every or len(groups) == 1 else f" by {', '.join(names)}")
            for (total, pages), names in groups.items()]
    by = "" if every or len(groups) > 1 else ", by " + ", ".join(next(iter(groups.values())))
    return ("math.display_style_in_text: " + "; ".join(kept) + " kept in display style, as "
            "their pages set them, which Pandoc's reader drops" + by + ".")


def spans_said(name, held):
    """Say that a page's table cells had spans a browser wouldn't show,
    which the copy that's read holds (htmlrepair.spans_held): held is
    what the repair gave, how many it wrote again."""
    if held and held[0]:
        say(f"NOTE: {name}: {held[0]} span(s) of a table's cells are read as a browser shows "
            f"them, {htmlrepair.MOST_COLSPAN} columns and {htmlrepair.MOST_ROWSPAN} rows at "
            f"most for a cell and {htmlrepair.MOST_ROW} columns for a row's cells together, "
            "and not as they're written. The page itself isn't changed.")


# The ids the book's HTML pages link to, one page's or another's, which an
# element the reader drops keeps (htmlrepair.repaired); and, by a page's
# name, those of its ids that other pages link to, which its notes keep.
HTML_LINKED = set()
HTML_LINKED_PAGES = {}


def read_html_to_json(base, docs, env, work):
    """An HTML source is read with raw_html on, which is what stops the
    reader fetching every <iframe> over the network (Readers/HTML.hs,
    pIframe), and through html-source.lua, which turns what the page says
    about its tables into declarations and takes out what an earlier run
    of this pipeline derived. epub_html_exts lets the reader match an
    EPUB page's epub:type="noteref" to its footnote, as it matches the
    role="doc-noteref" Pandoc writes without being asked; a page with
    neither is read the same either way. Its images are files it names
    by path."""
    stems = []
    repaired_dir = os.path.join(work, "repaired-html")
    os.makedirs(repaired_dir, exist_ok=True)
    for name in docs:
        with open(P(base).source(name), encoding="utf-8", errors="replace") as fh:
            markup = fh.read()
        HTML_LINKED.update(htmlrepair.linked_ids(markup))
        for page, ident in htmlrepair.linked_pages(markup, name):
            if page != name:
                HTML_LINKED_PAGES.setdefault(page, set()).add(ident)
    printed, unplaced = pagebreaks.read(P(base).source(pagebreaks.NAME)), 0
    for name in docs:
        stem = safe_stem(name[:-5])
        source = P(base).source(name)
        # Where a printed page begins, which the publisher's list may say and
        # the page not (lib/pagebreaks.py).
        with open(source, encoding="utf-8", errors="replace") as fh:
            as_it_is = fh.read()
        markup, lost = pagebreaks.marked(as_it_is, printed.get(name, ()))
        unplaced += len(lost)
        if markup != as_it_is:
            source = os.path.join(repaired_dir, name + ".marked")
            with open(source, "w", encoding="utf-8") as fh:
                fh.write(markup)
        # Pandoc reads a repaired copy -- ids moved to where its reader
        # keeps them; see lib/htmlrepair.py -- run from the book's
        # directory, so the paths the page names are still the files'.
        repaired = os.path.join(repaired_dir, name)
        held = []
        moved = htmlrepair.repaired_copy(source, repaired, HTML_LINKED,
                                         HTML_LINKED_PAGES.get(name, ()), held)
        spans_said(name, held)
        if moved and TRACE:
            say(f"# {name}: {moved} id(s) moved onto anchors the reader "
                "keeps")
        # A formula as MathJax drew it is made math again, from whatever
        # the rendering still holds; see lib/mathjax.py.
        with open(repaired, encoding="utf-8") as fh:
            markup = fh.read()
        try:
            markup, counts = mathjax.rebuilt(markup)
        except mathjax.hp.Unread as why:
            say(f"WARNING: {name}'s formulas as MathJax drew them aren't read back, since the "
                f"page can't be read whole here: {why}. Pandoc reads it as it is.")
            counts = {}
        if any(counts.values()):
            # The MathML a rendering gave up, from an attribute or rebuilt,
            # has its words made text as the page's own MathML has.
            markup = htmlrepair.words_as_text(markup)[0]
            with open(repaired, "w", encoding="utf-8") as fh:
                fh.write(markup)
            said = {"hidden-mathml": "taken from the MathML MathJax hid "
                                     "for screen readers",
                    "tex": "read from the TeX the rendering carried",
                    "rebuilt": "rebuilt as MathML from MathJax's rendering",
                    "tex-follows": "dropped beside their TeX, which is read",
                    "mml-follows": "dropped beside the MathML MathJax kept as their "
                                   "source, which is read in their place",
                    "lost": "lost, marked [formula]: nothing in the "
                            "rendering can be read back"}
            say(f"{name}: " + "; ".join(f"{n} formula(s) {said[k]}"
                                        for k, n in counts.items() if n))
        DISPLAY_STYLE_KEPT[stem] = display_style_marked(repaired)
        run([*pandocrun.PANDOC, "-f", "html+raw_html+epub_html_exts", "-t", "json",
             repaired,
             "-o", stem + ".json", "--lua-filter=" + HTML_RAW_FILTER,
             "--lua-filter=" + HTML_SOURCE_FILTER,
             "--lua-filter=" + MEDIA_FILTER], env=env, cwd=P(base).run_dir())
        portable_media_paths(P(base).raw(stem), base, name)
        stems.append(stem)
        PAGE_SOURCES[stem] = ("html", name)
    if unplaced:
        say(f"WARNING: {unplaced} of the printed pages in {pagebreaks.NAME} name a place that isn't "
            "in its page, or where no mark can be put, and aren't marked.")
    return stems


def read_to_json(base, docs, env, work):
    """JSON rather than Markdown. Markdown is a format with opinions, and
    everything has to survive its grammar: it has no syntax for a cell
    attribute or for a header column, which are precisely what the
    remediation produces. It also picks the simplest table layout that
    fits, which silently destroys a table whose cells are all empty --
    three of them in these books, where a blank worksheet table came back
    as a paragraph break. The JSON is Pandoc's own AST, so nothing is
    lost, and `pandoc -f json -t markdown` renders it back to something
    readable whenever a human wants to look.

    The media filter runs here rather than afterwards. Word stores images
    with whatever content type the DOCX declares, which is routinely
    application/octet-stream; Pandoc turns that into a ".so" extension
    and then writes <embed> instead of <img> -- a page that validates and
    shows nothing. Renaming inside the mediabag, before --extract-media
    writes anything, means the file and the reference cannot disagree.

    --extract-media has to be on this run for the same reason: it is what
    rewrites each src to "<base>/media/...", and that path is the key the
    alt-text sidecar is stored under.
    """
    stems = []
    repaired_dir = os.path.join(work, "repaired")
    os.makedirs(repaired_dir, exist_ok=True)
    for name in docs:
        stem = safe_stem(name[:-5])
        # Pandoc reads a repaired copy -- bookmarks moved to where its
        # reader keeps them; see lib/docxrepair.py -- and the source is
        # never touched. The copy keeps the name so nothing downstream
        # sees a difference.
        repaired = os.path.join(repaired_dir, name)
        notes = []
        # Every part is read here first, each held to the size its zip
        # declares (bags.read_member): one that holds more, or is damaged,
        # stops the run with a line, not a traceback.
        try:
            moved = docxrepair.repaired_copy(P(base).source(name), repaired,
                                             WORD_HEADINGS, WORD_DELETIONS, notes)
        except (ValueError, *bags.UNREAD_ZIP) as error:
            die(f"{name} can't be read as a Word file: "
                f"{bags.why_unread(error, 'a part of it')}. Nothing was converted.")
        for note in notes:
            say(f"WARNING: {name}: word.headings not applied: {note}.")
        linked = docxrepair.linked_pictures(P(base).source(name))
        if linked:
            say(f"WARNING: {name} shows {len(linked)} picture(s) linked to a file outside "
                f"it ({', '.join(linked[:3])}{', ...' if len(linked) > 3 else ''}), which "
                "aren't read, and are left out of its page: in Word, insert each picture "
                "into the document (Insert > Pictures), not as a link to its file.")
        if moved and TRACE:
            say(f"# {name}: {moved} bookmark(s) moved into the paragraphs "
                "they precede")

        def read():
            run([*pandocrun.PANDOC, "-f", "docx", "-t", "json", repaired,
                 "-o", stem + ".json",
                 "--lua-filter=" + MEDIA_FILTER, "--extract-media=" + stem],
                env=env, cwd=P(base).run_dir())
            plain_media(os.path.join(P(base).run_dir(), stem), P(base).raw(stem), name)

        word_media(base, os.path.join(P(base).run_dir(), stem), read)
        # ScreenTips, which Pandoc's reader drops, as the links' titles.
        tips = docxrepair.apply_screentips(repaired, P(base).raw(stem))
        # Word's decorative marker, which Pandoc's reader doesn't read.
        docxrepair.apply_decorative(repaired, P(base).raw(stem))
        # Code a list item holds in a quote, the quote the reader drops.
        docxrepair.apply_quoted_code(P(base).source(name), P(base).raw(stem))
        # A term with no definition, which the reader reads as a Div.
        docxrepair.apply_definition_terms(P(base).raw(stem))
        # Ids Pandoc's writer hashed, named again from the file's own map.
        docxrepair.apply_id_map(repaired, P(base).raw(stem))
        docxrepair.apply_list_tables(repaired, P(base).raw(stem))
        # Numbered code a Word target wrote, numbered again.
        docxrepair.apply_number_lines(repaired, P(base).raw(stem))
        # A link to a file beside the document, in another case.
        portable_media_paths(P(base).raw(stem), base, name)
        if tips and TRACE:
            say(f"# {name}: {tips} ScreenTip(s) kept as link titles")
        stems.append(stem)
        PAGE_SOURCES[stem] = ("docx", name)
    # A link to another of the Word files, to a place in it as Word links
    # one or as a Word target writes one, is a link to its page, the
    # place named again from that file's own map of the ids it hashed.
    WORD_PAGES.clear()
    WORD_PAGES.update({name: (safe_stem(name[:-5]), docxrepair.id_map(
        os.path.join(repaired_dir, name))) for name in docs})
    for name, (stem, _) in WORD_PAGES.items():
        docxrepair.page_links(P(base).raw(stem), WORD_PAGES)
    return stems


LOCAL_REF = re.compile(r'\b(?:src|href|poster)\s*=\s*"([^"]+)"', re.I)
# Not a file of the book's, a scheme in any case ("Http://") compared
# lowercased.
EXTERNAL_REF = ("http://", "https://", "//", "data:", "mailto:", "tel:", "#",
                "javascript:")


PASSTHROUGH = "_pt"


def passthrough_dir(base):
    """The pass-through directory, when the project has one and it's here."""
    if not PASSTHROUGH:
        return None
    path = P(base).source(PASSTHROUGH)
    return path if os.path.isdir(path) else None


def hand_path(base, stem):
    return P(base).source(PASSTHROUGH, stem + ".html")


def hand_pages(base, stems):
    """Pages someone finished: the .html files in the pass-through
    directory. They are final, so they are copied rather than rendered,
    and their references resolve from the book's directory, as though
    they sat beside the sources."""
    found = []
    passthrough = passthrough_dir(base)
    for path in sorted(glob.glob(os.path.join(passthrough, "*.html"))
                       if passthrough else []):
        stem = os.path.basename(path)[:-5]
        if is_variant(os.path.basename(path)):
            continue
        if not is_safe(stem):
            say(f"WARNING: {stem}.html has a space or other character in "
                "its name that an LMS may not resolve in a link; renaming "
                "the file is the fix, since its own links are yours.")
        found.append(stem)
    return found


def local_references(path):
    """Local files a hand-written page refers to, for copying with it."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        markup = fh.read()
    refs = []
    for raw in LOCAL_REF.findall(markup):
        ref = raw.strip().split("#", 1)[0].split("?", 1)[0]
        if ref and not ref.lower().startswith(EXTERNAL_REF) \
                and ref not in refs:
            refs.append(ref)
    return refs


def head_with_links(markup, links):
    """A hand-written page's markup with links (license_links') just
    inside its <head>: the same markup where it links a license of its
    own anywhere, or where links is empty; None where it has no <head>
    (an HTML parser finds both, so a tag in a comment or a script
    doesn't count)."""
    from html.parser import HTMLParser

    class Finder(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.head = None
            self.licensed = False

        def handle_starttag(self, tag, attrs):
            if tag == "head" and self.head is None:
                self.head = (self.getpos(), self.get_starttag_text() or "")
            if tag == "link" and any(
                    name == "rel" and "license" in str(value or "").lower().split()
                    for name, value in attrs):
                self.licensed = True

        handle_startendtag = handle_starttag

    if not links:
        return markup
    finder = Finder()
    finder.feed(markup)
    finder.close()
    if finder.licensed:
        return markup
    if finder.head is None:
        return None
    (line, column), text = finder.head
    lines = markup.split("\n")           # the parser counts lines by "\n" alone
    at = sum(len(one) + 1 for one in lines[:line - 1]) + column + len(text)
    if markup[at - len(text):at] != text:
        return None
    return markup[:at] + "\n" + links + markup[at:]


def copy_hand_pages(base, hand, target_dir, variants=None, links=None):
    """A hand-written page and what it refers to, byte for byte, into a
    target's directory; the target's own variant of it when there is
    one. Where the page links no license of its own, its copy links its
    licenses' deeds in its head as a converted page's does (links, from
    license_links, by page), and nothing else of it changes. A page
    linking another page of the book is left to that page; a file that
    isn't there is reported and skipped."""
    variants = variants or {}
    os.makedirs(target_dir, exist_ok=True)
    copied = []
    for stem in hand:
        source = variants.get(stem) if str(variants.get(stem, "")).endswith(
            ".html") else hand_path(base, stem)
        dest = os.path.join(target_dir, stem + ".html")
        shutil.copy2(source, dest)
        copied.append(dest)
        own = (links or {}).get(stem)
        if own:
            with open(source, "rb") as fh:
                data = fh.read()
            try:
                markup = data.decode("utf-8")
            except UnicodeDecodeError:
                markup = None
            linked = head_with_links(markup, own) if markup is not None else None
            if linked is None:
                say(f"WARNING: {stem}.html, written by hand, has no <head> this run "
                    "can read, so its copy doesn't link its license; add "
                    + " ".join(own.split("\n")) + " to its head.")
            elif linked != markup:
                with open(dest, "w", encoding="utf-8", newline="") as fh:
                    fh.write(linked)
        for ref in local_references(source):
            if ref.endswith(".html"):
                continue
            src = os.path.normpath(P(base).referenced(ref))
            if not os.path.isfile(src) or not src.startswith(
                    os.path.abspath(P(base).sources())):
                say(f"WARNING: {stem}.html refers to {ref}, which is not "
                    "here; not copied.")
                continue
            dest = os.path.join(target_dir, ref)
            if os.path.abspath(dest) == os.path.abspath(src):
                continue                # a target writing beside the sources
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(src, dest)
    return copied


def read_hand_pages(base, hand, pages_dir, env, variants=None):
    """An intermediate for each hand-written page, read from its HTML, so
    the EPUB can hold it. A person finished this page, so the only filter
    is html-raw.lua: raw tags the EPUB can't hold go, and an <iframe> is
    carried so the EPUB gets a link to it (the HTML target copies the
    page as it stands)."""
    variants = variants or {}
    out = []
    for stem in hand:
        target = os.path.join(pages_dir, stem + INTERMEDIATE)
        # Named from the folder Pandoc runs in, which isn't the sources'.
        source = os.path.relpath(
            os.path.abspath(variants.get(stem) if str(variants.get(stem, "")).endswith(
                ".html") else hand_path(base, stem)), os.path.abspath(P(base).run_dir()))
        # raw_html, or the reader fetches every <iframe> over the network
        # to read it into the page (Readers/HTML.hs, pIframe).
        run([*pandocrun.PANDOC, "-f", "html+raw_html", "-t", "json", source,
             "-o", target, "--lua-filter=" + HTML_RAW_FILTER],
            env=env, cwd=P(base).run_dir())
        out.append(target)
    stop_on_slips()
    check_reads(base, out)
    return out


def read_variants(base, target, work, env):
    """This target's variant sources, read to raw JSON of their own, so
    filter_pages can take them instead of the shared ones."""
    raw = {}
    for stem, path in target.variants.items():
        if os.path.basename(path).endswith(".html") and in_passthrough(base, path):
            continue                    # a hand page: copied, not read
        raw[stem] = read_variant(base, stem, path, work, env)
    stop_on_slips()
    check_reads(base, list(raw.values()))
    return raw


VARIANT_READS = {}      # (work, path): the raw JSON a variant was read to


def read_variant(base, stem, path, work, env):
    """A variant file read to raw JSON, once in a run whichever targets take
    it: work/variants/<its name>/<page>.json, the page's name the file's,
    since the filter keys a page by it (variant_key gives the filter the
    variant's own)."""
    key = (os.path.abspath(work), os.path.abspath(path))
    if key in VARIANT_READS:
        return VARIANT_READS[key]
    name = os.path.basename(path)
    out_dir = os.path.join(work, "variants", variant_key(path))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, stem + ".json")
    if name.endswith(".docx"):
        repaired = os.path.join(out_dir, name)
        try:
            docxrepair.repaired_copy(path, repaired, WORD_HEADINGS, WORD_DELETIONS)
        except (ValueError, *bags.UNREAD_ZIP) as error:
            die(f"{name} can't be read as a Word file: "
                f"{bags.why_unread(error, 'a part of it')}.")
        # Its pictures in a folder of the variant's own (ch03.instructors/
        # media), not the page's: Pandoc names a Word file's pictures by
        # its relationship ids, which another Word file reuses for other
        # pictures, so in the page's folder one file's pictures took the
        # other's place, and their rows in image-alt.csv were one.

        def read():
            run([*pandocrun.PANDOC, "-f", "docx", "-t", "json", repaired, "-o", out,
                 "--lua-filter=" + MEDIA_FILTER,
                 "--extract-media=" + variant_media(name)],
                env=env, cwd=P(base).run_dir())
            plain_media(os.path.join(P(base).run_dir(), variant_media(name)),
                        P(base).media(out) if not os.path.isabs(out) else out, name)

        word_media(base, os.path.join(P(base).run_dir(), variant_media(name)), read)
        docxrepair.apply_screentips(repaired, P(base).media(out)
                                    if not os.path.isabs(out) else out)
        docxrepair.apply_decorative(repaired, P(base).media(out)
                                    if not os.path.isabs(out) else out)
        docxrepair.apply_quoted_code(path, P(base).media(out)
                                     if not os.path.isabs(out) else out)
        docxrepair.apply_definition_terms(P(base).media(out)
                                          if not os.path.isabs(out) else out)
        docxrepair.apply_id_map(repaired, P(base).media(out)
                                if not os.path.isabs(out) else out)
        docxrepair.apply_list_tables(repaired, P(base).media(out)
                                     if not os.path.isabs(out) else out)
        docxrepair.apply_number_lines(repaired, P(base).media(out)
                                      if not os.path.isabs(out) else out)
        docxrepair.page_links(P(base).media(out) if not os.path.isabs(out) else out,
                              WORD_PAGES)
        portable_media_paths(out, base, name)
    elif name.endswith((".adoc", ".asciidoc")):
        check_adoc_includes(base, [path])
        run([*pandocrun.PANDOC, "-f", "asciidoc", "-t", "json", path, "-o", out,
             "--lua-filter=" + MARKDOWN_HTML_FILTER,
             "--lua-filter=" + ASCIIDOC_FILTER,
             "--lua-filter=" + MEDIA_FILTER], env=env, cwd=P(base).run_dir())
        portable_media_paths(out, base, name)
    elif name.endswith(".html"):
        repaired = os.path.join(out_dir, name)
        held = []
        htmlrepair.repaired_copy(path, repaired, HTML_LINKED,
                                 HTML_LINKED_PAGES.get(stem + ".html", ()), held)
        spans_said(name, held)
        DISPLAY_STYLE_VARIANTS[path] = display_style_marked(repaired)
        run([*pandocrun.PANDOC, "-f", "html+raw_html+epub_html_exts", "-t", "json",
             repaired, "-o", out, "--lua-filter=" + HTML_RAW_FILTER,
             "--lua-filter=" + HTML_SOURCE_FILTER,
             "--lua-filter=" + MEDIA_FILTER], env=env, cwd=P(base).run_dir())
        portable_media_paths(out, base, name)
    else:
        run([*pandocrun.PANDOC, "-f", MARKDOWN_READER, "-t", "json", path, "-o", out,
             "--lua-filter=" + MARKDOWN_HTML_FILTER,
             "--lua-filter=" + MEDIA_FILTER], env=env, cwd=P(base).run_dir())
        raw_figures(out, base, env)
        settle_markdown(out, base, name, DECK_RUN, report=False)
    VARIANT_READS[key] = out
    return out


def warn_about_leftovers(base, stems, fragments, web=()):
    """An intermediate with no matching .docx is not this run's output.
    Say so and leave it alone rather than treating its stale state as an
    error. Markdown from a v0.1 run is no longer read by anything; it is
    named rather than removed, since deleting a user's files is not this
    script's decision to make."""
    for path in sorted(glob.glob(P(base).source("*.json"))):
        name = os.path.basename(path)
        if name.endswith(INTERMEDIATE) or name[:-5] in stems:
            continue
        say(f"Skipping {name}: no matching .docx in this directory.")
        say("  It is left over from an earlier run, or its .docx has moved.")
    for path in sorted(glob.glob(P(base).source("*.md"))):
        if os.path.abspath(path) in fragments:
            continue
        if not os.path.exists(path[:-3] + ".docx"):
            continue                      # a Markdown source, read above
        say(f"Note: {os.path.basename(path)} is left over from a v0.1 run "
            "and is no longer read.")
    # Pages an earlier version wrote beside the sources. They are named
    # rather than removed, since deleting a user's files is not this
    # script's decision; but they are not this run's pages, which go to
    # each target's directory.
    old = [os.path.basename(p) for p in glob.glob(P(base).source("*.html"))
           if os.path.basename(p) not in web
           and (os.path.basename(p)[:-5] in stems
                or os.path.basename(p)[:-5].split("--", 1)[0] in stems)]
    if old:
        say(f"Note: {len(old)} page(s) beside the sources ({old[0]}, ...) are "
            "from an earlier run; pages now go to each target's directory.")


# --------------------------------------------------------------------------
# 2. the media gate
# --------------------------------------------------------------------------

def media_references(path):
    """Every media path the intermediate refers to. Read out of the AST
    rather than with grep, because an image path that happens to appear
    in prose is not a reference. An absolute URL is not ours to resolve."""
    refs = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Image":
                try:
                    refs.append(node["c"][2][0])
                except (KeyError, IndexError, TypeError):
                    pass
            refs.extend(players.files(node))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    with open(path, encoding="utf-8") as fh:
        walk(json.load(fh))
    return sorted(r for r in set(refs)
                  if not r.lower().startswith(("http://", "https://", "//",
                                               "data:")))


# What a page's raw HTML names a file by: an element's src, href, data,
# and poster, each candidate of a srcset, and a stylesheet's url(), in a
# style attribute or a <style> element.
RAW_NAMED = re.compile(r"""\b(src|href|data|poster|srcset)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""",
                       re.I)
CSS_URL = re.compile(r"""url\(\s*("[^"]*"|'[^']*'|[^)\s]*)\s*\)""", re.I)
CSS_URL_OPENING = re.compile(r"url\(\s*", re.I)
CSS_URL_QUOTED = re.compile(r"""("[^"]*"|'[^']*')\s*\)""")
CSS_URL_BARE = re.compile(r"[^)\s]*")
CSS_URL_CLOSE = re.compile(r"\s*\)")


def css_urls(text):
    """CSS_URL.findall(text), each url('s value read once where it isn't
    quoted: the pattern read on from each url( to the next ) or space, so
    a stranger's run of url( with neither after cost the run's square.
    Each url( inside another's value ends that value where the other's
    ends, and is closed or not as it is."""
    found, after, bare, closed = [], 0, (-1, -1), {}
    for opening in CSS_URL_OPENING.finditer(text):
        if opening.start() < after:
            continue
        value = opening.end()
        quoted = CSS_URL_QUOTED.match(text, value)
        if quoted:
            found.append(quoted.group(1))
            after = quoted.end()
            continue
        if not bare[0] <= value <= bare[1]:
            bare = (value, CSS_URL_BARE.match(text, value).end())
        end = bare[1]
        if end not in closed:
            close = CSS_URL_CLOSE.match(text, end)
            closed[end] = close.end() if close else None
        if closed[end] is not None:
            found.append(text[value:end])
            after = closed[end]
    return found


NAMED_KEYS = ("src", "srcset", "data", "poster")


# The raw HTML a writer fetches what it names from: Pandoc 3.14's EPUB
# writer fetched an <img>'s src, a <video>'s src and poster, an <audio>'s
# src, and a <source>'s src, and not an <iframe>, <embed>, <object>,
# <track>, srcset, or a style's url() (measured); srcset is a picture a
# reader's browser fetches all the same.
SHOWN_BY_URL = {"img": ("src", "srcset"), "video": ("src", "poster"), "audio": ("src",),
                "source": ("src", "srcset")}
SHOWN_TAG = re.compile(r"<(img|video|audio|source)\b([^>]*)>", re.I)
SHOWN_OPENING = re.compile(r"<(?:img|video|audio|source)\b", re.I)


def shown_by_url(text):
    """What a piece of HTML shows that it names by URL (by_url): a
    picture's, a medium's, or a poster's, as written. Each tag is read
    to its ">" once (htmlparse.opened_matches), not from each opening to
    the text's end where none follows."""
    found = []
    for tag in htmlparse.opened_matches(SHOWN_TAG, text or "", None, SHOWN_OPENING):
        keys = SHOWN_BY_URL[tag.group(1).lower()]
        for name, value in RAW_NAMED.findall(tag.group(2)):
            if name.lower() not in keys:
                continue
            value = html_unescape(value.strip("'\""))
            words = [c.strip().split(" ")[0] for c in value.split(",")] \
                if name.lower() == "srcset" else [value.strip()]
            found.extend(w for w in words if w and by_url(w))
    return found


def named_in_html(text):
    """Every local file a piece of HTML names, as written: what's after a
    scheme (http:, data:, mailto:) or begins // or # isn't the book's.
    An href is a file only where it names one that isn't a page, as a
    link is (linked_file)."""
    found = []

    def add(value, link=False):
        value = html_unescape(value.strip().strip("'\""))
        if not value or re.match(r"^[a-zA-Z][\w+.-]*:(?!\\)|^//|^#", value) \
                and not re.match(r"^[a-zA-Z]:[\\/]", value):
            return
        if link:
            parts = linked_file(value)
            if parts:
                found.append(parts[0])
            return
        found.append(re.match(r"([^#?]*)", value).group(1))
    for name, value in RAW_NAMED.findall(text or ""):
        value = value.strip("'\"")
        if name.lower() == "srcset":
            for candidate in value.split(","):
                add(candidate.strip().split(" ")[0] if candidate.strip() else "")
        else:
            add(value, link=name.lower() == "href")
    for value in css_urls(text or ""):
        add(value)
    return [f for f in found if f]


def page_reads(path, urls=False):
    """Every local file a page as Pandoc read it names, which a run or a
    program it starts may open: each picture, each file a link names,
    and what the page's raw HTML and its elements' style, src, srcset,
    data, and poster name. As written, %20 and the rest still escaped.
    With urls, what it shows that it names by URL instead (by_url): a
    picture, a video's poster, captions, and other files (players.files),
    and what raw HTML shows (shown_by_url), not a link."""
    refs = []

    def walk(node):
        if isinstance(node, dict):
            kind = node.get("t")
            content = node.get("c")
            try:
                if kind == "Image":
                    refs.append(content[2][0])
                if kind in ("Image", "Span"):
                    refs.extend(players.files(node))
                elif kind == "Link" and not urls:
                    parts = linked_file(content[2][0])
                    if parts:
                        refs.append(parts[0])
                elif kind in ("RawBlock", "RawInline") and \
                        str(content[0]).lower() in ("html", "html5", "html4"):
                    refs.extend(shown_by_url(content[1]) if urls
                                else named_in_html(content[1]))
                if not urls and kind in ("Image", "Link", "Span", "Div", "Code", "CodeBlock",
                            "Header", "Table", "Figure"):
                    attr = content[1] if kind == "Header" else content[0]
                    for key, value in (attr[2] if isinstance(attr, list) and len(attr) > 2
                                       else []):
                        if key.lower() == "style":
                            refs.extend(named_in_html(f'style="{value}"'))
                        elif key.lower() in NAMED_KEYS:
                            refs.extend(named_in_html(f'{key}="{value}"'))
            except (KeyError, IndexError, TypeError):
                pass
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    with open(path, encoding="utf-8") as fh:
        walk(json.load(fh))
    if urls:
        return sorted(r for r in set(refs) if by_url(r))
    return sorted(r for r in set(refs)
                  if not by_url(r) and not re.match(r"^[a-zA-Z][\w+.-]*:(?![\\/])|^//|^#", r))


def kind_problems(paths, shown):
    """(stops, slips) for files that aren't what their names say
    (filekinds): a line for each file another kind of file than its name
    says, which stops the run, and for each picture of another kind of
    picture, which it warns of. shown(path) is how a file is named."""
    stops, slips = [], []
    for path in paths:
        found = filekinds.mismatch(path)
        # A deck's own reading names one that isn't a deck of its kind,
        # saying what it is, and converts the others (decksave, deckrun).
        if found is None or found[1] == "deck":
            continue
        line = filekinds.said(path, *found, shown=shown(path)) + "."
        (slips if filekinds.picture_slip(found[0], found[1]) else stops).append(line)
    return stops, slips


def say_kinds(stops, slips):
    """Warn of the slips, and stop on the rest (kind_problems)."""
    for line in slips:
        say(f"WARNING: {line} A program that reads the picture by its bytes shows it, "
            "but a page or an EPUB declares it by its name: save it under its own kind's "
            "extension, and name it so.")
    if stops:
        for line in stops:
            say("ERROR: " + line)
        die(f"Stopping: {len(stops)} file(s) aren't what their names say, and the programs "
            "that open a picture, a medium, or a source trust its name: a web page saved "
            "under a picture's name, a program, or an archive is opened as what it isn't. "
            "Put the file it was meant to be in its place. Nothing was converted.")


def check_kinds(base):
    """Every file among the part's sources whose name this run knows read
    for its first bytes before any program opens it (filekinds): a
    picture, a medium, or a source that's another kind of file stops the
    run, with no way past; a picture of another kind is a naming slip
    where a page names it. Dot names are passed over, as the part's
    reading passes over them, and so is the lock file of a document open
    in Word (filekinds.lock_file). If the user has no permission to read
    some of the files or folders, the run stops here and lists them all."""
    import stamps
    project = P(base)
    folder = project.sources()
    paths, holding = [], [folder]
    for top, folders, files in os.walk(folder):
        folders[:] = sorted(f for f in folders if not f.startswith(".")
                            and not os.path.islink(os.path.join(top, f)))
        holding += [os.path.join(top, f) for f in folders]
        paths += [path for path in (os.path.join(top, n) for n in sorted(files)
                                    if not n.startswith(".")) if not filekinds.lock_file(path)]
    # A pipe or a device among them is opened by no program: Pandoc given
    # a page that's a pipe nobody writes to waits without end, and uses no
    # processor time for --max-time to count (measured, 2026-12-27).
    odd = [f"src/{PART}/{os.path.relpath(path, folder)}: {filekinds.special(path)}"
           for path in paths if filekinds.special(path)]
    if odd:
        for line in odd:
            say("ERROR: " + line + ".")
        die(f"Stopping: {len(odd)} of the part's sources can't be read as a file, and a "
            "program that opened a pipe would wait for whatever writes to it. Take each out "
            "of the folder, or put the file it was meant to be in its place. Nothing was "
            "converted.")
    closed = [(path, why) for path in holding + [
        path for path in paths if not stamps.skipped(os.path.basename(path))]
        for why in [projectpaths.no_permission(path)] if why]
    if closed:
        for path, why in closed:
            say(f"ERROR: {os.path.normpath(os.path.join('src', PART, os.path.relpath(path, folder)))} "
                f"can't be read ({why}).")
        die(f"Stopping: the user running this has no permission to read {len(closed)} of the "
            "part's source files or folders. Give that user permission to read each one, and "
            "run again. Nothing was converted.")
    # A picture of another kind is a naming slip where a page names it
    # (portable_media_paths), and nothing opens one no page names.
    stops, _slips = kind_problems(paths, lambda path: f"src/{PART}/"
                                  + os.path.relpath(path, folder))
    say_kinds(stops, [])


def check_sidecars_folder(base):
    """If the user has no permission to read the folder of the part's
    sidecars, print a warning. The run goes on without them, as it does
    without one sidecar that the user can't read (check_sidecar): to the
    rest of the run, a sidecar in such a folder isn't there."""
    why = projectpaths.no_permission(os.path.dirname(P(base).sidecar("image-alt.csv")))
    if why and not os.environ.get(sandbox.INSIDE):      # the run outside the sandbox printed it
        say(f"WARNING: sidecars/{PART} can't be read ({why}), so this run goes on without the "
            "sidecars in it. To use them, give the user running this permission to read the "
            "folder.")


def check_reads(base, pages):
    """A page may name only what its part may read (projectpaths'
    unreadable): its own sources, and what the run extracted or rendered
    for it. Every page as Pandoc read it is checked before a filter, a
    builder, or a writer opens what it names, and one that names a file
    outside, behind a link that leads outside, or under a dot name stops
    the run, naming each. No setting or option lets one through: a
    project's pages are read on someone else's machine too, and one
    naming ../../.ssh/id_rsa would put it in the EPUB (measured with
    Pandoc 3.14, 2026-11-23)."""
    project = P(base)
    if not hasattr(project, "unreadable"):
        return
    problems, made, remote = [], [], []

    def source_of(page):
        stem = os.path.basename(page)
        stem = stem[:-len(INTERMEDIATE)] if stem.endswith(INTERMEDIATE) else \
            os.path.splitext(stem)[0]
        source = PAGE_SOURCES.get(stem, (None, None))[1]
        return f"src/{PART}/{source}" if source else f"The page {stem}"
    sources = os.path.realpath(project.sources())
    for page in pages:
        if not os.path.isfile(page):
            continue
        # A picture or a medium named by URL: a file: URL is a full path,
        # and one over the network is fetched as a Word, PDF, or PowerPoint
        # target builds (measured with Pandoc 3.14; an EPUB links to it). An
        # <iframe>'s page, a link, and a style's url() aren't fetched.
        for ref in page_reads(page, urls=True):
            if by_url(ref) == "file":
                line = (f"{source_of(page)} names {ref}, a file: URL, which names a file by "
                        "its full path.")
                if line not in problems:
                    problems.append(line)
            elif (source_of(page), ref) not in remote:
                remote.append((source_of(page), ref))
        for ref in page_reads(page):
            name = unquote(ref)
            if os.path.isabs(name) or name.startswith(("\\", "~")) \
                    or re.match(r"^[a-zA-Z]:", name):
                why = "a full path, where a page names a file from its part's folder"
            else:
                path = project.referenced(name)
                why = project.unreadable(path)
                # What the run extracted or rendered for the part, which
                # check_kinds didn't read among the sources.
                real = os.path.realpath(path)
                if not why and os.path.isfile(path) and real not in made \
                        and not real.startswith(sources + os.sep):
                    made.append(real)
            if why:
                line = f"{source_of(page)} names {ref}, {why}."
                if line not in problems:
                    problems.append(line)
    if problems:
        for line in problems:
            say("ERROR: " + line)
        die(f"Stopping: {len(problems)} file(s) a page names are outside what the part "
            f"reads, its own sources (src/{PART}/). Copy each file into src/{PART}/, keeping "
            "no link to where it was, and name it there (util/import-files.py --from FOLDER "
            "does both). Nothing was converted.")
    check_remote(remote)
    top = os.path.realpath(project.top())
    say_kinds(*kind_problems(made, lambda path: os.path.relpath(path, top)))


def sandbox_names(names):
    """--sandbox-env's names, each a variable's name, or the run stops
    (sandbox.env_names, which the builders run by hand share)."""
    try:
        return sandbox.env_names(names)
    except ValueError as exc:
        die(f"{exc}. Nothing was converted.")


def sandbox_paths(paths):
    """--sandbox-read's paths as real paths: each there, and none the whole
    file system, the home folder, or a folder holding it, whose showing
    would undo the sandbox's empty home folder; or the run stops
    (sandbox.read_paths, which the builders run by hand share)."""
    try:
        return sandbox.read_paths(paths)
    except ValueError as exc:
        die(f"{exc}. Nothing was converted.")


def make_sidecars_utf8(base):
    """Every sidecar of the part made UTF-8 with the byte-order mark now,
    outside the sandbox, where sidecars/ is read-only (check_sidecar does
    it again inside, finding nothing to do)."""
    for default in ("table-captions.csv", "image-alt.csv", "bare-links.csv",
                    "table-headers.csv", "page-names.csv", "math-keep.csv",
                    "slide-titles.csv", "reading-order.csv", "drawn-lists.csv", "languages.csv"):
        path = P(base).sidecar(default)
        # As check_sidecar has it: a pipe, or a link to nothing, said to be
        # gone without; a folder left for it to stop on.
        if os.path.lexists(path) and not os.path.isdir(path):
            said, why = sidecars.rewrite_as_utf8(path)
            if why:
                die("ERROR: " + why)
            for line in said:
                say(line)


def enter_sandbox(base, args, before=None):
    """Start this run again inside the sandbox, and wait: its exit code; or
    None to go on here, inside it already or with --no-sandbox. bubblewrap
    where it works, else Landlock, with a warning of what's weaker; with
    neither the run stops (sandbox.py says what each shows)."""
    try:
        here = sandbox.inside()
        if here:
            # Under Landlock, the programs it starts see no /proc.
            sandbox.narrow_started()
    except sandbox.Unavailable as exc:
        die(f"{exc}. Nothing was converted.")
    if here:
        return None
    if args.no_sandbox:
        say("WARNING: --no-sandbox: this run isn't sandboxed, so a book's LaTeX, Lua, and "
            "pictures can make the programs it starts read any file you can, and fetch from "
            "the network. Use it only for a book you trust.")
        if before:
            before(None)
        return None
    kind, why = sandbox.available()
    if kind is None:
        no_sandbox(why)
    if kind == "landlock":
        say(sandbox.landlock_warning(why))
    else:
        say("Converting in a sandbox (bubblewrap): the programs the run starts see the "
            "project, the system's programs and fonts, and nothing else of yours, write only "
            "output/, and have no network.")
    for name in SANDBOX_ENV:
        say(f"WARNING: --sandbox-env {name}: kept inside the sandbox"
            + ("" if name in os.environ else ", though it isn't set") + ".")
    for path in SANDBOX_READ:
        say(f"WARNING: --sandbox-read {path}: shown inside the sandbox, read-only.")
    make_sidecars_utf8(base)
    inside = sandbox.environment(base, kind, SANDBOX_ENV, browser=args.wcag)
    paths, left = sandbox.shown(base, inside, also=texreads.ALLOWED + SANDBOX_READ)
    for path in left:
        say(f"NOTE: {path} isn't shown inside the sandbox: {sandbox.left_why(path)}.")
    command = [sys.executable, os.path.abspath(__file__), "--part", PART, "--locked"] \
        + without_dir(sys.argv[1:])
    # LibreOffice, saving a deck in another format, makes its socket in
    # /tmp, which under Landlock a run may do only when it has such a deck.
    try:
        saves = bool(decksave.other_decks(base))
    except OSError:
        saves = False
    sockets = sandbox.LIBREOFFICE_SOCKETS if kind == "landlock" and saves else ()
    if before:
        before(lambda program: sandbox.run(kind, program, base, inside, paths,
                                           names=NAMED_PATHS))
    return run_inside(kind, command, base, inside, paths, sockets)


def run_inside(kind, command, base, inside, paths, sockets=()):
    """sandbox.run for the part's own run inside the sandbox: its exit
    code. Where that run ends other than well, stopped with this one or
    by itself, a Word file's media it left under the names the file
    stored them by are taken out here, outside the sandbox
    (stored_media_out)."""
    try:
        code = sandbox.run(kind, command, base, inside, paths, sockets, NAMED_PATHS)
    except BaseException:
        stored_media_out(base)
        raise
    if code:
        stored_media_out(base)
    return code


def check_remote(remote):
    """Stop on the pictures and media a page names by URL ((source, URL)
    pairs, check_reads), unless --allow-remote-pictures, which warns of
    them once. A page's readers fetch such a picture each time they read
    it, and an EPUB links to it. What a run converts in its sandbox can't:
    Pandoc leaves it out of a Word file and a PDF with a warning, and
    doesn't write a PowerPoint file at all. Without a sandbox, or in one
    that doesn't refuse the network (sandbox.no_network), each of the
    three targets fetches it as it builds, from wherever it names, a
    server on the person's own network too. A video or a sound none of
    them fetches: it's a link in each, as in an EPUB (bin/players.lua)."""
    if not remote:
        return
    import sandbox
    shut = sandbox.no_network(sandbox.inside())
    shown = [f"{source} names {url}" for source, url in remote]
    if ALLOW_REMOTE:
        if (PART, tuple(remote)) not in REMOTE_SAID:
            REMOTE_SAID.append((PART, tuple(remote)))
            say(f"WARNING: --allow-remote-pictures: {len(remote)} picture(s) or media a page "
                "names by URL are left as they are. "
                + ("The sandbox a run converts in has no network, so a Word file or a PDF "
                   "comes out without such a picture, and a PowerPoint file that has one isn't "
                   "written; a page's readers fetch them each time they read it. " if shut else
                   "A Word, PDF, or PowerPoint target fetches a picture as it builds, and a "
                   "page's readers fetch them each time they read it. ")
                + "util/import-files.py --fetch saves each picture into "
                f"src/{PART}/, for every target. Here, " + "; ".join(shown[:5])
                + (f"; and {len(shown) - 5} more" if len(shown) > 5 else "") + ".")
        return
    for line in shown:
        say(f"ERROR: {line}, a picture or a medium named by URL.")
    die(f"Stopping: {len(remote)} picture(s) or media are named by URL. "
        + ("The sandbox a run converts in has no network, so a Word file or a PDF would come "
           "out without such a picture, and a PowerPoint file that has one wouldn't be "
           "written; a page's readers would fetch them, from wherever each names, each time "
           "they read it. " if shut else
           "A Word, PDF, or PowerPoint target would fetch a picture as it builds, from "
           "wherever it names, and a page's readers would fetch them each time they read it. ")
        + f"util/import-files.py --fetch saves each picture into src/{PART}/ and names it "
        "there (save a video or a sound there yourself); or --allow-remote-pictures leaves "
        "them as they are for this run. Nothing was converted.")


# The target formats that can show an EMF or WMF picture, or that only copy
# the source. Word and PowerPoint read both formats. A browser, an EPUB
# reader, and LaTeX don't, and a Markdown or AsciiDoc file is for those.
SHOWS_METAFILES = ("docx", "pptx", "source")
METAFILES = {"emf": "EMF", "wmf": "WMF"}


def unshown_metafiles(base, stems, targets, readings, references):
    """(problems, rows) for the media gate: each EMF or WMF picture on a page
    that one of targets can't show. Each picture is known by its first
    bytes, whatever its name.

    readings: a function that gives, for a target, {stem: the intermediate}
    of the files that replace a page for that target alone (read_variants).
    references: {an intermediate: the pictures it names}, where the gate has
    read them.

    A PowerPoint deck isn't checked here: its reader has already printed a
    warning that names each such picture's deck and slide."""
    problems, rows = [], []
    if PPTX_RUN:
        return problems, rows
    kinds, unable = {}, {}
    for target in targets:
        if target.format in SHOWS_METAFILES:
            continue
        pages = {stem: P(base).raw(stem) for stem in stems if stem not in target.variants}
        pages.update(readings(target))
        for stem, intermediate in pages.items():
            if intermediate not in references:
                references[intermediate] = media_references(intermediate)
            for ref in references[intermediate]:
                path = P(base).referenced(unquote(ref))
                if path not in kinds:
                    kinds[path] = METAFILES.get(filekinds.sniff(filekinds.read_head(path))) \
                        if os.path.isfile(path) else None
                if kinds[path]:
                    names = unable.setdefault((stem, ref, kinds[path]), [])
                    names.append(target.name)
    for (stem, ref, kind), names in sorted(unable.items()):
        which = (f"the {names[0]} target" if len(names) == 1 else
                 "the targets " + ", ".join(names[:-1]) + " and " + names[-1])
        problems.append(f"UNRESOLVED: {stem}.json shows {ref}, a picture in {kind} format, "
                        f"which {which} can't show.")
        rows.append(f"{ref},{stem}.json,{kind},{which.replace(',', ';')} can't show it")
    return problems, rows


def media_gate(base, stems, media_rows, report_path, namings=((True, False),),
               given_back=False, targets=(), readings=lambda target: {}):
    """A dead image link is invisible in the generated HTML -- Pandoc
    emits an <embed> rather than an <img> for an extension it does not
    recognize. Stopping here is deliberate: broken output that looks fine
    is worse than no output.

    v0.1 spent this step repairing as well as checking, because the
    renaming happened after extraction and the two could drift apart. They
    cannot now, so what is left is a check. It is kept because the failure
    it guards against is silent, and because the media filter still
    cannot identify every format Word stores.

    An EMF or WMF picture stops the run if a target can't show it
    (unshown_metafiles).

    namings: (safe, lower) for each way the run's targets name the files
    they copy (names.output_path).

    given_back: the run only gives an EPUB back (a source target of a part
    unpacked from one). What the EPUB hasn't got it hasn't got in the copy
    either, and nobody but its publisher can put it there, so that's said,
    and the run goes on.

    targets, readings: the targets this run builds, and what reads the files
    that replace a page for one target (unshown_metafiles).
    """
    problems, rows, references = [], [], {}
    # Two files a target would copy to one name: "a b.png" and "a-b.png"
    # are both written as a-b.png by an HTML target, Fig.png and fig.png
    # as fig.png with media.lowercase, and the second copy would replace
    # the first under every page that shows either. A file is told from
    # another as the file system tells it, so one named in two ways, as a
    # file system that ignores case finds it, is one.
    stop_on_slips()
    check_reads(base, [P(base).raw(stem) for stem in stems])
    written = {naming: {} for naming in namings if any(naming)}
    for stem in stems:
        intermediate = P(base).raw(stem)
        images = references[intermediate] = media_references(intermediate)
        # The files a page links to are copied with it, so they're named
        # alike; their being there isn't checked (linked_files).
        for ref in images + [r for r in linked_files(intermediate) if r not in images]:
            # A Markdown source writes a space in a file name as %20, as a
            # link must; the file on disk has the space.
            path = P(base).referenced(unquote(ref))
            if written and os.path.isfile(path):
                found = os.stat(path)
                real = (found.st_dev, found.st_ino)
                for (safe, lower), names in written.items():
                    name = output_path(unquote(ref), safe, lower)
                    other = names.setdefault(name, (real, unquote(ref)))
                    problem = (f"UNRESOLVED: {other[1]} and {unquote(ref)} would both be "
                               f"written as {name}.")
                    if other[0] != real and problem not in problems:
                        problems.append(problem)
                        rows.append(f"{ref},{stem}.json,,would be written as "
                                    f"{name}, the name {other[1]} is written as")
            if ref not in images:
                continue
            if not os.path.isfile(path):
                problems.append(f"UNRESOLVED: {stem}.json references "
                                f"missing {ref}.")
                rows.append(f"{ref},{stem}.json,,referenced but not on disk")
                continue
            # On disk and not an image: an exporter that could not fetch a
            # picture has been seen to save the server's error page under
            # the picture's name, 120 times in one EPUB. Only a positive
            # identification stops the run; a format this does not know
            # is not evidence of anything.
            with open(path, "rb") as fh:
                head = fh.read(512).lstrip().lower()
            if head.startswith((b"<!doctype html", b"<html", b"<head")):
                problems.append(f"UNRESOLVED: {stem}.json shows {ref} as an "
                                "image, and it is an HTML page.")
                rows.append(f"{ref},{stem}.json,text/html,an HTML page where "
                            "an image should be")
    # Anything the media filter could not identify. Its rows are already
    # in the right shape, so they are folded in here and one gate covers
    # both.
    if os.path.exists(media_rows):
        with open(media_rows, encoding="utf-8") as fh:
            for row in fh:
                row = row.strip()
                if row:
                    rows.append(row)
                    problems.append(f"UNRESOLVED: {row.split(',')[0]} could "
                                    "not be identified.")
    for found, collected in zip(unshown_metafiles(base, stems, targets, readings, references),
                                (problems, rows)):
        collected.extend(found)
    if not problems:
        # Nor does an earlier run's report of what's been put right since stay.
        if os.path.exists(report_path):
            os.remove(report_path)
        return
    if given_back:
        say(f"WARNING: {len(problems)} media reference(s) could not be resolved, and the EPUB "
            "is given back with them as they are: "
            + " ".join(problem.replace("UNRESOLVED: ", "", 1) for problem in problems[:5])
            + (f" And {len(problems) - 5} more." if len(problems) > 5 else ""))
    else:
        say("")
        say("===================================================")
        for problem in problems:
            say(problem)
        say("===================================================")
        say(f"Stopping: {len(problems)} media reference(s) could not be "
            "resolved.")
    # Each row is a CSV line already; it's read as one and written again,
    # its cells guarded against a spreadsheet's formulas.
    with open(report_path, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        fh.write("File,Source,Detected,Problem\n")
        sidecars.csv_writer(fh, lineterminator="\n").writerows(
            next(csv.reader([row])) for row in sorted(set(rows)))
    say(f"Written to {report_path}.")
    if given_back:
        return
    if re.search(r"metafile|EMF|WMF", "\n".join(rows), re.I):
        say("")
        say("EMF and WMF are picture formats that Word uses for some equations,")
        say("charts, and diagrams. A browser, an EPUB reader, and LaTeX can't show")
        say("them. Replace each picture with a PNG. In Word, right-click the picture,")
        say("choose Save as Picture, save it as a PNG, and insert the PNG in its")
        say("place. LibreOffice can convert a picture that has a file of its own:")
        say("  libreoffice --headless --convert-to png --outdir DIR FILE")
    die("Nothing was converted.")


# --------------------------------------------------------------------------
# 3. header and footer fragments
# --------------------------------------------------------------------------

def fragment_source(text, base, work, key):
    """The setting is Markdown, or the name of a file holding it."""
    if not text:
        return None
    text = str(text)
    named = pagefooter.named_file(text, base)
    if named:
        return named
    path = os.path.join(work, key + ".md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.rstrip() + "\n")
    return path


def render_fragment(source, out):
    """A page's header and footer go in as HTML, so Markdown from the
    config is rendered once here and reused for every page. The fragment
    is inserted by the template, from header-includes.lua, the last
    filter, which is why promoting the leading H1 to the page title still
    works -- but also why nothing in the fragment is processed by the
    filters. Author its images with explicit alt text."""
    if not source:
        return None
    run([*pandocrun.PANDOC, "-f", "markdown-implicit_figures", "-t", "html5",
         "--ascii", source, "-o", out] + pandocversion.mathml())
    active_markup(out, out, "the header or footer setting")
    return out


def active_markup(path, out, what):
    """A file of HTML the run puts on every page (the header or footer,
    rendered; the book's html.template), under --active-content refuse or
    --active-content strip: what can run in it stops the run, or is
    taken out of out, its copy. Returns out, or path where nothing's
    asked of it."""
    if not ACTIVE:
        return path
    import activecontent
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    cleaned, rows = activecontent.clean_html(text)
    if rows:
        note_active(what, rows)
    if rows and ACTIVE == "refuse":
        die(f"{ACTIVE_OPTION['refuse']}: {what} holds what can run in a reader's browser ("
            + ", ".join(f"{w}, {c}" for w, c, _ in rows[:4]) + "). Take it out. Nothing was "
            "built.")
    if rows:
        say(f"{ACTIVE_OPTION['strip']}: taken out of {what}: "
            + ", ".join(f"{w}, {c}" for w, c, _ in rows[:4]) + ".")
        warn_stripped({w: (c, []) for w, c, _ in rows}, what)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(cleaned)
    return out


def landmark_fragments(header, footer, work, name):
    """What goes before and after each page's content, as the HTML a
    page's template takes: the header setting's in a <header>, a banner
    landmark, then <main> around the page's own content, then </main>
    and the footer setting's in a <footer>, a contentinfo landmark.
    Without them a page had no landmark at all (WAVE's "No page
    regions"), and a screen reader nothing to move to past what every
    page repeats. Each is a <header> or <footer> as a child of <body>,
    which is what makes it a landmark."""
    before = os.path.join(work, f"{name}-before.html")
    after = os.path.join(work, f"{name}-after.html")
    with open(before, "w", encoding="utf-8") as fh:
        if header:
            fh.write(landmark(header, "header"))
        fh.write("<main>\n")
    with open(after, "w", encoding="utf-8") as fh:
        fh.write("</main>\n")
        if footer:
            fh.write(landmark(footer, "footer"))
    return before, after


def landmark(path, tag):
    """A rendered header or footer setting in its element, unless the
    setting is that element already: a footer written as raw HTML in a
    <footer>, the one way a page had a landmark before every page had
    them, which wrapped again would be a footer in a footer."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read().strip("\n")
    if re.match(rf"<{tag}[\s>]", text) and text.endswith(f"</{tag}>") \
            and text.count(f"<{tag}") == 1:
        return text + "\n"
    return f"<{tag}>\n{text}\n</{tag}>\n"


def with_fragments(env, fragments):
    """The environment from which header-includes.lua puts what goes
    before a page's content and after it (landmark_fragments) around the
    page's own include-before and include-after. Pandoc's
    --include-before-body and --include-after-body would take their place:
    a page's epigraph, given in its metadata, was lost on a target with a
    header."""
    before, after = fragments
    return dict(env, INCLUDE_BEFORE_FILE=before or "", INCLUDE_AFTER_FILE=after or "")


# --------------------------------------------------------------------------
# 2.5 each page's language
# --------------------------------------------------------------------------

# The metadata key a page's language rides in from its raw intermediate
# to every target, where target-blocks.lua makes it the page's lang and
# takes it out.
LANGUAGE_KEY = "page-language"
# A page's name in the languages sidecar and its report, by its name,
# where it isn't its name: a PowerPoint deck's, as its other sidecars'.
LANGUAGE_NAMES = {}
# A slides run of PowerPoint decks that a conversion follows: the copies'
# math repairs, which deckrun.run hands over (deck_math_report), and the
# keep sidecar with each deck's rows keyed on its page, as the filter
# names pages (deck_math_keep).
DECK_MATH = None
MATH_KEEP_PAGES = ""
LANGUAGE_ROWS = {}          # page: the sidecar's language, its rows matched
LANGUAGE_UNMATCHED = []     # the rows' sources that name no page
LANGUAGE_REPORTED = []      # written once a run: by a slides run, or here
READ_LANGUAGE = {"markdown": "lang in its YAML", "html": "its lang",
                 "asciidoc": "its lang attribute", "hand": "its lang"}


def own_language(base, kind, name, meta=None):
    """A page's file's own language (languages.Own) by what its kind of
    file declares, or None: a Word file's read from the file, since
    Pandoc's reader reads none, and a deck's, its producer's property
    among what's read; a LaTeX book's from its preamble; a hand-written
    page's from its HTML, before it's read; any other's as its reader
    gave it, in meta."""
    path = P(base).source(name)
    if kind == "docx" or name.lower().endswith(".docx"):
        return languages.docx_own(path, name)
    if kind == "pptx":
        return languages.pptx_own(path, name)
    if kind == "latex":
        return languages.declared_own(LATEX_LANGUAGES.get(name), f"{name}: its preamble")
    if kind == "hand":
        with open(path, encoding="utf-8", errors="replace") as fh:
            return languages.declared_own(languages.html_language(fh.read()),
                                          f"{name}: its lang")
    return languages.declared_own(meta_text(meta or {}, "lang"),
                                  f"{name}: {READ_LANGUAGE.get(kind, 'its lang')}")


def settle_page_language(path, decision):
    """The page's language in its intermediate at path: page-language,
    for every target to mark the page in, and lang, what a Markdown or
    AsciiDoc target says (languages.for_source_targets)."""
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    meta = doc.setdefault("meta", {})
    reader = meta_text(meta, "lang") or None
    meta[LANGUAGE_KEY] = {"t": "MetaString", "c": decision.language}
    written = languages.for_source_targets(decision, reader)
    if written is None:
        meta.pop("lang", None)
    elif written != reader:
        meta["lang"] = {"t": "MetaString", "c": written}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def match_language_rows(paths, names):
    """The languages sidecar's rows, matched to the pages (names: {page:
    its other names}) into LANGUAGE_ROWS, and what names none into
    LANGUAGE_UNMATCHED; a row whose language isn't one is warned about."""
    rows, problems = languages.read_rows(paths.get("languages"))
    for problem in problems:
        say(f"WARNING: {os.path.basename(paths['languages'])}: {problem}.")
    matched, unmatched = languages.match_rows(rows, names)
    LANGUAGE_ROWS.clear()
    LANGUAGE_ROWS.update(matched)
    LANGUAGE_UNMATCHED[:] = unmatched


def settle_languages(base, stems, project, paths, hand=(), variants=()):
    """Each page's language, decided once (languages.decide) for every
    target: its row in the languages sidecar, else its file's own, else
    the project's. Each goes into LANGUAGES and into the page's raw
    intermediate (settle_page_language). hand: the hand-written pages,
    decided here and given theirs as they're read; variants: the pages
    only a target's variant gives, which are its to decide (variant_
    languages), and whose rows match here."""
    names = {stem: [LANGUAGE_NAMES[stem]] if stem in LANGUAGE_NAMES else []
             for stem in list(stems) + list(hand) + list(variants)}
    match_language_rows(paths, names)
    for stem in stems:
        if stem not in LANGUAGES:
            path = P(base).raw(stem)
            kind, name = PAGE_SOURCES.get(stem, (None, None))
            meta = {}
            if kind not in ("docx", "pptx", "latex"):
                with open(path, encoding="utf-8") as fh:
                    meta = json.load(fh).get("meta", {})
            own = own_language(base, kind, name, meta) if name else None
            LANGUAGES[stem] = languages.decide(LANGUAGE_ROWS.get(stem), own,
                                               project["language"])
        settle_page_language(P(base).raw(stem), LANGUAGES[stem])
    for stem in hand:
        name = os.path.relpath(hand_path(base, stem), P(base).sources()).replace(os.sep, "/")
        PAGE_SOURCES[stem] = ("hand", name)
        LANGUAGES[stem] = languages.decide(LANGUAGE_ROWS.get(stem),
                                           own_language(base, "hand", name),
                                           project["language"])


def variant_languages(base, target, raw, project):
    """A target's variants' raw intermediates (raw, {page: path}) given
    their pages' languages: the page's own decision, where another file is
    the page for the other targets, since a variant is the same page; else
    the variant's, decided as any page's is."""
    for stem, path in raw.items():
        if stem not in LANGUAGES:
            with open(path, encoding="utf-8") as fh:
                meta = json.load(fh).get("meta", {})
            name = os.path.relpath(target.variants[stem], P(base).sources()).replace(os.sep, "/")
            lower = name.lower()
            kind = "docx" if lower.endswith(".docx") else "html" if lower.endswith(".html") \
                else "asciidoc" if lower.endswith((".adoc", ".asciidoc")) else "markdown"
            LANGUAGES[stem] = languages.decide(
                LANGUAGE_ROWS.get(stem), own_language(base, kind, name, meta),
                project["language"])
        settle_page_language(path, LANGUAGES[stem])


def book_packaged(targets, base):
    """Whether the run's packaging step builds the book's cartridge: an
    html target's pages for the packager to read, and the book named where
    the packager reads it, in project.yaml or a project: block in
    packaging.yaml; named in conversion.yaml alone, or nowhere, it isn't
    (build-cartridge.py's unnamed), as the third and fourth reviews found
    the note saying otherwise."""
    return (os.path.isfile(CARTRIDGE_TOOL) and any(t.format == "html" for t in targets)
            and (os.path.isfile(P(base).project_file())
                 or bool(oerconfig.inline_project(P(base).packaging_file()))))


def whole_book_outputs(targets, latex_book, packaged):
    """What a run makes of the whole book that keeps the book's language,
    as the note on pages in another language names them: its EPUB, its
    cartridge (from an html target's pages, where the run packages the
    book: packaged, book_packaged), and
    its PDF from the pages; a LaTeX book's PDF from its own files is in
    its copy's language, which can be its preamble's (the second review:
    babel's French, with no project.language, made it French). Decks make
    none: each deck's outputs, its PDF too, are in its language, and a
    package that holds them is a book's."""
    if DECK_RUN:
        return []
    formats = {t.format for t in targets}
    return ((["its EPUB"] if "epub3" in formats else [])
            + (["its cartridge"] if packaged and "html" in formats else [])
            + (["its PDF"] if any(t.format == "pdf" and not (
                latex_book and str(t["pdf.from"]) == "book") for t in targets) else []))


def report_languages(project, reports, paths, wholes=()):
    """languages-new.csv: a drafted row for each page in another language
    than the project's, by what its file says, that the sidecar has no
    row for, or no file when there's none; a note naming every page in
    another language and where its language came from; and a warning for
    each row that names no page. wholes: what the run makes of the whole
    book (whole_book_outputs), none in a slides run. Once a run."""
    if LANGUAGE_REPORTED:
        return
    LANGUAGE_REPORTED.append(True)
    book = project["language"]
    other = [(stem, d) for stem, d in sorted(LANGUAGES.items())
             if languages.other_than(d, book)]
    rows = [languages.report_row(LANGUAGE_NAMES.get(stem, stem), d) for stem, d in other
            if d.source in ("file", "producer")]
    report = reports.get("languages_new")
    sidecar = os.path.basename(paths.get("languages") or "languages.csv")
    if report:
        if rows:
            with open(report, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
                writer = sidecars.csv_writer(fh, lineterminator="\n")
                writer.writerow(languages.SIDECAR_COLUMNS)
                writer.writerows(rows)
        elif os.path.exists(report):
            os.remove(report)
    if other:
        said = {"sidecar": sidecar, "file": "its file", "producer": "its producer's property"}
        listed = [f"{LANGUAGE_NAMES.get(stem, stem)} in {d.language} ({said[d.source]})"
                  for stem, d in other]
        # Said plainly, as "Each target marks each one so" was opaque
        # (2026-11-05): what every output does with such a page, and what
        # stands for the whole book, the EPUB's language, the cartridge's,
        # and the book's PDF's own, which keep the book's.
        one = len(other) == 1
        say(f"NOTE: {'1 page is' if one else f'{len(other)} pages are'} in a different "
            f"language than the book ({book}"
            + ("" if LANGUAGE_DECLARED else ", the default, since no file declares "
               "project.language") + "): " + ", ".join(listed[:6])
            + (", ..." if len(listed) > 6 else "") + ". Every output marks "
            + ("it in that language" if one else "each in its own language")
            # Only what the run makes of the whole book.
            + ("." if not wholes else
               "; the book as a whole, in " + (" and ".join(wholes) if len(wholes) < 3 else
                                                 ", ".join(wholes[:-1]) + ", and " + wholes[-1])
               + f", stays {book}."))
        spoken = {languages.language_of(d.language) for _, d in other}
        if not LANGUAGE_DECLARED and len(other) == len(LANGUAGES) and len(spoken) == 1:
            common = Counter(d.language for _, d in other).most_common(1)[0][0]
            say(f"  Every page is in {common}: project.language: {common}, in project.yaml, "
                "would make it the book's.")
    if rows and report:
        say(f"Wrote {report} ({len(rows)} page(s) in another language than the book's, as "
            f"their files say). Each row's language is used as it stands: append a row to "
            f"{sidecar} to keep it, and correct its language there if it's wrong.")
    if LANGUAGE_UNMATCHED:
        say(f"WARNING: {sidecar}: {len(LANGUAGE_UNMATCHED)} row(s) name no page of the book ("
            + ", ".join(LANGUAGE_UNMATCHED[:4]) + (", ..." if len(LANGUAGE_UNMATCHED) > 4
                                                    else "")
            + "). A row's source is the page's name, its file's name without the extension, "
            "or the file's name; a file renamed, or a row mistyped, matches none.")


def page_language(meta, fallback):
    """The language a page's intermediate says it's in, else fallback."""
    return meta_text(meta or {}, LANGUAGE_KEY) or fallback


# --------------------------------------------------------------------------
# 4. filter, split, render
# --------------------------------------------------------------------------

def filter_env(target, base, paths, env, reads=None):
    """What the filter reads: the settings that change the intermediate,
    and where the sidecars and the collected report rows are, each sidecar
    where the filter is to read it from (reads, by sidecars.filter_copy: a
    copy in UTF-8 of one in a code page the run couldn't rewrite), the
    image-alt sidecar's name as the run names it for its warnings."""
    reads = dict(paths, **(reads or {}))
    r = target.resolved
    out = dict(env)
    out.update({
        "SPACER_BELOW": str(r["images.spacer_below"]),
        "STRIP_SPACER": "true" if r["images.strip_spacer"] else "false",
        "ALT_MAX_CHARS": str(r["images.alt_max_chars"]),
        "RESPONSIVE_IMAGES": "true" if r["images.responsive"] else "false",
        "WRAP_TABLES": "true" if r["tables.wrap"] else "false",
        "TABLE_MARKERS": ",".join(f"{k}={v}" for k, v in
                                  (r["tables.markers"] or {}).items()),
        "MEDIA_STRICT": "1" if r["media.strict"] else "",
        "TABLE_LABEL_PREFIXES": ",".join(map(str, r["captions.table_prefixes"])),
        "FIGURE_LABEL_PREFIXES": ",".join(map(str,
                                              r["captions.figure_prefixes"])),
        "AUTHOR_BYLINE": str(r["author_byline"]),
        "PROMOTE_H1_TO_TITLE": str(r["promote_h1_to_title"]),
        "HEADING_LEVELS": str(r["heading_levels"]),
        "TABLE_BANDS": str(target["tables.bands"]),
        "MATH_REPAIR_EQUATIONS": "true" if r["math.repair_equations"] else "false",
        "MATH_FROM_TEXT": "true" if r["math.from_text"] else "false",
        "MATH_MINUS_IN_TEXT": "true" if r["math.minus_in_text"] else "false",
        "MATH_DISPLAY_STYLE_IN_TEXT": "true" if r["math.display_style_in_text"] else "false",
        "MATH_KEEP": MATH_KEEP_PAGES or (reads["math_keep"] if os.path.exists(reads["math_keep"])
                                         else ""),
        "TABLE_CAPTIONS": reads["table_captions"],
        "IMAGE_ALT": reads["image_alt"],
        # Where a file a page names is: the filter lists an image's folder
        # there, to know whether another file shares the image's stem.
        "REFERENCE_FOLDERS": os.pathsep.join(
            os.path.abspath(folder) for folder in P(base).reference_folders()),
        "IMAGE_ALT_NAME": paths["image_alt"],
        "BARE_LINKS": reads["bare_links"],
        "TABLE_HEADERS": paths["table_headers"],
    })
    if DECK_RUN:
        # A deck's headings are its slides and sections, never its title,
        # which is its YAML's; and its authors are its title slide's, in
        # every rendering.
        out["PROMOTE_H1_TO_TITLE"] = "never"
        out["AUTHOR_BYLINE"] = "visible"
    if PPTX_RUN:
        # A PowerPoint deck's pictures have the alt text its sidecar
        # decides already, by the keys its copy finds them by, which the
        # filter, keying a picture on its path, would only apply again; and
        # its pictures and tables were reported from the deck itself.
        out["IMAGE_ALT"] = ""
    # Said on every run, so that the filter never takes it from whatever
    # the run was started with.
    out["DECK_REPORTED"] = "1" if PPTX_RUN else ""
    return out


def filter_pages(base, stems, target, env, raw=None, variants=None, pages_dir=None, joined=()):
    """Two Pandoc runs per page rather than one. The filter writes its
    result back out as JSON -- <page>.filtered.json -- and the HTML writer
    reads that. The extra run costs a fraction of a second per page and
    buys the thing every other output format needs: a page that has
    already been remediated, on disk, in a form any writer can consume.
    The filter is per-page by design -- its sidecar keys, its table
    numbering, and its title promotion all assume one document -- so it
    cannot simply be run over the assembled book.

    variants: {stem: variant_key} of the pages read from a variant file,
    whose filter is told the file's own name (SOURCE_FILE_STEM) and where
    the page's reading is (PAGE_SOURCE), for the rows a remediated copy is
    written from and the variant's own sidecar keys. pages_dir: where the
    filtered pages go, the target's own unless given. joined: [(page, the
    page it goes on with)], each filtered after the one it follows, and
    told the headings open where that one ends."""
    pages_dir = pages_dir or target.pages_dir
    os.makedirs(pages_dir, exist_ok=True)
    written = {}
    follows, last = {}, {}
    for page, whole in joined:
        follows[page], last[whole] = last.get(whole, whole), page

    def headings(stem):
        return os.path.join(pages_dir, stem + ".headings")
    for stem in [s for s in stems if s not in follows] + [s for s in follows if s in stems]:
        # Pieces this source was cut into by an earlier run are this run's
        # to replace: the separator marks them as generated from it.
        for old in glob.glob(os.path.join(pages_dir, stem + "--*")):
            if old.endswith((INTERMEDIATE, ".html")):
                os.remove(old)
        out = os.path.join(pages_dir, stem + INTERMEDIATE)
        source = (raw or {}).get(stem) or P(base).raw(stem)
        page_env = env
        if stem in (variants or {}):
            page_env = dict(env, SOURCE_FILE_STEM=variants[stem],
                            PAGE_SOURCE=P(base).raw(stem))
        if stem in follows or stem in last:
            page_env = dict(page_env, HEADINGS_AFTER=headings(stem),
                            HEADINGS_BEFORE=headings(follows[stem]) if stem in follows else "")
        run([*pandocrun.PANDOC, "-f", "json", "-t", "json", source, "-o", out,
             "--lua-filter=" + FIGURE_FILTER,
             "--lua-filter=" + MATH_FILTER,
             "--lua-filter=" + TITLE_FILTER], env=page_env, cwd=P(base).run_dir())
        written[stem] = out
    for stem in {*follows, *last}:
        if os.path.exists(headings(stem)):
            os.remove(headings(stem))
    return [written[stem] for stem in stems]


def active_pages(pages, base):
    """Each filtered page, under --active-content refuse or
    --active-content strip (lib/activecontent.py): what can run in a
    reader's browser in its own markup (raw HTML, an element's
    attributes, a link's or a picture's address) stops the run, naming
    the pages, or is taken out of the page every target is written from,
    said in one line."""
    if not ACTIVE:
        return
    import activecontent
    found = {}
    for page in pages:
        with open(page, encoding="utf-8") as fh:
            doc = json.load(fh)
        if ACTIVE == "refuse":
            rows = activecontent.page_rows(doc)
        else:
            doc, rows = activecontent.strip_page(doc)
            if rows:
                with open(page, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh, ensure_ascii=False)
        stem = os.path.basename(page)[:-len(INTERMEDIATE)]
        if rows:
            note_active(f"page {stem}", rows)
        for what, count, _example in rows:
            found.setdefault(what, [0, set()])
            found[what][0] += count
            found[what][1].add(stem)
    if not found:
        return
    said = ", ".join(f"{what} ({count})" for what, (count, _) in found.items())
    names = sorted(set().union(*(stems for _, stems in found.values())))
    shown = ", ".join(names[:6]) + (", ..." if len(names) > 6 else "")
    if ACTIVE == "refuse":
        die(f"{ACTIVE_OPTION['refuse']}: {len(names)} page(s) hold what can run in a reader's "
            f"browser: {said}; in {shown}. Take it out of each page's source. Nothing was "
            "built.")
    say(f"{ACTIVE_OPTION['strip']}: taken out of {len(names)} page(s): {said}; in {shown}.")
    warn_stripped({what: (count, stems) for what, (count, stems) in found.items()},
                  "the page(s)")


def filter_source_variants(base, targets, stems, target, fenv, work, env):
    """Every variant file of this run's pages filtered once more, for a
    source target's remediated copy of it, whether or not an edition here
    takes it: what the copy is written from (the captions given, where each
    formula is) is recorded under the variant's own name. Its pages are
    put by, not built. [(stem, path, variant_key)]."""
    pairs = every_variant(base, targets, set(stems))
    raw = {path: read_variant(base, stem, path, work, env) for stem, path in pairs}
    stop_on_slips()
    if not pairs:
        return []
    venv = dict(fenv)
    venv["IMAGE_ALT"] = variant_alt_rows(base, pairs, fenv.get("IMAGE_ALT"), work)
    out = []
    for stem, path in pairs:
        key = variant_key(path)
        filter_pages(base, [stem], target, venv, {stem: raw[path]}, {stem: key},
                     os.path.join(work, "variant-pages", key))
        out.append((stem, path, key))
    return out


def license_inlines(entry):
    """The sentence an entry of project.licenses gives, as Pandoc's
    inlines (licenses.tasl_parts): the work's title emphasized and linked
    to its source, the license linked to its deed, each as text the
    writers escape, the addresses checked as http or https already."""
    import licenses

    def words(text):
        out = []
        for index, word in enumerate(re.split(r"( )", text)):
            if word == " ":
                out.append({"t": "Space"})
            elif word:
                out.append({"t": "Str", "c": word})
        return out
    out = []
    for text, kind, address in licenses.tasl_parts(entry):
        runs = words(text)
        if kind == "title":
            runs = [{"t": "Emph", "c": runs}]
        if address:
            runs = [{"t": "Link", "c": [["", [], []], runs, [address, ""]]}]
        out += runs
    return out


def source_names(base, part):
    """{name: the file that gives it, by its path from the part's folder},
    for the names a part's sources give its pages, or None where its folder
    holds nothing. Names alone: a source's without its extension, wherever
    it is in the part, since a LaTeX book's chapters are in folders. What a
    page is cut into isn't among them, and a file a run reads no page from
    is (one in a folder of a book that isn't LaTeX's, a deck beside a
    book's pages, a file LaTeX reads by \\input): they're what a page
    could be named for, and not the part's pages."""
    from names import safe_stem
    endings = SOURCE_EXTENSIONS + DECK_EXTENSIONS + OTHER_DECK_EXTENSIONS + (".tex",)
    top = P(base).sources(part)
    found, holds = {}, False
    for here, folders, files in os.walk(top):
        folders[:] = sorted(name for name in folders if not name.startswith("."))
        holds = holds or bool(files)
        for name in sorted(files):
            stem, ending = os.path.splitext(name)
            if ending.lower() in endings:
                path = os.path.relpath(os.path.join(here, name), top)
                for one in (stem, safe_stem(stem)):
                    found.setdefault(one, path)
    return found if holds else None


def other_parts_names(base):
    """{part: the names its sources give its pages (source_names), or None
    where its folder holds nothing}, for each other part that takes the
    project's licenses, having none of its own."""
    return {part: source_names(base, part)
            for part, kind in project_parts(base)[0].items()
            if part != PART and kind != "files"
            and part_setting(base, part, "licenses") is None}


def left_to_other_parts(base, entries, missing):
    """Of the project's licenses entries that name no page of this part
    (missing, each by its place), those that name another's: ({place: the
    parts whose pages it names}, the other parts it was looked for in, as
    other_parts_names gives them, {place: the files of this part's own it
    names}). A part's run reads the project's entries where it has none of
    its own, so in a project of two books an entry for a page of one
    stopped the other's run. Such an entry is the other part's, whose run
    stops where its pages, as they're built, have no such page. A piece's
    name (ch03--intro) is looked for by its page's.

    Another part's pages are known here by its files' names alone
    (source_names), and so are this part's to the others' runs. So an entry
    that names a file of this part's own is never left: where each of two
    parts held a file by a name that was a page of neither, each run left
    the entry to the other, neither stopped, and no page had the credit
    (measured, 2026-12-25). With that, an entry that names no page of any
    part a run builds stops one of their runs. It stops this one too where
    an entry for another part's page names a file here as well, which lists
    of the parts' own tell apart."""
    import licenses
    if part_setting(base, PART, "licenses") is not None:
        return {}, {}, {}
    others = other_parts_names(base)
    here = source_names(base, PART) or {}
    left, own = {}, {}
    for index in missing:
        named = entries[index - 1]["pages"]
        entry = {"pages": named + [n.split("--")[0] for n in named if n.find("--") > 0]}
        files = sorted({path for name, path in here.items() if licenses.names(entry, name)})
        if files:
            own[index] = files
            continue
        found = [part for part, names in others.items()
                 if any(licenses.names(entry, name) for name in names or ())]
        if found:
            left[index] = found
    return left, others, own


def add_license_statements(project, pages, decks=False):
    """Each entry of project.licenses (a part's own in its run) as its
    sentence at the end of the last of its pages in the book's order, or
    of each with each_page: a div of class oer-license, marked English
    where the page isn't, since the sentence's fixed form is; a deck's on
    a slide of their own at its end, "Credits", and in a run of decks at
    the end of each deck it names, whatever each_page says, since each
    deck is a file of its own. The pages pages.split_level cuts from a
    page are named by that page too (licenses.applied). An entry
    that names none of the pages stops the run, a page left without the
    credit its license asks for being worse than no build, but one of the
    project's that names another part's and no file of this one's
    (left_to_other_parts). Returns the
    pages given one, and what to say of such an entry and of the pieces an
    entry doesn't hold for (pieces_said)."""
    import licenses
    entries = project.get("licenses") or []
    if not entries:
        return [], []
    stems = [os.path.basename(p)[:-len(INTERMEDIATE)] for p in pages]
    sources = page_sources(pages)
    missing = licenses.unmatched(entries, stems, sources)
    left, others, own = left_to_other_parts(PART_BASE, entries, missing) if missing \
        else ({}, {}, {})
    said = []
    if missing:
        import people

        def called(index):
            return (f"{people.entry('licenses', index)} "
                    f"({', '.join(entries[index - 1]['pages'])})")
        lost = [index for index in missing if index not in left]
        if lost:
            plain = [index for index in lost if index not in own]
            die("ERROR: " + "; ".join(
                [f"{people.entry('licenses', index)} names no page of this part "
                 f"({', '.join(entries[index - 1]['pages'])}), but a file of the part's ("
                 + ", ".join(own[index][:3]) + (", ..." if len(own[index]) > 3 else "")
                 + "), so it isn't left to another part" for index in lost if index in own]
                + [f"{people.entry('licenses', index)} names no page of this part "
                   f"({', '.join(entries[index - 1]['pages'])})" for index in plain])
                + (", nor of another that takes the project's licenses ("
                   + ", ".join(part + (", which holds nothing yet" if names is None else "")
                               for part, names in others.items()) + ")"
                   if others and plain else "")
                + ". A page is named as the run names it (its file's name without "
                "the extension, what's cut from it with it, or a piece's own, ch03--intro), "
                "or by a pattern (ch03-*)."
                + (" An entry for another part's page that names a file here as well is kept "
                   "from this part by lists of the parts' own (project.parts."
                   f"{PART}.licenses), read in place of the project's."
                   if any(index in own for index in lost) else ""))
        built = set(targets_parts(PART_BASE, DEFAULT_PART))
        for index, parts in left.items():
            unbuilt = [part for part in parts if part not in built]
            said.append(f"NOTE: {called(index)} names no page of the part {PART}, and is left "
                        f"to {licenses.names_joined(parts)}, whose page it names."
                        + (f" No target builds {licenses.names_joined(unbuilt)}, so no run "
                           "checks that it's a page there." if unbuilt else ""))
    known = set(stems)
    order = [stem for stem in flatten_pages(unsaid_tree(project, pages)[0]) if stem in known]
    order += sorted(known - set(order))
    by_stem = dict(zip(stems, pages))
    placed = licenses.statement_pages(entries, order, each=decks, sources=sources)
    for stem, chosen in placed.items():
        with open(by_stem[stem], encoding="utf-8") as fh:
            doc = json.load(fh)
        language = meta_text(doc.get("meta", {}), "lang") or str(project.get("language") or "")
        attributes = [] if language.lower().split("-")[0] == "en" else [["lang", "en"]]
        credits = [{"t": "Div", "c": [["", ["oer-license"], attributes],
                                      [{"t": "Para", "c": license_inlines(entry)}]]}
                   for entry in chosen]
        # A deck's credits are a slide of their own at its end, headed at
        # its slide level, where on a page they'd end its last slide; a
        # deck that makes no heading a slide (level 0) is given a rule.
        level = meta_text(doc.get("meta", {}), "deck-slide-level")
        if level.isdigit():
            level = int(level)
            heading = [{"t": "HorizontalRule"}] if level < 1 else []
            heading.append({"t": "Header", "c": [max(level, 1), ["oer-credits", ["oer-credits"],
                                                                 attributes],
                                                 [{"t": "Str", "c": "Credits"}]]})
            credits = heading + credits
        doc["blocks"] = doc.get("blocks", []) + credits
        with open(by_stem[stem], "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False)
    return sorted(placed), said + pieces_said(project, order, sources)


def pieces_said(project, order, sources):
    """What the run says of the pages cut from a page (sources,
    page_sources) that an entry of project.licenses doesn't hold for: a
    note of each an entry names the page of, which another entry gives a
    license of its own (licenses.set_aside), and a warning of those a
    pattern leaves out, which get the part's (licenses.partly_named)."""
    import licenses
    import people
    entries = project.get("licenses") or []

    def called(index):
        return f"{people.entry('licenses', index)} ({', '.join(entries[index - 1]['pages'])})"
    said = []
    for index, pieces in licenses.set_aside(entries, order, sources):
        one = len(pieces) == 1
        said.append(f"NOTE: {licenses.names_joined(pieces)} "
                    f"{'has a license of its own' if one else 'have licenses of their own'}, so "
                    f"{called(index)} isn't applied to {'it' if one else 'them'}. If "
                    f"{'it' if one else 'one'} uses that entry's work too, name it in that "
                    "entry.")
    for index, page, left in licenses.partly_named(entries, order, project.get("license"),
                                                   sources):
        said.append(f"WARNING: {called(index)} covers some of the pages cut from {page}, and "
                    f"not {licenses.names_joined(left)}, which "
                    f"{'has' if len(left) == 1 else 'have'} the book's license. Name {page} "
                    "to cover them all.")
    return said


def page_sources(pages):
    """{page: the page it was cut from} for each of the pages (their
    intermediates) that split-pages.py cut from another, or left as that
    page's opening one (its source-page)."""
    out = {}
    for page in pages:
        try:
            with open(page, encoding="utf-8") as fh:
                source = meta_text(json.load(fh).get("meta", {}), "source-page")
        except (OSError, ValueError):
            continue
        if source:
            out[os.path.basename(page)[:-len(INTERMEDIATE)]] = source
    return out


def deck_license(project, stem):
    """A deck's licenses by their short names, "CC BY 4.0", or two
    joined, as its page has them (licenses.page_licenses): what
    slides.license_footer puts on each of its slides. Empty where the
    part names no license."""
    import licenses
    own = licenses.page_licenses(project.get("licenses"), [stem],
                                 project.get("license")).get(stem, [])
    return licenses.names_joined([licenses.short_name(one) for one in own])


def license_links(project, stem, source=None):
    """A page's <link rel="license"> elements, one for each of its
    licenses that has a deed (licenses.page_licenses), for its head: a
    page cut from another (source) by that page's too."""
    import licenses
    own = licenses.page_licenses(project.get("licenses"), [stem], project.get("license"),
                                 {stem: source} if source else None).get(stem, [])
    links = []
    for license_id in own:
        found = licenses.known(license_id)
        if found:
            links.append('<link rel="license" href="%s" />' % html_escape(found[1]))
    return "\n".join(links)


PUBLISHER_PAGE = re.compile(r"^https?://[^/]+/books/[^/]+/pages/([^#?/]+)([#?].*)?$")
# A source's name that no reader wants the file of, and a query after it,
# which a file has no use for; the file, copied beside a Markdown or an
# AsciiDoc copy, would take the page's place there. A Word file's is left,
# which a book may give its readers to work in.
PAGE_SOURCE = re.compile(r"^([^/#?:]+)\.(?:md|adoc|asciidoc)(?:\?[^#]*)?(#.*)?$")


def rewrite_publisher_links(pages):
    """A link to one of this book's pages becomes a link to the page
    here: from the publisher's site, or from a page naming another's
    source by file name, two.md or two.adoc. Runs on the filtered
    intermediates before the split, so the split and the assembler treat it
    as any other link between pages; a markdown target turns it back into a
    link to the .md file when it merges."""
    stems = {os.path.basename(p)[:-len(INTERMEDIATE)] for p in pages}
    total = 0
    for path in pages:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        count = 0

        def walk(node):
            nonlocal count
            if isinstance(node, dict):
                if node.get("t") == "Link":
                    target = node["c"][2][0]
                    m = PUBLISHER_PAGE.match(target)
                    if m and safe_stem(m.group(1)) in stems:
                        node["c"][2][0] = safe_stem(m.group(1)) + ".html" \
                            + (m.group(2) or "")
                        count += 1
                    else:
                        # A page naming another's source: the page is
                        # what a reader wants, in whatever the target
                        # writes.
                        local = PAGE_SOURCE.match(target)
                        stem = local and safe_stem(unquote(local.group(1)))
                        if stem in stems:
                            node["c"][2][0] = stem + ".html" + (local.group(2) or "")
                            count += 1
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)
        walk(doc["blocks"])
        if count:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            total += count
    if total:
        say(f"{total} publisher link(s) now point at pages of this book.")


def drop_stale_pages(folder, pages):
    """Take out of folder, the run's own under output/work/, each
    intermediate that isn't one of this run's pages, and the reading
    beside it: an earlier run's, of a source since deleted or renamed,
    which the builders, reading every intermediate there
    (bookassembly.page_stems), would take for a page of the book. A
    hand-written page's is written again after this."""
    kept = {os.path.basename(p) for p in pages}
    for name in sorted(os.listdir(folder)):
        if not name.endswith(INTERMEDIATE) or name in kept:
            continue
        for gone in (name, name[:-len(INTERMEDIATE)] + ".json"):
            path = os.path.join(folder, gone)
            if os.path.lexists(path) and not os.path.isdir(path):
                os.remove(path)


def split_pages(target, pages, paths, reports, splitting=False):
    """split-pages.py runs on the filtered intermediates, after the
    filter and before the render, so the pieces carry everything the
    filter did while the sidecar keys and the reports still name the
    source. It prints the pages to render, in reading order. splitting:
    whether any target cuts pages, whose reports a target that doesn't
    leaves alone."""
    level = int(target["pages.split_level"])
    if level <= 0:
        for name in ("page_names_new", "page_names_report"):
            if not splitting and os.path.exists(reports[name]):
                os.remove(reports[name])
        return pages
    result = run(["python3", SPLIT_TOOL, "--from-run", "--level", str(level),
                  "--sidecar", paths["page_names"], "--sidecar-checked",
                  "--new", reports["page_names_new"],
                  "--report", reports["page_names_report"]] + pages,
                 capture=True)
    sys.stderr.write(projectpaths.passed_on(result.stderr))
    return [line for line in result.stdout.split("\n") if line.strip()]


def inline_text(text):
    """A string as Pandoc inlines."""
    out = []
    for index, word in enumerate(text.split()):
        if index:
            out.append({"t": "Space"})
        out.append({"t": "Str", "c": word})
    return out


def with_depth(entry, titles, depth):
    """(stem, title, depth) for a contents entry and everything under
    it, so a merged file keeps the nesting the book declares: a
    chapter's sections are one level down, their own pages another."""
    kind, a, b = entry
    if kind == "page":
        return [(a, titles.get(a, a), depth)]
    out = []
    for index, child in enumerate(b):
        # A group's own opening page is the group, not a level below it.
        child_depth = depth if (index == 0 and child[0] == "page"
                                and (child[2] or titles.get(child[1]))
                                == a) else depth + 1
        out += with_depth(child, titles, child_depth)
    return out


def merge_plan(tree, titles, pages):
    """[(file stem, group title, [(page stem, page title)])] for a
    markdown target that merges: one file per top-level contents entry,
    the pages under it in reading order. A page not in contents is a
    file of its own, so nothing is lost."""
    have = {os.path.basename(p)[:-len(INTERMEDIATE)]: p for p in pages}
    plan, placed, used_names = [], set(), set()
    for entry in tree:
        kind, a, b = entry
        if is_generated(entry):
            continue
        members = [(s, t, d) for s, t, d in with_depth(entry, titles, 0)
                   if s in have]
        if not members:
            continue
        title = a if kind == "group" else titles.get(a, a)
        # The file takes the name of the source its pages came from, so a
        # chapter keeps the name the author knows -- but only when they
        # are all of that source. A single-file book cut into chapters
        # has one source for every group, and each file is named for its
        # own entry instead.
        sources = {m[0].split("--", 1)[0] for m in members}
        stem = None
        if len(sources) == 1:
            source = next(iter(sources))
            whole = sum(1 for s in have if s.split("--", 1)[0] == source)
            if whole == len(members):
                stem = source
        stem = stem or safe_stem(title) or safe_stem(members[0][0])
        if stem in used_names:
            n = 2
            while f"{stem}-{n}" in used_names:
                n += 1
            stem = f"{stem}-{n}"
        used_names.add(stem)
        plan.append((stem, title, members))
        placed.update(m[0] for m in members)
    for stem in have:
        if stem not in placed:
            plan.append((stem, titles.get(stem, stem),
                         [(stem, titles.get(stem, stem), 0)]))
    return plan


def header_levels(node, found):
    if isinstance(node, dict):
        if node.get("t") == "Header":
            found.append(node["c"][0])
        for value in node.values():
            header_levels(value, found)
    elif isinstance(node, list):
        for item in node:
            header_levels(item, found)


def shift_headers(blocks, by):
    for block in blocks:
        if isinstance(block, dict):
            if block.get("t") == "Header":
                block["c"][0] = max(1, min(6, block["c"][0] + by))
            for value in block.values():
                if isinstance(value, (list, dict)):
                    shift_headers(value if isinstance(value, list)
                                  else [value], by)


def retarget_links(blocks, where, extension=".md", files=()):
    """A link to a page becomes a link to the file that page is in:
    inside this file, just the fragment; in another, that file and the
    page's anchor, the file named with extension. A link that names a
    file itself, its own name or one of files, the names files had before
    they were given others (markdown_file_stems), gets no page's anchor."""
    def walk(node, here):
        if isinstance(node, dict):
            if node.get("t") == "Link":
                target = node["c"][2][0]
                m = re.match(r"^([^/#?]+)\.html(#.*)?$", target)
                if m and m.group(1) in where:
                    stem, fragment = m.group(1), m.group(2) or ""
                    holder = where[stem]
                    names_file = stem == holder or stem in files  # the file, not a page
                    if holder == here:
                        node["c"][2][0] = fragment or (
                            "" if names_file else "#" + stem)
                    else:
                        node["c"][2][0] = holder + extension + (
                            fragment or ("" if names_file else "#" + stem))
            for value in node.values():
                walk(value, here)
        elif isinstance(node, list):
            for item in node:
                walk(item, here)
    walk(blocks, where.get("__here__"))


def ids_in(node, found):
    if isinstance(node, dict):
        attr = None
        if node.get("t") in ("Header", "Div", "Span", "Table", "Figure",
                             "CodeBlock", "Code", "Link", "Image"):
            c = node.get("c")
            if isinstance(c, list):
                for part in c:
                    if (isinstance(part, list) and len(part) == 3
                            and isinstance(part[0], str)):
                        attr = part
                        break
        if attr and attr[0]:
            found.append(attr)
        for value in node.values():
            ids_in(value, found)
    elif isinstance(node, list):
        for item in node:
            ids_in(item, found)


def unique_within_file(body, seen):
    """Rename ids this file has already used, and repoint the links in
    this page that named them. Two pages of a chapter each carry an
    anchor the export numbered per file; merged, one has to move, and
    only here is it known which links belong with which copy."""
    attrs = []
    ids_in(body, attrs)
    renamed = {}
    raw_blocks = []

    def collect_raw(node):
        if isinstance(node, dict):
            if node.get("t") in ("RawBlock", "RawInline") \
                    and isinstance(node.get("c"), list) \
                    and node["c"][0] in ("html", "html5"):
                raw_blocks.append(node)
            for value in node.values():
                collect_raw(value)
        elif isinstance(node, list):
            for item in node:
                collect_raw(item)
    collect_raw(body)
    for attr in attrs:
        old = attr[0]
        if old not in seen:
            seen.add(old)
            continue
        base_id = re.sub(r"-\d+$", "", old)
        n = 1
        while f"{base_id}-{n}" in seen:
            n += 1
        attr[0] = f"{base_id}-{n}"
        seen.add(attr[0])
        renamed[old] = attr[0]
    # Ids inside a fenced HTML block (a merged-cell table the Markdown
    # target wrote that way) collide too, and no attribute holds them.
    for node in raw_blocks:
        def rename_raw(m):
            old_id = m.group(2)
            if old_id in seen and old_id not in renamed:
                base_id = re.sub(r"-\d+$", "", old_id)
                n = 1
                while f"{base_id}-{n}" in seen:
                    n += 1
                renamed[old_id] = f"{base_id}-{n}"
                seen.add(renamed[old_id])
            elif old_id not in seen:
                seen.add(old_id)
            return m.group(1) + renamed.get(old_id, old_id) + m.group(3)
        node["c"][1] = re.sub(r'(\sid=")([^"]+)(")', rename_raw, node["c"][1])
    for node in raw_blocks:
        node["c"][1] = re.sub(
            r'(href="#)([^"]+)(")',
            lambda m: m.group(1) + renamed.get(m.group(2), m.group(2))
            + m.group(3), node["c"][1])

    if renamed:
        def walk(node):
            if isinstance(node, dict):
                if node.get("t") == "Link":
                    target = node["c"][2][0]
                    if target.startswith("#") and target[1:] in renamed:
                        node["c"][2][0] = "#" + renamed[target[1:]]
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)
        walk(body)
    return len(renamed)


def merged_document(members, title, where, holder, base, book_language=None,
                    extension=".md", files=()):
    """One document from several pages: the group's title as its own
    heading, each page a section under it, every page anchored by its
    stem so a link can still name it, a link to another file naming it
    with extension (retarget_links, which files is for). Its language is
    its pages', when they're all in one, else the book's, and a page in
    another is a div in its own."""
    api, blocks, seen, moved = None, [], set(), 0
    docs = []
    for stem, _, _ in members:
        with open(P(base).page(stem), encoding="utf-8") as fh:
            docs.append(json.load(fh))
    spoken = {page_language(doc.get("meta"), book_language) for doc in docs}
    language = spoken.pop() if len(spoken) == 1 else book_language
    # What a Markdown or AsciiDoc file says, the pages' own lang where
    # they agree (settle_page_language), else the file's language where
    # it isn't the book's.
    written = {meta_text(doc.get("meta", {}), "lang") for doc in docs}
    lang = written.pop() if len(written) == 1 else (
        language if language and not languages.same_tag(language, book_language) else "")
    for index, ((stem, page_title, depth), doc) in enumerate(zip(members, docs)):
        api = api or doc["pandoc-api-version"]
        body = copy.deepcopy(doc["blocks"])
        level = min(6, depth + 1)
        # The page's own headings continue below its heading in the
        # merged file, whatever level they started at: a page whose
        # first heading is an h2 under a section at h2 becomes h3, not
        # h4. Shifting by the level alone skipped a level per page.
        levels = []
        header_levels(body, levels)
        shift = (level + 1 - min(levels)) if levels else 0
        shift_headers(body, shift)
        # The page's own anchor, which a previous merge wrote as the
        # heading's id and the split preserved: the heading below
        # carries it again, so one copy is enough.
        body = [b for b in body
                if not (isinstance(b, dict) and b.get("t") in ("Div", "Plain")
                        and not json.dumps(b.get("c", [])).count('"Str"')
                        and stem in json.dumps(b.get("c", []))[:200])]
        seen.add(stem)
        moved += unique_within_file(body, seen)
        opens_group = index == 0 and page_title == title
        heading = {"t": "Header", "c": [level, [stem, [], []],
                                        inline_text(page_title)]}
        # The group's own opening page: its content follows the file's
        # heading rather than repeating the title.
        part = body if opens_group else [heading] + body
        own = page_language(doc.get("meta"), language)
        if language and not languages.same_tag(own, language):
            part = [{"t": "Div", "c": [["", [], [["lang", own]]], part]}]
        blocks += part
    where = dict(where); where["__here__"] = holder
    retarget_links(blocks, where, extension, files)
    if moved:
        say(f"  {holder}: {moved} id(s) renamed where two pages used one")
    meta = {"title": {"t": "MetaString", "c": title}}
    if language:
        meta[LANGUAGE_KEY] = {"t": "MetaString", "c": language}
    if lang:
        meta["lang"] = {"t": "MetaString", "c": lang}
    return {"pandoc-api-version": api, "meta": meta, "blocks": blocks}


def noheader(text):
    """An AsciiDoc table with no header row, said to have none. Pandoc's
    reader takes a table's first row as its header unless the table says
    noheader (Asciidoctor wants a blank line after the row as well), and
    its writer never says it, so a table with no header row came back
    with one. A table opens and closes with |===, and the writer puts
    options="header" in the attribute line before the opening one when
    there is a header row; otherwise that line gets noheader, or the table
    a line saying it."""
    lines = text.split("\n")
    out, inside = [], False
    for line in lines:
        if line == "|===":
            if not inside:
                before = out[-1] if out else ""
                if before.startswith("[") and before.endswith("]"):
                    if "header" not in before:
                        out[-1] = before[:-1].rstrip(",") + ',options="noheader"]'
                else:
                    out.append('[options="noheader"]')
            inside = not inside
        out.append(line)
    return "\n".join(out)


# Where each sidecar keeps its value, and its Drafted by and Reviewed
# columns (lib/reviewcounts.py).
REVIEW_COLUMNS = reviewcounts.COLUMNS
HEADER_WORDS = reviewcounts.HEADER_WORDS
# The part's counts of drafted and checked values, once its run has
# counted them (reviewcounts.counts), for a colophon that asks.
REVIEW_COUNTS = []


def unreviewed_rows(path, columns):
    """The rows of a sidecar whose value was drafted by TextbookImprover
    or a model (Drafted by filled in) and that nobody has reviewed. A row
    without the columns was written by a person."""
    values, drafted, reviewed = columns
    found = 0
    if not path or not os.path.exists(path):
        return found
    with sidecars.opened(path) as fh:
        for row in sidecars.csv_rows(fh):
            if not row or row[0].strip().lower() in HEADER_WORDS:
                continue
            row = row + [""] * (max(values + (drafted, reviewed)) + 1 - len(row))
            if any(row[i].strip() for i in values) and row[drafted].strip() \
                    and not row[reviewed].strip():
                found += 1
    return found


def warn_unreviewed(paths):
    """Values drafted by TextbookImprover or a model and not yet reviewed,
    said once: they're used as they stand, as the table-header guesses
    always have been, and named so a person can look at them."""
    counts = [(os.path.basename(paths[key]), unreviewed_rows(paths[key], columns))
              for key, columns in REVIEW_COLUMNS.items() if paths.get(key)]
    counts = [(name, n) for name, n in counts if n]
    if counts:
        say("%d value(s) in the sidecars were drafted by TextbookImprover or a model "
            "and not yet reviewed (%s); they're used as they stand. Put a name or "
            "initials in a row's Reviewed column once a person has checked it."
            % (sum(n for _, n in counts),
               ", ".join("%s %d" % (name, n) for name, n in counts)))


def warn_title_numbers(found):
    """Pages whose declared title stands without the section number their
    heading puts before it, said once: their <title>, and the names a
    cartridge gives them, have no number where the heading has one."""
    if not os.path.exists(found):
        return
    with open(found, encoding="utf-8") as fh:
        pairs = list(dict.fromkeys(line.rstrip("\n") for line in fh if "\t" in line))
    if pairs:
        heading, title = pairs[0].split("\t", 1)
        say(f"{len(pairs)} page(s) keep their declared title without the number their "
            f"heading puts before it (\"{heading}\" is titled \"{title}\"), in <title> "
            "and in the names a cartridge gives its pages; promote_h1_to_title: always "
            "titles them with the number.")


def say_title_formulas(found, alt_targets=()):
    """The formulas in headings the filters couldn't write as text, said
    once (title-formulas.lua, TITLE_FORMULAS, one formula of a page's a
    line, as JSON): each is its TeX between dollar signs in a title made
    from its heading, a page's <title>, its entry in the contents, and a
    cartridge's name for it, a piece's, or an EPUB chapter's, as a PDF's
    bookmarks have it, where the others are their text, x² + y₁, a/b, √x;
    a formula in a heading no title is made from, one below the split's
    level, is in none. A title the source declares with such a formula in
    it (its row's title true) is its TeX where a title is text too, and
    the note says so. And those in pictures' descriptions (alt true), each
    its TeX between dollar signs in the picture's alt text, where
    target-blocks.lua gives the rest their text, in every target but a
    Markdown copy, which keeps the formula: said where a target that
    writes alt text so (alt_targets, by name) has the picture, among those
    its page was filtered for (served) and kept by each passage around it
    (targets). Counted once a page, which is filtered once for each target
    whose filter settings differ."""
    if not os.path.exists(found):
        return
    kept, titled, described = {}, set(), {}
    with open(found, encoding="utf-8") as fh:
        for line in fh:
            try:
                row = json.loads(line)
                key = (str(row["page"]), str(row["tex"]))
                if row.get("alt") is True:
                    served = str(row["served"]).split() if "served" in row else None
                    specs = [str(spec) for spec in row.get("targets") or []]
                    if any(all(passage_wants(spec, name) for spec in specs)
                           for name in alt_targets if served is None or name in served):
                        described[key] = None
                    continue
                kept[key] = None
                if row.get("title") is True:
                    titled.add(key)
            except (ValueError, KeyError, TypeError):
                continue

    def listed(keys):
        shown = list(dict.fromkeys(" ".join(tex.split()) for _, tex in keys))
        return "; ".join(shown[:5]) + ("; and more" if len(shown) > 5 else "")
    if kept and not titled:
        say(f"NOTE: {len(kept)} formula(s) in headings couldn't be written as text, as the "
            "others are, and are their TeX in a title made from their heading, a page's, a "
            f"piece's, or an EPUB chapter's: {listed(kept)}. The headings set them as formulas.")
    elif kept:
        where = "titles" if len(titled) == len(kept) else "headings and titles"
        say(f"NOTE: {len(kept)} formula(s) in {where} couldn't be written as text, as the "
            "others are, and are their TeX where a title is text, a page's <title> and its "
            f"entry in the contents among them: {listed(kept)}. The pages set them as "
            "formulas.")
    if described:
        say(f"NOTE: {len(described)} formula(s) in pictures' descriptions couldn't be written "
            "as text, as the others are, and are their TeX in the pictures' alt text, every "
            f"format's but a Markdown copy's, which keeps the formula: {listed(described)}.")


def say_headings_moved(found):
    """Headings the filter lifted to close the levels they skipped
    (heading_levels: outline), said once: how many, on how many pages,
    and the first."""
    if not os.path.exists(found):
        return
    with open(found, encoding="utf-8") as fh:
        rows = [line.rstrip("\n").split("\t", 2) for line in fh if line.count("\t") >= 2]
    pages = {}
    for stem, moved, example in rows:
        pages.setdefault(stem, (int(moved), example))
    if pages:
        first = next(iter(pages.items()))
        say(f"{sum(n for n, _ in pages.values())} heading(s) on {len(pages)} page(s) moved up "
            f"to close the levels they skipped, each one below the heading it's under "
            f"({first[0]}: {first[1][1]}); heading_levels: source keeps the source's levels.")


def deck_math_keep(paths, work):
    """The keep sidecar for the filter in a slides run of PowerPoint decks:
    a row's Page is the deck's name, without .pptx, which its page is
    named for as a safe stem (copy_language), so each is given its page's
    name; a blank Page stays blank. The path, or "" without a sidecar."""
    if not os.path.exists(paths.get("math_keep") or ""):
        return ""
    stems = {name: stem for stem, name in LANGUAGE_NAMES.items()}
    out = os.path.join(work, "math-keep-pages.csv")
    with open(out, "w", encoding="utf-8", newline="") as fh:
        writer = sidecars.plain_writer(fh, lineterminator="\n")
        writer.writerow(["Kind", "Page", "Before"])
        for kind, page, before in math_keep_rows(paths["math_keep"]):
            writer.writerow([kind, stems.get(page, page), before])
    return out


def deck_math_report(collected, reports, paths, targets, work):
    """math-repaired.csv of a slides run of PowerPoint decks that a
    conversion follows: the copies' equations repaired (deckrun.run, in
    DECK_MATH) and the pages' repairs, each equation's and each piece of
    text made an equation, all in Pandoc's TeX and each under its deck's
    name, a repair the copy and the page both made once; and the keep
    sidecar's rows that kept nothing in either."""
    names = dict(LANGUAGE_NAMES)
    rows = OrderedDict()
    if os.path.exists(collected["math"]):
        with open(collected["math"], encoding="utf-8", newline="") as fh:
            for row in csv.reader(fh):
                if len(row) >= 4:
                    rows.setdefault((row[0], names.get(row[1], row[1]), row[2]), row[3])
    for kind, deck, before, after in (DECK_MATH or {}).get("rows", {}):
        rows.setdefault((kind, deck, before), after)
    merged = os.path.join(work, "math-merged")
    with open(merged, "w", encoding="utf-8", newline="") as fh:
        sidecars.plain_writer(fh, lineterminator="\n").writerows(
            [key + (after,) for key, after in rows.items()])
    import deckrun
    write_report(merged, reports["math_repaired"], "Kind,Page,Before,After", "math repair(s)",
                 None, "Each is an equation's characters repaired, math typed as text made an "
                 "equation, or an en dash in text made a minus sign, Before and After in "
                 "Pandoc's TeX, as a book's are%s; math.repair_equations, math.from_text, and "
                 "math.minus_in_text turn them off."
                 % (deckrun.IN_ONE_LINE if (DECK_MATH or {}).get("in_one_line") else ""))
    if DECK_MATH is not None:
        DECK_MATH["reported"] = True
    keep = math_keep_rows(paths.get("math_keep"))
    if not keep:
        return
    matched = set((DECK_MATH or {}).get("kept", ()))
    if os.path.exists(collected["math_kept"]):
        with open(collected["math_kept"], encoding="utf-8", newline="") as fh:
            matched |= {(r[0], names.get(r[1], r[1]), r[2]) for r in csv.reader(fh) if len(r) >= 3}
    repairing = (DECK_MATH or {}).get("repairing") or any(
        t["math.repair_equations"] for t in targets)
    off = [key for key in set(sidecars.MATH_SETTINGS.values())
           if not any(t[key] for t in targets)
           and not (key == "math.repair_equations" and repairing)]
    for line in sidecars.keep_warning(os.path.basename(paths["math_keep"]),
                                      [r for r in keep if r not in matched], "these decks",
                                      off):
        say(line)


def warn_math_keep(sidecar, kept_file, off=()):
    """A row of the keep sidecar that kept nothing in this run: the text it
    names isn't in the book any more, or no longer reads that way. off: the
    math settings no target has on, whose rows couldn't keep anything."""
    rows = math_keep_rows(sidecar)
    if not rows:
        return
    matched = set()
    if os.path.exists(kept_file):
        with open(kept_file, encoding="utf-8", newline="") as fh:
            matched = {tuple(r[:3]) for r in csv.reader(fh) if len(r) >= 3}
    for line in sidecars.keep_warning(os.path.basename(sidecar),
                                      [r for r in rows if r not in matched], off=off):
        say(line)


def epub_upstream(base):
    """The EPUB this run's part was unpacked from, by its real path, or None
    where it's from something else, or the EPUB isn't there: a project
    archive packed without its upstream file."""
    upstream = part_upstream(base, PART)
    if upstream and upstream[2] in ("epub", "") and upstream[1].lower().endswith(".epub") \
            and os.path.isfile(upstream[1]):
        return upstream[1]
    return None


def write_copy_report(target):
    """epub-copy.csv, in the part's reports: each thing changed in the EPUB
    a source target gives back, added to it, or left (target.copied).
    Returns its path."""
    _name, rows = target.copied
    report = P(target.base).report("epub-copy.csv")
    os.makedirs(os.path.dirname(report), exist_ok=True)
    with open(report, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(["Where", "What", "Detail"])
        writer.writerows(rows)
    return report


def copy_changed(target, folder, changes):
    """What's done to the files of an EPUB a source target gives back once
    it's written, as to any target's folder, in its report as well:
    changes are each (a file's path from the folder, the member in it,
    what, a detail). One that was the publisher's own file until now has
    the publisher's date, and perhaps a signature, and is given its own
    (epubremediate.redated)."""
    import epubremediate
    name, rows = target.copied
    changes = [(member, what, detail) for where, member, what, detail in changes
               if where == name and member]
    if changes:
        if not any(detail.startswith("dcterms:modified: ") for _where, _what, detail in rows):
            rows += epubremediate.redated(os.path.join(folder, name))
        rows += changes
        write_copy_report(target)


def give_back_epub(target, base, upstream, written, language, doubted=()):
    """An EPUB part's pages, remediated in the target's folder, put into a
    copy of the EPUB they came from (lib/epubremediate.py), under its own
    name there; what the copy did and what it left is epub-copy.csv, in the
    part's reports. A page that's in it isn't left beside it; one a person
    added to the part since is, since the EPUB has none. doubted: the
    images' alt texts a person is asked about, which the copy doesn't claim
    (alttext.doubted). Returns the files written."""
    import epubremediate
    name = os.path.basename(upstream)
    out = os.path.join(target.output_dir, name)
    try:
        rows, inside = epubremediate.remediated(upstream, P(base).sources(), target.output_dir,
                                                out, language, strip=ACTIVE == "strip",
                                                doubted=doubted)
    except epubremediate.Refused as why:
        say(f"WARNING: {target.name}: {name} isn't given back, since {why}. Its pages are "
            "written as files.")
        return written
    beside = []
    for path in written:
        if os.path.splitext(os.path.basename(path))[0] in inside:
            os.remove(path)
        else:
            beside.append(path)
    target.copied = (name, rows)
    report = write_copy_report(target)
    count = Counter(what for _, what, _ in rows)
    say(f"{target.name}: {name} given back, {count['page-changed']} page(s) changed"
        + (f", {count['file-replaced'] + count['file-added']} other file(s) replaced or added"
           if count["file-replaced"] or count["file-added"] else "")
        + (f", {count['metadata']} statement(s) written in its metadata"
           if count["metadata"] else "")
        + f" ({os.path.relpath(report, P(base).top())}).")
    for where, what, detail in rows:
        if what.endswith("-left-as-it-was") or what == "names-no-file":
            say(f"WARNING: {target.name}: {where} "
                + ("is left as it was: " + detail if what != "names-no-file" else
                   f"names {detail}, which isn't in the EPUB or the part's folder") + ".")
    if beside:
        say(f"WARNING: {target.name}: {len(beside)} page(s) the part has and the EPUB hasn't "
            f"are written beside it: {', '.join(os.path.basename(p) for p in beside[:5])}"
            + ("..." if len(beside) > 5 else "") + ".")
    return beside + [out]


def remediate_sources(target, base, docs, paths, env, html_stems=(), language=None,
                      work=None, markdown=(), latex_parts=(), outputs=(), book_language=None,
                      variants=(), upstream=None, doubted=()):
    """A target with format source: the book's own files, remediated, one
    copy each in the target's folder under the source's name. A Word file
    gets what a person decided in the sidecars written into it, and nothing
    else changed (lib/docxremediate.py); a guess is never written, since
    in the file it would read back as the author's own. An HTML page gets
    the same (lib/htmlremediate.py), and lang when it has none; a Markdown
    file the same, edited where each element is and confirmed against
    Pandoc's reading (lib/mdremediate.py); a LaTeX book's files the alt
    text, as keys LaTeX's tagging reads (lib/texremediate.py), and each
    page's language where it isn't the copy's, for its tagging to read
    (book_language, the book's, the copy's where it says none). AsciiDoc
    sources aren't written yet. upstream: the EPUB the part was unpacked
    from, whose copy the pages go back into (give_back_epub), and doubted
    the alt texts it doesn't claim. outputs: the targets' folders, which hold
    no file of the book's. variants: (stem, path, variant_key) of the
    page's variant files (filter_source_variants), each written again
    beside it under its own name, from what the filter found in it: its
    own rows, and its page's where it has none of its own (a Word
    variant's pictures, matched by their bytes; its tables' captions, by
    their cells)."""
    os.makedirs(target.output_dir, exist_ok=True)
    resolved = {}
    if env.get("TABLE_HEADERS_RESOLVED") and os.path.exists(env["TABLE_HEADERS_RESOLVED"]):
        with open(env["TABLE_HEADERS_RESOLVED"], encoding="utf-8") as fh:
            resolved = json.load(fh)
    alts = docxremediate.alt_rows(
        variant_alt_rows(base, [(s, p) for s, p, _ in variants], paths["image_alt"], work)
        if variants and work else paths["image_alt"])
    titles = docxremediate.link_titles(paths["bare_links"])
    links = htmlremediate.link_rows(paths["bare_links"])
    captions = htmlremediate.caption_rows(os.path.join(work, "captions_applied")) if work else {}
    places = docxremediate.math_places(os.path.join(work, "math_places")) \
        if work and target["math.from_text"] else {}
    minus = docxremediate.minus_places(os.path.join(work, "math_minus_places")) \
        if work and target["math.minus_in_text"] else {}
    keep_rows = math_keep_rows(paths.get("math_keep"))
    written, totals = [], {}

    def copy_language(name, page=None):
        """(language, replacing) for a file's copy: its page's, as decided
        once for every target (languages.for_copy), or language."""
        decision = LANGUAGES.get(page or page_name_of(name))
        return languages.for_copy(decision, LANGUAGE_DECLARED) if decision else (language, None)

    def word_copy(source, out, stem, key, own, replacing):
        """A Word file remediated, by what the filter found in the file
        read, key (its page's name, or a variant's own), and the keep
        sidecar's rows for its page, stem."""
        counts = docxremediate.remediate(source, out, resolved.get(key, []),
                                         alts.get(key, {}), titles,
                                         str(target["compatibility_mode"]) == "15",
                                         captions=captions.get(key, []),
                                         replacements={u: r for u, (r, _) in links.items() if r},
                                         language=own, replace_language=replacing,
                                         headings=WORD_HEADINGS,
                                         deletions=WORD_DELETIONS,
                                         equations=bool(target["math.repair_equations"]),
                                         places=places.get(key, []),
                                         minus=minus.get(key, []),
                                         keep_equations={b for k, p, b in keep_rows
                                                         if k == "equation" and p in ("", stem)})
        for counted, n in counts.items():
            totals[counted] = totals.get(counted, 0) + n
        written.append(out)

    for name in docs:
        stem = os.path.splitext(name)[0]
        own, replacing = copy_language(name)
        word_copy(P(base).source(name), os.path.join(target.output_dir, name), stem, stem,
                  own, replacing)
    resolved_html = {}
    html_json = os.path.join(work, "table-headers-html.json") if work else ""
    if html_json and os.path.exists(html_json):
        with open(html_json, encoding="utf-8") as fh:
            resolved_html = json.load(fh)
    page_alts = htmlremediate.alt_rows(paths["image_alt"])
    pages = 0
    for stem in html_stems:
        name = stem + ".html"
        if not os.path.exists(P(base).source(name)):
            continue
        own, replacing = copy_language(name)
        counts = htmlremediate.remediate(P(base).source(name),
                                         os.path.join(target.output_dir, name),
                                         resolved_html.get(stem, []), page_alts, links, own,
                                         captions.get(stem, []),
                                         replace_language=replacing is not None)
        for key, n in counts.items():
            totals[key] = totals.get(key, 0) + n
        written.append(os.path.join(target.output_dir, name))
        pages += 1
    if upstream and pages:
        written = give_back_epub(target, base, upstream, written, language, doubted)
    md_files = 0
    for name in markdown:
        own, replacing = copy_language(name)
        counts = mdremediate.remediate(
            P(base).source(name), os.path.join(target.output_dir, name), page_alts, links,
            captions.get(safe_stem(os.path.basename(name)[:-3]), []), own,
            replace=replacing is not None)
        for key, n in counts.items():
            totals[key] = totals.get(key, 0) + n
        written.append(os.path.join(target.output_dir, name))
        md_files += 1
    # Each page's variants, beside it under their own names. An AsciiDoc
    # variant isn't written, as an AsciiDoc page isn't.
    word_variants = copied_variants = 0
    for stem, path, key in variants:
        name = os.path.basename(path)
        out = os.path.join(target.output_dir, name)
        own, replacing = copy_language(name, stem)
        if name.endswith(".docx"):
            word_copy(path, out, stem, key, own, replacing)
            word_variants += 1
        elif name.endswith((".html", ".md")):
            if name.endswith(".html"):
                counts = htmlremediate.remediate(path, out, resolved_html.get(key, []),
                                                 page_alts, links, own, captions.get(key, []),
                                                 replace_language=replacing is not None)
                pages += 1
            else:
                counts = mdremediate.remediate(path, out, page_alts, links,
                                               captions.get(key, []), own,
                                               replace=replacing is not None)
                md_files += 1
            for counted, n in counts.items():
                totals[counted] = totals.get(counted, 0) + n
            written.append(out)
        else:
            continue
        copied_variants += 1
    if latex_parts:
        import latexsource
        master = latex_parts[0][0]
        tagging = str(target["tagging"]) == "on"
        mathml = str(target["latex_mathml"]) == "on"
        pictures = str(target["picture_paths"]) == "on"
        definitions = None
        macros_path = P(base).named(LATEX_MACROS, setting="latex.macros") if LATEX_MACROS else ""
        if str(target["latex_definitions"]) == "on" and os.path.isfile(macros_path):
            definitions = latexsource.read_text(macros_path)
        # Each master the book is read through (latex.main's, in order), with
        # a person's header decisions for its tables, by each table's place in
        # its files (latexsource.table_place), and the images and drawings its
        # pages show, by the sidecar's key, so a decision the copy couldn't
        # write is counted, not lost. A file an earlier master reaches is as
        # that master's copy wrote it.
        counts, files, written_files = {}, [], set()
        for one, stems in latex_parts:
            one_files, _ = latexsource.reached(base, one)
            decisions = {e["latex"]: e["headers"] for stem in stems
                         for e in resolved_html.get(stem, [])
                         if e.get("latex") and e.get("supplier") == "sidecar"}
            seen = set()
            for stem in stems:
                page = P(base).raw(stem)
                if os.path.exists(page):
                    seen.update(os.path.splitext(ref)[0] for ref in media_references(page))
            merge_counts(counts, texremediate.remediate(
                base, target.output_dir, one, one_files, page_alts, tagging=tagging,
                language=language, headers=decisions, definitions=definitions,
                definitions_name=LATEX_MACROS, seen=seen, mathml=mathml,
                written=written_files, picture_paths=pictures,
                page_languages=latex_page_languages(stems), book_language=book_language,
                page_files=LATEX_PAGE_FILES.get(one)))
            written_files.update(one_files)
            files += [f for f in one_files if f not in files]
        counts["unplaced"] = len(counts.get("unplaced_keys", []))
        # The book's other masters (GIAM's workbook and solutions manual),
        # since the copy is laid over the whole tree: each master beside one
        # of the book's that latex.main doesn't name, written with the files
        # only it reaches, alt text by key, and the same tagging setup.
        listed, others = {m for m, _ in latex_parts}, []
        for folder in dict.fromkeys(os.path.dirname(m) for m, _ in latex_parts):
            for other in latexsource.masters(P(base).source(folder) if folder else base):
                other = os.path.normpath(os.path.join(folder, other))
                if other in listed:
                    continue
                other_files, other_missing = latexsource.reached(base, other)
                if other_missing:
                    say(f"{target.name}: {other}, another master here, wasn't written: it "
                        f"reaches {len(other_missing)} file(s) that aren't here "
                        f"({', '.join(other_missing[:3])}), which its own build makes.")
                    continue
                other_counts = texremediate.remediate(
                    base, target.output_dir, other, other_files, page_alts, tagging=tagging,
                    language=language, definitions=definitions,
                    definitions_name=LATEX_MACROS, mathml=mathml, written=written_files,
                    picture_paths=pictures)
                others.append((other, len([f for f in other_files
                                           if f not in written_files and f != other]),
                               other_counts))
                written_files.update(other_files)
                files += [f for f in other_files if f not in files]
        # A copy built with LaTeX's tagging, by this target or by the
        # book's own \DocumentMetadata, is where a package's tagging
        # status matters: advice from the tagging project's list.
        if tagging or any(latexsource.code_matches(
                texremediate.DOCUMENT_METADATA,
                latexsource.read_text(P(base).source(m))) for m, _ in latex_parts):
            import taggingstatus
            taggingstatus.check(base, [m for m, _ in latex_parts], say)
        documents = len(latex_parts)
        say(f"{target.name}: {counts['files']} LaTeX file(s) written"
            + (f" for the book's {documents} documents" if documents > 1 else "")
            + f", {counts['changed']} of them changed: {counts.get('described', 0)} "
            f"image(s) and drawing(s) given alt text and {counts.get('decorative', 0)} "
            "marked artifact, as keys LaTeX's tagging reads."
            + (f" {counts['macro_calls']} of them are calls of the book's own macros for an "
               "image, each given its key at the call, the macros left as they are."
               if counts.get("macro_calls") else "")
            + (" A block before \\begin{document} skips any key the LaTeX building the "
               "copy doesn't know, so it builds without tagging as the book did."
               if counts.get("keys_skipped") else "")
            + (f" {counts['definitions']} definition(s) from {LATEX_MACROS} written after "
               "the preamble, as the conversion reads them." if counts.get("definitions") else "")
            + (f" {counts.get('header_rows', 0)} table(s) declared with a header row and "
               f"{counts.get('header_columns', 0)} with a header column, from the sidecar."
               if counts.get("header_rows") or counts.get("header_columns") else "")
            + (f" {counts['layout_tables']} table(s) declared a layout table, from the "
               "sidecar, tagged as a division of paragraphs."
               if counts.get("layout_tables") else "")
            + (f" {counts['declared_already']} table(s) the book declares already were left."
               if counts.get("declared_already") else "")
            + (f" {counts['headers_untagged']} table header decision(s) weren't written: "
               "a declaration needs LaTeX's tagging, which this copy doesn't have "
               "(tagging: \"on\")." if counts.get("headers_untagged") else "")
            + page_languages_said(counts)
            + babel_said(counts)
            + (" Made to build with LaTeX's tagging, with LuaLaTeX: "
               + ("\\DocumentMetadata added" if counts.get("tag_metadata")
                  else f"its own \\DocumentMetadata given {counts['tag_metadata_added']}"
                  if counts.get("tag_metadata_added")
                  else "its own \\DocumentMetadata kept")
               + babel_main_said(counts)
               + f", {counts.get('tag_pdftex_options', 0)} pdftex option(s) and "
               f"{counts.get('tag_pdftex_settings', 0)} pdfTeX setting(s) taken out, "
               + ("luatex85 loaded for LuaLaTeX"
                  + (f" in {counts['tag_luatex85']} of the documents" if documents > 1 else "")
                  + ", so a test for pdfTeX (\\ifx\\pdfoutput\\undefined) takes it for "
                  "pdfTeX and pdfTeX's commands work, " if counts.get("tag_luatex85") else "")
               + f"{counts.get('tag_theorems', 0)} starred theorem(s) defined only "
               "when tagging hasn't, "
               + ("\\centerline on a line of its own made a centered paragraph, "
                  if counts.get("tag_centerline") else "")
               + ("unicode-math loaded, so each formula carries its MathML, with the "
                  "OpenType Latin Modern fonts (TeX's own design) and a fallback for "
                  "characters they lack, "
                  if counts.get("tag_math") else "")
               + (f"{counts['tag_math_stand_in']}'s symbols drawn as the Unicode characters "
                  "they are, which its own font doesn't give them, "
                  + ("so unicode-math could be loaded, " if counts.get("tag_math") else
                     "from the OpenType Latin Modern fonts and their fallback, ")
                  if counts.get("tag_math_stand_in") else "")
               + (f"the book's bold ({counts['tag_math_bold']}) made unicode-math's bold "
                  "italic, whose letters the fonts have, "
                  if counts.get("tag_math_bold") else "")
               + (f"the PostScript font families the book names ({counts['tag_gyre']}) set "
                  "in TeX Gyre's OpenType clones, where installed, which the OpenType fonts' "
                  "encoding has, "
                  if counts.get("tag_gyre") else "")
               + ("MathML set up for the book's unicode-math, "
                  if counts.get("tag_math_setup") else "")
               + ("cancel set to draw with pict2e, so a term the book strikes out is "
                  "drawn with paths, not a font's glyphs, " if counts.get("tag_cancel") else "")
               + ("its drawings in picture mode drawn with paths by pict2e, not a font's "
                  "glyphs (picture_paths), " if counts.get("tag_picture") else "")
               + ("fancyvrb's lists told to keep a list's item's label beside the code "
                  "that opens the item, which LaTeX's tagging set over the next item's, "
                  if counts.get("tag_code_label") else "")
               + ("its blocks of code told to be a line each to a reader that knows only "
                  "PDF 1.7's tags, Acrobat's copy among them, which had read a block as one "
                  "line, " if counts.get("tag_code_lines") else "")
               + ("a heading's or a caption's \\foreignlanguage titled by its words in the "
                  "PDF's structure and its contents entry's, where LaTeX's tagging put the "
                  "language's name before them (\"Le frenchtitre\"), "
                  if counts.get("tag_foreign_titles") else "")
               + ("a character written as a command (\\textasciicircum for ^) that character "
                  "in a description or a title, where LaTeX's tagging put the command's name, "
                  if counts.get("tag_named_characters") else "")
               + ("its line breaks (\\\\, \\newline, \\linebreak, and \\break) told to leave "
                  "a space between their lines in the text a screen reader gets, where "
                  "LaTeX's tagging ran the words on either side together, "
                  if counts.get("tag_line_breaks") else "")
               + ("its parts' and chapters' headings told to leave a space between a "
                  "heading's number and its title in the text a screen reader gets, where "
                  "LaTeX's tagging ran them together (\"Chapter 1Introduction\"), "
                  if counts.get("tag_heading_lines") else "")
               + ("its lists of contents, figures, or tables told to leave a space between "
                  "an entry's number, its title, and its page number in the text a screen "
                  "reader gets, where LaTeX's tagging ran them together (\"1.1A section3\"), "
                  if counts.get("tag_contents_spaces") else "")
               + ("its \\enspace a space in the text a screen reader gets, where LaTeX's "
                  "tagging wrote none for its kern, "
                  if counts.get("tag_en_spaces") else "")
               + (f"{counts['tag_caption_notes']} caption(s) holding a note's mark told to "
                  "give it one number, where LaTeX's tagging, which sets a caption twice, "
                  "numbered it twice, "
                  if counts.get("tag_caption_notes") else "")
               + ("amsbook's lists of contents, figures, and tables told to start their "
                  "pages as amsbook does, where LaTeX 2026-06-01's tagging made each list's "
                  "heading a numbered chapter and numbered the book's chapters on from it "
                  "(2026-11-01's starts them so itself), "
                  if counts.get("tag_list_chapters") else "")
               + ("its lists of contents, figures, and tables headed as unnumbered "
                  "sections, set as the class sets their headings, where LaTeX's tagging "
                  "stopped on the class's own headings for them, "
                  if counts.get("tag_list_headings") else "")
               + (f"{counts['tag_floats']} figure(s) and table(s) tagged where the text has "
                  "them, not gathered at the end of the document, "
                  if counts.get("tag_floats") else "")
               + (f"{counts['tag_boxes']} table(s) of one column of prose, a box around a "
                  "passage, tagged as a division, not a table, "
                  if counts.get("tag_boxes") else "")
               + enumitem_message(counts.get("tag_enumitem"))
               + (f"a \\title for the PDF's title given {counts['tag_title']} document(s) "
                  "that name none"
                  + (f", {counts['tag_title_visual']} of them from the title their large "
                     "type sets" if counts.get("tag_title_visual") else "") + ", "
                  if counts.get("tag_title") else "")
               + ("the PDF's title and author taken from \\title and \\author at the end "
                  f"of the preamble, which LaTeX's tagging takes from {counts['tag_own_title']}'s "
                  "own commands only at \\maketitle, which the book doesn't have, "
                  if counts.get("tag_own_title") else "")
               + ("memoir given LaTeX's own \\title and \\author to change, where LaTeX's "
                  "tagging's, which memoir's changes don't fit, stopped LaTeX at the book's "
                  "\\title (\"Extra \\endgroup\"), its footnote mark kept from hyperref's "
                  "changes for memoir, which stopped LaTeX at a note (\"No counter "
                  "'Hfootnote' defined\"), and its comma between marks in succession given to "
                  "LaTeX's footnote mark, which ran them together (\"12\" for \"1,2\"), "
                  if counts.get("tag_memoir_commands") else "")
               + (f"hyperref loaded in {counts['tag_hyperref']} document(s), for the PDF's "
                  "bookmarks, "
                  if counts.get("tag_hyperref") else "")
               + f"and {counts.get('tag_formulas', 0)} display formula(s) opening a "
               "paragraph in a center environment given \\leavevmode." if tagging else "")
            + (f" The formulas get no MathML: the book sets its fonts or symbols with "
               f"{counts['tag_math_kept']}, which unicode-math, which LaTeX makes MathML "
               "with, would replace." if tagging and counts.get("tag_math_kept") else "")
            + (" The formulas get no MathML, since latex_mathml is \"off\"."
               if tagging and counts.get("tag_math_off") else "")
            + (f" {counts['generated']} of them are in files the book's own build "
               "makes (beside an xfig source); building it again writes over them."
               if counts.get("generated") else "")
            + (f" {counts['pspicture']} pspicture(s) have no key for alt text and "
               "were left alone." if counts.get("pspicture") else ""))
        warn_stand_ins(target.name, [counts] + [c for _, _, c in others], "the copy")
        warn_own_contents(target.name, [counts] + [c for _, _, c in others], "the copy")
        warn_page_languages(target.name, counts, "the copy")
        if others:
            say(f"{target.name}: the book's other master(s) written too, "
                + "; ".join(f"{name}" + (f" with {only} file(s) only it reaches" if only
                                         else ", which reaches no file the others don't")
                            + f", {c.get('described', 0)} image(s) and drawing(s) given alt "
                            f"text and {c.get('decorative', 0)} marked artifact"
                            + babel_said_short(c) + babel_main_said_short(c)
                            for name, only, c in others)
                + (", each made to build with LaTeX's tagging as the book's is"
                   + ("; luatex85 loaded for LuaLaTeX in "
                      + ", ".join(name for name, _, c in others if c.get("tag_luatex85"))
                      + ", for a test for pdfTeX (\\ifx\\pdfoutput\\undefined) and "
                      "pdfTeX's commands"
                      if any(c.get("tag_luatex85") for _, _, c in others) else "")
                   if tagging else "") + ".")
        unplaced_warning(target.name, counts, paths, "the copy")
        written.extend(os.path.join(target.output_dir, f) for f in files)
        if tagging:
            written.extend(embed_figures(
                target, P(base).sources(), target.output_dir,
                list(outputs) + [P(base).media(latexsource.RENDERED)], "the copy"))
    others = sorted(f for f in os.listdir(P(base).sources()) if f.endswith(".adoc") and not f.startswith("."))
    if docs or pages or md_files or word_variants or not latex_parts:
        say(f"{target.name}: {len(docs) + word_variants} Word file(s), {pages} HTML page(s), "
            f"and {md_files} Markdown file(s) remediated"
            + (f", {copied_variants} of them a page's variant" if copied_variants else "")
            + ": "
            f"{totals.get('header_rows', 0)} table(s) given header rows and "
            f"{totals.get('header_columns', 0)} a header column from the sidecar, "
            f"{totals.get('captions', 0)} caption(s) added and "
            f"{totals.get('labels_joined', 0)} description(s) joined to a label, "
            f"{totals.get('described', 0)} image(s) described, "
            f"{totals.get('decorative', 0)} marked decorative, "
            f"{totals.get('links', 0)} link title(s), "
            f"{totals.get('replaced', 0)} link(s) given their replacement address, "
            f"the language set in {totals.get('language', 0)}"
            + (f" and given in place of the file's own in {totals['relanguaged']}"
               if totals.get("relanguaged") else "")
            + (f", {totals['equations_repaired']} Word equation(s) given the "
               f"characters they mean ({totals['equation_characters']} change(s))"
               if totals.get("equations_repaired") else "")
            + (f", {totals['text_equations']} equation(s) made of math typed as text"
               if totals.get("text_equations") else "")
            + (f", {totals['text_minus']} en dash(es) in text made a minus sign"
               if totals.get("text_minus") else "")
            + (f", {totals['equations_kept']} equation(s) kept as they were by the "
               "math-keep sidecar" if totals.get("equations_kept") else "")
            + (f", {totals['layout_tables']} table(s) marked as a layout table"
               if totals.get("layout_tables") else "")
            + (f", {totals['layout_undone']} layout table(s) made a data table"
               if totals.get("layout_undone") else "")
            + (f"; {totals['skipped']} table(s) skipped as changed since the pre-pass"
               if totals.get("skipped") else "")
            + ".")
    if totals.get("layout_unwritten"):
        say(f"{target.name}: {totals['layout_unwritten']} layout table decision(s) not "
            "written into the Word file: Word records nothing of a layout table.")
    if totals.get("text_equations_left"):
        say(f"{target.name}: {totals['text_equations_left']} equation(s) the pages make of "
            "math typed as text not written into the Word file: its runs there aren't "
            "what the filter read, or hold a field, a tracked change, a note, or a "
            "picture. They're in math-repaired.csv.")
    if totals.get("text_minus_left"):
        say(f"{target.name}: {totals['text_minus_left']} minus sign(s) the pages make of an "
            "en dash in text not written into the Word file: its runs there aren't what the "
            "filter read, or hold a field, a tracked change, or a text box; or it's in a "
            "picture's description, and the picture is in a note, or its description there "
            "isn't the page's. They're in math-repaired.csv.")
    if totals.get("captions_left"):
        say(f"{target.name}: {totals['captions_left']} table description(s) not written: "
            "the table, its caption, or the label paragraph beside it isn't what the filter "
            "saw.")
    if totals.get("captions_html"):
        say(f"{target.name}: {totals['captions_html']} table description(s) not written into "
            "a Markdown file: the table is written there in HTML, which the pages make "
            "tables of their own, as many as its header rows split it into, or none; or it "
            "comes after one whose tables couldn't be lined up with the file's.")
    if totals.get("undecided"):
        say(f"{target.name}: {totals['undecided']} table(s) left as they are, with only "
            "the census's guess; adopt their rows from the table_headers_new report "
            "to have them written.")
    if others:
        say(f"{target.name}: {len(others)} AsciiDoc source(s) left out; format source "
            "writes Word, HTML, and Markdown sources so far.")
    skipped = totals.get("images_skipped", 0) + totals.get("links_skipped", 0)
    if skipped:
        say(f"{target.name}: {skipped} Markdown image(s) or link(s) left as they are: the "
            "text doesn't hold them as many times as Pandoc reads them, as when the same "
            "syntax also appears inside code.")
    return written


def latex_page_languages(stems):
    """{page: language} for a LaTeX master's pages, as decided once for
    every target (LANGUAGES), that aren't the project's: its copy tags
    each in another language than the copy's in its own, and every other
    a file begins in the copy's (texremediate.page_languages_block), as
    the PDF from the pages marks each page in another than the book's
    (build-pdf.py's in_language). A page given the project's language is
    in the book's, which in the copy is the copy's own: its preamble's
    American English (babel's american, en-US) beside the project's
    default, en, had every page tagged en and warned of as another."""
    return {stem: LANGUAGES[stem].language for stem in stems
            if stem in LANGUAGES and LANGUAGES[stem].source != "project"}


def listed_languages(pages):
    """Pages as a message lists them: ch02 fr, ch03 es, the first six."""
    return ", ".join(f"{p} {lang}" for p, lang, *_ in pages[:6]) + (
        ", ..." if len(pages) > 6 else "")


def page_languages_said(counts):
    """The part of a LaTeX copy's message about its pages in a language of
    their own: tagged in it, or in a copy without tagging marked to be."""
    marked = counts.get("languages_marked") or []
    untagged = counts.get("languages_untagged") or []
    return ((f" {len(marked)} page(s) tagged in their own language as LaTeX reads them "
             f"({listed_languages(marked)})." if marked else "")
            + (f" {len(untagged)} page(s) marked in their own language "
               f"({listed_languages(untagged)}), which LaTeX tags where the copy is built "
               "with its tagging (tagging: \"on\")." if untagged else ""))


def babel_listed(found):
    """babel's commands for a passage's language, as a message lists
    them, each language's count, the most first: french 5, latin 2, the
    first six."""
    ordered = sorted(found.items(), key=lambda item: (-item[1], item[0]))
    return ", ".join(f"{name} {n}" for name, n in ordered[:6]) + (
        ", ..." if len(ordered) > 6 else "")


def babel_said(counts):
    """The part of a LaTeX copy's message about the book's own babel
    commands that set a passage's language (texremediate's BABEL_SETUP):
    each passage tagged in it, or in a copy without tagging marked to
    be."""
    marked = counts.get("babel_marked") or {}
    untagged = counts.get("babel_untagged") or {}
    return ((f" {sum(marked.values())} of babel's commands for a passage's language "
             f"({babel_listed(marked)}), each passage tagged in its language as LaTeX reads it, "
             "where babel or the table has a tag for it, and a \\selectlanguage's inside a "
             "paragraph from the next paragraph on." if marked else "")
            + (f" {sum(untagged.values())} of babel's commands for a passage's language "
               f"({babel_listed(untagged)}), each passage marked to be tagged in its language, "
               "which LaTeX does where the copy is built with its tagging (tagging: \"on\")."
               if untagged else ""))


def babel_main_said(counts):
    """The part of a tagged LaTeX copy's message about babel's main
    language, which babel takes from \\DocumentMetadata's lang where the
    book names none (texremediate's BABEL_MAIN): kept the book's, or left
    to the lang where the book's options don't say which it is."""
    if counts.get("tag_babel_main"):
        return (f", babel given main={counts['tag_babel_main']}, so its main language "
                "is the book's, which it takes from \\DocumentMetadata's lang otherwise")
    if counts.get("tag_babel_main_unknown"):
        return (", babel's main language left to \\DocumentMetadata's "
                f"lang={counts['tag_babel_main_unknown']}, which may not be the book's, "
                "since babel's options and the class's don't name it (main= would)")
    return ""


def babel_main_said_short(counts):
    """babel_main_said for a line of the book's other masters, which are
    given main= as the book is."""
    if counts.get("tag_babel_main"):
        return f", babel given main={counts['tag_babel_main']}"
    if counts.get("tag_babel_main_unknown"):
        return (", babel's main language left to \\DocumentMetadata's "
                f"lang={counts['tag_babel_main_unknown']}")
    return ""


def babel_said_short(counts):
    """babel_said for a line of the book's other masters."""
    found = counts.get("babel_marked") or counts.get("babel_untagged")
    if not found:
        return ""
    return (f", {sum(found.values())} of babel's commands for a passage's language, each "
            "passage " + ("tagged" if counts.get("babel_marked") else "marked to be tagged")
            + " in its language")


def warn_page_languages(name, counts, where):
    """The warnings for a LaTeX copy's pages in a language of their own
    that it can't mark (texremediate.page_languages_block); where: the
    copy, or the PDF built from it. The way to have the copy tag one is
    a file of its own: \\tagpdfsetup in the master where one begins, the
    first advice, is set back at its \\chapter by the block's hook for the
    master's own chapters (the third review)."""
    unmarked = counts.get("languages_unmarked") or []
    for why, said, remedy in (
            ("own", "the master's own text, before its first \\include or set between "
                    "them (a part or a chapter it sets itself), with no file of its own "
                    "for LaTeX's hooks around reading a file",
             "once it's a file the master \\include-s, its row in languages.csv named "
             "for that file"),
            ("named", "\\include-d by a name holding a macro, a brace, a comment, or a "
                      "parameter, which the copy can't name as LaTeX's hooks around "
                      "reading a file see it",
             "once the master names its file without one")):
        pages = [(p, lang) for p, lang, w in unmarked if w == why]
        if pages:
            say(f"WARNING: {name}: {len(pages)} page(s) in a language of their own ("
                + listed_languages(pages) + f") are {said}, so {where} has them in the "
                "book's language. pdf.from: pages builds a PDF with each in its own, and "
                f"{where} {'tags' if counts.get('languages_tagged') else 'marks'} one in "
                f"its own {remedy}.")


def warn_stand_ins(name, all_counts, where):
    """The warning for the packages a tagged copy doesn't load, which
    texremediate.tag counts as shims, from the counts of each master."""
    shimmed = []
    for counts in all_counts:
        shimmed += [n.strip() for n in (counts.get("tag_shims") or "").split(",")
                    if n.strip() and n.strip() not in shimmed]
    if shimmed:
        rated = [n for n in shimmed if n not in texremediate.SHIM_ANY_RATING]
        why = []
        if rated:
            why.append("the tagging project's status list rates "
                       + ("it" if len(rated) == 1 else "each")
                       + " currently incompatible or never to be supported")
        why += [f"{n}, or the emulation of it LaTeX's tagging loads in its place where it "
                "has one, stops on what books write with it, whatever the list rates it"
                for n in shimmed if n in texremediate.SHIM_ANY_RATING]
        say(f"WARNING: {name}: {where} loads none of "
            + ", ".join(shimmed) + ", since LaTeX's tagging can't build a tagged PDF "
            "with them or can't tag what they make (" + "; ".join(why) + "). Their commands "
            "are defined in the copy instead, to keep what the book says, not how it "
            "looks, so its PDF looks different from the book's own: "
            + texremediate.shim_changes(shimmed) + ".")


# What LaTeX's tagging does to a list of contents, figures, or tables a
# class sets with code of its own (texremediate.OWN_CONTENTS_CLASSES),
# measured with TeX Live 2026 (docs/latex.md, "A class's own contents").
OWN_CONTENTS = {
    "amsart": "in the tagged PDF, its entries are set from what LaTeX's headings write, "
              "which amsart's own lines don't expect, so a section's number falls under "
              "its title, veraPDF's PDF/UA-2 check fails on the list's structure, and "
              "with hyperref its entries aren't links; the list's heading, which LaTeX "
              "stopped on, is an unnumbered section in the copy",
    "amsbook": "in the tagged PDF, its entries are set from what LaTeX's headings write, "
               "which amsbook's own lines don't expect, so a chapter's \"Chapter 1.\" is "
               "gone and a section's number falls under its title, veraPDF's PDF/UA-2 "
               "check fails on the list's structure, the list's heading is tagged as a "
               "paragraph, and with hyperref its entries aren't links",
    "memoir": "in the tagged PDF, an entry's number, title, and page number run together "
              "in the text a screen reader gets, its dot leaders are read as text, and "
              "veraPDF's PDF/UA-2 check fails on the list's structure",
    "scrbook": "in the tagged PDF, its entries are marked as page decoration, so a screen "
               "reader skips the list",
}
OWN_CONTENTS["amsproc"] = OWN_CONTENTS["amsart"].replace("amsart", "amsproc")
OWN_CONTENTS["scrartcl"] = OWN_CONTENTS["scrreprt"] = OWN_CONTENTS["scrbook"]


def warn_own_contents(name, all_counts, where):
    """The warning for a list of contents, figures, or tables a class sets
    with code of its own, which LaTeX's tagging reaches only in part, from
    the counts of each master: once for each class."""
    said = []
    for counts in all_counts:
        for cls in (counts.get("tag_own_contents") or "").split(","):
            cls = cls.strip()
            if cls in OWN_CONTENTS and cls not in said:
                said.append(cls)
                say(f"WARNING: {name}: a list of contents, figures, or tables in {where} is "
                    f"set by {cls}'s own code, which LaTeX's tagging reaches only in part: "
                    f"{OWN_CONTENTS[cls]} (docs/latex.md, \"A class's own contents\").")


def embed_figures(target, root, out_root, skip, where):
    """The book's PDF figures under root that don't embed their fonts,
    written to out_root with them embedded (latexbuild.embed_figure_fonts),
    and said; skip: folders that aren't the book's. Returns the paths
    written."""
    import latexbuild
    names = latexbuild.figure_pdfs(root, skip)
    if not names:
        return []
    try:
        import pypdf  # noqa: F401
    except ImportError:
        say(f"{target.name}: pypdf isn't installed, so the book's {len(names)} PDF file(s) "
            "weren't checked for fonts they don't embed, which PDF/UA requires.")
        return []
    written, failed, tool = latexbuild.embed_figure_fonts(root, out_root, names,
                                                          EMBEDDED_FIGURES)
    if written:
        say(f"{target.name}: {len(written)} of the book's PDF figures written in {where} "
            "with their fonts embedded ("
            + ("Ghostscript" if tool == "gs" else "poppler's pdftocairo")
            + "), which PDF/UA requires; they drew text with fonts they didn't embed, "
            "as R's pdf() device leaves out Helvetica.")
    if failed:
        say(f"WARNING: {target.name}: {len(failed)} PDF figure(s) draw text with fonts they "
            "don't embed, which PDF/UA requires, and "
            + ("neither Ghostscript nor poppler's pdftocairo is installed to embed them"
               if tool is None else "couldn't be written with them embedded")
            + ": " + ", ".join(failed[:5]) + (", ..." if len(failed) > 5 else "") + ".")
    return [os.path.join(out_root, n) for n in written]


def merge_counts(totals, counts):
    """counts added into totals, for a book of several documents: numbers
    summed, {name: number} merged and summed, lists and comma-separated
    names joined without repeats."""
    for key, value in counts.items():
        if isinstance(value, bool) or isinstance(value, (int, float)):
            totals[key] = totals.get(key, 0) + value
        elif isinstance(value, dict):
            merged = dict(totals.get(key) or {})
            for name, n in value.items():
                merged[name] = merged.get(name, 0) + n
            totals[key] = merged
        elif isinstance(value, (list, tuple)):
            totals[key] = sorted(set(totals.get(key) or []) | set(value))
        elif isinstance(value, str):
            names = [n.strip() for n in ((totals.get(key) or "") + "," + value).split(",")
                     if n.strip()]
            totals[key] = ", ".join(dict.fromkeys(names))
    return totals


def enumitem_message(found):
    """The part of a tagged copy's message about the enumitem settings
    LaTeX's tagging's emulation of enumitem lacks (texremediate
    .enumitem_settings), ending in ", ", or "" when the book uses none."""
    if not found:
        return ""
    parts = []
    defaults = [f"{k} ({found[k]})" for k in texremediate.ENUMITEM_DEFAULTS if found.get(k)]
    if defaults:
        parts.append(", ".join(defaults) + " laid out by its defaults")
    earlier = [f"{k} ({found[k]})" for k in texremediate.ENUMITEM_EARLIER if found.get(k)]
    if earlier:
        parts.append(", ".join(earlier) + " laid out by its defaults or left out with LaTeX "
                     "2026-06-01, whose emulation lacks them, and by the emulation itself "
                     "with 2026-11-01")
    resumed = sum(found.get(k, 0) for k in ("resume", "resume*"))
    if resumed:
        parts.append(f"resume ({resumed}) continuing the numbering")
    left_out = [f"{k} ({found[k]})" for k in texremediate.ENUMITEM_LEFT_OUT if found.get(k)]
    if left_out:
        parts.append(", ".join(left_out) + " left out")
    return (f"{sum(found.values())} list setting(s) taken that the emulation of enumitem "
            "LaTeX's tagging uses lacks, so the lists build (" + "; ".join(parts) + "), ")


def unplaced_warning(name, counts, paths, where):
    """The alt text decisions a LaTeX copy couldn't write, named
    (texremediate.remediate's unplaced_keys); where says what lacks them:
    the copy, or the PDF built from it."""
    if not counts.get("unplaced"):
        return
    keys = counts["unplaced_keys"]
    say(f"WARNING: {name}: {counts['unplaced']} image(s) and drawing(s) with alt text in "
        f"{os.path.basename(paths['image_alt'] or 'image-alt.csv')} didn't get it in "
        f"{where}: " + ", ".join(keys[:5]) + (", ..." if len(keys) > 5 else "")
        + ". The copy writes alt text at each \\includegraphics, drawing, and call "
        "of a macro the book defines around one image; these are reached another "
        "way (a macro it can't follow), are in a caption or heading, which LaTeX "
        "writes to a file and reads back, or come through a macro that sets alt "
        "text of its own. The pages have their alt text; the LaTeX needs it "
        "written in by hand.")


UNDEFINED = re.compile(r"(Reference|Citation) `([^']+)' on page \d+ undefined")
# texremediate.BABEL_SETUP's warning for a language of babel's with no tag,
# its name on the warning's first line, the words after it on that line
# or the next, as LaTeX breaks a warning's lines.
BABEL_UNTAGGED = re.compile(r"Package TIQ Warning: babel's language (\S+)\s+(?:\(TIQ\)\s+)?has"
                            r"\s+(?:\(TIQ\)\s+)?no\b")


def pdf_env():
    """The environment build-pdf.py runs in: this one, and, set here and
    never inherited, a LaTeX book's own colors, which its formulas can name (BOOK_LATEX_COLORS), and the
    layout its preamble gives its pages, as Pandoc's variables
    (BOOK_LATEX_LAYOUT, JSON, {} when it gives none, which keeps the
    default page from a LaTeX book)."""
    env = dict(os.environ)
    # Neither is taken from whatever the run was started with: a book of
    # another source has none, and build-pdf.py reads the layout's being
    # there as a LaTeX book.
    env.pop("BOOK_LATEX_COLORS", None)
    env.pop("BOOK_LATEX_LAYOUT", None)
    if LATEX_COLORS:
        # A statement a line, as build-pdf.py reads them.
        env["BOOK_LATEX_COLORS"] = "\n".join(" ".join(c.split()) for c in LATEX_COLORS)
    if LATEX_BOOK:
        env["BOOK_LATEX_LAYOUT"] = json.dumps(LATEX_LAYOUT)
    return env


def latex_book_pdf(target, base, latex_parts, paths, work, language, project, targets):
    """A LaTeX book's PDF, built by LaTeX from the book's own files
    (pdf.from: book): the book's folder copied, the files its master
    reaches written over the copy as a source target with tagging on
    writes them, with the census's header guesses declared beside a
    person's decisions, as the pages have them, and latexmk run with
    LuaLaTeX. A book of several documents (latex.main's list) gets a PDF
    for each, named as its page is, built side by side. latex_parts:
    [(master, its pages)]. Returns the PDFs' paths; a failed build stops
    the run, with LaTeX's first errors, once every document has been
    tried."""
    import concurrent.futures
    import latexbuild
    import latexsource
    standards = [str(s).strip().lower() for s in (target["pdf.standard"] or []) if str(s).strip()]
    if "ua-2" not in standards or any(s.startswith("ua-1") for s in standards):
        die(f"The PDF for target {target.name} is built from the book's own LaTeX "
            "(pdf.from: book), which claims PDF/UA-2, and pdf.standard asks for "
            f"{', '.join(standards) or 'none'}. pdf.from: pages builds it from the "
            "converted pages, which can claim the others.")
    for program in ("latexmk", latexbuild.ENGINE):
        if shutil.which(program) is None:
            die(f"{program} is not on the path, and the PDF for target {target.name} "
                "is built from the book's own LaTeX with it (pdf.from: book; see "
                "docs/installation.md). pdf.from: pages builds it from the converted "
                "pages instead.")
    problem = latexbuild.latex_problem(say)
    if problem:
        die(problem)

    # The book's folder, but not what this run writes into it.
    build = os.path.join(work, f"pdf-{target.name}")
    if os.path.isdir(build):
        shutil.rmtree(build)
    outputs = {os.path.abspath(t.output_dir) for t in targets} | {
        os.path.abspath(P(base).media(latexsource.RENDERED))}

    # A dot file or folder isn't the book's to build from (a version
    # control folder, an operating system's own files), and neither is a
    # latexmkrc, in any folder, which latexmk runs as Perl, unless
    # --trust-latexmkrc says the book's own is wanted; latexmk is given -norc
    # besides, so it reads none of the rc files it would look for. A link
    # among the sources leads inside them, or the run has stopped
    # (projectpaths.outside_links), and the copy's lead to its own files.
    rc = latexmkrc_files(P(base).sources())
    if rc and not LATEXMKRC:
        say(f"NOTE: src/{PART}/{rc[0]} isn't read: latexmk would run it as a program. "
            "--trust-latexmkrc builds the book with it, for a book of your own.")

    def leave_out(directory, names):
        return [n for n in names
                if (n.startswith(".") and not (n in LATEXMKRC_NAMES and LATEXMKRC))
                or (n in LATEXMKRC_NAMES and not LATEXMKRC) or n == "__MACOSX"
                or os.path.abspath(os.path.join(directory, n)) in outputs]
    shutil.copytree(P(base).sources(), build, ignore=leave_out, symlinks=True)
    projectpaths.links_in_copy(P(base).sources(), build)

    resolved_html = {}
    html_json = os.path.join(work, "table-headers-html.json")
    if os.path.exists(html_json):
        with open(html_json, encoding="utf-8") as fh:
            resolved_html = json.load(fh)
    definitions = None
    macros_path = P(base).named(LATEX_MACROS, setting="latex.macros") if LATEX_MACROS else ""
    if os.path.isfile(macros_path):
        definitions = latexsource.read_text(macros_path)
    alts = htmlremediate.alt_rows(paths["image_alt"])
    counts, written_files = {}, set()
    for master, stems in latex_parts:
        files, _ = latexsource.reached(base, master)
        # What the pages have: a person's header decision, or the census's guess.
        headers = {e["latex"]: e["headers"] for stem in stems
                   for e in resolved_html.get(stem, []) if e.get("latex") and e.get("headers")}
        seen = set()
        for stem in stems:
            page = P(base).raw(stem)
            if os.path.exists(page):
                seen.update(os.path.splitext(ref)[0] for ref in media_references(page))
        merge_counts(counts, texremediate.remediate(
            base, build, master, files, alts, tagging=True, language=language,
            headers=headers, definitions=definitions, definitions_name=LATEX_MACROS,
            seen=seen, standard=standards, written=written_files,
            picture_paths=str(target["picture_paths"]) == "on",
            page_languages=latex_page_languages(stems), book_language=project["language"],
            page_files=LATEX_PAGE_FILES.get(master)))
        written_files.update(files)
    counts["unplaced"] = len(counts.get("unplaced_keys", []))
    warn_stand_ins(target.name, [counts], "the copy LaTeX builds")
    warn_own_contents(target.name, [counts], "the copy LaTeX builds")
    warn_page_languages(target.name, counts, "the PDF")
    left = counts.get("includeonly_left") or []
    if left:
        say(f"WARNING: {target.name}: the master's \\includeonly leaves {len(left)} of the "
            "pages out of the PDF LaTeX builds from the book's own files ("
            + ", ".join(left[:6]) + (", ..." if len(left) > 6 else "") + "), which the "
            "other targets have, since Pandoc's reader reads every \\include. Take "
            "\\includeonly out of the master for a PDF of the whole book, or build it from "
            "the pages (pdf.from: pages).")
    if counts.get("tag_babel_main_unknown"):
        say(f"{target.name}: {babel_main_said(counts)[2:]}.")
    # The cover, in the copy of each master (lib/coverpage.py).
    try:
        cover = coverpage.read(target, P(base), project["title"])
    except coverpage.Unusable as exc:
        die(str(exc))
    for problem in coverpage.problems(cover) if cover else ():
        say(f"WARNING: {target.name}: {problem}")
    for master, _ in latex_parts if cover else ():
        if not coverpage.add_to_master(os.path.join(build, master), cover):
            say(f"WARNING: {target.name}: {master} has no \\begin{{document}}, so its PDF has "
                "no cover.")
    # The book's PDF figures with their fonts embedded, in the copy LaTeX
    # builds, where the output folders aren't.
    embed_figures(target, build, build, (), "the copy LaTeX builds")

    # LuaTeX's random numbers seeded as the Pandoc route's are: tagpdf
    # names its namespace with them, so an unseeded PDF differs from one
    # build to the next.
    seed_rc = latexbuild.latexmk_seed_rc(os.path.join(work, f"pdf-{target.name}-seed.rc"),
                                         latexbuild.latex_seed(project, target.name))
    # Each LaTeX run's list of what it opened, gathered by a hook of
    # latexmk's into a file outside the copy, as each run writes its own
    # afresh (texreads.Runs).
    runs_rc = latexbuild.latexmk_runs_rc(os.path.join(work, f"pdf-{target.name}-runs.rc"))

    def one(master):
        folder = os.path.join(build, os.path.dirname(master))
        # The PDF and the log where they're looked for, whatever the book's
        # .latexmkrc says ($out_dir); the command line wins over it.
        # -recorder (latexmk's default, which the book's own rc file could
        # turn off): LaTeX's list of the files it opened, checked after.
        # -norc, so latexmk reads no rc file of its own finding (the book's,
        # the user's, or the system's), only those -r names. With
        # --trust-latexmkrc, the book's own beside the master, the one latexmk
        # would have found there, is read first, where latexmk would have
        # read it, so the options after it win over it as they did. The
        # master given as ./name, so a name beginning with - isn't taken
        # for an option.
        own = [n for n in LATEXMKRC_NAMES if os.path.isfile(os.path.join(folder, n))]
        command = (["latexmk", "-norc"] + (["-r", own[0]] if LATEXMKRC and own else [])
                   + ["-lualatex", texreads.RECORDER, "-outdir=.", "-auxdir=.",
                      "-interaction=nonstopmode", "-halt-on-error", "-file-line-error",
                      "-r", seed_rc, "-r", runs_rc, "./" + os.path.basename(master)])
        if TRACE:
            say("+ (in a copy of the book) " + " ".join(shell_quote(c) for c in command))
        gathered = projectpaths.mkdtemp(prefix=f"pdf-{target.name}-runs-", dir=work)
        listed = os.path.join(gathered, "runs.fls")
        result = subprocess.run(command, cwd=folder, capture_output=True, text=True,
                                errors="replace", stdin=subprocess.DEVNULL,
                                env=dict(os.environ, **{latexbuild.RUNS_VARIABLE: listed}))
        stem = os.path.splitext(os.path.basename(master))[0]
        log_path = os.path.join(folder, stem + ".log")
        log = latexsource.read_text(log_path) if os.path.exists(log_path) else ""
        pdf = os.path.join(folder, stem + ".pdf")
        ok = result.returncode == 0 and latexbuild.whole_pdf(pdf)
        if ok:
            runs, fls = texreads.Runs(), os.path.join(folder, stem + ".fls")
            if os.path.isfile(listed):
                runs.add(listed, fls)
            else:
                # A latexmk without hooks: the last run's list alone.
                runs.add(fls)
                say(f"NOTE: {target.name}: this latexmk has no hooks (add_hook), so only "
                    f"LaTeX's last run's list of the files it opened is checked for {master}, "
                    "not an earlier run's. A newer latexmk (TeX Live's) checks every run's.")
            outside = runs.outside(texreads.rule(P(base), also=[build, work]))
            if outside:
                refused[master] = texreads.recorder_stop(
                    outside, lambda path: texreads.shown(P(base).top(), path),
                    f"the PDF for target {target.name}", part=PART)
                shutil.rmtree(gathered, ignore_errors=True)
                return master, False, pdf, log or result.stdout
            if projectpaths.builds_beside():
                import texrecord
                key = target.name if len(latex_parts) == 1 else f"{target.name} ({master})"
                try:
                    texrecord.write(base, key, runs.write(os.path.join(gathered, "every.fls")),
                                    pdf, log, latexbuild.ENGINE)
                except OSError as exc:
                    say(f"NOTE: the build record won't say what LaTeX built {key} with: {exc}.")
        shutil.rmtree(gathered, ignore_errors=True)
        if not ok:
            # What latexmk itself said last, for a build that stopped with
            # no error in LaTeX's log (LuaLaTeX ended by the system, a file
            # latexmk couldn't write, a PDF cut short): the log alone gave
            # no reason then.
            stopped[master] = (result.returncode, [
                line for line in (result.stderr + "\n" + result.stdout).split("\n")
                if line.strip()][:LATEXMK_SAID])
        return master, ok, pdf, log or result.stdout

    stopped, refused = {}, {}
    masters = [m for m, _ in latex_parts]
    workers = LIMITS.latex_jobs(len(masters))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, masters))
    failed = [(m, log) for m, ok, _, log in results if not ok]
    for master, log in failed:
        if master in refused:
            say(refused[master])
            continue
        if len(masters) > 1:
            say(f"LaTeX stopped on {master}:")
        errors = latexbuild.first_errors(log)
        for error in errors:
            say(error)
        if not errors and master in stopped:
            status, last = stopped[master]
            say(projectpaths.lines(
                f"LaTeX's log has no error for {master}; "
                + (f"latexmk ended with status {status}" if status else
                   "latexmk ended with no error, and LaTeX left its PDF cut short, or made none")
                + (", saying:" if last else " and said nothing."),
                *("  " + line for line in last)))
        for advice in latexbuild.failure_advice(log):
            say(advice)

    os.makedirs(target.output_dir, exist_ok=True)
    written, pages, unnamed, missing, unresolved = [], 0, 0, {}, {"reference": [], "citation": []}
    untagged, cff2 = [], []
    for master, ok, pdf, log in results:
        if not ok:
            continue
        # A language of babel's with no tag, which its passages aren't
        # tagged in (texremediate.BABEL_SETUP's warning).
        for language in BABEL_UNTAGGED.findall(log):
            if language not in untagged:
                untagged.append(language)
        cff2 += [face for face in latexbuild.cff2_faces(log) if face not in cff2]
        # What LaTeX couldn't resolve, which the PDF prints as ?? or [?].
        for kind, name in UNDEFINED.findall(log):
            if name not in unresolved[kind.lower()]:
                unresolved[kind.lower()].append(name)
        if len(masters) == 1:
            name = str(target["filename"] or "").strip() or \
                str(project.get("identifier") or target.name)
            if not name.lower().endswith(".pdf"):
                name += ".pdf"
        else:
            name = safe_stem(os.path.splitext(os.path.basename(master))[0]) + ".pdf"
        out_path = os.path.join(target.output_dir, name)
        shutil.copyfile(pdf, out_path)
        # Built in a copy of the book in a temporary folder, which LuaTeX's
        # ID takes in.
        latexbuild.steady_id(out_path)
        written.append(out_path)
        pages += latexbuild.pages_written(log) or 0
        unnamed += log.count("Alternative text for graphic is missing")
        for character, n in latexbuild.missing_characters(log.split("\n"))[0].items():
            missing[character] = missing.get(character, 0) + n
    if missing:
        say(latexbuild.missing_warning(
            missing, "A font that has them, chosen in the book's preamble, would "
            "draw them."))
    if cff2:
        say(latexbuild.cff2_warning(cff2, "Choose one in the book's preamble."))
    if unresolved["reference"] or unresolved["citation"]:
        refs, cites = unresolved["reference"], unresolved["citation"]
        say(f"WARNING: LaTeX couldn't resolve {len(refs)} reference(s) and {len(cites)} "
            "citation(s), which the PDF prints as ?? and [?]: "
            + "; ".join(part for part in (
                ", ".join(refs[:5]) + (", ..." if len(refs) > 5 else "") if refs else "",
                "cited " + ", ".join(cites[:5]) + (", ..." if len(cites) > 5 else "")
                if cites else "") if part)
            + ". A label the book doesn't define, or a bibliography file that isn't "
            "beside it, would; the book's own build prints them the same way.")
    if untagged:
        say(f"WARNING: {target.name}: babel has no language tag for "
            + ", ".join(untagged[:5]) + (", ..." if len(untagged) > 5 else "")
            + ", so the PDF has the passages the book's babel commands put in "
            + ("it" if len(untagged) == 1 else "them") + " in the language around them. "
            "babel takes a language's tag from the locale it loads the language from: "
            "the name of one of babel's own locales, or one imported for it "
            "(\\babelprovide[import=...]), would give it one.")
    if written:
        say((f"Wrote {projectpaths.placed(written[0])}: " if len(masters) == 1 else
             f"Wrote {len(written)} PDF(s) in {target.place}, one for each of the "
             "book's documents, named as its page is: ")
            + (f"{pages} page(s){' in all' if len(masters) > 1 else ''}, " if pages else "")
            + "built by LaTeX from the book's own files, made to build with LaTeX's "
            f"tagging as a source target would make them: {counts.get('described', 0)} "
            f"image(s) and drawing(s) with alt text and {counts.get('decorative', 0)} "
            f"marked artifact, {counts.get('header_rows', 0)} table(s) with a header row "
            f"and {counts.get('header_columns', 0)} with a header column declared, a "
            "person's or the census's, "
            + (f"{len(counts['languages_marked'])} page(s) tagged in their own language ("
               + listed_languages(counts["languages_marked"]) + "), "
               if counts.get("languages_marked") else "")
            + (f"{sum(counts['babel_marked'].values())} of babel's commands for a passage's "
               f"language ({babel_listed(counts['babel_marked'])}), each passage tagged in its "
               "language where babel or the table has a tag for it, and a \\selectlanguage's "
               "inside a paragraph from the next paragraph on, "
               if counts.get("babel_marked") else "")
            + (f"{counts['layout_tables']} layout table(s) tagged as a division of "
               "paragraphs, " if counts.get("layout_tables") else "")
            + ("each formula with its MathML, " if counts.get("tag_math") or
               counts.get("tag_math_setup") else "")
            + ("cancel set to draw with pict2e, so a term struck out is drawn with "
               "paths, not a font's glyphs, " if counts.get("tag_cancel") else "")
            + ("its drawings in picture mode drawn with paths by pict2e, not a font's "
               "glyphs (picture_paths), " if counts.get("tag_picture") else "")
            + ("a list's item's label kept beside the code that opens the item, "
               if counts.get("tag_code_label") else "")
            + ("a block of code's lines a line each to a reader of PDF 1.7, "
               if counts.get("tag_code_lines") else "")
            + ("a heading's \\foreignlanguage titled by its words alone, "
               if counts.get("tag_foreign_titles") else "")
            + ("a character written as a command that character in a description or a title, "
               if counts.get("tag_named_characters") else "")
            + ("a space between a line break's two lines in the text a screen reader "
               "gets, " if counts.get("tag_line_breaks") else "")
            + ("a space between a part's or a chapter's number and its title in the text "
               "a screen reader gets, " if counts.get("tag_heading_lines") else "")
            + ("a space between a contents entry's number, its title, and its page "
               "number in the text a screen reader gets, "
               if counts.get("tag_contents_spaces") else "")
            + ("a space for each \\enspace in the text a screen reader gets, "
               if counts.get("tag_en_spaces") else "")
            + ("one number for a note's mark in a caption, "
               if counts.get("tag_caption_notes") else "")
            + ("amsbook's lists of contents, figures, and tables starting their pages "
               "as amsbook starts them, " if counts.get("tag_list_chapters") else "")
            + ("its lists of contents, figures, and tables headed as unnumbered "
               "sections, " if counts.get("tag_list_headings") else "")
            + ("its title and author in the PDF taken from \\title and \\author, which "
               f"{counts['tag_own_title']}'s own commands don't give LaTeX's tagging, "
               if counts.get("tag_own_title") else "")
            + ("memoir's \\title, \\author, and footnote marks made to build with LaTeX's "
               "tagging, its marks in succession a comma apart, "
               if counts.get("tag_memoir_commands") else "")
            + ("its figures and tables tagged where the text has them, "
               if counts.get("tag_floats") else "")
            + (f"{counts['tag_boxes']} table(s) of one column of prose tagged as a "
               "division, "
               if counts.get("tag_boxes") else "")
            + enumitem_message(counts.get("tag_enumitem"))
            + f"and {unnamed} figure(s) LaTeX gave a placeholder for alt text, which "
            "image-alt.csv can describe.")
    if failed:
        die((f"The PDF for target {target.name} wasn't built" if len(masters) == 1 else
             f"{len(failed)} of the {len(masters)} PDFs for target {target.name} weren't "
             "built (" + ", ".join(m for m, _ in failed[:4])
             + (", ..." if len(failed) > 4 else "") + ")")
            + (": LaTeX read files outside the part, as said above."
               if all(m in refused for m, _ in failed) else
               ": LaTeX stopped on the book's own files, made to build with LaTeX's "
               "tagging. A book can need changes of its own to build that way "
               "(docs/latex.md says which the copy makes); pdf.from: pages builds the "
               "PDF from the converted pages instead."))
    unplaced_warning(target.name, counts, paths, "the PDF")
    return written


# What a production statement's paragraphs begin with (lib/colophon.py),
# by which a colophon a deck holds, from a target's output made the deck,
# is found when the deck is read.
COLOPHON_STARTS = ("Made with TextbookImprover", "Built from the inputs of the release",
                   "A draft, not a release, built from the inputs",
                   "Of the text added to make this book accessible",
                   "None of the text added to make this book accessible")
COLOPHON_TITLES = ("Colophon", "Credits")
DECK_COLOPHON_TITLE = "Colophon"
# {(target, deck page's stem): its intermediate with the colophon}, for a
# target whose slides.colophon is on (deck_colophons).
DECK_COLOPHON_PAGES = {}


def deck_intermediate(target, stem):
    """The intermediate a deck's writer reads for a target: the copy with
    its colophon where the target asks for one, else the page's own."""
    return DECK_COLOPHON_PAGES.get((target.name, stem)) or os.path.join(
        target.pages_dir, stem + INTERMEDIATE)


def say_not_played(target, stems):
    """A word of the decks' videos and sounds, where a deck's PDF has each
    one's description in its place."""
    decks = []
    for stem in stems:
        with open(deck_intermediate(target, stem), encoding="utf-8") as fh:
            decks.append(json.load(fh).get("blocks"))
    said = players.not_played(decks, target.name)
    if said:
        say(said)


def _plain_text(node):
    if isinstance(node, list):
        return "".join(_plain_text(n) for n in node)
    if not isinstance(node, dict):
        return ""
    kind = node.get("t")
    if kind == "Str":
        return node.get("c", "")
    if kind in ("Space", "SoftBreak", "LineBreak"):
        return " "
    content = node.get("c")
    if kind in ("Link", "Span", "Image"):
        return _plain_text(content[1] if kind != "Span" else content[1])
    if kind in ("Quoted", "Cite"):
        return _plain_text(content[1] if kind == "Quoted" else content[1])
    return _plain_text(content) if isinstance(content, list) else ""


def _is_statement(block):
    """Whether a block is a production statement's paragraph, or its div."""
    if block.get("t") == "Div":
        classes = block["c"][0][1]
        if "oer-colophon" in classes:
            return True
        inner = block["c"][1]
        return bool(inner) and all(_is_statement(b) for b in inner)
    if block.get("t") in ("Para", "Plain"):
        return " ".join(_plain_text(block["c"]).split()).startswith(COLOPHON_STARTS)
    return False


def strip_deck_colophon(doc):
    """A deck's blocks without the colophon a target wrote into it, as a
    deck made from a target's output holds one: each production
    statement's paragraph or div taken out, and a slide titled Colophon
    or Credits that held only them taken out with its title. Returns
    whether anything went."""
    blocks = doc.get("blocks", [])
    kept, removed = [], False
    for block in blocks:
        if isinstance(block, dict) and _is_statement(block):
            removed = True
            continue
        kept.append(block)
    if not removed:
        return False
    out = []
    for i, block in enumerate(kept):
        if block.get("t") == "Header" and " ".join(
                _plain_text(block["c"][2]).split()) in COLOPHON_TITLES:
            following = kept[i + 1] if i + 1 < len(kept) else None
            if following is None or (following.get("t") == "Header"
                                     and following["c"][0] <= block["c"][0]):
                continue            # left empty by the statement's going
        out.append(block)
    doc["blocks"] = out
    return True


def strip_deck_colophons(pages_by_dir):
    """The decks a colophon was found in and taken out of, as they're
    read (strip_deck_colophon), every target's pages, said once."""
    found = set()
    for pages in pages_by_dir.values():
        for page in pages:
            with open(page, encoding="utf-8") as fh:
                doc = json.load(fh)
            if strip_deck_colophon(doc):
                with open(page, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh, ensure_ascii=False)
                found.add(os.path.basename(page)[:-len(INTERMEDIATE)])
    if found:
        say(f"NOTE: {len(found)} deck(s) held a colophon from an earlier build "
            f"({', '.join(sorted(found)[:4])}" + (", ..." if len(found) > 4 else "")
            + "), taken out as they were read; a target's slides.colophon writes a new one.")


def deck_colophons(target, pages, project, work, decks):
    """For a target whose slides.colophon is on or review, each deck's
    last page given the colophon (DECK_COLOPHON_PAGES), as a copy in the
    run's work folder: the production statement, with the review counts
    for review, at the end of its credits slide where it ends with one,
    else on a slide of its own titled Colophon at its slide level, marked
    English where the deck isn't. A split deck's last page is its last in
    the part's order. Returns the pages for the target, the copies in
    their pages' places."""
    import colophon
    asked = str(target["slides.colophon"] or "off")
    stems = [os.path.basename(p)[:-len(INTERMEDIATE)] for p in pages]
    order = [s for s in flatten_pages(unsaid_tree(project, pages)[0]) if s in stems]
    order += [s for s in stems if s not in order]
    last = {}
    for stem in order:
        deck = max((d for d in decks if stem == d or stem.startswith(d + "--")), key=len,
                   default=stem)
        last[deck] = stem
    made = colophon.this_run()
    folder = os.path.join(work, "deck-colophon", target.name)
    os.makedirs(folder, exist_ok=True)
    by_stem = dict(zip(stems, pages))
    out = list(pages)
    for stem in last.values():
        with open(by_stem[stem], encoding="utf-8") as fh:
            doc = json.load(fh)
        meta = doc.get("meta", {})
        language = meta_text(meta, "lang") or str(project.get("language") or "")
        attributes = [] if language.lower().split("-")[0] == "en" else [["lang", "en"]]
        statement = colophon.production(*made, review=list(REVIEW_COUNTS)
                                        if asked == "review" else None)
        added = [{"t": "Div", "c": [["", [], attributes], [statement]]}] if attributes \
            else [statement]
        blocks = doc.get("blocks", [])
        headings = [b for b in blocks if b.get("t") == "Header"]
        credited = headings and "oer-credits" in (headings[-1]["c"][1][0],
                                                  *headings[-1]["c"][1][1])
        level = meta_text(meta, "deck-slide-level")
        if not credited and level.isdigit():
            level = int(level)
            heading = [{"t": "HorizontalRule"}] if level < 1 else []
            heading.append({"t": "Header", "c": [max(level, 1), [
                "oer-deck-colophon", ["oer-deck-colophon"], attributes],
                [{"t": "Str", "c": DECK_COLOPHON_TITLE}]]})
            added = heading + added
        doc["blocks"] = blocks + added
        copy = os.path.join(folder, stem + INTERMEDIATE)
        with open(copy, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False)
        DECK_COLOPHON_PAGES[(target.name, stem)] = copy
        out[out.index(by_stem[stem])] = copy
    return out


def deck_footers(target, stems):
    """{deck: the text of each of its slides' footer} for a target whose
    slides.license_footer is on, each deck's license (DECK_LICENSES), and
    none for one that's off. A deck with no license gets no footer, which
    the run notes."""
    if not target["slides.license_footer"]:
        return {}
    footers = {stem: DECK_LICENSES.get(stem, "") for stem in stems}
    bare = sorted(stem for stem, text in footers.items() if not text)
    if bare:
        say(f"NOTE: slides.license_footer is on for target {target.name}, but "
            f"{len(bare)} deck(s) have no license to show ({', '.join(bare[:4])}"
            + (", ..." if len(bare) > 4 else "") + "): project.license, or a licenses "
            "entry naming the deck, gives one.")
    return {stem: text for stem, text in footers.items() if text}


def deck_pdfs(target, stems, names, base, language):
    """Each deck's PDF, through ltx-talk (decks.build_pdf), built side by
    side, a PDF per deck named as its page is: stems are the decks' pages,
    names their source files, which title a PDF whose deck has no title.
    Returns the PDFs' paths; a deck LaTeX stopped on stops the run, with
    LaTeX's first errors, once every deck has been tried."""
    import concurrent.futures
    import decks as decklib
    import latexbuild
    import pdfretag
    ratio = str(target["slides.aspect_ratio"] or "auto").strip()
    if ratio != "auto" and not decklib.RATIO.match(ratio):
        die(f"slides.aspect_ratio is {ratio!r} for target {target.name}; it's auto, or a "
            "width and a height with a colon between them, as 16:9 or 4:3.")
    if shutil.which("rsvg-convert") is None:
        shown = []
        for stem in stems:
            with open(deck_intermediate(target, stem), encoding="utf-8") as fh:
                svgs = decklib.svg_images(json.load(fh))
            if svgs:
                shown.append((stem, svgs[0]))
        if shown:
            die(f"{len(shown)} deck(s) show SVG images ({shown[0][1]} in {shown[0][0]} "
                "first), and a deck's PDF needs rsvg-convert to turn them into PDF: sudo "
                "apt install librsvg2-bin (see docs/installation.md).")
    problem = decklib.ltx_talk_problem()
    if problem:
        die(problem)
    if str(target["pdf.metadata"] or "").strip():
        say(f"NOTE: pdf.metadata isn't read for decks (target {target.name}): a deck's "
            "PDF is written with the template of its own, ltx-talk.latex, and the deck's "
            "YAML.")
    say_not_played(target, stems)
    standards = [str(s).strip() for s in (target["pdf.standard"] or []) if str(s).strip()]
    # footnote-code.lua before deck-pdf.lua, which moves footnotes' texts
    # where it would no longer find them; deck-pdf.lua before pdf-target.lua,
    # which writes a table in a table's cell as LaTeX, its footnotes too,
    # where deck-pdf.lua counts them.
    filters = [TARGET_FILTER, FOOTNOTE_CODE_FILTER, DECK_PDF_FILTER, PDF_TARGET_FILTER]
    # The captions settings' words, which tell pdf-target.lua a caption
    # that carries its own label, as for a book's PDF.
    env = dict(os.environ, TARGET_NAME=target.name, TARGET_AUDIENCE=audience_env(target), TITLE_BLOCK=str(target["title_block"]),
               DOWNSAMPLED=DOWNSAMPLED.get(target.name, ""),
               **latexbuild.label_prefixes(target.resolved), **players.labels(target))
    # A deck's tables are counted in characters, and its LaTeX says
    # nothing of it (pdf-target.lua's counted).
    env.pop("OER_MEASURES", None)
    os.makedirs(target.output_dir, exist_ok=True)
    footers = deck_footers(target, stems)

    def one(stem):
        return stem, decklib.build_pdf(
            deck_intermediate(target, stem), base,
            os.path.join(target.output_dir, stem + ".pdf"),
            template=DECK_TEMPLATE, filters=filters, language=language,
            standards=standards or ["ua-2"], ua1_math=str(target["pdf.ua1_math"]),
            ratio=ratio, title=os.path.splitext(os.path.basename(names.get(stem, stem)))[0],
            repair_captions=bool(target["pdf.repair_captions"]),
            remove_empty_paragraphs=bool(target["pdf.remove_empty_paragraphs"]), env=env,
            trace=(lambda c: say("+ " + " ".join(shell_quote(p) for p in c[:12]) + " ..."))
            if TRACE else None, picture_paths=str(target["picture_paths"]) == "on",
            code_wrap=target["code_wrap"], footer=footers.get(stem, ""),
            record=f"{target.name} ({stem})", trust=TRUST)

    workers = LIMITS.latex_jobs(len(stems))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, stems))
    for stem, result in results:
        if result.get("unrecorded"):
            say(f"NOTE: the build record won't say what LaTeX built {target.name} ({stem}) "
                f"with: {result['unrecorded']}.")
    written, failed, pages, missing, dropped, ratios = [], [], 0, {}, [], {}
    kept, cff2, held = {}, [], []
    unmatched, beamer, one_level, unlinked, untagged_blocks = [], {}, [], [], []
    untied, step_links, unsettled = {}, {}, []
    notes = [n for _stem, result in results for n in result.get("scan_notes") or []]
    for line in texreads.note_lines(notes):
        say(line)
    for stem, result in results:
        for command in result["beamer_commands"]:
            beamer.setdefault(command, []).append(stem)
        if not result["ok"]:
            failed.append(stem)
            if result.get("refused"):
                say(result["refused"])
                continue
            if result["svg_failed"]:
                say(f"{stem}'s PDF wasn't built: LaTeX can't show an SVG image, and "
                    + "; ".join(f"{src} couldn't be made a PDF ({why})"
                                for src, why in result["svg_failed"]) + ".")
                continue
            if result["timeout"]:
                say(f"LuaLaTeX ran on {stem}'s PDF for {decklib.LATEX_TIMEOUT // 60} minutes "
                    "without finishing, and was stopped; its log ends:")
                for line in projectpaths.log_lines(result["log"].strip().split("\n")[-5:]):
                    say(line)
                continue
            say(f"LaTeX stopped on {stem}'s PDF:" if result["log"] else
                f"Pandoc couldn't write {stem}'s LaTeX:")
            for line in (latexbuild.first_errors(result["log"]) or
                         projectpaths.log_lines(result["log"].strip().split("\n")[-5:])):
                say(line)
            for advice in latexbuild.failure_advice(result["log"]):
                say(advice)
            continue
        written.append(result["pdf"])
        pages += result["pages"]
        ratios.setdefault(f"{result['ratio']} ({result['ratio_why']})", []).append(stem)
        for character, n in latexbuild.missing_characters(
                result["log"].split("\n"))[0].items():
            missing[character] = missing.get(character, 0) + n
        for face, n in latexbuild.kept_blanks(result["log"]).items():
            kept[face] = kept.get(face, 0) + n
        cff2 += [face for face in latexbuild.cff2_faces(result["log"]) if face not in cff2]
        for option in (result["talkify"] or {}).get("dropped", []):
            if option not in dropped:
                dropped.append(option)
        for name in result.get("held") or []:
            if name not in held:
                held.append(name)
        if result["retag"] is not None and not result["retag"]["matched"]:
            unmatched.append(stem)
        if result["unsettled"]:
            unsettled.append(stem)
        if not result["own_levels"]:
            one_level.append(stem)
        if not result["linked_marks"]:
            unlinked.append(stem)
        if not result["block_headings"]:
            untagged_blocks.append(stem)
        if result["tidied"] and result["tidied"]["untied_marks"]:
            untied[stem] = result["tidied"]["untied_marks"]
        if result["tidied"] and result["tidied"]["step_links"]:
            step_links[stem] = result["tidied"]["step_links"]
    if written:
        say(f"Wrote {len(written)} PDF(s) in {target.place}, one for each deck, "
            f"through ltx-talk: {pages} page(s); the slides "
            + "; ".join(f"{shape} for {len(which)}" for shape, which in ratios.items())
            + ".")
    if missing:
        say(latexbuild.missing_warning(
            missing, "A font that has them, loaded in a deck's header-includes, would "
            "draw them."))
    if kept:
        say(latexbuild.kept_blanks_warning(
            kept, "An OpenType or TrueType face, loaded in a deck's header-includes, has "
            "the measure."))
    if cff2:
        say(latexbuild.cff2_warning(cff2, "Load one in a deck's header-includes."))
    if dropped:
        say("NOTE: frame options ltx-talk has no key for, or whose values aren't of the form "
            "it takes, were left out of the PDFs: " + ", ".join(dropped) + ".")
    if held:
        say("NOTE: attributes the slides' LaTeX would hold as they are were left out of the "
            "PDFs, their values not a width, a length, a number, or a word as each takes: "
            + ", ".join(held) + ".")
    if beamer:
        named = sorted({stem for which in beamer.values() for stem in which})
        say("NOTE: beamer's " + ", ".join("\\" + c for c in sorted(beamer))
            + " in the header-includes of " + ", ".join(named[:4])
            + (", ..." if len(named) > 4 else "") + " do nothing in a deck's PDF, which "
            "ltx-talk sets, not beamer.")
    if step_links:
        say(f"NOTE: {sum(step_links.values())} link(s) on the earlier steps of slides shown "
            f"in steps were taken out of {len(step_links)} deck PDF(s) ("
            + ", ".join(list(step_links)[:4]) + (", ..." if len(step_links) > 4 else "")
            + "): ltx-talk tags only a slide's last step, which has all its links, and LaTeX "
            "files an earlier step's links as an artifact, which a screen reader in Acrobat "
            "reads as links saying \"artifact\". Presenting from the PDF, such a slide's "
            "links work on its last step, not before.")
    if one_level:
        say(f"WARNING: ltx-talk's code for a slide's title isn't code bin/ltx-talk.latex "
            f"knows (ltx-talk 0.6.9's, as 0.6.10's is, and 0.6.11's), so in "
            f"{len(one_level)} deck PDF(s) ("
            + ", ".join(one_level[:4]) + ") every slide's title is tagged at one level, not "
            "at the level of the sections around it.")
    if untagged_blocks:
        say(f"WARNING: ltx-talk's code for a block isn't the code bin/ltx-talk.latex was "
            f"written for (ltx-talk 0.6.9, and checked against 0.6.10 and 0.6.11), so in "
            f"{len(untagged_blocks)} deck PDF(s) ("
            + ", ".join(untagged_blocks[:4]) + ") a block's title is a paragraph, not a "
            "heading.")
    if unlinked:
        say(f"WARNING: LaTeX's footnote code isn't the code bin/ltx-talk.latex was written "
            f"for (LaTeX 2026-06-01), so in {len(unlinked)} deck PDF(s) ("
            + ", ".join(unlinked[:4]) + ") a footnote in a heading, a caption, or a table "
            "has a mark that is a number, not a link to its note.")
    if untied:
        say(f"WARNING: {sum(untied.values())} footnote mark(s) in {len(untied)} deck PDF(s) ("
            + ", ".join(list(untied)[:4]) + ") aren't tied to their notes by a /Ref each "
            "way, as PDF/UA-2 asks of a footnote (8.2.5.14), as bin/ltx-talk.latex ties them "
            "with LaTeX 2026-06-01's footnote code.")
    if unsettled:
        say(f"WARNING: in {len(unsettled)} deck PDF(s) (" + ", ".join(unsettled[:4])
            + (", ..." if len(unsettled) > 4 else "") + "), LaTeX's cross-references were "
            f"still changing after {decklib.LATEX_RUNS} runs of LuaLaTeX, the most it's "
            "given, so a footnote mark's link, or a link within the deck, may go to the wrong "
            "page; check those links in the PDF.")
    if unmatched:
        say(f"WARNING: the tables in {len(unmatched)} deck PDF(s) ("
            + ", ".join(unmatched[:4]) + ") don't line up with the decks' own, so no "
            "caption was retagged in them.")
    if pdfretag.pikepdf is None:
        say("WARNING: pikepdf isn't installed, so the decks' PDFs keep the tags LaTeX "
            "gives a table's caption, a first row a screen reader reads as data, the "
            "empty paragraph elements LaTeX leaves, and the links of a slide's earlier "
            "steps, which a screen reader meets as links saying \"artifact\" (pip install "
            "pikepdf, or sudo apt install python3-pikepdf).")
    if failed:
        die(f"{len(failed)} of the {len(stems)} deck PDF(s) for target {target.name} "
            "weren't built (" + ", ".join(failed[:4]) + (", ..." if len(failed) > 4 else "")
            + ").")
    return written


def named_decks(found, limit=4):
    """A message's list of decks, with a count where each has one: the
    first few, and "..." for the rest."""
    items = [f"{stem} {n}" if n is not None else stem for stem, n in found[:limit]]
    return ", ".join(items) + (", ..." if len(found) > limit else "")


def deck_pptxs(target, stems, names, base, language, work):
    """Each deck's PowerPoint file, through Pandoc's PowerPoint writer and
    what pptxtarget puts right in it (see deck-pptx.lua and pptxtarget), a
    file per deck named as its page is: stems are the decks' pages, names
    their source files, whose names title a file whose deck has no title.
    Its slides are the shape a deck's PDF's are (slides.aspect_ratio), at
    PowerPoint's size for it (slides.size), on Pandoc's own reference
    document made that size, unless slides.reference_doc names one of the
    deck's own. Returns the files' paths; a deck Pandoc couldn't write
    stops the run, once every deck has been tried."""
    import concurrent.futures
    import zipfile
    from collections import Counter
    import decks as decklib
    import pptxmedia
    import pptxparse
    import pptxtarget
    version = subprocess.run(pandocrun.VERSION, capture_output=True,
                             text=True).stdout.split()[1]
    if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < PPTX_PANDOC:
        die(f"Pandoc {version} is too old for target {target.name}'s PowerPoint files; "
            + ".".join(map(str, PPTX_PANDOC)) + " or later keeps a table and the text around "
            "it on one slide, where an older writer cut the slide into slides with no title.")
    ratio = str(target["slides.aspect_ratio"] or "auto").strip()
    if ratio != "auto" and not decklib.RATIO.match(ratio):
        die(f"slides.aspect_ratio is {ratio!r} for target {target.name}; it's auto, or a "
            "width and a height with a colon between them, as 16:9 or 4:3.")
    slide_size = str(target["slides.size"] or "widescreen")
    reference_name = reference = str(target["slides.reference_doc"] or "").strip()
    if reference:
        reference_name = reference = resolve_path(base, reference, "slides.reference_doc")
        if not os.path.isfile(reference):
            die(f"slides.reference_doc is {reference} for target {target.name}, which doesn't "
                "exist: a file a setting names is read from the project's top.")
        # Before its slides' size is read, which reads a part whole.
        held_reference(target, "slides.reference_doc", reference, reference_name)
        try:
            size = pptxtarget.reference_size(reference)
        except (KeyError, *bags.UNREAD_ZIP):
            size = None
        if not size:
            die(f"slides.reference_doc is {reference} for target {target.name}, which isn't a "
                "PowerPoint file (.pptx) whose slides have a size.")
        # From here on the run's own copy, which its checks and Pandoc's
        # writer both read.
        reference = checked_reference(target, "slides.reference_doc", reference,
                                      reference_name, work)
        # Its parts are read as text before Pandoc's writer reads them
        # (pptxtarget.footer_reference), where one that isn't well-formed
        # can open thousands of an element it never closes.
        try:
            with zipfile.ZipFile(reference) as z:
                wrong = pptxparse.ill_formed_part(z)
        except bags.UNREAD_ZIP as error:
            die(f"slides.reference_doc is {reference_name} for target {target.name}, which "
                f"can't be read as a PowerPoint file: "
                f"{bags.why_unread(error, 'a part of it')}.")
        if wrong:
            die(f"slides.reference_doc is {reference_name} for target {target.name}, whose part "
                f"{wrong[0]} isn't well-formed XML ({wrong[1]}).")
        unread = [name for name, given in (("slides.aspect_ratio", ratio != "auto"),
                                           ("slides.size", slide_size != "widescreen"))
                  if given]
        if unread:
            say(f"NOTE: {' and '.join(unread)} {'is' if len(unread) == 1 else 'are'}n't read "
                f"for target {target.name}'s PowerPoint files: their slides are the size "
                "slides.reference_doc's are.")
        judged = pptxtarget.table_contrast(reference)
        if judged and judged[3] < pptxtarget.CONTRAST:
            say(f"WARNING: the tables in target {target.name}'s PowerPoint files take "
                f"slides.reference_doc's default table style, {judged[0]}, whose header row "
                f"is #{judged[1]} on #{judged[2]}, a contrast of {judged[3]:.1f}:1, under the "
                f"{pptxtarget.CONTRAST:g}:1 PowerPoint's Accessibility Checker asks for: another "
                "table style as the reference document's default (in PowerPoint, right-click one "
                "in Table Design's gallery and choose Set as Default), or a darker color in its "
                "theme, is the fix.")
    if shutil.which("rsvg-convert") is None:
        shown = []
        for stem in stems:
            with open(deck_intermediate(target, stem), encoding="utf-8") as fh:
                svgs = decklib.svg_images(json.load(fh))
            if svgs:
                shown.append((stem, svgs[0]))
        if shown:
            die(f"{len(shown)} deck(s) show SVG images ({shown[0][1]} in {shown[0][0]} "
                "first), and a deck's PowerPoint file needs rsvg-convert to make each a PNG, "
                "which PowerPoint shows beside it: sudo apt install librsvg2-bin (see "
                "docs/installation.md).")
    jobs, spoken = [], {}
    for stem in stems:
        intermediate = deck_intermediate(target, stem)
        with open(intermediate, encoding="utf-8") as fh:
            doc = json.load(fh)
        level = decklib.level_of(doc)
        if level is None:
            level = decklib.slide_level(doc.get("blocks", []))
        shape, why = (None, None) if reference else decklib.aspect_ratio(doc.get("meta") or {},
                                                                          ratio)
        jobs.append((stem, intermediate, level, shape, why))
        spoken[stem] = page_language(doc.get("meta"), language)
    references = {shape: pptxtarget.reference_doc(shape, os.path.join(
        work, f"reference-{target.name}-{shape.replace(':', 'x')}-{slide_size}.pptx"),
        slide_size) for shape in sorted({job[3] for job in jobs if job[3]})}
    env = dict(os.environ, TARGET_NAME=target.name, TARGET_AUDIENCE=audience_env(target), TITLE_BLOCK=str(target["title_block"]),
               DOWNSAMPLED=DOWNSAMPLED.get(target.name, ""), **players.labels(target))
    os.makedirs(target.output_dir, exist_ok=True)

    footers = deck_footers(target, stems)

    def one(job):
        stem, intermediate, level, shape, _why = job
        return job, pptxtarget.build(
            intermediate, base, os.path.join(target.output_dir, stem + ".pptx"),
            filters=[TARGET_FILTER, DECK_PPTX_FILTER], reference=reference or references[shape],
            level=level, language=spoken[stem],
            title=os.path.splitext(os.path.basename(names.get(stem, stem)))[0],
            notes=str(target["slides.notes"]), footer=footers.get(stem, ""), env=env)

    workers = LIMITS.pandoc_jobs(len(jobs))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, jobs))
    written, failed, slides, ratios, layouts = [], [], 0, {}, set()
    footerless = set()
    counts, found = Counter(), {key: [] for key in (
        "cut", "pauses", "inline_images", "languages", "unlinked", "column_blocks", "notes",
        "notes_unlinked", "notes_math", "notes_tex", "not_rendered", "overlaps", "small",
        "overflow", "warnings", "animations_unsearched")}
    left_out = Counter()
    for (stem, _intermediate, _level, shape, why), result in results:
        if not result["ok"]:
            failed.append(stem)
            if result["svg_failed"]:
                say(f"{stem}'s PowerPoint file wasn't written: "
                    + "; ".join(f"{src} couldn't be made a PNG ({why})"
                                for src, why in result["svg_failed"]) + ".")
            else:
                say(f"Pandoc couldn't write {stem}'s PowerPoint file:")
                for line in projectpaths.log_lines(result["log"].strip().split("\n")[-5:]):
                    say(line)
            continue
        written.append(result["pptx"])
        slides += result["slides"]
        if shape:
            # A 16:9 deck's size is named, since slides.size picks one of two.
            width, height, _kind, named = pptxtarget.slide_size(shape, slide_size)
            named = f", {named.replace(' (16:9)', '')}," if width * 9 == height * 16 else ""
            ratios.setdefault(f"{shape} ({why}){named}", []).append(stem)
        counts.update(result["counts"])
        record = result["record"]
        for key in ("cut", "pauses", "inline_images", "languages", "unlinked", "column_blocks",
                    "notes", "notes_unlinked", "notes_math", "notes_tex"):
            if record.get(key):
                found[key].append((stem, record[key] if key != "cut" else record.get("added")))
        if result["not_rendered"]:
            found["not_rendered"].append((stem, len(result["not_rendered"])))
            left_out.update(kind for kind, _ in result["not_rendered"])
        layouts.update(result["layouts"])
        footerless.update(result["footerless"])
        found["warnings"] += [(stem, message) for message in result["warnings"]]
        for what in ("small", "overflow"):
            numbers = sorted({n for kind, n in result["notes"] if kind == what})
            if numbers:
                found[what].append((stem, "slide(s) " + ", ".join(map(str, numbers[:6]))
                                    + (", ..." if len(numbers) > 6 else "")))
        if result["counts"].get("animations_unsearched"):
            found["animations_unsearched"].append(
                (stem, result["counts"]["animations_unsearched"]))
        if result["overlaps"]:
            found["overlaps"].append((stem, None))
            found.setdefault("overlap_slides", []).append(
                (stem, ", ".join(map(str, result["overlaps"][:6]))))
    if written:
        say(f"Wrote {len(written)} PowerPoint file(s) in {target.place}, one for each "
            f"deck, through Pandoc's PowerPoint writer: {slides} slide(s), "
            + (f"each the size of {os.path.basename(reference_name)}'s" if reference else
               "; ".join(f"{shape} for {len(which)}" for shape, which in ratios.items()))
            + f"; {counts['described']} picture(s) described, {counts['decorative']} marked "
            f"decorative, {counts['captions_marked']} caption(s) that repeat their picture's "
            f"alt text marked decorative, {counts['first_columns']} header column(s) flagged, "
            f"{counts['table_captions']} table caption(s) put above their tables"
            + (f", {counts['tables_fitted']} table(s) set smaller to fit their slides"
               if counts["tables_fitted"] else "")
            + (f", {counts['text_fitted']} text box(es) shrunk to fit, as PowerPoint shrinks "
               "one once it's edited" if counts["text_fitted"] else "")
            + (f", {counts['animations']} list(s) shown a step at a time tied to the shape "
               "that holds them, where Pandoc's writer tied them to another"
               if counts["animations"] else "")
            + (f", {counts['bars']} bar(s) over a letter given the macron, as a Word file's "
               "is, which Narrator reads and LibreOffice draws as a bar" if counts["bars"]
               else "")
            + (f", {counts['displays']} display equation(s) set off by space from the text "
               "around them" if counts["displays"] else "")
            + (f", {counts['spaces']} vertical space(s) the decks give in raw LaTeX given "
               "before the text after them, in proportion to it" if counts["spaces"] else "")
            + (f", {counts['math_fallbacks']} shape(s) holding equations given their text "
               "for programs that show no PowerPoint equation" if counts["math_fallbacks"]
               else "")
            + (f", {counts['list_bullets']} paragraph(s) of lists on slides given their "
               "bullets, which Pandoc's writer leaves to a placeholder that gives none, as the "
               "one it puts text beside a picture in does" if counts["list_bullets"] else "")
            + (f", {counts['notes_bullets']} paragraph(s) of lists in speaker notes given their "
               "bullets, which Pandoc's writer leaves to a notes master that gives none"
               if counts["notes_bullets"] else "")
            + (f", {counts['notes_links']} link(s) in speaker notes put back, which Pandoc's "
               "writer takes out of them" if counts["notes_links"] else "")
            + (f", {counts['link_titles']} link(s) on slides given their titles as their "
               "ScreenTips, which Pandoc's writer doesn't write" if counts["link_titles"]
               else "")
            + (f", {counts['properties_ordered']} run(s)' properties put in the schema's "
               "order, where Pandoc's writer puts a link before a color or a code font"
               if counts["properties_ordered"] else "")
            + (f", {counts['notes_colors']} notes slide(s) given the color map PowerPoint "
               "gives one, which Pandoc's writer leaves out and Keynote is reported to need"
               if counts["notes_colors"] else "")
            + (f", {counts['hidden']} slide(s) of the slides and sections headed "
               "{.hidden} hidden, as PowerPoint hides one" if counts["hidden"] else "")
            + (f", {counts['video']} video(s) and {counts['audio']} sound(s) put in the files, "
               f"{counts['media_captioned']} with captions"
               if counts["video"] or counts["audio"] else "")
            + (f", {counts['repaired']} repair(s) of XML PowerPoint can't read as Pandoc "
               "wrote it" if counts["repaired"] else "") + ".")
    said = pptxmedia.said_left(target.name, [
        one for _job, result in results if result["ok"] for one in result["media_left"]])
    if said:
        say(said)
    problems = sorted({one for _job, result in results for one in result["media_problems"]})
    if problems:
        say(f"WARNING: {len(problems)} file(s) a deck's videos name are left out of the "
            "PowerPoint files, the video there without: " + "; ".join(problems[:5])
            + (f"; and {len(problems) - 5} more" if len(problems) > 5 else "") + ".")
    if found["cut"]:
        added = sum(n for _, n in found["cut"])
        say(f"NOTE: {len(found['cut'])} deck(s) have slides cut into more in the PowerPoint "
            f"files, {added} slide(s) added (" + named_decks(found["cut"]) + "), each "
            "titled as the slide it's part of, with its number, as (2): Pandoc's writer puts "
            "a slide's pictures where its other content goes, so a picture is last on its "
            "slide, after any text, which it shows beside it; and a slide's columns, or a "
            "second table, are a slide of their own.")
    if found["pauses"]:
        say(f"NOTE: {sum(n for _, n in found['pauses'])} pause(s) in "
            f"{len(found['pauses'])} deck(s) are left out of the PowerPoint files ("
            + named_decks(found["pauses"]) + "), so each such slide shows all at once there: "
            "Pandoc's writer shows only an incremental list's items one at a time.")
    if found["inline_images"]:
        say(f"NOTE: {sum(n for _, n in found['inline_images'])} image(s) in a line of text, a "
            f"list, or a table in {len(found['inline_images'])} deck(s) are written as their "
            "alt text in the PowerPoint files (" + named_decks(found["inline_images"])
            + "): Pandoc's writer makes a picture only of an image that begins a paragraph.")
    if found["languages"]:
        say(f"NOTE: {sum(n for _, n in found['languages'])} passage(s) in another language in "
            f"{len(found['languages'])} deck(s) are marked in the deck's language in the "
            "PowerPoint files (" + named_decks(found["languages"]) + "): Pandoc's writer "
            "writes no passage's own language.")
    if found["unlinked"]:
        say(f"NOTE: {sum(n for _, n in found['unlinked'])} link(s) in "
            f"{len(found['unlinked'])} deck(s) to a place on a slide with no heading aren't "
            "links in the PowerPoint files, their words kept (" + named_decks(found["unlinked"])
            + "): PowerPoint links to a slide, which Pandoc's writer finds by a heading on it.")
    if found["notes_unlinked"]:
        say(f"NOTE: {sum(n for _, n in found['notes_unlinked'])} link(s) in the speaker notes "
            f"of {len(found['notes_unlinked'])} deck(s) to a place in the deck aren't links in "
            "the PowerPoint files, their words kept (" + named_decks(found["notes_unlinked"])
            + "): Pandoc's writer takes every link out of the notes, and a link to an address "
            "alone is put back.")
    if found["notes_math"]:
        say(f"NOTE: {sum(n for _, n in found['notes_math'])} formula(s) in the speaker notes "
            f"of {len(found['notes_math'])} deck(s) are text in the PowerPoint files, as "
            "Pandoc's plain writer writes them (" + named_decks(found["notes_math"])
            + "): Pandoc's PowerPoint writer writes a formula in the notes as its TeX.")
    if found["notes_tex"]:
        say(f"NOTE: {sum(n for _, n in found['notes_tex'])} formula(s) in the speaker notes "
            f"of {len(found['notes_tex'])} deck(s) are their TeX in the PowerPoint files ("
            + named_decks(found["notes_tex"]) + "): neither Pandoc's PowerPoint writer nor "
            "its plain writer writes them as text, the notes holding no equation.")
    if found["notes"]:
        say(f"NOTE: slides.notes is omitted for target {target.name}, so the speaker notes of "
            f"{len(found['notes'])} deck(s) are left out of their PowerPoint files too.")
    if found["small"]:
        say(f"NOTE: text is shrunk to less than half its size to fit on slides of "
            f"{len(found['small'])} PowerPoint file(s) (" + "; ".join(
                f"{stem} {which}" for stem, which in found["small"][:4])
            + (", ..." if len(found["small"]) > 4 else "") + "): each holds more text than "
            "its slide has room for at the size its layout sets.")
    if found["overflow"]:
        say(f"WARNING: a table or text is too much for its slide even set small, at three "
            f"quarters of its size for a table or a quarter for text, on slides of "
            f"{len(found['overflow'])} PowerPoint file(s) (" + "; ".join(
                f"{stem} {which}" for stem, which in found["overflow"][:4])
            + (", ..." if len(found["overflow"]) > 4 else "") + "), so it runs off the "
            "slide; cutting the slide in two in the deck is the fix.")
    if found["animations_unsearched"]:
        say(f"WARNING: {sum(n for _, n in found['animations_unsearched'])} list(s) shown a step "
            f"at a time in {len(found['animations_unsearched'])} deck(s) are left tied to the "
            "shape Pandoc's writer tied them to, which may not hold them ("
            + named_decks(found["animations_unsearched"]) + "): the deck's slides name more "
            "shapes and steps than the search for each list's shape compares ("
            f"{pptxtarget.ANIMATION_WORK:,} comparisons a deck), which only raw OpenXML puts "
            "on a slide.")
    if found["column_blocks"]:
        say(f"WARNING: {sum(n for _, n in found['column_blocks'])} block(s) in the columns of "
            f"{len(found['column_blocks'])} deck(s) are left out of the PowerPoint files ("
            + named_decks(found["column_blocks"]) + "): Pandoc's writer shows a column's "
            "content up to a second table, a table after a picture, or a horizontal rule.")
    if found["not_rendered"]:
        what = " and ".join(part for part in (
            f"{left_out['block']} block(s)" if left_out["block"] else "",
            f"{left_out['inline']} piece(s) of raw HTML or LaTeX in a line of text"
            if left_out["inline"] else "") if part)
        say(f"WARNING: Pandoc's PowerPoint writer left out {what} of "
            f"{len(found['not_rendered'])} deck(s) (" + named_decks(found["not_rendered"])
            + "): a slide's columns past the second, what follows a slide's columns inside "
            "its columns div, raw HTML or LaTeX (but vertical space with text after it, given "
            "before the text), and a table or a horizontal rule in a list or a quotation aren't "
            "written.")
    if layouts:
        say(f"WARNING: slides.reference_doc, {os.path.basename(reference_name)}, has no layout named "
            + ", ".join(f'"{name}"' for name in sorted(layouts)) + ", which Pandoc's "
            "PowerPoint writer looks for by name, so a slide that would take one takes the "
            "layout of that name in Pandoc's own reference document instead, which may not "
            "match the look or the size of the reference document's slides: name a layout so "
            "in PowerPoint's Slide Master view (see docs/slides.md).")
    if footerless:
        say(f"WARNING: the reference document of target {target.name}'s PowerPoint files has "
            "no footer placeholder in its layout(s) " + ", ".join(
                f'"{name}"' for name in sorted(footerless)) + ", so a slide that takes one "
            "has no footer, and slides.license_footer's license isn't on it: give the layout "
            "a footer in PowerPoint's Slide Master view (Master Layout, Footers).")
    if found["warnings"]:
        say(f"WARNING: Pandoc's PowerPoint writer warned of {len(found['warnings'])} thing(s) "
            "writing the PowerPoint files:")
        for stem, message in found["warnings"][:5]:
            say(f"  {stem}: {message}")
        if len(found["warnings"]) > 5:
            say("  ...")
    if found["overlaps"]:
        say(f"WARNING: shapes overlap on slides of {len(found['overlaps'])} PowerPoint "
            "file(s) (" + "; ".join(f"{stem} slide(s) {which}"
                                   for stem, which in found["overlap_slides"][:4])
            + (", ..." if len(found["overlaps"]) > 4 else "") + "): Pandoc's writer puts a "
            "column's pictures where the column's other content goes.")
    if failed:
        die(f"{len(failed)} of the {len(stems)} deck PowerPoint file(s) for target "
            f"{target.name} weren't written (" + ", ".join(failed[:4])
            + (", ..." if len(failed) > 4 else "") + ").")
    return written


def deck_presentations(target, stems, base, language):
    """Each deck's reveal.js presentation, through Pandoc's reveal.js writer
    and what revealtarget puts right in it (see deck-revealjs.lua and
    revealtarget), a page per deck named as its page is, beside a copy of
    reveal.js (the repository's, or REVEALJS_DIR's) and the pictures it
    shows: stems are the decks' pages. Its slides are the shape a deck's
    PDF's are (slides.aspect_ratio). Returns the pages' paths; a deck
    Pandoc couldn't write stops the run, once every deck has been tried."""
    import concurrent.futures
    import decks as decklib
    import revealtarget
    version = subprocess.run(pandocrun.VERSION, capture_output=True,
                             text=True).stdout.split()[1]
    if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < REVEALJS_PANDOC:
        die(f"Pandoc {version} is too old for target {target.name}'s presentations; "
            + ".".join(map(str, REVEALJS_PANDOC)) + " or later loads reveal.js 6, whose copy "
            "goes beside them.")
    folder = revealtarget.revealjs_folder()
    problem = revealtarget.revealjs_problem(folder)
    if problem:
        die(problem)
    note = revealtarget.revealjs_note(folder)
    if note:
        say(note)
    ratio = str(target["slides.aspect_ratio"] or "auto").strip()
    if ratio != "auto" and not decklib.RATIO.match(ratio):
        die(f"slides.aspect_ratio is {ratio!r} for target {target.name}; it's auto, or a "
            "width and a height with a colon between them, as 16:9 or 4:3.")
    unread = [name for name, given in (
        ("slides.reference_doc", str(target["slides.reference_doc"] or "").strip()),
        ("slides.size", str(target["slides.size"] or "widescreen") != "widescreen")) if given]
    if unread:
        say(f"NOTE: {' and '.join(unread)} {'is' if len(unread) == 1 else 'are'}n't read for "
            f"target {target.name}'s presentations, which are a deck's PowerPoint file's.")
    jobs = []
    for stem in stems:
        intermediate = deck_intermediate(target, stem)
        with open(intermediate, encoding="utf-8") as fh:
            doc = json.load(fh)
        level = decklib.level_of(doc)
        if level is None:
            level = decklib.slide_level(doc.get("blocks", []))
        shape, why = decklib.aspect_ratio(doc.get("meta") or {}, ratio)
        jobs.append((stem, intermediate, level, shape, why))
    env = dict(os.environ, TARGET_NAME=target.name, TARGET_AUDIENCE=audience_env(target), TITLE_BLOCK=str(target["title_block"]),
               MEDIA_SAFE="1", MEDIA_LOWERCASE="1" if target["media.lowercase"] else "",
               **players.labels(target))
    os.makedirs(target.output_dir, exist_ok=True)
    notes = str(target["slides.notes"])
    footers = deck_footers(target, stems)

    def one(job):
        stem, intermediate, level, shape, _why = job
        return job, revealtarget.build(
            intermediate, base, os.path.join(target.output_dir, stem + ".html"),
            filters=[DECK_HTML_FILTER, DECK_REVEALJS_FILTER, TARGET_FILTER, SAFE_MEDIA_FILTER,
                     HEADER_FILTER],
            level=level, language=language, shape=shape, notes=notes,
            footer=footers.get(stem, ""), head=DECK_LICENSE_LINKS.get(stem, ""), env=env)

    workers = LIMITS.pandoc_jobs(len(jobs))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(one, jobs))
    written, failed, slides, ratios, warnings = [], [], 0, {}, []
    for (stem, _intermediate, _level, shape, why), result in results:
        if not result["ok"]:
            failed.append(stem)
            if result.get("refused"):
                # A setting from the deck's YAML that ends its string in the
                # template's start of reveal.js, and goes on as code.
                say(f"{stem}'s presentation wasn't written: in the script that starts "
                    f"reveal.js, {result['refused']}, which isn't a setting alone and could "
                    "run as code. A setting the deck's YAML gives reveal.js takes a word, a "
                    "number, true, or false, with no quotes in it (docs/slides.md, The "
                    "reveal.js presentation).")
                continue
            say(f"Pandoc couldn't write {stem}'s presentation:")
            for line in projectpaths.log_lines(result["log"].strip().split("\n")[-5:]):
                say(line)
            continue
        written.append(result["html"])
        slides += result["slides"]
        ratios.setdefault(f"{shape} ({why})", []).append(stem)
        warnings += [(stem, message) for message in result["warnings"]]
    if written:
        revealtarget.copy_revealjs(folder, target.output_dir)
        copy_media(base, target.output_dir,
                   [deck_intermediate(target, stem)
                    for stem in stems if os.path.join(
                        target.output_dir, stem + ".html") in written],
                   lower=bool(target["media.lowercase"]),
                   scaled=DOWNSAMPLED.get(target.name))
        say(f"Wrote {len(written)} presentation(s) in {target.place}, one for each deck, "
            f"through Pandoc's reveal.js writer and reveal.js "
            f"{revealtarget.revealjs_version(folder)}, copied beside them: {slides} slide(s); "
            + "; ".join(f"{shape} for {len(which)}" for shape, which in ratios.items())
            + ("; speaker notes left out" if notes == "omitted" else
               "; speaker notes shown under each slide" if notes == "visible" else
               "; speaker notes in reveal.js's speaker view (press S)") + ".")
    if warnings:
        say(f"WARNING: Pandoc's reveal.js writer warned of {len(warnings)} thing(s) writing the "
            "presentations:")
        for stem, message in warnings[:5]:
            say(f"  {stem}: {message}")
        if len(warnings) > 5:
            say("  ...")
    if failed:
        die(f"{len(failed)} of the {len(stems)} deck presentation(s) for target {target.name} "
            "weren't written (" + ", ".join(failed[:4]) + (", ..." if len(failed) > 4 else "")
            + ").")
    return written


def colophon_documents(target, pages, work, project, withheld=()):
    """[(file stem, intermediate)] for the title page, the verso, and the
    colophon contents places, as a docx target writes them: each a file of
    its own, whatever merge says, since it's no page of the book's
    (lib/colophon.py). withheld: the kinds the target leaves out (its
    colophon: off), whose parts stay theirs."""
    import colophon
    tree, titles, api, _problems, _expanded = unsaid_tree(project, pages)
    placed = generated_kinds(tree) & set(colophon.KINDS)
    if not placed - set(withheld):
        return []
    made = colophon.this_run()
    out = []
    for entry in generated_pages(tree):
        if entry.generate not in placed - set(withheld):
            continue
        review = list(REVIEW_COUNTS) if getattr(entry, "review", False) else None
        _kind, name, title = entry
        doc = {"pandoc-api-version": api,
               "meta": {"title": {"t": "MetaString",
                                  "c": colophon.heading(entry.generate, project, title)},
                        "lang": {"t": "MetaString", "c": project["language"]}},
               "blocks": colophon.page(entry.generate, project, *made, placed=placed,
                                       edition=editions.shown(getattr(target, "edition", None)),
                                       pages=titled_pages(tree, titles), review=review,
                                       sources=page_sources(pages))}
        source = os.path.join(work, f"{target.name}-generated-{name}.json")
        with open(source, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        out.append((name, source))
    return out


def markdown_file_stems(stems, target):
    """{stem: the stem its file is written under} for those of stems, the
    pages or the merged files a Markdown target writes, that wouldn't be
    written under their own (bags.written_stem): a page's name is the
    book's, and the .md after it is the run's, so a page named CLAUDE.html
    or a Word file named CLAUDE.docx was written as CLAUDE.md, which a
    coding assistant takes for its instructions once it opens a file in
    the target's folder (measured, 2026-12-19). Each is said, and the
    links to it follow: a merged file's as the files are joined
    (retarget_links), a page's by links_to_renamed."""
    taken, changed, numbers = set(stems), {}, {}
    for stem in stems:
        name, why = bags.written_stem(stem, ".md", taken, numbers=numbers)
        if why:
            taken.add(name)
            changed[stem] = name
            say(f"{target.name}: {projectpaths.shown(stem)}.md is {why}: "
                f"{projectpaths.shown(name)}.md.")
    return changed


def links_to_renamed(page, renamed, out):
    """The page whose intermediate is the file page, with each link to a
    page of renamed, {a page's name: the name its file is written under},
    written to that name: a Markdown target's link to a page is to the
    page's name with .html, which reading the target back as a source
    takes for the file of that name, so a link left as it was would name
    no page there. Written to the file out, which is returned, where a
    link changed; page is returned where none did."""
    with open(page, encoding="utf-8") as fh:
        document = json.load(fh)
    changed, stack = 0, [document]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get("t") == "Link":
                found = re.match(r"^([^/#?]+)\.html(#.*)?$", node["c"][2][0])
                if found and found.group(1) in renamed:
                    node["c"][2][0] = renamed[found.group(1)] + ".html" + (found.group(2) or "")
                    changed += 1
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    if not changed:
        return page
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(document, fh)
    return out


def finish_word(out, page, keep, footer, files, stem, target):
    """docxtarget.finish on the Word file Pandoc just wrote for a page,
    or the file taken away and the run stopped with a line, where it
    stopped with a traceback. The writer copies a page's raw OpenXML, and
    the reference document's parts, as they are, so a mark of the
    target's own or an indent can hold a number Python won't read (more
    than 4,300 digits). And the finishing reads every part of the file
    whole, so one that unpacks to more than the run's memory, by its
    pictures or its reference document's, ends it there: a reference
    document is held to a size before it's used (too_large), and a
    page's pictures to none."""
    try:
        return docxtarget.finish(out, page, keep, footer, files)
    except (ValueError, ArithmeticError) as exc:
        os.remove(out)
        die(f"{stem}'s Word file for target {target.name} wasn't written: a number in it "
            f"can't be read ({docxtarget.unread_said(exc)}): the writer copies a page's raw "
            "OpenXML, and the reference document's parts, as they are.")
    except MemoryError:
        size = os.path.getsize(out)
        os.remove(out)
        die(f"{stem}'s Word file for target {target.name} wasn't written: the run ran out of "
            f"memory reading it back, {bags.human_size(size)} as Pandoc wrote it and more "
            "unpacked"
            + (f", within the {limits.shown(LIMITS.memory)} a program may use (--max-memory)"
               if LIMITS.memory else "")
            + ". Its pictures, the page's or the reference document's, are what make a Word "
            "file that large.")


def render_markdown(target, pages, base, work, project, env, losses=None, left=()):
    """Markdown or AsciiDoc files as source: what the author decided, in
    Pandoc's own flavor of each, and nothing the filter derived. Or Word
    files, from the same intermediates, finished by docxtarget. One file
    per page, or with merge: groups, one per top-level entry of the book's
    contents, each page a section under it. left: the pages a Word
    edition for an audience leaves out (edition_cut), which the book's
    tree is still read over, so the rest keep their numbers."""
    env = dict(env, TARGET_NAME=target.name, TARGET_AUDIENCE=audience_env(target),
               **players.labels(target))
    every = pages
    pages = [p for p in pages if os.path.basename(p)[:-len(INTERMEDIATE)] not in left]
    os.makedirs(target.output_dir, exist_ok=True)
    jobs = [(os.path.basename(p)[:-len(INTERMEDIATE)], p) for p in pages]
    # media.lowercase: the copy's references to its files lowercased, the
    # rest of each the author's, before markdown-source.lua writes any into
    # a fenced HTML block.
    lowered = []
    if target["media.lowercase"]:
        lowered = ["--lua-filter=" + SAFE_MEDIA_FILTER]
        env = dict(env, MEDIA_SAFE="0", MEDIA_LOWERCASE="1")
    if str(target["merge"]) == "groups":
        tree, titles, _ = book_tree(project, every, numbering_for(target, project),
                                    target_audience(target))
        plan = merge_plan(tree, titles, pages)
        # A merged file named for its source or its entry, where the
        # target is Markdown: named otherwise before any link to it is
        # written, so each follows (markdown_file_stems), a link that
        # named the file by the name it would have had still naming the
        # file, with no page's anchor after it.
        other = markdown_file_stems([holder for holder, _, _ in plan], target) \
            if target.format == "markdown" else {}
        plan = [(other.get(holder, holder), title, members) for holder, title, members in plan]
        where = {stem: holder for holder, _, members in plan
                 for stem, _, _ in members}
        # A link may name the file itself (the source a chapter's pages
        # were cut from), which is no longer a page of its own.
        for holder, _, _ in plan:
            where.setdefault(holder, holder)
        for old, new in other.items():
            where.setdefault(old, new)
        jobs = []
        for holder, title, members in plan:
            # A Word file's link to another is written once each file's
            # name is known (docxtarget.page_links), from the page's.
            document = merged_document(members, title, where, holder,
                                       os.path.dirname(pages[0]), project["language"],
                                       ".html" if target.format == "docx" else ".md",
                                       files=set(other))
            if target.format == "docx":
                # Word's outline opens at Heading 1, the group's title, as
                # a page's does (target-blocks.lua), not at its pages'
                # Heading 2 under a Title paragraph, which no outline has.
                document["meta"]["title-heading"] = {"t": "MetaInlines",
                                                     "c": inline_text(title)}
            source = os.path.join(work, f"{target.name}-{holder}.json")
            with open(source, "w", encoding="utf-8") as fh:
                json.dump(document, fh)
            jobs.append((holder, source))
        say(f"{target.name}: {len(pages)} page(s) merged into "
            f"{len(jobs)} file(s).")
    written = []
    asciidoc = target.format == "asciidoc"
    word = target.format == "docx"
    if word:
        jobs += colophon_documents(target, pages, work, project, withheld={"colophon"} if str(
            target["colophon"]) == "off" else ())
    # A Word file's link to a page in another is to that file and the
    # bookmark there (docxtarget.page_links), not to the page the run
    # writes, which no Word file has beside it.
    files = {stem for stem, _ in jobs} if word else set()
    # bookmarks: linked keeps the bookmarks a link anywhere in the book goes
    # to, within its file or from another, and the Word target's own: read
    # from the files' documents, where a merged file's link to a page in
    # it, or in another, goes to the page's own heading.
    keep = None
    if word and str(target["bookmarks"]) == "linked":
        docs = []
        for _, path in jobs:
            with open(path, encoding="utf-8") as fh:
                docs.append(json.load(fh))
        keep = docxtarget.keep_bookmarks(docxtarget.linked_ids(docs))
    added = {"compat": 0, "tooltips": 0, "decorative": 0, "first_columns": 0}
    # The footer setting on every page (pagefooter): a Word file's own
    # footer, its words; the end of a Markdown or AsciiDoc file's text,
    # which target-blocks.lua adds to each before the target's filters run.
    footer = pagefooter.paragraphs(target["footer"], base) if word else []
    source_footer = None if word else pagefooter.document(target["footer"], base)
    # In a folder of its own, since a merged file's document is the
    # target's name and its own, which could be "footer".
    rendered = os.path.join(work, "footers", target.name + ".json")
    if source_footer:
        os.makedirs(os.path.dirname(rendered), exist_ok=True)
        with open(rendered, "w", encoding="utf-8") as fh:
            fh.write(source_footer)
    env = dict(env, FOOTER_JSON=rendered if source_footer else "")
    # A page's file, where the target is Markdown and the page's name with
    # .md after it isn't one to write (markdown_file_stems); a merged
    # file's was settled above.
    other = markdown_file_stems([stem for stem, _ in jobs], target) \
        if not (asciidoc or word) else {}
    # The book's own reference document, as the run's copy of it.
    reference = own_file(target, "docx.reference_doc", base) if word else None
    if reference:
        reference = checked_reference(target, "docx.reference_doc", reference,
                                      str(target["docx.reference_doc"]).strip(), work)
    for stem, page in jobs:
        out = os.path.join(target.output_dir, other.get(stem, stem) + (
            ".adoc" if asciidoc else ".docx" if word else ".md"))
        if word:
            # Pandoc's writer, then what it leaves out; see docxtarget.
            # The media goes inside the file, so none is copied beside it.
            with open(page, encoding="utf-8") as fh:
                source = json.load(fh)
            if losses is not None:
                losses.extend((target.name, stem, kind, detail)
                              for kind, detail in docxtarget.losses(source))
            linked = docxtarget.page_links(source, files)
            marked, marks = docxtarget.mark_blocks(source)
            if marks or linked:
                page = os.path.join(work, f"{target.name}-{stem}.docx.json")
                with open(page, "w", encoding="utf-8") as fh:
                    json.dump(marked, fh)
            found = os.path.join(work, f"fidelity-{target.name}-{stem}.tsv")
            if os.path.exists(found):
                os.remove(found)
            run([*pandocrun.PANDOC, "-f", "json", "-t", "docx", page, "-o", out,
                 "--lua-filter=" + TARGET_FILTER] + highlighting.ARGS
                + (["--reference-doc", reference] if reference else [])
                + downsample.resource_args(
                    DOWNSAMPLED.get(target.name),
                    # A picture whose EXIF orientation turns it, which Word
                    # doesn't read as a browser does: a copy drawn that way.
                    downsample.upright(base, [source], os.path.join(work, f"upright-{target.name}"),
                                       DOWNSAMPLED.get(target.name)),
                    originals=P(base).originals()),
                env=dict(env, FIDELITY_FOUND=found, TITLE_WRITER="docx"), cwd=P(base).run_dir())
            collect_losses(found, target.name, stem, losses)
            finished = finish_word(out, page, keep, footer, files, stem, target)
            for key, n in finished.items():
                added[key] = added.get(key, 0) + n
            written.append(out)
            continue
        if asciidoc:
            # Pandoc's modern AsciiDoc, as Asciidoctor reads it. What its
            # reader can't read back (a row span, raw HTML, an anchor as
            # it writes one) the filter writes as AsciiDoc it can; see
            # markdown-source.lua.
            found = os.path.join(work, f"fidelity-{target.name}-{stem}.tsv")
            if os.path.exists(found):
                os.remove(found)
            run([*pandocrun.PANDOC, "-f", "json", "-t", "asciidoc", page, "-o", out,
                 "--standalone", "--wrap=none",
                 "--lua-filter=" + TARGET_FILTER] + lowered + [
                 "--lua-filter=" + MARKDOWN_FILTER],
                env=dict(env, FIDELITY_FOUND=found, TITLE_WRITER="asciidoc"),
                cwd=P(base).run_dir())
            collect_losses(found, target.name, stem, losses)
            with open(out, encoding="utf-8") as fh:
                text = fh.read()
            fixed = noheader(text)
            if fixed != text:
                with open(out, "w", encoding="utf-8") as fh:
                    fh.write(fixed)
            written.append(out)
            continue
        # Pipe or grid tables, which keep an empty cell and a
        # multi-paragraph one. What Markdown cannot say (a merged-cell
        # table, a figure with an id) is written as a fenced HTML block,
        # which the reader keeps whole and the filter reads back into
        # the table or figure it was; plain raw HTML would come back one
        # tag at a time.
        if other:
            page = links_to_renamed(page, other,
                                    os.path.join(work, f"{target.name}-{stem}.md.json"))
        found = os.path.join(work, f"fidelity-{target.name}-{stem}.tsv")
        if os.path.exists(found):
            os.remove(found)
        run([*pandocrun.PANDOC, "-f", "json",
             "-t", "markdown-simple_tables-multiline_tables-raw_html",
             page, "-o", out,
             "--standalone", "--wrap=none", "--markdown-headings=atx",
             "--lua-filter=" + TARGET_FILTER] + lowered + [
             "--lua-filter=" + MARKDOWN_FILTER],
            env=dict(env, FIDELITY_FOUND=found, TITLE_WRITER="markdown"), cwd=P(base).run_dir())
        collect_losses(found, target.name, stem, losses)
        written.append(out)
    if word:
        say(f"{target.name}: {len(written)} Word file(s), compatibility mode "
            f"15; {added['tooltips']} ScreenTip(s), {added['decorative']} "
            f"decorative image(s) marked, {added['first_columns']} header "
            "column(s) flagged"
            + (f", {added['bookmarks_removed']} bookmark(s) no link goes to removed"
               if added.get("bookmarks_removed") else "")
            + (f", {added['bars']} bar accent(s) given the macron, which Narrator reads"
               if added.get("bars") else "") + ".")
        return written
    copy_media(base, target.output_dir, pages, safe=False,
               lower=bool(target["media.lowercase"]))
    return written


TITLE_ELEMENT = re.compile(r"(<title>)(.*?)(</title>)", re.S)
H1_ELEMENT = re.compile(r"(<h1(?:\s[^>]*)?>)(.*?)(</h1>)", re.S)
FORMULA_ELEMENT = re.compile(r"<math\b.*?</math>", re.S)
TEX_ANNOTATION = re.compile(r'<annotation encoding="application/x-tex">(.*?)</annotation>', re.S)
NOTE_MARK = re.compile(r'<a\b[^>]*\bclass="footnote-ref"[^>]*>.*?</a>', re.S)
# Where each opens and closes, for htmlparse.opened_matches.
H1_OPENING, H1_CLOSE = re.compile(r"<h1(?=[\s>])"), re.compile(r"</h1>")
NOTE_OPENING, NOTE_CLOSE = re.compile(r"<a\b"), re.compile(r"</a>")


def html_title_text(fragment, texts=None):
    """An element's HTML as the text of a title: each formula the text
    title-formulas.lua noted for it, by the TeX its MathML keeps (texts),
    else that TeX; a note's mark, the tags, and the entities gone, so that
    a page Pandoc wrote with --ascii, Newton&#x2019;s, says its title as
    the title is written. Each read only to its last closing (htmlparse.to_last),
    or its marks' and tags' ">" (htmlparse.opened_matches)."""
    texts = texts or {}

    def formula(match):
        found = TEX_ANNOTATION.search(match.group(0), 0,
                                      htmlparse.to_last(match.group(0), "</annotation>"))
        tex = html_unescape(found.group(1)) if found else ""
        return html_escape(texts.get(tex, tex))
    text = htmlparse.opened_sub(NOTE_MARK, lambda m: "", fragment, NOTE_CLOSE, NOTE_OPENING)
    cut = htmlparse.to_last(text, "</math>")
    text = FORMULA_ELEMENT.sub(formula, text[:cut]) + text[cut:]
    cut = text.rfind(">") + 1
    return " ".join(html_unescape(re.sub(r"<[^>]+>", "", text[:cut]) + text[cut:]).split())


def page_formula_texts(pages):
    """{stem: {TeX: text}}, each page's formulas in its titles and headings
    as title-formulas.lua noted them, from its intermediate."""
    found = {}
    for intermediate in pages:
        with open(intermediate, encoding="utf-8") as fh:
            texts = formula_texts(json.load(fh).get("meta", {}))
        if texts:
            found[os.path.basename(intermediate)[:-len(INTERMEDIATE)]] = texts
    return found


def number_page_headings(target, tree, titles, texts=None):
    """The book's numbers on each page's own heading and <title>, when
    the book is numbered: "1.2 Data, Sampling, and Variation", as the
    EPUB's headings and the tables of contents already say. A post-edit
    of the rendered page, since the number is a fact about the book's
    structure, which the page doesn't know until the tree is built. The
    heading is the first <h1> that says the title, as the <title> does,
    read as text (html_title_text), its formulas by texts ({stem: {TeX:
    text}}, page_formula_texts): a title that held a character outside
    ASCII, which the page has as a reference, a formula, or a note had
    been left without its number."""
    changed = []

    def walk(nodes):
        for entry in nodes:
            kind, a, b = entry
            if kind == "group":
                walk(b)
                continue
            if is_generated(entry) or not getattr(entry, "number", None):
                continue
            path = os.path.join(target.output_dir, a + ".html")
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            title = " ".join((b or titles.get(a, a)).split())
            number = entry.number
            own = (texts or {}).get(a, {})

            def numbered(found):
                return found.group(1) + number + " " + found.group(2) + found.group(3)
            new = text
            # Either may be wrapped across lines by the writer.
            found = TITLE_ELEMENT.search(new, 0, htmlparse.to_last(new, "</title>"))
            if found and html_title_text(found.group(2)) == title:
                new = new[:found.start()] + numbered(found) + new[found.end():]
            for found in htmlparse.opened_matches(H1_ELEMENT, new, H1_CLOSE, H1_OPENING):
                if html_title_text(found.group(2), own) == title:
                    new = new[:found.start()] + numbered(found) + new[found.end():]
                    break
            if new != text:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
                changed.append(path)
    walk(tree)
    return changed


def render_html(target, pages, base, fragments, language, env, project=None):
    env = dict(env, TARGET_NAME=target.name, TARGET_AUDIENCE=audience_env(target),
               TITLE_BLOCK=str(target["title_block"]), TITLE_WRITER="html",
               MEDIA_SAFE="1", MEDIA_LOWERCASE="1" if target["media.lowercase"] else "",
               **players.labels(target))
    """--lua-filter figures-and-tables ran already; what remains is the
    writer. -M lang sets the html lang attribute (WCAG 3.1.1), from the
    project's declared language, and target-blocks.lua sets the page's own
    in its place (lib/languages.py), a page in another language than the
    book's (3.1.2) being in its own. v0.1 hardcoded "en" while the
    manifest read its own separate setting, so a book in any other
    language shipped pages that disagreed with the package describing
    them, and nothing checked.

    The stylesheet goes in through header-includes.lua rather than
    --include-in-header, because that option replaces the page's own
    header-includes metadata -- the author <meta>, a split page's
    provenance -- instead of adding to it.

    Math is MathML (pandocversion.mathml): --math-method=mathml from
    Pandoc 3.11 on, which made MathML the default and deprecated
    --mathml, and --mathml in 3.9 and 3.10, whose default is plain text
    and which have no --math-method.

    --embed-resources is deliberately NOT used. Base64 data URIs inflate
    every page and Brightspace does not render them reliably from an
    imported Common Cartridge, so each page links to its extracted images
    at <page>/media/... instead.
    """
    os.makedirs(target.output_dir, exist_ok=True)
    env = with_fragments(env, fragments)
    written = []
    # A deck's page: its headings under its title, and its notes where
    # slides.notes says (deck-html.lua, which passes any other page by).
    deck = ["--lua-filter=" + DECK_HTML_FILTER] if DECK_RUN else []
    if DECK_RUN:
        env = dict(env, DECK_NOTES=str(target["slides.notes"]),
                   DECK_NOTES_LABEL=str(target["slides.notes_label"] or ""))
    for page in pages:
        stem = os.path.basename(page)[:-len(INTERMEDIATE)]
        out = os.path.join(target.output_dir, stem + ".html")
        command = [*pandocrun.PANDOC, "-f", "json", "-t", "html5", page, "-o", out,
                   "--standalone", "--ascii", *pandocversion.mathml(), *deck,
                   *highlighting.ARGS,
                   "--lua-filter=" + TARGET_FILTER,
                   "--lua-filter=" + SAFE_MEDIA_FILTER,
                   "--lua-filter=" + HEADER_FILTER, "-M", f"lang={language}",
                   *html_template(target, base)]
        run(command, env=env, cwd=P(base).run_dir())
        # The notes' heading, which Pandoc's writer doesn't write, and
        # each empty header cell a data cell (lib/headercells.py).
        with open(out, encoding="utf-8") as fh:
            text = fh.read()
        headed = notes_lib.titled(text, " ".join(str(target["notes.title"] or "").split()))
        headed = headercells.empty_as_data(headed, marked=True)[0]
        # Each page is read for what it was cut from only where an entry
        # of project.licenses could name that.
        cut = page_sources([page]) if (project or {}).get("licenses") else {}
        links = license_links(project or {}, stem, cut.get(stem))
        if links and "</head>" in headed:
            headed = headed.replace("</head>", links + "\n</head>", 1)
        if headed != text:
            with open(out, "w", encoding="utf-8") as fh:
                fh.write(headed)
        written.append(out)
    copy_media(base, target.output_dir, pages, lower=bool(target["media.lowercase"]),
               scaled=DOWNSAMPLED.get(target.name))
    return written


BOOK_PART = re.compile(r'<(header|footer|nav class="book-(?:menu|pager)"|'
                       r'h2 class="footnotes-title")([\s>])')


def mark_book_parts(path, book):
    """A page in another language than the book's (its <html lang>) with
    what the book puts on it marked in the book's: the header setting's
    banner before its main landmark, the footer setting's footer after
    it, the menu and the pager, and its notes' heading (notes.title).
    Returns whether the page changed."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    own = languages.html_language(text.split("<body", 1)[0] + "<body>")
    if not own or not book or languages.same_tag(own, book):
        return False
    main = text.find("<main>")
    end = text.rfind("</main>")
    body = text.find("<body")

    def mark(match):
        name = match.group(1)
        if name == "header" and not (body <= match.start() < main):
            return match.group(0)        # a title block's, in the page's own words
        if name == "footer" and (end < 0 or match.start() < end):
            return match.group(0)
        return "<%s lang=\"%s\"%s" % (name, html_escape(book), match.group(2))
    new = BOOK_PART.sub(mark, text)
    if new == text:
        return False
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    return True


def other_languages(pages, book):
    """{stem: language} of the pages whose intermediates say they're in
    another language than the book's (page-language), for a contents
    listing and the notes to mark their titles in."""
    found = {}
    for path in pages:
        with open(path, encoding="utf-8") as fh:
            own = page_language(json.load(fh).get("meta"), None)
        if own and not languages.same_tag(own, book):
            found[os.path.basename(path)[:-len(INTERMEDIATE)]] = own
    return found


def add_menu(target, tree, titles, written, hand, work, others=None):
    """A contents menu at the top of every page this target rendered and
    previous/next links at its foot: for pages posted as a site of their
    own. The menu is the book's tree as the contents page shows it,
    rendered once, and marks each page's own entry aria-current; it sits
    in a <details> so it takes one line until it's wanted, and a <nav>
    so it's a landmark. A pass-through page is someone's finished page
    and isn't touched. others: the pages in another language than the
    book's (other_languages), whose entries are marked in theirs, as a
    link in the pager to one is."""
    from bookcontents import toc_blocks, flatten_pages
    others = others or {}
    api = json.loads(subprocess.run(
        [*pandocrun.PANDOC, "-f", "markdown", "-t", "json"], input="",
        capture_output=True, text=True, check=True).stdout)["pandoc-api-version"]
    doc = {"pandoc-api-version": api, "meta": {},
           "blocks": toc_blocks(tree, titles, lambda s: s + ".html", others)}
    source = os.path.join(work, f"{target.name}-menu.json")
    with open(source, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    listing = subprocess.run([*pandocrun.PANDOC, "-f", "json", "-t", "html5", source,
                              "--ascii"] + pandocversion.mathml(), capture_output=True,
                             text=True, check=True).stdout
    order = [stem for stem in flatten_pages(tree)]
    # A page's title as the contents gives it, where it does, as the menu
    # has it: the contents page's own, "Contents", which no intermediate
    # holds, so the pager had named it by its file, "Previous: toc".
    listed = {}

    def entries(nodes):
        for kind, a, b in nodes:
            if kind == "group":
                entries(b)
            elif b:
                listed[a] = b
    entries(tree)
    for path in written:
        stem = os.path.basename(path)[:-5]
        if stem in hand or not path.endswith(".html") or stem not in order:
            continue
        mine = listing.replace(f'href="{stem}.html"',
                               f'href="{stem}.html" aria-current="page"', 1)
        menu = ('<nav class="book-menu" aria-label="Contents">\n'
                '<details>\n<summary>Contents</summary>\n' + mine +
                '</details>\n</nav>\n')
        index = order.index(stem)
        steps = []
        for rel, other, arrow in (("prev", index - 1, "Previous: "),
                                  ("next", index + 1, "Next: ")):
            if 0 <= other < len(order):
                name = order[other]
                title = html_escape(listed.get(name) or titles.get(name) or name)
                if name in others:
                    title = '<span lang="%s">%s</span>' % (
                        html_escape(others[name]).replace('"', "&quot;"), title)
                steps.append(f'<a rel="{rel}" href="{name}.html">{arrow}'
                             f'{title}</a>')
        pager = ('<nav class="book-pager" aria-label="Previous and next">\n'
                 + "\n".join(steps) + "\n</nav>\n") if steps else ""
        with open(path, encoding="utf-8") as fh:
            page = fh.read()
        # Between the page's banner and its main landmark, and between
        # that and its footer, each a landmark of its own.
        if "<main>" in page and "</main>" in page:
            page = page.replace("<main>", menu + "<main>", 1)
            at = page.rfind("</main>") + len("</main>")
            page = page[:at] + "\n" + pager.rstrip("\n") + page[at:] if pager else page
        else:
            page = re.sub(r"(<body[^>]*>\n?)", lambda m: m.group(1) + menu,
                          page, count=1)
            page = page.replace("</body>", pager + "</body>", 1)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(page)


def html_escape(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def inlines_text(node, texts=None):
    """The text of an inline tree, as Pandoc's stringify gives it: what's
    inside a Span or an Emph too (a title set in \\textrm, FINC 308's). A
    formula is its TeX, or the text texts gives it ({TeX: text},
    formula_texts)."""
    if isinstance(node, dict):
        kind = node.get("t")
        if kind == "Str":
            return node["c"]
        if kind in ("Space", "SoftBreak", "LineBreak"):
            return " "
        if kind == "Math" and texts and node["c"][1] in texts:
            return texts[node["c"][1]]
        if kind in ("Code", "Math"):
            return node["c"][1]
        if kind in ("RawInline", "Note"):
            return ""
        if kind == "Quoted":
            return quotation(node, lambda held: inlines_text(held, texts))
        return inlines_text(node.get("c", []), texts)
    if isinstance(node, list):
        return "".join(inlines_text(child, texts) for child in node)
    return ""


def meta_text(meta, key, texts=None):
    value = meta.get(key)
    if not value:
        return ""
    if value.get("t") == "MetaString":
        return value["c"]
    return " ".join(inlines_text(value.get("c", []), texts).split())


def formula_texts(meta):
    """{TeX: text}: the formulas of a page's headings and title as text, as
    title-formulas.lua noted them (formula-texts), for a title that is text:
    x² + y₁, a/b, √x, as a PDF's bookmark has them."""
    value = meta.get("formula-texts")
    if not value or value.get("t") != "MetaMap":
        return {}
    return {tex: meta_text({"text": entry}, "text") for tex, entry in value["c"].items()}


def title_text(meta):
    """A page's title as text, its formulas as their text (formula_texts),
    for the contents, the menu, the pager, and the numbering."""
    return meta_text(meta, "title", formula_texts(meta))


def numbering_for(target, project):
    """The target's say, else the book's."""
    choice = str(target["numbering"])
    if choice in ("on", "off", "True", "False"):
        return choice in ("on", "True")
    return bool(project.get("numbering"))


def book_tree(project, pages, numbered=None, audience=None):
    """The book's structure over this run's pages: project.contents when
    declared, else the guess from names and provenance; numbered when
    the project says so; and for an edition, the pages its audience
    leaves out taken from it once it's numbered (edition_of). Returns
    (tree, titles, api), api being the Pandoc API version the
    intermediates carry, for a document the run writes itself."""
    tree, titles, api, problems, expanded = unsaid_tree(project, pages)
    if expanded:
        write_contents_sample(project, tree)
    for problem in problems:
        say(f"WARNING: {problem}")
    opener_types(tree, titles)
    if project.get("numbering") if numbered is None else numbered:
        number_tree(tree, titles)
    return edition_of(tree, audience)[0], titles, api


def edition_problems(targets, slides, project):
    """Stop a run whose project.editions has an edition that isn't one,
    or with a target that names an edition the project doesn't give or
    one it can't build, before anything is built: a target meant for
    learners that kept the answer keys would be published as one that
    didn't. Each target is given the edition it builds (target.edition,
    lib/editions.py), None for one that builds none."""
    wrong = editions.problems(project)
    for target in targets:
        try:
            target.edition = editions.for_target(project, target["edition"], target.format,
                                                 slides)
        except ValueError as exc:
            target.edition = None
            wrong.append(f"target {target.name} {exc}" if str(exc).startswith("names ")
                         else f"target {target.name}: {exc}")
    if wrong:
        die("; ".join(wrong[:3]) + (f"; and {len(wrong) - 3} more" if len(wrong) > 3 else "")
            + ". An edition is named in project.editions, with the readers it's for "
            "(learners, instructors, or mentors, or a list of them), and built by a target "
            "with format " + ", ".join(editions.FORMATS[:-1])
            + f", or {editions.FORMATS[-1]} that names it. Nothing was built.")


def target_audience(target):
    """The readers of the edition a target builds, or None for one that
    builds none (edition_problems)."""
    edition = getattr(target, "edition", None)
    return edition.audience if edition is not None else None


def audience_env(target):
    """TARGET_AUDIENCE for target-blocks.lua: the edition's readers, or
    empty for a target that builds no edition."""
    return " ".join(target_audience(target) or ())


def passage_check(pages_by_dir):
    """Stop a run with a passage whose audience isn't one (::: {audience=
    "instructor"}), before any target is built: a typo would leave an
    answer in front of learners or out of every edition."""
    wrong = []
    for pages in pages_by_dir.values():
        for path in pages:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            for problem in passage_problems(doc.get("blocks", [])):
                line = f"{os.path.basename(path)[:-len(INTERMEDIATE)]}: {problem}"
                if line not in wrong:
                    wrong.append(line)
    if wrong:
        die("; ".join(wrong[:3]) + (f"; and {len(wrong) - 3} more" if len(wrong) > 3 else "")
            + ". A passage's audience names who it's for: learners, instructors, or mentors, "
            "or a list of them. Nothing was built.")


def edition_cut(target, project, pages):
    """The pages the edition a target builds leaves out (edition_of), as
    stems, said once for the target: which pages, which numbers its
    numbering skips, and each link from a page it keeps to one of them,
    which stays as written. An empty set for a target that builds none."""
    edition = getattr(target, "edition", None)
    if edition is None:
        return set()
    tree, titles = unsaid_tree(project, pages)[:2]
    opener_types(tree, titles)
    if numbering_for(target, project):
        number_tree(tree, titles)
    readers = page_audiences(tree)
    kept, left = edition_of(tree, edition.audience)
    stems = set(flatten_pages(left))
    described = editions.described(edition)
    for note in edition_notes(left, titles, target.name, described):
        say(f"NOTE: {note}")
    by_stem = {os.path.basename(p)[:-len(INTERMEDIATE)]: p for p in pages}
    for stem in flatten_pages(kept):
        if stem not in by_stem:
            continue
        with open(by_stem[stem], encoding="utf-8") as fh:
            doc = json.load(fh)
        for linked in links_to(doc.get("blocks", []), stems, target.name, edition.audience):
            say("WARNING: " + edition_link_note(target.name, described, stem, linked, titles,
                                                readers.get(linked)))
    return stems


def contents_name_a_page(base, project, pages):
    """Stop a run whose contents name none of the part's pages, before
    any target is built: every target would hold the generated pages
    alone, and a cartridge none. A second book part with no contents of
    its own takes the project's, which name the first book's pages, so
    the message says where they came from and how to give it its own."""
    contents = project.get("contents") or []
    if not contents or not pages:
        return
    tree = unsaid_tree(project, pages)[0]
    generated = {entry[1] for entry in generated_pages(tree)}
    if any(stem not in generated and stem != "notes" for stem in flatten_pages(tree)):
        return
    stems = sorted(os.path.basename(p)[:-len(INTERMEDIATE)] for p in pages)
    shown = ", ".join(stems[:5]) + (f", and {len(stems) - 5} more" if len(stems) > 5 else "")
    own = PART and part_setting(base, PART, "contents") is not None
    if own:
        where = f"project.parts.{PART}.contents names"
        fix = "Name the part's pages there"
    elif PART and PART != DEFAULT_PART:
        where = (f"The part {PART} has no contents of its own, so it takes the "
                 "project's, and project.contents names")
        fix = (f"Give the part its own under project.parts.{PART}.contents, or "
               f"contents: [] there for the order a book with none is given")
    else:
        where = "project.contents names"
        fix = "Name the book's pages there"
    whose = "this part's" if PART and PART != DEFAULT_PART else "the book's"
    die(f"{where} none of {whose} pages ({shown}), so every target would "
        f"hold no page of it and its cartridge none. {fix}. Nothing was built.")


def unsaid_tree(project, pages):
    """book_tree's structure, saying nothing and writing nothing: (tree,
    titles, api, the problems it found, whether contents named a source
    that was split)."""
    titles, parts, roles = {}, {}, {}
    stems = []
    api = None
    for intermediate in pages:
        stem = os.path.basename(intermediate)[:-len(INTERMEDIATE)]
        stems.append(stem)
        with open(intermediate, encoding="utf-8") as fh:
            doc = json.load(fh)
        api = api or doc.get("pandoc-api-version")
        meta = doc.get("meta", {})
        titles[stem] = title_text(meta) or stem
        if meta_text(meta, "page-role"):
            roles[stem] = meta_text(meta, "page-role")
        source = meta_text(meta, "source-page")
        if source:
            m = re.match(PART_NUMBER, meta_text(meta, "page-part"))
            parents = [p.get("c", "") for p in
                       meta.get("page-parents", {}).get("c", [])]
            parts[stem] = (source, int(m.group(1)) if m else None, parents,
                           meta_text(meta, "page-position"),
                           meta_text(meta, "source-title"),
                           meta_text(meta, "page-role"))
            if meta_text(meta, "source-title") and source not in titles:
                titles[source] = meta_text(meta, "source-title")
    available, used, problems = set(stems), set(), []
    available.add("notes")          # a page the run may write itself
    contents = project.get("contents") or []
    split = False
    if contents:
        expanded = expand_split_sources(contents, stems, titles, parts, roles)
        tree = walk_contents(expanded, available, used, problems,
                             suffix=INTERMEDIATE)
        split = expanded is not contents
    else:
        tree = walk_contents(guess_contents(stems, None, titles, parts, roles),
                             available, used, problems, suffix=INTERMEDIATE)
    return tree, titles, api, problems, split


PROJECT_SAMPLE = "project-sample.yaml"


def project_sample_path():
    """Where a run writes project-sample.yaml, as a message names it."""
    return os.path.relpath(P(os.getcwd()).report(PROJECT_SAMPLE))


def use_project_sample(verb=None):
    """What to do with project-sample.yaml to use it (projectpaths.adopt)."""
    return projectpaths.adopt(project_sample_path(),
                              os.path.relpath(P(os.getcwd()).project_file()), verb)


def write_project_sample(project, contents, notes=(), hint_contents=False):
    """project-sample.yaml, every project setting with its description, as
    the packager writes it (oerconfig.project_sample_values): the project as
    settled, with these contents, and what the sources say for what no file
    of conversion's declares. Returns (path, what the hint gave)."""
    project_schema = oerconfig.load_schema(
        os.path.join(os.path.dirname(HERE), "lib", "schema-project.yaml"))
    values, extra, used = oerconfig.project_sample_values(
        project, DECLARED_PROJECT, BOOK_HINT, contents, hint_contents, notes)
    path = project_sample_path()
    oerconfig.write_project(project_schema, values, path, notes=extra)
    return path, used


def early_project_sample(base, project, targets, check_only):
    """A master's order, written as project-sample.yaml as soon as it's
    read, so a run that stops before packaging (--check-only, or a target
    that fails) still leaves it. The packager writes the sample again at the
    end, with an outline's order when --toc gives one. Not for a book named
    in packaging.yaml's block, which keeps its packaging-sample.yaml."""
    if oerconfig.inline_project(P(base).packaging_file()) and \
            not os.path.isfile(P(base).project_file()):
        return
    path, used = write_project_sample(project, [], hint_contents=True)
    packaged = any(t.format == "html" for t in targets) and not check_only
    if not packaged:
        say(f"Wrote {path} for review, with {', '.join(used)} from "
            f"{BOOK_HINT.get('source')}.")


def metadata_title(base, setting):
    """The title in the file pdf.metadata names, as build-pdf.py reads it,
    which a PDF takes over project.yaml's."""
    path = P(base).named(setting, setting="pdf.metadata")
    if not os.path.isfile(path):
        return ""
    if path.lower().endswith((".yaml", ".yml")):
        command = [*pandocrun.PANDOC, "-f", "markdown", "-t", "json", "--metadata-file", path]
        stdin = ""
    else:
        command = [*pandocrun.PANDOC, "-f", "markdown", "-t", "json", path]
        stdin = None
    result = subprocess.run(command, input=stdin, capture_output=True,
                            text=True, cwd=P(base).run_dir())
    if result.returncode:
        return ""
    try:
        meta = pandocrun.loads(result.stdout).get("meta", {})
    except pandocrun.TooDeep:
        return ""                 # nested past what meta_text reads
    return " ".join(meta_text(meta, "title").split())


BOOK_KINDS = {"epub3": "EPUB", "pdf": "PDF", "latex": "LaTeX"}


def one_page_title(pages):
    """The title of a book of one page, which is the book's: a single Word
    file or Markdown file made a book. Empty for a book of several."""
    if len(pages) != 1:
        return ""
    try:
        with open(pages[0], encoding="utf-8") as fh:
            return title_text(json.load(fh).get("meta", {}))
    except (OSError, ValueError):
        return ""


def name_book_target(target, base, pages):
    """Whether a target that writes a book -- an EPUB, a PDF, a LaTeX
    master -- has the book's name, and the title to give it when no
    configuration does. pages: the target's intermediates. Returns (ok,
    title).

    project.yaml names the book for both halves. Where nothing conversion
    reads names it, a title the sources give (a master file's, or the one
    page's of a book of one) is used, and the run says so; packaging.yaml's project: block names it only for
    packaging, so the run says to move it; and with nothing at all, the
    target isn't written, and the run says where the name goes."""
    if TITLE_DECLARED:
        return True, None
    kind = BOOK_KINDS[target.format]
    has_project = os.path.isfile(P(base).project_file())
    setting = str(target["pdf.metadata"] or "").strip()
    if target.format in ("pdf", "latex") and setting and metadata_title(base, setting):
        return True, None
    packaged = oerconfig.inline_project(P(base).packaging_file())
    if packaged and packaged.get("title"):
        say(f"ERROR: target {target.name} needs the book's title, which "
            f"{PACKAGING_NAME}'s project: block gives, but only packaging "
            f"reads that file, so the {kind} isn't written. Name the book "
            f"where conversion reads it too: in {PROJECT_NAME}, which both "
            f"halves read, or in a project: block in {CONFIG_NAME}.")
        UNNAMED.append(target.name)
        return False, None
    guess, source = BOOK_HINT.get("title"), BOOK_HINT.get("source")
    if not guess:
        guess, source = one_page_title(pages), "its one page"
        if guess:
            # The sample the run writes takes it too, as the EPUB does.
            BOOK_HINT.setdefault("source", source)
            BOOK_HINT["title"] = guess
    if guess:
        say(f"WARNING: {PROJECT_NAME} doesn't name the book, so the {kind} of "
            f"target {target.name} is titled \"{guess}\", as {source} says, "
            "with the identifier "
            f"\"{target.resolved.project['identifier']}\". Name it in "
            f"{PROJECT_NAME}: its identifier and title.")
        return True, guess
    where = (f"Set title in {PROJECT_NAME}" if has_project else
             f"{PROJECT_NAME} names it, with its identifier: {project_sample_path()} "
             "has every project setting to fill in" if not packaged else
             f"Set title in {PACKAGING_NAME}'s project: block and name the "
             f"book where conversion reads it too: in {PROJECT_NAME}, which "
             f"both halves read, or in a project: block in {CONFIG_NAME}")
    say(f"ERROR: target {target.name} needs the book's title, and nothing "
        f"here gives it, so the {kind} isn't written. {where}.")
    UNNAMED.append(target.name)
    return False, None


def write_contents_sample(project, tree):
    """contents names a page the split cut, so it stood for its pieces.
    What it resolved to is written out as project-sample.yaml, for anyone
    who means to arrange the pieces themselves: renamed to project.yaml, it
    names every piece, and a declared piece is left as declared. Written
    once per run, and only when it would differ from what project.yaml
    says; the run's own output never reads it."""
    global CONTENTS_SAMPLE_WRITTEN
    if CONTENTS_SAMPLE_WRITTEN:
        return
    CONTENTS_SAMPLE_WRITTEN = True
    write_project_sample(project, contents_from_tree(tree), [
        "contents names a page the split cut, so the page stood for its "
        "pieces. The contents below are what it resolved to."])
    say(f"contents names a page the split cut; {project_sample_path()} has the "
        f"contents it resolved to: {use_project_sample()} if you mean to "
        "arrange the pieces yourself.")


CONTENTS_SAMPLE_WRITTEN = False


def generated_pages(tree):
    out = []
    for entry in tree:
        if is_generated(entry):
            out.append(entry)
        elif entry[0] == "group":
            out += generated_pages(entry[2])
    return out


def write_generated(target, tree, titles, api, base, work, fragments,
                    language, env, others=None, project=None, withheld=(),
                    sources=None):
    """The pages contents asks the run to write: a contents page, as a
    nested list of links, numbered when the book is, an entry's link in
    the language of its title where others (other_languages) gives one
    other than the book's; and a title page, a verso, and a colophon, the
    book's credits and how this copy was made, each with what the others
    leave to it (lib/colophon.py). A title page's heading is the book's
    title; its entry in the menu and the contents is its own. withheld:
    the kinds the target leaves out (its colophon: off), whose parts stay
    theirs. sources: {page: the page it was cut from} (page_sources)."""
    import colophon
    written = []
    placed = (generated_kinds(tree) & set(colophon.KINDS)) | set(withheld)
    made = colophon.this_run() if generated_kinds(tree) & set(colophon.KINDS) else None
    for entry in generated_pages(tree):
        kind, name, title = entry
        heading = title
        if entry.generate == "toc":
            body = toc_blocks(tree, titles, lambda s: s + ".html", others)
        elif entry.generate in colophon.KINDS:
            body = colophon.page(entry.generate, project or {}, *made, placed=placed,
                                 edition=editions.shown(getattr(target, "edition", None)),
                                 pages=titled_pages(tree, titles), sources=sources,
                                 review=list(REVIEW_COUNTS) if getattr(entry, "review", False)
                                 else None)
            heading = colophon.heading(entry.generate, project or {}, title)
        else:
            continue
        doc = {"pandoc-api-version": api,
               "meta": {"title": {"t": "MetaString", "c": heading}},
               "blocks": body}
        source = os.path.join(work, f"{target.name}-{name}.json")
        with open(source, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        out = os.path.join(target.output_dir, name + ".html")
        command = [*pandocrun.PANDOC, "-f", "json", "-t", "html5", source, "-o", out,
                   "--standalone", "--ascii", *pandocversion.mathml(),
                   "--lua-filter=" + HEADER_FILTER, "-M", f"lang={language}",
                   *html_template(target, base)]
        run(command, env=with_fragments(env, fragments), cwd=P(base).run_dir())
        written.append(out)
    return written


def arrange_notes(target, pages, base, work, fragments, language, env,
                  tree, titles, others=None):
    """Apply notes.numbering and notes.placement to a target's rendered
    pages, grouped and ordered as the book's tree has them, as the EPUB
    groups them (notes.groups), and write the Notes page when placement
    is book. A page the tree leaves out is a group of its own, after
    the rest. A note moved to a page in another language keeps its
    page's, and a group's heading on the Notes page is in its title's
    language (others, other_languages)."""
    numbering = str(target["notes.numbering"])
    placement = str(target["notes.placement"])
    heading = " ".join(str(target["notes.title"] or "").split())
    if numbering == "page" and placement == "page":
        return []
    stems = [os.path.basename(p)[:-len(INTERMEDIATE)] for p in pages]
    rendered = set(stems)
    placed = [g for g in notes_lib.groups(tree, titles) if g[0] in rendered]
    found = {stem for stem, _, _ in placed}
    placed += [(stem, ("unplaced", stem), titles.get(stem) or stem)
               for stem in stems if stem not in found]
    records = []
    for stem, group, title in placed:
        path = os.path.join(target.output_dir, stem + ".html")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            records.append(notes_lib.Page(stem + ".html", fh.read(), group,
                                          title, "html"))
    notes_page = None
    if placement == "book":
        source = os.path.join(work, "notes.json")
        api = json.loads(subprocess.run(
            [*pandocrun.PANDOC, "-f", "markdown", "-t", "json"], input="",
            capture_output=True, text=True, check=True).stdout)["pandoc-api-version"]
        words = [{"t": "Str", "c": w} for w in (heading or "Notes").split()]
        with open(source, "w", encoding="utf-8") as fh:
            # The title as it's given, not read as Markdown (quotes made
            # curly, an @ a citation), and its id the same whatever it
            # says, as in the EPUB.
            json.dump({"pandoc-api-version": api, "meta": {}, "blocks": [
                {"t": "Header", "c": [1, ["notes", [], []], [
                    item for i, w in enumerate(words) for item in ([{"t": "Space"}] if i else [])
                    + [w]]]}]}, fh)
        out = os.path.join(target.output_dir, "notes.html")
        command = [*pandocrun.PANDOC, "-f", "json", "-t", "html5", source,
                   "-o", out, "--standalone", "--ascii", *pandocversion.mathml(),
                   "--lua-filter=" + HEADER_FILTER, "-M", f"lang={language}",
                   "-M", "pagetitle=" + (heading or "Notes"),
                   *html_template(target, base)]
        run(command, env=with_fragments(env, fragments), cwd=P(base).run_dir())
        with open(out, encoding="utf-8") as fh:
            notes_page = notes_lib.Page("notes.html", fh.read(), "notes",
                                        heading or "Notes", "html")
    changed = notes_lib.arrange(records, numbering, placement, notes_page, heading,
                                notes_lib.title_languages(tree, titles, others))
    written = []
    for page in changed:
        path = os.path.join(target.output_dir, page.name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(page.text)
        written.append(path)
    if notes_page is not None and notes_page not in changed:
        os.remove(os.path.join(target.output_dir, "notes.html"))
    elif notes_page is not None:
        written.append(os.path.join(target.output_dir, "notes.html"))
    return written


def linked_files(path):
    """Local files a page links to that aren't pages: the PDF, Word file,
    or slides a course page offers. Copied with the images, but never
    checked by the media gate: a link to a missing file didn't stop a run
    before, and isn't a reason to now."""
    refs = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Link":
                try:
                    refs.append(node["c"][2][0])
                except (KeyError, IndexError, TypeError):
                    pass
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    with open(path, encoding="utf-8") as fh:
        walk(json.load(fh))
    return sorted({parts[0] for parts in map(linked_file, refs) if parts})


def linked_file(ref):
    """A link's target as (the local file it names, the fragment or query
    after it), when that's a file that isn't a page; or None: a page
    (.html) is the split's and the packager's, a target with no extension
    names no file, and one with a scheme isn't the book's."""
    if re.match(r"^[a-zA-Z][\w+.-]*:|^//|^#", ref):
        return None
    target, rest = re.match(r"([^#?]*)(.*)", ref, re.S).groups()
    if re.search(r"\.\w+$", target) and not re.search(r"\.x?html?$", target.lower()):
        return target, rest
    return None


def copy_media(base, output_dir, pages, safe=True, lower=False, scaled=None):
    """Every local image a page refers to, copied beside the page at the
    same relative path: <source>/media/... for what was extracted from a
    .docx, assets/... or wherever for what a Markdown source names. A
    copy keeps the target's pages self-contained, which is what the
    packager assumes. So are the local files a page links to. lower
    (media.lowercase): under its name lowercased, as safe-media.lua writes
    it into the page. scaled (images.downsample): a folder holding scaled
    copies of some, at the same paths, copied in the originals' place;
    never over an original, where a target writes beside the sources."""
    copied, kept = set(), []
    for page in pages:
        for ref in media_references(page) + linked_files(page):
            if ref in copied:
                continue
            src = os.path.normpath(P(base).referenced(unquote(ref)))
            if not os.path.isfile(src):
                continue
            # Under the safe name safe-media.lua wrote into the page;
            # a markdown target writes source, whose references are the
            # author's, so its copies keep the author's names.
            dest = os.path.join(output_dir, output_path(unquote(ref), safe, lower))
            # Never outside the target's folder, whatever the page says:
            # the read check has stopped a page naming a file outside its
            # part, and this is the second net.
            inside = os.path.abspath(output_dir)
            if not os.path.abspath(dest).startswith(inside.rstrip(os.sep) + os.sep):
                die(f"A page names {ref}, which would be copied to {dest}, outside the "
                    "target's folder. Name the file from the part's folder, without "
                    "../ past it. Nothing more was written.")
            if os.path.abspath(dest) == os.path.abspath(src):
                continue
            smaller = os.path.join(scaled, unquote(ref)) if scaled else None
            if smaller and os.path.isfile(smaller) and not (
                    os.path.exists(dest) and os.path.samefile(src, dest)):
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(smaller, dest)
                copied.add(ref)
                continue
            if os.path.exists(dest) and os.path.samefile(src, dest):
                # The author's own file, named in another case, where the
                # target writes beside the sources on a file system that
                # ignores case: copied, it would be renamed.
                kept.append(unquote(ref))
                copied.add(ref)
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(src, dest)
            copied.add(ref)
    if kept:
        say(f"WARNING: {len(kept)} file(s) the pages name lowercased (media.lowercase) are "
            f"the sources' own beside them, which this file system finds in any case, and "
            f"keep their names ({', '.join(kept[:3])}{', ...' if len(kept) > 3 else ''}): "
            "a server that doesn't ignore case won't find them. Write the target to a "
            "folder of its own.")


def scales_images(target, latex_book):
    """Whether images.downsample and images.compress apply to a target:
    one of SCALED_FORMATS, but not a LaTeX book's PDF built from its own
    files (pdf.from: book), which sets the book's own images as its LaTeX
    sizes them."""
    return target.format in SCALED_FORMATS and not (
        latex_book and target.format == "pdf" and str(target["pdf.from"]) == "book")


def images_plan(target):
    """A target's (limit, quality, keep), as downsample.plan_of reads its
    images.downsample and images.compress."""
    return downsample.plan_for(target)[0]


def prepare_downsampled(targets, pages_by_dir, base, work, latex_book=False):
    """images.downsample and images.compress, once per plan (a limit, a
    quality, and whether a JPEG keeps its color's resolution,
    downsample.plan_of): copies of the images wider than the
    limit's times the width they're shown at, scaled to it, and of the
    JPEGs saved at a higher quality, written again at it, in a folder of
    work's, which each target with that plan reads in the originals' place
    (DOWNSAMPLED, by target name). Where a target that ships images keeps
    them whole, the run says how many are wider than they're shown, and by
    how much at most, and how many JPEGs are saved at a high quality,
    once."""
    by_plan, whole = {}, []
    for target in targets:
        if not scales_images(target, latex_book):
            continue
        plan = images_plan(target)
        if downsample.makes_copies(plan):
            by_plan.setdefault(plan, []).append(target)
        else:
            whole.append(target)

    def pages_of(group):
        return sorted({p for t in group for p in pages_by_dir.get(t.pages_dir, [])})
    if by_plan and downsample.Image is None:
        die(downsample.INSTALL)
    for plan, group in sorted(by_plan.items(),
                              key=lambda item: (item[0][0], item[0][1] or 0, item[0][2])):
        limit, quality, keep = plan
        folder = os.path.join(work, "downsample-" + downsample.plan_name(*plan))
        counts = downsample.scale(downsample.measure(base, pages_of(group)), limit, folder,
                                  quality, keep)
        say(downsample.report(counts, limit, quality, downsample.plan_for(group[0])[1]))
        for target in group:
            DOWNSAMPLED[target.name] = folder
    if whole:
        line = downsample.warning(downsample.measure(base, pages_of(whole)),
                                  [t.name for t in whole] if by_plan else ())
        if line:
            say(line)


# --------------------------------------------------------------------------
# 5. reports
# --------------------------------------------------------------------------

def deck_documents(pages, decks, work):
    """A JSON file of the deck each page is part of, for the output
    check: a deck's page, its presentation, or a piece the split cut
    from it, named for the deck and what the split named it after two
    hyphens (one--part-a.html). Returns its path."""
    documents = {}
    for page in pages:
        stem = os.path.splitext(os.path.basename(page))[0]
        documents[page] = max((d for d in decks if stem == d or stem.startswith(d + "--")),
                              key=len, default=stem)
    path = os.path.join(work, "documents.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(documents, fh)
    return path


def judge_alt_text(seen_file, rows_file, placeholders=(), base=".", per_source=False):
    """The alt text an author gave (the filter's IMAGE_ALT_SEEN rows),
    judged by the rules a deck's pictures are judged by (alttext.py), and
    each that needs a person added to the report's rows: a file name, a
    word such as "image", a camera's name for a file, a description Office
    generated, a web page's title, a credit. So is alt text no rule names
    that a different image has too, in the book or, for decks
    (per_source), the deck, the alt text the sidecar decided compared but
    not reported: images are told apart by their files' bytes, found from
    base as the media are, so one picture in two pages' files is one. One
    the filter reported as too long gets the reason beside that one."""
    if not os.path.exists(seen_file):
        return
    rules = alttext.placeholder_rules(placeholders)
    with open(seen_file, encoding="utf-8", newline="") as fh:
        seen = sorted({tuple((row + ["", ""])[:5]) for row in csv.reader(fh) if len(row) >= 3})
    rows = []
    if os.path.exists(rows_file):
        with open(rows_file, encoding="utf-8", newline="") as fh:
            rows = [row for row in csv.reader(fh) if any(row)]
    found = {}
    for index, (image, source, alt, src, decided) in enumerate(seen):
        if not decided:
            found[index] = alttext.problem(alt, rules, limit=None, src=src or image)
    files = {image: P(base).referenced(unquote(src or image))
             for image, _source, _alt, src, _decided in seen}
    groups = {}
    for index, (image, source, alt, src, decided) in enumerate(seen):
        if found.get(index) is None:
            groups.setdefault(source if per_source else "", []).append(index)
    for indexes in groups.values():
        shared = alttext.shared([(seen[i][0], seen[i][2]) for i in indexes],
                                lambda image: alttext.digest(files[image], image))
        for at, others in shared.items():
            if not seen[indexes[at]][4]:
                found[indexes[at]] = ("shared", alttext.shared_reason(others))
    changed = False
    for index, problem in sorted(found.items()):
        if problem is None:
            continue
        image, source, alt = seen[index][:3]
        why = alttext.reason(*problem)
        same = [row for row in rows if len(row) >= 5 and (row[0], row[2], row[4])
                == (image, source, alt)]
        for row in same:
            row[3] += "; " + why
        if not same:
            rows.append([image, "", source, why, alt, "", ""])
        changed = True
    if changed:
        with open(rows_file, "w", encoding="utf-8", newline="") as fh:
            sidecars.plain_writer(fh, lineterminator="\n").writerows(rows)


def write_report(rows_file, report, header, noun, sidecar=None, hint=None):
    """Sort and deduplicate the collected rows into a report, or remove a
    stale report when nothing is outstanding -- the file existing at all
    is the signal that there is work to do."""
    rows = []
    if os.path.exists(rows_file):
        # Rows, not lines: a field can hold a line end (an image's current
        # alt text, as OpenIntro writes its descriptions over several lines),
        # and sorting the lines took such a row apart.
        with open(rows_file, encoding="utf-8", newline="") as fh:
            rows = sorted({tuple(row) for row in csv.reader(fh) if any(row)})
    if not rows:
        if os.path.exists(report):
            os.remove(report)
        return rows
    with open(report, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        fh.write(header + "\n")
        sidecars.csv_writer(fh, lineterminator="\n").writerows(rows)
    say(f"Wrote {report} ({len(rows)} {noun}).")
    if sidecar:
        say(f"Fill in the second column, then append the rows to {sidecar}.")
    if hint:
        say(hint)
    return rows


# What the Markdown and AsciiDoc targets can't write as it was, from the
# notes markdown-source.lua makes as it writes them. The Word target's are
# docxtarget.LOSSES.
SOURCE_TARGET_LOSSES = {
    "example-list": "an example list is written as a numbered list: read back, "
                    "its numbering no longer runs on through the document",
    "figure-table": "a figure holding only a table is written as the table, the "
                    "figure's caption and id its own: read back, it's a table",
    "header-column-dropped": "a table's header column is written without it: "
                             "no marker class is set for this combination",
    "footnote-paragraphs": "a footnote of several paragraphs becomes one "
                           "(an AsciiDoc footnote is one paragraph)",
    "math-in-definition-list": "display math in a definition list is written inline",
    "address-colons": "an address's \"::\" is written percent-encoded, which a "
                      "server reads as the same address",
    "title-quotes": "a link title's double quotes become typographic ones",
    "alt-quotes": "an alt text's double quotes become typographic ones",
    "root-index": "a root with an index is written as Asciidoctor reads it; "
                  "Pandoc's reader cuts the formula short",
    # EPUB, and Word for a frame (target-blocks.lua)
    "frame": "a frame becomes a link to what it shows, a video's own page for a video",
    "remote-image": "an image on another server becomes a link to it, named by its alt text",
    # EPUB, Word, PDF, LaTeX, and PowerPoint (players.lua)
    "medium": "a video or a sound that can't play there becomes its description, a link to it "
              "where it's on another server",
    "file-link": "a link to a local file, or to a page the EPUB doesn't hold, keeps only its text "
                 "(the output check lists it too)",
    # Word, and any writer without styles or ARIA (target-blocks.lua)
    "screen-reader-pair": "text hidden from a screen reader beside the same said for a "
                          "screen reader alone is left out, since the file can hide neither: "
                          "the screen reader's words are kept, for every reader",
    # AsciiDoc and Word (target-blocks.lua)
    "alt-formula": "a formula in an image's alt text is written as its text, which an "
                   "alt text holds alone: read back, it's text",
}
FIDELITY_KINDS = dict(docxtarget.LOSSES, **SOURCE_TARGET_LOSSES)


def collect_losses(path, target, stem, losses):
    """The rows the filter wrote for one page, added to losses."""
    if losses is None or not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            kind, _, detail = line.rstrip("\n").partition("\t")
            if kind:
                losses.append((target, stem, kind, detail))


def write_fidelity(losses, report):
    """What each target's files can't carry, one row per page and kind,
    and a line per target on stderr; or no report when there's nothing.
    Known before writing, from each page's AST; a Word target's so far."""
    from collections import Counter
    if not losses:
        if os.path.exists(report):
            os.remove(report)
        return
    with open(report, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        w = sidecars.csv_writer(fh, lineterminator="\n")
        w.writerow(["Target", "Page", "Loss", "Detail", "What happens"])
        for target, page, kind, detail in losses:
            w.writerow([target, page, kind, detail, FIDELITY_KINDS.get(kind, "")])
    for target in sorted({row[0] for row in losses}):
        kinds = Counter(kind for t, _, kind, _ in losses if t == target)
        say(f"{target}: {sum(kinds.values())} thing(s) its files can't carry "
            "(" + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items()))
            + f"); see {os.path.basename(report)}.")


def write_page_reports(collected, reports, paths, targets, work):
    """What the filter found in the pages and a person has to settle or may
    want to know, once for a book: the collected rows as reports, and what
    has no report said.

    A PowerPoint deck's own reports are its checks', about the deck itself,
    written before it was converted (deckrun.py); what the filter finds in
    its intermediate is the same deck's, and isn't reported again."""
    missing = [] if PPTX_RUN else write_report(
        collected["captions_missing"], reports["table_captions_missing"],
        "Label,Description,Source,Excerpt,Drafted by,Reviewed",
        "table(s) needing a description", paths["table_captions"])
    if not PPTX_RUN:
        write_report(
            collected["alt_missing"], reports["image_alt_missing"],
            "Image,Alt,Source,Reason,CurrentAlt,Drafted by,Reviewed",
            "image(s) needing alt text", paths["image_alt"],
            "Use [decorative] in the Alt column for images that carry no "
            "meaning.")
        write_bare_links(collected["bare_links"], reports["bare_links_new"],
                         paths["bare_links"])
        warn_math_keep(paths["math_keep"], collected["math_kept"],
                       [key for key in set(sidecars.MATH_SETTINGS.values())
                        if not any(t[key] for t in targets)])
        warn_unreviewed(paths)
    warn_title_numbers(collected["title_numbers"])
    say_title_formulas(collected["title_formulas"],
                       [t.name for t in targets if t.format not in ("markdown", "source")])
    say_headings_moved(collected["headings_moved"])
    if PPTX_RUN:
        deck_math_report(collected, reports, paths, targets, work)
    else:
        write_report(collected["math"], reports["math_repaired"],
                     "Kind,Page,Before,After", "math repair(s)", None,
                     "Each is an equation's characters repaired, math "
                     "typed as text made an equation, or an en dash in text "
                     "made a minus sign; math.repair_equations, "
                     "math.from_text, and math.minus_in_text turn them off.")
    write_report(collected["spacers"], reports["spacer_images"],
                 "Image,Source,Width,Action", "spacer image(s) handled")
    write_report(collected["ids_renamed"], reports["ids_renamed"],
                 "Page,Id,Kept by,Renamed,New id", "id(s) renamed", None,
                 "Two elements on one page had each of these ids, and a "
                 "link to one reaches the element that kept it; where a "
                 "link meant the other, give one of them another id in "
                 "the source.")
    labels = {row[0] for row in missing}
    if missing and len(labels) < len(missing):
        # The sidecar is keyed on the label alone, so one description
        # would be applied to every table sharing that label.
        say("Note: the same label appears in more than one document.")
        say("Only one description can apply per label; check the Source "
            "column.")


def write_bare_links(rows_file, report, sidecar):
    """The bare links no sidecar row decides, one row per address with the
    pages it's on and the text before its first use; or no report when
    there are none. And a word about sidecar rows that match no bare link
    in the book, which are most likely a mistyped address."""
    import csv
    found = []
    if os.path.exists(rows_file):
        with open(rows_file, encoding="utf-8", newline="") as fh:
            found = [row for row in csv.reader(fh) if len(row) >= 5]
    new, seen = {}, set()
    for status, url, title, source, context in (r[:5] for r in found):
        seen.add(url)
        if status != "new":
            continue
        entry = new.setdefault(url, {"title": title, "sources": [],
                                     "context": context})
        if source not in entry["sources"]:
            entry["sources"].append(source)
    if new:
        with open(report, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
            w = sidecars.csv_writer(fh, lineterminator="\n")
            w.writerow(["URL", "Replacement", "Title", "Source", "Context",
                        "Drafted by", "Reviewed"])
            for url in sorted(new):
                e = new[url]
                w.writerow([url, "", e["title"], "; ".join(e["sources"]),
                            e["context"], "", ""])
        say(f"Wrote {report} ({len(new)} bare link(s) with no row in "
            f"{os.path.basename(sidecar)}).")
        say(f"Copy the rows into {sidecar}; fill in a Replacement, a Title, "
            "or neither to keep a link as it is.")
    elif os.path.exists(report):
        os.remove(report)
    if sidecar and os.path.exists(sidecar):
        with sidecars.opened(sidecar) as fh:
            rows = [r for r in sidecars.csv_rows(fh) if r and r[0].strip()
                    and r[0].strip().lower() != "url"]
        stale = [r[0].strip() for r in rows if r[0].strip() not in seen]
        if stale:
            say(f"{len(stale)} row(s) in {os.path.basename(sidecar)} match no "
                "bare link in the book: "
                + ", ".join(stale[:3]) + (" ..." if len(stale) > 3 else ""))


# --------------------------------------------------------------------------

ARCHIVE_FLAGS = ("--fetch", "--insecure-urls")
ARCHIVE_VALUED = ("--store", "--into")


def given_archive(arguments):
    """The archive a command line's arguments give first, or None: the
    path to a project archive comes before every option, so that it's
    never taken for the value of one convert.py passes to
    build-cartridge.py (--toc FILE, --package NAME)."""
    return arguments[0] if arguments and not arguments[0].startswith("-") else None


def archive_option_started(arguments):
    """(the argument, the options it starts, joined by "or") for the first
    argument that is the start of an option extracting an archive (--fet
    for --fetch), or None: the parser takes options only in full, and
    such a start is a mistake, never build-cartridge.py's."""
    for argument in arguments:
        name = argument.split("=", 1)[0]
        if not name.startswith("--") or len(name) < 3:
            continue
        started = [o for o in ARCHIVE_FLAGS + ARCHIVE_VALUED if o != name and o.startswith(name)]
        if started:
            return argument, " or ".join(sorted(started))
    return None


def without_archive_options(arguments):
    """A command line's arguments less the options that only say how an
    archive is extracted, for the run in the folder it's extracted into."""
    kept, skip = [], False
    for argument in arguments:
        if skip:
            skip = False
        elif argument in ARCHIVE_FLAGS:
            pass
        elif argument in ARCHIVE_VALUED:
            skip = True
        elif not argument.startswith(tuple(f"{v}=" for v in ARCHIVE_VALUED)):
            kept.append(argument)
    return kept


def from_archive(path, args):
    """The archive at path checked and extracted for this run (the
    module's description): the folder it's extracted into. Stops the run
    where it can't be."""
    import archives
    if args.fetch:
        import fetching
        store = os.path.abspath(args.store) if args.store else None

        def fetch(data, manifest):
            wanted = fetching.wanted(data, manifest)
            for line in fetching.plan_lines(wanted, store, args.insecure_urls):
                say(line)
            try:
                fetching.complete(data, wanted, store=store, sandboxed=not args.no_sandbox,
                                  insecure=args.insecure_urls)
            except fetching.Stop as error:
                raise archives.Stop(str(error))
            say(f"Fetched and checked {len(wanted)} file(s).")
    else:
        fetch = None
    shown = projectpaths.shown(path)
    if os.path.isdir(path):
        die(f"{shown} is a folder: give a project's folder with -d, and unpack-project.py "
            "--check checks a bag's. Nothing was converted.")
    try:
        checked, folder = archives.extract(path, args.into, fetch=fetch, outputs=False,
                                           as_sources="book")
    except archives.Stop as error:
        die((f"{shown}: " + str(error)).replace("Nothing was extracted.",
                                                "Nothing was extracted or converted."))
    for warning in checked.warnings:
        say(f"WARNING: {warning}")
    where = os.path.relpath(folder) if not os.path.relpath(folder).startswith("..") \
        else folder
    if checked.kind == "project":
        project = checked.manifest.get("project", {})
        outputs = sum(1 for e in checked.manifest.get("files", [])
                      if e.get("role") == archives.projectarchive.OUTPUT_ROLE)
        say(f"{shown}: a project archive of {projectpaths.shown(project.get('identifier', ''))} "
            f"version {projectpaths.shown(project.get('version', ''))}, extracted into "
            f"{projectpaths.shown(where)}{os.sep}; building it there."
            + (f" Its {outputs} output(s) weren't extracted, since this run makes its own: "
               "unpack-project.py extracts them, and --replicate compares a build with them."
               if outputs else ""))
    else:
        say(f"{shown}: a BagIt bag without TextbookImprover's manifest, its files extracted "
            f"as the sources of the part book, in {projectpaths.shown(where)}{os.sep}src"
            f"{os.sep}book{os.sep}; building it there.")
    return folder


def main():
    global TRACE, DECK_RUN, PPTX_RUN, DECK_MATH, MATH_KEEP_PAGES
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    # Options only in full: what this parser doesn't know is passed to
    # build-cartridge.py, so an abbreviation it took (--check for
    # --check-only, --fet for --fetch) would never reach it, or would be
    # taken here and still given to the runs this one starts.
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        usage="%(prog)s [ARCHIVE] [options]",
        description="Convert the .docx files here, one output per target; or, given a "
                    "project archive first (ARCHIVE), extract it into a folder of its own "
                    "and build it there.",
        epilog="Anything else is passed to build-cartridge.py: --zip, "
               "--toc FILE, --check, --include-all-html.")
    projectpaths.add_part_option(parser)
    # A part's run started by the run of the whole project, which holds
    # the project's lock already.
    parser.add_argument("--locked", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--untargeted", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("-d", "--dir", default=None, metavar="DIR",
                        help="the project's folder (default: the current one); a path "
                             "given to another option is then read from DIR")
    parser.add_argument("--quiet", action="store_true",
                        help="don't trace each command as it runs")
    parser.add_argument("--into", metavar="FOLDER",
                        help="with a project archive given first, the folder it's extracted "
                             "into and built in (default: one named after it, in the current "
                             "folder), which mustn't be there or must be empty")
    parser.add_argument("--fetch", action="store_true",
                        help="with a thin project archive given first, fetch the files it "
                             "lists by URL before anything is built, saying first from where "
                             "(lib/fetching.py)")
    parser.add_argument("--store", metavar="FOLDER",
                        help="with --fetch, where fetched files are kept by hash "
                             "(~/.cache/textbookimprover/fetched)")
    parser.add_argument("--insecure-urls", action="store_true", default=None,
                        help="with --fetch, take http: addresses and certificates that aren't "
                             "valid; each file is still checked by its hash")
    parser.add_argument("--linked-documents", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--src-status", action="store_true",
                        help="say how each part's sources differ from what its upstream "
                             "file (project.parts.<part>.from) unpacks to, the files added, "
                             "changed, and removed, and stop")
    parser.add_argument("--strip-sources", nargs="?", const="private",
                        choices=("private", "bare"), metavar="LEVEL",
                        help="take the metadata about its people out of the part's own "
                             "files in src/<part>/ (private, or bare), each original kept "
                             "in originals/<part>/, and move Windows' marks of a download "
                             "there: once, on a part with no from, before remediating")
    parser.add_argument("--check-only", action="store_true",
                        help="read, gate, pre-pass, filter, and write the "
                             "reports, then stop: no output directory is "
                             "written and nothing is packaged")
    presets.add_options(parser)
    parser.add_argument("--trust-latexmkrc", action="store_true", default=None,
                        help="build a LaTeX book's own PDF with the book's .latexmkrc or "
                             "latexmkrc, which latexmk runs as Perl: for a book of your own, "
                             "never one from elsewhere; with --trust-latex yes")
    parser.add_argument("--latexmkrc", action="store_true",
                        help="--trust-latexmkrc's old name, kept until after 1.0")
    latextrust.add_option(parser, help=latextrust.HELP.replace(
        "(the default)", "(the default, but onlysafe for a project archive given first)"))
    parser.add_argument("--active-content", choices=ACTIVE_CHOICES, default=None,
                        metavar="HOW",
                        help="what the run does where the book holds what can run in a "
                             "reader's browser or a document's reader: a script, an event "
                             "handler, a frame's own page, a script's address, a frame given "
                             "the camera or more, a page's whole address sent to another "
                             "site, a link's ping, raw Office markup that fetches or runs, "
                             "any file the active-content report lists, or an SVG or a PDF "
                             "in a target once it's built, the run's own PDFs among them. "
                             "refuse stops the run; strip takes it out of the pages, the "
                             "header and footer, the template the run writes, and each "
                             "target's SVGs and PDFs, inside its EPUB, Word, and PowerPoint "
                             "files too, a WARNING saying what was done with each kind, and "
                             "stops for a file it copies as it is that holds what it can't "
                             "take out (an Office file, a deck, one in the pass-through "
                             "folder); allow (the default) keeps it, the report naming it. "
                             "refuse or strip for a book from elsewhere")
    parser.add_argument("--allow-read", action="append", default=[], metavar="FOLDER",
                        help="let a LaTeX book's LaTeX, and the LaTeX a page supplies, read "
                             "LaTeX's own files (a package, a class, a bibliography, an "
                             "\\input) in FOLDER, outside the project, for this run; may be "
                             "given again. Not a picture, nor the system's folders, the home "
                             "folder, or a dot folder. A build made with it can't be packed")
    parser.add_argument("--allow-read-anyway", action="append", default=[], metavar="FOLDER",
                        help="as --allow-read, for a folder it refuses (a system folder, a "
                             "drive's, one behind a dot name), with your eyes open: never "
                             "the whole file system, your home folder or one holding it, nor /root; "
                             "may be given again")
    parser.add_argument("--allow-remote-pictures", action="store_true", default=None,
                        help="leave a picture or a medium a page names by URL as it is, "
                             "where it otherwise stops the run: a page's readers fetch it "
                             "as they read, but the sandbox has no network, so a Word file "
                             "or a PDF comes out without such a picture and a PowerPoint "
                             "file that has one isn't written, and each has a link to a "
                             "video or a sound; util/import-files.py --fetch saves "
                             "each picture into the project instead, for every target")
    parser.add_argument("--no-sandbox", action="store_true", default=None,
                        help="convert without the sandbox (bubblewrap, or Landlock) that "
                             "keeps a run to the project, its programs, and output/, with no "
                             "network; for a book you trust, on a machine where neither "
                             "works")
    parser.add_argument("--sandbox-env", action="append", default=[], metavar="NAME",
                        help="keep the environment variable NAME inside the sandbox, which "
                             "keeps only TextbookImprover's own list; may be given again")
    parser.add_argument("--sandbox-read", action="append", default=[], metavar="PATH",
                        help="show the file or folder PATH inside the sandbox, read-only, "
                             "for a program that needs it; may be given again. The read "
                             "checks still take only what a part may read, and --allow-read")
    parser.add_argument("--max-memory", metavar="SIZE",
                        help="the memory each program the run starts may use (6G, 6000M; 0 "
                             "for no limit); by default three quarters of the machine's")
    parser.add_argument("--max-time", metavar="TIME",
                        help="the processor time each program the run starts may use (7200, "
                             "90m, 2h; 0 for no limit); by default 2h")
    parser.add_argument("--max-file-size", metavar="SIZE",
                        help="the largest file each program the run starts may write (8G, "
                             "500M; 0 for no limit); by default 8G")
    parser.add_argument("--max-processes", metavar="N",
                        help="how many more processes and threads than you have when the "
                             "run begins its programs may start (0 for no limit); by "
                             "default 2048")
    parser.add_argument("--max-document-size", metavar="SIZE",
                        help="what a Word file among the sources, or a Word or PowerPoint "
                             "reference document, may unpack to in all, by what its zip says "
                             "of its parts, and a deck among them, or the pictures and PDFs in "
                             "another zip among them, that unpacks to more than twice the "
                             "file's own size (1G, 500M; 0 for no limit); by default 256M")
    parser.add_argument("--jobs", type=int, metavar="N",
                        help="how many LaTeX builds, or Pandoc conversions, run side by "
                             "side; by default as many as fit in three quarters of the "
                             "machine's memory, at 4 GB a build and 2 GB a conversion, up to "
                             "the processors and four")
    parser.add_argument("--draft", action="store_true",
                        help="build where the project's manifest (ti-archive.yaml) would "
                             "stop the run, its inputs changed under the release it "
                             "records, and mark the build a draft, not a release, in the "
                             "build record and the colophon")
    parser.add_argument("--new-version", nargs="?", const="", default=None, metavar="V",
                        help="write project-revised.yaml beside project.yaml, with "
                             "project.version V or, without V, the manifest's version (or "
                             "the project's) with its last number raised, and stop: for a "
                             "new release of your own book")
    parser.add_argument("--new-adapter", action="append", default=[], metavar="NAME",
                        help="write project-adapted.yaml beside project.yaml, making the "
                             "book an adaptation with NAME its adapter: a new identifier, "
                             "the original in project.based_on, its authors kept; and stop. "
                             "May be given again; with --publisher, --editor, --title, and "
                             "--new-version V for the adaptation's own")
    parser.add_argument("--new-author", action="append", default=[], metavar="NAME",
                        help="as --new-adapter, for changes that make a new work: NAME its "
                             "author in place of the original's, who are credited as the "
                             "work it's based on")
    parser.add_argument("--publisher", metavar="NAME",
                        help="with --new-adapter or --new-author, the adaptation's "
                             "publisher; without it, none")
    parser.add_argument("--editor", action="append", default=[], metavar="NAME",
                        help="with --new-adapter or --new-author, an editor of the "
                             "adaptation's; may be given again")
    parser.add_argument("--title", metavar="TITLE",
                        help="with --new-adapter or --new-author, the adaptation's title, "
                             "where it isn't the original's")
    parser.add_argument("--relicense", metavar="LICENSE",
                        help="with --new-adapter or --new-author, the adaptation's license "
                             "in place of the original's; with --holder or --permission")
    parser.add_argument("--holder", metavar="NAME",
                        help="with --new-adapter or --new-author, the original's copyright "
                             "holder, whom you are or act for: it's theirs to adapt and "
                             "relicense, whatever its license")
    parser.add_argument("--permission", metavar="TEXT",
                        help="with --new-adapter or --new-author, the holder's permission to "
                             "adapt or relicense the original, as it should be printed")
    parser.add_argument("--permission-file", metavar="FILE",
                        help="as --permission, read from FILE")
    parser.add_argument("--rebuild", action="store_true",
                        help="build every target and package, whatever its stamp says "
                             "(as make -B does), keeping the caches in output/work/")
    parser.add_argument("--clean", action="store_true",
                        help="empty output/ first, its caches too, and build everything; "
                             "only an output/ a run made, never through a link")
    parser.add_argument("--allow-unknown-keys", action="store_true",
                        help="report settings this version does not know "
                             "about instead of refusing them")
    parser.add_argument("--quick", action="store_true",
                        help="check the output without epubcheck, the Nu HTML "
                             "checker, and veraPDF, even where they're "
                             "installed (check-output.py --quick)")
    parser.add_argument("--wcag", action="store_true",
                        help="check the output against WCAG's machine-testable criteria "
                             "too: axe-core on its pages, presentations, and EPUBs, with "
                             "Playwright, and veraPDF's WCAG 2.2 machine profile on its "
                             "PDFs, with its WCAG modules from VERAPDF_WCAG; what they find "
                             "is a note, never an error (check-output.py --wcag)")
    wcag.add_choices(parser)
    parser.add_argument("--verbose", action="store_true",
                        help="with --wcag, a note for each element axe-core names and each "
                             "check veraPDF failed, where each rule's are otherwise counted "
                             "in one (check-output.py --verbose)")
    started = list(sys.argv)
    archive = given_archive(sys.argv[1:])
    if archive is not None:
        del sys.argv[1]
    args, passthrough = parser.parse_known_args()
    TRACE = not args.quiet
    # --wcag's browser is in a virtual environment, whose Python the whole
    # run is to have (lib/playwrightenv.py); the run in the sandbox has it.
    if args.wcag and not args.quick and not os.environ.get(sandbox.INSIDE):
        playwrightenv.restart(__file__, started, [args.dir or os.getcwd()] + [
            given for given in (archive, args.into) if given], say)
    # One moment for the whole run, given to every program it starts as
    # SOURCE_DATE_EPOCH: the person's, or the run's start, so its outputs
    # are dated alike (lib/tiversion.py).
    global MOMENT
    try:
        MOMENT = tiversion.one_moment()
    except tiversion.BadMoment as exc:
        die(f"{exc}. Nothing was converted.")
    # And one answer for the copy's commit, which the colophon and the
    # build record both name, found here, outside the sandbox.
    tiversion.one_commit()
    global LATEXMKRC, ALLOW_ARGS, ALLOW_REMOTE, ACTIVE, TRUST, TRUST_SAID, TRUST_RECORD
    # A run in the sandbox, or a part's, is this one started again: what
    # it said before isn't said twice.
    again = bool(os.environ.get(sandbox.INSIDE))
    if args.latexmkrc:
        if not (again or args.locked):
            say("WARNING: --latexmkrc is --trust-latexmkrc's old name, kept until after 1.0; "
                "give --trust-latexmkrc.")
        args.trust_latexmkrc = True
    # The presets and the options they set (lib/presets.py): a project
    # archive is built at --trust-latex onlysafe unless told otherwise,
    # and a looser level given is said, as against a preset.
    settled = presets.settle(
        args, {"trust_latex": "onlysafe" if archive is not None else "yes"},
        against={"trust_latex": "onlysafe"} if archive is not None else None,
        against_source="a project archive's default")
    if args.trust_latex != "yes" and args.trust_latexmkrc:
        if "trust_latexmkrc" in settled.explicit:
            die(f"--trust-latexmkrc runs a LaTeX book's own latexmk settings, and "
                f"{settled.named(args, 'trust_latex')} builds no LaTeX book; give one or the "
                "other. Nothing was converted.")
        args.trust_latexmkrc = False
    for line in [] if again or args.locked else settled.lines():
        say(line)
    LATEXMKRC = args.trust_latexmkrc
    # An unpacker the run starts goes without its own sandbox where the run
    # goes without one (--no-sandbox, or a preset's).
    UNPACK_ARGS[:] = ["--no-sandbox"] if args.no_sandbox else []
    TRUST = args.trust_latex
    TRUST_SAID = settled.named(args, "trust_latex")
    TRUST_RECORD = {"level": TRUST, "preset": settled.preset,
                    "looser": settled.looser_written()}
    ACTIVE = None if args.active_content == "allow" else args.active_content
    for how in ("refuse", "strip"):
        ACTIVE_OPTION[how] = settled.named(args, "active_content") if ACTIVE == how \
            else f"--active-content {how}"
    # The list of files LaTeX attaches that the checks keep, read once
    # here, where a list that doesn't read stops the run before anything
    # is built, not in the middle of a check (lib/knownattachments.py).
    import activecontent
    import knownattachments
    try:
        activecontent.known_files()
    except knownattachments.Problem as exc:
        die(f"The list of files LaTeX attaches to a PDF doesn't read: {exc}. "
            "Nothing was converted.")
    if ACTIVE:
        os.environ[pagefooter.ACTIVE_VARIABLE] = ACTIVE
    else:
        os.environ.pop(pagefooter.ACTIVE_VARIABLE, None)
    ALLOW_REMOTE = args.allow_remote_pictures
    # The limits first, so that every program this run starts, and the run
    # in the sandbox, has them: the memory for this run too, the processor
    # time for the programs it starts alone (lib/limits.py).
    global LIMITS
    try:
        LIMITS = limits.Limits.given(args.max_memory, args.max_time, args.jobs,
                                     args.max_file_size, args.max_processes,
                                     args.max_document_size)
    except ValueError as exc:
        die(f"{exc}. Nothing was converted.")
    # The processes counted once, outside the sandbox, whose own count is
    # its own; the run inside it inherits the limit.
    LIMITS.apply(count_processes=not os.environ.get(sandbox.INSIDE))
    if not os.environ.get(sandbox.INSIDE):
        for line in LIMITS.warnings():
            say(line)
    SANDBOX_ENV[:] = sandbox_names(args.sandbox_env)
    SANDBOX_READ[:] = sandbox_paths(args.sandbox_read)
    NAMED_PATHS[:] = [full_path(path) for path in
                      args.sandbox_read + args.allow_read + args.allow_read_anyway]
    sys.argv[1:] = with_full_paths(sys.argv[1:])
    # Before the run moves to the project's folder, so a folder given
    # from where it was started is that one.
    try:
        allowed = texreads.allow(args.allow_read, anyway=args.allow_read_anyway)
    except ValueError as exc:
        die(f"{exc}. Nothing was converted.")
    ALLOW_ARGS = [a for folder in allowed
                  for a in ("--allow-read-anyway" if folder in texreads.OVERRIDDEN
                            else "--allow-read", folder)]
    for folder, why in [] if again else texreads.OVERRIDDEN.items():
        say(f"WARNING: --allow-read-anyway {folder}: --allow-read would refuse it, since "
            f"{why}. LaTeX may read its own files there for this run, as you asked.")
    for folder in [] if again else allowed:
        say(f"WARNING: --allow-read: LaTeX may read its own files (packages, classes, "
            f"bibliographies, \\input files, not pictures) in {folder}, outside the project, "
            "for this run. A target whose build runs LaTeX (a PDF, and every target of a "
            "LaTeX book) can't be packaged once it's built so, since the project doesn't "
            "hold what it read: build-cartridge.py refuses it until it's built again "
            "without --allow-read.")
    if args.clean and (args.check_only or args.src_status):
        die(f"--clean empties output/ to build everything, and "
            f"{'--check-only' if args.check_only else '--src-status'} builds nothing. "
            "Nothing was converted.")
    if args.verbose and not args.wcag and not again:
        import pdfcheck
        say(pdfcheck.WCAG_ALONE)
    if wcag.choices_given(args) and not args.wcag and not again:
        say(wcag.CHOICES_ALONE)
    # A range message's file named from where the run was started.
    ranges = os.environ.get(isbnranges.VARIABLE, "")
    if ranges.strip() and ranges.strip().lower() != "off":
        os.environ[isbnranges.VARIABLE] = os.path.abspath(ranges)
    shortened = archive_option_started(passthrough)
    if shortened:
        die(f"{projectpaths.shown(shortened[0])} isn't an option; give {shortened[1]} in "
            "full. Nothing was converted.")
    stray = [a for a in passthrough if not a.startswith("-") and a.lower().endswith(
        (".tiproj", ".tiproj.zip"))]
    if archive is None and stray:
        die(f"{projectpaths.shown(stray[0])} looks like a project archive: give it first, "
            f"before every option (convert.py {projectpaths.shown(stray[0])} --quick). "
            "Nothing was converted.")
    if archive is None and (args.fetch or args.store or args.into
                            or "insecure_urls" in settled.explicit):
        die("--into, --fetch, --store, and --insecure-urls are for a project archive given "
            "first, before every option (fetch-project.py fetches for a project's folder). "
            "Nothing was converted.")
    if archive is not None:
        if args.dir is not None:
            die(f"-d names a project's folder, and {projectpaths.shown(archive)} is an archive "
                "to build in a folder of its own (--into); give one or the other. Nothing "
                "was converted.")
        if (args.store or "insecure_urls" in settled.explicit) and not args.fetch:
            die("--store and --insecure-urls are --fetch's. Nothing was converted.")
        args.dir = from_archive(archive, args)
        # The runs this one starts, and its record, see the folder as -d,
        # and the level an archive is built at, which they'd otherwise take
        # for a project folder's.
        sys.argv[1:] = ["-d", args.dir] + without_archive_options(sys.argv[1:]) + (
            [latextrust.OPTION, args.trust_latex]
            if "trust_latex" not in settled.explicit and not settled.preset else [])
    if args.dir is not None:
        try:
            os.chdir(args.dir)
        except OSError as exc:
            die(f"-d {args.dir}: {exc.strerror or exc}. Nothing was converted.")
    base = os.getcwd()
    # A run started among a project's sources or outputs is told where
    # the project is: it doesn't take the folder it's in for a book, and
    # doesn't adopt the project it finds above.
    above = projectpaths.inside_project(base)
    if above:
        die(f"{base} is inside the project {above}, among its sources or its outputs. Run "
            f"this from the project's folder, or give it with -d {above}. Nothing was "
            "converted.")
    if args.linked_documents:
        die(projectpaths.lines(
            "--linked-documents is unpack-cartridge.py's option, and a run takes it from "
            "the part's from in project.yaml:", "", "      from:",
            "        file: upstream/course.imscc", "        options: [--linked-documents]", "",
            "Nothing was converted."))
    part_folders(base)
    why = projectpaths.not_a_project(base)
    if why:
        die(f"{why} Nothing was converted.")
    # From here on a file of the project's is named from its folder, by
    # this run and by the tools it starts.
    projectpaths.name_from_project(base, stdout=True)
    # Everything in a project's folder is the project's to read, so some
    # folders can't be one.
    why = projectpaths.refused_root(base)
    if why:
        die(f"{base} can't be a project's folder: {why}. Nothing was converted.")
    try:
        laid = sorted(e.name for e in os.scandir(P(base).top("src")))
    except OSError:
        laid = []
    # And a settings file that's a pipe is opened by nothing: many places
    # read one, the first of them a few lines on.
    why = (projectpaths.refused_link(base, laid) or projectpaths.outward_link(base)
           or projectpaths.settings_not_files(base))
    if why:
        die(f"{why}. Nothing was converted.")
    why = outline_problem(base, passthrough)
    if why:
        die(f"{why} Nothing was converted.")
    if not again:
        propose(base, args)

    for required in (FIGURE_FILTER, MATH_FILTER, TITLE_FILTER, MEDIA_FILTER,
                     HEADER_FILTER, PAGE_CSS):
        if not os.path.isfile(required):
            die(f"Missing {required} -- save it alongside this script.")
    # A run builds one part, so a project whose targets are made from
    # more than one is a run of each, started here, one after another.
    global PART, DEFAULT_PART, PART_KIND, PART_ARGS, BESIDE_ARGS
    parts, DEFAULT_PART = project_parts(base)
    old = old_places(base)
    if old:
        die(f"{CONFIG_NAME} sets {', '.join(old)}, which isn't read: a part's sidecars are "
            "in sidecars/<part>/ under their standard names, and its drafts and reports "
            "are written to output/reports/<part>/. Take the setting out, and move a "
            "sidecar it named to sidecars/<part>/ under its standard name. Nothing was "
            "converted.")
    # Before the parts' runs and the sandbox, once: the ISBN agency's
    # ranges are in a cache outside the project, or fetched.
    if not (args.locked or again or args.src_status):
        isbn_hyphens(base)
    if not args.locked:
        # output/ is the run's own, and one run at a time writes it.
        projectpaths.claim_output(base)
        projectpaths.lock(base)
        if args.clean:
            refuse_before_clean(base, parts, args)
            # Emptied by the run that holds the lock, before anything is
            # put in it; a part's run that a project's run started finds
            # it emptied.
            emptied = projectpaths.clean_output(base)
            say(f"--clean: output/ is emptied ({emptied} thing(s) in it, caches too), "
                "and everything is built.")
    # The run's temporary files, and those of every program it starts,
    # are kept in the project and cleared by the next run.
    projectpaths.use_tmp(base, empty=not args.locked)
    # TeX's variable tree and caches are the run's own too, in that folder,
    # taken out by the run that holds the lock when it ends: one an earlier
    # run wrote, a book at --trust-latex yes among them, is never read as
    # TeX's own.
    sandbox.use_own_tex(base, ends_here=not args.locked)
    # Each target is built beside its folder and swapped in when it's
    # built; what a stopped run left of its builds is put right first.
    if not args.locked:
        for name in projectpaths.settle(base):
            say(f"NOTE: output/{name}/ is put back as it was: an earlier run stopped "
                "while replacing it, and this run builds it again.")
    if projectpaths.build_beside(base):
        BESIDE_ARGS = ["--beside"]
    # The build record is the run's that holds the lock, written when it
    # ends (lib/buildrecord.py); a part's run leaves its own part.
    global RECORD_BASE, RECORD_CHECKS
    if not (args.locked or args.check_only or args.src_status) \
            and projectpaths.builds_beside():
        import buildrecord
        buildrecord.clear_fragments(base)
        RECORD_BASE = base
        RECORD_CHECKS = "quick" if args.quick else "wcag" if args.wcag else "full"
    # The release the project's manifest records, compared with its inputs
    # before any part is read (lib/projectarchive.py), by the run that
    # holds the lock.
    if not (args.locked or args.check_only or args.src_status):
        identity_check(base, parts, args.draft)
    wanted = [name for name in parts if name in targets_parts(base, DEFAULT_PART)]
    # A part no target names is still unpacked and checked, its reports
    # written for its sidecars, nothing built: its decisions can be made
    # before anything is built from it.
    untargeted = [name for name in parts if name not in wanted] if not args.part else []
    global UNTARGETED
    UNTARGETED = args.untargeted
    if args.part:
        if args.part not in parts:
            die(f"--part {args.part}: the project's parts are "
                f"{', '.join(parts) or 'none'}. Nothing was converted.")
        PART = args.part
    elif len(wanted) > 1 or untargeted:
        # Each part is there before the first is built, where a part's run
        # looks for the pages of another that the project's licenses name
        # (left_to_other_parts). One that can't be unpacked stops as its own
        # run would, here, and the others are built, as they were when each
        # part was unpacked by its own run.
        stopped = {}
        if not (args.check_only or args.src_status) and project_setting(base, "licenses"):
            for name, kind in parts.items():
                if kind != "files" and part_setting(base, name, "licenses") is None \
                        and upstream_here(base, name):
                    try:
                        unpack_upstream(base, name, empty_only=True)
                    except SystemExit as exc:
                        stopped[name] = exc.code if isinstance(exc.code, int) else 1
                        say(f"The part {name} is left out of this run, which goes on to "
                            "the others.")
        worst = max(stopped.values(), default=0)
        wanted = [name for name in wanted if name not in stopped]
        untargeted = [name for name in untargeted if name not in stopped]
        for name in part_order(base, wanted):
            say(projectpaths.lines("", f"Part {name} (src/{name}/):"))
            done = subprocess.run([sys.executable, os.path.abspath(__file__),
                                   "--part", name, "--locked"]
                                  + without_dir(sys.argv[1:]))
            worst = max(worst, done.returncode)
        for name in untargeted:
            say(projectpaths.lines(
                "", f"Part {name} (src/{name}/), which no target names: checked, its reports "
                f"written, nothing built. A target with part: {name} builds it."))
            done = subprocess.run([sys.executable, os.path.abspath(__file__),
                                   "--part", name, "--locked", "--untargeted"]
                                  + without_dir(sys.argv[1:]))
            worst = max(worst, done.returncode)
        return worst
    else:
        PART = wanted[0] if wanted else DEFAULT_PART
    PART_KIND = parts.get(PART)
    if PART != DEFAULT_PART and PART_KIND not in ("slides", None) and not again \
            and not part_setting(base, PART, "identifier"):
        say(f"WARNING: the part {PART} has no identifier of its own (project.parts."
            f"{PART}.identifier), so what's packaged from it carries the project's: an "
            f"LMS would take its cartridge and {DEFAULT_PART}'s for one course, the "
            "second imported over the first.")
    PART_ARGS = ["--part", PART]
    projectpaths.set_part(PART, base)
    global PART_BASE
    PART_BASE = base

    # What of Pandoc's data folders a run leaves alone (lib/pandocrun.py).
    for line in [] if again else pandocrun.notices():
        say(line)

    # Unpacked before the sandbox, which shows the sources read-only.
    # A part no target names is unpacked as a run that builds would, unless
    # the person asked for --check-only, and then checked (UNTARGETED).
    asked_check_only = args.check_only
    if UNTARGETED:
        args.check_only = True
    if not again and unpack_upstream(base, PART, check_only=asked_check_only,
                                     status=args.src_status):
        # Nothing of the part's is there to check until a run unpacks it.
        return 0
    if args.src_status:
        return 0
    # A part project.yaml names and src/ doesn't hold: said here, where
    # the first step to list the part's sources ended in a traceback.
    if not os.path.isdir(P(base).sources()):
        die(f"The part {PART} has no folder: {PROJECT_NAME} names it (project.parts.{PART}), "
            f"and src/{PART}/ isn't there. Make the folder and put the part's sources in it, "
            f"or take the part out of {PROJECT_NAME}. Nothing was converted.")
    # A part reads only its own folders: a link among its sources or its
    # sidecars that leads out of them stops the run before anything is
    # read through it.
    linked = projectpaths.outside_links(base, PART)
    if linked:
        for link, real in linked:
            say(f"ERROR: {link} is a link to {real}, which leads out of the part's own "
                "folder.")
        die(f"Stopping: {len(linked)} link(s) among the part's sources or sidecars lead out of "
            f"them, and a part reads only its own folders (src/{PART}/, sidecars/{PART}/). "
            "Put a copy of each file in the link's place. Nothing was converted.")
    check_kinds(base)
    check_sidecars_folder(base)
    refuse_large_sources(base, PART)

    def before(run):
        # Outside the sandbox, where the sources can be written, once the
        # sandbox is known: --strip-sources parses the files in it (run).
        if args.strip_sources:
            strip_sources(base, PART, args.strip_sources, run)
        elif first_run_unpacked(base):
            report_source_metadata(base, PART, run)
        report_downloads(base, PART)
    # What's left is read and built inside the sandbox: this run starts
    # itself again there, and waits.
    code = enter_sandbox(base, args, before)
    if code is not None:
        return code
    import deckrun
    # A deck's reference document beside the decks is their look, not a
    # deck (slides.reference_doc).
    looks = {os.path.normcase(os.path.abspath(resolve_path(base, name)))
             for name in oerconfig.reference_docs(P(base).config_file())}
    decks = [name for name in deckrun.deck_sources(base, saved=False)
             if os.path.normcase(os.path.abspath(P(base).source(name))) not in looks]
    # Decks in another format, saved as PowerPoint before they're read
    # (save_other_decks), are PowerPoint decks for what the folder is,
    # but beside decks written in Markdown, which a slides run reads
    # alone, as it did before such decks were read.
    others = decksave.other_decks(base)
    book_here = bool(book_sources(base)) or latex_book_here(base)
    markdown_here = [n for n in book_sources(base) if n.lower().endswith(".md")]
    targets, project = load_targets(base, args.allow_unknown_keys,
                                    decks_only=bool(decks or others) and not book_here,
                                    pptx_decks=bool(decks or (others and not markdown_here)),
                                    markdown_decks=bool(markdown_here))
    # LuaLaTeX can't date a PDF by a moment past 2038 (latexbuild.late_moment).
    import latexbuild
    late = latexbuild.late_moment(MOMENT[0]) \
        if any(target.format == "pdf" for target in targets) else None
    if late:
        say(f"WARNING: {late}.")
        os.environ[latexbuild.DATE_SAID] = "1"
    # An audience that isn't one stops the run before anything is built:
    # a page meant for instructors alone would otherwise go to learners.
    from bookcontents import audience_problems
    wrong = audience_problems(project.get("contents"))
    if wrong:
        die("; ".join(wrong[:3]) + (f"; and {len(wrong) - 3} more" if len(wrong) > 3 else "")
            + ". An audience names who a page or group is for: learners, instructors, or "
            "mentors, or a list of them. Nothing was built.")
    global STRIP
    if not args.check_only:
        STRIP = (project.get("strip_metadata") or "private", project.get("keep_metadata") or [])
    ACTIVE_OUTCOME.clear()
    record_active()
    report_active_content(base, PART)
    # A folder is a book or a set of slides: slides when project.kind says
    # so, or when it says nothing and the folder holds decks alone.
    slides = KIND_DECLARED == "slides" or (KIND_DECLARED is None and bool(decks or others)
                                           and not book_here)
    edition_problems(targets, slides, project)
    if decks and not slides:
        say(f"NOTE: {len(decks)} PowerPoint deck(s) here are left out ("
            + ", ".join(decks[:4]) + (", ..." if len(decks) > 4 else "")
            + "): a deck isn't a page of a book. In a part of their own, decks are "
            "slides, each checked and remediated: a folder beside this one in src/, "
            f"named in {PROJECT_NAME} under project.parts with kind: slides.")
    if others and not slides:
        say(f"NOTE: {len(others)} deck(s) in other formats here are left out ("
            + ", ".join(others[:4]) + (", ..." if len(others) > 4 else "")
            + "): a deck isn't a page of a book. In a part of their own, decks are "
            "slides, each saved as PowerPoint, checked, and remediated: a folder beside "
            f"this one in src/, named in {PROJECT_NAME} under project.parts with kind: "
            "slides.")
    if slides and others and markdown_here and not decks:
        say(f"NOTE: {len(others)} deck(s) in other formats here are left out ("
            + ", ".join(others[:4]) + (", ..." if len(others) > 4 else "")
            + f"): the part {PART}'s slides are its decks written in Markdown, and a slides "
            "run reads one kind of deck for now.")
        others = []
    if slides and decks and markdown_here:
        # The two kinds' runs write the same reports, PowerPoint decks'
        # from the decks themselves (deckrun.py) and Markdown decks' from
        # the filter, so a part holds one kind.
        die(f"The part {PART} is slides, with {len(decks)} PowerPoint deck(s) and "
            f"{len(markdown_here)} written in Markdown ({decks[0]}, {markdown_here[0]}). "
            "Put each kind in a part of its own, a folder in src/ named in "
            f"{PROJECT_NAME} under project.parts with kind: slides: a slides run reads "
            "one kind of deck for now. Nothing was converted.")
    if slides and others:
        would = save_other_decks(base, alone=not decks, looks=looks,
                                 check_only=args.check_only)
        decks = [name for name in deckrun.deck_sources(base)
                 if os.path.normcase(os.path.abspath(P(base).source(name))) not in looks]
        if would and not decks:
            sys.exit(0)
    # Pandoc 3.9 introduced the options this script relies on. Earlier
    # versions accept most of the command line and quietly do something
    # else: 3.6 and older write grid tables without cell spans, so a table
    # with merged cells loses them without any warning. A slides run of
    # PowerPoint decks reads and writes them itself, and needs no Pandoc,
    # unless a target of another format than source converts them.
    converting = [t for t in targets if t.format != "source"] \
        if slides and not DECK_RUN and not args.check_only else []
    if not slides or DECK_RUN or converting:
        why = (" Target(s) " + ", ".join(t.name for t in converting) + " convert the "
               "PowerPoint decks, through Pandoc; a run whose targets are all format "
               "source needs none.") if converting else ""
        if shutil.which("pandoc") is None:
            die("pandoc not found. Version 3.9 or later is required." + why)
        version = subprocess.run(pandocrun.VERSION, capture_output=True,
                                 text=True).stdout.split()[1]
        if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < (3, 9):
            die(f"Pandoc {version} is too old; 3.9 or later is required." + why)
    global PASSTHROUGH
    PASSTHROUGH = str(project.get("passthrough", "_pt") or "").strip("/")
    audience_variant_problems(base)
    orphan_variant_problems(base, targets, project)
    globals()["VARIANT_FILES"] = VARIANT_FILES | {
        os.path.basename(p) for files in audience_variants(base).values()
        for p in files.values()}
    for target in targets:
        target.variants = variant_sources(base, target)
        for setting in OWN_FILES:
            path = own_file(target, setting, base)
            if path and setting == "docx.reference_doc":
                checked_reference(target, setting, path, str(target[setting]).strip(),
                                  after=" Nothing was converted.")
    language = project["language"]
    first = targets[0]        # sidecars and reports are book-level settings,
    global WORD_HEADINGS, WORD_DELETIONS, LATEX_MAIN, LATEX_MACROS
    WORD_HEADINGS = str(first["word.headings"] or "keep")
    LATEX_MAIN = [str(entry).strip() for entry in (first["latex.main"] or [])
                  if str(entry).strip()]
    LATEX_MACROS = str(first["latex.macros"] or "").strip()
    WORD_DELETIONS = str(first["word.tracked_deletions"] or "accept")
    global FIX_NAMES
    FIX_NAMES = bool(first["media.fix_names"])
    #                           which the configuration keeps out of targets
    # A source a program would take for one of its options, before any is
    # read (named_as_options).
    option_like = named_as_options(base)
    if option_like:
        die("A source's name can't begin with a hyphen (-), since the programs a run starts, "
            "Pandoc and latexmk among them, would read it as one of their options and "
            "not as a file. Rename " + ", ".join(option_like) + ", and any setting that "
            "names " + ("it" if len(option_like) == 1 else "them") + ", and run again. "
            "Nothing was converted.")
    # Two source targets write the same copies unless they differ in the one
    # setting of their own; nothing breaks, but one of them is wasted work.
    seen_sources = {}
    for target in targets:
        if target.format == "source":
            mode = str(target["compatibility_mode"])
            if mode in seen_sources:
                say(f"WARNING: {seen_sources[mode]} and {target.name} both have "
                    f"format source and compatibility_mode {mode}, so they write "
                    "the same copies; one of them would do.")
            else:
                seen_sources[mode] = target.name

    paths = {key: P(base).sidecar(first[f"sidecars.{key}"])
             for key in ("table_captions", "image_alt", "table_headers",
                         "page_names", "bare_links", "math_keep", "slide_titles",
                         "reading_order", "drawn_lists", "languages")}
    for key, default in (("table_captions", "table-captions.csv"),
                         ("image_alt", "image-alt.csv"),
                         ("bare_links", "bare-links.csv"),
                         ("table_headers", "table-headers.csv"),
                         ("page_names", "page-names.csv"),
                         ("math_keep", "math-keep.csv"),
                         ("slide_titles", "slide-titles.csv"),
                         ("reading_order", "reading-order.csv"),
                         ("drawn_lists", "drawn-lists.csv"),
                         ("languages", "languages.csv")):
        check_sidecar(paths[key], f"sidecars.{key}", default, base)
    # How many of the sidecars' values were drafted, and checked, for a
    # colophon whose entry asks (review: true), here and in the EPUB's
    # and the PDF's builds, which read them from the part's work folder.
    REVIEW_COUNTS[:] = reviewcounts.counts(paths)
    counted = P(base).work_file(reviewcounts.NAME)
    os.makedirs(os.path.dirname(counted), exist_ok=True)
    with projectpaths.open_below(P(base).top(), counted, encoding="utf-8") as fh:
        json.dump([list(item) for item in REVIEW_COUNTS], fh)
    # What's built, once a deck in another format is saved as PowerPoint
    # into the work folder and the sidecars are UTF-8: a target whose stamp matches
    # its last build's isn't, and a part whose targets are all up to date
    # isn't read, though its package is still asked whether it is.
    # A part with a target to build is read for all of them, so that its
    # reports cover every one; the up-to-date ones aren't built.
    every = list(targets)
    current = []
    if projectpaths.builds_beside() and not args.check_only:
        try:
            stamp_targets(base, targets, latex_book_here(base))
        except PermissionError as exc:
            name = os.path.relpath(exc.filename, P(base).top())
            die(f"Stopping: {name} can't be read ({exc.strerror}). Give the user running this "
                "permission to read it, and run again. Nothing was converted.")
        build, current = targets_to_build(
            targets, rebuild=args.rebuild,
            together=("source",) if slides and not DECK_RUN else ())
        if not build:
            recheck_outputs(base, every, args, slides=slides)
            record_part(base, every)
            if slides:
                return package_decks(base, args, passthrough, 1 if SAVE_FAILED else 0)
            return package_book(base, every, [], project, passthrough, args)
    reports = {key: P(base).report(first[f"reports.{key}"])
               for key in ("table_captions_missing", "image_alt_missing",
                           "bare_links_new", "fidelity",
                           "table_headers_new", "table_headers_report",
                           "page_names_new", "page_names_report",
                           "media_unresolved", "spacer_images",
                           "output_check", "math_repaired", "ids_renamed",
                           "slide_titles_new", "reading_order_new", "drawn_lists_new",
                           "slides_check",
                           "languages_new")}
    pptx_code, pptx_targets = 0, targets
    if slides and not DECK_RUN:
        DECK_MATH = {} if converting else None
        code = slides_run(base, decks, targets, project, paths, reports, args, first,
                          archive=not converting, math=DECK_MATH)
        if not converting:
            return package_decks(base, args, passthrough, code)
        # The decks converted, as decks written in Markdown are, but read by
        # pptxsource.py; their copies are written, and their reports are
        # deckrun's, about the decks themselves.
        DECK_RUN = PPTX_RUN = True
        pptx_code, targets = code, converting
    if DECK_RUN and not PPTX_RUN:
        others = [n for n in book_sources(base) if not n.lower().endswith(".md")]
        if latex_book_here(base):
            others.append("its LaTeX")
        if others:
            say(f"NOTE: what else src/{PART}/ holds is left out ("
                + ", ".join(others[:4]) + (", ..." if len(others) > 4 else "")
                + "): it's slides (project.kind), and its decks are the files "
                "written in Markdown.")

    work = P(base).temp_dir("convert-")
    try:
        MATH_KEEP_PAGES = deck_math_keep(paths, work) if PPTX_RUN else ""
        # Where the filters read the sidecars they read themselves: a copy
        # in UTF-8 of one in a code page the run couldn't rewrite.
        filter_reads = {key: sidecars.filter_copy(paths[key], work) for key in FILTER_SIDECARS}
        collected = {key: os.path.join(work, key) for key in
                     ("captions_missing", "alt_missing", "alt_seen", "spacers",
                      "media_unresolved", "bare_links", "captions_applied",
                      "math", "math_places", "math_minus_places", "math_kept",
                      "title_numbers",
                      "ids_renamed", "headings_moved", "title_formulas")}
        env = dict(os.environ)
        env.update({
            # For html-source.lua: a page's <title> that repeats the
            # book's name after its own loses it.
            "BOOK_TITLE": str(project.get("title") or ""),
            "TABLE_CAPTIONS_MISSING": collected["captions_missing"],
            "IMAGE_ALT_MISSING": collected["alt_missing"],
            "IMAGE_ALT_SEEN": collected["alt_seen"],
            "BARE_LINKS_FOUND": collected["bare_links"],
            "CAPTIONS_APPLIED": collected["captions_applied"],
            "SPACER_LOG": collected["spacers"],
            "IDS_RENAMED": collected["ids_renamed"],
            "MATH_REPAIRED": collected["math"],
            "MATH_PLACES": collected["math_places"],
            "MATH_MINUS_PLACES": collected["math_minus_places"],
            "MATH_KEPT": collected["math_kept"],
            "TITLE_NUMBERS": collected["title_numbers"],
            "TITLE_FORMULAS": collected["title_formulas"],
            "HEADINGS_MOVED": collected["headings_moved"],
            "MEDIA_UNRESOLVED": collected["media_unresolved"],
            "MEDIA_STRICT": "1" if first["media.strict"] else "",
        })

        docs = [] if DECK_RUN else source_documents(base)

        # ---- 3. fragments, per target ----------------------------------------
        fragments = {}
        fragment_files = set()
        for target in targets:
            pair = []
            for key in ("header", "footer"):
                source = fragment_source(target[key], base, work,
                                         f"{target.name}-{key}")
                if source:
                    fragment_files.add(source)
                pair.append(render_fragment(
                    source, os.path.join(work, f"{target.name}-{key}.html")))
            fragments[target.name] = landmark_fragments(*pair, work, target.name)

        # ---- 1. read ----------------------------------------------------------
        # Every file that becomes a page is found before any is read, so
        # two that would be one page stop the run before either is.
        markdown = [] if PPTX_RUN else markdown_sources(base, fragment_files, decks=DECK_RUN)
        if PPTX_RUN:
            say(f"Slides: {len(decks)} PowerPoint deck(s), each converted on its own: "
                + ", ".join(f"{t.name} ({t.format})" for t in targets) + ".")
        elif DECK_RUN:
            say(f"Slides: {len(markdown)} deck(s) written in Markdown (project.kind), "
                "each converted on its own: " + ", ".join(
                    f"{t.name} ({t.format})" for t in targets) + ".")
        adoc, adoc_order, imagesdir, adoc_header = (([], [], "", None) if DECK_RUN
                                                    else asciidoc_sources(base))
        output_dirs = [t.output_dir for t in targets]
        latex_main = [] if DECK_RUN else latex_masters(base, skip=output_dirs)
        master = latex_main[0] if latex_main else None
        if master and TRUST != "yes":
            # Its drawings are LaTeX's to render, for every target, and its
            # preamble and macros are LaTeX of its own.
            die(f"The part is a LaTeX book ({master}), and {TRUST_SAID} builds "
                "none: LaTeX renders its drawings for every target, from its own preamble "
                "and macros. --trust-latex yes runs its LaTeX, for a book you trust. Nothing "
                "was converted.")
        # images.downsample and images.compress make their copies with
        # Pillow: without it, said before a page is read rather than once
        # they all are.
        if downsample.Image is None and any(
                scales_images(t, bool(master)) and downsample.makes_copies(images_plan(t))
                for t in targets):
            die(downsample.INSTALL)
        named = {page_name_of(n) for n in list(docs) + markdown + adoc}
        hand = [] if DECK_RUN else hand_pages(base, named)
        web = [] if DECK_RUN else html_sources(base, named, set(hand))
        check_page_names([docs, markdown, adoc, web,
                          [f"{PASSTHROUGH}/{h}.html" for h in hand]]
                         + ([decks] if PPTX_RUN else []))
        stems = read_to_json(base, docs, env, work)
        stems += read_markdown_to_json(base, markdown, env, decks=DECK_RUN and not PPTX_RUN)
        if PPTX_RUN:
            stems += read_pptx_to_json(base, decks, env, work, paths)
            pptx_code = pptx_code or (1 if DECKS_UNCONVERTED else 0)
        adoc_stems = read_asciidoc_to_json(base, adoc, env, imagesdir)
        resolve_asciidoc_xrefs(base, adoc_stems)
        stems += adoc_stems
        if adoc_order:
            BOOK_HINT.update(master_hint(
                adoc_order, adoc_header,
                contents_declared=bool(project.get("contents"))))
        latex_parts = []
        if master:
            tex_stems, tex_order, tex_header, latex_parts = read_latex_to_json(
                base, latex_main, env, work, declared_titles(project.get("contents")))
            # An .html file with the name of one of the book's pages is one
            # an earlier run wrote beside it, as html_sources takes one named
            # after a Word file; read, it would replace the page it came
            # from (FINC 308's cartridge's pages, which an unpacking that
            # stopped halfway left beside its masters).
            beside = [n for n in web if n[:-5] in tex_stems
                      or safe_stem(n[:-5]) in tex_stems]
            if beside:
                say(f"{len(beside)} .html file(s) here have the names of the "
                    "LaTeX book's pages (" + ", ".join(beside[:3])
                    + (", ..." if len(beside) > 3 else "") + "), so they're "
                    "taken as pages an earlier run wrote beside it, and not read.")
                web = [n for n in web if n not in beside]
            if web and not named:
                say(f"Reading {len(web)} .html file(s) as sources alongside "
                    f"the LaTeX book. A page finished by hand belongs in "
                    f"{PASSTHROUGH}/, which is copied as it stands.")
            check_page_names([docs, markdown, adoc, web,
                              [s + ".tex" for s in tex_stems]])
            fill_namerefs(base, tex_stems)
            resolve_asciidoc_xrefs(base, tex_stems, "LaTeX")
            stems += tex_stems
            BOOK_HINT.update(master_hint(
                tex_order, tex_header, "LaTeX", documents=len(latex_main) > 1,
                contents_declared=bool(project.get("contents"))))
        if BOOK_HINT.get("contents"):
            early_project_sample(base, project, targets, args.check_only)
        for target in targets:
            if web and target.format == "html" and os.path.abspath(
                    target.output_dir) == os.path.abspath(P(base).sources()):
                die(f"Target {target.name} writes its pages beside the "
                    "sources, which would overwrite the .html sources. Give "
                    "it an output_dir of its own.")
        # A chapter a program cut into files, each but the first said to go
        # on with the page before it (contents' continues).
        joined, problems = joined_pages(project.get("contents"))
        for problem in [] if DECK_RUN else problems:
            say(f"WARNING: {problem}.")
        # For html-source.lua, here and where a page's variant is read.
        env["BOOK_PAGES"] = str(
            len(declared_pages(project.get("contents")) - {page for page, _whole in joined})
            or len(stems) + len(hand) + len(web))
        html_stems = read_html_to_json(base, web, env, work)
        stems += html_stems

        # ---- 1.5 the header pre-pass -------------------------------------
        # On the .docx files themselves, because the evidence the guess
        # reads there -- repeat-header rows, bold, shading -- doesn't
        # survive Pandoc's reader; on an HTML source's intermediate, where
        # it does (a <th>, a <strong>). One run, so the book has one
        # report and one new-rows file. A sidecar row whose key matches no
        # table is warned about and set aside, with a sample sidecar
        # without it.
        # Text deleted with tracked changes vanishes on reading unless the
        # book says to keep it; say so, since nothing else would.
        if WORD_DELETIONS == "accept":
            import wordrepairs
            import zipfile
            with_deletions = []
            for name in docs:
                with zipfile.ZipFile(P(base).source(name)) as z:
                    if "word/document.xml" in z.namelist() and wordrepairs.count_deletions(
                            bags.read_member(z, "word/document.xml").decode("utf-8", "replace")):
                        with_deletions.append(name)
            if with_deletions:
                say(f"WARNING: {len(with_deletions)} Word file(s) have text deleted with tracked "
                    "changes, which won't appear: " + ", ".join(with_deletions[:5])
                    + (", ..." if len(with_deletions) > 5 else "")
                    + ". word.tracked_deletions: strike keeps it, struck through.")
        prepass = [P(base).source_arg(d) for d in docs] + [P(base).raw(s)
                                for s in list(html_stems) + (tex_stems if master else [])]
        # Each variant's tables too, under the variant's own name, which
        # its filter looks them up by (SOURCE_FILE_STEM): a Word variant's
        # tables had been judged against its page's, place by place. An
        # HTML variant's reading goes by a copy named for the variant.
        if not DECK_RUN:
            for stem, path in every_variant(base, targets, set(stems)):
                if path.endswith(".docx"):
                    prepass.append(os.path.abspath(path))
                elif path.endswith(".html"):
                    read = read_variant(base, stem, path, work, env)
                    named = os.path.join(work, "prepass", variant_key(path) + ".json")
                    os.makedirs(os.path.dirname(named), exist_ok=True)
                    shutil.copyfile(read, named)
                    prepass.append(named)
            stop_on_slips()
        if prepass:
            env["TABLE_HEADERS_RESOLVED"] = os.path.join(work,
                                                        "table-headers.json")
            run(["python3", HEADERS_TOOL, "--from-run"] + prepass
                + ["--sidecar", paths["table_headers"], "--sidecar-checked",
                   "--new", reports["table_headers_new"],
                   "--report", reports["table_headers_report"],
                   "--resolved", env["TABLE_HEADERS_RESOLVED"],
                   "--resolved-html", os.path.join(work, "table-headers-html.json")], cwd=P(base).run_dir())
        if not PPTX_RUN:
            say_unread(base, {page_name_of(s + ".") for s in stems} | set(hand),
                       (".md",) if DECK_RUN else SOURCE_EXTENSIONS)
        if not stems:
            import latexsource
            below = sorted(os.path.join(d, m) for d in os.listdir(P(base).sources())
                           if os.path.isdir(P(base).source(d)) and not d.startswith(".")
                           and os.path.abspath(P(base).source(d)) not in
                           {os.path.abspath(o) for o in output_dirs}
                           for m in latexsource.masters(P(base).source(d)))
            die("No .docx, .md, .adoc, .html, or LaTeX files here, so there is "
                "nothing to convert." + unpacked_elsewhere(base)
                + (f" {len(below)} whole LaTeX document(s) are in a folder below: "
                   + ", ".join(below[:4]) + (", ..." if len(below) > 4 else "")
                   + ". latex.main can name them, by path or pattern "
                   f"({os.path.dirname(below[0])}/*.tex)." if below else ""))
        warn_about_leftovers(base, stems, fragment_files, web)

        # ---- 2. the gate ------------------------------------------------------
        media_gate(base, stems, collected["media_unresolved"],
                   reports["media_unresolved"],
                   {(t.format not in SOURCE_TARGETS,
                     bool(t["media.lowercase"]) and t.format in LOWERCASED)
                    for t in targets},
                   given_back=all(t.format == "source" for t in targets)
                   and epub_upstream(base) is not None,
                   targets=targets,
                   readings=lambda target: read_variants(base, target, work, env))

        # Past the gate, this run will finish and the reports at the end
        # will be written with whatever is outstanding. Clear them now so
        # one left behind by an earlier run cannot survive into a run that
        # has nothing to report. Doing it here rather than at the top means
        # a run that stops at the gate leaves the previous reports intact.
        # A PowerPoint deck's own reports were written before it was
        # converted (deckrun.py), and are this run's.
        for key in (("spacer_images", "ids_renamed") if PPTX_RUN else (
                "table_captions_missing", "image_alt_missing", "spacer_images",
                "math_repaired", "ids_renamed")):
            if os.path.exists(reports[key]):
                os.remove(reports[key])

        # ---- 2.5 each page's language, once for every target ---------------
        settle_languages(base, stems, project, paths,
                         [] if DECK_RUN else hand_pages(base, stems),
                         sorted({s for t in targets for s in t.variants if s not in stems}))

        # ---- 4. filter and split, once per filter stage ---------------------
        css_header = os.path.join(work, "head.html")
        with open(css_header, "w", encoding="utf-8") as fh, \
                open(PAGE_CSS, encoding="utf-8") as css:
            fh.write("<style>\n" + css.read() + "</style>\n")
        pages_by_dir = {}
        source_variants = []
        here, asked, joined = {*stems}, [] if DECK_RUN else joined, []
        for page, whole in asked:
            if {page, whole} <= here:
                joined.append((page, whole))
            elif whole in here:
                # No builder says so, since one that isn't there is most often
                # in its page by then.
                say(f"WARNING: page listed in contents but not on disk: {page}, which continues "
                    f"{whole}.")
        if joined:
            say(f"{len(joined)} page(s) made the end of the page each goes on with, as contents "
                "has it (continues): " + ", ".join(
                    f"{page} ({whole})" for page, whole in joined[:5])
                + (f", and {len(joined) - 5} more" if len(joined) > 5 else ""))
        for target in targets:
            if target.pages_dir in pages_by_dir:
                continue
            fenv = filter_env(target, base, paths, env, filter_reads)
            # The targets these pages are filtered for, a variant's alone,
            # for the note on pictures' descriptions (say_title_formulas).
            fenv["TITLE_TARGETS"] = " ".join(t.name for t in targets
                                             if t.pages_dir == target.pages_dir)
            raw = read_variants(base, target, work, env)
            fenv["IMAGE_ALT"] = variant_alt_rows(base, target.variants.items(),
                                                 fenv["IMAGE_ALT"], work)
            variant_languages(base, target, raw, project)
            variant_stems = [s for s in raw if s not in stems]
            pages = filter_pages(base, stems + variant_stems, target, fenv,
                                 raw, {s: variant_key(target.variants[s]) for s in raw},
                                 joined=joined)
            active_pages(pages, base)
            if not DECK_RUN and any(t.format == "source" and not t.current
                                    and t.pages_dir == target.pages_dir for t in targets):
                source_variants = filter_source_variants(base, targets, stems, target,
                                                         fenv, work, env)
            if target["links.rewrite_publisher"]:
                rewrite_publisher_links(pages)
            pages = joinpages.join(pages, joined, INTERMEDIATE)
            pages_by_dir[target.pages_dir] = split_pages(
                target, pages, paths, reports,
                splitting=any(int(t["pages.split_level"]) > 0 for t in targets))
            drop_stale_pages(target.pages_dir, pages_by_dir[target.pages_dir])
        report_languages(project, reports, paths, wholes=whole_book_outputs(
            targets, bool(master), book_packaged(targets, base)))
        # Formulas in running text the pages set in display style, kept so
        # by the targets that ask (math.display_style_in_text, math-repair.lua).
        line = display_style_said(targets)
        if line:
            say(line)

        if args.check_only:
            if not PPTX_RUN:
                judge_alt_text(collected["alt_seen"], collected["alt_missing"],
                               first["images.alt_placeholders"] or (), base, DECK_RUN)
            write_page_reports(collected, reports, paths, targets, work)
            say("Check only: the reports are written; nothing was rendered "
                "or packaged.")
            return 0

        # ---- 4.6 hand-written pages ------------------------------------------
        hand = [] if DECK_RUN else hand_pages(base, stems)
        if hand:
            say(f"{len(hand)} hand-written page(s): " + ", ".join(hand))
        for target in targets:
            if target.pages_dir in pages_by_dir and not any(
                    p.endswith(stem + INTERMEDIATE) for stem in hand
                    for p in pages_by_dir[target.pages_dir]):
                written_hand = read_hand_pages(base, hand, target.pages_dir, env,
                                               target.variants)
                for path in written_hand:
                    settle_page_language(path, LANGUAGES[
                        os.path.basename(path)[:-len(INTERMEDIATE)]])
                pages_by_dir[target.pages_dir] += written_hand
        hand_stems = set(hand)
        if not DECK_RUN:
            for pages in pages_by_dir.values():
                contents_name_a_page(base, project, pages)

        # ---- 4.62 each license entry's sentence, at the end of its pages ----
        # The book's license beside its originals' (project.based_on): a
        # reading of the licenses, said, not a stop.
        import lineage
        for problem in lineage.license_problems(project):
            say(f"WARNING: {problem}. This is a reading of the license, not legal advice.")
        if DECK_RUN:
            # A colophon a deck holds, from a target's output made the
            # deck, goes before its credits are added (strip_deck_colophon).
            strip_deck_colophons(pages_by_dir)
        credited, pieces = set(), []
        for pages in pages_by_dir.values():
            given, said = add_license_statements(project, pages, decks=DECK_RUN)
            credited.update(given)
            pieces += [line for line in said if line not in pieces]
        for line in pieces:
            say(line)
        if credited:
            say(f"{len(credited)} page(s) given the sentence their licenses entry "
                "asks for: " + ", ".join(sorted(credited)))
        DECK_LICENSES.clear()
        DECK_LICENSE_LINKS.clear()
        if DECK_RUN:
            DECK_LICENSES.update({stem: deck_license(project, stem) for stem in stems})
            DECK_LICENSE_LINKS.update({stem: license_links(project, stem) for stem in stems})
        DECK_COLOPHON_PAGES.clear()
        for target in targets if DECK_RUN else []:
            if target.current or str(target["slides.colophon"] or "off") == "off":
                continue
            if target.format in ("html", "revealjs", "pptx", "pdf"):
                deck_colophons(target, pages_by_dir[target.pages_dir], project, work,
                               [s for s in stems if s not in hand_stems])
            else:
                say(f"NOTE: slides.colophon is for a target with format html, revealjs, "
                    f"pptx, or pdf; target {target.name}'s {target.format} writes none.")
        if credited & hand_stems:
            say("WARNING: " + ", ".join(sorted(credited & hand_stems)) + ": a "
                "hand-written page's HTML is copied as it is, so it doesn't get the "
                "sentence its licenses entry asks for; the EPUB and the PDF do. Write "
                "it into the page.")

        # ---- 4.65 images wider than they're shown (images.downsample) -------
        prepare_downsampled(targets, pages_by_dir, base, work, latex_book=bool(master))

        # ---- 4.66 the images' alt text, judged for the reports --------------
        # Before any target is written, since an EPUB given back says of its
        # images what the report leaves to ask about them.
        doubted = frozenset()
        if not PPTX_RUN:
            judge_alt_text(collected["alt_seen"], collected["alt_missing"],
                           first["images.alt_placeholders"] or (), base, DECK_RUN)
            if os.path.exists(collected["alt_missing"]):
                with open(collected["alt_missing"], encoding="utf-8", newline="") as fh:
                    doubted = alttext.doubted(csv.reader(fh))

        # ---- 4.7 render, per html target --------------------------------------
        written = {}
        losses = []
        renv = dict(env, HEADER_INCLUDES_FILE=css_header)
        passage_check(pages_by_dir)
        book_project = project
        for target in targets:
            if target.current:
                continue
            # The edition the target builds leaves out the pages its
            # audience doesn't name (edition_cut), from every file it
            # writes, and its files carry the edition's identifier, ISBNs,
            # and DOI (editions.view).
            project = editions.view(book_project, getattr(target, "edition", None))
            left = edition_cut(target, project, pages_by_dir[target.pages_dir]) \
                if target.format in ("html", "docx") else set()
            if target.format == "source":
                written[target.name] = remediate_sources(
                    target, base, docs, paths, env, html_stems,
                    language if LANGUAGE_DECLARED else None, work, markdown,
                    latex_parts, [t.output_dir for t in targets], project["language"],
                    source_variants, epub_upstream(base), doubted)
            if target.format in SOURCE_TARGETS or target.format == "docx":
                written[target.name] = render_markdown(
                    target, [p for p in pages_by_dir[target.pages_dir]
                             if os.path.basename(p)[:-len(INTERMEDIATE)]
                             not in hand_stems], base, work, project, renv,
                    losses, left)
            if target.format == "html":
                rendered = [deck_intermediate(target, os.path.basename(p)[:-len(INTERMEDIATE)])
                            if DECK_RUN else p for p in pages_by_dir[target.pages_dir]
                            if os.path.basename(p)[:-len(INTERMEDIATE)]
                            not in hand_stems | left]
                # Its pages' stylesheet: page.css, then the book's own
                # (html.css), where it has one.
                tenv = dict(renv, HEADER_INCLUDES_FILE=page_header(
                    target, base, work, css_header))
                written[target.name] = render_html(
                    target, rendered, base, fragments[target.name], language,
                    tenv, project)
                written[target.name] += copy_hand_pages(
                    base, [s for s in hand if s not in left], target.output_dir,
                    target.variants, {s: license_links(project, s) for s in hand})
                tree, titles, api = book_tree(
                    project, pages_by_dir[target.pages_dir],
                    numbering_for(target, project), target_audience(target))
                withheld = set()
                if str(target["colophon"]) == "off":
                    withheld = generated_kinds(tree) & {"colophon"}
                    tree = leave_out(tree, "colophon")
                if numbering_for(target, project):
                    number_page_headings(target, tree, titles, page_formula_texts(
                        pages_by_dir[target.pages_dir]))
                others = other_languages(pages_by_dir[target.pages_dir], language)
                written[target.name] += write_generated(
                    target, tree, titles, api, base, work,
                    fragments[target.name], language, tenv, others, project, withheld,
                    page_sources(pages_by_dir[target.pages_dir])
                    if project.get("licenses") else {})
                for path in arrange_notes(target, rendered, base, work,
                                          fragments[target.name], language,
                                          tenv, tree, titles, others):
                    if path not in written[target.name]:
                        written[target.name].append(path)
                if target["menu"] == "on":
                    add_menu(target, tree, titles, written[target.name],
                             hand_stems, work, others)
                for path in written[target.name]:
                    if path.endswith(".html") and os.path.basename(path)[:-5] not in hand_stems:
                        mark_book_parts(path, language)
            if target.name in written:
                written[target.name] = target.put_in_place(written[target.name])
        project = book_project

        # ---- 5. reports, once per book ----------------------------------------
        write_page_reports(collected, reports, paths, targets, work)

        # ---- 5.5 EPUBs, per epub3 target -------------------------------------
        # A source target's, given back, among them, for the check.
        epubs = [path for paths_ in written.values() for path in paths_ if path.endswith(".epub")]
        for target in targets:
            if target.format != "epub3" or target.current:
                continue
            found = os.path.join(work, f"fidelity-{target.name}.tsv")
            if os.path.exists(found):
                os.remove(found)
            named, title = name_book_target(target, base,
                                            pages_by_dir[target.pages_dir])
            if not named:
                continue
            result = run(["python3", EPUB_TOOL, "-d", base, *PART_ARGS, *BESIDE_ARGS,
                          "--target", target.name,
                          "--intermediates", target.pages_dir]
                         + (["--title", title] if title else []),
                         env=dict(os.environ, FIDELITY_FOUND=found,
                                  DOWNSAMPLED=DOWNSAMPLED.get(target.name, "")),
                         capture=True, check=False)
            # Its own messages first: a failure's reason is in them.
            sys.stderr.write(projectpaths.passed_on(result.stderr))
            if result.returncode:
                die(f"The EPUB for target {target.name} wasn't built.")
            epubs += target.put_in_place([line for line in result.stdout.split("\n")
                                          if line.strip()])
            # The EPUB is built from the whole book in one run, so its rows
            # name the item, not the page.
            collect_losses(found, target.name, "(book)", losses)
        # ---- 5.6 PDFs, per pdf target ----------------------------------------
        pdfs = []
        for target in targets:
            if target.format != "pdf" or target.current:
                continue
            if DECK_RUN:
                # A PDF per deck, not one of the whole folder.
                pdfs += target.put_in_place(deck_pdfs(
                    target, [s for s in stems if s not in hand_stems],
                    DECK_SOURCES, base, language))
                continue
            # A LaTeX book's own build titles its PDF as its \title does.
            own_build = master and str(target["pdf.from"]) == "book"
            named, title = (True, None) if own_build else name_book_target(
                target, base, pages_by_dir[target.pages_dir])
            if not named:
                continue
            if own_build:
                pdfs += target.put_in_place(latex_book_pdf(
                    target, base, latex_parts, paths, work,
                    language if LANGUAGE_DECLARED else None, project, targets))
                continue
            result = run(["python3", PDF_TOOL, "-d", base, *PART_ARGS, *BESIDE_ARGS, *ALLOW_ARGS,
                          latextrust.OPTION, TRUST,
                          "--target", target.name,
                          "--intermediates", target.pages_dir]
                         + (["--title", title] if title else []),
                         env=dict(pdf_env(),
                                  DOWNSAMPLED=DOWNSAMPLED.get(target.name, "")),
                         capture=True, check=False)
            sys.stderr.write(projectpaths.passed_on(result.stderr))
            if result.returncode:
                die(f"The PDF for target {target.name} wasn't built.")
            pdfs += target.put_in_place([line for line in result.stdout.split("\n")
                                         if line.strip()])
        # ---- 5.61 PowerPoint files, per pptx target: a deck's own --------
        pptxs = []
        for target in targets:
            if target.format == "pptx" and not target.current:
                if PPTX_RUN:
                    say(f"WARNING: target {target.name} rebuilds {len(stems)} PowerPoint "
                        f"deck(s) on slides.reference_doc, "
                        f"{os.path.basename(str(target['slides.reference_doc']))}, from what "
                        "the conversion keeps of each (its slides' titles, text, lists, "
                        "tables, pictures and their alt text, equations, and notes) through "
                        "Pandoc's PowerPoint writer: its design is lost, its theme, layouts, "
                        "backgrounds, and where each shape sits, with its animations and "
                        "transitions, and what the conversion leaves out of every target. "
                        "It's for moving decks onto a template; a format: source target's "
                        "copy is the deck itself, its design kept.")
                pptxs += target.put_in_place(deck_pptxs(
                    target, [s for s in stems if s not in hand_stems],
                    DECK_SOURCES, base, language, work))
        # ---- 5.62 reveal.js presentations, per revealjs target -----------
        presentations = []
        for target in targets:
            if target.format == "revealjs" and not target.current:
                presentations += target.put_in_place(deck_presentations(
                    target, [s for s in stems if s not in hand_stems], base, language))
        # ---- 5.65 LaTeX, per latex target: the PDF target's own LaTeX,
        # a master and a file per chapter, for an author to go on with.
        for target in targets:
            if target.format != "latex" or target.current:
                continue
            named, title = name_book_target(target, base,
                                            pages_by_dir[target.pages_dir])
            if not named:
                continue
            result = run(["python3", PDF_TOOL, "-d", base, *PART_ARGS, *BESIDE_ARGS, *ALLOW_ARGS,
                          latextrust.OPTION, TRUST,
                          "--latex-target",
                          "--target", target.name,
                          "--intermediates", target.pages_dir]
                         + (["--title", title] if title else []),
                         env=pdf_env(), capture=True, check=False)
            sys.stderr.write(projectpaths.passed_on(result.stderr))
            if result.returncode:
                die(f"The LaTeX for target {target.name} wasn't written.")
            target.put_in_place()
        # After the EPUBs, which report their losses as they're built; an
        # up-to-date target's are the last run's.
        write_fidelity(kept_losses(reports["fidelity"], current) + losses, reports["fidelity"])

        # ---- 5.7 check, per target -------------------------------------------
        # Findings go to one report beside the others and never stop the
        # run: the output exists, and the list is what to work through.
        # With the interpreter running this, where an optional package such
        # as Playwright, for --wcag on pages, may be installed.
        checked = [p for pages in written.values() for p in pages if p.endswith(".html")] \
            + list(presentations)
        # The targets up to date are checked as their folders hold them,
        # so the part's report covers every target, not this run's alone.
        for target in current:
            kept = kept_outputs(target)
            if target.format in ("html", "revealjs"):
                checked += kept
            elif kept:
                {"epub3": epubs, "source": epubs, "pdf": pdfs, "pptx": pptxs}[
                    target.format].extend(kept)
        command = [sys.executable, CHECK_TOOL, "--from-run", "--report",
                   reports["output_check"]] \
            + output_check_flags(args, bool(checked or epubs or pdfs))
        # A PowerPoint deck's copies were checked before it was converted,
        # into the same report, which keeps their findings.
        copies_found = []
        if PPTX_RUN and any(t.format == "source" for t in pptx_targets) \
                and os.path.exists(reports["output_check"]):
            import findings
            copies_found = findings.read_csv(reports["output_check"])
        command += checked
        if DECK_RUN:
            # Each deck a document of its own, its pages its pieces.
            command += ["--documents", deck_documents(
                [p for p in command if p.endswith(".html")], list(DECK_SOURCES), work)]
        for epub in epubs:
            command += ["--epub", epub]
        for target in targets:
            if target.format == "source" and not PPTX_RUN:
                command += ["--authored", target.output_dir]
        for pdf in pdfs:
            command += ["--pdf", pdf]
        for pptx in pptxs:
            command += ["--pptx", pptx]
        if os.path.isfile(CHECK_TOOL):
            run(command, check=False)
            if projectpaths.builds_beside():
                write_check_record(base, args)
        if args.wcag and not (checked or epubs or pdfs):
            # After the check's verdict, where the WCAG checks' lines go.
            say("  The WCAG checks not run: the run made no page, EPUB, or PDF.")
        if copies_found:
            import findings
            findings.write_csv(reports["output_check"], copies_found + (
                findings.read_csv(reports["output_check"])
                if os.path.exists(reports["output_check"]) else []))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not PPTX_RUN:
        archive_targets(targets, base)
        record_stamps(targets, base)
    elif pptx_code == 0:
        archive_targets(pptx_targets, base)
        record_stamps(pptx_targets, base)
    elif any(str(t["archive"] or "none") != "none" for t in pptx_targets):
        say("NOTE: nothing was archived, since a deck couldn't be read or a copy couldn't be "
            "read back; what was written is in each target's folder.")
    return package_book(base, every, targets, project, passthrough, args,
                        pages_by_dir=pages_by_dir, code=pptx_code)


def package_book(base, every, built, project, passthrough, args, pages_by_dir=None, code=0):
    """The run's last step, its packages: each built by build-cartridge.py
    from the pages of the html target its includes names, which asks
    each package's stamp whether it's up to date. every is the part's
    targets, built those this run built (none when every one was up to
    date); code is what the run returns otherwise."""
    # ---- 6. the cartridge --------------------------------------------------
    # Handed off to build-cartridge.py, which is read-only with respect to
    # page content and can be run on its own against any directory of
    # HTML. Arguments not recognized here are passed straight through, so
    # `--zip` builds the archive too. It reads its configuration here and
    # its pages from the first html target's directory; a package whose
    # includes name another html target is a roadmap item.
    unnamed = 1 if UNNAMED else 0
    if DECK_RUN:
        # Decks are packaged beside a book's pages, by the run of the
        # book's part, or alone, by this one (packagedecks.py).
        return package_decks(base, args, passthrough, unnamed or code)
    # The part's html targets, built this run or up to date, whose pages
    # are in their folders.
    html_targets = [t for t in every if t.format == "html"]
    if not os.path.isfile(CARTRIDGE_TOOL) or not html_targets:
        say(f"No {CARTRIDGE_TOOL}, so skipping the manifest."
            if not os.path.isfile(CARTRIDGE_TOOL) else
            "No html target, so there is nothing for the packager to read; "
            "skipping the manifest.")
        # The packager writes project-sample.yaml; with none to run, this
        # run does, when a target needed the book's name (a master's order
        # was written as soon as it was read).
        unnamed_here = UNNAMED and not os.path.isfile(
            P(base).project_file()) and not oerconfig.inline_project(
                P(base).packaging_file())
        if unnamed_here:
            contents = project.get("contents") or contents_from_tree(
                book_tree(project, pages_by_dir[built[0].pages_dir])[0])
            path, used = write_project_sample(
                project, contents, hint_contents=not project.get("contents"))
            say(f"Wrote {path}" + (f", with {', '.join(used)} from "
                                   f"{BOOK_HINT.get('source')}" if used else "")
                + f". Edit it, {use_project_sample()}, and run again. The "
                "conversion settings have a sample of their own: python3 "
                "bin/read-conversion-config.py -d . --init writes conversion-sample.yaml.")
        return unnamed
    # A book named in conversion.yaml alone, with nothing configuring
    # packaging, uses conversion alone: the manifest isn't asked for, so it
    # isn't an error that the packager couldn't name it. An argument meant
    # for the packager (--zip, --toc) asks for it.
    conversion_names = BOOK_HINT.get("project") or {}
    if (conversion_names.get("title") or conversion_names.get("identifier")) \
            and not passthrough and not os.path.isfile(P(base).packaging_file()):
        say(f"No {PACKAGING_NAME} or {PROJECT_NAME}, and {CONFIG_NAME} names "
            "the book for conversion, so nothing is packaged. A "
            f"{PROJECT_NAME}, or a {PACKAGING_NAME} with a project: block, "
            "would build the cartridge.")
        return unnamed
    command = ["python3", CARTRIDGE_TOOL, "-d", base, *PART_ARGS, *BESIDE_ARGS] \
        + (["--rebuild"] if args.rebuild else [])
    # Each package, one run of the packager. In the layout with src/ the
    # packager finds a package's pages itself, in the folder of the html
    # target its includes names (or the project's first), so this run
    # builds the packages whose pages it made; a package the command line
    # names (--package) is the one asked for.
    # A package of pages a target's LaTeX built with --allow-read isn't
    # built (texreads.not_packaged), the run going on.
    allowed = {t.name: t.stamp.allowed for t in every
               if getattr(t, "stamp", None) is not None and t.stamp.allowed}
    packages = [None]
    named = any(a in ("--package", "--target") or a.startswith(("--package=", "--target="))
                for a in passthrough)
    if not named:
        declared = oerconfig.declared_targets(P(base).packaging_file())
        if not declared and html_targets[0].name in allowed:
            say("NOTE: " + texreads.not_packaged("The cartridge", html_targets[0].name,
                                                 allowed[html_targets[0].name], PART))
            return unnamed or code
        if declared:
            packages, made = [], {t.name for t in html_targets}
            for name, block in declared.items():
                includes = block.get("includes")
                try:
                    found = oerconfig.pages_target(
                        P(base).config_file(), includes if isinstance(includes, list) else [],
                        DEFAULT_PART, DEFAULT_PART, deck_parts(base))
                except oerconfig.ConfigError as exc:
                    die(str(exc))
                if found and found[2] == PART and found[0] in made:
                    if found[0] in allowed:
                        say("NOTE: " + texreads.not_packaged(
                            f"The package {name}", found[0], allowed[found[0]], PART))
                        continue
                    packages.append(name)
            if not packages and any(name in allowed for name in made):
                return unnamed or code
            if not packages:
                say(f"No package in {PACKAGING_NAME} is made from this part's pages, so "
                    "nothing is packaged here.")
                return unnamed
    # What the sources said about the book, for the packager's sample.
    hint = None
    if BOOK_HINT:
        handle, hint = P(base).temp_file("project-hint-", ".json")
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(BOOK_HINT, fh)
        command += ["--project-hint", hint]
    worst = 0
    try:
        for package in packages:
            result = run(command + (["--package", package] if package else []) + passthrough,
                         check=False)
            worst = max(worst, result.returncode)
    finally:
        if hint:
            os.remove(hint)
    return worst or unnamed


def deck_parts(base):
    """The project's parts of slides, whose decks a package holds beside
    a book's pages, or alone, rather than as pages (lib/packagedecks.py):
    project.yaml's parts of kind slides, or a project's one part where
    it's slides, as the packager takes it."""
    import packagedecks
    return {part for part, kind in packagedecks.part_kinds(
        P(base).project_file(), P(base).config_file(), DEFAULT_PART,
        P(base).top("src", DEFAULT_PART)).items() if kind == "slides"}


def implied_decks(base):
    """What the cartridge of a project of decks alone with no
    packaging.yaml includes, which a run with --zip builds
    (packagedecks.implied_includes): [] for any other project."""
    import packagedecks
    kinds = packagedecks.part_kinds(P(base).project_file(), P(base).config_file(),
                                    DEFAULT_PART, P(base).top("src", DEFAULT_PART))
    return packagedecks.implied_includes(
        P(base).packaging_file(), P(base).config_file(), run_targets(base, kinds), kinds,
        DEFAULT_PART, lambda part: P(base).sources(part))


def run_targets(base, kinds=None):
    """The targets a run builds, by name, the one it implies among them
    where conversion.yaml declares none, as the packager takes them
    (packagedecks.run_targets)."""
    import packagedecks
    if kinds is None:
        kinds = packagedecks.part_kinds(P(base).project_file(), P(base).config_file(),
                                        DEFAULT_PART, P(base).top("src", DEFAULT_PART))
    return packagedecks.run_targets(P(base).config_file(), kinds, DEFAULT_PART,
                                    lambda part: P(base).sources(part))


def decks_alone(base, part, zipping=False):
    """The packages of decks alone (no book's pages, oerconfig.pages_target)
    that this part's run builds: those packaging.yaml declares whose
    includes names a target of it, or, in a project of decks alone with
    no packaging.yaml, its cartridge (implied_decks, given as None) where
    the run was given --zip (zipping); each built by the run of the last
    of the parts it holds decks of, in the order the parts are built,
    once every one is."""
    targets = run_targets(base)

    def made_from(name):
        return str(targets[name].get("part") or "").strip() or DEFAULT_PART
    slides = deck_parts(base)
    parts, _ = project_parts(base)
    order = part_order(base, [p for p in parts if p in targets_parts(base, DEFAULT_PART)]) \
        or [part]
    out = []
    packages = oerconfig.declared_targets(P(base).packaging_file())
    implied = implied_decks(base) if zipping else []
    if implied:
        packages = {None: {"includes": implied}}
    for name, block in packages.items():
        includes = block.get("includes")
        if not isinstance(includes, list):
            continue
        held = [made_from(str(t)) for t in includes
                if str(t) in targets and made_from(str(t)) in slides]
        if part not in held:
            continue
        try:
            found = oerconfig.pages_target(P(base).config_file(), includes, DEFAULT_PART,
                                           DEFAULT_PART, slides)
        except oerconfig.ConfigError:
            found = None              # the packager says what's wrong
        if found is None and max(held, key=lambda p: order.index(p) if p in order
                                 else -1) == part:
            out.append(name)
    return out


def package_decks(base, args, passthrough, code=0):
    """A part of slides' end: its packages of decks alone built by
    build-cartridge.py (decks_alone), each asked whether it's up to date,
    and the run told where its decks are packaged otherwise. code is
    what the run returns without them."""
    if args.check_only or not os.path.isfile(CARTRIDGE_TOOL):
        return code
    import packagedecks
    zipping = "--zip" in passthrough
    alone = decks_alone(base, PART, zipping)
    implied = implied_decks(base)
    # The cartridge of decks alone no packaging.yaml declares, named as a
    # book's is.
    shown = [name or packagedecks.IMPLIED_PACKAGE for name in alone]
    beside = [name for name in decks_packaged(base, PART) if name not in alone]
    targets = run_targets(base)
    later = zipping and not alone and any(
        (str(targets[name].get("part") or "").strip() or DEFAULT_PART) == PART
        for name in implied)
    if beside:
        listed = " and ".join([", ".join(beside[:-1]), beside[-1]] if len(beside) > 1
                              else beside)
        say(f"The decks are packaged with a book's pages, in {listed}, when that part is "
            "built.")
    elif later:
        say(f"No {PACKAGING_NAME}, so --zip packages the decks alone, in "
            f"{packagedecks.IMPLIED_PACKAGE}, with the other parts' when the last is built.")
    elif not alone:
        say("No package includes a target of this part, so its decks aren't packaged; a "
            "package whose includes names one holds them, alone or beside a book's pages."
            + (f" With no {PACKAGING_NAME}, a run with --zip builds a cartridge of the "
               "decks alone." if not zipping and implied else ""))
    if None in alone:
        say(f"No {PACKAGING_NAME}, so --zip packages the decks alone, in "
            f"{packagedecks.IMPLIED_PACKAGE}, from {', '.join(implied)}.")
    # The project's own package, in a project of nothing but decks, is
    # the one the LMS takes for its course, whichever part builds it.
    if [name for name in alone if name is not None] and PART != DEFAULT_PART \
            and not part_setting(base, PART, "identifier"):
        say(f"WARNING: the part {PART} has no identifier of its own (project.parts.{PART}."
            f"identifier), so its package of decks alone, {', '.join(shown)}, carries the "
            f"project's: an LMS would take it and {DEFAULT_PART}'s cartridge for one course, "
            "the second imported over the first.")
    if alone and code:
        say(f"NOTE: {', '.join(shown)} isn't packaged, since this part's run didn't end "
            "well; each target's folder is as its last good build left it.")
        return code
    command = ["python3", CARTRIDGE_TOOL, "-d", base, *PART_ARGS, *BESIDE_ARGS] \
        + (["--rebuild"] if args.rebuild else [])
    worst = 0
    for package in alone:
        result = run(command + (["--package", package] if package else []) + passthrough,
                     check=False)
        worst = max(worst, result.returncode)
    return code or worst


def decks_packaged(base, part):
    """The packages packaging.yaml declares whose includes names a target
    made from part, by name."""
    made = {name for name, block in oerconfig.declared_targets(P(base).config_file()).items()
            if (str(block.get("part") or "").strip() or DEFAULT_PART) == part}
    return [name for name, block in oerconfig.declared_targets(
                P(base).packaging_file()).items()
            if isinstance(block.get("includes"), list)
            and made & {str(each) for each in block["includes"]}]


def part_order(base, wanted):
    """The parts a run builds, in the order it builds them: project.yaml's,
    but a part of slides whose targets a package includes goes before the
    others, since the package is built with the book's pages, in the run
    of the book's part, and holds the decks as that part's run finds them."""
    first = [part for part in wanted
             if part in deck_parts(base) and decks_packaged(base, part)]
    return first + [part for part in wanted if part not in first]


def write_record(code):
    """The build record, when this run holds the project's lock and built
    (RECORD_BASE): output/ti-build.yaml (lib/buildrecord.py). A run that
    stops having put nothing in place and recorded no stop, refused by the
    identity check, say, leaves output/ as the last build left it, so it
    leaves that build's record too, which still says how what's there was
    made (buildrecord.left_as_recorded)."""
    if RECORD_BASE is None:
        return
    import buildrecord
    # A step in a sandbox may have left a link in the folder's place, and
    # this is written outside it.
    link = projectpaths.linked_above(P(RECORD_BASE).top(), os.path.join(
        P(RECORD_BASE).run_output(), buildrecord.NAME))
    if link:
        say(f"NOTE: the build record wasn't written: {projectpaths.shown(link)} is a link.")
        return
    if code and buildrecord.left_as_recorded(RECORD_BASE):
        return
    try:
        path = buildrecord.write(RECORD_BASE, sys.argv[1:], MOMENT[0], MOMENT[1], code or 0,
                                 RECORD_CHECKS, inputs=RUN_INPUTS, trust=TRUST_RECORD)
        say(f"Build record: {projectpaths.placed(path)}.")
    except (OSError, ValueError) as exc:
        say(f"NOTE: the build record wasn't written: {exc}.")


def stopped(signum, frame):
    raise Stopped(signum)


class Stopped(KeyboardInterrupt):
    """The run told to end by a signal other than the keyboard's."""


def stoppable():
    """main(), but for a run a person or a program stops (Ctrl-C, or a
    signal to end): one line and no traceback, the status a shell gives
    for the signal. What the run was building is in output/work/, which
    the next run clears. A run of one part that
    a project's run started says nothing; the project's does."""
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stopped)
    try:
        try:
            code = main()
        except SystemExit as exc:
            write_record(exc.code if isinstance(exc.code, int) else 1)
            raise
        write_record(code)
        return code
    except KeyboardInterrupt as exc:
        signum = exc.args[0] if isinstance(exc, Stopped) and exc.args else signal.SIGINT
        if isinstance(exc, Stopped) and hasattr(os, "killpg") and os.getpgrp() == os.getpid():
            # Told alone, where the keyboard tells every program the run
            # started: pass it on to them, the run's own group.
            signal.signal(signum, signal.SIG_IGN)
            os.killpg(os.getpgrp(), signum)
        if "--locked" not in sys.argv[1:]:
            say(projectpaths.lines("", "Stopped at your request. " + (
                "What was being built is discarded; each target's folder is as its last "
                "finished build left it." if projectpaths.builds_beside() else
                "What was being written may be incomplete.")))
        return 128 + int(signum)


if __name__ == "__main__":
    sys.exit(stoppable())

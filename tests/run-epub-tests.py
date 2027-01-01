#!/usr/bin/env python3
"""
run-epub-tests.py -- check build-epub.py against the fixture documents.

    python3 tests/run-epub-tests.py           # run every case
    python3 tests/run-epub-tests.py --keep    # leave the output in place

Needs Pandoc 3.9 or later, as convert.py does. The fixtures are converted
to filtered intermediates the way convert.py does it, then assembled.

WHAT IS LOAD-BEARING HERE

The assembler's job is to put pages in the order the contents tree gives,
at the depth it gives, without losing what the filter did to them. Each
of those is a separate check: the nav mirrors the tree; each page is its
own file with its heading as its title; a row header declared through
the sidecar is still a <th scope="row"> in the book; two pages that use
the same id keep their links straight.

The package document's accessibility claims are checked in both
directions. An image without alternative text has to withhold
alternativeText; supplying the text through the sidecar has to restore
it. Pandoc's own default asserts it either way, which is the reason the
assembler computes it.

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
import copy
import importlib.util
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
FIXTURES = os.path.join(HERE, "fixtures")
NEEDED = ["metadata", "tables", "tables-b", "media-a", "math"]
# The suites' own range message, so that no run fetches the ISBN agency's
# (lib/isbnranges.py).
os.environ["TEXTBOOKIMPROVER_ISBN_RANGES"] = os.path.join(HERE, "fixtures", "isbn-ranges.xml")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "lib"))
import downsample  # noqa: E402
from checkprint import RAISED, print, why  # noqa: A004,E402
import laidout  # noqa: E402
import limits  # noqa: E402
import parallel  # noqa: E402
import projectpaths  # noqa: E402

# Where a project's files are is lib/projectpaths.py's to say: the cases
# ask it where to put a fixture and where to look for what a run wrote.
P = laidout.project


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


epub = load(os.path.join(BIN, "build-epub.py"), "build_epub")


# --------------------------------------------------------------------------
# building
# --------------------------------------------------------------------------

def run(arguments, cwd, environment=None):
    result = subprocess.run(arguments, cwd=cwd, env=environment,
                            capture_output=True, text=True,
                            stdin=subprocess.DEVNULL)
    if result.returncode:
        raise RuntimeError(f"{' '.join(arguments[:3])} failed:\n"
                           f"{result.stderr}")
    return result


def convert(work, names, sidecars=None):
    """The fixtures as convert.py leaves them: raw and filtered JSON."""
    os.makedirs(work, exist_ok=True)
    environment = dict(os.environ)
    environment.update({
        "TABLE_CAPTIONS": P(work).sidecar("table-captions.csv"),
        "IMAGE_ALT": P(work).sidecar("image-alt.csv"),
        "TABLE_HEADERS": P(work).sidecar("table-headers.csv"),
        "IMAGE_ALT_MISSING": P(work).report("alt-missing.csv"),
        "TABLE_CAPTIONS_MISSING": P(work).report("caps-missing.csv"),
        "SPACER_LOG": P(work).report("spacers.csv"),
        "PROMOTE_H1_TO_TITLE": "always",
        "AUTHOR_BYLINE": "meta",
    })
    for name, content in (sidecars or {}).items():
        with open(P(work).sidecar(name), "w", encoding="utf-8") as fh:
            fh.write(content)
    for name in names:
        shutil.copy(os.path.join(FIXTURES, name + ".docx"), P(work).sources())
    docx = [P(work).source_arg(n + ".docx") for n in names]
    # The pre-pass, so declared headers reach the filter as they do in a
    # real run. Its guesses are adopted wholesale, which is what makes
    # the first-column declaration on tables.docx produce row headers.
    new = P(work).report("new.csv")
    run(["python3", os.path.join(BIN, "table-headers.py")] + docx
        + ["--sidecar", P(work).sidecar("table-headers.csv"),
           "--new", new, "--report", P(work).report("report.csv"),
           "--resolved", P(work).work_file("resolved.json")], P(work).run_dir())
    if os.path.exists(new):
        shutil.copy(new, P(work).sidecar("table-headers.csv"))
        run(["python3", os.path.join(BIN, "table-headers.py")] + docx
            + ["--sidecar", P(work).sidecar("table-headers.csv"),
               "--new", new, "--report", P(work).report("report.csv"),
               "--resolved", P(work).work_file("resolved.json")], P(work).run_dir())
    environment["TABLE_HEADERS_RESOLVED"] = P(work).work_file("resolved.json")
    for name in names:
        run(["pandoc", "-f", "docx", "-t", "json", P(work).source_arg(name + ".docx"),
             "-o", name + ".json",
             "--lua-filter", os.path.join(BIN, "media-extensions.lua"),
             "--extract-media", name], P(work).run_dir(), environment)
        run(["pandoc", "-f", "json", "-t", "json", name + ".json",
             "-o", name + ".filtered.json",
             "--lua-filter", os.path.join(BIN, "figures-and-tables.lua")],
            P(work).run_dir(), environment)


def write_config(work, contents, extra_project="", extra_epub=""):
    with open(P(work).project_file(), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.fixtures\n"
                 "  title: The Fixture Book\n  language: en\n"
                 + extra_project + "  contents:\n" + contents)
    with open(P(work).config_file(), "w",
              encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n"
                 "  epub:\n    format: epub3\n" + extra_epub)


class Built:
    """An EPUB and the parts of it the checks look at."""

    def __init__(self, work, arguments=()):
        # The case wrote what a run leaves; build-epub.py run by hand
        # takes no output/ a run didn't make.
        laidout.run_made(work)
        result = subprocess.run(
            ["python3", os.path.join(BIN, "build-epub.py"), "--no-sandbox", "-d", work]
            + list(arguments), capture_output=True, text=True)
        self.status = result.returncode
        self.stderr = result.stderr
        self.files = {}
        path = P(work).target_file("epub", "org.example.fixtures.epub")
        if os.path.exists(path):
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    if name.endswith((".opf", ".xhtml", ".css")):
                        self.files[name] = archive.read(name).decode("utf-8")

    @property
    def opf(self):
        return self.files.get("EPUB/content.opf", "")

    @property
    def nav(self):
        nav = self.files.get("EPUB/nav.xhtml", "")
        m = re.search(r'<nav epub:type="toc".*?</nav>', nav, re.S)
        return m.group(0) if m else ""

    def nav_entries(self):
        """(depth, text) for each entry, depth counted from the nesting
        of <ol> around it."""
        out, depth = [], 0
        for token in re.findall(r"<ol[^>]*>|</ol>|<a [^>]*>([^<]*)</a>",
                                self.nav):
            if token == "":
                continue
            out.append(token)
        entries, depth = [], 0
        for m in re.finditer(r"(<ol[^>]*>)|(</ol>)|<a [^>]*>(.*?)</a>",
                             self.nav, re.S):
            if m.group(1):
                depth += 1
            elif m.group(2):
                depth -= 1
            else:
                entries.append((depth, re.sub(r"<[^>]+>", "", m.group(3))))
        return entries

    def chapters(self):
        return sorted(n for n in self.files if "/text/ch" in n)

    def titles(self):
        return [re.search(r"<title>([^<]*)</title>", self.files[n]).group(1)
                for n in self.chapters()]

    def claims(self, prop):
        return re.findall(rf'<meta property="schema:{prop}">([^<]*)</meta>',
                          self.opf)

    def body(self):
        return "\n".join(self.files[n] for n in self.chapters())


# --------------------------------------------------------------------------
# the cases
# --------------------------------------------------------------------------

TREE = """\
    - metadata
    - title: Chapter 1 Tables
      items:
        - tables
        - page: tables-b
          title: Tables, Continued
    - title: Chapter 2 Everything Else
      items:
        - media-a
        - math
"""


def case_structure(work):
    """The book has the shape project.contents gives it."""
    convert(work, NEEDED)
    # No fixture has a heading below its title, so give one a section to
    # show the page's own headings continuing below its entry.
    path = P(work).page("tables")
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    doc["blocks"].append({"t": "Header", "c": [
        2, ["sub", [], []], [{"t": "Str", "c": "Subsection"}]]})
    # And a footnote, which the writer leaves unnumbered.
    doc["blocks"].append({"t": "Para", "c": [
        {"t": "Str", "c": "Noted."},
        {"t": "Note", "c": [{"t": "Para", "c": [{"t": "Str", "c": "The note."}]}]}]})
    # And a body that opens with its own H1, emphasis and all, as a page
    # does when the filter's promotion did not fire, and left no title
    # heading in its metadata: the heading keeps the emphasis, and the
    # chapter <title> must not.
    for name in ("title-heading", "title-id", "title-index"):
        doc["meta"].pop(name, None)
    doc["blocks"].insert(0, {"t": "Header", "c": [
        1, ["own", [], []], [{"t": "Str", "c": "Prac"},
                             {"t": "Emph", "c": [{"t": "Str", "c": "tice"}]}]]})
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    write_config(work, TREE, "  authors: [A. Writer, B. Writer]\n"
                             "  publisher: OERforge\n")
    out = Built(work)
    entries = out.nav_entries()
    return [
        ("the build succeeds", lambda: out.status == 0),
        ("the nav lists groups at level 1 and their pages at level 2",
         lambda: entries == [
             (1, "1.3 Levels of Measurement"),
             (1, "Chapter 1 Tables"), (2, "Practice"),
             (2, "Tables, Continued"),
             (1, "Chapter 2 Everything Else"), (2, "Media A"),
             (2, "Conditional probability")]),
        ("a title given in contents overrides the page's own",
         lambda: (2, "Tables, Continued") in entries),
        ("every page and every group is its own file",
         lambda: len(out.chapters()) == 7),
        ("each file is titled by its heading, not its file name",
         lambda: out.titles() == [e[1] for e in entries]),
        ("a footnote is numbered where it appears, with a return link",
         lambda: '<span class="footnote-number">1.</span> The note.'
         in out.files[out.chapters()[2]]
         and 'href="#fnref1" class="footnote-back" role="doc-backlink"'
         in out.files[out.chapters()[2]]),
        ("a heading with emphasis gives a plain-text title",
         lambda: "<title>Practice</title>" in out.files[out.chapters()[2]]
         and "<h2>Prac<em>tice</em></h2>" in out.files[out.chapters()[2]]),
        # The writer puts a heading's id on the <section> it opens.
        ("a page inside a group is an h2 and its own sections h3",
         lambda: re.search(r'<section id="page-tables"[^>]*>\s*<h2>',
                           out.body())
         and re.search(r'<section id="page-tables--sub"[^>]*>\s*<h3>',
                       out.files[out.chapters()[2]])),
        ("a top-level page is an h1",
         lambda: re.search(r'<section id="page-metadata"[^>]*>\s*<h1>',
                           out.body())),
        ("the book's identifier is the project's, not a fresh UUID",
         lambda: ">org.example.fixtures</dc:identifier>" in out.opf),
        ("each author is a creator",
         lambda: out.opf.count("<dc:creator") == 2
         and ">B. Writer</dc:creator>" in out.opf),
        ("the publisher is recorded",
         lambda: "<dc:publisher>OERforge</dc:publisher>" in out.opf),
    ]


def case_two_titles(work):
    """A page whose title heading the filter took and whose body then opens
    with another H1, as a LaTeX chapter followed at once by its exercises'
    \\chapter* does: the book has both, the page's first."""
    convert(work, ["metadata", "tables"])
    path = P(work).page("tables")
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    doc["blocks"].insert(0, {"t": "Header", "c": [
        1, ["own", [], []], [{"t": "Str", "c": "Exercises"}]]})
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    write_config(work, "    - metadata\n    - tables\n")
    out = Built(work)
    return [("both are in the book, the page's title first, each with its own id",
             lambda: "title-heading" in doc["meta"] and out.nav_entries() == [
                 (1, "1.3 Levels of Measurement"), (1, "Practice"), (1, "Exercises")]
             and 'id="page-tables--own"' in out.body() or print(out.nav_entries(), out.stderr))]


def case_tables_survive(work):
    """What the filter did to a table is still there in the book."""
    convert(work, ["tables", "tables-b"])
    write_config(work, "    - tables\n    - tables-b\n")
    out = Built(work)
    body = out.body()
    return [
        ("a declared row header is a th with scope=row",
         lambda: body.count('<th scope="row">') == 2),
        ("column headers keep scope=col",
         lambda: '<th scope="col">' in body),
        ("the scroll wrapper and its label survive",
         lambda: 'class="table-wrapper" tabindex="0"' in body),
        ("the page stylesheet is appended to Pandoc's",
         lambda: ".table-wrapper:focus-visible {" in out.files.get(
             "EPUB/styles/stylesheet1.css", "")),
    ]


def case_claims(work):
    """The package document says only what this build can stand behind."""
    convert(os.path.join(work, "bare"), ["media-a", "math"])
    write_config(os.path.join(work, "bare"), "    - media-a\n    - math\n")
    bare = Built(os.path.join(work, "bare"))

    # The same two pages with every image described or marked decorative.
    convert(os.path.join(work, "described"), ["media-a", "math"], sidecars={
        "image-alt.csv": "Image,Alt\n"
                         "media-a/media/image1,A described image\n"
                         "media-a/media/image2,[decorative]\n"
                         "math/media/image1,An equation stored as a picture\n"})
    write_config(os.path.join(work, "described"),
                 "    - media-a\n    - math\n",
                 extra_epub="    epub:\n      accessibility_summary: "
                            "Written by hand.\n")
    described = Built(os.path.join(work, "described"))
    # The same again, with what a run left to ask about its images' text.
    asked = {}
    for why in ("says nothing", "too long (130 characters)"):
        folder = laidout.beside(work, "asked-" + why.split()[0])
        convert(folder, ["media-a", "math"], sidecars={
            "image-alt.csv": "Image,Alt\nmedia-a/media/image1,A described image\n"
                             "media-a/media/image2,[decorative]\n"
                             "math/media/image1,An equation stored as a picture\n"})
        write_config(folder, "    - media-a\n    - math\n")
        with open(P(folder).report("image-alt-missing.csv"), "w", encoding="utf-8") as fh:
            fh.write("Image,Alt,Source,Reason,CurrentAlt,Drafted by,Reviewed\n"
                     f"media-a/media/image1.png,,media-a,{why},A  described image,,\n")
        asked[why] = Built(folder)
    doubted, long = asked.values()
    return [
        ("an image without alt text withholds alternativeText",
         lambda: "alternativeText" not in bare.claims("accessibilityFeature")),
        ("and says text alone is not sufficient",
         lambda: bare.claims("accessModeSufficient") == ["textual,visual"]),
        ("a book with images has visual among its access modes",
         lambda: bare.claims("accessMode") == ["textual", "visual"]),
        ("equations are claimed as MathML",
         lambda: "MathML" in bare.claims("accessibilityFeature")),
        ("the derived summary counts the images still undescribed",
         lambda: re.search(r"\d+ of \d+ images have no alternative text",
                           bare.claims("accessibilitySummary")[0])),
        ("describing every image restores alternativeText",
         lambda: "alternativeText" in described.claims(
             "accessibilityFeature")),
        ("and makes text sufficient on its own",
         lambda: described.claims("accessModeSufficient") == ["textual"]),
        ("a summary set in the config is used as written",
         lambda: described.claims("accessibilitySummary")
         == ["Written by hand."]),
        ("an image whose text is still asked about withholds both, is counted in the summary each "
         "time it's shown, and is said with where it's listed",
         lambda: "alternativeText" not in doubted.claims("accessibilityFeature")
         and doubted.claims("accessModeSufficient") == ["textual,visual"]
         and "2 of 4 images have alternative text that may not describe them."
         in doubted.claims("accessibilitySummary")[0]
         and re.search(r"  2 image\(s\) have alternative text that may not describe them, listed in "
                       r"\S*image-alt-missing\.csv, so the EPUB doesn't claim", doubted.stderr)
         or print(doubted.claims("accessibilitySummary"), doubted.stderr)),
        ("one asked about for its length alone withholds neither",
         lambda: "alternativeText" in long.claims("accessibilityFeature")
         and long.claims("accessModeSufficient") == ["textual"]
         and "may not describe" not in long.stderr
         or print(long.claims("accessibilitySummary"), long.stderr)),
    ]


def case_contents_edges(work):
    """Pages the tree does not place, pages it names that do not exist,
    and a book that is one page."""
    convert(work, ["metadata", "tables", "math"])
    write_config(work, "    - metadata\n    - ghost\n    - tables\n")
    out = Built(work)
    single = laidout.beside(work, "single")
    convert(single, ["metadata"])
    write_config(single, "    - metadata\n")
    one = Built(single)
    guessed = laidout.beside(work, "guessed")
    convert(guessed, ["tables", "math"])
    write_config(guessed, "")
    with open(P(guessed).project_file(), "w",
              encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.fixtures\n"
                 "  title: The Fixture Book\n")
    guess = Built(guessed)
    return [
        ("a page listed but not on disk is a warning, not a failure",
         lambda: out.status == 0
         and "not on disk: ghost.filtered.json" in out.stderr),
        ("a page on disk but not in contents is named and left out",
         lambda: "not in project.contents" in out.stderr
         and "  math" in out.stderr
         and "page-math" not in out.body()),
        # Its title was its own H1, taken into the metadata by the filter;
        # it comes back as the page's heading, once, with nothing above it.
        ("a one-page book has its own title heading back, once, and none above it",
         lambda: one.status == 0 and len(re.findall(r"<h1[ >]", one.body())) == 1),
        ("with no contents the order is guessed and said to be",
         lambda: guess.status == 0
         and "guessed order" in guess.stderr
         and len(guess.chapters()) == 2),
    ]


def case_targets(work):
    """Which targets get built, and how convert.py keeps its own."""
    convert(work, ["tables"])
    write_config(work, "    - tables\n")
    with open(P(work).config_file(), "w",
              encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    none = Built(work)
    quiet = subprocess.run(
        ["python3", os.path.join(BIN, "build-epub.py"), "--no-sandbox", "-d", work,
         "--if-declared"], capture_output=True, text=True)
    with open(P(work).config_file(), "w",
              encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n"
                 "  epub:\n    format: epub3\n    output_dir: books\n"
                 "    filename: fixtures\n")
    named = subprocess.run(
        ["python3", os.path.join(BIN, "build-epub.py"), "--no-sandbox", "-d", work],
        capture_output=True, text=True)
    return [
        ("with no epub3 target the tool says how to declare one",
         lambda: none.status == 1 and "format: epub3" in none.stderr),
        ("--if-declared is silent instead",
         lambda: quiet.returncode == 0 and not quiet.stderr.strip()),
        ("output_dir and filename name the file, with the extension added",
         lambda: named.returncode == 0
         and os.path.exists(P(work).target_file("books", "fixtures.epub"))),
    ]


def case_rewriting(work):
    """The pure functions, on documents small enough to read."""
    doc = {"t": "Div", "c": [["intro", ["note"], [["headers", "a b"]]], [
        {"t": "Header", "c": [2, ["a", [], []], [{"t": "Str", "c": "A"}]]},
        {"t": "Para", "c": [
            {"t": "Link", "c": [["", [], []], [{"t": "Str", "c": "up"}],
                                ["#a", ""]]},
            {"t": "Link", "c": [["", [], []], [{"t": "Str", "c": "out"}],
                                ["https://example.org/#a", ""]]},
        ]},
    ]]}
    rewritten = copy.deepcopy(doc)
    epub.prefix_ids(rewritten, "p--")
    shifted = copy.deepcopy(doc)
    epub.shift_headers(shifted, 3)
    found = {"images": 0, "without_alt": 0, "math": 0}
    epub.count_images([
        {"t": "Image", "c": [["", [], []], [], ["x.png", ""]]},
        {"t": "Image", "c": [["", [], [["aria-hidden", "true"]]], [],
                             ["y.png", ""]]},
        {"t": "Image", "c": [["", [], []], [{"t": "Str", "c": "z"}],
                             ["z.png", ""]]},
    ], found)
    played = {"images": 0, "without_alt": 0, "math": 0}
    epub.count_images([{"t": "Image", "c": [["", [], []], [], ["clip.mp4", ""]]}], played)
    return [
        ("ids get the page prefix",
         lambda: rewritten["c"][0][0] == "p--intro"
         and rewritten["c"][1][0]["c"][1][0] == "p--a"),
        ("a headers attribute is rewritten token by token",
         lambda: rewritten["c"][0][2] == [["headers", "p--a p--b"]]),
        ("a same-page link follows its target",
         lambda: rewritten["c"][1][1]["c"][0]["c"][2][0] == "#p--a"),
        ("a link elsewhere is left alone",
         lambda: rewritten["c"][1][1]["c"][1]["c"][2][0]
         == "https://example.org/#a"),
        ("headings shift by the page's depth and stop at h6",
         lambda: shifted["c"][1][0]["c"][0] == 5
         and (epub.shift_headers(shifted, 3) or
              shifted["c"][1][0]["c"][0] == 6)),
        ("an empty alt counts as missing unless the image is decorative",
         lambda: found == {"images": 3, "without_alt": 1, "math": 0}),
        ("the derived summary reads the counts",
         lambda: "1 of 3 images" in epub.derived_summary(found)),
        ("a video or a sound is no image, and its book claims it's heard, its hazards unknown, "
         "and text alone not enough, with captions only where every one has them",
         lambda: played == {"images": 0, "without_alt": 0, "math": 0}
         and epub.accessibility_claims(dict(played, players={
             "video": 1, "audio": 0, "captioned": 1})) == {
                 "accessModes": ["textual", "visual", "auditory"],
                 "accessModeSufficient": ["textual,visual,auditory"],
                 "accessibilityFeatures": ["structuralNavigation", "tableOfContents",
                                           "readingOrder", "closedCaptions"],
                 "accessibilityHazards": ["unknown"]}
         and "closedCaptions" not in epub.accessibility_claims(dict(played, players={
             "video": 1, "audio": 1, "captioned": 1}))["accessibilityFeatures"]
         and epub.accessibility_claims(played)["accessibilityHazards"] == ["none"]
         and "It plays 1 video and 2 sound recordings, none with captions." in
         epub.derived_summary(dict(played, players={"video": 1, "audio": 2, "captioned": 0}))),
    ]


def case_outline(work):
    """The packager reads the book's table of contents back out of the
    EPUB, the way it reads a PDF's bookmarks."""
    convert(work, NEEDED)
    write_config(work, TREE)
    out = Built(work)
    cartridge = load(os.path.join(ROOT, "bin", "build-cartridge.py"),
                     "cartridge")
    path = P(work).target_file("epub", "org.example.fixtures.epub")
    entries = cartridge.epub_outline(path)
    # The same book with no navigation document declared, so toc.ncx is
    # all there is: what an EPUB 2 offers.
    ncx_only = os.path.join(work, "ncx-only.epub")
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(ncx_only, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename.endswith(".opf"):
                data = data.replace(b' properties="nav"', b"")
            dst.writestr(info, data)
    fallback = cartridge.epub_outline(ncx_only)
    stems = [s for s in NEEDED]
    titles = {}
    for stem in stems:
        with open(P(work).page(stem),
                  encoding="utf-8") as fh:
            titles[stem] = epub.page_title(json.load(fh), stem)
    tree, placed, unmapped = cartridge.contents_from_outline(path, stems,
                                                             titles)
    return [
        ("the build succeeds", lambda: out.status == 0),
        ("the navigation document gives the entries at their depths",
         lambda: entries == [
             (0, "1.3 Levels of Measurement"), (0, "Chapter 1 Tables"),
             (1, "Practice"), (1, "Tables, Continued"),
             (0, "Chapter 2 Everything Else"), (1, "Media A"),
             (1, "Conditional probability")]),
        ("without a navigation document, toc.ncx gives the same, after "
         "the title page it also lists",
         lambda: fallback[-len(entries):] == entries),
        # A page is found by the filename its heading derives (how
        # OpenStax names files) or, failing that, by its own title.
        # tables-b is titled "More tables" and the contents renamed it
        # "Tables, Continued" in the nav, so that entry names no page.
        ("every page whose title the outline uses is placed under its group",
         lambda: placed == set(stems) - {"tables-b"}
         and tree == ["metadata",
                      {"title": "Chapter 1 Tables", "items": ["tables"]},
                      {"title": "Chapter 2 Everything Else",
                       "items": ["media-a", "math"]}]),
        ("an entry that names no page is reported, not guessed at",
         lambda: unmapped == ["Tables, Continued"]),
    ]


def markdown_page(work, name, text):
    """A page from Markdown, as convert.py leaves one: raw and filtered."""
    environment = dict(os.environ, PROMOTE_H1_TO_TITLE="always", AUTHOR_BYLINE="meta",
                       IMAGE_ALT_MISSING=P(work).report("alt-missing.csv"),
                       TABLE_CAPTIONS_MISSING=P(work).report("caps-missing.csv"))
    with open(P(work).source(name + ".md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    run(["pandoc", "-f", "markdown", "-t", "json", P(work).source_arg(name + ".md"),
         "-o", name + ".json"],
        P(work).run_dir(), environment)
    run(["pandoc", "-f", "json", "-t", "json", name + ".json", "-o", name + ".filtered.json",
         "--lua-filter", os.path.join(BIN, "figures-and-tables.lua")], P(work).run_dir(), environment)


def case_divisions(work):
    """Each chapter file's body says its division, from the page's role in
    contents or, with none, from what its heading says the page is, which
    its section carries with the ARIA role; a page's own sections, in
    files of their own, are in its division with no type; and the
    landmarks name the contents, the start of the body, and a glossary.
    A book without a contents page names no contents there, which would
    be a file outside the spine, and a book of one page is left as
    Pandoc's writer made it."""
    convert(work, ["metadata", "tables"])
    markdown_page(work, "preface", "# Preface {epub:type=preface}\n\nWhy this book.[^1]\n\n"
                                   "## Who this is for\n\nReaders.\n\n[^1]: A note.\n")
    markdown_page(work, "roman", '# IV {epub:type="title z3998:roman"}\n\nA chapter numbered so.\n')
    markdown_page(work, "terms", "# Terms & Symbols {.glossary}\n\nWords.\n\n## G1\n\nMore words.\n")
    write_config(work, "    - page: preface\n      role: front\n    - generate: toc\n"
                       "    - metadata\n    - roman\n"
                       "    - page: terms\n      role: back\n"
                       "    - title: Appendices\n      role: appendix\n      items:\n"
                       "        - tables\n",
                 extra_epub="    notes:\n      placement: book\n")
    out = Built(work)

    def chapter(ident):
        """The chapter file whose section has this id."""
        return next((t for n, t in sorted(out.files.items()) if "/text/" in n
                     and re.search(r'<section\b[^>]*\bid="%s"' % re.escape(ident), t)), "")

    def body(ident):
        m = re.search(r'<body epub:type="([^"]+)"', chapter(ident))
        return m.group(1) if m else None

    def section(ident):
        m = re.search(r'<section\b[^>]*\bid="%s"[^>]*>' % re.escape(ident), chapter(ident))
        return m.group(0) if m else ""

    def file_of(ident):
        return next((n.split("EPUB/", 1)[1] for n, t in sorted(out.files.items())
                     if "/text/" in n and t == chapter(ident)), None)

    def sub(prefix):
        """The id of a page's section whose id starts so."""
        return next((i for t in out.files.values()
                     for i in re.findall(r'<section\b[^>]*\bid="(%s[^"]+)"' % re.escape(prefix), t)),
                    "")

    def landmarks(built):
        nav = built.files.get("EPUB/nav.xhtml", "")
        marks = re.search(r'<nav epub:type="landmarks".*?</nav>', nav, re.S)
        marks = marks.group(0) if marks else ""
        return marks, dict((kind, (href, label)) for href, kind, label in re.findall(
            r'<a href="([^"]+)" epub:type="([^"]+)">([^<]*)</a>', marks))
    marks, named = landmarks(out)
    written = subprocess.run(
        ["pandoc", "-f", "json", "-t", "markdown", "preface.filtered.json",
         "--lua-filter", os.path.join(BIN, "target-blocks.lua")], cwd=P(work).run_dir(),
        capture_output=True, text=True, env=dict(os.environ, TITLE_WRITER="markdown"))

    # The same pages with no contents page, and Pandoc's own types in a
    # book of one page.
    bare = laidout.beside(work, "bare")
    convert(bare, ["metadata"])
    markdown_page(bare, "terms", "# Terms {.glossary}\n\nWords.\n")
    write_config(bare, "    - metadata\n    - terms\n")
    plain = Built(bare)
    one = laidout.beside(work, "one")
    os.makedirs(one)
    markdown_page(one, "book", "# Preface {epub:type=preface}\n\nWhy.\n\n# Chapter one\n\nText.\n\n"
                               "# Index {epub:type=index}\n\nTerms.\n")
    write_config(one, "    - book\n")
    single = Built(one)
    single_bodies = [re.search(r'<body epub:type="([^"]+)"', single.files[n]).group(1)
                     for n in single.chapters()]
    single_roles = [re.search(r'<section\b[^>]*>', single.files[n]).group(0)
                    for n in single.chapters()]

    epubcheck = os.environ.get("EPUBCHECK_JAR")

    def passes(built_dir):
        if not (epubcheck and os.path.exists(epubcheck) and shutil.which("java")):
            return True
        return subprocess.run(["java", "-jar", epubcheck, P(built_dir).target_file(
            "epub", "org.example.fixtures.epub")], capture_output=True,
            env=limits.java_environment()).returncode == 0
    return [
        ("a front-matter page whose heading says it's a preface is front matter, its "
         "section a preface with its ARIA role",
         lambda: out.status == 0 and body("page-preface") == "frontmatter"
         and 'epub:type="preface"' in section("page-preface")
         and 'role="doc-preface"' in section("page-preface")),
        ("a page's own section, in a file of its own, is in the page's division with no type",
         lambda: sub("page-preface--") and body(sub("page-preface--")) == "frontmatter"
         and "epub:type" not in section(sub("page-preface--"))
         and body(sub("page-terms--")) == "backmatter"
         and "epub:type" not in section(sub("page-terms--"))),
        ("the generated contents, with no role, is in the division of the page before it",
         lambda: body("page-toc") == "frontmatter"),
        ("a page in the main matter is body matter, its section left as Pandoc wrote it",
         lambda: body("page-metadata") == "bodymatter"
         and "epub:type" not in section("page-metadata")),
        ("a heading's epub:type that names the heading, not the page (title z3998:roman), "
         "isn't the page's", lambda: body("page-roman") == "bodymatter"
         and "epub:type" not in section("page-roman")),
        ("an appendix group and its page are back matter, the page an appendix",
         lambda: body("group-1-appendices") == "backmatter"
         and 'epub:type="appendix"' not in section("group-1-appendices")
         and body("page-tables") == "backmatter"
         and 'role="doc-appendix"' in section("page-tables")),
        ("the Notes chapter after the appendices is back matter and no appendix",
         lambda: body("page-notes") == "backmatter" and "epub:type" not in section("page-notes")),
        ("a page whose heading's class says it's a glossary is one, its role from contents",
         lambda: body("page-terms") == "backmatter"
         and 'epub:type="glossary" role="doc-glossary"' in section("page-terms")),
        ("the landmarks name the contents page, the start of the body, and the glossary by "
         "its title, the title page still first",
         lambda: marks.index('epub:type="titlepage"') < marks.index('epub:type="toc"')
         and named.get("toc", ("",))[0] == file_of("page-toc")
         and named.get("bodymatter", ("",))[0] == file_of("page-metadata")
         and named.get("glossary") == (file_of("page-terms"), "Terms &amp; Symbols")),
        ("a Markdown target puts the page's type back on its heading",
         lambda: written.returncode == 0
         and re.search(r'^# Preface \{[^}]*epub:type="preface"', written.stdout, re.M)),
        ("with no contents page, the landmarks name no contents, and the start of the body",
         lambda: plain.status == 0 and 'epub:type="toc"' not in landmarks(plain)[0]
         and "bodymatter" in landmarks(plain)[1]),
        ("a book of one page keeps the divisions Pandoc's writer gives its headings' types, "
         "and each typed section gets its ARIA role",
         lambda: single.status == 0
         and single_bodies == ["frontmatter", "bodymatter", "backmatter"]
         and 'role="doc-preface"' in single_roles[0] and "role=" not in single_roles[1]
         and 'role="doc-index"' in single_roles[2]),
        ("epubcheck passes all three", lambda: passes(work) and passes(bare) and passes(one)),
    ]


def case_declared_types(work):
    """A type in contents: on a page a Word file can't type itself, on a
    group, over what a heading says; a top-level entry with no role in
    the division its type implies, and a page inside a chapter in the
    chapter's, a glossary or not, and not among the book's landmarks."""
    convert(work, ["metadata", "tables", "math"])
    markdown_page(work, "terms", "# Key Terms {.glossary}\n\nA chapter's words.\n")
    markdown_page(work, "words", "# Words {.glossary}\n\nThe book's words.\n")
    markdown_page(work, "late", "# Thanks\n\nAt the end, as some books have them.\n")
    markdown_page(work, "said", "# Sayings {.glossary}\n\nA heading's word for it.\n")
    write_config(work, "    - page: metadata\n      type: preface\n"
                       "    - title: Part One\n      type: part\n      items:\n"
                       "        - title: Chapter 1\n          items:\n"
                       "            - tables\n            - terms\n"
                       "    - math\n    - said\n"
                       "    - page: late\n      type: acknowledgments\n      role: back\n"
                       "    - page: words\n      type: index\n"
                       "    - page: ghostly\n      type: postscript\n",
                 extra_project="  numbering: true\n")
    out = Built(work)
    numbered = out.nav_entries()
    # A declared split source, and a group's opening page, each with a
    # type: the group that stands for them is what they are.
    cut = laidout.beside(work, "cut")
    convert(cut, ["metadata"])
    markdown_page(cut, "key-terms", "# Key Terms\n\nIntro.\n\n## A\n\nAbacus.\n\n## B\n\nBeam.\n")
    run(["python3", os.path.join(BIN, "split-pages.py"), "--level", "2",
         "--sidecar", P(cut).sidecar("page-names.csv"),
         "--new", P(cut).report("page-names-new.csv"),
         "--report", P(cut).report("page-names-report.csv"),
         P(cut).page("key-terms")], P(cut).run_dir())
    write_config(cut, "    - metadata\n    - page: key-terms\n      type: glossary\n",
                 extra_project="  numbering: true\n")
    split_book = Built(cut)
    opened = laidout.beside(work, "opened")
    convert(opened, ["metadata"])
    markdown_page(opened, "gloss", "# Glossary\n\nTerms, A to M.\n")
    markdown_page(opened, "more", "# More Terms\n\nN to Z.\n")
    write_config(opened, "    - metadata\n    - title: Glossary\n      items:\n"
                         "        - page: gloss\n          type: glossary\n        - more\n"
                         "    - page: odd\n      type: [glossary]\n",
                 extra_project="  numbering: true\n")
    opener_book = Built(opened)

    def typed_group(built, ident):
        files = [t for n, t in sorted(built.files.items()) if "/text/" in n
                 and re.search(r'<section\b[^>]*\bid="%s"' % re.escape(ident), t)]
        if not files:
            return None
        tag = re.search(r'<section\b[^>]*\bid="%s"[^>]*>' % re.escape(ident), files[0]).group(0)
        body_type = re.search(r'<body epub:type="([^"]+)"', files[0]).group(1)
        marks_of = re.search(r'<nav epub:type="landmarks".*?</nav>',
                             built.files.get("EPUB/nav.xhtml", ""), re.S)
        return (body_type, 'epub:type="glossary" role="doc-glossary"' in tag,
                bool(marks_of) and 'epub:type="glossary"' in marks_of.group(0),
                [t for _, t in built.nav_entries()])

    def chapter(ident):
        return next((t for n, t in sorted(out.files.items()) if "/text/" in n
                     and re.search(r'<section\b[^>]*\bid="%s"' % re.escape(ident), t)), "")

    def body(ident):
        m = re.search(r'<body epub:type="([^"]+)"', chapter(ident))
        return m.group(1) if m else None

    def section(ident):
        m = re.search(r'<section\b[^>]*\bid="%s"[^>]*>' % re.escape(ident), chapter(ident))
        return m.group(0) if m else ""
    nav = out.files.get("EPUB/nav.xhtml", "")
    marks = re.search(r'<nav epub:type="landmarks".*?</nav>', nav, re.S)
    marks = marks.group(0) if marks else ""

    def labeled_by(ident):
        """The text of the heading a section's aria-labelledby names."""
        m = re.search(r'aria-labelledby="([^"]+)"', section(ident))
        if not m:
            return None
        h = re.search(r'<h[1-6]\b[^>]*\bid="%s"[^>]*>(.*?)</h[1-6]>' % re.escape(m.group(1)),
                      chapter(ident), re.S)
        return " ".join(re.sub(r"<[^>]+>", "", h.group(1)).split()) if h else None
    return [
        ("a Word page that contents calls a preface is one, in the front matter",
         lambda: out.status == 0 and body("page-metadata") == "frontmatter"
         and 'epub:type="preface" role="doc-preface"' in section("page-metadata")),
        ("a group that contents calls a part is one, and its chapters aren't parts",
         lambda: 'epub:type="part" role="doc-part"' in section("group-1-part-one")
         and "epub:type" not in section("group-2-chapter-1")
         and body("group-1-part-one") == "bodymatter"),
        ("a chapter's own glossary is one, in the chapter's body matter, and not the book's "
         "landmark", lambda: body("page-terms") == "bodymatter"
         and 'epub:type="glossary" role="doc-glossary"' in section("page-terms")
         and 'epub:type="glossary"' not in marks),
        ("acknowledgments with role back are back matter, the role outranking the type's "
         "front", lambda: body("page-late") == "backmatter"
         and 'role="doc-acknowledgments"' in section("page-late")),
        ("what contents says a page is outranks its heading, and a book-level index is a "
         "landmark", lambda: 'epub:type="index" role="doc-index"' in section("page-words")
         and "glossary" not in section("page-words") and body("page-words") == "backmatter"
         and 'epub:type="index"' in marks),
        ("a page whose heading alone says it's a glossary is marked one, in the part of the "
         "book contents puts it", lambda: body("page-said") == "bodymatter"
         and 'epub:type="glossary" role="doc-glossary"' in section("page-said")),
        ("a type that isn't one is a warning naming the types",
         lambda: "type 'postscript' is not one of" in out.stderr),
        ("each typed section is named by its own heading, so a screen reader's list of "
         "landmarks names it, and an untyped one isn't named",
         lambda: [labeled_by(i) for i in ("page-metadata", "group-1-part-one", "page-terms",
                                           "page-words")]
         == ["1.3 Levels of Measurement", "1 Part One", "Key Terms", "Words"]
         and "aria-labelledby" not in section("page-math")),
        ("numbered, the preface and the book's index count as the front and back matter "
         "their types put them in, and the part as a part",
         lambda: any(t.startswith("1 Part One") for _, t in numbered)
         and not any(re.match(r"\d+ ", t) and "Words" in t for _, t in numbered)
         and [t for _, t in numbered][0] == "1.3 Levels of Measurement"
         and "Words" in [t for _, t in numbered] and "2 Conditional probability"
         in [t for _, t in numbered]),
        ("a split source contents calls a glossary is one, the group its pieces make, in the "
         "back matter and unnumbered, and the book's landmark",
         lambda: split_book.status == 0 and (typed_group(split_book, "group-1-key-terms")
                                             or typed_group(split_book, "page-key-terms"))[:3]
         == ("backmatter", True, True)
         and not any(re.match(r"\d", t) for t in (typed_group(split_book, "page-key-terms")
                                                   or typed_group(split_book, "group-1-key-terms"))[3]
                     if "Key Terms" in t)),
        ("a group whose opening page contents calls a glossary is one, in the back matter and "
         "unnumbered", lambda: opener_book.status == 0
         and typed_group(opener_book, "page-gloss")[:3] == ("backmatter", True, True)
         and "Glossary" in typed_group(opener_book, "page-gloss")[3]),
        ("a type that isn't a word is a warning, not a crash",
         lambda: opener_book.status == 0 and "type ['glossary'] is not one of" in opener_book.stderr),
        ("epubcheck passes it", lambda: not (os.environ.get("EPUBCHECK_JAR") and shutil.which("java"))
         or subprocess.run(["java", "-jar", os.environ["EPUBCHECK_JAR"], P(work).target_file(
             "epub", "org.example.fixtures.epub")], capture_output=True,
             env=limits.java_environment()).returncode == 0),
    ]


def case_one_page_notes(work):
    """A book of one page is one group of notes, though the writer cuts it
    into a chapter file per top-level heading: notes.numbering group
    numbers its notes across them, as the book's one page numbers them,
    and notes.placement book gathers them on the Notes chapter, which
    had been left empty, with the notes where the writer put them; and a
    book with no footnote under notes.placement book, which has no Notes
    chapter to gather them on, is built as it would be without the
    setting, where it had stopped the build with a traceback."""
    def book(name, notes, text=None):
        folder = os.path.join(work, name)
        os.makedirs(folder)
        markdown_page(folder, "book", text or (
            "# Preface\n\nWhy.[^1]\n\n[^1]: A note on why.\n\n"
            "# Chapter one\n\nText.[^2] More.[^3]\n\n"
            "[^2]: A second note.\n[^3]: A third note.\n\n"
            "# Chapter two\n\nPlain.\n"))
        write_config(folder, "    - book\n", extra_epub="    notes:\n" + notes)
        return Built(folder)
    numbered = book("numbered", "      numbering: group\n")
    gathered = book("gathered", "      placement: book\n")
    plain = "# Preface\n\nWhy.\n\n# Chapter one\n\nText.\n"
    none_gathered = book("none-gathered", "      placement: book\n", plain)
    none_left = book("none-left", "      placement: page\n", plain)

    def notes_in(built):
        """Each chapter file's title and the ids of the notes it holds."""
        return [(re.search(r"<title>([^<]*)</title>", built.files[n]).group(1),
                 re.findall(r'<aside\b[^>]*\bid="([^"]+)"', built.files[n]))
                for n in built.chapters()]
    return [
        ("notes.numbering group numbers a one-page book's notes across its chapter files",
         lambda: numbered.status == 0 and notes_in(numbered) == [
             ("Preface", ["fn1"]), ("Chapter one", ["fn2", "fn3"]), ("Chapter two", [])]),
        ("notes.placement book gathers them on the Notes chapter, where each reference "
         "links to its note",
         lambda: gathered.status == 0 and notes_in(gathered) == [
             ("Preface", []), ("Chapter one", []), ("Chapter two", []),
             ("Notes", ["g1-fn1", "g1-fn2", "g1-fn3"])]
         and 'href="ch004.xhtml#g1-fn2"' in gathered.files.get("EPUB/text/ch002.xhtml", "")),
        ("a book with no footnote under notes.placement book is built, with no Notes "
         "chapter, its chapter files as notes.placement page has them",
         lambda: none_gathered.status == 0 and "Traceback" not in none_gathered.stderr
         and notes_in(none_gathered) == [("Preface", []), ("Chapter one", [])]
         and [none_gathered.files[n] for n in none_gathered.chapters()]
         == [none_left.files[n] for n in none_left.chapters()]),
    ]


def case_one_page_formulas(work):
    """A book of one page whose headings hold formulas: its chapter files'
    titles and its contents, the navigation document's and toc.ncx's, give
    each formula as its text (title-formulas.lua's), where the titles had
    the TeX and the contents its MathML and its TeX; and the package
    declares no MathML in the navigation document, which holds none."""
    folder = os.path.join(work, "formulas")
    os.makedirs(folder)
    markdown_page(folder, "book", "# The law $x^2$\n\nText.\n\n"
                                  "## The sum $x^2 + y_1$\n\nMore.\n")
    run(["pandoc", "-f", "json", "-t", "json", "book.filtered.json", "-o",
         "book.filtered.json", "--lua-filter", os.path.join(BIN, "title-formulas.lua")],
        P(folder).run_dir(), dict(os.environ))
    write_config(folder, "    - book\n")
    built = Built(folder)
    with zipfile.ZipFile(P(folder).target_file("epub", "org.example.fixtures.epub")) as z:
        ncx = z.read("EPUB/toc.ncx").decode("utf-8") \
            if "EPUB/toc.ncx" in z.namelist() else ""
    labels = re.findall(r"<text>([^<]*)</text>", ncx)
    return [
        ("a one-page book's chapter file is titled by its heading, a formula as its text",
         lambda: built.status == 0 and "The law x\u00b2" in built.titles()),
        ("its contents give each heading's formula as its text, in the navigation "
         "document and toc.ncx alike",
         lambda: [t for _, t in built.nav_entries()][-2:]
         == ["The law x\u00b2", "The sum x\u00b2 + y\u2081"]
         and "The law x\u00b2" in labels and "The sum x\u00b2 + y\u2081" in labels
         and "<math" not in built.files.get("EPUB/nav.xhtml", "x<math")),
        ("and the package declares no MathML in the navigation document",
         lambda: re.search(r'href="nav.xhtml"[^>]*properties="nav"', built.opf) is not None),
    ]


def case_svg_ids(work):
    """A picture in SVG whose ids repeat, as a Desmos graph's do: the
    EPUB's copy has each repeat renamed, the first left as it is, and is
    otherwise the same, words in a comment or in text that look like an
    id left alone; and one whose stylesheet names a repeated id, which
    styles every element that has it, left with that id repeated."""
    os.makedirs(work)
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
           '<!-- the first draft: <g id="graph"/> -->'
           '<g id="graph"><g id="sketch"><title>One</title></g>'
           '<g id="sketch"><title>Two</title></g><g id="sketch-2"/>'
           "<g id='sketch'><title>Three</title></g>"
           '<text>&lt;div id="graph"&gt;</text></g></svg>')
    styled = ('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
              '<style>#dot{fill:red}</style><circle id="dot" r="1"/>'
              '<circle id="dot" r="2"/><g id="ring"/><g id="ring"/></svg>')
    for name, text in (("graph.svg", svg), ("styled.svg", styled)):
        with open(P(work).source(name), "w", encoding="utf-8") as fh:
            fh.write(text)
    markdown_page(work, "book", "# A Graph\n\n![A graph of three points](graph.svg)\n\n"
                  "![Two red dots](styled.svg)\n")
    write_config(work, "    - book\n")
    built = Built(work)
    copies = []
    path = P(work).target_file("epub", "org.example.fixtures.epub")
    if os.path.exists(path):
        with zipfile.ZipFile(path) as archive:
            copies = [archive.read(n).decode("utf-8") for n in archive.namelist()
                      if n.endswith(".svg")]
    copy = next((text for text in copies if "sketch" in text), "")
    dots = next((text for text in copies if "dot" in text), "")
    return [
        ("an SVG picture's repeated ids are renamed in the EPUB's copy, the first "
         "kept and a name the file has already skipped, and the run says so",
         lambda: built.status == 0
         and re.findall(r"""<g id=["']([^"']+)""", re.sub(r"<!--.*?-->", "", copy))
         == ["graph", "sketch", "sketch-3", "sketch-2", "sketch-4"]
         and "2 SVG picture(s) held an id more than once" in built.stderr),
        ("and the picture is otherwise the same, an id in a comment or in its text "
         "not taken for an element's",
         lambda: copy.replace('id="sketch-3"', 'id="sketch"')
         .replace("id='sketch-4'", "id='sketch'") == svg),
        ("a repeated id the picture's stylesheet names is left, and the run says why, "
         "where its other repeated id is renamed",
         lambda: dots == styled.replace('<g id="ring"/><g id="ring"/>',
                                        '<g id="ring"/><g id="ring-2"/>')
         and re.search(r"WARNING: \S+\.svg holds dot more than once, which its own "
                       r"stylesheet names", built.stderr)),
    ]


def raised(message):
    """Fail a check, saying why: what it found."""
    raise AssertionError(message)


PEOPLE = """\
  authors:
    - A. Writer
    - name: Robert Szarka
      given: Robert
      family: Szarka
      orcid: 0000-0002-1825-0097
      affiliation: {name: Shepherd University, ror: 00y93ak93}
  adapters:
    - name: Ana Adapter
      given: Ana
      family: Adapter
  editors: [E. Ditor]
  contributors:
    - {name: Ill Ustrator, role: illustrator}
    - {name: Tran Slator, role: trl}
  publisher: {name: OERforge Press, ror: https://ror.org/02mhbdp94}
  funding:
    - Example Trust
    - {funder: {name: Example Foundation, ror: 02mhbdp94}, award: OER-2026-17}
"""


def case_people(work):
    """The book's people as the EPUB records them: the authors, adapters,
    and editors creators in that order, each with its MARC role and, where
    the given and family names are set, filed under them; contributors in
    their roles; the publisher by name; and a mistyped ORCID iD stopping
    the build, naming it."""
    convert(work, NEEDED)
    write_config(work, TREE, PEOPLE)
    out = Built(work)
    created = re.findall(r'<dc:creator id="([^"]+)">([^<]*)</dc:creator>', out.opf)
    roles = dict(re.findall(r'<meta refines="#([^"]+)" property="role" '
                            r'scheme="marc:relators">([^<]*)</meta>', out.opf))
    filed = dict(re.findall(r'<meta refines="#([^"]+)" property="file-as">([^<]*)</meta>',
                            out.opf))
    others = re.findall(r'<dc:contributor id="([^"]+)">([^<]*)</dc:contributor>', out.opf)
    write_config(work, TREE, PEOPLE.replace("1825-0097", "1825-0098"))
    mistyped = Built(work)
    return [
        ("the build succeeds", lambda: out.status == 0 or raised(out.stderr)),
        ("the authors, the adapter, and the editor are creators in that order, each in "
         "its role",
         lambda: [name for _, name in created] == ["A. Writer", "Robert Szarka",
                                                   "Ana Adapter", "E. Ditor"]
         and [roles.get(i) for i, _ in created] == ["aut", "aut", "adp", "edt"]
         or raised(repr(created) + repr(roles))),
        ("a person whose given and family names are set is filed under them, and no "
         "other is",
         lambda: [filed.get(i) for i, _ in created] == [None, "Szarka, Robert",
                                                        "Adapter, Ana", None]
         or raised(repr(filed))),
        ("a contributor is in the role its term or code names, and each funder after them "
         "a funder",
         lambda: [(name, roles.get(i)) for i, name in others]
         == [("Ill Ustrator", "ill"), ("Tran Slator", "trl"), ("Example Trust", "fnd"),
             ("Example Foundation", "fnd")] or raised(repr(others))),
        ("the publisher given as a mapping is recorded by name",
         lambda: "<dc:publisher>OERforge Press</dc:publisher>" in out.opf),
        ("a mistyped ORCID iD stops the build, naming the setting and its check digit",
         lambda: mistyped.status != 0
         and "authors' second entry's orcid" in mistyped.stderr
         and "check digit" in mistyped.stderr or raised(mistyped.stderr[-600:])),
    ]


IDENTIFIED = """\
  subtitle: An Open Textbook
  doi: https://doi.org/10.5281/zenodo.1234567
  isbn: {epub: 978-1-234567-89-7, paperback: 0-306-40615-2}
  series: {name: Shepherd Open Textbooks, position: "3"}
  url: https://example.edu/econ/
  keywords: [economics, micro & macro]
  copyright: © 2026 Robert Szarka
  license: CC-BY-4.0
  coverage: {place: United States, time: 1865 to 1900}
  education:
    subjects:
      - {name: "Economics, General", id: "45.0601", scheme: CIP 2020}
      - Trade
"""


def case_identified(work):
    """The book's subtitle, identifiers, series, and keywords as the EPUB
    records them: a second title typed subtitle, on the title page a
    paragraph and not a second h1; the book's own identifier the package's
    unique one, then the DOI bare and the EPUB's ISBN as a URN's 13 digits,
    each typed by its ONIX code; the series with its position; each
    keyword a subject; the rights; and a mistyped ISBN stopping the
    build."""
    convert(work, NEEDED)
    write_config(work, TREE, IDENTIFIED, "    title_page: \"on\"\n")
    out = Built(work)
    page = next((text for name, text in out.files.items()
                 if name.endswith("title_page.xhtml")), "")
    write_config(work, TREE, IDENTIFIED.replace("89-7", "89-8"))
    mistyped = Built(work)
    return [
        ("the build succeeds", lambda: out.status == 0 or raised(out.stderr)),
        ("the subtitle a second title, typed subtitle, after the main one",
         lambda: re.search(r'<dc:title id="epub-title-1">The Fixture Book</dc:title>\s*'
                           r'<meta refines="#epub-title-1" property="title-type">main</meta>'
                           r'\s*<dc:title id="epub-title-2">An Open Textbook</dc:title>\s*'
                           r'<meta refines="#epub-title-2" property="title-type">subtitle',
                           out.opf) or raised(out.opf[:3000])),
        ("and on the title page a paragraph after the title's h1",
         lambda: '<p class="subtitle">An Open Textbook</p>' in page
         and page.count("<h1") == 1 or raised(page)),
        ("the book's own identifier the unique one, then the DOI and the ISBN, typed",
         lambda: 'unique-identifier="epub-id-1"' in out.opf
         and '<dc:identifier id="epub-id-1">org.example.fixtures</dc:identifier>' in out.opf
         and re.search(r'<dc:identifier id="epub-id-2">10\.5281/zenodo\.1234567</dc:identifier>'
                       r'\s*<meta refines="#epub-id-2" property="identifier-type" '
                       r'scheme="onix:codelist5">06</meta>', out.opf)
         and re.search(r'<dc:identifier id="epub-id-3">urn:isbn:9781234567897</dc:identifier>\s*'
                       r'<meta refines="#epub-id-3" property="identifier-type" '
                       r'scheme="onix:codelist5">15</meta>', out.opf)
         and "9780306406157" not in out.opf or raised(out.opf[:3000])),
        ("the series a collection, with the book's position",
         lambda: '<meta property="belongs-to-collection" id="epub-collection-1">Shepherd Open '
         'Textbooks</meta>' in out.opf
         and '<meta refines="#epub-collection-1" property="group-position">3</meta>' in out.opf),
        ("each keyword a subject, before the subjects the book is classed under",
         lambda: re.findall(r"<dc:subject[^>]*>([^<]*)</dc:subject>", out.opf)
         == ["economics", "micro &amp; macro", "Economics, General", "Trade"]
         or raised(out.opf[:3000])),
        ("the copyright line and the license, by name and deed, the rights",
         lambda: "<dc:rights>© 2026 Robert Szarka. Licensed under Creative Commons Attribution "
         "4.0 International (https://creativecommons.org/licenses/by/4.0/).</dc:rights>"
         in out.opf or raised(out.opf[:3000])),
        ("a subject the book is classed under a subject, its scheme the authority and its "
         "code the term, and one named alone a subject too",
         lambda: re.search(r'<dc:subject id="([^"]+)">Economics, General</dc:subject>\s*'
                           r'<meta refines="#\1" property="authority">CIP 2020</meta>\s*'
                           r'<meta refines="#\1" property="term">45\.0601</meta>', out.opf)
         and re.search(r'<dc:subject[^>]*>Trade</dc:subject>', out.opf)
         or raised(out.opf[:4000])),
        ("the place and the time the book is about its coverage",
         lambda: "<dc:coverage>United States; 1865 to 1900</dc:coverage>" in out.opf
         or raised(out.opf[:3000])),
        ("a mistyped ISBN stops the build, naming it and its check digit",
         lambda: mistyped.status != 0 and "isbn.epub" in mistyped.stderr
         and "check digit" in mistyped.stderr or raised(mistyped.stderr[-600:])),
    ]



RELEASED = """\
  published: 2026-11-14
  copyright: {holder: Robert Szarka, text: Some rights reserved.}
  license: CC-BY-4.0
  funding:
    - {funder: Example Fund, award: {number: "17", title: Open Books,
                                     url: "https://example.org/awards/17"}}
  coverage: {time: 1865/1900}
  licenses:
    - {pages: [tables*], title: Tables Book, source: "https://example.org/tables",
       license: CC0-1.0}
"""


def case_released(work):
    """The release's settings as the EPUB records them: its date the
    book's dc:date and on its title page, where without it dc:date is the
    build's moment; the copyright line made from its parts, the year the
    release's, in the rights; a funder with an award a funder still; an
    interval of time its coverage, as written; and with some pages
    licensed otherwise (project.licenses), the rights except where
    otherwise noted, and each content document linking to its pages'
    licenses' deeds, or the book's. The sentence at a page's end is
    convert.py's, in the convert suite."""
    convert(work, NEEDED)
    write_config(work, TREE, RELEASED, "    title_page: \"on\"\n")
    out = Built(work)
    page = next((text for name, text in out.files.items()
                 if name.endswith("title_page.xhtml")), "")
    write_config(work, TREE, "  license: CC-BY-4.0\n")
    undated = Built(work)
    return [
        ("the build succeeds", lambda: out.status == 0 or raised(out.stderr)),
        ("the release's date the book's dc:date, and on its title page after its label",
         lambda: '<dc:date id="epub-date">2026-11-14</dc:date>' in out.opf
         and '<p class="date">Published 2026-11-14</p>' in page or raised(out.opf[:3000] + page)),
        ("without it, dc:date the build's moment, as before",
         lambda: re.search(r"<dc:date[^>]*>\d{4}-\d{2}-\d{2}T[\d:]+Z</dc:date>", undated.opf)
         or raised(undated.opf[:3000])),
        ("the copyright line from its parts, the year the release's, then the license "
         "except where otherwise noted",
         lambda: "<dc:rights>Copyright 2026 Robert Szarka. Some rights reserved. Except "
         "where otherwise noted, licensed under Creative Commons Attribution 4.0 International "
         "(https://creativecommons.org/licenses/by/4.0/).</dc:rights>" in out.opf
         or raised(out.opf[:3000])),
        ("each content document linking to its pages' licenses' deeds, or the book's",
         lambda: all(re.findall(r'<link rel="license" href="([^"]+)"', t)
                 == (["https://creativecommons.org/publicdomain/zero/1.0/"]
                     if re.search(r'id="page-tables(-b)?"', t)
                     else ["https://creativecommons.org/licenses/by/4.0/"])
                 for n, t in out.files.items() if n.endswith(".xhtml") and "/text/" in n)
         or raised(repr({n: re.findall(r'<link rel="license" href="([^"]+)"', t)
                         for n, t in out.files.items() if n.endswith(".xhtml")}))),
        ("a funder with an award a funder",
         lambda: re.search(r'<dc:contributor id="([^"]+)">Example Fund</dc:contributor>\s*'
                           r'<meta refines="#\1" property="role" scheme="marc:relators">fnd',
                           out.opf) or raised(out.opf[:3000])),
        ("an interval of time the coverage, as written",
         lambda: "<dc:coverage>1865/1900</dc:coverage>" in out.opf or raised(out.opf[:3000])),
    ]

COVER = "    cover:\n      image: cover.jpg\n"


def case_cover(work):
    """The cover setting (lib/coverpage.py): the picture first in the
    reading order and the manifest's cover-image, its text the book's
    title, a quote in it escaped, or cover.alt's; epub.cover_image and
    epub.cover_alt, the older settings, winning over it; a PNG under a
    JPEG's name copied as the PNG it is; and a file that's no JPEG or PNG,
    or isn't there, stopping the build."""
    convert(work, NEEDED)

    def png(name, width, height):
        raw = (b"\x00" + b"\x10\x20\x30" * width) * height

        def chunk(kind, data):
            body = kind + data
            return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
        with open(os.path.join(work, name), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(
                ">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    def built(extra, title=None):
        write_config(work, TREE, "", extra)
        if title:
            with open(P(work).project_file(), encoding="utf-8") as fh:
                text = fh.read()
            with open(P(work).project_file(), "w", encoding="utf-8") as fh:
                fh.write(text.replace("title: The Fixture Book", "title: " + title))
        return Built(work)

    def page(out):
        return next((t for t in out.files.values() if '<body id="cover">' in t), "")
    png("cover.jpg", 40, 64)
    png("other.png", 30, 30)
    with open(os.path.join(work, "drawing.png"), "w", encoding="utf-8") as fh:
        fh.write('<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>')
    plain = built(COVER)
    quoted = built(COVER, "'A \"Quoted\" onload=\"x <Book> & More'")
    told = built(COVER + "      alt: The title, and a map\n")
    older = built(COVER + "      alt: Not this\n    epub:\n      cover_image: other.png\n"
                  "      cover_alt: The EPUB's own\n")
    # Noise, which a smaller copy of saves something on.
    with open(os.path.join(work, "tall.png"), "wb") as fh:
        rows = random.Random(1)
        raw = b"".join(b"\x00" + bytes(rows.getrandbits(8) for _ in range(300))
                       for _ in range(1400))

        def part(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(
                ">I", zlib.crc32(kind + data))
        fh.write(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(
            ">IIBBBBB", 100, 1400, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw))
            + part(b"IEND", b""))
    smaller = built(COVER.replace("cover.jpg", "tall.png")
                    + "    images:\n      compress: small\n")
    disguised = built(COVER.replace("cover.jpg", "drawing.png"))
    missing = built(COVER.replace("cover.jpg", "none.jpg"))

    def wellformed(text):
        import xml.etree.ElementTree as tree
        svg = tree.fromstring(text.encode("utf-8")).find(
            ".//{http://www.w3.org/2000/svg}svg")
        return dict(svg.attrib)
    return [
        ("the book opens with its cover, first in the reading order",
         lambda: re.search(r'<spine[^>]*>\s*<itemref idref="cover_xhtml"', plain.opf)
         or raised(plain.stderr + plain.opf[-1500:])),
        ("the picture is the manifest's cover-image, a PNG by what it holds, not its name",
         lambda: re.search(r'<item properties="cover-image"[^>]*media-type="image/png"',
                           plain.opf) or raised(plain.opf[:3000])),
        ("its text is the book's title where the settings give none",
         lambda: 'aria-label="The Fixture Book"' in page(plain)
         and "<title>The Fixture Book</title>" in page(plain) or raised(page(plain))),
        ("a quote in the title stays in the text, and begins no attribute",
         lambda: wellformed(page(quoted)).get("aria-label")
         == 'A "Quoted" onload="x <Book> & More'
         and "onload" not in wellformed(page(quoted)) or raised(page(quoted))),
        ("or it's cover.alt's", lambda: 'aria-label="The title, and a map"' in page(told)),
        ("epub.cover_image and epub.cover_alt win over cover's",
         lambda: 'viewBox="0 0 30 30"' in page(older)
         and 'aria-label="The EPUB' in page(older) or raised(page(older))),
        ("a drawing under a picture's name stops the build, which says what it is",
         lambda: disguised.status and "holds an SVG picture" in disguised.stderr
         or raised(disguised.stderr)),
        ("and so does a file that isn't there",
         lambda: missing.status and "cover.image is set to none.jpg" in missing.stderr
         or raised(missing.stderr)),
        ("images.compress makes the cover smaller with the rest, and the run says so",
         lambda: 'viewBox="0 0 75 1056"' in page(smaller)
         and "cover.image's picture scaled from 100 by 1400" in smaller.stderr
         if downsample.Image else print("(Pillow isn't installed: not checked)") is None),
        ("a small picture is warned of", lambda: "40 by 64 pixels" in plain.stderr),
    ]


def case_prefixes(work):
    """A chapter's prefixes declared on its <html> (with_prefixes), each
    attribute and value whose prefix can't be left out, whatever a value
    beside it says, and nothing else changed."""
    root = ('<?xml version="1.0" encoding="UTF-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops" lang="en" xml:lang="en">')
    body = "<head><title>T</title></head><body>%s</body></html>"
    plain = root + body % ('<p epub:type="bridgehead msv:gallery" title="a &gt; b">x</p>'
                           '<svg xmlns:xlink="http://www.w3.org/1999/xlink"><image '
                           'xlink:href="a.png"/></svg><p xml:space="preserve">y</p>')
    mixed = root + body % ('<p title=\' ssml:ph="no" x:y="z" \' x:y = "gone" id="p">'
                           '<i epub:type="se:name.person my:q" ssml:ph="\u00e6 &gt; b">W</i>'
                           "<b epub:type='my:r'>V</b></p>")
    text, left = epub.with_prefixes(mixed)
    spoken = epub.with_prefixes(root + body % '<p ssml:ph="a">x</p>')
    # One an element declares is its own and what's in it's, not what
    # follows's; and a page of white space, or of a declaration at each of
    # thousands of levels, is read once.
    scoped = root + body % '<p xmlns:x="u"><b x:y="1">a</b></p>%s'
    started = time.process_time()
    epub.with_prefixes(root + body % ('<p foo:a="b"' + " " * 100000 + ">x</p>"))
    epub.with_prefixes(root + body % ("".join(
        f'<p xmlns:x{n}="u" x{n}:a="b">' for n in range(20000)) + "</p>" * 20000))
    took = time.process_time() - started
    return [
        ("a chapter that uses none, or declares its own, or EPUB's, is as it was",
         lambda: epub.with_prefixes(plain) == (plain, [])),
        ("one that uses them declares each it knows, and leaves out the rest",
         lambda: text.startswith(root[:-1] + ' xmlns:ssml="http://www.w3.org/2001/10/synthesis" '
                                 'epub:prefix="se: https://standardebooks.org/vocab/1.0">')
         and '<p title=\' ssml:ph="no" x:y="z" \' id="p">'
             '<i epub:type="se:name.person" ssml:ph="\u00e6 &gt; b">W</i><b>V</b></p>' in text
         and sorted(left) == ["my:q", "my:r", "x:y"] or print(text, left)),
        ("what's left out is named, a long one cut and no more than six of them",
         lambda: epub.undeclared_said({"x:y": 2, "my:" + "q" * 100000: 1})
         == "my:" + "q" * 56 + "\u2026, x:y"
         and epub.undeclared_said(dict.fromkeys("abcdefg", 1)) == "a, b, c, d, e, f, ..."),
        ("the first of them alone, where a chapter uses one",
         lambda: spoken == ((root[:-1] + ' xmlns:ssml="http://www.w3.org/2001/10/synthesis">'
                             + body % '<p ssml:ph="a">x</p>'), [])),
        ("one an element declares holds in it, and not after it",
         lambda: epub.with_prefixes(scoped % "") == (scoped % "", [])
         and epub.with_prefixes(scoped % '<i x:y="1">b</i>') == (scoped % "<i>b</i>", ["x:y"])),
        ("a hundred thousand spaces in a tag, and a prefix declared at each of twenty thousand "
         "levels, are read in time", lambda: took < 10 or print(f"{took:.1f} s")),
        ("one that isn't well-formed otherwise is left for the output check to name",
         lambda: epub.with_prefixes(mixed.replace("</p>", "")) == (
             mixed.replace("</p>", ""), [])),
        ("and a chapter written so is well-formed XML, its namespaces resolved",
         lambda: ET.fromstring(text.encode("utf-8")) is not None),
    ]


CASES = [
    ("a cover", case_cover),
    ("the shape of the book", case_structure),
    ("the book's people", case_people),
    ("the book's identifiers", case_identified),
    ("the book's release", case_released),
    ("the table of contents read back", case_outline),
    ("tables survive assembly", case_tables_survive),
    ("a page with two title headings", case_two_titles),
    ("accessibility claims", case_claims),
    ("contents edge cases", case_contents_edges),
    ("targets and file names", case_targets),
    ("rewriting a page for the book", case_rewriting),
    ("divisions and landmarks", case_divisions),
    ("types declared in contents", case_declared_types),
    ("a one-page book's notes", case_one_page_notes),
    ("a one-page book's formulas in its titles and contents", case_one_page_formulas),
    ("an SVG picture's repeated ids", case_svg_ids),
    ("the prefixes a chapter's attributes use", case_prefixes),
]


# --------------------------------------------------------------------------

def run_cases(cases, keep):
    """The cases one after another, here: how many checks failed."""
    work = tempfile.mkdtemp(prefix="epub-tests-")
    failed = 0
    try:
        for label, case in cases:
            directory = os.path.join(work, re.sub(r"[^\w-]+", "-", label))
            try:
                checks = case(directory)
            except RAISED as exc:
                print(f"  ERROR {label}: {why(exc)}")
                failed += 1
                continue
            for name, predicate in checks:
                try:
                    passed = predicate()
                except RAISED as exc:
                    passed, name = False, f"{name}  ({why(exc)})"
                print(("  ok    " if passed else "  FAIL  ") + name)
                failed += not passed
    finally:
        if keep:
            print(f"\nOutput left in {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
    return failed


def main():
    parser = argparse.ArgumentParser(
        description="Check build-epub.py against the fixture documents.")
    parser.add_argument("--keep", action="store_true",
                        help="leave the built output in place")
    parallel.add_options(parser)
    arguments = parser.parse_args()

    if shutil.which("pandoc") is None:
        sys.exit("pandoc is not on the path.")
    version = subprocess.run(["pandoc", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < (3, 9):
        sys.exit(f"Pandoc {version} is too old; these tests need 3.9 or "
                 "later, as convert.py does.")
    missing = [n for n in NEEDED
               if not os.path.isfile(os.path.join(FIXTURES, n + ".docx"))]
    if missing:
        sys.exit("Missing fixtures: " + ", ".join(missing) +
                 "\nRebuild them with tests/make-filter-fixtures.py")
    if arguments.case_index is not None:
        # One case, for a run with them side by side: its lines, and how
        # many failed as the exit status.
        return min(run_cases([CASES[arguments.case_index]], arguments.keep), parallel.MOST)
    if arguments.jobs > 1:
        failed = parallel.run(os.path.abspath(__file__), CASES, (), arguments.jobs,
                              extra=["--keep"] if arguments.keep else [],
                              one=lambda some: run_cases(some, arguments.keep))
    else:
        failed = run_cases(CASES, arguments.keep)
    print(f"\n{failed} check(s) failed across {len(CASES)} case(s)"
          if failed else "\nall EPUB checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

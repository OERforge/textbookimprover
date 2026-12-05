#!/usr/bin/env python3
"""
run-convert-tests.py -- check convert.py, the driver, on the fixtures.

    python3 tests/run-convert-tests.py

Needs Pandoc 3.9 or later. Each case is a directory of the fixture
documents with a configuration, run through convert.py, and read back:
that a bare directory converts beside the sources as it always has, that
several targets each land in their own directory, that two targets whose
filter settings agree share one intermediate and two whose settings
differ do not, that a target away from the sources gets its media, and
that the reports are written once per book.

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
import base64
import csv
import html as html_lib
import glob
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
FIXTURES = os.path.join(HERE, "fixtures")
sys.path.insert(0, HERE)
import parallel  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "lib"))
import pandocversion  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import laidout  # noqa: E402

# A case writes its book into a folder file by file, and the folder is
# laid out as a project when a tool is first run in it: started() is
# subprocess.run with that done first, and place() answers where a file
# is, before the laying out and after.
started, place, beside = laidout.started, laidout.place, laidout.beside
NEEDED = ["metadata", "tables", "tables-b", "media-a", "math"]
# The suites' own range message, so that no run fetches the ISBN agency's
# (lib/isbnranges.py).
RANGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "isbn-ranges.xml")
os.environ["TEXTBOOKIMPROVER_ISBN_RANGES"] = RANGES

MULTI = """\
targets:
  html:
    format: html
  print:
    format: html
    header: "A *course* banner."
    footer: "Printed edition."
  wide:
    format: html
    archive: zip
    tables:
      wrap: false
  epub:
    format: epub3
"""


def convert(work, config=None, project=True, arguments=(), fixtures=NEEDED):
    """convert.py in work, with the Word fixtures named (all five unless a
    case says), the configuration given, and a project.yaml naming the
    book unless project is false."""
    os.makedirs(work, exist_ok=True)
    for name in fixtures:
        shutil.copy(os.path.join(FIXTURES, name + ".docx"), place(work, name + ".docx"))
    if config is not None:
        with open(place(work, "conversion.yaml"), "w",
                  encoding="utf-8") as fh:
            fh.write(config)
    if project:
        with open(place(work, "project.yaml"), "w",
                  encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.fixtures\n"
                     "  title: The Fixture Book\n")
    return started(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"]
        + list(arguments), cwd=work, capture_output=True, text=True,
        stdin=subprocess.DEVNULL)


def put_python(tools):
    """A python3 in tools that runs this Python. A script, not a link: a
    virtual environment's Python run through a link outside the
    environment starts without the environment's packages."""
    path = place(tools, "python3")
    with open(path, "w") as fh:
        fh.write("#!/bin/sh\nexec %s \"$@\"\n" % shlex.quote(sys.executable))
    os.chmod(path, 0o755)


def walk_json(node):
    """Every element of a Pandoc JSON document, depth first."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk_json(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk_json(value)


def fail(message):
    raise AssertionError(message)


def exists(*parts):
    return os.path.exists(place(*parts) if len(parts) > 1 else parts[0])


def read(*parts):
    with open(place(*parts) if len(parts) > 1 else parts[0], encoding="utf-8") as fh:
        return fh.read()


def epubcheck(path):
    """epubcheck's findings for the EPUB at path, run here, since the
    suite's runs leave the validators out (--quick): None, and a skip
    said, where epubcheck isn't installed or there's no EPUB."""
    sys.path.insert(0, os.path.join(ROOT, "lib"))
    import outputcheck
    command = outputcheck.find_validator("epubcheck")
    if not command:
        print("  skip  epubcheck not installed (EPUBCHECK_JAR)")
        return None
    return outputcheck.run_epubcheck(command, path) if os.path.exists(path) else None


def case_names(work):
    """A name that becomes a folder or a file is held to one rule: a target
    named ../../escaped had written two levels above the book, and a
    filename of ../../../fn-escaped.epub three, with no word. Each book is
    two folders down, so anything that escaped lands inside work/."""
    def book(name, config):
        folder = place(work, "outer", "inner", name)
        os.makedirs(folder)
        with open(place(folder, "page.md"), "w", encoding="utf-8") as fh:
            fh.write("# Page\n\nA line.\n")
        return convert(folder, config, fixtures=())
    climbing = book("climbing", "targets:\n  ../../escaped:\n    format: html\n")
    absolute = book("absolute", "targets:\n  html:\n    format: html\n"
                                f"    output_dir: {place(work, 'abs-target')}\n")
    named = book("named", "targets:\n  epub:\n    format: epub3\n"
                          "    filename: ../../../fn-escaped.epub\n")
    shared = book("shared", "targets:\n  html:\n    format: html\n    output_dir: pages\n"
                            "  plain:\n    format: html\n    output_dir: pages\n")
    beside = book("beside", "targets:\n  html:\n    format: html\n    output_dir: .\n")
    escaped = [os.path.relpath(place(folder, name), work)
               for folder, dirs, names in os.walk(work)
               for name in dirs + names
               if name in ("escaped", "abs-target", "fn-escaped.epub")]

    def fail(message):
        print("        " + message[:2000])
        return False
    return [
        ("a target named ../../escaped stops the run, offering a name, and nothing's written",
         lambda: climbing.returncode != 0
         and "a target is named '../../escaped', which isn't a name its folder can have"
             in climbing.stderr
         and "escaped, say" in climbing.stderr or fail(climbing.stderr)),
        ("an output_dir that's a full path stops it too",
         lambda: absolute.returncode != 0 and "output_dir is named" in absolute.stderr
         or fail(absolute.stderr)),
        ("a filename of ../../../fn-escaped.epub stops it, as one file's name it isn't",
         lambda: named.returncode != 0 and "isn't one file's name" in named.stderr
         or fail(named.stderr)),
        ("nothing's written outside a book whose names were refused",
         lambda: not escaped or fail(f"got: {escaped}")),
        ("two targets with one output_dir stop the run, naming both",
         lambda: shared.returncode != 0
         and "Targets html and plain both write into pages/" in shared.stderr
         and not exists(work, "outer", "inner", "shared", "pages") or fail(shared.stderr)),
        ("output_dir: . stops a project's run, which says each target has a folder of its own",
         lambda: beside.returncode != 0
         and "has output_dir: '.'. Each target is written to a folder of its own under output/" in beside.stderr
         and not exists(work, "outer", "inner", "beside", "output", "html")
         or fail(beside.stderr)),
    ]


OPTION_LUA = 'io.stderr:write("lua filter ran: success\\n")\n'
OPTION_MASTER = ("\\documentclass{article}\n\\begin{document}\nDummy text.\n\n"
                 "\\input{hello}\n\\end{document}\n")


def case_option_names(work):
    """A source whose name begins with "-" stops the run before anything
    is read: given bare, Pandoc took a LaTeX master named
    --lua-filter=hello.tex for an order to run hello.tex as a Lua
    program, which here only writes a line. So does a page named so, and
    a master latex.main names in a folder; a file of another kind named
    so doesn't."""
    def book(name, files, config="targets:\n  html:\n    format: html\n"):
        folder = place(work, name)
        for path, text in files.items():
            os.makedirs(os.path.dirname(place(folder, path)), exist_ok=True)
            with open(place(folder, path), "w", encoding="utf-8") as fh:
                fh.write(text)
        # Laid out before the settings are written, so that a folder
        # latex.main names goes with the sources.
        laidout.settled(folder)
        return convert(folder, config, fixtures=())
    markdown = book("markdown", {"--lua-filter=notes.md": "# Page\n\nA line.\n",
                                 "notes.md": OPTION_LUA})
    latex = book("latex", {"--lua-filter=hello.tex": OPTION_MASTER, "hello.tex": OPTION_LUA})
    # A file of the book's at the top, so that the folder is a book's.
    named = book("named", {"chapters/-book.tex": OPTION_MASTER, "chapters/hello.tex": "Hello.\n",
                           "macros.tex": "% Dummy macros.\n"},
                 "defaults:\n  latex:\n    main:\n      - \"chapters/-book.tex\"\n"
                 "targets:\n  html:\n    format: html\n")
    other = book("other", {"-notes.txt": "A note.\n", "page.md": "# Page\n\nA line.\n"})
    refused = "A source's name can't begin with a hyphen (-)"

    def fail(message):
        print("        " + message[:2000])
        return False
    return [
        ("a page named --lua-filter=notes.md stops the run, naming it, and no Lua runs",
         lambda: markdown.returncode != 0
         and refused in markdown.stderr and "Rename --lua-filter=notes.md," in markdown.stderr
         and "lua filter ran" not in markdown.stdout + markdown.stderr
         and not exists(place(work, "markdown"), "html") or fail(markdown.stdout + markdown.stderr)),
        ("so does a LaTeX master named --lua-filter=hello.tex, which the run finds itself",
         lambda: latex.returncode != 0
         and refused in latex.stderr and "Rename --lua-filter=hello.tex," in latex.stderr
         and "lua filter ran" not in latex.stdout + latex.stderr
         or fail(latex.stdout + latex.stderr)),
        ("and one latex.main names in a folder, whose name reaches latexmk alone",
         lambda: named.returncode != 0 and refused in named.stderr
         and "Rename chapters/-book.tex," in named.stderr or fail(named.stderr)),
        ("a file that isn't a source may begin with \"-\"",
         lambda: other.returncode == 0 and exists(place(work, "other"), "html", "page.html")
         or fail(other.stderr)),
    ]


def case_bare(work):
    """No configuration at all: one page per document, in html/."""
    result = convert(work, config=None, project=False)
    return [
        ("a bare directory converts into html/",
         lambda: all(exists(work, "html", n + ".html") for n in NEEDED)
         and not exists(work, "tables.html")),
        ("and stops at the project's sample, as a first run does, with the "
         "commands for the other two",
         lambda: result.returncode != 0
         and exists(work, "project-sample.yaml")
         and not exists(work, "packaging-sample.yaml")
         and "--init    writes packaging-sample.yaml" in result.stderr
         and "--init    writes conversion-sample.yaml" in result.stderr),
        ("the intermediates and the reports sit beside the sources",
         lambda: exists(work, "tables.filtered.json")
         and exists(work, "image-alt-missing.csv")
         and exists(work, "table-headers-new.csv")
         and not exists(work, "html", "image-alt-missing.csv")),
        ("the media go with the pages",
         lambda: exists(work, "html", "media-a", "media", "image1.png")),
    ]


HAND = """<!DOCTYPE html><html lang="en"><head><title>Front Matter</title>
<link rel="stylesheet" href="front/style.css"></head>
<body><h1>Front Matter</h1><p>By hand. <img src="front/logo.png" alt="Logo"></p>
</body></html>
"""


def case_hand_written(work):
    """A page the author wrote is copied, not rendered, and is in every
    output. It lives in _pt/ and its references resolve from the book's
    directory, as though it sat beside the sources."""
    os.makedirs(place(work, "front"), exist_ok=True)
    os.makedirs(place(work, "_pt"), exist_ok=True)
    with open(place(work, "_pt", "frontmatter.html"), "w",
              encoding="utf-8") as fh:
        fh.write(HAND)
    with open(place(work, "_pt", "notes.md"), "w",
              encoding="utf-8") as fh:
        fh.write("# Notes by hand\n\n![A logo](front/logo.png)\n")
    with open(place(work, "front", "style.css"), "w") as fh:
        fh.write("body {}\n")
    with open(place(work, "front", "logo.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    result = convert(work, "targets:\n  html:\n    format: html\n"
                           "  epub:\n    format: epub3\n",
                     arguments=["--zip"], fixtures=())
    import zipfile
    names = []
    if exists(work, "org.example.fixtures.imscc"):
        with zipfile.ZipFile(place(work, "org.example.fixtures.imscc")) as z:
            names = z.namelist()
    nav = ""
    if exists(work, "epub", "org.example.fixtures.epub"):
        with zipfile.ZipFile(place(work, "epub",
                                          "org.example.fixtures.epub")) as z:
            nav = z.read("EPUB/nav.xhtml").decode("utf-8")
    return [
        ("the run succeeds", lambda: result.returncode == 0),
        ("--zip, which the driver doesn't know, reaches the packager",
         lambda: exists(work, "org.example.fixtures.imscc")),
        ("the page is copied into the html target byte for byte",
         lambda: read(work, "html", "frontmatter.html") == HAND),
        ("with the files it refers to",
         lambda: exists(work, "html", "front", "style.css")
         and exists(work, "html", "front", "logo.png")),
        ("it is in the EPUB",
         lambda: "Front Matter" in nav),
        ("a Markdown page in _pt is converted, its image found from the "
         "book's directory",
         lambda: exists(work, "html", "notes.html")
         and 'src="front/logo.png"' in read(work, "html", "notes.html")),
        ("and in the cartridge, with its files",
         lambda: any(n.endswith("/frontmatter.html") for n in names)
         and any(n.endswith("/front/style.css") for n in names)),
        ("and the output check looked at it",
         lambda: "Output check: 2 page(s)" in result.stderr),
    ]


def case_targets(work):
    """Four targets: three HTML renderings and an EPUB."""
    result = convert(work, MULTI, fixtures=("tables", "media-a"))
    return [
        ("the run succeeds", lambda: result.returncode == 0),
        ("the html target writes into a folder of its name",
         lambda: exists(work, "html", "tables.html")),
        ("a second html target writes into its own directory",
         lambda: exists(work, "print", "tables.html")),
        ("with its footer",
         lambda: "Printed edition." in read(work, "print", "tables.html")
         and "Printed edition." not in read(work, "html", "tables.html")),
        ("a page's own content is its main landmark, its header setting a "
         "banner before it and its footer setting a contentinfo landmark "
         "after it, and a page with neither has its main landmark alone",
         lambda: re.search(r"<body>\s*<header>\s*<p>A <em>course</em> banner\.</p>"
                           r"\s*</header>\s*<main>\s*<h1", read(work, "print", "tables.html"))
         and re.search(r"</main>\s*<footer>\s*<p>Printed edition\.</p>\s*</footer>"
                       r"\s*</body>", read(work, "print", "tables.html"))
         and re.search(r"<body>\s*<main>\s*<h1", read(work, "html", "tables.html"))
         and re.search(r"</main>\s*</body>", read(work, "html", "tables.html"))
         and all(read(*parts).count("<main>") == 1 for parts in (
             (work, "print", "tables.html"), (work, "html", "tables.html")))),
        ("and the banner looks as it did as a paragraph, not centered over a "
         "wide space as Pandoc's stylesheet has a header",
         lambda: re.search(r"body > header \{\s*margin-bottom: 0;\s*text-align: inherit;",
                           read(work, "print", "tables.html"))),
        ("and its media beside its pages",
         lambda: exists(work, "print", "media-a", "media", "image1.png")),
        ("a target whose filter settings agree shares the intermediate",
         lambda: not exists(work, "print", "intermediates")),
        ("a target whose filter settings differ gets its own",
         lambda: exists(work, "wide", "intermediates",
                        "tables.filtered.json")
         and "table-wrapper" not in read(work, "wide", "intermediates",
                                         "tables.filtered.json")),
        ("and its pages come from it",
         lambda: 'class="table-wrapper"' not in read(work, "wide",
                                                     "tables.html")
         and 'class="table-wrapper"' in read(work, "html", "tables.html")),
        ("its archive holds its pages, not the intermediates kept in its folder",
         lambda: (lambda names: "wide/tables.html" in names
                  and not any(n.startswith("wide/intermediates") for n in names))(
             zipfile.ZipFile(place(work, "wide.zip")).namelist()
             if exists(work, "wide.zip") else [])),
        ("the epub target builds",
         lambda: exists(work, "epub", "org.example.fixtures.epub")),
        ("the reports are written once, for the book",
         lambda: exists(work, "image-alt-missing.csv")
         and not exists(work, "print", "image-alt-missing.csv")),
        ("the output check covers every target's pages",
         lambda: re.search(r"Output check: 6 page\(s\) and 1 EPUB",
                           result.stderr)),
        ("the packager packages the pages target",
         lambda: exists(work, "imsmanifest.xml")),
    ]


# A real one-pixel PNG: epubcheck reads the images.
import base64
ONE_PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC")

MARKDOWN = """---
title: Costs in the Long Run
---

# Costs in the Long Run

\\frontmatter

Text with a [reference](https://doi.org/10.1017/x){aria-label="DOI for Seidel 2014"}.
<!-- a citation, 28--29, which XHTML forbids in a comment -->

![A pipe vs. a tube](assets/Pipe Sizes.png)

![Written on Windows](assets\\Curve.png) ![Escaped away](assets\\_under.png)

::: matrix
|      | Left | Right |
|------|------|-------|
| Up   | 1    | 2     |
| Down | 3    | 4     |
:::

| Plain | Table |
|-------|-------|
| a     | b     |

## Economies of Scale

More text.
"""


def case_markdown(work):
    """A Markdown source is a page like a .docx is."""
    os.makedirs(place(work, "assets"), exist_ok=True)
    with open(place(work, "long run.md"), "w", encoding="utf-8") as fh:
        fh.write(MARKDOWN)            # a space in the name, on purpose
    for image in ("Pipe Sizes.png", "Curve.png", "_under.png"):
        with open(place(work, "assets", image), "wb") as fh:
            fh.write(ONE_PIXEL)
    # A leftover from v0.1: an .md with the same name as a .docx.
    with open(place(work, "tables.md"), "w", encoding="utf-8") as fh:
        fh.write("# old\n")
    result = convert(work, "defaults:\n  pages:\n    split_level: 2\n"
                           "  media:\n    fix_names: true\n"
                           "targets:\n  html:\n    format: html\n"
                           "  epub:\n    format: epub3\n", fixtures=("tables",))
    # "long run.md" is the page long-run: no space reaches an href.
    page = read(work, "html", "long-run.html") if exists(
        work, "html", "long-run.html") else ""
    section = read(work, "html", "long-run--economies-of-scale.html") \
        if exists(work, "html", "long-run--economies-of-scale.html") else ""
    validated = epubcheck(place(work, "epub", "org.example.fixtures.epub"))
    chapters = ""
    if exists(work, "epub", "org.example.fixtures.epub"):
        with zipfile.ZipFile(place(work, "epub", "org.example.fixtures.epub")) as z:
            chapters = "".join(z.read(n).decode("utf-8") for n in z.namelist()
                               if n.endswith(".xhtml") and n != "EPUB/nav.xhtml")
    empty_header = re.compile(r"<th\b[^>]*>\s*</th>")
    return [
        ("a stem with a space gives ids without one, and epubcheck agrees",
         lambda: validated == [] if validated is not None else True),
        ("the run succeeds", lambda: result.returncode == 0),
        ("the Markdown source becomes a page, split like any other",
         lambda: page and section),
        ("its title is the promoted heading",
         lambda: "<title>Costs in the Long Run</title>" in page),
        ("a ::: matrix table gets row headers, a plain one does not",
         lambda: page.count('<th scope="row">') == 2
         and '<th scope="col">Plain</th>' in page),
        ("its empty corner is a data cell, on the page and in the EPUB, as W3C's tables "
         "tutorial codes one, where Pandoc writes a header that heads nothing, and it's "
         "marked for page.css to draw as one",
         lambda: re.search(r'<thead>\s*<tr\b[^>]*>\s*<td class="empty-header"></td>\s*'
                           r'<th scope="col">Left</th>', page)
         and re.search(r'<thead>\s*<tr\b[^>]*>\s*<td class="empty-header"></td>\s*'
                       r'<th scope="col">Left</th>', chapters)
         and not empty_header.search(page) and not empty_header.search(chapters)),
        ("a link's aria-label survives",
         lambda: 'aria-label="DOI for Seidel 2014"' in page),
        ("an image named by path is copied beside the page under a safe "
         "name, and the page refers to that",
         lambda: exists(work, "html", "assets", "Pipe-Sizes.png")
         and 'src="assets/Pipe-Sizes.png"' in page
         and not exists(work, "html", "assets", "Pipe Sizes.png")),
        ("an image path written with a backslash is read with a slash under "
         "media.fix_names, and the run says so",
         lambda: 'src="assets/Curve.png"' in page
         and 'src="assets/_under.png"' in page
         and result.stderr.count("a path only Windows resolves") == 2),
        ("raw LaTeX is dropped, not shown",
         lambda: "frontmatter" not in page),
        ("a raw HTML comment is dropped, so a -- inside one reaches no "
         "output",
         lambda: "<!--" not in page and "28--29" not in page),
        ("no non-breaking space after \"vs.\" in alt text",
         lambda: 'alt="A pipe vs. a tube"' in page),
        ("an .md with a same-named .docx is a leftover, not a source",
         lambda: not exists(work, "html", "tables.md")
         and "tables.md is left over" in result.stderr),
        ("the EPUB has the page",
         lambda: exists(work, "epub", "org.example.fixtures.epub")),
    ]


WEB = """<!DOCTYPE html><html lang="en"><head><title>A Web Page -- The Site</title></head>
<body><nav><ul><li><a href="other.html">Other</a></li></ul></nav>
<main><div class="chapter"><div class="wrap"><p></p><h1>A Web Page</h1></div></div>
<table><thead><tr><th>Country</th><th>GDP</th></tr></thead>
<tbody><tr><th>Brazil</th><td>3,153</td></tr>
<tr><th>Canada</th><td>1,827</td></tr></tbody></table>
<table><tbody><tr><td>1</td><td>2</td></tr><tr><td>3</td><td>4</td></tr></tbody></table>
<table><tbody><tr><th>Prefix</th><th>Represents</th></tr>
<tr><td>kilo</td><td>one thousand</td></tr></tbody></table>
<iframe src="https://example.invalid/embed/x" title="A video"></iframe>
</main></body></html>
"""


def run_in(directory, contents=None, env=None, arguments=()):
    if contents is not None:
        with open(place(directory, "project.yaml"), "w",
                  encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.fixtures\n"
                     "  title: The Fixture Book\n" + contents)
    return started(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet", *arguments],
        cwd=directory, capture_output=True, text=True,
        stdin=subprocess.DEVNULL, env=env)


def same_pages(one, two):
    names = sorted(n for n in os.listdir(one) if n.endswith(".html"))
    return bool(names) and all(
        open(place(one, n), "rb").read()
        == open(place(two, n), "rb").read() for n in names)


def case_asciidoc(work):
    """An AsciiDoc book: a master file that includes its chapters."""
    os.makedirs(place(work, "images"))
    with open(place(work, "images", "lock.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    files = {
        "index.adoc": "= The Book\nAnn Author <ann@example.org>; Bo Writer\n"
                      ":imagesdir: images\n:toc: left\n:lang: en-GB\n\n"
                      "include::one.adoc[]\n\ninclude::two.adoc[]\n",
        "one.adoc": "= Chapter One\n\n== Keys\n\nSee <<Locks>> and "
                    "<<Chapter Two>>.\n\nimage::lock.png[A lock]\n",
        "two.adoc": "= Chapter Two\n\n[[locks-id]]\n== Locks\n\nBack to "
                    "<<Keys>>. Write to mailto:ann@example.org[Ann], or "
                    "try the `ftp://` scheme.\n",
    }
    for name, text in files.items():
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    result = convert(work, "targets:\n  html:\n    format: html\n", fixtures=())
    one = read(work, "html", "one.html") if exists(work, "html",
                                                    "one.html") else ""
    import yaml
    sample = yaml.safe_load(read(work, "project-sample.yaml"))["project"] \
        if exists(work, "project-sample.yaml") else {}
    return [
        ("each included file is a page, and the master isn't",
         lambda: result.returncode == 0 and one
         and exists(work, "html", "two.html")
         and not exists(work, "html", "index.html")),
        ("the chapter's = line is its title, its == sections are h2",
         lambda: "<title>Chapter One</title>" in one
         and re.search(r"<h2[^>]*>Keys</h2>", one)),
        ("an image takes the master's imagesdir",
         lambda: 'src="images/lock.png"' in one),
        ("Asciidoctor's own settings don't reach the page",
         lambda: 'id="TOC"' not in one),
        ("a reference by section title or chapter title lands, across "
         "chapters",
         lambda: 'href="two.html#locks-id"' in one
         and 'href="two.html"' in one
         and 'href="one.html#_keys"' in read(work, "html", "two.html")),
        ("the master's order is offered as contents in the project's sample",
         lambda: sample.get("contents") == ["one", "two"]),
        ("and its authors and language with it, the title project.yaml "
         "gives kept",
         lambda: sample.get("title") == "The Fixture Book"
         and sample.get("authors") == ["Ann Author", "Bo Writer"]
         and sample.get("language") == "en-GB"),
        ("a mailto: link keeps its scheme; a scheme in code is code, not a "
         "link",
         lambda: 'href="mailto:ann@example.org"' in read(work, "html",
                                                         "two.html")
         and "<code>ftp://</code>" in read(work, "html", "two.html")
         and 'href="ftp://"' not in read(work, "html", "two.html")),
    ]


def case_tree_layout(work):
    """A book laid out with its sources in src/book/ and its sidecars in
    sidecars/book/ builds and writes only under output/; the same book
    with everything in one folder stops the run, which names the utility
    that moves it, and once moved builds the same files."""
    def lay(folder, sources, sidecars):
        os.makedirs(os.path.join(sources, "assets"), exist_ok=True)
        if sources != folder:
            # A file among the sources named as the footer's text is, and
            # one named as a setting's file would be at the top.
            for name in ("Free to read", "page.css"):
                with open(os.path.join(sources, name), "w", encoding="utf-8") as fh:
                    fh.write("PLANTED { color: red }\n")
        os.makedirs(sidecars, exist_ok=True)
        with open(os.path.join(sources, "long run.md"), "w", encoding="utf-8") as fh:
            fh.write(MARKDOWN)
        for image in ("Pipe Sizes.png", "Curve.png", "_under.png"):
            with open(os.path.join(sources, "assets", image), "wb") as fh:
                fh.write(ONE_PIXEL)
        shutil.copy(os.path.join(FIXTURES, "tables.docx"), sources)
        with open(os.path.join(sidecars, "table-captions.csv"), "w",
                  encoding="utf-8-sig") as fh:
            fh.write("Label,Description\nTable 1.1,Intervals and their counts\n")
        with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("defaults:\n  footer: Free to read\n  media:\n    fix_names: true\n"
                     "targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n"
                     "  word:\n    format: docx\n")
        with open(os.path.join(folder, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.fixtures\n"
                     "  title: The Fixture Book\n")

    def build(folder):
        return subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"], cwd=folder,
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC"))

    def files(folder):
        found = {}
        for root, _dirs, names in os.walk(folder):
            for name in names:
                path = os.path.join(root, name)
                with open(path, "rb") as fh:
                    found[os.path.relpath(path, folder)] = hashlib.sha256(fh.read()).hexdigest()
        return found

    def fail(message):
        raise AssertionError(message)

    flat, tree = os.path.join(work, "flat"), os.path.join(work, "tree")
    lay(flat, flat, flat)
    lay(tree, os.path.join(tree, "src", "book"), os.path.join(tree, "sidecars", "book"))
    before = files(os.path.join(tree, "src"))
    flat_before = files(flat)
    ran_flat, ran_tree = build(flat), build(tree)
    flat_after = files(flat)
    # Each builder run by hand stops on it too, as it does on a folder
    # whose src/ holds a file beside the parts' folders.
    by_hand = {tool: subprocess.run(["python3", os.path.join(BIN, tool), "--no-sandbox", "-d", flat],
                                    capture_output=True, text=True, stdin=subprocess.DEVNULL)
               for tool in ("build-pdf.py", "build-epub.py", "build-cartridge.py")}
    init_flat = subprocess.run(["python3", os.path.join(BIN, "read-conversion-config.py"),
                                "-d", flat, "--init"], capture_output=True, text=True,
                               stdin=subprocess.DEVNULL)
    loose = os.path.join(work, "loose")
    os.makedirs(os.path.join(loose, "src", "figures"))
    with open(os.path.join(loose, "src", "main.tex"), "w", encoding="utf-8") as fh:
        fh.write("\\documentclass{book}\\begin{document}One.\\end{document}\n")
    ran_loose = build(loose)
    # The same book in one folder, moved by the utility a person would
    # use, and built: what it moves is checked for where it lands in the
    # unit suite, and here for what it builds.
    moved = os.path.join(work, "moved")
    lay(moved, moved, moved)
    mover = subprocess.run(
        ["python3", os.path.join(ROOT, "util", "move-to-src.py"), "-d", moved],
        capture_output=True, text=True, stdin=subprocess.DEVNULL)
    ran_moved = build(moved)
    built_moved = {name: {k: v for k, v in files(os.path.join(moved, "output", name)).items()
                          if not k.startswith("intermediates" + os.sep)}
                   for name in ("html", "epub", "word")}
    targets = {name: {k: v for k, v in files(os.path.join(tree, "output", name)).items()
                      if not k.startswith("intermediates" + os.sep)}
               for name in ("html", "epub", "word")}
    page = read(tree, "output", "html", "tables.html") \
        if exists(tree, "output", "html", "tables.html") else ""
    # A setting's file that isn't at the top stops the run, though the
    # sources hold one of its name; so does one that leads out.
    stops = {}
    for label, value in (("among", "page.css"), ("out", "../page.css"),
                         ("wrote", "output/html/long-run.html")):
        with open(os.path.join(tree, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write(f"targets:\n  html:\n    format: html\n    html:\n      css: {value}\n")
        with open(os.path.join(work, "page.css"), "w", encoding="utf-8") as fh:
            fh.write("PLANTED { color: red }\n")
        stops[label] = build(tree)
    return [
        ("the project's run succeeds",
         lambda: ran_tree.returncode == 0 and all(targets.values())
         or fail(ran_tree.stderr[-600:])),
        ("a book with everything in one folder stops the run, which says the folder "
         "isn't a project, names util/move-to-src.py with the folder, and writes nothing",
         lambda: ran_flat.returncode != 0
         and "isn't a project: it has no src/" in ran_flat.stderr
         and f"util/move-to-src.py -d {flat}" in ran_flat.stderr
         and "Nothing was converted." in ran_flat.stderr
         and flat_after == flat_before
         or fail(ran_flat.stderr[-600:] + str(sorted(set(flat_after) - set(flat_before))))),
        ("each builder run by hand stops on it likewise",
         lambda: all(run.returncode != 0 and "isn't a project" in run.stderr
                     and "util/move-to-src.py" in run.stderr
                     and "Nothing was built." in run.stderr for run in by_hand.values())
         and files(flat) == flat_before
         or fail(str({k: (v.returncode, v.stderr[-200:]) for k, v in by_hand.items()}))),
        ("and so does read-conversion-config.py --init, which writes no sample there",
         lambda: init_flat.returncode != 0 and "isn't a project" in init_flat.stderr
         and "Nothing was written." in init_flat.stderr and files(flat) == flat_before
         or fail(init_flat.stderr[-300:])),
        ("a folder whose src/ holds a file beside its folders stops the run too, naming "
         "the file",
         lambda: ran_loose.returncode != 0
         and "its src/ holds files of its own (main.tex)" in ran_loose.stderr
         and not os.path.exists(os.path.join(loose, "output"))
         or fail(ran_loose.stderr[-600:])),
        ("the book in one folder, moved by util/move-to-src.py, builds the same files",
         lambda: (mover.returncode == 0 or fail(mover.stderr[-600:]))
         and (ran_moved.returncode == 0 or fail(ran_moved.stderr[-600:]))
         and all(built_moved[n] and built_moved[n] == targets[n] for n in targets)
         or fail(str({n: sorted(set(built_moved[n].items()) ^ set(targets[n].items()))[:4]
                      for n in targets if built_moved[n] != targets[n]}))),
        ("a footer whose text is the name of a file among the sources is still that text",
         lambda: "Free to read" in page and "PLANTED" not in page),
        ("a stylesheet the settings name that is among the sources and not at the top "
         "stops the run, as one outside the project and one a run wrote do, each naming "
         "the setting",
         lambda: all(run.returncode != 0 and "html.css" in run.stderr + run.stdout
                     for run in stops.values())
         and "doesn't exist" in stops["among"].stderr + stops["among"].stdout
         and "leads out of the project" in stops["out"].stderr
         and "is in output/" in stops["wrote"].stderr
         or fail(str({k: (v.returncode, v.stderr[-300:]) for k, v in stops.items()}))),
        ("a sidecar in sidecars/book/ is read",
         lambda: "Intervals and their counts" in page),
        ("a picture a page names, one named with another case, and one named as Windows "
         "names it are found among the sources, under media.fix_names",
         lambda: all(exists(tree, "output", "html", "assets", image)
                     for image in ("Pipe-Sizes.png", "Curve.png", "_under.png"))),
        ("the run writes nothing among the sources and nothing at the project's top",
         lambda: files(os.path.join(tree, "src")) == before
         and sorted(os.listdir(tree)) == ["conversion.yaml", "output", "project.yaml",
                                          "sidecars", "src"]
         or fail(str(sorted(os.listdir(tree)))
                 + str(sorted(set(files(os.path.join(tree, "src"))) - set(before))[:6]))),
        ("intermediates go under output/work/, a target's own beside them, and drafts and "
         "reports under output/reports/book/",
         lambda: exists(tree, "output", "work", "parts", "book", "long-run.filtered.json")
         and exists(tree, "output", "work", "targets", "word", "long-run.filtered.json")
         and exists(tree, "output", "reports", "book", "table-captions-missing.csv")
         or fail(str(sorted(files(os.path.join(tree, "output")))[:40]))),
    ]


def case_one_moment(work):
    """A run with no SOURCE_DATE_EPOCH gives every program it starts one
    moment, the run's start, so its EPUB and its Word file are dated alike;
    and a second run, at another moment, builds nothing, since a target's
    stamp takes the moment only where the person set it."""
    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build():
        env = {k: v for k, v in os.environ.items()
               if k not in ("SOURCE_DATE_EPOCH", "TEXTBOOKIMPROVER_RUN_EPOCH")}
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
            cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
        said = done.stdout + done.stderr
        return done, set(re.findall(r"^(\w[\w-]*): built, since", said, re.M))

    def dates():
        found = {}
        epub = os.path.join(work, "output", "epub", "org.example.moment.epub")
        word = os.path.join(work, "output", "word", "one.docx")
        if os.path.isfile(epub):
            with zipfile.ZipFile(epub) as archive:
                opf = next(n for n in archive.namelist() if n.endswith(".opf"))
                found["epub"] = re.search(r'dcterms:modified">([^<]+)<',
                                          archive.read(opf).decode("utf-8"))
        if os.path.isfile(word):
            with zipfile.ZipFile(word) as archive:
                found["word"] = re.search(r"<dcterms:modified[^>]*>([^<]+)<",
                                          archive.read("docProps/core.xml").decode("utf-8"))
        return {k: v.group(1) if v else None for k, v in found.items()}

    write("project.yaml", "project:\n  identifier: org.example.moment\n  title: Moment\n"
          "  contents:\n    - one\n")
    write("conversion.yaml", "targets:\n  epub:\n    format: epub3\n  word:\n"
          "    format: docx\n")
    write("src/book/one.md", "# One\n\nA page.\n")
    began = time.time()
    first, first_built = build()
    ended = time.time()
    stamped = dates()
    time.sleep(1.5)
    second, second_built = build()
    # The run takes its moment once it has started, which on a busy
    # machine can be seconds after this case started it: any second from
    # then to the run's end is the run's own, where both files must agree.
    moments = {time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))
               for at in range(int(began), int(ended) + 1)}
    moment = min(moments)
    return [
        ("the EPUB and the Word file are dated by one moment, the run's start",
         lambda: first.returncode == 0 and first_built == {"epub", "word"}
         and stamped.get("epub") and stamped.get("epub") == stamped.get("word")
         and stamped["epub"] in moments
         or fail(first.stderr[-600:] + repr((stamped, moment)))),
        ("and a second run, at another moment, builds nothing",
         lambda: second.returncode == 0 and second_built == set()
         or fail(second.stderr[-600:] + repr(second_built))),
    ]


def case_late_moment(work):
    """A SOURCE_DATE_EPOCH that names no moment stops a run before anything
    is converted; one past 2147483647, the last LuaLaTeX dates a PDF by,
    builds, and a run with a PDF target says so once, its build-pdf.py
    not again, where a run without one doesn't."""
    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(moment):
        env = dict(os.environ, SOURCE_DATE_EPOCH=moment)
        env.pop("TEXTBOOKIMPROVER_RUN_EPOCH", None)
        env.pop("TEXTBOOKIMPROVER_PDF_DATE_SAID", None)
        return subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
            cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)

    write("project.yaml", "project:\n  identifier: org.example.late\n  title: Late\n"
          "  contents:\n    - one\n")
    write("conversion.yaml", "targets:\n  web:\n    format: html\n")
    write("src/book/one.md", "# One\n\nA page.\n")
    stopped = build("100000000000")
    after_stop = os.path.isdir(os.path.join(work, "output", "web"))
    plain = build("99999999999")
    write("conversion.yaml", "targets:\n  web:\n    format: html\n  print:\n    format: pdf\n")
    late = build("2147483648")
    said = (late.stdout + late.stderr).count("the last moment LuaLaTeX dates a PDF by")
    return [
        ("a moment past 99999999999 stops the run, saying so, with nothing converted",
         lambda: stopped.returncode != 0 and "SOURCE_DATE_EPOCH is '100000000000', which "
         "names no moment" in stopped.stderr and "Nothing was converted." in stopped.stderr
         and not after_stop or fail(stopped.stderr[-600:])),
        ("99999999999 builds a book with no PDF target, and nothing is said of LuaLaTeX",
         lambda: plain.returncode == 0 and "LuaLaTeX dates" not in plain.stdout + plain.stderr
         or fail(plain.stderr[-600:])),
        ("one past 2147483647 builds the PDF, and the run says once that LuaLaTeX can't "
         "date it by that moment",
         lambda: late.returncode == 0 and said == 1
         and os.path.isfile(os.path.join(work, "output", "print", "org.example.late.pdf"))
         or fail(repr(said) + " " + late.stderr[-800:]
                 + repr(sorted(os.listdir(os.path.join(work, "output")))
                        if os.path.isdir(os.path.join(work, "output")) else []))),
    ]


def case_build_record(work):
    """A run writes output/ti-build.yaml when it ends: every value a
    string; the moment, the command, the project, this copy, each stamp,
    and each target, built or up to date; and the SHA-256 of each output,
    which are the files'. A link left at the record's new file isn't followed,
    and a check-only run leaves the record alone."""
    import hashlib
    import yaml

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(*extra):
        env = dict(os.environ, SOURCE_DATE_EPOCH="1763251201")
        env.pop("TEXTBOOKIMPROVER_RUN_EPOCH", None)
        return subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet",
             *extra], cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=env)

    record_path = os.path.join(work, "output", "ti-build.yaml")

    def record():
        with open(record_path, encoding="utf-8") as fh:
            return fh.read()

    def strings(value):
        if isinstance(value, dict):
            return all(isinstance(k, str) and strings(v) for k, v in value.items())
        if isinstance(value, list):
            return all(strings(v) for v in value)
        return isinstance(value, str)

    def sha(name):
        with open(os.path.join(work, name), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    write("project.yaml", "project:\n  identifier: org.example.record\n  title: Record\n"
          "  contents:\n    - one\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n  epub:\n"
          "    format: epub3\n")
    write("src/book/one.md", "# One\n\nA page.\n")
    first = build()
    text = record() if os.path.isfile(record_path) else ""
    made = yaml.safe_load(text) if text else {}
    victim = os.path.join(work, "victim.txt")
    write("victim.txt", "kept\n")
    os.symlink(victim, record_path + ".new")
    second = build()
    again = yaml.safe_load(record()) if os.path.isfile(record_path) else {}
    with open(victim, encoding="utf-8") as fh:
        kept = fh.read()
    before = record()
    checked = build("--check-only")
    targets = lambda values: {name: t.get("built") for name, t in
                              ((values.get("parts") or {}).get("book") or {})
                              .get("targets", {}).items()}
    outputs = made.get("outputs") or {}
    return [
        ("every value is a string, and the run, the project, and this copy are named",
         lambda: first.returncode == 0 and strings(made)
         and made["record"] == "1" and made["run"]["moment"] == "1763251201"
         and made["run"]["moment from"] == "SOURCE_DATE_EPOCH"
         and made["run"]["exit status"] == "0"
         and made["run"]["command"] == ["convert.py", "--no-sandbox", "--quick", "--quiet"]
         and made["project"]["identifier"] == "org.example.record"
         and made["textbookimprover"]["version"]
         and {"target-epub.json", "target-html.json"} <= set(made["stamps"])
         or fail(first.stderr[-600:] + text[:1500])),
        ("each target was built, and each output's SHA-256 is the file's",
         lambda: targets(made) == {"html": "yes", "epub": "yes"}
         and "output/epub/org.example.record.epub" in outputs
         and "output/html/one.html" in outputs
         and all(sha(name) == value for name, value in outputs.items())
         and not any(n.startswith("output/work/") or n.endswith("ti-build.yaml")
                     for n in outputs) or fail(repr((targets(made), outputs)))),
        ("a second run says its targets are up to date, and a link left at the record's new "
         "file isn't followed",
         lambda: second.returncode == 0 and targets(again) == {"html": "up to date",
                                                               "epub": "up to date"}
         and kept == "kept\n" and not os.path.lexists(record_path + ".new")
         or fail(second.stderr[-600:] + repr((targets(again), kept)))),
        ("a check-only run leaves the record alone",
         lambda: checked.returncode == 0 and record() == before
         or fail(checked.stderr[-600:])),
    ]


def case_build_record_latex(work):
    """The build record says what LaTeX built a PDF with: the LaTeX
    release, the TeX Live packages that hold what it read, with their
    revisions, or the files where there's no package database, each face
    the PDF embeds and where it came from, and each other file it read
    outside TeX's tree with its SHA-256, none of the project's own; and a
    second run, the PDF up to date, says the same."""
    import yaml

    def fail(message):
        raise AssertionError(message)
    if shutil.which("lualatex") is None:
        print("  skip  lualatex not installed; what the build record says of LaTeX isn't "
              "checked")
        return []

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    write("project.yaml", "project:\n  identifier: org.example.texrecord\n  title: Record\n"
          "  contents:\n    - one\n")
    write("conversion.yaml", "targets:\n  pdf:\n    format: pdf\n")
    write("src/book/one.md", "# One\n\nA page with $x^2$ and **bold** words.\n")
    done = subprocess.run(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
        cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    path = os.path.join(work, "output", "ti-build.yaml")
    record = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            record = yaml.safe_load(fh) or {}
    latex = (record.get("latex") or {}).get("pdf") or {}
    again = subprocess.run(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
        cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    later = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            later = yaml.safe_load(fh) or {}
    top = os.path.realpath(work)
    others = latex.get("other files read") or {}
    fonts = latex.get("fonts")
    return [
        ("the record names the LaTeX release and what LaTeX read in TeX's tree",
         lambda: done.returncode == 0 and latex.get("engine") == "lualatex"
         and re.match(r"\d{4}-\d{2}-\d{2}", latex.get("latex", ""))
         and ("amsmath" in (latex.get("packages") or {})
              and all(re.fullmatch(r"\d+", r) for r in latex["packages"].values())
              or any(f.endswith("/amsmath.sty") for f in latex.get("tex files") or []))
         or fail(done.stderr[-600:] + repr(latex)[:1500])),
        ("each face the PDF embeds, and where it came from",
         lambda: fonts == "pikepdf isn't installed"
         or isinstance(fonts, dict) and fonts and all(
             isinstance(v, dict) and (v.get("package") or v.get("file in TeX's tree")
                                      or v.get("file")) for v in fonts.values())
         or fail(repr(fonts))),
        ("each other file it read, outside TeX's tree and the project, by its SHA-256",
         lambda: all(os.path.isabs(k) and not (os.path.realpath(k) + os.sep).startswith(top + os.sep)
                     and re.fullmatch(r"[0-9a-f]{64}|larger than 64 MiB|can't be read", v)
                     for k, v in others.items()) or fail(repr(others)[:1500])),
        ("a second run, the PDF up to date, still says what LaTeX built it with",
         lambda: again.returncode == 0
         and later["parts"]["book"]["targets"]["pdf"]["built"] == "up to date"
         and (later.get("latex") or {}).get("pdf") == latex
         or fail(again.stderr[-600:] + repr(later.get("latex"))[:600])),
    ]


def case_build_record_pandoc_route(work):
    """A PDF Pandoc builds itself (OER_PDF_VIA=pandoc), which leaves no
    list of what LaTeX read, is in the build record too: the files its
    LaTeX's output names stand in for the list, the record saying so, and
    only those in TeX's tree, since a book's text can name any path there,
    so a file it names elsewhere isn't hashed into the record."""
    import yaml

    def fail(message):
        raise AssertionError(message)
    if shutil.which("lualatex") is None:
        print("  skip  lualatex not installed; what the build record says of Pandoc's own "
              "route isn't checked")
        return []
    for name, text in (
            ("project.yaml", "project:\n  identifier: org.example.pandocroute\n"
                             "  title: Route\n  contents:\n    - one\n"),
            ("conversion.yaml", "targets:\n  pdf:\n    format: pdf\n"),
            ("src/book/one.md", "# One\n\nA page with $x^2$ and **bold** words.\n\n"
                                "```{=latex}\n\\typeout{(" + os.path.realpath(__file__) + ")}\n```\n")):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    done = subprocess.run(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
        cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL,
        env=dict(os.environ, OER_PDF_VIA="pandoc"))
    path = os.path.join(work, "output", "ti-build.yaml")
    record = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            record = yaml.safe_load(fh) or {}
    latex = (record.get("latex") or {}).get("pdf") or {}
    return [
        ("the record names the LaTeX release and what LaTeX's output says it read, and says "
         "where the list came from",
         lambda: done.returncode == 0 and latex.get("engine") == "lualatex"
         and re.match(r"\d{4}-\d{2}-\d{2}", latex.get("latex", ""))
         and "LaTeX's output" in latex.get("files listed from", "")
         and ("amsmath" in (latex.get("packages") or {})
              or any(f.endswith("/amsmath.sty") for f in latex.get("tex files") or []))
         or fail(done.stderr[-600:] + repr(latex)[:1500])),
        ("a file the book's text names in LaTeX's output, outside TeX's tree, isn't hashed",
         lambda: latex.get("other files read") == {} or fail(repr(latex.get("other files read")))),
    ]


def case_page_audience(work):
    """Pages for an audience in a cartridge, made from a site that's an
    edition for every reader: a page or group's audience in
    contents giving its resource roles where they restrict, Instructor
    before Mentor, none for a page whose audience has learners in it, a
    group's audience its pages', a page's own replacing it; the manifest
    valid against Common Cartridge 1.1; a warning for a page for mentors
    alone, for each link from a page learners can see to one hidden from
    them, once for the contents page, the menu, and the pager, and one
    saying what Brightspace does with such links; no such warning where
    nothing is hidden; and an audience that isn't one stopping the run
    before anything is built."""
    import importlib.util
    import xml.etree.ElementTree as ET

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    manifest = os.path.join(work, "output", "packages", "cartridge", "imsmanifest.xml")

    def build(contents):
        write("project.yaml", "project:\n  identifier: org.example.audience\n  title: For\n"
              "  editions:\n    course: {audience: [learners, instructors, mentors]}\n"
              "  contents:\n" + contents)
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet"], cwd=work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        return done, done.stdout + done.stderr
    write("conversion.yaml", "targets:\n  html:\n    format: html\n    menu: on\n"
          "    edition: course\n")
    write("packaging.yaml", "targets:\n  cartridge:\n    format: common-cartridge\n")
    write("src/book/one.md", "# One\n\nSee [the key](key.md).\n")
    for page in ("two", "key", "guide", "open", "mentor"):
        write(f"src/book/{page}.md", f"# {page.title()}\n\nText.\n")
    hidden, said = build("    - generate: toc\n    - one\n    - two\n"
                         "    - {page: key, audience: instructors}\n"
                         "    - title: Guides\n      audience: [mentors, instructors]\n"
                         "      items: [guide, {page: open, audience: [learners, instructors]}]\n"
                         "    - {page: mentor, audience: mentors}\n")
    ns = {"cp": "http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1",
          "lom": "http://ltsc.ieee.org/xsd/imsccv1p1/LOM/resource"}
    roles, known_as = {}, None
    if os.path.isfile(manifest):
        known_as = ET.parse(manifest).getroot().get("identifier")
        for resource in ET.parse(manifest).getroot().iterfind(".//cp:resource", ns):
            roles[resource.get("identifier")] = [
                v.text for v in resource.iterfind(".//lom:intendedEndUserRole/lom:value", ns)]
        spec = importlib.util.spec_from_file_location(
            "validator", os.path.join(BIN, "validate-manifest.py"))
        validator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validator)
        valid = validator.validate_with_schema(manifest)
    else:
        valid = (False, ["no manifest"])
    everyone, everyone_said = build("    - one\n    - {page: two, audience: learners}\n"
                                    "    - key\n    - guide\n    - open\n    - mentor\n")
    everyone_roles = open(manifest, encoding="utf-8").read().count("intendedEndUserRole") \
        if os.path.isfile(manifest) else -1
    slip, slip_said = build("    - one\n    - {page: key, audience: instructor}\n")
    return [
        ("roles where they restrict: Instructor, Instructor then Mentor for a group's, "
         "none where learners are in it, Mentor alone, none for everyone",
         lambda: roles.get("res-key") == ["Instructor"]
         and roles.get("res-guide") == ["Instructor", "Mentor"]
         and roles.get("res-open") == [] and roles.get("res-mentor") == ["Mentor"]
         and roles.get("res-one") == [] and roles.get("res-toc") == []
         or fail(repr(roles) + said[-1500:])),
        ("the manifest with roles valid against Common Cartridge 1.1, known by the edition's "
         "identifier",
         lambda: valid[0] and known_as == "org.example.audience.course"
         or fail(repr((valid, known_as)))),
        ("a warning for a page for mentors alone, a page's link, the contents page, the "
         "menu, and the pager, each once, and what Brightspace does",
         lambda: hidden.returncode == 0
         and said.count("mentor is for mentors alone, which Canvas shows to learners") == 1
         and said.count("one links to key, which is hidden from learners.") == 1
         and "two links to" not in said and "open links to" not in said
         and said.count("the contents page, toc, links to 3 page(s) hidden from learners "
                        "(guide, key, mentor).") == 1
         and said.count("every page's menu links to the 3 page(s) hidden from learners.") == 1
         and said.count("the pager links to a page hidden from learners from two (to key), "
                        "open (to guide), open (to mentor).") == 1
         and said.count("In Brightspace with its default settings, a learner who follows a "
                        "link to a page hidden from learners can open it") == 1
         or fail(said[-2500:])),
        ("nothing hidden, no roles and no warning of hidden pages",
         lambda: everyone.returncode == 0 and everyone_roles == 0
         and "hidden from learners" not in everyone_said
         or fail(everyone_said[-1500:] + repr(everyone_roles))),
        ("an audience that isn't one a stop before anything is built",
         lambda: slip.returncode != 0
         and "contents: key: audience 'instructor' isn't one of learners, instructors, "
         "mentors" in slip_said and "Nothing was built." in slip_said
         or fail(slip_said[-1500:])),
    ]


def case_audience_editions(work):
    """Editions of a book (project.editions): the default edition, for
    learners, leaving out the pages the book's contents give to other
    readers from an html target's pages, contents page, menu, and pager,
    a Word target's files, an EPUB's, and a PDF's, and from a cartridge
    made from the html target's pages; a group of them left out with its
    pages; each page kept keeping its number, a PDF's too, which LaTeX
    numbers; the pages an earlier build of the target wrote gone; the run
    saying which pages each edition leaves out and which numbers it skips,
    and warning of a link to one, not of one in a passage for another
    audience; a passage and a phrase for instructors left out of the
    default edition, kept in the instructors', and kept as written in a
    Markdown target; the instructors' EPUB with its identifier, file, and
    ISBN, the default edition's with the book's, both with the book's
    DOI; and an edition the project doesn't give, one on a target that
    writes the book's sources again, the default edition given an ISBN,
    and a passage's audience that isn't one, each a stop before anything
    is built."""
    import xml.etree.ElementTree as ET
    import zipfile

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def project(editions):
        write("project.yaml", "project:\n  identifier: org.example.ed\n  title: Editions\n"
              "  numbering: true\n  doi: 10.5555/ed\n  isbn: {epub: 978-0-306-40615-7}\n"
              "  editions:\n" + editions + "  contents:\n"
              "    - generate: toc\n    - one\n"
              "    - title: Two\n      items: [two, {page: key2, audience: instructors}, three]\n"
              "    - {page: answers, audience: instructors}\n    - four\n"
              "    - {page: mine, audience: learners}\n"
              "    - title: Solutions\n      role: appendix\n      audience: instructors\n"
              "      items: [sol]\n    - {page: extra, role: appendix}\n")

    def build(targets):
        write("conversion.yaml", "targets:\n" + targets)
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet"], cwd=work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        return done, done.stdout + done.stderr
    pdf_too = shutil.which("lualatex") is not None
    if not pdf_too:
        print("  skip  lualatex not installed; a PDF edition isn't checked")
    instructors = ("    instructors:\n      audience: instructors\n"
                   "      title: Instructor's Edition\n"
                   "      isbn: {epub: 978-1-5661-9909-4}\n")
    write("packaging.yaml", "targets:\n  cartridge:\n    format: common-cartridge\n"
          "    includes: [site]\n")
    one = ("# One\n\nSee [the answers](answers.md).\n\n"
           "::: {audience=\"instructors\"}\nThe [key](key2.md) is yours.\n:::\n\n"
           "A [teaching tip]{audience=\"instructors\"} here.\n")
    write("src/book/one.md", one)
    write("src/book/two.md", "# Two\n\nIntro.\n")
    for page in ("key2", "three", "answers", "four", "mine", "sol", "extra"):
        write(f"src/book/{page}.md", f"# {page.title()}\n\nText.\n")
    project("    default: {audience: [learners, instructors]}\n")
    earlier, earlier_said = build("  site:\n    format: html\n    menu: on\n")
    had = os.path.isfile(os.path.join(work, "output", "site", "answers.html"))
    project("    default: {title: Student Edition}\n" + instructors)
    done, said = build(
        "  site:\n    format: html\n    menu: on\n"
        "  word:\n    format: docx\n"
        "  teach:\n    format: epub3\n    edition: instructors\n"
        "  student:\n    format: epub3\n"
        "  copy:\n    format: markdown\n"
        + ("  printed:\n    format: pdf\n" if pdf_too else ""))
    out = os.path.join(work, "output")

    def listed(folder, suffix):
        place = os.path.join(out, folder)
        return sorted(f[:-len(suffix)] for f in os.listdir(place) if f.endswith(suffix)) \
            if os.path.isdir(place) else []

    def page(stem):
        path = os.path.join(out, "site", stem + ".html")
        return open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
    titles = {stem: (re.search(r"<title>(.*?)</title>", page(stem), re.S) or [None, ""])[1]
              for stem in ("three", "four", "mine", "extra")}
    kept = ["extra", "four", "mine", "one", "three", "toc", "two"]
    gone = ("answers.html", "key2.html", "sol.html")

    def epub(folder, name):
        path = os.path.join(out, folder, name)
        if not os.path.isfile(path):
            return "", "", ""
        with zipfile.ZipFile(path) as z:
            text = " ".join(z.read(n).decode("utf-8") for n in z.namelist()
                            if n.startswith("EPUB/text/"))
            return (z.read("EPUB/content.opf").decode("utf-8"),
                    z.read("EPUB/nav.xhtml").decode("utf-8"), text)
    teach_opf, teach_nav, teach_text = epub("teach", "org.example.ed.instructors.epub")
    student_opf = epub("student", "org.example.ed.epub")[0]
    copied = ""
    if os.path.isfile(os.path.join(out, "copy", "one.md")):
        copied = open(os.path.join(out, "copy", "one.md"), encoding="utf-8").read()
    text = ""
    pdf = os.path.join(out, "printed", "org.example.ed.pdf")
    if os.path.isfile(pdf):
        import pdftext
        text = " ".join(" ".join(pdftext.marked_text(pdf).values()).split())
    manifest = os.path.join(out, "packages", "cartridge", "imsmanifest.xml")
    ns = {"cp": "http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"}
    resources, items, identifier = [], [], None
    if os.path.isfile(manifest):
        root = ET.parse(manifest).getroot()
        identifier = root.get("identifier")
        resources = sorted(r.get("identifier") for r in root.iterfind(".//cp:resource", ns))
        items = [t.text for t in root.iterfind(".//cp:organization//cp:title", ns)]
    project("    default: {isbn: {epub: 978-1-5661-9909-4}}\n" + instructors)
    stopped, stopped_said = build("  bad:\n    format: html\n    edition: teachers\n"
                                  "  copy:\n    format: markdown\n    edition: instructors\n")
    project(instructors)
    write("src/book/one.md", one.replace('audience=\"instructors\"}\nThe',
                                         'audience=\"instructor\"}\nThe'))
    slip, slip_said = build("  site:\n    format: html\n")
    return [
        ("the default edition leaves out the pages for others, a group of them too, and the "
         "pages an earlier build wrote",
         lambda: earlier.returncode == 0 and had and done.returncode == 0
         and listed("site", ".html") == kept
         or fail(repr((had, listed("site", ".html"))) + said[-2000:])),
        ("each page it keeps keeps its number",
         lambda: titles == {"three": "2.2 Three", "four": "4 Four", "mine": "5 Mine",
                            "extra": "B Extra"} or fail(repr(titles))),
        ("its contents page, menu, and pager name no page it leaves out, and a page's own "
         "link to one stays as written",
         lambda: not any(g in written for stem in kept for written in
                         re.findall(r"<nav\b.*?</nav>", page(stem), re.S)
                         + [page("toc").split("<main", 1)[-1]] for g in gone)
         and 'rel="prev" href="three.html"' in page("four")
         and 'href="answers.html"' in page("one")
         or fail(page("toc")[-1500:])),
        ("a Word target leaves them out",
         lambda: listed("word", ".docx") == [k for k in kept if k != "toc"]
         or fail(repr(listed("word", ".docx")))),
        ("the run says what each edition leaves out and the numbers it skips, and warns of "
         "a link to one, not of one in a passage for another audience",
         lambda: said.count("NOTE: site: the default edition, for learners, leaves out 3 "
                            "page(s) the contents give to other readers: 2.1 Key2, 3 Answers, "
                            "and A Solutions.") == 1
         and said.count("NOTE: site: its numbering skips 2.1, 3, and A, so every other "
                        "page keeps the number it has in the book.") == 1
         and said.count("WARNING: site: one links to answers (Answers), which the default "
                        "edition, for learners, leaves out, so the link leads to no page of it. "
                        "A passage for that page's readers around the link, ::: "
                        "{audience=\"instructors\"}, leaves it out of every edition that "
                        "leaves the page out.") == 1
         and said.count("WARNING: word: one links to answers") == 1
         and "links to key2" not in said
         and said.count("NOTE: teach: the edition instructors, for instructors, leaves out 1 "
                        "page(s) the contents give to other readers: 5 Mine.") == 1
         and "not on disk" not in said
         or fail(said[-3000:])),
        ("a passage and a phrase for instructors: out of the default edition, in the "
         "instructors', and as written in a Markdown target",
         lambda: "is yours" not in page("one") and "teaching tip" not in page("one")
         and "is yours" in teach_text and "teaching tip" in teach_text
         and '::: {audience="instructors"}' in copied
         and '[teaching tip]{audience="instructors"}' in copied
         or fail(page("one")[-800:] + copied)),
        ("the instructors' EPUB: its identifier, file, and ISBN, the book's DOI, and the page "
         "for learners left out; the default edition's EPUB the book's",
         lambda: "<dc:identifier id=\"epub-id-1\">org.example.ed.instructors</dc:identifier>"
         in teach_opf and "9781566199094" in teach_opf and "9780306406157" not in teach_opf
         and "10.5555/ed" in teach_opf
         and "Mine<" not in teach_nav and ">3 Answers<" in teach_nav and ">B Extra<" in teach_nav
         and "<dc:identifier id=\"epub-id-1\">org.example.ed</dc:identifier>" in student_opf
         and "9780306406157" in student_opf and "10.5555/ed" in student_opf
         or fail(teach_opf[:1500] + student_opf[:800])),
        ("a PDF keeps each page's number, LaTeX's counters set where its edition skips one",
         lambda: not pdf_too or ("2.2 Three" in text and "4 Four" in text and "B Extra" in text
                                 and "Answers" not in text and "3 Four" not in text)
         or fail(text[:1500])),
        ("a cartridge of the default edition's pages leaves the same out, each page's number "
         "kept, under the book's identifier",
         lambda: resources == ["res-" + k for k in kept] and identifier == "org.example.ed"
         and "2.2 Three" in items and "4 Four" in items and "B Extra" in items
         and "3 page(s) the contents give to readers other than learners are left out, as the "
         "html target site leaves them out of the default edition, for learners." in said
         or fail(repr((identifier, resources, items)))),
        ("an edition the project doesn't give, one on a Markdown target, and the default "
         "edition given an ISBN, a stop before anything is built",
         lambda: stopped.returncode != 0
         and "project.editions.default.isbn isn't a setting of an edition's; the default "
         "edition's identifier, ISBNs, and DOI are the project's own" in stopped_said
         and "target bad: there's no edition named 'teachers' in project.editions; it names "
         "instructors" in stopped_said
         and "target copy names the edition 'instructors', which a markdown target can't "
         "build" in stopped_said and "Nothing was built." in stopped_said
         or fail(stopped_said[-1500:])),
        ("a passage's audience that isn't one, a stop before anything is built",
         lambda: slip.returncode != 0
         and "one: a passage's audience 'instructor' isn't one of learners, instructors, "
         "mentors" in slip_said and "Nothing was built." in slip_said
         or fail(slip_said[-1500:])),
    ]


def case_audience_variants(work):
    """Variant files for an audience: <page>.instructors.<ext> standing in
    for a page in each edition whose audience names instructors,
    <page>.mentors.<ext> in each that names mentors and not instructors,
    <page>.learners.<ext> in each that names learners alone of the three,
    the page itself in the rest, and a target's own variant before any;
    no variant a page of its own, nor in a Markdown target's copy; a Word
    variant's pictures its own, though they're named as the page's are,
    and one with no alt text of its own taking the page's for the same
    picture, matched by its bytes; and a target named for a reader and a
    variant for an audience standing in for no page, each a stop before
    anything is converted."""
    import zlib

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(targets, editions=""):
        write("project.yaml", "project:\n  identifier: org.example.var\n  title: Variants\n"
              "  editions:\n    instructors: {audience: instructors}\n"
              "    both: {audience: [learners, instructors]}\n" + editions
              + "  contents: [one, two, three, pic]\n")
        write("conversion.yaml", "targets:\n" + targets)
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet"], cwd=work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        return done, done.stdout + done.stderr
    for name, text in (("one", "One for everyone"), ("one.instructors", "One for instructors"),
                       ("two", "Two for everyone"), ("two.learners", "Two for learners"),
                       ("three", "Three for everyone"), ("three.teach", "Three for teach"),
                       ("three.instructors", "Three for instructors")):
        write(f"src/book/{name}.md", f"# {name.split('.')[0].title()}\n\n{text}.\n")

    def png(path, rgb):
        raw = b"".join(b"\x00" + bytes(rgb) * 8 for _ in range(8))

        def chunk(kind, data):
            return (len(data).to_bytes(4, "big") + kind + data
                    + (zlib.crc32(kind + data) & 0xffffffff).to_bytes(4, "big"))
        with open(path, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", bytes.fromhex("0000000800000008"
                                                                        "0802000000"))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    def color(path):
        if not os.path.isfile(path):
            return None
        data = open(path, "rb").read()
        at = data.index(b"IDAT")
        return zlib.decompress(data[at + 4:at + 4 + int.from_bytes(data[at - 4:at], "big")])[1:4]
    made = os.path.join(work, "made")
    os.makedirs(made, exist_ok=True)
    png(os.path.join(made, "red.png"), (255, 0, 0))
    png(os.path.join(made, "blue.png"), (0, 0, 255))
    # The page's red picture and the variant's blue one both rId10, its red
    # one rId13, as Pandoc's Word writer numbers them (measured, 3.14).
    for name, text in (("pic", "# Pic\n\n![](red.png)\n\nPic for everyone.\n"),
                       ("pic.instructors",
                        "# Pic\n\n![](blue.png)\n\n![](red.png)\n\nPic for instructors.\n")):
        write(f"made/{name}.md", text)
        subprocess.run(["pandoc", f"{name}.md", "-o",
                        os.path.join(work, "src", "book", f"{name}.docx")], cwd=made, check=True)
    write("sidecars/book/image-alt.csv", "Image,Alt\npic/media/rId10.png,A red square\n")
    done, said = build("  site: {format: html}\n  teach: {format: html, edition: instructors}\n"
                       "  both: {format: html, edition: both}\n  copy: {format: markdown}\n")
    out = os.path.join(work, "output")

    def text(target, stem):
        path = os.path.join(out, target, stem + ".html")
        found = re.search(r"<p>([^<]*) for ([a-z]+)\.</p>", open(path, encoding="utf-8").read()) \
            if os.path.isfile(path) else None
        return found.group(2) if found else None
    got = {t: [text(t, stem) for stem in ("one", "two", "three")] for t in ("site", "teach", "both")}

    def pictures(target):
        path = os.path.join(out, target, "pic.html")
        page = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
        found = []
        for tag in re.findall(r"<img\b[^>]*>", page):
            src = re.search(r'\bsrc="([^"]+)"', tag).group(1)
            alt = re.search(r'\balt="([^"]*)"', tag)
            found.append((src, alt.group(1) if alt else None,
                          color(os.path.join(out, target, src))))
        return found
    site_pictures, teach_pictures = pictures("site"), pictures("teach")
    missing = os.path.join(out, "reports", "book", "image-alt-missing.csv")
    missing = open(missing, encoding="utf-8-sig").read() if os.path.isfile(missing) else ""

    def listed(folder):
        place = os.path.join(out, folder)
        return sorted(os.listdir(place)) if os.path.isdir(place) else []
    copied = open(os.path.join(out, "copy", "one.md"), encoding="utf-8").read() \
        if os.path.isfile(os.path.join(out, "copy", "one.md")) else ""
    # A target's own variant stops a run without the target
    # (case_orphan_variants); this build is about the audiences' variants.
    os.remove(os.path.join(work, "src", "book", "three.teach.md"))
    lone, lone_said = build("  solo: {format: html}\n")
    lone_pages = [f for f in listed("solo") if f.endswith(".html")]
    named, named_said = build("  instructors: {format: html}\n")
    write("src/book/one.mentors.md", "# One\n\nOne for mentors.\n")
    twice, twice_said = build("  guide: {format: html, edition: guides}\n"
                              "  watch: {format: html, edition: watch}\n",
                              "    guides: {audience: [instructors, mentors]}\n"
                              "    watch: {audience: [learners, mentors]}\n")
    ranked = {t: [text(t, stem) for stem in ("one", "two")] for t in ("guide", "watch")}
    os.remove(os.path.join(work, "src", "book", "one.mentors.md"))
    write("src/book/four.instructors.md", "# Four\n\nFour for instructors.\n")
    alone, alone_said = build("  site: {format: html}\n")
    return [
        ("each edition takes the variant for its readers, a target its own before it",
         lambda: done.returncode == 0
         and got == {"site": ["everyone", "learners", "everyone"],
                     "teach": ["instructors", "everyone", "teach"],
                     "both": ["instructors", "learners", "instructors"]}
         or fail(repr(got) + said[-1500:])),
        ("an edition for several readers takes the instructors' variant, then the mentors', "
         "then the learners'",
         lambda: twice.returncode == 0
         and ranked == {"guide": ["instructors", "everyone"], "watch": ["mentors", "learners"]}
         or fail(repr(ranked) + twice_said[-1000:])),
        ("a Word variant's pictures its own, and one with no alt text taking the page's for "
         "the same picture, matched by its bytes and not its name",
         lambda: site_pictures == [("pic/media/rId10.png", "A red square", b"\xff\x00\x00")]
         and teach_pictures == [("pic.instructors/media/rId10.png", None, b"\x00\x00\xff"),
                                ("pic.instructors/media/rId13.png", "A red square",
                                 b"\xff\x00\x00")]
         and "pic.instructors/media/rId10.png" in missing
         and "pic.instructors/media/rId13.png" not in missing
         and "\npic/media/rId10.png" not in missing
         or fail(repr((site_pictures, teach_pictures, missing)))),
        ("no variant is a page of its own, one no edition takes either, nor in a Markdown "
         "target's copy",
         lambda: lone.returncode == 0
         and lone_pages == ["one.html", "pic.html", "three.html", "two.html"]
         and not [f for f in listed("copy") if f.count(".") > 1]
         and "One for everyone" in copied
         or fail(repr((lone_pages, listed("copy"))) + lone_said[-1200:])),
        ("a target named for a reader, a stop",
         lambda: named.returncode != 0
         and "A target is named instructors, a reader's name" in named_said
         or fail(named_said[-1000:])),
        ("a variant for an audience that stands in for no page, a stop",
         lambda: alone.returncode != 0
         and "four.instructors.md: a variant for an audience stands in for a page of "
         "the same name, which isn't there" in alone_said
         or fail(alone_said[-1000:])),
    ]


def case_orphan_variants(work):
    """A file named as a target's variant of a page, one.teach.md beside
    one.md, with no target named teach: a stop before anything is
    converted, naming the file and the two ways out, with or without
    contents; a variant of the target once it's declared, and a page of its
    own once contents names it; and no stop for a name no target could
    have (one.Draft.md), or for one beside no page (three.teach.md). Before,
    it was a page whatever contents said, and a chapter of a book whose
    contents was guessed."""

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(targets, contents=""):
        if os.path.isdir(os.path.join(work, "output")):
            shutil.rmtree(os.path.join(work, "output"))
        write("project.yaml", "project:\n  identifier: org.example.orphan\n  title: Orphans\n"
              + contents)
        write("conversion.yaml", "targets:\n" + targets)
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet"], cwd=work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        site = os.path.join(work, "output", "site")
        pages = sorted(f for f in os.listdir(site) if f.endswith(".html")) \
            if os.path.isdir(site) else []
        return done, done.stdout + done.stderr, pages
    for name, text in (("one", "One"), ("one.teach", "One for teach"), ("two", "Two")):
        write(f"src/book/{name}.md", f"# {name.split('.')[0].title()}\n\n{text}.\n")
    guessed, guessed_said, guessed_pages = build("  site: {format: html}\n")
    listed, listed_said, listed_pages = build("  site: {format: html}\n",
                                              "  contents: [one, two]\n")
    page, page_said, page_pages = build("  site: {format: html}\n",
                                        "  contents: [one, one.teach, two]\n")
    variant, variant_said, variant_pages = build("  site: {format: html}\n"
                                                 "  teach: {format: html}\n")
    teach = os.path.join(work, "output", "teach", "one.html")
    teach = open(teach, encoding="utf-8").read() if os.path.isfile(teach) else ""
    os.remove(os.path.join(work, "src", "book", "one.teach.md"))
    write("src/book/one.Draft.md", "# One\n\nA draft.\n")
    write("src/book/three.teach.md", "# Three\n\nThree.\n")
    other, other_said, other_pages = build("  site: {format: html}\n")
    message = ("one.teach.md is named as target teach's variant of the page one, and no target "
               "here is named teach. Declare the target in conversion.yaml for a variant, or, "
               "for a page of its own, list it in contents (one.teach), or rename it. Nothing "
               "was converted.")
    return [
        ("a variant of a target no one declared stops the run, contents or none",
         lambda: guessed.returncode != 0 and message in guessed_said and guessed_pages == []
         and listed.returncode != 0 and message in listed_said and listed_pages == []
         or fail(guessed_said[-800:] + listed_said[-800:])),
        ("a page of its own once contents names it",
         lambda: page.returncode == 0
         and page_pages == ["one.html", "one.teach.html", "two.html"]
         or fail(repr(page_pages) + page_said[-800:])),
        ("a variant once its target is declared",
         lambda: variant.returncode == 0 and variant_pages == ["one.html", "two.html"]
         and "One for teach." in teach
         or fail(repr(variant_pages) + variant_said[-800:])),
        ("no stop for a name no target could have, or for a file beside no page",
         lambda: other.returncode == 0
         and other_pages == ["one.Draft.html", "one.html", "three.teach.html", "two.html"]
         or fail(repr(other_pages) + other_said[-800:])),
    ]


def case_variant_remediation(work):
    """A variant file's findings its own: its tables' captions keyed by its
    own name first (ch.instructors#table-1, lab.instructors#Table 1.1),
    then its page's, by label or by the page's table with the same cells
    and not by place; what the filter found in it recorded under its name,
    so neither the captions nor the formulas' places of a target's own
    variant reach its page's copy, whichever target comes first; its
    tables in the header pre-pass; and a source target writing each
    variant again beside its page, one no edition takes too, remediated from its own rows, a Word
    variant's picture with no alt text of its own taking the page's for
    the same bytes."""
    import zlib

    def fail(message):
        raise AssertionError(message)

    def write(name, text, binary=False):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb" if binary else "w", **({} if binary else {"encoding": "utf-8"})) as fh:
            fh.write(text)

    def png(path, rgb):
        raw = b"".join(b"\x00" + bytes(rgb) * 8 for _ in range(8))

        def chunk(kind, data):
            return (len(data).to_bytes(4, "big") + kind + data
                    + (zlib.crc32(kind + data) & 0xffffffff).to_bytes(4, "big"))
        with open(path, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", bytes.fromhex("0000000800000008"
                                                                        "0802000000"))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    made = os.path.join(work, "made")
    os.makedirs(made, exist_ok=True)
    png(os.path.join(made, "red.png"), (255, 0, 0))
    png(os.path.join(made, "blue.png"), (0, 0, 255))
    shared = "| Gamma | Delta |\n|-------|-------|\n| 5     | 6     |\n| 7     | 8     |\n"
    own = "| Answer | Points |\n|--------|--------|\n| A      | 2      |\n| B      | 3      |\n"
    # The Word page: the shared table and a red picture (rId10, as Pandoc's
    # Word writer numbers it, measured with 3.14), and a sign before a
    # number (a slope of -1.5, an en dash); its variant: a table of its own
    # first, a blue picture (rId10 too) before the red one (rId13), and a
    # paragraph with a sign of its own before the page's.
    for name, text in (
            ("ch", f"# Ch\n\nShared:\n\n{shared}\n![](red.png)\n\nIntro.\n\n"
                   "A slope of \u20131.5 here.\n"),
            ("ch.instructors", f"# Ch\n\nOwn:\n\n{own}\nShared:\n\n{shared}\n![](blue.png)\n\n"
                               "![](red.png)\n\nA loss of \u2013$922.0 noted.\n\nIntro.\n\n"
                               "A slope of \u20131.5 here.\n")):
        write(f"made/{name}.md", text)
        subprocess.run(["pandoc", f"{name}.md", "-o",
                        os.path.join(work, "src", "book", f"{name}.docx")], cwd=made, check=True)
    # An HTML page and its variant, each with a table labeled Table 1.1.
    labeled = ("<table><caption>Table 1.1</caption><tr><th>Gamma</th><th>Delta</th></tr>"
               "<tr><td>5</td><td>6</td></tr><tr><td>7</td><td>8</td></tr></table>")
    for name, words in (("lab", "Everyone"), ("lab.instructors", "Instructors"),
                        ("lab.mentors", "Mentors")):
        write(f"src/book/{name}.html", f'<html lang="en"><head><title>Lab</title></head><body>'
              f"<h1>Lab</h1><p>{words}.</p>{labeled}</body></html>\n")
    # A Markdown page and a target's own variant, whose table has a label
    # where the page's has none.
    write("src/book/md.md", f"# Md\n\n{shared}")
    write("src/book/md.teach.md", f"# Md\n\nTable: Table 2.1\n\n{shared}")
    write("sidecars/book/table-captions.csv",
          "Key,Description\nch#table-1,Gamma and delta\nTable 1.1,For everyone\n"
          "lab.instructors#Table 1.1,For instructors\nlab.mentors#Table 1.1,For mentors\nmd#table-1,The page's own\n"
          "Table 2.1,The variant's label\n")
    write("sidecars/book/image-alt.csv", "Image,Alt\nch/media/rId10.png,A red square\n")
    write("project.yaml", "project:\n  identifier: org.example.vrem\n  title: Variants\n"
          "  editions:\n    instructors: {audience: instructors}\n"
          "  contents: [ch, lab, md]\n")
    write("conversion.yaml", "targets:\n  teach: {format: html, edition: instructors}\n"
          "  site: {format: html}\n  copy: {format: source}\n")
    done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                           "--quick", "--quiet"], cwd=work, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    said = done.stdout + done.stderr
    out = os.path.join(work, "output")

    def read(*parts, encoding="utf-8"):
        path = os.path.join(out, *parts)
        return open(path, encoding=encoding).read() if os.path.isfile(path) else ""

    def captions(page):
        return [re.sub(r"<[^>]+>", "", c).strip()
                for c in re.findall(r"<caption>(.*?)</caption>", page, re.S)]

    def word(name):
        """A Word copy as Pandoc reads it back: its captions, its pictures'
        alt text by their order, and its text's signs."""
        path = os.path.join(out, "copy", name)
        if not os.path.isfile(path):
            return None
        html = subprocess.run(["pandoc", path, "-t", "html"], capture_output=True,
                              text=True).stdout
        alts = [re.search(r'\balt="([^"]*)"', tag) for tag in re.findall(r"<img\b[^>]*>", html)]
        return (captions(html), [a.group(1) if a else None for a in alts],
                sorted(set(re.findall("[\u2013\u2212]", html))))
    missing = read("reports", "book", "table-captions-missing.csv", encoding="utf-8-sig")
    new_rows = read("reports", "book", "table-headers-new.csv", encoding="utf-8-sig")
    copies = sorted(os.listdir(os.path.join(out, "copy"))) \
        if os.path.isdir(os.path.join(out, "copy")) else []
    page_copy, variant_copy = word("ch.docx"), word("ch.instructors.docx")
    return [
        ("a variant's own table reported by its own key, its page's table by the page's",
         lambda: done.returncode == 0
         and "ch.instructors#table-1,," in missing and "ch#table" not in missing
         and captions(read("teach", "ch.html")) == ["Gamma and delta"]
         and captions(read("site", "ch.html")) == ["Gamma and delta"]
         or fail(repr((missing, captions(read("teach", "ch.html")))) + said[-1500:])),
        ("a variant's own row for a label before the page's, the label's for the page",
         lambda: captions(read("teach", "lab.html")) == ["Table 1.1 For instructors"]
         and captions(read("site", "lab.html")) == ["Table 1.1 For everyone"]
         or fail(repr((read("teach", "lab.html")[-400:], read("site", "lab.html")[-400:])))),
        ("a variant's tables in the header pre-pass, under its own file",
         lambda: "ch.instructors.docx,,Answer | Points" in new_rows
         and new_rows.count("Gamma | Delta") == 1
         or fail(new_rows)),
        ("a source target writes each variant beside its page, a target's own too",
         lambda: copies == ["ch.docx", "ch.instructors.docx", "lab.html",
                            "lab.instructors.html", "lab.mentors.html", "md.md", "md.teach.md"]
         or fail(repr(copies) + said[-1000:])),
        ("each Word copy its own captions, pictures, and signs, the variant's red picture "
         "taking the page's alt text for the same bytes",
         lambda: page_copy == (["Gamma and delta"], ["A red square"], ["\u2212"])
         and variant_copy is not None and variant_copy[0] == ["Gamma and delta"]
         and variant_copy[1][1] == "A red square" and variant_copy[1][0] != "A red square"
         and variant_copy[2] == ["\u2212"]
         or fail(repr((page_copy, variant_copy)))),
        ("each HTML copy its own captions, a variant no edition here takes too",
         lambda: captions(read("copy", "lab.html")) == ["Table 1.1 For everyone"]
         and captions(read("copy", "lab.instructors.html")) == ["Table 1.1 For instructors"]
         and captions(read("copy", "lab.mentors.html")) == ["Table 1.1 For mentors"]
         or fail(read("copy", "lab.instructors.html"))),
        ("a target's own variant, filtered first, leaves its page's copy its own caption",
         lambda: "Table: The page's own" in read("copy", "md.md")
         and "The variant's label" in read("copy", "md.teach.md")
         and "The page's own" not in read("copy", "md.teach.md")
         or fail(read("copy", "md.md") + "\n----\n" + read("copy", "md.teach.md"))),
    ]


def case_identified_cartridge(work):
    """The book's subtitle, DOI, address, series, rights, and keywords in
    the cartridge's manifest: the title with the subtitle after a colon,
    the DOI and the address identifiers in their catalogs, the series what
    it's part of, the rights of a Creative Commons license, the project's
    keywords and version; a package's own keywords and version taken
    where the project has none, with a warning to move them, and its
    version passed over for the project's with a warning; and the
    manifest valid against Common Cartridge 1.1."""
    import importlib.util
    import xml.etree.ElementTree as ET

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    ns = {"l": "http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest"}
    manifest = os.path.join(work, "output", "packages", "cartridge", "imsmanifest.xml")

    def build(project):
        write("project.yaml", "project:\n  identifier: org.example.ids\n  title: Ids\n"
              + project + "  contents:\n    - one\n")
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet"], cwd=work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        if not os.path.isfile(manifest):
            return done, None
        return done, ET.parse(manifest).getroot()
    write("conversion.yaml", "targets:\n  html:\n    format: html\n")
    write("packaging.yaml", "targets:\n  cartridge:\n    format: common-cartridge\n"
          "    keywords: [old, words]\n    version: '0.9'\n")
    write("src/book/one.md", "# One\n\nText.\n")
    done, root = build("  subtitle: An Open Textbook\n  doi: doi:10.5281/zenodo.1234567\n"
                       "  url: https://example.edu/ids/\n"
                       "  series: {name: Shepherd Open Textbooks, position: '3'}\n"
                       "  keywords: [economics]\n  copyright: © 2026 Robert Szarka\n"
                       "  version: '1.2'\n"
                       "  license: CC-BY-4.0\n  coverage: {place: United States, time: 1865 to 1900}\n"
                       "  education:\n    level: Undergraduate, lower division\n"
                       "    context: higher education\n    subjects:\n"
                       "      - {name: 'Economics, General', id: '45.0601', scheme: CIP 2020}\n"
                       "      - {name: Economics, id: '1.1', scheme: Own & Co}\n"
                       "      - Trade\n    objectives: [Explain how prices <coordinate> a market]\n"
                       "    prerequisites: [High school algebra]\n")
    general = root.find(".//l:general", ns) if root is not None else None
    rights = root.find(".//l:rights", ns) if root is not None else None
    educational = root.find(".//l:educational", ns) if root is not None else None

    def classified():
        """Each classification as (purpose, [(id, entry)], description)."""
        found = []
        for c in root.findall(".//l:classification", ns) if root is not None else []:
            found.append((c.findtext("l:purpose/l:value", "", ns),
                          [(t.findtext("l:id", "", ns), t.findtext("l:entry/l:string", "", ns))
                           for t in c.findall("l:taxonPath/l:taxon", ns)],
                          c.findtext("l:description/l:string", "", ns)))
        return found
    ids = [(i.findtext("l:catalog", "", ns), i.findtext("l:entry", "", ns))
           for i in general.iterfind("l:identifier", ns)] if general is not None else []
    words = [k.findtext("l:string", "", ns) for k in general.iterfind("l:keyword", ns)] \
        if general is not None else []
    relation = root.find(".//l:relation", ns) if root is not None else None
    spec = importlib.util.spec_from_file_location(
        "validator", os.path.join(BIN, "validate-manifest.py"))
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    valid = validator.validate_with_schema(manifest) if root is not None else (False, [])
    fallback, old_root = build("")

    def described(at):
        found = at.find(".//l:general/l:description/l:string", ns) if at is not None else None
        return found.text if found is not None else ""
    old_words = [k.findtext("l:string", "", ns) for k in old_root.iterfind(".//l:keyword", ns)] \
        if old_root is not None else []
    return [
        ("the title with the subtitle after a colon",
         lambda: general is not None and general.findtext("l:title/l:string", "", ns)
         == "Ids: An Open Textbook" or fail(done.stderr[-600:])),
        ("the DOI bare and the address, each an identifier in its catalog",
         lambda: ids == [("DOI", "10.5281/zenodo.1234567"), ("URI", "https://example.edu/ids/")]
         or fail(repr(ids))),
        ("the series what the book is part of, with its position",
         lambda: relation is not None
         and relation.findtext("l:kind/l:value", "", ns) == "ispartof"
         and relation.findtext("l:resource/l:description/l:string", "", ns)
         == "Shepherd Open Textbooks, 3" or fail(repr(relation))),
        ("the rights: no cost, a license with conditions, and the copyright line and license",
         lambda: rights is not None and rights.findtext("l:cost/l:value", "", ns) == "no"
         and rights.findtext("l:copyrightAndOtherRestrictions/l:value", "", ns) == "yes"
         and rights.findtext("l:description/l:string", "", ns)
         == "© 2026 Robert Szarka. Licensed under Creative Commons Attribution 4.0 International "
         "(https://creativecommons.org/licenses/by/4.0/)." or fail(repr(rights))),
        ("the place and the time the book is about, each a coverage",
         lambda: general is not None and [c.findtext("l:string", "", ns) for c in general.findall(
             "l:coverage", ns)] == ["United States", "1865 to 1900"] or fail(repr(general))),
        ("the context its educational category's, with its one resource type",
         lambda: educational is not None
         and educational.findtext("l:learningResourceType/l:value", "", ns)
         == "IMS Common Cartridge"
         and educational.findtext("l:context/l:value", "", ns) == "higher education"
         or fail(repr(educational))),
        ("the subjects disciplines, a classification for each scheme naming it, then the "
         "level, the objectives, and the prerequisites",
         lambda: classified() == [
             ("discipline", [("45.0601", "Economics, General")], "CIP 2020"),
             ("discipline", [("1.1", "Economics")], "Own & Co"),
             ("discipline", [("", "Trade")], ""),
             ("educational level", [("", "Undergraduate, lower division")], ""),
             ("educational objective", [("", "Explain how prices <coordinate> a market")], ""),
             ("prerequisite", [("", "High school algebra")], "")] or fail(repr(classified()))),
        ("the project's keywords, not the package's",
         lambda: words == ["economics"] or fail(repr(words))),
        ("the manifest valid against Common Cartridge 1.1",
         lambda: valid is None or valid[0] or fail(repr(valid))),
        ("a package's own keywords where the project has none, with a warning to move them",
         lambda: old_words == ["old", "words"] and "project.keywords" in fallback.stdout
         + fallback.stderr or fail(repr(old_words) + fallback.stderr[-600:])),
        ("the project's version, the package's passed over with a warning to take it out",
         lambda: described(root).endswith("(version 1.2)")
         and "packaging.yaml's version, 0.9, isn't used" in done.stdout + done.stderr
         or fail(described(root) + done.stderr[-600:])),
        ("a package's own version where the project has none, with a warning to move it",
         lambda: described(old_root).endswith("(version 0.9)")
         and "move it there" in fallback.stdout + fallback.stderr
         or fail(described(old_root) + fallback.stderr[-600:])),
    ]


def case_downloaded_sources(work):
    """The part's files Windows marks as downloaded (name:Zone.Identifier)
    listed in the part's downloaded-sources.csv, its upstream file's among
    them, each with its zone and the address it came from cut to its
    scheme, host, and path, a mark in UTF-16 read, one too big to read
    listed without a zone, and one whose file is gone listed too; no output holding a mark; and the report taken
    away once the marks are gone."""
    import csv
    import zipfile

    def write(name, data):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data.encode("utf-8") if isinstance(data, str) else data)

    def mark(zone, host=None, referrer=None):
        lines = ["[ZoneTransfer]", f"ZoneId={zone}"]
        if referrer:
            lines.append(f"ReferrerUrl={referrer}")
        if host:
            lines.append(f"HostUrl={host}")
        return "\r\n".join(lines) + "\r\n"
    os.makedirs(os.path.join(work, "upstream"))
    with zipfile.ZipFile(os.path.join(work, "upstream", "book.zip"), "w") as z:
        z.writestr("book/one.md", "# One\n\n![A dot.](images/dot.png)\n")
        z.writestr("book/images/dot.png", ONE_PIXEL)
    write("upstream/book.zip:Zone.Identifier",
          mark(3, "https://ana:secret@example.org/files/book.zip?token=abc#top",
               "https://example.org/books/"))
    write("project.yaml", "project:\n  title: A Book\n  parts:\n    book:\n      kind: book\n"
          "      from:\n        file: upstream/book.zip\n        unpacker: archive\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n  md:\n    format: markdown\n")

    def run():
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick"], cwd=work, capture_output=True, text=True)
    first = run()
    sources = os.path.join(work, "src", "book")
    write("src/book/images/dot.png:Zone.Identifier",
          mark(3, "https://cdn.example.org/dot.png").encode("utf-16"))
    write("src/book/one.md:Zone.Identifier", mark(2))
    write("src/book/huge.md:Zone.Identifier", "[ZoneTransfer]\nZoneId=3\n" + "x" * 70000)
    # A mark of a file that's gone.
    write("src/book/=1+1.png:Zone.Identifier", mark(3))
    second = run()
    report = os.path.join(work, "output", "reports", "book", "downloaded-sources.csv")
    rows = []
    if os.path.exists(report):
        with open(report, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
    held = [os.path.relpath(os.path.join(r, n), work) for r, _, names in
            os.walk(os.path.join(work, "output")) for n in names if n.endswith(":Zone.Identifier")]
    text = open(report, encoding="utf-8-sig").read() if os.path.exists(report) else ""
    for name in ("upstream/book.zip:Zone.Identifier", "src/book/images/dot.png:Zone.Identifier",
                 "src/book/=1+1.png:Zone.Identifier",
                 "src/book/one.md:Zone.Identifier", "src/book/huge.md:Zone.Identifier"):
        os.remove(os.path.join(work, name))
    third = run()
    wanted = [["File", "Zone", "Address", "Referrer"],
              ["src/book/=1+1.png", "the internet", "", ""],
              ["src/book/huge.md", "not read", "", ""],
              ["src/book/images/dot.png", "the internet", "https://cdn.example.org/dot.png", ""],
              ["src/book/one.md", "trusted sites", "", ""],
              ["upstream/book.zip", "the internet", "https://example.org/files/book.zip",
               "https://example.org/books/"]]
    return [
        ("a run with only its upstream file marked lists it",
         lambda: first.returncode == 0 and "1 of the part's files carry Windows' mark of a "
         "download, 1 from the internet" in first.stdout + first.stderr),
        ("each marked file listed with its zone and where it came from, the UTF-16 mark read "
         "and one too big to read listed without a zone",
         lambda: second.returncode == 0 and rows == wanted),
        ("no user name, password, query, or fragment of an address kept",
         lambda: bool(text) and not any(s in text for s in ("ana", "secret", "token", "#top"))),
        ("no output holds a mark", lambda: os.path.isdir(sources) and held == []),
        ("the report taken away once the marks are gone",
         lambda: third.returncode == 0 and not os.path.exists(report)
         and "mark of a download" not in third.stdout + third.stderr),
    ]


def case_strip_work_links(work):
    """A link in output/work/ leading into the project's sources, at the
    first run's report's folder or --strip-sources', or at the part's
    folder below either, has the run take nothing away through it: the
    report isn't made, saying so, and --strip-sources stops, the part's
    sources there after as they were."""
    def project(folder, linked):
        os.makedirs(os.path.join(folder, "src", "book"))
        with open(os.path.join(folder, "src", "book", "one.md"), "w", encoding="utf-8") as fh:
            fh.write("# One\n\nText.\n")
        with open(os.path.join(folder, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.linkedwork\n  title: A Book\n"
                     "  language: en\n  version: '1'\n  license: CC-BY-4.0\n")
        with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        output = os.path.join(folder, "output")
        os.makedirs(os.path.join(output, "work", os.path.dirname(linked)))
        with open(os.path.join(output, ".textbookimprover"), "w", encoding="utf-8") as fh:
            fh.write("x\n")
        depth = linked.count("/") + 2
        os.symlink("/".join([".."] * depth + ["src"] + (["book"] if "/" in linked else [])),
                   os.path.join(output, "work", linked))

    results = []
    for linked, strip in (("source-metadata", False), ("source-metadata/book", False),
                          ("strip-sources", True), ("strip-sources/book", True)):
        folder = os.path.join(work, linked.replace("/", "-"))
        project(folder, linked)
        done = started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--quick",
                        "--no-sandbox"] + (["--strip-sources", "private"] if strip else []),
                       cwd=folder, capture_output=True, text=True)
        results.append((linked, done.returncode,
                        sorted(os.listdir(os.path.join(folder, "src", "book"))),
                        done.stdout + done.stderr))
    return [
        ("a link at the report's or --strip-sources' folder, or at the part's below, takes "
         "nothing away, the sources as they were",
         lambda: all(found == ["one.md"] for _l, _c, found, _s in results)
         and all(code != 0 and "is a link" in said for linked, code, _f, said in results
                 if linked.startswith("strip-sources"))
         and all("is a link" in said for linked, _c, _f, said in results)
         or fail(repr([(linked, code, found, said[-600:])
                       for linked, code, found, said in results]))),
    ]


def case_source_metadata_first_run(work):
    """A never-packed project's first run lists what the strip's default
    level would take out of the part's own files, in its
    source-metadata.csv, and names --strip-sources, the sources left as
    they are; a second run doesn't, nor a first run with a manifest at
    the project's top; in a sandbox, where one is here, the same."""
    import io
    try:
        from PIL import Image
    except ImportError:
        return [("the first run's report", lambda: print("  skip  no Pillow (python3-pil)")
                 or True)]
    exif = Image.Exif()
    exif[0x010F] = "Canon"
    exif[0x8825] = {1: "N", 2: (40.0, 26.0, 46.0)}
    held = io.BytesIO()
    Image.new("RGB", (24, 16), (10, 120, 200)).save(held, "JPEG", exif=exif.tobytes())
    photo = held.getvalue()
    held = io.BytesIO()
    Image.new("RGB", (4, 4), (1, 2, 3)).save(held, "PNG")
    plain = held.getvalue()

    def project(folder):
        os.makedirs(os.path.join(folder, "src", "book"))
        with open(os.path.join(folder, "src", "book", "photo.jpg"), "wb") as fh:
            fh.write(photo)
        with open(os.path.join(folder, "src", "book", "plain.png"), "wb") as fh:
            fh.write(plain)
        with open(os.path.join(folder, "src", "book", "one.md"), "w", encoding="utf-8") as fh:
            fh.write("# One\n\n![A blue field.](photo.jpg)\n\n![A dot.](plain.png)\n")
        with open(os.path.join(folder, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.firstrun\n  title: A Book\n"
                     "  language: en\n  version: '1'\n  license: CC-BY-4.0\n")
        with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n  html:\n    format: html\n")

    def run(folder, sandboxed=False):
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--quick"]
                       + ([] if sandboxed else ["--no-sandbox"]), cwd=folder,
                       capture_output=True, text=True)
    report = os.path.join("output", "reports", "book", "source-metadata.csv")
    project(work)
    first = run(work)
    listed = read(work, report) if exists(work, report) else ""
    left = open(os.path.join(work, "src", "book", "photo.jpg"), "rb").read() == photo
    second = run(work)
    packed = work + "-manifest"
    project(packed)
    wrote = started([sys.executable, "-B", os.path.join(ROOT, "util", "write-manifest.py"), "-d",
                     packed], capture_output=True, text=True)
    with_manifest = run(packed)
    import sandbox
    boxed, boxed_run = work + "-boxed", None
    if sandbox.available()[0] is not None:
        project(boxed)
        boxed_run = run(boxed, sandboxed=True)
    note = "carry metadata that every output is stripped of"
    return [
        ("a never-packed project's first run names --strip-sources, the sources left as they are",
         lambda: first.returncode == 0 and note in first.stderr + first.stdout
         and "--strip-sources" in first.stderr + first.stdout and left
         or fail((first.stdout + first.stderr)[-1500:])),
        ("and lists the photograph and what would go from it, not a picture with none",
         lambda: "photo.jpg" in listed and "plain.png" not in listed
         and "GPS" in listed.upper() or fail(listed)),
        ("a second run says nothing of it",
         lambda: second.returncode == 0 and note not in second.stdout + second.stderr
         or fail((second.stdout + second.stderr)[-800:])),
        ("nor a first run with a manifest at the project's top",
         lambda: wrote.returncode == 0 and with_manifest.returncode == 0
         and note not in with_manifest.stdout + with_manifest.stderr
         or fail((wrote.stderr + with_manifest.stdout + with_manifest.stderr)[-800:])),
        ("in a sandbox, the same",
         lambda: boxed_run is None and print("  skip  no sandbox here") is None
         or boxed_run.returncode == 0 and note in boxed_run.stdout + boxed_run.stderr
         and open(os.path.join(boxed, "src", "book", "photo.jpg"), "rb").read() == photo
         or fail((boxed_run.stdout + boxed_run.stderr)[-1500:])),
    ]


def case_strip_sources(work):
    """--strip-sources: a part's own photograph and Word file stripped of
    their people's metadata in src/<part>/, the photograph's pixels the
    same, project.keep_metadata kept, each original in originals/<part>/
    and each change in its strip-record.csv, a mark of a download moved
    there, the run saying how many and building from the stripped files;
    a second run finding nothing to take out; in a sandbox, where one is
    here, the same; and a part with a from, and a keep_metadata entry the
    strip doesn't know, refused before anything is changed."""
    import csv
    import io
    import zipfile
    try:
        from PIL import Image
    except ImportError:
        return [("--strip-sources", lambda: print("  skip  no Pillow (python3-pil)") or True)]
    sources = os.path.join(work, "src", "book")
    os.makedirs(sources)
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 1, "Canon"
    # The sub-blocks given whole: Pillow 10.2 (Ubuntu 24.04's) writes none
    # filled through get_ifd().
    exif[0x8769] = {0xA431: "SN98765"}
    exif[0x8825] = {1: "N", 2: (40.0, 26.0, 46.0)}
    held = io.BytesIO()
    Image.new("RGB", (24, 16), (10, 120, 200)).save(held, "JPEG", exif=exif.tobytes(), quality=92)
    photo = held.getvalue()
    with open(os.path.join(sources, "photo.jpg"), "wb") as fh:
        fh.write(photo)
    with open(os.path.join(sources, "one.md"), "w", encoding="utf-8") as fh:
        fh.write("# One\n\n![A blue field.](photo.jpg)\n")
    with open(os.path.join(work, "two.md"), "w", encoding="utf-8") as fh:
        fh.write("# Two\n\nText.\n")
    subprocess.run(["pandoc", "two.md", "-o", os.path.join(sources, "two.docx")], cwd=work,
                   check=True)
    os.remove(os.path.join(work, "two.md"))
    with zipfile.ZipFile(os.path.join(sources, "two.docx")) as z:
        parts = {i: z.read(i.filename) for i in z.infolist()}
    with zipfile.ZipFile(os.path.join(sources, "two.docx"), "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in parts.items():
            if info.filename == "docProps/core.xml":
                data = data.replace(b"</cp:coreProperties>",
                                    b"<cp:lastModifiedBy>Ana on ANA-LAPTOP</cp:lastModifiedBy>"
                                    b"</cp:coreProperties>")
            z.writestr(info, data)
    docx = open(os.path.join(sources, "two.docx"), "rb").read()
    with open(os.path.join(sources, "photo.jpg:Zone.Identifier"), "w") as fh:
        fh.write("[ZoneTransfer]\nZoneId=3\nHostUrl=https://example.org/photo.jpg\n")

    def settings(extra=""):
        with open(os.path.join(work, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  title: A Book\n  language: en\n" + extra)
    settings("  keep_metadata: [Unknown]\n")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")

    def run(*more):
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick", *more], cwd=work, capture_output=True, text=True)
    unknown = run("--strip-sources")
    unknown_left = open(os.path.join(sources, "photo.jpg"), "rb").read() == photo \
        and not os.path.exists(os.path.join(work, "originals"))
    settings("  keep_metadata: [gps]\n")
    first = run("--strip-sources")
    said = first.stdout + first.stderr
    now = open(os.path.join(sources, "photo.jpg"), "rb").read()
    built = os.path.join(work, "output", "html", "photo.jpg")
    out = open(built, "rb").read() if os.path.exists(built) else b""
    with zipfile.ZipFile(os.path.join(sources, "two.docx")) as z:
        core = z.read("docProps/core.xml")
    originals = os.path.join(work, "originals", "book")
    record = []
    if os.path.exists(os.path.join(originals, "strip-record.csv")):
        with open(os.path.join(originals, "strip-record.csv"), encoding="utf-8") as fh:
            record = list(csv.DictReader(fh))
    second = run("--strip-sources")
    bad_level = run("--strip-sources=report")
    # A part with a from: its sources are what its upstream file unpacks to.
    upstream = work + "-from"
    os.makedirs(os.path.join(upstream, "upstream"))
    with zipfile.ZipFile(os.path.join(upstream, "upstream", "book.zip"), "w") as z:
        z.writestr("book/one.md", "# One\n\n![A dot.](photo.jpg)\n")
        z.writestr("book/photo.jpg", photo)
    with open(os.path.join(upstream, "project.yaml"), "w") as fh:
        fh.write("project:\n  title: A Book\n  parts:\n    book:\n      kind: book\n"
                 "      from:\n        file: upstream/book.zip\n        unpacker: archive\n")
    with open(os.path.join(upstream, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    run_from = started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick"], cwd=upstream, capture_output=True, text=True)
    from_photo = os.path.join(upstream, "src", "book", "photo.jpg")
    refused = started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                       "--quick", "--strip-sources"], cwd=upstream, capture_output=True, text=True)
    # In a sandbox, where the files are parsed by a program of their own.
    import sandbox
    boxed = work + "-boxed"
    boxed_run = None
    if sandbox.available()[0] is not None:
        os.makedirs(os.path.join(boxed, "src", "book"))
        with open(os.path.join(boxed, "src", "book", "photo.jpg"), "wb") as fh:
            fh.write(photo)
        with open(os.path.join(boxed, "src", "book", "one.md"), "w", encoding="utf-8") as fh:
            fh.write("# One\n\n![A blue field.](photo.jpg)\n")
        with open(os.path.join(boxed, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  title: A Book\n  language: en\n")
        with open(os.path.join(boxed, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        boxed_run = started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--quick",
                             "--strip-sources"], cwd=boxed, capture_output=True, text=True)
    pixels = lambda data: Image.open(io.BytesIO(data)).convert("RGB").tobytes()

    def in_sandbox():
        if boxed_run is None:
            print("  skip  no sandbox here; --strip-sources in one isn't checked")
            return True
        now = open(os.path.join(boxed, "src", "book", "photo.jpg"), "rb").read()
        return boxed_run.returncode == 0 and b"SN98765" not in now \
            and re.search(r"Converting in a sandbox|sandboxed with Landlock",
                          boxed_run.stdout + boxed_run.stderr) \
            and open(os.path.join(boxed, "originals", "book", "photo.jpg"), "rb").read() == photo \
            and not os.path.exists(os.path.join(boxed, "output", "work", "strip-sources", "book"))
    return [
        ("a keep_metadata entry the strip doesn't know refused before anything is changed",
         lambda: unknown.returncode != 0 and "keep_metadata" in unknown.stdout + unknown.stderr
         and unknown_left),
        ("the photograph's serial number and make taken out, its position kept "
         "(keep_metadata: [gps]), its pixels the same",
         lambda: first.returncode == 0 and b"SN98765" not in now and b"Canon" not in now
         and Image.open(io.BytesIO(now)).getexif().get_ifd(0x8825).get(1) == "N"
         and pixels(now) == pixels(photo)),
        ("the Word file's last editor taken out", lambda: b"ANA-LAPTOP" not in core),
        ("each original kept in originals/<part>/",
         lambda: open(os.path.join(originals, "photo.jpg"), "rb").read() == photo
         and open(os.path.join(originals, "two.docx"), "rb").read() == docx),
        ("the mark of a download moved there",
         lambda: not os.path.exists(os.path.join(sources, "photo.jpg:Zone.Identifier"))
         and os.path.exists(os.path.join(originals, "photo.jpg:Zone.Identifier"))
         and not os.path.exists(os.path.join(work, "output", "reports", "book",
                                             "downloaded-sources.csv"))),
        ("each change a row of strip-record.csv",
         lambda: {r["file"] for r in record} == {"photo.jpg", "two.docx",
                                                 "photo.jpg:Zone.Identifier"}),
        ("the run saying how many, and building from the stripped files",
         lambda: "metadata taken out of 2 of the part's files at private" in said
         and "1 mark(s) of a download" in said and out == now),
        ("a second run finding nothing to take out",
         lambda: second.returncode == 0 and "nothing to take out of the part's files at "
         "private" in second.stdout + second.stderr
         and open(os.path.join(sources, "photo.jpg"), "rb").read() == now),
        ("a level other than private or bare refused", lambda: bad_level.returncode != 0),
        ("in a sandbox, the files parsed inside it and put in place outside", in_sandbox),
        ("a part with a from refused, its sources left as they are",
         lambda: run_from.returncode == 0 and refused.returncode != 0
         and "names the upstream file" in refused.stdout + refused.stderr
         and open(from_photo, "rb").read() == photo
         and not os.path.exists(os.path.join(upstream, "originals"))),
    ]


def case_active_content(work):
    """What the part's files can do besides be read, listed in the part's
    active-content.csv (lib/activecontent.py): a linked PDF's script on
    opening, a picture's script, and a Word file's macros among the
    sources, each a row with what was found, a file downloaded from the
    internet named so, a plain page not listed, and the run saying how
    many; --no-active-content stopping the run, its outcome report and
    the build record saying so; --strip-active-content stopping for the
    Word file alone, and without it building, the html target's and the
    EPUB's copies of the picture and the PDF stripped, the link to
    another PDF kept, a WARNING for each kind saying what was done with
    it, each in the outcome report and the record; and the reports taken
    away once the files are plain."""
    import csv
    import zipfile
    import pikepdf
    import yaml
    sys.path.insert(0, os.path.join(os.path.dirname(BIN), "lib"))
    import activecontent
    sources = os.path.join(work, "src", "book")
    os.makedirs(sources)
    handout = pikepdf.new()
    handout.add_blank_page()
    handout.Root.OpenAction = pikepdf.Dictionary({"/S": pikepdf.Name("/JavaScript"),
                                                  "/JS": pikepdf.String("app.alert(1)")})
    handout.pages[0].Annots = handout.make_indirect(pikepdf.Array([pikepdf.Dictionary(
        Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=[0, 0, 10, 10],
        A=pikepdf.Dictionary(S=pikepdf.Name.GoToR, F=pikepdf.String("other.pdf"),
                             D=[0, pikepdf.Name.Fit]))]))
    handout.save(os.path.join(sources, "handout.pdf"))
    with open(os.path.join(sources, "drawing.svg"), "w", encoding="utf-8") as fh:
        fh.write('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
                 '<script>alert(1)</script><rect width="10" height="10"/></svg>')
    with zipfile.ZipFile(os.path.join(sources, "extra.docm"), "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/vbaProject.bin", "x")
        z.writestr("word/document.xml", "<w:document/>")
    with open(os.path.join(sources, "handout.pdf:Zone.Identifier"), "w") as fh:
        fh.write("[ZoneTransfer]\nZoneId=3\nHostUrl=https://example.org/handout.pdf?k=1\n")
    with open(os.path.join(sources, "one.md"), "w", encoding="utf-8") as fh:
        fh.write("# One\n\n![A square.](drawing.svg)\n\nThe [handout](handout.pdf).\n")
    with open(os.path.join(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: A Book\n  language: en\n")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n")

    def run(*options):
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick", *options], cwd=work, capture_output=True, text=True)
    outcome = os.path.join(work, "output", "reports", "book", "active-content-outcome.csv")

    def outcome_rows():
        if not os.path.exists(outcome):
            return []
        with open(outcome, encoding="utf-8-sig", newline="") as fh:
            return list(csv.reader(fh))

    def recorded():
        path = os.path.join(work, "output", "ti-build.yaml")
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8") as fh:
            return (yaml.safe_load(fh) or {}).get("active content") or []
    refused = run("--no-active-content")
    refused_outcome, refused_record = outcome_rows(), recorded()
    unstripped = run("--strip-active-content")
    first = run()
    report = os.path.join(work, "output", "reports", "book", "active-content.csv")
    rows = []
    if os.path.exists(report):
        with open(report, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
    # The Word file, which the run can't strip, put by.
    os.rename(os.path.join(sources, "extra.docm"), os.path.join(work, "extra.docm"))
    stripped = run("--strip-active-content")
    stripped_said = stripped.stdout + stripped.stderr
    stripped_outcome, stripped_record = outcome_rows(), recorded()
    copies = {name: activecontent.check(os.path.join(work, "output", "html", name))
              for name in ("drawing.svg", "handout.pdf")
              if os.path.exists(os.path.join(work, "output", "html", name))}
    link = None
    if os.path.exists(os.path.join(work, "output", "html", "handout.pdf")):
        with pikepdf.open(os.path.join(work, "output", "html", "handout.pdf")) as done:
            link = [str(a.A.get("/S")) + " " + str(a.A.get("/URI", ""))
                    for a in done.pages[0].get("/Annots", [])]
    epub_svgs = []
    epub = os.path.join(work, "output", "epub")
    for name in sorted(os.listdir(epub)) if os.path.isdir(epub) else []:
        if name.endswith(".epub"):
            with zipfile.ZipFile(os.path.join(epub, name)) as z:
                epub_svgs += [z.read(n).decode("utf-8") for n in z.namelist()
                              if n.endswith(".svg")]
    os.rename(os.path.join(work, "extra.docm"), os.path.join(sources, "extra.docm"))
    # The files made plain.
    plain = pikepdf.new()
    plain.add_blank_page()
    plain.save(os.path.join(sources, "handout.pdf"))
    with open(os.path.join(sources, "drawing.svg"), "w", encoding="utf-8") as fh:
        fh.write('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
                 '<rect width="10" height="10"/></svg>')
    os.remove(os.path.join(sources, "extra.docm"))
    second = run()
    internet = "the internet, https://example.org/handout.pdf"
    return [
        ("each file's active parts a row of the report, a download from the internet named so",
         lambda: first.returncode == 0 and rows == [
             ["File", "Inside", "What", "Count", "Example", "Downloaded"],
             ["src/book/drawing.svg", "", "scripts", "1", "written inline", ""],
             ["src/book/extra.docm", "", "macros", "1", "word/vbaProject.bin", ""],
             ["src/book/handout.pdf", "", "an action on opening", "1", "/JavaScript", internet],
             ["src/book/handout.pdf", "", "JavaScript actions", "1", "", internet]]
         or fail(repr(rows))),
        ("the run saying how many, and that the check isn't a virus scan",
         lambda: "3 of the part's files hold what a document can do besides be read" in
         first.stdout + first.stderr and "1 of them downloaded from the internet" in
         first.stdout + first.stderr and "isn't a virus scan" in first.stdout + first.stderr),
        ("--no-active-content stops a run where the report lists a file, naming each, "
         "before anything is converted",
         lambda: refused.returncode != 0 and "--no-active-content: 3 of the part's files"
         in refused.stderr and "src/book/drawing.svg" in refused.stderr
         and "Nothing was converted." in refused.stderr),
        ("its outcome report and the build record say the run stopped, and for what",
         lambda: ["src/book/drawing.svg", "scripts", "1", "written inline", "stopped the run"]
         in refused_outcome and refused_outcome[0] == ["Where", "What", "Count", "Example",
                                                        "Outcome"]
         and len(refused_record) == 1 and refused_record[0]["option"] == "--no-active-content"
         and refused_record[0]["stopped the run"] == "yes" and not refused_record[0]["changed"]
         or fail(repr((refused_outcome, refused_record)))),
        ("--strip-active-content stops where it's a file the run copies as it is, an Office "
         "file no page is read from, and not for the picture and the PDF",
         lambda: unstripped.returncode != 0 and "--strip-active-content: 1 of the part's "
         "files" in unstripped.stderr and "extra.docm" in unstripped.stderr
         and "drawing.svg" not in unstripped.stderr.split("--strip-active-content: 1")[-1]
         and "can't take it out of them" in unstripped.stderr or fail(unstripped.stderr[-800:])),
        ("and without it builds, the html target's and the EPUB's copies of the picture and "
         "the PDF holding nothing that runs, the link to another PDF kept as a link",
         lambda: stripped.returncode == 0 and copies == {"drawing.svg": [], "handout.pdf": []}
         and link == ["/URI other.pdf"] and epub_svgs
         and not any("<script" in svg for svg in epub_svgs)
         and all("<rect" in svg for svg in epub_svgs)
         or fail(repr((copies, link, epub_svgs, stripped.stderr[-800:])))),
        ("a WARNING for each kind taken out, saying what was done with it",
         lambda: "WARNING: --strip-active-content: scripts (1) in html's drawing.svg: taken out "
         "with all they held." in stripped_said
         and "WARNING: --strip-active-content: an action on opening (1) in html's "
         "handout.pdf" in stripped_said
         and "the PDF opens at its first page" in stripped_said
         and "kept as a link to the file's address" in stripped_said
         or fail(stripped_said[-1500:])),
        ("each in the outcome report, and the record saying what changed",
         lambda: ["html: drawing.svg", "scripts", "1", "written inline",
                  "taken out with all they held"] in stripped_outcome
         and any(r[0] == "epub: " + r[0].split(": ", 1)[-1] and r[1] == "scripts"
                 and r[0].endswith(".svg") for r in stripped_outcome if r[0].startswith("epub"))
         and len(stripped_record) == 1
         and stripped_record[0]["option"] == "--strip-active-content"
         and stripped_record[0]["stopped the run"] == "no"
         and any(c["where"] == "html: handout.pdf" and c["what"] == "an action on opening"
                 for c in stripped_record[0]["changed"])
         or fail(repr((stripped_outcome, stripped_record)))),
        ("the reports taken away once the files are plain",
         lambda: second.returncode == 0 and not os.path.exists(report)
         and not os.path.exists(outcome)
         and "besides be read" not in second.stdout + second.stderr),
    ]


def case_active_content_pages(work):
    """--no-active-content and --strip-active-content on what a book's
    pages hold (lib/activecontent.py's page_rows and strip_page): a
    Markdown page's raw script and event handler, a fenced division's
    handler, a javascript: link, an HTML page's handler and script
    address, the footer's script, the book's html.template's script, and
    a stylesheet that would end the page's <style>. Refused, the run
    names them and builds nothing; stripped, none reaches the html
    target's pages or the EPUB's chapters, the text around each kept, a
    picture's data: address kept, and the run says what went; and a
    build without the option is built again with it."""
    import zipfile
    sources = os.path.join(work, "src", "book")
    os.makedirs(sources)
    os.makedirs(os.path.join(work, "templates"))
    with open(os.path.join(sources, "one.md"), "w", encoding="utf-8") as fh:
        fh.write("# One\n\nBefore.\n\n<script>alert(1)</script>\n\n"
                 '<div onclick="alert(2)">Kept words.</div>\n\n'
                 '::: {.note onmouseover="alert(3)"}\nA note.\n:::\n\n'
                 "A [link](javascript:alert(4)) and a ![dot](data:image/png;base64,"
                 "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2O"
                 "UAAAAABJRU5ErkJggg==).\n")
    with open(os.path.join(sources, "two.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Two</title></head><body>'
                 '<h1>Two</h1><div onclick="alert(5)"><p>Its words.</p></div>'
                 '<p><a href="jav&#x61;script:alert(6)">There</a>.</p></body></html>')
    with open(os.path.join(work, "templates", "page.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html>\n<html lang="$lang$"><head><meta charset="utf-8">'
                 "<title>$pagetitle$</title>$for(header-includes)$$header-includes$$endfor$"
                 "<script>alert(7)</script></head><body>$body$</body></html>\n")
    with open(os.path.join(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.active\n  title: A Book\n"
                 "  language: en\n  license: CC-BY-4.0\n")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("defaults:\n  footer: 'Ours <script>alert(8)</script>'\n"
                 "targets:\n  html:\n    format: html\n    html:\n"
                 "      template: templates/page.html\n  epub:\n    format: epub3\n")

    def run(*options):
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick", *options], cwd=work, capture_output=True, text=True)

    def written():
        found = []
        folder = os.path.join(work, "output", "html")
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if name.endswith(".html"):
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    found.append(fh.read())
        epub = os.path.join(work, "output", "epub", "org.example.active.epub")
        if os.path.exists(epub):
            with zipfile.ZipFile(epub) as z:
                found += [z.read(n).decode("utf-8") for n in z.namelist()
                          if n.endswith(".xhtml")]
        return "\n".join(found)
    plain = run()
    plain_text = written()
    refused = run("--no-active-content")
    # The HTML page, which the active-content report lists, put by: the
    # Markdown page's own markup is what stops the run then.
    os.rename(os.path.join(sources, "two.html"), os.path.join(work, "two.html"))
    footer_refused = run("--no-active-content")
    with open(os.path.join(work, "conversion.yaml"), encoding="utf-8") as fh:
        settings = fh.read()
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n")
    page_refused = run("--no-active-content")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write(settings)
    os.rename(os.path.join(work, "two.html"), os.path.join(sources, "two.html"))
    stripped = run("--strip-active-content")
    said = stripped.stdout + stripped.stderr
    text = written()
    outcome = []
    path = os.path.join(work, "output", "reports", "book", "active-content-outcome.csv")
    if os.path.exists(path):
        import csv
        with open(path, encoding="utf-8-sig", newline="") as fh:
            outcome = list(csv.reader(fh))
    with open(os.path.join(work, "templates", "page.css"), "w", encoding="utf-8") as fh:
        fh.write("p { color: black; } </style><script>alert(9)</script>\n")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("defaults:\n  footer: 'Ours <script>alert(8)</script>'\n"
                 "targets:\n  html:\n    format: html\n    html:\n"
                 "      template: templates/page.html\n      css: templates/page.css\n"
                 "  epub:\n    format: epub3\n")
    styled = run("--strip-active-content")
    active = re.compile(r"(?i)<script|\son\w+\s*=|javascript:|alert\(")
    return [
        ("without either, what the pages hold is written as it was",
         lambda: plain.returncode == 0 and "alert(2)" in plain_text and "alert(1)" in plain_text
         or fail(plain.stderr[-600:])),
        ("--no-active-content stops for an HTML page the report lists",
         lambda: refused.returncode != 0 and "src/book/two.html" in refused.stderr
         and "Nothing was converted." in refused.stderr or fail(refused.stderr[-800:])),
        ("and for the footer's script",
         lambda: footer_refused.returncode != 0 and "--no-active-content: the header or "
         "footer setting holds what can run in a reader's browser (scripts, 1)"
         in footer_refused.stderr or fail(footer_refused.stderr[-800:])),
        ("and for what a Markdown page's markup holds, naming it and the page, and builds "
         "nothing",
         lambda: page_refused.returncode != 0 and "--no-active-content: 1 page(s) hold"
         in page_refused.stderr and "scripts (1)" in page_refused.stderr
         and "event handlers (2)" in page_refused.stderr
         and "links to a script's address (1)" in page_refused.stderr
         and "in one." in page_refused.stderr
         and "Nothing was built." in page_refused.stderr
         and "Traceback" not in page_refused.stderr or fail(page_refused.stderr[-800:])),
        ("--strip-active-content builds again, said so, with nothing that runs in the html "
         "target's pages or the EPUB's chapters",
         lambda: stripped.returncode == 0 and "built, since" in stripped.stdout + stripped.stderr
         and "--strip-active-content: taken out of" in stripped.stdout + stripped.stderr
         and text and not active.search(text) or fail(stripped.stderr[-800:] + str(
             active.findall(text)))),
        ("a WARNING for each kind taken out, naming the pages and saying what was done",
         lambda: "WARNING: --strip-active-content: event handlers (3) in the page(s) one, two: "
         "taken off the element, which is kept" in said
         and "WARNING: --strip-active-content: links to a script's address (2) in the page(s) "
         "one, two: the link taken out, its words kept as text." in said
         and "WARNING: --strip-active-content: scripts (1) in html.template for target html: "
         "taken out with all they held." in said
         and "WARNING: --strip-active-content: scripts (1) in the header or footer setting"
         in said or fail(said[-2500:])),
        ("each in the outcome report, by its page or file",
         lambda: ["page one", "scripts", "1", "written inline", "taken out with all they held"]
         in outcome and any(r[:2] == ["page two", "links to a script's address"]
                            for r in outcome)
         and any(r[:2] == ["html.template for target html", "scripts"] for r in outcome)
         or fail(repr(outcome))),
        ("the words around each are kept, and a picture's data: address",
         lambda: all(w in text for w in ("Before.", "Kept words.", "A note.", "Its words.",
                                         "There", "link", "Ours"))
         and "data:image/png" in text or fail(text[:1500])),
        ("a stylesheet that would end the page's <style> stops the run",
         lambda: styled.returncode != 0 and "html.css for target html holds </style"
         in styled.stderr or fail(styled.stderr[-600:])),
    ]


def case_active_content_built(work):
    """--no-active-content and --strip-active-content on what the run
    builds (lib/activecontent.py's check_folder and strip_folder): a
    page's raw LaTeX link to a run: address and its link to a file:
    address, which LaTeX writes as a launch action and a link to another
    file, stopping the first once the PDF is built, naming them, its
    outcome report and the build record saying so, the PDF not put in
    place; a formula's MathML and a link to a handout beside the book
    stopping nothing; and the second, the formula's MathML left in the
    PDF unwarned of, and every file LaTeX attached through /AF, the link to the handout kept as its address and
    said so, and the SVG in the Word file taken out of, warned of and in
    the report."""
    import csv
    import zipfile
    import pikepdf
    import yaml
    if shutil.which("lualatex") is None:
        print("  skip  lualatex not installed; the run's own PDF under the active-content "
              "options isn't checked")
        return []
    sources = os.path.join(work, "src", "book")
    os.makedirs(sources)
    handout = pikepdf.new()
    handout.add_blank_page()
    handout.save(os.path.join(sources, "handout.pdf"))
    page = os.path.join(sources, "one.md")
    words = "# One\n\nA formula $E = mc^2$ and the [handout](handout.pdf).\n"
    with open(page, "w", encoding="utf-8") as fh:
        fh.write(words + "\nA [file](file:///etc/passwd).\n\n```{=latex}\n"
                 "\\href{run:/bin/true}{Run}\n```\n")
    with open(os.path.join(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: A Book\n  language: en\n")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  pdf:\n    format: pdf\n  docx:\n    format: docx\n")

    def run(*options):
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick", *options], cwd=work, capture_output=True, text=True)
    outcome = os.path.join(work, "output", "reports", "book", "active-content-outcome.csv")

    def outcome_rows():
        if not os.path.exists(outcome):
            return []
        with open(outcome, encoding="utf-8-sig", newline="") as fh:
            return list(csv.reader(fh))

    def recorded():
        path = os.path.join(work, "output", "ti-build.yaml")
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8") as fh:
            return (yaml.safe_load(fh) or {}).get("active content") or []

    def attached(path):
        # Every file an object's /AF names, as LaTeX's tagging attaches
        # a formula's MathML and TeX source and its style files.
        if not path:
            return []
        with pikepdf.open(path) as done:
            return sorted(str(spec.get("/UF", "")) for obj in done.objects
                          if isinstance(obj, pikepdf.Dictionary) and "/AF" in obj
                          for spec in obj.AF)

    def built(folder, suffix):
        folder = os.path.join(work, "output", folder)
        names = sorted(n for n in os.listdir(folder) if n.endswith(suffix)) \
            if os.path.isdir(folder) else []
        return os.path.join(folder, names[0]) if names else None
    refused = run("--no-active-content")
    refused_outcome, refused_record = outcome_rows(), recorded()
    refused_pdf = built("pdf", ".pdf")
    with open(page, "w", encoding="utf-8") as fh:
        fh.write(words)
    plain = run("--no-active-content")
    plain_outcome = outcome_rows()
    plain_attached = attached(built("pdf", ".pdf"))
    with open(os.path.join(sources, "drawing.svg"), "w", encoding="utf-8") as fh:
        fh.write('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
                 '<script>alert(1)</script><rect width="10" height="10"/></svg>')
    with open(page, "w", encoding="utf-8") as fh:
        fh.write(words + "\n![A square.](drawing.svg)\n")
    stripped = run("--strip-active-content")
    said = stripped.stdout + stripped.stderr
    stripped_outcome = outcome_rows()
    formulas, links = [], []
    if built("pdf", ".pdf"):
        with pikepdf.open(built("pdf", ".pdf")) as done:
            names = done.Root.get("/Names", {})
            if "/EmbeddedFiles" in names:
                formulas = [str(spec.get("/UF", ""))
                            for spec in list(names.EmbeddedFiles.Names)[1::2]]
            links = [str(a.A.get("/S")) + " " + str(a.A.get("/URI", ""))
                     for p in done.pages for a in p.get("/Annots", [])
                     if "/A" in a and str(a.A.get("/S")) != "/GoTo"]
    stripped_attached = attached(built("pdf", ".pdf"))
    svgs = []
    if built("docx", ".docx"):
        with zipfile.ZipFile(built("docx", ".docx")) as z:
            svgs = [z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".svg")]
    return [
        ("--no-active-content stops once the PDF is built, for the launch action and the "
         "link to a file: address, naming the PDF, and doesn't put it in place",
         lambda: refused.returncode != 0 and "--no-active-content: 1 of pdf's files hold"
         in refused.stderr and "Launch actions" in refused.stderr
         and "GoToR actions" in refused.stderr and "pdf wasn't put in place." in refused.stderr
         and refused_pdf is None or fail(refused.stderr[-800:])),
        ("its outcome report and the build record say it stopped the run, and for what",
         lambda: sorted(r[1] for r in refused_outcome[1:]) == ["GoToR actions",
                                                                "Launch actions"]
         and all(r[0].startswith("pdf: ") and r[0].endswith(".pdf") and r[2:] == [
             "1", "", "stopped the run"] for r in refused_outcome[1:])
         and len(refused_record) == 1 and refused_record[0]["stopped the run"] == "yes"
         or fail(repr((refused_outcome, refused_record)))),
        ("a formula's MathML and a link to a handout beside the book stop nothing",
         lambda: plain.returncode == 0 and plain_outcome == []
         or fail(repr(plain_outcome) + plain.stderr[-800:])),
        ("--strip-active-content leaves the formula's MathML in the PDF, unwarned of, and "
         "keeps the link to the handout as its address",
         lambda: stripped.returncode == 0 and formulas and all(
             f.endswith(".xml") for f in formulas) and "attached files" not in said
         and "/URI handout.pdf" in links and [r[1] for r in stripped_outcome
                                              if r[0].startswith("pdf:")]
         == ["links to another PDF, kept as links to its address"]
         or fail(repr((formulas, links, stripped_outcome)) + said[-800:])),
        ("and every file LaTeX attached through /AF, the tagging's style files among them "
         "where it attaches them",
         lambda: "mathml-1.xml" in plain_attached and stripped_attached == plain_attached
         or fail(repr((plain_attached, stripped_attached)))),
        ("and takes the script out of the SVG in the Word file, warned of and in the report",
         lambda: svgs and not any("<script" in svg for svg in svgs)
         and all("<rect" in svg for svg in svgs)
         and "WARNING: --strip-active-content: scripts (1) in docx's" in said
         and any(r[0].startswith("docx: ") and r[0].endswith(".svg") and r[1] == "scripts"
                 for r in stripped_outcome)
         or fail(repr((svgs, stripped_outcome)) + said[-1500:])),
    ]

BROWSER_FORMS = {
    "svg-style": '<svg><style><img src="pic.png" onerror="mark(1)"></style></svg>',
    "math-style": '<math><style><img src="pic.png" onerror="mark(2)"></style></math>',
    "nested": '<math><mi><svg><style><img src="pic.png" onerror="mark(3)"></style></svg>'
              '</mi></math>',
    "annotation": '<math><annotation-xml encoding="text/html"><svg><style>'
                  '<img src="pic.png" onerror="mark(4)"></style></svg></annotation-xml></math>',
    "cdata": '<![CDATA[><img src="pic.png" onerror="mark(5)">]]>',
}
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwAB"
                         "BAEAwS2OUAAAAABJRU5ErkJggg==")


def _live_handlers(folder):
    """The event handlers html5lib, which reads a page as a browser does,
    finds on any element of the pages under folder, as (file, attribute)."""
    import html5lib
    found = []
    for root, _, names in os.walk(folder):
        for name in sorted(names):
            if name.lower().endswith((".html", ".htm", ".shtml")):
                with open(os.path.join(root, name), encoding="utf-8", errors="replace") as fh:
                    tree = html5lib.parse(fh.read(), treebuilder="etree",
                                          namespaceHTMLElements=False)
                found += [(name, k) for e in tree.iter() if isinstance(e.tag, str)
                          for k in e.attrib if str(k).lower().startswith("on")]
    return found


def case_active_content_browser(work):
    """--no-active-content and --strip-active-content on markup a browser
    reads otherwise than Python's HTMLParser: a <style> inside <svg> or
    <math>, which a browser parses as markup, from which an <img> breaks
    out live, and a CDATA section outside them, which a browser ends at
    the first >. Each form in a page's fenced raw block is refused, and
    stripped with nothing a browser would run left in the pages; a
    linked .shtml file holding one is refused, and stops the strip, not
    copied as it is."""
    try:
        import html5lib  # noqa: F401
    except ImportError:
        return [("markup a browser reads otherwise",
                 lambda: print("  skip  no html5lib, which reads a page as a browser does")
                 or True)]
    sources = os.path.join(work, "src", "book")
    os.makedirs(sources)
    with open(os.path.join(sources, "pic.png"), "wb") as fh:
        fh.write(PIXEL)
    page = "# One\n\nBefore.\n\n![A dot](pic.png)\n\n" + "".join(
        f"```{{=html}}\n{form}\n```\n\nAfter {name}.\n\n" for name, form in BROWSER_FORMS.items())
    with open(os.path.join(sources, "one.md"), "w", encoding="utf-8") as fh:
        fh.write(page)
    with open(os.path.join(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.browser\n  title: A Book\n"
                 "  language: en\n  license: CC-BY-4.0\n")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")

    def run(*options):
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick", *options], cwd=work, capture_output=True, text=True)
    plain = run()
    plain_live = _live_handlers(os.path.join(work, "output", "html"))
    refused = run("--no-active-content")
    stripped = run("--strip-active-content")
    stripped_live = _live_handlers(os.path.join(work, "output", "html"))
    with open(os.path.join(work, "output", "html", "one.html"), encoding="utf-8") as fh:
        stripped_page = fh.read()
    # A linked page served as HTML, holding one of the forms.
    with open(os.path.join(sources, "one.md"), "w", encoding="utf-8") as fh:
        fh.write("# One\n\nSee [the notes](notes.shtml).\n")
    with open(os.path.join(sources, "notes.shtml"), "w", encoding="utf-8") as fh:
        fh.write("<!DOCTYPE html><html><body><p>Notes.</p>" + BROWSER_FORMS["math-style"]
                 + "</body></html>")
    linked_refused = run("--no-active-content")
    linked_stripped = run("--strip-active-content")
    copied = os.path.join(work, "output", "html", "files", "notes.shtml")
    return [
        ("built without either option, each form holds a handler a browser would run",
         lambda: plain.returncode == 0 and len(plain_live) >= 4
         or fail(repr(plain_live) + plain.stderr[-800:])),
        ("--no-active-content refuses the page, naming its event handlers and the CDATA form, "
         "and builds nothing",
         lambda: refused.returncode != 0 and "event handlers" in refused.stdout + refused.stderr
         and "CDATA sections outside SVG or MathML" in refused.stdout + refused.stderr
         or fail(refused.stdout[-1500:] + refused.stderr[-1500:])),
        ("--strip-active-content leaves nothing a browser would run in the pages, the page's "
         "words kept",
         lambda: stripped.returncode == 0 and stripped_live == []
         and "After cdata." in stripped_page and "Before." in stripped_page
         or fail(repr(stripped_live) + stripped.stdout[-1000:] + stripped.stderr[-1000:])),
        ("a linked .shtml holding one is refused, and stops the strip, never copied as it is",
         lambda: linked_refused.returncode != 0 and "notes.shtml" in linked_refused.stdout
         + linked_refused.stderr
         and linked_stripped.returncode != 0 and "notes.shtml" in linked_stripped.stdout
         + linked_stripped.stderr
         and not (os.path.isfile(copied) and _live_handlers(os.path.dirname(copied)))
         or fail(linked_refused.stderr[-800:] + linked_stripped.stdout[-800:]
                 + linked_stripped.stderr[-800:])),
    ]


def case_active_content_kinds(work):
    """--no-active-content and --strip-active-content on what reaches a
    target past a page's HTML: raw blocks of Pandoc's slide formats and
    of epub3, which its HTML and EPUB writers write as they are, raw
    Office markup holding a DDE field, which its Word writer does, and
    linked files a server serves as markup under other names (.xht,
    .shtml, .xml, and a gzipped SVG). The first stops for the linked
    files, and for the raw blocks once they're gone; the second builds
    with no script in any target's file and no field in the Word file,
    warning of the raw Office markup, and stops for a web archive, which
    it can't strip."""
    import gzip
    import zipfile
    sources = os.path.join(work, "src", "book")
    os.makedirs(sources)
    script = "<script>console.log('success')</script>"
    page = '<html xmlns="http://www.w3.org/1999/xhtml"><body>' + script + "<p>w</p></body></html>"
    for name, text in (("a.xht", page), ("b.shtml", page),
                       ("c.xml", '<?xml version="1.0"?>' + page)):
        with open(os.path.join(sources, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(os.path.join(sources, "d.svgz"), "wb") as fh:
        fh.write(gzip.compress(('<svg xmlns="http://www.w3.org/2000/svg">' + script
                                + '<rect width="1" height="1"/></svg>').encode(), mtime=0))
    raw = ("```{=slidy}\n" + script + "\n```\n\n```{=s5}\n" + script + "\n```\n\n"
           "A `" + script + "`{=epub3} inline.\n\n```{=openxml}\n<w:p><w:r><w:fldChar "
           'w:fldCharType="begin"/></w:r><w:r><w:instrText> DDEAUTO c:\\\\x.exe </w:instrText>'
           '</w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>\n```\n')
    links = "[a](a.xht), [b](b.shtml), [c](c.xml), and [d](d.svgz).\n"

    def write_page(*parts):
        with open(os.path.join(sources, "one.md"), "w", encoding="utf-8") as fh:
            fh.write("# One\n\nBefore.\n\n" + "\n".join(parts))
    write_page(raw, links)
    with open(os.path.join(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: A Book\n  language: en\n")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n"
                 "  docx:\n    format: docx\n")

    def run(*options):
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick", *options], cwd=work, capture_output=True, text=True)

    def written():
        found = []
        for target in ("html", "epub", "docx"):
            folder = os.path.join(work, "output", target)
            for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
                path = os.path.join(folder, name)
                if name.endswith((".epub", ".docx")):
                    with zipfile.ZipFile(path) as z:
                        found += [z.read(n).decode("utf-8", "replace") for n in z.namelist()]
                elif name.endswith(".svgz"):
                    with gzip.open(path) as fh:
                        found.append(fh.read().decode())
                elif os.path.isfile(path):
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        found.append(fh.read())
        return "\n".join(found)
    files_refused = run("--no-active-content")
    stripped = run("--strip-active-content")
    said = stripped.stdout + stripped.stderr
    text = written()
    copied = sorted(n for n in os.listdir(os.path.join(work, "output", "html"))
                    if n[0] in "abcd") if os.path.isdir(os.path.join(work, "output", "html")) \
        else []
    with open(os.path.join(sources, "e.mht"), "w", encoding="utf-8") as fh:
        fh.write("MIME-Version: 1.0\nContent-Type: multipart/related; boundary=x\n\n" + page)
    write_page(links, "And [e](e.mht).\n")
    archive_stopped = run("--strip-active-content")
    for name in ("a.xht", "b.shtml", "c.xml", "d.svgz", "e.mht"):
        os.remove(os.path.join(sources, name))
    write_page(raw)
    raw_refused = run("--no-active-content")
    return [
        ("--no-active-content stops for the linked files a server serves as markup",
         lambda: files_refused.returncode != 0 and "4 of the part's files" in files_refused.stderr
         and all(n in files_refused.stderr for n in ("a.xht", "b.shtml", "c.xml", "d.svgz"))
         or fail(files_refused.stderr[-800:])),
        ("and for the raw slide-show, epub3, and Office blocks once they're gone",
         lambda: raw_refused.returncode != 0 and "1 page(s) hold" in raw_refused.stderr
         and "raw Office markup that fetches or runs (1)" in raw_refused.stderr
         and "scripts (3)" in raw_refused.stderr or fail(raw_refused.stderr[-800:])),
        ("--strip-active-content builds, no script in any target's file, the linked files "
         "copied stripped, and no field in the Word file",
         lambda: stripped.returncode == 0 and "console.log" not in text and "DDEAUTO" not in text
         and "Before." in text and copied == ["a.xht", "b.shtml", "c.xml", "d.svgz"]
         or fail(said[-1500:] + repr(copied))),
        ("warning of the raw Office markup and the linked files",
         lambda: "WARNING: --strip-active-content: raw Office markup that fetches or runs (1) "
         "in the page(s) one: the block taken out whole" in said
         and "scripts (4) in html's a.xht, b.shtml, c.xml, d.svgz" in said
         or fail(said[-2000:])),
        ("and stops for a web archive, which it can't strip",
         lambda: archive_stopped.returncode != 0 and "e.mht" in archive_stopped.stderr
         and "a web archive (MHTML)" in archive_stopped.stderr
         or fail(archive_stopped.stderr[-800:])),
    ]

def case_metadata_strip(work):
    """A photograph's metadata taken out of every output, its source left
    alone (project.strip_metadata): the HTML target's copy, the EPUB's,
    the Word file's, and the PDF's picture without the camera's serial
    number or the position, the orientation kept and the pixels the same;
    the part's metadata-stripped.csv naming each picture and what went,
    and the Word file's own properties; a PDF figure's copy in the HTML
    target without its creator and editor's data, its title kept, and in
    the PDF target's PDF, which keeps its own document information, the
    figure's information and editor's data taken out of the form that
    holds it; and at report every output's picture the source's bytes,
    the report listing what private would take out."""
    def fail(message):
        raise AssertionError(message)
    try:
        from PIL import Image
    except ImportError:
        return [("the strip", lambda: print("  skip  no Pillow (python3-pil)") or True)]
    import io
    import pikepdf

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    picture = Image.new("RGB", (48, 32), (10, 120, 200))
    exif = Image.Exif()
    exif[0x010F], exif[0x0112], exif[0x8298] = "Canon", 1, "CC BY 4.0 Ana"
    # The sub-blocks given whole: Pillow 10.2 (Ubuntu 24.04's) writes none
    # filled through get_ifd().
    exif[0x8769] = {0xA431: "SN98765"}
    exif[0x8825] = {1: "N", 2: (40.0, 26.0, 46.0)}
    held = io.BytesIO()
    picture.save(held, "JPEG", exif=exif.tobytes(), quality=92)
    source = held.getvalue()
    os.makedirs(os.path.join(work, "src", "book"), exist_ok=True)
    with open(os.path.join(work, "src", "book", "photo.jpg"), "wb") as fh:
        fh.write(source)
    figure = pikepdf.new()
    figure.add_blank_page(page_size=(120, 60))
    figure.pages[0].Contents = figure.make_stream(b"0 0 1 rg 10 10 100 40 re f")
    figure.docinfo["/Title"] = "A box"
    figure.docinfo["/Creator"] = "Drawer on ANA-LAPTOP"
    figure.pages[0].obj["/PieceInfo"] = pikepdf.Dictionary(
        {"/Drawer": pikepdf.Dictionary({"/Private": figure.make_stream(b"DRAWERDATA")})})
    figure.save(os.path.join(work, "src", "book", "box.pdf"))
    write("src/book/one.md", "# One\n\n![A blue field.](photo.jpg)\n\n"
          "::: {targets=\"html pdf\"}\n![A blue box.](box.pdf)\n:::\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n"
          "  docx:\n    format: docx\n  pdf:\n    format: pdf\n")

    def build(level):
        write("project.yaml", "project:\n  identifier: org.example.strip\n  title: Strip\n"
              f"  contents: [one]\n  strip_metadata: {level}\n")
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet", "--rebuild"], cwd=work,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        out = os.path.join(work, "output")
        pictures = {}
        html = os.path.join(out, "html", "photo.jpg")
        if os.path.isfile(html):
            with open(html, "rb") as fh:
                pictures["html"] = fh.read()
        for target, name in (("epub", "org.example.strip.epub"), ("docx", "one.docx")):
            path = os.path.join(out, target, name)
            if os.path.isfile(path):
                with zipfile.ZipFile(path) as archive:
                    pictures[target] = next((archive.read(n) for n in archive.namelist()
                                             if n.lower().endswith((".jpg", ".jpeg"))), b"")
        pdf_path = os.path.join(out, "pdf", "org.example.strip.pdf")
        if os.path.isfile(pdf_path):
            with pikepdf.open(pdf_path) as pdf:
                pictures["pdf"] = next((o.read_raw_bytes() for o in pdf.objects
                                        if isinstance(o, pikepdf.Stream)
                                        and o.get("/Subtype") == "/Image"), b"")
        figures = {}
        for target, name in (("html", "box.pdf"), ("pdf", "org.example.strip.pdf")):
            path = os.path.join(out, target, name)
            if os.path.isfile(path):
                with pikepdf.open(path) as pdf:
                    forms = [o for o in pdf.objects if isinstance(o, pikepdf.Stream)
                             and o.get("/Subtype") == "/Form"]
                    figures[target] = {
                        "info": {str(k): str(v) for k, v in pdf.docinfo.items()},
                        "page": sorted(str(k) for k in pdf.pages[0].obj.keys()),
                        "forms": [sorted(str(k) for k in o.keys()) for o in forms]}
        pictures["figures"] = figures
        report = os.path.join(out, "reports", "book", "metadata-stripped.csv")
        rows = []
        if os.path.isfile(report):
            with open(report, encoding="utf-8-sig") as fh:
                rows = list(csv.reader(fh))[1:]
        return done, pictures, rows
    def pictures_of(found):
        return [row for row in found if "EXIF" in row[4]]
    figures = {}
    done, pictures, rows = build("private")
    figures = pictures.pop("figures", {})
    _, reported, report_rows = build("report")
    with open(os.path.join(work, "src", "book", "photo.jpg"), "rb") as fh:
        untouched = fh.read() == source

    def same_pixels(data):
        return Image.open(io.BytesIO(data)).tobytes() == Image.open(io.BytesIO(source)).tobytes()
    return [
        ("the run succeeds", lambda: done.returncode == 0 or fail(done.stderr[-1500:])),
        ("the HTML's, the EPUB's, the Word file's, and the PDF's picture without the serial "
         "number or the position, the copyright kept",
         lambda: sorted(pictures) == ["docx", "epub", "html", "pdf"]
         and all(b"SN98765" not in data and b"Canon" not in data for data in pictures.values())
         and b"CC BY 4.0 Ana" in pictures["html"] or fail(repr(sorted(pictures)))),
        ("the HTML's picture drawn the same as the source",
         lambda: same_pixels(pictures["html"]) or fail("pixels differ")),
        ("the report naming each target's picture and what went, and the Word file's own "
         "properties",
         lambda: sorted(row[0] for row in pictures_of(rows)) == ["docx", "epub", "html", "pdf"]
         and all("GPS position" in row[4] and "EXIF SerialNumber" in row[4]
                 for row in pictures_of(rows))
         and any(row[0] == "docx" and row[2] == "docProps/app.xml" and "Office Template" in row[4]
                 for row in rows)
         and not any(row[0] == "docx" and "Office modified" in row[4] for row in rows)
         and all(row[3] == "private" for row in rows) or fail(repr(rows))),
        ("a PDF figure's copy in the HTML target without its creator and editor's data, its "
         "title kept; in the PDF target's PDF the figure's form without the information and "
         "editor's data LuaTeX copies from it, the PDF's own information kept",
         lambda: figures.get("html", {}).get("info") == {"/Title": "A box"}
         and "/PieceInfo" not in figures["html"]["page"]
         and figures.get("pdf", {}).get("forms")
         and not any({"/PTEX.InfoDict", "/PieceInfo"} & set(form)
                     for form in figures["pdf"]["forms"])
         and "/Creator" in figures["pdf"]["info"]
         and any(row[0] == "html" and row[1] == "box.pdf" for row in rows)
         or fail(repr((figures, rows)))),
        ("the source left as it was", lambda: untouched or fail("the source changed")),
        ("at report the HTML's picture the source's bytes, and the report listing what "
         "private would take out",
         lambda: reported.get("html") == source and report_rows
         and all(row[3] == "report" for row in report_rows)
         and all("GPS position" in row[4] for row in pictures_of(report_rows))
         or fail(repr(report_rows))),
    ]


def case_page_licenses(work):
    """A license page by page (project.licenses): an entry's sentence at
    the end of the last of its pages in the contents' order, not the
    last by name, its title linked to its source and emphasized and the
    license to its deed by its short name, the settings' words escaped,
    and marked English in a book that isn't; a statement on each page
    with each_page; each page's head linking to its licenses' deeds, and
    the part's where none names it; the cartridge's rights except where
    otherwise noted, with restrictions, still valid; and an entry that
    names no page stopping the run, naming it."""
    import importlib.util
    import xml.etree.ElementTree as ET

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def page(name):
        path = os.path.join(work, "output", "html", name + ".html")
        if not os.path.isfile(path):
            return ""
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    entries = ("  licenses:\n"
               "    - pages: [ch1*]\n"
               "      title: 'Economics <b>& Co'\n"
               "      author: [OpenStax, A. Writer]\n"
               "      source: https://openstax.org/details/books/principles-economics-3e\n"
               "      license: CC-BY-4.0\n"
               "      changes: Shortened\n"
               "    - {pages: [ch2, ch3], statement: Figures used with permission., "
               "each_page: true}\n")
    write("project.yaml", "project:\n  identifier: org.example.licenses\n  title: Licencias\n"
          "  language: es\n  license: CC-BY-SA-4.0\n  copyright: © 2026 Robert Szarka\n"
          + entries + "  contents: [ch1b, ch1a, ch2, ch3]\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n"
          "  epub:\n    format: epub3\n")
    for name in ("ch1a", "ch1b", "ch2", "ch3"):
        write(f"src/book/{name}.md", f"# {name}\n\nTexto.\n")
    done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                           "--quiet"], cwd=work, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    pages = {name: page(name) for name in ("ch1a", "ch1b", "ch2", "ch3")}
    epub = os.path.join(work, "output", "epub", "org.example.licenses.epub")
    chapters = {}
    if os.path.isfile(epub):
        with zipfile.ZipFile(epub) as archive:
            chapters = {n: archive.read(n).decode("utf-8") for n in archive.namelist()
                        if "/text/" in n and n.endswith(".xhtml")}
    manifest = os.path.join(work, "output", "packages", "cartridge", "imsmanifest.xml")
    rights = None
    if os.path.isfile(manifest):
        ns = {"l": "http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest"}
        found = ET.parse(manifest).getroot().find(".//l:lom/l:rights", ns)
        rights = None if found is None else (
            found.findtext("l:cost/l:value", "", ns),
            found.findtext("l:copyrightAndOtherRestrictions/l:value", "", ns),
            found.findtext("l:description/l:string", "", ns))
    spec = importlib.util.spec_from_file_location(
        "validator", os.path.join(BIN, "validate-manifest.py"))
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    valid = validator.validate_with_schema(manifest) if os.path.isfile(manifest) else (False, [])

    def sentences(text):
        return re.findall(r'<div class="oer-license"[^>]*>\s*<p>(.*?)</p>', text, re.S)

    def deeds(text):
        return re.findall(r'<link rel="license" href="([^"]+)"', text.split("</head>")[0])
    write("project.yaml", "project:\n  identifier: org.example.licenses\n  title: Licencias\n"
          "  language: es\n  license: CC-BY-SA-4.0\n" + entries.replace("[ch2, ch3]", "[ch9]")
          + "  contents: [ch1b, ch1a, ch2, ch3]\n")
    stopped = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                              "--quick", "--quiet"], cwd=work, capture_output=True, text=True,
                             stdin=subprocess.DEVNULL)
    by = "https://creativecommons.org/licenses/by/4.0/"
    return [
        ("the run succeeds", lambda: done.returncode == 0 or fail(done.stderr[-1500:])),
        ("the entry's sentence at the end of its last page in the contents' order alone",
         lambda: not sentences(pages["ch1b"]) and len(sentences(pages["ch1a"])) == 1
         and pages["ch1a"].rstrip().split("</main>")[0].rstrip().endswith("</div>")
         or fail(pages["ch1a"][-1500:])),
        ("its title emphasized and linked to its source, the license its short name linked "
         "to its deed, the authors joined, the changes, and the settings' words escaped",
         lambda: " ".join(sentences(pages["ch1a"])[0].split()) == (
             'Adapted from <a href="https://openstax.org/details/books/principles-economics-3e">'
             "<em>Economics &lt;b&gt;&amp; Co</em></a> by OpenStax and A. Writer, licensed "
             f'under <a href="{by}">CC BY 4.0</a>. Changes: Shortened.')
         or fail(repr(sentences(pages["ch1a"])))),
        ("marked English in a book in Spanish",
         lambda: '<div class="oer-license" lang="en">' in pages["ch1a"]
         or fail(pages["ch1a"][-800:])),
        ("a statement on each of its pages with each_page, as written",
         lambda: sentences(pages["ch2"]) == ["Figures used with permission."]
         and sentences(pages["ch3"]) == ["Figures used with permission."]
         or fail(repr((sentences(pages["ch2"]), sentences(pages["ch3"]))))),
        ("each page's head linking to its licenses' deeds, the part's where none names it",
         lambda: deeds(pages["ch1a"]) == [by] and deeds(pages["ch1b"]) == [by]
         and deeds(pages["ch2"]) == ["https://creativecommons.org/licenses/by-sa/4.0/"]
         or fail(repr({n: deeds(t) for n, t in pages.items()}))),
        ("the cartridge's rights except where otherwise noted, with restrictions, valid",
         lambda: rights == ("no", "yes", "© 2026 Robert Szarka. Except where otherwise noted, "
                            "licensed under Creative Commons Attribution-ShareAlike 4.0 "
                            "International (https://creativecommons.org/licenses/by-sa/4.0/).")
         and (valid is None or valid[0]) or fail(repr((rights, valid)))),
        ("the EPUB built from the same pages: the sentence once, in the last page's content "
         "document, the statement on each of its two pages, and the title page linked to "
         "the book's deed",
         lambda: [n for n, t in sorted(chapters.items()) if "Adapted from" in t]
         == [n for n, t in sorted(chapters.items()) if 'id="page-ch1a"' in t]
         and sum(t.count("Figures used with permission.") for t in chapters.values()) == 2
         and re.findall(r'<link rel="license" href="([^"]+)"',
                        next((t for n, t in chapters.items() if "title_page" in n), ""))
         == ["https://creativecommons.org/licenses/by-sa/4.0/"]
         or fail(repr(sorted(chapters)))),
        ("an entry that names no page stops the run, naming it and what it named",
         lambda: stopped.returncode != 0
         and "licenses' second entry names no page of this part (ch9)"
         in stopped.stdout + stopped.stderr or fail((stopped.stdout + stopped.stderr)[-800:])),
    ]


def case_hand_written_license(work):
    """A hand-written page's copy links its licenses' deeds in its head
    as a converted page's does, and nothing else of it changes; one that
    links a license of its own is copied byte for byte, and one with no
    head is copied as it is, the run saying what to add."""
    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    def out(name):
        path = os.path.join(work, "output", "html", name + ".html")
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8", newline="") as fh:
            return fh.read()
    about = ("<!DOCTYPE html>\r\n<!-- <head> in a comment -->\r\n<html lang=\"en\">"
             "<HEAD>\r\n<title>About</title></HEAD>\r\n<body><h1>About</h1></body></html>\r\n")
    own = ('<!DOCTYPE html><html lang="en"><head><title>Own</title>'
           '<link rel="License" href="https://example.org/terms"></head>'
           "<body><h1>Own</h1></body></html>\n")
    bare = "<h1>Bare</h1>\n<p>No head.</p>\n"
    write("project.yaml", "project:\n  identifier: org.example.hand\n  title: Hand\n"
          "  license: CC-BY-SA-4.0\n  licenses:\n"
          "    - {pages: [about], statement: About is CC BY., license: CC-BY-4.0}\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n")
    write("src/book/ch1.md", "# Chapter\n\nText.\n")
    write("src/book/_pt/about.html", about)
    write("src/book/_pt/own.html", own)
    write("src/book/_pt/bare.html", bare)
    done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                           "--quiet"], cwd=work, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    said = done.stdout + done.stderr
    by = '<link rel="license" href="https://creativecommons.org/licenses/by/4.0/" />'
    by_sa = '<link rel="license" href="https://creativecommons.org/licenses/by-sa/4.0/" />'
    return [
        ("the run succeeds", lambda: done.returncode == 0 or fail(said[-1500:])),
        ("a hand-written page's copy links its entry's deed just inside its head, the "
         "markup otherwise byte for byte, a head in a comment passed over",
         lambda: out("about") == about.replace("<HEAD>", "<HEAD>\n" + by)
         or fail(repr(out("about")))),
        ("one that links a license of its own is copied byte for byte",
         lambda: out("own") == own or fail(repr(out("own")))),
        ("one with no head is copied as it is, the run saying what to add",
         lambda: out("bare") == bare
         and "bare.html, written by hand, has no <head>" in said and by_sa in said
         or fail(repr(out("bare")) + said[-800:])),
        ("a converted page's head links the book's deed, as before",
         lambda: by_sa in (out("ch1") or "").split("</head>")[0] or fail(repr(out("ch1")))),
    ]


def case_review_counts(work):
    """A colophon whose entry asks (review: true) says how many of the
    values the sidecars supply TextbookImprover or a model drafted, kind
    by kind and drafter by drafter, and how many of those a person has
    checked, never who: in the HTML page, the EPUB, and the PDF where
    LuaLaTeX is here; nothing without the entry's word; and review on a
    page that can't hold the production statement warned of and passed
    over."""
    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def settings(contents):
        write("project.yaml", "project:\n  identifier: org.example.review\n  title: Counts\n"
              "  language: en\n  license: CC-BY-4.0\n  contents: " + contents + "\n")
    pdf_too = shutil.which("lualatex") is not None
    write("conversion.yaml", "targets:\n  html:\n    format: html\n"
          "  epub:\n    format: epub3\n" + ("  pdf:\n    format: pdf\n" if pdf_too else ""))
    write("src/book/ch1.md", "# One\n\nText.\n")
    write("sidecars/book/image-alt.csv",
          "Image,Alt,Source,Reason,CurrentAlt,Drafted by,Reviewed\n"
          "media/a.png,A red square.,ch1,,,Claude Opus 5.5,R.S.\n"
          "media/b.png,A blue circle.,ch1,,,Claude Opus 5.5,\n"
          "media/c.png,A green line.,ch1,,,Claude Opus 5.5,\n"
          "media/d.png,A person wrote this.,ch1,,,,\n")
    write("sidecars/book/bare-links.csv",
          "URL,Replacement,Title,Source,Context,Drafted by,Reviewed\n"
          "https://example.org/x,Example X,,ch1,,TI,R.S.\n")
    settings("[ch1, {generate: colophon, review: true}]")

    def build():
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet"], cwd=work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def texts():
        html = os.path.join(work, "output", "html", "colophon.html")
        page = open(html, encoding="utf-8").read() if os.path.isfile(html) else ""
        epub = os.path.join(work, "output", "epub", "org.example.review.epub")
        book = ""
        if os.path.isfile(epub):
            with zipfile.ZipFile(epub) as z:
                book = " ".join(z.read(n).decode("utf-8") for n in z.namelist()
                                if n.endswith(".xhtml"))
        pdf = os.path.join(work, "output", "pdf", "org.example.review.pdf")
        words = ""
        if os.path.isfile(pdf):
            import pypdf
            words = " ".join(p.extract_text() or "" for p in pypdf.PdfReader(pdf).pages)
        return [" ".join(re.sub(r"<[^>]+>", " ", t).split()) for t in (page, book, words)]
    asked = build()
    page, book, words = texts()
    settings("[ch1, {generate: colophon}]")
    unasked = build()
    plain, _, _ = texts()
    settings("[{generate: title, review: true}, ch1, {generate: colophon}]")
    wrong = build()
    expected = ("Of the text added to make this book accessible, Claude Opus 5.5 drafted the "
                "descriptions of 3 images, 1 of them since checked by a person; "
                "TextbookImprover drafted the text of 1 link, checked by a person.")
    flat = " ".join(expected.split())
    return [
        ("the run succeeds", lambda: asked.returncode == 0 or fail(asked.stderr[-1500:])),
        ("the HTML colophon counts each kind's drafted values by drafter and how many a "
         "person has checked, naming no reviewer",
         lambda: flat in page and "R.S." not in page or fail(page[-1500:])),
        ("and so does the EPUB's",
         lambda: flat in book or fail(book[-1500:])),
        ("and the PDF's, where LuaLaTeX is here",
         lambda: not pdf_too and print("  skip  lualatex not installed") is None
         or "Claude Opus 5.5 drafted the" in words and "1 of them since checked" in words
         or fail(words[-1500:])),
        ("without the entry's word it says nothing of them",
         lambda: unasked.returncode == 0 and plain and "drafted the" not in plain
         or fail(plain[-1500:])),
        ("review on a title page is warned of and passed over",
         lambda: "review is for the page that holds the production statement"
         in wrong.stdout + wrong.stderr or fail((wrong.stdout + wrong.stderr)[-800:])),
    ]


def case_colophon(work):
    """A colophon where contents places one (generate: colophon): in the
    HTML target a page of its own, listed on the contents page, with the
    book's credits from its settings, the settings' words escaped, and
    the production statement, apart in a div of class oer-colophon,
    naming TextbookImprover's version and commit, Pandoc's, and the day of
    SOURCE_DATE_EPOCH as ISO 8601 writes it, an ISBN hyphenated as its
    setting is; in the EPUB its own back matter, typed colophon with its
    DPUB-ARIA role, saying the same, the ISBN its 13 digits in the
    package; in the Word target a file of its own; none in an HTML or
    an EPUB target whose colophon is off; in the PDF the same, and the
    TeX Live LaTeX ran from and the faces it set the pages in, named as
    the PDF's embedded faces are and none left out; and nothing of it in
    the latex target's source."""
    import tiversion
    import pandocversion

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    pdf_too = shutil.which("lualatex") is not None
    if not pdf_too:
        print("  skip  lualatex not installed; the PDF's colophon isn't checked")
    write("project.yaml", "project:\n  identifier: org.example.colophon\n"
          "  title: 'Economics <b>& Co'\n  subtitle: A Primer\n"
          "  authors: [{name: Ann Lee, orcid: 0000-0002-1825-0097}, Bo Chen]\n"
          "  contributors: [{name: Ed Fox, role: ill}]\n"
          "  publisher: 'A & B Press, 100% $5 #1'\n"
          "  copyright: {holder: Ann Lee, year: '2026'}\n  license: CC-BY-4.0\n"
          "  doi: 10.5281/zenodo.1234567\n  isbn: {epub: 978-0-306-40615-7}\n"
          "  contents:\n    - generate: toc\n    - one\n    - generate: colophon\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n"
          "  epub:\n    format: epub3\n  word:\n    format: docx\n"
          "  bare:\n    format: html\n    colophon: 'off'\n"
          "  plain:\n    format: epub3\n    colophon: 'off'\n"
          + ("  pdf:\n    format: pdf\n    pdf:\n      metadata: book-meta.yaml\n"
             "  tex:\n    format: latex\n" if pdf_too else ""))
    # A cartridge of the pages of the target whose colophon is off.
    write("packaging.yaml", "targets:\n  cartridge:\n    format: common-cartridge\n"
          "    includes: [bare]\n")
    # No contents in the PDF, whose file would have LaTeX run again
    # whatever the colophon asked.
    write("book-meta.yaml", "---\ntoc: false\n---\n")
    write("src/book/one.md", "# One\n\nA page with $x \\le y$ and `code`.\n")
    done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                           "--quiet"], cwd=work, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env=dict(os.environ,
                                                             SOURCE_DATE_EPOCH="1764115200"))

    def read(*parts):
        path = os.path.join(work, "output", *parts)
        if not os.path.isfile(path):
            return ""
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def flat(markup):
        return re.sub(r" ([.,])", r"\1", " ".join(re.sub(r"<[^>]+>", " ", markup).split()))
    page = read("html", "colophon.html")
    body = page.split("<main>")[-1].split("</main>")[0]
    commit, changed = tiversion.one_commit()
    said = "" if commit == "none" else f" (commit {commit[:7]}" + (
        ", with changes" if changed == "yes" else "") + ")"
    made = (f"Made with TextbookImprover {tiversion.VERSION}{said} and Pandoc "
            + ".".join(str(n) for n in pandocversion.version()) + " on 2025-11-26.")
    credits = ("Economics &lt;b&gt;&amp; Co: A Primer By Ann Lee and Bo Chen. "
               "Illustrator: Ed Fox. Published by A &amp; B Press, 100% $5 #1. "
               "Copyright 2026 Ann Lee. Licensed under Creative Commons Attribution 4.0 "
               "International. ISBN 978-0-306-40615-7 (EPUB). DOI: "
               "https://doi.org/10.5281/zenodo.1234567 To reuse this "
               "book, credit it as: Economics &lt;b&gt;&amp; Co by Ann Lee and Bo Chen, "
               "licensed under CC BY 4.0.")
    epub = os.path.join(work, "output", "epub", "org.example.colophon.epub")
    plain = os.path.join(work, "output", "plain", "org.example.colophon.epub")
    plain_names = zipfile.ZipFile(plain).namelist() if os.path.isfile(plain) else None
    plain_text = "".join(zipfile.ZipFile(plain).read(n).decode("utf-8", "replace")
                         for n in plain_names) if plain_names else ""
    word = os.path.join(work, "output", "word", "colophon.docx")
    word_text = ""
    if os.path.isfile(word):
        with zipfile.ZipFile(word) as archive:
            word_text = flat(re.sub(r"</w:p>", " ", archive.read("word/document.xml")
                                    .decode("utf-8")))
    opf = ""
    chapter = ""
    if os.path.isfile(epub):
        with zipfile.ZipFile(epub) as archive:
            opf = next((archive.read(n).decode("utf-8") for n in archive.namelist()
                        if n.endswith(".opf")), "")
            chapter = next((archive.read(n).decode("utf-8") for n in archive.namelist()
                            if "/text/" in n and 'id="page-colophon"' in archive.read(n)
                            .decode("utf-8")), "")
    checks = [
        ("the run succeeds", lambda: done.returncode == 0 or fail(done.stderr[-1500:])),
        ("the HTML target's page: the credits, the settings' words escaped, and the "
         "production statement apart",
         lambda: flat(body).startswith("Colophon " + credits)
         and re.search(r'<div class="oer-colophon">\s*<p>(.*?)</p>\s*</div>', body, re.S)
         and flat(re.search(r'<div class="oer-colophon">\s*<p>(.*?)</p>', body,
                            re.S).group(1)) == made
         and 'href="https://orcid.org/0000-0002-1825-0097"' in body
         or fail(flat(body))),
        ("listed on the contents page",
         lambda: 'href="colophon.html"' in read("html", "toc.html") or fail(read("html", "toc.html"))),
        ("the EPUB's own back matter, typed colophon with its role, saying the same",
         lambda: '<body epub:type="backmatter">' in chapter
         and re.search(r'<section id="page-colophon"[^>]*epub:type="colophon"'
                       r'[^>]*role="doc-colophon"', chapter)
         and credits in flat(chapter) and made in flat(chapter) or fail(flat(chapter)[-900:])),
        ("the ISBN its 13 digits in the EPUB's package, as ONIX has it",
         lambda: ">9780306406157</dc:identifier>" in opf or fail(opf[:2000])),
        ("the Word target's a file of its own, saying the same",
         lambda: os.path.isfile(os.path.join(work, "output", "word", "one.docx"))
         and credits in word_text
         and made in word_text or fail(word_text[-900:])),
        ("none in an HTML target or an EPUB whose colophon is off, nor on its contents page, "
         "nor in a cartridge of its pages",
         lambda: os.path.isfile(os.path.join(work, "output", "bare", "toc.html"))
         and "one.html" in read("packages", "cartridge", "imsmanifest.xml")
         and "colophon.html" not in read("packages", "cartridge", "imsmanifest.xml")
         and ">Colophon<" not in read("packages", "cartridge", "imsmanifest.xml")
         and not os.path.exists(os.path.join(work, "output", "bare", "colophon.html"))
         and "colophon" not in read("bare", "toc.html").lower()
         and plain_names and "Colophon" not in plain_text
         and "doc-colophon" not in plain_text
         or fail(repr((plain_names, read("bare", "toc.html")[-600:])))),
    ]
    if not pdf_too:
        return checks
    pdf = os.path.join(work, "output", "pdf", "org.example.colophon.pdf")
    text, faces = "", set()
    if os.path.isfile(pdf):
        import pikepdf
        import pdftext
        text = " ".join(" ".join(pdftext.marked_text(pdf).values()).split())
        with pikepdf.open(pdf) as document:
            for each in document.pages:
                # keys(), not values(), which pikepdf 8 and 9 lack
                fonts = each.Resources.get("/Font") or {}
                for font in [fonts[key] for key in fonts.keys()]:
                    base = str(font.get("/BaseFont", ""))
                    faces.add(base.split("+")[-1].split("-")[0].lstrip("/"))
    line = re.search(r"Set with LuaLaTeX from (TeX Live [^ ]+) in (.*?)\.", text)
    named = set(re.split(r", and |, | and ", line.group(2))) if line else set()
    # The PDF's own LaTeX, as build-pdf.py writes it by hand.
    subprocess.run(["python3", os.path.join(BIN, "build-pdf.py"), "--no-sandbox", "-d", work, "--latex-only"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    latex = read("pdf", "book.tex")
    tex = "".join(read("tex", name) for name in os.listdir(os.path.join(work, "output", "tex"))
                  if name.endswith(".tex")) if os.path.isdir(os.path.join(work, "output",
                                                                            "tex")) else ""
    checks += [
        ("the PDF's: the credits, the statement, the TeX Live, and every face it embeds by "
         "its family, none it doesn't",
         lambda: "Illustrator: Ed Fox." in text and "A & B Press, 100% $5 #1" in text
         and made.replace(" ", "") in text.replace(" ", "") and line and faces and len(named) == len(faces)
         and all(any(n.replace(" ", "") == face or face.startswith("LM")
                     and n.startswith("Latin Modern") for n in named) for face in faces)
         or fail(repr((text[-700:], faces)))),
        ("in the PDF's back matter", lambda: re.search(
            r"\\backmatter\s*\\chapter\{Colophon\}", latex) or fail(latex[-1500:])),
        ("nothing of it in the latex target's source",
         lambda: tex and "Colophon" not in tex and "OERColophon" not in tex
         and "\\backmatter" not in tex or fail(tex[-600:])),
    ]
    return checks


def case_title_page_and_verso(work):
    """A title page and a verso where contents places them (generate:
    title, generate: verso), beside a colophon: in the HTML target a title
    page headed by the book's title, its lines one each, the edition's
    title among them in an edition's target, listed on the contents page
    under its entry's title; a verso of the rights, naming an edition and
    who it's for, and no production statement, which the colophon holds,
    and none where the target turns its colophon off; in the EPUB the
    title page in place of Pandoc's, typed titlepage, a landmark, and in
    neither the navigation nor the contents' list there, and the verso
    typed copyright-page in the front matter; in the Word target a file of
    each; none in a Markdown target; in the PDF the title page first,
    unnumbered, the verso on its back, and none in the latex target's
    source. Placed alone, the verso holds the title's lines and the
    production statement too, and Pandoc's title page, kept, labels the
    adapters, the editors, and the date, the EPUB's leaving the rights to
    the verso."""
    def fail(message):
        raise AssertionError(message)

    # The second book, a verso alone, in a folder of its own beside the
    # first, since a project can't be inside another.
    alone = work + "-alone"

    def write(name, text, base=work):
        path = os.path.join(base, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def read(*parts, base=work):
        path = os.path.join(base, "output", *parts)
        if not os.path.isfile(path):
            return ""
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def flat(markup):
        return re.sub(r" ([.,])", r"\1", " ".join(re.sub(r"<[^>]+>", " ", markup).split()))

    def main(name, *parts, base=work):
        return flat(read(*parts, name + ".html", base=base).split("<main>")[-1]
                    .split("</main>")[0])

    def epub_files(*parts, base=work):
        path = os.path.join(base, "output", *parts)
        if not os.path.isfile(path):
            return {}
        with zipfile.ZipFile(path) as archive:
            return {n: archive.read(n).decode("utf-8", "replace") for n in archive.namelist()
                    if n.endswith(".xhtml")}
    pdf_too = shutil.which("lualatex") is not None and shutil.which("pdftotext") is not None
    if not pdf_too:
        print("  skip  lualatex or pdftotext not installed; the PDF's pages aren't checked")
    settings = ("project:\n  identifier: org.example.verso\n  title: Principles of Economics\n"
                "  subtitle: A Primer\n  version: '1.2'\n  authors: [Ann Lee]\n"
                "  adapters: [Pat Adapter]\n  editors: [Ed Itor]\n  publisher: Example College\n"
                "  copyright: {holder: Ann Lee, year: '2026'}\n  license: CC-BY-4.0\n"
                "  published: 2026-11-14\n"
                "  editions:\n    instructors: {audience: instructors, title: Instructor's "
                "Edition}\n  contents:\n")
    write("project.yaml", settings + "    - generate: title\n    - generate: verso\n"
          "    - generate: toc\n    - one\n    - generate: colophon\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n"
          "  teach:\n    format: html\n    edition: instructors\n"
          "  bare:\n    format: html\n    colophon: 'off'\n"
          "  epub:\n    format: epub3\n  word:\n    format: docx\n"
          "  md:\n    format: markdown\n"
          + ("  pdf:\n    format: pdf\n  tex:\n    format: latex\n" if pdf_too else ""))
    write("src/book/one.md", "# One\n\nA page.\n")
    environment = dict(os.environ, SOURCE_DATE_EPOCH="1764115200")
    done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                           "--quiet"], cwd=work, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env=environment)
    lines = ("A Primer Version 1.2 By Ann Lee. Adapted by Pat Adapter. Edited by Ed Itor. "
             "Published by Example College.")
    rights = ("Copyright 2026 Ann Lee. Licensed under Creative Commons Attribution 4.0 "
              "International. To reuse this book, credit it as: Principles of Economics, "
              "version 1.2, by Ann Lee, adapted by Pat Adapter, licensed under CC BY 4.0.")
    files = epub_files("epub", "org.example.verso.epub")
    title = next((t for t in files.values() if 'id="page-title-page"' in t), "")
    verso = next((t for t in files.values() if 'id="page-verso"' in t), "")
    nav = next((t for n, t in files.items() if n.endswith("nav.xhtml")), "")
    toc = re.search(r'<nav epub:type="toc".*?</nav>', nav, re.S)
    checks = [
        ("the run succeeds", lambda: done.returncode == 0 or fail(done.stderr[-1500:])),
        ("the HTML title page: the book's title its heading, its lines one each",
         lambda: re.search(r'<h1 class="title">Principles of Economics</h1>',
                           read("html", "title-page.html"))
         and main("title-page", "html") == "Principles of Economics " + lines
         or fail(main("title-page", "html"))),
        ("listed on the contents page by their entries' titles",
         lambda: re.search(r'href="title-page.html"[^>]*>Title Page<', read("html", "toc.html"))
         and re.search(r'href="verso.html"[^>]*>Copyright<', read("html", "toc.html"))
         or fail(read("html", "toc.html")[-800:])),
        ("the verso the rights, the colophon the production statement",
         lambda: main("verso", "html") == "Copyright " + rights
         and main("colophon", "html").startswith("Colophon Made with TextbookImprover")
         and "Ann Lee" not in main("colophon", "html")
         or fail(repr((main("verso", "html"), main("colophon", "html"))))),
        ("an edition's title on its title page, and on its verso with who it's for",
         lambda: "Version 1.2 Instructor's Edition By" in main("title-page", "teach")
         and main("verso", "teach") == "Copyright Instructor's Edition, for instructors. "
         + rights or fail(repr((main("title-page", "teach"), main("verso", "teach"))))),
        ("a target's colophon off: no colophon, and its statement not on the verso",
         lambda: main("verso", "bare") == "Copyright " + rights
         and not os.path.exists(os.path.join(work, "output", "bare", "colophon.html"))
         or fail(main("verso", "bare"))),
        ("the EPUB's title page in place of Pandoc's, typed titlepage, a landmark, in neither "
         "the navigation nor the contents' list there; the verso front matter, "
         "copyright-page",
         lambda: files and not any("title_page" in n for n in files)
         and re.search(r'<section id="page-title-page"[^>]*epub:type="titlepage"', title)
         and '<body epub:type="frontmatter">' in title
         and flat(title.split("<body")[-1].split(">", 1)[-1]).startswith(
             "Principles of Economics " + lines)
         and toc and "page-title-page" not in toc.group(0) and "page-verso" in toc.group(0)
         and re.search(r'epub:type="titlepage">Principles of Economics</a>', nav)
         and re.search(r'<section id="page-verso"[^>]*epub:type="copyright-page"', verso)
         and '<body epub:type="frontmatter">' in verso and rights in flat(verso)
         or fail(repr((list(files), nav[-900:])))),
        ("a Word file of each",
         lambda: all(os.path.isfile(os.path.join(work, "output", "word", n + ".docx"))
                     for n in ("title-page", "verso", "colophon")) or fail(repr(
                         os.listdir(os.path.join(work, "output", "word"))))),
        ("none in a Markdown target",
         lambda: os.path.isfile(os.path.join(work, "output", "md", "one.md"))
         and not any(os.path.exists(os.path.join(work, "output", "md", n + ".md"))
                     for n in ("title-page", "verso", "colophon"))
         or fail(repr(os.listdir(os.path.join(work, "output", "md"))))),
    ]
    if pdf_too:
        pdf = os.path.join(work, "output", "pdf", "org.example.verso.pdf")

        def pdf_page(number):
            if not os.path.isfile(pdf):
                return ""
            got = subprocess.run(["pdftotext", "-f", str(number), "-l", str(number), pdf, "-"],
                                 capture_output=True, text=True)
            return " ".join(got.stdout.split())
        tex = "".join(read("tex", name) for name in os.listdir(os.path.join(work, "output", "tex"))
                      if name.endswith(".tex")) if os.path.isdir(
                          os.path.join(work, "output", "tex")) else ""
        checks += [
            ("the PDF's title page first, with no page number, the verso on its back",
             lambda: pdf_page(1) == "Principles of Economics " + lines
             and pdf_page(2).startswith("Copyright " + rights[:40])
             and pdf_page(2).endswith(" ii")
             or fail(repr((pdf_page(1), pdf_page(2))))),
            ("none in the latex target's source, nor the title page's labels",
             lambda: tex and "Title Page" not in tex and "Adapted by" not in tex
             and "Licensed under" not in tex and "\\date{2026-11-14}" in tex
             or fail(tex[-900:])),
        ]
    # A verso alone: everything, and Pandoc's EPUB title page kept, labeled.
    write("project.yaml", settings + "    - generate: verso\n    - generate: toc\n    - one\n",
          base=alone)
    write("conversion.yaml", "targets:\n  html:\n    format: html\n"
          "  epub:\n    format: epub3\n"
          + ("  pdf:\n    format: pdf\n" if pdf_too else ""), base=alone)
    write("src/book/one.md", "# One\n\nA page.\n", base=alone)
    again = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                            "--quiet"], cwd=alone, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env=environment)
    pandoc_title = next((t for n, t in epub_files("epub", "org.example.verso.epub",
                                                  base=alone).items() if "title_page" in n), "")
    checks += [
        ("the second run succeeds", lambda: again.returncode == 0 or fail(again.stderr[-1500:])),
        ("a verso alone: the title's lines, the rights, and the production statement apart",
         lambda: main("verso", "html", base=alone).startswith(
             "Copyright Principles of Economics: A Primer, version 1.2 By Ann Lee. Adapted by "
             "Pat Adapter. Edited by Ed Itor. Published by Example College. " + rights)
         and re.search(r'<div class="oer-colophon">\s*<p>Made with',
                       read("html", "verso.html", base=alone))
         or fail(main("verso", "html", base=alone))),
        ("Pandoc's EPUB title page kept, labeling the adapters, the editors, and the date, "
         "and leaving the rights to the verso",
         lambda: '<p class="adp">Adapted by Pat Adapter</p>' in pandoc_title
         and '<p class="edt">Edited by Ed Itor</p>' in pandoc_title
         and '<p class="aut">Ann Lee</p>' in pandoc_title
         and '<p class="date">Published 2026-11-14</p>' in pandoc_title
         and 'class="rights"' not in pandoc_title or fail(pandoc_title[-900:])),
    ]
    if pdf_too:
        kept = os.path.join(alone, "output", "pdf", "org.example.verso.pdf")
        first = " ".join(subprocess.run(["pdftotext", "-l", "1", kept, "-"], capture_output=True,
                                        text=True).stdout.split()) if os.path.isfile(kept) else ""
        checks.append(
            ("Pandoc's PDF title page too, the labeled lines after the authors",
             lambda: first == "Principles of Economics A Primer Ann Lee Adapted by Pat Adapter "
             "Edited by Ed Itor Published 2026-11-14" or fail(first)))
    # A page licensed otherwise, listed on the verso of each target that
    # holds it (the instructors' edition), and on none of the default
    # edition, which leaves it out.
    licensed = work + "-licensed"
    write("project.yaml", settings.replace(
        "  contents:\n", "  licenses:\n    - pages: [two]\n      license: CC-BY-SA-4.0\n"
        "      title: Old Book\n      author: Old Author\n  contents:\n")
          + "    - generate: verso\n    - one\n    - {page: two, title: Its Own Title, "
          "audience: instructors}\n", base=licensed)
    write("conversion.yaml", "targets:\n  html:\n    format: html\n"
          "  teach:\n    format: html\n    edition: instructors\n"
          "  epub:\n    format: epub3\n    edition: instructors\n"
          "  word:\n    format: docx\n    edition: instructors\n"
          + ("  pdf:\n    format: pdf\n    edition: instructors\n" if pdf_too else ""),
          base=licensed)
    write("src/book/one.md", "# One\n\nA page.\n", base=licensed)
    write("src/book/two.md", "# Two\n\nAnother.\n", base=licensed)
    third = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                            "--quiet"], cwd=licensed, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env=environment)
    otherwise = "Licensed otherwise: Its Own Title, under CC BY-SA 4.0."
    epub_dir = os.path.join(licensed, "output", "epub")
    epub_name = next((n for n in (os.listdir(epub_dir) if os.path.isdir(epub_dir) else [])
                      if n.endswith(".epub")), "none.epub")
    licensed_verso = next((t for t in epub_files("epub", epub_name, base=licensed).values()
                           if 'id="page-verso"' in t), "")
    word_verso = os.path.join(licensed, "output", "word", "verso.docx")
    word_text = ""
    if os.path.isfile(word_verso):
        with zipfile.ZipFile(word_verso) as archive:
            word_text = flat(archive.read("word/document.xml").decode("utf-8"))
    checks += [
        ("the third run succeeds", lambda: third.returncode == 0 or fail(third.stderr[-1500:])),
        ("a page licensed otherwise listed on the verso after the rights, by the title the "
         "contents give it, its license linked to its deed, in the HTML, the EPUB, and the "
         "Word file",
         lambda: otherwise in main("verso", "teach", base=licensed)
         and main("verso", "teach", base=licensed).index("Except where otherwise noted")
         < main("verso", "teach", base=licensed).index(otherwise)
         and 'href="https://creativecommons.org/licenses/by-sa/4.0/"' in read(
             "teach", "verso.html", base=licensed)
         and otherwise in flat(licensed_verso) and otherwise in word_text
         or fail(repr((main("verso", "teach", base=licensed), flat(licensed_verso)[-400:],
                       word_text[-400:])))),
        ("and not on the verso of an edition that leaves the page out",
         lambda: main("verso", "html", base=licensed)
         and "Licensed otherwise" not in main("verso", "html", base=licensed)
         or fail(main("verso", "html", base=licensed))),
    ]
    if pdf_too:
        pdf_dir = os.path.join(licensed, "output", "pdf")
        licensed_pdf = next((os.path.join(pdf_dir, n) for n in (
            os.listdir(pdf_dir) if os.path.isdir(pdf_dir) else []) if n.endswith(".pdf")), "")
        licensed_text = " ".join(subprocess.run(
            ["pdftotext", licensed_pdf, "-"], capture_output=True,
            text=True).stdout.split()) if licensed_pdf else ""
        checks.append(("and in the PDF's", lambda: otherwise in licensed_text
                       or fail(licensed_text[:900])))
    return checks


def case_author_byline(work):
    """A page's author at each author_byline: at meta, the default, in
    every target's metadata and shown in none, an HTML page's head naming
    each author, a Word file's creator the names a semicolon apart and no
    Author paragraph, and a Markdown and an AsciiDoc file's own metadata;
    with drop, in none; and with visible, the Word file's Author
    paragraphs too."""
    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def read(*parts):
        path = os.path.join(work, "output", *parts)
        if not os.path.isfile(path):
            return ""
        if path.endswith(".docx"):
            with zipfile.ZipFile(path) as archive:
                return (archive.read("docProps/core.xml").decode("utf-8")
                        + archive.read("word/document.xml").decode("utf-8"))
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    write("project.yaml", "project:\n  identifier: org.example.byline\n  title: Bylines\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n  word:\n    format: docx\n"
          "  md:\n    format: markdown\n  adoc:\n    format: asciidoc\n"
          "  dropped:\n    format: docx\n    author_byline: drop\n"
          "  dropped-md:\n    format: markdown\n    author_byline: drop\n"
          "  shown:\n    format: docx\n    author_byline: visible\n")
    write("src/book/one.md", "---\ntitle: One\nauthor:\n  - Ann *Lee*\n  - Bo & Chen\n---\n\n"
          "# One\n\nText.\n")
    done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                           "--quiet"], cwd=work, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    page, word, md, adoc = (read("html", "one.html"), read("word", "one.docx"),
                            read("md", "one.md"), read("adoc", "one.adoc"))
    dropped, dropped_md, shown = (read("dropped", "one.docx"), read("dropped-md", "one.md"),
                                  read("shown", "one.docx"))
    return [
        ("the run succeeds", lambda: done.returncode == 0 or fail(done.stderr[-1500:])),
        ("at meta, an HTML page's head names each author, and the page shows no byline",
         lambda: '<meta name="author" content="Ann Lee" />' in page
         and '<meta name="author" content="Bo &amp; Chen" />' in page
         and 'class="author"' not in page or fail(page[:1500])),
        ("a Word file's creator the names a semicolon apart, and no Author paragraph",
         lambda: "<dc:creator>Ann Lee; Bo &amp; Chen</dc:creator>" in word
         and 'w:val="Author"' not in word or fail(word[:1500])),
        ("a Markdown file's own metadata, as the page wrote it",
         lambda: "author:\n- Ann *Lee*\n- Bo & Chen\n" in md or fail(md[:400])),
        ("an AsciiDoc file's author line, under its title",
         lambda: adoc.startswith("= One\nAnn _Lee_; Bo & Chen\n") or fail(adoc[:400])),
        ("with drop, in no target",
         lambda: dropped and "<dc:creator></dc:creator>" in dropped
         and "Lee" not in dropped and "Lee" not in dropped_md and "author" not in dropped_md
         or fail(dropped[:1500] + dropped_md[:400])),
        ("with visible, the Word file's Author paragraphs and its creator",
         lambda: shown.count('w:val="Author"') == 2
         and "<dc:creator>Ann Lee; Bo &amp; Chen</dc:creator>" in shown or fail(shown[:2500])),
    ]


def case_contents_name_no_page(work):
    """A book part whose contents name none of its pages stops the run
    before any target is built: a book's own contents, and a second book
    part's taken from the project, which name the first book's pages (its
    cartridge had been built with no page, and only warnings). A part
    given contents: [] is built in the order a book with none is given,
    and a second book with the first's page names is built from the
    project's contents, as before."""
    def write(root, name, text):
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def run(root, *arguments):
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet", *arguments], cwd=root,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
    lone = os.path.join(work, "lone")
    write(lone, "project.yaml", "project:\n  identifier: org.example.lone\n"
          "  title: Lone\n  contents: [missing]\n")
    write(lone, "src/book/one.md", "# One\n\nText.\n")
    alone = run(lone)

    def two_books(name, ext_block, ext_page):
        root = os.path.join(work, name)
        write(root, "project.yaml", "project:\n  identifier: org.example.two\n"
              "  title: Two\n  contents: [one]\n  parts:\n    book: {kind: book}\n"
              f"    ext: {ext_block}\n")
        write(root, "conversion.yaml", "targets:\n  html:\n    format: html\n"
              "  exthtml:\n    format: html\n    part: ext\n")
        write(root, "src/book/one.md", "# One\n\nText.\n")
        write(root, f"src/ext/{ext_page}.md", "# Other\n\nMore.\n")
        return root, run(root)
    taken, inherited = two_books("taken", "{kind: book, identifier: org.example.ext}", "other")
    given, own_order = two_books("given", "{kind: book, identifier: org.example.ext, "
                                 "contents: []}", "other")
    same, same_names = two_books("same", "{kind: book, identifier: org.example.ext}", "one")

    def pages(root):
        manifest = os.path.join(root, "output", "packages", "cartridge-ext",
                                "imsmanifest.xml")
        if not os.path.exists(manifest):
            return None
        with open(manifest, encoding="utf-8") as fh:
            return fh.read().count('type="webcontent"')
    said = alone.stdout + alone.stderr
    said_two = inherited.stdout + inherited.stderr
    return [
        ("a book whose contents name none of its pages stops, naming them, nothing built",
         lambda: alone.returncode == 1 and "project.contents names none of the book's "
         "pages (one)" in said and "Nothing was built." in said
         and not os.path.exists(os.path.join(lone, "output", "html", "one.html"))
         or fail(said[-1500:])),
        ("a second book taking the project's contents, none of them its pages, stops, "
         "saying where they came from",
         lambda: inherited.returncode == 1 and "The part ext has no contents of its own"
         in said_two and "project.parts.ext.contents" in said_two
         and pages(taken) is None or fail(said_two[-1500:])),
        ("given contents: [], it's built with its pages in the order a book with none gets",
         lambda: own_order.returncode == 0 and pages(given) == 1
         or fail((own_order.stdout + own_order.stderr)[-1500:])),
        ("a second book with the first's page names built from the project's contents",
         lambda: same_names.returncode == 0 and pages(same) == 1
         or fail((same_names.stdout + same_names.stderr)[-1500:])),
    ]


def case_inputs_traced(work):
    """The inventory of inputs held to what a run read (util/check-inputs.py,
    under strace): a project of two built parts, one unpacked from a zip in
    upstream/, a part of files, a sidecar, a footer and a stylesheet kept
    in files, and three targets. Its first run, which unpacks the zip, and
    its second, which reads what it unpacked, and a third with a manifest,
    which it reads and isn't an input, each read no file in the project
    the inventory doesn't list, and every file it lists as a source, a
    sidecar, a setting, or a named file. Skipped without strace."""
    if not shutil.which("strace"):
        return [("strace, which the check runs the conversion under", lambda: print(
            "  skip  strace not installed; the inventory isn't held to a trace") or True)]

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    write("project.yaml", "project:\n  identifier: org.example.traced\n  title: Traced\n"
          "  contents: [one, two]\n  parts:\n    book: {kind: book}\n"
          "    data: {kind: files}\n    ext: {kind: book, from: upstream/ext.zip,\n"
          "      identifier: org.example.traced-ext, contents: [ext]}\n")
    write("conversion.yaml", "defaults:\n  footer: footer.md\ntargets:\n  html:\n"
          "    format: html\n    html:\n      css: templates/site.css\n  epub:\n"
          "    format: epub3\n  word:\n    format: docx\n  ext:\n    format: html\n"
          "    part: ext\n")
    write("footer.md", "Made for the trace.\n")
    write("templates/site.css", "body { color: #222; }\n")
    write("src/book/one.md", "# One\n\n![A box](box.png)\n\nText.\n")
    write("src/book/two.md", "# Two\n\nMore.\n")
    write("src/data/table.csv", "a,b\n1,2\n")
    write("sidecars/book/image-alt.csv", "\ufeffimage,alt\n")
    shutil.copy(os.path.join(FIXTURES, "media-a.docx"), os.path.join(work, "src", "book",
                                                                    "three.docx"))
    from PIL import Image
    Image.new("RGB", (40, 30), (200, 10, 10)).save(os.path.join(work, "src", "book", "box.png"))
    os.makedirs(os.path.join(work, "upstream"))
    with zipfile.ZipFile(os.path.join(work, "upstream", "ext.zip"), "w") as archive:
        archive.writestr("ext.md", "# Ext\n\nFrom a zip.\n")

    def traced():
        return subprocess.run(["python3", os.path.join(ROOT, "util", "check-inputs.py"), "-d",
                               work, "--", "--no-sandbox", "--quiet"],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
    first, second = traced(), traced()
    # With a manifest, which the run reads and compares every input with.
    subprocess.run(["python3", os.path.join(ROOT, "util", "write-manifest.py"), "-d", work],
                   capture_output=True, stdin=subprocess.DEVNULL)
    third = traced()
    return [
        ("the first run, which unpacks the zip, reads nothing the inventory doesn't list, "
         "and each file it lists",
         lambda: first.returncode == 0 and "The inventory and the run agree" in first.stdout
         or fail(first.stdout[-1500:] + first.stderr[-1500:])),
        ("the second, which reads what was unpacked, the same, the files part not read",
         lambda: second.returncode == 0 and "The inventory and the run agree" in second.stdout
         and "as expected of its role: src/data/table.csv" in second.stdout
         or fail(second.stdout[-1500:] + second.stderr[-1500:])),
        ("the third, with a manifest that the run reads, which is no input, the same",
         lambda: os.path.isfile(os.path.join(work, "ti-archive.yaml"))
         and third.returncode == 0 and "The inventory and the run agree" in third.stdout
         or fail(third.stdout[-1500:] + third.stderr[-1500:])),
    ]


def case_new_version_and_adaptation(work):
    """convert.py --new-version, --new-adapter, and --new-author (lib/proposal.py):
    the stop names them; --new-version writes project-revised.yaml with the
    version's last number raised and nothing else changed, its comments
    kept, published taken out, and packaging-revised.yaml without the
    package's version and date, building nothing, and refuses the version
    the manifest records; --new-adapter writes project-adapted.yaml with a
    new identifier, the adapter beside the authors, the copyright theirs,
    the publisher given, the DOI gone, and the original from its manifest
    in based_on with its inputs digest (its publisher the manifest's, not
    the one the settings were changed to), and the book built from it credits
    the original on its verso, in the EPUB's rights, and in the
    cartridge's manifest, which validates; --new-author on that book
    makes a new work whose original holds the first in its based_on, the
    EPUB giving the original's people as antecedents and the verso saying
    Based on; --publisher alone and both kinds of name refused; an
    original under a NoDerivatives license stops it, and a ShareAlike one
    under another license is warned of; a block in flow style written
    afresh, saying so; and a link where a proposal goes replaced, not
    followed."""
    import yaml

    def fail(message):
        raise AssertionError(message)

    other = laidout.beside(work, "other")
    outside = laidout.beside(work, "outside")

    def write(name, text, base=work):
        path = os.path.join(base, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def read(name, base=work):
        try:
            with open(os.path.join(base, name), encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""

    def run(*extra, base=work):
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet", *extra], cwd=base, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL)
        return done, done.stdout + done.stderr

    def manifest(base=work):
        subprocess.run(["python3", os.path.join(ROOT, "util", "write-manifest.py"), "-d", base],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
        with open(os.path.join(base, "ti-archive.yaml"), encoding="utf-8") as fh:
            return yaml.safe_load(fh)

    def page(name):
        import html
        body = read(os.path.join("output", "html", name)).split("<body")[-1]
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", body)).split())

    def package_document():
        found = glob.glob(os.path.join(work, "output", "epub", "*.epub"))
        if not found:
            return ""
        with zipfile.ZipFile(found[0]) as z:
            return z.read(next(n for n in z.namelist() if n.endswith(".opf"))).decode()

    project = ("# Principles of Economics: settings for TextbookImprover.\n"
               "project:\n"
               "  identifier: org.szarka.econ   # keep for the life of the book\n"
               "  version: \"1.2\"\n"
               "  title: Principles of Economics\n"
               "  authors: [Robert Szarka]\n"
               "  publisher: Shepherd University\n"
               "  copyright: © 2024 Robert Szarka\n"
               "  license: CC-BY-NC-4.0\n"
               "  doi: 10.5281/zenodo.1234567\n"
               "  published: 2026-11-01   # the release's day\n"
               "  contents:\n"
               "    - generate: verso\n"
               "    - one   # rewritten for 1.2\n")
    packaging = ("defaults:\n  version: \"1.2\"        # bump for each release\n"
                 "  modified: 2026-11-01\n  keywords: [economics]\n")
    write("project.yaml", project)
    write("packaging.yaml", packaging)
    write("conversion.yaml", "targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n")
    write("src/book/one.md", "# One\n\nText.\n")
    first = manifest()
    write("src/book/one.md", "# One\n\nText, corrected.\n")
    stopped = run()
    revised = run("--new-version")
    revised_project, revised_packaging = read("project-revised.yaml"), read(
        "packaging-revised.yaml")
    unbuilt = not os.path.exists(os.path.join(work, "output", "html", "one.html"))
    same = run("--new-version", "1.2")
    alone = run("--publisher", "Example College")
    both = run("--new-adapter", "Pat Adapter", "--new-author", "Sam Writer")
    # The adapter's own edit before proposing: the original is still the
    # manifest's.
    write("project.yaml", project.replace("Shepherd University", "Somewhere Else"))
    # The publisher changed under the recorded identifier: the stop says so
    # and gives an adapter's advice first.
    credited_stop = run()
    # A link where the proposal goes, to a file outside the project.
    os.makedirs(outside, exist_ok=True)
    write("target.txt", "untouched\n", base=outside)
    os.symlink(os.path.join(outside, "target.txt"), os.path.join(work, "project-adapted.yaml"))
    adapted = run("--new-adapter", "Pat Adapter", "--publisher", "Example College")
    linked_kept = read("target.txt", base=outside) == "untouched\n" \
        and not os.path.islink(os.path.join(work, "project-adapted.yaml"))
    adapted_project = read("project-adapted.yaml")
    adapted_settings = yaml.safe_load(adapted_project)["project"]
    os.replace(os.path.join(work, "project-adapted.yaml"), os.path.join(work, "project.yaml"))
    os.replace(os.path.join(work, "packaging-adapted.yaml"),
               os.path.join(work, "packaging.yaml"))
    built = run()
    verso, rights = page("verso.html"), package_document()
    cartridge = read(os.path.join("output", "packages", "cartridge", "imsmanifest.xml"))
    valid = subprocess.run(["python3", os.path.join(BIN, "validate-manifest.py"),
                            os.path.join(work, "output", "packages", "cartridge",
                                         "imsmanifest.xml")],
                           capture_output=True, text=True)
    manifest()
    new_work = run("--new-author", "Sam Writer", "--title",
                   "Economics for the Health Professions")
    new_settings = yaml.safe_load(read("project-adapted.yaml"))["project"]
    os.replace(os.path.join(work, "project-adapted.yaml"), os.path.join(work, "project.yaml"))
    new_built = run()
    new_verso, new_rights = page("verso.html"), package_document()
    # A second project, with no manifest: a NoDerivatives book, a
    # ShareAlike original, and a block in flow style.
    write("src/book/one.md", "# One\n\nText.\n", base=other)
    write("conversion.yaml", "targets:\n  html:\n    format: html\n", base=other)
    write("project.yaml", "project:\n  identifier: org.example.nd\n  title: Kept Whole\n"
          "  license: CC-BY-ND-4.0\n", base=other)
    no_derivatives = run("--new-adapter", "Pat Adapter", base=other)
    adapted_path = os.path.join(other, "project-adapted.yaml")

    def proposal_of():
        made = yaml.safe_load(read("project-adapted.yaml", base=other) or "{}") or {}
        if os.path.exists(adapted_path):
            os.remove(adapted_path)
        return made.get("project", {})
    # The holder's own: its author is the adapter, written another way.
    write("project.yaml", "project:\n  identifier: org.example.nd\n  title: Kept Whole\n"
          "  license: CC-BY-ND-4.0\n  authors: [\"Adapter, Pat\"]\n", base=other)
    own = run("--new-adapter", "Pat Adapter", base=other)
    own_settings = proposal_of()
    write("project.yaml", "project:\n  identifier: org.example.nd\n  title: Kept Whole\n"
          "  license: CC-BY-ND-4.0\n", base=other)
    relicensed = run("--new-adapter", "Pat Adapter", "--relicense", "CC-BY-4.0", "--holder",
                     "Kept Owner", base=other)
    relicensed_settings = proposal_of()
    bare_relicense = run("--new-adapter", "Pat Adapter", "--relicense", "CC-BY-4.0",
                         base=other)
    alone = run("--holder", "Kept Owner", base=other)
    write("project.yaml", "project:\n  identifier: org.example.sa\n  title: Shared\n"
          "  license: CC-BY-4.0\n  based_on:\n    - title: Original\n"
          "      license: CC-BY-SA-4.0\n", base=other)
    share_alike = run(base=other)
    write("project.yaml", "# lost\nproject: {identifier: org.example.flow, title: Flow, "
          "version: '2.0'}\n", base=other)
    flow = run("--new-version", base=other)
    flow_settings = yaml.safe_load(read("project-revised.yaml", base=other) or "{}")
    # A packaging.yaml of the package's version and date alone: its
    # proposal holds nothing, defaults: and all, and says so.
    write("project.yaml", "project:\n  identifier: org.example.bare\n  title: Bare\n"
          "  version: '1.0'\n", base=other)
    write("packaging.yaml", "defaults:   # every package\n  version: \"1.0\"\n"
          "  modified: 2026-11-01\n", base=other)
    bare = run("--new-version", base=other)
    bare_packaging = read("packaging-revised.yaml", base=other)
    return [
        ("the stop names --new-version, with the version it would make, --new-adapter, and "
         "--new-author",
         lambda: stopped[0].returncode != 0 and "--new-version to make it version 1.3" in
         stopped[1] and '--new-adapter "Your Name"' in stopped[1]
         and "--new-author" in stopped[1] or fail(stopped[1][-1500:])),
        ("--new-version: project-revised.yaml the file with version 1.3 and published gone, "
         "every comment kept, packaging-revised.yaml without the version and date, nothing "
         "built",
         lambda: revised[0].returncode == 0 and revised_project == project.replace(
             '"1.2"', '"1.3"').replace("  published: 2026-11-01   # the release's day\n", "")
         and revised_packaging == "defaults:\n  keywords: [economics]\n" and unbuilt
         and "this version 1.3 of org.szarka.econ (was 1.2)" in revised[1]
         and "dated by the day it's built until it's packed, and then by the day it was "
         "first packed" in revised[1]
         and "Nothing was built." in revised[1]
         or fail(revised[1][-1500:] + revised_project + revised_packaging)),
        ("a publisher changed under the recorded identifier: the stop names the change and "
         "gives an adapter's advice before a maintainer's; an unchanged one, the other way",
         lambda: credited_stop[0].returncode != 0
         and "Its publisher is Somewhere Else, where the release has Shepherd University."
         in credited_stop[1]
         and credited_stop[1].index("If you're adapting it")
         < credited_stop[1].index("If this is your own book")
         and stopped[1].index("If this is your book") < stopped[1].index("If you're adapting")
         and "where the release has" not in stopped[1]
         or fail(credited_stop[1][-1500:])),
        ("the version the manifest records refused, --publisher alone refused, and an "
         "adapter and an author together refused",
         lambda: same[0].returncode != 0 and "records version 1.2 already" in same[1]
         and alone[0].returncode != 0 and "go with --new-adapter or --new-author" in alone[1]
         and both[0].returncode != 0 and "disagree about who wrote the book" in both[1]
         or fail(same[1][-800:] + alone[1][-800:] + both[1][-800:])),
        ("--new-adapter: a new identifier, the adapter after the authors, the copyright "
         "theirs, the publisher given, the DOI and date gone, comments kept, and the "
         "original from its manifest with its inputs digest",
         lambda: adapted[0].returncode == 0
         and re.fullmatch(r"i[0-9a-f]{32}", adapted_settings["identifier"])
         and "   # keep for the life of the book\n" in adapted_project
         and "  authors: [Robert Szarka]\n  adapters: [Pat Adapter]\n" in adapted_project
         and adapted_settings["version"] == "1.0"
         and adapted_settings["publisher"] == "Example College"
         and adapted_settings["copyright"].endswith(" Pat Adapter")
         and "doi" not in adapted_settings and "published" not in adapted_settings
         and adapted_settings["based_on"] == [{
             "title": "Principles of Economics", "identifier": "org.szarka.econ",
             "version": "1.2", "license": "CC-BY-NC-4.0", "authors": ["Robert Szarka"],
             "publisher": "Shepherd University", "copyright": "© 2024 Robert Szarka",
             "doi": "10.5281/zenodo.1234567", "inputs": first["digests"]["inputs"]}]
         or fail(adapted[1][-1500:] + adapted_project)),
        ("a link where the proposal goes replaced by the proposal, the file it named "
         "untouched",
         lambda: linked_kept or fail(read("target.txt", base=outside))),
        ("the adaptation built: the verso credits the original, the EPUB's rights too, and "
         "the cartridge names it in a relation isbasedon and validates",
         lambda: built[0].returncode == 0
         and "Adapted from Principles of Economics , version 1.2, by Robert Szarka, "
         "published by Shepherd University, © 2024 Robert Szarka, used under CC BY-NC 4.0 ."
         in verso and "Adapted by Pat Adapter" in verso
         and "Adapted from Principles of Economics, version 1.2" in rights
         and ">adp</meta>" in rights and "<lomimscc:value>isbasedon</lomimscc:value>"
         in cartridge and "<lomimscc:entry>10.5281/zenodo.1234567</lomimscc:entry>"
         in cartridge and valid.returncode == 0
         or fail(built[1][-1500:] + verso + valid.stdout + valid.stderr)),
        ("--new-author: a new work, its original the adaptation with the first inside it, "
         "the EPUB's antecedents the original's people, the verso Based on, and the run "
         "saying it's built as a new work, where the adaptation's said it was one",
         lambda: new_work[0].returncode == 0 and new_settings["authors"] == ["Sam Writer"]
         and "adapters" not in new_settings and "publisher" not in new_settings
         and new_settings["title"] == "Economics for the Health Professions"
         and new_settings["based_on"][0]["relation"] == "new-work"
         and new_settings["based_on"][0]["adapters"] == ["Pat Adapter"]
         and new_settings["based_on"][0]["based_on"][0]["identifier"] == "org.szarka.econ"
         and new_built[0].returncode == 0
         and "so it's built as a new work based on it." in new_built[1]
         and "so it's built as an adaptation of it." in built[1]
         and re.search(r"<dc:contributor id=\"([^\"]+)\">Robert Szarka</dc:contributor>\s*"
                       r"<meta refines=\"#\1\" property=\"role\" scheme=\"marc:relators\">"
                       r"ant</meta>", new_rights)
         and "Based on Principles of Economics , version 1.0, by Robert Szarka, adapted by "
         "Pat Adapter" in new_verso and "itself adapted from Principles of Economics , "
         "version 1.2" in new_verso
         or fail(new_work[1][-1500:] + new_built[1][-1500:] + new_verso)),
        ("a NoDerivatives original whose holders aren't the adapter's: refused, naming them "
         "and offering --holder and --permission; the adapter's own, written another way: "
         "proposed with the holder's adaptation in based_on, the license kept",
         lambda: "its rights holders aren't the adaptation's" in no_derivatives[1]
         and "--holder NAME" in no_derivatives[1] and own[0].returncode == 0
         and own_settings.get("based_on", [{}])[0].get("permission")
         == "Adapted by its copyright holder, Pat Adapter."
         and own_settings.get("license") == "CC-BY-ND-4.0"
         or fail(no_derivatives[1][-800:] + own[1][-800:] + repr(own_settings))),
        ("--relicense with --holder: the adaptation's license changed and the holder's "
         "relicensing in based_on; --relicense alone refused, and --holder without "
         "--new-adapter",
         lambda: relicensed[0].returncode == 0
         and relicensed_settings.get("license") == "CC-BY-4.0"
         and relicensed_settings["based_on"][0]["permission"]
         == "Relicensed by its copyright holder, Kept Owner."
         and "permission  Relicensed by its copyright holder" in relicensed[1]
         and bare_relicense[0].returncode != 0 and "holder's to change" in bare_relicense[1]
         and alone[0].returncode != 0 and "--holder go with --new-adapter" in alone[1]
         and not os.path.exists(adapted_path)
         or fail(relicensed[1][-800:] + bare_relicense[1][-500:] + alone[1][-500:])),
        ("a NoDerivatives original stops --new-adapter, and a ShareAlike one under another "
         "license is warned of",
         lambda: no_derivatives[0].returncode != 0 and "NoDerivatives" in no_derivatives[1]
         and not os.path.exists(os.path.join(other, "project-adapted.yaml"))
         and share_alike[0].returncode == 0
         and "WARNING: based_on: Original is under CC-BY-SA-4.0" in share_alike[1]
         or fail(no_derivatives[1][-800:] + share_alike[1][-1500:])),
        ("a packaging.yaml of the version and date alone proposed as a file of no settings, "
         "no empty defaults: left, and the message saying it can be deleted instead",
         lambda: bare[0].returncode == 0 and os.path.exists(os.path.join(
             other, "packaging-revised.yaml")) and bare_packaging == ""
         and "packaging-revised.yaml holds no settings, so you can delete packaging.yaml "
         "instead of replacing it." in bare[1] or fail(bare[1][-1500:] + repr(bare_packaging))),
        ("a block in flow style written afresh with the version raised, saying its "
         "comments weren't kept",
         lambda: flow[0].returncode == 0 and "couldn't be kept" in flow[1]
         and flow_settings.get("project", {}).get("version") == "2.1"
         or fail(flow[1][-1500:] + repr(flow_settings))),
        ("one proposal told to replace its file, two told to replace each",
         lambda: "Check it, replace the file with it (copy or rename)" in flow[1]
         and "Check them, replace each file with its proposal" in revised[1]
         or fail(flow[1][-800:] + revised[1][-800:])),
    ]


def case_identity_check(work):
    """The identity check against the project's manifest, ti-archive.yaml
    (lib/projectarchive.py), which util/write-manifest.py writes: without
    one, a run builds and its record has the inputs' digest; with one,
    the same inputs build as its release, the colophon saying so, and so
    do the same files with other line ends and a byte-order mark; a
    changed source or a changed file of a files part stops the run before
    anything is built, naming it and listing it in archive-changes.csv,
    and --draft builds, the record and the colophon saying it's a draft; a
    raised version builds as a revision, a new identifier as an
    adaptation, each with a note; the default identifier stops, and
    builds with --draft; a manifest in a later version of the format
    stops the run, with --draft too, naming the program that wrote it; a manifest
    that's a link, has an alias, or whose digest isn't its list's stops
    the run, saying why; and
    write-manifest.py refuses the default identifier, other inputs under
    a recorded version, and a manifest in a later version of the format."""
    import yaml

    def write(name, text, mode="w"):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
            fh.write(text)

    def project(identifier="org.example.same", version="1.0"):
        write("project.yaml", f"project:\n  identifier: {identifier}\n  title: Same\n"
              f"  version: '{version}'\n  contents: [one, {{generate: colophon}}]\n"
              "  parts:\n    book: {kind: book}\n    data: {kind: files}\n")

    def run(*extra):
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet", *extra], cwd=work, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL)
        return done, done.stdout + done.stderr

    def manifest(*extra):
        done = subprocess.run(["python3", os.path.join(ROOT, "util", "write-manifest.py"),
                               "-d", work, *extra], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        return done, done.stdout + done.stderr

    def record():
        try:
            with open(os.path.join(work, "output", "ti-build.yaml"), encoding="utf-8") as fh:
                return yaml.safe_load(fh).get("inputs") or {}
        except (OSError, AttributeError):
            return {}

    def colophon():
        page = os.path.join(work, "output", "html", "colophon.html")
        if not os.path.isfile(page):
            return ""
        with open(page, encoding="utf-8") as fh:
            return " ".join(fh.read().split())

    def changes():
        path = os.path.join(work, "output", "reports", "archive-changes.csv")
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8-sig") as fh:
            return fh.read().splitlines()
    project()
    write("conversion.yaml", "targets:\n  html:\n    format: html\n")
    write("src/book/one.md", "# One\n\nText.\n")
    write("src/data/table.csv", "a,b\n1,2\n")
    write("sidecars/book/image-alt.csv", "image,alt\n")
    unrecorded = run()
    unrecorded_record = record()
    first_manifest = manifest()
    release = run()
    release_record, release_colophon = record(), colophon()
    write("src/book/one.md", b"\xef\xbb\xbf# One\r\n\r\nText.\r\n", "wb")
    line_ends = run()
    write("src/book/one.md", "# One\n\nText, changed.\n")
    built_at = os.stat(os.path.join(work, "output", "html", "one.html")).st_mtime_ns
    stopped = run()
    stopped_changes = changes()
    unbuilt = os.stat(os.path.join(work, "output", "html", "one.html")).st_mtime_ns == built_at
    draft = run("--draft")
    draft_record, draft_colophon = record(), colophon()
    refused_manifest = manifest()
    project(version="1.1")
    revision = run()
    project(identifier="org.example.other")
    adaptation = run()
    project(identifier="book")
    unnamed = run()
    unnamed_draft = run("--draft")
    refused_default = manifest()
    project()
    write("src/book/one.md", "# One\n\nText.\n")
    write("src/data/table.csv", "a,b\r\n1,2\r\n")
    data_stopped = run()
    data_changes = changes()
    write("src/data/table.csv", "a,b\n1,2\n")
    archive = os.path.join(work, "ti-archive.yaml")
    with open(archive, encoding="utf-8") as fh:
        kept = fh.read()
    write("ti-archive.yaml", kept.replace('"textbookimprover-archive/1"',
                                          '"textbookimprover-archive/2"', 1)
          .replace('"written_by": "TextbookImprover ', '"written_by": "Another Packer 9.0, after ', 1))
    newer = run()
    newer_draft = run("--draft")
    newer_kept = manifest()
    write("ti-archive.yaml", kept.replace('"inputs": "sha256:', '"inputs": "sha256:0', 1))
    damaged = run()
    write("ti-archive.yaml", '"format": &f "textbookimprover-archive/1"\n"book": *f\n')
    aliased = run()
    os.remove(archive)
    write("elsewhere.yaml", kept)
    os.symlink(os.path.join(work, "elsewhere.yaml"), archive)
    linked = run()
    return [
        ("without a manifest, a build, its record giving the inputs' digest",
         lambda: unrecorded[0].returncode == 0
         and unrecorded_record.get("digest", "").startswith("sha256:")
         and unrecorded_record.get("manifest") == "none"
         and unrecorded_record.get("draft") == "no"
         or fail(unrecorded[1][-1500:] + repr(unrecorded_record))),
        ("write-manifest.py records the inputs under the identifier and version",
         lambda: first_manifest[0].returncode == 0 and "org.example.same version 1.0"
         in first_manifest[1] and os.path.isfile(archive) or fail(first_manifest[1])),
        ("the same inputs built as its release, the record and the colophon saying so",
         lambda: release[0].returncode == 0 and "NOTE: ti-archive.yaml" not in release[1]
         and release_record.get("manifest") == "the release it records"
         and release_record.get("digest") == unrecorded_record.get("digest")
         and "Built from the inputs of the release its manifest records, "
         + release_record.get("digest", "")[:19] + "." in release_colophon
         and "Same</em>, version 1.0" in release_colophon
         or fail(release[1][-1500:] + repr(release_record) + release_colophon[-1500:])),
        ("other line ends and a byte-order mark the same release",
         lambda: line_ends[0].returncode == 0 and "Nothing was built" not in line_ends[1]
         or fail(line_ends[1][-1500:])),
        ("a changed source a stop before anything is built, named, and listed",
         lambda: stopped[0].returncode != 0
         and "The book's inputs have changed since org.example.same version 1.0 was "
         "recorded in ti-archive.yaml (1 file(s): src/book/one.md;" in stopped[1]
         and "Nothing was built." in stopped[1] and unbuilt
         and stopped_changes == ["path,change", "src/book/one.md,changed"]
         or fail(stopped[1][-1500:] + repr(stopped_changes))),
        ("--draft builds, the record and the colophon saying it's a draft",
         lambda: draft[0].returncode == 0 and "so this build is a draft" in draft[1]
         and draft_record.get("draft") == "yes"
         and draft_record.get("manifest") == "changed under the identifier and version it "
         "records" and "A draft, not a release, built from the inputs" in draft_colophon
         or fail(draft[1][-1500:] + repr(draft_record) + draft_colophon[-1500:])),
        ("write-manifest.py refuses other inputs under the recorded version",
         lambda: refused_manifest[0].returncode != 0
         and "records other inputs under org.example.same version 1.0" in refused_manifest[1]
         or fail(refused_manifest[1])),
        ("a raised version a revision, a new identifier an adaptation, each built with a note",
         lambda: revision[0].returncode == 0 and "this is version 1.1, so it's built as a "
         "revision of it" in revision[1] and adaptation[0].returncode == 0
         and "this is org.example.other version 1.0, so it's built as an adaptation of it"
         in adaptation[1] or fail(revision[1][-1500:] + adaptation[1][-1500:])),
        ("the default identifier a stop, built with --draft, and refused a manifest",
         lambda: unnamed[0].returncode != 0 and "its identifier is the default, book"
         in unnamed[1] and unnamed_draft[0].returncode == 0
         and refused_default[0].returncode != 0 and "default, book" in refused_default[1]
         or fail(unnamed[1][-1500:] + unnamed_draft[1][-1500:] + refused_default[1])),
        ("a files part's file with other line ends a stop, compared as stored",
         lambda: data_stopped[0].returncode != 0 and "src/data/table.csv" in data_stopped[1]
         and data_changes == ["path,change", "src/data/table.csv,changed"]
         or fail(data_stopped[1][-1500:] + repr(data_changes))),
        ("a manifest in a later version of the format a stop, with --draft too, naming the "
         "program that wrote it",
         lambda: all(done.returncode != 0 and "is in a later version of its format than this "
                     "TextbookImprover reads: it's in version 2 of the format, which Another "
                     "Packer 9.0, after 0." in said
                     and "Upgrade TextbookImprover" in said
                     and "Nothing was built." in said for done, said in (newer, newer_draft))
         and newer_kept[0].returncode != 0
         and "is in a later version of its format" in newer_kept[1]
         or fail(newer[1][-800:] + newer_kept[1])),
        ("a manifest whose digest isn't its list's, with an alias, or a link a stop",
         lambda: all(done.returncode != 0 and "can't be read as its manifest" in said
                     and "Nothing was built." in said for done, said in (damaged, aliased, linked))
         and "isn't that of its own list" in damaged[1] and "anchor or alias" in aliased[1]
         and "it's a link" in linked[1]
         or fail(damaged[1][-800:] + aliased[1][-800:] + linked[1][-800:])),
    ]


def case_isbn_hyphens(work):
    """An ISBN's hyphens checked against the ISBN agency's ranges before
    anything is converted, by the suites' own range message: hyphens
    elsewhere stop the run, saying where they go; a message that can't be
    read is a warning, and the run goes on; an ISBN without hyphens
    needs none, and is shown as written, the run noting the form the
    ranges hyphenate it in; and an edition's ISBNs checked as the book's
    are."""
    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def run(isbn, ranges=RANGES, edition=""):
        write("project.yaml", "project:\n  identifier: org.example.isbn\n  title: Hyphens\n"
              f"  isbn: {{epub: '{isbn}', paperback: 0-306-40615-2}}\n"
              + (f"  editions:\n    teach: {{audience: instructors, isbn: {{epub: '{edition}'}}}}\n"
                 if edition else ""))
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--check-only"], cwd=work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL,
                              env=dict(os.environ, TEXTBOOKIMPROVER_ISBN_RANGES=ranges))
    write("src/book/one.md", "# One\n\nText.\n")
    right, wrong, unread, bare = (
        (done, done.stdout + done.stderr) for done in (
            run("978-0-306-40615-7"), run("978-03-06-40615-7"),
            run("978-0-306-40615-7", ranges=os.path.join(work, "none.xml")),
            run("9780306406157", ranges=os.path.join(work, "none.xml"))))
    noted, edition = ((done, done.stdout + done.stderr) for done in (
        run("9780306406157"), run("978-0-306-40615-7", edition="978-14-02894-62-6")))
    # build-epub.py, build-pdf.py, and build-cartridge.py run by hand,
    # which no run checked for.
    run("978-03-06-40615-7")
    by_hand = {tool: subprocess.run(["python3", os.path.join(BIN, tool), "--no-sandbox", "-d", work],
                                    capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                    env=dict(os.environ, TEXTBOOKIMPROVER_ISBN_RANGES=RANGES))
               for tool in ("build-epub.py", "build-pdf.py", "build-cartridge.py")}
    return [
        ("hyphens where the ranges put them pass, without a word of them",
         lambda: right[0].returncode == 0 and "ISBN Agency" not in right[1] or fail(right[1])),
        ("hyphens elsewhere stop the run, naming the setting and where they go",
         lambda: wrong[0].returncode != 0 and "ERROR: project.isbn.epub" in wrong[1]
         and "put them: 978-0-306-40615-7." in wrong[1] and "Nothing was converted" in wrong[1]
         or fail(wrong[1])),
        ("a range message that can't be read a warning naming it and the settings, the run "
         "going on",
         lambda: unread[0].returncode == 0
         and "WARNING: TEXTBOOKIMPROVER_ISBN_RANGES names none.xml" in unread[1]
         and "project.isbn.epub, project.isbn.paperback weren't" in unread[1] or fail(unread[1])),
        ("an ISBN without hyphens beside one with them, the one with them alone named",
         lambda: bare[0].returncode == 0 and "of project.isbn.paperback weren't" in bare[1]
         or fail(bare[1])),
        ("an ISBN without hyphens noted with the form the ranges hyphenate it in, the run "
         "going on",
         lambda: noted[0].returncode == 0
         and "NOTE: project.isbn.epub is '9780306406157', which the International ISBN "
             "Agency's ranges hyphenate 978-0-306-40615-7." in noted[1]
         and "NOTE: project.isbn.paperback" not in noted[1]
         or fail(noted[1])),
        ("build-epub.py, build-pdf.py, and build-cartridge.py run by hand check them too, and "
         "stop alike",
         lambda: all(done.returncode != 0 and "ERROR: project.isbn.epub" in done.stderr
                     and "put them: 978-0-306-40615-7." in done.stderr
                     and "Nothing was built" in done.stderr for done in by_hand.values())
         or fail(" | ".join(d.stderr[-400:] for d in by_hand.values()))),
        ("an edition's ISBN checked as the book's are",
         lambda: edition[0].returncode != 0
         and "ERROR: project.editions.teach.isbn.epub" in edition[1]
         or fail(edition[1])),
    ]


def case_xmp_pdf(work):
    """The book's facts in the PDF's XMP, as LaTeX's own XMP code takes them
    through hyperref's keys: a title and a copyright line with commas each
    one item, each author a creator, a subtitle that opens with brackets
    as written, the publisher, the PDF's ISBN as a urn:isbn:, the DOI, the
    address with LaTeX's own characters, the copyright line with them too,
    the license's deed, and the aggregation type book; and a title the
    metadata file gives the XMP's title."""
    def fail(message):
        raise AssertionError(message)
    if shutil.which("lualatex") is None:
        print("  skip  lualatex not installed; a PDF's XMP isn't checked")
        return []
    try:
        import pikepdf
    except ImportError:
        print("  skip  pikepdf not installed; a PDF's XMP isn't checked")
        return []

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(own_title=False, released=False):
        write("project.yaml", "project:\n  identifier: org.example.xmp\n"
              + ("  published: 2026-11-14\n  work_type: presentation\n"
                 "  copyright: {holder: [A. Writer, B. Writer], text: 'Some, rights.'}\n"
                 "  licenses: [{pages: one, title: Old Book, license: CC0-1.0}]\n"
                 if released else "")
              + "  title: 'Principles, Economics'\n"
              "  subtitle: '[Draft] An Open Textbook'\n"
              "  authors: ['Szarka, Robert', {name: Ana Adapter}]\n"
              "  publisher: 'Shepherd University, Shepherdstown'\n"
              "  isbn: {pdf: 978-1-234567-89-7, epub: 0-306-40615-2}\n"
              "  doi: 10.5281/zenodo.1234567\n"
              "  url: 'https://example.edu/a?b=1&c=%20#x~y'\n"
              + ("" if released else "  copyright: '© 2026 A & B, {x} 100% $5 #1 \\relax ~ ^ _'\n")
              + "  license: CC-BY-4.0\n  contents:\n    - one\n")
        write("conversion.yaml", "targets:\n  pdf:\n    format: pdf\n"
              + ("    title_page: \"on\"\n" if released else "")
              + ("    pdf:\n      metadata: book-meta.yaml\n" if own_title else ""))
        write("book-meta.yaml", "---\ntitle: Its Own Title\n---\n")
        write("src/book/one.md", "# One\n\nText.\n")
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet", "--rebuild"], cwd=work,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        path = os.path.join(work, "output", "pdf", "org.example.xmp.pdf")
        if not os.path.isfile(path):
            return {}, done.stderr[-800:]
        # PRISM 3.0's namespace by its address, which pikepdf knows no prefix
        # for.
        prism = "{http://prismstandard.org/namespaces/basic/3.0/}"
        import pdftext
        texts = pdftext.marked_text(path)
        first_page = "".join(text for (page, _), text in texts.items() if page == 0)
        every_page = "".join(texts.values())
        with pikepdf.open(path) as pdf, pdf.open_metadata() as meta:
            found = {key: meta.get(key.replace("prism:", prism)) for key in (
                "dc:title", "dc:creator", "prism:subtitle", "dc:publisher", "dc:identifier",
                "prism:doi", "prism:url", "dc:rights", "xmpRights:WebStatement",
                "prism:aggregationType", "dc:date")}
        return dict(found, first_page=first_page, every_page=every_page), done.stderr[-800:]
    found, said = build()
    titled, said_titled = build(own_title=True)
    released, said_released = build(released=True)
    return [
        ("the title and the copyright line with commas each one item",
         lambda: found.get("dc:title") == "Principles, Economics"
         and found.get("dc:rights") == "© 2026 A & B, {x} 100% $5 #1 \\relax ~ ^ _"
         or fail(repr(found) + said)),
        ("each author a creator, a comma in a name kept",
         lambda: found.get("dc:creator") == ["Szarka, Robert", "Ana Adapter"]
         or fail(repr(found))),
        ("a subtitle that opens with brackets as written, and the publisher one",
         lambda: found.get("prism:subtitle") == "[Draft] An Open Textbook"
         and found.get("dc:publisher") == {"Shepherd University, Shepherdstown"}
         or fail(repr(found))),
        ("the PDF's ISBN, the DOI, the address, the deed, and a book",
         lambda: found.get("dc:identifier") == "urn:isbn:9781234567897"
         and found.get("prism:doi") == "10.5281/zenodo.1234567"
         and found.get("prism:url") == "https://example.edu/a?b=1&c=%20#x~y"
         and found.get("xmpRights:WebStatement")
         == "https://creativecommons.org/licenses/by/4.0/"
         and found.get("prism:aggregationType") == "book" or fail(repr(found))),
        ("a title the metadata file gives the XMP's",
         lambda: titled.get("dc:title") == "Its Own Title" or fail(repr(titled) + said_titled)),
        ("the release's date the XMP's date and on the title page, the copyright line from "
         "its parts with its year, the license except where otherwise noted with a page "
         "licensed otherwise, its sentence in the text, and a Presentation the aggregation "
         "type other",
         lambda: released.get("dc:date") == ["2026-11-14"]
         and "2026-11-14" in released.get("first_page", "")
         and released.get("dc:rights") == "Copyright 2026 A. Writer and B. Writer. Some, "
         "rights. Except where otherwise noted, licensed under Creative Commons Attribution "
         "4.0 International (https://creativecommons.org/licenses/by/4.0/)."
         and "Adapted from Old Book, licensed under CC0 1.0." in " ".join(
             released.get("every_page", "").split())
         and released.get("prism:aggregationType") == "other"
         or fail(repr(released) + said_released)),
    ]


def case_people_cartridge(work):
    """The book's people in the cartridge's manifest: the authors as
    author, the adapters and then the editors as editor, the publisher as
    publisher with the release's date, each a vCard with the name's parts, the
    affiliation, and the iD; a name's comma and semicolon escaped and its
    ampersand the XML's; and the manifest valid against Common Cartridge
    1.1."""
    import importlib.util
    import xml.etree.ElementTree as ET

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    write("project.yaml", "project:\n  identifier: org.example.people\n  title: People\n"
          "  authors:\n    - name: 'Szarka, Robert; Jr.'\n      given: Robert\n"
          "      family: Szarka\n      orcid: 0000-0002-1825-0097\n"
          "      affiliation: {name: Shepherd University, ror: 05dxps055}\n"
          "    - B. Writer & Co\n  adapters: [Ana Adapter]\n  editors: [E. Ditor]\n"
          "  contributors:\n    - {name: Ill Ustrator, role: ill}\n"
          "  publisher: {name: OERforge Press, ror: 02mhbdp94}\n  published: 2026-11-14\n"
          "  contents:\n    - one\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n")
    write("src/book/one.md", "# One\n\nText.\n")
    done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                           "--quiet"], cwd=work, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    manifest = os.path.join(work, "output", "packages", "cartridge", "imsmanifest.xml")
    found = []
    if os.path.isfile(manifest):
        ns = {"l": "http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest"}
        root = ET.parse(manifest).getroot()
        for contribute in root.iterfind(".//l:lifeCycle/l:contribute", ns):
            found.append((contribute.findtext("l:role/l:value", "", ns),
                          [e.text for e in contribute.iterfind("l:entity", ns)],
                          contribute.findtext("l:date/l:dateTime", "", ns)))
    spec = importlib.util.spec_from_file_location(
        "validator", os.path.join(BIN, "validate-manifest.py"))
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    valid = validator.validate_with_schema(manifest) if os.path.isfile(manifest) else (False, [])
    roles = [role for role, _, _ in found]
    first = found[0][1] if found else []
    return [
        ("each kind of person a contribute in its role, the publisher's dated by the release",
         lambda: done.returncode == 0 and roles == ["author", "editor", "editor", "publisher"]
         and [len(e) for _, e, _ in found] == [2, 1, 1, 1] and found[-1][2] == "2026-11-14"
         and not found[0][2] or fail(repr(found) + done.stderr[-400:])),
        ("an author's vCard with the name escaped, its parts, the affiliation, and the iD",
         lambda: first and first[0] == "BEGIN:VCARD\nVERSION:3.0\nFN:Szarka\\, Robert\\; Jr."
         "\nN:Szarka;Robert;;;\nORG:Shepherd University\n"
         "URL:https://orcid.org/0000-0002-1825-0097\nEND:VCARD"
         and "FN:B. Writer & Co\nN:;;;;" in first[1] or fail(repr(first))),
        ("the publisher's vCard its name as ORG and its ROR ID as URL",
         lambda: found and "ORG:OERforge Press\nURL:https://ror.org/02mhbdp94" in found[-1][1][0]
         or fail(repr(found))),
        ("the manifest valid against Common Cartridge 1.1",
         lambda: valid is None or valid[0] or fail(repr(valid))),
    ]


def case_build_record_packages(work):
    """The build record says how a package's pages were placed: with
    --include-all-html, a page contents doesn't name put under the
    unsorted group; with --toc, the outline by its path and SHA-256 and
    how many pages it ordered; and a package that wasn't built this run
    keeps what its build said."""
    import hashlib
    import yaml

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(*extra):
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet",
             *extra], cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        path = os.path.join(work, "output", "ti-build.yaml")
        record = {}
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                record = yaml.safe_load(fh) or {}
        return done, (record.get("packages built") or {}).get("cartridge") or {}

    write("project.yaml", "project:\n  identifier: org.example.packages\n  title: P\n"
          "  contents:\n    - one\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n")
    write("src/book/one.md", "# One\n\nA page.\n")
    write("src/book/two.md", "# Two\n\nAnother.\n")
    every, every_said = build("--include-all-html")
    again, again_said = build("--include-all-html")
    write("project.yaml", "project:\n  identifier: org.example.packages\n  title: P\n")
    outline = os.path.join(work, "outline.epub")
    write("outline.md", "# Two\n\nText.\n")
    subprocess.run(["pandoc", "outline.md", "-o", "outline.epub", "--metadata", "title=Outline"],
                   cwd=work, capture_output=True, stdin=subprocess.DEVNULL)
    with open(outline, "rb") as fh:
        outline_sha = hashlib.sha256(fh.read()).hexdigest()
    toc, toc_said = build("--toc", "outline.epub")
    elsewhere = os.path.join(os.path.dirname(work), "elsewhere-outline.epub")
    shutil.copyfile(outline, elsewhere)
    outside, _ = build("--toc", elsewhere)
    missing, _ = build("--toc", "no-such-outline.epub")
    return [
        ("--toc naming a file outside the project stops the run, before anything is built, "
         "saying so",
         lambda: outside.returncode != 0 and "outside the project" in outside.stderr
         and "Traceback" not in outside.stderr or fail(outside.stderr[-600:])),
        ("and naming a file that isn't there, so", lambda: missing.returncode != 0
         and "isn't a file" in missing.stderr and "Traceback" not in missing.stderr
         or fail(missing.stderr[-600:])),
        ("with --include-all-html, the page contents doesn't name is under the unsorted group",
         lambda: every.returncode == 0 and every_said.get("include all html") == "yes"
         and every_said.get("placed") == {"pages": "2", "not in contents": "1",
                                          "added to chapters": "0", "in new chapters": "0",
                                          "under the unsorted group": "1"}
         and "toc" not in every_said or fail(every.stderr[-600:] + repr(every_said))),
        ("a second run, the package up to date, keeps what its build said",
         lambda: again.returncode == 0 and again_said == every_said
         or fail(again.stderr[-600:] + repr(again_said))),
        ("with --toc, the outline by its path and SHA-256, and the pages it ordered",
         lambda: toc.returncode == 0
         and toc_said.get("toc") == {"file": "outline.epub", "sha256": outline_sha}
         and toc_said.get("placed") == {"pages": "2", "not in contents": "2",
                                        "ordered from the outline": "1",
                                        "not in the outline": "1",
                                        "outline entries matching no page": "0"}
         or fail(toc.stderr[-600:] + repr(toc_said))),
    ]


def case_build_record_stops(work):
    """The build record names a program a limit may have stopped: the
    PDF's LaTeX, a stand-in that runs on past the processor time a run
    gives each program, is stopped, and the record says which program,
    its exit status, and why."""
    import yaml

    def fail(message):
        raise AssertionError(message)
    real = shutil.which("lualatex")
    if real is None:
        print("  skip  lualatex not installed; a stop by a limit in the build record isn't "
              "checked")
        return []

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    write("project.yaml", "project:\n  identifier: org.example.stops\n  title: Stops\n"
          "  contents:\n    - one\n")
    write("conversion.yaml", "targets:\n  pdf:\n    format: pdf\n")
    write("src/book/one.md", "# One\n\nA paragraph.\n")
    # LaTeX's run for the PDF (build-pdf.py's -jobname input) a stand-in
    # that spends processor time until it's stopped; every other run of
    # lualatex the real one. Ten seconds leaves Pandoc and the real LuaLaTeX
    # their time on a slow machine; TextbookImprover's own Python isn't held
    # to it (lib/limits.py).
    tools = work.rstrip(os.sep) + "-tools"
    os.makedirs(tools, exist_ok=True)
    with open(os.path.join(tools, "lualatex"), "w") as fh:
        fh.write("#!/bin/sh\nprev=\nfor a in \"$@\"; do\n"
                 "  if [ \"$prev\" = -jobname ] && [ \"$a\" = input ]; then\n"
                 "    while :; do :; done\n  fi\n  prev=$a\ndone\n"
                 "exec %s \"$@\"\n" % shlex.quote(real))
    os.chmod(os.path.join(tools, "lualatex"), 0o755)
    done = subprocess.run(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet",
         "--max-time", "10s"], cwd=work, capture_output=True, text=True,
        stdin=subprocess.DEVNULL,
        env=dict(os.environ, PATH=tools + os.pathsep + os.environ["PATH"]))
    path = os.path.join(work, "output", "ti-build.yaml")
    record = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            record = yaml.safe_load(fh) or {}
    stops = record.get("stopped by a limit") or []
    return [
        ("a program a limit stopped is named, with its exit status and why",
         lambda: done.returncode != 0 and record.get("run", {}).get("exit status") != "0"
         and len(stops) >= 1 and stops[0].get("part") == "book"
         and stops[0].get("program") == "lualatex"
         and stops[0].get("exit status") in ("-24", "-9", "152", "137")
         and "--max-time" in stops[0].get("why", "")
         or fail(done.stderr[-600:] + repr(stops))),
    ]


def case_archive_dates(work):
    """The zip and tar files a run writes itself, a target's archive and a
    package's cartridge, are the same bytes when the book is built again
    under the same SOURCE_DATE_EPOCH, later and under another umask: each
    member dated that moment, with a mode of its own and no owner."""
    import tarfile

    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(umask, *options):
        return subprocess.run(
            ["sh", "-c", f"umask {umask}; exec \"$@\"", "build", "python3",
             os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet",
             "--rebuild", "--zip", *options],
            cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251201", TZ="America/New_York"))

    def packed():
        found = {}
        for name in ("html.zip", "md.tar.gz", os.path.join("packages", "cartridge")):
            path = os.path.join(work, "output", name)
            if os.path.isdir(path):
                path = next((os.path.join(path, n) for n in sorted(os.listdir(path))
                             if n.endswith(".imscc")), path)
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    found[name] = fh.read()
        return found

    write("project.yaml", "project:\n  identifier: org.example.dates\n  title: Dates\n"
          "  contents:\n    - one\n")
    write("conversion.yaml", "targets:\n  md:\n    format: markdown\n    archive: tar.gz\n"
          "  html:\n    format: html\n    archive: zip\n")
    write("src/book/one.md", "# One\n\nA page.\n")
    first = build("022")
    before = packed()
    time.sleep(2.1)
    second = build("077")
    after = packed()
    with zipfile.ZipFile(os.path.join(work, "output", "html.zip")) as archive:
        zip_members = [(i.date_time, i.external_attr >> 16) for i in archive.infolist()]
    with tarfile.open(os.path.join(work, "output", "md.tar.gz")) as archive:
        tar_members = [(m.mtime, m.mode, m.uid, m.gid, m.uname, m.gname)
                       for m in archive.getmembers()]
    head = after.get("md.tar.gz", b"")[:10]
    return [
        ("a target's zip and tar and a package's cartridge built again later, under another "
         "umask, are the same bytes under the same SOURCE_DATE_EPOCH",
         lambda: first.returncode == 0 and second.returncode == 0 and len(before) == 3
         and before == after
         or fail(first.stderr[-600:] + second.stderr[-600:] + repr(sorted(before))
                 + repr([k for k in before if before.get(k) != after.get(k)]))),
        ("each zip member dated that moment in UTC, whatever the time zone, and 0644",
         lambda: zip_members and all(m == ((2025, 11, 16, 0, 0, 0), 0o100644)
                                     for m in zip_members) or fail(repr(zip_members[:3]))),
        ("each tar member dated that moment, 0644, with no owner, and the gzip wrapper with "
         "no date and no file's name",
         lambda: tar_members and all(m == (1763251201, 0o644, 0, 0, "", "")
                                     for m in tar_members)
         and head[4:8] == b"\0\0\0\0" and not head[3] & 0x08
         or fail(repr((tar_members[:3], head)))),
    ]


def case_built_beside(work):
    """In the layout with src/, each target is built beside its folder and
    swapped in when it's built: a page the book no longer has isn't left
    in the folder, a build that fails leaves the earlier folder as it
    was, and what a run stopped in mid-swap left is put right."""
    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(*options, env=None):
        return subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet", *options],
            cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC", **(env or {})))

    def listed(*parts):
        folder = os.path.join(work, *parts)
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else None

    def page(*parts):
        return read(work, *parts) if exists(work, *parts) else ""

    write("project.yaml", "project:\n  identifier: org.example.beside\n  title: Beside\n"
          "  contents:\n    - one\n    - two\n")
    write("conversion.yaml", "targets:\n  md:\n    format: markdown\n  html:\n"
          "    format: html\n    archive: zip\n")
    write("src/book/one.md", "# One\n\nFirst wording.\n")
    write("src/book/two.md", "# Two\n\nA second page.\n")
    first = build()
    both = (listed("output", "html"), listed("output", "md"))
    # A page taken out of the book.
    os.remove(os.path.join(work, "src", "book", "two.md"))
    write("project.yaml", "project:\n  identifier: org.example.beside\n  title: Beside\n"
          "  contents:\n    - one\n")
    second = build()
    one_left = (listed("output", "html"), listed("output", "md"))
    with zipfile.ZipFile(os.path.join(work, "output", "html.zip")) as packed:
        archived = sorted(packed.namelist())
    left_of_swap = (listed("output", "work", "staging"), listed("output", "work", "replaced"))
    # A build that fails: a stand-in Pandoc that writes no page of the
    # html target, after the md target is built.
    write("src/book/one.md", "# One\n\nSecond wording.\n")
    stand_in = os.path.join(os.path.dirname(work), os.path.basename(work) + "-pandoc")
    os.makedirs(stand_in)
    with open(os.path.join(stand_in, "pandoc"), "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\ncase \"$*\" in\n  *staging/targets/html/*) exit 7 ;;\nesac\n"
                 f"exec {shlex.quote(shutil.which('pandoc'))} \"$@\"\n")
    os.chmod(os.path.join(stand_in, "pandoc"), 0o755)
    failed = build(env={"PATH": stand_in + os.pathsep + os.environ["PATH"]})
    after_failure = (page("output", "html", "one.html"), page("output", "md", "one.md"))
    # The run after it builds the target again, with nothing of the
    # build that failed.
    write("output/work/staging/targets/html/half-built.html", "<p>half</p>\n")
    third = build()
    rebuilt = (page("output", "html", "one.html"), listed("output", "work", "staging"),
               listed("output", "html"))
    # Stopped between a swap's two steps: the earlier folder is in
    # output/work/replaced/ and the target has none.
    os.makedirs(os.path.join(work, "output", "work", "replaced"), exist_ok=True)
    os.rename(os.path.join(work, "output", "html"),
              os.path.join(work, "output", "work", "replaced", "html"))
    checked = build("--check-only")
    back = (listed("output", "html"), listed("output", "work", "replaced"))
    # The package: built beside its folder too, so a run that makes no
    # cartridge leaves none from an earlier run beside its manifest.
    zipped = build("--zip")
    with_cartridge = listed("output", "packages", "cartridge")
    plain = build()
    without = listed("output", "packages", "cartridge")
    # A run stopped by the keyboard's signal to it and every program it
    # started, and one told alone to end: a stand-in Pandoc that waits
    # while it writes the html target's page says when.
    waiting = os.path.join(stand_in, "waiting")
    with open(os.path.join(stand_in, "pandoc"), "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\ncase \"$*\" in\n  *staging/targets/html/*) "
                 f": > {shlex.quote(waiting)}; sleep 60 ;;\nesac\n"
                 f"exec {shlex.quote(shutil.which('pandoc'))} \"$@\"\n")
    write("src/book/one.md", "# One\n\nThird wording.\n")
    stops = {}
    for name, signum, to_group in (("keyboard", signal.SIGINT, True),
                                   ("told", signal.SIGTERM, False)):
        if os.path.exists(waiting):
            os.remove(waiting)
        run = subprocess.Popen(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
            cwd=work, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            stdin=subprocess.DEVNULL, start_new_session=True,
            # The keyboard's signal as a terminal's programs have it: a
            # suite started in the background by a shell inherits it
            # ignored, and the run would never hear of it.
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
            env=dict(os.environ, PATH=stand_in + os.pathsep + os.environ["PATH"]))
        for _ in range(600):
            if os.path.exists(waiting) or run.poll() is not None:
                break
            time.sleep(0.1)
        if run.poll() is None:
            (os.killpg if to_group else os.kill)(run.pid, signum)
        held = []
        try:
            out, err = run.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            # A program it started outlived it, holding its output open.
            held = ["its output was still held open after 20 s"]
            os.killpg(run.pid, signal.SIGKILL)
            out, err = run.communicate()
        time.sleep(0.5)
        # What's left of its process group, but for one that has ended
        # and waits to be reaped.
        still = subprocess.run(["ps", "-o", "stat=,comm=", "-g", str(run.pid)],
                               capture_output=True, text=True).stdout.split("\n") \
            if shutil.which("ps") else []
        still = held + [line.strip() for line in still
                        if line.strip() and not line.strip().startswith("Z")]
        stops[name] = (run.returncode, out + err, page("output", "html", "one.html"),
                       page("output", "md", "one.md"), still)
    return [
        ("each target's folder holds its build",
         lambda: first.returncode == 0 and both[0] is not None and both[1] is not None
         and {"one.html", "two.html"} <= set(both[0]) and {"one.md", "two.md"} <= set(both[1])
         or fail(str(both) + first.stderr[-300:])),
        ("a page taken out of the book is in no target's folder after the next run, nor in "
         "the target's archive, and nothing is left of the swap",
         lambda: second.returncode == 0 and "one.html" in one_left[0]
         and "two.html" not in one_left[0] and "two.md" not in one_left[1]
         and "html/one.html" in archived and "html/two.html" not in archived
         and not any(left_of_swap)
         or fail(str((one_left, archived, left_of_swap)) + second.stderr[-300:])),
        ("no message of a run that builds names the folder a target is built in",
         lambda: "staging" not in first.stderr + first.stdout + second.stderr + second.stdout
         or fail([line for line in (first.stderr + second.stderr).split("\n")
                  if "staging" in line][0])),
        ("a target whose build fails keeps the folder an earlier run left, and a target "
         "built before it has its new one",
         lambda: failed.returncode != 0 and "First wording" in after_failure[0]
         and "Second wording" in after_failure[1]
         or fail(str((failed.returncode, after_failure)) + failed.stderr[-300:])),
        ("the next run builds it, and clears what the failed one left",
         lambda: third.returncode == 0 and "Second wording" in rebuilt[0] and not rebuilt[1]
         and "half-built.html" not in rebuilt[2]
         or fail(str((third.returncode, rebuilt)) + third.stderr[-300:])),
        ("a run that finds a target's folder moved aside by a run stopped in mid-swap puts "
         "it back and says so",
         lambda: checked.returncode == 0 and back[0] and "one.html" in back[0]
         and not back[1] and "output/html/ is put back" in checked.stderr
         or fail(str((checked.returncode, back)) + checked.stderr[-300:])),
        ("a package's folder holds its build: the cartridge of a run with --zip, and none "
         "after a run without, its messages naming the package's folder",
         lambda: zipped.returncode == 0 and plain.returncode == 0
         and any(n.endswith(".imscc") for n in with_cartridge or [])
         and without == ["cartridge-files.txt", "imsmanifest.xml"]
         and "staging" not in zipped.stdout + zipped.stderr
         and os.path.join("output", "packages", "cartridge", "imsmanifest.xml") in zipped.stdout
         or fail(str((with_cartridge, without)) + zipped.stdout[-300:] + plain.stderr[-200:])),
        ("a run stopped from the keyboard ends with one line saying so and no traceback, "
         "the shell's status for the signal, the target it was building as it was and the "
         "one built before it new, and no program of its left running",
         lambda: stops["keyboard"][0] == 130 and "Traceback" not in stops["keyboard"][1]
         and "Stopped at your request" in stops["keyboard"][1]
         and "Second wording" in stops["keyboard"][2] and "Third wording" in stops["keyboard"][3]
         and not stops["keyboard"][4]
         or fail(str(stops["keyboard"][:1] + stops["keyboard"][4:]) + stops["keyboard"][1][-400:])),
        ("and so does a run told alone to end, which passes the word to the programs it "
         "started",
         lambda: stops["told"][0] == 143 and "Traceback" not in stops["told"][1]
         and "Stopped at your request" in stops["told"][1]
         and "Second wording" in stops["told"][2] and not stops["told"][4]
         or fail(str(stops["told"][:1] + stops["told"][4:]) + stops["told"][1][-400:])),
    ]


def case_stamps(work):
    """A target is built again only when what it's built from changed,
    by content: a second run builds nothing, a chapter its part's
    targets, a deck the other part's, a sidecar its part's, a stylesheet
    the pages and not the EPUB, a default every target; a --toc file
    rebuilt with the same outline repackages nothing; --rebuild builds
    everything and keeps the caches; --clean empties output/ first, and
    only an output/ a run made; a build that fails records no stamp; and
    a project copied elsewhere builds nothing."""
    def fail(message):
        raise AssertionError(message)

    def write(name, text, folder=None):
        path = os.path.join(folder or work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(*options, folder=None, env=None):
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet", *options],
            cwd=folder or work, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC", **(env or {})))
        said = done.stdout + done.stderr
        built = set(re.findall(r"^(\w[\w-]*): built, since", said, re.M))
        current = set()
        for line in re.findall(r"^Up to date, and not built: ([^(]*) \(", said, re.M):
            current |= {name.strip() for name in line.split(",")}
        package = "built" if "Package cartridge: built" in said else \
            "current" if "Package cartridge: up to date" in said else None
        return done, built, current, package

    def summary(result):
        return (result[0].returncode, sorted(result[1]), sorted(result[2]), result[3])

    settings = ("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n"
                "  handout:\n    format: html\n    part: slides\n")
    write("project.yaml", "project:\n  identifier: org.example.stamps\n  title: Stamps\n"
          "  contents:\n    - one\n    - two\n  parts:\n    book:\n      kind: book\n"
          "    slides:\n      kind: slides\n")
    write("conversion.yaml", settings)
    write("templates/book.css", "p { margin: 0 }\n")
    write("src/book/one.md", "# One\n\nFirst page.\n")
    write("src/book/two.md", "# Two\n\nSecond page.\n")
    write("src/slides/deck.md", "---\ntitle: A Deck\n---\n\n# A slide\n\n- a point\n")
    write("sidecars/book/image-alt.csv", "Image,Alt,Source,Drafted by,Reviewed\n")
    first = build()
    second = build()
    stamps_kept = sorted(os.listdir(os.path.join(work, "output", "work", "stamps")))
    # The output check, asked for with other flags, checks the outputs as
    # they are, once.
    wcag = build("--wcag")
    wcag_again = build("--wcag")
    write("src/book/one.md", "# One\n\nFirst page, again.\n")
    chapter = build()
    write("src/slides/deck.md", "---\ntitle: A Deck\n---\n\n# A slide\n\n- another point\n")
    deck = build()
    write("sidecars/book/image-alt.csv", "Image,Alt,Source,Drafted by,Reviewed\n"
          "nothing.png,Nothing,one,me,yes\n")
    sidecar = build()
    # The pages' stylesheet for every target: a target of another format
    # doesn't read html.*.
    write("conversion.yaml", "defaults:\n  html:\n    css: templates/book.css\n" + settings)
    css = build()
    write("templates/book.css", "p { margin: 1em }\n")
    css_file = build()
    write("conversion.yaml", "# the same settings, and a comment\n"
          + read(work, "conversion.yaml"))
    comment = build()
    write("conversion.yaml", read(work, "conversion.yaml").replace(
        "defaults:\n", "defaults:\n  tables:\n    wrap: false\n", 1))
    default = build()

    # A --toc file rebuilt with the same outline, and then with another.
    toc = os.path.join(work, "toc")
    write("one.md", "# One\n\nA body.\n\n# Two\n\nAnother.\n", toc)
    def outline_file(body):
        write("one.md", body, toc)
        subprocess.run(["pandoc", "one.md", "-o", "book.epub", "--metadata", "title=Toc"],
                       cwd=toc, check=True, capture_output=True,
                       env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200"))
    outline_file("# One\n\nA body.\n\n# Two\n\nAnother.\n")
    toc_file = os.path.join(toc, "book.epub")
    with_toc = build("--toc", toc_file)
    outline_file("# One\n\nA different body.\n\n# Two\n\nAnother still.\n")
    same_outline = build("--toc", toc_file)
    outline_file("# One\n\nA body.\n\n# Three\n\nAnother.\n")
    other_outline = build("--toc", toc_file)

    # --rebuild, with a cache kept; --clean, with none.
    cache = os.path.join(work, "output", "work", "parts", "book", "cached.txt")
    write(cache, "a cache\n")
    rebuilt = build("--rebuild")
    cache_kept = os.path.isfile(cache)
    cleaned = build("--clean")
    after_clean = (os.path.isfile(cache), sorted(os.listdir(os.path.join(work, "output"))))

    # A build that fails: a stand-in Pandoc that writes no page of the
    # html target, after the epub's pages are filtered.
    write("src/book/two.md", "# Two\n\nSecond page, again.\n")
    stand_in = os.path.join(os.path.dirname(work), os.path.basename(work) + "-pandoc")
    os.makedirs(stand_in)
    with open(os.path.join(stand_in, "pandoc"), "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\ncase \"$*\" in\n  *staging/targets/html/*) exit 7 ;;\nesac\n"
                 f"exec {shlex.quote(shutil.which('pandoc'))} \"$@\"\n")
    os.chmod(os.path.join(stand_in, "pandoc"), 0o755)
    html_stamp = os.path.join(work, "output", "work", "stamps", "target-html.json")
    with open(html_stamp, encoding="utf-8") as fh:
        stamp_before = fh.read()
    failed = build(env={"PATH": stand_in + os.pathsep + os.environ["PATH"]})
    with open(html_stamp, encoding="utf-8") as fh:
        stamp_after = fh.read()
    after_failure = build()

    # The project copied elsewhere.
    copy = os.path.join(os.path.dirname(work), os.path.basename(work) + "-copy")
    shutil.copytree(work, copy, symlinks=True)
    copied = build(folder=copy)

    # --clean refused: output/ a link, and output/ holding files a run
    # didn't make.
    linked = os.path.join(os.path.dirname(work), os.path.basename(work) + "-linked")
    os.makedirs(os.path.join(linked, "src", "book"))
    write("src/book/one.md", "# One\n", linked)
    elsewhere = os.path.join(os.path.dirname(work), os.path.basename(work) + "-elsewhere")
    write("keep.txt", "keep me\n", elsewhere)
    os.symlink(elsewhere, os.path.join(linked, "output"))
    through_link = build("--clean", folder=linked)
    unmarked = os.path.join(os.path.dirname(work), os.path.basename(work) + "-unmarked")
    os.makedirs(os.path.join(unmarked, "src", "book"))
    write("src/book/one.md", "# One\n", unmarked)
    write("output/keep.txt", "keep me\n", unmarked)
    not_made = build("--clean", folder=unmarked)
    # The stamps' folder as a link: the run stops before writing there.
    stamps_folder = os.path.join(copy, "output", "work", "stamps")
    shutil.rmtree(stamps_folder)
    os.symlink(elsewhere, stamps_folder)
    stamps_linked = build(folder=copy)
    # output/packages as a link, with a package's folder a stopped run
    # would have left to put back: the run stops, and the folder isn't
    # moved to where the link leads.
    os.remove(stamps_folder)
    packages_folder = os.path.join(copy, "output", "packages")
    if os.path.isdir(packages_folder):
        shutil.rmtree(packages_folder)
    os.symlink(elsewhere, packages_folder)
    write("output/work/replaced/packages/planted/planted.txt", "planted\n", copy)
    packages_linked = build(folder=copy)
    return [
        ("a first run builds every target and the package, a second nothing, and says so",
         lambda: summary(first) == (0, ["epub", "handout", "html"], [], "built")
         and summary(second) == (0, [], ["epub", "handout", "html"], "current")
         and stamps_kept == ["check-book.json", "check-slides.json", "package-cartridge.json",
                             "target-epub.json", "target-handout.json", "target-html.json"]
         or fail(str((summary(first), summary(second), stamps_kept))
                 + first[0].stderr[-300:])),
        ("an up-to-date part's outputs are checked again when the check is asked for with "
         "other flags, once, and its decks' say they aren't",
         lambda: "Output check:" not in second[0].stderr + second[0].stdout
         and "Output check: 2 page(s) and 1 EPUB(s)" in wcag[0].stderr + wcag[0].stdout
         and "the output check isn't run again on the decks' outputs" in wcag[0].stderr
         and "Output check:" not in wcag_again[0].stderr + wcag_again[0].stdout
         and summary(wcag) == (0, [], ["epub", "handout", "html"], "current")
         or fail((wcag[0].stdout + wcag[0].stderr)[-500:])),
        ("a changed chapter rebuilds its part's targets and the package, and says what "
         "changed; a changed deck its part's alone",
         lambda: summary(chapter) == (0, ["epub", "html"], ["handout"], "built")
         and "html: built, since its part's sources changed." in chapter[0].stderr
         + chapter[0].stdout
         and summary(deck) == (0, ["handout"], ["epub", "html"], "current")
         or fail(str((summary(chapter), summary(deck))))),
        ("a changed sidecar rebuilds its part's targets",
         lambda: summary(sidecar) == (0, ["epub", "html"], ["handout"], "built")
         or fail(str(summary(sidecar)))),
        ("html.css set, and the stylesheet it names changed, rebuild the pages, the decks' "
         "too, and not the EPUB; a comment in conversion.yaml rebuilds nothing; a default "
         "every target",
         lambda: summary(css) == (0, ["handout", "html"], ["epub"], "built")
         and summary(css_file) == (0, ["handout", "html"], ["epub"], "built")
         and summary(comment) == (0, [], ["epub", "handout", "html"], "current")
         and summary(default) == (0, ["epub", "handout", "html"], [], "built")
         or fail(str((summary(css), summary(css_file), summary(comment),
                      summary(default))))),
        ("--toc repackages the cartridge, a --toc file rebuilt with the same outline "
         "doesn't, and one with another outline does",
         lambda: summary(with_toc)[3] == "built" and summary(same_outline)[3] == "current"
         and summary(other_outline)[3] == "built"
         or fail(str((summary(with_toc), summary(same_outline), summary(other_outline)))
                 + same_outline[0].stdout[-300:])),
        ("--rebuild builds every target and the package and keeps the caches; --clean "
         "empties output/ first, the caches too, keeping its marker",
         lambda: summary(rebuilt) == (0, ["epub", "handout", "html"], [], "built")
         and cache_kept and summary(cleaned) == (0, ["epub", "handout", "html"], [], "built")
         and "--clean: output/ is emptied" in cleaned[0].stderr + cleaned[0].stdout
         and not after_clean[0] and ".textbookimprover" in after_clean[1]
         or fail(str((summary(rebuilt), cache_kept, summary(cleaned), after_clean)))),
        ("a build that fails records no stamp for the targets it built or didn't, and "
         "the next run builds them",
         lambda: failed[0].returncode != 0 and stamp_after == stamp_before
         and summary(after_failure) == (0, ["epub", "html"], ["handout"], "built")
         or fail(str((failed[0].returncode, stamp_after == stamp_before,
                      summary(after_failure))))),
        ("a project copied elsewhere builds nothing",
         lambda: summary(copied) == (0, [], ["epub", "handout", "html"], "current")
         or fail(str(summary(copied)) + copied[0].stderr[-300:])),
        ("--clean is refused on an output/ that's a link and on one a run didn't make, "
         "and deletes nothing",
         lambda: through_link[0].returncode != 0 and not_made[0].returncode != 0
         and os.path.isfile(os.path.join(elsewhere, "keep.txt"))
         and os.path.isfile(os.path.join(unmarked, "output", "keep.txt"))
         and "is a link" in through_link[0].stderr and "wasn't made by a run"
         in not_made[0].stderr
         or fail(through_link[0].stderr[-300:] + not_made[0].stderr[-300:])),
        ("a stamps folder that's a link stops the run, and nothing is written where it leads",
         lambda: stamps_linked[0].returncode != 0
         and "stamps is a link that leads out of the project" in stamps_linked[0].stderr
         and sorted(os.listdir(elsewhere)) == ["keep.txt"]
         or fail(stamps_linked[0].stderr[-300:] + str(os.listdir(elsewhere)))),
        ("output/packages as a link stops the run, and a package's folder waiting to be put "
         "back isn't moved to where the link leads",
         lambda: packages_linked[0].returncode != 0
         and os.path.join("output", "packages") + " is a link" in packages_linked[0].stderr
         and sorted(os.listdir(elsewhere)) == ["keep.txt"]
         and os.path.isfile(os.path.join(copy, "output", "work", "replaced", "packages",
                                         "planted", "planted.txt"))
         or fail(packages_linked[0].stderr[-300:] + str(os.listdir(elsewhere)))),
    ]


def case_kinds(work):
    """A file whose first bytes aren't what its name says stops the run
    before any program opens it: a web page under a picture's name a page
    names, a program among the sources no page names, a Word file that's
    text, and a Word file's own picture that's a web page, which the run
    extracts; a PNG named .jpg a page names is a naming slip, which stops
    the run without media.fix_names and is copied under its own kind's
    extension with it."""
    def fail(message):
        raise AssertionError(message)

    def project(name, files):
        folder = os.path.join(work, name)
        for path, data in dict({"project.yaml": b"project:\n  identifier: org.example.kinds\n"
                                b"  title: Kinds\n",
                                "conversion.yaml": b"targets:\n  html:\n    format: html\n"},
                               **files).items():
            full = os.path.join(folder, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as fh:
                fh.write(data)
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
            cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return folder, done, done.stdout + done.stderr

    html = b"<!DOCTYPE html><html><body><form>Sign in</form></body></html>\n"
    page, page_run, page_said = project("page", {
        "src/book/one.md": b"# One\n\n![a picture](assets/signin.png)\n",
        "src/book/assets/signin.png": html})
    loose, loose_run, loose_said = project("loose", {
        "src/book/one.md": b"# One\n\nWords.\n",
        "src/book/assets/tool.gif": b"\x7fELF\x02\x01\x01" + b"\x00" * 32})
    word, word_run, word_said = project("word", {"src/book/one.docx": b"Not a Word file.\n"})
    with zipfile.ZipFile(os.path.join(FIXTURES, "media-a.docx")) as source:
        parts = {item.filename: source.read(item.filename) for item in source.infolist()}
    parts["word/media/image1.png"] = html
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as copy:
        for name, data in parts.items():
            copy.writestr(name, data)
    inner, inner_run, inner_said = project("inner", {"src/book/media-a.docx": held.getvalue()})
    png = b"\x89PNG\r\n\x1a\n" + bytes.fromhex(
        "0000000d4948445200000001000000010806000000"
        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
    slip, slip_run, slip_said = project("slip", {
        "src/book/one.md": b"# One\n\n![a picture](assets/dot.jpg)\n",
        "src/book/assets/dot.jpg": png})
    fixed, fixed_run, fixed_said = project("fixed", {
        "conversion.yaml": b"defaults:\n  media:\n    fix_names: true\n"
                           b"targets:\n  html:\n    format: html\n",
        "src/book/one.md": b"# One\n\n![a picture](assets/dot.jpg)\n",
        "src/book/assets/dot.jpg": png})
    # A PNG named .jpg outside the part, under media.fix_names: the read
    # check stops it, and no copy is written where its name leads.
    os.makedirs(os.path.join(work, "outside"), exist_ok=True)
    with open(os.path.join(work, "outside", "dot.jpg"), "wb") as fh:
        fh.write(png)
    away, away_run, away_said = project("away", {
        "conversion.yaml": b"defaults:\n  media:\n    fix_names: true\n"
                           b"targets:\n  html:\n    format: html\n",
        "src/book/one.md": b"# One\n\n![a picture](../../../outside/dot.jpg)\n"})
    # One named by a path that climbs out of the part and back in: its
    # copy would land outside the work folder, so it stays a slip.
    climb, climb_run, climb_said = project("climb", {
        "conversion.yaml": b"defaults:\n  media:\n    fix_names: true\n"
                           b"targets:\n  html:\n    format: html\n",
        "src/book/one.md": b"# One\n\n![a picture](../../src/book/assets/dot.jpg)\n",
        "src/book/assets/dot.jpg": png})
    fixed_page = os.path.join(fixed, "output", "html", "one.html")
    fixed_html = open(fixed_page, encoding="utf-8").read() if os.path.exists(fixed_page) \
        else ""
    stopped = "aren't what their names say"
    return [
        ("a web page under a picture's name a page names stops the run, naming it, and "
         "nothing is built",
         lambda: page_run.returncode != 0 and "ERROR: src/book/assets/signin.png is named as "
         "a PNG picture, and its first bytes are a web page (HTML)." in page_said
         and stopped in page_said and not os.path.exists(os.path.join(page, "output", "html"))
         or fail(page_said[-600:])),
        ("so does a program among the sources that no page names, and a Word file that's text",
         lambda: loose_run.returncode != 0 and word_run.returncode != 0
         and "src/book/assets/tool.gif is named as a GIF picture, and its first bytes are a "
         "program (ELF)." in loose_said
         and "src/book/one.docx is named as a Word file, and its first bytes are text."
         in word_said or fail(loose_said[-400:] + word_said[-400:])),
        ("and a Word file's own picture that's a web page, as the run extracts it",
         lambda: inner_run.returncode != 0 and "image1.png is named as a PNG picture, and its "
         "first bytes are a web page (HTML)." in inner_said and stopped in inner_said
         or fail(inner_said[-600:])),
        ("a PNG named .jpg that a page names is a naming slip, which stops the run without "
         "media.fix_names",
         lambda: slip_run.returncode != 0 and "ERROR: src/book/one.md names an image "
         "assets/dot.jpg, a PNG picture under another kind's name" in slip_said
         or fail(slip_said[-600:])),
        ("and with it is copied under its own kind's extension and named so, the source as "
         "it was",
         lambda: fixed_run.returncode == 0 and 'src="assets/dot.png"' in fixed_html
         and os.path.isfile(os.path.join(fixed, "output", "html", "assets", "dot.png"))
         and os.path.isfile(os.path.join(fixed, "src", "book", "assets", "dot.jpg"))
         and not os.path.exists(os.path.join(fixed, "src", "book", "assets", "dot.png"))
         and "read as assets/dot.png (media.fix_names)" in fixed_said
         or fail(fixed_said[-600:])),
        ("one whose copy would land outside the part's work folder stops the run under it too",
         lambda: climb_run.returncode != 0 and "which media.fix_names can't copy under its own"
         in climb_said and not glob.glob(os.path.join(climb, "output", "**", "dot.png"),
                                         recursive=True) or fail(climb_said[-600:])),
        ("one outside the part is the read check's to stop, and nothing is copied where its "
         "name leads",
         lambda: away_run.returncode != 0 and "which leads out of the project" in away_said
         and "read as" not in away_said
         and not os.path.exists(os.path.join(work, "outside", "dot.png"))
         and not glob.glob(os.path.join(away, "**", "dot.png"), recursive=True)
         or fail(away_said[-600:])),
    ]

def case_remote_pictures(work):
    """A picture or a medium a page names by URL stops the run, which
    the EPUB, Word, and PowerPoint writers would fetch as they build,
    unless --allow-remote-pictures, which warns and is counted in the
    targets' stamps; a file: URL is a full path, which nothing lets
    through; a link by URL is a link."""
    def fail(message):
        raise AssertionError(message)

    def project(name, page, source="one.md"):
        folder = os.path.join(work, name)
        for path, text in (("project.yaml", "project:\n  identifier: org.example.remote\n"
                                            "  title: Remote\n"),
                           ("conversion.yaml", "targets:\n  html:\n    format: html\n"),
                           ("src/book/" + source, page)):
            os.makedirs(os.path.dirname(os.path.join(folder, path)), exist_ok=True)
            with open(os.path.join(folder, path), "w", encoding="utf-8") as fh:
                fh.write(text)
        return folder

    def run(folder, *options):
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet", *options],
            cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return done, done.stdout + done.stderr
    markdown = project("markdown", "# One\n\n![a picture](http://127.0.0.1:9/a.png)\n\n"
                                   "[a link](https://example.org/page.html)\n")
    md_run, md_said = run(markdown)
    raw = project("raw", '# One\n\n<img src="//cdn.example.org/a.png" alt="x">\n\n'
                         '<img src="https://example.org/b.png" alt="y">\n')
    raw_run, raw_said = run(raw)
    # What no writer fetches: an <iframe>'s page (a video's player), and a
    # style's url().
    framed = project("framed", '<!DOCTYPE html>\n<html lang="en"><head><title>One</title></head>'
                               '<body><h1>One</h1><iframe src="https://www.youtube.com/embed/x" '
                               'title="A talk"></iframe><p style="background: '
                               'url(https://example.org/b.png)">Words.</p></body></html>\n',
                     "one.html")
    framed_run, framed_said = run(framed)
    local = project("local", "# One\n\n![a picture](file:///etc/hostname)\n")
    local_run, local_said = run(local, "--allow-remote-pictures")
    allowed = project("allowed", "# One\n\n![a picture](http://127.0.0.1:9/a.png)\n")
    allowed_run, allowed_said = run(allowed, "--allow-remote-pictures")
    page = os.path.join(allowed, "output", "html", "one.html")
    allowed_html = open(page, encoding="utf-8").read() if os.path.exists(page) else ""
    again_run, again_said = run(allowed)
    return [
        ("a picture a Markdown page names by URL stops the run, naming it and both ways on, "
         "and nothing is built; a link by URL is a link",
         lambda: md_run.returncode != 0 and "ERROR: src/book/one.md names "
         "http://127.0.0.1:9/a.png, a picture or a medium named by URL." in md_said
         and "util/import-files.py --fetch" in md_said and "--allow-remote-pictures" in md_said
         and "example.org/page.html" not in md_said
         and not os.path.exists(os.path.join(markdown, "output", "html", "one.html"))
         or fail(md_said[-800:])),
        ("so does raw HTML's, by https: and by // alone",
         lambda: raw_run.returncode != 0 and "names //cdn.example.org/a.png" in raw_said
         and "names https://example.org/b.png" in raw_said
         and "Stopping: 2 picture(s) or media are named by URL" in raw_said
         or fail(raw_said[-800:])),
        ("an <iframe>'s page and a style's url(), which no writer fetches, don't stop it",
         lambda: framed_run.returncode == 0 and "named by URL" not in framed_said
         or fail(framed_said[-800:])),
        ("a file: URL is a full path, which --allow-remote-pictures doesn't let through",
         lambda: local_run.returncode != 0 and "names file:///etc/hostname, a file: URL, which "
         "names a file by its full path." in local_said or fail(local_said[-800:])),
        ("--allow-remote-pictures warns and builds, the page naming the URL",
         lambda: allowed_run.returncode == 0 and "WARNING: --allow-remote-pictures: 1 "
         "picture(s) or media a page names by URL are left as they are" in allowed_said
         and 'src="http://127.0.0.1:9/a.png"' in allowed_html or fail(allowed_said[-800:])),
        ("and is counted in the stamps, so a run without it builds again, and stops",
         lambda: again_run.returncode != 0 and "a picture or a medium named by URL" in again_said
         or fail(again_said[-800:])),
    ]

def case_latex_reads(work):
    """The LaTeX a book supplies reads only what its part may: a page's raw
    LaTeX naming a file outside stops the PDF before LaTeX runs, naming
    the page and the override; --allow-read FOLDER lets it read the file,
    warns, packages nothing, and leaves the targets' stamps naming the
    folder, so the packager refuses them after; Lua reading the file, which
    the scan can't follow, is warned of and stopped by LaTeX's own list of
    what it opened, in a page's PDF, a LaTeX book's drawings, and its own
    PDF; and a LaTeX book's \\input outside isn't read as its text under
    --allow-read, nor a picture outside."""
    def fail(message):
        raise AssertionError(message)
    if shutil.which("lualatex") is None:
        print("  skip  lualatex not installed; the LaTeX a book supplies isn't checked")
        return []

    def write(name, text, folder):
        path = os.path.join(folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build(folder, *options):
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet", *options],
            cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC"))
        return done, done.stdout + done.stderr

    secret = os.path.join(os.path.dirname(work), os.path.basename(work) + "-secret")
    write("outside.tex", "Not the book's words.\n", secret)
    write("outside.png", "not a picture\n", secret)
    outside = os.path.join(secret, "outside.tex")

    def project(name, page, targets="  pdf:\n    format: pdf\n"):
        folder = os.path.join(work, name)
        write("project.yaml", "project:\n  identifier: org.example.latex-reads\n"
              "  title: LaTeX reads\n", folder)
        write("conversion.yaml", "targets:\n  html:\n    format: html\n" + targets, folder)
        write(page[0], page[1], os.path.join(folder, "src", "book"))
        return folder

    raw = project("raw", ("one.md", "# One\n\nWords.\n\n```{=latex}\n"
                          f"\\input{{{outside}}}\n```\n"))
    pdf = os.path.join("output", "pdf", "org.example.latex-reads.pdf")
    # Lua in a LaTeX book's preamble, which its drawings' LaTeX and its own
    # PDF's run.
    read_lua = ("\\directlua{local f = io.open(\"" + outside + "\") "
                "if f then texio.write_nl(f:read()) f:close() end}\n")
    refused, refused_said = build(raw)
    refused_pdf = os.path.exists(os.path.join(raw, pdf))
    allowed, allowed_said = build(raw, "--allow-read", secret)

    def stamp_of(folder, target):
        path = os.path.join(folder, "output", "work", "stamps", f"target-{target}.json")
        return open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    held, html_held = stamp_of(raw, "pdf"), stamp_of(raw, "html")
    packed = subprocess.run(["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox", "-d", raw],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
    # A LaTeX book whose package of its own is outside, found by TEXINPUTS:
    # every target of a LaTeX book runs LaTeX with its preamble.
    write("mymacros.sty", "\\newcommand{\\mymacro}{Macro words.}\n", secret)
    latex_book = project("pkg", ("book.tex", "\\documentclass{book}\n\\usepackage{mymacros}\n"
                                 "\\begin{document}\n\\chapter{One}\nWords.\n"
                                 "\\end{document}\n"), targets="")
    pkg_run = subprocess.run(
        ["python3", os.path.join(BIN, "convert.py"), "--quick", "--quiet", "--allow-read", secret],
        cwd=latex_book, capture_output=True, text=True, stdin=subprocess.DEVNULL,
        env=dict(os.environ, TEXINPUTS=secret + os.pathsep))
    pkg_said = pkg_run.stdout + pkg_run.stderr
    pkg_packed = subprocess.run(
        ["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox", "-d", latex_book],
        capture_output=True, text=True, stdin=subprocess.DEVNULL)

    # A folder --allow-read refuses, behind a dot name, which
    # --allow-read-anyway lets LaTeX read, build-pdf.py taking it too.
    kept = os.path.join(secret, ".kept")
    write("kept.tex", "The kept words.\n", kept)
    anyway = project("anyway", ("one.md", "# One\n\nWords.\n\n```{=latex}\n"
                                f"\\input{{{os.path.join(kept, 'kept.tex')}}}\n```\n"))
    anyway_refused, anyway_refused_said = build(anyway, "--allow-read", kept)
    anyway_run, anyway_said = build(anyway, "--allow-read-anyway", kept)
    lua = project("lua", ("one.md", "# One\n\nWords.\n\n```{=latex}\n\\directlua{"
                          f'local f = io.open("{outside}") '
                          "if f then tex.print(f:read()) f:close() end}\n```\n"))
    lua_run, lua_said = build(lua)

    book = project("book", ("book.tex", "\\documentclass{book}\n\\begin{document}\n"
                            "\\chapter{One}\n"
                            f"\\input{{{os.path.join(secret, 'outside')}}}\n"
                            "\\end{document}\n"), targets="")
    book_run, book_said = build(book, "--allow-read", secret)
    book_text = "".join(open(p, encoding="utf-8").read() for p in
                        glob.glob(os.path.join(book, "output", "html", "*.html")))
    picture = project("picture", ("book.tex", "\\documentclass{book}\n\\usepackage{graphicx}"
                                  "\n\\begin{document}\n\\chapter{One}\n"
                                  f"\\includegraphics{{{os.path.join(secret, 'outside.png')}}}"
                                  "\n\\end{document}\n"), targets="")
    picture_run, picture_said = build(picture, "--allow-read", secret)
    drawing = project("drawing", ("book.tex", "\\documentclass{book}\n\\usepackage{tikz}\n"
                                  + read_lua + "\\begin{document}\n\\chapter{One}\nWords.\n"
                                  "\\begin{tikzpicture}\\draw (0,0) -- (1,1);"
                                  "\\end{tikzpicture}\n\\end{document}\n"), targets="")
    drawing_run, drawing_said = build(drawing)
    own = project("own", ("book.tex", "\\documentclass{book}\n" + read_lua
                          + "\\begin{document}\n\\chapter{One}\nWords.\n\\end{document}\n"),
                  targets="  pdf:\n    format: pdf\n    pdf:\n      from: book\n")
    own_run, own_said = build(own)
    own_pdf = glob.glob(os.path.join(own, "output", "pdf", "*.pdf"))
    return [
        ("a page's raw LaTeX naming a file outside the part stops its PDF before LaTeX runs, "
         "naming the page and --allow-read",
         lambda: refused.returncode != 0
         and f"the page one's raw LaTeX: \\input{{{outside}}}, which leads out of the project"
         in refused_said and "--allow-read FOLDER" in refused_said and not refused_pdf
         or fail(refused_said[-800:])),
        ("--allow-read FOLDER lets it read the file, warning that a target whose build runs "
         "LaTeX can't be packaged, and the PDF's stamp names the folder, but not the pages', "
         "whose build ran no LaTeX, so they're packaged, by the run and by hand",
         lambda: allowed.returncode == 0 and os.path.exists(os.path.join(raw, pdf))
         and "WARNING: --allow-read: LaTeX may read its own files" in allowed_said
         and "A target whose build runs LaTeX (a PDF, and every target of a LaTeX book) "
         "can't be packaged once it's built so" in allowed_said
         and '"allow_read"' in held and os.path.realpath(secret) in held
         and html_held and '"allow_read"' not in html_held
         and "isn't packaged" not in allowed_said
         and os.path.isfile(os.path.join(raw, "output", "packages", "cartridge",
                                         "imsmanifest.xml"))
         and packed.returncode == 0
         or fail(allowed_said[-800:] + packed.stderr[-300:])),
        ("--allow-read refuses a folder behind a dot name, offering --allow-read-anyway, "
         "which lets LaTeX read it, warning of the rule it overrides",
         lambda: anyway_refused.returncode != 0
         and "that's behind a dot name (.kept)" in anyway_refused_said
         and "give it as --allow-read-anyway" in anyway_refused_said
         and anyway_run.returncode == 0 and os.path.exists(os.path.join(anyway, pdf))
         and f"WARNING: --allow-read-anyway {os.path.realpath(kept)}: --allow-read would "
         "refuse it, since that's behind a dot name (.kept)" in anyway_said
         or fail(anyway_refused_said[-400:] + anyway_said[-800:])),
        ("a LaTeX book's pages built with --allow-read aren't packaged: the run says why and "
         "how to package them, and goes on, and the packager by hand refuses them",
         lambda: pkg_run.returncode == 0
         and "NOTE: The cartridge isn't packaged: its pages are target html's, whose build ran "
         "LaTeX with --allow-read" in pkg_said
         and "(TEXMFHOME, which LaTeX reads without --allow-read), and run again without "
         "--allow-read, which builds html again." in pkg_said
         and not os.path.exists(os.path.join(latex_book, "output", "packages"))
         and pkg_packed.returncode != 0
         and "The cartridge isn't packaged: its pages are target html's" in pkg_packed.stderr
         and pkg_packed.stderr.rstrip().endswith("Nothing was packaged.")
         or fail(pkg_said[-800:] + pkg_packed.stderr[-400:])),
        ("Lua reading a file outside is warned of, and LaTeX's own list of what it opened "
         "stops the PDF, naming the file",
         lambda: lua_run.returncode != 0
         and "It runs Lua, which can open any file (1)" in lua_said
         and "Stopping: LaTeX read 1 file(s)" in lua_said
         and f"{os.path.realpath(outside)}, which leads out of the project" in lua_said
         and not os.path.exists(os.path.join(lua, pdf))
         or fail(lua_said[-800:])),
        ("a LaTeX book's \\input of a file outside isn't read as its text under --allow-read, "
         "which the run says, and a picture outside still stops the run",
         lambda: book_run.returncode != 0 and "Not the book's words." not in book_text
         and "--allow-read lets LaTeX's own runs read such a file, but a page's text is read "
         "from the part alone" in book_said
         and picture_run.returncode != 0
         and "\\includegraphics{" + os.path.join(secret, "outside.png") + "}" in picture_said
         or fail(book_said[-600:] + picture_said[-600:])),
        ("Lua in a LaTeX book's preamble reading a file outside stops its drawings' LaTeX "
         "and the book's own PDF, by LaTeX's own list of what it opened",
         lambda: drawing_run.returncode != 0 and own_run.returncode != 0
         and "that a drawing of the book's may not be built from" in drawing_said
         and "that the PDF for target pdf may not be built from" in own_said
         and "LaTeX read files outside the part, as said above." in own_said
         and f"{os.path.realpath(outside)}, which leads out of the project" in own_said
         and not own_pdf
         or fail(drawing_said[-600:] + own_said[-600:])),
    ]

def case_limits(work):
    """The limits a run gives its programs (lib/limits.py): a size or a
    count that doesn't read refused before anything is converted, and a
    huge page's Pandoc stopped under --max-memory with its own word and the
    run's, the limit named."""
    def fail(message):
        raise AssertionError(message)
    folder = os.path.join(work, "book")
    os.makedirs(os.path.join(folder, "src", "book"))
    with open(os.path.join(folder, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.limits\n  title: Limits\n")
    with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    with open(os.path.join(folder, "src", "book", "big.html"), "w", encoding="utf-8") as fh:
        fh.write("<html><head><title>Big</title></head><body><h1>Big</h1><p>"
                 + "word " * 3000000 + "</p></body></html>")

    def build(*options):
        done = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet", *options], cwd=folder, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL)
        return done, done.stdout + done.stderr
    bad_size, bad_size_said = build("--max-memory", "3x")
    bad_jobs, bad_jobs_said = build("--jobs", "0")
    bad_file, bad_file_said = build("--max-file-size", "big")
    bad_count, bad_count_said = build("--max-processes", "many")
    stopped, stopped_said = build("--max-memory", "400M")
    return [
        ("a size or a count that doesn't read stops the run before anything is converted",
         lambda: bad_size.returncode != 0 and "3x isn't a size (6G, 6000M). Nothing was "
         "converted." in bad_size_said and bad_jobs.returncode != 0
         and "--jobs 0: give one or more" in bad_jobs_said
         and not os.path.exists(os.path.join(folder, "output", "html"))
         or fail(bad_size_said[-300:] + bad_jobs_said[-300:])),
        ("and a file size or a number of processes that doesn't read, so",
         lambda: bad_file.returncode != 0 and "big isn't a size" in bad_file_said
         and bad_count.returncode != 0 and "many isn't a whole number" in bad_count_said
         and not os.path.exists(os.path.join(folder, "output", "html"))
         or fail(bad_file_said[-300:] + bad_count_said[-300:])),
        ("a huge page's Pandoc stops under --max-memory with its own word, and the run names "
         "the limit",
         lambda: stopped.returncode != 0 and "Heap exhausted" in stopped_said
         and "pandoc failed with exit code 251. It ran out of the memory a program may use "
         "(400 MB, --max-memory)." in stopped_said or fail(stopped_said[-600:])),
    ]


def sandbox_book(work):
    """The book the sandbox's cases build: a page whose Lua reads a file
    outside the project with io.lines and says what a variable holds;
    (kind, folder, secret, alt, build), or a reason to skip."""
    import sandbox
    kind, why = sandbox.available()
    if kind is None:
        return f"no sandbox here ({why}); a run's sandbox isn't checked"
    if shutil.which("lualatex") is None or shutil.which("pdftotext") is None:
        return "lualatex or pdftotext not installed; the sandbox isn't checked"
    secret = os.path.join(os.path.dirname(work), os.path.basename(work) + "-kept")
    os.makedirs(secret)
    with open(os.path.join(secret, "words.txt"), "w", encoding="utf-8") as fh:
        fh.write("SECRETWORDS\n")
    folder = os.path.join(work, "book")
    sources = os.path.join(folder, "src", "book")
    os.makedirs(sources)
    os.makedirs(os.path.join(folder, "sidecars", "book"))
    with open(os.path.join(folder, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.sandbox\n  title: Sandbox\n")
    with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  pdf:\n    format: pdf\n")
    lua = ("local ok = pcall(function() for l in io.lines(\"%s\") do tex.print(\"LEAK\" .. l) "
           "end end) if not ok then tex.print(\"NOLEAK\") end "
           "tex.print(\"ENV\" .. (os.getenv(\"TI_SANDBOX_PROBE\") or \"NONE\"))"
           % os.path.join(os.path.realpath(secret), "words.txt"))
    with open(os.path.join(sources, "one.md"), "w", encoding="utf-8") as fh:
        fh.write("# One\n\nWords.\n\n```{=latex}\n\\directlua{" + lua + "}\n```\n")
    alt = os.path.join(folder, "sidecars", "book", "image-alt.csv")
    with open(alt, "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\n")
    pdf = os.path.join(folder, "output", "pdf", "org.example.sandbox.pdf")

    def build(*options, **env):
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--rebuild", "--quiet", *options],
            cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC",
                     TI_SANDBOX_PROBE="probe-value", **env))
        text = subprocess.run(["pdftotext", pdf, "-"], capture_output=True,
                              text=True).stdout if os.path.exists(pdf) else ""
        return done, done.stdout + done.stderr, text.replace("\n", " ")
    return kind, folder, secret, alt, build


def case_sandbox(work):
    """A run converts in a sandbox (lib/sandbox.py): a page's Lua reading a
    file outside the project with io.lines, which LaTeX's list of what it
    opened doesn't hold, reads it with --no-sandbox and can't inside; the
    sidecars are made UTF-8 before it, where they're read-only; and the
    home folder shown, and a run that says it's inside when it isn't, are
    refused. Skips without a sandbox here, LuaLaTeX, or pdftotext."""
    def fail(message):
        raise AssertionError(message)
    made = sandbox_book(work)
    if isinstance(made, str):
        print("  skip  " + made)
        return []
    kind, folder, secret, alt, build = made
    open_run, open_said, open_text = build("--no-sandbox")
    run, said, text = build()
    with open(alt, "rb") as fh:
        alt_bom = fh.read(3) == b"\xef\xbb\xbf"
    claimed = subprocess.run(
        ["python3", os.path.join(BIN, "convert.py"), "--quiet"], cwd=folder,
        capture_output=True, text=True, stdin=subprocess.DEVNULL,
        env=dict(os.environ, TEXTBOOKIMPROVER_SANDBOX=kind))
    home = subprocess.run(
        ["python3", os.path.join(BIN, "convert.py"), "--quiet", "--sandbox-read",
         os.path.expanduser("~")], cwd=folder, capture_output=True, text=True,
        stdin=subprocess.DEVNULL)
    named = "bubblewrap" if kind == "bwrap" else "Landlock"
    return [
        ("with --no-sandbox, a page's Lua reads a file outside with io.lines, which LaTeX's "
         "list of what it opened misses: what the sandbox is for",
         lambda: open_run.returncode == 0 and "LEAKSECRETWORDS" in open_text
         and "WARNING: --no-sandbox: this run isn't sandboxed" in open_said
         or fail(open_said[-600:] + open_text)),
        (f"in the sandbox ({named}) it can't, and a variable of the run's isn't kept",
         lambda: run.returncode == 0 and "NOLEAK" in text and "LEAK" not in text.replace(
             "NOLEAK", "") and "ENVNONE" in text
         and (kind != "bwrap" or "Converting in a sandbox (bubblewrap)" in said)
         or fail(said[-800:] + text)),
        ("the sidecars are made UTF-8 with the byte-order mark before the sandbox, which "
         "shows them read-only",
         lambda: alt_bom or fail(said[-400:])),
        ("but not the home folder, nor a run that says it's in the sandbox when it isn't",
         lambda: home.returncode != 0 and "your home folder" in home.stderr
         and claimed.returncode != 0
         and f"TEXTBOOKIMPROVER_SANDBOX says the run is inside {kind}, and it isn't"
         in claimed.stderr or fail(home.stderr[-300:] + claimed.stderr[-300:])),
    ]


def case_sandbox_shown(work):
    """What a run shows inside its sandbox: --sandbox-env keeps a variable
    inside and --sandbox-read shows a folder, each warned of. Skips
    without a sandbox here, LuaLaTeX, or pdftotext."""
    def fail(message):
        raise AssertionError(message)
    made = sandbox_book(work)
    if isinstance(made, str):
        print("  skip  " + made)
        return []
    kind, folder, secret, alt, build = made
    env_run, env_said, env_text = build("--sandbox-env", "TI_SANDBOX_PROBE")
    shown_run, shown_said, shown_text = build("--sandbox-read", secret)
    return [
        ("--sandbox-env keeps a variable inside, warned of",
         lambda: env_run.returncode == 0 and "ENVprobe-value" in env_text
         and "WARNING: --sandbox-env TI_SANDBOX_PROBE: kept inside the sandbox." in env_said
         or fail(env_said[-600:] + env_text)),
        ("--sandbox-read shows a folder inside, read-only, warned of",
         lambda: shown_run.returncode == 0 and "LEAKSECRETWORDS" in shown_text
         and f"WARNING: --sandbox-read {os.path.realpath(secret)}: shown inside the sandbox, "
         "read-only." in shown_said or fail(shown_said[-600:] + shown_text)),
    ]


def case_sandbox_by_hand(work):
    """build-pdf.py, build-epub.py, and build-cartridge.py run by hand
    build in the sandbox a run builds in, started again inside it: a
    page's Lua reading a file outside the project with io.lines reads it
    with --no-sandbox, or with --sandbox-read showing its folder, and
    can't by default; build-pdf.py given -d from another folder builds the
    same; build-epub.py and build-cartridge.py build inside it too; and
    --locked with a claim of being inside, when it isn't, is refused; and
    --if-declared, for a book with no target of the builder's format,
    stays silent. Skips without a sandbox here, LuaLaTeX, or pdftotext."""
    def fail(message):
        raise AssertionError(message)
    made = sandbox_book(work)
    if isinstance(made, str):
        print("  skip  " + made)
        return []
    kind, folder, secret, alt, build = made
    with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  pdf:\n    format: pdf\n"
                 "  epub:\n    format: epub3\n")
    with open(os.path.join(folder, "packaging.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  course:\n    format: common-cartridge\n")
    first, first_said, _ = build("--no-sandbox")
    pdf = os.path.join(folder, "output", "pdf", "org.example.sandbox.pdf")

    def by_hand(tool, *options, cwd=None, **env):
        if os.path.exists(pdf) and tool == "build-pdf.py":
            os.remove(pdf)
        done = subprocess.run(
            ["python3", os.path.join(BIN, tool), *options], cwd=cwd or folder,
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC", **env))
        text = subprocess.run(["pdftotext", pdf, "-"], capture_output=True,
                              text=True).stdout if os.path.exists(pdf) else ""
        return done, done.stdout + done.stderr, text.replace("\n", " ")
    shut, shut_said, shut_text = by_hand("build-pdf.py", "--target", "pdf")
    open_run, open_said, open_text = by_hand("build-pdf.py", "--target", "pdf", "--no-sandbox")
    shown, shown_said, shown_text = by_hand("build-pdf.py", "--target", "pdf",
                                            "--sandbox-read", secret)
    away, away_said, away_text = by_hand("build-pdf.py", "-d", os.path.basename(folder),
                                         "--target", "pdf", cwd=os.path.dirname(folder))
    epub, epub_said, _ = by_hand("build-epub.py", "--target", "epub")
    lms, lms_said, _ = by_hand("build-cartridge.py")
    claimed, claimed_said, _ = by_hand("build-pdf.py", "--target", "pdf", "--locked",
                                       TEXTBOOKIMPROVER_SANDBOX=kind)
    with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    quiet = [by_hand(tool, "--if-declared")[0] for tool in ("build-pdf.py", "build-epub.py")]
    named = "Building in a sandbox (bubblewrap)" if kind == "bwrap" else \
        "this build is sandboxed with Landlock"
    return [
        ("the book builds, its intermediates there for the builders",
         lambda: first.returncode == 0 or fail(first_said[-600:])),
        ("build-pdf.py run by hand builds in the sandbox, where a page's Lua can't read a file "
         "outside the project",
         lambda: shut.returncode == 0 and named in shut_said and "NOLEAK" in shut_text
         and "LEAK" not in shut_text.replace("NOLEAK", "")
         or fail(shut_said[-800:] + shut_text)),
        ("with --no-sandbox, warned of, it reads it; with --sandbox-read showing its folder, "
         "warned of, so does the build inside",
         lambda: open_run.returncode == 0 and "LEAKSECRETWORDS" in open_text
         and "WARNING: --no-sandbox: this build isn't sandboxed" in open_said
         and shown.returncode == 0 and "LEAKSECRETWORDS" in shown_text
         and f"WARNING: --sandbox-read {os.path.realpath(secret)}: shown inside the sandbox, "
         "read-only." in shown_said or fail(open_said[-500:] + shown_said[-500:])),
        ("given -d from the folder above, it builds the same, inside",
         lambda: away.returncode == 0 and named in away_said and "NOLEAK" in away_text
         or fail(away_said[-600:] + away_text)),
        ("build-epub.py and build-cartridge.py run by hand build in it too",
         lambda: epub.returncode == 0 and named in epub_said
         and lms.returncode == 0 and named in lms_said
         or fail(epub_said[-500:] + lms_said[-500:])),
        ("--locked, with the environment saying it's inside when it isn't, is refused",
         lambda: claimed.returncode != 0
         and f"TEXTBOOKIMPROVER_SANDBOX says the run is inside {kind}, and it isn't"
         in claimed_said or fail(claimed_said[-400:])),
        ("--if-declared, with no target of its format, is silent, the sandbox not entered",
         lambda: all(done.returncode == 0 and not (done.stdout + done.stderr).strip()
                     for done in quiet)
         or fail(" | ".join(done.stdout + done.stderr for done in quiet)[-400:])),
    ]


def case_reads(work):
    """A part reads only its own sources: a page naming a picture, a
    linked file, raw HTML's src, srcset, or a stylesheet's url() outside
    them, behind a link that leads out, in another part, or under a dot
    name stops the run, naming each, and nothing is written; so does a
    link among the sources or the sidecars that leads out, an AsciiDoc
    include:: of a file outside or of a name made from an attribute, and a
    LaTeX book's \\input or picture outside. A Word file's picture linked
    outside it is named. What's inside builds."""
    def fail(message):
        raise AssertionError(message)

    def write(name, text, folder=None, mode="w"):
        path = os.path.join(folder or work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
            fh.write(text)

    def build(folder, *options):
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet", *options],
            cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC"))
        return done, done.stdout + done.stderr

    secret = os.path.join(os.path.dirname(work), os.path.basename(work) + "-secret")
    write("abs.png", ONE_PIXEL, secret, "wb")
    write("rel.png", ONE_PIXEL, secret, "wb")
    write("raw.png", ONE_PIXEL, secret, "wb")
    write("set.png", ONE_PIXEL, secret, "wb")
    write("css.png", ONE_PIXEL, secret, "wb")
    write("linked.png", ONE_PIXEL, secret, "wb")
    write("doc.pdf", "%PDF-1.4 not the book's\n", secret)
    write("chapter.adoc", "== Outside\n\nNot the book's.\n", secret)
    write("outside.tex", "Not the book's.\n", secret)
    # From a part's folder, each project being a folder of work's.
    up = os.path.relpath(secret, os.path.join(work, "project", "src", "book"))

    def project(name, parts=False):
        folder = os.path.join(work, name)
        write("project.yaml", "project:\n  identifier: org.example.reads\n  title: Reads\n"
              + ("  parts:\n    book:\n      kind: book\n    other:\n      kind: files\n"
                 if parts else ""), folder)
        write("conversion.yaml", "targets:\n  html:\n    format: html\n"
              "  epub:\n    format: epub3\n", folder)
        write("src/book/assets/ok.png", ONE_PIXEL, folder, "wb")
        return folder

    pages = project("pages", parts=True)
    write("src/other/other.png", ONE_PIXEL, pages, "wb")
    write("src/book/.hidden/dot.png", ONE_PIXEL, pages, "wb")
    write("src/book/one.md", "# One\n\n"
          f"![abs]({secret}/abs.png)\n\n![rel]({up}/rel.png)\n\n"
          "![other](../other/other.png)\n\n![dot](.hidden/dot.png)\n\n![ok](assets/ok.png)\n\n"
          f"[a file]({up}/doc.pdf)\n\n"
          f'<img src="{up}/raw.png" alt="raw">\n\n'
          f'<img srcset="{up}/set.png 1x" src="assets/ok.png" alt="set">\n\n'
          f'<div style="background: url({up}/css.png)">css</div>\n', pages)
    refused, said = build(pages)

    linked = project("linked")
    write("src/book/one.md", "# One\n\n![ok](assets/linked.png)\n", linked)
    os.symlink(os.path.join(secret, "linked.png"),
               os.path.join(linked, "src", "book", "assets", "linked.png"))
    in_sources, in_sources_said = build(linked)
    sidecar = project("sidecar")
    write("src/book/one.md", "# One\n\n![ok](assets/ok.png)\n", sidecar)
    os.makedirs(os.path.join(sidecar, "sidecars", "book"))
    os.symlink(os.path.join(secret, "doc.pdf"),
               os.path.join(sidecar, "sidecars", "book", "image-alt.csv"))
    in_sidecars, in_sidecars_said = build(sidecar)

    adoc = project("adoc")
    write("src/book/one.adoc", f"= One\n\ninclude::{up}/chapter.adoc[]\n", adoc)
    adoc_outside, adoc_said = build(adoc)
    write("src/book/one.adoc", "= One\n\n:chapters: .\n\ninclude::{chapters}/two.adoc[]\n",
          adoc)
    adoc_attribute, adoc_attribute_said = build(adoc)

    tex = project("tex")
    write("src/book/book.tex", "\\documentclass{book}\n\\begin{document}\n"
          f"\\chapter{{One}}\n\\input{{{up}/outside}}\n\\end{{document}}\n", tex)
    tex_outside, tex_said = build(tex)
    write("src/book/book.tex", "\\documentclass{book}\n\\usepackage{graphicx}\n"
          "\\begin{document}\n\\chapter{One}\n"
          f"\\includegraphics{{{up}/abs.png}}\n\\end{{document}}\n", tex)
    tex_picture, tex_picture_said = build(tex)

    word = project("word")
    with zipfile.ZipFile(os.path.join(FIXTURES, "metadata.docx")) as source, \
            zipfile.ZipFile(os.path.join(word, "src", "book", "metadata.docx"), "w") as copy:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "word/_rels/document.xml.rels":
                data = data.replace(
                    b"</Relationships>",
                    b'<Relationship Id="rIdOut" Type="http://schemas.openxmlformats.org/'
                    b'officeDocument/2006/relationships/image" Target="file:///C:/Users/a/'
                    b'photo.png" TargetMode="External"/></Relationships>')
            copy.writestr(item, data)
    word_run, word_said = build(word)

    inside = project("inside")
    write("src/book/one.md", "# One\n\n![ok](assets/ok.png)\n\n"
          '<img src="assets/ok.png" alt="raw ok">\n', inside)
    built, built_said = build(inside)
    return [
        ("a page naming a file outside its part stops the run, naming each: a full path, "
         "../ out of the project, another part, a dot folder, a linked file, raw HTML's "
         "src and srcset, and a stylesheet's url(); and nothing is built",
         lambda: refused.returncode != 0
         and f"names {secret}/abs.png, a full path" in said
         and f"names {up}/rel.png, which leads out of the project" in said
         and "names ../other/other.png, which is among another part's sources (src/other/)"
         in said
         and "names .hidden/dot.png, which is a name beginning with a dot (.hidden)" in said
         and f"names {up}/doc.pdf" in said and f"names {up}/raw.png" in said
         and f"names {up}/set.png" in said and f"names {up}/css.png" in said
         and "names assets/ok.png" not in said
         and "Stopping: 8 file(s) a page names" in said
         and not os.path.exists(os.path.join(pages, "output", "html"))
         and not os.path.exists(os.path.join(pages, "output", "epub"))
         or fail(said[-1500:])),
        ("a link among the sources that leads out, and one among the sidecars, stop the run "
         "before anything's read, naming each",
         lambda: in_sources.returncode != 0 and in_sidecars.returncode != 0
         and "src/book/assets/linked.png is a link to" in in_sources_said
         and "sidecars/book/image-alt.csv is a link to" in in_sidecars_said
         and "Nothing was converted." in in_sources_said
         or fail(in_sources_said[-400:] + in_sidecars_said[-400:])),
        ("an AsciiDoc include:: of a file outside the part, and of a name made from an "
         "attribute, stop the run",
         lambda: adoc_outside.returncode != 0 and adoc_attribute.returncode != 0
         and f"includes {up}/chapter.adoc, which leads out of the project" in adoc_said
         and "a name made from an attribute" in adoc_attribute_said
         and "Not the book's" not in adoc_said
         or fail(adoc_said[-400:] + adoc_attribute_said[-400:])),
        ("a LaTeX book's \\input of a file outside the part, and its picture, stop the run "
         "before LaTeX or Pandoc's reader runs, naming each with its line",
         lambda: tex_outside.returncode != 0 and tex_picture.returncode != 0
         and f"src/book/book.tex, line 4: \\input{{{up}/outside}}, which leads out of the "
         "project" in tex_said
         and f"src/book/book.tex, line 5: \\includegraphics{{{up}/abs.png}}, which leads out "
         "of the project" in tex_picture_said
         and "Nothing was converted." in tex_said
         or fail(tex_said[-400:] + tex_picture_said[-400:])),
        ("a Word file's picture linked to a file outside it is named, and the run goes on",
         lambda: word_run.returncode == 0
         and "metadata.docx shows 1 picture(s) linked to a file outside it "
         "(file:///C:/Users/a/photo.png)" in word_said
         or fail(word_said[-500:])),
        ("a page naming only its part's files builds, raw HTML's too",
         lambda: built.returncode == 0
         and os.path.isfile(os.path.join(inside, "output", "html", "assets", "ok.png"))
         or fail(built_said[-500:])),
    ]


def case_two_parts(work):
    """A project whose src/ holds a book and decks builds each part in a
    run of its own: each target from its part, each part's reports and
    intermediates in its own folders, and neither reading the other."""
    def fail(message):
        raise AssertionError(message)

    def write(name, text, mode="w"):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
            fh.write(text)

    def build(*options, folder=None, home=None):
        return subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", *options],
            cwd=folder or work, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC",
                     **({"HOME": home} if home else {})))

    def listed(*parts):
        folder = os.path.join(work, *parts)
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    for folder in ("src/book", "src/slides"):
        os.makedirs(os.path.join(work, folder))

    settings = ("targets:\n  html:\n    format: html\n  handout:\n    format: html\n"
                "    part: slides\n")
    write("project.yaml", "project:\n  identifier: org.example.two\n  title: Two Parts\n"
          "  numbering: true\n  contents:\n    - chapter\n")
    write("conversion.yaml", settings)
    unnamed = build()
    write("project.yaml", "project:\n  identifier: org.example.two\n  title: Two Parts\n"
          "  numbering: true\n  contents:\n    - chapter\n  parts:\n    book:\n"
          "      kind: book\n    slides:\n      kind: slides\n")
    write("conversion.yaml", settings)
    write("src/book/chapter.md", "# Chapter\n\nBook text.\n\n![](in-book.png)\n")
    write("src/book/own.css", "p { color: black }\n")
    write("src/slides/deck-one.md", "---\ntitle: Deck One\n---\n\n# First slide\n\n"
          "- a point\n\n![](in-deck.png)\n")
    write("src/book/in-book.png", ONE_PIXEL, "wb")
    write("src/slides/in-deck.png", ONE_PIXEL, "wb")
    both = build()
    made = {name: listed("output", name) for name in ("html", "handout")}
    deck = read(work, "output", "handout", "deck-one.html") \
        if exists(work, "output", "handout", "deck-one.html") else ""
    reports = {part: read(work, "output", "reports", part, "image-alt-missing.csv")
               if exists(work, "output", "reports", part, "image-alt-missing.csv") else ""
               for part in ("book", "slides")}
    shutil.rmtree(os.path.join(work, "output"))
    one = build("--part", "slides")
    alone = listed("output")
    parts_built = listed("output", "work", "parts")
    unknown = build("--part", "answers")
    write("conversion.yaml", settings + "    html:\n      css: src/book/own.css\n")
    reached = build()
    flat = os.path.join(work, "flat")
    os.makedirs(flat)
    with open(os.path.join(flat, "a.md"), "w", encoding="utf-8") as fh:
        fh.write("# A\n")
    in_flat = build("--part", "book", folder=flat)
    # From elsewhere with -d, from among the sources, and in folders that
    # can't be a project's.
    write("conversion.yaml", settings)
    shutil.rmtree(os.path.join(work, "output"))
    elsewhere = build("-d", work, folder=os.path.dirname(work))
    from_elsewhere = listed("output")
    among = build(folder=os.path.join(work, "src", "book"))
    as_home = build(home=work)
    nested = os.path.join(work, "sidecars", "nested")
    os.makedirs(os.path.join(nested, "src", "book"))
    with open(os.path.join(nested, "src", "book", "a.md"), "w", encoding="utf-8") as fh:
        fh.write("# A\n")
    in_nested = build(folder=nested)
    absent = build("-d", os.path.join(work, "no-such-folder"))
    # A project's own folder that is a link: the sources of a part, and
    # the sidecars' folder, each leading to a folder beside the project.
    beside = os.path.join(os.path.dirname(work), os.path.basename(work) + "-beside")
    os.makedirs(os.path.join(beside, "notes"))
    with open(os.path.join(beside, "notes", "kept.md"), "w", encoding="utf-8") as fh:
        fh.write("# Kept\n")
    os.symlink(os.path.join(beside, "notes"), os.path.join(work, "src", "notes"))
    part_linked = build()
    os.remove(os.path.join(work, "src", "notes"))
    had_sidecars = os.path.isdir(os.path.join(work, "sidecars"))
    if had_sidecars:
        os.rename(os.path.join(work, "sidecars"), os.path.join(work, "sidecars-kept"))
    os.symlink(os.path.join(beside, "notes"), os.path.join(work, "sidecars"))
    sidecars_linked = build()
    os.remove(os.path.join(work, "sidecars"))
    if had_sidecars:
        os.rename(os.path.join(work, "sidecars-kept"), os.path.join(work, "sidecars"))
    beside_after = sorted(os.listdir(os.path.join(beside, "notes")))
    write("conversion.yaml", "defaults:\n  sidecars:\n    image_alt: alt.csv\n" + settings)
    old_setting = build()
    write("conversion.yaml", settings)
    # output/ is a run's own, marked, and one run at a time has it.
    marked = exists(work, "output", ".textbookimprover")
    # A run's temporary files are the project's: left behind by a run
    # that was stopped, they're cleared by the next, and the machine's
    # shared folder gets none of them.
    kept_tmp = os.path.join(work, "output", "work", "tmp")
    tmp_after = sorted(os.listdir(kept_tmp)) if os.path.isdir(kept_tmp) else None
    os.makedirs(os.path.join(kept_tmp, "convert-left-behind"))
    spy = os.path.join(os.path.dirname(work), os.path.basename(work) + "-shared-tmp")
    os.makedirs(spy)
    cleared = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                             cwd=work, capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, env=dict(os.environ, TMPDIR=spy))
    tmp_cleared = sorted(os.listdir(kept_tmp))
    shared_got = sorted(os.listdir(spy))
    # A builder run by hand holds the project as a run does, and makes the
    # run's checks first; started by a run, it's inside the run's lock.
    builders = ("build-epub.py", "build-pdf.py", "build-cartridge.py")

    def by_hand(tool, folder=None):
        return subprocess.run(["python3", os.path.join(BIN, tool), "--no-sandbox", "-d", folder or work],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
    held, hands_held = None, None
    try:
        import fcntl
        with open(os.path.join(work, "output", "work", "lock"), "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held = build()
            hands_held = [by_hand(tool) for tool in builders]
    except ImportError:
        pass
    after_lock = build("--part", "slides")
    os.symlink(os.path.join(beside, "notes"), os.path.join(work, "originals"))
    hands_linked = [by_hand(tool) for tool in builders]
    os.remove(os.path.join(work, "originals"))
    theirs = os.path.join(work, "sidecars", "theirs")
    os.makedirs(os.path.join(theirs, "src", "book"))
    os.makedirs(os.path.join(theirs, "output"))
    for name, text in (("src/book/a.md", "# A\n"), ("output/thesis.txt", "mine\n")):
        with open(os.path.join(theirs, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    shutil.move(theirs, os.path.join(os.path.dirname(work), "theirs-" + os.path.basename(work)))
    theirs = os.path.join(os.path.dirname(work), "theirs-" + os.path.basename(work))
    unmarked = build(folder=theirs)
    hands_unmarked = [by_hand(tool, theirs) for tool in builders]
    kept = sorted(os.listdir(os.path.join(theirs, "output")))
    shutil.rmtree(theirs)
    return [
        ("the run builds each part in turn, saying which, and succeeds",
         lambda: both.returncode == 0
         and "Part book (src/book/)" in both.stdout + both.stderr
         and "Part slides (src/slides/)" in both.stdout + both.stderr
         or fail(str(both.returncode) + both.stdout[-300:] + both.stderr[-300:])),
        ("with two folders under src/ and no parts named, the run stops before it writes "
         "anything, naming the folders and the lines that would name them",
         lambda: unnamed.returncode != 0 and "book, slides" in unnamed.stderr
         and "    slides:\n      kind: slides" in unnamed.stderr
         and "Nothing was converted" in unnamed.stderr
         or fail(str(unnamed.returncode) + unnamed.stderr[-400:])),
        ("each target is made from its part: the book's page in one, the deck in the "
         "other, each part the kind the project says",
         lambda: "chapter.html" in made["html"] and "deck-one.html" not in made["html"]
         and "deck-one.html" in made["handout"] and "chapter.html" not in made["handout"]
         or fail(str(made))),
        ("the contents and the numbering are the book's: the decks' run isn't told its "
         "pages are missing, and a deck isn't numbered as a chapter",
         lambda: "listed in contents" not in both.stdout + both.stderr
         and "<title>Deck One</title>" in deck
         or fail(str(re.findall(r"<title>.*?</title>", deck))
                 + (both.stdout + both.stderr)[-300:])),
        ("each part's reports are its own, in a folder of its own",
         lambda: "in-book.png" in reports["book"] and "in-deck.png" not in reports["book"]
         and "in-deck.png" in reports["slides"] and "in-book.png" not in reports["slides"]
         or fail(str(reports))),
        ("--part builds one part's targets and nothing of another's",
         lambda: one.returncode == 0 and "handout" in alone and "html" not in alone
         and parts_built == ["slides"]
         or fail(str((one.returncode, alone, parts_built)) + one.stderr[-300:])),
        ("a part the project hasn't stops the run, naming the ones it has, and --part in a "
         "folder that holds its sources itself stops it as any run there does",
         lambda: unknown.returncode != 0 and "book, slides" in unknown.stderr
         and in_flat.returncode != 0 and "isn't a project" in in_flat.stderr),
        ("-d builds a project from another folder, each part's run started in the project",
         lambda: elsewhere.returncode == 0 and {"html", "handout"} <= set(from_elsewhere)
         or fail(str(elsewhere.returncode) + elsewhere.stderr[-300:])),
        ("a run started among a project's sources stops, naming the project and -d; a "
         "project's folder that is the home folder, or is inside another project, stops "
         "it too, and so does a -d that names no folder",
         lambda: among.returncode != 0 and f"-d {os.path.realpath(work)}" in among.stderr
         and as_home.returncode != 0 and "home folder" in as_home.stderr
         and in_nested.returncode != 0 and "inside another project" in in_nested.stderr
         and absent.returncode != 0 and "no-such-folder" in absent.stderr
         or fail(str([(r.returncode, r.stderr[-160:])
                      for r in (among, as_home, in_nested, absent)]))),
        ("a part's folder or the sidecars' folder that is a link stops the run, naming it, "
         "and nothing is read or written where it leads",
         lambda: part_linked.returncode != 0 and "is a link" in part_linked.stderr
         and os.path.join("src", "notes") in part_linked.stderr
         and sidecars_linked.returncode != 0 and "is a link" in sidecars_linked.stderr
         and beside_after == ["kept.md"]
         or fail(str([(r.returncode, r.stderr[-200:])
                      for r in (part_linked, sidecars_linked)]))),
        ("a run keeps its temporary files in output/work/tmp/, empty when it ends, clears "
         "what an earlier run left there, and writes none to the shared folder it was "
         "given",
         lambda: tmp_after == [] and cleared.returncode == 0 and tmp_cleared == []
         and shared_got == []
         or fail(str((tmp_after, cleared.returncode, tmp_cleared, shared_got))
                 + cleared.stderr[-200:])),
        ("a sidecars: setting stops the run in this layout, naming it and where a sidecar "
         "goes",
         lambda: old_setting.returncode != 0 and "defaults.sidecars" in old_setting.stderr
         and "sidecars/<part>/" in old_setting.stderr or fail(old_setting.stderr[-300:])),
        ("a run marks the output/ it makes, a second run while one holds the project "
         "stops and one after it goes, and an output/ a run didn't make, with a file in "
         "it, stops the run and is left as it was",
         lambda: marked and (held is None or (held.returncode != 0
                                              and "Another run is going" in held.stderr))
         and after_lock.returncode == 0
         and unmarked.returncode != 0 and "wasn't made by a run" in unmarked.stderr
         and kept == ["thesis.txt"]
         or fail(str([(r.returncode, r.stderr[-200:]) for r in (held, after_lock, unmarked)
                      if r is not None]) + str(kept))),
        ("build-epub.py, build-pdf.py, and build-cartridge.py run by hand each stop while "
         "a run holds the project, at a folder of the project's that is a link, and at an "
         "output/ a run didn't make, which is left as it was",
         lambda: (hands_held is None or all(
             r.returncode != 0 and "Another run is going" in r.stderr
             and "Nothing was built" in r.stderr for r in hands_held))
         and all(r.returncode != 0 and "originals is a link" in r.stderr
                 for r in hands_linked)
         and all(r.returncode != 0 and "wasn't made by a run" in r.stderr
                 for r in hands_unmarked) and kept == ["thesis.txt"]
         or fail(str([(r.returncode, r.stderr[-160:])
                      for r in (hands_held or []) + hands_linked + hands_unmarked]))),
        ("a setting of one part's target that names a file among another part's sources "
         "stops that part's run, naming the setting",
         lambda: reached.returncode != 0 and "html.css names src/book/own.css" in reached.stderr
         and "src/slides/" in reached.stderr or fail(reached.stderr[-500:])),
    ]


def case_two_books(work):
    """Two books in one project, a student's and an instructor's version:
    each part's cartridge is its own course where the part has an
    identifier and title of its own, the instructor's pages are in its
    own order, its license is its own where it has one, and what it
    doesn't say is the project's."""
    def fail(message):
        raise AssertionError(message)

    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def build():
        return subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"], cwd=work,
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, SOURCE_DATE_EPOCH="1763251200", TZ="UTC"))

    def manifest(package):
        path = os.path.join(work, "output", "packages", package, "imsmanifest.xml")
        if not os.path.isfile(path):
            return "", [], ""
        text = read(path)
        listed = read(os.path.dirname(path), "cartridge-files.txt")
        folder = re.search(r"go under (\S+)/", listed)
        return (re.search(r'<manifest identifier="([^"]+)"', text).group(1),
                re.findall(r"<title>([^<]*)", text), folder.group(1) if folder else "")

    project = ("project:\n  identifier: org.example.course\n  title: The Course\n"
               "  license: CC-BY-4.0\n"
               "  numbering: true\n  contents:\n    - one\n    - two\n  parts:\n"
               "    book:\n      kind: book\n    instructor:\n      kind: book\n")
    own = ("      identifier: org.example.course.instructor\n"
           "      title: The Course for Instructors\n"
           "      license: LicenseRef-instructors-only\n"
           "      contents:\n        - answers\n        - one\n        - two\n")
    write("conversion.yaml", "targets:\n  html:\n    format: html\n  instructor-html:\n"
          "    format: html\n    part: instructor\n")
    for part in ("book", "instructor"):
        write(f"src/{part}/one.md", "# One\n\ntext\n")
        write(f"src/{part}/two.md", "# Two\n\ntext\n")
    write("src/instructor/answers.md", "# Answers\n\nkey\n")
    write("project.yaml", project)
    shared = build()
    same = (manifest("cartridge"), manifest("cartridge-instructor"))
    shutil.rmtree(os.path.join(work, "output"))
    write("project.yaml", project + own)
    apart = build()
    book, instructor = manifest("cartridge"), manifest("cartridge-instructor")

    def rights(package):
        """The manifest's rights: its cost, and its description."""
        path = os.path.join(work, "output", "packages", package, "imsmanifest.xml")
        text = read(path) if os.path.isfile(path) else ""
        found = re.search(r"<lomimscc:rights>.*?</lomimscc:rights>", text, re.S)
        found = found.group(0) if found else ""
        return ("<lomimscc:cost>" in found,
                re.findall(r"<lomimscc:string>([^<]*)</lomimscc:string>", found))
    licensed = (rights("cartridge"), rights("cartridge-instructor"))
    write("project.yaml", project + "      identifier: 9 lives\n      pages: 3\n")
    wrong = build()
    return [
        ("each run succeeds",
         lambda: shared.returncode == 0 and apart.returncode == 0
         or fail(shared.stderr[-300:] + apart.stderr[-300:])),
        ("a second book that says nothing of its own has the project's identifier, title, "
         "contents, and numbering, and the run warns that its cartridge is the book's "
         "course to an LMS",
         lambda: same[0][0] == same[1][0] == "org.example.course" and same[0][2] == same[1][2]
         and same[1][1][1:] == ["1 One", "2 Two"]
         and "WARNING: the part instructor has no identifier of its own" in shared.stderr
         or fail(str(same) + shared.stderr[-300:])),
        ("with an identifier and a title of its own it's another course, in a folder of "
         "its own name, and the book's is as it was",
         lambda: instructor[0] == "org.example.course.instructor"
         and instructor[1][0].startswith("The Course for Instructors")
         and instructor[2] != book[2] and book == same[0]
         and "has no identifier of its own" not in apart.stderr
         or fail(str((book, instructor)))),
        ("its license its own, the book's the project's",
         lambda: licensed == (
             (True, ["Licensed under Creative Commons Attribution 4.0 International "
                     "(https://creativecommons.org/licenses/by/4.0/)."]),
             (False, ["License: LicenseRef-instructors-only."])) or fail(repr(licensed))),
        ("its pages are in its own order, numbered as the project says",
         lambda: instructor[1][1:] == ["1 Answers", "2 One", "3 Two"]
         and book[1][1:] == ["1 One", "2 Two"] or fail(str((book, instructor)))),
        ("an identifier that isn't one, and a setting a part doesn't have, stop the run, "
         "each named",
         lambda: wrong.returncode != 0 and "9 lives" in wrong.stderr
         and "pages" in wrong.stderr or fail(wrong.stderr[-400:])),
    ]


def case_lowercase_names(work):
    """media.lowercase: each file a page names copied under its name in
    lowercase and named so, beside an html target's pages and in a
    markdown target's copy, where the rest of each name is the author's;
    a target without it keeps the names; and two files whose names
    differ only in case stop the run before anything is written."""
    def book(name, files, targets="  html:\n    format: html\n  md:\n    format: markdown\n"
                                   "  plain:\n    format: html\n    media:\n"
                                   "      lowercase: false\n"):
        where = place(work, name)
        for path, data in files.items():
            os.makedirs(os.path.dirname(place(where, path)), exist_ok=True)
            with open(place(where, path), "wb") as fh:
                fh.write(data)
        return where, convert(where, "defaults:\n  media:\n    lowercase: true\ntargets:\n"
                              + targets, fixtures=())
    a, run = book("lower", {
        "page.md": b"# Page\n\n![A rising line](Assets/Fig1.PNG)\n\n![Two dots](Assets/My%20Pic.png)"
                   b"\n\nThe [handout](Docs/Handout.PDF).\n",
        "Assets/Fig1.PNG": ONE_PIXEL, "Assets/My Pic.png": ONE_PIXEL + b"\0",
        "Docs/Handout.PDF": b"%PDF-1.4\n%%EOF\n"})
    b, clash = book("clash", {
        "page.md": b"# Page\n\n![One](Assets/Fig1.PNG)\n\n![Two](Assets/fig1.png)\n",
        "Assets/Fig1.PNG": ONE_PIXEL, "Assets/fig1.png": ONE_PIXEL + b"\0"})
    # Two files a page links to, as a target copies them too.
    e, linked = book("linked", {
        "page.md": b"# Page\n\nThe [first data](Data/Results.csv) and the "
                   b"[second](Data/results.csv).\n",
        "Data/Results.csv": b"a,b\n", "Data/results.csv": b"x,y\n"})
    # A target that copies no files under their names: nothing to stop.
    f, unnamed = book("epub-only", {
        "page.md": b"# Page\n\n![One](Assets/Fig1.PNG)\n\n![Two](Assets/fig1.png)\n",
        "Assets/Fig1.PNG": ONE_PIXEL, "Assets/fig1.png": ONE_PIXEL + b"\0"},
        "  book:\n    format: epub3\n")
    page = read(a, "html", "page.html") if exists(a, "html", "page.html") else ""
    copy = read(a, "md", "page.md") if exists(a, "md", "page.md") else ""
    plain = read(a, "plain", "page.html") if exists(a, "plain", "page.html") else ""
    # Pages written beside the sources, where the name in lowercase is
    # the source's own file, as a file system that ignores case finds it,
    # and the page names it both ways: a second name for the file stands
    # in for such a file system here.
    c = place(work, "beside")
    os.makedirs(place(c, "Assets"))
    os.makedirs(place(c, "assets"))
    with open(place(c, "Assets", "Fig1.PNG"), "wb") as fh:
        fh.write(ONE_PIXEL)
    os.link(place(c, "Assets", "Fig1.PNG"), place(c, "assets", "fig1.png"))
    with open(place(c, "page.md"), "w", encoding="utf-8") as fh:
        fh.write("# Page\n\n![A rising line](Assets/Fig1.PNG)\n\n![Again](assets/fig1.png)\n")
    with open(place(c, "more.md"), "w", encoding="utf-8") as fh:
        fh.write("# More\n\n![A rising line](Assets/Fig1.PNG)\n")
    return [
        ("an html target copies each file a page names under its name in lowercase, and names "
         "it so",
         lambda: run.returncode == 0
         and all(exists(a, "html", *p.split("/"))
                 for p in ("assets/fig1.png", "assets/my-pic.png", "docs/handout.pdf"))
         and all(f'="{p}"' in page
                 for p in ("assets/fig1.png", "assets/my-pic.png", "docs/handout.pdf"))),
        ("a markdown target too, the rest of each name the author's",
         lambda: all(exists(a, "md", *p.split("/"))
                     for p in ("assets/fig1.png", "assets/my pic.png", "docs/handout.pdf"))
         and all(f"({p})" in copy
                 for p in ("assets/fig1.png", "assets/my%20pic.png", "docs/handout.pdf"))),
        ("a target without it keeps the names",
         lambda: exists(a, "plain", "Assets", "Fig1.PNG") and 'src="Assets/Fig1.PNG"' in plain
         and not exists(a, "plain", "assets")),
        ("two files whose names differ only in case stop the run, nothing written, files a "
         "page links to as well as its images",
         lambda: clash.returncode != 0
         and "would both be written as assets/fig1.png" in clash.stdout + clash.stderr
         and not exists(b, "html")
         and linked.returncode != 0
         and "would both be written as data/results.csv" in linked.stdout + linked.stderr
         and not exists(e, "html")),
        ("but not in a run whose targets copy no files under their names",
         lambda: unnamed.returncode == 0 and exists(f, "book")),
    ]


def case_downsample(work):
    """images.downsample and images.compress: at 0 and none, the defaults,
    the run says how many images are wider in pixels than the pages show
    them, and by how much the widest, and how many JPEGs are saved at a
    quality over 90; downsample set, an html, an EPUB, and a Word target
    carry copies scaled down to that many times the width shown, which is
    the page's width, a percentage of the column, or a height and the
    image's proportions, while a markdown target and the original keep the
    author's file, and a JPEG no wider is left as it is; a copy of a
    drawing, an original of few colors, has a palette of 256, its
    transparency kept, an alpha channel's or an RGB PNG's transparent
    color's, and a photograph's its colors; compress at screen scales to 2
    and writes a JPEG at quality 85, scaled or at its own size where it
    was saved at a higher one, a JPEG saved at a lower one left as it is,
    and downsample, set beside it, gives the limit; and without Pillow, a
    run with either set stops and says what to install."""
    import random
    import struct
    import zlib
    try:
        from PIL import Image
    except ImportError:
        Image = None
    noise = random.Random(7)

    def png(path, width, height, palette=False):
        """A PNG of noise, which scaling makes smaller, written without an
        imaging library: RGB, or with a palette of 256 colors."""
        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
        per = 1 if palette else 3
        raw = b"".join(b"\x00" + noise.randbytes(width * per) for _ in range(height))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8,
                                                  3 if palette else 2, 0, 0, 0))
                     + (chunk(b"PLTE", noise.randbytes(768)) if palette else b"")
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    def size(data):
        """A PNG's width and height, from its header."""
        return struct.unpack(">II", data[16:24]) if data[:8] == b"\x89PNG\r\n\x1a\n" else None

    def file_size(*parts):
        path = place(*parts)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as fh:
            return size(fh.read(64))

    def zipped(path, folder):
        """The width and height of each PNG in a zip's folder."""
        if not os.path.exists(path):
            return []
        with zipfile.ZipFile(path) as z:
            return [size(z.read(n)) for n in z.namelist()
                    if n.startswith(folder) and n.endswith(".png")]

    page = ("# Page\n\n![A wide band of noise](assets/big.png){width=100px}\n\n"
            "![A long strip of noise](assets/strip.png){width=50%}\n\n"
            "![A small square](assets/small.png)\n")
    if Image is not None:
        page += ("\n![Colored noise](assets/colors.png){width=100px}\n\n"
                 "![A photograph of noise](assets/photo.jpg){height=50px}\n\n"
                 "![A fine photograph](assets/fine.jpg)\n\n"
                 "![A coarse photograph](assets/coarse.jpg)\n\n"
                 "![A drawing in eight colors](assets/drawing.png){width=100px}\n\n"
                 "![A drawing half clear](assets/clear.png){width=100px}\n\n"
                 "![A drawing half in a clear color](assets/key.png){width=100px}\n")

    def drawing(path, clear=False, key=False):
        """A drawing: squares of two pixels in eight flat colors, which a
        copy's smoothed edges give thousands, the left half's clear where
        clear says, in an alpha channel, or where key says, in white, the
        color an RGB PNG names as transparent (its tRNS chunk)."""
        from PIL import ImageDraw
        colors = [(230, 25, 75), (60, 180, 75), (255, 225, 25), (0, 130, 200),
                  (245, 130, 48), (145, 30, 180), (70, 240, 240), (0, 0, 0)]
        im = Image.new("RGBA" if clear else "RGB", (400, 200))
        pen = ImageDraw.Draw(im)
        for x in range(0, 400, 2):
            for y in range(0, 200, 2):
                color = colors[noise.randrange(8)]
                if clear:
                    color += (0 if x < 200 else 255,)
                elif key and x < 200:
                    color = (255, 255, 255)
                pen.rectangle((x, y, x + 1, y + 1), fill=color)
        im.save(path, **({"transparency": (255, 255, 255)} if key else {}))

    def book(name, config, env=None):
        where = place(work, name)
        png(place(where, "assets", "big.png"), 400, 200)
        png(place(where, "assets", "strip.png"), 800, 100)
        png(place(where, "assets", "small.png"), 4, 4)
        if Image is not None:
            png(place(where, "assets", "colors.png"), 400, 200, palette=True)
            Image.frombytes("RGB", (300, 150), noise.randbytes(300 * 150 * 3)).save(
                place(where, "assets", "photo.jpg"), quality=95)
            # Shown at their own width: one saved at quality 99, as OpenStax
            # saved Principles of Marketing's photographs, and one at 70.
            shades = Image.linear_gradient("L").resize((160, 80)).convert("RGB")
            shades.save(place(where, "assets", "fine.jpg"), quality=99, subsampling=0)
            shades.save(place(where, "assets", "coarse.jpg"), quality=70)
            drawing(place(where, "assets", "drawing.png"))
            drawing(place(where, "assets", "clear.png"), clear=True)
            drawing(place(where, "assets", "key.png"), key=True)
        with open(place(where, "page.md"), "w", encoding="utf-8") as fh:
            fh.write(page)
        with open(place(where, "assets", "big.png"), "rb") as fh:
            original = fh.read()
        if env is None:
            return where, original, convert(where, config, fixtures=())
        with open(place(where, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write(config)
        with open(place(where, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.fixtures\n"
                     "  title: The Fixture Book\n")
        return where, original, started(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"], cwd=where,
            capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)

    every = ("  html:\n    format: html\n  epub:\n    format: epub3\n"
             "  word:\n    format: docx\n  md:\n    format: markdown\n")
    a, _, whole = book("whole", "targets:\n" + every)
    whole_said = whole.stdout + whole.stderr
    checks = [
        ("at 0, the default, the run says how many images are wider than they're shown, and "
         "the widest for its size, where the setting is documented",
         lambda: whole.returncode == 0
         and re.search(r"WARNING: \d image\(s\) are wider in pixels than the pages show them, "
                       r"\d of them more than twice as wide, up to 4\.0 times \(assets/big\.png, "
                       r"400 pixels shown 100 wide\)"
                       + (r", and 2 JPEG\(s\) are saved at a quality over 90, up to 99"
                          if Image is not None else "")
                       + r"; the outputs carry them whole", whole_said)
         and "images.compress makes them smaller, at a level of print, screen, or small"
         in whole_said
         and "docs/configuration.md#images-larger-than-theyre-shown" in whole_said
         and file_size(a, "html", "assets", "big.png") == (400, 200)),
    ]
    if Image is None:
        print("  skip  Pillow not installed (python3-pil); images aren't scaled")
        return checks

    # images.responsive drops an image's height, which the pages then show
    # at its own width: with it off, the height is the photograph's size.
    b, original, scaled = book("scaled", "defaults:\n  images:\n    downsample: 2\n"
                                         "    responsive: false\n"
                                         "targets:\n" + every
                               + "  full:\n    format: html\n    images:\n"
                                 "      downsample: 0\n")
    said = scaled.stdout + scaled.stderr
    epub = place(b, "epub", "org.example.fixtures.epub")
    words = glob.glob(place(b, "word", "*.docx"))

    def opened(*parts):
        path = place(b, *parts)
        if not os.path.exists(path):
            return None
        with Image.open(path) as im:
            return im.format, im.mode, im.size

    def alpha(*parts):
        """The opacity of a copy's pixels at the left and at the right."""
        path = place(b, *parts)
        if not os.path.exists(path):
            return None
        with Image.open(path) as im:
            im = im.convert("RGBA")
            return im.getpixel((10, 50))[3], im.getpixel((190, 50))[3]

    # A Python that can't import Pillow, which a folder named PIL whose
    # import fails stands in for.
    blocked = place(work, "no-pillow")
    os.makedirs(place(blocked, "PIL"))
    with open(place(blocked, "PIL", "__init__.py"), "w") as fh:
        fh.write("raise ImportError('Pillow is blocked here')\n")
    c, _, without = book("without", "defaults:\n  images:\n    downsample: 2\n"
                                    "targets:\n  html:\n    format: html\n",
                         env=dict(os.environ, PYTHONPATH=blocked))
    _, _, without_level = book("without-level", "defaults:\n  images:\n    compress: small\n"
                                                "targets:\n  html:\n    format: html\n",
                               env=dict(os.environ, PYTHONPATH=blocked))
    e, _, compressed = book("compressed", "defaults:\n  images:\n    compress: screen\n"
                                          "    responsive: false\n"
                                          "targets:\n  html:\n    format: html\n"
                                          "  three:\n    format: html\n    images:\n"
                                          "      downsample: 3\n"
                                          "  printed:\n    format: html\n    images:\n"
                                          "      compress: print\n")
    compressed_said = compressed.stdout + compressed.stderr

    def in_book(where, *parts):
        """A copy's format, size, and luminance table, or None."""
        path = place(where, *parts)
        if not os.path.exists(path):
            return None
        with Image.open(path) as im:
            return im.format, im.size, list((getattr(im, "quantization", None) or {}).get(0, []))

    def table_at(quality):
        """The luminance table Pillow gives a JPEG it saves at quality, which
        a copy written at that quality has."""
        import io
        buffer = io.BytesIO()
        Image.new("RGB", (8, 8)).save(buffer, "JPEG", quality=quality)
        buffer.seek(0)
        with Image.open(buffer) as im:
            return list(im.quantization[0])

    def sampling(where, *parts):
        """A JPEG's chroma subsampling, as Pillow's writer names it: 0 for
        4:4:4, 2 for 4:2:0."""
        from PIL import JpegImagePlugin
        with Image.open(place(where, *parts)) as im:
            return JpegImagePlugin.get_sampling(im)

    def same_file(where, *parts):
        with open(place(where, *parts), "rb") as a, \
                open(place(where, *parts[1:]), "rb") as b:
            return a.read() == b.read()

    def smaller(where, *parts):
        return (os.path.getsize(place(where, *parts))
                < os.path.getsize(place(where, *parts[1:])))
    d, _, unscaled = book("unscaled", "targets:\n  html:\n    format: html\n",
                          env=dict(os.environ, PYTHONPATH=blocked))
    return checks + [
        ("set to 2, an html target carries a copy at twice the width it's shown, a width in "
         "pixels, a percentage of the column (36em), or a height and the image's proportions",
         lambda: scaled.returncode == 0
         and file_size(b, "html", "assets", "big.png") == (200, 100)
         and file_size(b, "html", "assets", "strip.png") == (576, 72)
         and opened("html", "assets", "photo.jpg") == ("JPEG", "RGB", (200, 100))),
        ("a JPEG no wider than that is left as it is, whatever its quality",
         lambda: same_file(b, "html", "assets", "fine.jpg")),
        ("an image no wider than that is copied as it is, and a palette's image has a "
         "palette again",
         lambda: file_size(b, "html", "assets", "small.png") == (4, 4)
         and opened("html", "assets", "colors.png") == ("PNG", "P", (200, 100))),
        ("a drawing's copy has a palette, a drawing's with transparency too, in an alpha "
         "channel or a transparent color, its clear half still clear, and a photograph's "
         "keeps its colors",
         lambda: opened("html", "assets", "drawing.png") == ("PNG", "P", (200, 100))
         and opened("html", "assets", "clear.png") == ("PNG", "P", (200, 100))
         and opened("html", "assets", "key.png") == ("PNG", "P", (200, 100))
         # The palette's opaque colors may hold an edge's alpha in their
         # average: 254 measured, where the original's is 255.
         and all((lambda a: a is not None and a[0] < 8 and a[1] > 247)(
             alpha("html", "assets", name)) for name in ("clear.png", "key.png"))
         and opened("html", "assets", "big.png") == ("PNG", "RGB", (200, 100))),
        ("the EPUB and the Word file carry the copies",
         lambda: (200, 100) in zipped(epub, "EPUB/media/")
         and (400, 200) not in zipped(epub, "EPUB/media/")
         and len(words) == 1
         and (200, 100) in zipped(words[0], "word/media/")
         and (400, 200) not in zipped(words[0], "word/media/")),
        ("the original stays as it is, and so does a markdown target's copy, the author's",
         lambda: open(place(b, "assets", "big.png"), "rb").read() == original
         and open(place(b, "md", "assets", "big.png"), "rb").read() == original),
        ("the run says how many it scaled and how many of them were drawings given a "
         "palette, and a target set to 0 is named as carrying them whole",
         lambda: re.search(r"images\.downsample 2: 7 of 10 image\(s\) scaled down to 2 times "
                           r"the width they're shown at, [\d.]+ [kM]B to [\d.]+ [kM]B, 3 of "
                           r"them drawings given a palette of 256 colors\.", said)
         and "the outputs (full) carry them whole" in said
         and file_size(b, "full", "assets", "big.png") == (400, 200)),
        ("without Pillow, a run with it set stops before writing and says what to install; "
         "at 0 the run measures without it",
         lambda: without.returncode != 0
         and "images.downsample and images.compress need Python's Pillow"
         in without.stdout + without.stderr
         and "sudo apt install python3-pil" in without.stdout + without.stderr
         and without_level.returncode != 0
         and "images.downsample and images.compress need Python's Pillow"
         in without_level.stdout + without_level.stderr
         and not exists(c, "html", "page.html")
         and unscaled.returncode == 0
         and "up to 4.0 times (assets/big.png" in unscaled.stdout + unscaled.stderr),
        ("images.compress at screen scales an image down to twice the width it's shown at, "
         "a JPEG written at quality 85",
         lambda: compressed.returncode == 0
         and file_size(e, "html", "assets", "big.png") == (200, 100)
         and in_book(e, "html", "assets", "photo.jpg") == ("JPEG", (200, 100), table_at(85))),
        ("and writes a JPEG saved at a higher quality again at its own size, at 85, smaller, "
         "and leaves one saved at a lower quality as it is",
         lambda: in_book(e, "html", "assets", "fine.jpg") == ("JPEG", (160, 80), table_at(85))
         and in_book(e, "assets", "fine.jpg")[2] == table_at(99)
         and smaller(e, "html", "assets", "fine.jpg")
         and same_file(e, "html", "assets", "coarse.jpg")),
        ("at print, a JPEG written again at quality 90 keeps its color's resolution (4:4:4), "
         "which screen halves (4:2:0)",
         lambda: in_book(e, "printed", "assets", "fine.jpg") == ("JPEG", (160, 80), table_at(90))
         and sampling(e, "assets", "fine.jpg") == 0
         and sampling(e, "printed", "assets", "fine.jpg") == 0
         and sampling(e, "html", "assets", "fine.jpg") == 2),
        ("images.downsample set beside it gives the limit, the level its quality",
         lambda: file_size(e, "three", "assets", "big.png") == (300, 150)
         and in_book(e, "three", "assets", "photo.jpg") == ("JPEG", (300, 150), table_at(85))),
        ("the run says what each made smaller",
         lambda: re.search(r"images\.compress screen: 8 of 10 image\(s\) made smaller, "
                           r"[\d.]+ [kM]B to [\d.]+ [kM]B: 7 scaled down to 2 times the width "
                           r"they're shown at, 3 of them drawings given a palette of 256 colors, "
                           r"and 1 JPEG\(s\) written again at their own size, at quality 85, as "
                           r"a scaled JPEG is\.", compressed_said)
         # How many drawings' copies at three quarters of their width come
         # out larger than they are depends on Pillow's palette.
         and re.search(r"images\.compress screen, images\.downsample 3: \d+ of 10 image\(s\) "
                       r"made smaller, [\d.]+ [kM]B to [\d.]+ [kM]B: \d+ scaled down to 3 "
                       r"times the width they're shown at, .*and 2 JPEG\(s\) written again at "
                       r"their own size, at quality 85", compressed_said)),
    ]


def case_white_marks(work):
    """White space with nothing to show (figures-and-tables.lua): an
    editor's subscript holding only a space, which Pandoc's HTML reader
    makes an empty subscript between two spaces, is one space, on the page
    and in the Word file, which had shown two, as is a link holding only a
    space, which the filter drops, emphasis holding only such a link, and
    an emphasized space at a subscript's end, inside bold or not; a
    superscript holding a no-break space is the space; no mark is emptied
    to make two spaces one, so a span with a style holding only a space
    keeps it, while one holding words loses the space at its end beside
    another, outside it or at the start of the next span; and a table's
    cell holding only a no-break space is empty, where a PDF had a space
    character for it."""
    os.makedirs(work, exist_ok=True)
    with open(place(work, "marks.html"), "w", encoding="utf-8") as fh:
        fh.write("<!DOCTYPE html>\n<html lang=\"en\"><head><title>Marks</title></head><body>\n"
                 "<h1>Marks</h1>\n"
                 "<p>Here S<sub>mb</sub><sub><em> </em></sub>is 0, and x<sup>&nbsp;</sup>y.</p>\n"
                 "<p>So S<sub>mb</sub><sub><em> </em></sub>= 0 there.</p>\n"
                 "<p>As shown in<a href=\"https://example.org/x\"> </a>Figure 2, and "
                 "<em><a href=\"https://example.org/y\"> </a></em> Figure 3.</p>\n"
                 "<p>And A<sub><em>SX</em><em> </em></sub>is 0.41, and "
                 "B<sub><strong><em>SX</em><em> </em></strong></sub>is 0.5.</p>\n"
                 "<p>The value <span style=\"color:#000000;\"> </span> is 0.6, and "
                 "<span style=\"color:#000000;\">red </span> is 0.7, <span style=\"color:#000000;\">"
                 "and so </span><span style=\"color:#000000;\"> on</span>.</p>\n"
                 "<table><caption>Values</caption>\n"
                 "<tr><th>z</th><th>0.00</th><th>0.01</th></tr>\n"
                 "<tr><td>3.0</td><td>0.00135</td><td>&nbsp;</td></tr>\n"
                 "</table>\n</body></html>\n")
    result = convert(work, "targets:\n  html:\n    format: html\n"
                           "  word:\n    format: docx\n", fixtures=())
    page = read(work, "html", "marks.html") if exists(work, "html", "marks.html") else ""
    words = glob.glob(place(work, "word", "*.docx"))
    said = ""
    if words:
        with zipfile.ZipFile(words[0]) as z:
            xml = z.read("word/document.xml").decode("utf-8")
        # The Word file's text, a paragraph a line.
        said = "\n".join("".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p))
                         for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S))
    return [
        ("a subscript holding only a space is the space alone, on the page",
         lambda: result.returncode == 0
         and "S<sub>mb</sub> is 0" in page and "<sub></sub>" not in page
         and "<sub><em></em></sub>" not in page and "<sup>" not in page
         and "<em></em>" not in page),
        ("and such a subscript before = 0 is in the formula, math.from_text taking the "
         "plain letter the subscript is set on",
         lambda: '<annotation encoding="application/x-tex">S_{mb}=0</annotation>' in page),
        ("and in the Word file one space, where Pandoc's writer gave its two a run each, "
         "and one where a link held only a space, inside emphasis or not, or a subscript "
         "ended in an emphasized one, inside bold or not",
         lambda: "Here Smb is 0, and x\u00a0y." in said
         and "As shown in Figure 2, and Figure 3." in said
         and "And ASX is 0.41, and BSX is 0.5." in said),
        ("no mark is emptied to make two spaces one: a span with a style holding only a "
         "space keeps it, and one holding a word loses the space at its end, beside "
         "another outside it or at the start of the next span",
         lambda: re.search(r'<span\s+style="color:#000000; color: light-dark\(#000000, #fdfdfd\)">'
                           r' </span>', page) is not None
         and re.search(r'<span\s+style="color:#000000; color: light-dark\(#000000, #fdfdfd\)">red'
                       r'</span>\s+is\s+0\.7', page) is not None
         and "and red is 0.7, and so on." in said),
        ("a table's cell holding only a no-break space is empty",
         lambda: re.search(r"<td>0\.00135</td>\s*<td></td>", page) is not None
         and "\u00a0</td>" not in page and "&nbsp;</td>" not in page),
    ]


def case_linked_paths(work):
    """A link to a file beside the pages that names it with backslashes,
    as only Windows resolves it, or in another case, as macOS and Windows
    find it, is read as the file, as an image is, from a Markdown, an
    HTML, an AsciiDoc, and a Word source, and an HTML page's variant for a
    target: the file is copied beside the page and the page links to it,
    its fragment kept, and the run says so. On a295ec3, the packager
    stopped the run, the files not found."""
    os.makedirs(place(work, "Docs"))
    os.makedirs(place(work, "Data"))
    files = {"Docs/Handout.pdf": b"%PDF-1.4\n%%EOF\n", "Data/Results.csv": b"a,b\n",
             "notes.pdf": b"%PDF-1.4\n%%EOF\n"}
    pages = {
        "md.md": "# Markdown\n\nThe [handout](docs/handout.PDF), its [second page]"
                 "(docs/handout.PDF#page=2), the [data](Data\\Results.csv), and the "
                 "[notes](notes.pdf). And [the HTML page](html.html).\n",
        "html.html": '<!DOCTYPE html><html lang="en"><head><title>HTML</title></head><body>'
                     '<h1>HTML</h1><p>The <a href="Docs\\Handout.pdf">handout</a> and the '
                     '<a href="DATA/results.csv">data</a>.</p></body></html>\n',
        "adoc.adoc": "= AsciiDoc\n\nThe link:DOCS/HANDOUT.pdf[handout].\n",
        "html.print.html": '<!DOCTYPE html><html lang="en"><head><title>HTML</title></head>'
                           '<body><h1>HTML</h1><p>The printed <a href="docs/HANDOUT.pdf">'
                           'handout</a>.</p></body></html>\n',
    }
    for path, data in files.items():
        with open(place(work, path), "wb") as fh:
            fh.write(data)
    for path, text in pages.items():
        with open(place(work, path), "w", encoding="utf-8") as fh:
            fh.write(text)
    started(["pandoc", "-f", "markdown", "-o", place(work, "word.docx")],
                   input="# Word\n\nThe [handout](docs/HANDOUT.PDF).\n", text=True,
                   capture_output=True)
    stopped = convert(work, "targets:\n  html:\n    format: html\n  print:\n    format: html\n",
                      fixtures=())
    stopped_said = stopped.stdout + stopped.stderr
    stopped_page = exists(work, "html", "md.html")
    result = convert(work, "defaults:\n  media:\n    fix_names: true\n"
                           "targets:\n  html:\n    format: html\n  print:\n    format: html\n",
                     fixtures=())
    page = {stem: read(work, "html", stem + ".html") if exists(work, "html", stem + ".html")
            else "" for stem in ("md", "html", "adoc", "word")}
    printed = read(work, "print", "html.html") if exists(work, "print", "html.html") else ""
    said = result.stdout + result.stderr
    in_target = convert(work, "targets:\n  html:\n    format: html\n    media:\n"
                              "      fix_names: true\n", fixtures=())
    return [
        ("without media.fix_names, each name that doesn't name its file as every reader "
         "would stops the run, naming each and the setting, and nothing is built",
         lambda: stopped.returncode != 0 and not stopped_page
         and stopped_said.count("ERROR: ") >= 7
         and "ERROR: src/book/md.md links to docs/handout.PDF#page=2, and the file is "
         "Docs/Handout.pdf, a name in another case" in stopped_said
         and "or set media.fix_names: true under defaults: in conversion.yaml" in stopped_said
         or fail(stopped_said[-800:])),
        ("media.fix_names in a target stops the run: the whole book shares it",
         lambda: in_target.returncode != 0
         and "media.fix_names belongs to defaults, not to target 'html'"
         in in_target.stdout + in_target.stderr
         or fail((in_target.stdout + in_target.stderr)[-400:])),
        ("with it, the run succeeds", lambda: result.returncode == 0),
        ("each source's link to a file named in another case, or with backslashes, links "
         "to the file, which is copied beside the pages",
         lambda: all('href="Docs/Handout.pdf"' in page[stem] for stem in page)
         and 'href="Data/Results.csv"' in page["md"] and 'href="Data/Results.csv"' in page["html"]
         and exists(work, "html", "Docs", "Handout.pdf")
         and exists(work, "html", "Data", "Results.csv")),
        ("a variant's too, for its target",
         lambda: 'href="Docs/Handout.pdf"' in printed and "The printed" in printed
         and exists(work, "print", "Docs", "Handout.pdf")),
        ("a link's fragment is kept",
         lambda: 'href="Docs/Handout.pdf#page=2"' in page["md"]),
        ("a link that names its file is as it was",
         lambda: 'href="notes.pdf"' in page["md"] and exists(work, "html", "notes.pdf")),
        # A page is the split's and the packager's: copied as a file, the
        # source would replace the page made of it.
        ("and a link to a page is to the page, not a copy of its source",
         lambda: 'href="html.html"' in page["md"]
         and 'name="generator" content="pandoc' in page["html"]),
        ("the run names each link it read so",
         lambda: said.count(", a path only Windows resolves; read as ") == 2
         and said.count(", a name in another case, which macOS and Windows find and a "
                        "server that tells case apart doesn't") == 6
         and "md.md links to docs/handout.PDF#page=2, and the file is Docs/Handout.pdf" in said
         and "word.docx links to docs/HANDOUT.PDF" in said
         and "html.print.html links to docs/HANDOUT.pdf" in said),
    ]


def case_stem_collisions(work):
    """Two files that would be one page stop the run, and an image's alt
    text isn't lent to a file that merely shares its stem. (An .md beside
    its .docx, v0.1's leftover, is no clash: a Markdown source's case.)"""
    def book(name, files, config="targets:\n  html:\n    format: html\n"):
        where = place(work, name)
        for path, text in files.items():
            os.makedirs(os.path.dirname(place(where, path)) or where,
                        exist_ok=True)
            mode = "wb" if isinstance(text, bytes) else "w"
            with open(place(where, path), mode) as fh:
                fh.write(text)
        return where, convert(where, config, fixtures=())
    md, adoc = "# One\n\nText.\n", "= One\n\nText.\n"
    with open(os.path.join(FIXTURES, "tables.docx"), "rb") as fh:
        docx = fh.read()
    a, same = book("formats", {"ch1.md": md, "ch1.adoc": adoc})
    b, safe = book("safe", {"Chapter 1.md": md, "Chapter-1.adoc": adoc})
    c, passthrough = book("pt", {"about.docx": docx, "_pt/about.md": md})
    d, variant = book("variants", {"ch1.md": md, "ch1.print.md": md,
                                   "ch1.print.adoc": adoc},
                      "targets:\n  html:\n    format: html\n"
                      "  print:\n    format: html\n")
    g, _ = book("adoc-variant", {"ch1.adoc": "= One\n\nWeb text.\n",
                                 "ch1.print.adoc": "= One\n\nPrint text.\n"},
                "targets:\n  web:\n    format: html\n"
                "  print:\n    format: html\n")
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'
    f, logos = book("logos", {
        "pics.md": "# Pics\n\n![](assets/logo.png)\n\n![](assets/logo.svg)\n",
        "assets/logo.png": ONE_PIXEL, "assets/logo.svg": svg,
        "image-alt.csv": "Image,Alt\nassets/logo.png,A logo\n"})
    h, spaced = book("spaced", {
        "pics.md": "# Pics\n\n![One](assets/a%20b.png)\n\n![Two](assets/a-b.png)\n",
        "assets/a b.png": ONE_PIXEL, "assets/a-b.png": ONE_PIXEL + b"\0"})
    page = read(f, "html", "pics.html") if exists(f, "html", "pics.html") \
        else ""
    missing = read(f, "image-alt-missing.csv") if exists(
        f, "image-alt-missing.csv") else ""
    said = lambda r: r.stdout + r.stderr
    return [
        ("ch1.md and ch1.adoc stop the run, both named, nothing converted",
         lambda: same.returncode != 0 and "ch1: ch1.adoc, ch1.md" in said(same)
         and not exists(a, "html") and not exists(a, "ch1.json")),
        ("names that differ only until made safe for a link meet too",
         lambda: safe.returncode != 0
         and "Chapter 1.md" in said(safe) and "Chapter-1.adoc" in said(safe)),
        ("a pass-through page can't share a source's name",
         lambda: passthrough.returncode != 0
         and "_pt/about.md" in said(passthrough)
         and "about.docx" in said(passthrough)),
        ("two variants of one page for one target stop the run",
         lambda: variant.returncode != 0
         and "variant of the same page" in said(variant)),
        ("an AsciiDoc variant replaces its page for its target, and isn't "
         "a page of its own",
         lambda: "Print text." in read(g, "print", "ch1.html")
         and "Web text." in read(g, "web", "ch1.html")
         and not exists(g, "web", "ch1.print.html")),
        ("two images an HTML target would write under one name stop the run",
         lambda: spaced.returncode != 0
         and "would both be written as assets/a-b.png" in said(spaced)
         and not exists(h, "html")),
        ("an image's alt text goes to that image, not one sharing its stem",
         lambda: re.search(r'src="assets/logo\.png"[^>]*alt="A logo"|'
                           r'alt="A logo"[^>]*src="assets/logo\.png"', page)
         and not re.search(r'src="assets/logo\.svg"[^>]*alt="A logo"|'
                           r'alt="A logo"[^>]*src="assets/logo\.svg"', page)),
        ("and the other is reported as needing its own",
         lambda: "assets/logo.svg" in missing
         and "assets/logo.png" not in missing),
    ]


def case_adopt(work):
    """A split book's pages adopted as the sources of a new one."""
    os.makedirs(place(work, "_pt"))
    with open(place(work, "ch1.md"), "w", encoding="utf-8") as fh:
        fh.write("# Chapter One\n\nOpening.\n\n## First Part\n\nSee "
                 "[the second](#second-part).\n\n## Second Part\n\nEnd.\n")
    with open(place(work, "_pt", "about.html"), "w",
              encoding="utf-8") as fh:
        fh.write(HAND.replace("Front Matter", "About"))
    convert(work, "defaults:\n  pages:\n    split_level: 2\n"
                  "targets:\n  html:\n    format: html\n", fixtures=())
    out = work + "-adopted"
    adopted = started(
        ["python3", os.path.join(BIN, "adopt-pages.py"),
         place(work, "html"), "-o", out],
        capture_output=True, text=True)
    first = read(out, "ch1-first-part.html") if exists(
        out, "ch1-first-part.html") else ""
    import yaml
    project = yaml.safe_load(read(out, "project.yaml"))["project"] if exists(
        out, "project.yaml") else {}
    again = run_in(out)
    return [
        ("the pieces are renamed with one hyphen",
         lambda: adopted.returncode == 0 and first
         and not any("--" in n for n in os.listdir(out))),
        ("a link between pieces follows the rename",
         lambda: 'href="ch1-second-part.html#second-part"' in first),
        ("the split's provenance is gone from the page",
         lambda: 'name="source-page"' not in first
         and 'name="page-part"' not in first),
        ("contents names the pages as they are now, grouped as before",
         lambda: next(e["items"] for e in project["contents"]
                      if isinstance(e, dict) and e.get("title")
                      == "Chapter One")
         == ["ch1", "ch1-first-part", "ch1-second-part"]),
        ("a finished page goes back into _pt/",
         lambda: exists(out, "_pt", "about.html")
         and not exists(out, "about.html")),
        ("the adopted book converts, every page in contents, links landing",
         lambda: again.returncode in (0, 1)
         and "not listed in contents" not in again.stdout + again.stderr
         and exists(out, "html", "ch1-first-part.html")
         and 'href="ch1-second-part.html#second-part"'
         in read(out, "html", "ch1-first-part.html")),
    ]


def case_adopt_part(work):
    """A target's pages in a project laid out with src/, adopted as a
    part of a new project and as a second part of that one."""
    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def tool(*arguments):
        return subprocess.run(["python3", os.path.join(BIN, "adopt-pages.py"), *arguments],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def build(folder):
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                              cwd=folder, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def listed(*parts):
        folder = os.path.join(*parts)
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    write("src/book/ch1.md", "# Chapter One\n\nOpening.\n\n## First Part\n\nSee "
          "[the second](#second-part).\n\n## Second Part\n\nEnd.\n")
    write("src/book/_pt/about.html", HAND.replace("Front Matter", "About"))
    write("sidecars/book/image-alt.csv", "Image,Alt\n")
    write("project.yaml", "project:\n  identifier: org.example.whole\n  title: The Project\n"
          "  parts:\n    book:\n      kind: book\n      title: The Part\n")
    write("conversion.yaml", "defaults:\n  pages:\n    split_level: 2\n"
          "targets:\n  html:\n    format: html\n")
    first = build(work)
    pages = os.path.join(work, "output", "html")
    built = listed(pages)
    beside = os.path.join(os.path.dirname(work), os.path.basename(work) + "-beside.txt")
    with open(beside, "w", encoding="utf-8") as fh:
        fh.write("not the book's\n")
    if os.path.isdir(pages):
        os.symlink(beside, os.path.join(pages, "linked.txt"))
    out = work + "-adopted"
    adopted = tool(pages, "-o", out, "--part", "book")
    import yaml
    project = yaml.safe_load(read(out, "project.yaml"))["project"] if exists(
        out, "project.yaml") else {}
    sources = listed(out, "src", "book")
    again = build(out)
    rebuilt = listed(out, "output", "html")
    twice = tool(pages, "-o", out, "--part", "book")
    second = tool(pages, "-o", out, "--part", "second")
    kept_project = read(out, "project.yaml") if exists(out, "project.yaml") else ""
    return [
        ("a page finished by hand, in src/<part>/_pt/, is built into the target",
         lambda: first.returncode in (0, 1) and "about.html" in built
         and "ch1--first-part.html" in built or fail_text(first, built)),
        ("the pages are found from the target's folder alone, and written to src/<part>/ of "
         "the new project, the pieces renamed, the finished page in its _pt/, the sidecar "
         "in sidecars/<part>/, and a link among the target's files left out",
         lambda: adopted.returncode == 0
         and sources == ["_pt", "ch1-first-part.html", "ch1-second-part.html", "ch1.html"]
         and listed(out, "src", "book", "_pt") == ["about.html"]
         and listed(out, "sidecars", "book") == ["image-alt.csv"]
         or fail_text(adopted, sources)),
        ("project.yaml names the part, and takes the part's own title over the project's",
         lambda: project.get("parts") == {"book": {"kind": "book"}}
         and project.get("title") == "The Part"
         and project.get("identifier") == "org.example.whole"
         or fail_text(adopted, project)),
        ("the adopted project builds, its pages under their new names",
         lambda: again.returncode in (0, 1)
         and {"about.html", "ch1-first-part.html", "ch1-second-part.html"} <= set(rebuilt)
         or fail_text(again, rebuilt)),
        ("a part's folder that holds sources isn't written into, and a second part goes "
         "beside the first with project.yaml left as it is and the lines to add printed",
         lambda: twice.returncode != 0 and "not empty" in twice.stderr
         and "Nothing was written" in twice.stderr
         and second.returncode == 0 and "ch1.html" in listed(out, "src", "second")
         and "second:" in second.stdout and "second:" not in kept_project
         and exists(out, "output", "reports", "second", "project-unpacked.yaml")
         or fail_text(second, twice.stderr[-200:])),
    ]


def case_packages(work):
    """In a project laid out with src/, each package is built from the
    pages of the html target its includes names, found by the target's
    name, into a folder of the package's own name."""
    def write(name, text):
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def packager(*arguments):
        return subprocess.run(["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox", "-d", work,
                               *arguments], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def listed(*parts):
        folder = os.path.join(work, *parts)
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def files_of(package):
        return read(work, "output", "packages", package, "cartridge-files.txt") if exists(
            work, "output", "packages", package, "cartridge-files.txt") else ""

    write("src/book/ch1.md", "# Chapter One\n\nOpening.\n\n## First Part\n\nText.\n")
    write("project.yaml", "project:\n  identifier: org.example.packages\n  title: Packages\n")
    conversion = ("targets:\n  html:\n    format: html\n  pieces:\n    format: html\n"
                  "    pages:\n      split_level: 2\n")
    write("conversion.yaml", conversion)
    write("packaging.yaml", "targets:\n  course:\n    format: common-cartridge\n"
          "    includes: [pieces]\n  plain:\n    format: zip\n")
    built = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet",
                            "--zip"], cwd=work, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
    packages = listed("output", "packages")
    course, plain = files_of("course"), files_of("plain")
    archives = (listed("output", "packages", "course"), listed("output", "packages", "plain"))
    by_hand = packager("--package", "course", "--check")
    unchosen = packager("--check")
    old_name = packager("--target", "plain", "--check")
    unknown = packager("--package", "nothing", "--check")
    pages_given = packager("--package", "course", "--pages", os.path.dirname(work), "--check")
    output_given = packager("--package", "course", "-o", os.path.join(work, "m.xml"))
    # A target's folder named out of the project, which a run refuses,
    # isn't read by the packager run by hand either.
    write("conversion.yaml", conversion.replace(
        "  pieces:\n    format: html\n", "  pieces:\n    format: html\n    output_dir: ../..\n"))
    escaped = packager("--package", "course", "--check")
    return [
        ("a run builds each package into output/packages/<its name>/, the one whose "
         "includes names a target from that target's pages and the other from the "
         "project's first html target's",
         lambda: built.returncode == 0 and packages == ["course", "plain"]
         and "ch1--first-part.html" in course and "ch1--first-part.html" not in plain
         and "ch1.html" in plain
         and any(n.endswith(".imscc") for n in archives[0])
         and any(n.endswith(".zip") for n in archives[1])
         or fail_text(built, (packages, course, plain, archives))),
        ("run by hand, --package names the package, several and none named stops it "
         "naming --package, --target still names one with a warning, and a package the "
         "settings don't declare is refused",
         lambda: by_hand.returncode == 0 and "2 page(s)" in by_hand.stdout
         and unchosen.returncode != 0 and "--package" in unchosen.stderr
         and old_name.returncode == 0 and "--target is --package now" in old_name.stderr
         and unknown.returncode != 0 and "course, plain" in unknown.stderr
         or fail_text(by_hand, [(r.returncode, r.stderr[-160:])
                                for r in (unchosen, old_name, unknown)])),
        ("--pages and -o aren't taken, and a target whose folder is named out of the "
         "project stops the packager, nothing read from there",
         lambda: pages_given.returncode != 0 and "--pages and -o" in pages_given.stderr
         and output_given.returncode != 0 and not exists(work, "m.xml")
         and escaped.returncode != 0 and "output_dir" in escaped.stderr
         or fail_text(escaped, [(r.returncode, r.stderr[-160:])
                                for r in (pages_given, output_given)])),
    ]


def case_samples_moved(work):
    """In a project laid out with src/, a sample is written among the
    run's reports, so each message says to move it to the file it stands
    for, and moved there it's read; beside that file, as in a project
    with its sources at its top, it's renamed."""
    # Each project in a folder of its own, since one can't hold another.
    outer, work = work, os.path.join(work, "laid")

    def write(name, text):
        path = os.path.join(outer, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def tool(name, *arguments, folder=None):
        sandboxed = ["--no-sandbox"] if name.startswith("build-") else []
        return subprocess.run(["python3", os.path.join(BIN, name), *sandboxed, "-d",
                               folder or work, *arguments],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def convert(folder=None):
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                              cwd=folder or work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def said(done):
        return " ".join((done.stdout + done.stderr).split())

    reports = os.path.join("output", "reports", "book")
    write("laid/src/book/data.html", HEADED)
    unnamed = convert()
    project_sample = os.path.join(work, reports, "project-sample.yaml")
    with open(project_sample, encoding="utf-8") as fh:
        filled = re.sub(r"(?m)^  identifier:.*$", "  identifier: org.example.samples",
                        fh.read(), count=1)
    os.remove(project_sample)
    write("laid/project.yaml", filled)
    named = convert()
    packaging = tool("build-cartridge.py", "--init")
    conversion = tool("read-conversion-config.py", "--init")
    shutil.move(os.path.join(work, reports, "conversion-sample.yaml"),
                os.path.join(work, "conversion.yaml"))
    shutil.move(os.path.join(work, reports, "packaging-sample.yaml"),
                os.path.join(work, "packaging.yaml"))
    # A sidecar from before drafted-by and reviewed, whose sample has them.
    with open(os.path.join(work, reports, "table-headers-new.csv"), encoding="utf-8-sig",
              newline="") as fh:
        rows = list(csv.DictReader(fh))
    columns = [c for c in rows[0] if c not in ("drafted-by", "reviewed")]
    sidecar = os.path.join(work, "sidecars", "book", "table-headers.csv")
    os.makedirs(os.path.dirname(sidecar))
    with open(sidecar, "w", newline="", encoding="utf-8") as fh:
        out = csv.writer(fh)
        out.writerow(columns)
        out.writerows([row[c] for c in columns] for row in rows[:2])
    old_sidecar = convert()
    headers_sample = os.path.join(work, reports, "table-headers-sample.csv")
    had_sample = os.path.isfile(headers_sample)
    if had_sample:
        shutil.move(headers_sample, sidecar)
    settled = convert()
    # A macro texmath can't read, for the sample of definitions.
    tex = os.path.join(outer, "tex")
    write("tex/src/book/main.tex", "\\documentclass{book}\n"
          "\\newcommand{\\odd}[1]{\\ensuremath{\\mathchoice{#1}{#1}{#1}{#1}"
          "\\kern-1pt\\raise2pt\\hbox{x}}}\n\\begin{document}\n\\chapter{One}\n"
          "Text $\\odd{a}+1$ here.\n\\end{document}\n")
    write("tex/project.yaml", "project:\n  identifier: org.example.tex\n  title: Tex\n")
    macros = convert(tex)
    macros_sample = os.path.join("output", "reports", "book",
                                 "latex-conversion-macros-sample.tex")
    return [
        ("a run that needs the book's name says to move project-sample.yaml from "
         "the reports to the project's top, and the sample moved there names the book",
         lambda: unnamed.returncode != 0
         and "move it to project.yaml, and run again" in said(unnamed)
         and "lost by moving it there" in said(unnamed)
         and "rename it" not in said(unnamed).lower()
         and named.returncode == 0 and "project-sample.yaml." not in said(named)
         or fail_text(unnamed, named.stderr[-300:])),
        ("--init says where each of the packaging and conversion samples goes, and a "
         "run reads them there",
         lambda: packaging.returncode == 0 and conversion.returncode == 0
         and "Move it to packaging.yaml" in said(packaging)
         and "Move it to conversion.yaml" in said(conversion)
         and old_sidecar.returncode == 0
         or fail_text(packaging, said(conversion) + said(old_sidecar)[-300:])),
        ("a sidecar's sample is moved over the sidecar, in sidecars/, after which the "
         "run writes none",
         lambda: had_sample
         and "Move it to " + os.path.relpath(sidecar, work) in said(old_sidecar)
         and settled.returncode == 0 and not os.path.isfile(headers_sample)
         and "no drafted-by" not in said(settled)
         or fail_text(old_sidecar, said(settled)[-300:])),
        ("the sample of a LaTeX book's definitions is named where it is, and saved "
         "as the definitions' file in the project's folder",
         lambda: "Wrote " + macros_sample + ":" in said(macros)
         and "save it as latex-conversion-macros.tex in the project's folder." in said(macros)
         and "latex-conversion-macros.tex in the project's folder" in read(tex, macros_sample)
         or fail_text(macros, None)),
    ]


def fail_text(done, seen):
    raise AssertionError(str(seen) + " " + (done.stdout + done.stderr)[-300:])


HEADED = """<!DOCTYPE html><html lang="en"><head><title>Data</title></head>
<body><main><h1>Data</h1>
<table><tr><td><b>Set</b></td><td><b>Hours</b></td></tr>
<tr><td>Alpha</td><td>9.8</td></tr><tr><td>Beta</td><td>5.3</td></tr></table>
<table><thead><tr><th>Country</th><th>GDP</th></tr></thead>
<tbody><tr><td>Brazil</td><td>3,153</td></tr></tbody></table>
<table><tr><td><span style="font-weight: bold">Method</span></td>
<td><span class="hspace">&nbsp;&nbsp;</span></td>
<td><span style="font-weight: bold">Cost</span></td></tr>
<tr><td>Memoization</td><td>&nbsp;</td><td>Space</td></tr></table>
<table><tr><td></td></tr></table>
<table><tr><td>Government purchases</td><td>$120 billion</td></tr>
<tr><td>Depreciation</td><td>$40 billion</td></tr>
<tr><td>Consumption</td><td>$400 billion</td></tr></table>
</main></body></html>
"""


def case_html_headers(work):
    """An HTML source's tables go through the header pre-pass: the guess
    where the page says nothing, the page's own <th> where it does, and
    the sidecar over both."""
    os.makedirs(work)
    with open(place(work, "data.html"), "w", encoding="utf-8") as fh:
        fh.write(HEADED)
    first = run_in(work, "")
    page = read(work, "html", "data.html") if exists(
        work, "html", "data.html") else ""
    new_rows = read(work, "table-headers-new.csv") if exists(
        work, "table-headers-new.csv") else ""
    import csv
    with open(place(work, "table-headers-report.csv"),
              encoding="utf-8-sig") as fh:
        report = list(csv.DictReader(fh))
    country = next((r for r in report if "Country" in r["preview"]), {})
    with open(place(work, "table-headers.csv"), "w",
              encoding="utf-8") as fh:
        fh.write("key,headers\n" + country.get("key", "x") + ",none\n")
    run_in(work)
    again = read(work, "html", "data.html") if exists(
        work, "html", "data.html") else ""
    return [
        ("an unmarked bold row is guessed a header row",
         lambda: re.search(r'<th scope="col">(<strong>)?Set', page)),
        ("labels over values get row headers by the guess",
         lambda: '<th scope="row">Government purchases</th>' in page),
        ("the report says who supplied each: the guess, or the page",
         lambda: sorted(r["supplier"] for r in report)
         == ["guess", "guess", "guess", "source"]),
        ("every HTML table is in the new-rows file, keyed",
         lambda: len(new_rows.splitlines()) == 5),
        ("bold written as a style is bold, a column with nothing in it goes, "
         "and the guess then sees the header row",
         lambda: re.search(r'<th scope="col">(<strong>)?Method', page)
         and "&nbsp;" not in page.split("Method")[1].split("</table>")[0]
         and page.split("Method")[1].split("</table>")[0].count("<td") == 2),
        ("a table with nothing in it is dropped",
         lambda: "<td></td>" not in page),
        ("a sidecar row outranks the page's own <th>",
         lambda: '<th scope="col">Country</th>' in page
         and "Country</th>" not in again and "<td>Country</td>" in again),
    ]


LAYOUT = """<!DOCTYPE html><html lang="en"><head><title>Steps</title></head>
<body><h1>Steps</h1>
<p>Marked presentation:</p>
<table role="presentation"><tr><td>Subtract 3 from each side.</td><td>x = 4</td></tr>
<tr><td>Divide each side by 2.</td><td>x = 2</td></tr></table>
<p>Marked none, ARIA's other name for it:</p>
<table role="none"><tr><td>Add 5 to each side.</td><td>x = 9</td></tr>
<tr><td>Divide each side by 3.</td><td>x = 3</td></tr></table>
<p>Not marked:</p>
<table><tr><td>Multiply each side by 4.</td><td>x = 8</td></tr>
<tr><td>Subtract 1 from each side.</td><td>x = 7</td></tr></table>
<p>A layout table holding a data table:</p>
<table role="presentation"><tr><td>Read the price off the table.</td><td>
<table><tr><th>Year</th><th>Price</th></tr><tr><td>2020</td><td>10</td></tr></table>
</td></tr></table>
</body></html>
"""


LAYOUT_NOT_TABLES = """<!DOCTYPE html><html lang="en"><head><title>Checks</title></head>
<body><h1>Checks</h1>
<table role="presentation"><tr><td>Add 2 to each side.</td><td>x = 6</td></tr>
<tr><td>Halve each side.</td><td>x = 3</td></tr></table>
<p>Check:</p>
<table role="presentation"><tr><td>2 \u00b7 3 = 6</td></tr></table>
<table role="presentation"><tr><td><img src="dot.png" alt=""></td>
<td><img src="dot.png" alt=""></td></tr></table>
</body></html>
"""


def narrow_layout_rules(page):
    """The page's narrow-screen rules for a layout table: the @media block
    whose first rule is for one, braces counted."""
    m = re.search(r'@media \(max-width: 36em\) \{\s*table\[role="presentation"\]', page)
    if not m:
        return ""
    depth = 0
    for i in range(m.start(), len(page)):
        if page[i] == "{":
            depth += 1
        elif page[i] == "}":
            depth -= 1
            if depth == 0:
                return page[m.start():i + 1]
    return ""


def case_layout_tables(work):
    """A table the page marks as layout, role="presentation" or "none", is
    one in every target and every check, and a row in table-headers.csv
    makes a table one, or a data table again, in the pages and in a
    remediated copy."""
    import csv
    os.makedirs(work)
    with open(place(work, "steps.html"), "w", encoding="utf-8") as fh:
        fh.write(LAYOUT)
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  md:\n    format: markdown\n"
                 "  docx:\n    format: docx\n")
    first = run_in(work, "")
    said = first.stdout + first.stderr

    def rows(name):
        path = place(work, name)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def tables(*parts):
        page = read(*parts) if exists(*parts) else ""
        return re.findall(r'(<div class="table-wrapper"[^>]*>\s*)?<table([^>]*)>', page)

    missing = sorted(r["Label"] for r in rows("table-captions-missing.csv"))
    new = rows("table-headers-new.csv")
    report = rows("table-headers-report.csv")
    # The page as html-source.lua read it, the pre-pass's marks in it: each
    # table's role and mark.
    read_as = []
    if exists(work, "steps.json"):
        with open(place(work, "steps.json"), encoding="utf-8") as fh:
            def walk(node):
                if isinstance(node, dict):
                    if node.get("t") == "Table":
                        found = dict(node["c"][0][2])
                        read_as.append((found.get("role"), found.get("data-th-marker")))
                    for value in node.values():
                        walk(value)
                elif isinstance(node, list):
                    for value in node:
                        walk(value)
            walk(json.load(fh))
    # The filter on its own, on the page as Pandoc reads it, with no pre-pass
    # and no reading filter: the role alone says what's a layout table.
    alone = started(
        "pandoc -f html -t json steps.html | pandoc -f json -t html5 --lua-filter="
        + os.path.join(BIN, "figures-and-tables.lua"), shell=True, cwd=work,
        capture_output=True, text=True).stdout
    alone = re.findall(r'(<div class="table-wrapper"[^>]*>\s*)?<table([^>]*)>', alone)
    checked = rows("output-check.csv")
    page = tables(work, "html", "steps.html")
    markdown = read(work, "md", "steps.md") if exists(work, "md", "steps.md") else ""
    fidelity = [r for r in rows("fidelity.csv") if "layout" in str(r)]
    # The Markdown target's page, read back as a book.
    back = beside(work, "back")
    os.makedirs(back)
    if markdown:
        with open(place(back, "steps.md"), "w", encoding="utf-8") as fh:
            fh.write(markdown)
    run_in(back, "")
    again = tables(back, "html", "steps.html")
    # A person's rows: the unmarked table is layout, and the first one, which
    # the page marks so, a data table with nothing to declare.
    keys = {r["preview"][:8]: r["key"] for r in new}
    with open(place(work, "table-headers.csv"), "w", encoding="utf-8") as fh:
        fh.write("key,headers\n%s,layout\n%s,none\n"
                 % (keys.get("Multiply", "x"), keys.get("Subtract", "y")))
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  copy:\n    format: source\n")
    second = run_in(work)
    decided = tables(work, "html", "steps.html")
    copied = read(work, "copy", "steps.html") if exists(work, "copy", "steps.html") else ""
    missing_after = sorted(r["Label"] for r in rows("table-captions-missing.csv"))
    # A page whose layout tables include what the census counts no table: one
    # cell, and pictures alone.
    others = beside(work, "others")
    os.makedirs(others)
    with open(place(others, "checks.html"), "w", encoding="utf-8") as fh:
        fh.write(LAYOUT_NOT_TABLES)
    with open(place(others, "dot.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    with open(place(others, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    run_in(others, "")
    listed = []
    if os.path.exists(place(others, "table-headers-new.csv")):
        with open(place(others, "table-headers-new.csv"), encoding="utf-8-sig",
                  newline="") as fh:
            listed = [(r["preview"], r["headers"]) for r in csv.DictReader(fh)]
    return [
        ("a table marked as layout, role presentation or none, is asked no caption, "
         "where one marked nothing and a data table inside a layout table are",
         lambda: missing == ["steps#table-3", "steps#table-5"]),
        ("each is a row of table-headers-new.csv with the value layout, the page "
         "its supplier, and the run counts them apart",
         lambda: [r["headers"] for r in new] == ["layout", "layout", "", "layout", "first-row"]
         and [r["supplier"] for r in report if r["guess"] == "layout"] == ["source"] * 3
         and "2 data table(s) and 3 layout table(s)" in said),
        ("on the page it has role presentation, none made so, and no scroll "
         "region; a data table does, inside a layout table too",
         lambda: [(bool(w), a) for w, a in page]
         == [(False, ' role="presentation"'), (False, ' role="presentation"'),
             (True, ""), (False, ' role="presentation"'), (True, "")]),
        # page.css: the cells stacked on a narrow screen, and the caption a
        # line of its own after them, where a wide screen puts it; left a
        # table's caption in a table made a block, it was a column as wide
        # as its longest word (Chromium, "Table" over "3.2").
        ("on a narrow screen its cells stack, and its caption is a line of its "
         "own after them",
         lambda: (lambda narrow: re.search(r'table\[role="presentation"\] \{\s*display: flex;'
                                           r'\s*flex-direction: column;', narrow)
                  and re.search(r'table\[role="presentation"\] > caption \{\s*display: block;'
                                r'\s*order: 1;', narrow))(
             narrow_layout_rules(read(work, "html", "steps.html")
                                 if exists(work, "html", "steps.html") else ""))),
        ("read, a table marked none is marked presentation and declared a layout "
         "table, as one marked presentation is, so every step after sees one mark",
         lambda: read_as[:2] == [("presentation", "layout")] * 2),
        ("the filter run on its own, with no pre-pass, takes the role as the mark",
         lambda: [(bool(w), a) for w, a in alone][:1] == [(False, ' role="presentation"')]
         and bool(alone[2][0])),
        ("the output check finds only the unmarked table",
         lambda: [r["Detail"] for r in checked if r["Check"].startswith("table-")]
         == ["table 3"]),
        ("the Markdown target writes it as HTML with its role, and read back "
         "it's a layout table again",
         lambda: markdown.count('role="presentation"') == 3
         and [a for _, a in again] == [a for _, a in page]
         and [bool(w) for w, _ in again] == [bool(w) for w, _ in page]),
        ("the Word target notes each as what it can't carry, none too",
         lambda: len(fidelity) == 3),
        ("a row in table-headers.csv makes a table layout, or a data table "
         "with no role, whatever the page says",
         lambda: second.returncode == 0
         and [(bool(w), a) for w, a in decided]
         == [(True, ""), (False, ' role="presentation"'), (False, ' role="presentation"'),
             (False, ' role="presentation"'), (True, "")]
         and missing_after == ["steps#table-1", "steps#table-5"]),
        ("a layout table the census counts no table, one cell or pictures alone, "
         "isn't listed, as an unmarked one isn't",
         lambda: listed == [("Add 2 to each side. | x = 6", "layout")]),
        ("and a remediated page has both decisions, the page's own role left on "
         "a table no row decides",
         lambda: re.findall(r"<table[^>]*>", copied)
         == ["<table>", '<table role="none">', '<table role="presentation">',
             '<table role="presentation">', "<table>"]),
    ]


def case_layout_word_head(work):
    """A Word table a person declares a layout table, whose first row Word
    repeats as a header, which Pandoc's reader puts in the table's head:
    every row is a body row, and no cell a header cell, on the page and in
    the Markdown target's copy."""
    import csv
    os.makedirs(work)
    with open(place(work, "src.md"), "w", encoding="utf-8") as fh:
        fh.write("# Resume\n\n| Diploma in game design | Sept. 2015 to Apr. 2018 |\n"
                 "|---|---|\n| Certificate in illustration | Sept. 2014 to Apr. 2015 |\n")
    started(["pandoc", "src.md", "-o", "resume.docx"], cwd=work, check=True)
    os.remove(place(work, "src.md"))
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  md:\n    format: markdown\n")
    run_in(work, "")
    keys = []
    if exists(work, "table-headers-new.csv"):
        with open(place(work, "table-headers-new.csv"), encoding="utf-8-sig",
                  newline="") as fh:
            keys = [r["key"] for r in csv.DictReader(fh)]
    with open(place(work, "table-headers.csv"), "w", encoding="utf-8") as fh:
        fh.write("key,headers\n%s,layout\n" % (keys[0] if keys else "x"))
    second = run_in(work)
    page = read(work, "html", "resume.html") if exists(work, "html", "resume.html") else ""
    markdown = read(work, "md", "resume.md") if exists(work, "md", "resume.md") else ""
    table = re.search(r"<table\b.*?</table>", page, re.S)
    table = table.group(0) if table else ""
    copy = re.search(r"<table\b.*?</table>", markdown, re.S)
    copy = copy.group(0) if copy else ""
    return [
        ("a Word table declared layout, its repeating header row in Pandoc's head, "
         "is written with no head and no header cell, its rows in order",
         lambda: second.returncode == 0 and len(keys) == 1
         and re.match(r'<table\b[^>]*\brole="presentation"', table)
         and "<th" not in table and "<thead" not in table
         and table.index("Diploma in game design") < table.index("Certificate in illustration")),
        ("and the Markdown target's copy too",
         lambda: 'role="presentation"' in copy and "<th" not in copy and "<thead" not in copy),
    ]


def word_with_body(path, body):
    """A Word file Pandoc writes, its body replaced by the OOXML given, so
    it has Pandoc's styles and namespaces and exactly that body."""
    started(["pandoc", "-o", path], input="# Title\n\nText.\n", text=True,
                   check=True)
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            if info.filename == "word/document.xml":
                data = re.sub(r"<w:body>.*?(<w:sectPr>)", lambda m: "<w:body>" + body + m.group(1),
                              data.decode("utf-8"), count=1, flags=re.S).encode("utf-8")
            z.writestr(info, data)


def ooxml_paragraph(*parts):
    return "<w:p>%s</w:p>" % "".join(
        p if p.startswith("<") else '<w:r><w:t xml:space="preserve">%s</w:t></w:r>' % p
        for p in parts)


def ooxml_table(rows):
    """rows: lists of cells, each a list of paragraphs' OOXML."""
    width = max(len(row) for row in rows)
    return "<w:tbl><w:tblPr/><w:tblGrid>%s</w:tblGrid>%s</w:tbl>" % (
        '<w:gridCol w:w="2400"/>' * width,
        "".join("<w:tr>%s</w:tr>" % "".join("<w:tc>%s</w:tc>" % "".join(cell) for cell in row)
                for row in rows))


def case_word_table_matching(work):
    """A row of table-headers.csv reaches the Word table it names when the
    table's first cell holds a no-break space, two paragraphs, or a
    formula: the filter, finding the table the pre-pass listed, compared
    the cell's first 20 bytes with the pre-pass's, which takes a no-break
    space for a space, as Lua's %s doesn't, and a paragraph's end for one,
    as stringify doesn't, and reads a formula's letters where the filter
    read its TeX, so each declaration was set aside with a warning."""
    import csv
    os.makedirs(work)
    p, table = ooxml_paragraph, ooxml_table
    formula = ('<m:oMath><m:sSub><m:e><m:r><m:t>x</m:t></m:r></m:e>'
               '<m:sub><m:r><m:t>n</m:t></m:r></m:sub></m:sSub></m:oMath>')
    word_with_body(place(work, "kinds.docx"), "".join([
        p("Burns by depth:"),
        table([[[p("Burn type")], [p("Depth")]],
               [[p("Superficial")], [p("Epidermis")]],
               [[p("Partial")], [p("Dermis")]]]),
        p("A message, outlined:"),
        table([[[p("Message"), p("Outline")], [p("Draft")]],
               [[p("Interested")], [p("Our details")]],
               [[p("Closing")], [p("Thanks")]]]),
        p("A sequence's terms:"),
        table([[[p(formula, " is the nth term")], [p("Rule")]],
               [[p("First")], [p("Start at one")]],
               [[p("Next")], [p("Add two")]]]),
    ]))
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    run_in(work, "")
    keys = []
    if exists(work, "table-headers-new.csv"):
        with open(place(work, "table-headers-new.csv"), encoding="utf-8-sig",
                  newline="") as fh:
            keys = [r["key"] for r in csv.DictReader(fh)]
    with open(place(work, "table-headers.csv"), "w", encoding="utf-8") as fh:
        fh.write("key,headers\n" + "".join("%s,layout\n" % k for k in keys))
    second = run_in(work)
    page = read(work, "html", "kinds.html") if exists(work, "html", "kinds.html") else ""
    tables = re.findall(r"<table\b.*?</table>", page, re.S)
    return [
        ("a Word table declared layout is one whatever its first cell holds: a "
         "no-break space, two paragraphs, a formula",
         lambda: len(keys) == 3 and len(tables) == 3
         and all(re.match(r'<table\b[^>]*\brole="presentation"', t) for t in tables)),
        ("and the run says nothing of a table that doesn't match the pre-pass",
         lambda: second.returncode == 0
         and "does not match the pre-pass" not in second.stdout + second.stderr),
    ]


def case_word_box_anchor(work):
    """A bookmark between blocks before a Word table the header guess
    doesn't list, a box of one cell, as OpenStax's export bookmarks every
    table and links to a box, which Pandoc's reader drops: the pre-pass
    handed the filter those before a listed table only, so a link to the
    box went nowhere. And the box is a layout table, as a table of one
    cell is whatever its source, where the filter made it a data table,
    wanting a caption and wrapped in a scroll region: one whose cell
    Word's table look formats as a header row too, which Pandoc's reader
    puts in the table's head. One whose row is marked to repeat as a
    header row is declared so, and stays a data table."""
    import csv
    os.makedirs(work)
    p, table = ooxml_paragraph, ooxml_table
    # Word's table look as Word sets it on a table it inserts.
    headed = ('<w:tbl><w:tblPr><w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" '
              'w:firstColumn="1" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>'
              '<w:tblGrid><w:gridCol w:w="2400"/></w:tblGrid><w:tr><w:tc>%s</w:tc></w:tr>'
              '</w:tbl>' % p("Back up your files, too."))
    # And one whose row the author marked to repeat as a header row.
    repeated = headed.replace("<w:tr>", "<w:tr><w:trPr><w:tblHeader/></w:trPr>").replace(
        "Back up your files, too.", "Totals")
    word_with_body(place(work, "box.docx"), "".join([
        p("As ", '<w:hyperlink w:anchor="save-note"><w:r><w:t>the note</w:t></w:r>'
              "</w:hyperlink>", " says, save often."),
        '<w:bookmarkStart w:id="1" w:name="save-note"/><w:bookmarkEnd w:id="1"/>',
        table([[[p("Remember to save your work.")]]]),
        p("And another:"),
        headed,
        p("And a data table:"),
        '<w:bookmarkStart w:id="2" w:name="costs"/><w:bookmarkEnd w:id="2"/>',
        table([[[p("Year")], [p("Cost")]], [[p("2020")], [p("10")]], [[p("2021")], [p("12")]]]),
        p("As ", '<w:hyperlink w:anchor="costs"><w:r><w:t>the costs</w:t></w:r></w:hyperlink>',
          " show."),
        p("And a header row alone:"),
        repeated,
    ]))
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    result = run_in(work, "")
    page = read(work, "html", "box.html") if exists(work, "html", "box.html") else ""
    checked = []
    if exists(work, "output-check.csv"):
        with open(place(work, "output-check.csv"), encoding="utf-8-sig", newline="") as fh:
            checked = [r["Check"] for r in csv.DictReader(fh)]
    listed = []
    if exists(work, "table-headers-new.csv"):
        with open(place(work, "table-headers-new.csv"), encoding="utf-8-sig",
                  newline="") as fh:
            listed = [r["preview"] for r in csv.DictReader(fh)]
    missing = []
    if exists(work, "table-captions-missing.csv"):
        with open(place(work, "table-captions-missing.csv"), encoding="utf-8-sig",
                  newline="") as fh:
            missing = [r["Label"] for r in csv.DictReader(fh)]
    tables = re.findall(r'(<div class="table-wrapper"[^>]*>\s*)?<table([^>]*)>', page)
    boxes = page.split("And a data table")[0]

    def before(anchor, words):
        return anchor in page and words in page and page.index(anchor) < page.index(words)
    return [
        ("a box of one cell keeps the bookmark before it, which a link goes to",
         lambda: result.returncode == 0 and 'href="#save-note"' in page
         and before('id="save-note"', "Remember to save your work.")
         and "link-to-missing-fragment" not in checked),
        ("as a data table does, and the box still isn't listed",
         lambda: 'href="#costs"' in page and before('id="costs"', "2020")
         and len(listed) == 1 and "Year" in listed[0]),
        ("and each box is a layout table, one Word's table look heads too: no "
         "scroll region, no caption asked of it, and no header cell, where the "
         "data table has a scroll region and is asked a caption",
         lambda: [(bool(w), 'role="presentation"' in a) for w, a in tables][:3]
         == [(False, True), (False, True), (True, False)]
         and "Back up your files, too." in boxes and "<th" not in boxes
         and missing[:1] == ["box#table-3"]),
        ("and a box whose row is marked to repeat as a header row is a data table, "
         "its cell a header cell",
         lambda: [(bool(w), 'role="presentation"' in a) for w, a in tables][3:]
         == [(True, False)]
         and re.search(r"<th[^>]*>\s*Totals", page) is not None
         and missing == ["box#table-3", "box#table-4"]),
    ]


ONE_CELL_PAGE = """<!DOCTYPE html><html lang="en"><head><title>Boxes</title></head>
<body><h1>Boxes</h1>
<p>A box:</p>
<table><tr><td>Remember to save your work.</td></tr></table>
<p>A header cell alone:</p>
<table><tr><th>Totals</th></tr></table>
<p>Two cells:</p>
<table><tr><td>Name</td><td>Ann Smith</td></tr></table>
<p>And data:</p>
<table><tr><td>Year</td><td>Cost</td></tr><tr><td>2020</td><td>10</td></tr>
<tr><td>2021</td><td>12</td></tr></table>
<p>A box with a caption of its own, and one a label names:</p>
<table><caption>Grades</caption><tr><td>An A is 90 or more.</td></tr></table>
<table><tr><td>Strength is graded from 0 to 5.</td></tr></table>
<p>Table 2 Muscle strength</p>
</body></html>
"""


def case_one_cell_tables(work):
    """A table of one cell has nothing to head, so it's a layout table
    whatever its source, as the header guess counts it no table: an HTML
    page's box, which nothing marks, was a data table, wanting a caption
    and wrapped in a scroll region. One whose cell the page makes a header
    cell declares its headers, and stays a data table; so does one with a
    caption, its own or a label beside it, which its author numbered."""
    import csv
    os.makedirs(work)
    with open(place(work, "boxes.html"), "w", encoding="utf-8") as fh:
        fh.write(ONE_CELL_PAGE)
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    result = run_in(work, "")
    page = read(work, "html", "boxes.html") if exists(work, "html", "boxes.html") else ""
    pattern = r'(<div class="table-wrapper"[^>]*>\s*)?<table([^>]*)>'
    tables = re.findall(pattern, page)
    # The filter on its own, with no pre-pass and no reading filter: one
    # cell is the mark, and two aren't.
    alone = re.findall(pattern, started(
        "pandoc -f html -t json boxes.html | pandoc -f json -t html5 --lua-filter="
        + os.path.join(BIN, "figures-and-tables.lua"), shell=True, cwd=work,
        capture_output=True, text=True).stdout)

    def rows(name, column):
        if not exists(work, name):
            return []
        with open(place(work, name), encoding="utf-8-sig", newline="") as fh:
            return [r[column] for r in csv.DictReader(fh)]
    return [
        ("an HTML page's box of one cell is a layout table, asked no caption and "
         "not listed, where a header cell the page declares makes one a data table",
         lambda: result.returncode == 0
         and [(bool(w), 'role="presentation"' in a) for w, a in tables][:4]
         == [(False, True), (True, False), (True, False), (True, False)]
         and rows("table-captions-missing.csv", "Label")
         == ["boxes#table-2", "boxes#table-3", "boxes#table-4"]
         and rows("table-headers-new.csv", "preview")
         == ["Totals", "Name | Ann Smith", "Year | Cost"]),
        ("a box with a caption of its own, or a label beside it, stays a data table, "
         "captioned as its author numbered it",
         lambda: [(bool(w), 'role="presentation"' in a) for w, a in tables][4:]
         == [(True, False), (True, False)]
         and "<caption>Grades</caption>" in page
         and "<caption>Table 2 Muscle strength</caption>" in page),
        ("so is a box the filter reads alone, where a header cell, the head Pandoc reads "
         "a row of them as, two cells, and a box with a caption aren't",
         lambda: [(bool(w), 'role="presentation"' in a) for w, a in alone]
         == [(False, True)] + [(True, False)] * 5),
    ]


def case_menu(work):
    """menu: on gives every rendered page the book's contents and a
    previous/next pager; a pass-through page is left as it stands. The
    target has a header and a footer too, and a page its own epigraph and
    closing line, in its metadata."""
    os.makedirs(place(work, "_pt"))
    with open(place(work, "ch1.md"), "w", encoding="utf-8") as fh:
        fh.write("# Chapter One\n\nOpening.\n\n## First Part\n\nA.\n\n"
                 "## Second Part\n\nB.\n")
    with open(place(work, "ch2.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: Chapter Two\ninclude-before: |\n  > A line before the "
                 "chapter.\ninclude-after: A closing line.\n---\n\n# Chapter Two\n\nTwo.\n")
    with open(place(work, "_pt", "about.html"), "w",
              encoding="utf-8") as fh:
        fh.write(HAND.replace("Front Matter", "About"))
    result = convert(work, "defaults:\n  pages:\n    split_level: 2\n"
                           "targets:\n  html:\n    format: html\n"
                           "    menu: \"on\"\n"
                           "    header: \"Course site.\"\n"
                           "    footer: \"Shared under CC BY.\"\n"
                           "  plain:\n    format: html\n"
                           "    footer: \"<footer>Ours already.</footer>\"\n", fixtures=())
    first = read(work, "html", "ch1--first-part.html") if exists(
        work, "html", "ch1--first-part.html") else ""
    checks = read(work, "output-check.csv") if exists(
        work, "output-check.csv") else ""
    return [
        ("a page carries the book's contents as a collapsed menu, its own "
         "entry marked current",
         lambda: result.returncode in (0, 1)
         and '<nav class="book-menu" aria-label="Contents">' in first
         and '<summary>Contents</summary>' in first
         and 'href="ch1--first-part.html" aria-current="page"' in first
         and first.count('aria-current="page"') == 1),
        ("and previous and next pages at its foot, by title",
         lambda: 'rel="prev" href="ch1.html"' in first
         and 'rel="next" href="ch1--second-part.html">Next: Second Part'
         in first),
        ("the menu between the page's banner and its main landmark, and the "
         "pager between that and its footer, each a landmark of its own",
         lambda: all(tag in first for tag in ("<header>", "<main>", "<footer>"))
         and first.index("<header>") < first.index('<nav class="book-menu"')
         < first.index("<main>") < first.index("</main>")
         < first.index('<nav class="book-pager"') < first.index("<footer>")),
        ("a page's own include-before and include-after, an epigraph its metadata "
         "gives, are on it beside the target's header and footer, inside its main "
         "landmark, and without them",
         lambda: all(re.search(r"<main>\s*<blockquote>\s*<p>A line before the chapter\.</p>"
                               r"\s*</blockquote>\s*<h1[^>]*>Chapter Two</h1>.*"
                               r"A closing line\.\s*</main>", read(work, name, "ch2.html"), re.S)
                     for name in ("html", "plain") if exists(work, name, "ch2.html"))
         and exists(work, "plain", "ch2.html")
         and "Course site." in read(work, "html", "ch2.html")),
        ("a footer setting that is a <footer> already, as one had to be to make a "
         "landmark, is the page's footer as it stands, not a footer in a footer",
         lambda: re.search(r"</main>\s*<footer>\s*Ours already\.\s*</footer>\s*</body>",
                           read(work, "plain", "ch1--first-part.html"))
         and read(work, "plain", "ch1--first-part.html").count("<footer") == 1),
        ("every link the menu adds leads somewhere",
         lambda: "link-to-missing" not in checks),
        ("a pass-through page is left as it stands",
         lambda: read(work, "html", "about.html")
         == HAND.replace("Front Matter", "About")),
        ("a target without menu: on has none",
         lambda: '<nav class="book-menu"' not in read(
             work, "plain", "ch1--first-part.html")),
    ]


def case_page_footer(work):
    """The footer setting on every page of every format, not an HTML
    target's alone: the last thing in each of an EPUB's content documents
    but its cover and its navigation document, after the notes a group
    gathers; every
    page of a Word file, in a footer part of its own; the end of a
    Markdown or AsciiDoc file, which reading the file back as a source
    takes out again, since the target's own setting puts it back; and the
    LaTeX a latex target writes. A picture is its alternative text in all
    of them, and so is a link to one of the book's own files, which none
    of them carries; any link is its words in a Word file's footer and the
    LaTeX. A line break is one in each, and an id is left out."""
    first = place(work, "first")
    os.makedirs(first, exist_ok=True)
    for name, text in (("ch1.md", "# Chapter One\n\nOpening.[^1]\n\n[^1]: A note.\n"),
                       ("ch2.md", "# Chapter Two\n\nTwo.[^2]\n\n[^2]: Another.\n")):
        with open(place(first, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(place(first, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.fixtures\n"
                 "  title: The Fixture Book\n  contents:\n"
                 "    - title: Part\n      items: [ch1, ch2]\n")
    for name in ("cover.png", "cc.png"):
        with open(place(first, name), "wb") as fh:
            fh.write(ONE_PIXEL)
    footer = ("defaults:\n  footer: |\n    Read *this book*, and the others in its series, "
              "free at [example.org](https://example.org){#site},\\\n"
              "    under [the license](license.md). ![CC BY](cc.png)\n")
    result = convert(first, footer + "targets:\n  html:\n    format: html\n"
                     '    footer: "Read *this book* free at [example.org](https://example.org)."\n'
                     "  epub:\n    format: epub3\n    title_page: \"on\"\n"
                     "    notes:\n      placement: group\n"
                     "    epub:\n      cover_image: cover.png\n"
                     "  word:\n    format: docx\n  md:\n    format: markdown\n"
                     "  adoc:\n    format: asciidoc\n  tex:\n    format: latex\n"
                     "  linked:\n    format: asciidoc\n"
                     '    footer: "Shared under [the license [CC BY]](https://example.org/l)."\n',
                     project=False, fixtures=())

    docs = {}
    epub = place(first, "epub", "org.example.fixtures.epub")
    if os.path.exists(epub):
        with zipfile.ZipFile(epub) as z:
            docs = {n: z.read(n).decode("utf-8") for n in z.namelist()
                    if n.endswith(".xhtml")}
    nav = [t for t in docs.values() if 'epub:type="toc"' in t]
    cover = [t for t in docs.values() if '<body id="cover">' in t]
    content = [t for t in docs.values() if t not in nav and t not in cover]
    ending = re.compile(r'<footer> <p>Read <em>this book</em>, and the others in its '
                        r'series, free at <a href="https://example\.org">example\.org</a>,'
                        r'<br /> under the license\. CC BY</p> </footer> </body> </html> ?$')

    def flat(text):
        return re.sub(r"\s+", " ", text)
    noted = [t for t in content if 'role="doc-footnote"' in t]
    validated = epubcheck(epub)

    def word_footer(name):
        """Whether the Word file has the footer's words in a footer part of
        its own, which every section names first, as the schema orders a
        section's children, related, typed, and styled."""
        import xml.dom.minidom
        with zipfile.ZipFile(place(first, "word", name)) as z:
            parts = {n: z.read(n).decode("utf-8") for n in z.namelist()
                     if n.endswith((".xml", ".rels"))}
        part = parts.get("word/tiqfooter.xml", "")
        for text in (part, parts["word/document.xml"]):
            xml.dom.minidom.parseString(text.encode("utf-8"))
        sections = re.findall(r"<w:sectPr\b.*?</w:sectPr>", parts["word/document.xml"], re.S)
        return ("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", part))
                == "Read this book, and the others in its series, free at example.org,"
                "under the license. CC BY"
                and "w:hyperlink" not in part and '<w:pStyle w:val="Footer" />' in part
                and sections and all(
                    re.match(r'<w:sectPr\b[^>]*>\s*<w:footerReference w:type="default" '
                             r'r:id="rIdTiqFooter" />', s)
                    and s.count("<w:footerReference") == 1 for s in sections)
                and re.search(r'<Relationship Id="rIdTiqFooter" Type="[^"]*/relationships/'
                              r'footer" Target="tiqfooter\.xml"',
                              parts["word/_rels/document.xml.rels"])
                and 'PartName="/word/tiqfooter.xml" ContentType="application/vnd.'
                    'openxmlformats-officedocument.wordprocessingml.footer+xml"'
                in parts["[Content_Types].xml"]
                and 'w:styleId="Footer"' in parts["word/styles.xml"])

    words = sorted(n for n in os.listdir(place(first, "word"))
                   if n.endswith(".docx")) if exists(first, "word") else []

    def word_part(name):
        """A Word file's footer part, as written."""
        with zipfile.ZipFile(place(first, "word", name)) as z:
            return z.read("word/tiqfooter.xml").decode("utf-8") \
                if "word/tiqfooter.xml" in z.namelist() else ""

    def text_of(folder, ext):
        found = {}
        if exists(first, folder):
            for name in sorted(os.listdir(place(first, folder))):
                if name.endswith(ext):
                    found[name] = read(first, folder, name)
        return found
    markdown, asciidoc = text_of("md", ".md"), text_of("adoc", ".adoc")
    linked = text_of("linked", ".adoc")
    master = read(first, "tex", "org.example.fixtures.tex") \
        if exists(first, "tex", "org.example.fixtures.tex") else ""

    def read_back(folder, ext):
        """The target's files converted again as the book's sources, the
        footer set as before: each page's HTML, by its name."""
        again = place(work, "back-" + folder)
        os.makedirs(again, exist_ok=True)
        if not exists(first, folder):
            return {}
        for name in os.listdir(place(first, folder)):
            if name.endswith(ext):
                shutil.copy(place(first, folder, name), again)
        shutil.copy(place(first, "project.yaml"), again)
        with open(place(again, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write(footer + "targets:\n  html:\n    format: html\n")
        started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                       cwd=again, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return {name: read(again, "html", name) for name in ("ch1.html", "ch2.html")
                if exists(again, "html", name)}

    def footer_once(pages):
        """Each page has the footer once, after its main landmark, and none
        within it."""
        return len(pages) == 2 and all(
            t.count("<footer") == 1 and re.search(r"</main>\s*<footer>", t)
            and "free at" not in t[t.find("<main>"):t.find("</main>")]
            for t in pages.values())
    md_back, adoc_back = read_back("md", ".md"), read_back("adoc", ".adoc")

    # A book whose pages, merged a file to each, include one named footer.
    merged = place(work, "merged")
    os.makedirs(merged, exist_ok=True)
    for name, text in (("ch1.md", "# Chapter One\n\nOne.\n"),
                       ("footer.md", "# Footer Studies\n\nThe study of feet.\n")):
        with open(place(merged, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(place(merged, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.merged\n  title: Merged\n"
                 "  contents: [ch1, footer]\n")
    convert(merged, 'defaults:\n  footer: "Shared under CC BY."\n'
            "targets:\n  md:\n    format: markdown\n    merge: groups\n",
            project=False, fixtures=())
    studies = read(merged, "md", "footer.md") if exists(merged, "md", "footer.md") else ""
    return [
        ("the book converts in every format",
         lambda: result.returncode in (0, 1) and docs and words and markdown
         and asciidoc and master),
        ("each of an EPUB's content documents, its title page among them, ends "
         "with the footer, a link in it a link and a picture its alternative text, "
         "and its cover and its navigation document have none",
         lambda: len(content) >= 3 and all(ending.search(flat(t)) and t.count("<footer") == 1
                                           and "cc.png" not in t for t in content)
         and any('epub:type="titlepage"' in t for t in content)
         and len(nav) == 1 and "<footer" not in nav[0]
         and len(cover) == 1 and "<footer" not in cover[0]),
        ("and epubcheck finds nothing in it",
         lambda: validated == [] if validated is not None else True),
        ("the notes a group gathers are in its last page's section, before the footer",
         lambda: len(noted) == 1 and re.search(
             r'role="doc-footnote".*</aside>\s*</section>\s*</section>\s*<footer>',
             noted[0], re.S)),
        ("a Word file has the footer on every page, in a footer part of its own that "
         "every section names, its links their words and its picture its alternative text",
         lambda: words == ["ch1.docx", "ch2.docx"] and all(word_footer(n) for n in words)),
        ("a Markdown file's text ends with the footer in a div of class oer-footer, its "
         "notes after it, an AsciiDoc file with it in an open block of that role, its "
         "lines as long as the file's own, a picture its alternative text",
         lambda: len(markdown) == 2 and all(re.search(re.escape(
             "\n::: oer-footer\nRead *this book*, and the others in its series, free at "
             "[example.org](https://example.org),\\\nunder the license. CC BY\n:::\n")
             + r"(\n\[\^\w+\]: .+\n)+\Z", t) for t in markdown.values())
         and len(asciidoc) == 2 and all(re.search(re.escape(
             "\n[.oer-footer]\n--\nRead _this book_, and the others in its series, free at "
             "https://example.org[example.org], +\nunder the license. CC BY\n--\n")
             + r"\s*\Z", t) for t in asciidoc.values())),
        ("an AsciiDoc file's footer is written as the rest of the file is, a bracket in "
         "a link's text a character reference",
         lambda: len(linked) == 2 and all(re.search(re.escape(
             "\n[.oer-footer]\n--\nShared under https://example.org/l[the license "
             "&#91;CC BY&#93;].\n--\n") + r"\s*\Z", t) for t in linked.values())),
        ("read back as the book's sources, the Markdown and the AsciiDoc give pages "
         "with the footer once, the target's own, not in their content",
         lambda: footer_once(md_back) and footer_once(adoc_back)),
        ("a latex target's master carries it for the foot of every page, its links "
         "their words and its picture its alternative text",
         lambda: "\\newcommand\\OERFooterText{Read \\emph{this book}, and the others in its "
         "series, free at example.org,\\\\\nunder the license. CC BY}" in master
         and "\\OER@addfooter" in master),
        ("a link to one of the book's own files, which no target carries, is its words "
         "outside an HTML page, where a link to a site stays a link",
         lambda: content and markdown and asciidoc
         and all("under the license." in flat(t) and "license.md" not in t
                 and 'href="https://example.org"' in flat(t) for t in content)
         and all("under the license." in t and "license.md" not in t
                 and "https://example.org" in t
                 for t in list(markdown.values()) + list(asciidoc.values()))),
        ("a line break in the footer is a line break in each format",
         lambda: content and words and markdown and asciidoc
         and all(",<br /> under the license" in flat(t) for t in content)
         and all('example.org,</w:t></w:r><w:r><w:br /></w:r><w:r><w:t xml:space="preserve">'
                 'under the license' in word_part(n) for n in words)
         and all(",\\\nunder the license" in t for t in markdown.values())
         and all(", +\nunder the license" in t for t in asciidoc.values())
         and ",\\\\\nunder the license" in master),
        ("a merged file named footer is its page, with the footer at its end",
         lambda: "The study of feet." in studies
         and studies.endswith("::: oer-footer\nShared under CC BY.\n:::\n")),
        ("an id in the footer is left out, since the footer is on every page",
         lambda: content and markdown and asciidoc
         and not any('id="site"' in t for t in content)
         and not any("#site" in t for t in markdown.values())
         and not any("site]" in t or "#site" in t for t in asciidoc.values())),
    ]


RAW_MD = """---
title: Raw HTML
---

# Raw HTML

Energy is mc<sup>2</sup>, and <span href="http://purl.org/dc/dcmitype/Text"
rel="dct:type">this work</span> is licensed.<br>A new line.

<p align="center"><img src="assets/Curve.png" alt="A curve" align="left"></p>

<details><summary>Answer</summary>

Hidden *until asked*.

</details>

<table>
<tr><th>Year</th><th>Output</th></tr>
<tr><td align="right">2000</td><td>10</td></tr>
</table>

A remote badge: <img src="https://example.invalid/badge.png" alt="A badge">

<iframe src="https://www.youtube.com/embed/abc123?start=30"></iframe>

<iframe src="https://player.vimeo.com/video/76979871" title="A film"></iframe>

<iframe src="https://www.youtube-nocookie.com/embed/videoseries?list=PL123"
title="A playlist"></iframe>

Code stays: `<p align="center">` and

```
<img src="/logo.png" align="left">
```
"""


def case_markdown_html(work):
    """Raw HTML in a Markdown source is read as HTML and cleaned the way
    an HTML source is; code is left exactly as written."""
    os.makedirs(place(work, "assets"))
    with open(place(work, "assets", "Curve.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    with open(place(work, "raw.md"), "w", encoding="utf-8") as fh:
        fh.write(RAW_MD)
    result = convert(work, "targets:\n  html:\n    format: html\n"
                           "  md:\n    format: markdown\n"
                           "  epub:\n    format: epub3\n", arguments=("--allow-remote-pictures",), fixtures=())
    page = read(work, "html", "raw.html") if exists(
        work, "html", "raw.html") else ""
    chapter, epub_text = "", ""
    for name in (os.listdir(place(work, "epub"))
                 if exists(work, "epub") else []):
        with zipfile.ZipFile(place(work, "epub", name)) as book:
            epub_text += "".join(book.read(n).decode("utf-8", "replace")
                                 for n in book.namelist()
                                 if n.endswith(".xhtml"))
        with zipfile.ZipFile(place(work, "epub", name)) as book:
            chapter = "".join(book.read(n).decode("utf-8")
                              for n in book.namelist() if "badge" in
                              book.read(n).decode("utf-8", "replace"))
    return [
        ("a superscript written in HTML is a superscript",
         lambda: result.returncode == 0 and "mc<sup>2</sup>" in page),
        ("an HTML image is an image: copied, and without align",
         lambda: re.search(r'<img\s+src="assets/Curve\.png"[^>]*alt="A curve"',
                           page) and 'align="left"' not in page
         and exists(work, "html", "assets", "Curve.png")),
        ("RDFa's href leaves the span, the text stays",
         lambda: "this work" in page
         and "purl.org/dc/dcmitype/Text" not in page),
        ("details and summary are kept, the summary's text plain",
         lambda: re.search(r"<summary>\s*Answer\s*</summary>", page)
         and "<details>" in page),
        ("an HTML table is a table, its th row the header, no align",
         lambda: re.search(r'<th[^>]*scope="col"[^>]*>Year</th>', page)
         and 'align="right"' not in page),
        ("a remote image stays an image in HTML and is a link in the EPUB",
         lambda: 'src="https://example.invalid/badge.png"' in page
         and '<a href="https://example.invalid/badge.png">A badge</a>'
         in chapter and "<img" not in chapter.split("A badge")[0][-200:]),
        ("a video's frame stays the player in HTML, and in the EPUB links to "
         "the video's own page, start time and playlist kept",
         lambda: 'src="https://www.youtube.com/embed/abc123?start=30"' in page
         and all(link in epub_text for link in (
             'href="https://www.youtube.com/watch?v=abc123&amp;t=30s"',
             'href="https://vimeo.com/76979871"',
             'href="https://www.youtube.com/playlist?list=PL123"'))),
        ("code is left exactly as written",
         lambda: "<code>&lt;p align=&quot;center&quot;&gt;</code>" in page
         or '<code>&lt;p align="center"&gt;</code>' in page),
        ("and so is a code block",
         lambda: '&lt;img src=&quot;/logo.png&quot; align=&quot;left&quot;&gt;'
         in page or '&lt;img src="/logo.png" align="left"&gt;' in page),
    ]


# Raw code in a Markdown page (markdown-reader.lua): elements on a line of
# their own and one over two lines, their quotation marks, backslashes,
# dashes, and dots as written, in a paragraph, a raw HTML table's cell, and a heading; and as
# Markdown's own code, where an element is text. A raw HTML table whose
# cell holds a note, and a raw <pre> (markdown-html.lua). And a grid table
# holding an element, which taking it as written would leave no table.
RAW_CODE_MD = r"""# Raw code

A path: <code>open("c:\\projects")</code>, a flag: <code>--flag ...</code>, keys:
<kbd>Ctrl-"</kbd>, output: <samp>"out"</samp>.

<table>
<tr><th>Code</th><th>Says</th></tr>
<tr><td><code>x = 'a' -- b</code>[^cell]</td><td>Beside it.</td></tr>
</table>

## Using <code>open("x")</code> here

As written: `<code>"lit"</code>`, and

```
<td><code>"block"</code></td>
```

<pre>line one
  "two" -- x</pre>

<table>
<tr><td>
<pre>cell "pre"
  two</pre>
</td><td>Beside the pre.</td></tr>
</table>

<PRE>upper "pre"</PRE>

Over two lines: <code>first "q"
second</code>.

[^cell]: A note in a raw table's cell.
"""
RAW_GRID_MD = ("""# Grid

+--------------------+-----+
| <code>"g"</code>   | b   |
+--------------------+-----+

""" + "  " + "Code".ljust(60) + "  Says\n  " + "-" * 60 + "  ------\n  "
               + '<code>"s"</code> and then some more words up to here'.ljust(60) + "  b\n  "
               + "plain".ljust(60) + "  c\n")
RAW_PIPE_MD = """# Pipe

| A | B |
|---|---|
| <code>a|b</code> | c |
"""


def case_markdown_raw_code(work):
    """Raw code in a Markdown source taken as written, as an HTML source's
    is, where Pandoc's reader read it as Markdown, its quotation marks
    curled and a backslash taken for an escape; a raw HTML table whose cell
    holds a note a table, which lost its rows and cells; a raw <pre> a
    code block, which only the pages and the EPUB had; and one over two
    lines taken as written too, its line break a space, where Pandoc's
    reader read its text as Markdown."""
    os.makedirs(work)
    for name, text in (("code.md", RAW_CODE_MD), ("grid.md", RAW_GRID_MD),
                       ("pipe.md", RAW_PIPE_MD)):
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    result = convert(work, "targets:\n  html:\n    format: html\n"
                           "  md:\n    format: markdown\n", fixtures=())
    said = result.stdout + result.stderr
    page = read(work, "html", "code.html") if exists(work, "html", "code.html") else ""
    grid = read(work, "html", "grid.html") if exists(work, "html", "grid.html") else ""
    pipe = read(work, "html", "pipe.html") if exists(work, "html", "pipe.html") else ""
    markdown = read(work, "md", "code.md") if exists(work, "md", "code.md") else ""
    return [
        ("raw code is taken as written: its quotation marks straight, two backslashes two, "
         "its dashes and dots as they are, in a <kbd> and a <samp> too, and the run says how "
         "many it took",
         lambda: result.returncode == 0 and '<code>open("c:\\\\projects")</code>' in page
         and "<code>--flag ...</code>" in page and '<kbd>Ctrl-"</kbd>' in page
         and '<samp>"out"</samp>' in page
         and "[markdown-reader] code.md: 7 raw code element(s) taken as written" in said),
        ("a raw HTML table whose cell holds a note is a table, its note in its cell, and in "
         "the Markdown target a table too",
         lambda: re.search(r"<td><code>x = 'a' -- b</code><a href=\"#fn1\"", page)
         and "A note in a raw table" in page
         and "| `x = 'a' -- b`[^1]" in markdown),
        ("a heading holding raw code keeps the id the source gives it",
         lambda: '<h2 id="using-openx-here">Using <code>open("x")</code> here</h2>' in page),
        ("raw code written as Markdown's code is left as written",
         lambda: "<code>&lt;code&gt;\"lit\"&lt;/code&gt;</code>" in page
         and "&lt;td&gt;&lt;code&gt;&quot;block&quot;&lt;/code&gt;&lt;/td&gt;" in page),
        ("a raw <pre> is a code block, its lines and spaces as written, in a raw table's "
         "cell too, and one named in capitals",
         lambda: '<pre tabindex="0"><code>line one\n  &quot;two&quot; -- x</code></pre>' in page
         and "    line one\n      \"two\" -- x" in markdown
         and '<td><pre tabindex="0"><code>cell &quot;pre&quot;\n  two</code></pre></td>' in page
         and '<pre tabindex="0"><code>upper &quot;pre&quot;</code></pre>' in page),
        ("raw code over two lines is taken as written, its line break a space, on the page "
         "and in the Markdown target",
         lambda: '<code>first "q" second</code>' in page
         and '`first "q" second`' in markdown),
        ("in a grid table and a simple table, whose columns are where their lines put them, "
         "raw code is taken as written, a row's words in their columns",
         lambda: '<td><code>"g"</code></td>' in grid
         and re.search(r'<code>"s"</code> and then some more words\s+up to here</td>\s*'
                       r'<td[^>]*>b</td>', grid)
         and "[markdown-reader] grid.md: 2 raw code element(s) taken as written" in said),
        ("where taking it as written would change how the page's blocks are read, a pipe "
         "table's cells split at a | inside the element, the page is read as Pandoc reads "
         "it, and the run says so",
         lambda: "<table" in pipe
         and "[markdown-reader] pipe.md: its 1 raw code element(s) are read as Markdown" in said),
    ]


# A note in a link's text, which Pandoc's HTML writer wrote as an anchor
# inside the link's, and a raw <a> holding one (2026-11-01); and one in a
# span meant for the EPUB alone, which goes with the span.
NOTE_LINK_MD = """# Links

A [linked word[^l]](https://example.org/) here, [two[^m] words](https://example.com/)
there, and a <a href="https://example.net/">raw link[^n]</a> too.

Targets: [see [this[^q]]{targets="epub"} here](https://example.info/) there.

[^l]: The first note.
[^m]: The second note.
[^n]: The third note.
[^q]: Note q, for the EPUB only.
"""
# A link whose text is a note alone, which went, the link having no text,
# and the note with it.
NOTE_ALONE_MD = """# Alone

A link of [[^o]](https://example.net/alone) a note alone.

[^o]: The note alone.
"""
# Two notes in one link's text, which go after it in a row, two the author
# wrote in a row, and two a space parts: the marks of each pair in a row
# read as one number, "12", without a comma.
NOTE_PAIRS_MD = """# Pairs

Two in one link: [both[^r] notes[^s]](https://example.edu/), and two
side by side.[^t][^u] And apart,[^v] [^w] with a space.

## Sets[^ha][^hb]

![A gray square[^fa][^fb]](square.png)

| Cell[^ca][^cb] |
|---|
| One[^cc][^cd] |

: Plans[^ta][^tb]

Term[^da][^db]
:   Its definition.

[^r]: Note r.
[^s]: Note s.
[^t]: Note t.
[^u]: Note u.
[^v]: Note v.
[^w]: Note w.
[^ha]: Note ha.
[^hb]: Note hb.
[^fa]: Note fa.
[^fb]: Note fb.
[^ca]: Note ca.
[^cb]: Note cb.
[^cc]: Note cc.
[^cd]: Note cd.
[^ta]: Note ta.
[^tb]: Note tb.
[^da]: Note da.
[^db]: Note db.
"""


def anchors_nested(html):
    """Whether an <a> opens inside another in the HTML."""
    from html.parser import HTMLParser
    found = []

    class Anchors(HTMLParser):
        depth = 0

        def handle_starttag(self, tag, attrs):
            if tag == "a":
                if self.depth:
                    found.append(attrs)
                self.depth += 1

        def handle_endtag(self, tag):
            if tag == "a" and self.depth:
                self.depth -= 1
    Anchors().feed(html)
    return bool(found)


def case_note_in_link(work):
    """A note in a link's text goes after the link in the pages, where it
    was an anchor inside the link's, which HTML doesn't allow; in a raw
    <a> too; but not one in a span meant for another target, which goes
    with the span; and the Markdown target keeps it where the author wrote
    it. A link whose text is a note alone goes, as a link with no text
    does, and its note stays, where it had gone with the link. Two notes
    in a row, a link's two after it among them, get a comma between their
    marks in the pages, in a table's cell and a term too; in a heading or
    a caption, whose words are a title or an entry elsewhere too, where a
    comma would stay behind, a mark the stylesheet draws a comma in right
    after a note's mark, in the pages and the EPUB, the EPUB's navigation
    the heading's words alone, and in the LaTeX a comma in a span with an
    id, which the heading's contents entry and bookmark leave out, a
    caption's left out of the caption its list takes; and keep the
    author's text in the Markdown target."""
    os.makedirs(work)
    with open(place(work, "links.md"), "w", encoding="utf-8") as fh:
        fh.write(NOTE_LINK_MD)
    with open(place(work, "alone.md"), "w", encoding="utf-8") as fh:
        fh.write(NOTE_ALONE_MD)
    with open(place(work, "pairs.md"), "w", encoding="utf-8") as fh:
        fh.write(NOTE_PAIRS_MD)
    # A page whose title is its own heading, which the filter takes out of
    # the body and puts back (title_heading).
    with open(place(work, "titled.md"), "w", encoding="utf-8") as fh:
        fh.write("# Titled[^x][^y]\n\nIts words.\n\n[^x]: Note x.\n[^y]: Note y.\n")
    with open(place(work, "square.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    result = convert(work, "targets:\n  html:\n    format: html\n"
                           "  md:\n    format: markdown\n  epub:\n    format: epub3\n"
                           "  latex:\n    format: latex\n", fixtures=())
    page = read(work, "html", "links.html") if exists(work, "html", "links.html") else ""
    markdown = read(work, "md", "links.md") if exists(work, "md", "links.md") else ""
    alone = read(work, "html", "alone.html") if exists(work, "html", "alone.html") else ""
    alone_md = read(work, "md", "alone.md") if exists(work, "md", "alone.md") else ""
    pairs = read(work, "html", "pairs.html") if exists(work, "html", "pairs.html") else ""
    pairs_md = read(work, "md", "pairs.md") if exists(work, "md", "pairs.md") else ""
    pairs_tex = read(work, "latex", "pairs.tex") if exists(work, "latex", "pairs.tex") else ""
    # A caption's note's mark, its text given after: \footnotemark{} through
    # Pandoc 3.13, \pandocfootnotemark{n} from 3.14.
    deferred = r"\\(?:footnotemark\{\}|pandocfootnotemark\{\d+\})"
    titled = read(work, "html", "titled.html") if exists(work, "html", "titled.html") else ""
    epub_files = {}
    epubs = glob.glob(place(work, "epub", "*.epub"))
    if epubs:
        with zipfile.ZipFile(epubs[0]) as z:
            epub_files = {n: z.read(n).decode("utf-8") for n in z.namelist()
                          if n.endswith((".xhtml", ".css"))}
    epub_text = "".join(v for k, v in epub_files.items() if k.endswith(".xhtml")
                        and not k.endswith("nav.xhtml"))
    nav = next((v for k, v in epub_files.items() if k.endswith("nav.xhtml")), "")
    comma = r'<span\s+class="note-comma"\s*(?:/>|></span>)'
    return [
        ("a note in a link's text is after the link in the pages, each link's text its "
         "words alone, in a raw <a> too, and no anchor opens inside another",
         lambda: result.returncode == 0
         and re.search(r'<a href="https://example.org/">linked word</a><a\s+href="#fn1"', page)
         and re.search(r'<a href="https://example.com/">two words</a><a\s+href="#fn2"', page)
         and re.search(r'<a href="https://example.net/">raw link</a><a\s+href="#fn3"', page)
         and not anchors_nested(page)),
        ("a note in a span meant for the EPUB alone goes with the span, the link's other "
         "words kept",
         lambda: re.search(r'<a href="https://example.info/">see\s+here</a>\s+there', page)
         and "for the EPUB only" not in page and 'href="#fn4"' not in page),
        ("and the Markdown target keeps the notes in the links, as the author wrote them",
         lambda: "[linked word[^1]](https://example.org/)" in markdown
         and "[two[^2]" in markdown),
        ("a link whose text is a note alone goes, as one with no text does, and its note "
         "stays where it was, in the pages and the Markdown target",
         lambda: re.search(r'A link of <a\s+href="#fn1"', alone)
         and "The note alone." in alone and "example.net/alone" not in alone
         and re.search(r"A link of \[\^1\] a note alone\.", alone_md)
         and "The note alone." in alone_md),
        ("two notes in a row get a comma between their marks, set as the marks are, two "
         "in one link's text after it and two the author wrote together, but not two a "
         "space parts",
         lambda: re.search(r'<a href="https://example\.edu/">both\s+notes</a><a\s+href="#fn1"'
                           r'[^>]*><sup>1</sup></a><sup>,</sup><a\s+href="#fn2"', pairs)
         and re.search(r'side\s+by\s+side\.<a\s+href="#fn3"[^>]*><sup>3</sup></a><sup>,</sup>'
                       r'<a\s+href="#fn4"', pairs)
         and re.search(r'<sup>5</sup></a>\s+<a\s+href="#fn6"', pairs)
         and pairs.count("<sup>,</sup>") == 5),
        ("and two in a table's cells, its head's and its body's, and in a term, a comma of "
         "text; in a heading, a page's title heading among them, a figure's caption, and a "
         "table's, an empty span the stylesheet draws the comma in right after a note's "
         "mark, the page's <title> its words alone; not in the picture's description",
         lambda: re.search(r'Cell<a\s+href="#fn\d+"[^>]*><sup>\d+</sup></a><sup>,</sup>', pairs)
         and re.search(r'One<a\s+href="#fn\d+"[^>]*><sup>\d+</sup></a><sup>,</sup>', pairs)
         and re.search(r'<dt>Term<a\s+href="#fn\d+"[^>]*><sup>\d+</sup></a><sup>,</sup>', pairs)
         and re.search(r'<h2[^>]*>Sets<a\s+href="#fn\d+"[^>]*><sup>\d+</sup></a>' + comma
                       + r'<a\s', pairs)
         and re.search(r'A gray square</span><a\s+href="#fn\d+"[^>]*><sup>\d+</sup></a>'
                       + comma + r'<a\s', pairs)
         and re.search(r'<caption>Plans<a\s+href="#fn\d+"[^>]*><sup>\d+</sup></a>' + comma
                       + r'<a\s', pairs)
         and len(re.findall(comma, pairs)) == 3
         and re.search(r'<h1[^>]*>Titled<a\s+href="#fn1"[^>]*><sup>1</sup></a>' + comma
                       + r'<a\s+href="#fn2"', titled)
         and "<title>Titled</title>" in titled
         and "a.footnote-ref + span.note-comma::before" in pairs
         and re.search(r'alt="A gray square"', pairs)),
        ("in the EPUB too, its stylesheet drawing the comma, and its navigation has the "
         "heading's words alone, the mark taken out, as epubcheck refuses an empty span "
         "there",
         lambda: re.search(r'>Sets<a\s[^>]*class="footnote-ref"[^>]*>\d+</a>' + comma
                           + r'<a\s', epub_text)
         and len(re.findall(comma, epub_text)) == 4
         and any("a.footnote-ref + span.note-comma::before" in v
                 for k, v in epub_files.items() if k.endswith(".css"))
         and re.search(r'>Sets</a>', nav) and not re.search(comma, nav)
         and "," not in re.sub(r"<[^>]+>", "", nav)),
        ("in the LaTeX, a comma in the heading and the captions, the heading's in a span with "
         "an id, which its contents entry and bookmark leave out, and the captions' left out "
         "of the captions their lists take",
         lambda: re.search(r"\\section\[Sets\]\{\\texorpdfstring\{Sets\\footnote\{[^}]*\}"
                           r"\\protect\\hypertarget\{oer-note-comma-1\}\{\}"
                           r"\{\\textsuperscript\{,\}\}\\footnote\{[^}]*\}\}\{Sets\}\}", pairs_tex)
         and re.search(r"\\caption\[A\s+gray\s+square\]\{\\OERCaptionNotes\{\d+\}A\s+gray\s+"
                       r"square" + deferred + r"\{\\textsuperscript\{,\}\}" + deferred, pairs_tex)
         and re.search(r"\\caption\[Plans\]\{Plans" + deferred + r"\{\\textsuperscript\{,\}\}"
                       + deferred, pairs_tex)),
        ("and the Markdown target keeps them as the author wrote them, with no comma",
         lambda: re.search(r"\[both\[\^1\]\s+notes\[\^2\]\]\(https://example\.edu/\)", pairs_md)
         and re.search(r"side\s+by\s+side\.\[\^3\]\[\^4\]", pairs_md)
         and "^,^" not in pairs_md and "<sup>" not in pairs_md),
    ]


BANDED = """<!DOCTYPE html><html lang="en"><head><title>Bands</title></head>
<body><main><h1>Bands</h1>
<table><tr><td colspan="3"><b>The Message Triangle</b></td></tr>
<tr><td><b>Element</b></td><td><b>Focus</b></td><td><b>Example</b></td></tr>
<tr><td>Purpose</td><td>The core idea</td><td>A request</td></tr>
<tr><td>Clarity</td><td>How simply</td><td>A number</td></tr></table>
<p>The <a href="#costs">costs</a> follow.</p>
<table id="costs"><tr><td></td><td><b>Labor</b></td><td><b>Total</b></td></tr>
<tr><td colspan="3">Example A: workers cost $40</td></tr>
<tr><td>Tech 1</td><td>$400</td><td>$560</td></tr>
<tr><td>Tech 2</td><td>$280</td><td>$600</td></tr>
<tr><td colspan="3">Example B: workers cost $55</td></tr>
<tr><td>Tech 1</td><td>$550</td><td>$710</td></tr>
<tr><td>Tech 2</td><td>$385</td><td>$705</td></tr></table>
<table><tbody><tr><th colspan="2" scope="rowgroup">Group one</th></tr>
<tr><td>a</td><td>1</td></tr></tbody>
<tbody><tr><th colspan="2" scope="rowgroup">Group two</th></tr>
<tr><td>b</td><td>2</td></tr></tbody>
<tfoot><tr><td colspan="2">Source: a survey made up for the test</td></tr></tfoot></table>
</main></body></html>
"""

# Tables whose head is one cell across: a band, a title, and a title over
# the header row.
HEADS = """<!DOCTYPE html><html lang="en"><head><title>Heads</title></head>
<body><main><h1>Heads</h1>
<p>Table 3.4 Plans</p>
<table><thead><tr><th colspan="2">Plan A</th></tr></thead>
<tbody><tr><td>Rent</td><td>$900</td></tr><tr><td>Food</td><td>$400</td></tr>
<tr><td colspan="2"><b>Plan B</b></td></tr>
<tr><td>Rent</td><td>$700</td></tr><tr><td>Food</td><td>$500</td></tr></tbody></table>
<p>Table 3.5</p>
<table><thead><tr><th colspan="2">Survey results</th></tr></thead>
<tbody><tr><td>Yes</td><td>12</td></tr><tr><td>No</td><td>3</td></tr>
<tr><td>Maybe</td><td>5</td></tr></tbody></table>
<p>Table 3.6</p>
<table><thead><tr><th colspan="2">Answers</th></tr><tr id="answer-row"><th id="answer">Answer</th><th id="count">Count</th></tr></thead>
<tbody><tr><td colspan="2"><b>Group A</b></td></tr><tr><td>Yes</td><td>12</td></tr>
<tr><td>No</td><td>3</td></tr><tr><td colspan="2"><b>Group B</b></td></tr>
<tr><td>Yes</td><td>7</td></tr><tr><td>No</td><td>9</td></tr></tbody></table>
<p>Table 3.7 Each field holds one value.</p>
<table><thead><tr><th>Field</th><th>Value</th></tr></thead>
<tbody><tr><td colspan="2"><b>Before</b></td></tr><tr><td>Name</td><td>Ada</td></tr>
<tr><td colspan="2"><b>After</b></td></tr><tr><td>Name</td><td>Grace</td></tr></tbody></table>
</main></body></html>
"""


def case_bands(work):
    """An HTML source's title rows and bands: split for an HTML target,
    kept as one grouped table for a Markdown one, and the grouped table
    read back splits the same way, a table's foot kept in each, and a head
    that is one cell across, a band or a title. And a page with no title
    stays one."""
    os.makedirs(work)
    with open(place(work, "bands.html"), "w", encoding="utf-8") as fh:
        fh.write(BANDED)
    with open(place(work, "heads.html"), "w", encoding="utf-8") as fh:
        fh.write(HEADS)
    with open(place(work, "untitled.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head></head><body>'
                 "<p>No title here.</p></body></html>\n")
    pages = ("bands.html", "heads.html", "untitled.html")
    def run_with(where, config):
        with open(place(where, "conversion.yaml"), "w",
                  encoding="utf-8") as fh:
            fh.write(config)
        return run_in(where, "  contents:\n    - bands\n    - heads\n    - untitled\n")
    run_with(work, "targets:\n  html:\n    format: html\n"
                   "  md:\n    format: markdown\n")
    page = read(work, "html", "bands.html") if exists(
        work, "html", "bands.html") else ""
    heads = read(work, "html", "heads.html") if exists(
        work, "html", "heads.html") else ""
    md = read(work, "md", "bands.md") if exists(work, "md", "bands.md") else ""
    captions = lambda text: [" ".join(re.sub(r"<[^>]+>", "", c).split())
                             for c in re.findall(r"<caption>(.*?)</caption>",
                                                 text, re.S)]
    back = work + "-from-md"
    shutil.copytree(place(work, "md"), back)
    run_with(back, "targets:\n  html:\n    format: html\n")
    again = read(back, "html", "bands.html") if exists(
        back, "html", "bands.html") else ""
    heads_again = read(back, "html", "heads.html") if exists(
        back, "html", "heads.html") else ""
    # A person's part captions, in the row the run prefilled for the table.
    captioned = work + "-captioned"
    shutil.copytree(work, captioned, ignore=shutil.ignore_patterns(
        "html", "md", "*.json"))
    import csv
    with open(place(work, "table-headers-new.csv"),
              encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    for row in rows:
        if "Labor" in row["preview"]:
            row["part-captions"] = "Cost at $40 a worker | Cost at $55 a worker"
    with open(place(captioned, "table-headers.csv"), "w",
              encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    run_with(captioned, "targets:\n  html:\n    format: html\n")
    with_parts = read(captioned, "html", "bands.html") if exists(
        captioned, "html", "bands.html") else ""
    # tables.bands: column, and its output converted again.
    column = work + "-column"
    shutil.copytree(work, column, ignore=shutil.ignore_patterns(
        "html", "md", "*.json", "*.csv"))
    column_config = ("targets:\n  html:\n    format: html\n"
                     "    tables:\n      bands: column\n")
    run_with(column, column_config)
    in_column = read(column, "html", "bands.html") if exists(
        column, "html", "bands.html") else ""
    column_again = column + "-again"
    os.makedirs(column_again)
    for name in pages:
        shutil.copy(place(column, "html", name), column_again)
    run_with(column_again, column_config)
    cells = lambda text: re.findall(r"<t[hd][^>]*>[^<]*", text)
    fixed = work + "-from-html"
    os.makedirs(fixed)
    for name in pages:
        shutil.copy(place(work, "html", name), fixed)
    run_with(fixed, "targets:\n  html:\n    format: html\n")
    flat = lambda text: " ".join(re.sub(r"<[^>]+>", " ", text).split())
    return [
        ("a merged title row is the caption, and the header row beneath it "
         "is the header row",
         lambda: "The Message Triangle" in captions(page)
         and re.search(r'<th scope="col">(<strong>)?Element', page)),
        ("bands split an HTML target's table, one header row heading each "
         "part",
         lambda: [c for c in captions(page) if c.startswith("Example")]
         == ["Example A: workers cost $40", "Example B: workers cost $55"]
         and page.count('scope="col">(<strong>)?Labor') == 0
         and len(re.findall(r'<th scope="col">(?:<strong>)?Labor', page)) == 2),
        ("groups the source already made split the same way",
         lambda: "Group one" in captions(page) and "Group two" in captions(page)),
        ("a split table's first part keeps the table's id, so a link to the "
         "table lands",
         lambda: re.search(r'<table id="costs"', page)
         and re.search(r'<table id="costs-2"', page)
         and 'href="#costs"' in page),
        ("a Markdown target keeps each banded table whole, a body per band "
         "headed by the band",
         lambda: len(re.findall(r'<tbody>\s*<tr>\s*<th colspan="\d">'
                                r'(Example|Group)', md)) == 4
         and not any(c.startswith("Example") for c in captions(md))),
        ("read back from Markdown, the groups split into the same captions",
         lambda: captions(again) == captions(page) and captions(page)),
        ("a page with no title is named by itself, and converting it again "
         "adds no heading",
         lambda: "<title>untitled</title>" in read(work, "html", "untitled.html")
         and "<h1" not in read(fixed, "html", "untitled.html")
         and "filtered" not in read(work, "html", "untitled.html")),
        ("a person's part captions, in the sidecar, name the parts of an "
         "HTML table",
         lambda: [c for c in captions(with_parts) if "worker" in c]
         == ["Cost at $40 a worker", "Cost at $55 a worker"]
         and not any(c.startswith("Example") for c in captions(with_parts))),
        ("tables.bands: column keeps one table, each band a row-group "
         "header spanning its rows beside the row headers",
         lambda: '<th rowspan="2" scope="rowgroup">Example A' in in_column
         and '<th rowspan="2" scope="rowgroup">Example B' in in_column
         and '<th scope="rowgroup">Group one' in in_column
         and in_column.count('<th scope="row">Tech') == 4
         and not any(c.startswith("Example") for c in captions(in_column))),
        ("and converting that output again gives the same cells",
         lambda: cells(in_column) and cells(read(
             column_again, "html", "bands.html")) == cells(in_column)),
        ("converting the HTML output again gives the same tables",
         lambda: captions(read(fixed, "html", "bands.html")) == captions(page)),
        # A table's foot went with every part it was split into, and with
        # the table grouped or in a column.
        ("a split table's foot comes after its last part, grouped or in a "
         "column, and read back",
         lambda: all(text.count("Source: a survey made up for the test") == 1
                     for text in (page, md, again, in_column))
                 and re.search(r"Group two</caption>.*?<tfoot>.*?Source: a survey",
                               page, re.S)
                 and not re.search(r"Group one</caption>(?:(?!</table>).)*<tfoot>",
                                   page, re.S)
                 and re.search(r'<tfoot>\s*<tr>\s*<td colspan="3"[^>]*>Source: a survey',
                               in_column)),
        # A band that was the table's head headed every part, the first
        # captioned "Part 1"; a title there declared a header row, which the
        # first row of data became once the title was the caption.
        ("a band that is a table's head heads the first part alone, and the "
         "rows under it stay data",
         lambda: [c for c in captions(heads) if c.startswith("Table 3.4")]
         == ["Table 3.4 Plans: Plan A", "Table 3.4 Plans: Plan B"]
         and flat(heads).count("Plan A") == 1
         and not re.search(r'<th scope="col">(<strong>)?(Rent|\$)', heads)),
        ("a title that is a table's head is its caption, and the row under it "
         "stays data",
         lambda: "Table 3.5 Survey results" in captions(heads)
         and not re.search(r'<th scope="col">(<strong>)?(Yes|12)', heads)
         and re.search(r'<th scope="row">(<strong>)?Yes', heads)),
        ("a title over the header row in a table's head is its caption, and "
         "the header row heads each part",
         lambda: [c for c in captions(heads) if c.startswith("Table 3.6")]
         == ["Table 3.6 Answers: Group A", "Table 3.6 Answers: Group B"]
         and len(re.findall(r'<th scope="col">(?:<span id="answer">'
                            r'</span>)?(?:<strong>)?Answer<', heads)) == 2
         and "colspan" not in heads),
        # Each part's copy of the header row kept its ids.
        ("a header row's ids, and its cells', stay with the first part, not "
         "repeated in the next",
         lambda: all(heads.count(f'id="{name}"') == 1
                     for name in ("answer-row", "answer", "count"))
         and re.search(r'Group A(?:</strong>)?</caption>\s*<thead>\s*'
                       r'<tr id="answer-row">',
                       heads)
         and "<span></span>" not in heads),
        ("a part's words follow a caption that ends a sentence after a space, not a "
         "colon",
         lambda: [c for c in captions(heads) if c.startswith("Table 3.7")]
         == ["Table 3.7 Each field holds one value. Before",
             "Table 3.7 Each field holds one value. After"]),
        ("and read back from Markdown or HTML, they split into the same captions",
         lambda: captions(heads) and captions(heads_again) == captions(heads)
         and captions(read(fixed, "html", "heads.html")) == captions(heads)),
    ]


# A table whose groups each open with a header row of their own, the first
# row's but for its first cell, as in OpenStax's economics books, its
# caption and each group's first cell holding an id, as a book unpacked
# from CNXML has them.
GROUP_HEADS = """<!DOCTYPE html><html lang="en"><head><title>Aggregates</title></head>
<body><main><h1>Aggregates</h1>
<table id="money"><caption><span id="money-cap"></span>Table 3.7 Money</caption>
<tbody><tr><td id="m1"><b>Elements of M1</b></td><td><b>Millions</b></td></tr>
<tr><td>Cash</td><td>350</td></tr><tr><td>Deposits</td><td>1210</td></tr>
<tr><td id="m2"><b>Elements of M2</b></td><td><b>Millions</b></td></tr>
<tr><td>M1</td><td>1560</td></tr><tr><td>Savings</td><td>562</td></tr></tbody></table>
</main></body></html>
"""

# The same table as a page can group it, each group a <tbody> opening
# with a row of <th>, as a Markdown target writes it.
GROUPED_BY_PAGE = """<!DOCTYPE html><html lang="en"><head><title>Aggregates</title></head>
<body><main><h1>Aggregates</h1>
<table id="money"><caption><span id="money-cap"></span>Table 3.7 Money</caption>
<tbody><tr><th><span id="m1"></span><b>Elements of M1</b></th><th><b>Millions</b></th></tr>
<tr><th>Cash</th><td>350</td></tr><tr><th>Deposits</th><td>1210</td></tr></tbody>
<tbody><tr><th><span id="m2"></span><b>Elements of M2</b></th><th><b>Millions</b></th></tr>
<tr><th>M1</th><td>1560</td></tr><tr><th>Savings</th><td>562</td></tr></tbody></table>
</main></body></html>
"""


# Bands one cell across, each over a group's own header row, the first's
# but for its first cell: the guess splits at the bands and makes each
# part's first row its header row, and its first column a header column.
BANDED_HEADS = """<!DOCTYPE html><html lang="en"><head><title>Measures</title></head>
<body><main><h1>Measures</h1>
<table id="measures"><caption>Table 3.8 Money</caption>
<tbody><tr><td colspan="2"><b>Narrow money</b></td></tr>
<tr><td><b>Elements of M1</b></td><td><b>Millions</b></td></tr>
<tr><td>Cash</td><td>350</td></tr><tr><td>Deposits</td><td>1210</td></tr>
<tr><td colspan="2"><b>Broad money</b></td></tr>
<tr><td><b>Elements of M2</b></td><td><b>Millions</b></td></tr>
<tr><td>M1</td><td>1560</td></tr><tr><td>Savings</td><td>562</td></tr></tbody></table>
</main></body></html>
"""


def case_group_heads(work):
    """A table split where each group's own header row begins, the words
    of the row's first cell in its part's caption and the table's caption
    in every part's: what's copied keeps no id, which the row and the
    first part's caption keep. And a Markdown target, which keeps the
    table whole, keeps its groups and the rows that head them, which split
    it again when it's read back, as they do a page's that groups it so,
    and as they do under bands."""
    os.makedirs(work)
    for name, text in (("money", GROUP_HEADS), ("measures", BANDED_HEADS)):
        with open(place(work, name + ".html"), "w", encoding="utf-8") as fh:
            fh.write(text)
    def run_with(where, config, pages=("money", "measures")):
        with open(place(where, "conversion.yaml"), "w",
                  encoding="utf-8") as fh:
            fh.write(config)
        return run_in(where, "  contents:\n"
                      + "".join(f"    - {name}\n" for name in pages))
    def output(where, target, name):
        ext = "md" if target == "md" else "html"
        return read(where, target, f"{name}.{ext}") if exists(
            where, target, f"{name}.{ext}") else ""
    both = "targets:\n  html:\n    format: html\n  md:\n    format: markdown\n"
    run_with(work, both)
    page, md = output(work, "html", "money"), output(work, "md", "money")
    back = work + "-from-md"
    shutil.copytree(place(work, "md"), back)
    run_with(back, both)
    grouped = work + "-grouped"
    os.makedirs(grouped)
    with open(place(grouped, "money.html"), "w", encoding="utf-8") as fh:
        fh.write(GROUPED_BY_PAGE)
    run_with(grouped, "targets:\n  html:\n    format: html\n", ("money",))
    body = lambda text: text[text.find("<body>"):]
    captions = lambda text: [" ".join(re.sub(r"<[^>]+>", "", c).split())
                             for c in re.findall(r"<caption>(.*?)</caption>",
                                                 text, re.S)]
    headed = lambda text, n: re.search(
        r'<tbody>\s*<tr>\s*<th>(?:<span id="m%d"></span>)?(?:<strong>)?'
        r'Elements of M%d' % (n, n), text)
    measures = output(work, "html", "measures")
    return [
        # The ids went with the words into the captions: the table's
        # caption's into the second part's, each row's into its part's.
        ("a group's own header row's ids, and the table's caption's, aren't "
         "repeated in the parts' captions",
         lambda: captions(page) == ["Table 3.7 Money: Elements of M1",
                                    "Table 3.7 Money: Elements of M2"]
         and all(page.count(f'id="{name}"') == 1
                 for name in ("money-cap", "m1", "m2"))
         and "<span></span>" not in page),
        # Pandoc's Markdown writer makes a body's head an ordinary row of
        # one body: the groups went, and the rows that headed them, so the
        # table read back had neither.
        ("a Markdown target keeps the groups, each headed by its own header "
         "row",
         lambda: md.count("<tbody>") == 2
         and all(headed(md, n) for n in (1, 2))),
        # Read back, a row heading a group was a band only one cell across,
        # so the HTML was one table, grouped, where the page's was split;
        # and a page grouping the table so, its <th> cells declaring a
        # header column alone, split it into parts with no header row.
        ("read back, and from a page that groups the table so, the groups "
         "split as they did, and a Markdown target writes them again as it did",
         lambda: "<thead>" in page and body(output(back, "html", "money")) == body(page)
         and body(output(grouped, "html", "money")) == body(page)
         and output(back, "md", "money") == md),
        # Under its band, a group's header row read back was a row of data,
        # or, declared with the header column alone, a part's header row
        # moved into its body: the parts had no header row, and the copy no
        # groups.
        ("so do groups under bands, each part headed by its group's header row",
         lambda: captions(measures) == ["Table 3.8 Money: Narrow money",
                                        "Table 3.8 Money: Broad money"]
         and len(re.findall(r'<thead>\s*<tr>\s*<th scope="col">', measures)) == 2
         and body(output(back, "html", "measures")) == body(measures)
         and output(back, "md", "measures") == output(work, "md", "measures")),
    ]


# Headings the page gives no id, whose ids Pandoc makes from their words:
# one over a table with the same id, which a link names, and one inside a
# div with its own. And headings given an id of the page's: by a section,
# whose id the reader moves to its heading when the two agree, and by an
# anchor in a heading the reader left with none; each over a table with
# the same.
HEADING_IDS = """<!DOCTYPE html><html lang="en"><head><title>Costs</title></head>
<body><main><h1>Costs</h1>
<p>See <a href="#costs">the table</a> and <a href="#notes">the notes</a>.</p>
<h2>Prices</h2>
<table id="costs"><caption>Table 1.1 Costs</caption><tr><th>Item</th><th>Cost</th></tr>
<tr><td>Rent</td><td>900</td></tr></table>
<div id="notes"><p>Two notes.</p><h2>Notes</h2><p>The first.</p></div>
<section id="sources"><h2>Sources</h2><p>A list.</p></section>
<table id="sources"><caption>Table 1.2 Sources</caption><tr><th>Name</th><th>Year</th></tr>
<tr><td>A survey</td><td>2020</td></tr></table>
<section id="faq"><h2><a id="questions"></a>FAQ</h2><p>Ask.</p></section>
<table id="questions"><caption>Table 1.3 Questions</caption><tr><th>Question</th><th>Answer</th></tr>
<tr><td>Why?</td><td>Because.</td></tr></table>
</main></body></html>
"""

# A Markdown heading over a table with its id: [Prices] links to the
# heading by the id Pandoc gives it.
HEADING_IDS_MD = """# Prices

See [the table](#prices) and [Prices].

| Item | Cost |
|------|------|
| Rent | 900  |

: Table 2.1 Prices {#prices}
"""


# Headings that skip levels, as LibreTexts sets a box's legend and its
# solution under a section's heading: a page with a title, and one without.
LEVELS_TITLED = """# The Page

Text.

### A Section

#### Its Subsection

##### Deeper

## Second

Text.

###### A Legend

::: box
##### Example 2.1

A question.

###### Solution

An answer.
:::

### Third
"""

LEVELS_UNTITLED = """## Only Second

#### Fourth
"""


def case_heading_levels(work):
    """heading_levels: outline, the default, lifts a heading that skips a
    level to one below the heading it's under, and what's under it with
    it, a page's first under its title to H2, a box's legend too; one that
    skips nothing keeps its level; the run says how many moved; the output
    check finds no skip; and source keeps the source's levels."""
    def book(name, setting=""):
        where = place(work, name)
        os.makedirs(where)
        for stem, text in (("levels", LEVELS_TITLED), ("untitled", LEVELS_UNTITLED)):
            with open(place(where, stem + ".md"), "w", encoding="utf-8") as fh:
                fh.write(text)
        result = convert(where, setting + "targets:\n  html:\n    format: html\n"
                                          "  md:\n    format: markdown\n",
                         fixtures=())
        pages = {stem: read(where, "html", stem + ".html")
                 if exists(where, "html", stem + ".html") else ""
                 for stem in ("levels", "untitled")}
        check = place(where, "output-check.csv")
        skips = 0
        if os.path.exists(check):
            with open(check, encoding="utf-8-sig", newline="") as fh:
                skips = sum(1 for row in csv.DictReader(fh)
                            if row["Check"] == "heading-skips-level"
                            or row["Check"] == "vnu:error" and "skipping" in row["Detail"])
        return where, result, pages, skips

    def levels(page):
        return [(int(level), html_lib.unescape(re.sub(r"<[^>]+>", "", text)).strip())
                for level, text in re.findall(r"<h([1-6])[^>]*>(.*?)</h\1>", page, re.S)]
    a, outline, pages, skips = book("outline")
    said = outline.stdout + outline.stderr
    b, source, kept, kept_skips = book("source", "defaults:\n  heading_levels: source\n")
    return [
        ("a heading that skips a level is lifted to one below the heading it's under, what's "
         "under it with it, a page's first under its title to H2, and a box's legend too",
         lambda: outline.returncode == 0
         and levels(pages["levels"]) == [(1, "The Page"), (2, "A Section"),
                                         (3, "Its Subsection"), (4, "Deeper"),
                                         (2, "Second"), (3, "A Legend"), (3, "Example 2.1"),
                                         (4, "Solution"), (3, "Third")]),
        ("a page without a title keeps its first heading's level, and what's under it closes up",
         lambda: levels(pages["untitled"])[-2:] == [(2, "Only Second"), (3, "Fourth")]),
        ("the run says how many moved, and the output check finds no skip",
         lambda: "7 heading(s) on 2 page(s) moved up to close the levels they skipped" in said
         and "(levels: h3 to h2 (A Section))" in said
         and skips == 0),
        ("heading_levels: source keeps the source's levels, and the output check names "
         "each skip",
         lambda: source.returncode == 0
         and levels(kept["levels"]) == [(1, "The Page"), (3, "A Section"),
                                        (4, "Its Subsection"), (5, "Deeper"),
                                        (2, "Second"), (6, "A Legend"), (5, "Example 2.1"),
                                        (6, "Solution"), (3, "Third")]
         and "moved up to close" not in source.stdout + source.stderr
         and kept_skips == 3),
    ]


def case_heading_ids(work):
    """A heading an HTML page gave no id, whose id Pandoc makes from its
    words, gives way to a table's or a div's, before it or around it,
    which an author's link names. One with an id of the page's keeps it
    and the table after it is renamed, as a Markdown heading keeps its,
    and each such rename is a row of ids-renamed.csv."""
    os.makedirs(work)
    with open(place(work, "costs.html"), "w", encoding="utf-8") as fh:
        fh.write(HEADING_IDS)
    with open(place(work, "prices.md"), "w", encoding="utf-8") as fh:
        fh.write(HEADING_IDS_MD)
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  md:\n    format: markdown\n")
    run_in(work, "  contents:\n    - costs\n    - prices\n")
    def output(target, name):
        ext = "md" if target == "md" else "html"
        return read(work, target, f"{name}.{ext}") if exists(
            work, target, f"{name}.{ext}") else ""
    costs, prices = output("html", "costs"), output("html", "prices")
    rows = []
    if exists(work, "ids-renamed.csv"):
        with open(place(work, "ids-renamed.csv"), encoding="utf-8-sig",
                  newline="") as fh:
            rows = list(csv.reader(fh))
    tag = lambda text, name: (re.search(r'<(\w+)[^>]*\bid="%s"' % name, text)
                              or [None, None])[1]
    return [
        ("a heading whose id is from its words gives way to the table's and "
         "the div's, so the links reach them",
         lambda: tag(costs, "costs") == "table" and tag(costs, "notes") == "div"
         and tag(costs, "costs-1") == "h1" and tag(costs, "notes-1") == "h2"
         and 'href="#costs"' in costs),
        ("one with an id of the page's keeps it, as a Markdown heading does, "
         "and the table renamed is reported",
         lambda: tag(costs, "sources") == "h2" and tag(costs, "sources-1") == "table"
         and tag(costs, "questions") == "h2"
         and tag(costs, "questions-1") == "table"
         and tag(prices, "prices") == "h1" and tag(prices, "prices-1") == "table"
         and rows == [["Page", "Id", "Kept by", "Renamed", "New id"],
                      ["costs", "questions", "heading: FAQ",
                       "table: Table 1.3 Questions", "questions-1"],
                      ["costs", "sources", "heading: Sources",
                       "table: Table 1.2 Sources", "sources-1"],
                      ["prices", "prices", "heading: Prices",
                       "table: Table 2.1 Prices", "prices-1"]]),
        ("and the mark htmlrepair.py puts on a heading with no id is gone",
         lambda: costs and all("ti-auto-id" not in text for text in
                               (costs, prices, output("md", "costs"),
                                output("md", "prices")))),
    ]


# A table split at its bands whose second group is laid out on half its
# columns, each cell across two, as Foundations of Information Systems'
# normal forms are.
NARROW_GROUP = """<!DOCTYPE html><html lang="en"><head><title>Forms</title></head>
<body><main><h1>Forms</h1>
<table><caption>Table 3.7 Third Normal Form</caption>
<colgroup><col style="width: 10%"><col style="width: 40%"><col style="width: 20%">
<col style="width: 30%"></colgroup>
<thead><tr><th colspan="4">Orders</th></tr></thead>
<tbody><tr><td>OrderID</td><td>Product</td><td>Price</td><td>CustomerID</td></tr>
<tr><td>101</td><td>Shirt</td><td>$75</td><td>1</td></tr>
<tr><td>102</td><td>Hat</td><td>$50</td><td>2</td></tr>
<tr><td colspan="4">Customers</td></tr>
<tr><td colspan="2">CustomerID</td><td colspan="2">CustomerName</td></tr>
<tr><td colspan="2">1</td><td colspan="2">John Doe</td></tr>
<tr><td colspan="2">2</td><td colspan="2">Jane Smith</td></tr></tbody></table>
</main></body></html>
"""


# A table whose groups are rows across it, its bands, each heading the
# rows below it: as tables.bands: column has them, the band a header cell
# spanning its rows in a first column of its own.
BALANCE_BANDS = """<!DOCTYPE html><html lang="en"><head><title>Money</title></head>
<body><main><h1>Money</h1>
<table><caption>Table 1.1 A Balance</caption>
<thead><tr><th>Item</th><th>Amount</th></tr></thead>
<tbody>
<tr><td colspan="2">Assets</td></tr>
<tr><td>Cash</td><td>5</td></tr>
<tr><td>Savings</td><td>7</td></tr>
<tr><td colspan="2">Liabilities</td></tr>
<tr><td>Loans</td><td>3</td></tr>
<tr><td>Bonds</td><td>2</td></tr></tbody></table>
</main></body></html>
"""


# A table that's all head rows, which table-headers.csv says has none: the
# filter makes it a body of them (demote_head).
HEAD_ROWS_ONLY = """<!DOCTYPE html><html lang="en"><head><title>Heads</title></head>
<body><main><h1>Heads</h1>
<table><caption>Table 2.1 Rates</caption>
<thead><tr><th>Year</th><th>Rate</th></tr><tr><th>2025</th><th>4%</th></tr></thead></table>
</main></body></html>
"""
HEAD_ROWS_ONLY_KEY = "83137db8429a1b219a4557b72ff31bccec58911ec0d94edbface1f5272914b54"


def case_narrow_group(work):
    """A part of a split table laid out on fewer columns than the table:
    a column no cell of the part begins in is closed up. And the book
    converted where Pandoc has no pandoc.TableBody, as 3.9 has none
    (3.10 added it), comes out the same, its tables' bands split,
    grouped, and a column (tables.bands), and a table of head rows alone
    declared to have none: the table filter makes their bodies, and Lua
    stopped on a call of nil."""
    # Pandoc 3.9's Lua, as far as this goes: an init.lua in the user data
    # folder, which Pandoc runs before a filter, takes the constructor away.
    data = place(work, "xdg")
    os.makedirs(place(data, "pandoc"))
    with open(place(data, "pandoc", "init.lua"), "w", encoding="utf-8") as fh:
        fh.write("pandoc.TableBody = nil\n")
    books = {}
    for name, env in (("book", None), ("without", dict(os.environ, XDG_DATA_HOME=data))):
        books[name] = place(work, name)
        os.makedirs(books[name])
        for page, text in (("forms", NARROW_GROUP), ("money", BALANCE_BANDS),
                           ("heads", HEAD_ROWS_ONLY)):
            with open(place(books[name], page + ".html"), "w", encoding="utf-8") as fh:
                fh.write(text)
        with open(place(books[name], "table-headers.csv"), "w", encoding="utf-8") as fh:
            fh.write("key,headers,split-at,caption-rows,part-captions,source,label\n"
                     + HEAD_ROWS_ONLY_KEY + ",none,,,,heads.html,Table 2.1 Rates\n")
        with open(place(books[name], "conversion.yaml"), "w",
                  encoding="utf-8") as fh:
            fh.write("targets:\n  html:\n    format: html\n"
                     "  grouped:\n    format: html\n    tables:\n      bands: group\n"
                     "  columned:\n    format: html\n    tables:\n      bands: column\n")
        run_in(books[name], "  contents:\n    - forms\n    - money\n    - heads\n", env=env)
    book = books["book"]
    page = read(book, "html", "forms.html") if exists(
        book, "html", "forms.html") else ""
    parts = re.findall(r"<table.*?</table>", page, re.S)
    grouped = read(book, "grouped", "forms.html") if exists(
        book, "grouped", "forms.html") else ""
    columned = read(book, "columned", "money.html") if exists(
        book, "columned", "money.html") else ""
    heads = read(book, "html", "heads.html") if exists(book, "html", "heads.html") else ""
    return [
        # The second part's cells each spanned two columns, columns 2 and 4
        # began in no cell: the Nu checker's "Table column 2 established
        # by element th has no cells beginning in it".
        ("a part laid out on fewer columns than the table spans none it "
         "doesn't begin a cell in, each column's width the two's",
         lambda: len(parts) == 2 and "colspan" not in parts[1]
         and re.findall(r'<col style="width: (\d+)%"', parts[1]) == ["50", "50"]
         and len(re.findall(r"<col ", parts[0])) == 4),
        ("without pandoc.TableBody, as in Pandoc 3.9, the book comes out the same, its "
         "tables' parts split, grouped, and its bands a column of row headers, and a table "
         "of head rows declared to have none a body of them",
         lambda: grouped.count("<tbody") == 2
         and columned.count('scope="rowgroup"') == 2
         and heads.count("<td") == 4 and "<th" not in heads.split("<table", 1)[-1]
         and all(same_pages(place(book, target), place(books["without"], target))
                 for target in ("html", "grouped", "columned"))),
    ]

def case_scheme_case(work):
    """A link whose scheme is in capitals, as a source may type it, is a
    link to another site, not a file of the book's."""
    os.makedirs(work)
    with open(place(work, "caps.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Capitals</title>'
                 '</head><body><main><h1>Capitals</h1><p>The <a href='
                 '"Http://example.org/study.pdf">study</a>, <a href='
                 '"HTTPS://example.org/">its site</a>, and <a href='
                 '"MAILTO:a@example.org">its authors</a>.</p><p><img src='
                 '"Http://example.org/chart.png" alt="A chart of the study\'s '
                 'findings"></p></main></body></html>\n')
    with open(place(work, "conversion.yaml"), "w",
              encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    run = run_in(work, "  contents:\n    - caps\n", arguments=("--allow-remote-pictures",))
    check = read(work, "output-check.csv") if exists(
        work, "output-check.csv") else ""
    return [
        # Each was taken for a file the book lacks: the output check's
        # link-to-missing-file, and the packager stopped the run.
        ("a link or a picture whose scheme is in capitals names no missing "
         "file, and the run packages the book",
         lambda: run.returncode == 0 and "link-to-missing-file" not in check
         and "not on disk" not in run.stdout + run.stderr
         and 'href="Http://example.org/study.pdf"' in read(
             work, "html", "caps.html")),
    ]

def case_compare_blocks(work):
    """compare-output.py sees a quotation that became a paragraph and a
    list that lost an item, which change no heading, table, or image."""
    page = ('<!DOCTYPE html><html lang="en"><head><title>Q</title></head><body>'
            '<h1>Q</h1>%s<ul><li>one</li><li>two<ol><li>a</li><li>b</li></ol>'
            '</li>%s</ul></body></html>')
    for name, quote, item in (("one", "<blockquote><p>Said.</p></blockquote>",
                               "<li>three</li>"),
                              ("two", "<p>Said.</p>", "")):
        os.makedirs(place(work, name))
        with open(place(work, name, "q.html"), "w",
                  encoding="utf-8") as fh:
            fh.write(page % (quote, item))
    run = started(["python3", os.path.join(ROOT, "util", "compare-output.py"),
                          place(work, "one"), place(work, "two")],
                         capture_output=True, text=True)
    same = started(["python3", os.path.join(ROOT, "util", "compare-output.py"),
                           place(work, "one"), place(work, "one")],
                          capture_output=True, text=True)
    return [
        ("a blockquote turned paragraph is reported",
         lambda: "blockquote_count" in run.stdout),
        ("a lost list item is reported, with each list's kind, depth, and items",
         lambda: "list_outline" in run.stdout and "ul1:3,ol2:2" in run.stdout
         and "ul1:2,ol2:2" in run.stdout),
        ("a page compared with itself still agrees",
         lambda: "Runs agree" in same.stdout),
    ]


def case_warc_direct(work):
    """A project whose part names a web archive in upstream/ as its from
    has it unpacked into the part's folder by its first run, which
    converts the pages; later runs leave the pages, the book from then
    on, alone. The archive alone in a folder isn't a project."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: unpacking needs html5lib or lxml", lambda: True)]
    spec = importlib.util.spec_from_file_location(
        "site_tests", os.path.join(HERE, "run-site-tests.py"))
    site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(site)
    page = ('<html lang="en"><head><title>{t}</title></head><body><nav><ul>'
            '<li><a href="/book/one.html">One</a></li>'
            '<li><a href="/book/two.html">Two</a></li></ul></nav>'
            '<main><h1>{t}</h1><p>The {t} page.</p></main></body></html>')
    archive = b"".join(site.warc_record(
        "https://example.org/book/%s.html" % name,
        "200 OK\r\nContent-Type: text/html", page.format(t=name.title()).encode())
        for name in ("one", "two"))
    config = "targets:\n  html:\n    format: html\n"

    def fresh(where):
        os.makedirs(os.path.join(where, "upstream"))
        with open(os.path.join(where, "upstream", "crawl.warc.gz"), "wb") as fh:
            fh.write(archive)
        with open(os.path.join(where, "conversion.yaml"), "w") as fh:
            fh.write(config)
        with open(os.path.join(where, "project.yaml"), "w") as fh:
            fh.write("project:\n  title: Mine\n  parts:\n    book:\n      kind: book\n"
                     "      from: upstream/crawl.warc.gz\n")

    def run(where, *flags):
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                               "--quiet", *flags], cwd=where,
                              capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def held(where, *names):
        folder = os.path.join(where, *names)
        return sorted(n for n in os.listdir(folder) if n.endswith(".html")) \
            if os.path.isdir(folder) else []
    fresh(work)
    first = run(work)
    pages = held(work, "src", "book")
    converted = held(work, "output", "html")
    corrected, second = "", None
    if pages:
        path = os.path.join(work, "src", "book", pages[0])
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace("page.", "page, corrected."))
        second = run(work)
        with open(os.path.join(work, "output", "html", pages[0]), encoding="utf-8") as fh:
            corrected = fh.read()
    checked = work + "-checked"
    fresh(checked)
    check = run(checked, "--check-only")
    # The archive and the settings alone in a folder, as a run once read.
    alone = work + "-alone"
    os.makedirs(alone)
    with open(os.path.join(alone, "crawl.warc.gz"), "wb") as fh:
        fh.write(archive)
    with open(os.path.join(alone, "conversion.yaml"), "w") as fh:
        fh.write(config)
    lone = run(alone)
    # The same archive with a request that sent a cookie, a dummy value
    # standing for a recording browser's sign-in.
    cookied = work + "-cookied"
    fresh(cookied)
    with open(os.path.join(cookied, "upstream", "crawl.warc.gz"), "ab") as fh:
        fh.write(site.warc_request("https://example.org/book/one.html",
                                   "Cookie: SID=dummycookie123"))
    warned = run(cookied)
    return [
        ("a part's WARC in upstream/ is unpacked into the part's folder by the project's "
         "first run", lambda: len(pages) == 2
         and "upstream/crawl.warc.gz unpacked into" in first.stderr
         or fail(first.stderr[-600:])),
        ("and its pages are converted in the same run",
         lambda: len(converted) >= 2),
        ("a later run converts the corrected page, doesn't unpack again, and says the "
         "folder no longer matches the archive",
         lambda: "corrected" in corrected and "unpacked into" not in second.stderr
         and "no longer matches" in second.stderr),
        ("the project's project.yaml is kept, the unpacker's beside the report",
         lambda: "Mine" in open(os.path.join(work, "project.yaml")).read()
         and os.path.isfile(os.path.join(work, "output", "reports", "book",
                                         "project-unpacked.yaml"))),
        ("--check-only says the archive would be unpacked, and unpacks nothing",
         lambda: "would be unpacked" in check.stderr + check.stdout
         and not held(checked, "src", "book")),
        ("the archive alone in a folder isn't a project: the run stops and unpacks "
         "nothing",
         lambda: lone.returncode != 0 and "isn't a project" in lone.stderr
         and sorted(os.listdir(alone)) == ["conversion.yaml", "crawl.warc.gz"]),
        ("the first run passes on the unpacker's warning of the cookies the archive "
         "holds, and never the cookie",
         lambda: warned.returncode == 0
         and "WARNING: crawl.warc.gz holds the cookies or tokens" in warned.stderr
         and "upstream/crawl.warc.gz, which holds them too" in warned.stderr
         and "dummycookie123" not in warned.stdout + warned.stderr
         or fail(warned.stderr[-600:])),
    ]


CC_MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="m" xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1">
<metadata><schema>IMS Common Cartridge</schema><schemaversion>1.1.0</schemaversion>
<lom xmlns="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest"><general><title>
<string language="en-US">A Course</string></title></general></lom></metadata>
<organizations><organization identifier="o" structure="rooted-hierarchy"><item identifier="root">
<item identifier="w1"><title>Week 1</title>
<item identifier="h1"><title>Readings</title></item>
<item identifier="i1" identifierref="ra"><title>Page A</title></item>
<item identifier="i2" identifierref="rb"><title>Read this week</title></item>
<item identifier="i3" identifierref="rd"><title>Discuss</title></item>
<item identifier="i4" identifierref="rl"><title>A site</title></item>
<item identifier="i5" identifierref="rp"><title>The guide</title></item>
</item>
<item identifier="w2"><title>Week 2</title>
<item identifier="i6" identifierref="rw"><title>The reading</title></item>
<item identifier="i7" identifierref="ra"><title>Page A again</title></item>
</item></item></organization></organizations>
<resources>
<resource identifier="ra" type="webcontent" href="wiki_content/a.html"><file href="wiki_content/a.html"/></resource>
<resource identifier="rb" type="webcontent" href="content/Read this week..html"><file href="content/Read this week..html"/></resource>
<resource identifier="rd" type="imsdt_xmlv1p1"><file href="d.xml"/></resource>
<resource identifier="rl" type="imswl_xmlv1p1"><file href="l.xml"/></resource>
<resource identifier="rp" type="webcontent" href="web_resources/The Guide.pdf"><file href="web_resources/The Guide.pdf"/></resource>
<resource identifier="rw" type="webcontent" href="web_resources/reading.docx"><file href="web_resources/reading.docx"/></resource>
<resource identifier="rc" type="webcontent" href="wiki_content/c.html"><file href="wiki_content/c.html"/></resource>
<resource identifier="re" type="webcontent" href="wiki_content/e.html"><file href="wiki_content/e.html"/></resource>
<resource identifier="rq" type="associatedcontent/imscc_xmlv1p1/learning-application-resource"><file href="non_cc_assessments/q.qti"/></resource>
<resource identifier="rpic" type="webcontent" href="web_resources/Uploaded Media/pic.png"><file href="web_resources/Uploaded Media/pic.png"/></resource>
<resource identifier="rchk" type="webcontent" href="web_resources/Setup Checklist.docx"><file href="web_resources/Setup Checklist.docx"/></resource>
</resources></manifest>"""


def case_cartridge(work):
    """A Common Cartridge unpacked and converted: Canvas's placeholders,
    queries, and text headers, a Brightspace page with no title, what
    isn't a page reported, and our own cartridge read back as the book it
    was built from."""
    import importlib.util
    import zipfile
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    page_a = ('<html><head><title>Page A</title></head><body><h2>A</h2>'
              '<p><img src="$IMS-CC-FILEBASE$/Uploaded%20Media/pic.png?canvas_=1&amp;canvas_qs_wrap=1" alt="A picture"></p>'
              '<p><a href="$IMS-CC-FILEBASE$/The%20Guide.pdf?canvas_download=1">the guide</a> and '
              '<a href="$WIKI_REFERENCE$/pages/e">page E</a>, with '
              '<a href="$IMS-CC-FILEBASE$/Setup%20Checklist.docx?canvas_=1">the checklist</a></p>'
              '</body></html>')
    page_b = ('<!DOCTYPE html><html><head><link rel="stylesheet" '
              'href="https://s.brightspace.com/lib/fonts/0.6.1/fonts.css"></head>'
              '<body><p>Read the chapter.</p></body></html>')
    unpublished = ('<html><head><title>C</title><meta name="workflow_state" '
                   'content="unpublished"/></head><body><p>Draft.</p></body></html>')
    listed_nowhere = '<html><head><title>E</title></head><body><p>E.</p></body></html>'
    course = os.path.join(work, "course.imscc")
    with zipfile.ZipFile(course, "w") as z:
        z.writestr("imsmanifest.xml", CC_MANIFEST)
        z.writestr("wiki_content/a.html", page_a)
        z.writestr("content/Read this week..html", page_b)
        z.writestr("wiki_content/c.html", unpublished)
        z.writestr("wiki_content/e.html", listed_nowhere)
        z.writestr("d.xml", "<topic/>")
        z.writestr("l.xml", '<webLink><title>A site</title><url href="https://example.org/"/></webLink>')
        z.writestr("web_resources/The Guide.pdf", b"%PDF-1.4 guide")
        z.writestr("web_resources/Uploaded Media/pic.png", ONE_PIXEL)
        z.write(os.path.join(FIXTURES, "metadata.docx"), "web_resources/reading.docx")
        z.write(os.path.join(FIXTURES, "tables.docx"), "web_resources/Setup Checklist.docx")
        z.writestr("non_cc_assessments/q.qti", "<questestinterop/>")
    def unpacked(folder, cartridge, *options, targets="  epub:\n    format: epub3\n"):
        """The cartridge unpacked as a project's book, and the project
        converted."""
        subprocess.run(["python3", os.path.join(BIN, "unpack-cartridge.py"), cartridge,
                        "-o", folder, *options], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n" + targets)
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                               "--quiet"], cwd=folder, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
    book = os.path.join(work, "book")
    run = unpacked(book, course)
    project = open(os.path.join(book, "project.yaml")).read() if exists(
        book, "project.yaml") else ""
    report = read(book, "unpack-report.csv") if exists(book, "unpack-report.csv") else ""
    page_b_out = read(book, "Read-this-week.html") if exists(
        book, "Read-this-week.html") else ""
    a_out = read(book, "html", "a.html") if exists(book, "html", "a.html") else ""
    checked = read(book, "output-check.csv") if exists(book, "output-check.csv") else ""
    epub_text = ""
    for root_dir, _, files in os.walk(book):
        for name in files:
            if name.endswith(".epub"):
                with zipfile.ZipFile(os.path.join(root_dir, name)) as z:
                    epub_text = "".join(z.read(n).decode("utf-8", "replace")
                                        for n in z.namelist()
                                        if n.endswith(".xhtml"))

    # The same cartridge with --linked-documents, which is the
    # unpacker's option: a run takes it from a part's from.
    linked = os.path.join(work, "linked")
    unpacked(linked, course, "--linked-documents")
    linked_project = open(os.path.join(linked, "project.yaml")).read() if exists(
        linked, "project.yaml") else ""
    linked_a = read(linked, "html", "a.html") if exists(linked, "html", "a.html") else ""
    linked_checked = read(linked, "output-check.csv") if exists(
        linked, "output-check.csv") else ""
    asked = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet",
                            "--check-only", "--linked-documents"], cwd=linked,
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)

    # Our own cartridge, read back.
    ours = os.path.join(work, "ours")
    convert(ours, "targets:\n  html:\n    format: html\n", arguments=["--zip"])
    back = os.path.join(work, "back")
    built = place(ours, "org.example.fixtures.imscc")
    if os.path.exists(built):
        unpacked(back, built, targets="")
    agree = subprocess.run(["python3", os.path.join(ROOT, "util", "compare-output.py"),
                            place(ours, "html"), place(back, "html")],
                           capture_output=True, text=True).stdout
    return [
        ("a cartridge unpacked as a project's book converts, the cartridge copied to the "
         "project's upstream/ and named as the part's from",
         lambda: run.returncode == 0 and exists(book, "html", "a.html")
         and os.path.isfile(os.path.join(book, "upstream", "course.imscc"))
         and 'file: "upstream/course.imscc"' in project
         or fail(run.stderr[-600:])),
        ("modules are groups, and a Canvas text header groups the entries "
         "after it", lambda: re.search(r'title: "Week 1"\s+items:\s+- title: '
                                       r'"Readings"\s+items:\s+- page: a', project)),
        ("a Word file in the outline is a source, and converts",
         lambda: exists(book, "reading.docx") and exists(book, "html", "reading.html")),
        ("a page with no title takes the outline's, and a dotted file name "
         "ends cleanly", lambda: "<title>Read this week</title>" in page_b_out),
        ("Canvas's placeholders and queries resolve, and the linked file is "
         "copied with the page under its safe name",
         lambda: "Uploaded-Media/pic.png" in a_out
         and 'href="web_resources/The-Guide.pdf"' in a_out
         and exists(book, "html", "web_resources", "The-Guide.pdf")
         and 'href="e.html"' in a_out),
        ("the output check counts a linked file that's on disk as there",
         lambda: checked and "html/a.html,link-to-missing-file" not in checked),
        ("an EPUB keeps a link to a file as its text, and the output check "
         "reports it", lambda: "the guide" in epub_text
         and re.search(r'data-file="web_resources/The[ -]Guide\.pdf"', epub_text)
         and not re.search(r'href="[^"]*Guide\.pdf"', epub_text)
         and "link-to-file-dropped" in checked),
        ("a linked Word file stays a file by default, and the report says "
         "the switch would make it a page",
         lambda: 'href="web_resources/Setup-Checklist.docx"' in a_out
         and "linked-document-kept" in report),
        ("--linked-documents given to a run stops it, naming the part's from as its place",
         lambda: asked.returncode != 0 and "options: [--linked-documents]" in asked.stderr),
        ("with --linked-documents it's a page beneath the page linking to it, "
         "titled by the link, in the HTML and the EPUB",
         lambda: re.search(r'- title: "Page A"\s+items:\s+- page: a\s+'
                           r'title: "Page A"\s+- page: Setup-Checklist\s+'
                           r'title: "the checklist"', linked_project)
         and 'href="Setup-Checklist.html"' in linked_a
         and exists(linked, "html", "Setup-Checklist.html")
         and "Setup Checklist.docx" not in linked_checked
         and "Setup-Checklist.docx" not in linked_checked),
        ("a page listed twice is in the book once, and the report says so",
         lambda: project.count("page: a\n") == 1 and "listed-twice" in report),
        ("what isn't a page is reported: discussion, web link, file, test bank",
         lambda: all(k in report for k in ("discussion", "web-link",
                                           "file-in-outline",
                                           "unlisted-assessment"))),
        ("an unpublished page is left out; one the outline doesn't list is kept",
         lambda: not exists(book, "c.html") and "page: e" in project
         and "not-in-outline" in report),
        ("our own cartridge converts back to the book it was built from",
         lambda: os.path.exists(built) and "Runs agree" in agree),
    ]


def case_zip(work):
    """A plain zip of a book's files, named as a part's from: extracted
    into the part's folder with the folder around it dropped, nothing let
    outside it, the project's own settings the ones read, a browser's
    save in a zip unpacked as one, and a slide deck, which is a zip too,
    read as a deck."""
    import importlib.util
    import zipfile
    os.makedirs(work)

    def project(name, archive, targets="html:\n    format: html"):
        folder = os.path.join(work, name)
        os.makedirs(os.path.join(folder, "upstream"))
        with open(os.path.join(folder, "project.yaml"), "w") as fh:
            fh.write("project:\n  title: A Book\n  parts:\n    book:\n      kind: book\n"
                     "      from:\n"
                     f"        file: upstream/{archive}\n        unpacker: archive\n")
        with open(os.path.join(folder, "conversion.yaml"), "w") as fh:
            fh.write(f"targets:\n  {targets}\n")
        return folder, zipfile.ZipFile(os.path.join(folder, "upstream", archive), "w")

    def run(where):
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                               "--quiet"], cwd=where, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL)
    book, z = project("book", "My Book.zip")
    with z:
        z.writestr("My Book/ch1.md", "# One\n\n![A dot](images/dot.png)\n")
        z.writestr("My Book/ch2.md", "# Two\n\nThe first draft.\n")
        z.writestr("My Book/images/dot.png", ONE_PIXEL)
        z.writestr("My Book/conversion.yaml", "targets:\n  md:\n    format: markdown\n")
        z.writestr("My Book/.DS_Store", "junk")
        z.writestr("__MACOSX/My Book/._ch1.md", "junk")
        z.writestr("../evil.txt", "outside")
    sources = os.path.join(book, "src", "book")
    first = run(book)
    if os.path.exists(os.path.join(sources, "ch2.md")):
        with open(os.path.join(sources, "ch2.md"), "w") as fh:
            fh.write("# Two\n\nThe corrected draft.\n")
    second = run(book)
    empty, z = project("empty", "handouts.zip")
    with z:
        z.writestr("handouts/slides.pdf", b"%PDF-1.4")
    none = run(empty)
    deck = os.path.join(work, "deck")
    os.makedirs(os.path.join(deck, "src", "slides"))
    with zipfile.ZipFile(os.path.join(deck, "src", "slides", "talk.pptx"), "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
    deck_run = run(deck)
    # An OpenStax DOCX download: two folders around the Word files.
    openstax, z = project("openstax", "Book_-_DOCX_Customization.zip")
    with z:
        for name in ("tables.docx", "metadata.docx"):
            z.write(os.path.join(FIXTURES, name),
                    "Book_-_DOCX_Customization/book/" + name)
    run(openstax)
    saved, z = project("saved", "site.zip")
    with z:
        z.writestr("Intro _ Site.html", '<!DOCTYPE html>\n<!-- saved from url=(0036)'
                   'https://example.org/book/intro.html -->\n<html lang="en"><head>'
                   '<title>Intro | Site</title></head><body><main><h1>Intro</h1>'
                   '<p>Hello.</p></main></body></html>')
        z.writestr("Intro _ Site_files/style.css", "body { }")
    saved_run = run(saved)
    saved_sources = os.path.join(saved, "src", "book")
    saved_pages = [n for n in os.listdir(saved_sources) if n.endswith(".html")] \
        if os.path.isdir(saved_sources) else []
    saved_again = run(saved)
    # An archive nothing names: among the sources, where none is read,
    # and in upstream/. A tar by its short ending is told as one.
    among = os.path.join(work, "among")
    os.makedirs(os.path.join(among, "src", "book"))
    with zipfile.ZipFile(os.path.join(among, "src", "book", "chapters.zip"), "w") as z:
        z.writestr("ch1.md", "# One\n")
    among_run = run(among)
    among_after = sorted(os.listdir(os.path.join(among, "src", "book")))
    os.makedirs(os.path.join(among, "upstream"))
    os.rename(os.path.join(among, "src", "book", "chapters.zip"),
              os.path.join(among, "upstream", "chapters.zip"))
    unnamed_run = run(among)
    import tarfile
    short = os.path.join(work, "short")
    os.makedirs(os.path.join(short, "upstream"))
    with open(os.path.join(short, "ch1.md"), "w") as fh:
        fh.write("# One\n")
    with tarfile.open(os.path.join(short, "upstream", "chapters.tbz2"), "w:bz2") as t:
        t.add(os.path.join(short, "ch1.md"), "chapters/ch1.md")
    os.remove(os.path.join(short, "ch1.md"))
    with open(os.path.join(short, "project.yaml"), "w") as fh:
        fh.write("project:\n  parts:\n    book:\n      kind: book\n"
                 "      from: upstream/chapters.tbz2\n")
    short_run = run(short)
    report_path = os.path.join(book, "output", "reports", "book", "unpack-report.csv")
    report = open(report_path, encoding="utf-8-sig").read() \
        if os.path.exists(report_path) else ""
    report_marked = os.path.exists(report_path) and open(
        report_path, "rb").read(3) == b"\xef\xbb\xbf"
    return [
        ("an archive among a part's sources isn't unpacked, and the run that finds nothing "
         "to convert says to move it to upstream/ and name it; one in upstream/ that no "
         "part names, to name it; each with the lines for project.yaml",
         lambda: among_run.returncode != 0 and among_after == ["chapters.zip"]
         and "src/book/ holds 1 file(s) a run unpacks (chapters.zip)" in among_run.stderr
         and "      from: upstream/chapters.zip\n" in among_run.stderr
         and unnamed_run.returncode != 0
         and "upstream/ holds 1 file(s) a run unpacks (chapters.zip)" in unnamed_run.stderr
         and "      from: upstream/chapters.zip\n" in unnamed_run.stderr
         or fail(among_run.stderr[-400:] + unnamed_run.stderr[-400:])),
        ("a tar named .tbz2 is told as an archive from its name, and unpacked",
         lambda: os.path.isfile(os.path.join(short, "output", "html", "ch1.html"))
         or fail(short_run.stderr[-400:])),
        ("a zip named as a part's from is extracted into the part's folder, the folder "
         "around it dropped, and converted",
         lambda: "upstream/My Book.zip unpacked into" in first.stderr
         and os.path.exists(os.path.join(sources, "ch1.md"))
         and os.path.exists(os.path.join(sources, "images", "dot.png"))
         and not os.path.exists(os.path.join(sources, "My Book"))
         and os.path.exists(os.path.join(book, "output", "html", "ch1.html"))
         or fail(first.stderr[-600:])),
        ("macOS's litter stays out",
         lambda: not os.path.exists(os.path.join(sources, "__MACOSX"))
         and not os.path.exists(os.path.join(sources, ".DS_Store"))),
        ("an entry that would land outside the part's folder is refused and reported",
         lambda: not any(name == "evil.txt" for _root, _dirs, names in os.walk(work)
                         for name in names)
         and "unsafe-path" in report),
        ("in unpack-report.csv, which starts with a byte-order mark, for Excel",
         lambda: report_marked),
        ("the project's own conversion.yaml is the one read, the zip's left among the "
         "sources",
         lambda: os.path.exists(os.path.join(sources, "conversion.yaml"))
         and "html" in open(os.path.join(book, "conversion.yaml")).read()
         and not os.path.exists(os.path.join(book, "output", "md"))),
        ("a later run converts a correction and doesn't extract again",
         lambda: "corrected" in open(os.path.join(book, "output", "html", "ch2.html")).read()
         and "unpacked into" not in second.stdout + second.stderr),
        ("a zip with no sources stops the run",
         lambda: none.returncode != 0
         and not os.path.exists(os.path.join(empty, "output", "html"))
         or fail(str(none.returncode) + none.stderr[-600:])),
        ("a zip of a browser's save goes through unpack-site.py: pages named "
         "from their addresses, not the browser's file names, the unpacker's project.yaml "
         "beside the report naming no folder of the run's own, and a later run not taking "
         "the part's folder for changed",
         lambda: ("saved from a browser" in saved_run.stderr
                  and len(saved_pages) == 1 and "_" not in saved_pages[0]
                  and os.path.exists(os.path.join(saved, "output", "html", saved_pages[0]))
                  and "output/work" not in open(os.path.join(
                      saved, "output", "reports", "book", "project-unpacked.yaml")).read()
                  and "no longer matches" not in saved_again.stderr
                  and "saved from a browser" not in saved_again.stderr)
         or fail(saved_run.stderr[-600:] + saved_again.stderr[-300:]))
        if importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")
        else ("skip: a browser's save in a zip needs html5lib or lxml", lambda: True),
        ("Word files two folders deep, as OpenStax zips them, are sources "
         "and convert",
         lambda: os.path.exists(os.path.join(openstax, "src", "book", "tables.docx"))
         and all(os.path.exists(os.path.join(openstax, "output", "html", name))
                 for name in ("tables.html", "metadata.html"))
         and not os.path.exists(os.path.join(openstax, "src", "book",
                                             "Book_-_DOCX_Customization"))),
        ("a slide deck is a zip but not an archive to unpack: a folder of decks is "
         "slides, and one that isn't a deck says so",
         lambda: "unpacked" not in deck_run.stderr.lower()
         and not any(name == "[Content_Types].xml" for _root, _dirs, names in os.walk(deck)
                     for name in names)
         and "Slides: 1 PowerPoint deck(s)" in deck_run.stderr
         and "talk.pptx couldn't be read as a PowerPoint deck" in deck_run.stderr
         or fail(deck_run.stderr[-600:])),
    ]


MATHJAX2 = """<!DOCTYPE html><html lang="en"><head><title>Growth</title></head><body><main><h1>Growth</h1>
<p>Inline <span class="MathJax" id="MathJax-Element-1-Frame"><nobr><span class="math" id="MathJax-Span-1"><span><span class="mrow" id="MathJax-Span-2"><span class="msubsup" id="MathJax-Span-3"><span style="position: absolute; top: -4.0em;"><span class="mi" id="MathJax-Span-4">k</span></span><span style="position: absolute; top: -4.4em;"><span class="mn" id="MathJax-Span-5">2</span></span></span><span class="mo" id="MathJax-Span-6">+</span><span class="mfrac" id="MathJax-Span-7"><span style="position: absolute; top: -3.4em;"><span class="mn" id="MathJax-Span-9">2</span></span><span style="position: absolute; top: -4.6em;"><span class="mn" id="MathJax-Span-8">1</span></span></span></span></span></span></nobr></span> ends here.</p>
<div class="MathJax_Display" style="text-align: center;"><span class="MathJax" id="MathJax-Element-2-Frame"><span class="math" id="MathJax-Span-10"><span class="mrow" id="MathJax-Span-11"><span class="mtable" id="MathJax-Span-12"><span style="position: absolute; top: -5.0em;"><span class="mtd" id="MathJax-Span-13"><span class="mn" id="MathJax-Span-14">4</span></span></span><span style="position: absolute; top: -3.0em;"><span class="mtd" id="MathJax-Span-17"><span class="mn" id="MathJax-Span-18">11</span></span></span><span style="position: absolute; top: -5.0em;"><span class="mtd" id="MathJax-Span-15"><span class="mtext" id="MathJax-Span-16">base</span></span></span><span style="position: absolute; top: -3.0em;"><span class="mtd" id="MathJax-Span-19"><span class="mtext" id="MathJax-Span-20">step</span></span></span></span></span></span></span></div>
<p>With its TeX <span class="MathJax" id="MathJax-Element-3-Frame"><span class="math" id="MathJax-Span-21"><span class="mi" id="MathJax-Span-22">x</span></span></span><script type="math/tex" id="MathJax-Element-3">x+1</script> kept.</p>
</main></body></html>
"""


def case_mathjax2(work):
    """A formula as MathJax 2 drew it is rebuilt as MathML: children in
    the formula's order, a lone script named by where it sits, a table's
    rows found again; a rendering beside its TeX is dropped. And the
    Markdown the page becomes reads back."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "growth.html"), "w", encoding="utf-8") as fh:
        fh.write(MATHJAX2)
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  md:\n    format: markdown\n")
    run = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                         cwd=work, capture_output=True, text=True,
                         stdin=subprocess.DEVNULL)
    page = read(work, "html", "growth.html") if exists(work, "html", "growth.html") else ""
    back = work + "-back"
    if exists(work, "md"):
        shutil.copytree(place(work, "md"), back)
        with open(place(back, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        try:
            started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                           cwd=back, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=120)
        except subprocess.TimeoutExpired:
            pass
    again = read(back, "html", "growth.html") if exists(back, "html", "growth.html") else ""
    fraction = re.search(r"<mfrac>\s*<mn>1</mn>\s*<mn>2</mn>\s*</mfrac>", page)
    return [
        ("MathJax's rendering becomes MathML, and none of it is left",
         lambda: page.count("<math") == 3 and 'class="MathJax' not in page
         and "formula(s) rebuilt" in run.stderr),
        ("children follow the formula's order, not the layout's",
         lambda: bool(fraction)),
        ("a lone script drawn as msubsup is a superscript",
         lambda: re.search(r"<msup>\s*<mi>k</mi>\s*<mn>2</mn>\s*</msup>", page)),
        ("a table's rows are found again from its cells' heights",
         lambda: len(re.findall(r"<mtr>", page)) == 2
         and re.search(r"<mtr>\s*<mtd[^>]*>\s*<mn>4</mn>\s*</mtd>\s*<mtd[^>]*>"
                       r"\s*<mtext[^>]*>base", page)),
        ("a rendering beside its TeX is dropped, so the formula is there once",
         lambda: "x+1" in page.replace(" ", "") and page.count(">x<") <= 1),
        ("the Markdown the page becomes reads back, math and all",
         lambda: again.count("<math") == 3),
    ]


MATH_WORDS = """<!DOCTYPE html><html lang="en"><head><title>Value</title></head><body><main><h1>Value</h1>
<p>Value is <math xmlns="http://www.w3.org/1998/Math/MathML"><mi mathvariant="normal">Value</mi><mo>=</mo><mfrac><mi mathvariant="normal">Benefits</mi><mi mathvariant="normal">Price</mi></mfrac></math>, and the area is <math xmlns="http://www.w3.org/1998/Math/MathML"><mo>&#x222B;</mo><mi>sin</mi><mi>x</mi><mi>dx</mi></math>.</p>
</main></body></html>
"""
MATH_WORDS_MATHJAX = """<!DOCTYPE html><html lang="en"><head><title>Moles</title></head><body><main><h1>Moles</h1>
<p>A mole is <span class="MathJax" id="MathJax-Element-1-Frame"><nobr><span class="math" id="MathJax-Span-1"><span><span class="mrow" id="MathJax-Span-2"><span class="mn" id="MathJax-Span-3">1</span><span class="mi" id="MathJax-Span-4">mol</span></span></span></span></nobr></span> of it.</p>
</main></body></html>
"""


def case_notag(work):
    """\\notag, amsmath's other name for \\nonumber, which texmath doesn't
    read, written as \\nonumber when a page is read (math-repair.lua): in
    a formula, and in a raw piece that is one bare display-math
    environment, so each is MathML in HTML where Pandoc wrote its TeX; and
    \\\\notag, a line's end and the letters, left as it is."""
    os.makedirs(work)
    with open(place(work, "lines.md"), "w", encoding="utf-8") as fh:
        fh.write("# Lines\n\nInline, $x = 1 \\notag$.\n\n$$y = 2 \\notag$$\n\n"
                 "\\begin{align}\na &= b \\notag \\\\\nc &= d\n\\end{align}\n")
    with open(place(work, "rows.md"), "w", encoding="utf-8") as fh:
        fh.write("# Rows\n\n$$\\begin{aligned} z \\\\notag y \\end{aligned}$$\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
            cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    page = read(work, "html", "lines.html") if exists(work, "html", "lines.html") else ""
    rows = read(work, "html", "rows.html") if exists(work, "html", "rows.html") else ""
    return [
        ("each formula, the bare align among them, is MathML, with no \\notag left",
         lambda: page.count("<math") == 3 and "notag" not in page and "mtable" in page),
        ("\\\\notag left as a line's end and the letters",
         lambda: "<mi>t</mi><mi>a</mi><mi>g</mi>" in rows and "nonumber" not in rows),
    ]


def case_math_words(work):
    """A word in a formula's identifier, an <mi> of more than two letters,
    is written whole and upright, as the page shows it, where Pandoc made
    it italic letters; two letters, and a name Pandoc keeps whole, are
    left to it. A formula MathJax drew gets the same once it's MathML
    again, on a page of its own, so each is seen to."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    for name, markup in (("value.html", MATH_WORDS), ("moles.html", MATH_WORDS_MATHJAX)):
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(markup)
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    page = read(work, "html", "value.html") if exists(work, "html", "value.html") else ""
    moles = read(work, "html", "moles.html") if exists(work, "html", "moles.html") else ""
    return [
        ("a word is text, whole and upright",
         lambda: all(re.search(r'<mtext mathvariant="normal">%s</mtext>' % w, page)
                     for w in ("Value", "Benefits", "Price"))
         and "<mi>V</mi>" not in page),
        ("a name Pandoc keeps whole, and two letters, are Pandoc's",
         lambda: re.search(r"<mi[^>]*>sin</mi>", page)
         and re.search(r"<mi>d</mi>\s*<mi>x</mi>", page)),
        ("so is a word in a formula MathJax drew, once it's MathML again",
         lambda: re.search(r"<mn>1</mn>\s*<mtext[^>]*>mol</mtext>", moles)),
    ]


EMPTY_ROWS = """<!DOCTYPE html><html lang="en"><head><title>Bars</title></head><body><main><h1>Bars</h1>
<p>Evaluated, <math xmlns="http://www.w3.org/1998/Math/MathML"><msubsup><mo>|</mo><mtable><mtr><mtd><mn>0</mn></mtd></mtr><mtr><mtd></mtd></mtr></mtable><mtable><mtr><mtd></mtd></mtr><mtr><mtd><mn>2</mn></mtd></mtr></mtable></msubsup></math> is the bar.</p>
<p>And in a display, <math xmlns="http://www.w3.org/1998/Math/MathML" display="block"><msubsup><mo>|</mo><mtable><mtr><mtd><mn>1</mn></mtd></mtr><mtr><mtd></mtd></mtr></mtable><mtable><mtr><mtd></mtd></mtr><mtr><mtd><mn>3</mn></mtd></mtr></mtable></msubsup></math> too.</p>
</main></body></html>
"""


def case_empty_rows(work):
    """An evaluation bar as OpenStax writes it, its limits in mtables of
    two rows, one empty, which texmath writes with an empty line before the
    matrix's end: the markdown target writes the empty line as {}, so the
    page reads back with each formula whole, where the Markdown reader had
    ended the paragraph there, the formula read back as text and raw TeX;
    and the asciidoc target, which writes a formula in text on one line,
    writes the row as {} too, so LaTeX, for which \\\\ before a matrix's end
    makes no row, sets it."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "bars.html"), "w", encoding="utf-8") as fh:
        fh.write(EMPTY_ROWS)
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  md:\n    format: markdown\n  adoc:\n    format: asciidoc\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    md = read(work, "md", "bars.md") if exists(work, "md", "bars.md") else ""
    adoc = read(work, "adoc", "bars.adoc") if exists(work, "adoc", "bars.adoc") else ""

    def back(source, reader):
        """The MathML Pandoc makes of the target's file read back."""
        done = started(["pandoc", "-f", reader, "-t", "html", *pandocversion.mathml()],
                              input=source, capture_output=True, text=True)
        return done.stdout if done.returncode == 0 else ""
    md_back, adoc_back = back(md, "markdown"), back(adoc, "asciidoc")
    rows = r"<mtr>\s*<mtd[^>]*>\s*</mtd>\s*</mtr>"
    return [
        ("the markdown target writes an empty row as {}, no empty line in a formula",
         lambda: md.count("\\\\\n{}\n\\end{matrix}") == 2 and "$|_{" in md
         and not re.search(r"\\\\\s*\n\s*\n\s*\\end", md)),
        ("read back, each formula is whole, its empty rows kept",
         lambda: md_back.count("<math") == 2 and len(re.findall(rows, md_back)) == 4
         and "$" not in re.sub(r"<[^>]+>", "", md_back)),
        ("the asciidoc target writes the row as {} in a formula in text and a display, "
         "which reads back with its empty rows",
         lambda: "0 \\\\ {} \\end{matrix}" in adoc and "1 \\\\\n{}\n\\end{matrix}" in adoc
         and adoc_back.count("<math") == 2 and len(re.findall(rows, adoc_back)) == 4),
    ]


OWN_LINE_HTML = """<!DOCTYPE html><html lang="en"><head><title>Lesson One</title></head><body><main>
<div style="padding:2rem;background:#122B54;"><p style="font-weight:700;color:#C7F3FF;">Micro-Credential</p>
<h1 style="color:#FFFFFF;">Lesson One</h1></div>
<h2 id="part-1" style="color:#122B54;"><span style="display:block;font-weight:700;color:#0064E0;">Part I</span>Lesson Overview</h2>
<p style="margin:0;"><span style="display:block;font-weight:700;">Key Idea</span>This lesson opens the course.</p>
<p>Before <span style="DISPLAY: Flex; color:#0064E0">set apart</span> after, and <span style="display:inline-block">beside</span>it.</p>
<p><span style="display:block">Alone</span></p>
<h2><span style="display:block">Step 1:</span>Begin</h2>
<p>Bars<span style="display:block;width:3%;background:#35E791"></span><span style="display:block;width:97%;background:#5D9BDC"></span></p>
<p><span style="display:block;background:#35E791"></span>About 3%</p>
<div style="background:#F1FCFF;"><p>A light box.</p></div>
</main></body></html>
"""


def case_own_line_spans(work):
    """A span an HTML page's style sets on a line of its own, a label over a
    heading or a paragraph, keeps the line (html-source.lua): a line break
    on each side in its paragraph, where something is there to be kept
    apart, a space beside it taken in, and in a heading, which a table of
    contents reads, a colon and a space, or a space alone after
    punctuation; where it is alone, or set inline, or nothing shows on a
    side of it but an empty span (a bar, a swatch), nothing. Its
    display goes from the style that's left, the break doing its work. In
    a page, Markdown, and Word; and the page read again is the same. And a
    background of the page's own that the light mode's text doesn't read
    on, a navy banner whose paragraph's light color the reader dropped,
    gets the dark mode's text in both modes (own-colors.lua), where a light
    one keeps the class it had."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "lesson.html"), "w", encoding="utf-8") as fh:
        fh.write(OWN_LINE_HTML)
    convert(work, "targets:\n  html:\n    format: html\n  md:\n    format: markdown\n"
                  "  word:\n    format: docx\n", fixtures=())
    page = read(work, "html", "lesson.html") if exists(work, "html", "lesson.html") else ""
    md = read(work, "md", "lesson.md") if exists(work, "md", "lesson.md") else ""
    word = ""
    if exists(work, "word", "lesson.docx"):
        with zipfile.ZipFile(place(work, "word", "lesson.docx")) as docx:
            word = docx.read("word/document.xml").decode("utf-8")
    flat = re.sub(r"\s+", " ", page)
    again = beside(work, "again")
    back = ""
    if page:
        os.makedirs(again)
        with open(place(again, "lesson.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        convert(again, "targets:\n  md:\n    format: markdown\n", fixtures=())
        back = read(again, "md", "lesson.md") if exists(again, "md", "lesson.md") else ""

    def word_text(markup):
        # Each paragraph's text, a line break as a newline.
        return ["".join(text or "\n" for text, _ in
                        re.findall(r"<w:t[^>]*>([^<]*)</w:t>|(<w:br ?/>)", para))
                for para in re.findall(r"<w:p[ >].*?</w:p>", markup, re.S)]
    words = word_text(word)
    return [
        ("in a heading, a colon and a space set the label and the heading's words apart, "
         "a space alone after punctuation",
         lambda: re.search(r'<h2[^>]*id="part-1"[^>]*><strong>Part I</strong>: Lesson '
                           r'Overview</h2>', flat) is not None
         and "## **Part I**: Lesson Overview" in md
         and re.search(r"<h2[^>]*>Step 1: Begin</h2>", flat) is not None),
        ("in a paragraph, a line break on each side, where there's something on that side, "
         "and a space beside it taken in",
         lambda: "<p><strong>Key Idea</strong><br /> This lesson opens" in flat
         and re.search(r'<p>Before<br /> <span style="color:#0064E0;[^"]*">set apart</span>'
                       r'<br /> after,', flat) is not None
         and "**Key Idea**\\\nThis lesson opens" in md
         and "Before\\\n[set apart]{" in md and "}\\\nafter, and" in md),
        ("a span alone in its paragraph, one set inline, and one with nothing showing "
         "on a side but an empty span gets no break",
         lambda: "<p>Alone</p>" in flat
         and '<span style="display:inline-block">beside</span>it.' in flat
         and re.search(r"<p>Bars<span[^>]*></span><span[^>]*></span></p>", flat) is not None
         and re.search(r'<p><span[^>]*background:#35E791[^>]*></span>About 3%</p>',
                       flat) is not None),
        ("Word has the line break too, and the heading's colon",
         lambda: "Key Idea\nThis lesson opens the course." in words
         and "Part I: Lesson Overview" in words),
        ("the page read again has the same breaks, none added",
         lambda: all(line in back for line in (
             "## **Part I**: Lesson Overview {", "**Key Idea**\\\nThis lesson opens",
             "Before\\\n[set apart]{", "}\\\nafter, and ", "\nAlone\n"))
         and back.count("\\\n") == md.count("\\\n")),
        ("a navy background whose paragraph's own light color the reader dropped gets the "
         "dark mode's text in both modes, and a light one keeps own-background",
         lambda: re.search(r'<div class="own-dark-background" style="padding:2rem;'
                           r'background:#122B54; color: #fdfdfd">', flat) is not None
         and '<div class="own-background" style="background:#F1FCFF;">' in flat),
    ]


HEADED_DIVS_HTML = """<!DOCTYPE html><html lang="en"><head><title>Boxes</title></head><body><main>
<h1>Boxes</h1>
<div style="padding:1.5rem;background:#122B54;"><h3 id="whats-next" style="color:#FFFFFF;">What Comes Next</h3><p style="color:#FFFFFF;">The next lesson is on ethics.</p></div>
<div style="padding:1rem;border:2px solid #122B54;"><h3 style="color:#122B54;">Skill Check</h3><p>Try a tool.</p></div>
<div class="note"><h3>Plain Heading</h3><p>A note.</p></div>
</main></body></html>
"""


DETAILS_COLORS_HTML = """<!DOCTYPE html><html lang="en"><head><title>Answers</title></head><body><main>
<h1>Answers</h1>
<details style="margin:1rem 0;background:#F7FAF3;border:1px solid #DEEDCE;"><summary style="font-weight:700;color:#1F5151;">Sample answer</summary><div><p>The road <span style="color:#122B54;">was</span> many roads.</p></div></details>
<details class="dark" style="background:#122B54;"><summary>Dark box</summary><p>Its text.</p></details>
<details><summary style="color:#1F5151;">Plain box</summary><p>Plain text.</p></details>
</main></body></html>
"""


def case_details_colors(work):
    """A <details> box's own colors in dark mode (own-colors.lua): kept as
    raw tags (html-raw.lua), it is read from its opening tag's style as an
    element is, and what stands between its tags is what's inside it. A
    light box gets own-background, what's in it left as the source colored
    it, where dark mode had put its light text on the light box; a navy box
    the dark mode's text in both modes; a box with no background of its own
    leaves its summary's own color a partner for dark mode. And the page
    read again is the same."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "answers.html"), "w", encoding="utf-8") as fh:
        fh.write(DETAILS_COLORS_HTML)
    convert(work, "targets:\n  html:\n    format: html\n", fixtures=())
    page = read(work, "html", "answers.html") if exists(work, "html", "answers.html") else ""
    flat = re.sub(r"\s+", " ", page)
    again = beside(work, "again")
    back = ""
    if page:
        os.makedirs(again)
        with open(place(again, "answers.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        convert(again, "targets:\n  html:\n    format: html\n", fixtures=())
        back = read(again, "html", "answers.html") if exists(again, "html", "answers.html") else ""
    back = re.sub(r"\s+", " ", back)

    def body(markup):
        found = re.search(r"<main>.*</main>", markup)
        return found.group(0) if found else ""
    return [
        ("a light box gets own-background, and what's in it is left as the source "
         "colored it",
         lambda: '<details style="margin:1rem 0;background:#F7FAF3;border:1px solid #DEEDCE;" '
                 'class="own-background">' in flat
         and '<summary style="font-weight:700;color:#1F5151;">' in flat
         and '<span style="color:#122B54;">was</span>' in flat),
        ("a navy box gets the dark mode's text in both modes, its own class kept",
         lambda: '<details class="dark own-dark-background" style="background:#122B54; '
                 'color: #fdfdfd">' in flat),
        ("in a box with no background of its own, the summary's own color gets its "
         "partner",
         lambda: re.search(r'<summary style="color:#1F5151; color: light-dark\(#1F5151, '
                           r'#[0-9a-f]{6}\)">', flat) is not None),
        ("the page read again is the same",
         lambda: bool(back) and body(back) == body(flat)),
    ]


RAW_TAGS_CHECKED_MD = """# Raw tags

A page with raw tags kept whole.

```{=html}
<textarea style="background: #fff; class='" title=' x onclick=void(0) '>
```

Inside the first.

```{=html}
</textarea>
```

```{=html}
<math style="background: #fff; class='" title=' x onclick=void(0) '>
```

Inside the second.

```{=html}
</math>
```

<details style="background:#F7FAF3"><summary>Answer</summary>

The answer.

</details>
"""


def case_raw_tags_as_checked(work):
    """A raw tag is written as the page's check of what can run in a
    browser read it (lib/activecontent.py), which reads the page before
    the targets' filters run. own-colors.lua wrote its class into a raw
    tag kept whole from a Markdown page, a <textarea> or a <math> with
    single quotes, inside another attribute's value, which made a word
    in that value an event handler: --no-active-content passed it, and
    the page and the EPUB held it. Now own-colors.lua reads only
    <details> and <summary> as Pandoc writes them, and the built page
    and EPUB hold nothing the check finds, the <details> box still
    given its class."""
    import activecontent
    os.makedirs(work)
    with open(place(work, "raw.md"), "w", encoding="utf-8") as fh:
        fh.write(RAW_TAGS_CHECKED_MD)
    result = convert(work, "targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n",
                     arguments=("--no-active-content",), fixtures=())
    page = read(work, "html", "raw.html") if exists(work, "html", "raw.html") else ""
    chapters = []
    if exists(work, "epub", "org.example.fixtures.epub"):
        with zipfile.ZipFile(place(work, "epub", "org.example.fixtures.epub")) as z:
            chapters = [z.read(n).decode("utf-8") for n in z.namelist()
                        if n.endswith(".xhtml") and "/text/" in n]

    def found(markup):
        rows = activecontent.clean_html(markup)[1]
        if rows:
            print(f"  found: {rows}")
        return rows
    return [
        ("the run succeeds under --no-active-content",
         lambda: result.returncode == 0 or fail(result.stderr[-600:])),
        ("the built page holds nothing the check finds, its raw tags as written",
         lambda: bool(page) and not found(page)
         and "title=' x onclick=void(0) '" in page),
        ("the EPUB's chapters hold nothing the check finds",
         lambda: bool(chapters) and not any(found(c) for c in chapters)),
        ("the <details> box still gets its class",
         lambda: '<details style="background:#F7FAF3" class="own-background">' in page),
    ]


HEADED_DIVS_BANNER = """<!DOCTYPE html><html lang="en"><head><title>Course Syllabus</title></head><body><main>
<div style="padding:2rem;background:#122B54;"><p style="color:#C7F3FF;">The Course</p><h1 style="margin:0;font-size:2.1rem;color:#FFFFFF;">A Journey</h1></div>
<p>The syllabus.</p>
</main></body></html>
"""


def case_headed_divs(work):
    """A div of an HTML page's own that opens with a heading styled in its
    own right is kept as the div, the heading inside it, on a page and in
    an EPUB (target-blocks.lua): Pandoc's writers make such a div the
    heading's section and merge the two's attributes, the heading's first,
    so a navy box's style gave way to its white heading's, white text on
    the white page, and a box whose heading had no id went altogether. A
    div whose heading has no attributes of its own is the section it was;
    and the page read again is the same. And a page's only h1, lifted out
    of a navy banner to be seen as the page's title (html-source.lua) and
    left a heading of its own beside a <title> that says something else,
    leaves its white behind, which stood white on the white page."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "boxes.html"), "w", encoding="utf-8") as fh:
        fh.write(HEADED_DIVS_HTML)
    with open(place(work, "syllabus.html"), "w", encoding="utf-8") as fh:
        fh.write(HEADED_DIVS_BANNER)
    convert(work, "targets:\n  html:\n    format: html\n  ebook:\n    format: epub3\n",
            fixtures=())
    page = read(work, "html", "boxes.html") if exists(work, "html", "boxes.html") else ""
    flat = re.sub(r"\s+", " ", page)
    syllabus = re.sub(r"\s+", " ", read(work, "html", "syllabus.html")) \
        if exists(work, "html", "syllabus.html") else ""
    chapter = ""
    books = glob.glob(place(work, "ebook", "*.epub"))
    if books:
        with zipfile.ZipFile(books[0]) as book:
            chapter = "".join(book.read(n).decode("utf-8") for n in book.namelist()
                              if n.endswith(".xhtml") and "Skill Check" in
                              book.read(n).decode("utf-8"))
    chapter = re.sub(r"\s+", " ", chapter)
    again = beside(work, "again")
    back = ""
    if page:
        os.makedirs(again)
        with open(place(again, "boxes.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        convert(again, "targets:\n  html:\n    format: html\n", fixtures=())
        back = read(again, "html", "boxes.html") if exists(again, "html", "boxes.html") else ""
    back = re.sub(r"\s+", " ", back)

    def boxed(markup, background, heading):
        found = re.search(r'<div[^>]*style="[^"]*' + re.escape(background) + r'[^"]*"[^>]*>'
                          r'\s*(?:<section[^>]*>\s*)?<h\d[^>]*>' + re.escape(heading), markup)
        return found is not None
    return [
        ("a navy box keeps its background around its white heading and text, its "
         "heading's style left on the heading",
         lambda: boxed(flat, "background:#122B54", "What Comes Next")
         and not re.search(r'<section[^>]*style="color:#FFFFFF', flat)
         and re.search(r'<h\d[^>]*style="color:#FFFFFF;?"[^>]*>What Comes Next', flat)
         is not None),
        ("a box whose heading has no id is kept, border and all",
         lambda: boxed(flat, "border:2px solid #122B54", "Skill Check")),
        ("a div whose heading has no attributes of its own is the section it was",
         lambda: re.search(r'<section[^>]*class="note"[^>]*>\s*<h\d>Plain Heading', flat)
         is not None),
        ("in an EPUB too",
         lambda: boxed(chapter, "background:#122B54", "What Comes Next")
         and boxed(chapter, "border:2px solid #122B54", "Skill Check")),
        ("an h1 lifted out of a navy banner, a heading of its own beside a <title> that "
         "says something else, leaves the banner's white behind, its other style kept",
         lambda: re.search(r'<h1 style="margin:0; font-size:2.1rem"[^>]*>A Journey</h1>',
                           syllabus) is not None
         and "Course Syllabus" in syllabus and "#FFFFFF" not in syllabus),
        ("the page read again is the same, no div added",
         lambda: bool(back) and back.count("background:#122B54") == 1
         and back.count("<div") == flat.count("<div")),
    ]


DISPLAY_STYLE = """<!DOCTYPE html><html lang="en"><head><title>Integrals</title></head><body><main><h1>Integrals</h1>
<p>Marked: <span class="displaystyle"><math xmlns="http://www.w3.org/1998/Math/MathML"><mrow><mo>=</mo><mstyle displaystyle="true"><mo>&#x222B;</mo></mstyle><mfrac><mn>1</mn><mi>x</mi></mfrac><mi>d</mi><mi>x</mi></mrow></math></span> and not: <math xmlns="http://www.w3.org/1998/Math/MathML"><mrow><mo>&#x222B;</mo><mfrac><mn>1</mn><mi>u</mi></mfrac><mi>d</mi><mi>u</mi></mrow></math>.</p>
<p>In text: <math xmlns="http://www.w3.org/1998/Math/MathML"><mstyle displaystyle="true"><mfrac><mn>1</mn><mn>2</mn></mfrac></mstyle></math>, whose display style draws its fraction larger, and <math xmlns="http://www.w3.org/1998/Math/MathML"><mstyle displaystyle="true"><msup><mi>y</mi><mfrac><mn>1</mn><mn>3</mn></mfrac></msup></mstyle></math>, whose fraction is a script.</p>
</main></body></html>
"""


def case_display_style(work):
    """A formula in a span of class displaystyle, as the CNX unpacker marks
    a step OpenStax set in display style, is set so (html-source.lua): its
    TeX opens with \\displaystyle, in a Markdown target, and its MathML, on
    a page and in an EPUB, is in an mstyle that says so (target-blocks.lua),
    which texmath's writer doesn't write; the page read again has the same
    formula. And a formula whose TeX opens with \\displaystyle in a Markdown
    source is in display style on its page too, laid out as a display is,
    a sum's limits under and over it, but in a heading, whose text the
    writer reads: there it keeps its TeX; in a picture's description it's
    its text, as any formula there is (case_alt_formulas). And a formula in
    running text a page sets in display style, kept so by a target with
    math.display_style_in_text, its variant of a page too, repaired first,
    so that math-keep.csv keeps it in either target."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "integrals.html"), "w", encoding="utf-8") as fh:
        fh.write(DISPLAY_STYLE)
    with open(place(work, "sums.md"), "w", encoding="utf-8") as fh:
        fh.write("# Sums\n\nA sum, $\\displaystyle \\sum_{i=1}^{n} i$, and $\\sum_{j=1}^{n} j$.\n")
    with open(place(work, "areas.md"), "w", encoding="utf-8") as fh:
        fh.write("# Areas\n\n## The area $\\displaystyle \\int_0^1 x\\,dx$\n\nThe curve "
                 "![The graph of $\\displaystyle y=\\frac{1}{x}$ for positive x](dot.png) "
                 "is shown.\n")
    with open(place(work, "dot.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    with open(place(work, "project.yaml"), "w") as fh:
        fh.write("project:\n  title: Integrals\n  identifier: org.example.integrals\n"
                 "  language: en-US\n  contents:\n    - integrals\n    - sums\n    - areas\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n"
                 "  md:\n    format: markdown\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    md = read(work, "md", "integrals.md") if exists(work, "md", "integrals.md") else ""
    page = read(work, "html", "integrals.html") if exists(work, "html", "integrals.html") \
        else ""
    sums = read(work, "html", "sums.html") if exists(work, "html", "sums.html") else ""
    areas = read(work, "html", "areas.html") if exists(work, "html", "areas.html") else ""
    chapters = areas_chapter = contents = ""
    books = glob.glob(place(work, "epub", "*.epub"))
    if books:
        with zipfile.ZipFile(books[0]) as book:
            texts = {name: book.read(name).decode("utf-8") for name in book.namelist()
                     if name.endswith((".xhtml", ".ncx"))}
        # The integrals' chapter, the areas', and the contents for a reading
        # system that reads EPUB 2's.
        chapters = "".join(text for text in texts.values() if "Marked:" in text)
        areas_chapter = "".join(text for text in texts.values() if "The curve" in text)
        contents = "".join(text for name, text in texts.items() if name.endswith(".ncx"))
    alt = 'alt="The graph of y = 1/x for positive x"'
    # The page read again, as a source of its own.
    again = beside(work, "again")
    os.makedirs(again)
    back = ""
    if page:
        with open(place(again, "integrals.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        with open(place(again, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  md:\n    format: markdown\n")
        started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                       cwd=again, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        back = read(again, "md", "integrals.md") if exists(again, "md", "integrals.md") else ""
    # The page again, math.display_style_in_text set for one target and
    # not the other: a formula in running text that MathML sets in display
    # style, marked before Pandoc reads it, each target filtering its own.
    kept = beside(work, "kept")
    os.makedirs(kept)
    with open(place(kept, "integrals.html"), "w", encoding="utf-8") as fh:
        fh.write(DISPLAY_STYLE)
    with open(place(kept, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  md:\n    format: markdown\n    math:\n"
                 "      display_style_in_text: true\n"
                 "  plain:\n    format: markdown\n")
    kept_run = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                              cwd=kept, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
    kept_md = read(kept, "md", "integrals.md") if exists(kept, "md", "integrals.md") else ""
    kept_plain = read(kept, "plain", "integrals.md") \
        if exists(kept, "plain", "integrals.md") else ""
    # A page's variant for the target that sets math.display_style_in_text
    # (styled.styled.html), whose formulas are marked as a shared page's are; and
    # a formula set in display style whose en dash math repair makes a
    # minus, its row of math-repaired.csv the same whatever the setting,
    # and kept as it was by math-keep.csv in either target.
    varied = beside(work, "varied")
    os.makedirs(varied)
    half = ('<math xmlns="http://www.w3.org/1998/Math/MathML"><mstyle displaystyle="true">'
            '<mfrac><mn>1</mn><mn>2</mn></mfrac></mstyle></math>')
    dashed = ('<math xmlns="http://www.w3.org/1998/Math/MathML"><mstyle displaystyle="true">'
              '<mfrac><mrow><mi>x</mi><mo>\u2013</mo><mn>1</mn></mrow><mn>2</mn></mfrac>'
              '</mstyle></math>')
    for name, words in (("styled.html", "In shared"), ("styled.styled.html", "In variant")):
        with open(place(varied, name), "w", encoding="utf-8") as fh:
            fh.write("<!DOCTYPE html><html lang=\"en\"><head><title>Styled</title></head><body>"
                     "<main><h1>Styled</h1><p>%s: %s, a half.</p><p>Dashed: %s, a dash.</p>"
                     "</main></body></html>\n" % (words, half, dashed))
    with open(place(varied, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  styled:\n    format: markdown\n    math:\n"
                 "      display_style_in_text: true\n  plain:\n    format: markdown\n")

    def varied_run():
        """(what the run said, the styled target's page, the plain target's,
        the rows of math-repaired.csv)."""
        done = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                              cwd=varied, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        pages = [read(varied, t, "styled.md") if exists(varied, t, "styled.md") else ""
                 for t in ("styled", "plain")]
        rows = read(varied, "math-repaired.csv") if exists(varied, "math-repaired.csv") else ""
        return [done.stdout + done.stderr] + pages + [rows]
    varied_said, varied_on, varied_off, varied_rows = varied_run()
    with open(place(varied, "math-keep.csv"), "w", encoding="utf-8") as fh:
        fh.write("Kind,Page,Before\nequation,styled,\\frac{x\u20131}{2}\n")
    kept_said, kept_on, kept_off, _ = varied_run()
    # A formula opening with \\displaystyle that texmath can't read, which
    # the page's writer warns of and writes as its TeX.
    unread = beside(work, "unread")
    os.makedirs(unread)
    with open(place(unread, "unread.md"), "w", encoding="utf-8") as fh:
        fh.write("# Unread\n\nA formula, $\\displaystyle \\undefinedthing x$, here.\n")
    with open(place(unread, "project.yaml"), "w") as fh:
        fh.write("project:\n  title: Unread\n  identifier: org.example.unread\n"
                 "  language: en-US\n  contents:\n    - unread\n")
    with open(place(unread, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    done = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                          cwd=unread, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    unread_said = done.stdout + done.stderr
    unread_page = read(unread, "html", "unread.html") \
        if exists(unread, "html", "unread.html") else ""
    displayed = (r'<math display="inline" xmlns="http://www.w3.org/1998/Math/MathML">'
                 r'<semantics><mstyle displaystyle="true"><mrow><mo>=</mo>'
                 r'<mo>(?:&#x222B;|∫)</mo><mfrac>.*?</mfrac>.*?</mrow></mstyle>'
                 r'<annotation encoding="application/x-tex">\\displaystyle = \\int')
    return [
        ("a formula in a span of class displaystyle is set in display style, its TeX opening "
         "with \\displaystyle, and the span is gone; another formula isn't",
         lambda: "Marked: $\\displaystyle = \\int\\frac{1}{x}dx$ and not: $\\int\\frac{1}{u}du$"
         in md and "displaystyle\"" not in md and "{.displaystyle}" not in md),
        ("on its page its MathML is in an mstyle that says so, its TeX the annotation, "
         "\\displaystyle and all, as in an EPUB; the other formula's isn't",
         lambda: re.search(displayed, page) and re.search(displayed, chapters)
         and page.count("<mstyle") == 1 and chapters.count("<mstyle") == 1),
        ("the page read again has the formula it was written from",
         lambda: "Marked: $\\displaystyle = \\int\\frac{1}{x}dx$" in back),
        ("a formula in running text that MathML sets in display style is in text style, "
         "as Pandoc's reader reads it",
         lambda: re.search(r"In text: \$\\frac\{1\}\{2\}\$, whose", md)
         and re.search(r"and \$y\^\{\\frac\{1\}\{3\}\}\$, whose", md)),
        ("with math.display_style_in_text it's in display style, marked before Pandoc reads "
         "the page, where display style changes it, a fraction, not a fraction in a script, "
         "in the target that sets it, not the one beside it, and the run says how many it "
         "kept, and by which target",
         lambda: re.search(r"In text: \$\\frac\{1\}\{2\}\$, whose", kept_plain)
         and "displaystyle-text" not in kept_plain + kept_md
         and "math.display_style_in_text: 1 formula(s) in running text on 1 page(s) kept in "
             "display style, as their pages set them, which Pandoc's reader drops, by md."
             in kept_run.stdout + kept_run.stderr),
        ("and the formula is so in the target that sets it",
         lambda: re.search(r"In text: \$\\displaystyle \\frac\{1\}\{2\}\$, whose", kept_md)
         and re.search(r"and \$y\^\{\\frac\{1\}\{3\}\}\$, whose", kept_md)
         and "Marked: $\\displaystyle = \\int\\frac{1}{x}dx$ and not: "
             "$\\int\\frac{1}{u}du$" in kept_md
         and "math.display_style_in_text: 1 formula(s) in running text on 1 page(s)"
             in kept_run.stdout + kept_run.stderr),
        ("a page's variant for the target that sets it is marked as a shared page is, and "
         "the run counts the pages each target reads",
         lambda: "In variant: $\\displaystyle \\frac{1}{2}$, a half." in varied_on
         and "In shared: $\\frac{1}{2}$, a half." in varied_off
         and "math.display_style_in_text: 2 formula(s) in running text on 1 page(s) kept in "
             "display style, as their pages set them, which Pandoc's reader drops, by styled."
             in varied_said),
        ("a formula math repair changes is repaired before it's set in display style, its row "
         "of math-repaired.csv the same whatever the setting, and that row in math-keep.csv "
         "keeps it as it was in either target",
         lambda: "Dashed: $\\displaystyle \\frac{x-1}{2}$, a dash." in varied_on
         and "Dashed: $\\frac{x-1}{2}$, a dash." in varied_off
         and "equation,styled,\\frac{x\u20131}{2},\\frac{x-1}{2}" in varied_rows
         and "\\displaystyle" not in varied_rows
         and "Dashed: $\\displaystyle \\frac{x\u20131}{2}$, a dash." in kept_on
         and "Dashed: $\\frac{x\u20131}{2}$, a dash." in kept_off
         and "kept nothing" not in kept_said),
        ("a formula whose TeX opens with \\displaystyle in a Markdown source is in display "
         "style on its page too, a sum's limits under and over it, as TeX sets them, where "
         "another sum's are its scripts",
         lambda: sums.count('<semantics><mstyle displaystyle="true"><mrow><munderover>') == 1
         and sums.count("<mstyle") == 1 and sums.count("<msubsup><mo>&#x2211;</mo>") == 1),
        ("but one in a heading keeps its TeX, in text style, which the EPUB's contents "
         "give as its text, as any heading's formula; and one in a picture's description is "
         "its text, as any formula there is, in the picture's alt text on its page and in an "
         "EPUB",
         lambda: alt in areas and alt in areas_chapter and "<mstyle" not in areas
         and re.search(r"<text>The area \u222b[^<\\\\$]*dx</text>", contents) is not None),
        ("and one texmath can't read is warned of once, by the page's writer, which "
         "writes its TeX",
         lambda: unread_said.count("Could not convert TeX math") == 1
         and re.search(r"\\displaystyle\s+\\undefinedthing\s+x", unread_page) is not None),
    ]


def case_asciidoc_layout(work):
    """An AsciiDoc block's width and target don't reach an element XHTML
    forbids them on; an image block's size goes to its image."""
    os.makedirs(work)
    with open(place(work, "ch.adoc"), "w", encoding="utf-8") as fh:
        fh.write("= A chapter\n\n[width=300,float=right]\nimage::dot.png[A dot]\n\n"
                 "[source,python,width=400]\n----\nprint('hi')\n----\n\n"
                 "[width=50%,float=left]\n|===\n|Name |Count\n|a |1\n|===\n")
    with open(place(work, "dot.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True,
                   stdin=subprocess.DEVNULL)
    page = read(work, "html", "ch.html") if exists(work, "html", "ch.html") else ""
    import zipfile
    epub_text = ""
    for root_dir, _, files in os.walk(place(work, "epub")):
        for name in files:
            if name.endswith(".epub"):
                with zipfile.ZipFile(place(root_dir, name)) as z:
                    epub_text = "".join(z.read(n).decode("utf-8", "replace")
                                        for n in z.namelist() if n.endswith(".xhtml"))
    validated = epubcheck((glob.glob(place(work, "epub", "*.epub")) or [""])[0])
    bad = r"<(figure|div|pre|table)\b[^>]*\b(width|target)="
    return [
        ("no width or target on a block, in the HTML or the EPUB",
         lambda: page and epub_text and not re.search(bad, page)
         and not re.search(bad, epub_text)),
        ("an image block's width is its image's",
         lambda: re.search(r'<img [^>]*width="300"', page)),
        ("epubcheck finds nothing to object to, where it's installed",
         lambda: validated == [] if validated is not None else True),
    ]


def case_quick(work):
    """--quick: the output check without epubcheck, the Nu checker, and
    veraPDF, saying so; --wcag, with --verbose, in a run that made no PDF,
    saying there was none to check, and --quick leaving axe-core out; and
    --verbose alone saying it changes nothing. The run without --quick has the
    validators hidden (each variable naming a file that isn't there), so
    it asks for them and is told they're missing, without starting Java."""
    os.makedirs(work)
    with open(place(work, "ch.md"), "w") as fh:
        fh.write("# One\n\nText.\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")

    def run(*flags, env=None):
        result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quiet", *flags],
                                cwd=work, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, env=env)
        return result.stdout + result.stderr
    quick = run("--quick", "--wcag", "--verbose")
    unasked = run("--quick", "--verbose")
    nowhere = place(work, "no-such-validator")
    full = run(env=dict(os.environ, EPUBCHECK_JAR=nowhere, VNU_JAR=nowhere, VERAPDF=nowhere))
    return [
        ("--quick checks the pages without the validators, and says so",
         lambda: "Output check: 1 page(s)" in quick
         and "epubcheck, the Nu HTML checker, and veraPDF not run (--quick)." in quick
         and "VNU_JAR" not in quick),
        ("and --wcag, in a run that made no PDF, says there was none to check, after the "
         "verdict, and --quick leaves axe-core out",
         lambda: "veraPDF's WCAG checks not run: no PDF to check." in quick
         and quick.index("Output check: 1 page(s)")
         < quick.index("veraPDF's WCAG checks not run: no PDF to check.")
         and "veraPDF's WCAG checks not run (--quick)." not in quick
         and "axe's WCAG checks not run (--quick)." in quick),
        ("and --verbose without --wcag says it changes nothing",
         lambda: "--verbose lists what --wcag finds one by one, veraPDF's failed checks and "
                 "axe-core's elements; without --wcag, it changes nothing." in unasked
         and "WCAG checks not run" not in unasked),
        ("without it, the run looks for them",
         lambda: "VNU_JAR" in full and "not run (--quick)" not in full),
    ]


def case_pdf_without_latex(work):
    """A pdf target on a machine without LuaLaTeX: the HTML is written,
    and the run stops saying what's missing and where to read about it,
    rather than a bare exit code. (pdf was NOT YET IMPLEMENTED until it
    was built; no format is now, so that path has no case.)"""
    os.makedirs(work)
    with open(place(work, "ch.md"), "w") as fh:
        fh.write("# One\n\nText.\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  web:\n    format: html\n  print:\n    format: pdf\n")
    # A path holding Pandoc and Python and nothing else, so LuaLaTeX
    # can't be found wherever it's installed.
    tools = work + "-bin"
    os.makedirs(tools)
    for program in ("pandoc", "file"):
        found = shutil.which(program)
        if found:
            os.symlink(found, place(tools, program))
    put_python(tools)
    result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                            cwd=work, capture_output=True, text=True,
                            stdin=subprocess.DEVNULL,
                            env=dict(os.environ, PATH=tools))
    said = result.stdout + result.stderr
    return [
        ("without LuaLaTeX, the HTML is written and the run stops",
         lambda: exists(work, "web", "ch.html") and result.returncode != 0),
        ("and says LuaLaTeX is missing and where to read about it",
         lambda: "lualatex is not on the path" in said
         and "installation" in said),
    ]


def case_word_part_lies(work):
    """A Word source with a part that holds more than its zip declares
    (4 MB of zeros declaring 1,000 bytes) stops the run with a line
    naming the file, not a traceback, before anything is converted."""
    import struct
    os.makedirs(work)
    path = place(work, "lies.docx")
    with zipfile.ZipFile(os.path.join(FIXTURES, "metadata.docx")) as source, \
            zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for info in source.infolist():
            out.writestr(info, source.read(info))
        out.writestr("word/extra.xml", bytes(4 << 20))
    raw = bytearray(open(path, "rb").read())
    with zipfile.ZipFile(path) as zf:
        offset = zf.getinfo("word/extra.xml").header_offset
    struct.pack_into("<I", raw, offset + 22, 1000)
    at = raw.find(b"PK\x01\x02")
    while at >= 0:
        length = struct.unpack_from("<H", raw, at + 28)[0]
        if bytes(raw[at + 46:at + 46 + length]) == b"word/extra.xml":
            struct.pack_into("<I", raw, at + 24, 1000)
        at = raw.find(b"PK\x01\x02", at + 4)
    with open(path, "wb") as fh:
        fh.write(raw)
    result = convert(work, fixtures=())
    said = result.stdout + result.stderr
    return [
        ("a Word source whose part holds more than it declares stops the run with a line, "
         "nothing converted",
         lambda: result.returncode != 0 and "lies.docx can't be read as a Word file" in said
         and "Traceback" not in said
         and not any(f.endswith(".html") for _, _, files in os.walk(work) for f in files)
         or fail(said[-800:])),
    ]


def case_word_bookmarks(work):
    """A docx target keeps the bookmarks a link goes to, from its own page
    or another, and JAWS's table bookmarks, and drops the rest, which NVDA
    announces; bookmarks: all keeps every one."""
    os.makedirs(work)
    with open(place(work, "a.md"), "w") as fh:
        fh.write("# Alpha\n\n## Linked here {#here}\n\nSee [below](#also) and "
                 "[the other page](b.md#there).\n\n## Not linked\n\nText.\n\n"
                 "## Also linked {#also}\n\n| Year | Output |\n|------|--------|\n"
                 "| 2020 | 5 |\n\nBack to [the top](#here).\n")
    with open(place(work, "b.md"), "w") as fh:
        fh.write("# Beta\n\n## Over there {#there}\n\nText.\n\n## Nobody comes here\n\nText.\n")

    def build(setting):
        with open(place(work, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  word:\n    format: docx\n" + setting)
        result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                                cwd=work, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
        names = {}
        for page in ("a", "b"):
            path = place(work, "word", page + ".docx")
            if os.path.exists(path):
                with zipfile.ZipFile(path) as z:
                    xml = z.read("word/document.xml").decode("utf-8")
                names[page] = set(re.findall(r'<w:bookmarkStart w:id="\d+" w:name="([^"]+)"', xml))
        return result.stdout + result.stderr, names
    said, linked = build("")
    _, every = build("    bookmarks: all\n")
    a, b = linked.get("a", set()), linked.get("b", set())
    return [
        ("a heading linked from its own page keeps its bookmark",
         lambda: {"_here", "_also"} <= a),
        ("a heading linked from another page keeps its bookmark",
         lambda: "_there" in b),
        ("headings nothing links to lose theirs",
         lambda: not any("not-linked" in n or "nobody" in n for n in a | b)
         and len(a) == 3 and len(b) == 1),
        ("JAWS's table bookmark stays",
         lambda: any(n.startswith("ColumnTitle_") for n in a)),
        ("the run says how many went", lambda: "no link goes to removed" in said),
        ("bookmarks: all keeps every one",
         lambda: len(every.get("a", set())) > len(a) and len(every.get("b", set())) > len(b)),
    ]


def case_pdf_svg_without_converter(work):
    """A book with an SVG image and a pdf target, on a machine without
    rsvg-convert: the run stops before LaTeX, saying what to install. The
    LuaLaTeX here is a script that answers the release probe and nothing
    else, so nothing past the check could run anyway."""
    os.makedirs(work)
    with open(place(work, "ch.md"), "w") as fh:
        fh.write("# One\n\n![A diagram](diagram.svg)\n")
    with open(place(work, "diagram.svg"), "w") as fh:
        fh.write('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
                 '<rect width="10" height="10"/></svg>\n')
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  web:\n    format: html\n  print:\n    format: pdf\n")
    tools = work + "-bin"
    os.makedirs(tools)
    for program in ("pandoc", "file"):
        found = shutil.which(program)
        if found:
            os.symlink(found, place(tools, program))
    put_python(tools)
    fake = place(tools, "lualatex")
    with open(fake, "w") as fh:
        fh.write("#!/bin/sh\necho 'OERFMT:2026-06-01'\n")
    os.chmod(fake, 0o755)
    result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                            cwd=work, capture_output=True, text=True,
                            stdin=subprocess.DEVNULL,
                            env=dict(os.environ, PATH=tools))
    said = result.stdout + result.stderr
    return [
        ("an SVG without rsvg-convert stops the PDF, naming what to install",
         lambda: result.returncode != 0 and "rsvg-convert" in said
         and "librsvg2-bin" in said and not exists(work, "print")),
    ]


def case_pdf_with_old_latex(work):
    """A LuaLaTeX whose LaTeX is older than the tagging code needs: the run
    stops saying which release it found and which it needs, before LaTeX
    fails on a test-phase package it can't find. The LuaLaTeX here is a
    script that answers the release probe and nothing else."""
    os.makedirs(work)
    with open(place(work, "ch.md"), "w") as fh:
        fh.write("# One\n\nText.\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  web:\n    format: html\n  print:\n    format: pdf\n")
    tools = work + "-bin"
    os.makedirs(tools)
    for program in ("pandoc", "file"):
        found = shutil.which(program)
        if found:
            os.symlink(found, place(tools, program))
    put_python(tools)
    fake = place(tools, "lualatex")
    with open(fake, "w") as fh:
        fh.write("#!/bin/sh\necho 'OERFMT:2023-11-01'\n")
    os.chmod(fake, 0o755)
    result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                            cwd=work, capture_output=True, text=True,
                            stdin=subprocess.DEVNULL,
                            env=dict(os.environ, PATH=tools))
    said = result.stdout + result.stderr
    return [
        ("an old LaTeX stops the PDF, naming the release found and the one needed",
         lambda: result.returncode != 0 and "2023-11-01" in said
         and "2026-06-01" in said and "tlmgr update --self --all" in said
         and not exists(work, "print")),
    ]


def case_pdf_with_newer_latex(work):
    """A LuaLaTeX whose LaTeX is newer than the newest release the run is
    tested with (latexbuild.TESTED_LATEX): the run warns, naming both, and
    goes on to build. The LuaLaTeX here answers the release probe and
    fails a build, so the PDF isn't built, for that reason alone."""
    os.makedirs(work)
    with open(place(work, "ch.md"), "w") as fh:
        fh.write("# One\n\nText.\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  web:\n    format: html\n  print:\n    format: pdf\n")
    tools = work + "-bin"
    os.makedirs(tools)
    for program in ("pandoc", "file"):
        found = shutil.which(program)
        if found:
            os.symlink(found, place(tools, program))
    put_python(tools)
    fake = place(tools, "lualatex")
    with open(fake, "w") as fh:
        fh.write("#!/bin/sh\n"
                 "case \"$*\" in *OERFMT*) echo 'OERFMT:2099-06-01'; exit 0 ;; esac\n"
                 "exit 1\n")
    os.chmod(fake, 0o755)
    result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                            cwd=work, capture_output=True, text=True,
                            stdin=subprocess.DEVNULL,
                            env=dict(os.environ, PATH=tools))
    said = result.stdout + result.stderr
    return [
        ("a LaTeX newer than the newest tested builds with a warning naming both releases",
         lambda: "WARNING: lualatex runs the LaTeX release of 2099-06-01, newer than "
         "2026-11-01" in " ".join(said.split())
         and "a tagged PDF needs" not in said and exists(work, "web")),
    ]


# What LuaHBTeX 1.24 (TeX Live 2026) writes in its log when a book outgrows
# one of TeX's tables: three million names fill its strings, a table of
# fixed size; a macro that calls itself without end fills the input stack.
CAPACITY_LOGS = {
    "strings": "! TeX capacity exceeded, sorry [number of strings=475604].\n"
               "\\iterate ->\\expandafter \\def \\csname x\\the \\n \n"
               "                                              \\endcsname {} \\advance \\n 1 \\i...\n"
               "l.4 ...name{} \\advance\\n1 \\ifnum\\n<3000000 \\repeat\n",
    "recursion": "! TeX capacity exceeded, sorry [input stack size=10000].\n"
                 "\\a ->\\a \n"
                 "        \\relax \n"
                 "l.4 \\def\\a{\\a\\relax}\\a\n",
}


def case_pdf_capacity(work):
    """A book that outgrows one of TeX's tables, and one whose macro calls
    itself without end: the PDF target names each for what it is. The
    LuaLaTeX here answers the release probe and fails a build as LuaTeX
    does, its log in LuaTeX's words and named after the job when the
    command names one, as build-pdf.py's does; the real thing takes about
    eight seconds to run out of strings."""
    said = {}
    for name, log in CAPACITY_LOGS.items():
        book = place(work, name)
        os.makedirs(book)
        with open(place(book, "page.md"), "w") as fh:
            fh.write("# Page\n\nText.\n")
        with open(place(book, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  pdf:\n    format: pdf\n")
        tools = book + "-bin"
        os.makedirs(tools)
        for program in ("pandoc", "file"):
            found = shutil.which(program)
            if found:
                os.symlink(found, place(tools, program))
        put_python(tools)
        # The shell's own commands only: the path holds nothing else.
        fake = place(tools, "lualatex")
        with open(fake, "w") as fh:
            fh.write("#!/bin/sh\n"
                     "case \"$*\" in *OERFMT*) echo 'OERFMT:2026-06-01'; exit 0 ;; esac\n"
                     "out=.\n"
                     "job=\n"
                     "while [ $# -gt 1 ]; do\n"
                     "  [ \"$1\" = -output-directory ] && out=\"$2\"\n"
                     "  [ \"$1\" = -jobname ] && job=\"$2\"\n"
                     "  shift\n"
                     "done\n"
                     "name=${1##*/}\n"
                     "[ -n \"$job\" ] && name=\"$job.tex\"\n"
                     "printf '%s\\n' " + " ".join("'%s'" % line for line in log.splitlines())
                     + " > \"$out/${name%.tex}.log\"\n"
                     "exit 1\n")
        os.chmod(fake, 0o755)
        result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                                cwd=book, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, env=dict(os.environ, PATH=tools))
        said[name] = result.stdout + result.stderr
    return [
        ("a book too big for TeX's tables is named as that, with the way to raise them",
         lambda: "LaTeX ran out of number of strings" in said["strings"]
         and "max_strings" in said["strings"] and "wasn't built" in said["strings"]),
        ("a macro that calls itself without end is named as that, not as size",
         lambda: "LaTeX ran out of input stack size" in said["recursion"]
         and "calls itself without end" in said["recursion"]
         and "max_strings" not in said["recursion"]),
    ]


# A link to another site's text fragment, as OpenStax's references have
# one: its escapes are the address's own.
TEXT_FRAGMENT = ("https://example.org/apple#:~:text=Now%20worth%20a%20cool%20"
                 "%242.2,96%25%20of%20countries")


def case_html_ids(work):
    """An id with a space in it -- Scribble writes them -- becomes one
    without, and every link to it follows, from its own page or another,
    its escaped letters decoded and its other escapes kept; a link to
    another site's fragment, by its scheme or its host, is left as it is."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "a.html"), "w", encoding="utf-8") as fh:
        fh.write('<html lang="en"><head><title>A</title></head><body><h1>A</h1>'
                 '<h2 id="section 15">Fifteen</h2><p>See <a href="#section 15">here</a> '
                 'and <a href="#section%2015">there</a>, and <a href="' + TEXT_FRAGMENT
                 + '">a site</a>, and <a href="' + TEXT_FRAGMENT[len("https:"):]
                 + '">the site by its host</a>.</p>'
                 '<h2 id="caf\u00e9 1">Caf\u00e9</h2><p>To <a href="#caf%C3%A9%201">the '
                 'caf\u00e9</a>.</p><h2 id="na\u00efve">Na\u00efve</h2></body></html>')
    with open(place(work, "b.html"), "w", encoding="utf-8") as fh:
        fh.write('<html lang="en"><head><title>B</title></head><body><h1>B</h1>'
                 '<p>Back to <a href="a.html#section 15">fifteen</a>, to <a '
                 'href="a.html#caf%C3%A9%201">the caf\u00e9</a>, and to <a '
                 'href="a.html#na%C3%AFve">the na\u00efve</a>.</p></body></html>')
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n")
    with open(place(work, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: org.example.ids\n  title: Ids\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    a = read(work, "html", "a.html") if exists(work, "html", "a.html") else ""
    b = read(work, "html", "b.html") if exists(work, "html", "b.html") else ""
    checked = open(place(work, "output-check.csv")).read() if exists(
        work, "output-check.csv") else ""
    validated = epubcheck(place(work, "epub", "org.example.ids.epub"))
    # An escaped percent sign beside a space, in a book of its own, since an
    # id holding a % isn't one an EPUB takes.
    percent = work + "-percent"
    os.makedirs(percent)
    with open(place(percent, "c.html"), "w", encoding="utf-8") as fh:
        fh.write('<html lang="en"><head><title>C</title></head><body><h1>C</h1>'
                 '<h2 id="100% done">Done</h2><p>All <a href="#100%25%20done">done</a>.'
                 '</p></body></html>')
    with open(place(percent, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    with open(place(percent, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: org.example.percent\n  title: Percent\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=percent, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    c = read(percent, "html", "c.html") if exists(percent, "html", "c.html") else ""
    c_checked = open(place(percent, "output-check.csv")).read() if exists(
        percent, "output-check.csv") else ""
    return [
        ("an id's whitespace becomes a hyphen",
         lambda: 'id="section-15"' in a and 'id="section 15"' not in a),
        ("links to it follow, encoded or not, from its page or another",
         lambda: a.count('href="#section-15"') == 2
         and 'href="a.html#section-15"' in b),
        ("a link to another site's fragment is left as it is, escapes and all, "
         "by its scheme or its host",
         lambda: 'href="' + TEXT_FRAGMENT + '"' in a
         and 'href="' + TEXT_FRAGMENT[len("https:"):] + '"' in a),
        ("a link's escaped letters are decoded, as the id holds them, from its "
         "page or another, a space among them or not",
         lambda: re.search(r'id="caf(?:\u00e9|&#xE9;|&#233;)-1"', a)
         and re.search(r'href="#caf(?:\u00e9|&#xE9;|&#233;)-1"', a)
         and re.search(r'href="a\.html#caf(?:\u00e9|&#xE9;|&#233;)-1"', b)
         and re.search(r'href="a\.html#na(?:\u00ef|&#xEF;|&#239;)ve"', b)),
        ("its other escapes stay as written: a %25 beside a space is still one, "
         "and the output check finds its id",
         lambda: 'href="#100%25-done"' in c and 'id="100%-done"' in c
         and "missing-fragment" not in c_checked),
        ("nothing is reported missing, and epubcheck has no complaint",
         lambda: exists(work, "epub", "org.example.ids.epub") and "missing-fragment" not in checked
         and (validated == [] if validated is not None else True)),
    ]


def case_inherited_variables(work):
    """What a run takes from the environment it's started in: nothing of
    what its filters and its PDF builder are told by convert.py itself. A
    book with a picture that has no alt text and a picture whose name has a
    space, built once as it is and once with DECK_REPORTED, MEDIA_SAFE, and
    a LaTeX book's layout and colors set beforehand, says the same and
    writes the same pages."""
    import base64
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
                           "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")

    def build(name, **extra):
        folder = place(work, name)
        os.makedirs(folder)
        for picture in ("plain.png", "my photo.png"):
            with open(place(folder, picture), "wb") as fh:
                fh.write(png)
        with open(place(folder, "p.md"), "w", encoding="utf-8") as fh:
            fh.write("# P\n\n![](plain.png)\n\n![A dot](<my photo.png>)\n\n"
                     "| A | B |\n|---|---|\n| 1 | 2 |\n")
        with open(place(folder, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        with open(place(folder, "project.yaml"), "w") as fh:
            fh.write("project:\n  identifier: org.example.inherited\n  title: Inherited\n")
        ran = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                             cwd=folder, capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, env=dict(os.environ, **extra))
        page = place(folder, "html", "p.html")
        text = ""
        if os.path.exists(page):
            with open(page, encoding="utf-8") as fh:
                text = fh.read()
        said = (ran.stdout + ran.stderr).replace(folder, "")
        return ran.returncode, said, text
    plain = build("plain")
    given = build("given", DECK_REPORTED="1", MEDIA_SAFE="0",
                  BOOK_LATEX_LAYOUT='{"papersize":"a5"}',
                  BOOK_LATEX_COLORS="\\definecolor{x}{HTML}{FF0000}")
    return [
        ("the book builds, and warns of its picture with no alt text",
         lambda: plain[0] == 0 and "no alt text" in plain[1] and bool(plain[2])),
        ("with DECK_REPORTED, MEDIA_SAFE, and a LaTeX book's layout and colors set before "
         "the run, it builds as well",
         lambda: given[0] == 0),
        ("and says the same, its warnings among it", lambda: given[1] == plain[1]),
        ("and writes the same page", lambda: given[2] == plain[2]),
    ]


def case_turned_pictures(work):
    """A photograph stored on its side, its EXIF orientation turning it:
    a Word target carries a copy drawn the way a browser shows it, with no
    orientation left in it, in a box taller than wide, from the smaller
    copy where images.downsample makes one; an html target and an EPUB
    keep the author's file, which a browser turns itself."""
    try:
        from PIL import Image
    except ImportError:
        return [("skip: no Pillow to make a photograph with", lambda: True)]
    import io
    os.makedirs(work)
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (600, 400), (0, 120, 200)).save(
        place(work, "phone.jpg"), quality=90, exif=exif.tobytes())
    with open(place(work, "p.md"), "w", encoding="utf-8") as fh:
        fh.write("# P\n\n![A blue photograph, taller than wide](phone.jpg){width=100px}\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n"
                 "  word:\n    format: docx\n"
                 "  small:\n    format: docx\n    images:\n      downsample: 2\n")
    with open(place(work, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: org.example.turned\n  title: Turned\n")
    ran = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                         cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def pictures(path, folder):
        """Each JPEG in a zip's folder: its size and its orientation."""
        if not os.path.exists(path):
            return []
        found = []
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.startswith(folder) and name.lower().endswith((".jpg", ".jpeg")):
                    with Image.open(io.BytesIO(z.read(name))) as im:
                        found.append((im.size, im.getexif().get(0x0112)))
        return found

    def box(path):
        """A Word file's first picture's box, as (width, height) in EMU."""
        if not os.path.exists(path):
            return None
        with zipfile.ZipFile(path) as z:
            m = re.search(r'<wp:extent cx="(\d+)" cy="(\d+)"', z.read("word/document.xml").decode())
        return (int(m.group(1)), int(m.group(2))) if m else None
    word = place(work, "word", "p.docx")
    small = place(work, "small", "p.docx")
    with open(place(work, "phone.jpg"), "rb") as fh:
        original = fh.read()

    def same(*parts):
        path = place(work, *parts)
        if not os.path.exists(path):
            return False
        with open(path, "rb") as fh:
            return fh.read() == original
    return [
        ("the run succeeds", lambda: ran.returncode == 0),
        ("a Word target's copy of a photograph stored on its side is drawn the way a "
         "browser shows it, with no orientation left in it",
         lambda: pictures(word, "word/media/") == [((400, 600), None)]),
        ("and its box is taller than wide",
         lambda: box(word) is not None and box(word)[1] > box(word)[0]),
        ("with images.downsample, the upright copy is made from the smaller one",
         lambda: pictures(small, "word/media/") == [((200, 300), None)]
         and box(small) is not None and box(small)[1] > box(small)[0]),
        ("an html target keeps the author's file, which a browser turns itself",
         lambda: same("html", "phone.jpg")),
        ("and so does an EPUB",
         lambda: pictures(place(work, "epub", "org.example.turned.epub"), "EPUB/media/")
         == [((600, 400), 6)]),
    ]


def case_html_images(work):
    """An HTML source's decorative images stay decorative: an empty alt,
    or Canvas's role="presentation" with none. An image with no alt is
    still reported, and a frame's size is made valid."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "d.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    with open(place(work, "p.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>P</title></head><body><h1>P</h1>'
                 '<p><img src="d.png" alt=""> empty</p>'
                 '<p><img src="d.png" role="presentation"> Canvas</p>'
                 '<p><img src="d.png" alt="A dot"> described</p>'
                 '<p><img src="d.png"> missing</p>'
                 '<p><iframe src="https://example.org/x" width="1200px" height="100%" '
                 'style="border: 0"></iframe></p>'
                 '<p><iframe src="https://example.org/y" title="Y" width="660" '
                 'height="371.4"></iframe></p>'
                 '<p><iframe src="https://example.org/z" title="Z" onload="alert(1)" '
                 'ONMOUSEOVER="alert(2)" srcdoc="&lt;script&gt;alert(3)&lt;/script&gt;">'
                 '</iframe></p>'
                 '<p><iframe src="javascript:alert(4)" title="Script"></iframe></p>'
                 '<p><iframe src="data:text/html,&lt;script&gt;alert(5)&lt;/script&gt;" '
                 'title="Data"></iframe></p></body></html>')
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    page = read(work, "html", "p.html") if exists(work, "html", "p.html") else ""
    images = re.findall(r"<img[^>]*>", page)
    report = open(place(work, "output-check.csv")).read() if exists(
        work, "output-check.csv") else ""
    frames = re.findall(r"<iframe[^>]*>", page) + ["", ""]
    frame = frames[0]
    return [
        ("an empty alt, and role=presentation without one, are decorative: "
         "alt=\"\", no role", lambda: len(images) == 4
         and all('alt=""' in i and "role=" not in i for i in images[:2])),
        ("a described image keeps its alt; one without is still reported",
         lambda: 'alt="A dot"' in images[2] and "alt=" not in images[3]
         and report.count("image-without-alt") == 1),
        ("a frame's width in px loses the unit, and a percentage is a style",
         lambda: 'width="1200"' in frame and "height=" not in frame
         and "height: 100%" in frame),
        ("a frame's size with a fraction of a pixel is rounded, not a style",
         lambda: 'width="660"' in frames[1] and 'height="371"' in frames[1]
         and "style=" not in frames[1]),
        ("a frame's event handlers and srcdoc aren't written, its address and title are",
         lambda: 'src="https://example.org/z"' in frames[2] and 'title="Z"' in frames[2]
         and not re.search(r"(?i)\son\w+=|srcdoc", frames[2])),
        ("and a frame whose address is a script's or data's isn't written at all, only "
         "its link's text, the page holding no script: address",
         lambda: len(re.findall(r"<iframe", page)) == 3
         and not re.search(r"(?i)javascript:|data:text", page) and "alert(" not in page),
    ]


def case_frame_schemes(work):
    """A frame's address is read as a browser reads it: a tab or a line
    break in its scheme (java&#9;script:), which a browser takes out, and
    capitals, don't make it an address with no scheme, so a page writes no
    such frame, only its title. A Word file, where a frame is a link to
    what it shows, writes a script's as the link's text, each frame
    counted in fidelity.csv, and so does an EPUB; an https: frame is kept
    in each."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    frames = [("java&#9;script:go()", "Tabbed"), ("java&#10;script:go()", "Broken"),
              ("JavaScript:go()", "Capitals"), ("https://example.org/v", "Kept")]
    with open(place(work, "p.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>P</title></head><body><h1>P</h1>'
                 + "".join(f'<p><iframe src="{src}" title="{title}"></iframe></p>'
                           for src, title in frames)
                 + '</body></html>')
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  word:\n    format: docx\n"
                 "  book:\n    format: epub3\n")
    run = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                   "--quiet"], cwd=work, capture_output=True, text=True,
                  stdin=subprocess.DEVNULL)
    page = read(work, "html", "p.html") if exists(work, "html", "p.html") else ""
    written = re.findall(r"<iframe[^>]*>", page)
    epub = ""
    epubs = [os.path.join(d, n) for d, _, ns in os.walk(place(work, "book")) for n in ns
             if n.endswith(".epub")] if exists(work, "book") else []
    for path in epubs:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith(".xhtml"):
                    epub += archive.read(name).decode("utf-8")
    word = ""
    found = [os.path.join(d, n) for d, _, ns in os.walk(place(work, "word")) for n in ns
             if n.endswith(".docx")] if exists(work, "word") else []
    for path in found:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith((".xml", ".rels")):
                    word += archive.read(name).decode("utf-8")
    report = read(work, "fidelity.csv") if exists(work, "fidelity.csv") else ""
    scripted = r"(?i)java(\s|&#x?0*(9|a|10);)*script:"
    return [
        ("a page writes only the https: frame, the others their titles",
         lambda: len(written) == 1 and 'src="https://example.org/v"' in written[0]
         and all(title in page for _, title in frames)
         and not re.search(scripted, page)
         or fail(run.stderr[-2000:] + "\n" + "\n".join(written))),
        ("a Word file has no link to a script, the frames' titles kept, the https: one "
         "a link, and fidelity.csv counts each frame",
         lambda: found and not re.search(scripted, word)
         and "https://example.org/v" in word
         and all(title in word for _, title in frames)
         and all(f"word,p,frame,{title}" in report for _, title in frames)
         or fail(report)),
        ("and so has an EPUB",
         lambda: epubs and not re.search(scripted, epub) and "https://example.org/v" in epub
         and all(title in epub for _, title in frames)
         or fail(run.stderr[-1500:])),
    ]


def case_asciidoc_markdown(work):
    """An AsciiDoc chapter written as Markdown reads back as the same page."""
    os.makedirs(work)
    with open(place(work, "ch.adoc"), "w", encoding="utf-8") as fh:
        fh.write("= A chapter\n\nIntro with *strong* and a https://example.org[link].\n\n"
                 "== A section\n\n* one\n* two\n\n[source,python]\n----\nprint('hi')\n----\n\n"
                 "|===\n|Name |Count\n|a |1\n|b |2\n|===\n\nimage::dot.png[A dot]\n")
    with open(place(work, "dot.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  md:\n    format: markdown\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    back = work + "-back"
    if exists(work, "md"):
        shutil.copytree(place(work, "md"), back)
        with open(place(back, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                       cwd=back, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    agree = started(["python3", os.path.join(ROOT, "util", "compare-output.py"),
                            place(work, "html"), place(back, "html")],
                           capture_output=True, text=True).stdout
    return [
        ("AsciiDoc to Markdown and back gives the same page",
         lambda: exists(back, "html", "ch.html") and "Runs agree" in agree),
    ]


RICH_MD = """# Rich

A word[^1] and a [link to the anchor](#here). An anchor []{#here} sits here.

![A dot](d.png){#fig-dot}

Decorative ![](d.png){.decorative} inline, math $x^2 + 1$.

<details><summary>Answer</summary>

Hidden text.

</details>

<iframe src="https://example.org/v" title="A video" width="400px"></iframe>

<table><tbody><tr><td rowspan="2">Tall</td><td>a</td></tr><tr><td>b</td></tr></tbody></table>

<table><tbody><tr><td>no</td><td>header</td></tr><tr><td>row</td><td>here</td></tr></tbody></table>

::: matrix
|       | Labor | Total |
|-------|-------|-------|
| Tech 1| $400  | $560  |
| Tech 2| $280  | $600  |
:::

.8 of a paragraph starts with a period.

// starts this one, which isn't a comment.

NOTE: is only a word here, and `std::cout` and std::cout make no list.

1. first
2. .5 is an item that starts with a period

See [the ::after page](https://developer.mozilla.org/en-US/docs/Web/CSS/::after).

A linked image with no alt: [![](d.png)](https://example.org/linked), a second note[^2],
_an italic $k_{0}$ here_, and an interval $x \\in [0,1]$.

<figure id="fig-two"><img src="d.png" alt="Supply, demand, and y = 2"><figcaption>Figure 2<br>second line</figcaption></figure>

Midpoint
:   Defined as $$\\frac{a}{[b]}$$ for short.

<table><thead><tr><th>Measure</th><th>Value</th></tr></thead>
<tbody><tr><th colspan="2">Weight</th></tr><tr><td>1 lb</td><td>16 oz</td></tr></tbody>
<tbody><tr><th colspan="2">Volume</th></tr><tr><td>1 qt</td><td>2 pt</td></tr></tbody></table>

Part\u00a0<span class="stt">I</span> and a margin note <span class="refelem"><span class="refcolumn">see <a href="rich.html#(part._x)">the part</a> later</span></span> with a label <span class="lbl"></span>.

<table role="presentation"><tbody><tr><td>T(k)</td><td>=</td><td>1</td></tr></tbody></table>

- An item that goes on:

    > A quotation in it.

- A second item.

> Do Now!
>
> > A quotation in a quotation.

[^1]: The note.

[^2]: See Friedman ([1976] 2007).

    A second paragraph.
"""

FRONT_MD = """---
title: A Book
subtitle: Copyright 2026 An Author
include-before: |
  > An epigraph that isn't short.
---

# To the Reader

Text.

# Acknowledgements

More text.
"""

SKIPS_MD = """---
title: Skipping
---

### Level three

Text.

#### Level four

More.
"""


def case_asciidoc_target(work):
    """AsciiDoc written as source: what Pandoc's AsciiDoc reader can't read
    back is written so it can, the pages read back as the same book, and
    the second write is the third."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: raw HTML needs html5lib or lxml", lambda: True)]
    os.makedirs(work)
    for name in ("tables.docx", "metadata.docx"):
        shutil.copy(os.path.join(FIXTURES, name), work)
    with open(place(work, "d.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    with open(place(work, "rich.md"), "w", encoding="utf-8") as fh:
        fh.write(RICH_MD)
    with open(place(work, "front.md"), "w", encoding="utf-8") as fh:
        fh.write(FRONT_MD)
    with open(place(work, "skips.md"), "w", encoding="utf-8") as fh:
        fh.write(SKIPS_MD)
    with open(place(work, "cells.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Cells</title></head><body>'
                 '<h1>Cells</h1><table><tbody><tr><td><pre><code>data Point:\n'
                 '  | pt(x, y)\nend</code></pre></td><td>a listing</td></tr></tbody>'
                 '</table><ul><li><p>An item holding a labeled listing:</p>'
                 '<div id="labeled" class="label-box"><p>A label.</p><pre><code>'
                 'print("in the item")</code></pre></div></li><li><p>Another.</p>'
                 '</li></ul><p>See <a href="#labeled">the listing</a>.</p>'
                 '</body></html>')

    def convert_in(where, config):
        with open(place(where, "conversion.yaml"), "w") as fh:
            fh.write(config)
        started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                       cwd=where, capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)

    def carry(src, dst):
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("intermediates"))
    # The source's levels, so a page whose headings skip one is written
    # as AsciiDoc that says so (heading_levels: outline closes the gap).
    both = ("defaults:\n  heading_levels: source\n"
            "targets:\n  html:\n    format: html\n  adoc:\n    format: asciidoc\n")
    convert_in(work, both)
    back, again = work + "-back", work + "-again"
    if exists(work, "adoc"):
        carry(place(work, "adoc"), back)
        convert_in(back, both)
    if exists(back, "adoc"):
        carry(place(back, "adoc"), again)
        convert_in(again, "defaults:\n  heading_levels: source\n"
                          "targets:\n  adoc:\n    format: asciidoc\n")
    rich = read(work, "adoc", "rich.adoc") if exists(work, "adoc", "rich.adoc") else ""
    meta = read(work, "adoc", "metadata.adoc") if exists(work, "adoc", "metadata.adoc") else ""
    front = read(work, "adoc", "front.adoc") if exists(work, "adoc", "front.adoc") else ""
    page = read(work, "html", "rich.html") if exists(work, "html", "rich.html") else ""
    agree = started(["python3", os.path.join(ROOT, "util", "compare-output.py"),
                            place(work, "html"), place(back, "html")],
                           capture_output=True, text=True).stdout

    def fixed():
        names = [n for n in os.listdir(place(back, "adoc")) if n.endswith(".adoc")]
        return names and all(
            open(place(back, "adoc", n), "rb").read()
            == open(place(again, "adoc", n), "rb").read() for n in names)
    return [
        ("a footnote after a word, an anchor, and a decorative image are "
         "written as the reader reads them", lambda: "word{empty}footnote:" in rich
         and "[[here]]" in rich and "role=decorative" in rich),
        ("text AsciiDoc would read as markup is kept as text, and an address "
         "with :: in it is percent-encoded", lambda: "{empty}.8 of" in rich
         and "++//++ starts" in rich and "std:{empty}:cout" in rich
         and "CSS/%3A%3Aafter" in rich),
        ("a table with no header row says so, and a header column rides on "
         "its marker", lambda: 'options="noheader"' in rich and "[.matrix]\n--" in rich),
        ("raw HTML, a frame, and a row-spanned table go in passthrough blocks",
         lambda: "++++\n<details>" in rich and "++++\n<iframe" in rich
         and 'rowspan="2"' in rich),
        ("an image with no alt keeps none, not its file name, and an alt "
         "is written whole", lambda: "image::metadata/media/image1.png[width=" in meta
         and "media/image1\"" not in meta and 'alt="A dot"' in rich),
        ("a footnote's brackets and paragraphs, italic math, an interval, and "
         "a figure caption's line break are written as the reader reads them",
         lambda: "{startsb}1976{endsb}" in rich and "__an italic" in rich
         and "\\lbrack 0,1\\rbrack" in rich and ".Figure 2 second line" in rich),
        ("a linked image with no alt is kept, and written with its link",
         lambda: '<a href="https://example.org/linked"><img' in page
         and 'link="https://example.org/linked"' in rich),
        ("a subtitle, an epigraph, and headings at the title's level are "
         "written so they read back", lambda: ":subtitle: Copyright" in front
         and "[.include-before]" in front and ":heading-offset: -1" in front),
        ("spans are written so a link inside them survives, a trailing "
         "non-breaking space is {nbsp}, and a heading that skips a level says so",
         lambda: "[.refelem.refcolumn]##" in rich and "[.lbl]##{empty}##" in rich
         and "Part{nbsp}" in rich and ":heading-offset: 1" in read(work, "adoc", "skips.adoc")),
        ("a div's id stays as an anchor, and a quotation in a quotation has "
         "the longer delimiter", lambda: "[[labeled]]" in read(work, "adoc", "cells.adoc")
         and "______\nDo Now!" in rich),
        ("a table with a listing in a cell, or with a role, goes as HTML",
         lambda: "<pre><code>data Point:" in read(work, "adoc", "cells.adoc")
         and 'role="presentation"' in rich),
        ("read back, the AsciiDoc gives the same pages", lambda: "Runs agree" in agree),
        ("and written again, it's the same files", fixed),
    ]


def case_title_id(work):
    """A page whose title is also its first section's heading reads back
    without Pandoc warning of a duplicate id."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "sets.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: Sets\n---\n\n## Sets\n\nText.\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    again = work + "-again"
    if exists(work, "html"):
        shutil.copytree(place(work, "html"), again)
        with open(place(again, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
    run = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"], cwd=again,
                         capture_output=True, text=True, stdin=subprocess.DEVNULL)
    page = read(again, "html", "sets.html") if exists(again, "html", "sets.html") else ""
    return [
        ("our own page, read back, raises no duplicate-id warning",
         lambda: exists(again, "html", "sets.html")
         and "Duplicate identifier" not in run.stderr),
        ("and the id given to its title doesn't reach the output",
         lambda: page and "title-block-title" not in page),
    ]


def case_formula_titles(work):
    """A title made from a heading has the heading's formulas as text, as
    a PDF's bookmark has them, a/b, ℝⁿ, √x, where Pandoc's writers gave the
    formula's TeX, and the EPUB its MathML's letters run together: a page's
    <title>, a piece's the split cut, an EPUB chapter's, a Word file's, and
    a Markdown copy's front matter, its heading keeping the formula. Each
    is of the formula as math-repair.lua repaired it (title-formulas.lua,
    after it), a page's own title too, and a cartridge's name for the page
    with it. A formula that can't be text, a
    binomial, is its TeX between dollar signs, said once, without Pandoc's
    warning of it; the texts the filters note reach no output; and the
    Markdown copy, read again, has its heading for its title heading, its
    declared title the heading's text."""
    os.makedirs(work)
    with open(place(work, "01-limits.md"), "w", encoding="utf-8") as fh:
        fh.write("# Limits $\\frac{a}{b}$ and $\\mathbb{R}^n$\n\nText.\n\n"
                 "## The $\\sqrt{x}$ section\n\nMore.\n\n"
                 "## The mean $\\overset{–}{X} – µ$\n\nLast.\n")
    with open(place(work, "02-choose.md"), "w", encoding="utf-8") as fh:
        fh.write("# Choosing $\\binom{n}{k}$ and $\\overset{–}{X}$\n\nText.\n")
    result = convert(work, "targets:\n  html:\n    format: html\n    pages:\n      split_level: 2\n"
                     "  epub:\n    format: epub3\n  word:\n    format: docx\n"
                     "  src:\n    format: markdown\n", fixtures=())
    said = result.stdout + result.stderr

    def page_title(name):
        found = re.search(r"<title>(.*?)</title>", read(work, "html", name), re.S) \
            if exists(work, "html", name) else None
        return html_lib.unescape(found.group(1)) if found else None
    chapters, leaked = {}, []
    epub = place(work, "epub", "org.example.fixtures.epub")
    if os.path.exists(epub):
        with zipfile.ZipFile(epub) as z:
            for name in z.namelist():
                data = z.read(name)
                if b"formula-texts" in data:
                    leaked.append(name)
                if name.startswith("EPUB/text/ch"):
                    found = re.search(rb"<title>(.*?)</title>", data, re.S)
                    chapters[name] = html_lib.unescape(found.group(1).decode("utf-8"))
    word_titles = {}
    for name in ("01-limits", "02-choose"):
        if exists(work, "word", name + ".docx"):
            with zipfile.ZipFile(place(work, "word", name + ".docx")) as z:
                word_titles[name] = html_lib.unescape(re.search(
                    r"<dc:title>(.*?)</dc:title>",
                    z.read("docProps/core.xml").decode("utf-8")).group(1))
                leaked += ["word/" + n for n in z.namelist() if b"formula-texts" in z.read(n)]
    word_title = word_titles.get("01-limits")
    manifest = read(work, "imsmanifest.xml") if exists(work, "imsmanifest.xml") else ""
    named = [html_lib.unescape(n) for n in re.findall(r"<title>(.*?)</title>", manifest)]
    for folder in ("html", "src"):
        for path in glob.glob(place(work, folder, "*")):
            if os.path.isfile(path) and "formula-texts" in read(path):
                leaked.append(path)
    copy = read(work, "src", "01-limits.md") if exists(work, "src", "01-limits.md") else ""
    chosen = read(work, "src", "02-choose.md") if exists(work, "src", "02-choose.md") else ""
    # The Markdown copy read again as a source, its title the heading's text.
    again = work + "-again"
    os.makedirs(again)
    for name, text in (("01-limits", copy), ("02-choose", chosen)):
        if text:
            with open(place(again, name + ".md"), "w", encoding="utf-8") as fh:
                fh.write(text)
    convert(again, "targets:\n  html:\n    format: html\n", fixtures=())
    read_again = read(again, "html", "01-limits.html") if exists(again, "html", "01-limits.html") \
        else ""
    chosen_again = read(again, "html", "02-choose.html") \
        if exists(again, "html", "02-choose.html") else ""
    return [
        ("a page's title has its heading's formulas as text, and a piece's the split cut, a "
         "repaired formula's as repaired",
         lambda: page_title("01-limits.html") == "Limits a/b and ℝⁿ"
         and page_title("01-limits--the-sqrt-x-section.html") == "The √x section"
         and page_title("01-limits--the-mean-bar-x.html") == "The mean X̄ − μ"),
        ("an EPUB chapter's title has them as text, a repaired formula's as repaired, and a "
         "binomial's its TeX between dollar signs",
         lambda: sorted(chapters.values()) == ["Choosing $\\binom{n}{k}$ and X̄",
                                               "Limits a/b and ℝⁿ"]),
        ("so does a Word file's title, and a Markdown copy's front matter, its heading "
         "keeping the formulas",
         lambda: word_title == "Limits a/b and ℝⁿ"
         and "title: Limits a/b and ℝⁿ\n" in copy
         and "# Limits $\\frac{a}{b}$ and $\\mathbb{R}^n$" in copy),
        ("a page's own title has a repaired formula as repaired, as its heading has it, in "
         "its <title>, a cartridge's name for it, a Word file's title, and a Markdown copy's "
         "front matter",
         lambda: page_title("02-choose.html") == "Choosing $\\binom{n}{k}$ and X̄"
         and "Choosing $\\binom{n}{k}$ and X̄" in named
         and word_titles.get("02-choose") == "Choosing $\\binom{n}{k}$ and X̄"
         and "title: Choosing \\$\\\\binom{n}{k}\\$ and X̄\n" in chosen
         and "# Choosing $\\binom{n}{k}$ and $\\bar{X}$" in chosen),
        ("the binomial, which can't be text, is its TeX in its page's title, said once, "
         "without Pandoc's warning",
         lambda: page_title("02-choose.html") == "Choosing $\\binom{n}{k}$ and X̄"
         and said.count("formula(s) in headings couldn't be written as text") == 1
         and "NOTE: 1 formula(s) in headings couldn't be written as text, as the others are, "
             "and are their TeX in a title made from their heading" in said
         and "an EPUB chapter's: \\binom{n}{k}." in said and "Could not convert" not in said),
        ("the texts the filters note reach no output",
         lambda: chapters and word_title and copy and not leaked),
        ("the Markdown copy read again has its heading for its title heading, shown once, "
         "its title the heading's text",
         lambda: read_again and len(re.findall(r"<h1\b", read_again)) == 1
         and html_lib.unescape(re.search(r"<title>(.*?)</title>", read_again).group(1))
         == "Limits a/b and \u211d\u207f"),
        ("and so does the copy of a page whose heading's formula was repaired",
         lambda: chosen_again and len(re.findall(r"<h1\b", chosen_again)) == 1
         and html_lib.unescape(re.search(r"<title>(.*?)</title>", chosen_again).group(1))
         == "Choosing $\\binom{n}{k}$ and X̄"),
    ]


def case_declared_formula_titles(work):
    """A title the source declares with a formula in it, Markdown's title:
    The $x^2$ law, has the formula's text where a title is text, as a title
    made from a heading has: a page's <title>, the contents page, the menu,
    the pager, a cartridge's names, a Word file's title, and an EPUB
    chapter's, where they had its TeX, and a Word file's title had lost it;
    it keeps the formula where it's shown, the title block and a Markdown
    copy's front matter. A formula that can't be text, a matrix, is its TeX
    between dollar signs there, and the run says so once, of titles. A
    book's heading for the page keeps the formula, an EPUB's numbered one
    too, its number before it, and the LaTeX's, where they had been the
    title's text."""
    os.makedirs(work)
    pages = {"01-declared": "---\ntitle: The $x^2$ law\n---\n\nText with no heading.\n",
             "02-headed": "---\ntitle: The $x^2$ law again\n---\n\n"
                          "# The $x^2$ law again\n\nText.\n",
             "03-matrix": "---\ntitle: The $\\begin{pmatrix}a & b\\end{pmatrix}$ row\n---\n\n"
                          "Text.\n"}
    for name, text in pages.items():
        with open(place(work, name + ".md"), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.declared\n  title: Declared\n"
                 "  numbering: true\n  contents:\n    - generate: toc\n"
                 "    - title: Part One\n      items: [01-declared, 02-headed, 03-matrix]\n")
    result = convert(work, "targets:\n  html:\n    format: html\n    menu: \"on\"\n"
                     "  epub:\n    format: epub3\n  word:\n    format: docx\n"
                     "  src:\n    format: markdown\n  tex:\n    format: latex\n",
                     project=False, fixtures=())
    said = result.stdout + result.stderr

    def page(name):
        return read(work, "html", name + ".html") if exists(work, "html", name + ".html") else ""

    def title(name):
        found = re.search(r"<title>(.*?)</title>", page(name), re.S)
        return html_lib.unescape(found.group(1)) if found else None

    def links(name):
        return [" ".join(html_lib.unescape(re.sub(r"<[^>]+>", "", x)).split())
                for x in re.findall(r"<a\b[^>]*>(.*?)</a>", page(name), re.S)]
    manifest = read(work, "imsmanifest.xml") if exists(work, "imsmanifest.xml") else ""
    named = [html_lib.unescape(n) for n in re.findall(r"<title>(.*?)</title>", manifest)]
    words, leaked = {}, []
    for name in pages:
        if exists(work, "word", name + ".docx"):
            with zipfile.ZipFile(place(work, "word", name + ".docx")) as z:
                core = z.read("docProps/core.xml").decode("utf-8")
                words[name] = [html_lib.unescape(x) for x in
                               re.findall(r"<dc:title>(.*?)</dc:title>", core)]
    chapters, headings = [], []
    for epub in glob.glob(place(work, "epub", "*.epub")):
        with zipfile.ZipFile(epub) as z:
            for name in sorted(z.namelist()):
                data = z.read(name)
                if b"formula-texts" in data:
                    leaked.append(name)
                if name.startswith("EPUB/text/ch"):
                    found = re.search(rb"<title>(.*?)</title>", data, re.S)
                    chapters.append(html_lib.unescape(found.group(1).decode("utf-8")))
                    found = re.search(rb"<h[1-6]\b[^>]*>(.*?)</h[1-6]>", data, re.S)
                    if found:
                        headings.append(found.group(1).decode("utf-8"))
    # The LaTeX's file for the chapter, Part One, which holds its pages.
    chapter = read(work, "tex", "01-declared.tex") if exists(work, "tex", "01-declared.tex") \
        else ""
    sections = re.findall(r"\\section\{(.*?)\}\\label", chapter, re.S)
    for folder in ("html", "src"):
        for path in glob.glob(place(work, folder, "*")):
            if os.path.isfile(path) and "formula-texts" in read(path):
                leaked.append(path)
    copy = read(work, "src", "01-declared.md") if exists(work, "src", "01-declared.md") else ""
    matrix = "The $\\begin{pmatrix}a & b\\end{pmatrix}$ row"
    # A book of one page, which nothing else names, is named by its title.
    lone = work + "-one"
    os.makedirs(lone)
    with open(place(lone, "only.md"), "w", encoding="utf-8") as fh:
        fh.write(pages["01-declared"])
    lone_said = convert(lone, "targets:\n  epub:\n    format: epub3\n", project=False,
                        fixtures=())
    lone_said = lone_said.stdout + lone_said.stderr
    lone_title = ""
    for epub in glob.glob(place(lone, "epub", "*.epub")):
        with zipfile.ZipFile(epub) as z:
            opf = [n for n in z.namelist() if n.endswith(".opf")]
            found = re.search(r"<dc:title[^>]*>(.*?)</dc:title>",
                              z.read(opf[0]).decode("utf-8")) if opf else None
            lone_title = html_lib.unescape(found.group(1)) if found else ""
    return [
        ("a page's <title> has a declared title's formula as text, with its number",
         lambda: title("01-declared") == "1.1 The x² law"
         and title("02-headed") == "1.2 The x² law again"
         and title("03-matrix") == "1.3 " + matrix),
        ("the title block, and the heading, keep the formula, the number before it",
         lambda: re.search(r'<h1 class="title">1\.1 The\s*<math\b', page("01-declared"))
         and re.search(r"<h1\b[^>]*>1\.2 The\s*<math\b", page("02-headed"))),
        ("so do the contents page, the menu, and the pager",
         lambda: "1.1 The x² law" in links("toc") and "1.2 The x² law again" in links("toc")
         and "1.1 The x² law" in links("02-headed")
         and "Previous: The x² law" in links("02-headed")),
        ("and the pager names the contents page by its title",
         lambda: "Previous: Contents" in links("01-declared")),
        ("and a cartridge's names, a Word file's title, one for each, and an EPUB chapter's",
         lambda: "1.1 The x² law" in named and "1.2 The x² law again" in named
         and words.get("01-declared") == ["The x² law"]
         and words.get("02-headed") == ["The x² law again"]
         and "1.1 The x² law" in chapters and "1.2 The x² law again" in chapters),
        ("a Markdown copy's front matter keeps the formula",
         lambda: "title: The $x^2$ law\n" in copy),
        ("an EPUB's heading for the page keeps the formula, its number before it",
         lambda: any(re.match(r"1\.1 The\s*<math\b", h) for h in headings)
         and any(re.match(r"1\.2 The\s*<math\b", h) for h in headings)),
        ("and so does the LaTeX's",
         lambda: len(sections) == 3 and all("\\(x^2\\)" in s for s in sections[:2])),
        ("a book of one page, which nothing else names, is named by its title's text",
         lambda: lone_title == "The x² law"
         and 'is titled "The x² law", as its one page says' in lone_said),
        ("a matrix, which can't be text, is its TeX, said once, of titles, without Pandoc's "
         "warning",
         lambda: said.count("formula(s) in titles couldn't be written as text") == 1
         and "NOTE: 1 formula(s) in titles couldn't be written as text, as the others are, "
             "and are their TeX where a title is text, a page's <title> and its entry in the "
             "contents among them: \\begin{pmatrix}a & b\\end{pmatrix}." in said
         and "Could not convert" not in said),
        ("the texts reach no output",
         lambda: chapters and words and copy and not leaked),
    ]


def case_title_block_formula(work):
    """A page with a subtitle, a date, or an abstract keeps the HTML title
    block, which shows its title; where the title is the page's heading's
    words, the block shows the heading, a formula in it as a formula, where
    it had shown the title's text, and <title> the text. A title the page
    declares, which a longer heading says, stands there as written."""
    os.makedirs(work)
    heading = "# Limits $\\frac{a}{b}$ and more\n\nText.\n"
    pages = {"01-own": "---\nsubtitle: A subtitle\n---\n\n" + heading,
             "02-declared": "---\ntitle: Limits\nsubtitle: A subtitle\n---\n\n" + heading}
    for name, text in pages.items():
        with open(place(work, name + ".md"), "w", encoding="utf-8") as fh:
            fh.write(text)
    convert(work, "targets:\n  html:\n    format: html\n", fixtures=())

    def page(name):
        return read(work, "html", name + ".html") if exists(work, "html", name + ".html") else ""

    def block(name):
        found = re.search(r'<h1 class="title">(.*?)</h1>', page(name), re.S)
        return found.group(1) if found else ""

    def title(name):
        found = re.search(r"<title>(.*?)</title>", page(name), re.S)
        return html_lib.unescape(found.group(1)) if found else None
    return [
        ("a title made from the heading is the heading in the title block, its formula "
         "MathML, the subtitle under it",
         lambda: re.match(r"Limits\s*<math\b", block("01-own"))
         and '<p class="subtitle">A subtitle</p>' in page("01-own")
         and title("01-own") == "Limits a/b and more"),
        ("a declared title the heading says more than stands there as written",
         lambda: block("02-declared") == "Limits" and "<math" not in block("02-declared")
         and title("02-declared") == "Limits"),
    ]


ALT_FORMULAS_MD = """# Squares

![A square of side $x^2$](square.png)

![Its caption, $\\frac{a}{b}$](square.png){alt="A square, in words of its own"}

![A square of side $x^2$, after [a link](https://example.org/)](square.png)

![A square of side $x^2$, with a note[^square]](square.png)

[^square]: A note on the square.

::: {.figure}
![A square of side $y^2$](square.png)

::: caption
A caption of its own, $\\frac{c}{d}$.
:::
:::

![A plain square](square.png)

An icon ![an icon of $\\sqrt{x}$](square.png) in a line.
"""

# Pictures on another server, for the EPUB alone, which makes each a link.
ALT_FORMULAS_REMOTE_MD = """# Remote

:::: {targets="ebook"}
![A square of side $z^2$](https://example.org/square.png)

![A plain circle](https://example.org/circle.png)

::: {.figure}
![A remote triangle](https://example.org/triangle.png)

::: caption
A caption of its own.
:::
:::
::::
"""

# A figure of an author's link, whose caption says what the link does, as
# Pandoc's HTML reader reads one: no picture's, so the writer's to show.
ALT_FORMULAS_LINK_HTML = ('<!DOCTYPE html><html lang="en"><head><title>A link</title></head>'
                          '<body><h1>A link</h1><figure><a href="https://example.org/">A '
                          'square</a><figcaption>A square</figcaption></figure></body></html>\n')

# A formula math-text.lua can't write, which is its TeX in the alt text,
# one in the text beside it, which is no picture's, and four in passages:
# a span's in a description and a div's for the page alone, which writes
# alt text so, and a div's for the Markdown copy alone, which keeps the
# formula, and a span's in a description in that div, for every target
# but the Word file.
ALT_FORMULAS_CHOOSE_MD = """# Choose

An icon ![a choice $\\binom{n}{k}$](square.png) here, and a choice $\\binom{e}{f}$ in the
text, which is no picture's.

And ![a spanned [$\\binom{c}{d}$]{targets="html"} choice](square.png) for the page.

::: {targets="html"}
For the page ![a pick $\\binom{r}{s}$](square.png) alone.
:::

::: {targets="md"}
For the copy ![a pick $\\binom{p}{q}$](square.png) alone, and
![a nested [$\\binom{g}{h}$]{targets="!word"} pick](square.png) in it.
:::
"""


def case_alt_formulas(work):
    """A formula in a picture's description is its text in the alt text,
    as in a title, x² where the writers had given its TeX, x^2: a page's
    and an EPUB's alt, a Word file's and AsciiDoc's, the two last a loss
    the run reports, but for a picture in a passage for another target;
    Markdown keeps the formula, its description the figure's caption read
    again. Where the HTML writer would have hidden a figure's caption
    repeating the alt text from a screen reader, its words are hidden in a
    span, but for a caption with a link, shown whole, and in one with a
    note the words and not the note's mark (case_caption_notes_links); a
    caption the alt text
    doesn't repeat is shown, its formula MathML, a figure div's own among
    them; and one with no formula is the writer's to hide, as it does. An
    EPUB's link for a picture on another server is named by the formula's
    text, and a caption beside it that says the same is hidden in a span,
    as beside a picture, which the writer hides beside no link, a formula
    in it or not; one of its own is shown, and one beside an author's
    link, which is no picture's. A formula that can't be text is its TeX
    between dollar signs in the alt text, as in a title, and the run says
    so once, of a passage's too, a span's in a description among them,
    where a target that writes alt text so keeps it, but not of one in the
    text, which is no picture's, nor of one only a Markdown copy keeps, a
    passage's or a page's variant's for it, nor where a Markdown copy is
    all the run writes."""
    os.makedirs(work)
    for name, page in (("01-squares", ALT_FORMULAS_MD), ("02-remote", ALT_FORMULAS_REMOTE_MD),
                       ("03-choose", ALT_FORMULAS_CHOOSE_MD)):
        with open(place(work, name + ".md"), "w", encoding="utf-8") as fh:
            fh.write(page)
    import importlib.util
    html_read = bool(importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml"))
    if html_read:
        with open(place(work, "04-link.html"), "w", encoding="utf-8") as fh:
            fh.write(ALT_FORMULAS_LINK_HTML)
    with open(place(work, "square.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    run = convert(work, "targets:\n  html:\n    format: html\n  ebook:\n    format: epub3\n"
                        "  word:\n    format: docx\n  md:\n    format: markdown\n"
                        "  adoc:\n    format: asciidoc\n", arguments=("--allow-remote-pictures",), fixtures=())
    choice = "a choice $\\binom{n}{k}$"
    # The same page in a book whose only target is a Markdown copy, which
    # keeps the formula: nothing to say.
    alone = beside(work, "markdown-alone")
    os.makedirs(alone)
    with open(place(alone, "03-choose.md"), "w", encoding="utf-8") as fh:
        fh.write(ALT_FORMULAS_CHOOSE_MD)
    with open(place(alone, "square.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    markdown_alone = convert(alone, "targets:\n  md:\n    format: markdown\n", arguments=("--allow-remote-pictures",), fixtures=())
    # A page's variant for the Markdown copy, whose formula no target that
    # writes alt text so has: nothing to say either.
    variant = beside(work, "variant")
    os.makedirs(variant)
    for name, page in (("05-pick.md", "# Pick\n\nText.\n"),
                       ("05-pick.md.md", "# Pick\n\nAn icon ![a pick $\\binom{v}{w}$](square.png)"
                                         " here.\n")):
        with open(place(variant, name), "w", encoding="utf-8") as fh:
            fh.write(page)
    with open(place(variant, "square.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    varied = convert(variant, "targets:\n  html:\n    format: html\n  md:\n    format: markdown\n",
                     arguments=("--allow-remote-pictures",), fixtures=())
    alts = ["A square of side x²", "A square, in words of its own",
            "A square of side x², after a link", "A square of side x², with a note",
            "A square of side y²", "A plain square", "an icon of √x"]

    def text(*parts):
        return read(work, *parts) if exists(work, *parts) else ""

    def chapter(heading):
        path = place(work, "ebook", "org.example.fixtures.epub")
        if not os.path.exists(path):
            return ""
        with zipfile.ZipFile(path) as epub:
            return "".join(t for t in (epub.read(name).decode("utf-8") for name in epub.namelist()
                                       if name.endswith(".xhtml") and "/text/" in name)
                           if f">{heading}</h1>" in t)

    def img_alts(markup):
        return [html_lib.unescape(a) for a in re.findall(r'<img\b[^>]*?\balt="([^"]*)"', markup)]

    def captions(markup):
        return re.findall(r"<figcaption([^>]*)>(.*?)</figcaption>", markup, re.S)

    def hidden_first(markup):
        found = captions(markup)
        return len(found) == 6 and found[0][0] == "" \
            and re.match(r'<span aria-hidden="true">A square of side\s*<math\b', found[0][1])

    def shown_rest(markup):
        found = captions(markup)
        return len(found) == 6 and all(attrs == "" and "aria-hidden" not in words
                                       for attrs, words in (found[1], found[2], found[4])) \
            and "<math" in found[1][1] and "<a href" in found[2][1] \
            and re.match(r"(<p>)?A caption of its own,\s*<math\b", found[4][1])

    def noted(markup):
        # The words hidden in a span, the formula MathML, and the note's
        # mark after them, shown.
        found = captions(markup)
        return len(found) == 6 and found[3][0] == "" and re.fullmatch(
            r'<span aria-hidden="true">A square of side\s*<math\b.*</math>,\s*with\s+a\s+note'
            r'</span><a\b[^>]*role="doc-noteref"[^>]*>(<sup>)?\d+(</sup>)?</a>', found[3][1],
            re.S)

    def writer_hidden(markup):
        found = captions(markup)
        return len(found) == 6 and found[5] == (' aria-hidden="true"', "A plain square")

    def descriptions():
        path = place(work, "word", "01-squares.docx")
        if not os.path.exists(path):
            return []
        with zipfile.ZipFile(path) as docx:
            xml = docx.read("word/document.xml").decode("utf-8")
        return [html_lib.unescape(d) for d in re.findall(r'<wp:docPr\b[^>]*?\bdescr="([^"]*)"', xml)]

    def lost():
        rows = list(csv.reader(text("fidelity.csv").lstrip("﻿").splitlines()))[1:]
        return sorted((row[0], row[3], "alt text" in row[4]) for row in rows
                      if len(row) > 4 and row[2] == "alt-formula")
    return [
        ("a page's alt text has each formula's text, the alt text a picture has of its own "
         "as given",
         lambda: img_alts(text("html", "01-squares.html")) == alts),
        ("and a figure's caption repeating it is hidden in a span, its formula MathML",
         lambda: hidden_first(text("html", "01-squares.html"))),
        ("but one the alt text doesn't repeat is shown, its formula MathML, a figure div's "
         "own caption too, and so is one with a link",
         lambda: shown_rest(text("html", "01-squares.html"))),
        ("and one with a note has its words hidden in a span, and its mark not",
         lambda: noted(text("html", "01-squares.html"))),
        ("and one with no formula the writer hides itself",
         lambda: writer_hidden(text("html", "01-squares.html"))),
        ("an EPUB's alt text and its captions are the page's",
         lambda: img_alts(chapter("Squares")) == alts and hidden_first(chapter("Squares"))
         and shown_rest(chapter("Squares")) and noted(chapter("Squares"))
         and writer_hidden(chapter("Squares"))),
        ("an EPUB's link for a picture on another server is named by the formula's text, "
         "and a caption beside it that says the same is hidden in a span, as beside a "
         "picture, a formula in it or not; one of its own is shown",
         lambda: re.search(r'<a href="https://example\.org/square\.png">A square of side z²</a>'
                           r'\s*<figcaption><span aria-hidden="true">A square of side <math\b',
                           chapter("Remote"))
         and re.search(r'<a href="https://example\.org/circle\.png">A plain circle</a>\s*'
                       r'<figcaption><span aria-hidden="true">A plain circle</span></figcaption>',
                       chapter("Remote"))
         and re.search(r'<a href="https://example\.org/triangle\.png">A remote triangle</a>\s*'
                       r'<figcaption>(<p>)?A caption of its own\.', chapter("Remote"))),
        ("but not one beside an author's link, which is no picture's, as the writer shows it"
         if html_read else "skip: an HTML source needs html5lib or lxml",
         lambda: not html_read or (
             re.search(r'<a href="https://example\.org/">A square</a>\s*'
                       r'<figcaption>A square</figcaption>', text("html", "04-link.html"))
             and re.search(r'<a href="https://example\.org/">A square</a>\s*'
                           r'<figcaption>A square</figcaption>', chapter("A link")))),
        ("a formula that can't be text is its TeX between dollar signs in the alt text, and "
         "the run says so once, of a passage's too, a span's in a description among them, "
         "where a target that writes alt text so keeps it, but not of one in the text",
         lambda: f'alt="{choice}"' in text("html", "03-choose.html")
         and 'alt="a pick $\\binom{r}{s}$"' in text("html", "03-choose.html")
         and 'alt="a spanned $\\binom{c}{d}$ choice"' in text("html", "03-choose.html")
         and run.stderr.count("formula(s) in pictures' descriptions") == 1
         and "NOTE: 3 formula(s) in pictures' descriptions couldn't be written as text, as "
             "the others are, and are their TeX in the pictures' alt text, every format's but "
             "a Markdown copy's, which keeps the formula: \\binom{n}{k}; \\binom{c}{d}; "
             "\\binom{r}{s}." in run.stderr and "\\binom{e}{f}" not in run.stderr),
        ("but not of one in a passage for the Markdown copy alone, which keeps the formula, "
         "nor where that copy is all the run writes, nor of a page's variant for it",
         lambda: "\\binom{p}{q}" not in run.stderr and "\\binom{g}{h}" not in run.stderr
         and "![a pick $\\binom{p}{q}$](square.png)" in text("md", "03-choose.md")
         and markdown_alone.returncode == 0
         and "pictures' descriptions" not in markdown_alone.stderr
         and "![a choice $\\binom{n}{k}$](square.png)" in read(alone, "md", "03-choose.md")
         and varied.returncode == 0 and "pictures' descriptions" not in varied.stderr
         and "![a pick $\\binom{v}{w}$](square.png)" in read(variant, "md", "05-pick.md")),
        ("a Word file's description has the formulas' text",
         lambda: descriptions() == alts),
        ("Markdown keeps the formula in the description, which is the figure's caption",
         lambda: "![A square of side $x^2$](square.png)" in text("md", "01-squares.md")
         and "![an icon of $\\sqrt{x}$](square.png)" in text("md", "01-squares.md")),
        ("AsciiDoc's alt has the formula's text",
         lambda: 'alt="A square of side x²"' in text("adoc", "01-squares.adoc")
         and 'alt="an icon of √x"' in text("adoc", "01-squares.adoc")),
        ("and the two files that read again, AsciiDoc's and Word's, report the loss once "
         "for each picture whose alt text had a formula, saying what happens, and not for "
         "one in a passage for another target, which they leave out",
         lambda: lost() == sorted((target, alt, True) for target in ("adoc", "word")
                                  for alt in alts + [choice] if alt not in (alts[1], alts[5]))),
    ]


NOTED_CAPTIONS_MD = """# Noted

![A plain circle, with two notes[^c1][^c2]](square.png)

![A *noted[^m]* triangle](square.png)

![A gray square[^g]](square.png){alt="A gray square"}

![A gray square, with a note[^h]](square.png){alt="Words of its own"}

![A plain square](square.png)

![See [the source](https://example.org/) for more](square.png)

![See [its source](https://example.org/) for a note[^l]](square.png)

[^c1]: The first note on the circle.
[^c2]: The second note on the circle.
[^m]: A note in the emphasis.
[^g]: A note on the gray square.
[^h]: A note on the other gray square.
[^l]: A note beside a link.
"""

# A picture on another server, for the EPUB alone, which makes it a link.
NOTED_CAPTIONS_REMOTE_MD = """# Remote

:::: {targets="ebook"}
![A remote square, with a note[^r]](https://example.org/square.png)

![A remote circle, see [its source](https://example.org/)](https://example.org/circle.png)
::::

[^r]: A note on the remote square.
"""


def case_caption_notes_links(work):
    """A figure's caption with a note that says what its picture's alt
    text says, which Pandoc's HTML writer hid from a screen reader whole,
    its notes' marks too, so that none could be reached from the figure:
    its words are hidden in a span, and its marks aren't, on a page and in
    an EPUB, each mark a link to its note after the words, two in a row
    each its own, the mark page.css draws their comma in between them
    (target-blocks.lua's note_comma), and one in emphasis with the words
    around it hidden. So
    beside a picture whose alt attribute says what the caption says, but
    not beside one whose alt text is its own, whose caption is shown; and
    beside an EPUB's link for a picture on another server. One with an
    author's link, which the writer hid with the link, is shown whole, its
    words said twice, a note in it too, and so beside the EPUB's link. One
    with neither is the writer's to hide, as it was. (A caption with a
    formula and a note, or a link: case_alt_formulas.)"""
    os.makedirs(work)
    for name, page in (("01-noted", NOTED_CAPTIONS_MD), ("02-remote", NOTED_CAPTIONS_REMOTE_MD)):
        with open(place(work, name + ".md"), "w", encoding="utf-8") as fh:
            fh.write(page)
    with open(place(work, "square.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    run = convert(work, "targets:\n  html:\n    format: html\n  ebook:\n    format: epub3\n",
                  arguments=("--allow-remote-pictures",), fixtures=())

    def fail(message):
        print("        " + message[:2000])
        return False

    def page():
        return read(work, "html", "01-noted.html") if exists(work, "html", "01-noted.html") \
            else ""

    def chapter(heading):
        path = place(work, "ebook", "org.example.fixtures.epub")
        if not os.path.exists(path):
            return ""
        with zipfile.ZipFile(path) as epub:
            return "".join(t for t in (epub.read(name).decode("utf-8") for name in epub.namelist()
                                       if name.endswith(".xhtml") and "/text/" in name)
                           if f">{heading}</h1>" in t)

    def shapes(markup):
        """Each figure's caption, its attributes and its parts: [hidden: …]
        a span hidden from a screen reader, [mark] a note's mark, linking
        to a note the markup has."""
        out = []
        for attrs, words in re.findall(r"<figcaption([^>]*)>(.*?)</figcaption>", markup, re.S):
            words = re.sub(r"\s+", " ", words)

            def mark(match):
                target = re.search(r'href="#([^"]+)"', match.group(0))
                return "[mark]" if target and f'id="{target.group(1)}"' in markup else "[lost]"
            words = re.sub(r'<a\b[^>]*role="doc-noteref"[^>]*>.*?</a>', mark, words)
            out.append((attrs, re.sub(r'<span aria-hidden="true">(.*?)</span>', r"[hidden: \1]",
                                      words)))
        return out

    def img_alts(markup):
        return [html_lib.unescape(a) for a in re.findall(r'<img\b[^>]*?\balt="([^"]*)"', markup)]
    expected = [("", '[hidden: A plain circle, with two notes][mark]<span class="note-comma">'
                     '</span>[mark]'),
                ("", "[hidden: A ]<em>[hidden: noted][mark]</em>[hidden:  triangle]"),
                ("", "[hidden: A gray square][mark]"),
                ("", "A gray square, with a note[mark]"),
                (' aria-hidden="true"', "A plain square"),
                ("", 'See <a href="https://example.org/">the source</a> for more'),
                ("", 'See <a href="https://example.org/">its source</a> for a note[mark]')]
    alts = ["A plain circle, with two notes", "A noted triangle", "A gray square",
            "Words of its own", "A plain square", "See the source for more",
            "See its source for a note"]
    return [
        ("the book is converted", lambda: run.returncode == 0 or fail(run.stderr[-2000:])),
        ("a caption with a note that says what the alt text says has its words hidden in a "
         "span on a page, and each mark after them, a link to its note, two in a row and one "
         "in emphasis; so beside a picture whose alt attribute says it, but not one whose alt "
         "text is its own; one with an author's link is shown whole, a note in it too; and one "
         "with neither the writer hides, as it did",
         lambda: shapes(page()) == expected and img_alts(page()) == alts
         or fail(repr(shapes(page())))),
        ("and in an EPUB",
         lambda: shapes(chapter("Noted")) == expected and img_alts(chapter("Noted")) == alts
         or fail(repr(shapes(chapter("Noted"))))),
        ("and beside an EPUB's link for a picture on another server, one with an author's link "
         "shown whole there too",
         lambda: re.search(r'<a href="https://example\.org/square\.png">A remote square, with a '
                           r'note</a>', chapter("Remote"))
         and shapes(chapter("Remote")) == [
             ("", "[hidden: A remote square, with a note][mark]"),
             ("", 'A remote circle, see <a href="https://example.org/">its source</a>')]
         or fail(repr(shapes(chapter("Remote"))))),
    ]


def case_numbered_titles(work):
    """A numbered book's page has its number in its <title> and its own
    heading, whatever its title holds: a character outside ASCII, which the
    page writes as a reference (Newton&#x2019;s), a formula, read as its
    text, and a note, whose mark the title hasn't, where those three had
    been left without it."""
    os.makedirs(work)
    pages = {"01-newton": "# Newton\u2019s Laws\n\nText.\n",
             "02-limits": "# Limits $\\frac{a}{b}$ and $\\mathbb{R}^n$\n\nText.\n",
             "03-note": "# A heading with a note[^1]\n\nText.\n\n[^1]: The note.\n",
             "04-plain": "# Plain Laws\n\nText.\n"}
    for name, text in pages.items():
        with open(place(work, name + ".md"), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.numbered\n  title: Numbered\n"
                 "  numbering: true\n  contents:\n    - title: Part One\n"
                 "      items: [01-newton, 02-limits, 03-note, 04-plain]\n")
    convert(work, "targets:\n  html:\n    format: html\n", project=False, fixtures=())

    def shown(name):
        page = read(work, "html", name + ".html") if exists(work, "html", name + ".html") else ""
        title = re.search(r"<title>(.*?)</title>", page, re.S)
        heading = re.search(r"<h1\b[^>]*>(.*?)</h1>", page, re.S)
        return (html_lib.unescape(title.group(1)) if title else "",
                html_lib.unescape(re.sub(r"<[^>]+>", "", heading.group(1))) if heading else "")
    return [
        ("a title with a character outside ASCII has its number, in the <title> and the heading",
         lambda: shown("01-newton") == ("1.1 Newton\u2019s Laws", "1.1 Newton\u2019s Laws")),
        ("a title with a formula has it, the heading's formula read as its text",
         lambda: shown("02-limits")[0] == "1.2 Limits a/b and \u211d\u207f"
         and shown("02-limits")[1].startswith("1.2 Limits")),
        ("a heading with a note has it, its mark aside",
         lambda: shown("03-note")[0] == "1.3 A heading with a note"
         and shown("03-note")[1].startswith("1.3 A heading with a note")),
        ("and a title of ASCII alone, as before",
         lambda: shown("04-plain") == ("1.4 Plain Laws", "1.4 Plain Laws")),
    ]


def case_link_titles(work):
    """A link's title survives from every source through every target:
    Markdown and AsciiDoc titles, HTML's title attribute, and Word's
    ScreenTip, which Pandoc's reader drops; and the Markdown and AsciiDoc
    targets, whose writers drop it, write it so it reads back."""
    import importlib.util, zipfile as zf
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    pages = {
        "md.md": '# Markdown page\n\nBare: [https://doi.org/10.5555/md](https://doi.org/10.5555/md "DOI for Markdown").\n'
                 'Hard: [Smith, J. 2005](https://example.org/md "Smith\'s study, 2005").\n',
        "html.html": '<!DOCTYPE html><html lang="en"><head><title>HTML page</title></head><body><h1>HTML page</h1>'
                     '<p>Bare: <a href="https://doi.org/10.5555/html" title="DOI for HTML">https://doi.org/10.5555/html</a>.</p></body></html>',
        "adoc.adoc": '= AsciiDoc page\n\nNamed: link:https://example.org/adoc["the AsciiDoc site",title="Named in AsciiDoc"].\n',
    }
    for name, text in pages.items():
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    word = place(work, "word.docx")
    started(["pandoc", "-f", "markdown", "-o", word], input=
                   "# Word page\n\nBare: [https://doi.org/10.5555/docx](https://doi.org/10.5555/docx).\n"
                   "Internal: [the heading](#word-page).\n", text=True, capture_output=True)
    with zf.ZipFile(word) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    fixed = []
    for info, data in items:
        if info.filename == "word/document.xml":
            xml = data.decode("utf-8")
            xml = re.sub(r'(<w:hyperlink r:id="[^"]+")', r'\1 w:tooltip="DOI for Word"', xml, count=1)
            # The anchor is the bookmark name Pandoc's writer gave the id,
            # which is word-page in 3.11 and a hash in 3.12 (#11845).
            xml = re.sub(r'(<w:hyperlink w:anchor="(?:word-page|_[0-9a-f]{39})")',
                         r'\1 w:tooltip="Internal, in Word"', xml, count=1)
            data = xml.encode("utf-8")
        fixed.append((info, data))
    with zf.ZipFile(word, "w", zf.ZIP_DEFLATED) as z:
        for info, data in fixed:
            z.writestr(info, data)

    def convert_in(where, config):
        with open(place(where, "conversion.yaml"), "w") as fh:
            fh.write(config)
        started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                       cwd=where, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    convert_in(work, "targets:\n  html:\n    format: html\n  md:\n    format: markdown\n"
                     "  adoc:\n    format: asciidoc\n")
    back = {}
    for t in ("md", "adoc"):
        where = work + "-" + t
        if exists(work, t):
            shutil.copytree(place(work, t), where,
                            ignore=shutil.ignore_patterns("intermediates"))
            convert_in(where, "targets:\n  html:\n    format: html\n")
        back[t] = where

    def titles(where):
        found = {}
        for name in sorted(os.listdir(place(where, "html"))) if exists(where, "html") else []:
            if name.endswith(".html"):
                s = read(where, "html", name)
                for m in re.finditer(r'<a\b([^>]*)>(.*?)</a>', s, re.S):
                    title = re.search(r'title="([^"]*)"', m.group(1))
                    if title:
                        found[(name, re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip())] = title.group(1)
        return found
    direct = titles(work)
    expected = {"DOI for Markdown", "Smith&#39;s study, 2005", "DOI for HTML",
                "Named in AsciiDoc", "DOI for Word", "Internal, in Word"}
    return [
        ("every source's link titles reach the HTML, Word's ScreenTips "
         "included", lambda: set(direct.values()) == expected),
        ("written as Markdown and read back, every title is the same",
         lambda: titles(back["md"]) == direct),
        ("written as AsciiDoc and read back, every title is the same",
         lambda: titles(back["adoc"]) == direct),
    ]


def case_html_table_repairs(work):
    """A table with a second header row partway down is two tables; a
    scope Pandoc can't place and an impossible attribute name are dropped."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work)
    with open(place(work, "t.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>T</title></head><body><h1>T</h1>'
                 '<table id="tab"><tbody id="body1"><tr id="r1"><th scope="col">Nouns</th>'
                 '<th scope="col">Not</th></tr><tr><td>Mom</td><td>mom</td></tr>'
                 '<tr id="r3"><th scope="col">Adjectives</th><th scope="col">Not</th></tr>'
                 '<tr><td>French</td><td>french fries</td></tr></tbody></table>'
                 '<table><tr><th>K</th><th>V</th></tr><tr><th scope="col">a</th><td>1</td></tr>'
                 '<tr><td>b</td><td>2</td></tr></table>'
                 '<div style="color: red" font-family:\'montserrat\',sans-serif;"="">Styled.</div>'
                 '</body></html>')
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    page = read(work, "html", "t.html") if exists(work, "html", "t.html") else ""
    return [
        ("a second header row partway down makes a second table, headed by it",
         lambda: page.count("<table") == 3 and page.count("<thead") == 3
         and page.index("Nouns") < page.index("Adjectives")),
        ("no cell keeps a scope as a td, and no id is written twice",
         lambda: "<td scope" not in page and page.count('id="body1"') <= 1
         and page.count('id="r1"') == 1),
        ("an attribute name that can't be one is dropped",
         lambda: "montserrat" not in page and "Styled." in page),
    ]



HEAD_ONLY = """<!DOCTYPE html><html lang="en"><head><title>Heads</title></head><body>
<h1>Heads</h1>
<table><caption>Charges</caption><thead>
<tr><th scope="col">peak</th><th scope="col">m/z</th><th scope="col">Z</th></tr>
<tr><td>M1</td><td>1112</td><td>9</td></tr>
<tr><td>M2</td><td>1001</td><td>10</td></tr>
<tr><td>M3</td><td>910</td><td>&#x2014;</td></tr>
</thead></table>
<table><caption>Pennies</caption><thead>
<tr><th colspan="2">First</th><th colspan="2">Second</th></tr>
<tr><th>Penny</th><th>Mass</th><th>Penny</th><th>Mass</th></tr>
<tr><td>1</td><td>3.080</td><td>1</td><td>3.052</td></tr>
<tr><td>2</td><td>3.094</td><td>2</td><td>3.141</td></tr>
</thead></table>
<table><caption>Plates</caption><thead>
<tr><th></th><th colspan="2">R = 1.00</th><th colspan="2">R = 1.25</th></tr>
<tr><td>k</td><td>a = 1.05</td><td>a = 1.10</td><td>a = 1.05</td><td>a = 1.10</td></tr>
</thead><tbody>
<tr><td>0.5</td><td>63500</td><td>17400</td><td>99200</td><td>27200</td></tr>
<tr><td>1.0</td><td>28200</td><td>7740</td><td>44100</td><td>12100</td></tr>
</tbody></table>
<table><caption>Grid</caption><thead>
<tr><td></td><th>A</th><th>B</th></tr>
<tr><th>x</th><td>1</td><td>2</td></tr>
<tr><th>y</th><td>3</td><td>4</td></tr>
</thead></table>
<table><caption>Prices</caption><thead>
<tr><td>Year</td><td>Price</td></tr>
<tr><td>2020</td><td>10</td></tr>
<tr><td>2021</td><td>12</td></tr>
</thead></table>
</body></html>
"""


def case_empty_header_read_back(work):
    """A page the run wrote, read as a source: an empty header cell, which
    a page has as a marked data cell, is a header cell again, so a table
    labeled down its first column with one label empty keeps its header
    column, and comes out as it went in."""
    os.makedirs(work)
    with open(place(work, "labels.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html>\n<html lang="en"><head><title>Labels</title></head><body>\n'
                 "<h1>Labels</h1>\n"
                 "<table><tbody>\n"
                 '<tr><th scope="row">Python</th><td>one</td></tr>\n'
                 '<tr><th scope="row"></th><td>two</td></tr>\n'
                 '<tr><th scope="row">Pyret</th><td>three</td></tr>\n'
                 "</tbody></table>\n"
                 "<table><thead><tr><th></th><th>Left</th></tr></thead><tbody>\n"
                 '<tr><th scope="row">Up</th><td>1</td></tr>\n'
                 '<tr><th scope="row">Down</th><td>2</td></tr>\n'
                 "</tbody></table>\n</body></html>\n")
    first = convert(work, fixtures=())
    written = read(work, "html", "labels.html") if exists(work, "html", "labels.html") else ""
    back = beside(work, "back")
    os.makedirs(back)
    with open(place(back, "labels.html"), "w", encoding="utf-8") as fh:
        fh.write(written)
    second = convert(back, fixtures=())
    again = read(back, "html", "labels.html") if exists(back, "html", "labels.html") else ""

    def tables(page):
        return re.findall(r"<table\b.*?</table>", page, re.S)
    return [
        ("a page has each empty header cell as a marked data cell, the others header cells",
         lambda: first.returncode == 0 and len(tables(written)) == 2
         and [t.count('class="empty-header"') for t in tables(written)] == [1, 1]
         and [t.count('<th scope="row"') for t in tables(written)] == [2, 2]
         or fail(first.stderr[-400:] + str(tables(written)))),
        ("read as a source, the page keeps its header column and its head row's corner: "
         "the tables come out as they went in",
         lambda: second.returncode == 0 and tables(again) == tables(written)
         or fail(second.stderr[-400:] + str(tables(again)))),
    ]


def case_head_only_tables(work):
    """A table whose <thead> holds every row, its rows of data too, as
    LibreTexts' editor writes one: Pandoc's reader made every row a header
    row, so every cell was a <th>, the table had no body, and a Word file
    repeated every row as a header. Its rows of data are its body now, and
    its header rows, two of them or one, an empty <td> in a corner among
    them, its head; a head whose first row is data is all body, which the
    header guess reads; and a head with a body after it stays as its
    author divided it, a row of <td> in it a header still."""
    import importlib.util
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        return [("skip: HTML sources need html5lib or lxml", lambda: True)]
    os.makedirs(work, exist_ok=True)
    with open(place(work, "heads.html"), "w", encoding="utf-8") as fh:
        fh.write(HEAD_ONLY)
    result = convert(work, "targets:\n  html:\n    format: html\n"
                           "  word:\n    format: docx\n", fixtures=())
    page = read(work, "html", "heads.html") if exists(work, "html", "heads.html") else ""

    def rows(table, part):
        """How many rows a table of the page holds in its head or its body."""
        return sum(m.group(0).count("<tr") for m in re.finditer(
            r"<%s\b.*?</%s>" % (part, part), table, re.S))
    tables = re.findall(r"<table\b.*?</table>", page, re.S)
    # Its data cells: an empty header cell is written as a <td> too, marked
    # (lib/headercells.py).
    corner = '<td class="empty-header"></td>'
    shape = [(rows(t, "thead"), rows(t, "tbody"), t.count("<td") - t.count(corner))
             for t in tables]
    words = glob.glob(place(work, "word", "*.docx"))
    repeated = []
    if words:
        with zipfile.ZipFile(words[0]) as z:
            xml = z.read("word/document.xml").decode("utf-8")
        repeated = [len(re.findall(r"<w:tblHeader\b", t))
                    for t in re.findall(r"<w:tbl>.*?</w:tbl>", xml, re.S)]
    found = []
    if exists(work, "output-check.csv"):
        with open(place(work, "output-check.csv"), encoding="utf-8-sig") as fh:
            found = [row["Check"] for row in csv.DictReader(fh)]
    return [
        ("a table whose head held every row has a body of its rows of data, its header "
         "row its head",
         lambda: result.returncode == 0 and len(shape) == 5 and shape[0] == (1, 3, 9)),
        ("two header rows stay its head, and so does a header row with an empty <td> in "
         "its corner, its body's rows headed by a <th> each",
         lambda: len(shape) == 5 and shape[1] == (2, 2, 8) and shape[3] == (1, 2, 4)
         and tables[3].count('<th scope="row">') == 2 and tables[3].count(corner) == 1),
        ("a head whose first row is data is all body, which the header guess reads",
         lambda: len(shape) == 5 and shape[4][1] >= 2 and shape[4][2] >= 4),
        ("a head with a body after it is as its author divided it, a row of <td> in it a "
         "header still",
         lambda: len(shape) == 5 and shape[2] == (2, 2, 10) and tables[2].count(corner) == 1),
        ("and a Word file repeats only the header rows",
         lambda: repeated[:4] == [1, 2, 2, 1] and len(repeated) == 5 and repeated[4] <= 1),
        ("the output check finds no table without a data cell",
         lambda: "table-without-data-cells" not in found),
    ]

BARE_MD = """# References

Klein and Stern. 2005. "Professors and Their Politics." [https://doi.org/10.1080/08913810508443640](https://doi.org/10.1080/08913810508443640).

Data and Story Library. [dasl.datadescription.com/datafile/cars](https://dasl.datadescription.com/datafile/cars).

An archive at [ftp://ftp.example.org/pub/data.csv](ftp://ftp.example.org/pub/data.csv) and a titled one [https://example.org/titled](https://example.org/titled "The source's own title").

A [named link](https://example.org/named), and the DOI again: [https://doi.org/10.1080/08913810508443640](https://doi.org/10.1080/08913810508443640).
"""


def case_bare_links(work):
    """Bare links are reported once per address, and the sidecar replaces
    an address and its text, or the text alone, or sets a title, or keeps
    the link and the source's title."""
    import csv as csvmod
    os.makedirs(work)
    with open(place(work, "refs.md"), "w", encoding="utf-8") as fh:
        fh.write(BARE_MD)
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")

    def run():
        return started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"], cwd=work,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
    first = run()
    report = []
    if exists(work, "bare-links-new.csv"):
        with open(place(work, "bare-links-new.csv"), encoding="utf-8-sig") as fh:
            report = list(csvmod.DictReader(fh))
    by_url = {r["URL"]: r for r in report}
    with open(place(work, "bare-links.csv"), "w", encoding="utf-8") as fh:
        fh.write("URL,Replacement,Title\n"
                 "https://doi.org/10.1080/08913810508443640,https://doi.org/10/b8xx35,DOI for Klein and Stern 2005\n"
                 "https://dasl.datadescription.com/datafile/cars,The Data and Story Library's cars data,\n"
                 "ftp://ftp.example.org/pub/data.csv,,Car data as CSV\n"
                 "https://example.org/titled,,\n"
                 "https://example.org/not-in-the-book,,\n")
    second = run()
    page = read(work, "html", "refs.html") if exists(work, "html", "refs.html") else ""
    links = [(" ".join(m.group(1).split()), " ".join(m.group(2).split()))
             for m in re.finditer(r"<a\b(.*?)>(.*?)</a>", page, re.S)]
    return [
        ("each bare address is reported once, text without https:// included, "
         "and a named link isn't", lambda: sorted(by_url) == [
            "ftp://ftp.example.org/pub/data.csv",
            "https://dasl.datadescription.com/datafile/cars",
            "https://doi.org/10.1080/08913810508443640",
            "https://example.org/titled"]),
        ("a row has the text before the link, and the link's own title",
         lambda: "Professors and Their Politics" in by_url[
             "https://doi.org/10.1080/08913810508443640"]["Context"]
         and by_url["https://example.org/titled"]["Title"] == "The source's own title"),
        ("a URL replacement replaces the address and text everywhere, with "
         "the title", lambda: links.count(('href="https://doi.org/10/b8xx35" '
                                           'title="DOI for Klein and Stern 2005"',
                                           "https://doi.org/10/b8xx35")) == 2),
        ("text replaces only the text; a title alone leaves a link bare",
         lambda: ('href="https://dasl.datadescription.com/datafile/cars"',
                  "The Data and Story Library's cars data") in links
         and ('href="ftp://ftp.example.org/pub/data.csv" title="Car data as CSV"',
              "ftp://ftp.example.org/pub/data.csv") in links),
        ("a blank row keeps the link and the source's title; a named link is "
         "untouched", lambda: ('href="https://example.org/titled" '
                               'title="The source&#39;s own title"',
                               "https://example.org/titled") in links
         and ('href="https://example.org/named"', "named link") in links),
        ("with every bare link decided there's no report, and a row matching "
         "none is named", lambda: not exists(work, "bare-links-new.csv")
         and "not-in-the-book" in second.stderr),
    ]


PNG_1PX = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def solid_png(path, width=40, height=20, rgb=(0, 0, 128)):
    """A PNG of one color, navy unless given, written without an imaging
    library: Pillow isn't one of the requirements, and a machine without
    it erred in three cases."""
    import struct
    import zlib

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n"
                 + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def run_tool(cwd, args, util=False):
    """One of the pipeline's scripts, from bin/ or util/, run in cwd."""
    script = os.path.join(ROOT, "util" if util else "bin", args[0])
    return started([sys.executable, "-B", script] + args[1:], cwd=cwd,
                          capture_output=True, text=True)


# Word's own equations as the statistics textbook writes them: a bar as an
# upper limit holding a macron, an en dash for a minus, the micro sign, a
# slashed O for H's zero, a one-character y-hat, and the increment sign,
# with an en dash inside normal text, which is text and stays; and an
# accent of the macron, as LibreOffice writes a bar, which reads as \bar.
WORD_EQUATION = (
    '<m:oMath><m:sSub><m:e><m:r><m:t>\u00b5</m:t></m:r></m:e><m:sub><m:limUpp>'
    '<m:e><m:r><m:t>x</m:t></m:r></m:e><m:lim><m:r><m:rPr><m:sty m:val="p" /></m:rPr>'
    '<m:t>\u00af</m:t></m:r></m:lim></m:limUpp></m:sub></m:sSub>'
    '<m:r><m:rPr><m:sty m:val="p" /></m:rPr><m:t>\u2013</m:t></m:r>'
    '<m:sSub><m:e><m:r><m:t>H</m:t></m:r></m:e><m:sub><m:r><m:t>\u00d8</m:t></m:r></m:sub></m:sSub>'
    '<m:r><m:t>\u0177=a</m:t></m:r>'
    '<m:acc><m:accPr><m:chr m:val="\u00af" /></m:accPr><m:e><m:r><m:t>z</m:t></m:r></m:e></m:acc>'
    '<m:r><m:rPr><m:nor /></m:rPr><m:t>pages 1\u20135 %\u2206Q</m:t></m:r></m:oMath>')


def case_word_equations(work):
    """format: source writes math.repair_equations into a Word file's own
    equations, and with the setting off leaves them as they were."""
    os.makedirs(work)
    started(["pandoc", "-o", place(work, "eq.docx")],
                   input="# Equations\n\nThe test: $a$.\n", text=True, check=True)
    path = place(work, "eq.docx")
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            if info.filename == "word/document.xml":
                data = re.sub(r"<m:oMath>.*?</m:oMath>", WORD_EQUATION,
                              data.decode("utf-8"), count=1, flags=re.S).encode("utf-8")
            z.writestr(info, data)

    sys.path.insert(0, os.path.join(ROOT, "lib"))
    import docxrepair

    def tex_of(path, as_pipeline=True):
        # As a conversion reads a Word file, through docxrepair's copy, or
        # as Pandoc alone does.
        if as_pipeline:
            copy = place(work, "read-" + os.path.basename(path))
            docxrepair.repaired_copy(path, copy)
            path = copy
        back = started(["pandoc", "-f", "docx", "-t", "json", path],
                              capture_output=True, text=True)
        tex = [n["c"][1] for n in walk_json(json.loads(back.stdout)) if n.get("t") == "Math"]
        return tex[0] if tex else ""

    def build(setting):
        with open(place(work, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  source:\n    format: source\n" + setting)
        result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                                cwd=work, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
        return result, tex_of(place(work, "source", "eq.docx"))
    on_result, on = build("")
    on_alone = tex_of(place(work, "source", "eq.docx"), as_pipeline=False)
    with zipfile.ZipFile(place(work, "source", "eq.docx")) as z:
        on_xml = z.read("word/document.xml").decode("utf-8")
    # The keep sidecar names the equation by its Before in the report, the
    # TeX the filter read; a second row names nothing.
    with open(place(work, "math-repaired.csv"), encoding="utf-8-sig", newline="") as fh:
        before = next((row["Before"] for row in csv.DictReader(fh)
                       if row["Kind"] == "equation"), "")
    off_result, off = build("    math:\n      repair_equations: false\n")
    with open(place(work, "math-keep.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Kind", "Page", "Before"], ["equation", "eq", before],
                                  ["expression", "", "\u03b2 = 7"]])
    kept_result, kept = build("")
    kept_said = kept_result.stdout + kept_result.stderr
    off_kept_result, _ = build("    math:\n      repair_equations: false\n")
    off_kept_said = off_kept_result.stdout + off_kept_result.stderr
    return [
        # As a conversion reads it back: \mu for the Greek letter, - for the
        # minus, and \bar for the accent of the macron, which Narrator reads
        # in Word where it said nothing for the overline Pandoc writes.
        ("the copy's equation reads back with a bar, mu, a minus, H sub 0, "
         "a hatted y, and Delta",
         lambda: all(part in on for part in ("\\mu_{\\bar{x}} - H_{0}",
                                             "\\hat{y}", "\\bar{z}", "\u0394"))
         and not any(c in on for c in "\u00b5\u00d8\u0177\u2206")),
        ("the bar is an accent of the macron, the limit gone, which Pandoc alone reads as "
         "\\overline",
         lambda: '<m:acc><m:accPr><m:chr m:val="\u00af" /></m:accPr><m:e><m:r><m:t>x</m:t>'
         in on_xml and "<m:limUpp>" not in on_xml and on_xml.count("<m:acc>") == 3
         and "\\mu_{\\overline{x}}" in on_alone),
        ("a range's en dash in normal text stays an en dash",
         lambda: "1\u20135" in on),
        ("the run says how many equations it repaired, and how many characters: mu, the "
         "bar, the minus, the zero, the hat, and Delta",
         lambda: "1 Word equation(s) given the characters they mean (6 change(s))"
         in on_result.stdout + on_result.stderr),
        ("with math.repair_equations off, the equation is as it was",
         lambda: "\u00b5" in off and "\\overset" in off),
        ("an equation the keep sidecar names by the report's Before, its accent of "
         "the macron read as \\bar, is as it was in the copy, and the run says so",
         lambda: "\\bar{z}" in before and kept == tex_of(place(work, "eq.docx"))
         and "\\overset" in kept and "1 equation(s) kept as they were" in kept_said),
        ("a row of the keep sidecar that keeps nothing is warned about",
         lambda: "1 row(s) of math-keep.csv kept nothing" in kept_said
         and "expression,,\u03b2 = 7" in kept_said),
        ("but not an equation's with math.repair_equations off, since it couldn't keep "
         "anything; text's still is",
         lambda: "1 row(s) of math-keep.csv kept nothing" in off_kept_said
         and "expression,,\u03b2 = 7" in off_kept_said and "equation,eq," not in off_kept_said),
    ]


def _text_run(text, props=""):
    return ('<m:r><m:rPr><m:nor />%s</m:rPr><m:t xml:space="preserve">%s</m:t></m:r>'
            % (props, text))


# An equation's text in each shape Pandoc reads differently: runs side by
# side one \text{} (Word splits a run where it likes), but each its own in
# parentheses, an m:e; a bond, a range, a charge, a mark set under
# something, a limit under lim, a text set over x, literal text, a
# subscript's slashed O as text, a bond in a fraction across a spelling
# mark and an empty run, a run in an insertion, text set over a brace and
# under one, and text after math in a limit, which isn't a mark.
WORD_EQUATION_TEXTS = [
    _text_run("16 \u2013 2P") + _text_run(" \u2013 ") + _text_run("2"),
    _text_run("H") + '<w:proofErr w:type="spellStart" />' + _text_run("\u2013Cl"),
    "<m:d><m:e>" + _text_run("16 ") + _text_run("\u2013 ", '<m:sty m:val="b" />')
    + _text_run("2P") + "</m:e></m:d>",
    _text_run("1990\u20132000"),
    "<m:sSup><m:e>" + _text_run("Cl") + "</m:e><m:sup>" + _text_run("\u2013") + "</m:sup></m:sSup>",
    "<m:limLow><m:e>" + _text_run("of") + "</m:e><m:lim>" + _text_run("\u2013")
    + "</m:lim></m:limLow>",
    '<m:limLow><m:e><m:r><m:rPr><m:sty m:val="p" /></m:rPr><m:t>lim</m:t></m:r></m:e><m:lim>'
    + _text_run("n \u2013 1") + "</m:lim></m:limLow>",
    "<m:limUpp><m:e><m:r><m:t>x</m:t></m:r></m:e><m:lim>" + _text_run("\u2013")
    + "</m:lim></m:limUpp>",
    '<m:r><m:t>a</m:t></m:r><m:r><m:rPr><m:lit /></m:rPr><m:t>\u00b7</m:t></m:r>'
    '<m:r><m:rPr><m:lit /></m:rPr><m:t> \u2013 </m:t></m:r><m:r><m:t>b</m:t></m:r>',
    "<m:sSub><m:e><m:r><m:t>H</m:t></m:r></m:e><m:sub>" + _text_run("\u00d8") + "</m:sub></m:sSub>",
    "<m:f><m:num>" + _text_run("H") + '<w:proofErr w:type="spellStart" />' + _text_run("\u2013Cl")
    + "</m:num><m:den>" + _text_run("H") + "<m:r><m:t></m:t></m:r>" + _text_run("\u2013Cl")
    + "</m:den></m:f>",
    _text_run("16 \u2013 2P") + '<w:ins w:id="1" w:author="A">' + _text_run(" \u2013 2") + "</w:ins>",
    "<m:groupChr><m:e>" + _text_run("a \u2013 b") + "</m:e></m:groupChr>",
    '<m:groupChr><m:groupChrPr><m:chr m:val="\u23de" /><m:pos m:val="top" /></m:groupChrPr><m:e>'
    + _text_run("a \u2013 b") + "</m:e></m:groupChr>",
    "<m:limLow><m:e><m:r><m:t>x</m:t></m:r></m:e><m:lim><m:r><m:t>y</m:t></m:r>"
    + _text_run("\u2013") + "</m:lim></m:limLow>",
]


def case_word_equation_text(work):
    """format: source gives an equation's text in a Word file what
    math-repair.lua gives its \\text{} in the page: each of the copy's
    equations, read back as a conversion reads it, is the page's."""
    os.makedirs(work)
    started(["pandoc", "-o", place(work, "et.docx")], check=True, text=True,
                   input="# Equation text\n\n" + "".join(
                       "Equation %d: $a$.\n\n" % n for n in range(len(WORD_EQUATION_TEXTS))))
    path = place(work, "et.docx")
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    texts = iter(WORD_EQUATION_TEXTS)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            if info.filename == "word/document.xml":
                data = re.sub(r"<m:oMath>.*?</m:oMath>",
                              lambda m: "<m:oMath>%s</m:oMath>" % next(texts),
                              data.decode("utf-8"), flags=re.S).encode("utf-8")
            z.writestr(info, data)
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  source:\n    format: source\n")
    result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                            cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    sys.path.insert(0, os.path.join(ROOT, "lib"))
    import docxrepair
    copy = place(work, "read-et.docx")
    docxrepair.repaired_copy(place(work, "source", "et.docx"), copy)
    back = started(["pandoc", "-f", "docx", "-t", "json", copy],
                          capture_output=True, text=True)
    copied = [n["c"][1] for n in walk_json(json.loads(back.stdout or "{}"))
              if n.get("t") == "Math"]
    with open(place(work, "et.filtered.json"), encoding="utf-8") as fh:
        paged = [n["c"][1] for n in walk_json(json.load(fh)) if n.get("t") == "Math"]

    def bare(tex):
        return "".join(tex.split())
    pairs = list(zip(paged, copied))
    return [
        ("each of the copy's equations reads back as the page's",
         lambda: len(paged) == len(copied) == len(WORD_EQUATION_TEXTS)
         and all(bare(a) == bare(b) for a, b in pairs)),
        ("runs side by side are one text: a difference's en dashes are minus signs, and a "
         "bond across two runs stays",
         lambda: "\\text{16 \u2212 2P \u2212 2}" in copied[0] and copied[1] == "\\text{H\u2013Cl}"),
        ("in parentheses the run that's the dash alone is the operator",
         lambda: bare(copied[2]) == "\\left(\\text{16}-\\text{2P}\\right)"),
        ("a range stays, and a charge is a minus sign",
         lambda: copied[3] == "\\text{1990\u20132000}" and copied[4] == "\\text{Cl}^{-}"),
        ("a mark set under something stays, a limit under lim gets its sign, and text set over "
         "x stays",
         lambda: copied[5] == "\\underset{\\text{\u2013}}{\\text{of}}"
         and copied[6] == "\\lim_{\\text{n \u2212 1}}"
         and copied[7] == "\\overset{\\text{\u2013}}{x}"),
        ("literal text is text, one with the literal run beside it: its middle dot stays, "
         "and its en dash is a minus sign",
         lambda: copied[8] == "a\\text{\u00b7 \u2212 }b"),
        ("a subscript's slashed O as text stays, as the page's does",
         lambda: copied[9] == "H_{\\text{\u00d8}}"),
        ("a fraction's runs side by side are one text across a spelling mark and an empty "
         "run, and an insertion's run is one with the run beside it",
         lambda: copied[10] == "\\frac{\\text{H\u2013Cl}}{\\text{H\u2013Cl}}"
         and copied[11] == "\\text{16 \u2212 2P \u2212 2}"),
        ("text Pandoc sets over a brace below it is a mark, and stays; text under a brace "
         "above it gets its sign",
         lambda: copied[12].startswith("\\overset{\\text{a \u2013 b}}")
         and copied[13] == "\\overbrace{\\text{a \u2212 b}}"),
        ("text after math in a limit isn't its mark: a dash alone there is the operator",
         lambda: "".join(copied[14].split()) == "\\underset{y-}{x}"),
        ("the run counts the characters",
         lambda: "given the characters they mean (10 change(s))" in result.stdout + result.stderr),
    ]


def case_word_text_math(work):
    """format: source writes math.from_text into a Word file: the runs of
    math typed as text replaced by Word's equation, what's around them kept
    as it was, and the same text in two paragraphs told apart."""
    os.makedirs(work)
    started(["pandoc", "-o", place(work, "tm.docx")], check=True, text=True,
                   input="# Math as text\n\n"
                         "We know *μ* = 34, and **so** *H*~0~: *μ* ≠ 34, with $x$ < 5 here.\n\n"
                         "The same: $y$ < 5 here.\n\n"
                         "The same: $z$ < 5 here.\n\n"
                         "A lone *a*, a [link](https://example.org), and 3 < 5 stay.\n\n"
                         "ONE-RUN\n\nTWO-RUN\n\n"
                         "No\u00a0break before *σ* = 2 here.\n")
    # Word keeps a run of plain text together, where Pandoc writes a run a
    # word: the equation begins and ends inside this one.
    path = place(work, "tm.docx")
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            if info.filename == "word/document.xml":
                data = re.sub(r"<w:r>(?:(?!</w:r>).)*ONE-RUN</w:t></w:r>",
                              '<w:r><w:rPr><w:color w:val="C00000" /></w:rPr>'
                              '<w:t xml:space="preserve">Level '
                              '\u03b1 = 0.05 here.</w:t></w:r>',
                              data.decode("utf-8"), flags=re.S).encode("utf-8")
                # Two equations in one run of text.
                data = re.sub(r"<w:r>(?:(?!</w:r>).)*TWO-RUN</w:t></w:r>",
                              '<w:r><w:rPr><w:color w:val="0000C0" /></w:rPr>'
                              '<w:t xml:space="preserve">Let \u03b1 = 0.05 and '
                              '\u03b2 = 0.2 here.</w:t></w:r>',
                              data.decode("utf-8"), flags=re.S).encode("utf-8")
            z.writestr(info, data)

    def build(setting):
        with open(place(work, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  source:\n    format: source\n" + setting)
        result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                                cwd=work, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
        back = started(["pandoc", "-f", "docx", "-t", "markdown", "--wrap=none",
                               place(work, "source", "tm.docx")],
                              capture_output=True, text=True)
        return result.stdout + result.stderr, back.stdout
    said, on = build("")
    with zipfile.ZipFile(place(work, "source", "tm.docx")) as z:
        copy = z.read("word/document.xml").decode("utf-8")
    colored = re.findall(r'<w:color w:val="C00000" /></w:rPr><w:t xml:space="preserve">([^<]*)</w:t>', copy)
    blue = re.findall(r'<w:color w:val="0000C0" /></w:rPr><w:t xml:space="preserve">([^<]*)</w:t>', copy)
    _, off = build("    math:\n      from_text: false\n")
    return [
        ("each expression is an equation in the copy, what's between them text",
         lambda: "We know $\\mu = 34$, and **so** $H_{0}:\\mu \\neq 34$, with $x < 5$ here." in on),
        ("paragraphs with the same text each get their own equation",
         lambda: "The same: $y < 5$ here." in on and "The same: $z < 5$ here." in on),
        ("a lone italic letter, a link, and numbers alone stay as they were",
         lambda: "A lone *a*, a [link](https://example.org), and 3 \\< 5 stay." in on),
        ("an equation inside one run of text splits it, its formatting on "
         "both sides", lambda: "Level $\\alpha = 0.05$ here." in on
         and colored == ["Level ", " here."]),
        ("two equations in one run of text split it three ways, its formatting "
         "on each piece", lambda: "Let $\\alpha = 0.05$ and $\\beta = 0.2$ here." in on
         and blue == ["Let ", " and ", " here."]),
        ("a paragraph with a no-break space is found, as the filter keeps one",
         lambda: "$\\sigma = 2$ here." in on),
        ("the run says how many it wrote, and none was left",
         lambda: "9 equation(s) made of math typed as text" in said
         and "not written into the Word file" not in said),
        ("with math.from_text off, the copy's text is as it was",
         lambda: "We know *μ* = 34" in off and "$x$ \\< 5" in off),
    ]


def case_word_text_minus(work):
    """format: source writes math.minus_in_text into a Word file: an en dash
    written for a minus sign made one in the run it's in, the run's
    formatting kept, a range left as written, as the page beside it has
    them, a picture's description too."""
    os.makedirs(place(work, "assets"))
    for name in ("chart", "rule"):
        solid_png(place(work, "assets", name + ".png"))
    started(["pandoc", "-o", "mn.docx"], cwd=work, check=True, text=True,
                   input="# Minus signs\n\n"
                         "A balance of \u2013$922.0, a slope of **\u20131.5**, and 1 \u2013 0.05 = 0.95 here.\n\n"
                         "The same: \u20132 here.\n\n"
                         "The same: \u20132 here.\n\n"
                         "We know *\u03bc* = 34 and a slope of \u20132.5 here.\n\n"
                         "A range 1990\u20132000 and pages 3\u20135 stay, and 10^\u20134^ m.\n\n"
                         "Chart: ![A graph near \u20132% of GDP](assets/chart.png) here, and "
                         "![Placeholder](assets/rule.png) there.\n\n"
                         "ONE-RUN\n")
    # The second picture's description is the image-alt sidecar's.
    with zipfile.ZipFile(place(work, "mn.docx")) as z:
        embeds = re.findall(r'r:embed="([^"]+)"', z.read("word/document.xml").decode("utf-8"))
    with open(place(work, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\nmn/media/%s.png,Falls to \u20135 by 2030 from 1990\u20132000 levels\n"
                 % embeds[1])
    # Word keeps a run of plain text together, where Pandoc writes a run a
    # word: two signs in this one.
    path = place(work, "mn.docx")
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in items:
            if info.filename == "word/document.xml":
                data = re.sub(r"<w:r>(?:(?!</w:r>).)*ONE-RUN</w:t></w:r>",
                              '<w:r><w:rPr><w:color w:val="C00000" /></w:rPr>'
                              '<w:t xml:space="preserve">Level \u20130.5 and 3 \u2013 1 = 2 '
                              'here.</w:t></w:r>',
                              data.decode("utf-8"), flags=re.S).encode("utf-8")
            z.writestr(info, data)

    def build(setting):
        with open(place(work, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n" + setting
                     + "  source:\n    format: source\n" + setting)
        result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                                cwd=work, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
        # Without smart, an en dash read back is one, not --.
        back = started(["pandoc", "-f", "docx", "-t", "markdown-smart", "--wrap=none",
                               place(work, "source", "mn.docx")],
                              capture_output=True, text=True)
        page = html_lib.unescape(read(work, "html", "mn.html")) \
            if exists(work, "html", "mn.html") else ""
        return result.stdout + result.stderr, back.stdout, page

    def descriptions():
        with zipfile.ZipFile(place(work, "source", "mn.docx")) as z:
            xml = z.read("word/document.xml").decode("utf-8")
        return xml, [html_lib.unescape(d) for d in
                     re.findall(r'<wp:docPr\b[^>]*?\sdescr="([^"]*)"', xml)]
    said, on, page = build("")
    copy, described = descriptions()
    colored = re.findall(r'<w:color w:val="C00000" /></w:rPr><w:t xml:space="preserve">([^<]*)</w:t>', copy)
    with open(place(work, "math-repaired.csv"), encoding="utf-8-sig", newline="") as fh:
        rows = [(r["Kind"], r["Page"], r["Before"]) for r in csv.DictReader(fh)]
    # A row of the report, copied, keeps its stretch on the page and in the copy.
    with open(place(work, "math-keep.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Kind", "Page", "Before"], ["minus", "mn", "\u20132.5"]])
    kept_said, kept, kept_page = build("")
    os.remove(place(work, "math-keep.csv"))
    _, off, off_page = build("    math:\n      minus_in_text: false\n")
    _, off_described = descriptions()
    return [
        ("a sign and a difference are minus signs in the copy, a bold run's too",
         lambda: "A balance of \u2212\\$922.0, a slope of **\u22121.5**, and 1 \u2212 0.05 = 0.95 here." in on),
        ("paragraphs with the same text each get their own",
         lambda: on.count("The same: \u22122 here.") == 2),
        ("a paragraph with an equation made of math typed as text gets its sign too",
         lambda: "We know $\\mu = 34$ and a slope of \u22122.5 here." in on),
        ("a range stays as it was, and an exponent's run gets its sign",
         lambda: "A range 1990\u20132000 and pages 3\u20135 stay, and 10^\u22124^ m." in on),
        ("two in one run of text are made in it, its formatting kept",
         lambda: colored == ["Level \u22120.5 and 3 \u2212 1 = 2 here."]),
        ("the run says how many it wrote, and none was left",
         lambda: "11 en dash(es) in text made a minus sign" in said
         and "not written into the Word file" not in said),
        ("the page has them, and math-repaired.csv a row of kind minus for each stretch, one "
         "for a stretch two paragraphs share",
         lambda: "A balance of \u2212$922.0" in page and "1990\u20132000" in page
         and ("minus", "mn", "1 \u2013 0.05 = 0.95") in rows
         and len([r for r in rows if r[0] == "minus"]) == 10),
        ("a picture's description gets its signs in the copy, its own and the image-alt "
         "sidecar's, a range in it left, as the page's has them",
         lambda: described == ["A graph near \u22122% of GDP",
                               "Falls to \u22125 by 2030 from 1990\u20132000 levels"]
         and 'alt="A graph near \u22122% of GDP"' in page
         and 'alt="Falls to \u22125 by 2030 from 1990\u20132000 levels"' in page),
        ("a row of math-keep.csv keeps its en dash on the page and in the copy, and only that",
         lambda: "slope of \u20132.5 here" in kept and "slope of \u20132.5 here" in kept_page
         and "The same: \u22122 here." in kept and "kept nothing" not in kept_said),
        ("with math.minus_in_text off, the page's and the copy's text are as they were",
         lambda: "A balance of \u2013\\$922.0" in off and "\u2212" not in off
         and "\u2013$922.0" in off_page and "\u2212" not in off_page.split("<body")[-1]
         and off_described == ["A graph near \u20132% of GDP",
                               "Falls to \u20135 by 2030 from 1990\u20132000 levels"]),
    ]


def case_source_target(work):
    """format: source: the book's own Word files, remediated into the
    target's folder, with only what a person decided in the sidecars, never
    a guess; the author's files untouched."""
    import zipfile, hashlib
    os.makedirs(place(work, "assets"), exist_ok=True)
    solid_png(place(work, "assets", "a.png"))
    for n in (1, 2):
        with open(place(work, f"ch{n}.md"), "w", encoding="utf-8") as fh:
            fh.write(f"---\ntitle: Chapter {n}\nlang: en\n---\n\n# Chapter {n}\n\n"
                     f"| Name | Score |\n|------|------:|\n| Ana | 9{n} |\n| Ben | 8{n} |\n| Cy | 7{n} |\n\n"
                     + ("Table 2.1\n\n" if n == 2 else "See <https://doi.org/10.1000/xyz123>.\n\n"
                        # A caption that is its label alone, which Pandoc writes as a
                        # Table Caption paragraph before the table and reads back as
                        # the table's caption.
                        "| Term | Count |\n|------|------:|\n| Fall | 12 |\n\nTable: Table 1.4\n\n")
                     + "![](assets/a.png)\n\nText.\n")
        started(["pandoc", f"ch{n}.md", "-o", f"ch{n}.docx"], cwd=work, check=True)
        os.remove(place(work, f"ch{n}.md"))
    shutil.rmtree(place(work, "assets"))
    # Chapter 2 declares no language, for the copy to be given the book's.
    with zipfile.ZipFile(place(work, "ch2.docx")) as z:
        parts = {i: z.read(i.filename) for i in z.infolist()}
    with zipfile.ZipFile(place(work, "ch2.docx"), "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in parts.items():
            if info.filename == "word/styles.xml":
                data = re.sub(rb"<w:lang\b[^>]*/>", b"", data)
            z.writestr(info, data)
    with open(place(work, "notes.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: Notes\nlang: en\n---\n\n# Notes\n\nA Markdown chapter.\n")
    os.makedirs(place(work, "img"), exist_ok=True)
    solid_png(place(work, "img", "bar.png"), rgb=(0, 128, 128))  # teal
    with open(place(work, "page.html"), "w", encoding="utf-8") as fh:
        fh.write("<!DOCTYPE html>\n<html>\n<head><meta charset=\"utf-8\"><title>Scores</title></head>\n"
                 "<body>\n<h1>Scores</h1>\n<!-- the author's comment -->\n<table>\n"
                 "  <tr><td>Name</td><td>Score</td></tr>\n  <tr><td>Ana</td><td>90</td></tr>\n"
                 "  <tr><td>Ben</td><td>85</td></tr>\n  <tr><td>Cy</td><td>70</td></tr>\n</table>\n"
                 "<p><img src=\"img/bar.png\"></p>\n<table>\n  <tr><td>Term</td><td>Count</td></tr>\n"
                 "  <tr><td>Fall</td><td>12</td></tr>\n</table>\n<p>Table 1.2</p>\n<p>More text.</p>\n"
                 "<table>\n  <caption>Table 1.3</caption>\n  <tr><td>Section</td><td>Grade</td></tr>\n"
                 "  <tr><td>A</td><td>88</td></tr>\n</table>\n<p>See <a href=\"https://doi.org/10.1000/xyz123\">"
                 "https://doi.org/10.1000/xyz123</a>.</p>\n</body>\n</html>\n")
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  language: en\n")
    digest = lambda n: hashlib.sha256(open(place(work, n), "rb").read()).hexdigest()
    before = {n: digest(n) for n in ("ch1.docx", "ch2.docx", "page.html")}

    def conf(extra=""):
        with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n  html:\n    format: html\n  fixed:\n    format: source\n" + extra)

    def run():
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                              cwd=work, capture_output=True, text=True)

    def differ(n, properties=False):
        """The parts the copy changed, its own properties apart, which
        project.strip_metadata takes its editors out of; with properties,
        those."""
        with zipfile.ZipFile(place(work, n)) as a, \
                zipfile.ZipFile(place(work, "fixed", n)) as b:
            return [p for p in a.namelist() if p.startswith("docProps/") == properties
                    and a.read(p) != b.read(p)]

    def dated(n):
        with zipfile.ZipFile(place(work, "fixed", n)) as b:
            return b"dcterms:modified" in b.read("docProps/core.xml")

    conf()
    first = run()
    first_page = read(work, "fixed", "page.html") if exists(work, "fixed", "page.html") else ""
    first_missing = read(work, "table-captions-missing.csv") if exists(
        work, "table-captions-missing.csv") else ""
    first_differ = {n: differ(n) for n in ("ch1.docx", "ch2.docx")} \
        if os.path.exists(place(work, "fixed", "ch1.docx")) else None
    first_properties = {n: (differ(n, True), dated(n)) for n in ("ch1.docx", "ch2.docx")} \
        if os.path.exists(place(work, "fixed", "ch1.docx")) else None
    shutil.copy(place(work, "table-headers-new.csv"), place(work, "table-headers.csv"))
    with open(place(work, "table-headers.csv"), encoding="utf-8") as fh:
        rows = fh.read().splitlines()
    with open(place(work, "table-headers.csv"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(r for r in rows if "ch2.docx" not in r) + "\n")
    with zipfile.ZipFile(place(work, "ch1.docx")) as z:
        rid = re.search(r'r:embed="([^"]+)"', z.read("word/document.xml").decode()).group(1)
    with open(place(work, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write(f"Image,Alt\nch1/media/{rid}.png,A navy rectangle\nimg/bar.png,A bar chart of the scores\n")
    with open(place(work, "table-captions.csv"), "w", encoding="utf-8") as fh:
        fh.write("Label,Description\npage#table-1,Scores by student\nTable 1.2,Enrollment by term\n"
                 "ch1#table-1,Scores in chapter one\nTable 2.1,Scores in chapter two\n"
                 "Table 1.3,Grades by section\nTable 1.4,Terms by season\n")
    with open(place(work, "bare-links.csv"), "w", encoding="utf-8") as fh:
        fh.write("URL,Replacement,Title\nhttps://doi.org/10.1000/xyz123,https://doi.org/10/abcd,The source study\n")
    second = run()
    page = read(work, "fixed", "page.html") if exists(work, "fixed", "page.html") else ""
    page_html = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    ch1_html = read(work, "html", "ch1.html") if exists(work, "html", "ch1.html") else ""

    def xml(n):
        with zipfile.ZipFile(place(work, "fixed", n)) as z:
            return z.read("word/document.xml").decode()
    one, two = xml("ch1.docx"), xml("ch2.docx")
    kept_compat = "word/settings.xml" not in differ("ch1.docx")
    with zipfile.ZipFile(place(work, "fixed", "ch1.docx")) as z:
        one_rels = z.read("word/_rels/document.xml.rels").decode()
    with zipfile.ZipFile(place(work, "fixed", "ch2.docx")) as z:
        two_styles = z.read("word/styles.xml").decode()
    one_read = started(["pandoc", place(work, "fixed", "ch1.docx"), "-t", "html"],
                              capture_output=True, text=True).stdout
    conf('    compatibility_mode: "15"\n')
    third = run()
    set_compat = "word/settings.xml" in differ("ch1.docx") and 'w:name="compatibilityMode"' in \
        zipfile.ZipFile(place(work, "fixed", "ch1.docx")).read("word/settings.xml").decode()
    conf("  again:\n    format: source\n")
    fourth = run()
    return [
        ("a first run, with no sidecar, changes only a missing language, and says what's left to a guess",
         lambda: first_differ == {"ch1.docx": [], "ch2.docx": ["word/styles.xml"]}
         and "left as they are, with only the census's guess" in first.stderr),
        ("and the copy's own properties lose their dates, as every output's do "
         "(project.strip_metadata)",
         lambda: first_properties and all("docProps/core.xml" in parts and not still
                                          for parts, still in first_properties.values())
         or fail(repr(first_properties))),
        ("once a table's row is adopted, its headers are written; a table with none is left alone",
         lambda: re.search(r'w:name="(?:Column|Row)?Title_\d+"', one)
         and not re.search(r'w:name="(?:Column|Row)?Title_\d+"', two)
         and "1 table(s) left as they are" in second.stderr),
        ("an image described in the sidecar gets its alt text",
         lambda: 'descr="A navy rectangle"' in one),
        ("the author's files never change, and the copy's compatibility mode is theirs",
         lambda: {n: digest(n) for n in before} == before and kept_compat),
        ("compatibility_mode: 15 sets it",
         lambda: set_compat),
        ("an HTML page's copy: on a first run only lang, from the book's language, the rest as written",
         lambda: '<html lang="en">' in first_page and "<td>Name</td>" in first_page
         and first_page.replace(' lang="en"', "") == read(work, "page.html")),
        ("once decided, its header cells, alt text, and the link's replacement and title are written",
         lambda: '<th scope="col">Name</th>' in page and '<th scope="row">Ana</th><td>90</td>' in page
         and 'alt="A bar chart of the scores"' in page
         and '<a href="https://doi.org/10/abcd" title="The source study">https://doi.org/10/abcd</a>' in page
         and "<!-- the author's comment -->" in page),
        ("two source targets that would write the same copies are warned about, and one alone isn't",
         lambda: "WARNING: fixed and again both have format source" in fourth.stderr
         and "both have format source" not in third.stderr),
        ("a table with no label gets its sidecar description as its caption, in the copy",
         lambda: "<table><caption>Scores by student</caption>" in page),
        ("a description joined to a label paragraph is joined to it where it stands",
         lambda: "<p>Table 1.2 Enrollment by term</p>" in page and "not written" not in second.stderr),
        ("a table whose own caption is its label alone is reported for a description, then given "
         "it, on the page and in the copy's caption",
         lambda: re.search(r"^Table 1\.3,,page,", first_missing, re.M)
         and re.search(r"<caption>\s*Table 1\.3 Grades by section\s*</caption>", page_html)
         and "<caption>Table 1.3 Grades by section</caption>" in page),
        ("a Word table with no label gets a Caption paragraph, which Pandoc reads as its caption",
         lambda: re.search(r'<w:pStyle w:val="Caption"/><w:keepNext/></w:pPr><w:r><w:t xml:space="preserve">'
                           r'Scores in chapter one</w:t></w:r></w:p><w:tbl>', one)
         and re.search(r"<caption>\s*<p>Scores in chapter one</p>\s*</caption>", one_read)),
        ("a Word label paragraph gets its description joined",
         lambda: re.search(r"Table 2\.1</w:t></w:r>(?:(?!</w:p>).)*Scores in chapter two", two, re.S)),
        ("a Word table whose caption paragraph is its label alone gets its description, on the "
         "page and joined to the paragraph in the copy, which Pandoc reads back as the caption",
         lambda: re.search(r"<caption>\s*Table 1\.4 Terms by season\s*</caption>", ch1_html)
         and re.search(r"Table 1\.4</w:t></w:r>(?:(?!</w:p>).)*Terms by season</w:t></w:r></w:p>\s*<w:tbl>",
                       one, re.S)
         and re.search(r"<caption>\s*<p>Table 1\.4 Terms by season</p>\s*</caption>", one_read)),
        ("a Word link gets its replacement address and text, and its title",
         lambda: 'Target="https://doi.org/10/abcd"' in one_rels
         and "https://doi.org/10.1000/xyz123" not in one and "https://doi.org/10/abcd" in one
         and 'w:tooltip="The source study"' in one),
        ("a Word file declaring no language gets the book's",
         lambda: re.search(r'<w:docDefaults>(?:(?!</w:docDefaults>).)*<w:lang w:val="en"/>', two_styles, re.S)),
        ("a Markdown source is remediated too, into the same folder",
         lambda: "and 1 Markdown file(s) remediated" in third.stderr
         and exists(work, "fixed", "notes.md")),
    ]


def case_word_repairs(work):
    """word.tracked_deletions and word.headings: decided once, applied to
    the copy the conversion reads and to a source target's copy."""
    import zipfile
    os.makedirs(work, exist_ok=True)
    with open(place(work, "ch.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: Repairs\nlang: en\n---\n\n::: {custom-style=\"Title\"}\nModule One\n:::\n\n"
                 "# Section A\n\nKeep this.\n\nCut the extra words.\n")
    started(["pandoc", "ch.md", "-o", "ch.docx"], cwd=work, check=True)
    os.remove(place(work, "ch.md"))
    path = place(work, "ch.docx")
    with zipfile.ZipFile(path) as z:
        parts = {i: z.read(i.filename) for i in z.infolist()}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in parts.items():
            if info.filename == "word/document.xml":
                data = data.replace(b"Cut the extra words.</w:t></w:r>",
                                    b'Cut the extra words.</w:t></w:r><w:del w:id="901" w:author="A" '
                                    b'w:date="2026-01-01T00:00:00Z"><w:r><w:delText xml:space="preserve">'
                                    b' Very much so.</w:delText></w:r></w:del>', 1)
            z.writestr(info, data)

    def run(config):
        with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write(config)
        result = started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                                cwd=work, capture_output=True, text=True)
        pages = "".join(read(work, "html", f) for f in sorted(os.listdir(place(work, "html")))
                        if f.endswith(".html")) if exists(work, "html") else ""
        return result, pages

    plain, plain_html = run("targets:\n  html:\n    format: html\n")
    fixed, fixed_html = run("defaults:\n  word:\n    tracked_deletions: strike\n"
                            "    headings: Title=Heading1,Heading1=Heading2\n"
                            "targets:\n  html:\n    format: html\n  mine:\n    format: source\n")
    copy = ""
    if exists(work, "mine", "ch.docx"):
        with zipfile.ZipFile(place(work, "mine", "ch.docx")) as z:
            copy = z.read("word/document.xml").decode("utf-8")
    missing, _ = run("defaults:\n  word:\n    headings: Title=Heading10\ntargets:\n  html:\n    format: html\n")
    return [
        ("by default, tracked deletions are dropped, and the run names the file",
         lambda: "Very much so" not in plain_html
         and re.search(r"WARNING: 1 Word file\(s\) have text deleted with tracked changes.*ch\.docx",
                       plain.stderr)),
        ("tracked_deletions: strike keeps the deleted text, struck through, and warns no more",
         lambda: re.search(r"<del>\s*Very much so\.?\s*</del>", fixed_html)
         and "deleted with tracked changes" not in fixed.stderr),
        ("headings: a map makes the Title paragraph a heading, one level above the old Heading 1",
         lambda: re.search(r"<h(\d)[^>]*>Module One", fixed_html)
         and re.search(r"<h(\d)[^>]*>Section A", fixed_html)
         and int(re.search(r"<h(\d)[^>]*>Module One", fixed_html).group(1))
         < int(re.search(r"<h(\d)[^>]*>Section A", fixed_html).group(1))),
        ("a source target's copy gets the same repairs: the styles mapped, the deletion struck",
         lambda: re.search(r'<w:pStyle w:val="Heading1"\s*/>(?:(?!</w:p>).)*Module One', copy, re.S)
         and re.search(r'<w:pStyle w:val="Heading2"\s*/>(?:(?!</w:p>).)*Section A', copy, re.S)
         and "<w:del " not in copy and re.search(r"<w:strike/>(?:(?!</w:r>).)*Very much so", copy, re.S)),
        ("a map to a style the file doesn't define leaves it as it is, and names it",
         lambda: "WARNING: ch.docx: word.headings not applied" in missing.stderr
         and "Heading10" in missing.stderr),
    ]


def case_markdown_source(work):
    """format: source for a Markdown file: the sidecars' decisions written
    where each element is, confirmed against Pandoc's reading, the rest of
    the file exactly as written."""
    import zipfile
    os.makedirs(place(work, "img"), exist_ok=True)
    for name in ("my chart", "rule", "code"):
        solid_png(place(work, "img", name + ".png"))
    original = (
        "---\ntitle: Chapter\n---\n\nSetext Heading\n==============\n\nSome _emphasis_ kept as written.\n\n"
        "![](img/my chart.png)\n\n![Rule](img/rule.png){ width=50% }\n\n"
        "![A code image](img/code.png)\n\n```\n![A code image](img/code.png)\n```\n\n"
        "See <https://doi.org/10.1000/xyz123>.\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n\n"
        "::: matrix\n|   | X | Y |\n|---|---|---|\n| P | 1 | 2 |\n:::\n\n"
        "| C | D |\n|---|---|\n| 3 | 4 |\n\nTable 1.2\n\n"
        "| E | F |\n|---|---|\n| 5 | 6 |\n\nTable: Table 1.3\n\n"
        "| G | H |\n|---|---|\n| 7 | 8 |\n\ntable: Table 1.4\n\n"
        "| I | J |\n|---|---|\n| 9 | 0 |\n\nTable: Table 1.5 {#tbl:five}\n\nThe end.\n")
    with open(place(work, "ch.md"), "w", encoding="utf-8") as fh:
        fh.write(original)

    def run():
        with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n  html:\n    format: html\n  mine:\n    format: source\n")
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                              cwd=work, capture_output=True, text=True)

    first = run()
    first_copy = read(work, "mine", "ch.md") if exists(work, "mine", "ch.md") else None
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  language: en\n")
    with open(place(work, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write('Image,Alt\n"img/my chart.png",A chart of the data\nimg/rule.png,[decorative]\n'
                 "img/code.png,A described code image\n")
    with open(place(work, "bare-links.csv"), "w", encoding="utf-8") as fh:
        fh.write("URL,Replacement,Title\nhttps://doi.org/10.1000/xyz123,https://doi.org/10/abcd,The study\n")
    with open(place(work, "table-captions.csv"), "w", encoding="utf-8") as fh:
        fh.write("Label,Description\nch#table-1,First table\nch#table-2,Second table\n"
                 "Table 1.2,Third table\nTable 1.3,Fourth table\nTable 1.4,Fifth table\n"
                 "Table 1.5,Sixth table\n")
    second = run()
    copy = read(work, "mine", "ch.md") if exists(work, "mine", "ch.md") else ""
    copy_html = started(["pandoc", "-f", "markdown", "-t", "html"], input=copy,
                               capture_output=True, text=True).stdout
    return [
        ("with nothing decided and no language declared, the copy is the file, byte for byte",
         lambda: first.returncode in (0, 1) and first_copy == original),
        ("an image's alt text is written where it is, a path with spaces included",
         lambda: "![A chart of the data](img/my chart.png)" in copy),
        ("a decorative image loses its alt and gains .decorative in its own attributes",
         lambda: "![](img/rule.png){ width=50% .decorative }" in copy),
        ("an image whose syntax also appears inside code is left as it is, and counted",
         lambda: copy.count("![A code image](img/code.png)") == 2
         and "left as they are" in second.stderr),
        ("a bare link becomes its replacement, with its title",
         lambda: '[https://doi.org/10/abcd](https://doi.org/10/abcd "The study")' in copy),
        ("a table with no caption gets a Table: line, inside its div when it's in one",
         lambda: "| 1 | 2 |\n\nTable: First table\n" in copy
         and "| P | 1 | 2 |\n\nTable: Second table\n:::" in copy),
        ("a label paragraph gets its description joined, where it stands",
         lambda: "\nTable 1.2 Third table\n" in copy),
        ("a caption that's the table's label alone gets its description joined",
         lambda: "\nTable: Table 1.3 Fourth table\n" in copy),
        ("so does one written table:, and one with attributes, before them, which Pandoc "
         "reads back as the caption and the table's id",
         lambda: "\ntable: Table 1.4 Fifth table\n" in copy
         and "\nTable: Table 1.5 Sixth table {#tbl:five}\n" in copy
         and re.search(r'<table id="tbl:five">\s*<caption>(?:<p>)?Table 1\.5 Sixth table', copy_html)
         and "not written" not in second.stderr),
        ("the declared language goes in the front matter, and the rest is as written",
         lambda: copy.startswith("---\ntitle: Chapter\nlang: en\n---")
         and "Setext Heading\n==============\n\nSome _emphasis_ kept as written." in copy),
        ("read back, the copy's changes are only the decisions",
         lambda: started(["pandoc", "-f", "markdown", "-t", "plain"], input=copy,
                                capture_output=True, text=True).stdout.count("First table") == 1),
    ]


def case_markdown_table_captions(work):
    """format: source for a Markdown file: a table's description at its own
    table, found among the tables the filter numbers as it numbers them, a
    table in a table's cell after its table, and leaving out a note's; inside
    a list item, a definition, a block
    quote, or a div in one, as far in as the table, where Pandoc reads it
    as the table's caption; and none for a table written in HTML or a
    table after it, which the pages read the HTML into as many tables as
    its header rows split it into, or none, so a table's place among the
    filter's isn't its place in the file. Before, a description went to
    the table before its own after a note's table, and to the table after
    it after an HTML one, and in a list item or a quote it was a paragraph
    after it (2026-11-01). A label in bold or italics, a paragraph's or a
    caption line's, is joined by its description, as a plain one is: it
    had been taken for another label than the filter's and left out."""
    os.makedirs(work, exist_ok=True)
    with open(place(work, "ch.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: Chapter\n---\n\n"
                 "| T1 | a |\n|----|---|\n| 1  | 2 |\n\n"
                 "+-------------------+-------+\n| Outer G           | Side  |\n"
                 "+===================+=======+\n| | N1 | n |        | x     |\n"
                 "| |----|---|        |       |\n| | 1  | 2 |        |       |\n"
                 "+-------------------+-------+\n\n"
                 "A note.[^n]\n\n[^n]: The note's table:\n\n"
                 "    | T2 | b |\n    |----|---|\n    | 3  | 4 |\n\n"
                 "- An item:\n\n  | T3 | c |\n  |----|---|\n  | 5  | 6 |\n\n"
                 "Term\n:   | T4 | d |\n    |----|---|\n    | 7  | 8 |\n\n"
                 "> | T5 | e |\n> |----|---|\n> | 9  | 0 |\n\n"
                 "- Another item:\n\n  ::: box\n  | T6 | f |\n  |----|---|\n  | 1  | 1 |\n"
                 "  :::\n\n"
                 "> | TL | l |\n> |----|---|\n| 1  | 2 |\n\n"
                 "  TR        Left\n  -------   ------\n       12   x\n      123   y\n\n"
                 "::: box\n| TD | d |\n|----|---|\n| 1  | 2 |\n\nA paragraph after it.\n:::\n\n"
                 "<table>\n<tr><th>H</th><th>g</th></tr>\n<tr><td>2</td><td>2</td></tr>\n"
                 "</table>\n\n"
                 "| T7 | h |\n|----|---|\n| 3  | 3 |\n\nThe end.\n")
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  mine:\n    format: source\n")
    with open(place(work, "table-captions.csv"), "w", encoding="utf-8") as fh:
        fh.write("Label,Description\n" + "".join(
            "ch#table-%d,For %s\n" % (n, name)
            for n, name in enumerate(("T1", "G", "N1", "T3", "T4", "T5", "T6", "TL", "TR", "TD",
                                      "H", "T7"), 1)))
    with open(place(work, "fig.md"), "w", encoding="utf-8") as fh:
        fh.write("| F1 | a |\n|----|---|\n| 1  | 2 |\n\n```{=html5}\n<figure id=\"f1\">\n"
                 "<table><tr><th>FH</th><th>g</th></tr><tr><td>2</td><td>2</td></tr></table>\n"
                 "<figcaption>A figure</figcaption>\n</figure>\n```\n\n"
                 "| F3 | c |\n|----|---|\n| 5  | 6 |\n")
    with open(place(work, "bold.md"), "w", encoding="utf-8") as fh:
        fh.write("**Table 1.1**\n\n| B1 | a |\n|----|---|\n| 1  | 2 |\n\n"
                 "| B2 | b |\n|----|---|\n| 3  | 4 |\n\nTable: **Table 2.1**\n\n"
                 "| B3 | c |\n|----|---|\n| 5  | 6 |\n\n*Table 3.1*\n\nThe end.\n")
    with open(place(work, "table-captions.csv"), "a", encoding="utf-8") as fh:
        fh.write("fig#table-1,For F1\nfig#table-2,For FH\nfig#table-3,For F3\n"
                 "Table 1.1,For bold\nTable 2.1,For caption\nTable 3.1,For italics\n")
    done = started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                          cwd=work, capture_output=True, text=True)
    copy = read(work, "mine", "ch.md") if exists(work, "mine", "ch.md") else ""
    fig = read(work, "mine", "fig.md") if exists(work, "mine", "fig.md") else ""
    bold = read(work, "mine", "bold.md") if exists(work, "mine", "bold.md") else ""
    bold_back = started(["pandoc", "-f", "markdown", "-t", "plain"], input=bold,
                        capture_output=True, text=True).stdout
    page = read(work, "html", "ch.html") if exists(work, "html", "ch.html") else ""
    back = started(["pandoc", "-f", "markdown", "-t", "html"], input=copy,
                          capture_output=True, text=True).stdout

    def captions(html):
        return [c.strip() for c in re.findall(r"<caption>(?:<p>)?([^<]*)", html)]

    mine = ["For T1", "For T3", "For T4", "For T5", "For T6", "For TL", "For TR"]
    return [
        ("the pages give each table the filter numbers its description, a table in a "
         "table's cell after its table",
         lambda: done.returncode in (0, 1)
         and captions(page) == ["For T1", "For G", "For N1", "For T3", "For T4", "For T5",
                                "For T6", "For TL", "For TR", "For TD", "For H", "For T7"]),
        ("the copy, each table before the HTML one its own, after a table in a table's cell "
         "and a note's, read back as its caption in a list item, a definition, a block "
         "quote, a div in a list item, a quote whose table's last line is lazy, and a simple "
         "table whose last row opens deep in",
         lambda: [c for c in captions(back) if c in mine] == mine
         and "For N1" not in back and "For H" not in back
         and "<p>Table:" not in back and "  | 5  | 6 |\n\n  Table: For T3\n" in copy
         and "> | 9  | 0 |\n>\n> Table: For T5\n" in copy
         and "| 1  | 2 |\n>\n> Table: For TL\n" in copy
         and "      123   y\n\n  Table: For TR\n" in copy),
        ("a line that doesn't read back as its table's caption taken out and counted: a "
         "table in a div with a paragraph after it, the line after the paragraph",
         lambda: "For TD" not in copy and "<p>Table:" not in back
         and "3 table description(s) not written: the table, its caption, or the label "
             "paragraph beside it isn't what the filter saw" in done.stderr),
        ("and none for the HTML table or the table after it, nor for a table in a raw HTML "
         "block that opens with a <figure>, or the table after that, and the run says why",
         lambda: "For H" not in copy and "For T7" not in copy
         and "Table: For F1" in fig and "For FH" not in fig and "For F3" not in fig
         and "4 table description(s) not written into a Markdown file: the table is "
             "written there in HTML, or comes after one" in done.stderr),
        ("a label in bold or italics joined by its description, a paragraph's and a "
         "caption line's",
         lambda: "**Table 1.1** For bold\n" in bold
         and "Table: **Table 2.1** For caption\n" in bold
         and "*Table 3.1* For italics\n" in bold
         and all(w in bold_back for w in ("Table 1.1 For bold", "Table 2.1 For caption",
                                          "Table 3.1 For italics"))
         or fail(bold)),
    ]


def adoc_root_reads_back(work):
    """adoc/ch.adoc read back as a source gives the cube root as written:
    the index in brackets, which Pandoc's reader alone loses."""
    back = beside(work, "adoc-back")
    shutil.copytree(place(work, "adoc"), back)
    with open(place(back, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                   cwd=back, capture_output=True, text=True)
    page = place(back, "html", "ch.html")
    return os.path.exists(page) and "<mroot>" in open(page, encoding="utf-8").read()


def case_fidelity_writers(work):
    """fidelity.csv for markdown and asciidoc targets: what the writing
    changes, as each run also says on the terminal."""
    os.makedirs(work, exist_ok=True)
    with open(place(work, "ch.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: Chapter\nlang: en\n---\n\n# Chapter\n\n(@) An example.\n(@) Another.\n\n"
                 "A cube root, $\\sqrt[3]{x}$.\n")
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  md:\n    format: markdown\n  adoc:\n    format: asciidoc\n")
    run = started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"],
                         cwd=work, capture_output=True, text=True)
    report = read(work, "fidelity.csv") if exists(work, "fidelity.csv") else ""
    return [
        ("a Markdown target reports an example list, which comes back a numbered list",
         lambda: "md,ch,example-list,An example." in report),
        ("an AsciiDoc target's root with an index isn't a loss: read back, it's there",
         lambda: "root-index" not in report and adoc_root_reads_back(work)),
        ("and the Markdown target says so on the terminal",
         lambda: "md: 1 thing(s) its files can't carry" in run.stderr),
    ]


def case_cut_characters(work):
    """What a report quotes of a page, cut short, is cut between two
    characters, not inside one: a minus sign is three bytes, and the
    first of them alone isn't UTF-8, which stopped the run reading the
    report's rows back."""
    os.makedirs(work, exist_ok=True)
    cell = "a" * 56 + "−" + "b" * 10
    note = "c" * 59 + "−" + "d"
    example = "e" * 59 + "−" + "f"
    with open(place(work, "cut.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: Cut\nlang: en\n---\n\n# Cut\n\n"
                 f"| {cell} | Count |\n|---|---|\n| Yes | 12 |\n\n"
                 f"A claim.[^1]\n\n[^1]: {note}\n\n    A second paragraph.\n\n"
                 f"(@) {example}\n(@) Another.\n")
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  md:\n    format: markdown\n"
                 "  adoc:\n    format: asciidoc\n")
    run = run_in(work, "  contents:\n    - cut\n")
    missing = read(work, "table-captions-missing.csv") if exists(
        work, "table-captions-missing.csv") else ""
    report = read(work, "fidelity.csv") if exists(work, "fidelity.csv") else ""
    return [
        ("a table's excerpt in the captions report is cut between characters, "
         "and the run reads it back",
         lambda: run.returncode == 0
         and "a" * 56 + "−..." in missing),
        ("and so is what fidelity.csv quotes of a footnote or an example",
         lambda: run.returncode == 0
         and "adoc,cut,footnote-paragraphs," + "c" * 59 + "−" in report
         and "md,cut,example-list," + "e" * 59 + "−" in report),
    ]

def case_fidelity_epub(work):
    """fidelity.csv for an EPUB target, and a frame in Word: what the
    target filter turns into a link or text as it writes, but not in a
    passage for another target, which it leaves out."""
    os.makedirs(work, exist_ok=True)
    with open(place(work, "handout.pdf"), "wb") as fh:
        fh.write(b"%PDF-1.4\n%%EOF\n")
    for name in ("syllabus.pdf", "reading.pdf"):
        with open(place(work, name), "wb") as fh:
            fh.write(b"%PDF-1.4\n%%EOF\n")
    with open(place(work, "web.md"), "w", encoding="utf-8") as fh:
        fh.write("# For the web\n\n::: {targets=\"web\"}\n"
                 "![A remote square](https://example.org/square.png)\n\n"
                 "The [syllabus](syllabus.pdf).\n:::\n\nWords for every edition, and "
                 "[![a remote circle](https://example.org/circle.png) and the "
                 "[reading list](reading.pdf)]{targets=\"web\"} in a line.\n")
    # Two pages, so the book's title is the project's, not the one page's.
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.fidelity\n  title: Fidelity\n")
    with open(place(work, "page.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Page</title></head><body><h1>Page</h1>'
                 '<iframe src="https://www.youtube.com/embed/abc123" title="A lecture"></iframe>'
                 '<p><img src="https://example.org/chart.png" alt="A remote chart"></p>'
                 '<p>The <a href="handout.pdf">handout</a>.</p></body></html>')
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  epub:\n    format: epub3\n  word:\n    format: docx\n")
    run = started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                   "--allow-remote-pictures"],
                         cwd=work, capture_output=True, text=True)
    report = read(work, "fidelity.csv") if exists(work, "fidelity.csv") else ""
    return [
        ("an EPUB reports a frame, a remote image, and a link to a local file, each by name",
         lambda: "epub,(book),frame,A lecture" in report
         and "epub,(book),remote-image,https://example.org/chart.png" in report
         and "epub,(book),file-link,handout.pdf" in report),
        ("but not those in a passage for another target, a div or a span, which it leaves "
         "out",
         lambda: "epub,(book),frame" in report and "square.png" not in report
         and "syllabus.pdf" not in report and "circle.png" not in report
         and "reading.pdf" not in report),
        ("and a Word target reports the frame it writes as a link",
         lambda: "word,page,frame,A lecture" in report),
    ]


def contrast(first, second):
    """WCAG 2's contrast ratio of two #rrggbb colors."""
    def luminance(color):
        channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


# Office's description of a picture, in an older version's words, over
# images.alt_max_chars's 120 characters.
LONG_GENERATED = ("A picture containing text, outdoor, grass, sky, tree, building, person, "
                  "standing, road, street, sign, car, white Description automatically generated")


def case_alt_text(work):
    """A book's alt text judged by the rules a deck's pictures are judged
    by (lib/alttext.py), images.alt_placeholders among them, each that
    needs a person in image-alt-missing.csv with why; one a sidecar row
    says was reviewed, and one that says something, not."""
    os.makedirs(place(work, "img"))
    alts = {"a": "image", "b": "IMG_2041", "c": "A dog on a lawn Description automatically "
            "generated", "d": LONG_GENERATED, "e": "chart.png", "f": "Slide figure",
            "g": "A bar chart of sales by region, highest in the west", "h": "Picture 3",
            "plot": "Plot"}
    for name in alts:
        solid_png(place(work, "img", name + ".png"))
    with open(place(work, "page.md"), "w", encoding="utf-8") as fh:
        fh.write("# Pictures\n\n" + "".join("![%s](img/%s.png)\n\n" % (alt, name)
                                             for name, alt in alts.items()))
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: Alt\n  identifier: org.example.alt\n  language: en-US\n")
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("defaults:\n  images:\n    alt_placeholders: [\"slide figure\"]\n"
                 "targets:\n  html:\n    format: html\n")
    with open(place(work, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\nimg/h.png,\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"], cwd=work,
                   capture_output=True, text=True, stdin=subprocess.DEVNULL)
    rows = []
    if exists(work, "image-alt-missing.csv"):
        with open(place(work, "image-alt-missing.csv"), encoding="utf-8-sig", newline="") as fh:
            rows = [(r["Image"], r["Reason"], r["CurrentAlt"]) for r in csv.DictReader(fh)]
    return [
        ("alt text that says nothing, a camera's name for a file, Office's descriptions, a file "
         "name, the picture's own file name without its extension, and the project's own "
         "placeholder are each reported with why, the long one's reasons together",
         lambda: rows == [
             ("img/a.png", "says nothing", "image"),
             ("img/b.png", "says nothing (a camera's or tool's name for a file)", "IMG_2041"),
             ("img/c.png", "generated by Office", alts["c"]),
             ("img/d.png", "too long (%d characters); generated by Office" % len(LONG_GENERATED),
              LONG_GENERATED),
             ("img/e.png", "a file name or extension", "chart.png"),
             ("img/f.png", "says nothing", "Slide figure"),
             ("img/plot.png", "the picture's file name", "Plot")]),
    ]


def case_alt_shared(work):
    """Alt text that is only a credit, and one alt text on different
    images of a book: each in image-alt-missing.csv, the images told
    apart by their files' bytes, so the same picture in two files, or in
    two Word files' media, is one; alt text a sidecar decided is compared
    but not reported."""
    book = place(work, "md")
    os.makedirs(place(book, "img"))
    for name, rgb in (("s", (1, 1, 1)), ("up", (2, 2, 2)), ("up-copy", (2, 2, 2)),
                      ("down", (3, 3, 3)), ("dots", (4, 4, 4)), ("fall", (5, 5, 5)),
                      ("kept", (6, 6, 6))):
        solid_png(place(book, "img", name + ".png"), rgb=rgb)
    with open(place(book, "one.md"), "w", encoding="utf-8") as fh:
        fh.write("# One\n\n![Source: Roe and Doe (2020)](img/s.png)\n\n![A rising line](img/up.png)"
                 "\n\n![A rising line](img/up-copy.png)\n\n![Two dots](img/dots.png)\n\n"
                 "![A falling line](img/fall.png)\n")
    with open(place(book, "two.md"), "w", encoding="utf-8") as fh:
        fh.write("# Two\n\n![a rising line.](img/down.png)\n\n![Two dots](img/dots.png)\n\n"
                 "![A falling line](img/kept.png)\n")
    with open(place(book, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: Alike\n  identifier: org.example.alike\n  language: en-US\n")
    with open(place(book, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\nimg/kept.png,\n")

    def fail(found):
        raise AssertionError(repr(found)[:800])

    def reasons(where):
        started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"], cwd=where,
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if not exists(where, "image-alt-missing.csv"):
            return []
        with open(place(where, "image-alt-missing.csv"), encoding="utf-8-sig",
                  newline="") as fh:
            return sorted((r["Image"], r["Source"], r["Reason"]) for r in csv.DictReader(fh))
    md = reasons(book)
    # Two Word files holding one picture, with one alt text, then each
    # its own picture.
    word = place(work, "word")
    os.makedirs(word)
    with zipfile.ZipFile(os.path.join(FIXTURES, "media-a.docx")) as z:
        alt = re.search(r'descr="([^"]*)"', z.read("word/document.xml").decode("utf-8")).group(1)
    for name in ("media-a", "media-b"):
        with zipfile.ZipFile(os.path.join(FIXTURES, name + ".docx")) as src, \
                zipfile.ZipFile(place(word, name + ".docx"), "w") as dst:
            for info in src.infolist():
                data = src.read(info.filename)
                if info.filename == "word/document.xml":
                    data = re.sub(rb'descr="[^"]*"', b'descr="%s"' % alt.encode("utf-8"), data)
                dst.writestr(info, data)
    with open(place(word, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: Alike\n  identifier: org.example.word\n  language: en-US\n")
    one = [r for r in reasons(word) if "shared" in r[2]]
    with zipfile.ZipFile(place(word, "media-b.docx")) as src:
        entries = [(info, src.read(info.filename)) for info in src.infolist()]
    solid_png(place(work, "other.png"), width=1, height=1, rgb=(9, 9, 9))
    with open(place(work, "other.png"), "rb") as fh:
        other = fh.read()
    with zipfile.ZipFile(place(word, "media-b.docx"), "w") as dst:
        for info, data in entries:
            dst.writestr(info, other if info.filename == "word/media/image1.png" else data)
    two = [r for r in reasons(word) if "shared" in r[2]]
    return [
        ("alt text that is only a credit is reported, and one alt text on different pictures "
         "on each, case and closing punctuation aside; not the same picture in two files, nor "
         "the one a sidecar row decided, which is compared",
         lambda: md == [
             ("img/down.png", "two", "shared with 1 other image"),
             ("img/fall.png", "one", "shared with 1 other image"),
             ("img/s.png", "one", "a credit or a source"),
             ("img/up-copy.png", "one", "shared with 1 other image"),
             ("img/up.png", "one", "shared with 1 other image")] or fail(md)),
        ("two Word files' media holding one picture are one picture, and two aren't",
         lambda: one == [] and [r[0] for r in two] == ["media-a/media/image1.png",
                                                       "media-b/media/image1.png"]
         or fail((one, two))),
    ]


def case_formula_cells(work):
    """A report's cell a spreadsheet would take for a formula, alt text
    that is a minus sign, written with an apostrophe before it, and a
    sidecar's cell written so, as a run writes one and as a person types
    one in Excel, read without it (lib/sidecars.py's guarded and
    unguarded, figures-and-tables.lua's unguarded)."""
    os.makedirs(work)
    for name in ("dash", "cold"):
        solid_png(place(work, name + ".png"))
    with open(place(work, "page.md"), "w", encoding="utf-8") as fh:
        fh.write("# Formula cells\n\n![-](dash.png)\n\n![](cold.png)\n")
    with open(place(work, "image-alt.csv"), "w", encoding="utf-8-sig") as fh:
        fh.write("Image,Alt\ncold.png,'-40 degrees on a thermometer\n")
    result = convert(work, fixtures=())
    page = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    report = read(work, "image-alt-missing.csv") if exists(work, "image-alt-missing.csv") else ""
    return [
        ("a report's cell that begins with a minus sign has an apostrophe before it, so a "
         "spreadsheet doesn't take it for a formula",
         lambda: result.returncode == 0 and "\ndash.png,,page,says nothing (punctuation only),'-,"
         in report),
        ("a sidecar's cell with the apostrophe before its minus sign is read without it",
         lambda: '<img src="cold.png" alt="-40 degrees on a thermometer" />' in page
         and '<img src="dash.png" alt="-" />' in page),
    ]


def case_highlighting(work):
    """Highlighted code in bin/highlighting.theme's colors in a page, an
    EPUB, and a Word file (lib/highlighting.py), and page.css's color for
    each token after Pandoc's, clearing 4.5:1 on the backgrounds the
    page's and the EPUB's own stylesheets give, light and dark. And each
    code block, highlighted and plain, taking keyboard focus on the page
    and in the EPUB, so one that scrolls scrolls by the keys too
    (target-blocks.lua)."""
    os.makedirs(work)
    with open(place(work, "page.md"), "w", encoding="utf-8") as fh:
        fh.write("# Code\n\n```{.python .numberLines}\ntotal = 0  # a running sum\n```\n\n"
                 "```\nplain text\n```\n")
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: Code\n  identifier: org.example.code\n  language: en-US\n")
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n"
                 "  word:\n    format: docx\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"], cwd=work,
                   capture_output=True, text=True, stdin=subprocess.DEVNULL)
    with open(os.path.join(BIN, "highlighting.theme"), encoding="utf-8") as fh:
        theme = json.load(fh)
    comment = theme["text-styles"]["Comment"]["text-color"]
    number = theme["text-styles"]["DecVal"]["text-color"]
    page = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    chapter = sheet = styles = ""
    if exists(work, "epub", "org.example.code.epub"):
        with zipfile.ZipFile(place(work, "epub", "org.example.code.epub")) as z:
            chapter = next((z.read(n).decode("utf-8") for n in z.namelist()
                            if n.endswith(".xhtml") and b'class="sourceCode' in z.read(n)), "")
            sheet = "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".css"))
    if exists(work, "word", "page.docx"):
        with zipfile.ZipFile(place(work, "word", "page.docx")) as z:
            styles = z.read("word/styles.xml").decode("utf-8")

    def pandocs(text):
        """The colors Pandoc's highlighting CSS gives a comment, a number,
        and a line's number, and where the CSS ends (-1 if there's none)."""
        start = text.find("/* CSS for syntax highlighting */")
        if start < 0:
            return [], -1
        end = text.find("</style>", start)
        block = text[start:end]
        found = [re.search(r"code span\.%s \{ color: (#[0-9a-f]{6});" % c, block) for c in ("co", "dv")]
        found.append(re.search(r"a:first-child::before\s*\{[^}]*?color: (#[0-9a-f]{6});", block))
        return [f.group(1) if f else None for f in found], end

    def ours(text):
        """page.css's colors for the tokens, light and dark, and where they start."""
        return (re.findall(r"code span\.\w\w \{ color: light-dark\((#[0-9a-f]{6}), (#[0-9a-f]{6})\); \}",
                           text), text.find("code span.al { color: light-dark("))

    def backgrounds(text):
        """The light and dark backgrounds a stylesheet gives the document;
        an EPUB's transparent one is the reading system's, white as a rule."""
        found = re.search(r"html \{[^}]*background-color: light-dark\((transparent|#[0-9a-f]{6}), "
                          r"(#[0-9a-f]{6})\)", text)
        return [("#ffffff" if c == "transparent" else c) for c in found.groups()] if found else []

    def word_color(style):
        found = re.search(r'<w:style [^>]*w:styleId="%s">(?:(?!</w:style>).)*?<w:color w:val="([0-9a-fA-F]{6})"'
                          % style, styles, re.S)
        return "#" + found.group(1).lower() if found else None
    page_pairs, page_ours = ours(page)
    sheet_pairs = ours(sheet)[0]
    return [
        ("a page's highlighted comment and number, and its lines' numbers, are in the theme's colors",
         lambda: pandocs(page)[0] == [comment, number, theme["line-number-color"]]),
        ("and page.css's colors for its tokens come after Pandoc's, so they're the ones a browser uses",
         lambda: len(page_pairs) == 28 and page_ours > pandocs(page)[1] > 0),
        ("an EPUB's are in the theme's colors, and its stylesheet, with page.css's, linked after them",
         lambda: pandocs(chapter)[0] == [comment, number, theme["line-number-color"]]
         and chapter.find('<link rel="stylesheet"') > pandocs(chapter)[1] > 0
         and sheet_pairs == page_pairs),
        ("page.css's colors clear 4.5:1 on the backgrounds the page's stylesheet and the "
         "EPUB's give, light and dark",
         lambda: len(backgrounds(page)) == len(backgrounds(sheet)) == 2 and all(
             contrast(light, page_bg) >= 4.5 and contrast(dark, dark_bg) >= 4.5
             for light, dark in page_pairs
             for page_bg, dark_bg in (backgrounds(page), backgrounds(sheet)))),
        ("a Word file's token styles are in the theme's colors",
         lambda: word_color("CommentTok") == comment and word_color("DecValTok") == number),
        ("each code block takes keyboard focus on the page and in the EPUB, on the element "
         "that scrolls: the div around highlighted code, plain code's pre (WCAG 2.1.1)",
         lambda: all(re.search(r'<div class="sourceCode" id="cb1" tabindex="0">\s*<pre', text)
                     and '<pre tabindex="0"><code>plain text</code></pre>' in text
                     for text in (page, chapter))),
    ]


def case_remediate_docx(work):
    """A remediated copy of a Word file: the pre-pass's table declarations,
    and alt text from the image-alt sidecar, written into the author's own
    file, every other part left as it was (util/remediate.py)."""
    import zipfile
    import json
    os.makedirs(place(work, "assets"), exist_ok=True)
    for name in ("chart", "rule"):
        solid_png(place(work, "assets", name + ".png"))
    with open(place(work, "src.md"), "w", encoding="utf-8") as fh:
        fh.write("# Remediate\n\n| Name | Score |\n|------|------:|\n| Ana | 90 |\n| Ben | 85 |\n| Cy | 70 |\n\n"
                 "![](assets/chart.png)\n\nText.\n\n![](assets/rule.png){title=\"A rule\"}\n")
    started(["pandoc", "src.md", "-o", "ch1.docx"], cwd=work, check=True)
    with zipfile.ZipFile(place(work, "ch1.docx")) as z:
        doc = z.read("word/document.xml").decode("utf-8")
        embeds = re.findall(r'r:embed="([^"]+)"', doc)
    with open(place(work, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\nch1/media/%s.png,Scores by student\nch1/media/%s.png,[decorative]\n"
                 % (embeds[0], embeds[1]))
    headers = run_tool(work, ["table-headers.py", "ch1.docx", "--sidecar", "none.csv",
                              "--new", "new.csv", "--report", "report.csv",
                              "--resolved", "resolved.json"])
    plain = run_tool(work, ["remediate.py", "ch1.docx", "--resolved", "resolved.json",
                            "--out", "plain"], util=True)
    plain_xml = ""
    if os.path.exists(place(work, "plain", "ch1.docx")):
        with zipfile.ZipFile(place(work, "plain", "ch1.docx")) as z:
            plain_xml = z.read("word/document.xml").decode("utf-8")
    rem = run_tool(work, ["remediate.py", "ch1.docx", "--resolved", "resolved.json",
                          "--alt", "image-alt.csv", "--include-guesses", "--out", "out"], util=True)
    refused = run_tool(work, ["remediate.py", "ch1.docx", "--out", "."], util=True)
    with open(place(work, "ansi.csv"), "w", encoding="cp1252", newline="") as fh:
        fh.write("Image,Alt\r\nch1/media/%s.png,Scores \u2013 by student\r\n" % embeds[0])
    ansi = run_tool(work, ["remediate.py", "ch1.docx", "--alt", "ansi.csv", "--out", "ansi"],
                    util=True)
    ansi_xml = ""
    if os.path.exists(place(work, "ansi", "ch1.docx")):
        with zipfile.ZipFile(place(work, "ansi", "ch1.docx")) as z:
            ansi_xml = z.read("word/document.xml").decode("utf-8")
    # And one that reads as neither, as "CSV (MS-DOS)" saves Müller: a
    # byte Windows-1252 has no character for, and a capital Mac OS Roman
    # reads inside a word.
    with open(place(work, "odd.csv"), "wb") as fh:
        fh.write(b"Image,Alt\r\nch1/media/x.png,M\x81ller's chart\r\n")
    odd = run_tool(work, ["remediate.py", "ch1.docx", "--alt", "odd.csv", "--out", "odd"],
                   util=True)
    out = place(work, "out", "ch1.docx")
    changed, xml = [], ""
    if os.path.exists(out):
        with zipfile.ZipFile(place(work, "ch1.docx")) as a, zipfile.ZipFile(out) as b:
            changed = [n for n in a.namelist() if a.read(n) != b.read(n)]
            xml = b.read("word/document.xml").decode("utf-8")
    back = run_tool(place(work, "out"), ["table-headers.py", "ch1.docx", "--sidecar", "none.csv",
                                                "--new", "new.csv", "--report", "report.csv"]) \
        if os.path.exists(out) else None
    report = read(work, "out", "report.csv") if exists(work, "out", "report.csv") else ""
    resolved = ""
    if exists(work, "resolved.json"):
        entries = json.loads(read(work, "resolved.json")).get("ch1", [])
        resolved = entries[0]["headers"] if entries else ""
    # A person's row saying the table is a layout table, which Word can't hold.
    key = next((line.split(",")[0] for line in read(work, "new.csv").splitlines()[1:]),
               "x") if exists(work, "new.csv") else "x"
    with open(place(work, "layout.csv"), "w", encoding="utf-8") as fh:
        fh.write("key,headers\n%s,layout\n" % key)
    run_tool(work, ["table-headers.py", "ch1.docx", "--sidecar", "layout.csv",
                    "--new", "new2.csv", "--report", "report2.csv",
                    "--resolved", "layout.json"])
    layout = run_tool(work, ["remediate.py", "ch1.docx", "--resolved", "layout.json",
                             "--out", "layout"], util=True)
    layout_xml = ""
    if os.path.exists(place(work, "layout", "ch1.docx")):
        with zipfile.ZipFile(place(work, "layout", "ch1.docx")) as z:
            layout_xml = z.read("word/document.xml").decode("utf-8")
    return [
        ("a person's layout table isn't written into a Word file, which records nothing "
         "of one, and the run says so",
         lambda: layout.returncode == 0 and "<w:tblHeader/>" not in layout_xml
         and "1 layout table decision(s) not written into a Word file" in layout.stderr),
        ("with no sidecar row, the table is left alone, and the guess counted as left",
         lambda: plain.returncode == 0 and "1 left to their guess" in plain.stderr
         and not re.search(r'w:name="(?:Column|Row)?Title_\d+"', plain_xml)),
        ("the copy is written, and only word/document.xml differs from the original",
         lambda: rem.returncode == 0 and changed == ["word/document.xml"]),
        ("with --include-guesses, the table's header row is Word's repeating header row, with the bookmark for JAWS",
         lambda: "<w:tblHeader/>" in xml and re.search(r'w:name="(?:Column|Row)?Title_\d+"', xml)),
        ("read back, the pre-pass finds the table declared by the file itself, as it resolved it",
         lambda: back is not None and resolved and f",source,{resolved},"  in report),
        ("an image gets its alt text; a decorative one Word's mark and no title",
         lambda: 'descr="Scores by student"' in xml and "adec:decorative" in xml
         # and the decorative image has no description or title at all, as
         # Word leaves one it marks decorative
         and all('descr=' not in tag and 'title=' not in tag for tag in re.findall(
             r"<wp:docPr\b[^>]*>(?=<a:extLst[^>]*><a:ext uri=\"\{C183D7F6)", xml))
         and re.search(r"<wp:docPr\b[^>]*><a:extLst[^>]*><a:ext uri=\"\{C183D7F6", xml)
         and 'title="A rule"' not in xml),
        ("it won't write over the file it reads",
         lambda: refused.returncode == 2 and "overwritten" in refused.stderr),
        ("and rewrites a sidecar Excel saved as plain CSV, in Windows-1252, as UTF-8 first, "
         "the image getting its alt text as written",
         lambda: ansi.returncode == 0 and "ansi.csv wasn't UTF-8" in ansi.stderr
         and "Traceback" not in ansi.stderr and 'descr="Scores \u2013 by student"' in ansi_xml
         and exists(work, "ansi.csv.windows-1252")),
        ("and stops on one that reads as neither, saying how each reads it, writing no copy",
         lambda: odd.returncode != 0
         and "odd.csv isn't UTF-8, and doesn't read as Windows-1252" in odd.stderr
         and "Traceback" not in odd.stderr and not exists(work, "odd", "ch1.docx")),
    ]


# A source's own colors, as an HTML page and Markdown give them: a word's
# color, black, a highlight, a highlight with a word of its own, a head
# cell's background, a cell's word in red, and a cell's own background.
OWN_COLORS_HTML = """<!DOCTYPE html>
<html lang="en"><head><title>From HTML</title></head><body>
<h1>From HTML</h1>
<p>A <span style="color:#1a237e">dark blue</span> word, a <span style="color:black">black</span>
one, a <span style="background-color:yellow">highlight</span>, and a <span
style="background-color:yellow">highlight with <span style="color:#1a237e">a word</span></span>.</p>
<table><tr><th style="background-color:#00ccff">Head</th><th>Plain</th></tr>
<tr><td><span style="color:#c00">red</span></td><td style="background-color:#fdd">pink</td></tr></table>
<p>And <a href="https://example.org/plain">a link</a>, and <span
style="background-color:yellow">a highlight with <a href="https://example.org/lit">a link
in it</a></span>.</p>
</body></html>
"""
OWN_COLORS_MD = """---
title: From Markdown
---

# From Markdown

A [green]{style="color: #2e7d32"} word and a [highlight]{style="background-color: yellow"}.
"""

# Each element a page's or a chapter's style colors, drawn: its text, its
# color, and what it sits on, the first background of its own up from it.
OWN_COLORS_JS = """() => {
  const rgb = s => (s.match(/[\\d.]+/g) || []).slice(0, 4).map(Number);
  const lum = c => { const [r, g, b] = c.slice(0, 3).map(v => { v /= 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05); };
  const under = el => { for (let n = el; n; n = n.parentElement) {
    const c = rgb(getComputedStyle(n).backgroundColor);
    if (c.length === 3 || (c.length === 4 && c[3] > 0)) return c; }
    return [255, 255, 255]; };
  return [...document.querySelectorAll('body [style]')].filter(el =>
    /color/.test(el.getAttribute('style'))).map(el => [el.textContent.trim(),
    Math.round(ratio(rgb(getComputedStyle(el).color), under(el)) * 100) / 100]);
}"""


# Each of the fixture's links, drawn: its text, its contrast on what it
# sits on, and its color.
OWN_LINKS_JS = OWN_COLORS_JS.replace(
    "document.querySelectorAll('body [style]')].filter(el =>\n"
    "    /color/.test(el.getAttribute('style')))",
    "document.querySelectorAll('a[href^=\"https://example.org/\"]')]").replace(
    "* 100) / 100]);", "* 100) / 100, getComputedStyle(el).color]);")


def case_own_colors(work):
    """A source's own colors in a page's and an EPUB's dark mode
    (own-colors.lua): a text color of its own given a partner for dark
    mode, black the dark mode's text, a background of its own the class
    page.css keeps the light mode's text on, and a color of its own inside
    it left; so, drawn in Chromium, each colored word reads at 4.5:1 or
    more on what it sits on, in light mode and in dark, on a page and in an
    EPUB's chapter. Drawing them needs Playwright and its Chromium, and
    skips without them."""
    os.makedirs(work)
    with open(place(work, "01-html.html"), "w", encoding="utf-8") as fh:
        fh.write(OWN_COLORS_HTML)
    with open(place(work, "02-md.md"), "w", encoding="utf-8") as fh:
        fh.write(OWN_COLORS_MD)
    run = convert(work, "targets:\n  html:\n    format: html\n  ebook:\n    format: epub3\n",
                  fixtures=())
    page = read(work, "html", "01-html.html") if exists(work, "html", "01-html.html") else ""
    md_page = read(work, "html", "02-md.html") if exists(work, "html", "02-md.html") else ""
    chapters = {}
    path = place(work, "ebook", "org.example.fixtures.epub")
    unpacked = place(work, "unpacked")
    if os.path.exists(path):
        with zipfile.ZipFile(path) as epub:
            epub.extractall(unpacked)
            for name in epub.namelist():
                if name.endswith(".xhtml") and "/text/" in name:
                    text = epub.read(name).decode("utf-8")
                    for heading in ("From HTML", "From Markdown"):
                        if f">{heading}</h1>" in text:
                            chapters[heading] = place(unpacked, name)

    def chapter(heading):
        if heading not in chapters:
            return ""
        with open(chapters[heading], encoding="utf-8") as fh:
            return fh.read()

    def flat(markup):
        return re.sub(r"\s+", " ", markup)

    def written(markup):
        m = flat(markup)
        return ('<span style="color:#1a237e; color: light-dark(#1a237e, #6c88eb)">dark blue' in m
                and '<span style="color:black; color: light-dark(black, #fdfdfd)">black' in m
                and '<span class="own-background" style="background-color:yellow">highlight</span>'
                in m
                and '<span class="own-background" style="background-color:yellow">highlight '
                    'with <span style="color:#1a237e">a word</span>' in m
                and re.search(r'<th class="own-background" style="background-color: ?#00ccff"', m)
                and '<span style="color:#c00; color: light-dark(#c00, #ff4d3c)">red' in m
                and re.search(r'<td class="own-background" style="background-color: ?#fdd"', m))

    def md_written(markup):
        m = flat(markup)
        return ('<span style="color: #2e7d32; color: light-dark(#2e7d32, #509e52)">green' in m
                and '<span class="own-background" style="background-color: yellow">highlight' in m)
    drawn, linked = {}, {}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sync_playwright = None
    if sync_playwright and run.returncode == 0:
        try:
            with sync_playwright() as play:
                browser = play.chromium.launch()
                for scheme in ("light", "dark"):
                    view = browser.new_page(color_scheme=scheme)
                    for name, where in (("page", place(work, "html", "01-html.html")),
                                        ("md page", place(work, "html", "02-md.html")),
                                        ("chapter", chapters.get("From HTML")),
                                        ("md chapter", chapters.get("From Markdown"))):
                        if where:
                            view.goto("file://" + where)
                            drawn[(name, scheme)] = view.evaluate(OWN_COLORS_JS)
                            linked[(name, scheme)] = view.evaluate(OWN_LINKS_JS)
                    view.close()
                browser.close()
        except Exception as exc:
            print(f"  skip  Playwright's Chromium doesn't start ({str(exc)[:100]})")
            sync_playwright = None
    elif sync_playwright is None:
        print("  skip  Playwright not installed; a source's own colors aren't drawn")

    def readable():
        low = [(k, text, r) for k, words in drawn.items() for text, r in words if r < 4.5]
        for k, text, r in low:
            print(f"        {k}: {text!r} at {r}:1")
        return len(drawn) == 8 and all(len(words) >= 2 for words in drawn.values()) and not low
    def links_readable():
        """The HTML chapter's two links in an EPUB, light and dark: each at
        7:1 or more (build-epub.py's EPUB_LINKS), the one in a highlight
        in its light text in dark mode too; and a page's, which take the
        text's color, at 7:1 or more too."""
        got = {k: v for k, v in linked.items() if k[0] in ("page", "chapter")}
        low = [(k, text, r) for k, links in got.items() for text, r, _ in links if r < 7]
        for k, text, r in low:
            print(f"        {k}: {text!r} at {r}:1")
        dark = [color for text, r, color in linked.get(("chapter", "dark"), [])]
        return (len(got) == 4 and all(len(links) == 2 for links in got.values()) and not low
                and dark == ["rgb(180, 180, 255)", "rgb(26, 26, 26)"])
    checks = [
        ("the book is converted", lambda: run.returncode == 0 or print(run.stderr[-2000:])),
        ("a text color of the source's own gets a partner for dark mode, black the dark "
         "mode's text, a background of its own the class own-background, and a color of its "
         "own inside one is left, on a page from HTML, a head cell and a cell's among them",
         lambda: written(page) or print(flat(page)[-2500:])),
        ("and on one from Markdown",
         lambda: md_written(md_page) or print(flat(md_page)[-1500:])),
        ("and in the EPUB's chapters",
         lambda: written(chapter("From HTML")) and md_written(chapter("From Markdown"))),
    ]
    if sync_playwright:
        checks.append(("drawn in Chromium, each colored word reads at 4.5:1 or more on what it "
                       "sits on, in light mode and in dark, on a page and in an EPUB's chapter",
                       readable))
        checks.append(("drawn so, an EPUB's links read at 7:1 or more, light and dark, a link "
                       "in a highlight keeping its light text in dark mode, and a page's too "
                       "(WCAG 1.4.6)", links_readable))
    return checks


def case_side_by_side(work):
    """Pictures in a row in a figure (<figure><div class="row"><figure>, as
    LibreTexts sets two): in a browser, side by side in a wide window, one
    under another in a phone's. Needs Playwright and its Chromium, and
    skips without them."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  skip  Playwright not installed; pictures in a row aren't laid out")
        return []
    os.makedirs(place(work, "img"))
    for name in ("left.png", "right.png"):
        with open(place(work, "img", name), "wb") as fh:
            fh.write(ONE_PIXEL)
    with open(place(work, "pair.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Pair</title></head><body>'
                 "<h1>Pair</h1><figure><div class=\"row\"><figure>"
                 '<img src="img/left.png" alt="A left square" width="300" height="300"></figure>'
                 '<figure><img src="img/right.png" alt="A right square" width="300" height="300">'
                 "</figure></div><figcaption>Two squares, left and right</figcaption></figure>"
                 "</body></html>")
    result = convert(work, "targets:\n  html:\n    format: html\n", fixtures=())
    boxes = {}
    page = place(work, "html", "pair.html")
    if result.returncode == 0 and os.path.exists(page):
        try:
            with sync_playwright() as play:
                browser = play.chromium.launch()
                for width in (1000, 360):
                    view = browser.new_page(viewport={"width": width, "height": 800})
                    view.goto("file://" + page)
                    boxes[width] = [view.locator(f'img[alt="{alt}"]').bounding_box()
                                    for alt in ("A left square", "A right square")]
                    view.close()
                browser.close()
        except Exception as exc:
            print(f"  skip  Playwright's Chromium doesn't start ({str(exc)[:100]})")
            return []
    wide, narrow = boxes.get(1000), boxes.get(360)
    return [
        ("in a wide window the pictures in a figure's row stand side by side, left and right",
         lambda: wide and abs(wide[0]["y"] - wide[1]["y"]) < 1
         and wide[0]["x"] + wide[0]["width"] <= wide[1]["x"]),
        ("and in a phone's, one under another, each within the window",
         lambda: narrow and narrow[0]["y"] + narrow[0]["height"] <= narrow[1]["y"]
         and all(b["x"] + b["width"] <= 360 for b in narrow)),
    ]


# A worked example's steps as the CNX unpacker lays out a formula of them
# (lib/cnx/steptables.py's formula_steps): its math cell for cell, the
# second step's left side empty, and each step's reason in words, then a
# fraction marked to be set in display style and the same fraction not; a
# table of data after them; a worked example's steps a book sets out in a
# table of its own (class steps), and another layout table; and steps and a
# table of data with a head ruled row by row (class row-rules), as the CNX
# unpacker classes the tables OpenStax's math books rule so, and one ruled
# in the lighter gray of a calculus book's Key Equations (row-rules-faint).
HALF = ('<math xmlns="http://www.w3.org/1998/Math/MathML"><mfrac><mn>7</mn><mn>2</mn>'
        "</mfrac></math>")
STEPS_PAGE = (
    '<!DOCTYPE html><html lang="en"><head><title>Steps</title></head><body><h1>Steps</h1>'
    '<table role="presentation" class="formula-steps"><tbody>' + "".join(
        '<tr><td style="text-align: right">%s</td><td style="text-align: center">'
        '<math xmlns="http://www.w3.org/1998/Math/MathML"><mo>=</mo></math></td>'
        '<td style="text-align: left"><math xmlns="http://www.w3.org/1998/Math/MathML">'
        "%s</math></td><td style=\"text-align: left\">%s</td></tr>" % row for row in (
            ('<math xmlns="http://www.w3.org/1998/Math/MathML"><mrow><mn>3</mn><mi>x</mi>'
             "<mo>+</mo><mn>4</mn><mi>x</mi></mrow></math>",
             "<mrow><mn>7</mn><mi>x</mi></mrow>",
             "Combine like terms, the terms whose variables and powers are the same, "
             "into one term"),
            ("", "<mrow><mn>7</mn><mo>\u22c5</mo><mn>2</mn></mrow>",
             "Substitute two for x, as the question gives it"),
            ('<span class="displaystyle">' + HALF + "</span>", "<mn>3.5</mn>",
             "Divide seven by two"),
            (HALF, "<mn>3.5</mn>", "Divide them again")))
    + "</tbody></table><table><caption>Values</caption><thead><tr><th>Term</th>"
    "<th>Value</th></tr></thead><tbody><tr><td>x</td><td>2</td></tr></tbody></table>"
    + "".join(('<table role="presentation" class="%s"><tbody><tr><td>Write as a ratio.</td>'
               "<td>%s</td></tr><tr><td>Simplify.</td><td>"
               '<math xmlns="http://www.w3.org/1998/Math/MathML"><mn>3.5</mn></math></td></tr>'
               "</tbody></table>") % (name, HALF)
              for name in ("unnumbered unstyled steps", "unnumbered unstyled",
                           "unnumbered unstyled steps row-rules"))
    + "".join('<table class="%s"><thead><tr><th>Term</th><th>Value</th></tr></thead><tbody>'
              "<tr><td>x</td><td>2</td></tr><tr><td>y</td><td>3</td></tr></tbody></table>"
              % name for name in ("row-rules", "row-rules row-rules-faint"))
    + "</body></html>")


def case_formula_steps_reflow(work):
    """A worked example's steps the CNX unpacker lays out in a table (class
    formula-steps), in a browser: in a wide window, in their columns, the
    relations one over another, and no rule above or below them, where a
    table of data has its rules, and none above or below the steps a book
    sets out in a table of its own (class steps) either, where another
    layout table has them, and a table ruled row by row (class row-rules) a
    rule under each row of its body; a formula marked to be set in display style drawn
    so; in a phone's, each step's math on a line, and its words wrapping
    within the window, where a layout table's cells stack, each on a line of
    its own. Needs Playwright and its Chromium, and skips without them."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  skip  Playwright not installed; steps aren't laid out")
        return []
    os.makedirs(work)
    with open(place(work, "steps.html"), "w", encoding="utf-8") as fh:
        fh.write(STEPS_PAGE)
    result = convert(work, "targets:\n  html:\n    format: html\n", fixtures=())
    boxes, rules, ruled, halves = {}, {}, {}, []
    page = place(work, "html", "steps.html")
    if result.returncode == 0 and os.path.exists(page):
        play = None
        try:
            play = sync_playwright().start()
            browser = play.chromium.launch()
        except Exception as exc:
            if play:
                play.stop()
            print(f"  skip  Playwright's Chromium doesn't start ({str(exc)[:100]})")
            return []
        # Measured once the browser has started: what isn't on the page
        # fails the case, where it would have skipped it.
        try:
            for width in (1000, 360):
                view = browser.new_page(viewport={"width": width, "height": 800})
                view.set_default_timeout(5000)
                view.goto("file://" + page)
                rows = view.locator("table.formula-steps tr")
                boxes[width] = [[rows.nth(r).locator("td").nth(c).bounding_box()
                                 for c in range(4)] for r in range(2)]
                if width == 1000:
                    # The rules above and below each table's body.
                    rules.update(view.evaluate(
                        "() => Object.fromEntries([...document.querySelectorAll("
                        "'table')].map(t => [t.className || 'data', ["
                        "getComputedStyle(t.tBodies[0]).borderTopWidth, "
                        "getComputedStyle(t.tBodies[0]).borderBottomWidth]]))"))
                    # A table ruled row by row: each row's rule, its width
                    # and color, and its header cells' rules above them.
                    ruled.update(view.evaluate(
                        "() => Object.fromEntries([...document.querySelectorAll("
                        "'table.row-rules')].map(t => [t.className, ["
                        "[...t.rows].map(r => getComputedStyle(r).borderBottomWidth + ' ' "
                        "+ getComputedStyle(r).borderBottomColor), "
                        "[...t.querySelectorAll('th')].map(h => "
                        "getComputedStyle(h).borderTopWidth)]]))"))
                    # The fraction marked to be set in display style, and the
                    # one not.
                    halves = [rows.nth(r).locator("td").nth(0).locator("math")
                              .bounding_box() for r in (2, 3)]
                view.close()
        finally:
            browser.close()
            play.stop()
    wide, narrow = boxes.get(1000), boxes.get(360)

    def on_a_line(cells):
        """Whether cells stand side by side, left to right, their tops alike."""
        return all(abs(a["y"] - b["y"]) < 8 and a["x"] + a["width"] <= b["x"] + 1
                   for a, b in zip(cells, cells[1:]))
    return [
        ("in a wide window a worked example's steps laid out as a table are in their "
         "columns, each step on a line, the relations one over another",
         lambda: wide and all(on_a_line(row) for row in wide)
         and abs(wide[0][1]["x"] - wide[1][1]["x"]) < 1),
        ("with no rule above them or below, as OpenStax sets the formula, where a "
         "table of data has both",
         lambda: rules.get("formula-steps") == ["0px", "0px"]
         and rules.get("data") == ["1px", "1px"]),
        ("and so are a worked example's steps a book sets out in a table of its own (class "
         "steps), where another layout table has its rules",
         lambda: rules.get("unnumbered unstyled steps") == ["0px", "0px"]
         and rules.get("unnumbered unstyled") == ["1px", "1px"]),
        ("a table ruled row by row (class row-rules), steps or a table of data, has a rule "
         "under each row of its body in OpenStax's gray, none under its head, as OpenStax "
         "draws none there, and none above or below its body or above its header cells, "
         "where a table of data has them; and one of a calculus book's Key Equations "
         "(row-rules-faint) has them in OpenStax's lighter gray",
         lambda: rules.get("unnumbered unstyled steps row-rules") == ["0px", "0px"]
         and rules.get("row-rules") == ["0px", "0px"]
         and ruled.get("unnumbered unstyled steps row-rules")
         == [["1px rgb(117, 116, 116)"] * 2, []]
         and [r.split()[0] for r in ruled.get("row-rules", [[]])[0]] == ["0px", "1px", "1px"]
         and ruled.get("row-rules", [[]])[0][1:] == ["1px rgb(117, 116, 116)"] * 2
         and ruled.get("row-rules", [[], []])[1] == ["0px", "0px"]
         and ruled.get("row-rules row-rules-faint", [[]])[0][1:]
         == ["1px rgb(241, 241, 241)"] * 2),
        ("a formula marked to be set in display style is drawn larger than the same formula "
         "in text style, a fraction's parts at full size",
         lambda: len(halves) == 2 and all(halves)
         and halves[0]["height"] > 1.2 * halves[1]["height"]),
        ("and in a phone's, a step's math on a line, not a cell to a line, an empty "
         "cell no gap, and its words within the window",
         lambda: narrow and on_a_line(narrow[0][:3]) and on_a_line(narrow[1][1:3])
         and narrow[1][1]["x"] <= narrow[0][0]["x"] + 1
         and all(cell is None or cell["x"] + cell["width"] <= 360
                 for row in narrow for cell in row if cell and cell["width"])),
    ]


def case_word_box(work):
    """A box (a div of class box) in a Word file: each paragraph in it,
    its legend, a list's item, and a formula's paragraph alike, given the
    same border, which Word draws around them as one, in its place among
    the paragraph's properties; a table in it keeps its own, the text
    outside it has none, and the mark that found it is gone."""
    os.makedirs(work)
    with open(place(work, "page.md"), "w", encoding="utf-8") as fh:
        fh.write("# Boxes\n\nBefore the box.\n\n::: box\n### Example 1.1\n\nA question.\n\n"
                 "- a step\n- another\n\n$$x^2 + y^2 = z^2$$\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n"
                 "#### Solution\n\nAn answer.\n:::\n\nAfter the box.\n")
    result = convert(work, "targets:\n  word:\n    format: docx\n", fixtures=())
    xml = ""
    if exists(work, "word", "page.docx"):
        with zipfile.ZipFile(place(work, "word", "page.docx")) as z:
            xml = z.read("word/document.xml").decode("utf-8")
    order = ("pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl",
             "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs", "spacing", "ind", "jc",
             "rPr")

    def paragraphs(inside_tables):
        found, depth = [], 0
        for token in re.split(r"(<w:tbl>|</w:tbl>|<w:p>.*?</w:p>)", xml, flags=re.S):
            if token == "<w:tbl>":
                depth += 1
            elif token == "</w:tbl>":
                depth -= 1
            elif token.startswith("<w:p>") and (depth > 0) == inside_tables:
                found.append(("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", token)),
                              "<w:pBdr>" in token, re.search(r"<w:pPr>(.*?)</w:pPr>", token, re.S)))
        return found

    def in_order(props):
        names = [n for n in re.findall(r"<w:(\w+)", props.group(1)) if n in order]
        return names == sorted(names, key=order.index)
    outside = paragraphs(False)
    return [
        ("each paragraph in a box has its border, its legend, a list's items, and a formula's "
         "paragraph alike, and the text outside has none",
         lambda: result.returncode == 0
         and [text for text, bordered, _ in outside if bordered]
         == ["Example 1.1", "A question.", "a step", "another", "", "Solution", "An answer."]
         and all(not bordered for text, bordered, _ in outside
                 if text in ("Boxes", "Before the box.", "After the box."))),
        ("in its place among the paragraph's properties, a table in the box keeps its own, and "
         "the mark is gone",
         lambda: all(in_order(props) for _, bordered, props in outside if bordered and props)
         and not any(bordered for _, bordered, _ in paragraphs(True))
         and "tiqBox" not in xml),
    ]


def case_docx_target(work):
    """A docx target: Pandoc's Word file, then compatibility mode 15,
    ScreenTips, Word's decorative marker, the First Column flag, and a bar
    Narrator reads; and the file read back as a source gives the book
    back."""
    import zipfile as zf
    os.makedirs(place(work, "assets"))
    for name in ("chart.png", "rule.png"):
        with open(place(work, "assets", name), "wb") as fh:
            fh.write(PNG_1PX if name == "chart.png" else PNG_1PX + b"\0")
    with open(place(work, "one.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: One\nlang: en\n---\n\n# One\n\n"
                 'See [the data](https://example.org/data "The data, as a CSV file").[^1]\n\n'
                 "![A navy bar standing for the chart](assets/chart.png)\n\n![](assets/rule.png)\n\n"
                 "![Chart of the data](assets/chart.png){#fig-chart}\n\nAs [the chart](#fig-chart) shows.\n\n"
                 "A [key term]{#term-00001} in the text.\n\n"
                 "- one\n- two, first paragraph\n\n  two, second paragraph\n- three\n\nThen code:\n\n"
                 "- alpha\n- beta\n\n  ```\n  code in beta\n  ```\n- gamma\n\n"
                 "> Outer quote.\n>\n> ```\n> quoted code\n> ```\n>\n> > Inner quote.\n> >\n> > Inner, second paragraph.\n\n> A second quote, right after.\n\nAfter the quotes.\n\n"
                 "What is a set?\n:   \n\nWhy is order irrelevant?\n:   \n\n"
                 "```{.python .numberLines startFrom=\"5\"}\ntotal = 0\nfor x in data:\n    total += x\n```\n\n"
                 "```js\nlet shown = true;\n```\n\n"
                 "```{.my-lang}\nno bookmark for this one\n```\n\n"
                 "The mean $\\bar{x}$, the segment $\\overline{AB}$, and the estimate $\\hat{y}$.\n\n"
                 "## Foundations {#_foundations}\n\nSee [the foundations](#_foundations).\n\n"
                 "## Long {#an-identifier-well-past-the-forty-characters-word-allows}\n\n"
                 "Back to [the long one](#an-identifier-well-past-the-forty-characters-word-allows).\n\n"
                 '[^1]: The [source](https://example.org/source "Where the data came from") explains it,'
                 ' with its mean $\\bar{y}$.\n')
    with open(place(work, "two.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Two</title></head><body><h1>Two</h1>'
                 "<table><caption>Costs by year</caption><thead><tr><th>Item</th><th>2024</th>"
                 "<th>2025</th></tr></thead><tbody><tr><th>Labor</th><td>10</td><td>12</td></tr>"
                 "<tr><th>Parts</th><td>4</td><td>5</td></tr></tbody></table>"
                 '<p>See <a href="one.html#_foundations">foundations</a> and '
                 '<a href="one.html#an-identifier-well-past-the-forty-characters-word-allows">the long one</a>.</p>'
                 '<p>See <a href="one.html#term-00001">the key term</a> and '
                 '<a href="three.html#img-map">the map</a>.</p>'
                 "</body></html>")
    with open(place(work, "three.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Three</title></head><body><h1>Three</h1>'
                 '<table role="presentation"><tr><td><p>Layout, left.</p></td><td><p>Layout, right.</p></td></tr></table>'
                 '<figure><img src="assets/chart.png" alt="Before"><img src="assets/chart.png" alt="After">'
                 "<figcaption>Before and after</figcaption></figure>"
                 '<figure><img src="assets/rule.png" alt=""></figure>'
                 '<figure id="fig-map"><img src="assets/chart.png" alt="A map" id="img-map">'
                 "<figcaption>Map of the region</figcaption></figure>"
                 "<blockquote><p>Try these:</p><ul><li>sorting</li><li>reversing</li></ul></blockquote>"
                 "<blockquote><ul><li><ul><li>a list that opens with a list</li></ul></li></ul></blockquote>"
                 "<table><caption>Addresses used</caption><thead><tr><th>Name</th><th>IP address</th></tr></thead>"
                 "<tbody><tr><td>server</td><td>172.20.0.5</td></tr><tr><td>victim</td><td>172.20.0.6</td></tr>"
                 "<tr><td>attacker</td><td>172.20.0.7</td></tr></tbody></table>"
                 "<table><caption>Two groups</caption><tbody><tr><th colspan=\"2\">Group A</th></tr>"
                 "<tr><td>1</td><td>2</td></tr></tbody><tbody><tr><th colspan=\"2\">Group B</th></tr>"
                 "<tr><td>3</td><td>4</td></tr></tbody></table>"
                 '<table><caption>Nested</caption><tbody><tr><td style="text-align: center">'
                 '<table><tbody><tr><td style="text-align: right">inner right</td><td>inner plain</td></tr>'
                 '</tbody></table></td><td style="text-align: right">outer right</td></tr></tbody></table>'
                 "</body></html>")
    with open(place(work, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\nassets/rule.png,[decorative]\n")
    with open(place(work, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  word:\n    format: docx\n")
    run = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"], cwd=work,
                         capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def part(name, inside):
        path = place(work, "word", name)
        if not os.path.exists(path):
            return ""
        with zf.ZipFile(path) as z:
            return z.read(inside).decode("utf-8") if inside in z.namelist() else ""
    one = part("one.docx", "word/document.xml") + part("one.docx", "word/footnotes.xml")
    two = part("two.docx", "word/document.xml")
    # Read the Word files back, as a book of their own.
    back = beside(work, "back")
    os.makedirs(back)
    for name in ("one.docx", "two.docx", "three.docx"):
        if os.path.exists(place(work, "word", name)):
            shutil.copy(place(work, "word", name), back)
    with open(place(back, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick"], cwd=back,
                   capture_output=True, text=True, stdin=subprocess.DEVNULL)
    one_back = read(back, "html", "one.html") if exists(back, "html", "one.html") else ""
    two_back = read(back, "html", "two.html") if exists(back, "html", "two.html") else ""
    three = part("three.docx", "word/document.xml")
    fidelity = read(work, "fidelity.csv") if exists(work, "fidelity.csv") else ""

    def table_with(xml, text):
        return next((t for t in re.findall(r"<w:tbl>.*?</w:tbl>", xml, re.S) if text in t), "")

    def html_table_with(page, text):
        return next((t for t in re.findall(r"<table\b.*?</table>", page, re.S) if text in t), "")

    def para_with(xml, text):
        return next((p for p in re.findall(r"<w:p\b.*?</w:p>", xml, re.S) if text in p), "")
    three_back =read(back, "html", "three.html") if exists(back, "html", "three.html") else ""
    return [
        ("a docx target writes a Word file per page, in compatibility mode 15",
         lambda: "3 Word file(s)" in run.stderr and all(
             'w:name="compatibilityMode"' in part(n, "word/settings.xml")
             and 'w:val="15"' in part(n, "word/settings.xml") for n in ("one.docx", "two.docx"))),
        ("a bar is an accent of the macron, which Narrator reads, where Pandoc wrote the "
         "overline; the segment's overbar and the hat are as Pandoc wrote them",
         lambda: one.count('<m:chr m:val="\u00af" />') == 2 and "\u203e" not in one
         and '<m:bar><m:barPr><m:pos m:val="top" /></m:barPr>' in one
         and '<m:chr m:val="\u0302" />' in one
         and "2 bar accent(s) given the macron, which Narrator reads" in run.stderr),
        ("read back as a source, the bar is \\bar again, in the text and in a note, and "
         "the segment \\overline",
         lambda: "\\bar{x}</annotation>" in one_back and "\\bar{y}</annotation>" in one_back
         and "\\overline{AB}</annotation>" in one_back and "\\hat{y}</annotation>" in one_back),
        ("a link's title is its ScreenTip, in the body and in a footnote",
         lambda: 'w:tooltip="The data, as a CSV file"' in one
         and 'w:tooltip="Where the data came from"' in one),
        ("a decorative image carries Word's marker and no description or title, as "
         "Word leaves it; a described one its description",
         lambda: one.count("adec:decorative") == 1
         and re.search(r'<wp:docPr id="\d+" name="[^"]*"><a:extLst[^>]*><a:ext uri="\{C183D7F6', one)
         and 'descr="A navy bar standing for the chart"' in one),
        ("a table's header row repeats and its header column is flagged",
         lambda: "<w:tblHeader" in two and 'w:firstColumn="1"' in two and 'w:val="00A0"' in two),
        ("read back as a source, the links have their titles and the image is decorative",
         lambda: 'title="The data, as a CSV file"' in one_back
         and 'title="Where the data came from"' in one_back
         and re.search(r'<img[^>]*alt=""[^>]*aria-hidden="true"', one_back)),
        ("a captioned figure with an id reads back as a figure with its caption, "
         "and a link to it still lands", lambda: re.search(
             r"<figure\b[^>]*>(?:(?!</figure>).)*<figcaption[^>]*>(?:(?!</figcaption>).)*Chart of the data", one_back, re.S)
         and re.search(r'href="#([^"]+)"[^>]*>the chart<', one_back)
         and 'id="' + re.search(r'href="#([^"]+)"[^>]*>the chart<', one_back).group(1) + '"' in one_back),
        ("a list item's second paragraph and its code block stay in the item, the lists whole",
         lambda: re.search(r"<li>\s*<p>two, first paragraph</p>\s*<p>two, second paragraph</p>\s*</li>", one_back)
         and re.search(r"<li>\s*<p>beta</p>\s*<pre[^>]*>(?:(?!</li>).)*code in beta", one_back, re.S)
         and len(re.findall(r"<ul\b", one_back)) == 2),
        ("a quote keeps its code and the quote nested in it, and no marker is left",
         lambda: re.search(r"<blockquote>\s*<p>Outer quote\.</p>\s*<pre[^>]*>(?:(?!</blockquote>).)*"
                           r"quoted code(?:(?!</blockquote>).)*<blockquote>\s*<p>Inner quote\.</p>\s*"
                           r"<p>Inner, second paragraph\.</p>\s*</blockquote>",
                           one_back, re.S)
         and "tiqQuote1" not in one and "tiqQuote" not in one_back),
        ("two quotes in a row come back as two",
         lambda: re.search(r"<p>Inner, second paragraph\.</p>\s*</blockquote>\s*</blockquote>\s*"
                           r"<blockquote>\s*<p>A second quote, right after\.</p>\s*</blockquote>", one_back)),
        ("terms with no definition, like review questions, read back as one description list",
         lambda: re.search(r"<dl>\s*<dt>What is a set\?</dt>(?:(?!</dl>).)*<dt>Why is order irrelevant\?</dt>",
                           one_back, re.S)),
        ("ids Pandoc's writer hashes are mapped in the Word file and read back as they were",
         lambda: "OERforge/textbookimprover/ids" in part("one.docx", "customXml/item1.xml")
         and 'id="_foundations"' in one_back
         and 'id="an-identifier-well-past-the-forty-characters-word-allows"' in one_back
         and 'href="#_foundations"' in one_back),
        ("a hyphenated id only another page links to, Word's hidden bookmark, reads back "
         "as it was, and the link lands, a picture's in a figure among them",
         lambda: 'id="term-00001"' in one_back and 'href="one.html#term-00001"' in two_back
         and 'id="img-map"' in three_back and 'href="three.html#img-map"' in two_back),
        ("a figure whose picture has an id reads back as a figure with its caption",
         lambda: re.search(r"<figure\b[^>]*>(?:(?!</figure>).)*<figcaption[^>]*>(?:(?!</figcaption>).)*"
                           r"Map of the\s+region", three_back, re.S)),
        ("so a link from another page still lands on it",
         lambda: all(f'href="one.html#{i}"' in two_back and f'id="{i}"' in one_back
                     for i in ("_foundations",
                               "an-identifier-well-past-the-forty-characters-word-allows"))),
        ("numbered code shows its numbers in Word, in Word's Line Number style, from its first number",
         lambda: re.search(r'LineNumber" /></w:rPr><w:t xml:space="preserve">5  </w:t>', one)
         and re.search(r'LineNumber" /></w:rPr><w:t xml:space="preserve">7  </w:t>', one)
         and 'w:styleId="LineNumber"' in part("one.docx", "word/styles.xml")),
        ("read back, it's numbered again from 5, without the numbers in its text, and keeps its language",
         lambda: re.search(r'<pre\s+class="[^"]*python[^"]*numberLines[^"]*">', one_back)
         and "counter-reset: source-line 4" in one_back and "5  total" not in one_back),
        ("a code block keeps its language through Word, and one whose name can't go in a bookmark is reported",
         lambda: re.search(r'<code class="sourceCode (?:js|javascript)"', one_back)
         and "word,one,code-language,my-lang" in fidelity),
        ("each table carries the bookmark JAWS reads as its headers, and a banded table with no header row none",
         lambda: 'w:name="Title_1"' in two
         and re.search(r'w:name="ColumnTitle_\d+"', table_with(three, "172.20.0.5"))
         and not re.search(r'Title_\d+', table_with(three, "Group A"))),
        ("the marks land on the table they belong to, not by position: a figure written "
         "as a table and a layout table carry none",
         lambda: not re.search(r'Title_\d+|w:firstColumn="1"', table_with(three, "Layout, left"))
         and "<w:drawing>" in three and not any(
             "Title_" in t or 'w:firstColumn="1"' in t
             for t in re.findall(r"<w:tbl>.*?</w:tbl>", three, re.S) if "<w:drawing>" in t)
         and "tiqTable" not in three and "tiqDecorative" not in three),
        ("a decorative image that is a figure's whole content stays a picture, marked decorative",
         lambda: three.count("adec:decorative") == 1 and not any(
             "adec:decorative" in t for t in re.findall(r"<w:tbl>.*?</w:tbl>", three, re.S))),
        ("a table's caption is kept with it, so the table before doesn't take it on reading",
         lambda: 'TableCaption" /><w:keepNext' in three
         and re.search(r"<caption>(?:(?!</table>).)*Addresses used(?:(?!</table>).)*172\.20\.0\.5",
                       three_back, re.S)
         and not re.search(r"<caption>(?:(?!</table>).)*Layout, left", three_back, re.S)),
        ("a cell of a table in an aligned table's cell has one alignment, its own, as the schema allows",
         lambda: all(p.count("<w:jc ") <= 1 for p in re.findall(r"<w:pPr>.*?</w:pPr>", three, re.S))
         and '<w:jc w:val="right" />' in para_with(three, "inner right")
         and 'w:val="center"' not in para_with(three, "inner right")),
        ("what the Word files can't carry is reported, page by page",
         lambda: all(k in fidelity for k in ("word,three,layout-table",
                                              "word,three,uncaptioned-figure"))
         and "list-in-quotation" not in fidelity),
        # Pandoc's reader never puts a list in a quote; the Word target
        # indents a quote's list a quote step beyond its level, says so in a
        # document variable, and reading Word puts the list back.
        ("a list inside a quotation is indented inside it in Word, and read back it's in the quotation again",
         lambda: re.search(r'<w:ind w:left="1200" w:hanging="360" />(?:(?!</w:p>).)*sorting', three, re.S)
         and "TextbookImproverQuotedLists" in part("three.docx", "word/settings.xml")
         and re.search(r"<blockquote>\s*<p>Try these:</p>\s*<ul>\s*<li>\s*(?:<p>)?sorting", three_back)
         and re.search(r"<blockquote>\s*<ul>\s*<li>\s*<ul>\s*<li>\s*(?:<p>)?a list that opens", three_back)),
        ("read back, a table declared with a header row only has no header column, "
         "and the bookmark leaves no anchor", lambda: html_table_with(three_back, "172.20.0.5").count('<th scope="col"') == 2
         and 'scope="row"' not in html_table_with(three_back, "172.20.0.5") and "ColumnTitle" not in three_back
         and "Title_1" not in two_back),
        ("and the table has its header row and header column",
         lambda: '<th scope="col">' in two_back and '<th scope="row">Labor</th>' in two_back),
    ]


def case_title_heading(work):
    """A page's title heading is its own H1 in every output, shown once; a
    declared title that isn't one of its headings is shown above them; the
    EPUB's title page follows the book's structure (title_page: auto)."""
    said = {}

    def book(name, pages, targets, extra="", project=""):
        path = place(work, name)
        os.makedirs(path)
        for stem, text in pages:
            with open(place(path, stem + ".md"), "w", encoding="utf-8") as fh:
                fh.write(text)
        with open(place(path, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  title: The Book\n  identifier: org.example.%s\n"
                     "  language: en-US\n  contents:\n" % name
                     + "".join("    - %s\n" % stem for stem, _ in pages) + project)
        with open(place(path, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n" + targets + extra)
        result = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"], cwd=path,
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)
        said[name] = result.stdout + result.stderr
        return path

    def epub_files(path):
        found = glob.glob(place(path, "epub", "*.epub"))
        if not found:
            return {}
        with zipfile.ZipFile(found[0]) as z:
            return {n: z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".xhtml")}

    every = ("  html:\n    format: html\n  word:\n    format: docx\n"
             "  md:\n    format: markdown\n  epub:\n    format: epub3\n")
    one = book("one", [("first", "# First Chapter\n\nOpening.\n\n## A Section\n\nText.\n")], every)
    html = read(one, "html", "first.html") if exists(one, "html", "first.html") else ""
    markdown = read(one, "md", "first.md") if exists(one, "md", "first.md") else ""
    word_styles, core = [], ""
    if exists(one, "word", "first.docx"):
        with zipfile.ZipFile(place(one, "word", "first.docx")) as z:
            document = z.read("word/document.xml").decode("utf-8")
            core = z.read("docProps/core.xml").decode("utf-8")
        word_styles = re.findall(r'<w:pStyle w:val="([^"]+)"', document)
    one_epub = epub_files(one)
    two = book("two", [("a", "# Alpha\n\nText.\n"), ("b", "# Beta\n\nText.\n")],
               "  epub:\n    format: epub3\n")
    off = book("off", [("a", "# Alpha\n\nText.\n"), ("b", "# Beta\n\nText.\n")],
               "  epub:\n    format: epub3\n    title_page: \"off\"\n")
    report = book("report", [("report", "---\ntitle: A Short Report\n---\n\n# Background\n\n"
                                        "Text.\n\n# Method\n\nText.\n\n# Results\n\nText.\n")],
                  "  html:\n    format: html\n  epub:\n    format: epub3\n")
    report_html = read(report, "html", "report.html") if exists(report, "html", "report.html") else ""
    numbered = book("numbered", [("defs", "---\ntitle: Definitions\n---\n\n# 1.1 Definitions\n\nText.\n")],
                    "  html:\n    format: html\n")
    numbered_html = read(numbered, "html", "defs.html") if exists(numbered, "html", "defs.html") else ""
    kept = book("kept", [("defs", "---\ntitle: Definitions\n---\n\n# 1.1 Definitions\n\nText.\n")],
                "  html:\n    format: html\n", "defaults:\n  promote_h1_to_title: always\n")
    kept_html = read(kept, "html", "defs.html") if exists(kept, "html", "defs.html") else ""
    # A declared title that is the numbered heading, number and all, and one
    # shorter than its heading that keeps the number.
    same = book("same", [("defs", "---\ntitle: 1.1 Definitions\n---\n\n# 1.1 Definitions\n\nText.\n")],
                "  html:\n    format: html\n")
    same_html = read(same, "html", "defs.html") if exists(same, "html", "defs.html") else ""
    shorter = book("shorter", [("defs", "---\ntitle: 1.1 Definitions\n---\n\n"
                                        "# 1.1 Definitions and Notation\n\nText.\n")],
                   "  html:\n    format: html\n")
    shorter_html = read(shorter, "html", "defs.html") if exists(shorter, "html", "defs.html") else ""
    # A Word Title with a curly apostrophe over a heading with a straight one.
    quoted = book("quoted", [("cohen", "---\ntitle: Cohen\u2019s Standards\n---\n\n"
                                       "# 10.2 Cohen\\'s standards\n\nText.\n")],
                  "  html:\n    format: html\n")
    quoted_html = read(quoted, "html", "cohen.html") if exists(quoted, "html", "cohen.html") else ""
    # A numbered book whose page title is long enough for the writer to wrap.
    long_title = "A Chapter Title Long Enough That the HTML Writer Wraps It Across Two Lines"
    wrapped = book("wrapped", [("a", "# %s\n\nText.\n" % long_title), ("b", "# Beta\n\nText.\n")],
                   "  html:\n    format: html\n", project="  numbering: true\n")
    wrapped_html = " ".join(read(wrapped, "html", "a.html").split()) if exists(wrapped, "html", "a.html") else ""
    return [
        ("the HTML has the page's H1 in its body, with its id, and no title block",
         lambda: '<h1 id="first-chapter">First Chapter</h1>' in html
         and "title-block-header" not in html and "<title>First Chapter</title>" in html),
        ("the Word file has it as a Heading 1, not a Title paragraph, and the title in "
         "its properties", lambda: word_styles[:1] == ["Heading1"] and "Title" not in word_styles
         and "<dc:title>First Chapter</dc:title>" in core),
        ("the Markdown has it as a # heading, and the title in its metadata",
         lambda: "\n# First Chapter\n" in markdown and "title: First Chapter" in markdown),
        ("a one-page book's EPUB has no title page, and its one chapter's heading is the page's",
         lambda: one_epub and not any("title_page" in n for n in one_epub)
         and any(">First Chapter</h1>" in t for t in one_epub.values())),
        ("a book of two chapters has a title page; title_page off takes it away",
         lambda: any("title_page" in n for n in epub_files(two))
         and epub_files(off) and not any("title_page" in n for n in epub_files(off))),
        ("a declared title that isn't one of the page's headings is shown above them, "
         "and its EPUB, three chapters, has a title page",
         lambda: '<h1 class="title">A Short Report</h1>' in report_html
         and report_html.count("<h1") == 4
         and any("title_page" in n for n in epub_files(report))),
        ("the run says when a title stands without its heading's number, and "
         "always keeps the number", lambda: "without the number their heading" in said["numbered"]
         and "<title>1.1 Definitions</title>" in kept_html
         and "without the number their heading" not in said["kept"]),
        ("and says nothing of it when the title has the number, whether it's the heading or "
         "shorter", lambda: "<title>1.1 Definitions</title>" in same_html
         and "<title>1.1 Definitions</title>" in shorter_html
         and "without the number their heading" not in said["same"] + said["shorter"]),
        ("curly and straight apostrophes, and case, don't keep a heading from "
         "saying the title", lambda: quoted_html.count("<h1") == 1),
        ("a numbered book numbers the page's own heading, wrapped or not",
         lambda: ">1 " + long_title + "</h1>" in wrapped_html),
        ("an H1 that says the declared title with a number before it is the title "
         "heading, and the declared title stands",
         lambda: "<title>Definitions</title>" in numbered_html
         and numbered_html.count("<h1") == 1 and ">1.1 Definitions</h1>" in numbered_html),
    ]


def word_from_markdown(path, text, *metadata):
    """A Word file Pandoc writes from Markdown, with metadata given as -M,
    which its writer writes where it writes each: lang as the document's
    language, any other field a custom property."""
    command = ["pandoc", "-f", "markdown", "-t", "docx", "-o", path]
    for field in metadata:
        command += ["-M", field]
    started(command, input=text, text=True, check=True, capture_output=True)


def word_language(path):
    """A Word file's default language, its document defaults' w:lang."""
    if not os.path.exists(path):
        return ""
    with zipfile.ZipFile(path) as z:
        styles = z.read("word/styles.xml").decode("utf-8")
    defaults = re.search(r"<w:docDefaults>.*?</w:docDefaults>", styles, re.S)
    found = re.search(r"<w:lang\b[^>]*>", defaults.group(0)) if defaults else None
    return found.group(0) if found else ""


def root_language(text):
    """An HTML or XHTML file's root's lang, and xml:lang when it has one."""
    root = re.search(r"<html\b[^>]*>", text or "")
    if not root:
        return None
    found = dict(re.findall(r'\s((?:xml:)?lang)="([^"]*)"', root.group(0)))
    return found.get("lang"), found.get("xml:lang")


LANGUAGE_PAGES = {
    "deutsch.md": "---\ntitle: Deutsch\n---\n\nEin Satz in der Sprache des Buches.\n",
    "chapitre.md": "---\ntitle: Chapitre\nlang: fr\n---\n\nUne phrase en français.\n",
}


def case_page_languages(work):
    """Each page's language, decided once for every target: a row of
    languages.csv, else what its own file declares (a Word file's text, the
    language property OpenStax's Word files carry, a Markdown file's lang, a
    hand-written page's), else the book's, a file's that differs from the
    book's only in region the book's; what the book puts on a page in
    another language marked in the book's; the copies; and the report."""
    os.makedirs(place(work, "_pt"))
    for name, text in LANGUAGE_PAGES.items():
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    word_from_markdown(place(work, "espanol.docx"),
                       "# Español\n\nUn texto bastante largo en español.\n", "lang=es-ES")
    # As OpenStax's are: Pandoc's output, its language a custom property,
    # the document's language the reference document's US English.
    word_from_markdown(place(work, "funciones.docx"),
                       "# Funciones\n\nUna función asigna a cada entrada una salida.\n",
                       "company=OpenStax", "language=es")
    word_from_markdown(place(work, "osterreich.docx"),
                       "# Österreich\n\nEin Satz aus Wien.\n", "lang=de-AT")
    with open(place(work, "_pt", "about.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="it"><head><title>Chi siamo</title></head><body>'
                 "<h1>Chi siamo</h1><p>Un testo scritto a mano.</p></body></html>")
    # An HTML page that says it's in English, which a row corrects.
    with open(place(work, "seite.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html>\n<html lang="en"><head><title>Seite</title></head><body>'
                 "<h1>Seite</h1><p>Ein Absatz aus Zürich.</p></body></html>\n")
    with open(place(work, "languages.csv"), "w", encoding="utf-8") as fh:
        fh.write("source,language\nchapitre,fr-CA\nseite.html,de-CH\nnothing,it\n"
                 "broken,French\n")
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.languages\n  title: Sprachen\n"
                 "  language: de\n")
    first = convert(work, 'defaults:\n  footer: "A *footer*."\n'
                    "targets:\n  html:\n    format: html\n    header: \"A *banner*.\"\n"
                    "  md:\n    format: markdown\n  word:\n    format: docx\n"
                    "  epub:\n    format: epub3\n  src:\n    format: source\n",
                    project=False, fixtures=())
    pages = {stem: read(work, "html", stem + ".html") if exists(work, "html", stem + ".html")
             else "" for stem in ("deutsch", "chapitre", "espanol", "funciones", "osterreich")}
    sources = {stem: read(work, "md", stem + ".md") if exists(work, "md", stem + ".md") else ""
               for stem in ("deutsch", "chapitre", "espanol", "funciones", "osterreich")}
    epub = place(work, "epub", "org.example.languages.epub")
    chapters, package = {}, ""
    if os.path.exists(epub):
        with zipfile.ZipFile(epub) as z:
            for name in z.namelist():
                text = z.read(name).decode("utf-8", "replace")
                if name.endswith(".opf"):
                    package = text
                found = re.search(r'<section id="page-([^"]+)"', text)
                if "/text/ch" in name and found:
                    chapters[found.group(1)] = text
    validated = epubcheck(epub)
    drafted, drafted_marked = [], False
    if exists(work, "languages-new.csv"):
        with open(place(work, "languages-new.csv"), encoding="utf-8-sig", newline="") as fh:
            drafted = list(csv.reader(fh))
        with open(place(work, "languages-new.csv"), "rb") as fh:
            drafted_marked = fh.read(3) == b"\xef\xbb\xbf"
    said = first.stdout + first.stderr
    # A person adopts the drafted rows as they stand.
    with open(place(work, "languages.csv"), "a", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows(drafted[1:])
    second = convert(work, project=False, fixtures=())
    again = second.stdout + second.stderr
    footer = re.compile(r'<footer lang="de"( xml:lang="de")?>\s*<p>A <em>footer</em>')

    def chapter(stem):
        return chapters.get(stem, "")
    return [
        ("the book converts", lambda: first.returncode == 0 and all(pages.values())),
        ("each page is in its language: a row's, else its file's, a Word file's text's, "
         "OpenStax's property's, or a Markdown file's lang, else the book's; a file's in "
         "another region of the book's language is the book's",
         lambda: [root_language(pages[s])[0] for s in ("deutsch", "chapitre", "espanol",
                                                        "funciones", "osterreich")]
         == ["de", "fr-CA", "es-ES", "es", "de"]),
        ("a page in another language has the book's banner and footer marked in the book's, "
         "a page in the book's language not",
         lambda: '<header lang="de">' in pages["espanol"] and footer.search(pages["espanol"])
         and "<header>" in pages["deutsch"] and "<footer>" in pages["deutsch"]),
        ("a Markdown target's file says its page's language, unless it's the book's and the "
         "source said none",
         lambda: "lang: fr-CA" in sources["chapitre"] and "lang: es-ES" in sources["espanol"]
         and "lang: es" in sources["funciones"]
         and "lang:" not in sources["deutsch"] and "lang:" not in sources["osterreich"]),
        ("a Word target's file has its page's language as its default, the book's where the "
         "page is in it, not the reference document's US English",
         lambda: 'w:val="es-ES"' in word_language(place(work, "word", "espanol.docx"))
         and 'w:val="es"' in word_language(place(work, "word", "funciones.docx"))
         and 'w:val="de"' in word_language(place(work, "word", "deutsch.docx"))
         and 'w:val="fr-CA"' in word_language(place(work, "word", "chapitre.docx"))),
        ("the EPUB is in the book's language, and each chapter file of a page in another "
         "says so on its root, a hand-written page's its own, the footer the book's",
         lambda: "<dc:language>de</dc:language>" in package
         and [root_language(chapter(s)) for s in ("deutsch", "chapitre", "espanol", "about")]
         == [("de", "de"), ("fr-CA", "fr-CA"), ("es-ES", "es-ES"), ("it", "it")]
         and footer.search(chapter("espanol")) and "<footer>" in chapter("deutsch")),
        ("and epubcheck agrees", lambda: validated == [] if validated is not None else True),
        ("an HTML page a row gives another region of the book's language is in it, and so is "
         "its copy, in place of the language it said",
         lambda: root_language(read(work, "html", "seite.html"))[0] == "de-CH"
         and '<html lang="de-CH">' in read(work, "src", "seite.html")
         and "seite" not in said.split("NOTE:", 1)[-1].split("\n", 1)[0]),
        ("a copy is given its row's language in place of its own, and OpenStax's property's "
         "in place of the US English its marks say; one in its own keeps it, and one that "
         "says none gets the book's",
         lambda: 'w:val="es"' in word_language(place(work, "src", "funciones.docx"))
         and 'w:val="en-US"' not in word_language(place(work, "src", "funciones.docx"))
         and 'w:val="es-ES"' in word_language(place(work, "src", "espanol.docx"))
         and 'w:val="de-AT"' in word_language(place(work, "src", "osterreich.docx"))
         and "lang: fr-CA" in read(work, "src", "chapitre.md")
         and "lang: fr\n" not in read(work, "src", "chapitre.md")
         and "lang: de" in read(work, "src", "deutsch.md")),
        ("the run names each page in another language and where its language came from, "
         "and the book as a whole in what the run makes of it, an EPUB and a cartridge",
         lambda: "4 pages are in a different language than the book (de)" in said
         and "chapitre in fr-CA (languages.csv)" in said and "espanol in es-ES (its file)" in said
         and "funciones in es (its producer's property)" in said
         and "about in it (its file)" in said
         and "Every output marks each in its own language; the book as a whole, in its "
             "EPUB and its cartridge, stays de." in said),
        ("languages-new.csv drafts a row for each one a file put there that the sidecar has "
         "none for, saying where it was found",
         lambda: drafted[0] == ["source", "language", "found", "drafted-by", "reviewed"]
         and sorted(r[:2] + r[3:] for r in drafted[1:])
         == [["about", "it", "TI", ""], ["espanol", "es-ES", "TI", ""],
             ["funciones", "es", "TI", ""]]
         and any(r[0] == "funciones" and "OpenStax" in r[2] for r in drafted)
         and any(r[0] == "about" and r[2] == "_pt/about.html: its lang" for r in drafted)),
        ("a row naming no page, and a row whose language isn't a tag, are warned about",
         lambda: "row(s) name no page of the book (nothing)" in said
         and "the row for broken gives 'French', which isn't a language tag" in said),
        ("languages-new.csv starts with a byte-order mark, for Excel", lambda: drafted_marked),
        ("adopted, the rows leave no draft, and are said to be drafted and not yet reviewed",
         lambda: second.returncode == 0 and not exists(work, "languages-new.csv")
         and "languages.csv 3" in again),
    ]


LISTED_LANGUAGES = {
    "deutsch.md": "---\ntitle: Deutsch\n---\n\nEin Satz.[^1]\n\n[^1]: Eine Anmerkung.\n",
    "chapitre.md": "---\ntitle: Chapitre\nlang: fr\n---\n\nUne phrase.[^1]\n\n"
                   "[^1]: Une note.\n",
}


def case_listed_languages(work):
    """A contents listing's entry for a page in another language than the
    book's is in the page's, lang on its link (and xml:lang in an EPUB):
    the contents page, the menu and the pager, the EPUB's contents and its
    navigation; and so is the page's notes' group heading on the Notes
    page, and each of its notes moved there."""
    os.makedirs(work)
    for name, text in LISTED_LANGUAGES.items():
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.listed\n  title: Aufgelistet\n"
                 "  language: de\n  contents:\n    - generate: toc\n      title: Inhalt\n"
                 "    - deutsch\n    - chapitre\n")
    result = convert(work, "defaults:\n  notes:\n    placement: book\n"
                     "targets:\n  html:\n    format: html\n    menu: \"on\"\n"
                     "  epub:\n    format: epub3\n", project=False, fixtures=())
    html_pages = {stem: read(work, "html", stem + ".html") if exists(work, "html", stem + ".html")
                  else "" for stem in ("toc", "deutsch", "chapitre", "notes")}
    epub = place(work, "epub", "org.example.listed.epub")
    parts = {}
    if os.path.exists(epub):
        with zipfile.ZipFile(epub) as z:
            parts = {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()
                     if n.endswith(".xhtml")}
    nav = next((t for n, t in parts.items() if n.endswith("nav.xhtml")), "")
    contents = next((t for t in parts.values() if 'id="page-toc"' in t), "")
    notes = next((t for t in parts.values() if 'id="page-notes"' in t), "")
    validated = epubcheck(epub)
    french = re.compile(r'<a href="chapitre\.html"(?: aria-current="page")? lang="fr">Chapitre</a>')
    german = re.compile(r'<a href="deutsch\.html"(?: aria-current="page")?>Deutsch</a>')
    toc = re.search(r'<nav\b[^>]*epub:type="toc".*?</nav>', nav, re.S)
    toc = toc.group(0) if toc else ""
    return [
        ("the book converts", lambda: result.returncode == 0 and all(html_pages.values())),
        ("the contents page's entry for a page in another language is in the page's, the "
         "book's page's in none of its own",
         lambda: french.search(html_pages["toc"]) and german.search(html_pages["toc"])),
        ("and so are the menu's on each page and the pager's link to the page",
         lambda: all(french.search(html_pages[s]) and german.search(html_pages[s])
                     for s in ("deutsch", "chapitre"))
         and re.search(r'rel="next" href="chapitre\.html">Next: <span lang="fr">Chapitre</span>',
                       html_pages["deutsch"])),
        ("on the Notes page, the page's group heading and its note are in its language, the "
         "book's page's in the Notes page's",
         lambda: re.search(r'<h2 class="footnotes-title" lang="fr">Chapitre</h2>',
                           html_pages["notes"])
         and re.search(r'<li id="g\d+-fn1" value="1" lang="fr">\s*<p>Une note', html_pages["notes"])
         and re.search(r'<h2 class="footnotes-title">Deutsch</h2>', html_pages["notes"])
         and re.search(r'<li id="g\d+-fn1" value="1">\s*<p>Eine Anmerkung', html_pages["notes"])),
        ("the EPUB's contents and its navigation mark the page's entry in its language, lang "
         "and xml:lang, and its Notes chapter the page's heading and note",
         lambda: re.search(r'<a href="ch\d+\.xhtml#page-chapitre" lang="fr" xml:lang="fr">'
                           r'Chapitre</a>', contents)
         and re.search(r'<a href="text/ch\d+\.xhtml#page-chapitre" lang="fr" xml:lang="fr">'
                       r'Chapitre</a>', toc)
         and re.search(r'<a href="text/ch\d+\.xhtml#page-deutsch">Deutsch</a>', toc)
         and re.search(r'<h2 class="footnotes-title" lang="fr" xml:lang="fr">Chapitre</h2>',
                       notes)
         and re.search(r'<aside[^>]*id="g\d+-fn1" lang="fr" xml:lang="fr">', notes)),
        ("and epubcheck agrees", lambda: validated == [] if validated is not None else True),
    ]


def case_merged_languages(work):
    """A file merge: groups makes of pages in two languages: in the book's,
    each page in another a div in its own, in a Markdown file and a Word
    file alike; and one made of pages in one other language is in it."""
    os.makedirs(work)
    for name, text in dict(LANGUAGE_PAGES, **{
            "page.md": "---\ntitle: Page\nlang: fr\n---\n\nEncore une phrase.\n"}).items():
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.merged\n  title: Gemischt\n"
                 "  language: de\n  contents:\n    - title: Gemischt\n"
                 "      items: [deutsch, chapitre]\n    - title: Ganz\n      items: [page]\n")
    result = convert(work, "targets:\n  md:\n    format: markdown\n    merge: groups\n"
                     "  word:\n    format: docx\n    merge: groups\n", project=False, fixtures=())
    mixed = read(work, "md", "Gemischt.md") if exists(work, "md", "Gemischt.md") else ""
    # A group whose pages are all one source's file is named for it.
    whole = read(work, "md", "page.md") if exists(work, "md", "page.md") else ""
    word = place(work, "word", "Gemischt.docx")
    runs = ""
    if os.path.exists(word):
        with zipfile.ZipFile(word) as z:
            runs = z.read("word/document.xml").decode("utf-8")
    return [
        ("the book merges", lambda: result.returncode == 0 and mixed and whole),
        ("a Markdown file of pages in two languages says none, the book's, and its page in "
         "another is a div in its own",
         lambda: "lang:" not in mixed.split("\n---", 1)[0]
         and re.search(r'::: \{lang="fr"\}\s*\n## Chapitre', mixed)
         and "Ein Satz" not in mixed.split('lang="fr"', 1)[1]),
        ("and a Word file's default is the book's, the page in another in its own",
         lambda: 'w:val="de"' in word_language(word)
         and re.search(r'<w:lang w:val="fr"\s*/>.*Une phrase', runs, re.S)),
        ("a file of pages in one other language is in it",
         lambda: "lang: fr" in whole and ":::" not in whole
         and 'w:val="fr"' in word_language(place(work, "word", "page.docx"))),
    ]


def case_variant_languages(work):
    """A target's variant of a page is the page, in its language; a page
    only a variant gives is in its own."""
    os.makedirs(work)
    for name, text in (("deutsch.md", LANGUAGE_PAGES["deutsch.md"]),
                       ("deutsch.print.md", "---\ntitle: Deutsch\nlang: fr\n---\n\nGedruckt.\n"),
                       ("nur.print.md", "---\ntitle: Nur\nlang: it\n---\n\nSolo stampato.\n")):
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.variants\n  title: Varianten\n"
                 "  language: de\n")
    result = convert(work, "targets:\n  html:\n    format: html\n  print:\n    format: html\n",
                     project=False, fixtures=())

    def lang(*parts):
        return root_language(read(work, *parts))[0] if exists(work, *parts) else None
    return [
        ("the book converts", lambda: result.returncode == 0),
        ("a variant of a page is the page, in the page's language",
         lambda: lang("html", "deutsch.html") == "de" and lang("print", "deutsch.html") == "de"
         and "Gedruckt" in read(work, "print", "deutsch.html")),
        ("a page only a variant gives is in its own, and the run names it",
         lambda: lang("print", "nur.html") == "it"
         and "nur in it (its file)" in result.stdout + result.stderr),
    ]


def case_review_columns(work):
    """Every report a person fills in has Drafted by and Reviewed columns;
    the table-header guesses are drafted by TI; a sidecar value drafted
    and not reviewed is used, and the run counts it."""
    import struct
    import zlib

    def png(path):
        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
        raw = b"".join(b"\x00" + b"\xff\x00\x00" * 4 for _ in range(4))
        with open(path, "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    os.makedirs(work)
    png(place(work, "one.png"))
    png(place(work, "two.png"))
    with open(place(work, "page.md"), "w", encoding="utf-8") as fh:
        fh.write("# Page\n\n![](one.png)\n\n![](two.png)\n\n"
                 "| Country | GDP |\n|---|---|\n| Brazil | 3,153 |\n| Canada | 1,827 |\n\n"
                 "See <https://example.org/a-page>.\n")
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: Review\n  identifier: org.example.review\n"
                 "  language: en-US\n  contents:\n    - page\n    - tables\n")
    # A Word file's tables, which the header pre-pass guesses at.
    shutil.copy(os.path.join(FIXTURES, "tables.docx"), work)
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")

    def run():
        return started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"], cwd=work,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def header(name):
        path = place(work, name)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8-sig", newline="") as fh:
            return next(csv.reader(fh), [])

    run()
    headers = {name: header(name) for name in ("image-alt-missing.csv", "table-captions-missing.csv",
                                               "table-headers-new.csv", "bare-links-new.csv")}
    guessed = []
    if os.path.exists(place(work, "table-headers-new.csv")):
        with open(place(work, "table-headers-new.csv"), encoding="utf-8-sig", newline="") as fh:
            guessed = list(csv.DictReader(fh))
    missing = []
    if os.path.exists(place(work, "image-alt-missing.csv")):
        with open(place(work, "image-alt-missing.csv"), encoding="utf-8-sig", newline="") as fh:
            missing = [r for r in csv.reader(fh)][1:]
    # One description drafted by a model and not reviewed, one reviewed.
    with open(place(work, "image-alt.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(headers.get("image-alt-missing.csv") or ["Image", "Alt"])
        for row, (alt, reviewed) in zip(missing, (("A red square", ""), ("Another red square", "RS"))):
            w.writerow([row[0], alt, row[2], row[3], row[4], "claude-sonnet-5-5", reviewed])
    second = run()
    said = second.stdout + second.stderr
    page = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    return [
        ("each report a person fills in ends with Drafted by and Reviewed",
         lambda: all(h[-2:] == ["Drafted by", "Reviewed"] for name, h in headers.items()
                     if name != "table-headers-new.csv" and h)
         and headers["image-alt-missing.csv"] and headers["bare-links-new.csv"]
         and missing and all(len(r) == len(headers["image-alt-missing.csv"]) for r in missing)
         and headers["table-headers-new.csv"][-2:] == ["drafted-by", "reviewed"]),
        ("a table-header guess is drafted by TI and not reviewed",
         lambda: guessed and all(r["drafted-by"] == "TI" and r["reviewed"] == "" for r in guessed if r["headers"])),
        ("a drafted value is used, reviewed or not, and the run counts the one not reviewed",
         lambda: len(missing) == 2 and 'alt="A red square"' in page and 'alt="Another red square"' in page
         and "1 value(s) in the sidecars were drafted" in said and "image-alt.csv 1" in said),
    ]


def case_excel_sidecars(work):
    """A book's reports open in Excel as UTF-8, and its sidecars as Excel
    saves them read as written. Excel opens a CSV as UTF-8 when it starts
    with a byte-order mark, and its "CSV UTF-8" writes one; a person who
    adds rows by appending a report to a sidecar, its header row and all,
    or a file saved without a header, leaves one partway through. The
    reports had no mark; a header row after one was a row, which
    table-headers.py warned of and set aside as matching no table and the
    run named a row of bare-links.csv matching no bare link; and a row
    after one applied to nothing. And a sidecar that isn't UTF-8, as
    Excel's plain "CSV" saves one, is rewritten as UTF-8 before anything
    is converted, read in the code page Excel saved it in, Windows Excel's
    or Excel for Mac's, where its characters were U+FFFD on the pages and
    the run stopped later with a traceback; one that reads in neither
    stops the run. One in UTF-8 without the mark, as a text editor saves
    one, is given the mark, which Excel needs to open it as UTF-8, and so
    is one of ASCII alone, so that every sidecar has it. One the run can't
    rewrite, read-only here, which a run as root leaves as it is too, is
    read in its code page all the same, the filter reading a copy in UTF-8,
    where it had stopped the run; and a pipe where a sidecar would be is
    gone without, and never opened, which would wait for a writer."""
    import io
    os.makedirs(work)
    solid_png(place(work, "one.png"), 4, 4, (255, 0, 0))
    solid_png(place(work, "two.png"), 4, 4, (0, 0, 255))
    with open(place(work, "page.md"), "w", encoding="utf-8") as fh:
        fh.write("# Page\n\n![](one.png)\n\n![](two.png)\n\n"
                 "| Country | GDP |\n|---|---|\n| Brazil | 3,153 |\n| Canada | 1,827 |\n\n"
                 "See <https://example.org/a-page> and <https://example.org/another>.\n")
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: Marks\n  identifier: org.example.marks\n"
                 "  language: en-US\n  contents:\n    - page\n    - tables\n")
    shutil.copy(os.path.join(FIXTURES, "tables.docx"), work)
    with open(place(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")

    def run():
        done = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                              cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return done.stdout + done.stderr

    def reports():
        folder = os.path.dirname(place(work, "output-check.csv"))
        return sorted(n for n in os.listdir(folder) if n.endswith(".csv"))

    def marked(name):
        with open(place(work, name), "rb") as fh:
            data = fh.read()
        return data.startswith(b"\xef\xbb\xbf") and not data[3:].startswith(b"\xef\xbb\xbf")

    def rows(name):
        with open(place(work, name), encoding="utf-8-sig", newline="") as fh:
            return list(csv.reader(fh))

    def line(row):
        out = io.StringIO()
        csv.writer(out, lineterminator="\r\n").writerow(row)
        return out.getvalue()

    def sidecar(name, report, fill):
        """A report's first row filled in and saved from Excel as CSV
        UTF-8, its mark first; then the report appended whole, its header
        row after a mark of its own, with the rows but the last, which for
        a report of two rows is none; then the last appended from a file
        Excel saved without a header, after a mark of its own."""
        found = rows(report)
        filled = [fill(row) for row in found[1:]]
        with open(place(work, name), "w", encoding="utf-8", newline="") as fh:
            fh.write("\ufeff" + line(found[0]) + line(filled[0])
                     + "\ufeff" + line(found[0]) + "".join(map(line, filled[1:-1]))
                     + "\ufeff" + line(filled[-1]))

    run()
    first = {name: marked(name) for name in reports()}
    alts = {"one.png": "A red square", "two.png": "A blue square"}
    sidecar("image-alt.csv", "image-alt-missing.csv",
            lambda r: [r[0], alts.get(r[0], ""), r[2], r[3], r[4], "claude", ""])
    sidecar("table-captions.csv", "table-captions-missing.csv",
            lambda r: [r[0], "Described " + r[0].replace("#", " "), r[2], r[3], "claude", ""])
    sidecar("table-headers.csv", "table-headers-new.csv", lambda r: r)
    sidecar("bare-links.csv", "bare-links-new.csv",
            lambda r: [r[0], "", "A page to read", r[3], r[4], "claude", ""])
    said = run()
    said_reports = reports()
    page = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    tables = read(work, "html", "tables.html") if exists(work, "html", "tables.html") else ""
    # As Excel's plain "CSV" saves the sidecar in the US: Windows-1252.
    with open(place(work, "image-alt.csv"), "w", encoding="cp1252", newline="") as fh:
        fh.write("Image,Alt,Source,Reason,CurrentAlt,Drafted by,Reviewed\r\n"
                 "one.png,A red square,page,missing,,claude,\r\n"
                 "two.png,A blue square \u2013 smaller,page,missing,,claude,\r\n")
    rewritten = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                               cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    rewritten_page = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    # As Excel for Mac's plain "CSV" saves it: Mac OS Roman, its lines
    # ending with CR LF.
    with open(place(work, "image-alt.csv"), "w", encoding="mac_roman", newline="") as fh:
        fh.write("Image,Alt\r\none.png,A red square\r\n"
                 "two.png,The square\u2019s blue \u2013 smaller\r\n")
    mac = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                         cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    mac_page = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    # And as a text editor saves it: UTF-8 without the mark, which the run
    # gives it, as Excel needs to open it as UTF-8, and nothing else.
    editor = ("Image,Alt\none.png,A red square\ntwo.png,The square\u2019s blue \u2013 smaller\n"
              .encode("utf-8"))
    with open(place(work, "image-alt.csv"), "wb") as fh:
        fh.write(editor)
    beside_before = sorted(n for n in os.listdir(work) if n.lstrip(".").startswith("image-alt.csv"))
    unmarked = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                              cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    unmarked_page = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    beside_after = sorted(n for n in os.listdir(work) if n.lstrip(".").startswith("image-alt.csv"))
    with open(place(work, "image-alt.csv"), "rb") as fh:
        editor_now = fh.read()
    # And as "CSV (MS-DOS)" saves Müller: a byte Windows-1252 has no
    # character for, and a capital Mac OS Roman reads inside a word.
    with open(place(work, "image-alt.csv"), "wb") as fh:
        fh.write(b"Image,Alt\r\none.png,A red square\r\ntwo.png,M\x81ller's blue square\r\n")
    built = os.path.getmtime(place(work, "html", "page.html")) \
        if exists(work, "html", "page.html") else None
    stopped = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                             cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    stopped_built = os.path.getmtime(place(work, "html", "page.html")) \
        if exists(work, "html", "page.html") else None
    # Every sidecar is given the mark, one of ASCII alone too, which Excel
    # reads the same either way, whether the run reads it or not.
    ascii_titles = b"Slide,Title\ndeck/slide-256,One\n"
    with open(place(work, "slide-titles.csv"), "wb") as fh:
        fh.write(ascii_titles)
    # Sidecars the run can't rewrite, read-only here, which a run as root
    # leaves as they are too, each as Excel's plain "CSV" saves it, in
    # Windows-1252: read in it all the same, the filter reading a copy in
    # UTF-8, and left as they are. And a pipe where a sidecar would be,
    # which reading would wait on: gone without, said to be.
    # The table-headers sidecar as the run left it, its preview of a table
    # given a dash; and an alt text longer than the filter's limit, which
    # the filter's warning names image-alt.csv for, not the copy it reads.
    headers_rows = [[c.lstrip("\ufeff") for c in row] for row in rows("table-headers.csv")]
    preview = headers_rows[0].index("preview")
    headers_rows[1][preview] += " \u2013 a table"
    long_alt = "A red square " + "\u2013 red " * 20
    kept = {"image-alt.csv": "Image,Alt\r\none.png,%s\r\n"
                             "two.png,A blue square \u2013 smaller\r\n" % long_alt,
            "table-headers.csv": "".join(map(line, headers_rows)),
            "table-captions.csv": "Label,Description\r\npage#table-1,Described \u2013 page\r\n",
            "bare-links.csv": "URL,Replacement,Title\r\nhttps://example.org/a-page,,Read \u2013 "
                              "a page\r\nhttps://example.org/another,,Read \u2013 a page\r\n"}
    for name, content in kept.items():
        os.chmod(place(work, name), 0o644)
        with open(place(work, name), "w", encoding="cp1252", newline="") as fh:
            fh.write(content)
        os.chmod(place(work, name), 0o444)
    os.mkfifo(place(work, "languages.csv"))
    # And a link to a file that isn't there, which the run goes on without.
    os.symlink(place(work, "gone.csv"), place(work, "reading-order.csv"))
    kept_before = {name: open(place(work, name), "rb").read() for name in kept}

    def beside_them():
        return sorted(n for n in os.listdir(work)
                      if any(n.lstrip(".").startswith(name) and n != name for name in kept))
    beside_kept = beside_them()
    left = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                          cwd=work, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          timeout=1200)
    left_page = read(work, "html", "page.html") if exists(work, "html", "page.html") else ""
    kept_after = {name: open(place(work, name), "rb").read() for name in kept}
    beside_left = beside_them()
    with open(place(work, "slide-titles.csv"), "rb") as fh:
        titles_now = fh.read()
    for name in kept:
        os.chmod(place(work, name), 0o644)
    os.remove(place(work, "languages.csv"))
    os.remove(place(work, "reading-order.csv"))
    return [
        ("every report starts with one byte-order mark",
         lambda: {"image-alt-missing.csv", "table-captions-missing.csv", "table-headers-new.csv",
                  "table-headers-report.csv", "bare-links-new.csv", "output-check.csv"}
         <= set(first) and all(first.values())),
        ("every row of the sidecars applies, a row after a mark as much as the first",
         lambda: 'alt="A red square"' in page and 'alt="A blue square"' in page
         and "<caption>Described page table-1" in page
         and "Table 1.1 Described Table 1.1" in tables and "Table 1.2 Described Table 1.2" in tables
         and page.count('title="A page to read"') == 2),
        ("and no header row is read as a row",
         lambda: "not one this version understands" not in said
         and "match no table" not in said and "match no bare link" not in said
         and not exists(work, "table-headers-unmatched.csv")
         and not exists(work, "table-headers-sample.csv")),
        ("the run counts each drafted value, and no report asks for one again",
         lambda: "9 value(s) in the sidecars were drafted" in said
         and "image-alt.csv 2, table-captions.csv 3, table-headers.csv 2, bare-links.csv 2" in said
         and not {"image-alt-missing.csv", "table-captions-missing.csv", "table-headers-new.csv",
                  "bare-links-new.csv"} & set(said_reports)),
        ("a sidecar Excel saved as plain CSV, in Windows-1252, is rewritten as UTF-8 before "
         "anything is converted, the file as it was kept beside it, and read as written",
         lambda: rewritten.returncode == 0 and "Traceback" not in rewritten.stderr
         and "image-alt.csv wasn't UTF-8: 1 line(s) of it are read as Windows-1252"
         in rewritten.stdout + rewritten.stderr
         and 'alt="A blue square &#x2013; smaller"' in rewritten_page
         and exists(work, "image-alt.csv.windows-1252")),
        ("and one Excel for Mac saved, in Mac OS Roman, is read so",
         lambda: mac.returncode == 0
         and "image-alt.csv wasn't UTF-8: 1 line(s) of it are read as Mac OS Roman"
         in mac.stdout + mac.stderr
         and 'alt="The square&#x2019;s blue &#x2013; smaller"' in mac_page
         and exists(work, "image-alt.csv.mac-roman")),
        ("and one a text editor saved, UTF-8 without the mark, is given the mark Excel needs, the "
         "run saying so, and nothing else in it changes, no copy kept beside it",
         lambda: unmarked.returncode == 0
         and "image-alt.csv had no byte-order mark, which Excel needs to open it as UTF-8"
         in unmarked.stdout + unmarked.stderr
         and editor_now == b"\xef\xbb\xbf" + editor
         and 'alt="The square&#x2019;s blue &#x2013; smaller"' in unmarked_page
         and beside_after == beside_before),
        ("one that reads as neither stops the run before anything is converted, naming its "
         "line and how to save it",
         lambda: stopped.returncode != 0 and "Traceback" not in stopped.stderr
         and "image-alt.csv isn't UTF-8, and doesn't read as Windows-1252 (line 3 has byte 0x81"
         in stopped.stdout + stopped.stderr
         and "CSV UTF-8 (Comma delimited)" in stopped.stdout + stopped.stderr
         and built is not None and stopped_built == built),
        ("one the run can't rewrite, read-only here, is read in its code page all the same, the "
         "run saying so and why, the filter reading it too, and left as it is, nothing beside it",
         lambda: left.returncode == 0 and "Traceback" not in left.stderr
         and all("%s isn't UTF-8: %d line(s) of it are read as Windows-1252" % (name, n)
                 in left.stdout + left.stderr for name, n in
                 (("image-alt.csv", 2), ("table-captions.csv", 1), ("bare-links.csv", 2),
                  ("table-headers.csv", 1)))
         and (left.stdout + left.stderr).count("but it can't be rewritten as UTF-8: it's "
                                               "read-only") == 4
         and 'alt="A blue square &#x2013; smaller"' in left_page
         and "Described &#x2013; page" in left_page
         and left_page.count('title="Read &#x2013; a page"') == 2
         and kept_after == kept_before and beside_left == beside_kept),
        ("the table-headers pre-pass, which convert.py runs, doesn't say so again, and the "
         "filter names image-alt.csv where it warns of an alt text, not the copy it read",
         lambda: "table-headers: " not in "".join(
             l for l in (left.stdout + left.stderr).split("\n") if "UTF-8" in l)
         and re.search(r"alt text from \S*image-alt\.csv is \d+ characters",
                       left.stdout + left.stderr) is not None
         and "sidecar-" not in left.stdout + left.stderr),
        ("a pipe where a sidecar would be is gone without, said to be, and never read",
         lambda: "languages.csv isn't a file but a pipe or a device, so this run goes on "
         "without it" in left.stdout + left.stderr),
        ("and so is a link to a file that isn't there",
         lambda: "reading-order.csv is a link to %s, which isn't there, so this run goes on "
         "without it" % os.path.relpath(place(work, "gone.csv"), work)
         in left.stdout + left.stderr),
        ("and one of ASCII alone is given the mark too, the run saying so",
         lambda: "slide-titles.csv had no byte-order mark: one is added" in left.stdout + left.stderr
         and titles_now == b"\xef\xbb\xbf" + ascii_titles),
    ]


def case_sidecar_said_once(work):
    """A sidecar the run can't rewrite as UTF-8, read-only here, which a run
    as root leaves as it is too, is read as written by every part that
    reads it, and said so once: split-pages.py, which convert.py runs, and
    reads page-names.csv too, doesn't say again what convert.py said
    (--sidecar-checked)."""
    os.makedirs(work)
    with open(place(work, "econ.md"), "w", encoding="utf-8") as fh:
        fh.write("# Economics\n\nOpening.\n\n## Caf\u00e9 Economics\n\nText.\n\n"
                 "## Costs\n\nMore text.\n")
    names = place(work, "page-names.csv")
    names_bytes = ("source,parents,heading,position,name\r\n"
                   "econ,,Caf\u00e9 Economics,,cafe-econ\r\n").encode("cp1252")
    with open(names, "wb") as fh:
        fh.write(names_bytes)
    os.chmod(names, 0o444)
    result = convert(work, "defaults:\n  pages:\n    split_level: 2\n"
                           "targets:\n  html:\n    format: html\n", fixtures=())
    names = place(work, "page-names.csv")   # where the laid-out book has it
    with open(names, "rb") as fh:
        left = fh.read()
    os.chmod(names, 0o644)
    said = result.stdout + result.stderr
    return [
        ("the split names the piece as the sidecar does, read in its code page, and the "
         "sidecar is left as it is",
         lambda: result.returncode == 0 and exists(work, "html", "cafe-econ.html")
         and left == names_bytes),
        ("and the run says so once",
         lambda: said.count("page-names.csv isn't UTF-8: 1 line(s) of it are read as "
                            "Windows-1252") == 1
         and "it can't be rewritten as UTF-8: it's read-only" in said),
    ]


QUOTED_LISTS = """# Quotes

> - opens with a list
> - second
>
> Then a paragraph.

Between.

> A paragraph, then a list that ends the quote:
>
> 1. one
> 2. two

> A different quote right after.

Between again.

> Outer paragraph.
>
> > Inner paragraph.
> >
> > - inner list
> > - inner second
> >
> > Inner after.
>
> Outer after.

A plain list, outside any quote:

- plain one
- plain two

> Quoted list with a nested list:
>
> - top
>     - nested
> - top two
>
> End.

> A loose list, whose items are paragraphs:
>
> - loose one
>
> - loose two
>
> After it.

A list outside any quote, one of whose items holds a quote:

- item one

    > A quote inside the item.
    >
    > Its second paragraph.

- item two

- An item holding a quote of a paragraph and code:

    > Load it from a file:
    >
    > ```
    > include csv
    > ```

- And one holding a quote with a quote inside it:

    > Exercise
    >
    > > Why does rec work here but not above?
    >
    > Back in the outer quote.

- And one holding a quote of code alone:

    > ```
    > include gdrive-sheets
    > ```

> A list in a quote, whose item holds code of its own, not quoted again:
>
> - an item
>
>     ```
>     acct1
>     ```
>
> - another

> A quote whose inner quote holds a list and nothing else:
>
> > - first in the inner quote
> > - second

> Code in a quote in a quote, at two depths:
>
> > Inner paragraph.
> >
> > ```
> > depth two
> > ```
> >
> > > ```
> > > depth three
> > > ```

Code with a language, alone and in a quote:

```python
x = 1
```

> ```python
> y = 2
> ```
"""


# Figures in a list's items, the second its item's last block.
# What else a list item holds that Pandoc 3.13's reader ends a list at: a
# note, a table with its caption, and a rule; and in a page of HTML, a
# figure of two pictures, which the writer writes as a table, and a list
# in a table's cell.
ITEMS_HOLDING = """# Items holding more

1. An item with a note.

   Its second paragraph, with a note.[^1]

   Its third paragraph.

2. An item with a captioned table.

   | a | b |
   |---|---|
   | 1 | 2 |

   : A caption.

   After the table.

3. An item with a rule.

   ---

   > A quote after the rule.

   After the quote.

4. The last item.

[^1]: The note's text.
"""
ITEMS_HOLDING_HTML = (
    '<!DOCTYPE html>\n<html lang="en"><head><title>Pictures</title></head><body>\n'
    "<h1>Pictures</h1>\n<ol>\n<li><p>An item with two pictures.</p>"
    '<figure><img src="square.png" alt="Left"> <img src="square.png" alt="Right">'
    "<figcaption>Two pictures in one figure.</figcaption></figure>"
    "<p>After the two pictures.</p></li>\n<li><p>The last item.</p></li>\n</ol>\n"
    "<table><tr><th>Steps</th></tr><tr><td><ol><li><p>Open the file.</p>"
    "<p>It is in your folder.</p></li><li><p>Save it.</p></li></ol></td></tr></table>\n"
    # Parts that each open with an anchor before a list, as OpenStax's
    # solutions are written; and a figure outside any list whose picture has
    # an id nothing links to, between two lists each holding a figure.
    '<ol type="a"><li><div id="part-a"></div><ul><li>k = 70</li><li>n = 29</li></ul>'
    "<p>Text for part a.</p></li>"
    '<li><div id="part-b"></div><ul><li>k = 83</li><li>n = 30</li></ul>'
    "<p>Text for part b.</p></li></ol>\n"
    '<ol><li><p>Item A.</p><figure><img src="square.png" alt="One">'
    "<figcaption>Held figure one.</figcaption></figure><p>After held figure one.</p></li></ol>\n"
    '<figure><img id="unlinked" src="square.png" alt="Two"><figcaption>An outside figure.'
    "</figcaption></figure>\n"
    '<ul><li><p>Item B.</p><figure><img src="square.png" alt="Three"><figcaption>Held figure two.'
    "</figcaption></figure><p>After held figure two.</p></li><li><p>Item C.</p></li></ul>\n"
    "</body></html>\n")
# Lists in lists: an item holding a table before its list, whose item holds
# one too; an item's paragraph with a note after its list; and a definition
# list after a table an item holds.
NESTED_HOLDING = """# Nested items holding more

1. Step one.

   | a | b |
   |---|---|
   | 1 | 2 |

   After the first table.

   - Sub-step.

     | c | d |
     |---|---|
     | 3 | 4 |

     After the sub-step's table.

   - Second sub-step.

   Back in step one.

2. Step two.

   - Nested one.
   - Nested two.

   Step two's paragraph after its list, with a note.[^1]

3. Step three.

   | e | f |
   |---|---|
   | 5 | 6 |

   Term
   :   Definition after the table.

   Back in step three.

4. Step four.

Between the lists.

1. Part one.

   | g | h |
   |---|---|
   | 7 | 8 |

   - Sub-part.

     - Sub-sub-part.

     | i | j |
     |---|---|
     | 9 | 0 |

     After the sub-part's table.

   - Second sub-part.

   | k | l |
   |---|---|
   | 1 | 2 |

   After part one's last table.

2. Part two.

3. | m | n |
   |---|---|
   | 5 | 6 |

   Part three's words after the table it opens with.

4. Part four.

[^1]: The note.
"""
FIGURES_IN_ITEMS = """# Figures in items

1. First item's text.

   ![A square in an item](square.png)

   After the figure.

2. Second item.

   ![Another square](square.png)

3. Third item.
"""


def case_quoted_lists(work):
    """Lists in quotations through the Word target and back: a quote that
    opens with a list, one that ends with one before another quote, a list
    in a quote in a quote, and a nested list. And an author's Word file,
    without the target's document variable, read as Pandoc reads it. And
    figures in a list's items."""
    import zipfile as zf

    def book(path, files, targets):
        os.makedirs(path)
        for name, data in files.items():
            mode = "wb" if isinstance(data, bytes) else "w"
            with open(place(path, name), mode, **({} if mode == "wb" else {"encoding": "utf-8"})) as fh:
                fh.write(data)
        with open(place(path, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  title: Quotes\n  identifier: org.example.%s\n  language: en-US\n"
                     % os.path.basename(path))
        with open(place(path, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n" + targets)
        started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"], cwd=path,
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def markdown(path, stem):
        json_path = place(path, stem + ".filtered.json")
        if not os.path.exists(json_path):
            return ""
        return started(["pandoc", "-f", "json", json_path, "-t", "markdown"],
                              capture_output=True, text=True).stdout

    source = place(work, "source")
    # Two quotes kept apart only by the Divs they're in, which Word doesn't
    # keep: they come back two quotes, not one.
    divs = "Before.\n\n::: one\n> Quote A.\n:::\n\n::: two\n> Quote B.\n:::\n\nAfter.\n"
    book(source, {"page.md": QUOTED_LISTS, "divs.md": divs, "figures.md": FIGURES_IN_ITEMS,
                  "items.md": ITEMS_HOLDING, "pictures.html": ITEMS_HOLDING_HTML,
                  "nested.md": NESTED_HOLDING,
                  "square.png": ONE_PIXEL},
         "  word:\n    format: docx\n  html:\n    format: html\n")
    written = place(source, "word", "page.docx")
    data = open(written, "rb").read() if os.path.exists(written) else b""

    def written_word(stem):
        path = place(source, "word", stem + ".docx")
        return open(path, "rb").read() if os.path.exists(path) else b""
    back = place(work, "back")
    book(back, {"page.docx": data, "divs.docx": written_word("divs"),
                "figures.docx": written_word("figures"), "items.docx": written_word("items"),
                "pictures.docx": written_word("pictures"), "nested.docx": written_word("nested")},
         "  html:\n    format: html\n")
    back_html = lambda stem: read(back, "html", stem + ".html") \
        if exists(back, "html", stem + ".html") else ""
    divs_back, figures_back = back_html("divs"), back_html("figures")
    items_back, pictures_back = back_html("items"), back_html("pictures")
    nested_back = back_html("nested")

    def lists_of(html):
        """The lists of a page outside its tables and notes, as
        [(tag, [(the item's own words, [its lists])])]."""
        from html.parser import HTMLParser

        class Lists(HTMLParser):
            def __init__(self):
                super().__init__()
                self.top, self.open, self.skip = [], [], 0

            def handle_starttag(self, tag, attrs):
                if tag in ("table", "section"):
                    self.skip += 1
                if self.skip:
                    return
                if tag in ("ol", "ul"):
                    lst = (tag, [])
                    (self.open[-1][1] if self.open and self.open[-1][0] == "li"
                     else self.top).append(lst)
                    self.open.append(("list", lst))
                elif tag == "li" and self.open and self.open[-1][0] == "list":
                    item = ([""], [])
                    self.open[-1][1][1].append(item)
                    self.open.append(("li", item[1], item[0]))

            def handle_endtag(self, tag):
                if tag in ("table", "section"):
                    self.skip -= 1
                if self.skip:
                    return
                if tag in ("ol", "ul", "li") and self.open:
                    self.open.pop()

            def handle_data(self, data):
                if not self.skip and self.open and self.open[-1][0] == "li":
                    self.open[-1][2][0] += data
        parser = Lists()
        parser.feed(html)
        return [(tag, [(" ".join(words[0].split()), inner) for words, inner in items])
                for tag, items in parser.top]
    # By the release whose Word writer wrote the file, which under the
    # stand-in for Pandoc 3.9 isn't the one --version opens with.
    indented = pandocversion.engine()[:2] >= (3, 13)

    def figure_items(html=None):
        """The items of a page's one list at the top (figures.html's), or []
        if the list came back as more than one; a list after it in a table
        no part of it."""
        body = re.sub(r"<section\b[^>]*footnotes.*?</section>", "",
                      figures_back if html is None else html, flags=re.S)
        body = re.sub(r"</ol>\s*<div class=\"table-wrapper\".*", "</ol>", body, flags=re.S)
        lists = re.findall(r"<ol\b[^>]*>(.*)</ol>", body, re.S)
        return re.split(r"</li>\s*<li\b[^>]*>", lists[0]) \
            if len(lists) == 1 and "</ol>" not in lists[0] else []
    words = lambda html: re.sub(r"<[^>]+>", "", html)
    cell = re.search(r"<td\b[^>]*>(.*?)</td>", pictures_back, re.S)

    def caption_style():
        """The style of the paragraph holding the table's caption in the
        Word file written from items.md."""
        data = written_word("items")
        if not data:
            return None
        import io
        with zf.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml").decode("utf-8")
        found = re.search(r'<w:p>(?:(?!</w:p>).)*?<w:pStyle w:val="([^"]+)"(?:(?!</w:p>).)*?'
                          r"A caption\.", xml, re.S)
        return found.group(1) if found else None
    # The same file as an author's, without the variable.
    plain = b""
    if data:
        import io
        buffer = io.BytesIO()
        with zf.ZipFile(io.BytesIO(data)) as zin, zf.ZipFile(buffer, "w", zf.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                part = zin.read(info.filename)
                if info.filename == "word/settings.xml":
                    part = re.sub(rb"<w:docVars>.*?</w:docVars>", b"", part)
                zout.writestr(info, part)
        plain = buffer.getvalue()
    author = place(work, "author")
    book(author, {"page.docx": plain}, "  html:\n    format: html\n")
    return [
        # And a list item's quote comes back one quote, not one a paragraph;
        # the code it holds comes back in it; a code block's language
        # leaves no zero-width space at its start.
        ("every list in a quotation comes back in it, at its depth, and the plain lists outside; "
         "a list item's quote comes back whole, code and all",
         lambda: data and markdown(source, "page") and markdown(back, "page") == markdown(source, "page")),
        ("two quotes that only their Divs kept apart come back two quotes",
         lambda: divs_back.count("<blockquote") == 2),
        ("an author's file, without the variable, is read as Pandoc reads it: the lists outside",
         lambda: plain and markdown(author, "page") != markdown(source, "page")
         and "> - opens with a list" not in markdown(author, "page")),
        # Pandoc 3.13's writer gives an item's later paragraphs no number, so
        # its reader pairs a figure's picture with its caption as a figure,
        # which ends the list; the target's file says where each stood. The
        # writer before numbered the picture, which the reader then kept in
        # the item, a picture and its caption a paragraph.
        ("a figure in a list item comes back in it, the list whole and the item's paragraph "
         "after it in the item: a figure with Pandoc 3.13, and before, a picture and its "
         "caption",
         lambda: [len(figure_items())] == [3]
         and "After the figure." in figure_items()[0] and "Third item." in figure_items()[2]
         and "<blockquote" not in figures_back
         and all(("<figure" in item) == indented and "<img" in item
                 and ("square in an item" in item or "Another square" in item)
                 for item in figure_items()[:2])),
        # A note's paragraphs, read where its reference is, end the 3.13
        # reader's lists; a table's caption the writer gives the item's
        # style, which the reader read as a paragraph besides the table's.
        ("a list item holding a note, a captioned table, or a rule comes back whole, the "
         "paragraphs after each in the item, the table's caption once and its own, written in "
         "Table Caption, and the quote after the rule one quote",
         lambda: caption_style() == "TableCaption" and len(figure_items(items_back)) == 4
         and "Its third paragraph." in figure_items(items_back)[0]
         and "After the table." in figure_items(items_back)[1]
         and words(items_back).count("A caption.") == 1
         and "<caption" in figure_items(items_back)[1]
         and "A quote after the rule." in figure_items(items_back)[2]
         and "After the quote." in figure_items(items_back)[2]
         and items_back.count("<blockquote") == 1 and "tiqItemQuote" not in items_back),
        # The writer writes a figure of more than a picture as a table, its
        # caption after it; with 3.13, the list ends at it.
        ("a figure of two pictures in a list item comes back in it with its caption, with "
         "Pandoc 3.13; and a list in a table's cell, its item's second paragraph in the item",
         lambda: (not indented or (len(figure_items(pictures_back)) == 2
                                   and "<figcaption" in figure_items(pictures_back)[0]
                                   and "After the two pictures." in figure_items(pictures_back)[0]
                                   and "<blockquote" not in pictures_back))
         and cell is not None and cell.group(1).count("<ol") == 1
         and re.search(r"<li\b[^>]*>(?:(?!</li>).)*It is in your folder\.", cell.group(1), re.S)
         is not None and "<blockquote" not in cell.group(1)),
        # The writer numbers no paragraph of a part that opens with an anchor
        # before its list; a figure's picture with an id nothing links to has
        # its bookmark taken out, after which the reader pairs it.
        ("parts that open with an anchor before a list come back as the list's items, each "
         "with its list; and a figure outside any list, its picture's id linked to by nothing, "
         "stays out of the lists around it, each holding its own figure",
         lambda: [(tag, len(items)) for tag, items in lists_of(pictures_back)][-3:]
         == [("ol", 2), ("ol", 1), ("ul", 2)]
         and [[tag for tag, _ in inner] for _, inner in lists_of(pictures_back)[-3][1]]
         == [["ul"], ["ul"]]
         and "Text for part a." in str(lists_of(pictures_back)[-3][1][0])
         and "Held figure two" in re.search(r"<ul>.*?</ul>", pictures_back.split(
             "An outside figure")[-1], re.S).group(0)
         and "An outside figure" not in str(lists_of(pictures_back))),
        # What an item holds before its own list, that list's item holding a
        # table too; an item's paragraph with a note after its list; and a
        # definition list after a table, which the reader gives back more
        # blocks of than the item had.
        ("a list whose item holds a table before its own list, whose item holds one too, comes "
         "back whole, the next item at its level; and so does an item's paragraph with a note "
         "after its list, in that item, and a definition list after a table in an item; and an "
         "inner item's table after the inner item's own list, and the outer item's after its "
         "list, each in its item, and an item that opens with a table",
         lambda: [(tag, len(items)) for tag, items in lists_of(nested_back)] == [("ol", 4), ("ol", 4)]
         and "words after the table it opens with" in lists_of(nested_back)[1][1][2][0]
         and [(tag, len(items)) for tag, items in lists_of(nested_back)[1][1][0][1]] == [("ul", 2)]
         and "last table." in lists_of(nested_back)[1][1][0][0]
         and "After the sub-part" in str(lists_of(nested_back)[1][1][0][1][0][1][0][0])
         and [(tag, len(items)) for tag, items in lists_of(nested_back)[1][1][0][1][0][1][0][1]]
         == [("ul", 1)]
         and "After" not in str(lists_of(nested_back)[1][1][0][1][0][1][0][1])
         and "After" not in str(lists_of(nested_back)[1][1][0][1][0][1][1][0])
         # Before 3.13, where the reader takes it for a list paragraph,
         # in the item's list's last item (docs/formats.md, Word output).
         and "paragraph after its list, with a note" in (
             lists_of(nested_back)[0][1][1][0] if indented
             else str(lists_of(nested_back)[0][1][1]))
         and "Back in step three." in lists_of(nested_back)[0][1][2][0]
         and "Back in step one." in str(lists_of(nested_back)[0][1][0])
         and "Step two." in lists_of(nested_back)[0][1][1][0]),
    ]


def case_html_source(work):
    """An HTML page is a source when the book says so, and converting
    what this pipeline wrote changes nothing."""
    # The fixtures and a Markdown page, converted; then their pages as the
    # sources of a second book, and that book's pages as a third's.
    os.makedirs(place(work, "assets"), exist_ok=True)
    with open(place(work, "long run.md"), "w", encoding="utf-8") as fh:
        fh.write(MARKDOWN.replace("assets\\Curve.png", "assets/Curve.png")
                 .replace("assets\\_under.png", "assets/_under.png"))
    for image in ("Pipe Sizes.png", "Curve.png", "_under.png"):
        with open(place(work, "assets", image), "wb") as fh:
            fh.write(ONE_PIXEL)
    with open(place(work, "noted.md"), "w", encoding="utf-8") as fh:
        fh.write(NOTED)
    convert(work, "targets:\n  html:\n    format: html\n")
    second, third = work + "-second", work + "-third"
    shutil.copytree(place(work, "html"), second)
    again = run_in(second)
    shutil.copytree(place(second, "html"), third)
    run_in(third)
    compared = started(
        ["python3", os.path.join(ROOT, "util", "compare-output.py"),
         place(work, "html"), place(second, "html")],
        capture_output=True, text=True)
    page = read(second, "html", "long-run.html") if exists(
        second, "html", "long-run.html") else ""

    # A page from somewhere else, marked in contents, beside one that is not.
    mixed = work + "-mixed"
    os.makedirs(mixed)
    shutil.copy(os.path.join(FIXTURES, "tables.docx"), mixed)
    os.makedirs(place(mixed, "_pt"))
    for name in ("web.html", os.path.join("_pt", "finished.html")):
        with open(place(mixed, name), "w", encoding="utf-8") as fh:
            fh.write(WEB)
    # Titles with no heading behind them: one repeats the book's name after
    # its own, one names another site, one is only the book's name.
    for name, title in (("cover", "Cover -- The Fixture Book"),
                        ("elsewhere", "Notes | Another Site"),
                        ("bookname", "The Fixture Book")):
        with open(place(mixed, name + ".html"), "w",
                  encoding="utf-8") as fh:
            fh.write(f"<!DOCTYPE html><html lang=\"en\"><head><title>{title}"
                     "</title></head><body><p>Text.</p></body></html>\n")
    with open(place(mixed, "conversion.yaml"), "w",
              encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n"
                 "  epub:\n    format: epub3\n")
    marked = run_in(mixed, "  contents:\n    - tables\n    - web\n"
                           "    - finished\n    - cover\n    - elsewhere\n"
                           "    - bookname\n")
    web = read(mixed, "html", "web.html") if exists(
        mixed, "html", "web.html") else ""
    # Main elements the reader keeps whole: a <main> with an id and a
    # class, as WordPress writes it, and a div with role="main", as
    # Sphinx's is. Each page has a <main> of its own; read back, a page
    # with two had its text twice.
    mains = work + "-mains"
    os.makedirs(mains)
    with open(place(mains, "press.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Press</title></head><body>'
                 '<nav><a href="#main">Skip to the content</a></nav>'
                 '<main id="main" class="site-main"><h1>Press</h1><p>Said once.</p>'
                 '<p><a href="#main">Back to the top</a></p></main></body></html>\n')
    with open(place(mains, "sphinx.html"), "w", encoding="utf-8") as fh:
        fh.write('<!DOCTYPE html><html lang="en"><head><title>Sphinx</title></head><body>'
                 '<div class="document"><div class="body" role="main"><h1>Sphinx</h1>'
                 '<p>Also said once.</p></div></div><div class="sphinxsidebar">'
                 '<p>A sidebar.</p></div></body></html>\n')
    mains_run = run_in(mains, "  contents:\n    - press\n    - sphinx\n")
    mains_back = mains + "-back"
    if exists(mains, "html", "press.html"):
        shutil.copytree(place(mains, "html"), mains_back)
        run_in(mains_back, "  contents:\n    - press\n    - sphinx\n")

    def one_main(*parts):
        """The page one main landmark, its text once."""
        if not exists(*parts):
            return False
        page = read(*parts)
        return page.count("<main") == 1 and 'role="main"' not in page \
            and page.count("<p>Said once.</p>") + page.count("<p>Also said once.</p>") == 1
    # The same page with promote_h1_to_title: shorter, which takes the H1 as
    # the title when the <title> is it plus the site's name, and a format
    # source copy, which keeps the author's own <title> whatever that says.
    shorter = work + "-shorter"
    os.makedirs(shorter)
    with open(place(shorter, "web.html"), "w", encoding="utf-8") as fh:
        fh.write(WEB)
    with open(place(shorter, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("defaults:\n  promote_h1_to_title: shorter\ntargets:\n"
                 "  html:\n    format: html\n  copy:\n    format: source\n")
    run_in(shorter, "  contents:\n    - web\n")
    shorter_page = read(shorter, "html", "web.html") if exists(shorter, "html", "web.html") else ""
    copies = glob.glob(place(shorter, "copy", "**", "web.html"), recursive=True)
    shorter_copy = open(copies[0], encoding="utf-8").read() if copies else ""
    epub_page = ""
    for name in (os.listdir(place(mixed, "epub"))
                 if exists(mixed, "epub") else []):
        with zipfile.ZipFile(place(mixed, "epub", name)) as book:
            epub_page = "".join(book.read(n).decode("utf-8")
                                for n in book.namelist()
                                if n.endswith(".xhtml") and "example.invalid"
                                in book.read(n).decode("utf-8"))
    return [
        ("a directory of nothing but .html is read as sources",
         lambda: exists(second, "html", "tables.html")
         and exists(second, "tables.json")),
        ("converting our own pages gives the same book",
         lambda: "Runs agree" in compared.stdout),
        ("the second write is the third, byte for byte",
         lambda: same_pages(place(second, "html"),
                            place(third, "html"))),
        # The second write equalling the third says nothing about what the
        # first reading lost: a footnote's text once went missing between
        # the first write and the second, and the second and third agreed.
        ("a footnote is still a footnote, text and all",
         lambda: "Note C." in read(second, "html", "noted.html")
         and read(second, "html", "noted.html")
         == read(work, "html", "noted.html")),
        ("the title is written once and a table is wrapped once",
         lambda: page.count("<h1") == 1
         and page.count('class="table-wrapper"') == page.count("<table")),
        ("an .html beside a .docx is a source, and the run says how to keep "
         "one as it stands",
         lambda: "belongs in _pt/" in marked.stdout + marked.stderr),
        # The <title> is the H1 and the site's name: the H1 is the page's
        # title heading, shown once, and the declared title stands.
        ("a page's only h1, inside wrappers, is its title heading: one h1, "
         "and the <title> the site gave it stands",
         lambda: web.count("<h1") == 1 and "<title>A Web Page -- The Site</title>" in web),
        ("promote_h1_to_title: shorter drops the site's name from the title",
         lambda: shorter_page.count("<h1") == 1 and "<title>A Web Page</title>" in shorter_page),
        ("and a format source copy keeps the author's own title",
         lambda: "<title>A Web Page -- The Site</title>" in shorter_copy),
        ("a page's title loses the book's name when it repeats it after "
         "its own; another site's name, and a title that is only the "
         "book's, stay",
         lambda: "<title>Cover</title>" in read(mixed, "html", "cover.html")
         and "<title>Notes | Another Site</title>"
         in read(mixed, "html", "elsewhere.html")
         and "<title>The Fixture Book</title>"
         in read(mixed, "html", "bookname.html")),
        ("a main element the reader keeps whole, a <main> with an id and a class or a "
         "div with role=\"main\", is opened up, its id an anchor, so the page has one "
         "main landmark, its own, and the page read back has its text once",
         lambda: mains_run.returncode == 0
         and all(one_main(d, "html", n + ".html") for d in (mains, mains_back)
                 for n in ("press", "sphinx"))
         and 'id="main"' in read(mains, "html", "press.html")
         and "A sidebar." not in read(mains, "html", "sphinx.html")),
        ("a page beside the sources is converted",
         lambda: marked.returncode in (0, 1)
         and 'class="table-wrapper"' in web),
        ("a th in every body row is a row header again, and a thead's "
         "cells column headers",
         lambda: 'scope="row">Brazil' in web and 'scope="row">Canada' in web
         and 'scope="col">Country' in web),
        ("a header row written inside tbody is the table's head",
         lambda: re.search(r'<thead>\s*<tr>\s*<th scope="col">Prefix', web)
         is not None),
        ("only what is in <main> is the page, and no iframe is fetched",
         lambda: "other.html" not in web
         and "Could not fetch" not in marked.stdout + marked.stderr),
        ("an iframe stays an iframe in an HTML target, and nothing else "
         "raw is left",
         lambda: '<iframe src="https://example.invalid/embed/x" '
         'title="A video"></iframe>' in web
         and "</nav>" not in web and "iframe x1" in marked.stderr),
        ("in the EPUB it is a link to what it framed, named by its title",
         lambda: epub_page and "<iframe" not in epub_page
         and '<a href="https://example.invalid/embed/x">A video</a>'
         in re.sub(r"\s+", " ", epub_page)),
        ("a table of bare numbers is guessed to have no headers, and listed "
         "for review",
         lambda: "needs-source" in read(mixed, "table-headers-report.csv")
         and "as <th> cells" in read(mixed, "table-headers-report.csv")
         and len(read(mixed, "table-headers-new.csv").splitlines()) >= 2),
        ("a page in _pt is copied as it stands",
         lambda: read(mixed, "html", "finished.html") == WEB),
    ]


NOTED = """# Chapter One

Text.[^a] More.[^b]

## First Section

Section text.[^c]

## Second Section

Another.[^d]

[^a]: Note A.
[^b]: Note B.
[^c]: Note C.
[^d]: Note D.
"""


def case_notes(work):
    """notes.numbering and notes.placement, on a chapter cut into pages.
    Notes gathered in one list are numbered across their group whatever
    notes.numbering says, so the builds that gather them say page. A
    note with code, on the chapter's second page and in the second
    chapter, takes its code's ids and CSS where it goes, which on the
    chapter's last page is beside code of the page's own, and its link to
    its page; and one ends in a numbered list."""
    import zipfile
    code = "    ```{.python .numberLines}\n    x = 1\n    ```\n"

    def build(sub, numbering, placement, title=None, footer=None):
        d = place(work, sub)
        os.makedirs(d, exist_ok=True)
        with open(place(d, "ch1.md"), "w", encoding="utf-8") as fh:
            fh.write(NOTED.replace("[^c]: Note C.\n", "[^c]: Note C, on [this section]"
                                   "(#first-section).\n\n" + code + "\n")
                     .replace("Another.[^d]\n", "Another.[^d]\n\n```python\ny = 2\n```\n")
                     .replace("[^b]: Note B.\n", "[^b]: Note B, in steps:\n\n    1. One.\n"
                              "    2. Two.\n\n"))
        with open(place(d, "ch2.md"), "w", encoding="utf-8") as fh:
            fh.write("# Chapter Two\n\nTwo.[^e]\n\n[^e]: Note E.\n\n" + code)
        r = convert(d, "defaults:\n  pages:\n    split_level: 2\n  notes:\n"
                       f"    numbering: {numbering}\n    placement: "
                       f"{placement}\n" + (f"    title: {title}\n" if title else "")
                       + "targets:\n  html:\n    format: html\n"
                       + (f"    footer: {footer}\n" if footer else "")
                       + "  epub:\n    format: epub3\n", fixtures=())
        nav = ""
        e = place(d, "epub", "org.example.fixtures.epub")
        if os.path.exists(e):
            with zipfile.ZipFile(e) as z:
                nav = z.read("EPUB/nav.xhtml").decode("utf-8")
        return d, r, nav

    def epub_links_land(d):
        """Every #fragment link in the EPUB goes to a file with the id (the
        one it names, or its own), and every note it goes to links back to
        the reference: two chapter files may each have an fn1."""
        import posixpath
        e = place(d, "epub", "org.example.fixtures.epub")
        if not os.path.exists(e):
            return False
        with zipfile.ZipFile(e) as z:
            texts = {n: z.read(n).decode("utf-8") for n in z.namelist()
                     if n.endswith(".xhtml")}

        def resolve(name, f):
            return posixpath.normpath(posixpath.join(posixpath.dirname(name), f)) \
                if f else name
        ids = {n: set(re.findall(r'\sid="([^"]+)"', t)) for n, t in texts.items()}
        links = [(resolve(n, f), i) for n, t in texts.items()
                 for f, i in re.findall(r'href="([^"#:]*)#([^"]+)"', t)]
        refs = [(n, resolve(n, f), note, ref) for n, t in texts.items()
                for f, note, ref in re.findall(
                    r'href="([^"#:]*)#([^"]+)" class="footnote-ref" id="([^"]+)"', t)]

        def back(name, target, note, ref):
            aside = re.search(r'<(aside|li)\b[^>]*\bid="%s"[^>]*>(.*?)</\1>'
                              % re.escape(note), texts.get(target, ""), re.S)
            return aside is not None and any(
                resolve(target, f) == name
                for f in re.findall(r'href="([^"#]*)#%s"' % re.escape(ref),
                                    aside.group(2)))
        return links and refs and all(i in ids.get(t, ()) for t, i in links) \
            and all(back(*r) for r in refs)

    def code_css(*parts):
        """The CSS for highlighted code in a page's first style element,
        Pandoc's own, before the stylesheet's: where Pandoc writes it on a
        page that holds code. None if it isn't there."""
        first = re.search(r"<style>(.*?)</style>", read(*parts), re.S)
        found = first and re.search(r"/\* CSS for syntax highlighting \*/\n(.*)",
                                    first.group(1), re.S)
        return found.group(1).rstrip() if found else None

    def well_formed(*parts):
        """Every element of a page closed, in the order it was opened: a
        note moved whole, and nothing of the notes' list left in it."""
        from html.parser import HTMLParser
        void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
                "source", "track", "wbr"}
        stack, stray = [], []

        class Nesting(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag not in void:
                    stack.append(tag)

            def handle_startendtag(self, tag, attrs):
                pass                # <hr />, closed as it opens

            def handle_endtag(self, tag):
                if stack and stack[-1] == tag:
                    stack.pop()
                else:
                    stray.append(tag)
        Nesting().feed(read(*parts))
        return not stack and not stray

    def notes_chapter(d):
        """The EPUB's Notes chapter."""
        with zipfile.ZipFile(place(d, "epub", "org.example.fixtures.epub")) as z:
            return next((t for t in (z.read(n).decode("utf-8") for n in z.namelist()
                                     if "/text/" in n) if 'id="page-notes"' in t), "")

    def chapters(d):
        """The EPUB's chapter files' text, together."""
        with zipfile.ZipFile(place(d, "epub", "org.example.fixtures.epub")) as z:
            return "".join(z.read(n).decode("utf-8") for n in z.namelist() if "/text/ch" in n)

    def in_main(*parts):
        """The page's notes in its main landmark, the last of its content,
        with its footer, if it has one, after them."""
        main = re.search(r"<body>\s*<main>(.*)</main>\s*(<footer>.*</footer>\s*)?</body>",
                         read(*parts), re.S)
        return bool(main) and bool(re.search(r'<section id="[\w-]*footnotes" class="footnotes',
                                             main.group(1))) \
            and main.group(1).rstrip().endswith("</section>")

    def headed(text, heading):
        """Each notes section's heading, after its rule: none for a
        section without one."""
        return [h for _, h in re.findall(r'<section id="([\w-]*footnotes)"[^>]*>\s*<hr ?/>\s*'
                                         r'(?:<h2 class="footnotes-title">(.*?)</h2>)?', text)] \
            == heading

    gp, r1, _ = build("group-page", "group", "page")
    gg, r2, _ = build("page-group", "page", "group", footer="Course pages.")
    gb, r3, nav = build("page-book", "page", "book", footer="Course pages.")
    pp, r4, _ = build("page-page", "page", "page", "Anmerkungen")
    # Quotes and an @, which Markdown would read as curly quotes and a
    # citation, and the title is given as it's written.
    tb, r5, tnav = build("page-book-titled", "page", "book", "'Translator''s \"Notes\" @home'")
    return [
        ("a page's notes are headed, Pandoc's own as the notes arranged, in the word "
         "notes.title gives",
         lambda: r4.returncode == 0
         and headed(read(pp, "html", "ch1--first-section.html"), ["Anmerkungen"])
         and headed(read(gp, "html", "ch1--first-section.html"), ["Notes"])
         and headed(read(gg, "html", "ch1--second-section.html"), ["Notes"])),
        ("an EPUB chapter's own notes have none, as Pandoc wrote them or arranged, since a "
         "reading system may show a note beside its reference",
         lambda: all(chapters(d).count('epub:type="footnotes"') >= 2
                     and headed(chapters(d), [""] * chapters(d).count('epub:type="footnotes"'))
                     for d in (pp, gp))),
        ("the Notes page heads each group's notes with the group's title, in its section, "
         "and the EPUB's Notes chapter does too",
         lambda: headed(read(gb, "html", "notes.html"), ["Chapter One", "Chapter Two"])
         and headed(notes_chapter(gb), ["Chapter One", "Chapter Two"])),
        ("the Notes page is titled with notes.title as it's written, in the pages and the EPUB",
         lambda: r5.returncode == 0 and "<title>Notes</title>" in read(gb, "html", "notes.html")
         and """<title>Translator's "Notes" @home</title>""" in read(tb, "html", "notes.html")
         and """<h1 id="notes">Translator's "Notes" @home</h1>"""
         in read(tb, "html", "notes.html")
         and """>Translator's "Notes" @home<""" in html_lib.unescape(tnav)
         and ">Notes<" not in tnav),
        ("group numbering continues across a chapter's pages",
         lambda: r1.returncode == 0
         and 'id="fn3"' in read(gp, "html", "ch1--first-section.html")
         and 'id="fn4"' in read(gp, "html", "ch1--second-section.html")
         and 'id="fn1"' in read(gp, "html", "ch2.html")),
        ("with a value on each item so the browser numbers agree",
         lambda: 'value="4"' in read(gp, "html", "ch1--second-section.html")),
        ("a note that stays on its page keeps its code's ids as Pandoc wrote them",
         lambda: 'id="cb1"' in read(gp, "html", "ch1--first-section.html")),
        ("group placement gathers the notes on the chapter's last page, numbered across "
         "the chapter",
         lambda: r2.returncode == 0
         and "footnotes" not in read(gg, "html", "ch1.html")
         and re.findall(r'<li id="(fn\d+)"', read(gg, "html", "ch1--second-section.html"))
         == ["fn1", "fn2", "fn3", "fn4"]),
        ("the notes gathered on a chapter's last page or on the Notes page go in its main "
         "landmark, at the end of its content, before its footer, and a page's own notes "
         "are there too",
         lambda: in_main(gg, "html", "ch1--second-section.html")
         and in_main(gb, "html", "notes.html") and in_main(pp, "html", "ch1--first-section.html")
         and "Course pages." in read(gg, "html", "ch1--second-section.html")
         and "Course pages." in read(gb, "html", "notes.html")),
        ("a note that ends in a numbered list goes whole, its way back with it, and the "
         "page it goes to is well formed",
         lambda: read(gg, "html", "ch1--second-section.html").count('class="footnote-back"') == 4
         and well_formed(gg, "html", "ch1--second-section.html")
         and well_formed(gb, "html", "notes.html")
         and read(gb, "html", "notes.html").count('class="footnote-back"') == 5
         and re.search(r'<li>Two\.</li>\s*</ol>\s*(<p>)?<a href="ch1\.html#g1-fnref2"',
                       read(gb, "html", "notes.html"))),
        ("a note's code goes with it, its ids named for the note beside the page's own, and "
         "the page has the CSS Pandoc wrote for it on its own, once, a page left with no code "
         "none",
         lambda: 'id="fn3-cb1"' in read(gg, "html", "ch1--second-section.html")
         and 'id="cb1"' in read(gg, "html", "ch1--second-section.html")
         and 'href="#fn3-cb1-1"' in read(gg, "html", "ch1--second-section.html")
         and code_css(gg, "html", "ch1--second-section.html") is not None
         and code_css(gg, "html", "ch1--second-section.html")
         == code_css(gg, "html", "ch1--first-section.html")
         and code_css(gg, "html", "ch1.html") is None),
        ("and references cross to them, notes link back",
         lambda: 'href="ch1--second-section.html#fn1"' in read(gg, "html",
                                                                "ch1.html")
         and 'href="ch1.html#fnref1"' in read(gg, "html",
                                              "ch1--second-section.html")),
        # Both chapters have notes, so each has its heading there.
        ("book placement makes a Notes page with a heading per group, numbered per group",
         lambda: r3.returncode == 0
         and read(gb, "html", "notes.html").count('<h2 class="footnotes-title">') == 2
         and re.findall(r'<li id="(g\d+-fn\d+)"', read(gb, "html", "notes.html"))
         == ["g1-fn1", "g1-fn2", "g1-fn3", "g1-fn4", "g2-fn1"]),
        ("a note's link to an id on its page names the page where the note goes",
         lambda: 'href="ch1--first-section.html#first-section"' in read(
             gg, "html", "ch1--second-section.html")
         and 'href="ch1--first-section.html#first-section"' in read(gb, "html", "notes.html")),
        ("on it, two chapters' notes with code keep ids of their own, and the page has the "
         "code's CSS",
         lambda: all(f'id="{note}-cb1"' in read(gb, "html", "notes.html")
                     for note in ("g1-fn3", "g2-fn1"))
         and code_css(gb, "html", "notes.html") is not None
         and code_css(gb, "html", "notes.html") == code_css(gb, "html", "ch2.html")),
        ("and the EPUB gets a Notes chapter, its notes' code the same",
         lambda: ">Notes<" in nav
         and all(f'id="{note}-cb1"' in notes_chapter(gb) for note in ("g1-fn3", "g2-fn1"))
         and "/* CSS for syntax highlighting */" in notes_chapter(gb).split("</style>")[0]),
        ("a note's way back, a symbol labeled with what it does, isn't a link whose label "
         "leaves out its text",
         lambda: not any("link-label-without-text" in r.stderr for r in (r1, r2, r3))),
        ("no reference or return link is left dangling in any of them",
         lambda: not any(re.search(r"link-to-missing|duplicate-id",
                                   r.stderr) for r in (r1, r2, r3))),
        ("in the EPUBs, every note's link goes to the file its note is in",
         lambda: all(epub_links_land(d) for d in (gp, gg, gb))),
    ]


def case_notes_groups(work):
    """notes.* group a book's pages as its contents do, in the HTML pages
    and the EPUB alike: a book of a file per page, named in another order
    than its contents', its chapters in a part (type: part) with a page
    of its own, and a page the contents leave out, a group of its own
    after the rest in the pages; one file cut at its H1s, H2s, and H3s,
    each chapter's own page in its group; and chapter files cut so too.
    The HTML had taken a
    page's group to be what the split made of its source, so a file of
    its own was a group of one, a chapter's own page was apart from its
    sections, and so were a section's subsections; the EPUB a top-level
    entry, so a part was one."""
    import zipfile

    def page(title, count, level=1):
        return (f"{'#' * level} {title}\n\n"
                + "".join(f"{title}, claim {i}.[^{i}]\n\n" for i in range(1, count + 1))
                + "".join(f"[^{i}]: {title}, note {i}.\n\n" for i in range(1, count + 1)))

    def build(sub, files, settings, contents=""):
        d = place(work, sub)
        os.makedirs(d, exist_ok=True)
        for name, text in files.items():
            with open(place(d, name), "w", encoding="utf-8") as fh:
                fh.write(text)
        with open(place(d, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.fixtures\n"
                     "  title: The Fixture Book\n" + contents)
        r = convert(d, "defaults:\n" + settings + "targets:\n  html:\n    format: html\n"
                       "  epub:\n    format: epub3\n", project=False, fixtures=())
        return d, r

    def outputs(d):
        """For the HTML pages and for the EPUB's chapter files: each
        page's title with its references' numbers and the ids of the notes
        it holds, and the Notes page's headings and notes."""
        with zipfile.ZipFile(place(d, "epub", "org.example.fixtures.epub")) as z:
            epub = [z.read(n).decode("utf-8") for n in sorted(z.namelist()) if "/text/ch" in n]
        html = [read(p) for p in sorted(glob.glob(place(d, "html", "*.html")))]
        found = []
        for texts in (html, epub):
            pages, notes = {}, None
            for text in texts:
                title = re.search(r"<title>([^<]*)</title>", text).group(1)
                held = re.findall(r'<(?:li|aside)\b[^>]*\bid="((?:g\d+-)?fn\d+)"', text)
                if title == "Notes" or title == "notes":
                    notes = (re.findall(r"<h2[^>]*>([^<]*)</h2>", text), held)
                    continue
                refs = re.findall(r'class="footnote-ref"[^>]*>(?:<sup>)?(\d+)', text)
                if refs or held:
                    pages[title] = (refs, held)
            found.append((pages, notes))
        return found

    files = {"preface.md": page("Preface", 1), "opening.md": page("Opening", 1),
             "zebra.md": page("Zebra", 2), "mango.md": page("Mango", 1),
             "apple.md": page("Apple", 2), "stray.md": page("Stray", 1)}
    contents = ("  contents:\n    - preface\n    - title: Part One\n      type: part\n"
                "      items:\n        - opening\n        - title: Chapter 1\n"
                "          items: [zebra, mango]\n        - title: Chapter 2\n"
                "          items: [apple]\n")
    pages_dir, r1 = build("files", files, "  notes:\n    placement: book\n", contents)
    one = page("Chapter One", 1) + page("Section A", 1, 2) + page("Section A.1", 1, 3) \
        + page("Section B", 1, 2) + page("Chapter Two", 1) + page("Section C", 1, 2)
    one_dir, r2 = build("one-file", {"book.md": one},
                        "  pages:\n    split_level: 3\n  notes:\n    placement: group\n")
    chapters_dir, r3 = build("chapter-files", {
        "ch1.md": page("Chapter One", 1) + page("Section A", 1, 2)
        + page("Section A.1", 1, 3) + page("Section B", 1, 2),
        "ch2.md": page("Chapter Two", 1) + page("Section C", 1, 2)},
        "  pages:\n    split_level: 3\n  notes:\n    numbering: group\n")
    expected_files = ({"Preface": (["1"], []), "Opening": (["1"], []),
                       "Zebra": (["1", "2"], []), "Mango": (["3"], []),
                       "Apple": (["1", "2"], [])},
                      (["Preface", "Opening", "Chapter 1", "Chapter 2"],
                       ["g1-fn1", "g2-fn1", "g3-fn1", "g3-fn2", "g3-fn3", "g4-fn1", "g4-fn2"]))
    # The page contents leave out is a page all the same, but not in the EPUB.
    expected_pages = ({**expected_files[0], "Stray": (["1"], [])},
                      (expected_files[1][0] + ["Stray"], expected_files[1][1] + ["g5-fn1"]))
    expected_one = {"Chapter One": (["1"], []), "Section A": (["2"], []),
                    "Section A.1": (["3"], []),
                    "Section B": (["4"], ["fn1", "fn2", "fn3", "fn4"]),
                    "Chapter Two": (["1"], []), "Section C": (["2"], ["fn1", "fn2"])}
    expected_chapters = {"Chapter One": (["1"], ["fn1"]), "Section A": (["2"], ["fn2"]),
                         "Section A.1": (["3"], ["fn3"]), "Section B": (["4"], ["fn4"]),
                         "Chapter Two": (["1"], ["fn1"]), "Section C": (["2"], ["fn2"])}
    return [
        ("a book of a file per page is numbered per chapter, a part's own page on its own, "
         "and its Notes page has a heading per chapter, in the contents' order, in the "
         "pages and the EPUB alike, a page the contents leave out last in the pages",
         lambda: r1.returncode == 0
         and outputs(pages_dir) == [expected_pages, expected_files]),
        ("a file cut at its H1s, H2s, and H3s gathers each chapter's notes on its last "
         "page, its own page's and its subsections' with the rest, numbered across it",
         lambda: r2.returncode == 0 and outputs(one_dir) == [(expected_one, None)] * 2),
        ("chapter files cut so number across each chapter, its sections' subsections too",
         lambda: r3.returncode == 0
         and outputs(chapters_dir) == [(expected_chapters, None)] * 2),
    ]


BOOK = {
    "_preamble.md": "---\ntitle: The Book\n---\n\nAn epigraph.\n\n\\frontmatter\n\n"
                    "# To the Reader\n\nHello.\n\n# Thanks\n\nTo all.\n\n"
                    "\\mainmatter\n",
    "01 One.md": "# Chapter One\n\nIntro.\n\n## First\n\nA.\n\n## Second\n\nB.\n",
    "02 Two.md": "# Chapter Two\n\n## Only\n\nC.\n",
    "A1 Extra.md": "# Extra Material {.appendix}\n\n## Details\n\nD.\n",
    "Z1 Glossary.md": "\\backmatter\n\n# Glossary {-}\n\nTerms.\n",
}


def case_structure(work):
    """Roles from the source's markers, numbering, and a generated
    contents page."""
    import yaml
    os.makedirs(work, exist_ok=True)
    for name, text in BOOK.items():
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    # First run: no contents, so the guess reads the markers.
    first = convert(work, "defaults:\n  pages:\n    split_level: 2\n"
                          "targets:\n  html:\n    format: html\n"
                          "  epub:\n    format: epub3\n", fixtures=())
    sample = yaml.safe_load(open(place(work, "project-sample.yaml"),
                                 encoding="utf-8"))["project"]["contents"]
    roles = {str(n.get("title", n.get("page"))): n.get("role")
             for n in sample if isinstance(n, dict)}
    types = {str(n.get("title", n.get("page"))): n.get("type")
             for n in sample if isinstance(n, dict)}
    # Second run: adopt it, number the book, and ask for a contents page.
    for n in sample:
        if isinstance(n, dict) and n.get("role") == "front":
            n["items"].insert(0, {"generate": "toc"})
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        yaml.safe_dump({"project": {"identifier": "org.example.fixtures",
                                    "title": "The Book", "numbering": True,
                                    "contents": sample}}, fh, sort_keys=False)
    second = started(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"], cwd=work,
        capture_output=True, text=True, stdin=subprocess.DEVNULL)
    toc = read(work, "html", "toc.html") if exists(work, "html", "toc.html") \
        else ""
    entries = re.findall(r'<li><a href="([^"]*)">([^<]*)</a>', toc)
    import zipfile
    nav = ""
    e = place(work, "epub", "org.example.fixtures.epub")
    if os.path.exists(e):
        with zipfile.ZipFile(e) as z:
            nav = z.read("EPUB/nav.xhtml").decode("utf-8")
    manifest = read(work, "imsmanifest.xml") if exists(work,
                                                       "imsmanifest.xml") else ""
    return [
        ("the runs succeed", lambda: first.returncode == 0
         and second.returncode == 0),
        ("the guess reads \\frontmatter, {.appendix}, and \\backmatter, "
         "the Glossary's back matter said by the type its title names",
         lambda: roles.get("The Book") == "front"
         and roles.get("Extra Material") == "appendix"
         and roles.get("Z1-Glossary") is None
         and types.get("Z1-Glossary") == "glossary"),
        ("the contents page numbers chapters, sections, and appendices",
         lambda: ("01-One.html", "1 Chapter One") in entries
         and ("01-One--first.html", "1.1 First") in entries
         and ("A1-Extra--details.html", "A.1 Details") in entries),
        ("and leaves front and back matter unnumbered",
         lambda: any(t == "To the Reader" for _, t in entries)
         and any(t == "Glossary" for _, t in entries)),
        ("a chapter's opening page is its group line, not a second entry",
         lambda: [t for _, t in entries if t == "1 Chapter One"] ==
         ["1 Chapter One"]),
        ("the EPUB's nav carries the numbers",
         lambda: ">1 Chapter One<" in nav and ">A Extra Material<" in nav
         and ">Contents<" in nav),
        ("and back matter declared by \\backmatter in an unsplit page is "
         "not numbered",
         lambda: ">Glossary<" in nav
         and not re.search(r">\d+ Glossary<", nav)),
        ("and so does the cartridge organization",
         lambda: "<title>1 Chapter One</title>" in manifest
         and "<title>A.1 Details</title>" in manifest),
        ("the output check finds no dead link in the contents page",
         lambda: "link-to-missing" not in second.stderr),
    ]


EDITIONS = {
    "about.md": "# About This Book\n\nFor every edition.\n",
    "about.print.md": "# About This Book\n\nFor the print edition only.\n",
    "access.md": ("# Accessibility\n\nChecked. See [about](https://openstax.org"
                  "/books/x/pages/about#here) and [not ours](https://openstax.org"
                  "/books/x/pages/elsewhere).\n\n"
                  "::: {targets=\"web\"}\nUse the web edition with a screen "
                  "reader.\n:::\n\n::: {targets=\"!web\"}\nThis edition was "
                  "validated.\n:::\n"),
    "front.html": "<!DOCTYPE html><html lang=\"en\"><head><title>Front</title>"
                  "</head><body><h1>Front</h1><p>Web front.</p></body></html>\n",
    "front.print.html": "<!DOCTYPE html><html lang=\"en\"><head><title>Front"
                        "</title></head><body><h1>Front</h1><p>Print front."
                        "</p></body></html>\n",
    "titled.md": "---\ntitle: Titled\nsubtitle: A subtitle\n---\n\nBody.\n",
}


def case_editions(work):
    """Two editions from one directory: a variant file, a passage for
    some targets, a hand-written variant, and the title-block switch."""
    os.makedirs(work, exist_ok=True)
    for name, text in EDITIONS.items():
        # A finished page and its variant live in _pt/.
        if name.startswith("front"):
            name = os.path.join("_pt", name)
            os.makedirs(place(work, "_pt"), exist_ok=True)
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    result = convert(work, "targets:\n  web:\n    format: html\n"
                           "  print:\n    format: html\n"
                           "    title_block: \"off\"\n"
                           "  epub:\n    format: epub3\n", fixtures=())

    def page(target, stem):
        return read(work, target, stem + ".html") if exists(
            work, target, stem + ".html") else ""
    return [
        ("the run succeeds", lambda: result.returncode == 0),
        ("a publisher link to a page of the book points at the page here",
         lambda: 'href="about.html#here"' in page("web", "access")
         and "openstax.org/books/x/pages/elsewhere" in page("web", "access")),
        ("a variant file replaces the page for its target only",
         lambda: "For the print edition only." in page("print", "about")
         and "For every edition." in page("web", "about")),
        ("the variant is not a page of its own",
         lambda: not exists(work, "web", "about.print.html")
         and not exists(work, "print", "about.print.html")),
        ("a passage for some targets appears there and nowhere else",
         lambda: "with a screen reader" in page("web", "access")
         and "with a screen reader" not in page("print", "access")
         and "was validated" in page("print", "access")
         and "was validated" not in page("web", "access")),
        ("the targets attribute never reaches the output",
         lambda: "targets=" not in page("web", "access")),
        ("a hand-written variant is copied for its target",
         lambda: "Print front." in page("print", "front")
         and "Web front." in page("web", "front")),
        ("title_block off drops the subtitle for that target",
         lambda: "A subtitle" in page("web", "titled")
         and "A subtitle" not in page("print", "titled")),
    ]


def case_markdown_target(work):
    """Markdown written back as source: read again, it gives the same
    HTML; written again, it is the same file."""
    import filecmp
    first = place(work, "first")
    result = convert(first, "targets:\n  html:\n    format: html\n"
                            "  src:\n    format: markdown\n")
    second = place(work, "second")
    os.makedirs(second, exist_ok=True)
    for name in os.listdir(place(first, "src")):
        src = place(first, "src", name)
        if os.path.isdir(src):
            shutil.copytree(src, place(second, name), dirs_exist_ok=True)
        else:
            shutil.copy(src, place(second, name))
    for name in ("project.yaml", "conversion.yaml"):
        shutil.copy(place(first, name), place(second, name))
    again = started(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"], cwd=second,
        capture_output=True, text=True, stdin=subprocess.DEVNULL)
    compare = started(
        ["python3", os.path.join(ROOT, "util", "compare-output.py"),
         place(first, "html"), place(second, "html")],
        capture_output=True, text=True)
    # A source from Word settles after one write (Word's whitespace,
    # grid-table widths rounded to characters); the second write is the
    # fixed point, so the third must equal it.
    third = place(work, "third")
    os.makedirs(third, exist_ok=True)
    for name in os.listdir(place(second, "src")):
        src = place(second, "src", name)
        if os.path.isdir(src):
            shutil.copytree(src, place(third, name), dirs_exist_ok=True)
        else:
            shutil.copy(src, place(third, name))
    for name in ("project.yaml", "conversion.yaml"):
        shutil.copy(place(first, name), place(third, name))
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                   cwd=third, capture_output=True, text=True,
                   stdin=subprocess.DEVNULL)
    mds = [n for n in os.listdir(place(first, "src"))
           if n.endswith(".md")]
    same = [n for n in mds if filecmp.cmp(place(second, "src", n),
                                          place(third, "src", n),
                                          shallow=False)]
    md = read(first, "src", "tables.md")
    return [
        ("a markdown target writes one file per source",
         lambda: result.returncode == 0 and len(mds) == len(NEEDED)),
        ("the row-header table carries its marker and Word's exact widths, "
         "the caption stays",
         lambda: re.search(r"::: \{\.matrix widths=\"[0-9. ]+\"\}", md)
         and ": Table 1.1" in md),
        ("tables are pipe tables, so no width is rounded to a character",
         lambda: "|---" in md or "|:--" in md or "|--" in md),
        ("the first write is already the fixed point for a widths table",
         lambda: filecmp.cmp(place(first, "src", "tables-b.md"),
                             place(second, "src", "tables-b.md"),
                             shallow=False)),
        ("no scope, wrapper, or bookkeeping reaches the Markdown",
         lambda: "scope=" not in md and "table-wrapper" not in md
         and "data-th" not in md),
        ("read back as a book, the Markdown gives the same HTML",
         lambda: again.returncode == 0 and "Runs agree" in compare.stdout),
        ("the second write is the fixed point: the third equals it",
         lambda: len(same) == len(mds)),
    ]


LIST_STARTS = """\
# Continued Lists

A list going on from the page before, its item repeated.

<ol type="A" start="2"><li>Pluralism<ol start="3"><li>Third question</li>\
<li>Fourth question</li></ol></li></ol>

And one whose letters go on, under a number.

<ol start="5"><li>Regulation<ol type="a" start="2"><li>Labor<ol type="i">\
<li>Hiring</li></ol></li></ol></li></ol>

<blockquote><ol><li>Quoted<ol start="3"><li>Third, quoted</li></ol></li></ol></blockquote>

A definition holds a list as an item does.

<dl><dt>Defined</dt><dd><ol start="6"><li>Sixth, defined</li></ol></dd></dl>

A list in a note.[^listed]

[^listed]: <ol><li>Noted<ol start="7"><li>Seventh, noted</li></ol></li></ol>

And one in a data table's cell, since a table of one cell is laid out, written as HTML.

<table><tr><th>Listed</th></tr><tr><td><ol><li>Celled<ol start="8"><li>Eighth, in a cell</li>\
</ol></li></ol></td></tr></table>

And lists in a quotation and a div that an item holds, which the reader reads as the item's.

<ol><li>Quoting<blockquote><ol start="9"><li>Ninth, quoted in an item</li></ol></blockquote>\
</li><li>Holding<div class="aside"><ol start="10"><li>Tenth, in an item's div</li></ol></div>\
</li></ol>

And one under a bullet.

<ul><li>Bulleted<ol start="11"><li>Eleventh, under a bullet</li></ol></li></ul>
"""

# A nested list whose first item opens with code, which the target can't
# mark in a paragraph of the item's own: the mark a paragraph before it.
# And spans an author wrote that only look like the mark, one whose start
# is no whole number and one holding words, which stay the author's.
LIST_STARTS_CODE = """\
# Code First

<ol><li>Steps<ol start="4"><li><pre><code>make all</code></pre></li>\
<li>Then the rest.</li></ol></li></ol>

1.  Odd
    1.  []{start="3.5"}A start that isn't whole
2.  Spanned
    1.  [Kept words]{start="2"} and more
"""


def case_list_starts(work):
    """A numbered list nested in a list's item and starting past its first
    number, which Pandoc's Markdown reader reads as text since 3.10.1, through
    a Markdown target and back: written from one, its start an empty span
    beside it, it gives the same HTML, and the second write is the first."""
    import filecmp
    first = place(work, "first")
    os.makedirs(first)
    with open(place(first, "lists.md"), "w", encoding="utf-8") as fh:
        fh.write(LIST_STARTS)
    result = convert(first, "targets:\n  html:\n    format: html\n"
                            "  src:\n    format: markdown\n", fixtures=())
    copies = []
    for name in ("second", "third"):
        folder = place(work, name)
        os.makedirs(folder)
        source = copies[-1] if copies else first
        if os.path.isfile(place(source, "src", "lists.md")):
            shutil.copy(place(source, "src", "lists.md"), folder)
        for config in ("project.yaml", "conversion.yaml"):
            shutil.copy(place(first, config), folder)
        run_in(folder)
        copies.append(folder)
    compare = started(
        ["python3", os.path.join(ROOT, "util", "compare-output.py"),
         place(first, "html"), place(copies[0], "html")],
        capture_output=True, text=True)
    md = read(first, "src", "lists.md") if exists(first, "src", "lists.md") else ""
    page = read(copies[0], "html", "lists.html") if exists(copies[0], "html",
                                                              "lists.html") else ""
    coded = place(work, "coded")
    os.makedirs(coded)
    with open(place(coded, "code.md"), "w", encoding="utf-8") as fh:
        fh.write(LIST_STARTS_CODE)
    coded_run = convert(coded, "targets:\n  src:\n    format: markdown\n", fixtures=())
    coded_back = place(work, "coded-back")
    os.makedirs(coded_back)
    if exists(coded, "src", "code.md"):
        shutil.copy(place(coded, "src", "code.md"), coded_back)
    shutil.copy(place(coded, "project.yaml"), coded_back)
    with open(place(coded_back, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    run_in(coded_back)
    code_md = read(coded, "src", "code.md") if exists(coded, "src", "code.md") else ""
    code_page = read(coded_back, "html", "code.html") if exists(coded_back, "html",
                                                                  "code.html") else ""
    return [
        ("the Markdown writes a nested list that starts past one from one, its start an "
         "empty span at its first item, and a list in no item from its own start",
         lambda: result.returncode == 0 and "1.  []{start=\"3\"}Third question" in md
         and "a.  []{start=\"2\"}Labor" in md and "B.  Pluralism" in md
         and "5.  Regulation" in md and "i.  Hiring" in md),
        ("and one in a definition, one nested in a note's list or a cell's, one in a quotation "
         "or a div an item holds, and one under a bullet, as the reader reads them as an item's",
         lambda: "1.  []{start=\"6\"}Sixth, defined" in md
         and "1.  []{start=\"7\"}Seventh, noted" in md
         and "1.  []{start=\"8\"}Eighth, in a cell" in md
         and "1.  []{start=\"9\"}Ninth, quoted in an item" in md
         and "1.  []{start=\"10\"}Tenth, in an item's div" in md
         and "1.  []{start=\"11\"}Eleventh, under a bullet" in md),
        ("read back as a book, each list starts where it did, the span gone, a quoted one's "
         "too, and those in a definition, a note, a cell, and a quotation and a div in an item",
         lambda: page.count('start="3"') == 2 and 'start="2"' in page
         and all('<ol start="%d"' % n in page for n in (6, 7, 8, 9, 10, 11))
         and "<span start=" not in page),
        ("an item that opens with code has the mark as a paragraph before the code, and read "
         "back the list starts where it did, the code its first item's, the mark gone",
         lambda: re.search(r'1\.  \[\]\{start="4"\}\n\n +make all', code_md) is not None
         and re.search(r'<ol start="4"[^>]*>\s*<li>\s*<pre', code_page) is not None
         and '<span start="4"' not in code_page and "<p></p>" not in code_page),
        ("an author's span with a start that isn't a whole number, or with words in it, is "
         "no mark, and stays",
         lambda: coded_run.returncode == 0 and '<span start="3.5"></span>' in code_page
         and '<span start="2">Kept words</span>' in code_page),
        ("and the Markdown gives the same HTML",
         lambda: "Runs agree" in compare.stdout),
        ("the second write is the fixed point: the third equals it",
         lambda: filecmp.cmp(place(copies[0], "src", "lists.md"),
                             place(copies[1], "src", "lists.md"), shallow=False)
         if exists(copies[1], "src", "lists.md") else False),
    ]


# Marks that end in a line break, which Pandoc's Markdown writer closes
# after the break's backslash and its AsciiDoc writer after its " +", where
# their readers take the mark for text; and a span's, which both write so
# that their readers take it back.
MARK_BREAKS = """\
# Marks and Breaks

Before *for any\\
*after, **bold then\\
**after, ***both\\
***after, ~~struck\\
~~out, [under\\
]{.underline}lined, [small\\
]{.smallcaps}caps, and [a span\\
]{lang=fr}here.
"""


def case_mark_breaks(work):
    """A mark that ends in a line break, through a Markdown target and an
    AsciiDoc target and back: each mark closed before the break, so its
    reader takes it back, and a span's break left inside it."""
    first = place(work, "first")
    os.makedirs(first)
    with open(place(first, "marks.md"), "w", encoding="utf-8") as fh:
        fh.write(MARK_BREAKS)
    result = convert(first, "targets:\n  src:\n    format: markdown\n"
                            "  adoc:\n    format: asciidoc\n", fixtures=())
    md = read(first, "src", "marks.md") if exists(first, "src", "marks.md") else ""
    adoc = read(first, "adoc", "marks.adoc") if exists(first, "adoc", "marks.adoc") else ""
    # A span with no attributes ending a mark, as Pandoc's HTML reader reads
    # <em><span>...<br></span></em>.
    page = place(work, "page")
    os.makedirs(page)
    with open(place(page, "spans.html"), "w", encoding="utf-8") as fh:
        fh.write("<!DOCTYPE html>\n<html lang=\"en\"><head><title>Spans</title></head><body>\n"
                 "<h1>Spans</h1>\n<p>Before <em><span>for any<br></span></em>after.</p>\n"
                 # A break at a mark's start after a space, inside and at the
                 # end of a script, and at a mark's start that opens a
                 # paragraph.
                 "<p>Then <em><br>starts</em> here, x<sup>a<br>b</sup> and "
                 "y<sub>c<br></sub>after.</p>\n"
                 "<p><strong><br>Opens</strong> a paragraph.</p>\n"
                 "</body></html>\n")
    spans = convert(page, "targets:\n  src:\n    format: markdown\n"
                          "  adoc:\n    format: asciidoc\n", fixtures=())
    spans_md = read(page, "src", "spans.md") if exists(page, "src", "spans.md") else ""
    spans_adoc = read(page, "adoc", "spans.adoc") if exists(page, "adoc", "spans.adoc") else ""
    pages = {}
    for name, source, sub, written in (("from-md", first, "src", "marks.md"),
                                       ("from-adoc", first, "adoc", "marks.adoc"),
                                       ("spans-md", page, "src", "spans.md"),
                                       ("spans-adoc", page, "adoc", "spans.adoc")):
        folder = place(work, name)
        os.makedirs(folder)
        if exists(source, sub, written):
            shutil.copy(place(source, sub, written), folder)
        shutil.copy(place(source, "project.yaml"), folder)
        with open(place(folder, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        run_in(folder)
        html = written.rsplit(".", 1)[0] + ".html"
        pages[name] = read(folder, "html", html) if exists(folder, "html", html) else ""

    def marked_again(page, *marks):
        body = re.sub(r"\s+", " ", page)
        return all(re.search(r"<%s>%s</%s>(?:</\w+>)*<br ?/?> ?\w" % (tag, words, tag), body)
                   for tag, words in marks)
    return [
        ("the Markdown target closes each mark before its line break, a mark in a mark too, "
         "where Pandoc's writer closes it after the break's backslash; a span's break stays "
         "inside it, small caps' too, which it writes as a span",
         lambda: result.returncode == 0
         and all(s in md for s in ("*for any*\\\n", "**bold then**\\\n", "***both***\\\n",
                                   "~~struck~~\\\n", "[under]{.underline}\\\n"))
         and all(s in md for s in ('[small\\\n]{.smallcaps}', '[a span\\\n]{lang="fr"}'))),
        ("and one at the end of a span with no attributes that ends a mark, from an HTML page",
         lambda: spans.returncode == 0 and "Before *for any*\\\nafter." in spans_md
         and "Before _for any_ +\nafter." in spans_adoc),
        ("a script with a line break in it or at its end is cut there, the break between its "
         "pieces, by both targets, where Pandoc's writers leave it inside, which their readers "
         "take for text",
         lambda: "x^a^\\\n^b^ and y~c~\\\nafter." in spans_md
         and "x^a^ +\n^b^ and y~c~ +\nafter." in spans_adoc),
        ("a break at a mark's start is left in Markdown, whose reader takes it back, and in "
         "AsciiDoc goes before the mark, which can't open on the break's space, an {empty} "
         "before it where it then starts the paragraph",
         lambda: "Then *\\\nstarts* here" in spans_md and "**\\\nOpens** a" in spans_md
         and re.search(r"Then +\+\n_starts_ here", spans_adoc)
         and "{empty} +\n*Opens* a" in spans_adoc),
        ("read back, each is its mark again, a script's pieces too, with the break, and none "
         "of their characters is text",
         lambda: all(re.search(pattern, re.sub(r"\s+", " ", pages[name]))
                     for name in ("spans-md", "spans-adoc")
                     for pattern in (r"x<sup>a</sup><br ?/?> ?<sup>b</sup> and "
                                     r"y<sub>c</sub><br ?/?> ?after\.",
                                     r"Then ?(<br ?/?> ?<em>|<em><br ?/?> ?)starts</em> here",
                                     r"<p>(<br ?/?> ?<strong>|<strong><br ?/?> ?)Opens</strong> a"))
         and not any(re.search(r"[_^~+*]|\{empty\}",
                               re.sub(r"<[^>]*>", "", pages[name].split("</h1>", 1)[-1]
                                      .split("</main>", 1)[0]))
                     for name in ("spans-md", "spans-adoc"))),
        ("and the AsciiDoc target before its \" +\", where Pandoc's writer puts that inside it",
         lambda: all(s in adoc for s in ("_for any_ +\n", "*bold then* +\n",
                                         "[line-through]#struck# +\n",
                                         "[.underline]#under# +\n",
                                         "[smallcaps]#small# +\n"))),
        ("read back, each is its mark again, the line break after it, and none of their "
         "characters is text",
         lambda: marked_again(pages["from-md"], ("em", "for any"), ("strong", "bold then"),
                              ("em", "both"), ("del", "struck"), ("u", "under"))
         and marked_again(pages["from-adoc"], ("em", "for any"), ("strong", "bold then"),
                          ("em", "both"))
         and re.search(r'<span class="smallcaps">small</span><br ?/?> ?\w',
                       re.sub(r"\s+", " ", pages["from-adoc"]))
         and re.search(r'<span class="smallcaps">small<br ?/?> ?</span>\w',
                       re.sub(r"\s+", " ", pages["from-md"]))
         and not re.search(r"\*\*?for|any\*|then\*|both\*|~~|\+</|then \+", pages["from-md"]
                           + pages["from-adoc"])),
    ]


def wide_table(caption, columns, first):
    """A table of the columns given, a header row and a row whose first
    cell is the HTML given."""
    head = "".join("<th>H%d</th>" % i for i in range(columns))
    cells = "".join("<td>c%d</td>" % i for i in range(1, columns))
    return ("<table><caption>%s</caption><tr>%s</tr><tr><td>%s</td>%s</tr></table>\n"
            % (caption, head, first, cells))


WIDE_TABLES = ("<!DOCTYPE html>\n<html lang=\"en\"><head><title>Wide</title></head><body>\n"
               "<h1>Wide</h1>\n"
               + wide_table("Broken", 10, "one<br>two")
               + wide_table("Paragraphs", 11, "<p>three</p><p>four</p>")
               + wide_table("Nine", 9, "five<br>six")
               + wide_table("Plain", 10, "seven")
               + "</body></html>\n")


def case_wide_tables(work):
    """A table of ten columns or more with a line break or a second
    paragraph in a cell, through a Markdown target and back: Pandoc's
    writer before 3.13 writes it as the text [TABLE], so the target
    writes it as HTML there."""
    first = place(work, "first")
    os.makedirs(first)
    with open(place(first, "wide.html"), "w", encoding="utf-8") as fh:
        fh.write(WIDE_TABLES)
    result = convert(first, "targets:\n  html:\n    format: html\n"
                            "  src:\n    format: markdown\n", fixtures=())
    md = read(first, "src", "wide.md") if exists(first, "src", "wide.md") else ""
    second = place(work, "second")
    os.makedirs(second)
    if md:
        shutil.copy(place(first, "src", "wide.md"), second)
    shutil.copy(place(first, "project.yaml"), second)
    with open(place(second, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    again = run_in(second)
    compare = started(
        ["python3", os.path.join(ROOT, "util", "compare-output.py"),
         place(first, "html"), place(second, "html")],
        capture_output=True, text=True)
    version = started(["pandoc", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    grid_at_any_width = tuple(int(p) for p in re.findall(r"\d+", version)[:2]) >= (3, 13)
    grids = re.findall(r"^\+=+\+", md, re.M)
    return [
        ("a table of ten columns or more with a line break or a second paragraph in a cell "
         "is written whole, where Pandoc's writer before 3.13 writes it as [TABLE]: a grid "
         "table with 3.13 on, and HTML before",
         lambda: result.returncode == 0 and "[TABLE]" not in md
         and all(s in md for s in ("one", "two", "three", "four"))
         and md.count("```{=html}") == (0 if grid_at_any_width else 2)
         and len(grids) == (3 if grid_at_any_width else 1)),
        ("a table of nine columns is a grid table, and a plain one of ten a pipe table, "
         "with either",
         lambda: re.search(r"^\| five\\ +\|", md, re.M)
         and re.search(r"^\| seven +\| c1 +\|", md, re.M)
         and re.search(r"^\|-+\|", md, re.M)),
        ("read back as a book, the Markdown gives the same HTML",
         lambda: again.returncode == 0 and "Runs agree" in compare.stdout),
    ]


MERGE_BOOK = {
    "ch1.md": ("# Chapter One\n\nIntro.\n\n## First\n\nA. See "
               "[Second](ch1--second.html) and [Two](ch2.html).\n\n"
               "### Deeper\n\nD.\n\n## Second\n\n[]{#dup}B [x](#dup).\n"),
    "ch2.md": "# Chapter Two\n\n## Only\n\n[]{#dup}C [y](#dup).\n",
}


def case_merge(work):
    """A markdown target that merges: one file per chapter."""
    os.makedirs(work, exist_ok=True)
    for name, text in MERGE_BOOK.items():
        with open(place(work, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    result = convert(work, "defaults:\n  pages:\n    split_level: 2\n"
                           "targets:\n  src:\n    format: markdown\n"
                           "    merge: groups\n", fixtures=())
    one = read(work, "src", "ch1.md") if exists(work, "src", "ch1.md") else ""
    two = read(work, "src", "ch2.md") if exists(work, "src", "ch2.md") else ""
    levels = [len(m.group(1)) for m in re.finditer(r"^(#+) ", one, re.M)]
    # Two groups whose pages are all one source's: neither file holds all
    # of the source's pages, so neither is named for it, and both survive.
    single = work + "-one-source"
    os.makedirs(single)
    with open(place(single, "book.md"), "w", encoding="utf-8") as fh:
        fh.write("# Book\n\nIntro.\n\n## One\n\nA.\n\n## Two\n\nB.\n")
    with open(place(single, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.halves\n  title: Halves\n"
                 "  contents:\n    - title: First Half\n      items: [book, book--one]\n"
                 "    - title: Second Half\n      items: [book--two]\n")
    convert(single, "defaults:\n  pages:\n    split_level: 2\n"
                    "targets:\n  src:\n    format: markdown\n    merge: groups\n",
            project=False, fixtures=())
    halves = {n: read(single, "src", n) for n in os.listdir(place(single, "src"))
              if n.endswith(".md")} if exists(single, "src") else {}
    return [
        ("the run succeeds", lambda: result.returncode == 0),
        ("a chapter's pages come back as one file",
         lambda: one and two
         and not exists(work, "src", "ch1--first.md")),
        ("the file is titled for the chapter, its pages are sections",
         lambda: "title: Chapter One" in one
         and "## First {#ch1--first}" in one),
        ("nesting follows the book, not the page count",
         lambda: levels == [2, 3, 2]),
        ("a link to a merged page becomes a link inside the file",
         lambda: "](#ch1--second)" in one),
        # ch2 kept no page of its own, so a link to it lands on its first
        # piece, which the merge then finds inside ch2.md.
        ("a link to another file names that file, where its target went",
         lambda: "](ch2.md#ch2--only)" in one),
        ("two groups from one source get a file each, not one file",
         lambda: len(halves) == 2 and "book.md" not in halves
         and any("A." in t and "B." not in t for t in halves.values())
         and any("B." in t and "A." not in t for t in halves.values())),
        ("an id two pages shared is renamed, and its page's link follows",
         lambda: one.count("#dup)") == 1 and two.count("#dup)") == 1),
    ]



def case_book_name(work):
    """Where the book is named: project.yaml for both halves, or a half's
    own project: block, files that disagree stopping the run. A target that
    writes a book takes a master's title with a warning and isn't written
    with nothing to name it; the first run writes project-sample.yaml and
    the commands for the other two samples, which --init writes keeping
    what the files set."""
    import yaml
    import zipfile

    def book(name, files):
        """A book of two pages and the files given, None leaving one out."""
        folder = place(work, name)
        os.makedirs(folder)
        pages = {"one.md": "---\ntitle: One\nlang: en\n---\n\n# One\n\nText.\n",
                 "two.md": "---\ntitle: Two\nlang: en\n---\n\n# Two\n\nMore.\n"}
        for file, text in dict(pages, **files).items():
            if text is None:
                continue
            with open(place(folder, file), "w", encoding="utf-8") as fh:
                fh.write(text)
        done = started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
                              cwd=folder, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        return folder, done, done.stdout + done.stderr

    both = "targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n"
    bare, bare_run, bare_said = book("bare", {"conversion.yaml": both})
    moved, moved_run, moved_said = book("moved", {
        "conversion.yaml": both,
        "packaging.yaml": "project:\n  identifier: org.example.moved\n"
                          "  title: The Moved Book\n"})
    adoc, adoc_run, adoc_said = book("adoc", {
        "conversion.yaml": both,
        "index.adoc": "= The Master Book\nAnn Author\n:lang: en\n\n"
                      "include::three.adoc[]\n",
        "three.adoc": "= Three\n\nText.\n"})
    alone, alone_run, alone_said = book("alone", {
        "conversion.yaml": "targets:\n  epub:\n    format: epub3\n"})
    named_conv = ("project:\n  identifier: org.example.conv\n"
                  "  title: The Conv Book\n  contents: [two, one]\n")
    conv, conv_run, conv_said = book("conv", {"conversion.yaml": named_conv + both})
    # The same with a page in French: the note names the EPUB, not the
    # cartridge the run doesn't build.
    conv_fr, conv_fr_run, conv_fr_said = book("conv-fr", {
        "conversion.yaml": named_conv + both,
        "two.md": "---\ntitle: Deux\nlang: fr\n---\n\n# Deux\n\nPlus.\n"})
    # And named nowhere, with an html target alone: none at all.
    bare_fr, bare_fr_run, bare_fr_said = book("bare-fr", {
        "conversion.yaml": "targets:\n  html:\n    format: html\n",
        "two.md": "---\ntitle: Deux\nlang: fr\n---\n\n# Deux\n\nPlus.\n"})
    conv2, conv2_run, conv2_said = book("conv2", {
        "conversion.yaml": named_conv + both,
        "packaging.yaml": "defaults:\n  version: \"2.0\"\n"})
    agree, agree_run, agree_said = book("agree", {
        "conversion.yaml": named_conv + both,
        "packaging.yaml": "project:\n  identifier: org.example.conv\n"
                          "  title: The Conv Book\n"})
    differ, differ_run, differ_said = book("differ", {
        "conversion.yaml": named_conv + both,
        "packaging.yaml": "project:\n  identifier: org.example.conv\n"
                          "  title: Another Book\n"})
    over, over_run, over_said = book("over", {
        "conversion.yaml": both,
        "project.yaml": "project:\n  identifier: org.example.o\n  title: O\n"
                        "  language: en\n",
        "packaging.yaml": "project:\n  language: de\n"})
    untitled, untitled_run, untitled_said = book("untitled", {
        "conversion.yaml": both,
        "project.yaml": "project:\n  identifier: org.example.u\n  title: Untitled\n"})
    lone, lone_run, lone_said = book("lone", {"conversion.yaml": both, "two.md": None})
    checked = place(work, "checked")
    os.makedirs(checked)
    for file, text in {"index.adoc": "= A Checked Book\n\ninclude::b.adoc[]\n\n"
                                     "include::a.adoc[]\n",
                       "a.adoc": "= A\n\nText.\n", "b.adoc": "= B\n\nText.\n"}.items():
        with open(place(checked, file), "w", encoding="utf-8") as fh:
            fh.write(text)
    started(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet", "--check-only"],
                   cwd=checked, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    title = ""
    epubs = glob.glob(place(adoc, "epub", "*.epub"))
    if epubs:
        with zipfile.ZipFile(epubs[0]) as z:
            opf = [n for n in z.namelist() if n.endswith(".opf")]
            title = z.read(opf[0]).decode("utf-8") if opf else ""
    # --init: each sample keeps what its file sets, and the project block
    # stays where it is.
    init = started(["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox",
                           "-d", moved,
                           "--init"], capture_output=True, text=True)
    with open(place(bare, "conversion.yaml"), "a", encoding="utf-8") as fh:
        fh.write("defaults:\n  footer: Our footer.\n")
    conversion_init = started(
        ["python3", os.path.join(BIN, "read-conversion-config.py"), "-d", bare,
         "--init"], capture_output=True, text=True)
    before_init = read(bare, "project-sample.yaml") if exists(bare, "project-sample.yaml") else ""
    bare_init = started(["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox",
                                "-d", bare,
                                "--init"], capture_output=True, text=True)
    # --init with one package chosen writes its overrides in its own block,
    # and with no pages, a project block's contents as declared.
    two = place(work, "two-packages")
    os.makedirs(two)
    with open(place(two, "packaging.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.two\n  title: Two\n"
                 "  contents: [b, a]\ntargets:\n  cartridge:\n"
                 "    format: common-cartridge\n    version: \"2.5\"\n"
                 "  zipped:\n    format: zip\n")
    two_init = started(["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox",
                               "-d", two, "--init", "--target", "cartridge"],
                              capture_output=True, text=True)

    def sample(folder, name):
        path = place(folder, name)
        return yaml.safe_load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    return [
        ("with nothing naming the book, the EPUB isn't written, the pages are, "
         "and the run says where the title goes and ends in an error",
         lambda: bare_run.returncode != 0
         and not glob.glob(place(bare, "epub", "*.epub"))
         and exists(bare, "html", "one.html")
         and "target epub needs the book's title" in bare_said),
        ("and the first run writes project-sample.yaml, with the commands "
         "that write the other two samples",
         lambda: exists(bare, "project-sample.yaml")
         and "writes packaging-sample.yaml" in bare_said
         and "writes conversion-sample.yaml" in bare_said),
        ("a book named only in packaging.yaml gets its cartridge, with no "
         "note, and the EPUB isn't written, the run saying where conversion "
         "reads the name",
         lambda: exists(moved, "imsmanifest.xml")
         and not glob.glob(place(moved, "epub", "*.epub"))
         and "where conversion reads it too" in moved_said
         and "NOTE" not in moved_said and moved_run.returncode != 0),
        ("an AsciiDoc master's title names the EPUB, and the run says so",
         lambda: "The Master Book" in title
         and "is titled \"The Master Book\", as the master AsciiDoc file says"
         in adoc_said),
        ("and the project's sample has the master's title and author",
         lambda: sample(adoc, "project-sample.yaml").get("project", {}).get("title")
         == "The Master Book"
         and sample(adoc, "project-sample.yaml")["project"].get("authors") == ["Ann Author"]),
        ("with no html target, the run writes the project's sample itself",
         lambda: alone_run.returncode != 0 and exists(alone, "project-sample.yaml")),
        ("--init writes packaging-sample.yaml with the block packaging.yaml "
         "holds, and no project sample beside it",
         lambda: init.returncode == 0
         and sample(moved, "packaging-sample.yaml").get("project", {}).get("title")
         == "The Moved Book"),
        ("and without a block it writes none, and a project sample beside it",
         lambda: bare_init.returncode == 0
         and "project" not in sample(bare, "packaging-sample.yaml")
         and exists(bare, "project-sample.yaml")),
        ("--init keeps the project sample a run wrote",
         lambda: "Kept" in bare_init.stdout
         and read(bare, "project-sample.yaml") == before_init),
        ("--init writes a chosen package's settings in its block, not as the "
         "defaults, and declared contents with no pages as declared",
         lambda: two_init.returncode == 0
         and sample(two, "packaging-sample.yaml")["defaults"]["version"] != "2.5"
         and sample(two, "packaging-sample.yaml")["targets"]["cartridge"]["version"] == "2.5"
         and sample(two, "packaging-sample.yaml")["project"]["contents"] == ["b", "a"]),
        ("a book named in conversion.yaml's block, with no packaging.yaml, "
         "gets its EPUB, no note, and no cartridge, and that's no error",
         lambda: glob.glob(place(conv, "epub", "*.epub"))
         and conv_run.returncode == 0 and "NOTE" not in conv_said
         and "nothing is packaged" in conv_said
         and not exists(conv, "imsmanifest.xml")),
        ("and its note on a page in another language names its EPUB as the whole book, "
         "and no cartridge",
         lambda: conv_fr_run.returncode == 0 and "nothing is packaged" in conv_fr_said
         and "Every output marks it in that language; the book as a whole, in its EPUB, "
             "stays en." in conv_fr_said),
        ("and with the book named nowhere, it names no cartridge, the packager having no "
         "name for one",
         lambda: re.search(r"two in fr \(its file\)\. Every output marks it in that "
                           r"language\.$", bare_fr_said, re.M)
         and not exists(bare_fr, "imsmanifest.xml")),
        ("with a packaging.yaml that doesn't name it, packaging stops, saying "
         "conversion.yaml names it, and the project's sample carries its values",
         lambda: conv2_run.returncode != 0
         and "names it for conversion alone" in conv2_said
         and sample(conv2, "project-sample.yaml")["project"]["title"] == "The Conv Book"
         and sample(conv2, "project-sample.yaml")["project"]["contents"] == ["two", "one"]),
        ("two blocks that agree build everything, with a note that "
         "project.yaml would say it once",
         lambda: agree_run.returncode == 0 and exists(agree, "imsmanifest.xml")
         and glob.glob(place(agree, "epub", "*.epub"))
         and "each describe the book in a project: block. They agree" in agree_said),
        ("two that disagree stop the run before anything is converted, "
         "naming both files",
         lambda: differ_run.returncode != 0 and not exists(differ, "html")
         and "'The Conv Book' in" in differ_said and "'Another Book' in" in differ_said),
        ("and so does packaging.yaml disagreeing with project.yaml, which the "
         "packager alone stops for too",
         lambda: over_run.returncode != 0 and not exists(over, "html")
         and "project.language is 'en'" in over_said
         and "project.language is 'en'" in started(
             ["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox", "-d", over, "--init"],
             capture_output=True, text=True).stderr),
        ("a title left at the default names nothing: the EPUB isn't written, "
         "and the run says to set it in project.yaml",
         lambda: not glob.glob(place(untitled, "epub", "*.epub"))
         and "Set title in project.yaml" in untitled_said
         and "doesn't set the book's title" in untitled_said),
        ("a book of one page is titled by it, in the EPUB and the sample",
         lambda: glob.glob(place(lone, "epub", "*.epub"))
         and "as its one page says" in lone_said
         and sample(lone, "project-sample.yaml")["project"]["title"] == "One"),
        ("a master's order is written with --check-only, which packages nothing",
         lambda: sample(checked, "project-sample.yaml").get("project", {}).get("contents")
         == ["b", "a"]),
        ("conversion's --init writes conversion-sample.yaml with the file's "
         "own values, and leaves conversion.yaml as it was",
         lambda: conversion_init.returncode == 0
         and sample(bare, "conversion-sample.yaml")["defaults"]["footer"]
         == "Our footer."
         and "epub" in sample(bare, "conversion-sample.yaml")["targets"]
         and read(bare, "conversion.yaml").endswith("footer: Our footer.\n")),
    ]


def case_include_all_html(work):
    """A page contents doesn't list, left out, and appended by
    --include-all-html, the option's name, and by --includeallhtml, its old
    name, which works, with a warning, until it goes after 1.0."""
    # A project whose pages target holds two pages, as a run leaves them.
    pages = os.path.join(work, "output", "html")
    os.makedirs(os.path.join(work, "src", "book"))
    os.makedirs(pages)
    # The packager run by hand takes no output/ a run didn't make.
    laidout.run_made(work)
    for name in ("one", "two"):
        with open(os.path.join(pages, name + ".html"), "w", encoding="utf-8") as fh:
            fh.write('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
                     f"<title>Page {name}</title></head>\n<body><main>"
                     f"<h1>Page {name}</h1><p>Text.</p></main></body></html>\n")
    with open(place(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.adopt\n"
                 "  title: The Adopted Book\n  contents: [one]\n")

    def package(manifest, *options):
        """The packager run by hand, and the manifest it wrote kept under
        the name given."""
        done = started(
            ["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox", "-d", work] + list(options),
            capture_output=True, text=True)
        written = os.path.join(work, "output", "packages", "cartridge", "imsmanifest.xml")
        if os.path.exists(written):
            os.replace(written, os.path.join(work, manifest))
        return done
    plain = package("plain.xml")
    new = package("new.xml", "--include-all-html")
    old = package("old.xml", "--includeallhtml")
    usage = started(["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox", "--help"],
                           capture_output=True, text=True)

    def manifest(name):
        return read(work, name) if os.path.exists(os.path.join(work, name)) else ""
    return [
        ("a page contents doesn't list is left out, the run naming the option "
         "that appends it",
         lambda: plain.returncode == 0 and "one.html" in manifest("plain.xml")
         and "two.html" not in manifest("plain.xml")
         and "  two.html\n  Use --include-all-html to append them." in plain.stderr),
        ("--include-all-html appends it, with no warning",
         lambda: new.returncode == 0 and "two.html" in manifest("new.xml")
         and "WARNING" not in new.stderr.replace("WARNING: --no-sandbox:", "")),
        ("--includeallhtml, its old name, does the same, with one warning "
         "naming the new name",
         lambda: old.returncode == 0 and manifest("old.xml") == manifest("new.xml")
         and old.stderr.count("WARNING: --includeallhtml is deprecated and goes "
                              "after 1.0: use --include-all-html") == 1),
        ("--help names the new name alone",
         lambda: usage.returncode == 0 and "--include-all-html" in usage.stdout
         and "includeallhtml" not in usage.stdout),
    ]

def case_own_files(work):
    """A book's own template, stylesheet, and Word reference document,
    kept in a folder beside its configuration: html.template on every
    page an html target writes (its pages, its contents, its Notes page),
    a partial beside it read, as one beside pdf.template is,
    html.css after TextbookImprover's stylesheet in each page's head,
    docx.reference_doc's styles in each Word file, epub.css last in the
    EPUB's stylesheet, and pdf.template the latex target's master, with
    the run's font line still added before its fonts partial. A target
    that names none has none of them. A template in Pandoc's user data
    folder or in a folder PANDOC_DATA_DIRS names is read by no target,
    nor an init.lua there run, and the run says so. A file that doesn't
    exist stops the run, and so does one beside the sources with a
    source's extension, which the run would read as a page."""
    pandoc = shutil.which("pandoc")
    if not pandoc:
        return []
    # Pandoc's own, as the documentation says to start from them; an empty
    # data folder, so that nothing on this machine is read.
    empty = place(work, "empty")
    os.makedirs(empty, exist_ok=True)

    def default(*argument):
        return started([pandoc, "--data-dir", empty, *argument],
                              capture_output=True, check=True).stdout

    html5 = default("-D", "html5").decode().replace(
        "<body>", "<body><p>OWN-HTML-TEMPLATE</p>\n${own-part.html()}", 1)
    latex = default("-D", "latex").decode().replace(
        "\\begin{document}", "\\begin{document}\n% OWN-LATEX-TEMPLATE\n${own-part.latex()}", 1)
    reference = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(default("--print-default-data-file",
                                            "reference.docx"))) as old, \
            zipfile.ZipFile(reference, "w", zipfile.ZIP_DEFLATED) as new:
        for item in old.infolist():
            data = old.read(item.filename)
            if item.filename == "word/styles.xml":
                data = data.replace(b"</w:styles>", b'<w:style w:type="paragraph" '
                                    b'w:customStyle="1" w:styleId="OwnMarker">'
                                    b'<w:name w:val="Own Marker"/></w:style></w:styles>')
            new.writestr(item, data)
    own_files = {"templates/page.html": html5.encode(),
                 "templates/own-part.html": b"<p>OWN-HTML-PARTIAL</p>\n",
                 "templates/book.latex": latex.encode(),
                 "templates/own-part.latex": b"% OWN-LATEX-PARTIAL\n",
                 "templates/page.css": b"p { color: rebeccapurple; } /* OWN-HTML-CSS */\n",
                 "templates/epub.css": b"p { color: teal; } /* OWN-EPUB-CSS */\n",
                 "templates/reference.docx": reference.getvalue()}

    def book(name, config, files=None, env=None):
        folder = place(work, name)
        for path, data in dict({
                "ch1.md": b"# Chapter One\n\nOpening.[^1]\n\n[^1]: A note.\n",
                "ch2.md": b"# Chapter Two\n\nTwo.\n",
                "project.yaml": b"project:\n  identifier: org.example.own\n"
                                b"  title: Own Files\n  contents:\n    - generate: toc\n"
                                b"    - title: Part\n      items: [ch1, ch2]\n",
                "conversion.yaml": config.encode()}, **(files or {})).items():
            os.makedirs(os.path.dirname(place(folder, path)), exist_ok=True)
            with open(place(folder, path), "wb") as fh:
                fh.write(data)
        result = started(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick", "--quiet"],
            cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            env=dict(os.environ, **(env or {})))
        return folder, result

    own, result = book("own", "defaults:\n  notes:\n    placement: book\n"
                       "targets:\n  html:\n    format: html\n"
                       "    html:\n      template: templates/page.html\n"
                       "      css: templates/page.css\n"
                       "  plain:\n    format: html\n"
                       "  word:\n    format: docx\n"
                       "    docx:\n      reference_doc: templates/reference.docx\n"
                       "  epub:\n    format: epub3\n    epub:\n      css: templates/epub.css\n"
                       "  tex:\n    format: latex\n"
                       "    pdf:\n      template: templates/book.latex\n", own_files)

    def pages(target):
        return {name: read(own, target, name)
                for name in ("ch1.html", "ch2.html", "toc.html", "notes.html")
                if exists(own, target, name)}

    def own_css_last(text):
        at = text.find("OWN-HTML-CSS")
        return 0 < text.find("From the book's html.css") < at < text.find("</style>", at)

    def styles(name):
        with zipfile.ZipFile(place(own, "word", name)) as z:
            return z.read("word/styles.xml").decode("utf-8")

    def epub_css():
        found = glob.glob(place(own, "epub", "*.epub"))
        if not found:
            return ""
        with zipfile.ZipFile(found[0]) as z:
            return "".join(z.read(n).decode("utf-8") for n in z.namelist()
                           if n.endswith(".css"))

    def master():
        found = [p for p in glob.glob(place(own, "tex", "*.tex"))
                 if "\\begin{document}" in read(p)]
        return read(found[0]) if len(found) == 1 else ""

    # Pandoc's folders, each with a template that would mark a page and an
    # init.lua that would stop Pandoc, were either read.
    marked = html5.replace("OWN-HTML-TEMPLATE", "PANDOC-FOLDER-TEMPLATE").encode()
    user = place(work, "xdg")
    dirs = place(work, "dirs")
    for folder in (place(user, "pandoc"), dirs):
        os.makedirs(place(folder, "templates"), exist_ok=True)
        with open(place(folder, "templates", "default.html5"), "wb") as fh:
            fh.write(marked)
        with open(place(folder, "init.lua"), "w", encoding="utf-8") as fh:
            fh.write('error("PANDOC-FOLDER-INIT")\n')
    folders, kept_out = book("folders", "targets:\n  html:\n    format: html\n"
                             "  epub:\n    format: epub3\n",
                             env={"XDG_DATA_HOME": user, "PANDOC_DATA_DIRS": dirs})
    said = kept_out.stdout + kept_out.stderr

    def anywhere(folder, word):
        for root, _, names in os.walk(folder):
            for name in names:
                with open(place(root, name), "rb") as fh:
                    data = fh.read()
                if word.encode() in data:
                    return True
                if name.endswith(".epub"):
                    with zipfile.ZipFile(place(root, name)) as z:
                        if any(word.encode() in z.read(n) for n in z.namelist()):
                            return True
        return False

    _, missing = book("missing", "targets:\n  html:\n    format: html\n"
                      "    html:\n      css: templates/none.css\n")
    return [
        ("a book's own files convert", lambda: result.returncode == 0),
        ("html.template is every page's an html target writes: its pages, its "
         "contents, and its Notes page",
         lambda: len(pages("html")) == 4
         and all("OWN-HTML-TEMPLATE" in t and "OWN-HTML-PARTIAL" in t
                 for t in pages("html").values())),
        ("html.css is in each page's head, after TextbookImprover's stylesheet",
         lambda: all(own_css_last(t) for t in pages("html").values())),
        ("a target that names neither has neither",
         lambda: len(pages("plain")) == 4
         and not any("OWN-" in t for t in pages("plain").values())),
        ("docx.reference_doc's styles are each Word file's",
         lambda: all("Own Marker" in styles(n) for n in ("ch1.docx", "ch2.docx"))),
        ("epub.css is last in the EPUB's stylesheet",
         lambda: "OWN-EPUB-CSS" in epub_css()
         and epub_css().rstrip().endswith("/* OWN-EPUB-CSS */")),
        ("pdf.template is the latex target's master, with the font line added "
         "before its fonts partial",
         lambda: "OWN-LATEX-TEMPLATE" in master() and "oerfonts" in master()),
        ("a partial beside either template is read, as Pandoc reads one beside a "
         "template",
         lambda: "OWN-LATEX-PARTIAL" in master()
         and all("OWN-HTML-PARTIAL" in t for t in pages("html").values())),
        ("with Pandoc's folders holding a template and an init.lua, the book "
         "converts, as though they were empty",
         lambda: kept_out.returncode == 0
         and exists(folders, "html", "ch1.html")
         and not anywhere(folders, "PANDOC-FOLDER-TEMPLATE")),
        ("and the run says what it left out, and where to name a template instead",
         lambda: "PANDOC_DATA_DIRS is set" in said
         and "default.html5 isn't read" in said and "html.template" in said
         and "init.lua isn't run" in said),
        ("a file that doesn't exist stops the run",
         lambda: missing.returncode != 0
         and "html.css is templates/none.css for target html, which doesn't exist"
         in missing.stdout + missing.stderr),
    ]


def case_pdfa4f_notes(work):
    """A part's own PDF that declares PDF/A-4f and holds a note in the
    name tree, through an html target. A note in plain text whose words
    the list doesn't have (a new LaTeX's) is kept by both options and
    warned of, the copy keeping it (its metadata's strip aside), with a
    row in the outcome report; a file of the note's name holding markup stops
    --no-active-content, and --strip-active-content takes it out and
    puts TextbookImprover's own note in its place, so the copy still
    holds the attached file PDF/A-4f asks for."""
    import csv
    import io
    try:
        import pikepdf
    except ImportError:
        print("  skip  no pikepdf; a PDF/A-4f note isn't checked")
        return []
    sys.path.insert(0, os.path.join(ROOT, "lib"))
    import activecontent
    sources = os.path.join(work, "src", "book")
    os.makedirs(sources)
    packet = ('<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta '
              'xmlns:x="adobe:ns:meta/"><rdf:RDF '
              'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
              'rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/">'
              '<pdfaid:part>4</pdfaid:part><pdfaid:conformance>F</pdfaid:conformance>'
              '</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>')

    def note_pdf(name, body):
        doc = pikepdf.new()
        doc.add_blank_page()
        doc.Root.Metadata = doc.make_indirect(pikepdf.Stream(doc, packet.encode()))
        stream = pikepdf.Stream(doc, body)
        stream.Type = pikepdf.Name.EmbeddedFile
        stream.Subtype = pikepdf.Name("/text/plain")
        spec = doc.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Filespec, F=pikepdf.String("pdf-A4f.txt"),
            UF=pikepdf.String("pdf-A4f.txt"), Desc=pikepdf.String("note about PDF/A-4F"),
            AFRelationship=pikepdf.Name.Unspecified, EF=pikepdf.Dictionary(F=stream)))
        doc.Root.Names = pikepdf.Dictionary(EmbeddedFiles=pikepdf.Dictionary(
            Names=pikepdf.Array([pikepdf.String("pdf-A4f"), spec])))
        doc.save(os.path.join(sources, name))
    plain = (b"The document was declared to be of type PDF/A-4f but has no attachments, "
             b"so a later LaTeX added this file.")
    note_pdf("plain.pdf", plain)
    with open(os.path.join(sources, "one.md"), "w", encoding="utf-8") as fh:
        fh.write("# One\n\nThe [handout](plain.pdf).\n")
    with open(os.path.join(work, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  title: A Book\n  language: en\n")
    with open(os.path.join(work, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")

    def run(*options):
        return started([sys.executable, "-B", os.path.join(BIN, "convert.py"), "--no-sandbox",
                        "--quick", *options], cwd=work, capture_output=True, text=True)

    def outcome():
        path = os.path.join(work, "output", "reports", "book", "active-content-outcome.csv")
        if not os.path.isfile(path):
            return []
        with open(path, encoding="utf-8-sig", newline="") as fh:
            return [(row["What"], row["Outcome"][:12]) for row in csv.DictReader(fh)]

    def copy():
        path = os.path.join(work, "output", "html", "plain.pdf")
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as fh:
            return fh.read()

    def notes(data):
        with pikepdf.open(io.BytesIO(data)) as doc:
            entries, _ = activecontent._name_entries(doc.Root.Names.EmbeddedFiles)
            return [spec.EF.F.read_bytes() for _, spec in entries]
    refused = run("--no-active-content")
    refused_outcome, refused_copy = outcome(), copy()
    stripped = run("--strip-active-content", "--rebuild")
    stripped_outcome, stripped_copy = outcome(), copy()
    note_pdf("plain.pdf", b"<script>alert(1)</script>")
    marked_refused = run("--no-active-content", "--rebuild")
    marked = run("--strip-active-content", "--rebuild")
    marked_copy = copy()
    kept = "a PDF/A-4f note in words the list doesn't have"
    return [
        ("a note in plain text the list doesn't know: --no-active-content builds, warns, "
         "and the copy keeps it, with a row in the outcome report",
         lambda: refused.returncode == 0
         and f"WARNING: --no-active-content: {kept}" in refused.stdout + refused.stderr
         and refused_copy is not None and notes(refused_copy) == [plain] and refused_outcome == [(kept, "kept as it i")]
         or fail(refused.stdout[-1500:] + refused.stderr[-1500:] + repr(refused_outcome))),
        ("and --strip-active-content keeps it the same way, saying so",
         lambda: stripped.returncode == 0
         and f"WARNING: --strip-active-content: {kept} (1)" in stripped.stdout + stripped.stderr
         and "taken out of" not in stripped.stdout + stripped.stderr
         and stripped_copy is not None and notes(stripped_copy) == [plain] and stripped_outcome == [(kept, "kept as it i")]
         or fail(stripped.stdout[-1500:] + stripped.stderr[-1500:] + repr(stripped_outcome))),
        ("a file of the note's name holding markup stops --no-active-content",
         lambda: marked_refused.returncode != 0
         and "attached files" in marked_refused.stdout + marked_refused.stderr
         or fail(marked_refused.stdout[-1500:] + marked_refused.stderr[-1500:])),
        ("and --strip-active-content takes it out, putting TextbookImprover's note in its "
         "place, and says so",
         lambda: marked.returncode == 0 and marked_copy is not None
         and notes(marked_copy) == [activecontent.PDFA4F_NOTE]
         and "WARNING: --strip-active-content: a PDF/A-4f note (1)"
         in marked.stdout + marked.stderr
         or fail(marked.stdout[-1500:] + marked.stderr[-1500:])),
    ]


CASES = [
    ("a bare directory", case_bare),
    ("names that would write outside the book", case_names),
    ("a source whose name begins with \"-\"", case_option_names),
    ("the output check, with --quick and without", case_quick),
    ("where the book is named", case_book_name),
    ("a page contents doesn't list, and --include-all-html", case_include_all_html),
    ("a markdown target that merges", case_merge),
    ("a Markdown target, round trip", case_markdown_target),
    ("a formula's empty row, through Markdown and AsciiDoc", case_empty_rows),
    ("a formula in display style, on a page, in an EPUB, and in Markdown",
     case_display_style),
    ("a span set on a line of its own, and a dark background whose text color was lost",
     case_own_line_spans),
    ("a box that opens with a heading styled in its own right", case_headed_divs),
    ("a <details> box's own colors in dark mode", case_details_colors),
    ("a raw tag written as the page's check read it, own-colors.lua reading only <details> "
     "and <summary>", case_raw_tags_as_checked),
    ("a nested list that starts past one, through Markdown", case_list_starts),
    ("a mark that ends in a line break, through Markdown and AsciiDoc", case_mark_breaks),
    ("a table of ten columns with a line break in a cell, through Markdown", case_wide_tables),
    ("two editions from one directory", case_editions),
    ("roles, numbering, and a contents page", case_structure),
    ("footnote numbering and placement", case_notes),
    ("footnotes grouped as the contents group the pages", case_notes_groups),
    ("a Markdown source", case_markdown),
    ("a book laid out with src/book/ and sidecars/book/", case_tree_layout),
    ("a book and its decks in one project, each a part", case_two_parts),
    ("a target built beside its folder and swapped in", case_built_beside),
    ("a target's archive and a cartridge the same bytes when built again",
     case_archive_dates),
    ("one moment for a run's programs, and a second run building nothing", case_one_moment),
    ("a moment that names none, and one LuaLaTeX can't date a PDF by", case_late_moment),
    ("the build record, of what a run built and with what", case_build_record),
    ("the build record, of what LaTeX built a PDF with", case_build_record_latex),
    ("the build record, of a PDF Pandoc builds itself", case_build_record_pandoc_route),
    ("the build record, of how a package's pages were placed", case_build_record_packages),
    ("the build record, of a program a limit stopped", case_build_record_stops),
    ("the book's people in the cartridge", case_people_cartridge),
    ("the book's identifiers in the cartridge", case_identified_cartridge),
    ("the part's files Windows marks as downloaded, listed", case_downloaded_sources),
    ("a picture's metadata taken out of the outputs", case_metadata_strip),
    ("a part's own files stripped with --strip-sources", case_strip_sources),
    ("a never-packed project's first run", case_source_metadata_first_run),
    ("a strip's work folder a link into the sources", case_strip_work_links),
    ("what the part's files can do besides be read, listed", case_active_content),
    ("what a book's pages hold that can run, refused or stripped", case_active_content_pages),
    ("what the run builds that can run, refused or stripped", case_active_content_built),
    ("raw blocks and linked markup past a page's HTML, refused or stripped",
     case_active_content_kinds),
    ("markup a browser reads otherwise than the check's parser, refused or stripped",
     case_active_content_browser),
    ("a PDF/A-4f note a part's PDF holds, kept or replaced", case_pdfa4f_notes),
    ("a license page by page", case_page_licenses),
    ("a colophon, the book's credits and how a copy was made", case_colophon),
    ("a title page and a verso", case_title_page_and_verso),
    ("an ISBN's hyphens checked against its agency's ranges", case_isbn_hyphens),
    ("a page's author in each target's metadata, its byline shown or not", case_author_byline),
    ("every file a run reads, in the inventory of inputs", case_inputs_traced),
    ("contents that name none of a book part's pages, a stop", case_contents_name_no_page),
    ("the identity check against the project's manifest", case_identity_check),
    ("a new version, and an adaptation, proposed", case_new_version_and_adaptation),
    ("pages for an audience in a cartridge", case_page_audience),
    ("editions for an audience", case_audience_editions),
    ("variant files for an audience", case_audience_variants),
    ("the book's facts in the PDF's XMP", case_xmp_pdf),
    ("a target built again only when what it's built from changed", case_stamps),
    ("a part reads only its own sources", case_reads),
    ("the LaTeX a book supplies reads only what its part may", case_latex_reads),
    ("a run converts in a sandbox", case_sandbox),
    ("what a run shows inside its sandbox", case_sandbox_shown),
    ("a builder run by hand builds in the sandbox too", case_sandbox_by_hand),
    ("a run's programs are held to its limits", case_limits),
    ("a file that isn't what its name says stops the run", case_kinds),
    ("a picture named by URL stops the run", case_remote_pictures),
    ("two books in one project, each a course of its own", case_two_books),
    ("an HTML source", case_html_source),
    ("an AsciiDoc source", case_asciidoc),
    ("two files, one page", case_stem_collisions),
    ("file names lowercased", case_lowercase_names),
    ("images scaled down to a set number of times the width shown", case_downsample),
    ("a photograph turned by its EXIF orientation", case_turned_pictures),
    ("variables set before the run that convert.py sets itself", case_inherited_variables),
    ("white space with nothing to show: an empty mark, a cell of a no-break space",
     case_white_marks),
    ("a link to a file in another case, or with backslashes", case_linked_paths),
    ("adopting a split book's pages", case_adopt),
    ("a target's pages adopted as a part of a project", case_adopt_part),
    ("packages of a project, each from its target's pages", case_packages),
    ("samples of a project, and where each goes to be used", case_samples_moved),
    ("an HTML source's tables and the header sidecar", case_html_headers),
    ("layout tables, marked and decided", case_layout_tables),
    ("a Word layout table with a repeating header row", case_layout_word_head),
    ("a Word table's declaration whatever its first cell holds", case_word_table_matching),
    ("a Word box's bookmark, which a link goes to", case_word_box_anchor),
    ("a table of one cell, a layout table whatever its source", case_one_cell_tables),
    ("a menu for pages posted as a site", case_menu),
    ("the footer on every page of every format", case_page_footer),
    ("a book's own template, stylesheet, and reference document", case_own_files),
    ("raw HTML in a Markdown source", case_markdown_html),
    ("raw code in a Markdown source, as written", case_markdown_raw_code),
    ("a note in a link's text, after the link", case_note_in_link),
    ("title rows and bands, split and grouped", case_bands),
    ("a group's own header row, split", case_group_heads),
    ("a heading's id from its words gives way", case_heading_ids),
    ("headings that skip a level", case_heading_levels),
    ("a part laid out on fewer columns", case_narrow_group),
    ("a link's scheme in capitals", case_scheme_case),
    ("compare-output sees lists and blockquotes", case_compare_blocks),
    ("a web archive converted directly", case_warc_direct),
    ("a Common Cartridge", case_cartridge),
    ("a plain zip of a book's files", case_zip),
    ("formulas as MathJax 2 drew them", case_mathjax2),
    ("a formula's words", case_math_words),
    ("\\notag written as \\nonumber", case_notag),
    ("AsciiDoc layout attributes", case_asciidoc_layout),
    ("a pdf target without LuaLaTeX", case_pdf_without_latex),
    ("a pdf target with a LaTeX too old to tag", case_pdf_with_old_latex),
    ("a pdf target with a LaTeX newer than the newest tested", case_pdf_with_newer_latex),
    ("a pdf target with an SVG and no rsvg-convert", case_pdf_svg_without_converter),
    ("a pdf target whose LaTeX runs out of room", case_pdf_capacity),
    ("a Word source whose part holds more than it declares", case_word_part_lies),
    ("a docx target's bookmarks", case_word_bookmarks),
    ("a page's title heading, and the title page", case_title_heading),
    ("who drafted a sidecar value, and whether it's reviewed", case_review_columns),
    ("reports and sidecars as Excel opens and saves them", case_excel_sidecars),
    ("a sidecar the run can't rewrite, said once", case_sidecar_said_once),
    ("a page's language, decided once for every target", case_page_languages),
    ("a contents listing and a moved note in a page's language", case_listed_languages),
    ("a merged file of pages in two languages", case_merged_languages),
    ("a variant's language", case_variant_languages),
    ("lists in quotations through Word", case_quoted_lists),
    ("ids with spaces in HTML sources", case_html_ids),
    ("decorative images and frame sizes in HTML sources", case_html_images),
    ("a frame's scheme read as a browser reads it", case_frame_schemes),
    ("AsciiDoc to Markdown and back", case_asciidoc_markdown),
    ("an AsciiDoc target", case_asciidoc_target),
    ("a page title that is also a heading", case_title_id),
    ("a title's formulas as text, in every title made from a heading", case_formula_titles),
    ("a title block's heading with a formula", case_title_block_formula),
    ("a formula in a picture's alt text", case_alt_formulas),
    ("a figure's caption with a note or a link", case_caption_notes_links),
    ("a source's own colors in dark mode", case_own_colors),
    ("a numbered page's title and heading, whatever they hold", case_numbered_titles),
    ("a declared title's formulas as text, where a title is text", case_declared_formula_titles),
    ("link titles from every source through every target", case_link_titles),
    ("HTML table repairs", case_html_table_repairs),
    ("a table whose <thead> holds every row", case_head_only_tables),
    ("an empty header cell of a page the run wrote, read back as a source",
     case_empty_header_read_back),
    ("bare links and their sidecar", case_bare_links),
    ("a docx target", case_docx_target),
    ("a box in a Word file", case_word_box),
    ("pictures side by side in a figure", case_side_by_side),
    ("a worked example's steps laid out as a table, in a wide window and a phone's",
     case_formula_steps_reflow),
    ("a remediated copy of a Word file", case_remediate_docx),
    ("format: source", case_source_target),
    ("format: source repairs Word's equations", case_word_equations),
    ("format: source gives a Word equation's text what its page's has", case_word_equation_text),
    ("format: source makes equations of math typed as text in Word", case_word_text_math),
    ("format: source makes minus signs of en dashes in Word", case_word_text_minus),
    ("word.tracked_deletions and word.headings", case_word_repairs),
    ("format: source for Markdown", case_markdown_source),
    ("format: source for Markdown, a description at its own table",
     case_markdown_table_captions),
    ("fidelity.csv for markdown and asciidoc targets", case_fidelity_writers),
    ("fidelity.csv for an EPUB target", case_fidelity_epub),
    ("a report's quotation cut between characters", case_cut_characters),
    ("highlighted code's colors in a page, an EPUB, and a Word file", case_highlighting),
    ("a report's and a sidecar's cells a spreadsheet would take for formulas", case_formula_cells),
    ("alt text that says nothing, in a book", case_alt_text),
    ("alt text that is a credit, or another image's, in a book", case_alt_shared),
    ("a hand-written page", case_hand_written),
    ("a hand-written page's license links", case_hand_written_license),
    ("the colophon's review counts", case_review_counts),
    ("several targets", case_targets),
]


# The longest cases, started first when they run side by side.
SLOW = {"where the book is named", "an HTML source", "two files, one page",
        "a page's title heading, and the title page", "a Common Cartridge",
        "roles, numbering, and a contents page", "a run converts in a sandbox",
        "what a run shows inside its sandbox",
        "the LaTeX a book supplies reads only what its part may",
        "the book's facts in the PDF's XMP", "a picture's metadata taken out of the outputs",
        "a colophon, the book's credits and how a copy was made",
        "a target built again only when what it's built from changed",
        "every file a run reads, in the inventory of inputs"}


def run_cases(cases):
    """The cases one after another, here: how many checks failed."""
    work = tempfile.mkdtemp(prefix="convert-tests-")
    failed = 0
    try:
        for label, case in cases:
            directory = place(work, re.sub(r"[^\w-]+", "-", label))
            try:
                checks = case(directory)
            except Exception as exc:
                print(f"  ERROR {label}: {exc}")
                failed += 1
                continue
            for name, predicate in checks:
                try:
                    ok = predicate()
                except Exception as exc:
                    ok, name = False, f"{name}  ({exc})"
                print(("  ok    " if ok else "  FAIL  ") + name)
                failed += not ok
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return failed


def main():
    parser = argparse.ArgumentParser(
        description="Check convert.py, the driver, on the fixtures.")
    parser.add_argument("--case", action="append", default=[], metavar="LABEL",
                        help="run only the case with this label, as CASES names it; "
                             "may be given again")
    parallel.add_options(parser)
    arguments = parser.parse_args()
    if shutil.which("pandoc") is None:
        sys.exit("pandoc is not on the path.")
    version = started(["pandoc", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < (3, 9):
        sys.exit(f"Pandoc {version} is too old; these tests need 3.9 or "
                 "later, as convert.py does.")
    if arguments.case_index is not None:
        # One case, for a run with them side by side: its lines, and how
        # many failed as the exit status.
        return min(run_cases([CASES[arguments.case_index]]), parallel.MOST)
    chosen = arguments.case
    cases = [c for c in CASES if not chosen or c[0] in chosen]
    if chosen and len(cases) != len(set(chosen)):
        sys.exit("no case is called " + ", ".join(
            repr(c) for c in chosen if c not in {label for label, _ in CASES}))
    if arguments.jobs > 1 and len(cases) > 1:
        failed = parallel.run(os.path.abspath(__file__), CASES, chosen,
                              arguments.jobs, first=SLOW)
    else:
        failed = run_cases(cases)
    print(f"\n{failed} check(s) failed across {len(cases)} case(s)"
          if failed else "\nall convert checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

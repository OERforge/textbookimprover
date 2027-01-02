#!/usr/bin/env python3
"""
run-remediate-tests.py -- check an EPUB given back remediated, and the talk
with a front end that asks for it.

    python3 tests/run-remediate-tests.py                  # run every case
    python3 tests/run-remediate-tests.py --case "an EPUB 2"   # or one, by its label

Needs Pandoc 3.9 or later, as convert.py does. The EPUBs are written here,
so each oddity in one is there on purpose. epubcheck checks what's given
back where it's installed (EPUBCHECK_JAR, or epubcheck on the path).

WHAT IS LOAD-BEARING HERE

A source target of an EPUB's part is the publisher's own file with what a
person decided written into it: every page nobody decided anything about,
and every other file but the package document, byte for byte what it was,
the members in the order they were. What's written unasked is what the book
says itself: a page's language and title, the cover's name, and in the
package document what a count of the pages supports, never that the book
meets a standard, nor over what the publisher claims.

What a run leaves to decide is read with what's needed to decide it, and an
answer goes into the sidecar in place of the row that had its key, all the
rest of the file as it was. A front end's request is taken as anybody's: a
size, a digest, or an answer that isn't right is refused, and closing the
program's input stops whatever it had running.

The Calibre plug-in's own modules that need neither Calibre nor Qt are
checked here too, each holding its end of the talk with the program itself.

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

import base64
import csv
import gc
import hashlib
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import warnings
import zipfile
import zlib

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
PLUGIN = os.path.join(ROOT, "integrations", "calibre")
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, HERE)
import bags  # noqa: E402
import decisions  # noqa: E402
import epubremediate  # noqa: E402
import epubsource  # noqa: E402
import frontend  # noqa: E402
import parallel  # noqa: E402
import projectpaths  # noqa: E402
import sandbox  # noqa: E402
import tablecensus  # noqa: E402
from checkprint import RAISED, print, why  # noqa: A004,E402


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


talk = load(os.path.join(PLUGIN, "talk.py"), "talk")
book = load(os.path.join(PLUGIN, "book.py"), "book")


def fail(said):
    raise AssertionError(said)


# --------------------------------------------------------------------------
# an EPUB, written here
# --------------------------------------------------------------------------

def png(shade, made_with=None):
    """A picture of one pixel, of a shade of gray, which says what it was
    made with where it's given that."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(
            ">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
            + (chunk(b"tEXt", b"Software\0" + made_with) if made_with else b"")
            + chunk(b"IDAT", zlib.compress(bytes([0, shade]))) + chunk(b"IEND", b""))


GRAY, BLACK, WHITE, NOTED = png(128), png(0), png(255), png(64, b"Paint 3.1")
CONTAINER = ('<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:'
             'opendocument:xmlns:container"><rootfiles><rootfile full-path="OPS/book.opf" '
             'media-type="application/oebps-package+xml"/></rootfiles></container>\n')
TYPES = {".xhtml": "application/xhtml+xml", ".png": "image/png", ".css": "text/css",
         ".gif": "image/gif", ".otf": "font/otf", ".js": "text/javascript",
         ".ncx": "application/x-dtbncx+xml", ".svg": "image/svg+xml", ".jpg": "image/jpeg",
         ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".xml": "application/xml",
         ".drawn": "image/svg+xml", ".html": "application/xhtml+xml"}


def page(body, title="A Book", tag=' lang="en" xml:lang="en"', head="",
         declared='<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'):
    title = "" if title is None else f"<title>{title}</title>"
    return (f'{declared}<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.'
            f'org/2007/ops"{tag}><head>{title}{head}</head><body>{body}</body></html>\n')


def epub(path, pages, files=(), version="3.0", metadata="", properties=(), extra=(), title="A Book",
         language="en", order=None, contents=None, opf=None):
    """Write an EPUB at path: pages {name: markup or bytes} in the spine's
    order, files {name: bytes} beside them, properties {name: a manifest
    item's}, extra {a member's whole name: bytes} the manifest doesn't name,
    contents [(name, title)] of the navigation."""
    files, properties = dict(files), dict(properties)
    contents = contents if contents is not None else [(name, name) for name in pages]
    if version.startswith("3"):
        rows = "".join(f'<li><a href="{name}">{said}</a></li>' for name, said in contents)
        files["nav.xhtml"] = page(f'<nav epub:type="toc" id="toc"><ol>{rows}</ol></nav>').encode()
        properties["nav.xhtml"] = "nav"
    else:
        rows = "".join(f'<navPoint id="n{n}" playOrder="{n}"><navLabel><text>{said}</text></navLabel>'
                       f'<content src="{name}"/></navPoint>'
                       for n, (name, said) in enumerate(contents, 1))
        files["toc.ncx"] = (
            '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version='
            '"2005-1"><head><meta name="dtb:uid" content="urn:uuid:0f5a4dca-0000-4a00-8000-'
            f'0000000000ab"/></head><docTitle><text>{title}</text></docTitle><navMap>{rows}'
            '</navMap></ncx>').encode()
    names = [*pages, *files]
    items = "\n    ".join(
        f'<item id="i{n}" href="{name.replace(" ", "%20")}" media-type="'
        f'{TYPES[os.path.splitext(name)[1]]}"'
        + (f' properties="{properties[name]}"' if name in properties else "") + "/>"
        for n, name in enumerate(names))
    spine = "".join(f'<itemref idref="i{n}"/>' for n in range(len(pages)))
    ncx = f' toc="i{names.index("toc.ncx")}"' if "toc.ncx" in names else ""
    modified = '    <meta property="dcterms:modified">2020-01-01T00:00:00Z</meta>\n' \
        if version.startswith("3") else ""
    language = f"    <dc:language>{language}</dc:language>\n" if language else ""
    opf = opf or f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="{version}" unique-identifier="id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
    <dc:identifier id="id">urn:uuid:0f5a4dca-0000-4a00-8000-0000000000ab</dc:identifier>
    <dc:title>{title}</dc:title>
{language}{modified}{metadata}  </metadata>
  <manifest>
    {items}
  </manifest>
  <spine{ncx}>{spine}</spine>
</package>
"""
    members = [("mimetype", b"application/epub+zip"), ("META-INF/container.xml", CONTAINER.encode()),
               ("OPS/book.opf", opf.encode("utf-8"))]
    members += [(os.path.normpath("OPS/" + name),
                 data if isinstance(data, bytes) else data.encode("utf-8"))
                for name, data in [*pages.items(), *files.items()]]
    members += list(dict(extra).items())
    if order:
        members.sort(key=lambda one: order.index(one[0]) if one[0] in order else len(order))
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members:
            info = zipfile.ZipInfo(name, (2020, 1, 2, 3, 4, 6))
            info.compress_type = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return path


def members(path):
    """{name: bytes} of a zip, in its order."""
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def rows_of(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.reader(fh))[1:]


def quiet(command, **options):
    options.setdefault("timeout", 600)
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", **options)


class Given:
    """An EPUB unpacked into a project with a source target, and what a run
    of it gives back."""

    def __init__(self, work, name="book.epub", *arguments, **made):
        os.makedirs(work, exist_ok=True)
        self.upstream = epub(os.path.join(work, name), **made)
        self.folder = os.path.join(work, "project")
        self.name = name
        done = quiet([sys.executable, os.path.join(BIN, "unpack-epub.py"), self.upstream, "-o",
                      self.folder])
        if done.returncode:
            fail(done.stdout + done.stderr)
        with open(os.path.join(self.folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n  copy:\n    format: source\n")
        self.project = projectpaths.of(self.folder)
        self.was = members(self.upstream)

    def answer(self, **answers):
        return decisions.answer(answers, "RS", self.folder, "book", when="2026-01-02")

    def run(self, *arguments, code=0):
        done = quiet([sys.executable, os.path.join(BIN, "convert.py"), "-d", self.folder,
                      *arguments])
        self.said = done.stdout + done.stderr
        if done.returncode != code:
            fail(self.said)
        self.made = os.path.join(self.folder, "output", "copy", self.name)
        self.now = members(self.made) if os.path.isfile(self.made) else {}
        self.rows = rows_of(self.project.report("epub-copy.csv", "book"))
        return self

    def text(self, name):
        return self.now["OPS/" + name].decode("utf-8")

    def changed(self):
        return sorted(name for name in {*self.was, *self.now}
                      if self.was.get(name) != self.now.get(name))

    def said_to_change(self):
        """The files the copy's report says are changed, added, or left out."""
        return sorted({where for where, what, _detail in self.rows if what in (
            "page-changed", "metadata", "metadata-taken-out", "active-content-taken-out",
            "file-replaced", "file-added", "file-left-out", "signature-left-out")})

    def findings(self):
        return [row[:2] for row in rows_of(self.project.report("output-check.csv", "book"))]

    def metadata(self):
        """{property: [what each meta says]} of the package document."""
        found = {}
        for name, content, said in re.findall(
                r'<(?:\w+:)?meta (?:property|name)="([^"]+)"(?:[^>]*? content="([^"]*)"/>|[^>]*>'
                r'([^<]*)<)', self.text("book.opf")):
            found.setdefault(name, []).append(content or said)
        return found


# --------------------------------------------------------------------------
# the copy
# --------------------------------------------------------------------------

# A page written as no program here would write one, one place on two pages
# named in two ways each among it, so that a page put back from what was read
# of it, and not left as it was, shows.
ODD = """<?xml version='1.0'  encoding='utf-8' ?>
<!-- a "note" with <img src="pics/one.png"> & a link: href="two.xhtml" -->
<html  xmlns = 'http://www.w3.org/1999/xhtml'
       lang='en' xml:lang='en'><head><title>Odd</title>
<link rel="stylesheet" href="style.css"/></head>
<body   class='x' ><h1>Odd</h1><p>It's &#x201C;odd&#x201d;&#160;&amp; so on: href="two.xhtml".</p>
<p><a href='two.xhtml#t'>two</a> <a href="odd%20one.xhtml">itself</a><img alt='A dot'
 src='pics/its%20own.png'/></p><p id="p"><a href="./two.xhtml#t">two again</a>, <a href="#p">here</a>,
<a href='odd%20one.xhtml#p'>and here</a>, <a href="nav.xhtml#toc">all</a>, <a href='./nav.xhtml'>and
all</a></p></body></html>
"""


def case_copy(work):
    """Everything there is to decide, decided, and everything else as it was."""
    one = page(
        '<h1>Supply &amp; Demand</h1>\n<p>See <a href="odd%20one.xhtml">the odd page</a> and '
        '<a href="https://example.org/data">https://example.org/data</a>.</p>\n'
        '<p><img src="pics/a%20dot.png"/></p>\n<p><img src="pics/two.png" alt="two.png"/></p>\n'
        '<table><tr><td>Year</td><td>Sales</td></tr><tr><td>2001</td><td>5</td></tr>'
        '<tr><td>2002</td><td/></tr></table>', title=None, tag="")
    given = Given(work, pages={"one.xhtml": one, "odd one.xhtml": ODD, "two.xhtml": page(
        '<h1 id="t">Two</h1><p>Words.</p>')},
        files={"style.css": b"h1 { color: red }\n", "face.otf": b"OTTO\0\1not a font at all",
               "pics/a dot.png": GRAY, "pics/two.png": BLACK, "pics/its own.png": WHITE},
        contents=[("one.xhtml", "1 Supply &amp; Demand"), ("odd%20one.xhtml", "Odd"),
                  ("two.xhtml", "Two")],
        order=["mimetype", "OPS/two.xhtml", "OPS/book.opf", "META-INF/container.xml"],
        extra={"META-INF/com.example.notes.xml": b"<notes/>"})
    table = next(row for row in rows_of(given.run().project.report(
        "table-headers-new.csv", "book")))
    first = dict(given.now)
    yield ("a book nobody has decided anything about comes back with only what it says itself "
           "written in: the first page's language and its title, from the contents",
           lambda: given.changed() == ["OPS/book.opf", "OPS/one.xhtml"]
           and given.text("one.xhtml") == one.replace(
               'ops">', 'ops" lang="en" xml:lang="en">').replace(
               "<head>", "<head><title>1 Supply &amp; Demand</title>")
           or fail(given.text("one.xhtml")))
    yield ("under the EPUB's own name, its pages not beside it, and the check looks at it",
           lambda: sorted(os.listdir(os.path.join(given.folder, "output", "copy")))
           == ["book.epub"]
           and any(where == "OPS/one.xhtml" and check == "image-without-alt"
                   for where, check in given.findings()) or fail(repr(given.findings())))
    yield ("the members in the order they were, the mimetype first and stored, each it changed "
           "with the run's date and each other with its own", lambda: list(given.now)
           == list(given.was) and list(given.now)[:2] == ["mimetype", "OPS/two.xhtml"]
           and [info.compress_type for info in zipfile.ZipFile(given.made).infolist()][0]
           == zipfile.ZIP_STORED
           and {info.filename: info.date_time[0] for info in zipfile.ZipFile(given.made).infolist()
                }["OPS/two.xhtml"] == 2020
           and {info.filename: info.date_time[0] for info in zipfile.ZipFile(given.made).infolist()
                }["OPS/one.xhtml"] > 2020)
    given.answer(pictures=[{"key": "pics/a%20dot.png", "alt": 'A "dot" < 5 & gray'},
                           {"key": "pics/two.png", "alt": "[decorative]"}],
                 tables=[{"key": table[0], "headers": "first-row", "caption_key": "one#table-1",
                          "caption": "Sales by year"}],
                 links=[{"url": "https://example.org/data", "replacement": "the data"}])
    given.run()
    yield ("what's decided is in the page, and nothing else of it is touched",
           lambda: given.text("one.xhtml") == first["OPS/one.xhtml"].decode()
           .replace(">https://example.org/data<", ">the data<")
           .replace('<img src="pics/a%20dot.png"/>',
                    '<img src="pics/a%20dot.png" alt="A &quot;dot&quot; &lt; 5 &amp; gray" />')
           .replace('alt="two.png"/>', 'alt="" />')
           .replace("<table><tr><td>Year</td><td>Sales</td>",
                    '<table><caption>Sales by year</caption><tr><th scope="col">Year</th>'
                    '<th scope="col">Sales</th>') or fail(given.text("one.xhtml")))
    yield ("and the other pages are byte for byte what they were, one no program here would "
           "write among them", lambda: given.changed() == ["OPS/book.opf", "OPS/one.xhtml"]
           and given.now["OPS/odd one.xhtml"] == ODD.encode())
    yield ("and the report says which pages changed, and what was written in the metadata, the "
           "copy's date with it",
           lambda: ["OPS/one.xhtml", "page-changed", "what was decided in it, its language, its "
                    "title"] in given.rows
           and ["OPS/book.opf", "metadata", "schema:accessibilityFeature: alternativeText"]
           in given.rows and [row[2] for row in given.rows if "modified" in row[2]]
           == ["dcterms:modified: " + given.metadata()["dcterms:modified"][0]]
           or fail(repr(given.rows)))
    yield ("and the output check finds nothing left in it, the author's alt=\"\" among it",
           lambda: not [row for row in given.findings() if "epubcheck" not in row[1]]
           or fail(repr(given.findings())))
    was = given.made
    before = open(was, "rb").read()
    given.run()
    yield ("run again with nothing changed, the same file", lambda: open(was, "rb").read() == before
           and "not built: copy" in given.said or fail(given.said))
    with zipfile.ZipFile(os.path.join(given.folder, "upstream", given.name), "a") as archive:
        archive.writestr("OPS/new.css", "p { margin: 0 }")
    given.run()
    yield ("and where the EPUB it's from has changed, made from that",
           lambda: "copy: built, since its part's sources changed" in given.said
           and given.now["OPS/new.css"] == b"p { margin: 0 }" or fail(given.said))


def case_claims(work):
    """What the package document says: counted, added to, never made up."""
    plain = Given(os.path.join(work, "plain"), pages={"a.xhtml": page(
        "<h1>A</h1><p>Words.</p><h2>B</h2><p>More.</p>")}, files={"style.css": b"p { margin: 0 }"})
    plain.run()
    said = plain.metadata()
    yield ("a book of words: textual, its contents and its headings, and no hazard, said in each "
           "property the check asks for", lambda: said["schema:accessMode"] == ["textual"]
           and said["schema:accessModeSufficient"] == ["textual"]
           and said["schema:accessibilityFeature"] == ["tableOfContents", "structuralNavigation"]
           and said["schema:accessibilityHazard"] == ["none"]
           and "hasn't been evaluated" in said["schema:accessibilitySummary"][0]
           and not any("conformsTo" in name for name in said) or fail(repr(said)))
    yield ("the identifier as it was, and the day of the change", lambda: "0000000000ab<" in
           plain.text("book.opf") and "2020-01-01" not in plain.text("book.opf")
           and plain.was["META-INF/container.xml"] == plain.now["META-INF/container.xml"])
    moving = Given(os.path.join(work, "moving"), pages={"a.xhtml": page(
        '<h1>A</h1><p><img src="a.gif" alt="A spinning wheel"/><img src="b.png"/></p>'
        '<h3>B</h3><math xmlns="http://www.w3.org/1998/Math/MathML"><mi>x</mi></math>'
        '<span epub:type="pagebreak" id="p1" title="1"/>')},
        files={"a.gif": b"GIF89a" + b"\x01\0\x01\0\0\0\0" + b"\x21\xf9\x04\0\0\0\0\0" * 2 + b"\x3b",
               "b.png": GRAY},
        metadata='    <meta property="schema:accessibilitySummary">Ours, and we mean it.</meta>\n'
                 '    <meta property="schema:accessibilityFeature">alternativeText</meta>\n'
                 '    <meta property="schema:accessibilityFeature">index</meta>\n'
                 '    <meta property="schema:accessMode">visual</meta>\n'
                 '    <link rel="dcterms:conformsTo" href="http://www.idpf.org/epub/a11y/'
                 'accessibility-20170105.html#wcag-aa"/>\n')
    moving.run()
    now = moving.metadata()
    yield ("the publisher's claims are kept, the features the pages have added to theirs, and "
           "alternativeText, which one picture hasn't, taken out",
           lambda: now["schema:accessibilitySummary"] == ["Ours, and we mean it."]
           and now["schema:accessMode"] == ["visual"]
           and now["schema:accessibilityFeature"] == ["index", "tableOfContents", "MathML",
                                                      "pageBreakMarkers"]
           and "wcag-aa" in moving.text("book.opf") or fail(repr(now)))
    yield ("a picture that moves makes the hazard unknown, and words alone aren't said to be "
           "enough where a picture isn't described",
           lambda: now["schema:accessibilityHazard"] == ["unknown"]
           and now["schema:accessModeSufficient"] == ["textual,visual"] or fail(repr(now)))
    still = GRAY[:33] + b"\0\0\0\x08acTL\0\0\0\x02\0\0\0\0" + GRAY[33:]
    yield ("so do a stylesheet's keyframes, a drawing that animates, a PNG and a WebP of more than "
           "one frame, and a kind not known; not a picture that says such a word of its own",
           lambda: [epubremediate.may_move(kind, lambda data=data: data) for kind, data in (
               ("text/css", b"@-webkit-keyframes x {}"), ("image/svg+xml", b"<svg:animateMotion/>"),
               ("image/png", still), ("image/webp", b"RIFF\0\0\0\0WEBPVP8X\0ANIM"),
               ("image/avif", b""), ("video/mp4", b""))] == [True] * 6
           and [epubremediate.may_move(kind, lambda data=data: data) for kind, data in (
               ("text/css", b"p { color: red }"), ("image/svg+xml", b"<svg/>"),
               ("image/png", GRAY + b"acTL"), ("image/webp", b"RIFF\0\0\0\0WEBPVP8 "),
               ("image/jpeg", b"ANIM"), ("font/otf", b""))] == [False] * 6)
    moving.answer(pictures=[{"key": "b.png", "alt": "A dot"}])
    moving.run()
    yield ("and once each is described, it's said to be there, and they are",
           lambda: "alternativeText" in moving.metadata()["schema:accessibilityFeature"]
           and moving.metadata()["schema:accessModeSufficient"] == ["textual"]
           or fail(repr(moving.metadata())))
    drawn = ('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"{}>{}'
             '<rect width="1" height="1"/></svg>')
    facts = epubremediate.Facts()
    facts.count(epubremediate.parsed(page(
        '<h1>A</h1><p id="n">A square.</p>' + drawn.format(' aria-labelledby="n"', "")
        + drawn.format("", "<title>A square</title>") + drawn.format("", "")).encode()))
    yield ("a drawing is described where something else on its page names it, or a title of "
           "its own does, and isn't where nothing does",
           lambda: (facts.images, facts.undescribed) == (3, 1)
           or fail(repr((facts.images, facts.undescribed))))


def case_doubted(work):
    """What a picture's text says of it is a person's to judge: while one is
    asked about, neither the copy nor the book rebuilt claims alternative
    text for its images, and a person's answer settles it, that a text
    stands as it is among them."""
    drawn = ('<div><svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink'
             '" viewBox="0 0 1 1"><title>Image</title><image width="1" height="1" '
             'xlink:href="c.png"/></svg></div>')
    given = Given(os.path.join(work, "ours"), pages={"a.xhtml": page(
        '<h1>A</h1><p><img src="a.png" alt="IMG_2041"/> <img src="b.png" alt="A dot"/> '
        f'<img src="b.png" alt=""/></p>{drawn}')},
        files={"a.png": GRAY, "b.png": BLACK, "c.png": WHITE})
    with open(given.project.config_file(), "a", encoding="utf-8") as fh:
        fh.write("  rebuilt:\n    format: epub3\n")

    def said():
        """(the copy's claims, the rebuilt book's), each {property: values}."""
        given.run()
        folder = os.path.join(given.folder, "output", "rebuilt")
        made = next(name for name in os.listdir(folder) if name.endswith(".epub"))
        found = {}
        for name, value in re.findall(r'<meta property="schema:(\w+)">([^<]*)<', members(
                os.path.join(folder, made))["EPUB/content.opf"].decode("utf-8")):
            found.setdefault(name, []).append(value)
        return {name.split(":")[-1]: values for name, values in given.metadata().items()}, found
    before = said()
    told = given.said
    yield ("a camera's name for a file, and a drawing called \"Image\", are no alternative text "
           "for either to claim, nor to say that words alone are enough; each counts them",
           lambda: all("alternativeText" not in one["accessibilityFeature"]
                       and one["accessModeSufficient"] == ["textual,visual"]
                       and "2 of 4 images have alternative text that may not describe them."
                       in one["accessibilitySummary"][0] for one in before)
           and "listed in output/reports/book/image-alt-missing.csv" in told
           or fail(repr(before) + told))
    given.answer(pictures=[{"key": "a.png", "alt": "A harbor at dusk"}, {"key": "c.png", "alt": ""}])
    after = said()
    yield ("and once a person has described one, and said that the other's stands, both do",
           lambda: all("alternativeText" in one["accessibilityFeature"]
                       and one["accessModeSufficient"] == ["textual"]
                       and "may not describe" not in one["accessibilitySummary"][0] for one in after)
           and "<title>Image</title>" in given.text("a.xhtml") or fail(repr(after) + given.said))

    folder = os.path.join(work, "part")
    os.makedirs(folder)
    claim = '    <meta property="schema:accessibilityFeature">alternativeText</meta>\n'

    def claimed(*bodies, metadata=claim):
        """What the package document says of a book of these pages, given back."""
        path = epub(os.path.join(work, "book.epub"), {
            f"{n}.xhtml": page(body) for n, body in enumerate(bodies)}, files={"a.png": GRAY},
            metadata=metadata)
        epubremediate.remediated(path, folder, folder, path + ".made", doubted={"IMG_2041"})
        found = {}
        for name, value in re.findall(r'<meta property="schema:(\w+)">([^<]*)<',
                                      members(path + ".made")["OPS/book.opf"].decode("utf-8")):
            found.setdefault(name, []).append(value)
        return found
    texts = {said: claimed(f"<h1>A</h1>{body}") for said, body in (
        ("doubted", '<p><img src="a.png" alt=" IMG_2041 "/></p>'), ("no picture", "<p>Words.</p>"),
        ("none", '<p><img src="a.png"/></p>'), ("hidden", '<p><img src="a.png" alt="IMG_2041" '
                                                         'aria-hidden="true"/></p>'))}
    yield ("the publisher's own claim stays where a picture's text is only doubted, though words "
           "alone aren't said to be enough, and where the book has no picture; it goes where one "
           "has no text at all",
           lambda: [("alternativeText" in one["accessibilityFeature"], one["accessModeSufficient"])
                    for one in texts.values()] == [
               (True, ["textual,visual"]), (True, ["textual"]), (False, ["textual,visual"]),
               (True, ["textual"])] or fail(repr(texts)))
    broken = "<h1>B</h1><p>not<br>XML</p>"
    unread = [claimed(body, broken, metadata="") for body in (
        '<h1>A</h1><p><img src="a.png" alt="A dot"/></p>', "<h1>A</h1>")]
    yield ("and in a book with a page that isn't XML, whose pictures nobody has counted, no claim's "
           "made of them all, nor of words alone, and the summary says so",
           lambda: all("alternativeText" not in one["accessibilityFeature"]
                       and one["accessibilitySummary"][0].startswith(
                           "The images of 1 of its 2 pages couldn't be counted.") for one in unread)
           and [one.get("accessModeSufficient") for one in unread] == [["textual,visual"], None]
           or fail(repr(unread)))


def case_report(work):
    """The report has a row for each file of the EPUB that's changed, and
    for what each output has taken out of its pictures, which comes after
    the copy is written; and where that's all, the date and the signature
    of the publisher's own file aren't kept for one that isn't."""
    claims = "".join(f'    <meta property="schema:{name}">{said}</meta>\n' for name, said in (
        ("accessMode", "textual"), ("accessMode", "visual"), ("accessModeSufficient", "textual"),
        ("accessibilityFeature", "tableOfContents"), ("accessibilityHazard", "none"),
        ("accessibilityFeature", "structuralNavigation"),
        ("accessibilityFeature", "alternativeText"), ("accessibilitySummary", "Fine.")))
    given = Given(work, pages={"a.xhtml": page('<h1>A</h1><p><img src="a.png" alt="A dot"/></p>')},
                  files={"a.png": NOTED, "b.png": GRAY}, metadata=claims,
                  extra={"META-INF/signatures.xml": b"<signatures/>"})
    given.run()
    date = given.metadata()["dcterms:modified"]
    yield ("a picture's metadata is the only thing taken out of a book that says everything "
           "already: it has a row, and so has the date, which is the copy's, and the publisher's "
           "signature, which is left out",
           lambda: given.rows == [
               ["OPS/book.opf", "metadata", f"dcterms:modified: {date[0]}"],
               ["META-INF/signatures.xml", "signature-left-out", "it signs the files as they were"],
               ["OPS/a.png", "metadata-taken-out", "PNG text Software"]]
           and len(date) == 1 and date[0] > "2025" and b"Paint" not in given.now["OPS/a.png"]
           and given.said_to_change() == given.changed()
           and [info.filename for info in zipfile.ZipFile(given.made).infolist()][0] == "mimetype"
           or fail(repr((given.rows, given.changed()))))
    path = epub(os.path.join(work, "led.epub"), {"a.xhtml": page("<h1>A</h1>")}, metadata=claims,
                extra={"../out.txt": b"x"})
    rows, _inside = epubremediate.remediated(path, work, work, path + ".made")
    yield ("so does a file that's left out, where that's all",
           lambda: [row[1] for row in rows] == ["file-left-out", "metadata"]
           and rows[1][2].startswith("dcterms:modified: ") or fail(repr(rows)))
    with open(given.project.project_file(), encoding="utf-8") as fh:
        text = fh.read()
    with open(given.project.project_file(), "w", encoding="utf-8") as fh:
        fh.write(text.replace("project:\n", "project:\n  strip_metadata: report\n", 1))
    given.run()
    yield ("and where the project's settings leave it, the copy is the publisher's file, byte for "
           "byte, and the report has nothing to say",
           lambda: open(given.made, "rb").read() == open(given.upstream, "rb").read()
           and given.rows == [] or fail(repr(given.rows) + given.said))
    older = Given(os.path.join(work, "older"), version="2.0", metadata=re.sub(
        r'<meta property="([^"]+)">([^<]*)</meta>', r'<meta name="\1" content="\2"/>', claims),
        pages={"a.xhtml": page('<h1>A</h1><p><img src="a.png" alt="A dot"/></p>')},
        files={"a.png": NOTED}, extra={"META-INF/signatures.xml": b"<signatures/>"})
    older.run()
    yield ("an EPUB 2, which has no date to write, loses the signature all the same, and nothing "
           "else of it differs but the picture",
           lambda: older.rows == [
               ["META-INF/signatures.xml", "signature-left-out", "it signs the files as they were"],
               ["OPS/a.png", "metadata-taken-out", "PNG text Software"]]
           and older.changed() == ["META-INF/signatures.xml", "OPS/a.png"]
           or fail(repr((older.rows, older.changed()))))


def case_cover(work):
    """The cover, as a picture and as Calibre frames one, called by the
    book's title where nothing names it."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           'version="1.1" width="100%" height="100%" viewBox="0 0 1 1"><image width="1" height="1" '
           'xlink:href="cover.png"/></svg>')
    given = Given(work, title="Salt &amp; Trade", pages={
        "a.xhtml": page(f"<div>{svg}</div>"), "b.xhtml": page('<p><img src="cover.png"/></p>'),
        "c.xhtml": page('<h1>C</h1><p><img src="other.png"/><img src="cover.png" alt="Ours"/></p>')},
        files={"cover.png": GRAY, "other.png": BLACK, "aside.xhtml": page(
            "<h1>Beside</h1>", title=None, tag="").encode()}, properties={"cover.png": "cover-image"})
    report = rows_of(given.project.report("unpack-report.csv", "book"))
    given.run()
    yield ("in an SVG and in an <img>, and not over the page's own words, nor another picture's",
           lambda: 'role="img" aria-label="Salt &amp; Trade"' in given.text("a.xhtml")
           and '<img src="cover.png" alt="Salt &amp; Trade"/>' in given.text("b.xhtml")
           and "OPS/c.xhtml" not in given.changed() or fail(given.text("a.xhtml")))
    yield ("a page the manifest names and the spine doesn't is given its language and its title too",
           lambda: ' lang="en"' in given.text("aside.xhtml")
           and "<title>Beside</title>" in given.text("aside.xhtml")
           or fail(given.text("aside.xhtml")))
    yield ("the report says so, and the unpacker's said which picture is the cover and which "
           "pages show it alone",
           lambda: ["OPS/cover.png", "cover-named", "Salt & Trade"] in given.rows
           and [row[0] for row in report if row[1] == "cover"] == ["cover.png"]
           and [row[0] for row in report if row[1] == "cover-page"] == ["a.html", "b.html"]
           or fail(repr((given.rows, report))))


def case_epub2(work):
    """An EPUB 2, whose pages' HTML has no lang and no ARIA, and whose
    metadata has another form."""
    declared = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML '
                '1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n')
    first = page('<h1>One</h1><p>Caf&eacute;&nbsp;au lait.</p><p><img src="a.png"/></p>'
                 '<table><tr><td>Year</td><td>Sales</td></tr><tr><td>2001</td><td>5</td></tr>'
                 '<tr><td>2002</td><td>6</td></tr></table>', title="one.xhtml", tag="",
                 declared=declared).replace(' xmlns:epub="http://www.idpf.org/2007/ops"', "")
    given = Given(work, version="2.0", pages={"one.xhtml": first}, files={"a.png": GRAY},
                  metadata='    <meta name="cover" content="none"/>\n')
    given.run()
    key = rows_of(given.project.report("table-headers-new.csv", "book"))[0][0]
    given.answer(pictures=[{"key": "a.png", "alt": "A dot"}],
                 tables=[{"key": key, "headers": "first-row"}])
    given.run()
    text = given.text("one.xhtml")
    yield ("its page says its language in xml:lang alone, its headers and its title are written, "
           "and its entities are as they were", lambda: ' xml:lang="en">' in text
           and ' lang="' not in text and "<title>One</title>" in text
           and '<th scope="col">Year</th>' in text and "Caf&eacute;&nbsp;au" in text
           and not re.search(r"\b(role|aria-\w+)=", text) or fail(text))
    said = given.metadata()
    yield ("its metadata is written with a name and a content, and nothing an EPUB 3 has",
           lambda: '<meta name="schema:accessMode" content="textual"/>' in given.text("book.opf")
           and said["schema:accessibilityFeature"] == ["tableOfContents", "structuralNavigation",
                                                       "alternativeText"]
           and "property=" not in given.text("book.opf") or fail(given.text("book.opf")))
    yield ("the output check reads both, and epubcheck, where it's here, finds nothing",
           lambda: not given.findings() or fail(repr(given.findings())))


def case_left_alone(work):
    """What the copy can't change, it leaves, and says so."""
    folder, copies = os.path.join(work, "part"), os.path.join(work, "copies")
    for one in (folder, copies):
        os.makedirs(one)
    upstream = epub(os.path.join(work, "book.epub"), {
        "a.xhtml": page("<h1>A</h1>"), "b.xhtml": page("<h1>B</h1>", tag=""),
        "c.xhtml": page("<h1>\u00c9</h1>", tag="").replace('"utf-8"', '"x-nobodys"').encode("latin-1"),
        "d.xhtml": page("<h1>D</h1><p>not<br>XML</p>", tag="")})
    for name in "ab":
        with open(os.path.join(copies, name + ".html"), "w", encoding="utf-8") as fh:
            fh.write(page(f"<h1>{name.upper()}</h1><p>changed<br></p>" if name == "a" else
                          "<h1>B</h1><p>added</p>", tag=""))
    made = os.path.join(work, "made.epub")
    rows, inside = epubremediate.remediated(upstream, folder, copies, made)
    was, now = members(upstream), members(made)
    kept = {where: detail for where, what, detail in rows if what == "page-left-as-it-was"}
    yield ("a page that was XML, and wouldn't be, is as it was, and one whose letters can't be read",
           lambda: sorted(kept) == ["OPS/a.xhtml", "OPS/c.xhtml"]
           and "wouldn't be well-formed" in kept["OPS/a.xhtml"]
           and all(now[name] == was[name] for name in kept) or fail(repr(rows)))
    yield ("one that never was is given its language all the same, and one that's still XML what "
           "was decided", lambda: b'lang="en" xml:lang="en"' in now["OPS/d.xhtml"]
           and b"<p>added</p>" in now["OPS/b.xhtml"]
           and inside == {"a", "b", "c", "d"} or fail(repr((now["OPS/d.xhtml"], inside))))
    drawn = '<svg xmlns="http://www.w3.org/2000/svg"><title>{}</title></svg>'
    titled = [epubremediate.title_said(page(drawn.format(name), title=head), "OPS/fig.xhtml", "T")
              for name, head in (("A line", None), ("fig", None), ("fig", "Kept"), ("A", "fig"))]
    commented = "<html><head><!-- </head><body> --><title>Kept</title></head><body/></html>"
    yield ("a page with no title of its own is given one, though a drawing in it has one, which "
           "stays as it is", lambda: titled == [
               page(drawn.format(name), title=head) for name, head in (
                   ("A line", "T"), ("fig", "T"), ("fig", "Kept"), ("A", "T"))]
           and epubremediate.title_said(commented, "a.xhtml", "T") == commented
           or fail(repr(titled)))
    item = ("<package xmlns='http://www.idpf.org/2007/opf'><metadata></metadata><manifest><item "
            "href=\"a properties='scripted'\" id='a'  properties = 'nav scripted' /></manifest>"
            "</package>")
    document = epubremediate.PackageDocument(item.encode())
    document.without_property("a properties='scripted'", "scripted")
    yield ("a manifest's word that a page has a script is taken out of the item's own properties, "
           "not out of a name that reads like them", lambda: document.written().decode()
           == item.replace("  properties = 'nav scripted'", ' properties="nav"')
           or fail(document.written().decode()))
    odd = {"in UTF-16": lambda text: text.replace("utf-8", "utf-16").encode("utf-16"),
           "with an entity of its own": lambda text: text.replace(
               "?>\n", '?>\n<!DOCTYPE package [<!ENTITY who "me">]>\n', 1).encode(),
           "with a namespace prefix": lambda text: re.sub(
               r"<(/?)(package|metadata|manifest|item|spine|itemref|meta)\b", r"<\1o:\2", text)
           .replace('<o:package xmlns=', '<o:package xmlns:o=').encode()}
    for said, change in odd.items():
        path = os.path.join(work, "odd.epub")
        opf = change(was["OPS/book.opf"].decode())
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in was.items():
                archive.writestr(name, opf if name == "OPS/book.opf" else data)
        rows, _inside = epubremediate.remediated(path, folder, copies, made)
        new = members(made)["OPS/book.opf"]
        if "prefix" in said:
            yield (f"a package document {said} is written with it",
                   lambda new=new: b'<o:meta property="schema:accessMode">textual</o:meta>' in new
                   and not epubremediate.xmltext.ill_formed(new) or fail(new.decode()))
        else:
            yield (f"a package document {said} is left as it was, and said",
                   lambda new=new, opf=opf, rows=rows: new == opf
                   and any(row[1] == "package-left-as-it-was" for row in rows) or fail(repr(rows)))
    dated = epubremediate.dated
    epubremediate.dated = lambda document, _moment: document.add("metadata", "<meta>") or ("", "")
    try:
        rows, _inside = epubremediate.remediated(upstream, folder, copies, made)
    finally:
        epubremediate.dated = dated
    yield ("one that what's written in it would leave no XML is as it was too, and nothing's said "
           "to be written in it", lambda: members(made)["OPS/book.opf"] == was["OPS/book.opf"]
           and [row[1] for row in rows if row[0] == "OPS/book.opf"] == ["package-left-as-it-was"]
           or fail(repr(rows)))


def case_strangers(work):
    """An EPUB made to do harm, or that isn't one."""
    folder = os.path.join(work, "part")
    os.makedirs(folder)
    made = os.path.join(work, "made.epub")

    def remediated(name="book.epub", **options):
        path = epub(os.path.join(work, name), {"a.xhtml": page("<h1>A</h1>")}, **options)
        rows, _inside = epubremediate.remediated(path, folder, folder, made)
        return path, rows, members(made)
    _path, rows, now = remediated(extra={
        "../../out.txt": b"x", "/etc/x": b"x", "C:\\x": b"x", "OPS/..\\y": b"x", "OPS/fine": b"x"})
    yield ("a member whose name leads out of the book is left out of the copy, and said",
           lambda: not [name for name in now if ".." in name or name[0] == "/" or ":" in name]
           and "OPS/fine" in now and sum(row[1] == "file-left-out" for row in rows) == 4
           or fail(repr((list(now), rows))))
    path = epub(os.path.join(work, "twice.epub"), {"a.xhtml": page("<h1>A</h1>")}, extra={
        "OPS/fine": b"the first"})
    with warnings.catch_warnings(), zipfile.ZipFile(path, "a") as archive:
        warnings.simplefilter("ignore")         # that it's there twice, which is the point
        archive.writestr("OPS/fine", b"the last")
    rows, _inside = epubremediate.remediated(path, folder, folder, made)
    with zipfile.ZipFile(made) as archive:
        names = archive.namelist()
    yield ("one that holds a name twice is given the last, which a reader reads, and that's said",
           lambda: names.count("OPS/fine") == 1 and members(made)["OPS/fine"] == b"the last"
           and [row[0] for row in rows if row[1] == "file-left-out"] == ["OPS/fine"]
           or fail(repr((names, rows))))
    _path, rows, now = remediated(extra={"META-INF/signatures.xml": b"<signatures/>"})
    yield ("the publisher's signature of files that aren't these is left out, and said",
           lambda: "META-INF/signatures.xml" not in now
           and any(row[1] == "signature-left-out" for row in rows))
    locked = (b'<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc='
              b'"http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData><enc:EncryptionMethod '
              b'Algorithm="http://www.w3.org/2001/04/xmlenc#aes128-cbc"/><enc:CipherData><enc:'
              b'CipherReference URI="OPS/a.xhtml"/></enc:CipherData></enc:EncryptedData>'
              b'</encryption>')

    def refused(why_not, change=None, **options):
        try:
            if change:
                path = os.path.join(work, "bad.epub")
                change(path)
                epubremediate.remediated(path, folder, folder, made)
            else:
                remediated(**options)
        except epubremediate.Refused as why:
            return why_not in str(why) or fail(str(why))
        return fail("taken")

    def damaged(path):
        epub(path, {"a.xhtml": page("<h1>A</h1>")}, files={"a.png": GRAY})
        with open(path, "rb") as fh:
            data = fh.read()
        at = data.index(b"OPS/a.png") + len("OPS/a.png") + 4
        with open(path, "wb") as fh:
            fh.write(data[:at] + bytes([data[at] ^ 0xff]) + data[at + 1:])

    def many(path):
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("mimetype", "application/epub+zip")
            archive.writestr("big", b"\0" * (300 * 2 ** 20))

    def text(path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("not a zip")
    yield ("one that's locked, one that unpacks to far more than it is, one with a file that's "
           "damaged, and one that's no zip are refused, with why, and nothing written",
           lambda: [os.path.exists(made) and os.remove(made)] and refused("encrypted", extra={
               "META-INF/encryption.xml": locked}) and refused("more than an unpacker", many)
           and refused("OPS/a.png is damaged", damaged) and refused("isn't a zip", text)
           and not os.path.exists(made))
    many_of = 40000
    runs = [page(f"<p{' ' * many_of}role='x'{' ' * many_of}>a</p>"), page("<img src='a.png'" * many_of),
            page('<img src="a.png"/>' * many_of), page("<svg><image " * many_of),
            page("", head="<title " * many_of), "<html lang='a'" * many_of, page("<!--" * many_of),
            page('<img alt="' * many_of), page("<div>" * many_of + "</div>" * many_of),
            page("<h1>" * many_of + "</h1>" * many_of),
            page('<svg xmlns="http://www.w3.org/2000/svg"><title>' * many_of
                 + "</title></svg>" * many_of),
            page('<nav xmlns:epub="http://www.idpf.org/2007/ops" epub:type="page-list">' * many_of
                 + "</nav>" * many_of), page('<a href="a.xhtml#b">' * many_of + "</a>" * many_of)]

    def quickly():
        began = time.process_time()
        for text in runs:
            epubremediate.language_said(text, text, "en", "3")
            epubremediate.title_said(text, "a.xhtml", "T")
            epubremediate.cover_said(text, "a.xhtml", "a.png", "T")
            epubremediate.without_aria(text)
            epubsource.shows_only(text, "a.xhtml", "a.png")
            epubsource.restore_references(text, text, "a.xhtml", {"a.xhtml": "a"}, "")
            root = epubremediate.parsed(text.encode())
            epubremediate.Facts().count(root)
            epubremediate.lists_pages(root)
            if root is not None:
                epubremediate.heading_text(root)
        document = epubremediate.PackageDocument((
            '<package xmlns="http://www.idpf.org/2007/opf"><metadata>' + '<meta property="x">y</meta>'
            * many_of + f'</metadata><manifest><item href="a"{" " * many_of}properties="scripted"/>'
            '</manifest></package>').encode())
        document.drop("x", "y")
        document.without_property("a", "scripted")
        document.written()
        return time.process_time() - began
    yield ("forty thousand of anything a page or a package can open take seconds, not their square",
           lambda: quickly() < 70)
    path = epub(os.path.join(work, "said.epub"), {"a.xhtml": page("<h1>A</h1>")}, metadata="".join(
        f'    <meta property="schema:{name}">{said}</meta>\n' for name, said in (
            ("accessMode", "textual"), ("accessModeSufficient", "textual"),
            ("accessibilityFeature", "tableOfContents"),
            ("accessibilityFeature", "structuralNavigation"), ("accessibilityHazard", "none"),
            ("accessibilitySummary", "Fine."))), extra={
                "META-INF/signatures.xml": b"<signatures/>"})
    epubremediate.remediated(path, folder, folder, made)
    yield ("one there's nothing to say of comes back byte for byte, its signature too",
           lambda: open(path, "rb").read() == open(made, "rb").read())


def case_active(work):
    """--active-content strip takes what can run out of the copy, and the
    manifest's word that a page has a script."""
    left = page('<h1>Left</h1><p onclick="go()">Words.</p><script>go()</script>')
    given = Given(work, pages={"a.xhtml": page(
        '<h1>A</h1><p onclick="go()">Words.</p><script>go()</script>'), "b.xhtml": page(
        '<h1>B</h1>')}, properties={"a.xhtml": "scripted x-own:\\1&amp;"},
        files={"a.png": NOTED, "draw.svg": b'<svg xmlns="http://www.w3.org/2000/svg" onload="go()">'
                                           b"<script>go()</script></svg>"},
        extra={"OPS/left.XHTML": left, "notes/left.htm": left, "../left.xhtml": left})
    given.run()
    kept = given.text("a.xhtml")
    yield ("kept as the publisher has it where nothing's asked, its manifest too",
           lambda: "<script>go()</script>" in kept and 'onclick="go()"' in kept
           and 'properties="scripted x-own:' in given.text("book.opf")
           and given.now["OPS/left.XHTML"] == given.now["notes/left.htm"] == left.encode())
    given.run("--active-content", "strip")
    yield ("and out where it is, the page's own markup otherwise as it was",
           lambda: given.text("a.xhtml") == given.was["OPS/a.xhtml"].decode().replace(
               ' onclick="go()"', "").replace("<script>go()</script>", "")
           and ' properties="x-own:\\1&amp;"' in given.text("book.opf")
           and any(row[1] == "active-content-taken-out" for row in given.rows)
           and "OPS/b.xhtml" not in given.changed() or fail(given.text("a.xhtml")))
    yield ("and out of a page the archive has that its manifest doesn't name, wherever it is, "
           "but one that's left out of the copy: one left as it was stopped the run",
           lambda: given.now["OPS/left.XHTML"] == given.now["notes/left.htm"]
           == left.encode().replace(b' onclick="go()"', b"").replace(b"<script>go()</script>", b"")
           and sum(row[1] == "active-content-taken-out" for row in given.rows) == 4
           and "../left.xhtml" not in given.now or fail(given.said[-600:]))
    yield ("each file that isn't as it was has a row in the report, a drawing with a script and a "
           "picture that said what it was made with among them, and no other has",
           lambda: given.said_to_change() == given.changed()
           and {"OPS/draw.svg", "OPS/a.png"} < set(given.changed())
           or fail(repr((given.said_to_change(), given.changed()))))


def case_active_members(work):
    """--active-content strip takes what can run out of whatever the
    archive holds that's markup, by what the manifest calls it or, where
    it isn't listed, by its name or its first bytes, and out of a page as
    an EPUB's reader reads it; --active-content refuse stops for each,
    and says what suits a book's own files."""
    script = "<script>go()</script>"
    notes = f'<?xml version="1.0"?>\n<notes xmlns="urn:example">{script}<note>Words.</note></notes>'
    drawn = (f'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1">{script}'
             '<rect width="1" height="1"/></svg>')
    titled = page("<h1>T</h1><p>Words.</p>", title=f"A Book {script}",
                  head=f"<style>h1 {{ color: red }} {script}</style>")
    held = {"OPS/data.xml": notes, "OPS/figure.drawn": drawn, "OPS/left.xml": notes,
            "notes/left": notes}
    given = Given(work, pages={"a.xhtml": page("<h1>A</h1><p>Words.</p>"), "t.html": titled},
                  files={"data.xml": notes.encode(), "figure.drawn": drawn.encode()},
                  extra={"OPS/left.xml": notes, "notes/left": notes})
    given.run()
    yield ("kept as the publisher has them where nothing's asked",
           lambda: all(given.now[name] == data.encode() for name, data in held.items())
           and given.text("t.html").count(script) == 2 or fail(given.said[-600:]))
    given.run("--active-content", "strip")
    yield ("a script is out of a file the manifest lists as XML, a drawing it lists under "
           "another name, and files it doesn't list, named .xml or by nothing, each otherwise "
           "as it was",
           lambda: all(given.now[name] == data.replace(script, "").encode()
                       for name, data in held.items()) or fail(given.said[-900:]))
    yield ("and out of a page's <title> and <style>, which an EPUB's reader reads as markup "
           "and a browser as text, in a page named .html as publishers name them, the style "
           "sheet's rules kept; nothing else changed",
           lambda: given.text("t.html") == given.was["OPS/t.html"].decode().replace(script, "")
           and "h1 { color: red }" in given.text("t.html")
           and sorted(given.changed()) == sorted([*held, "OPS/book.opf", "OPS/t.html"])
           or fail(repr(given.changed()) + given.text("t.html")))
    given.run("--active-content", "refuse", code=1)
    yield ("refuse stops at the part's own files for those the manifest lists",
           lambda: "src/book/data.xml" in given.said and "src/book/figure.drawn" in given.said
           or fail(given.said[-900:]))
    unlisted = Given(os.path.join(work, "unlisted"),
                     pages={"a.xhtml": page("<h1>A</h1><p>Words.</p>")},
                     extra={"OPS/left.xml": notes, "notes/left": notes})
    unlisted.run("--active-content", "refuse", code=1)
    yield ("and at the copy for those it doesn't, which no part holds: each is named, the "
           "files are said to be the book's own, with what to do, and nothing of LaTeX",
           lambda: "book.epub (OPS/left.xml)" in unlisted.said
           and "book.epub (notes/left)" in unlisted.said and "the book's own" in unlisted.said
           and "--active-content strip" in unlisted.said and "LaTeX" not in unlisted.said
           and not unlisted.now or fail(unlisted.said[-900:]))
    paged = Given(os.path.join(work, "paged"), pages={"t.html": titled})
    paged.run("--active-content", "refuse", code=1)
    yield ("and for a page with a script only an EPUB's reader reads, said the same way, "
           "with no report asked for",
           lambda: "book.epub (OPS/t.html)" in paged.said and "the book's own" in paged.said
           and "--active-content strip" in paged.said and "report it" not in paged.said
           and not paged.now or fail(paged.said[-900:]))


def case_packed_further(work):
    """A copy that the strip leaves packed further than an unpacker takes
    of a stranger's EPUB is read again and dated as the copy it is."""
    claims = "".join(f'    <meta property="schema:{name}">{said}</meta>\n' for name, said in (
        ("accessMode", "textual"), ("accessMode", "visual"), ("accessModeSufficient", "textual"),
        ("accessibilityFeature", "tableOfContents"), ("accessibilityHazard", "none"),
        ("accessibilityFeature", "structuralNavigation"),
        ("accessibilityFeature", "alternativeText"), ("accessibilitySummary", "Fine.")))
    # Letters that pack little, in a script, after spaces that pack a
    # thousand times: under the unpacker's limit with it, and over without.
    noise = "".join(f"{n * 2654435761 % 2 ** 32:08x}" for n in range(300))
    drawn = ('<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><desc>'
             + " " * (6 << 20) + f"</desc><script>go() // {noise}</script>"
             '<rect width="1" height="1"/></svg>')
    given = Given(work, pages={"a.xhtml": page('<h1>A</h1><p><img src="d.svg" alt="A dot"/></p>')},
                  files={"d.svg": drawn.encode()}, metadata=claims)

    def packed(path):
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("OPS/d.svg")
            return info.file_size / info.compress_size

    before = packed(given.upstream)
    given.run("--active-content", "strip")
    date = given.metadata().get("dcterms:modified") or [""]
    yield ("a drawing that's spaces but for its script packs further, with the script out, than "
           "an unpacker takes of a stranger's EPUB, and the copy is read again and dated all the "
           "same, with a row for the date and one for the drawing",
           lambda: before < bags.MOST_RATIO < packed(given.made)
           and given.rows == [["OPS/book.opf", "metadata", f"dcterms:modified: {date[0]}"],
                              ["OPS/d.svg", "active-content-taken-out", "scripts (1)"]]
           and date[0] > "2025" and b"go()" not in given.now["OPS/d.svg"]
           or fail(repr((before, given.rows)) + given.said[-600:]))


def case_own_files(work):
    """What a person changes in the part's own folder goes back too, to where
    it came from, beside the package document's folder or in it."""
    beside = ('<p><img src="../art/side.png" alt="A line"/> <img src="/art/side.png" alt="It"/> '
              '<a href="/wiki/Salt">Salt</a> <a href="../../../up.xhtml">Up</a>')
    given = Given(work, pages={"a.xhtml": page(
        f'<h1>A</h1>{beside}</p><p><img src="a.png" alt="A dot"/></p>')},
        files={"a.png": GRAY, "../art/side.png": GRAY, "style.css": b"p { margin: 0 }"})
    for name in ("a.png", "new.png", "outside/art/side.png", "outside/top.png"):
        with open(given.project.source(name), "wb") as fh:
            fh.write(BLACK)
    source = given.project.source("a.html")
    with open(source, encoding="utf-8") as fh:
        text = fh.read()
    with open(source, "w", encoding="utf-8") as fh:
        fh.write(text.replace("</p></body>", '<img src="new.png" alt="Another"/> <img src="outside'
                              '/top.png" alt="One more"/> <a href="gone.pdf">more</a></p></body>'))
    given.run()
    yield ("a picture replaced is replaced, one added is added and in the manifest, and one that "
           "isn't there is said", lambda: given.now["OPS/a.png"] == BLACK
           and given.now.get("OPS/new.png") == BLACK
           and 'href="new.png" media-type="image/png"' in given.text("book.opf")
           and "OPS/gone.pdf" not in given.now
           and ["OPS/a.xhtml", "names-no-file", "OPS/gone.pdf"] in given.rows
           and "gone.pdf" in given.said or fail(repr(given.rows)))
    yield ("so are those outside the package document's folder, each where the EPUB has it",
           lambda: given.now["art/side.png"] == BLACK and given.now.get("top.png") == BLACK
           and 'href="../top.png" media-type="image/png"' in given.text("book.opf")
           and '<img src="../top.png" alt="One more"/>' in given.text("a.xhtml")
           and beside in given.text("a.xhtml") or fail(given.text("a.xhtml")))
    yield ("and the rest is as it was, by the report as well", lambda: given.changed()
           == ["OPS/a.png", "OPS/a.xhtml", "OPS/book.opf", "OPS/new.png", "art/side.png", "top.png"]
           == given.said_to_change() or fail(repr((given.changed(), given.said_to_change()))))


# --------------------------------------------------------------------------
# what's asked, and answered
# --------------------------------------------------------------------------

def case_asked(work):
    """What a run leaves to decide, with what it takes to decide it."""
    given = Given(work, title="Salt", pages={
        "a.xhtml": page(
            '<h1>Trade</h1><p>Salt went south, as the map shows.</p><figure><img src="map.png"/>'
            '<figcaption>Figure 1. The routes</figcaption></figure><p>It came back as gold.</p>'
            '<table><tr><td>Year</td><td>Loads</td></tr><tr><td>1301</td><td>5</td></tr>'
            '<tr><td>1302</td><td>6</td></tr></table>'
            '<table><thead><tr><th>Good</th><th>Price</th></tr></thead><tbody><tr><td>Salt</td>'
            '<td>1</td></tr></tbody></table>'
            '<table><caption>Prices, by town</caption><thead><tr><th>Town</th><th>Price</th></tr>'
            '</thead><tbody><tr><td>Gao</td><td>1</td></tr></tbody></table>'
            '<p>See <a href="https://example.org/salt">https://example.org/salt</a>.</p>'),
        "b.xhtml": page('<h1>Gold</h1><p><img src="map.png"/><img src="media/coin.png" '
                        'alt="coin.png"/></p>')},
        files={"map.png": GRAY, "media/coin.png": BLACK},
        contents=[("a.xhtml", "1 Trade"), ("b.xhtml", "2 Gold")])
    asked = decisions.asked(given.run().folder, "book")
    pictures = {one["file"]: one for one in asked["pictures"]}
    yield ("a picture once, with each page it's on, the words around it, its caption, and what it "
           "says now", lambda: list(pictures) == ["map.png", "media/coin.png"]
           and pictures["map.png"]["pages"] == ["a", "b"]
           and pictures["map.png"]["before"].endswith("as the map shows.")
           and pictures["map.png"]["after"].startswith("It came back as gold.")
           and pictures["map.png"]["caption"] == "Figure 1. The routes"
           and pictures["media/coin.png"]["alt"] == "coin.png"
           and pictures["media/coin.png"]["key"] == "b/media/coin.png" or fail(repr(pictures)))
    tables = asked["tables"]
    yield ("a table with its cells, the guess at its headers, and where its description goes; one "
           "whose page marks them only for that; and one that has both not at all",
           lambda: [(one["headers"], one["by"], one["caption_key"], one["rows"][0], one["size"])
                    for one in tables]
           == [("first-row", "guess", "a#table-1", ["Year", "Loads"], [3, 2]),
               ("first-row", "page", "a#table-2", ["Good", "Price"], [2, 2])]
           or fail(repr(tables)))
    yield ("a link with the words before it, and the pages' titles as the book has them",
           lambda: asked["links"] == [{"url": "https://example.org/salt", "context": "See",
                                       "pages": ["a"]}]
           and asked["titles"] == {"a": "1 Trade", "b": "2 Gold"} and asked["more"] == {}
           or fail(repr(asked)))
    path = given.project.sidecar("image-alt.csv", "book")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("Image,Alt\r\nmap.png,An old answer\r\nkept.png,\"'-40 degrees\"\r\n"
                 "map.png,A later one\r\n")
    written = given.answer(
        pictures=[{"key": "map.png", "alt": "=Two  routes\nsouth"},
                  {"key": "b/media/coin.png", "alt": ""}],
        tables=[{"key": tables[0]["key"], "headers": "first-column", "caption_key": "a#table-1",
                 "caption": "Loads by year"}, {"key": tables[1]["key"], "caption_key": "a#table-2"}],
        links=[{"url": "https://example.org/salt", "replacement": "the salt trade"}])
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    yield ("an answer takes the place of the row that had its key, others stay, a cell a "
           "spreadsheet would run is guarded, and who answered and when is kept",
           lambda: written == {"image-alt.csv": 2, "table-headers.csv": 1, "table-captions.csv": 1,
                               "bare-links.csv": 1}
           and [row[:2] for row in rows] == [["Image", "Alt"], ["kept.png", "'-40 degrees"],
                                             ["map.png", "'=Two routes south"],
                                             ["b/media/coin.png", ""]]
           and rows[2][-2:] == ["", "RS 2026-01-02"] or fail(repr((written, rows))))
    headers = rows_of(given.project.sidecar("table-headers.csv", "book"))
    yield ("a person's headers aren't said to be drafted by TextbookImprover where they differ",
           lambda: len(headers) == 1 and headers[0][1] == "first-column"
           and headers[0][-2:] == ["", "RS 2026-01-02"] or fail(repr(headers)))
    given.answer(tables=[{"key": tables[0]["key"], "headers": "first-row"}])
    headers = rows_of(given.project.sidecar("table-headers.csv", "book"))
    yield ("and are where they're its guess, taken; the answer before in its place",
           lambda: len(headers) == 1 and headers[0][1] == "first-row"
           and headers[0][-2:] == ["TI", "RS 2026-01-02"] or fail(repr(headers)))
    left = decisions.asked(given.run().folder, "book")
    yield ("the next run applies them all, and asks what's left", lambda: [
        left["pictures"], [one["key"] and one["caption_key"] for one in left["tables"]],
        left["links"]] == [[], ["a#table-2"], []]
        and 'alt="=Two routes south"' in given.text("a.xhtml") or fail(repr(left)))
    before = {name: open(given.project.sidecar(name, "book"), "rb").read()
              for name in sorted(os.listdir(os.path.dirname(path)))}

    def refused(**answers):
        try:
            given.answer(**answers)
        except ValueError:
            return {name: open(given.project.sidecar(name, "book"), "rb").read()
                    for name in sorted(os.listdir(os.path.dirname(path)))} == before
        return False
    yield ("an answer that isn't one is refused, and nothing of what came with it is written",
           lambda: all(refused(pictures=[{"key": "x.png", "alt": "fine"}, bad]) for bad in (
               {"key": "", "alt": "x"}, {"key": 5, "alt": "x"}, {"alt": "x"}, {"key": "y", "alt": 5},
               {"key": "y"}, {"key": "y", "alt": "x" * 5000}))
           and refused(tables=[{"key": "k", "headers": "diagonal"}])
           and refused(tables=[{"key": "k", "headers": ["first-row"]}])
           and refused(links=[{"url": "https://example.org/", "replacement": 5}]))


def case_asked_of_many(work):
    """A page of thousands of pictures, or of tables, all of them to decide
    about."""
    plain = ["", [], []]

    def row(*cells):
        return [plain, [[plain, {"t": "AlignDefault"}, 1, 1, [
            {"t": "Plain", "c": [{"t": "Str", "c": cell}]}]] for cell in cells]]

    def picture(n):
        return {"t": "Para", "c": [{"t": "Image", "c": [plain, [], [f"{n}.png", ""]]}]}

    def table(n):
        return {"t": "Table", "c": [
            plain, [None, []], [[{"t": "AlignDefault"}, {"t": "ColWidthDefault"}]] * 2, [plain, []],
            [[plain, 0, [], [row("Year", f"n{n}"), row("2001", str(n))]]], [plain, []]]}

    def asked(count, make):
        """(the seconds it takes to ask about a page of that many, and what's
        asked)."""
        folder = tempfile.mkdtemp(dir=work)
        project = projectpaths.of(folder)
        blocks = [make(n) for n in range(count)]
        columns = decisions.COLUMNS_OF
        reports = {"image-alt-missing.csv": [columns["image-alt.csv"]] + [
            [f"{n}.png", "", "a", "no alt", "", "", ""] for n in range(count)]} if make is picture else {
            "table-headers-new.csv": [columns["table-headers.csv"]] + [
                [tablecensus.key_from_pandoc(one), "first-row", "", "", "", "a.md", "", "Year", "", ""]
                for one in blocks],
            "table-captions-missing.csv": [columns["table-captions.csv"]] + [
                [f"a#table-{n}", "", "a", "Year", "", ""] for n in range(1, count + 1)]}
        for path, text in ((project.project_file(), "project:\n  title: T\n"),
                           (project.page("a", "book"), json.dumps({"blocks": blocks}))):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        for name, rows in reports.items():
            path = project.report(name, "book")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                csv.writer(fh).writerows(rows)
        # Python's own housekeeping goes over every object there is, again
        # and again as they grow in number, which isn't what's asked here.
        gc.collect()
        gc.disable()
        began = time.process_time()
        try:
            found = decisions.asked(folder, "book")
            return time.process_time() - began, found
        finally:
            gc.enable()

    def in_step(make, kind, few):
        """Whether four times as many take about four times as long, and
        the first thousand are asked about, the rest counted."""
        (some, _), (more, found) = asked(few, make), asked(4 * few, make)
        return more < 8 * max(some, 0.1) and len(found[kind]) == decisions.MOST \
            and found["more"] == {kind: 4 * few - decisions.MOST} \
            and (kind == "pictures" or all(one["caption_key"] == f"a#table-{n}" for n, one in
                                           enumerate(found[kind], 1))) \
            or fail(f"{some:.2f} s, {more:.2f} s, {len(found[kind])}, {found['more']}")
    yield ("pictures, each looked for on its page once", lambda: in_step(picture, "pictures", 5000))
    yield ("and tables, each with its description's row", lambda: in_step(table, "tables", 2000))


def case_sidecar_kept(work):
    """A sidecar a person has been at, in what a spreadsheet makes of one."""
    folder = os.path.join(work, "sidecars")
    os.makedirs(folder)
    path = os.path.join(folder, "bare-links.csv")
    with open(path, "wb") as fh:
        fh.write("URL,Replacement,Title,Source,Context,Drafted by,Reviewed,Mine\r\n"
                 "https://a.example/,caf\u00e9,,,,,,note\r\nhttps://b.example/,b\r\n".encode("cp1252"))
    decisions.merge(path, "bare-links.csv", {"https://b.example/": {
        "URL": "https://b.example/", "Replacement": "B"}})
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    yield ("one Excel saved in its own code page is made UTF-8, kept beside as it was, and a "
           "column of the person's own stays", lambda: rows[1][1] == "caf\u00e9"
           and rows[1][-1] == "note" and rows[2][:2] == ["https://b.example/", "B"]
           and any("windows-1252" in name for name in os.listdir(folder)) or fail(repr(rows)))


# --------------------------------------------------------------------------
# the talk
# --------------------------------------------------------------------------

PROGRAM = os.path.join(BIN, "remediate-epub.py")


def held(work, request, epub_path=None, into=None, before="", stop=None, heard=None, **options):
    """What the plug-in's end makes of a request, the program started by a
    shell that says something of its own first."""
    line = (before + "\n" if before else "") + " ".join(
        ["exec", *(f"'{one}'" for one in (sys.executable, PROGRAM)), "--front-end", "--projects",
         f"'{os.path.join(work, 'projects')}'"])
    stopped = threading.Event()
    one = talk.Talk(["/bin/bash", "-c", line], heard, stopped, **options)
    if stop:
        threading.Timer(stop, stopped.set).start()
    return one.hold(request, epub_path, into), one


def failed(call):
    """The words a talk fails with."""
    try:
        call()
    except talk.Failed as why_not:
        return str(why_not)
    return fail("it was held")


def case_talk(work):
    """A book sent, remediated, and given back, twice, both ends of the talk
    the ones that are used."""
    upstream = epub(os.path.join(work, "upstream.epub"), {
        "a.xhtml": page('<h1>A</h1><p><img src="a.png"/></p>', tag="")}, files={"a.png": GRAY})
    ready, one = held(work, {"do": "hello"}, before="echo 'Welcome!'; echo '{\"no\": 1}'; echo '{'")
    yield ("a shell's own words are passed over, and the set-up is told", lambda: ready["setup"][
        "projects"] == os.path.join(work, "projects") and ready["setup"]["pandoc"]
        and one.greeting == ["Welcome!", '{"no": 1}', "{"] or fail(repr((ready, one.greeting))))
    request = {"do": "remediate", "title": "Caf\u00e9 <b>&</b> /../x", "by": "RS"}
    made, steps = os.path.join(work, "made.epub"), []
    said, one = held(work, request, upstream, made,
                     heard=lambda event, text: steps.append((event, text)))
    now = members(made)
    folder = said["done"]["project"]
    yield ("the EPUB comes back whole, with what changed, what the check found before and after, "
           "and what's left", lambda: b'lang="en"' in now["OPS/a.xhtml"]
           and [one_["file"] for one_ in said["asked"]["pictures"]] == ["a.png"]
           and ["OPS/a.xhtml", "page-changed", "its language"] in said["changed"]["rows"]
           and {"no-lang", "image-without-alt"} <= {f["check"] for f in said["checked"]["before"]}
           and "no-lang" not in {f["check"] for f in said["checked"]["after"]}
           or fail(repr(said)))
    yield ("its project is named by the title's plain words and the file's digest, and the steps "
           "are told as they come",
           lambda: re.fullmatch(r"cafe-b-b-x-[0-9a-f]{8}", os.path.basename(folder))
           and [text for event, text in steps if event == "step"][0] == "Unpacking the book"
           and any(event == "said" for event, _text in steps) or fail(repr((folder, steps[:3]))))
    with open(os.path.join(folder, "output", "ti-build.yaml"), encoding="utf-8") as fh:
        record = fh.read()
    yield ("and the book is a stranger's, so LaTeX in it is held to what does no harm",
           lambda: '"trust level": "onlysafe"' in record or fail(record[:900]))
    second = os.path.join(work, "second.epub")
    again, _one = held(work, dict(request, title="Another name", answers={
        "pictures": [{"key": "a.png", "alt": "A dot"}]}), made, second)
    yield ("the copy, sent again with an answer, goes on from the EPUB it was made from",
           lambda: again["done"]["project"] == folder and not again["asked"]["pictures"]
           and b'alt="A dot"' in members(second)["OPS/a.xhtml"]
           and os.listdir(os.path.join(work, "projects")) == [os.path.basename(folder)]
           or fail(repr(again)))
    rebuilt = os.path.join(work, "rebuilt.epub")
    held(work, dict(request, form="rebuilt"), upstream, rebuilt)
    yield ("the book rebuilt has the answer too, in TextbookImprover's own markup",
           lambda: 'alt="A dot"' in members(rebuilt)["EPUB/text/ch001.xhtml"].decode()
           or fail(repr(list(members(rebuilt)))))
    with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    yield ("settings a person has edited are theirs: a form they give no target for is said",
           lambda: "none of its targets has format: source" in failed(
               lambda: held(work, request, upstream, made)))


def case_drawn(work):
    """A picture a person's asked about that a front end can't show from the
    EPUB, sent to it: an SVG drawn, and one the EPUB has under no name, or
    under another kind's."""
    def svg(inside):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                f'width="40" height="20">{inside}</svg>').encode()
    # Ten in each of ten, eight deep: a drawing that never ends.
    layers = "".join(f'<g id="l{n}">' + f'<use xlink:href="#l{n - 1}"/>' * 10 + "</g>"
                     for n in range(1, 9))
    square = svg('<rect width="40" height="20" fill="blue"/>')
    pictures = {"plain.svg": svg('<rect width="40" height="20" fill="red"/>'), "named.png": square,
                "endless.svg": svg(f'<defs><rect id="l0" width="1" height="1"/>{layers}</defs>'
                                   '<use xlink:href="#l8"/>'), "gray.png": GRAY, "gray.jpg": GRAY,
                "torn.svg": b"<svg xmlns='http://www.w3.org/2000/svg'><rect"}
    inside = [f"data:image/{kind};base64,{base64.b64encode(data).decode()}"
              for kind, data in (("svg+xml", square), ("png", GRAY))]
    upstream = epub(os.path.join(work, "drawings.epub"), {"a.xhtml": page(
        "<h1>A</h1>" + "".join(f'<p><img src="{name}"/></p>' for name in [*pictures, *inside]))},
        files=pictures)
    began = time.monotonic()
    said, _one = held(work, {"do": "remediate", "title": "Drawings"}, upstream,
                      os.path.join(work, "made.epub"))
    took = time.monotonic() - began
    asked = {one["file"] or one["key"]: one for one in said["asked"]["pictures"]}
    # Each known by the name its kind has, but for the two in the page.
    expected = {"plain.svg", "named.svg", "endless.svg", "gray.png", "torn.svg", *inside}
    window = book.Pictures(upstream)
    shown = {name: book.raster(window.shown(one) or b"") for name, one in asked.items()}
    drawn = {name: base64.b64decode(one["drawn"]) for name, one in asked.items() if "drawn" in one}
    if sandbox.apart_kind()[0] is None or not shutil.which("rsvg-convert"):
        print("  skip  bubblewrap or rsvg-convert isn't here, so no SVG is drawn")
        yield ("and none is sent", lambda: not any("svg" in name for name in drawn))
    else:
        yield ("an SVG comes as a PNG, one under another kind's name and one in the page's own "
               "markup among them, and a torn one doesn't",
               lambda: {name: data[:4] for name, data in drawn.items() if name != "endless.svg"}
               == dict.fromkeys(["plain.svg", "named.svg", *inside], b"\x89PNG")
               and set(asked) == expected or fail(repr((sorted(asked), sorted(drawn)))))
        yield ("one that would take for ever takes no longer than one may",
               lambda: took < 90 or fail(f"{took:.0f} s"))
        yield ("and the plug-in has a picture of a kind it draws itself for each",
               lambda: [shown[name] for name in ("plain.svg", "named.svg", inside[0])] == ["PNG"] * 3)
    yield ("a picture that's no SVG is sent only where the EPUB has it under no name",
           lambda: "gray.png" not in drawn and drawn[inside[1]] == GRAY
           and shown["gray.png"] == shown[inside[1]] == "PNG")
    yield ("and the plug-in draws none that isn't one of the four kinds, whatever it's called",
           lambda: shown["torn.svg"] is None and book.raster(square) is None
           and book.raster(b"") is None and book.raster(b"RIFF1234WEBPVP8 ") == "WEBP"
           and window.shown({"file": "gray.png", "drawn": "?"}) == GRAY)


def case_slips(work):
    """A book with the faults that publishers' have: a picture named as
    another kind, in another case than its file, or with a backslash; one
    that's on a server, or isn't there; and a video and a sound, which are
    described as a picture is."""
    jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
    body = ('<h1>A</h1><p><img src="photo.png"/> <img src="Fig.PNG"/> <img src="art\\gray.png"/></p>'
            '<p><img src="https://example.org/far.png"/></p>'
            '<div><video controls="controls"><source src="dot.mp4" type="video/mp4"/></video></div>'
            '<p><audio src="talk.mp3" controls="controls"/></p>')
    files = {"photo.png": jpeg, "fig.png": GRAY, "art/gray.png": GRAY,
             "dot.mp4": b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom", "talk.mp3": b"ID3\x04\x00\x00\x00\x00\x00\x00"}
    upstream = epub(os.path.join(work, "slips.epub"), {"a.xhtml": page(body)}, files=files)
    request = {"do": "remediate", "title": "Slips"}
    said, _one = held(work, request, upstream, os.path.join(work, "made.epub"))
    asked = said["asked"]["pictures"]
    yield ("a copy of it is made, and each is asked about as what it is",
           lambda: [(one["file"], one["kind"]) for one in asked] == [
               ("photo.jpg", "picture"), ("fig.png", "picture"), ("art/gray.png", "picture"),
               ("https://example.org/far.png", "picture"), ("dot.mp4", "video"),
               ("talk.mp3", "audio")] or fail(repr(asked)))
    yield ("the plug-in says so, and where one is that it doesn't show",
           lambda: book.left(said["asked"]) == "4 pictures, 1 video, and 1 sound"
           and [book.unseen(one, False).split(".")[0] for one in asked[3:]] == [
               "This picture isn't in the EPUB", "Open the book to play this video",
               "Open the book to play this sound"])
    answers = {"pictures": [{"key": one["key"], "alt": f"Number {n}"}
                            for n, one in enumerate(asked)]}
    again, _one = held(work, dict(request, answers=answers), upstream,
                       os.path.join(work, "again.epub"))
    wanted = body
    for old, new in (('photo.png"/>', 'photo.png" alt="Number 0" />'),
                     ('Fig.PNG"/>', 'Fig.PNG" alt="Number 1" />'),
                     ('gray.png"/>', 'gray.png" alt="Number 2" />'),
                     ('far.png"/>', 'far.png" alt="Number 3" />'),
                     ('<video controls="controls">', '<video controls="controls" aria-label="Number 4">'),
                     ('mp3" controls="controls"/>', 'mp3" controls="controls" aria-label="Number 5"/>')):
        wanted = wanted.replace(old, new)
    yield ("what a person says of each is written where the publisher named it, in the "
           "publisher's own words, and nothing's left to decide",
           lambda: members(os.path.join(work, "again.epub"))["OPS/a.xhtml"].decode()
           == page(wanted) and again["asked"]["pictures"] == []
           or fail(members(os.path.join(work, "again.epub"))["OPS/a.xhtml"].decode()))
    held(work, dict(request, form="rebuilt"), upstream, os.path.join(work, "rebuilt.epub"))
    yield ("and the book rebuilt from it has them too",
           lambda: all(f'"Number {n}"' in b"".join(
               members(os.path.join(work, "rebuilt.epub")).values()).decode("utf-8", "replace")
               for n in range(3)))
    lacking = epub(os.path.join(work, "lacking.epub"), {"a.xhtml": page(
        '<h1>A</h1><p><img src="gone.png" alt="A map"/></p>')})
    said, one = held(work, dict(request, title="Lacking"), lacking, os.path.join(work, "copy.epub"))
    yield ("a picture that isn't there isn't there in the copy either, and that's said",
           lambda: members(os.path.join(work, "copy.epub"))["OPS/a.xhtml"]
           == members(lacking)["OPS/a.xhtml"]
           and any("could not be resolved" in line and "gone.png" in line for line in one.lines)
           or fail(repr(one.lines)))
    yield ("a book can't be rebuilt without it, and why is all that's said",
           lambda: failed(lambda: held(work, dict(request, title="Lacking", form="rebuilt"), lacking,
                                       os.path.join(work, "none.epub"))).split("\n")[-4:-2]
           == ["UNRESOLVED: a.json references missing gone.png.",
               "Stopping: 1 media reference(s) could not be resolved."])


def case_stopped(work):
    """A job stopped, and what was running with it."""
    upstream = epub(os.path.join(work, "upstream.epub"), {
        f"p{n}.xhtml": page(f"<h1>{n}</h1><p>Words.</p>") for n in range(40)})
    began = time.monotonic()
    reached = threading.Event()

    def stop():
        try:
            held(work, {"do": "remediate", "title": "Stopped"}, upstream,
                 os.path.join(work, "made.epub"), stop=2.5,
                 heard=lambda event, text: reached.set())
        except talk.Stopped:
            return time.monotonic() - began
        return fail("it ended by itself")
    took = stop()
    time.sleep(0.5)
    running = quiet(["ps", "-eo", "args"]).stdout
    yield ("closing the program's input ends it and all it started, in good time",
           lambda: reached.is_set() and took < 2.5 + frontend.GRACE
           and os.path.join(work, "projects") not in running or fail(repr((took, running))))


def case_not_taken(work):
    """A request that isn't right, written by hand."""
    upstream = epub(os.path.join(work, "upstream.epub"), {"a.xhtml": page("<h1>A</h1>")})
    data = open(upstream, "rb").read()
    right = {"textbookimprover": 1, "do": "remediate", "title": "A", "size": len(data),
             "sha256": hashlib.sha256(data).hexdigest()}
    body = base64.b64encode(data) + b"\n"
    # A temporary folder of its own: another case may be at work in the usual one.
    scratch = os.path.join(work, "tmp")
    os.mkdir(scratch)

    def answered(first, rest=b""):
        """The last event a request gets, its input held open till then."""
        process = subprocess.Popen(
            [sys.executable, PROGRAM, "--front-end", "--projects", os.path.join(work, "projects")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=dict(os.environ, TMPDIR=scratch))
        try:
            process.stdin.write((first if isinstance(first, bytes) else json.dumps(first).encode())
                                + b"\n" + rest)
            process.stdin.flush()
            last = None
            for line in process.stdout:
                last = json.loads(line)
            return last
        finally:
            process.stdin.close()
            process.stdout.close()
            process.wait(60)

    def refused(words, first, rest=b""):
        last = answered(first, rest)
        return last["event"] == "failed" and words in last["why"] or fail(repr(last))
    yield ("a line that isn't JSON, one that's another's, and another protocol's",
           lambda: refused("isn't a line of JSON", b"GET / HTTP/1.1")
           and refused("isn't one of a front end's", {"do": "hello"})
           and refused("one of the two is older", dict(right, textbookimprover=2)))
    yield ("a size that isn't one, a file shorter, longer, or other than it's said to be, and one "
           "that isn't base64",
           lambda: all(refused("size", dict(right, size=size)) for size in (-1, 0, True, "9", 2 ** 60))
           and refused("ends before its end", right, base64.b64encode(data[:-3]) + b"\n\n")
           and refused("longer than its size", dict(right, size=len(data) - 3), body)
           and refused("digest", dict(right, sha256="0" * 64), body)
           and refused("base64", right, b"not this!\n"))
    yield ("a line of JSON nested past what a reader goes to",
           lambda: refused("isn't a line of JSON", b"[" * 200000))
    yield ("a form, an option, a title, or answers there's no such thing as",
           lambda: refused("form", dict(right, form="other"), body)
           and refused("active_content", dict(right, active_content="yes"), body)
           and refused("sandbox", dict(right, sandbox="no"), body)
           and refused("metadata", dict(right, metadata=False), body)
           and refused("title", dict(right, title=["A"]), body)
           and refused("answers", dict(right, answers=["x"]), body)
           and refused("answers", dict(right, answers={"pictures": "x"}), body))
    yield ("and nothing is left behind by any of them",
           lambda: not os.path.exists(os.path.join(work, "projects")) and not os.listdir(scratch)
           or fail("something is"))


def plugin_settings(disk):
    """The plug-in's settings window with nothing of Qt's in it, its
    settings in a class that writes to disk when Calibre's does
    (calibre.utils.config.JSONConfig, read at 9.21.0)."""
    class JSONConfig(dict):
        def __init__(self, _name):
            dict.__init__(self)
            self.defaults, self.no_commit = {}, False

        def commit(self):
            if not self.no_commit:
                disk.clear()
                disk.update(self)

        def __setitem__(self, name, value):
            dict.__setitem__(self, name, value)
            self.commit()

        def __enter__(self):
            self.no_commit = True

        def __exit__(self, *_why):
            self.no_commit = False
            self.commit()

    def module(name, **held):
        made = types.ModuleType(name)
        made.__dict__.update(held)
        made.__getattr__ = lambda _name: type("Nothing", (), {"__init__": lambda *_a, **_k: None})
        return made
    stands = {"calibre": module("calibre"), "calibre.gui2": module("calibre.gui2"),
              "calibre.utils": module("calibre.utils"),
              "calibre.utils.config": module("calibre.utils.config", JSONConfig=JSONConfig),
              "calibre_plugins": module("calibre_plugins"),
              "calibre_plugins.textbookimprover": module("calibre_plugins.textbookimprover",
                                                         talk=talk),
              "qt": module("qt"), "qt.core": module("qt.core")}
    before = {name: sys.modules.get(name) for name in stands}
    sys.modules.update(stands)
    try:
        window = load(os.path.join(PLUGIN, "config.py"), "plugin_config").Settings
    finally:
        for name, was in before.items():
            if was is None:
                del sys.modules[name]
            else:
                sys.modules[name] = was
    settings = window.__new__(window)
    settings.stopped = threading.Event()
    settings.chosen = lambda: {"folder": "~/ti", "strip_metadata": False}
    return settings


def case_plugin(work):
    """The plug-in's own modules, away from Calibre."""
    def started(folder, projects="", distribution="", windows=False, shell="/bin/bash"):
        return talk.command(folder, projects, distribution, windows,
                            {"SHELL": shell, "SystemRoot": r"D:\Win"})
    yield ("TextbookImprover is started by the person's own shell, as a terminal starts one, its "
           "folder quoted, or found by $T",
           lambda: started("/opt/it's here/") == [
               "/bin/bash", "-lic", "exec python3 '/opt/it'\"'\"'s here'/bin/remediate-epub.py "
               "--front-end"]
           and started("", "~/my books", shell="/usr/bin/zsh") == [
               "/usr/bin/zsh", "-lic", 'exec python3 "${T:?}"/bin/remediate-epub.py --front-end '
               "--projects ~/'my books'"]
           and started("~/ti", shell="/usr/bin/fish")[0] == "/bin/bash"
           or fail(repr((started("/opt/it's here/"), started("", "~/my books")))))
    yield ("and on Windows by the one in WSL, in the distribution that's chosen",
           lambda: started("~/ti", "", "Ubuntu-24.04", True)[1:] == [
               "-d", "Ubuntu-24.04", "--exec", "bash", "-lic",
               "exec python3 ~/ti/bin/remediate-epub.py --front-end"]
           and "wsl.exe" in started("~/ti", "", "", True)[0]
           and started("~/ti", "", "", True)[1] == "--exec")
    shell = quiet(["/bin/bash", "-c", "T='/x y'; printf '%s|' " + " ".join(
        talk.quoted(one) for one in ("", "~/a b", "/c'd; rm -rf /", "$T", "$(date)"))],
        env={"HOME": "/home/me"}).stdout
    yield ("a folder's name is only ever a name to the shell",
           lambda: shell == "/x y|/home/me/a b|/c'd; rm -rf |/x y|$(date)|" or fail(shell))
    listing = "Ubuntu\r\ndocker-desktop\r\ndocker-desktop-data\r\nDebian\r\n"

    def lists(data, code=0):
        return talk.distributions(lambda *_a, **_k: subprocess.CompletedProcess([], code, data, b""))
    yield ("WSL's distributions are read in UTF-8 and in the UTF-16 an older one writes",
           lambda: lists(listing.encode()) == lists(listing.encode("utf-16-le")) == ["Ubuntu",
                                                                                    "Debian"]
           and lists(b"No such thing", 1) == [])
    # A stand-in for wsl.exe, which runs what follows --exec.
    door = os.path.join(work, "wsl")
    with open(door, "w", encoding="utf-8") as fh:
        fh.write('#!/bin/bash\nwhile [ "$1" != --exec ]; do shift; done; shift\necho "$@" > "'
                 + os.path.join(work, "asked") + '"\nexec "$@"\n')
    os.chmod(door, 0o755)
    arguments = [door, *started(ROOT, os.path.join(work, "projects"), "Ubuntu", True)[1:]]
    said = talk.Talk(arguments, environment=dict(os.environ, HOME=work)).hold({"do": "hello"})
    yield ("the whole line survives the way through WSL's door", lambda: said["setup"]["projects"]
           == os.path.join(work, "projects") or fail(repr(said)))
    empty = {"PATH": os.environ["PATH"], "HOME": work}
    yield ("a folder that isn't TextbookImprover's, a T that isn't set, a shell with no Python, "
           "and a program that can't be started each say so",
           lambda: "There's no bin/remediate-epub.py" in failed(
               lambda: talk.Talk(["/bin/bash", "-c", talk.shell_line("/nowhere", "")],
                                 environment=empty).hold({"do": "hello"}))
           and "the shell has no T" in failed(
               lambda: talk.Talk(["/bin/bash", "-c", talk.shell_line("", "")],
                                 environment=empty).hold({"do": "hello"}))
           and "couldn't be started" in failed(
               lambda: talk.Talk(["/bin/bash", "-c", "exec nosuchthing"],
                                 environment=empty).hold({"do": "hello"}))
           and "can't be started" in failed(
               lambda: talk.Talk(["/no/such/door"]).hold({"do": "hello"})))
    broken = ("import sys\nprint('{\"textbookimprover\": 1, \"event\": \"ready\"}', flush=True)\n"
              "sys.stdin.readline()\nprint('{\"textbookimprover\": 1, \"event\": \"book\", "
              "\"size\": 3, \"sha256\": \"0\"}')\nprint('{\"textbookimprover\": 1, \"event\": "
              "\"data\", \"data\": \"YWI=\"}')\nprint('{\"textbookimprover\": 1, \"event\": "
              "\"done\"}')\n")
    yield ("a book that comes back in part isn't taken for whole", lambda: "didn't come back whole"
           in failed(lambda: talk.Talk([sys.executable, "-c", broken]).hold(
               {"do": "remediate"}, None, os.path.join(work, "part.epub"))))
    deaf = ("import time\nprint('{\"textbookimprover\": 1, \"event\": \"ready\"}', flush=True)\n"
            "time.sleep(60)\n")
    large = os.path.join(work, "large")
    with open(large, "wb") as fh:
        fh.write(b"x" * 2 ** 20)

    def ended():
        """Whether a job is over soon after it's stopped, its program one
        that reads nothing, with a book waiting to be read."""
        stop, began, patience = threading.Event(), time.monotonic(), talk.LEFT
        threading.Timer(1, stop.set).start()
        talk.LEFT = 1
        try:
            talk.Talk([sys.executable, "-c", deaf], None, stop).hold(
                {"do": "remediate"}, large, os.path.join(work, "none.epub"))
        except talk.Stopped:
            return time.monotonic() - began < 20
        finally:
            talk.LEFT = patience
        return False
    yield ("a program that has stopped reading doesn't outlive the job it's stopped with", ended)
    began = time.monotonic()
    why_not = failed(lambda: talk.Talk(["/bin/bash", "-c", "sleep 15 & echo Hello; exec true"]).hold(
        {"do": "hello"}))
    yield ("and one that's gone is known to be, whatever a shell's files left running",
           lambda: "couldn't be started" in why_not and "Hello" in why_not
           and time.monotonic() - began < 12 or fail(why_not))
    asked = {"pictures": [{"cover": True}, {}], "tables": [], "links": [{}, {}],
             "more": {"links": 3}}
    yield ("what's left is said in words, a cover that has a name aside",
           lambda: book.left(asked) == "1 picture and 5 links"
           and book.left({"pictures": [{"cover": True}]}) == "" and book.left({}) == ""
           or fail(book.left(asked)))
    yield ("and what came of it, a check that didn't finish never taken for one that found nothing",
           lambda: book.summary({"changed": {"rows": [["a", "page-changed", "x"]] * 2}, "checked": {
               "before": [{"severity": "error"}, {"severity": "note"}], "after": []}})
           == "2 pages changed. A check found 2 things wrong or doubtful in the book as it was "
              "(1 error), and nothing in it now."
           and "didn't finish" in book.summary({"checked": {"before": [], "after": None}})
           and book.summary({}) == "" or fail(book.summary({"checked": {"before": [], "after": None}})))
    path = epub(os.path.join(work, "pictures.epub"), {"a.xhtml": page("<h1>A</h1>")},
                files={"a b.png": GRAY})
    pictures = book.Pictures(path)
    yield ("a picture is found by the path TextbookImprover has it under, and one that isn't "
           "there, or isn't in the book, isn't", lambda: pictures.data("a b.png") == GRAY
           and pictures.data("../OPS/a b.png") == GRAY and pictures.data("no.png") is None
           and pictures.data("../../etc/passwd") is None
           and book.Pictures(__file__).data("a b.png") is None)
    markup = '<b>&</b>\n"x"'
    yield ("a book's words are never markup in Calibre's windows, nor its report anything else",
           lambda: talk.as_html(markup) == "&lt;b&gt;&amp;&lt;/b&gt;<br>&quot;x&quot;"
           and "<b>" in book.report(markup, {"changed": {"rows": [["a", "page-changed", "x"]]}}, []))
    kept = {"name": "before"}
    settings = plugin_settings(kept)
    settings.save()
    yield ("the settings are on disk once they're saved, as Calibre's own class for them writes "
           "them: as each is set by its name, and never for an update()",
           lambda: kept == {"folder": "~/ti", "strip_metadata": False} or fail(repr(kept)))
    code = {name: open(os.path.join(PLUGIN, name), encoding="utf-8").read()
            for name in os.listdir(PLUGIN) if name.endswith(".py")}
    yield ("nothing is asked in Calibre's pop-up, which no key reaches, and the button has a key",
           lambda: not [name for name, text in code.items()
                        if re.search(r"gui\.proceed_question\(", text)]
           and re.search(r'action_spec = \((?:[^()]|\n)*"Alt\+Shift\+R"\)', code["action.py"])
           or fail(repr(sorted(code))))
    first, second, off, none = (book.replacing(*has) for has in (
        (True, False, True), (True, True, True), (True, False, False), (False, False, True)))
    yield ("the window of a finished book says, before anyone chooses, that the library hasn't "
           "changed, that the EPUB there is replaced, and whether the library keeps the old one",
           lambda: all(said.startswith("Nothing in your library has changed yet.")
                       for said in (first, second, off, none))
           and "replaces this book's EPUB. Calibre keeps the old EPUB" in first
           and all("replaces this book's EPUB. The old EPUB isn't kept" in said
                   for said in (second, off))
           and "which doesn't change" in second and "settings" in off
           and "adds the remediated EPUB" in none and "replaces" not in none
           and "book.replacing(" in code["action.py"]
           or fail(repr((first, second, off, none))))
    yield ("the button that the window's words name is the one it has",
           lambda: '"&Replace the EPUB"' in code["done.py"]
           and all("choose Replace the EPUB" in said for said in (first, second, off, none))
           or fail(first))
    builder = load(os.path.join(ROOT, "util", "build-calibre-plugin.py"), "builder")
    zips = [os.path.join(work, f"{n}.zip") for n in "ab"]
    for one in zips:
        builder.build(one)
    names = zipfile.ZipFile(zips[0]).namelist()
    yield ("the zip Calibre loads has what it looks for, no more, and is the same each time",
           lambda: {"__init__.py", "plugin-import-name-textbookimprover.txt", "action.py", "talk.py",
                    "images/icon.png", "LICENSE"} <= set(names)
           and not [name for name in names if "__pycache__" in name or name.endswith(".svg")]
           and open(zips[0], "rb").read() == open(zips[1], "rb").read() or fail(repr(names)))
    yield ("the zip in the repository is what the plug-in's files make",
           lambda: builder.up_to_date() or fail("run util/build-calibre-plugin.py"))
    ours = tuple(map(int, builder.version().split(".")))
    later, earlier = (ours[0], ours[1], ours[2] + 1), (0, 0, 9)
    yield ("the set-up's check says when TextbookImprover's folder has another version of the "
           "plug-in, and nothing of the same one or of what's no version",
           lambda: talk.plug_in_said(".".join(map(str, later)), ours).startswith("A newer plug-in, ")
           and "textbookimprover-calibre.zip" in talk.plug_in_said("9.0.0", ours)
           and talk.plug_in_said(".".join(map(str, earlier)), ours).startswith("This plug-in, ")
           and [talk.plug_in_said(one, ours) for one in (
               builder.version(), "", None, "1.2", "1.2.x", "1.2.\u0663", 7)] == [""] * 7)


def case_metadata(work):
    """What a picture's file says of who made it: taken out, unless it's
    asked to be left."""
    upstream = epub(os.path.join(work, "Noted.epub"), {
        "a.xhtml": page('<h1>A</h1><p><img src="a.png" alt="A dot"/></p>')}, files={"a.png": NOTED})
    request, made = {"do": "remediate", "title": "Noted"}, os.path.join(work, "made.epub")

    def sent(**more):
        said, _one = held(work, dict(request, **more), upstream, made)
        with open(os.path.join(said["done"]["project"], "project.yaml"), encoding="utf-8") as fh:
            return (members(made)["OPS/a.png"] == NOTED,
                    any(what == "metadata-taken-out" for _w, what, _d in said["changed"]["rows"]),
                    fh.read())
    first, left, again = sent(), sent(metadata="keep"), sent(metadata="strip")
    yield ("a front end that says nothing of it has it taken out, one that asks for it to be left "
           "gets the publisher's own file, and the next that doesn't has it taken out again",
           lambda: first[:2] == (False, True) and left[:2] == (True, False)
           and again == first and left[2].count("\n  strip_metadata: report ") == 1
           or fail(repr((first, left, again))))
    folder = os.path.join(work, "projects", os.listdir(os.path.join(work, "projects"))[0])
    path = os.path.join(folder, "project.yaml")

    def by_hand(text, *arguments):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        done = quiet([sys.executable, PROGRAM, upstream, "-o", made, "--projects",
                      os.path.join(work, "projects"), *arguments])
        return done, members(made)["OPS/a.png"] == NOTED, open(path, encoding="utf-8").read()
    theirs = first[2].replace("project:\n", "project:\n  strip_metadata: report\n")
    stands, deeper = by_hand(theirs), by_hand(re.sub(r"(?m)^(?= )", "  ", first[2]),
                                              "--keep-metadata")
    yield ("a line for it that a person wrote stands, and is said; and by hand --keep-metadata "
           "leaves it, in a file that's indented another way too",
           lambda: stands[1] and stands[2] == theirs and "sets strip_metadata itself, to report"
           in stands[0].stdout and deeper[0].returncode == 0 and deeper[1]
           and "\n    strip_metadata: report " in deeper[2]
           or fail(repr((stands, deeper))))
    flow, _kept, after = by_hand("project: {identifier: noted, title: Noted}\n", "--keep-metadata")
    yield ("and where there's no place to write one, that's said and the file is as it was",
           lambda: flow.returncode == 1 and "strip_metadata: report" in flow.stderr
           and after == "project: {identifier: noted, title: Noted}\n"
           or fail(flow.stdout + flow.stderr))


def case_by_hand(work):
    """The program as a person runs it."""
    upstream = epub(os.path.join(work, "A Book.epub"), {
        "a.xhtml": page('<h1>A</h1><p><img src="a.png"/></p>', tag="")}, files={"a.png": GRAY},
        properties={"a.png": "cover-image"})

    def run(*arguments):
        return quiet([sys.executable, PROGRAM, *arguments, "--projects",
                      os.path.join(work, "projects")])
    out = os.path.join(work, "out.epub")
    done = run(upstream, "-o", out)
    projects = os.listdir(os.path.join(work, "projects"))
    yield ("it says where the EPUB is and where the answers go, and writes it where it's asked to",
           lambda: done.returncode == 0 and len(projects) == 1 and projects[0].startswith("a-book-")
           and "Left to decide" not in done.stdout and "sidecars" in done.stdout
           and b'alt="A Book"' in members(out)["OPS/a.xhtml"] or fail(done.stdout + done.stderr))
    again = run(upstream, "--form", "rebuilt", "-o", out)
    settings = open(os.path.join(work, "projects", projects[0], "conversion.yaml"),
                    encoding="utf-8").read()
    yield ("rebuilt, in the same project, its cover the cover",
           lambda: again.returncode == 0 and 'image: "src/book/a.png"' in settings
           and "EPUB/text/cover.xhtml" in members(out) or fail(again.stdout + again.stderr))
    cached = os.path.join(work, "cache")
    alone = {name: value for name, value in os.environ.items()
             if name != "TEXTBOOKIMPROVER_ISBN_RANGES"}
    with_isbn = epub(os.path.join(work, "With ISBN.epub"), {"a.xhtml": page("<h1>A</h1>")}, metadata=(
        "    <dc:identifier>urn:isbn:9780306406157</dc:identifier>\n"))
    took = quiet([sys.executable, PROGRAM, with_isbn, "--form", "rebuilt", "-o", out, "--projects",
                  os.path.join(work, "projects")], env=dict(alone, XDG_CACHE_HOME=cached))
    yield ("a book with an ISBN has it still, and its agency's site isn't asked where its hyphens go",
           lambda: took.returncode == 0 and b">urn:isbn:9780306406157</dc:identifier>"
           in members(out)["EPUB/content.opf"] and not os.path.exists(
               os.path.join(cached, "textbookimprover", "isbn")) and "hyphenate" not in took.stdout
           or fail(took.stdout + took.stderr))
    numbered = epub(os.path.join(work, "Numbered.epub"), {
        "0001.xhtml": page('<p><img src="a.png"/></p>'), "0010.xhtml": page("<h1>Ten</h1>")},
        files={"a.png": GRAY}, properties={"a.png": "cover-image"})
    with_cover = run(numbered, "--form", "rebuilt", "-o", out)
    now = members(out)
    yield ("a page that only shows the cover isn't in it twice, whatever its name, and no other "
           "page is left out",
           lambda: with_cover.returncode == 0 and "EPUB/text/cover.xhtml" in now
           and [name for name in now if name.startswith("EPUB/text/ch")] == ["EPUB/text/ch001.xhtml"]
           and b"Ten" in now["EPUB/text/ch001.xhtml"]
           or fail(repr(list(now)) + with_cover.stdout + with_cover.stderr))
    projects = sorted(os.listdir(os.path.join(work, "projects")))
    none, no_epub = run(os.path.join(work, "none.epub")), run(__file__)
    yield ("a file that isn't there, and one that isn't an EPUB, are said, with no project made",
           lambda: none.returncode and "no such file" in none.stderr and no_epub.returncode
           and "isn't a zip" in no_epub.stdout + no_epub.stderr
           and sorted(os.listdir(os.path.join(work, "projects"))) == projects
           or fail(none.stderr + no_epub.stdout + no_epub.stderr))
    scripted = epub(os.path.join(work, "Scripted.epub"), {"a.xhtml": page(
        "<h1>A</h1><script>go()</script>")}, properties={"a.xhtml": "scripted"})
    refused = run(scripted, "--active-content", "refuse")
    folder = next(name for name in os.listdir(os.path.join(work, "projects"))
                  if name.startswith("scripted-"))
    with open(os.path.join(work, "projects", folder, "conversion.yaml"), "w",
              encoding="utf-8") as fh:
        fh.write("targets:\n  mine:\n    format: html\n")
    edited = run(scripted)
    yield ("why a run stopped is said once, by the run, and what this program finds itself, by it",
           lambda: refused.returncode == 1 and refused.stdout.count("Nothing was converted.") == 1
           and refused.stderr == f"{scripted} isn't remediated.\n"
           and edited.returncode == 1 and edited.stderr.startswith(
               f"{scripted} isn't remediated: ")
           and edited.stderr.endswith("delete the file and it's written again.\n")
           and "has been edited" not in edited.stdout
           or fail(refused.stdout + refused.stderr + edited.stderr))


CASES = [
    ("an EPUB given back with everything there is to decide in it decided", case_copy),
    ("what the package document says of the copy", case_claims),
    ("a picture whose text may not describe it", case_doubted),
    ("the copy's report", case_report),
    ("the cover's name", case_cover),
    ("an EPUB 2", case_epub2),
    ("what the copy can't change", case_left_alone),
    ("an EPUB made to do harm, or that isn't one", case_strangers),
    ("what can run taken out", case_active),
    ("what can run in a member by another name, taken out", case_active_members),
    ("a copy packed further than an unpacker takes, once what can run is out",
     case_packed_further),
    ("files a person has changed in the part's own folder", case_own_files),
    ("what a run leaves to decide", case_asked),
    ("a page of thousands of things to decide", case_asked_of_many),
    ("a sidecar a spreadsheet has saved", case_sidecar_kept),
    ("a book sent, remediated, and given back, twice", case_talk),
    ("a picture a front end can't show, sent to it", case_drawn),
    ("a book with the faults that publishers' have", case_slips),
    ("a job stopped, and what was running with it", case_stopped),
    ("a request that isn't right", case_not_taken),
    ("the plug-in's own modules, away from Calibre", case_plugin),
    ("what a picture's file says of who made it, taken out or left", case_metadata),
    ("the program as a person runs it", case_by_hand),
]


# Started first, so that none is waited on alone at the end.
SLOW = {"an EPUB given back with everything there is to decide in it decided",
        "a book sent, remediated, and given back, twice",
        "a book with the faults that publishers' have", "the program as a person runs it"}


def run_cases(cases):
    """The cases one after another, here: how many checks failed."""
    failed_checks = 0
    for label, case in cases:
        print(f"\n{label[:1].upper()}{label[1:]}.")
        work = tempfile.mkdtemp(prefix="remediate-tests-")
        try:
            for name, check in case(work):
                try:
                    ok = bool(check())
                except RAISED as exc:
                    ok, name = False, f"{name}  ({why(exc)})"
                print(f"  {'ok  ' if ok else 'FAIL'}  {name}")
                failed_checks += not ok
        except RAISED as exc:
            print(f"  ERROR {label}: {why(exc)}")
            failed_checks += 1
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return failed_checks


def main():
    if shutil.which("pandoc") is None:
        sys.exit("pandoc is not on the path.")
    version = subprocess.run(["pandoc", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < (3, 9):
        sys.exit(f"Pandoc {version} is too old; these tests need 3.9 or later, as convert.py "
                 "does.")
    failed, ran = parallel.suite(
        __file__, CASES, run_cases,
        "Check an EPUB given back remediated, and the talk with a front end.", first=SLOW)
    print(f"\n{failed} check(s) failed across {ran} case(s)" if failed
          else "\nall checks of the remediated EPUB passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

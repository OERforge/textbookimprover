#!/usr/bin/env python3
"""
run-unpack-tests.py -- check unpack-epub.py and what convert.py makes of
what it writes.

    python3 tests/run-unpack-tests.py

The EPUB is built here, by hand, and is shaped like the three publishers'
EPUBs the unpacker was written against rather than like anything this
project writes: its package sits in a directory of its own with the pages
one level further down, a page refers to an image above it and to a
place inside another page, the navigation nests a chapter's sections
under it and names one place inside a page, one page is not well-formed
XML, one "image" is a web server's error page, and the spine holds a
page the navigation never names. Unpacking needs nothing but Python;
the last case converts the result and needs Pandoc.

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
import collections
import csv
import glob
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
sys.path.insert(0, HERE)
from checkprint import RAISED, print, why  # noqa: A004,E402
import laidout  # noqa: E402
import parallel  # noqa: E402
import sandboxsaid  # noqa: E402

# The project an unpacker made of a folder: where its pages, its report,
# and a run's outputs are.
P = laidout.projectpaths.of
sys.path.insert(0, os.path.join(ROOT, "lib"))

ONE_PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2"
    "FzhVAAAAAElFTkSuQmCC")
XHTML = ('<?xml version="1.0" encoding="UTF-8"?>\n<html xmlns="http://www.w3.'
         'org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en">'
         '<head><title>{title}</title></head><body>{body}</body></html>')

OPF = """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="id">https://example.org/books/a-small-book</dc:identifier>
<dc:title>A "Small" Book</dc:title><dc:language>en-CA</dc:language>
<dc:creator>First Author</dc:creator><dc:creator>Second Author</dc:creator>
<dc:publisher>The Press</dc:publisher>
<dc:rights>© 2026 The Press. Licensed under CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).</dc:rights>
<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>
</metadata>
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="c1" href="text/chapter%201.xhtml" media-type="application/xhtml+xml"/>
<item id="s1" href="text/section-1-1.xhtml" media-type="application/xhtml+xml"/>
<item id="cr" href="text/credits.xhtml" media-type="application/xhtml+xml"/>
<item id="im" href="images/curve.png" media-type="image/png"/>
<item id="bad" href="images/file1.html" media-type="text/html"/>
<item id="css" href="style.css" media-type="text/css"/>
</manifest>
<spine><itemref idref="nav"/><itemref idref="c1"/><itemref idref="s1"/>
<itemref idref="cr"/></spine>
</package>
"""

NAV = XHTML.format(title="Contents", body="""
<nav epub:type="toc"><ol>
<li><a href="text/chapter%201.xhtml">Chapter 1</a><ol>
  <li><a href="text/section-1-1.xhtml">Section 1.1</a><ol>
    <li><a href="text/section-1-1.xhtml#deep">A place inside</a></li></ol></li>
</ol></li>
</ol></nav>""")

PAGES = {
    "OEBPS/text/chapter 1.xhtml": XHTML.format(title="Chapter 1", body=(
        '<section><h1>Chapter 1</h1><p>See <a href="section-1-1.xhtml#deep">'
        'the deep place</a> and <a href="https://example.org/x.xhtml">out'
        '</a>.</p><p><img src="../images/curve.png" alt="A curve"/> '
        '<img src="../images/file1.html" alt="Lost"/></p></section>')),
    # Not well-formed: an unclosed <br>, as Asciidoctor wrote one.
    "OEBPS/text/section-1-1.xhtml": XHTML.format(title="Section 1.1", body=(
        '<section><h1>Section 1.1</h1><p id="deep">Deep,<br>and back to '
        '<a href="chapter%201.xhtml">the chapter</a>.</p></section>')),
    "OEBPS/text/credits.xhtml": XHTML.format(title="Credits", body=(
        "<h1>Credits</h1><p>Thanks.</p>")),
}


def build_epub(path, opf=OPF):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:'
                   'oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/book.opf" media-type="applic'
                   'ation/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/book.opf", opf)
        z.writestr("OEBPS/nav.xhtml", NAV)
        for name, text in PAGES.items():
            z.writestr(name, text)
        z.writestr("OEBPS/images/curve.png", ONE_PIXEL)
        z.writestr("OEBPS/images/file1.html",
                   "<html>\r\n<head><title>403 Forbidden</title></head>")
        z.writestr("OEBPS/style.css", "body {}\n")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


def case_unpack(work):
    os.makedirs(work)
    epub = os.path.join(work, "small.epub")
    build_epub(epub)
    out = os.path.join(work, "small")
    result = subprocess.run(["python3", os.path.join(BIN, "unpack-epub.py"),
                             epub, "-o", out, "--part", "book"], capture_output=True, text=True)
    again = subprocess.run(["python3", os.path.join(BIN, "unpack-epub.py"),
                            epub, "-o", out, "--part", "book"], capture_output=True, text=True)
    import yaml
    project = yaml.safe_load(read(P(out).project_file()))["project"]
    chapter = read(P(out).source("chapter-1.html"))
    with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        report = {(r["Where"], r["Check"]) for r in csv.DictReader(fh)}
    return [
        ("the run succeeds, a page per content document, the navigation "
         "document not among them",
         lambda: result.returncode == 0
         and sorted(n for n in os.listdir(P(out).sources()) if n.endswith(".html"))
         == ["chapter-1.html", "credits.html", "section-1-1.html"]),
        ("a page's name needs no encoding in a link",
         lambda: os.path.exists(P(out).source("chapter-1.html"))),
        ("a link to another page of the book is a link to that page, its "
         "fragment kept",
         lambda: 'href="section-1-1.html#deep"' in chapter
         and 'href="chapter-1.html"' in read(P(out).source("section-1-1.html"))),
        ("a link out of the book is left alone",
         lambda: 'href="https://example.org/x.xhtml"' in chapter),
        ("an image is where it was beside the package, and the page says so",
         lambda: 'src="images/curve.png"' in chapter
         and os.path.exists(P(out).source("images", "curve.png"))),
        ("a page that is not well-formed XML is unpacked all the same, "
         "unchanged but for its references",
         lambda: "Deep,<br>and back" in read(P(out).source("section-1-1.html"))),
        ("the package's metadata is the project's, the identifier made an "
         "XML name",
         lambda: project["title"] == 'A "Small" Book'
         and project["language"] == "en-CA"
         and project["authors"] == ["First Author", "Second Author"]
         and project["identifier"] == "example.org-books-a-small-book"
         and project["publisher"] == "The Press"),
        ("the license the rights' Creative Commons deed names, by its SPDX identifier",
         lambda: project.get("license") == "CC-BY-SA-4.0"),
        ("the navigation is the contents: a chapter's page opens its group",
         lambda: project["contents"][1]["title"] == "Chapter 1"
         and [i["page"] for i in project["contents"][1]["items"]]
         == ["chapter-1", "section-1-1"]),
        ("the navigation document, in the spine, is a contents page the run writes, where it "
         "was, and is said to be", lambda: project["contents"][0]
         == {"generate": "toc", "name": "nav"} and ("nav.html", "contents-page") in report),
        ("no group around the whole book, and no marks to say the pages "
         "are sources",
         lambda: len(project["contents"]) == 3 and "convert" not in read(P(out).project_file())),
        ("a spine page the navigation never names is listed last and "
         "reported",
         lambda: project["contents"][-1]["page"] == "credits"
         and ("credits.html", "not-in-navigation") in report),
        ("an image that is an error page is reported as what it is",
         lambda: ("images/file1.html", "image-is-not-an-image") in report),
        ("a navigation entry inside a page is reported, not made a page",
         lambda: ("navigation", "entries-inside-pages") in report),
        ("a directory that already holds a book is refused",
         lambda: again.returncode != 0 and "not empty" in again.stderr),
    ]


# The people as Pandoc's EPUB writer gives them, each role in a meta
# refining its element; one as EPUB 2 gives it, in opf:role; a role that's
# a relator's term, one that's no relator, and none; and a name with a
# control character in it.
PEOPLE = """<dc:creator id="a1">First Author</dc:creator>
<meta refines="#a1" property="role" scheme="marc:relators">aut</meta>
<meta refines="#a1" property="file-as">Author, First</meta>
<dc:creator id="a2">The Adapter</dc:creator>
<meta refines="#a2" property="role" scheme="marc:relators">adp</meta>
<dc:creator xmlns:opf="http://www.idpf.org/2007/opf" opf:role="edt">An Editor</dc:creator>
<dc:creator>Second Author</dc:creator>
<dc:contributor id="c1">A Drawer</dc:contributor>
<meta refines="#c1" property="role" scheme="marc:relators">illustrator</meta>
<dc:contributor id="c2">The Foundation</dc:contributor>
<meta refines="#c2" property="role" scheme="marc:relators">fnd</meta>
<dc:contributor id="c3">Someone</dc:contributor>
<meta refines="#c3" property="role">helper</meta>
<dc:contributor>A Helper</dc:contributor>
<dc:creator>Odd&#x9b;Name</dc:creator>
"""


def case_beside_package(work):
    """What an EPUB keeps outside its package document's folder: a font and a
    picture at the archive's top, named in the manifest and on a page. Each
    is in a folder of its own in the part, outside/, under another name
    where the book has a folder of that one, since a page of the part may
    name nothing outside it. They had been left out, and a run stopped at a
    page that named one, as it did at a link into the site the book came
    from (/wiki/Supply), which leads nowhere in the EPUB."""
    os.makedirs(work)
    reports = {}

    def unpacked(name, also=""):
        epub = os.path.join(work, name + ".epub")
        build_epub(epub, OPF.replace(
            '<item id="css" href="style.css" media-type="text/css"/>',
            '<item id="css" href="style.css" media-type="text/css"/>\n' + also
            + '<item id="font" href="../fonts/serif.otf" media-type="font/otf"/>\n'
            '<item id="map" href="../art/map.png" media-type="image/png"/>\n'
            '<item id="odd" href="..\\..\\odd.png" media-type="image/png"/>\n'
            '<item id="ln" href="text/links.xhtml" media-type="application/xhtml+xml"/>').replace(
                '<itemref idref="cr"/>', '<itemref idref="cr"/><itemref idref="ln"/>'))
        with zipfile.ZipFile(epub, "a") as z:
            z.writestr("fonts/serif.otf", b"OTTO")
            z.writestr("art/map.png", ONE_PIXEL)
            z.writestr("OEBPS/..\\..\\odd.png", ONE_PIXEL)
            z.writestr("OEBPS/Outside/a.txt", b"")
            z.writestr("OEBPS/text/links.xhtml", XHTML.format(title="Links", body=(
                '<h1>Links</h1><p><img src="../../art/map.png" alt="A map"/></p><p>'
                '<a href="/wiki/Supply">Supply</a>, <a href="/">home</a>, and '
                '<a href="../../../../up.html">up</a>.</p>')))
        out = os.path.join(work, name)
        result = tool("unpack-epub.py", epub, "-o", out, "--part", "book")
        with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
            reports[name] = {(r["Where"], r["Check"]) for r in csv.DictReader(fh)}
        return out, result, read(P(out).source("links.html"))
    out, result, page = unpacked("small")
    other, _result, renamed = unpacked(
        "other", '<item id="own" href="Outside/a.txt" media-type="text/plain"/>\n')
    # The picture under a page's name in the fixture isn't one, and stops a run.
    os.remove(P(out).source("chapter-1.html"))
    checked = tool("convert.py", "-d", out, "--check-only", "--quick", "--include-all-html")
    return [
        ("the run succeeds, the book's pages and its image unpacked",
         lambda: result.returncode == 0
         and os.path.exists(P(out).source("section-1-1.html"))
         and os.path.exists(P(out).source("images", "curve.png"))),
        ("a file outside the package's folder is in the part, in a folder of its own, and nowhere "
         "else, and the report says so",
         lambda: sorted(os.listdir(os.path.join(out, "src"))) == ["book"]
         and [n for n in listing(out) if n.endswith(("serif.otf", "map.png"))]
         == ["src/book/outside/art/map.png", "src/book/outside/fonts/serif.otf"]
         and {("fonts/serif.otf", "outside-package"), ("art/map.png", "outside-package")}
         <= reports["small"] or fail(repr((listing(out), reports["small"])))),
        ("one whose name Windows would read as leading out of the part is written nowhere",
         lambda: ("OEBPS/..\\..\\odd.png", "unsafe-path") in reports["small"]
         and not any("odd.png" in n for n in listing(out))),
        ("a page names each there, and what the EPUB hasn't got too",
         lambda: '<img src="outside/art/map.png" alt="A map"/>' in page
         and '<a href="outside/wiki/Supply">Supply</a>' in page
         and '<a href="outside/up.html">up</a>' in page or fail(page)),
        ("in another folder where the book has one of that name, whatever its case",
         lambda: '<img src="outside-2/art/map.png"' in renamed
         and os.path.exists(P(other).source("outside-2", "art", "map.png"))
         and os.path.exists(P(other).source("Outside", "a.txt")) or fail(renamed)),
        ("and a run reads the page",
         lambda: "outside what the part reads" not in checked.stdout + checked.stderr
         and "UNRESOLVED" not in checked.stdout + checked.stderr
         and "links" in checked.stdout + checked.stderr
         or fail((checked.stdout + checked.stderr)[-900:])),
    ]


def case_references(work):
    """A page's references are led to where the files now are, each read as
    a reading system reads it: one to a file whose name holds an ampersand,
    which the page writes &amp;, and one in a tag whose title holds a ">".
    What only looks like one is left as the publisher wrote it: in the
    words of a page about HTML, in an image's description, in a comment,
    and in a script. A link by the page's own file name to a place in it,
    as InDesign writes a note's, is one on the page."""
    os.makedirs(work)
    epub = os.path.join(work, "small.epub")
    build_epub(epub, OPF.replace(
        '<item id="css" href="style.css" media-type="text/css"/>',
        '<item id="css" href="style.css" media-type="text/css"/>\n'
        '<item id="ln" href="text/links.xhtml" media-type="application/xhtml+xml"/>\n'
        '<item id="qa" href="text/Q&amp;A.xhtml" media-type="application/xhtml+xml"/>\n'
        '<item id="rd" href="images/R&amp;D.png" media-type="image/png"/>').replace(
            '<itemref idref="cr"/>', '<itemref idref="cr"/><itemref idref="ln"/>'
            '<itemref idref="qa"/>'))
    shown = ('<h1>Links</h1><p>Write <code>&lt;img src="../images/curve.png"/&gt;</code>.</p>'
             '<!-- <a href="section-1-1.xhtml">gone</a> -->'
             '<script>var page = "<a href=\'section-1-1.xhtml\'>x</a>";</script>')
    with zipfile.ZipFile(epub, "a") as z:
        z.writestr("OEBPS/text/links.xhtml", XHTML.format(title="Links", body=(
            shown + "<p><img alt='src=\"../images/curve.png\" in a tag' "
            "src='../images/R&amp;D.png'/></p>"
            '<p><a title="1 > 0" href="Q&amp;A.xhtml#a&amp;b">Q and A</a></p>'
            '<p id="own"><a href="links.xhtml#own">Here</a>, <a href="links.xhtml">all</a>, '
            '<a href="../text/links.xhtml#own">again</a></p>')))
        z.writestr("OEBPS/text/Q&A.xhtml", XHTML.format(
            title="Q and A", body='<h1>Q and A</h1><p id="a&amp;b">Here.</p>'))
        z.writestr("OEBPS/images/R&D.png", ONE_PIXEL)
    out = os.path.join(work, "small")
    result = tool("unpack-epub.py", epub, "-o", out, "--part", "book")
    page = read(P(out).source("links.html"))
    checked = tool("convert.py", "-d", out, "--check-only", "--quick")
    return [
        ("a file whose name holds an ampersand is named by its address, and found there",
         lambda: result.returncode == 0 and "src='images/R%26D.png'" in page
         and os.path.exists(P(out).source("images", "R&D.png"))),
        ("so is a page whose name does, past a > in the link's title, and a place in it",
         lambda: '<a title="1 > 0" href="Q-A.html#a&amp;b">' in page
         and os.path.exists(P(out).source("Q-A.html"))),
        ("a place on the page itself, named with the page's own file, is named by its id alone",
         lambda: '<a href="#own">Here</a>, <a href="links.html">all</a>, <a href="#own">again</a>'
         in page or print(page)),
        ("the tags a page shows as its words, a comment's, and a script's are as they were",
         lambda: shown in page),
        ("and so is a reference in an image's description",
         lambda: "alt='src=\"../images/curve.png\" in a tag'" in page),
        ("and a run finds every picture but the one that isn't a picture",
         lambda: re.findall(r"UNRESOLVED: (.*?), and it is", checked.stderr)
         == ["chapter-1.json shows images/file1.html as an image"]
         and checked.stderr.count("UNRESOLVED") == 1),
    ]


def case_followed(work):
    """A path in an EPUB is followed as a reading system follows it: from the
    archive's top where it begins with /, and no higher than that whatever
    its ..s, in the manifest, the navigation, and a page. A page's
    /images/a.png had been a path as many folders up as the folder the
    unpacker ran in was deep, and the run stopped at it."""
    import epubsource
    os.makedirs(work)
    epub = os.path.join(work, "flat.epub")
    build_epub(epub, OPF.replace('href="images/curve.png"', 'href="../../images/curve.png"')
               .replace('href="text/section-1-1.xhtml"', 'href="/text/section-1-1.xhtml"'))
    # The same book with its package document at the archive's top.
    flat = os.path.join(work, "top.epub")
    with zipfile.ZipFile(epub) as old, zipfile.ZipFile(flat, "w") as new:
        for name in old.namelist():
            data = old.read(name)
            if name == "META-INF/container.xml":
                data = data.replace(b"OEBPS/", b"")
            new.writestr(name.removeprefix("OEBPS/"), data)
        new.writestr("text/ways.xhtml", XHTML.format(title="Ways", body="x"))
    package = epubsource.Package(flat)
    page = ('<img src="/images/curve.png"/><img src="../../../images/curve.png"/>'
            '<img src="../images/curve.png"/><a href="/text/section-1-1.xhtml#p">1</a>')
    names = {"text/section-1-1.xhtml": "section-1-1"}
    here = os.getcwd()
    moved = []
    for folder in (here, os.sep):
        os.chdir(folder)
        moved.append(epubsource.rewrite_references(page, "text/ways.xhtml", names, package.root))
    os.chdir(here)
    return [
        ("what the manifest names is where a reading system finds it",
         lambda: {"images/curve.png", "text/section-1-1.xhtml"}
         <= {path for path, _kind, _properties in package.manifest.values()}
         and package.root == "" or fail(repr(package.manifest))),
        ("and what a page names, wherever the unpacker is run",
         lambda: moved == ['<img src="images/curve.png"/>' * 3
                           + '<a href="section-1-1.html#p">1</a>'] * 2 or fail(repr(moved))),
    ]


def case_unnamed_pages(work):
    """Pages the navigation doesn't name are in contents where the spine
    has them: a title page first; the second file of a chapter Calibre cut
    in two, and of the section that ends its group, in the group after the
    first; a page of another name after that group, not in it. And the
    book built of them reads in that order."""
    os.makedirs(work)
    epub = os.path.join(work, "small.epub")
    more = {"title": "Title", "chapter%201b": "Chapter 1, going on",
            "section-1-2": "Section 1.1, going on", "interlude": "Interlude"}
    items = "\n".join(f'<item id="m{n}" href="text/{name}.xhtml" '
                      'media-type="application/xhtml+xml"/>' for n, name in enumerate(more))
    build_epub(epub, OPF.replace("</manifest>", items + "\n</manifest>").replace(
        '<itemref idref="c1"/><itemref idref="s1"/>\n<itemref idref="cr"/>',
        '<itemref idref="m0"/><itemref idref="c1"/><itemref idref="m1"/><itemref idref="s1"/>'
        '<itemref idref="m2"/><itemref idref="m3"/><itemref idref="cr"/>').replace(
            '<item id="bad" href="images/file1.html" media-type="text/html"/>\n', ""))
    with zipfile.ZipFile(epub, "a") as z:
        for name, words in more.items():
            z.writestr(f"OEBPS/text/{name.replace('%20', ' ')}.xhtml",
                       XHTML.format(title=words, body=f"<p>{words}.</p>"))
    out = os.path.join(work, "small")
    result = tool("unpack-epub.py", epub, "-o", out, "--part", "book")
    import yaml
    contents = yaml.safe_load(read(P(out).project_file()))["project"]["contents"]
    with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        report = [r["Where"] for r in csv.DictReader(fh) if r["Check"] == "not-in-navigation"]
    with open(P(out).source("chapter-1.html"), encoding="utf-8") as fh:
        page = fh.read()
    with open(P(out).source("chapter-1.html"), "w", encoding="utf-8") as fh:
        fh.write(page.replace('<img src="images/file1.html" alt="Lost"/>', ""))
    with open(P(out).config_file(), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  epub:\n    format: epub3\n")
    built = tool("convert.py", "-d", out, "--quick")
    text = ""
    for path in glob.glob(os.path.join(P(out).target_dir("epub"), "*.epub")):
        with zipfile.ZipFile(path) as z:
            text = " ".join(re.sub(r"<[^>]*>", " ", z.read(name).decode()) for name in sorted(
                n for n in z.namelist() if re.search(r"/text/ch\d+\.xhtml$", n)))
    words = ["Title.", "See", "Chapter 1, going on.", "Deep,", "Section 1.1, going on.",
             "Interlude.", "Thanks."]
    return [
        ("each is where the spine has it, in the group whose page it goes on with",
         lambda: result.returncode == 0 and contents == [
             {"generate": "toc", "name": "nav"}, {"page": "title"},
             {"title": "Chapter 1", "items": [
                 {"page": "chapter-1", "title": "Chapter 1"}, {"page": "chapter-1b"},
                 {"page": "section-1-1", "title": "Section 1.1"}, {"page": "section-1-2"}]},
             {"page": "interlude"}, {"page": "credits"}] or print(contents)),
        ("and is reported", lambda: sorted(report) == [
            "chapter-1b.html", "credits.html", "interlude.html", "section-1-2.html",
            "title.html"] or print(report)),
        ("the EPUB built of them reads in the spine's order",
         lambda: built.returncode == 0 and all(w in text for w in words)
         and sorted(words, key=text.index) == words
         or print(built.stderr[-600:], sorted(words, key=text.find))),
    ]


def case_places_inside(work):
    """An entry of the navigation that names a place inside a page, past
    its heading, or past more than a line or two: not the page's title,
    which is the page's own, and the page is in contents where it's read.
    One that names a place at the start of a page, after its publisher's
    name, an ornament, or the number of the printed page, is."""
    os.makedirs(work)
    pages = {
        "one.xhtml": ("The Whole", '<h1>The Whole</h1><p>Of it.</p><h2 id="a">First</h2><p>Words.</p>'
                      '<h2 id="b">Second</h2><p>Words.</p>'),
        "two.xhtml": ("Two", '<p>The Press</p><p><img src="t.png" alt=""/></p><span epub:type='
                      '"pagebreak">12</span><h2 id="c">Third</h2><p>Words.</p>'),
        "three.xhtml": ("Three", "<p>" + "Words. " * 30 + '</p><h2 id="d">Fourth</h2><p>Words.</p>')}
    epub = os.path.join(work, "small.epub")
    small_book(epub, pages, [("one.xhtml#a", "First", ()), ("one.xhtml#b", "Second", ()),
                             ("two.xhtml#c", "Third", ()), ("three.xhtml#d", "Fourth", ())],
               ("t.png",))
    out = os.path.join(work, "project")
    tool("unpack-epub.py", epub, "-o", out)
    contents = read(P(out).project_file()).split("  contents:\n")[1]
    with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        report = {(r["Where"], r["Check"]): r["Detail"] for r in csv.DictReader(fh)}
    return [
        ("a page is titled by the entry that names its start alone",
         lambda: contents == '    - page: one\n    - page: two\n      title: "Third"\n'
                             '    - page: three\n' or print(contents)),
        ("the others are said to be inside a page, and the page to be named only there",
         lambda: report[("navigation", "entries-inside-pages")].startswith("3 navigation entries")
         and "only places inside it" in report[("one.html", "not-in-navigation")]
         and "only places inside it" in report[("three.html", "not-in-navigation")]
         or print(report)),
    ]


def case_contents_linked(work):
    """A page's link to the EPUB's own navigation document leads to the
    contents page the run writes in its place, in the EPUB built of the
    book and in a website, whose run had stopped at it; and its link to a
    page the book hasn't is its words in the EPUB, reported, and not a link
    to a file the EPUB hasn't, which epubcheck calls an error. A navigation
    document that's out of the reading order, and nothing links to, isn't a
    page; one that's only linked to is first, or after the cover."""
    os.makedirs(work)
    epub = os.path.join(work, "small.epub")
    build_epub(epub, OPF.replace(
        '<item id="bad" href="images/file1.html" media-type="text/html"/>\n', "").replace(
            '<item id="cr" href="text/credits.xhtml"', '<item id="cr" href="text/links.xhtml"'))
    with zipfile.ZipFile(epub, "a") as z:
        z.writestr("OEBPS/text/links.xhtml", XHTML.format(title="Links", body=(
            '<h1>Links</h1><p>Show the <a href="../nav.xhtml#toc">detailed contents</a>, go '
            'to <a href="section-1-1.xhtml">Section 1.1</a>, or see <a href="gone.html">what '
            "is gone</a>.</p>")))
    out = os.path.join(work, "small")
    tool("unpack-epub.py", epub, "-o", out, "--part", "book")
    page = read(P(out).source("chapter-1.html"))
    with open(P(out).source("chapter-1.html"), "w", encoding="utf-8") as fh:
        fh.write(page.replace('<img src="images/file1.html" alt="Lost"/>', ""))
    with open(P(out).config_file(), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  epub:\n    format: epub3\n")
    built = tool("convert.py", "-d", out, "--quick")
    text, listed = "", ""
    for path in glob.glob(os.path.join(P(out).target_dir("epub"), "*.epub")):
        with zipfile.ZipFile(path) as z:
            texts = [z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml")]
            text = next((t for t in texts if "Show the" in t), "")
            listed = next((t for t in texts if 'id="page-nav"' in t), "")
    with open(P(out).report("output-check.csv"), encoding="utf-8-sig") as fh:
        dropped = [r["Detail"] for r in csv.DictReader(fh) if r["Check"] == "link-to-file-dropped"]

    def contents_of(name, pages, nav="", spine=""):
        """What project.yaml says contents is, of a book whose navigation
        document has this heading and this place in the spine."""
        path = os.path.join(work, name + ".epub")
        small_book(path, pages, [(one, one[:-6].title(), ()) for one in pages], ("c.png",))
        with zipfile.ZipFile(path) as old, zipfile.ZipFile(path + ".new", "w") as new:
            for one in old.namelist():
                data = old.read(one)
                if one == "book.opf":
                    data = data.replace(b"<spine>", b"<spine>" + spine.encode()).replace(
                        b'href="c.png"', b'href="c.png" properties="cover-image"')
                elif one == "nav.xhtml":
                    data = data.replace(b'<nav epub:type="toc">',
                                        b'<nav epub:type="toc">' + nav.encode())
                new.writestr(one, data)
        os.replace(path + ".new", path)
        tool("unpack-epub.py", path, "-o", os.path.join(work, name))
        import yaml
        return yaml.safe_load(read(P(os.path.join(work, name)).project_file()))["project"]["contents"]
    cover = {"cover.xhtml": ("Cover", '<div><img src="c.png" alt="Cover"/></div>')}
    plain = {"one.xhtml": ("One", "<h1>One</h1><p>Words.</p>")}
    linked = {"one.xhtml": ("One", "<h1>One</h1><p><a href='nav.xhtml'>All</a></p>")}
    entry = {"page": "one", "title": "One"}
    apart = '<itemref idref="nav" linear="no"/>'
    site = os.path.join(work, "site")
    after = contents_of("site", {**cover, **linked}, "<h2>What's <em>in</em> it</h2>")
    with open(P(site).config_file(), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    web = tool("convert.py", "-d", site, "--quick")
    return [
        ("the book is built", lambda: built.returncode == 0 or print(built.stderr[-600:])),
        ("a link to the publisher's contents leads to the contents page in its place, and one to "
         "a page that isn't there is its words",
         lambda: re.search(r'<a\s+href="ch001\.xhtml#page-nav">detailed\s+contents</a>', text)
         and "Section 1.1</a>" in listed
         and re.search(r'<span class="file-link" data-file="text/gone.html">what\sis\sgone'
                       r"</span>", text) or print(text, listed)),
        ("which is reported", lambda: dropped == ["text/gone.html"] or print(dropped)),
        ("a link to one of the book's pages leads to its chapter",
         lambda: re.search(r'<a\s+href="ch\d+\.xhtml#page-section-1-1">Section 1\.1</a>', text)
         or print(text)),
        ("one the spine hasn't is after the cover, by the navigation's own heading, and a website's "
         "run gets to its end with the link leading there",
         lambda: after == [{"page": "cover", "title": "Cover"},
                           {"generate": "toc", "name": "nav", "title": "What's in it"}, entry]
         and web.returncode == 0 and '<a href="nav.html">All</a>' in read(
             P(site).target_dir("html"), "one.html")
         or print(after, web.returncode, web.stderr[-600:])),
        ("one out of the reading order is a page only where a page links to it, and the book's "
         "title over it isn't its own",
         lambda: [contents_of("apart", plain, spine=apart),
                  contents_of("apart-linked", linked, "<h1>The  book</h1>", apart),
                  contents_of("nowhere", plain)]
         == [[entry], [{"generate": "toc", "name": "nav"}, entry], [entry]]),
    ]


def case_printed_pages(work):
    """A list of the printed book's pages in the publisher's navigation is
    in the EPUB built of it: of marks in the pages, which were there
    already, and of places the pages don't mark, or a page as a whole,
    which page-list.csv keeps and the run marks, each of two at one place,
    and one whose mark there gives no number; of a page that begins at a
    chapter's heading, its mark in the heading; in an EPUB 2's toc.ncx
    too. The EPUB says so, its pages in src/ are as the publisher's, and
    one the list leads nowhere for is said. A book with no mark and no
    list claims neither."""
    os.makedirs(work)
    epub = os.path.join(work, "small.epub")
    small_book(epub, {
        "a.xhtml": ("A", '<h1>A</h1><p><a epub:type="pagebreak" role="doc-pagebreak" id="p1" '
                    'title="1"></a>Words <a id="p2"></a>and words.</p>'),
        "b.xhtml": ("B", '<h1>B</h1><p>Words.</p><p id="p4">And words.</p><p>More <span epub:type='
                    '"pagebreak" id="p6"/>words there.</p>'),
        "c.xhtml": ("C", '<h1><em><span epub:type="pagebreak" role="doc-pagebreak" id="p8" title="8"/>C'
                    '</em></h1><p>Last words.</p>')},
        [("a.xhtml", "A", ()), ("b.xhtml", "B", ()), ("c.xhtml", "C", ())])
    listed = [("a.xhtml#p1", "1"), ("a.xhtml#p2", "page 2"), ("b.xhtml", "3"), ("b.xhtml#p4", "4"),
              ("b.xhtml#p4", "4a"), ("b.xhtml#p5", "5"), ("b.xhtml#p6", "6"),
              ("book.opf#epubcfi(/6/4)", "7"), ("c.xhtml#p8", "8")]
    nav = '<nav epub:type="page-list"><ol>' + "".join(
        f'<li><a href="{to}">{page}</a></li>' for to, page in listed) + "</ol></nav>"
    older = os.path.join(work, "older.epub")
    ncx = ('<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><navMap><navPoint><navLabel>'
           '<text>A</text></navLabel><content src="a.xhtml"/></navPoint></navMap><pageList>' + "".join(
               f'<pageTarget type="normal"><navLabel><text>{page}</text></navLabel><content src="{to}"/>'
               "</pageTarget>" for to, page in listed[:2]) + "</pageList></ncx>")
    with zipfile.ZipFile(epub) as old, zipfile.ZipFile(epub + ".new", "w") as new, \
            zipfile.ZipFile(older, "w") as two:
        for name in old.namelist():
            data = old.read(name)
            new.writestr(name, data.replace(b"</body>", nav.encode() + b"</body>")
                         if name == "nav.xhtml" else data)
            if name == "book.opf":
                data = re.sub(rb'<item id="nav"[^>]*>', b'<item id="ncx" href="toc.ncx" media-type='
                              b'"application/x-dtbncx+xml"/>', data).replace(
                                  b"<spine>", b'<spine toc="ncx">').replace(b'"3.0"', b'"2.0"')
            two.writestr(*(("toc.ncx", ncx) if name == "nav.xhtml" else (name, data)))
    plain = os.path.join(work, "plain.epub")
    os.replace(epub, plain)
    os.replace(epub + ".new", epub)

    def made(name, path):
        """(the run, where the project is, the pages its EPUB lists, [(the
        page, the words that follow its mark)], what its package says)."""
        built, chapters, out = rebuilt(os.path.join(work, name), path)
        with zipfile.ZipFile(glob.glob(os.path.join(P(out).target_dir("epub"), "*.epub"))[0]) as z:
            nav = z.read("EPUB/nav.xhtml").decode()
            opf = z.read("EPUB/content.opf").decode()
        found = []
        for file, ident, page in re.findall(r'<li><a href="text/([^"#]*)#([^"]*)">([^<]*)</a></li>', nav[
                nav.find('<nav epub:type="page-list"'):] if "page-list" in nav else ""):
            after = chapters[file].split(f'id="{ident}"')[1]
            found.append((page, " ".join(said_in(after[after.index(">") + 1:])[:2])))
        return built, out, found, re.findall(r'accessibilityFeature">(page\w+)<', opf)
    first, second, third = made("3", epub), made("2", older), made("none", plain)
    with open(P(first[1]).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        report = {r["Check"]: r["Detail"] for r in csv.DictReader(fh)}
    return [
        ("each page the publisher lists is in the list again, at its place",
         lambda: first[0].returncode == 0 and first[2] == [
             ("1", "Words and"), ("2", "and words."), ("3", "Words. And"), ("4", "And words."),
             ("4a", "And words."), ("6", "words there."), ("8", "Last words.")]
         or print(first[0].stderr[-900:], first[2:])),
        ("the places the pages don't mark are in page-list.csv, and the pages are as they were",
         lambda: read(P(first[1]).source("page-list.csv")).lstrip("\ufeff").split()
         == ["File,Place,Page", "a.html,p2,2", "b.html,,3", "b.html,p4,4", "b.html,p4,4a",
             "b.html,p5,5", "b.html,p6,6"]
         and '<a id="p2"></a>and' in read(P(first[1]).source("a.html"))
         and report["printed-pages"].startswith("the navigation lists 6 printed page(s)")),
        ("one that leads to no place of the book is said, by the unpacking and by the run",
         lambda: report["printed-pages-elsewhere"].startswith("1 printed page(s)")
         and "WARNING: 1 of the printed pages in page-list.csv" in first[0].stderr),
        ("an EPUB 2's list is read too", lambda: second[2] == [
            ("1", "Words and"), ("2", "and words."), ("8", "Last words.")]
         or print(second[0].stderr[-900:], second[2:])),
        ("and each says it has the marks and the list, which a book with neither doesn't; one with "
         "the marks alone is given the list",
         lambda: first[3] == second[3] == third[3] == ["pageNavigation", "pageBreakMarkers"]
         and third[2] == [("1", "Words and"), ("8", "Last words.")] and not os.path.exists(
             P(third[1]).source("page-list.csv")) or print(first[3], second[3], third[2:])),
        ("epubcheck finds nothing wrong", lambda: not epubchecked(first[1])
         or print(epubchecked(first[1]))),
    ]


def case_cut_chapter(work):
    """A chapter Calibre cut into files, as it cuts one for its length, is
    one page again in every output but the publisher's EPUB given back,
    where each piece is its own: contents says the rest of it continues it
    (continues: true). Its headings are placed under those open where the
    piece before ends, its tables known by the file each is in, and the
    book's links to it lead to where things are now. A piece that begins
    with a heading as high as the chapter's first, one with an h1, and
    one the navigation names a place in aren't the rest of it, and neither
    is a page before the first the navigation names."""
    import yaml
    os.makedirs(work)
    table = "<table><tr><td>Year</td><td>Sales</td></tr><tr><td>2001</td><td>5</td></tr></table>"
    pages = {
        "b_split_000.xhtml": ("The Book", "<p>By someone.</p>"),
        "b_split_001.xhtml": ("The Book", "<p>For someone.</p>"),
        "b_split_002.xhtml": ("The Book", '<h1 id="one">Chapter 1</h1><p>See <a href="b_split_003.'
                              'xhtml#mid">below</a>.</p><h3>First</h3><p>Words.</p><h4>Detail</h4>'
                              f"<p>Words.</p>{table}"),
        "b_split_003.xhtml": ("The Book", '<p id="mid">In the middle.</p><h4>More detail</h4>'
                              f'<p>Words.</p><h3>Second</h3><p id="one">Words.</p>{table}'),
        "b_split_004.xhtml": ("The Book", '<h3>Third</h3><p>The <a href="b_split_002.xhtml#one">end</a>, <a href='
                              '"b_split_003.xhtml#one">second</a>.</p>'),
        "b_split_005.xhtml": ("The Book", "<h2>Chapter 2</h2><p>See <a href='b_split_003.xhtml'>the "
                              "middle</a>.</p>"),
        "b_split_006.xhtml": ("The Book", "<h2>About Us</h2><p>Words.</p>"),
        "b_split_007.xhtml": ("The Book", "<p>Words.</p><h1>Appendix</h1><p>Words.</p>"),
        "b_split_008.xhtml": ("The Book", f'<p>{"Words. " * 30}</p><h3 id="in">Inside</h3><p>Words.</p>'),
        "b_split_009.xhtml": ("The Book", "<h2>Chapter 3</h2><p>Words.</p>"),
        "c_split_010.xhtml": ("The Book", "<p>Of another file.</p>")}
    epub = os.path.join(work, "small.epub")
    small_book(epub, pages, [("b_split_002.xhtml", "Chapter 1", ()),
                             ("b_split_005.xhtml", "Chapter 2", ()),
                             ("b_split_008.xhtml#in", "Inside", ()),
                             ("b_split_009.xhtml", "Chapter 3", ())])
    targets = ("  html:\n    format: html\n  epub:\n    format: epub3\n  copy:\n    format: source\n"
               "  cut:\n    format: html\n    pages:\n      split_level: 2\n")
    out = os.path.join(work, "project")
    os.makedirs(os.path.join(out, "sidecars", "book"))
    with open(os.path.join(out, "sidecars", "book", "table-captions.csv"), "w",
              encoding="utf-8") as fh:
        fh.write("Table,Caption\nb_split_002#table-1,Sales one\nb_split_003#table-1,Sales two\n")
    built, chapters, out = rebuilt(work, epub, targets)
    contents = yaml.safe_load(read(P(out).project_file()))["project"]["contents"]
    with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        report = {(r["Where"][:-5], r["Check"]) for r in csv.DictReader(fh)}

    def page(name, target="html"):
        return read(P(out).target_dir(target), name + ".html")

    def headed(markup):
        return [(tag, said_in(words)[-1]) for tag, words in re.findall(
            r"(?s)<(h[1-6]|figcaption|caption)\b[^>]*>(.*?)</\1>", markup)]
    chapter = [("h1", "1"), ("h2", "First"), ("h3", "Detail"), ("caption", "one"), ("h3", "detail"),
               ("h2", "Second"), ("caption", "two"), ("h2", "Third")]
    copied = {}
    for path in glob.glob(os.path.join(P(out).target_dir("copy"), "*.epub")):
        with zipfile.ZipFile(path) as z:
            copied = {name: z.read(name).decode() for name in z.namelist() if name.endswith(".xhtml")}
    return [
        ("the rest of a chapter Calibre cut is said to continue it, and no other page is",
         lambda: [entry["page"] for entry in contents if entry.get("continues")]
         == ["b_split_003", "b_split_004"] and len(contents) == len(pages)
         and {name for name, check in report if check == "cut-from-the-page-before"}
         == {"b_split_003", "b_split_004"}
         and {name for name, check in report if check == "not-in-navigation"}
         == {"b_split_000", "b_split_001", "b_split_006", "b_split_007", "b_split_008",
             "c_split_010"} or print(contents, report)),
        ("in a website it's one page, each heading under the one it was under, each table with its "
         "own file's caption", lambda: built.returncode == 0
         and headed(page("b_split_002")) == chapter
         and not os.path.exists(P(out).target_dir("html") + "/b_split_003.html")
         or print(built.stdout[-900:], built.stderr[-900:], headed(page("b_split_002")))),
        ("with every link to a piece of it leading to where that is, and an id two pieces share the "
         "first one's", lambda: re.findall(r'href="(#?[^"]*)"', page("b_split_002").split("<h1")[1])[:3]
         == ["#mid", "#one", "#b_split_003--one"]
         and 'id="b_split_003--one"' in page("b_split_002")
         and 'href="b_split_002.html#b_split_003"' in page("b_split_005")
         and 'id="b_split_003"' in page("b_split_002") or print(page("b_split_002"))),
        ("in the EPUB it's one chapter, with no link that leads nowhere",
         lambda: len(chapters) == len(pages) - 2 and not dead_links(chapters)
         and [headed(body) for body in chapters.values()][2] == chapter
         or print(len(chapters), dead_links(chapters))),
        ("cut at its headings, each section is whole, across the files",
         lambda: [words for _tag, words in headed(page("b_split_002--first", "cut"))]
         == ["First", "Detail", "one", "detail"]
         and "In the middle." in page("b_split_002--first", "cut")
         or print(sorted(os.listdir(P(out).target_dir("cut"))))),
        ("and the publisher's EPUB given back has its files as they were, with each table's caption",
         lambda: set(pages) < set(copied) and "<caption>Sales one</caption>" in copied[
             "b_split_002.xhtml"] and copied["b_split_003.xhtml"].replace(
                 "<caption>Sales two</caption>", "") == XHTML.format(
                     title="The Book", body=pages["b_split_003.xhtml"][1])
         or print(copied.get("b_split_003.xhtml"))),
    ]


def case_registered(work):
    """An EPUB's ISBN and DOI, told by how each is written or by the type
    the package gives it, are project.yaml's, the one that's the package's
    own identifier first, and its identifier an XML name as before; the
    EPUB built again holds them as they were. Another ISBN, and one whose
    check digit is wrong, are said, and a number of no type that's no
    ISBN is neither."""
    import yaml
    os.makedirs(work)

    def unpacked(name, given):
        """(project.yaml's project, the report's rows on identifiers) of a
        book whose package gives these."""
        epub = os.path.join(work, name + ".epub")
        small_book(epub, {"one.xhtml": ("One", "<h1>One</h1><p>Words.</p>")},
                   [("one.xhtml", "One", ())])
        with zipfile.ZipFile(epub) as old, zipfile.ZipFile(epub + ".new", "w") as new:
            for one in old.namelist():
                new.writestr(one, old.read(one).replace(
                    b'<dc:identifier id="id">small-book</dc:identifier>', given.encode()))
        os.replace(epub + ".new", epub)
        out = os.path.join(work, name)
        tool("unpack-epub.py", epub, "-o", out)
        with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
            rows = [(r["Check"], r["Detail"]) for r in csv.DictReader(fh)
                    if r["Where"] == "identifiers"]
        return yaml.safe_load(read(P(out).project_file()))["project"], rows
    one, said = unpacked("one", '<dc:identifier id="id">urn:isbn:9781234567897</dc:identifier>'
                         "<dc:identifier>https://doi.org/10.5281/zenodo.1234567</dc:identifier>")
    out = os.path.join(work, "one")
    with open(P(out).config_file(), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  epub:\n    format: epub3\n")
    built, opf = tool("convert.py", "-d", out, "--quick"), ""
    for path in glob.glob(os.path.join(P(out).target_dir("epub"), "*.epub")):
        with zipfile.ZipFile(path) as z:
            opf = next(z.read(n).decode() for n in z.namelist() if n.endswith(".opf"))
    several = unpacked("several", (
        '<dc:identifier xmlns:opf="http://www.idpf.org/2007/opf" opf:scheme="ISBN">0-306-40615-2'
        '</dc:identifier><dc:identifier id="n">9781234567898</dc:identifier><meta refines="#n" '
        'property="identifier-type" scheme="onix:codelist5">15</meta><dc:identifier id="id">'
        "978-1-2345678-9-7</dc:identifier>"))
    neither = unpacked("neither", '<dc:identifier id="id">9781234567898</dc:identifier>')
    return [
        ("the ISBN and the DOI are the project's", lambda: one["isbn"] == {"epub": "9781234567897"}
         and one["doi"] == "10.5281/zenodo.1234567" and one["identifier"] == "isbn-9781234567897"
         and said == [] or print(one, said)),
        ("and the EPUB built again has the ISBN as the publisher's has it, typed",
         lambda: built.returncode == 0 and re.search(
             r'<dc:identifier id="(epub-id-\d)">urn:isbn:9781234567897</dc:identifier>\s*<meta '
             r'refines="#\1" property="identifier-type" scheme="onix:codelist5">15</meta>', opf)
         or print(built.stderr[-600:], opf[:1500])),
        ("the package's own identifier is the ISBN of several, wherever its hyphens are; another is "
         "said, and so is one that isn't what the package says it is",
         lambda: several[0]["isbn"] == {"epub": "9781234567897"}
         and [check for check, _detail in several[1]] == ["more-than-one-isbn", "not-what-it-says"]
         and "9781234567897, 9780306406157" in several[1][0][1]
         and "9781234567898" in several[1][1][1] or print(several)),
        ("13 digits that are no ISBN, of no type, aren't taken for one",
         lambda: "isbn" not in neither[0] and neither[1] == [] or print(neither)),
    ]


def small_book(path, pages, entries, pictures=()):
    """An EPUB of pages, {file: (title, body)} in the order they're read,
    whose navigation has entries, [(file, title, entries under it)], with
    a picture under each name of pictures."""
    def listed(entries):
        return "<ol>" + "".join(
            f'<li><a href="{name}">{title}</a>{listed(under) if under else ""}</li>'
            for name, title, under in entries) + "</ol>"
    opf = ('<?xml version="1.0"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
           'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           '<dc:identifier id="id">small-book</dc:identifier><dc:title>The Book</dc:title>'
           '<dc:language>en</dc:language><meta property="dcterms:modified">2026-01-01T00:00:00Z'
           '</meta></metadata><manifest><item id="nav" href="nav.xhtml" '
           'media-type="application/xhtml+xml" properties="nav"/>' + "".join(
               f'<item id="p{n}" href="{name}" media-type="application/xhtml+xml"/>'
               for n, name in enumerate(pages)) + "".join(
                   f'<item id="i{n}" href="{name}" media-type="image/png"/>'
                   for n, name in enumerate(pictures)) + "</manifest><spine>" + "".join(
                   f'<itemref idref="p{n}"/>' for n in range(len(pages))) + "</spine></package>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:'
                   'opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("book.opf", opf)
        z.writestr("nav.xhtml", XHTML.format(
            title="Contents", body=f'<nav epub:type="toc">{listed(entries)}</nav>'))
        for name, (title, body) in pages.items():
            z.writestr(name, XHTML.format(title=title, body=body))
        for name in pictures:
            z.writestr(name, ONE_PIXEL)


def rebuilt(work, epub, targets="  epub:\n    format: epub3\n"):
    """(the run, {chapter file: its body} of the EPUB it built, where the
    project is), of an EPUB unpacked and converted."""
    out = os.path.join(work, "project")
    tool("unpack-epub.py", epub, "-o", out)
    with open(P(out).config_file(), "w", encoding="utf-8") as fh:
        fh.write("targets:\n" + targets)
    built, chapters = tool("convert.py", "-d", out, "--quick"), {}
    for path in glob.glob(os.path.join(P(out).target_dir("epub"), "*.epub")):
        with zipfile.ZipFile(path) as z:
            for name in sorted(z.namelist()):
                if re.search(r"/text/ch\d+\.xhtml$", name):
                    page = z.read(name).decode()
                    chapters[os.path.basename(name)] = page[page.index("<body"):]
    return built, chapters, out


def dead_links(chapters):
    """Each link between or in chapters whose place isn't there."""
    ids = {(name, ident) for name, body in chapters.items()
           for ident in re.findall(r'\sid="([^"]*)"', body)}
    return [(name, page, ident) for name, body in chapters.items()
            for page, ident in re.findall(r'\shref="([^"#:]*)#([^"]*)"', body)
            if (page or name, ident) not in ids]


def said_in(markup):
    """The words of a page, its tags out of it."""
    return html.unescape(re.sub(r"<[^>]+>", " ", re.sub(
        r"</?(?:a|em|span|sup)\b[^>]*>", "", markup))).split()


def epubchecked(out):
    """What epubcheck says of the EPUB a project built, "" where it's
    clean, or where there's no epubcheck here."""
    jar = os.environ.get("EPUBCHECK_JAR")
    if not (jar and os.path.exists(jar) and shutil.which("java")):
        return ""
    found = subprocess.run(["java", "-jar", jar, *glob.glob(os.path.join(
        P(out).target_dir("epub"), "*.epub"))], capture_output=True, text=True)
    return "" if found.returncode == 0 else found.stdout + found.stderr


def case_typed_elements(work):
    """What Pandoc's reader takes out of a page for its epub:type or its
    role, in the EPUB built of it (lib/epubtypes.py): a book's notes in a
    file of their own, marked in three ways; a note only an ordinary link
    names, one of a list of two, and a reference to a paragraph; a title page
    and a half title page, and a contents list in a chapter. And the notes
    it makes of a page's: each once, without the number its author gave it
    and the author's own way back, a link back that says something kept, and
    what a link names there to be named. No word goes, and no link leads
    nowhere."""
    os.makedirs(work)
    ref = '<a epub:type="noteref" id="{}" href="{}">{}</a>'
    pages = {
        "title.xhtml": ("Title Page", '<section epub:type="titlepage"><h1>Title Page</h1>'
                        "<p>A subtitle, and a dedication.</p></section>"),
        "half.xhtml": ("Half Title", '<div epub:type="halftitlepage"><p>The Book, by half.</p>'
                       "</div>"),
        "one.xhtml": ("One", "<h1>One</h1><p>Alpha" + ref.format("r1", "#n1", "1")
                      + ', beta<sup id="r2"><a epub:type="noteref" href="#n2">2</a></sup>, '
                      'gamma<a id="r3"></a><a epub:type="noteref" href="#n3">3</a>.</p>'
                      '<p>See <a href="#n1">the first</a> and <a href="#r1">where it was</a>.</p>'
                      '<nav epub:type="toc"><ol><li><a href="two.xhtml">The next chapter</a></li>'
                      "</ol></nav>"
                      '<aside epub:type="footnote" id="n1"><p><a href="#r1">1</a>. The first '
                      'note.</p></aside><aside epub:type="footnote" id="n2"><p><sup>[<a '
                      'href="#r2">2</a>]</sup> The second note.</p></aside>'
                      '<aside epub:type="footnote" id="n3"><p>The third, <a href="#r3">said of '
                      'gamma</a>. <a href="#r3">\u21a9</a></p></aside>'),
        "two.xhtml": ("Two", "<h1>Two</h1><p>Delta" + ref.format("q1", "notes.xhtml#e1", "1")
                      + ", epsilon" + ref.format("q2", "notes.xhtml#e2", "2") + ", zeta"
                      + ref.format("q3", "notes.xhtml#e3", "3") + ".</p>"),
        "three.xhtml": ("Three", "<h1>Three</h1><p>Eta" + ref.format("s1", "#m1", "1")
                        + ', theta<a id="s2" href="#m2">2</a>, iota' + ref.format("s3", "#m3", "3")
                        + '.</p><p id="m1"><a href="#s1">1</a> In a paragraph.</p>'
                        '<aside epub:type="footnote" id="m2"><p><a href="#s2">2</a> By an ordinary '
                        'link.</p></aside><section epub:type="footnotes"><ol><li id="m3"><p>One of '
                        'two.</p></li><li id="m4"><p>The other.</p></li></ol></section>'),
        "notes.xhtml": ("Notes", '<h1>Notes</h1><section epub:type="rearnotes"><h2>Chapter Two</h2>'
                        '<ol><li id="e1"><p>The first endnote. <a href="two.xhtml#q1">Back</a></p>'
                        '</li></ol></section><aside epub:type="footnote" id="e2"><p>The second '
                        'endnote. <a href="two.xhtml#q2">Back</a></p></aside><div role="doc-endnotes">'
                        '<ol><li id="e3"><p>The third endnote. <a role="doc-backlink" '
                        'href="two.xhtml#q3">Back</a></p></li></ol></div>')}
    epub = os.path.join(work, "small.epub")
    small_book(epub, pages, [(name, title, ()) for name, (title, _) in pages.items()])
    built, chapters, out = rebuilt(work, epub, "  epub:\n    format: epub3\n  html:\n"
                                               "    format: html\n")
    every = " ".join(chapters.values())
    has = collections.Counter(said_in(every))
    gone = {name: list((collections.Counter(said_in(body)) - has).elements())
            for name, (_, body) in pages.items()}
    one = next((b for b in chapters.values() if "Alpha" in b), "")
    three = next((b for b in chapters.values() if "Eta" in b), "")
    notes = re.findall(r'<aside epub:type="footnote"[^>]*>(.*?)</aside>', one, re.S)
    page = read(P(out).target_file("html", "notes.html"))
    return [
        ("no word of any page is lost", lambda: built.returncode == 0
         and not any(words for name, words in gone.items() if name != "one.xhtml")
         or print(gone, built.stderr[-600:])),
        ("but for the marks and the ways back of the notes that are notes, which it gives them",
         lambda: set(gone["one.xhtml"]) <= {"1.", "[2]", "\u21a9"} or print(gone["one.xhtml"])),
        ("no link leads nowhere", lambda: dead_links(chapters) == [] or print(dead_links(chapters))),
        ("the page's notes are notes, each without its author's number and way back",
         lambda: [" ".join(said_in(n)) for n in notes]
         == ["1. The first note. \u21a9\ufe0e", "2. The second note. \u21a9\ufe0e",
             "3. The third, said of gamma. \u21a9\ufe0e"] or print(notes)),
        ("an ordinary link to one, and to its reference, find both",
         lambda: re.search(r'id="page-one--r1"></span><a href="#fn1"', one)
         and 'id="page-one--n1"' in notes[0] or print(one)),
        ("a reference to what isn't a note is a link to it, no empty note",
         lambda: 'epub:type="footnote" role="doc-footnote"' not in three
         and re.search(r'<a href="[^"]*#page-three--m1"[^>]*>1</a>', three)
         and "The other." in three or print(three)),
        ("a web page has its notes too", lambda: all(
            f"The {n} endnote." in " ".join(page.split()) for n in ("first", "second", "third"))
         or print(page)),
        ("epubcheck passes it", lambda: epubchecked(out) == "" or print(epubchecked(out))),
    ]


def case_titles_once(work):
    """A page whose own title is a heading a level down, or under a <title>
    that is only the book's name, or after an anchor, alone and as the page
    that opens a group: in the EPUB its title is there once, what's under
    it a level up, and a link to the heading's id leads to it. A heading of
    the same words as the contents' title keeps its own, a note and a word in
    italics among them, and "Chapter 6." before them; one that says something
    else has the contents', with its note, and its picture after it. A
    heading that is a picture is its description in the navigation. And one
    whose capitals alone differ from the contents' has the contents'."""
    os.makedirs(work)
    pages = {
        "one.xhtml": ("The Book", '<h1 id="intro">1 Introduction</h1><p>Words.</p><h2>Aim</h2>'
                      "<p>Words.</p>"),
        "made.xhtml": ("The Book", '<h2 id="made">1.1 How it was made</h2><p>See '
                       '<a href="one.xhtml#intro">one</a> and <a href="two.xhtml#two">two</a>.</p>'),
        "two.xhtml": ("The Book", '<section epub:type="chapter" id="c2"><h2 id="two">2\u00a0Results'
                      "</h2><p>Words.</p><h3>A part</h3><p>Words.</p><h4>A smaller</h4><p>Words.</p>"
                      '</section>'),
        "three.xhtml": ("3 The End", '<div id="a"/><h2 class="title">3 The End</h2><p>Words.</p>'
                        '<h2>Beside it</h2><p>Words, and <a href="two.xhtml#c2">two</a>.</p>'),
        "four.xhtml": ("4 Iliad", '<h1>4 <i>Iliad</i><a epub:type="noteref" href="#n">1</a></h1>'
                       '<p>Words.</p><aside epub:type="footnote" id="n"><p>Of Troy.</p></aside>'),
        "five.xhtml": ("The Book", '<h1><a id="v"></a>CHAPTER V. The Last<a epub:type="noteref" '
                       'href="#n">1</a></h1><p>As in <a href="#v">this</a>.</p>'
                       '<aside epub:type="footnote" id="n"><p>Of five.</p></aside>'),
        "six.xhtml": ("The Book", '<div><span epub:type="pagebreak" id="p9">9</span></div>'
                      "<h2>Chapter 6. After All</h2><p>Words.</p><h3>In it</h3><p>Words.</p>"),
        "seven.xhtml": ("The Book", '<h1><img src="t.png" alt="7 &amp; Last"/></h1><p>Words.</p>'),
        "eight.xhtml": ("The Book", '<h1><img src="t.png" alt=""/></h1><p>Words.</p>'),
        "nine.xhtml": ("The Book", "<h1>9 INDEX</h1><p>Words.</p>")}
    entries = [("one.xhtml", "1 Introduction", [("made.xhtml", "1.1 How it was made", ())]),
               ("two.xhtml", "2 Results", ()), ("three.xhtml", "3 The End", ()),
               ("four.xhtml", "4 Iliad", ()), ("five.xhtml", "5 The Last", ()),
               ("six.xhtml", "6. After All", ()), ("seven.xhtml", "7 &amp; Last", ()),
               ("eight.xhtml", "8", ()), ("nine.xhtml", "9 Index", ())]
    epub = os.path.join(work, "small.epub")
    small_book(epub, pages, entries, ("t.png",))
    built, chapters, out = rebuilt(work, epub)
    navigation = ""
    for path in glob.glob(os.path.join(P(out).target_dir("epub"), "*.epub")):
        with zipfile.ZipFile(path) as z:
            navigation = z.read("EPUB/nav.xhtml").decode()
    headings = [(level, " ".join(said_in(re.sub(r"<a .*?</a>", "", words))))
                for body in chapters.values()
                for level, words in re.findall(r"<h([1-6])\b[^>]*>(.*?)</h\1>", body, re.S)]
    every = " ".join(chapters.values())
    return [
        ("each title is there once, what's under it a level below", lambda: headings == [
            ("1", "1 Introduction"), ("2", "Aim"), ("2", "1.1 How it was made"),
            ("1", "2 Results"), ("2", "A part"), ("3", "A smaller"), ("1", "3 The End"),
            ("2", "Beside it"), ("1", "4 Iliad"), ("1", "5 The Last"),
            ("1", "Chapter 6. After All"), ("2", "In it"), ("1", ""), ("1", "8"),
            ("1", "9 Index")]
         or print(headings, built.stderr[-600:])),
        ("a link to a heading's own id, or its section's, or an anchor in it, finds it",
         lambda: dead_links(chapters) == [] and "#page-two" in every or print(dead_links(chapters))),
        ("a heading's own italics and note are kept, and a note where the contents rename it",
         lambda: re.search(r"<h1>4 <em>Iliad</em><a ", every)
         and re.search(r"<h1>5 The Last<a ", every)
         and all(n in every for n in ("Of Troy.", "Of five.")) or print(every)),
        ("a heading's picture stays in it, its description in the navigation, or after the words "
         "that replace it",
         lambda: re.search(r'<h1><img src="[^"]*" alt="7 &amp; Last"', every)
         and re.search(r"<h1>8</h1>\s*<p><img ", every)
         and re.search(r"<a [^>]*>7 &amp; Last</a>", navigation) and "<img" not in navigation
         or print(every, navigation)),
        ("epubcheck passes it", lambda: epubchecked(out) == "" or print(epubchecked(out))),
    ]


def case_older_epubs(work):
    """What an EPUB that isn't quite one holds. Pages in another encoding
    than UTF-8, the one their XML declaration names, or a <meta>, or
    UTF-16: read in it, and said, their letters whole. One whose bytes
    are in no encoding it says, its lost letters counted. A page whose
    accented name the archive holds in UTF-8 without saying so, as the zip
    command writes one: there, and linked to. And a book whose pages a
    store's DRM has encrypted: refused, where one whose font alone is
    obfuscated isn't."""
    os.makedirs(work)
    names = {"western": ("cp1252", '<?xml version="1.0" encoding="iso-8859-1"?>\n'),
             "wide": ("utf-16", '<?xml version="1.0" encoding="UTF-16"?>\n'),
             "meta": ("cp1252", ""), "utf8": ("utf-8", '<?xml version="1.0" encoding="latin1"?>\n'),
             "lost": ("cp1252", '<?xml version="1.0" encoding="punycode"?>\n')}
    words = "Caf\u00e9 \u2014 \u201cna\u00efve\u201d"
    items = "".join(f'<item id="x{n}" href="text/{name}.xhtml" media-type="application/xhtml+xml"/>'
                    for n, name in enumerate([*names, "%C3%A9t%C3%A9"]))
    refs = "".join(f'<itemref idref="x{n}"/>' for n in range(len(names) + 1))
    opf = OPF.replace("</manifest>", items + "</manifest>").replace("</spine>", refs + "</spine>")
    epub = os.path.join(work, "older.epub")
    build_epub(epub, opf)
    with zipfile.ZipFile(epub, "a") as z:
        for name, (codec, declaration) in names.items():
            head = ('<meta http-equiv="Content-Type" content="text/html; charset=windows-1252"/>'
                    if name == "meta" else "")
            z.writestr(f"OEBPS/text/{name}.xhtml", (
                declaration + '<html xmlns="http://www.w3.org/1999/xhtml"><head>' + head
                + f"<title>{name}</title></head><body><h1>{name}</h1><p>{words}</p>"
                '<p><a href="\u00e9t\u00e9.xhtml">Summer</a></p></body></html>').encode(codec))
        z.writestr("OEBPS/text/QQQQQ.xhtml", XHTML.format(title="Summer", body="<h1>Summer</h1>"))
    # The name as the zip command writes it: its bytes UTF-8, and no mark
    # to say so.
    with open(epub, "rb") as fh:
        data = fh.read()
    with open(epub, "wb") as fh:
        fh.write(data.replace(b"QQQQQ", "\u00e9t\u00e9".encode("utf-8")))
    out = os.path.join(work, "older")
    result = tool("unpack-epub.py", epub, "-o", out, "--part", "book")
    pages = {name: read(P(out).source(name + ".html")) for name in names}
    with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        report = {r["Where"]: r["Check"] for r in csv.DictReader(fh)
                  if r["Check"] != "not-in-navigation"}
    summer = [n for n in os.listdir(P(out).sources()) if n.endswith(".html")
              and "<title>Summer</title>" in read(P(out).source(n))]
    sys.path.insert(0, os.path.join(ROOT, "lib"))
    import epubsource
    import outputcheck
    missing = [f.detail for f in outputcheck.check_epub(epub)
               if f.check in ("manifest-item-missing", "file-not-in-manifest")]

    def locked(name, algorithm, path):
        """An EPUB one of whose files its encryption.xml names."""
        book = os.path.join(work, name + ".epub")
        build_epub(book)
        with zipfile.ZipFile(book, "a") as z:
            z.writestr("META-INF/encryption.xml", (
                '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                'xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData>'
                f'<enc:EncryptionMethod Algorithm="{algorithm}"/><enc:CipherData>'
                f'<enc:CipherReference URI="{path}"/></enc:CipherData></enc:EncryptedData>'
                "</encryption>"))
        folder = os.path.join(work, name)
        done = tool("unpack-epub.py", book, "-o", folder, "--part", "book")
        return done.returncode, done.stderr, os.path.exists(folder) and listing(folder) != []
    odd = epubsource.page_text((f'<?xml version="1.0" encoding="x\x1b[31m{"n" * 50}"?><p>\u00e9'
                                "</p>").encode("latin-1"))[1]
    drm = locked("drm", "http://www.w3.org/2001/04/xmlenc#aes128-cbc",
                 "OEBPS/text/chapter%201.xhtml")
    font = locked("font", "http://www.idpf.org/2008/embedding", "OEBPS/serif.otf")
    return [
        ("a page is read in the encoding its declaration names, in UTF-16 where its first "
         "bytes say so, and in the one its <meta> names where it isn't UTF-8, and said to be",
         lambda: result.returncode == 0 and all(words in pages[n] for n in (
             "western", "wide", "meta")) and {n: report.get(n + ".html") for n in names} == {
                 "western": "encoding-changed", "wide": "encoding-changed",
                 "meta": "encoding-changed", "utf8": None, "lost": "encoding-not-known"}
         or print(result.stderr, report)),
        ("a name that's no encoding's is given cut, and its control characters as escapes",
         lambda: odd[0] == "encoding-not-known" and odd[1].startswith(
             "it says it's in x\\x1b[31m" + "n" * 34 + ", which isn't") or print(odd)),
        ("the page made of it says it's in UTF-8",
         lambda: all('encoding="UTF-8"' in pages[n] for n in ("western", "wide", "utf8", "lost"))
         and "charset=UTF-8" in pages["meta"]),
        ("one whose bytes are UTF-8 is read so, whatever its declaration names",
         lambda: words in pages["utf8"]),
        ("a page whose name isn't marked as UTF-8 in the archive is found, and linked to",
         lambda: len(summer) == 1 and f'href="{summer[0]}">Summer' in pages["western"]
         and not missing or print(summer, missing)),
        ("a book whose pages are encrypted is refused, naming DRM, with nothing written",
         lambda: drm[0] == 1 and "DRM" in drm[1] and "Nothing was unpacked" in drm[1]
         and not drm[2] or print(drm)),
        ("one whose font is obfuscated isn't", lambda: font[0] == 0 and font[2] or print(font)),
    ]


def case_settings_names(work):
    """Names a program run in the part's folder may take for its own
    settings: an EPUB whose manifest names a .git/ folder's files, an
    .envrc, and, in a folder of pictures, a HEAD beside objects/ and
    refs/, which Git takes for a repository with no dot name at all; a
    cartridge whose resource names the same; and a Jekyll site that holds
    them. And a file a coding assistant takes for its instructions, at the
    top and below it, in any case. Each unpacker writes none of the dot
    names, not the HEAD, and no instruction file, says so in its report,
    and writes the rest; the Jekyll site's copy in upstream/ holds none of
    them either. The files here hold a word each, are nobody's repository,
    and instruct nobody."""
    os.makedirs(work)
    names = [".git/HEAD", ".git/config", ".git/objects/keep", ".git/refs/keep", ".envrc",
             "figs/HEAD", "figs/config", "figs/objects/keep", "figs/refs/keep", "figs/a.txt",
             "CLAUDE.md", "figs/Agents.md", "notes/GEMINI.md"]
    epub = os.path.join(work, "small.epub")
    build_epub(epub, OPF.replace(
        '<item id="css" href="style.css" media-type="text/css"/>',
        '<item id="css" href="style.css" media-type="text/css"/>\n' + "\n".join(
            f'<item id="x{n}" href="{name}" media-type="text/plain"/>'
            for n, name in enumerate(names))))
    with zipfile.ZipFile(epub, "a") as z:
        for name in names:
            z.writestr("OEBPS/" + name, "dummy\n")
    out = os.path.join(work, "small")
    result = tool("unpack-epub.py", epub, "-o", out, "--part", "book")
    with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        report = sorted(r["Where"] for r in csv.DictReader(fh) if r["Check"] == "settings-name")
    course = os.path.join(work, "course.imscc")
    with zipfile.ZipFile(course, "w") as z:
        z.writestr("imsmanifest.xml", SMALL_CARTRIDGE.replace(
            '<file href="a.html"/>',
            '<file href="a.html"/>' + "".join(f'<file href="{name}"/>' for name in names)))
        z.writestr("a.html", "<html><head><title>Page A</title></head>"
                             "<body><p>A page.</p></body></html>")
        for name in names:
            z.writestr(name, "dummy\n")
    lms = os.path.join(work, "lms")
    cartridge = tool("unpack-cartridge.py", course, "-o", lms, "--part", "book")
    with open(P(lms).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        lms_report = sorted(r["Where"] for r in csv.DictReader(fh)
                            if r["Check"] == "settings-name")
    site = os.path.join(work, "site")
    # The site's CLAUDE.md is a page of it, with front matter.
    for name, text in list(JEKYLL.items()) + [
            (name, "---\ntitle: C\n---\n\ndummy\n" if name == "CLAUDE.md" else "dummy\n")
            for name in names]:
        path = os.path.join(site, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb" if isinstance(text, bytes) else "w") as fh:
            fh.write(text)
    book = os.path.join(work, "book")
    jekyll = tool("unpack-jekyll.py", site, "-o", book, "--part", "book")
    with open(P(book).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        site_report = sorted(r["Where"] for r in csv.DictReader(fh)
                             if r["Check"] == "settings-name")

    def written(project):
        top = P(project).sources()
        return sorted(os.path.relpath(os.path.join(here, name), top).replace(os.sep, "/")
                      for here, _, files in os.walk(top) for name in files
                      if name.startswith(".") or "/." in here.replace(os.sep, "/")
                      or here.endswith("figs"))

    def told(top):
        return sorted(os.path.relpath(os.path.join(here, name), top).replace(os.sep, "/")
                      for here, _, files in os.walk(top) for name in files
                      if name.casefold() in ("claude.md", "agents.md", "gemini.md"))

    copy = os.path.join(book, "upstream", "site")
    copied = sorted(os.path.relpath(os.path.join(here, name), copy).replace(os.sep, "/")
                    for here, _, files in os.walk(copy) for name in files)
    kept = ["figs/a.txt", "figs/config"]
    return [
        ("an EPUB's dot names and the HEAD that would make a folder a repository aren't "
         "written, and the files beside them are",
         lambda: result.returncode == 0
         and written(out) == kept
         and os.path.isfile(P(out).source("figs", "objects", "keep"))
         or fail(repr((result.returncode, written(out), result.stderr[-300:])))),
        ("and the report names each",
         lambda: report == ["OEBPS/.envrc", "OEBPS/.git/HEAD", "OEBPS/.git/config",
                            "OEBPS/.git/objects/keep", "OEBPS/.git/refs/keep",
                            "OEBPS/CLAUDE.md", "OEBPS/figs/Agents.md", "OEBPS/figs/HEAD",
                            "OEBPS/notes/GEMINI.md"] or fail(repr(report))),
        ("no file a coding assistant takes for its instructions is written from an EPUB, a "
         "cartridge, or a Jekyll site, its name compared without case",
         lambda: told(P(out).sources()) == told(P(lms).sources()) == told(P(book).sources())
         == [] or fail(repr((told(P(out).sources()), told(P(lms).sources()),
                             told(P(book).sources()))))),
        ("a cartridge's aren't written either, and its report names each",
         lambda: cartridge.returncode == 0 and written(lms) == kept
         and lms_report == [".envrc", ".git/HEAD", ".git/config", ".git/objects/keep",
                            ".git/refs/keep", "CLAUDE.md", "figs/Agents.md", "figs/HEAD",
                            "notes/GEMINI.md"]
         or fail(repr((cartridge.returncode, written(lms), lms_report,
                       cartridge.stderr[-300:])))),
        ("a Jekyll site's dot files are left where they are, as its dot folders are, and "
         "the HEAD is named in its report",
         lambda: jekyll.returncode == 0 and written(book) == kept
         and site_report == ["CLAUDE.md", "figs/Agents.md", "figs/HEAD", "notes/GEMINI.md"]
         or fail(repr((jekyll.returncode, written(book), site_report,
                       jekyll.stderr[-300:])))),
        ("the site's copy in upstream/ holds no dot name, HEAD, or instruction file either, "
         "and the unpacker says what it left out",
         lambda: [c for c in copied if c.startswith("figs/") or c.startswith(".")
                  or c.casefold() in ("claude.md", "notes/gemini.md")]
         == ["figs/a.txt", "figs/config", "figs/objects/keep", "figs/refs/keep"]
         and ".git/, .envrc (a name beginning with a dot)" in jekyll.stdout
         and "CLAUDE.md, figs/Agents.md, notes/GEMINI.md (a coding assistant takes each "
             "for its instructions)" in jekyll.stdout
         and "figs/HEAD (Git would take its folder for a repository)" in jekyll.stdout
         or fail(repr(copied) + jekyll.stdout[-600:])),
    ]


def case_names_made_here(work):
    """A name an unpacker makes itself is held as a book's own names are:
    a Jekyll site's page whose own name isn't one a coding assistant reads
    and whose page's would be (CLAUDE.markdown, written as CLAUDE.md; a
    name with a character a page's name loses), or whose name begins with
    a dot, is written under another name, said in the report, and a link
    to it follows. And adopt-pages.py, which makes a part of any folder of
    pages: a page of such a name renamed, the references to it following,
    and the folder's dot names, a HEAD that would make a repository, and
    the files a coding assistant reads left out and said. The files here
    hold a word each, are nobody's repository, and instruct nobody."""
    import bags
    os.makedirs(work)
    site = os.path.join(work, "site")
    page = "---\ntitle: {0}\nnav_order: {1}\n---\n\n# {0}\n\ndummy text of the page {0}\n"
    pages = {"_config.yml": "title: The Site Book\nlang: en\n",
             "index.md": page.format("Home", 0) + "\nSee [the hidden page](/.hidden) and "
                                                  "[the local one](/.claude.local).\n",
             "CLAUDE.markdown": page.format("C", 1), "Agents.markdown": page.format("A", 2),
             "GEMINI?.md": page.format("Q", 3), ".hidden.md": page.format("H", 4),
             ".claude.local.md": page.format("L", 5), "sub/AGENT.markdown": page.format("S", 6)}
    for name, text in pages.items():
        path = os.path.join(site, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
    book = os.path.join(work, "book")
    jekyll = tool("unpack-jekyll.py", site, "-o", book, "--part", "book")
    changed = []
    if os.path.isfile(P(book).report("unpack-report.csv")):
        with open(P(book).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
            changed = sorted((r["Where"], r["Detail"].rsplit(": ", 1)[-1])
                             for r in csv.DictReader(fh) if r["Check"] == "name-changed")
    sources = listing(P(book).sources())
    home = read(P(book).source("index.md")) if os.path.isfile(P(book).source("index.md")) else ""
    contents = read(book, "project.yaml") if os.path.isfile(
        os.path.join(book, "project.yaml")) else ""

    def refused(names):
        return [n for n in names if bags.instruction_file(n) or bags.dot_name(n)]

    # A Markdown target's folder as a run before this rule could leave it,
    # and a folder of HTML pages from anywhere.
    md = os.path.join(work, "md")
    os.makedirs(md)
    for name, text in (("one.md", "# One\n\nSee [the other](CLAUDE.md) and [it](CLAUDE.html#c).\n"),
                       ("CLAUDE.md", "# C {#c}\n\ndummy\n"), (".dotted.md", "# D\n\ndummy\n")):
        with open(os.path.join(md, name), "w") as fh:
            fh.write(text)
    adopted = os.path.join(work, "adopted")
    adopt = tool("adopt-pages.py", md, "-o", adopted)
    adopted_files = listing(P(adopted).sources())
    one = read(P(adopted).source("one.md")) if os.path.isfile(P(adopted).source("one.md")) else ""
    # A book whose own page is named CLAUDE-page, and whose contents name
    # it so: no page of another name written under that one.
    named = os.path.join(work, "named")
    os.makedirs(os.path.join(named, "md"))
    with open(os.path.join(named, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: org.example.named\n  title: Named\n"
                 "  contents:\n    - one\n    - CLAUDE-page\n")
    for name in ("one.md", "CLAUDE-page.md"):
        with open(os.path.join(named, "md", name), "w") as fh:
            fh.write("# A page\n\ndummy\n")
    kept_name = os.path.join(work, "kept-name")
    keep = tool("adopt-pages.py", os.path.join(named, "md"), "-o", kept_name)
    kept_contents = read(kept_name, "project.yaml") if os.path.isfile(
        os.path.join(kept_name, "project.yaml")) else ""
    html = os.path.join(work, "html")
    names = ["one.html", ".envrc", ".git/HEAD", ".git/config", "CLAUDE.md", "notes/Agents.md",
             "figs/HEAD", "figs/config", "figs/objects/keep", "figs/refs/keep", "pic.txt"]
    for name in names:
        path = os.path.join(html, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write("<!DOCTYPE html><html lang=\"en\"><head><title>One</title></head><body>"
                     "<h1>One</h1><p>dummy</p></body></html>\n" if name == "one.html"
                     else "dummy\n")
    taken = os.path.join(work, "taken")
    take = tool("adopt-pages.py", html, "-o", taken)
    taken_files = listing(P(taken).sources())
    return [
        ("a Jekyll page whose file would get a name a coding assistant reads, or a dot "
         "name, is written under another, and no file of either kind is written",
         lambda: jekyll.returncode == 0 and refused(sources) == []
         and sources == ["Agents-page.md", "CLAUDE-page.md", "GEMINI-page.md",
                         "claude.local-page.md", "hidden.md", "index.md", "sub-AGENT.md"]
         or fail(repr((jekyll.returncode, sources, jekyll.stderr[-300:])))),
        ("the report says each name changed, and to what",
         lambda: changed == [(".claude.local.md", "claude.local-page.md"),
                             (".hidden.md", "hidden.md"), ("Agents.markdown", "Agents-page.md"),
                             ("CLAUDE.markdown", "CLAUDE-page.md"),
                             ("GEMINI?.md", "GEMINI-page.md")] or fail(repr(changed))),
        ("a link to such a page follows it, and the contents name it as it's written",
         lambda: "(hidden.html)" in home and "(claude.local-page.html)" in home
         and "CLAUDE-page" in contents and "hidden" in contents
         and "- CLAUDE\n" not in contents or fail(home + contents)),
        ("adopt-pages.py writes a page of such a name, or a dot name, under another, and "
         "says so",
         lambda: adopt.returncode == 0
         and adopted_files == ["CLAUDE-page.md", "dotted.md", "one.md"]
         and "CLAUDE.md -> CLAUDE-page.md" in adopt.stdout
         and "coding assistant" in adopt.stderr and "without the dot" in adopt.stderr
         or fail(repr((adopt.returncode, adopted_files, adopt.stdout, adopt.stderr[-400:])))),
        ("and the references to it follow",
         lambda: "(CLAUDE-page.md)" in one and "(CLAUDE-page.html#c)" in one or fail(one)),
        ("a page the book's contents name CLAUDE-page is that page, not one a target "
         "wrote under another name",
         lambda: keep.returncode == 0 and "not on disk" not in keep.stdout + keep.stderr
         and "  - one\n  - CLAUDE-page\n" in kept_contents
         or fail(keep.stdout + keep.stderr + kept_contents)),
        ("it copies no dot name, no HEAD that would make a repository, and no file a "
         "coding assistant reads from the folder, the files beside them copied",
         lambda: take.returncode == 0
         and taken_files == ["figs/config", "figs/objects/keep", "figs/refs/keep", "one.html",
                             "pic.txt"]
         or fail(repr((take.returncode, taken_files, take.stderr[-300:])))),
        ("and says what it left out, a line for each reason",
         lambda: ".envrc, .git/HEAD, .git/config aren't copied" in take.stderr
         and "CLAUDE.md, notes/Agents.md aren't copied" in take.stderr
         and "figs/HEAD isn't copied" in take.stderr or fail(take.stderr)),
    ]


def case_people(work):
    os.makedirs(work)
    epub = os.path.join(work, "people.epub")
    build_epub(epub, OPF.replace(
        "<dc:creator>First Author</dc:creator><dc:creator>Second Author</dc:creator>\n",
        PEOPLE))
    out = os.path.join(work, "people")
    result = subprocess.run(["python3", os.path.join(BIN, "unpack-epub.py"), epub, "-o", out],
                            capture_output=True, text=True)
    import yaml
    import people
    project = yaml.safe_load(read(P(out).project_file()))["project"]
    lone = os.path.join(work, "alone.epub")
    build_epub(lone, OPF.replace(
        "<dc:creator>First Author</dc:creator><dc:creator>Second Author</dc:creator>",
        "<dc:creator>Odd&#x9b;Name</dc:creator>"))
    subprocess.run(["python3", os.path.join(BIN, "unpack-epub.py"), lone, "-o",
                    os.path.join(work, "alone")], capture_output=True, text=True)
    alone = yaml.safe_load(read(P(os.path.join(work, "alone")).project_file()))["project"]
    with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        report = [(r["Check"], r["Detail"]) for r in csv.DictReader(fh)]
    problems = [p for key, kind in (("authors", "person"), ("adapters", "person"),
                                    ("editors", "person"), ("contributors", "contributor"),
                                    ("funding", "funding"))
                for i, entry in enumerate(project.get(key) or [])
                for p in people.check(entry, f"{key} {i}", kind)[1]]
    return [
        ("each creator and contributor is where its role puts it, in the package's order",
         lambda: result.returncode == 0
         and project["authors"] == ["First Author", "Second Author"]
         and project["adapters"] == ["The Adapter"]
         and project["editors"] == ["An Editor"]
         and project["funding"] == ["The Foundation"]),
        ("another role makes a contributor in it, by its code; a contributor with "
         "no role, or one that's no relator, a contributor (ctb)",
         lambda: project["contributors"] == [
             {"name": "A Drawer", "role": "ill"}, {"name": "Someone", "role": "ctb"},
             {"name": "A Helper", "role": "ctb"}]),
        ("a role that's no relator is reported",
         lambda: any(c == "role-not-a-relator" and "Someone" in d and "helper" in d
                     for c, d in report)),
        ("a name with a control character is left out and reported",
         lambda: "Odd" not in read(P(out).project_file())
         and any(c == "name-not-kept" for c, _ in report)),
        ("every entry is one the settings take",
         lambda: problems == []),
        ("a package whose only creator's name can't be kept names no authors",
         lambda: "authors" not in alone),
    ]


def case_convert(work):
    """What convert.py makes of it, with the pages cut at their headings."""
    if shutil.which("pandoc") is None:
        print("  skip  pandoc not found")
        return []
    version = subprocess.run(["pandoc", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < (3, 9):
        print(f"  skip  Pandoc {version} is too old; convert.py needs 3.9 or later")
        return []
    os.makedirs(work)
    epub = os.path.join(work, "small.epub")
    build_epub(epub)
    out = os.path.join(work, "small")
    subprocess.run(["python3", os.path.join(BIN, "unpack-epub.py"), epub,
                    "-o", out, "--part", "book"], capture_output=True, text=True)
    with open(P(out).config_file(), "w") as fh:
        fh.write("targets:\n  html:\n    format: html\n  epub:\n"
                 "    format: epub3\n")
    # As unpacked, a page shows an error page as an image: the gate's.
    stopped = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                              "--quiet"], cwd=out, capture_output=True,
                             text=True, stdin=subprocess.DEVNULL)
    gate = read(P(out).report("media-unresolved.csv")) if os.path.exists(
        P(out).report("media-unresolved.csv")) else ""
    chapter = P(out).source("chapter-1.html")
    with open(chapter, encoding="utf-8") as fh:
        text = fh.read()
    with open(chapter, "w", encoding="utf-8") as fh:
        fh.write(text.replace('<img src="images/file1.html" alt="Lost"/>', ""))
    result = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                             "--quiet"], cwd=out, capture_output=True,
                            text=True, stdin=subprocess.DEVNULL)
    page = read(P(out).target_file("html", "chapter-1.html")) if os.path.exists(
        P(out).target_file("html", "chapter-1.html")) else ""
    # The report exists only when something was found.
    checks = []
    if os.path.exists(P(out).report("output-check.csv")):
        with open(P(out).report("output-check.csv"),
                  encoding="utf-8-sig") as fh:
            checks = [r["Check"] for r in csv.DictReader(fh)]
    return [
        ("an image that is an HTML page stops the run at the media gate, "
         "named for what it is",
         lambda: stopped.returncode != 0 and "images/file1.html" in gate
         and "an HTML page where an image should be" in gate),
        ("its report starts with a byte-order mark, for Excel",
         lambda: gate.startswith("\ufeffFile,")),
        ("the unpacked book converts, pages and an EPUB",
         lambda: result.returncode == 0 and page
         and os.path.exists(P(out).target_file(
             "epub", "example.org-books-a-small-book.epub"))),
        ("the page's title is its own, and its heading is not doubled",
         lambda: "<title>Chapter 1</title>" in page
         and page.count("<h1") == 1),
        ("a link between two files of the EPUB is a link between two pages, "
         "and lands",
         lambda: 'href="section-1-1.html#deep"' in page
         and "link-to-missing-file" not in checks
         and "link-to-missing-fragment" not in checks),
        ("a link to a paragraph's id lands: the id is on an anchor the "
         "reader keeps",
         lambda: '<span id="deep"></span>' in read(P(out).target_file(
             "html", "section-1-1.html"))),
        ("the image went with the page",
         lambda: os.path.exists(P(out).target_file("html", os.path.join(
             "images", "curve.png")))),
    ]


def case_split_source(work):
    """A declared page that the split cut stands for its pieces."""
    from bookcontents import expand_split_sources
    stems = ["book", "book--one", "book--two", "toc"]
    parts = {"book": ("book", 1, [], ""), "book--one": ("book", 2, [], ""),
             "book--two": ("book", 3, [], "")}
    declared = [{"page": "book", "title": "The Book", "convert": True}, "toc"]
    tree = expand_split_sources(declared, stems, {"book": "The Book"}, parts)
    arranged = [{"title": "Mine", "items": ["book--two", "book--one"]}]
    return [
        ("the entry becomes a group of the source's pieces, in reading "
         "order, its opening page first",
         lambda: tree[0]["items"] == ["book", "book--one", "book--two"]
         and tree[0]["title"] == "The Book" and tree[1] == "toc"),
        ("contents that already names the pieces is left as declared",
         lambda: expand_split_sources(arranged, stems, {}, parts)
         is arranged),
        ("and so is a book with nothing split",
         lambda: expand_split_sources(declared, ["book", "toc"], {}, {})
         is declared),
    ]


JEKYLL = {
    "_config.yml": "title: The Site Book\nlang: en-GB\n",
    "index.md": "---\ntitle: Home\nnav_order: 0\n---\n\n# Home\n\nWelcome.\n",
    "sec/index.md": "---\ntitle: Section\nnav_order: 1\nhas_children: true\n---",
    "sec/page.md": """---
title: A Page
parent: Section
nav_order: 1
---

# A Page

Space is $$3.4 \\times 10^{38}$$ addresses.
{: .blue}

{: .note}
> A quote kramdown styles.
>
> Its second paragraph.

$$
E = mc^2
$$

Write `<img src="/logo.png">` or `$$x$$` in code.

```
<img src="/logo.png">
{: .kept}
$$kept$$
```

1. A step:

    <img width="800px" src="/assets/a.png">

See [the home page](/index.html).

An indented code block:

    $$code$$ and src="/y" and {: .z}
""",
    "404.html": "---\nlayout: default\n---\nNot found\n",
    "assets/a.png": ONE_PIXEL,
    "README.md": "# Repository readme\n",
}


def case_jekyll(work):
    """A Jekyll site's Markdown, flattened into a book's sources."""
    src = os.path.join(work, "site")
    for name, text in JEKYLL.items():
        path = os.path.join(src, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb" if isinstance(text, bytes) else "w") as fh:
            fh.write(text)
    out = os.path.join(work, "book")
    result = subprocess.run(["python3", os.path.join(BIN, "unpack-jekyll.py"),
                             src, "-o", out, "--part", "book"], capture_output=True, text=True)
    import yaml
    project = yaml.safe_load(read(P(out).project_file()))["project"]
    page = read(P(out).source("sec-page.md"))
    report = read(P(out).report("unpack-report.csv"))
    return [
        ("a page per .md with front matter, named from its path; a readme "
         "isn't one",
         lambda: result.returncode == 0 and sorted(
             n for n in os.listdir(P(out).sources()) if n.endswith(".md"))
         == ["index.md", "sec-index.md", "sec-page.md"]),
        ("a section whose page is only front matter is a group, ordered "
         "by nav_order",
         lambda: project["contents"][0]["page"] == "index"
         and project["contents"][1]["title"] == "Section"
         and [i["page"] for i in project["contents"][1]["items"]]
         == ["sec-index", "sec-page"]),
        ("the site's title and language are the book's",
         lambda: project["title"] == "The Site Book"
         and project["language"] == "en-GB"),
        ("inline $$..$$ is $..$, display math stays display",
         lambda: "$3.4 \\times 10^{38}$ addresses" in page
         and re.search(r"(?:^|\n\n)\$\$\s*E = mc\^2\s*\$\$(?:\n\n|$)", page)),
        ("an attribute list goes",
         lambda: "{: .blue}" not in page),
        ("code is left exactly as written",
         lambda: "`<img src=\"/logo.png\">`" in page and "`$$x$$`" in page
         and '    <img src="/logo.png">' in page and "    {: .kept}" in page
         and "    $$kept$$" in page),
        ("an indented code block is left exactly as written",
         lambda: '    $$code$$ and src="/y" and {: .z}' in page),
        ("root-relative paths are relative, a page's to its flat name",
         lambda: 'src="assets/a.png"' in page
         and "](index.html)" in page),
        ("the site's own 404.html isn't copied; the assets are",
         lambda: not os.path.exists(P(out).source("404.html"))
         and os.path.exists(P(out).source("assets", "a.png"))),
        ("the report counts what was changed",
         lambda: "2 root-relative path(s)" in report
         and "1 kramdown inline formula(s)" in report
         and "2 kramdown attribute list(s)" in report),
        ("an attribute list above a blockquote leaves the quote a quote",
         lambda: "> A quote kramdown styles." in page
         and "> Its second paragraph." in page and "\\>" not in page),
    ]



def case_jekyll_front_matter(work):
    """Front matter a Jekyll site's page has that PyYAML can't read as a
    mapping, or with a date no calendar has: the page left out and said
    to be, and the dated one a page, where each had stopped the run with
    a traceback."""
    src = os.path.join(work, "site")
    for name, text in {"_config.yml": "title: Dated\ndate: 2026-02-30\n",
                       "index.md": "---\ntitle: Home\ndate: 2026-13-01\n---\nHome.\n",
                       "broken.md": "---\ntitle: [unclosed\n---\nText.\n",
                       "listed.md": "---\n- a list\n---\nText.\n"}.items():
        os.makedirs(src, exist_ok=True)
        with open(os.path.join(src, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    out = os.path.join(work, "book")
    result = subprocess.run(["python3", os.path.join(BIN, "unpack-jekyll.py"),
                             src, "-o", out, "--part", "book"], capture_output=True, text=True)
    report = read(P(out).report("unpack-report.csv")) if result.returncode == 0 else ""
    return [
        ("the run succeeds", lambda: result.returncode == 0 or fail(result.stderr[-800:])),
        ("the page dated 2026-13-01 a page, and the others left out",
         lambda: sorted(n for n in os.listdir(P(out).sources()) if n.endswith(".md"))
         == ["index.md"] or fail(repr(os.listdir(P(out).sources())))),
        ("each page left out said to be, its front matter not a mapping",
         lambda: report.count("front-matter-unread") == 2 or fail(report)),
    ]

def case_jekyll_one_name(work):
    """Pages of a Jekyll site whose paths come to one name, a page in a
    folder and one named as its path is, or two whose names differ in
    case: each written, the first as the folders are read keeping the
    name and the others numbered past the names other pages have, each
    said in the report, and the contents and the links following. The
    last written was the only one, with no word of the others."""
    src = os.path.join(work, "site")
    for name, text in {"_config.yml": "title: Alike\n",
                       "index.md": "---\ntitle: Home\nnav_order: 1\n---\n[In a folder](/sec/page), "
                       "[by a hyphen](/sec-page), [a capital](/sec/Page.html).\n",
                       "sec-page.md": "---\ntitle: By a hyphen\nnav_order: 2\n---\nHYPHENWORDS\n",
                       "sec-page-2.md": "---\ntitle: Two\nnav_order: 3\n---\nTWOWORDS\n",
                       "sec/Page.markdown": "---\ntitle: A capital\nnav_order: 4\n---\n"
                       "CAPITALWORDS\n",
                       "sec/page.md": "---\ntitle: In a folder\nnav_order: 5\n---\n"
                       "FOLDERWORDS\n"}.items():
        os.makedirs(os.path.dirname(os.path.join(src, name)), exist_ok=True)
        with open(os.path.join(src, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    out = os.path.join(work, "book")
    result = subprocess.run(["python3", os.path.join(BIN, "unpack-jekyll.py"),
                             src, "-o", out, "--part", "book"], capture_output=True, text=True)
    import yaml
    done = result.returncode == 0
    pages = {name: read(P(out).source(name)) for name in sorted(os.listdir(P(out).sources()))
             if name.endswith(".md")} if done else {}
    report = read(P(out).report("unpack-report.csv")) if done else ""
    contents = yaml.safe_load(read(P(out).project_file()))["project"]["contents"] if done else []
    words = {name: re.findall(r"\b[A-Z]+WORDS\b", text) for name, text in pages.items()}
    return [
        ("each page is written, its words in a file of its own",
         lambda: words == {"index.md": [], "sec-page.md": ["HYPHENWORDS"],
                           "sec-page-2.md": ["TWOWORDS"], "sec-Page-3.md": ["CAPITALWORDS"],
                           "sec-page-4.md": ["FOLDERWORDS"]}
         or fail(repr(words) + result.stderr[-500:])),
        ("the report names each page written under another name, and the page that has it",
         lambda: "sec/page.md,name-changed,\"written under another name, since sec-page.md "
         "comes to the same one: sec-page-4.md\"" in report
         and "sec/Page.markdown,name-changed," in report and report.count("name-changed") == 2
         or fail(report)),
        ("the contents and the links are to each page's own file",
         lambda: [(entry["page"], entry["title"]) for entry in contents]
         == [("index", "Home"), ("sec-page", "By a hyphen"), ("sec-page-2", "Two"),
             ("sec-Page-3", "A capital"), ("sec-page-4", "In a folder")]
         and "[In a folder](sec-page-4.html)" in pages["index.md"]
         and "[by a hyphen](sec-page.html)" in pages["index.md"]
         and "[a capital](sec-Page-3.html)" in pages["index.md"]
         or fail(repr(contents) + pages.get("index.md", ""))),
    ]


def case_jekyll_relative(work):
    """A Jekyll site's links from a page's own folder: to a page beside it
    or above it, by its address or its source's name, to a picture beside
    it, and by Jekyll's own tags, each made to lead from the flat
    directory, where a page in a folder is at the top; a link from a page
    whose address isn't its file's; what's in code, an address elsewhere,
    and a path that's nothing of the site's as they were. Such links were
    left as they stood, so a run named each as a file that isn't there."""
    links = ("[beside](page.html) [above](../index.html#top) [source](page.md?a=b) "
             "[tag]({% link sec/page.md %}#x) [filter]({{ '/sec/page.html' | relative_url }}) "
             "[site]({{ site.baseurl }}/index.html) [both]({{site.url}}{{ site.baseurl }}"
             "{%- link index.md -%}) [spaced](my%20notes.html) [folder](../) "
             "[file](../assets/data.csv) [addressed](../moved/deep/)\n\n"
             "![A dot.](dot.png) <img src=\"../assets/a.png\" alt=\"\"> "
             "<a href='page.html'>raw</a>\n\n"
             "[mail](mailto:a@example.com) [web](https://example.com/page.html) "
             "[server](//example.com/page.html) [here](#top) [gone](gone.html) "
             "[out](../../outside.html)\n\n"
             "`[code](page.html)`\n\n    {% link sec/page.md %} [code](page.html)\n\n"
             "{% raw %}`{{ site.baseurl }}/kept`{% endraw %}\n")
    page = "---\ntitle: %s\n%s---\n%s\n"
    files = {"_config.yml": "title: Relative\n",
             "index.md": page % ("Home", "", "[down](sec/page.html) [dot](./sec/)"),
             "sec/index.md": page % ("Section", "", links),
             "sec/page.md": page % ("Page", "", "Words."),
             "sec/my notes.md": page % ("Notes", "", "Words."),
             "sec/placed.md": page % ("Placed", "permalink: /moved/deep/\n",
                                      "[up](../../sec/page.html) [by file](page.md) "
                                      "[by both](../../index.html)"),
             "sec/dot.png": "dummy", "assets/a.png": "dummy", "assets/data.csv": "a,b\n"}

    def unpacked(name, config):
        src, out = os.path.join(work, name), os.path.join(work, name + "-book")
        for at, text in dict(files, **{"_config.yml": config}).items():
            path = os.path.join(src, *at.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        result = subprocess.run(["python3", os.path.join(BIN, "unpack-jekyll.py"), src, "-o",
                                 out, "--part", "book"], capture_output=True, text=True)
        if result.returncode:
            return {"error": result.stderr[-600:]}, ""
        return ({name: read(P(out).source(name)) for name in os.listdir(P(out).sources())
                 if name.endswith(".md")}, read(P(out).report("unpack-report.csv")))
    pages, report = unpacked("site", files["_config.yml"])
    # Each page at an address that's a folder of its own, where the same
    # links are a level further up, or by the source's name.
    pretty, _ = unpacked("pretty", "title: Pretty\npermalink: pretty\n")
    section = pages.get("sec-index.md", "")

    def target(words, text=None):
        return (re.search(r"\[" + words + r"\]\(([^)]*)\)", section if text is None else text)
                or [None, None])[1]
    return [
        ("a link to a page beside it, above it, by its source's name, by Jekyll's link tag, URL "
         "filter, or site address, and to the folder above leads to the page's flat name, its "
         "query and fragment kept",
         lambda: [target(words) for words in ("beside", "above", "source", "tag", "filter",
                                              "site", "both", "spaced", "folder")]
         == ["sec-page.html", "index.html#top", "sec-page.html?a=b", "sec-page.html#x",
             "sec-page.html", "index.html", "index.html", "sec-my-notes.html", "index.html"]
         or fail(repr(pages))),
        ("a file's and a picture's lead to where it's copied, in raw HTML too, and a page's by "
         "the address it gives itself",
         lambda: target("file") == "assets/data.csv" and "](sec/dot.png)" in section
         and '<img src="assets/a.png"' in section and "<a href='sec-page.html'>" in section
         and target("addressed") == "sec-placed.html" or fail(section)),
        ("an address elsewhere, a fragment, and a path that's nothing of the site's are as they "
         "were",
         lambda: "mailto:a@example.com" in section and "https://example.com/page.html" in section
         and target("server") == "//example.com/page.html" and target("here") == "#top"
         and target("gone") == "gone.html" and target("out") == "../../outside.html"
         or fail(section)),
        ("what's in code is as written",
         lambda: "`[code](page.html)`" in section
         and "    {% link sec/page.md %} [code](page.html)" in section
         and "{{ site.baseurl }}/kept" in section or fail(section)),
        ("a page at the top links into a folder, and one at another address from there or from "
         "its file's folder",
         lambda: [target(words, pages["index.md"]) for words in ("down", "dot")]
         == ["sec-page.html", "sec-index.html"]
         and [target(words, pages["sec-placed.md"]) for words in ("up", "by file", "by both")]
         == ["sec-page.html", "sec-page.html", "index.html"] or fail(repr(pages))),
        ("where each page is at a folder of its own, a link is read from there and then from "
         "its file's folder",
         lambda: target("beside", pretty["sec-index.md"]) == "sec-page.html"
         and target("above", pretty["sec-index.md"]) == "index.html#top"
         and target("by file", pretty["sec-placed.md"]) == "sec-page.html"
         or fail(repr(pretty))),
        ("the report counts them",
         lambda: "path(s) from a page's own folder" in report
         and "4 path(s) in Jekyll's Liquid" in report or fail(report)),
    ]


def case_jekyll_links(work):
    """A link in a Jekyll site's folder, to a file or a folder elsewhere
    or to a page of the site's own, is never read: a site cloned with git
    keeps its links, and one could name any file of the machine's."""
    outside = os.path.join(work, "elsewhere")
    os.makedirs(os.path.join(outside, "folder"))
    for name in ("secret.md", os.path.join("folder", "inner.md")):
        with open(os.path.join(outside, name), "w", encoding="utf-8") as fh:
            fh.write("---\ntitle: Not the site's\nnav_order: 5\n---\n\nNOT-THE-SITES\n")
    with open(os.path.join(outside, "notes.txt"), "w", encoding="utf-8") as fh:
        fh.write("NOT-THE-SITES\n")
    with open(os.path.join(outside, "config.yml"), "w", encoding="utf-8") as fh:
        fh.write("title: NOT-THE-SITES\n")
    src = os.path.join(work, "site")
    for name, text in {"_config.yml": "title: Linked\n",
                       "index.md": "---\ntitle: Home\nnav_order: 0\n---\nHome.\n",
                       "assets/kept.txt": "kept\n"}.items():
        os.makedirs(os.path.dirname(os.path.join(src, name)), exist_ok=True)
        with open(os.path.join(src, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    os.symlink(os.path.join(outside, "secret.md"), os.path.join(src, "secret.md"))
    os.symlink(os.path.join(outside, "notes.txt"), os.path.join(src, "assets", "notes.txt"))
    os.symlink(os.path.join(outside, "folder"), os.path.join(src, "linked"))
    os.symlink("index.md", os.path.join(src, "again.md"))
    out = os.path.join(work, "book")
    result = subprocess.run(["python3", os.path.join(BIN, "unpack-jekyll.py"),
                             src, "-o", out, "--part", "book"], capture_output=True, text=True)
    report = read(P(out).report("unpack-report.csv")) if result.returncode == 0 else ""

    def held(folder):
        found = []
        for here, _dirs, names in os.walk(folder):
            for name in names:
                path = os.path.join(here, name)
                if os.path.islink(path):
                    found.append(path + " (a link)")
                    continue
                with open(path, "rb") as fh:
                    if b"NOT-THE-SITES" in fh.read():
                        found.append(path)
        return found

    # The site's own settings file a link: nothing is unpacked.
    other = os.path.join(work, "site-2")
    os.makedirs(other)
    with open(os.path.join(other, "index.md"), "w", encoding="utf-8") as fh:
        fh.write("---\ntitle: Home\n---\nHome.\n")
    os.symlink(os.path.join(outside, "config.yml"), os.path.join(other, "_config.yml"))
    out_2 = os.path.join(work, "book-2")
    stopped = subprocess.run(["python3", os.path.join(BIN, "unpack-jekyll.py"),
                              other, "-o", out_2, "--part", "book"],
                             capture_output=True, text=True)
    return [
        ("the run succeeds", lambda: result.returncode == 0 or fail(result.stderr[-800:])),
        ("nothing a link leads to is among the project's files, and no link is",
         lambda: held(out) == [] or fail(repr(held(out)))),
        ("the site's own page and file are unpacked",
         lambda: (sorted(n for n in os.listdir(P(out).sources()) if n.endswith(".md"))
                  == ["index.md"]
                  and read(P(out).source("assets/kept.txt")) == "kept\n")
         or fail(repr(os.listdir(P(out).sources())))),
        ("each link is named in the report, a folder's and one to the site's own page too",
         lambda: all(f"{name},link," in report for name in
                     ("secret.md", "assets/notes.txt", "linked", "again.md"))
         and report.count(",link,") == 4 or fail(report)),
        ("a _config.yml that is a link stops the run, with nothing written",
         lambda: (stopped.returncode != 0 and "is a link" in stopped.stderr
                  and "Traceback" not in stopped.stderr and not os.path.exists(out_2))
         or fail(f"{stopped.returncode} {stopped.stderr[-400:]}")),
    ]

SMALL_CARTRIDGE = """<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="m" xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1">
<metadata><schema>IMS Common Cartridge</schema><schemaversion>1.1.0</schemaversion>
<lom xmlns="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest"><general><title>
<string language="en-US">A Course</string></title></general></lom></metadata>
<organizations><organization identifier="o" structure="rooted-hierarchy"><item identifier="root">
<item identifier="i1" identifierref="ra"><title>Page A</title></item>
</item></organization></organizations>
<resources>
<resource identifier="ra" type="webcontent" href="a.html"><file href="a.html"/></resource>
</resources></manifest>"""


def fail(message):
    raise AssertionError(message)


def tool(name, *arguments):
    # The suites run convert.py outside the sandbox, whose own cases are
    # convert's case_sandbox and case_sandbox_shown, and the unit suite's check_sandbox.
    extra = ["--no-sandbox"] if name == "convert.py" else []
    # An unpacker is in its own sandbox, and what it says of that first is
    # taken out of what's read here (sandboxsaid).
    return sandboxsaid.without(subprocess.run(
        ["python3", os.path.join(BIN, name), *extra, *arguments],
        capture_output=True, text=True, stdin=subprocess.DEVNULL))


def listing(folder):
    found = []
    for directory, _dirs, files in os.walk(folder):
        found += [os.path.relpath(os.path.join(directory, n), folder).replace(os.sep, "/")
                  for n in files]
    return sorted(found)


def rezipped(path, source, changes=(), marked=(), damaged=()):
    """The zip source written again at path: each member changes names
    given its new bytes, or left out for None; each of marked given a name
    marked as UTF-8 that isn't, in its own header and, where the pair's
    second is True, in the zip's directory; and a byte of the content of
    each of damaged changed, so its checksum is wrong."""
    changes = dict(changes)
    with zipfile.ZipFile(source) as old:
        members = [(info.filename, old.read(info)) for info in old.infolist()]
    with zipfile.ZipFile(path, "w") as new:
        for name, data in members:
            data = changes.get(name, data)
            if data is not None:
                new.writestr(name, data)
    with open(path, "rb") as fh:
        data = bytearray(fh.read())
    for name in damaged:
        sized = len(name.encode()).to_bytes(2, "little") + b"\0\0" + name.encode()
        data[data.index(sized) + len(sized)] ^= 1
    for name, listed in marked:
        for sign, field, flag in ((b"PK\x03\x04", 30, 7), (b"PK\x01\x02", 46, 9)):
            at = data.find(sign)
            while at >= 0 and (listed or field == 30):
                if data[at + field:at + field + len(name)] == name.encode():
                    data[at + field] = 0xff
                    data[at + flag] |= 8
                at = data.find(sign, at + 4)
    with open(path, "wb") as fh:
        fh.write(data)


def report_of(out):
    with open(P(out).report("unpack-report.csv"), encoding="utf-8-sig") as fh:
        return {(r["Where"], r["Check"]) for r in csv.DictReader(fh)}


def case_unread(work):
    """An EPUB, a cartridge, and a Jekyll site that can't be read whole.
    What says what the package holds (the zip's directory, an EPUB's
    container and package document, a cartridge's manifest, a site's
    _config.yml) stops the unpacker with a line saying what can't be read
    and why, and nothing written; a page or a file that isn't there, or is
    damaged, encrypted, or named by bytes that aren't UTF-8, is left out,
    named in the report, and, for a page, warned of, and the rest is
    unpacked. Each ended in a traceback, some with part of the book
    written (measured, 2026-12-23). The files here hold dummy words, and
    what's wrong with each is a byte or a name."""
    os.makedirs(work)
    whole, stops = os.path.join(work, "whole.epub"), {}
    build_epub(whole)
    given = os.path.join(work, "given.epub")
    container, package = "META-INF/container.xml", "OEBPS/book.opf"
    refused = {
        "no zip": (None, "it isn't a zip."),
        "a name": (dict(marked=[("OEBPS/style.css", True)]),
                   "the name of a file in it is marked as UTF-8 and isn't."),
        "no container": (dict(changes={container: None}), container + " isn't in it."),
        "a container of no XML": (dict(changes={container: b"dummy"}),
                                  container + " isn't XML that can be read ("),
        "a container that names nothing": (dict(changes={container: b"<dummy/>"}),
                                           container + " names no package document."),
        "a container that leads nowhere": (dict(changes={package: None}),
                                           package + " isn't in it."),
        "a package in no known encoding": (
            dict(changes={package: b"<?xml version='1.0' encoding='dummy-9'?><package/>"}),
            package + " isn't XML that can be read ("),
        "a package with no spine": (
            dict(changes={package: re.sub("<spine>.*</spine>", "", OPF, flags=re.S)}),
            package + ", its package document, has no spine."),
        "a damaged package": (dict(damaged=[package]), package + " is damaged ("),
    }
    for name, (how, words) in refused.items():
        if how is None:
            with open(given, "w") as fh:
                fh.write("dummy words\n")
        else:
            rezipped(given, whole, **how)
        out = os.path.join(work, "refused")
        done = tool("unpack-epub.py", given, "-o", out)
        stops[name] = (done.returncode, done.stderr, os.path.exists(out),
                       done.stderr.startswith(f"{given} can't be read as an EPUB: {words}"[:-1])
                       and done.stderr.endswith("Nothing was unpacked.\n")
                       and done.stderr.count("\n") == 1)

    # Pages: one the archive lacks and one whose name isn't UTF-8 in its
    # own header, a picture that's damaged, and a page's long name.
    section, credits_ = "OEBPS/text/section-1-1.xhtml", "OEBPS/text/credits.xhtml"
    long_name = "n" * 240
    rezipped(given, whole, changes={section: None, package: OPF.replace(
        "</manifest>", f'<item id="l1" href="text/{long_name}.xhtml" '
        f'media-type="application/xhtml+xml"/><item id="l2" href="{long_name * 2}.txt" '
        'media-type="text/plain"/></manifest>').replace("</spine>", '<itemref idref="l1"/></spine>'),
        "OEBPS/nav.xhtml": NAV.replace('<nav epub:type="toc"><ol>', '<nav epub:type="toc"><ol>'
                                       '<li><a href="http://[dummy#x">Out</a></li>'),
        "OEBPS/text/chapter 1.xhtml": PAGES["OEBPS/text/chapter 1.xhtml"].replace(
            "</section>", '<p><a href="http://[dummy#x">out</a></p></section>')},
             marked=[(credits_, False)], damaged=["OEBPS/images/curve.png"])
    with zipfile.ZipFile(given, "a") as z:
        z.writestr(f"OEBPS/text/{long_name}.xhtml", XHTML.format(title="Long", body="<p>d</p>"))
        z.writestr(f"OEBPS/{long_name * 2}.txt", "dummy")
    out = os.path.join(work, "partly")
    partly = tool("unpack-epub.py", given, "-o", out)
    kept = sorted(n for n in listing(P(out).sources()))
    rezipped(given, whole, damaged=["OEBPS/nav.xhtml"])
    unnavigated = os.path.join(work, "unnavigated")
    navigation = tool("unpack-epub.py", given, "-o", unnavigated)
    rezipped(given, whole, changes={name: None for name in PAGES})
    pageless = tool("unpack-epub.py", given, "-o", os.path.join(work, "pageless"))

    # A cartridge the same way.
    course = os.path.join(work, "whole.imscc")
    page = "<html><head><title>{0}</title></head><body><p>A page. <a href='{1}'>on</a></p></body></html>"
    with zipfile.ZipFile(course, "w") as z:
        z.writestr("imsmanifest.xml", SMALL_CARTRIDGE.replace(
            '<file href="a.html"/>', '<file href="a.html"/><file href="d.txt"/>').replace(
            "</resources>", '<resource identifier="B" type="webcontent" href="b.html">'
            '<file href="b.html"/></resource></resources>'))
        z.writestr("a.html", page.format("Page A", "b.html"))
        z.writestr("b.html", page.format("Page B", "a.html"))
        z.writestr("d.txt", "dummy\n")
    lms = os.path.join(work, "lms")
    given = os.path.join(work, "given.imscc")
    rezipped(given, course, marked=[("b.html", False)], damaged=["d.txt"])
    half = tool("unpack-cartridge.py", given, "-o", lms)
    course_stops = {}
    for name, how in {"a name": dict(marked=[("d.txt", True)]),
                      "a damaged manifest": dict(damaged=["imsmanifest.xml"]),
                      "a manifest of no XML": dict(changes={"imsmanifest.xml": b"dummy"}),
                      "no manifest": dict(changes={"imsmanifest.xml": None})}.items():
        rezipped(given, course, **how)
        done = tool("unpack-cartridge.py", given, "-o", os.path.join(work, "refused"))
        course_stops[name] = (done.returncode, done.stderr,
                              os.path.exists(os.path.join(work, "refused")))
    # A file named by a path from a disk's top, which has no folder above
    # it: looking for the folder that holds every file never ended.
    with zipfile.ZipFile(course) as z:
        manifest = z.read("imsmanifest.xml").decode("utf-8")
    rezipped(given, course, changes={"imsmanifest.xml": manifest.replace(
        '<file href="d.txt"/>', '<file href="//d.txt"/>')})
    try:
        rooted = subprocess.run(["python3", os.path.join(BIN, "unpack-cartridge.py"), given, "-o",
                                 os.path.join(work, "rooted")], capture_output=True, text=True,
                                timeout=60)
    except subprocess.TimeoutExpired:
        rooted = None

    # A Jekyll site with a page that isn't UTF-8, and one whose settings
    # aren't.
    site = os.path.join(work, "site")
    folder = "k" * 100
    for name, data in {"_config.yml": b"title: Dummy\n", "index.md": b"---\ntitle: A\n---\nA.\n",
                       "odd.md": b"---\ntitle: B\n---\nCaf\xe9.\n",
                       f"{folder}/{folder}/one.md": b"---\ntitle: C\n---\nC.\n",
                       f"{folder}/{folder}/two.md": b"---\ntitle: D\n---\nD.\n"}.items():
        os.makedirs(os.path.dirname(os.path.join(site, name)), exist_ok=True)
        with open(os.path.join(site, name), "wb") as fh:
            fh.write(data)
    book = os.path.join(work, "book")
    jekyll = tool("unpack-jekyll.py", site, "-o", book)
    with open(os.path.join(site, "_config.yml"), "wb") as fh:
        fh.write(b"title: Caf\xe9\n")
    settings = tool("unpack-jekyll.py", site, "-o", os.path.join(work, "refused"))
    pages = sorted(n for n in os.listdir(P(book).sources()) if n.endswith(".md"))
    return [
        ("an EPUB whose zip, container, or package document can't be read stops the unpacker "
         "with one line that says which and why, and nothing is written",
         lambda: all(code == 1 and not there and as_said
                     for code, _, there, as_said in stops.values())
         or fail(repr({k: v[:3] for k, v in stops.items() if not v[3]}))),
        ("a page the archive lacks, and one whose name isn't UTF-8, are left out and warned of, "
         "the first by name; a damaged picture is left out; and the rest is unpacked",
         lambda: partly.returncode == 0 and "Traceback" not in partly.stderr
         and "WARNING: 2 page(s) couldn't be read and are left out: " + section
         + " isn't in it, and more. unpack-report.csv names each.\n" in partly.stderr
         and kept == ["chapter-1.html", "images/file1.html", "n" * 175 + ".html", "style.css"]
         and {(section, "missing-from-archive"), (credits_, "unreadable-in-archive"),
              ("OEBPS/images/curve.png", "unreadable-in-archive"),
              (("OEBPS/" + long_name * 2)[:200], "name-too-long")} <= report_of(out)
         or fail(repr((kept, sorted(report_of(out)))) + partly.stderr[-600:])),
        ("a link to a page left out isn't made one to a page of the book, and an address that "
         "can't be split is left as it was",
         lambda: 'href="text/section-1-1.xhtml#deep"' in read(P(out).source("chapter-1.html"))
         and 'href="http://[dummy#x"' in read(P(out).source("chapter-1.html"))
         or fail(read(P(out).source("chapter-1.html")))),
        ("a navigation document that can't be read leaves the pages in the spine's order, and "
         "the report says so",
         lambda: navigation.returncode == 0
         and ("OEBPS/nav.xhtml", "navigation-unread") in report_of(unnavigated)
         and re.findall(r"page: (\S+)", read(P(unnavigated).project_file()))
         == ["chapter-1", "section-1-1", "credits"]
         or fail(navigation.stderr[-500:] + read(P(unnavigated).project_file()))),
        ("an EPUB none of whose pages can be read stops, with nothing written",
         lambda: pageless.returncode == 1
         and "has no page that can be read (OEBPS/text/chapter 1.xhtml isn't in it). Nothing "
         "was unpacked." in pageless.stderr and not os.path.exists(os.path.join(work, "pageless"))
         or fail(pageless.stderr[-500:])),
        ("a cartridge's page and file that can't be read are left out the same way, the page "
         "warned of",
         lambda: half.returncode == 0
         and "WARNING: 1 page(s) couldn't be read and are left out: b.html has a name marked "
         "as UTF-8 that isn't. unpack-report.csv" in half.stderr
         and listing(P(lms).sources()) == ["a.html"]
         and {("b.html", "unreadable-in-archive"), ("d.txt", "unreadable-in-archive")}
         <= report_of(lms) or fail(half.stderr[-500:] + repr(listing(P(lms).sources())))),
        ("and one whose zip or manifest can't be read stops with a line",
         lambda: all(code == 1 and not there and "Traceback" not in said
                     and "given.imscc can't be read as a Common Cartridge: " in said
                     and "Nothing was unpacked." in said
                     for code, said, there in course_stops.values())
         or fail(repr(course_stops))),
        ("a cartridge that names a file by a path from a disk's top is unpacked without it",
         lambda: rooted is not None and rooted.returncode == 0
         and "a.html" in listing(P(os.path.join(work, "rooted")).sources())
         or fail("it didn't end" if rooted is None else rooted.stderr[-500:])),
        ("a Jekyll site's page that isn't UTF-8 is left out, warned of, and in the report, and "
         "two pages whose folders make their names too long are each written",
         lambda: jekyll.returncode == 0 and ("odd.md", "unreadable-page") in report_of(book)
         and "WARNING: 1 page(s) couldn't be read and are left out: odd.md can't be read (" \
         in jekyll.stderr and len(pages) == 3 and "index.md" in pages
         and all(len(n) <= 180 for n in pages) or fail(repr(pages) + jekyll.stderr[-500:])),
        ("and a site whose _config.yml isn't stops, saying so",
         lambda: settings.returncode == 1 and "Traceback" not in settings.stderr
         and "'s _config.yml isn't valid YAML:\n  it isn't UTF-8 (" in settings.stderr
         and settings.stderr.endswith("\nNothing was unpacked.\n")
         and not os.path.exists(os.path.join(work, "refused"))
         or fail(settings.stderr[-500:])),
    ]


def case_part(work):
    """An unpacker given --part writes a project laid out with src/: the
    sources in the part's folder, the report under output/, the file it
    unpacked in upstream/ and named as the part's from, and nothing of a
    project that is there already replaced."""
    import yaml
    import zipfile
    os.makedirs(work)
    epub = os.path.join(work, "small.epub")
    build_epub(epub)
    proj = os.path.join(work, "proj")
    first = tool("unpack-epub.py", epub, "-o", proj, "--part", "book")
    laid = listing(proj)
    project_text = read(proj, "project.yaml")
    project = yaml.safe_load(project_text)["project"]
    again = tool("unpack-epub.py", epub, "-o", proj, "--part", "book")
    after_again = listing(proj)
    # A sidecar there already, and a second part: nothing of the first's
    # is touched, and project.yaml is the person's by now.
    second = tool("unpack-epub.py", epub, "-o", proj, "--part", "teacher")
    kept_project = read(proj, "project.yaml") == project_text
    sample = os.path.join(proj, "output", "reports", "teacher", "project-unpacked.yaml")
    sampled = yaml.safe_load(read(sample))["project"] if os.path.exists(sample) else {}
    # A file in the project's upstream/ already is named, not copied.
    inside = os.path.join(work, "inside")
    os.makedirs(os.path.join(inside, "upstream", "from-the-press"))
    held = os.path.join(inside, "upstream", "from-the-press", "small.epub")
    shutil.copyfile(epub, held)
    from_inside = tool("unpack-epub.py", held, "-o", inside, "--part", "book")
    inside_from = yaml.safe_load(read(inside, "project.yaml"))["project"]["parts"]["book"]["from"]
    # Another file of the upstream file's name is never replaced.
    other = os.path.join(work, "other")
    os.makedirs(os.path.join(other, "upstream"))
    with open(os.path.join(other, "upstream", "small.epub"), "w") as fh:
        fh.write("another file")
    clash = tool("unpack-epub.py", epub, "-o", other, "--part", "book")
    # Folders that can't take a part.
    flat = os.path.join(work, "flat")
    os.makedirs(flat)
    with open(os.path.join(flat, "chapter.md"), "w") as fh:
        fh.write("# A chapter\n")
    in_flat = tool("unpack-epub.py", epub, "-o", flat, "--part", "book")
    # With no --part, the part is the book.
    plain = os.path.join(work, "plain")
    by_default = tool("unpack-epub.py", epub, "-o", plain)
    unmarked = os.path.join(work, "unmarked")
    os.makedirs(os.path.join(unmarked, "output"))
    with open(os.path.join(unmarked, "output", "mine.txt"), "w") as fh:
        fh.write("a person's file\n")
    in_unmarked = tool("unpack-epub.py", epub, "-o", unmarked, "--part", "book")
    linked = os.path.join(work, "linked")
    elsewhere = os.path.join(work, "elsewhere")
    os.makedirs(os.path.join(linked, "src"))
    os.makedirs(elsewhere)
    os.symlink(elsewhere, os.path.join(linked, "src", "book"))
    in_linked = tool("unpack-epub.py", epub, "-o", linked, "--part", "book")
    bad_name = tool("unpack-epub.py", epub, "-o", os.path.join(work, "named"),
                    "--part", "../up")
    # A cartridge, with an option that changes what's written.
    course = os.path.join(work, "course.imscc")
    with zipfile.ZipFile(course, "w") as z:
        z.writestr("imsmanifest.xml", SMALL_CARTRIDGE)
        z.writestr("a.html", "<html><head><title>Page A</title></head>"
                             "<body><p>A page.</p></body></html>")
    lms = os.path.join(work, "lms")
    cartridge = tool("unpack-cartridge.py", course, "-o", lms, "--part", "book",
                     "--linked-documents")
    lms_from = yaml.safe_load(read(lms, "project.yaml"))["project"]["parts"]["book"]["from"]
    # The settings the unpacker wrote, and the part's sources where it
    # put them, pass the run's own check.
    lms_checked = tool("convert.py", "-d", lms, "--check-only")
    # A Jekyll site is a folder: it's copied in whole, but for Git's own
    # folder and a link, and one of its name already there is left alone.
    site = os.path.join(work, "site")
    for name, text in JEKYLL.items():
        path = os.path.join(site, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb" if isinstance(text, bytes) else "w") as fh:
            fh.write(text)
    os.makedirs(os.path.join(site, ".git"))
    with open(os.path.join(site, ".git", "config"), "w") as fh:
        fh.write("[remote]\n\turl = https://token@example.org/site.git\n")
    os.symlink(epub, os.path.join(site, "linked.epub"))
    pages = os.path.join(work, "pages")
    jekyll = tool("unpack-jekyll.py", site, "-o", pages, "--part", "book")
    jekyll_project = yaml.safe_load(read(pages, "project.yaml"))["project"]
    site_files = [n for n in listing(site) if not n.startswith(".git/") and n != "linked.epub"]
    pages_then = listing(pages)
    jekyll_again = tool("unpack-jekyll.py", site, "-o", pages, "--part", "second")
    from_copy = tool("unpack-jekyll.py", os.path.join(pages, "upstream", "site"),
                     "-o", pages, "--part", "second")
    around = tool("unpack-jekyll.py", work, "-o", os.path.join(work, "within"), "--part", "book")
    return [
        ("with --part the sources are the part's, the report is under output/, and "
         "the project's own files are at its top",
         lambda: first.returncode == 0
         and {"src/book/chapter-1.html", "src/book/images/curve.png", "project.yaml",
              "output/reports/book/unpack-report.csv", "output/.textbookimprover",
              "upstream/small.epub"} <= set(laid)
         and not [n for n in laid if n.endswith(".html") and "/" not in n]),
        ("the file unpacked is copied to upstream/ and named as the part's from, with "
         "its unpacker",
         lambda: open(os.path.join(proj, "upstream", "small.epub"), "rb").read()
         == open(epub, "rb").read()
         and project["parts"] == {"book": {"kind": "book", "from": {
             "file": "upstream/small.epub", "unpacker": "epub"}}}
         and project["contents"][1]["title"] == "Chapter 1"),
        ("and what it unpacked is recorded for a later run to compare the part with",
         lambda: "# unpacker: epub" in read(proj, "output", "work", "unpacked", "book.txt")
         and "  chapter-1.html" in read(proj, "output", "work", "unpacked", "book.txt")),
        ("a part that holds sources already is refused, and nothing is written",
         lambda: again.returncode != 0 and "not empty" in again.stderr
         and "Nothing was unpacked" in again.stderr and after_again == laid),
        ("a second part is unpacked beside the first; project.yaml is left as it is, "
         "what would have been written is a sample, and the lines to add are said",
         lambda: second.returncode == 0 and kept_project
         and os.path.exists(os.path.join(proj, "src", "teacher", "chapter-1.html"))
         and sampled.get("parts", {}).get("teacher", {}).get("from", {}).get("file")
         == "upstream/small.epub"
         and "left as it is" in second.stdout and "    teacher:" in second.stdout),
        ("the project written passes the run's own check, its settings and its "
         "sources read",
         lambda: lms_checked.returncode == 0),
        ("a file already in the project's upstream/ is named where it is, not copied",
         lambda: from_inside.returncode == 0
         and inside_from["file"] == "upstream/from-the-press/small.epub"
         and "copied" not in from_inside.stdout
         and not os.path.exists(os.path.join(inside, "upstream", "small.epub"))),
        ("another file of that name in upstream/ is never replaced: the unpacking "
         "stops before it writes",
         lambda: clash.returncode != 0 and "never replaced" in clash.stderr
         and read(other, "upstream", "small.epub") == "another file"
         and not os.path.exists(os.path.join(other, "src"))),
        ("a folder that holds a book's sources at its top is refused",
         lambda: in_flat.returncode != 0 and "util/move-to-src.py" in in_flat.stderr
         and sorted(os.listdir(flat)) == ["chapter.md"]),
        ("with no --part the part is book: the pages in src/book/, the report in "
         "output/reports/book/, and nothing but the settings at the project's top",
         lambda: by_default.returncode == 0
         and os.path.isdir(os.path.join(plain, "src", "book"))
         and os.path.isfile(os.path.join(plain, "output", "reports", "book",
                                         "unpack-report.csv"))
         and sorted(os.listdir(plain)) == ["output", "project.yaml", "src", "upstream"]
         or fail(by_default.stderr[-300:] + str(sorted(os.listdir(plain))
                                               if os.path.isdir(plain) else None))),
        ("an output/ that a run didn't make is refused, and the part's folder isn't left",
         lambda: in_unmarked.returncode != 0 and "wasn't made by a run" in in_unmarked.stderr
         and not os.path.exists(os.path.join(unmarked, "src", "book"))
         and listing(unmarked) == ["output/mine.txt"]),
        ("a part's folder that is a link is refused, and nothing is written through it",
         lambda: in_linked.returncode != 0 and "is a link" in in_linked.stderr
         and os.listdir(elsewhere) == []),
        ("a part's name that isn't one is refused",
         lambda: bad_name.returncode != 0 and "part's name" in bad_name.stderr
         and not os.path.exists(os.path.join(work, "named"))),
        ("a cartridge's from carries the option that changes what's written",
         lambda: cartridge.returncode == 0
         and lms_from == {"file": "upstream/course.imscc", "unpacker": "cartridge",
                          "options": ["--linked-documents"]}
         and os.path.exists(os.path.join(lms, "src", "book", "a.html"))),
        ("a folder unpacked from outside the project is copied to upstream/ and named as "
         "the part's from, without Git's folder or a link, and the unpacker says what it "
         "left out",
         lambda: jekyll.returncode == 0
         and jekyll_project["parts"] == {"book": {"kind": "book", "from": {
             "file": "upstream/site", "unpacker": "jekyll"}}}
         and listing(os.path.join(pages, "upstream", "site")) == site_files
         and ".git/" in jekyll.stdout and "1 link(s)" in jekyll.stdout
         and os.path.exists(os.path.join(pages, "src", "book", "sec-page.md"))),
        ("a folder of that name in upstream/ already is never added to: the unpacking "
         "stops before it writes, and from the copy itself it goes on",
         lambda: jekyll_again.returncode != 0 and "never replaced" in jekyll_again.stderr
         and from_copy.returncode == 0
         and set(pages_then) < set(listing(pages))
         and os.path.exists(os.path.join(pages, "src", "second", "sec-page.md"))),
        ("a folder that holds the project's own can't be copied into it",
         lambda: around.returncode != 0 and "holds the project's folder" in around.stderr
         and not os.path.exists(os.path.join(work, "within"))),
    ]


def case_from(work):
    """A run unpacks a part's upstream file into the part's empty folder,
    records what it held, and says afterwards how the folder differs."""
    import zipfile
    os.makedirs(work)
    course = os.path.join(work, "course.imscc")
    with zipfile.ZipFile(course, "w") as z:
        z.writestr("imsmanifest.xml", SMALL_CARTRIDGE)
        z.writestr("a.html", "<html><head><title>Page A</title></head>"
                             "<body><p>A page.</p></body></html>")
    settings = "targets:\n  html:\n    format: html\n"

    def project(name, source, files=()):
        folder = os.path.join(work, name)
        os.makedirs(os.path.join(folder, "upstream"))
        for path in files:
            shutil.copy(path, os.path.join(folder, "upstream"))
        with open(os.path.join(folder, "project.yaml"), "w") as fh:
            fh.write("project:\n  identifier: a-course\n  title: A Course\n  parts:\n"
                     "    book:\n      kind: book\n      from: " + source + "\n")
        with open(os.path.join(folder, "conversion.yaml"), "w") as fh:
            fh.write(settings)
        return folder

    def convert(folder, *arguments):
        done = tool("convert.py", "-d", folder, "--quick", "--quiet", *arguments)
        return done.returncode, done.stdout + done.stderr

    proj = project("proj", "upstream/course.imscc", [course])
    yaml_then = read(proj, "project.yaml")
    would = convert(proj, "--check-only")
    empty_after_check = os.listdir(os.path.join(proj, "src", "book"))
    # Two parts, one written already and one still to unpack: a check
    # before the first run checks the first and passes over the second.
    two = os.path.join(work, "two")
    os.makedirs(os.path.join(two, "upstream"))
    os.makedirs(os.path.join(two, "src", "book"))
    shutil.copy(course, os.path.join(two, "upstream"))
    with open(os.path.join(two, "src", "book", "one.md"), "w") as fh:
        fh.write("# One\n\nA page.\n")
    with open(os.path.join(two, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: a-course\n  title: A Course\n  parts:\n"
                 "    book:\n      kind: book\n"
                 "    second:\n      kind: book\n      identifier: a-second\n"
                 "      from: upstream/course.imscc\n")
    with open(os.path.join(two, "conversion.yaml"), "w") as fh:
        fh.write(settings + "  more:\n    format: html\n    part: second\n")
    two_checked = convert(two, "--check-only")
    two_left = os.path.isdir(os.path.join(two, "src", "second")) \
        and os.listdir(os.path.join(two, "src", "second"))
    first = convert(proj)
    record = os.path.join(proj, "output", "work", "unpacked", "book.txt")
    recorded = read(record) if os.path.exists(record) else ""
    same = convert(proj, "--src-status")
    again = convert(proj)
    # The person adds a file and changes a page.
    with open(os.path.join(proj, "src", "book", "mine.txt"), "w") as fh:
        fh.write("a note of my own\n")
    with open(os.path.join(proj, "src", "book", "a.html"), "a") as fh:
        fh.write("<!-- changed -->\n")
    differs = convert(proj, "--check-only")
    listed = convert(proj, "--src-status")
    # A run that compares the project with its release first (--draft, or
    # a manifest at its top) reads each part before any part's own run.
    # On a copy, so that the checks below still see this project as the
    # check-only runs left it.
    draft_copy = os.path.join(work, "drafted")
    shutil.copytree(proj, draft_copy, symlinks=True)
    drafted = convert(draft_copy, "--draft")
    os.remove(record)
    relisted = convert(proj, "--src-status")
    record_again = read(record) if os.path.exists(record) else ""
    # Paths a from may not give.
    out_link = project("linked", "upstream/link.imscc")
    os.symlink(course, os.path.join(out_link, "upstream", "link.imscc"))
    by_link = convert(out_link)
    made = project("made", "output/course.imscc")
    os.makedirs(os.path.join(made, "src", "book"))
    in_output = convert(made)
    gone = project("gone", "upstream/none.imscc")
    absent = convert(gone)
    # A plain zip of pages, named with its unpacker.
    pages = os.path.join(work, "pages.zip")
    with zipfile.ZipFile(pages, "w") as z:
        z.writestr("My Book/one.md", "# One\n\nA page.\n")
    zipped = project("zipped", "\n        file: upstream/pages.zip\n        unpacker: archive",
                     [pages])
    from_zip = convert(zipped)
    # Options from gives that the unpacker isn't to take here, one that
    # would name another folder to write among them, and one it takes.
    elsewhere = os.path.join(work, "elsewhere")
    moved = project("moved", "\n        file: upstream/course.imscc\n        unpacker: cartridge"
                    f"\n        options: [--output={elsewhere}]", [course])
    by_option = convert(moved)
    taken = project("taken", "\n        file: upstream/course.imscc\n        unpacker: cartridge"
                    "\n        options: [--linked-documents]", [course])
    with_option = convert(taken)
    return [
        ("a check-only run says the upstream file would be unpacked, and unpacks nothing",
         lambda: "would be unpacked" in would[1]
         and empty_after_check == []),
        ("and passes, saying the part isn't checked, where it stopped on a folder with "
         "nothing in it to read; a part beside it that has its sources is checked",
         lambda: would[0] == 0 and "the part book isn't checked" in would[1]
         and two_checked[0] == 0 and "the part second isn't checked" in two_checked[1]
         and "the part book isn't checked" not in two_checked[1]
         and not two_left
         or fail(would[1][-400:] + two_checked[1][-600:])),
        ("a run unpacks a part's upstream file into its folder, which the project didn't "
         "have, and builds from it; project.yaml is as it was, and what the unpacker would "
         "have written, the outline with it, is beside the report",
         lambda: first[0] == 0
         and "upstream/course.imscc unpacked into" in first[1]
         and os.path.exists(os.path.join(proj, "src", "book", "a.html"))
         and os.path.exists(os.path.join(proj, "output", "html", "a.html"))
         and read(proj, "project.yaml") == yaml_then
         and "page: a" in read(proj, "output", "reports", "book", "project-unpacked.yaml")
         and "Add the part" not in first[1]),
        ("and the run says where, so an outline the file gave isn't lost on the person",
         lambda: re.search(r"NOTE: project\.yaml is left as it is; the settings unpacking "
                           r"would have written there are in "
                           r"output/reports/book/project-unpacked\.yaml", first[1])
         and "NOTE: project.yaml is left" not in again[1]
         or fail(first[1][-600:])),
        ("what was unpacked is recorded, each file with its hash, under the unpacker and "
         "the file's name",
         lambda: "# unpacker: cartridge" in recorded
         and "# from: upstream/course.imscc" in recorded
         and re.search(r"^[0-9a-f]{64}  a\.html$", recorded, re.M)),
        ("a folder as it was unpacked is said to match, and the next run says nothing of it",
         lambda: same[0] == 0 and "file for file" in same[1]
         and again[0] == 0 and "no longer matches" not in again[1]
         and "unpacked into" not in again[1]),
        ("a file added and one changed are counted by a run and listed by --src-status",
         lambda: "no longer matches" in differs[1] and "1 file(s) added, 1 changed, 0 removed"
         in differs[1]
         and listed[0] == 0 and "    mine.txt" in listed[1] and "    a.html" in listed[1]
         and not os.path.exists(os.path.join(proj, "output", "html", "mine.txt"))),
        ("and said once, by the part's own run, where the run first compares the project "
         "with its release",
         lambda: drafted[1].count("no longer matches") == 1
         or fail(drafted[1][-600:])),
        ("with the record gone it's made again from the upstream file, and the answer is "
         "the same",
         lambda: "    mine.txt" in relisted[1] and "    a.html" in relisted[1]
         and re.sub(r"(?m)^# made again: .*\n", "", record_again) == recorded
         and record_again != recorded),
        ("a from that is a link out of the project, one into output/, and one that isn't "
         "there each stop the run, naming the setting",
         lambda: by_link[0] != 0 and "project.parts.book.from" in by_link[1]
         and "links are followed" in by_link[1]
         and os.listdir(os.path.join(out_link, "src", "book")) == []
         and in_output[0] != 0 and "project.parts.book.from" in in_output[1]
         and absent[0] != 0 and "isn't there" in absent[1]),
        ("an option from gives that the unpacker isn't to take here stops the run before "
         "anything is unpacked, naming it, and nothing is written where it points",
         lambda: by_option[0] != 0 and "doesn't take here" in by_option[1]
         and "--output" in by_option[1]
         and not os.path.exists(elsewhere)
         and not listing(os.path.join(moved, "src"))
         or fail(by_option[1])),
        ("one it takes is given to it, and the part is unpacked and built",
         lambda: with_option[0] == 0
         and os.path.exists(os.path.join(taken, "output", "html", "a.html"))
         and "--linked-documents" in read(taken, "output", "work", "unpacked", "book.txt")
         or fail(with_option[1])),
        ("a plain zip named with the archive unpacker is unpacked, its wrapping folder "
         "dropped, and built",
         lambda: from_zip[0] == 0
         and os.path.exists(os.path.join(zipped, "src", "book", "one.md"))
         and os.path.exists(os.path.join(zipped, "output", "html", "one.html"))
         and "# unpacker: archive" in read(zipped, "output", "work", "unpacked", "book.txt")),
    ]


def case_stopped(work):
    """An unpacker killed while it writes a part leaves its mark there
    (unpacking.UNFINISHED), and the next run empties the folder and
    unpacks the book again, where part of a book was read as the book.
    Each of the four unpackers here is killed partway, its last file cut
    short (the CNX suite has the fifth). The EPUB's book has a picture
    that isn't one, so its run unpacks it and builds nothing. What isn't the unpacker's own is never taken out: a file added
    or changed since, or with nothing to unpack again, stops the run."""
    import signal
    import time
    import zipfile
    import stoppedat
    os.makedirs(work)

    def project(name, upstream, make, unpacker=""):
        top = os.path.join(work, name)
        os.makedirs(os.path.join(top, "upstream"))
        make(os.path.join(top, "upstream"))
        with open(os.path.join(top, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.b\n  version: '1.0'\n  title: A Book\n"
                     f"  parts:\n    book:\n      kind: book\n      from:\n"
                     f"        file: upstream/{upstream}\n"
                     + (f"        unpacker: {unpacker}\n" if unpacker else ""))
        return top

    def cartridge(folder):
        with zipfile.ZipFile(os.path.join(folder, "b.imscc"), "w") as z:
            z.writestr("imsmanifest.xml", SMALL_CARTRIDGE)
            z.writestr("a.html", "<html><head><title>Page A</title></head>"
                                 "<body><p>A page.</p></body></html>")

    def jekyll(folder):
        for name, text in JEKYLL.items():
            path = os.path.join(folder, "site", *name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb" if isinstance(text, bytes) else "w") as fh:
                fh.write(text)

    def saved(folder):
        os.makedirs(os.path.join(folder, "saved"))
        for name in ("one", "two", "three"):
            with open(os.path.join(folder, "saved", name + ".html"), "w") as fh:
                fh.write("<!DOCTYPE html>\n<!-- saved from url=(0030)https://example.org/b/"
                         f"{name}.html -->\n<html lang='en'><head><title>{name}</title></head>"
                         f"<body><main><h1>{name}</h1><p>Words.</p></main></body></html>")

    def epub(folder):
        build_epub(os.path.join(folder, "b.epub"))
    stops, left, after, whole = {}, {}, {}, {}
    for name, upstream, make, unpacker in (
            ("epub", "b.epub", epub, ""), ("cartridge", "b.imscc", cartridge, ""),
            ("jekyll", "site", jekyll, ""), ("site", "saved", saved, "site")):
        top = project(name, upstream, make, unpacker)
        stops[name] = stoppedat.Stops(work, top, f"unpack-{name}.py", "upstream/" + upstream)
        whole[name] = stops[name].at(10 ** 6)
        left[name] = stops[name].partway(cut=True)
        done = tool("convert.py", "-d", top, "--quick")
        after[name] = done, stops[name].part()
    top, stop = stops["epub"].project, stops["epub"]
    source = os.path.join(top, "src", "book")

    def halfway(change=None, *more, cut=True):
        """What a run says of the EPUB's part stopped partway, changed by
        change, and whether the folder is as it was."""
        stop.partway(2, cut)
        if change:
            change()
        before = stop.part()
        done = tool("convert.py", "-d", top, "--quick", *more)
        return done.returncode, done.stderr, stop.part() == before

    def add():
        with open(os.path.join(source, "mine.md"), "w", encoding="utf-8") as fh:
            fh.write("# My notes\n")

    def alter():
        first = next(n for n in sorted(os.listdir(source)) if n.endswith(".html"))
        with open(os.path.join(source, first), "a", encoding="utf-8") as fh:
            fh.write("<p>My words.</p>")

    def lead_out():
        os.symlink(work, os.path.join(source, "out"))

    def linked_page():
        first = next(n for n in sorted(os.listdir(source)) if n.endswith(".html"))
        kept_at = os.path.join(work, "page-elsewhere.html")
        os.replace(os.path.join(source, first), kept_at)
        os.symlink(kept_at, os.path.join(source, first))
    added, altered = halfway(add), halfway(alter, cut=False)
    linked, page_linked = halfway(lead_out), halfway(linked_page, cut=False)
    checked, status = halfway(None, "--check-only"), halfway(None, "--src-status")
    # An output/ emptied since keeps the mark, which is beside the pages.
    cleaned = halfway(None, "--clean")
    cleaned_whole = stop.part() == whole["epub"][1]
    # And a project whose manifest records its files: a part to be unpacked
    # again is no change to them, before output/ is emptied or after.
    recorded = tool(os.path.join("..", "util", "write-manifest.py"), "-d", top)
    manifest_cleaned = halfway(None, "--clean")
    manifest_whole = stop.part() == whole["epub"][1]
    os.remove(os.path.join(top, "ti-archive.yaml"))
    stop.partway(2)
    packed = tool("pack-project.py", "-d", top)
    by_hand = tool("unpack-epub.py", os.path.join(top, "upstream", "b.epub"), "-o", top)
    held = os.path.join(work, "b.epub")
    os.rename(os.path.join(top, "upstream", "b.epub"), held)
    gone = tool("convert.py", "-d", top, "--quick")
    kept = stop.part()
    os.rename(held, os.path.join(top, "upstream", "b.epub"))
    # The folder emptied by a person, but for the hidden file.
    for name in os.listdir(source):
        path = os.path.join(source, name)
        if name != ".unpacking":
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
    alone = tool("convert.py", "-d", top, "--quick")
    alone_whole = stop.part() == whole["epub"][1]
    stop.partway(0)
    marked = os.listdir(source)
    hand_again = tool("unpack-epub.py", os.path.join(top, "upstream", "b.epub"), "-o", top)
    hand_whole = stop.part() == whole["epub"][1]
    # A folder of the mark's name, which no unpacker makes, is no mark.
    shutil.rmtree(source)
    os.makedirs(os.path.join(source, ".unpacking"))
    not_mark = tool("unpack-epub.py", os.path.join(top, "upstream", "b.epub"), "-o", top)
    folder_kept = os.listdir(source)
    # The order the folder is emptied in, the mark last.
    import unpacking
    stop.partway(2)
    removed, remove, rmtree = [], os.remove, shutil.rmtree
    os.remove = lambda path: (removed.append(os.path.basename(path)), remove(path))
    shutil.rmtree = lambda path, **more: (removed.append(os.path.basename(path)),
                                          rmtree(path, **more))
    try:
        unpacking.empty_unfinished(top, "book")
    finally:
        os.remove, shutil.rmtree = remove, rmtree
    emptied = os.listdir(source)
    # A run killed outright while its unpacker writes: the unpacker ends
    # too, where it went on writing beside the next run's.
    ends = True
    if sys.platform == "linux":
        for folder in ("src", "output"):
            shutil.rmtree(os.path.join(top, folder))
        os.makedirs(source)
        held_at = os.path.join(work, "held")
        run = subprocess.Popen(
            ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "-d", top, "--quick"],
            env=stop.environment(3, held_at), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + 60
        while not os.path.exists(held_at) and time.time() < end and run.poll() is None:
            time.sleep(0.02)
        with open(held_at, encoding="utf-8") as fh:
            pid = int(fh.read())
        run.send_signal(signal.SIGKILL)
        run.wait()
        end, ends = time.time() + 20, False
        while not ends and time.time() < end:
            try:
                with open(f"/proc/{pid}/stat", encoding="utf-8") as fh:
                    ends = fh.read().rsplit(")", 1)[1].split()[0] == "Z"
            except OSError:
                ends = True
            time.sleep(0.02)
        if not ends:
            os.kill(pid, signal.SIGKILL)
    half = "src/book/ holds part of a book: an unpacker was stopped while it wrote it"
    return [
        ("an unpacker killed partway leaves part of the book and its mark, and one that "
         "finishes no mark",
         lambda: all(left[n][0] == 9 and ".unpacking" in left[n][1]["src"]
                     and left[n][1] != whole[n][1] and whole[n][0] == 0
                     and ".unpacking" not in whole[n][1]["src"] for n in stops)
         or fail(repr({n: (left[n][0], sorted(left[n][1]["src"])) for n in stops}))),
        ("the next run empties the folder and unpacks the book whole, each of four unpackers, "
         "and says so",
         lambda: all(now == whole[n][1]
                     and "NOTE: " + half + ". It's emptied, and upstream/" in done.stderr
                     for n, (done, now) in after.items())
         or fail(repr({n: (d.returncode, d.stderr[-500:]) for n, (d, _) in after.items()}))),
        ("a file added since, one changed, and a link each stop the run, which names it and "
         "leaves the folder as it was",
         lambda: all(got[0] != 0 and got[2] and half in got[1] and name in got[1]
                     and "1 file(s) there aren't what it unpacks to" in got[1]
                     for got, name in ((added, "mine.md"), (altered, ".html"), (linked, "out"),
                                      (page_linked, ".html")))
         or fail(repr((added, altered, linked, page_linked))[-1500:])),
        ("--check-only and --src-status say so and write nothing there",
         lambda: all(got[0] == 0 and got[2] and half in got[1] for got in (checked, status))
         and "so the part book isn't checked" in checked[1] or fail(repr((checked, status)))),
        ("--clean takes the mark for no output, and the book is whole after it",
         lambda: half in cleaned[1] and cleaned_whole or fail(cleaned[1][-600:])),
        ("nor does a manifest that records the project's files stop such a run",
         lambda: recorded.returncode == 0 and half in manifest_cleaned[1] and manifest_whole
         and "differ" not in manifest_cleaned[1]
         or fail(recorded.stderr[-300:] + manifest_cleaned[1][-900:])),
        ("such a part isn't packed, nor unpacked over by hand, each saying why",
         lambda: packed.returncode != 0 and half in packed.stderr
         and "Nothing was packed." in packed.stderr and by_hand.returncode != 0
         and "holds part of a book" in by_hand.stderr and ".unpacking" in by_hand.stderr
         or fail(packed.stderr[-400:] + by_hand.stderr[-400:])),
        ("with the upstream file gone the run stops, and what's there is kept",
         lambda: gone.returncode != 0 and half in gone.stderr
         and "upstream/b.epub isn't there to unpack" in gone.stderr and len(kept["src"]) > 1
         or fail(gone.stderr[-600:])),
        ("a folder emptied but for the mark is unpacked into as an empty one",
         lambda: alone_whole and half not in alone.stderr
         or fail(alone.stderr[-600:])),
        ("by hand too, and the mark is the last thing taken out",
         lambda: marked == [".unpacking"] and hand_again.returncode == 0 and hand_whole
         and len(removed) > 2 and removed[-1] == ".unpacking" and emptied == []
         or fail(repr((marked, removed)) + hand_again.stderr[-400:])),
        ("a folder of the mark's name is no mark: an unpacker by hand refuses the part in a "
         "line, where it ended in Python's words, and leaves the folder",
         lambda: not_mark.returncode != 0 and "exists and is not empty" in not_mark.stderr
         and "Traceback" not in not_mark.stderr and folder_kept == [".unpacking"]
         or fail(not_mark.stderr[-400:])),
        ("a run killed outright takes its unpacker with it"
         + ("" if sys.platform == "linux" else "  (skipped: not Linux)"), lambda: ends),
    ]


def case_adopt_stopped(work):
    """adopt-pages.py killed while it writes a part leaves the mark an
    unpacker leaves, where the pages it had got to were built as the book.
    Nothing in the project says which pages they were, so nothing is
    emptied: a run, a packing, and another adoption each stop and say what
    to do. And what it writes beside the pages is there whole or not at
    all, since one that's there is kept when they're adopted again."""
    import stoppedat
    os.makedirs(work)
    book = os.path.join(work, "old")
    pages = os.path.join(book, "html")
    os.makedirs(pages)
    for name in ("one", "one--part-a", "one--part-b", "two", "three"):
        with open(os.path.join(pages, name + ".html"), "w", encoding="utf-8") as fh:
            fh.write(f"<!DOCTYPE html>\n<html lang='en'><head><title>{name}</title></head>"
                     f"<body><h1>{name}</h1><p>Words.</p></body></html>\n")
    with open(os.path.join(book, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\nx.png,An x\n")
    top = os.path.join(work, "new")
    os.makedirs(top)
    settings = os.path.join(top, "project.yaml")

    def named(source=""):
        with open(settings, "w", encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.b\n  version: '1.0'\n"
                     "  title: A Book\n  parts:\n    book:\n      kind: book\n" + source)
    named()
    with open(os.path.join(top, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  html:\n    format: html\n")
    adopt = [sys.executable, os.path.join(BIN, "adopt-pages.py"), pages, "-o", top]
    stop = stoppedat.Stops(work, top, command=adopt)
    source, output = os.path.join(top, "src", "book"), os.path.join(top, "output")

    def mark():
        path = os.path.join(source, ".unpacking")
        return read(path) if os.path.isfile(path) else ""
    whole = stop.at(10 ** 6)
    no_mark = not mark()
    built = tool("convert.py", "-d", top, "--quick")
    left = stop.partway(3)
    marked = mark()
    ran = tool("convert.py", "-d", top, "--quick")
    checked = tool("convert.py", "-d", top, "--quick", "--check-only")
    status = tool("convert.py", "-d", top, "--src-status")
    kept = stop.part() == left[1] and not os.path.exists(os.path.join(output, "html"))
    # Outputs of an earlier build, which --clean would empty.
    os.makedirs(os.path.join(output, "html"), exist_ok=True)
    with open(os.path.join(output, "html", "earlier.html"), "w", encoding="utf-8") as fh:
        fh.write("earlier")
    cleaned = tool("convert.py", "-d", top, "--quick", "--clean")
    outputs_kept = os.path.exists(os.path.join(output, "html", "earlier.html"))
    packed = tool("pack-project.py", "-d", top)
    again = tool("adopt-pages.py", pages, "-o", top)
    # A part that names a file it's unpacked from: these aren't its pages.
    os.makedirs(os.path.join(top, "upstream"))
    build_epub(os.path.join(top, "upstream", "b.epub"))
    named("      from: upstream/b.epub\n")
    with_from = tool("convert.py", "-d", top, "--quick")
    from_kept = stop.part() == left[1]
    named()
    # As the message has it.
    shutil.rmtree(source)
    os.makedirs(source)
    afresh = tool("adopt-pages.py", pages, "-o", top)
    afresh_whole = stop.part() == whole[1]
    # Or the mark alone taken out, and the folder read as it is, but for
    # the page it was killed at, which is empty.
    stop.partway(3)
    os.remove(os.path.join(source, ".unpacking"))
    for name in os.listdir(source):
        if not os.path.getsize(os.path.join(source, name)):
            os.remove(os.path.join(source, name))
    as_is = tool("convert.py", "-d", top, "--quick")
    # Killed before the first page: the mark alone is an empty folder.
    def mark_alone():
        shutil.rmtree(source)
        os.makedirs(source)
        with open(os.path.join(source, ".unpacking"), "w", encoding="utf-8") as fh:
            fh.write(marked)
    mark_alone()
    alone_run = tool("convert.py", "-d", top, "--quick", "--clean")
    mark_alone()
    alone_again = tool("adopt-pages.py", pages, "-o", top)
    alone_whole = stop.part() == whole[1]
    # Ended before it wrote a page, which leaves the folder as it was.
    empty = os.path.join(work, "empty")
    os.makedirs(empty)
    shutil.rmtree(source)
    none = tool("adopt-pages.py", empty, "-o", top)
    none_left = os.listdir(source) if os.path.isdir(source) else []
    # At every file it opens to write, into a project with no settings yet.
    drafts = os.path.join(top, "sidecars", "book", "image-alt.csv")
    os.remove(settings)
    stop.at(10 ** 6)
    ends = [read(path) for path in (settings, drafts)]
    halves, unmarked, numbers = [], [], 0
    for number in range(1, 200):
        if os.path.exists(settings):
            os.remove(settings)
        code, _ = stop.at(number)
        if code != 9:
            break
        numbers = number
        there = [read(path) if os.path.exists(path) else None for path in (settings, drafts)]
        halves += [number for now, end in zip(there, ends) if now not in (None, end)]
        if os.path.isdir(source) and os.listdir(source) \
                and not os.path.isfile(os.path.join(source, ".unpacking")):
            unmarked.append(number)
    # Files of the person's own beside the two, and neither of the two.
    shutil.rmtree(source)
    mine = [settings + ".new", drafts + ".new"]
    for path in (settings, drafts):
        if os.path.exists(path):
            os.remove(path)
    for path in mine:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("mine\n")
    beside = tool("adopt-pages.py", pages, "-o", top)
    mine = [read(path) if os.path.exists(path) else None for path in mine]
    others = sorted(name for folder in (top, os.path.dirname(drafts))
                    for name in os.listdir(folder) if name.endswith(".adopting"))
    half = "src/book/ holds part of a book: adopt-pages.py was stopped while it wrote it."
    todo = ("Empty src/book/, the hidden file .unpacking in it too, and adopt the pages again "
            "with bin/adopt-pages.py.")
    return [
        ("adopt-pages.py killed partway leaves some of the pages and its mark, and one that "
         "finishes no mark",
         lambda: left[0] == 9 and 3 < len(left[1]["src"]) < len(whole[1]["src"]) + 1
         and "adopt-pages.py" in marked and whole[0] == 0 and no_mark
         and len(whole[1]["src"]) == 5 and built.returncode == 0
         or fail(repr((left[0], sorted(left[1]["src"]), whole[0], built.stderr[-300:])))),
        ("a run stops there and says what to do, building nothing and leaving the folder as "
         "it was",
         lambda: ran.returncode != 0 and half in ran.stderr and todo in ran.stderr
         and "delete src/book/.unpacking" in ran.stderr and kept or fail(ran.stderr[-600:])),
        ("so does --check-only, and --src-status says so",
         lambda: checked.returncode != 0 and half in checked.stderr
         and status.returncode == 0 and half in status.stderr and todo in status.stderr
         or fail(repr((checked.returncode, checked.stderr[-300:], status.returncode,
                       status.stderr[-300:])))),
        ("--clean empties nothing for such a run",
         lambda: cleaned.returncode != 0 and half in cleaned.stderr and outputs_kept
         and "--clean emptied nothing" in cleaned.stderr or fail(cleaned.stderr[-600:])),
        ("such a part isn't packed, nor adopted over, each saying why",
         lambda: packed.returncode != 0 and half in packed.stderr and todo in packed.stderr
         and "Nothing was packed." in packed.stderr and again.returncode != 0
         and "adopt-pages.py was stopped while it wrote it" in again.stderr
         and "adopt the pages again" in again.stderr and "Nothing was written." in again.stderr
         or fail(packed.stderr[-400:] + again.stderr[-400:])),
        ("where the part names an upstream file, that one isn't unpacked for them",
         lambda: with_from.returncode != 0 and half in with_from.stderr and from_kept
         or fail(with_from.stderr[-600:])),
        ("the folder emptied and the pages adopted again, the part is whole",
         lambda: afresh.returncode == 0 and afresh_whole or fail(afresh.stderr[-400:])),
        ("the mark deleted, the folder is read as it is",
         lambda: as_is.returncode == 0 and half not in as_is.stderr
         or fail(as_is.stderr[-600:])),
        ("killed before the first page, its mark alone stops nothing",
         lambda: half not in alone_run.stderr
         and alone_again.returncode == 0 and alone_whole
         or fail(alone_run.stderr[-400:] + alone_again.stderr[-300:])),
        ("a folder with no pages leaves no mark",
         lambda: none.returncode != 0 and none_left == [] or fail(repr(none_left))),
        ("killed at any file it writes, the settings and a sidecar are there whole or not at "
         "all, and the mark until the last is",
         lambda: numbers > 6 and halves == [] and unmarked == [] and None not in ends
         or fail(repr((numbers, halves, unmarked)))),
        ("a project.yaml.new or a sidecar's of the person's own is left as it was, and nothing it "
         "wrote under another name first is left",
         lambda: beside.returncode == 0 and [read(path) for path in (settings, drafts)] == ends
         and mine == ["mine\n"] * 2 and others == []
         or fail(repr((beside.stderr[-300:], mine, others)))),
    ]


def case_from_changed(work):
    """A part whose settings name other options, or another commit, than
    its sources were unpacked by: nothing is unpacked over them, and each
    run warns, naming both, until the folder is emptied or the setting is
    put back. The commit's files are put where fetch-project.py lays them
    out, with its record; case_from_address fetches some."""
    os.makedirs(work)
    unpacked = os.path.join("output", "work", "unpacked", "book.txt")

    def project(name, source):
        folder = os.path.join(work, name)
        os.makedirs(os.path.join(folder, "upstream"))
        with open(os.path.join(folder, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        settings(folder, source)
        return folder

    def settings(folder, source):
        with open(os.path.join(folder, "project.yaml"), "w") as fh:
            fh.write("project:\n  identifier: a-book\n  title: A Book\n  parts:\n"
                     "    book:\n      kind: book\n      from:\n"
                     + "".join(f"        {line}\n" for line in source))

    def convert(folder, *arguments):
        done = tool("convert.py", "-d", folder, "--quick", "--quiet", *arguments)
        return done.returncode, done.stdout + done.stderr

    def empty(folder):
        shutil.rmtree(os.path.join(folder, "src", "book"))
        os.makedirs(os.path.join(folder, "src", "book"))

    def warned(done):
        """The warning, or None; more than one is a fault."""
        found = [line for line in done[1].splitlines()
                 if line.startswith("WARNING: src/book/ was unpacked ")]
        return found[0] if len(found) == 1 else fail(found) if found else None

    # Options, of an upstream file.
    file = ["file: upstream/course.imscc", "unpacker: cartridge"]
    linked = file + ["options: [--linked-documents]"]
    course = project("course", file)
    with zipfile.ZipFile(os.path.join(course, "upstream", "course.imscc"), "w") as z:
        z.writestr("imsmanifest.xml", SMALL_CARTRIDGE)
        z.writestr("a.html", "<html><head><title>Page A</title></head>"
                             "<body><p>A page.</p></body></html>")
    first = convert(course)
    recorded = read(course, unpacked)
    settings(course, linked)
    pages = listing(os.path.join(course, "src", "book"))
    options = convert(course)
    options_left = listing(os.path.join(course, "src", "book")) == pages \
        and read(course, unpacked) == recorded
    with open(os.path.join(course, "src", "book", "a.html"), "a") as fh:
        fh.write("<!-- corrected -->\n")
    corrected = convert(course, "--check-only")
    status = convert(course, "--src-status")
    settings(course, file)
    put_back = convert(course)
    # The record gone while the settings name the other options: made
    # again from them, it says nothing of what the pages came from.
    settings(course, linked)
    os.remove(os.path.join(course, unpacked))
    made_again = convert(course)
    again_record = read(course, unpacked)
    settings(course, file)
    back_after = convert(course)
    settings(course, linked)
    empty(course)
    emptied = convert(course)
    settled = convert(course)
    # Options past what a warning quotes, in the record and the settings.
    settings(course, file + [f"options: [--linked-documents={'n' * 5000}]"])
    whole = read(course, unpacked)
    with open(os.path.join(course, unpacked), "w") as fh:
        fh.write(whole.replace("# options: --linked-documents\n",
                               "# options: " + "--was " * 2000 + "\n"))
    long = convert(course, "--check-only")

    # A repository's commit.
    commits = ["1" * 40, "2" * 40]

    def lay_out(folder, commit):
        fetched = os.path.join(folder, "output", "work", "fetched")
        if os.path.isdir(os.path.join(fetched, "book")):
            shutil.rmtree(os.path.join(fetched, "book"))
        for name, text in {"_config.yml": "title: S\n",
                           "one.md": f"---\ntitle: One\n---\n\nAt {commit[:4]}.\n"}.items():
            os.makedirs(os.path.join(fetched, "book"), exist_ok=True)
            with open(os.path.join(fetched, "book", name), "w") as fh:
                fh.write(text)
        with open(os.path.join(fetched, "book.yaml"), "w") as fh:
            fh.write(f"address: https://example.org/s.git\ncommit: '{commit}'\n")
        with open(os.path.join(folder, "output", ".textbookimprover"), "w") as fh:
            fh.write("Made by a run.\n")

    def at(commit):
        return ["address: https://example.org/s.git", f'commit: "{commit}"']

    site = project("site", at(commits[0]))
    lay_out(site, commits[0])
    site_first = convert(site)
    site_record = read(site, unpacked)
    settings(site, at(commits[1]))
    unfetched = convert(site)
    lay_out(site, commits[1])
    moved = convert(site)
    page = read(site, "src", "book", "one.md")
    # A record that names no commit, or something that isn't one, says
    # nothing of it.
    silent = []
    for line in ("", "# commit: ERROR: not a commit\n"):
        with open(os.path.join(site, unpacked), "w") as fh:
            fh.write(site_record.replace(f"# commit: {commits[0]}\n", line))
        silent.append(convert(site))
    # The record gone too, and the commit named not the one there: made
    # from the wrong one, it would say the pages match the commit named.
    lay_out(site, commits[0])
    os.remove(os.path.join(site, unpacked))
    neither = convert(site)
    neither_record = os.path.exists(os.path.join(site, unpacked))
    lay_out(site, commits[1])
    empty(site)
    unpacked_later = convert(site)

    import unpacking
    both = unpacking.unpacked_otherwise(
        {"options": "--book=one --no-boxes", "commit": commits[0]}, ["--book=two"], commits[1])
    at_most = unpacking.unpacked_otherwise({"options": "o" * 200}, ["o" * 201], None)
    past = unpacking.unpacked_otherwise({"options": "o" * 200 + "a"}, ["o" * 200 + "b"], None)
    same = unpacking.unpacked_otherwise(
        {"options": "--book=one --no-boxes", "commit": commits[0]},
        ["--no-boxes", "--update-exercises", "--book=one"], commits[0])
    return [
        ("options changed since a part was unpacked: a run warns, naming what it was unpacked "
         "with and what project.yaml names, leaves the folder and the record as they were, "
         "and builds",
         lambda: first[0] == 0 and warned(first) is None and options[0] == 0 and options_left
         and "was unpacked with no options, and project.yaml now names --linked-documents "
             "(project.parts.book.from)" in warned(options)
         and "unchanged since" in warned(options)
         and "empty src/book/, keeping the folder itself, and run again." in warned(options)
         or fail(first[1] + options[1])),
        ("and with a page corrected, counts what emptying the folder would lose, a check-only "
         "run too; --src-status warns and lists it",
         lambda: "0 file(s) added, 1 changed, 0 removed since" in warned(corrected)
         and "goes with it" in warned(corrected) and "no longer matches" not in corrected[1]
         and warned(status) and "against what it was unpacked to:" in status[1]
         and "    a.html" in status[1] and "file for file" not in status[1]
         or fail(corrected[1] + status[1])),
        ("the setting put back, the warning is gone, and the correction is counted as before",
         lambda: warned(put_back) is None and "no longer matches" in put_back[1]
         or fail(put_back[1])),
        ("a record made again beside pages that differ says so, and nothing is said on its "
         "word of what they were unpacked with",
         lambda: "# made again: " in again_record and "# options: --linked-documents\n"
         in again_record and warned(made_again) is None and warned(back_after) is None
         and "0 file(s) added, 1 changed, 0 removed" in back_after[1]
         or fail(again_record + made_again[1] + back_after[1])),
        ("the folder emptied, the part is unpacked with the options named, and nothing is "
         "said after",
         lambda: "unpacked into src/book/" in emptied[1] and settled[0] == 0
         and warned(settled) is None and "no longer matches" not in settled[1]
         or fail(emptied[1] + settled[1])),
        ("the record names the commit a repository's files were fetched at, and with another "
         "named, a run warns, before it's fetched, saying to, and after",
         lambda: site_first[0] == 0 and f"# commit: {commits[0]}\n" in site_record
         and all("was unpacked from the commit 111111111111, and project.yaml now names the "
                 "commit 222222222222" in warned(done) and done[0] == 0
                 for done in (unfetched, moved))
         and "fetch the commit with bin/fetch-project.py, then empty" in warned(unfetched)
         and "fetch-project.py" not in warned(moved) and "At 1111" in page
         or fail(site_first[1] + unfetched[1] + moved[1])),
        ("a record that names no commit, or something else for one, is said nothing of",
         lambda: all(done[0] == 0 and warned(done) is None and "not a commit" not in done[1]
                     for done in silent) or fail(silent)),
        ("with the record gone and another commit fetched than the one named, none is made "
         "from it, and the run says why",
         lambda: neither[0] == 0 and not neither_record
         and "doesn't hold the commit project.yaml names" in neither[1] or fail(neither[1])),
        ("emptied, the part is unpacked from the commit named, which its record names",
         lambda: unpacked_later[0] == 0 and "At 2222" in read(site, "src", "book", "one.md")
         and f"# commit: {commits[1]}\n" in read(site, unpacked) or fail(unpacked_later[1])),
        ("both changed are said together, and options in another order, or "
         "--update-exercises, which a run leaves out, aren't a change",
         lambda: both == (["from the commit 111111111111", "with --book=one --no-boxes"],
                          ["the commit 222222222222", "--book=two"])
         and same == ([], []) or fail((both, same))),
        ("options past what a warning quotes, the record's or project.yaml's, are cut there, "
         "with their length, and those that differ only past it are still a change",
         lambda: long[0] == 0 and len(warned(long)) < 1000
         and "with " + ("--was " * 34)[:200] + "... (cut here, of 11999 characters), and "
             in warned(long)
         and "names --linked-documents=" + "n" * 181 + "... (cut here, of 5019 characters) ("
             in warned(long)
         and at_most == (["with " + "o" * 200], ["o" * 200 + "... (cut here, of 201 characters)"])
         and past[0] and past[1]
         or fail(long[1][:3000])),
    ]


def _repository(folder, files, links=(), submodule=None):
    """A Git repository of files {path: text}, links {path: target}, and a
    submodule at a path; the commit's hash."""
    os.makedirs(folder)
    git = ["git", "-C", folder, "-c", "user.name=T", "-c", "user.email=t@example.org"]
    subprocess.run(git + ["init", "-q"], check=True)
    for path, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(folder, path)) or folder, exist_ok=True)
        with open(os.path.join(folder, path), "wb") as fh:
            fh.write(text if isinstance(text, bytes) else text.encode("utf-8"))
    for path, target in dict(links).items():
        os.symlink(target, os.path.join(folder, path))
    subprocess.run(git + ["add", "-A"], check=True)
    if submodule:
        subprocess.run(git + ["update-index", "--add", "--cacheinfo",
                              f"160000,{'1' * 40},{submodule}"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "one"], check=True)
    return subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()


def case_from_address(work):
    """A part whose from names a repository's address and commit: a run
    never fetches it, and stops naming fetch-project.py, which fetches
    the commit from the suite's server by git into the run's own
    folder; the run unpacks it from there, its record naming that
    folder. Fetched before any run, a project of its settings alone is
    laid out and its output/ marked; a fetch while another run holds the
    project stops. A commit that isn't a full
    hash, and one that holds a link, a submodule, or Git LFS's pointer,
    are refused."""
    sys.path.insert(0, HERE)
    import httpsserver
    if shutil.which("git") is None:
        print("  skip  git not found (docs/installation.md, Requirements)")
        return []
    os.makedirs(work)
    site = os.path.join(work, "site")
    site_files = sorted(JEKYLL)
    commit = _repository(site, JEKYLL)
    linked = _repository(os.path.join(work, "linked"), {"_config.yml": "title: L\n"},
                         links={"elsewhere": "/etc/hostname"})
    sub = _repository(os.path.join(work, "sub"), {"_config.yml": "title: S\n"},
                      submodule="vendor")
    lfs = _repository(os.path.join(work, "lfs"), {
        "_config.yml": "title: F\n",
        "big.png": "version https://git-lfs.github.com/spec/v1\noid sha256:" + "0" * 64
                   + "\nsize 12345\n"})
    server = httpsserver.start(os.path.join(work, "empty"), os.path.join(work, "tls"))
    if server is None or shutil.which("pandoc") is None:
        print("  skip  " + ("openssl isn't on the path, so the suite has no HTTPS server to "
                            "fetch from" if server is None else "pandoc not found"))
        return []
    # A site whose repository holds what no unpacker writes into a part,
    # a word in each.
    told_names = [".envrc", ".github/x.yml", "CLAUDE.md", "docs/AGENTS.md", "figs/HEAD",
                  "figs/objects/keep", "figs/refs/keep"]
    told = _repository(os.path.join(work, "told"),
                       dict(JEKYLL, **{name: "dummy\n" for name in told_names}))
    for name in ("site", "linked", "sub", "lfs", "told"):
        server.repositories[f"/{name}.git"] = os.path.join(work, name, ".git")
    env = server.env(dict(os.environ))
    store = os.path.join(work, "store")

    def project(name, repository, at, unpacker=""):
        folder = os.path.join(work, name)
        os.makedirs(folder)
        with open(os.path.join(folder, "project.yaml"), "w") as fh:
            fh.write("project:\n  identifier: a-site\n  title: A Site\n  parts:\n"
                     "    book:\n      kind: book\n      from:\n"
                     f"        address: {server.url(repository + '.git')}\n"
                     f"        commit: \"{at}\"\n" + unpacker)
        with open(os.path.join(folder, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        return folder

    def fetch(folder, *arguments):
        done = subprocess.run([sys.executable, "-c", httpsserver.LOOPBACK_DRIVER, ROOT,
                               os.path.join(BIN, "fetch-project.py"), "-d", folder,
                               "--store", store, *arguments],
                              capture_output=True, text=True, env=env,
                              stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr

    def convert(folder, *arguments):
        done = tool("convert.py", "-d", folder, "--quick", "--quiet", *arguments)
        return done.returncode, done.stdout + done.stderr

    proj = project("proj", "site", commit)
    # A check before the first fetch stops as a run does: a run that
    # builds would stop too, so the part isn't one to pass over.
    unfetched_check = convert(proj, "--check-only")
    unfetched = convert(proj)
    unfetched_src = listing(os.path.join(proj, "src"))
    unfetched_marked = os.path.isfile(os.path.join(proj, "output", ".textbookimprover"))
    listed = fetch(proj, "--list")
    listed_left = os.path.exists(os.path.join(proj, "output", "work", "fetched"))
    from_cli = subprocess.run(["python3", os.path.join(BIN, "fetch-project.py"), "-d", proj,
                               "--store", store], capture_output=True, text=True, env=env,
                              stdin=subprocess.DEVNULL)
    fetched = fetch(proj)
    fetched_folder = os.path.join(proj, "output", "work", "fetched", "book")
    fetched_files = listing(fetched_folder)
    record = read(proj, "output", "work", "fetched", "book.yaml") \
        if os.path.exists(fetched_folder + ".yaml") else ""
    again = fetch(proj)
    built = convert(proj)
    # A later commit named in place of the first is fetched in its place.
    git = ["git", "-C", site, "-c", "user.name=T", "-c", "user.email=t@example.org"]
    with open(os.path.join(site, "later.md"), "w") as fh:
        fh.write("---\ntitle: Later\n---\n\nLater.\n")
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "two"], check=True)
    later = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True,
                           check=True).stdout.strip()
    with open(os.path.join(proj, "project.yaml"), encoding="utf-8") as fh:
        settings_text = fh.read()
    with open(os.path.join(proj, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write(settings_text.replace(commit, later))
    moved_on = fetch(proj)
    later_files = listing(fetched_folder)
    later_record = read(proj, "output", "work", "fetched", "book.yaml")
    # A project of its settings alone, fetched before any run: the fetch
    # lays it out as a run would and marks output/, so the first run
    # takes what was fetched.
    first = project("first", "site", commit)
    first_fetched = fetch(first)
    first_marked = os.path.isfile(os.path.join(first, "output", ".textbookimprover"))
    first_laid = os.path.isdir(os.path.join(first, "src", "book"))
    first_built = convert(first)
    first_record = read(first, "output", "work", "unpacked", "book.txt") \
        if os.path.isfile(os.path.join(first, "output", "work", "unpacked", "book.txt")) else ""
    # One whose output/work/lock another run holds: the fetch stops, and
    # fetches nothing.
    held = project("held", "site", commit)
    os.makedirs(os.path.join(held, "output", "work"))
    with open(os.path.join(held, "output", ".textbookimprover"), "w") as fh:
        fh.write("Made by a run.\n")
    import fcntl
    holder = open(os.path.join(held, "output", "work", "lock"), "a+")
    fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        held_out = fetch(held)
    finally:
        holder.close()
    held_fetched = os.path.exists(os.path.join(held, "output", "work", "fetched", "book"))
    told_proj = project("told-proj", "told", told)
    told_fetched = fetch(told_proj)
    told_files = listing(os.path.join(told_proj, "output", "work", "fetched", "book"))
    told_built = convert(told_proj)
    short = convert(project("short", "site", commit[:12]))
    missing = fetch(project("missing", "site", "0" * 40))
    # git follows no redirect: one to the same server's repository refused.
    server.redirects["/moved.git/info/refs?service=git-upload-pack"] = \
        server.url("site.git/info/refs?service=git-upload-pack")
    redirected = fetch(project("redirected", "moved", commit))
    refused = {name: fetch(project(name + "-proj", name, at, "        unpacker: jekyll\n"))
               for name, at in (("linked", linked), ("sub", sub), ("lfs", lfs))}
    # A project from elsewhere whose output/work/fetched is a link out of
    # it: stopped before anything is fetched, the folder it leads to as
    # it was.
    elsewhere = os.path.join(work, "elsewhere")
    os.makedirs(os.path.join(elsewhere, "book"))
    with open(os.path.join(elsewhere, "book", "keep.txt"), "w") as fh:
        fh.write("Someone's own file.\n")
    with open(os.path.join(elsewhere, "book.yaml"), "w") as fh:
        fh.write("mine: true\n")
    elsewhere_before = listing(elsewhere)
    led = project("led", "site", commit)
    os.makedirs(os.path.join(led, "output", "work"))
    with open(os.path.join(led, "output", ".textbookimprover"), "w") as fh:
        fh.write("Made by a run.\n")
    os.symlink(elsewhere, os.path.join(led, "output", "work", "fetched"))
    asked = len(server.asked)
    led_out = fetch(led)
    led_asked = len(server.asked)
    server.stop()
    return [
        ("a run doesn't fetch: it stops, naming fetch-project.py, and unpacks nothing, "
         "the project laid out and its output/ marked as a run's",
         lambda: unfetched[0] != 0 and "fetch-project.py" in unfetched[1]
         and not unfetched_src and unfetched_marked or fail(unfetched[1])),
        ("and --check-only before the fetch stops too, naming it, where a part still to "
         "unpack from a file is passed over",
         lambda: unfetched_check[0] != 0 and "fetch-project.py" in unfetched_check[1]
         and "isn't checked" not in unfetched_check[1] or fail(unfetched_check[1])),
        ("--list says the commit is fetched by git, and from where, and fetches nothing",
         lambda: listed[0] == 0 and commit[:12] in listed[1] and "by git" in listed[1]
         and "sees this computer's address" in listed[1] and not listed_left
         or fail(listed[1])),
        ("from the command line this machine's own address is refused",
         lambda: from_cli.returncode == 1 and "isn't on the public internet" in from_cli.stderr
         or fail(from_cli.stdout + from_cli.stderr)),
        ("fetched into output/work/fetched/book/, the commit's files, without Git's own, "
         "and a record of the address and commit beside it",
         lambda: fetched[0] == 0
         and fetched_files == site_files
         and f"commit: {commit}" in record and "site.git" in record
         or fail(fetched[1] + str(fetched_files))),
        ("fetched again, the same commit is there already, and nothing is asked",
         lambda: again[0] == 0 and "Nothing to fetch" in again[1] or fail(again[1])),
        ("the run unpacks the part from what was fetched, its unpacker told from the files",
         lambda: built[0] == 0
         and os.path.exists(os.path.join(proj, "src", "book", "sec-page.md"))
         and os.path.exists(os.path.join(proj, "output", "html", "sec-page.html"))
         and "# unpacker: jekyll" in read(proj, "output", "work", "unpacked", "book.txt")
         and "# from: output/work/fetched/book\n" in read(proj, "output", "work", "unpacked",
                                                         "book.txt")
         or fail(built[1])),
        ("fetched before any run, a project of its settings alone is laid out, its output/ "
         "marked as a run's, and the first run unpacks what was fetched",
         lambda: first_fetched[0] == 0 and first_marked and first_laid
         and first_built[0] == 0
         and os.path.exists(os.path.join(first, "output", "html", "sec-page.html"))
         and "# from: output/work/fetched/book\n" in first_record
         or fail(first_fetched[1] + first_built[1])),
        ("a fetch while another run holds the project stops, and fetches nothing",
         lambda: held_out[0] == 1 and "Another run is going" in held_out[1]
         and "Nothing was fetched" in held_out[1] and not held_fetched
         or fail(held_out[1])),
        ("a later commit named in its place is fetched in place of the first, and the "
         "record says so",
         lambda: moved_on[0] == 0 and "later.md" in later_files
         and f"commit: {later}" in later_record or fail(moved_on[1])),
        ("a commit's dot names, its HEAD beside objects and refs, and the files a coding "
         "assistant reads aren't laid out, the fetch says so, and the run unpacks the rest",
         lambda: told_fetched[0] == 0
         and told_files == sorted(site_files + ["figs/objects/keep", "figs/refs/keep"])
         and "Left out, 5 of the commit's files" in told_fetched[1]
         and ".envrc, .github/x.yml, CLAUDE.md, docs/AGENTS.md, figs/HEAD" in told_fetched[1]
         and told_built[0] == 0
         and os.path.exists(os.path.join(told_proj, "output", "html", "sec-page.html"))
         or fail(told_fetched[1] + str(told_files) + told_built[1])),
        ("a commit that isn't a full hash is refused, naming the setting",
         lambda: short[0] != 0 and "full hash" in short[1]
         and "project.parts.book.from" in short[1] or fail(short[1])),
        ("a commit the server doesn't have fails, and nothing is laid out",
         lambda: missing[0] == 1 and "couldn't fetch the commit" in missing[1]
         and not os.path.exists(os.path.join(work, "missing", "output", "work", "fetched",
                                             "book"))
         or fail(missing[1])),
        ("a repository's address that redirects isn't followed, and nothing is laid out",
         lambda: redirected[0] == 1 and "couldn't fetch the commit" in redirected[1]
         and not os.path.exists(os.path.join(work, "redirected", "output", "work", "fetched",
                                             "book"))
         or fail(redirected[1])),
        ("a link at output/work/fetched is refused before anything is fetched, and the "
         "folder it leads to is left as it was",
         lambda: led_out[0] == 1 and "output/work/fetched is a link" in led_out[1]
         and "Nothing was fetched" in led_out[1] and listing(elsewhere) == elsewhere_before
         and asked == led_asked or fail(led_out[1] + str(listing(elsewhere)))),
        ("a commit holding a link, a submodule, or Git LFS's pointer is refused, and "
         "nothing is laid out",
         lambda: all(done[0] == 1 for done in refused.values())
         and "holds a link" in refused["linked"][1]
         and "submodule" in refused["sub"][1]
         and "Git LFS" in refused["lfs"][1]
         and not any(os.path.exists(os.path.join(work, n + "-proj", "output", "work",
                                                 "fetched", "book"))
                     for n in refused)
         or fail({n: d[1] for n, d in refused.items()})),
    ]


CASES = [
    ("unpacking", case_unpack),
    ("what an EPUB keeps outside its package document's folder", case_beside_package),
    ("a page's references", case_references),
    ("a path that leads to the top of an EPUB, or above it", case_followed),
    ("pages the navigation doesn't name", case_unnamed_pages),
    ("entries of the navigation that name a place inside a page", case_places_inside),
    ("links to pages the EPUB doesn't hold", case_contents_linked),
    ("an EPUB's ISBN and DOI", case_registered),
    ("a chapter Calibre cut into files", case_cut_chapter),
    ("the printed book's pages, as an EPUB lists them", case_printed_pages),
    ("notes, title pages, and the rest an EPUB's types mark", case_typed_elements),
    ("a page's title, once", case_titles_once),
    ("an older EPUB's encodings and names, and a locked one", case_older_epubs),
    ("names a program may take for its own settings", case_settings_names),
    ("names an unpacker makes itself, and a folder of pages adopted", case_names_made_here),
    ("an EPUB's people, by their roles", case_people),
    ("a declared page that was split", case_split_source),
    ("converting what was unpacked", case_convert),
    ("a Jekyll site's Markdown", case_jekyll),
    ("a Jekyll site's front matter that can't be read", case_jekyll_front_matter),
    ("a Jekyll site whose pages come to one name", case_jekyll_one_name),
    ("a Jekyll site's links from a page's own folder", case_jekyll_relative),
    ("a Jekyll site with links in its folder", case_jekyll_links),
    ("packages and sites that can't be read whole", case_unread),
    ("an unpacker writing a part of a project", case_part),
    ("a run unpacking a part's upstream file", case_from),
    ("an unpacker stopped halfway", case_stopped),
    ("adopt-pages.py stopped halfway", case_adopt_stopped),
    ("a part's options or commit changed since it was unpacked", case_from_changed),
    ("a part fetched by its repository's address and commit", case_from_address),
]


# Started first, so that none is waited on alone at the end.
SLOW = {"an unpacker stopped halfway",
        "a part's options or commit changed since it was unpacked"}


def run_cases(cases):
    """The cases one after another, here: how many checks failed."""
    work = tempfile.mkdtemp(prefix="unpack-tests-")
    failed = 0
    try:
        for label, case in cases:
            print(f"\n{label}")
            try:
                checks = case(os.path.join(work, label.replace(" ", "-")))
            except RAISED as exc:
                print(f"  ERROR {label}: {why(exc)}")
                failed += 1
                continue
            for name, predicate in checks:
                try:
                    ok = predicate()
                except RAISED as exc:
                    ok, name = False, f"{name}  ({why(exc)})"
                print(("  ok    " if ok else "  FAIL  ") + name)
                failed += not ok
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return failed


def main():
    failed, _ = parallel.suite(__file__, CASES, run_cases,
                               "Check the EPUB and Jekyll unpackers, and an unpacked book converted.",
                               first=SLOW)
    print(f"\n{failed} check(s) failed" if failed
          else "\nall unpack checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

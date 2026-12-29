#!/usr/bin/env python3
"""
run-site-tests.py -- check unpack-site.py and the libraries under it.

    python3 tests/run-site-tests.py

The saves are built here, by hand, in the shapes the real ones take: a
browser's "complete" save (a comment naming the URL, a _files directory
per page, the same image saved by two pages, links absolute to the live
site) for a just-the-docs book whose pages also carry an index that
reaches every page in alphabetical order; and an .mhtml set shaped like
Racket's Scribble (no generator meta, a numbered contents page with a
part in roman numerals, a link icon on every heading, <a name> anchors).
Needs an HTML parser (html5lib, or lxml) and nothing else.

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
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import urlsplit

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, HERE)
from checkprint import RAISED, print  # noqa: A004,E402
import laidout  # noqa: E402
import sandboxsaid  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2"
    "FzhVAAAAAElFTkSuQmCC")
SITE = "https://book.example.org/"
PAGES = [("index", "Home", None), ("ch1/index", "Chapter One", None),
         ("ch1/alpha", "Alpha", "ch1/index"), ("ch1/beta", "Beta", "ch1/index"),
         ("ch2/gamma", "Gamma", None), ("colophon", "Colophon", None),
         ("glossary", "Glossary", None)]
IN_MENU = [p for p in PAGES if p[0] not in ("colophon", "glossary")]


def menu():
    items = []
    for path, title, parent in IN_MENU:
        if parent:
            continue
        kids = "".join(f'<li><a href="{SITE}{p}.html">{t}</a></li>'
                       for p, t, par in IN_MENU if par == path)
        items.append(f'<li><a href="{SITE}{path}.html">{title}</a>'
                     + (f"<ul>{kids}</ul>" if kids else "") + "</li>")
    return f'<nav id="site-nav"><ul>{"".join(items)}</ul></nav>'


def index_block():
    # Every page, scattered: the shape of a back-of-book index. It reaches
    # two pages the menu doesn't. Every page also links itself (its
    # heading's anchor), so a page outside the menu reaches the menu's
    # pages plus one: only the index reaches everything, and only its
    # shape can lose it the vote.
    terms = []
    for path, title, _ in sorted(PAGES, key=lambda p: p[1]) * 2:
        terms.append(f'<li><a href="{SITE}{path}.html#t">{title}</a>, '
                     f'<a href="{SITE}{PAGES[0][0]}.html#x">see home</a></li>')
    return f'<div class="book-index"><ul>{"".join(terms)}</ul></div>'


def saved_page(directory, path, title):
    name = title.replace(" ", "_")
    files = name + "_files"
    os.makedirs(os.path.join(directory, files), exist_ok=True)
    with open(os.path.join(directory, files, "figure.png"), "wb") as fh:
        fh.write(PNG)
    with open(os.path.join(directory, files, "just-the-docs-default.css"),
              "w") as fh:
        fh.write("body{}")
    extra = index_block() if path == "ch2/gamma" else ""
    html = f"""<!DOCTYPE html>
<!-- saved from url=(0040){SITE}{path}.html -->
<html lang="en-US"><head><meta name="generator" content="Jekyll v3.10.0">
<title>{title} | The Test Book</title>
<link rel="stylesheet" href="./{files}/just-the-docs-default.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/x/1/x.js"></script>
</head><body><div class="side-bar">{menu()}</div>
<main><nav class="js-toc"><ul><li><a href="#s">Section</a></li></ul></nav>
<h1 id="s"><a href="{SITE}{path}.html#s" class="anchor-heading">#</a>{title}</h1>
<p>Text with <a href="{SITE}ch1/alpha.html#deep">a link</a> and
<a href="{SITE}unsaved.html">a page nobody saved</a> and
<a href="https://elsewhere.example.com/">another site</a>.</p>
<p><img src="./{files}/figure.png" alt="A figure"> <img src="{SITE}missing.png" alt="Gone"></p>
<p><span href="http://purl.org/dc/dcmitype/Text" rel="dct:type">license</span>
<code>&lt;img src="/logo.png"&gt;</code></p>{extra}
<script>var tocbot = 1;</script>
</main><footer>Site footer</footer></body></html>"""
    with open(os.path.join(directory, name + ".html"), "w",
              encoding="utf-8") as fh:
        fh.write(html)


SCRIBBLE = "https://dcic.example.org/2025/"


def mhtml(directory, stem, title, body):
    message = MIMEMultipart("related", type="text/html")
    message["Snapshot-Content-Location"] = SCRIBBLE + stem + ".html"
    message["Subject"] = title
    page = MIMEText(f"""<html><head><title>{title}</title></head><body>
<div class="tocset">sidebar</div><div class="maincolumn"><div class="main">
<div class="navsettop"><a href="{SCRIBBLE}index.html">up</a></div>
{body}<div class="navsetbottom">bottom</div></div></div></body></html>""",
                    "html", "utf-8")
    page["Content-Location"] = SCRIBBLE + stem + ".html"
    message.attach(page)
    image = MIMEBase("image", "png")
    image.set_payload(base64.b64encode(PNG).decode())
    image["Content-Transfer-Encoding"] = "base64"
    image["Content-Location"] = SCRIBBLE + "pict.png"
    message.attach(image)
    with open(os.path.join(directory, stem + ".mhtml"), "wb") as fh:
        fh.write(message.as_bytes())


SCRIBBLE_TABLES = (
    '<table class="PyretReplInteraction"><tr><td><span class="PyretReplPrompt">'
    '›</span><pre>1 == 1</pre></td><td><pre>true</pre>'
    '<table class="PyretReplInteraction"><tr><td><pre>2 == 2</pre></td>'
    '</tr></table></td></tr></table>'
    '<table class="TwoColumnAsRows"><tr><td>Python</td><td><pre>a = 1</pre>'
    '</td></tr><tr><td>Pyret</td><td><pre>a = 1</pre></td></tr></table>'
    '<table><tr><td><span class="hspace">\u00a0\u00a0</span><span class="stt">'
    'b1 = box(7)</span></td></tr><tr><td><span class="stt">b2 = b1</span></td>'
    '</tr></table>'
    '<table><tr><td><a class="toptoclink" href="#p1">I<span class="hspace">'
    '\u00a0</span>Part</a></td></tr><tr><td><span class="hspace">\u00a0</span>'
    '</td></tr><tr><td><span class="hspace">\u00a0</span><a class="toclink" '
    'href="#c1">1 Chapter</a></td></tr></table>'
    '<table><tr><td>T(k)</td><td>=</td><td>T(k-1) + c</td></tr><tr><td></td>'
    '<td>=</td><td>T(k-2) + 2c</td></tr></table>'
    '<table class="RktBlk"><tr><td>(define x</td></tr><tr><td>\u00a0\u00a01)</td></tr>'
    '</table>'
    '<table><tr><td><a class="toclink" href="#a">2.1 One</a></td></tr>'
    '<tr><td><a class="toclink" href="#b">2.2 Two</a></td></tr></table>'
    '<table class="SVerbatim"><tr><td>line one</td></tr><tr><td>line two'
    '</td></tr></table>'
    '<table class="TwoColumn"><tr><td>Python</td><td>Pyret</td></tr>'
    '<tr><td><pre>x = 1</pre></td><td><pre>x = 1</pre></td></tr></table>')


def heading(number, title, stem):
    return (f'<h3>{number}<a name="(part._{stem})"></a>{title}'
            f'<span class="button-group"><a href="{SCRIBBLE}{stem}.html" '
            f'class="heading-anchor">\U0001F517</a></span></h3>')


def build_mhtml(directory):
    os.makedirs(directory)
    rows = [("I", "Introduction", "intro"), ("1", "Getting Started", "start"),
            ("1.1", "Naming", "naming"), ("II", "Data", "data"),
            ("2", "Tables", "tables")]
    toc = "".join(
        f'<p><a href="{SCRIBBLE}{s}.html" class="toclink">{n} {t}</a>'
        f'<a href="{SCRIBBLE}{s}.html#(part._x)" class="toclink">{n}.x More</a></p>'
        for n, t, s in rows)
    mhtml(directory, "index", "The Scribble Book",
          heading("", "The Scribble Book", "index")
          + '<p class="author">Ann One, Bo Two and Cy Three</p>' + toc)
    for n, t, s in rows:
        mhtml(directory, s, f"{n} {t}", heading(n, t, s)
              + f'<p>See <a href="{SCRIBBLE}naming.html#(part._naming)">naming'
              f'</a>.<img src="{SCRIBBLE}pict.png" alt="p"></p>'
              '<span class="MathJax">x</span>' + SCRIBBLE_TABLES
              if s == "tables" else
              heading(n, t, s) + f'<p><img src="{SCRIBBLE}pict.png" alt="p"></p>')


def place(out, *names):
    """Where a project the unpacker made keeps a file: its settings at
    its top, the report with its reports, and a page or an asset among
    its part's sources."""
    paths = laidout.projectpaths.of(out)
    if names == ("project.yaml",):
        return paths.project_file()
    if names == ("unpack-report.csv",):
        return paths.report(names[0])
    return paths.source(*names)


def read(out, *names):
    with open(place(out, *names), encoding="utf-8") as fh:
        return fh.read()


def unpack(inputs, out, *extra):
    # The unpacker is in its own sandbox, and what it says of that first
    # is taken out of what's read here (sandboxsaid).
    return sandboxsaid.without(subprocess.run(
        ["python3", os.path.join(BIN, "unpack-site.py")]
        + inputs + ["-o", out, "--part", "book"] + list(extra),
        capture_output=True, text=True))


def report(out):
    with open(place(out, "unpack-report.csv"), encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def case_browser_save(work):
    saves = os.path.join(work, "saves")
    os.makedirs(saves)
    for path, title, _ in PAGES:
        saved_page(saves, path, title)
    out = os.path.join(work, "book")
    result = unpack([saves], out)
    import yaml
    project = yaml.safe_load(read(out, "project.yaml"))["project"]
    alpha = read(out, "ch1-alpha.html")
    rows = report(out)
    checks = {(r["Check"], r["Detail"].split(" (from")[0]) for r in rows}
    whole = os.path.join(work, "site")
    unpack([saves], whole, "--whole-pages")
    whole_alpha = read(whole, "ch1-alpha.html")
    return [
        ("the pages and their resources are a part's sources in a project, the folder of "
         "saves copied to upstream/ as the part's from, and the report with the part's "
         "reports",
         lambda: result.returncode == 0
         and "ch1-alpha.html" in os.listdir(os.path.join(out, "src", "book"))
         and yaml.safe_load(read(out, "project.yaml"))["project"]["parts"]
         == {"book": {"kind": "book", "from": {"file": "upstream/saves", "unpacker": "site"}}}
         and sorted(os.listdir(os.path.join(out, "upstream", "saves")))
         == sorted(os.listdir(saves))
         and os.path.exists(os.path.join(out, "output", "reports", "book",
                                         "unpack-report.csv"))),
        ("the run succeeds, a page per save, named by its path",
         lambda: result.returncode == 0 and sorted(
             n for n in os.listdir(place(out)) if n.endswith(".html"))
         == ["ch1-alpha.html", "ch1-beta.html", "ch1-index.html",
             "ch2-gamma.html", "colophon.html", "glossary.html",
             "index.html"]),
        ("the generator is recognized from the pages",
         lambda: any(r["Check"] == "profile" and r["Detail"].startswith(
             "just-the-docs: recognized") for r in rows)),
        ("the menu is the order, not the index that reaches every page too",
         lambda: [c.get("page") or c["items"][0]["page"]
                  for c in project["contents"]][:3]
         == ["index", "ch1-index", "ch2-gamma"]
         and {c.get("page") for c in project["contents"][3:]}
         == {"colophon", "glossary"}
         and [i["page"] for i in project["contents"][1]["items"]]
         == ["ch1-index", "ch1-alpha", "ch1-beta"]),
        ("the book's name is the suffix every title shares, and comes off "
         "each page's",
         lambda: project["title"] == "The Test Book"
         and "<title>Alpha</title>" in alpha),
        ("a link to a page of the book is a link to its file, fragment kept",
         lambda: 'href="ch1-alpha.html#deep"' in alpha),
        ("an image two pages saved is one file, and both point at it",
         lambda: os.listdir(place(out, "assets")) == ["figure.png"]
         and 'src="assets/figure.png"' in read(out, "ch1-beta.html")),
        ("only the content is kept: menu, footer, a page's own toc, heading "
         "icons, and scripts go",
         lambda: "site-nav" not in alpha and "Site footer" not in alpha
         and "js-toc" not in alpha and "anchor-heading" not in alpha
         and "<script" not in alpha and "stylesheet" not in alpha),
        ("a resource on the site that wasn't saved is reported; a CDN "
         "script, another site, and RDFa aren't",
         lambda: ("resource-not-held", SITE + "missing.png") in checks
         and not any("cdnjs" in d or "purl.org" in d or "elsewhere" in d
                     for _, d in checks)),
        ("a link to a page of the site nobody saved is reported",
         lambda: ("page-not-saved", SITE + "unsaved.html") in checks),
        ("text that shows markup names no file",
         lambda: not any("logo" in d for _, d in checks)),
        ("--whole-pages keeps the menu and the stylesheet, both local",
         lambda: "site-nav" in whole_alpha
         and 'href="assets/just-the-docs-default.css"' in whole_alpha
         and 'href="ch1-beta.html"' in whole_alpha
         and os.path.exists(place(whole, "assets",
                                         "just-the-docs-default.css"))),
    ]


def case_unread(work):
    """A web archive that can't be read whole, and addresses that can't be
    split (http://[ with nothing to close it), which urllib stops on: a
    WACZ whose directory has a name that isn't UTF-8, one whose archive is
    encrypted, and one whose list of pages gives a number and such an
    address for pages; and a page, a record, and a redirect that name one.
    Each ended in a traceback (measured, 2026-12-23, dummy files)."""
    import zipfile
    os.makedirs(work)
    page = ("<html><head><title>{0}</title></head><body><main><h1>{0}</h1><p>Dummy words. "
            "<a href='http://[dummy#x'>out</a> <a href='//[dummy'>out</a> "
            "<a href='/book/two.html'>two</a> <img src='http://[dummy' alt='d'></p>"
            "</main></body></html>")
    html_ = "200 OK\r\nContent-Type: text/html"
    records = b"".join([
        warc_record(SITE + "book/one.html", html_, page.format("One").encode()),
        warc_record(SITE + "book/two.html", html_, page.format("Two").encode()),
        warc_record(SITE + "book/moved.html", "301 Moved\r\nLocation: http://[dummy", b""),
        warc_record("http://[dummy/three.html", html_, page.format("Three").encode())])

    def packed(name, pages, break_=None):
        """A WACZ of the records, and pages as its list; break_ is given
        its bytes to change."""
        path = os.path.join(work, name)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("archive/data.warc.gz", records)
            z.writestr("pages/pages.jsonl", pages)
        if break_:
            with open(path, "rb") as fh:
                data = bytearray(fh.read())
            break_(data)
            with open(path, "wb") as fh:
                fh.write(data)
        return path

    def misname(data):
        for sign, field, flag in ((b"PK\x03\x04", 30, 7), (b"PK\x01\x02", 46, 9)):
            at = data.rindex(sign)
            data[at + field], data[at + flag] = 0xff, data[at + flag] | 8

    def encrypt(data):
        for sign, flag in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
            data[data.index(sign) + flag] |= 1
    listed = ('{"url": 5, "title": 5}\n{"url": "http://[dummy", "title": null}\n'
              '{"url": "%sbook/one.html", "title": "One"}\n' % SITE)
    read_out = os.path.join(work, "read")
    result = unpack([packed("read.wacz", listed)], read_out)
    refused = {}
    for name, break_ in (("misnamed.wacz", misname), ("encrypted.wacz", encrypt)):
        done = unpack([packed(name, listed, break_)], os.path.join(work, "refused"))
        refused[name] = (done.returncode, done.stderr,
                         os.path.exists(os.path.join(work, "refused")))
    pages = sorted(n for n in os.listdir(place(read_out)) if n.endswith(".html")) \
        if result.returncode == 0 else []
    return [
        ("a WACZ whose list of pages gives a number and an address that can't be split is "
         "unpacked, its pages' links to such an address as they were",
         lambda: result.returncode == 0 and pages == ["one.html", "two.html"]
         and 'href="http://[dummy#x"' in read(read_out, "one.html")
         and 'href="two.html"' in read(read_out, "one.html")
         or fail(repr(pages) + result.stderr[-800:])),
        ("one whose directory has a name that isn't UTF-8 stops with a line that says so, "
         "and so does one whose archive is encrypted, nothing written",
         lambda: all(code == 1 and "Traceback" not in said and not there
                     and "Nothing was unpacked." in said
                     for code, said, there in refused.values())
         and "misnamed.wacz can't be read: the name of a file in it is marked as UTF-8 and "
         "isn't." in refused["misnamed.wacz"][1]
         and "encrypted.wacz can't be read as a web archive: one of its files is encrypted."
         in refused["encrypted.wacz"][1] or fail(repr(refused))),
    ]


def case_mhtml(work):
    saves = os.path.join(work, "mhtml")
    build_mhtml(saves)
    out = os.path.join(work, "book")
    result = unpack([saves], out)
    import yaml
    project = yaml.safe_load(read(out, "project.yaml"))["project"]
    tables = read(out, "tables.html") if os.path.exists(
        place(out, "tables.html")) else ""
    rows = report(out)
    contents = project["contents"]
    return [
        ("the run succeeds and the pages are named without the edition's "
         "directory",
         lambda: result.returncode == 0 and os.path.exists(
             place(out, "naming.html"))),
        ("Scribble is recognized with no generator to say so",
         lambda: any(r["Check"] == "profile" and r["Detail"].startswith(
             "scribble") for r in rows)),
        ("numbered entries nest, a roman-numbered part above its chapters",
         lambda: contents[1]["title"] == "I Introduction"
         and contents[1]["items"][0]["page"] == "intro"
         and contents[1]["items"][1]["title"] == "1 Getting Started"
         and contents[1]["items"][1]["items"][1]["page"] == "naming"
         and contents[2]["items"][1]["page"] == "tables"),
        ("the authors are read from Scribble's author line",
         lambda: project.get("authors") == ["Ann One", "Bo Two", "Cy Three"]),
        ("neither a heading's icon nor an \"up\" link is a title: the "
         "contents page is named for itself",
         lambda: contents[0]["title"] == "The Scribble Book"),
        ("chrome goes, the heading's anchor becomes an id the reader keeps",
         lambda: "navsettop" not in tables and "heading-anchor" not in tables
         and '<span id="(part._tables)"></span>' in tables),
        ("a resource from the MHTML is a file, and the page points at it",
         lambda: 'src="assets/pict.png"' in tables
         and os.path.exists(place(out, "assets", "pict.png"))),
        ("a link into another page keeps its fragment",
         lambda: 'href="naming.html#(part._naming)"' in tables),
        ("a REPL interaction isn't a table: its prompt, code, and result "
         "remain",
         lambda: "PyretReplInteraction" not in tables
         and "<pre>1 == 1</pre>" in tables and "<pre>true</pre>" in tables
         and "<pre>2 == 2</pre>" in tables),
        ("code a line a row is one <pre>; the contents, a link a row, a "
         "list; a derivation lined up at its equals signs, a layout table",
         lambda: "<pre>  b1 = box(7)\nb2 = b1</pre>" in tables
         and '<ul class="contents"><li><a class="toptoclink"' in tables
         and tables.count("<li>") == 2 and 'role="presentation"' in tables),
        ("a Racket block laid out a line a row is one <pre>, indentation "
         "kept",
         lambda: "<pre>(define x\n  1)</pre>" in tables),
        ("a section's own table of contents goes, a verbatim table is one "
         "<pre>",
         lambda: "2.1 One" not in tables and "2.2 Two" not in tables
         and "<pre>line one\nline two</pre>" in tables),
        ("a comparison stays a table, its language row the header",
         lambda: '<th scope="col">Python</th>' in tables
         and '<th scope="col">Pyret</th>' in tables
         and '<th scope="row">Python</th>' in tables),
        ("equations present only as MathJax's rendering are reported",
         lambda: any(r["Check"] == "math-lost" and r["Where"] == "tables.html"
                     for r in rows)),
    ]


def case_parsers(work):
    import htmlparse as hp
    markup = "<p>a<wbr>b</p><p>c</p>"
    checks = []
    try:
        import html5lib  # noqa: F401
        hp.require("html5lib")
        tree = hp.parse(markup)
        checks.append(("html5lib: <wbr> is void, the paragraphs are siblings",
                       lambda: [hp.local(e.tag) for e in tree.iter()
                                if hp.local(e.tag) == "p"] == ["p", "p"]
                       and not any(hp.local(c.tag) == "p" for e in tree.iter()
                                   if hp.local(e.tag) == "wbr" for c in e)))
    except ImportError:
        print("  skip  html5lib not installed")
    try:
        import lxml.html  # noqa: F401
        stderr = io.StringIO()
        saved, sys.stderr = sys.stderr, stderr
        try:
            hp._WARNED = False
            hp.require("lxml")
            hp.require("lxml")
        finally:
            sys.stderr = saved
        checks.append(("falling back to lxml says so, once",
                       lambda: stderr.getvalue().count("html5lib isn't "
                                                       "installed") == 1))
    except ImportError:
        print("  skip  lxml not installed")
    finally:
        import importlib
        importlib.reload(hp)
    return checks


def warc_record(url, http, body, chunked=False, gzipped=False):
    import gzip as gz
    headers = "HTTP/1.1 " + http + "\r\n"
    if gzipped:
        body = gz.compress(body)
        headers += "Content-Encoding: gzip\r\n"
    if chunked:
        half = len(body) // 2
        body = b"".join(b"%x\r\n" % len(c) + c + b"\r\n"
                        for c in (body[:half], body[half:])) + b"0\r\n\r\n"
        headers += "Transfer-Encoding: chunked\r\n"
    block = (headers + "\r\n").encode() + body
    record = (f"WARC/1.1\r\nWARC-Type: response\r\nWARC-Target-URI: {url}"
              f"\r\nContent-Length: {len(block)}\r\n\r\n").encode() + block \
        + b"\r\n\r\n"
    return gz.compress(record)


def case_warc(work):
    os.makedirs(work)
    page = """<html><head><title>{t} | Archived</title>
<script src="https://cdn.example.org/mathjax/MathJax.js"></script></head><body>
<nav><ul><li><a href="/book/one.html">Home</a></li><li><a href="/book/two.html">
Two</a></li><li><a href="/book/three.html">Three</a></li></ul></nav>
<main><h1>{t}</h1><p><a href="/book/old.html#here">moved</a>
<img src="/book/pic.png" alt="p"></p>
<p>Suppose \\(k^2\\) nodes, so \\[E = mc^2\\] holds.</p>
<pre>print("\\(not math\\)")</pre>
</main></body></html>"""
    records = [
        warc_record(SITE + "book/one.html", "200 OK\r\nContent-Type: text/html",
                    page.format(t="One").encode()),
        warc_record(SITE + "book/two.html", "200 OK\r\nContent-Type: text/html; "
                    "charset=utf-8", page.format(t="Two").encode(),
                    chunked=True, gzipped=True),
        warc_record(SITE + "book/three.html", "200 OK\r\nContent-Type: text/html",
                    page.format(t="Three").encode(), gzipped=True),
        warc_record(SITE + "book/old.html", "301 Moved\r\nLocation: /book/three.html",
                    b""),
        warc_record(SITE + "book/pic.png", "200 OK\r\nContent-Type: image/png",
                    PNG, chunked=True),
    ]
    warc = os.path.join(work, "crawl.warc.gz")
    with open(warc, "wb") as fh:
        fh.write(b"".join(records))
    wacz = os.path.join(work, "crawl.wacz")
    import zipfile
    with zipfile.ZipFile(wacz, "w") as z:
        z.write(warc, "archive/data.warc.gz")
        z.writestr("datapackage.json", "{}")
    out, out2 = os.path.join(work, "book"), os.path.join(work, "book2")
    out3 = os.path.join(work, "book3")
    result = unpack([warc], out)
    unpack([wacz], out2)
    odd = os.path.join(work, "crawl_warc.gz")          # as an upload renames it
    shutil.copy(warc, odd)
    renamed = unpack([odd], out3)
    two = read(out, "two.html") if os.path.exists(place(out, "two.html")) \
        else ""
    return [
        ("a WARC's HTML responses are the pages, gzipped per record, "
         "chunked, and content-encoded",
         lambda: result.returncode == 0 and sorted(
             n for n in os.listdir(place(out)) if n.endswith(".html"))
         == ["one.html", "three.html", "two.html"] and "<h1>Two</h1>" in two),
        ("a link to a URL that redirected goes where the redirect went",
         lambda: 'href="three.html#here"' in two),
        ("a resource is its response's body",
         lambda: open(place(out, "assets", "pic.png"), "rb").read()
         == PNG),
        ("the menu gives the order, and \"Home\" is a title like any other",
         lambda: "page: one" in read(out, "project.yaml")
         and read(out, "project.yaml").index("page: two")
         < read(out, "project.yaml").index("page: three")
         and 'title: "Home"' in read(out, "project.yaml")),
        ("MathJax's delimiters become math the run reads, display and "
         "inline, and code keeps its backslashes",
         lambda: '<script type="math/tex">k^2</script>' in two
         and '<script type="math/tex; mode=display">E = mc^2</script>' in two
         and '\\(not math\\)' in two
         and any(r["Check"] == "mathjax-tex" for r in report(out))),
        ("a WARC named anything is still a WARC",
         lambda: renamed.returncode == 0 and os.path.exists(
             place(out3, "one.html"))),
        ("a WACZ holding the same WARC gives the same pages",
         lambda: all(read(out, n) == read(out2, n)
                     for n in ("one.html", "two.html", "three.html"))),
    ]


def case_warc_limits(work):
    """A web archive held to the limits a zip is held to, counted as its
    records are read: the WARC's own gzip, a WACZ's, and a response's
    content no more than bags.MOST_RATIO times what they were compressed
    to past bags.RATIO_FROM, no more than bags.MOST_BYTES in all or
    bags.MOST_FILES responses, and no header line past
    sitesource.LONGEST_LINE. The limits are lowered for the test, the
    archives being a few kilobytes of plain text."""
    import gzip as gz
    import runpy
    import zipfile
    import bags
    import sitesource
    os.makedirs(work)
    text = b"<html><head><title>T</title></head><body><h1>T</h1><p>" \
        + b"plain text " * 6000 + b"</p></body></html>"

    def plain(url, http, body):
        block = ("HTTP/1.1 " + http + "\r\n\r\n").encode() + body
        return (f"WARC/1.1\r\nWARC-Type: response\r\nWARC-Target-URI: {url}"
                f"\r\nContent-Length: {len(block)}\r\n\r\n").encode() + block + b"\r\n\r\n"

    def write(name, data):
        path = os.path.join(work, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    page = SITE + "book/one.html"
    html = "200 OK\r\nContent-Type: text/html"
    expands = write("expands.warc.gz", warc_record(page, html, text))
    wacz = os.path.join(work, "expands.wacz")
    with zipfile.ZipFile(wacz, "w", zipfile.ZIP_STORED) as z:
        z.write(expands, "archive/data.warc.gz")
        z.writestr("datapackage.json", "{}")
    content = write("content.warc", plain(page, html + "\r\nContent-Encoding: gzip",
                                          gz.compress(text)))
    chunks = b"".join(b"1\r\n" + text[i:i + 1] + b"\r\n" for i in range(len(text)))
    chunked = write("chunked.warc", plain(page, html + "\r\nTransfer-Encoding: chunked",
                                          chunks + b"0\r\n\r\n"))
    many = write("many.warc", b"".join(plain(SITE + f"book/{n}.html", html, b"<p>x</p>")
                                       for n in range(3)))
    long_line = write("long.warc", b"WARC/1.1\r\nWARC-Type: response\r\nX-Long: "
                      + b"x" * 400 + b"\r\n\r\n")
    no_length = write("length.warc", b"WARC/1.1\r\nWARC-Type: response\r\n"
                      b"Content-Length: -5\r\n\r\n")
    # A gzipped WARC cut off halfway, as a download that stopped leaves one.
    whole_gzip = gz.compress(plain(page, html, b"<p>x</p>"))
    cut_short = write("cut.warc.gz", whole_gzip[:len(whole_gzip) // 2])

    def said(paths):
        try:
            sitesource.load(paths)
        except ValueError as exc:
            return f"{type(exc).__name__}: {exc}"
        return "read"

    def unpacked(path, out):
        # In this process, whose limits are lowered here, so without the
        # sandbox the unpacker would start itself again in, its warning of
        # that unheard.
        saved = sys.argv, sys.stderr, sys.stdout
        sys.argv = ["unpack-site.py", path, "-o", out, "--part", "book", "--no-sandbox"]
        sys.stderr = io.StringIO()
        try:
            runpy.run_path(os.path.join(BIN, "unpack-site.py"), run_name="__main__")
        except SystemExit as exc:
            return exc.code
        finally:
            sys.argv, sys.stderr, sys.stdout = saved
        return 0

    whole = sitesource.load([chunked])
    read_whole = [said([path]) for path in (expands, wacz, content)]
    limits = (bags.MOST_RATIO, bags.RATIO_FROM, bags.MOST_BYTES, bags.MOST_FILES,
              sitesource.LONGEST_LINE)
    try:
        bags.MOST_RATIO, bags.RATIO_FROM = 10, 1024
        ratio = [said([path]) for path in (expands, wacz, content)]
        stopped = unpacked(expands, os.path.join(work, "book"))
        bags.MOST_RATIO, bags.RATIO_FROM = limits[:2]
        bags.MOST_BYTES = 4096
        too_big = said([content])
        bags.MOST_BYTES = limits[2]
        bags.MOST_FILES = 2
        too_many = said([many])
        bags.MOST_FILES = limits[3]
        sitesource.LONGEST_LINE = 256
        too_long = said([long_line])
    finally:
        (bags.MOST_RATIO, bags.RATIO_FROM, bags.MOST_BYTES, bags.MOST_FILES,
         sitesource.LONGEST_LINE) = limits
    odd_length = said([no_length])
    cut = said([cut_short])
    cut_stopped = unpacked(cut_short, os.path.join(work, "cut-book"))
    return [
        ("within the limits, a gzipped WARC, a WACZ of it, and a response's gzipped content "
         "are read, and a response of a byte a chunk is read whole",
         lambda: read_whole == ["read"] * 3
         and any(text.decode() in page.text for page in whole.pages.values())),
        ("a WARC whose gzip expands more than the ratio stops the reading, named, and so "
         "does a WACZ's member and a response's content-encoded body",
         lambda: ratio[0] == "TooMuch: expands.warc.gz expands more than 10 times"
         and ratio[1] == "TooMuch: expands.wacz's archive/data.warc.gz expands more than "
         "10 times"
         and ratio[2] == f"TooMuch: content.warc holds a response for {page} whose "
         "content expands more than 10 times"),
        ("unpack-site.py stops on it as on a zip over the limits, and unpacks nothing",
         lambda: stopped == "expands.warc.gz expands more than 10 times, more than an "
         "unpacker takes. Nothing was unpacked."
         and not os.path.exists(os.path.join(work, "book"))),
        ("more bytes in all than the limit, or more responses, stop it too",
         lambda: too_big.startswith("TooMuch: content.warc holds more than ")
         and too_many == "TooMuch: many.warc holds more than 2 files"),
        ("a header line past the longest, and a Content-Length that isn't a count, aren't "
         "a WARC's",
         lambda: too_long == "Unreadable: long.warc can't be read as a web archive: not a "
         "WARC record: a line longer than 256 bytes"
         and odd_length == "Unreadable: length.warc can't be read as a web archive: not a "
         "WARC record: a Content-Length of '-5'"),
        ("a gzipped WARC cut short can't be read, named, and unpack-site.py stops on it "
         "with nothing unpacked, where it had ended in a traceback",
         lambda: cut.startswith("Unreadable: cut.warc.gz can't be read as a web archive: ")
         and cut_stopped.startswith("cut.warc.gz can't be read as a web archive: ")
         and cut_stopped.endswith(". Nothing was unpacked.")
         and not os.path.exists(os.path.join(work, "cut-book"))),
    ]


def warc_revisit(url, http, refers=None):
    import gzip as gz
    block = ("HTTP/1.1 " + http + "\r\n\r\n").encode()
    record = (f"WARC/1.1\r\nWARC-Type: revisit\r\nWARC-Target-URI: {url}\r\n"
              + (f"WARC-Refers-To-Target-URI: {refers}\r\n" if refers else "")
              + f"Content-Length: {len(block)}\r\n\r\n").encode() + block \
        + b"\r\n\r\n"
    return gz.compress(record)


LESSON = "https://oer.example.org/courseware/lesson/7/student/70"


def case_browser_archive(work):
    """A browser's archive of a lesson whose sections are fetched as JSON,
    in the shape ArchiveWeb.page recorded OER Commons."""
    import json
    import zipfile
    os.makedirs(work)
    menu = ('<ul class="task-slide-dropdown-ct">'
            + "".join(f'<li><a href="?section={n}">{t}</a></li>' for n, t in
                      ((0, "Title"), (1, "1 - Speaking"), (2, "2 - Writing"),
                       (3, "View all as one page"))) + "</ul>")
    controls = f'<div class="lesson-task-slides-controls">{menu}</div>'
    base = f"""<html><head><title>Talk | Example Commons</title>
<meta property="og:title" content="Talk">
<meta property="og:site_name" content="Example Commons"></head><body>
<nav>site menu</nav><div class="js-courseware-ct">{controls}
<div class="text-center"><img src="/cover.png" alt="Talk"></div>{controls}
</div></body></html>"""

    def section(n, title, extra=""):
        return json.dumps({"status": "success", "template": (
            f'<div class="js-courseware-ct">{controls}<article '
            f'class="lesson-task-slide"><h2 class="lesson-task-title">{title}'
            f'</h2><p>Section {n}. {extra}</p></article>{controls}</div>')})
    records = [
        warc_record("https://accounts.example.com/relay", "200 OK\r\n"
                    "Content-Type: text/html", b"<html><body>relay</body></html>"),
        warc_record(LESSON, "200 OK\r\nContent-Type: text/html", base.encode()),
        warc_record(LESSON + "?section=1", "200 OK\r\nContent-Type: "
                    "application/json", section(1, "Speaking",
                    '<img src="https://oer.example.org/editor/images/9" alt="A '
                    'podium">').encode()),
        warc_record(LESSON + "?section=2", "200 OK\r\nContent-Type: "
                    "application/json", section(2, "Writing",
                    '<iframe src="https://video.example.com/embed/abc" '
                    'title="A talk"></iframe><h3>&nbsp;</h3>').encode()),
        warc_record("https://video.example.com/embed/abc", "200 OK\r\n"
                    "Content-Type: text/html", b"<html><body>player</body></html>"),
        warc_record("https://oer.example.org/oembed/client?url=x", "200 OK\r\n"
                    "Content-Type: application/json",
                    json.dumps({"html": "<iframe src='x'></iframe>"}).encode()),
        warc_revisit("https://oer.example.org/editor/images/9",
                     "302 Found\r\nLocation: https://img.example.org/podium.png"),
        warc_record("https://img.example.org/podium.png", "200 OK\r\n"
                    "Content-Type: image/png", PNG),
    ]
    wacz = os.path.join(work, "session.wacz")
    with zipfile.ZipFile(wacz, "w") as z:
        z.writestr("archive/data.warc.gz", b"".join(records))
        z.writestr("pages/pages.jsonl", '{"format": "json-pages-1.0"}\n'
                   + json.dumps({"url": LESSON, "title": "Talk"}) + "\n")
        z.writestr("datapackage.json", "{}")
    out = os.path.join(work, "book")
    result = unpack([wacz], out)
    import yaml
    project = yaml.safe_load(read(out, "project.yaml"))["project"] \
        if os.path.exists(place(out, "project.yaml")) else {}
    one = read(out, "section-1.html") if os.path.exists(
        place(out, "section-1.html")) else ""
    rows = report(out) if os.path.exists(
        place(out, "unpack-report.csv")) else []
    return [
        ("the book is the site the archive says was recorded, not the first "
         "HTML fetched",
         lambda: result.returncode == 0 and sorted(
             n for n in os.listdir(place(out)) if n.endswith(".html"))
         == ["section-0.html", "section-1.html", "section-2.html"]),
        ("sections fetched as JSON are pages; an oEmbed answer isn't",
         lambda: "Section 1." in one and not any(
             "oembed" in n for n in os.listdir(place(out)))),
        ("the lesson's own menu gives the order, and names the lesson page "
         "section-0",
         lambda: [c["page"] for c in project["contents"]]
         == ["section-0", "section-1", "section-2"]),
        ("OER Commons is recognized: the chapter is the content, its heading "
         "the page's h1, the controls gone",
         lambda: any(r["Check"] == "profile" and r["Detail"].startswith(
             "oercommons") for r in rows)
         and "<h1" in one and "task-slide-dropdown" not in one),
        ("an image reached through a redirect stored as a revisit is held",
         lambda: 'src="assets/podium.png"' in one),
        ("a frame keeps pointing at what it shows, though the archive holds "
         "a copy",
         lambda: 'src="https://video.example.com/embed/abc"'
         in read(out, "section-2.html") and not any(
             "video.example.com" in r["Detail"] for r in rows)),
        ("the book's title is og:title, and the site's name leaves a page's",
         lambda: project.get("title") == "Talk"
         and "<title>Talk</title>" in read(out, "section-0.html")),
    ]


def apps_script_wrapper(user_html, raw=None):
    """A Google Apps Script web app's page as script.google.com serves it:
    the author's HTML in the JSON handed to goog.script.init, written as a
    JavaScript string the way Google writes it (markup as \\x escapes,
    backslashes doubled, every slash escaped), with characters beyond
    ASCII as \\u escapes, a pair of them for an emoji."""
    import json
    config = json.dumps({"functionNames": ["doGet"], "userHtml": user_html,
                         "ncc": "{}"}, ensure_ascii=False)
    out = []
    for ch in config:
        if ch == "\\":
            out.append("\\\\")
        elif ch in '"<>=&{}[]\'':
            out.append("\\x%02x" % ord(ch))
        elif ch == "/":
            out.append("\\/")
        elif ord(ch) > 0x7f:
            units = ch.encode("utf-16-be")
            out += ["\\u" + units[i:i + 2].hex() for i in range(0, len(units), 2)]
        else:
            out.append(ch)
    literal = raw if raw is not None else "".join(out)
    return ('<!doctype html><html><head><title>Lesson | Apps</title></head><body>'
            '<table id="warning-bar-table"><tr><td><iframe id="sandboxFrame" '
            'title="Lesson"></iframe></td></tr></table><script nonce="n">\n'
            "(function() {\nvar el = document.getElementById('sandboxFrame');\n"
            'el.onload = function() {\ngoog.script.init("' + literal + '", "", '
            "undefined, true, false, false, null);\n};\n}());</script></body></html>")


def case_apps_script(work):
    """A browser's archive of a Google Apps Script web app's pages, whose
    content is the author's HTML inside each wrapper."""
    import json
    import zipfile
    import sitesource
    os.makedirs(work)
    app = "https://script.google.com/macros/s/AKfy_test-1/exec"
    one = ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
           "<title>First Lesson | A Course</title></head><body><main>"
           '<h1 style="color:#122B54">First Lesson</h1><p>Caf\u00e9 \u2014 '
           '"quoted" \U0001F600 a\\b</p><p><a href="https://example.org/x?a=1&amp;b=2">'
           'a link</a></p><p>This work is licensed under a Creative Commons '
           'Attribution 4.0 International License.</p></main></body></html>')
    two = one.replace("First Lesson", "Second Lesson")
    pages = [app + "?page=one", app + "?page=two", app + "?page=broken"]
    records = [
        warc_record(pages[0], "200 OK\r\nContent-Type: text/html; charset=utf-8",
                    apps_script_wrapper(one).encode()),
        warc_record(pages[1], "200 OK\r\nContent-Type: text/html; charset=utf-8",
                    apps_script_wrapper(two).encode()),
        # A wrapper whose string isn't JSON: the wrapper is kept, and said.
        warc_record(pages[2], "200 OK\r\nContent-Type: text/html; charset=utf-8",
                    apps_script_wrapper("", raw="\\x7bnot json").encode()),
        # The same call on another host is left as it is.
        warc_record("https://script.google.com.example.org/macros/s/x/exec",
                    "200 OK\r\nContent-Type: text/html",
                    apps_script_wrapper(one).encode()),
    ]
    wacz = os.path.join(work, "app.wacz")
    with zipfile.ZipFile(wacz, "w") as z:
        z.writestr("archive/data.warc.gz", b"".join(records))
        z.writestr("pages/pages.jsonl", '{"format": "json-pages-1.0"}\n'
                   + "".join(json.dumps({"url": u}) + "\n" for u in pages))
    out = os.path.join(work, "out")
    result = unpack([wacz], out)
    first = read(out, "page-one.html") if os.path.exists(
        place(out, "page-one.html")) else ""
    broken = read(out, "page-broken.html") if os.path.exists(
        place(out, "page-broken.html")) else ""
    rows = report(out) if os.path.exists(place(out, "unpack-report.csv")) else []
    return [
        ("each page is the author's HTML, not Google's empty frame",
         lambda: result.returncode == 0 and "<h1" in first
         and "sandboxFrame" not in first
         and "Second Lesson" in read(out, "page-two.html")),
        ("its escapes are read as Google's script reads them: markup, quotes, a "
         "backslash, an accented letter, a dash, and an emoji written as a pair",
         lambda: "Caf\u00e9 \u2014 \"quoted\" \U0001F600 a\\b" in first
         and 'href="https://example.org/x?a=1&amp;b=2"' in first),
        ("the page keeps its own notice and title",
         lambda: "Creative Commons" in first
         and "<title>First Lesson | A Course</title>" in first),
        ("each page read so is in the report",
         lambda: sorted(r["Where"] for r in rows if r["Check"] == "apps-script")
         == ["page-one.html", "page-two.html"]),
        ("a wrapper whose string can't be read stays the wrapper, and is reported",
         lambda: "sandboxFrame" in broken and any(
             r["Check"] == "apps-script-unread" and r["Where"] == pages[2]
             for r in rows)),
        ("only script.google.com's pages are read so",
         lambda: sitesource.apps_script_page(
             "https://script.google.com.example.org/macros/s/x/exec",
             apps_script_wrapper(one)) is None
         and sitesource.apps_script_page(app, "<html>no call</html>") is None),
        ("half of a surrogate pair alone becomes U+FFFD, not a page that can't be "
         "written",
         lambda: sitesource.apps_script_page(app, apps_script_wrapper(
             "", raw="\\x7b\\x22userHtml\\x22:\\x22a\\ud800b\\x22\\x7d"))
         == "a\ufffdb"),
    ]


def warc_request(url, headers):
    import gzip as gz
    block = (f"GET {urlsplit(url).path or '/'} HTTP/1.1\r\nHost: {urlsplit(url).netloc}"
             f"\r\n{headers}\r\n\r\n").encode()
    record = (f"WARC/1.1\r\nWARC-Type: request\r\nWARC-Target-URI: {url}\r\n"
              f"Content-Length: {len(block)}\r\n\r\n").encode() + block + b"\r\n\r\n"
    return gz.compress(record)


# Dummy values standing for a recording browser's sign-ins: each must stay
# out of everything the unpacker writes and says.
DUMMIES = ("dummycookie123", "dummybearer456", "dummyset789", "dummyaccess000",
           "dummyfragment111", "dummyquery222")


def case_held_sign_ins(work):
    """A browser's archive holding its maker's cookies and tokens, as
    ArchiveWeb.page records them: counted by host, said, never copied."""
    import json
    import zipfile
    os.makedirs(work)
    page = (b"<html><head><title>One</title></head><body><main><h1>One</h1>"
            b"<p>Words.</p></main></body></html>")
    records = [
        warc_request(SITE + "book/one.html", "Cookie: SID=dummycookie123\r\n"
                     "Authorization: Bearer dummybearer456"),
        warc_record(SITE + "book/one.html", "200 OK\r\nContent-Type: text/html\r\n"
                    "Set-Cookie: s=dummyset789; Secure\r\n"
                    "x-wabac-preset-cookie: SID=dummycookie123", page),
        warc_request("https://accounts.example.com/o/token", "Cookie: G=dummycookie123"),
        warc_record("https://accounts.example.com/o/token", "200 OK\r\nContent-Type: "
                    "application/json", json.dumps({"access_token": "dummyaccess000",
                                                    "expires_in": 1200}).encode()),
        warc_revisit("https://accounts.example.com/o/auth",
                     "302 Found\r\nLocation: https://app.example.net/cb"
                     "#access_token=dummyfragment111"),
        warc_record("https://api.example.net/me?access_token=dummyquery222",
                    "200 OK\r\nContent-Type: text/plain", b"me"),
    ]
    wacz = os.path.join(work, "session.wacz")
    with zipfile.ZipFile(wacz, "w") as z:
        z.writestr("archive/data.warc.gz", b"".join(records))
        z.writestr("pages/pages.jsonl", '{"format": "json-pages-1.0"}\n'
                   + json.dumps({"url": SITE + "book/one.html", "title": "One"}) + "\n")
        z.writestr("datapackage.json", "{}")
    clean = os.path.join(work, "clean.warc.gz")
    with open(clean, "wb") as fh:
        fh.write(warc_record(SITE + "book/one.html", "200 OK\r\nContent-Type: text/html",
                             page))
    out, plain = os.path.join(work, "book"), os.path.join(work, "plain")
    whole = os.path.join(work, "whole")
    result, quiet = unpack([wacz], out), unpack([clean], plain)
    kept = unpack([wacz], whole, "--whole-archive")
    rows = report(out) if os.path.exists(place(out, "unpack-report.csv")) else []
    held = {r["Check"]: r["Detail"] for r in rows}
    written = []
    for top, _, files in os.walk(out):
        for name in files:
            path = os.path.join(top, name)
            if zipfile.is_zipfile(path):
                # A WACZ, read as what its members hold.
                with zipfile.ZipFile(path) as z:
                    data = b"".join(gunzip(z.read(n)) if n.endswith(".gz") else z.read(n)
                                    for n in z.namelist())
            else:
                with open(path, "rb") as fh:
                    data = fh.read()
            written.append(gunzip(data) if name.endswith(".gz") else data)
    said = result.stdout + result.stderr
    return [
        ("the archive is unpacked as one without them is",
         lambda: result.returncode == 0 and "<h1>One</h1>" in read(out, "one.html")),
        ("unpack-report.csv counts the cookies and the tokens, each kind, by host",
         lambda: held.get("cookies-held") == (
             "2 request(s) sending cookies, 1 response(s) carrying the browser's cookies "
             "for replay, 1 response(s) setting cookies; hosts: accounts.example.com, "
             + urlsplit(SITE).hostname)
         and held.get("tokens-held") == (
             "1 request(s) with an authorization header, 3 response(s) or address(es) "
             "holding a token; hosts: accounts.example.com, api.example.net, "
             + urlsplit(SITE).hostname)),
        ("the unpacker warns, naming the archive, the counts, the hosts, and the copy in "
         "upstream/ that holds none of them",
         lambda: "WARNING: session.wacz holds the cookies or tokens of the browser that "
         "recorded it" in said and "for 3 host(s) (accounts.example.com, "
         "api.example.net, " in said
         and "The project's copy, upstream/session.warc.gz, holds none of them, nor the "
         "requests the browser sent: keep session.wacz itself to yourself" in said),
        ("no value reaches what it says, its report, the sources, the settings, or the "
         "copy in upstream/",
         lambda: written and not any(d in said for d in DUMMIES)
         and not any(d.encode() in data for d in DUMMIES for data in written)),
        ("upstream/ holds that copy alone, named as the part's from, and the report says "
         "what it left out",
         lambda: os.listdir(os.path.join(out, "upstream")) == ["session.warc.gz"]
         and 'file: "upstream/session.warc.gz"' in read(out, "project.yaml")
         and "its 1 response and revisit record(s) alone, 1 of them without their cookie "
         "headers; left out: 2 request record(s), 3 record(s) holding a token, 0 other "
         "record(s)" in held.get("upstream-copy", "")),
        ("with --whole-archive the copy in upstream/ is the archive byte for byte, and the "
         "warning says it holds them too",
         lambda: kept.returncode == 0
         and open(os.path.join(whole, "upstream", "session.wacz"), "rb").read()
         == open(wacz, "rb").read()
         and "The part is unpacked from upstream/session.wacz, which holds them too"
         in kept.stderr),
        ("an archive without them is unpacked with no warning and no such row",
         lambda: quiet.returncode == 0 and "WARNING" not in quiet.stdout + quiet.stderr
         and not any(r["Check"].endswith("-held") for r in report(plain))),
    ]


def gunzip(data):
    """Every member of gzipped data, as gzip.decompress reads them."""
    import gzip as gz
    return gz.decompress(data)


def gzip_members(data):
    """How many gzip members data is."""
    import zlib
    count = 0
    while data:
        inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
        inflater.decompress(data)
        data = inflater.unused_data
        count += 1
    return count


def warc_raw(kind, url, block, *headers):
    """A record of any kind, its WARC headers given, gzipped alone."""
    import gzip as gz
    record = (f"WARC/1.1\r\nWARC-Type: {kind}\r\n"
              + (f"WARC-Target-URI: {url}\r\n" if url else "")
              + "".join(h + "\r\n" for h in headers)
              + f"Content-Length: {len(block)}\r\n\r\n").encode() + block + b"\r\n\r\n"
    return gz.compress(record)


def warc_parts(data):
    """[(WARC headers {name: value}, block)] of a WARC's records."""
    data, records = gunzip(data), []
    while data.strip():
        data = data.lstrip(b"\r\n")
        head, _, data = data.partition(b"\r\n\r\n")
        fields = {}
        for line in head.split(b"\r\n")[1:]:
            name, _, value = line.decode().partition(":")
            fields[name.strip().lower()] = value.strip()
        length = int(fields["content-length"])
        records.append((fields, data[:length]))
        data = data[length:]
    return records


# Dummy values standing for what a browser's archive can hold of the
# person and the machine that recorded it.
CUT_DUMMIES = DUMMIES + ("dummyoperator444", "dummyhost555", "dummypassword666",
                         "dummyrefresh777", "dummypreset888")


def case_cut_down_copy(work):
    """The copy of a browser's archive that the project's upstream/ is
    given: its responses and revisits alone, without what the recording
    browser's sign-ins can be in, the same sources made from it as from
    the archive, and the same copy each time."""
    import hashlib
    import json
    import zipfile
    os.makedirs(work)
    page = ("<html><head><title>{t}</title></head><body><nav><ul>"
            '<li><a href="/book/one.html">One</a></li><li><a href="/book/two.html">Two'
            '</a></li></ul></nav><main><h1>{t}</h1><p>Words <img src="/book/pic.png" '
            'alt="p"></p></main></body></html>')
    one = page.format(t="One").encode()
    cooked = ("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
              "Set-Cookie: s=dummyset789; Secure;\r\n Path=/\r\n"
              "x-wabac-preset-cookie: SID=dummypreset888\r\nContent-Encoding: gzip\r\n"
              "\r\n").encode()
    import gzip as gz
    one_body = gz.compress(one, mtime=0)
    png_block = b"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\n\r\n" + PNG
    dated = "WARC-Date: 2026-12-04T10:00:00Z"
    records = [
        warc_raw("warcinfo", None, b"software: Example\r\noperator: dummyoperator444\r\n"
                 b"hostname: dummyhost555\r\n", dated, "WARC-Record-ID: <urn:uuid:1>",
                 "Content-Type: application/warc-fields"),
        warc_record("https://accounts.example.com/relay", "200 OK\r\nContent-Type: "
                    "text/html", b"<html><body>relay</body></html>"),
        warc_request(SITE + "book/one.html", "Cookie: SID=dummycookie123"),
        warc_raw("request", "https://accounts.example.com/signin",
                 b"POST /signin HTTP/1.1\r\nHost: accounts.example.com\r\nContent-Type: "
                 b"application/x-www-form-urlencoded\r\n\r\nuser=me&password="
                 b"dummypassword666", dated),
        warc_raw("response", SITE + "book/one.html", cooked + one_body, dated,
                 "WARC-Record-ID: <urn:uuid:2>", "WARC-Concurrent-To: <urn:uuid:3>",
                 "WARC-Warcinfo-ID: <urn:uuid:1>",
                 "WARC-Payload-Digest: sha256:" + hashlib.sha256(one_body).hexdigest(),
                 "WARC-JSON-Metadata: {\"note\": \"dummyoperator444\"}",
                 "Content-Type: application/http; msgtype=response"),
        warc_raw("response", SITE + "book/pic.png", png_block, dated,
                 "WARC-Block-Digest: sha256:" + hashlib.sha256(png_block).hexdigest()),
        warc_record(SITE + "book/two.html", "200 OK\r\nContent-Type: text/html",
                    page.format(t="Two").encode(), chunked=True),
        warc_revisit(SITE + "book/old.html", "301 Moved\r\nLocation: /book/two.html"),
        warc_record("https://accounts.example.com/o/token", "200 OK\r\nContent-Type: "
                    "application/json; charset=utf-8",
                    json.dumps({"refresh_token": "dummyrefresh777"}).encode(), gzipped=True),
        warc_raw("metadata", SITE + "book/one.html", b"outlink: dummyhost555\r\n", dated),
        warc_raw("resource", "urn:pageinfo:" + SITE + "book/one.html",
                 b'{"ip": "dummyhost555"}', dated),
        warc_record("urn:text:" + SITE + "book/one.html", "200 OK\r\nContent-Type: "
                    "text/plain", b"dummyoperator444"),
    ]
    wacz = os.path.join(work, "session.wacz")
    with zipfile.ZipFile(wacz, "w") as z:
        z.writestr("archive/data.warc.gz", b"".join(records))
        z.writestr("pages/pages.jsonl", '{"format": "json-pages-1.0"}\n'
                   + json.dumps({"url": SITE + "book/one.html", "title": "One"}) + "\n"
                   + json.dumps({"url": "https://api.example.net/me?access_token="
                                        "dummyquery222"}) + "\n"
                   + json.dumps({"url": SITE + "book/two.html"}) + "\n")
        z.writestr("datapackage.json", "{}")
    out, whole = os.path.join(work, "book"), os.path.join(work, "whole")
    twice, again = os.path.join(work, "twice"), os.path.join(work, "again")
    result = unpack([wacz], out)
    unpack([wacz], whole, "--whole-archive")
    unpack([wacz], twice)
    copied = os.path.join(out, "upstream", "session.warc.gz")
    data = open(copied, "rb").read() if os.path.exists(copied) else b""
    # The copy given again, from outside a project: the same sources.
    shutil.copy(copied, os.path.join(work, "copy.warc.gz"))
    unpack([os.path.join(work, "copy.warc.gz")], again, "--whole-archive")
    # Unpacking again into the project, its sources taken out, finds the
    # copy it would write there already.
    shutil.rmtree(place(twice))
    redone = unpack([wacz], twice)
    parts = warc_parts(data) if data else []
    info = parts[0] if parts else ({}, b"")
    original = {fields.get("warc-target-uri"): block
                for fields, block in warc_parts(b"".join(records))
                if fields["warc-type"] in ("response", "revisit")}

    def sources(project):
        found = {}
        for top, _, files in os.walk(place(project)):
            for name in files:
                path = os.path.join(top, name)
                with open(path, "rb") as fh:
                    found[os.path.relpath(path, place(project))] = fh.read()
        return found

    def payload(block):
        return block.partition(b"\r\n\r\n")[2]
    text = gunzip(data) if data else b""
    return [
        ("the archive is unpacked from the copy, and upstream/ holds it alone",
         lambda: result.returncode == 0
         and os.listdir(os.path.join(out, "upstream")) == ["session.warc.gz"]
         or fail(result.stderr[-600:])),
        ("the copy holds its own warcinfo record, then the http(s) responses and revisits "
         "alone, each its own gzip member",
         lambda: [(f["warc-type"], f.get("warc-target-uri")) for f, _ in parts] == [
             ("warcinfo", None), ("response", "https://accounts.example.com/relay"),
             ("response", SITE + "book/one.html"), ("response", SITE + "book/pic.png"),
             ("response", SITE + "book/two.html"), ("revisit", SITE + "book/old.html")]
         and gzip_members(data) == len(parts)),
        ("its warcinfo record names the archive, its size, and its SHA-256, and the pages "
         "the WACZ says were recorded, but the one whose address holds a token",
         lambda: ("A copy of session.wacz (%d bytes, SHA-256 %s)" % (
             os.path.getsize(wacz), hashlib.sha256(open(wacz, "rb").read()).hexdigest()))
         .encode() in info[1]
         and [line for line in info[1].split(b"\r\n") if line.startswith(b"recorded-page")]
         == [b"recorded-page: " + (SITE + p).encode()
             for p in ("book/one.html", "book/two.html")]
         and info[0].get("warc-date") == "2026-12-04T10:00:00Z"),
        ("none of what the archive holds of its maker is in the copy: no request, no "
         "cookie header, no token, no other record, no header the standard doesn't name",
         lambda: text and not any(d.encode() in text for d in CUT_DUMMIES)
         and b"set-cookie" not in text.lower() and b"x-wabac" not in text.lower()
         and b"WARC-Concurrent-To" not in text and b"WARC-JSON-Metadata" not in text),
        ("a response without its cookie headers keeps its payload byte for byte, its "
         "payload digest, and the rest of its head; its length and block digest are "
         "its own anew",
         lambda: [(f, b) for f, b in parts if f.get("warc-target-uri") == SITE
                  + "book/one.html"] and all(
             payload(b) == one_body
             and b.startswith(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; "
                              b"charset=utf-8\r\nContent-Encoding: gzip\r\n\r\n")
             and f["warc-payload-digest"] == "sha256:" + hashlib.sha256(one_body).hexdigest()
             and int(f["content-length"]) == len(b)
             and f["warc-block-digest"] == "sha256:" + hashlib.sha256(b).hexdigest()
             and f["warc-warcinfo-id"] == info[0]["warc-record-id"]
             for f, b in parts if f.get("warc-target-uri") == SITE + "book/one.html")),
        ("a record with nothing taken off is copied as it was, its block digest kept",
         lambda: all(b == original[f["warc-target-uri"]] for f, b in parts[1:]
                     if f["warc-target-uri"] != SITE + "book/one.html")
         and len(parts) == 6
         and [f.get("warc-block-digest") for f, _ in parts
              if f.get("warc-target-uri") == SITE + "book/pic.png"]
         == ["sha256:" + hashlib.sha256(png_block).hexdigest()]
         if parts else False),
        ("the sources made from the copy are those made from the archive whole, and from "
         "the copy given again: the book's site still the one the WACZ names",
         lambda: sources(out) and sources(out) == sources(whole) == sources(again)
         and sorted(n for n in sources(out) if n.endswith(".html"))
         == ["one.html", "two.html"]),
        ("the same archive gives the same copy, byte for byte, and unpacking again takes "
         "the copy already there",
         lambda: data == open(os.path.join(twice, "upstream", "session.warc.gz"), "rb")
         .read() and redone.returncode == 0
         and "session.warc.gz written to" not in redone.stdout
         or fail(redone.stdout[-300:] + redone.stderr[-300:])),
        ("a copy already there that isn't this one stops the unpacking, naming the archive",
         lambda: cut_refused(work, wacz)),
    ]


def cut_refused(work, wacz):
    other = os.path.join(work, "other")
    os.makedirs(os.path.join(other, "upstream"))
    with open(os.path.join(other, "upstream", "session.warc.gz"), "wb") as fh:
        fh.write(b"something else")
    refused = unpack([wacz], other)
    return refused.returncode != 0 and (
        "upstream/session.warc.gz is there already and isn't the copy of "
        in refused.stderr and "session.wacz unpacking writes there" in refused.stderr
        and "Nothing was unpacked." in refused.stderr) \
        and open(os.path.join(other, "upstream", "session.warc.gz"), "rb").read() \
        == b"something else"


# Dummy cookie values a site's own pages, data, and script repeat, as
# LibreTexts' pages do their session's id: each of twelve or more letters
# and digits in a row, and two short ones that aren't looked for.
SESSION, SET_VALUE = "dummysession0123456789", "dummysetcookie4567890"


def case_cookie_in_content(work):
    """A cookie's value that a site's pages, data, and script repeat in
    their content: counted in the copy upstream/ is given and kept, and
    with --blank-cookies overwritten with x's, the content written as
    decoded and a revisit of it given its new digest."""
    import gzip as gz
    import hashlib
    import json
    import zipfile
    import sitesource
    os.makedirs(work)
    page = ('<html><head><title>One</title><script>var cfg = {"sessionId":"%s",'
            '"theme":"darkmode"};</script></head><body class="darkmode"><main><h1>One</h1>'
            '<p>Words.</p></main></body></html>' % SESSION).encode()
    page_body = gz.compress(page, mtime=0)
    page_digest = "sha256:" + hashlib.sha256(page_body).hexdigest()
    revisit_head = (b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                    b"Content-Encoding: gzip\r\nContent-Length: %d\r\n\r\n" % len(page_body))
    head = ("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
            f"Set-Cookie: auth={SET_VALUE}; Path=/; Secure\r\n"
            f"x-wabac-preset-cookie: dekisession={SESSION}; lang=en\r\n"
            "Content-Encoding: gzip\r\n\r\n").encode()
    picture = PNG + SESSION.encode()
    records = [
        warc_request(SITE + "book/one.html",
                     f"Cookie: dekisession={SESSION}; lang=en; theme=darkmode"),
        warc_raw("response", SITE + "book/one.html", head + page_body,
                 "WARC-Record-ID: <urn:uuid:11>", "WARC-Payload-Digest: " + page_digest),
        warc_record(SITE + "book/two.html", "200 OK\r\nContent-Type: text/html",
                    b"<html><head><title>Two</title></head><body><main><h1>Two</h1>"
                    b"<p>More words.</p></main></body></html>", chunked=True),
        warc_record(SITE + "book/cfg.json", "200 OK\r\nContent-Type: application/json",
                    json.dumps({"user": {"auth": SET_VALUE}}).encode()),
        warc_record(SITE + "book/app.js", "200 OK\r\nContent-Type: application/javascript",
                    f'var s = "{SESSION}";'.encode(), gzipped=True),
        warc_record(SITE + "book/pic.png", "200 OK\r\nContent-Type: image/png", picture),
        warc_record(SITE + "book/site.css", "200 OK\r\nContent-Type: text/css\r\n"
                    "Content-Encoding: br", b"not brotli"),
        warc_raw("revisit", SITE + "book/one-again.html", revisit_head,
                 "WARC-Refers-To-Target-URI: " + SITE + "book/one.html",
                 "WARC-Refers-To: <urn:uuid:11>", "WARC-Payload-Digest: " + page_digest),
        # As ArchiveWeb.page writes a revisit: its digest sha-256, where
        # the response's is sha256, and no WARC-Refers-To.
        warc_raw("revisit", SITE + "book/one-later.html", revisit_head,
                 "WARC-Refers-To-Target-URI: " + SITE + "book/one.html",
                 "WARC-Payload-Digest: sha-256:" + page_digest.partition(":")[2]),
    ]
    wacz = os.path.join(work, "session.wacz")
    with zipfile.ZipFile(wacz, "w") as z:
        z.writestr("archive/data.warc.gz", b"".join(records))
        z.writestr("pages/pages.jsonl", '{"format": "json-pages-1.0"}\n'
                   + json.dumps({"url": SITE + "book/one.html", "title": "One"}) + "\n"
                   + json.dumps({"url": SITE + "book/two.html"}) + "\n")
        z.writestr("datapackage.json", "{}")
    out, blanked = os.path.join(work, "book"), os.path.join(work, "blanked")
    kept, blank = unpack([wacz], out), unpack([wacz], blanked, "--blank-cookies")
    whole = unpack([wacz], os.path.join(work, "whole"), "--whole-archive",
                   "--blank-cookies")
    two = unpack([wacz, os.path.join(work, "book", "upstream", "session.warc.gz")],
                 os.path.join(work, "two"), "--blank-cookies")

    def copy_of(project):
        path = os.path.join(project, "upstream", "session.warc.gz")
        return {f.get("warc-target-uri"): (f, b) for f, b in
                warc_parts(open(path, "rb").read())} if os.path.exists(path) else {}
    kept_copy, blank_copy = copy_of(out), copy_of(blanked)

    def row(project):
        if not os.path.exists(place(project, "unpack-report.csv")):
            return ""
        return "".join(r["Detail"] for r in report(project) if r["Check"] == "upstream-copy")

    def sources(project):
        found = {}
        for top, _, files in os.walk(place(project)):
            for name in files:
                with open(os.path.join(top, name), "rb") as fh:
                    found[os.path.relpath(os.path.join(top, name), place(project))] = fh.read()
        return found

    def content(copy, name):
        fields, block = copy.get(SITE + "book/" + name, ({}, b""))
        return block.partition(b"\r\n\r\n")[2]
    one_fields, one_block = blank_copy.get(SITE + "book/one.html", ({}, b""))
    one_head, _, one_payload = one_block.partition(b"\r\n\r\n")
    revisits = [blank_copy.get(SITE + "book/" + name, ({}, b""))
                for name in ("one-again.html", "one-later.html")]
    values = (SESSION.encode(), SET_VALUE.encode())
    host = urlsplit(SITE).hostname
    return [
        ("by default the copy keeps the values, each payload as recorded, and its row "
         "counts the responses repeating one, by host, and what wasn't searched",
         lambda: kept.returncode == 0
         and content(kept_copy, "one.html") == page_body
         and SESSION.encode() in gunzip(content(kept_copy, "app.js"))
         and f"; 3 response(s) kept repeat the value of one of its cookies in their own "
         f"content, kept as it was, for 1 host(s): {host}; 1 page(s), script(s), style "
         "sheet(s), or data not searched for its cookies' values" in row(out)
         or fail(kept.stderr[-600:] + row(out))),
        ("the warning says so, with the count and the host, names --blank-cookies, and "
         "gives no value",
         lambda: "The project's copy, upstream/session.warc.gz, holds none of their "
         "headers, nor the requests the browser sent, but 3 of its responses repeat the "
         f"value of one of those cookies in their own content (a site's script can hold a "
         f"session's id), for 1 host(s) ({host}) (1 of its pages, scripts, style sheets, "
         "or data not searched for their values: unpack-report.csv): keep the copy and "
         "session.wacz to yourself, or take the copy out of upstream/ and unpack again "
         "with --blank-cookies" in kept.stderr
         and not any(v.decode() in kept.stdout + kept.stderr for v in values)
         or fail(kept.stderr[-900:])),
        ("with --blank-cookies no page, data, or script of the copy holds a value, and "
         "the picture, which isn't searched, is copied as it was",
         lambda: blank.returncode == 0 and blank_copy
         and not any(v in gunzip(c) if c[:2] == b"\x1f\x8b" else v in c
                     for v in values for c in (content(blank_copy, n) for n in
                                               ("one.html", "cfg.json", "app.js")))
         and content(blank_copy, "pic.png") == picture
         or fail(blank.stderr[-600:])),
        ("a blanked response is written as decoded, each value overwritten with as many "
         "x's, the short values left; its head without its encoding, with its length; "
         "its payload digest, length, and block digest its own",
         lambda: one_payload == page.replace(SESSION.encode(), b"x" * len(SESSION))
         and b"darkmode" in one_payload and b"content-encoding" not in one_head.lower()
         and b"\r\nContent-Length: %d" % len(one_payload) in one_head
         and one_fields.get("warc-payload-digest")
         == "sha256:" + hashlib.sha256(one_payload).hexdigest()
         and int(one_fields.get("content-length", -1)) == len(one_block)
         and one_fields.get("warc-block-digest")
         == "sha256:" + hashlib.sha256(one_block).hexdigest()
         and content(blank_copy, "app.js") == b'var s = "%s";' % (b"x" * len(SESSION))),
        ("a revisit of it after it, by its record's id or by its payload digest however "
         "the digest's algorithm is written (sha-256 for sha256), is given its new payload "
         "digest, and a head that says what's written there now",
         lambda: all(fields.get("warc-payload-digest") == one_fields.get("warc-payload-digest")
                     and b"content-encoding" not in block.lower()
                     and b"Content-Length: %d" % len(one_payload) in block
                     and int(fields.get("content-length", -1)) == len(block)
                     for fields, block in revisits)
         or fail(str([f.get("warc-payload-digest") for f, _ in revisits]))),
        ("the warning and the row say the values were overwritten; the sources are those "
         "the kept copy makes, holding none",
         lambda: "the value of one of those cookies overwritten in the content of 3 of its "
         "responses (--blank-cookies)" in blank.stderr
         and "each value overwritten with x's" in row(blanked)
         and sources(out) and sources(out) == sources(blanked)
         and not any(v in s for v in values for s in sources(out).values())),
        ("--blank-cookies where no copy is made, with --whole-archive or two archives, "
         "is refused, and nothing is unpacked",
         lambda: whole.returncode != 0 and two.returncode != 0
         and "--blank-cookies is for the copy of one web archive" in whole.stderr
         and "(--whole-archive copies the archive whole). Nothing was unpacked."
         in whole.stderr and "Nothing was unpacked." in two.stderr
         and not os.path.exists(os.path.join(work, "whole", "upstream"))
         and not os.path.exists(os.path.join(work, "two"))),
        ("a value is found by a run of twelve or more letters and digits: whole where "
         "it's there whole, the run alone where it's written otherwise",
         lambda: sitesource._cookie_spans(
             b'a "dummy/abcdefghijkl99" b "dummy\\/abcdefghijkl99" c abcdefghijkl99x',
             {b"abcdefghijkl99": [(b"dummy/abcdefghijkl99", 6)]})
         == [(3, 23), (35, 49)]),
    ]


def case_cut_down_edges(work):
    """The copy of an archive whose last record is cut short, and of one
    that can't be written."""
    os.makedirs(work)
    page = (b"<html><head><title>One</title></head><body><main><h1>One</h1>"
            b"<p>Words.</p></main></body></html>")
    whole = gunzip(warc_record(SITE + "book/one.html", "200 OK\r\nContent-Type: text/html",
                               page))
    short = gunzip(warc_record(SITE + "book/two.html", "200 OK\r\nContent-Type: text/html",
                               page.replace(b"One", b"Two")))
    plain = os.path.join(work, "short.warc")
    with open(plain, "wb") as fh:
        fh.write(whole + short[:-60])
    out, kept = os.path.join(work, "book"), os.path.join(work, "kept")
    result = unpack([plain], out)
    unpack([plain], kept, "--whole-archive")
    copied = os.path.join(out, "upstream", "short.warc.gz")
    parts = warc_parts(open(copied, "rb").read()) if os.path.exists(copied) else []
    # A copy that can't be written: the files the unpacker writes held to
    # 100 bytes, less than the copy's first record.
    import resource

    def small_files():
        resource.setrlimit(resource.RLIMIT_FSIZE, (100, 100))
    refused = subprocess.run(["python3", os.path.join(BIN, "unpack-site.py"), plain, "-o",
                              os.path.join(work, "none"), "--part", "book"],
                             capture_output=True, text=True, preexec_fn=small_files)
    rows = report(out) if os.path.exists(place(out, "unpack-report.csv")) else []
    checks = [
        ("a record cut short at the archive's end is left out of the copy, which holds "
         "the records before it whole",
         lambda: result.returncode == 0
         and [f.get("warc-target-uri") for f, _ in parts] == [None, SITE + "book/one.html"]
         and any("left out: 0 request record(s), 0 record(s) holding a token, 1 other "
                 "record(s)" in r["Detail"] for r in rows if r["Check"] == "upstream-copy")
         or fail(result.stderr[-600:])),
        ("so the part is the pages the copy holds; whole, the archive gives the cut page "
         "too",
         lambda: sorted(n for n in os.listdir(place(out)) if n.endswith(".html"))
         == ["one.html"] and os.path.exists(place(kept, "two.html"))),
        ("where the copy can't be written, the unpacker says why and where, naming "
         "TMPDIR, and unpacks nothing",
         lambda: refused.returncode == 1
         and "the copy of short.warc couldn't be written in " in refused.stderr
         and "File too large (TMPDIR names the folder it's written in before it's moved "
         "into the project). Nothing was unpacked." in refused.stderr
         and not os.path.exists(os.path.join(work, "none"))
         or fail(refused.stderr[-600:])),
    ]
    return checks


def case_cut_down_in_pieces(work):
    """The copy written a record at a time and each record in pieces: a
    response of 96 MB, whose cookie header is taken off, copied by a
    process whose memory is held to 64 MB more than it used before; and
    the same 96 MB as a JSON response's gzipped content, read for a token
    no further than what's read to, and left out."""
    import random
    import zlib
    os.makedirs(work)
    if not os.path.exists("/proc/self/status"):
        print("  skip  no /proc/self/status here to hold a process's memory to")
        return []
    # 96 MB that gzip makes about 200 times smaller, within the 1,000
    # times a web archive may expand: 64 KB again and again, each time
    # with 256 bytes of its own.
    noise = random.Random(7)
    unit = noise.randbytes(16384) * 4
    body = b"".join(unit + noise.randbytes(256) for _ in range(1536))

    def archive(name, head, content):
        path = os.path.join(work, name)
        with open(path, "wb") as fh:
            record = (b"WARC/1.1\r\nWARC-Type: response\r\nWARC-Target-URI: "
                      + SITE.encode() + name.encode() + b"\r\nContent-Length: %d\r\n\r\n"
                      % (len(head) + len(content)))
            member = zlib.compressobj(6, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
            fh.write(member.compress(record) + member.compress(head)
                     + member.compress(content) + member.compress(b"\r\n\r\n")
                     + member.flush())
        return path
    big = archive("big.warc.gz", b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream"
                  b"\r\nSet-Cookie: s=dummyset789\r\n\r\n", body)
    gzipped = zlib.compressobj(6, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    data = archive("data.warc.gz", b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                   b"Content-Encoding: gzip\r\n\r\n", gzipped.compress(body) + gzipped.flush())
    import hashlib
    expected = hashlib.sha256(body).hexdigest()
    del body

    def held(path, *before):
        folder = os.path.join(work, os.path.basename(path) + "-copy")
        os.makedirs(folder)
        return folder, subprocess.run([sys.executable, "-c", f"""
import os, re, resource, sys
sys.path.insert(0, {os.path.join(ROOT, "lib")!r})
import sitesource
{chr(10).join(before)}
with open("/proc/self/status") as fh:
    used = int(re.search(r"VmData:\\s+(\\d+) kB", fh.read()).group(1)) * 1024
resource.setrlimit(resource.RLIMIT_DATA, (used + (64 << 20), used + (64 << 20)))
cut = sitesource.cut_down({path!r}, {folder!r})
print(cut.kept, cut.uncookied, cut.others)
"""], capture_output=True, text=True)
    folder, child = held(big)
    _, json_child = held(data, "sitesource.TEXT_MOST = 32 << 20")
    copied = os.path.join(folder, "big.warc.gz")
    return [
        ("a response of 96 MB is copied without its cookie header by a process held to "
         "64 MB more than it used",
         lambda: child.returncode == 0 and child.stdout.split() == ["1", "1", "0"]
         or fail(child.stderr[-600:])),
        ("and its payload is the same, byte for byte",
         lambda: response_payload_digest(copied) == expected),
        ("a JSON response whose gzipped content is 96 MB is read for a token no further "
         "than what's read to, and left out, by a process held to 64 MB more",
         lambda: json_child.returncode == 0 and json_child.stdout.split() == ["0", "0", "1"]
         or fail(json_child.stderr[-600:])),
    ]


def response_payload_digest(path):
    """The SHA-256 of the payload of a copy's one response, after its
    warcinfo record, read in pieces."""
    import gzip as gz
    import hashlib
    if not os.path.exists(path):
        return None

    def head(fh):
        size, fields = 0, {}
        while True:
            line = fh.readline()
            size += len(line)
            if not line.strip():
                return size, fields
            name, _, value = line.decode().partition(":")
            fields[name.strip().lower()] = value.strip()
    with gz.open(path) as fh:
        _, info = head(fh)
        fh.read(int(info["content-length"]) + 4)
        _, response = head(fh)
        left = int(response["content-length"]) - head(fh)[0]
        digest = hashlib.sha256()
        while left:
            piece = fh.read(min(left, 1 << 20))
            if not piece:
                break
            digest.update(piece)
            left -= len(piece)
    return digest.hexdigest()


def fail(said):
    print("        " + said.replace("\n", "\n        "))
    return False


def case_read_in_pieces(work):
    """A web archive's records read in pieces: a response's chunks and its
    gzip or deflate content decoded however its bytes arrive, a page held
    to what a page is read for, and a resource of 96 MB unpacked by a
    process whose memory is held to 64 MB more than it used."""
    import gzip as gz
    import hashlib
    import random
    import zlib
    import sitesource
    os.makedirs(work)
    text = b"<p>" + b"words and more words " * 3000 + b"</p>"
    raw = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
    bodies = {
        "chunked": (b"".join(b"%x;x=1\r\n" % len(text[i:i + 700]) + text[i:i + 700]
                             + b"\r\n" for i in range(0, len(text), 700)) + b"0\r\n\r\n",
                    {"transfer-encoding": "chunked"}),
        "gzip": (gz.compress(text[:30000]) + gz.compress(text[30000:]) + b"\0" * 8,
                 {"content-encoding": "gzip"}),
        "deflate": (zlib.compress(text), {"content-encoding": "deflate"}),
        "raw deflate": (raw.compress(text) + raw.flush(), {"content-encoding": "deflate"}),
        "both": (b"".join(b"%x\r\n" % len(c) + c + b"\r\n" for c in (
            lambda z: [z[i:i + 99] for i in range(0, len(z), 99)])(gz.compress(text)))
            + b"0\r\n\r\n", {"transfer-encoding": "chunked", "content-encoding": "gzip"}),
    }

    def decoded(body, headers, size):
        pieces = [body[i:i + size] for i in range(0, len(body), size)]
        budget = sitesource._Budget("test")
        return b"".join(sitesource._decoded(headers, iter(pieces), budget, "u", len(body)))
    splits = {name: {size: decoded(body, headers, size) for size in (1, 3, 4096, len(body))}
              for name, (body, headers) in bodies.items()}
    cut = gz.compress(text)[:-20]
    cut_said = ""
    try:
        decoded(cut, {"content-encoding": "gzip"}, 1000)
    except zlib.error as exc:
        cut_said = str(exc)
    # A page past what a page is read for, and pages past what all of
    # them may come to, the limits lowered for the test.
    page = SITE + "book/one.html"
    html = "200 OK\r\nContent-Type: text/html"
    small = os.path.join(work, "small.warc.gz")
    with open(small, "wb") as fh:
        fh.write(warc_record(page, html, b"<html><body><h1>One</h1>" + text + b"</body></html>")
                 + warc_record(SITE + "book/two.html", html, b"<html><body><h1>Two</h1>"
                               b"</body></html>")
                 + warc_record(SITE + "book/cut.html", html + "\r\nContent-Encoding: gzip",
                               gz.compress(b"<html><body><h1>Cut</h1><p>cut short</p>"
                                           b"</body></html>")[:-12]))
    limits = sitesource.TEXT_MOST, sitesource.TEXT_TOTAL_MOST
    try:
        sitesource.TEXT_MOST = 1024
        held = sitesource.load([small])
        sitesource.TEXT_MOST, sitesource.TEXT_TOTAL_MOST = limits[0], 4096
        try:
            sitesource.load([small])
            total = "read"
        except sitesource.TooMuch as exc:
            total = str(exc)
    finally:
        sitesource.TEXT_MOST, sitesource.TEXT_TOTAL_MOST = limits
    # A resource of 96 MB, gzipped and chunked, that a page links to.
    noise = random.Random(9)
    unit = noise.randbytes(16384) * 4
    body = b"".join(unit + noise.randbytes(256) for _ in range(1536))
    expected = hashlib.sha256(body).hexdigest()
    packed = gz.compress(body, 6)
    del body
    chunks = b"".join(b"%x\r\n" % len(packed[i:i + 65536]) + packed[i:i + 65536] + b"\r\n"
                      for i in range(0, len(packed), 65536)) + b"0\r\n\r\n"
    big = os.path.join(work, "big.warc.gz")
    with open(big, "wb") as fh:
        fh.write(warc_record(page, html, b'<html><body><main><h1>One</h1><p><a href='
                             b'"/book/big.bin">data</a></p></main></body></html>'))
        block = (b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n"
                 b"Content-Encoding: gzip\r\nTransfer-Encoding: chunked\r\n\r\n" + chunks)
        fh.write(gz.compress(b"WARC/1.1\r\nWARC-Type: response\r\nWARC-Target-URI: "
                             + SITE.encode() + b"book/big.bin\r\nContent-Length: %d\r\n\r\n"
                             % len(block) + block + b"\r\n\r\n"))
    del chunks, packed, block
    out = os.path.join(work, "book")
    child = subprocess.run([sys.executable, "-c", f"""
import os, re, resource, runpy, sys
sys.path.insert(0, {os.path.join(ROOT, "lib")!r})
import htmlparse, mathjaxtex, pagestyles, sitesource, unpacking, projectpaths, limits
htmlparse.require()
with open("/proc/self/status") as fh:
    used = int(re.search(r"VmData:\\s+(\\d+) kB", fh.read()).group(1)) * 1024
resource.setrlimit(resource.RLIMIT_DATA, (used + (64 << 20), used + (64 << 20)))
sys.argv = ["unpack-site.py", {big!r}, "-o", {out!r}, "--part", "book"]
runpy.run_path({os.path.join(BIN, "unpack-site.py")!r}, run_name="__main__")
"""], capture_output=True, text=True)
    written = [n for n in os.listdir(place(out, "assets"))] \
        if os.path.isdir(place(out, "assets")) else []

    def digest(path):
        found = hashlib.sha256()
        with open(path, "rb") as fh:
            for piece in iter(lambda: fh.read(1 << 20), b""):
                found.update(piece)
        return found.hexdigest()

    def plain_mode():
        # The mask is read by setting one, and set back at once.
        mask = os.umask(0o077)
        os.umask(mask)
        return 0o666 & ~mask
    checks = [
        ("a chunked body, gzip in two members with zeros after them, deflate wrapped and "
         "bare, and gzip chunked, decoded alike however their bytes arrive",
         lambda: all(set(by.values()) == {text} for by in splits.values())
         or fail(repr({n: [len(v) for v in by.values()] for n, by in splits.items()}))),
        ("gzip content cut short can't be read, as a whole one couldn't",
         lambda: cut_said == "Compressed file ended before the end-of-stream marker was "
         "reached"),
        ("a page past what a page is read for is left out, said in the report's notes, and "
         "the pages after it read; content that can't be read is said too",
         lambda: sorted(p.split("/")[-1] for p in held.pages) == ["two.html"]
         and (page, "response-too-large", "more than 1024 bytes, more than a page or its "
              "data is read for; left out") in held.notes
         and any(n[0] == SITE + "book/cut.html" and n[1] == "unreadable-response"
                 and n[2] == "its gzip content can't be read: Compressed file ended before "
                 "the end-of-stream marker was reached" for n in held.notes)),
        ("pages past what all of them may come to stop the reading, named",
         lambda: total == "small.warc.gz holds more than 4096 bytes of pages and data"),
    ]
    if os.path.exists("/proc/self/status"):
        checks += [
            ("a resource of 96 MB, gzipped and chunked, is unpacked by a process held to 64 "
             "MB more than it used",
             lambda: child.returncode == 0 and written == ["big.bin"]
             or fail(child.stderr[-800:])),
            ("written whole, byte for byte, and given the mode a file written plainly has",
             lambda: digest(place(out, "assets", "big.bin")) == expected
             and os.stat(place(out, "assets", "big.bin")).st_mode & 0o777 == plain_mode())]
    return checks


def case_data_pictures(work):
    """Pictures a page gives in itself, as data: addresses: each written
    to assets/ as a file, as Brightspace shows none left in a page."""
    import urllib.parse
    os.makedirs(work)
    # Each picture's bytes differ from pic.png's, which the page also
    # uses: the same bytes are one file, whatever names them.
    png = base64.b64encode(PNG + b"one").decode()
    other = base64.b64encode(PNG + b"other").decode()
    called_jpeg = base64.b64encode(PNG + b"five").decode()
    jpeg = base64.b64encode(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 20).decode()
    svg = "<svg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/>"
    page = f"""<html><head><title>Pictures</title></head><body><main>
<h1>Pictures</h1>
<p><img src="data:image/png;base64,{png}" alt="first"></p>
<p><img src="data:image/svg+xml,{urllib.parse.quote(svg)}" alt="second"></p>
<p><img src="data:image/png;base64,{png}" alt="first again"></p>
<picture><source srcset="data:image/png;base64,{other} 2x, /book/pic.png 1x">
<img src="/book/pic.png" alt="third"></picture>
<p><img src="data:image/jpeg;base64,{called_jpeg}" alt="a PNG called a JPEG"></p>
<svg width="10" height="10"><image href="data:image/jpeg;base64,{jpeg}"/></svg>
<p><img src="data:image/png;base64,!!not base64!!" alt="broken"></p>
<p><img src="data:text/html,%3Cb%3Ex%3C/b%3E" alt="not a picture"></p>
<p><a href="data:image/png;base64,{png}">a link to one</a></p>
</main></body></html>"""
    records = [
        warc_record(SITE + "book/one.html", "200 OK\r\nContent-Type: text/html",
                    page.encode()),
        warc_record(SITE + "book/pic.png", "200 OK\r\nContent-Type: image/png", PNG),
    ]
    warc = os.path.join(work, "pictures.warc.gz")
    with open(warc, "wb") as fh:
        fh.write(b"".join(records))
    out = os.path.join(work, "out")
    result = unpack([warc], out)
    one = read(out, "one.html") if os.path.exists(place(out, "one.html")) else ""
    assets = sorted(os.listdir(place(out, "assets"))) \
        if os.path.isdir(place(out, "assets")) else []
    rows = report(out) if os.path.exists(place(out, "unpack-report.csv")) else []

    def asset(name):
        with open(place(out, "assets", name), "rb") as fh:
            return fh.read()
    return [
        ("each picture is a file under assets/, named after its page, one file for "
         "the same bytes twice", lambda: result.returncode == 0 and assets == [
             "one-picture-1.png", "one-picture-2.svg", "one-picture-4.png",
             "one-picture-5.png", "one-picture-6.jpg", "pic.png"]),
        ("the files hold the pictures' bytes, a percent-encoded SVG decoded",
         lambda: asset("one-picture-1.png") == PNG + b"one"
         and asset("one-picture-2.svg").decode() == svg
         and asset("one-picture-4.png") == PNG + b"other"),
        ("the page points at the files, from an img, a srcset beside an address of "
         "its own, and an SVG's image",
         lambda: one.count('src="assets/one-picture-1.png"') == 2
         and 'srcset="assets/one-picture-4.png 2x, assets/pic.png 1x"' in one
         and 'href="assets/one-picture-6.jpg"' in one),
        ("a PNG called a JPEG is written as the PNG it is",
         lambda: any(r["Check"] == "extension-corrected"
                     and "one-picture-5.jpg" in r["Where"] for r in rows)),
        ("an address that can't be read, a type that isn't a picture's, and a link "
         "stay as they were, the first two reported",
         lambda: "!!not base64!!" in one and "data:text/html," in one
         and f'href="data:image/png;base64,{png}"' in one
         and {r["Check"] for r in rows} >= {"data-picture-unread", "data-picture-left"}),
        ("the report counts the page's pictures written out",
         lambda: any(r["Check"] == "data-picture" and r["Where"] == "one.html"
                     and r["Detail"].startswith("6 picture(s)") for r in rows)),
    ]


def case_stylesheet_lines(work):
    """What a page's own <style> sets on a line of its own (lib/pagestyles.py):
    an inline element given block display, by a descendant or a child
    selector, wrapped in a span that says so or given it in its own style,
    and each inline child of a flex or grid container; and not what holds
    only sometimes (inside @media, with a pseudo-class, a print sheet), what
    a later or stronger rule or the element's own style says otherwise, or
    what's taken out of the flow."""
    os.makedirs(work)
    page = """<html><head><title>Stats</title>
<style>
/* a comment, with a { in it */
.stat b { display: block; font-size: 1.6rem }
.stat > span.unit { display: block }
.row { display: flex; gap: 1rem }
.later { display: block } .later { display: inline }
#strong.weak { display: block } .weak { display: inline }
.own { display: block }
.hover:hover { display: block }
@media (min-width: 600px) { .wide { display: block } }
.pos { display: block }
q.lit { content: "} .gone { display: block }"; display: block }
</style>
<style media="print">.printed { display: block }</style>
</head><body><main>
<h1>Stats</h1>
<ul><li class="stat"><b>4</b>modules</li><li class="stat"><b>12</b><span class="unit">lessons</span></li></ul>
<p class="row"><span>1</span><span>Introduction</span><a href="#x">link</a>text<span style="position:absolute;clip:rect(0,0,0,0)">hidden</span></p>
<p>a<span class="later">later</span>b<span id="strong" class="weak">strong</span>c</p>
<p>d<span class="own" style="display:inline">own</span>e<span class="hover">hover</span>f</p>
<p>g<span class="wide">wide</span>h<span class="printed">printed</span>i<span class="gone">gone</span>j</p>
<p>k<q class="lit">quoted</q>l</p>
</main></body></html>"""
    # A second page whose stylesheet is thousands of selectors that end alike,
    # past the page's cap on matching: its own style still holds, the report
    # names it, and the first page is read as before.
    many = "".join(f"x{n} span{{display:block}}" for n in range(4000))
    capped = ("<html><head><title>Many</title><style>" + many + "</style></head><body><main>"
              "<h1>Many</h1><p>" + "<span>w</span>" * 600 + '<span style="display:block">'
              "own</span></p></main></body></html>")
    records = [warc_record(SITE + "book/one.html", "200 OK\r\nContent-Type: text/html",
                           page.encode()),
               warc_record(SITE + "book/two.html", "200 OK\r\nContent-Type: text/html",
                           capped.encode())]
    warc = os.path.join(work, "styles.warc.gz")
    with open(warc, "wb") as fh:
        fh.write(b"".join(records))
    out = os.path.join(work, "out")
    result = unpack([warc], out)
    one = read(out, "one.html") if os.path.exists(place(out, "one.html")) else ""
    flat = re.sub(r"\s+", " ", one)
    rows = report(out) if os.path.exists(place(out, "unpack-report.csv")) else []
    return [
        ("an inline element a descendant or a child selector sets on its own line is "
         "wrapped in a span that says so, or given it in its own style",
         lambda: result.returncode == 0
         and flat.count('<span style="display: block"><b>4</b></span>modules') == 1
         and '<span style="display: block"><b>12</b></span>' in flat
         and '<span class="unit" style="display: block">lessons</span>' in flat),
        ("each inline child of a flex container is on its own line, but for one "
         "taken out of the flow",
         lambda: '<span style="display: block">1</span><span style="display: block">'
                 'Introduction</span><span style="display: block"><a href="#x">link</a>'
                 '</span>text<span style="position:absolute;clip:rect(0,0,0,0)">hidden'
                 '</span>' in flat),
        ("a later rule, a stronger one, and the element's own style win",
         lambda: '<span class="later">later</span>' in flat
         and '<span id="strong" class="weak" style="display: block">strong</span>' in flat
         and '<span class="own" style="display:inline">own</span>' in flat),
        ("a pseudo-class, a rule inside @media, a print stylesheet, and a rule inside a "
         "string are passed over, and an element no rule names is left",
         lambda: '<span class="hover">hover</span>' in flat
         and '<span class="wide">wide</span>' in flat
         and '<span class="printed">printed</span>' in flat
         and '<span class="gone">gone</span>' in flat
         and '<span style="display: block"><q class="lit">quoted</q></span>' in flat),
        ("the <style> elements are gone, and the report counts what was set on its "
         "own line",
         lambda: "<style" not in one
         and any(r["Check"] == "stylesheet-line" and r["Where"] == "one.html"
                 and r["Detail"].startswith("8 element(s)") for r in rows)),
        ("a page whose stylesheet's matching passes the cap is named in the report, and "
         "nothing of it is set on a line of its own but by its own style",
         lambda: [r["Where"] for r in rows if r["Check"] == "stylesheet-capped"] == ["two.html"]
         and not any(r["Check"] == "stylesheet-line" and r["Where"] == "two.html"
                     for r in rows)),
    ]


def case_edtech_books(work):
    """An EdTech Books capture: a shell page and JSON records, from which
    the book is made."""
    import json
    import zipfile
    os.makedirs(work)
    host = "https://open.example.edu"
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")

    def record(kind, n, entity):
        entity = dict(entity, settings=entity.get("settings", {}))
        return warc_record(f"{host}/{kind}/{n}/view", "200 OK\r\nContent-Type: application/json",
                           json.dumps({"status": "success", "entity": entity}).encode())
    links = [
        {"id": 1, "title": "Intro ", "short_name": "intro", "chapter_level": 0, "children": []},
        {"id": 2, "title": "Section", "short_name": "section", "chapter_level": 0, "children": [3]},
        {"id": 3, "title": "Inside", "short_name": "inside", "chapter_level": 1, "children": []},
        {"id": 4, "title": "Deeper", "short_name": "deeper", "chapter_level": 3, "children": []},
    ]
    intro = ('<div class="story-header"><h6>Story</h6><h3>A story</h3></div>'
             '<p>Intro text.</p><div data-template="youtube" contenteditable="false" '
             'placeholder="YouTube Video" data-youtube-id="abc123"></div>'
             '<img src="/images/content_images/bk/Exec summary 1.png" alt="A chart">'
             '<h6></h6><h4>Sub</h4><p>More.</p>')
    records = [
        warc_record(f"{host}/bk", "200 OK\r\nContent-Type: text/html",
                    b"<html><head><title>EdTech Books</title></head><body>"
                    b"<a href='#main'>Skip to main content</a></body></html>"),
        warc_record(f"{host}/ui/default/chapter.html", "200 OK\r\nContent-Type: text/html",
                    b"<div>{{chapter.title}}</div>"),
        warc_record(f"{host}/book/bk/view", "200 OK\r\nContent-Type: application/json",
                    json.dumps({"status": "success", "entity": {
                        "settings": {}, "short_name": "bk", "title": "A Test Book",
                        "subtitle": "For testing", "authorships": [{"name": "Ann Author"}],
                        "abstract": "An abstract.", "chapter_links": links}}).encode()),
        record("chapter", 1, {"id": 1, "title": "Intro", "settings": {"text": intro}}),
        record("chapter", 2, {"id": 2, "title": "Section", "settings": {"text": " "}}),
        record("chapter", 3, {"id": 3, "title": "Inside", "settings": {"text": "<p>Inside text.</p>"}}),
        record("chapter", 4, {"id": 4, "title": "Deeper", "settings": {"text": "<p>Deeper text.</p>"}}),
        warc_record(f"{host}/images/content_images/bk/Exec%20summary%201.png",
                    "200 OK\r\nContent-Type: image/png", png),
    ]
    wacz = os.path.join(work, "session.wacz")
    with zipfile.ZipFile(wacz, "w") as z:
        z.writestr("pages/pages.jsonl", '{"format": "json-pages-1.0"}\n'
                   + json.dumps({"url": f"{host}/bk"}) + "\n")
        z.writestr("archive/data.warc.gz", b"".join(records))
    out = os.path.join(work, "out")
    unpack([wacz], out)
    project = read(out, "project.yaml") if os.path.exists(place(out, "project.yaml")) else ""
    page = read(out, "intro.html") if os.path.exists(place(out, "intro.html")) else ""
    pages = sorted(f for f in os.listdir(place(out)) if f.endswith(".html")) if os.path.isdir(out) else []
    notes = report(out) if os.path.exists(place(out, "unpack-report.csv")) else ""
    return [
        ("the book is made from its records: a cover and a page per chapter, "
         "and neither the shell nor a template", lambda: pages == [
            "deeper.html", "index.html", "inside.html", "intro.html", "section.html"]),
        ("the title and author come from the book record, the cover first",
         lambda: 'title: "A Test Book"' in project and '"Ann Author"' in project
         and project.index("page: index") < project.index("page: intro")),
        ("chapters nest by their levels, deeper than children says",
         lambda: project.index("page: section") < project.index("page: inside")
         < project.index("page: deeper") and "      items:" in project),
        ("a video placeholder is the player's frame",
         lambda: 'src="https://www.youtube.com/embed/abc123"' in page),
        ("an h6 is a label, an empty one goes, and headings start at h2",
         lambda: '<p class="label">Story</p>' in page and "<h6" not in page
         and "<h2>A story</h2>" in page and "<h3>Sub</h3>" in page),
        ("an image named with spaces is found under its encoded address, and "
         "saved under its own name", lambda: "resource-not-held" not in notes
         and any("Exec" in f and "20" not in f for f in os.listdir(place(out, "assets")))),
        ("a section with no text lists what's in it",
         lambda: 'href="inside.html"' in read(out, "section.html")),
    ]


LT = "https://test.libretexts.org/Bookshelves/Area/A_Book_(Test)"


def lt_page(path, title, body, page_id):
    """A page in the shape LibreTexts serves it: the title outside the
    content, the MathJax setup in the content's footer, and the
    attribution after it."""
    name = title.replace('"', '\\"')
    return f"""<!DOCTYPE html><html lang="en"><head>
<meta name="generator" content="MindTouch"/>
<meta property="og:title" content="{title}"/>
<meta property="og:site_name" content="Test LibreTexts"/>
<title>{title} - Test LibreTexts</title>
<script type="application/json" id="mt-global-settings">{{"articleType":"topic","pageId":{page_id}}}</script>
</head><body><h1 id="title">{title}</h1>
<div class="mt-author-container"><ul><li class="mt-author-information"><a href="https://example.org/ann">Ann Author</a></li></ul></div>
<section class="mt-content-container">{body}
<footer class="mt-content-footer"><script>
window.PageNum = "auto";
window.InitialOffset = "false";
window.PageName = "{name}";
</script><script>//<!-- MathJax Config -->
MathJax = {{tex: {{tags: "all"}}}};</script>
<hr class="autoattribution-divider" /><div class="autoattribution"><p>This page titled {title} is shared under a CC BY license.</p></div>
<div id="librelens-list"></div></footer>
</section><footer class="elm-content-footer"><a href="{LT}/{path}?pertable">Print</a></footer>
</body></html>""".encode()


def lt_guide(*entries):
    return ('<p><div class="mt-guide-content"><div class="noindex"><ul class="mt-topic-hierarchy-'
            'listings mt-guide-listings">' + "".join(
                f'<li class="mt-list-topics"><dl class="mt-listing-detailed"><dt class="mt-'
                f'listing-detailed-title"><a title="{t}" href="{LT}/{p}"><span class="mt-icon-'
                f'article-topic"></span>{t}</a></dt><dd class="mt-listing-detailed-overview">'
                f'About {t}.</dd></dl></li>' for p, t in entries) + "</ul></div></div></p>")


def case_libretexts(work):
    """A LibreTexts book as ArchiveWeb.page records one: the pages, the
    data their scripts draw three of them from, and an image that
    arrives by a redirect to a name without an extension."""
    import json
    import zipfile
    os.makedirs(work)
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
    alpha = (
        '<p>Figure \\(\\PageIndex{1}\\) shows it, and Table \\( \\PageIndex{ 2 } \\) too.</p>'
        '<p><img alt="Figure \\(\\PageIndex{3}\\): a plot" src="/@api/deki/files/5/plot.png?revision=1"/></p>'
        '<p>\\[E = mc^2 \\label{energy}\\]</p>'
        '<p>\\[a = b \\nonumber \\]</p>'
        '<p>\\[\\begin{align} x &amp;= 1 \\nonumber \\\\ y &amp;= 2 \\label{why} \\end{align}\\]</p>'
        '<p>\\[p = \\text{share (%)} \\nonumber\\]</p>'
        '<p>\\[\\ce{Fe^{3+}} + \\ce{e-} \\ce{&lt;=&gt;} \\ce{Fe^{2+}}\\]</p>'
        '<p>Unread: \\(\\ce{A -&gt;[x] B}\\), and \\(c \\rightleftharpoons \\\\ d\\).</p>'
        '<table><tr><th>reaction</th></tr><tr><td>\\(f \\rightleftharpoons \\\\<br>g\\)</td></tr></table>'
        '<p>By Equation \\ref{energy} and \\eqref{why}, not \\ref{none}.</p>'
        '<table><tr><th>h</th></tr><tr><td data-th="h">1</td></tr></table>'
        '<section class="box-example"><header><div class="mt-section"><h5 class="box-legend">'
        'Example 1.1.1</h5></div></header><p>An example.</p></section>')
    pages = [
        ("", "A Book (Test)", 100,
         '<p>A book about testing.</p><p>Thumbnail: a picture.</p><p><div class="mt-category-'
         'container"><ul class="mt-sortable-listings-container" data-page-id="100">'
         + "".join(f'<li class="mt-sortable-listing"><a title="{t}: a summary" class="mt-'
                   f'sortable-listing-link" href="{LT}/{p}"><span class="mt-sortable-listing-'
                   f'image"><img src="{LT}/thumb.png"/></span><span class="mt-sortable-listing-'
                   f'title">{t}</span></a></li>'
                   for p, t in [("00%3A_Front_Matter", "Front Matter"),
                                ("01%3A_One", "1: One"),
                                ("zz%3A_Back_Matter", "Back Matter")])
         + "</ul></div></p>"),
        ("00%3A_Front_Matter", "Front Matter", 101, lt_guide(
            ("00%3A_Front_Matter/01%3A_TitlePage", "TitlePage"),
            ("00%3A_Front_Matter/03%3A_Table_of_Contents", "Table of Contents"),
            ("00%3A_Front_Matter/04%3A_Licensing", "Licensing"))),
        ("00%3A_Front_Matter/01%3A_TitlePage", "TitlePage", 102,
         '<p>A Book</p><p><canvas id="canvas"></canvas></p>'),
        ("00%3A_Front_Matter/03%3A_Table_of_Contents", "Table of Contents", 103,
         '<p><script src="https://cdn.example.net/dynamic-toc.js"></script><div id="dynamicTOC"></div></p>'),
        ("00%3A_Front_Matter/04%3A_Licensing", "Licensing", 104,
         '<p><em>See <span id="detailed_link"><strong>Back Matter/Detailed Licensing'
         '</strong></span></em>.</p>'),
        ("01%3A_One", "1: One", 105, lt_guide(("01%3A_One/1.01%3A_Alpha", "1.1: Alpha"),
                                             ("01%3A_One/1.02%3A_Beta", "1.2: Beta"))),
        ("01%3A_One/1.01%3A_Alpha", "1.1: Alpha", 106, alpha),
        # CKEditor's magic line, as an edit saved it into a page.
        ("01%3A_One/1.02%3A_Beta", "1.2: Beta", 107,
         '<p><span><span contenteditable="false" style="position: absolute; '
         'border-top-style: dashed;"><span contenteditable="false" style="background:url('
         'https://a.mtstatic.com/deki/javascript/editor/out/default/ckeditor/plugins/magicline/'
         'images/hidpi/icon.png) center no-repeat #ff0000;" title="Insert paragraph here">'
         '↵</span></span></span></p><p>Beta text \\(x\\).</p>'),
        ("zz%3A_Back_Matter", "Back Matter", 108, lt_guide(
            ("zz%3A_Back_Matter/10%3A_Index", "Index"),
            ("zz%3A_Back_Matter/30%3A_Detailed_Licensing", "Detailed Licensing"))),
        ("zz%3A_Back_Matter/10%3A_Index", "Index", 109,
         '<script src="https://cdn.example.net/dynamicIndexMaker.js"></script>'),
        ("zz%3A_Back_Matter/30%3A_Detailed_Licensing", "Detailed Licensing", 110,
         '<p><div id="dynamicLicensing"></div></p>'),
    ]
    records = [warc_record(LT + ("/" + p if p else ""), "200 OK\r\nContent-Type: text/html; "
                           "charset=utf-8", lt_page(p, t, b, i)) for p, t, i, b in pages]

    def term(name, *paths):
        return (f'<li class="mt-listing-no-break mt-tag-name-x mt-tags-single"><h5>{name}</h5>'
                '<ul class="mt-listings-simple">' + "".join(
                    f'<li><a rel="custom nofollow" href="{LT}/{p}" title="{t}"><span class="mt-'
                    f'icon-article-topic"></span>{t}</a></li>' for p, t in paths) + "</ul></li>")
    tags = ('<div class="noindex"><ul class="mt-tag-directory-listings mt-guide-listings">'
            + term("1H NMR", ("01%3A_One/1.01%3A_Alpha", "1.1: Alpha"))
            + term("beta decay", ("01%3A_One/1.02%3A_Beta", "1.2: Beta"))
            + term("Alpha particle", ("01%3A_One/1.01%3A_Alpha", "1.1: Alpha"),
                   ("01%3A_One/1.02%3A_Beta", "1.2: Beta"))
            + term("x-ray", ("01%3A_One/1.02%3A_Beta", "1.2: Beta"))
            + "</ul></div>")
    cc = {"label": "CC BY", "link": "https://creativecommons.org/licenses/by/4.0/",
          "raw": "ccby", "version": "4.0"}
    licenses = {"meta": {"specialRestrictions": [], "licenses": [dict(cc, count=9, percent=100)]},
                "text": {"license": cc, "url": LT, "title": "A Book (Test)", "totalPages": 9,
                         "children": [{"license": cc, "url": LT + "/01%3A_One/1.01%3A_Alpha",
                                       "title": "1.1: Alpha", "children": []}]}}
    records += [
        warc_record("https://test.libretexts.org/@api/deki/pages/=Template%253AMindTouch%252F"
                    "IDF3%252FViews%252FTag_directory/contents?dream.out.format=json&pageid=100",
                    "200 OK\r\nContent-Type: application/json", json.dumps({"body": tags}).encode()),
        warc_record("https://api.libretexts.org/endpoint/licensereport/https%3A%2F%2F"
                    "test.libretexts.org%2FBookshelves%2FArea%2FA_Book_(Test)",
                    "200 OK\r\nContent-Type: application/json", json.dumps(licenses).encode()),
        warc_record("https://test.libretexts.org/@api/deki/files/5/plot.png?revision=1",
                    "302 Found\r\nLocation: https://files.example.com/site/5/0/webview?Expires=1", b""),
        warc_record("https://files.example.com/site/5/0/webview?Expires=1",
                    "200 OK\r\nContent-Type: image/png", png),
    ]
    wacz = os.path.join(work, "book.wacz")
    with zipfile.ZipFile(wacz, "w") as z:
        z.writestr("pages/pages.jsonl", '{"format": "json-pages-1.0"}\n'
                   + "".join(json.dumps({"url": LT + ("/" + p if p else "")}) + "\n"
                             for p, *_ in pages))
        z.writestr("archive/data.warc.gz", b"".join(records))
    out = os.path.join(work, "out")
    result = unpack([wacz], out)

    def have(name):
        return os.path.exists(place(out, name))
    project = read(out, "project.yaml") if have("project.yaml") else ""
    alpha_out = read(out, "1.01-Alpha.html") if have("1.01-Alpha.html") else ""
    beta_out = read(out, "1.02-Beta.html") if have("1.02-Beta.html") else ""
    index = read(out, "10-Index.html") if have("10-Index.html") else ""
    notes = report(out) if have("unpack-report.csv") else []
    pages_out = sorted(f for f in os.listdir(place(out)) if f.endswith(".html")) \
        if os.path.isdir(out) else []

    def noted(check, text=""):
        return any(n["Check"] == check and text in n["Detail"] for n in notes)

    def at(text):
        return project.index(text) if text in project else -1
    return [
        ("the profile is recognized, and the run completes",
         lambda: result.returncode == 0 and noted("profile", "libretexts")),
        ("pages are named by their addresses' last parts",
         lambda: "1.01-Alpha.html" in pages_out and "01-One.html" in pages_out),
        ("the home page, the matter's own pages, the title page, and the contents "
         "page aren't written, and the report says why", lambda: not any(
             p in pages_out for p in ("A_Book_-Test.html", "00-Front_Matter.html",
                                      "zz-Back_Matter.html", "01-TitlePage.html",
                                      "03-Table_of_Contents.html"))
         and noted("left-out", "title page") and noted("generated", "generate: toc")),
        ("the book's title, author, and description come from its home page, not "
         "the site's name or the thumbnail's credit",
         lambda: 'title: "A Book (Test)"' in project and '"Ann Author"' in project
         and 'description: "A book about testing."' in project),
        ("the order is the listings', the matter's pages at the top level with their role",
         lambda: 0 < at("generate: toc") < at("page: 04-Licensing")
         < at('title: "1: One"') < at("page: 1.01-Alpha") < at("page: 1.02-Beta")
         < at("page: 10-Index") < at("page: 30-Detailed_Licensing")
         and "name: 03-Table_of_Contents" in project and "type: index" in project
         and "role: front" in project and "role: back" in project),
        ("each page's title is its heading, and its attribution stays, out of its footer",
         lambda: "<h1>1.1: Alpha</h1>" in alpha_out and "is shared under a CC BY" in alpha_out
         and "<footer" not in alpha_out and "librelens" not in alpha_out),
        ("\\PageIndex is the page's number, in text and in alt text",
         lambda: "Figure 1.1.1 shows" in alpha_out and "Table 1.1.2 too" in alpha_out
         and 'alt="Figure 1.1.3: a plot"' in alpha_out),
        ("every display formula is numbered, as MathJax's tags: all does it, set as a "
         "LaTeX book's numbered formula is", lambda: alpha_out.count('class="equation"') == 3
         and "E = mc^2" in alpha_out and "\\tag{1.1.1}" in alpha_out
         and "\\label" not in alpha_out
         and '<span class="equation-number">(1.1.1)</span>' in alpha_out
         and '<span id="eq-energy"></span>' in alpha_out),
        ("an align's rows are numbered each, the environment starred, \\nonumber gone",
         lambda: "\\begin{align*}" in alpha_out and "\\tag{1.1.2}" in alpha_out
         and '<span class="equation-number"><br>(1.1.2)</span>' in alpha_out
         and "\\nonumber" not in alpha_out),
        ("a % in \\text{} is escaped, so \\nonumber after it still counts",
         lambda: "share (\\%)" in alpha_out and "(1.1.4)" not in alpha_out),
        ("\\ref and \\eqref are links to the formula; one to no label is left, and reported",
         lambda: '<a href="#eq-energy">1.1.1</a>' in alpha_out
         and '<a href="#eq-why">(1.1.2)</a>' in alpha_out and "\\ref{none}" in alpha_out
         and noted("libretexts-reference", "\\ref{none}")),
        ("\\ce is plain TeX, and one mhchem.py doesn't read is left and reported",
         lambda: "{\\mathrm{Fe}^{3+}}" in alpha_out and "\\rightleftharpoons" in alpha_out
         and "\\ce{A ->[x] B}" in alpha_out and noted("mhchem-unread", "A ->[x] B")),
        ("a bare \\\\ in a formula is lines in a gathered environment",
         lambda: "\\begin{gathered}c \\rightleftharpoons \\\\ d\\end{gathered}" in alpha_out),
        ("a formula an editor broke with a <br> is one formula, as MathJax reads it",
         lambda: "\\begin{gathered}f \\rightleftharpoons \\\\\ng\\end{gathered}" in alpha_out
         and "<br>g" not in alpha_out),
        ("a table cell's copy of its header goes", lambda: "data-th" not in alpha_out),
        ("the editor's mark between paragraphs, saved into a page, goes, with the "
         "paragraph it leaves empty, and the report counts it",
         lambda: "Beta text" in beta_out and "magicline" not in beta_out
         and "↵" not in beta_out and "contenteditable" not in beta_out
         and not re.search(r"<p>\s*(<span>\s*</span>)?\s*</p>", beta_out)
         and noted("libretexts-editor-marks", "1 mark(s)")),
        ("a box is a div of class box, which the run doesn't open up as it does a section",
         lambda: '<div class="box-example box">' in alpha_out and "<section" not in alpha_out),
        ("an image that came by a redirect is named as the page asked for it",
         lambda: have(os.path.join("assets", "plot.png")) and 'src="assets/plot.png"' in alpha_out),
        ("the Index is made from the tag directory, as the site's script filters and sorts it",
         lambda: 'Alpha particle: <a href="1.01-Alpha.html">' in index
         and "1H NMR" not in index and "x-ray" not in index
         and index.index("Alpha particle") < index.index("beta decay")),
        ("Detailed Licensing is made from the license report",
         lambda: have("30-Detailed_Licensing.html") and "<h2>By Page</h2>" in read(
             out, "30-Detailed_Licensing.html") and "CC BY 4.0" in read(out, "30-Detailed_Licensing.html")),
        ("Licensing's pointer to Detailed Licensing is a link, as its script makes it",
         lambda: '<a href="30-Detailed_Licensing.html"><strong>' in read(out, "04-Licensing.html")),
        ("the listings' icons and the site's own footer are gone",
         lambda: "mt-icon-article-topic" not in read(out, "01-One.html")
         and "?pertable" not in alpha_out and not noted("page-not-saved")),
    ]


def case_mhchem(work):
    """mhchem.py, form by form: each expected TeX typesets as mhchemparser
    4.2.1's own does (its \\vphantom and \\smash aside)."""
    import mhchem
    forms = {
        "Fe(CN)6^{3-}": r"{\mathrm{Fe}(\mathrm{CN})_{6}^{3-}}",
        "2 e-": r"{2\,\mathrm{e}^{-}}",
        "CH5+": r"{\mathrm{CH}_{5}^{+}}",
        "Zn^{2+}(aq)": r"{\mathrm{Zn}^{2+}\,(\mathrm{aq})}",
        "R–C(=O)–OH": r"{\mathrm{R}{-}\mathrm{C}({=}\mathrm{O}){-}\mathrm{OH}}",
        "R–C#C–H": r"{\mathrm{R}{-}\mathrm{C}{\equiv}\mathrm{C}{-}\mathrm{H}}",
        "(NH4)2Ce(NO3)4": r"{(\mathrm{NH}_{4})_{2}\mathrm{Ce}(\mathrm{NO}_{3})_{4}}",
        "KSbC4H4O6 * 1/2H2O": r"{\mathrm{KSbC}_{4}\mathrm{H}_{4}\mathrm{O}_{6} \cdot "
                              r"\tfrac{1}{2}\,\mathrm{H}_{2}\mathrm{O}}",
        "[M + H]^+": r"{[\mathrm{M} + \mathrm{H}]^{+}}",
        "M^{+•}": r"{\mathrm{M}^{+\bullet}}",
        "SO4^2-": r"{\mathrm{SO}_{4}^{2-}}",
        "Na+ + Cl- -> NaCl v": r"{\mathrm{Na}^{+} + \mathrm{Cl}^{-} \longrightarrow "
                               r"\mathrm{NaCl} \downarrow}",
        "<=>": r"\rightleftharpoons",
        " v ": r"\downarrow",
        "C_nH_{2n+2}": r"{\mathrm{C}_{n}\mathrm{H}_{2n+2}}",
        "Fe^{III}": r"{\mathrm{Fe}^{\mathrm{III}}}",
    }
    unread = ["A ->[H2O] B", "^{14}C", "A <--> B"]
    rewritten, left = mhchem.rewrite(r"\ce{Ag+} + \ce{e-} \ce{<=>} \ce{Ag}(s) \ce{A ->[x] B}")
    return [
        (f"\\ce{{{form}}} is {tex}", lambda form=form, tex=tex: mhchem.ce_tex(form) == tex)
        for form, tex in forms.items()
    ] + [
        ("a form it doesn't read is None, never a guess",
         lambda: all(mhchem.ce_tex(f) is None for f in unread)),
        ("rewrite replaces each \\ce it reads and lists the rest",
         lambda: rewritten == r"{\mathrm{Ag}^{+}} + {\mathrm{e}^{-}} \rightleftharpoons "
                             r"{\mathrm{Ag}}(s) \ce{A ->[x] B}" and left == ["A ->[x] B"]),
    ]


def case_mathjax_site(work):
    """A site, not LibreTexts, whose formulas MathJax numbers, labels,
    and reads mhchem in: three pages, one for each way its setup may
    number them (or not say). The numbers are MathJax 4.1.3's own for
    the same formulas with each setting."""
    import html as html_module
    import importpages
    os.makedirs(work)
    formulas = ("<p>\\[a \\label{a}\\]</p>"
                "<p>\\[b \\tag{T} \\label{b}\\]</p>"
                "<p>\\[\\begin{equation} c \\label{c} \\end{equation}\\]</p>"
                "<p>\\[\\begin{align} e &amp;= 1 \\label{e} \\\\ f &amp;= 2 \\nonumber \\\\ "
                "g &amp;= 3 \\label{g} \\end{align}\\]</p>"
                "<p>\\[\\begin{aligned} l &amp;= 1 \\\\ m &amp;= 2 \\end{aligned} \\label{l}\\]</p>"
                "<p>\\[\\begin{gather} j \\\\ k \\end{gather}\\]</p>"
                "<p>\\[p\\]</p>"
                "<p>Refs: \\ref{a} \\ref{b} \\eqref{c} \\ref{e} \\ref{g} \\ref{l} \\eqref{zz}</p>"
                "<p>\\[\\ce{2H2 + O2 -> 2H2O} \\label{water}\\] and \\(\\ce{Fe^{3+}}\\) "
                "and \\(\\ce{A ->[x] B}\\) and \\(\\text{yield (%)}\\)</p>")
    setups = {
        "ams": "<script>MathJax = {tex: {tags: 'ams'}};</script>",
        "all": '<script type="text/x-mathjax-config">MathJax.Hub.Config({TeX: '
               '{equationNumbers: {autoNumber: "all"}}});</script>',
        "unsaid": "",
    }
    records = [warc_record(
        f"{SITE}math/{name}.html", "200 OK\r\nContent-Type: text/html",
        (f"<html><head><title>{name}</title>{setup}<script src="
         f"'https://cdn.jsdelivr.net/npm/mathjax@4/tex-chtml.js'></script></head>"
         f"<body><main><h1>{name}</h1>{formulas}</main></body></html>").encode())
        for name, setup in setups.items()]
    warc = os.path.join(work, "math.warc.gz")
    with open(warc, "wb") as fh:
        fh.write(b"".join(records))
    out = os.path.join(work, "book")
    result = unpack([warc], out)
    pages = {name: read(out, name + ".html") if os.path.exists(place(out, name + ".html"))
             else "" for name in setups}
    notes = report(out) if result.returncode == 0 else []

    def numbers(page):
        """Each display formula's number, in order: what its equation
        span shows, "-" where it has none."""
        found = []
        for p in re.findall(r"<p>(.*?)</p>", page, re.S):
            if "<math" in p or "mode=display" in p:
                n = re.search(r'<span class="equation-number">(.*?)</span>', p)
                found.append(n.group(1).replace("<br>", "|") if n else "-")
        return found

    def refs(page):
        line = re.search(r"<p>Refs: (.*?)</p>", page, re.S)
        return re.sub(r'<a href="#[^"]*">([^<]*)</a>', r"[\1]", line.group(1)) if line else ""

    def noted(check, page, text=""):
        return any(n["Check"] == check and n["Where"] == page + ".html" and text in n["Detail"]
                   for n in notes)

    def problems():
        """What the import's check says of each formula on the pages."""
        found = []
        for page in pages.values():
            for pair in re.findall(r'<annotation encoding="application/x-tex">(.*?)</annotation>'
                                   r'|<script type="math/tex[^"]*">(.*?)</script>', page, re.S):
                tex = html_module.unescape(pair[0] or pair[1])
                if importpages.formula_problem(tex):
                    found.append(tex)
        return found
    return [
        ("the run completes", lambda: result.returncode == 0),
        ("with tags: 'ams', MathJax 3's and 4's setup, an equation and an align's rows "
         "are numbered, not a bare formula or one with an aligned; \\tag is its number",
         lambda: numbers(pages["ams"]) == ["-", "(T)", "(1)", "(2)||(3)", "-", "(4)|(5)", "-",
                                             "-"]),
        ("so \\ref and \\eqref are its links, one to a label with no number left and "
         "reported, as MathJax shows ???",
         lambda: refs(pages["ams"]) == "\\ref{a} [T] [(1)] [2] [3] \\ref{l} \\eqref{zz}"
         and noted("mathjax-reference", "ams", "\\ref{a}")),
        ("with MathJax 2's autoNumber: \"all\", every display formula is numbered",
         lambda: numbers(pages["all"]) == ["(1)", "(T)", "(2)", "(3)||(4)", "(5)", "(6)|(7)",
                                           "(8)", "(9)"]
         and refs(pages["all"]) == "[1] [T] [(2)] [3] [4] [5] \\eqref{zz}"),
        ("with no setting, as MathJax's default, only \\tag numbers, and the page is "
         "reported; a labeled formula keeps its label's anchor, an unlabeled one is as "
         "it was", lambda: numbers(pages["unsaid"])[:3] == ["-", "(T)", "-"]
         and '<span id="eq-c"></span>' in pages["unsaid"]
         and "\\begin{equation*}" in pages["unsaid"]
         and "\\begin{gather} j" in pages["unsaid"]
         and noted("mathjax-numbering", "unsaid")),
        ("a label is an anchor, and a numbered formula is set as a LaTeX book's is",
         lambda: '<span id="eq-c"></span>' in pages["ams"] and "\\label" not in pages["ams"]
         and "\\begin{equation*} c   \\tag{1}\\end{equation*}" in pages["ams"]),
        ("\\ce is plain TeX, and one mhchem.py doesn't read is left and reported",
         lambda: "{\\mathrm{Fe}^{3+}}" in pages["ams"] and "\\longrightarrow" in pages["ams"]
         and noted("mhchem-unread", "ams", "A ->[x] B")),
        ("a % in \\text{} is escaped", lambda: "yield (\\%)" in pages["ams"]),
        ("every formula but the \\ce mhchem.py doesn't read passes the import's check",
         lambda: problems() == ["\\ce{A ->[x] B}"] * 3),
        ("the report counts what was done",
         lambda: any(n["Check"] == "mathjax-numbered-formulas" for n in notes)
         and any(n["Check"] == "mathjax-references" for n in notes)
         and any(n["Check"] == "mathjax-mhchem" for n in notes)),
    ]


def case_stranger_names(work):
    """What a stranger's archive or folder names that a book's files
    don't: a page whose header gives an encoding Python has no codec for
    is read as UTF-8 and said, where the name once ended the unpacking;
    a resource named with a dot at its start, and one whose name is
    longer than a file's can be, are written under plain names and said;
    and in a folder of saved pages, a page that is a link and a link
    among a page's files are left and said, so nothing outside the folder
    becomes the book's."""
    os.makedirs(work)
    page = SITE + "book/one.html"
    long_name = "x" * 300 + ".txt"
    body = ("<html><head><title>One</title></head><body><h1>One</h1><p>caf\u00e9 "
            f"<a href=\".latexmkrc\">settings</a> <a href=\"{long_name}\">long</a> "
            "<img src=\"fig.png\" alt=\"A figure\"></p></body></html>").encode("utf-8")
    archive = os.path.join(work, "names.warc.gz")
    with open(archive, "wb") as fh:
        fh.write(warc_record(page, "200 OK\r\nContent-Type: text/html; charset=no-such-codec",
                             body)
                 + warc_record(SITE + "book/.latexmkrc", "200 OK\r\nContent-Type: text/plain",
                               b"dummy settings\n")
                 + warc_record(SITE + "book/" + long_name, "200 OK\r\nContent-Type: text/plain",
                               b"dummy text\n")
                 + warc_record(SITE + "book/fig.png", "200 OK\r\nContent-Type: image/png", PNG))
    out = os.path.join(work, "book")
    result = unpack([archive], out)

    def below(top):
        return sorted(os.path.relpath(os.path.join(root, name), top).replace(os.sep, "/")
                      for root, _, names in os.walk(top) for name in names)
    written = below(os.path.join(out, "src", "book")) if result.returncode == 0 else []
    kinds = [row["Check"] for row in report(out)] if result.returncode == 0 else []
    saves, outside = os.path.join(work, "saves"), os.path.join(work, "outside")
    os.makedirs(outside)
    saved_page(saves, "ch1/alpha", "Alpha One")
    with open(os.path.join(outside, "secret.txt"), "w", encoding="utf-8") as fh:
        fh.write("DUMMY-OUTSIDE-TEXT")
    with open(os.path.join(outside, "page.html"), "w", encoding="utf-8") as fh:
        fh.write(f"<!DOCTYPE html>\n<!-- saved from url=(0040){SITE}ch1/beta.html -->\n"
                 "<html><head><title>Beta</title></head><body><main><h1>Beta</h1>"
                 "<p>DUMMY-OUTSIDE-PAGE</p></main></body></html>")
    os.symlink(os.path.join(outside, "secret.txt"),
               os.path.join(saves, "Alpha_One_files", "notes.txt"))
    os.symlink(os.path.join(outside, "page.html"), os.path.join(saves, "Beta.html"))
    with open(os.path.join(saves, "Alpha_One.html"), encoding="utf-8") as fh:
        alpha = fh.read()
    with open(os.path.join(saves, "Alpha_One.html"), "w", encoding="utf-8") as fh:
        fh.write(alpha.replace("<p>Text with", "<p><a href=\"./Alpha_One_files/notes.txt\">"
                               "notes</a></p>\n<p>Text with", 1))
    kept = os.path.join(work, "kept")
    saved = unpack([saves], kept)
    held = ""
    for name in below(kept) if saved.returncode == 0 else []:
        with open(os.path.join(kept, name), "rb") as fh:
            held += fh.read().decode("utf-8", "replace")
    left = [row for row in report(kept) if row["Check"] == "link-left-out"] \
        if saved.returncode == 0 else []
    return [
        ("a WARC whose page names an encoding Python doesn't know is unpacked, the page "
         "read as UTF-8, and the report says so",
         lambda: result.returncode == 0 and "caf\u00e9" in read(out, "one.html")
         and "encoding-not-known" in kinds
         or fail(result.stdout[-600:] + result.stderr[-1200:])),
        ("no file is written under a name beginning with a dot or longer than a file's can "
         "be: each is under a plain name, and said",
         lambda: written and not [name for name in written if "/." in "/" + name]
         and "assets/latexmkrc" in written
         and all(len(os.path.basename(name).encode("utf-8")) <= 200 for name in written)
         and len([name for name in written if name.startswith("assets/xxx")]) == 1
         and kinds.count("name-changed") == 2
         or fail(repr((written, kinds)))),
        ("a folder of saved pages is read through no link: the page that is one isn't a "
         "page, the file a link leads to isn't the book's, and each is said",
         lambda: saved.returncode == 0 and "DUMMY-OUTSIDE" not in held
         and "Alpha One" in held and len(left) == 2
         or fail(repr(left) + saved.stdout[-600:] + saved.stderr[-900:])),
    ]


CASES = [
    ("a browser's saves", case_browser_save),
    ("an MHTML set", case_mhtml),
    ("a WARC and a WACZ", case_warc),
    ("a WARC held to an unpacker's limits", case_warc_limits),
    ("a web archive that can't be read whole, and addresses that can't be split", case_unread),
    ("an encoding, a dot name, and a link, in a stranger's archive or folder",
     case_stranger_names),
    ("a browser's archive of a lesson", case_browser_archive),
    ("a browser's archive holding its maker's sign-ins", case_held_sign_ins),
    ("the copy of a browser's archive that upstream/ is given", case_cut_down_copy),
    ("that copy of an archive cut short, and where it can't be written",
     case_cut_down_edges),
    ("that copy written in pieces", case_cut_down_in_pieces),
    ("a cookie's value a site's pages repeat, in that copy", case_cookie_in_content),
    ("a web archive's records read in pieces", case_read_in_pieces),
    ("the parsers", case_parsers),
    ("EdTech Books", case_edtech_books),
    ("a Google Apps Script web app", case_apps_script),
    ("pictures a page gives as data addresses", case_data_pictures),
    ("what a page's own stylesheet sets on a line of its own", case_stylesheet_lines),
    ("LibreTexts", case_libretexts),
    ("mhchem", case_mhchem),
    ("a MathJax site's numbers, labels, and mhchem", case_mathjax_site),
]


def main():
    import htmlparse
    if htmlparse.BACKEND is None:
        print("skip: no HTML parser (install html5lib, or lxml)")
        return 0
    work = tempfile.mkdtemp(prefix="site-tests-")
    failed = 0
    try:
        for label, case in CASES:
            print(f"\n{label}")
            try:
                checks = case(os.path.join(work, label.replace(" ", "-")
                                           .replace("'", "")))
            except RAISED as exc:
                print(f"  ERROR {label}: {exc!r}")
                failed += 1
                continue
            for name, predicate in checks:
                try:
                    ok = predicate()
                except RAISED as exc:
                    ok, name = False, f"{name}  ({exc!r})"
                print(("  ok    " if ok else "  FAIL  ") + name)
                failed += not ok
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"\n{failed} check(s) failed" if failed
          else "\nall site checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

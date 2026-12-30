#!/usr/bin/env python3
"""
run-cnx-tests.py -- check unpack-cnx.py: a book written in CNXML read,
assembled, baked as OpenStax bakes it, and cut into pages.

    python3 tests/run-cnx-tests.py

The books are built here, small and made up, in the layout of OpenStax's
osbooks-* repositories and of the Connexions archive's cnx-user-books
ones: a repository of two books whose style one recipe bakes
("economics"), its preface, chapter, sections, end-of-chapter pages,
answer key, appendix, and index; a book of the archive's, which no
recipe knows; a book whose knowledge checks are exercises from
OpenStax's exercise bank ("marketing"), read from a cache written here,
one of them missing, one whose HTML leaves tags open, one an item XML
can't hold, with formulas written for MathJax, programs, and pictures;
the bank's TeX in LaTeX's forms, form by form; the report of a picture
the bank marks decorative, on pages built by hand; a book whose problems
from the bank are "Problem 1-1" ("organic-chemistry"); a book whose
end-of-chapter pages are a group of their own ("bca"); and a book whose
worked examples set their steps out in tables ("dev-math"), beside the
same page baked as "precalculus". Then baking's steps one at a time,
and, with CNX_COOKBOOK naming a clone of openstax/cookbook, every ported
recipe on cookbook's own sample books. Nothing is fetched; the last case
converts a book and needs Pandoc 3.9 or later.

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
import errno
import hashlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
from html import unescape

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
# The cosmos design's face as an OpenStax book's pdf-layout.yaml names it,
# by its files, and with its math font.
PLEX_SERIF = {"mainfont": "IBMPlexSerif",
              "mainfontoptions": ["Extension=.otf", "UprightFont=*-Regular", "BoldFont=*-Bold",
                                  "ItalicFont=*-Italic", "BoldItalicFont=*-BoldItalic"],
              "mathfont": "IBMPlexMath-Regular.otf"}
PLEX_FILES = ",".join(PLEX_SERIF["mainfontoptions"])
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, HERE)
from checkprint import RAISED, print, why  # noqa: A004,E402
import laidout  # noqa: E402
import parallel  # noqa: E402
import sandboxsaid  # noqa: E402

ONE_PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2"
    "FzhVAAAAAElFTkSuQmCC")

MODULE = """<?xml version="1.0" encoding="UTF-8"?>
<document xmlns="http://cnx.rice.edu/cnxml"
 xmlns:m="http://www.w3.org/1998/Math/MathML" class="{cls}">
<title>{title}</title>
<metadata xmlns:md="http://cnx.rice.edu/mdml">
<md:uuid>{uuid}</md:uuid>
</metadata>
<content>
{content}
</content>
{glossary}
</document>
"""

COLLECTION = """<?xml version="1.0" encoding="UTF-8"?>
<col:collection xmlns:col="http://cnx.rice.edu/collxml"
 xmlns:md="http://cnx.rice.edu/mdml" xmlns="http://cnx.rice.edu/collxml">
<col:metadata>
<md:title>{title}</md:title>
<md:slug>{slug}</md:slug>
<md:language>en</md:language>
<md:uuid>{uuid}</md:uuid>
<md:license url="http://creativecommons.org/licenses/by/4.0/">Creative
Commons Attribution License</md:license>
</col:metadata>
<col:content>
{content}
</col:content>
</col:collection>
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def module(repo, mid, title, content, cls="", glossary=""):
    uuid = f"00000000-0000-4000-8000-{int(mid[1:]):012d}"
    write(os.path.join(repo, "modules", mid, "index.cnxml"),
          MODULE.format(cls=cls, title=title, uuid=uuid, content=content,
                        glossary=glossary))


SETTINGS = ("project.yaml", "conversion.yaml", "pdf-layout.yaml")
REPORTS = ("unpack-report.csv", "cnx-table-summaries.csv", "table-headers-new.csv",
           "table-captions-missing.csv")
SIDECARS = ("table-captions.csv",)
TARGETS = ("html", "tex")


def place(out, *names):
    """Where a project the unpacker made keeps a file: its settings at
    its top, a sidecar and a report with its part's, a target's file in
    the target's folder, and a page or its media among the part's
    sources."""
    paths = laidout.projectpaths.of(out)
    if len(names) == 1 and names[0] in SETTINGS:
        return paths.top(names[0])
    if len(names) == 1 and names[0] in REPORTS:
        return paths.report(names[0])
    if len(names) == 1 and names[0] in SIDECARS:
        return paths.sidecar(names[0])
    if len(names) > 1 and names[0] in TARGETS:
        return paths.target_file(names[0], os.path.join(*names[1:]))
    return paths.source(*names)


def read(out, *names):
    with open(place(out, *names) if names else out, encoding="utf-8") as fh:
        return fh.read()


def unpack(repo, out, *extra):
    part = () if "--part" in extra else ("--part", "book")
    # The unpacker is in its own sandbox, and what it says of that first
    # is taken out of what's read here (sandboxsaid).
    return sandboxsaid.without(subprocess.run(
        ["python3", os.path.join(BIN, "unpack-cnx.py"),
         repo, "-o", out, "--offline", *part, *extra],
        capture_output=True, text=True, stdin=subprocess.DEVNULL))


def report_of(out):
    with open(place(out, "unpack-report.csv"), encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def flat(html):
    """A page's words, its tags taken out and its spaces evened out."""
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


# A repository of two books, one of them baked as "economics" ------------

def build_trade(repo):
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-trade" style="economics"
 href="../collections/tiny-trade.collection.xml"/>
<book slug="other-trade" style="economics"
 href="../collections/other-trade.collection.xml"/>
</container>""")
    write(os.path.join(repo, "collections", "tiny-trade.collection.xml"),
          COLLECTION.format(title="Tiny Trade", slug="tiny-trade",
                            uuid="11111111-2222-4333-8444-555555555555",
                            content="""
<col:module document="m10001"/>
<col:subcollection><md:title>Trade and Its Gains</md:title><col:content>
<col:module document="m10002"/>
<col:module document="m10003"/>
<col:module document="m10004"/>
</col:content></col:subcollection>
<col:module document="m10005"/>"""))
    write(os.path.join(repo, "collections", "other-trade.collection.xml"),
          COLLECTION.format(title="Other Trade", slug="other-trade",
                            uuid="11111111-2222-4333-8444-666666666666",
                            content='<col:module document="m10009"/>'))
    os.makedirs(os.path.join(repo, "media"), exist_ok=True)
    with open(os.path.join(repo, "media", "dot.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    # A file beside the repository, which a module names by a path that
    # climbs out of it, and a link in its media to the same file.
    outside = os.path.join(os.path.dirname(os.path.abspath(repo)), "outside.png")
    with open(outside, "wb") as fh:
        fh.write(ONE_PIXEL)
    try:
        os.symlink(outside, os.path.join(repo, "media", "linked.png"))
    except (OSError, NotImplementedError):
        pass                    # no links here (Windows without the right)
    module(repo, "m10001", "Preface", """
<para id="p1">This small book is for checking an unpacker.</para>""",
           cls="preface")
    module(repo, "m10002", "Introduction to Trade", """
<figure id="splash" class="splash"><media alt="A market stall">
<image mime-type="image/png" src="../../media/dot.png"/></media>
<caption>A market.</caption></figure>
<para id="p1">People trade when both gain.</para>""", cls="introduction")
    module(repo, "m10003", "Why Trade Happens", """
<section id="s1"><title>Comparative Advantage</title>
<para id="p1">A <term id="t1">comparative advantage</term> is a lower
opportunity cost.<footnote id="fn1">An old idea.</footnote></para>
<figure id="fig1"><media alt="A curve rising">
<image mime-type="image/png" src="../../media/dot.png"/></media>
<caption>Gains rise with trade.</caption></figure>
<table id="tab1" summary="Output of two goods by two people">
<title>Output per Hour</title><tgroup cols="2"><thead><row>
<entry>Person</entry><entry>Output</entry></row></thead><tfoot><row>
<entry>Source: a survey</entry><entry/></row></tfoot><tbody>
<row><entry>Ann</entry><entry>4</entry></row></tbody></tgroup></table>
<para id="p7">As one study found.<note id="n2" class="reference"
display="inline">Smith, J. (2020). <emphasis effect="italics">A
Book</emphasis>.</note></para>
<table id="tab2" summary="Hours worked by each person">
<tgroup cols="2"><thead><row><entry>Person</entry><entry>Hours</entry>
</row></thead><tbody><row><entry>Bo</entry><entry>8</entry></row>
</tbody></tgroup></table>
<note id="n1" class="linkup"><title>Trading <term id="t3">Posts</term></title>
<para id="p2">Read more at
<link url="https://example.org/trade">a site</link>, Zoë's.</para>
<note id="n7" class="linkup"><title>Inner Posts</title>
<para id="p12">A note inside a note.</para></note></note>
<note id="n3" class="linkup"><title>Link It <term id="t4">Up</term></title>
<para id="p8">A title that only repeats the note's kind.</para></note>
<note id="n4" class="linkup"><title>Link It Up: Markets Meet</title>
<para id="p9">A title that opens with the note's kind.</para></note>
<note id="n5" class="linkup"><title>Link it up: Prices Meet</title>
<para id="p10">A title that opens with the note's kind in other case.</para></note>
<note id="n6" class="linkup"><title>Link It Ups and Downs</title>
<para id="p11">A title that opens with the kind's words in a longer one.</para></note>
<para id="p13">Since \uF061 is small, the change is \uF02D2\uF0BEa loss, if a
small one.</para>
<equation id="eq1"><m:math><m:mi>x</m:mi><m:mo>=</m:mo><m:mn>2</m:mn>
</m:math></equation>
</section>
<section id="sum1" class="summary"><title>Summary</title>
<para id="p3">Trade follows advantage.</para></section>
<section id="sc1" class="self-check-questions"><title>Self-Check</title>
<exercise id="e1"><problem id="pr1"><para id="p4">What is an
advantage?</para></problem><solution id="so1"><para id="p5">A lower
cost.</para>
<table id="tab4" class="unnumbered" summary="A dot, laid out">
<tgroup cols="1"><tbody><row><entry><media alt="A dot"><image
mime-type="image/png" src="../../media/dot.png"/></media></entry></row>
</tbody></tgroup></table>
<table id="tab3" class="unnumbered" summary="The cost of each choice\uF0BEtrade or not">
<tgroup cols="2"><tbody><row><entry>Choice</entry><entry>Cost</entry>
</row><row><entry>Trade</entry><entry>2</entry></row></tbody></tgroup>
</table></solution></exercise></section>
<section id="rq1" class="review-questions"><title>Review</title>
<exercise id="e2"><problem id="pr2"><para id="p6">Why trade?</para>
</problem></exercise></section>""", glossary="""
<glossary><definition id="d1"><term>zero-sum game</term><meaning
id="m1">a game no side gains from</meaning></definition>
<definition id="d2"><term>
comparative advantage</term><meaning id="m2">the lower opportunity
cost</meaning></definition>
<definition id="d3"><term>barter</term><meaning id="m3">trade without
money</meaning></definition></glossary>""")
    module(repo, "m10004", "Gains from Trade", """
<para id="p1">As <link document="m10003" target-id="fig1"/> shows, and
<link document="m10003" target-id="tab1"/> lists, both gain; see
<link document="m10003"/>, and <link document="m10009"/>, in another
book. A <term id="t1">barter</term> needs no
money. Missing: <media alt="gone"><image mime-type="image/png"
src="../../media/missing.png"/></media><media alt="A lost film"><video
mime-type="video/mp4" src="../../media/missing.mp4"/></media> Outside: <media alt="out"><image
mime-type="image/png" src="../../../outside.png"/></media> Linked: <media
alt="linked"><image mime-type="image/png" src="../../media/linked.png"/></media></para>
<para id="p2">The items: <list id="l1" list-type="enumerated"
number-style="lower-alpha" display="inline"><item>apples</item>
<item>pears</item></list>.</para>
<list id="l2"><title id="lt2">Steps</title><item>Trade.</item></list>
<para id="p6">Follow <link target-id="lt2">the steps</link>.</para>
<para id="p3">A talk: <media id="v1" alt="A talk on trade"><iframe
src="https://www.youtube.com/embed/abc123" width="660"
height="370.5"/></media></para>
<para id="p4">More at www.example.org/trade, not at
https://doi.org:10.1016/x.1.</para>
<para id="p7"><code class="python inline-code">print("a")<newline/>
print("b")</code></para>
<para id="p8"><code class="python inline-code">one_line()</code></para>
<para id="p9"><code display="inline">x = 1<newline/>
y = 2</code></para>
<para id="p10"><code id="c5" class="python inline-code">a()<newline/>
b()</code></para>
<para><code id="c6" class="python inline-code">c()<newline/>
d()</code></para>
<para id="p11" xml:lang="es"><code class="python inline-code">e()<newline/>
f()</code><!-- a comment --></para>
<para id="p12"><code class="python inline-code">g()<newline/>
h()</code><!-- a comment -->and more text.</para>
<para id="p5">To add them up: <code class="python">a = 1<newline/>
b = 2</code></para>
<code id="c1" class="python line-numbering">
    total = 0
    for gain in gains:
        total += gain
    </code>
<code id="c2" display="block">first<newline/>
second</code>
<code id="c3" class="python inline-code">sum()</code>
<code id="c4">
    Name? <emphasis effect="bold">Ann</emphasis>
      Hi, Ann
    </code>""", glossary="""
<glossary><definition id="d4"><term>barter</term><meaning id="m4">swapping
goods for goods</meaning></definition></glossary>""")
    module(repo, "m10005", "Some Math", """
<para id="p1">Algebra, briefly: <m:math><m:apply><m:eq/><m:ci>y</m:ci>
<m:apply><m:times/><m:apply><m:plus/><m:ci>a</m:ci><m:cn>1</m:cn>
</m:apply><m:ci>x</m:ci></m:apply></m:apply></m:math>, and
<m:math><m:apply><m:int/><m:ci>x</m:ci></m:apply></m:math>, and
<m:math><m:apply><m:ci type="fn"><m:msub><m:mi>P</m:mi><m:mi>s</m:mi></m:msub>
</m:ci><m:ci>k</m:ci></m:apply></m:math>.</para>
<equation id="eq2"><m:math><m:mstyle><m:mi>v</m:mi><m:mo>=</m:mo>
<m:mfrac><m:mi>b</m:mi><m:mi>p</m:mi></m:mfrac><m:mspace linebreak="newline"/>
<m:mo>(</m:mo><m:mi>w</m:mi><m:mo>)</m:mo></m:mstyle></m:math></equation>
<para id="p5">Steps: <m:math><m:mrow><m:mi>x</m:mi><m:mo>=</m:mo><m:mn>1</m:mn>
<m:mspace linebreak="newline" indentalign="id"/><m:mi>y</m:mi><m:mo>=</m:mo>
<m:mn>2</m:mn><m:mspace linebreak="newline"/></m:mrow></m:math>.</para>
<para id="p6">Scripts of the wrong number of parts: <m:math><m:mn>0,006</m:mn>
<m:msup><m:mi mathvariant="normal">°</m:mi><m:mi mathvariant="normal">C</m:mi>
<m:mrow><m:mo>−</m:mo><m:mn>1</m:mn></m:mrow></m:msup></m:math>, <m:math>
<m:mfrac><m:msup><m:mn>2,00</m:mn><m:mi>t</m:mi><m:mn>2</m:mn></m:msup>
<m:mn>3</m:mn></m:mfrac></m:math>, <m:math><m:msub><m:mi>R</m:mi><m:mn>0</m:mn>
<m:mspace width="0.2em"/></m:msub><m:mi>Ω</m:mi></m:math>, and <m:math><m:mrow>
<m:msup><m:mi>N</m:mi></m:msup></m:mrow></m:math>.</para>
<section id="s2"><title/><para id="p2">Untitled.</para>
<section id="s3"><title>Inside</title><para id="p4">Within.</para></section>
</section>
<note id="n9" class="linkup"><title/><para id="p3">A bare note.</para></note>""",
           cls="appendix")
    module(repo, "m10009", "Elsewhere", """
<para id="p1">Another book.</para>""")


def case_trade(work):
    repo = os.path.join(work, "osbooks-trade")
    build_trade(repo)
    listed = subprocess.run(["python3", os.path.join(BIN, "unpack-cnx.py"),
                             repo, "--list"], capture_output=True, text=True)
    no_book = unpack(repo, os.path.join(work, "none"))
    out = os.path.join(work, "trade")
    result = unpack(repo, out, "--book", "tiny-trade")
    again = unpack(repo, out, "--book", "tiny-trade")
    # The same book again as a second part, the project's settings there
    # by then.
    settings_then = {n: read(out, n) for n in ("project.yaml", "conversion.yaml")
                     if os.path.exists(place(out, n))}
    second_part = unpack(os.path.join(out, "upstream", "osbooks-trade"), out,
                         "--book", "tiny-trade", "--part", "second")

    def files(folder):
        found = []
        for directory, _dirs, names_ in os.walk(folder):
            found += [os.path.relpath(os.path.join(directory, n), folder).replace(os.sep, "/")
                      for n in names_]
        return sorted(found)
    own = {"project.yaml", "conversion.yaml", "pdf-layout.yaml", "unpack-report.csv",
           "table-captions.csv", "cnx-table-summaries.csv"}
    import yaml
    project = yaml.safe_load(read(out, "project.yaml"))["project"]
    conversion = yaml.safe_load(read(out, "conversion.yaml"))
    layout = yaml.safe_load(read(out, "pdf-layout.yaml")) \
        if os.path.exists(place(out, "pdf-layout.yaml")) else {}
    names = sorted(n[:-5] for n in os.listdir(place(out)) if n.endswith(".html"))
    section = read(out, "1-1-why-trade-happens.html")
    gains = read(out, "1-2-gains-from-trade.html")
    intro = read(out, "1-introduction-to-trade.html")
    glossary = read(out, "1-key-terms.html")
    selfcheck = read(out, "1-self-check-questions.html")
    key = read(out, "chapter-1.html")
    index = read(out, "index.html")
    report = report_of(out)
    with open(place(out, "table-captions.csv"), encoding="utf-8-sig") as fh:
        captions = list(csv.DictReader(fh))
    marked = []
    for name in ("table-captions.csv", "unpack-report.csv"):
        with open(place(out, name), "rb") as fh:
            marked.append(fh.read(3) == b"\xef\xbb\xbf")
    return [
        ("--list names the repository's books and their styles; a "
         "repository of two needs --book",
         lambda: "tiny-trade  (style: economics)" in listed.stdout
         and no_book.returncode != 0 and "name one" in no_book.stderr),
        ("every page OpenStax makes, named as OpenStax names it",
         lambda: result.returncode == 0 and names == [
             "1-1-why-trade-happens", "1-2-gains-from-trade",
             "1-introduction-to-trade", "1-key-concepts-and-summary",
             "1-key-terms", "1-review-questions", "1-self-check-questions",
             "a-some-math", "chapter-1", "index", "preface", "references"]),
        ("each page's title is its one h1, first, numbered as baked",
         lambda: section.count("<h1") == 1
         and "<h1>1.1 Why Trade Happens</h1>" in section
         and re.search(r"<body><h1>Introduction to Trade</h1>", intro)),
        ("a figure and a table are numbered in their chapter (the opening "
         "picture is its Figure 1.1), the table's label and title its caption",
         lambda: '<span class="os-label">Figure 1.2</span>' in section
         and "<caption><span class=\"os-label\">Table 1.1</span>" in section
         and "Output per Hour" in section),
        ("a link baking names shows the name, and goes to the page its "
         "target is on",
         lambda: '<a href="1-1-why-trade-happens.html#fig1"' in gains
         and ">Figure 1.2</a>" in gains and ">Table 1.1</a>" in gains
         and ">1.1 Why Trade Happens</a>" in gains),
        ("a link to a module of another book of the repository goes to "
         "its page at openstax.org, named as OpenStax names it",
         lambda: '<a href="https://openstax.org/books/other-trade/pages/'
         'elsewhere">Elsewhere</a>' in gains),
        ("a note is a box, headed a level down by its kind, which its class "
         "names, and its own title, in one heading, the kind in a span of its "
         "own; and a heading baking wrote in spans keeps what it holds: a "
         "term in the note's title keeps its id, which the index links to",
         lambda: re.search(r'<div class="os-note linkup box"[^>]*><h3><span '
                           r'class="os-note-label">Link It Up</span>: Trading '
                           r'<strong><span class="os-term" id="t3">Posts'
                           r'</span></strong></h3>', section)
         and 'href="1-1-why-trade-happens.html#t3"' in index),
        ("a note whose title only repeats its kind is headed by its kind alone, "
         "an id the title held kept as an anchor",
         lambda: '<div class="os-note linkup box" id="n3"><h3>Link It Up<span '
         'id="t4"></span></h3>' in section),
        ("and one whose title opens with its kind by its title alone, in any "
         "case, but not one whose title opens with a longer word",
         lambda: '<div class="os-note linkup box" id="n4"><h3>Link It Up: Markets '
         'Meet</h3>' in section
         and '<div class="os-note linkup box" id="n5"><h3>Link it up: Prices '
         'Meet</h3>' in section
         and '<div class="os-note linkup box" id="n6"><h3><span class="os-note-label">'
         'Link It Up</span>: Link It Ups and Downs</h3>' in section),
        ("the title is in the heading alone, not in the note again, and no "
         "id is on the page twice",
         lambda: section.count("Trading") == 1 and section.count('id="t3"') == 1
         and len(re.findall(r' id="([^"]+)"', section))
         == len(set(re.findall(r' id="([^"]+)"', section)))),
        ("what a note holds is a level under its one heading, a note inside it "
         "too",
         lambda: re.search(r'<h3><span class="os-note-label">Link It Up</span>: '
                           r'Trading .*?</h3>\s*<p id="p2">.*?</p>\s*<div '
                           r'class="os-note linkup box" id="n7"><h4><span '
                           r'class="os-note-label">Link It Up</span>: Inner '
                           r'Posts</h4>', section, re.S)),
        ("the unpacker says how many notes are boxes, and how many baking "
         "headed by two headings are headed by one, which way, naming the "
         "book's own first",
         lambda: "7 note(s) made boxes" in result.stdout
         and "6 note(s) that baking headed by their kind and, under it, their "
         "own title are headed by one heading: 3 by both (\"Link It Up: "
         "Trading Posts\")" in " ".join(result.stdout.split())
         and "1 by their kind alone" in result.stdout
         and "2 by their title alone" in result.stdout),
        ("a character of the Symbol font, which Word writes in the private use area, is "
         "the character the font draws, its horizontal line an em dash, and each is "
         "reported as taken for the Symbol font's, a table's summary's too",
         lambda: "Since α is small, the change is −2—a loss, if a" in section
         and not re.search("[\uF000-\uF0FF]", section)
         and sorted(r["Detail"] for r in report if r["Check"] == "symbol-font-character")
         == ["U+F02D (1), taken as the Symbol font's, made − (U+2212, minus sign)",
             "U+F061 (1), taken as the Symbol font's, made α (U+03B1, greek small "
             "letter alpha)",
             "U+F0BE (1) in the summary of chapter-1#table-1, taken as the Symbol "
             "font's, made — (U+2014, em dash)",
             "U+F0BE (1), taken as the Symbol font's, made — (U+2014, em dash)"]),
        ("a reference written as a note, which a references page lists, isn't a box",
         lambda: '<div class="os-note reference" id="n2">' in section),
        ("the words are composed (NFC), as HTML wants them",
         lambda: "Zoë's" in section and "̈" not in section),
        ("a footnote is a note as Pandoc writes one",
         lambda: 'role="doc-noteref" href="#fn1"' in section
         and '<section role="doc-endnotes" class="footnotes"><ol><li '
         'id="fn1">' in section),
        ("an equation is numbered, its MathML unprefixed",
         lambda: "<math" in section and "m:math" not in section
         and "1.1" in flat(section.split("<math")[-1])),
        ("a table's foot, which CNXML writes before its body, comes "
         "after it, as HTML has it",
         lambda: re.search(r"</tbody><tfoot><tr><td>Source: a survey",
                           section)),
        ("a note that opens with text keeps it",
         lambda: "Smith, J. (2020). <em>A Book</em>." in
         re.sub(r"\s+", " ", section)),
        ("an inline enumerated list is lettered and separated",
         lambda: "a. apples; b. pears" in flat(gains)),
        ("a list's title keeps its id, which a link names",
         lambda: '<p class="os-list-title" id="lt2"><strong>Steps</strong>'
         in gains and 'href="#lt2"' in gains
         and not any(r["Check"] == "link-to-nothing" for r in report)),
        ("code standing apart is a block, without the indentation of the "
         "source's markup, its lines numbered if OpenStax numbers them; "
         "a newline element and the line break after it are one",
         lambda: '<pre class="python line-numbering numberLines" id="c1">'
         '<code class="python line-numbering">total = 0\nfor gain in gains:'
         '\n    total += gain</code></pre>' in gains
         and '<pre id="c2"><code>first\nsecond</code></pre>' in gains),
        # Introduction to Python Programming's Table 8.2 has a program and
        # its output in its cells so, each code of class inline-code in a
        # paragraph of its own, which a reader of HTML ran together on one
        # line.
        # And what a review found it lost: the code's own id, the
        # paragraph's language, and text after a comment.
        ("a paragraph that holds nothing but code of more than one line is a block of "
         "code, the paragraph's id its, the class inline-code dropped, the code's own id "
         "its where the paragraph has none, else the block's, the paragraph's a division's "
         "around it, and the paragraph's language its; a paragraph of code of one line, or "
         "code said to be inline, or code with text after a comment, is a paragraph still",
         lambda: '<pre class="python" id="p7"><code class="python">print("a")\nprint("b")'
         '</code></pre>' in gains
         and '<p id="p8"><code class="python inline-code">one_line()</code></p>' in gains
         and '<p id="p9"><code>x = 1<br/>' in gains
         and '<div id="p10"><pre class="python" id="c5"><code class="python">a()\nb()'
         '</code></pre></div>' in gains
         and '<pre class="python" id="c6"><code class="python">c()\nd()</code></pre>' in gains
         and '<pre class="python" id="p11" lang="es"><code class="python">e()\nf()'
         '</code></pre>' in gains
         and re.search(r'<p id="p12"><code class="python inline-code">g\(\)<br/>\s*h\(\)'
                       r'</code>and more text\.</p>', gains)),
        ("code in a line of text, or of class inline-code, is inline",
         lambda: '<code class="python">a = 1<br/>' in gains
         and '<code class="python inline-code" id="c3">sum()</code>'
         in gains and "<pre" not in gains.split('id="c2"')[1]),
        ("a block of code holding bold (a program's example input) is a "
         "paragraph of code, line by line, its indentation kept",
         lambda: '<p id="c4"><code>Name? <strong>Ann</strong><br/>\u00a0\u00a0'
         'Hi, Ann</code></p>' in gains),
        ("an address written as text is a link, as OpenStax's baking "
         "makes one, unless a typo has made it no address (a port that "
         "isn't a number)",
         lambda: '<a href="https://www.example.org/trade">'
         'www.example.org/trade</a>, not' in gains
         and "https://doi.org:10.1016/x.1." in gains
         and 'href="https://doi.org:' not in gains),
        ("a formula in content MathML is made presentation MathML, "
         "parentheses where they're needed; one that can't be is "
         "reported",
         lambda: "<mi>y</mi><mo>=</mo><mrow><mrow><mo>(</mo><mrow><mi>a"
         "</mi><mo>+</mo><mn>1</mn></mrow><mo>)</mo></mrow><mo>\u00d7"
         "</mo><mi>x</mi></mrow>" in read(out, "a-some-math.html")
         and [r["Check"] for r in report].count("content-mathml") == 2),
        ("a function whose name is markup, which isn't converted, is left "
         "as written and reported, not made a function with no name",
         lambda: "<msub><mi>P</mi><mi>s</mi></msub>" in re.sub(
             r">\s+<", "><", read(out, "a-some-math.html"))
         and "<mi></mi>" not in read(out, "a-some-math.html")
         and any(r["Check"] == "content-mathml"
                 and "a <ci> with markup in it" in r["Detail"]
                 for r in report)),
        ("a script of the wrong number of parts, which texmath rejects, is "
         "a base and its script, what's before them set before them and a "
         "space after them after, in a row where it stood for an argument; "
         "one of one part is its base alone; each is reported",
         lambda: all(part in re.sub(r">\s+<", "><", read(out, "a-some-math.html"))
                     for part in (
             '<mn>0,006</mn><mi mathvariant="normal">°</mi><msup><mi '
             'mathvariant="normal">C</mi><mrow><mo>−</mo><mn>1</mn></mrow>'
             '</msup></math>',
             '<mfrac><mrow><mn>2,00</mn><msup><mi>t</mi><mn>2</mn></msup>'
             '</mrow><mn>3</mn></mfrac>',
             '<msub><mi>R</mi><mn>0</mn></msub><mspace width="0.2em"/>'
             '<mi>Ω</mi>',
             '<mrow><mi>N</mi></mrow></math>'))
         and [r["Check"] for r in report].count("script-repaired") == 4),
        ("and Pandoc reads each as a formula, where it kept their text",
         # Pandoc 3.15 writes the upright C as \mathrm{C}.
         lambda: re.search(r"parts: \\\(0,006\S*C\}?\^\{- ?1\}\\\), \\\(\\frac\{"
                           r"2,00t\^\{2\}\}\{3\}\\\), \\\(R_\{0\}\S* \\Omega\\\), "
                           r"and \\\(N\\\)\.", " ".join(subprocess.run(
                               ["pandoc", "-f", "html", "-t", "latex",
                                place(out, "a-some-math.html")],
                               capture_output=True, text=True).stdout.split()))
         if shutil.which("pandoc") else True),
        ("a formula's forced line breaks make its lines the rows of a "
         "table of one column, centered in an equation and set at the left "
         "in a paragraph, a break at the end no row",
         lambda: '<mtable columnalign="center"><mtr><mtd><mrow><mi>v</mi>'
         '<mo>=</mo><mfrac><mi>b</mi><mi>p</mi></mfrac></mrow></mtd></mtr>'
         '<mtr><mtd><mrow><mo>(</mo><mi>w</mi><mo>)</mo></mrow></mtd></mtr>'
         '</mtable>' in read(out, "a-some-math.html")
         and '<mtable columnalign="left"><mtr><mtd><mrow><mi>x</mi><mo>=</mo>'
         '<mn>1</mn></mrow></mtd></mtr><mtr><mtd><mrow><mi>y</mi><mo>=</mo>'
         '<mn>2</mn></mrow></mtd></mtr></mtable>' in read(out, "a-some-math.html")
         and "linebreak" not in read(out, "a-some-math.html")),
        ("and Pandoc reads each line as a row, where it dropped the breaks",
         lambda: (lambda tex: re.search(r"v = \\frac\{b\}\{p\}\}?\s*\\\\\s*\(w\)", tex)
                  and re.search(r"x = 1\}?\s*\\\\\s*\{?y = 2", tex))(subprocess.run(
                      ["pandoc", "-f", "html", "-t", "latex",
                       place(out, "a-some-math.html")],
                      capture_output=True, text=True).stdout)
         if shutil.which("pandoc") else True),
        ("an empty title is no heading, its id kept on an anchor, and its "
         "section no level of the outline",
         lambda: '<div id="s2"></div>' in read(out, "a-some-math.html")
         and not re.search(r"<h[1-6][^>]*>\s*</h[1-6]>",
                           read(out, "a-some-math.html"))
         and '<h2 id="s3">Inside</h2>' in read(out, "a-some-math.html")),
        ("a frame's size is whole pixels, a half rounded up, as "
         "html-raw.lua rounds it",
         lambda: [('width="660"' in tag, 'height="371"' in tag)
                  for tag in re.findall(r"<iframe[^>]*>", gains)]
         == [(True, True)]),
        ("the key terms are sorted as CLDR sorts them, a term that opens "
         "with a line break first",
         lambda: [flat(t) for t in re.findall(r"<dt>(.*?)</dt>", glossary,
                                               re.S)]
         == ["comparative advantage", "barter", "zero-sum game"]),
        ("a term two sections define is one term with both meanings, the "
         "second's id kept at its meaning's head",
         lambda: re.search(r'barter</dt>\s*<dd[^>]*>swapping goods for goods'
                           r'</dd>\s*<dd[^>]*><span id="d3"></span>trade '
                           r'without money</dd>',
                           re.sub(r"\s+", " ", glossary))),
        ("an exercise is numbered, linking to its solution in the answer "
         "key, which links back",
         lambda: '<a href="chapter-1.html#e1-solution" class="os-number">1'
         '</a>. What is' in re.sub(r"\s+", " ", selfcheck)
         and '<a href="1-self-check-questions.html#e1" class="os-number">1'
         '</a>. A lower cost.' in re.sub(r"\s+", " ", key)),
        ("the index lists each term under its letter, linking to where "
         "it's defined",
         lambda: "<h2>B</h2>" in index and "<h2>C</h2>" in index
         and 'href="1-1-why-trade-happens.html#t1"' in index),
        ("a module's ids lose their prefix on their page",
         lambda: 'id="fig1"' in section and "m10003__" not in section),
        ("project.yaml: the collection's title, an identifier from its "
         "UUID, OpenStax as publisher, the outline as contents",
         lambda: project["title"] == "Tiny Trade"
         and project["identifier"]
         == "book-11111111-2222-4333-8444-555555555555"
         and project["publisher"] == "OpenStax"
         and [e for e in project["contents"] if isinstance(e, dict) and "title" in e][0]["title"]
         == "Chapter 1 Trade and Its Gains"),
        ("project.yaml: the outline between a title page, its verso, and the Contents "
         "at the front and a colophon at the end, which says what a person has checked",
         lambda: project["contents"][:3] == [{"generate": "title"}, {"generate": "verso"},
                                             {"generate": "toc"}]
         and project["contents"][-1] == {"generate": "colophon", "review": True}
         and sum(isinstance(e, dict) and "generate" in e for e in project["contents"]) == 4),
        ("project.yaml: the collection's license by its SPDX identifier, from its deed's "
         "address, and no description saying it",
         lambda: project.get("license") == "CC-BY-4.0" and "description" not in project),
        ("an OpenStax book's pages carry the attribution OpenStax asks for, in its "
         "words, not a link",
         lambda: conversion["defaults"]["footer"] == "Access for free at openstax.org."),
        ("its PDF has the PDF target's default page, OpenStax's paper and margins with "
         "12pt type, copied into the book's folder to be changed there, every setting "
         "the default's but the face, under a comment saying where it came from",
         lambda: conversion["defaults"]["pdf"] == {"metadata": "pdf-layout.yaml"}
         and layout == dict(yaml.safe_load(read(BIN, "pdf-layout.yaml")), **PLEX_SERIF)
         and layout["fontsize"] == "12pt" and layout["ragged-right"] is True
         and read(out, "pdf-layout.yaml").startswith("# Written by unpack-cnx.py from ")
         and "# copied here to be changed for this book" in read(out, "pdf-layout.yaml")),
        ("its text is in OpenStax's face for its design, cosmos's IBM Plex Serif, named by "
         "its files, and its formulas in IBM Plex Math, whose letters are Plex Serif's, "
         "the file says, and that it's the default's face, which, named, stops the build "
         "where it isn't installed",
         lambda: "# The text in IBM Plex Serif, as OpenStax sets this book in its cosmos\n"
         in read(out, "pdf-layout.yaml")
         and "# of their own. It's the default's face too, named here by its files, so\n"
         "# the build stops if one isn't installed, where the default gives way to\n"
         "# Latin Modern with a warning. Formulas in IBM Plex Math, whose letters\n"
         "# are Plex Serif's.\nmainfont: IBMPlexSerif\n"
         "mainfontoptions:\n  - Extension=.otf\n  - UprightFont=*-Regular\n"
         in read(out, "pdf-layout.yaml")),
        ("its notes are numbered through each chapter, as OpenStax numbers "
         "them, and its captions' words are TextbookImprover's own",
         lambda: "  notes:\n    numbering: group\n" in read(out, "conversion.yaml")
         and "captions:" not in read(out, "conversion.yaml")),
        ("a table whose caption is its label alone is described from its "
         "summary, and one with no caption is too, under its place on its "
         "page, a table of pictures not counted",
         lambda: [c["Label"] for c in captions]
         == ["Table 1.2", "chapter-1#table-1"]
         and [c["Description"] for c in captions]
         == ["Hours worked by each person", "The cost of each choice—trade or not"]
         and captions[1]["Excerpt"] == "Choice"),
        ("table-captions.csv and unpack-report.csv start with a byte-order mark, which "
         "Excel needs to show the summary's dash as written", lambda: marked == [True, True]),
        ("media are copied; one the module names that isn't there is "
         "reported, its description in its place",
         lambda: os.path.exists(place(out, "media", "dot.png"))
         and any(r["Check"] == "media-missing" for r in report)
         and "[gone: missing]" in gains and "missing.png" not in gains
         and "[A lost film: missing]" in gains and "missing.mp4" not in gains),
        ("a file outside the repository, named by a path that climbs out of "
         "it or by a link in it, isn't copied, and is reported as missing",
         lambda: not any(name in ("outside.png", "linked.png")
                         for _, _, names in os.walk(out) for name in names)
         and any(r["Check"] == "media-missing"
                 and r["Detail"].startswith("media/m10004/outside.png") for r in report)
         and (not os.path.islink(os.path.join(repo, "media", "linked.png"))
              or any(r["Check"] == "media-missing"
                     and r["Detail"].startswith("media/linked.png") for r in report))
         and "[out:" in gains),
        ("a directory that already holds a book is refused",
         lambda: again.returncode != 0 and "not empty" in again.stderr),
        ("the book is a part of a project: its pages and media in src/book/, the "
         "settings at the top, a drafted sidecar in sidecars/book/, and the reports "
         "under output/",
         lambda: result.returncode == 0
         and {"1-1-why-trade-happens.html", "media/dot.png"}
         <= set(files(os.path.join(out, "src", "book")))
         and not own & set(files(os.path.join(out, "src", "book")))
         and all(os.path.exists(os.path.join(out, n))
                 for n in ("project.yaml", "conversion.yaml"))
         and os.path.exists(os.path.join(out, "sidecars", "book", "table-captions.csv"))
         and os.path.exists(os.path.join(out, "output", "reports", "book",
                                         "unpack-report.csv"))),
        ("the part is declared, and a repository outside the project is copied to "
         "upstream/ and named as its from, with the book unpacked",
         lambda: yaml.safe_load(settings_then["project.yaml"])["project"]["parts"]
         == {"book": {"kind": "book", "from": {
             "file": "upstream/osbooks-trade", "unpacker": "cnx",
             "options": ["--book=tiny-trade"]}}}
         and os.path.isfile(os.path.join(out, "upstream", "osbooks-trade", "META-INF",
                                         "books.xml"))),
        ("a second part leaves the project's settings as they are and writes what it "
         "would have as samples beside its report",
         lambda: second_part.returncode == 0
         and all(read(out, n) == text for n, text in settings_then.items())
         and os.path.exists(os.path.join(out, "src", "second",
                                         "1-1-why-trade-happens.html"))
         and all(os.path.exists(os.path.join(out, "output", "reports", "second",
                                             n.replace(".yaml", "-unpacked.yaml")))
                 for n in settings_then)),
    ]


# A book of the Connexions archive's, which no recipe knows ---------------

def case_unread(work):
    """A repository whose books.xml or collection can't be read stops the
    unpacker with a line, and nothing is written; one whose other book's
    collection can't be read has its book unpacked; and a number an
    attribute gives that isn't one, a picture's address that can't be
    split, and a title too long for a file's name are read past. Each
    ended in a traceback (measured, 2026-12-23,
    dummy files)."""
    refused = {}
    books, collections = "META-INF/books.xml", "collections/tiny-trade.collection.xml"
    for name, path, text, words in (
            ("no XML", books, "dummy", "META-INF/books.xml can't be read ("),
            ("no collection", collections, None,
             "collections/tiny-trade.collection.xml isn't in the repository: not unpacked"),
            ("a collection of no XML", collections, "<dummy>",
             "collections/tiny-trade.collection.xml can't be read ("),
            ("a book that names no collection", books, '<container xmlns="https://openstax.org/'
             'namespaces/book-container"><book slug="tiny-trade"/></container>',
             "META-INF/books.xml names no collection for the book 'tiny-trade': not unpacked")):
        repo = os.path.join(work, name.replace(" ", "-"))
        build_trade(repo)
        if text is None:
            os.remove(os.path.join(repo, *path.split("/")))
        else:
            write(os.path.join(repo, *path.split("/")), text)
        out = os.path.join(work, "refused")
        done = unpack(repo, out, "--book", "tiny-trade")
        refused[name] = (done.returncode == 1 and done.stderr.startswith(words)
                         and done.stderr.count("\n") == 1 and not os.path.exists(out),
                         done.stderr[-400:])
    repo = os.path.join(work, "odd")
    build_trade(repo)
    write(os.path.join(repo, "collections", "other-trade.collection.xml"), "dummy")
    table = ('<table id="t{0}" summary="Dummy"><tgroup cols="{0}"><colspec colnum="{0}" '
             'colname="c1"/><tbody><row><entry morerows="{0}">Dummy</entry></row></tbody>'
             '</tgroup></table>')
    module(repo, "m10005", "Odd numbers" + " and more" * 600, '<para id="p1">One<newline count="x"/>two'
           '<space count="\u00b2"/>three <link document="m10009">elsewhere</link></para>'
           + "".join(table.format(n) for n in ("x", "\u00b2", "9" * 5000))
           + '<figure id="f1"><media id="m1" alt="Dummy"><image mime-type="image/png" '
           'src="http://[dummy"/></media></figure>')
    out = os.path.join(work, "book")
    odd = unpack(repo, out, "--book", "tiny-trade")
    name = next((n for n in os.listdir(place(out)) if n.endswith(".html")
                 and "Odd numbers" in read(out, n)), "") if odd.returncode == 0 else ""
    page = read(out, name) if name else ""
    return [
        ("a repository whose books.xml or collection isn't there, isn't XML, or names nothing "
         "stops with one line, and nothing is written",
         lambda: all(ok for ok, _ in refused.values()) or fail(repr(refused))),
        ("a number that isn't one, in a table's columns and rows and in the spaces asked for, "
         "a picture's address that can't be split, and another book that can't be read are "
         "read past, and the page is written",
         lambda: odd.returncode == 0 and page.count("<table") == 3 and "rowspan" not in page
         and "One<br" in page and 'src="http://[dummy"' in page
         or fail(odd.stderr[-900:] + page[-900:])),
        ("a page whose title is longer than a file's name can be is written under what fits",
         lambda: "odd-numbers-and-more" in name and 170 < len(name) <= 180
         or fail(repr(name))),
    ]


def case_archive(work):
    repo = os.path.join(work, "cnx-user-book")
    write(os.path.join(repo, "collections", "a-course.collection.xml"),
          COLLECTION.format(title="A Course", slug="", uuid="", content="""
<col:subcollection><md:title>Week One</md:title><col:content>
<col:module document="m20001"/></col:content></col:subcollection>"""))
    os.makedirs(os.path.join(repo, "media"), exist_ok=True)
    module(repo, "m20001", "Getting Started", """
<figure id="f1"><media alt="A dot"><image mime-type="image/png"
src="dot.png"/></media><caption>A dot.</caption></figure>
<note id="n1"><title>Watch Out</title><para id="p1">Careful.</para></note>
<para id="p2">See <link url="www.example.org">the site</link>.</para>
<para id="p3"><media alt="A photograph"><image mime-type="image/png"
src="../../media/photo.png"/></media> <media alt="A scan"><image
mime-type="image/jpeg" src="../../media/scan.jpg"/></media></para>
<table id="t1" summary=""><tgroup cols="2"><colspec colname="c1"/>
<colspec colname="c2"/><tbody><row><entry namest="c1" nameend="c2">A
source</entry></row><row><entry namest="c1"
nameend="c2">Another</entry></row></tbody></tgroup></table>
""", glossary="""<glossary><definition id="g1"><term>dot</term><meaning
id="gm1">a point</meaning></definition><definition id="g2"><term>dot</term>
<meaning id="gm2">a small spot</meaning></definition></glossary>""")
    with open(os.path.join(repo, "modules", "m20001", "dot.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    # A JPEG named .png, and a JPEG's bytes each written as two, as text
    # read in Latin-1 and written in UTF-8 (two files in the biology
    # bundle's media, which no page names).
    with open(os.path.join(repo, "media", "photo.png"), "wb") as fh:
        fh.write(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01" + bytes(20))
    with open(os.path.join(repo, "media", "scan.jpg"), "wb") as fh:
        fh.write("\xff\xd8\xff\xe0\x00\x10JFIF".encode("utf-8"))
    out = os.path.join(work, "course")
    result = unpack(repo, out)
    import yaml
    project = yaml.safe_load(read(out, "project.yaml"))["project"]
    page = read(out, "getting-started.html")
    return [
        ("a repository with no list of books is its collection's book",
         lambda: result.returncode == 0
         and project["title"] == "A Course"),
        ("with no recipe, a figure is numbered in its page, and nothing "
         "moves",
         lambda: '<span class="os-label">Figure 1</span>' in page
         and not os.path.exists(place(out, "1-key-terms.html"))),
        ("a note keeps its own title, as a heading",
         lambda: "<h2>Watch Out</h2>" in page),
        ("its glossary stays on its page, a term defined twice one term "
         "with both meanings",
         lambda: re.search(r'<dt><span id="g1"></span>dot</dt><dd[^>]*>a '
                           r'point</dd><dd[^>]*><span id="g2"></span>a small '
                           r'spot</dd>', re.sub(r"\s+", " ", page))),
        ("a file kept beside its module is copied under media/, in a "
         "directory named for the module",
         lambda: 'src="media/m20001/dot.png"' in page
         and os.path.exists(place(out, "media", "m20001", "dot.png"))),
        ("no footer and no layout for a book that isn't OpenStax's",
         lambda: not os.path.exists(place(out, "conversion.yaml"))
         and not os.path.exists(place(out, "pdf-layout.yaml"))),
        ("a web address written without its scheme is linked with it, "
         "and reported",
         lambda: '<a href="https://www.example.org">the site</a>' in page
         and any(r["Check"] == "link-without-scheme"
                 for r in report_of(out))),
        # A reading system goes by the extension, and epubcheck rejected
        # the file (OPF-029: Precalculus 2e's two JPEGs named .png).
        ("a picture in another format than its name says is named for its "
         "bytes, and one whose bytes are no picture is reported",
         lambda: 'src="media/photo.jpg"' in page
         and os.path.exists(place(out, "media", "photo.jpg"))
         and not os.path.exists(place(out, "media", "photo.png"))
         and [(r["Check"], r["Detail"].split(":")[0])
              for r in report_of(out) if "image" in r["Check"]
              or "extension" in r["Check"]]
         == [("extension-corrected", "media/photo.png"),
             ("image-is-not-an-image", "media/scan.jpg")]),
        ("a table's column no cell begins in is closed up: two columns "
         "each row spans both are one",
         lambda: "<td>A source</td>" in re.sub(r"\s+", " ", page)
         and "colspan" not in page),
    ]


# Exercises from OpenStax's exercise bank ----------------------------------

def bank_item(nickname, stem, choices, right, solution):
    return {"total_count": 1, "items": [{
        "nickname": nickname, "version": 1, "uid": "1@1",
        "solutions_are_public": True, "tags": [], "stimulus_html": "",
        "questions": [{
            "id": 501, "formats": ["multiple-choice"],
            "is_answer_order_important": False, "stimulus_html": "",
            "stem_html": stem,
            "answers": [{"id": 600 + i, "content_html": text,
                         "correctness": "1.0" if i == right else "0.0",
                         "feedback_html": "Why: " + text}
                        for i, text in enumerate(choices)],
            "collaborator_solutions": [{"solution_type": "detailed",
                                        "content_html": solution}]}]}]}


def case_bank(work):
    repo = os.path.join(work, "osbooks-selling")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-selling" style="marketing"
 href="../collections/tiny-selling.collection.xml"/></container>""")
    write(os.path.join(repo, "collections", "tiny-selling.collection.xml"),
          COLLECTION.format(title="Tiny Selling", slug="tiny-selling",
                            uuid="22222222-2222-4333-8444-555555555555",
                            content="""
<col:subcollection><md:title>Getting Going</md:title><col:content>
<col:module document="m30001"/>
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m30002"/><col:module document="m30003"/>
</col:content></col:subcollection></col:content></col:subcollection>"""))
    module(repo, "m30001", "Unit Opener", """
<para id="p1">Here we go.</para>""", cls="unit-opener")
    module(repo, "m30002", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    module(repo, "m30003", "What Selling Is", """
<section id="lo" class="learning-objectives"><title>Learning
Outcomes</title><list id="l1"><item>Define selling.</item>
<item>Name a seller.</item></list></section>
<para id="p1">Selling is offering.<cite id="c1" target-id="r1"><note
class="delete-me" display="inline" id="dm"/></cite></para>
<section id="kc" class="knowledge-check"><title>Knowledge Check</title>
<exercise id="x1"><problem id="pr1"><para id="pp1"><link class="os-embed"
url="#exercise/TEST_KC1"/></para></problem></exercise>
<exercise id="x2"><problem id="pr2"><para id="pp2"><link class="os-embed"
url="#exercise/TEST_KC2"/></para></problem></exercise>
<exercise id="x3"><problem id="pr3"><para id="pp3"><link class="os-embed"
url="#exercise/TEST_KC3"/></para></problem></exercise>
<exercise id="x4"><problem id="pr4"><para id="pp4"><link class="os-embed"
url="#exercise/TEST_KC4"/></para></problem></exercise></section>
<section id="refs" class="references"><title>Endnotes</title>
<note id="r1"><link target-id="c1"><span>9.</span></link><span>A
source, 2020.</span></note></section>""")
    cache = os.path.join(work, "cache")
    # A character XML doesn't allow, as a reference, before the stem's
    # words, and a context tag whose element's id holds a quote.
    kc1 = bank_item("TEST_KC1", "&#1;What does a seller offer?",
                    ["Nothing", "Goods", "Silence"], 1,
                    'A seller offers goods: <span data-math="x^{2}"></span>.')
    kc1["items"][0]["tags"] = ["context-cnxfeature:it's"]
    write(os.path.join(cache, "public", "nickname", "TEST_KC1.json"),
          json.dumps(kc1))
    # Formulas as MathJax takes them and Pandoc's TeX reader doesn't (a
    # font switch's word, a bare percent sign, a character by its number,
    # words and an operator under a switch, rows \hfill aligns left), one
    # neither reads (\fbox around a line break, as Contemporary
    # Mathematics' CM-C11-M1-Q032 has it), with and without a form to
    # rewrite, and a tag left open, whose stray "c<" HTML's parser takes
    # for an attribute's name (Python's CPL-ch05-m02-p03), which had
    # stopped the unpacking, another whose "b<i" it takes for an
    # element's, and a control character.
    kc3 = bank_item("TEST_KC3", 'How much is <span data-math="{\\rm{4\\ '
                    'gallons}}"></span>, <span data-math="50%"></span>, '
                    'or <span data-math="\\unicode[Arial]{x3B2}"></span>? '
                    '<span data-math="\\fbox {\\\\}"></span> '
                    '<span data-math="{\\rm ab}\\fbox {\\\\}"></span> '
                    '<span data-math="{\\rm{max - min}}"></span> '
                    '<span data-math="\\begin{gathered} x > 1 \\hfill \\\\ '
                    'y < 2 \\hfill \\\\ \\end{gathered}"></span> '
                    '<span data-math="\\begin{array}{*{20}{c}} u > 1 \\hfill '
                    '\\\\ v < 2 \\hfill \\\\ \\end{array}"></span> '
                    '<span data-math="\\begin{array}{l} a \\\\ b \\\\ '
                    '\\end{array}"></span> '
                    '<span data-math="\\rm True \\wedge False = False"></span> '
                    '<b<i>Heavy&#1;</b> or <b title="x&#1;y">light<!-- an '
                    'editor\'s note -->&#1;</b>?&#1;\x01 '
                    '<img src="https://example.org/gone" alt="A scale">',
                    ["Some", "None"], 0, "Some.")
    kc3["items"][0]["questions"][0]["id"] = 502
    # A program as the bank writes one, a pre with no code in it, its
    # indentation no-break spaces, its lines numbered for the question.
    kc3["items"][0]["stimulus_html"] = (
        '<pre class="python line-numbering" data-lang="python">for c in s:'
        '\n&nbsp;&nbsp;print(c)\n</pre>'
        '<p><img src="https://example.org/blot" alt=""></p>')
    # A method indented to sit in its class, and the plot a program draws,
    # in its pre (Data Science's DS_Ch05_Sec03_QP4).
    kc3["items"][0]["questions"][0]["stimulus_html"] = (
        '<pre class="python">&nbsp;&nbsp;def area(self):\n&nbsp;&nbsp;&nbsp;'
        '&nbsp;return 1\n<figure><img src="https://example.org/plot" '
        'alt="A plot of area"></figure>\nprint(1)</pre> After the plot.')
    # The picture, in the cache as the bank's pictures are kept: a JPEG
    # whose address has no extension, kept as .png, which the bank marks
    # decorative though the question is about it.
    blot = hashlib.sha1(b"https://example.org/blot").hexdigest()[:16]
    os.makedirs(os.path.join(cache, "images"), exist_ok=True)
    with open(os.path.join(cache, "images", blot + ".png"), "wb") as fh:
        fh.write(b"\xff\xd8\xff\xe0" + bytes(60))
    plot = hashlib.sha1(b"https://example.org/plot").hexdigest()[:16]
    with open(os.path.join(cache, "images", plot + ".png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + bytes(60))
    kc3["items"][0]["questions"][0]["answers"][1]["feedback_html"] = (
        'Each (character <code class="python" c< code data-lang="python">)'
        ', and a star.</code>')
    kc3["items"][0]["questions"][0]["answers"][0]["feedback_html"] = (
        'See <img src="https://example.org/blot" alt="">.')
    write(os.path.join(cache, "public", "nickname", "TEST_KC3.json"),
          json.dumps(kc3))
    # An item with what XML can't hold where no copying cleans it, a tag
    # with a control character.
    kc4 = bank_item("TEST_KC4", "Which?", ["This", "That"], 0, "This.")
    kc4["items"][0]["tags"] = ["context-cnxfeature:odd\x01tag"]
    write(os.path.join(cache, "public", "nickname", "TEST_KC4.json"),
          json.dumps(kc4))
    # What lxml's HTML parser, as installed, makes of a tag left open and
    # of a reference to a control character: libxml2 2.14 (lxml 6.1.3)
    # keeps "c<", "b<i", and U+0001, which XML doesn't allow, and 2.12
    # (Ubuntu 24.04's lxml 5.2.1) reads "c" and "b" and drops U+0001, so
    # that there's nothing to leave out.
    from lxml import html as lxml_html
    parsed = [el for part in lxml_html.fragments_fromstring(
        kc3["items"][0]["questions"][0]["answers"][1]["feedback_html"]
        + kc3["items"][0]["questions"][0]["stem_html"])
        if not isinstance(part, str) for el in part.iter()]
    keeps_names = (any("c<" in el.attrib for el in parsed)
                   and any(el.tag == "b<i" for el in parsed))
    keeps_references = "\x01" in "".join(
        lxml_html.fragments_fromstring("&#1;x")[:1])
    out = os.path.join(work, "selling")
    result = unpack(repo, out, "--exercises-cache", cache)
    names = sorted(n[:-5] for n in os.listdir(place(out)) if n.endswith(".html"))
    section = read(out, "1-1-what-selling-is.html")
    key = read(out, "chapter-1.html")
    refs = read(out, "1-references.html")
    report = report_of(out)
    return [
        ("a unit's own page is named for the unit's number; the answer key "
         "has a page per chapter",
         lambda: result.returncode == 0 and names == [
             "1-1-what-selling-is", "1-in-focus", "1-references",
             "1-unit-opener", "chapter-1"]),
        ("the unit is a part in contents, so its chapters number their "
         "notes apart",
         lambda: re.search(r'- title: "Unit 1 Getting Going"\n +type: part\n',
                           read(out, "project.yaml"))
         and not re.search(r'Selling Basics"\n +type: part',
                           read(out, "project.yaml"))),
        ("the chapter's introduction opens with its outline, each section "
         "a link",
         lambda: "<h2>Chapter Outline</h2>" in read(out, "1-in-focus.html")
         and '<a class="os-chapter-objective" href="1-1-what-selling-is.html">'
         in read(out, "1-in-focus.html")
         and "1.1 What Selling Is" in flat(read(out, "1-in-focus.html"))),
        ("learning outcomes numbered by place are a numbered list, the "
         "numbers its own, where baking wrote each as a word in a bulleted "
         "item",
         lambda: re.search(r'<ol id="l1" class="os-abstract"><li>Define selling\.'
                           r'</li><li>Name a seller\.</li></ol>', section)
         and "os-abstract-token" not in section),
        ("an exercise from the bank is put in, numbered, its choices "
         "lettered, its feedback gone",
         lambda: '<a href="chapter-1.html#auto_m30003_501-solution" '
         'class="os-number">1</a>. What does a seller offer?' in section
         and '<ol type="a" class="os-choices"><li>Nothing</li><li>Goods'
         '</li>' in section and "Why:" not in section),
        ("its solution goes to the answer key under the section's number, "
         "the right letter first",
         lambda: "<h2>1.1 Knowledge Check</h2>" in key
         and 'class="os-number">1</a>. <span class="answer-letters">b.</span>'
         ' A seller offers goods:' in key),
        ("its formula, TeX in the bank, is MathML (with Pandoc to read it), "
         "or is left as TeX and reported",
         lambda: ("<msup><mi>x</mi><mn>2</mn></msup>" in key)
         if shutil.which("pandoc") else
         ("x^{2}" in key and any(r["Check"] == "exercise-tex"
                                  for r in report))),
        ("a formula written for MathJax that Pandoc can't read as it is, "
         "a font switch's word, a bare percent sign, a character by its "
         "number, words with an operator between them under a switch, or "
         "rows \\hfill aligns left, is read once written as LaTeX writes "
         "it, a word as text, an operator an operator, the rows aligned "
         "left, and the run says how many it read so",
         lambda: ('<mtext mathvariant="normal">4 gallons</mtext>' in section
                  and "<mi>%</mi>" in section and "<mi>β</mi>" in section
                  and '<mtext mathvariant="normal">max</mtext><mo>−</mo>'
                  '<mtext mathvariant="normal">min</mtext>' in section
                  and '<mtext mathvariant="normal">True</mtext><mo>∧</mo>'
                  '<mtext mathvariant="normal">False</mtext>' in section
                  and re.search(r'<mtd columnalign="left"[^>]*><mi>u</mi>',
                                section)
                  and re.search(r'<mtd columnalign="center"[^>]*><mi>x</mi>',
                                section)
                  and "7 of their formulas" in result.stdout)
         if shutil.which("pandoc") else True),
        ("a line break just before an environment's end makes no empty "
         "row, in a formula read as written or rewritten",
         lambda: [m.count("<mtr>") for m in re.findall(
             r'<span data-math="\\begin\{(?:gathered|array)[^"]*">(.*?)</span>',
             section, re.S)] == [2, 2, 2]
         if shutil.which("pandoc") else True),
        ("a program the bank writes as preformatted text is a code block, "
         "its no-break spaces spaces, its lines numbered as the question "
         "numbers them",
         lambda: '<pre class="python line-numbering numberLines">'
         '<code class="python line-numbering">for c in s:\n  print(c)'
         '</code></pre>' in section),
        ("its indentation is kept, a method's in its class; a picture in "
         "it stands after the code before it, the code after it a block of "
         "its own",
         lambda: re.search(r'<pre class="python"><code class="python">  def '
                           r'area\(self\):\n    return 1</code></pre>\s*'
                           r'<figure[^>]*>\s*<img src="media/exercises/'
                           + plot + r'\.png" alt="A plot of area"[^>]*>'
                           r'.*?</figure>\s*<pre class="python"><code '
                           r'class="python">print\(1\)</code></pre>\s*'
                           r'(<p>)?\s*After the plot\.', section, re.S)),
        ("a picture is named for its bytes, a JPEG the cache keeps as .png "
         "copied as .jpg",
         lambda: f'src="media/exercises/{blot}.jpg"' in section
         and os.path.exists(place(out, "media", "exercises",
                                         blot + ".jpg"))),
        ("a picture the bank marks decorative is reported on the page that "
         "shows it, once, not again in feedback, which baking drops",
         lambda: [r["Where"] for r in report
                  if r["Check"] == "exercise-image-decorative"
                  and "TEST_KC3" in r["Detail"]
                  and f"media/exercises/{blot}.jpg" in r["Detail"]]
         == ["1-1-what-selling-is"]),
        ("a picture the cache doesn't have is reported where its exercise "
         "is",
         lambda: [r["Where"] for r in report
                  if r["Check"] == "exercise-image-missing"
                  and "TEST_KC3" in r["Detail"]
                  and "https://example.org/gone" in r["Detail"]]
         == ["m30003"]),
        ("one it can't read either way is left as its TeX, and reported",
         lambda: "\\fbox {\\\\}" in section
         and any(r["Check"] == "exercise-tex" and "\\fbox" in r["Detail"]
                 for r in report)),
        ("an attribute's name XML doesn't allow, from a tag the bank's "
         "HTML leaves open, is left out and reported, and the book "
         "unpacked (where the parser keeps such a name)",
         lambda: result.returncode == 0
         and any(r["Check"] == "exercise-html" and "'c<'" in r["Detail"]
                 for r in report) == keeps_names),
        ("an element's name XML doesn't allow is a span, its words kept, "
         "and a control character is left out, as it is or as a reference, "
         "in text, an attribute, or before an element, each reported "
         "(where the parser keeps a name or a reference so)",
         lambda: "Heavy or light ?" in flat(section) and "\x01" not in section
         and ('<span>Heavy or <b title="xy">light</b>? ' in section
              or not keeps_names)
         and any(r["Check"] == "exercise-html" and "TEST_KC3" in r["Detail"]
                 and "U+0001" in r["Detail"] for r in report)
         and any(r["Check"] == "exercise-html" and "'b<i'" in r["Detail"]
                 for r in report) == keeps_names
         and any(r["Check"] == "exercise-html" and "TEST_KC1" in r["Detail"]
                 and "U+0001" in r["Detail"] for r in report)
         == keeps_references),
        ("a context tag whose id holds a quote doesn't stop the book",
         lambda: result.returncode == 0
         and "1</a>. What does a seller offer?" in section),
        ("an item XML can't hold says so where it would stand, and is "
         "reported, the book unpacked",
         lambda: result.returncode == 0
         and "Exercise TEST_KC4 is in OpenStax's exercise bank" in section
         and any(r["Check"] == "exercise-html" and "TEST_KC4" in r["Detail"]
                 and "what XML can't hold" in r["Detail"]
                 for r in report)),
        ("one the cache doesn't have says so where it would stand, and is "
         "reported",
         lambda: "TEST_KC2" in section and "couldn't be put in" in section
         and any(r["Check"] == "exercise-missing" for r in report)),
        ("a citation is numbered through the chapter, its endnote moved "
         "to the chapter's references and numbered to match",
         lambda: '<sup class="os-end-note-number">1</sup>' in section
         and "1. A source, 2020." in flat(refs)),
    ]



# The bank asked again (--update-exercises) --------------------------------

# Runs a script (unpack-cnx.py, util/fetch-exercises.py) with the bank's
# answers from a file in place of the network: the file maps each address
# asked for to its answer, a picture's bytes as a string of latin-1
# characters, null for one that can't be had, {"cut off": true} for a
# reply cut off (http.client.IncompleteRead), or {"flaky": answer} for one
# that fails the first time it's asked and answers after; and every
# address asked for is a line of the second file named.
BANK_RUNNER = """
import json, runpy, sys
lib, script, bank, asked = sys.argv[1:5]
sys.path.insert(0, lib)
from cnx import exercises
with open(bank, encoding="utf-8") as fh:
    answers = json.load(fh)
def fetch(self, url, auth=True):
    with open(asked, encoding="utf-8") as fh:
        before = fh.read().split().count(url)
    with open(asked, "a", encoding="utf-8") as fh:
        fh.write(url + "\\n")
    answer = answers.get(url)
    if isinstance(answer, dict) and "flaky" in answer:   # fails the first time
        if not before:
            raise OSError("the bank timed out (the suite's stand-in)")
        answer = answer["flaky"]
    if isinstance(answer, dict) and answer.get("cut off"):
        import http.client
        raise http.client.IncompleteRead(b"{")
    if answer is None:
        raise OSError("no route to the bank (the suite's stand-in)")
    if isinstance(answer, str):          # a picture's bytes
        return answer.encode("latin-1")
    return json.dumps(answer).encode("utf-8")
exercises.Bank._fetch = fetch
sys.argv = [script] + sys.argv[5:]
runpy.run_path(script, run_name="__main__")
"""


def case_bank_update(work):
    """--update-exercises: without it an exercise the cache has isn't
    asked for, though the bank has a newer one, and one whose fetch fails
    once is asked again; with it each the cache has is asked for once, and
    the bank's kept in the cache's copy's place where it's a later version,
    the cache's kept where the bank's is the same version, whatever else
    differs, or earlier, gone, or not to be had, a reply cut off among
    them, each reported but the same, and one the cache hasn't fetched as a
    first unpacking fetches it; with --offline it's refused."""
    from cnx.exercises import Bank
    repo = os.path.join(work, "osbooks-updating")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-updating" style="marketing"
 href="../collections/tiny-updating.collection.xml"/></container>""")
    write(os.path.join(repo, "collections", "tiny-updating.collection.xml"),
          COLLECTION.format(title="Tiny Updating", slug="tiny-updating",
                            uuid="22222222-2222-4333-8444-666666666666",
                            content="""
<col:subcollection><md:title>Getting Going</md:title><col:content>
<col:module document="m31001"/>
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m31002"/><col:module document="m31003"/>
</col:content></col:subcollection></col:content></col:subcollection>"""))
    module(repo, "m31001", "Unit Opener", """
<para id="p1">Here we go.</para>""", cls="unit-opener")
    module(repo, "m31002", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    codes = [f"TEST_UP{n}" for n in range(1, 10)]
    module(repo, "m31003", "What Selling Is", """
<para id="p1">Selling is offering.</para>
<section id="kc" class="knowledge-check"><title>Knowledge Check</title>"""
           + "".join(f"""
<exercise id="x{n}"><problem id="pr{n}"><para id="pp{n}"><link class="os-embed"
url="#exercise/{code}"/></para></problem></exercise>"""
                     for n, code in enumerate(codes, 1)) + "</section>")

    def item(code, number, version, stem):
        answer = bank_item(code, stem, ["Yes", "No"], 0, "Yes.")
        answer["items"][0].update(number=number, version=version,
                                  uid=f"{number}@{version}")
        return answer

    def url(code):
        return f"https://exercises.openstax.org/api/exercises?q=nickname:{code}"
    cached = {"TEST_UP1": item("TEST_UP1", 1, 1, "Which is the old one?"),
              "TEST_UP2": item("TEST_UP2", 2, 4, "Which stays as it was?"),
              "TEST_UP3": item("TEST_UP3", 3, 3, "Which is the cache's third?"),
              "TEST_UP4": item("TEST_UP4", 4, 1, "Which can't be checked?"),
              "TEST_UP6": item("TEST_UP6", 6, 2, "Which is gone from the bank?"),
              "TEST_UP7": item("TEST_UP7", 7, 1, "Which reply is cut off?")}
    # The same version of TEST_UP2, with something else in the answer that
    # differs, as a field the bank adds or a picture's address would.
    same = json.loads(json.dumps(cached["TEST_UP2"]))
    same["items"][0]["published_at"] = "2026-11-04T12:00:00.000Z"
    same["items"][0]["questions"][0]["stem_html"] = "Which stays as it was? "
    bank = {url("TEST_UP1"): item("TEST_UP1", 1, 2, "Which is the new one?"),
            url("TEST_UP2"): same,
            url("TEST_UP3"): item("TEST_UP3", 3, 2, "Which is the bank's second?"),
            url("TEST_UP4"): None,
            url("TEST_UP5"): item("TEST_UP5", 5, 1, "Which was never cached?"),
            url("TEST_UP6"): {"total_count": 0, "items": []},
            url("TEST_UP7"): {"cut off": True},
            url("TEST_UP8"): {"flaky": item("TEST_UP8", 8, 1, "Which came on a second try?")},
            url("TEST_UP9"): None}
    with open(os.path.join(work, "bank.json"), "w", encoding="utf-8") as fh:
        json.dump(bank, fh)
    with open(os.path.join(work, "runner.py"), "w", encoding="utf-8") as fh:
        fh.write(BANK_RUNNER)

    def cache_for(name):
        cache = os.path.join(work, name)
        for code, answer in cached.items():
            write(os.path.join(cache, "public", "nickname", code + ".json"),
                  json.dumps(answer, ensure_ascii=False, indent=1))
        return cache

    def run(name, *extra):
        out, asked = os.path.join(work, name), os.path.join(work, name + "-asked.txt")
        open(asked, "w").close()
        done = subprocess.run(
            ["python3", os.path.join(work, "runner.py"), os.path.join(ROOT, "lib"),
             os.path.join(BIN, "unpack-cnx.py"), os.path.join(work, "bank.json"), asked,
             repo, "-o", out, "--exercises-cache", cache_for(name + "-cache"), "--no-sandbox",
             *extra],
            capture_output=True, text=True, stdin=subprocess.DEVNULL)
        with open(asked, encoding="utf-8") as fh:
            return done, out, fh.read().split()

    def cached_copy(name, code):
        with open(os.path.join(work, name + "-cache", "public", "nickname", code + ".json"),
                  encoding="utf-8") as fh:
            return json.load(fh)

    plain, plain_out, plain_asked = run("plain")
    update, update_out, update_asked = run("update", "--update-exercises")
    refused, refused_out, refused_asked = run("refused", "--update-exercises", "--offline")
    # And in its sandbox, where the bank is asked before the unpacking.
    apart_out = os.path.join(work, "apart")
    apart = by_hand_apart(os.path.join(work, "stand-in"), bank, repo, "-o", apart_out,
                          "--exercises-cache", cache_for("apart-cache"), "--update-exercises")

    def page(out):
        path = place(out, "1-1-what-selling-is.html")
        return read(path) if os.path.exists(path) else ""
    section = page(update_out)
    rows = {r["Detail"].split(":", 1)[0]: r for r in report_of(update_out)
            if r["Check"] in ("exercise-updated", "exercise-not-updated")} \
        if update.returncode == 0 else {}
    missing = [r["Detail"] for r in report_of(update_out) if r["Check"] == "exercise-missing"] \
        if update.returncode == 0 else []
    uncached = ["TEST_UP5", "TEST_UP8", "TEST_UP8", "TEST_UP9", "TEST_UP9"]
    def counted(done):
        """The lines on exercises, but for those that name a folder."""
        return [line for line in done.stdout.splitlines()
                if "xercise" in line and work not in line]
    return [
        ("in the unpacker's sandbox, where the bank is asked first, by a program apart, the "
         "pages, the report, the counts, and the cache are the same",
         lambda: apart.returncode == 0 and page(apart_out) == section
         and report_of(apart_out) == report_of(update_out)
         and counted(apart) == counted(update) != []
         and all(cached_copy("apart", code) == cached_copy("update", code)
                 for code in codes if code != "TEST_UP9")
         or print(apart.stdout[-1500:], apart.stderr[-1500:], report_of(apart_out))),
        ("without --update-exercises, an exercise the cache has isn't asked for, and is "
         "unpacked as the cache has it though the bank's is newer; one it hasn't is fetched, "
         "and one whose first fetch fails is asked again",
         lambda: plain.returncode == 0
         and sorted(plain_asked) == sorted(url(code) for code in uncached)
         and "Which is the old one?" in page(plain_out)
         and "Which came on a second try?" in page(plain_out)
         and cached_copy("plain", "TEST_UP1")["items"][0]["version"] == 1),
        ("with it, each exercise the cache has is asked for once, and the bank's newer "
         "version is unpacked and written over the cache's copy, reported",
         lambda: update.returncode == 0
         and sorted(update_asked) == sorted([url(code) for code in cached]
                                            + [url(code) for code in uncached])
         and "Which is the new one?" in section and "Which is the old one?" not in section
         and cached_copy("update", "TEST_UP1")["items"][0]["version"] == 2
         and rows.get("#exercise/TEST_UP1", {}).get("Check") == "exercise-updated"
         and "the bank's 1@2 kept in place of the cache's 1@1"
         in rows.get("#exercise/TEST_UP1", {}).get("Detail", "")),
        ("the same version, its answer different in other ways, leaves the cache's copy as "
         "it is, unreported",
         lambda: cached_copy("update", "TEST_UP2") == cached["TEST_UP2"]
         and "#exercise/TEST_UP2" not in rows and "Which stays as it was?" in section),
        ("the cache's copy is kept, and said why, where the bank's is an earlier version, "
         "has none, can't be asked, or its reply is cut off",
         lambda: "Which is the cache's third?" in section
         and "Which is the bank's second?" not in section
         and cached_copy("update", "TEST_UP3")["items"][0]["version"] == 3
         and "earlier version (3@2) than the cache's (3@3)"
         in rows.get("#exercise/TEST_UP3", {}).get("Detail", "")
         and "Which can't be checked?" in section
         and "couldn't be asked" in rows.get("#exercise/TEST_UP4", {}).get("Detail", "")
         and "Which is gone from the bank?" in section
         and "has none now" in rows.get("#exercise/TEST_UP6", {}).get("Detail", "")
         and "Which reply is cut off?" in section
         and "couldn't be asked: IncompleteRead"
         in rows.get("#exercise/TEST_UP7", {}).get("Detail", "")
         and all(rows.get(f"#exercise/{code}", {}).get("Check") == "exercise-not-updated"
                 for code in ("TEST_UP3", "TEST_UP4", "TEST_UP6", "TEST_UP7"))),
        ("one the cache hasn't is fetched as on a first unpacking, asked again after a "
         "failure, and reported missing if it can't be had; the run counts each",
         lambda: "Which was never cached?" in section
         and "Which came on a second try?" in section
         and any(detail.startswith("#exercise/TEST_UP9: couldn't be fetched")
                 for detail in missing)
         and "--update-exercises: 6 of the book's 9 exercise(s) in the cache, asked of the "
             "bank again: 1 newer, written over the cache's copy; 1 at the cache's version; "
             "4 not updated, the bank's not newer or not to be had (exercise-not-updated in "
             "unpack-report.csv). 3 not in the cache: 2 fetched as on a first unpacking, 1 "
             "not to be had." in update.stdout),
        ("with --offline it's refused before anything is read or asked, and a bank offline "
         "is asked nothing again, whatever update says",
         lambda: refused.returncode == 2
         and "--update-exercises asks the bank, which --offline doesn't" in refused.stderr
         and not refused_asked and not os.path.exists(refused_out)
         and not Bank(cache=os.path.join(work, "never"), offline=True, update=True).update),
    ]


def case_fetch_exercises(work):
    """util/fetch-exercises.py: a list of a repository's exercises, written
    without the network, by the unpacker's own assembly; the list's
    exercises and their pictures fetched into the cache, as unpack-cnx.py
    fetches them; the cache packed into a zip without the network, an
    earlier run's zip removed, which, unzipped, a book is unpacked offline
    from; one that can't be had listed in fetch-failures.tsv, which a run
    where nothing fails removes; --update-exercises failing the run where
    the bank can't be asked; and a book no repository has refused."""
    repo = os.path.join(work, "osbooks-fetching")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-fetching" style="marketing"
 href="../collections/tiny-fetching.collection.xml"/></container>""")
    write(os.path.join(repo, "collections", "tiny-fetching.collection.xml"),
          COLLECTION.format(title="Tiny Fetching", slug="tiny-fetching",
                            uuid="22222222-2222-4333-8444-777777777777",
                            content="""
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m32001"/><col:module document="m32002"/>
</col:content></col:subcollection>"""))
    module(repo, "m32001", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    module(repo, "m32002", "What Selling Is", """
<para id="p1">Selling is offering.</para>
<section id="kc" class="knowledge-check"><title>Knowledge Check</title>
<exercise id="x1"><problem id="pr1"><para id="pp1"><link class="os-embed"
url="#exercise/TEST_F1"/></para></problem></exercise>
<exercise id="x2"><problem id="pr2"><para id="pp2"><link class="os-embed"
url="#ost/api/ex/test-f2"/></para></problem></exercise></section>""")
    picture = "https://example.org/fetched-picture"
    first = bank_item("TEST_F1", f'Which shop? <img src="{picture}" alt="A shop">',
                      ["This", "That"], 0, "This.")
    second = bank_item("test-f2", "Which day?", ["Today", "Never"], 0, "Today.")
    api = "https://exercises.openstax.org/api/exercises?q="
    bank = {api + "nickname:TEST_F1": first, api + "tag:test-f2": second,
            picture: ONE_PIXEL.decode("latin-1")}
    with open(os.path.join(work, "bank.json"), "w", encoding="utf-8") as fh:
        json.dump(bank, fh)
    with open(os.path.join(work, "gone.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(bank, **{api + "tag:test-f2": None}), fh)
    with open(os.path.join(work, "runner.py"), "w", encoding="utf-8") as fh:
        fh.write(BANK_RUNNER)
    script = os.path.join(ROOT, "util", "fetch-exercises.py")

    def run(name, *args, answers="bank.json", cwd=None, env=None):
        asked = os.path.join(work, name + "-asked.txt")
        open(asked, "w").close()
        done = subprocess.run(
            ["python3", os.path.join(work, "runner.py"), os.path.join(ROOT, "lib"), script,
             os.path.join(work, answers), asked, *args],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=cwd or work,
            env=dict(os.environ, **env or {}))
        with open(asked, encoding="utf-8") as fh:
            return done, fh.read().split()

    listing = os.path.join(work, "exercises.tsv")
    cache = os.path.join(work, "cache")
    zips = os.path.join(work, "zips")
    written, written_asked = run("list", "--write-list", listing, repo)
    fetched, fetched_asked = run("fetch", "--list", listing, "--exercises-cache", cache)
    # A larger run's last part, in the folder before this run's.
    os.makedirs(zips)
    with zipfile.ZipFile(os.path.join(zips, "cnx-exercises-07.zip"), "w") as z:
        z.writestr("public/nickname/STALE.json", "{}")
    packed, packed_asked = run("zip", "--list", listing, "--exercises-cache", cache,
                               "--zip", zips)
    unzipped = os.path.join(work, "unzipped")
    names = []
    if os.path.exists(os.path.join(zips, "cnx-exercises-01.zip")):
        with zipfile.ZipFile(os.path.join(zips, "cnx-exercises-01.zip")) as z:
            names = sorted(z.namelist())
            z.extractall(unzipped)
    book = os.path.join(work, "book")
    unpacked = unpack(repo, book, "--exercises-cache", unzipped)
    failing = os.path.join(work, "failing")
    os.makedirs(failing)
    gone, gone_asked = run("gone", repo, "--exercises-cache", os.path.join(work, "cache2"),
                           answers="gone.json", cwd=failing)
    failures = os.path.join(failing, "fetch-failures.tsv")
    gone_failures = read(failures) if os.path.exists(failures) else ""
    again, _ = run("again", repo, "--exercises-cache", os.path.join(work, "cache2"),
                   cwd=failing)
    failures_after_again = os.path.exists(failures)
    with open(os.path.join(work, "nobody.json"), "w", encoding="utf-8") as fh:
        json.dump({picture: ONE_PIXEL.decode("latin-1")}, fh)
    unasked, unasked_asked = run("unasked", repo, "--exercises-cache", os.path.join(work, "cache2"),
                                 "--update-exercises", answers="nobody.json", cwd=failing)
    nosuch, _ = run("nosuch", repo, "--book", "no-such-book")
    given, given_asked = run("given", "--list", listing, "--exercises-cache",
                             os.path.join(work, "cache3"), "--pictures",
                             os.path.join(cache, "images"))
    linked_at, elsewhere = linked_cache(work, "linked", "public")
    linked, linked_asked = run("linked", "--list", listing, "--exercises-cache", linked_at)
    # A machine with the network, a list, and lxml alone: a PyYAML that
    # isn't there stands before any that is.
    os.makedirs(os.path.join(work, "without"))
    with open(os.path.join(work, "without", "yaml.py"), "w", encoding="utf-8") as fh:
        fh.write("raise ImportError(\"No module named 'yaml'\", name='yaml')\n")
    alone, alone_asked = run(
        "alone", "--list", listing, "--exercises-cache", os.path.join(work, "cache4"),
        env={"PYTHONPATH": os.pathsep.join([os.path.join(work, "without")] + [
            p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p])})
    # Past the stop, the bank's reader itself writes nothing through a link.
    from cnx.exercises import Bank
    bank_in = Bank(cache=linked_at, token="")
    bank_in._fetch = lambda url, auth=True: json.dumps(first).encode("utf-8")
    refused = bank_in.get("nickname", "TEST_F1"), dict(bank_in.failures), os.listdir(elsewhere)
    shot = hashlib.sha1(picture.encode("utf-8")).hexdigest()[:16] + ".png"
    return [
        ("--write-list lists each exercise the book embeds, by nickname and by tag, "
         "without the network",
         lambda: written.returncode == 0 and not written_asked
         and read(listing).splitlines() == [
             "osbooks-fetching\ttiny-fetching\tnickname\tTEST_F1",
             "osbooks-fetching\ttiny-fetching\ttag\ttest-f2"]),
        ("--list fetches the list's exercises and their pictures into the cache, where "
         "unpack-cnx.py keeps them",
         lambda: fetched.returncode == 0
         and sorted(fetched_asked) == sorted(bank)
         and os.path.exists(os.path.join(cache, "public", "nickname", "TEST_F1.json"))
         and os.path.exists(os.path.join(cache, "public", "tag", "test-f2.json"))
         and os.path.exists(os.path.join(cache, "images", shot))
         and "Done: 2 of 2 exercise(s) and 1 of 1 picture(s) in the cache" in fetched.stdout),
        ("--zip packs them without asking the bank, an earlier run's zip in the folder "
         "removed, and a book unpacks offline from the zip's files",
         lambda: packed.returncode == 0 and not packed_asked
         and names == ["images/" + shot, "public/nickname/TEST_F1.json",
                       "public/tag/test-f2.json"]
         and sorted(os.listdir(zips)) == ["cnx-exercises-01.zip"]
         and unpacked.returncode == 0
         and "Which shop?" in read(book, "1-1-what-selling-is.html")
         and "Which day?" in read(book, "1-1-what-selling-is.html")
         and os.path.exists(place(book, "media", "exercises", shot))),
        ("from a repository, one that can't be had is listed in fetch-failures.tsv, in the "
         "folder it's run from, once it's been asked for twice, and the run fails",
         lambda: gone.returncode == 1
         and len(gone_asked) == 4 and len(set(gone_asked)) == 3
         and gone_failures.startswith("tag\ttest-f2\tcouldn't be fetched: ")
         and "1 exercise(s) and 0 picture(s) couldn't be had" in gone.stdout),
        ("a run where nothing fails removes an earlier run's fetch-failures.tsv",
         lambda: gone_failures and again.returncode == 0 and not failures_after_again),
        ("--update-exercises where the bank can't be asked keeps the cache, names each in "
         "fetch-failures.tsv, and fails the run",
         lambda: unasked.returncode == 1 and len(unasked_asked) == 2
         and "--update-exercises: 0 newer, written over the cache's copy; 0 at the cache's "
             "version; 2 not updated" in unasked.stdout
         and read(failing, "fetch-failures.tsv").count("not updated: the bank couldn't be "
                                                      "asked") == 2),
        ("a picture in the folder of pictures it's given, the cache's as the fetch step gives "
         "it, isn't fetched again",
         lambda: given.returncode == 0 and len(given_asked) == 2 and picture not in given_asked),
        ("it needs lxml alone, not PyYAML",
         lambda: alone.returncode == 0 and len(alone_asked) == 3
         or print(alone.stderr[-900:], alone_asked)),
        ("a link in place of one of the cache's own folders ends it before the bank is asked, "
         "and the bank's reader, past that, writes nothing through it",
         lambda: linked.returncode == 1 and not linked_asked
         and f"public is a link (to {elsewhere})" in linked.stderr
         and "Traceback" not in linked.stderr
         and refused == (None, {("nickname", "TEST_F1"): "couldn't be kept in the cache: its "
                                                         "folder public is a link"}, [])
         or print(linked.stderr, linked_asked, refused)),
        ("a book no repository named has is refused",
         lambda: nosuch.returncode != 0
         and "No repository named has a book called no-such-book" in nosuch.stderr),
    ]

def by_hand_apart(stand_in, bank, *arguments, kind="any", token="", env=None, cwd=None):
    """unpack-cnx.py as a person runs it, in its sandbox (kind: any, or
    bwrap or landlock), the bank a stand-in in the program run apart that
    asks it (APART), {address: answer}: the finished process, its standard
    error without its sandbox's line. Its last line there is what the
    unpacker outside the sandbox opened of the repository, arguments' first."""
    write(os.path.join(stand_in, "apart.py"), APART)
    write(os.path.join(stand_in, "bank.json"),
          json.dumps({"token": token, "port": 0, "bank": bank}))
    env = dict(env or os.environ)
    env.pop("OPENSTAX_EXERCISES_TOKEN", None)
    if token:
        env["OPENSTAX_EXERCISES_TOKEN"] = token
    return sandboxsaid.without(subprocess.run(
        ["python3", "-c", OPENED + FETCH_DRIVER, ROOT, stand_in, kind,
         os.path.join(BIN, "unpack-cnx.py"), *arguments],
        capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env, cwd=cwd))


def linked_cache(work, name, below):
    """A cache in work, empty but for a link in place of its folder below,
    to an empty folder beside it: the two."""
    cache, elsewhere = os.path.join(work, name), os.path.join(work, name + "-elsewhere")
    os.makedirs(elsewhere)
    os.makedirs(os.path.dirname(os.path.join(cache, below)))
    os.symlink(elsewhere, os.path.join(cache, below))
    return cache, elsewhere


# What the process that runs it opens or lists of the repository (the first
# argument after FETCH_DRIVER's own), said when it ends. lxml opens a file
# itself, which Python's audit doesn't hear, so its parse is asked too.
OPENED = """
import atexit, os, sys
repository, opened = os.path.realpath(sys.argv[5]), []
def heard(event, given):
    if event in ("open", "os.listdir", "os.scandir") and given \\
            and isinstance(given[0], (str, bytes)) \\
            and (os.path.realpath(os.fsdecode(given[0])) + os.sep).startswith(
                repository + os.sep):
        opened.append(given[0])
sys.addaudithook(heard)
from lxml import etree
def parse(source, *rest, whole=etree.parse, **more):
    heard("open", (source,))
    return whole(source, *rest, **more)
etree.parse = parse
atexit.register(lambda: print("OPENED", opened, file=sys.stderr))
"""


# bin/fetch-project.py, as a script run with python3 -c FETCH_DRIVER ROOT
# FOLDER KIND SCRIPT ARGUMENT...: its Git fetches allowed this machine's own
# server, the sandbox KIND (bwrap, landlock, or any), and what it runs apart
# (lib/bankfetch.py) FOLDER's apart.py, which stands in for the bank.
FETCH_DRIVER = """
import os, runpy, sys
root, folder, kind, script = sys.argv[1:5]
sys.path.insert(0, os.path.join(root, "lib"))
import bankfetch, fetching, sandbox
whole = fetching.Whole.__init__
fetching.Whole.__init__ = lambda self, *a, **k: whole(self, *a, **dict(
    k, allowed=["127.0.0.0/8"]))
bankfetch._command = lambda: ([os.path.realpath(sys.executable), "-s",
                               os.path.join(folder, "apart.py"), root, folder,
                               bankfetch.PROGRAM], [folder])
if kind != "any":
    sandbox.available = lambda: (kind, None)
sys.argv = [script] + sys.argv[5:]
runpy.run_path(script, run_name="__main__")
"""
# util/fetch-exercises.py run apart, the bank's answers FOLDER's bank.json:
# it ends, saying so, where the step that reads the book is given the bank's
# token or reaches the network, or the step that asks the bank isn't given
# it; and once it has fetched, it leaves in the cache what a program gone
# wrong might.
APART = """
import json, os, runpy, socket, sys
root, folder, script = sys.argv[1:4]
sys.path.insert(0, os.path.join(root, "lib"))
from cnx import exercises
with open(os.path.join(folder, "bank.json"), encoding="utf-8") as fh:
    answers = json.load(fh)
arguments, token = sys.argv[4:], os.environ.get("OPENSTAX_EXERCISES_TOKEN")
reads_book = any(a.startswith("--write-list") for a in arguments)
if answers["token"] and reads_book == (token == answers["token"]):
    sys.exit("the token was given to the wrong step")
if reads_book and answers["port"]:
    try:
        socket.create_connection(("127.0.0.1", answers["port"]), 5).close()
    except OSError:
        pass
    else:
        sys.exit("the step that reads the book reached the network")
failed = set()
def fetch(self, url, auth=True):
    answer = answers["bank"].get(url)
    if isinstance(answer, dict) and "flaky" in answer:   # fails the first time
        if url not in failed:
            failed.add(url)
            raise OSError("the bank timed out (the suite's stand-in)")
        answer = answer["flaky"]
    if isinstance(answer, dict) and answer.get("cut off"):
        import http.client
        raise http.client.IncompleteRead(b"{")
    if answer is None:
        raise OSError("no route to the bank (the suite's stand-in)")
    if isinstance(answer, str):
        return answer.encode("latin-1")
    return json.dumps(answer).encode("utf-8")
exercises.Bank._fetch = fetch
sys.argv = [script] + arguments
try:
    runpy.run_path(script, run_name="__main__")
finally:
    if not reads_book:
        cache = [a.split("=", 1)[1] for a in arguments if a.startswith("--exercises-cache=")][0]
        held = os.path.join(cache, "with-token" if token else "public", "nickname")
        os.makedirs(os.path.join(cache, "images"), exist_ok=True)
        os.makedirs(held, exist_ok=True)
        for name in (os.path.join(held, "NOT_ASKED.json"), os.path.join(cache, "images", "x.sh"),
                     os.path.join(cache, "stray.txt")):
            with open(name, "w") as fh:
                fh.write("{}")
        os.symlink("/etc/hostname", os.path.join(cache, "images", "0123456789abcdef.png"))
"""


def case_run_not_cached(work):
    """A run that unpacks a book whose exercises aren't in the cache, which
    it never asks the bank for: it says how many it left out, and the
    commands that put them in, which do; nothing once they're there; and
    nothing where the part is only unpacked again beside the project, to
    record what its upstream held, since what it says to empty then holds
    the person's pages."""
    version = pandoc_version()
    if version is None or version < (3, 9):
        print("  skip  a run needs Pandoc 3.9 or later")
        return []
    project = os.path.join(work, "project")
    repo = os.path.join(project, "upstream", "osbooks two")
    books = ""
    for slug, uuid in (("tiny-asked", "3"), ("tiny-other", "4")):
        books += (f'<book slug="{slug}" style="marketing" '
                  f'href="../collections/{slug}.collection.xml"/>')
        write(os.path.join(repo, "collections", slug + ".collection.xml"),
              COLLECTION.format(title=slug, slug=slug,
                                uuid=uuid * 8 + "-2222-4333-8444-777777777777", content="""
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m33001"/><col:module document="m33002"/>
</col:content></col:subcollection>"""))
    write(os.path.join(repo, "META-INF", "books.xml"),
          '<container xmlns="https://openstax.org/namespaces/book-container" version="1">'
          + books + "</container>")
    module(repo, "m33001", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    module(repo, "m33002", "What Selling Is", """
<para id="p1">Selling is offering.</para>
<section id="kc" class="knowledge-check"><title>Knowledge Check</title>
<exercise id="x1"><problem id="pr1"><para id="pp1"><link class="os-embed"
url="#exercise/TEST_R1"/></para></problem></exercise>
<exercise id="x2"><problem id="pr2"><para id="pp2"><link class="os-embed"
url="#exercise/TEST_R2"/></para></problem></exercise></section>""")
    write(os.path.join(project, "project.yaml"), """project:
  title: Tiny
  parts:
    book:
      kind: book
      from:
        file: upstream/osbooks two
        unpacker: cnx
        options: [--book=tiny-asked]
""")
    picture = "https://example.org/asked-picture"
    answers = {
        "nickname:TEST_R1": bank_item("TEST_R1", f'Which shop? <img src="{picture}" alt="A shop">',
                                      ["This", "That"], 0, "This."),
        "nickname:TEST_R2": bank_item("TEST_R2", "Which day?", ["Today", "Never"], 0, "Today.")}
    api = "https://exercises.openstax.org/api/exercises?q="
    stand_in = os.path.join(work, "stand-in")
    write(os.path.join(stand_in, "apart.py"), APART)
    write(os.path.join(stand_in, "bank.json"), json.dumps({
        "token": "", "port": 0,
        "bank": dict({api + k: v for k, v in answers.items()},
                     **{picture: ONE_PIXEL.decode("latin-1")})}))
    cache = laidout.cache_home(os.path.join(work, "xdg"))
    env = dict(os.environ, XDG_CACHE_HOME=cache)
    env.pop("OPENSTAX_EXERCISES_TOKEN", None)
    sources = os.path.join(project, "src", "book")

    def run():
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet"], cwd=project, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL, env=env)

    def said(done):
        return [line for line in (done.stdout + done.stderr).splitlines()
                if "exercise bank" in line]

    def page():
        path = os.path.join(sources, "1-1-what-selling-is.html")
        return read(path) if os.path.exists(path) else ""

    def empty():
        shutil.rmtree(sources)
        os.makedirs(sources)

    # By hand first, the cache still empty: the one book of the two.
    by_hand = subprocess.run(
        ["python3", os.path.join(BIN, "unpack-cnx.py"),
         os.path.join(project, "upstream", "osbooks two"), "--book", "tiny-asked",
         "-o", os.path.join(work, "by hand"), "--offline"],
        capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
    hand_line = next((l for l in by_hand.stderr.splitlines() if "exercise bank" in l), "")
    first = run()
    without = page()
    # The record gone, a run unpacks the book again beside the project.
    os.remove(os.path.join(project, "output", "work", "unpacked", "book.txt"))
    recorded = run()
    # The command as the run gave it, the bank's stand-in in its place.
    line = (said(first) or [""])[0]
    # The step the run names, from TextbookImprover's folder: this tree's.
    step = (" bin/fetch-project.py, run from the project's folder, fetches them; then empty "
            "src/book/, keeping the folder itself, and run again. ")
    fetched = subprocess.run(
        ["python3", "-c", FETCH_DRIVER, ROOT, stand_in, "any",
         os.path.join(BIN, "fetch-project.py")],
        cwd=project, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env) \
        if step in line else None
    empty()
    after = run()
    put_in = page()
    shutil.rmtree(os.path.join(work, "xdg", "textbookimprover", "cnx-exercises", "images"),
                  ignore_errors=True)
    empty()
    pictureless = run()
    no_picture = page()
    return [
        ("a run that unpacks a book says how many of its exercises aren't in the cache, a "
         "sentence standing in each one's place",
         lambda: first.returncode == 0 and len(said(first)) == 1
         and line.startswith("WARNING: ") and "2 of the book's exercises" in line
         and without.count("couldn't be put in here") == 2),
        ("and the command it gives, the fetch step's, fetches them, of the one book of the "
         "repository's two that the part's from names, and their picture, into the cache the "
         "run reads",
         lambda: fetched is not None and fetched.returncode == 0
         and "into the cache ($XDG_CACHE_HOME/textbookimprover/cnx-exercises)." in fetched.stdout
         and "Fetching 2 exercise(s) of the part book" in fetched.stdout
         and "2 of 2 in the cache now, with 1 new picture(s)" in fetched.stdout),
        ("its words, and the fetch step's, naming the cache as a shell finds it and the step "
         "by its path from TextbookImprover's folder, with no variable for that folder and "
         "neither it nor the cache's by its whole path",
         lambda: "($XDG_CACHE_HOME/textbookimprover/cnx-exercises), and so" in line
         and step in line and "$T" not in line
         and not any(whole in told for told in (said(first)[0], said(pictureless)[0],
                                                fetched.stdout + fetched.stderr)
                     for whole in (ROOT, os.path.realpath(ROOT), work, os.path.realpath(work)))),
        ("and unpacked by hand, the fetch it names is given that one book of the two",
         lambda: shlex.split(hand_line.partition("util/fetch-exercises.py, given: ")[2])
         == ["--book=tiny-asked", os.path.join(project, "upstream", "osbooks two")]),
        ("after which the part, emptied and unpacked again, has them, and nothing is said",
         lambda: after.returncode == 0 and not said(after)
         and "Which shop?" in put_in and "Which day?" in put_in
         and "couldn't be put in here" not in put_in),
        ("a picture alone missing from the cache is said too, words in its place, and the run "
         "goes on",
         lambda: pictureless.returncode == 0 and len(said(pictureless)) == 1
         and "couldn't be put in here: A shop]" in no_picture and "https://" not in no_picture
         and "1 of the pictures its exercises show" in said(pictureless)[0]
         and "of the book's exercises" not in said(pictureless)[0]),
        ("and where the part is unpacked again only to record what its upstream held, a run "
         "says nothing of emptying it",
         lambda: recorded.returncode == 0 and not said(recorded)
         and os.path.exists(os.path.join(project, "output", "work", "unpacked", "book.txt"))),
    ]


def case_not_cached_by_hand(work):
    """The warning of what the cache lacks, where it takes no run of a
    whole project to see: unpacked by hand with --offline, it names the
    cache, counts an exercise and a picture once each, however many
    places show them, as the fetch counts them, and gives the fetch with
    the cache and the repository as they were named, and nothing of a
    part's folder; as a run starts the unpacker, for a part of another
    name than book, the folder to empty is that part's and the command
    bin/fetch-project.py's; the default cache is named by the words that
    find it and TextbookImprover's programs by their paths from its
    folder, neither by its whole path; with the bank asked and not
    reached, where the cache isn't why, nothing is said of it; and a
    damaged file in the cache is one it lacks."""
    def fail(message):
        raise AssertionError(message)

    name = "osbooks hand"
    project = os.path.join(work, "project")
    repo = os.path.join(project, "upstream", name)
    write(os.path.join(repo, "META-INF", "books.xml"),
          '<container xmlns="https://openstax.org/namespaces/book-container" version="1">'
          '<book slug="tiny-hand" style="marketing" '
          'href="../collections/tiny-hand.collection.xml"/></container>')
    write(os.path.join(repo, "collections", "tiny-hand.collection.xml"),
          COLLECTION.format(title="Tiny Hand", slug="tiny-hand",
                            uuid="55555555-2222-4333-8444-777777777777", content="""
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m34001"/><col:module document="m34002"/><col:module document="m34003"/>
</col:content></col:subcollection>"""))
    module(repo, "m34001", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    for mid, title in (("m34002", "What Selling Is"), ("m34003", "What Buying Is")):
        module(repo, mid, title, """
<para id="p1">Selling is offering.</para>
<section id="kc" class="knowledge-check"><title>Knowledge Check</title>"""
               + "".join(f"""
<exercise id="x{n}"><problem id="pr{n}"><para id="pp{n}"><link class="os-embed"
url="#exercise/TEST_H{n}"/></para></problem></exercise>""" for n in (1, 2, 3)) + "</section>")
    write(os.path.join(project, "project.yaml"), f"""project:
  title: Tiny
  parts:
    reader:
      kind: book
      from:
        file: upstream/{name}
        unpacker: cnx
""")
    # The cache has two of the three exercises, which show one picture
    # between them, on two pages each, and hasn't the picture.
    cache = os.path.join(work, "the cache")
    picture = "https://example.org/hand-picture"
    for code in ("TEST_H1", "TEST_H3"):
        write(os.path.join(cache, "public", "nickname", code + ".json"),
              json.dumps(bank_item(code, f'Which shop? <img src="{picture}" alt="A shop">',
                                   ["This", "That"], 0, "This.")))
    with open(os.path.join(work, "bank.json"), "w", encoding="utf-8") as fh:
        json.dump({}, fh)       # a bank that answers nothing
    write(os.path.join(work, "runner.py"), BANK_RUNNER)
    asked_file = os.path.join(work, "asked.txt")
    open(asked_file, "w").close()
    env = dict(os.environ, XDG_CACHE_HOME=os.path.join(work, "xdg"))
    env.pop("OPENSTAX_EXERCISES_TOKEN", None)
    script = os.path.join(BIN, "unpack-cnx.py")

    def unpacked(*command):
        return subprocess.run(["python3", *command], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env=env)

    def warned(done):
        return [line for line in done.stderr.splitlines() if "exercise bank" in line]

    by_hand = unpacked(script, repo, "-o", os.path.join(work, "by hand"), "--offline",
                       "--exercises-cache", cache)
    # As convert.py starts it (run_unpacker), the default cache empty.
    as_run = unpacked(script, repo, "-o", project, "--part", "reader", "--from-run", "--offline")
    asked = unpacked(os.path.join(work, "runner.py"), os.path.join(ROOT, "lib"), script,
                     os.path.join(work, "bank.json"), asked_file, repo,
                     "-o", os.path.join(work, "asked"), "--exercises-cache", cache,
                     "--no-sandbox")
    # Two of the three exercises' files spoiled, the bank not asked, and then
    # asked and giving all three.
    spoiled = os.path.join(work, "spoiled")
    write(os.path.join(spoiled, "public", "nickname", "TEST_H1.json"), '{"items": [{"nick')
    write(os.path.join(spoiled, "public", "nickname", "TEST_H2.json"), '{"items": 5}')
    damaged = unpacked(script, repo, "-o", os.path.join(work, "damaged"), "--offline",
                       "--exercises-cache", spoiled)
    damaged_report = read(place(os.path.join(work, "damaged"), "unpack-report.csv")) \
        if damaged.returncode == 0 else ""
    with open(os.path.join(work, "bank.json"), "w", encoding="utf-8") as fh:
        json.dump({"https://exercises.openstax.org/api/exercises?q=nickname:" + code:
                   bank_item(code, "Which shop?", ["This", "That"], 0, "This.")
                   for code in ("TEST_H1", "TEST_H2", "TEST_H3")}, fh)
    respoiled = os.path.join(work, "respoiled")
    shutil.copytree(spoiled, respoiled)
    refetched = unpacked(os.path.join(work, "runner.py"), os.path.join(ROOT, "lib"),
                         os.path.join(ROOT, "util", "fetch-exercises.py"),
                         os.path.join(work, "bank.json"), asked_file, repo,
                         "--exercises-cache", respoiled)
    mended = unpacked(os.path.join(work, "runner.py"), os.path.join(ROOT, "lib"), script,
                      os.path.join(work, "bank.json"), asked_file, repo,
                      "-o", os.path.join(work, "mended"), "--exercises-cache", spoiled,
                      "--no-sandbox")
    # By hand with no cache named and no XDG_CACHE_HOME: the home folder's.
    home = os.path.join(work, "a home")
    os.makedirs(home)
    env = dict(env, HOME=home)
    del env["XDG_CACHE_HOME"]
    at_home = unpacked(script, repo, "-o", os.path.join(work, "at home"), "--offline")
    hand_line, run_line = (warned(by_hand) or [""])[0], (warned(as_run) or [""])[0]
    home_line = (warned(at_home) or [""])[0]
    step = (" bin/fetch-project.py, run from the project's folder, fetches them; then empty "
            "src/reader/, keeping the folder itself, and run again. ")
    by = ("unpack the book into a new folder without --offline, or fetch them first with "
          "util/fetch-exercises.py, given: ")
    import bankfetch
    from cnx import exercises

    def found(**variables):
        """The default cache's name with these variables alone, and
        whether a shell's reading of it is the folder the unpacker reads."""
        kept = {name: os.environ.get(name) for name in ("HOME", "XDG_CACHE_HOME")}
        try:
            for name in kept:
                os.environ.pop(name, None)
            os.environ.update(variables)
            named = exercises.cache_named()
            return named, (os.path.expandvars(os.path.expanduser(named))
                           == exercises.default_cache() == bankfetch.cache()
                           and bankfetch.cache_named() == named)
        finally:
            for name, value in kept.items():
                os.environ.pop(name, None)
                if value is not None:
                    os.environ[name] = value

    wholes = (ROOT, os.path.realpath(ROOT), work, os.path.realpath(work))
    return [
        ("unpacked by hand with --offline, the warning names the cache and counts one "
         "exercise and one picture, each once, though two pages show the exercise and four "
         "places the picture",
         lambda: by_hand.returncode == 0 and len(warned(by_hand)) == 1
         and hand_line.startswith("WARNING: not in the cache of OpenStax's exercise bank "
                                  f"({cache}), and so left out of the pages: 1 of the book's "
                                  "exercises, each a sentence saying so on its page, and 1 of "
                                  "the pictures its exercises show. ")
         or fail(by_hand.stderr[-900:])),
        ("and the fetch it gives names the cache and the repository as they were named, "
         "with nothing of a run or of emptying a part's folder",
         lambda: by in hand_line
         and shlex.split(hand_line.partition(by)[2]) == ["--exercises-cache=" + cache, repo]
         and "empty src/" not in hand_line and "A run asks" not in hand_line
         or fail(hand_line)),
        ("as a run starts the unpacker, for a part named reader, the folder to empty is "
         "that part's, and the command is the fetch step's, which reads the project's own "
         "settings",
         lambda: as_run.returncode == 0 and len(warned(as_run)) == 1
         and "3 of the book's exercises" in run_line and "pictures" not in run_line
         and step in run_line
         or fail(as_run.stderr[-900:])),
        ("the default cache is named by the words that find it, $XDG_CACHE_HOME's where "
         "that's set and ~/.cache's where it isn't, each read by a shell as the folder the "
         "unpacker and the fetch step read, and a cache that was given as it was given; "
         "TextbookImprover's programs are named by their paths from its folder, with no "
         "variable for it; and neither line has that folder, the home folder, or the cache's "
         "by its whole path",
         lambda: "($XDG_CACHE_HOME/textbookimprover/cnx-exercises), and so" in run_line
         and "(~/.cache/textbookimprover/cnx-exercises), and so" in home_line
         and "3 of the book's exercises" in home_line
         and found(HOME=home) == ("~/.cache/textbookimprover/cnx-exercises", True)
         and found(HOME=home, XDG_CACHE_HOME=os.path.join(work, "x d g"))
         == ("$XDG_CACHE_HOME/textbookimprover/cnx-exercises", True)
         and exercises.cache_named("my cache") == "my cache"
         and step in run_line and by in home_line
         and "$T" not in run_line + home_line + hand_line
         and not any(whole in line for line in (run_line, home_line.replace(repo, ""))
                     for whole in wholes)
         or fail(as_run.stderr[-900:] + at_home.stderr[-900:])),
        ("with the bank asked and not reached, where the cache isn't why, nothing is said "
         "of the cache",
         lambda: asked.returncode == 0 and not warned(asked)
         and "couldn't be had" in asked.stdout
         or fail(asked.stdout[-500:] + asked.stderr[-500:])),
        ("a file in the cache that isn't the bank's answer, cut short or JSON of another "
         "shape, is one the cache lacks, said so in its row, and the pages written; with the "
         "bank asked, by the unpacker or util/fetch-exercises.py, it's fetched and written over",
         lambda: damaged.returncode == 0 and len(warned(damaged)) == 1
         and "3 of the book's exercises" in warned(damaged)[0]
         and damaged_report.count("its file in the cache can't be read, and offline") == 4
         and mended.returncode == 0 and "couldn't be had" not in mended.stdout
         and refetched.returncode == 0 and "3 of 3 exercise(s)" in refetched.stdout
         and all("Which shop?" in read(os.path.join(folder, "public", "nickname", name))
                 for folder in (spoiled, respoiled) for name in ("TEST_H1.json", "TEST_H2.json"))
         or fail(damaged.stderr[-900:] + mended.stdout[-500:] + mended.stderr[-500:])),
    ]


# What a fetch of exercises keeps (lib/bankfetch.py), in a process of its
# own: util/fetch-exercises.py's work stood in for by what it leaves in its
# folder, and by how it ends, HOW. It prints what the fetch gave, or what it
# raised, and what the cache then holds.
FETCH_KEPT = """
import json, os, sys
root, work, how = sys.argv[1:4]
sys.path.insert(0, os.path.join(root, "lib"))
import bankfetch, fetching
os.environ["XDG_CACHE_HOME"] = os.path.join(work, "xdg")
os.environ.pop("OPENSTAX_EXERCISES_TOKEN", None)
kept = bankfetch.cache()
wanted = [("nickname", "K1"), ("nickname", "K2"), ("tag", "K3")]
def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
if how == "unwritable":             # a file where the cache's folder goes
    put(os.path.join(kept, "public", "nickname"), "")
if how == "linked":
    put(os.path.join(work, "aside", "K1.json"), '{"items": []}')
if how == "held":                   # the cache's own picture, of the fetched one's name
    put(os.path.join(kept, "images", "0123456789abcdef.png"), "the cache's own")
def run(arguments, folder, *rest, **more):
    if how == "untold":
        raise fetching.Late("late")
    fresh = [a.split("=", 1)[1] for a in arguments if a.startswith("--exercises-cache=")][0]
    if how == "linked":
        os.makedirs(os.path.join(fresh, "public"))
        os.symlink(os.path.join(work, "aside"), os.path.join(fresh, "public", "nickname"))
    else:
        put(os.path.join(fresh, "public", "nickname", "K1.json"), '{"items": []}')
        put(os.path.join(fresh, "public", "nickname", "tmp1"), '{"items": [')
    put(os.path.join(fresh, "images", "0123456789abcdef.png"), "a picture")
    if how == "late":
        raise fetching.Late("late")
    if how == "interrupted":
        raise KeyboardInterrupt
    return 0, "", ""
bankfetch._run = run
part = bankfetch.Part("book", work, [])
try:
    if how == "untold":
        bankfetch.lacking(part, sandboxed=False)
    said = bankfetch.fetch(part, wanted, sandboxed=False)
    said = [said[0], said[1], dict(said[2])]
except KeyboardInterrupt:
    said = "interrupted"
except fetching.Stop as error:
    said = str(error)
print(json.dumps([said, sorted(os.path.relpath(os.path.join(here, n), kept).replace(os.sep, "/")
                               for here, _, names in os.walk(kept) for n in names)]
                 + ([open(os.path.join(kept, "images", "0123456789abcdef.png")).read()]
                    if how == "held" else [])))
"""


def case_exercise_names(work):
    """An exercise named longer than a file's name may be, by a book, which
    anyone may have written: the book is unpacked without it, said in its
    place and in the report, though the cache has others; asked of the
    bank, it's one that couldn't be kept, and the others are fetched. A
    cache that can't be written keeps none and says why, in the system's
    words and without the cache's path. And what a fetch of a project's
    exercises had got when its time ran out, or when a person stopped it,
    is kept."""
    long = "L" * 300
    repo = os.path.join(work, "osbooks-names")
    write(os.path.join(repo, "META-INF", "books.xml"),
          '<container xmlns="https://openstax.org/namespaces/book-container" version="1">'
          '<book slug="tiny-names" style="marketing" '
          'href="../collections/tiny-names.collection.xml"/></container>')
    write(os.path.join(repo, "collections", "tiny-names.collection.xml"),
          COLLECTION.format(title="Tiny Names", slug="tiny-names",
                            uuid="66666666-2222-4333-8444-777777777777", content="""
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m35001"/><col:module document="m35002"/>
</col:content></col:subcollection>"""))
    module(repo, "m35001", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    module(repo, "m35002", "What Selling Is", """
<para id="p1">Selling is offering.</para>
<section id="kc" class="knowledge-check"><title>Knowledge Check</title>"""
           + "".join(f"""
<exercise id="x{n}"><problem id="pr{n}"><para id="pp{n}"><link class="os-embed"
url="#exercise/{code}"/></para></problem></exercise>""" for n, code in enumerate(
               (long, "TEST_N1", "TEST_N2"), 1)) + "</section>")
    answers = {code: bank_item(code[:9], "Which shop?", ["This", "That"], 0, "This.")
               for code in (long, "TEST_N1", "TEST_N2")}
    cache = os.path.join(work, "cache")
    write(os.path.join(cache, "public", "nickname", "TEST_N1.json"),
          json.dumps(answers["TEST_N1"]))
    book = os.path.join(work, "book")
    unpacked = unpack(repo, book, "--exercises-cache", cache)
    rows = [r for r in report_of(book) if long in "".join(map(str, r.values()))] \
        if unpacked.returncode == 0 else []
    with open(os.path.join(work, "bank.json"), "w", encoding="utf-8") as fh:
        json.dump({"https://exercises.openstax.org/api/exercises?q=nickname:" + code: answer
                   for code, answer in answers.items()}, fh)
    write(os.path.join(work, "runner.py"), BANK_RUNNER)
    write(os.path.join(work, "asked.txt"), "")

    def fetched(name, into):
        folder = os.path.join(work, name)
        os.makedirs(folder)
        env = dict(os.environ)
        env.pop("OPENSTAX_EXERCISES_TOKEN", None)
        done = subprocess.run(
            ["python3", os.path.join(work, "runner.py"), os.path.join(ROOT, "lib"),
             os.path.join(ROOT, "util", "fetch-exercises.py"), os.path.join(work, "bank.json"),
             os.path.join(work, "asked.txt"), repo, "--exercises-cache", into],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=folder, env=env)
        report = os.path.join(folder, "fetch-failures.tsv")
        return done, read(report) if os.path.exists(report) else ""
    others = fetched("others", cache)
    # A file where the folder of answers goes, which no one can write in.
    blocked = os.path.join(work, "blocked")
    write(os.path.join(blocked, "public", "nickname"), "")
    unwritten = fetched("unwritten", blocked)

    def kept(how):
        folder = os.path.join(work, "kept-" + how)
        os.makedirs(folder)
        done = subprocess.run(["python3", "-c", FETCH_KEPT, ROOT, folder, how],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return json.loads(done.stdout) if done.returncode == 0 else [done.stderr[-900:], []]
    late, stopped, unwritable, linked, untold, held = map(kept, (
        "late", "interrupted", "unwritable", "linked", "untold", "held"))
    from cnx import exercises

    class Full(exercises.Bank):
        """A bank with a newer version, and a cache on a full disk."""
        def _fetch(self, url, auth=True):
            newer = json.loads(json.dumps(answers["TEST_N1"]))
            newer["items"][0].update(version=2, uid="1@2")
            return json.dumps(newer).encode("utf-8")

        @staticmethod
        def _keep(path, data):
            raise OSError(errno.ENOSPC, "No space left on device", path)
    full = Full(cache=cache, update=True)
    had = full.get("nickname", "TEST_N1")
    picture, first = "images/0123456789abcdef.png", "public/nickname/K1.json"

    def fail(message):
        raise AssertionError(message)
    return [
        ("a book with an exercise named longer than a file may be is unpacked without it, "
         "with the cache's others, the page and the report saying so",
         lambda: unpacked.returncode == 0
         and read(book, "1-1-what-selling-is.html").count("couldn't be put in here") == 2
         and "Which shop?" in read(book, "1-1-what-selling-is.html")
         and len(rows) == 1 and "not in the cache, and offline" in str(rows[0])
         or fail(unpacked.stderr[-900:] + repr(rows)[:900])),
        ("asked of the bank, it couldn't be kept, and the others are fetched, no part of a "
         "file left behind",
         lambda: others[0].returncode == 1
         and others[1] == f"nickname\t{long}\tcouldn't be kept in the cache: File name too "
                          "long\n"
         and sorted(os.listdir(os.path.join(cache, "public", "nickname")))
         == ["TEST_N1.json", "TEST_N2.json"]
         or fail(others[0].stderr[-900:] + others[1][:900])),
        ("a cache that can't be written keeps none, and each says why, without the cache's "
         "path",
         lambda: unwritten[0].returncode == 1
         and unwritten[1].count("couldn't be kept in the cache: ") == 3
         and work not in unwritten[1]
         or fail(unwritten[0].stderr[-900:] + unwritten[1][:900])),
        ("a newer version the cache can't keep leaves the cache's, said with why",
         lambda: had == answers["TEST_N1"] and not full.updated and full.not_updated == {
             ("nickname", "TEST_N1"): "the bank's 1@2 couldn't be kept in the cache: No space "
                                      "left on device"} or fail(repr(full.not_updated))),
        ("what a fetch had got when its time ran out is kept, whole files alone, and what it "
         "hadn't is named with why",
         lambda: late == [[1, 1, {"the 2 hours a fetch is given ran out": ["K2", "K3"]}],
                          [picture, first]] or fail(repr(late))),
        ("and what it had got when a person stopped it",
         lambda: stopped == ["interrupted", [picture, first]] or fail(repr(stopped))),
        ("what the cache can't be given is named with why, and the rest is kept",
         lambda: unwritable[0][:2] == [0, 1] and unwritable[1] == [picture, "public/nickname"]
         and [names for why, names in unwritable[0][2].items()
              if why.startswith("it couldn't be kept in the cache: ") and work not in why]
         == [["K1"]] or fail(repr(unwritable))),
        ("a book that takes longer to put together than it's given is said so, in words of its "
         "own",
         lambda: untold == ["Which exercises the part book keeps in OpenStax's exercise bank "
                            "couldn't be told: putting the book together took more than 1 hour. "
                            "None was fetched.", []] or fail(repr(untold))),
        ("nothing is taken through a folder that's a link",
         lambda: linked == [[0, 1, {}], [picture]] or fail(repr(linked))),
        ("and a picture a fetch got isn't written over the cache's own of its name",
         lambda: held == [[1, 0, {}], [picture, first], "the cache's own"]
         or fail(repr(held))),
    ]


def case_fetch_project(work):
    """bin/fetch-project.py on a part whose from names an OpenStax
    repository's address and commit: it says the exercises follow, fetches
    the commit, then the exercises the cache lacks and their pictures, how
    many said first; fetched again, it asks nothing; a picture alone gone
    is fetched, its exercise not asked for again; one the bank doesn't
    give is named and the rest kept, exit 1; and a book that can't be put
    together is said. In each sandbox that works here, the step that reads
    the book has neither the network nor the bank's token, and nothing but
    answers to what was asked, and pictures, reaches the cache."""
    sys.path.insert(0, HERE)
    sys.path.insert(0, os.path.join(ROOT, "lib"))
    import httpsserver
    import sandbox
    if shutil.which("git") is None:
        print("  skip  git not found (docs/installation.md, Requirements)")
        return []
    server = httpsserver.start(os.path.join(work, "empty"), os.path.join(work, "tls"))
    if server is None:
        print("  skip  openssl isn't on the path, so the suite has no HTTPS server to fetch from")
        return []
    repo = os.path.join(work, "osbooks-asked")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-asked" style="marketing"
 href="../collections/tiny-asked.collection.xml"/></container>""")
    write(os.path.join(repo, "collections", "tiny-asked.collection.xml"),
          COLLECTION.format(title="Tiny Asked", slug="tiny-asked",
                            uuid="33333333-2222-4333-8444-777777777777", content="""
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m34001"/><col:module document="m34002"/>
</col:content></col:subcollection>"""))
    module(repo, "m34001", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    module(repo, "m34002", "What Selling Is", """
<para id="p1">Selling is offering.</para>
<section id="kc" class="knowledge-check"><title>Knowledge Check</title>
<exercise id="x1"><problem id="pr1"><para id="pp1"><link class="os-embed"
url="#exercise/TEST_P1"/></para></problem></exercise>
<exercise id="x2"><problem id="pr2"><para id="pp2"><link class="os-embed"
url="#ost/api/ex/test-p2"/></para></problem></exercise></section>""")
    git = ["git", "-C", repo, "-c", "user.name=T", "-c", "user.email=t@example.org"]
    for words in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"]):
        subprocess.run(git + words, check=True)
    commit = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    server.repositories["/asked.git"] = os.path.join(repo, ".git")
    project = os.path.join(work, "project")
    write(os.path.join(project, "project.yaml"), f"""project:
  title: Tiny
  parts:
    book:
      kind: book
      from:
        address: {server.url("asked.git")}
        commit: "{commit}"
        unpacker: cnx
""")
    picture = "https://example.org/project-picture"
    api = "https://exercises.openstax.org/api/exercises?q="
    bank = {api + "nickname:TEST_P1": bank_item(
                "TEST_P1", f'Which shop? <img src="{picture}" alt="A shop">',
                ["This", "That"], 0, "This."),
            api + "tag:test-p2": bank_item("test-p2", "Which day?", ["Today", "Never"], 0,
                                           "Today."),
            picture: ONE_PIXEL.decode("latin-1")}
    stand_in = os.path.join(work, "stand-in")
    write(os.path.join(stand_in, "apart.py"), APART)

    def fetch(cache, *arguments, kind="any", without=(), token="", folder=project, port=0):
        write(os.path.join(stand_in, "bank.json"), json.dumps({
            "token": token, "port": port,
            "bank": {k: v for k, v in bank.items() if k not in without}}))
        env = dict(server.env(), XDG_CACHE_HOME=os.path.join(work, cache))
        env.pop("OPENSTAX_EXERCISES_TOKEN", None)
        if token:
            env["OPENSTAX_EXERCISES_TOKEN"] = token
        done = subprocess.run(
            ["python3", "-c", FETCH_DRIVER, ROOT, stand_in, kind,
             os.path.join(BIN, "fetch-project.py"), "-d", folder, "--store",
             os.path.join(work, "store"), *arguments],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
        return done.returncode, done.stdout + done.stderr

    def held(cache):
        top = os.path.join(work, cache, "textbookimprover", "cnx-exercises")
        return sorted(os.path.relpath(os.path.join(folder, name), top)
                      for folder, _, names in os.walk(top) for name in names)

    shot = hashlib.sha1(picture.encode("utf-8")).hexdigest()[:16] + ".png"
    whole = ["images/" + shot, "public/nickname/TEST_P1.json", "public/tag/test-p2.json"]
    listed = fetch("one", "--list")
    listed_held = held("one")
    first = fetch("one")
    first_held = held("one")
    again = fetch("one", without=bank)
    # An answer's file cut short is asked for again and written over.
    cut = os.path.join(work, "one", "textbookimprover", "cnx-exercises", "public", "nickname",
                       "TEST_P1.json")
    write(cut, '{"items": [')
    recut = fetch("one", without=[api + "tag:test-p2"])
    recut_text = read(cut)
    os.remove(os.path.join(work, "one", "textbookimprover", "cnx-exercises", "images", shot))
    pictureless = fetch("one", without=[k for k in bank if k != picture])
    pictureless_held = held("one")
    part_had = fetch("two", without=[api + "tag:test-p2"])
    part_held = held("two")
    kinds = {}
    for kind in ("bwrap", "landlock"):
        if kind == "bwrap" and sandbox.bwrap_works() is not None \
                or kind == "landlock" and sandbox.landlock_version() < 4:
            continue
        kinds[kind] = (fetch("in-" + kind, kind=kind, token="t0ken", port=server.port),
                       held("in-" + kind))
    broken = os.path.join(work, "broken")
    shutil.copytree(repo, os.path.join(broken, "upstream", "repo"),
                    ignore=shutil.ignore_patterns(".git"))
    write(os.path.join(broken, "upstream", "repo", "collections", "tiny-asked.collection.xml"),
          "<not-closed>")
    write(os.path.join(broken, "project.yaml"), """project:
  title: Tiny
  parts:
    book:
      kind: book
      from: upstream/repo
""")
    unread = fetch("three", folder=broken)
    _, elsewhere = linked_cache(os.path.join(work, "linked"),
                                os.path.join("textbookimprover", "cnx-exercises"), "images")
    linked = fetch("linked")
    linked_to = os.listdir(elsewhere)
    server.stop()
    return [
        ("a link in place of one of the cache's own folders fails the fetch, the link named, "
         "and nothing is written where it leads",
         lambda: linked[0] == 1
         and "The part book's exercises: In the cache of OpenStax's exercises, images is a link "
             "(to " in linked[1]
         and "Traceback" not in linked[1] and not linked_to
         and not held("linked") or print(linked, linked_to)),
        ("--list says the exercises follow the repository, and whom they're asked of, and "
         "fetches nothing",
         lambda: listed[0] == 0 and "exercises.openstax.org" in listed[1]
         and "once it's here" in listed[1] and listed_held == [] or print(listed)),
        ("fetch-project.py fetches the repository and then its exercises and their picture "
         "into the cache, how many said before they're asked for",
         lambda: first[0] == 0 and first_held == whole
         and 0 <= first[1].find("Fetching 2 exercise(s) of the part book")
         < first[1].find("2 of 2 in the cache now, with 1 new picture(s)") or print(first)),
        ("fetched again, nothing is asked",
         lambda: again[0] == 0 and "Nothing to fetch" in again[1] or print(again)),
        ("an answer's file in the cache cut short is asked for again, that one alone, and "
         "written over",
         lambda: recut[0] == 0 and "Fetching 1 exercise(s)" in recut[1]
         and "Which shop?" in recut_text or print(recut)),
        ("a picture alone gone from the cache is fetched, the exercise that shows it not "
         "asked for again",
         lambda: pictureless[0] == 0 and pictureless_held == whole
         and "Fetching 1 exercise(s)" in pictureless[1] or print(pictureless)),
        ("one the bank doesn't give is named, with why, the rest kept, and the fetch fails",
         lambda: part_had[0] == 1 and "1 of 2 in the cache now" in part_had[1]
         and "1 not had, couldn't be fetched: no route to the bank" in part_had[1]
         and "test-p2" in part_had[1] and part_held == whole[:2] or print(part_had, part_held)),
        ("in each sandbox that works here, the step that reads the book has no network and "
         "not the token, the step that asks has both, and only what was asked for, and "
         "pictures, reach the cache",
         lambda: all(done[0] == 0 and files == [n.replace("public", "with-token") for n in whole]
                     for done, files in kinds.values()) or print(kinds)),
        ("a book that can't be put together is said, and the fetch fails",
         lambda: unread[0] == 1 and "couldn't be told" in unread[1]
         and "None was fetched" in unread[1] and "ValueError" not in unread[1] or print(unread)),
    ]


def tiny_repository(repo, slug="tiny-hand", codes=(), more=()):
    """A repository of one short book that embeds codes from the bank, and
    of a book more for each slug in more, of the same collection."""
    write(os.path.join(repo, "META-INF", "books.xml"),
          '<container xmlns="https://openstax.org/namespaces/book-container" version="1">'
          + "".join(f'<book slug="{one}" style="marketing" '
                    'href="../collections/tiny.collection.xml"/>' for one in (slug, *more))
          + "</container>")
    write(os.path.join(repo, "collections", "tiny.collection.xml"),
          COLLECTION.format(title="Tiny Hand", slug=slug,
                            uuid="55555555-2222-4333-8444-888888888888", content="""
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m35001"/><col:module document="m35002"/>
</col:content></col:subcollection>"""))
    module(repo, "m35001", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    module(repo, "m35002", "What Selling Is", """
<para id="p1">Selling is offering.</para>
<section id="kc" class="knowledge-check"><title>Knowledge Check</title>"""
           + "".join(f"""
<exercise id="x{n}"><problem id="pr{n}"><para id="pp{n}"><link class="os-embed"
url="#exercise/{code}"/></para></problem></exercise>""" for n, code in enumerate(codes, 1))
           + "</section>")


def sandbox_kinds():
    """The sandboxes that work here."""
    sys.path.insert(0, os.path.join(ROOT, "lib"))
    import sandbox
    return [kind for kind, works in (("bwrap", sandbox.bwrap_works() is None),
                                     ("landlock", sandbox.landlock_version() >= 4)) if works]


def case_cache_shown(work):
    """What the unpacker in its sandbox reads of the cache is what one
    with no sandbox reads: a cache reached through a link, one that's
    named and the default's folder, and the exercises fetched with a
    token, kept apart, though the token itself isn't inside."""
    repo = os.path.join(work, "osbooks-cached")
    tiny_repository(repo, codes=("TEST_C1",))
    answer = json.dumps(bank_item("TEST_C1", "Which shop?", ["This", "That"], 0, "This."))
    disk = os.path.join(work, "a disk")
    for folder in (os.path.join("named", "public"), os.path.join("cnx-exercises", "public"),
                   os.path.join("tokened", "with-token")):
        write(os.path.join(disk, folder, "nickname", "TEST_C1.json"), answer)
    os.symlink(os.path.join(disk, "named"), os.path.join(work, "a-link"))
    os.makedirs(os.path.join(work, "xdg"))
    os.symlink(disk, os.path.join(work, "xdg", "textbookimprover"))

    def unpacked(name, *arguments, **variables):
        env = dict(os.environ)
        env.pop("OPENSTAX_EXERCISES_TOKEN", None)
        done = sandboxsaid.without(subprocess.run(
            ["python3", os.path.join(BIN, "unpack-cnx.py"), repo, "-o",
             os.path.join(work, name), "--offline", *arguments], capture_output=True, text=True,
            stdin=subprocess.DEVNULL, env=dict(env, **variables)))
        return done.returncode == 0 and "1 exercise(s) from OpenStax's exercise bank (cache: " \
            in done.stdout and "WARNING" not in done.stderr or print(done.stdout, done.stderr)
    named = unpacked("by-name", "--exercises-cache", os.path.join(work, "a-link"))
    default = unpacked("by-default", XDG_CACHE_HOME=os.path.join(work, "xdg"))
    tokened = unpacked("by-token", "--exercises-cache", os.path.join(disk, "tokened"),
                       OPENSTAX_EXERCISES_TOKEN="t0ken")
    return [
        ("a cache named by a link is read in the unpacker's sandbox", lambda: named),
        ("so is the default cache, where a folder on the way to it is a link", lambda: default),
        ("and the exercises fetched with a token are found where there's one, which isn't "
         "itself shown to the unpacker", lambda: tokened),
    ]


# bankfetch.for_book with the program it runs apart a stand-in: what it says
# of itself held to its shape and to what was asked for.
BOOK_KEPT = """
import json, os, sys
root, work, how = sys.argv[1:4]
sys.path.insert(0, os.path.join(root, "lib"))
import bankfetch, fetching
os.environ.pop("OPENSTAX_EXERCISES_TOKEN", None)
kept = os.path.join(work, "cache")
def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
def answer(top, code, version):
    put(os.path.join(top, "public", "nickname", code + ".json"),
        json.dumps({"items": [{"version": version}]}))
answer(kept, "K1", 1)
answer(kept, "K2", 1)
if how == "pictures-linked":
    # The cache's folder of pictures a link to a folder that isn't its own.
    put(os.path.join(work, "elsewhere", "private.txt"), "a dummy file, no picture")
    os.symlink(os.path.join(work, "elsewhere"), os.path.join(kept, "images"))
    # Said, it would end the fetch here: what follows holds without it.
    bankfetch.linked = lambda kept: None
else:
    put(os.path.join(kept, "images", "0123456789abcdef.png"), "a picture")
pictures, shown = [], []
def run(arguments, folder, *rest, **more):
    given = dict(a[2:].split("=", 1) for a in arguments if "=" in a)
    # What the program is shown besides, and whether it has the network.
    shown.append([bool(more.get("network")),
                  sorted(os.path.realpath(one) for one in more.get("also", ()))])
    if "write-list" in given:
        put(given["write-list"], "".join(f"r\\tb\\tnickname\\t{c}\\n" for c in ("K1", "K2", "K3")))
        return 0, "", ""
    pictures.append(given.get("pictures"))
    fresh = given["exercises-cache"]
    answer(fresh, "K1", 2)
    answer(fresh, "K2", 2)
    answer(fresh, "K9", 2)
    if how == "pictures-linked":
        put(os.path.join(fresh, "images", "fedcba9876543210.png"), "a new picture")
    if how == "late":
        raise fetching.Late("late")
    said = {"asked": [], "unchanged": [["nickname", "K2"]], "unreachable": [],
            "failures": [["nickname", "K3", "no route\\x1b[2J"], ["nickname", "K9", "x"],
                         ["nickname", 3, "x"], "K3", ["nickname", "K3"]],
            "updated": [["nickname", "K1", "1@1", "1@2"], ["nickname", "K9", "1@1", "1@2"]],
            "not_updated": []}
    if how == "shapeless":
        said = [said]
    put(given["say"], json.dumps(said))
    if how == "linked":
        os.rename(given["say"], os.path.join(folder, "aside"))
        os.symlink(os.path.join(folder, "aside"), given["say"])
    if how == "unkept":
        def copy(source, dest, kept_copy=bankfetch._copy):
            if dest.startswith(kept):
                raise OSError(28, "No space left on device")
            kept_copy(source, dest)
        bankfetch._copy = copy
    return 0, "", ""
bankfetch._run = run
became = bankfetch.for_book(work, "b", kept, how != "unasked")
print(json.dumps([became, {c: json.load(open(os.path.join(kept, "public", "nickname", c)))
                           ["items"][0]["version"]
                           for c in sorted(os.listdir(os.path.join(kept, "public", "nickname")))},
                  pictures == [os.path.realpath(os.path.join(kept, "images"))],
                  pictures, shown]))
"""


def case_by_hand_in_sandbox(work):
    """unpack-cnx.py run by hand unpacks in its sandbox whatever it's
    given: with no -o the folder is named after the book, whose name is
    read inside, and without --offline the exercises the cache lacks are
    fetched first, by a program apart that isn't shown the book; and the
    unpacker outside opens nothing of the repository. What's wrong is said
    before anything is fetched."""
    kinds = sandbox_kinds()
    if not kinds:
        print("  skip  no sandbox can be had here")
        return []
    repo = os.path.join(work, "osbooks-hand")
    tiny_repository(repo, codes=("TEST_B1", "TEST_B2"))
    several = os.path.join(work, "osbooks-several")
    tiny_repository(several, codes=("TEST_B1",), more=("tiny-other",))
    api = "https://exercises.openstax.org/api/exercises?q=nickname:"
    picture = "https://example.org/by-hand"
    bank = {api + "TEST_B1": bank_item("TEST_B1", f'Which shop? <img src="{picture}" alt="A shop">',
                                       ["This", "That"], 0, "This."),
            picture: ONE_PIXEL.decode("latin-1")}
    stand_in = os.path.join(work, "stand-in")
    bare, offline, tokened = {}, {}, {}
    for kind in kinds:
        folder = os.path.join(work, kind)
        os.makedirs(folder)
        env = dict(os.environ, XDG_CACHE_HOME=os.path.join(folder, "xdg"))
        done = by_hand_apart(stand_in, bank, repo, kind=kind, env=env, cwd=folder)
        out = os.path.join(folder, "tiny-hand")
        bare[kind] = (done, report_of(out) if done.returncode == 0 else [],
                      read(out, "1-1-what-selling-is.html") if done.returncode == 0 else "")
        folder = os.path.join(folder, "offline")
        os.makedirs(folder)
        offline[kind] = by_hand_apart(stand_in, {}, repo, "--offline", kind=kind, env=env,
                                      cwd=folder), sorted(os.listdir(folder))
        tokened[kind] = by_hand_apart(stand_in, bank, repo, "-o", "tokened", kind=kind, env=env,
                                      cwd=folder, token="t0ken"), \
            by_hand_apart(stand_in, {}, repo, "-o", "tokened-offline", "--offline", kind=kind,
                          env=env, cwd=folder, token="t0ken")
    # Said before anything is fetched, or written.
    never = os.path.join(work, "never")
    unnamed = by_hand_apart(stand_in, bank, several, "--exercises-cache", never, cwd=work)
    one = by_hand_apart(stand_in, bank, several, "--book", "tiny-other", "--offline",
                        "--exercises-cache", never, cwd=work)
    held = os.path.join(work, "held")
    write(os.path.join(held, "src", "book", "page.md"), "# A page\n")
    occupied = by_hand_apart(stand_in, bank, repo, "-o", held, "--exercises-cache", never)
    cut_short = os.path.join(work, "osbooks-cut")
    shutil.copytree(repo, cut_short)
    write(os.path.join(cut_short, "collections", "tiny.collection.xml"), "<col")
    unreadable = [by_hand_apart(stand_in, bank, cut_short, "-o", os.path.join(work, "cut"),
                                "--exercises-cache", never, *more) for more in ((), ("--offline",))]
    linked = {}
    for below in ("public", "public/nickname", "public/tag", "images"):
        for more in ((), ("--no-sandbox",)):
            name = "-".join(["linked", below.replace("/", "-"), *more])
            cache, elsewhere = linked_cache(work, name, below)
            out = os.path.join(work, name + "-out")
            done = by_hand_apart(stand_in, bank, repo, "-o", out, "--exercises-cache", cache, *more)
            linked[below, bool(more)] = (done, elsewhere, os.listdir(elsewhere), out)
    os.makedirs(os.path.join(work, "real-cache"))
    os.symlink("real-cache", os.path.join(work, "cache-by-link"))
    by_link = by_hand_apart(stand_in, bank, repo, "-o", os.path.join(work, "by-link"),
                            "--exercises-cache", os.path.join(work, "cache-by-link"))
    write(os.path.join(work, "a-file", "tiny-hand"), "")
    a_file = by_hand_apart(stand_in, bank, repo, "--exercises-cache", never,
                           cwd=os.path.join(work, "a-file"))
    spec = importlib.util.spec_from_file_location("unpack_cnx",
                                                  os.path.join(BIN, "unpack-cnx.py"))
    unpacker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(unpacker)

    def name_of(text=None, link=None, pipe=False):
        path = os.path.join(tempfile.mkdtemp(dir=work), "book")
        if text is not None:
            write(path, text)
        if link:
            os.symlink(link, path)
        if pipe:
            os.mkfifo(path)
        try:
            return unpacker.name_read(path)
        except SystemExit:
            return None
    good = os.path.join(work, "good-name")
    write(good, "tiny-hand")
    kept = {}
    for how in ("said", "late", "shapeless", "linked", "unkept", "unasked", "pictures-linked"):
        folder = os.path.join(work, "book-" + how)
        os.makedirs(folder)
        done = subprocess.run(["python3", "-c", BOOK_KEPT, ROOT, folder, how],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        kept[how] = json.loads(done.stdout.splitlines()[-1]) if done.returncode == 0 \
            else [done.stderr[-900:], {}, None, None, None]
    led_to = os.listdir(os.path.join(work, "book-pictures-linked", "elsewhere"))
    # The folders of the stand-in's book and cache, as a program is shown them.
    book_shown = os.path.realpath(os.path.join(work, "book-said"))
    cache_shown = os.path.join(book_shown, "cache")

    def unopened(done):
        return done.stderr.rstrip().endswith("OPENED []")
    return [
        ("with neither -o nor --offline, in each sandbox that works here, the folder is named "
         "after the book, the exercises are fetched into the cache, how many said first, and "
         "the pages hold them",
         lambda: all(done.returncode == 0 and "Which shop?" in page
                     and "Fetching 2 exercise(s) of the book tiny-hand" in done.stdout
                     and "1 exercise(s) from OpenStax's exercise bank; 1 couldn't be had"
                     in done.stdout for done, _, page in bare.values())
         or print([(d.stdout[-900:], d.stderr[-900:]) for d, _, _ in bare.values()])),
        ("one the bank doesn't give is missing with the reason it wasn't had, and the cache "
         "isn't blamed",
         lambda: all([r["Detail"] for r in rows if r["Check"] == "exercise-missing"]
                     == ["#exercise/TEST_B2: couldn't be fetched: no route to the bank (the "
                         "suite's stand-in)"] and "WARNING" not in done.stderr
                     for done, rows, _ in bare.values()) or print(bare)),
        ("the unpacker outside the sandbox opens nothing of the repository, with neither "
         "option, with --offline alone, and with -o alone",
         lambda: all(unopened(done) for done, _, _ in bare.values())
         and all(unopened(done) for done, _ in offline.values())
         and all(unopened(done) for done, _ in tokened.values())
         or print([d.stderr[-900:] for d, _, _ in bare.values()])),
        ("with --offline and no -o, the folder is named after the book and nothing is fetched",
         lambda: all(done.returncode == 0 and names == ["tiny-hand"]
                     and "Fetching" not in done.stdout for done, names in offline.values())
         or print(offline)),
        ("exercises fetched with a token are found in the cache by the unpacker in its "
         "sandbox, there and then and later with --offline",
         lambda: all(one.returncode == 0 and "1 exercise(s) from" in one.stdout
                     for pair in tokened.values() for one in pair)
         or print([(o.stdout[-900:], o.stderr[-900:]) for p in tokened.values() for o in p])),
        ("a repository of several books with none named stops with their names, and a folder "
         "that holds sources, or a file of the book's name, stops it, before anything is "
         "fetched; named, a book of several is unpacked",
         lambda: unnamed.returncode == 1 and "tiny-hand, tiny-other" in unnamed.stderr
         and occupied.returncode == 1 and "exists and is not empty" in occupied.stderr
         and a_file.returncode == 1 and "is a file" in a_file.stderr
         and not any("Fetching" in done.stdout for done in (unnamed, occupied, a_file))
         and not os.path.exists(never)
         and one.returncode == 0 and os.path.isdir(os.path.join(work, "tiny-other", "src"))
         or print(unnamed.stderr, occupied.stderr, a_file.stderr, one.stderr)),
        ("a book whose collection can't be read is said in the same line with --offline and "
         "without, nothing fetched",
         lambda: [done.returncode for done in unreadable] == [1, 1]
         and len({done.stderr for done in unreadable}) == 1
         and unreadable[0].stderr.startswith("collections/tiny.collection.xml can't be read (")
         and "Fetching" not in unreadable[0].stdout and not os.path.exists(never)
         or print([done.stderr for done in unreadable])),
        ("a link in place of one of the cache's own folders ends it before the bank is asked, "
         "in the sandbox and out of it, naming the link and where it leads, and nothing is "
         "written there or unpacked",
         lambda: all(done.returncode == 1 and "Fetching" not in done.stdout
                     and "Traceback" not in done.stderr
                     and f"exercises, {below} is a link (to {elsewhere})" in done.stderr
                     and "Nothing was unpacked." in done.stderr
                     and not there and not os.path.exists(out)
                     for (below, _), (done, elsewhere, there, out) in linked.items())
         or print([(key, done.returncode, done.stdout[-300:], done.stderr[-600:], there)
                   for key, (done, _, there, _) in linked.items()])),
        ("a cache whose own folder is reached through a link is used",
         lambda: by_link.returncode == 0 and os.path.exists(os.path.join(
             work, "real-cache", "public", "nickname", "TEST_B1.json"))
         and os.listdir(os.path.join(work, "real-cache", "images"))
         or print(by_link.stdout, by_link.stderr)),
        ("the name the unpacker inside gives is taken from a file of its own, no link and no "
         "pipe, and only a plain name is",
         lambda: name_of("tiny-hand") == "tiny-hand"
         and [name_of(), name_of(""), name_of("../climbed"), name_of("a/b"), name_of("a\n"),
              name_of(".git"), name_of("x" * 190), name_of(link=good), name_of(pipe=True)]
         == [None] * 9),
        ("of what the fetch says of itself, only what was asked for, in its shape, is taken: "
         "an exercise it says is newer written over the cache's, and one it says is the same, "
         "or that wasn't asked for, not",
         lambda: kept["said"][1] == {"K1.json": 2, "K2.json": 1}
         and kept["said"][0]["updated"] == [["nickname", "K1", "1@1", "1@2"]]
         and kept["said"][0]["failures"] == [["nickname", "K3", "no route\\x1b[2J"]]
         and sorted(kept["said"][0]["asked"]) == [["nickname", f"K{n}"] for n in (1, 2, 3)]
         or print(kept["said"])),
        ("the fetch is given the pictures the cache has, which it needn't fetch again",
         lambda: kept["said"][2] is True or print(kept["said"])),
        ("what finds the book's exercises is shown the book and the cache and has no "
         "network; what has the network is shown the cache's pictures, and nothing of the "
         "book or the rest of the cache",
         lambda: kept["said"][4] == [[False, sorted([book_shown, cache_shown])],
                                     [True, [os.path.join(cache_shown, "images")]]]
         or print(kept["said"][4])),
        ("a link in the place of the cache's folder of pictures isn't followed: the program "
         "that has the network is given no pictures and shown nothing, and a picture it "
         "brings isn't written there",
         lambda: kept["pictures-linked"][3] == [None]
         and led_to == ["private.txt"]
         and kept["pictures-linked"][4][-1] == [True, []] or print(kept["pictures-linked"])),
        ("without --update-exercises, an exercise the fetch says is newer isn't written "
         "over the cache's, and none is said to have been",
         lambda: kept["unasked"][1] == {"K1.json": 1, "K2.json": 1}
         and kept["unasked"][0]["updated"] == [] or print(kept["unasked"])),
        ("where it says nothing that can be read, its words through a link among them, or its "
         "time runs out, the cache's own are kept, each with a reason",
         lambda: all(kept[how][1] == {"K1.json": 1, "K2.json": 1}
                     and [row[1] for row in kept[how][0]["not_updated"]] == ["K1", "K2"]
                     and [row[1] for row in kept[how][0]["failures"]] == ["K3"]
                     and len(kept[how][0]["asked"]) == 3
                     and not kept[how][0]["updated"]
                     for how in ("late", "shapeless", "linked"))
         and "ran out" in kept["late"][0]["failures"][0][2] or print(kept)),
        ("a newer one the cache can't keep isn't said to be kept",
         lambda: kept["unkept"][1] == {"K1.json": 1, "K2.json": 1}
         and not kept["unkept"][0]["updated"]
         and "No space left" in kept["unkept"][0]["not_updated"][0][2]
         or print(kept["unkept"])),
    ]


def case_not_a_file(work):
    """A named pipe where the unpacker reads a file, which a repository
    that isn't a clone, or a cache, can hold, is said and never waited on;
    and a books.xml that leads out of the repository isn't read."""
    repo = os.path.join(work, "osbooks-pipes")
    tiny_repository(repo, codes=("TEST_Q1", "TEST_Q2"))
    cache = os.path.join(work, "cache")
    os.makedirs(os.path.join(cache, "public", "nickname"))
    os.makedirs(os.path.join(cache, "images"))
    os.mkfifo(os.path.join(cache, "public", "nickname", "TEST_Q1.json"))
    picture = "https://example.org/a-pipe"
    os.mkfifo(os.path.join(cache, "images", hashlib.sha1(
        picture.encode("utf-8")).hexdigest()[:16] + ".png"))
    write(os.path.join(cache, "public", "nickname", "TEST_Q2.json"),
          json.dumps(bank_item("TEST_Q2", f'Which? <img src="{picture}" alt="A pipe">',
                               ["This", "That"], 0, "This.")))

    def tried(name, below=None, put=os.mkfifo):
        """The repository with put's in below's place, unpacked: the
        process, or None past a minute; the report; and its folder."""
        copy, out = os.path.join(work, name), os.path.join(work, name + "-out")
        shutil.copytree(repo, copy)
        if below:
            path = os.path.join(copy, *below)
            os.remove(path)
            put(path)
        try:
            done = sandboxsaid.without(subprocess.run(
                ["python3", os.path.join(BIN, "unpack-cnx.py"), copy, "-o", out, "--offline",
                 "--exercises-cache", cache], capture_output=True, text=True,
                stdin=subprocess.DEVNULL, timeout=60))
        except subprocess.TimeoutExpired:
            return None, [], out
        return done, report_of(out) if done.returncode == 0 else [], out
    elsewhere = os.path.join(work, "elsewhere.xml")
    shutil.copy(os.path.join(repo, "META-INF", "books.xml"), elsewhere)
    books = tried("books", ("META-INF", "books.xml"))
    collection = tried("collection", ("collections", "tiny.collection.xml"))
    a_module = tried("module", ("modules", "m35001", "index.cnxml"))
    led_out = tried("led-out", ("META-INF", "books.xml"), lambda path: os.symlink(elsewhere, path))
    whole = tried("whole")
    return [
        ("books.xml or a collection that's a pipe stops the unpacking in a line that says so, "
         "nothing written",
         lambda: all(done is not None and done.returncode == 1 and done.stderr.strip()
                     == f"{name} can't be read (it's a named pipe, not a file): not unpacked"
                     and not os.path.exists(out)
                     for (done, _, out), name in (
                         (books, "META-INF/books.xml"),
                         (collection, "collections/tiny.collection.xml")))
         or print(books, collection)),
        ("a module that's one is reported as not read, and the rest unpacked",
         lambda: a_module[0] is not None and a_module[0].returncode == 0
         and [r["Detail"] for r in a_module[1] if r["Check"] == "module-unreadable"]
         == ["it's a named pipe, not a file"] or print(a_module)),
        ("a books.xml that's a link out of the repository isn't read",
         lambda: led_out[0] is not None and led_out[0].returncode == 1
         and "META-INF/books.xml leads out of the repository" in led_out[0].stderr
         or print(led_out)),
        ("an answer or a picture in the cache that's a pipe is one the cache lacks",
         lambda: whole[0] is not None and whole[0].returncode == 0
         and sorted(r["Check"] for r in whole[1] if r["Check"].startswith("exercise-"))
         == ["exercise-image-missing", "exercise-missing"] or print(whole)),
    ]


# The bank's TeX, in LaTeX's forms ----------------------------------------

def case_texforms(work):
    """cnx.texforms.latex_forms on each form it rewrites, and on what it
    leaves alone, as the exercise bank writes them."""
    from cnx.texforms import latex_forms as forms, mathjax_rows as rows
    return [
        ("a font switch on a word is \\text, on a letter \\mathrm, to its "
         "group's end, math-mode spaces dropped and \\  kept",
         lambda: forms(r"{\rm{4\ gallons}}") == r"{\text{4\ gallons}}"
         and forms(r"{\rm C}_2") == r"{\mathrm{C}}_2"
         and forms(r"{\rm{ 180\ minutes}}") == r"{\text{180\ minutes}}"),
        ("a switch reaches only to the end of its cell, row, or \\left's "
         "group, not of one that opens inside its reach",
         lambda: forms(r"\begin{array}{cc} \rm ab & c \end{array}")
         == r"\begin{array}{cc} \text{ab}& c \end{array}"
         and forms(r"\left( \rm abc \right) x")
         == r"\left( \text{abc}\right) x"
         and forms(r"{\rm a \left( b \right) d}")
         == r"{\mathrm{a \left( b \right) d}}"
         and forms(r"\left[ \rm a \left( b \right) c \right] d")
         == r"\left[ \mathrm{a \left( b \right) c }\right] d"),
        ("\\bf and \\it are \\mathbf and \\mathit, and a switch with math "
         "in its reach is \\mathrm",
         lambda: forms(r"\bf{\it{d\%}}") == r"\mathbf{{\mathit{{d\%}}}}"
         and forms(r"{\rm H_2O}") == r"{\mathrm{H_2O}}"
         and forms(r"{\rm km^2}") == r"{\mathrm{km^2}}"),
        ("under \\rm, each run of words is \\text and what stands between "
         "runs (an operator, a relation, a bracket) math, as TeX sets it",
         lambda: forms(r"{\rm{maximum - minimum}}")
         == r"{\text{maximum}-\text{minimum}}"
         and forms(r"{\rm{KWN\;1,100 = USD\;1}}")
         == r"{\text{KWN\;1,100}=\text{USD\;1}}"
         and forms(r"{\rm x-axis}") == r"{\mathrm{x}-\text{axis}}"
         and forms(r"\emptyset \;{\rm{or\ \{ }}\}")
         == r"\emptyset \;{\text{or\ }\{}\}"
         and forms(r"\rm True \wedge False = False")
         == r"\text{True}\wedge \text{False}=\text{False}"
         and forms(r"{\rm km\quad h}") == r"{\text{km}\quad \mathrm{h}}"),
        ("a switch reaches past \\over, into the denominator, \\left's "
         "group and all, but not one whose reach ended before it",
         lambda: forms(r"{\rm km \over h}") == r"{\frac{\text{km}}{\mathrm{h}}}"
         and forms(r"{\bf a \over b}") == r"{\frac{\mathbf{a }}{\mathbf{b}}}"
         and forms(r"{\rm km \over \left( h \right)}")
         == r"{\frac{\text{km}}{\mathrm{\left( h \right)}}}"
         and forms(r"{\rm km \\ h \over s}") == r"{\frac{\text{km}\\ h }{s}}"),
        ("a switch in \\text's argument is left alone",
         lambda: forms(r"\text{\rm a}50%") == r"\text{\rm a}50\%"),
        ("\\over is \\frac, \\choose \\binom, in every group",
         lambda: forms(r"{1\over8}") == r"{\frac{1}{8}}"
         and forms(r"{n \choose k}") == r"{\binom{n }{k}}"),
        ("MathJax's \\unicode is its character, by hex or decimal",
         lambda: forms(r"\unicode[Arial]{x3B2}") == "β"
         and forms(r"\unicode{946}") == "β"),
        ("and a character TeX gives a meaning is its control symbol, a "
         "letter after a control word set apart from it; a backslash "
         "(texmath's \\backslash is set minus), ^, ~, a control character, "
         "or half a surrogate pair is left as written, and a format or "
         "private use character, which XML allows, is the character",
         lambda: forms(r"\unicode{x25}x+1") == r"\%x+1"
         and forms(r"\unicode{x5C}alpha") == r"\unicode{x5C}alpha"
         and forms(r"\unicode{x7B}x") == r"\{x"
         and [forms("\\unicode{x%s}" % c) for c in ("26", "5F", "7D", "24", "23")]
         == [r"\&", r"\_", r"\}", r"\$", r"\#"]
         and forms(r"\unicode{x5E}x") == r"\unicode{x5E}x"
         and forms(r"\unicode{x7E}x") == r"\unicode{x7E}x"
         and forms(r"\alpha\unicode{x3B2}") == r"\alpha β"
         and forms(r"\unicode{xD800}") == r"\unicode{xD800}"
         and forms(r"\unicode{x0}") == r"\unicode{x0}"
         and forms(r"f\unicode{x2061}(x)") == "f\u2061(x)"
         and forms(r"\unicode{xE000}") == "\ue000"),
        ("\\mkern and \\kern are \\mspace in whole mu, a point 1.8 mu",
         lambda: forms(r"a\mkern 1mu b") == r"a\mspace{1mu} b"
         and forms(r"a\kern 1pt b") == r"a\mspace{2mu} b"),
        ("\\hfill ending each row of an array of one column aligns its "
         "column left, as MathJax aligns it; any \\hfill is left out, and "
         "gathered's rows, which MathJax centers, are centered",
         lambda: forms(r"{\begin{array}{*{20}{c}} y \geq 3x \hfill \\ y < 1 "
                       r"\hfill \end{array}}")
         == r"{\begin{array}{l} y \geq 3x \\ y < 1 \end{array}}"
         and forms(r"\begin{gathered} x > 1 \hfill \\ y < 2 \hfill \\ "
                   r"\end{gathered}")
         == r"\begin{gathered} x > 1 \\ y < 2 \end{gathered}"
         and forms(r"\begin{gathered} x &=& 5 \hfill \\ y &=& 4 \hfill "
                   r"\end{gathered}")
         == r"\begin{gathered} x &=& 5 \\ y &=& 4 \end{gathered}"
         and forms(r"\begin{array}{c} x \hfill \\ y \end{array}")
         == r"\begin{array}{c} x \\ y \end{array}"
         and forms(r"\begin{array}{cc} a \hfill & b \hfill \end{array}")
         == r"\begin{array}{cc} a & b \end{array}"),
        ("a line break just before an environment's end, which MathJax "
         "ends no row at, is left out, of every formula, the last of two "
         "alone; one between rows is kept",
         lambda: rows(r"\begin{array}{l} a \\ b \\ \end{array}")
         == r"\begin{array}{l} a \\ b \end{array}"
         and rows(r"\left\{ {\begin{gathered} x \\ y \\  \end{gathered}} \right.")
         == r"\left\{ {\begin{gathered} x \\ y \end{gathered}} \right."
         and rows(r"\begin{gathered} a \\ \\ \end{gathered}")
         == r"\begin{gathered} a \\ \end{gathered}"
         and rows(r"\begin{array}{l} a \\ b \end{array}")
         == r"\begin{array}{l} a \\ b \end{array}"
         and forms(r"{\rm ab}\begin{array}{l} a \\ \end{array}")
         == r"{\text{ab}}\begin{array}{l} a \end{array}"),
        ("a bare percent sign and dollar sign are \\% and \\$, a dollar "
         "sign in \\text kept, a percent sign there too escaped",
         lambda: forms("(0.41 \\times 100)% = 41%")
         == r"(0.41 \times 100)\% = 41\%"
         and forms(r"$10") == r"\$10"
         and forms(r"\text{$x$ is 5%}") == r"\text{$x$ is 5\%}"),
        ("a line break outside an environment makes an array of one "
         "column, its last break left out; one in an environment is kept",
         lambda: forms(r"x>2\\y\geq3x-1\\")
         == r"\begin{array}{l}x>2\\y\geq3x-1\end{array}"
         and forms(r"\begin{cases} a \\ b \end{cases}")
         == r"\begin{cases} a \\ b \end{cases}"),
        ("XHTML's CDATA markers, hidden behind percent signs, are taken off",
         lambda: forms(r"\% <![CDATA[ {1\over8}\%]]>") == r"{\frac{1}{8}}"),
        ("braces that don't balance give nothing",
         lambda: forms(r"{\rm a") is None and forms(r"\rm a}") is None),
    ]


# The bank's decorative pictures, as the pages show them -------------------

def case_decorative(work):
    """exercises.report_decorative on pages as baking leaves them, built
    by hand: a picture the bank marks decorative is reported on each page
    that shows it, an answer's feedback, which a book with no recipe
    keeps, among them."""
    from cnx import exercises
    from cnx.pages import Page
    from cnx.cnxml import E
    first, second, inner = (E("div", {"data-type": "page"}) for _ in range(3))
    shown = [E("img", {"src": "media/exercises/a.jpg", "alt": ""})
             for _ in range(4)]
    feedback = E("div", {"data-type": "answer-feedback"})
    feedback.append(shown[0])
    first.append(feedback)
    first.append(E("img", {"src": "media/exercises/b.png", "alt": "Bars"}))
    first.append(shown[3])               # a copy baking made: no exercise's
    second.append(shown[1])
    inner.append(shown[2])
    second.append(inner)
    pages = [Page(first, "page", "first", "First", None),
             Page(second, "page", "second", "Second", None),
             Page(inner, "page", "inner", "Inner", None)]
    gone = E("img", {"src": "media/exercises/c.jpg", "alt": ""})
    decorative = {"media/exercises/a.jpg": [(shown[0], "X1"), (shown[1], "X2"),
                                            (shown[2], "X2")],
                  "media/exercises/b.png": [(first[1], "X3")],
                  "media/exercises/c.jpg": [(gone, "X4")]}
    rows = []
    exercises.report_decorative(pages, decorative,
                                lambda *row: rows.append(row))
    return [
        ("a picture marked decorative is reported on each page that shows "
         "it, in feedback too, a page inside another on its own, with the "
         "exercise that showed it there, or, for a copy, each that showed it",
         lambda: [(where, detail.split(":")[0]) for where, _, detail in rows]
         == [("first", "X1"), ("first", "X1, X2"), ("second", "X2"),
             ("inner", "X2")]
         and {check for _, check, _ in rows} == {"exercise-image-decorative"}),
        ("one no page shows, or one a page shows with alt text, isn't",
         lambda: not any("b.png" in d or "c.jpg" in d for _, _, d in rows)),
    ]


# Organic Chemistry's problems and pages ------------------------------------

def case_organic(work):
    repo = os.path.join(work, "osbooks-orgo")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-orgo" style="organic-chemistry"
 href="../collections/tiny-orgo.collection.xml"/></container>""")
    write(os.path.join(repo, "collections", "tiny-orgo.collection.xml"),
          COLLECTION.format(title="Tiny Orgo", slug="tiny-orgo",
                            uuid="33333333-3333-4333-8444-555555555555",
                            content="""
<col:subcollection><md:title>Structure and Bonding</md:title><col:content>
<col:module document="m40001"/><col:module document="m40002"/>
</col:content></col:subcollection>"""))
    module(repo, "m40001", "Why This Chapter?", """
<para id="p1">Atoms first.</para>""", cls="introduction")
    module(repo, "m40002", "Atomic Structure", """
<para id="p1">Electrons move.</para>
<figure id="f1" class="mechanism-figure"><title>MECHANISM</title>
<media alt="Two steps"><image mime-type="image/png"
src="../../media/one.png"/></media>
<caption>Mechanism of a reaction.</caption></figure>
<table id="t1" summary=""><title>Some Acids</title><tgroup cols="2">
<colspec colnum="col1" colname="col1"/><colspec colnum="col2"
colname="col2"/><tbody><row><entry>HCl</entry><entry>strong</entry></row>
<row><entry namest="col1" nameend="col2">and more</entry></row></tbody>
</tgroup></table>
<section id="pr" class="section-exercises"><title>Problems</title>
<exercise id="x1"><problem id="pr1"><para id="pp1"><link class="os-embed"
url="#exercise/TEST_OC1"/></para></problem></exercise></section>
<section id="cm" class="chemistry-matters"><title>Alkaloids: From Cocaine
to Dental Anesthetics</title><para id="p2">Coca leaves.</para></section>
<note id="n1" class="why-chapter"><title/><note id="n2"><title>Strategy</title>
<para id="p3">Plan.</para></note></note>
<note id="n3" class="why-chapter"><title id="n3t">Bonds Hold</title>
<para id="p4">Electrons pair.</para></note>""")
    os.makedirs(os.path.join(repo, "media"), exist_ok=True)
    with open(os.path.join(repo, "media", "one.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    cache = os.path.join(work, "cache")
    write(os.path.join(cache, "public", "nickname", "TEST_OC1.json"),
          json.dumps(bank_item("TEST_OC1", "Which atom is smallest?",
                               ["Carbon", "Hydrogen", "Oxygen"], 1,
                               "Hydrogen has one proton.")))
    out = os.path.join(work, "orgo")
    result = unpack(repo, out, "--exercises-cache", cache)
    plain_out = os.path.join(work, "orgo-plain")
    plain = unpack(repo, plain_out, "--exercises-cache", cache, "--no-boxes")
    section = read(out, "1-1-atomic-structure.html")
    key = read(out, "chapter-1.html")
    return [
        ("the book unpacks, a table whose columns are numbered \"col1\" "
         "among it, its span kept",
         lambda: result.returncode == 0
         and '<td colspan="2">and more</td>' in section),
        ("a problem opens with \"Problem\" and its number, chapter and "
         "place, a link to its solution",
         lambda: '<a href="chapter-1.html#auto_m40002_501-solution" '
         'class="os-number">Problem 1-1</a> Which atom is smallest?'
         in section),
        ("its solution, in the answer key, opens the same way, linking "
         "back",
         lambda: '<a href="1-1-atomic-structure.html#auto_m40002_501" '
         'class="os-number">Problem 1-1</a> <span class="answer-letters">'
         'b</span>' in key and "Hydrogen has one proton." in key),
        ("the Chemistry Matters page is named for its section, the dash "
         "closed up",
         lambda: "<h1>Chemistry Matters\u2014Alkaloids: From Cocaine to "
         "Dental Anesthetics</h1>" in read(out, "1-chemistry-matters.html")),
        ("a note whose title is empty has no heading for it, and what it "
         "holds no level lower for it",
         lambda: re.search(r"<h2>Why This Chapter\?</h2>\s*<div class=\"os-note box\"[^>]*>"
                           r"\s*<h3>Strategy</h3>", section)),
        ("a note's kind that ends in a question mark is followed by its "
         "title with no colon",
         lambda: '<div class="os-note why-chapter box" id="n3"><h2><span '
         'class="os-note-label">Why This Chapter?</span> Bonds Hold</h2>'
         in section),
        ("--no-boxes leaves every note no box, each still headed by its kind "
         "and its title in one heading",
         lambda: plain.returncode == 0
         and '<div class="os-note why-chapter" id="n3"><h2><span '
         'class="os-note-label">Why This Chapter?</span> Bonds Hold</h2>'
         in read(plain_out, "1-1-atomic-structure.html")
         and not any("box" in c.split() for c in re.findall(
             r'<div class="(os-note[^"]*)"', read(plain_out, "1-1-atomic-structure.html")))
         and "made boxes" not in plain.stdout and "made boxes" in result.stdout),
        ("a mechanism's caption is its figure's, as any figure's",
         lambda: '<figcaption><span class="os-label">Figure 1.1</span> '
         '<span class="os-title">MECHANISM</span> <span class="os-caption">'
         'Mechanism of a reaction.</span></figcaption>' in section),
    ]


# A book in Polish ---------------------------------------------------------

def case_polish(work):
    repo = os.path.join(work, "osbooks-psychologia")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="psychologia" style="pl-psychology"
 href="../collections/psychologia.collection.xml"/></container>""")
    write(os.path.join(repo, "collections", "psychologia.collection.xml"),
          COLLECTION.format(title="Psychologia", slug="psychologia",
                            uuid="44444444-3333-4333-8444-555555555555",
                            content="""
<col:subcollection><md:title>Wprowadzenie do psychologii</md:title>
<col:content><col:module document="m50001"/><col:module document="m50002"/>
</col:content></col:subcollection>""").replace(
              "<md:language>en</md:language>", "<md:language>pl</md:language>"))
    module(repo, "m50001", "Wprowadzenie", """
<para id="p1">Zaczynamy.</para>""", cls="introduction")
    module(repo, "m50002", "Czym jest psychologia?", """
<figure id="f1"><media alt="Mózg"><image mime-type="image/png"
src="../../media/one.png"/></media><caption>Mózg.</caption></figure>
<para id="p1" xmlns:cmlnle="http://katalysteducation.org/cmlnle/1.0"
xmlns:cxlxt="http://katalysteducation.org/cxlxt/1.0">Na <link
target-id="f1" cmlnle:case="locative"/> widać mózg, a <link
target-id="f1"/> go pokazuje. Wiele o <term
cmlnle:reference="psychologia ewolucyjna">psychologii ewolucyjnej</term>,
<term cmlnle:reference="łuk odruchowy">łuku odruchowym</term> i <term
cmlnle:reference="lęk">lęku</term> wiedział <term cxlxt:index="name"
cxlxt:name="Darwin, Karol">Karol Darwin</term>, który pisał o
<foreign xml:lang="en"><term cxlxt:index="foreign">mind</term></foreign>.
</para>
<list id="l1"><item><para id="ip1">Pierwszy punkt.</para></item></list>
""", glossary="""<glossary><definition id="d1"><term>umysł</term><meaning
id="dm1"><para id="dp1">to, co <emphasis
effect="italics">myśli</emphasis></para></meaning></definition>
</glossary>""")
    os.makedirs(os.path.join(repo, "media"), exist_ok=True)
    with open(os.path.join(repo, "media", "one.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    out = os.path.join(work, "psychologia")
    result = unpack(repo, out)
    from cnx.project import openstax_pdf_layout
    from cnx.bake.recipes import RECIPES
    import cnx.project
    import yaml
    section = read(out, "1-1-czym-jest-psychologia.html")
    # The default as someone might edit it, its opening comment gone and
    # its paper unset.
    edited = os.path.join(work, "edited", "pdf-layout.yaml")
    write(edited, "fontsize: 11pt\n\nlinestretch: 1\n")
    # And one that names a face of its own.
    named = os.path.join(work, "named", "pdf-layout.yaml")
    write(named, "fontsize: 11pt\nmainfont: Libertinus Serif\n")
    saved = cnx.project.DEFAULT_PDF_LAYOUT
    try:
        cnx.project.DEFAULT_PDF_LAYOUT = edited
        copies = [yaml.safe_load(openstax_pdf_layout("a test", style))
                  for style in ("sociology", "pl-nursing")]
        cnx.project.DEFAULT_PDF_LAYOUT = named
        copies += [yaml.safe_load(openstax_pdf_layout("a test", "sociology"))]
    finally:
        cnx.project.DEFAULT_PDF_LAYOUT = saved
    # A style of each design, Organic Chemistry's, set in its design's
    # second face, and one with no design in OpenStax's styles.
    faces = {style: yaml.safe_load(openstax_pdf_layout("a test", style))
             for style in ("psychology", "biology", "organic-chemistry", "marketing",
                           "statistics", "otto-book")}
    noto = openstax_pdf_layout("a test", "statistics")

    def index(name):
        return read(out, f"{name}.html")

    return [
        ("a book in Polish unpacks, its figure an Ilustracja",
         lambda: result.returncode == 0
         and '<span class="os-label">Ilustracja 1.1</span>' in section),
        ("and its captions' own labels are read by the Polish words",
         lambda: '  captions:\n    figure_prefixes: ["Ilustracja"]\n'
         '    table_prefixes: ["Tabela"]\n' in read(out, "conversion.yaml")),
        ("its PDF is on Letter paper, as OpenStax's is for its cosmos design, where "
         "the carnival design's Polish books, nursing and physics, are on A4",
         lambda: "papersize: letter\n" in read(out, "pdf-layout.yaml")
         and all("papersize: a4\n" in openstax_pdf_layout("a test", style)
                 for style in ("pl-nursing", "pl-u-physics"))),
        ("a default someone has edited, its opening comment gone and its paper unset, "
         "is copied whole, put on A4 for those books and given each one's face, and a "
         "face it names stays",
         lambda: copies == [dict({"fontsize": "11pt", "linestretch": 1}, **PLEX_SERIF),
                            {"fontsize": "11pt", "linestretch": 1, "papersize": "a4",
                             "mainfont": "IBMPlexSans",
                             "mainfontoptions": PLEX_SERIF["mainfontoptions"]},
                            {"fontsize": "11pt", "mainfont": "Libertinus Serif"}]),
        ("each book's text is in its design's face, as OpenStax sets it, named by its "
         "four files: cosmos's IBM Plex Serif, with IBM Plex Math for formulas, "
         "carnival's IBM Plex Sans, Organic Chemistry's Plex Serif, and cardboard's and "
         "corn's Noto Sans, with Noto Sans Math, which the build sets formulas in where "
         "TeX has a version with a MATH table; a style with no design keeps the default's "
         "face",
         lambda: [(faces[s].get("mainfont"), faces[s].get("mathfont")) for s in
                  ("psychology", "biology", "organic-chemistry", "marketing", "statistics",
                   "otto-book")]
         == [("IBMPlexSerif", "IBMPlexMath-Regular.otf"), ("IBMPlexSans", None),
             ("IBMPlexSerif", "IBMPlexMath-Regular.otf"), ("NotoSans", "NotoSansMath-Regular.ttf"),
             ("NotoSans", "NotoSansMath-Regular.ttf"), (None, None)]
         and all(faces[s]["mainfontoptions"] == PLEX_SERIF["mainfontoptions"]
                 for s in ("psychology", "biology", "organic-chemistry"))
         and all(faces[s]["mainfontoptions"] == ["Extension=.ttf"]
                 + PLEX_SERIF["mainfontoptions"][1:] for s in ("marketing", "statistics"))
         and noto.endswith("they're in\n# Latin Modern Math with no warning.\n"
                           "mainfont: NotoSans\nmainfontoptions:\n  - Extension=.ttf\n"
                           "  - UprightFont=*-Regular\n  - BoldFont=*-Bold\n"
                           "  - ItalicFont=*-Italic\n  - BoldItalicFont=*-BoldItalic\n"
                           "mathfont: NotoSansMath-Regular.ttf\n")),
        ("every style a recipe bakes has an OpenStax design, or none in OpenStax's styles",
         lambda: sorted(style for style in RECIPES if not cnx.project.design_face(style))
         == ["ap-history", "otto-book"]),
        ("a link names its target in the case its sentence wants, the "
         "nominative where it names none",
         lambda: 'Na <a href="#f1">Ilustracji 1.1</a> widać mózg, a '
         '<a href="#f1">Ilustracja 1.1</a> go pokazuje' in section),
        ("a list item that is one paragraph is the paragraph's words, "
         "its id kept",
         lambda: '<li id="ip1">Pierwszy punkt.</li>' in section),
        ("a meaning that is one paragraph keeps its italics, and the "
         "paragraph's id",
         lambda: re.search(r'<dd id="dm1"><span id="dp1"></span>to, co '
                           r'<em>myśli</em></dd>',
                           read(out, "1-kluczowe-pojecia.html"))),
        ("terms, names, and foreign words are each in an index of their "
         "own, a term by its form for the index",
         lambda: "psychologia ewolucyjna" in flat(index("skorowidz-rzeczowy"))
         and "Darwin, Karol" in flat(index("skorowidz-nazwisk"))
         and 'lang="en">mind' in index("skorowidz-terminow-obcojezycznych")),
        ("the index is in Polish order, Ł after L, each its own group",
         lambda: re.search(r"<h2>L</h2>.*lęk.*<h2>Ł</h2>.*łuk odruchowy.*"
                           r"<h2>P</h2>.*psychologia ewolucyjna",
                           index("skorowidz-rzeczowy"), re.S)),
        ("its footer is OpenStax's in Polish, cookbook's words on a page of its PDF",
         lambda: '  footer: "Podręcznik dostępny za darmo na openstax.org."\n'
         in read(out, "conversion.yaml")),
    ]


# A book in Spanish --------------------------------------------------------

def case_spanish(work):
    """A book in Spanish baked as statistics, the style of OpenStax's
    two Spanish statistics books, with cookbook's Spanish words: the
    common ones, statistics', and the one cookbook lacks, "problem"."""
    repo = os.path.join(work, "osbooks-introduccion-estadistica")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="introduccion-estadistica" style="statistics"
 href="../collections/introduccion-estadistica.collection.xml"/></container>""")
    write(os.path.join(repo, "collections", "introduccion-estadistica.collection.xml"),
          COLLECTION.format(title="Introducción a la estadística",
                            slug="introduccion-estadistica",
                            uuid="55555555-3333-4333-8444-555555555555",
                            content="""
<col:subcollection><md:title>Muestreo y datos</md:title>
<col:content><col:module document="m60001"/><col:module document="m60002"/>
</col:content></col:subcollection>""").replace(
              "<md:language>en</md:language>", "<md:language>es</md:language>"))
    module(repo, "m60001", "Introducción", """
<para id="p1">Empezamos.</para>""", cls="introduction")
    module(repo, "m60002", "Definiciones", """
<figure id="f1"><media alt="Un dado"><image mime-type="image/png"
src="../../media/one.png"/></media><caption>Un dado.</caption></figure>
<table id="t1" summary="Dos números"><title>Datos</title><tgroup cols="2"><tbody>
<row><entry>1</entry><entry>2</entry></row></tbody></tgroup></table>
<para id="p1">La <link target-id="f1"/> y la <link target-id="t1"/>.</para>
<example id="e1"><exercise id="ex1"><problem id="pr1"><para id="pp1">¿Cuál es la
media?</para></problem><solution id="so1"><para id="sp1">Es 1,5.</para></solution>
</exercise></example>
<note id="n1" class="statistics try"><exercise id="ex2"><problem id="pr2"><para
id="pp2">Calcule la mediana.</para></problem><solution id="so2"><para id="sp2">Es
1,5.</para></solution></exercise></note>
<note id="n2" class="statistics collab"><label/><para id="cp1">Intente este
ejercicio en clase.</para></note>
<section id="s1" class="summary"><title>Definiciones</title><para id="sm1">Un
resumen.</para></section>
<section id="s2" class="practice"><exercise id="ex3"><problem id="pr3"><para
id="pp3">¿Qué es una muestra?</para></problem><solution id="so3"><para id="sp3">Un
subconjunto.</para></solution></exercise></section>
""", glossary="""<glossary><definition id="d1"><term>ordinal</term><meaning
id="dm1">Un nivel.</meaning></definition><definition id="d2"><term>ñandú</term><meaning
id="dm2">Un ave.</meaning></definition><definition id="d3"><term>nube</term><meaning
id="dm3">Un cúmulo.</meaning></definition><definition id="d4"><term>nominal</term><meaning
id="dm4">Otro nivel.</meaning></definition><definition id="d5"><term>año</term><meaning
id="dm5">Doce meses.</meaning></definition><definition id="d6"><term>anzuelo</term><meaning
id="dm6">Un gancho.</meaning></definition></glossary>""")
    os.makedirs(os.path.join(repo, "media"), exist_ok=True)
    with open(os.path.join(repo, "media", "one.png"), "wb") as fh:
        fh.write(ONE_PIXEL)
    out = os.path.join(work, "estadistica")
    result = unpack(repo, out)
    section = read(out, "1-1-definiciones.html")

    def title_of(name):
        match = re.search(r"<h1>(.*?)</h1>", read(out, name))
        return match.group(1) if match else None
    return [
        ("a book in Spanish unpacks, its figure a Figura and its table a Tabla, as "
         "links to them name them",
         lambda: result.returncode == 0
         and '<span class="os-label">Figura 1.1</span>' in section
         and '<span class="os-label">Tabla 1.1</span>' in section
         and 'La <a href="#f1">Figura 1.1</a> y la <a href="#t1">Tabla 1.1</a>.' in section),
        ("and its captions' own labels are read by the Spanish words, its footer "
         "OpenStax's in Spanish, cookbook's words on a page of its PDF",
         lambda: '  captions:\n    figure_prefixes: ["Figura"]\n'
         '    table_prefixes: ["Tabla"]\n' in read(out, "conversion.yaml")
         and '  footer: "Acceso gratis en openstax.org."\n' in read(out, "conversion.yaml")),
        ("an example is an Ejemplo, its problem headed Problema, which cookbook has no "
         "Spanish for, and its solution Solución",
         lambda: "<h2>Ejemplo 1.1 </h2>" in section
         and '<div class="os-problem" id="pr1"><h3>Problema</h3>' in section
         and '<div class="os-solution" id="so1"><h3>Solución</h3>' in section),
        ("statistics' notes are in its Spanish, Inténtelo and Ejercicio colaborativo",
         lambda: "<h2>Inténtelo 1.1</h2>" in section
         and "<h2>Ejercicio colaborativo</h2>" in section),
        ("the chapter's pages are titled and named in Spanish",
         lambda: [title_of(name) for name in (
             "1-terminos-clave.html", "1-repaso-del-capitulo.html", "1-practica.html",
             "1-soluciones.html")]
         == ["Términos clave", "Repaso del capítulo", "Práctica", "Soluciones"]
         and '- title: "Capítulo 1 Muestreo y datos"' in read(out, "project.yaml")),
        ("the glossary is in Spanish order, ñ after n, in a word as at its start",
         lambda: re.findall(r"</span>([^<]+)</dt>", read(out, "1-terminos-clave.html"))
         == ["anzuelo", "año", "nominal", "nube", "ñandú", "ordinal"]),
    ]


# Cookbook's Spanish words as the port has them -----------------------------

def case_spanish_strings(work):
    """Cookbook's Spanish words, as case_cookbook_words checks them."""
    return case_cookbook_words("es", "Spanish")


def case_polish_strings(work):
    """Cookbook's Polish words, as case_cookbook_words checks them."""
    return case_cookbook_words("pl", "Polish")


# The port's words for a key cookbook has none for, in a language: the
# heading the statistics recipe gives an example's problem, which shows
# "Translation missing: es.problem" in OpenStax's Introducción a la
# estadística.
NOT_COOKBOOKS = {"es": {("problem",)}, "pl": set()}


def case_cookbook_words(language, name):
    """The port's words in the language against cookbook's. A Spanish word
    is for a key the port's English has, which a recipe looks up; Polish
    has keys of its own, a word's grammatical cases and its recipes' (a
    pl- style), which only cookbook can check. With CNX_COOKBOOK naming a
    clone of openstax/cookbook, each is cookbook's (lib/locales/LANGUAGE.yml
    and each recipe's locales/LANGUAGE.yml), its &amp; read as &, but those
    of NOT_COOKBOOKS, which cookbook lacks; and each of cookbook's that the
    port's English has is ported, and each of a recipe's in the language
    alone."""
    import html
    from cnx.bake import strings as S
    common, by_style = {"es": (S.COMMON_ES, S.BY_STYLE_ES),
                        "pl": (S.COMMON_PL, S.BY_STYLE_PL)}[language]

    def paths(d, prefix=()):
        for key, value in d.items():
            if isinstance(value, dict):
                yield from paths(value, prefix + (key,))
            else:
                yield prefix + (key,), value

    def has(d, path):
        for part in path:
            if not isinstance(d, dict) or part not in d:
                return False
            d = d[part]
        return not isinstance(d, dict)
    english_any = [S.COMMON] + list(S.BY_STYLE.values())
    checks = []
    if language == "es":
        orphans = [".".join(p) for p, _ in paths(common)
                   if not any(has(d, p) for d in english_any)]
        for style, extra in by_style.items():
            english = S.merged(S.COMMON, S.BY_STYLE.get(style, {}))
            orphans += [f"{style}: " + ".".join(p) for p, _ in paths(extra)
                        if not has(english, p)]
        checks.append((f"every {name} word is for a key the English has",
                       lambda: orphans == []))
    cookbook = os.environ.get("CNX_COOKBOOK")
    if not cookbook:
        print(f"  skip  set CNX_COOKBOOK to a clone of openstax/cookbook to compare the "
              f"{name} words with its own")
        return checks
    import yaml
    differ, missing = [], []

    def compare(path, ours, used):
        """Cookbook's file at path against ours, used saying whether the
        port looks a key up."""
        with open(path, encoding="utf-8") as fh:
            theirs = yaml.safe_load(fh)[language]
        for key, value in paths(theirs):
            value = html.unescape(str(value))
            if has(ours, key):
                got = ours
                for part in key:
                    got = got[part]
                if got != value:
                    differ.append((path, ".".join(key), got, value))
            elif used(key):
                missing.append((path, ".".join(key)))
        for key, _ in paths(ours):
            if not has(theirs, key) and key not in NOT_COOKBOOKS[language]:
                differ.append((path, ".".join(key), "not cookbook's"))
    compare(os.path.join(cookbook, "lib", "locales", language + ".yml"), common,
            lambda key: any(has(d, key) for d in english_any))
    recipes = os.path.join(cookbook, "lib", "recipes")
    own = sorted(r for r in os.listdir(recipes)
                 if os.path.exists(os.path.join(recipes, r, "locales", language + ".yml")))
    for recipe in own:
        english = S.merged(S.COMMON, S.BY_STYLE.get(recipe, {}))
        # A recipe in the language alone (pl-economics) looks up its own.
        alone = recipe not in S.BY_STYLE
        compare(os.path.join(recipes, recipe, "locales", language + ".yml"),
                by_style.get(recipe, {}),
                lambda key, english=english, alone=alone: alone or has(english, key))

    def none(found):
        if found:
            print("  " + repr(found[:5]))
        return not found
    but = ", but " + ", ".join(".".join(k) + "'s" for k in sorted(NOT_COOKBOOKS[language])) \
        if NOT_COOKBOOKS[language] else ""
    return checks + [
        (f"each recipe of cookbook's with {name} words has them here",
         lambda: own and sorted(by_style) == own),
        (f"each {name} word is cookbook's{but}", lambda: none(differ)),
        ("and each of cookbook's that the port looks up is here",
         lambda: none(missing)),
    ]


# A book whose end-of-chapter pages are a group of their own ---------------

def case_review(work):
    repo = os.path.join(work, "osbooks-skills")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-skills" style="bca"
 href="../collections/tiny-skills.collection.xml"/>
</container>""")
    write(os.path.join(repo, "collections", "tiny-skills.collection.xml"),
          COLLECTION.format(title="Tiny Skills", slug="tiny-skills",
                            uuid="11111111-2222-4333-8444-777777777777",
                            content="""
<col:subcollection><md:title>Using Software</md:title><col:content>
<col:module document="m30001"/>
<col:module document="m30002"/>
</col:content></col:subcollection>"""))
    module(repo, "m30001", "Chapter Scenario", """
<para id="p1">A day at work.</para>""", cls="introduction")
    module(repo, "m30002", "Spreadsheets", """
<para id="p1">A <term id="t1">cell</term> holds a value.</para>
<section id="s1" class="section-summary"><title>Summary</title>
<para id="p2">Cells hold values.</para></section>
<section id="s2" class="review-questions"><title>Review</title>
<exercise id="e1"><problem id="pr1"><para id="p3">What is a
cell?</para></problem></exercise></section>""", glossary="""
<glossary><definition id="d1"><term>cell</term><meaning id="m1">a box of a
sheet</meaning></definition></glossary>""")
    out = os.path.join(work, "skills")
    result = unpack(repo, out)
    import yaml
    contents = yaml.safe_load(read(out, "project.yaml"))["project"]["contents"]
    chapter = next(item for item in contents if isinstance(item, dict) and "title" in item)
    group = [item for item in chapter["items"] if isinstance(item, dict)
             and "title" in item]
    names = [item if isinstance(item, str) else item.get("page")
             for item in (group[0]["items"] if group else [])]
    return [
        ("its end-of-chapter pages are a group in their chapter, \"Chapter "
         "Review\", each named with the chapter's number as OpenStax "
         "names it",
         lambda: result.returncode == 0 and group
         and group[0]["title"] == "Chapter Review"
         and names == ["1-key-terms", "1-summary", "1-review-questions"]),
    ]


# A nursing book's references, gathered by chapter -----------------------

def case_references(work):
    repo = os.path.join(work, "osbooks-nursing")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-nursing" style="nursing-external"
 href="../collections/tiny-nursing.collection.xml"/>
</container>""")
    write(os.path.join(repo, "collections", "tiny-nursing.collection.xml"),
          COLLECTION.format(title="Tiny Nursing", slug="tiny-nursing",
                            uuid="11111111-2222-4333-8444-888888888888",
                            content="""
<col:subcollection><md:title>Drugs</md:title><col:content>
<col:module document="m40001"/>
<col:module document="m40002"/>
</col:content></col:subcollection>"""))
    module(repo, "m40001", "Introduction", """
<para id="p1">Drugs help.</para>""", cls="introduction")
    module(repo, "m40002", "Doses", """
<section id="lo" class="learning-objectives"><title>Learning
Outcomes</title><list id="l1"><item>Define a dose.</item>
<item>Name a drug.</item></list></section>
<para id="p1">A dose is an amount.</para>
<section id="r1" class="references"><title>References</title>
<para id="p2">Smith, J. (2020). <emphasis effect="italics">Doses</emphasis>.
</para></section>""")
    out = os.path.join(work, "nursing")
    result = unpack(repo, out)
    references = read(out, "references.html") \
        if os.path.exists(place(out, "references.html")) else ""
    # Anatomy and Physiology's: each section's under its page's numbered
    # title, a heading of plain words, since a reader's contents (the
    # EPUB's navigation) shows a heading's spans, and an empty one is
    # epubcheck's error.
    anatomy = os.path.join(work, "osbooks-anatomy")
    write(os.path.join(anatomy, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-anatomy" style="anatomy"
 href="../collections/tiny-anatomy.collection.xml"/>
</container>""")
    write(os.path.join(anatomy, "collections", "tiny-anatomy.collection.xml"),
          COLLECTION.format(title="Tiny Anatomy", slug="tiny-anatomy",
                            uuid="11111111-2222-4333-8444-999999999999",
                            content="""
<col:subcollection><md:title>Cells</md:title><col:content>
<col:module document="m40011"/>
<col:module document="m40012"/>
</col:content></col:subcollection>"""))
    module(anatomy, "m40011", "Introduction", """
<para id="p1">Cells are small.</para>""", cls="introduction")
    module(anatomy, "m40012", "The Cytoplasm", """
<para id="p1">It fills the cell.</para>
<section id="r1" class="references"><title>References</title>
<para id="p2">Jones, K. (2019). <emphasis effect="italics">Cells</emphasis>.
</para></section>""")
    out2 = os.path.join(work, "anatomy")
    result2 = unpack(anatomy, out2)
    gathered = read(out2, "references.html") \
        if os.path.exists(place(out2, "references.html")) else ""
    return [
        ("each chapter's references on one page at the book's end, under "
         "a heading holding a link to the chapter",
         lambda: result.returncode == 0
         and '<h2><a href="1-introduction.html">Chapter 1 Drugs</a></h2>'
         in references and "Smith, J. (2020)" in references
         and "Smith" not in read(out, "1-1-doses.html")),
        ("learning outcomes numbered with their section's number keep it, "
         "bulleted, as a numbered list can't number so",
         lambda: re.search(r'<ul id="l1" class="os-abstract"><li><span '
                           r'class="os-abstract-token">1\.1\.1</span> <span '
                           r'class="os-abstract-content">Define a dose\.</span>',
                           read(out, "1-1-doses.html"))),
        ("Anatomy and Physiology's references under their page's numbered "
         "title, a heading of plain words keeping the section's id",
         lambda: result2.returncode == 0
         and re.search(r'<h2 id="r1">1\.1 The Cytoplasm\s*</h2>', gathered)
         and "Jones, K. (2019)" in gathered
         and "os-" not in gathered),
    ]


# A math book, baked as College Algebra is ------------------------------

def case_precalculus(work):
    repo = os.path.join(work, "osbooks-algebra")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-algebra" style="precalculus"
 href="../collections/tiny-algebra.collection.xml"/>
</container>""")
    write(os.path.join(repo, "collections", "tiny-algebra.collection.xml"),
          COLLECTION.format(title="Tiny Algebra", slug="tiny-algebra",
                            uuid="11111111-2222-4333-8444-999999999999",
                            content="""
<col:subcollection><md:title>Numbers</md:title><col:content>
<col:module document="m50001"/>
<col:module document="m50002"/>
</col:content></col:subcollection>"""))
    module(repo, "m50001", "Introduction to Numbers", """
<para id="p1">Numbers count\x97one, two\x96and they\x92re kept.</para>""",
           cls="introduction")
    module(repo, "m50002", "Real Numbers", """
<section id="s1"><title>Classifying</title>
<para id="p7">Read <m:math><m:mrow><m:mo>“</m:mo><m:mn>5</m:mn>
<m:mo>−</m:mo><m:mn>3</m:mn><m:mo>"</m:mo></m:mrow></m:math> as
five minus three, <m:math><m:mtext mathvariant="bold-italic">x</m:mtext>
</m:math> as a variable, and <m:math><m:munder><m:mrow><m:mi>x</m:mi>
<m:mo>+</m:mo><m:mi>y</m:mi></m:mrow><m:mo>︸</m:mo></m:munder>
</m:math> as a sum.</para>
<example id="ex1"><exercise id="exe1"><problem id="pe1"><para id="p1">Is 2
whole?</para></problem><solution id="se1"><para id="p2">Yes.</para>
</solution></exercise></example>
<note id="n1" class="try"><exercise id="tr1"><problem id="pt1"><para
id="p3">Is 3 whole?</para><list id="l1" list-type="enumerated"
class="circled"><item><span class="token">\u24d0</span> as a word</item>
<item><span class="token">\u24d1</span> as a digit</item></list></problem>
<solution id="st1"><para id="p4">Yes.</para></solution></exercise></note>
</section>
<section id="s2" class="section-exercises"><title>1.1 Section Exercises</title>
<section id="s3"><title>Verbal</title>
<exercise id="e1"><problem id="pr1"><para id="p5">Is 4 whole?</para>
</problem><solution id="so1"><para id="p6">Yes.</para></solution>
</exercise></section></section>""")
    out = os.path.join(work, "algebra")
    result = unpack(repo, out)
    section = read(out, "1-1-real-numbers.html")
    key = read(out, "chapter-1.html")
    intro = read(out, "1-introduction-to-numbers.html")

    def outline(html):
        return [(int(m.group(1)), " ".join(re.sub(r"<[^>]+>", "",
                                                   m.group(2)).split()))
                for m in re.finditer(r"<h([1-6])[^>]*>(.*?)</h\1>", html,
                                     re.S)]
    return [
        ("its examples and Try It notes numbered in their page, its "
         "section's exercises under a heading of their own, their own "
         "sections a level down",
         lambda: result.returncode == 0 and outline(section) == [
             (1, "1.1 Real Numbers"), (2, "Classifying"), (3, "Example 1"),
             (4, "Solution"), (3, "Try It #1"),
             (2, "1.1 Section Exercises"), (3, "Verbal")]),
        ("a circled list is bulleted, its circled letters kept, where "
         "numbered it would read 1. \u24d0",
         lambda: re.search(r'<ul class="circled" id="l1"><li><span '
                           r'class="token">\u24d0</span> as a word</li>',
                           section)),
        ("a quotation mark in a formula is text there, a letter set as bold "
         "italic text a variable, which Pandoc can read back, and an "
         "underbrace written with a brace for vertical text the brace "
         "mathematics has",
         lambda: re.search(r'<mtext>\u201c</mtext><mn>5</mn>\s*<mo>\u2212'
                           r'</mo><mn>3</mn><mtext>"</mtext>', section)
         and '<mi mathvariant="bold-italic">x</mi>' in section
         and "<mo>\u23df</mo>" in section and "\ufe38" not in section),
        ("a Windows character the source holds as a control code is that "
         "character",
         lambda: "Numbers count\u2014one, two\u2013and they\u2019re kept."
         in intro),
        ("the answer key's page holds the Try It solutions under each "
         "page's numbered title, then the section's exercises'",
         lambda: outline(key) == [
             (1, "Chapter 1"), (2, "Try It"), (3, "1.1 Real Numbers"),
             (2, "1.1 Section Exercises")]
         and "Yes." in key and 'href="1-1-real-numbers.html#e1"' in key),
    ]


# A dev-math book's worked examples, their steps laid out in tables ---------

STEP_TABLES = """
<section id="s1"><title>Ratios</title>
<example id="ex1"><para id="p2">Write 21 out of 100 as a percent.</para>
<table id="steps1" class="unnumbered unstyled" summary="No Summary"
 aria-label="In this figure we have two columns of steps."><label/>
<tgroup cols="2"><tbody>
<row><entry>The amount we want to convert is <m:math><m:mn>21</m:mn></m:math>
out of <m:math><m:mn>100</m:mn></m:math>.</entry><entry><m:math><m:mn>21</m:mn>
</m:math> out of <m:math><m:mn>100</m:mn></m:math></entry></row>
<row><entry>Write as a ratio.</entry><entry><m:math><m:mfrac><m:mn>21</m:mn><m:mn>100</m:mn></m:mfrac></m:math></entry></row>
<row><entry>Convert the 21 per 100 to percent.</entry><entry><m:math>
<m:mn>21%</m:mn></m:math></entry></row>
</tbody></tgroup></table>
<table id="steps2" class="unstyled" summary="Steps for adding."><label/>
<tgroup cols="2"><tbody>
<row><entry>Write a phrase.</entry><entry>Seven plus twelve.</entry></row>
<row><entry>Translate.</entry><entry><m:math><m:mn>7</m:mn><m:mo>+</m:mo>
<m:mn>12</m:mn></m:math></entry></row>
<row><entry>Simplify.</entry><entry><m:math><m:mn>19</m:mn></m:math></entry></row>
</tbody></tgroup></table>
<table id="steps3" class="unnumbered unstyled" summary="Steps for naming.">
<tgroup cols="2"><tbody>
<row><entry>Read the problem.</entry><entry>Two values.</entry></row>
<row><entry>Name them:</entry></row>
<row><entry><emphasis effect="bold">Name</emphasis></entry><entry><emphasis
effect="bold">Value</emphasis></entry></row>
<row><entry>x</entry><entry>1</entry></row>
<row><entry>y</entry><entry>2</entry></row>
</tbody></tgroup></table>
</example>
<table id="kinds" class="unnumbered unstyled" summary="."
 aria-label="The top row of this table, which is a header row, names the kinds.">
<tgroup cols="3"><tbody>
<row><entry/><entry>Polynomial</entry><entry>Terms</entry></row>
<row><entry>Monomial</entry><entry><m:math><m:mn>14</m:mn></m:math></entry><entry>1</entry></row>
<row><entry>Binomial</entry><entry><m:math><m:mi>y</m:mi><m:mo>+</m:mo><m:mn>3</m:mn>
</m:math></entry><entry>2</entry></row>
</tbody></tgroup></table>
<table id="pictures" class="unnumbered unstyled" summary="Points">
<tgroup cols="3"><tbody>
<row><entry/><entry><media id="i1" alt="x equals zero"><image mime-type="image/png"
 src="../../media/one.png"/></media></entry><entry><media id="i2" alt="y equals zero">
<image mime-type="image/png" src="../../media/one.png"/></media></entry></row>
<row><entry>Substitute.</entry><entry><media id="i3" alt="zero minus four y"><image
 mime-type="image/png" src="../../media/one.png"/></media></entry><entry><media id="i4"
 alt="x minus zero"><image mime-type="image/png" src="../../media/one.png"/></media>
</entry></row>
<row><entry>Solve.</entry><entry><media id="i5" alt="y is minus two"><image
 mime-type="image/png" src="../../media/one.png"/></media></entry><entry><media id="i6"
 alt="x is eight"><image mime-type="image/png" src="../../media/one.png"/></media>
</entry></row>
</tbody></tgroup></table>
<table id="spaced" class="unnumbered unstyled" summary="Two tables of values">
<tgroup cols="5"><tbody>
<row><entry><emphasis effect="bold">x</emphasis></entry><entry><emphasis
effect="bold">y</emphasis></entry><entry morerows="3"/><entry><emphasis
effect="bold">x</emphasis></entry><entry><emphasis effect="bold">y</emphasis></entry></row>
<row><entry>0</entry><entry>0</entry><entry>0</entry><entry>4</entry></row>
<row><entry>1</entry><entry>4</entry><entry>1</entry><entry>4</entry></row>
<row><entry>2</entry><entry>8</entry><entry>2</entry><entry>4</entry></row>
</tbody></tgroup></table>
<table id="data1" summary="Prices of fruit">
<tgroup cols="2"><thead><row><entry>Fruit</entry><entry>Price</entry></row></thead>
<tbody><row><entry>Apple</entry><entry>1</entry></row>
<row><entry>Pear</entry><entry>2</entry></row></tbody></tgroup></table>
<example id="ex2"><para id="p3">Subtract 7 from 12.</para>
<table id="steps4">
<tgroup cols="2"><tbody>
<row><entry/><entry><m:math><m:mn>12</m:mn><m:mo>&#8722;</m:mo><m:mn>7</m:mn></m:math></entry></row>
<row><entry>Subtract.</entry><entry><m:math><m:mn>5</m:mn></m:math></entry></row>
</tbody></tgroup></table>
</example>
<table id="days" summary="A stock's changes"
 aria-label="The table has two columns, the days of the week and the changes.">
<tgroup cols="2"><tbody>
<row><entry>Monday</entry><entry><m:math><m:mn>&#8722;504</m:mn></m:math></entry></row>
<row><entry>Tuesday</entry><entry><m:math><m:mo>+</m:mo><m:mn>142</m:mn></m:math></entry></row>
<row><entry>Wednesday</entry><entry><m:math><m:mn>&#8722;449</m:mn></m:math></entry></row>
</tbody></tgroup></table>
</section>"""


def build_steps(repo):
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-prealgebra" style="dev-math"
 href="../collections/tiny-prealgebra.collection.xml"/>
<book slug="tiny-precalculus" style="precalculus"
 href="../collections/tiny-precalculus.collection.xml"/>
</container>""")
    for slug, title, uuid, first in (
            ("tiny-prealgebra", "Tiny Prealgebra", "aaaaaaaaaaaa", 60001),
            ("tiny-precalculus", "Tiny Precalculus", "bbbbbbbbbbbb", 60003)):
        write(os.path.join(repo, "collections", f"{slug}.collection.xml"),
              COLLECTION.format(title=title, slug=slug,
                                uuid=f"11111111-2222-4333-8444-{uuid}",
                                content=f"""
<col:subcollection><md:title>Fractions</md:title><col:content>
<col:module document="m{first}"/>
<col:module document="m{first + 1}"/>
</col:content></col:subcollection>"""))
        module(repo, f"m{first}", "Introduction to Fractions", """
<para id="p1">Fractions name parts of a whole.</para>""", cls="introduction")
        module(repo, f"m{first + 1}", "Ratios", STEP_TABLES)
    os.makedirs(os.path.join(repo, "media"), exist_ok=True)
    with open(os.path.join(repo, "media", "one.png"), "wb") as fh:
        fh.write(ONE_PIXEL)


def tables_of(html):
    """Each table's id and the attributes it opens with."""
    return {m.group(1): m.group(0) for m in re.finditer(
        r'<table id="([^"]+)"[^>]*>', html)}


def stepped(tables, name, kind="steps"):
    """Whether the table of an id in tables (tables_of) is of the class
    steps, or of another kind."""
    found = re.search(r'\bclass="([^"]*)"', tables.get(name, ""))
    return bool(found) and kind in found.group(1).split()


def ruled(tables, name):
    """Whether the table of an id in tables (tables_of) is of the class
    row-rules, a rule under each row of its body."""
    return stepped(tables, name, "row-rules")


def key_equations_table(cls):
    """A table of a class in a Key Equations section, as the unpacker reads
    one (cnx.steptables.in_key_equations)."""
    from lxml import etree
    section = etree.fromstring('<section class="key-equations"><table class="%s"/></section>'
                               % cls)
    return section[0]


def case_step_tables(work):
    from lxml import etree
    from cnx import mathtex, project, steptables
    repo = os.path.join(work, "osbooks-steps")
    build_steps(repo)
    out = os.path.join(work, "steps")
    result = unpack(repo, out, "--book", "tiny-prealgebra")
    page = read(out, "1-1-ratios.html")
    tables = tables_of(page)
    report = report_of(out)
    kept = {r["Detail"].split(" ")[0] for r in report
            if r["Check"] == "table-kept-as-data"}
    labels = [r["Detail"] for r in report
              if r["Check"] == "table-label-left-out"]
    with open(place(out, "table-captions.csv"), encoding="utf-8-sig") as fh:
        drafted = {r["Label"]: r["Description"] for r in csv.DictReader(fh)}
    other = os.path.join(work, "precalculus")
    unpack(repo, other, "--book", "tiny-precalculus")
    other_tables = tables_of(read(other, "1-1-ratios.html"))

    # Converted, where Pandoc 3.9 or later is installed.
    converted, guessed, missing = None, [], []
    version = pandoc_version()
    if version is not None and version >= (3, 9):
        write(place(out, "conversion.yaml"), read(out, "conversion.yaml")
              + "targets:\n  html:\n    format: html\n")
        run = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                              "--quiet"], cwd=out, capture_output=True, text=True,
                             stdin=subprocess.DEVNULL)
        page_out = place(out, "html", "1-1-ratios.html")
        converted = read(page_out) if run.returncode == 0 and os.path.exists(
            page_out) else ""
        with open(place(out, "table-headers-new.csv"), encoding="utf-8-sig") as fh:
            guessed = sorted((r["preview"], r["headers"]) for r in csv.DictReader(fh))
        if os.path.exists(place(out, "table-captions-missing.csv")):
            with open(place(out, "table-captions-missing.csv"),
                      encoding="utf-8-sig") as fh:
                missing = [r["Label"] for r in csv.DictReader(fh)]

    def presentation(name):
        return 'role="presentation"' in tables.get(name, "")

    def tex(markup):
        return mathtex.tex(etree.fromstring(
            '<math xmlns="http://www.w3.org/1998/Math/MathML">%s</math>'
            % markup))
    return [
        ("a worked example's steps, a table OpenStax classes unstyled with "
         "no head and no caption but its number, is a layout table",
         lambda: result.returncode == 0 and presentation("steps1")
         and presentation("steps2") and presentation("steps3")
         and "Table 1.1" in page and not presentation("data1")),
        ("and so are steps OpenStax gives no class, as a dev-math book writes "
         "some, numbered as OpenStax numbers a table of no class",
         lambda: presentation("steps4") and "Table 1.3" in page),
        ("but a table of no class that OpenStax labels is a data table, as "
         "OpenStax's own HTML has it, and isn't reported: such tables are "
         "tables of values and of data, most of them",
         lambda: "days" in tables and not presentation("days")
         and "days" not in kept),
        ("steps laid out so are of the class steps too, which every format draws "
         "without a table of data's rules; a table of data, one kept a data table, and "
         "another book's tables aren't",
         lambda: all(stepped(tables, n) for n in ("steps1", "steps2", "steps3", "steps4"))
         and not any(stepped(tables, n) for n in ("data1", "days", "kinds", "pictures",
                                                    "spaced"))
         and other_tables and not any(stepped(other_tables, n) for n in other_tables)),
        ("a table OpenStax's math books draw with a light rule under each row is of the "
         "class row-rules, which every format but Word draws so: in a dev-math book, its "
         "steps, classed unstyled or of no class, and its tables of data classed unstyled, "
         "not one of no class; in a precalculus book, its tables classed unstyled, not steps "
         "of no class, a table of data there",
         lambda: all(ruled(tables, n) for n in ("steps1", "steps2", "steps3", "steps4",
                                                 "kinds", "pictures", "spaced"))
         and not any(ruled(tables, n) for n in ("data1", "days"))
         and all(ruled(other_tables, n) for n in ("steps1", "steps2", "steps3", "kinds",
                                                   "pictures", "spaced"))
         and not any(ruled(other_tables, n) for n in ("data1", "steps4", "days"))),
        ("a Key Equations table is ruled so where it's classed unstyled, as any table is, "
         "in the lighter gray a calculus or algebra-1 book draws it in (row-rules-faint), "
         "and of another class not even there; a book of another design rules none; and the "
         "styles that rule tables are the corn design's (cnx.project.DESIGNS)",
         lambda: steptables.row_rules(key_equations_table("unstyled"), "calculus", False)
         == ["row-rules", "row-rules-faint"]
         and steptables.row_rules(key_equations_table("unnumbered unstyled"), "algebra-1",
                                  False) == ["row-rules", "row-rules-faint"]
         and steptables.row_rules(key_equations_table("unnumbered"), "calculus", False) == []
         and steptables.row_rules(key_equations_table(""), "algebra-1", False) == []
         and steptables.row_rules(key_equations_table("unstyled"), "precalculus", False)
         == ["row-rules"]
         and steptables.row_rules(key_equations_table("unstyled"), "hs-physics", False) == []
         and steptables.row_rules(key_equations_table("unstyled"), "sociology", True) == []
         and steptables.RULED_STYLES == set(project.DESIGNS["corn"][1])),
        ("the header guess reads a table as Pandoc gives it to the guess: "
         "a ratio set as a fraction is a formula, not the number 21100 "
         "under a row of words, and a short row is padded, not a band "
         "across the table over a part that has a header row",
         lambda: presentation("steps1") and presentation("steps3")
         and not kept & {"steps1", "steps3"}),
        ("and a table of nothing but pictures has no text of its own, as "
         "convert.py's census reads it, whatever the pictures' descriptions "
         "say: the filter makes it a figure",
         lambda: steptables.header_guess(etree.fromstring(
             "<table><tbody>" + "".join(
                 "<tr>%s</tr>" % "".join('<td><img src="a.png" alt="%s"/></td>' % a
                                         for a in row)
                 for row in (("Price", "Size"), ("1", "2"), ("3", "4"), ("5", "6")))
             + "</tbody></table>")) is None),
        ("one the guess reads a header row in is left a data table and "
         "reported: labels along the top beside a blank corner, pictures "
         "whose descriptions label the top, and a header row over two "
         "tables an empty column keeps apart, the column dropped as "
         "html-source.lua drops it",
         lambda: kept == {"kinds", "pictures", "spaced"}
         and not any(presentation(n) for n in kept)),
        ("OpenStax's label for a table isn't written, a layout table's or "
         "a data table's, and each is in the report",
         lambda: "aria-label" not in page
         and labels == ["steps1, a layout table: In this figure we have "
                        "two columns of steps.",
                        "kinds: The top row of this table, which is a header "
                        "row, names the kinds.",
                        "days: The table has two columns, the days of the "
                        "week and the changes."]),
        ("no description is drafted for a layout table, or from a summary "
         "that says nothing (\"No Summary\", \".\")",
         lambda: set(drafted.values()) == {"Points", "Two tables of values",
                                           "Prices of fruit", "A stock's changes"}
         and "2 table summary(ies) say nothing" in result.stdout
         and "4 table(s) that only lay things out" in result.stdout),
        ("a book of another style keeps such tables data tables, of that "
         "class or of none",
         lambda: other_tables and not any(
             'role="presentation"' in t for t in other_tables.values())),
        ("a formula's TeX is texmath's: an arrow between \\left. and "
         "\\right., a fraction in parentheses between \\left( and \\right), "
         "a space after a command a letter follows, a bar, a prime, limits, "
         "a space of an em, and text in bold",
         lambda: tex("<mi>a</mi><mo>\u2192</mo><mi>b</mi>")
         == "\\left. a\\rightarrow b \\right."
         and tex("<mo>(</mo><mn>2</mn><mo>)</mo><mo>(</mo><mfrac><mn>1</mn>"
                 "<mn>2</mn></mfrac><mo>)</mo>")
         == "(2)\\left( \\frac{1}{2} \\right)"
         and tex("<mn>$40</mn>") == "\\$ 40"
         and tex("<mi>m</mi><mo>\u2220</mo><mi>A</mi>") == "m\\angle A"
         and tex("<mo>\u2212</mo><mo>(</mo><mn>\u22122</mn><mo>)</mo>")
         == "- (-2)"
         and tex("<mover><mi>x</mi><mo>\u00af</mo></mover>") == "\\overline{x}"
         and tex("<msup><mi>f</mi><mo>\u2032</mo></msup>") == "f'"
         and tex("<munderover><mo>\u2211</mo><mrow><mi>i</mi><mo>=</mo>"
                 "<mn>1</mn></mrow><mi>n</mi></munderover><mi>i</mi>")
         == "\\sum\\limits_{i = 1}^{n}i"
         and tex('<mi>x</mi><mspace width="1em"/><mi>y</mi>') == "x\\quad y"
         and tex('<mtext mathvariant="bold">sum</mtext>') == "\\textbf{sum}"),
        ("a length past a float's range, a space's width or a fraction's line, gives the "
         "formula's text, as a formula texmath can't read does, not a traceback",
         lambda: tex('<mi>a</mi><mspace width="%sem"/><mi>b</mi>' % ("1" * 400)) == "ab"
         and tex('<mfrac linethickness="%sem"><mi>a</mi><mi>b</mi></mfrac>' % ("1" * 400))
         == "ab"),
        ("and as texmath reads it: a fraction whose line is 0 with no unit, half an em, "
         "an ordinary fraction, and one of 0pt in fences \\binom or \\genfrac; an arc "
         "over a letter, which has no command, with no group after it, and a frown, which "
         "has one; and a stretchy "
         "sum first in a numerator opening a fence of its own",
         lambda: tex('<mo>(</mo><mfrac linethickness="0"><mi>n</mi><mi>x</mi></mfrac>'
                     '<mo>)</mo>') == "\\left( \\frac{n}{x} \\right)"
         and tex('<mo>(</mo><mfrac linethickness="0pt"><mi>n</mi><mi>x</mi></mfrac>'
                 '<mo>)</mo>') == "\\binom{n}{x}"
         and tex('<mo>[</mo><mfrac linethickness="0em"><mi>n</mi><mi>x</mi></mfrac>'
                 '<mo>]</mo>') == "\\genfrac{[}{]}{0pt}{}{n}{x}"
         and tex("<mover><mi>y</mi><mo>\u23dc</mo></mover>") == "\\overset{\u23dc}{y}"
         and tex("<mover><mi>y</mi><mo>\u2322</mo></mover>") == "\\overset{\\frown}{y}"
         and tex('<mfrac><mrow><mo stretchy="true">\u03a3</mo><mo>[</mo><mi>x</mi>'
                 '<mo>]</mo></mrow><mi>n</mi></mfrac>')
         == "\\frac{\\left. \\Sigma\\lbrack x\\rbrack \\right.}{n}"),
    ] + ([] if converted is None else [
        ("converted, a layout table has no scrolling wrapper and asks for no "
         "description, its number its caption; and convert.py's header "
         "guess reads a header row in each table the unpacker left a data "
         "table for one, and lists the layout tables as the page marks them",
         lambda: re.search(r'(?<!tabindex="0">\n)<table id="steps1"[^>]*'
                           r'role="presentation"', converted)
         and re.search(r'(?<!tabindex="0">\n)<table id="steps2"[^>]*'
                       r'role="presentation">\n<caption><span class="os-label">'
                       r'Table 1.1</span></caption>', converted)
         and missing == ["1-1-ratios#table-4"]
         and guessed == [(" | 12 - 7", "layout"),
                         (" | Polynomial | Terms", "both"),
                         (" | x equals zero | y equals zero", "both"),
                         ("Fruit | Price", "first-row"),
                         ("Monday | -504", "first-column"),
                         ("Read the problem. | Two values.", "layout"),
                         ("The amount we want to co | 21 out of 100", "layout"),
                         ("Write a phrase. | Seven plus twelve.", "layout"),
                         ("x | y | x", "both")]),
        ("and steps keep their class on the page",
         lambda: all(stepped(tables_of(converted), n)
                     for n in ("steps1", "steps2", "steps3", "steps4"))
         and not stepped(tables_of(converted), "data1")),
        ("and a table ruled row by row keeps its class there too, which page.css rules",
         lambda: all(ruled(tables_of(converted), n)
                     for n in ("steps1", "steps2", "steps3", "steps4", "kinds"))
         and not ruled(tables_of(converted), "data1")),
    ])


# Other books' tables that only lay things out -----------------------------

PHYSICS_TABLES = """
<section id="keyterms"><title>Section Key Terms</title>
<table id="terms" summary="The key terms: atom, physics, and theory."
 class="unnumbered unstyled section-key-terms"><label/>
<tgroup cols="3"><tbody>
<row><entry>atom</entry><entry>classical physics</entry><entry>modern physics</entry></row>
<row><entry>physics</entry><entry>quantum mechanics</entry><entry>theory of relativity</entry></row>
</tbody></tgroup></table>
</section>
<section id="s2"><title>Speed</title>
<para id="p3">Speed is distance over time.</para>
</section>
<section id="ke" class="key-equations"><title>Key Equations</title>
<table id="equations" class="unnumbered unstyled" summary="key equations table">
<tgroup cols="2"><tbody>
<row><entry>speed</entry><entry><m:math><m:mi>v</m:mi><m:mo>=</m:mo><m:mfrac>
<m:mi>d</m:mi><m:mi>t</m:mi></m:mfrac></m:math></entry></row>
<row><entry>density</entry><entry><m:math><m:mi>ρ</m:mi><m:mo>=</m:mo><m:mfrac>
<m:mi>m</m:mi><m:mi>V</m:mi></m:mfrac></m:math></entry></row>
</tbody></tgroup></table>
<table id="alone" class="unnumbered unstyled" summary="An equation.">
<tgroup cols="1"><tbody>
<row><entry><m:math><m:mi>F</m:mi><m:mo>=</m:mo><m:mi>m</m:mi><m:mi>a</m:mi>
</m:math></entry></row>
</tbody></tgroup></table>
</section>"""

COREQ_TABLES = """
<section id="cs" class="coreq-skills"><title>Exponents</title>
<example id="ex1"><exercise id="e1"><problem id="pr1"><para id="p4">Solve
<m:math><m:mn>2</m:mn><m:mi>x</m:mi><m:mo>=</m:mo><m:mn>8</m:mn></m:math>.</para>
</problem><solution id="so1">
<table id="worked" class="unnumbered unstyled" summary="Steps to solve."><label/>
<tgroup cols="2"><tbody>
<row><entry>Divide each side by 2.</entry><entry><m:math><m:mi>x</m:mi><m:mo>=</m:mo>
<m:mn>4</m:mn></m:math></entry></row>
<row><entry>Check.</entry><entry><m:math><m:mn>2</m:mn><m:mo>·</m:mo><m:mn>4</m:mn>
<m:mo>=</m:mo><m:mn>8</m:mn></m:math></entry></row>
</tbody></tgroup></table>
</solution></exercise></example>
<table id="hours" class="unnumbered unstyled" summary="Hours of study."><label/>
<tgroup cols="2"><tbody>
<row><entry><emphasis effect="bold">Credit hours</emphasis></entry><entry><emphasis
effect="bold">Study time</emphasis></entry></row>
<row><entry>9</entry><entry>18</entry></row>
<row><entry>12</entry><entry>24</entry></row>
</tbody></tgroup></table>
</section>
<section id="ke2" class="key-equations"><title>Key Equations</title>
<table id="rules" class="unnumbered unstyled" summary="The rules.">
<tgroup cols="2"><tbody>
<row><entry>Product rule</entry><entry><m:math><m:msup><m:mi>a</m:mi><m:mi>m</m:mi>
</m:msup><m:mo>·</m:mo><m:msup><m:mi>a</m:mi><m:mi>n</m:mi></m:msup></m:math></entry></row>
<row><entry>Quotient rule</entry><entry><m:math><m:mfrac><m:msup><m:mi>a</m:mi>
<m:mi>m</m:mi></m:msup><m:msup><m:mi>a</m:mi><m:mi>n</m:mi></m:msup></m:mfrac>
</m:math></entry></row>
</tbody></tgroup></table>
</section>"""

PLAIN_TABLES = """
<section id="s3"><title>Before the War</title>
<table id="byline" class="unnumbered unstyled" summary="Who wrote it.">
<tgroup cols="1"><tbody>
<row><entry>Written by: A. Historian, A College</entry></row>
</tbody></tgroup></table>
<para id="p5">The colonies had grown.</para>
<table id="claims" class="unnumbered unstyled" summary="A worksheet.">
<tgroup cols="2"><tbody>
<row><entry>The claim:</entry><entry>The argument against it:</entry></row>
<row><entry>A.</entry><entry/></row>
<row><entry>B.</entry><entry/></row>
</tbody></tgroup></table>
<table id="sizes" class="unnumbered" summary="Two rows and three columns. The first row is
 labeled, &#8220;size&#8221;, and the second row is labeled, &#8220;price&#8221;. Reading the
 columns as ordered pairs, we have: (small, 2), and (large, 4).">
<tgroup cols="3"><tbody>
<row><entry>size</entry><entry>small</entry><entry>large</entry></row>
<row><entry>price</entry><entry>2</entry><entry>4</entry></row>
</tbody></tgroup></table>
<table id="tolls" class="unnumbered" summary="The tolls each colony charged on goods from
 England.">
<tgroup cols="2"><tbody>
<row><entry>Virginia</entry><entry>2 shillings</entry></row>
<row><entry>Maryland</entry><entry>3 shillings</entry></row>
</tbody></tgroup></table>
<table id="crops" class="unnumbered" summary="Virginia grew tobacco and charged 2 shillings,
 Maryland grew corn and charged 3 shillings, and Georgia grew rice.">
<tgroup cols="3"><tbody>
<row><entry>Virginia</entry><entry>tobacco</entry><entry>2 shillings</entry></row>
<row><entry>Maryland</entry><entry>corn</entry><entry>3 shillings</entry></row>
<row><entry>Georgia</entry><entry>rice</entry><entry>4 shillings</entry></row>
</tbody></tgroup></table>
<table id="time">
<tgroup cols="1"><tbody>
<row><entry>Estimated completion time: 20 minutes</entry></row>
</tbody></tgroup></table>
<table id="tally">
<title>Survey Results</title>
<tgroup cols="3"><tbody>
<row><entry>__________</entry><entry>__________</entry><entry>__________</entry></row>
<row><entry>__________</entry><entry>__________</entry><entry/></row>
</tbody></tgroup></table>
<table id="signed">
<tgroup cols="2"><tbody>
<row><entry>Name: __________</entry><entry>Date: __________</entry></row>
</tbody></tgroup></table>
<table id="maps" class="unnumbered">
<tgroup cols="2"><tbody>
<row><entry><media id="m1" alt="A map of Virginia."><image mime-type="image/png"
 src="../../media/one.png"/></media><para id="p6">Map A</para></entry><entry><media id="m2"
 alt="A map of Maryland."><image mime-type="image/png" src="../../media/one.png"/></media>
<para id="p7">Map B</para></entry></row>
</tbody></tgroup></table>
<table id="ports" class="unnumbered">
<tgroup cols="2"><tbody>
<row><entry><media id="m3" alt="A wharf."><image mime-type="image/png"
 src="../../media/one.png"/></media> Ships took tobacco from the rivers of Virginia.</entry>
<entry><media id="m4" alt="A harbor."><image mime-type="image/png"
 src="../../media/one.png"/></media> Ships took rice from the harbor of Charleston.</entry></row>
</tbody></tgroup></table>
<table id="match1" class="unnumbered unstyled">
<tgroup cols="2"><tbody>
<row><entry>___Virginia</entry><entry>A. rice</entry></row>
<row><entry>___Maryland</entry><entry>B. tobacco</entry></row>
<row><entry>___Georgia</entry><entry>C. corn</entry></row>
</tbody></tgroup></table>
<table id="match2" class="unnumbered unstyled">
<tgroup cols="2"><tbody>
<row><entry>A. Virginia</entry><entry>i. corn</entry></row>
<row><entry>B. Maryland</entry><entry>ii. rice</entry></row>
<row><entry>C. Georgia</entry><entry>iii. tobacco</entry></row>
<row><entry/><entry>iv. indigo</entry></row>
</tbody></tgroup></table>
<table id="listed" class="unnumbered unstyled">
<tgroup cols="2"><tbody>
<row><entry>1. Virginia</entry><entry>4. Delaware</entry></row>
<row><entry>2. Maryland</entry><entry>5. New York</entry></row>
<row><entry>3. Georgia</entry><entry>6. Carolina</entry></row>
</tbody></tgroup></table>
</section>
<section id="ke3" class="key-equations"><title>Key Equations</title>
<table id="growth" class="unnumbered unstyled" summary="This table has two columns and two
 rows. The first row reads &#8220;Growth&#8221; and &#8220;P equals P zero e to the r t&#8221;.">
<tgroup cols="2"><tbody>
<row><entry>Growth</entry><entry><m:math><m:mi>P</m:mi><m:mo>=</m:mo><m:msub><m:mi>P</m:mi>
<m:mn>0</m:mn></m:msub><m:msup><m:mi>e</m:mi><m:mrow><m:mi>r</m:mi><m:mi>t</m:mi></m:mrow>
</m:msup></m:math></entry></row>
<row><entry>Decay</entry><entry><m:math><m:mi>P</m:mi><m:mo>=</m:mo><m:msub><m:mi>P</m:mi>
<m:mn>0</m:mn></m:msub><m:msup><m:mi>e</m:mi><m:mrow><m:mo>&#8722;</m:mo><m:mi>r</m:mi>
<m:mi>t</m:mi></m:mrow></m:msup></m:math></entry></row>
</tbody></tgroup></table>
<table id="halving" class="unnumbered">
<tgroup cols="2"><tbody>
<row><entry>Half-life</entry><entry><m:math><m:mi>t</m:mi><m:mo>=</m:mo><m:mfrac><m:mn>0.69</m:mn>
<m:mi>r</m:mi></m:mfrac></m:math></entry></row>
<row><entry>Doubling time</entry><entry><m:math><m:mi>t</m:mi><m:mo>=</m:mo><m:mfrac>
<m:mn>0.69</m:mn><m:mi>r</m:mi></m:mfrac></m:math></entry></row>
</tbody></tgroup></table>
</section>"""


def build_layout_books(repo):
    """Three books of the styles whose layout tables aren't steps, each of
    an introduction and a section: Physics (hs-physics), College Algebra
    with Corequisite Support (precalculus-coreq), and a book of a style
    that lays nothing out in tables (precalculus)."""
    books = (("tiny-physics", "hs-physics", "Tiny Physics", "cccccccccccc", 61001,
              "Motion", PHYSICS_TABLES),
             ("tiny-coreq", "precalculus-coreq", "Tiny Corequisite", "dddddddddddd", 61003,
              "Exponents", COREQ_TABLES),
             ("tiny-history", "precalculus", "Tiny History", "eeeeeeeeeeee", 61005,
              "The Colonies", PLAIN_TABLES))
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
""" + "".join(f"""<book slug="{slug}" style="{style}"
 href="../collections/{slug}.collection.xml"/>
""" for slug, style, *_ in books) + "</container>")
    for slug, _style, title, uuid, first, chapter, content in books:
        write(os.path.join(repo, "collections", f"{slug}.collection.xml"),
              COLLECTION.format(title=title, slug=slug,
                                uuid=f"11111111-2222-4333-8444-{uuid}",
                                content=f"""
<col:subcollection><md:title>{chapter}</md:title><col:content>
<col:module document="m{first}"/>
<col:module document="m{first + 1}"/>
</col:content></col:subcollection>"""))
        module(repo, f"m{first}", f"Introduction to {chapter}", """
<para id="p1">This chapter opens.</para>""", cls="introduction")
        module(repo, f"m{first + 1}", chapter, content)
    os.makedirs(os.path.join(repo, "media"), exist_ok=True)
    with open(os.path.join(repo, "media", "one.png"), "wb") as fh:
        fh.write(ONE_PIXEL)


# A worked example's steps written as one formula, College Algebra 2e's
# way: an mtable, the math in its columns and each step's reason in a
# column of its own after a wide space, or an instruction in the first.
def steps_formula(verb, table="<m:mtable>"):
    """Two steps, a + a = 2a and = 4, each with its reason, the first
    opening with verb ("Combine like terms in a."), the second's first
    word bold."""
    return (
        "<m:math><m:mrow>" + table
        + '<m:mtr><m:mtd columnalign="right"><m:mrow><m:mi>a</m:mi><m:mo>+</m:mo>'
        "<m:mi>a</m:mi></m:mrow></m:mtd><m:mtd><m:mo>=</m:mo></m:mtd>"
        '<m:mtd columnalign="left"><m:mrow><m:mn>2</m:mn><m:mi>a</m:mi></m:mrow></m:mtd>'
        '<m:mtd columnalign="left"><m:mrow><m:mspace width="12em"/>'
        f"<m:mtext>{verb}&#160;like&#160;terms&#160;in&#160;</m:mtext><m:mi>a</m:mi>"
        "<m:mo>.</m:mo></m:mrow></m:mtd></m:mtr>"
        '<m:mtr><m:mtd/><m:mtd><m:mo>=</m:mo></m:mtd><m:mtd columnalign="left">'
        '<m:mn>4</m:mn></m:mtd><m:mtd columnalign="left"><m:mrow><m:mspace width="3em"/>'
        '<m:mtext mathvariant="bold">Substitute</m:mtext>'
        "<m:mtext>&#160;two&#160;for&#160;each</m:mtext></m:mrow></m:mtd></m:mtr>"
        "</m:mtable></m:mrow></m:math>")


FORMULA_STEPS = (
    '<section id="s1"><title>Simplifying</title>'
    '<example id="ex1"><para id="p1">Simplify each expression.</para>'
    '<list id="l1" list-type="bulleted" class="circled">'
    '<item><span class="token">\u24d0</span><newline/>\n' + steps_formula("Combine")
    + "</item>"
    '<item><span class="token">\u24d1</span><newline/>\n<m:math><m:mtable>'
    '<m:mtr><m:mtd columnalign="left"><m:mtext>Write&#160;the&#160;sum&#160;first:</m:mtext>'
    '</m:mtd><m:mtd columnalign="left"><m:mrow><m:mspace width="5em"/><m:mn>3</m:mn>'
    "<m:mo>+</m:mo><m:mn>4</m:mn></m:mrow></m:mtd></m:mtr>"
    '<m:mtr><m:mtd columnalign="left"><m:mtext>Then&#160;add:</m:mtext></m:mtd>'
    '<m:mtd columnalign="left"><m:mrow><m:mspace width="5em"/><m:mn>7</m:mn></m:mrow>'
    "</m:mtd></m:mtr></m:mtable></m:math></item>"
    '<item><span class="token">\u24d2</span><newline/>\n'
    '<m:math><m:mtable displaystyle="true"><m:mtr><m:mtd><m:mfrac><m:mn>1</m:mn>'
    "<m:mn>2</m:mn></m:mfrac></m:mtd><m:mtd><m:mo>=</m:mo></m:mtd><m:mtd><m:mn>0.5</m:mn>"
    "</m:mtd><m:mtd><m:mtext>Divide&#160;one&#160;by&#160;two</m:mtext></m:mtd></m:mtr>"
    # A reason in lines, a table in the cell, whose fraction is in text
    # style as that table sets its cells.
    "<m:mtr><m:mtd/><m:mtd><m:mo>=</m:mo></m:mtd><m:mtd><m:mn>0.5</m:mn></m:mtd><m:mtd>"
    '<m:mtable><m:mtr><m:mtd><m:mspace width="3em"/><m:mtext>Halve&#160;it,&#160;as&#160;'
    "</m:mtext><m:mfrac><m:mn>1</m:mn><m:mn>2</m:mn></m:mfrac></m:mtd></m:mtr><m:mtr><m:mtd>"
    '<m:mspace width="3em"/><m:mtext>of&#160;one</m:mtext></m:mtd></m:mtr></m:mtable>'
    "</m:mtd></m:mtr></m:mtable></m:math></item>"
    '<item><span class="token">\u24d3</span><newline/>\n<m:math><m:mtable><m:mtr>'
    "<m:mtd><m:mn>2</m:mn><m:mo>\u22c5</m:mo><m:mn>3</m:mn></m:mtd><m:mtd><m:mo>=</m:mo></m:mtd>"
    "<m:mtd><m:mn>3</m:mn><m:mo>\u22c5</m:mo><m:mn>2</m:mn></m:mtd><m:mtd><m:mtable>"
    '<m:mtr><m:mtd><m:mspace width="3em"/><m:mtext>Commutative&#160;and&#160;associative'
    '</m:mtext></m:mtd></m:mtr><m:mtr><m:mtd><m:mspace width="3em"/>'
    "<m:mtext>properties&#160;of&#160;multiplication</m:mtext></m:mtd></m:mtr></m:mtable>"
    "</m:mtd></m:mtr><m:mtr><m:mtd/><m:mtd><m:mo>=</m:mo></m:mtd><m:mtd><m:mn>6</m:mn>"
    "</m:mtd><m:mtd><m:mtext>Multiply&#160;them</m:mtext></m:mtd></m:mtr></m:mtable>"
    "</m:math></item>"
    '<item><span class="token">\u24d4</span><newline/>\n' + steps_formula("Fuse").replace(
        "<m:mn>2</m:mn><m:mi>a</m:mi></m:mrow>",
        '<m:mn>2</m:mn><m:mi>a</m:mi><m:mspace width="2em"/><m:mtext/></m:mrow>', 1).replace(
        "<m:mn>4</m:mn></m:mtd>", "<m:mn>4</m:mn><m:mo>&#160;</m:mo></m:mtd>", 1)
    + "<newline/>\nThe sum is four.</item></list></example>"
    '<equation id="eq1" class="unnumbered">' + steps_formula("Collect") + "</equation>"
    '<equation id="eq2">' + steps_formula("Merge") + "</equation>"
    '<table id="celled" summary="Steps in a cell."><tgroup cols="1"><tbody><row><entry>'
    '<para id="celledpara">' + steps_formula("Join") + "</para></entry></row></tbody>"
    "</tgroup></table>"
    '<para id="noted">A note.<footnote id="fn1">' + steps_formula("Group")
    + "</footnote></para>"
    '<para id="lined">' + steps_formula("Unite", '<m:mtable rowlines="solid">') + "</para>"
    '<para id="spanned">' + steps_formula("Span").replace(
        '<m:mtd columnalign="left"><m:mn>4</m:mn></m:mtd><m:mtd columnalign="left"><m:mrow>'
        '<m:mspace width="3em"/><m:mtext mathvariant="bold">Substitute</m:mtext>'
        "<m:mtext>&#160;two&#160;for&#160;each</m:mtext></m:mrow></m:mtd>",
        '<m:mtd columnalign="left" columnspan="2"><m:mn>4</m:mn></m:mtd>', 1) + "</para>"
    '<para id="rowspanned">' + steps_formula("Gather").replace(
        '<m:mtd columnalign="left"><m:mrow><m:mspace width="12em"/>',
        '<m:mtd columnalign="left" rowspan="2"><m:mrow><m:mspace width="12em"/>', 1).replace(
        '<m:mtd columnalign="left"><m:mrow><m:mspace width="3em"/>'
        '<m:mtext mathvariant="bold">Substitute</m:mtext>'
        "<m:mtext>&#160;two&#160;for&#160;each</m:mtext></m:mrow></m:mtd>", "", 1) + "</para>"
    '<para id="strayrow">' + steps_formula("Stray").replace(
        "</m:mtable>", "<m:mtext>after&#160;the&#160;rows</m:mtext></m:mtable>", 1) + "</para>"
    '<para id="straycell">' + steps_formula("Strand").replace(
        "</m:mtr>", "<m:mtext>beside&#160;the&#160;cells</m:mtext></m:mtr>", 1) + "</para>"
    '<para id="labeled">' + steps_formula("Pool").replace(
        "<m:mtr>", "<m:mlabeledtr><m:mtd><m:mtext>(1)</m:mtext></m:mtd>", 1).replace(
        "<m:mtr>", "<m:mlabeledtr><m:mtd><m:mtext>(2)</m:mtext></m:mtd>", 1).replace(
        "</m:mtr>", "</m:mlabeledtr>") + "</para>"
    '<para id="side">A side: <m:math><m:mtable><m:mtr><m:mtd>'
    "<m:mtext>Total&#160;cost&#160;of&#160;the&#160;order</m:mtext></m:mtd>"
    "<m:mtd><m:mo>=</m:mo></m:mtd><m:mtd><m:mn>12</m:mn><m:mo>+</m:mo><m:mn>3</m:mn>"
    "</m:mtd></m:mtr></m:mtable></m:math></para>"
    '<para id="values">Values: <m:math><m:mtable>'
    "<m:mtr><m:mtd><m:mtext>Integer&#160;values</m:mtext></m:mtd><m:mtd><m:mn>1</m:mn>"
    "</m:mtd><m:mtd><m:mn>2</m:mn></m:mtd><m:mtd><m:mn>3</m:mn></m:mtd></m:mtr>"
    "<m:mtr><m:mtd><m:mtext>Their&#160;squares</m:mtext></m:mtd><m:mtd><m:mn>1</m:mn>"
    "</m:mtd><m:mtd><m:mn>4</m:mn></m:mtd><m:mtd><m:mn>9</m:mn></m:mtd></m:mtr>"
    "</m:mtable></m:math></para>"
    '<para id="short"><m:math><m:mtable><m:mtr><m:mtd><m:mn>2</m:mn><m:mo>+</m:mo>'
    "<m:mn>2</m:mn></m:mtd><m:mtd><m:mtext>Add.</m:mtext></m:mtd></m:mtr><m:mtr><m:mtd>"
    "<m:mn>4</m:mn></m:mtd><m:mtd><m:mtext>Done.</m:mtext></m:mtd></m:mtr></m:mtable>"
    "</m:math></para>"
    '<para id="chemical"><m:math><m:mtable><m:mtr><m:mtd><m:mtext>NaCl(aq) + KBr(aq)</m:mtext>'
    "</m:mtd><m:mtd><m:mo>\u27f6</m:mo><m:msup><m:mtext>Na</m:mtext><m:mo>+</m:mo>"
    "</m:msup></m:mtd></m:mtr><m:mtr><m:mtd><m:mtext>KOH(aq)</m:mtext></m:mtd><m:mtd>"
    "<m:mo>\u27f6</m:mo><m:msup><m:mtext>K</m:mtext><m:mo>+</m:mo></m:msup></m:mtd>"
    "</m:mtr></m:mtable></m:math></para>"
    '<para id="middle"><m:math><m:mtable><m:mtr><m:mtd><m:mn>1</m:mn></m:mtd><m:mtd>'
    "<m:mo>=</m:mo></m:mtd><m:mtd>"
    "<m:mtext>plus&#160;one&#160;more</m:mtext></m:mtd><m:mtd><m:mn>2</m:mn></m:mtd>"
    "<m:mtd><m:mtext>makes&#160;three&#160;in&#160;all</m:mtext></m:mtd></m:mtr>"
    "</m:mtable></m:math></para>"
    '<para id="ledger"><m:math><m:mtable><m:mtr><m:mtd><m:mtext>Office&#160;rental:'
    "</m:mtext></m:mtd><m:mtd><m:mtext>$50,000</m:mtext></m:mtd></m:mtr><m:mtr><m:mtd>"
    "<m:mtext>Law&#160;clerk:</m:mtext></m:mtd><m:mtd><m:mtext>$35,000</m:mtext></m:mtd>"
    "</m:mtr></m:mtable></m:math></para>"
    # Steps whose integral sign alone is in display style, as OpenStax sets
    # most of Calculus Volume 2's, in a formula and in a reason; a relation
    # in display style, and a fraction in a script under it; an accent and
    # words over an arrow in display style, which it draws the same; a
    # limit's limits under it, and a large operator by its largeop; and a
    # fraction in a table in a cell that sets its cells in display style.
    '<para id="integral"><m:math><m:mtable><m:mtr><m:mtd columnalign="right"><m:mrow>'
    '<m:mstyle displaystyle="true"><m:mo>∫</m:mo></m:mstyle><m:mfrac><m:mn>1</m:mn>'
    "<m:mi>x</m:mi></m:mfrac><m:mi>d</m:mi><m:mi>x</m:mi></m:mrow></m:mtd><m:mtd><m:mo>=</m:mo>"
    '</m:mtd><m:mtd columnalign="left"><m:mrow><m:mi>ln</m:mi><m:mi>x</m:mi></m:mrow></m:mtd>'
    '<m:mtd columnalign="left"><m:mrow><m:mspace width="2em"/>'
    '<m:mtext>Integrate&#160;as&#160;</m:mtext><m:mstyle displaystyle="true"><m:mo>∫'
    "</m:mo></m:mstyle><m:mi>u</m:mi><m:mtext>&#160;is&#160;integrated</m:mtext></m:mrow>"
    '</m:mtd></m:mtr><m:mtr><m:mtd/><m:mtd><m:mstyle displaystyle="true"><m:mo>=</m:mo>'
    '</m:mstyle></m:mtd><m:mtd columnalign="left"><m:mstyle displaystyle="true"><m:msup>'
    "<m:mi>e</m:mi><m:mfrac><m:mi>x</m:mi><m:mn>2</m:mn></m:mfrac></m:msup></m:mstyle></m:mtd>"
    '<m:mtd columnalign="left"><m:mtext>Write&#160;it&#160;as&#160;a&#160;power</m:mtext>'
    "</m:mtd></m:mtr><m:mtr><m:mtd/><m:mtd><m:mo>=</m:mo></m:mtd><m:mtd columnalign=\"left\">"
    '<m:mstyle displaystyle="true"><m:mover accent="true"><m:mi>x</m:mi><m:mo>¯</m:mo>'
    "</m:mover><m:mover><m:mo>→</m:mo><m:mtext>maps</m:mtext></m:mover><m:mi>y</m:mi>"
    '</m:mstyle></m:mtd><m:mtd columnalign="left"><m:mtext>Name&#160;the&#160;mean</m:mtext>'
    '</m:mtd></m:mtr><m:mtr><m:mtd/><m:mtd><m:mo>=</m:mo></m:mtd><m:mtd columnalign="left">'
    '<m:mstyle displaystyle="true"><m:munder><m:mo>lim</m:mo><m:mrow><m:mi>x</m:mi>'
    "<m:mo>→</m:mo><m:mn>0</m:mn></m:mrow></m:munder></m:mstyle><m:mi>x</m:mi></m:mtd>"
    '<m:mtd columnalign="left"><m:mrow><m:mspace width="2em"/>'
    '<m:mtext>Join&#160;them&#160;as&#160;</m:mtext><m:mstyle displaystyle="true">'
    '<m:mo largeop="true">⊕</m:mo></m:mstyle><m:mi>v</m:mi></m:mrow></m:mtd></m:mtr>'
    '<m:mtr><m:mtd/><m:mtd><m:mo>=</m:mo></m:mtd><m:mtd columnalign="left"><m:mrow>'
    '<m:mi>A</m:mi><m:mo>=</m:mo><m:mtable displaystyle="true"><m:mtr><m:mtd><m:mfrac>'
    "<m:mn>1</m:mn><m:mn>4</m:mn></m:mfrac></m:mtd></m:mtr></m:mtable></m:mrow></m:mtd>"
    '<m:mtd columnalign="left"><m:mtext>Write&#160;it&#160;as&#160;a&#160;table</m:mtext>'
    "</m:mtd></m:mtr></m:mtable></m:math></para></section>")


def build_formula_steps(repo):
    """A book baked as College Algebra 2e is, which numbers an equation
    not marked unnumbered."""
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-algebra" style="precalculus"
 href="../collections/tiny-algebra.collection.xml"/>
</container>""")
    write(os.path.join(repo, "collections", "tiny-algebra.collection.xml"),
          COLLECTION.format(title="Tiny Algebra", slug="tiny-algebra",
                            uuid="11111111-2222-4333-8444-cccccccccccc", content="""
<col:subcollection><md:title>Expressions</md:title><col:content>
<col:module document="m60011"/>
<col:module document="m60012"/>
</col:content></col:subcollection>"""))
    module(repo, "m60011", "Introduction to Expressions", """
<para id="p1">Expressions name numbers.</para>""", cls="introduction")
    module(repo, "m60012", "Simplifying", FORMULA_STEPS)


def case_formula_steps(work):
    repo = os.path.join(work, "osbooks-formulas")
    build_formula_steps(repo)
    out = os.path.join(work, "algebra")
    result = unpack(repo, out, "--book", "tiny-algebra")
    page = read(out, "1-1-simplifying.html") if result.returncode == 0 else ""

    def table_of(words):
        """The step table whose text holds words, or ""."""
        for found in re.finditer(r'<table role="presentation" class="formula-steps">'
                                 r".*?</table>", page, re.S):
            if words in found.group(0):
                return found.group(0)
        return ""

    def cells(table):
        """Each row's cells: (style, what it holds)."""
        return [re.findall(r'<td style="([^"]*)">(.*?)</td>', row, re.S)
                for row in re.findall(r"<tr>(.*?)</tr>", table, re.S)]

    def kept(verb):
        """Whether the steps opening with verb are still one formula."""
        return f"<mtext>{verb}\u00a0like" in page and not table_of(verb + " like")

    def marked(held):
        """Whether what a cell holds has a formula in a span that sets it
        in display style."""
        return '<span class="displaystyle"><math' in held
    first = cells(table_of("Combine like terms"))

    # Converted, where Pandoc 3.9 or later is installed.
    converted = None
    version = pandoc_version()
    if version is not None and version >= (3, 9) and result.returncode == 0:
        write(place(out, "conversion.yaml"), read(out, "conversion.yaml")
              + "targets:\n  html:\n    format: html\n")
        run = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quick",
                              "--quiet"], cwd=out, capture_output=True, text=True,
                             stdin=subprocess.DEVNULL)
        page_out = place(out, "html", "1-1-simplifying.html")
        converted = read(page_out) if run.returncode == 0 and os.path.exists(
            page_out) else ""
    checks = [
        ("a worked example's steps written as one formula, each step's reason in a "
         "column of words, are a layout table, cell for cell, its columns aligned as "
         "the formula aligned them",
         lambda: [[style for style, _ in row] for row in first]
         == [["text-align: right", "text-align: center", "text-align: left",
              "text-align: left"]] * 2
         and all("<math" in held for row in first for _, held in row[:3] if held)
         and first[1][0][1] == ""),
        ("its reasons are text, their spaces ones a line can break at, a formula in "
         "one still a formula, the period after it text, and a bold word strong; the "
         "space that set them apart is the table's, an empty text and an operator of "
         "a no-break space among it",
         lambda: re.fullmatch(r'Combine like terms in <math xmlns="[^"]+"><mi>a</mi>'
                              r"</math>\.", first[0][3][1])
         and first[1][3][1] == "<strong>Substitute</strong> two for each"
         and (lambda table: "<mn>4</mn>" in table and not any(
             space in table for space in ("<mspace", "<mtext/>", "<mtext></mtext>",
                                          "<mo>\u00a0</mo>", "<mo>&#160;</mo>")))(
             table_of("Fuse like terms"))),
        ("instructions in its first column likewise, the space before the math the "
         "table's, and the cells of a table set in display style still so",
         lambda: (lambda rows: rows[0][0] == ("text-align: left", "Write the sum first:")
                  and "<mspace" not in table_of("Write the sum first:")
                  and "<mn>3</mn>" in rows[0][1][1])(cells(table_of("Write the sum first:")))
         and table_of("Divide one by two").count('<mstyle displaystyle="true">') == 5
         and cells(table_of("Divide one by two"))[0][3][0] == "text-align: left"),
        ("a step's formula set in display style, as the table set its cells or the source "
         "set its integral sign alone, is in a span that sets it all so, as a formula in a "
         "reason set so is, where display style changes it, a limit's limits, a large "
         "operator by its largeop, and a fraction in a table in it that sets its cells so "
         "too; a relation in display style, a fraction in a script under it, a number, an "
         "accent, words over an arrow, and a fraction in a reason's lines, a table that sets "
         "its cells in text style, aren't",
         lambda: [[marked(held) for _, held in row]
                  for row in cells(table_of("Divide one by two"))]
         == [[True, False, False, False], [False, False, False, False]]
         and [[marked(held) for _, held in row] for row in cells(table_of("Integrate as"))]
         == [[True, False, False, True], [False, False, False, False],
             [False, False, False, False], [False, False, True, True],
             [False, False, True, False]]
         and page.count('class="displaystyle"') == 6),
        ("a reason broken over lines, a table of one column of them, is its lines' "
         "words, a space between them",
         lambda: cells(table_of("Commutative and associative"))[0][3][1]
         == "Commutative and associative properties of multiplication"),
        ("the line breaks between a part's letter and its steps, and after them, are "
         "gone",
         lambda: all(re.search(letter + r'</span>\s*<table role="presentation" '
                               r'class="formula-steps">', page)
                     for letter in ("\u24d0", "\u24d1", "\u24d2", "\u24d3", "\u24d4"))
         and "<br" not in page.split("Simplify each expression.")[1].split("</ul>")[0]
         and "The sum is four." in page),
        ("in an unnumbered equation too, but not in a numbered one, nor in a table's "
         "cell or a footnote, where a PDF's longtable can't be",
         lambda: table_of("Collect like terms") and kept("Merge") and kept("Join")
         and kept("Group")),
        ("not a formula with lines between its rows, a labeled row, a cell across "
         "columns or rows, or anything but rows of cells, an equation's side written in "
         "words, a table of values, reasons of one word, a chemical formula's symbols, "
         "words in a middle column, or words beside no math",
         lambda: kept("Unite") and kept("Pool") and kept("Span") and kept("Gather")
         and kept("Stray")
         and kept("Strand")
         and all(f'id="{name}"' in page and "<mtable" in page.split(f'id="{name}"')[1]
                 .split("</p>")[0] for name in ("side", "values", "short", "chemical",
                                                "middle", "ledger"))
         and page.count('class="formula-steps"') == 7),
        ("the run says how many it set as tables",
         lambda: "7 formula(s) of a worked example's steps or of lines labeled in words"
         in result.stdout),
    ]
    if converted is not None:
        checks.append(
            ("converted, the steps are a layout table, asked no caption, its reasons "
             "text and its math formulas",
             lambda: (lambda table: 'role="presentation"' in table and "<caption" not in table
                      and "Combine like terms in" in table and table.count("<math") >= 6)(
                 next((m.group(0) for m in re.finditer(r"<table.*?</table>", converted, re.S)
                       if "Combine like terms" in m.group(0)), ""))))
        checks.append(
            ("and a formula set in display style is so on its page, its MathML in an mstyle "
             "that says so, its TeX opening with \\displaystyle; the others aren't",
             lambda: converted.count('<semantics><mstyle displaystyle="true">') == 6
             and converted.count('<annotation encoding="application/x-tex">\\displaystyle ')
             == 6 and 'class="displaystyle"' not in converted))
    return checks


def case_layout_kinds(work):
    repo = os.path.join(work, "osbooks-layout")
    build_layout_books(repo)
    found, said, reports, drafted, summaries = {}, {}, {}, {}, {}
    summaries_marked = []
    for slug in ("tiny-physics", "tiny-coreq", "tiny-history"):
        out = os.path.join(work, slug)
        result = unpack(repo, out, "--book", slug)
        said[slug] = result.stdout + result.stderr
        captions = place(out, "table-captions.csv")
        drafted[slug] = read(captions) if os.path.exists(captions) else ""
        listed = place(out, "cnx-table-summaries.csv")
        summaries[slug] = []
        if os.path.exists(listed):
            with open(listed, encoding="utf-8-sig", newline="") as fh:
                summaries[slug] = list(csv.DictReader(fh))
            with open(listed, "rb") as fh:
                summaries_marked.append(fh.read(3) == b"\xef\xbb\xbf")
        found[slug] = {}
        for name in sorted(os.listdir(place(out))) if result.returncode == 0 else []:
            if name.endswith(".html"):
                found[slug].update(tables_of(read(out, name)))
        reports[slug] = report_of(out) if result.returncode == 0 else []

    def presentation(slug, name):
        return 'role="presentation"' in found[slug].get(name, "")

    def known(slug, *names):
        return all(name in found[slug] for name in names)
    return [
        ("a grid of a section's key terms in Physics is a layout table, and so is "
         "its Key Equations table, a formula's name beside the formula",
         lambda: known("tiny-physics", "terms", "equations")
         and presentation("tiny-physics", "terms")
         and presentation("tiny-physics", "equations")),
        ("a table of one cell is a layout table in a book of any style, of any "
         "class: a formula alone in Key Equations, and a byline and an estimate "
         "of the time a section takes where the book's tables of more cells are "
         "data tables",
         lambda: known("tiny-physics", "alone")
         and known("tiny-history", "byline", "time", "claims")
         and presentation("tiny-physics", "alone")
         and presentation("tiny-history", "byline")
         and presentation("tiny-history", "time")
         and not presentation("tiny-history", "claims")),
        ("so is a Key Equations table in a book of any style, of any class",
         lambda: known("tiny-history", "growth", "halving")
         and presentation("tiny-history", "growth")
         and presentation("tiny-history", "halving")),
        ("so is a form of lines to fill in and nothing else, in a book of any "
         "style, of any class, with a title of its own or none; one with labels "
         "beside its lines isn't",
         lambda: known("tiny-history", "tally", "signed")
         and presentation("tiny-history", "tally")
         and not presentation("tiny-history", "signed")),
        ("so are pictures in rows, each with a label at most; pictures each with "
         "a sentence aren't",
         lambda: known("tiny-history", "maps", "ports")
         and presentation("tiny-history", "maps")
         and not presentation("tiny-history", "ports")),
        ("so is a matching exercise, two lists side by side, each item opening "
         "with a mark of its list's series, a blank or a letter beside a letter "
         "or a roman numeral; a list numbered alike in two columns isn't",
         lambda: known("tiny-history", "match1", "match2", "listed")
         and presentation("tiny-history", "match1")
         and presentation("tiny-history", "match2")
         and not presentation("tiny-history", "listed")),
        ("College Algebra with Corequisite Support's worked steps are a layout "
         "table, and its Key Equations, and its table the header guess reads a "
         "header row in a data table, reported",
         lambda: known("tiny-coreq", "worked", "hours", "rules")
         and presentation("tiny-coreq", "worked")
         and not presentation("tiny-coreq", "hours")
         and presentation("tiny-coreq", "rules")
         and [r["Detail"].split(" ")[0] for r in reports["tiny-coreq"]
              if r["Check"] == "table-kept-as-data"] == ["hours"]),
        ("and its worked steps are of the class steps, which every format draws without a "
         "table of data's rules; its Key Equations, Physics' grid of key terms and its Key "
         "Equations, and a byline aren't",
         lambda: stepped(found["tiny-coreq"], "worked")
         and known("tiny-physics", "terms", "equations", "alone")
         and known("tiny-history", "byline")
         and not any(stepped(found[slug], name) for slug, name in (
             ("tiny-coreq", "rules"), ("tiny-coreq", "hours"), ("tiny-physics", "terms"),
             ("tiny-physics", "equations"), ("tiny-physics", "alone"),
             ("tiny-history", "byline")))),
        ("a table classed unstyled in a book of the corn design is ruled row by row (class "
         "row-rules), a layout table's or a table of data's: in College Algebra with "
         "Corequisite Support, its worked steps, a table of data, and its Key Equations; in "
         "a precalculus book, a byline, a worksheet, matching exercises, a list, and a Key "
         "Equations table, not one of another class there, or a table of no class; and in "
         "Physics, of another design, nothing is",
         lambda: all(ruled(found["tiny-coreq"], n) for n in ("worked", "hours", "rules"))
         and all(ruled(found["tiny-history"], n)
                 for n in ("byline", "claims", "match1", "match2", "listed", "growth"))
         and not any(ruled(found["tiny-history"], n)
                     for n in ("sizes", "tolls", "crops", "time", "tally", "signed", "maps",
                               "ports", "halving"))
         and known("tiny-physics", "terms", "equations", "alone")
         and not any(ruled(found["tiny-physics"], n) for n in found["tiny-physics"])),
        ("and the run counts them",
         lambda: "3 table(s) that only lay things out" in said["tiny-physics"]
         and "2 table(s) that only lay things out" in said["tiny-coreq"]
         and "8 table(s) that only lay things out" in said["tiny-history"]),
        ("a layout table's summary isn't drafted as a description, a Key Equations "
         "table's among them, which stays in cnx-table-summaries.csv",
         lambda: "The rules." not in drafted["tiny-coreq"]
         and "Growth" not in drafted["tiny-history"]
         and "key equations table" not in drafted["tiny-physics"]
         and any(r["Summary"] == "The rules." for r in summaries["tiny-coreq"])
         and "1 table summary(ies) say nothing" in said["tiny-physics"]),
        ("cnx-table-summaries.csv starts with a byte-order mark, for Excel",
         lambda: summaries_marked and all(summaries_marked)),
        # A summary that reads its table out, drafted as a caption, is read
        # before the table it repeats; it's drafted still, so a person can
        # rewrite it where it stands, and named, so they can find it.
        ("a summary that reads its table out is drafted as any other is, and "
         "named in the report and in cnx-table-summaries.csv, where one that says "
         "what its table shows isn't; one that repeats its table's cells in words "
         "of its own reads it out",
         lambda: "Reading the columns as ordered pairs" in drafted["tiny-history"]
         and "The tolls each colony" in drafted["tiny-history"]
         and "Virginia grew tobacco" in drafted["tiny-history"]
         and [r["Detail"].split(":")[0] for r in reports["tiny-history"]
              if r["Check"] == "table-summary-reads-out"]
         == ["1-1-the-colonies#table-3", "1-1-the-colonies#table-5"]
         and {r["Summary"].split(".")[0]: r["Reads out"] for r in summaries["tiny-history"]}
         == {"Who wrote it": "", "A worksheet": "", "Two rows and three columns": "yes",
             "The tolls each colony charged on goods from England": "",
             "Virginia grew tobacco and charged 2 shillings, Maryland grew corn and "
             "charged 3 shillings, and Georgia grew rice": "yes",
             "This table has two columns and two rows": "yes"}
         and "2 of them read the table out" in said["tiny-history"]),
    ]


# An inquiry organizer: a key to the emoji, and the chapter's plan --------

ORGANIZER_KEY = """<tgroup cols="3"><tbody>
<row><entry>\U0001F4CE </entry><entry>Inquiry Organizer</entry><entry>Summary of chapter
objectives and resources</entry></row>
<row><entry>\U0001F50E </entry><entry>Narratives</entry><entry>Shorter essays on a dramatic
story or individual</entry></row>
<row><entry>✒️ </entry><entry>Primary Sources</entry><entry>Firsthand accounts
from the time period</entry></row>
</tbody></tgroup></table>"""

ORGANIZER_PAGE = """
<para id="p2">What this chapter asks.</para>
<table id="key" class="unnumbered" summary="No Summary">
""" + ORGANIZER_KEY + """
<table id="plan" class="unnumbered" summary="No Summary">
<tgroup cols="2"><colspec colnum="1" colname="c1"/><colspec colnum="2" colname="c2"/>
<tbody>
<row><entry namest="c1" nameend="c2"><emphasis effect="bold">Chapter 1
(1763&#8211;1789)</emphasis></entry></row>
<row><entry namest="c1" nameend="c2"><emphasis effect="bold">Compelling Question: Why
did the colonies declare their independence?</emphasis></entry></row>
<row><entry><emphasis effect="bold">Supporting Question 1:</emphasis> What did the
colonists object to?</entry><entry><emphasis effect="bold">Resources:</emphasis> The
Stamp Act, a narrative</entry></row>
<row><entry><emphasis effect="bold">Supporting Question 2:</emphasis> Who led
them?</entry><entry><emphasis effect="bold">Resources:</emphasis> Samuel Adams, a
primary source</entry></row>
</tbody></tgroup></table>"""

NARRATIVE_PAGE = """
<para id="p3">The colonists objected to the tax.</para>
<table id="marks" class="unnumbered" summary="No Summary">
""" + ORGANIZER_KEY


def build_organizers(repo):
    """Two books with a page titled as *Life, Liberty, and the Pursuit of
    Happiness* titles its inquiry organizers, each with a key to the emoji
    and the chapter's plan, and a narrative page holding the same key: one
    of that book's style (ap-history), and one of a style that sets its
    tables as that one does, in the containers baking makes (precalculus;
    *U.S. History*'s doesn't)."""
    books = (("tiny-liberty", "ap-history", "Tiny Liberty", "ffffffffffff", 61007),
             ("tiny-other", "precalculus", "Tiny Other", "abababababab", 61011))
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
""" + "".join(f"""<book slug="{slug}" style="{style}"
 href="../collections/{slug}.collection.xml"/>
""" for slug, style, *_ in books) + "</container>")
    for slug, _style, title, uuid, first in books:
        write(os.path.join(repo, "collections", f"{slug}.collection.xml"),
              COLLECTION.format(title=title, slug=slug,
                                uuid=f"11111111-2222-4333-8444-{uuid}",
                                content=f"""
<col:subcollection><md:title>1763&#8211;1789</md:title><col:content>
<col:module document="m{first}"/>
<col:module document="m{first + 1}"/>
<col:module document="m{first + 2}"/>
</col:content></col:subcollection>"""))
        module(repo, f"m{first}", "Introduction", """
<para id="p1">This chapter opens.</para>""", cls="introduction")
        module(repo, f"m{first + 1}", "\U0001F4CE Inquiry Organizer", ORGANIZER_PAGE)
        module(repo, f"m{first + 2}", "\U0001F50E The Stamp Act", NARRATIVE_PAGE)


def case_organizers(work):
    from lxml import etree
    from cnx import steptables
    repo = os.path.join(work, "osbooks-organizers")
    build_organizers(repo)
    pages, said = {}, {}
    for slug in ("tiny-liberty", "tiny-other"):
        out = os.path.join(work, slug)
        result = unpack(repo, out, "--book", slug)
        said[slug] = result.stdout + result.stderr
        pages[slug] = [read(out, name) for name in sorted(os.listdir(place(out)))
                       if name.endswith(".html")] if result.returncode == 0 else []

    def table(slug, name):
        for page in pages[slug]:
            found = re.search(r'<table\b[^>]*\bid="%s".*?</table>' % name, page, re.S)
            if found:
                return found.group(0)
        return ""

    def key(rows):
        return steptables.symbol_key(etree.fromstring(
            "<table><tbody>%s</tbody></table>" % rows))

    def untouched(slug, name):
        markup = table(slug, name)
        return bool(markup) and "<th" not in markup and "role=" not in markup
    return [
        ("on an inquiry organizer, the key to the emoji the book's page titles "
         "carry is a data table whose rows its emoji head, and the chapter's "
         "plan, its questions and their resources, is a layout table",
         lambda: table("tiny-liberty", "key").count('<th scope="row">') == 3
         and table("tiny-liberty", "key").count("<td") == 6
         and "role=" not in table("tiny-liberty", "key")
         and 'role="presentation"' in table("tiny-liberty", "plan")
         and "1 table(s) that only lay things out" in said["tiny-liberty"]),
        ("the same key on another page of the book is left as it is",
         lambda: untouched("tiny-liberty", "marks")),
        ("a key opens every row with a symbol alone, words beside it: a "
         "first column of words, or a symbol with nothing beside it, is none",
         lambda: key("<tr><td>\U0001F4CE </td><td>Inquiry Organizer</td></tr>"
                     "<tr><td>\u270f\ufe0f</td><td>Unit Essay Activity</td></tr>")
         and not key("<tr><td>Narratives</td><td>Shorter essays</td></tr>"
                     "<tr><td>Lessons</td><td>Handouts</td></tr>")
         and not key("<tr><td>\U0001F4CE</td><td></td></tr>"
                     "<tr><td>\U0001F50E</td><td> </td></tr>")),
        ("and so are an organizer's tables in a book of another style",
         lambda: untouched("tiny-other", "key") and untouched("tiny-other", "plan")),
    ]


# A table baking leaves where it stands ----------------------------------

UNWRAPPED_PAGE = """
<para id="p2">The colonies had grown.</para>
<table id="byline" class="unnumbered" summary="Who wrote it.">
<tgroup cols="1"><tbody>
<row><entry>Written by: A. Historian, A College</entry></row>
</tbody></tgroup></table>
<table id="people" class="unnumbered" summary="The colonies' people in 1750."
 aria-label="A table of two columns, the colony and its people.">
<tgroup cols="2"><thead><row><entry>Colony</entry><entry>People</entry></row></thead>
<tbody><row><entry>Virginia</entry><entry>231,000</entry></row>
<row><entry>Maryland</entry><entry>141,000</entry></row></tbody></tgroup></table>"""


def build_unwrapped(repo):
    """A book of *U.S. History*'s style (history), whose recipe leaves an
    unnumbered table where it stands, outside the container it bakes a
    numbered one in."""
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-usa" style="history"
 href="../collections/tiny-usa.collection.xml"/>
</container>""")
    write(os.path.join(repo, "collections", "tiny-usa.collection.xml"),
          COLLECTION.format(title="Tiny USA", slug="tiny-usa",
                            uuid="11111111-2222-4333-8444-acacacacacac",
                            content="""
<col:subcollection><md:title>The Colonies</md:title><col:content>
<col:module document="m61015"/>
<col:module document="m61016"/>
</col:content></col:subcollection>"""))
    module(repo, "m61015", "Introduction", """
<para id="p1">This chapter opens.</para>""", cls="introduction")
    module(repo, "m61016", "The Colonies", UNWRAPPED_PAGE)


def case_stopped(work):
    """An unpacker killed while it writes a part (the unpack suite's
    case_stopped has the other four): the book unpacked whole by the next
    run, the sidecar it was drafting drafted whole too, and one a person
    wrote kept."""
    import stoppedat
    top = os.path.join(work, "project")
    build_trade(os.path.join(top, "upstream", "repo"))
    write(os.path.join(top, "project.yaml"), """project:
  identifier: org.example.trade
  title: Tiny Trade
  parts:
    book:
      kind: book
      from:
        file: upstream/repo
        unpacker: cnx
        options: [--book=tiny-trade]
""")
    stops = stoppedat.Stops(work, top, "unpack-cnx.py", "upstream/repo", "--book=tiny-trade",
                            "--offline")
    sidecar = os.path.join(top, "sidecars", "book", "table-captions.csv")

    def run():
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quick", "--quiet"], cwd=top, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
    whole = stops.at(10 ** 6)[1]
    code, few = stops.partway(3, cut=True)
    after_few = run(), stops.part()
    # Killed as it drafts the sidecar: the first stop that leaves one, cut.
    for number in range(1, 200):
        code, drafted = stops.at(number, cut=True)
        if any(drafted["sidecars"].values()) or code != 9:
            break
    drafting = drafted["sidecars"].get("table-captions.csv", b"")
    after_draft = run(), stops.part()
    # The same stop, the person's own sidecar in place of the draft.
    stops.at(number)
    write(sidecar, "Table,Caption,Summary\nmine,My caption,My words\n")
    after_own = run(), stops.part()
    full = whole["sidecars"].get("table-captions.csv", b"")
    return [
        ("a CNX book an unpacker was killed writing is unpacked whole by the next run",
         lambda: len(few["src"]) > 3 and ".unpacking" in few["src"] and few != whole
         and after_few[1] == whole
         and "src/book/ holds part of a book: an unpacker was stopped" in after_few[0].stderr
         or print(after_few[0].stderr[-800:])),
        ("a sidecar it was drafting is drafted whole, where half of one was kept as the "
         "person's",
         lambda: code == 9 and full.startswith(drafting) and 0 < len(drafting) < len(full)
         and after_draft[1] == whole or print(repr((code, len(drafting), len(full))))),
        ("and one that isn't the draft's beginning is kept",
         lambda: after_own[1]["src"] == whole["src"]
         and b"My caption" in after_own[1]["sidecars"]["table-captions.csv"]
         or print(after_own[0].stderr[-800:])),
    ]


def case_unwrapped(work):
    repo = os.path.join(work, "osbooks-unwrapped")
    build_unwrapped(repo)
    out = os.path.join(work, "tiny-usa")
    result = unpack(repo, out, "--book", "tiny-usa")
    page = read(out, "1-1-the-colonies.html") if result.returncode == 0 else ""
    report = report_of(out) if result.returncode == 0 else []
    captions = place(out, "table-captions.csv")
    drafted = read(captions) if os.path.exists(captions) else ""

    def table(name):
        found = re.search(r'<table\b[^>]*\bid="%s"[^>]*>' % name, page)
        return found.group(0) if found else ""
    return [
        ("a table baking leaves outside its container, as U.S. History's style "
         "leaves an unnumbered one, is decided as any other: one of one cell is "
         "a layout table, and the run counts it",
         lambda: 'role="presentation"' in table("byline")
         and "class=\"os-table\"" not in page
         and "1 table(s) that only lay things out" in result.stdout),
        ("and its summary is drafted as its description, and OpenStax's label "
         "for it left out and reported",
         lambda: table("people") and 'role="presentation"' not in table("people")
         and "The colonies' people in 1750." in drafted
         and "aria-label" not in page
         and [r["Detail"] for r in report if r["Check"] == "table-label-left-out"]
         == ["people: A table of two columns, the colony and its people."]),
    ]


# Which summaries read their tables out ------------------------------------

def case_read_out(work):
    from cnx.project import reads_out
    colonies = [["Virginia", "tobacco"], ["Maryland", "corn"], ["Georgia", "rice"],
                ["Carolina", "indigo"], ["New York", "furs"], ["Delaware", "wheat"]]
    digits = [["1", "2"], ["3", "4"], ["5", "6"]]
    # Each of six cells the summary has only as the comparison has it: in
    # capitals and without its period, a hyphen for its dash, a straight
    # apostrophe for its curly one, "fi" for its ligature, a hyphen for its
    # minus sign, one space for its two; six more it hasn't.
    unlike = [["Virginia.", "1\u20132 shillings"], ["Newton\u2019s law", "\ufb01ne print"],
              ["\u22123", "two  words"], ["alpha", "beta"], ["gamma", "delta"],
              ["epsilon", "zeta"]]
    return [
        ("a summary that reads a numbered row's or column's cells reads its table "
         "out, where one that names a column, or rows, by number doesn't",
         lambda: reads_out("The first row is a header row. Row 2 has “Big Bang” and 10 "
                           "to the 68.")
         and reads_out("Column 1 has the values: 0 to 0.1, 0.1 to 1, and 2.")
         and reads_out("Rows two through five contain “theta subscript f equals theta”.")
         and reads_out("Row one is for grades 49.5-59.5 and the frequency is 2.")
         and not reads_out("Column 1 lists types of measurements. Column two contains "
                           "their units.")
         and not reads_out("Rows 4 and 5 show the options for Firm A.")),
        ("so does one that lists a header's numbers",
         lambda: reads_out("To the right of the header, “Rate,” are the numbers: 0.10, "
                           "0.20, and 0.30.")),
        ("and one that gives a function's values, whole numbers or not",
         lambda: reads_out("The values of f(x) are: f(1)=3, f(2)=2, and f(5)=5.")
         and reads_out("When x=3, g(3)=2, f(g(3))=8, f(3)=3, and g(f(3))=2.")
         and reads_out("Its values: f(1)=1.5, f(2)=2.5, and f(3)=3.5.")),
        ("and one that repeats six of its table's cells, from two columns, in words "
         "of its own",
         lambda: reads_out("Virginia grew tobacco, Maryland corn, and Georgia rice.",
                           colonies)),
        ("or five, where they're half of its cells, but not five of twelve",
         lambda: reads_out("Virginia grew tobacco, Maryland corn, and Georgia much else.",
                           colonies[:5])
         and not reads_out("Virginia grew tobacco, Maryland corn, and Georgia much else.",
                           colonies)),
        ("but not one that names one column's cells, its rows' names",
         lambda: not reads_out("The crops of Virginia, Maryland, Georgia, Carolina, New "
                               "York, and Delaware.", colonies)),
        ("a cell of a letter alone isn't counted, one of a digit is",
         lambda: not reads_out("Graphs a, b, c, d, e, and f, each a scatter plot.",
                               [["A", "B"], ["C", "D"], ["E", "F"]])
         and reads_out("x is 1, 3, and 5, and y is 2, 4, and 6.", digits)),
        ("a number inside another isn't a cell's: 1 in 0.1, 11, or 1.5",
         lambda: not reads_out("Near 0.1, 0.2, 0.3, 0.4, 0.5, and 0.6; 11, 22, 33, 44, 55, "
                               "and 66; 1.5, 2.5, 3.5, 4.5, 5.5, and 6.5.", digits)),
        ("a cell is found whatever its case, its dashes, its quotation marks, its "
         "ligatures, its spacing, or a period after it",
         lambda: reads_out("VIRGINIA charged 1-2 shillings under Newton's law, in the "
                           "fine print, at -3, in two words.", unlike)),
    ]


# The collation glossaries and indexes are sorted by -----------------------

def case_collation(work):
    from cnx.bake.directions import _group_of, collation_key
    words = ["zebra", "#hashtag", "\napple", "Apple", "apple", "a-b",
             "a_b", "a b", "a,b", "(a)", "2nd", "éclair", "eclair",
             "Ecole", "“quoted”", "a/b", "a&b"]
    ordered = sorted(words, key=collation_key)
    spanish = ["oso", "Ñandú", "ñandú", "nube", "año", "anzuelo"]
    return [
        ("space and punctuation sort before digits, digits before letters, "
         "in CLDR's order",
         lambda: ordered.index("\napple") == 0
         and ordered.index("“quoted”") < ordered.index("(a)")
         < ordered.index("#hashtag") < ordered.index("2nd")
         < ordered.index("a b")),
        ("within a word: _ - , then / & then letters",
         lambda: ordered.index("a b") < ordered.index("a_b")
         < ordered.index("a-b") < ordered.index("a,b") < ordered.index("a/b")
         < ordered.index("a&b") < ordered.index("apple")),
        ("case and accents count only when nothing else differs, "
         "lowercase first",
         lambda: ordered.index("apple") < ordered.index("Apple")
         and ordered.index("eclair") < ordered.index("éclair")
         < ordered.index("Ecole") < ordered.index("zebra")),
        ("an index entry's group is its first letter as Ruby's I18n spells "
         "it in ASCII: an accent off, Æ as Ae, and Greek or a digit under "
         "Symbols, as Biology 2e's α-helix is",
         lambda: [_group_of(w) for w in ("α-helix", "éclair", "Æther", "2nd",
                                         "zebra", "łódź")]
         == [None, "E", "Ae", None, "Z", "L"]),
        ("a book in Spanish sorts ñ after n, a letter of its own, written as n and a "
         "tilde or as one character, Ñ after ñ, where other books sort it as n",
         lambda: sorted(spanish, key=lambda w: collation_key(w, "es"))
         == ["anzuelo", "año", "nube", "ñandú", "Ñandú", "oso"]
         and collation_key("an\u0303o", "es") == collation_key("año", "es")
         and sorted(spanish, key=collation_key)
         == ["año", "anzuelo", "ñandú", "Ñandú", "nube", "oso"]),
        ("and lists a term that starts with ñ under N, as cookbook groups it",
         lambda: _group_of("ñandú", "es") == "N"),
    ]


# A note's heading, from baking's markup -------------------------------------

def case_note_headings(work):
    """The emitter on notes as baking writes them: a label that ends in its
    divider's space, as Calculus' theorems do, and ids on the label and on
    the title, as OpenStax's own assembly writes them."""
    from lxml import etree
    from cnx.cnxml import E
    from cnx.emit import Emitter

    def emitted(markup):
        out = E("div")
        Emitter(None, [], "en", []).dt_note(etree.fromstring(markup), out, 2,
                                            None)
        return etree.tostring(out, encoding="unicode")

    theorem = emitted(
        '<div data-type="note" class="theorem" id="n1"><h3 data-type="title" '
        'class="os-title"><span class="os-title-label">Theorem</span> <span '
        'class="os-number">2.1</span><span class="os-divider"> </span></h3>'
        '<div class="os-note-body"><h4 data-type="title" class="os-subtitle" '
        'id="sub1"><span class="os-subtitle-label">Two Important Limits</span>'
        '</h4><p id="p1">Let a be a real number.</p></div></div>')
    try_it = emitted(
        '<div data-type="note" class="try" id="n2"><h3 data-type="title" '
        'class="os-title"><span class="os-title-label">Try it</span><span '
        'id="lab2"></span></h3><div class="os-note-body"><h4 data-type="title" '
        'class="os-subtitle" id="sub2"><span class="os-subtitle-label">Try It: '
        'The Terms</span></h4><p id="p2">Find them.</p></div></div>')
    return [
        ("a label that ends in a space, its divider's, has none before the "
         "colon",
         lambda: '<h3><span class="os-note-label">Theorem 2.1</span>: Two '
         'Important Limits' in theorem),
        ("the title's own id stays, an anchor in the heading, when it joins "
         "its label",
         lambda: re.search(r'Two Important Limits<span id="sub1"/></h3>',
                           theorem)),
        ("and when it stands alone, an id the label held kept as well",
         lambda: re.search(r'<h3>(<span id="lab2"/>)?Try It: The Terms'
                           r'(<span id="sub2"/>)?</h3>', try_it)
         and 'id="lab2"' in try_it and 'id="sub2"' in try_it
         and "Try it" not in try_it),
    ]


# The Symbol font's characters, in an attribute too ---------------------------

def case_symbol_font(work):
    """What the emitter's finishing makes of a character of the Symbol
    font in an attribute, as the statistics books' alt text has one, and
    in a formula."""
    from lxml import etree
    from cnx.emit import finish
    page = etree.fromstring(
        '<div><p><img alt="Line 6. a = \uF02D173.5" src="x.png"/> '
        '<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>\uF061</mi></math>'
        '</p></div>')
    counts = finish(page)
    return [
        ("a character of the Symbol font in an attribute or a formula is the "
         "character the font draws, and is counted",
         lambda: page.find(".//img").get("alt") == "Line 6. a = \u2212173.5"
         and "<mi>\u03b1</mi>" in etree.tostring(page, encoding="unicode")
         and counts == {"\uF02D": 1, "\uF061": 1}),
    ]


# Baking's steps, one at a time ---------------------------------------------

def case_steps(work):
    from lxml import etree
    from cnx.cnxml import E
    from cnx.bake import directions as d, injected as inj
    from cnx.bake.core import Book
    from cnx.bake.strings import for_style

    def book_of(markup):
        root = etree.fromstring(markup)
        body = root if root.tag == "body" else root.find("body")
        return Book(body, for_style("economics"), "economics")

    key = book_of("""<body><div data-type="composite-chapter"
 class="os-eob os-solutions-container"><h1>Answer Key</h1>
<div data-type="composite-page" class="os-eob"><h2>Chapter 1</h2>
<div data-type="question-solution">a.</div></div>
<div data-type="composite-page" class="os-eob"><h2>Chapter 2</h2>
<p>Nothing.</p></div></div></body>""")
    d.answer_key_cleaner(key)
    kept = [p.findtext("h2") for p in key.body.iter("div")
            if p.get("data-type") == "composite-page"]

    links = etree.fromstring(
        "<p>Read http://example.org/a.pdf. Or www.example.org, or write "
        "to a.b@example.org; <a href='#x'>www.kept.org</a> "
        "<code>http://code.org</code> e.g. 3.5, "
        "https://example.org/p?i=1#{%22page%22:0} and https://example.org/q#:~:text=In%"
        " \u201cwww.example.net\u201d, \u201chttp://.\u201d, https://example..org/a and "
        "www.example.com/lec.pdf\u200e</p>")
    d.convert_textual_links(links)
    made = [(a.get("href"), a.text) for a in links.iter("a")]
    hashed = etree.fromstring(
        "<p>Filed 1994, https://example.org/f?year=1994##doc-2.</p>")
    d.convert_textual_links(hashed)
    numbered = etree.fromstring(
        "<p>See https://doi.10.1111/bcp.13499 and http://192.0.2.1/x.</p>")
    d.convert_textual_links(numbered)

    neb = book_of("""<html><head><title>A Book 3e</title></head><body>
<div data-type="page" id="page_abc"><div data-type="injected-exercise">
<div data-type="exercise-question" data-id="42"><div
 data-type="question-stem">Why?</div></div></div>
<table id="t1"><caption><span data-type="title">Prices</span>(Source:
 a survey)</caption><tbody><tr><td>1</td></tr></tbody></table>
<p><a href="#t1" class="autogenerated-content">[link]</a></p>
</div></body></html>""")
    inj.add_injected_exercise_id(neb)
    question = [q for q in neb.body.iter("div")
                if q.get("data-type") == "exercise-question"][0]
    table = neb.body.find(".//table")
    d.bake_numbered_table(neb, table, "1.1")
    d.bake_link_placeholders(neb)
    caption = " ".join("".join(neb.body.xpath(
        ".//div[@class='os-caption-container']")[0].itertext()).split())

    # Accounting's learning objective links and exercise prefixes, and
    # Principles of Finance's numbered notes.
    def styled(markup, style):
        return Book(etree.fromstring(markup), for_style(style), style)

    acc = styled("""<body><div data-type="chapter"><h1
 data-type="document-title">Accounting</h1>
<div data-type="page" class="introduction" id="page_i"><h1
 data-type="document-title">Introduction</h1></div>
<div data-type="page" id="page_a"><h1 data-type="document-title">Costs</h1>
<p><a class="lo-reference autogenerated-content" href="#page_a"/> Costs?</p>
<section class="exercise-set-a"><div data-type="exercise" id="e1"><div
 data-type="problem"><p>Add.</p></div></div></section></div></div></body>""",
                 "accounting")
    chapter = acc.chapters()[0]
    d.bake_non_introduction_pages(acc, chapter, custom_target_label=True)
    d.move_custom_section_to_eoc(acc, chapter, "exercise-set-a",
                                 "exercise-set-a", each=d.remove_section_title)
    d.bake_numbered_exercise(acc, acc.body.xpath(
        ".//div[@data-type='exercise']")[0], 1)
    d.bake_exercise_prefixes(acc, chapter, ["exercise-set-a"])
    d.bake_link_placeholders(acc)
    d.bake_lo_link_labels(acc)
    lo = " ".join("".join(acc.body.xpath(".//a")[0].itertext()).split())
    problem = " ".join("".join(acc.body.xpath(
        ".//div[@data-type='problem']")[0].itertext()).split())

    fin = styled("""<body><div data-type="chapter"><h1
 data-type="document-title">Finance</h1>
<div data-type="page" id="page_f"><h1 data-type="document-title">Bonds</h1>
<div data-type="note" class="think-through" id="n1"><p>One.</p></div>
<div data-type="note" class="think-through" id="n2"><p>Two.</p></div>
</div></div></body>""", "finance")
    d.bake_numbered_notes_v1(fin, ["think-through"])
    notes = [" ".join("".join(h.itertext()).split())
             for h in fin.body.xpath(".//h3")]

    # The nursing books' links to a section, and their case studies'
    # solutions; the Python book's solutions under their page's title.
    nur = styled("""<body><div data-type="chapter"><h1
 data-type="document-title">Drugs</h1>
<div data-type="page" class="introduction" id="page_i"><h1
 data-type="document-title">Introduction</h1></div>
<div data-type="page" id="page_d"><h1 data-type="document-title">Doses</h1>
<p><a class="autogenerated-content" href="#page_d"/> says so.</p>
<div data-type="note" class="single-casestudy"><div
 data-type="question-solution">b.</div></div>
<div data-type="note" class="learning-questions"><div
 data-type="solution">a.</div></div></div></div></body>""",
                 "nursing-external")
    chapter = nur.chapters()[0]
    d.bake_non_introduction_pages(nur, chapter)
    d.bake_link_placeholders(nur, replace_section_link_text=True)
    section_link = nur.body.findtext(".//p/a")
    holder = E("div")
    inj.move_solutions_from_numbered_note(nur, chapter, holder,
                                          "single-casestudy")
    inj.move_solutions_from_autotitled_note(
        nur, nur.pages(chapter)[1], holder, "learning-questions",
        title=nur.page_title(nur.pages(chapter)[1]))
    areas = [" ".join(" ".join(a.itertext()).split()) for a in holder]

    # The Writing Guide's handbook, and its pages and sections retitled.
    guide = Book(etree.fromstring("""<body><div data-type="page" id="hb"
 class="handbook"><div data-type="document-title">Handbook</div>
<section id="s1"><h3 data-type="title">Grammar Essentials</h3><p>Nouns.</p>
</section><section id="s2"><h3 data-type="title">Verbs</h3></section></div>
<div data-type="chapter"><h1 data-type="document-title">Reading</h1>
<div data-type="page" id="tb" class="narrative-trailblazer"><h2
 data-type="document-title"><span class="os-number">1.2</span><span
 class="os-divider"> </span><span class="os-text">Social Media Trailblazer:
 Selena Gomez</span></h2><div id="empty"></div><p>Text.</p></div>
<div data-type="page" id="lw"><h2 data-type="document-title">Sample</h2>
<section id="s3" class="living-words"><h3 data-type="title">Thread</h3>
</section><section id="s4" class="quick-launch"><h3 data-type="title">Mapping
 <em>it</em></h3></section></div></div></body>"""),
        for_style("english-composition"), "english-composition")
    d.bake_handbook(guide)
    d.bake_custom_sections(guide, guide.chapters()[0], [
        ("narrative-trailblazer", "title"), ("living-words", "subtitle"),
        ("quick-launch", "title_prefix")])
    handbook = guide.body.find("div")
    trailblazer = guide.body.xpath(".//div[@id='tb']")[0]
    from cnx.pages import collect
    named = {p.element.get("id"): p.name for p in collect(guide)[1]}
    return [
        ("the Writing Guide's handbook: its sections H1, H2, an Outline "
         "after its title linking to each",
         lambda: [" ".join(" ".join(t.itertext()).split())
                  for t in handbook.xpath("./section/*[@data-type='title']")]
         == ["H 1 . Grammar Essentials", "H 2 . Verbs"]
         and [a.get("href") for a in handbook.iter("a")] == ["#s1", "#s2"]
         and handbook[1].get("class") == "os-handbook-outline"),
        ("a Trailblazer page is titled by its kind, its own title a paragraph "
         "after it and its name, the empty div after its title gone; a "
         "section's kind a paragraph before it, or its title's prefix",
         lambda: "".join(trailblazer[0].itertext()).endswith("Trailblazer")
         and trailblazer[1].tag == "p"
         and " ".join(trailblazer[1].text.split())
         == "Social Media Trailblazer: Selena Gomez"
         and not trailblazer.xpath(".//div[@id='empty']")
         and named["tb"] == "1-2-social-media-trailblazer-selena-gomez"
         and guide.body.xpath(".//section[@id='s3']")[0].getprevious().text
         == "Living by Their Own Words"
         and " ".join("".join(guide.body.xpath(".//section[@id='s4']/h3")[0]
                                .itertext()).split()) == "Quick Launch: Mapping it"),
        ("an answer key's page goes when it has no solution on it, and "
         "stays when its one solution is an exercise's from the bank",
         lambda: kept == ["Chapter 1"]),
        ("an address or an email address written as text is a link to "
         "itself, but not in a link or code, nor a number; what a link's "
         "address can't hold, a lone % or a brace, is escaped in it; a "
         "closing quotation mark or an invisible mark after it is text "
         "after the link, and an address with no host's name no link",
         lambda: made == [("http://example.org/a.pdf",
                           "http://example.org/a.pdf"),
                          ("https://www.example.org", "www.example.org"),
                          ("mailto:a.b@example.org", "a.b@example.org"),
                          ("#x", "www.kept.org"),
                          ("https://example.org/p?i=1#%7B%22page%22:0",
                           "https://example.org/p?i=1#{%22page%22:0"),
                          ("https://example.org/q#:~:text=In%25",
                           "https://example.org/q#:~:text=In%"),
                          ("https://www.example.net", "www.example.net"),
                          ("https://www.example.com/lec.pdf",
                           "www.example.com/lec.pdf")]),
        # A second #, which a link's fragment can't hold, as the first: the
        # Nu checker's error and epubcheck's (Marketing's references).
        ("and so is a # after the one that opens the fragment",
         lambda: [(a.get("href"), a.text) for a in hashed.iter("a")]
         == [("https://example.org/f?year=1994#%23doc-2",
              "https://example.org/f?year=1994##doc-2")]),
        # A period for "org/" makes a host ending in a number, which the
        # URL Standard reads as an IPv4 address and rejects (the nursing
        # books' references, eight times).
        ("an address whose host ends in a number that isn't an IPv4 "
         "address stays text, and an IPv4 address is linked",
         lambda: [(a.get("href"), a.text) for a in numbered.iter("a")]
         == [("http://192.0.2.1/x", "http://192.0.2.1/x")]),
        ("in OpenStax's own assembly's shape: a question from the bank "
         "is given its id, a caption's text beside its title kept, a "
         "link's [link] named, and the edition read from the head's title",
         lambda: question.get("id") == "auto_abc_42"
         and caption == "Table 1.1 Prices (Source: a survey)"
         and neb.body.findtext(".//p/a") == "Table 1.1"
         and neb.title_text() == "A Book 3e"),
        ("a link to a learning objective shows its section's number "
         "(\"LO 1.1\"), and an exercise in an exercise set opens with "
         "the set's prefix (\"EA1\")",
         lambda: lo == "LO 1.1" and problem.startswith("EA1. Add.")),
        ("a numbered note is numbered in its chapter",
         lambda: notes == ["Think It Through 1.1", "Think It Through 1.2"]),
        ("a link to a section can show its number alone (\"Section "
         "1.1\"); a case study's solutions go to the answer key under "
         "its title, a note's under its page's numbered title",
         lambda: section_link == "Section 1.1"
         and areas == ["Case Study b.", "1.1 Doses a."]),
    ]


def case_cookbook(work):
    """With CNX_COOKBOOK naming a clone of openstax/cookbook, each
    ported recipe bakes cookbook's sample book as cookbook does."""
    cookbook = os.environ.get("CNX_COOKBOOK")
    if not cookbook:
        print("  skip  set CNX_COOKBOOK to a clone of openstax/cookbook to "
              "compare with its sample books")
        return []
    run = subprocess.run(
        ["python3", os.path.join(ROOT, "util", "cnx-compare-cookbook.py"),
         cookbook], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    lines = [line for line in run.stdout.splitlines()
             if not line.startswith(" ")]
    return [(f"{line.split(':')[0]}: every page as cookbook bakes it",
             lambda line=line: line.endswith("none differ"))
            for line in lines] + [
        ("the comparison ran", lambda: run.returncode == 0 and lines)]


# What convert.py makes of an unpacked book -------------------------------

def pandoc_version():
    pandoc = shutil.which("pandoc")
    if pandoc is None:
        return None
    out = subprocess.run([pandoc, "--version"], capture_output=True,
                         text=True).stdout
    m = re.match(r"pandoc\S*\s+(\d+)\.(\d+)", out)
    return (int(m.group(1)), int(m.group(2))) if m else None


def case_convert(work):
    version = pandoc_version()
    if version is None or version < (3, 9):
        print("  skip  converting needs Pandoc 3.9 or later")
        return []
    repo = os.path.join(work, "osbooks-trade")
    build_trade(repo)
    # The preface in another language than the book, as its root says.
    preface = os.path.join(repo, "modules", "m10001", "index.cnxml")
    write(preface, read(preface).replace("<document ", '<document xml:lang="es" ', 1))
    out = os.path.join(work, "trade")
    unpack(repo, out, "--book", "tiny-trade")
    write(place(out, "conversion.yaml"),
          read(out, "conversion.yaml") + "targets:\n  html:\n    format: html\n"
          "  tex:\n    format: latex\n")
    run = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox",
                          "--quick", "--quiet"], cwd=out, capture_output=True,
                         text=True, stdin=subprocess.DEVNULL)
    page = place(out, "html", "1-1-why-trade-happens.html")
    html = read(page) if os.path.exists(page) else ""
    master = place(out, "tex", "book-11111111-2222-4333-8444-555555555555.tex")
    latex = read(master) if os.path.exists(master) else ""
    page = place(out, "html", "chapter-1.html")
    key = read(page) if os.path.exists(page) else ""
    unplaced = place(out, "table-captions-missing.csv")
    page = place(out, "html", "preface.html")
    preface_page = read(page) if os.path.exists(page) else ""
    return [
        ("the book converts",
         lambda: run.returncode == 0 and html != ""),
        ("a module in another language than its book is a page in its own, the book's "
         "attribution in the book's, as its unpacked page has it on its body",
         lambda: '<body lang="es">' in read(out, "preface.html")
         and re.search(r'<html\b[^>]*\slang="es"', preface_page)
         and re.search(r'<html\b[^>]*\slang="en"', html)
         and '<footer lang="en">' in preface_page),
        ("each page ends with OpenStax's attribution, its address not a link",
         lambda: re.search(r"</main>\s*<footer>\s*<p>Access for free at openstax\.org\.</p>"
                           r"\s*</footer>\s*</body>", html)),
        ("and the LaTeX has OpenStax's paper and margins with 12pt type on lines 1.5 "
         "times its size apart, ragged right, the attribution at every page's foot",
         lambda: re.search(r"\\documentclass\[[^]]*\b12pt,\s*letterpaper,", latex)
         and "\\usepackage[left=1in,right=1in,top=0.8in,bottom=0.8in,footskip=0.3in]"
             "{geometry}" in latex
         and "\\setstretch{1.25}" in latex
         and "\\AtBeginDocument{\\@rightskip\\@flushglue\\rightskip\\@rightskip}" in latex
         and "\\newcommand\\OERFooterText{Access for free at openstax.org.}" in latex),
        ("and its text is in IBM Plex Serif, named by its files, babel's face for its "
         "language as well, with the fallback fonts for a character it lacks, and its "
         "formulas in IBM Plex Math",
         lambda: "\\setmainfont{IBMPlexSerif}[" + PLEX_FILES
         + ",RawFeature={fallback=oerfallback}]" in latex
         and "\\babelfont{rm}[" + PLEX_FILES + ",RawFeature={fallback=oerfallback}]"
         "{IBMPlexSerif}" in latex
         and "\\setmathfont[]{IBMPlexMath-Regular.otf}" in latex),
        ("its footnote is a note again, nothing left of the markup",
         lambda: "footnote" in html and "doc-endnotes" in html
         and "Reference not found" not in run.stderr),
        ("its table keeps its caption, and the summary's description is "
         "joined to the bare one's",
         lambda: "Output per Hour" in html
         and "Hours worked by each person" in html),
        ("a table with no caption is given its summary under the key "
         "TextbookImprover reports it by, its place on its page",
         lambda: unescape(flat(re.search(r'id="tab3".*?</caption>', key, re.S)
                               .group(0))).endswith("The cost of each choice—trade or not")
         and not os.path.exists(unplaced)),
    ]


def case_outside_repository(work):
    """What a repository names that isn't its own: a module whose id climbs
    out of modules/ (a collection's document="../.."), or whose folder is a
    link to a file elsewhere, is reported and not read, and its words
    aren't in the book; a book whose collection books.xml names outside
    the repository, or whose slug isn't a plain name, isn't unpacked, and
    nothing is written for it."""
    secret = "WORDS-FROM-OUTSIDE-THE-REPOSITORY"
    outside = os.path.join(work, "elsewhere")
    write(os.path.join(outside, "index.cnxml"), MODULE.format(
        cls="", title="Not Its Own", uuid="00000000-0000-4000-8000-000000000999",
        content=f'<para id="p1">{secret}</para>', glossary=""))
    write(os.path.join(outside, "stray.collection.xml"), COLLECTION.format(
        title=secret, slug="stray", uuid="", content=""))
    repo = os.path.join(work, "osbooks-outside")
    write(os.path.join(repo, "META-INF", "books.xml"), """<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="tiny-outside" style="" href="../collections/tiny-outside.collection.xml"/>
</container>""")
    write(os.path.join(repo, "collections", "tiny-outside.collection.xml"),
          COLLECTION.format(title="Tiny Outside", slug="tiny-outside",
                            uuid="33333333-2222-4333-8444-777777777777", content="""
<col:module document="m41001"/>
<col:module document="../../elsewhere"/>
<col:module document="m41002"/>"""))
    module(repo, "m41001", "Its Own Page", '<para id="p1">Inside.</para>')
    os.makedirs(os.path.join(repo, "modules"), exist_ok=True)
    os.symlink(outside, os.path.join(repo, "modules", "m41002"))
    out = os.path.join(work, "out")
    done = unpack(repo, out)

    def found(*endings):
        """The text of every file under out whose name ends so."""
        texts = []
        for folder, _, names in os.walk(out):
            for name in sorted(names):
                if name.endswith(endings):
                    with open(os.path.join(folder, name), encoding="utf-8-sig") as fh:
                        texts.append(fh.read())
        return "".join(texts)
    written = found(".html")
    rows = list(csv.DictReader(io.StringIO(found("unpack-report.csv"))))
    unreadable = [r for r in rows if r.get("Check") == "module-unreadable"]

    def refused(books_xml, name):
        other = os.path.join(work, name)
        shutil.copytree(repo, other, symlinks=True)
        write(os.path.join(other, "META-INF", "books.xml"), books_xml)
        target = os.path.join(work, name + "-out")
        run = unpack(other, target)
        return run, target

    far, far_out = refused("""<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="stray" style="" href="../../elsewhere/stray.collection.xml"/>
</container>""", "far-collection")
    climbing, climbing_out = refused("""<container
 xmlns="https://openstax.org/namespaces/book-container" version="1">
<book slug="../../climbed" style="" href="../collections/tiny-outside.collection.xml"/>
</container>""", "climbing-slug")
    # By hand, without -o, the book's folder is named for its slug.
    by_hand = subprocess.run(["python3", os.path.join(BIN, "unpack-cnx.py"),
                              os.path.join(work, "climbing-slug"), "--offline"],
                             capture_output=True, text=True, cwd=work,
                             stdin=subprocess.DEVNULL)
    return [
        ("a book with a module that climbs out of modules/ and one that's a link "
         "out of the repository is unpacked, its own page in it",
         lambda: done.returncode == 0 and "Inside." in written),
        ("neither module's words are in the book",
         lambda: secret not in written + found(".yaml", ".csv")),
        ("each is reported as not read, saying why",
         lambda: len(unreadable) == 2
         and any("isn't a module's name" in r.get("Detail", "") for r in unreadable)
         and any("leads out of the repository" in r.get("Detail", "") for r in unreadable)),
        ("a collection books.xml names outside the repository stops the unpacking, "
         "nothing written",
         lambda: far.returncode != 0 and "outside the repository" in far.stderr
         and secret not in far.stdout + far.stderr and not os.path.exists(far_out)),
        ("a slug that climbs stops it, with -o and by hand, and writes nothing",
         lambda: climbing.returncode != 0 and "isn't a plain name" in climbing.stderr
         and by_hand.returncode != 0 and not os.path.exists(climbing_out)
         and not os.path.exists(os.path.join(os.path.dirname(work), "climbed"))),
    ]


def case_report_links(work):
    """A project unpacked into again, its sources emptied, where a run's
    sandboxed program has left links in place of the unpacker's reports in
    output/: the unpacker stops at the link, saying so, and writes nothing
    through either, the table summaries' listing or the report."""
    repo = os.path.join(work, "osbooks-trade")
    build_trade(repo)
    out = os.path.join(work, "relinked")
    first = unpack(repo, out, "--book", "tiny-trade")
    sources = laidout.projectpaths.of(out).sources()
    shutil.rmtree(sources)
    os.makedirs(sources)
    mine = {}
    for name in ("unpack-report.csv", "cnx-table-summaries.csv"):
        mine[name] = os.path.join(work, "persons-own-" + name)
        write(mine[name], "A FILE OF THE PERSON'S OWN\n")
        os.remove(place(out, name))
        os.symlink(mine[name], place(out, name))
    again = unpack(os.path.join(out, "upstream", "osbooks-trade"), out,
                   "--book", "tiny-trade")
    # The listing, written first, stopped that run; now the report alone.
    shutil.rmtree(sources)
    os.makedirs(sources)
    os.remove(place(out, "cnx-table-summaries.csv"))
    report_alone = unpack(os.path.join(out, "upstream", "osbooks-trade"), out,
                          "--book", "tiny-trade")

    def kept():
        for path in mine.values():
            with open(path, encoding="utf-8") as fh:
                if fh.read() != "A FILE OF THE PERSON'S OWN\n":
                    return False
        return True
    return [
        ("the first unpacking writes both reports",
         lambda: first.returncode == 0),
        ("unpacked again with the reports links, it stops, naming a link",
         lambda: again.returncode != 0 and "is a link" in again.stderr),
        ("with the report's link alone, it stops at that one",
         lambda: report_alone.returncode != 0
         and "unpack-report.csv is a link" in report_alone.stderr),
        ("neither file the links lead to is written",
         lambda: kept()),
    ]


# Fetches the exercise bank's open_url with servers of the suite's own on
# this machine: prints, as JSON, what each case gave and what each server
# was sent.
GUARDED_FETCH = r"""
import http.server, json, os, sys, threading
sys.path.insert(0, sys.argv[1])
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "*"
from cnx import exercises
seen = {"first": [], "second": []}
def server(name, answer):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen[name].append({"path": self.path,
                               "authorization": self.headers.get("Authorization")})
            status, headers, body = answer(self)
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *args):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]
second = server("second", lambda h: (200, {"Content-Length": "2"}, b"ok"))
def first_answer(h):
    if h.path == "/elsewhere":
        return 302, {"Location": f"http://localhost:{second}/landed", "Content-Length": "0"}, b""
    if h.path == "/big":
        return 200, {}, b"x" * 2048
    if h.path == "/loop":
        return 302, {"Location": "/loop", "Content-Length": "0"}, b""
    if h.path == "/file":
        return 302, {"Location": "file:///etc/hostname", "Content-Length": "0"}, b""
    return 200, {"Content-Length": "5"}, b"hello"
first = server("first", first_answer)
here = f"127.0.0.1:{first}"
everyone = lambda address: True
token = {"Authorization": "Bearer SECRET-TOKEN"}
def attempt(url, **options):
    try:
        return {"data": exercises.open_url(url, dict(token), **options).decode()}
    except exercises.FETCH_ERRORS as exc:
        return {"error": type(exc).__name__ + ": " + str(exc)}
results = {
    "loopback": attempt(f"http://{here}/plain", schemes=("http",)),
    "allowed": attempt(f"http://{here}/plain", schemes=("http",), allowed=everyone,
                       private_to=(here, ("Authorization",))),
    "redirected": attempt(f"http://{here}/elsewhere", schemes=("http",), allowed=everyone,
                          private_to=(here, ("Authorization",))),
    "big": attempt(f"http://{here}/big", schemes=("http",), allowed=everyone, limit=1024),
    "loop": attempt(f"http://{here}/loop", schemes=("http",), allowed=everyone),
    "file": attempt(f"http://{here}/file", schemes=("http",), allowed=everyone),
    "http-for-https": attempt(f"http://{here}/plain", allowed=everyone),
}
bank = exercises.Bank(cache=sys.argv[2], offline=False)
results["picture"] = bank.image(f"http://{here}/picture.png")
print(json.dumps({"results": results, "seen": seen}))
"""


def case_guarded_fetch(work):
    """The exercise bank's fetches (exercises.open_url), against servers of
    the suite's own: an address on this machine refused before a request
    is made, a picture's too; the token sent to the host it's for and
    dropped where a redirect leads to another; a reply larger than the
    limit, a redirect loop, and a redirect to a file: address refused; and
    the bank's answers asked for over https: alone."""
    os.makedirs(work, exist_ok=True)
    script = os.path.join(work, "fetch.py")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write(GUARDED_FETCH)
    done = subprocess.run(["python3", script, os.path.join(ROOT, "lib"),
                           os.path.join(work, "cache")],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          timeout=120)
    out = json.loads(done.stdout) if done.returncode == 0 else {}
    r, seen = out.get("results", {}), out.get("seen", {})
    first = seen.get("first", [])
    return [
        ("the fetch's script ran", lambda: done.returncode == 0 or print(done.stderr)),
        ("an address on this machine is refused, and the server never asked",
         lambda: "isn't on the public internet" in r["loopback"].get("error", "")
         and [s["path"] for s in first].count("/plain") == 1
         and r["picture"] is None and not any(s["path"] == "/picture.png" for s in first)),
        ("where it's allowed, the token goes to the host it's for",
         lambda: r["allowed"].get("data") == "hello"
         and any(s["path"] == "/plain" and s["authorization"] == "Bearer SECRET-TOKEN"
                 for s in first)),
        ("a redirect to another host is followed without the token",
         lambda: r["redirected"].get("data") == "ok"
         and seen["second"] and all(s["authorization"] is None for s in seen["second"])),
        ("a reply past the limit is refused",
         lambda: "more than the 1024 bytes" in r["big"].get("error", "")),
        ("a redirect loop and a redirect to a file: address are refused",
         lambda: "redirects" in r["loop"].get("error", "")
         and "file" in r["file"].get("error", "")),
        ("the bank's answers are asked for over https: alone",
         lambda: "only https:" in r["http-for-https"].get("error", "")),
    ]


def case_book_of_a_fetched_repository(work):
    """A part whose from names the address and commit of a repository of
    two books, one page of which both hold, and in its options which book
    (--book) and how (--no-boxes): fetched whole and that book alone
    unpacked, by a run, and again to make its record; the other named, the
    other unpacked, once the part's folder is emptied. With none named, or
    one that isn't there, the run stops with nothing unpacked, giving the
    books and where a project names one; and an option the unpacker
    doesn't take here stops the fetch and the run, by address as by file."""
    def fail(said):
        raise AssertionError(said)

    sys.path.insert(0, HERE)
    import httpsserver
    version = pandoc_version()
    if version is None or version < (3, 9):
        print("  skip  a run needs Pandoc 3.9 or later")
        return []
    if shutil.which("git") is None:
        print("  skip  git not found (docs/installation.md, Requirements)")
        return []
    server = httpsserver.start(os.path.join(work, "empty"), os.path.join(work, "tls"))
    if server is None:
        print("  skip  openssl isn't on the path, so the suite has no HTTPS server to fetch from")
        return []
    repo = os.path.join(work, "osbooks-two-bundle")
    books = ""
    for number, slug, own in ((3, "tiny-first", "m35002"), (4, "tiny-second", "m35003")):
        # The slug names the book, not its collection's file, which
        # books.xml gives beside it.
        books += (f'<book slug="{slug}" style="marketing" '
                  f'href="../collections/file-{number}.collection.xml"/>')
        write(os.path.join(repo, "collections", f"file-{number}.collection.xml"),
              COLLECTION.format(title=slug, slug=slug,
                                uuid=str(number) * 8 + "-2222-4333-8444-777777777777",
                                content=f"""
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m35001"/><col:module document="{own}"/>
</col:content></col:subcollection>"""))
    write(os.path.join(repo, "META-INF", "books.xml"),
          '<container xmlns="https://openstax.org/namespaces/book-container" version="1">'
          + books + "</container>")
    module(repo, "m35001", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
    for mid, title in (("m35002", "What Selling Is"), ("m35003", "What Buying Is")):
        module(repo, mid, title, """
<note id="n1" class="link-to-learning"><title>A Look</title><para id="p2">Look.</para></note>""")
    git = ["git", "-C", repo, "-c", "user.name=T", "-c", "user.email=t@example.org"]
    for words in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "one"]):
        subprocess.run(git + words, check=True)
    commit = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    server.repositories["/two.git"] = os.path.join(repo, ".git")
    cache = laidout.cache_home(os.path.join(work, "xdg"))
    env = server.env(dict(os.environ, XDG_CACHE_HOME=cache))

    def settings(folder, options):
        write(os.path.join(folder, "project.yaml"), f"""project:
  title: Tiny
  parts:
    book:
      kind: book
      from:
        address: {server.url("two.git")}
        commit: "{commit}"
        unpacker: cnx
""" + (f"        options: {options}\n" if options else ""))

    def fetch(folder):
        done = subprocess.run(
            [sys.executable, "-c", httpsserver.LOOPBACK_DRIVER, ROOT,
             os.path.join(BIN, "fetch-project.py"), "-d", folder,
             "--store", os.path.join(work, "store")],
            capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr

    def run(folder):
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "-d", folder, "--no-sandbox",
             "--quick", "--quiet"], capture_output=True, text=True, env=env,
            stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr

    def held(folder):
        sources = os.path.join(folder, "src", "book")
        return sorted(name for name in os.listdir(sources) if name.startswith("1-1")) \
            if os.path.isdir(sources) else []

    def boxed(folder):
        """Whether the unpacked page's note is a box, or None with no note."""
        note = re.search(r'<div class="os-note ([^"]*)"',
                         "".join(read(os.path.join(folder, "src", "book", name))
                                 for name in held(folder)))
        return "box" in note.group(1).split() if note else None

    one = os.path.join(work, "one")
    settings(one, '["--book=tiny-second"]')
    fetched = fetch(one)
    built, second, second_boxed = run(one), held(one), boxed(one)
    record = os.path.join(one, "output", "work", "unpacked", "book.txt")
    recorded = read(record)
    os.remove(record)
    again = run(one)
    recorded_again = read(record)
    # One option alone, written without a list, is a list of one.
    settings(one, "--book=tiny-first")
    asked = fetch(one)
    kept, still = run(one), held(one)
    shutil.rmtree(os.path.join(one, "src", "book"))
    os.makedirs(os.path.join(one, "src", "book"))
    other, first = run(one), held(one)
    settings(one, '["--book=tiny-second", "--no-boxes"]')
    shutil.rmtree(os.path.join(one, "src", "book"))
    os.makedirs(os.path.join(one, "src", "book"))
    plain, plain_boxed = run(one), boxed(one)
    stops = {}
    for name, options in (("none", ""), ("wrong", '["--book=tiny-third"]')):
        folder = os.path.join(work, name)
        settings(folder, options)
        stops[name] = (fetch(folder), run(folder), held(folder))
    refused = {}
    for number, options in enumerate(('["--exercises-cache=/tmp/x"]', '["-o", "/tmp/x"]',
                                      '["--book", "tiny-first"]')):
        folder = os.path.join(work, f"refused-{number}")
        settings(folder, options)
        refused[options] = (fetch(folder), run(folder),
                            os.path.exists(os.path.join(folder, "output", "work", "fetched",
                                                        "book")))
    server.stop()
    return [
        ("of a repository of two books fetched by its address, the one the part's options name "
         "is unpacked, by its slug and not its collection's file name, and the other isn't",
         lambda: fetched[0] == 0 and built[0] == 0 and second == ["1-1-what-buying-is.html"]
         or fail((fetched, built, second))),
        ("the record names the option, and made again, with the book unpacked beside the "
         "project, finds the part's folder as it was unpacked",
         lambda: "# options: --book=tiny-second\n" in recorded and again[0] == 0
         and "no longer matches" not in again[1] and recorded_again == recorded
         or fail((recorded, again))),
        ("with the other book named, a run warns that the part was unpacked with the first, "
         "which it leaves there and builds",
         lambda: kept[0] == 0 and still == second
         and "WARNING: src/book/ was unpacked with --book=tiny-second, and project.yaml now "
             "names --book=tiny-first (project.parts.book.from)" in kept[1]
         and "was unpacked with" not in other[1] or fail(kept)),
        ("with the other book named, and the part's folder emptied, the other is unpacked, "
         "from the commit there already",
         lambda: asked[0] == 0 and "Nothing to fetch" in asked[1] and other[0] == 0
         and first == ["1-1-what-selling-is.html"] or fail((asked, other, first))),
        ("--no-boxes is given to the unpacker too",
         lambda: plain[0] == 0 and second_boxed is True and plain_boxed is False
         or fail((plain, second_boxed, plain_boxed))),
        ("with no book named, or one that isn't there, the repository is fetched and the run "
         "stops with nothing unpacked, giving the books and where a project names one, the "
         "fetch of the book's exercises saying one that isn't there before it",
         lambda: all("1 part's repository" in got[1] and ran[0] != 0 and kept == []
                     and "tiny-first, tiny-second" in ran[1]
                     and 'The from of the part book names one in project.yaml, with unpacker: '
                         'cnx and options: ["--book=tiny-first"]' in ran[1]
                     and "Traceback" not in ran[1] for got, ran, kept in stops.values())
         and stops["none"][0][0] == 0 and "holds 2 books" in stops["none"][1][1]
         and stops["wrong"][0][0] != 0 and "a book called tiny-third" in stops["wrong"][0][1]
         and "Traceback" not in stops["wrong"][0][1]
         and "names a repository's books. None was fetched." in stops["wrong"][0][1]
         and "no book 'tiny-third'" in stops["wrong"][1][1] or fail(stops)),
        ("an option the unpacker doesn't take there, or a value given apart from its option, "
         "stops the fetch and the run, naming it, with nothing fetched",
         lambda: all(got[0] != 0 and ran[0] != 0 and not there
                     and "doesn't take here" in got[1] and "doesn't take here" in ran[1]
                     for got, ran, there in refused.values()) or fail(refused)),
    ]


def case_only_book(work):
    """A repository of one book, which needs no --book: unpacked with the
    book not named, and then named, or the other way round, the pages are
    the same, so a run and packing warn of nothing; another name, another
    option, or a book of a repository of two is warned of as before. And
    an option given twice, which the unpacker takes the last of, stops
    the run."""
    def fail(said):
        raise AssertionError(said)

    version = pandoc_version()
    if version is None or version < (3, 9):
        print("  skip  a run needs Pandoc 3.9 or later")
        return []
    import archives
    import oerconfig

    def repository(name, slugs):
        """A repository in a project's upstream/, and the project."""
        top = os.path.join(work, name)
        repo = os.path.join(top, "upstream", "repo")
        books = ""
        for number, slug in enumerate(slugs, 3):
            books += (f'<book slug="{slug}" style="marketing" '
                      f'href="../collections/file-{number}.collection.xml"/>')
            write(os.path.join(repo, "collections", f"file-{number}.collection.xml"),
                  COLLECTION.format(title=slug, slug=slug,
                                    uuid=str(number) * 8 + "-2222-4333-8444-777777777777",
                                    content="""
<col:subcollection><md:title>Selling Basics</md:title><col:content>
<col:module document="m35001"/></col:content></col:subcollection>"""))
        write(os.path.join(repo, "META-INF", "books.xml"),
              '<container xmlns="https://openstax.org/namespaces/book-container" '
              'version="1">' + books + "</container>")
        module(repo, "m35001", "In Focus", """
<para id="p1">A shop opens.</para>""", cls="introduction")
        return top

    cache = laidout.cache_home(os.path.join(work, "xdg"))

    def run(top, options, *arguments):
        """A run with those options named: (its exit status, what it said),
        and what packing would warn of."""
        source = {"file": "upstream/repo", "unpacker": "cnx", "options": options}
        write(os.path.join(top, "project.yaml"), f"""project:
  title: Tiny
  parts:
    book:
      kind: book
      from: {json.dumps(source)}
""")
        done = subprocess.run(
            ["python3", os.path.join(BIN, "convert.py"), "-d", top, "--no-sandbox",
             "--quick", "--quiet", *arguments], capture_output=True, text=True,
            env=dict(os.environ, XDG_CACHE_HOME=cache),
            stdin=subprocess.DEVNULL)
        packed = [] if oerconfig.from_problems(source, "from") else archives.unpacked_warnings(
            os.path.realpath(top), {"parts": {"book": {"kind": "book", "from": source}}},
            ["book"])
        return done.returncode, done.stdout + done.stderr, packed

    def quiet(done):
        return done[0] == 0 and "was unpacked with" not in done[1] \
            and "no longer matches" not in done[1] and done[2] == []

    def warned(done, was, now):
        return done[0] == 0 \
            and f"src/book/ was unpacked with {was}, and project.yaml now names {now} (" \
            in done[1] and len(done[2]) == 1 and f"names {now} (" in done[2][0]

    def record(top):
        return os.path.join(top, "output", "work", "unpacked", "book.txt")

    solo = repository("solo", ["tiny"])
    first = run(solo, [])
    recorded = read(record(solo))
    named = run(solo, ["--book=tiny"], "--check-only")
    other = run(solo, ["--book=tinier"], "--check-only")
    boxes = run(solo, ["--book=tiny", "--no-boxes"], "--check-only")
    os.remove(record(solo))
    again = run(solo, ["--book=tiny"], "--check-only")
    recorded_again = read(record(solo))
    dropped = run(solo, [], "--check-only")
    # A record from before it said so names no only book, and is taken at
    # its options, as it was.
    write(record(solo), recorded.replace("# only book: tiny\n", ""))
    before = run(solo, ["--book=tiny"], "--check-only")
    two = repository("two", ["tiny", "tinier"])
    of_two = run(two, ["--book=tiny"])
    of_two_record = read(record(two))
    unnamed = run(two, [], "--check-only")
    twice = run(two, ["--book=tinier", "--book=tiny"], "--check-only")
    return [
        ("a repository's only book, unpacked with no --book and named since, is warned of by "
         "neither a run nor packing, the record saying which it is",
         lambda: quiet(first) and "# options: \n" in recorded
         and "# only book: tiny\n" in recorded and quiet(named)
         or fail((first, recorded, named))),
        ("nor is one unpacked by its name with the name taken out since, the record made again",
         lambda: "# options: --book=tiny\n" in recorded_again
         and "# only book: tiny\n" in recorded_again and quiet(again) and quiet(dropped)
         or fail((recorded_again, again, dropped))),
        ("another name, or another option beside the book's, is warned of as before, and a "
         "record that names no only book is taken at its options",
         lambda: warned(other, "no options", "--book=tinier")
         and warned(boxes, "no options", "--book=tiny --no-boxes")
         and warned(before, "no options", "--book=tiny") or fail((other, boxes, before))),
        ("one book of two is no only book: its name taken out is warned of",
         lambda: quiet(of_two) and "only book" not in of_two_record
         and warned(unnamed, "--book=tiny", "no options")
         or fail((of_two, of_two_record, unnamed))),
        ("--book given twice stops the run, saying so",
         lambda: twice[0] != 0 and "gives --book 2 times in its options; the cnx unpacker "
         "takes it once." in twice[1] and "Traceback" not in twice[1] or fail(twice)),
    ]


CASES = [
    ("a repository of OpenStax's, baked as economics", case_trade),
    ("a repository that can't be read whole, and numbers that aren't", case_unread),
    ("a book of the Connexions archive's", case_archive),
    ("exercises from OpenStax's exercise bank", case_bank),
    ("the bank asked again for newer exercises", case_bank_update),
    ("what a repository names outside itself", case_outside_repository),
    ("the bank's fetches, checked", case_guarded_fetch),
    ("one book of a repository of several, fetched by its address",
     case_book_of_a_fetched_repository),
    ("a repository's only book, named or not", case_only_book),
    ("the reports, written through no link", case_report_links),
    ("util/fetch-exercises.py, for books and for a list", case_fetch_exercises),
    ("a run that unpacks a book whose exercises aren't in the cache", case_run_not_cached),
    ("the warning of what the cache lacks, by hand", case_not_cached_by_hand),
    ("exercises whose names no file can have, and what a fetch of them keeps",
     case_exercise_names),
    ("bin/fetch-project.py, on a book that keeps exercises in the bank", case_fetch_project),
    ("the exercises' cache, as the unpacker in its sandbox sees it", case_cache_shown),
    ("a book unpacked by hand, in its sandbox", case_by_hand_in_sandbox),
    ("a named pipe where a file is read", case_not_a_file),
    ("the bank's TeX, in LaTeX's forms", case_texforms),
    ("the bank's decorative pictures, as the pages show them",
     case_decorative),
    ("Organic Chemistry's problems and pages", case_organic),
    ("a book in Polish", case_polish),
    ("a book in Spanish", case_spanish),
    ("cookbook's Spanish words", case_spanish_strings),
    ("cookbook's Polish words", case_polish_strings),
    ("a chapter's review, a group of its own", case_review),
    ("a nursing book's references, gathered by chapter", case_references),
    ("a math book, baked as College Algebra is", case_precalculus),
    ("a worked example's steps in a table, a layout table", case_step_tables),
    ("a worked example's steps written as one formula, a layout table",
     case_formula_steps),
    ("a grid of key terms, a corequisite book's steps, Key Equations, a box of "
     "one cell, a form, pictures, and a matching exercise, layout tables, and "
     "summaries that read a table out", case_layout_kinds),
    ("an inquiry organizer's key and plan", case_organizers),
    ("an unpacker stopped halfway", case_stopped),
    ("a table baking leaves outside its container", case_unwrapped),
    ("which summaries read their tables out", case_read_out),
    ("the collation", case_collation),
    ("baking's steps, one at a time", case_steps),
    ("a note's heading, from baking's markup", case_note_headings),
    ("the Symbol font's characters, in an attribute too", case_symbol_font),
    ("cookbook's own sample books", case_cookbook),
    ("converting an unpacked book", case_convert),
]


# Started first, so that none is waited on alone at the end.
SLOW = {"one book of a repository of several, fetched by its address",
        "a repository's only book, named or not"}


def run_cases(cases):
    """The cases one after another, here: how many checks failed."""
    work = tempfile.mkdtemp(prefix="cnx-tests-")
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
    try:
        import lxml  # noqa: F401
    except ImportError:
        print("skip  unpack-cnx.py needs lxml")
        return 0
    failed, _ = parallel.suite(__file__, CASES, run_cases,
                               "Check unpack-cnx.py on books written in CNXML.",
                               first=SLOW)
    print(f"\n{failed} check(s) failed" if failed
          else "\nall CNX checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

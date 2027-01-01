#!/usr/bin/env python3
"""
run-slides-tests.py -- PowerPoint decks: reading one, checking it, writing
a person's decisions into a copy, converting it, and a run of convert.py
over a folder of them.

    python3 tests/run-slides-tests.py

Builds small decks as PresentationML with the standard library, so every
shape a check or a decision is about is there on purpose, and reads back
what the code wrote. A slides run of PowerPoint decks needs no Pandoc,
and runs here without one on the PATH too; the case of a deck beside a
book's pages, whose book needs Pandoc 3.9 or later, and the cases that
convert a deck skip without it, a deck rebuilt on a template and the
round trip without 3.10.1, a deck's PDF without LuaLaTeX,
ltx-talk, or the packages the deck loads too, the reading of its
slides without pikepdf, and an ODP saved as PowerPoint by LibreOffice
itself without LibreOffice or Pandoc (the other cases of decks in other
formats save through a stand-in for LibreOffice). The rest needs nothing
but the standard library, and PyYAML where it runs convert.py.

A deck converted is held to a round trip: to Markdown, back to
PowerPoint through a Markdown deck's pptx target, and compared with
what it was, slide by slide (lib/deckcompare.py), the comparison shown
to see each kind of change and to match what the trip changes by design.

WHY THESE EXIST

A deck is remediated by editing its XML as text, so that nothing a
person or PowerPoint wrote is lost to a parser's idea of the file. Every
edit is therefore a pattern that has to find exactly its element and
nothing else, in Choice and Fallback alike, and leave every other byte
where it was; and every decision is found again by a key a person copied
from a report into a sidecar. Each of those is pinned here, with the
checks that say what a deck still needs, since a check that never fires
and an edit that quietly lands nowhere look the same from outside.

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
import csv
import hashlib
import html
import io
import json
import os
import random
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
import zlib
from xml.etree import ElementTree as ET

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, HERE)
import deckrun  # noqa: E402
from checkprint import RAISED, print  # noqa: A004,E402
import laidout  # noqa: E402
import parallel  # noqa: E402
import players  # noqa: E402
import pptxcheck  # noqa: E402
import pptxfonts  # noqa: E402
import pptxorder  # noqa: E402
import pptxparse  # noqa: E402
import pptxsource  # noqa: E402
import pptxtarget  # noqa: E402
import pptxremediate as rem  # noqa: E402
import pptxtitle  # noqa: E402

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
MC = ('xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
      'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
EMU = 914400


# ---------------------------------------------------------------------------
# Building decks
# ---------------------------------------------------------------------------

def png(red, green, blue):
    """A one-pixel PNG of a color, so each color is an image of its own."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes([0, red, green, blue])))
            + chunk(b"IEND", b""))


RED, GREEN, BLUE = png(200, 0, 0), png(0, 200, 0), png(0, 0, 200)


def esc(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def nv(tag, shape_id, name, descr=None, decorative=False, ph=None, extra=""):
    """A shape's non-visual properties: its id, name, description, and
    decorative mark, and its placeholder."""
    attrs = ' descr="%s"' % esc(descr) if descr is not None else ""
    inner = ""
    if decorative:
        inner = ('<a:extLst><a:ext uri="{C183D7F6-B498-43B3-948B-1728B52AA6E4}">'
                 '<adec:decorative xmlns:adec="http://schemas.microsoft.com/office/drawing/'
                 '2017/decorative" val="1"/></a:ext></a:extLst>')
    cnvpr = ('<p:cNvPr id="%s" name="%s"%s>%s</p:cNvPr>' % (shape_id, esc(name), attrs, inner)
             if inner else '<p:cNvPr id="%s" name="%s"%s/>' % (shape_id, esc(name), attrs))
    kind = {"sp": "p:cNvSpPr", "pic": "p:cNvPicPr", "graphicFrame": "p:cNvGraphicFramePr",
            "grpSp": "p:cNvGrpSpPr", "cxnSp": "p:cNvCxnSpPr"}[tag]
    nvpr = "<p:nvPr>%s%s</p:nvPr>" % (ph or "", extra)
    return "<p:nv%sPr>%s<%s/>%s</p:nv%sPr>" % (tag[0].upper() + tag[1:], cnvpr, kind, nvpr,
                                               tag[0].upper() + tag[1:])


def xfrm(x, y, cx, cy, tag="a:xfrm"):
    return '<%s><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></%s>' % (tag, x, y, cx, cy, tag)


def body(paragraphs, lang=None, link=None):
    """A text body: each paragraph a run, the first linked when link is a
    relationship id."""
    out = []
    lang_attr = ' lang="%s"' % lang if lang else ""
    for i, text in enumerate(paragraphs):
        if link and i == 0:
            rpr = '<a:rPr%s><a:hlinkClick r:id="%s"/></a:rPr>' % (lang_attr, link)
        else:
            rpr = "<a:rPr%s/>" % lang_attr if lang else ""
        out.append("<a:p><a:r>%s<a:t>%s</a:t></a:r></a:p>" % (rpr, esc(text)))
    return "<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody>" % ("".join(out) or "<a:p/>")


def title(shape_id, text, ph_type="title", box=None, lang=None):
    """A title placeholder, placed by the layout unless box says."""
    sppr = "<p:spPr>%s</p:spPr>" % xfrm(*box) if box else "<p:spPr/>"
    return ("<p:sp>%s%s%s</p:sp>"
            % (nv("sp", shape_id, "Title %s" % shape_id, ph='<p:ph type="%s"/>' % ph_type),
               sppr, body([text] if text else [], lang)))


def content(shape_id, paragraphs, box=None, lang=None):
    """The layout's content placeholder (idx 1)."""
    sppr = "<p:spPr>%s</p:spPr>" % xfrm(*box) if box else "<p:spPr/>"
    return ("<p:sp>%s%s%s</p:sp>"
            % (nv("sp", shape_id, "Content Placeholder %s" % shape_id, ph='<p:ph idx="1"/>'),
               sppr, body(paragraphs, lang)))


def textbox(shape_id, name, paragraphs, box, link=None, lang=None):
    return ("<p:sp>%s<p:spPr>%s<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>%s</p:sp>"
            % (nv("sp", shape_id, name), xfrm(*box), body(paragraphs, lang, link)))


def painted(xml, color="DDDDDD"):
    """A shape's XML with a solid fill of its own after its geometry, so
    that it paints its whole box, as a shape PowerPoint draws does."""
    return re.sub(r"(</a:prstGeom>|</a:custGeom>)",
                  lambda m: m.group(1) + '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % color,
                  xml, count=1)


def rect(shape_id, name, box, descr=None, decorative=False):
    """A shape with no text, filled."""
    return painted("<p:sp>%s<p:spPr>%s<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>"
                   "</p:sp>" % (nv("sp", shape_id, name, descr, decorative), xfrm(*box)))


def line(shape_id, box):
    return ("<p:cxnSp>%s<p:spPr>%s<a:prstGeom prst=\"line\"><a:avLst/></a:prstGeom></p:spPr>"
            "</p:cxnSp>" % (nv("cxnSp", shape_id, "Straight Connector %s" % shape_id), xfrm(*box)))


def pic(shape_id, rid, box, descr=None, decorative=False, name=None, extra=""):
    return ("<p:pic>%s<p:blipFill><a:blip r:embed=\"%s\"/><a:stretch><a:fillRect/></a:stretch>"
            "</p:blipFill><p:spPr>%s<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>"
            "</p:pic>" % (nv("pic", shape_id, name or "Picture %s" % shape_id, descr, decorative,
                             extra=extra), rid, xfrm(*box)))


def video(shape_id, rid, box):
    return ("<p:pic>%s<p:blipFill><a:blip r:embed=\"%s\"/></p:blipFill><p:spPr>%s</p:spPr>"
            "</p:pic>" % (nv("pic", shape_id, "Video %s" % shape_id, "A talk",
                             extra='<a:videoFile r:link="%s"/>' % rid), rid, xfrm(*box)))


TRACK_REL = "http://schemas.microsoft.com/office/2017/04/relationships/track"
VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:04.000\nWelcome to the talk.\n"


def captioned(shape_id, rid, box, tracks=(), audio=False):
    """A video, or audio, whose media extension lists caption tracks as
    PowerPoint's Insert Captions writes them, each embedding a part by
    relationship (add_tracks)."""
    listed = "".join('<p173:track id="{%08d-6AC2-3BD8-4686-DAC71591EB65}" label="Captions" '
                     'lang="en" r:embed="%s"/>' % (i, track) for i, track in enumerate(tracks))
    ext = ('<p:extLst><p:ext uri="{DAA4B4D4-6D71-4841-9C94-3DE7FCFB9230}"><p14:media xmlns:p14='
           '"http://schemas.microsoft.com/office/powerpoint/2010/main" r:embed="%s"><p14:extLst>'
           '<p:ext uri="{3AFAAA56-56D3-431D-BCD4-E75A35582382}"><p173:tracksInfo xmlns:p173='
           '"http://schemas.microsoft.com/office/powerpoint/2017/3/main" displayLoc="media">'
           '<p173:trackLst>%s</p173:trackLst></p173:tracksInfo></p:ext></p14:extLst></p14:media>'
           '</p:ext></p:extLst>' % (rid, listed)) if tracks else ""
    media = '<a:%s r:link="%s"/>' % ("audioFile" if audio else "videoFile", rid)
    return ("<p:pic>%s<p:blipFill><a:blip r:embed=\"%s\"/></p:blipFill><p:spPr>%s</p:spPr>"
            "</p:pic>" % (nv("pic", shape_id, "Media %s" % shape_id, "A talk", extra=media + ext),
                          rid, xfrm(*box)))


def add_tracks(path, tracks):
    """The deck at path with each slide's track relationships added,
    {slide number: [(id, part, its text or None, type)]}, a part with no
    text left out of the file."""
    with zipfile.ZipFile(path) as z:
        members = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members:
            number = re.match(r"ppt/slides/_rels/slide(\d+)\.xml\.rels$", name)
            if number and int(number.group(1)) in tracks:
                added = "".join('<Relationship Id="%s" Type="%s" Target="../media/%s"/>'
                                % (rid, kind, os.path.basename(part))
                                for rid, part, _, kind in tracks[int(number.group(1))])
                data = data.decode("utf-8").replace("</Relationships>",
                                                    added + "</Relationships>").encode("utf-8")
            z.writestr(name, data)
        for entries in tracks.values():
            for _, part, text, _ in entries:
                if text is not None:
                    z.writestr(part, text.encode("utf-8"))
    return path


def group(shape_id, children, box, descr=None, decorative=False):
    x, y, cx, cy = box
    return ('<p:grpSp>%s<p:grpSpPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="%d" cy="%d"/></a:xfrm></p:grpSpPr>%s</p:grpSp>'
            % (nv("grpSp", shape_id, "Group %s" % shape_id, descr, decorative), x, y, cx, cy,
               cx * 2, cy * 2, "".join(children)))


def cell(text, bold=False, attrs=""):
    rpr = '<a:rPr b="1"/>' if bold else ""
    return ("<a:tc%s><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r>%s<a:t>%s</a:t></a:r></a:p>"
            "</a:txBody><a:tcPr/></a:tc>" % (attrs, rpr, esc(text)) if text is not None else
            "<a:tc%s><a:txBody><a:bodyPr/><a:lstStyle/><a:p/></a:txBody><a:tcPr/></a:tc>" % attrs)


def table(shape_id, rows, box, first_row=False, first_col=False, cells=None):
    """A table; cells, if given, are a row's <a:tc> elements as written."""
    flags = "".join([' firstRow="1"' if first_row else "", ' firstCol="1"' if first_col else ""])
    width = max(len(r) for r in rows)
    grid = "".join('<a:gridCol w="%d"/>' % (box[2] // width) for _ in range(width))
    body_rows = "".join('<a:tr h="370840">%s</a:tr>' % ("".join(cells[i]) if cells and i in cells
                                                        else "".join(cell(t) for t in row))
                        for i, row in enumerate(rows))
    return ('<p:graphicFrame>%s%s<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/'
            'drawingml/2006/table"><a:tbl><a:tblPr%s/><a:tblGrid>%s</a:tblGrid>%s</a:tbl>'
            '</a:graphicData></a:graphic></p:graphicFrame>'
            % (nv("graphicFrame", shape_id, "Table %s" % shape_id), xfrm(*box, tag="p:xfrm"),
               flags, grid, body_rows))


def chart(shape_id, rid, box, descr=None):
    return ('<p:graphicFrame>%s%s<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/'
            'drawingml/2006/chart"><c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/'
            '2006/chart" r:id="%s"/></a:graphicData></a:graphic></p:graphicFrame>'
            % (nv("graphicFrame", shape_id, "Chart %s" % shape_id, descr),
               xfrm(*box, tag="p:xfrm"), rid))


def alternate(choice, fallback):
    return ('<mc:AlternateContent %s><mc:Choice Requires="p14">%s</mc:Choice>'
            '<mc:Fallback>%s</mc:Fallback></mc:AlternateContent>' % (MC, choice, fallback))


def slide_xml(shapes, hidden=False):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sld %s%s><p:cSld>'
            '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            '</p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>%s</p:spTree>'
            '</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
            % (NS, ' show="0"' if hidden else "", "".join(shapes)))


def rels(entries):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns='
            '"http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'
            % "".join('<Relationship Id="%s" Type="%s%s" Target="%s"%s/>'
                      % (rid, REL, kind, esc(target), ' TargetMode="External"' if external else "")
                      for rid, kind, target, external in entries))


TITLE_BOX = (457200, 274320, 8229600, 1143000)
BODY_BOX = (457200, 1600200, 8229600, 4525963)


def layout_xml():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sldLayout %s type="obj">'
            '<p:cSld name="Title and Content"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>%s%s</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
            % (NS, title(2, "", box=TITLE_BOX), content(3, [], box=BODY_BOX)))


def master_xml(logo=False, styles_lang=None):
    lang = ' lang="%s"' % styles_lang if styles_lang else ""
    level = '<a:lvl1pPr><a:defRPr sz="2800"%s/></a:lvl1pPr>' % lang
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sldMaster %s><p:cSld>'
            '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            '</p:nvGrpSpPr><p:grpSpPr/>%s%s</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" '
            'bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
            'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
            'folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
            '</p:sldLayoutIdLst><p:txStyles><p:titleStyle>%s</p:titleStyle><p:bodyStyle>%s'
            '</p:bodyStyle><p:otherStyle><a:defPPr><a:defRPr%s/></a:defPPr>%s</p:otherStyle>'
            '</p:txStyles></p:sldMaster>'
            % (NS, title(2, "", box=TITLE_BOX),
               pic(7, "rId2", (8229600, 6172200, 457200, 457200), name="Logo") if logo else "",
               level, level, lang, level))


def presentation_xml(count, default_lang="en-US", sections=None, style=True):
    ids = "".join('<p:sldId id="%d" r:id="rId%d"/>' % (256 + i, 2 + i) for i in range(count))
    lang = ' lang="%s"' % default_lang if default_lang else ""
    styles = ('<p:defaultTextStyle><a:defPPr><a:defRPr%s/></a:defPPr><a:lvl1pPr>'
              '<a:defRPr sz="1800"/></a:lvl1pPr></p:defaultTextStyle>' % lang) if style else ""
    ext = ""
    if sections:
        ext = ('<p:extLst><p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"><p14:sectionLst %s>'
               % MC + "".join('<p14:section name="%s" id="{00000000-0000-0000-0000-00000000000%d}">'
                              '<p14:sldIdLst>%s</p14:sldIdLst></p14:section>'
                              % (esc(name), n, "".join('<p14:sldId id="%d"/>' % (256 + i)
                                                       for i in members))
                              for n, (name, members) in enumerate(sections))
               + '</p14:sectionLst></p:ext></p:extLst>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:presentation %s>'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            '<p:sldIdLst>%s</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/>'
            '<p:notesSz cx="6858000" cy="9144000"/>%s%s</p:presentation>'
            % (NS, ids, styles, ext))


def core_xml(core_title):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">%s<dc:creator>Test</dc:creator>'
            '</cp:coreProperties>' % ("<dc:title>%s</dc:title>" % esc(core_title)
                                      if core_title else "<dc:title></dc:title>"))


def notes_xml(text):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:notes %s><p:cSld>'
            '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            '</p:nvGrpSpPr><p:grpSpPr/><p:sp>%s<p:spPr/>%s</p:sp></p:spTree></p:cSld></p:notes>'
            % (NS, nv("sp", 3, "Notes Placeholder 2", ph='<p:ph type="body" idx="1"/>'),
               body([text])))


def deck(path, slides, default_lang="en-US", core_title="A Deck", sections=None, logo=False,
         style=True, styles_lang=None, layout=None, master=None, notes_master=None):
    """A deck: each slide a dict of shapes, and its images, links, charts,
    notes and their links, and whether it's hidden, by relationship id.
    layout and master:
    the XML of its one layout and its master, when not the usual ones;
    notes_master, the XML of a notes master its notes slides have."""
    types = ['<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
             'relationships+xml"/>', '<Default Extension="xml" ContentType="application/xml"/>',
             '<Default Extension="png" ContentType="image/png"/>',
             '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.'
             'openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
             '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/'
             'vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
             '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/'
             'vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
             '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-'
             'package.core-properties+xml"/>']
    parts = [("_rels/.rels", rels([("rId1", "officeDocument", "ppt/presentation.xml", False),
                                   ("rId2", "metadata/core-properties", "docProps/core.xml",
                                    False)]).replace(REL + "metadata/core-properties",
                                                     "http://schemas.openxmlformats.org/package/"
                                                     "2006/relationships/metadata/"
                                                     "core-properties")),
             ("docProps/core.xml", core_xml(core_title)),
             ("ppt/presentation.xml", presentation_xml(len(slides), default_lang, sections,
                                                       style)),
             ("ppt/_rels/presentation.xml.rels",
              rels([("rId1", "slideMaster", "slideMasters/slideMaster1.xml", False)]
                   + [("rId%d" % (2 + i), "slide", "slides/slide%d.xml" % (i + 1), False)
                      for i in range(len(slides))])),
             ("ppt/slideMasters/slideMaster1.xml", master or master_xml(logo, styles_lang)),
             ("ppt/slideMasters/_rels/slideMaster1.xml.rels",
              rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml", False)]
                   + ([("rId2", "image", "../media/logo.png", False)] if logo else []))),
             ("ppt/slideLayouts/slideLayout1.xml", layout or layout_xml()),
             ("ppt/slideLayouts/_rels/slideLayout1.xml.rels",
              rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml", False)]))]
    if logo:
        parts.append(("ppt/media/logo.png", BLUE))
    if notes_master:
        parts.append(("ppt/notesMasters/notesMaster1.xml", notes_master))
        types.append('<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="'
                     'application/vnd.openxmlformats-officedocument.presentationml.'
                     'notesMaster+xml"/>')
    for number, spec in enumerate(slides, 1):
        entries = [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml", False)]
        for rid, data in sorted(spec.get("images", {}).items()):
            name = "ppt/media/s%d-%s.png" % (number, rid)
            parts.append((name, data))
            entries.append((rid, "image", "../media/" + os.path.basename(name), False))
        for rid, url in sorted(spec.get("links", {}).items()):
            entries.append((rid, "hyperlink", url, True))
        for rid, target in sorted(spec.get("slide_links", {}).items()):
            entries.append((rid, "slide", "slide%d.xml" % target, False))
        for rid in sorted(spec.get("charts", ())):
            name = "ppt/charts/chart%d%s.xml" % (number, rid)
            parts.append((name, '<?xml version="1.0"?><c:chartSpace xmlns:c="http://schemas.'
                                'openxmlformats.org/drawingml/2006/chart"/>'))
            entries.append((rid, "chart", "../charts/" + os.path.basename(name), False))
        for rid in sorted(spec.get("videos", ())):
            entries.append((rid, "video", "https://example.org/talk.mp4", True))
        if spec.get("notes"):
            # The notes' text, or their slide's XML whole.
            parts.append(("ppt/notesSlides/notesSlide%d.xml" % number,
                          spec["notes"] if spec["notes"].startswith("<?xml")
                          else notes_xml(spec["notes"])))
            entries.append(("rId99", "notesSlide", "../notesSlides/notesSlide%d.xml" % number,
                            False))
            if notes_master or spec.get("notes_links"):
                parts.append(("ppt/notesSlides/_rels/notesSlide%d.xml.rels" % number,
                              rels(([("rId1", "notesMaster", "../notesMasters/notesMaster1.xml",
                                      False)] if notes_master else [])
                                   + [(rid, "hyperlink", url, True) for rid, url
                                      in sorted(spec.get("notes_links", {}).items())])))
            types.append('<Override PartName="/ppt/notesSlides/notesSlide%d.xml" ContentType="'
                         'application/vnd.openxmlformats-officedocument.presentationml.'
                         'notesSlide+xml"/>' % number)
        parts.append(("ppt/slides/slide%d.xml" % number,
                      slide_xml(spec.get("shapes", []), spec.get("hidden", False))))
        parts.append(("ppt/slides/_rels/slide%d.xml.rels" % number, rels(entries)))
        types.append('<Override PartName="/ppt/slides/slide%d.xml" ContentType="application/vnd.'
                     'openxmlformats-officedocument.presentationml.slide+xml"/>' % number)
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns='
                     '"http://schemas.openxmlformats.org/package/2006/content-types">%s</Types>'
                     % "".join(types))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        for name, data in parts:
            z.writestr(name, data)
    return path


def put_python(tools):
    """A python3 in tools that runs this Python. A script, not a link: a
    virtual environment's Python run through a link outside the
    environment starts without the environment's packages."""
    path = os.path.join(tools, "python3")
    with open(path, "w") as fh:
        fh.write("#!/bin/sh\nexec %s \"$@\"\n" % shlex.quote(sys.executable))
    os.chmod(path, 0o755)


def read_part(path, part):
    with zipfile.ZipFile(path) as z:
        return z.read(part).decode("utf-8")


def read_part_bytes(path, part):
    with zipfile.ZipFile(path) as z:
        return z.read(part)


def checks_of(found):
    return sorted({f.check for f in found})


def utf16(path, part):
    """A deck with one part rewritten in UTF-16, its byte-order mark first,
    as OPC allows."""
    with zipfile.ZipFile(path) as z:
        members = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in members:
            if info.filename == part:
                data = data.decode("utf-8").replace('encoding="UTF-8"', 'encoding="UTF-16"', 1)
                data = data.encode("utf-16-le")
                data = b"\xff\xfe" + data
            z.writestr(info, data)
    return path


# ---------------------------------------------------------------------------
# The decks the checks are about
# ---------------------------------------------------------------------------

def clean_deck(path):
    """A deck with nothing to report: titles, described pictures, a table
    with its header row, a language, and a title in its properties."""
    return deck(path, [
        {"shapes": [title(2, "The Course", "ctrTitle", box=TITLE_BOX),
                    content(3, ["Week one"])]},
        {"shapes": [title(2, "Supply"), content(3, ["Prices rise", "Quantities fall"]),
                    pic(4, "rId2", (7000000, 2000000, 2000000, 2000000), "A supply curve")],
         "images": {"rId2": RED}},
        {"shapes": [title(2, "Prices"),
                    table(4, [["Good", "Price"], ["Bread", "2"]], (457200, 1600200, 6000000, 800000),
                          first_row=True)]},
    ], sections=[("Introduction", [0]), ("Markets", [1, 2])])


def messy_deck(path):
    """A deck with one of each problem, each on a slide of its own."""
    loose = [rect(10 + i, "Rectangle %d" % i, (300000 * i, 3000000, 200000, 200000))
             for i in range(5)] + [line(20 + i, (300000 * i, 3500000, 200000, 0)) for i in range(3)]
    return deck(path, [
        # 1: no title at all, a picture with no alt text
        {"shapes": [pic(4, "rId2", (457200, 1600200, 2000000, 2000000))], "images": {"rId2": RED}},
        # 2: an empty title placeholder; a chart with no alt text
        {"shapes": [title(2, ""), chart(5, "rId3", (457200, 1600200, 4000000, 3000000))],
         "charts": ["rId3"]},
        # 3: a table without its header row, with merged cells
        {"shapes": [title(2, "Costs"), table(4, [["Cost", "Amount", ""], ["Fixed", "10", "x"]],
                                             (457200, 1600200, 6000000, 800000),
                                             cells={0: [cell("Cost"), cell("Amount", attrs=' gridSpan="2"'),
                                                        cell(None, attrs=' hMerge="1"')]})]},
        # 4: the title read last, below the text it heads
        {"shapes": [textbox(4, "TextBox 3", ["Read first"], (457200, 1600200, 4000000, 600000)),
                    title(2, "Costs")]},
        # 5: a video, a group with no alt text holding a picture with none
        {"shapes": [title(2, "Media"), video(4, "rId5", (457200, 1600200, 3000000, 2000000)),
                    group(6, [rect(7, "Rectangle 6", (0, 0, 100000, 100000)),
                              pic(8, "rId2", (200000, 0, 100000, 100000))],
                          (5000000, 1600200, 2000000, 2000000))],
         "images": {"rId2": GREEN}, "videos": ["rId5"]},
        # 6: alt text that says nothing, in five ways, and some too long
        {"shapes": [title(2, "Words"),
                    pic(4, "rId2", (0, 1600200, 900000, 900000), "IMG_2041.JPG"),
                    pic(5, "rId3", (1000000, 1600200, 900000, 900000), "..."),
                    pic(6, "rId4", (2000000, 1600200, 900000, 900000), "Image"),
                    pic(7, "rId5", (3000000, 1600200, 900000, 900000), "j0309720"),
                    pic(8, "rId6", (4000000, 1600200, 900000, 900000),
                        "A close up of a logo\n\nDescription automatically generated"),
                    pic(9, "rId7", (5000000, 1600200, 900000, 900000), "x" * 130),
                    pic(10, "rId8", (6000000, 1600200, 900000, 900000), "Picture 9")],
         "images": {"rId2": png(1, 1, 1), "rId3": png(2, 2, 2), "rId4": png(3, 3, 3),
                    "rId5": png(4, 4, 4), "rId6": png(5, 5, 5), "rId7": png(6, 6, 6),
                    "rId8": png(7, 7, 7)}},
        # 7: decorative with a description; a hidden slide; a bare link;
        # columns laid out with tabs
        {"shapes": [title(2, "Words"),
                    pic(4, "rId2", (0, 1600200, 900000, 900000), "A flourish", decorative=True),
                    textbox(5, "TextBox 4", ["https://example.org/"], (0, 3000000, 4000000, 400000),
                            link="rId3"),
                    textbox(6, "TextBox 5", ["Good\tPrice\tTax", "Bread\t2\t0"],
                            (5000000, 3000000, 4000000, 800000))],
         "images": {"rId2": png(9, 9, 9)}, "links": {"rId3": "https://example.org"},
         "hidden": True},
        # 8: a diagram drawn with loose shapes
        {"shapes": [title(2, "A diagram")] + loose},
    ], default_lang=None, core_title=None, sections=[("Default Section", [0, 1, 2]),
                                                    ("Part", [3, 4]), ("part", [5, 6, 7])],
        logo=True)


def case_parse(work):
    path = clean_deck(os.path.join(work, "clean.pptx"))
    d = pptxparse.read(path)
    yield "a centered title is a title, and each slide's is read", \
        [s.title for s in d.slides] == ["The Course", "Supply", "Prices"], [s.title for s in d.slides]
    placed = d.slides[1].shapes[0].box
    yield "a placeholder with no position of its own takes its layout's", \
        placed is not None and (placed.x, placed.y) == TITLE_BOX[:2], placed
    yield "the slide size, sections, default language, and core title are read", \
        (d.width, d.height) == (12192000, 6858000) and d.default_language == "en-US" \
        and d.core_title == "A Deck" and [n for n, _ in d.sections] == ["Introduction", "Markets"], \
        (d.width, d.default_language, d.core_title, d.sections)
    tbl = d.slides[2].shapes[1].table
    yield "a table's cells and its header row are read", \
        tbl is not None and tbl.rows == [["Good", "Price"], ["Bread", "2"]] and tbl.first_row \
        and not tbl.first_col and not tbl.merged, tbl and tbl.rows
    # The same picture twice, in a group whose children are placed through
    # it, and in mc:AlternateContent, read from the Choice.
    other = deck(os.path.join(work, "other.pptx"), [
        {"shapes": [title(2, "One"), group(4, [pic(5, "rId2", (1000, 2000, 400, 400))],
                                           (100000, 200000, 1000, 1000))],
         "images": {"rId2": RED}},
        {"shapes": [title(2, "Two"), alternate(pic(4, "rId2", (0, 0, 10, 10), "Choice"),
                                               pic(4, "rId2", (0, 0, 10, 10), "Fallback"))],
         "images": {"rId2": RED}, "notes": "Say this aloud.", "hidden": True},
    ])
    d = pptxparse.read(other)
    child = d.slides[0].shapes[1].children[0]
    yield "a group's child is placed through the group's transform", \
        child.box is not None and (child.box.x, child.box.y, child.box.cx) == (100500, 201000, 200), \
        child.box
    pictures = [s for _slide, s in d.pictures()]
    yield "one image in two parts is one picture by its content, read once from AlternateContent", \
        len(pictures) == 2 and len({p.image[1] for p in pictures}) == 1 \
        and pictures[1].alternate and pictures[1].descr == "Choice" and len(d.images) == 1, \
        [(p.image, p.descr) for p in pictures]
    yield "speaker notes and a hidden slide are read", \
        d.slides[1].notes == "Say this aloud." and d.slides[1].hidden and not d.slides[0].hidden, \
        (d.slides[1].notes, d.slides[1].hidden)


def case_check(work):
    found = pptxcheck.check(pptxparse.read(clean_deck(os.path.join(work, "clean.pptx"))))
    yield "a clean deck has nothing to report", not found, [(f.check, f.where) for f in found]
    found = pptxcheck.check(pptxparse.read(messy_deck(os.path.join(work, "messy.pptx"))))
    by = {}
    for f in found:
        by.setdefault(f.check, []).append(f)
    expected = {
        "pptx-slide-no-title": 2, "pptx-object-no-alt": 3, "pptx-table-no-header": 1,
        "pptx-merged-cells": 1, "pptx-reading-order": 1, "pptx-media-no-captions": 1,
        "pptx-shape-no-alt": 1, "pptx-alt-is-file-name": 1, "pptx-alt-placeholder": 4,
        "pptx-alt-auto-generated": 1, "pptx-alt-too-long": 1, "pptx-decorative-with-alt": 1,
        "pptx-hidden-slide": 1, "pptx-link-bare-url": 1, "pptx-tab-table": 1,
        "pptx-drawn-diagram": 1, "pptx-duplicate-title": 2, "pptx-section-default-name": 1,
        "pptx-duplicate-section": 1, "pptx-no-language": 1, "pptx-no-core-title": 1,
        "pptx-master-image-no-alt": 1,
    }
    counts = {k: len(v) for k, v in by.items()}
    for check, n in sorted(expected.items()):
        yield "%s: found %d time(s) in the messy deck" % (check, n), counts.get(check) == n, \
            [(f.where, f.detail) for f in by.get(check, [])]
    yield "and nothing else", set(counts) == set(expected), sorted(set(counts) ^ set(expected))
    # Each finding names its kind and the checks' own meaning.
    yield "every finding is a source-pptx finding with a known check", \
        all(f.kind == "source-pptx" and f.severity in ("error", "warning", "note") for f in found), ""
    # The group's rectangle is the group's to describe; its picture isn't.
    wheres = [f.where for f in by.get("pptx-object-no-alt", [])]
    yield "a picture inside an undescribed group still needs its own alt text", \
        "slide 5, Picture 8" in wheres and not any("Rectangle 6" in w for w in
                                                   [f.where for f in found]), wheres
    # A pattern of the project's own, plain or a regular expression.
    rules = pptxcheck.placeholder_rules(["slide image", "re:fig\\. ?\\d+"])
    yield "images.alt_placeholders: a phrase and a re: pattern say nothing too", \
        pptxcheck.alt_problem("Slide Image.", rules=rules)[0] == "pptx-alt-placeholder" \
        and pptxcheck.alt_problem("Fig. 12", rules=rules)[0] == "pptx-alt-placeholder" \
        and pptxcheck.alt_problem("A figure of twelve bars", rules=rules) is None, ""
    yield "the length limit is the project's", \
        pptxcheck.alt_problem("y" * 50, limit=40)[0] == "pptx-alt-too-long" \
        and pptxcheck.alt_problem("y" * 50, limit=60) is None, ""
    yield "a decorative group quiets its pieces", not list(pptxcheck.alt_items(
        pptxparse.read(deck(os.path.join(work, "quiet.pptx"), [
            {"shapes": [title(2, "Q"), group(4, [pic(5, "rId2", (0, 0, 10, 10)),
                                                 rect(6, "Rectangle 5", (20, 0, 10, 10))],
                                             (0, 1600200, 100, 100), decorative=True)],
             "images": {"rId2": RED}}])).slides[0])), ""


def case_captions(work):
    """A video's or audio's captions, as PowerPoint's Insert Captions keeps
    them: a track list in the media's extension, each track a WebVTT part.
    A track with a cue is captions; one whose part is missing, empty, of
    another kind, or not WebVTT isn't."""
    box = (457200, 1600200, 3000000, 2000000)
    right = (4000000, 1600200, 3000000, 2000000)
    path = deck(os.path.join(work, "captions.pptx"), [
        {"shapes": [title(2, "Captioned"), captioned(4, "rId5", box, ["rId6"])],
         "videos": ["rId5"]},
        {"shapes": [title(2, "Empty track"), captioned(4, "rId5", box, ["rId6"])],
         "videos": ["rId5"]},
        {"shapes": [title(2, "Missing track"), captioned(4, "rId5", box, ["rId6"])],
         "videos": ["rId5"]},
        {"shapes": [title(2, "Audio"), captioned(4, "rId5", box, ["rId6"], audio=True)],
         "videos": ["rId5"]},
        {"shapes": [title(2, "Plain"), captioned(4, "rId5", box)], "videos": ["rId5"]},
        {"shapes": [title(2, "Not captions"), captioned(4, "rId5", box, ["rId6"]),
                    captioned(5, "rId5", right, ["rId7"])], "videos": ["rId5"]},
        {"shapes": [title(2, "Marked"), captioned(4, "rId5", box, ["rId6"])],
         "videos": ["rId5"]}])
    add_tracks(path, {
        1: [("rId6", "ppt/media/track1.vtt", VTT, TRACK_REL)],
        2: [("rId6", "ppt/media/track2.vtt", "WEBVTT\n\n", TRACK_REL)],
        3: [("rId6", "ppt/media/track3.vtt", None, TRACK_REL)],
        4: [("rId6", "ppt/media/track4.vtt", VTT, TRACK_REL)],
        6: [("rId6", "ppt/media/track6.vtt", VTT, REL + "image"),
            ("rId7", "ppt/media/track6.srt", "1\n00:00:01,000 --> 00:00:04,000\nWelcome.\n",
             TRACK_REL)],
        7: [("rId6", "ppt/media/track7.vtt", "\ufeff" + VTT, TRACK_REL)]})
    parsed = pptxparse.read(path)
    media = {s.number: [shape for shape in s.all_shapes() if shape.media] for s in parsed.slides}
    found = [(f.where, f.detail) for f in pptxcheck.check(parsed)
             if f.check == "pptx-media-no-captions"]
    yield "a caption track is read: its part, label, language, and cues", \
        media[1][0].tracks == [("ppt/media/track1.vtt", "Captions", "en", 1)] \
        and media[3][0].tracks == [("ppt/media/track3.vtt", "Captions", "en", None)] \
        and media[5][0].tracks == [], [m[0].tracks for m in media.values() if m]
    yield "a video or audio with captions isn't reported, a byte-order mark before WebVTT's " \
        "signature allowed", not any(w.startswith(("slide 1,", "slide 4,", "slide 7,"))
                                    for w, _ in found) and media[4][0].media == "audio", found
    yield "one whose track is empty, missing, of another kind, or not WebVTT is reported, " \
        "and one with no track as before", sorted(found) == [
            ("slide 2, Media 4", "video, whose caption track holds no captions"),
            ("slide 3, Media 4", "video, whose caption track holds no captions"),
            ("slide 5, Media 4", "video"),
            ("slide 6, Media 4", "video, whose caption track holds no captions"),
            ("slide 6, Media 5", "video, whose caption track holds no captions")], found


def remediated(work, name, source, alts=None, tables=None, titles=None, language=None,
               core_title=True):
    out = os.path.join(work, "out", name)
    counts = rem.remediate(source, out, alts, tables, titles, language, core_title)
    return out, counts


def case_remediate(work):
    path = messy_deck(os.path.join(work, "messy.pptx"))
    d = pptxparse.read(path)
    dname = rem.deck_name(path)

    def on(number, name, deck_=None):
        """The shape a slide has by that name, and the slide."""
        slide = (deck_ or d).slides[number - 1]
        return slide, next(s for s in slide.all_shapes() if s.name == name)

    red = on(1, "Picture 4")[1].image[1]
    chart_slide, chart_shape = on(2, "Chart 5")
    group_slide, group_shape = on(5, "Group 6")
    # The marker as a person types it, not as the sidecar reader gives it:
    # a decision is decorative either way.
    alts = {rem.image_key(red): "A red square",
            rem.object_key(dname, chart_slide, chart_shape): 'Costs "rise" <fast> & fall',
            rem.object_key(dname, group_slide, group_shape): "Decorative"}
    seven = [s for s in d.slides[6].all_shapes() if s.image][0]
    alts[rem.image_key(seven.image[1])] = "A flourish, described"
    logo = [s for _p, tops in d.masters for t in tops for s in t.walk() if s.image][0]
    alts[rem.image_key(logo.image[1])] = None          # decorative, everywhere
    table_shape = on(3, "Table 4")[1]
    tables = {table_shape.table.key(): "first-row"}
    titles = {rem.slide_key(dname, d.slides[0]): "Opening",
              rem.slide_key(dname, d.slides[1]): "A chart"}
    out, counts = remediated(work, "messy.pptx", path, alts, tables, titles, "en-GB")
    e = pptxparse.read(out)
    yield "the counts say what was written", \
        (counts["described"], counts["decorative"], counts["header_rows"], counts["titles"],
         counts["language"], counts["core_title"]) == (3, 2, 1, 2, 1, 1), counts
    yield "a picture gets its alt text by its image's content", \
        on(1, "Picture 4", e)[1].descr == "A red square", [s.descr for s in e.slides[0].all_shapes()]
    yield "a chart gets its alt text by its slide and shape, escaped and read back whole", \
        on(2, "Chart 5", e)[1].descr == 'Costs "rise" <fast> & fall', on(2, "Chart 5", e)[1].descr
    grouped = on(5, "Group 6", e)[1]
    yield "a group marked decorative is marked, with no description", \
        grouped.decorative and not grouped.descr, grouped.descr
    seven = [s for s in e.slides[6].all_shapes() if s.image][0]
    yield "a decorative shape given alt text loses the mark and gets the text", \
        seven.descr == "A flourish, described" and not seven.decorative, (seven.descr, seven.decorative)
    logo = [s for _p, tops in e.masters for t in tops for s in t.walk() if s.image][0]
    yield "a picture on the master is marked decorative once, for every slide", \
        logo.decorative and not logo.descr, (logo.descr, logo.decorative)
    tbl = on(3, "Table 4", e)[1].table
    yield "a table gets the header row the sidecar decides", tbl.first_row and not tbl.first_col, ""
    yield "an empty title placeholder takes the title and moves above the slide", \
        e.slides[1].title == "A chart" and e.slides[1].title_shape.box.y < 0, \
        (e.slides[1].title, e.slides[1].title_shape and e.slides[1].title_shape.box)
    first = e.slides[0].shapes[0]
    yield "a slide with no title placeholder gets one first in its tree, above the slide", \
        e.slides[0].title == "Opening" and first.is_title and first.box.y < 0, \
        (e.slides[0].title, first)
    pres = read_part(out, "ppt/presentation.xml")
    master = read_part(out, "ppt/slideMasters/slideMaster1.xml")
    slide6 = read_part(out, "ppt/slides/slide6.xml")
    yield "a deck with no default language gets the project's in its default text style", \
        e.default_language == "en-GB" and '<a:defPPr><a:defRPr lang="en-GB"/></a:defPPr>' in pres, \
        re.findall(r"<p:defaultTextStyle>.{0,120}", pres)
    yield "and in its master's text styles, the runs left as they were", \
        master.count('lang="en-GB"') == 4 and 'lang=' not in slide6, master.count('lang="en-GB"')
    yield "the file's properties take the first slide's title, when they have none", \
        e.core_title == "Opening", e.core_title
    found = pptxcheck.check(e, kind="pptx")
    fixed = {"pptx-slide-no-title", "pptx-table-no-header", "pptx-no-language",
             "pptx-no-core-title", "pptx-master-image-no-alt", "pptx-decorative-with-alt"}
    yield "the copy's check no longer finds what was decided", \
        not fixed & set(checks_of(found)), sorted(fixed & set(checks_of(found)))
    # What wasn't decided is as it was, byte for byte, in the same order.
    with zipfile.ZipFile(path) as a, zipfile.ZipFile(out) as b:
        names_a, names_b = [i.filename for i in a.infolist()], [i.filename for i in b.infolist()]
        changed = sorted(n for n in names_a if a.read(n) != b.read(n))
        parses = all(ET.fromstring(b.read(n)) is not None for n in changed)
    yield "every part keeps its place, and only the decided ones change", \
        names_a == names_b and changed == ["docProps/core.xml", "ppt/presentation.xml",
                                           "ppt/slideMasters/slideMaster1.xml",
                                           "ppt/slides/slide1.xml", "ppt/slides/slide2.xml",
                                           "ppt/slides/slide3.xml", "ppt/slides/slide5.xml",
                                           "ppt/slides/slide7.xml"], changed
    yield "every changed part is still well-formed XML", parses, ""


def case_remediate_more(work):
    # A picture in mc:AlternateContent is described in Choice and Fallback.
    path = deck(os.path.join(work, "alt.pptx"), [
        {"shapes": [title(2, "One"), alternate(pic(4, "rId2", (0, 0, 10, 10)),
                                               pic(4, "rId2", (0, 0, 10, 10)))],
         "images": {"rId2": RED}}])
    digest = pptxparse.read(path).slides[0].shapes[1].image[1]
    out, counts = remediated(work, "alt.pptx", path, {rem.image_key(digest): "A red square"})
    xml = read_part(out, "ppt/slides/slide1.xml")
    yield "a shape in AlternateContent is described in its Choice and its Fallback", \
        xml.count('descr="A red square"') == 2 and counts["described"] == 1, \
        (xml.count('descr="A red square"'), counts)
    # A blank Alt keeps what the picture has: decided, and nothing written.
    out, counts = remediated(work, "kept.pptx", path, {rem.image_key(digest): ""})
    yield "a blank Alt leaves the picture as it is, and isn't counted", \
        counts["described"] == counts["decorative"] == 0 \
        and "descr" not in read_part(out, "ppt/slides/slide1.xml"), counts
    # A deck's own key wins over every deck's, for that deck alone.
    two = deck(os.path.join(work, "two.pptx"), [
        {"shapes": [title(2, "One"), pic(4, "rId2", (0, 0, 10, 10))], "images": {"rId2": RED}}])
    alts = {rem.image_key(digest): "Red", rem.image_key(digest, "two"): "Red, here"}
    one_out = remediated(work, "alt2.pptx", path, alts)[0]
    two_out = remediated(work, "two.pptx", two, alts)[0]
    yield "deck/media/... covers one deck's copies, media/... every other's", \
        pptxparse.read(one_out).slides[0].shapes[1].descr == "Red" \
        and pptxparse.read(two_out).slides[0].shapes[1].descr == "Red, here", ""
    # Existing extensions on a shape stay, beside the decorative mark.
    ext = ('<a:extLst><a:ext uri="{FF2B5EF4-FFF2-40B4-BE49-F238E27FC236}"><a16:creationId '
           'xmlns:a16="http://schemas.microsoft.com/office/drawing/2014/main" id="{1}"/>'
           '</a:ext></a:extLst>')
    keep = deck(os.path.join(work, "keep.pptx"), [
        {"shapes": [title(2, "One"), pic(4, "rId2", (0, 0, 10, 10), "x").replace(
            'descr="x"/>', 'descr="x">%s</p:cNvPr>' % ext)], "images": {"rId2": GREEN}}])
    green = pptxparse.read(keep).slides[0].shapes[1].image[1]
    out = remediated(work, "keep.pptx", keep, {rem.image_key(green): None})[0]
    xml = read_part(out, "ppt/slides/slide1.xml")
    yield "the decorative mark goes beside a shape's other extensions, which stay", \
        "a16:creationId" in xml and "adec:decorative" in xml and 'descr=' not in xml \
        and xml.count("<a:extLst>") == 1 and pptxparse.read(out).slides[0].shapes[1].decorative, \
        re.findall(r"<p:cNvPr.*?</p:cNvPr>", xml)
    # A table decided to have none is left, and a copy's check doesn't
    # count it as missing a header row; matrix is both.
    tdeck = deck(os.path.join(work, "tables.pptx"), [
        {"shapes": [title(2, "T"), table(4, [["a", "b"], ["c", "d"]], (0, 1600200, 900, 900)),
                    table(5, [["Year", "GDP"], ["2020", "1"]], (0, 3000000, 900, 900))]}])
    tables = pptxparse.read(tdeck).slides[0].shapes
    decided = {tables[1].table.key(): "none", tables[2].table.key(): "both"}
    out, counts = remediated(work, "tables.pptx", tdeck, tables=decided)
    copy = pptxparse.read(out).slides[0].shapes
    found = pptxcheck.check(pptxparse.read(out), tables=decided)
    yield "none on a table with no flags changes nothing, and both marks the row and the column", \
        not copy[1].table.first_row and copy[2].table.first_row and copy[2].table.first_col \
        and (counts["header_rows"], counts["header_columns"]) == (1, 1), counts
    yield "a table decided to have no headers isn't counted against the copy", \
        "pptx-table-no-header" not in checks_of(found), checks_of(found)
    # A deck that declares its language keeps it, whatever the project says.
    clean = clean_deck(os.path.join(work, "clean.pptx"))
    out, counts = remediated(work, "clean.pptx", clean, language="fr-FR")
    yield "a deck with a default language keeps it", \
        counts["language"] == 0 and pptxparse.read(out).default_language == "en-US", counts
    yield "and a deck with nothing decided comes out byte for byte", \
        open(out, "rb").read() != b"" and all(
            zipfile.ZipFile(out).read(n) == zipfile.ZipFile(clean).read(n)
            for n in zipfile.ZipFile(clean).namelist()), ""
    # A deck whose presentation has no default text style gets one.
    bare = deck(os.path.join(work, "bare.pptx"), [{"shapes": [title(2, "One")]}],
                default_lang=None, style=False)
    out, counts = remediated(work, "bare.pptx", bare, language="de-DE")
    yield "a presentation with no default text style gets one, in the schema's place", \
        pptxparse.read(out).default_language == "de-DE" and re.search(
            r'<p:notesSz [^>]*/><p:defaultTextStyle><a:defPPr><a:defRPr lang="de-DE"/>',
            read_part(out, "ppt/presentation.xml")) is not None, \
        read_part(out, "ppt/presentation.xml")[-200:]
    # A shape whose id its slide repeats is left alone, and said to be.
    dup = deck(os.path.join(work, "dup.pptx"), [
        {"shapes": [title(2, "One"), pic(4, "rId2", (0, 0, 10, 10)),
                    rect(4, "Rectangle 3", (20, 0, 10, 10))], "images": {"rId2": RED}}])
    out, counts = remediated(work, "dup.pptx", dup, {rem.image_key(digest): "Red"})
    yield "a decision for a shape whose id repeats on its slide is skipped and counted", \
        counts["skipped"] == 1 and counts["described"] == 0 \
        and "descr" not in read_part(out, "ppt/slides/slide1.xml"), counts


def case_sidecars(work):
    path = os.path.join(work, "image-alt.csv")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["media/aaaa.png", "First"])            # no header row
        writer.writerow(["Image", "Alt", "Source"])               # one pasted in later
        writer.writerow(["media/bbbb.jpeg", "DECORATIVE"])
        writer.writerow(["deck/slide-256/shape-4", "A chart\n with a break"])
        writer.writerow(["media/cccc.png", ""])                  # reviewed: keep it
    rows = rem.alt_rows(path)
    yield "image-alt rows read by position, a header anywhere skipped, extensions aside, " \
        "a blank Alt kept as a review", \
        rows == {"media/aaaa": "First", "media/bbbb": None, "media/cccc": "",
                 "deck/slide-256/shape-4": "A chart with a break"}, rows
    path = os.path.join(work, "table-headers.csv")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerows([["key", "headers"], ["k1", "Matrix"], ["k2", "grid"], ["k3", "manual"],
                          ["k4", "sideways"], ["k5", "first-row"]])
    unknown = set()
    rows = rem.header_rows(path, unknown)
    yield "table-headers rows: matrix and grid as both and none; manual and an unknown value " \
        "decided, leaving the table alone, the unknown one named", \
        rows == {"k1": "both", "k2": "none", "k3": "", "k4": "", "k5": "first-row"} \
        and unknown == {"sideways"}, (rows, unknown)
    path = os.path.join(work, "slide-titles.csv")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TITLE_COLUMNS, ["d/slide-257", "  A  title ", "", "", ""],
                                  ["d/slide-258", "", "", "", ""]])
    yield "slide-titles rows: a title per slide, spaces squeezed, blanks left out", \
        rem.title_rows(path) == {"d/slide-257": "A title"}, rem.title_rows(path)


def case_edges(work):
    """What a review of the first version found, each pinned."""
    # A backslash in alt text is a backslash, on a shape that has a
    # description already as on one that hasn't; control characters,
    # which XML has no place for, are left out.
    path = deck(os.path.join(work, "tex.pptx"), [
        {"shapes": [title(2, "One"), pic(4, "rId2", (0, 0, 10, 10), "old"),
                    pic(5, "rId3", (20, 0, 10, 10))], "images": {"rId2": RED, "rId3": GREEN}}],
        core_title=None)
    d = pptxparse.read(path)
    alt = r"\bar{x} \mu, \alpha \0 \1 \\ and a bell" + "\x07"
    alts = {rem.image_key(d.slides[0].shapes[1].image[1]): alt,
            rem.image_key(d.slides[0].shapes[2].image[1]): alt}
    titles = {rem.slide_key("tex", d.slides[0]): r"\0 \g<0>"}
    out, counts = remediated(work, "tex.pptx", path, alts, core_title=r"Means \1 \n")
    e = pptxparse.read(out)
    wanted = r"\bar{x} \mu, \alpha \0 \1 \\ and a bell"
    yield "alt text with backslashes is written as it is, replacing a description or not", \
        [s.descr for s in e.slides[0].shapes[1:]] == [wanted, wanted] \
        and counts["described"] == 2, [s.descr for s in e.slides[0].shapes[1:]]
    yield "a title with backslashes too, in the file's properties", \
        e.core_title == r"Means \1 \n", e.core_title
    del titles
    # A picture's row names every copy of its image, a copy whose own alt
    # text was fine among them, and what each has now.
    folder = os.path.join(work, "copies")
    os.makedirs(folder)
    deck(os.path.join(folder, "a.pptx"), [
        {"shapes": [title(2, "One"), pic(4, "rId2", (0, 0, 10, 10), "Bar chart of sales")],
         "images": {"rId2": RED}},
        {"shapes": [title(2, "Two"), pic(4, "rId2", (0, 0, 10, 10))], "images": {"rId2": RED}}])
    deck(os.path.join(folder, "b.pptx"), [
        {"shapes": [title(2, "Three"), pic(4, "rId2", (0, 0, 10, 10), "A logo",
                                           decorative=True)], "images": {"rId2": RED}}])
    reports = {k: os.path.join(folder, v) for k, v in (
        ("image_alt_missing", "image-alt-missing.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"))}
    paths = {"image_alt": os.path.join(folder, "image-alt.csv"),
             "table_headers": os.path.join(folder, "table-headers.csv"),
             "slide_titles": os.path.join(folder, "slide-titles.csv")}
    said = []
    code = deckrun.run(folder, deckrun.deck_sources(folder), [], paths, reports,
                       check_only=True, say=said.append)
    rows = rows_of(reports["image_alt_missing"])
    yield "a picture's row names every copy of its image and what each has now", \
        code == 0 and len(rows) == 1 \
        and rows[0][2] == "a.pptx slide 1; a.pptx slide 2; b.pptx slide 1" \
        and rows[0][4] == "Bar chart of sales | (none) | (decorative)", rows
    # A shape's own row wins over its image's.
    a = pptxparse.read(os.path.join(folder, "a.pptx"))
    digest = a.slides[0].shapes[1].image[1]
    alts = {rem.image_key(digest): "Sales chart",
            rem.object_key("a", a.slides[0], a.slides[0].shapes[1]): ""}
    out = remediated(work, "a.pptx", os.path.join(folder, "a.pptx"), alts)[0]
    e = pptxparse.read(out)
    yield "a shape's own row wins over its image's, a blank one keeping what it has", \
        [s.shapes[1].descr for s in e.slides] == ["Bar chart of sales", "Sales chart"], \
        [s.shapes[1].descr for s in e.slides]
    # Two decks whose names are one key stop the run; names otherwise are
    # as the files have them.
    clash = os.path.join(work, "clash")
    os.makedirs(clash)
    for name in ("Deck.pptx", "Deck.PPTX", "Week 1.pptx", "Week-1.pptx", "経済学.pptx"):
        deck(os.path.join(clash, name), [{"shapes": [title(2, "One")]}])
    said = []
    code = deckrun.run(clash, deckrun.deck_sources(clash), [], paths, reports,
                       check_only=True, say=said.append)
    yield "two decks whose names are one key stop the run, and the run says why", \
        code == 1 and any("Deck.PPTX and Deck.pptx are one deck" in line for line in said), said
    yield "a deck's key is its file's name as it is", \
        [rem.deck_name(n) for n in ("Week 1.pptx", "Week-1.pptx", "経済学.pptx")] == \
        ["Week 1", "Week-1", "経済学"], ""
    # A table's value is its headers whole: none clears First Column too,
    # and a table with no properties gets them.
    tdeck = deck(os.path.join(work, "flags.pptx"), [
        {"shapes": [title(2, "T"),
                    table(4, [["a", "b"], ["c", "d"]], (0, 1600200, 900, 900), first_col=True),
                    table(5, [["e", "f"], ["1", "2"]], (0, 3000000, 900, 900), first_col=True),
                    table(6, [["g", "h"], ["3", "4"]], (0, 4000000, 900, 900)).replace(
                        "<a:tblPr/>", "")]}])
    shapes = pptxparse.read(tdeck).slides[0].shapes
    decided = {shapes[1].table.key(): "none", shapes[2].table.key(): "first-row",
               shapes[3].table.key(): "both"}
    out, counts = remediated(work, "flags.pptx", tdeck, tables=decided)
    copy = pptxparse.read(out).slides[0].shapes
    yield "none clears both flags, first-row sets the row and clears the column", \
        (copy[1].table.first_row, copy[1].table.first_col) == (False, False) \
        and (copy[2].table.first_row, copy[2].table.first_col) == (True, False), \
        [(c.table.first_row, c.table.first_col) for c in copy[1:]]
    yield "a table with no properties gets them, first in the table", \
        (copy[3].table.first_row, copy[3].table.first_col) == (True, True) \
        and '<a:tbl><a:tblPr firstRow="1" firstCol="1"/><a:tblGrid>' in read_part(
            out, "ppt/slides/slide1.xml"), counts
    # The decorative mark goes into the shape's own extension list, not
    # its link's, and only the shape's own counts when it's read.
    link = ('<a:hlinkClick r:id="rId3"><a:extLst><a:ext uri="{A12FA001-AC4F-418D-AE19-'
            '62706E023703}"><ahyp:hlinkClr xmlns:ahyp="http://schemas.microsoft.com/office/'
            'drawing/2018/hyperlinkcolor" val="tx"/></a:ext></a:extLst></a:hlinkClick>')
    linked = deck(os.path.join(work, "linked.pptx"), [
        {"shapes": [title(2, "L"), pic(4, "rId2", (0, 0, 10, 10), "x").replace(
            'descr="x"/>', 'descr="x">%s</p:cNvPr>' % link)],
         "images": {"rId2": BLUE}, "links": {"rId3": "https://example.org/"}}])
    blue = pptxparse.read(linked).slides[0].shapes[1].image[1]
    out = remediated(work, "linked.pptx", linked, {rem.image_key(blue): None})[0]
    xml = read_part(out, "ppt/slides/slide1.xml")
    yield "the decorative mark goes into the shape's own extension list, after its link", \
        re.search(r"</a:hlinkClick><a:extLst><a:ext uri=\"\{C183D7F6", xml) is not None \
        and pptxparse.read(out).slides[0].shapes[1].decorative, \
        re.findall(r"<p:cNvPr.*?</p:cNvPr>", xml)
    inside = deck(os.path.join(work, "inside.pptx"), [
        {"shapes": [title(2, "L"), pic(4, "rId2", (0, 0, 10, 10), "x").replace(
            'descr="x"/>', 'descr="x">%s</p:cNvPr>' % link.replace(
                "<ahyp:hlinkClr", '<adec:decorative xmlns:adec="http://schemas.microsoft.com/'
                'office/drawing/2017/decorative" val="1"/><ahyp:hlinkClr').replace(
                "{A12FA001-AC4F-418D-AE19-62706E023703}",
                "{C183D7F6-B498-43B3-948B-1728B52AA6E4}"))],
         "images": {"rId2": BLUE}, "links": {"rId3": "https://example.org/"}}])
    yield "a mark inside a link's extension list isn't the shape's", \
        not pptxparse.read(inside).slides[0].shapes[1].decorative, ""
    # Where the schema puts things, whatever the file already holds.
    odd = deck(os.path.join(work, "odd.pptx"), [
        {"shapes": [title(2, "").replace("<p:spPr/>", '<p:spPr bwMode="auto"/>'),
                    pic(4, "rId2", (0, 0, 10, 10), "x").replace('descr="x"', "descr='x'")],
         "images": {"rId2": RED}}], default_lang=None, style=False)
    xml = read_part(odd, "ppt/presentation.xml").replace(
        '<p:sldId id="256" r:id="rId2"/>',
        '<p:sldId id="256" r:id="rId2"><p:extLst><p:ext uri="{1}"/></p:extLst></p:sldId>')
    with zipfile.ZipFile(odd) as z:
        others = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(odd, "w") as z:
        for info, data in others:
            z.writestr(info, xml if info.filename == "ppt/presentation.xml" else data)
    od = pptxparse.read(odd)
    out, counts = remediated(work, "odd.pptx", odd, {rem.image_key(od.slides[0].shapes[1].image[1]):
                                                     "Red"},
                             titles={rem.slide_key("odd", od.slides[0]): "Odd"}, language="en-US")
    slide = read_part(out, "ppt/slides/slide1.xml")
    pres = read_part(out, "ppt/presentation.xml")
    yield "a title placeholder with a self-closing spPr gets its position inside it", \
        '<p:spPr bwMode="auto"><a:xfrm>' in slide and pptxparse.read(out).slides[0].title == "Odd", \
        re.findall(r"<p:spPr.{0,80}", slide)
    yield "a single-quoted description is replaced, not repeated", \
        slide.count("descr=") == 1 and 'descr="Red"' in slide, re.findall(r"<p:cNvPr[^>]*>", slide)
    yield "a default text style goes after the notes' size, not into a slide's extension list", \
        re.search(r'<p:notesSz [^>]*/><p:defaultTextStyle>', pres) is not None \
        and ET.fromstring(pres.encode()) is not None, pres[-400:]
    # An empty title placeholder in AlternateContent is filled in its
    # Choice and its Fallback alike.
    empty = title(2, "")
    twice = deck(os.path.join(work, "twice.pptx"), [{"shapes": [alternate(empty, empty)]}])
    tw = pptxparse.read(twice)
    out, counts = remediated(work, "twice.pptx", twice,
                             titles={rem.slide_key("twice", tw.slides[0]): "Both"})
    slide = read_part(out, "ppt/slides/slide1.xml")
    yield "an empty title in AlternateContent is filled in its Choice and its Fallback", \
        counts["titles"] == 1 and slide.count("<a:t>Both</a:t>") == 2 \
        and slide.count('<a:off x="0" y="-914400"/>') == 2, (counts, slide.count("Both"))
    # The checks: a title read first wherever it sits; a picture in a
    # described group still needs its own alt text; a language the masters
    # alone declare is a language.
    checked = pptxparse.read(deck(os.path.join(work, "checks.pptx"), [
        {"shapes": [title(2, "Below", box=(457200, 5000000, 8229600, 900000)),
                    pic(4, "rId2", (457200, 300000, 2000000, 2000000), "A red square")],
         "images": {"rId2": RED}},
        {"shapes": [title(2, "Grouped"), group(4, [pic(5, "rId2", (0, 0, 100, 100)),
                                                   rect(6, "Rectangle 5", (200, 0, 100, 100))],
                                               (0, 1600200, 300, 100), descr="Two shapes")],
         "images": {"rId2": RED}}], default_lang=None, styles_lang="fr-FR"))
    found = pptxcheck.check(checked)
    yield "a title read first is in order wherever it sits on the slide", \
        "pptx-reading-order" not in checks_of(found), [(f.check, f.detail) for f in found]
    yield "a picture in a described group still needs its own alt text; its rectangle doesn't", \
        [f.where for f in found if f.check == "pptx-object-no-alt"] == ["slide 2, Picture 5"] \
        and "pptx-shape-no-alt" not in checks_of(found), [(f.check, f.where) for f in found]
    yield "a language the masters alone declare is the deck's", \
        checked.language == "fr-FR" and "pptx-no-language" not in checks_of(found), \
        checked.language
    # A deck that can't be read is named, with why, here and in the audit.
    locked = os.path.join(work, "locked")
    os.makedirs(locked)
    clean_deck(os.path.join(locked, "open.pptx"))
    with open(os.path.join(locked, "locked.pptx"), "wb") as fh:
        fh.write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 504)
    with open(os.path.join(locked, "~$open.pptx"), "wb") as fh:
        fh.write(b"lock")
    said = []
    code = deckrun.run(locked, deckrun.deck_sources(locked), [], paths, reports,
                       check_only=True, say=said.append)
    yield "a deck saved with a password is named, and why, and the lock file isn't", \
        code == 1 and deckrun.deck_sources(locked) == ["locked.pptx", "open.pptx"] \
        and any("locked.pptx couldn't be read" in l and "password" in l for l in said), said
    audited = os.path.join(work, "audited")
    result = subprocess.run(["python3", os.path.join(BIN, "audit.py"),
                             os.path.join(locked, "locked.pptx"), "-o", audited, "--no-cache",
                             "--quick"], capture_output=True, text=True)
    yield "the audit names it unreadable, and goes on", \
        [r[1] for r in rows_of(os.path.join(audited, "audit.csv"))] == ["source-unreadable"], \
        result.stderr[-300:]
    # A copy is readable by others, as any file a person writes.
    old = os.umask(0o022)
    try:
        out = remediated(work, "mode.pptx", clean_deck(os.path.join(work, "mode-src.pptx")))[0]
    finally:
        os.umask(old)
    yield "a copy's permissions are a written file's, not a temporary file's", \
        os.stat(out).st_mode & 0o777 == 0o644, oct(os.stat(out).st_mode & 0o777)


def case_powerpoint(work):
    """What PowerPoint made of three decks Pandoc wrote: one it wouldn't
    open (an empty p:sp), one it repaired by removing content (a14 used
    undeclared in a table cell), and one whose six file names as alt text
    its checker counted as six missing descriptions."""
    formula = ('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a14:m><m:oMath xmlns:m="http://'
               'schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>q</m:t></m:r>'
               '</m:oMath></a14:m></a:p></a:txBody><a:tcPr/></a:tc>')
    path = deck(os.path.join(work, "pandoc.pptx"), [
        {"shapes": [title(2, "FLOER", "ctrTitle", box=TITLE_BOX), "<p:sp />"]},
        {"shapes": [title(2, "Demand"),
                    table(4, [["Price", "q"], ["1", "2"]], (457200, 1600200, 6000000, 800000),
                          first_row=True, cells={0: [cell("Price"), formula]})]},
        {"shapes": [title(2, "The base"),
                    pic(0, "rId2", (457200, 1600200, 4000000, 3000000),
                        "Monetary Base Graph\n\nassets/fred-monetary-base.png", name="Picture 1")],
         "images": {"rId2": RED}},
    ])
    d = pptxparse.read(path)
    found = pptxcheck.check(d)
    bad = [(f.where, f.detail) for f in found if f.check == "pptx-malformed"]
    yield "an empty p:sp and an undeclared a14 are each named, on their slides", \
        bad == [("slide 1", "an empty <p:sp/>"),
                ("slide 2", "the prefix a14 used without a namespace declaration")], bad
    yield "the empty shape isn't a shape needing alt text, and the table is still read", \
        not [f for f in found if f.check == "pptx-shape-no-alt"] \
        and d.slides[1].shapes[1].table is not None \
        and d.slides[1].shapes[1].table.rows[1] == ["1", "2"], checks_of(found)
    named = [f for f in found if f.check == "pptx-alt-is-file-name"]
    flagged = ("A graph (fred-M2.png) of M2", "chart.SVG.", ".png", "Image .JPG", "graph/.png",
               "An icon for an image file (.png)", "A .png file's icon, a folded corner",
               "https://example.org/a/chart.jpeg?raw=1")
    yield "a file name or extension in alt text, wherever it is, is an error, as PowerPoint " \
        "counts it", len(named) == 1 and named[0].severity == "error" \
        and all((pptxcheck.alt_problem(t) or ("",))[0] == "pptx-alt-is-file-name"
                for t in flagged), \
        [t for t in flagged if (pptxcheck.alt_problem(t) or ("",))[0] != "pptx-alt-is-file-name"]
    passed = ("Version 2.5 of the model", "U.S. GDP, 1990 to 2020", "Growth, e.g. in Japan",
              "Dr.Gifford at the board", "The JPEG committee's home page, www.jpeg.org",
              "Festival poster, www.tiff.net", "Guidance at https://www.ico.org.uk/guide")
    yield "a decimal, an abbreviation, a name after a period, or a domain isn't a file name", \
        all(pptxcheck.alt_problem(t) is None for t in passed), \
        [t for t in passed if pptxcheck.alt_problem(t) is not None]
    # A copy has both put right, as PowerPoint opened a deck with each
    # repair alone, and gets its decisions besides.
    out, counts = remediated(work, "pandoc.pptx", path,
                             alts={rem.image_key(d.slides[2].shapes[1].image[1]):
                                   "The monetary base, 2008 to 2020"})
    copied = pptxcheck.check(pptxparse.read(out), kind="pptx")
    yield "a copy has the empty shape taken out and a14 declared, and its decision written", \
        counts["repaired"] == 2 and counts["described"] == 1 and not copied, \
        (counts, checks_of(copied))
    first, second = read_part(out, "ppt/slides/slide1.xml"), read_part(out, "ppt/slides/slide2.xml")
    root = second[second.index("<p:sld"):second.index(">", second.index("<p:sld")) + 1]
    yield "the repaired parts parse as they are, a14 declared on the root, and nothing else moved", \
        "<p:sp />" not in first and ET.fromstring(first.encode()) is not None \
        and ET.fromstring(second.encode()) is not None \
        and 'xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main"' in root \
        and second.replace(' xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main"',
                           "", 1) == read_part(path, "ppt/slides/slide2.xml") \
        and first == read_part(path, "ppt/slides/slide1.xml").replace("<p:sp />", "") \
        and read_part(out, "ppt/presentation.xml") == read_part(path, "ppt/presentation.xml"), root
    # A shape with text but no properties isn't empty: taking it out would
    # lose the text, so it stays, and the copy's check names it.
    kept = deck(os.path.join(work, "kept.pptx"), [
        {"shapes": [title(2, "Kept"), "<p:sp><p:spPr/>%s</p:sp>" % body(["Words"])]}])
    out, counts = remediated(work, "kept.pptx", kept)
    yield "a shape with text and no properties is left, and still named", \
        counts["repaired"] == 0 and "<a:t>Words</a:t>" in read_part(out, "ppt/slides/slide1.xml") \
        and [f.detail for f in pptxcheck.check(pptxparse.read(out)) if f.check == "pptx-malformed"] \
        == ["a <p:sp> with no non-visual properties"], counts
    # a14 declared around a text box's formula, as Pandoc declares it, and
    # used undeclared in a table's on the same slide; a decision written
    # into the repaired slide too.
    textbox_math = ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-'
                    'compatibility/2006"><mc:Choice xmlns:a14="http://schemas.microsoft.com/office/'
                    'drawing/2010/main" Requires="a14"><p:sp>%s<p:spPr/><p:txBody><a:bodyPr/>'
                    '<a:lstStyle/><a:p><a:r><a:t>Demand is </a:t></a:r><a14:m><m:oMath xmlns:m="'
                    'http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>D</m:t>'
                    '</m:r></m:oMath></a14:m></a:p></p:txBody></p:sp></mc:Choice>'
                    '</mc:AlternateContent>' % nv("sp", 3, "Content Placeholder 3",
                                                  ph='<p:ph idx="1"/>'))
    mixed = deck(os.path.join(work, "mixed.pptx"), [
        {"shapes": [title(2, "Demand"), textbox_math,
                    table(4, [["Price", "q"], ["1", "2"]], (457200, 2600200, 6000000, 800000),
                          first_row=True, cells={0: [cell("Price"), formula]}),
                    pic(5, "rId2", (457200, 4000000, 900000, 900000), "chart.png")],
         "images": {"rId2": GREEN}}])
    m = pptxparse.read(mixed)
    out, counts = remediated(work, "mixed.pptx", mixed,
                             alts={rem.image_key(m.slides[0].shapes[-1].image[1]): "A demand curve"})
    slide = read_part(out, "ppt/slides/slide1.xml")
    yield "a14 declared on one element and used undeclared on another is named, declared, and " \
        "a decision written beside it", \
        m.malformed == [("ppt/slides/slide1.xml",
                         "the prefix a14 used without a namespace declaration")] \
        and counts["repaired"] == 1 and counts["described"] == 1 \
        and ET.fromstring(slide.encode()) is not None and 'descr="A demand curve"' in slide \
        and not pptxcheck.check(pptxparse.read(out)), (m.malformed, counts)
    # An empty shape with an attribute, and a group emptied by taking out
    # its one shape, are taken out too.
    groups = deck(os.path.join(work, "groups.pptx"), [
        {"shapes": [title(2, "Groups"), '<p:sp useBgFill="1"/>',
                    "<p:grpSp><p:sp/></p:grpSp>"]}])
    out, counts = remediated(work, "groups.pptx", groups)
    yield "an empty shape with an attribute, and a group emptied by the repair, are taken out", \
        counts["repaired"] == 3 \
        and not re.search(r"<p:grpSp[\s/>]", read_part(out, "ppt/slides/slide1.xml")) \
        and not pptxcheck.check(pptxparse.read(out)), counts
    # A group with no properties is read, so the ids inside it still count:
    # a decision for a shape whose id repeats there is skipped.
    hidden = deck(os.path.join(work, "hidden.pptx"), [
        {"shapes": [title(2, "Hidden"), pic(5, "rId2", (0, 1600200, 900000, 900000)),
                    "<p:grpSp><p:grpSpPr/>%s</p:grpSp>"
                    % pic(5, "rId3", (0, 3000000, 900000, 900000), "A green square")],
         "images": {"rId2": RED, "rId3": GREEN}}])
    h = pptxparse.read(hidden)
    out, counts = remediated(work, "hidden.pptx", hidden,
                             alts={rem.image_key(h.slides[0].shapes[1].image[1]): "A red square"})
    yield "a group with no properties is read, an id repeated inside it is still guarded, and " \
        "it isn't asked for alt text it can't hold", \
        counts["skipped"] == 1 and counts["described"] == 0 \
        and 'descr="A green square"' in read_part(out, "ppt/slides/slide1.xml") \
        and checks_of(pptxcheck.check(h)) == ["pptx-malformed", "pptx-object-no-alt"], \
        (counts, checks_of(pptxcheck.check(h)))
    # A part in UTF-16, which OPC allows, is repaired, and a decision written
    # into it, and it stays UTF-16, its byte-order mark and all.
    wide = utf16(deck(os.path.join(work, "wide.pptx"), [
        {"shapes": [title(2, "Wide"), "<p:sp/>", pic(4, "rId2", (0, 1600200, 900000, 900000)),
                    table(5, [["Price", "q"], ["1", "2"]], (457200, 3600200, 6000000, 800000),
                          first_row=True, cells={0: [cell("Price"), formula]})],
         "images": {"rId2": BLUE}}]), "ppt/slides/slide1.xml")
    wd = pptxparse.read(wide)
    out, counts = remediated(work, "wide.pptx", wide,
                             alts={rem.image_key(wd.slides[0].shapes[1].image[1]): "A blue square"})
    written = read_part_bytes(out, "ppt/slides/slide1.xml")
    yield "a slide in UTF-16 is read, repaired, and given its decision, and stays UTF-16", \
        [p for _part, p in wd.malformed] == ["the prefix a14 used without a namespace declaration",
                                              "an empty <p:sp/>"] \
        and counts["repaired"] == 2 and counts["described"] == 1 \
        and written.startswith(b"\xff\xfe") and "<p:sp/>" not in written.decode("utf-16") \
        and pptxparse.read(out).slides[0].shapes[1].descr == "A blue square" \
        and not pptxcheck.check(pptxparse.read(out)), counts
    # Two prefixes used undeclared, on two elements of one slide: each is
    # found where the parse fails, and both are declared.
    noted = textbox(4, "TextBox 3", ["Noted"], (457200, 1600200, 4000000, 600000)).replace(
        '<p:cNvPr id="4" name="TextBox 3"/>', '<p:cNvPr id="4" name="TextBox 3"><a:extLst><a:ext '
        'uri="{3C9C8C24-9D32-4F4F-9A33-6B5F9B3F0D11}"><p14:modId val="1"/></a:ext></a:extLst>'
        '</p:cNvPr>')
    pair = deck(os.path.join(work, "pair.pptx"), [
        {"shapes": [title(2, "Pair"), noted,
                    table(5, [["Price", "q"], ["1", "2"]], (457200, 3600200, 6000000, 800000),
                          first_row=True, cells={0: [cell("Price"), formula]})]}])
    pd = pptxparse.read(pair)
    out, counts = remediated(work, "pair.pptx", pair)
    yield "two prefixes used undeclared on one slide are both named and both declared", \
        [p for _part, p in pd.malformed] == ["the prefixes p14, a14 used without a namespace "
                                              "declaration"] \
        and counts["repaired"] == 2 and not pptxparse.read(out).malformed, \
        ([p for _part, p in pd.malformed], counts)


def order_deck(path):
    """A deck whose slides are read out of their layout's order, each in
    its own way."""
    return deck(path, [
        # 1: the title read second; nothing overlaps; the shapes on lines
        # of their own, as a pretty-printed slide has them
        {"shapes": ["\n  ", textbox(4, "TextBox 3", ["Second"], (457200, 1600200, 4000000, 600000)),
                    "\n  ", title(2, "Order"), "\n  ",
                    textbox(5, "TextBox 4", ["Third"], (457200, 4000000, 4000000, 600000)), "\n"]},
        # 2: a label over a picture starts higher than the picture, which
        # is drawn under it, though the two overlap, so neither is laid out
        # before the other; a note at the top right is read last
        {"shapes": [title(2, "A map"),
                    pic(4, "rId2", (457200, 3000000, 6000000, 3000000), "A map of the county"),
                    textbox(5, "TextBox 4", ["The river"], (1000000, 2800000, 3000000, 600000)),
                    textbox(6, "TextBox 5", ["A note"], (7000000, 1600200, 3000000, 600000))],
         "images": {"rId2": RED}},
        # 3: the title over a picture filling the slide, which is drawn first
        {"shapes": [pic(4, "rId2", (0, 0, 12192000, 6858000), "A classroom"), title(2, "Class")],
         "images": {"rId2": GREEN}},
        # 4: a group and a picture in AlternateContent, laid out bottom up
        {"shapes": [textbox(4, "TextBox 3", ["Last"], (457200, 5000000, 4000000, 600000)),
                    group(6, [rect(10, "Rectangle 9", (0, 0, 100000, 100000)),
                              rect(11, "Rectangle 10", (200000, 0, 100000, 100000))],
                          (457200, 3000000, 2000000, 1000000), descr="Two boxes"),
                    alternate(pic(8, "rId2", (457200, 1600200, 900000, 900000), "Choice"),
                              pic(8, "rId2", (457200, 1600200, 900000, 900000), "Fallback")),
                    title(2, "Whole")],
         "images": {"rId2": BLUE}},
        # 5: a decorative picture between two shapes read out of order, and
        # a wide shape turned on end, over the square below it only once
        # it's turned
        {"shapes": [textbox(4, "TextBox 3", ["Bottom"], (457200, 4500000, 3000000, 600000)),
                    pic(5, "rId2", (9000000, 4500000, 900000, 900000), decorative=True),
                    textbox(6, "TextBox 5", ["Top"], (457200, 1600200, 3000000, 600000)),
                    textbox(7, "TextBox 6", ["Turned"], (5000000, 3600000, 4000000, 200000)).replace(
                        "<a:xfrm>", '<a:xfrm rot="5400000">', 1),
                    rect(9, "Rectangle 8", (6800000, 4800000, 400000, 400000), descr="A square"),
                    title(2, "Turned")],
         "images": {"rId2": png(10, 10, 10)}},
        # 6: a decorative picture drawn over the shape before it, which can't
        # move past it, so it's read before the title
        {"shapes": [textbox(4, "TextBox 3", ["Low"], (457200, 4500000, 3000000, 600000)),
                    pic(5, "rId2", (457200, 4400000, 3000000, 900000), decorative=True),
                    textbox(6, "TextBox 5", ["High"], (457200, 1600200, 3000000, 600000)),
                    title(2, "Under")],
         "images": {"rId2": png(11, 11, 11)}},
    ])


def tree_texts(xml):
    """The XML of each shape at the top of a slide's tree, in order."""
    kids = pptxorder.tree(xml)
    return [xml[k.start:k.end] for k in kids if k.movable]


def case_order(work):
    path = order_deck(os.path.join(work, "order.pptx"))
    d = pptxparse.read(path)
    key = [rem.slide_key("order", s) for s in d.slides]
    folder = os.path.join(work, "run")
    os.makedirs(folder)
    shutil.copy(path, folder)
    reports = {k: os.path.join(folder, v) for k, v in (
        ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("reading_order_new", "reading-order-new.csv"),
        ("slides_check", "check.csv"))}
    paths = {"image_alt": os.path.join(folder, "image-alt.csv"),
             "table_headers": os.path.join(folder, "table-headers.csv"),
             "slide_titles": os.path.join(folder, "slide-titles.csv"),
             "reading_order": os.path.join(folder, "reading-order.csv")}
    said = []
    deckrun.run(folder, ["order.pptx"], [], paths, reports, check_only=True, say=said.append)
    rows = {r[0]: r for r in rows_of(reports["reading_order_new"])}
    yield "each slide read out of its layout's order gets a row, keyed on its deck and slide", \
        sorted(rows) == sorted(key), sorted(rows)
    first = rows.get(key[0], [""] * 7)
    yield "a row's order is drafted from the layout, the title first, drafted by TI", \
        first[1] == "2 4 5" and first[5] == "TI" and first[4] == "" \
        and first[2] == "order.pptx slide 1" \
        and first[3] == '4 TextBox 3 "Second"; 2 Title 2 "Order"; 5 TextBox 4 "Third"', first
    second = rows.get(key[1], [""] * 7)
    yield "a label over the picture under it, neither laid out before the other, stays after it", \
        second[1] == "2 6 4 5" and second[4] == "", second
    third = rows.get(key[2], [""] * 7)
    yield "a title over a picture that fills the slide can't be read first; the row says so", \
        third[1] == "" and third[5] == "" and "No order nearer the layout keeps what's drawn " \
        "over what" in third[4] and "4 before 2" in third[4] and "usually decorative" in third[4], \
        third
    yield "a group and a picture in AlternateContent are drafted by their own ids", \
        rows.get(key[3], [""] * 7)[1] == "2 8 6 4", rows.get(key[3])
    yield "a decorative picture isn't in the order, and a turned shape overlaps by its turn", \
        rows.get(key[4], [""] * 7)[1] == "2 6 7 4 9", rows.get(key[4])
    yield "a shape a decorative picture is drawn over stays before it, ahead of the title", \
        rows.get(key[5], [""] * 7)[1] == "4 2 6" and "4 before 5" in rows.get(key[5])[4], \
        rows.get(key[5])
    # Adopted as drafted, and one order of a person's own that isn't the
    # layout's; slide 5 in two orders, one swapping shapes that overlap
    # only once one of them is turned.
    orders = {key[0]: ["2", "4", "5"], key[1]: ["2", "6", "4", "5"], key[3]: ["2", "8", "6", "4"],
              key[4]: ["6", "4"]}
    problems = []
    out = os.path.join(work, "out", "ordered.pptx")
    counts = rem.remediate(path, out, orders=orders, problems=problems, deck="order")
    e = pptxparse.read(out)
    yield "each order is written: the shapes it names in its order, in the places they had", \
        counts["orders"] == 4 and not problems \
        and [[s.id for s in slide.shapes] for slide in e.slides] == [
            ["2", "4", "5"], ["2", "6", "4", "5"], ["4", "2"], ["2", "8", "6", "4"],
            ["6", "5", "4", "7", "9", "2"], ["4", "5", "6", "2"]], \
        [[s.id for s in slide.shapes] for slide in e.slides]
    four = read_part(out, "ppt/slides/slide4.xml")
    yield "a group moves with its pieces, and AlternateContent with its Choice and Fallback", \
        [s.id for s in e.slides[3].shapes[2].children] == ["10", "11"] \
        and four.index('descr="Choice"') < four.index('descr="Fallback"') < four.index("Group 6"), \
        four[:300]
    same = all(sorted(tree_texts(read_part(out, "ppt/slides/slide%d.xml" % n))) ==
               sorted(tree_texts(read_part(path, "ppt/slides/slide%d.xml" % n)))
               and len(read_part(out, "ppt/slides/slide%d.xml" % n)) ==
               len(read_part(path, "ppt/slides/slide%d.xml" % n)) for n in range(1, 7))
    with zipfile.ZipFile(path) as a, zipfile.ZipFile(out) as b:
        changed = sorted(n for n in a.namelist() if a.read(n) != b.read(n))
    yield "only the slides put in order change, and only in the order of their shapes", \
        same and changed == ["ppt/slides/slide1.xml", "ppt/slides/slide2.xml",
                             "ppt/slides/slide4.xml", "ppt/slides/slide5.xml"], changed
    copy_found = pptxcheck.check(e, orders=rem.slide_orders(orders, "order"))
    yield "a slide in the order the sidecar gives isn't counted against the copy, " \
        "the person's order or the layout's", \
        [f.where for f in copy_found if f.check == "pptx-reading-order"] == ["slide 3", "slide 6"], \
        [(f.where, f.detail) for f in copy_found if f.check == "pptx-reading-order"]
    # Orders that can't be written are left out, each with why.
    refused = {key[4]: ["9", "7"], key[1]: ["5", "4"], key[0]: ["4", "99"],
               key[3]: ["10", "2"], key[2]: ["2", "2"]}
    problems = []
    counts = rem.remediate(path, os.path.join(work, "out", "refused.pptx"), orders=refused,
                           problems=problems, deck="order")
    why = dict(problems)
    yield "an order drawing overlapping shapes the other way round is refused, and why", \
        "7 and 9 overlap" in why.get(key[4], "") and "4 and 5 overlap" in why.get(key[1], ""), why
    yield "an order naming an id the slide doesn't have, a piece of a group, or one twice too", \
        "names 99" in why.get(key[0], "") and "names 10" in why.get(key[3], "") \
        and "in a group" in why.get(key[3], "") and "names 2 twice" in why.get(key[2], "") \
        and counts["orders_refused"] == 5 and counts["orders"] == 0, (counts, why)
    yield "and a refused order changes nothing", all(
        read_part(os.path.join(work, "out", "refused.pptx"), "ppt/slides/slide%d.xml" % n)
        == read_part(path, "ppt/slides/slide%d.xml" % n) for n in range(1, 6)), ""
    # A shape turned the other way, or not turned, doesn't reach the square.
    unturned = deck(os.path.join(work, "unturned.pptx"), [
        {"shapes": [textbox(7, "TextBox 6", ["Flat"], (5000000, 3600000, 4000000, 200000)),
                    rect(9, "Rectangle 8", (6800000, 4800000, 400000, 400000), descr="A square"),
                    title(2, "Flat")]}])
    problems = []
    counts = rem.remediate(unturned, os.path.join(work, "out", "unturned.pptx"),
                           orders={rem.slide_key("unturned", pptxparse.read(unturned).slides[0]):
                                   ["9", "7"]}, problems=problems, deck="unturned")
    yield "the same two shapes, the wide one not turned, don't overlap and can swap", \
        counts["orders"] == 1 and not problems, problems
    # Boxes that only touch count as overlapping, as does a thick line whose
    # outline reaches a shape its box doesn't; the same line with no
    # outline doesn't.
    thick = line(4, (457200, 3000000, 3000000, 0)).replace(
        "</p:spPr>", '<a:ln w="254000"/></p:spPr>')
    edges = deck(os.path.join(work, "edges.pptx"), [
        {"shapes": [title(2, "Touch"),
                    painted(textbox(4, "TextBox 3", ["Upper"], (457200, 3000000, 3000000, 600000))),
                    painted(textbox(5, "TextBox 4", ["Lower"], (457200, 3600000, 3000000, 600000)))]},
        {"shapes": [title(2, "Thick"), thick,
                    textbox(5, "TextBox 4", ["Under"], (457200, 3150000, 3000000, 600000))]},
        {"shapes": [title(2, "Thin"), thick.replace('<a:ln w="254000"/>',
                                                    '<a:ln w="254000"><a:noFill/></a:ln>'),
                    textbox(5, "TextBox 4", ["Under"], (457200, 3150000, 3000000, 600000))]},
        {"shapes": [title(2, "Hidden"),
                    textbox(4, "TextBox 3", ["A"], (457200, 3000000, 3000000, 600000)),
                    textbox(5, "TextBox 4", ["Gone"], (457200, 3100000, 3000000, 600000)).replace(
                        'name="TextBox 4"', 'name="TextBox 4" hidden="1"'),
                    textbox(6, "TextBox 5", ["B"], (457200, 4500000, 3000000, 600000))]},
        {"shapes": [title(2, "Empty"),
                    textbox(4, "TextBox 3", ["A"], (457200, 4500000, 3000000, 600000)),
                    content(3, []),
                    textbox(6, "TextBox 5", ["B"], (457200, 2000000, 3000000, 600000))]},
        {"shapes": [title(2, "Arrow"),
                    line(4, (457200, 3000000, 3000000, 0)).replace(
                        "</p:spPr>", '<a:ln w="50800"><a:tailEnd type="triangle"/></a:ln></p:spPr>'),
                    textbox(5, "TextBox 4", ["Near"], (457200, 3120000, 3000000, 600000))]},
        {"shapes": [title(2, "Grouped"),
                    group(6, [line(7, (0, 0, 6000000, 0)).replace(
                        "</p:spPr>", '<a:ln w="254000"/></p:spPr>')], (457200, 3000000, 3000000, 1)),
                    textbox(5, "TextBox 4", ["Under"], (457200, 3150000, 3000000, 600000))]},
        {"shapes": [title(2, "Unplaced"),
                    textbox(4, "TextBox 3", ["A"], (457200, 4500000, 3000000, 600000)),
                    "<p:sp>%s<p:spPr/>%s</p:sp>" % (nv("sp", 7, "TextBox 6"), body(["Nowhere"])),
                    textbox(6, "TextBox 5", ["B"], (457200, 2000000, 3000000, 600000))]},
        {"shapes": [title(2, "Twice"),
                    textbox(5, "TextBox 4", ["A"], (457200, 4500000, 3000000, 600000)),
                    group(8, [textbox(5, "TextBox 4", ["Inner"], (0, 0, 100000, 100000))],
                          (7000000, 5500000, 200000, 200000), descr="A group"),
                    textbox(6, "TextBox 5", ["B"], (457200, 2000000, 3000000, 600000))]}])
    ed = pptxparse.read(edges)
    problems = []
    swaps = {rem.slide_key("edges", ed.slides[n]): ids for n, ids in (
        (0, ["5", "4"]), (1, ["5", "4"]), (2, ["5", "4"]), (3, ["6", "4"]), (4, ["6", "4"]),
        (5, ["5", "4"]), (6, ["5", "6"]), (7, ["6", "4"]), (8, ["6", "5"]))}
    counts = rem.remediate(edges, os.path.join(work, "out", "edges.pptx"), orders=swaps,
                           problems=problems, deck="edges")
    refused = [k for k, _why in problems]
    yield "boxes that touch overlap, and so does a thick line's outline; one with none doesn't", \
        rem.slide_key("edges", ed.slides[0]) in refused \
        and rem.slide_key("edges", ed.slides[1]) in refused \
        and rem.slide_key("edges", ed.slides[2]) not in refused \
        and ed.slides[1].shapes[1].stroke == 254000 and ed.slides[2].shapes[1].stroke == 0, \
        (counts, problems)
    yield "a hidden shape and an empty placeholder draw nothing, and overlap nothing", \
        rem.slide_key("edges", ed.slides[3]) not in refused \
        and rem.slide_key("edges", ed.slides[4]) not in refused and counts["orders"] == 3, \
        (counts, problems)
    yield "a shape with no box overlaps everything, and an id a group's piece repeats can't " \
        "be named", rem.slide_key("edges", ed.slides[7]) in refused \
        and "more than one shape" in dict(problems).get(rem.slide_key("edges", ed.slides[8]), ""), \
        problems
    yield "a line's arrowhead reaches past its outline, and a group's line past the group", \
        rem.slide_key("edges", ed.slides[5]) in refused \
        and rem.slide_key("edges", ed.slides[6]) in refused \
        and ed.slides[5].shapes[1].stroke == 152400 and ed.slides[6].shapes[1].stroke == 254000, \
        (refused, [s.stroke for s in ed.slides[6].shapes])
    # Geometry that reaches past its box: a callout's tail, a line
    # callout's line, a connector's bend, a freeform's points, and a
    # callout in a group, each over a shape its box doesn't reach.
    def shaped(xml, prst, adjustments=()):
        guides = "".join('<a:gd name="adj%d" fmla="val %d"/>' % (n, v)
                         for n, v in enumerate(adjustments, 1))
        return painted(re.sub(r'<a:prstGeom prst="\w+"><a:avLst/></a:prstGeom>',
                              lambda _m: '<a:prstGeom prst="%s"><a:avLst>%s</a:avLst></a:prstGeom>'
                              % (prst, guides), xml, count=1))

    def freeform(xml, points):
        path = "".join('<a:%s><a:pt x="%s" y="%s"/></a:%s>' % (verb, x, y, verb)
                       for verb, x, y in points)
        return painted(re.sub(r'<a:prstGeom prst="\w+"><a:avLst/></a:prstGeom>',
                              lambda _m: '<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/>'
                              '<a:rect l="0" t="0" r="r" b="b"/><a:pathLst><a:path w="100" '
                              'h="100">' + path + '<a:close/></a:path></a:pathLst></a:custGeom>',
                              xml, count=1))
    near = textbox(5, "TextBox 4", ["Near"], (4000000, 1700000, 2000000, 400000))
    box = (457200, 1600200, 2000000, 600000)
    reach = deck(os.path.join(work, "reach.pptx"), [
        {"shapes": [title(2, "Tip"), shaped(textbox(4, "Callout 3", ["Says"], box),
                                            "wedgeRectCallout", (150000, 0)), near]},
        {"shapes": [title(2, "Line"), shaped(textbox(4, "Callout 3", ["Says"], box),
                                             "borderCallout1", (50000, 0, 50000, 250000)), near]},
        {"shapes": [title(2, "Bend"), shaped(line(4, (457200, 1600200, 1000000, 600000)),
                                             "bentConnector3", (400000,)), near]},
        {"shapes": [title(2, "Free"), freeform(textbox(4, "Freeform 3", ["Free"], box),
                                               [("moveTo", 0, 0), ("lnTo", 200, 50)]), near]},
        {"shapes": [title(2, "Guide"), freeform(textbox(4, "Freeform 3", ["Free"], box),
                                                [("moveTo", 0, 0), ("lnTo", "w", 50)]),
                    textbox(5, "TextBox 4", ["Far"], (8000000, 5000000, 1000000, 400000))]},
        {"shapes": [title(2, "Held"),
                    group(6, [shaped(textbox(7, "Callout 6", ["Says"], (0, 0, 4000000, 1200000)),
                                     "wedgeRectCallout", (150000, 0))], box),
                    near]},
        {"shapes": [title(2, "Default"),
                    shaped(textbox(4, "Callout 3", ["Says"], (457200, 1600200, 2000000, 800000)),
                           "wedgeRectCallout"),
                    textbox(5, "TextBox 4", ["Below"], (457200, 2520200, 2000000, 400000))]},
        {"shapes": [title(2, "Plain"), textbox(4, "TextBox 3", ["Says"], box), near]},
        {"shapes": [title(2, "Cloud"), shaped(textbox(4, "Callout 3", ["Says"], box),
                                              "cloudCallout", (150000, 0)),
                    painted(textbox(5, "TextBox 4", ["Beyond"], (4600000, 1700000, 1000000, 400000)))]},
        {"shapes": [title(2, "Below"), shaped(textbox(4, "Callout 3", ["Says"], box),
                                              "cloudCallout", (0, 150000)),
                    painted(textbox(5, "TextBox 4", ["Under"], (457200, 2930000, 2000000, 400000)))]},
        {"shapes": [title(2, "Hid"),
                    group(6, [textbox(8, "TextBox 7", ["Shown"], (0, 0, 4000000, 1200000)),
                              shaped(textbox(7, "Callout 6", ["Gone"], (0, 0, 4000000, 1200000)),
                                     "wedgeRectCallout", (150000, 0)).replace(
                                  'name="Callout 6"', 'name="Callout 6" hidden="1"')], box),
                    near]}])
    rd = pptxparse.read(reach)
    problems = []
    counts = rem.remediate(reach, os.path.join(work, "out", "reach.pptx"), problems=problems,
                           orders={rem.slide_key("reach", slide): [
                               "5", "6" if slide.number in (6, 11) else "4"]
                               for slide in rd.slides},
                           deck="reach")
    refused = sorted(int(k.rsplit("-", 1)[1]) - 255 for k, _why in problems)
    yield "a callout's tail, a line callout's line, a connector's bend, a freeform's points, " \
        "a cloud's trail, and a callout in a group reach past their boxes, a guide's point " \
        "anywhere, and a hidden piece of a group nowhere", \
        refused == [1, 2, 3, 4, 5, 6, 7, 9, 10] and counts["orders"] == 2 \
        and rd.slides[0].shapes[1].extent == (0.0, 0.0, 2.0, 1.0) \
        and rd.slides[3].shapes[1].extent == (0.0, 0.0, 2.0, 1.0) \
        and rd.slides[4].shapes[1].extent is None, \
        (refused, [s.shapes[1].extent for s in rd.slides])
    # Two shapes with one id can't be named; the row says so.
    twin = deck(os.path.join(work, "twin.pptx"), [
        {"shapes": [pic(0, "rId2", (457200, 4000000, 900000, 900000), "Low"),
                    pic(0, "rId3", (457200, 1600200, 900000, 900000), "High"), title(2, "Twins")],
         "images": {"rId2": RED, "rId3": GREEN}}])
    t = pptxparse.read(twin)
    kids = pptxorder.tree(read_part(twin, "ppt/slides/slide1.xml"), t.slides[0])
    ids, note = pptxorder.draft(kids, pptxcheck.read_shapes(t.slides[0], t.width, t.height))
    problems = []
    rem.remediate(twin, os.path.join(work, "out", "twin.pptx"),
                  orders={rem.slide_key("twin", t.slides[0]): ["2", "0"]}, problems=problems,
                  deck="twin")
    yield "shapes sharing an id get no draft, and an order naming them isn't written", \
        ids is None and "share the id" in note and problems \
        and "more than one shape" in problems[0][1], (ids, note, problems)
    # The sidecar: ids by spaces, commas, or semicolons; anything else isn't
    # an order, and is said not to be.
    sidecar = os.path.join(work, "reading-order.csv")
    with open(sidecar, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.ORDER_COLUMNS, ["d/slide-256", "2, 4;5  6"],
                                  ["d/slide-257", ""], ["d/slide-258", "Title 1, TextBox 3"]])
    bad = []
    read = rem.order_rows(sidecar, bad)
    yield "reading-order rows: ids however separated, a blank kept, names refused and said", \
        read == {"d/slide-256": ["2", "4", "5", "6"], "d/slide-257": [], "d/slide-258": []} \
        and bad == [("d/slide-258", "Title")], (read, bad)
    # A run with the rows adopted: written, reported no more, a stale one named.
    rows[key[2]][1] = "2 4"                     # the title over the picture: refused
    with open(paths["reading_order"], "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.ORDER_COLUMNS] + [r for r in rows.values()]
                                 + [["order/slide-999", "2 4"]])
    target = type("Target", (), {"format": "source", "name": "fixed",
                                 "output_dir": os.path.join(folder, "fixed")})()
    reports["output_check"] = os.path.join(folder, "output-check.csv")
    said = []
    code = deckrun.run(folder, ["order.pptx"], [target], paths, reports, say=said.append)
    left = [r for r in rows_of(reports["output_check"]) if r[1] == "pptx-reading-order"]
    yield "adopted rows are written, the report goes, and only the slide that can't move is left", \
        code == 0 and not os.path.exists(reports["reading_order_new"]) \
        and "fixed: 5 slide(s) put in the reading order reading-order.csv gives." in said \
        and [r[0] for r in left] == ["slide 3"] and any(
            "the reading order for %s isn't written: 4 and 2 overlap" % key[2] in line
            for line in said), (said[-6:], left)
    yield "a row naming a slide no deck has is named", \
        any("1 row(s) of reading-order.csv match no slide" in line for line in said), said


def drafted(path, alts=None):
    """{slide number: (Order, Note)} of reading-order-new.csv's rows for a
    deck, as a run drafts them."""
    d = pptxparse.read(path)
    return {int(r[2].rsplit(" ", 1)[1]): (r[1], r[4])
            for r in deckrun.order_rows(path, os.path.basename(path), rem.deck_name(path), d, {},
                                        alts)}


def case_order_text(work):
    """Shapes that paint nothing but their text: two overlap only where
    their text areas do (each box less its insets), so a title after its
    body box in the tree, the two boxes a hairline apart or over each
    other, can be read first; a fill, an outline, or an effect of a
    shape's own, its layout's, or its style's, or text that doesn't wrap,
    keeps the boxes' rule."""
    head, low = (457200, 300000, 11000000, 1000000), 1300000

    def pair(name, overlap, body_xml=None, title_xml=None):
        """A slide whose title (2) follows its body (3) in the tree, the
        body's box overlapping the title's by overlap EMU."""
        return {"shapes": [body_xml or content(3, ["Body of " + name],
                                               box=(457200, low - overlap, 11000000, 4000000)),
                           title_xml or title(2, name, box=head)]}

    def boxes(name, a_xml, b_xml):
        """Text box 4 drawn after text box 5, which is above it."""
        return {"shapes": [b_xml, a_xml]}

    def tb(shape_id, text, y, height=600000, bodypr=None, extra=""):
        xml = textbox(shape_id, "TextBox %d" % shape_id, [text], (457200, y, 6000000, height))
        if bodypr:
            xml = xml.replace("<a:bodyPr/>", bodypr, 1)
        if extra:
            xml = xml.replace("</p:spPr>", "</p:spPr>" + extra, 1)
        return xml

    style = ('<p:style><a:lnRef idx="%s"><a:schemeClr val="accent1"/></a:lnRef>'
             '<a:fillRef idx="%s"><a:schemeClr val="accent1"/></a:fillRef>'
             '<a:effectRef idx="0"><a:schemeClr val="accent1"/></a:effectRef>'
             '<a:fontRef idx="minor"><a:schemeClr val="lt1"/></a:fontRef></p:style>')
    filled_title = title(2, "Own fill", box=head).replace(
        "</p:spPr>", '<a:solidFill><a:srgbClr val="FFFFCC"/></a:solidFill></p:spPr>', 1)
    shadow = tb(4, "Shadowed", 1899999).replace(
        "</a:prstGeom>", '</a:prstGeom><a:effectLst><a:outerShdw blurRad="50800" dist="38100" '
        'dir="2700000"><a:srgbClr val="000000"/></a:outerShdw></a:effectLst>', 1)
    zero = '<a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0"/>'
    path = deck(os.path.join(work, "text.pptx"), [
        pair("Hairline", 1),                                                       # 1
        pair("Half a millimeter", 16933),                                          # 2
        pair("Over", 600000),                                                      # 3
        pair("Own fill", 1, title_xml=filled_title),                               # 4
        boxes("Styled", tb(4, "Lower", 1899999, extra=style % (0, 1)),
              tb(5, "Upper", 1300000)),                                            # 5
        boxes("Unstyled", tb(4, "Lower", 1899999, extra=style % (0, 0)),
              tb(5, "Upper", 1300000)),                                            # 6
        boxes("Shadow", shadow, tb(5, "Upper", 1300000)),                          # 7
        boxes("No insets", tb(4, "Lower", 1880000, bodypr=zero),
              tb(5, "Upper", 1300000, bodypr=zero)),                               # 8
        boxes("No wrap", tb(4, "Lower", 1899999, bodypr='<a:bodyPr wrap="none"/>'),
              tb(5, "Upper", 1300000)),                                            # 9
        boxes("Touching", tb(4, "Lower", 1900000), tb(5, "Upper", 1300000)),       # 10
        boxes("Empty", tb(4, "Lower", 1300000).replace("<a:t>Lower</a:t>", "<a:t> </a:t>"),
              tb(5, "Upper", 1300000)),                                            # 11
    ])
    d = pptxparse.read(path)
    first = d.slides[0].shapes
    yield "a placeholder and a text box with no fill, outline, or effect paint only their text, " \
        "held by the default insets; a style's fill or a shadow paints", \
        [(s.paints, s.insets) for s in first] == [(False, pptxparse.DEFAULT_INSETS)] * 2 \
        and d.slides[4].shapes[1].paints and not d.slides[5].shapes[1].paints \
        and d.slides[6].shapes[1].paints and d.slides[7].shapes[0].insets == (0, 0, 0, 0) \
        and d.slides[8].shapes[1].insets is None, \
        [[(s.id, s.paints, s.insets) for s in slide.shapes] for slide in d.slides]
    orders = {rem.slide_key("text", slide): (["2", "3"] if slide.number <= 4 else ["4", "5"])
              for slide in d.slides}
    problems = []
    counts = rem.remediate(path, os.path.join(work, "text-out.pptx"), orders=orders,
                           problems=problems, deck="text")
    refused = sorted(int(k.rsplit("-", 1)[1]) - 255 for k, _why in problems)
    yield "a title after its body, the boxes a hairline or half a millimeter over each other, " \
        "is read first; so are text boxes that touch, or one holding no text", \
        all(n not in refused for n in (1, 2, 6, 10, 11)), (refused, problems)
    yield "but not where the text areas meet, or one paints a fill of its own or its style's, " \
        "a shadow, or text that doesn't wrap", refused == [3, 4, 5, 7, 8, 9] \
        and counts["orders"] == 5, (refused, problems)
    # A fill the layout's placeholder gives paints as the slide's own does.
    layout = layout_xml().replace(
        '<p:spPr>%s</p:spPr>' % xfrm(*BODY_BOX),
        '<p:spPr>%s<a:solidFill><a:srgbClr val="EEEEEE"/></a:solidFill></p:spPr>'
        % xfrm(*BODY_BOX), 1)
    inherited = deck(os.path.join(work, "inherited.pptx"), [pair("Layout's fill", 1)],
                     layout=layout)
    e = pptxparse.read(inherited)
    problems = []
    counts = rem.remediate(inherited, os.path.join(work, "inherited-out.pptx"), problems=problems,
                           orders={rem.slide_key("inherited", e.slides[0]): ["2", "3"]},
                           deck="inherited")
    yield "a fill the layout's placeholder gives the body keeps the boxes' rule", \
        "solidFill" in layout and e.slides[0].shapes[0].paints and len(problems) == 1 \
        and "3 and 2 overlap" in problems[0][1], (problems, [s.paints for s in e.slides[0].shapes])
    # The draft reads the title first where it can.
    folder = os.path.join(work, "run")
    os.makedirs(folder)
    shutil.copy(path, folder)
    reports = {k: os.path.join(folder, v) for k, v in (
        ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("reading_order_new", "reading-order-new.csv"),
        ("slides_check", "check.csv"))}
    paths = {name: os.path.join(folder, name.replace("_", "-") + ".csv")
             for name in ("image_alt", "table_headers", "slide_titles", "reading_order")}
    deckrun.run(folder, ["text.pptx"], [], paths, reports, check_only=True, say=lambda _l: None)
    rows = {r[0]: r for r in rows_of(reports["reading_order_new"])}
    drafted = {int(k.rsplit("-", 1)[1]) - 255: r[1] for k, r in rows.items()}
    yield "the report drafts the title first for the hairline's slides, and none where the " \
        "boxes' rule holds", drafted.get(1) == "2 3" and drafted.get(2) == "2 3" \
        and drafted.get(3) == "" and drafted.get(4) == "", drafted


def case_draft(work):
    inch = 914400
    top = (457200, 100000, 8000000, 700000)
    rows = [textbox(10 + n, "TextBox %d" % (10 + n), ["Point %d" % (6 - n)],
                    (457200, 5000000 - n * 800000, 4000000, 500000)) for n in range(6)]
    path = deck(os.path.join(work, "drafts.pptx"), [
        # 1: two columns side by side, their tops either side of a quarter
        # inch, the left one lower; the title read last
        {"shapes": [textbox(5, "Left column", ["Benefits"],
                            (457200, int(1.26 * inch), 5000000, 3000000)),
                    textbox(4, "Right column", ["Costs"], (6400000, int(1.20 * inch), 5000000, 3000000)),
                    title(2, "Columns", box=top)]},
        # 2: a line wholly above a text box, beside it and not over it,
        # read after it
        {"shapes": [title(2, "A line", box=top),
                    textbox(4, "TextBox 3", ["Words"], (457200, 3100000, 4000000, 500000)),
                    line(5, (5000000, 3000000, 2000000, 0))]},
        # 3: a footnote a decorative picture is drawn over, which keeps it
        # ahead of the picture and so of everything, then six points laid
        # out bottom up, and the title last
        {"shapes": [textbox(3, "Footnote", ["X"], (457200, 6000000, 3000000, 400000)),
                    pic(4, "rId2", (457200, 5900000, 3000000, 600000), decorative=True)]
         + rows + [title(2, "Points", box=top)],
         "images": {"rId2": png(12, 12, 12)}},
        # 4: three shapes laid out in a circle: the first above the second,
        # the second left of the third, the third left of the first
        {"shapes": [title(2, "Round", box=top),
                    textbox(4, "TextBox 3", ["A"], (8000000, 1000000, 2000000, 1000000)),
                    textbox(5, "TextBox 4", ["B"], (457200, 4000000, 2000000, 1000000)),
                    textbox(6, "TextBox 5", ["C"], (4000000, 1000000, 2000000, 4500000))]},
        # 5: more shapes to read than a draft takes, bottom up
        {"shapes": [rect(10 + n, "Rectangle %d" % n, (100000 + (n % 20) * 500000,
                                                      6000000 - (n // 20) * 500000, 300000, 300000))
                    for n in range(pptxorder.DRAFT_LIMIT + 1)] + [title(2, "Many", box=top)]},
        # 6: two lines at the left, and a tall box over both at the right of
        # them, which neither is laid out before; below them, a line wholly
        # left of the box, laid out before it once the two above are read
        {"shapes": [textbox(4, "TextBox 3", ["First"], (457200, 1000000, 3000000, 300000)),
                    textbox(5, "TextBox 4", ["Second"], (457200, 1500000, 3000000, 300000)),
                    textbox(6, "TextBox 5", ["Beside"], (3000000, 1000000, 3000000, 2000000)),
                    textbox(7, "TextBox 6", ["Third"], (457200, 2100000, 2393000, 300000)),
                    title(2, "Counted", box=top)]},
        # 7: a decorative picture between a line at the foot and one at the
        # head, drawn under the head's, which so can't be read first
        {"shapes": [textbox(4, "TextBox 3", ["Foot"], (457200, 5000000, 3000000, 500000)),
                    pic(5, "rId2", (457200, 1500000, 3000000, 900000), decorative=True),
                    textbox(6, "TextBox 5", ["Head"], (457200, 1400000, 3000000, 500000))],
         "images": {"rId2": png(13, 13, 13)}},
    ])
    found = drafted(path)
    yield "two columns whose tops straddle a quarter inch are read left first", \
        found.get(1, ("",))[0] == "2 5 4", found.get(1)
    yield "a line wholly above a text box beside it is read first, as the check has it", \
        found.get(2, ("",))[0] == "2 5 4", found.get(2)
    yield "a slide whose order is pinned at one end is still drafted: the rest as laid out", \
        found.get(3, ("",))[0] == "3 2 15 14 13 12 11 10" and "3 before 4" in found[3][1], \
        found.get(3)
    yield "shapes laid out in a circle get no draft, and the note says why", \
        found.get(4, ("x",))[0] == "" and "No order reads every shape after those above it and " \
        "to its left" in found[4][1], found.get(4)
    yield "the layout's order counts only the shapes not yet read before each", \
        found.get(6, ("",))[0] == "2 4 5 7 6", found.get(6)
    yield "a shape a picture that isn't read is drawn under stays after it", \
        found.get(7, ("x",))[0] == "" and "5 before 6" in found[7][1], found.get(7)
    yield "a slide with more shapes than a draft takes gets a note in place of one", \
        found.get(5, ("x",))[0] == "" and "With %d shapes to read, no order is drafted" % (
            pptxorder.DRAFT_LIMIT + 2) in found[5][1], found.get(5)
    d = pptxparse.read(path)
    yield "the check finds each slide, and lays out the columns as the draft does", \
        [s.number for s in d.slides if pptxcheck.reading_order(s, d.width, d.height)] \
        == [1, 2, 3, 4, 5, 6, 7] and [s.id for s in pptxcheck.reading_order(
            d.slides[0], d.width, d.height)[1]] == ["2", "5", "4"] \
        and [s.id for s in pptxcheck.reading_order(d.slides[5], d.width, d.height)[1]] \
        == ["2", "4", "5", "7", "6"], ""
    # Every draft, written, reads in order, and nothing overlapping swapped.
    orders = {rem.slide_key("drafts", d.slides[n - 1]): order.split()
              for n, (order, _note) in found.items() if order}
    problems = []
    out = os.path.join(work, "out", "drafts.pptx")
    counts = rem.remediate(path, out, orders=orders, problems=problems, deck="drafts")
    e = pptxparse.read(out)
    yield "each draft is written as it stands, and the copy's check finds those slides in order", \
        counts["orders"] == 4 and not problems \
        and [s.number for s in e.slides if pptxcheck.reading_order(s, e.width, e.height)] \
        == [3, 4, 5, 7], (counts, problems)
    # Whether the shapes left can still go somewhere: an overlap's order
    # carried forward, and backward, through the slots each can take.
    later = pptxorder._fits({1, 2, 3}, 1, 4, {1: 2, 2: 0, 3: 2}, {1: 3, 2: 3, 3: 3},
                            {1: [], 2: [1], 3: []}, {1: [2], 2: [], 3: []})
    sooner = pptxorder._fits({1, 2, 3}, 0, 3, {1: 0, 2: 0, 3: 0}, {1: 2, 2: 1, 3: 1},
                             {1: [], 2: [1], 3: []}, {1: [2], 2: [], 3: []})
    room = pptxorder._fits({1, 2, 3}, 0, 3, {1: 0, 2: 0, 3: 0}, {1: 2, 2: 1, 3: 2},
                           {1: [], 2: [1], 3: []}, {1: [2], 2: [], 3: []})
    yield "the search knows when the shapes left can't all go after those they're drawn over", \
        later is False and sooner is False and room is True, (later, sooner, room)
    # The picture under the title, marked decorative in the image-alt
    # sidecar, isn't read, and the slide leaves the report.
    under = order_deck(os.path.join(work, "order.pptx"))
    picture = pptxparse.read(under).slides[2].shapes[0]
    plain, decided = drafted(under), drafted(under, {rem.image_key(picture.image[1]): None})
    yield "a picture the image-alt sidecar marks decorative isn't read, so its slide is in order", \
        3 in plain and sorted(decided) == [n for n in sorted(plain) if n != 3], \
        (sorted(plain), sorted(decided))
    shared = deck(os.path.join(work, "shared.pptx"), [
        {"shapes": [pic(4, "rId2", (0, 0, 12192000, 6858000), "A classroom"),
                    rect(4, "Rectangle 3", (100000, 6000000, 100000, 100000), decorative=True),
                    title(2, "Class")], "images": {"rId2": GREEN}}])
    image = pptxparse.read(shared).slides[0].shapes[0].image[1]
    yield "but not one whose id another shape has, which a copy leaves as it is", \
        1 in drafted(shared, {rem.image_key(image): None}), ""


def case_order_limit(work):
    """A slide of more shapes to read than pptxorder.CHECK_LIMIT isn't
    compared with its layout, each pair of shapes with each other, which a
    stranger's slide of thousands made cost their square in time and
    memory; the check notes it instead, and no order is drafted. And a
    decided order is held to what it moves, its pairs with the shapes that
    move alone checked for what's drawn over what."""
    top = (457200, 100000, 8000000, 700000)

    def column(count, first=10):
        # Bottom up, so every pair is read in the opposite order from the
        # layout's.
        return [textbox(first + n, "TextBox %d" % n, ["Word %d" % n],
                        (100000 + (n % 40) * 220000, 6500000 - (n // 40) * 25000, 200000, 20000))
                for n in range(count)] + [title(2, "Many", box=top)]
    limit = pptxorder.CHECK_LIMIT
    path = deck(os.path.join(work, "limit.pptx"),
                [{"shapes": column(limit)}, {"shapes": column(limit - 1)}])
    d = pptxparse.read(path)
    found = [(f.check, f.where, f.detail) for f in pptxcheck.check(d)
             if f.check.startswith("pptx-reading-order")]
    yield "past the limit a slide is noted, not compared, and no order is drafted for it; at " \
        "the limit it's compared, as before", found == [
            ("pptx-reading-order-unchecked", "slide 1",
             "%d shapes to read, more than the check compares (%d)" % (limit + 1, limit)),
            ("pptx-reading-order", "slide 2", found[-1][2] if found else None)] \
        and sorted(drafted(path)) == [2], (found[:2], sorted(drafted(path)))
    big = deck(os.path.join(work, "big.pptx"), [{"shapes": column(8000)}])
    started = time.process_time()
    d = pptxparse.read(big)
    checks = sorted({f.check for f in pptxcheck.check(d) if f.where == "slide 1"})
    rows = drafted(big)
    took = time.process_time() - started
    yield "a slide of 8,000 shapes to read read, checked, and drafted for in time (comparing " \
        "every pair had taken 45 seconds)", \
        "pptx-reading-order-unchecked" in checks and "pptx-reading-order" not in checks \
        and rows == {} and took < 40, (checks, rows, round(took, 2))
    # A decided order naming two shapes of the 8,000, the last of a row and
    # the first of the next, which don't overlap: the pairs checked for
    # what's drawn over what are those with the two in them (8 million
    # pairs, 2.2 seconds, had been checked).
    kids = pptxorder.tree(read_part(big, "ppt/slides/slide1.xml"), d.slides[0])
    started = time.process_time()
    arrangement, why = pptxorder.arrange(kids, ["50", "49"])
    took = time.process_time() - started
    problems = []
    counts = rem.remediate(big, os.path.join(work, "out", "big.pptx"),
                           orders={rem.slide_key("big", d.slides[0]): ["50", "49"]},
                           problems=problems, deck="big")
    yield "and a decided order for two of them checked in time, and written", \
        arrangement is not None and why is None and took < 0.5 and counts["orders"] == 1 \
        and not problems, (why, round(took, 2), counts["orders"], problems)


def styled_title(shape_id, paragraphs):
    """A title placeholder whose paragraphs are given as XML."""
    return ("<p:sp>%s<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>"
            % (nv("sp", shape_id, "Title %s" % shape_id, ph='<p:ph type="title"/>'),
               "".join(paragraphs)))


MEAN = ('<a:p><a:r><a:rPr lang="en-US"/><a:t>The mean of </a:t></a:r><a14:m xmlns:a14="'
        'http://schemas.microsoft.com/office/drawing/2010/main"><m:oMath xmlns:m="http://schemas.'
        'openxmlformats.org/officeDocument/2006/math"><m:r><m:t>x</m:t></m:r></m:oMath></a14:m>'
        '<a:endParaRPr lang="en-US"/></a:p>')


def case_retitle(work):
    bold = '<a:p><a:r><a:rPr lang="en-US" b="1"/><a:t>Demand</a:t></a:r></a:p>'
    two = ('<a:p><a:pPr algn="ctr"/><a:r><a:rPr lang="en-US"/><a:t>Market </a:t></a:r>'
           '<a:r><a:rPr lang="en-US" i="1"/><a:t>Demand</a:t></a:r>'
           '<a:endParaRPr lang="en-US" dirty="0"/></a:p>')
    path = deck(os.path.join(work, "titles.pptx"), [
        {"shapes": [styled_title(2, [bold])]},
        {"shapes": [styled_title(2, [bold])]},
        {"shapes": [styled_title(2, [two])]},
        {"shapes": [styled_title(2, ['<a:p><a:r><a:t>Market</a:t></a:r></a:p>',
                                     '<a:p><a:r><a:t>Demand</a:t></a:r></a:p>'])]},
        {"shapes": [alternate(styled_title(2, [bold]), styled_title(2, [bold]))]},
        {"shapes": [styled_title(2, [bold.replace("Demand", "demand.")])]},
        {"shapes": [styled_title(2, [bold]), rect(2, "Rectangle 1", (0, 1600200, 10, 10))]},
        {"shapes": [styled_title(2, ['<a:p><a:r><a:t>Supply</a:t></a:r></a:p>',
                                     '<a:p><a:r><a:t>and more</a:t></a:r></a:p>'])]},
        {"shapes": [styled_title(2, ['<a:p><a:r><a:t>Supply</a:t></a:r></a:p>',
                                     '<a:p><a:r><a:t>and more</a:t></a:r></a:p>'])]},
        {"shapes": [styled_title(2, ['<a:p><a:r><a:t>Elasticity of demand</a:t></a:r></a:p>'])]},
        {"shapes": [styled_title(2, [MEAN])]},
        {"shapes": [styled_title(2, [MEAN])]},
    ])
    d = pptxparse.read(path)
    rows = deckrun.repeated_titles("titles.pptx", "titles", d, {})
    yield "each slide titled as one before it gets a row, drafted with its number among them", \
        [r[:2] for r in rows] == [
            ["titles/slide-257", "Demand (2)"], ["titles/slide-259", "Market Demand (2)"],
            ["titles/slide-260", "Demand (3)"], ["titles/slide-261", "demand. (4)"],
            ["titles/slide-262", "Demand (5)"], ["titles/slide-264", "Supply and more (2)"],
            ["titles/slide-267", "The mean of x (2)"]] and all(r[3] == "TI" for r in rows), rows
    key = [rem.slide_key("titles", s) for s in d.slides]
    titles = {key[1]: "Demand (2)", key[2]: "Shifts in <demand> & supply",
              key[3]: "Market Demand (2)", key[4]: "Demand (3)", key[5]: "demand.",
              key[6]: "Demand (4)", key[7]: "Elasticity", key[9]: "Price elasticity",
              key[11]: "The mean of x (2)"}
    out, counts = remediated(work, "titles.pptx", path, titles=titles)
    e = pptxparse.read(out)
    second = read_part(out, "ppt/slides/slide2.xml")
    yield "what a new title adds to the old goes after its last run, in that run's formatting", \
        '<a:t>Demand</a:t></a:r><a:r><a:rPr lang="en-US" b="1"/><a:t> (2)</a:t></a:r></a:p>' \
        in second and e.slides[1].title == "Demand (2)", second[second.find("<p:txBody>"):][:300]
    third = read_part(out, "ppt/slides/slide3.xml")
    yield "a new title that doesn't begin with the old is one run, in the first run's and the " \
        "first paragraph's formatting, escaped", \
        '<a:p><a:pPr algn="ctr"/><a:r><a:rPr lang="en-US"/><a:t>Shifts in &lt;demand&gt; &amp; ' \
        'supply</a:t></a:r><a:endParaRPr lang="en-US" dirty="0"/></a:p></p:txBody>' in third \
        and e.slides[2].title == "Shifts in <demand> & supply", \
        third[third.find("<p:txBody>"):][:400]
    fourth = read_part(out, "ppt/slides/slide4.xml")
    yield "a title of two paragraphs keeps them, its addition after the last run", \
        fourth.count("<a:p>") == 2 and '<a:t>Demand</a:t></a:r><a:r><a:t> (2)</a:t></a:r>' \
        in fourth and e.slides[3].title == "Market Demand (2)", \
        fourth[fourth.find("<p:txBody>"):][:400]
    eighth = read_part(out, "ppt/slides/slide8.xml")
    yield "and in place of every paragraph of the old title", \
        eighth.count("<a:p>") == 1 and "<a:t>Elasticity</a:t>" in eighth \
        and "Supply" not in eighth and "and more" not in eighth, \
        eighth[eighth.find("<p:txBody>"):][:300]
    yield "a title in AlternateContent is replaced in its Choice and its Fallback", \
        read_part(out, "ppt/slides/slide5.xml").count("<a:t> (3)</a:t>") == 2, ""
    yield "a row giving the title as it is keeps it, and a title whose id repeats is left", \
        read_part(out, "ppt/slides/slide6.xml") == read_part(path, "ppt/slides/slide6.xml") \
        and read_part(out, "ppt/slides/slide7.xml") == read_part(path, "ppt/slides/slide7.xml") \
        and counts["retitled"] == 6 and counts["skipped"] == 1, counts
    twelfth = read_part(out, "ppt/slides/slide12.xml")
    yield "what a new title adds goes after an equation that ends the old", \
        '</a14:m><a:r><a:rPr lang="en-US"/><a:t> (2)</a:t></a:r><a:endParaRPr' in twelfth \
        and e.slides[11].title == "The mean of x (2)", twelfth[twelfth.find("<p:txBody>"):][:500]
    # A row for a slide whose title is its own alone: the author's stands.
    folder = os.path.join(work, "titles-run")
    os.makedirs(folder)
    shutil.copy(path, folder)
    sidecar = os.path.join(folder, "slide-titles.csv")
    with open(sidecar, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TITLE_COLUMNS] + [[k, v] for k, v in titles.items()])
    said = []
    deckrun.run(folder, ["titles.pptx"], [],
                {"slide_titles": sidecar, "image_alt": os.path.join(folder, "image-alt.csv"),
                 "table_headers": os.path.join(folder, "table-headers.csv")},
                {k: os.path.join(folder, v) for k, v in (
                    ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
                    ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"))},
                check_only=True, say=said.append)
    yield "a row for a slide with a title no other slide has isn't used, and the run says so", \
        read_part(out, "ppt/slides/slide10.xml") == read_part(path, "ppt/slides/slide10.xml") \
        and counts["titles_kept"] == 1 and deckrun.kept_titles("titles", d, titles) == [key[9]] \
        and any("1 row(s) of slide-titles.csv aren't used: each is for a slide with a title of " \
                "its own that no other slide in its deck has, which its copy keeps " \
                "(titles/slide-265)." in line for line in said), (counts, said)
    found = pptxcheck.check(e)
    yield "the copy's slides titled alike are only those the sidecar left alike", \
        [f.detail for f in found if f.check == "pptx-duplicate-title"] == [
            "3 slides titled demand"], [(f.check, f.detail) for f in found]


# A master whose title is centered, 44 points, in the headings' font, over
# a yellow fill, its text anchored in the middle with no insets; and a
# layout with no title placeholder, whose heading is a body placeholder
# (idx 10) of 72-point bold.
HEADING_BOX = (457200, 457200, 8229600, 914400)
TITLE_STYLE = ('<a:lvl1pPr algn="ctr"><a:lnSpc><a:spcPct val="90000"/></a:lnSpc><a:spcBef>'
               '<a:spcPct val="0"/></a:spcBef><a:buNone/><a:defRPr sz="4400" kern="1200">'
               '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mj-lt"/>'
               '<a:ea typeface="+mj-ea"/><a:cs typeface="+mj-cs"/></a:defRPr></a:lvl1pPr>')
BODY_STYLE = ('<a:lvl1pPr marL="228600" indent="-228600" algn="l"><a:spcBef><a:spcPts val="1000"/>'
              '</a:spcBef><a:buFont typeface="Arial"/><a:buChar char="o"/><a:defRPr sz="2800" '
              'kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin '
              'typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr>'
              '</a:lvl1pPr><a:lvl2pPr marL="685800" indent="-228600" algn="l"><a:buChar char="-"/>'
              '<a:defRPr sz="2400"/></a:lvl2pPr>')
THEMED = ('<p:style><a:lnRef idx="2"><a:schemeClr val="accent1"/></a:lnRef><a:fillRef idx="1">'
          '<a:schemeClr val="accent1"/></a:fillRef><a:effectRef idx="0"><a:schemeClr '
          'val="accent1"/></a:effectRef><a:fontRef idx="minor"><a:schemeClr val="lt1"/>'
          '</a:fontRef></p:style>')


def banner_master():
    title_ph = ('<p:sp>%s<p:spPr>%s<a:solidFill><a:srgbClr val="FFFF00"/></a:solidFill></p:spPr>'
                '<p:txBody><a:bodyPr vert="horz" lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr">'
                '<a:normAutofit/></a:bodyPr><a:lstStyle/><a:p/></p:txBody></p:sp>'
                % (nv("sp", 2, "Title Placeholder 1", ph='<p:ph type="title"/>'), xfrm(*TITLE_BOX)))
    body_ph = ('<p:sp>%s<p:spPr>%s</p:spPr><p:txBody><a:bodyPr vert="horz" lIns="91440" '
               'tIns="45720" rIns="91440" bIns="45720"><a:normAutofit/></a:bodyPr><a:lstStyle>'
               '<a:lvl1pPr><a:defRPr sz="3000"/></a:lvl1pPr></a:lstStyle><a:p/></p:txBody></p:sp>'
               % (nv("sp", 3, "Text Placeholder 2", ph='<p:ph type="body" idx="1"/>'),
                  xfrm(*BODY_BOX)))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sldMaster %s><p:cSld>'
            '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            '</p:nvGrpSpPr><p:grpSpPr/>%s%s</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" '
            'bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
            'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
            'folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
            '</p:sldLayoutIdLst><p:txStyles><p:titleStyle>%s</p:titleStyle><p:bodyStyle>%s'
            '</p:bodyStyle><p:otherStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr>'
            '<a:lvl1pPr algn="r"><a:defRPr sz="1000"/></a:lvl1pPr></p:otherStyle></p:txStyles>'
            '</p:sldMaster>' % (NS, title_ph, body_ph, TITLE_STYLE, BODY_STYLE))


def banner_layout():
    heading = ('<p:sp>%s<p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle><a:lvl1pPr marL="0" '
               'indent="0"><a:buNone/><a:defRPr sz="7200" b="1"><a:latin typeface="Avenir Next"/>'
               '</a:defRPr></a:lvl1pPr></a:lstStyle><a:p/></p:txBody></p:sp>'
               % (nv("sp", 2, "Text Placeholder 1", ph='<p:ph type="body" sz="quarter" idx="10"/>'),
                  xfrm(*HEADING_BOX)))
    # A second body placeholder, which a slide's matches by its idx alone.
    subhead = ('<p:sp>%s<p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle><a:lvl1pPr>'
               '<a:defRPr sz="3600" i="1"/></a:lvl1pPr></a:lstStyle><a:p/></p:txBody></p:sp>'
               % (nv("sp", 4, "Text Placeholder 3", ph='<p:ph type="body" sz="quarter" idx="11"/>'),
                  xfrm(457200, 1371600, 8229600, 457200)))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sldLayout %s '
            'preserve="1"><p:cSld name="Banner"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>%s%s%s</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
            % (NS, heading, subhead, content(3, [], box=BODY_BOX)))


def banner_heading(shape_id, text, idx=10):
    """A slide's heading in one of the layout's body placeholders, placed
    by the layout, its formatting all inherited."""
    return ('<p:sp>%s<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" '
            'dirty="0"/><a:t>%s</a:t></a:r></a:p></p:txBody></p:sp>'
            % (nv("sp", shape_id, "Text Placeholder %s" % shape_id,
                  ph='<p:ph type="body" sz="quarter" idx="%d"/>' % idx), esc(text)))


def heading_box(shape_id, text, style=""):
    """A heading in a text box, 40-point bold, inheriting the rest."""
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%s" name="TextBox %s"/><p:cNvSpPr txBox="1"/><p:nvPr/>'
            '</p:nvSpPr><p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>%s'
            '<p:txBody><a:bodyPr wrap="square" rtlCol="0"><a:spAutoFit/></a:bodyPr><a:lstStyle/>'
            '<a:p><a:r><a:rPr lang="en-US" sz="4000" b="1" dirty="0"/><a:t>%s</a:t></a:r></a:p>'
            '</p:txBody></p:sp>' % (shape_id, shape_id, xfrm(*HEADING_BOX), style, esc(text)))


def looks(path, part, shape_id):
    """What a shape's paragraphs and runs look like: each one's properties
    as they come out of its chain (pptxtitle.effective()), over the
    defaults, all but its language and proofing marks."""
    with zipfile.ZipFile(path) as z:
        xml = z.read(part).decode("utf-8")
        layout = z.read("ppt/slideLayouts/slideLayout1.xml").decode("utf-8")
        master = z.read("ppt/slideMasters/slideMaster1.xml").decode("utf-8")
        pres = z.read("ppt/presentation.xml").decode("utf-8")
    return looks_of(xml, shape_id, layout, master, pres)


def looks_of(xml, shape_id, layout, master, pres, theme=None):
    def flat(props, attrs, groups):
        out = dict(attrs)
        out.update(props.attrs)
        out.update({"<%s>" % k: v for k, v in dict(groups, **props.groups).items()})
        for k in ("lang", "dirty", "err", "lvl"):
            out.pop(k, None)
        return out
    return [(flat(p, pptxtitle.P_ATTR_DEFAULTS, pptxtitle.P_GROUP_DEFAULTS),
             [flat(r, pptxtitle.R_ATTR_DEFAULTS, pptxtitle.R_GROUP_DEFAULTS) for r in runs])
            for p, runs in pptxtitle.effective(xml, shape_id, layout, master, pres, theme)]


class CopyTarget:
    """A format: source target, as a run's copies are written for one,
    with settings of its own."""
    name, format = "copies", "source"

    def __init__(self, folder, settings=None):
        self.output_dir = os.path.join(folder, "copies")
        self.settings = settings or {}

    def __getitem__(self, key):
        return self.settings[key]


def case_set_title(work):
    long_text = "A heading that goes on " + "and on " * 30
    path = deck(os.path.join(work, "banner.pptx"), [
        {"shapes": [banner_heading(2, "Market Basics"), content(3, ["Supply", "Demand"])]},
        {"shapes": [heading_box(4, "Chapter One"), content(3, ["Why it matters"])]},
        {"shapes": [banner_heading(2, "Market Basics"), content(3, ["More"])]},
        {"shapes": [banner_heading(2, "Pros & Cons")]},
        {"shapes": [group(5, [textbox(6, "TextBox 6", ["Grouped"], HEADING_BOX)], HEADING_BOX),
                    content(3, ["Under a grouped heading"])]},
        {"shapes": [banner_heading(2, "Twice"), rect(2, "Rectangle 1", (0, 6000000, 10, 10))]},
        {"shapes": [alternate(banner_heading(2, "Both"), banner_heading(2, "Both"))]},
        {"shapes": [heading_box(4, "Styled", THEMED), content(3, ["Under a styled heading"])]},
        {"shapes": [banner_heading(2, "Elasticity")]},
        {"shapes": [title(5, ""), heading_box(4, "Placed")]},
        {"shapes": [banner_heading(2, long_text)]},
        {"shapes": [title(5, "Summary")]},
        {"shapes": [banner_heading(2, "Summary"), content(3, ["Again"])]},
        {"shapes": [banner_heading(2, "Subhead", idx=11)]},
    ], layout=banner_layout(), master=banner_master())
    d = pptxparse.read(path)
    rows = deckrun.untitled_rows("banner.pptx", "banner", d, {})
    key = [rem.slide_key("banner", s) for s in d.slides]
    yield "each slide with no title is drafted from its heading, numbered as a title is when " \
        "an earlier slide has it", \
        [r[1] for r in rows] == ["Market Basics", "Chapter One", "Market Basics (2)",
                                 "Pros & Cons", "", "", "Both", "Styled", "Elasticity", "", "",
                                 "Summary (2)", "Subhead"] \
        and [r[3] for r in rows] == ["TI" if r[1] else "" for r in rows], [r[:4] for r in rows]
    yield "a draft's source names the shape it's drafted from", \
        rows[0][2] == "banner.pptx slide 1, layout Banner, its heading in Text Placeholder 2" \
        and rows[4][2] == "banner.pptx slide 5, layout Banner", (rows[0][2], rows[4][2])
    yield "a shape that takes its look from the theme is read as styled; a text box isn't", \
        d.slides[7].shapes[0].styled and not d.slides[1].shapes[0].styled, ""
    titles = {key[0]: "Market Basics", key[1]: "Chapter One", key[2]: "Market Basics (2)",
              key[3]: "Pros & Cons", key[4]: "Grouped", key[5]: "Twice", key[6]: "Both",
              key[7]: "Styled", key[8]: "Price elasticity", key[9]: "Placed",
              key[10]: "A long slide", key[12]: "Summary (2)", key[13]: "Subhead"}
    out, counts = remediated(work, "banner.pptx", path, titles=titles)
    e = pptxparse.read(out)
    yield "a title that's a heading's text makes it the title in place; any other is added", \
        counts["titles_in_place"] == 7 and counts["titles"] == 6, counts
    yield "each slide reads back with its title, from its heading where it was", \
        [s.title for s in e.slides] == [
            "Market Basics", "Chapter One", "Market Basics (2)", "Pros & Cons", "Grouped",
            "Twice", "Both", "Styled", "Price elasticity", "Placed", "A long slide", "Summary",
            "Summary (2)", "Subhead"] \
        and [(e.slides[n].title_shape.id, e.slides[n].shapes.index(e.slides[n].title_shape))
             for n in (0, 1, 2, 3, 6, 12)] == [("2", 0), ("4", 0), ("2", 0), ("2", 0), ("2", 0),
                                                ("2", 0)], [s.title for s in e.slides]
    first = read_part(out, "ppt/slides/slide1.xml")
    sp = first[first.find('<p:cNvPr id="2"'):]
    yield "a placeholder heading becomes a title that matches no placeholder of the layout", \
        '<p:nvPr><p:ph type="title" idx="4294967295"/></p:nvPr>' in sp and 'type="body"' not in sp, \
        sp[:300]
    yield "what it inherited is written into its own list style, and what a title would " \
        "inherit and it didn't, as its default", \
        '<a:lvl1pPr marL="0" indent="0" algn="l"><a:lnSpc><a:spcPct val="100000"/></a:lnSpc>' \
        '<a:spcBef><a:spcPts val="1000"/></a:spcBef><a:buFont typeface="Arial"/><a:buNone/>' \
        '<a:defRPr lang="en-US" sz="7200" b="1" kern="1200"><a:solidFill><a:schemeClr ' \
        'val="tx1"/></a:solidFill><a:latin typeface="Avenir Next"/><a:ea typeface="+mn-ea"/>' \
        '<a:cs typeface="+mn-cs"/></a:defRPr></a:lvl1pPr><a:lvl2pPr marL="685800" ' \
        'indent="-228600" algn="l">' in sp, re.findall(r"<a:lstStyle>.{0,700}", sp)
    yield "and its text body's and shape's properties: its own, the layout's and master's, and " \
        "the defaults of what a title's have", \
        '<p:spPr>%s<a:noFill/></p:spPr><p:txBody><a:bodyPr vert="horz" lIns="91440" ' \
        'tIns="45720" rIns="91440" bIns="45720" anchor="t"><a:normAutofit/></a:bodyPr>' \
        % xfrm(*HEADING_BOX) in sp, sp[sp.find("<p:spPr"):][:400]
    second = read_part(out, "ppt/slides/slide2.xml")
    box = second[second.find('<p:cNvPr id="4"'):]
    yield "a text box's heading becomes a title too, locked as PowerPoint locks it", \
        '<p:cNvSpPr txBox="1"><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title" ' \
        'idx="4294967295"/></p:nvPr>' in box, box[:300]
    yield "inheriting what the presentation's default text style gives it, and the defaults of " \
        "what a title's chain gives", \
        '<a:bodyPr vert="horz" wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720" ' \
        'rtlCol="0" anchor="t"><a:spAutoFit/></a:bodyPr><a:lstStyle><a:lvl1pPr algn="l">' \
        '<a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcBef><a:spcPts val="0"/></a:spcBef>' \
        '<a:buNone/><a:defRPr lang="en-US" sz="1800" kern="0"><a:solidFill><a:schemeClr ' \
        'val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs ' \
        'typeface="+mn-cs"/></a:defRPr></a:lvl1pPr>' in box \
        and '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>' in box, \
        box[box.find("<p:spPr"):][:700]
    sub = read_part(out, "ppt/slides/slide14.xml")
    yield "a placeholder takes what it inherited from the layout's of its idx, not another of " \
        "its type", '<a:lvl1pPr marL="228600" indent="-228600" algn="l"><a:lnSpc><a:spcPct ' \
        'val="100000"/></a:lnSpc><a:spcBef><a:spcPts val="1000"/></a:spcBef><a:buFont ' \
        'typeface="Arial"/><a:buChar char="o"/><a:defRPr lang="en-US" sz="3600" i="1" ' \
        'kern="1200">' in sub, re.findall(r"<a:lstStyle>.{0,400}", sub)
    same = [(n, looks(path, "ppt/slides/slide%d.xml" % n, sid) == looks(
        out, "ppt/slides/slide%d.xml" % n, sid)) for n, sid in ((1, "2"), (2, "4"), (4, "2"),
                                                              (7, "2"), (14, "2"))]
    before = looks(path, "ppt/slides/slide1.xml", "2")
    yield "every paragraph and run looks as it did", \
        all(ok for _n, ok in same) and before[0][0]["algn"] == "l" \
        and before[0][1][0]["sz"] == "7200" and before[0][1][0]["b"] == "1", same
    # The placeholder made a title and nothing else: the master's title
    # style shows through, as it would in PowerPoint.
    with zipfile.ZipFile(path) as z:
        parts = [z.read(p).decode("utf-8") for p in (
            "ppt/slides/slide1.xml", "ppt/slideLayouts/slideLayout1.xml",
            "ppt/slideMasters/slideMaster1.xml", "ppt/presentation.xml")]
    bare = parts[0].replace('<p:ph type="body" sz="quarter" idx="10"/>', pptxtitle.TITLE_PH)
    shown = looks_of(bare, "2", *parts[1:])
    yield "where a placeholder made a title and nothing more would look like the master's title", \
        shown[0][0]["algn"] == "ctr" and shown[0][1][0]["sz"] == "4400" \
        and shown[0][1][0]["<latin>"] == '<a:latin typeface="+mj-lt"/>', shown[0]
    third = read_part(out, "ppt/slides/slide3.xml")
    yield "a number added to a heading's text goes after its last run, in that run's formatting", \
        '<a:t>Market Basics</a:t></a:r><a:r><a:rPr lang="en-US" dirty="0"/><a:t> (2)</a:t></a:r>' \
        in third and pptxtitle.TITLE_PH in third, third[third.find("<a:t>"):][:200]
    yield "a heading with an ampersand is matched by its text and stays escaped", \
        "<a:t>Pros &amp; Cons</a:t>" in read_part(out, "ppt/slides/slide4.xml"), ""
    yield "a heading in AlternateContent is made the title in its Choice and its Fallback", \
        read_part(out, "ppt/slides/slide7.xml").count(pptxtitle.TITLE_PH) == 2, ""
    ninth = read_part(out, "ppt/slides/slide9.xml")
    heading = re.search(r"<p:sp><p:nvSpPr><p:cNvPr id=\"2\".*?</p:sp>",
                        read_part(path, "ppt/slides/slide9.xml")).group(0)
    yield "a title that isn't a heading's text is added above the slide, the heading left as " \
        "it was", heading in ninth and e.slides[8].shapes[0].is_title \
        and e.slides[8].shapes[0].box.y < 0, [s.name for s in e.slides[8].shapes]
    yield "and so is one for a heading in a group, a heading whose id repeats, a styled one in " \
        "a deck with no theme, and one on a slide with an empty title placeholder, which takes " \
        "it", \
        all(e.slides[n].title_shape.box.y < 0 for n in (4, 5, 7, 9, 10)) \
        and e.slides[9].title_shape.id == "5" \
        and pptxtitle.TITLE_PH not in read_part(out, "ppt/slides/slide8.xml"), \
        [(n, e.slides[n].title_shape.id, e.slides[n].title_shape.box) for n in (4, 5, 7, 9, 10)]
    found = pptxcheck.check(e)
    with zipfile.ZipFile(out) as z:
        parses = all(ET.fromstring(z.read(n)) is not None for n in z.namelist()
                     if n.endswith(".xml"))
    yield "the copy's slides all have titles, none of them another's, and every part parses", \
        not {"pptx-slide-no-title", "pptx-duplicate-title"} & set(checks_of(found)) and parses, \
        checks_of(found)
    # A run's report: the drafts, and what a drafted title does.
    folder = os.path.join(work, "banner-run")
    os.makedirs(folder)
    shutil.copy(path, folder)
    said = []
    deckrun.run(folder, ["banner.pptx"], [],
                {"slide_titles": os.path.join(folder, "slide-titles.csv"),
                 "image_alt": os.path.join(folder, "image-alt.csv"),
                 "table_headers": os.path.join(folder, "table-headers.csv")},
                {k: os.path.join(folder, v) for k, v in (
                    ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
                    ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"))},
                check_only=True, say=said.append)
    yield "a run writes the drafts and says what a drafted title does", \
        [r[1] for r in rows_of(os.path.join(folder, "s.csv"))] == [r[1] for r in rows] \
        and any("A Title drafted from a slide's heading makes the heading its title, in place, " \
                "as PowerPoint's Set as Slide Title does" in line for line in said), said[-4:]
    # A slide the sidecar decides isn't drafted, and its title counts.
    decided = deckrun.untitled_rows("banner.pptx", "banner", d, {key[0]: "Market Basics"})
    yield "a slide the sidecar decides gets no row, and a later one is numbered after it", \
        [r[1] for r in decided][:2] == ["Chapter One", "Market Basics (2)"], decided[:2]
    # A copy's run says how many titles were made in place.
    with open(os.path.join(folder, "slide-titles.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TITLE_COLUMNS] + [[k, v] for k, v in titles.items()])
    said = []
    deckrun.run(folder, ["banner.pptx"], [CopyTarget(folder)],
                {"slide_titles": os.path.join(folder, "slide-titles.csv"),
                 "image_alt": os.path.join(folder, "image-alt.csv"),
                 "table_headers": os.path.join(folder, "table-headers.csv")},
                {k: os.path.join(folder, v) for k, v in (
                    ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
                    ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"))},
                say=said.append)
    yield "a run's copies say how many headings were made titles, and how many titles added", \
        any("7 slide(s) given the heading they show as their title, in place, 6 title(s) added " \
            "above their slides" in line for line in said), said[-3:]
    # set_as_title() itself refuses a shape in a group, one styled by the
    # theme in a deck whose theme it isn't given (this deck has none), and
    # a title.
    with zipfile.ZipFile(path) as z:
        inherited = [z.read(p).decode("utf-8") for p in (
            "ppt/slideLayouts/slideLayout1.xml", "ppt/slideMasters/slideMaster1.xml",
            "ppt/presentation.xml")]
        refused = [pptxtitle.set_as_title(z.read("ppt/slides/slide%d.xml" % n).decode("utf-8"),
                                          sid, *inherited)[1]
                   for n, sid in ((5, "6"), (8, "4"), (12, "5"))]
    yield "a shape in a group, one the theme styles with no theme to read, and a title aren't " \
        "made titles", \
        refused == [0, 0, 0], refused


# A theme's formatting scheme, as PowerPoint's Office theme of 2007 has it
# (python-pptx's default template's): three fills, lines, and effects,
# the third effect with a 3-D scene and shape, and three background fills.
FMT_SCHEME = (
    '<a:fmtScheme name="Office"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/>'
    '</a:solidFill><a:gradFill rotWithShape="1"><a:gsLst><a:gs pos="0"><a:schemeClr val="phClr">'
    '<a:tint val="50000"/></a:schemeClr></a:gs><a:gs pos="100000"><a:schemeClr val="phClr">'
    '<a:tint val="15000"/></a:schemeClr></a:gs></a:gsLst><a:lin ang="16200000" scaled="1"/>'
    '</a:gradFill><a:gradFill rotWithShape="1"><a:gsLst><a:gs pos="0"><a:schemeClr val="phClr">'
    '<a:tint val="100000"/><a:shade val="100000"/><a:satMod val="130000"/></a:schemeClr></a:gs>'
    '<a:gs pos="100000"><a:schemeClr val="phClr"><a:tint val="50000"/><a:shade val="100000"/>'
    '<a:satMod val="350000"/></a:schemeClr></a:gs></a:gsLst><a:lin ang="16200000" scaled="0"/>'
    '</a:gradFill></a:fillStyleLst><a:lnStyleLst><a:ln w="9525" cap="flat" cmpd="sng" '
    'algn="ctr"><a:solidFill><a:schemeClr val="phClr"><a:shade val="95000"/><a:satMod '
    'val="105000"/></a:schemeClr></a:solidFill><a:prstDash val="solid"/></a:ln><a:ln w="25400" '
    'cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:prstDash val="solid"/></a:ln><a:ln w="38100" cap="flat" cmpd="sng" algn="ctr">'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>'
    '</a:lnStyleLst><a:effectStyleLst><a:effectStyle><a:effectLst><a:outerShdw blurRad="40000" '
    'dist="20000" dir="5400000" rotWithShape="0"><a:srgbClr val="000000"><a:alpha val="38000"/>'
    '</a:srgbClr></a:outerShdw></a:effectLst></a:effectStyle><a:effectStyle><a:effectLst>'
    '<a:outerShdw blurRad="40000" dist="23000" dir="5400000" rotWithShape="0"><a:srgbClr '
    'val="000000"><a:alpha val="35000"/></a:srgbClr></a:outerShdw></a:effectLst></a:effectStyle>'
    '<a:effectStyle><a:effectLst><a:outerShdw blurRad="40000" dist="23000" dir="5400000" '
    'rotWithShape="0"><a:srgbClr val="000000"><a:alpha val="35000"/></a:srgbClr></a:outerShdw>'
    '</a:effectLst><a:scene3d><a:camera prst="orthographicFront"/><a:lightRig rig="threePt" '
    'dir="t"/></a:scene3d><a:sp3d><a:bevelT w="63500" h="25400"/></a:sp3d></a:effectStyle>'
    '</a:effectStyleLst><a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"><a:tint val="95000"/></a:schemeClr></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"><a:shade val="20000"/></a:schemeClr></a:solidFill>'
    '</a:bgFillStyleLst></a:fmtScheme>')


def with_theme(path):
    """A deck given a theme, as every deck PowerPoint saves has one: the
    master's, holding its formatting scheme (FMT_SCHEME)."""
    theme = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<a:theme xmlns:a="http://'
             'schemas.openxmlformats.org/drawingml/2006/main" name="Office Theme"><a:themeElements>'
             '<a:clrScheme name="Office"><a:dk1><a:srgbClr val="000000"/></a:dk1><a:lt1><a:srgbClr '
             'val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="1F497D"/></a:dk2><a:lt2><a:srgbClr '
             'val="EEECE1"/></a:lt2><a:accent1><a:srgbClr val="4F81BD"/></a:accent1><a:accent2>'
             '<a:srgbClr val="C0504D"/></a:accent2><a:accent3><a:srgbClr val="9BBB59"/></a:accent3>'
             '<a:accent4><a:srgbClr val="8064A2"/></a:accent4><a:accent5><a:srgbClr val="4BACC6"/>'
             '</a:accent5><a:accent6><a:srgbClr val="F79646"/></a:accent6><a:hlink><a:srgbClr '
             'val="0000FF"/></a:hlink><a:folHlink><a:srgbClr val="800080"/></a:folHlink>'
             '</a:clrScheme><a:fontScheme name="Office"><a:majorFont><a:latin typeface="Calibri"/>'
             '<a:ea typeface=""/><a:cs typeface=""/></a:majorFont><a:minorFont><a:latin '
             'typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>'
             '</a:fontScheme>%s</a:themeElements></a:theme>' % FMT_SCHEME)
    with zipfile.ZipFile(path) as z:
        members = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in members:
            if info.filename == "ppt/slideMasters/_rels/slideMaster1.xml.rels":
                data = data.replace(b"</Relationships>", (
                    '<Relationship Id="rIdT" Type="%stheme" Target="../theme/theme1.xml"/>'
                    '</Relationships>' % REL).encode("utf-8"))
            elif info.filename == "[Content_Types].xml":
                data = data.replace(b"</Types>", b'<Override PartName="/ppt/theme/theme1.xml" '
                                    b'ContentType="application/vnd.openxmlformats-officedocument.'
                                    b'theme+xml"/></Types>')
            z.writestr(info, data)
        z.writestr("ppt/theme/theme1.xml", theme)
    return path


def style_refs(fill=3, ln=1, effect=2, font="minor", color='<a:schemeClr val="accent1"/>',
               font_color='<a:schemeClr val="lt1"/>'):
    """A shape's p:style, as PowerPoint gives a rectangle it draws (fill 3,
    line 1, effect 2, the minor fonts in the light color)."""
    return ('<p:style><a:lnRef idx="%s">%s</a:lnRef><a:fillRef idx="%s">%s</a:fillRef>'
            '<a:effectRef idx="%s">%s</a:effectRef><a:fontRef idx="%s">%s</a:fontRef></p:style>'
            % (ln, color, fill, color, effect, color, font, font_color))


def styled_box(shape_id, text, refs, fill=""):
    """A heading in a shape PowerPoint draws, a rectangle styled by the
    theme, 40-point, its text centered down the shape, as PowerPoint draws
    one; fill, a fill of its own."""
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%s" name="Rectangle %s"/><p:cNvSpPr/><p:nvPr/>'
            '</p:nvSpPr><p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>%s</p:spPr>%s'
            '<p:txBody><a:bodyPr rtlCol="0" anchor="ctr"/><a:lstStyle/><a:p><a:r><a:rPr '
            'lang="en-US" sz="4000" dirty="0"/><a:t>%s</a:t></a:r></a:p></p:txBody></p:sp>'
            % (shape_id, shape_id, xfrm(*HEADING_BOX), fill, refs, esc(text)))


def shape_props(xml, shape_id):
    """{group: XML} of a slide shape's own spPr, and its p:style's XML."""
    start, end = pptxtitle._sp_spans(xml, shape_id)[0]
    sp = xml[start:end]
    sppr = pptxtitle._sub(sp, 0, ["p:spPr"])
    style = pptxtitle._sub(sp, 0, ["p:style"])
    return (dict(pptxtitle.Props.read(sp, sppr[0], pptxtitle.S_GROUPS).groups),
            sp[style[0]:style[1]] if style else None)


def case_styled_title(work):
    """A heading styled by the theme made a slide's title in place, as
    PowerPoint's Set as Slide Title made one (2026-11-13): its style kept,
    and what it refers to in the theme written out on it."""
    accent2 = '<a:schemeClr val="accent2"><a:lumMod val="75000"/></a:schemeClr>'
    slides = [
        # 1: as PowerPoint draws a rectangle
        {"shapes": [styled_box(4, "Drawn", style_refs()), content(3, ["Under it"])]},
        # 2: a fill of its own, which stays
        {"shapes": [styled_box(4, "Own fill", style_refs(),
                               fill='<a:solidFill><a:srgbClr val="00FF00"/></a:solidFill>')]},
        # 3: the third effect, with its 3-D scene, a background fill, no
        # line, a color with a change of its own, and the major fonts
        {"shapes": [styled_box(4, "Background", style_refs(
            fill=1003, ln=0, effect=3, font="major", color=accent2,
            font_color='<a:srgbClr val="112233"/>'))]},
        # 4: a fill the theme hasn't
        {"shapes": [styled_box(4, "Missing", style_refs(fill=9))]},
    ]
    path = with_theme(deck(os.path.join(work, "themed.pptx"), slides, layout=banner_layout(),
                           master=banner_master()))
    plain = deck(os.path.join(work, "themeless.pptx"), slides[:1], layout=banner_layout(),
                 master=banner_master())
    d = pptxparse.read(path)
    rows = deckrun.untitled_rows("themed.pptx", "themed", d, {})
    yield "a heading styled by the theme is drafted as a slide's title, as any heading is", \
        [r[1] for r in rows] == ["Drawn", "Own fill", "Background", "Missing"], rows
    key = [rem.slide_key("themed", s) for s in d.slides]
    titles = dict(zip(key, ("Drawn", "Own fill", "Background", "Missing")))
    out, counts = remediated(work, "themed.pptx", path, titles=titles)
    yield "it's made the title in place, but where the theme hasn't what its style refers to", \
        counts["titles_in_place"] == 3 and counts["titles"] == 1, counts
    e = pptxparse.read(out)
    yield "each such slide's title is the heading's text", \
        [s.title for s in e.slides] == ["Drawn", "Own fill", "Background", "Missing"], \
        [s.title for s in e.slides]
    before = [read_part(path, "ppt/slides/slide%d.xml" % n) for n in range(1, 4)]
    after = [read_part(out, "ppt/slides/slide%d.xml" % n) for n in range(1, 4)]
    drawn, style = shape_props(after[0], "4")
    gradient = FMT_SCHEME.split("</a:gradFill>")[1].split("<a:fillStyleLst>")[-1]
    yield "its style is kept, and the theme's third fill, first line, and second effect are " \
        "written on it in the reference's color, phClr's own changes kept", \
        style == shape_props(before[0], "4")[1] \
        and drawn["fill"] == gradient.replace('val="phClr"', 'val="accent1"') + "</a:gradFill>" \
        and drawn["ln"].startswith('<a:ln w="9525" cap="flat" cmpd="sng" algn="ctr"><a:solidFill>'
                                   '<a:schemeClr val="accent1"><a:shade val="95000"/>') \
        and drawn["effect"].startswith('<a:effectLst><a:outerShdw blurRad="40000" dist="23000"') \
        and "scene3d" not in drawn, drawn
    own, _style = shape_props(after[1], "4")
    yield "a fill of its own stays", own["fill"] == '<a:solidFill><a:srgbClr val="00FF00"/>' \
        '</a:solidFill>' and own["ln"].startswith('<a:ln w="9525"'), own
    third, _style = shape_props(after[2], "4")
    yield "a background fill, no line, and an effect's 3-D scene and shape are taken, a " \
        "color's own change before phClr's", \
        third["fill"] == '<a:solidFill><a:schemeClr val="accent2"><a:lumMod val="75000"/>' \
        '<a:shade val="20000"/></a:schemeClr></a:solidFill>' \
        and third["ln"] == "<a:ln><a:noFill/></a:ln>" and third["sp3d"].startswith("<a:sp3d>") \
        and third["scene3d"].startswith("<a:scene3d>"), third
    with zipfile.ZipFile(path) as z:
        inherited = [z.read(p).decode("utf-8") for p in (
            "ppt/slideLayouts/slideLayout1.xml", "ppt/slideMasters/slideMaster1.xml",
            "ppt/presentation.xml", "ppt/theme/theme1.xml")]

    def text_looks(xml):
        return looks_of(xml, "4", *inherited[:3], theme=inherited[3])
    yield "its text looks as it did, its fonts and color the style's", \
        all(text_looks(a) == text_looks(b) for a, b in zip(before, after)) \
        and text_looks(after[0])[0][1][0]["<fill>"] == '<a:solidFill><a:schemeClr val="lt1"/>' \
        '</a:solidFill>' and text_looks(after[0])[0][1][0]["<latin>"] == \
        '<a:latin typeface="+mn-lt"/>' and text_looks(after[2])[0][1][0]["<latin>"] == \
        '<a:latin typeface="+mj-lt"/>' and text_looks(after[2])[0][1][0]["<fill>"] == \
        '<a:solidFill><a:srgbClr val="112233"/></a:solidFill>', \
        [text_looks(x)[0][1] for x in after[:1]]
    _out, kept = remediated(work, "themeless.pptx", plain, titles={
        rem.slide_key("themeless", pptxparse.read(plain).slides[0]): "Drawn"})
    yield "with no theme, the heading stays as it is and the title is added", \
        kept["titles_in_place"] == 0 and kept["titles"] == 1, kept


AVENIR, ARIAL, GEORGIA = "020B0503020202020204", "020B0604020202020204", "02040502050405020303"


def eot(family, fstype, panose, style="regular"):
    """An Embedded OpenType file's header as PowerPoint writes one, version
    2.2, and no font data after it: what a deck's fonts are read from."""
    def name(text):
        data = text.encode("utf-16-le")
        return struct.pack("<HH", 0, len(data)) + data
    data = (struct.pack("<IIII", 0, 0, 0x00020002, 0x5) + bytes.fromhex(panose)
            + struct.pack("<BBIHH", 1, 0, 400, fstype, 0x504C) + bytes(44)
            + name(family) + name(style) + name("Version 1.0") + name(family))
    return struct.pack("<I", len(data)) + data[4:]


def embed_fonts(path, fonts, embedding=True, override=False):
    """A deck with fonts embedded as PowerPoint embeds them: for each
    (typeface, fsType, PANOSE, styles), an entry in the presentation's
    list, a file for each style in ppt/fonts/, and a relationship to each;
    embedTrueTypeFonts on when embedding; override: the first file's
    content type given by name too, not only by its extension."""
    with zipfile.ZipFile(path) as z:
        members = [(i, z.read(i.filename)) for i in z.infolist()]
    files, entries, added = [], [], []
    for typeface, fstype, panose, styles in fonts:
        refs = []
        for n, style in enumerate(styles):
            # one license for every style, or one each; None, a file that
            # isn't EOT at all
            each = fstype[n] if isinstance(fstype, tuple) else fstype
            files.append(("ppt/fonts/font%d.fntdata" % (len(files) + 1),
                          eot(typeface, each, panose, style) if each is not None
                          else b"\x00\x01\x00\x00" + b" a TrueType font, not EOT" * 8))
            added.append('<Relationship Id="rIdF%d" Type="%sfont" Target="fonts/font%d.fntdata"/>'
                         % (len(files), REL, len(files)))
            refs.append('<p:%s r:id="rIdF%d"/>' % (style, len(files)))
        entries.append('<p:embeddedFont><p:font typeface="%s" panose="%s" pitchFamily="34" '
                       'charset="0"/>%s</p:embeddedFont>' % (esc(typeface), panose, "".join(refs)))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in members:
            text = data.decode("utf-8") if info.filename.endswith((".xml", ".rels")) else None
            if info.filename == "ppt/presentation.xml":
                if entries:
                    text = text.replace('<p:notesSz cx="6858000" cy="9144000"/>',
                                        '<p:notesSz cx="6858000" cy="9144000"/><p:embeddedFontLst>'
                                        '%s</p:embeddedFontLst>' % "".join(entries))
                if embedding:
                    text = text.replace("<p:presentation %s>" % NS, '<p:presentation %s '
                                        'embedTrueTypeFonts="1" saveSubsetFonts="1">' % NS)
            elif info.filename == "ppt/_rels/presentation.xml.rels":
                text = text.replace("</Relationships>", "".join(added) + "</Relationships>")
            elif info.filename == "[Content_Types].xml" and files:
                text = text.replace('<Default Extension="png"', '<Default Extension="fntdata" '
                                    'ContentType="application/x-fontdata"/><Default Extension="png"')
                if override:
                    text = text.replace("</Types>", '<Override PartName="/%s" ContentType="'
                                        'application/x-fontdata"/></Types>' % files[0][0])
            z.writestr(info, text.encode("utf-8") if text is not None else data)
        for part, data in files:
            z.writestr(part, data)
    return path


def font_box(shape_id, text, typeface, panose=None, y=1600200):
    """A text box whose run names a typeface, as its Latin and complex
    script font, with its PANOSE when given."""
    traits = ' panose="%s" pitchFamily="34" charset="0"' % panose if panose else ""
    return ('<p:sp>%s<p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr '
            'lang="en-US"><a:latin typeface="%s"%s/><a:cs typeface="%s"%s/></a:rPr><a:t>%s</a:t>'
            '</a:r></a:p></p:txBody></p:sp>'
            % (nv("sp", shape_id, "TextBox %s" % shape_id), xfrm(457200, y, 8000000, 500000),
               esc(typeface), traits, esc(typeface), traits, esc(text)))


def font_bullet(shape_id, typeface, panose):
    """A text box whose bullet is in a typeface."""
    return ('<p:sp>%s<p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:buFont '
            'typeface="%s" panose="%s" pitchFamily="34" charset="0"/><a:buChar char="-"/></a:pPr>'
            '<a:r><a:rPr lang="en-US"/><a:t>A point</a:t></a:r></a:p></p:txBody></p:sp>'
            % (nv("sp", shape_id, "TextBox %s" % shape_id), xfrm(457200, 3000000, 8000000, 500000),
               esc(typeface), panose))


def case_fonts(work):
    header = pptxfonts.eot_header(eot("Avenir Next", 4, AVENIR))
    yield "an embedded font's family, license, and PANOSE are read from its EOT header", \
        header == ("Avenir Next", 4, AVENIR), header
    yield "a license restricts a deck that embeds the font unless it lets the font be edited", \
        [pptxfonts.restricted(x) for x in (0, 2, 4, 6, 8, 12, 0x104)] \
        == [False, True, True, True, False, False, True], ""
    yield "PANOSE puts a sans nearer a sans than a serif, and a font of unknown look nowhere", \
        pptxfonts.distance(AVENIR, ARIAL) < pptxfonts.distance(AVENIR, GEORGIA) \
        and pptxfonts.distance(AVENIR, "00000500000000000000") is None, ""
    folder = os.path.join(work, "fonts")
    os.makedirs(folder)
    slide = [title(2, "Fonts"), font_box(6, "Plain", "Arial", y=1000000),
             font_box(3, "Body", "Avenir Next", AVENIR),
             font_box(4, "Other", "Arial", ARIAL, y=2200000),
             font_box(5, "Serif", "Georgia", GEORGIA, y=2800000)]
    embeds = embed_fonts(deck(os.path.join(folder, "embeds.pptx"), [
        {"shapes": slide}, {"shapes": [title(2, "Points"), font_bullet(3, "Avenir Next", AVENIR)]}]),
        [("Avenir Next", 4, AVENIR, ("regular", "bold")), ("Georgia", 8, GEORGIA, ("regular",))],
        override=True)
    uses = embed_fonts(deck(os.path.join(folder, "uses.pptx"), [{"shapes": slide}]),
                       [("Georgia", 8, GEORGIA, ("regular",))])
    editable = embed_fonts(deck(os.path.join(folder, "editable.pptx"), [{"shapes": slide}]),
                           [("Avenir Next", 8, AVENIR, ("regular",))])
    loose = deck(os.path.join(folder, "loose.pptx"), [{"shapes": slide}])
    d = pptxparse.read(embeds)
    yield "a deck's fonts: what it embeds, under what license, and how often it names each", \
        dict(d.fonts.restricted()) == {"Avenir Next": 4} and d.fonts.used["Avenir Next"] == 3 \
        and d.fonts.embedding and not d.fonts.embedded["Georgia"].restricted \
        and d.fonts.traits["Arial"] == {"panose": ARIAL, "pitchFamily": "34", "charset": "0"} \
        and pptxfonts.nearest(d.fonts, "Avenir Next") == "Arial", \
        (dict(d.fonts.restricted()), d.fonts.used, d.fonts.traits)
    # The most restrictive style's license is the font's, a file that isn't
    # EOT has none, and the nearest font is never a restricted one, nor
    # another kind of font, nor one with another serif style.
    mixed = pptxparse.read(embed_fonts(deck(os.path.join(work, "mixed.pptx"), [{"shapes": slide}]),
                                       [("Avenir Next", (8, 4), AVENIR, ("regular", "bold")),
                                        ("Georgia", (None,), GEORGIA, ("regular",))]))
    near = pptxparse.read(embed_fonts(deck(os.path.join(work, "near.pptx"), [{"shapes": [
        title(2, "Near"), font_box(3, "Body", "Avenir Next", AVENIR),
        font_box(4, "Script", "Brush", "030B0503020202020204", y=2200000),
        font_box(5, "Serif", "Serifa", "02020503020202020204", y=2800000),
        font_box(6, "Close", "Futura", "020B0502020202020204", y=3400000),
        font_box(7, "Other", "Arial", ARIAL, y=4000000)]}]),
        [("Futura", 4, "020B0502020202020204", ("regular",))]))
    yield "a font's most restrictive file is its license, and the nearest font is the same kind, " \
        "then the same serif style, and never a restricted one", \
        dict(mixed.fonts.restricted()) == {"Avenir Next": 4} \
        and mixed.fonts.embedded["Georgia"].fstype is None \
        and pptxfonts.nearest(near.fonts, "Avenir Next") == "Arial", \
        (dict(mixed.fonts.restricted()), pptxfonts.nearest(near.fonts, "Avenir Next"))
    found = {os.path.basename(p): [(f.check, f.detail) for f in pptxcheck.check(
        pptxparse.read(p), restricted={"Avenir Next": 4}) if f.check.startswith("pptx-font")]
        for p in (embeds, uses, editable, loose)}
    yield "a deck that embeds a font for preview and print only is found, and so is one that " \
        "uses it without embedding it, set to embed its fonts; one that embeds it editable, or " \
        "doesn't embed fonts, isn't", found == {
            "embeds.pptx": [("pptx-font-restricted", "Avenir Next, embedded for preview and print "
                             "only: PowerPoint opens the deck read-only where Avenir Next isn't "
                             "installed")],
            "uses.pptx": [("pptx-font-unembedded", "Avenir Next, which another deck embeds for "
                           "preview and print only, used without being embedded: the deck is set "
                           "to embed its fonts, so PowerPoint won't save it where Avenir Next "
                           "isn't installed")],
            "editable.pptx": [], "loose.pptx": []}, found
    replaced, problems = [], []
    out = os.path.join(work, "out", "embeds.pptx")
    counts = rem.remediate(embeds, out, fonts={"Avenir Next": None}, replaced=replaced,
                           problems=problems)
    first = read_part(out, "ppt/slides/slide1.xml")
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        pres, rels = z.read("ppt/presentation.xml").decode(), \
            z.read("ppt/_rels/presentation.xml.rels").decode()
        types = z.read("[Content_Types].xml").decode()
        parses = all(ET.fromstring(z.read(n)) is not None for n in names
                     if n.endswith((".xml", ".rels")))
    yield "a restricted font is replaced with the nearest the deck uses, its PANOSE, pitch, and " \
        "character set with it, bullets too", \
        replaced == [("Avenir Next", "Arial", 3, True)] and counts["fonts_replaced"] == 1 \
        and '<a:latin typeface="Arial" panose="%s" pitchFamily="34" charset="0"/><a:cs ' \
        'typeface="Arial" panose="%s" pitchFamily="34" charset="0"/></a:rPr><a:t>Body' \
        % (ARIAL, ARIAL) in first and '<a:buFont typeface="Arial" panose="%s"' % ARIAL \
        in read_part(out, "ppt/slides/slide2.xml") and "Avenir" not in first, (replaced, counts)
    yield "and its embedded files are taken out, with their relationships, list entry, and " \
        "content type, the deck's other font kept", \
        counts["fonts_unembedded"] == 1 and "ppt/fonts/font1.fntdata" not in names \
        and "ppt/fonts/font2.fntdata" not in names and "ppt/fonts/font3.fntdata" in names \
        and "rIdF1" not in rels and "rIdF2" not in rels and 'Id="rIdF3"' in rels \
        and re.findall(r'<p:font typeface="([^"]+)"', pres) == ["Georgia"] \
        and "font1.fntdata" not in types and 'Extension="fntdata"' in types and parses, \
        (names, re.findall(r"<p:embeddedFontLst>.*</p:embeddedFontLst>", pres))
    copy = pptxparse.read(out)
    yield "the copy's check finds no restricted font", \
        not [f for f in pptxcheck.check(copy, restricted={"Avenir Next": 4})
             if f.check.startswith("pptx-font")] and not copy.fonts.restricted(), ""
    named = rem.remediate(embeds, os.path.join(work, "out", "named.pptx"),
                          fonts={"Avenir Next": "Georgia"}, replaced=replaced)
    yield "a replacement fonts.replacements names is used in place of the nearest", \
        replaced[-1] == ("Avenir Next", "Georgia", 3, True) and named["fonts_replaced"] == 1 \
        and '<a:latin typeface="Georgia" panose="%s"' % GEORGIA \
        in read_part(os.path.join(work, "out", "named.pptx"), "ppt/slides/slide1.xml"), replaced
    alone = embed_fonts(deck(os.path.join(work, "alone.pptx"), [{"shapes": [
        title(2, "Alone"), font_box(3, "Body", "Avenir Next"),
        font_box(4, "Other", "Montserrat", "00000500000000000000", y=2200000)]}]),
        [("Avenir Next", 4, "00000000000000000000", ("regular",))])
    problems = []
    kept = rem.remediate(alone, os.path.join(work, "out", "alone.pptx"),
                         fonts={"Avenir Next": None}, problems=problems)
    yield "a font with nothing near it is left, and the copy says to name one", \
        kept["fonts_replaced"] == 0 and problems == [
            ("alone", "Avenir Next isn't replaced: no font the deck uses is near it by PANOSE; "
                      "fonts.replacements can name one")] \
        and "ppt/fonts/font1.fntdata" in zipfile.ZipFile(
            os.path.join(work, "out", "alone.pptx")).namelist(), problems
    both = []
    rem.remediate(embeds, os.path.join(work, "out", "both.pptx"),
                  fonts={"Avenir Next": None, "Arial": "Helvetica"}, replaced=both)
    none = []
    clean = rem.remediate(clean_deck(os.path.join(work, "clean.pptx")),
                          os.path.join(work, "out", "clean.pptx"),
                          fonts={"Avenir Next": "Arial"}, replaced=none)
    yield "the nearest font isn't one being replaced itself, and a deck without the font is " \
        "left alone", both == [("Avenir Next", "Georgia", 3, True), ("Arial", "Helvetica", 4,
                                                                      False)] \
        and none == [] and clean["fonts_replaced"] == 0, (both, none)
    styled = deck(os.path.join(work, "styled.pptx"), [{"shapes": slide}])
    with zipfile.ZipFile(styled) as z:
        members = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(styled, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in members:
            if info.filename == "ppt/presentation.xml":
                data = data.replace(b'<a:lvl1pPr><a:defRPr sz="1800"/>',
                                    b'<a:lvl1pPr><a:defRPr sz="1800"><a:latin typeface="Avenir '
                                    b'Next" panose="020B0503020202020204"/></a:defRPr>')
            z.writestr(info, data)
    told = []
    rem.remediate(styled, os.path.join(work, "out", "styled.pptx"), fonts={"Avenir Next": None},
                  replaced=told)
    yield "a typeface the presentation's default text style names counts, and is replaced", \
        pptxparse.read(styled).fonts.used["Avenir Next"] == 3 and told == [
            ("Avenir Next", "Arial", 3, False)] and "Avenir" not in read_part(
            os.path.join(work, "out", "styled.pptx"), "ppt/presentation.xml"), told
    only = embed_fonts(deck(os.path.join(work, "only.pptx"), [{"shapes": slide}]),
                       [("Avenir Next", 4, AVENIR, ("regular",))])
    rem.remediate(only, os.path.join(work, "out", "only.pptx"), fonts={"Avenir Next": None})
    fish = deck(os.path.join(work, "fish.pptx"), [{"shapes": [
        title(2, "Fish"), font_box(3, "Body", "Fish & Chips", AVENIR)]}])
    rem.remediate(fish, os.path.join(work, "out", "fish.pptx"), fonts={"Fish & Chips": "Q&A Sans"})
    fished = read_part(os.path.join(work, "out", "fish.pptx"), "ppt/slides/slide1.xml")
    yield "a list left with no font goes, and names are matched and written escaped", \
        "embeddedFontLst" not in read_part(os.path.join(work, "out", "only.pptx"),
                                           "ppt/presentation.xml") \
        and '<a:latin typeface="Q&amp;A Sans"/>' in fished \
        and pptxparse.read(os.path.join(work, "out", "fish.pptx")).fonts.used["Q&A Sans"] == 2, \
        fished[fished.find("<a:rPr"):][:200]
    # A run: what it says of the font, then a copy with it replaced.
    said = []
    paths = {"slide_titles": os.path.join(folder, "slide-titles.csv"),
             "image_alt": os.path.join(folder, "image-alt.csv"),
             "table_headers": os.path.join(folder, "table-headers.csv")}
    reports = {k: os.path.join(folder, v) for k, v in (
        ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"),
        ("output_check", "output-check.csv"))}
    decks = ["editable.pptx", "embeds.pptx", "loose.pptx", "uses.pptx"]
    deckrun.run(folder, decks, [], paths, reports, check_only=True, say=said.append)
    yield "a run says how many decks use a restricted font, and how, and names the setting", \
        any("WARNING: 3 of 4 deck(s) use the restricted font Avenir Next, whose license lets a "
            "deck embed it for preview and print only: 1 embed it, so PowerPoint opens them "
            "read-only where Avenir Next isn't installed; 1 use it without embedding it, set to "
            "embed their fonts, so PowerPoint won't save them there; 1 use it without embedding "
            "it, so it's shown in another font there. Set fonts.restricted: replace for the "
            "copies to use another font in its place: the nearest each deck uses (Arial), or "
            "the one fonts.replacements names." == line for line in said), said
    said = []
    deckrun.run(folder, decks, [CopyTarget(folder)], paths, reports, say=said.append)
    yield "by default the copies keep the font, and their check names it", \
        sorted(r[1] for r in rows_of(reports["output_check"]) if r[1].startswith("pptx-font")) \
        == ["pptx-font-restricted", "pptx-font-unembedded"], said
    said = []
    deckrun.run(folder, decks, [CopyTarget(folder, {"fonts.restricted": "replace"})], paths,
                reports, say=said.append)
    yield "with fonts.restricted: replace, the copies use another font, and their check is clear", \
        any("copies: Avenir Next replaced with Arial in 3 deck(s), 7 place(s) in all, and its "
            "embedded files taken out of 1." == line for line in said) \
        and any("copies's copies use another font in its place" in line for line in said) \
        and not [r for r in rows_of(reports["output_check"]) if r[1].startswith("pptx-font")], \
        said
    said = []
    deckrun.run(folder, decks, [CopyTarget(folder, {"fonts.replacements": {
        "Avenir Next": "Georgia"}})], paths, reports, say=said.append)
    yield "fonts.replacements replaces what it names, in every deck that uses it", \
        any("copies: Avenir Next replaced with Georgia in 4 deck(s), 9 place(s) in all, and its "
            "embedded files taken out of 2." == line for line in said), said
    said = []
    deckrun.run(folder, decks, [CopyTarget(folder, {"fonts.replacements": ["Avenir Next"]})],
                paths, reports, check_only=False, say=said.append)
    yield "fonts.replacements that isn't a map is left out, and the run says so", \
        any("fonts.replacements is a map of fonts" in line for line in said) \
        and not any("replaced with" in line for line in said), said


DOI, SHORT = "https://doi.org/10.1080/08913810508443640", "https://doi.org/10/b8xx35"
CARS = "https://dasl.datadescription.com/datafile/cars"
KEPT = "https://example.org/kept"
SPLIT = "https://example.org/split"
TIPPED = "https://example.org/tipped"
ALTERNATE = "https://example.org/alternate"


def linked(shape_id, name, box, runs):
    """A text box of one paragraph whose runs are (text, relationship id
    or None, tooltip or None)."""
    out = []
    for text, rid, tip in runs:
        if rid:
            click = '<a:hlinkClick r:id="%s"%s/>' % (rid, ' tooltip="%s"' % esc(tip) if tip else "")
            out.append('<a:r><a:rPr lang="en-US">%s</a:rPr><a:t>%s</a:t></a:r>' % (click, esc(text)))
        else:
            out.append('<a:r><a:rPr lang="en-US"/><a:t>%s</a:t></a:r>' % esc(text))
    return ('<p:sp>%s<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody>'
            '<a:bodyPr/><a:lstStyle/><a:p>%s</a:p></p:txBody></p:sp>'
            % (nv("sp", shape_id, name), xfrm(*box), "".join(out)))


def equation(shape_id, omml):
    """A text box holding one equation, as PowerPoint writes one: Office
    math in a14:m, its namespace declared on m:oMath, in AlternateContent."""
    box = ('<p:sp>%s<p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a14:m><m:oMath '
           'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">%s</m:oMath>'
           '</a14:m></a:p></p:txBody></p:sp>' % (nv("sp", shape_id, "TextBox %d" % shape_id),
                                                 xfrm(457200, 1600200, 4000000, 600000), omml))
    return ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/'
            '2006"><mc:Choice xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" '
            'Requires="a14">%s</mc:Choice><mc:Fallback>%s</mc:Fallback></mc:AlternateContent>'
            % (box, rect(shape_id, "TextBox %d" % shape_id, (457200, 1600200, 4000000, 600000))))


def display_paragraph(shape_id, *bodies):
    """A text box holding a display paragraph of several equations, an
    m:oMathPara of an m:oMath each, as equation() writes one."""
    para = ('<m:oMathPara xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
            + "".join("<m:oMath>%s</m:oMath>" % body for body in bodies) + "</m:oMathPara>")
    box = ('<p:sp>%s<p:spPr>%s</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a14:m>%s'
           '</a14:m></a:p></p:txBody></p:sp>' % (nv("sp", shape_id, "TextBox %d" % shape_id),
                                                 xfrm(457200, 1600200, 4000000, 600000), para))
    return ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/'
            '2006"><mc:Choice xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" '
            'Requires="a14">%s</mc:Choice><mc:Fallback>%s</mc:Fallback></mc:AlternateContent>'
            % (box, rect(shape_id, "TextBox %d" % shape_id, (457200, 1600200, 4000000, 600000))))


# Two bars written as upper limits, a macron's and an en dash's, as
# OpenStax's decks have them, and an en dash and the micro sign.
BAR_OMML = ('<m:limUpp><m:e><m:r><m:t>x</m:t></m:r></m:e><m:lim><m:r><m:t>¯</m:t></m:r>'
            '</m:lim></m:limUpp><m:r><m:t>–µ</m:t></m:r><m:limUpp><m:e><m:r><m:t>y</m:t>'
            '</m:r></m:e><m:lim><m:r><m:t>–</m:t></m:r></m:lim></m:limUpp>')


def case_links(work):
    path = deck(os.path.join(work, "links.pptx"), [
        {"shapes": [title(2, "Sources"),
                    linked(4, "TextBox 3", (457200, 1600200, 8000000, 400000),
                           [("Klein and Stern. 2005. ", None, None),
                            ("https://doi.org/10.1080/", "rId3", None),
                            ("08913810508443640", "rId3", None)]),
                    linked(5, "TextBox 4", (457200, 2200000, 8000000, 400000),
                           [("Cars: ", None, None), (CARS, "rId4", None), (" (see ", None, None),
                            ("the codebook", "rId8", None), (")", None, None)]),
                    linked(6, "TextBox 5", (457200, 2800000, 8000000, 400000),
                           [(KEPT, "rId5", "Its own title"), (" and ", None, None),
                            ("the cars data", "rId4", None)])],
         "links": {"rId3": DOI, "rId4": CARS, "rId5": KEPT, "rId8": "https://example.org/codebook"}},
        {"shapes": [title(2, "Means"), equation(4, BAR_OMML)]},
        {"shapes": [title(2, "Grouped"),
                    group(7, [linked(8, "TextBox 7", (0, 0, 4000000, 400000),
                                     [("https://example.org/grouped", "rId6", None)])],
                          (457200, 1600200, 4000000, 400000), descr="A link in a group"),
                    linked(9, "TextBox 8", (457200, 2800000, 8000000, 400000),
                           [("https://example.org/", "rId7", None), ("split", "rId7", None)]),
                    linked(10, "TextBox 9", (457200, 3400000, 8000000, 400000),
                           [("https://example.org/grouped", "rId6", None)])],
         "links": {"rId6": "https://example.org/grouped", "rId7": SPLIT}},
        # 4: an address over two runs with a ScreenTip on one, two links to
        # a reader, as the report reads it, and the address bare elsewhere
        {"shapes": [title(2, "Tipped"),
                    linked(4, "TextBox 3", (457200, 1600200, 8000000, 400000),
                           [("https://example.org/", "rId9", "A tip"), ("tipped", "rId9", None)]),
                    linked(5, "TextBox 4", (457200, 2200000, 8000000, 400000),
                           [(TIPPED, "rId10", None)])],
         "links": {"rId9": TIPPED, "rId10": TIPPED}},
        # 5: a link in a shape in AlternateContent, in its Choice and its
        # Fallback
        {"shapes": [title(2, "Alternate"),
                    alternate(*[linked(4, "TextBox 3", (457200, 1600200, 8000000, 400000),
                                       [(ALTERNATE, "rId11", None)]) for _ in range(2)])],
         "links": {"rId11": ALTERNATE}},
    ])
    d = pptxparse.read(path)
    yield "a link inside a group is its piece's, not the group's too, and named once", \
        [len(s.links) for s in d.slides[2].all_shapes()][1:3] == [0, 1] \
        and [f.where for f in pptxcheck.check(d) if f.check == "pptx-link-bare-url"
             and "grouped" in f.detail] == ["slide 3, TextBox 7", "slide 3, TextBox 9"], \
        [(s.name, len(s.links)) for s in d.slides[2].all_shapes()]
    first = d.slides[0].shapes[1].links
    yield "a link over two runs is one link, with the text before it in its paragraph", \
        [(l.text, l.target, l.context) for l in first] == [
            ("https://doi.org/10.1080/08913810508443640", DOI, "Klein and Stern. 2005. ")], \
        [(l.text, l.target, l.context) for l in first]
    folder = os.path.join(work, "run")
    os.makedirs(folder)
    shutil.copy(path, folder)
    reports = {k: os.path.join(folder, v) for k, v in (
        ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("bare_links_new", "bare-links-new.csv"),
        ("slides_check", "check.csv"), ("output_check", "output-check.csv"))}
    paths = {k: os.path.join(folder, v) for k, v in (
        ("image_alt", "image-alt.csv"), ("table_headers", "table-headers.csv"),
        ("slide_titles", "slide-titles.csv"), ("bare_links", "bare-links.csv"))}
    deckrun.run(folder, ["links.pptx"], [], paths, reports, check_only=True, say=lambda _m: None)
    rows = rows_of(reports["bare_links_new"])
    yield "each bare address gets a row, as a book's report has it, with its own ScreenTip and " \
        "each slide it's on named once, and a link named in words none", \
        rows == [[DOI, "", "", "links.pptx slide 1", "Klein and Stern. 2005.", "", ""],
                 [CARS, "", "", "links.pptx slide 1", "Cars:", "", ""],
                 [KEPT, "", "Its own title", "links.pptx slide 1", "", "", ""],
                 ["https://example.org/grouped", "", "", "links.pptx slide 3", "", "", ""],
                 [SPLIT, "", "", "links.pptx slide 3", "", "", ""],
                 [TIPPED, "", "", "links.pptx slide 4", "", "", ""],
                 [ALTERNATE, "", "", "links.pptx slide 5", "", "", ""]], rows
    with open(paths["bare_links"], "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.LINK_COLUMNS, [DOI, SHORT, "DOI for Klein and Stern 2005"],
                                  [CARS, "The Data and Story Library's cars data", ""],
                                  [KEPT, "", ""], ["https://example.org/grouped", "", ""],
                                  [SPLIT, "", "Split over two runs"], [TIPPED, "Tipped", ""],
                                  [ALTERNATE, "", "In AlternateContent"],
                                  ["https://example.org/gone", "", ""]])
    links = rem.link_rows(paths["bare_links"])
    out = os.path.join(work, "out", "links.pptx")
    counts = rem.remediate(path, out, links=links, equations=True, deck="links")
    slide, rels = read_part(out, "ppt/slides/slide1.xml"), read_part(out, "ppt/slides/_rels/slide1.xml.rels")
    yield "an address replaces the link's address and its text, in its first run, with its " \
        "ScreenTip", ('<a:hlinkClick r:id="rId3" tooltip="DOI for Klein and Stern 2005"/></a:rPr>'
                      '<a:t>%s</a:t></a:r></a:p>' % SHORT) in slide and "08913810508443640" not in slide \
        and 'Target="%s"' % SHORT in rels and DOI not in rels, slide[slide.find("Klein"):][:400]
    yield "text replaces only the bare link's text; the same address's named link is left", \
        "<a:t>The Data and Story Library's cars data</a:t>" in slide \
        and "<a:t>the cars data</a:t>" in slide and 'Target="%s"' % CARS in rels, \
        slide[slide.find("Cars"):][:300]
    yield "a blank row keeps the link and its own ScreenTip", \
        '<a:hlinkClick r:id="rId5" tooltip="Its own title"/>' in slide \
        and "<a:t>%s</a:t>" % KEPT in slide and counts["links"] == 3 and counts["replaced"] == 3, \
        counts
    four, five = read_part(out, "ppt/slides/slide4.xml"), read_part(out, "ppt/slides/slide5.xml")
    yield "an address over runs with two ScreenTips is two links, as the report reads it: left", \
        "<a:t>https://example.org/</a:t>" in four and "<a:t>tipped</a:t>" in four \
        and "<a:t>Tipped</a:t>" in four, four[four.find("TextBox 3"):][:600]
    yield "a link in AlternateContent gets its ScreenTip in its Choice and its Fallback, " \
        "counted once", five.count('tooltip="In AlternateContent"') == 2, five
    three = read_part(out, "ppt/slides/slide3.xml")
    split = [(l.text, l.tooltip) for l in pptxparse.read(out).slides[2].shapes[2].links]
    yield "a ScreenTip alone goes on every run of its link, which stays one link", \
        three.count('<a:hlinkClick r:id="rId7" tooltip="Split over two runs"/>') == 2 \
        and split == [(SPLIT, "Split over two runs")], (split, three[three.find("TextBox 8"):][:500])
    yield "every changed part is well-formed, and nothing else changed", \
        ET.fromstring(slide.encode()) is not None and ET.fromstring(rels.encode()) is not None \
        and read_part(out, "ppt/presentation.xml") == read_part(path, "ppt/presentation.xml"), ""
    odd = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
           '<Relationship Id="rId9" Type="x" Target="https://example.org/?a>b" '
           'TargetMode="External" /><Relationship Id="rId8" Type="y" Target="../media/x.png"/>'
           '</Relationships>')
    xml, new_rels, _titled, replaced = rem.set_links(
        '<a:p><a:r><a:rPr><a:hlinkClick r:id="rId9"/></a:rPr><a:t>https://example.org/?a>b</a:t>'
        '</a:r></a:p>', odd, {"https://example.org/?a>b": ("https://example.org/", "")})
    yield "an address with > in it, which XML allows unescaped, is found and replaced", \
        replaced == 1 and "<a:t>https://example.org/</a:t>" in xml and new_rels == odd.replace(
            'Target="https://example.org/?a>b" TargetMode="External" />',
            'Target="https://example.org/" TargetMode="External"/>'), new_rels
    found = pptxcheck.check(pptxparse.read(out), links=rem.decided_links(links))
    yield "a link the sidecar decided isn't counted against the copy, kept bare or not", \
        "pptx-link-bare-url" not in checks_of(found) \
        and "pptx-link-bare-url" in checks_of(pptxcheck.check(pptxparse.read(out))), \
        [(f.check, f.detail) for f in found]
    two = read_part(out, "ppt/slides/slide2.xml")
    yield "an equation gets the characters it means, PowerPoint's as Word's, but a bar stays " \
        "an upper limit, NVDA reading only characters: a macron's limit kept, a macron for " \
        "an en dash's, a minus for an en dash, mu for the micro sign", \
        two.count("<m:limUpp>") == 2 and two.count("<m:t>¯</m:t>") == 2 \
        and "<m:bar>" not in two and "<m:acc>" not in two and "–" not in two \
        and "<m:t>−μ</m:t>" in two \
        and counts["equations_repaired"] == 1 and counts["equation_characters"] == 3 \
        and ET.fromstring(two.encode()) is not None, two[two.find("<a14:m>"):][:600]
    plain = rem.remediate(path, os.path.join(work, "out", "plain.pptx"), deck="links")
    yield "and nothing of the kind without math.repair_equations or a sidecar", \
        plain["equations_repaired"] == plain["links"] == plain["replaced"] == 0 \
        and read_part(os.path.join(work, "out", "plain.pptx"), "ppt/slides/slide2.xml") \
        == read_part(path, "ppt/slides/slide2.xml"), plain
    # A run: the target's math.repair_equations, the counts said, a stale
    # row named, the report gone.
    target = type("Target", (), {"format": "source", "name": "fixed",
                                 "output_dir": os.path.join(folder, "fixed"),
                                 "__getitem__": lambda self, key: key == "math.repair_equations"})()
    said = []
    code = deckrun.run(folder, ["links.pptx"], [target], paths, reports, say=said.append)
    left = [r[1] for r in rows_of(reports["output_check"])]
    yield "a run writes them, says so, and names a row matching no link", \
        code == 0 and not os.path.exists(reports["bare_links_new"]) \
        and "fixed: 3 bare link(s) given a ScreenTip and 3 a replacement, as bare-links.csv " \
        "says." in said and "fixed: 1 equation(s) given the characters they mean, 3 " \
        "character(s) in all (math.repair_equations)." in said \
        and any("1 row(s) of bare-links.csv match no bare link" in l for l in said) \
        and "pptx-link-bare-url" not in left, (said, left)


# A fraction with an en dash and the micro sign in it, a root that needs
# nothing, and the increment sign, which looks like Delta.
Z_OMML = ('<m:r><m:t>z=</m:t></m:r><m:f><m:num><m:r><m:t>x–µ</m:t></m:r></m:num><m:den><m:r>'
          '<m:t>σ</m:t></m:r></m:den></m:f>')
ROOT_OMML = ('<m:r><m:t>σ=</m:t></m:r><m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/>'
             '<m:e><m:r><m:t>npq</m:t></m:r></m:e></m:rad>')
DELTA_OMML = '<m:r><m:t>∆x=2</m:t></m:r>'
# Z_OMML in the TeX Pandoc's Word reader reads, as math-repaired.csv names it.
Z_TEX = "z = \\frac{x–µ}{\\sigma}"


def omml(body):
    return ('<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">%s'
            '</m:oMath>' % body)


def mr(text):
    return '<m:r><a:rPr lang="en-US" i="1"/><m:t>%s</m:t></m:r>' % text


def case_math_keep(work):
    """math-keep.csv for decks: an equation named by its TeX, as
    math-repaired.csv shows it, as a book's are, or by the line it's
    written out in, as the report showed it before, kept as it was."""
    written = {
        "a fraction, its parts in parentheses": (
            '<m:f><m:fPr><m:ctrlPr/></m:fPr><m:num>%s</m:num><m:den>%s</m:den></m:f>'
            % (mr("a+b"), mr("2")), "(a+b)/2"),
        "scripts": ('<m:sSubSup><m:e>%s</m:e><m:sub>%s</m:sub><m:sup>%s</m:sup></m:sSubSup>'
                    % (mr("x"), mr("i"), mr("2")), "x_i^2"),
        "a root, its degree hidden": (ROOT_OMML, "σ=√(npq)"),
        "a cube root": ('<m:rad><m:deg>%s</m:deg><m:e>%s</m:e></m:rad>' % (mr("3"), mr("x")),
                        "∛x"),
        "another root": ('<m:rad><m:deg>%s</m:deg><m:e>%s</m:e></m:rad>' % (mr("n"), mr("x")),
                         "√(n&x)"),
        "a root whose degree is hidden, though it has one": (
            '<m:rad><m:radPr><m:degHide/></m:radPr><m:deg>%s</m:deg><m:e>%s</m:e>'
            '</m:rad>' % (mr("3"), mr("x")), "√x"),
        "a sum": ('<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr><m:sub>%s</m:sub><m:sup>%s'
                  '</m:sup><m:e>%s</m:e></m:nary>' % (mr("i=1"), mr("n"), mr("x")), "∑_(i=1)^n▒x"),
        "an accent, Office's circumflex where it names none": (
            '<m:acc><m:accPr/><m:e>%s</m:e></m:acc>' % mr("y"), "y" + chr(0x302)),
        "delimiters, their own parentheses kept": (
            '<m:sSup><m:e><m:d><m:dPr><m:ctrlPr/></m:dPr><m:e>%s</m:e></m:d></m:e><m:sup>%s'
            '</m:sup></m:sSup>' % (mr("a+b"), mr("2")), "(a+b)^2"),
        "a delimiter's separator": (
            '<m:d><m:dPr><m:sepChr m:val=","/></m:dPr><m:e>%s</m:e><m:e>%s</m:e></m:d>'
            % (mr("a"), mr("b")), "(a,b)"),
        "a function": ('<m:func><m:fName>%s</m:fName><m:e>%s</m:e></m:func>'
                       % (mr("log"), mr("2x")), "log(2x)"),
        "a bar over": ('<m:bar><m:barPr><m:pos m:val="top"/></m:barPr><m:e>%s</m:e></m:bar>'
                       % mr("x"), "¯x"),
        "a matrix": ('<m:m><m:mr><m:e>%s</m:e><m:e>%s</m:e></m:mr><m:mr><m:e>%s</m:e><m:e>%s'
                     '</m:e></m:mr></m:m>' % (mr("a"), mr("b"), mr("c"), mr("d")), "■(a&b@c&d)"),
        "limits": (BAR_OMML, "x┴¯–µy┴–"),
        "one that isn't XML alone": ('<m:r><x:rPr/><m:t>q</m:t></m:r>', "q"),
    }
    for name, (body, line) in written.items():
        got = rem.equation_text(omml(body))
        yield "an equation written out in one line: %s" % name, got == line, (got, line)
    folder = os.path.join(work, "decks")
    os.makedirs(folder)
    deck(os.path.join(folder, "maths.pptx"), [
        {"shapes": [title(2, "Means"), equation(4, BAR_OMML)]},
        {"shapes": [title(2, "Scores"), equation(4, Z_OMML)]},
        {"shapes": [title(2, "Spread"), equation(4, ROOT_OMML)]},
        {"shapes": [title(2, "Change"), equation(4, DELTA_OMML)]}])
    deck(os.path.join(folder, "other.pptx"),
         [{"shapes": [title(2, "Scores"), equation(4, Z_OMML)]}])
    reports = {k: os.path.join(folder, v) for k, v in (
        ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"),
        ("output_check", "output-check.csv"), ("math_repaired", "math-repaired.csv"))}
    paths = {k: os.path.join(folder, v) for k, v in (
        ("image_alt", "image-alt.csv"), ("table_headers", "table-headers.csv"),
        ("slide_titles", "slide-titles.csv"), ("math_keep", "math-keep.csv"))}

    def target(on=True):
        return type("Target", (), {"format": "source", "name": "fixed",
                                   "output_dir": os.path.join(folder, "fixed"),
                                   "__getitem__": lambda self, key:
                                   on and key == "math.repair_equations"})()

    def run(on=True):
        said = []
        code = deckrun.run(folder, ["maths.pptx", "other.pptx"], [target(on)], paths, reports,
                           say=said.append)
        return code, said
    code, said = run()
    first = rows_of(reports["math_repaired"])
    yield "a run's math repairs are a report, a book's columns, each equation in the TeX " \
        "Pandoc's Word reader reads, as a book's are, once a deck, and the run says nothing " \
        "of a line, no row being written out in one", code == 0 and first == [
            ["equation", "maths", "\\overset{¯}{x}–µ\\overset{–}{y}",
             "\\overset{¯}{x} - \\mu\\overset{¯}{y}"],
            ["equation", "maths", Z_TEX, "z = \\frac{x - \\mu}{\\sigma}"],
            ["equation", "maths", "\\mathrm{\\Delta}x = 2", "\\Delta x = 2"],
            ["equation", "other", Z_TEX, "z = \\frac{x - \\mu}{\\sigma}"]] \
        and "Wrote %s (4 math repair(s))." % reports["math_repaired"] in said \
        and not any("Fill in the second column" in s and "math" in s for s in said) \
        and not any("written out in one line" in s for s in said), (first, said)
    with open(paths["math_keep"], "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Kind", "Page", "Before", "After"],
                                  ["equation", "maths", "z=(x–µ)/σ", "z=(x−μ)/σ"],
                                  ["equation", "maths", "x┴¯–µy┴–", "x┴¯−μy┴¯"],
                                  ["equation", "", "x┴¯–µy┴–", ""],
                                  ["equation", "", "∆x=2"],
                                  ["equation", "", "σ=√(npq)"],
                                  ["equation", "gone", "q"],
                                  ["expression", "", "z=(x–µ)/σ"]])
    # A row for a slide with its own title, which no other slide has, is
    # left as it was, as the kept equations are: neither is a change.
    spread = rem.slide_key("maths", pptxparse.read(os.path.join(folder, "maths.pptx")).slides[2])
    with open(paths["slide_titles"], "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TITLE_COLUMNS, [spread, "Another title"]])
    code, said = run()
    maths, other = (os.path.join(folder, "fixed", n) for n in ("maths.pptx", "other.pptx"))
    source = os.path.join(folder, "maths.pptx")
    yield "a row copied from the report keeps its equation as it was, in the deck it names, " \
        "or in every deck with a blank Page", code == 0 \
        and all(read_part(maths, "ppt/slides/slide%d.xml" % n)
                == read_part(source, "ppt/slides/slide%d.xml" % n) for n in (1, 2, 3, 4)) \
        and "<m:t>x−μ</m:t>" in read_part(other, "ppt/slides/slide1.xml") \
        and rows_of(reports["math_repaired"]) == [
            ["equation", "other", Z_TEX, "z = \\frac{x - \\mu}{\\sigma}"]], \
        rows_of(reports["math_repaired"])
    yield "the run says so, and a deck whose only change was kept isn't counted changed", \
        "fixed: 1 equation(s) given the characters they mean, 2 character(s) in all " \
        "(math.repair_equations); 3 kept as they were, as math-keep.csv says." in said \
        and any(s.startswith("fixed: 2 deck(s) written, 1 of them changed:") for s in said), said
    yield "a row that keeps nothing is warned about, one naming an equation that needs " \
        "nothing too, and a blank Page's where the deck's own row kept it, as a page's does " \
        "a book's; not one of a kind decks don't have, which keeps nothing in them", \
        "WARNING: 3 row(s) of math-keep.csv kept nothing in this run; the math they name " \
        "isn't in these decks as written there, or the repairs wouldn't change it:" in said \
        and "  equation,,x┴¯–µy┴–" in said and "  equation,,σ=√(npq)" in said \
        and "  equation,gone,q" in said and not any("expression" in s for s in said), said
    with open(paths["math_keep"], "a", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerow(["equation", "other", Z_TEX])
    code, said = run()
    yield "with every equation kept, one named in TeX as the report has it, the run says so, " \
        "and the report is gone", code == 0 \
        and "fixed: 0 equation(s) given the characters they mean, 0 character(s) in all " \
        "(math.repair_equations); 4 kept as they were, as math-keep.csv says." in said \
        and not os.path.exists(reports["math_repaired"]), said
    code, said = run(on=False)
    yield "with math.repair_equations off, nothing repaired, the report gone, and no row " \
        "warned about, since none could keep anything", code == 0 \
        and not os.path.exists(reports["math_repaired"]) \
        and read_part(other, "ppt/slides/slide1.xml") == read_part(
            os.path.join(folder, "other.pptx"), "ppt/slides/slide1.xml") \
        and not any("kept nothing" in s for s in said), said
    # With a conversion after, which writes the report with the pages'
    # repairs (convert.py), the copies' rows are handed over, and written
    # all the same, unsaid, for a run that stops before then.
    os.remove(paths["math_keep"])
    handed, said = {}, []
    code = deckrun.run(folder, ["maths.pptx", "other.pptx"], [target()], paths, reports,
                       say=said.append, math=handed)
    yield "with a conversion after, the copies' rows are handed over and written all the " \
        "same, unsaid, so that a run stopping before the conversion's report leaves them, " \
        "none of them said to be written out in one line", \
        code == 0 and len(handed.get("rows", ())) == 4 \
        and rows_of(reports["math_repaired"]) == first \
        and not any("math repair" in s for s in said) \
        and handed.get("in_one_line") is False, (handed, said)
    reading = deckrun.equation_tex
    deckrun.equation_tex = lambda path: {}
    try:
        code, said = run()
        written_out = rows_of(reports["math_repaired"])
        handed = {}
        deckrun.run(folder, ["maths.pptx", "other.pptx"], [target()], paths, reports,
                    say=lambda s: None, math=handed)
    finally:
        deckrun.equation_tex = reading
    yield "an equation Pandoc doesn't read, or isn't there to, is written out in one line, " \
        "and the run says so, or hands the conversion's report the word to", code == 0 \
        and ["equation", "other", "z=(x–µ)/σ", "z=(x−μ)/σ"] in written_out \
        and any("or written out in one line" in s for s in said) \
        and handed.get("in_one_line") is True, (written_out, said, handed)


# ---------------------------------------------------------------------------
# pictures cropped differently, alt text copied from the web, and the
# file's lists of fonts and slide titles
# ---------------------------------------------------------------------------

PARTS, DOTS, ALIKE, BARE = png(10, 20, 30), png(40, 50, 60), png(70, 80, 90), png(100, 110, 120)
WEB = png(130, 140, 150)


def cropped(shape_id, rid, box, crop, descr=None, decorative=False):
    """A picture cropped as PowerPoint crops one: a:srcRect's l, t, r, and
    b, each how far in from its side, in thousandths of a percent (None
    leaves one out)."""
    rect = "<a:srcRect %s/>" % " ".join('%s="%s"' % (side, value)
                                        for side, value in zip("ltrb", crop) if value is not None)
    return pic(shape_id, rid, box, descr, decorative).replace(
        '<a:blip r:embed="%s"/>' % rid, '<a:blip r:embed="%s"/>%s' % (rid, rect))


LEFT, RIGHT = (None, None, 50000, None), (50000, None, None, None)
SPOT = (457200, 1600200, 2000000, 2000000)
SPOT2 = (3000000, 1600200, 2000000, 2000000)
SPOT3 = (5500000, 1600200, 2000000, 2000000)
SPOT4 = (457200, 4000000, 2000000, 2000000)


def parts_deck(path):
    """Pictures on two slides: one image cropped to a different half on
    each, with one alt text for both; one cropped so with an alt text
    each; one cropped alike, to within a fiftieth, with one alt text; and
    one cropped to different halves with none."""
    return deck(path, [
        {"shapes": [title(2, "Left"), cropped(3, "rId2", SPOT, LEFT, "Two icons"),
                    cropped(4, "rId3", SPOT2, LEFT, "A green dot"),
                    cropped(5, "rId4", SPOT3, (None, None, 50000, None), "A dot"),
                    cropped(6, "rId5", SPOT4, LEFT)],
         "images": {"rId2": PARTS, "rId3": DOTS, "rId4": ALIKE, "rId5": BARE}},
        {"shapes": [title(2, "Right"), cropped(3, "rId2", SPOT, RIGHT, "Two icons"),
                    cropped(4, "rId3", SPOT2, RIGHT, "Another green dot"),
                    cropped(5, "rId4", SPOT3, (None, None, 48000, None), "A dot"),
                    cropped(6, "rId5", SPOT4, RIGHT)],
         "images": {"rId2": PARTS, "rId3": DOTS, "rId4": ALIKE, "rId5": BARE}}])


def case_crops(work):
    path = parts_deck(place(work, "parts.pptx"))
    d = pptxparse.read(path)
    crops = [[s.crop for s in slide.shapes if s.image] for slide in d.slides]
    filled = rect(5, "Filled", SPOT3).replace(
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>',
        '<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom><a:blipFill><a:blip r:embed="rId2"/>'
        '<a:srcRect t="10000" b="20000"/><a:stretch><a:fillRect/></a:stretch></a:blipFill>')
    odd = pptxparse.read(deck(place(work, "odd.pptx"), [{"shapes": [
        title(2, "Odd"), cropped(3, "rId2", SPOT, ("25.5%", "-10000", "0", "125000")),
        pic(4, "rId2", SPOT2), filled, cropped(6, "rId2", SPOT4, (None, "60000", None, "60000"))],
        "images": {"rId2": RED}}]))
    yield "a picture's crop is the part of its image it shows: a:srcRect read, the strict form " \
        "too, a negative crop showing all of that side, one past the whole image or past the " \
        "other side none of it, an uncropped picture all of it, and a shape filled with a picture " \
        "its fill's crop", \
        crops[0][0] == (0, 0, 50000, 100000) and crops[1][0] == (50000, 0, 100000, 100000) \
        and [s.crop for s in odd.slides[0].shapes if s.image] == [
            (25500, 0, 100000, 0), (0, 0, 100000, 100000), (0, 10000, 100000, 80000),
            (0, 60000, 100000, 60000)], \
        (crops, [s.crop for s in odd.slides[0].shapes if s.image])
    views = pptxcheck.crop_views([(0, 0, 100000, 100000), (5000, 0, 100000, 100000),
                                  (5001, 0, 100000, 100000), None, (0, 0, 50000, 100000)])
    yield "copies cropped alike to within a twentieth of the image on every side show one part " \
        "of it", views == [0, 0, 1, 0, 2], views
    found = [(f.where, f.check) for f in pptxcheck.check(d)
             if f.check.startswith("pptx-alt") or f.check.endswith("no-alt")]
    yield "one alt text on copies cropped to show different parts is found on each copy; " \
        "different alt texts, or copies cropped alike, aren't", sorted(found) == [
            ("slide 1, Picture 3", "pptx-alt-same-for-crops"),
            ("slide 1, Picture 6", "pptx-object-no-alt"),
            ("slide 2, Picture 3", "pptx-alt-same-for-crops"),
            ("slide 2, Picture 6", "pptx-object-no-alt")], found
    titled = pptxparse.read(deck(place(work, "titled.pptx"), [
        {"shapes": [title(2, "A"), cropped(3, "rId2", SPOT, LEFT, "Icons | Freepik")],
         "images": {"rId2": PARTS}},
        {"shapes": [title(2, "B"), cropped(3, "rId2", SPOT, RIGHT, "Icons | Freepik")],
         "images": {"rId2": PARTS}},
        {"shapes": [title(2, "C"), cropped(3, "rId2", SPOT, LEFT, "Two", decorative=True),
                    cropped(4, "rId3", SPOT2, RIGHT, "Two")], "images": {"rId2": DOTS, "rId3": DOTS}},
        {"shapes": [title(2, "D"), cropped(3, "rId2", SPOT, LEFT, "One")],
         "images": {"rId2": DOTS}},
        {"shapes": [title(2, "E"), cropped(3, "rId2", SPOT, RIGHT, "One")],
         "images": {"rId2": DOTS}}]))
    found = sorted((f.where, f.check) for f in pptxcheck.check(titled)
                   if f.check.startswith("pptx-alt"))
    yield "a copy another alt-text finding names isn't named again, and a decorative copy's alt " \
        "text is no copy's", \
        found == [("slide 1, Picture 3", "pptx-alt-page-title"),
                  ("slide 2, Picture 3", "pptx-alt-page-title"),
                  ("slide 4, Picture 3", "pptx-alt-same-for-crops"),
                  ("slide 5, Picture 3", "pptx-alt-same-for-crops")], found
    folder = place(work, "decks")
    project(folder)
    parts_deck(place(folder, "parts.pptx"))
    deck(place(folder, "logo.pptx"), [
        {"shapes": [title(2, "Logo"), cropped(3, "rId2", SPOT, LEFT),
                    pic(4, "rId3", SPOT2, "Marketing Mix Explained | Quizlet")],
         "images": {"rId2": BLUE, "rId3": WEB}}], logo=True)
    run = convert(folder, "--check-only")
    alt = {r[0]: r for r in rows_of(place(folder, "image-alt-missing.csv"))}
    parts_key, bare_key = (rem.image_key(hashlib.sha256(data).hexdigest()) + ".png"
                           for data in (PARTS, BARE))
    blue_key, web_key = (rem.image_key(hashlib.sha256(data).hexdigest()) + ".png"
                         for data in (BLUE, WEB))
    crop_reason = "; a crop of %s, which other copies crop differently"
    yield "each copy of a picture cropped to show a different part has a row of its own, keyed " \
        "on its shape and naming its image, which is written where its key would point", \
        run.returncode == 0 and sorted(alt) == sorted([
            "parts/slide-256/shape-3", "parts/slide-257/shape-3", "parts/slide-256/shape-6",
            "parts/slide-257/shape-6", blue_key, web_key]) \
        and alt["parts/slide-256/shape-3"][2:5] == [
            "parts.pptx slide 1", "shared with a copy showing another part" + crop_reason % parts_key,
            "Two icons"] \
        and alt["parts/slide-257/shape-6"][2:5] == [
            "parts.pptx slide 2", "missing (picture)" + crop_reason % bare_key, ""] \
        and all(os.path.isfile(laidout.projectpaths.of(folder).report_picture(k))
                for k in (parts_key, bare_key)) \
        and "has a row of its own, keyed on its shape" in run.stderr, (sorted(alt), run.stderr[-600:])
    yield "a picture with a copy on a layout keeps its one row, whose key can name that copy", \
        alt.get(blue_key, [""] * 5)[2] == "logo.pptx slide 1; logo.pptx layout or master", alt.get(blue_key)
    yield "a page's title copied as alt text has a row, which says so", \
        alt.get(web_key, [""] * 5)[3] == "a web page's title", alt.get(web_key)
    alike_key = rem.image_key(hashlib.sha256(ALIKE).hexdigest()) + ".png"
    with open(place(folder, "image-alt.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Image", "Alt"], [parts_key, "Two icons, described once"],
                                  [alike_key, "A dot, described once"],
                                  [bare_key, "[decorative]"]])
    noted = convert(folder, "--check-only")
    said = [l for l in noted.stderr.splitlines()
            if l.startswith("NOTE:") and "cropped to show different parts" in l]
    yield "a picture's row giving copies that show different parts one alt text is named in a " \
        "note; one for copies cropped alike, or decorative, isn't", \
        len(said) == 1 and said[0].startswith("NOTE: 1 row(s) of image-alt.csv give one alt text") \
        and parts_key[:-4] + ": parts.pptx slide 1, parts.pptx slide 2" in said[0], noted.stderr[-800:]
    with open(place(folder, "image-alt.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Image", "Alt"], [parts_key, "Two icons, described once"],
                                  ["parts/slide-256/shape-3", "The left icon"]])
    one = convert(folder, "--check-only")
    yield "nor one that gives one alt text to the only copy no row of its own describes", \
        not any(l.startswith("NOTE:") and "cropped" in l for l in one.stderr.splitlines()), \
        one.stderr[-600:]
    with open(place(folder, "image-alt.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Image", "Alt"], [parts_key, "Two icons, described once"],
                                  ["parts/slide-256/shape-3", "The left icon"],
                                  ["parts/slide-257/shape-3", "The right icon"],
                                  [bare_key, "[decorative]"], [blue_key, "[decorative]"],
                                  [web_key, "A diagram of the marketing mix"]])
    done = convert(folder)
    copy = pptxparse.read(place(folder, "remediated", "parts.pptx"))
    left = sorted({r[1] for r in rows_of(place(folder, "output-check.csv"))})
    yield "rows keyed on each copy's shape give each its own alt text, over the picture's row, " \
        "and the copy's check finds nothing left of it", done.returncode == 0 \
        and [s.descr for slide in copy.slides for s in slide.shapes if s.id == "3"] == [
            "The left icon", "The right icon"] \
        and not any(l.startswith("NOTE:") for l in done.stderr.splitlines()) \
        and not any(c.startswith("pptx-alt") or c.endswith("no-alt") for c in left), \
        (done.stderr[-600:], left)


def case_web_titles(work):
    # One of each kind, made up: a site after a pipe, a short name after a
    # dash, a title cut off, a search engine's "What Is It", a numbered
    # section and its book, a stock site's words, and a stock site's name.
    examples = [
        "Marketing Mix Explained | Quizlet",
        "Why Do Supply Chains Fail? - Examplepedia",
        "Ten Tips for Better Slides - example.com",
        "Robot Shaking Hands With A Person ...",
        "Opportunity Cost - What Is It and Why It Matters",
        "4.3 Demand and Supply Together – Introductory Economics",
        "Download Free High-Quality Vectors of Teamwork",
        "Handshake Royalty-Free Images",
        "Woman with a tablet flat concept icon",
        "A laptop on a desk from Shutterstock",
        "Notebook vector illustration isolated on white background",
    ]
    found = [(pptxcheck.alt_problem(t, limit=0) or ("",))[0] for t in examples]
    yield "alt text copied from a web page with its picture, the page's title or a stock " \
        "site's caption, is found", found == ["pptx-alt-page-title"] * len(examples), \
        list(zip(found, examples))
    fine = [
        "Two overlapping circles model P(A | B) = P(A AND B)/P(B).",
        "The residual (|e|) is the vertical distance from a data point to the line.",
        "The cover of a book whose author is Jo Smith – Jones.",
        "A sign that reads “Recycling. What is it? And why does it matter?”",
        "A vector diagram showing the forces on a block, and the net force vector.",
        "Map of Europe in 1914, the Central Powers in gray.",
        "A flat, open field under a cloudy sky.",
        "A stock chart of the S&P 500 rising from 2010 to 2020.",
        "A comparison of raster and vector images of the same letter.",
        "A camera that takes high-quality images, beside a phone.",
        "A website with a flat design and a menu at the top.",
        "The Golden Gate Bridge at dusk - San Francisco Bay",
        # A label: a word or two, and a name after a dash.
        "Attribution - By",
        "Knowledge Check - Memo",
        # Made up, in the shapes a book's descriptions take that ended as
        # a title does: a matrix's row and a set's condition after a pipe,
        # a sequence going on, a long description's quotation and its
        # author, a word processor's button, a figure on a white ground.
        "An augmented matrix whose second row is [0 1 1 | 2].",
        "The solution set {x | x > 2} shaded on a number line.",
        "A sequence of multiples of 3: 3, 6, 9, 12, ...",
        "The counting numbers 1, 2, 3 …",
        "A stone plaque beside the entrance to a library, carved in capitals, that reads, "
        "THE PUBLIC LIBRARY IS OPEN TO EVERY READER - FOUNDER",
        "The Insert Pictures menu: This Device, Stock Images, and Online Pictures.",
        "The number seven isolated on a white background.",
    ]
    found = [pptxcheck.alt_problem(t, limit=0) for t in fine]
    yield "a description that only shares a pipe, a dash, an ellipsis, or a word with a page's " \
        "title isn't", found == [None] * len(fine), list(zip(found, fine))
    generated = pptxcheck.alt_problem("A clipboard with a paper on it\n\nAI-generated content may "
                                      "be incorrect.")
    yield "Office's generated description is found in its newer wording as in its older ones", \
        generated == ("pptx-alt-auto-generated", "A clipboard with a paper on it AI-generated "
                      "content may be incorrect.") \
        and pptxcheck.alt_problem("A dog Description automatically generated")[0] \
        == "pptx-alt-auto-generated", generated
    yield "the report says why: a web page's title, or that it says nothing and why, " \
        "in the words a book's report uses", \
        deckrun.reason_of("pptx-alt-page-title", examples[0]) == "a web page's title" \
        and deckrun.reason_of("pptx-alt-same-for-crops", "Two icons") \
        == "shared with a copy showing another part" \
        and deckrun.reason_of(*pptxcheck.alt_problem("Image.")) == "says nothing" \
        and deckrun.reason_of(*pptxcheck.alt_problem("j0309720")) \
        == "says nothing (a clip-art id)", ""


def case_credits(work):
    # Made up, in the forms a credit takes: Wikimedia Commons' attribution,
    # a work and its author, a license and an address, a source, a byline,
    # a courtesy line, a copyright line, and a caption's credit line.
    credits = [
        "By Jane Roe - Own work, CC BY-SA 4.0, https://commons.wikimedia.org/w/index.php?curid=1",
        "From _A Book of Networks_ by Jo Smith, Licensed CC-BY-SA 4.0",
        "Public Domain, https://commons.wikimedia.org/w/index.php?curid=2",
        "Source: Roe and Doe (2020, 41)",
        "Photo by Jane Roe on Flickr",
        "Image courtesy of the Example Archive",
        "© 2021 Jane Roe",
        "(c) 2021 Jane Roe",
        "Credit: Jane Roe/Example Agency",
    ]
    found = [pptxcheck.alt_problem(t, limit=0) for t in credits]
    yield "alt text that is only a credit is found, the detail its text", \
        found == [("pptx-alt-credit", t) for t in credits], list(zip(found, credits))
    fine = [
        # A license's badge.
        "Public Domain",
        "CC BY 4.0",
        "Creative Commons Attribution-ShareAlike graphic",
        "Painting by Claude Monet of water lilies on a pond",
        "By World War I, women had entered the workforce in large numbers.",
        "By May 1945, the war in Europe had ended.",
        "A car being charged at a station. (credit: Jane Roe, Flickr)",
        "Debits and credits in a T-account: Cash on the left, Revenue on the right.",
    ]
    found = [pptxcheck.alt_problem(t, limit=0) for t in fine]
    yield "a license's badge, a byline going on to say what the picture shows, a sentence " \
        "opening with By and a capital, and a description with a credit after it aren't", \
        found == [None] * len(fine), list(zip(found, fine))
    yield "the report says so, in the words a book's report uses", \
        deckrun.reason_of(*pptxcheck.alt_problem(credits[0])) == "a credit or a source", ""


UP, DOWN, CAMERA, CAMERA2 = png(1, 2, 3), png(4, 5, 6), png(7, 8, 9), png(11, 12, 13)


def case_shared_alt(work):
    path = deck(place(work, "alike.pptx"), [
        {"shapes": [title(2, "One"), pic(3, "rId2", SPOT, "A rising line"),
                    pic(4, "rId3", SPOT2, "A rising line.")],
         "images": {"rId2": UP, "rId3": DOWN}},
        {"shapes": [title(2, "Two"), pic(3, "rId2", SPOT, "a rising line"),
                    pic(4, "rId3", SPOT2, "Credit: Jane Roe"),
                    pic(5, "rId4", SPOT3, "A rising line", decorative=True)],
         "images": {"rId2": UP, "rId3": GREEN, "rId4": RED}},
        {"shapes": [title(2, "Three"), pic(3, "rId2", SPOT, "Two dots"),
                    pic(4, "rId3", SPOT2, "Two dots")],
         "images": {"rId2": DOTS, "rId3": DOTS}},
        {"shapes": [title(2, "Four"), pic(3, "rId2", SPOT, "IMG_2041"),
                    pic(4, "rId3", SPOT2, "IMG_2041")],
         "images": {"rId2": CAMERA, "rId3": CAMERA2}}])
    found = sorted((f.where, f.check, f.detail) for f in pptxcheck.check(pptxparse.read(path))
                   if f.check.startswith("pptx-alt"))
    yield "one alt text on different pictures is found on each copy, case and closing " \
        "punctuation aside, with how many others have it; not on copies of one picture in two " \
        "parts, a decorative one, or one another finding names", found == [
            ("slide 1, Picture 3", "pptx-alt-shared", "shared with 1 other picture: A rising line"),
            ("slide 1, Picture 4", "pptx-alt-shared",
             "shared with 1 other picture: A rising line."),
            ("slide 2, Picture 3", "pptx-alt-shared", "shared with 1 other picture: a rising line"),
            ("slide 2, Picture 4", "pptx-alt-credit", "Credit: Jane Roe"),
            ("slide 4, Picture 3", "pptx-alt-placeholder",
             "a camera's or tool's name for a file: IMG_2041"),
            ("slide 4, Picture 4", "pptx-alt-placeholder",
             "a camera's or tool's name for a file: IMG_2041")], found
    folder = place(work, "alike")
    project(folder)
    shutil.copy(path, place(folder, "alike.pptx"))
    run = convert(folder, "--check-only")
    alt = {r[0]: r for r in rows_of(place(folder, "image-alt-missing.csv"))}
    up, down, green, camera, camera2 = (rem.image_key(hashlib.sha256(data).hexdigest()) + ".png"
                                        for data in (UP, DOWN, GREEN, CAMERA, CAMERA2))
    yield "each picture has a row that says why, one for every copy of it", \
        run.returncode == 0 and sorted(alt) == sorted([up, down, green, camera, camera2]) \
        and alt[up][2:4] == ["alike.pptx slide 1; alike.pptx slide 2",
                             "shared with 1 other picture"] \
        and alt[down][3] == "shared with 1 other picture" \
        and alt[green][3] == "a credit or a source", (sorted(alt.values()), run.stderr[-400:])
    with open(place(folder, "image-alt.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Image", "Alt"], [down, "A falling line"]])
    again = convert(folder, "--check-only")
    left = sorted(r[0] for r in rows_of(place(folder, "image-alt-missing.csv")))
    yield "a row describing one of them leaves the other's alt text its own, so it has no row", \
        again.returncode == 0 and left == sorted([green, camera, camera2]), \
        (left, again.stderr[-400:])
    with open(place(folder, "image-alt.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Image", "Alt"], [down, "A falling line"],
                                  [camera, "A rising line"]])
    third = convert(folder, "--check-only")
    rows = {r[0]: r for r in rows_of(place(folder, "image-alt-missing.csv"))}
    yield "and a row giving a picture whose own alt text said nothing another's alt text is " \
        "compared as given", third.returncode == 0 and sorted(rows) == sorted([up, green, camera2]) \
        and rows[up][3] == "shared with 1 other picture", (sorted(rows.values()), third.stderr[-400:])


def app_xml(fonts, titles, names=("Fonts Used", "Theme", "Slide Titles")):
    """docProps/app.xml as PowerPoint writes it: the fonts a deck uses, its
    theme, and its slides' titles, each list counted in HeadingPairs and
    its entries in TitlesOfParts, an empty one written <vt:lpstr/>."""
    lists = list(zip(names, (fonts, ["Office Theme"], titles)))
    heading = "".join('<vt:variant><vt:lpstr>%s</vt:lpstr></vt:variant><vt:variant><vt:i4>%d'
                      '</vt:i4></vt:variant>' % (esc(n), len(items)) for n, items in lists)
    entries = "".join("<vt:lpstr>%s</vt:lpstr>" % esc(e) if e else "<vt:lpstr/>"
                      for _n, items in lists for e in items)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://'
            'schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://'
            'schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>Microsoft '
            'Office PowerPoint</Application><Slides>%d</Slides><HeadingPairs><vt:vector size="%d" '
            'baseType="variant">%s</vt:vector></HeadingPairs><TitlesOfParts><vt:vector size="%d" '
            'baseType="lpstr">%s</vt:vector></TitlesOfParts></Properties>'
            % (len(titles), 2 * len(lists), heading, sum(len(i) for _n, i in lists), entries))


def app_lists(xml):
    """The lists in an app.xml, as {name: entries}, if they add up."""
    heading = re.findall(r"<vt:lpstr>([^<]*)</vt:lpstr></vt:variant><vt:variant><vt:i4>(\d+)<", xml)
    entries = [html.unescape(m.group(1) or "") for m in re.finditer(
        r"<vt:lpstr/>|<vt:lpstr>([^<]*)</vt:lpstr>",
        re.search(r"<TitlesOfParts>.*</TitlesOfParts>", xml, re.S).group(0))]
    size = int(re.search(r'<TitlesOfParts><vt:vector size="(\d+)"', xml).group(1))
    out, at = {}, 0
    for name, n in heading:
        out[name] = entries[at:at + int(n)]
        at += int(n)
    return out if at == len(entries) == size else None


def with_app(path, xml):
    """A deck with docProps/app.xml, its relationship, and its type."""
    with zipfile.ZipFile(path) as z:
        members = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for info, data in members:
            if info.filename == "_rels/.rels":
                data = data.replace(b"</Relationships>", b'<Relationship Id="rId9" Type="http://'
                                    b'schemas.openxmlformats.org/officeDocument/2006/relationships/'
                                    b'extended-properties" Target="docProps/app.xml"/>'
                                    b"</Relationships>")
            elif info.filename == "[Content_Types].xml":
                data = data.replace(b"</Types>", b'<Override PartName="/docProps/app.xml" '
                                    b'ContentType="application/vnd.openxmlformats-officedocument.'
                                    b'extended-properties+xml"/></Types>')
            z.writestr(info, data)
        z.writestr("docProps/app.xml", xml)
    return path


def case_app_properties(work):
    xml = app_xml(["Montserrat", "Avenir Next", "Arial", "Georgia", "Futura"],
                  ["PowerPoint Presentation", "Kept", ""])
    out, n = rem.set_app_properties(xml, {"Avenir Next": "Arial", "Futura": "Helvetica"},
                                    ["The First", None, "A & B"])
    yield "the copy's list of fonts names a replacement in the font's place, or drops the font " \
        "where the replacement is listed, and its list of titles the titles it wrote", \
        n == 4 and app_lists(out) == {
            "Fonts Used": ["Montserrat", "Arial", "Georgia", "Helvetica"],
            "Theme": ["Office Theme"], "Slide Titles": ["The First", "Kept", "A & B"]} \
        and "<vt:lpstr>A &amp; B</vt:lpstr>" in out and '<vt:vector size="6"' in out, out
    same = [rem.set_app_properties(xml, {"Avenir Next": "Arial"}, ["One", "Two"])[0] == xml,
            rem.set_app_properties(xml, {"Courier": "Arial"}, [None, None, None]) == (xml, 0),
            rem.set_app_properties(app_xml(["Avenir Next"], ["PowerPoint Presentation"],
                                           ("Verwendete Schriftarten", "Design", "Folientitel")),
                                   {"Avenir Next": "Arial"}, ["One"])[1] == 0,
            rem.set_app_properties(xml.replace("<vt:i4>5</vt:i4>", "<vt:i4>4</vt:i4>"),
                                   {"Avenir Next": "Arial"}, ["One", None, None])[1] == 0]
    first, second = (re.search(r"<%s>.*?</%s>" % (n, n), xml, re.S).group(0)
                     for n in ("HeadingPairs", "TitlesOfParts"))
    swapped = xml.replace(first, "\0").replace(second, first).replace("\0", second)
    turned = rem.set_app_properties(swapped, {"Avenir Next": "Arial"}, ["One", None, None])
    yield "and so does one whose list of titles comes before its counts", \
        turned[1] == 2 and swapped.index("TitlesOfParts") < swapped.index("HeadingPairs") \
        and ET.fromstring(turned[0].encode("utf-8")) is not None \
        and turned[0].count("<HeadingPairs>") == turned[0].count("<TitlesOfParts>") == 1 \
        and app_lists(turned[0]) == {
            "Fonts Used": ["Montserrat", "Arial", "Georgia", "Futura"],
            "Theme": ["Office Theme"], "Slide Titles": ["One", "Kept", ""]}, turned
    yield "a list of titles that isn't one for each slide is left, and so is a file whose lists " \
        "change nothing, are named in another language, or don't add up", \
        same == [False, True, True, True] and app_lists(rem.set_app_properties(
            xml, {"Avenir Next": "Arial"}, ["One", "Two"])[0])["Slide Titles"] == [
                "PowerPoint Presentation", "Kept", ""], same
    path = with_app(embed_fonts(deck(os.path.join(work, "app.pptx"), [
        {"shapes": [textbox(2, "Heading", ["Growth"], (457200, 274320, 8229600, 1143000)),
                    font_box(3, "Body", "Avenir Next", AVENIR),
                    font_box(4, "Other", "Arial", ARIAL, y=2200000)]},
        {"shapes": [title(2, "Costs"), font_box(3, "More", "Avenir Next", AVENIR)]},
        {"shapes": [font_box(3, "Note", "Arial", ARIAL)]},
        {"shapes": [title(2, "Costs")]}]),
        [("Avenir Next", 4, AVENIR, ("regular",))]),
        app_xml(["Avenir Next", "Arial"], ["PowerPoint Presentation", "Costs",
                                           "PowerPoint Presentation", "Costs"]))
    out = os.path.join(work, "out", "app.pptx")
    rem.remediate(path, out, titles={"app/slide-256": "Growth", "app/slide-258": "A note",
                                     "app/slide-259": "Costs (2)"},
                  fonts={"Avenir Next": None})
    lists = app_lists(read_part(out, "docProps/app.xml"))
    yield "a copy whose fonts and titles change lists them so in its properties: a heading " \
        "made its title, a title above its slide, and a title another slide had", lists == {
            "Fonts Used": ["Arial"], "Theme": ["Office Theme"],
            "Slide Titles": ["Growth", "Costs", "A note", "Costs (2)"]}, lists
    plain = with_app(deck(os.path.join(work, "plain.pptx"), [{"shapes": [title(2, "Plain")]}]),
                     app_xml(["Calibri"], ["Plain"]).replace("Microsoft Office PowerPoint", "x"))
    out = os.path.join(work, "out", "plain.pptx")
    rem.remediate(plain, out, alts={})
    yield "a copy whose fonts and titles don't change keeps its properties byte for byte", \
        read_part_bytes(out, "docProps/app.xml") == read_part_bytes(plain, "docProps/app.xml"), ""


# ---------------------------------------------------------------------------
# convert.py over a folder of decks
# ---------------------------------------------------------------------------

def pandoc_ok():
    """Whether convert.py can read a book here, which it reads with Pandoc
    3.9 or later; a slides run needs none."""
    if shutil.which("pandoc") is None:
        print("  skip  pandoc not found; convert.py needs it for a book")
        return False
    version = subprocess.run(["pandoc", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < (3, 9):
        print(f"  skip  Pandoc {version} is too old; convert.py needs 3.9 or later")
        return False
    return True


SETTINGS = ("project.yaml", "conversion.yaml", "packaging.yaml")
REPORTS = ("-new.csv", "-missing.csv", "-report.csv", "-check.csv", "-repaired.csv")
SOURCES = (".pptx", ".ppt", ".odp", ".key", ".md", ".docx", ".png", ".jpg", ".txt")


def project(folder, part="slides"):
    """The folder made a project laid out with src/, its decks to go in
    the part's sources."""
    laidout.project(folder, part)
    return folder


def upstream(folder, name, settings=""):
    """A project's upstream/ made, and its settings naming a file there
    as what its decks are unpacked from."""
    os.makedirs(os.path.join(folder, "upstream"))
    with open(os.path.join(folder, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.unpacked\n  title: Unpacked\n"
                 "  parts:\n    slides:\n      kind: slides\n      from: upstream/%s\n%s"
                 % (name, settings))


def place(folder, *names):
    """Where a project keeps a file (project() makes one): its settings
    at its top, a sidecar and a report with its part's, a deck among the
    part's sources, and anything else a target's folder or a file in
    one. In any other folder, the names joined to it."""
    if not laidout.projectpaths.is_tree(folder):
        return os.path.join(folder, *names)
    paths = laidout.projectpaths.of(folder)
    first = names[0]
    if len(names) == 1:
        if first in SETTINGS:
            return paths.top(first)
        if first.endswith(REPORTS):
            # Asking makes the reports' folder, and a run takes only an
            # output/ it made: before a first run, the empty folders go.
            fresh = not os.path.isdir(os.path.join(folder, "output"))
            path = paths.report(first)
            if fresh:
                os.removedirs(os.path.dirname(path))
            return path
        if first.endswith(".csv"):
            return paths.sidecar(first)
        if first.endswith(SOURCES):
            return paths.source(first)
        return paths.target_dir(first)
    return paths.target_file(first, os.path.join(*names[1:]))


def convert(where, *flags):
    assert laidout.projectpaths.is_tree(where), where + " isn't laid out as a project"
    return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quiet", *flags],
                          cwd=where, capture_output=True, text=True, stdin=subprocess.DEVNULL)


def rows_of(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.reader(fh))[1:]


def case_convert(work):
    folder = place(work, "decks")
    project(folder)
    messy_deck(place(folder, "messy.pptx"))
    clean_deck(place(folder, "clean.pptx"))
    deck(place(folder, "numbers.pptx"), [
        {"shapes": [title(2, "Growth"), table(4, [["Year", "GDP"], ["2020", "1.0"], ["2021", "1.1"]],
                                              (457200, 1600200, 6000000, 1200000))]}])
    with open(place(folder, "README.md"), "w") as fh:
        fh.write("# About these slides\n")
    first = convert(folder, "--check-only")
    alt = rows_of(place(folder, "image-alt-missing.csv"))
    yield "--check-only on a folder of decks: the reports, and no copies", \
        first.returncode == 0 and alt and not os.path.exists(place(folder, "remediated")) \
        and os.path.exists(place(folder, "slides-check.csv")), first.stderr[-600:]
    second = convert(folder)
    yield "a folder of decks alone is slides: the implied target writes a copy of each", \
        second.returncode == 0 and sorted(os.listdir(place(folder, "remediated"))) == \
        ["clean.pptx", "messy.pptx", "numbers.pptx"] and "Output check: 3 deck(s)" in second.stderr, \
        second.stderr[-800:]
    keys = [r[0] for r in alt]
    picture = next(k for k in keys if k.startswith("media/"))
    yield "a picture's row is keyed on its content, and its image is where the key says", \
        re.fullmatch(r"media/[0-9a-f]{16}\.png", picture) is not None \
        and os.path.isfile(laidout.projectpaths.of(folder).report_picture(picture)), keys
    yield "an object's row is keyed on its deck, slide, and shape", \
        "messy/slide-257/shape-5" in keys and "messy/slide-260/shape-6" in keys, keys
    tables = rows_of(place(folder, "table-headers-new.csv"))
    titles = rows_of(place(folder, "slide-titles-new.csv"))
    by_source = {r[5]: r for r in tables}
    merged = deckrun.census_guess(pptxparse.read(place(folder, "messy.pptx"))
                                  .slides[2].shapes[1].table)
    yield "a table with no header row gets a row with the census's guess, drafted by TI", \
        len(tables) == 2 and by_source["numbers.pptx slide 1"][1] in ("first-row", "both") \
        and by_source["numbers.pptx slide 1"][8] == "TI" \
        and by_source["numbers.pptx slide 1"][6] == "Growth", tables
    yield "and a table the census can't guess gets an empty row, nobody's draft", \
        merged == "" and by_source["messy.pptx slide 3"][1:2] == [""] \
        and by_source["messy.pptx slide 3"][8] == "", (merged, tables)
    slide_rows = [r for r in titles if "/" in r[0]]
    yield "each untitled slide gets a row, and each titled as one before it a drafted one", \
        [r[:2] + r[3:4] for r in slide_rows] == [
            ["messy/slide-256", "", ""], ["messy/slide-257", "", ""],
            ["messy/slide-259", "Costs (2)", "TI"], ["messy/slide-262", "Words (2)", "TI"]] \
        and slide_rows[2][2] == "messy.pptx slide 4, titled as slide 3 is", titles
    yield "and a deck with no title slide, its properties' title not its first slide's, a " \
        "row of its own, keyed on its name", [r[:2] + r[3:4] for r in titles if "/" not in r[0]] \
        == [["numbers", "Growth", "TI"]], titles
    orders = rows_of(place(folder, "reading-order-new.csv"))
    yield "a slide read out of its layout's order gets a row with an order drafted", \
        [r[:2] for r in orders] == [["messy/slide-259", "2 4"]] and orders[0][5] == "TI", orders
    # Decide everything, adopting the reports' rows as a person would.
    with open(place(folder, "image-alt.csv"), "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(deckrun.ALT_COLUMNS)
        for i, row in enumerate(alt):
            writer.writerow([row[0], "[decorative]" if "says nothing" in row[3] else
                             "" if row[3].startswith("too long") else
                             "Described, number %d" % i] + row[2:])
    # The census's row adopted as it stands, a person's value where it has
    # none, as TI's draft and a person's own.
    with open(place(folder, "table-headers.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TABLE_COLUMNS] + [
            [r[0], r[1] or "first-row"] + r[2:] for r in tables])
    with open(place(folder, "slide-titles.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TITLE_COLUMNS] + [[r[0], r[1] or "Slide %d" % i] + r[2:]
                                                            for i, r in enumerate(titles, 1)])
    with open(place(folder, "reading-order.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.ORDER_COLUMNS] + orders)
    with open(place(folder, "project.yaml"), "w") as fh:
        fh.write("project:\n  language: en-US\n")
    third = convert(folder)
    found = rows_of(place(folder, "output-check.csv"))
    left = sorted({r[1] for r in found})
    yield "with every decision made, the reports are gone", \
        third.returncode == 0 and not any(os.path.exists(place(folder, n)) for n in (
            "image-alt-missing.csv", "table-headers-new.csv", "slide-titles-new.csv",
            "reading-order-new.csv")), third.stderr[-800:]
    decided = {"pptx-slide-no-title", "pptx-object-no-alt", "pptx-table-no-header",
               "pptx-alt-placeholder", "pptx-alt-is-file-name", "pptx-no-language",
               "pptx-no-core-title", "pptx-shape-no-alt", "pptx-alt-auto-generated",
               "pptx-reading-order", "pptx-duplicate-title"}
    yield "and the copies' check finds nothing that was decided, but alt text kept as it was", \
        not decided & set(left) and "pptx-alt-too-long" in left, left
    copy = pptxparse.read(place(folder, "remediated", "messy.pptx"))
    yield "the copy has the titles, the language, the title in its properties, and the order", \
        [s.title for s in copy.slides][:2] == ["Slide 1", "Slide 2"] \
        and copy.default_language == "en-US" and copy.core_title == "Slide 1" \
        and [s.id for s in copy.slides[3].shapes] == ["2", "4"] \
        and [s.title for s in copy.slides][2:7] == ["Costs", "Costs (2)", "Media", "Words",
                                                    "Words (2)"], \
        ([s.title for s in copy.slides], copy.default_language, copy.core_title,
         [s.id for s in copy.slides[3].shapes])
    yield "the run says how many slides got a title in place of one another slide has", \
        "remediated: 2 slide(s) given the title slide-titles.csv gives in place of one another " \
        "slide has." in third.stderr, third.stderr[-800:]
    yield "the table's row is used, and a drafted row nobody reviewed is said to be", \
        "drafted by TextbookImprover or a model and not yet reviewed" in third.stderr \
        and copy.slides[2].shapes[1].table.first_row, third.stderr[-400:]
    # A row whose key no deck has is said to be stale.
    with open(place(folder, "slide-titles.csv"), "a", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerow(["messy/slide-999", "Gone"])
    fourth = convert(folder, "--check-only")
    yield "a sidecar row matching no slide is named", \
        "1 row(s) of slide-titles.csv match no slide" in fourth.stderr, fourth.stderr[-500:]


def case_folders(work):
    # A book's folder with a deck in it: the deck is left out, and said to be.
    # A book is read by Pandoc; the rest is slides, which need none.
    book = place(work, "book")
    project(book, "book")
    with open(place(book, "one.md"), "w") as fh:
        fh.write("---\ntitle: One\n---\n\n# One\n\nText.\n")
    clean_deck(place(book, "talk.pptx"))
    with open(place(book, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: org.example.slides\n  title: A Book\n")
    if pandoc_ok():
        result = convert(book, "--check-only")
        yield "a deck beside a book's pages is left out, and the run says so", \
            result.returncode == 0 and "1 PowerPoint deck(s) here are left out (talk.pptx)" \
            in result.stderr and not os.path.exists(place(book, "slides-check.csv")), \
            result.stderr[-500:]
    # project.kind: slides makes it slides, where Markdown is a deck too: a
    # folder of both kinds stops, nothing written.
    with open(place(book, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: org.example.slides\n  title: A Book\n  kind: slides\n")
    result = convert(book, "--check-only")
    yield "project.kind: slides with a deck of each kind stops, and says to part them", \
        result.returncode != 0 and "1 PowerPoint deck(s) and 1 written in Markdown " \
        "(talk.pptx, one.md)" in result.stderr and "part of its own" in result.stderr \
        and not os.path.exists(place(book, "slides-check.csv")), result.stderr[-500:]
    # A Word file in a folder of PowerPoint decks is left out, and said to be.
    os.remove(place(book, "one.md"))
    shutil.copy(clean_deck(place(work, "word-stand-in.pptx")),
                place(book, "notes.docx"))
    result = convert(book, "--check-only")
    yield "project.kind: slides makes it slides, with the pages left out", \
        result.returncode == 0 and "1 file(s) here are left out (notes.docx)" in result.stderr \
        and "decks, PowerPoint or Markdown" in result.stderr \
        and os.path.exists(place(book, "slides-check.csv")), result.stderr[-500:]
    # Decks in a zip, wrapped in a folder, with macOS's leftovers.
    zipped = place(work, "zipped")
    project(zipped)
    clean = clean_deck(place(work, "clean.pptx"))
    upstream(zipped, "slides.zip")
    with zipfile.ZipFile(os.path.join(zipped, "upstream", "slides.zip"), "w") as z:
        z.write(clean, "Slides/clean.pptx")
        z.writestr("__MACOSX/Slides/._clean.pptx", b"junk")
        link = zipfile.ZipInfo("Slides/elsewhere")
        link.external_attr = (0o120777 << 16)          # a link, as Info-ZIP stores one
        z.writestr(link, "/etc/passwd")
    result = convert(zipped)
    yield "decks in a zip are unpacked and remediated, a link in it refused and reported", \
        result.returncode == 0 and os.path.exists(place(zipped, "clean.pptx")) \
        and os.path.exists(place(zipped, "remediated", "clean.pptx")) \
        and not os.path.lexists(laidout.projectpaths.of(zipped).source("elsewhere")) \
        and rows_of(place(zipped, "unpack-report.csv")) == [
            ["Slides/elsewhere", "not-a-file", "a link or a special file, not a file; not extracted"]] \
        and "upstream/slides.zip unpacked into" in result.stderr \
        and "unpack-report.csv lists what it held that wasn't written" in result.stderr, \
        result.stderr[:500]
    # Decks in a .tgz, its link refused; the copies packed, and left alone after.
    tarred = place(work, "tarred")
    project(tarred)
    upstream(tarred, "slides.tgz")
    with tarfile.open(os.path.join(tarred, "upstream", "slides.tgz"), "w:gz") as t:
        t.add(clean, "Slides/clean.pptx")
        link = tarfile.TarInfo("Slides/elsewhere")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        t.addfile(link)
        junk = tarfile.TarInfo("Slides/._clean.pptx")
        junk.size = 4
        t.addfile(junk, io.BytesIO(b"junk"))
    with open(place(tarred, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  fixed:\n    format: source\n    archive: zip\n")
    result = convert(tarred)
    report = rows_of(place(tarred, "unpack-report.csv"))
    yield "decks in a tgz are unpacked, a link in it refused and reported", \
        result.returncode == 0 and os.path.exists(place(tarred, "clean.pptx")) \
        and not os.path.lexists(laidout.projectpaths.of(tarred).source("elsewhere")) \
        and not os.path.exists(laidout.projectpaths.of(tarred).source("._clean.pptx")) \
        and report == [["Slides/elsewhere", "not-a-file",
                        "a link or a special file, not a file; not extracted"]], \
        (report, result.stderr[-400:])
    with zipfile.ZipFile(place(tarred, "fixed.zip")) as z:
        packed = z.namelist()
    again = convert(tarred)
    yield "archive: zip packs the target's folder beside it, and a later run lets it be", \
        packed == ["fixed/clean.pptx"] and again.returncode == 0 \
        and "fixed.zip" not in again.stderr.replace("packed into output/fixed.zip", ""), \
        (packed, again.stderr[-300:])
    # A deck that can't be read: the copies that could be written are, and
    # nothing is archived, so a whole-looking archive is never half the set.
    os.remove(place(tarred, "fixed.zip"))
    with open(place(tarred, "broken.pptx"), "wb") as fh:
        fh.write(b"not a deck")
    broken = convert(tarred)
    yield "with a deck that can't be read, nothing is archived, and the run says so", \
        broken.returncode == 1 and not os.path.exists(place(tarred, "fixed.zip")) \
        and os.path.exists(place(tarred, "fixed", "clean.pptx")) \
        and "nothing was archived" in broken.stderr \
        and "broken.pptx couldn't be read as a PowerPoint deck: it isn't a PowerPoint file" \
        in broken.stderr, broken.stderr[-400:]
    # The audit reads a deck, and remediate.py writes one.
    audited = place(work, "audited")
    result = subprocess.run(["python3", os.path.join(BIN, "audit.py"), clean, "-o", audited,
                             "--no-cache", "--quick"], capture_output=True, text=True)
    rows = rows_of(place(audited, "audit.csv"))
    yield "audit.py reads a deck, and finds a clean one clean", \
        result.returncode == 0 and rows == [] and "clean.pptx: 0 finding(s)" in result.stderr, \
        result.stderr[-300:]
    messy = messy_deck(place(work, "messy.pptx"))
    sidecar = place(work, "titles.csv")
    with open(sidecar, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Slide", "Title"], ["messy/slide-256", "Opening"],
                                  ["messy/slide-260", "Video"]])
    order = place(work, "order.csv")
    with open(order, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["messy/slide-259", "2 4"], ["messy/slide-260", "6 4 4"]])
    result = subprocess.run(["python3", os.path.join(ROOT, "util", "remediate.py"), messy,
                             "--slide-titles", sidecar, "--reading-order", order,
                             "--out", place(work, "util-out")],
                            capture_output=True, text=True)
    copy = pptxparse.read(place(work, "util-out", "messy.pptx"))
    yield "remediate.py writes a deck's decisions too, the reading order among them", \
        result.returncode == 0 and copy.slides[0].title == "Opening" \
        and copy.slides[4].title == "Media" and "slides: 1 slide-titles row(s) not used: each " \
        "is for a slide with a title of its own that no other slide in its deck has, which the " \
        "copy keeps." in result.stderr \
        and [s.id for s in copy.slides[3].shapes] == ["2", "4"] \
        and "1 title(s) added above their slides, 1 slide(s) put in the reading order given" \
        in result.stderr and "the reading order for messy/slide-260 isn't written: it names 4 " \
        "twice" in result.stderr, result.stderr[-500:]
    # A deck's bare links and equations, beside a page with the same link:
    # the slides line counts the decks' alone.
    maths = deck(place(work, "maths.pptx"), [
        {"shapes": [title(2, "Means"), equation(4, BAR_OMML)]}])
    page = place(work, "page.html")
    with open(page, "w", encoding="utf-8") as fh:
        fh.write('<html lang="en"><head><title>Page</title></head><body><p>'
                 '<a href="https://example.org">https://example.org</a></p></body></html>')
    links = place(work, "links.csv")
    with open(links, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["URL", "Replacement", "Title"],
                                  ["https://example.org", "Example", "An example"]])
    result = subprocess.run(["python3", os.path.join(ROOT, "util", "remediate.py"), messy, maths,
                             page, "--links", links, "--repair-equations",
                             "--out", place(work, "util-links")],
                            capture_output=True, text=True)
    copy = pptxparse.read(place(work, "util-links", "messy.pptx"))
    found = [(l.text, l.target, l.tooltip) for s in copy.slides for shape in s.all_shapes()
             for l in shape.links if l.external]
    yield "remediate.py writes a deck's bare links and equations, and counts the decks' alone", \
        result.returncode == 0 and found == [("Example", "https://example.org", "An example")] \
        and read_part(place(work, "util-links", "maths.pptx"),
                      "ppt/slides/slide1.xml").count("<m:t>¯</m:t>") == 2 \
        and "1 bare link(s) given a replacement; 1 equation(s) repaired;" in result.stderr \
        and "Example</a>" in open(place(work, "util-links", "page.html"),
                                  encoding="utf-8").read(), (found, result.stderr[-600:])


def case_no_pandoc(work):
    """convert.py with no Pandoc on the PATH: a slides run reads and writes
    its decks itself, and a book says what it needs."""
    tools = place(work, "bin")
    os.makedirs(tools)
    put_python(tools)

    def bare_run(where):
        return subprocess.run([place(tools, "python3"), os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quiet"], cwd=where, env=dict(os.environ, PATH=tools),
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
    decks = place(work, "decks")
    project(decks)
    messy_deck(place(decks, "messy.pptx"))
    result = bare_run(decks)
    yield "a slides run needs no Pandoc: the reports and the copies", \
        result.returncode == 0 and os.path.exists(place(decks, "remediated", "messy.pptx")) \
        and os.path.exists(place(decks, "image-alt-missing.csv")), result.stderr[-500:]
    book = place(work, "book")
    project(book, "book")
    with open(place(book, "one.md"), "w") as fh:
        fh.write("---\ntitle: One\n---\n\n# One\n\nText.\n")
    with open(place(book, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: org.example.book\n  title: A Book\n")
    result = bare_run(book)
    yield "and a book's run says it needs Pandoc 3.9 or later", \
        result.returncode != 0 and "pandoc not found. Version 3.9 or later is required." \
        in result.stderr, result.stderr[-300:]


# ---------------------------------------------------------------------------
# A deck converted: read as a deck written in Markdown is (pptxsource.py)
# ---------------------------------------------------------------------------

BULLETED = ('<a:lvl1pPr marL="342900" indent="-342900"><a:buFont typeface="Arial"/>'
            '<a:buChar char="&#8226;"/><a:defRPr sz="2800"/></a:lvl1pPr>'
            '<a:lvl2pPr marL="742950" indent="-285750"><a:buFont typeface="Arial"/>'
            '<a:buChar char="&#8211;"/><a:defRPr sz="2400"/></a:lvl2pPr>')
M_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
A14_CHOICE = ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-'
              'compatibility/2006"><mc:Choice xmlns:a14="http://schemas.microsoft.com/office/'
              'drawing/2010/main" Requires="a14">%s</mc:Choice><mc:Fallback>%s</mc:Fallback>'
              '</mc:AlternateContent>')
PLAIN = '<a:pPr marL="0" indent="0"><a:buNone/></a:pPr>'
BREAK = '<a:br><a:rPr lang="en-US"/></a:br>'
GRAY, GOLD, PINK = png(120, 120, 120), png(200, 160, 0), png(240, 120, 160)
SLIDE_ID = 255     # a slide's id is this and its number, as presentation_xml() gives them


def bulleted_master():
    """The usual master, its body text bulleted at two levels, as a
    master PowerPoint makes is."""
    plain = '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="2800"/></a:lvl1pPr></p:bodyStyle>'
    xml = master_xml()
    assert xml.count(plain) == 1
    return xml.replace(plain, "<p:bodyStyle>%s</p:bodyStyle>" % BULLETED)


def r(text, click="", **props):
    """A run, props its a:rPr's attributes, click an a:hlinkClick."""
    attrs = "".join(' %s="%s"' % (k, v) for k, v in props.items())
    return '<a:r><a:rPr lang="en-US"%s>%s</a:rPr><a:t>%s</a:t></a:r>' % (attrs, click, esc(text))


def p(*pieces, ppr=""):
    return "<a:p>%s%s</a:p>" % (ppr, "".join(pieces))


def lvl(n, bullet=""):
    return '<a:pPr lvl="%d">%s</a:pPr>' % (n, bullet)


def shape(shape_id, name, paragraphs, ph=None, box=None):
    """A shape holding paragraphs as written: a placeholder, placed by its
    layout unless box says, or a text box."""
    sppr = ('<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>' % xfrm(*box)
            if box else "<p:spPr/>")
    return ("<p:sp>%s%s<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>"
            % (nv("sp", shape_id, name, ph=ph), sppr, "".join(paragraphs)))


def math(body, display=False):
    """Office math in a paragraph, as PowerPoint writes it."""
    if display:
        return '<a14:m><m:oMathPara %s><m:oMath>%s</m:oMath></m:oMathPara></a14:m>' % (M_NS, body)
    return "<a14:m><m:oMath %s>%s</m:oMath></a14:m>" % (M_NS, body)


def in_a14(xml, shape_id):
    """A shape holding an equation, in AlternateContent as PowerPoint wraps
    one, its Fallback another shape with the same id."""
    return A14_CHOICE % (xml, rect(shape_id, "Fallback %d" % shape_id, (0, 0, 914400, 914400)))


def notes_of(paragraphs):
    """A notes slide whose body holds paragraphs as written."""
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:notes %s><p:cSld>'
            '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            '</p:nvGrpSpPr><p:grpSpPr/><p:sp>%s<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>%s'
            '</p:txBody></p:sp></p:spTree></p:cSld></p:notes>'
            % (NS, nv("sp", 3, "Notes Placeholder 2", ph='<p:ph type="body" idx="1"/>'),
               "".join(paragraphs)))


def bulleted_notes_master():
    """A notes master whose notes style bullets its first two levels, and
    whose body placeholder's list style takes the second's away."""
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:notesMaster %s>'
            '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            '</p:nvGrpSpPr><p:grpSpPr/><p:sp>%s<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle>'
            '<a:lvl2pPr><a:buNone/></a:lvl2pPr></a:lstStyle><a:p/></p:txBody></p:sp>'
            '</p:spTree></p:cSld><p:notesStyle><a:lvl1pPr marL="171450" indent="-171450">'
            '<a:buFont typeface="Arial"/><a:buChar char="&#8226;"/></a:lvl1pPr>'
            '<a:lvl2pPr marL="628650" indent="-171450"><a:buFont typeface="Arial"/>'
            '<a:buChar char="&#8226;"/></a:lvl2pPr></p:notesStyle></p:notesMaster>'
            % (NS, nv("sp", 2, "Notes Placeholder 1", ph='<p:ph type="body" idx="1"/>')))


def linked_pic(shape_id, rid, link_rid, box, descr):
    """A picture that is a link, as its own properties say."""
    return pic(shape_id, rid, box, descr).replace(
        'descr="%s"/>' % esc(descr), 'descr="%s"><a:hlinkClick r:id="%s"/></p:cNvPr>'
        % (esc(descr), link_rid))


def tc(paragraphs, attrs=""):
    """A table cell holding paragraphs as written."""
    return ("<a:tc%s><a:txBody><a:bodyPr/><a:lstStyle/>%s</a:txBody><a:tcPr/></a:tc>"
            % (attrs, "".join(paragraphs) or "<a:p/>"))


BAR = '<m:acc><m:accPr><m:chr m:val="&#175;"/></m:accPr><m:e><m:r><m:t>x</m:t></m:r></m:e></m:acc>'
FIELD = "https://example.org/data"
WIDE = (457200, 1600200, 8229600, 900000)
LOW = (457200, 3000000, 8229600, 900000)


def reader_deck(path):
    """A deck holding what the reader reads, on a master whose body text is
    bulleted: a title slide, two sections, formatting, lists inherited and
    numbered, links of every kind, tables, pictures, equations, notes, a
    slide with no title, a hidden one, objects it can't convert, a title
    from the sidecar, and a reading order from it."""
    return deck(path, [
        # 1, the title slide
        {"shapes": [title(2, "A Course of Talks", "ctrTitle", box=TITLE_BOX),
                    shape(3, "Subtitle 2", [p(r("Week one")), p(r("Second line"))],
                          ph='<p:ph type="subTitle" idx="1"/>'),
                    pic(4, "rId2", (457200, 4000000, 1000000, 1000000), "A lecture hall")],
         "images": {"rId2": PINK}, "notes": "Welcome everyone."},
        # 2
        {"shapes": [title(2, "Formatting"), shape(3, "Content Placeholder 2", [
            p(r("Plain "), r("bold", b="1"), r(" and "), r("italic", i="1"), r(" and "),
              r("under", u="sng"), r(" and "), r("struck", strike="sngStrike"), r(" and "),
              r("caps", cap="small"), r(" H"), r("2", baseline="-25000"), r("O, x"),
              r("2", baseline="30000"), r("."), ppr=PLAIN),
            p(r("H", i="1"), r("0", i="1", baseline="-25000"), r(" holds."), ppr=PLAIN),
            p(r("First line "), BREAK, r("second line"), ppr=PLAIN),
            p(r("Bold st", b="1"), r("ill bold", b="1"), ppr=PLAIN)],
            ph='<p:ph idx="1"/>')],
         "notes": notes_of([p(r("Ask "), r("who", b="1"), r(" paid.")),
                            p(r("One"), ppr='<a:pPr><a:buChar char="&#8226;"/></a:pPr>'),
                            p(r("Two"), ppr='<a:pPr><a:buChar char="&#8226;"/></a:pPr>')])},
        # 3
        {"shapes": [title(2, "Lists"), shape(3, "Content Placeholder 2", [
            p(r("Apples")), p(r("Pears")), p(r("Green"), ppr=lvl(1)), p(r("Red"), ppr=lvl(1)),
            p(r("Plums")), p(r("Then:"), ppr=PLAIN),
            p(r("Third"), ppr=lvl(0, '<a:buAutoNum type="alphaLcParenR" startAt="3"/>')),
            p(r("Fourth"), ppr=lvl(0, '<a:buAutoNum type="alphaLcParenR" startAt="3"/>')),
            p(r("More about the fourth."), ppr=lvl(1, "<a:buNone/>")), p()],
            ph='<p:ph idx="1"/>')]},
        # 4
        {"shapes": [title(2, "Links"), shape(3, "TextBox 2", [
            p(r("See "), r("the source", click='<a:hlinkClick r:id="rId3" tooltip="Where the '
                                               'data are"/>'), r(".")),
            p(r("Back to "), r("formatting", click='<a:hlinkClick r:id="rId4" action="ppaction'
                                                    '://hlinksldjump"/>'), r(".")),
            p(r("Run "), r("a macro", click='<a:hlinkClick r:id="" action="ppaction://macro?'
                                            'name=Hello"/>'), r(".")),
            p(r("Next", click='<a:hlinkClick r:id="" action="ppaction://hlinkshowjump?'
                              'jump=nextslide"/>')),
            p(r("See "), r("the hidden one", click='<a:hlinkClick r:id="rId6" action="ppaction'
                                                    '://hlinksldjump"/>'), r("."))], box=WIDE),
            linked_pic(4, "rId5", "rId3", (457200, 4000000, 1000000, 1000000), "A chart")],
         "links": {"rId3": FIELD}, "slide_links": {"rId4": 2, "rId6": 9},
         "images": {"rId5": GRAY}},
        # 5, Part Two
        {"shapes": [title(2, "A Table"),
                    table(3, [["Name", "Value", "Note"], ["x", "both", ""], ["y", "1", "a b"]],
                          WIDE, first_row=True, first_col=True,
                          cells={0: [cell("Name", True), cell("Value", True), cell("Note", True)],
                                 1: [cell("x"), tc([p(r("both"))], ' gridSpan="2"'),
                                     tc([], ' hMerge="1"')],
                                 2: [cell("y"), cell("1"), tc([p(r("a")), p(r("b"))])]}),
                    table(4, [["Year", "Rate"], ["2020", "3"]], LOW)]},
        # 6
        {"shapes": [title(2, "Pictures"),
                    pic(3, "rId2", SPOT, "A red square"), pic(4, "rId3", SPOT2, decorative=True),
                    pic(5, "rId4", SPOT3, "Old words"), pic(6, "rId5", SPOT4, "Its own words"),
                    cropped(7, "rId6", (6000000, 4000000, 1000000, 1000000), LEFT, "...")],
         "images": {"rId2": RED, "rId3": GREEN, "rId4": BLUE, "rId5": GOLD, "rId6": GRAY}},
        # 7
        {"shapes": [title(2, "Equations"),
                    in_a14(shape(3, "TextBox 2", [
                        p(r("The mean "), math(BAR + "<m:r><m:t>=1</m:t></m:r>"), r(" is shown.")),
                        p(math("<m:r><m:t>y=2</m:t></m:r>", display=True))], box=WIDE), 3),
                    in_a14(table(4, [["Term", "z=3"]], LOW, first_row=True, cells={0: [
                        cell("Term"), tc([p(math("<m:r><m:t>z=3</m:t></m:r>"))])]}), 4)]},
        # 8, no title
        {"shapes": [shape(2, "TextBox 1", [p(r("No title here."))], box=WIDE)]},
        # 9, hidden
        {"shapes": [title(2, "Hidden"), content(3, ["Not shown."])], "hidden": True},
        # 10
        {"shapes": [title(2, "Objects"), chart(3, "rId2", WIDE, "Sales by year"),
                    group(4, [shape(5, "TextBox 4", [p(r("Left box"))], box=(0, 0, 100, 100)),
                              shape(6, "TextBox 5", [p(r("Right box"))], box=(100, 0, 100, 100))],
                          LOW, descr="Two boxes"),
                    video(7, "rId3", SPOT4)],
         "charts": ("rId2",), "videos": ("rId3",)},
        # 11, its heading a text box the sidecar makes its title
        {"shapes": [shape(2, "TextBox 1", [p(r("A Heading"))], box=TITLE_BOX),
                    shape(3, "TextBox 2", [p(r("Body text."))], box=WIDE)]},
        # 12, read in the order the sidecar gives
        {"shapes": [title(2, "Order"), shape(4, "TextBox 3", [p(r("Second words"))], box=LOW),
                    shape(3, "TextBox 2", [p(r("First words"))], box=WIDE)]},
    ], sections=[("Part One", [0, 1, 2, 3]), ("Part Two", list(range(4, 12)))],
        master=bulleted_master())


def inline_text(inlines):
    """Inlines as text, formatting aside."""
    out = []
    for inline in inlines:
        kind = inline["t"]
        if kind == "Str":
            out.append(inline["c"])
        elif kind in ("Space", "LineBreak"):
            out.append(" ")
        elif kind == "Math":
            out.append("$%s$" % inline["c"][1])
        elif kind in ("Link", "Image", "Span"):
            out.append(inline_text(inline["c"][1]))
        elif isinstance(inline.get("c"), list):
            out.append(inline_text(inline["c"]))
    return "".join(out)


def slide_blocks(doc, heading):
    """A slide's blocks, after its heading (its text) to the next heading
    or rule; none for no such heading."""
    blocks = doc["blocks"]
    for i, block in enumerate(blocks):
        if block["t"] == "Header" and inline_text(block["c"][2]) == heading:
            out = []
            for later in blocks[i + 1:]:
                if later["t"] in ("Header", "HorizontalRule"):
                    break
                out.append(later)
            return out
    return []


def walk_json(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk_json(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk_json(value)


def of_kind(node, kind):
    return [n for n in walk_json(node) if n.get("t") == kind]


def S(text):
    return {"t": "Str", "c": text}


SP = {"t": "Space"}


def reader_sidecars(folder, path):
    """The sidecars for reader_deck's decisions: a picture's alt text by its
    image and another's by its shape, over its image's in the deck, the
    header row of the table that has none, the title of the slide whose
    heading is a text box, and the reading order of the slide whose shapes
    are out of order."""
    deck_ = pptxparse.read(path)
    blue = next(s for s in deck_.slides[5].all_shapes() if s.id == "5").image[1]
    gold = next(s for s in deck_.slides[5].all_shapes() if s.id == "6").image[1]
    plain = next(s for s in deck_.slides[4].all_shapes() if s.id == "4").table.key()
    files = {"image-alt.csv": "Image,Alt\n%s.png,New words\nReader/slide-%d/shape-6,Shape words\n"
                              "%s.png,The image's words\n"
                              % (rem.image_key(blue), SLIDE_ID + 6, rem.image_key(gold, "Reader")),
             "table-headers.csv": "key,headers\n%s,first-row\n" % plain,
             "slide-titles.csv": "Slide,Title\nReader/slide-%d,A Heading\n" % (SLIDE_ID + 11),
             "reading-order.csv": "Slide,Order\nReader/slide-%d,2 3 4\n" % (SLIDE_ID + 12)}
    for name, text in files.items():
        with open(place(folder, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    return blue


def case_reader_columns(work):
    """A Two Content or Comparison slide read as Pandoc's columns, each
    shape in the column it stands in, in reading order, as a deck written
    in Markdown has them; not where a shape stands across the middle, where
    the reading order goes back to the left column after the right, or on
    another layout, two text boxes side by side on Title and Content."""
    if not pandoc_ok():
        return
    import pptxsource
    folder = os.path.join(work, "decks")
    os.makedirs(folder)
    left, right = (457200, 1600200, 5486400, 4525963), (6248400, 1600200, 5486400, 4525963)
    head_left, head_right = (457200, 1600200, 5486400, 600000), (6248400, 1600200, 5486400, 600000)
    low_left, low_right = (457200, 2300000, 5486400, 3800000), (6248400, 2300000, 5486400, 3800000)
    across = (457200, 1600200, 11277600, 1000000)

    def laid_out(kind, name):
        return layout_xml().replace('type="obj"', 'type="%s"' % kind).replace(
            'name="Title and Content"', 'name="%s"' % name)

    def slide(heading, *boxes):
        return {"shapes": [title(2, heading)] + [
            textbox(3 + n, "Text %d" % n, [words], box) for n, (words, box) in enumerate(boxes)]}
    two = deck(os.path.join(folder, "two.pptx"), [
        slide("Two Sides", ("Left words", left), ("Right words", right)),
        slide("Back Again", ("First right", right), ("Then left", left)),
        slide("Across", ("Left words", left), ("Across the slide", across),
              ("Right words", right))],
        layout=laid_out("twoObj", "Two Content"))
    compared = deck(os.path.join(folder, "compared.pptx"), [
        slide("Compared", ("Before", head_left), ("Old way", low_left), ("After", head_right),
              ("New way", low_right))], layout=laid_out("twoTxTwoObj", "Comparison"))
    plain = deck(os.path.join(folder, "plain.pptx"), [
        slide("Side by Side", ("Left words", left), ("Right words", right))])

    def slides(path):
        """[(title, its blocks as (kind, classes, texts))] of each slide."""
        doc, record = pptxsource.read(path, folder, work, api_version=pptxsource.api_version())
        out = []
        for block in doc["blocks"]:
            if block["t"] == "Header":
                out.append((inline_text(block["c"][2]), []))
            elif out and block["t"] == "Div":
                out[-1][1].append(("Div", block["c"][0][1], [
                    [inline_text(b["c"]) for b in column["c"][1]]
                    for column in block["c"][1]]))
            elif out:
                out[-1][1].append((block["t"], [], inline_text(block["c"])))
        return out, record
    two_read, two_record = slides(two)
    compared_read, _ = slides(compared)
    plain_read, _ = slides(plain)
    yield "a Two Content slide is Pandoc's columns, each text box in the column it stands in", \
        two_read[0] == ("Two Sides", [("Div", ["columns"], [["Left words"], ["Right words"]])]), \
        two_read
    yield "and so is a Comparison slide, a heading and its text in each column, in reading order", \
        compared_read == [("Compared", [("Div", ["columns"], [["Before", "Old way"],
                                                              ["After", "New way"]])])], \
        compared_read
    yield "but not where its reading order goes back to the left column after the right, " \
        "nor where a shape stands across the middle: those are read in order", \
        two_read[1] == ("Back Again", [("Para", [], "First right"), ("Para", [], "Then left")]) \
        and two_read[2] == ("Across", [("Para", [], "Left words"),
                                       ("Para", [], "Across the slide"),
                                       ("Para", [], "Right words")]), two_read
    yield "nor on another layout, two text boxes side by side on Title and Content", \
        plain_read == [("Side by Side", [("Para", [], "Left words"), ("Para", [], "Right words")])], \
        plain_read
    yield "and the slides in columns are counted", two_record.counts["columns"] == 1, \
        two_record.counts


def case_reader(work):
    """A PowerPoint deck read into the intermediate a deck written in
    Markdown has, as pptxsource.read() reads it, its equations through
    Pandoc's Word reader."""
    if not pandoc_ok():
        return
    import pptxsource
    folder = os.path.join(work, "decks")
    os.makedirs(folder)
    path = reader_deck(os.path.join(folder, "Reader.pptx"))
    blue = reader_sidecars(folder, path)
    doc, record = pptxsource.read(
        path, folder, work, rem.alt_rows(os.path.join(folder, "image-alt.csv")),
        rem.header_rows(os.path.join(folder, "table-headers.csv")),
        rem.title_rows(os.path.join(folder, "slide-titles.csv")),
        rem.order_rows(os.path.join(folder, "reading-order.csv")),
        api_version=pptxsource.api_version())
    meta, blocks = doc["meta"], doc["blocks"]
    headings = [(b["c"][0], inline_text(b["c"][2]), b["c"][1][0]) for b in blocks
                if b["t"] == "Header"]
    losses = {}
    for kind, where in record.losses:
        losses.setdefault(kind, []).append(where)
    yield "the title slide is the deck's title and subtitle, its paragraphs as lines", \
        inline_text(meta["title"]["c"]) == "A Course of Talks" \
        and meta["subtitle"]["c"] == [S("Week"), SP, S("one"), {"t": "LineBreak"}, S("Second"),
                                      SP, S("line")], meta.get("subtitle")
    yield "its notes come first, before any heading, where Pandoc's writer gives them the title " \
        "slide", blocks[0]["t"] == "Div" and blocks[0]["c"][0][1] == ["notes"] \
        and inline_text(blocks[0]["c"][1][0]["c"]) == "Welcome everyone.", blocks[0]
    yield "and the rest of the title slide, its picture, is left out and said to be", \
        losses.get("title-slide") == ["Reader.pptx slide 1: a picture"], losses
    yield "sections are headings at level 1 and slides at 2, with the ids Pandoc's reader gives", \
        headings == [(1, "Part One", "part-one"), (2, "Formatting", "formatting"),
                     (2, "Lists", "lists"), (2, "Links", "links"), (1, "Part Two", "part-two"),
                     (2, "A Table", "a-table"), (2, "Pictures", "pictures"),
                     (2, "Equations", "equations"), (2, "Objects", "objects"),
                     (2, "A Heading", "a-heading"), (2, "Order", "order")], headings
    yield "the slide level is recorded, 2, and the deck's language", \
        meta.get("deck-slide-level") == {"t": "MetaString", "c": "2"} \
        and meta.get("lang") == {"t": "MetaString", "c": "en-US"} and "slide-level" not in meta, \
        sorted(meta)
    formatting = slide_blocks(doc, "Formatting") + [{"t": None, "c": [None]}] * 5
    first = formatting[0]["c"]
    expected = [S("Plain"), SP, {"t": "Strong", "c": [S("bold")]}, SP, S("and"), SP,
                {"t": "Emph", "c": [S("italic")]}, SP, S("and"), SP,
                {"t": "Underline", "c": [S("under")]}, SP, S("and"), SP,
                {"t": "Strikeout", "c": [S("struck")]}, SP, S("and"), SP,
                {"t": "SmallCaps", "c": [S("caps")]}, SP, S("H"),
                {"t": "Subscript", "c": [S("2")]}, S("O,"), SP, S("x"),
                {"t": "Superscript", "c": [S("2")]}, S(".")]
    yield "a run's own bold, italic, underline, strikethrough, small capitals, and scripts", \
        first == expected, first
    yield "runs that share a format are one element of it, an italic H and its italic subscript", \
        formatting[1]["c"][0] == {"t": "Emph", "c": [S("H"), {"t": "Subscript", "c": [S("0")]}]}, \
        formatting[1]["c"]
    yield "a line break, the space before it gone", \
        formatting[2]["c"] == [S("First"), SP, S("line"), {"t": "LineBreak"}, S("second"), SP,
                               S("line")], formatting[2]["c"]
    yield "runs of the same formatting joined, a word split between them one word", \
        formatting[3]["c"] == [{"t": "Strong", "c": [S("Bold"), SP, S("still"), SP, S("bold")]}], \
        formatting[3]["c"]
    notes = next((b for b in formatting if b["t"] == "Div"), {"t": None, "c": [[None, []], []]})
    yield "a slide's notes are a notes div after its content, read as its text is", \
        notes["t"] == "Div" and notes["c"][0][1] == ["notes"] \
        and notes["c"][1][0]["c"] == [S("Ask"), SP, {"t": "Strong", "c": [S("who")]}, SP,
                                      S("paid.")] \
        and [b["t"] for b in notes["c"][1]] == ["Para", "BulletList"], notes
    lists = slide_blocks(doc, "Lists")
    bullets, then, numbered = (lists + [{"t": None, "c": [None, None]}] * 3)[:3]
    yield "bullets the master gives the body inherited, nested by level", \
        bullets == {"t": "BulletList", "c": [
            [{"t": "Plain", "c": [S("Apples")]}],
            [{"t": "Plain", "c": [S("Pears")]}, {"t": "BulletList", "c": [
                [{"t": "Plain", "c": [S("Green")]}], [{"t": "Plain", "c": [S("Red")]}]]}],
            [{"t": "Plain", "c": [S("Plums")]}]]}, bullets
    yield "a paragraph whose own pPr says no bullet ends the list", \
        then == {"t": "Para", "c": [S("Then:")]}, then
    yield "numbering from its scheme and start, and a paragraph with no number under an item " \
        "a paragraph of the item, the list loose", \
        numbered["t"] == "OrderedList" and numbered["c"][0] == [
            3, {"t": "LowerAlpha"}, {"t": "OneParen"}] \
        and numbered["c"][1] == [[{"t": "Para", "c": [S("Third")]}],
                                 [{"t": "Para", "c": [S("Fourth")]},
                                  {"t": "Para", "c": [S("More"), SP, S("about"), SP, S("the"), SP,
                                                      S("fourth.")]}]], numbered
    links = slide_blocks(doc, "Links")
    found = [(inline_text(l["c"][1]), l["c"][2]) for l in of_kind(links, "Link")]
    yield "a link to an address, its ScreenTip its title; to a slide, its heading's id; a jump " \
        "to the next slide shown, that slide's; and a picture that is a link", \
        found == [("the source", [FIELD, "Where the data are"]), ("formatting", ["#formatting", ""]),
                  ("Next", ["#a-table", ""]), ("A chart", [FIELD, ""])], found
    yield "a link that runs a macro is its words, and said to be", \
        "a macro" in inline_text(links[2]["c"]) and not of_kind(links[2], "Link") \
        and any("runs macro" in w for w in losses.get("link", [])), losses.get("link")
    yield "and one to a hidden slide, which isn't shown, where it is", \
        inline_text(links[4]["c"]) == "See the hidden one." and not of_kind(links[4], "Link") \
        and "Reader.pptx slide 4: a link to a slide with no title, or to none shown" \
        in losses.get("link", []), (links[4:5], losses.get("link"))
    tables = slide_blocks(doc, "A Table")
    head, body = tables[0]["c"][3], tables[0]["c"][4][0]
    yield "a table's header row and column as the deck flags them", \
        len(head[1]) == 1 and body[1] == 1, (len(head[1]), body[1])
    spanned = body[3][0][1][1]
    yield "a merged cell spans its columns, and the cell it covers isn't a cell", \
        spanned[3] == 2 and len(body[3][0][1]) == 2, body[3][0]
    two = body[3][1][1][2][4]
    yield "a cell of two paragraphs is two paragraphs, a cell of one plain", \
        [b["t"] for b in two] == ["Para", "Para"] and body[3][1][1][0][4][0]["t"] == "Plain", two
    yield "the table-headers sidecar's header row for the table that has none", \
        len(tables[1]["c"][3][1]) == 1 and tables[1]["c"][4][0][1] == 0, tables[1]["c"][3]
    pictures = [i["c"] for i in of_kind(slide_blocks(doc, "Pictures"), "Image")]
    alts = [("decorative" if "decorative" in a[0][1] else inline_text(a[1])) for a in pictures]
    yield "pictures with their alt text, the decorative mark as a class, and the sidecar's " \
        "decisions by image and by shape", \
        alts == ["A red square", "decorative", "New words", "Shape words", "..."], alts
    srcs = [a[2][0] for a in pictures]
    yield "each image written once to media/ under its key, the report's path for it", \
        srcs[2] == rem.image_key(blue) + ".png" \
        and all(os.path.isfile(os.path.join(folder, s)) for s in srcs) \
        and len(os.listdir(os.path.join(folder, "media"))) == 5, srcs
    yield "a picture shown cropped is shown whole, and said to be", \
        losses.get("crop") == ["Reader.pptx slide 6: a picture shown whole, which the slide "
                               "shows cropped"], losses.get("crop")
    equations = slide_blocks(doc, "Equations")
    maths = [(m["c"][0]["t"], m["c"][1]) for m in of_kind(equations, "Math")]
    yield "equations through Pandoc's Word reader, in their places, a display one display math", \
        len(maths) == 3 and maths[0][0] == "InlineMath" and maths[1] == ("DisplayMath", "y = 2") \
        and inline_text(equations[0]["c"]).startswith("The mean $") \
        and inline_text(equations[0]["c"]).endswith("$ is shown."), maths
    yield "a bar accent of the macron is \\bar, as a Word file's is read", \
        [m[1].replace(" ", "") for m in maths[:1]] == ["\\bar{x}=1"], maths[:1]
    yield "an equation in a table's cell, the table read from mc:AlternateContent's Choice", \
        maths[2:] == [("InlineMath", "z = 3")] and equations[-1]["t"] == "Table", maths[2:]
    rules = [i for i, b in enumerate(blocks) if b["t"] == "HorizontalRule"]
    yield "a slide with no title begins with a horizontal rule, as Pandoc begins one", \
        len(rules) == 1 and inline_text(blocks[rules[0] + 1]["c"]) == "No title here.", rules
    yield "a hidden slide is left out, and said to be", \
        "Hidden" not in [h[1] for h in headings] and losses.get("hidden") == [
            "Reader.pptx slide 9"], losses.get("hidden")
    objects = slide_blocks(doc, "Objects")
    yield "a group's pieces are read in turn, and its alt text said to be left out", \
        [inline_text(b["c"]) for b in objects][:2] == ["Left box", "Right box"] \
        and losses.get("group") == ["Reader.pptx slide 10: a group described as 'Two boxes'"], \
        objects
    yield "a chart is left out, and said to be, and a video on a website is a link, said too", \
        losses.get("chart") == ["Reader.pptx slide 10: a chart"] \
        and losses.get("media-link") == ["Reader.pptx slide 10: example.org"] \
        and inline_text(objects[-1]["c"][0]["c"][1]) == "A talk", (losses, objects)
    yield "the slide-titles sidecar's title for a slide whose heading is a text box, the text " \
        "box its heading and not its text", \
        [inline_text(b["c"]) for b in slide_blocks(doc, "A Heading")] == ["Body text."], \
        slide_blocks(doc, "A Heading")
    yield "the reading-order sidecar's order", \
        [inline_text(b["c"]) for b in slide_blocks(doc, "Order")] == ["First words",
                                                                     "Second words"], \
        slide_blocks(doc, "Order")
    counts = record.counts
    yield "what it read, counted", \
        (counts["slides"], counts["pictures"], counts["decorative"], counts["tables"],
         counts["equations"], counts["notes"]) == (11, 5, 1, 3, 3, 2), dict(counts)
    unread, unread_record = pptxsource.read(path, os.path.join(work, "again"), work,
                                            pandoc=os.path.join(work, "no-pandoc"))
    yield "without Pandoc, an equation is its characters, as PowerPoint's linear format writes " \
        "it, and said to be", \
        not of_kind(unread, "Math") and "y=2" in inline_text(slide_blocks(unread, "Equations")[1][
            "c"]) and len([k for k, _ in unread_record.losses if k == "equation"]) == 3, \
        unread_record.losses
    ids = [pptxsource.identifier(t, {"a-table"}) for t in (
        "A Table", "1. Intro: the Basics", "", "Café au lait", "x.y_z-w")]
    yield "a heading's id is Pandoc's: lowercased, its punctuation and what's before its first " \
        "letter dropped, numbered after one used, \"section\" for none", \
        ids == ["a-table-1", "intro-the-basics", "section", "café-au-lait", "x.y_z-w"], ids
    small = deck(os.path.join(work, "Small.pptx"), [
        # 1, its title not a title slide's
        {"shapes": [title(2, "Notes"), content(3, ["Shown."]),
                    shape(4, "Footer 3", [p(r("A footer"))],
                          ph='<p:ph type="ftr" sz="quarter" idx="11"/>'),
                    shape(5, "Slide Number 4", [p(r("1"))],
                          ph='<p:ph type="sldNum" sz="quarter" idx="12"/>'),
                    textbox(6, "Hidden 5", ["Not shown."], LOW).replace(
                        'name="Hidden 5"', 'name="Hidden 5" hidden="1"')],
         "notes": notes_of([p(r("Said."), ppr="<a:pPr><a:buNone/></a:pPr>"), p(r("A point")),
                            p(r("Under it"), ppr=lvl(1)), p(r("Next point"))])},
        # 2 and 3, a title they share; 4, its own
        {"shapes": [title(2, "Same"), content(3, ["One."])]},
        {"shapes": [title(2, "Same"), content(3, ["Two."])]},
        {"shapes": [title(2, "Other"), content(3, ["Three."])]},
        # 5, two pictures with one id
        {"shapes": [title(2, "Twins"), pic(3, "rId2", SPOT, "Its own"),
                    pic(3, "rId3", SPOT2, "Its twin's")],
         "images": {"rId2": RED, "rId3": GREEN}},
        # 6, a shared title whose shape's id the slide repeats; 7, a heading so
        {"shapes": [title(2, "Same"), content(2, ["Three."])]},
        {"shapes": [textbox(3, "TextBox 2", ["A heading"], TITLE_BOX),
                    textbox(3, "TextBox 3", ["Body."], WIDE)]}],
        notes_master=bulleted_notes_master())
    small_doc, _ = pptxsource.read(
        small, folder, work,
        {"Small/slide-%d/shape-3" % (SLIDE_ID + 5): "Decided"},
        titles={"Small/slide-%d" % (SLIDE_ID + 3): "Same, again",
                "Small/slide-%d" % (SLIDE_ID + 4): "Changed",
                "Small/slide-%d" % (SLIDE_ID + 6): "Same, a third time",
                "Small/slide-%d" % (SLIDE_ID + 7): "A heading"})
    small_notes = of_kind(small_doc["blocks"], "Div")
    yield "notes take the bullets their notes master gives, its body placeholder's over its " \
        "notes style", \
        small_notes and small_notes[0]["c"][1] == [
            {"t": "Para", "c": [S("Said.")]},
            {"t": "BulletList", "c": [[{"t": "Para", "c": [S("A"), SP, S("point")]},
                                       {"t": "Para", "c": [S("Under"), SP, S("it")]}],
                                      [{"t": "Para", "c": [S("Next"), SP, S("point")]}]]}], \
        small_notes
    shown = slide_blocks(small_doc, "Notes")
    yield "a slide's footer and number, and a shape hidden on it, are left out", \
        [b["t"] for b in shown] == ["Para", "Div"] and inline_text(shown[0]["c"]) == "Shown.", \
        shown
    yield "a deck whose first slide isn't a title slide has no title but its file's, which is " \
        "its title-meta, and that slide is its first", \
        "title" not in small_doc["meta"] and small_doc["meta"].get("title-meta") == {
            "t": "MetaString", "c": "A Deck"} and small_doc["blocks"][0]["t"] == "Header", \
        small_doc["meta"]
    small_headings = [inline_text(b["c"][2]) for b in small_doc["blocks"] if b["t"] == "Header"]
    yield "the slide-titles sidecar's title replaces one another slide has too, but not one " \
        "the slide has alone, as the copy's does", \
        small_headings[:5] == ["Notes", "Same", "Same, again", "Other", "Twins"], small_headings
    twins = [inline_text(i["c"][1]) for i in of_kind(slide_blocks(small_doc, "Twins"), "Image")]
    headed = [inline_text(b["c"]) for b in slide_blocks(small_doc, "A heading")]
    yield "and a decision for a shape whose id its slide repeats is skipped, as the copy skips " \
        "it: a picture's alt text, a title in place of a shared one, and a heading made the " \
        "title, which is the title above the slide instead, the heading kept", \
        twins == ["Its own", "Its twin's"] and small_headings[5:] == ["Same", "A heading"] \
        and headed == ["A heading", "Body."], (twins, small_headings, headed)
    linked = deck(os.path.join(work, "Linked.pptx"), [
        {"shapes": [title(2, "Linked", "ctrTitle", box=TITLE_BOX),
                    shape(3, "Subtitle 2", [p(r("See "), r("the second", click='<a:hlinkClick '
                                                'r:id="rId2" action="ppaction://hlinksldjump"/>'),
                                              r(" and "), r("the hidden", click='<a:hlinkClick '
                                                'r:id="rId3" action="ppaction://hlinksldjump"/>'))],
                          ph='<p:ph type="subTitle" idx="1"/>')],
         "slide_links": {"rId2": 2, "rId3": 3}},
        {"shapes": [title(2, "Second"), content(3, ["Shown."])]},
        {"shapes": [title(2, "Third"), content(3, ["Not shown."])], "hidden": True}])
    linked_doc, linked_record = pptxsource.read(linked, folder, work)
    subtitle = linked_doc["meta"].get("subtitle", {}).get("c", [])
    yield "a link in the title slide's subtitle goes to its slide, and one to a hidden slide is " \
        "its words", \
        [(inline_text(l["c"][1]), l["c"][2][0]) for l in of_kind(subtitle, "Link")] == [
            ("the second", "#second")] and inline_text(subtitle) == "See the second and the hidden" \
        and ("link", "Linked.pptx slide 1: a link to a slide with no title, or to none shown") \
        in linked_record.losses, (subtitle, linked_record.losses)
    lines = deck(os.path.join(work, "Lines.pptx"), [
        {"shapes": [title(2, "Lines"), shape(3, "TextBox 2", [
            p(r("First", b="1"), r(" "), BREAK, r("   "), r("second", b="1"), ppr=PLAIN)],
            box=WIDE)]}])
    lined = [b["c"] for b in slide_blocks(pptxsource.read(lines, folder, work)[0], "Lines")]
    yield "two bold lines are one bold holding their line break: the plain white space beside " \
        "the break, which goes, doesn't part them", \
        lined == [[{"t": "Strong", "c": [S("First"), {"t": "LineBreak"}, S("second")]}]], lined


CONVERTING = """\
targets:
  pages:
    format: html
  md:
    format: markdown
  copy:
    format: source
  again:
    format: pptx
"""


def converted_folder(work, config=CONVERTING):
    """A folder holding reader_deck, its sidecars, and a configuration."""
    folder = place(work, "decks")
    project(folder)
    reader_deck(place(folder, "Reader.pptx"))
    reader_sidecars(folder, place(folder, "Reader.pptx"))
    with open(place(folder, "conversion.yaml"), "w") as fh:
        fh.write(config)
    return folder


def page_headings(page):
    return [(int(level), " ".join(re.sub(r"<[^>]+>", "", text).split()))
            for level, text in re.findall(r"<h([1-6])[^>]*>(.*?)</h\1>", page, re.S)]


def with_custom(path, properties):
    """The deck at path with custom properties, as a producer's own tools
    write them: OpenStax's, its company and its language."""
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://'
           'schemas.openxmlformats.org/officeDocument/2006/custom-properties" xmlns:vt="http://'
           'schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">' + "".join(
               '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="%d" name="%s">'
               "<vt:lpwstr>%s</vt:lpwstr></property>" % (n, k, v)
               for n, (k, v) in enumerate(properties.items(), 2)) + "</Properties>")
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("docProps/custom.xml", xml)
    return path


def case_deck_languages(work):
    """Each deck's language, decided as a book's pages' are: its row in
    languages.csv, else its own (the language most of its runs say, or
    OpenStax's language property), else the project's; its copy given a
    row's or the property's in place of its own runs' and default's, and
    its own where it declares no default; its page in it."""
    if not pandoc_ok():
        return
    folder = place(work, "decks")
    project(folder)

    def one(name, words, lang, default):
        return deck(place(folder, name + ".pptx"), [
            {"shapes": [title(2, words[0], lang=lang), content(3, [words[1]], lang=lang)]}],
            default_lang=default, core_title=words[0])
    with_custom(one("openstax-es", ("Funciones", "Una función"), "en-US", "en-US"),
                {"company": "OpenStax", "language": "es"})
    one("francais", ("Bonjour", "Une phrase"), "fr-FR", None)
    one("row", ("Zeile", "Ein Satz"), "en-US", "en-US")
    one("english", ("English", "A sentence"), "en-US", "en-US")
    with open(place(folder, "languages.csv"), "w", encoding="utf-8") as fh:
        fh.write("source,language\nrow,de\n")
    with open(place(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  copy:\n    format: source\n  pages:\n    format: html\n")
    checked = convert(folder, "--check-only")
    first_drafted = rows_of(place(folder, "languages-new.csv"))
    result = convert(folder, "--quick")
    said = result.stderr

    def part(name, inner):
        path = place(folder, "copy", name + ".pptx")
        return read_part(path, inner) if os.path.isfile(path) else ""

    def page(name):
        path = place(folder, "pages", name + ".html")
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as fh:
            found = re.search(r'<html\b[^>]*\slang="([^"]*)"', fh.read())
        return found.group(1) if found else None
    drafted = rows_of(place(folder, "languages-new.csv"))
    yield "checked only, the decks' languages are reported, as a slides run writes its " \
        "reports before it converts", \
        checked.returncode == 0 and "3 pages are in a different language than the book" \
        in checked.stderr and len(first_drafted) == 2, checked.stderr[-800:]
    yield "the decks are copied and converted", result.returncode == 0, said[-600:]
    yield "a copy is given OpenStax's language in place of the US English its runs, its " \
        "default, and its masters say", \
        'lang="en-US"' not in part("openstax-es", "ppt/slides/slide1.xml") \
        and part("openstax-es", "ppt/slides/slide1.xml").count('lang="es"') >= 2 \
        and '<a:defRPr lang="es"/>' in part("openstax-es", "ppt/presentation.xml") \
        and 'lang="en-US"' not in part("openstax-es", "ppt/presentation.xml") \
        and 'lang="es"' in part("openstax-es", "ppt/slideMasters/slideMaster1.xml"), \
        (part("openstax-es", "ppt/presentation.xml")[-400:], said[-400:])
    yield "and a row's in place of its own", \
        'lang="en-US"' not in part("row", "ppt/slides/slide1.xml") \
        and '<a:defRPr lang="de"/>' in part("row", "ppt/presentation.xml"), \
        part("row", "ppt/presentation.xml")[-300:]
    yield "a deck with no default is given its runs' language, though the project declares " \
        "none, and its runs keep theirs; one in the book's language keeps its own", \
        '<a:defRPr lang="fr-FR"/>' in part("francais", "ppt/presentation.xml") \
        and part("francais", "ppt/slides/slide1.xml").count('lang="fr-FR"') >= 2 \
        and '<a:defRPr lang="en-US"/>' in part("english", "ppt/presentation.xml"), \
        part("francais", "ppt/presentation.xml")[-300:]
    yield "the run counts the decks given their language as their default, and those given " \
        "another in place of their own", \
        "1 deck(s) given their language as their default and 2 another in place of their " \
        "own, and" in said, said[-1200:]
    yield "each deck's page is in its language, one in the book's in the book's", \
        [page(n) for n in ("openstax-es", "row", "francais", "english")] \
        == ["es", "de", "fr-FR", "en"], [page(n) for n in ("openstax-es", "row", "francais",
                                                         "english")]
    yield "the run names the decks in another language than the book's, and drafts a row for " \
        "each its own file put there", \
        "3 pages are in a different language than the book (en, the default" in said \
        and "row in de (languages.csv)" in said \
        and re.search(r"Every output marks each in its own language\.$", said, re.M) \
        and sorted(r[:2] for r in drafted) == [["francais", "fr-FR"], ["openstax-es", "es"]], \
        (drafted, said[-1200:])


def mp4(seconds, filler=b"\0" * 64, brand=b"mp42"):
    """An MP4 of no pictures, whose movie header says how long it is."""
    header = b"\0" * 12 + struct.pack(">II", 1000, int(seconds * 1000)) + b"\0" * 80
    moov = struct.pack(">I", len(header) + 8) + b"mvhd" + header
    return b"\0\0\0\x18ftyp" + brand + b"\0\0\0\0mp42isom" \
        + struct.pack(">I", len(moov) + 8) + b"moov" + moov \
        + struct.pack(">I", len(filler) + 8) + b"mdat" + filler


MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00\xff\xfb\x90\x00" + b"\0" * 64
MEDIA_REL = "http://schemas.microsoft.com/office/2007/relationships/media"


def medium(shape_id, link, embed=None, poster="rId2", tag="videoFile", name=None, descr=None,
           decorative=False, trim="", tracks="", box=(457200, 1600200, 3000000, 1500000)):
    """A video or a sound as PowerPoint 2010 and later write one: named by
    link for older versions, and by embed in the media extension."""
    ext = ('<p:extLst><p:ext uri="{DAA4B4D4-6D71-4841-9C94-3DE7FCFB9230}"><p14:media xmlns:p14='
           '"http://schemas.microsoft.com/office/powerpoint/2010/main" r:embed="%s">%s%s'
           '</p14:media></p:ext></p:extLst>' % (embed, trim, (
               '<p14:extLst><p:ext uri="{3AFAAA56-56D3-431D-BCD4-E75A35582382}"><p173:tracksInfo '
               'xmlns:p173="http://schemas.microsoft.com/office/powerpoint/2017/3/main" '
               'displayLoc="media"><p173:trackLst>%s</p173:trackLst></p173:tracksInfo></p:ext>'
               '</p14:extLst>' % tracks) if tracks else "")) if embed else ""
    attribute = "embed" if tag == "wavAudioFile" else "link"
    media = '<a:%s r:%s="%s"/>' % (tag, attribute, link) if link else ""
    return ("<p:pic>%s<p:blipFill><a:blip r:embed=\"%s\"/><a:stretch><a:fillRect/></a:stretch>"
            "</p:blipFill><p:spPr>%s</p:spPr></p:pic>" % (
                nv("pic", shape_id, name or "Media %s" % shape_id, descr, decorative,
                   extra=media + ext), poster, xfrm(*box)))


def track(rid, label="English", lang="en"):
    return ('<p173:track id="{00000001-6AC2-3BD8-4686-DAC71591EB65}" label="%s" lang="%s" '
            'r:embed="%s"/>' % (esc(label), esc(lang), rid))


def add_media(path, slides, parts, timing=None):
    """The deck at path with relationships added to its slides, {slide
    number: [(id, type, target)]}, a target with a scheme outside the file
    and any other in ppt/media/; the parts, {name: bytes}, in ppt/media/;
    and a slide's timing, {slide number: XML}."""
    with zipfile.ZipFile(path) as z:
        members = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members:
            found = re.match(r"ppt/slides/(_rels/)?slide(\d+)\.xml(?:\.rels)?$", name)
            number = int(found.group(2)) if found else None
            if found and found.group(1) and number in slides:
                added = "".join('<Relationship Id="%s" Type="%s" Target="%s"%s/>' % (
                    rid, kind if "://" in kind else REL + kind,
                    esc(target) if ":" in target else "../media/" + target,
                    ' TargetMode="External"' if ":" in target else "")
                    for rid, kind, target in slides[number])
                data = data.replace(b"</Relationships>",
                                    added.encode("utf-8") + b"</Relationships>")
            elif found and number in (timing or {}):
                data = data.replace(b"</p:sld>", timing[number].encode("utf-8") + b"</p:sld>")
            z.writestr(name, data)
        for name, data in parts.items():
            z.writestr("ppt/media/" + name, data)
    return path


def plays(shape_id, kind="video", attrs="", times=""):
    """A slide's timing with a video's or a sound's node in it."""
    return ('<p:timing><p:tnLst><p:par><p:cTn id="1" dur="indefinite" nodeType="tmRoot">'
            '<p:childTnLst><p:%s><p:cMediaNode vol="80000"%s><p:cTn id="2"%s fill="hold"/>'
            '<p:tgtEl><p:spTgt spid="%s"/></p:tgtEl></p:cMediaNode></p:%s></p:childTnLst>'
            '</p:cTn></p:par></p:tnLst></p:timing>' % (kind, attrs, times, shape_id, kind))


CLIP = mp4(6)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def media_deck(path):
    """A deck of videos and sounds, one or more a slide."""
    images = {"rId2": BLUE}
    second = (4000000, 1600200, 3000000, 2000000)
    slides = [
        {"shapes": [title(2, "A Course", "ctrTitle"), medium(4, "rId5", "rId6")],
         "images": images},
        {"shapes": [title(2, "A clip"), medium(
            4, "rId5", "rId6", descr="A dot crosses.", trim='<p14:trim st="1500" end="2250"/>',
            tracks=track("rId7", "English (US)", "en-US") + track("rId8", "Bad", 'x"y')
            + track("rId9", "Gone"))], "images": images},
        {"shapes": [title(2, "Sounds"), medium(4, "rId5", "rId6", tag="audioFile", name="Bell",
                                                decorative=True),
                    medium(5, "rId7", tag="wavAudioFile", descr="A buzz.", box=second)],
         "images": images},
        {"shapes": [title(2, "The clip again"), medium(4, "rId5", "rId6", descr="As before.")],
         "images": images},
        {"shapes": [title(2, "Not what they say"), medium(4, "rId5", "rId6"),
                    medium(5, "rId7", "rId8", box=second)], "images": images},
        {"shapes": [title(2, "Online"),
                    medium(4, "rId5", name="Online Media 3", descr="How prices form"),
                    medium(5, "rId6", name="An unlisted one", box=second)], "images": images},
        {"shapes": [title(2, "Elsewhere"), medium(4, "rId5", descr="A talk"),
                    medium(5, "rId6", box=second), medium(6, "rId7"), medium(7, "rId8")],
         "images": images},
        {"shapes": [title(2, "Hard ones"), medium(4, "rId5", "rId6"),
                    medium(5, "rId7", "rId8", tag="audioFile", trim='<p14:trim end="10"/>',
                           descr="A chime.", box=second),
                    medium(6, None, "rId9", descr="Old and new")], "images": images},
        {"shapes": [title(2, "Decided"), medium(4, "rId5", "rId6", descr="clip.mp4")],
         "images": images}]
    deck(path, slides)
    two = [("rId5", "video", "media1.mp4"), ("rId6", MEDIA_REL, "media1.mp4")]
    return add_media(path, {
        1: two,
        2: two + [("rId7", TRACK_REL, "t1.vtt"), ("rId8", TRACK_REL, "t2.vtt"),
                  ("rId9", TRACK_REL, "t3.vtt")],
        3: [("rId5", "audio", "media2.bin"), ("rId6", MEDIA_REL, "media2.bin"),
            ("rId7", "audio", "media3.wav")],
        4: two,
        5: [("rId5", "video", "media4.mp4"), ("rId6", MEDIA_REL, "media4.mp4"),
            ("rId7", "video", "media5.wmv"), ("rId8", MEDIA_REL, "media5.wmv")],
        6: [("rId5", "video", "https://www.youtube.com/embed/abcDEF_-123?feature=oembed&autoplay=1"
                              "&start=30\"onload=x"),
            ("rId6", "video", "http://player.vimeo.com/video/123456?h=0a1b2c3d&app_id=1")],
        7: [("rId5", "video", "https://user:word@example.org/talk.mp4"),
            ("rId6", "video", "file:///C:\\Users\\Someone\\My%20talk.mp4"),
            ("rId7", "video", "javascript:alert(1)//www.youtube.com/embed/abcDEF_-123"),
            ("rId8", "video", "https://example.net/www.youtube.com/embed/abcDEF_-123")],
        8: [("rId5", "video", "gone.mp4"), ("rId6", MEDIA_REL, "gone.mp4"),
            ("rId7", "audio", "media2.bin"), ("rId8", MEDIA_REL, "media2.bin"),
            ("rId9", MEDIA_REL, "media6.mp4")],
        9: two},
        {"media1.mp4": CLIP, "media2.bin": MP3,
         "media3.wav": b"RIFF\x24\0\0\0WAVEfmt " + b"\0" * 28,
         "media4.mp4": b"<!DOCTYPE html><script>alert(1)</script>",
         "media5.wmv": b"\x30\x26\xb2\x75\x8e\x66\xcf\x11" + b"\0" * 40,
         "media6.mp4": mp4(2, random.Random(1).randbytes(200000), b"qt  "),
         "t1.vtt": VTT.encode(), "t2.vtt": VTT.replace("talk", "show").encode()},
        {2: plays(4, attrs=' mute="1"', times=' repeatCount="indefinite"'),
         3: plays(4, "audio", attrs=' mute="1"', times=' repeatCount="2000"')})


def case_reader_media(work):
    """A PowerPoint deck's videos and sounds read as a deck written in
    Markdown has them: its files, by what they are and not what they're
    called, with their captions, and what isn't in the file or can't be
    played on a page."""
    if not pandoc_ok():
        return
    import pptxsource
    folder = os.path.join(work, "decks")
    os.makedirs(folder)
    path = media_deck(os.path.join(folder, "Media.pptx"))
    doc, record = pptxsource.read(path, folder, work, {
        "Media/slide-264/shape-4": "A decided dot.", rem.image_key(sha(BLUE)): "Blue"})
    losses = {}
    for kind, where in record.losses:
        losses.setdefault(kind, []).append(where)
    held = laidout.projectpaths.of(folder).media("media")
    files = {name: open(os.path.join(held, name), "rb").read() for name in os.listdir(held)}

    def named(data, ext):
        return "media/%s%s" % (sha(data)[:16], ext)
    poster = ["poster", named(BLUE, ".png")]
    clip = slide_blocks(doc, "A clip")
    yield "a video is a player: its file, its description, what shows before it plays, the part " \
        "of it the slide plays, and whether it repeats and is muted", \
        len(clip) == 1 and clip[0]["c"][0]["c"][1][0] == {"t": "Image", "c": [
            ["", [], [poster, ["time", "1.5,3.75"], ["loop", "loop"], ["muted", "muted"]]],
            [S("A"), SP, S("dot"), SP, S("crosses.")], [named(CLIP, ".mp4"), ""]]}, clip
    links = clip[0]["c"][0]["c"][1][1:] if clip and clip[0]["c"][0]["t"] == "Span" else []
    yield "with its captions, by the name and in the language the deck gives them, a language " \
        "that isn't one left out, and a file that isn't there said", \
        clip[0]["c"][0]["c"][0][1] == ["player"] and [
            (link["c"][0][1:], inline_text(link["c"][1]), link["c"][2][0]) for link in links] == [
            ([["track"], [["kind", "captions"], ["srclang", "en-US"]]], "English (US)",
             named(VTT.encode(), ".vtt")),
            ([["track"], [["kind", "captions"]]], "Bad",
             named(VTT.replace("talk", "show").encode(), ".vtt"))] \
        and losses.get("media-captions") == ["Media.pptx slide 2: a video, Gone"], (links, losses)
    sounds = slide_blocks(doc, "Sounds")
    yield "a sound is one, by its file's first bytes where its name says something else, " \
        "without the loudspeaker shown for it, whose row in the sidecar describes one with no " \
        "alt text and no other", \
        [block["c"][0]["c"] for block in sounds] == [
            [["", [], []], [S("Blue")], [named(MP3, ".mp3"), ""]],
            [["", [], []], [S("A"), SP, S("buzz.")],
             [named(b"RIFF\x24\0\0\0WAVEfmt " + b"\0" * 28, ".wav"), ""]]], sounds
    yield "a file used on three slides is written once, whole, and no other than those played", \
        files.get(os.path.basename(named(CLIP, ".mp4"))) == CLIP \
        and sorted(os.path.splitext(name)[1] for name in files) == [
            ".mov", ".mp3", ".mp4", ".png", ".vtt", ".vtt", ".wav"], sorted(files)
    yield "a web page and a Windows Media file under a video's name are left out, each said for " \
        "what it is", \
        slide_blocks(doc, "Not what they say") == [] and losses.get("media") == [
            "Media.pptx slide 5: a video, media4.mp4, a web page (HTML)",
            "Media.pptx slide 5: a video, media5.wmv, a Windows Media file"], losses
    online = slide_blocks(doc, "Online")
    yield "a YouTube or a Vimeo video is its player's frame, of the address the site's id for it " \
        "gives and nothing else the deck's has, with a link to its own page", \
        [block["c"][0][1:] for block in online] == [
            [["embed"], [["width", "560"], ["height", "280"],
                         ["src", "https://www.youtube.com/embed/abcDEF_-123?start=30"],
                         ["title", "How prices form"], ["allowfullscreen", "allowfullscreen"]]],
            [["embed"], [["width", "560"], ["height", "373"],
                         ["src", "https://player.vimeo.com/video/123456?h=0a1b2c3d"],
                         ["title", "Blue"],
                         ["allowfullscreen", "allowfullscreen"]]]] \
        and [block["c"][1][0]["c"][0]["c"][2][0] for block in online] == [
            "https://www.youtube.com/watch?v=abcDEF_-123&t=30s",
            "https://vimeo.com/123456/0a1b2c3d"], online
    elsewhere = slide_blocks(doc, "Elsewhere")
    yield "one on another website is a link, one on its author's computer or at an address that " \
        "isn't the web's is left out, and an address holding YouTube's isn't YouTube's", \
        [(inline_text(b["c"][0]["c"][1]), b["c"][0]["c"][2][0]) for b in elsewhere] == [
            ("A talk", "https://user:word@example.org/talk.mp4"),
            ("Blue", "https://example.net/www.youtube.com/embed/abcDEF_-123")] \
        and losses.get("media-link") == ["Media.pptx slide 7: example.org",
                                         "Media.pptx slide 7: example.net"] \
        and losses.get("media-outside", [""])[0] == "Media.pptx slide 7: My talk.mp4" \
        and len(losses["media-outside"]) == 3, (elsewhere, losses)
    hard = slide_blocks(doc, "Hard ones")
    yield "one whose file isn't there is left out, one whose length can't be read plays to its " \
        "end, each said, and one only PowerPoint 2010 and later know of is read", \
        losses["media-outside"][-1:] == ["Media.pptx slide 8: a video"] \
        and losses.get("media-end") == ["Media.pptx slide 8"] \
        and [inline_text(b["c"][0]["c"][1]) for b in hard] == ["A chime.", "Old and new"] \
        and hard[1]["c"][0]["c"][2][0].endswith(".mov"), (hard, losses)
    yield "the sidecar's row for the shape describes it over the deck's own and its poster's", \
        inline_text(slide_blocks(doc, "Decided")[0]["c"][0]["c"][1]) == "A decided dot.", \
        slide_blocks(doc, "Decided")
    yield "the title slide's video is left out with the rest of it, and what was read counted", \
        losses.get("title-slide") == ["Media.pptx slide 1: a video"] \
        and (record.counts["media"], record.counts["captions"], record.counts["pictures"],
             record.counts["links"]) == (9, 2, 0, 2), (losses, record.counts)
    bare = os.path.join(work, "marks")
    marks = {}
    pptxsource.read(path, bare, work, marks=marks)
    wrote = [name for _top, _folders, names in os.walk(bare) for name in names]
    yield "a deck read for its marks has its videos' descriptions marked, and none of their " \
        "files written", \
        ("picture", "ppt/slides/slide2.xml", "4") in marks.values() \
        and not any(name.endswith((".mp4", ".mp3", ".wav", ".mov", ".vtt")) for name in wrote), \
        (marks, wrote)
    data = bytearray(open(path, "rb").read())
    at = data.index(b"ppt/media/media6.mp4") + len(b"ppt/media/media6.mp4")
    data[at + 150000:at + 150040] = b"\xff" * 40
    broken = os.path.join(folder, "Broken.pptx")
    with open(broken, "wb") as fh:
        fh.write(data)
    _doc, record = pptxsource.read(broken, folder, work)
    yield "a video whose part doesn't unpack is left out and said, the deck read, and nothing " \
        "left half written", \
        ("media", "Broken.pptx slide 8: a video or a sound, media6.mp4, a part that can't be "
         "unpacked") in record.losses \
        and not any(name.startswith(".medium-") for name in os.listdir(held)), record.losses


def case_media_timing(work):
    """What a slide's timing says of how a video plays is read of the
    shape it plays, and once however its nodes nest, which looking below
    each for a shape cost the square of (a hundred thousand took most of a
    minute). And an online video's id is of the letters a site gives one."""
    import types

    def played(inside):
        root = ET.fromstring("<p:sld %s>%s</p:sld>" % (NS, inside))
        return pptxsource.Reader.plays(types.SimpleNamespace(playing={}),
                                       types.SimpleNamespace(part="slide", root=root))
    target = '<p:tgtEl><p:spTgt spid="%s"/></p:tgtEl>'
    found = played('<p:video><p:cMediaNode mute="1"><p:cTn repeatCount="indefinite"><p:stCondLst>'
                   '<p:cond evt="onClick">' + target % 9 + '</p:cond></p:stCondLst></p:cTn>'
                   + target % 4 + '</p:cMediaNode></p:video>')
    yield "a video that starts when another shape is clicked repeats and is muted, and not that " \
        "shape", found == {"4": (True, True)}, found
    started = time.process_time()
    nested = played('<p:cMediaNode>' * 60000 + target % 4 + '</p:cMediaNode>' * 60000)
    took = time.process_time() - started
    yield "sixty thousand nodes, one in another, are read once", \
        nested == {"4": (False, False)} and took < 5, (nested, took)
    ids = [bool(players.YOUTUBE.match("https://www.youtube.com/watch?v=" + video)) for video in (
        "abcDEF_-123", "abcDEF_-12\u017f", "abcDEF_-12\u212a", "abcDEF_-1234")]
    yield "a letter that only a match in any case takes for one of an id's makes none", \
        ids == [True, False, False, False], ids


def case_converting_media(work):
    """convert.py on a PowerPoint deck of videos and sounds: a page and a
    presentation play them, its Markdown names them, a PowerPoint file on
    a template holds them, where Pandoc writes one, and the report asks for
    each one's alt text by itself."""
    if not pandoc_ok():
        return
    folder = place(work, "media")
    project(folder)
    writes_pptx = pptx_pandoc_ok()
    media_deck(place(folder, "Media.pptx"))
    reference_deck(laidout.projectpaths.of(folder).top("template.pptx"))
    with open(place(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  pages:\n    format: html\n  md:\n    format: markdown\n"
                 + ("  again:\n    format: pptx\n    slides:\n"
                    "      reference_doc: template.pptx\n" if writes_pptx else ""))
    result = convert(folder, "--quick")
    out = result.stderr
    page, md = (open(place(folder, *names), encoding="utf-8").read() if os.path.exists(
        place(folder, *names)) else "" for names in (("pages", "Media.html"), ("md", "Media.md")))
    clip = "media/%s.mp4" % sha(CLIP)[:16]
    yield "the page plays each, its captions beside it, its files copied, and nothing starts by " \
        "itself", \
        result.returncode == 0 and re.search(
            r'<video controls aria-label="A dot crosses\." poster="media/\w+\.png" loop muted '
            r'src="%s#t=1\.5,3\.75"><track kind="captions" src="media/\w+\.vtt" srclang="en-US" '
            r'label="English \(US\)">' % re.escape(clip), page) is not None \
        and page.count("<audio controls") == 3 and "autoplay" not in page \
        and open(place(folder, "pages", clip), "rb").read() == CLIP, (out[-1500:], page[-4000:])
    yield "one with no alt text is called by its name there, in its label and its link", \
        '<audio controls aria-label="Bell" title="Bell" src="media/' in page \
        and ">Bell</a></audio>" in page, page[-4000:]
    yield "a site's video in its frame, and one on another website a link", \
        '<iframe width="560" height="280" src="https://www.youtube.com/embed/abcDEF_-123?start=30" ' \
        'title="How prices form" allowfullscreen' in page \
        and '<a href="https://user:word@example.org/talk.mp4">A talk</a>' in page, page[-4000:]
    yield "its Markdown names each as a deck's page does", \
        "[![A dot crosses.](%s){" % clip in md and 'time="1.5,3.75"' in md \
        and ".track" in md and '::: {.embed width="560" height="280" src="https://www.' in md, md
    if writes_pptx:
        parts = {}
        if os.path.exists(place(folder, "again", "Media.pptx")):
            with zipfile.ZipFile(place(folder, "again", "Media.pptx")) as z:
                parts = {name: z.read(name) for name in z.namelist()}
        yield "the PowerPoint file on a template holds them again, the same files, one with no " \
            "alt text under its name", \
            CLIP in parts.values() and MP3 in parts.values() and VTT.encode() in parts.values() \
            and any(b' name="Bell"' in data for name, data in parts.items()
                    if name.startswith("ppt/slides/slide")), (sorted(parts), out[-1500:])
    yield "the run says what isn't converted, and why", \
        all(words in out for words in (
            "2 video(s) and sound(s) in a kind of file a browser doesn't play in 1 deck(s) are "
            "left out", "3 video(s) and sound(s) that aren't in the deck's file",
            "2 video(s) and sound(s) on a website, at other than a YouTube or a Vimeo video's "
            "address",
            "1 captions file(s) that are missing, empty, or not WebVTT")), out
    rows = {row[0]: row for row in rows_of(place(folder, "image-alt-missing.csv"))}
    yield "a video or a sound with no alt text has a row of its own, not its poster's", \
        "Media/slide-256/shape-4" in rows and "Media/slide-264/shape-4" in rows \
        and not any(key.startswith("media/") for key in rows), sorted(rows)


def case_active_online_video(work):
    """--active-content refuse and --active-content strip on a deck's video
    of YouTube's, which PowerPoint shows in the site's own player: neither
    stops for it, in the deck, in a source target's copy, or in a
    PowerPoint target's file, the page has its frame, the report lists it,
    and each says it's kept; and both stop for one on another website."""
    if not pandoc_ok():
        return
    site = "https://www.youtube.com/embed/abcDEF_-123?feature=oembed"

    def converted(name, address, option):
        folder = project(place(work, name))
        path = place(folder, "Online.pptx")
        deck(path, [{"shapes": [title(2, "A Course", "ctrTitle")]},
                    {"shapes": [title(2, "Online"),
                                medium(4, "rId5", name="Online Media 3", descr="How prices form")],
                     "images": {"rId2": BLUE}}])
        add_media(path, {2: [("rId5", "video", address)]}, {})
        reference_deck(laidout.projectpaths.of(folder).top("template.pptx"))
        with open(place(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n  pages:\n    format: html\n  copy:\n    format: source\n"
                     + ("  again:\n    format: pptx\n    slides:\n"
                        "      reference_doc: template.pptx\n" if pptx_pandoc_ok() else ""))
        return folder, convert(folder, "--quick", "--active-content", option)

    def names(path):
        with zipfile.ZipFile(path) as z:
            return site in "".join(z.read(name).decode("utf-8") for name in z.namelist()
                                   if name.endswith(".rels"))
    for option in ("refuse", "strip"):
        folder, result = converted(option, site, option)
        report = laidout.projectpaths.of(folder).report
        page, listed, outcome = (open(path, encoding="utf-8-sig").read() if os.path.exists(path)
                                 else "" for path in (
            place(folder, "pages", "Online.html"), report("active-content.csv"),
            report("active-content-outcome.csv")))
        yield "a deck's video of YouTube's passes --active-content %s: its frame in the page, the " \
            "copy as it was, and the report lists it" % option, \
            result.returncode == 0 and '<iframe width="560"' in page \
            and 'src="https://www.youtube.com/embed/abcDEF_-123"' in page \
            and names(place(folder, "copy", "Online.pptx")) and "online videos" in listed, \
            (result.stderr[-1500:], listed)
        yield "and it's said to be kept, in a warning and the outcome report", \
            "online videos, at an https: address of YouTube's or Vimeo's" in result.stderr \
            and "kept: PowerPoint, or Word, shows the site's own player" in result.stderr \
            and "copy: Online.pptx" in outcome and "stopped the run" not in outcome, \
            (result.stderr[-1500:], outcome)
        folder, result = converted(option + "-other", "https://example.net/talk.mp4", option)
        yield "one on another website stops the run under --active-content %s" % option, \
            result.returncode != 0 and "outside video" in result.stderr \
            and not os.path.exists(place(folder, "pages", "Online.html")), result.stderr[-1500:]


def case_unconverted(work):
    """A deck its checks read and the conversion can't, here for a reader
    made to stop on one, is named with why and fails the run, and the
    others are converted; one the checks can't read is named by them
    alone."""
    if not pandoc_ok():
        return
    folder = project(os.path.join(work, "decks"))
    for name in ("One.pptx", "Two.pptx", "Broken.pptx"):
        clean_deck(place(folder, name))
    with open(place(folder, "Broken.pptx"), "r+b") as fh:
        fh.truncate(200)
    with open(place(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  pages:\n    format: html\n")
    stops = ("import runpy, sys\nsys.path.insert(0, sys.argv.pop(1))\nimport pptxsource\n"
             "real = pptxsource.read\n\n\ndef read(path, *rest, **more):\n"
             "    if path.endswith('Two.pptx'):\n        raise KeyError('a shape')\n"
             "    return real(path, *rest, **more)\n\n\npptxsource.read = read\n"
             "sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
    result = subprocess.run(
        [sys.executable, "-c", stops, os.path.join(os.path.dirname(BIN), "lib"),
         os.path.join(BIN, "convert.py"), "--no-sandbox", "--quiet", "--quick"],
        cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    named = [line for line in result.stderr.splitlines() if line.startswith("ERROR: ")]
    yield "a deck checked and not converted is named, with why, and one that can't be read " \
        "once", len(named) == 2 and named[0].startswith("ERROR: Broken.pptx couldn't be read") \
        and named[1].startswith("ERROR: Two.pptx was checked, and couldn't be converted") \
        and "written: KeyError: 'a shape'." in named[1], result.stderr[-900:]
    yield "the run fails, the other deck converted", result.returncode == 1 \
        and os.path.isfile(place(folder, "pages", "One.html")) \
        and not os.path.exists(place(folder, "pages", "Two.html")), result.stderr[-900:]
    os.remove(place(folder, "Broken.pptx"))
    result = subprocess.run(
        [sys.executable, "-c", stops, os.path.join(os.path.dirname(BIN), "lib"),
         os.path.join(BIN, "convert.py"), "--no-sandbox", "--quiet", "--quick"],
        cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    yield "and it fails where every deck could be read", result.returncode == 1 \
        and "ERROR: Two.pptx was checked" in result.stderr, result.stderr[-900:]


def case_converting(work):
    """convert.py on a folder of PowerPoint decks with targets of other
    formats than source: each deck checked and copied as before, then
    read (pptxsource.py) and written as a page and as Markdown, as a deck
    written in Markdown is; a pptx target refused without a template."""
    if not pandoc_ok():
        return
    folder = converted_folder(work)
    result = convert(folder, "--quick")
    out = result.stderr
    read = lambda *names: open(place(folder, *names), encoding="utf-8").read()  # noqa
    yield "the decks are checked and copied, then converted, as the run says", \
        result.returncode == 0 and "Slides: 1 PowerPoint deck(s), each checked and remediated" \
        in out and "Slides: 1 PowerPoint deck(s), each converted on its own: pages (html), " \
        "md (markdown)." in out and os.path.isfile(place(folder, "copy", "Reader.pptx")), \
        out[-800:]
    yield "a pptx target on a PowerPoint deck writes nothing without a template, and says what " \
        "the copy is and what a template would do", \
        "target again is format pptx, and nothing is written for it" in out \
        and "slides.reference_doc names" in out and not os.path.exists(
            place(folder, "again")), out[:1200]
    page = read("pages", "Reader.html")
    flat = " ".join(page.split())
    yield "the page is titled by the title slide, its sections and slides below it", \
        page_headings(page)[:5] == [(1, "A Course of Talks"), (2, "Part One"), (3, "Formatting"),
                                    (3, "Lists"), (3, "Links")] \
        and '<p class="subtitle">Week one<br />' in page, page_headings(page)
    yield "the formatting, the lists, and the links, as HTML has them", \
        all(s in flat for s in ("<strong>bold</strong>", "<em>italic</em>", "<u>under</u>",
                                "<del>struck</del>", '<span class="smallcaps">caps</span>',
                                "H<sub>2</sub>O", '<ol start="3" type="a">',
                                '<a href="https://example.org/data" title="Where the data are">',
                                '<a href="#formatting">')), page[:300]
    missing = [s for s in ('<th scope="col"><strong>Name</strong></th>', '<th scope="row">x</th>',
                           'colspan="2"', 'alt="New words"', 'alt="Shape words"',
                           'alt="" aria-hidden="true"', "<math") if s not in flat]
    yield "a table's header row and column, its merged cell, a picture's alt text, its shape's " \
        "over its image's, a decorative one hidden, and equations as MathML", not missing, missing
    yield "the notes under their slide, in a closed disclosure", \
        re.search(r'<details class="notes">\s*<summary>Speaker notes</summary>\s*<p>Ask '
                  r'<strong>who</strong> paid\.</p>', page) is not None, ""
    md = read("md", "Reader.md")
    yield "the Markdown is a deck written in Markdown: its title block, slides as ## headings, " \
        "notes divs", \
        'title: A Course of Talks' in md and "## Formatting" in md and "# Part One" in md \
        and "::: notes" in md and "deck-slide-level" not in md, md[:400]
    yield "its formatting, a decorative picture's class, its equations' TeX, and its pictures " \
        "beside it", \
        all(s in md for s in ("**bold**", "*italic*", "~2~", "^2^", "{.decorative}",
                              "$\\bar{x} = 1$")) \
        and os.path.isdir(place(folder, "md", "media")), md[:600]
    alt = rows_of(place(folder, "image-alt-missing.csv"))
    yield "the reports are the deck's, as its checks write them, not the filter's of the " \
        "intermediate", \
        alt and all(row[2].startswith("Reader.pptx slide") for row in alt) \
        and not os.path.exists(place(folder, "table-captions-missing.csv")), alt
    checks = {row[1] for row in rows_of(place(folder, "output-check.csv"))}
    yield "the output check holds the copy's findings and the page's", \
        any(c.startswith("pptx-") for c in checks) \
        and any(not c.startswith("pptx-") for c in checks), sorted(checks)
    yield "what the conversion leaves out is said: the title slide's picture, a hidden slide, a " \
        "chart, a video elsewhere, a group's alt text, a crop, a macro's link", \
        all(s in out for s in ("1 title slide(s) holding more than a title and a subtitle",
                               "1 hidden slide(s) in 1 deck(s) are left out",
                               "1 chart(s) in 1 deck(s) aren't converted yet",
                               "1 video(s) and sound(s) on a website", "1 group(s) of shapes",
                               "1 picture(s) a slide shows cropped",
                               "link(s) that don't go to an address or to a slide shown")), out
    yield "and the filter says nothing again of the deck's pictures and tables", \
        "[figures-and-tables]" not in out, out[-600:]
    checked = convert(folder, "--check-only")
    yield "a check-only run converts nothing", \
        checked.returncode == 0 and "each converted on its own" not in checked.stderr, \
        checked.stderr[-300:]
    alone = converted_folder(place(work, "alone"), "targets:\n  pages:\n    format: html\n")
    paged = convert(alone, "--quick")
    yield "with no format: source target, the decks are checked and converted, and no copy " \
        "is made", \
        paged.returncode == 0 and "Slides: 1 PowerPoint deck(s), each checked on its own, since " \
        "they're all src/slides/ holds." in paged.stderr \
        and os.path.isfile(place(alone, "pages", "Reader.html")) \
        and sorted(n for n in os.listdir(laidout.projectpaths.of(alone).sources())
                   if n.endswith(".pptx")) == ["Reader.pptx"] \
        and not os.path.exists(place(alone, "remediated")), paged.stderr[:400]
    zipped = converted_folder(place(work, "zipped"), "targets:\n  pages:\n    format: html\n"
                              "    archive: zip\n  copy:\n    format: source\n    archive: zip\n")
    packed = convert(zipped, "--quick")
    names = []
    for name in ("pages.zip", "copy.zip"):
        if os.path.isfile(place(zipped, name)):
            with zipfile.ZipFile(place(zipped, name)) as z:
                names += z.namelist()
    yield "archive: zip packs the copy's folder and the page's when the decks are converted", \
        packed.returncode == 0 and "copy/Reader.pptx" in names and "pages/Reader.html" in names, \
        (names, packed.stderr[-300:])
    for name in ("pages.zip", "copy.zip"):
        os.remove(place(zipped, name))
    with open(place(zipped, "broken.pptx"), "wb") as fh:
        fh.write(b"not a deck")
    broken = convert(zipped, "--quick")
    yield "and with a deck that can't be read, the others are converted, nothing is archived, " \
        "and the run says so once", \
        broken.returncode == 1 and os.path.isfile(place(zipped, "pages", "Reader.html")) \
        and not any(os.path.exists(place(zipped, n)) for n in ("pages.zip", "copy.zip")) \
        and broken.stderr.count("nothing was archived") == 1, broken.stderr[-400:]


def case_converting_math(work):
    """A deck's math-repaired.csv when the decks are converted too: the
    copy's equations repaired and the page's repairs, its equations' and
    the text made an equation, each in TeX under the deck's name, a repair
    the copy and the page both make once; math-keep.csv's rows keeping
    them in both, by the deck's name, and a row that keeps nothing in
    either warned about."""
    if not pandoc_ok():
        return
    folder = place(work, "decks")
    project(folder)
    deck(place(folder, "Two Words.pptx"), [
        {"shapes": [title(2, "Scores"), equation(4, Z_OMML)]},
        {"shapes": [title(2, "Means"),
                    textbox(5, "TextBox 5", ["The mean \u03bc = 34 here."],
                            (457200, 1600200, 4000000, 600000))]}])
    with open(place(folder, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  pages:\n    format: html\n  copy:\n    format: source\n")
    first = convert(folder, "--quick")
    report = place(folder, "math-repaired.csv")
    rows = rows_of(report)
    yield "the report has the copy's equation and the page's text made an equation, in TeX, " \
        "under the deck's name, the equation once, as the page repaired it, though both did", \
        first.returncode == 0 and sorted(rows) == sorted([
            ["equation", "Two Words", Z_TEX, "z = \\frac{x-\u03bc}{\\sigma}"],
            ["expression", "Two Words", "\u03bc = 34", "\u03bc=34"]]), (rows, first.stderr[-600:])
    with open(place(folder, "math-keep.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Kind", "Page", "Before", "After"],
                                  ["equation", "Two Words", Z_TEX],
                                  ["equation", "Two Words", "z=(x\u2013\u00b5)/\u03c3"],
                                  ["expression", "Two Words", "\u03bc = 34"],
                                  ["symbol", "Two Words", "\u03b2"]])
    again = convert(folder, "--quick")
    page = html.unescape(open(place(folder, "pages", "Two-Words.html"),
                              encoding="utf-8").read()) \
        if os.path.exists(place(folder, "pages", "Two-Words.html")) else ""
    copy = place(folder, "copy", "Two Words.pptx")
    yield "rows copied from it keep the equation in the copy and on the page, and the text " \
        "as text, by the deck's name; the report is gone", \
        again.returncode == 0 and not os.path.exists(report) \
        and os.path.exists(copy) and "x–µ" in read_part(copy, "ppt/slides/slide1.xml") \
        and "The mean \u03bc = 34 here." in " ".join(re.sub(r"<[^>]+>", "", page).split()) \
        and "\u03bc=34" not in page, again.stderr[-800:]
    yield "and the row that kept nothing in either is warned about, the others not, one that " \
        "names the equation in one line, which keeps it in the copy alone, among them", \
        "1 row(s) of math-keep.csv kept nothing" in again.stderr \
        and "  symbol,Two Words,\u03b2" in again.stderr \
        and "  equation,Two Words" not in again.stderr \
        and "  expression,Two Words" not in again.stderr, again.stderr[-800:]


def case_display_paragraph(work):
    """A display paragraph of two equations, each a display of its own on
    the page, as the copy repairs it, so each has a row of its own in
    math-repaired.csv, and a row keeps that one in the copy and on the
    page; Pandoc's Word reader reads such a paragraph as one formula."""
    if not pandoc_ok():
        return
    folder = place(work, "decks")
    project(folder)
    deck(place(folder, "Lines.pptx"), [
        {"shapes": [title(2, "Two Lines"),
                    display_paragraph(4, "<m:r><m:t>x\u2013\u00b5=1</m:t></m:r>",
                                      "<m:r><m:t>y=\u00b5</m:t></m:r>")]}])
    with open(place(folder, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  pages:\n    format: html\n  copy:\n    format: source\n")
    first = convert(folder, "--quick")
    report = place(folder, "math-repaired.csv")
    page_path = place(folder, "pages", "Lines.html")
    page = html.unescape(open(page_path, encoding="utf-8").read()) \
        if os.path.exists(page_path) else ""
    annotations = re.findall(r'<annotation encoding="application/x-tex">([^<]*)</annotation>',
                             page)
    yield "each equation of the paragraph is a display of its own on the page, repaired, " \
        "where Pandoc's Word reader runs them together into one formula", \
        first.returncode == 0 and page.count('display="block"') == 2 \
        and annotations == ["x-\u03bc = 1", "y = \u03bc"], (annotations, first.stderr[-600:])
    rows = rows_of(report)
    intermediate = os.path.join(laidout.projectpaths.of(folder).pages(), "Lines.json")
    blocks = json.load(open(intermediate, encoding="utf-8"))["blocks"] \
        if os.path.exists(intermediate) else []
    yield "each a paragraph of its own, as Pandoc's PowerPoint writer writes it, so the deck " \
        "reads back the same", [b["t"] for b in blocks][1:] == ["Para", "Para"] \
        and all(len(b["c"]) == 1 and b["c"][0]["t"] == "Math" for b in blocks[1:]), blocks
    yield "and each has a row of its own in the report, the copy's and the page's once", \
        sorted(rows) == sorted([["equation", "Lines", "x\u2013\u00b5 = 1", "x-\u03bc = 1"],
                                ["equation", "Lines", "y = \u00b5", "y = \u03bc"]]), rows
    with open(place(folder, "math-keep.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Kind", "Page", "Before", "After"],
                                  ["equation", "Lines", "y = \u00b5"]])
    again = convert(folder, "--quick")
    page = html.unescape(open(page_path, encoding="utf-8").read()) \
        if os.path.exists(page_path) else ""
    copy = place(folder, "copy", "Lines.pptx")
    slide = read_part(copy, "ppt/slides/slide1.xml") if os.path.exists(copy) else ""
    yield "a row copied from it keeps its equation in the copy and on the page, the other " \
        "repaired in both, and nothing is warned about", \
        again.returncode == 0 and "<m:t>y=\u00b5</m:t>" in slide and "<m:t>x\u2212\u03bc=1" \
        in slide and re.findall(r'<annotation encoding="application/x-tex">([^<]*)</annotation>',
                                page) == ["x-\u03bc = 1", "y = \u00b5"] \
        and "kept nothing" not in again.stderr, (slide[-600:], again.stderr[-600:])


def case_math_pandoc_and_stop(work):
    """A deck's math report with a Pandoc older than a conversion needs,
    its equations written out in one line and the run saying why; and
    math-keep.csv's rows tried on the copies and said when the
    conversion stops before its pages are made."""
    if not pandoc_ok():
        return
    folder = place(work, "old")
    os.makedirs(folder)
    deck(place(folder, "maths.pptx"), [
        {"shapes": [title(2, "Scores"), equation(4, Z_OMML)]}])
    reports = {k: place(folder, v) for k, v in (
        ("image_alt_missing", "a.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"),
        ("output_check", "output-check.csv"), ("math_repaired", "math-repaired.csv"))}
    paths = {k: place(folder, v) for k, v in (
        ("image_alt", "image-alt.csv"), ("table_headers", "table-headers.csv"),
        ("slide_titles", "slide-titles.csv"), ("math_keep", "math-keep.csv"))}
    target = type("Target", (), {"format": "source", "name": "fixed",
                                 "output_dir": place(folder, "fixed"),
                                 "__getitem__": lambda self, key: key == "math.repair_equations"})()
    tools = place(work, "old-pandoc")
    os.makedirs(tools)
    with open(place(tools, "pandoc"), "w") as fh:
        fh.write("#!/bin/sh\necho 'pandoc 2.19.2'\n")
    os.chmod(place(tools, "pandoc"), 0o755)
    path, said = os.environ["PATH"], []
    os.environ["PATH"] = tools + os.pathsep + path
    del deckrun._tex_pandoc[:]
    try:
        code = deckrun.run(folder, ["maths.pptx"], [target], paths, reports, say=said.append)
    finally:
        os.environ["PATH"] = path
        del deckrun._tex_pandoc[:]
    yield "with a Pandoc older than 3.9 first on the PATH, a copies-only run's report has its " \
        "equations written out in one line, and the run says why", \
        code == 0 and rows_of(reports["math_repaired"]) == [
            ["equation", "maths", "z=(x\u2013\u00b5)/\u03c3", "z=(x\u2212\u03bc)/\u03c3"]] \
        and any(s.startswith("NOTE: Pandoc 2.19.2 is older than 3.9, so the copies' equations")
                for s in said), said
    said = []
    code = deckrun.run(folder, ["maths.pptx"], [target], paths, reports, say=said.append)
    yield "and with this one, TeX, and nothing said of Pandoc", code == 0 \
        and rows_of(reports["math_repaired"])[0][2] == Z_TEX \
        and not any("is older than" in s for s in said), \
        (rows_of(reports["math_repaired"]), said[-6:])
    stops = place(work, "stops")
    project(stops)
    for name in ("Two Words.pptx", "Two-Words.pptx"):
        deck(place(stops, name), [{"shapes": [title(2, "Scores"), equation(4, Z_OMML)]}])
    with open(place(stops, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  pages:\n    format: html\n  copy:\n    format: source\n")
    with open(place(stops, "math-keep.csv"), "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["Kind", "Page", "Before", "After"],
                                  ["equation", "Two Words", Z_TEX],
                                  ["equation", "Two Words", "q"],
                                  ["expression", "Two Words", "\u03bc = 34"]])
    stopped = convert(stops, "--quick")
    out = stopped.stderr
    yield "when the conversion stops after the copies are written, the keep sidecar's rows " \
        "that kept nothing in the copies are said, before the reason it stopped, and not a " \
        "row the copies can't keep", \
        stopped.returncode != 0 and "rows were tried on the copies alone" in out \
        and "  equation,Two Words,q" in out and "  equation,Two Words,z" not in out \
        and "  expression,Two Words" not in out \
        and out.find("tried on the copies alone") < out.find("would each be the same page"), \
        out[-900:]


# The TeX packages the deck's PDF loads beyond ltx-talk and what it loads
# (decks.LTX_TALK_FILES), which a smaller TeX can lack, by a file each
# holds: LaTeX's tagging code, which TinyTeX lacks (latex-lab's, which
# \DocumentMetadata reads, and tagpdf), and luamml, for the formulas'
# MathML; pict2e, which draws picture mode in every PDF, and which neither
# TinyTeX nor TeX Live's medium scheme has; and luacolor and lua-ul, not
# in TinyTeX, which the template loads for the deck's underlined and
# struck-out words (docs/installation.md).
SUITE_TEX = [("latex-lab", "documentmetadata-support.ltx"), ("tagpdf", "tagpdf.sty"),
             ("luamml", "luamml.sty"), ("pict2e", "pict2e.sty"), ("luacolor", "luacolor.sty"),
             ("lua-ul", "lua-ul.sty")]


def tex_missing():
    """Why TeX can't build the deck's PDF for a package of SUITE_TEX it
    lacks, or None, as where there's no kpsewhich to ask."""
    if not shutil.which("kpsewhich"):
        return None
    missing = [package for package, name in SUITE_TEX
               if not subprocess.run(["kpsewhich", name], capture_output=True, text=True,
                                     stdin=subprocess.DEVNULL).stdout.strip()]
    if not missing:
        return None
    import latexbuild
    return ("TeX lacks " + ", ".join(missing) + ", which a deck's PDF loads ("
            + latexbuild.tlmgr_command("install " + " ".join(missing)) + ")")


def case_converting_more(work):
    """A PowerPoint deck's PDF, through ltx-talk, and its reveal.js
    presentation, as a deck written in Markdown has them. What the PDF or
    the reading of it needs, missing, is a machine to set up, so its
    checks skip, saying why."""
    if not pandoc_ok():
        return
    import decks
    problem = decks.ltx_talk_problem() or tex_missing()
    if problem:
        print("  skip  %s; a PowerPoint deck's PDF isn't checked" % problem.rstrip("."))
    version = subprocess.run(["pandoc", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    present = tuple(int(n) for n in re.findall(r"\d+", version)[:3]) >= (3, 12)
    if not present:
        print("  skip  Pandoc %s writes no reveal.js presentation; 3.12 or later does" % version)
    if problem and not present:
        return
    folder = converted_folder(work, "targets:\n" + ("" if problem else "  pdf:\n    format: pdf\n")
                              + ("  present:\n    format: revealjs\n" if present else ""))
    result = convert(folder, "--quick")
    out = result.stderr
    yield "the decks are converted as the targets say", result.returncode == 0, out[-600:]
    if not problem:
        sys.path.insert(0, HERE)
        import pdftext
        pdf = place(folder, "pdf", "Reader.pdf")
        yield "a pdf target writes each deck's PDF through ltx-talk, a page for its title " \
            "slide, each section, and each slide shown", \
            "Wrote 1 PDF(s)" in out and "through ltx-talk: 13 page(s)" in out, out[-600:]
        if pdftext.pikepdf is None:
            pdftext.skip_pikepdf("the PDF's slides")
        else:
            text = " ".join(pdftext.marked_text(pdf).values()) if os.path.isfile(pdf) else ""
            yield "its slides the deck's: its title slide, a slide for each section, and the " \
                "slides shown, no notes", \
                "A Course of Talks" in text and "Ask who paid" not in text \
                and "Not shown." not in text, text[-600:]
    if present:
        page = place(folder, "present", "Reader.html")
        shown = open(page, encoding="utf-8").read() if os.path.isfile(page) else ""
        yield "a revealjs target writes each deck's presentation, its slides the deck's, its " \
            "notes in the speaker view", \
            "Wrote 1 presentation(s)" in out and '<aside class="notes">' in shown \
            and "Ask <strong>who</strong> paid." in shown and "Not shown." not in shown, \
            out[-600:]


def reference_deck(path):
    """Pandoc's own reference document, a template to rebuild on."""
    with open(path, "wb") as fh:
        fh.write(subprocess.run(["pandoc", "--print-default-data-file", "reference.pptx"],
                                capture_output=True).stdout)
    return path


def case_rebuild(work):
    """A pptx target on a PowerPoint deck, given a template, rebuilds the
    deck on it, and says what that loses. The deck rebuilt is a deck's
    PowerPoint file, which needs Pandoc 3.10.1 (convert.py's
    PPTX_PANDOC); with an older one its checks are skipped."""
    if not pandoc_ok():
        return
    rebuilds = pptx_pandoc_ok()
    folder = converted_folder(work, "targets:\n  again:\n    format: pptx\n    slides:\n"
                                    "      reference_doc: template.pptx\n  plain:\n"
                                    "    format: pptx\n")
    reference_deck(laidout.projectpaths.of(folder).top("template.pptx"))
    result = convert(folder, "--quick")
    out = result.stderr
    rebuilt = place(folder, "again", "Reader.pptx")
    if rebuilds:
        yield "the deck is rebuilt on the template, and the run says what's lost and what " \
            "it's for", result.returncode == 0 and os.path.isfile(rebuilt) \
            and "rebuilds 1 PowerPoint deck(s) on slides.reference_doc, template.pptx" in out \
            and "It's for moving decks onto a template" in out, out[-900:]
        titles = [s.title for s in pptxparse.read(rebuilt).slides] \
            if os.path.isfile(rebuilt) else []
        yield "its slides are the deck's, the title slide first", \
            titles[:3] == ["A Course of Talks", "Part One", "Formatting"], titles
    yield "and the target without one writes nothing", \
        "target plain is format pptx, and nothing is written for it" in out \
        and not os.path.exists(place(folder, "plain")), out[:600]
    alone = place(work, "alone")
    project(alone)
    clean_deck(place(alone, "clean.pptx"))
    with open(place(alone, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  again:\n    format: pptx\n")
    result = convert(alone)
    yield "a run whose only target is a pptx target with no template stops, nothing written", \
        result.returncode != 0 and "Every target here is format pptx" in result.stderr \
        and not os.path.exists(place(alone, "slides-check.csv")), result.stderr[-400:]


def case_ill_formed_parts(work):
    """A deck one of whose XML parts isn't well-formed XML is refused,
    naming the part, before the deck code reads it as text, where it could
    open thousands of an element it never closes; and so is a template
    (slides.reference_doc) whose layout isn't, before the footer or
    Pandoc's writer reads it."""
    bad = place(work, "bad")
    project(bad)
    deck_path = clean_deck(place(bad, "clean.pptx"))
    with zipfile.ZipFile(deck_path, "a") as z:
        z.writestr("customXml/item1.xml", "<a>" + "<b>" * 3 + "</a>")
    result = convert(bad)
    yield "a deck with a part that isn't well-formed XML isn't read, the run naming the part", \
        result.returncode != 0 and "clean.pptx couldn't be read as a PowerPoint deck: its part " \
        "customXml/item1.xml isn't well-formed XML" in result.stderr, result.stderr[-400:]
    if not pptx_pandoc_ok():
        return
    folder = converted_folder(work, "targets:\n  again:\n    format: pptx\n    slides:\n"
                                    "      reference_doc: template.pptx\n")
    template = laidout.projectpaths.of(folder).top("template.pptx")
    with zipfile.ZipFile(reference_deck(place(work, "reference.pptx"))) as zin, \
            zipfile.ZipFile(template, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if info.filename == "ppt/slideLayouts/slideLayout1.xml":
                data = data.replace(b"</p:cSld>", b"<p:sp></p:cSld>", 1)
            zout.writestr(info, data)
    result = convert(folder, "--quick")
    yield "a template whose layout isn't well-formed XML stops the run, naming the part", \
        result.returncode != 0 and "whose part ppt/slideLayouts/slideLayout1.xml isn't " \
        "well-formed XML" in result.stderr and not os.path.exists(place(folder, "again")), \
        result.stderr[-400:]


def case_document_type(work):
    """A deck a part of which declares a document type, whose entity a
    parser puts in place of its name, is refused before a part of it is
    parsed, naming the part: by a run, which writes no page and no copy;
    by util/remediate.py, which says so, copies nothing, and goes on to
    the next; and by the audit, as a finding. The part is a slide, the
    deck's properties, one under a name no XML part has, and a slide its
    relationships name among the pictures; and a picture's own document
    type, an SVG's that declares an entity as a drawing program can, is
    no reason to refuse a deck. The entity is a word."""
    said = b'<!DOCTYPE p:sld [<!ENTITY said "entitys-word">]>'

    def changed(folder, name, change):
        """clean_deck with its parts, {name: bytes}, changed."""
        made = clean_deck(os.path.join(work, "made.pptx"))
        with zipfile.ZipFile(made) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        change(parts)
        path = place(folder, name)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for n, data in parts.items():
                z.writestr(n, data)
        return path

    def typed(data):
        at = data.index(b"?>") + 2 if data.startswith(b"<?xml") else 0
        return data[:at] + said + data[at:].replace(b"The Course", b"&said;").replace(
            b"A Deck", b"&said;")

    def slide(parts):
        parts["ppt/slides/slide1.xml"] = typed(parts["ppt/slides/slide1.xml"])

    def properties(parts):
        parts["docProps/core.xml"] = typed(parts["docProps/core.xml"])

    def other_name(parts):
        parts["ppt/fonts/font1.fntdata"] = b"  " + said + b"<a>&said;</a>"

    def among_pictures(parts):
        parts["ppt/media/slide1.svg"] = typed(parts.pop("ppt/slides/slide1.xml"))
        parts["ppt/media/_rels/slide1.svg.rels"] = parts.pop("ppt/slides/_rels/slide1.xml.rels")
        rels = "ppt/_rels/presentation.xml.rels"
        parts[rels] = parts[rels].replace(b"slides/slide1.xml", b"media/slide1.svg")

    def drawing(parts):
        parts["ppt/media/drawn.svg"] = b'<?xml version="1.0"?>' + said.replace(b"p:sld", b"svg") \
            + b'<svg xmlns="http://www.w3.org/2000/svg"><title>&said;</title></svg>'
    bad = place(work, "bad")
    project(bad)
    with open(place(bad, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  copy:\n    format: source\n  pages:\n    format: html\n")
    for name, change in (("slide", slide), ("properties", properties), ("other", other_name),
                         ("pictured", among_pictures)):
        changed(bad, name + ".pptx", change)
    result = convert(bad, "--quick")
    held = []
    for here, _, files in os.walk(os.path.join(bad, "output")):
        for name in files:
            with open(os.path.join(here, name), "rb") as fh:
                data = fh.read()
            if b"entitys-word" in data or name.endswith((".pptx", ".html")):
                held.append(name)
    refusals = [("slide", "its part ppt/slides/slide1.xml"),
                ("properties", "its part docProps/core.xml"),
                ("other", "its part ppt/fonts/font1.fntdata"),
                ("pictured", "one of its parts")]
    yield "a deck whose slide, whose properties, or a part of another name declares a document " \
        "type isn't read, the run naming the part, and nor is one whose slide stands among its " \
        "pictures", \
        result.returncode != 0 and "Traceback" not in result.stderr and all(
            f"{name}.pptx couldn't be read as a PowerPoint deck: {part} declares a document type "
            "(<!DOCTYPE), which PowerPoint never writes" in result.stderr
            for name, part in refusals), result.stderr[-900:]
    yield "and the entity's word is in no file the run wrote, no page and no copy among them", \
        held == [], held
    plain = clean_deck(os.path.join(work, "plain.pptx"))
    given = [place(bad, name + ".pptx") for name, _part in refusals] + [plain]
    copies = os.path.join(work, "copies")
    tool = subprocess.run([sys.executable, os.path.join(ROOT, "util", "remediate.py"), *given,
                           "--out", copies], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    yield "util/remediate.py says so of each, copies none, and copies the next", \
        tool.returncode == 1 and "Traceback" not in tool.stderr \
        and tool.stderr.count("can't be read as a PowerPoint deck: ") == 4 \
        and tool.stderr.count("; not copied") == 4 and os.listdir(copies) == ["plain.pptx"], \
        tool.stderr[-900:]
    audit = subprocess.run([sys.executable, os.path.join(BIN, "audit.py"), *given[:4], "-o",
                            os.path.join(work, "audit"), "--quick"], capture_output=True,
                           text=True, stdin=subprocess.DEVNULL)
    found = rows_of(os.path.join(work, "audit", "audit.csv"))
    yield "and the audit reports each as one that can't be read, and nothing else of it", \
        len(found) == 4 and all(r[1] == "source-unreadable" and "declares a document type" in r[2]
                                for r in found) and "entitys-word" not in repr(found), \
        (found, audit.stderr[-400:])
    good = place(work, "good")
    project(good)
    with open(place(good, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  copy:\n    format: source\n")
    changed(good, "drawn.pptx", drawing)
    result = convert(good, "--quick")
    yield "a deck that holds an SVG picture with a document type of its own is read and copied", \
        result.returncode == 0 and os.path.isfile(place(good, "copy", "drawn.pptx")), \
        result.stderr[-600:]


def case_deck_size(work):
    """A deck among a part's sources whose parts unpack to more than
    --max-document-size, and to more than twice the file's own size,
    stops the run before anything is read, the run naming it, both sizes,
    its largest part, and the option's value that reads it. One that
    unpacks as far and is as large on disk, as a deck of video is, is
    read at that limit; so is the first where the option is the value
    the run named, or 0. A deck saved from another format that comes out
    so is named and not read, and the others go on (a stand-in for
    LibreOffice answers with it). util/remediate.py holds a deck to the
    same, and goes on to the next. The padding is zeros and the bulk a
    digest's bytes, 400 KB of each, and the limit is lowered to them."""
    def with_part(path, part, data):
        """clean_deck with one more part, among its media."""
        made = clean_deck(os.path.join(work, "made.pptx"))
        with zipfile.ZipFile(made) as z, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
            for n in z.namelist():
                out.writestr(n, z.read(n))
            out.writestr(part, data)
        return path
    bulk, piece = [], b"bulk"
    while len(bulk) < (400 << 10) // 32:
        piece = hashlib.sha256(piece).digest()
        bulk.append(piece)
    bulk = b"".join(bulk)

    def folder_of(name, pad=True):
        folder = place(work, name)
        project(folder)
        with open(place(folder, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n  copy:\n    format: source\n  pages:\n    format: html\n")
        if pad:
            with_part(place(folder, "padded.pptx"), "ppt/media/padding.bin", bytes(400 << 10))
        with_part(place(folder, "filmed.pptx"), "ppt/media/film.bin", bulk)
        clean_deck(place(folder, "plain.pptx"))
        return folder

    def written(folder):
        return sorted({name for _here, _, files in os.walk(os.path.join(folder, "output"))
                       for name in files if name.endswith((".pptx", ".html"))
                       and name.startswith(("padded", "second", "filmed", "plain", "talk"))})
    words = r"'s parts unpack to (4\d\d\.\d KB) \(ppt/media/padding\.bin alone to 400\.0 KB\) " \
        r"from a file of (\d\.\d KB), more than the 300\.0 KB read of a deck whose parts unpack " \
        r"to more than twice its size\. If you trust the deck, run again with " \
        r"--max-document-size (\d+K), or 0 for no limit\."
    held = folder_of("held")
    padded, filmed = place(held, "padded.pptx"), place(held, "filmed.pptx")
    result = convert(held, "--quick", "--max-document-size", "300K")
    said = re.search("padded\\.pptx" + words + " Nothing was converted\\.",
                     result.stdout + result.stderr)
    yield "a deck that unpacks to more than --max-document-size and to more than twice its own " \
        "size stops the run, which names it, both sizes, its largest part, and the option, and " \
        "writes no copy and no page of any deck", \
        result.returncode != 0 and "Traceback" not in result.stderr and bool(said) \
        and written(held) == [], (written(held), (result.stdout + result.stderr)[-900:])
    both = folder_of("both")
    with_part(place(both, "second.pptx"), "ppt/media/padding.bin", bytes(500 << 10))
    result = convert(both, "--quick", "--max-document-size", "300K")
    told = result.stdout + result.stderr
    value = re.search(r"Stopping: 2 files at the top of the part's sources unpack to more than "
                      r"the 300\.0 KB a run reads of a Word or PowerPoint file, each deck among "
                      r"them to more than twice its own size too\. Nothing was converted\. If "
                      r"you trust them, run again with --max-document-size (\d+K), which reads "
                      r"each of them, or 0 for no limit\.", told)
    yield "two such decks stop one run, each named in a line with what it unpacks to and its " \
        "file's size, and the run names one value that reads them both", \
        result.returncode != 0 and "Traceback" not in told and bool(value) and all(
            re.search(r"ERROR: %s\.pptx's parts unpack to %s\d\d\.\d KB \(ppt/media/padding\.bin "
                      r"alone to %s00\.0 KB\) from a file of \d\.\d KB\.\n" % (name, at, at), told)
            for name, at in (("padded", 4), ("second", 5))) and written(both) == [], \
        (written(both), told[-1100:])
    result = convert(both, "--quick", "--max-document-size", value.group(1) if value else "1G")
    yield "and with that value both are read, copied, and converted", \
        result.returncode == 0 and {"padded.pptx", "second.pptx", "padded.html",
                                    "second.html"} <= set(written(both)), \
        (written(both), result.stderr[-600:])
    video = folder_of("video", pad=False)
    result = convert(video, "--quick", "--max-document-size", "300K")
    yield "a deck that unpacks as far and is as large on disk is read at that limit, copied, " \
        "and converted", \
        result.returncode == 0 and os.path.getsize(filmed) > (400 << 10) \
        and written(video) == ["filmed.html", "filmed.pptx", "plain.html", "plain.pptx"], \
        (written(video), os.path.getsize(filmed), result.stderr[-600:])
    for name, value in (("named", said.group(3) if said else "1G"), ("none", "0")):
        folder = folder_of(name)
        result = convert(folder, "--quick", "--max-document-size", value)
        yield "with --max-document-size %s the padded deck is read, copied, and converted" \
            % ("the value the run named" if name == "named" else "0"), \
            result.returncode == 0 and "padded.html" in written(folder) \
            and "padded.pptx" in written(folder), (value, result.stderr[-600:])
    # A deck in another format, which the stand-in for LibreOffice saves
    # as the padded deck: named by its checks, the deck beside it read.
    other = place(work, "other")
    project(other)
    with open(place(other, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  copy:\n    format: source\n  pages:\n    format: html\n")
    odp_file(place(other, "talk.odp"))
    clean_deck(place(other, "plain.pptx"))
    fake = os.path.join(work, "soffice")
    with open(fake, "w") as fh:
        fh.write(FAKE_SOFFICE)
    os.chmod(fake, 0o755)
    result = subprocess.run(
        ["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quiet", "--quick",
         "--max-document-size", "300K"], cwd=other, capture_output=True, text=True,
        stdin=subprocess.DEVNULL,
        env=dict(os.environ, LIBREOFFICE=fake, FAKE_SOFFICE_LOG=os.path.join(work, "soffice.log"),
                 FAKE_SOFFICE_DECK=padded))
    yield "a deck saved from another format that comes out so is named and not read, copied, " \
        "or converted, and the deck beside it is", \
        result.returncode != 0 and "Traceback" not in result.stderr \
        and bool(re.search("ERROR: talk\\.pptx wasn't read: it" + words[1:], result.stderr)) \
        and "Nothing was converted" not in result.stderr \
        and written(other) == ["plain.html", "plain.pptx", "talk.pptx"] \
        and not os.path.exists(place(other, "copy", "talk.pptx")), \
        (written(other), result.stderr[-900:])
    copies = os.path.join(work, "copies")
    tool = subprocess.run([sys.executable, os.path.join(ROOT, "util", "remediate.py"), padded,
                           filmed, "--max-document-size", "300K", "--out", copies],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    yield "util/remediate.py holds a deck to the same, says so, copies nothing of it, and " \
        "copies the next", \
        tool.returncode == 1 and "Traceback" not in tool.stderr \
        and bool(re.search("remediate: \\S+padded\\.pptx" + words + " Not copied\\.",
                           tool.stderr)) \
        and os.listdir(copies) == ["filmed.pptx"], tool.stderr[-900:]
    tool = subprocess.run([sys.executable, os.path.join(ROOT, "util", "remediate.py"), padded,
                           "--out", copies], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    yield "and reads it at the default size, far above it", \
        tool.returncode == 0 and sorted(os.listdir(copies)) == ["filmed.pptx", "padded.pptx"], \
        tool.stderr[-600:]


def case_out_of_memory(work):
    """A deck whose copy, or whose reading, runs out of memory is named in
    a line, the copy's with what the deck's parts unpack to, nothing of
    its copy left, and the decks beside it read and copied, where the
    copy ended the run in a traceback. Stand-ins raise as Python does,
    for the suite's own decks."""
    folder = os.path.join(work, "decks")
    os.makedirs(folder)
    decks = ["big.pptx", "other.pptx", "plain.pptx"]
    for name in decks:
        clean_deck(os.path.join(folder, name))
    paths = {key: os.path.join(work, key + ".csv")
             for key in ("slide_titles", "image_alt", "table_headers")}
    reports = {key: os.path.join(work, key + "-report.csv")
               for key in ("image_alt_missing", "table_headers_new", "slide_titles_new",
                           "slides_check", "output_check")}
    real_copy, real_read = rem.remediate, pptxparse.read

    def copy(source, *arguments, **named):
        if os.path.basename(source) == "big.pptx":
            raise MemoryError("Unable to allocate output buffer.")
        return real_copy(source, *arguments, **named)

    def read(path, *arguments, **named):
        if os.path.basename(path) == "big.pptx" and "most" in named:
            raise MemoryError()
        return real_read(path, *arguments, **named)

    def run(name, stand_in):
        """A run of the three with one stand-in: its status, what it said,
        and the copies it left."""
        target = CopyTarget(os.path.join(work, name))
        said = []
        rem.remediate, pptxparse.read = stand_in.get("copy", real_copy), \
            stand_in.get("read", real_read)
        try:
            code = deckrun.run(folder, decks, [target], paths, reports, say=said.append,
                               document_size=256 << 20)
        finally:
            rem.remediate, pptxparse.read = real_copy, real_read
        copies = sorted(os.listdir(target.output_dir)) if os.path.isdir(target.output_dir) \
            else []
        return code, said, copies
    code, said, copies = run("copying", {"copy": copy})
    unpacked = "%.1f KB" % (sum(i.file_size for i in zipfile.ZipFile(
        os.path.join(folder, "big.pptx")).infolist()) / 1024)
    yield "a deck whose copy runs out of memory is named in a line, with what its parts " \
        "unpack to, and the decks beside it are copied, nothing of its own copy left", \
        code == 1 and copies == ["other.pptx", "plain.pptx"] and any(
            line.startswith("ERROR: copies's copy of big.pptx wasn't written: the run ran out "
                            "of memory reading the deck, whose parts unpack to %s and are all "
                            "read for a copy" % unpacked)
            and line.endswith(". Its video and pictures are what make a deck that large.")
            for line in said), (code, copies, [line for line in said if "big" in line])
    code, said, copies = run("reading", {"read": read})
    yield "one whose reading runs out of memory is named in a line too, and the others are " \
        "read and copied", \
        code == 1 and copies == ["other.pptx", "plain.pptx"] and any(
            line.startswith("ERROR: big.pptx wasn't read: the run ran out of memory reading it")
            for line in said) and not any("couldn't be read" in line for line in said), \
        (code, copies, [line for line in said if "big" in line])
    # What a run reads of a deck before its copy, the equations the math
    # repairs change and a page's minus signs.
    real_tex, real_signs = deckrun.equation_tex, deckrun.minus_signs
    real_setting, real_dash = deckrun.setting, deckrun.has_en_dash
    real_pandoc = deckrun.tex_pandoc_problem
    for key in ("equation_tex", "minus_signs"):
        def stand_in(path, *arguments, key=key):
            if os.path.basename(path) == "big.pptx":
                raise MemoryError()
            return {} if key == "equation_tex" else None
        try:
            deckrun.setting = lambda target, name, *default: name in (
                "math.repair_equations", "math.minus_in_text") or real_setting(
                    target, name, *default)
            deckrun.has_en_dash = lambda deck, alts: True
            deckrun.tex_pandoc_problem = lambda: ""
            deckrun.equation_tex = stand_in if key == "equation_tex" else lambda path: {}
            deckrun.minus_signs = stand_in if key == "minus_signs" else \
                lambda *arguments: None
            code, said, copies = run(key, {})
        finally:
            deckrun.equation_tex, deckrun.minus_signs = real_tex, real_signs
            deckrun.setting, deckrun.has_en_dash = real_setting, real_dash
            deckrun.tex_pandoc_problem = real_pandoc
        yield "and so is one that runs out as %s read for its copy" % (
            "its equations are" if key == "equation_tex" else "a page's minus signs are"), \
            code == 1 and copies == ["other.pptx", "plain.pptx"] and any(
                line.startswith("ERROR: copies's copy of big.pptx wasn't written: the run ran "
                                "out of memory") for line in said), \
            (code, copies, [line for line in said if "big" in line])
    # util/remediate.py, with stand-ins of the same kind in a process of
    # its own: its copy of a deck ended in a traceback there.
    driver = ("import os, runpy, sys\nsys.path.insert(0, sys.argv[1])\n"
              "import pptxparse, pptxremediate\n"
              "module, name = {'copy': (pptxremediate, 'remediate'),\n"
              "                'read': (pptxparse, 'read')}[sys.argv[2]]\n"
              "real = getattr(module, name)\n"
              "def stand_in(path, *arguments, **named):\n"
              "    if os.path.basename(path) == 'big.pptx':\n        raise MemoryError()\n"
              "    return real(path, *arguments, **named)\n"
              "setattr(module, name, stand_in)\n"
              "sys.argv = sys.argv[3:]\n"
              "runpy.run_path(sys.argv[0], run_name='__main__')\n")
    for kind in ("copy", "read"):
        out = os.path.join(work, "by-hand-" + kind)
        done = subprocess.run(
            [sys.executable, "-B", "-c", driver, os.path.join(ROOT, "lib"), kind,
             os.path.join(ROOT, "util", "remediate.py"), "big.pptx", "plain.pptx", "--out", out],
            cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        yield "util/remediate.py names a deck whose %s runs out of memory in a line, with " \
            "what its parts unpack to, and copies the deck after it" \
            % ("copy" if kind == "copy" else "reading"), \
            done.returncode == 1 and "Traceback" not in done.stderr \
            and ("remediate: big.pptx wasn't copied: this ran out of memory reading it, whose "
                 "parts unpack to %s and are all read for a copy" % unpacked) in done.stderr \
            and sorted(os.listdir(out)) == ["plain.pptx"], \
            (done.returncode, done.stderr[-700:])


def pptx_pandoc_ok():
    """Whether a deck written in Markdown can be written as PowerPoint here:
    Pandoc 3.10.1 or later (convert.py's PPTX_PANDOC)."""
    if not pandoc_ok():
        return False
    version = subprocess.run(["pandoc", "--version"], capture_output=True,
                             text=True).stdout.split()[1]
    if tuple(int(p) for p in re.findall(r"\d+", version)[:3]) < (3, 10, 1):
        print(f"  skip  Pandoc {version} writes no deck's PowerPoint file; 3.10.1 or later does")
        return False
    return True


def case_round_trip(work):
    """The reader's check: a deck through the markdown target, that
    Markdown through a Markdown deck's pptx target, and the two decks
    compared slide by slide (deckcompare.py)."""
    import deckcompare
    yield "TeX is compared without the white space TeX doesn't read, a Greek letter's command " \
        "as the letter", \
        [deckcompare.tex_text(t) for t in ("\\sigma_{1}^{2} = \\sigma _ {2}^{2}",
                                           "\\mathrm{d} x", "\\alpha\\,\\beta")] \
        == ["σ_{1}^{2}=σ_{2}^{2}", "\\mathrm{d}x", "α\\,β"], None
    empty = {"t": "Table", "c": [["", [], []], [None, []], [], [["", [], []], [[["", [], []], [
        [["", [], []], {"t": "AlignDefault"}, 1, 1, []]]]]], [[["", [], []], 0, [], [[["", [], []], [
            [["", [], []], {"t": "AlignDefault"}, 1, 1, [{"t": "Plain", "c": [S("x")]}]]]]]]],
        [["", [], []], []]]}
    yield "and a table's empty header row, which a Markdown table can't hold, is none", \
        deckcompare.table(empty, {}) == ("table", 0, 0, [["x"]], ""), deckcompare.table(empty, {})
    broken = deckcompare.heading([S("Thanks"), {"t": "LineBreak"}, {"t": "LineBreak"},
                                  {"t": "Space"}, {"t": "LineBreak"}, S("Questions")], {})
    yield "a title's line breaks in a row are one space, as the Markdown's are when read back", \
        broken == "Thanks Questions", broken

    def made(title, *texts):
        slide = deckcompare.Slide(title, 0)
        slide.items = [("text", t) for t in texts]
        return slide

    def held(pairs):
        return [(slide and slide.title, [[t for _k, t in part.items] for part in parts])
                for slide, parts in pairs]
    untitled, titled = made("", "a", "b"), made("T", "a", "b")
    parted = [held(deckcompare.aligned([untitled], [made("", "a"), made("", "c")])),
              held(deckcompare.aligned([untitled], [made("", "a"), made("U", "b")])),
              held(deckcompare.aligned([titled], [made("T", "a"), made("", "b")]))]
    yield "a slide with no title has as its parts the untitled slides after it that go on with " \
        "what it holds, not another, nor a titled one; and a titled slide no untitled part", \
        parted == [[("", [["a"]]), (None, [["c"]])], [("", [["a"]]), (None, [["b"]])],
                   [("T", [["a"]]), (None, [["b"]])]], parted
    if not pptx_pandoc_ok():
        return
    folder = converted_folder(work, "targets:\n  md:\n    format: markdown\n")
    # Beside it, a deck the trip changes on its way, by design: a slide with
    # no title that the pptx target cuts after its picture, then two of
    # their own, one holding only notes, a title of two lines, two bold
    # lines a plain indent parts, and lists going on from a slide before,
    # each nested in an item and starting past one, one in the notes, which
    # the Markdown target writes from one with its start beside it; and a
    # link in the notes, which Pandoc's PowerPoint writer takes out.
    deck(place(folder, "Cut.pptx"), [
        {"shapes": [title(2, "Cut Apart", "ctrTitle", box=TITLE_BOX)]},
        {"shapes": [pic(2, "rId2", SPOT, "A red square"),
                    shape(3, "TextBox 2", [p(r("Words after it."))], box=SPOT4)],
         "images": {"rId2": RED}, "notes": "Said of both."},
        {"shapes": [], "notes": "A pause."},
        {"shapes": [shape(2, "TextBox 1", [p(r("Its own slide, before "), r("the results", click=(
            '<a:hlinkClick r:id="rId2" action="ppaction://hlinksldjump"/>')), r("."))], box=WIDE)],
         "slide_links": {"rId2": 5}},
        {"shapes": [shape(2, "Title 1", [p(r("Results"), BREAK, r("(Panel)"))],
                          ph='<p:ph type="title"/>'),
                    shape(3, "TextBox 2", [p(r("First", b="1"), r(" "), BREAK, r("   "),
                                             r("second", b="1"), ppr=PLAIN)], box=WIDE)]},
        {"shapes": [title(2, "Continued"), shape(3, "Content Placeholder 2", [
            p(r("Pluralism"), ppr=lvl(0, '<a:buAutoNum type="alphaUcPeriod" startAt="2"/>')),
            p(r("Third question"), ppr=lvl(1, '<a:buAutoNum type="arabicPeriod" startAt="3"/>')),
            p(r("Fourth question"), ppr=lvl(1, '<a:buAutoNum type="arabicPeriod" startAt="3"/>')),
            p(r("Regulation"), ppr=lvl(0, '<a:buAutoNum type="arabicPeriod" startAt="5"/>')),
            p(r("Labor"), ppr=lvl(1, '<a:buAutoNum type="alphaLcPeriod" startAt="2"/>')),
            p(r("Hiring"), ppr=lvl(2, '<a:buAutoNum type="romanLcPeriod"/>'))],
            ph='<p:ph idx="1"/>')],
         "notes": notes_of([p(r("Ask about"), ppr=lvl(0, '<a:buAutoNum type="arabicPeriod"/>')),
                            p(r("the third"), ppr=lvl(1, '<a:buAutoNum type="alphaLcPeriod" '
                                                         'startAt="3"/>')),
                            p(r("Source: "), r("the data", click='<a:hlinkClick r:id="rId3"/>',
                                               u="sng"), r("."), ppr=PLAIN)]),
         "notes_links": {"rId3": FIELD}}],
        master=bulleted_master())
    first = convert(folder, "--quick")
    trip = project(place(work, "trip"))
    shutil.copytree(place(folder, "md"), laidout.projectpaths.of(trip).sources(),
                    dirs_exist_ok=True)
    with open(place(trip, "project.yaml"), "w") as fh:
        fh.write("project:\n  identifier: org.example.trip\n  title: Trip\n  kind: slides\n")
    with open(place(trip, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  decks:\n    format: pptx\n")
    second = convert(trip, "--quick")
    original = place(folder, "Reader.pptx")
    tripped = place(trip, "decks", "Reader.pptx")
    yield "the deck goes to Markdown and back to PowerPoint", \
        first.returncode == 0 and second.returncode == 0 and os.path.isfile(tripped), \
        (first.stderr + second.stderr)[-600:]
    if not os.path.isfile(tripped):
        return
    # The original as its conversion read it, with its sidecars' decisions.
    a = deckcompare.read(original, work, alts=rem.alt_rows(place(folder, "image-alt.csv")),
                         tables=rem.header_rows(place(folder, "table-headers.csv")),
                         titles=rem.title_rows(place(folder, "slide-titles.csv")),
                         orders=rem.order_rows(place(folder, "reading-order.csv")))
    b = deckcompare.read(tripped, work)
    found = deckcompare.compare(a, b)
    what = sorted((d.where, d.what) for d in found)
    yield "slide for slide, the same titles, text and its formatting, lists, tables, pictures " \
        "and their alt text, equations, and notes, but for what Pandoc's PowerPoint writer " \
        "doesn't write: a merged cell", \
        what == [("slide 5 (A Table)", "content")], found
    tips = [(l.text, l.target, l.tooltip) for s in pptxparse.read(tripped).slides
            for shape in s.all_shapes() for l in shape.links]
    yield "a link's ScreenTip comes back, which Pandoc's PowerPoint writer doesn't write and " \
        "the pptx target does", \
        ("the source", "https://example.org/data", "Where the data are") in tips, tips
    cells = next((d for d in found if d.where == "slide 5 (A Table)"), None)
    yield "and the table's, its merged cell", \
        cells is not None and cells.first[0][-1] == "spans" and cells.second[0][-1] == "", \
        cells
    cut_trip = place(trip, "decks", "Cut.pptx")
    cut_b = deckcompare.read(cut_trip, work) if os.path.isfile(cut_trip) else {"blocks": []}
    cut_found = deckcompare.compare(deckcompare.read(place(folder, "Cut.pptx"), work),
                                    cut_b)
    cut_titles = [s.title for s in deckcompare.slides_of(cut_b)[3]]
    yield "a deck the trip changes by design comes back the same: a slide with no title that " \
        "the target cut in two one slide again, and the slides after it their own, one holding " \
        "only notes; a title's line break a space, a link to its slide too; two bold lines one " \
        "bold either way; lists nested in an item and starting past one, as they were; and a " \
        "link in the notes", \
        cut_titles == ["", "", "", "", "Results (Panel)", "Continued"] and not cut_found, \
        (cut_titles, cut_found)
    cut_md = ""
    if os.path.isfile(place(folder, "md", "Cut.md")):
        with open(place(folder, "md", "Cut.md"), encoding="utf-8") as fh:
            cut_md = fh.read()
    yield "the Markdown writes such a list from one, its start an empty span at its first item, " \
        "and a list in no item from its own start", \
        "    1.  []{start=\"3\"}Third question" in cut_md \
        and "    a.  []{start=\"2\"}Labor" in cut_md and "B.  Pluralism" in cut_md \
        and "    a.  []{start=\"3\"}the third" in cut_md \
        and "5.  Regulation" in cut_md and "i.  Hiring" in cut_md, cut_md[-400:]
    yield "and the link in the notes as a link, underlined as Google Slides writes one", \
        "Source: [[the data]{.underline}](%s)." % FIELD in cut_md, cut_md[-400:]
    read_back = {}
    cut_read = laidout.projectpaths.of(trip).page("Cut")
    if os.path.isfile(cut_read):
        with open(cut_read, encoding="utf-8") as fh:
            read_back = json.load(fh)
    starts = [(b["c"][0][0], b["c"][0][1]["t"]) for b in of_kind(read_back, "OrderedList")]
    left = [s for s in of_kind(read_back, "Span") if any(k == "start" for k, _v in s["c"][0][2])]
    yield "and reading it back puts each start on its list and takes the span off", \
        starts == [(2, "UpperAlpha"), (3, "Decimal"), (5, "Decimal"), (2, "LowerAlpha"),
                   (1, "LowerRoman"), (1, "Decimal"), (3, "LowerAlpha")] and not left, \
        (starts, left)
    # The comparison sees what it's for: each of these changed in the deck
    # that made the trip is a difference, where it was made.
    changes = [("a picture's alt text", b'descr="New words"', b'descr="Other words"',
                ("slide 6 (Pictures)", "content")),
               ("a word's bold", b'<a:rPr b="1" lang="en"/><a:t>bold</a:t>',
                b'<a:rPr lang="en"/><a:t>bold</a:t>', ("slide 2 (Formatting)", "content")),
               ("a list's item", b"<a:t>Pears</a:t>", b"<a:t>Peers</a:t>",
                ("slide 3 (Lists)", "content")),
               ("a list's numbering", b'type="alphaLcParenR"', b'type="arabicPeriod"',
                ("slide 3 (Lists)", "content")),
               ("a table's cell", b"<a:t>2020</a:t>", b"<a:t>2021</a:t>",
                ("slide 5 (A Table)", "content")),
               ("an equation", b"<m:t>2</m:t>", b"<m:t>5</m:t>", ("slide 7 (Equations)", "content")),
               ("a word of the notes", b"<a:t> paid.</a:t>", b"<a:t> paused.</a:t>",
                ("slide 2 (Formatting)", "notes")),
               ("the subtitle", b"<a:t>Second line</a:t>", b"<a:t>Third line</a:t>",
                ("the title slide", "subtitle")),
               ("a slide's title", b"<a:t>Order</a:t>", b"<a:t>Sequence</a:t>",
                ("slide 11 (Order)", "a slide only the first deck has"),
                ("slide 18 of the second deck", "a slide only it has"))]
    before = {(d.where, d.what, repr(d.second)) for d in found}
    seen = []
    for n, (label, old, replacement, *where) in enumerate(changes):
        changed = place(work, "changed-%d.pptx" % n)
        made = 0
        with zipfile.ZipFile(tripped) as zin, zipfile.ZipFile(changed, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if re.match(r"ppt/(slides|notesSlides)/\w+\.xml$", info.filename):
                    made += data.count(old)
                    data = data.replace(old, replacement)
                zout.writestr(info, data)
        after = {(d.where, d.what, repr(d.second))
                 for d in deckcompare.compare(a, deckcompare.read(changed, work))}
        seen.append((label, made > 0, sorted({(w, k) for w, k, _ in after - before})))
    # util/round-trip-decks.py makes the same trip of a folder's decks.
    tool = subprocess.run(["python3", os.path.join(ROOT, "util", "round-trip-decks.py"), folder,
                           "--keep", place(work, "kept")], capture_output=True, text=True)
    yield "util/round-trip-decks.py makes the trip of a folder's decks and reports the same", \
        tool.returncode == 1 and "Reader.pptx: 1 difference(s)" in tool.stdout \
        and "Cut.pptx: the same" in tool.stdout and "slide 4 (Links)" not in tool.stdout \
        and "slide 5 (A Table), content:" in tool.stdout \
        and os.path.isfile(place(place(work, "kept", "trip"), "decks", "Reader.pptx")), \
        (tool.stdout + tool.stderr)[-600:]
    # A folder whose settings hold a date that isn't a real day, in a
    # setting that takes text: the trip is made, with no traceback.
    dated = place(work, "dated-decks")
    os.makedirs(dated)
    shutil.copy(place(folder, "Cut.pptx"), dated)
    with open(place(dated, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.dated\n  title: Dated\n"
                 "  subtitle: 2026-02-30\n  language: en\n")
    dated_trip = subprocess.run(["python3", os.path.join(ROOT, "util", "round-trip-decks.py"),
                                 dated], capture_output=True, text=True)
    yield "and makes the trip of a folder whose settings hold 2026-02-30 as a subtitle", \
        dated_trip.returncode == 0 and "Cut.pptx: the same" in dated_trip.stdout \
        and "Traceback" not in dated_trip.stderr, \
        (dated_trip.stdout + dated_trip.stderr)[-600:]
    # A folder whose sidecar Excel's plain "CSV" saved, in Windows-1252.
    ansi = place(work, "ansi-decks")
    os.makedirs(ansi)
    shutil.copy(place(folder, "Cut.pptx"), ansi)
    with open(place(ansi, "slide-titles.csv"), "w", encoding="cp1252", newline="") as fh:
        fh.write("Slide,Title,Source,Drafted by,Reviewed\r\nCut/slide-256,Caf\u00e9,,,\r\n")
    rewrote = subprocess.run(["python3", os.path.join(ROOT, "util", "round-trip-decks.py"), ansi],
                             capture_output=True, text=True)
    with open(place(ansi, "slide-titles.csv"), "rb") as fh:
        rewritten = fh.read()
    yield "and rewrites a sidecar Excel saved as plain CSV, in Windows-1252, as UTF-8 first, " \
        "the folder's own file, keeping it as it was beside it", \
        rewrote.returncode in (0, 1) and place(ansi, "slide-titles.csv") \
        + " wasn't UTF-8" in rewrote.stderr and "Traceback" not in rewrote.stderr \
        and rewritten == ("\ufeffSlide,Title,Source,Drafted by,Reviewed\r\n"
                          "Cut/slide-256,Caf\u00e9,,,\r\n").encode("utf-8") \
        and os.path.isfile(place(ansi, "slide-titles.csv.windows-1252")), \
        (rewrote.stdout + rewrote.stderr)[-400:]
    # And one that reads as neither, as "CSV (MS-DOS)" saves Müller: a
    # byte Windows-1252 has no character for, and a capital Mac OS Roman
    # reads inside a word.
    stopping = b"Slide,Title\r\nCut/slide-256,M\x81ller's title\r\n"
    with open(place(ansi, "slide-titles.csv"), "wb") as fh:
        fh.write(stopping)
    stopped = subprocess.run(["python3", os.path.join(ROOT, "util", "round-trip-decks.py"), ansi],
                             capture_output=True, text=True)
    with open(place(ansi, "slide-titles.csv"), "rb") as fh:
        left = fh.read()
    yield "and stops on one that reads as neither, saying how each reads it, the file left as " \
        "it was", \
        stopped.returncode not in (0, None) and place(ansi, "slide-titles.csv") \
        + " isn't UTF-8, and doesn't read as Windows-1252" in stopped.stderr \
        and "Traceback" not in stopped.stderr and left == stopping, \
        (stopped.stdout + stopped.stderr)[-400:]
    yield "and each of these changed in the trip is a difference where it is: a picture's alt " \
        "text, a word's bold, a list's item and its numbering, a table's cell, an equation, a " \
        "word of the notes, the subtitle; and a slide's title changed leaves its slide " \
        "unmatched in each deck", \
        seen == [(label, True, sorted(where)) for label, _o, _n, *where in changes], seen


# A stand-in for LibreOffice's soffice, so the save of a deck in another
# format runs without LibreOffice: its arguments logged, and --convert-to
# pptx --outdir DIR FILE answered with the deck FAKE_SOFFICE_DECK names,
# copied to DIR under FILE's name; FAKE_SOFFICE_MODE fail exits 1 saying
# why after Java's warning, nothing exits 0 having written nothing, garbage writes a file that
# isn't PowerPoint's, and hang starts a program of its own, as soffice
# starts soffice.bin, its process id in FAKE_SOFFICE_LOG.pid, and waits.
FAKE_SOFFICE = r'''#!/usr/bin/env python3
import os, shutil, subprocess, sys, time
args = sys.argv[1:]
with open(os.environ["FAKE_SOFFICE_LOG"], "a") as fh:
    fh.write("\t".join(args) + "\n")
mode = os.environ.get("FAKE_SOFFICE_MODE", "ok")
if mode == "fail":
    # Java's warning first, as LibreOffice gives it on most machines.
    print("Warning: failed to launch javaldx - java may not function correctly",
          file=sys.stderr)
    print("Error: source file could not be loaded", file=sys.stderr)
    sys.exit(1)
if mode == "nothing":
    sys.exit(0)
if mode == "hang":
    child = subprocess.Popen(["sleep", "60"])
    with open(os.environ["FAKE_SOFFICE_LOG"] + ".pid", "w") as fh:
        fh.write(str(child.pid))
    time.sleep(60)
out = args[args.index("--outdir") + 1]
stem = os.path.splitext(os.path.basename(args[-1]))[0]
if mode == "garbage":
    with open(os.path.join(out, stem + ".pptx"), "w") as fh:
        fh.write("not a zip")
    sys.exit(0)
shutil.copy(os.environ["FAKE_SOFFICE_DECK"], os.path.join(out, stem + ".pptx"))
'''


def subtitle(shape_id, text):
    return shape(shape_id, "Subtitle %s" % shape_id, [p(r(text))],
                 ph='<p:ph type="subTitle" idx="1"/>')


def saved_deck(path):
    """A deck as LibreOffice saves one from an ODP: its title slide a title
    placeholder beside a subtitle, where PowerPoint's is a ctrTitle."""
    return deck(path, [
        {"shapes": [title(2, "A Saved Talk", box=TITLE_BOX), subtitle(3, "For the suite")]},
        {"shapes": [title(2, "Second Slide", box=TITLE_BOX), content(3, ["One point"])]}])


def odp_file(path, encrypted=False):
    """An ODP as far as its package goes, which is all the stand-in for
    LibreOffice needs and decksave.problem() looks at: its mimetype first,
    and a manifest, with encryption data when encrypted."""
    entry = ('<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml">'
             + ('<manifest:encryption-data manifest:checksum-type="SHA1/1K" '
                'manifest:checksum="x"/>' if encrypted else "") + '</manifest:file-entry>')
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument."
                         "presentation", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/manifest.xml", '<manifest:manifest xmlns:manifest="urn:oasis:'
                         'names:tc:opendocument:xmlns:manifest:1.0">%s</manifest:manifest>' % entry)
        archive.writestr("content.xml", "<office:document-content/>")


def case_saved_title(work):
    """The title slide as LibreOffice saves one, a title placeholder beside
    a subtitle with nothing else on the slide, where PowerPoint's has a
    ctrTitle: the deck's title and subtitle, as PowerPoint's is. Not the
    layout's type, which LibreOffice gives ordinary slides too."""
    import pptxsource
    answer = os.path.join(work, "saved.pptx")
    saved_deck(answer)

    def title_slide(path):
        doc, record = pptxsource.read(path, work, work)
        losses = [kind for kind, _ in record.losses]
        return (inline_text(doc["meta"]["title"]["c"]) if "title" in doc["meta"] else None,
                inline_text(doc["meta"]["subtitle"]["c"]) if "subtitle" in doc["meta"] else None,
                [inline_text(b["c"][2]) for b in doc["blocks"] if b["t"] == "Header"],
                "title-slide" in losses)
    yield "the reader takes a first slide's title and subtitle alone as the title slide, as " \
        "LibreOffice saves one", title_slide(answer) == (
            "A Saved Talk", "For the suite", ["Second Slide"], False), title_slide(answer)
    more = os.path.join(work, "more.pptx")
    deck(more, [{"shapes": [title(2, "A Picture and Its Words", box=TITLE_BOX),
                            subtitle(3, "Its caption"), content(4, ["Its text"])]},
                {"shapes": [title(2, "Next", box=TITLE_BOX), content(3, ["Text"])]}])
    yield "but not one with more on it, which would be lost", title_slide(more) == (
        None, None, ["A Picture and Its Words", "Next"], False), title_slide(more)
    typed = os.path.join(work, "typed.pptx")
    deck(typed, [{"shapes": [title(2, "Agenda", box=TITLE_BOX), content(3, ["Items"])]},
                 {"shapes": [title(2, "Next", box=TITLE_BOX), content(3, ["Text"])]}],
         layout=layout_xml().replace('type="obj"', 'type="title"', 1))
    yield "nor a slide on a layout typed a Title Slide's, as LibreOffice types ordinary ones", \
        title_slide(typed) == (None, None, ["Agenda", "Next"], False), title_slide(typed)
    empty = os.path.join(work, "empty.pptx")
    deck(empty, [{"shapes": [title(2, "Just a Slide", box=TITLE_BOX),
                             shape(4, "Subtitle 4", [], ph='<p:ph type="subTitle" idx="2"/>')]},
                 {"shapes": [title(2, "Next", box=TITLE_BOX), content(3, ["Text"])]}])
    yield "nor a title beside an empty subtitle", title_slide(empty) == (
        None, None, ["Just a Slide", "Next"], False), title_slide(empty)


def case_untitled_deck_title(work):
    """A deck with no title slide and no title in its properties is titled
    in its outputs' metadata as its copy's properties are: by its first
    slide's title, the slide-titles sidecar's where the slide has none of
    its own. Its properties' title, where it has one, comes first."""
    import pptxparse
    import pptxremediate
    import pptxsource
    heading = '<a:p><a:r><a:rPr lang="en-US"/><a:t>Week One Overview</a:t></a:r></a:p>'
    slides = [{"shapes": [shape(2, "TextBox 1", [heading], box=TITLE_BOX),
                          content(3, ["What we cover"])]},
              {"shapes": [title(2, "Next", box=TITLE_BOX), content(3, ["Text"])]}]
    path = os.path.join(work, "untitled.pptx")
    deck(path, slides, core_title=None)
    key = pptxremediate.slide_key("untitled", pptxparse.read(path).slides[0])
    decided = {key: "Week One Overview"}

    def meta_title(where, titles=None):
        doc, _record = pptxsource.read(where, work, work, titles=titles)
        found = doc["meta"].get("title-meta")
        return found and found["c"]
    yield "a deck with no title slide and none in its properties is titled by its first " \
        "slide's title, the sidecar's", meta_title(path, decided) == "Week One Overview", \
        meta_title(path, decided)
    yield "and by nothing where the sidecar gives the slide none", \
        meta_title(path) is None, meta_title(path)
    named = os.path.join(work, "named.pptx")
    deck(named, slides, core_title="From the Properties")
    yield "its properties' title comes first, as the copy keeps it", \
        meta_title(named, {key.replace("untitled", "named"): "Week One Overview"}) \
        == "From the Properties", meta_title(named)
    if not pandoc_ok():
        return
    folder = project(place(work, "project"))
    deck(place(folder, "untitled.pptx"), slides, core_title=None)
    with open(place(folder, "slide-titles.csv"), "w", encoding="utf-8") as fh:
        fh.write("Slide,Title\n%s,Week One Overview\n" % key)
    with open(place(folder, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  copy:\n    format: source\n  pages:\n    format: html\n")
    result = convert(folder, "--quick")
    page = open(place(folder, "pages", "untitled.html"), encoding="utf-8").read() \
        if os.path.isfile(place(folder, "pages", "untitled.html")) else ""
    with zipfile.ZipFile(place(folder, "copy", "untitled.pptx")) as z:
        core = z.read("docProps/core.xml").decode("utf-8")
    checks = {row[1] for row in rows_of(place(folder, "output-check.csv"))}
    yield "the page's <title> is the first slide's title, the copy's properties' title too, and " \
        "the page isn't named by its file", \
        result.returncode == 0 and "<title>Week One Overview</title>" in page \
        and "<dc:title>Week One Overview</dc:title>" in core \
        and "title-is-file-name" not in checks, (re.findall(r"<title>.*?</title>", page),
                                                 sorted(checks), result.stderr[-400:])


def case_deck_title_row(work):
    """A deck's own title, from a row of the slide-titles sidecar keyed on
    its name alone: its outputs take it, its copy's properties take it in
    place of theirs, written by parsing the part (a title in a comment
    isn't its title, one under another prefix is replaced and not added
    to, a part that doesn't parse is left and said), and the report
    drafts the row where its properties' title isn't its first slide's."""
    import pptxparse
    import pptxremediate
    import pptxsource
    dc = 'xmlns:dc="http://purl.org/dc/elements/1.1/"'
    cp = 'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    stale = head + '<cp:coreProperties %s %s><!-- <dc:title>Not this</dc:title> -->' \
        '<dc:title>Old Edition</dc:title><dc:creator>Test</dc:creator></cp:coreProperties>' % (cp, dc)
    other = head + '<cp:coreProperties %s xmlns:purl="http://purl.org/dc/elements/1.1/">' \
        '<purl:title>Old Edition</purl:title></cp:coreProperties>' % cp
    bare = head + '<cp:coreProperties %s xmlns:purl="http://purl.org/dc/elements/1.1/">' \
        '<purl:creator>Test</purl:creator></cp:coreProperties>' % cp
    nasty = "Costs <of> R&D\x07 now"
    new, n, why = pptxremediate.set_core_title(stale, "New Edition", replace=True)
    kept, kept_n, _ = pptxremediate.set_core_title(stale, "New Edition")
    yield "a stale title is replaced in place, and one in a comment left as it is, the part's " \
        "declaration kept; without replace it's left", n == 1 and why is None \
        and new.startswith(head.strip()) and "<dc:title>New Edition</dc:title>" in new \
        and "<!-- <dc:title>Not this</dc:title> -->" in new and new.count("<dc:title>") == 2 \
        and kept == stale and kept_n == 0, new
    under, n2, _ = pptxremediate.set_core_title(other, "New Edition", replace=True)
    added, n3, _ = pptxremediate.set_core_title(bare, "New Edition")
    yield "a title under another prefix bound to Dublin Core is replaced, not added beside, " \
        "and one added uses that prefix", n2 == 1 and under.count("<purl:title>") == 1 \
        and "<purl:title>New Edition</purl:title>" in under \
        and "dc:title" not in under and n3 == 1 and "<purl:title>New Edition</purl:title>" in added, \
        (under, added)
    odd, n4, _ = pptxremediate.set_core_title(stale, nasty, replace=True)
    yield "a title holding <, &, and a control character is written as text, the control out", \
        n4 == 1 and "<dc:title>Costs &lt;of&gt; R&amp;D now</dc:title>" in odd \
        and "\x07" not in odd, odd
    broken = head + "<cp:coreProperties %s %s><dc:title>Old" % (cp, dc)
    typed = head + '<!DOCTYPE x [<!ENTITY e "Old">]><cp:coreProperties %s %s><dc:title>&e;' \
        '</dc:title></cp:coreProperties>' % (cp, dc)
    left = [pptxremediate.set_core_title(x, "New Edition", replace=True) for x in (broken, typed)]
    yield "a part that doesn't parse, or declares a document type, is left as it is, and why said", \
        [(x == y, n) for (x, n, _), y in zip(left, (broken, typed))] == [(True, 0), (True, 0)] \
        and all(w for _x, _n, w in left), left
    sidecar = os.path.join(work, "titles.csv")
    with open(sidecar, "w", encoding="utf-8") as fh:
        fh.write("Slide,Title\nweek-1,  The \u202eNew\x07  Title \nweek-2,\nweek-2/slide-256,\n")
    read = pptxremediate.title_rows(sidecar)
    yield "the sidecar reads a deck's row by its name alone, cleaned, a blank one kept as a " \
        "decision, and a slide's blank row as no row", \
        read == {"week-1": "The New Title", "week-2": ""}, read
    slides = [{"shapes": [title(2, "Chapter 1 An Introduction", box=TITLE_BOX),
                          content(3, ["What we cover"])]},
              {"shapes": [title(2, "Next", box=TITLE_BOX), content(3, ["Text"])]}]
    path = os.path.join(work, "week-1.pptx")
    deck(path, slides, core_title="Sociology 2nd Edition - Chapter 1")
    doc, _record = pptxsource.read(path, work, work, titles={"week-1": "Chapter 1 An Introduction"})
    meta = {k: doc["meta"].get(k, {}).get("c") for k in ("title-meta", "pagetitle")}
    yield "a conversion gives the deck's row as its outputs' title, its page's too", \
        meta == {"title-meta": "Chapter 1 An Introduction",
                 "pagetitle": "Chapter 1 An Introduction"}, meta
    problems = []
    out = os.path.join(work, "week-1-copy.pptx")
    rem.remediate(path, out, titles={"week-1": "Chapter 1 An Introduction"}, problems=problems)
    copied = pptxparse.read(out).core_title
    broken_deck = os.path.join(work, "broken.pptx")
    with zipfile.ZipFile(path) as z, zipfile.ZipFile(broken_deck, "w") as w:
        for info in z.infolist():
            w.writestr(info, broken.encode("utf-8") if info.filename == "docProps/core.xml"
                       else z.read(info))
    problems_broken = []
    rem.remediate(broken_deck, os.path.join(work, "broken-copy.pptx"),
                  titles={"broken": "Chapter 1 An Introduction"}, problems=problems_broken)
    yield "the copy's properties take the deck's row in place of their stale title; a part " \
        "that doesn't parse is left, and the copy says so", \
        copied == "Chapter 1 An Introduction" and not problems \
        and [k for k, _w in problems_broken] == ["broken"], (copied, problems, problems_broken)
    rows = deckrun.deck_title_rows("week-1.pptx", "week-1", pptxparse.read(path), {})
    none = deckrun.deck_title_rows("week-1.pptx", "week-1", pptxparse.read(path), {"week-1": ""})
    yield "the report drafts the deck's row, its first slide's title, where its properties' " \
        "title isn't that, and none once a row decides it", \
        [r[:2] + r[3:4] for r in rows] == [["week-1", "Chapter 1 An Introduction", "TI"]] \
        and "Sociology 2nd Edition - Chapter 1" in rows[0][2] and none == [], (rows, none)
    if not pandoc_ok():
        return
    folder = project(place(work, "project"))
    deck(place(folder, "week-1.pptx"), slides, core_title="Sociology 2nd Edition - Chapter 1")
    with open(place(folder, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  copy:\n    format: source\n  pages:\n    format: html\n")
    first = convert(folder, "--quick")
    drafted = [r for r in rows_of(place(folder, "slide-titles-new.csv")) if r[0] == "week-1"]
    with open(place(folder, "slide-titles.csv"), "w", encoding="utf-8") as fh:
        fh.write("Slide,Title\nweek-1,Chapter 1 An Introduction\n")
    second = convert(folder, "--quick")
    page = open(place(folder, "pages", "week-1.html"), encoding="utf-8").read()
    with zipfile.ZipFile(place(folder, "copy", "week-1.pptx")) as z:
        core = z.read("docProps/core.xml").decode("utf-8")
    after = [r for r in rows_of(place(folder, "slide-titles-new.csv")) if r[0] == "week-1"]
    yield "through a run: the row drafted; decided, the page's <title> and the copy's " \
        "properties are the row's, and the row is off the report", \
        first.returncode == 0 and second.returncode == 0 and len(drafted) == 1 \
        and "<title>Chapter 1 An Introduction</title>" in page \
        and "<dc:title>Chapter 1 An Introduction</dc:title>" in core and not after, \
        (drafted, re.findall(r"<title>.*?</title>", page), core[-300:], second.stderr[-400:])
    said = [line for line in (second.stdout + second.stderr).splitlines()
            if "given a title in the file's properties" in line]
    yield "the run's summary says the copy's title came from the sidecar, not the first " \
        "slide, and how many of each where they're mixed", \
        len(said) == 1 and said[0].endswith("1 given a title in the file's properties, "
                                            "from slide-titles.csv.") \
        and deckrun.core_title_source(3, 0, "t.csv") == "their first slide's" \
        and deckrun.core_title_source(3, 2, "t.csv") == "2 from t.csv and 1 their first slide's", \
        said


def case_composed_text(work):
    """A deck's text holding an accent typed after its letter, a combining
    character, reaches its page composed (NFC), as the CNX unpacker
    composes a book's, so the Nu checker has nothing to warn of: a slide's
    title and text, and the deck's own title from the sidecar."""
    import unicodedata
    import pptxsource
    path = os.path.join(work, "week-2.pptx")
    deck(path, [{"shapes": [title(2, "Cafe\u0301 society", box=TITLE_BOX),
                            content(3, ["Photo: Stu\u0308n/flickr"])]}],
         core_title="Week 2")
    doc, _record = pptxsource.read(path, work, work, titles={"week-2": "Cafe\u0301 and Stu\u0308n"})
    texts = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") in ("Str", "MetaString"):
                texts.append(node["c"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(doc)
    joined = " ".join(texts)
    yield "a combining accent is composed with its letter in the page's text and title", \
        "Caf\u00e9" in joined and "St\u00fcn/flickr" in joined \
        and doc["meta"]["pagetitle"]["c"] == "Caf\u00e9 and St\u00fcn" \
        and not any(unicodedata.combining(c) for c in joined), joined


def case_zero_width_space(work):
    """Pandoc's PowerPoint writer puts a run of a zero-width space alone
    before an item that opens with code from 3.15 (#12231), so PowerPoint
    draws its bullet in the text's font: the reader leaves that run out of
    a list's item, and keeps one anywhere else, as Thai and Khmer break
    their words at one."""
    import pptxsource
    zwsp = "\u200b"

    def paragraph(runs, bullet=True):
        ppr = '<a:pPr><a:buChar char="&#8226;"/></a:pPr>' if bullet else \
            '<a:pPr><a:buNone/></a:pPr>'
        return "<a:p>%s%s</a:p>" % (ppr, "".join(
            "<a:r>%s<a:t>%s</a:t></a:r>" % ('<a:rPr><a:latin typeface="Courier"/></a:rPr>'
                                           if code else "", esc(text))
            for text, code in runs))
    shape = ("<p:sp>%s<p:spPr>%s<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></p:spPr>"
             "<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>" % (
                 nv("sp", 3, "Text 3"), xfrm(457200, 1600200, 8229600, 3000000),
                 paragraph([(zwsp, False), ("x = 1", True), (" sets x", False)])
                 + paragraph([(zwsp, False), ("plain", False)], bullet=False)
                 + paragraph([("\u0e01" + zwsp + "\u0e02", False)])))
    path = os.path.join(work, "code.pptx")
    deck(path, [{"shapes": [title(2, "Code", box=TITLE_BOX), shape]}])
    doc, _record = pptxsource.read(path, work, work)

    def text(node):
        found = []

        def walk(node):
            if isinstance(node, dict):
                if node.get("t") == "Str":
                    found.append(node["c"])
                elif node.get("t") == "Space":
                    found.append(" ")
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(node)
        return "".join(found)
    items = [text(item) for b in doc.get("blocks", []) if b.get("t") == "BulletList"
             for item in b["c"]]
    others = [text(b) for b in doc.get("blocks", []) if b.get("t") == "Para"]
    yield "a list's item opening with Pandoc's zero-width space is read without it", \
        bool(items) and items[0] == "x = 1 sets x", items
    yield "one opening a paragraph that's no list's item, and one between letters, are kept", \
        others == [zwsp + "plain"] and items[1:] == ["\u0e01" + zwsp + "\u0e02"], \
        (items, others)


def case_untargeted_part(work):
    """A project's slides part that no target names, its decks a zip in
    upstream/: a run builds the book, then unpacks the decks and checks
    them, their reports written and nothing built, saying so; a run with
    --check-only unpacks nothing, as before."""
    def made(name):
        folder = os.path.join(work, name)
        os.makedirs(os.path.join(folder, "src", "book"))
        os.makedirs(os.path.join(folder, "upstream"))
        with open(os.path.join(folder, "src", "book", "one.md"), "w", encoding="utf-8") as fh:
            fh.write("# One\n\nText.\n")
        with open(os.path.join(folder, "project.yaml"), "w", encoding="utf-8") as fh:
            fh.write("project:\n  identifier: org.example.two\n  title: Two\n  language: en\n"
                     "  parts:\n    book:\n      kind: book\n    slides:\n      kind: slides\n"
                     "      from: upstream/decks.zip\n")
        with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
            fh.write("targets:\n  pages:\n    format: html\n")
        loose = os.path.join(work, name + "-talk.pptx")
        deck(loose, [{"shapes": [content(3, ["No title here"])]}])
        with zipfile.ZipFile(os.path.join(folder, "upstream", "decks.zip"), "w") as z:
            z.write(loose, "talk.pptx")
        return folder
    if not pandoc_ok():
        return
    folder = made("two")
    result = convert(folder)
    said = result.stdout + result.stderr
    reports = os.path.join(folder, "output", "reports", "slides")
    yield "a run builds the book, then unpacks the slides part no target names and checks it, " \
        "saying so, its reports written", result.returncode == 0 \
        and os.path.isfile(os.path.join(folder, "output", "pages", "one.html")) \
        and os.path.isfile(os.path.join(folder, "src", "slides", "talk.pptx")) \
        and "which no target names: checked" in said \
        and os.path.isfile(os.path.join(reports, "slides-check.csv")) \
        and os.path.isfile(os.path.join(reports, "slide-titles-new.csv")), \
        (result.returncode, said[-600:], sorted(os.listdir(os.path.join(folder, "output"))))
    yield "and builds nothing from it", \
        sorted(n for n in os.listdir(os.path.join(folder, "output"))
               if not n.startswith(".") and n not in ("reports", "work", "ti-build.yaml",
                                                      "packages")) == ["pages"], \
        sorted(os.listdir(os.path.join(folder, "output")))
    other = made("check")
    checked = convert(other, "--check-only")
    yield "a run with --check-only unpacks nothing, and says the part isn't checked", \
        checked.returncode == 0 and not os.path.exists(os.path.join(other, "src", "slides",
                                                                    "talk.pptx")) \
        and "isn't checked" in checked.stdout + checked.stderr, \
        (checked.returncode, (checked.stdout + checked.stderr)[-600:])


def case_decks_in_cartridge(work):
    """A book and its decks in one cartridge: a package whose includes
    names the book's html target and a target of the slides part holds
    the decks beside the pages, a deck: entry in contents placing one in
    its chapter and the others following the book in a module of their
    own; the slides part built first, whatever project.yaml's order; the
    book's own targets passing over the entry; a deck's file, or its page
    with its picture, under the part's folder; and a change to a deck
    building the package again."""
    if not pandoc_ok():
        return
    folder = os.path.join(work, "course")
    for part in ("book", "slides"):
        os.makedirs(os.path.join(folder, "src", part))
    for name, text in (("one.md", "# One\n\nText.\n"), ("two.md", "# Two\n\nMore.\n")):
        with open(os.path.join(folder, "src", "book", name), "w", encoding="utf-8") as fh:
            fh.write(text)
    clean_deck(os.path.join(folder, "src", "slides", "talk.pptx"))
    deck(os.path.join(folder, "src", "slides", "other talk.pptx"),
         [{"shapes": [title(2, "Another", "ctrTitle", box=TITLE_BOX)]}], core_title="Another Talk")
    deck(os.path.join(folder, "src", "slides", "third.pptx"),
         [{"shapes": [title(2, "Third", "ctrTitle", box=TITLE_BOX)]}], core_title="Third Talk")
    deck(os.path.join(folder, "src", "slides", "fourth.pptx"),
         [{"shapes": [title(2, "Fourth", "ctrTitle", box=TITLE_BOX)]}], core_title="Fourth Talk")
    with open(os.path.join(folder, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.course\n  title: Course\n  language: en\n"
                 "  parts:\n    book:\n      kind: book\n    slides:\n      kind: slides\n"
                 "      title: Lecture Slides\n"
                 "  contents:\n  - title: Chapter One\n    items:\n    - one\n"
                 "    - deck: slides/talk\n  - two\n  - deck: slides/third.pptx\n"
                 "    title: The Third, Retitled\n  - deck: fourth\n"
                 "    audience: instructors\n  - deck: slides/missing\n")
    with open(os.path.join(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  pages:\n    format: html\n"
                 "  decks:\n    part: slides\n    format: source\n"
                 "  deck-pages:\n    part: slides\n    format: html\n")
    with open(os.path.join(folder, "packaging.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  course:\n    format: common-cartridge\n    includes: [pages, decks]\n"
                 "  web:\n    format: common-cartridge\n    filename: web\n"
                 "    includes: [deck-pages, pages]\n"
                 "  alone:\n    format: common-cartridge\n    filename: alone\n"
                 "    includes: [decks]\n")
    first = convert(folder, "--zip")
    said = first.stdout + first.stderr
    output = os.path.join(folder, "output")

    def manifest(package):
        path = os.path.join(output, "packages", package, "imsmanifest.xml")
        return open(path, encoding="utf-8").read() if os.path.isfile(path) else ""

    def archive(package):
        found = [n for n in os.listdir(os.path.join(output, "packages", package))
                 if n.endswith(".imscc")] if os.path.isdir(
                     os.path.join(output, "packages", package)) else []
        return zipfile.ZipFile(os.path.join(output, "packages", package, found[0])) \
            if found else None

    def items(xml):
        """Each item's title, with the depth of its nesting, in order."""
        out, depth = [], 0
        for match in re.finditer(r"<item\b[^>]*?(/?)>|</item>|<title>([^<]*)</title>", xml):
            if match.group(0) == "</item>":
                depth -= 1
            elif match.group(0).startswith("<item"):
                depth += 1
            elif depth:
                out.append((depth, html.unescape(match.group(2))))
        return out
    course, web = manifest("course"), manifest("web")
    cartridge = archive("course")
    names_in = cartridge.namelist() if cartridge else []
    prefix = next((n.split("/", 1)[0] for n in names_in if n.endswith("one.html")), "")
    yield "the run builds the slides part first, though project.yaml names it second, and both " \
        "packages", first.returncode == 0 and "Part slides" in said \
        and said.index("Part slides") < said.index("Part book") and course and web, \
        (first.returncode, said[-900:])
    yield "a deck: entry places its deck in its chapter, titled as its file's properties title " \
        "it, or as the entry does, the entry naming it with its extension", items(course)[:6] == [
            (2, "Course (1.0)"), (3, "Chapter One"), (4, "One"), (4, "A Deck"), (3, "Two"),
            (3, "The Third, Retitled")], items(course)
    yield "the decks contents doesn't place follow the book, in a module the part's title " \
        "names", items(course)[6:] == [(3, "Lecture Slides"), (4, "Another Talk")], \
        items(course)
    yield "an entry naming no deck the package holds is warned of, as a page is", \
        "deck listed in contents but not in the package: 'slides/missing' (the package's " \
        "target of the part slides holds no deck 'missing')" in said, said[-900:]
    yield "each deck is its PowerPoint file as the target wrote it, under the part's folder, " \
        "its name made safe for a link", \
        'href="%s/slides/talk.pptx"' % prefix in course \
        and 'href="%s/slides/third.pptx"' % prefix in course \
        and cartridge.read(prefix + "/slides/talk.pptx") == open(
            os.path.join(output, "decks", "talk.pptx"), "rb").read() \
        and prefix + "/slides/other-talk.pptx" in names_in \
        and 'href="%s/slides/other-talk.pptx"' % prefix in course, \
        [n for n in names_in if "slides" in n]
    yield "a deck for instructors, named by its name alone, is left out of the cartridge of the " \
        "learners' edition, as a page for them is, and the run says so", "fourth" not in course \
        and "0 page(s) and 1 deck(s) the contents give to readers other than learners are " \
        "left out" in said, said[-900:]
    pages_zip = archive("web")
    web_names = pages_zip.namelist() if pages_zip else []
    yield "in a package of the decks' pages, a deck is its page, with its picture under the " \
        "part's folder", 'href="%s/slides/talk.html"' % prefix in web \
        and any(n.startswith(prefix + "/slides/media/") for n in web_names) \
        and items(web)[1:6] == [(3, "Chapter One"), (4, "One"), (4, "The Course"),
                                (3, "Two"), (3, "The Third, Retitled")], (web_names, items(web))
    pages = os.path.join(output, "pages")
    yield "the book's own target passes over the deck: entries, saying nothing of them", \
        sorted(n for n in os.listdir(pages) if n.endswith(".html")) == ["one.html", "two.html"] \
        and said.count("deck listed") == 2 and "has no page name" not in said \
        and "contents entry" not in said, said[-600:]
    yield "a package naming the decks and no book's pages is of the decks alone, built in " \
        "the slides part's run, in their names' order, titled by the part, and the run warns " \
        "that it carries the project's identifier", items(manifest("alone")) == [
            (2, "Lecture Slides (1.0)"), (3, "Fourth Talk"), (3, "Another Talk"), (3, "A Deck"),
            (3, "Third Talk")] \
        and said.index("Wrote output/packages/alone/") < said.index("Part book") \
        and "the part slides has no identifier of its own (project.parts.slides.identifier), " \
        "so its package of decks alone, alone, carries the project's" in said \
        and "one.html" not in manifest("alone") \
        and "Wrote output/packages/alone/imsmanifest.xml: 4 deck(s)." in said, \
        (items(manifest("alone")), said[-900:])
    os.makedirs(os.path.join(folder, "sidecars", "slides"), exist_ok=True)
    with open(os.path.join(folder, "sidecars", "slides", "slide-titles.csv"), "w",
              encoding="utf-8") as fh:
        fh.write("Slide,Title\ntalk,A Better Title\n")
    again = convert(folder, "--zip")
    yield "a deck's change builds the package again, with the deck as it is now", \
        again.returncode == 0 and (4, "A Better Title") in items(manifest("course")), \
        (again.returncode, items(manifest("course")), (again.stdout + again.stderr)[-600:])
    with open(os.path.join(folder, "packaging.yaml"), "a", encoding="utf-8") as fh:
        fh.write("  both:\n    format: common-cartridge\n    filename: both\n"
                 "    includes: [pages, decks, deck-pages]\n")
    both = subprocess.run(["python3", os.path.join(BIN, "build-cartridge.py"), "--no-sandbox",
                           "-d", folder, "--package", "both"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    yield "a package naming two targets of one slides part stops, saying to include one", \
        both.returncode != 0 and "both made from the slides part slides" in both.stderr, \
        (both.returncode, both.stderr[-500:])


def case_decks_alone(work):
    """A course of decks alone: a project of PowerPoint decks with no
    kind said and no parts, a README and notes beside them as a
    repository has, its package naming its source target, holds each
    remediated deck as an item, in the order contents places them and
    then their names', with no pages and none of the pages the run
    writes; a run whose targets are up to date asks the package too; and
    with none naming its target, the run says its decks aren't packaged."""
    folder = os.path.join(work, "course")
    project(folder)
    for name, own in (("b-week.pptx", "Week B"), ("a-week.pptx", "Week A"),
                      ("c-week.pptx", "Week C")):
        deck(place(folder, name), [{"shapes": [title(2, own, "ctrTitle", box=TITLE_BOX)]}],
             core_title=own)
    # A repository's README and a note beside the decks: neither is a
    # book's page, to the run or to the package.
    for name, text in (("README.md", "# Weeks\n"), ("notes.txt", "Weeks\n")):
        with open(os.path.join(os.path.dirname(place(folder, "a-week.pptx")), name), "w",
                  encoding="utf-8") as fh:
            fh.write(text)
    with open(place(folder, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.weeks\n  title: Weeks\n  language: en\n"
                 "  contents:\n  - generate: toc\n  - deck: c-week\n")
    with open(place(folder, "conversion.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  copies:\n    format: source\n")
    unpackaged = convert(folder)
    unsaid = unpackaged.stdout + unpackaged.stderr
    with open(place(folder, "packaging.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  course:\n    format: common-cartridge\n    includes: [copies]\n")
    first = convert(folder, "--zip")
    said = first.stdout + first.stderr
    again = convert(folder, "--zip")
    path = laidout.projectpaths.of(folder).package_file("imsmanifest.xml", "course")
    xml = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
    titles = re.findall(r"<title>([^<]*)</title>", xml)
    folder_out = os.path.dirname(path)
    archives = [n for n in os.listdir(folder_out) if n.endswith(".imscc")] \
        if os.path.isdir(folder_out) else []
    names_in = zipfile.ZipFile(os.path.join(folder_out, archives[0])).namelist() \
        if archives else []
    yield "with no package naming its target, the run says the decks aren't packaged", \
        unpackaged.returncode == 0 and "No package includes a target of this part, so its " \
        "decks aren't packaged" in unsaid, unsaid[-600:]
    yield "a package naming the source target holds each copy, contents' deck first, then the " \
        "rest by name, titled by their properties, with no page", first.returncode == 0 \
        and titles[-4:] == ["Weeks (1.0)", "Week C", "Week A", "Week B"] \
        and ".html" not in xml and "org.example.weeks" in xml \
        and "Wrote output/packages/course/imsmanifest.xml: 3 deck(s)." in said \
        and "follow the ones it does, in their names' order" in said \
        and "no identifier of its own" not in said, (titles, said[-900:])
    yield "the archive holds the three copies under the part's folder and the manifest", \
        sorted(n.rsplit("/", 1)[-1] for n in names_in) == [
            "a-week.pptx", "b-week.pptx", "c-week.pptx", "imsmanifest.xml"] \
        and all("/slides/" in n for n in names_in if n.endswith(".pptx")), names_in
    yield "a run with its targets up to date asks the package, which is up to date too", \
        again.returncode == 0 and "Package course: up to date" in again.stdout + again.stderr, \
        (again.stdout + again.stderr)[-600:]


def case_decks_zip(work):
    """A project of decks alone with no packaging.yaml: a run without
    --zip packages nothing and says --zip would; with it, a cartridge,
    named as a book's, holds the copies of the target the run implies;
    named in no project.yaml, the run stops for the decks' identifier and
    title with a sample whose kind is slides; and a packaging.yaml naming
    the implied target packages them as it says."""
    folder = os.path.join(work, "weeks")
    project(folder)
    for name, own in (("b-week.pptx", "Week B"), ("a-week.pptx", "Week A")):
        deck(place(folder, name), [{"shapes": [title(2, own, "ctrTitle", box=TITLE_BOX)]}],
             core_title=own)
    plain = convert(folder)
    plain_said = plain.stdout + plain.stderr
    paths = laidout.projectpaths.of(folder)
    packages = os.path.join(folder, "output", "packages")
    unpackaged = not os.path.exists(packages)
    nameless = convert(folder, "--zip")
    nameless_said = nameless.stdout + nameless.stderr
    sample = os.path.join(folder, "output", "reports", "slides", "project-sample.yaml")
    kind = re.findall(r"^  kind: (\S+)", open(sample, encoding="utf-8").read(), re.M) \
        if os.path.isfile(sample) else []
    with open(place(folder, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.weeks\n  title: Weeks\n  language: en\n")
    zipped = convert(folder, "--zip")
    said = zipped.stdout + zipped.stderr
    path = paths.package_file("imsmanifest.xml", "cartridge")
    xml = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
    titles = re.findall(r"<title>([^<]*)</title>", xml)
    archives = [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".imscc")] \
        if os.path.isdir(os.path.dirname(path)) else []
    names_in = zipfile.ZipFile(os.path.join(os.path.dirname(path), archives[0])).namelist() \
        if archives else []
    with open(place(folder, "packaging.yaml"), "w", encoding="utf-8") as fh:
        fh.write("targets:\n  course:\n    format: common-cartridge\n"
                 "    includes: [remediated]\n")
    declared = convert(folder, "--zip")
    declared_said = declared.stdout + declared.stderr
    yield "without --zip, nothing is packaged, and the run says --zip would package them", \
        plain.returncode == 0 and unpackaged and "With no packaging.yaml, a run with --zip " \
        "builds a cartridge of the decks alone." in plain_said, plain_said[-600:]
    yield "named in no project.yaml, --zip stops for the decks' name, its sample of kind slides", \
        nameless.returncode != 0 and "project.yaml not found, so the decks have no " \
        "identifier or title" in nameless_said and kind == ["slides"], \
        (kind, nameless_said[-600:])
    yield "with --zip, the cartridge holds the copies of the target the run implies, by name", \
        zipped.returncode == 0 and "No packaging.yaml, so --zip packages the decks alone, in " \
        "cartridge, from remediated." in said and titles[-3:] == ["Weeks (1.0)", "Week A",
                                                                  "Week B"] \
        and "Wrote output/packages/cartridge/imsmanifest.xml: 2 deck(s)." in said \
        and sorted(n.rsplit("/", 1)[-1] for n in names_in) == [
            "a-week.pptx", "b-week.pptx", "imsmanifest.xml"], (titles, names_in, said[-900:])
    yield "a packaging.yaml naming the implied target packages them as it says, and alone", \
        declared.returncode == 0 and "Wrote output/packages/course/imsmanifest.xml: 2 " \
        "deck(s)." in declared_said and "No packaging.yaml" not in declared_said, \
        declared_said[-900:]


def drawn_list_slides():
    """Three slides: four items drawn with a small square for each bullet,
    on a card behind them (slide 1); three with a box for each number, 03
    to 05 (slide 2); and what isn't a list (slide 3): a lone mark beside a
    text box, an icon with two text boxes beside it, and a hidden text
    box."""
    pt = 12700

    def rows(first_id, items, mark, top=1600000):
        shapes = []
        for n, text in enumerate(items):
            y = top + n * 600000
            sid = first_id + 2 * n
            if mark is None:
                shapes.append(rect(sid, "Bullet %d" % sid, (600000, y + 140000, 12 * pt, 12 * pt)))
            else:
                shapes.append(textbox(sid, "Number %d" % sid, ["%02d" % (mark + n)],
                                      (600000, y, 30 * pt, 400000)))
            right = 600000 + (12 if mark is None else 30) * pt + 10 * pt
            shapes.append(textbox(sid + 1, "Item %d" % (sid + 1), [text], (right, y, 6000000, 400000)))
        return shapes
    card = rect(3, "Card", (500000, 1500000, 7500000, 2600000))
    return [{"shapes": [title(2, "Goals", box=TITLE_BOX), card]
             + rows(4, ["Confidentiality first", "Integrity next", "Availability always",
                        "Accountability too"], None)},
            {"shapes": [title(2, "Steps", box=TITLE_BOX)]
             + rows(4, ["Find the assets", "Name the threats", "Choose the controls"], 3)},
            {"shapes": [title(2, "Neither", box=TITLE_BOX),
                        rect(4, "Bullet 4", (600000, 1740000, 12 * pt, 12 * pt)),
                        textbox(5, "Alone", ["One thing only"], (879400, 1600000, 6000000, 400000)),
                        rect(6, "Icon", (600000, 3000000, 12 * pt, 12 * pt)),
                        textbox(7, "Upper", ["Above the middle"], (879400, 2900000, 3000000, 400000)),
                        textbox(8, "Lower", ["Beside it as well"], (879400, 2950000, 3000000,
                                                                   400000)),
                        textbox(9, "Secret", ["Hidden words"], (879400, 4000000, 3000000, 400000))
                        .replace('name="Secret"', 'name="Secret" hidden="1"')]}]


def many_marks_slide(count):
    """A slide of count boxes holding 1, each beside count tall text boxes
    that span every one of them: no list, and every mark's neighbors to
    read."""
    pt = 12700
    shapes = [title(2, "Many", box=TITLE_BOX)]
    for n in range(count):
        shapes.append(textbox(3 + 2 * n, "Number", ["1"], (600000, 1600000 + n * 1000, 30 * pt,
                                                            1000)))
        shapes.append(textbox(4 + 2 * n, "Tall", ["tall"], (600000 + 40 * pt, 1500000, 3000000,
                                                            4000000)))
    return {"shapes": shapes}


def case_drawn_lists(work):
    """A list drawn with a shape or a number in a box of its own for each
    item, not PowerPoint's bullets: found, and not read as a drawn diagram;
    drafted into drawn-lists-new.csv; and, once a row decides it, read as
    a list in a page, a numbered one from its first number, its marks left
    out, while the copy keeps it as it's drawn. A blank row leaves the
    slide as it is; a row naming shapes the slide hasn't is said."""
    path = os.path.join(work, "drawn.pptx")
    deck(path, drawn_list_slides())
    parsed = pptxparse.read(path)
    lists = [pptxcheck.drawn_lists(slide) for slide in parsed.slides]
    found = [(f.check, f.where) for f in pptxcheck.check(parsed)]
    yield "a column of small shapes, and one of numbers in boxes, each beside a text box, are " \
        "found as lists, and a lone mark or a mark beside two boxes isn't", \
        [[(one.kind, [s.id for s in one.items], [s.id for s in one.marks], one.start)
          for one in ones] for ones in lists] == [
            [("bulleted", ["5", "7", "9", "11"], ["4", "6", "8", "10"], 1)],
            [("numbered", ["5", "7", "9"], ["4", "6", "8"], 3)], []], lists
    pieces = [s.name for s in pptxcheck.drawn(parsed.slides[0])]
    yield "each is a pptx-drawn-list finding, and neither a list's marks and items nor the card " \
        "behind them are a drawn diagram's pieces", \
        sorted(c for c, _ in found if c in ("pptx-drawn-list", "pptx-drawn-diagram")) \
        == ["pptx-drawn-list", "pptx-drawn-list"] and pieces == [], (found, pieces)
    many = os.path.join(work, "many.pptx")
    deck(many, [many_marks_slide(1500)])
    slide = pptxparse.read(many).slides[0]
    started = time.process_time()
    none = pptxcheck.drawn_lists(slide)
    took = time.process_time() - started
    yield "1,500 boxes of a number, each beside 1,500 tall text boxes, read in time and no list " \
        "(each mark's neighbors found by where they start, not by reading every box for each, " \
        "nor every mark for each neighbor)", none == [] and took < 8, (len(none), round(took, 2))
    junk = {"other/slide-%d/shape-%d" % (n // 50, n % 50): (["5"], "bulleted", ["4"])
            for n in range(100000)}
    junk["drawn/slide-256/shape-11"] = (["11"], "bulleted", ["10"])
    reader = pptxsource.Reader(path, work, lists=junk)
    started = time.process_time()
    asked = [len(reader.drawn_lists(s)) for _ in range(1400) for s in reader.deck.slides]
    took = time.process_time() - started
    reader.zip.close()
    yield "a sidecar of 100,000 rows for another deck's slides, a slide's rows found for each " \
        "of 4,200 slides in time, by its key", asked == [1, 0, 0] * 1400 and took < 1, \
        (asked[:3], round(took, 2))
    if not pandoc_ok():
        return
    folder = project(place(work, "project"))
    deck(place(folder, "drawn.pptx"), drawn_list_slides())
    with open(place(folder, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  copy:\n    format: source\n  pages:\n    format: html\n")
    result = convert(folder, "--quick")
    drafted = rows_of(place(folder, "drawn-lists-new.csv"))
    yield "drawn-lists-new.csv drafts a row for each, keyed on its first item, with its items, " \
        "kind, and marks, drafted by TI", result.returncode == 0 and \
        [row[:4] + row[6:7] for row in drafted] == [
            ["drawn/slide-256/shape-5", "5 7 9 11", "bulleted", "4 6 8 10", "TI"],
            ["drawn/slide-257/shape-5", "5 7 9", "numbered", "4 6 8", "TI"]], \
        (drafted, result.stderr[-400:])
    if len(drafted) != 2:
        return

    def page():
        where = place(folder, "pages", "drawn.html")
        return open(where, encoding="utf-8").read() if os.path.isfile(where) else ""
    before = page()
    yield "undecided, the items are read one by one, the numbers as text", \
        "<li>" not in before and "<p>03</p>" in before, re.findall(r"<(?:ul|ol|li)[^>]*>", before)
    with open(place(folder, "drawn-lists.csv"), "w", encoding="utf-8") as fh:
        fh.write("List,Items,Kind,Marks\n" + "".join(",".join(row[:4]) + "\n" for row in drafted))
    result = convert(folder, "--quick")
    after = page()
    with zipfile.ZipFile(place(folder, "copy", "drawn.pptx")) as z:
        copied = z.read("ppt/slides/slide1.xml").decode("utf-8")
    yield "decided, a page reads each as a list, a numbered one from its first number, its " \
        "marks left out", result.returncode == 0 \
        and re.search(r"<ul>\s*<li>Confidentiality first</li>\s*<li>Integrity next</li>"
                      r"\s*<li>Availability always</li>\s*<li>Accountability too</li>\s*</ul>",
                      after) is not None \
        and re.search(r'<ol start="3" type="1">\s*<li>Find the assets</li>', after) is not None \
        and "<p>03</p>" not in after and "<p>Confidentiality first</p>" not in after \
        and not rows_of(place(folder, "drawn-lists-new.csv")), \
        (re.findall(r"<(?:ul|ol|li|p)[^>]*>[^<]*", after), result.stderr[-400:])
    yield "and the copy keeps the list as it's drawn", 'name="Bullet 4"' in copied \
        and 'name="Item 11"' in copied, copied[:300]
    with open(place(folder, "drawn-lists.csv"), "w", encoding="utf-8") as fh:
        fh.write("List,Items,Kind,Marks\n%s,,,\n%s,5 7 99,numbered,4 6 8\n"
                 "drawn/slide-258/shape-7,7 8,bulleted,6\n"
                 "drawn/slide-258/shape-9,9 5,bulleted,4\n"
                 % (drafted[0][0], drafted[1][0]))
    result = convert(folder, "--quick")
    after = page()
    said = result.stdout + result.stderr
    yield "a blank row leaves its slide as it is, and off the report; a row naming a shape the " \
        "slide hasn't is said, and its items read one by one", result.returncode == 0 \
        and "<li>Confidentiality first" not in after and "<li>Find the assets" not in after \
        and "<p>Integrity next</p>" in after and "<p>04</p>" in after \
        and not rows_of(place(folder, "drawn-lists-new.csv")) \
        and "drawn-lists.csv naming shapes a slide hasn't" in said \
        and "drawn/slide-257/shape-5" in said, (re.findall(r"<(?:ul|ol|li)[^>]*>", after), said[-600:])
    yield "a row a person wrote for a list the drafts don't find is read, and not said to match " \
        "nothing; one naming a hidden shape as an item is left as it is and said, its words not " \
        "read", re.search(r"<ul>\s*<li>Above the middle</li>\s*<li>Beside it as well</li>\s*</ul>",
                          after) is not None \
        and "match no list drawn with marks" not in said \
        and "drawn/slide-258/shape-9" in said and "Hidden words" not in after \
        and "<p>One thing only</p>" in after, \
        (re.findall(r"<(?:ul|ol|li|p)[^>]*>[^<]*", after), said[-600:])


def case_other_formats(work):
    """Decks in other formats, an ODP or a PowerPoint 97-2003 deck, saved as
    PowerPoint into the part's work folder through LibreOffice before a
    slides run reads them (decksave.py), with a stand-in for LibreOffice
    that answers with a deck of the suite's, so it runs without one."""
    import decksave
    import time
    tools = place(work, "tools")
    os.makedirs(tools)
    fake = place(tools, "soffice")
    with open(fake, "w") as fh:
        fh.write(FAKE_SOFFICE)
    os.chmod(fake, 0o755)
    log = place(work, "soffice.log")
    answer = place(work, "answer.pptx")
    saved_deck(answer)
    env = dict(os.environ, LIBREOFFICE=fake, FAKE_SOFFICE_LOG=log, FAKE_SOFFICE_DECK=answer)
    missing = place(tools, "missing")

    def run(where, *flags, **extra):
        return subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--no-sandbox", "--quiet", *flags],
                              cwd=where, env=dict(env, **extra), capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def kept(folder, name):
        """Where a run keeps a deck it saved as PowerPoint."""
        return os.path.join(folder, "output", "work", "parts", "slides", name)

    def calls():
        if not os.path.exists(log):
            return []
        with open(log) as fh:
            return [line.rstrip("\n").split("\t") for line in fh]

    def folder_of(name, *decks):
        where = place(work, name)
        project(where)
        for deck_name in decks:
            path = place(where, deck_name)
            if deck_name.endswith(".odp"):
                odp_file(path)
            elif deck_name.endswith(".ppt"):
                with open(path, "wb") as fh:
                    fh.write(deckrun.OLE + b"\0" * 504)
            else:
                clean_deck(path)
        return where

    folder = folder_of("decks", "talk.odp")
    odp = place(folder, "talk.odp")
    with open(odp, "rb") as fh:
        before = fh.read()
    result = run(folder)
    yield "a deck in ODP is saved as PowerPoint into the part's work folder, not among the " \
        "sources, and the run reads that in its place", \
        result.returncode == 0 and os.path.isfile(kept(folder, "talk.pptx")) \
        and not os.path.exists(place(folder, "talk.pptx")) \
        and "Saved 1 deck(s) as PowerPoint through LibreOffice, into output/work/parts/slides/ " \
        "(talk.odp as talk.pptx): the run reads each PowerPoint file in its original's place, " \
        "and the sidecars' rows name it. Correct the original, or the sidecars; a run saves a " \
        "deck again once its original changes." in result.stderr \
        and os.path.exists(place(folder, "remediated", "talk.pptx")), result.stderr[-700:]
    with open(odp, "rb") as fh:
        yield "the original is left as it is", fh.read() == before, ""
    asked = calls()
    profile = [a for a in (asked[0] if asked else []) if a.startswith("-env:UserInstallation=")]
    yield "LibreOffice is asked for PowerPoint, headless, with a profile of its own, into a " \
        "folder of its own", len(asked) == 1 and "--headless" in asked[0] \
        and asked[0][asked[0].index("--convert-to") + 1] == "pptx" \
        and os.path.dirname(asked[0][asked[0].index("--outdir") + 1]) != folder \
        and asked[0][-1] == odp and len(profile) == 1 and profile[0].startswith(
            "-env:UserInstallation=file://"), asked
    yield "and the profile and that folder are removed after", asked and not os.path.exists(
        os.path.dirname(asked[0][asked[0].index("--outdir") + 1])), asked
    result = run(folder)
    yield "a later run reads the PowerPoint file, and doesn't save the original again", \
        result.returncode == 0 and len(calls()) == 1 and "NOTE: 1 deck(s) here are read as " \
        "the PowerPoint file a run saved from each, kept in output/work/parts/slides/ " \
        "(talk.odp as talk.pptx), the original being as it was then" in result.stderr \
        and os.path.exists(place(folder, "remediated", "talk.pptx")), result.stderr[-700:]
    later = os.path.getmtime(kept(folder, "talk.pptx")) + 60
    os.utime(odp, (later, later))
    result = run(folder)
    yield "an original touched, but no different, isn't saved again", \
        result.returncode == 0 and len(calls()) == 1, result.stderr[-500:]
    with zipfile.ZipFile(odp, "a") as zf:
        zf.writestr("changed.txt", "a change")
    result = run(folder)
    yield "one that has changed is saved again, said so", \
        result.returncode == 0 and len(calls()) == 2 and "a run saves a deck again once its " \
        "original changes, as talk.odp had." in result.stderr, result.stderr[-500:]
    os.remove(os.path.join(os.path.dirname(kept(folder, "talk.pptx")), "saved-decks.json"))
    result = run(folder)
    yield "and so is one whose record of what it was saved from is gone", \
        result.returncode == 0 and len(calls()) == 3, result.stderr[-500:]
    export = place(folder, "export.odp")
    odp_file(export)
    clean_deck(place(folder, "export.pptx"))
    later = os.path.getmtime(place(folder, "export.pptx")) + 60
    os.utime(export, (later, later))
    result = run(folder)
    yield "a deck whose PowerPoint file is beside it among the sources isn't saved, the file " \
        "read in its place", result.returncode == 0 and len(calls()) == 3 \
        and "NOTE: 1 deck(s) here aren't read, each one's PowerPoint file beside it being the " \
        "deck in its place, saved from it or its other export (export.pptx for export.odp)" \
        in result.stderr and not os.path.exists(kept(folder, "export.pptx")), \
        result.stderr[-700:]
    yield "and an original newer than that file is warned of", \
        "WARNING: export.odp is newer than export.pptx, which is read in its place: if " \
        "export.odp has changes export.pptx hasn't, delete export.pptx and run again" \
        in result.stderr, result.stderr[-500:]
    os.remove(export)
    os.remove(place(folder, "export.pptx"))
    old = place(folder, "older.ppt")
    with open(old, "wb") as fh:
        fh.write(deckrun.OLE + b"\0" * 504)
    result = run(folder, "--check-only")
    yield "--check-only says what it would save, and saves nothing", \
        result.returncode == 0 and not os.path.exists(kept(folder, "older.pptx")) \
        and len(calls()) == 3 and "1 deck(s) here would be saved as PowerPoint through " \
        "LibreOffice, into output/work/parts/slides/ (older.ppt as older.pptx), and then " \
        "checked; a --check-only run saves nothing." in result.stderr, result.stderr[-500:]
    result = run(folder, "--check-only", LIBREOFFICE=missing)
    yield "and without LibreOffice, how to save one by hand", \
        result.returncode == 0 and "LibreOffice is needed for that, and LIBREOFFICE names " \
        "%s, which isn't a program here: sudo apt install libreoffice-impress. Or save each " \
        "as PowerPoint yourself" % missing in result.stderr, result.stderr[-500:]
    result = run(folder, FAKE_SOFFICE_MODE="fail")
    yield "a deck LibreOffice can't save is named, saying why, past its warning about Java, " \
        "with nothing left beside it, and the rest are read, the run's status 1", \
        result.returncode == 1 and "ERROR: older.ppt couldn't be saved as PowerPoint: " \
        "LibreOffice wrote no PowerPoint file (exit status 1; Error: source file could not be " \
        "loaded; a deck saved with a password can't be, and LibreOffice needs its Impress " \
        "(libreoffice-impress) for any)." in result.stderr \
        and "Slides: 1 PowerPoint deck(s)" in result.stderr \
        and not os.path.exists(kept(folder, "older.pptx")), result.stderr[-600:]
    result = run(folder, FAKE_SOFFICE_MODE="nothing")
    yield "and so is one LibreOffice writes nothing for, though it says nothing either", \
        result.returncode == 1 and "ERROR: older.ppt couldn't be saved as PowerPoint: " \
        "LibreOffice wrote no PowerPoint file." in result.stderr \
        and not os.path.exists(kept(folder, "older.pptx")), result.stderr[-500:]
    result = run(folder, FAKE_SOFFICE_MODE="garbage")
    yield "and one whose PowerPoint file isn't one", \
        result.returncode == 1 and "ERROR: older.ppt couldn't be saved as PowerPoint: " \
        "LibreOffice wrote no PowerPoint file." in result.stderr \
        and not os.path.exists(kept(folder, "older.pptx")), result.stderr[-500:]
    os.remove(old)
    os.remove(odp)
    result = run(folder, "--check-only")
    yield "a deck saved earlier whose original is gone isn't read", \
        result.returncode != 0 and "talk.pptx" not in result.stderr, result.stderr[-500:]

    bad = folder_of("bad", "clean.pptx")
    with open(place(bad, "empty.odp"), "wb"):
        pass
    with open(place(bad, "text.odp"), "w") as fh:
        fh.write("not a deck")
    odp_file(place(bad, "locked.odp"), encrypted=True)
    clean_deck(place(bad, "renamed.ppt"))
    clean_deck(place(bad, "misnamed.odp"))
    asked = len(calls())
    result = run(bad)
    yield "a file that isn't a deck of its kind is named before LibreOffice sees it, and the " \
        "rest are read", result.returncode == 1 and len(calls()) == asked and all(
            line in result.stderr for line in (
                "ERROR: empty.odp couldn't be saved as PowerPoint: the file is empty.",
                "ERROR: text.odp couldn't be saved as PowerPoint: it isn't an OpenDocument "
                "presentation (an .odp is a zip, and this isn't one).",
                "ERROR: locked.odp couldn't be saved as PowerPoint: it's saved with a password",
                "ERROR: renamed.ppt couldn't be saved as PowerPoint: it isn't a PowerPoint "
                "97-2003 deck (it's a PowerPoint file: renamed .pptx, it can be read).",
                "ERROR: misnamed.odp couldn't be saved as PowerPoint: it isn't an OpenDocument "
                "presentation (it's a PowerPoint file: renamed .pptx, it can be read).")) \
        and os.path.exists(place(bad, "remediated", "clean.pptx")) \
        and not any(n.endswith(".pptx") and n != "clean.pptx" for n in os.listdir(bad)) \
        and not any(n.endswith(".pptx") for n in os.listdir(os.path.dirname(kept(bad, "x")))), \
        result.stderr[-900:]

    alone = folder_of("alone", "talk.odp")
    result = run(alone, LIBREOFFICE=missing)
    yield "with no LibreOffice, a folder of decks to save stops, saying how to save one by hand", \
        result.returncode != 0 and "1 deck(s) here are read once they're saved as PowerPoint " \
        "(talk.odp), which LibreOffice does, and LIBREOFFICE names %s, which isn't a program " \
        "here" % missing in result.stderr \
        and "File > Save As, PowerPoint 2007-365" in result.stderr \
        and "Nothing was converted." in result.stderr and "left out" not in result.stderr \
        and not os.path.exists(kept(alone, "talk.pptx")), result.stderr[-500:]
    clean_deck(place(alone, "clean.pptx"))
    result = run(alone, LIBREOFFICE=missing)
    yield "beside a PowerPoint deck, it's left out with a warning, and the deck is read", \
        result.returncode == 0 and "They're left out." in result.stderr \
        and os.path.exists(place(alone, "remediated", "clean.pptx")) \
        and not os.path.exists(place(alone, "remediated", "talk.pptx")), \
        result.stderr[-500:]
    os.remove(place(alone, "clean.pptx"))
    result = run(alone, LIBREOFFICE="soffice", PATH=tools + os.pathsep + os.environ["PATH"])
    yield "LIBREOFFICE can name a command on the path", result.returncode == 0 \
        and os.path.exists(kept(alone, "talk.pptx")), result.stderr[-400:]

    clash = folder_of("clash", "a.odp", "a.ppt", "clean.pptx")
    result = run(clash)
    yield "two decks that would each be saved under one name are neither saved", \
        result.returncode == 0 and "WARNING: a.odp and a.ppt would each be saved as a.pptx, " \
        "so none is" in result.stderr and not os.path.exists(kept(clash, "a.pptx")), \
        result.stderr[-500:]
    os.remove(place(clash, "clean.pptx"))
    result = run(clash)
    yield "and with nothing else to read, the run stops", \
        result.returncode != 0 and "No deck here can be read, as the lines above say." \
        in result.stderr, result.stderr[-300:]

    blocked = folder_of("blocked", "folder.odp", "linked.odp", "clean.pptx")
    os.makedirs(place(blocked, "folder.pptx"))
    # A link to nothing in the decks' own folder: one leading out of it
    # stops the run before any deck is looked at (projectpaths.outside_links).
    os.symlink("nowhere.pptx", place(blocked, "linked.pptx"))
    result = run(blocked)
    yield "a folder or a link to nothing at a deck's PowerPoint name keeps it from being " \
        "saved, said so", result.returncode == 0 and all(
            "WARNING: %s.odp isn't saved as PowerPoint: %s.pptx is here already, and isn't a " \
            "file" % (n, n) in result.stderr for n in ("folder", "linked")) \
        and os.path.isdir(place(blocked, "folder.pptx")), result.stderr[-600:]

    looked = folder_of("looked", "template.odp", "clean.pptx")
    clean_deck(laidout.projectpaths.of(looked).top("template.pptx"))
    with open(place(looked, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  remediated:\n    format: source\n    slides:\n"
                 "      reference_doc: template.pptx\n")
    result = run(looked)
    yield "the decks' reference document, at the project's top, doesn't keep a deck of its " \
        "name from being saved among the sources", \
        result.returncode == 0 and "template.odp as template.pptx" in result.stderr \
        and "NOTE: template.odp isn't read" not in result.stderr \
        and os.path.isfile(kept(looked, "template.pptx")), \
        result.stderr[:500]

    archive = place(work, "archived")
    project(archive)
    odp_file(place(work, "one.odp"))
    upstream(archive, "decks.zip")
    with zipfile.ZipFile(os.path.join(archive, "upstream", "decks.zip"), "w") as zf:
        zf.write(place(work, "one.odp"), "one.odp")
    result = run(archive)
    yield "an archive's decks in other formats are unpacked, then saved as PowerPoint", \
        result.returncode == 0 and "upstream/decks.zip unpacked into" in result.stderr \
        and "Saved 1 deck(s) as PowerPoint through LibreOffice, into output/work/parts/slides/ " \
        "(one.odp as one.pptx)" in result.stderr \
        and os.path.exists(kept(archive, "one.pptx")), result.stderr[-600:]

    decksave_timeout, decksave.TIMEOUT = decksave.TIMEOUT, 1
    hung = folder_of("hung", "slow.odp")
    pid_file = log + ".pid"
    try:
        saved_env = dict(os.environ)
        os.environ.update(FAKE_SOFFICE_LOG=log, FAKE_SOFFICE_DECK=answer, FAKE_SOFFICE_MODE="hang")
        started = time.monotonic()
        try:
            decksave.save([fake], place(hung, "slow.odp"), place(hung, "slow.pptx"))
            why = None
        except decksave.SaveError as exc:
            why = str(exc)
        took = time.monotonic() - started
    finally:
        os.environ.clear()
        os.environ.update(saved_env)
        decksave.TIMEOUT = decksave_timeout
    with open(pid_file) as fh:
        child = int(fh.read())
    gone = False
    for _ in range(40):
        try:
            with open("/proc/%d/stat" % child) as fh:
                gone = fh.read().split(")")[-1].split()[0] == "Z"
        except OSError:
            gone = True
        if gone:
            break
        time.sleep(0.05)
    yield "a save that takes too long stops LibreOffice and what it started, at once", \
        why == "LibreOffice took more than 1 seconds" and gone and took < 15 \
        and not os.path.exists(place(hung, "slow.pptx")), (why, child, gone, took)

    if pandoc_ok():
        book = place(work, "book")
        project(book, "book")
        with open(place(book, "one.md"), "w") as fh:
            fh.write("---\ntitle: One\n---\n\n# One\n\nText.\n")
        odp_file(place(book, "talk.odp"))
        asked = len(calls())
        result = run(book, "--check-only")
        yield "in a book's folder, a deck in another format is left out, and isn't saved", \
            "NOTE: 1 deck(s) in other formats here are left out (talk.odp): a deck isn't a " \
            "page of a book" in result.stderr and not os.path.exists(
                place(book, "talk.pptx")) and len(calls()) == asked, result.stderr[-500:]
        markdown = place(work, "markdown")
        project(markdown, "book")
        with open(place(markdown, "lecture.md"), "w") as fh:
            fh.write("---\ntitle: A Lecture\n---\n\n## One\n\nText.\n")
        odp_file(place(markdown, "lecture.odp"))
        with open(place(markdown, "project.yaml"), "w") as fh:
            fh.write("project:\n  kind: slides\n  title: Lectures\n  identifier: org.example.l\n")
        result = run(markdown, "--check-only")
        yield "beside decks written in Markdown, one in another format is left out, and they're " \
            "read", result.returncode == 0 and "NOTE: 1 deck(s) in other formats here are left " \
            "out (lecture.odp): the part book's slides are its decks written in Markdown" \
            in result.stderr and len(calls()) == asked \
            and not os.path.exists(place(markdown, "lecture.pptx")), result.stderr[-600:]

    # util/swap-in-pptx.py: the PowerPoint file a run saved made the deck.
    swap = folder_of("swap", "talk.odp")
    tool = os.path.join(ROOT, "util", "swap-in-pptx.py")

    def swapping(*flags, where=swap):
        return subprocess.run(["python3", tool, *flags], cwd=where, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL)

    original = place(swap, "talk.odp")
    stored = os.path.join(swap, "upstream", "slides")
    result = swapping("talk.odp")
    yield "swap-in-pptx.py stops on a deck no run has saved yet, changing nothing", \
        result.returncode == 1 and "no run has saved it as PowerPoint yet" in result.stdout \
        and os.path.isfile(original) and not os.path.exists(stored), result.stdout[-500:]
    result = run(swap)
    asked = len(calls())
    result = swapping("--dry-run", "talk.odp")
    yield "with --dry-run it says what it would do, and does nothing", \
        result.returncode == 0 and "talk.odp: output/work/parts/slides/talk.pptx copied to " \
        "src/slides/talk.pptx, and talk.odp moved to upstream/slides/talk.odp." in result.stdout \
        and os.path.isfile(original) and not os.path.exists(place(swap, "talk.pptx")), \
        result.stdout[-500:]
    with open(original, "rb") as fh:
        before = fh.read()
    with open(kept(swap, "talk.pptx"), "rb") as fh:
        saved = fh.read()
    result = swapping("talk.odp")
    with open(place(swap, "talk.pptx"), "rb") as fh:
        swapped = fh.read()
    with open(os.path.join(stored, "talk.odp"), "rb") as fh:
        moved = fh.read()
    with open(os.path.join(stored, "replaced-decks.csv"), encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    yield "it copies the run's PowerPoint file into the sources and moves the original to " \
        "upstream/<part>/, recording both by hash", result.returncode == 0 \
        and swapped == saved and moved == before and not os.path.exists(original) \
        and len(rows) == 1 and rows[0]["deck"] == "talk.odp" and rows[0]["now"] == "talk.pptx" \
        and rows[0]["sha256"] == hashlib.sha256(before).hexdigest() \
        and rows[0]["now_sha256"] == hashlib.sha256(saved).hexdigest() \
        and rows[0]["from"] == "output/work/parts/slides/talk.pptx", result.stdout[-500:]
    result = run(swap)
    yield "and a run then reads that PowerPoint file as the deck, LibreOffice not asked", \
        result.returncode == 0 and len(calls()) == asked and "deck(s) here are read as the " \
        "PowerPoint file" not in result.stderr and "Saved 1 deck" not in result.stderr \
        and os.path.exists(place(swap, "remediated", "talk.pptx")), result.stderr[-600:]
    odp_file(original)
    result = swapping("talk.odp")
    yield "a deck whose PowerPoint file is among the sources already is left alone", \
        result.returncode == 1 and "src/slides/talk.pptx is there already" in result.stdout \
        and os.path.isfile(original), result.stdout[-500:]
    os.remove(place(swap, "talk.pptx"))
    result = swapping("talk.odp")
    yield "and so is one whose original is in upstream/<part>/ already, which is never replaced", \
        result.returncode == 1 and "upstream/slides/talk.odp is there already" in result.stdout, \
        result.stdout[-500:]
    os.remove(original)
    second = place(swap, "second.odp")
    odp_file(second)
    run(swap)
    with zipfile.ZipFile(second, "a") as zf:
        zf.writestr("changed.txt", "a change")
    result = swapping("second.odp")
    yield "one changed since a run saved it isn't swapped, since the saved file is out of date", \
        result.returncode == 1 and "the original has changed since a run saved it" \
        in result.stdout and os.path.isfile(second), result.stdout[-500:]
    mine = place(work, "mine.pptx")
    clean_deck(mine)
    result = swapping("second.odp", "--from", mine)
    yield "--from takes a PowerPoint file of one's own, and says to check rows keyed by number", \
        result.returncode == 0 and os.path.isfile(place(swap, "second.pptx")) \
        and os.path.isfile(os.path.join(stored, "second.odp")) \
        and "check the sidecars' rows that name a slide or a shape by its number" \
        in result.stdout, result.stdout[-500:]
    third = place(swap, "third.odp")
    odp_file(third)
    notdeck = place(work, "not-a-deck.pptx")
    with open(notdeck, "w") as fh:
        fh.write("text")
    result = swapping("third.odp", "--from", notdeck)
    yield "a --from file that isn't a PowerPoint file is refused", result.returncode == 1 \
        and "isn't a PowerPoint file" in result.stdout and os.path.isfile(third), \
        result.stdout[-500:]
    linked = place(swap, "linked.odp")
    os.symlink(third, linked)
    result = swapping("linked.odp", "--from", mine)
    yield "nor is a deck that's a link", result.returncode == 1 and "is a link" \
        in result.stdout, result.stdout[-500:]
    os.remove(linked)
    other = folder_of("swap-other", "talk.odp")
    run(other)
    os.makedirs(os.path.join(other, "upstream", "slides"))
    with open(os.path.join(other, "upstream", "slides", "page.html"), "w") as fh:
        fh.write("<p>an upstream folder</p>")
    result = swapping("talk.odp", where=other)
    yield "an upstream/<part>/ that isn't this tool's is left alone", result.returncode == 1 \
        and "without this tool's record" in result.stdout \
        and os.path.isfile(place(other, "talk.odp")), result.stdout[-500:]
    named = folder_of("swap-named", "talk.odp")
    run(named)
    with open(place(named, "project.yaml"), "w", encoding="utf-8") as fh:
        fh.write("project:\n  identifier: org.example.named\n  title: Named\n  parts:\n"
                 "    slides:\n      kind: slides\n      from: upstream/slides/decks.zip\n")
    result = swapping("talk.odp", where=named)
    yield "and so is one a part's from names", result.returncode == 1 \
        and "a part's from names upstream/slides/decks.zip" in result.stdout, \
        result.stdout[-500:]

    # What decksave.py finds for itself.
    plain = place(work, "plan")
    os.makedirs(plain)
    for name in ("b.ODP", "C.odp", "c.PPTX", "d.ppt", ".~lock.d.ppt#", "~$e.ppt", "notes.txt"):
        with open(place(plain, name), "wb") as fh:
            fh.write(b"x")
    found = decksave.plan(plain)
    yield "the plan: the decks to save and their names, a PowerPoint file in any case taken " \
        "as one's own, and the lock files left alone", \
        found.to_save == [("b.ODP", "b.pptx"), ("d.ppt", "d.pptx")] \
        and found.in_place == [("C.odp", "c.PPTX")] and found.clashes == {} \
        and found.blocked == [] and found.looks == [], vars(found)
    ole = place(work, "ole.pptx")
    frame = ('<p:graphicFrame>%s<p:xfrm><a:off x="0" y="0"/><a:ext cx="9" cy="9"/></p:xfrm>'
             '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/presentationml/'
             '2006/ole">%%s</a:graphicData></a:graphic></p:graphicFrame>'
             % nv("graphicFrame", 5, "Object 5"))
    deck(ole, [{"shapes": [
        title(2, "Objects"),
        frame % '<p:oleObj r:id="rId9" spid=""><p:embed/></p:oleObj>',
        frame % '<p:oleObj r:id="rId9"/>',
        frame % ('<p:oleObj r:id="rId9"><p:embed/><p:pic>%s<p:blipFill/><p:spPr/></p:pic>'
                 '</p:oleObj>' % nv("pic", 6, "Picture 6")),
        alternate(frame % '<p:oleObj r:id="rId9" spid=""><p:embed/></p:oleObj>',
                  frame % ('<p:oleObj r:id="rId9"><p:embed/><p:pic>%s<p:blipFill/><p:spPr/>'
                           '</p:pic></p:oleObj>' % nv("pic", 7, "Picture 7")))]}])
    yield "embedded objects with no picture are counted, PowerPoint's Choice of one with its " \
        "picture in the Fallback not among them", decksave.objects_without_pictures(ole) == 2, \
        decksave.objects_without_pictures(ole)


def case_other_formats_libreoffice(work):
    """A deck in ODP saved as PowerPoint by LibreOffice itself: the ODP made
    by LibreOffice from a deck Pandoc writes, as an ODP made in LibreOffice
    Impress is, then read. Skips without LibreOffice or Pandoc."""
    import decksave
    import pptxsource
    if decksave.libreoffice() is None:
        print("  skip  LibreOffice not found; saving a deck as PowerPoint needs it")
        return
    if not pandoc_ok():
        return
    folder = project(os.path.join(work, "decks"))
    made = os.path.join(work, "made")
    os.makedirs(made)
    source = os.path.join(made, "talk.md")
    with open(source, "w") as fh:
        fh.write("---\ntitle: A Saved Talk\nsubtitle: For the suite\n---\n\n## Second Slide\n\n"
                 "- One point\n- Another point\n\n::: notes\nA note.\n:::\n")
    subprocess.run(["pandoc", source, "-o", os.path.join(made, "talk.pptx")], check=True)
    profile = tempfile.mkdtemp(prefix="profile-", dir=work)
    subprocess.run(decksave.libreoffice() + [
        "--headless", "--norestore", "-env:UserInstallation=file://" + profile,
        "--convert-to", "odp", "--outdir", laidout.projectpaths.of(folder).sources(),
        os.path.join(made, "talk.pptx")],
        capture_output=True, check=True)
    # In the sandbox where there's one here, as a run has it.
    import sandbox
    inside = sandbox.available()[0] is not None
    result = subprocess.run(["python3", os.path.join(BIN, "convert.py"), "--quiet"]
                            + ([] if inside else ["--no-sandbox"]), cwd=folder,
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
    saved = os.path.join(folder, "output", "work", "parts", "slides", "talk.pptx")
    yield "LibreOffice saves the ODP as PowerPoint into the part's work folder%s, and the run " \
        "reads and copies it" % (", in the sandbox" if inside else ""), \
        result.returncode == 0 and os.path.exists(saved) \
        and os.path.exists(place(folder, "remediated", "talk.pptx")), result.stderr[-600:]
    doc, record = pptxsource.read(saved, work, work)
    meta = doc["meta"]
    yield "its title slide is the deck's title and subtitle", \
        inline_text(meta.get("title", {}).get("c", [])) == "A Saved Talk" \
        and inline_text(meta.get("subtitle", {}).get("c", [])) == "For the suite", sorted(meta)
    lists = [b for b in doc["blocks"] if b["t"] == "BulletList"]
    notes = [b for b in doc["blocks"] if b["t"] == "Div" and "notes" in b["c"][0][1]]
    yield "and its list and notes are read", len(lists) == 1 and len(lists[0]["c"]) == 2 \
        and len(notes) == 1, [b["t"] for b in doc["blocks"]]
    # Under Landlock, where bubblewrap isn't here or works: LibreOffice
    # makes its socket in /tmp, which a run gives it alone, and reads what
    # Debian keeps of it in /var/spool/libreoffice.
    if sandbox.landlock_version():
        odp = os.path.join(laidout.projectpaths.of(folder).sources(), "talk.odp")
        target = os.path.join(folder, "output", "work", "landlock-talk.pptx")
        temporary = os.path.join(folder, "output", "work", "tmp")
        os.makedirs(temporary, exist_ok=True)
        saving = ("import sys; sys.path.insert(0, sys.argv[1]); import decksave; "
                  "decksave.save(decksave.libreoffice(), sys.argv[2], sys.argv[3])")
        inside_env = dict(sandbox.environment(folder, "landlock"), TMPDIR=temporary)
        shown, _ = sandbox.shown(folder, inside_env)
        code = sandbox.run("landlock", [sys.executable, "-c", saving, os.path.join(ROOT, "lib"),
                                        odp, target], folder, inside_env, shown,
                           sandbox.LIBREOFFICE_SOCKETS)
        yield "under Landlock, LibreOffice saves it too, with /tmp for its socket alone", \
            code == 0 and os.path.exists(target), code
    else:
        print("  skip  no Landlock here, so LibreOffice isn't tried under it")


def case_blank_rows(work):
    """A table's blank rows at the top (pptxparse.Table.blank_rows), as
    OpenStax's statistics decks have one under a checked Header Row, with
    the numbers below it: counted, reported, guessed without, left out of
    the page, and deleted from the copy once table-headers.csv decides the
    table, whose value is then the headers of the rows left."""
    import pptxsource
    a14 = ('<a14:m xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main"><m:oMath '
           'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r>'
           '<m:t>x</m:t></m:r></m:oMath></a14:m>')
    formula = ('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p>%s</a:p></a:txBody><a:tcPr/>'
               '</a:tc>' % a14)
    filled = ('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p/></a:txBody><a:tcPr><a:blipFill>'
              '<a:blip r:embed="rId2"/></a:blipFill></a:tcPr></a:tc>')
    # A color and a border of the cell's own, as a deck LibreOffice saved
    # has its table style's band in each cell: its look, not something in it.
    colored = ('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p/></a:txBody><a:tcPr><a:lnB w="12700">'
               '<a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:lnB><a:solidFill>'
               '<a:srgbClr val="1F4E79"/></a:solidFill></a:tcPr></a:tc>')
    spaced = ('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>&#160;</a:t></a:r></a:p>'
              '</a:txBody><a:tcPr/></a:tc>')
    numbers = [[None, None, None], ["97", "62", "73"], ["74", "66", "93"]]
    blank = cell(None)
    box = (457200, 1600200, 6000000, 1112520)

    def at(shapes, slide_title, images=None):
        return {"shapes": [title(2, slide_title, box=TITLE_BOX)] + shapes,
                "images": images or {}}
    path = deck(os.path.join(work, "blank.pptx"), [
        at([table(4, numbers, box, first_row=True)], "Numbers"),
        at([table(4, [[None, None], ["Year", "Sales"], ["2024", "10"], ["2025", "12"]], box,
                  first_row=True)], "Labels Below"),
        at([table(4, [[None, None], ["", " "], ["1", "2"], ["3", "4"]], box, first_row=True)],
           "Two Blank Rows"),
        at([table(4, [[None, None], [None, "x"], ["1", "2"]], box, first_row=True,
                  cells={0: [cell(None, attrs=' rowSpan="2"'), cell(None)],
                         1: [cell(None, attrs=' vMerge="1"'), cell("x")]})], "Merged Down"),
        at([table(4, [[None, None]], box, first_row=True),
            table(5, [[None, None], [None, None]], (457200, 3000000, 6000000, 741680),
                  first_row=True)], "Nothing Else"),
        at([table(4, [[None, None], ["1", "2"]], box, first_row=True,
                  cells={0: [formula, cell(None)]}),
            table(5, [[None, None], ["1", "2"]], (457200, 3000000, 6000000, 741680),
                  first_row=True, cells={0: [filled, cell(None)]}),
            table(6, [[None, None], ["3", "4"]], (457200, 4000000, 6000000, 741680),
                  first_row=True, cells={0: [colored, cell(None)]})], "Something in It",
           {"rId2": RED}),
        at([table(4, numbers, box).replace("97", "99")], "Not Checked"),
        at([alternate(table(4, numbers, box, first_row=True).replace("97", "94")
                      .replace('h="370840"', 'h="0"'),
                      table(4, numbers, box, first_row=True).replace("97", "94"))],
           "Both Branches"),
        at([table(4, numbers, box, first_row=True).replace("97", "98")], "Undecided"),
        at([alternate(table(4, numbers, box, first_row=True).replace("97", "96"),
                      pic(4, "rId2", box, "A table")),
            table(5, numbers, (457200, 3000000, 6000000, 1112520),
                  first_row=True).replace("97", "95")], "A Picture's Fallback", {"rId2": RED}),
        at([alternate(table(4, numbers, box, first_row=True).replace("97", "93"),
                      table(4, [["a", "b", "c"]] + numbers[1:], box,
                            first_row=True).replace("97", "93"))], "Branches Unlike"),
        # Two tables the census guesses otherwise with the blank row, or
        # with Header Row read as marking the first row after it.
        at([table(4, [[None, None], ["Apples", "Red fruit"], ["Bananas", "Yellow fruit"]], box,
                  first_row=True)], "Words Below"),
        at([table(4, [[None, None], ["97", "62"], ["Week one.", None], ["74", "66"],
                      ["80", "70"]], box, first_row=True,
                  cells={2: [cell("Week one.", attrs=' gridSpan="2"'),
                             cell(None, attrs=' hMerge="1"')]})], "A Band Partway"),
        # A Choice over a blank row whose Fallback has something in it, as
        # the parser reads a row; and one whose Fallback's row is a no-break
        # space alone, which is blank.
        at([alternate(table(4, numbers, box, first_row=True).replace("97", "92"),
                      table(4, numbers, box, first_row=True, cells={0: [filled, blank, blank]})
                      .replace("97", "92"))], "Fallback Picture", {"rId2": RED}),
        at([alternate(table(4, numbers, box, first_row=True).replace("97", "91"),
                      table(4, numbers, box, first_row=True, cells={
                          0: [cell(None, attrs=' rowSpan="2"'), blank, blank],
                          1: [cell(None, attrs=' vMerge="1"'), cell("62"), cell("73")]})
                      .replace("97", "91"))], "Fallback Merged Down"),
        at([alternate(table(4, numbers, box, first_row=True).replace("97", "90"),
                      table(4, numbers, box, first_row=True, cells={0: [formula, blank, blank]})
                      .replace("97", "90"))], "Fallback Equation"),
        at([alternate(table(4, numbers, box, first_row=True).replace("97", "89"),
                      table(4, numbers, box, first_row=True, cells={0: [spaced, blank, blank]})
                      .replace("97", "89"))], "Fallback No-Break Space"),
        at([alternate(table(4, numbers, box, first_row=True).replace("97", "88"),
                      table(4, [[None, None, None]], box, first_row=True))], "Fallback Short")])
    d = pptxparse.read(path)

    def tables(slide):
        return [s.table for s in d.slides[slide - 1].all_shapes() if s.table is not None]
    counted = [[t.blank_rows for t in tables(n)] for n in range(1, 12)]
    yield "the blank rows at the top are counted, a row's own color and border among them, not " \
        "a row merged into the next, nor all a table's, nor a row holding an equation or a picture", \
        counted == [[1], [1], [2], [0], [0, 0], [0, 0, 1], [1], [1], [1], [1, 1], [1]], counted
    found = pptxcheck.check(d, "blank.pptx")
    blank = [(f.where.split(",")[0], f.detail) for f in found
             if f.check == "pptx-table-header-row-blank"]
    yield "a Header Row checked over blank rows is reported, a table without one as before", \
        blank == [("slide 1", "3 by 3 table"), ("slide 2", "4 by 2 table"),
                  ("slide 3", "4 by 2 table, its first 2 rows blank"), ("slide 6", "2 by 2 table"),
                  ("slide 8", "3 by 3 table"),
                  ("slide 9", "3 by 3 table"), ("slide 10", "3 by 3 table"),
                  ("slide 10", "3 by 3 table"), ("slide 11", "3 by 3 table"),
                  ("slide 12", "3 by 2 table"), ("slide 13", "5 by 2 table")] \
        + [("slide %d" % n, "3 by 3 table") for n in range(14, 19)] \
        and [f.where.split(",")[0] for f in found if f.check == "pptx-table-no-header"] \
        == ["slide 7"], blank
    folder = os.path.join(work, "run")
    os.makedirs(folder)
    shutil.copy(path, folder)
    paths = {"table_headers": os.path.join(folder, "table-headers.csv"),
             "image_alt": os.path.join(folder, "image-alt.csv"),
             "slide_titles": os.path.join(folder, "slide-titles.csv")}
    reports = {k: os.path.join(folder, v) for k, v in (
        ("image_alt_missing", "image-alt-missing.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"),
        ("output_check", "output-check.csv"))}
    said = []
    deckrun.run(folder, ["blank.pptx"], [], paths, reports, check_only=True, say=said.append)
    rows = {r[5]: (r[1], r[7]) for r in rows_of(reports["table_headers_new"])}
    yield "each is in table-headers-new.csv, its guess and preview without its blank rows", \
        rows.get("blank.pptx slide 1") == ("none", "97 | 62 | 73") \
        and rows.get("blank.pptx slide 2") == ("first-row", "Year | Sales") \
        and rows.get("blank.pptx slide 3") == ("none", "1 | 2") \
        and rows.get("blank.pptx slide 12") == ("first-column", "Apples | Red fruit") \
        and rows.get("blank.pptx slide 13") == ("none", "97 | 62") \
        and "blank.pptx slide 4" not in rows and "blank.pptx slide 7" in rows \
        and any("or one marked over a blank row" in line for line in said), (rows, said[-6:])
    keys = {n: [t.key() for t in tables(n)] for n in range(1, 19)}
    decided = {keys[1][0]: "none", keys[2][0]: "first-row", keys[3][0]: "none",
               keys[4][0]: "none", keys[7][0]: "first-row", keys[8][0]: "none",
               keys[10][0]: "none", keys[11][0]: "none"}
    decided.update({keys[n][0]: "none" for n in range(14, 19)})
    decided[keys[6][2]] = "none"
    with open(paths["table_headers"], "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TABLE_COLUMNS] + [[k, v] for k, v in decided.items()])
    said = []
    deckrun.run(folder, ["blank.pptx"], [CopyTarget(folder)], paths, reports, say=said.append)
    out = os.path.join(folder, "copies", "blank.pptx")
    e = pptxparse.read(out)

    def copied(slide):
        return [(t.rows, t.first_row) for s in e.slides[slide - 1].all_shapes()
                for t in [s.table] if t is not None]
    yield "the copy deletes a decided table's blank rows, its value the headers of the rows left", \
        copied(1) == [(numbers[1:], False)] \
        and copied(2) == [([["Year", "Sales"], ["2024", "10"], ["2025", "12"]], True)] \
        and copied(3) == [([["1", "2"], ["3", "4"]], False)] \
        and copied(7) == [([["99", "62", "73"], ["74", "66", "93"]], True)], \
        [copied(n) for n in (1, 2, 3, 7)]
    yield "a row merged into the next isn't deleted, nor an undecided table's", \
        copied(4) == [([["", ""], ["", "x"], ["1", "2"]], False)] \
        and copied(9)[0][0][0] == ["", "", ""] and copied(9)[0][1], (copied(4), copied(9))
    xml = read_part(out, "ppt/slides/slide8.xml")
    yield "a table in Choice and Fallback loses the row in both, each frame as much shorter " \
        "as the Fallback's row says, the Choice's saying 0", \
        xml.count("<a:tr ") == 4 and xml.count('cy="%d"' % (1112520 - 370840)) == 2, xml.count(
            "<a:tr ")
    unlike = [read_part(out, "ppt/slides/slide%d.xml" % n) for n in (11, 14, 15, 16, 18)]
    yield "a Fallback with something in its blank rows, as the parser reads a row (text, a " \
        "picture, a cell merged down, an equation), or no row after them, leaves the table as it is", \
        [(x.count("<a:tr "), x.count('firstRow="1"')) for x in unlike] \
        == [(6, 2), (6, 2), (6, 2), (6, 2), (4, 2)], \
        [(x.count("<a:tr "), x.count('firstRow="1"')) for x in unlike]
    refused = [line for line in said if "is left as it is in the copy, its table-headers.csv row "
               "not written there, since a copy of its frame, its Choice or its Fallback, has" in line
               and "the page leaves its blank rows at the top out, and has the row's headers" in line]
    yield "and the run says why each is left so, and what the page does", \
        len(refused) == 5 and sum("has something in those rows" in line for line in refused) == 4 \
        and any("slide 18's table Table 4" in line and "has no row after them" in line
                for line in refused), said[-12:]
    xml = read_part(out, "ppt/slides/slide6.xml")
    yield "a row of a color and a border of its own is deleted, its look with it", \
        copied(6)[2] == ([["3", "4"]], False) and "1F4E79" not in xml, (copied(6), "1F4E79" in xml)
    xml = read_part(out, "ppt/slides/slide17.xml")
    yield "a no-break space alone is blank in the Fallback too, its row deleted from both", \
        xml.count("<a:tr ") == 4 and 'firstRow="1"' not in xml, xml.count("<a:tr ")
    xml = read_part(out, "ppt/slides/slide10.xml")
    yield "a Fallback that's a picture leaves the next table alone, its Header Row and its row", \
        xml.count("<a:tr ") == 5 and xml.count('firstRow="1"') == 1 \
        and xml.index('firstRow="1"') > xml.index("</mc:AlternateContent>"), xml[-1500:]
    yield "the run says how many rows it deleted", \
        any("9 blank row(s) deleted from the top of 8 table(s), which table-headers.csv decides"
            in line for line in said), said[-8:]
    left = sorted((r[0].split(",")[0], r[1]) for r in rows_of(reports["output_check"])
                  if r[1].startswith("pptx-table"))
    yield "and its check counts the copy's tables as decided, the undecided ones left to do", \
        left == sorted(("slide %d" % n, "pptx-table-header-row-blank")
                       for n in (9, 10, 11, 12, 13, 14, 15, 16, 18)), left
    # Two decks, a table in each the content of another's once its blank
    # row is gone, and two tables whose id repeats on a slide.
    keyed = os.path.join(work, "keys")
    os.makedirs(keyed)
    first, second = [[None, None], ["51", "52"], ["53", "54"]], [[None, None], ["61", "62"],
                                                                ["63", "64"]]
    deck(os.path.join(keyed, "a.pptx"), [at([table(4, first, box, first_row=True)], "A1"),
                                        at([table(4, second, box, first_row=True)], "A2"),
                                        at([table(4, first[1:], box)], "A3"),
                                        at([table(4, [["71", "72"], ["73", "74"]], box),
                                            table(4, [["81", "82"], ["83", "84"]],
                                                  (457200, 3000000, 6000000, 741680))],
                                           "Repeated")])
    deck(os.path.join(keyed, "b.pptx"), [at([table(4, first[1:], box)], "B1"),
                                        at([table(4, second[1:], box)], "B2")])
    a, b = pptxparse.read(os.path.join(keyed, "a.pptx")), pptxparse.read(os.path.join(keyed,
                                                                                    "b.pptx"))
    key = [[s.table.key() for s in slide.all_shapes() if s.table is not None][0]
           for slide in a.slides + b.slides]
    # key: A1, A2, A3, the first of the two tables whose id repeats, B1, B2.
    paths = {k: os.path.join(keyed, os.path.basename(v)) for k, v in paths.items()}
    reports = {k: os.path.join(keyed, os.path.basename(v)) for k, v in reports.items()}
    with open(paths["table_headers"], "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TABLE_COLUMNS, [key[0], "none"], [key[1], "manual"],
                                  [key[2], "manual"], [key[3], "none"], [key[5], "none"]])
    deckrun.run(keyed, ["a.pptx", "b.pptx"], [CopyTarget(keyed)], paths, reports,
                say=lambda line: None)
    left = sorted((r[3].split("/")[-1], r[0].split(",")[0], r[1])
                  for r in rows_of(reports["output_check"]) if r[1].startswith("pptx-table"))
    yield "a copy's check takes each table's decision from its original, by its slide and " \
        "shape, not from another deck's table or one its content matches, and a shape whose id " \
        "repeats from its key", \
        left == [("a.pptx", "slide 2", "pptx-table-header-row-blank"),
                 ("a.pptx", "slide 3", "pptx-table-no-header"),
                 ("a.pptx", "slide 4", "pptx-table-no-header"),
                 ("b.pptx", "slide 1", "pptx-table-no-header")], left

    def pages(doc):
        """{slide title: [(header rows, body rows)]} of the tables read."""
        found, current = {}, [None]

        def walk(blocks):
            for b in blocks:
                if b["t"] == "Header":
                    current[0] = inline_text(b["c"][2])
                elif b["t"] == "Table":
                    found.setdefault(current[0], []).append(
                        (len(b["c"][3][1]), sum(len(body[3]) for body in b["c"][4])))
                elif b["t"] == "Div":
                    walk(b["c"][1])
        walk(doc["blocks"])
        return found
    read = pages(pptxsource.read(path, work, work)[0])
    yield "the page leaves a table's blank rows out, a Header Row over them marking nothing", \
        [read.get(t) for t in ("Numbers", "Labels Below", "Two Blank Rows", "Not Checked",
                               "Both Branches")] == [[(0, 2)], [(0, 3)], [(0, 2)], [(0, 2)],
                                                     [(0, 2)]], read
    read = pages(pptxsource.read(path, work, work, tables=decided)[0])
    yield "and a decision is the headers of the rows left, as in the copy", \
        [read.get(t) for t in ("Numbers", "Labels Below", "Not Checked")] \
        == [[(0, 2)], [(1, 2)], [(1, 1)]], read


def case_first_column(work):
    """A deck's table decided to have its headers in its first column,
    which its copy marks so (First Column), isn't counted against the copy
    as missing a header row, the run saying once that PowerPoint's checker
    asks for one; one undecided still is, and so is one decided so without
    First Column checked."""
    box = (457200, 1600200, 6000000, 1112520)

    def at(shapes, slide_title):
        return {"shapes": [title(2, slide_title, box=TITLE_BOX)] + shapes, "images": {}}
    path = deck(os.path.join(work, "column.pptx"), [
        at([table(4, [["Apples", "Red fruit"], ["Lemons", "Yellow fruit"]], box)], "Decided"),
        at([table(4, [["Pears", "Green fruit"], ["Plums", "Purple fruit"]], box)], "Undecided"),
        at([table(4, [["Year", "Sales"], ["2025", "12"]], box)], "First Row")])
    d = pptxparse.read(path)
    keys = [[s.table.key() for s in slide.all_shapes() if s.table is not None][0]
            for slide in d.slides]
    paths = {"table_headers": os.path.join(work, "table-headers.csv"),
             "image_alt": os.path.join(work, "image-alt.csv"),
             "slide_titles": os.path.join(work, "slide-titles.csv")}
    reports = {k: os.path.join(work, v) for k, v in (
        ("image_alt_missing", "image-alt-missing.csv"), ("table_headers_new", "t.csv"),
        ("slide_titles_new", "s.csv"), ("slides_check", "check.csv"),
        ("output_check", "output-check.csv"))}
    with open(paths["table_headers"], "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([deckrun.TABLE_COLUMNS, [keys[0], "first-column"],
                                  [keys[2], "first-row"]])
    said = []
    deckrun.run(work, ["column.pptx"], [CopyTarget(work)], paths, reports, say=said.append)
    copy = pptxparse.read(os.path.join(work, "copies", "column.pptx"))
    marked = [(t.first_row, t.first_col) for t in
              (s.table for slide in copy.slides for s in slide.all_shapes() if s.table)]
    left = [r[0].split(",")[0] for r in rows_of(reports["output_check"])
            if r[1] == "pptx-table-no-header"]
    yield "a table decided first-column, First Column checked in its copy, isn't counted as " \
        "missing a header row, nor one decided first-row; one undecided is", \
        marked == [(False, True), (False, False), (True, False)] and left == ["slide 2"], \
        (marked, left)
    noted = [line for line in said if line.startswith("NOTE: 1 table(s) in the copies have "
                                                      "their headers in their first column")]
    yield "and the run says once that PowerPoint's checker asks for a header row", \
        len(noted) == 1 and "lists them as Missing Table Header" in noted[0], said[-6:]
    found = pptxcheck.check(d, "column.pptx", kind="pptx",
                            tables=lambda _slide, _shape: "first-column")
    left = [f.where.split(",")[0] for f in found if f.check == "pptx-table-no-header"]
    yield "a table decided first-column without First Column checked is still counted", \
        left == ["slide 1", "slide 2", "slide 3"], left


def minus_deck(path):
    """A deck whose text, notes, table, and pictures' descriptions write
    minus signs as en dashes, beside a range, a title, an equation, and a
    hidden slide, which keep theirs; one picture on two slides."""
    eq = math("<m:r><m:t>x\u2013\u00b5</m:t></m:r>")
    return deck(path, [
        {"shapes": [title(2, "Demand \u2013 supply"),
                    textbox(5, "TextBox 5", [
                        "Qd = 16 \u2013 2P, and at P = 10 the change is \u20134 units.",
                        "The same: \u20132 here.", "Pages 4\u20136 are a range."], WIDE),
                    shape(6, "TextBox 6", [
                        p(r("A slope of ", b="1"), r("\u20131.5", b="1"), r(" here.")),
                        '<a:p><a:r><a:rPr lang="en-US"/><a:t>Level &#8211;0.5 and 3 &#x2013; 1 = '
                        '2 here.</a:t></a:r></a:p>',
                        p(r("The same: \u20132 here."))], box=LOW),
                    pic(7, "rId2", (457200, 4200000, 900000, 900000),
                        "A line falling from 16 to \u20134 as P rises"),
                    pic(8, "rId3", (1500000, 4200000, 900000, 900000), "A placeholder")],
         "images": {"rId2": RED, "rId3": GREEN}, "notes": "Say \u20135 here."},
        {"shapes": [title(2, "A table"),
                    table(4, [["Change", "Years"], ["\u20133", "1990\u20132000"]],
                          (457200, 1600200, 6000000, 800000), first_row=True),
                    pic(5, "rId2", (457200, 4200000, 900000, 900000), "A placeholder"),
                    in_a14(shape(9, "TextBox 9", [p(r("Then \u20132 and "), eq, r(" = \u20133."))],
                                 box=LOW), 9),
                    group(10, [textbox(11, "TextBox 11", ["\u20138 grouped"],
                                       (0, 0, 2000000, 400000))], (6000000, 4200000, 2000000, 400000))],
         "images": {"rId2": GREEN}},
        {"shapes": [title(2, "Hidden"),
                    textbox(4, "TextBox 4", ["\u20137 hidden"], WIDE)], "hidden": True}])


def case_minus_signs(work):
    """A deck's copy gets the minus signs its page makes of en dashes
    (math.minus_in_text): in its text, its runs' formatting kept, its
    notes, a table's cells, and its pictures' descriptions, its own and
    the image-alt sidecar's, on every slide a picture is on; a range, a
    title, an equation's own text, and a hidden slide as they were; the
    keep sidecar's row keeping one in both; a copy with no page beside it
    given them too; and none with the setting off."""
    if not pandoc_ok():
        return
    folder = place(work, "decks")
    project(folder)
    minus_deck(place(folder, "Minus.pptx"))
    green = rem.image_key(hashlib.sha256(GREEN).hexdigest()) + ".png"
    with open(place(folder, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\n%s,Falls to \u20135 by 2030 from 1990\u20132000 levels\n" % green)
    copy = place(folder, "copy", "Minus.pptx")
    report = place(folder, "math-repaired.csv")

    def build(pages="", copy_setting="", keep=None):
        with open(place(folder, "conversion.yaml"), "w") as fh:
            fh.write("targets:\n" + ("  pages:\n    format: html\n" + pages if pages is not None
                                     else "") + "  copy:\n    format: source\n" + copy_setting)
        keep_path = place(folder, "math-keep.csv")
        if keep:
            with open(keep_path, "w", encoding="utf-8", newline="") as fh:
                csv.writer(fh).writerows([["Kind", "Page", "Before"]] + keep)
        elif os.path.exists(keep_path):
            os.remove(keep_path)
        for old in (report, copy):
            if os.path.exists(old):
                os.remove(old)
        result = convert(folder, "--quick")
        parts = {}
        if os.path.exists(copy):
            with zipfile.ZipFile(copy) as z:
                parts = {n: z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".xml")}
        page_path = place(folder, "pages", "Minus.html")
        page = html.unescape(open(page_path, encoding="utf-8").read()) \
            if pages is not None and os.path.exists(page_path) else ""
        if os.path.exists(page_path):
            os.remove(page_path)
        return result, parts, page, rows_of(report)

    def texts(xml):
        return [html.unescape(t) for t in re.findall(r"<a:t>([^<]*)</a:t>", xml)]

    def descriptions(xml):
        return [html.unescape(d) for d in re.findall(r'descr="([^"]*)"', xml)]

    said, parts, page, rows = build()
    one, two = parts.get("ppt/slides/slide1.xml", ""), parts.get("ppt/slides/slide2.xml", "")
    words = " ".join(re.sub(r"<[^>]+>", " ", page.split("<body")[-1]).split())
    yield "the copy's text has the page's minus signs, a range and the title as written", \
        said.returncode == 0 and texts(one)[:4] == [
            "Demand \u2013 supply", "Qd = 16 \u2212 2P, and at P = 10 the change is \u22124 units.",
            "The same: \u22122 here.", "Pages 4\u20136 are a range."] \
        and "Qd = 16 \u2212 2P, and at P = 10 the change is \u22124 units." in words \
        and "Demand \u2013 supply" in words, (texts(one), said.stderr[-500:])
    yield "two paragraphs of one text each get theirs, and a bold run's sign is made in it, " \
        "its formatting kept", \
        texts(one).count("The same: \u22122 here.") == 2 \
        and '<a:rPr lang="en-US" b="1"></a:rPr><a:t>\u22121.5</a:t>' in one, texts(one)
    yield "an en dash written as a character reference is made one too", \
        "<a:t>Level \u22120.5 and 3 \u2212 1 = 2 here.</a:t>" in one, texts(one)
    yield "a picture's description gets its signs, its own and the image-alt sidecar's, on " \
        "each slide the picture is on, a range in it as written, as the page's alt text has them", \
        descriptions(one) == ["A line falling from 16 to \u22124 as P rises",
                              "Falls to \u22125 by 2030 from 1990\u20132000 levels"] \
        and descriptions(two) == ["Falls to \u22125 by 2030 from 1990\u20132000 levels"] \
        and 'alt="A line falling from 16 to \u22124 as P rises"' in page, \
        (descriptions(one), descriptions(two))
    yield "the notes and a table's cell get theirs, a range in the table as written", \
        texts(parts.get("ppt/notesSlides/notesSlide1.xml", "")) == ["Say \u22125 here."] \
        and "\u22123" in texts(two) and "1990\u20132000" in texts(two), texts(two)
    yield "a paragraph holding an equation gets the signs in its text, the equation's own " \
        "text not counted among its en dashes, and a group's text box its sign", \
        "Then \u22122 and " in texts(two) and " = \u22123." in texts(two) \
        and "\u22128 grouped" in texts(two), texts(two)
    yield "a hidden slide is left as it is", \
        texts(parts.get("ppt/slides/slide3.xml", ""))[-1:] == ["\u20137 hidden"], \
        texts(parts.get("ppt/slides/slide3.xml", ""))
    told = said.stdout + said.stderr
    yield "the run says how many it made, and that none was left", \
        "copy: 15 en dash(es) in text and pictures' descriptions made a minus sign" in told \
        and "not written into its copy" not in told, told[-800:]

    def minus_rows(found):
        return sorted(tuple(r) for r in found if r[0] == "minus")
    _, alone_parts, _, page_rows = build(copy_setting="    math:\n      minus_in_text: false\n")
    extra = sorted(set(minus_rows(rows)) - set(minus_rows(page_rows)))
    yield "math-repaired.csv has a row of kind minus for each stretch, once, the page's and " \
        "the copy's alike", \
        minus_rows(page_rows) and set(minus_rows(page_rows)) <= set(minus_rows(rows)) \
        and len(rows) == len({tuple(r[:3]) for r in rows}) \
        and not [t for t in texts(alone_parts.get("ppt/slides/slide1.xml", "")) if "\u2212" in t], \
        (rows, page_rows)
    yield "where the page makes an equation of the text around a sign, the copy, which makes " \
        "none, gives the text its sign, and its row", \
        extra == [("minus", "Minus", "$x-\u03bc$ = \u20133.", "$x-\u03bc$ = \u22123.")], extra
    only, only_parts, _, only_rows = build(pages=None)
    yield "a copy with no page beside it gets them too, and math-repaired.csv its rows", \
        only.returncode == 0 and texts(only_parts.get("ppt/slides/slide1.xml", "")) == texts(one) \
        and minus_rows(only_rows) == minus_rows(rows) \
        and "or an en dash in text made a minus sign; math.repair_equations and " \
        "math.minus_in_text turn them off" in only.stdout + only.stderr, \
        (only_rows, only.stderr[-600:])
    alone_said, alone_kept, _, _ = build(pages=None, keep=[["minus", "Minus", "\u20131.5"],
                                                           ["minus", "Minus", "\u201399"]])
    alone_told = alone_said.stdout + alone_said.stderr
    yield "a copy with no page beside it keeps a row's stretch too, and a row that keeps " \
        "nothing is warned about", \
        '<a:rPr lang="en-US" b="1"></a:rPr><a:t>\u20131.5</a:t>' \
        in alone_kept.get("ppt/slides/slide1.xml", "") \
        and "1 row(s) of math-keep.csv kept nothing" in alone_told \
        and "  minus,Minus,\u201399" in alone_told and "  minus,Minus,\u20131.5" not in alone_told, \
        alone_told[-800:]
    kept_said, kept_parts, kept_page, _ = build(keep=[["minus", "Minus", "\u20131.5"]])
    kept_one = kept_parts.get("ppt/slides/slide1.xml", "")
    yield "a row of math-keep.csv keeps its stretch as written in the copy and on the page, " \
        "and only that", \
        '<a:rPr lang="en-US" b="1"></a:rPr><a:t>\u20131.5</a:t>' in kept_one \
        and "A slope of \u20131.5 here." in " ".join(re.sub(r"<[^>]+>", " ", kept_page).split()) \
        and texts(kept_one).count("The same: \u22122 here.") == 2 \
        and "kept nothing" not in kept_said.stdout + kept_said.stderr, \
        (texts(kept_one), kept_said.stderr[-400:])
    off_said, off_parts, off_page, _ = build(
        pages="    math:\n      minus_in_text: false\n",
        copy_setting="    math:\n      minus_in_text: false\n")
    yield "with math.minus_in_text off, the copy and the page keep their en dashes", \
        off_said.returncode == 0 and off_parts \
        and not any("\u2212" in t for xml in off_parts.values()
                    for t in texts(xml) + descriptions(xml)) \
        and "\u2212" not in re.sub(r"<math.*?</math>", "", off_page.split("<body")[-1],
                                   flags=re.S), off_said.stderr[-400:]
    # A deck whose only en dash is in the alt text the sidecar gives it.
    given = place(work, "given")
    project(given)
    deck(place(given, "Given.pptx"), [
        {"shapes": [title(2, "Given"), pic(5, "rId2", (457200, 4200000, 900000, 900000),
                                            "A placeholder")], "images": {"rId2": BLUE}}])
    blue = rem.image_key(hashlib.sha256(BLUE).hexdigest()) + ".png"
    with open(place(given, "image-alt.csv"), "w", encoding="utf-8") as fh:
        fh.write("Image,Alt\n%s,A dip to \u20132 percent\n" % blue)
    with open(place(given, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  copy:\n    format: source\n")
    gave = convert(given, "--quick")
    given_slide = read_part(place(given, "copy", "Given.pptx"), "ppt/slides/slide1.xml") \
        if gave.returncode == 0 else ""
    yield "a deck whose only en dash is in the alt text the sidecar gives it gets its sign", \
        descriptions(given_slide) == ["A dip to \u22122 percent"], gave.stderr[-400:]
    # The copy's edits, each on its own.
    part = ('<p:sld><a:p><a:r><a:t>a \u2013 b &#8211;2</a:t></a:r><mc:AlternateContent><a:r>'
            '<a:t>\u20131</a:t></a:r></mc:AlternateContent><a:fld id="f"><a:t>\u20135</a:t>'
            '</a:fld></a:p><a:p/><a:p><a:r><a:rPr/><a:t>x\u2013y</a:t></a:r></a:p></p:sld>')
    edited, made, left = rem.set_minus_signs(part, {0: ([2, 3], 3), 2: ([1], 2)}, 3)
    yield "a paragraph's en dashes are its runs' and its fields', not a fallback's, written as " \
        "a character or a reference, and one whose count isn't the reading's is left", \
        [len(t) for t in rem.paragraph_texts(part)] == [2, 0, 1] and (made, left) == (2, 1) \
        and "<a:t>a \u2013 b \u22122</a:t>" in edited and "<a:t>\u22125</a:t>" in edited \
        and "<a:t>\u20131</a:t>" in edited and "<a:t>x\u2013y</a:t>" in edited, (edited, made, left)
    yield "and a part with another count of paragraphs than its parse has is left whole", \
        rem.set_minus_signs(part, {0: ([1], 3)}, 2) == (part, 0, 1), ""
    both = ('<mc:AlternateContent><mc:Choice><p:sp><p:nvSpPr><p:cNvPr id="4" name="A" '
            'descr="to \u20134"/></p:nvSpPr></p:sp></mc:Choice><mc:Fallback><p:sp><p:nvSpPr>'
            '<p:cNvPr id="4" name="A" descr="to &#x2013;4"/></p:nvSpPr></p:sp></mc:Fallback>'
            '</mc:AlternateContent><p:pic><p:nvPicPr><p:cNvPr id="5" name="B" descr="\u20131 to '
            '\u20132"/></p:nvPicPr></p:pic>')
    signed_both, made_both = rem.set_description_minus(both, "4", [1], 1)
    yield "a description gets its signs in a shape's Choice and its Fallback, counted once, and " \
        "one whose count isn't the reading's is left", \
        made_both == 1 and signed_both.count('descr="to \u22124"') == 2 \
        and rem.set_description_minus(both, "5", [1], 1) == (both, 0), signed_both

    def marked(key, *inlines):
        return {"blocks": [{"t": "Para", "c": [{"t": "Span", "c": [
            ["", [], [["data-oer-minus", key]]], list(inlines)]}]}]}
    hidden = {"t": "Span", "c": [["", ["oer-equation"], []], [{"t": "Str", "c": "x\u2013y"}]]}
    found = deckrun.changed_dashes(
        marked("p0", {"t": "Str", "c": "a \u20131"}, hidden, {"t": "Str", "c": " \u20132"}),
        marked("p0", {"t": "Str", "c": "a \u22121"}, hidden, {"t": "Str", "c": " \u22122"}),
        {"p0": ("paragraph", "ppt/slides/slide1.xml", 3)})
    changed = deckrun.changed_dashes(marked("p0", {"t": "Str", "c": "\u20131 a"}),
                                     marked("p0", {"t": "Str", "c": "\u22121 b"}),
                                     {"p0": ("paragraph", "ppt/slides/slide1.xml", 3)})
    yield "the filter's signs are counted among the runs' en dashes, an equation's characters " \
        "not among them, and a paragraph whose text changed otherwise is left", \
        found == {"paragraphs": {"ppt/slides/slide1.xml": {3: ([1, 2], 2)}}, "pictures": {}} \
        and changed == {"paragraphs": {}, "pictures": {}}, (found, changed)
    # A picture whose id another shape on its slide has, which no decision
    # is written for, and a run with no Pandoc, which can't make them.
    clash = place(work, "clash")
    project(clash)
    deck(place(clash, "Clash.pptx"), [
        {"shapes": [title(2, "Clash"), pic(5, "rId2", (457200, 4200000, 900000, 900000),
                                            "Down to \u20139 here"),
                    textbox(5, "TextBox 5", ["Up \u20131 and down."], WIDE)],
         "images": {"rId2": RED}}])
    with open(place(clash, "conversion.yaml"), "w") as fh:
        fh.write("targets:\n  copy:\n    format: source\n")
    clashed = convert(clash, "--quick")
    with zipfile.ZipFile(place(clash, "copy", "Clash.pptx")) as z:
        slide = z.read("ppt/slides/slide1.xml").decode("utf-8")
    yield "a picture whose id another shape has keeps its en dash, and the run says how many " \
        "it couldn't write, the text beside it given its sign", \
        descriptions(slide) == ["Down to \u20139 here"] and "Up \u22121 and down." in texts(slide) \
        and "WARNING: copy: 1 minus sign(s) a deck's page makes of an en dash not written into " \
        "its copy" in clashed.stdout + clashed.stderr, (texts(slide), clashed.stderr[-600:])
    tools = place(work, "bin")
    os.makedirs(tools)
    put_python(tools)
    bare = project(place(work, "bare"))
    minus_deck(place(bare, "Minus.pptx"))
    run_bare = subprocess.run([place(tools, "python3"), os.path.join(BIN, "convert.py"), "--no-sandbox",
                               "--quiet"], cwd=bare, env=dict(os.environ, PATH=tools),
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
    bare_copy = place(bare, "remediated", "Minus.pptx")
    bare_slide = read_part(bare_copy, "ppt/slides/slide1.xml") if os.path.exists(bare_copy) else ""
    yield "with no Pandoc, the copy keeps its en dashes, and the run says why", \
        run_bare.returncode == 0 and "\u20134 units." in bare_slide \
        and "NOTE: Pandoc isn't on the PATH, so the copies of 1 deck(s) keep the en dashes a " \
        "deck's page makes minus signs (math.minus_in_text): Pandoc 3.9 or later makes them." \
        in run_bare.stdout + run_bare.stderr, run_bare.stderr[-600:]


def with_fonts(path, faces, size, used=False, panose=None, others=()):
    """The deck at path with an embedded font list of an entry for each
    of faces, every one naming one font file of size bytes, an Embedded
    OpenType header whose license restricts it, then zeros; used, the
    faces named in a run on the first slide too. panose: {face: its
    PANOSE}, written beside each entry; others: [(typeface, PANOSE)], named
    in runs on the first slide beside them, embedded nowhere."""
    panose = panose or {}
    head = bytearray(82)
    struct.pack_into("<I", head, 8, 0x00020001)
    struct.pack_into("<H", head, 32, 0x0002)
    struct.pack_into("<H", head, 34, 0x504C)
    data = bytes(head) + struct.pack("<H", 8) + "Face".encode("utf-16-le")
    data += b"\0" * max(0, size - len(data))
    entries = "".join('<p:embeddedFont><p:font typeface="%s"%s/><p:regular r:id="rIdFont"/>'
                      '</p:embeddedFont>' % (face, ' panose="%s"' % panose[face]
                                             if face in panose else "") for face in faces)
    runs = "".join('<a:r><a:rPr><a:latin typeface="%s"/></a:rPr><a:t>x</a:t></a:r>' % face
                   for face in (faces if used else ()))
    runs += "".join('<a:r><a:rPr><a:latin typeface="%s" panose="%s"/></a:rPr><a:t>x</a:t></a:r>'
                    % pair for pair in others)
    with zipfile.ZipFile(path) as z:
        members = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, part in members:
            text = part.decode("utf-8") if name.endswith((".xml", ".rels")) else None
            if name == "ppt/presentation.xml":
                text = text.replace("<p:presentation ", '<p:presentation embedTrueTypeFonts="1" ', 1)
                text = text.replace("<p:defaultTextStyle>", "<p:embeddedFontLst>%s"
                                    "</p:embeddedFontLst><p:defaultTextStyle>" % entries, 1)
            elif name == "ppt/_rels/presentation.xml.rels":
                text = text.replace("</Relationships>", '<Relationship Id="rIdFont" Type="%sfont" '
                                    'Target="fonts/font1.fntdata"/></Relationships>' % REL)
            elif name == "ppt/slides/slide1.xml" and runs:
                text = text.replace("</p:spTree>", "<p:sp>%s<p:spPr>%s</p:spPr><p:txBody>"
                                    "<a:bodyPr/><a:lstStyle/><a:p>%s</a:p></p:txBody></p:sp>"
                                    "</p:spTree>" % (nv("sp", 9, "Faces"),
                                                     xfrm(0, 0, 900000, 900000), runs), 1)
            z.writestr(name, text.encode("utf-8") if text is not None else part)
        z.writestr("ppt/fonts/font1.fntdata", data)
    return path


def case_deck_loops(work):
    """What a deck's decisions write, and what reading it reads, made in
    one pass over a part however many shapes, copies, slides, or fonts a
    stranger's deck gives it, never the part read again for each: a
    slide's thousands of shapes given alt text, tables given headers,
    descriptions' minus signs, a heading with thousands of copies made a
    title, a layout read for each of thousands of slides, a picture's image
    or a font's file read for each of thousands that name it, thousands of
    fonts replaced, and thousands of placeholders' chains read."""
    many, boxes, tables, signs = os.path.join(work, "many.pptx"), 8000, 2000, 2000
    shapes = [textbox(10 + n, "Box %d" % n, ["Words"], (0, n * 600, 400000, 300000))
              for n in range(boxes)]
    shapes += [table(20000 + n, [[None], ["x"]], (500000, n * 600, 400000, 300000))
               for n in range(tables)]
    shapes += ["<p:sp>%s<p:spPr>%s</p:spPr>%s</p:sp>"
               % (nv("sp", 40000 + n, "Sign %d" % n, descr="1 – 2"),
                  xfrm(900000, n * 600, 400000, 300000), body(["Sign"])) for n in range(signs)]
    deck(many, [{"shapes": shapes}])
    d = pptxparse.read(many)
    slide = d.slides[0]
    alts = {rem.object_key("many", slide, s): "Box %s words" % s.id for s in slide.shapes
            if s.name.startswith("Box ")}
    key = next(s.table.key() for s in slide.shapes if s.table is not None)
    minus = {"pictures": {slide.part: {str(40000 + n): ([1], 1) for n in range(signs)}}}
    started = time.process_time()
    counts = rem.remediate(many, os.path.join(work, "out", "many.pptx"), alts=alts,
                           tables={key: "first-row"}, deck="many", minus=minus)
    took = time.process_time() - started
    copy = read_part(os.path.join(work, "out", "many.pptx"), "ppt/slides/slide1.xml")
    yield "a slide's 8,000 shapes given alt text, 2,000 tables given headers past their blank " \
        "rows, and 2,000 descriptions' minus signs, in one pass, in time (4,000 described had " \
        "cost a slides run 27 seconds, 4,000 tables 103)", \
        counts["described"] == boxes and counts["header_rows"] == tables \
        and counts["blank_rows"] == tables and counts["text_minus"] == signs \
        and copy.count('words"') == boxes and copy.count('firstRow="1"') == tables \
        and copy.count("1 − 2") == signs and took < 30, \
        ({k: counts[k] for k in ("described", "header_rows", "blank_rows", "text_minus")},
         round(took, 2))

    # A frame that holds another decided table's id, which no deck's table
    # does: neither table is edited over the other.
    shared = os.path.join(work, "shared.pptx")
    first = table(20, [["A"], ["1"]], (0, 0, 900000, 600000)).replace(
        "<a:tbl>", '<p:cNvPr id="21" name="Stray"/><a:tbl>', 1)
    deck(shared, [{"shapes": [first, table(21, [["A"], ["1"]], (0, 900000, 900000, 600000))]}])
    d = pptxparse.read(shared)
    key = next(s.table.key() for s in d.slides[0].shapes if s.table is not None)
    problems = []
    counts = rem.remediate(shared, os.path.join(work, "out", "shared.pptx"), deck="shared",
                           tables={key: "first-row"}, problems=problems)
    copy = read_part(os.path.join(work, "out", "shared.pptx"), "ppt/slides/slide1.xml")
    yield "two tables decided, one's frame holding the other's id, left as they are, each said", \
        counts["header_rows"] == 0 and 'firstRow="1"' not in copy \
        and [why.endswith(rem.SHARED_FRAME) for _deck, why in problems] == [True, True], \
        (counts["header_rows"], problems)

    # A heading made a title where the deck's default text style gives
    # every level one set of properties (a:defPPr alone): its first
    # level's defaults aren't written into the others.
    plain = os.path.join(work, "plain.pptx")
    deck(plain, [{"shapes": [textbox(5, "Heading", ["Intro"], (457200, 274320, 8229600, 1143000))]}])
    with zipfile.ZipFile(plain) as z:
        members = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(plain, "w", zipfile.ZIP_DEFLATED) as z:
        for name, part in members:
            if name == "ppt/presentation.xml":
                part = re.sub(rb"<a:lvl1pPr>.*?</a:lvl1pPr>", b"", part, count=1)
            z.writestr(name, part)
    d = pptxparse.read(plain)
    counts = rem.remediate(plain, os.path.join(work, "out", "plain.pptx"), deck="plain",
                           titles={rem.slide_key("plain", d.slides[0]): "Intro"})
    copy = read_part(os.path.join(work, "out", "plain.pptx"), "ppt/slides/slide1.xml")
    levels = dict(re.findall(r"<a:lvl(\d)pPr\b([^>]*>.*?)</a:lvl\dpPr>", copy))
    yield "a heading made a title, the default text style a:defPPr alone: its first level " \
        "given the title's defaults, the others not", \
        counts["titles_in_place"] == 1 and 'sz="1800"' in levels.get("1", "") \
        and "sz=" not in levels.get("2", "sz=") and "algn" not in levels.get("2", "algn"), levels

    copies, intro = 4000, os.path.join(work, "intro.pptx")
    heading = textbox(5, "Heading", ["Intro"], (457200, 274320, 8229600, 1143000))
    deck(intro, [{"shapes": [heading] + [
        alternate(textbox(100 + n, "Other %d" % n, ["Other"], (0, 2000000 + n, 900000, 300000)),
                  heading) for n in range(copies)]}])
    d = pptxparse.read(intro)
    started = time.process_time()
    counts = rem.remediate(intro, os.path.join(work, "out", "intro.pptx"),
                           titles={rem.slide_key("intro", d.slides[0]): "Intro"}, deck="intro")
    took = time.process_time() - started
    copy = read_part(os.path.join(work, "out", "intro.pptx"), "ppt/slides/slide1.xml")
    yield "a heading with 4,000 copies in Fallbacks made the slide's title in place, every copy, " \
        "in time (1,000 had cost a slides run 50 seconds)", \
        counts["titles_in_place"] == 1 and copy.count(pptxtitle.TITLE_PH) == copies + 1 \
        and took < 30, (counts["titles_in_place"], copy.count(pptxtitle.TITLE_PH), round(took, 2))

    slides, laid = 1000, os.path.join(work, "laid.pptx")
    layout = layout_xml().replace("</p:spTree>", "".join(
        textbox(1000 + n, "L %d" % n, ["Layout"], (0, n * 600, 400000, 300000))
        for n in range(2000)) + "</p:spTree>")
    deck(laid, [{"shapes": []}] * slides, layout=layout)
    started = time.process_time()
    d = pptxparse.read(laid)
    took = time.process_time() - started
    yield "1,000 slides on a layout of 2,000 shapes read in time, the layout once (read for " \
        "each, it had cost a slides run 99 seconds)", \
        len(d.slides) == slides and {s.layout for s in d.slides} == {"Title and Content"} \
        and took < 10, (len(d.slides), round(took, 2))
    pictured = os.path.join(work, "pictured.pptx")
    deck(pictured, [{"shapes": [pic(10 + n, "rId2", (n * 600, 0, 300000, 300000))
                                for n in range(1000)],
                     "images": {"rId2": png(0, 0, 0) + b"\0" * (4 << 20)}}])
    started = time.process_time()
    d = pptxparse.read(pictured)
    took = time.process_time() - started
    yield "1,000 pictures of an image of 4 MB read in time, the image hashed once (5.5 seconds, " \
        "hashed for each)", \
        len(d.images) == 1 and len(list(d.pictures())) == 1000 and took < 2, round(took, 2)
    fonted = with_fonts(deck(os.path.join(work, "fonted.pptx"), [{"shapes": [title(2, "F")]}]),
                        ["Face %d" % n for n in range(4000)], 4 << 20)
    started = time.process_time()
    d = pptxparse.read(fonted)
    took = time.process_time() - started
    said = []
    started = time.process_time()
    deckrun.font_report([("fonted", fonted, d)], d.fonts.restricted(), [], said.append)
    reported = time.process_time() - started
    yield "4,000 fonts embedded from one file of 4 MB read in time, the file's header once (a " \
        "slides run had taken 11 seconds at 1,000, read whole for each), and the run's word " \
        "on each in time (a slides run had taken 10 at 4,000, the deck's fonts read again " \
        "for each)", \
        len(d.fonts.embedded) == 4000 and all(e.restricted for e in d.fonts.embedded.values()) \
        and len(said) == 4000 and "1 embed it" in said[0] and took < 2 and reported < 1.5, \
        (len(d.fonts.embedded), len(said), round(took, 2), round(reported, 2))

    url, links = "https://example.org/x", os.path.join(work, "links.pptx")
    linked = [textbox(10 + n, "Link %d" % n, [url], (0, n * 600, 400000, 300000), link="rId5")
              for n in range(4000)]
    linked += [alternate(textbox(10000 + n, "Alt %d" % n, [url], (500000, n * 600, 400000, 300000),
                                 link="rId5"),
                         textbox(10000 + n, "Alt %d" % n, [url], (500000, n * 600, 400000, 300000),
                                 link="rId5")) for n in range(4000)]
    deck(links, [{"shapes": linked, "links": {"rId5": url}}])
    started = time.process_time()
    counts = rem.remediate(links, os.path.join(work, "out", "links.pptx"), deck="links",
                           links={url: ("", "Example")})
    took = time.process_time() - started
    copy = read_part(os.path.join(work, "out", "links.pptx"), "ppt/slides/slide1.xml")
    yield "8,000 bare links, 4,000 of them in AlternateContent, given their ScreenTips in one " \
        "pass, in time (4,000 with 4,000 Fallbacks had taken 13 seconds)", \
        counts["links"] == 8000 and copy.count('tooltip="Example"') == 12000 and took < 12.5, \
        (counts["links"], copy.count('tooltip="Example"'), round(took, 2))

    fitted = os.path.join(work, "fitted.pptx")
    deck(fitted, [{"shapes": [textbox(10 + n, "B%d" % n, ["Words " * 40] * 3,
                                      (0, n * 600, 300000, 100000)) for n in range(4000)]}])
    d = pptxparse.read(fitted)
    master = read_part(fitted, "ppt/slideMasters/slideMaster1.xml")
    found = collections.Counter()
    started = time.process_time()
    xml = pptxtarget.fit_text(read_part(fitted, "ppt/slides/slide1.xml"), d.slides[0],
                              pptxtarget.text_styles(master), {}, found)
    took = time.process_time() - started
    yield "a target's 4,000 text boxes, each too much for its box, fitted in one pass in time " \
        "(42.9 seconds, the slide read and copied again for each)", \
        found["text_overflow"] == 4000 and xml.count("<a:normAutofit") == 4000 and took < 30, \
        (dict(found), xml.count("<a:normAutofit"), round(took, 2))

    # A list's animation given the shape holding it, against the old
    # search written plainly: each run of steps compared with each shape
    # after the last one given, the slide edited at each place in turn.
    def targets_plainly(xml):
        timing = xml.find("<p:timing>")
        if timing < 0:
            return xml, 0
        shapes, groups = pptxtarget._text_shapes(xml), []
        for match in pptxtarget.TARGET.finditer(xml, timing):
            spid, first, last = match.group(1), int(match.group(2)), int(match.group(3))
            if groups and groups[-1][0] == spid and first > groups[-1][3]:
                groups[-1][1].append(match)
                groups[-1][2].append((first, last))
                groups[-1][3] = last
            else:
                groups.append([spid, [match], [(first, last)], last])
        used, edits, ids, renamed = -1, [], [], 0
        for spid, matches, ranges, _last in groups:
            new = spid
            for k in range(used + 1, len(shapes)):
                listed = shapes[k][1]
                if all(last < len(listed) and all(listed[first:last + 1])
                       for first, last in ranges):
                    used, new = k, shapes[k][0]
                    break
            ids.append(new)
            renamed += new != spid
            edits += [(m.start(1), m.end(1), new) for m in matches]
        builds = list(pptxtarget.BUILD.finditer(xml, timing))
        edits += [(m.start(2), m.end(2), new) for m, new in zip(builds, ids)]
        for start, end, new in sorted(edits, reverse=True):
            xml = xml[:start] + new + xml[end:]
        return xml, renamed

    def listed_shape(n, paragraphs, kind="sp", heading=False):
        ph = '<p:nvPr><p:ph type="title"/></p:nvPr>' if heading else "<p:nvPr/>"
        text = "".join("<a:p><a:r><a:t>x</a:t></a:r></a:p>" if listed else
                       "<a:p><a:pPr><a:buNone/></a:pPr><a:r><a:t>x</a:t></a:r></a:p>"
                       for listed in paragraphs)
        body = "<p:txBody><a:bodyPr/>%s</p:txBody>" % text if kind == "sp" else ""
        return ('<p:%s><p:nvSpPr><p:cNvPr id="%d" name="S%d"/><p:cNvSpPr/>%s</p:nvSpPr>'
                '<p:spPr/>%s</p:%s>' % (kind, n, n, ph, body, kind))

    def step(spid, first, last):
        return ('<p:par><p:spTgt spid="%s"><p:txEl><p:pRg st="%s" end="%s"/></p:txEl>'
                '</p:spTgt></p:par>' % (spid, first, last))

    def animated_slide(shapes, steps, builds):
        timing = "" if steps is None else "<p:timing>%s<p:bldLst>%s</p:bldLst></p:timing>" % (
            "".join(steps), "".join('<p:bldP spid="%s" grpId="0" build="p"/>' % b
                                    for b in builds))
        return ('<p:sld %s><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
                '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>%s</p:spTree></p:cSld>'
                '%s</p:sld>' % (NS, "".join(shapes), timing))
    rng, differ, trials, renamed = random.Random(85), [], 0, 0
    for trial in range(400):
        pool = rng.sample(range(2, 40), rng.randint(1, 8))
        shapes = [listed_shape(rng.choice(pool), [rng.random() < 0.8 for _ in range(
            rng.randint(0, 6))], kind=rng.choice(("sp", "sp", "sp", "pic")),
            heading=rng.random() < 0.1) for _ in range(rng.randint(0, 8))]
        steps = None if rng.random() < 0.05 else [
            step(rng.choice(pool), *(lambda a: (a, a if rng.random() < 0.7 else rng.randint(0, 7)))(
                rng.randint(0, 7))) for _ in range(rng.randint(0, 14))]
        builds = [rng.choice(pool) for _ in range(rng.randint(0, 5))]
        xml = animated_slide(shapes, steps, builds)
        counts = collections.Counter()
        found = pptxtarget.animation_targets(xml, counts)
        trials += 1
        plain, n = targets_plainly(xml)
        renamed += n
        if (found, counts["animations"], counts["animations_unsearched"]) != (plain, n, 0):
            differ.append(trial)
    yield "each list's animation given the shape the plain search gives it, on 400 random " \
        "slides, runs of steps and build lists naming shapes that do and don't hold lists", \
        trials == 400 and renamed > 100 and not differ, (renamed, differ[:5])

    # Fifty runs, each of a list of its own, named for the shape before
    # it, then 4,000 of eleven steps that no shape holds as a list, and as
    # many shapes of eleven paragraphs, the last not a list's.
    eleven = [True] * 10 + [False]
    shapes = [listed_shape(10 + n, [True] * 3) for n in range(50)]
    shapes += [listed_shape(100 + n, eleven) for n in range(4000)]
    steps = [step(9 + n, k, k) for n in range(50) for k in range(3)]
    steps += [step(100 + n, k, k) for n in range(4000) for k in range(11)]
    xml = animated_slide(shapes, steps, [9 + n for n in range(50)])
    counts = collections.Counter()
    started = time.process_time()
    found = pptxtarget.animation_targets(xml, counts)
    took = time.process_time() - started
    ids = re.findall(r'<p:spTgt spid="(\d+)"', found)
    yield "a slide of 4,000 runs of eleven steps and as many shapes, none holding them as a " \
        "list, searched within ANIMATION_WORK's comparisons, in time, the runs found first " \
        "given their shapes and the rest counted and left as they were (83 seconds, each " \
        "compared with each)", \
        counts["animations"] == 50 and 3000 < counts["animations_unsearched"] < 4000 \
        and ids[:150] == [str(10 + n) for n in range(50) for _ in range(3)] \
        and ids[150:] == [str(100 + n) for n in range(4000) for _ in range(11)] \
        and re.findall(r'<p:bldP spid="(\d+)"', found) == [str(10 + n) for n in range(50)] \
        and took < 8, (dict(counts), round(took, 2))
    spent = collections.Counter()
    left = pptxtarget.animation_targets(xml, spent, [0])
    long = animated_slide([listed_shape(10, [True])],
                          [step(11, "1" * 5000, "0" * 4000 + "1" * 5000)], [11])
    yield "a deck's comparisons spent, a slide's runs keep the shapes they name and are " \
        "counted; and a step's number of 5,000 digits read past every paragraph, not refused " \
        "as int() refuses one of more than 4,300", \
        left == xml and spent["animations_unsearched"] == 50 + 4000 \
        and spent["animations"] == 0 \
        and pptxtarget.animation_targets(long, collections.Counter()) == long \
        and pptxtarget._step_number("0" * 30 + "7") == 7 \
        and pptxtarget._step_number("9" * 19) == pptxtarget.STEP_PAST, dict(spent)

    # Shapes that overlap, against the old check written plainly: each
    # pair of boxes compared, a point or more each way.
    Box = pptxparse.Box
    differ, overlapping = [], 0
    for trial in range(3000):
        boxes = [Box(*(rng.randint(-4, 16) * 6350 for _ in range(2)),
                     *(rng.randint(-1, 12) * 6350 + rng.choice((0, 0, 1, -1)) for _ in range(2)))
                 for _ in range(rng.randint(0, 9))]
        plain = any(pptxtarget._overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
        overlapping += plain
        if pptxtarget.any_overlap(boxes) != plain:
            differ.append(trial)
    apart = [Box(0, 26000 * n, 900000, 13000) for n in range(16000)]
    started = time.process_time()
    found = (pptxtarget.any_overlap(apart), pptxtarget.any_overlap(
        apart + [Box(800000, 26000 * 15999 + 300, 400000, 12700)]),
        pptxtarget.any_overlap(apart + [Box(887301, 26000 * 15999 + 300, 400000, 12700)]))
    took = time.process_time() - started
    yield "shapes that overlap found as the plain check finds them, on 3,000 random slides of " \
        "boxes touching, apart, and less than a point across; and 16,000 apart checked in one " \
        "sweep, in time (8,000 had cost a run 32 million comparisons, 10 seconds)", \
        not differ and 500 < overlapping < 2500 and found == (False, True, False) and took < 5, \
        (differ[:5], overlapping, found, round(took, 2))

    faces, fonted = ["Face %d" % n for n in range(4000)], os.path.join(work, "fonts.pptx")
    deck(fonted, [{"shapes": [title(2, "Fonts")]}])
    with_fonts(fonted, faces, 1000, used=True)
    replaced = []
    started = time.process_time()
    counts = rem.remediate(fonted, os.path.join(work, "out", "fonts.pptx"), deck="fonts",
                           fonts={face: "Arial" for face in faces}, replaced=replaced)
    took = time.process_time() - started
    copy = read_part(os.path.join(work, "out", "fonts.pptx"), "ppt/slides/slide1.xml")
    pres = read_part(os.path.join(work, "out", "fonts.pptx"), "ppt/presentation.xml")
    yield "4,000 fonts replaced and their entries taken out of the embedded list in one pass " \
        "each, in time (a pass for each had cost 25 seconds and 77)", \
        counts["fonts_replaced"] == 4000 and counts["fonts_unembedded"] == 4000 \
        and "Face " not in copy and copy.count('typeface="Arial"') == 4000 \
        and "embeddedFont" not in pres and [r[2] for r in replaced] == [1] * 4000 \
        and took < 20, ({k: counts[k] for k in ("fonts_replaced", "fonts_unembedded")},
                        round(took, 2))

    # The nearest font by PANOSE, against the old search written plainly:
    # every typeface compared with every candidate, the least distance,
    # then the first name.
    class Embedded:
        def __init__(self, restricted, panose):
            self.restricted, self.panose = restricted, panose

    class Named:
        def __init__(self, used, embedded, numbers):
            self.used, self.embedded, self.numbers = used, embedded, numbers

        def panose(self, typeface):
            return self.numbers.get(typeface)

    def plainly(fonts, typefaces, avoid):
        out = {}
        for typeface in typefaces:
            found = [(pptxfonts.distance(fonts.panose(typeface), fonts.panose(other)), other)
                     for other in sorted(set(fonts.used) | set(fonts.embedded))
                     if other != typeface and other not in avoid
                     and not (other in fonts.embedded and fonts.embedded[other].restricted)]
            found = [f for f in found if f[0] is not None]
            out[typeface] = min(found)[1] if found else None
        return out
    rng, differ, trials = random.Random(84), [], 0
    for trial in range(300):
        names = ["F%d" % n for n in range(rng.randint(1, 30))]
        # Few digits that vary, so numbers are shared and distances tie.
        varied = rng.sample(range(1, 10), rng.choice((1, 2, 3)))
        numbers = {n: "".join("%02X" % (rng.choice((2, 2, 3, 0, 1)) if k == 0 else
                                        rng.choice((0, 1, 2)) if k in varied else 0)
                              for k in range(10)) for n in names if rng.random() < 0.9}
        embedded = {n: Embedded(rng.random() < 0.5, numbers.get(n))
                    for n in names if rng.random() < 0.6}
        used = {n: 1 for n in names if n not in embedded or rng.random() < 0.5}
        fonts = Named(used, embedded, numbers)
        typefaces = [n for n in names if rng.random() < 0.6]
        avoid = {n for n in names if rng.random() < 0.2}
        trials += 1
        found = dict(pptxfonts.nearest_all(fonts, typefaces, avoid))
        if found != plainly(fonts, typefaces, avoid):
            differ.append(trial)
    yield "the nearest font by PANOSE as the plain search finds it, on 300 random sets of " \
        "fonts, numbers shared and typefaces among the candidates", \
        trials == 300 and not differ, differ[:5]
    faces = ["Face%d" % n for n in range(4000)]
    numbered = with_fonts(
        deck(os.path.join(work, "numbered.pptx"), [{"shapes": [title(2, "N")]}]), faces, 1000,
        panose={face: "020B06%014X" % n for n, face in enumerate(faces)},
        others=[("Used%d" % n, "020B05%014X" % n) for n in range(4000)])
    d = pptxparse.read(numbered)
    said = []
    started = time.process_time()
    deckrun.font_report([("numbered", numbered, d)], d.fonts.restricted(), [], said.append)
    reported = time.process_time() - started
    near = pptxfonts.nearest_all(d.fonts, faces, d.fonts.restricted())
    first = [f for f in faces if f not in near.unsearched]
    yield "4,000 restricted fonts and 4,000 others, each of its own PANOSE, the nearest looked " \
        "for within NEAREST_WORK's comparisons, the rest named as not looked for (a slides " \
        "run had taken 23 seconds, each compared with each)", \
        reported < 21 and near.unsearched and first and len(first) + len(near.unsearched) == 4000 \
        and {f: near[f] for f in first[:20]} == plainly(d.fonts, first[:20], d.fonts.restricted()) \
        and "(Used0)" in said[0] and "not looked for in 1 deck(s) naming more fonts than the " \
        "search for the nearest compares" in said[-1], \
        (round(reported, 2), len(first), len(near.unsearched), said[-1][-260:])
    problems = []
    rem.remediate(numbered, os.path.join(work, "out", "numbered.pptx"), deck="numbered",
                  fonts={face: None for face in faces}, problems=problems)
    yield "a font whose nearest wasn't looked for isn't replaced, and the run says why", \
        any("Face3999 isn't replaced: the deck names more fonts than the search for the "
            "nearest by PANOSE compares" in why for _deck, why in problems) \
        and not any("Face0 isn't replaced" in why for _deck, why in problems), problems[-1:]

    held, placed = 1600, os.path.join(work, "placed.pptx")
    deck(placed, [{"shapes": [content(10 + n, ["Item"], (0, n * 600, 400000, 300000)).replace(
        '<p:ph idx="1"/>', '<p:ph idx="%d"/>' % (10 + n)) for n in range(held)]}], layout=layout)
    started = time.process_time()
    reader = pptxsource.Reader(placed, os.path.join(work, "placed"))
    try:
        doc = reader.read()
    finally:
        reader.close()
    took = time.process_time() - started
    yield "a slide's 1,600 placeholders, each of an idx of its own, on a layout of 2,000 shapes, " \
        "their chains read for the page in time (400 had cost a slides run 59 seconds)", \
        json.dumps(doc).count('"Item"') == held and took < 20, round(took, 2)


CASES = [("reading a deck", case_parse), ("the checks", case_check),
         ("captions on video and audio", case_captions),
         ("the copy", case_remediate), ("the copy, more", case_remediate_more),
         ("the sidecars", case_sidecars), ("what a review found", case_edges),
         ("what PowerPoint made of Pandoc's decks", case_powerpoint),
         ("the reading order", case_order),
         ("an order where shapes paint only their text", case_order_text), ("drafting an order", case_draft),
         ("a reading order past what the check compares", case_order_limit),
         ("titles another slide has", case_retitle),
         ("a heading made a slide's title", case_set_title),
         ("a heading styled by the theme made a slide's title", case_styled_title),
         ("fonts a license restricts", case_fonts),
         ("links and equations", case_links),
         ("math kept as it was", case_math_keep),
         ("pictures cropped differently", case_crops),
         ("alt text copied from a web page", case_web_titles),
         ("alt text that is only a credit", case_credits),
         ("one alt text on different pictures", case_shared_alt),
         ("the file's lists of fonts and titles", case_app_properties),
         ("convert.py on decks", case_convert),
         ("folders, archives, and tools", case_folders),
         ("no Pandoc", case_no_pandoc),
         ("a deck read for converting", case_reader),
         ("a Two Content or Comparison slide read as columns", case_reader_columns),
         ("convert.py converting decks", case_converting),
         ("a deck's videos and sounds read", case_reader_media),
         ("how a slide plays a video", case_media_timing),
         ("a deck's videos and sounds converted", case_converting_media),
         ("a deck's video of YouTube's where what can run is refused or taken out",
          case_active_online_video),
         ("a deck checked that can't be converted", case_unconverted),
         ("convert.py converting decks, their math report", case_converting_math),
         ("a display paragraph of two equations", case_display_paragraph),
         ("a deck's math report with an old Pandoc, and a conversion that stops",
          case_math_pandoc_and_stop),
         ("each deck's language", case_deck_languages),
         ("a converted deck's PDF and presentation", case_converting_more),
         ("a deck rebuilt on a template", case_rebuild),
         ("a deck or a template with a part that isn't well-formed XML", case_ill_formed_parts),
         ("a deck with a part that declares a document type", case_document_type),
         ("a deck whose parts unpack to more than a run reads", case_deck_size),
         ("a deck whose copy or reading runs out of memory", case_out_of_memory),
         ("the round trip", case_round_trip),
         ("the title slide as LibreOffice saves one", case_saved_title),
         ("a deck with no title slide titled by its first slide's", case_untitled_deck_title),
         ("a deck's own title from the slide-titles sidecar", case_deck_title_row),
         ("a deck's text composed, an accent with its letter", case_composed_text),
         ("Pandoc's zero-width space before an item of code", case_zero_width_space),
         ("a slides part no target names unpacked and checked", case_untargeted_part),
         ("a book and its decks in one cartridge", case_decks_in_cartridge),
         ("a course of decks alone", case_decks_alone),
         ("a cartridge of decks alone with no packaging.yaml, with --zip", case_decks_zip),
         ("a list drawn with marks found, drafted, and read as a list", case_drawn_lists),
         ("decks in other formats", case_other_formats),
         ("a deck in ODP, saved by LibreOffice", case_other_formats_libreoffice),
         ("a table's blank rows at the top", case_blank_rows),
         ("a table decided to have its headers in its first column", case_first_column),
         ("a deck's minus signs in its copy", case_minus_signs),
         ("a deck's thousands of shapes, copies, slides, pictures, and fonts",
          case_deck_loops)]


# Started first, so that none is waited on alone at the end.
SLOW = {"decks in other formats",
        "a deck's thousands of shapes, copies, slides, pictures, and fonts",
        "the round trip"}


def run_cases(cases):
    """The cases one after another, here: how many checks failed."""
    failures = 0
    for label, case in cases:
        print(label)
        work = tempfile.mkdtemp(prefix="slides-test-")
        try:
            for name, ok, detail in case(work):
                if ok:
                    print("  ok    %s" % name)
                else:
                    failures += 1
                    print("  FAIL  %s" % name)
                    if detail:
                        print("          %s" % str(detail)[:400])
        except RAISED as exc:                 # a case that breaks is a failure, not a stop
            failures += 1
            print("  ERROR %s: %s: %s" % (label, type(exc).__name__, exc))
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return failures


def main():
    failed, _ = parallel.suite(__file__, CASES, run_cases,
                               "Check PowerPoint decks read, checked, remediated, and converted.",
                               first=SLOW)
    print(f"\n{failed} check(s) failed" if failed else "\nall slides checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

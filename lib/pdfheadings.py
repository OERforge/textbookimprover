"""
pdfheadings.py -- give each heading of a tagged PDF made by LaTeX its
marked content as plain MCIDs, its page on the heading itself.

LaTeX's tagging (tagpdf) gives every structure element its marked content
as marked-content reference dictionaries, << /Type /MCR /Pg page /MCID n >>,
one per sequence, and no /Pg on the element. ISO 32000-2 (14.7.5.2) allows
that and the shorter form alike: an integer MCID among an element's kids is
a sequence on the page the element's /Pg names, and a dictionary is needed
only where the sequence is on another page, or in a form XObject's stream
(/Stm). The two say the same thing.

YuJa Panorama reads a heading in LaTeX's form as empty: "The tag is empty
and contains no content", once for each slide title of a deck's PDF (ltx-talk's
oerframetitle1, an H1), marked at the page's corner, while veraPDF's PDF/UA-2
and WCAG profiles found nothing. The same PDF with each slide title's
dictionary made an integer MCID and the title given its /Pg came back clean
in Panorama, every paragraph, list, table, caption, and figure left in
LaTeX's form (2026-11-30); with the titles taken out of the structure it said
the document has no headings instead.

What it does: for each structure element whose role resolves to a heading
(H, or H1 and down), where every marked-content reference among its kids is
a dictionary naming one page and no stream, and the element names no other
page itself, the element gets that page as its /Pg and each dictionary
becomes its MCID, in place. Object references (OBJR) and child elements
stay as they are; a heading whose content spans pages, or lies in a stream,
is left in LaTeX's form. The parent tree and the content streams don't
change: an MCID's page and number are the same either way. Needs pikepdf.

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

import re

try:
    import pikepdf
    from pikepdf import Array, Dictionary
except ImportError:
    pikepdf = None

import pdfparagraphs
import pdfsave

HEADING = re.compile(r"/H[1-9][0-9]*|/H")


def is_heading(role):
    """Whether a standard role is a heading: H, or H1 and down."""
    return bool(HEADING.fullmatch(role))


def plain(elem):
    """Give one structure element its marked content as integer MCIDs and
    its page as /Pg, where every marked-content reference among its kids
    is a dictionary on one page with no /Stm, and the element names no
    other page. Returns whether it changed."""
    kids = pdfparagraphs.kids_of(elem)
    refs = [k for k in kids if isinstance(k, Dictionary) and k.get("/Type") == "/MCR"]
    if not refs:
        return False
    if any("/Stm" in r or "/MCID" not in r or "/Pg" not in r for r in refs):
        return False
    pages = {r.Pg.objgen for r in refs}
    if len(pages) != 1:
        return False
    page = refs[0].Pg
    if "/Pg" in elem and elem.Pg.objgen != page.objgen:
        return False
    plain_kids = [int(k.MCID) if (isinstance(k, Dictionary) and k.get("/Type") == "/MCR")
                  else k for k in kids]
    elem.Pg = page
    elem.K = Array(plain_kids) if isinstance(elem.get("/K"), Array) else plain_kids[0]
    return True


def plain_headings(pdf):
    """Each heading of an open PDF given plain MCIDs (plain). Returns how
    many changed, or 0 for a PDF with no structure tree."""
    root = pdf.Root.get("/StructTreeRoot")
    if root is None:
        return 0
    resolve = pdfparagraphs.make_role_resolver(root)
    count, seen = 0, set()

    def walk(elem):
        nonlocal count
        if not pdfparagraphs.is_struct_elem(elem) or elem.objgen in seen:
            return
        seen.add(elem.objgen)
        if is_heading(resolve(str(elem.S))) and plain(elem):
            count += 1
        for kid in pdfparagraphs.kids_of(elem):
            walk(kid)

    for kid in pdfparagraphs.kids_of(root):
        walk(kid)
    return count


def plain_from(path):
    """Each heading of the PDF at path given plain MCIDs, in place.
    Returns how many changed."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        count = plain_headings(pdf)
        if count:
            pdfsave.save(pdf, path)
    return count

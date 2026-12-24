"""
outlinestub -- a stub of an outline file: what a package's --toc reads of
a PDF or an EPUB, and nothing else, so that an archive can hold the
outline a build ordered its pages by without holding the book it came
from (pack-project.py --toc-stub).

    import outlinestub
    data = outlinestub.stub("textbook.pdf")        # the stub's bytes
    outlinestub.outline("textbook.pdf") == outlinestub.outline_of(data, ".pdf")

A PDF's stub has as many blank pages as the original, each of its size,
and the same bookmarks, each pointing at the same page. An EPUB's has
its mimetype, its container, its navigation document and toc.ncx as
they are, and a package document naming only those two. Both are the
same bytes each time they're made from the same file: the PDF is saved
with an identifier made from its content, and the EPUB's members are
dated 1980-01-01.

outline() reads a file as build-cartridge.py's pdf_outline and
epub_outline do, each entry its depth and title; packing packs a stub
only when its outline is the original's.

A PDF needs pypdf, to read the original's outline as build-cartridge.py
does, and pikepdf, to write the stub; an EPUB needs Python alone.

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

import io
import os
import posixpath
import xml.etree.ElementTree as ET
import zipfile

import bags
import pdfsave
import xmltext

OPF = "http://www.idpf.org/2007/opf"
CONTAINER = "urn:oasis:names:tc:opendocument:xmlns:container"
NCX_TYPE = "application/x-dtbncx+xml"
# A zip's members dated as its format's first day, so a stub made twice
# is the same bytes.
ZIP_DATE = (1980, 1, 1, 0, 0, 0)


class Unreadable(Exception):
    """The file can't be read as the outline it's named as."""


def _pdf_entries(source):
    """[(depth, title, page index)] for each bookmark of the PDF at source,
    or of its bytes, in order."""
    from pypdf import PdfReader
    try:
        reader = PdfReader(source)
        tree = reader.outline
    except Exception as exc:      # pypdf raises many kinds for a damaged file
        raise Unreadable(f"it can't be read as a PDF ({type(exc).__name__})") from None
    found = []

    def walk(node, depth):
        for item in node:
            if isinstance(item, list):
                walk(item, depth + 1)
            else:
                try:
                    page = reader.get_destination_page_number(item)
                except Exception:
                    page = None
                found.append((depth, str(item.title), page))
    walk(tree, 0)
    return found, len(reader.pages), reader


def _epub_parts(data):
    """(the zip, the package document's path, its tree, the navigation
    document's path or None, toc.ncx's path or None)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except bags.UNREAD_ZIP as error:
        raise Unreadable("it can't be read as an EPUB: " + bags.why_unread(error)) from None
    try:
        container = xmltext.root_of(z, "META-INF/container.xml")
        rootfile = container.find(f".//{{{CONTAINER}}}rootfile")
        opf_path = rootfile.get("full-path") if rootfile is not None else None
        if not opf_path:
            raise bags.Unread("no package document")
        opf = xmltext.root_of(z, opf_path)
    except bags.Unread as why:
        raise Unreadable(f"it can't be read as an EPUB: {why}") from None
    folder = posixpath.dirname(opf_path)
    nav = ncx = None
    manifest = opf.find(f"{{{OPF}}}manifest")
    for item in (manifest if manifest is not None else []):
        href = item.get("href") or ""
        where = posixpath.normpath(posixpath.join(folder, href)) if href else None
        if "nav" in (item.get("properties") or "").split():
            nav = (item.get("id"), where)
        elif item.get("media-type") == NCX_TYPE:
            ncx = (item.get("id"), where)
    if nav is None and ncx is None:
        raise Unreadable("it's an EPUB with neither a navigation document nor a toc.ncx")
    return z, opf_path, opf, nav, ncx


def outline(path):
    """[(depth, title)] for each entry of the outline of the PDF or EPUB at
    path, as a package's --toc reads it."""
    with open(path, "rb") as fh:
        return outline_of(fh.read(), os.path.splitext(path)[1])


def outline_of(data, ending):
    """outline() of a file's bytes, ending its extension."""
    if ending.lower() == ".pdf":
        entries, _, _ = _pdf_entries(io.BytesIO(data))
        return [(depth, title) for depth, title, _ in entries]
    if ending.lower() == ".epub":
        import epubsource
        z, *_ = _epub_parts(data)
        z.close()
        try:
            found = epubsource.Package(io.BytesIO(data)).outline()
        except bags.Unread as why:
            raise Unreadable(f"it can't be read as an EPUB: {why}") from None
        return [(depth, title) for depth, title, _target, _fragment in found]
    raise Unreadable("it isn't a PDF or an EPUB")


def stub(path):
    """The stub's bytes for the PDF or EPUB at path. Raises Unreadable."""
    ending = os.path.splitext(path)[1].lower()
    with open(path, "rb") as fh:
        data = fh.read()
    if ending == ".pdf":
        return _pdf_stub(data)
    if ending == ".epub":
        return _epub_stub(data)
    raise Unreadable("it isn't a PDF or an EPUB")


def _pdf_stub(data):
    import pikepdf
    entries, pages, reader = _pdf_entries(io.BytesIO(data))
    if not entries:
        raise Unreadable("it's a PDF with no bookmarks, so there's no outline to keep")
    made = pikepdf.new()
    try:
        sizes = [(float(page.mediabox.width), float(page.mediabox.height))
                 for page in reader.pages]
    except Exception as exc:      # a page with no size, or one that isn't one
        raise Unreadable(f"a page of it can't be read ({type(exc).__name__})") from None
    for size in sizes:
        made.add_blank_page(page_size=size)
    with made.open_outline() as kept:
        parents = []
        for depth, title, page in entries:
            item = pikepdf.OutlineItem(title, page if page is not None and page < pages else 0)
            del parents[depth:]
            (parents[-1].children if parents else kept.root).append(item)
            parents.append(item)
    out = io.BytesIO()
    pdfsave.save(made, out, compress_streams=True)
    return out.getvalue()


def _epub_stub(data):
    z, opf_path, opf, nav, ncx = _epub_parts(data)
    keep_ids = {each[0] for each in (nav, ncx) if each}
    manifest = opf.find(f"{{{OPF}}}manifest")
    for item in list(manifest):
        if item.get("id") not in keep_ids:
            manifest.remove(item)
    spine = opf.find(f"{{{OPF}}}spine")
    if spine is not None:
        for itemref in list(spine):
            spine.remove(itemref)
        if ncx is None:
            spine.attrib.pop("toc", None)
        if nav is not None:
            ET.SubElement(spine, f"{{{OPF}}}itemref", {"idref": nav[0], "linear": "no"})
    guide = opf.find(f"{{{OPF}}}guide")
    if guide is not None:
        opf.remove(guide)
    # No prefix is registered for the package's namespaces, since that
    # would change how every module after writes XML: they're written with
    # ElementTree's own prefixes, which a reader of namespaces reads the same.
    package = ET.tostring(opf, encoding="utf-8", xml_declaration=True)
    try:
        kept = [(each[1], bags.member(z, each[1])) for each in (nav, ncx) if each]
    except bags.Unread as why:
        raise Unreadable(f"it can't be read as an EPUB: {why}") from None
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as made:
        def put(name, body, method=zipfile.ZIP_DEFLATED):
            info = zipfile.ZipInfo(name, ZIP_DATE)
            info.compress_type = method
            info.external_attr = 0o644 << 16
            made.writestr(info, body)
        put("mimetype", b"application/epub+zip", zipfile.ZIP_STORED)
        put("META-INF/container.xml", bags.read_member(z, "META-INF/container.xml"))
        put(opf_path, package)
        for name, body in kept:
            put(name, body)
    z.close()
    return out.getvalue()

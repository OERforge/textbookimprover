"""What a part's files can do besides be read (the active-content report).

A structural check, TextbookImprover's own: it reads each file's
structure and runs nothing in it. It isn't a virus scan and doesn't say a
file is malicious: it names what a published source has no need of, so a
person can judge it before the book goes out.

- **Word, PowerPoint, and Excel files** (zipped XML): macros, Excel 4
  macro sheets, embedded objects and controls, relationships to files or
  addresses outside the file other than plain links (a template fetched
  as it opens, a frame, a subdocument), fields that fetch or run (DDE,
  INCLUDETEXT, INCLUDEPICTURE), PowerPoint actions that start a program
  or a macro, and a part in another format that Word reads in (altChunk).
  A chart's own workbook, which Word and PowerPoint keep among a file's
  embedded objects, is accepted, and a video of YouTube's or Vimeo's is a
  notice (ONLINE_VIDEOS). Each part is read as an XML parser reads it
  (xmltext.elements), so that what's found doesn't turn on how it's
  written, and a relationship by its type as well as by where the part it
  names is kept.
- **OpenDocument files:** macros (Basic/, Scripts/), event listeners,
  embedded objects other than a chart, and applets, plug-ins, and frames,
  read as an XML parser reads them too.
- **PDFs** (pikepdf): an action on opening other than going to a page,
  document and page actions, JavaScript, attached files, whether listed
  in its name tree or attached to the document, a page, a tag, or any
  other object (/AF) (but a formula's MathML and TeX source, as LaTeX's
  tagging attaches them, and a file LaTeX attaches whose bytes are a
  known release's, lib/known-attachments.yaml), forms (XFA among them), and launch, submit, import, and
  remote-go-to actions (but a link to another PDF beside it, LOCAL_PDF),
  links to a script's address (javascript: and the others SCRIPT_SCHEMES
  names, which a reader may hand to a browser), rich media, movies,
  sounds, and 3D.
- **HTML pages and SVG pictures**, and any file a server serves as
  markup, by its name or its first bytes (markup_kind): scripts, event
  handlers, javascript: and other script addresses, embedded frames,
  objects, and applets, forms, a refresh that sends the reader
  elsewhere, an SVG animation that sets a link, an SVG's foreignObject,
  and an SVG that declares entities, which can hold markup no tag shows.
  A web archive (MHTML) and an HTML application are named as files this
  check can't read. What an XML parser reads (an EPUB's page, a drawing,
  a file served as XML) is read as one reads it too, for which every
  element's content is markup (_xml_reading).
- **An EPUB's members**, each as what it is to a reading system: what
  the manifest calls it, whatever its name, then its name, then its
  first bytes (epub_readings).
- **An old binary Office file** (.doc, .ppt, .xls) is named as one this
  check can't read.

A page's own markup, as Pandoc read it, is checked by the same rules
(page_rows), for convert.py's --active-content refuse and
--active-content strip: raw HTML (every format Pandoc's HTML,
slide-show, and EPUB writers write as it is), raw Office markup
(ooxml_fragment), every element's attributes (an event handler Pandoc
writes back as it read it), and each link's and picture's address.
clean_html and strip_page take out what they find: a script and
what it holds, a frame, object, embed, applet, or form element (what a
form or a frame holds kept as text), an SVG's foreignObject, a refresh,
an animation that sets a link, an event handler, srcdoc, and an address
with a script's scheme; a link with one is its words, a picture its
alternative text. A picture's data: address is a picture's own, which a
browser shows as a picture, running nothing in it, and is kept. A
fragment that declares entities goes whole, and so does one that leaves
markup open, which a browser reads what follows by (left_open), or that
can run inside an SVG or a MathML another leaves open (foreign_after).

Each file is read with limits: no more than READ_LIMIT bytes of a page,
a picture, or a zip's member, and a zip's members counted.
"""

import contextlib
import functools
import io
import mmap
import os
import posixpath
import re
import zipfile
from html.parser import HTMLParser

import bags
import pdfsave
import xmltext

READ_LIMIT = 32 * 1024 * 1024
MEMBERS_LIMIT = 20000
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

OOXML_EXTENSIONS = (".docx", ".docm", ".dotx", ".dotm", ".pptx", ".pptm", ".potx", ".potm",
                    ".ppsx", ".ppsm", ".xlsx", ".xlsm", ".xltx", ".xltm", ".xlam", ".ppam")
ODF_EXTENSIONS = (".odt", ".ott", ".odp", ".otp", ".ods", ".ots", ".odg", ".otg", ".odf")
OLD_OFFICE_EXTENSIONS = (".doc", ".dot", ".ppt", ".pot", ".pps", ".xls", ".xlt")
PAGE_EXTENSIONS = (".html", ".htm", ".xhtml")
# Names a web server serves as markup a browser runs a script in, besides
# a page's and an SVG's: checked and stripped as an SVG is. A gzipped SVG
# (.svgz) is read through its compression. A web archive and an HTML
# application can't be read or stripped here, and are named.
MARKUP_EXTENSIONS = (".xht", ".shtml", ".shtm", ".xml", ".xsl", ".xslt")
GZIP_EXTENSIONS = (".svgz",)
WEB_ARCHIVE = "a web archive (MHTML), which this check can't read"
UNREAD_EXTENSIONS = {".mht": WEB_ARCHIVE,
                     ".mhtml": WEB_ARCHIVE,
                     ".hta": "an HTML application, which Windows runs as a program"}
EXTENSIONS = OOXML_EXTENSIONS + ODF_EXTENSIONS + OLD_OFFICE_EXTENSIONS + PAGE_EXTENSIONS \
    + (".pdf", ".svg") + MARKUP_EXTENSIONS + GZIP_EXTENSIONS + tuple(UNREAD_EXTENSIONS)

# What's said of a file, or of a part of one, that isn't read (UNREAD).
OLD_OFFICE = "an old binary Office file, which this check can't read"
TOO_BIG = "too big to check"
PART_TOO_BIG = "a part too big to check"
MANY_MEMBERS = "too many members to check"
PART_NOT_XML = "a part that isn't XML the check can read"
PACKED_TOO_BIG = "compressed markup too big or broken to check"
MARKUP_UNREAD = "markup that couldn't be read whole"
PDF_UNREAD = "a PDF that couldn't be read whole"

# A field's instruction in raw Office markup, which can be a piece no
# parser would read (ooxml_fragment).
FIELD = re.compile(r"<(?:[\w.-]+:)?instrText\b[^>]*>([^<]*)<|"
                   r"\b(?:[\w.-]+:)?instr\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
FIELD_WORDS = ("DDEAUTO", "DDE", "INCLUDETEXT", "INCLUDEPICTURE", "IMPORT")
# A PowerPoint action that starts a program, a macro, or an embedded
# object as a shape or a run is clicked or passed over (a:hlinkClick's or
# a:hlinkHover's action); a jump to a slide or a show is a deck's own.
PPT_ACTION = re.compile(r"ppaction://(?:program|macro|ole)", re.I)
# What raw Office markup a page holds (a Markdown page's openxml block,
# which Pandoc's Word and PowerPoint writers write as it is) can hold
# that fetches or runs, besides a field: a DDE link, a part pulled in
# whole, an embedded object or control.
OOXML_EMBEDS = re.compile(r"<(?:[\w.-]+:)?(ddeLink|altChunk|object|OLEObject|oleObj|control|"
                          r"embed|subDoc)\b", re.I)
# What an Office file's part is by the type of the relationship that
# names it, the last word of the type's address, wherever the part is
# kept: Office goes by the relationship, and a part can have any name.
ALT_CHUNK = "parts in another format that Word reads in (altChunk)"
RELATED = {"vbaproject": "macros", "wordvbadata": "macros", "vbaprojectsignature": "macros",
           "xlmacrosheet": "Excel 4 macro sheets", "xlintlmacrosheet": "Excel 4 macro sheets",
           "control": "controls", "activexcontrolbinary": "controls", "ctrlprop": "controls",
           "oleobject": "embedded objects", "package": "embedded objects",
           "afchunk": ALT_CHUNK}
# How an XML part that isn't named as one begins: a byte-order mark or
# none, and a "<", in any of the encodings a parser knows by its start.
PART_START = re.compile(rb"(?:\xef\xbb\xbf|\xff\xfe|\xfe\xff)?[\x00\s]*<")
# What an OpenDocument file's elements can do, and what a click on a
# slide's shape does that starts no program, macro, or object
# (presentation:event-listener's action).
ODF_ELEMENTS = {"applet": "applets", "plugin": "plug-ins", "floating-frame": "frames"}
ODF_JUMPS = {"none", "previous-page", "next-page", "first-page", "last-page",
             "last-visited-page", "show", "hide", "stop", "fade-out", "sound"}
SCRIPT_SCHEMES = ("javascript:", "vbscript:", "livescript:", "data:text/html",
                  "data:application/xhtml", "data:image/svg+xml")
URL_ATTRIBUTES = ("href", "xlink:href", "src", "action", "formaction", "data", "poster",
                  "background", "lowsrc", "dynsrc", "codebase", "srcdoc",
                  # what an SVG animation sets an attribute to
                  "to", "from", "values", "by")
PDF_ACTIONS = ("/JavaScript", "/Launch", "/SubmitForm", "/ImportData", "/GoToR", "/GoToE",
               "/Rendition", "/Movie", "/Sound")
PDF_ANNOTATIONS = ("/RichMedia", "/FileAttachment", "/Movie", "/Sound", "/3D", "/Screen")


def _printable(text):
    """text without what would show as nothing, or move a terminal's
    cursor: a zip's member can have a line break in its name."""
    return "".join(ch for ch in text if ch.isprintable())


def _cut(address):
    """An address without its query, fragment, or user name: what the
    report says of where a relationship leads."""
    text = _printable(address)
    text = re.sub(r"^([a-zA-Z][\w+.-]*://)[^/@]*@", r"\1", text)
    return re.split(r"[?#]", text, maxsplit=1)[0][:200]


class _Finding(dict):
    """{what: [count, an example]}, kept in the order found."""

    def add(self, what, example=""):
        if what in self:
            self[what][0] += 1
        else:
            self[what] = [1, _printable(example)]

    def rows(self, inside=""):
        return [(inside, what, count, example) for what, (count, example) in self.items()]


def _field_words(parts):
    """The words of the field instructions in parts, upper case, the parts
    of one instruction split across runs read both apart and together
    (Word joins them)."""
    text = (" ".join(parts) + " " + "".join(parts)).upper()
    return set(re.findall(r"[A-Z]+", text))


def _read_member(archive, info):
    """A zip member's bytes, or None when it's bigger than the limit, read
    no further than the size it declares (bags.read_member), so a member
    declaring little costs no more than that."""
    if info.file_size > READ_LIMIT:
        return None
    return bags.read_member(archive, info)


def _part_starts(archive, info):
    """Whether a zip's member begins as XML does, its first bytes read."""
    with contextlib.closing(bags.member_pieces(archive, info)) as pieces:
        return bool(PART_START.match(next(pieces, b"")))


def _part(found, name, data, opened, text_of=()):
    """xmltext.elements of one part of an Office or OpenDocument file, its
    texts given back; a part that declares a document type, which neither
    kind of file does and whose entities can hold what no tag shows, and
    one named as XML that isn't well-formed, is added to found. An empty
    part holds nothing."""
    if xmltext.declares_type(data):
        found.add(PART_NOT_XML, f"{name}, which declares a document type")
        return []
    texts, why = xmltext.elements(data, opened, text_of)
    if why and data.strip() and name.lower().endswith((".xml", ".rels")):
        found.add(PART_NOT_XML, name)
    return texts


def _own(attributes):
    """{name: value} of an element's attributes (xmltext.elements), each
    name as it's written: one with no prefix is the element's own, and
    x:TargetMode another vocabulary's, not TargetMode again."""
    pairs = iter(attributes)
    return dict(zip(pairs, pairs))


def _named(attributes, wanted):
    """The values of an element's attributes of the name wanted under any
    prefix, for a kind of file whose own are all under one: a prefix
    isn't resolved, so each counts."""
    pairs = iter(attributes)
    return [value.strip() for name, value in zip(pairs, pairs)
            if name.rsplit(":", 1)[-1] == wanted]


def _related(folder, target):
    """The name in the zip, lowercase, of the part a relationship's target
    names from folder, the part's own that has the relationship."""
    from urllib.parse import unquote
    joined = posixpath.join("/" + folder, unquote(target).replace("\\", "/"))
    return posixpath.normpath(joined).lstrip("/").lower()


def _outside(found, kind, target):
    """A relationship to something outside an Office file, by the last word
    of its type: a video that's one of YouTube's or Vimeo's is a notice."""
    import players
    kind = re.sub(r"[^\w.-]", "", kind)[:60]
    if kind == "video" and players.on_video_site(target.strip()):
        found.add(ONLINE_VIDEOS, _cut(target))
    elif kind != "hyperlink":
        found.add(f"outside {kind}", _cut(target))


def _word_video(found, name, values):
    """The HTML Word keeps of an online video's player (wp15:webVideoPr's
    embeddedHtml), which it shows in a window of its own as the video is
    clicked, and which can be any page: one frame of a video of YouTube's
    or Vimeo's, and nothing else a frame could do, is a notice, and
    anything else is a finding."""
    import html
    import players
    code = values.get("embeddedHtml", "")
    if not code.strip():
        return
    frame = ONE_FRAME.fullmatch(code) if len(code) <= NOTE_LIMIT else None
    if frame:
        # Its address as the HTML has it: one a report shows (_cut) has
        # lost what comes before an @, which can be another site's name.
        addresses = [html.unescape(quoted or single) for name, quoted, single
                     in FRAME_ATTRIBUTE.findall(frame.group(1)) if name.lower() == "src"]
        if len(addresses) == 1 and players.on_video_site(addresses[0].strip()) \
                and set(browser_findings(code)) == {PLAYERS}:
            found.add(ONLINE_VIDEOS, _cut(addresses[0]))
            return
    found.add(WORD_VIDEO, name)


def ooxml(path):
    """A Word, PowerPoint, or Excel file's active parts: [(inside, what,
    count, example)]."""
    found = _Finding()
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MEMBERS_LIMIT:
            return [("", MANY_MEMBERS, len(infos), "")]
        named = {}               # what: the parts that are, by their names

        def add(what, name):
            if name.lower() not in named.setdefault(what, set()):
                named[what].add(name.lower())
                found.add(what, name)
        # Each relationship first: a chart's workbook, which Word and
        # PowerPoint keep for its data, is a package in Excel's own format
        # that a chart's relationships name, and no other part's do.
        related, charts = [], set()
        for info in infos:
            low = info.filename.lower()
            if not low.endswith(".rels"):
                continue
            data = _read_member(archive, info)
            if data is None:
                found.add(PART_TOO_BIG, info.filename)
                continue
            folder = posixpath.dirname(posixpath.dirname(info.filename))

            def relation(name, attributes, folder=folder, low=low):
                if name != "relationship":
                    return
                values = _own(attributes)
                kind = values.get("Type", "").strip().rsplit("/", 1)[-1]
                target = values.get("Target", "")
                if values.get("TargetMode", "").strip().lower() == "external":
                    _outside(found, kind, target)
                    return
                part = _related(folder, target)
                if "/charts/_rels/" in low and kind == "package" and part.endswith(".xlsx"):
                    charts.add(part)
                elif kind.lower() in RELATED:
                    related.append((RELATED[kind.lower()], part))
            _part(found, info.filename, data, relation)
        for info in infos:
            name, low = info.filename, info.filename.lower()
            if low.endswith(("vbaproject.bin", "vbadata.xml", "vbaprojectsignature.bin")):
                add("macros", name)
            elif "/macrosheets/" in low:
                add("Excel 4 macro sheets", name)
            elif "/activex/" in low or "/ctrlprops/" in low:
                add("controls", name)
            elif "/embeddings/" in low and low not in charts:
                add("embedded objects", name)
        # An object another part names too is one, a chart's workbook or not.
        for what, part in related:
            add(what, part)
        for info in infos:
            name, low = info.filename, info.filename.lower()
            # An SVG's a picture, stripped or refused as one (check_folder).
            if low.endswith((".rels", ".svg")) or not (
                    low.endswith(".xml") or _part_starts(archive, info)):
                continue
            data = _read_member(archive, info)
            if data is None:
                found.add(PART_TOO_BIG, name)
                continue
            _office_part(found, name, data)
    return found.rows()


def _office_part(found, name, data):
    """What one XML part of an Office file holds, but its relationships."""
    said, instructions = set(), []
    types = name.lower() == "[content_types].xml"

    def opened(element, attributes):
        if element == "ddelink":
            said.add("DDE link")
        elif element == "webvideopr":
            _word_video(found, name, _own(attributes))
        elif element == "oembed":
            _outside_embed(found, _own(attributes))
        for at in range(1, len(attributes), 2):
            value = attributes[at]
            if "ppaction" in value.lower() and PPT_ACTION.search(value):
                said.add("actions that start a program or a macro")
            elif types and re.search("macroEnabled|vbaProject", value, re.I):
                said.add("macros")
            elif attributes[at - 1].rsplit(":", 1)[-1] == "instr":
                instructions.append(value)
    instructions += _part(found, name, data, opened, ("instrtext",))
    words = _field_words(instructions)
    for word in FIELD_WORDS:
        if word in words:
            found.add(f"field {word}", name)
    for what in ("DDE link", "actions that start a program or a macro"):
        if what in said:
            found.add(what, name)
    if "macros" in said:
        found.add("macros", f"declared in {name}")


def _outside_embed(found, values):
    """The address Word gives an online video or another page it shows
    (woe:oembed's oEmbedUrl), as a relationship to it would be."""
    _outside(found, "video", values.get("oEmbedUrl", ""))


def odf(path):
    """An OpenDocument file's active parts."""
    found = _Finding()
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MEMBERS_LIMIT:
            return [("", MANY_MEMBERS, len(infos), "")]
        charts = set()

        def listed(element, attributes):
            if element != "file-entry":
                return
            kinds, paths = _named(attributes, "media-type"), _named(attributes, "full-path")
            if len(paths) == 1 and kinds and all("opendocument.chart" in k for k in kinds):
                charts.add(paths[0].rstrip("/"))
        for info in infos:
            if info.filename == "META-INF/manifest.xml":
                _part(found, info.filename, _read_member(archive, info) or b"", listed)
        names = [i.filename for i in infos]
        # An object is a folder (Object 1/) or, an OLE object, a file
        # (Object 2); a chart is an object of its own kind, accepted.
        objects = sorted({n.split("/", 1)[0] for n in names if n.startswith("Object ")})
        for top in objects:
            if top not in charts:
                found.add("embedded objects", top)
        for info in infos:
            name = info.filename
            top = name.split("/", 1)[0]
            # A library's own lists (script-lc.xml, dialog-lb.xml) hold no
            # code; a module, a dialog, or a script in Scripts/ does.
            if top in ("Basic", "Scripts") and not name.endswith("/") and not re.search(
                    r"/(?:script|dialog)-l[bc]\.xml$", name):
                found.add("macros", name)
            if not name.endswith(".xml") or top in charts or name == "META-INF/manifest.xml":
                continue
            data = _read_member(archive, info)
            if data is None:
                found.add(PART_TOO_BIG, name)
                continue

            def opened(element, attributes, name=name):
                what = ODF_ELEMENTS.get(element)
                if element == "event-listener":
                    # A click on a slide's shape that leads to another
                    # slide is a deck's own.
                    actions = _named(attributes, "action")
                    if not (actions and set(actions) <= ODF_JUMPS) \
                            or _named(attributes, "language") or _named(attributes, "macro-name"):
                        what = "event listeners"
                elif element in ("object", "object-ole"):
                    for href in _named(attributes, "href"):
                        if re.match(r"[a-zA-Z][\w+.-]*:", href) or href.startswith(("/", "..")):
                            found.add("outside objects", _cut(href))
                if what:
                    found.add(what, name)
            _part(found, name, data, opened)
    return found.rows()


def pdf(path, local_links=False):
    """A PDF's active parts: path, a PDF's name or a file object.
    local_links: a link to another PDF beside it (LOCAL_PDF) isn't one,
    as strip_pdf_bytes keeps it; the run's own PDFs are checked so
    (check_folder), where a page's link to a handout is one."""
    import pikepdf
    found, files = _Finding(), _Files()
    counted = set()          # attached files counted, by their object
    begins = _begins(path)
    with pikepdf.open(path) as doc:
        root = doc.Root
        if "/OpenAction" in root:
            action = root.OpenAction
            kind = str(action.get("/S", "")) if isinstance(action, pikepdf.Dictionary) else ""
            if kind and kind != "/GoTo":
                found.add("an action on opening", kind)
        if "/AA" in root:
            found.add("document actions", ", ".join(sorted(str(k) for k in root.AA.keys())))
        names = root.get("/Names")
        if isinstance(names, pikepdf.Dictionary):
            if "/JavaScript" in names:
                found.add("JavaScript", "named scripts")
            if "/EmbeddedFiles" in names:
                formulas = _formula_files(doc, files)
                entries, whole = _name_entries(names.EmbeddedFiles)
                claims = _claims_pdfa4f(root)
                gone = []
                for key, spec in entries:
                    if _kept_file(spec, formulas, files):
                        continue
                    if claims and _is_plain_note(key, spec, files):
                        found.add(PDFA4F_KEPT, PDFA4F_NAME)
                    else:
                        gone.append(spec)
                if not whole or gone:
                    found.add("attached files", "in the name tree")
                counted.update(spec.objgen for spec in gone
                               if isinstance(spec, pikepdf.Object) and spec.is_indirect)
        if "/AcroForm" in root and isinstance(root.AcroForm, pikepdf.Dictionary):
            form = root.AcroForm
            found.add("a form", "with XFA" if "/XFA" in form
                      else f"{len(form.get('/Fields', []))} field(s)")
        # Every dictionary, an indirect object's and those written inside
        # it (an annotation's action is often direct).
        try:
            for obj in doc.objects:
                for here in _nested(obj):
                    if isinstance(here, pikepdf.Dictionary):
                        _pdf_dictionary(here, found, here is obj and obj.is_indirect
                                        and obj.objgen == root.objgen, local_links, counted, files)
        except _Nested:
            found.add(PDF_UNREAD)
        said = _said(doc)
        left, unread = _left_out(path, doc, local_links)
        if left:
            found.add(PDF_LEFT_OUT, ", ".join(left))
        if unread or _given_up(said) or _otherwise(said, begins):
            found.add(PDF_UNREAD)
    return found.rows()


# How many dictionaries and arrays are read of those written inside one
# object of a PDF, one in another to any depth. A tagged book of 1,035
# pages has 990 in its largest, three deep (measured, 2026-12-29).
MOST_NESTED = 1000000
# What qpdf says, among its warnings, where it gives up on an object and
# reads it as nothing at all: one in another past 500 deep, or past
# another of its limits.
GIVEN_UP = re.compile(r"limits error\(|ignoring excessively|giving up on reading")
# What begins a PDF. qpdf looks for it through a file's first kilobyte and
# counts every address in the file from where it is; another reader counts
# from the file's first byte. So a file with bytes before it can hold two
# sets of objects, one for each, and neither reader says a word of it:
# pypdf 6.17 read a script on opening where qpdf 12.4, and so the check,
# read none (measured, 2026-12-30).
PDF_BEGINS = b"%PDF-"
# What qpdf says, among its warnings, where it couldn't follow a PDF's
# table of where its objects are and made one of its own from the objects
# it found, the last of each number. Which of two a reader takes for a
# number, where the table is wrong, is that reader's choice: with one row
# of the table a byte off, pypdf read the object the row was meant for,
# a script on opening in it, and qpdf a later one of its number.
REBUILT = re.compile(r"Attempting to reconstruct cross-reference table")
# What qpdf says where a dictionary gives one key twice: it takes the last
# and says so, and pypdf takes the first, so "/S /JavaScript ... /S /GoTo"
# in an action was a script to the one and a page to go to for the other
# (measured, 2026-12-30).
TWICE = re.compile(r"dictionary has duplicated key")


class _Nested(Exception):
    """An object holds more than MOST_NESTED."""


def _nested(obj):
    """obj, an object of a PDF's, and each dictionary and array written
    inside it, one in another; a reference is left to whoever reads the
    object it names. What's inside one is looked at once the caller has
    done with it, so a caller may take things out as it goes. Raises
    _Nested past MOST_NESTED: what isn't read is never passed over."""
    import pikepdf
    both = (pikepdf.Dictionary, pikepdf.Array)
    if isinstance(obj, pikepdf.Stream):
        obj = obj.stream_dict
    waiting, seen = [obj] if isinstance(obj, both) else [], 0
    while waiting:
        here = waiting.pop()
        seen += 1
        if seen > MOST_NESTED:
            raise _Nested
        yield here
        # keys(), not values(), which pikepdf 9 lacks, and in order: it
        # gives a set, whose order isn't the same from one run to the next.
        inside = [here[key] for key in sorted(here.keys())] \
            if isinstance(here, pikepdf.Dictionary) else list(here)
        waiting += [child for child in reversed(inside)
                    if isinstance(child, both) and not child.is_indirect]


def _begins(given):
    """The first bytes of a PDF, as many as PDF_BEGINS has, where it's
    given by its name or as a file object, which is left where it was."""
    if hasattr(given, "read"):
        at = given.tell()
        try:
            return given.read(len(PDF_BEGINS))
        finally:
            given.seek(at)
    with open(given, "rb") as handle:
        return handle.read(len(PDF_BEGINS))


def _said(doc):
    """What qpdf said of doc as it read it, whose objects have all been
    asked for. Asked once: qpdf gives its warnings and forgets them."""
    return [str(warning) for warning in doc.get_warnings()]


def _given_up(said):
    """Whether qpdf read less of a PDF than the file holds, by what it
    said: an object read as nothing for its size (GIVEN_UP)."""
    return any(GIVEN_UP.search(one) for one in said)


def _otherwise(said, begins):
    """How qpdf read a PDF otherwise than its bytes say, or "": from a
    header that isn't the file's first bytes (begins against PDF_BEGINS),
    by a table of its own making (REBUILT, in what it said), or with the
    second of a key's two values (TWICE). What it read is whole; another
    reader may read something else."""
    if begins != PDF_BEGINS:
        return "bytes before its header"
    if any(REBUILT.search(one) for one in said):
        return "a table of objects that couldn't be followed"
    if any(TWICE.search(one) for one in said):
        return "a dictionary that gives one key twice"
    return ""


# An object's header, "4 0 obj", wherever it stands in a PDF's bytes: what
# a reader that looks through the file for an object goes by. pypdf looks
# so for any object its table doesn't give it.
_OBJECT_AT = re.compile(rb"(?<![0-9])([0-9]{1,20})[\x00\t\n\x0b\x0c\r ]+([0-9]{1,10})"
                        rb"[\x00\t\n\x0b\x0c\r ]+obj")
# Where a stream's dictionary ends and its bytes begin.
_STREAM_AT = re.compile(rb">>[\x00\t\n\x0b\x0c\r ]*stream(?=[\r\n])")
# What's read of the objects a PDF's table leaves out: how many, how much
# of each, and how much in all. A file saved over and over after pages
# were taken out of it has some thousands, a few hundred bytes each but
# for their streams, which aren't read.
LEFT_OUT_MOST = 100000
LEFT_OUT_EACH = 1024 * 1024
LEFT_OUT_BYTES = 64 * 1024 * 1024
PDF_LEFT_OUT = "what can run in an object the PDF's table of objects leaves out"
PDF_AGAIN = "a PDF written again as it was read"


@contextlib.contextmanager
def _bytes_of(given):
    """A PDF's bytes, to look through: given is its bytes, its name, or a
    file object, which is left where it was. A file on disk is mapped,
    not read in."""
    if isinstance(given, (bytes, bytearray, memoryview)):
        yield given
        return
    with contextlib.ExitStack() as opened:
        handle = given if hasattr(given, "read") else opened.enter_context(open(given, "rb"))
        try:
            mapped = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
        except (AttributeError, OSError, ValueError, io.UnsupportedOperation):
            at = handle.tell()
            try:
                handle.seek(0)
                yield handle.read()
            finally:
                handle.seek(at)
            return
        with mapped:
            yield mapped


def _left_out(given, doc, local_links):
    """(what, unread): what can run in the objects doc's table leaves out,
    as findings, and whether one of them couldn't be read. qpdf reads an
    object its table marks free, gives no address, or doesn't list as
    nothing at all; pypdf looks through the file for its header and reads
    what follows, so a reference to object 4, with "4 0 obj" somewhere in
    the bytes, is a script on opening to the one and nothing to the other
    (measured, 2026-12-30). Each such object, by its number and
    generation, is read here as qpdf reads an object, from a PDF made of
    them alone with a table that names each, the first of a number under
    that number as pypdf takes it and any other under a number of its
    own, and asked what any other object is asked (_pdf_dictionary). A
    stream is read as its dictionary. One that can't be read, an object
    stream, whose objects aren't looked at, and more of them than
    LEFT_OUT_MOST or LEFT_OUT_BYTES are a PDF that wasn't read whole."""
    import pikepdf
    live = {obj.objgen for obj in doc.objects if obj is not None}
    found = _Finding()
    with _bytes_of(given) as data:
        taken, size, last = [], 0, None
        for header in _OBJECT_AT.finditer(data):
            if last is not None:
                taken.append(last + (header.start(),))
                last = None
            number, generation = int(header.group(1)), int(header.group(2))
            if (number, generation) in live:
                continue
            if number > 2000000000 or generation > 65535 or len(taken) >= LEFT_OUT_MOST:
                return found, True
            last = (number, generation, header.end())
        if last is not None:
            taken.append(last + (len(data),))
        if not taken:
            return found, False
        scratch, rows, used = [b"%PDF-1.7\n"], [], set()
        at, spare = len(scratch[0]), max(number for number, _, _, _ in taken) + 1
        for number, generation, begins, ends in taken:
            body = bytes(data[begins:min(ends, begins + LEFT_OUT_EACH)])
            stream = _STREAM_AT.search(body)
            if stream:
                body = body[:stream.start() + 2]
            size += len(body)
            if size > LEFT_OUT_BYTES:
                return found, True
            if (number, generation) in used:
                number, generation, spare = spare, 0, spare + 1
            used.add((number, generation))
            text = b"%d %d obj\n%s\nendobj\n" % (number, generation, body)
            rows.append((number, b"%d 1\n%010d %05d n \n" % (number, at, generation)))
            scratch.append(text)
            at += len(text)
    for number, body in ((spare, b"<< /Type /Catalog /Pages %d 0 R >>" % (spare + 1)),
                         (spare + 1, b"<< /Type /Pages /Kids [] /Count 0 >>")):
        text = b"%d 0 obj\n%s\nendobj\n" % (number, body)
        rows.append((number, b"%d 1\n%010d 00000 n \n" % (number, at)))
        scratch.append(text)
        at += len(text)
    scratch.append(b"xref\n0 1\n0000000000 65535 f \n" + b"".join(row for _, row in sorted(rows))
                   + b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
                   % (spare + 2, spare, at))
    files, unread = _Files(), False
    try:
        with pikepdf.open(io.BytesIO(b"".join(scratch))) as left:
            for obj in left.objects:
                if obj is None:             # written as nothing: null
                    continue
                if isinstance(obj, pikepdf.Dictionary) and str(obj.get("/Type", "")) == "/ObjStm":
                    unread = True
                for here in _nested(obj):
                    if isinstance(here, pikepdf.Dictionary):
                        _pdf_dictionary(here, found, False, local_links, set(), files)
            unread = unread or bool(left.get_warnings())
    except (pikepdf.PdfError, _Nested):
        unread = True
    return found, unread


class _Files:
    """What's been asked of one PDF's attached files and addresses, so
    that each is read once, however many tags, names, and links share it;
    and how many more of the files' bytes are read. A formula's file named
    a hundred times by one tag, a PDF of 1,324 bytes, took 90 seconds
    (measured, 2026-12-29)."""

    def __init__(self):
        self.told, self.room = {}, ATTACHED_MOST

    def ask(self, question, obj, *rest):
        """question's answer about obj, a PDF's object (question(obj,
        *rest, files=self)), asked once for one that's shared."""
        import pikepdf
        if not (isinstance(obj, pikepdf.Object) and obj.is_indirect):
            return question(obj, *rest, files=self)
        key = (question, obj.objgen) + rest
        if key not in self.told:
            self.told[key] = question(obj, *rest, files=self)
        return self.told[key]

    def read(self, stream, limit):
        """An attached file's bytes, unpacked no further than limit
        (bags.read_stream), whatever the stream says of its own length, or
        None where that isn't all of them, or it can't be read."""
        try:
            if int(stream.stream_dict.get("/Length", 0)) > 4 * limit:
                return None
            data, whole = bags.read_stream(stream, min(limit, self.room))
        except Exception:
            return None
        self.room -= len(data)
        return data if whole else None


# The most of a PDF's attached files that's read in all, unpacked: a book
# of 434 pages and 4,521 formulas has 1.5 MB.
ATTACHED_MOST = 64 * 1024 * 1024


def _pdf_dictionary(obj, found, is_root, local_links, counted, files):
    if "/AF" in obj:
        _attached(obj, is_root, found, counted, files)
    kind = str(obj.get("/S", ""))
    if kind in PDF_ACTIONS and not (local_links and _local_link(obj, files)):
        found.add(f"{kind[1:]} actions")
    elif _script_link(obj, files):
        found.add(SCRIPT_LINKS)
    subtype = str(obj.get("/Subtype", ""))
    if subtype in PDF_ANNOTATIONS:
        found.add(f"{subtype[1:]} annotations")
    if "/AA" in obj and not is_root:
        found.add("actions on a page, a field, or an annotation")


# A formula's MathML as LaTeX's tagging attaches it: a file spec a
# structure element's /AF names, listed in the name tree too, its file's
# type MathML, its name a plain one ending .xml, and what it holds MathML
# (its root math, in MathML's namespace) in which the markup check finds
# nothing, which the tagging gives a formula for assistive technology.
# Another attached file, or one under another name, type, or content (an
# XHTML page with a script under a formula's name, which a browser runs
# when a reader opens it), is counted and taken out as any other.
FORMULA_FILE = re.compile(r"[\w.-]{1,100}\.xml\Z")
MATHML = "/application/mathml+xml"
MATHML_ROOT = re.compile(rb"(?:\xef\xbb\xbf)?\s*(?:<\?xml\b[^>]*\?>\s*)?"
                         rb"<(?:([\w.-]+):)?math\b[^>]*?\bxmlns(?::([\w.-]+))?\s*=\s*"
                         rb"[\"']http://www\.w3\.org/1998/Math/MathML[\"']")
# The most of a formula's file that's read: a formula's MathML is small.
FORMULA_LIMIT = 1024 * 1024


def _formula_files(doc, files):
    """The objects (objgen) of the file specs that are a formula's MathML."""
    import pikepdf
    kept = set()
    for obj in doc.objects:
        if not isinstance(obj, pikepdf.Dictionary) or str(obj.get("/Type", "")) != "/StructElem":
            continue
        for spec in _af_specs(obj.get("/AF")) or []:
            if files.ask(_is_formula_file, spec):
                kept.add(spec.objgen)
    return kept


def _is_formula_file(spec, files):
    import pikepdf
    if not isinstance(spec, pikepdf.Dictionary) or not spec.is_indirect \
            or any(key in spec for key in ("/FS", "/RF", "/Thumb")):
        return False
    names = [spec.get(key) for key in ("/F", "/UF", "/DOS", "/Mac", "/Unix") if key in spec]
    held = spec.get("/EF")
    if not names or not isinstance(held, pikepdf.Dictionary) or not held.keys():
        return False
    return all(isinstance(name, pikepdf.String) and FORMULA_FILE.match(str(name))
               for name in names) \
        and all(isinstance(held[key], pikepdf.Stream)
                and str(held[key].stream_dict.get("/Subtype", "")) == MATHML
                and files.ask(_is_mathml, held[key])
                for key in held.keys())


def _is_mathml(stream, files):
    """Whether an embedded file holds MathML alone: its root math, in
    MathML's namespace, its prefix the one it declares, and nothing the
    markup check finds, read to FORMULA_LIMIT and unpacked no further."""
    data = files.read(stream, FORMULA_LIMIT)
    if data is None:
        return False
    root = MATHML_ROOT.match(data)
    if not root or root.group(1) != root.group(2):
        return False
    # Presentation MathML has no need of a <style>, which a browser reads
    # as markup inside <math> where a processor puts the formula in a page.
    if re.search(rb"<(?:[\w.-]+:)?style\b", data, re.I):
        return False
    return markup_bytes(data, html=True, xml=True) == []


def _name_entries(tree, depth=0, seen=None):
    """([(key, value)], whole) of a name tree: whole, False where it's
    one the reading doesn't follow all of (too deep, too many, or not a
    tree: a branch met again (seen), which could be the tree itself, and
    then each level would have the last one's branches over again)."""
    import pikepdf
    seen = set() if seen is None else seen
    if not isinstance(tree, pikepdf.Dictionary) or depth > 8 \
            or tree.is_indirect and tree.objgen in seen:
        return [], False
    if tree.is_indirect:
        seen.add(tree.objgen)
    entries, whole = [], True
    flat = tree.get("/Names")
    if flat is not None:
        if not isinstance(flat, pikepdf.Array) or len(flat) % 2 or len(flat) > 20000:
            return [], False
        entries += [(flat[i], flat[i + 1]) for i in range(0, len(flat), 2)]
    kids = tree.get("/Kids")
    if kids is not None:
        if not isinstance(kids, pikepdf.Array) or len(kids) > 1000:
            return entries, False
        for kid in kids:
            more, all_read = _name_entries(kid, depth + 1, seen)
            entries += more
            whole = whole and all_read
    return entries, whole


def _kept_file(spec, formulas, files):
    """Whether a file the name tree lists is kept: a formula's MathML
    (formulas, _formula_files) or a known file LaTeX lists there."""
    import pikepdf
    return isinstance(spec, pikepdf.Dictionary) and spec.is_indirect \
        and (spec.objgen in formulas or files.ask(_is_known_file, spec, "names"))


# A formula's TeX source, as LaTeX's tagging attaches it beside the
# MathML: on the formula's tag alone, not in the name tree, its type
# TeX's, its relationship Source, its name the one tagging gives it, and
# nothing in it the markup check finds.
TEX_SOURCE_FILE = re.compile(r"tag-AFfile\d{1,9}\.tex\Z")
TEX_SOURCE = "/application/x-tex"

# Files LaTeX attaches, known by their bytes: lib/known-attachments.yaml,
# which lib/knownattachments.py reads and util/known-attachments.py adds
# to, as {digest: (name, type, relationship, place)}, read once a run
# (known_files). tagpdf, from 0.99o, attaches two style files to the
# document, for HTML derived from the PDF, which a processor puts in the
# derived page's head as they are; the PDF management code attaches a
# note to a PDF/A-4f document with nothing else attached, which that
# standard asks for. A file of one of these names with other bytes, a
# type, or a place is counted and taken out as any other: a book's
# preamble can attach its own file under any name (tagpdf's
# css-list-add).
KNOWN_FILES = {}


def known_files():
    """KNOWN_FILES, read from the list the first time it's asked for;
    knownattachments.Problem where the list doesn't read as one."""
    if not KNOWN_FILES:
        import knownattachments
        KNOWN_FILES.update(knownattachments.table(knownattachments.read()))
    return KNOWN_FILES


# The most of a known file that's read: each is under 2 KB.
KNOWN_LIMIT = 64 * 1024

# A PDF/A-4f file holds at least one attached file, in its name tree.
# Where the strip takes out every file a PDF that declares PDF/A-4f
# listed there (LaTeX's own note among them, where its text isn't one
# the list knows), this note takes their place, so the PDF's claim still
# holds; it's in lib/known-attachments.yaml, so the check keeps it.
PDFA4F_NOTE = (b"The document was declared to be of type PDF/A-4f but hasn't any "
               b"attachments. TextbookImprover therefore added this dummy file.")
PDFA4F_NAME = "pdf-A4f.txt"
PDFA4F_KEY = "pdf-A4f"
PDFA4F_DESC = "note about PDF/A-4F"
# A note of that shape whose words the list doesn't have, plain text in
# a PDF that declares PDF/A-4f (_is_plain_note), is kept by both options
# and named as a notice, never counted as an attached file: what each
# says of it, and neither stops for it.
PDFA4F_KEPT = "a PDF/A-4f note in words the list doesn't have"
# A book's embedded player: an <iframe> of an https: address or the book's
# own (a relative one), with no page of its own (srcdoc), which a run
# writes from a page as target-blocks.lua does (frame_address). The
# player's page runs its host's scripts in a frame of the host's own,
# not in the book's page, so it's kept under both options and listed.
PLAYERS = "embedded players, frames of an https: or the book's own address"
# An online video in a PowerPoint deck or a Word file: the program shows
# the site's own player, which runs the site's scripts in a window of the
# site's own, as a page's player does, so it's kept and listed too. It's
# one of the two sites whose player a page is given (players.YOUTUBE and
# VIMEO): any other address a file has the program fetch is found.
ONLINE_VIDEOS = "online videos, at an https: address of YouTube's or Vimeo's"
# One <iframe>, each attribute's value in quotes, so that every parser
# reads the same attributes in it.
ONE_FRAME = re.compile(r"""\s*<iframe((?:\s+[a-z][\w-]*(?:\s*=\s*(?:"[^"]*"|'[^']*'))?)*)"""
                       r"""\s*/?>\s*(?:</iframe\s*>\s*)?""", re.I | re.A)
FRAME_ATTRIBUTE = re.compile(r"""\s([a-z][\w-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I | re.A)
WORD_VIDEO = "an online video's HTML that's more than a player of YouTube's or Vimeo's"
NOTICES = (PDFA4F_KEPT, PLAYERS, ONLINE_VIDEOS)
# What a frame may be given of the browser by its allow attribute: what
# YouTube's and Vimeo's embed codes ask for. The rest (the camera, the
# microphone, the reader's location) the browser asks the reader for in
# the name of the page's host, and a grant is the host's, so a frame in
# another book there has it unasked. allowpaymentrequest and
# allowusermedia are older attributes that grant as allow does.
PLAYER_FEATURES = ("accelerometer", "autoplay", "clipboard-write", "encrypted-media",
                   "fullscreen", "gyroscope", "picture-in-picture", "web-share")
FRAME_GRANTS = ("allowpaymentrequest", "allowusermedia")
GRANTED = "frames given more of the browser than a player needs (allow)"
# The class --active-content strip gives a page's frame (html-raw.lua's
# div of class embed) whose allow it held: target-blocks.lua writes the
# frame's link beside it, so a reader can open what it shows at its own
# address, where the browser asks for the camera in that site's name.
HELD_CLASS = "allow-held"
# Referrer policies that send a site the page links to or loads from its
# whole address, path and query, where a browser's default sends its
# origin alone; always is a <meta>'s old name for unsafe-url. And a
# link's ping, the addresses told of each click on it.
WHOLE_ADDRESS = ("unsafe-url", "no-referrer-when-downgrade", "always")
REFERRERS = "referrer policies that send another site the page's whole address"
PINGS = "links that report each click to another address (ping)"
# The most of such a note, or of a Word video's HTML, that's read: LaTeX's
# is 115 bytes, and YouTube's own code for a frame some 400.
NOTE_LIMIT = 4096
PDFA_PART = re.compile(r"<pdfaid:part>\s*4\s*</pdfaid:part>|\bpdfaid:part\s*=\s*[\"']4[\"']")
PDFA_F = re.compile(r"<pdfaid:conformance>\s*[fF]\s*</pdfaid:conformance>"
                    r"|\bpdfaid:conformance\s*=\s*[\"'][fF][\"']")


def _claims_pdfa4f(root):
    """Whether a PDF's XMP metadata declares PDF/A-4f (pdfaid:part 4,
    pdfaid:conformance F), its packet read to 4 MB and unpacked no
    further (bags.read_stream): unpacked whole and then cut, a packet of
    522 KB in the file cost each run 1.2 GB (measured, 2026-12-23, 512 MB
    of spaces)."""
    import pikepdf
    stream = root.get("/Metadata")
    if not isinstance(stream, pikepdf.Stream):
        return False
    try:
        if int(stream.stream_dict.get("/Length", 0)) > 4 * 1024 * 1024:
            return False
        packet = bags.read_stream(stream, 4 * 1024 * 1024)[0].decode("utf-8", "replace")
    except Exception:
        return False
    return bool(PDFA_PART.search(packet) and PDFA_F.search(packet))


def _is_plain_note(key, spec, files):
    """Whether a name tree's entry is a PDF/A-4f note in plain text: the
    key pdf-A4f, a file spec named pdf-A4f.txt alone, AFRelationship
    Unspecified, one embedded file of type text/plain, under NOTE_LIMIT,
    that reads as UTF-8 text with no control character but a line's end
    or a tab, no < or >, and nothing the markup check finds. Whether the
    PDF declares PDF/A-4f is its caller's to ask (_claims_pdfa4f)."""
    import pikepdf
    if not isinstance(key, pikepdf.String) or bytes(key) != PDFA4F_KEY.encode():
        return False
    found = files.ask(_spec_files, spec, NOTE_LIMIT)
    if found is None or str(spec.get("/AFRelationship", "")) != "/Unspecified":
        return False
    names, streams = found
    if any(name != PDFA4F_NAME for name in names) or not streams:
        return False
    for kind, data in streams:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        if kind != "/text/plain" or not text.strip() or "<" in text or ">" in text \
                or any(ord(c) < 32 and c not in "\n\r\t" or 127 <= ord(c) < 160
                       for c in text) or markup_bytes(data, xml=False):
            return False
    return True


def _note_date(specs):
    """The date for the PDF/A-4f note's /Params /ModDate: a taken-out
    file's own, where one gives it as a date; else SOURCE_DATE_EPOCH's
    day, or today's, in UTC."""
    import pikepdf
    import time
    for spec in specs:
        try:
            for key in sorted(spec.EF.keys()):
                date = str(spec.EF[key].stream_dict.Params.ModDate)
                if re.match(r"D:\d{8}", date):
                    return date
        except Exception:
            continue
    import tiversion
    moment = tiversion.epoch()
    return time.strftime("D:%Y%m%d", time.gmtime(int(time.time()) if moment is None else moment))


def _pdfa4f_note(doc, date):
    """(key, file spec) of TextbookImprover's PDF/A-4f note, made in doc
    as LaTeX makes its own: text/plain, Unspecified, with a description."""
    import pikepdf
    stream = pikepdf.Stream(doc, PDFA4F_NOTE)
    stream.Type = pikepdf.Name.EmbeddedFile
    stream.Subtype = pikepdf.Name("/text/plain")
    stream.Params = pikepdf.Dictionary(ModDate=pikepdf.String(date))
    stream = doc.make_indirect(stream)
    spec = doc.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Filespec, F=pikepdf.String(PDFA4F_NAME),
        UF=pikepdf.String(PDFA4F_NAME), Desc=pikepdf.String(PDFA4F_DESC),
        AFRelationship=pikepdf.Name.Unspecified, EF=pikepdf.Dictionary(F=stream, UF=stream)))
    return pikepdf.String(PDFA4F_KEY), spec


def _spec_files(spec, limit, files):
    """[(names, [(type, bytes)])] of a plain file spec: an indirect one
    with no file system, related files, or thumbnail, its names strings,
    its embedded files streams each read to limit; None for any other."""
    import pikepdf
    if not isinstance(spec, pikepdf.Dictionary) or not spec.is_indirect \
            or any(key in spec for key in ("/FS", "/RF", "/Thumb")):
        return None
    names = [spec.get(key) for key in ("/F", "/UF", "/DOS", "/Mac", "/Unix") if key in spec]
    held = spec.get("/EF")
    if not names or not all(isinstance(name, pikepdf.String) for name in names) \
            or not isinstance(held, pikepdf.Dictionary) or not held.keys():
        return None
    streams = []
    for key in sorted(held.keys()):
        stream = held[key]
        if not isinstance(stream, pikepdf.Stream):
            return None
        data = files.read(stream, limit)
        if data is None:
            return None
        streams.append((str(stream.stream_dict.get("/Subtype", "")), data))
    return [str(name) for name in names], streams


def _is_tex_source(spec, files):
    """Whether a tag's attached file is a formula's TeX source as LaTeX's
    tagging attaches it (TEX_SOURCE_FILE)."""
    found = _spec_files(spec, FORMULA_LIMIT, files)
    if found is None or str(spec.get("/AFRelationship", "")) != "/Source":
        return False
    names, streams = found
    return all(TEX_SOURCE_FILE.match(name) for name in names) \
        and all(kind == TEX_SOURCE and markup_bytes(data, xml=False) == []
                for kind, data in streams)


def _is_known_file(spec, place, files):
    """Whether a file spec is one LaTeX attaches whose every embedded
    file's bytes are a known release's (known_files), under that file's
    name, type, and relationship, where it hangs: place, "document" (the
    catalog's /AF) or "names" (the name tree)."""
    import hashlib
    found = files.ask(_spec_files, spec, KNOWN_LIMIT)
    if found is None:
        return False
    names, streams = found
    for kind, data in streams:
        known = known_files().get(hashlib.sha256(data).hexdigest())
        if known is None or known[3] != place or kind != known[1] \
                or str(spec.get("/AFRelationship", "")) != known[2] \
                or any(name != known[0] for name in names):
            return False
    return True


def _af_specs(value):
    """The file specs an /AF value names, or None where it's neither an
    array nor a dictionary, or names more than 100."""
    import pikepdf
    if isinstance(value, pikepdf.Dictionary):
        return [value]
    if isinstance(value, pikepdf.Array) and len(value) <= 100:
        return list(value)
    return None


def _kept_af(holder, spec, is_root, files):
    """Whether a file an object's /AF names is kept: on a tag, a
    formula's MathML or TeX source; on the document, a known file
    (_is_known_file); none elsewhere."""
    if str(holder.get("/Type", "")) == "/StructElem":
        return files.ask(_is_formula_file, spec) or files.ask(_is_tex_source, spec)
    if is_root:
        return files.ask(_is_known_file, spec, "document")
    return False


def _attached(holder, is_root, found, counted, files):
    """The files holder's /AF names that are kept (_kept_af), each other
    one counted in found once in the PDF, wherever it's named (counted,
    the objects already counted, the name tree's among them); None
    where /AF is one that isn't read (_af_specs), counted as one."""
    specs = _af_specs(holder.get("/AF"))
    if specs is None:
        found.add("attached files", _af_place(holder, is_root))
        return None
    kept = []
    for spec in specs:
        if _kept_af(holder, spec, is_root, files):
            kept.append(spec)
            continue
        key = spec.objgen if spec.is_indirect else None
        if key is None or key not in counted:
            found.add("attached files", _af_place(holder, is_root))
            if key is not None:
                counted.add(key)
    return kept


def _af_place(holder, is_root):
    if is_root:
        return "attached to the document"
    kind = str(holder.get("/Type", ""))
    return {"/StructElem": "attached to a tag", "/Page": "attached to a page",
            "/Annot": "attached to an annotation"}.get(kind, "attached to an object")


# Elements whose start and end tags go, what they hold kept as text (a
# frame's or an object's fallback, a form's fields), and those that go
# with all they hold.
DROPPED_TAGS = ("iframe", "frame", "frameset", "object", "embed", "applet", "portal", "form",
                "base")
DROPPED_WHOLE = ("script", "foreignobject")
# A picture's own data: address, which a browser shows as a picture
# (<img>), running nothing in it, an SVG's script among what it doesn't.
PICTURE_DATA = re.compile(r"\s*data:image/", re.I)


def _script_address(value):
    plain = re.sub(r"[\x00-\x20]", "", value or "").lower()
    return plain.startswith(SCRIPT_SCHEMES)


def _own_or_https(address):
    """Whether an address, as a browser reads it, is https: or has no
    scheme (the book's own), as target-blocks.lua's frame_address has it."""
    plain = re.sub(r"[\x00-\x20]", "", address or "").lower()
    scheme = re.match(r"([a-z][a-z0-9+.-]*):", plain)
    return bool(plain) and (scheme is None or scheme.group(1) == "https")


def _player(tag, attrs):
    """Whether a start tag is a book's embedded player (PLAYERS): an
    <iframe> whose address, as a browser reads it, is https: or has no
    scheme, as target-blocks.lua's frame_address has it, with no srcdoc.
    A presentation's has its address in data-src, which reveal.js makes
    its src when its slide is shown."""
    if _local(tag) != "iframe":
        return False
    values = {_local(name): value for name, value in attrs}
    addresses = [values[name] for name in ("src", "data-src") if name in values]
    return ("srcdoc" not in values and bool(addresses)
            and all(_own_or_https(address) for address in addresses))


def _written_picture(tag, attrs):
    """Whether a start tag in a page the run wrote is a picture as Pandoc's
    HTML and EPUB writers write one whose file isn't a picture's kind (a
    PDF, an EPS): an <embed> of the picture's address, here an https: one
    or the book's own. The page's check passed the picture by its address;
    a book's own file is one the part's report checked."""
    return _local(tag) == "embed" and _own_or_https(dict(attrs).get("src"))


def _local(name):
    """An element's or an attribute's name without its prefix, in
    lowercase: svg:script is a script wherever svg: is bound, and
    xlink:href, or x:href, an address."""
    return (name or "").lower().rsplit(":", 1)[-1]


def _features(value):
    """The features an allow attribute names, lowercased, in order, once
    each: each directive's first word."""
    return list(dict.fromkeys(part.split()[0].lower() for part in (value or "").split(";")
                              if part.split()))


def _active_attribute(tag, name, value):
    """What an attribute does that a page has no need of, or None."""
    name = _local(name)
    if name.startswith("on") and len(name) > 2:
        return "event handlers", f"{name} on <{tag}>"
    if name == "srcdoc":
        return "frames' own pages (srcdoc)", f"srcdoc on <{tag}>"
    if name == "allow":
        more = [feature for feature in _features(value) if feature not in PLAYER_FEATURES]
        return (GRANTED, _cut(f"{', '.join(more)} on <{tag}>")) if more else None
    if name in FRAME_GRANTS:
        return GRANTED, f"{name} on <{tag}>"
    if name == "referrerpolicy" and (value or "").strip().lower() in WHOLE_ADDRESS:
        return REFERRERS, _cut(f"{value.strip()} on <{tag}>")
    if name == "ping" and (value or "").strip():
        return PINGS, f"ping on <{tag}>"
    # A picture's own data: address, which an <img> or an SVG's <image>
    # shows as a picture, running nothing in it.
    if _local(tag) in ("img", "image") and name in ("src", "href") \
            and PICTURE_DATA.match(value or ""):
        return None
    if (name in URL_ATTRIBUTES or (name or "").lower() in URL_ATTRIBUTES) and value \
            and _script_address(value):
        return "script addresses", f"{name} on <{tag}>"
    return None


def _held(name, value):
    """What --active-content strip keeps of an attribute _active_attribute
    names: a frame's allow held to PLAYER_FEATURES, each for the frame's
    own address (no list of others); None, where it goes whole."""
    if _local(name) != "allow":
        return None
    return "; ".join(f for f in _features(value) if f in PLAYER_FEATURES) or None


def _referrer_meta(tag, attrs):
    """Whether a start tag is a <meta> that sets the page's referrer policy
    to one that sends its whole address (WHOLE_ADDRESS)."""
    values = {_local(name): value for name, value in attrs}
    return _local(tag) == "meta" and (values.get("name") or "").strip().lower() == "referrer" \
        and (values.get("content") or "").strip().lower() in WHOLE_ADDRESS


def _first(attrs, name):
    """An attribute's value among a start tag's (name, value) pairs, the
    first of its name, which is the one a browser keeps where a tag gives
    a name twice; None where it has none."""
    for given, value in attrs:
        if given == name:
            return value
    return None


def _tag_findings(found, tag, attrs, written=False):
    """What a start tag holds that can run, added to found: tag its name,
    attrs its (name, value) pairs; written, in a page the run wrote, where
    a picture Pandoc writes as an <embed> is the picture (_written_picture).

    Every kind the cleaner takes out by a tag's name (_Cleaner._tag) is
    named here too: the cleaner reads as HTMLParser does, for which a
    <style>'s content is text, and inside an SVG or a MathML a browser
    reads it as markup, which a <p> there leaves, so
    <math><style><p><base href=...> held a <base> only this reading, of
    the browser's tree, could find (measured, 2026-12-18)."""
    tag = _local(tag)
    if tag == "script":
        src = dict(attrs).get("src")
        found.add("scripts", _cut(src) if src else "written inline")
    elif _player(tag, attrs):
        values = dict(attrs)
        found.add(PLAYERS, _cut(values.get("src") or values.get("data-src") or ""))
    elif written and _written_picture(tag, attrs):
        pass
    elif tag in ("iframe", "frame", "object", "embed", "applet", "portal", "frameset"):
        found.add(f"embedded {tag} elements", _cut(dict(attrs).get("src")
                                                   or dict(attrs).get("data") or ""))
    elif tag == "form":
        found.add("forms", _cut(dict(attrs).get("action") or ""))
    elif tag == "foreignobject":
        found.add("foreignObject elements, which can hold a page's markup")
    elif tag in ("set", "animate") and _local(dict(attrs).get("attributename")) == "href":
        found.add("animations that set a link")
    elif tag == "meta" and (_first(attrs, "http-equiv") or "").lower() == "refresh":
        # Whatever its content: a browser takes what follows the delay for
        # the address with "url=" before it or without (Chromium 158,
        # measured 2026-12-18; the HTML Standard's shared declarative
        # refresh steps are where it's given), so
        # content="0;https://elsewhere.example/" sends the reader there as
        # content="0;url=..." does.
        found.add("a refresh that sends the reader elsewhere",
                  _cut(_first(attrs, "content") or ""))
    elif tag == "base":
        # Wherever it is in the page, a <base> gives every relative address
        # after it the place it names: a presentation's own scripts, which
        # come after its slides, were asked of it (Chromium 158, measured
        # 2026-12-18).
        found.add("base elements", _cut(_first(attrs, "href") or ""))
    elif _referrer_meta(tag, attrs):
        found.add(REFERRERS, _cut(f"{dict(attrs).get('content', '').strip()} in <meta>"))
    for name, value in attrs:
        said = _active_attribute(tag, name, value)
        if said and said[0] != "frames' own pages (srcdoc)":
            found.add(*said)


# A style sheet in XSLT, and an XML file's instruction that names one: a
# browser that runs XSLT shows what the style sheet makes of the file, and
# what it makes is named by no tag here (<xsl:element name="script"> writes
# a script), so neither is read for what it would make, and each is a
# finding as it is. An instruction that says it names CSS is a style
# sheet's link, as a page has. Chrome's stable releases stopped running
# XSLT with 158, by its plan of 2025 (a stylesheet's script didn't run in
# Chromium 158; measured, 2026-12-18); other browsers weren't tried.
XSLT_NAMESPACE = "http://www.w3.org/1999/XSL/Transform"
XSLT = ("XSLT, a style sheet that makes markup, or a file's instruction to show it through "
        "one: what it makes can't be read here")
XSLT_INSTRUCTION = re.compile(r"xml-stylesheet\b", re.I)
_PSEUDO = re.compile(r"""\s+([^\s=?"'<>]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def _names_css(data):
    """Whether a style sheet's instruction, its text from xml-stylesheet
    on, says it names CSS: read as the instruction's own rules read it,
    name="value" after name="value" to its end and nothing else, with one
    type, text/css. Told by those words anywhere in it, an instruction
    that named CSS inside another value, and XSLT as its type
    (alternate="type='text/css'" type="text/xsl"), passed as a style
    sheet's link (measured, 2026-12-30)."""
    rest = data[XSLT_INSTRUCTION.match(data).end():]
    types, at = [], 0
    one = _PSEUDO.match(rest, at)
    while one:
        if one.group(1) == "type":
            types.append((one.group(2) or one.group(3) or "").strip().lower())
        at = one.end()
        one = _PSEUDO.match(rest, at)
    return rest[at:].strip() in ("", "?") and types == ["text/css"]

# An escape sequence of ISO 2022's: a browser given no charset in a
# page's header reads the page in the encoding the page names, and
# ISO-2022-JP changes character sets at an escape sequence. After
# ESC $ B each two bytes are one character, a quote and a > among them,
# so what this module reads as the end of an element and the words after
# it, a browser reads as that element's attributes (an event handler ran
# so in Chromium 158, from a page, from a book's own template with a
# Markdown page of words alone, and from an SVG's XML declaration;
# measured, 2026-12-18). Without such a sequence a page reads the same
# in both, whatever encoding it names, so the sequence is the finding,
# in a page's words and attributes, in raw HTML, and in a file's bytes;
# a strip takes every escape character out of what holds one. The
# sequences: an escape and a byte that designates a character set or
# shifts to one ($ ( ) * + - . / N O n o | } ~), but ESC ( B, which only
# returns to ASCII, and so not a terminal's ESC [ either.
SWITCH = ("an escape sequence that changes a browser's character set (ISO-2022-JP), after "
          "which it reads other markup than this check")
ISO2022_SWITCH = re.compile("\x1b(?:\\((?!B)|[$)*+\\-./NOno|}~])")
ISO2022_SWITCH_BYTES = re.compile(b"\x1b(?:\\((?!B)|[$)*+\\-./NOno|}~])")
UNREAD_ENCODING = "markup in an encoding this check can't read"


def _switches(text):
    """How many of ISO 2022's switching sequences text (or bytes) holds."""
    if isinstance(text, bytes):
        return len(ISO2022_SWITCH_BYTES.findall(text)) if b"\x1b" in text else 0
    return len(ISO2022_SWITCH.findall(text)) if "\x1b" in text else 0


def _switch_shown(text):
    """The first switching sequence in text and a little after it, its
    escape character written ESC, for a report: the character itself
    shows as nothing."""
    at = ISO2022_SWITCH.search(text).start()
    return text[at:at + 24].replace("\x1b", "ESC ").strip()[:40]


def _unread_why(data):
    """What to call bytes _markup_text gives no text for."""
    return SWITCH if _switches(data) else UNREAD_ENCODING


class _Markup(HTMLParser):
    """A page's or an SVG's active parts, by its tags and attributes, and
    XSLT (XSLT)."""

    def __init__(self, written=False):
        super().__init__(convert_charrefs=True)
        self.found = _Finding()
        self.written = written

    def handle_starttag(self, tag, attrs):
        _tag_read(self.found, tag, attrs, self.written)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_pi(self, data):
        if XSLT_INSTRUCTION.match(data) and not _names_css(data):
            self.found.add(XSLT, _cut(data.rstrip("?").strip()))

    def unknown_decl(self, data):
        pass


# What an XML parser makes of markup that HTMLParser, which reads it
# above, doesn't. The content of a <style>, a <title>, a <textarea>, an
# <xmp>, a <noembed>, a <noframes>, or a <plaintext> is text to a browser
# reading a page, and to HTMLParser, and markup to an XML parser, which
# has no such element. An EPUB's reader is an XML parser for a page,
# whatever the page's name, and so is a browser for a drawing or any file
# served as XML: a page Pandoc's EPUB writer wrote with a book's raw
# <style><img src="x.png" onerror="..."/></style> was well-formed, an
# XML parser read the <img> and its handler, and the page's check found
# nothing (measured, 2026-12-30). So what an XML parser reads is read as
# one reads it too (xmltext.elements), up to where it isn't well-formed
# XML, which is where such a parser stops. Where it does stop there, or
# is in an encoding that parser doesn't read, the whole is read again
# with every element's content taken for markup (_EveryTag), as a parser
# that carries on would have it. A document type that declares an entity
# is a finding already, and isn't handed to the parser, whose work for it
# could be many times the file's size. One that gives an attribute a
# value, which a parser adds to every element of that name with no tag
# showing it (an onload on every <body>), is a finding too (DEFAULTED),
# but where the value is a namespace's name: files of an old drawing
# program declare xmlns:xlink so (one found among 26,000 SVGs that
# programs ship; measured, 2026-12-31), and a namespace's name runs
# nothing, an element or an attribute being judged here by its own name
# whatever its namespace. The parser hands over each declared value
# once, and each element's own attributes alone (xmltext.elements'
# declared), so a hundred values declared for an element aren't counted
# with every element of that name. Where the parser never gets as far as
# an element, a declared value is a finding unjudged.
DEFAULTED = ("attributes a document type gives an element a value for (<!ATTLIST), which no "
             "tag shows")
_DECLARING = re.compile(r"""<!ATTLIST\b|[>"']""")


def _declares_value(text):
    """Whether a <!ATTLIST in text has a quotation mark before the ">"
    that ends it. Read through once: a pattern that read on from each
    <!ATTLIST for the mark cost a file of them, none ended, the square of
    their number, 54 s for 400 KB (measured, 2027-01-01)."""
    opened = False
    for piece in _DECLARING.finditer(text):
        if opened and piece.group() in "\"'":
            return True
        opened = len(piece.group()) > 1
    return False


def _tag_read(found, tag, attrs, written):
    """What a start tag holds that can run (_tag_findings), and XSLT's
    namespace named on it."""
    _tag_findings(found, tag, attrs, written)
    if any((name == "xmlns" or name.startswith("xmlns:"))
           and (value or "").strip() == XSLT_NAMESPACE for name, value in attrs):
        found.add(XSLT)


class _EveryTag(_Markup):
    """_Markup, with every element's content read as markup: an XML parser
    has no element whose content is text."""

    def set_cdata_mode(self, *args, **kwargs):
        pass


def _most(found, other):
    """found, a _Finding, with what other has too: each kind once, counted
    as the reading that found more of it."""
    for what, (count, example) in other.items():
        if what not in found or found[what][0] < count:
            found[what] = [count, example]


def _xml_reading(data, text, written):
    """_Finding of what markup holds that can run as an XML parser reads
    it (above): data its bytes, text those as _markup_text has them."""
    found, whole, began = _Finding(), False, []
    if not re.search(r"<!ENTITY\b", text):
        def opened(name, attributes):
            if not began:
                began.append(name)
            _tag_read(found, name, [(attributes[at].lower(), attributes[at + 1])
                                    for at in range(0, len(attributes), 2)], written)

        def declared(element, attribute, value):
            name = attribute.lower()
            if not (name == "xmlns" or name.startswith("xmlns:")):
                found.add(DEFAULTED, _cut(f"{attribute} on <{element}>"))
            elif value.strip() == XSLT_NAMESPACE:
                found.add(XSLT)
        try:
            whole = xmltext.elements(data, opened, declared=declared)[1] is None
        except Exception:      # whatever a parser raises: it read no further
            pass
    if not began and DEFAULTED not in found and _declares_value(text):
        found.add(DEFAULTED)
    if not whole:
        every = _EveryTag(written)
        try:
            every.feed(text)
            every.close()
        except (AssertionError, ValueError):
            every.found.add(MARKUP_UNREAD)
        _most(found, every.found)
    return found


# Where a browser reads markup otherwise than Python's HTMLParser, which
# the module's other checks use: html5lib, which follows the HTML
# standard's parsing algorithm, builds the tree a browser builds.
FOREIGN = ("http://www.w3.org/2000/svg", "http://www.w3.org/1998/Math/MathML")
CDATA_OUTSIDE = ("CDATA sections outside SVG or MathML, which a browser reads as a comment "
                 "that ends at the first >")
FOREIGN_STYLE = "markup inside an SVG's or MathML's <style>, which a browser reads as markup"
NO_BROWSER_PARSER = ("markup this check can't read as a browser does, html5lib not being "
                     "installed (python3-html5lib)")
# A raw fragment that leaves markup open (_left_open_fragments).
LEFT_OPEN = ("markup left open that a browser reads what follows as part of: an element's "
             "text, a tag, a comment")
# A raw fragment a browser reads inside an SVG or a MathML an earlier one
# left open, where it holds what can run (_left_open_fragments).
IN_FOREIGN = ("markup that can run as a browser reads it inside an SVG or a MathML an earlier "
              "fragment left open")


def _name_of(name):
    """An element's or an attribute's name from html5lib's tree, its
    namespace ({...}) taken off: _local's form. An attribute's name may
    begin with a brace that no namespace's does and nothing closes, as a
    template's tag left in a page leaves one (<p {{#if x}}>)."""
    space, closed, local = str(name).partition("}")
    return _local(local if closed and space.startswith("{") else str(name))


# A browser that runs scripts reads a <noscript>'s content as text, up to
# </noscript>, as it reads a <noembed>'s; html5lib by default parses as one
# that runs none, which reads it as markup. So the value of an attribute
# inside one can hold </noscript> and a handler after it, which html5lib
# read as the value's text and Chrome ran (measured, 2026-12-11). A text
# naming noscript is read both ways (scripting), each kind counted as the
# reading that found more of it; an html5lib that can't read the second
# way (before 1.0) makes it markup that couldn't be read whole.
NOSCRIPT = re.compile(r"noscript", re.I)


def browser_findings(text, fragment=True, written=False, own_script=None):
    """_Finding of what text holds that can run as a browser reads it, an
    HTML fragment (a page's raw block) or, not fragment, a page: html5lib's
    tree walked with the rules _Markup applies to tags and attributes,
    and two forms a browser reads otherwise than HTMLParser does, each a
    finding of its own: a CDATA section outside SVG or MathML, and markup
    inside an SVG's or MathML's <style>. A text holding a <noscript> is
    read as a browser that runs scripts reads it too (NOSCRIPT). Without
    html5lib, markup is a finding, so that neither option passes what it
    can't read so. written, a page the run wrote (_tag_findings).
    own_script, for a page whose own scripts the run wrote (a reveal.js
    presentation): own_script(attributes, text) names a <script> of
    HTML's that's one of them, each passed over once, or is None."""
    found = _Finding()
    try:
        import html5lib  # noqa: F401
    except ImportError:
        found.add(NO_BROWSER_PARSER)
        return found
    for scripting in (False, True) if NOSCRIPT.search(text) else (False,):
        for what, (count, example) in _browser_reading(text, fragment, written, scripting,
                                                       own_script).items():
            if what not in found or found[what][0] < count:
                found[what] = [count, example]
    return found


def _browser_reading(text, fragment, written, scripting, own_script=None):
    """browser_findings in one reading: as a browser that runs scripts
    reads text, or as one that runs none (html5lib's default)."""
    import htmlparse
    found = _Finding()
    # Its elements held to htmlparse.MAX_DEPTH: html5lib checks each one
    # opened against every one open, so a stranger's tens of thousands
    # nested took a minute and more, page by page. Deeper is markup that
    # couldn't be read whole.
    parser = htmlparse.html5lib_parser()
    parse = parser.parseFragment if fragment else parser.parse
    try:
        tree = parse(text, scripting=True) if scripting else parse(text)
    except Exception:          # html5lib raises little; anything is said, not a traceback
        found.add(MARKUP_UNREAD)
        return found
    passed = set()
    for element in tree.iter():
        tag = element.tag
        if not isinstance(tag, str):            # a comment, or a processing instruction
            if (element.text or "").startswith("[CDATA["):
                found.add(CDATA_OUTSIDE)
            continue
        if tag == "DOCUMENT_FRAGMENT":
            continue
        name = _name_of(tag)
        space = tag[1:].split("}", 1)[0] if tag.startswith("{") else ""
        if own_script is not None and name == "script" and not space:
            own = own_script({_name_of(k): v for k, v in element.attrib.items()},
                             element.text or "")
            if own is not None and own not in passed:
                passed.add(own)
                continue
        if name == "style" and space in FOREIGN and (
                len(element) or "<" in "".join(element.itertext())):
            found.add(FOREIGN_STYLE)
        _tag_findings(found, name, [(_name_of(k), v) for k, v in element.attrib.items()],
                      written)
    return found


def _merged(rows, found):
    """rows, [(inside, what, count, example)], with what found has that they
    don't name, so a form only a browser's reading shows is added and
    what both see is counted once."""
    named = {what for _, what, _, _ in rows}
    return rows + [row for row in found.rows() if row[1] not in named]


# The names a server serves as XML (an SVG, XHTML, XML), whose parser
# reads none of the forms browser_findings is for as a browser reads a
# page: every other markup is read as a page too.
XML_SERVED = (".svg", ".svgz", ".xhtml", ".xht", ".xml", ".xsl", ".xslt")


def served_as_html(name):
    """Whether a browser handed a file of this name reads it as a page:
    any name a server serves as XML aside, a page's, .shtml, and a name
    nothing here knows, which a browser sniffs."""
    return not (name or "").lower().endswith(XML_SERVED)


def _markup_text(data):
    """A page's or an SVG's bytes as text: UTF-8, or what a byte-order mark
    says, a byte of another ASCII-based encoding read as a replacement
    character, which leaves its tags as they are; None for one in no
    ASCII-based encoding (UTF-16 or -32 without a mark), whose tags a
    browser would see and this module wouldn't, and for one that holds a
    sequence by which ISO-2022-JP changes character sets (SWITCH), after
    which a browser's tags aren't this module's."""
    import codecs
    for mark, name in ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
                       (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if data.startswith(mark):
            return data.decode(name, "replace")
    if b"\x00" in data[:4096] or _switches(data):
        return None
    return data.decode("utf-8", "replace")


def markup(path):
    """An HTML page's or an SVG's active parts."""
    with open(path, "rb") as fh:
        return markup_bytes(fh.read(READ_LIMIT + 1), served_as_html(path))


def markup_bytes(data, html=False, written=False, xml=None):
    """markup, for a page's or an SVG's bytes; html, where a browser reads
    them as a page (served_as_html), read as it reads them too
    (browser_findings); written, a page the run wrote (_tag_findings);
    xml, where what reads them is an XML parser, read as one reads them
    too (_xml_reading): an EPUB's page, whatever its name, and by default
    whatever a browser doesn't read as a page."""
    if len(data) > READ_LIMIT:
        return [("", TOO_BIG, 1, "")]
    text = _markup_text(data)
    if text is None:
        return [("", _unread_why(data), 1, "")]
    parser = _Markup(written)
    if re.search(r"<!ENTITY\b", text):
        parser.found.add("declared entities, which can hold markup no tag shows")
    try:
        parser.feed(text)
        parser.close()
    except (AssertionError, ValueError):
        parser.found.add(MARKUP_UNREAD)
    if (not html) if xml is None else xml:
        _most(parser.found, _xml_reading(data, text, written))
    rows = parser.found.rows()
    return _merged(rows, browser_findings(text, fragment=False, written=written)) \
        if html else rows


def _gunzip(data):
    """A gzip stream's bytes, no more than READ_LIMIT of them, or None
    where there are more, or it isn't one."""
    import zlib
    try:
        unzipping = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out = unzipping.decompress(data, READ_LIMIT + 1)
    except zlib.error:
        return None
    return None if len(out) > READ_LIMIT or unzipping.unconsumed_tail else out


def markup_kind(path, head=None):
    """What a file is to a browser a server hands it to, by its name and
    then its first bytes: "markup" (a page, an SVG, XML, by a name a
    server serves as one or, under a name nothing here knows, by its
    first bytes, as a browser sniffs a file sent with no type), "gzip"
    (markup compressed, an .svgz), "unread" (a web archive, an HTML
    application, or MIME's multipart, named as one this check can't
    read), or None. A picture's, a medium's, a source's, and an Office
    file's names are filekinds' and check's own."""
    import filekinds
    lower = path.lower()
    ext = os.path.splitext(lower)[1]
    if ext in UNREAD_EXTENSIONS:
        return "unread"
    if lower.endswith(PAGE_EXTENSIONS + (".svg",) + MARKUP_EXTENSIONS):
        return "markup"
    if lower.endswith(GZIP_EXTENSIONS):
        return "gzip"
    if lower.endswith(EXTENSIONS) or ext in filekinds.EXPECTED:
        return None
    if head is None:
        head = filekinds.read_head(path) or b""
    kind = filekinds.sniff(head)
    if kind in ("html", "svg", "xml"):
        return "markup"
    if kind == "gzip":
        try:
            with open(path, "rb") as fh:
                inner = _gunzip(fh.read(READ_LIMIT + 1))
        except OSError:
            inner = None
        if inner is None or filekinds.sniff(inner[:filekinds.HEAD]) in ("html", "svg", "xml"):
            return "gzip"
        return None
    if re.match(rb"\s*(MIME-Version|Content-Type)\s*:", head, re.I) \
            and re.search(rb"multipart/related", head, re.I):
        return "unread"
    return None


# --------------------------------------------------------------------------
# what an EPUB's members are
# --------------------------------------------------------------------------

# An EPUB built here holds pages, SVGs, and PDFs under names that say so,
# and nothing else but Pandoc's own files. One that's given back
# (lib/epubremediate.py), or that a part keeps as a file, holds whatever
# its publisher put in it, and what a member is to a reading system is
# what the package document's manifest calls it, whatever its name: a
# page listed as one under the name notes.xml is a page. A reader that
# opens a member the manifest doesn't list goes by its name, or by how it
# begins. So a member whose name doesn't say it's a page, an SVG, or a PDF
# is read by the manifest's word for it, and where the manifest has none
# that names markup or a PDF, as a file of its name is (markup_kind), by
# its name and then its first bytes.
#
# XML that's neither a page nor a drawing (the package document, the NCX,
# a media overlay) is read as XML, never as a page: a browser's reading
# of a page nests each <item/> of a package document in the last, and one
# of a thousand items was then markup that couldn't be read whole
# (measured, 2026-12-30). The XML reading finds a script, a handler, a
# script's address, XSLT, and declared entities whatever the namespace
# (tried on 26 shapes, 2026-12-30), and nothing in a package document, an
# NCX, a media overlay, a container, an encryption list, or a property
# list as they're written.
CONTAINER = "META-INF/container.xml"
PACKAGE_KIND = "application/oebps-package+xml"
# The most package documents one container is followed to.
MOST_PACKAGES = 16
# The attributes a member is listed by: a rootfile's, and an item's.
_LISTED_BY = ("full-path", "href", "media-type")


def _epub_path(folder, address):
    """The member an address in a package document names, from the folder
    the document is in, as a reading system follows it: its escapes read,
    nothing from a "?" or a "#" on, and no ".." above the archive's top.
    None for an address elsewhere, or none."""
    from urllib.parse import unquote
    address = re.split(r"[?#]", address or "", maxsplit=1)[0].strip()
    if not address or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", address):
        return None
    return posixpath.normpath("/" + posixpath.join(folder, unquote(address))).lstrip("/")


def _own_elements(archive, name, opened):
    """One of an EPUB's own files, the container or a package document,
    read as a parser reads it, as far as it does: opened(name, {attribute:
    value}) called for each element as it comes (xmltext.elements: names
    lowercase, without their prefixes), nothing kept, since a package
    document of 32 MB has two million. A document type is no bar, as an
    NCX's or an old package document's names one, and a value it gives an
    item's or a rootfile's address or media type is read as a parser
    applies it, to each that has none of its own (the first declared, as
    XML has it). A file that declares an entity isn't handed to the
    parser (_xml_reading), nor one that isn't there, is too big, or is in
    an encoding this module doesn't read: its members are then read by
    their names and first bytes, and the file itself is a finding."""
    try:
        info = archive.getinfo(name)
    except KeyError:
        return
    data = None if info.is_dir() else _read_member(archive, info)
    text = None if data is None else _markup_text(data)
    if text is None or re.search(r"<!ENTITY\b", text):
        return
    given = {}

    def declared(element, attribute, value):
        if element in ("item", "rootfile") and attribute in _LISTED_BY:
            given.setdefault((element, attribute), value)

    def each(element, attributes):
        own = dict(zip(attributes[::2], attributes[1::2]))
        for attribute in _LISTED_BY:
            if attribute not in own and (element, attribute) in given:
                own[attribute] = given[(element, attribute)]
        opened(element, own)
    try:
        xmltext.elements(data, each, declared=declared)
    except Exception:       # whatever a parser raises: read as far as it got
        pass


def _folded(name):
    """A member's name as a file system that folds names would compare it."""
    import unicodedata
    return unicodedata.normalize("NFC", name).casefold()


def _epub_listed(archive, names):
    """{a member's name: [(kind, html)]} for an EPUB, each way its
    manifests' media types have the member read (_media_reading), three
    at most: each package document its container names, and each item of
    their manifests, by the name in names that the address leads to, or
    the one that only differs from it as a folding file system's names
    do. {} where the container can't be read: every member is then read
    by its name and its first bytes."""
    listed, folded = {}, {}
    for name in names:
        folded.setdefault(_folded(name), name)

    def note(path, kind):
        reading = _media_reading(kind)
        name = reading and (path if path in names else folded.get(_folded(path or "")))
        if name and reading not in listed.setdefault(name, []):
            listed[name].append(reading)
    packages = []

    def rootfile(element, attributes):
        path = _epub_path("", attributes.get("full-path")) if element == "rootfile" else None
        if path and path not in packages and len(packages) < MOST_PACKAGES:
            packages.append(path)
            note(path, PACKAGE_KIND)
    _own_elements(archive, CONTAINER, rootfile)
    for package in packages:
        folder = posixpath.dirname(package)

        def item(element, attributes):
            if element == "item":
                note(_epub_path(folder, attributes.get("href")),
                     (attributes.get("media-type") or "").split(";")[0].strip().lower())
        _own_elements(archive, package, item)
    return listed


def _media_reading(kind):
    """(kind, html) that a manifest's media type has a member read by, as
    _left_in takes them, or None for a type that names neither markup nor
    a PDF: a page's HTML as a browser reads a page, and XHTML, an SVG, and
    any other XML as XML. Three readings in all, so that a manifest
    listing one member a million ways is held as three."""
    if kind == "text/html":
        return "markup", True
    if kind == "application/pdf":
        return "pdf", None
    if kind in ("application/xml", "text/xml") or kind.endswith("+xml"):
        return "markup", False
    return None


_BEGINS_XML = re.compile(rb"(?:\xef\xbb\xbf)?\s*<\?xml\b")


def _named_readings(name, head):
    """[(kind, html)] that a member's name has it read by, and where the
    name is nothing known its first bytes, as markup_kind has a file read;
    head, called for those bytes only then. Nothing here opens a file: a
    member's name is a stranger's. Markup under a name nothing knows is
    read as it begins, since that's how a browser handed a file of no type
    takes it: as XML where it begins as XML, and as a page too where it
    holds one, which is XML to that browser and a page to a reader that
    looks for <html>."""
    import filekinds
    lower = name.lower()
    ext = os.path.splitext(lower)[1]
    if ext in UNREAD_EXTENSIONS:
        return [("unread", None)]
    if lower.endswith(PAGE_EXTENSIONS + (".svg",) + MARKUP_EXTENSIONS):
        return [("markup", served_as_html(name))]
    if lower.endswith(GZIP_EXTENSIONS):
        return [("gzip", None)]
    if lower.endswith(EXTENSIONS) or ext in filekinds.EXPECTED:
        return []
    head = head()
    kind = filekinds.sniff(head)
    if kind == "html":
        return ([("markup", False)] if _BEGINS_XML.match(head) else []) + [("markup", True)]
    if kind in ("svg", "xml"):
        return [("markup", False)]
    if re.match(rb"\s*(MIME-Version|Content-Type)\s*:", head, re.I) \
            and re.search(rb"multipart/related", head, re.I):
        return [("unread", None)]
    return []


def _member_head(archive, info):
    """A zip member's first bytes, as many as a file's kind is told by."""
    import filekinds
    with contextlib.closing(bags.member_pieces(archive, info)) as pieces:
        return next(pieces, b"")[:filekinds.HEAD]


def epub_readings(archive, infos):
    """{a member's name: [(kind, html)]} for each member of an EPUB that's
    read for what can run otherwise than its name alone has it read: each
    way the manifest's media types have it read, and, where they name
    neither markup nor a PDF, the way its name and first bytes do (above).
    A member its name says is a page, an SVG, or a PDF is read so by the
    callers already, a page as XML too (_epub_page_findings), and is here
    only for another way the manifest has it read: a page named .xhtml,
    or a drawing, that's listed as HTML is a page as a browser reads one.
    The readings are _left_in's: kind "markup", "pdf",
    "gzip", or "unread", and for markup whether a browser reads it as a
    page (html) or as XML."""
    names = {info.filename for info in infos if not info.is_dir()}
    listed = _epub_listed(archive, names)
    readings = {}
    for info in infos:
        name, lower = info.filename, info.filename.lower()
        if info.is_dir():
            continue
        found = list(listed.get(name, ()))
        if lower.endswith(".pdf"):
            own = [("pdf", None)]
        elif lower.endswith(PAGE_EXTENSIONS):
            # The pages' check reads each as XML, and as a page by its name.
            own = [("markup", False), ("markup", served_as_html(name))]
        elif lower.endswith(".svg"):
            own = [("markup", False)]
        elif lower.endswith(GZIP_EXTENSIONS):
            # Packed: what the manifest calls it is read through that.
            own, found = [], [("gzip", None)]
        else:
            own = []
            if not found:
                found = _named_readings(name, lambda: _member_head(archive, info))
        found = [reading for reading in found if reading not in own]
        if found:
            readings[name] = found
    return readings


def check(path):
    """[(inside, what, count, example)] for one file, by its name and its
    first bytes; a file that can't be read is a finding too."""
    lower = path.lower()
    try:
        kind = markup_kind(path)
        if kind == "unread":
            return [("", UNREAD_EXTENSIONS.get(os.path.splitext(lower)[1],
                                               UNREAD_EXTENSIONS[".mht"]), 1, "")]
        if kind == "gzip":
            with open(path, "rb") as fh:
                inner = _gunzip(fh.read(READ_LIMIT + 1))
            return [("", PACKED_TOO_BIG, 1, "")] \
                if inner is None else markup_bytes(inner, served_as_html(path))
        with open(path, "rb") as fh:
            head = fh.read(8)
        if lower.endswith(OLD_OFFICE_EXTENSIONS) or head == OLE:
            return [("", OLD_OFFICE, 1, "")]
        if lower.endswith(OOXML_EXTENSIONS):
            return ooxml(path)
        if lower.endswith(ODF_EXTENSIONS):
            return odf(path)
        if lower.endswith(".pdf"):
            # A link to another PDF beside it is a book's own (a handout's
            # to another), kept as a link by the strip, and not listed.
            return pdf(path, local_links=True)
        if kind == "markup":
            return markup(path)
    except Exception as exc:  # a file that can't be read is said, never a traceback
        return [("", unread(exc), 1, "")]
    return []


def checked(name, path=None):
    """Whether check reads a file of this name, or, given its path, of
    this name and first bytes (markup_kind)."""
    if name.lower().endswith(EXTENSIONS):
        return True
    return path is not None and markup_kind(path) is not None


class _OneTag(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.read = []

    def handle_starttag(self, tag, attrs):
        self.read.append((tag, attrs))

    handle_startendtag = handle_starttag


def _attributes_read(text):
    """A start tag's name and attributes, as _Cleaner reads them, or None
    unless the text is one start tag and nothing else."""
    one = _OneTag()
    try:
        one.feed(text)
        one.close()
    except (AssertionError, ValueError):
        return None
    if len(one.read) != 1 or one.rawdata:
        return None
    return one.read[0][0], list(one.read[0][1])


class _Cleaner(HTMLParser):
    """An HTML fragment written again without its active parts (clean_html):
    what isn't changed is written as it was read, character for
    character."""

    def __init__(self, every=False):
        # every: each element's content read as markup, as an XML parser
        # reads it (_EveryTag).
        self.every = every
        super().__init__(convert_charrefs=False)
        self.out, self.found, self.skipping = [], _Finding(), []
        # Players kept and not yet closed, whose end tags are written.
        self.players = 0
        # Each element's name as written, which the parser gives in
        # lowercase, for an SVG's or an XHTML page's end tag
        # (linearGradient's).
        self.names = {}

    def _keep(self):
        return not self.skipping

    def set_cdata_mode(self, *args, **kwargs):
        if not self.every:
            super().set_cdata_mode(*args, **kwargs)

    def _tag(self, tag, attrs, closed):
        tag_l = tag.lower()
        kind = _local(tag_l)
        why = None
        if kind == "meta" and (_first(attrs, "http-equiv") or "").lower() == "refresh":
            why = ("a refresh that sends the reader elsewhere", "")
        elif _referrer_meta(tag_l, attrs):
            why = (REFERRERS, "")
        elif kind in ("set", "animate") and _local(dict(attrs).get("attributename")) == "href":
            why = ("animations that set a link", "")
        elif kind == "script":
            why = ("scripts", "written inline")
        elif kind in DROPPED_WHOLE:
            why = (f"{kind} elements", "")
        elif _player(tag_l, attrs):
            why = None                      # a book's embedded player, kept
        elif kind in DROPPED_TAGS:
            why = (f"{kind} elements" if kind != "form" else "forms", "")
        if why:
            self.found.add(*why)
            if kind in DROPPED_WHOLE and not closed:
                self.skipping.append(tag_l)
            return
        written = self.get_starttag_text() or ""
        named = re.match(r"<\s*([^\s/>]+)", written)
        if named:
            self.names[tag_l] = named.group(1)
        kept, gone = [], []
        for name, value in attrs:
            said = _active_attribute(tag_l, name, value)
            if said:
                self.found.add(*said)
                gone.append(name)
                held = _held(name, value)
                if held:                    # written afresh, below, with what's kept
                    kept.append((name, held))
            else:
                kept.append((name, value))
        if not self._keep():
            return
        if kind == "iframe" and not closed:
            self.players += 1
        if not gone:
            self.out.append(written)
            return
        # The tag as written, but for the attributes that go, so an
        # SVG's names keep their case (viewBox); read again, and unless
        # it reads as exactly what's kept, written afresh from that.
        text = written
        for name in gone:
            # From the start of a run of white space only: tried from each
            # space in a stranger's long run, it cost the run's square.
            text = re.sub(r"(?<!\s)\s+" + re.escape(name)
                          + r"""(\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?(?=[\s/>])""",
                          "", text, count=1, flags=re.I)
        if _attributes_read(text) != (tag_l, kept):
            text = "<" + tag + "".join(
                f" {n}" if v is None else f' {n}="{_escape(v)}"' for n, v in kept) + (
                " />" if closed else ">")
        self.out.append(text)

    def handle_starttag(self, tag, attrs):
        self._tag(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._tag(tag, attrs, True)

    def handle_endtag(self, tag):
        tag_l = tag.lower()
        if self.skipping:
            if tag_l == self.skipping[-1]:
                self.skipping.pop()
            return
        if _local(tag_l) == "iframe" and self.players:
            self.players -= 1
        elif _local(tag_l) in DROPPED_TAGS or _local(tag_l) in DROPPED_WHOLE:
            return
        self.out.append(f"</{self.names.get(tag_l, tag)}>")

    def handle_data(self, data):
        if self._keep():
            self.out.append(data)

    def handle_entityref(self, name):
        if self._keep():
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if self._keep():
            self.out.append(f"&#{name};")

    def handle_comment(self, data):
        if self._keep():
            self.out.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        if re.search(r"\bENTITY\b", decl, re.I) or "[" in decl:
            self.found.add("declared entities, which can hold markup no tag shows")
            return
        if self._keep():
            self.out.append(f"<!{decl}>")

    def unknown_decl(self, data):
        if data.startswith("CDATA[") and self._keep():
            self.out.append(f"<![{data}]]>")
            return
        if not data.startswith("CDATA["):
            self.found.add(MARKUP_UNREAD)

    def handle_pi(self, data):
        if self._keep():
            self.out.append(f"<?{data}>")


def _escape(value):
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


# What --active-content strip does with each kind it takes out, said to
# the person as it's done and kept in the run's outcome report.
DONE = {
    "event handlers": "taken off the element, which is kept: what it did on a click, a key, "
                      "or the page's loading no longer happens",
    "frames' own pages (srcdoc)": "taken off the frame, whose tags go too: the page it "
                                  "showed isn't shown",
    "script addresses": "the address taken off the element, which is kept: a link of raw "
                        "HTML is its words, a picture shows nothing",
    "links to a script's address": "the link taken out, its words kept as text",
    "pictures at a script's address": "the picture taken out, its description (alt text) "
                                      "kept as text",
    "scripts": "taken out with all they held",
    "foreignobject elements": "taken out of the SVG with all they held",
    "forms": "the form's tags taken out, its fields kept: they send nothing",
    "base elements": "taken out: the page's links lead from its own address",
    "a refresh that sends the reader elsewhere": "taken out: the page stays where it is",
    "animations that set a link": "taken out, the element they animated kept",
    MARKUP_UNREAD: "the fragment taken out whole, since what can run in it couldn't be told "
                   "from the rest",
    LEFT_OPEN: "the fragment that leaves one open taken out whole, since a browser reads "
               "what follows it as the element's text up to an end that can lie in a later "
               "fragment's markup, which the check reads on its own",
    IN_FOREIGN: "the fragment taken out whole, since a browser reads it inside the SVG or "
                "the MathML, where a <style>'s or a <textarea>'s content is markup",
    "declared entities, which can hold markup no tag shows": "the fragment taken out whole",
    "raw Office markup that fetches or runs": "the block taken out whole, since what fetches "
                                              "or runs in it can't be told from the rest: "
                                              "what it set in the Word or PowerPoint file "
                                              "isn't there",
    # a PDF's (strip_pdf_bytes)
    "an action on opening": "taken out: the PDF opens at its first page",
    "JavaScript": "the PDF's named scripts taken out",
    "attached files": "the files attached to the PDF taken out",
    "a PDF/A-4f note": "TextbookImprover's own note attached in the place of the files "
                       "taken out, since a PDF that declares PDF/A-4f holds at least one",
    PLAYERS: "kept: a player shows its host's page in a frame of the host's own, where the "
             "host's scripts run, not in the book's page",
    ONLINE_VIDEOS: "kept: PowerPoint, or Word, shows the site's own player as the video is "
                   "played, and the site's scripts run in it, not in the file",
    GRANTED: "held to what a player needs, the rest taken off the frame, which is kept: the "
             "framed page can't ask for the camera, the microphone, or the reader's location, "
             "so an activity that records the reader's voice or picture, finds where they are, "
             "or plays a MIDI instrument won't work in it. A page's frame has its link beside "
             "it, to open the activity at its own address",
    REFERRERS: "taken off the element, which is kept, or the <meta> that set it taken out: a "
               "site the page links to or loads from is sent the page's origin alone, as a "
               "browser's default has it",
    PINGS: "taken off the link, which is kept: following it tells no other address",
    PDFA4F_KEPT: "kept as it is: plain text in a PDF that declares PDF/A-4f, which holds "
                 "at least one attached file; a new release of LaTeX may have changed its "
                 "words (util/known-attachments.py adds them to the list)",
    "a form": "the form taken out, its fields' looks kept: they can't be filled in or sent",
    "actions on a page, a field, or an annotation": "taken out: nothing happens as a page "
                                                    "opens or a field or a link is used",
    "media, 3D, and attached-file annotations": "taken out of the page: what they played, "
                                                "showed, or held isn't there",
    "links to another PDF, kept as links to its address": "kept as a link to the file's "
                                                          "address, which a reader opens as "
                                                          "any other",
}
EMBEDDED_DONE = ("the element's tags taken out, what it held kept as text (its fallback): "
                 "what it embedded isn't shown")


def done(what):
    """What --active-content strip did with a kind of thing clean_html or
    strip_page names, in words for the person."""
    if what in DONE:
        return DONE[what]
    if what.endswith(" elements") and what[:-len(" elements")] in DROPPED_TAGS:
        return EMBEDDED_DONE
    if what.endswith(" actions"):
        return "taken out: a link or an entry that did it does nothing"
    return "taken out"


def clean_html(text, every=False):
    """(text without its active parts, [(what, count, example)]): an HTML
    fragment, a page, or a template written again as it was but for what
    this module finds active in it, which goes (the module's description);
    every, with each element's content read as markup, as an XML parser
    reads what a browser reading a page takes for text (_xml_reading).
    A fragment is cut where a script or a foreignObject opens and isn't
    closed in it. Where it holds a sequence that changes a browser's
    character set (SWITCH), every escape character goes first, and the
    rest is read as a browser would then read it."""
    switched = _switches(text)
    if switched:
        shown = _switch_shown(text)
        text = text.replace("\x1b", "")
    cleaner = _Cleaner(every)
    if switched:
        cleaner.found[SWITCH] = [switched, shown]
    try:
        cleaner.feed(text)
        cleaner.close()
    except (AssertionError, ValueError):
        cleaner.found.add(MARKUP_UNREAD)
        return "", [(what, count, example) for _, what, count, example in cleaner.found.rows()]
    # A notice, a book's embedded player, is kept, and isn't what's taken out.
    rows = [(what, count, example) for _, what, count, example in
            _merged(cleaner.found.rows(), _live(browser_findings(text)))]
    if any(what.startswith("declared entities") for what, _, _ in rows):
        return "", rows    # what a declaration holds is cut where the parser can't say
    if not rows:
        return text, []
    if switched and len(rows) == 1:
        return text, rows  # nothing else found: the text less its escape characters
    cleaned = "".join(cleaner.out)
    # What a browser would still find live in it goes whole: the cleaner
    # reads the fragment as HTMLParser does, not as a browser does.
    if cleaned.strip() and _live(browser_findings(cleaned)):
        return "", rows
    return cleaned, rows


def _live(found):
    """A _Finding but for its notices."""
    kept = _Finding()
    kept.update((what, entry) for what, entry in found.items() if what not in NOTICES)
    return kept


# A raw fragment is checked on its own, but a browser reads it where the
# page puts it. After a fragment that leaves open an element whose content
# a browser reads as text (an xmp, a noembed, a textarea, a title, a
# style, a script, an iframe, a noframes, a plaintext, and a noscript in a
# browser that runs scripts), or a tag or a comment, what follows is read
# as that element's text, the tag's attributes, or the comment, up to an
# end that can lie inside a later fragment, an attribute's value say; and
# what comes after that end is markup the check read as the value. Pandoc's
# Markdown reader makes a fragment of each tag on a line, so
# <xmp><p title="</xmp><img onerror=...>"></xmp> was three fragments,
# each clean, and a reveal.js presentation, whose pages aren't read again,
# ran the handler in Chrome (measured, 2026-12-11). So a fragment that
# leaves one open is a finding of its own, but where the next raw HTML
# after it in its list, past what holds none, is a fragment of the
# element's end tag alone (<textarea></textarea>, <xmp>code</xmp> on a
# line, a <noembed> around a paragraph, each tag a paragraph of its own
# as Pandoc reads it): the writer puts between
# them only what Pandoc writes, which escapes every < it writes as text or
# in an attribute's value, so nothing ends the element early. A list's
# items are written in its order; another list (a figure's caption, put
# after its body) may not be, so the end tag is looked for in the list
# alone. An SVG or a MathML left open isn't one, since Pandoc's reader
# makes a fragment of each of a drawing's tags, and neither is a <table>
# (a raw table's tags are fragments too) or a <select>, after which a
# browser reads what follows as markup, as the check does, or passes it
# over.
#
# But where a fragment leaves an SVG or a MathML open (foreign_after),
# every raw fragment of the page is read inside it too: there a <style>'s,
# a <textarea>'s, or a <title>'s content is markup, from which an <img>
# breaks out live, where the fragment read alone holds it as text. Fenced
# raw blocks of <math>, then <style><img src=... onerror=...></style>,
# then </math> were three fragments, each clean alone, and Chrome ran the
# handler; so did a <textarea> holding one after a line of words with a
# <math> in it, which Pandoc writes with no <p> to end the MathML
# (measured, 2026-12-11); an <svg> so is dropped before the check. Which
# of Pandoc's own elements end the MathML for a browser, and in what order
# a page's parts are written (a figure's caption after its body), isn't
# followed: each fragment is read inside each one left open anywhere on
# the page, which finds only what can run there. A fragment so read and
# live is a finding of its own (IN_FOREIGN).
OPEN_PROBE = "<ti-open-probe></ti-open-probe>"


@functools.lru_cache(maxsize=2)
def _probe_reading(source):
    """html5lib's tree of a fragment with a probe after it, as a browser
    that runs scripts reads it, or None where it can't be read; the last
    two kept, since left_open and foreign_after read a fragment the same
    way, one after the other. The tree is only read."""
    import htmlparse
    try:
        return htmlparse.html5lib_parser().parseFragment(source, scripting=True)
    except Exception:          # as browser_findings: said, not a traceback
        return None


def left_open(text):
    """What an HTML fragment leaves open as a browser that runs scripts
    reads it (above): the name of an element whose content it reads as
    text, "" for a tag or a comment, or None for none. html5lib's reading
    of the fragment with a probe after it: an element where the fragment
    ended in markup, an SVG's or a MathML's among it; text where it ended
    in an element read as text or in a comment; and lost where it ended in
    a tag, which a tag's end before the probe finds, or where what follows
    is passed over or put elsewhere (a <select>, a <table>), which the
    check then reads as markup, as much as a browser does or more. Without
    html5lib, None: browser_findings makes every fragment a finding then."""
    try:
        import html5lib  # noqa: F401
    except ImportError:
        return None

    def read(after):
        return _probe_reading(text + after + OPEN_PROBE)

    def probe_in(tree):
        return tree is not None and any(
            isinstance(e.tag, str) and _name_of(e.tag) == "ti-open-probe" for e in tree.iter())
    tree = read("")
    if tree is None:
        return ""
    if probe_in(tree):
        return None
    for element in tree.iter():
        if OPEN_PROBE in (element.text or ""):
            # An element read as text, or a comment (no tag of its own).
            return _name_of(element.tag) if isinstance(element.tag, str) else ""
    # Ended in a tag, whatever part of it: x"'> ends any part of a tag.
    return "" if probe_in(read("x\"'>")) else None


def foreign_after(text, inside=None):
    """The SVG or the MathML a browser that runs scripts is in after an
    HTML fragment, "svg", "math", or None, the fragment read inside the
    one named, if any (above): html5lib's reading with a probe after it,
    an SVG's or a MathML's element where one is open, HTML's where none
    is. Where the probe is text or lost (an element read as text, a tag, a
    comment), inside as it was. Without html5lib, None."""
    try:
        import html5lib  # noqa: F401
    except ImportError:
        return None
    tree = _probe_reading(("<%s>" % inside if inside else "") + text + OPEN_PROBE)
    if tree is None:
        return inside
    for element in tree.iter():
        tag = element.tag
        if isinstance(tag, str) and _name_of(tag) == "ti-open-probe":
            space = tag[1:].split("}", 1)[0] if tag.startswith("{") else ""
            return {FOREIGN[0]: "svg", FOREIGN[1]: "math"}.get(space)
    return inside


def _raw_html(node):
    """A page's raw HTML fragment's text, or None for any other node."""
    if isinstance(node, dict) and node.get("t") in ("RawBlock", "RawInline"):
        content = node.get("c")
        if isinstance(content, list) and len(content) == 2 and _raw_markup(str(content[0])):
            return str(content[1])
    return None


def _holds_raw_html(node):
    """Whether node, part of a page's JSON, is or holds a raw HTML
    fragment."""
    pending = [node]
    while pending:
        node = pending.pop()
        if _raw_html(node) is not None:
            return True
        if isinstance(node, dict):
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    return False


def _alone(item):
    """The raw HTML fragment a paragraph holds alone, spaces aside, which
    Pandoc's Markdown reader makes of a tag it doesn't take for a block's on
    a line of its own (<noembed>); None for any other item."""
    if isinstance(item, dict) and item.get("t") in ("Para", "Plain") \
            and isinstance(item.get("c"), list):
        inner = [x for x in item["c"]
                 if not (isinstance(x, dict) and x.get("t") in ("Space", "SoftBreak"))]
        if len(inner) == 1 and _raw_html(inner[0]) is not None:
            return inner[0]
    return None


def _left_open_fragments(doc):
    """({id(fragment): what it leaves open}, the SVG and the MathML left
    open): each raw HTML fragment of a page's JSON that leaves open what a
    browser reads the rest by (above), but one whose end tag is the next
    raw HTML in its list, a paragraph holding a fragment alone read as that
    fragment; and "svg" and "math", each where a fragment leaves one open.
    Each of a list's items is looked through once (the next fragment ends
    a look), so a stranger's page costs about its length."""
    opened, foreign, decided, pending = {}, set(), set(), [doc]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            pending.extend(node.values())
            continue
        if not isinstance(node, list):
            continue
        pending.extend(node)
        fragments = [item if _raw_html(item) is not None else _alone(item) for item in node]
        for i, fragment in enumerate(fragments):
            if fragment is None or id(fragment) in decided:
                continue
            decided.add(id(fragment))
            text = _raw_html(fragment)
            foreign.add(foreign_after(text))
            name = left_open(text)
            if name is None:
                continue
            after = next((fragments[j] if fragments[j] is not None else node[j]
                          for j in range(i + 1, len(node))
                          if fragments[j] is not None or _holds_raw_html(node[j])), None)
            after = _raw_html(after) if after is not None else None
            if name and after is not None and re.fullmatch(
                    r"\s*</%s\s*>\s*" % re.escape(name), after, re.I):
                continue
            opened[id(fragment)] = "<%s>" % name if name else _cut(text)
    return opened, sorted(foreign - {None})


def _page_walk(node, found, strip, opened=None, foreign=()):
    """node (a page's JSON, or part of it) with its active parts found,
    and, with strip, taken out; the node to put in its place. opened and
    foreign, the page's fragments that leave open what a browser reads the
    rest by, and the SVG and the MathML a fragment leaves open, which each
    is read inside too (_left_open_fragments)."""
    opened = {} if opened is None else opened
    if isinstance(node, list):
        out = []
        for item in node:
            done = _page_walk(item, found, strip, opened, foreign)
            if isinstance(done, _Spliced):
                out.extend(done)
            else:
                out.append(done)
        return out
    if isinstance(node, str):
        # A page's words, code, addresses, and attributes: Pandoc writes an
        # escape character as it is, and a browser reading the page as
        # ISO-2022-JP would change character sets at it (SWITCH).
        if _switches(node):
            found.add(SWITCH, _switch_shown(node))
            return node.replace("\x1b", "") if strip else node
        return node
    if not isinstance(node, dict):
        return node
    kind = node.get("t")
    content = node.get("c")
    if kind in ("RawBlock", "RawInline") and isinstance(content, list) and len(content) == 2 \
            and str(content[0]).lower() in OOXML_RAW:
        rows = ooxml_fragment(str(content[1]))
        for what, count, example in rows:
            for _ in range(count):
                found.add(what, example)
        return _Spliced() if rows and strip else node
    if kind in ("RawBlock", "RawInline") and isinstance(content, list) and len(content) == 2 \
            and _raw_markup(str(content[0])):
        cleaned, rows = clean_html(content[1])
        for what, count, example in rows:
            for _ in range(count):
                found.add(what, example)
        if id(node) in opened:
            found.add(LEFT_OPEN, opened[id(node)])
            if strip:
                return _Spliced()
        for inside in foreign:
            # What the cleaning leaves, so that what it takes out isn't
            # counted twice.
            live = _live(browser_findings("<%s>" % inside + (cleaned if rows else content[1])))
            if live:
                _, what, _, example = live.rows()[0]
                found.add(IN_FOREIGN, f"{what}: {example}" if example else what)
                if strip:
                    return _Spliced()
                break
        if rows and strip:
            if not cleaned.strip():
                return _Spliced()
            return {"t": kind, "c": [content[0], cleaned]}
        return node
    if kind in ("Link", "Image") and isinstance(content, list) and len(content) == 3:
        attr, words, (address, title) = content
        attr, address, title = (_page_walk(part, found, strip, opened, foreign)
                                for part in (attr, address, title))
        _attributes(attr, kind.lower(), found, strip)
        safe = kind == "Image" and PICTURE_DATA.match(address or "")
        if _script_address(address) and not safe:
            found.add("links to a script's address" if kind == "Link"
                      else "pictures at a script's address", _cut(address))
            if strip:
                return _Spliced(_page_walk(words, found, strip, opened, foreign))
        node = dict(node, c=[attr, _page_walk(words, found, strip, opened, foreign),
                             [address, title]])
        return node
    node = {k: _page_walk(v, found, strip, opened, foreign) for k, v in node.items()}
    if isinstance(node.get("c"), list):
        for part in node["c"]:
            if _is_attr(part):
                _attributes(part, (kind or "").lower(), found, strip)
    return node


# The raw formats Pandoc's HTML writers (the pages, the slide shows, and
# the EPUB) write as they are, and those its Word and PowerPoint writers
# do: a raw block in any other is left out of those outputs. Pandoc reads
# a format's name in any case. Every name beginning html or epub is
# taken, more than Pandoc writes, since checking one it leaves out costs
# nothing.
HTML_RAW = ("html", "html4", "html5", "xhtml", "s5", "slidy", "slideous", "dzslides",
            "revealjs", "epub", "epub2", "epub3", "chunkedhtml")
OOXML_RAW = ("openxml",)


def _raw_markup(name):
    name = name.lower()
    return name in HTML_RAW or name.startswith(("html", "epub"))


def ooxml_fragment(text):
    """[(what, count, example)] for raw Office markup, a page's openxml
    block: a field that fetches or runs (FIELD_WORDS), a DDE link, a
    part pulled in, an embedded object or control (OOXML_EMBEDS), and a
    PowerPoint action that starts a program (PPT_ACTION). Such a block
    can't be cleaned as markup is, so the strip takes it out whole."""
    import html
    text = xmltext.plain(text)
    found = _Finding()
    words = _field_words([html.unescape(next((g for g in m if g), ""))
                          for m in FIELD.findall(text)])
    for word in FIELD_WORDS:
        if word in words:
            found.add("raw Office markup that fetches or runs", f"field {word}")
    for match in OOXML_EMBEDS.finditer(text):
        found.add("raw Office markup that fetches or runs", match.group(1))
    if PPT_ACTION.search(html.unescape(text)):
        found.add("raw Office markup that fetches or runs", "an action that starts a program")
    return [(what, count, example) for _, what, count, example in found.rows()]


def check_office(folder):
    """What check finds in the Word, PowerPoint, and Excel files under
    folder (ooxml), no link followed: [(the file's path from folder,
    the member, what, count, example)]. A target's own Word or
    PowerPoint file can hold a field or an action a page's raw Office
    markup put there, which --active-content refuse stops for, and which
    --active-content strip, having taken such markup out of the pages,
    stops for where any is left."""
    import os
    rows = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
        for name in sorted(files):
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path) \
                    or not name.lower().endswith(OOXML_EXTENSIONS):
                continue
            where = os.path.relpath(path, folder).replace(os.sep, "/")
            try:
                found = ooxml(path)
            except Exception as exc:
                found = [("", f"not read ({type(exc).__name__})", 1, "")]
            rows += [(where,) + row for row in found]
    return rows


class _Spliced(list):
    """What goes in a node's place in its list: none, one, or more."""


def _is_attr(value):
    return (isinstance(value, list) and len(value) == 3 and isinstance(value[0], str)
            and isinstance(value[1], list) and isinstance(value[2], list)
            and all(isinstance(kv, list) and len(kv) == 2 for kv in value[2]))


def _attributes(attr, tag, found, strip):
    """An element's attributes (id, classes, [[key, value]]), its active
    ones found and, with strip, taken out, or held (_held), in place. A div
    or span of class embed is html-raw.lua's <iframe>, its attributes the
    frame's, which target-blocks.lua writes."""
    if not _is_attr(attr):
        return
    frame = tag in ("div", "span") and "embed" in attr[1]
    if frame:
        tag = "iframe"
    kept = []
    for key, value in attr[2]:
        said = _active_attribute(tag, key, value)
        if said:
            found.add(*said)
        if not said or not strip:
            kept.append([key, value])
        elif _held(key, value):
            kept.append([key, _held(key, value)])
        if said and strip and frame and said[0] == GRANTED and HELD_CLASS not in attr[1]:
            attr[1].append(HELD_CLASS)
    attr[2][:] = kept


def page_rows(doc):
    """[(what, count, example)] for a page's JSON: what's active in its
    own markup (the module's description)."""
    found = _Finding()
    _page_walk(doc, found, False, *_left_open_fragments(doc))
    return [(what, count, example) for _, what, count, example in found.rows()]


def strip_page(doc):
    """(the page's JSON without its active parts, [(what, count,
    example)] of what was taken out)."""
    found = _Finding()
    out = _page_walk(doc, found, True, *_left_open_fragments(doc))
    return out, [(what, count, example) for _, what, count, example in found.rows()]


# What --active-content strip takes out of a file a target copies as it
# is: an SVG's markup (clean_html), and a PDF's scripts and actions
# (strip_pdf_bytes), in each target's own copy and the copies inside an
# EPUB, a Word file, or a PowerPoint file it writes. What's left is
# checked again, and what can't be taken out stops the run (strip_file's
# left). --active-content refuse checks the same (check_folder).
STRIPPED_FILES = (".svg", ".pdf")
STRIPPED_ZIPS = (".epub", ".docx", ".pptx")


def _file_kind(path):
    """How strip_folder and check_folder take a file a target holds as
    a file, not a zip's member: "pdf" or "markup" by its name (.pdf,
    .svg), else markup_kind's "markup", "gzip", or "unread" for one that
    isn't a page (a target's pages are the run's, written from pages
    already checked, and read again by check_pages), or None."""
    lower = path.lower()
    if lower.endswith(".pdf"):
        return "pdf"
    if lower.endswith(".svg"):
        return "markup"
    if lower.endswith(PAGE_EXTENSIONS):
        return None
    return markup_kind(path)


def strippable(path):
    """Whether --active-content strip takes what can run out of a file
    like this where a target copies it: a PDF, an SVG, and markup other
    than a page (markup_kind), compressed or not; not a web archive."""
    return _file_kind(path) in ("pdf", "markup", "gzip")


def strip_svg_bytes(data, every=False):
    """(bytes, [(what, count, example)], why left): an SVG's bytes with
    what can run in it taken out, UTF-8 or ASCII, the rest as it was;
    one that can't be, the same bytes and why: in another encoding, or
    taken out whole, which would leave nothing of it (markup a browser
    would still find live once cleaned, clean_html, among it). every,
    clean_html's."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data, [], "not UTF-8, which the run can't strip"
    cleaned, rows = clean_html(text, every)
    if not rows:
        return data, [], None
    if not cleaned.strip():
        return data, rows, ("what can run in it couldn't be taken out apart from the rest, "
                            "as a browser would read it")
    return cleaned.encode("utf-8"), rows, None


# A link's action whose address a browser would run (javascript: and
# SCRIPT_SCHEMES' others), as a PDF reader may hand it to one; a link to
# any other address is kept.
SCRIPT_LINKS = "links to a script's address (javascript: and the like)"


def _is_script(address, files):
    """Whether a URI action's address is a script's."""
    return _script_address(str(address))


def _script_link(value, files):
    """Whether value is a URI action whose address is a script's."""
    import pikepdf
    return isinstance(value, pikepdf.Dictionary) and str(value.get("/S", "")) == "/URI" \
        and files.ask(_is_script, value.get("/URI", ""))


def _pdf_action(value, files):
    """Whether value is an action strip_pdf_bytes takes out: one
    PDF_ACTIONS names, or a link to a script's address."""
    import pikepdf
    return isinstance(value, pikepdf.Dictionary) and (
        str(value.get("/S", "")) in PDF_ACTIONS or _script_link(value, files))


def _action_said(value, files):
    """What the report calls an action taken out."""
    return SCRIPT_LINKS if _script_link(value, files) else f"{str(value.get('/S'))[1:]} actions"


# A link to another PDF of the book's, as LaTeX's hyperref writes one
# (GoToR to a file's name), which is kept as a link to its address: a
# name of a file beside it or under it, and no drive, server, or scheme
# (a Windows share's \\server\ would send the reader's login there).
LOCAL_PDF = re.compile(r"(?![\s./\\])(?!.*(?:\.\./|\\|:))[^\x00-\x1f]{1,400}\.pdf\Z", re.I)


def _local_pdf(name, files):
    """A PDF's string as text, where it's a name LOCAL_PDF takes, or None."""
    import pikepdf
    text = str(name) if isinstance(name, pikepdf.String) else ""
    return text if LOCAL_PDF.match(text) else None


def _local_link(action, files):
    """A GoToR action's file, where it's one LOCAL_PDF takes, or None: a
    name, or a file spec (as LaTeX's tagging writes one) whose every name
    is, with no file system of its own (a URL's), no file in it, and no
    related files."""
    import pikepdf
    if not isinstance(action, pikepdf.Dictionary) or str(action.get("/S", "")) != "/GoToR":
        return None
    target = action.get("/F")
    names = [target]
    if isinstance(target, pikepdf.Dictionary):
        if any(key in target for key in ("/FS", "/EF", "/RF")):
            return None
        names = [target.get(key) for key in ("/UF", "/F", "/DOS", "/Mac", "/Unix")
                 if key in target]
    said = {files.ask(_local_pdf, name) for name in names}
    return said.pop() if len(said) == 1 else None


def _cut_array(array, kept):
    """A PDF's array made kept, some of its own items in order, in place.
    The rest go from its end: one taken out of the middle moves every item
    after it, 6 seconds for half of 200,000. One that loses nothing isn't
    written, since a number comes back written another way (.5 as 0.5)."""
    if len(kept) == len(array):
        return
    for index, item in enumerate(kept):
        array[index] = item
    for index in reversed(range(len(kept), len(array))):
        del array[index]


def _strip_annotations(annotations, files):
    """The annotations that play or open something taken out of a list of
    them, in place, so that a list many pages share is gone through once."""
    import pikepdf
    _cut_array(annotations, [a for a in annotations if not (
        isinstance(a, pikepdf.Dictionary) and str(a.get("/Subtype", "")) in PDF_ANNOTATIONS)])


def _strip_dictionary(here, found, is_root, counted, files):
    """What can run taken out of one of a PDF's dictionaries, in place."""
    import pikepdf
    if "/AA" in here:
        found.add("actions on a page, a field, or an annotation")
        del here["/AA"]
    if "/AF" in here:
        specs = _af_specs(here.get("/AF"))
        kept = _attached(here, is_root, found, counted, files)
        if kept is None or len(kept) != len(specs):
            if kept:
                here.AF = pikepdf.Array(kept)
            else:
                del here["/AF"]
    for key in sorted(here.keys()):
        value = here[key]
        if _pdf_action(value, files):
            address = _local_link(value, files)
            if address:
                here[key] = pikepdf.Dictionary(Type=pikepdf.Name.Action, S=pikepdf.Name.URI,
                                               URI=pikepdf.String(address))
                found.add("links to another PDF, kept as links to its address")
            else:
                found.add(_action_said(value, files))
                del here[key]
        elif key == "/Annots" and isinstance(value, pikepdf.Array):
            before = len(value)
            files.ask(_strip_annotations, value)
            for _ in range(before - len(value)):
                found.add("media, 3D, and attached-file annotations")


def strip_pdf_bytes(data):
    """(bytes, [(what, count, example)], why left): a PDF's bytes without
    its scripts and actions: the action on opening unless it goes to a
    page, the document's, a page's, a field's, and an annotation's
    actions (/AA), every action PDF_ACTIONS names wherever it's put (a
    link's, an outline entry's, the next of another's) and every link to
    a script's address (its annotation kept, a link that does nothing),
    the named scripts
    and attached files, the name tree's and those an object's /AF
    names (a formula's MathML and TeX source and a known file kept,
    _kept_file and _kept_af), the
    form (its fields' looks kept, as annotations that do nothing), and
    the annotations PDF_ANNOTATIONS names (media, 3D, attached files).
    Its pages, links to a page or an address, and outline kept. One
    that's encrypted or signed, whose signature this would break, is
    left, and why."""
    import io
    import pikepdf
    found, files = _Finding(), _Files()
    counted = set()          # attached files counted, by their object
    with pikepdf.open(io.BytesIO(data)) as doc:
        if doc.is_encrypted:
            return data, [], "encrypted, which the run can't strip"
        root = doc.Root
        form = root.get("/AcroForm")
        try:
            signed = isinstance(form, pikepdf.Dictionary) and int(form.get("/SigFlags", 0)) & 1
        except (TypeError, ValueError):
            signed = False
        if signed or "/Perms" in root:
            return data, [], "signed, and taking anything out would break its signature"
        action = root.get("/OpenAction")
        if isinstance(action, pikepdf.Dictionary) and str(action.get("/S", "")) != "/GoTo":
            found.add("an action on opening", str(action.get("/S", "")))
            del root["/OpenAction"]
        names = root.get("/Names")
        if isinstance(names, pikepdf.Dictionary):
            if "/JavaScript" in names:
                found.add("JavaScript", "in the name tree")
                del names["/JavaScript"]
            if "/EmbeddedFiles" in names:
                # A formula's MathML (_formula_files) and a known file
                # (_kept_file) kept, the rest taken out, a tree that can't
                # be read whole taken out whole.
                formulas = _formula_files(doc, files)
                entries, whole = _name_entries(names.EmbeddedFiles)
                claims = _claims_pdfa4f(root)
                notes = [(key, spec) for key, spec in entries
                         if claims and not _kept_file(spec, formulas, files)
                         and _is_plain_note(key, spec, files)] if whole else []
                for _ in notes:
                    found.add(PDFA4F_KEPT, PDFA4F_NAME)
                kept = [(key, spec) for key, spec in entries if _kept_file(spec, formulas, files)] \
                    + notes if whole else []
                noted = {spec.objgen for _, spec in notes}
                counted.update(spec.objgen for _, spec in entries
                               if isinstance(spec, pikepdf.Object) and spec.is_indirect
                               and not _kept_file(spec, formulas, files)
                               and spec.objgen not in noted)
                if len(kept) != len(entries) or not whole:
                    found.add("attached files", "in the name tree")
                    if not kept and claims:
                        # PDF/A-4f asks for at least one: the note, as
                        # LaTeX gives a document with nothing attached.
                        kept = [_pdfa4f_note(doc, _note_date(
                            [spec for _, spec in entries
                             if isinstance(spec, pikepdf.Dictionary)]))]
                        found.add("a PDF/A-4f note", PDFA4F_NAME)
                    if kept:
                        kept.sort(key=lambda entry: bytes(entry[0]))
                        names.EmbeddedFiles = pikepdf.Dictionary(Names=pikepdf.Array(
                            [part for entry in kept for part in entry]))
                    else:
                        del names["/EmbeddedFiles"]
        if "/AcroForm" in root:
            found.add("a form", "")
            del root["/AcroForm"]
        # Every dictionary and array, an indirect object's and those
        # written inside it: what's in it that can run goes. One that isn't
        # read whole has the PDF left as it is, and said.
        try:
            for obj in list(doc.objects):
                for here in _nested(obj):
                    if isinstance(here, pikepdf.Dictionary):
                        _strip_dictionary(here, found, here is obj and obj.is_indirect
                                          and obj.objgen == root.objgen, counted, files)
                        continue
                    kept = []
                    for item in here:
                        if _pdf_action(item, files):
                            found.add(_action_said(item, files))
                        else:
                            kept.append(item)
                    _cut_array(here, kept)
        except _Nested:
            return data, [], PDF_UNREAD
        said = _said(doc)
        if _given_up(said):
            return data, [], PDF_UNREAD
        # What another reader may read otherwise isn't in what's written
        # again: qpdf writes what it read, by one table, from the header.
        left, unread = _left_out(data, doc, False)
        if left:
            found.add(PDF_LEFT_OUT, ", ".join(left))
        why = _otherwise(said, data[:len(PDF_BEGINS)]) or (
            "an object its table leaves out that couldn't be read" if unread else "")
        if why:
            found.add(PDF_AGAIN, why)
        rows = [(what, count, example) for _, what, count, example in found.rows()]
        if all(what in NOTICES for what, _, _ in rows):
            # Nothing taken out, so nothing written again.
            return data, rows, None
        out = io.BytesIO()
        pdfsave.save(doc, out)
    return out.getvalue(), rows, None


def _kind_of(name, kind):
    return kind or ("markup" if name.lower().endswith(".svg") else "pdf")


# What's said of a file in place of what it holds, where the check can't
# read it (unread).
NO_PIKEPDF = "pikepdf, which reads a PDF, isn't installed"
ENCRYPTED = "encrypted, which the check can't read"


def unread(error):
    """What's said of a file the check couldn't read for error: a PDF
    without pikepdf, one that opens with a password alone, or any other."""
    if isinstance(error, ImportError):
        return NO_PIKEPDF
    name = type(error).__name__
    return ENCRYPTED if name == "PasswordError" else f"not read ({name})"


# Every finding that a file, or a part of it, wasn't read, but for unread's
# "not read (...)", which names the error.
UNREAD = frozenset((NO_PIKEPDF, ENCRYPTED, WEB_ARCHIVE, OLD_OFFICE, TOO_BIG, PART_TOO_BIG,
                    PART_NOT_XML, MANY_MEMBERS, PACKED_TOO_BIG, MARKUP_UNREAD, PDF_UNREAD,
                    UNREAD_ENCODING,
                    NO_BROWSER_PARSER))


def is_unread(what):
    """Whether a finding is that a file wasn't read, and not what it holds;
    where in the file it is, and a colon, may come first
    (importpages.file_findings)."""
    return any(said in UNREAD or said.startswith("not read (")
               for said in (what, what.rpartition(": ")[2]))


def holds(whats):
    """What's said of a file with these findings, before they're listed:
    that it holds what can run, or that it can't be read to tell."""
    unread_ = [is_unread(what) for what in whats]
    if not any(unread_):
        return "holds what can run in a reader's browser"
    if all(unread_):
        return "can't be read to tell whether it holds what can run in a reader's browser"
    return "holds what can run in a reader's browser, and can't all be read"


def _left_in(name, data, kind=None, html=None):
    """What check still finds in a stripped file's bytes, or a PDF's path,
    [(what, count, example)], a link to another PDF beside it kept; kind,
    _file_kind's, or by the name, an SVG's or a PDF's; html, whether
    markup is read as a browser reads a page, by the name where it's None
    (an EPUB's member is read as its manifest says: epub_readings)."""
    import io
    kind = _kind_of(name, kind)
    html = served_as_html(name) if html is None else html
    if kind == "gzip":
        inner = _gunzip(data)
        rows = [("", PACKED_TOO_BIG, 1, "")] if inner is None \
            else markup_bytes(inner, html)
    elif kind == "markup":
        rows = markup_bytes(data, html)
    elif kind == "unread":
        rows = [("", UNREAD_EXTENSIONS.get(os.path.splitext(name.lower())[1],
                                           UNREAD_EXTENSIONS[".mht"]), 1, "")]
    else:
        rows = pdf(data if isinstance(data, str) else io.BytesIO(data), local_links=True)
    return [(what, count, example) for _, what, count, example in rows]


def _found_in(name, data, kind=None, html=None):
    """_left_in, for a file the run checks and doesn't strip: one that
    can't be read is a finding."""
    try:
        return _left_in(name, data, kind, html)
    except Exception as exc:
        return [(unread(exc), 1, "")]


def _member_readings(archive, infos, zip_name):
    """{a member's name: [(kind, html)]} of the members of a zip that are
    checked and stripped: an SVG and a PDF by their names, as (None, None),
    and in an EPUB of no more members than are read (MEMBERS_LIMIT) every
    member that's markup or a PDF by what the manifest calls it, or by how
    it's named and begins, otherwise than its name alone says
    (epub_readings); a page as its name has it read is check_pages' and a
    copy's own to read."""
    readings = epub_readings(archive, infos) \
        if zip_name.lower().endswith(".epub") and len(infos) <= MEMBERS_LIMIT else {}
    for info in infos:
        if not info.is_dir() and info.filename.lower().endswith(STRIPPED_FILES):
            readings[info.filename] = [(None, None)] + readings.get(info.filename, [])
    return readings


def _member_found(name, data, readings):
    """_found_in by each of a member's readings, each kind of finding once,
    with the most found of it."""
    rows = {}
    for kind, html in readings:
        for what, count, example in _found_in(name, data, kind, html):
            if what not in rows or rows[what][0] < count:
                rows[what] = (count, example)
    return [(what, count, example) for what, (count, example) in rows.items()]


def check_folder(folder):
    """What can run in the SVGs and PDFs under folder, no link followed,
    as files and inside its EPUBs and Word and PowerPoint files
    (STRIPPED_ZIPS), and in whatever else an EPUB holds that's markup or a
    PDF by its manifest's word, its name, or its first bytes
    (epub_readings), as strip_folder would find it, a link to another PDF
    beside it not counted: [(the file's path from folder, the member or
    "", what, count, example)]. For --active-content refuse, the run's own
    PDFs among them, where a page's raw LaTeX, or its link to a run: or
    file: address, can put an action."""
    import os
    rows = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
        for name in sorted(files):
            path = os.path.join(root, name)
            lower = name.lower()
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            kind = None if lower.endswith(STRIPPED_ZIPS) else _file_kind(path)
            if not (kind or lower.endswith(STRIPPED_ZIPS)):
                continue
            where = os.path.relpath(path, folder).replace(os.sep, "/")
            if kind == "pdf":
                rows += [(where, "") + row for row in _found_in(name, path)]
                continue
            if kind:
                with open(path, "rb") as fh:
                    data = fh.read(READ_LIMIT + 1)
                rows += [(where, "") + row for row in _found_in(name, data, kind)]
                continue
            try:
                with zipfile.ZipFile(path) as archive:
                    infos = archive.infolist()
                    if len(infos) > MEMBERS_LIMIT:
                        rows.append((where, "", MANY_MEMBERS, len(infos), ""))
                        continue
                    readings = _member_readings(archive, infos, name)
                    for info in infos:
                        if info.filename not in readings:
                            continue
                        data = _read_member(archive, info)
                        found = [(TOO_BIG, 1, "")] if data is None \
                            else _member_found(info.filename, data, readings[info.filename])
                        rows += [(where, info.filename) + row for row in found]
            except bags.UNREAD_ZIP as exc:
                rows.append((where, "", f"not read ({type(exc).__name__})", 1, ""))
    return rows


def _strip_gzip_bytes(data, every=False):
    """strip_svg_bytes through a gzip stream, written again as gzip with
    no name or time in its header."""
    import gzip
    inner = _gunzip(data)
    if inner is None:
        return data, [], "compressed markup too big or broken to strip"
    new, rows, why = strip_svg_bytes(inner, every)
    if why or not rows:
        return data, rows, why
    return gzip.compress(new, mtime=0), rows, None


def _may_hold_xslt(data):
    """Whether a markup file's bytes name XSLT's namespace or a style
    sheet's instruction, in any encoding the check reads: a cheap test for
    whether to read the file again for XSLT."""
    plain = data.replace(b"\0", b"").lower()
    return b"xsl/transform" in plain or b"xml-stylesheet" in plain


def _strip_bytes(name, data, kind=None, html=None):
    kind = _kind_of(name, kind)
    if kind == "unread":
        return data, [], _left_in(name, data, kind)[0][0]
    stripper = {"markup": strip_svg_bytes, "gzip": _strip_gzip_bytes}.get(kind, strip_pdf_bytes)
    try:
        new, rows, why = stripper(data)
    except ImportError:
        return data, [], "pikepdf, which strips a PDF, isn't installed"
    except Exception as exc:  # one that can't be read is left, and said
        name_of = type(exc).__name__
        return data, [], "encrypted, which the run can't strip" if name_of == "PasswordError" \
            else f"not read ({name_of})"
    if why:
        # Left as it is: what holds nothing that can run needn't stop the run.
        try:
            holds = [row for row in _left_in(name, data, kind, html) if row[0] not in NOTICES]
        except Exception:
            holds = True
        return data, rows, why if holds else None
    # What's left is looked for where something was taken out, where the
    # file may hold XSLT, which the check finds and no stripper takes
    # out (a style sheet stripped of what it would make is no style
    # sheet), and where an XML parser reads the file, which the cleaner
    # doesn't read as one does: what such a parser still finds is taken
    # out again with every element's content read as markup.
    as_xml = kind in ("markup", "gzip") and not (served_as_html(name) if html is None else html)
    left = [row for row in _left_in(name, new, kind, html) if row[0] not in NOTICES] \
        if rows or as_xml or (kind == "markup" and _may_hold_xslt(new)) else []
    if left and as_xml:
        again, more, unread = stripper(data, True)
        if not unread and not [row for row in _left_in(name, again, kind, html)
                               if row[0] not in NOTICES]:
            return again, more, None
    if left:
        return data, rows, "still holds " + ", ".join(w for w, _, _ in left[:4])
    return new, rows, None


def strip_file(path):
    """A file a target copies as it is, stripped in place: an SVG, a PDF,
    or markup other than a page, compressed or not (_file_kind), or each
    SVG or PDF member of an EPUB, a Word file, or a PowerPoint file
    (STRIPPED_FILES in STRIPPED_ZIPS), and whatever else an EPUB holds
    that's markup or a PDF but a page by its name (_member_readings),
    every other member and each member's entry kept. A web archive can't
    be, and is left.
    [(the member or "", what, count, example)] taken out, and [(the
    member or "", why)] for each that holds what can run and can't be
    stripped, which is left as it was."""
    import os
    import zipfile
    lower = path.lower()
    kind = None if lower.endswith(STRIPPED_ZIPS) else _file_kind(path)
    if kind:
        with open(path, "rb") as fh:
            data = fh.read()
        new, rows, why = _strip_bytes(path, data, kind)
        if why:
            return [], [("", why)]
        if new != data:
            with open(path, "wb") as fh:
                fh.write(new)
        return [("", w, c, e) for w, c, e in rows], []
    if not lower.endswith(STRIPPED_ZIPS):
        return [], []
    taken, left, changed = [], [], {}
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        try:
            readings = _member_readings(archive, infos, path)
        except bags.UNREAD_ZIP as exc:
            # A member whose first bytes tell what it is couldn't be read:
            # the check's word for such a zip (check_folder).
            return [], [("", f"not read ({type(exc).__name__})")]
        for info in infos:
            if info.filename not in readings:
                continue
            (kind, html), others = readings[info.filename][0], readings[info.filename][1:]
            if kind and info.file_size > READ_LIMIT:
                left.append((info.filename, TOO_BIG))
                continue
            data = bags.read_member(archive, info)
            # One read otherwise than by its name is left alone unless that
            # reading finds something: the cleaner reads as a page is read,
            # and can't read a long package document whole.
            if kind and not [what for what, _count, _example
                             in _member_found(info.filename, data, readings[info.filename])
                             if what not in NOTICES]:
                continue
            new, rows, why = _strip_bytes(info.filename, data, kind, html)
            # One the manifest lists two ways is read the other way too.
            still = [] if why else [what for what, _count, _example
                                    in _member_found(info.filename, new, others)
                                    if what not in NOTICES]
            if why or still:
                left.append((info.filename, why or "still holds " + ", ".join(still[:4])))
                continue
            taken += [(info.filename, w, c, e) for w, c, e in rows]
            if new != data:
                changed[info.filename] = new
    if changed and not left:
        tmp = path + ".active"
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(tmp, "w") as out:
            for info in source.infolist():
                out.writestr(info, changed.get(info.filename) or bags.read_member(source, info),
                             compress_type=info.compress_type)
        os.replace(tmp, path)
    return taken, left


def strip_folder(folder):
    """strip_file for every file under folder, no link followed: [(the
    file's path from folder, the member or "", what, count, example)],
    and [(the file's path, the member or "", why)] left."""
    import os
    taken, left = [], []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
        for name in sorted(files):
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path) \
                    or not (name.lower().endswith(STRIPPED_ZIPS) or _file_kind(path)):
                continue
            where = os.path.relpath(path, folder).replace(os.sep, "/")
            some, kept = strip_file(path)
            taken += [(where,) + row for row in some]
            left += [(where,) + row for row in kept]
    return taken, left



# A target's pages, as files and inside its EPUB, read again before the
# target is put in place (convert.py's refuse_active_target and
# strip_active_target). Each was written from a page already checked
# (page_rows, strip_page), but a filter that runs as a target is written
# can still make markup the check never saw: own-colors.lua, rewriting a
# raw tag's class, once made a word inside another attribute's value an
# event handler of its own, which the page and the EPUB then held. A
# notice stops nothing here either: a book's embedded player (PLAYERS)
# is kept.


def _page_findings(name, data, xml=None):
    """What can run in a page's bytes as a browser reads it, [(what,
    count, example)], a notice (a book's embedded player) left out, and a
    picture Pandoc wrote as an <embed> not counted (_written_picture);
    xml, markup_bytes', True for a page an EPUB holds."""
    try:
        rows = markup_bytes(data, served_as_html(name), written=True, xml=xml)
    except Exception as exc:   # as _found_in: anything is a finding, not a traceback
        return [(f"not read ({type(exc).__name__})", 1, "")]
    return [(what, count, example) for _, what, count, example in rows if what not in NOTICES]


def _pages_under(folder):
    """(path, its path from folder) for each page (PAGE_EXTENSIONS) and
    EPUB under folder, no link followed."""
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
        for name in sorted(files):
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path) \
                    or not name.lower().endswith(PAGE_EXTENSIONS + (".epub",)):
                continue
            yield path, os.path.relpath(path, folder).replace(os.sep, "/")


def _epub_page_findings(path, where):
    """[(where, the member, what, count, example)] for each page inside
    an EPUB, each read no further than it declares, and as an XML parser
    reads it, which an EPUB's reader is, beside how its name has it
    read."""
    rows = []
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > MEMBERS_LIMIT:
                return [(where, "", MANY_MEMBERS, len(infos), "")]
            for info in infos:
                if info.is_dir() or not info.filename.lower().endswith(PAGE_EXTENSIONS):
                    continue
                data = _read_member(archive, info)
                found = [(TOO_BIG, 1, "")] if data is None \
                    else _page_findings(info.filename, data, xml=True)
                rows += [(where, info.filename) + row for row in found]
    except bags.UNREAD_ZIP as exc:
        rows.append((where, "", f"not read ({type(exc).__name__})", 1, ""))
    return rows


def check_pages(folder, own_script=None):
    """What can run, as a browser reads it, in the pages under folder, as
    files and inside its EPUBs, no link followed: [(the file's path from
    folder, the member or "", what, count, example)], a book's embedded
    player left out (above). own_script, for pages whose own scripts the
    run wrote (a reveal.js presentation's): each page read as a browser
    reads it alone (browser_findings), those scripts passed over."""
    rows = []
    for path, where in _pages_under(folder):
        if path.lower().endswith(".epub"):
            rows += _epub_page_findings(path, where)
            continue
        with open(path, "rb") as fh:
            data = fh.read(READ_LIMIT + 1)
        found = _page_findings(path, data) if own_script is None \
            else _own_scripts_findings(data, own_script)
        rows += [(where, "") + row for row in found]
    return rows


def _own_scripts_findings(data, own_script):
    """_page_findings for a page whose own scripts the run wrote, read as a
    browser reads it, those scripts passed over (browser_findings)."""
    if len(data) > READ_LIMIT:
        return [(TOO_BIG, 1, "")]
    text = _markup_text(data)
    if text is None:
        return [(_unread_why(data), 1, "")]
    found = browser_findings(text, fragment=False, written=True, own_script=own_script)
    return [(what, count, example) for _, what, count, example in found.rows()
            if what not in NOTICES]


def strip_page_bytes(name, data, xml=None):
    """A page's bytes with what can run taken out, as raw HTML's is
    (clean_html), a book's embedded player kept: (the bytes, [(what, count,
    example)] taken, why it couldn't be or None). One that couldn't is as
    it was. xml, _page_findings': what an XML parser still finds in the
    page is taken out again with every element's content read as markup
    (clean_html's every)."""
    if len(data) > READ_LIMIT:
        return data, [], TOO_BIG
    if not _page_findings(name, data, xml):
        return data, [], None
    new, rows, why = strip_svg_bytes(data)
    still = [] if why else _page_findings(name, new, xml)
    if still and ((not served_as_html(name)) if xml is None else xml):
        again, more, unread = strip_svg_bytes(data, True)
        if not unread and not _page_findings(name, again, xml):
            return again, more, None
    if why or still:
        return data, [], why or "still holds " + ", ".join(w for w, _, _ in still[:4])
    return new, rows, None


def strip_pages(folder):
    """Each page under folder, as a file, with what can run taken out in
    place, as raw HTML's is (clean_html), a book's embedded player kept:
    for a target whose pages are copies of the book's own (format: source), not
    written from the checked pages. A page inside an EPUB isn't stripped
    here (lib/epubremediate.py's are as it's written). ([(the file's path from folder, the member or "", what, count,
    example)] taken, [(the file's path, the member or "", why)] left: a
    page that holds what can run and can't be stripped, left as it was)."""
    taken, left = [], []
    for path, where in _pages_under(folder):
        if path.lower().endswith(".epub"):
            left += [(where, member, what) for where, member, what, _count, _example
                     in _epub_page_findings(path, where)]
            continue
        with open(path, "rb") as fh:
            data = fh.read(READ_LIMIT + 1)
        new, rows, why = strip_page_bytes(path, data)
        if why:
            left.append((where, "", why))
        if new == data:
            continue
        with open(path, "wb") as fh:
            fh.write(new)
        taken += [(where, "", what, count, example) for what, count, example in rows]
    return taken, left

# ---- run apart, for a program that checks another's files ----

FINDINGS_JOB, FINDINGS_RESULT, FINDINGS_FILES = "job.json", "result.json", "files"


def check_inside(work):
    """The program a caller runs apart (sandbox.python_apart) on files it
    copied, as bytes, into work's files/: each file the job names, by its
    name there, checked as check checks one where checked takes it, and
    what was found written to the result, {name: [[inside, what, count,
    example]]}. Nothing else is read or written."""
    import json
    with open(os.path.join(work, FINDINGS_JOB), encoding="utf-8") as fh:
        job = json.load(fh)
    result = {}
    for name in job.get("files", []):
        path = os.path.join(work, FINDINGS_FILES, os.path.basename(str(name)))
        try:
            found = check(path) if checked(os.path.basename(path), path) else []
        except Exception as exc:  # said, never a traceback
            found = [("", f"not read ({type(exc).__name__})", 1, "")]
        result[name] = [list(row) for row in found]
    with open(os.path.join(work, FINDINGS_RESULT), "w", encoding="utf-8") as fh:
        json.dump(result, fh)


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--inside":
        check_inside(sys.argv[2])
    else:
        sys.exit("activecontent.py --inside FOLDER: import-pages.py runs it.")

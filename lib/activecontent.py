"""What a part's files can do besides be read (the active-content report).

A structural check, TextbookImprover's own: it reads each file's
structure and runs nothing in it. It isn't a virus scan and doesn't say a
file is malicious: it names what a published source has no need of, so a
person can judge it before the book goes out.

- **Word, PowerPoint, and Excel files** (zipped XML): macros, Excel 4
  macro sheets, embedded objects and controls, relationships to files or
  addresses outside the file other than plain links (a template fetched
  as it opens, a frame, a subdocument), and fields that fetch or run
  (DDE, INCLUDETEXT, INCLUDEPICTURE). A chart's own workbook, which Word
  and PowerPoint keep among a file's embedded objects, is accepted.
- **OpenDocument files:** macros (Basic/, Scripts/), event listeners,
  embedded objects other than a chart, and applets, plug-ins, and frames.
- **PDFs** (pikepdf): an action on opening other than going to a page,
  document and page actions, JavaScript, attached files (but a
  formula's MathML, as LaTeX's tagging attaches it), forms (XFA among
  them), and launch, submit, import, and remote-go-to actions, rich
  media, movies, sounds, and 3D.
- **HTML pages and SVG pictures:** scripts, event handlers, javascript:
  and other script addresses, embedded frames, objects, and applets,
  forms, a refresh that sends the reader elsewhere, an SVG animation that
  sets a link, an SVG's foreignObject, and an SVG that declares entities,
  which can hold markup no tag shows.
- **An old binary Office file** (.doc, .ppt, .xls) is named as one this
  check can't read.

A page's own markup, as Pandoc read it, is checked by the same rules
(page_rows), for convert.py's --no-active-content and
--strip-active-content: raw HTML, every element's attributes (an event
handler Pandoc writes back as it read it), and each link's and picture's
address. clean_html and strip_page take out what they find: a script and
what it holds, a frame, object, embed, applet, or form element (what a
form or a frame holds kept as text), an SVG's foreignObject, a refresh,
an animation that sets a link, an event handler, srcdoc, and an address
with a script's scheme; a link with one is its words, a picture its
alternative text. A picture's data: address is a picture's own, which a
browser shows as a picture, running nothing in it, and is kept. A
fragment that declares entities goes whole.

Each file is read with limits: no more than READ_LIMIT bytes of a page,
a picture, or a zip's member, and a zip's members counted.
"""

import os
import re
import zipfile
from html.parser import HTMLParser

READ_LIMIT = 32 * 1024 * 1024
MEMBERS_LIMIT = 20000
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

OOXML_EXTENSIONS = (".docx", ".docm", ".dotx", ".dotm", ".pptx", ".pptm", ".potx", ".potm",
                    ".ppsx", ".ppsm", ".xlsx", ".xlsm", ".xltx", ".xltm", ".xlam", ".ppam")
ODF_EXTENSIONS = (".odt", ".ott", ".odp", ".otp", ".ods", ".ots", ".odg", ".otg", ".odf")
OLD_OFFICE_EXTENSIONS = (".doc", ".dot", ".ppt", ".pot", ".pps", ".xls", ".xlt")
PAGE_EXTENSIONS = (".html", ".htm", ".xhtml")
EXTENSIONS = OOXML_EXTENSIONS + ODF_EXTENSIONS + OLD_OFFICE_EXTENSIONS + PAGE_EXTENSIONS \
    + (".pdf", ".svg")

REL = re.compile(rb"<Relationship\b[^>]*>")
FIELD = re.compile(rb"<w:instrText[^>]*>([^<]*)</w:instrText>|w:instr=\"([^\"]*)\"")
FIELD_WORDS = (b"DDEAUTO", b"DDE", b"INCLUDETEXT", b"INCLUDEPICTURE", b"IMPORT")
SCRIPT_SCHEMES = ("javascript:", "vbscript:", "livescript:", "data:text/html",
                  "data:application/xhtml", "data:image/svg+xml")
URL_ATTRIBUTES = ("href", "xlink:href", "src", "action", "formaction", "data", "poster",
                  "background", "lowsrc", "dynsrc", "codebase", "srcdoc",
                  # what an SVG animation sets an attribute to
                  "to", "from", "values", "by")
PDF_ACTIONS = ("/JavaScript", "/Launch", "/SubmitForm", "/ImportData", "/GoToR", "/GoToE",
               "/Rendition", "/Movie", "/Sound")
PDF_ANNOTATIONS = ("/RichMedia", "/FileAttachment", "/Movie", "/Sound", "/3D", "/Screen")


def _attr(tag, name):
    m = re.search(name + rb'\s*=\s*"([^"]*)"', tag) or re.search(name + rb"\s*=\s*'([^']*)'", tag)
    return m.group(1).decode("utf-8", "replace") if m else ""


def _cut(address):
    """An address without its query, fragment, or user name: what the
    report says of where a relationship leads."""
    text = "".join(ch for ch in address if ch.isprintable())
    text = re.sub(r"^([a-zA-Z][\w+.-]*://)[^/@]*@", r"\1", text)
    return re.split(r"[?#]", text, maxsplit=1)[0][:200]


class _Finding(dict):
    """{what: [count, an example]}, kept in the order found."""

    def add(self, what, example=""):
        if what in self:
            self[what][0] += 1
        else:
            self[what] = [1, example]

    def rows(self, inside=""):
        return [(inside, what, count, example) for what, (count, example) in self.items()]


def _read_member(archive, info):
    """A zip member's bytes, or None when it's bigger than the limit."""
    if info.file_size > READ_LIMIT:
        return None
    with archive.open(info) as fh:
        data = fh.read(READ_LIMIT + 1)
    return None if len(data) > READ_LIMIT else data


def ooxml(path):
    """A Word, PowerPoint, or Excel file's active parts: [(inside, what,
    count, example)]."""
    found = _Finding()
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MEMBERS_LIMIT:
            return [("", "too many members to check", len(infos), "")]
        names = [i.filename for i in infos]
        lower = [n.lower() for n in names]
        for name, low in zip(names, lower):
            if low.endswith(("vbaproject.bin", "vbadata.xml", "vbaprojectsignature.bin")):
                found.add("macros", name)
            elif "/macrosheets/" in low:
                found.add("Excel 4 macro sheets", name)
            elif "/activex/" in low or "/ctrlprops/" in low:
                found.add("controls", name)
        # A chart's workbook: an embedding a chart part's relationships
        # name, which Word and PowerPoint keep for the chart's data.
        charts = set()
        for info, low in zip(infos, lower):
            if "/charts/_rels/" in low and low.endswith(".rels"):
                data = _read_member(archive, info) or b""
                folder = os.path.dirname(os.path.dirname(info.filename))
                for tag in REL.findall(data):
                    target = _attr(tag, rb"Target")
                    if b'TargetMode="External"' not in tag and target:
                        charts.add(os.path.normpath(os.path.join(folder, target))
                                   .replace(os.sep, "/").lower())
        for name, low in zip(names, lower):
            if "/embeddings/" in low and low not in charts:
                found.add("embedded objects", name)
        for info, low in zip(infos, lower):
            if not low.endswith((".rels", ".xml")):
                continue
            data = _read_member(archive, info)
            if data is None:
                found.add("a part too big to check", info.filename)
                continue
            if low == "[content_types].xml":
                if b"macroEnabled" in data or b"vbaProject" in data:
                    found.add("macros", "declared in [Content_Types].xml")
                continue
            if low.endswith(".rels"):
                for tag in REL.findall(data):
                    if b'TargetMode="External"' not in tag:
                        continue
                    kind = _attr(tag, rb"Type").rsplit("/", 1)[-1]
                    if kind != "hyperlink":
                        found.add(f"outside {kind}", _cut(_attr(tag, rb"Target")))
                continue
            text = b" ".join(a or b for a, b in FIELD.findall(data)).upper()
            words = set(re.findall(rb"[A-Z]+", text))
            for word in FIELD_WORDS:
                if word in words:
                    found.add(f"field {word.decode()}", info.filename)
            if b"<ddeLink" in data or b":ddeLink" in data:
                found.add("DDE link", info.filename)
    return found.rows()


def odf(path):
    """An OpenDocument file's active parts."""
    found = _Finding()
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MEMBERS_LIMIT:
            return [("", "too many members to check", len(infos), "")]
        manifest = b""
        for info in infos:
            if info.filename == "META-INF/manifest.xml":
                manifest = _read_member(archive, info) or b""
        charts = {(_attr(tag, rb"manifest:full-path") or "").rstrip("/")
                  for tag in re.findall(rb"<manifest:file-entry\b[^>]*>", manifest)
                  if b"opendocument.chart" in tag}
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
            if not name.endswith(".xml") or top in charts:
                continue
            data = _read_member(archive, info)
            if data is None:
                found.add("a part too big to check", name)
                continue
            for _ in re.finditer(rb"<script:event-listener\b", data):
                found.add("event listeners", name)
            for element, what in ((rb"draw:applet", "applets"), (rb"draw:plugin", "plug-ins"),
                                  (rb"draw:floating-frame", "frames")):
                for _ in re.finditer(rb"<" + element + rb"\b", data):
                    found.add(what, name)
            for tag in re.findall(rb"<draw:object(?:-ole)?\b[^>]*>", data):
                href = _attr(tag, rb"xlink:href")
                if re.match(r"[a-zA-Z][\w+.-]*:", href) or href.startswith(("/", "..")):
                    found.add("outside objects", _cut(href))
    return found.rows()


def pdf(path, local_links=False):
    """A PDF's active parts: path, a PDF's name or a file object.
    local_links: a link to another PDF beside it (LOCAL_PDF) isn't one,
    as strip_pdf_bytes keeps it; the run's own PDFs are checked so
    (check_folder), where a page's link to a handout is one."""
    import pikepdf
    found = _Finding()
    with pikepdf.open(path) as doc:
        root = doc.Root
        if "/OpenAction" in root:
            action = root.OpenAction
            kind = str(action.get("/S", "")) if isinstance(action, pikepdf.Dictionary) else ""
            if kind and kind != "/GoTo":
                found.add("an action on opening", kind)
        if "/AA" in root:
            found.add("document actions", ", ".join(str(k) for k in root.AA.keys()))
        names = root.get("/Names")
        if isinstance(names, pikepdf.Dictionary):
            if "/JavaScript" in names:
                found.add("JavaScript", "named scripts")
            if "/EmbeddedFiles" in names:
                formulas = _formula_files(doc)
                entries, whole = _name_entries(names.EmbeddedFiles)
                if not whole or any(not _kept_file(spec, formulas) for _, spec in entries):
                    found.add("attached files", "in the name tree")
        if "/AcroForm" in root and isinstance(root.AcroForm, pikepdf.Dictionary):
            form = root.AcroForm
            found.add("a form", "with XFA" if "/XFA" in form
                      else f"{len(form.get('/Fields', []))} field(s)")
        # Every dictionary, an indirect object's and those written inside
        # it (an annotation's action is often direct), each reference
        # left to the loop that reaches its object.
        for obj in doc.objects:
            if isinstance(obj, pikepdf.Stream):
                obj = obj.stream_dict
            if not isinstance(obj, (pikepdf.Dictionary, pikepdf.Array)):
                continue
            waiting, seen = [(obj, 0)], 0
            while waiting and seen < 10000:
                here, depth = waiting.pop()
                seen += 1
                if isinstance(here, pikepdf.Dictionary):
                    _pdf_dictionary(here, found, here is obj and obj.is_indirect
                                    and obj.objgen == root.objgen, local_links)
                    # keys(), not values(), which pikepdf 9 lacks
                    children = [here[key] for key in here.keys()]
                elif isinstance(here, pikepdf.Array):
                    children = list(here)
                else:
                    continue
                if depth < 32:
                    waiting += [(child, depth + 1) for child in children
                                if isinstance(child, (pikepdf.Dictionary, pikepdf.Array))
                                and not child.is_indirect]
    return found.rows()


def _pdf_dictionary(obj, found, is_root, local_links=False):
    kind = str(obj.get("/S", ""))
    if kind in PDF_ACTIONS and not (local_links and _local_link(obj)):
        found.add(f"{kind[1:]} actions")
    subtype = str(obj.get("/Subtype", ""))
    if subtype in PDF_ANNOTATIONS:
        found.add(f"{subtype[1:]} annotations")
    if "/AA" in obj and not is_root:
        found.add("actions on a page, a field, or an annotation")


# A formula's MathML as LaTeX's tagging attaches it: a file spec a
# structure element's /AF names, listed in the name tree too, its file's
# type MathML and its name a plain one ending .xml, which the tagging
# gives a formula for assistive technology. Another attached file, or
# one under another name or type, is counted and taken out as any other.
FORMULA_FILE = re.compile(r"[\w.-]{1,100}\.xml\Z")
MATHML = "/application/mathml+xml"


def _formula_files(doc):
    """The objects (objgen) of the file specs that are a formula's MathML."""
    import pikepdf
    kept = set()
    for obj in doc.objects:
        if not isinstance(obj, pikepdf.Dictionary) or str(obj.get("/Type", "")) != "/StructElem":
            continue
        specs = obj.get("/AF")
        if isinstance(specs, pikepdf.Dictionary):
            specs = [specs]
        if not isinstance(specs, (pikepdf.Array, list)):
            continue
        for spec in list(specs)[:100]:
            if _is_formula_file(spec):
                kept.add(spec.objgen)
    return kept


def _is_formula_file(spec):
    import pikepdf
    if not isinstance(spec, pikepdf.Dictionary) or not spec.is_indirect \
            or any(key in spec for key in ("/FS", "/RF", "/Thumb")):
        return False
    names = [spec.get(key) for key in ("/F", "/UF", "/DOS", "/Mac", "/Unix") if key in spec]
    files = spec.get("/EF")
    if not names or not isinstance(files, pikepdf.Dictionary) or not files.keys():
        return False
    return all(isinstance(name, pikepdf.String) and FORMULA_FILE.match(str(name))
               for name in names) \
        and all(isinstance(files[key], pikepdf.Stream)
                and str(files[key].stream_dict.get("/Subtype", "")) == MATHML
                for key in files.keys())


def _name_entries(tree, depth=0):
    """([(key, value)], whole) of a name tree: whole, False where it's
    one the reading doesn't follow all of (too deep, too many, or not a
    tree)."""
    import pikepdf
    if not isinstance(tree, pikepdf.Dictionary) or depth > 8:
        return [], False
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
            more, all_read = _name_entries(kid, depth + 1)
            entries += more
            whole = whole and all_read
    return entries, whole


def _kept_file(spec, formulas):
    import pikepdf
    return isinstance(spec, pikepdf.Dictionary) and spec.is_indirect \
        and spec.objgen in formulas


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


def _local(name):
    """An element's or an attribute's name without its prefix, in
    lowercase: svg:script is a script wherever svg: is bound, and
    xlink:href, or x:href, an address."""
    return (name or "").lower().rsplit(":", 1)[-1]


def _active_attribute(tag, name, value):
    """What an attribute does that a page has no need of, or None."""
    name = _local(name)
    if name.startswith("on") and len(name) > 2:
        return "event handlers", f"{name} on <{tag}>"
    if name == "srcdoc":
        return "frames' own pages (srcdoc)", f"srcdoc on <{tag}>"
    # A picture's own data: address, which an <img> or an SVG's <image>
    # shows as a picture, running nothing in it.
    if _local(tag) in ("img", "image") and name in ("src", "href") \
            and PICTURE_DATA.match(value or ""):
        return None
    if (name in URL_ATTRIBUTES or (name or "").lower() in URL_ATTRIBUTES) and value \
            and _script_address(value):
        return "script addresses", f"{name} on <{tag}>"
    return None


class _Markup(HTMLParser):
    """A page's or an SVG's active parts, by its tags and attributes."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found = _Finding()

    def handle_starttag(self, tag, attrs):
        found = self.found
        tag = _local(tag)
        if tag == "script":
            src = dict(attrs).get("src")
            found.add("scripts", _cut(src) if src else "written inline")
        elif tag in ("iframe", "frame", "object", "embed", "applet", "portal", "frameset"):
            found.add(f"embedded {tag} elements", _cut(dict(attrs).get("src")
                                                       or dict(attrs).get("data") or ""))
        elif tag == "form":
            found.add("forms", _cut(dict(attrs).get("action") or ""))
        elif tag == "foreignobject":
            found.add("foreignObject elements, which can hold a page's markup")
        elif tag in ("set", "animate") and _local(dict(attrs).get("attributename")) == "href":
            found.add("animations that set a link")
        elif tag == "meta" and (dict(attrs).get("http-equiv") or "").lower() == "refresh" \
                and "url" in (dict(attrs).get("content") or "").lower():
            found.add("a refresh that sends the reader elsewhere",
                      _cut(dict(attrs).get("content") or ""))
        for name, value in attrs:
            said = _active_attribute(tag, name, value)
            if said and said[0] != "frames' own pages (srcdoc)":
                found.add(*said)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def unknown_decl(self, data):
        pass


def _markup_text(data):
    """A page's or an SVG's bytes as text: UTF-8, or what a byte-order mark
    says, a byte of another ASCII-based encoding read as a replacement
    character, which leaves its tags as they are; None for one in no
    ASCII-based encoding (UTF-16 or -32 without a mark), whose tags a
    browser would see and this module wouldn't."""
    import codecs
    for mark, name in ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
                       (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if data.startswith(mark):
            return data.decode(name, "replace")
    if b"\x00" in data[:4096]:
        return None
    return data.decode("utf-8", "replace")


def markup(path):
    """An HTML page's or an SVG's active parts."""
    with open(path, "rb") as fh:
        return markup_bytes(fh.read(READ_LIMIT + 1))


def markup_bytes(data):
    """markup, for a page's or an SVG's bytes."""
    if len(data) > READ_LIMIT:
        return [("", "too big to check", 1, "")]
    text = _markup_text(data)
    if text is None:
        return [("", "markup in an encoding this check can't read", 1, "")]
    parser = _Markup()
    if re.search(r"<!ENTITY\b", text):
        parser.found.add("declared entities, which can hold markup no tag shows")
    try:
        parser.feed(text)
        parser.close()
    except (AssertionError, ValueError):
        parser.found.add("markup that couldn't be read whole")
    return parser.found.rows()


def check(path):
    """[(inside, what, count, example)] for one file, by its name and its
    first bytes; a file that can't be read is a finding too."""
    lower = path.lower()
    try:
        with open(path, "rb") as fh:
            head = fh.read(8)
        if lower.endswith(OLD_OFFICE_EXTENSIONS) or head == OLE:
            return [("", "an old binary Office file, which this check can't read", 1, "")]
        if lower.endswith(OOXML_EXTENSIONS):
            return ooxml(path)
        if lower.endswith(ODF_EXTENSIONS):
            return odf(path)
        if lower.endswith(".pdf"):
            return pdf(path)
        if lower.endswith(PAGE_EXTENSIONS + (".svg",)):
            return markup(path)
    except Exception as exc:  # a file that can't be read is said, never a traceback
        return [("", f"not read ({type(exc).__name__})", 1, "")]
    return []


def checked(name):
    """Whether check reads a file of this name."""
    return name.lower().endswith(EXTENSIONS)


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

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out, self.found, self.skipping = [], _Finding(), []
        # Each element's name as written, which the parser gives in
        # lowercase, for an SVG's or an XHTML page's end tag
        # (linearGradient's).
        self.names = {}

    def _keep(self):
        return not self.skipping

    def _tag(self, tag, attrs, closed):
        tag_l = tag.lower()
        kind = _local(tag_l)
        why = None
        if kind == "meta" and (dict(attrs).get("http-equiv") or "").lower() == "refresh":
            why = ("a refresh that sends the reader elsewhere", "")
        elif kind in ("set", "animate") and _local(dict(attrs).get("attributename")) == "href":
            why = ("animations that set a link", "")
        elif kind == "script":
            why = ("scripts", "written inline")
        elif kind in DROPPED_WHOLE:
            why = (f"{kind} elements", "")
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
            else:
                kept.append((name, value))
        if not self._keep():
            return
        if not gone:
            self.out.append(written)
            return
        # The tag as written, but for the attributes that go, so an
        # SVG's names keep their case (viewBox); read again, and unless
        # it reads as exactly what's kept, written afresh from that.
        text = written
        for name in gone:
            text = re.sub(r"\s+" + re.escape(name) + r"""(\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?"""
                          r"(?=[\s/>])", "", text, count=1, flags=re.I)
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
        if _local(tag_l) in DROPPED_TAGS or _local(tag_l) in DROPPED_WHOLE:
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
            self.found.add("markup that couldn't be read whole")

    def handle_pi(self, data):
        if self._keep():
            self.out.append(f"<?{data}>")


def _escape(value):
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


# What --strip-active-content does with each kind it takes out, said to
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
    "markup that couldn't be read whole": "the fragment taken out whole, since what can run "
                                          "in it couldn't be told from the rest",
    "declared entities, which can hold markup no tag shows": "the fragment taken out whole",
    # a PDF's (strip_pdf_bytes)
    "an action on opening": "taken out: the PDF opens at its first page",
    "JavaScript": "the PDF's named scripts taken out",
    "attached files": "the files attached to the PDF taken out",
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
    """What --strip-active-content did with a kind of thing clean_html or
    strip_page names, in words for the person."""
    if what in DONE:
        return DONE[what]
    if what.endswith(" elements") and what[:-len(" elements")] in DROPPED_TAGS:
        return EMBEDDED_DONE
    if what.endswith(" actions"):
        return "taken out: a link or an entry that did it does nothing"
    return "taken out"


def clean_html(text):
    """(text without its active parts, [(what, count, example)]): an HTML
    fragment, a page, or a template written again as it was but for what
    this module finds active in it, which goes (the module's description).
    A fragment is cut where a script or a foreignObject opens and isn't
    closed in it."""
    cleaner = _Cleaner()
    try:
        cleaner.feed(text)
        cleaner.close()
    except (AssertionError, ValueError):
        cleaner.found.add("markup that couldn't be read whole")
        return "", [(what, count, example) for _, what, count, example in cleaner.found.rows()]
    rows = [(what, count, example) for _, what, count, example in cleaner.found.rows()]
    if any(what.startswith("declared entities") for what, _, _ in rows):
        return "", rows    # what a declaration holds is cut where the parser can't say
    return ("".join(cleaner.out), rows) if rows else (text, [])


def _page_walk(node, found, strip):
    """node (a page's JSON, or part of it) with its active parts found,
    and, with strip, taken out; the node to put in its place."""
    if isinstance(node, list):
        out = []
        for item in node:
            done = _page_walk(item, found, strip)
            if isinstance(done, _Spliced):
                out.extend(done)
            else:
                out.append(done)
        return out
    if not isinstance(node, dict):
        return node
    kind = node.get("t")
    content = node.get("c")
    if kind in ("RawBlock", "RawInline") and isinstance(content, list) and len(content) == 2 \
            and str(content[0]).lower() in ("html", "html5", "html4", "epub", "revealjs"):
        cleaned, rows = clean_html(content[1])
        for what, count, example in rows:
            for _ in range(count):
                found.add(what, example)
        if rows and strip:
            if not cleaned.strip():
                return _Spliced()
            return {"t": kind, "c": [content[0], cleaned]}
        return node
    if kind in ("Link", "Image") and isinstance(content, list) and len(content) == 3:
        attr, words, (address, title) = content
        _attributes(attr, kind.lower(), found, strip)
        safe = kind == "Image" and PICTURE_DATA.match(address or "")
        if _script_address(address) and not safe:
            found.add("links to a script's address" if kind == "Link"
                      else "pictures at a script's address", _cut(address))
            if strip:
                return _Spliced(_page_walk(words, found, strip))
        node = dict(node, c=[attr, _page_walk(words, found, strip), [address, title]])
        return node
    node = {k: _page_walk(v, found, strip) for k, v in node.items()}
    if isinstance(node.get("c"), list):
        for part in node["c"]:
            if _is_attr(part):
                _attributes(part, (kind or "").lower(), found, strip)
    return node


class _Spliced(list):
    """What goes in a node's place in its list: none, one, or more."""


def _is_attr(value):
    return (isinstance(value, list) and len(value) == 3 and isinstance(value[0], str)
            and isinstance(value[1], list) and isinstance(value[2], list)
            and all(isinstance(kv, list) and len(kv) == 2 for kv in value[2]))


def _attributes(attr, tag, found, strip):
    """An element's attributes (id, classes, [[key, value]]), its active
    ones found and, with strip, taken out, in place."""
    if not _is_attr(attr):
        return
    kept = []
    for key, value in attr[2]:
        said = _active_attribute(tag, key, value)
        if said:
            found.add(*said)
        if not said or not strip:
            kept.append([key, value])
    attr[2][:] = kept


def page_rows(doc):
    """[(what, count, example)] for a page's JSON: what's active in its
    own markup (the module's description)."""
    found = _Finding()
    _page_walk(doc, found, False)
    return [(what, count, example) for _, what, count, example in found.rows()]


def strip_page(doc):
    """(the page's JSON without its active parts, [(what, count,
    example)] of what was taken out)."""
    found = _Finding()
    out = _page_walk(doc, found, True)
    return out, [(what, count, example) for _, what, count, example in found.rows()]


# What --strip-active-content takes out of a file a target copies as it
# is: an SVG's markup (clean_html), and a PDF's scripts and actions
# (strip_pdf_bytes), in each target's own copy and the copies inside an
# EPUB, a Word file, or a PowerPoint file it writes. What's left is
# checked again, and what can't be taken out stops the run (strip_file's
# left). --no-active-content checks the same (check_folder).
STRIPPED_FILES = (".svg", ".pdf")
STRIPPED_ZIPS = (".epub", ".docx", ".pptx")


def strip_svg_bytes(data):
    """(bytes, [(what, count, example)], why left): an SVG's bytes with
    what can run in it taken out, UTF-8 or ASCII, the rest as it was;
    one that can't be, the same bytes and why: in another encoding, or
    taken out whole, which would leave no picture."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data, [], "not UTF-8, which the run can't strip"
    cleaned, rows = clean_html(text)
    if not rows:
        return data, [], None
    if not cleaned.strip():
        return data, rows, "what can run in it couldn't be told from the picture"
    return cleaned.encode("utf-8"), rows, None


def _pdf_action(value):
    import pikepdf
    return isinstance(value, pikepdf.Dictionary) and str(value.get("/S", "")) in PDF_ACTIONS


# A link to another PDF of the book's, as LaTeX's hyperref writes one
# (GoToR to a file's name), which is kept as a link to its address: a
# name of a file beside it or under it, and no drive, server, or scheme
# (a Windows share's \\server\ would send the reader's login there).
LOCAL_PDF = re.compile(r"(?![\s./\\])(?!.*(?:\.\./|\\|:))[^\x00-\x1f]{1,400}\.pdf\Z", re.I)


def _local_link(action):
    """A GoToR action's file, where it's one LOCAL_PDF takes, or None: a
    name, or a file spec (as LaTeX's tagging writes one) whose every name
    is, with no file system of its own (a URL's), no file in it, and no
    related files."""
    import pikepdf
    if not isinstance(action, pikepdf.Dictionary) or str(action.get("/S", "")) != "/GoToR":
        return None
    target = action.get("/F")
    if isinstance(target, pikepdf.Dictionary):
        if any(key in target for key in ("/FS", "/EF", "/RF")):
            return None
        names = [target.get(key) for key in ("/UF", "/F", "/DOS", "/Mac", "/Unix")
                 if key in target]
        if not names or not all(isinstance(name, pikepdf.String) for name in names) \
                or len({str(name) for name in names}) != 1:
            return None
        target = names[0]
    if isinstance(target, pikepdf.String) and LOCAL_PDF.match(str(target)):
        return str(target)
    return None


def strip_pdf_bytes(data):
    """(bytes, [(what, count, example)], why left): a PDF's bytes without
    its scripts and actions: the action on opening unless it goes to a
    page, the document's, a page's, a field's, and an annotation's
    actions (/AA), every action PDF_ACTIONS names wherever it's put (a
    link's, an outline entry's, the next of another's), the named scripts
    and attached files (a formula's MathML kept, _formula_files), the
    form (its fields' looks kept, as annotations that do nothing), and
    the annotations PDF_ANNOTATIONS names (media, 3D, attached files).
    Its pages, links to a page or an address, and outline kept. One that's encrypted or signed, whose signature this
    would break, is left, and why."""
    import io
    import pikepdf
    found = _Finding()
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
                # A formula's MathML (_formula_files) kept, the rest taken
                # out, a tree that can't be read whole taken out whole.
                formulas = _formula_files(doc)
                entries, whole = _name_entries(names.EmbeddedFiles)
                kept = [(key, spec) for key, spec in entries if _kept_file(spec, formulas)] \
                    if whole else []
                if len(kept) != len(entries) or not whole:
                    found.add("attached files", "in the name tree")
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
        # written inside it, each reference left to the loop that reaches
        # its object: what's in it that can run goes.
        for obj in list(doc.objects):
            if isinstance(obj, pikepdf.Stream):
                obj = obj.stream_dict
            if not isinstance(obj, (pikepdf.Dictionary, pikepdf.Array)):
                continue
            waiting, seen = [(obj, 0)], 0
            while waiting and seen < 100000:
                here, depth = waiting.pop()
                seen += 1
                if isinstance(here, pikepdf.Dictionary):
                    if "/AA" in here:
                        found.add("actions on a page, a field, or an annotation")
                        del here["/AA"]
                    for key in list(here.keys()):
                        value = here[key]
                        if _pdf_action(value) and _local_link(value):
                            here[key] = pikepdf.Dictionary(
                                Type=pikepdf.Name.Action, S=pikepdf.Name.URI,
                                URI=pikepdf.String(_local_link(value)))
                            found.add("links to another PDF, kept as links to its address")
                        elif _pdf_action(value):
                            found.add(f"{str(value.get('/S'))[1:]} actions")
                            del here[key]
                        elif key == "/Annots" and isinstance(value, pikepdf.Array):
                            kept = [a for a in value if not (
                                isinstance(a, pikepdf.Dictionary)
                                and str(a.get("/Subtype", "")) in PDF_ANNOTATIONS)]
                            for gone in range(len(value) - len(kept)):
                                found.add("media, 3D, and attached-file annotations")
                            if len(kept) != len(value):
                                here[key] = pikepdf.Array(kept)
                    children = [here[key] for key in here.keys()]
                elif isinstance(here, pikepdf.Array):
                    for index in reversed(range(len(here))):
                        if _pdf_action(here[index]):
                            found.add(f"{str(here[index].get('/S'))[1:]} actions")
                            del here[index]
                    children = list(here)
                else:
                    continue
                if depth < 32:
                    waiting += [(child, depth + 1) for child in children
                                if isinstance(child, (pikepdf.Dictionary, pikepdf.Array))
                                and not child.is_indirect]
        rows = [(what, count, example) for _, what, count, example in found.rows()]
        if not rows:
            return data, [], None
        out = io.BytesIO()
        doc.save(out, deterministic_id=True)
    return out.getvalue(), rows, None


def _left_in(name, data):
    """What check still finds in a stripped file's bytes, or a PDF's path,
    [(what, count, example)], a link to another PDF beside it kept."""
    import io
    rows = markup_bytes(data) if name.lower().endswith(".svg") \
        else pdf(data if isinstance(data, str) else io.BytesIO(data), local_links=True)
    return [(what, count, example) for _, what, count, example in rows]


def _found_in(name, data):
    """_left_in, for a file the run checks and doesn't strip: one that
    can't be read is a finding."""
    try:
        return _left_in(name, data)
    except ImportError:
        return [("pikepdf, which reads a PDF, isn't installed", 1, "")]
    except Exception as exc:
        return [("encrypted, which the check can't read" if type(exc).__name__
                 == "PasswordError" else f"not read ({type(exc).__name__})", 1, "")]


def check_folder(folder):
    """What can run in the SVGs and PDFs under folder, no link followed,
    as files and inside its EPUBs and Word and PowerPoint files
    (STRIPPED_ZIPS), as strip_folder would find it, a link to another PDF
    beside it not counted: [(the file's path from folder, the member or
    "", what, count, example)]. For --no-active-content, the run's own
    PDFs among them, where a page's raw LaTeX, or its link to a run: or
    file: address, can put an action."""
    import os
    rows = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
        for name in sorted(files):
            path = os.path.join(root, name)
            lower = name.lower()
            if os.path.islink(path) or not os.path.isfile(path) \
                    or not lower.endswith(STRIPPED_FILES + STRIPPED_ZIPS):
                continue
            where = os.path.relpath(path, folder).replace(os.sep, "/")
            if lower.endswith(".pdf"):
                rows += [(where, "") + row for row in _found_in(name, path)]
                continue
            if lower.endswith(".svg"):
                with open(path, "rb") as fh:
                    data = fh.read(READ_LIMIT + 1)
                rows += [(where, "") + row for row in _found_in(name, data)]
                continue
            try:
                with zipfile.ZipFile(path) as archive:
                    infos = archive.infolist()
                    if len(infos) > MEMBERS_LIMIT:
                        rows.append((where, "", "too many members to check", len(infos), ""))
                        continue
                    for info in infos:
                        if info.is_dir() or not info.filename.lower().endswith(STRIPPED_FILES):
                            continue
                        data = _read_member(archive, info)
                        found = [("too big to check", 1, "")] if data is None \
                            else _found_in(info.filename, data)
                        rows += [(where, info.filename) + row for row in found]
            except (zipfile.BadZipFile, OSError) as exc:
                rows.append((where, "", f"not read ({type(exc).__name__})", 1, ""))
    return rows


def _strip_bytes(name, data):
    lower = name.lower()
    stripper = strip_svg_bytes if lower.endswith(".svg") else strip_pdf_bytes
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
            holds = _left_in(name, data)
        except Exception:
            holds = True
        return data, rows, why if holds else None
    left = _left_in(name, new) if rows else []
    if left:
        return data, rows, "still holds " + ", ".join(w for w, _, _ in left[:4])
    return new, rows, None


def strip_file(path):
    """A file a target copies as it is, stripped in place: an SVG or a PDF
    (STRIPPED_FILES), or each such member of an EPUB, a Word file, or a
    PowerPoint file (STRIPPED_ZIPS), every other member and each member's
    entry kept.
    [(the member or "", what, count, example)] taken out, and [(the
    member or "", why)] for each that holds what can run and can't be
    stripped, which is left as it was."""
    import os
    import zipfile
    lower = path.lower()
    if lower.endswith(STRIPPED_FILES):
        with open(path, "rb") as fh:
            data = fh.read()
        new, rows, why = _strip_bytes(path, data)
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
        for info in archive.infolist():
            if info.is_dir() or not info.filename.lower().endswith(STRIPPED_FILES):
                continue
            data = archive.read(info)
            new, rows, why = _strip_bytes(info.filename, data)
            if why:
                left.append((info.filename, why))
                continue
            taken += [(info.filename, w, c, e) for w, c, e in rows]
            if new != data:
                changed[info.filename] = new
    if changed and not left:
        tmp = path + ".active"
        with zipfile.ZipFile(path) as source, zipfile.ZipFile(tmp, "w") as out:
            for info in source.infolist():
                out.writestr(info, changed.get(info.filename) or source.read(info),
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
                    or not name.lower().endswith(STRIPPED_FILES + STRIPPED_ZIPS):
                continue
            where = os.path.relpath(path, folder).replace(os.sep, "/")
            some, kept = strip_file(path)
            taken += [(where,) + row for row in some]
            left += [(where,) + row for row in kept]
    return taken, left

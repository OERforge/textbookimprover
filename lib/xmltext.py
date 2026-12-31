"""
xmltext.py -- an XML part's text as its markup and its text alone.

The Word and PowerPoint code edits a part's XML as text, with patterns
that find an element by its tag. In XML outside a comment, a processing
instruction, or a CDATA section, a "<" always opens a tag, so such a
pattern reads only as far as the tag or element it's after. Inside one of
them anything can follow a "<", and a stranger's comment of thousands of
<w:del> cost wordrepairs.count_deletions, which reads every Word source,
the square of their number: 40,000 of them, half a kilobyte of a zipped
Word file, took 53 seconds. plain() takes them out first.

Outside them, a part that isn't well-formed XML can open thousands of an
element it never closes, which such a pattern reads on from to the part's
end, each in turn; and one that is can write them each as one tag (<w:r />),
which a pattern that takes a ">" for the opening of what follows reads the
same way. ill_formed() finds the first, in one pass, and a pattern written
for the second takes a tag ending "/>" as the whole element.

Copyright 2026 Robert Szarka
"""

import contextlib
import itertools
import posixpath
import re
import xml.etree.ElementTree as ET
import xml.parsers.expat

import bags

# What opens a comment, a processing instruction, or a CDATA section,
# with what ends each.
OPENER = re.compile(r"<!--|<\?|<!\[CDATA\[")
CLOSER = {"<!--": "-->", "<?": "?>", "<![CDATA[": "]]>"}
# An XML declaration, which may only come first and is kept.
DECLARATION = re.compile(r"<\?xml\s")
# "<!DOCTYPE" in a part's bytes, in any case, as UTF-8 or another
# encoding that writes ASCII as itself, and as UTF-16 or UTF-32 in either
# byte order: Pandoc 3.15 reads a part in UTF-16 (notes/PANDOC-NOTES.md).
# Each gap is bounded, so a search reads a part once.
DOCUMENT_TYPE = re.compile(b"\\x00{0,3}".join(re.escape(bytes([c])) for c in b"<!doctype"),
                           re.IGNORECASE)


def escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def plain(text):
    """text as an XML parser reads it, with its comments and processing
    instructions taken out (an XML declaration at its start, after any
    byte-order mark, kept) and each
    CDATA section written as the text it holds, escaped. One left open
    runs to the end, as a parser reads it, and is taken out too. Read in
    one pass, each part where it ends; text holding none comes back as
    it is."""
    found = OPENER.search(text)
    if not found:
        return text
    out, at = [], 0
    while found:
        opener, start = found.group(0), found.start()
        end = text.find(CLOSER[opener], found.end())
        stop = len(text) if end < 0 else end + len(CLOSER[opener])
        out.append(text[at:start])
        if opener == "<![CDATA[":
            out.append(escape(text[found.end():stop - 3 if end >= 0 else stop]))
        elif opener == "<?" and not text[:start].lstrip("\ufeff") \
                and DECLARATION.match(text, start):
            out.append(text[start:stop])
        at = stop
        found = OPENER.search(text, at)
    out.append(text[at:])
    return "".join(out)


def declares_type(data):
    """True where data, a part's bytes, holds "<!DOCTYPE" anywhere, in any
    case and in any of the encodings DOCUMENT_TYPE reads, so that a part a
    parser could take for one with a document type, whose entities it
    would put in place of their names, is never taken for one without."""
    return bool(DOCUMENT_TYPE.search(data))


def type_refused(part, program):
    """Why a file is refused for a part that declares a document type,
    program being the one whose files hold none."""
    return (f"{part} declares a document type (<!DOCTYPE), which {program} never writes and "
            "whose entities a reader would put in place of their names")


# More of a part than a document type passed over below can take, which is
# also more than a "<!DOCTYPE" in UTF-32: a declaration is judged only
# with this much of the part after its first byte, or the part's end.
_TYPE_SPAN = 1024
# How a file any XML parser could read begins: a byte-order mark or none,
# spaces, and a "<", or nothing yet but spaces.
_MARKUP = re.compile(rb"(?:\xef\xbb\xbf|\x00\x00\xfe\xff|\xff\xfe|\xfe\xff)?[\x00\s]*(?:<|\Z)")
# The document type of an SVG picture that only says which SVG it is, as
# drawing programs write it: nothing declared in it, and no file named but
# the W3C's own, in letters that are the same in any encoding ASCII is
# part of. Each repeat is bounded, so none is as long as _TYPE_SPAN.
_SVG_NAMED = re.compile(
    rb"""<!DOCTYPE\s{1,20}svg(?:\s{1,20}(?:SYSTEM|PUBLIC\s{1,20}(["'])[\w\s./-]{0,100}\1)"""
    rb"""\s{1,20}(["'])https?://www\.w3\.org/[\w./-]{0,200}\2)?\s{0,20}>""")
# That of a web page that only says which HTML it is, bounded the same way.
_PAGE_NAMED = re.compile(
    rb"""<!DOCTYPE\s{1,20}html(?:\s{1,20}(?:SYSTEM|PUBLIC\s{1,20}(["'])[\w\s./-]{0,100}\1)"""
    rb"""(?:\s{1,20}(["'])(?:https?://www\.w3\.org/[\w./-]{0,200}|about:legacy-compat)\2)?)?"""
    rb"""\s{0,20}>""", re.IGNORECASE)


def _member_name(name):
    """A zip member's name however a reader may write it: a backslash as a
    slash, ./ and // and a / at its end gone, and without case, as
    docxrepair._place reads a Word file's names."""
    return posixpath.normpath("/" + name.replace("\\", "/")).casefold()


def _type_declared(pieces, passed=None):
    """Whether pieces, a part's bytes in turn, hold a "<!DOCTYPE"
    (DOCUMENT_TYPE) other than one the pattern passed matches. The last of
    each piece is read again with the next, so that a declaration two
    pieces share is found, and judged whole."""
    held = b""
    for piece in itertools.chain(pieces, (None,)):
        text = held + (piece or b"")
        end = len(text) if piece is None else max(0, len(text) - _TYPE_SPAN)
        for found in DOCUMENT_TYPE.finditer(text):
            if found.start() < end and not (passed and passed.match(text, found.start())):
                return True
        held = text[end:]
    return False


def _typed(name, pieces, source):
    """Whether pieces, the bytes in turn of a zip's member of that name,
    declare a document type, by the rule typed_member gives."""
    name = _member_name(name)
    if name.endswith((".xml", ".rels")):
        return _type_declared(pieces)
    drawing = name.endswith(".svg")
    if drawing and source:
        return False
    first = next(pieces, b"")
    if not _MARKUP.match(first):
        return False
    return _type_declared(itertools.chain((first,), pieces),
                          _SVG_NAMED if drawing else _PAGE_NAMED if source else None)


def typed_part(name, data):
    """typed_member's rule for one member of a book's own file, its bytes
    given whole."""
    return _typed(name, iter((data,)), True)


def typed_member(zf, source=False):
    """The name of the first member of the zip zf, a Word or PowerPoint
    file, that declares a document type, or None. Each is read a piece at
    a time (bags.member_pieces), so none is held whole, and one that holds
    more than the zip says raises zipfile.BadZipFile.

    An XML part, .xml or .rels by its name however a reader may write it
    (_member_name), is one that holds a "<!DOCTYPE" anywhere
    (declares_type). So is a member of any other name that begins as XML
    does: a Word file's header is the part its relationships name,
    whatever its name, and Pandoc's writers copy a reference document's
    headers, footers, pictures, and fonts as they are, a document type in
    one among them (measured, 3.14 and 3.15, 2026-12-22). Which parts
    those are isn't worked out here, since a reader may find them
    otherwise than this would. A picture's bytes, or a font's, begin as no
    XML does, and are passed over. An SVG picture is XML, and one a
    drawing program wrote often names its document type: it's passed where
    that only says which SVG it is (_SVG_NAMED), and not where it declares
    an entity or anything else, or names another file to read.

    source is for a book's own Word file or deck, which holds what its
    author put in it. An SVG picture is passed there whatever its document
    type says: a drawing program can declare entities in one, and it's a
    picture to a run as one beside a page is, which --active-content
    judges. And so is a web page whose document type only says which HTML
    it is (_PAGE_NAMED), which a program that makes Word files can leave
    in one for Word to take in (an altChunk) and nothing here reads."""
    for info in zf.infolist():
        with contextlib.closing(bags.member_pieces(zf, info)) as pieces:
            if _typed(info.filename, pieces, source):
                return info.filename
    return None


# What expat raises of a part it can't read: that it isn't well-formed,
# or that it names an encoding Python doesn't know (LookupError) or can't
# read XML in, one of several bytes to a character (ValueError).
UNREADABLE = (xml.parsers.expat.ExpatError, LookupError, ValueError)
# How deep elements() reads one element in another: Office writes tens,
# and expat keeps two hundred bytes for each left open, a gigabyte for a
# part of 32 MB, 33 KB zipped (measured, 2026-12-29).
MAX_DEPTH = 10000


def ill_formed(data):
    """What expat says of data, a part's bytes or its pieces in turn (an
    iterable of bytes), where it isn't well-formed XML (a tag never
    closed, or closed out of turn, say); None where it is. Read in one
    pass, building nothing; namespaces aren't resolved, so a prefix used
    without a declaration, which PowerPoint reads, passes."""
    parser = xml.parsers.expat.ParserCreate()
    try:
        if isinstance(data, (bytes, bytearray)):
            parser.Parse(data, True)
        else:
            for piece in data:
                parser.Parse(piece, False)
            parser.Parse(b"", True)
    except UNREADABLE as exc:
        return str(exc)
    return None


def elements(data, opened, text_of=(), declared=None):
    """Reads data, a part's bytes, as an XML parser does, whatever its
    encoding, its quotes, a character reference in a value, or a prefix:
    calls opened(name, attributes) for each element, its name lowercase
    and without its prefix, its attributes [name, value, name, value] as
    the part has them. Returns (texts, why): the text of each element
    whose name is in text_of, comments out and CDATA in, and what a parser
    says of a part that isn't well-formed XML, read up to there, or None;
    one nested past MAX_DEPTH is read no further either. Namespaces aren't
    resolved (ill_formed). A part that declares a document type isn't for
    this: ask declares_type first. But for a caller that reads files which
    may declare one, and gives declared: declared(element, attribute,
    value) is called for each attribute the document type gives a value
    (<!ATTLIST with a default), the element's name as opened gets it, and
    opened then gets each element's own attributes alone. A parser adds a
    declared value to every element of the name, so handing them over
    with each would cost the declarations times the elements; a file that
    declares an entity is still not for this."""
    texts, held, depth = [], [], 0

    def start(name, attributes):
        nonlocal depth
        depth += 1
        if depth > MAX_DEPTH:
            raise ValueError(f"elements nested more than {MAX_DEPTH} deep")
        name = name.rsplit(":", 1)[-1].lower()
        if name in text_of:
            held.append([])
        opened(name, attributes)

    def end(name):
        nonlocal depth
        depth -= 1
        if held and name.rsplit(":", 1)[-1].lower() in text_of:
            texts.append("".join(held.pop()))

    def words(text):
        if held:
            held[-1].append(text)
    parser = xml.parsers.expat.ParserCreate()
    parser.ordered_attributes = True
    parser.buffer_text = True
    parser.StartElementHandler, parser.EndElementHandler = start, end
    if text_of:
        parser.CharacterDataHandler = words
    if declared is not None:
        parser.specified_attributes = True
        parser.AttlistDeclHandler = lambda element, attribute, _kind, value, _required: \
            None if value is None else declared(element.rsplit(":", 1)[-1].lower(),
                                                attribute, value)
    why = None
    try:
        parser.Parse(data, True)
    except UNREADABLE as exc:
        why = str(exc)
    texts += ["".join(parts) for parts in held]
    return texts, why


def root_of(archive, name):
    """The root element of the member name of a stranger's package, an
    open zip, as ElementTree reads it. Raises bags.Unread where the
    member isn't there, can't be read, or isn't XML, which ElementTree
    says as its own error, or as another where the XML names an encoding
    Python doesn't know (LookupError) or can't read XML in (ValueError)."""
    data = bags.member(archive, name)
    try:
        return ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError) as error:
        raise bags.Unread(f"{name} isn't XML that can be read ({error})") from None


def decoded(name, data):
    """The text of a part of a Word file, its bytes data, for code that
    reads it as UTF-8. Raises ValueError, naming the part, where it's in
    another encoding, which OPC allows, as UTF-16, and Word never writes;
    Python's own error would be taken for a zip's, of a name in it."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"its part {name} isn't in UTF-8, as Word writes it; save the file "
                         "again in Word") from None


def plain_part(name, data):
    """A zip's member's bytes, an XML part's (.xml or .rels, in UTF-8) as
    plain() reads them where that changes them, any other's as they are."""
    if not name.endswith((".xml", ".rels")):
        return data
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    read = plain(text)
    return data if read == text else read.encode("utf-8")

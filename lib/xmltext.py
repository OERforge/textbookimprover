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

import re
import xml.parsers.expat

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
    except xml.parsers.expat.ExpatError as exc:
        return str(exc)
    return None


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

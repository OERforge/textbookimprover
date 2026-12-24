"""
htmlparse -- one way to parse and serialize HTML, whichever parser is here.

html5lib is the reference: it implements the HTML standard's parsing
algorithm, so it builds the tree a browser builds. lxml is the fallback,
faster and not faithful: libxml2's HTML parser doesn't know <wbr> is a
void element and nests what follows inside it, which on one textbook's
80 saved pages changed the tree of 42 (measured). When lxml is what we
have, the run says so once.

The tree is ElementTree-shaped either way: iter(), get(), set(), attrib,
text, tail. Nothing here relies on lxml's getparent(); parents() builds
the map ElementTree needs.

A page is read only as deep as MAX_DEPTH, past which parse() raises
Unread: libxml2 leaves out the rest of a page nested deeper, html5lib
takes the square of the depth to parse it, and a walk that calls itself
at each level, as some here do, stops at Python's limit. A page
html5lib itself stops partway through is Unread too.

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

import bisect
import re
import sys

BACKEND = None
_WARNED = False

try:
    import html5lib
    from html5lib import serializer as _serializer
    BACKEND = "html5lib"
except ImportError:                               # pragma: no cover
    try:
        import lxml.html
        BACKEND = "lxml"
    except ImportError:
        BACKEND = None


OPENING = re.compile(r"<a\b", re.I)
TAG_END = re.compile(r">")


def opened_matches(pattern, text, closing, opening=OPENING):
    """pattern.finditer(text)'s matches, for a pattern that begins with
    opening, whose tag runs at least to the first ">" after it, and that
    can match from one only where closing begins after that ">": each
    opening tried once for each ">", and none whose ">" is at or after the
    last closing's start. finditer tried each opening and read on to the
    text's end where none could close, so a stranger's run of "<a" with
    no ">" or no "</a>" after it cost the run's square. An opening whose
    match fails fails for every opening after it that shares its ">" and
    its name (a <td> and a <th> close apart): it can find no more after it
    than they can. With closing None, for a pattern that reads a tag's
    attributes ([^>]*) and what follows them, needing no closing: each
    opening tried once for each ">", or for the text's end where no ">"
    follows."""
    if closing is None:
        last, stop = len(text) + 1, len(text)
    else:
        closings = list(closing.finditer(text))
        if not closings:
            return []
        last, stop = closings[-1].start(), closings[-1].end()
    ends = [m.start() for m in TAG_END.finditer(text)]
    found, after, failed = [], 0, set()
    for m in opening.finditer(text):
        start = m.start()
        if start < after:
            continue
        k = bisect.bisect_left(ends, start)
        key = (ends[k] if k < len(ends) else len(text), m.group(0).lower())
        if key[0] >= last or key in failed:
            continue
        match = pattern.match(text, start, stop)
        if match:
            found.append(match)
            after = match.end()
        else:
            failed.add(key)
    return found


def to_last(text, closing):
    """Where text's last closing ends, 0 with none: a pattern that reads
    from an opening to the first closing after it (.*?) matches nothing
    past it, and read on to the text's end from each opening after it,
    the square of a stranger's run, where it's read no further."""
    at = text.rfind(closing)
    return at + len(closing) if at >= 0 else 0


def opened_sub(pattern, function, text, closing, opening=OPENING):
    """pattern.sub(function, text), for a pattern opened_matches can read."""
    pieces, last = [], 0
    for m in opened_matches(pattern, text, closing, opening):
        pieces += [text[last:m.start()], function(m)]
        last = m.end()
    return "".join(pieces) + text[last:]


def require(backend=None):
    """Settle the backend, warning once when it isn't html5lib. A name
    forces one (for the tests that compare them)."""
    global BACKEND, _WARNED
    if backend:
        BACKEND = backend
    if BACKEND is None:
        sys.exit("Reading saved web pages needs an HTML parser: install "
                 "html5lib (python3-html5lib on Debian and Ubuntu, or pip "
                 "install html5lib), or lxml.")
    if BACKEND == "lxml" and not _WARNED:
        _WARNED = True
        print("NOTE: html5lib isn't installed, so pages are parsed with "
              "lxml, which builds a different tree from some markup than a "
              "browser does. Install html5lib (python3-html5lib) for the "
              "reference parse.", file=sys.stderr)
    return BACKEND


# The deepest a page's elements may nest, <html> the first: libxml2's own
# limit, past which lxml leaves out the rest of the page, saying nothing.
# A browser builds deeper trees, but no book nests so deep.
MAX_DEPTH = 256


class Unread(ValueError):
    """A page that can't be read whole here: its elements nest deeper than
    MAX_DEPTH, a tag of it holds more attributes than MAX_ATTRIBUTES (with
    html5lib), html5lib stops partway through it, or it passes another of
    libxml2's limits, past which lxml leaves the rest of it out."""


class _OpenElements(list):
    """html5lib's stack of open elements, held to MAX_DEPTH: each element
    opened is checked against the whole stack's scope, so a stranger's
    thousands nested cost the square of their depth (10,000, 3 seconds;
    40,000, a minute)."""

    def append(self, element):
        if len(self) >= MAX_DEPTH:
            raise Unread(_DEEP)
        list.append(self, element)

    def insert(self, index, element):
        if len(self) >= MAX_DEPTH:
            raise Unread(_DEEP)
        list.insert(self, index, element)


_DEEP = "its elements nest more than %d deep" % MAX_DEPTH
_BUILDER = None


def _builder():
    global _BUILDER
    if _BUILDER is None:
        base = html5lib.treebuilders.getTreeBuilder("etree")

        class Bounded(base):
            def reset(self):
                base.reset(self)
                self.openElements = _OpenElements()
        _BUILDER = Bounded
    return _BUILDER


# How many attributes a tag may hold. html5lib checks each attribute's
# name against every one before it in the tag, so a stranger's tag of
# 10,000 took 2.7 seconds and of 20,000, 9.8; a page's tags hold a few.
MAX_ATTRIBUTES = 256
_MANY = "a tag of it holds more than %d attributes" % MAX_ATTRIBUTES
_PARSER = None


def _parser_class():
    """html5lib's HTMLParser, its tokenizer refusing a tag's attribute past
    MAX_ATTRIBUTES (Unread), its stream noting no error for a character,
    and itself keeping none of the errors it finds: the tokenizer is made
    anew for each parse, so it's given its class, and its stream told, as
    the parse begins (reset)."""
    global _PARSER
    if _PARSER is None:
        try:
            from html5lib import _tokenizer
        except ImportError:            # html5lib before 1.0
            from html5lib import tokenizer as _tokenizer
        base = _tokenizer.HTMLTokenizer

        class Tokenizer(base):
            def attributeNameState(self):
                if len(self.currentToken["data"]) > MAX_ATTRIBUTES:
                    raise Unread(_MANY)
                return base.attributeNameState(self)

        class Parser(html5lib.HTMLParser):
            def reset(self):
                tokenizer = getattr(self, "tokenizer", None)
                if type(tokenizer) is base:
                    tokenizer.__class__ = Tokenizer
                    # html5lib's stream notes an error for each character
                    # HTML calls invalid, a control character or U+FFFF
                    # among them, and its tokenizer takes the errors from
                    # the front of that list one at a time, each taking
                    # moving the rest: a stranger's 400,000 such
                    # characters, wherever in a page, took 19 seconds to
                    # parse, and twice as many nearly five times that. The
                    # tree is the same without the errors, which nothing
                    # here reads, so the stream notes none. It's the one
                    # stream for the parse, begun again or not.
                    tokenizer.stream.reportCharacterErrors = None
                html5lib.HTMLParser.reset(self)

            def parseError(self, errorcode="XXX-undefined-error", datavars=None):
                """Nothing kept. html5lib keeps each error it finds with
                the stream's place then, some 360 bytes an error: a
                stranger's 3.2 MB of stray end tags took 314 MB and 4.5
                seconds to parse, and 38 MB and 2.1 with none kept.
                Nothing here reads them, and this parser is never the
                strict one that raises at the first."""
        _PARSER = Parser
    return _PARSER


def html5lib_parser():
    """html5lib's parser, its stack of open elements held to MAX_DEPTH and
    a tag's attributes to MAX_ATTRIBUTES (Unread past either), and none of
    the errors html5lib finds kept, for a reader that parses with html5lib
    itself."""
    return _parser_class()(tree=_builder(), namespaceHTMLElements=False)


def depth(root):
    """How deep the tree under root nests, root one, read without
    recursion."""
    deepest, level = 0, [(root, 1)]
    while level:
        element, at = level.pop()
        if at > deepest:
            deepest = at
        level.extend((child, at + 1) for child in element)
    return deepest


# What no XML document can hold, an EPUB's page among them.
NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


# A character a page writes by its number.
CHARACTER = re.compile("&#(?:[xX]([0-9a-fA-F]{1,6})|([0-9]{1,7}))(?![0-9a-fA-F]);?")


def _held_by_xml(text):
    """A page's text with a space for each character XML can't hold, those
    it writes by number (&#1;) too, for lxml. libxml2 keeps one, and lxml
    then refuses the text it's in wherever a reader here sets an element's
    text or tail to it, as each does that takes an element out (ValueError;
    measured, 2026-12-23). No page shows one, and a space still parts the
    words it stood between, a TeX command from the letter after it."""
    def kept(match):
        code = int(match.group(1), 16) if match.group(1) else int(match.group(2))
        return " " if code < 0x110000 and NOT_XML.match(chr(code)) else match.group(0)
    return CHARACTER.sub(kept, NOT_XML.sub(" ", text))


def parse(text):
    """The document's root element (<html>). Unread where it can't be
    read whole: nested deeper than MAX_DEPTH, stopping html5lib, or, with
    lxml, past a limit of libxml2's."""
    require()
    if BACKEND == "html5lib":
        try:
            root = html5lib_parser().parse(text)
        except Unread:
            raise
        except Exception as slip:
            # html5lib's own: an assertion fails on
            # <svg><select><title><select><input>, and its adoption of a
            # formatting element loses a node on <table><i><b class=c><mi
            # class=c><foreignObject><mi class=c><ul></i></b>, a stranger's
            # few bytes stopping the reader with a traceback.
            raise Unread("html5lib stops partway through it (%s)"
                         % type(slip).__name__) from None
    else:
        import lxml.html
        parser = lxml.html.HTMLParser()
        root = lxml.html.document_fromstring(_held_by_xml(text), parser=parser)
        for error in parser.error_log:
            if error.type_name == "ERR_RESOURCE_LIMIT" or "XML_PARSE_HUGE" in error.message \
                    or "Excessive depth" in error.message:
                raise Unread(_DEEP if "depth" in error.message
                             else "lxml leaves part of it out (%s)" % error.message.strip())
    if depth(root) > MAX_DEPTH:
        raise Unread(_DEEP)
    return root


def local(tag):
    """An element's name without its namespace; '' for a comment."""
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].lower()


def serialize(element, inner=False):
    """The element as HTML; with inner, only what it holds."""
    if inner:
        return _escape_text(element.text or "") + "".join(
            serialize(child) for child in element)
    if BACKEND == "html5lib":
        walker = _walker()
        tail, element.tail = element.tail, None
        try:
            out = _serializer.HTMLSerializer(
                omit_optional_tags=False, quote_attr_values="always",
                resolve_entities=False, alphabetical_attributes=False,
                use_trailing_solidus=False).render(walker(element))
        finally:
            element.tail = tail
        return out + (_escape_text(tail) if tail else "")
    import lxml.html
    return lxml.html.tostring(element, encoding="unicode", method="html",
                              with_tail=True)


_WALKER = None


def _walker():
    """html5lib's walker of an ElementTree, each element's place among its
    parent's children kept as it goes down: html5lib's own looks for an
    element among them again (list.index) each time it comes back up from
    one that holds anything, so a <div> of 20,000 paragraphs took 13
    seconds to write out, the square of their number. The same nodes,
    each ancestor kept with its place, (element, key)."""
    global _WALKER
    if _WALKER is None:
        base = html5lib.getTreeWalker("etree")

        class Walker(base):
            def getFirstChild(self, node):
                if isinstance(node, tuple):
                    element, key, ancestors, flag = node
                else:
                    element, key, ancestors, flag = node, None, [], None
                if flag in ("text", "tail"):
                    return None
                if element.text:
                    return element, key, ancestors, "text"
                if len(element):
                    ancestors.append((element, key))
                    return element[0], 0, ancestors, None
                return None

            def getNextSibling(self, node):
                if not isinstance(node, tuple):
                    return None
                element, key, ancestors, flag = node
                if flag == "text":
                    if len(element):
                        ancestors.append((element, key))
                        return element[0], 0, ancestors, None
                    return None
                if element.tail and flag != "tail":
                    return element, key, ancestors, "tail"
                parent = ancestors[-1][0]
                if key < len(parent) - 1:
                    return parent[key + 1], key + 1, ancestors, None
                return None

            def getParentNode(self, node):
                if not isinstance(node, tuple):
                    return None
                element, key, ancestors, flag = node
                if flag == "text":
                    return (element, key, ancestors, None) if ancestors else element
                parent, place = ancestors.pop()
                return (parent, place, ancestors, None) if ancestors else parent
        _WALKER = Walker
    return _WALKER


def _escape_text(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def parents(root):
    return {child: parent for parent in root.iter() for child in parent}


def drop(element, parent_of):
    """Remove an element, keeping the text that followed it."""
    parent = parent_of.get(element)
    if parent is None:
        return
    tail = element.tail
    if tail:
        if hasattr(element, "getprevious"):         # lxml: no list of siblings
            before = element.getprevious()
        else:
            index = list(parent).index(element)
            before = parent[index - 1] if index > 0 else None
        if before is not None:
            before.tail = (before.tail or "") + tail
        else:
            parent.text = (parent.text or "") + tail
    parent.remove(element)


def drop_all(elements, parent_of):
    """Remove each element, keeping the text that followed it, as drop()
    does one by one, but each parent's children laid out again once:
    dropping a stranger's thousands of siblings one by one costs the
    square of their number. An element given twice, or inside another
    that goes, is no trouble."""
    changes = {}
    for element in elements:
        parent = parent_of.get(element)
        if parent is not None:
            changes.setdefault(parent, {})[element] = None
    for parent, changed in changes.items():
        lay_out(parent, changed)


def lay_out(parent, changed):
    """A parent's children laid out again once, as drop() and replacing
    each in its place one by one would leave them: changed maps a child
    to what takes its place, or to None where it goes and the text after
    it joins the text before. A replacement takes the old child's tail."""
    children = list(parent)
    if not any(child in changed for child in children):
        return
    kept, texts, pieces = [], [], [parent.text or ""]
    for child in children:
        if child in changed:
            new = changed[child]
            if new is None:
                if child.tail:
                    pieces.append(child.tail)
                continue
            new.tail = child.tail
            child = new
        texts.append(pieces)
        kept.append(child)
        pieces = [child.tail or ""]
    texts.append(pieces)
    del parent[:]                           # in lxml each child's tail goes with it
    joined = "".join(texts[0])
    if joined:                              # else as it was, None or ""
        parent.text = joined
    for child, pieces in zip(kept, texts[1:]):
        parent.append(child)
        joined = "".join(pieces)
        if joined:
            child.tail = joined


def text_of(element):
    return " ".join("".join(element.itertext()).split())


def matches(element, selector):
    """A selector of one simple part: tag, .class, #id, [attr] or
    [attr=value], combined (nav.toc, a[name]). Enough for profiles."""
    import re
    if not isinstance(element.tag, str):
        return False
    parts = re.findall(r"^[\w-]+|\.[\w-]+|#[\w-]+|\[[^\]]+\]", selector)
    if "".join(parts) != selector:
        raise ValueError(f"unsupported selector {selector!r}")
    classes = (element.get("class") or "").split()
    for part in parts:
        if part[0] == ".":
            if part[1:] not in classes:
                return False
        elif part[0] == "#":
            if element.get("id") != part[1:]:
                return False
        elif part[0] == "[":
            name, _, value = part[1:-1].partition("=")
            got = element.get(name.strip())
            if got is None or (value and got != value.strip("\"'")):
                return False
        elif local(element.tag) != part.lower():
            return False
    return True


def select(root, selector):
    return [e for e in root.iter() if matches(e, selector)]

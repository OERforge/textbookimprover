"""
pptxfonts.py -- the fonts a PowerPoint deck embeds and names, which of
them a license keeps a deck from being edited with, and a copy that uses
another font in such a one's place.

PowerPoint can save the fonts a deck uses inside it (Embed fonts in the
file, which is the presentation's embedTrueTypeFonts), each as an
Embedded OpenType file in ppt/fonts/, holding only the characters the deck
uses when saveSubsetFonts is on, so the deck looks the same on a computer
without them. A font's license says how it may be embedded, in its OS/2
table's fsType, which the EOT file's header carries over: installable (no
bit), editable (8), preview and print only (4), or not at all (2), the
least restrictive bit set being the one in force
(https://learn.microsoft.com/en-us/typography/opentype/spec/os2#fstype).
A deck that embeds a font for preview and print only opens read-only on a
computer that doesn't have the font, as the license asks; and a deck that
uses such a font without embedding it, set to embed its fonts, can't be
saved on one: PowerPoint says the font isn't available. Both have been
seen with Avenir Next, which macOS has and Windows doesn't, and whose
license lets a deck embed it for preview and print only: a deck that used
it without embedding it opened in PowerPoint for editing, and then
wouldn't save.

A font is named restricted here when a deck embeds it so; a run names the
decks that embed it and those that use it without embedding it
(deckrun.py). A copy can use another font in its place
(fonts.restricted: replace): the one fonts.replacements names, else the
one the deck already uses whose PANOSE is nearest, the ten digits a deck
writes beside a typeface that classify how it looks (the kind of font,
its serif style, weight, proportion, contrast, and so on). Every element
naming the font names the other instead, with the other's PANOSE, pitch,
and character set where the deck gives them, and the restricted font's
embedded files are taken out, so the copy opens for editing anywhere.

The XML is edited as text, never parsed and written again.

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
import html
import posixpath
import re
import struct
from collections import Counter, OrderedDict

import xmltext

# An OS/2 table's fsType bits (the OpenType specification's names).
RESTRICTED_LICENSE, PREVIEW_PRINT, EDITABLE = 0x0002, 0x0004, 0x0008
FONT_RELATIONSHIP = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/font"
ATTRS = r"((?:\s+[\w:.-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*)"
# A name from its start only (each character of a stranger's long one
# tried it, the name's square).
ATTR = re.compile(r"""(?<![\w:.-])([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# The elements that name a typeface: text's (Latin, East Asian, complex
# script, and symbol), a bullet's, and a theme's fonts for a script.
TYPEFACE = re.compile(r"<(a:(?:latin|ea|cs|sym|buFont|font))%s\s*(/?)>" % ATTRS)
# An entry of the embedded font list; one written as one tag holds no font.
EMBEDDED_FONT = re.compile(r"<p:embeddedFont\b[^<>]*(?<!/)>.*?</p:embeddedFont>", re.S)
STYLES = ("regular", "bold", "italic", "boldItalic")
# What a typeface carries beside its name, in the order PowerPoint writes it.
TRAITS = ("panose", "pitchFamily", "charset")
BOMS = ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))


def attributes(text):
    """A start tag's attributes, their values as written, escaped."""
    return OrderedDict((m.group(1), m.group(2) if m.group(2) is not None else m.group(3))
                       for m in ATTR.finditer(text or ""))


def name_of(a):
    """The typeface an element's attributes name, unescaped."""
    return html.unescape(a.get("typeface") or "")


def escaped(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")


def decoded(data):
    """A part's XML as text, UTF-8 or UTF-16 with its mark, as OPC allows,
    and as a parser reads it (xmltext.plain), its comments taken out."""
    for bom, codec in BOMS:
        if data.startswith(bom):
            return xmltext.plain(data[len(bom):].decode(codec, "replace"))
    return xmltext.plain(data.decode("utf-8", "replace"))


# The most of an Embedded OpenType file its header can take: its fixed
# part, padding, and the family name, whose size is two bytes.
EOT_HEAD = 82 + 2 + 0xFFFF


def eot_header(data):
    """(family, fsType, PANOSE) from an Embedded OpenType file's header,
    or None when data isn't one (https://www.w3.org/Submission/EOT/). data
    may be the file's first EOT_HEAD bytes alone."""
    if len(data) < 84 or struct.unpack_from("<H", data, 34)[0] != 0x504C:
        return None
    version, = struct.unpack_from("<I", data, 8)
    fstype, = struct.unpack_from("<H", data, 32)
    # Version 1 has no padding before the family name; 2.1 and 2.2 do.
    at = 80 if version < 0x00020001 else 82
    size, = struct.unpack_from("<H", data, at)
    family = data[at + 2:at + 2 + size].decode("utf-16-le", "replace").rstrip("\x00")
    return family, fstype, data[16:26].hex().upper()


def restricted(fstype):
    """Whether an embedding license keeps a deck that embeds the font from
    being edited: preview and print only, or not to be embedded at all,
    and not editable."""
    return not fstype & EDITABLE and bool(fstype & (RESTRICTED_LICENSE | PREVIEW_PRINT))


def license(fstype):
    """How a font a license restricts is embedded, in words."""
    return ("for preview and print only" if fstype & PREVIEW_PRINT
            else "though its license forbids it")


class Embedded:
    """A typeface a deck embeds: each style's relationship id and part,
    the license its files carry (the most restrictive of theirs), and its
    PANOSE."""

    __slots__ = ("typeface", "styles", "fstype", "panose")

    def __init__(self, typeface):
        self.typeface = typeface
        self.styles = OrderedDict()     # style: (relationship id, part or None)
        self.fstype = None
        self.panose = None

    @property
    def restricted(self):
        return self.fstype is not None and restricted(self.fstype)


class Fonts:
    """The fonts a deck embeds, and the typefaces its text, bullets, and
    themes name: how many times each is named, and what's written beside
    it, its PANOSE, pitch, and character set, as the first element naming
    it with a PANOSE gives them."""

    __slots__ = ("embedded", "used", "traits", "embedding")

    def __init__(self):
        self.embedded = OrderedDict()   # typeface: Embedded
        self.used = Counter()
        self.traits = {}
        self.embedding = False          # whether PowerPoint embeds fonts on saving

    def restricted(self):
        """{typeface: fsType} of the fonts the deck embeds restricted."""
        return OrderedDict((t, e.fstype) for t, e in self.embedded.items() if e.restricted)

    def panose(self, typeface):
        """A typeface's PANOSE, as the deck writes it beside the name, or as
        its embedded file's header gives it."""
        found = self.traits.get(typeface, {}).get("panose")
        if not found and typeface in self.embedded:
            found = self.embedded[typeface].panose
        return found if found and re.match(r"[0-9A-Fa-f]{20}$", found) else None


def relationships_part(part):
    folder, name = posixpath.split(part)
    return posixpath.join(folder, "_rels", name + ".rels")


def relationships(xml, part):
    """{id: (type, target part, element's span)} from a relationships
    part's XML; target None for an external one."""
    folder = posixpath.dirname(part)
    out = OrderedDict()
    for m in re.finditer(r"<Relationship\b%s\s*(?:/>|>\s*</Relationship>)" % ATTRS, xml or ""):
        a = attributes(m.group(1))
        target = a.get("Target") or ""
        if a.get("TargetMode") == "External":
            target = None
        elif target.startswith("/"):
            target = target.lstrip("/")
        else:
            target = posixpath.normpath(posixpath.join(folder, target))
        out[a.get("Id")] = (a.get("Type") or "", target, m.span())
    return out


def read(names, data, presentation_part="ppt/presentation.xml", head=None):
    """A deck's Fonts. names: its parts' names; data(name): a part's
    bytes; head(name): a part's first EOT_HEAD bytes, for an embedded
    font's header, data's when it's None. Each font's file is read once,
    however many entries of the embedded font list name it: 1,000 entries
    naming one file of 4 MB cost a slides run 11 seconds, read whole for
    each."""
    head = head or data
    headers, known = {}, set(names)
    fonts = Fonts()
    pres = decoded(data(presentation_part)) if presentation_part in names else ""
    root = re.search(r"<p:presentation\b%s\s*/?>" % ATTRS, pres)
    fonts.embedding = bool(root) and attributes(root.group(1)).get(
        "embedTrueTypeFonts") in ("1", "true")
    rels_name = relationships_part(presentation_part)
    rels = relationships(decoded(data(rels_name)) if rels_name in names else "",
                         presentation_part)
    for entry in EMBEDDED_FONT.finditer(pres):
        font = re.search(r"<p:font\b%s\s*/?>" % ATTRS, entry.group(0))
        typeface = name_of(attributes(font.group(1))) if font else None
        if not typeface:
            continue
        embedded = fonts.embedded.setdefault(typeface, Embedded(typeface))
        embedded.panose = attributes(font.group(1)).get("panose") or embedded.panose
        for style in STYLES:
            ref = re.search(r"<p:%s\b%s\s*/?>" % (style, ATTRS), entry.group(0))
            rid = attributes(ref.group(1)).get("r:id") if ref else None
            if not rid:
                continue
            part = rels.get(rid, (None, None))[1]
            embedded.styles[style] = (rid, part)
            if part in known and part not in headers:
                headers[part] = eot_header(head(part))
            header = headers.get(part)
            if header:
                # The most restrictive file's license is the font's: an
                # installable regular and a preview-only bold still open
                # read-only.
                if embedded.fstype is None or restricted(header[1]) \
                        and not restricted(embedded.fstype):
                    embedded.fstype = header[1]
                if not embedded.panose and header[2].strip("0"):
                    embedded.panose = header[2]
    for name in names:
        if not name.endswith(".xml") or name.startswith("["):
            continue
        for m in TYPEFACE.finditer(decoded(data(name))):
            a = attributes(m.group(2))
            typeface = name_of(a)
            if not typeface or typeface.startswith("+"):
                continue
            fonts.used[typeface] += 1
            if typeface not in fonts.traits and a.get("panose"):
                fonts.traits[typeface] = OrderedDict((k, a[k]) for k in TRAITS if k in a)
    return fonts


def _digits(panose):
    """A PANOSE number's ten digits, or None when it's unknown."""
    return [int(panose[i:i + 2], 16) for i in range(0, 20, 2)] if panose else None


def _apart(a, b):
    """distance() of two PANOSE numbers' digits."""
    if a is None or b is None or a[0] != b[0] or a[0] < 2:
        return None
    return (a[1] != b[1], sum(x != y for x, y in zip(a, b)),
            sum(abs(x - y) for x, y in zip(a, b)))


def distance(panose, other):
    """How far apart two PANOSE numbers are, for sorting: a different serif
    style first (sans, or which serif), then how many digits differ, then
    by how much in all; None when they're different kinds of font (text,
    handwriting, decorative, symbol) or either is unknown."""
    return _apart(_digits(panose), _digits(other))


def nearest(fonts, typeface, avoid=()):
    """The typeface the deck names whose PANOSE is nearest typeface's, not
    one of avoid's, nor one the deck embeds restricted; None when none is
    of its kind."""
    return nearest_all(fonts, [typeface], avoid)[typeface]


# How many PANOSE numbers nearest_all compares in all for one deck: a deck
# naming thousands of restricted fonts and thousands of others can't cost
# their product (4,000 of each took a slides run 23 seconds, 16,000 of
# each would take some six minutes). Each number is compared once for all
# the fonts sharing it; a deck that names fewer than a thousand fonts of a
# kind never comes near it.
NEAREST_WORK = 1000000


class Nearest(dict):
    """nearest_all's {typeface: nearest typeface, or None}, and unsearched,
    the typefaces it didn't look for a nearest to, NEAREST_WORK's
    comparisons spent (each None here)."""

    def __init__(self):
        super().__init__()
        self.unsearched = []


def nearest_all(fonts, typefaces, avoid=(), work=None):
    """A Nearest, {typeface: nearest(fonts, typeface, avoid)} for each of
    typefaces, the fonts the deck names and their PANOSE numbers read once
    for all of them. Each typeface is compared only with fonts of its
    own kind, each PANOSE number once for all the fonts written with it,
    and two typefaces of one number share an answer; past work comparisons
    in all (NEAREST_WORK), the rest are left unsearched, named in the
    result's unsearched, so a stranger's deck naming thousands of fonts
    costs no more than that."""
    work = NEAREST_WORK if work is None else work
    # {kind: [(digits, [names in order])]}, a number's fonts by their names.
    kinds = {}
    by_digits = {}
    names = set()
    for other in sorted(set(fonts.used) | set(fonts.embedded)):
        if other in avoid or (other in fonts.embedded and fonts.embedded[other].restricted):
            continue
        digits = _digits(fonts.panose(other))
        if digits is None or digits[0] < 2:
            continue
        key = tuple(digits)
        if key not in by_digits:
            by_digits[key] = []
            kinds.setdefault(digits[0], []).append((key, by_digits[key]))
        by_digits[key].append(other)
        names.add(other)
    out = Nearest()
    answered = {}
    spent = 0
    for typeface in typefaces:
        own = _digits(fonts.panose(typeface))
        if own is None or own[0] < 2 or own[0] not in kinds:
            out[typeface] = None
            continue
        key = tuple(own)
        # A typeface the deck also names as a candidate can't be its own
        # nearest; any other of its number shares the answer.
        if typeface not in names and key in answered:
            out[typeface] = answered[key]
            continue
        group = kinds[own[0]]
        if spent + len(group) > work:
            out[typeface] = None
            out.unsearched.append(typeface)
            continue
        spent += len(group)
        best = None
        for digits, those in group:
            other = those[0] if those[0] != typeface \
                else those[1] if len(those) > 1 else None
            if other is None:
                continue
            found = (_apart(own, digits), other)
            if best is None or found < best:
                best = found
        out[typeface] = best[1] if best else None
        if typeface not in names:
            answered[key] = out[typeface]
    return out


def retypeface(xml, old, new, traits=None):
    """(xml, count): every element naming typeface old named new instead,
    with traits (TRAITS, as Fonts.traits gives them) for its PANOSE, pitch,
    and character set, or none of them when traits is None. Names are
    unescaped; every other attribute is kept as it's written."""
    xml, counts = retypefaces(xml, [(old, new)], {new: traits})
    return xml, counts[0]


def retypefaces(xml, steps, traits=None):
    """(xml, Counter of each step's elements, by its place in steps): every
    element naming a typeface named as steps, [(old, new)], say, each in
    turn taking what those before it made, as retypeface() for each in
    turn would, in one pass: a pass for each, 4,000 fonts cost 25 seconds
    on one part of 270 kB. traits: {new: its TRAITS}, as retypeface()'s."""
    traits = traits or {}
    counts = Counter()
    by_old, routes = {}, {}
    for k, (old, _new) in enumerate(steps):
        by_old.setdefault(old, []).append(k)

    def route(name):
        """(the name it ends with, the steps it's named in)."""
        taken, k = [], -1
        while True:
            ks = by_old.get(name, [])
            at = bisect.bisect_right(ks, k)
            if at == len(ks):
                return name, taken
            k = ks[at]
            taken.append(k)
            name = steps[k][1]

    def edit(m):
        a = attributes(m.group(2))
        name = name_of(a)
        if name not in routes:
            routes[name] = route(name)
        new, taken = routes[name]
        if not taken:
            return m.group(0)
        counts.update(taken)
        out = OrderedDict()
        for k, v in a.items():
            if k == "typeface":
                out[k] = escaped(new)
                out.update(traits.get(new) or {})
            elif k not in TRAITS:
                out[k] = v.replace('"', "&quot;")
        return "<%s%s%s>" % (m.group(1), "".join(' %s="%s"' % kv for kv in out.items()),
                             m.group(3))

    return TYPEFACE.sub(edit, xml), counts


def unembed(pres, rels, typefaces, presentation_part="ppt/presentation.xml"):
    """(presentation XML, its relationships' XML, parts no longer used):
    typefaces' entries taken out of the embedded font list (the list too
    when it's left empty), with the relationships their files had, in one
    pass (one for each, 4,000 fonts cost 77 seconds). typefaces: a
    typeface, or a collection of them."""
    typefaces = {typefaces} if isinstance(typefaces, str) else set(typefaces)
    gone, out, at = [], [], 0
    for entry in EMBEDDED_FONT.finditer(pres):
        font = re.search(r"<p:font\b%s\s*/?>" % ATTRS, entry.group(0))
        if not font or name_of(attributes(font.group(1))) not in typefaces:
            continue
        gone += re.findall(r"""\br:id\s*=\s*["']([^"']+)["']""", entry.group(0))
        out.append(pres[at:entry.start()])
        at = entry.end()
    pres = "".join(out) + pres[at:]
    pres = re.sub(r"<p:embeddedFontLst\b[^>]*>\s*</p:embeddedFontLst>|<p:embeddedFontLst\s*/>",
                  "", pres)
    found = relationships(rels, presentation_part)
    gone = list(OrderedDict.fromkeys(gone))
    parts = []
    for rid in gone:
        if rid in found and found[rid][0] == FONT_RELATIONSHIP:
            parts.append(found[rid][1])
    out, at = [], 0
    for start, end in sorted(found[rid][2] for rid in gone if rid in found):
        out.append(rels[at:start])
        at = end
    rels = "".join(out) + rels[at:]
    still = {t for _type, t, _span in relationships(rels, presentation_part).values()}
    return pres, rels, [p for p in parts if p and p not in still]

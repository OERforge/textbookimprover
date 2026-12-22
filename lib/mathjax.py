"""Formulas as MathJax drew them in a saved page, made math again.

A page saved from a browser after MathJax ran holds each formula as
MathJax's rendering, not its source. Pandoc's HTML reader reads MathJax
2's HTML-CSS rendering as spans nested ten deep, drops its CommonHTML
rendering outright, and has nothing to read in an SVG one; an .mhtml
save keeps no scripts, so the TeX is gone. Each rendering is replaced
before Pandoc reads the page, by the first of these that it has:

1. Nothing, when MathJax's <script type="math/tex"> follows it: Pandoc
   reads the TeX, so the formula isn't there twice. Where the script that
   follows is MathJax 2's <script type="math/mml">, a formula written in
   MathML, which Pandoc doesn't read, its MathML takes the script's place.
   A script of another kind, AsciiMath's, Pandoc doesn't read either: the
   rendering is read as below.
2. The MathML MathJax hides in it for screen readers (MathJax 2's
   MJX_Assistive_MathML, 3's and 4's mjx-assistive-mml), or MathJax 2's
   data-mathml attribute: exact.
3. The TeX it carries: MathJax 4 writes it in data-latex, and an SVG
   rendering may have it as its <title>. Handed to Pandoc as a script.
4. MathML rebuilt from the rendering's structure, which names each
   element: MathJax 2's HTML-CSS in its span classes, with ids numbered in
   the formula's order; its CommonHTML in mjx-* classes; 3's and 4's
   CommonHTML in mjx-* element names, and their SVG in data-mml-node. A
   part's role (superscript, lower limit, root index) comes from the
   wrapper that names it, or in SVG from where it sits and its size,
   since no version draws them in MathML's order. A table's cell is set
   at the left or the right of its column where the rendering names
   that: MathJax 2's HTML-CSS does, in the box that places the cell, and
   every CommonHTML, in the cell's style; an SVG rendering doesn't, and
   its tables come back centered. An operator drawn as nothing is left
   out (_add).
5. Otherwise a marker, "[formula]", which the output check reports: MathJax
   2's SVG keeps only positioned glyphs, and nothing else can be read.

Tested on renderings MathJax 2.7, 3.2, and 4.1 produced of the same
formulas, and on DCIC, a real book of MathJax 2 HTML-CSS; no real page
of the other kinds has been read yet.
"""
import re

import htmlparse as hp

TOKENS = ("mi", "mo", "mn", "mtext", "ms")
CONTAINERS = ("math", "mrow", "texatom", "mfrac", "msup", "msub", "msubsup",
              "msqrt", "mroot", "munder", "mover", "munderover", "mstyle",
              "mpadded", "mphantom", "menclose", "merror", "mtable", "mtr",
              "mtd", "mlabeledtr", "mspace")
KINDS = TOKENS + CONTAINERS
MATHML = "http://www.w3.org/1998/Math/MathML"


def _classes(element):
    return (element.get("class") or "").split()


def _kind(element):
    for name in _classes(element):
        if name in KINDS:
            return name
    return None


def _number(element):
    """An element's place in its formula, the number MathJax 2's HTML-CSS
    ends its id with; after every numbered one, without. Digits past the
    eighteen a count of a page's spans never needs are no number of
    MathJax's: int() refuses to read more than 4,300 of them."""
    found = re.match(r"MathJax-Span-(\d{1,18})$", element.get("id") or "")
    return int(found.group(1)) if found else float("inf")


def _math_children(element):
    """The nearest descendants that name a MathML element, in the
    formula's order: through the spans that only position things. One walk
    and one sort: sorting again at each span on the way back up cost a
    stranger's table its cells times how deep they sit."""
    out, open_spans = [], [iter(element)]
    while open_spans:
        for child in open_spans[-1]:
            if not isinstance(child.tag, str):
                continue
            if _kind(child):
                out.append(child)
            else:
                open_spans.append(iter(child))
                break
        else:
            open_spans.pop()
    return sorted(out, key=_number)


# How many children each kind takes; a count that doesn't fit is an mrow.
ARITY = {"mfrac": 2, "mroot": 2, "msup": 2, "msub": 2, "munder": 2,
         "mover": 2, "msubsup": 3, "munderover": 3}


# A height MathJax 2's HTML-CSS gave a box, in ems: a number float() reads,
# so no other run of digits and dots is taken for one.
HEIGHT = re.compile(r"(?:^|;)\s*top:\s*(-?(?:\d+(?:\.\d*)?|\.\d+))em")


class _Boxes:
    """Where MathJax 2's HTML-CSS placed each element of a formula: its
    box is the nearest span placed at a height, itself or above it.

    Read once for the formula, a parent before its children, each style
    once. Looked for from each element, a box cost a stranger's table its
    cells times the length of a style they share, since every cell read
    that style again; and with a map of child to parent made for each
    table and each script, everything under one was walked once for each
    level it's nested at."""

    def __init__(self, formula):
        self._formula = formula
        self._depth = None

    def _read(self):
        self._depth, self._box = {self._formula: 0}, {}
        self._height, self._side = {}, {}
        for parent in self._formula.iter():
            depth, above = self._depth[parent] + 1, self._box.get(parent)
            for child in parent:
                self._depth[child] = depth
                found = HEIGHT.search(child.get("style") or "")
                if found:
                    self._box[child] = child
                    self._height[child] = float(found.group(1))
                elif above is not None:
                    self._box[child] = above

    def _of(self, element, within):
        """element's box, where it has one below within. The formula is
        read when the first is asked for: most formulas hold no table and
        no script drawn as either of two kinds."""
        if self._depth is None:
            self._read()
        box = self._box.get(element)
        if box is None or self._depth[box] <= self._depth[within]:
            return None
        return box

    def height(self, element, within):
        """The em offset of element's box below within, how high MathJax
        placed it; None without one."""
        box = self._of(element, within)
        return None if box is None else self._height[box]

    def side(self, element, within):
        """left or right, as element's box below within sets it in its
        column (_side); None for the center and without a box. A box's
        style is read for it when first asked, and once."""
        box = self._of(element, within)
        if box is None:
            return None
        if box not in self._side:
            self._side[box] = _side(box.get("style") or "")
        return self._side[box]


def _side(style):
    """left or right, as MathJax 2's HTML-CSS set a cell in its column, from
    its box's style: at the right by `right`, at the left by a `left` in
    ems, at the center by a `left` in percent (alignBox, in its jax.js,
    read at 2.7.9). None for the center, MathML's own default, and for a
    box that says neither."""
    if re.search(r"(?:^|;)\s*left:\s*-?[\d.]+em", style):
        return "left"
    if re.search(r"(?:^|;)\s*right:\s*-?[\d.]+em", style) \
            and not re.search(r"(?:^|;)\s*left:", style):
        return "right"
    return None


def _text_align(element):
    """left or right, as a CommonHTML cell's own style names it; every
    version leaves the center unsaid, its style sheet's default (2.7.9's
    autoload/mtable.js, and 3.2.1's and 4.1.3's Wrappers/mtd.js)."""
    found = re.search(r"(?:^|;)\s*text-align:\s*(left|right)\s*(?:;|$)",
                      element.get("style") or "")
    return found.group(1) if found else None


def _add(node, built):
    """Append what was built to node, but for an operator MathJax drew
    nothing for. It's \\left. or \\right., the delimiter that isn't there,
    or in MathJax 2 one of MathML's invisible operators (U+2061 after a
    function's name), and Pandoc reads an empty <mo> as neither: as
    \\operatorname{}, and after a brace and a table as something more in the
    braces, so no cases. Without it Pandoc reads what it reads from
    MathJax's own MathML. Kept where the element's children are counted."""
    if hp.local(built.tag) == "mo" and not built.text and not len(built) \
            and hp.local(node.tag) not in ARITY:
        return
    node.append(built)


def _drawn(element):
    """The characters an element holds, as they are: htmlparse.text_of
    takes a no-break space for a space, and drops one at either end."""
    return "".join(element.itertext())


# What XML's text can't hold: a control character other than a tab or a
# line's end, half of a surrogate pair, U+FFFE, and U+FFFF. A page as a
# parser read it can hold any of them, and a rendering can name one by
# its code. None is written into a formula made here: lxml refuses to set
# a new element's text to one, and half a pair can't be written as UTF-8.
NOT_XML = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _trimmed(text):
    """A token's text without the zero-width spaces MathJax draws, and
    with the spaces MathML itself passes over gone from its ends and one
    for each run of them inside. A no-break space stays: it's how every
    version draws the space that begins or ends \\text{ and }, and all
    there is of ~. What XML's text can't hold (NOT_XML) is left out."""
    text = re.sub(r"[ \t\n\r\f]+", " ", text.replace("\u200b", ""))
    return NOT_XML.sub("", text).strip(" ")


def _build(element, maker, boxes):
    kind = _kind(element)
    if kind in TOKENS:
        node = maker(kind, {})
        node.text = _trimmed(_drawn(element))
        return node, 1
    name = "mrow" if kind == "texatom" else kind
    kids = [] if kind == "mspace" else _math_children(element)
    # MathJax 2 draws msup and msub with its msubsup, and munder and mover
    # with its munderover, so one script means one of the two-child kinds:
    # a superscript (over) when the layout raised it above its base, which
    # is also the likelier when the layout doesn't say.
    if name in ("msubsup", "munderover") and len(kids) == 2:
        base, script = boxes.height(kids[0], element), boxes.height(kids[1], element)
        raised = base is None or script is None or script < base
        name = {"msubsup": ("msup", "msub"),
                "munderover": ("mover", "munder")}[name][0 if raised else 1]
    if name in ARITY and len(kids) != ARITY[name]:
        name = "mrow"
    node = maker(name, {})
    tokens = 0
    # MathJax 2 lays a table out by columns and draws no span for a row,
    # so its cells arrive without their mtr. In the formula's order they're
    # row by row, and a row's cells sit at one height: a new height starts
    # a new row. Without heights, one row, which is at least MathML.
    if name == "mtable" and kids and all(_kind(k) == "mtd" for k in kids):
        rows = []
        for child in kids:
            top = boxes.height(child, element)
            if rows and rows[-1][0] == top:
                rows[-1][1].append(child)
            else:
                rows.append((top, [child]))
        if any(top is None for top, _ in rows):
            rows = [(None, kids)]
        for _, cells in rows:
            row = maker("mtr", {})
            for child in cells:
                built, count = _build(child, maker, boxes)
                # A cell set at the left or the right of its column says
                # so in the box that places it.
                side = boxes.side(child, element)
                if side:
                    built.set("columnalign", side)
                row.append(built)
                tokens += count
            node.append(row)
        return node, tokens
    for child in kids:
        built, count = _build(child, maker, boxes)
        _add(node, built)
        tokens += count
    return node, tokens


# ---------------------------------------------------------------------------
# CommonHTML and SVG, every version: one builder, told how a family names
# an element, a role, and a token's characters.
# ---------------------------------------------------------------------------

import unicodedata

MATH_KINDS = set(TOKENS) | set(CONTAINERS) | {"mstyle", "semantics"}
ROLE_WORDS = {"base": "base", "sup": "sup", "sub": "sub", "over": "over",
              "under": "under", "root": "root", "num": "num",
              "numerator": "num", "den": "den", "denominator": "den",
              "surd": "surd", "script": "script"}


def _plain(text, kind):
    """A mathematical italic letter is a plain one in <mi>, where italic is
    the default: MathJax 3 and 4 write x as U+1D465."""
    if kind != "mi":
        return text
    out = []
    for ch in text:
        name = unicodedata.name(ch, "")
        found = re.match(r"MATHEMATICAL ITALIC (SMALL|CAPITAL) ([A-Z])$", name)
        if found:
            ch = found.group(2).lower() if found.group(1) == "SMALL" else found.group(2)
        elif ch == "\u210e":
            ch = "h"
        out.append(ch)
    return "".join(out)


def _hex_chars(codes):
    """The characters codes name, each a code point as MathJax writes one,
    in hexadecimal. Any other text names none: a sign, a prefix, or an
    underscore, which int() reads, and a number past the last code point,
    which chr() refuses, with another error under Python 3.10."""
    out = []
    for code in codes:
        if re.fullmatch(r"[0-9A-Fa-f]+", code) and int(code, 16) < 0x110000:
            out.append(chr(int(code, 16)))
    return "".join(out)


class _Family:
    svg = False

    def kind(self, element):
        return None

    def role(self, element):
        return None

    def chars(self, element):
        return _drawn(element)

    def side(self, element):
        """left or right, where the rendering names how a cell is set in
        its column. An SVG rendering names nothing: a cell is drawn where
        its alignment put it, which says how it's set only beside its
        own width and its column's, and neither is written."""
        return None


class _CommonHTML2(_Family):
    """MathJax 2's CommonHTML: spans classed mjx-<element>, parts in
    wrappers classed mjx-sup, mjx-numerator, and so on."""
    def kind(self, element):
        for name in _classes(element):
            if name.startswith("mjx-") and name[4:] in MATH_KINDS:
                return name[4:]
        return None

    def role(self, element):
        for name in _classes(element):
            if name.startswith("mjx-") and name[4:] in ROLE_WORDS:
                return ROLE_WORDS[name[4:]]
        return None

    def chars(self, element):
        pieces = [_drawn(e) for e in element.iter()
                  if isinstance(e.tag, str) and "mjx-char" in _classes(e)]
        return "".join(pieces) if pieces else _drawn(element)

    def side(self, element):
        return _text_align(element)


class _CommonHTML3(_Family):
    """MathJax 3's and 4's CommonHTML: elements named mjx-<element>, a
    character in <mjx-c class="mjx-c1D465">, as text too in 4; a stretched
    delimiter's character on its mjx-stretchy element."""
    def kind(self, element):
        name = hp.local(element.tag)
        return name[4:] if name.startswith("mjx-") and name[4:] in MATH_KINDS else None

    def role(self, element):
        name = hp.local(element.tag)
        return ROLE_WORDS.get(name[4:]) if name.startswith("mjx-") else None

    def chars(self, element):
        for e in element.iter():
            if isinstance(e.tag, str) and hp.local(e.tag).startswith("mjx-stretchy"):
                return _hex_chars(re.findall(r"mjx-c([0-9A-F]+)", e.get("class") or ""))
        out = []
        for e in element.iter():
            if isinstance(e.tag, str) and hp.local(e.tag) == "mjx-c":
                text = (e.text or "").strip()
                out.append(text or _hex_chars(re.findall(r"mjx-c([0-9A-F]+)",
                                                         e.get("class") or "")))
        return "".join(out)

    def side(self, element):
        return _text_align(element)


class _SVG3(_Family):
    """MathJax 3's and 4's SVG: groups with data-mml-node, each character's
    code point in data-c. No wrapper names a part: where it sits and its
    size do."""
    svg = True

    def kind(self, element):
        name = (element.get("data-mml-node") or "").lower()   # "TeXAtom"
        return name if name in MATH_KINDS else None

    def chars(self, element):
        own = element.get("data-c")
        if own:
            return _hex_chars(own.split())
        codes = [e.get("data-c") for e in element.iter()
                 if isinstance(e.tag, str) and e.get("data-c")]
        # A stretched delimiter is drawn in repeated parts; the digits of 11
        # are two of one character too, so only an operator is one.
        if self.kind(element) == "mo" and len(set(codes)) == 1 and len(codes) > 1:
            codes = codes[:1]
        return _hex_chars(codes)


# A number in an SVG group's transform, as MathJax writes one: what
# float() reads, so no other run of digits, dots, and hyphens is one.
NUMBER = r"(?:\d+(?:\.\d*)?|\.\d+)"
MOVED = re.compile(r"translate\(\s*-?%s\s*,\s*(-?%s)\s*\)" % (NUMBER, NUMBER))
SCALED = re.compile(r"scale\(\s*(%s)\s*[,)]" % NUMBER)


def _placement(element):
    """(scaled, height) from an SVG group's transform: a script is drawn
    smaller, and a superscript or upper limit higher (y up, as MathJax's
    SVG is flipped). A transform whose numbers aren't numbers says
    neither."""
    transform = element.get("transform") or ""
    found = MOVED.search(transform)
    scale = SCALED.search(transform)
    return (bool(scale) and float(scale.group(1)) < 1,
            float(found.group(1)) if found else 0.0)


def _parts(element, family):
    """[(child, role, position in a script wrapper)] for the nearest
    descendants that name an element, skipping a root's surd."""
    out = []
    outer = family.kind(element)

    def walk(node, role, slot):
        for child in node:
            if not isinstance(child.tag, str):
                continue
            here = family.role(child)
            if here == "surd":
                continue
            # MathJax 3 lays out an munderover's base and lower limit in an
            # mjx-munder of its own, named like the MathML element but a
            # wrapper here.
            if (outer == "munderover" and isinstance(family, _CommonHTML3)
                    and family.kind(child) in ("munder", "mover")):
                walk(child, role, slot)
                continue
            if family.kind(child):
                out.append((child, role, slot[0] if role == "script" else None))
                if role == "script":
                    slot[0] += 1
            else:
                walk(child, here or role, [0] if here == "script" else slot)
    walk(element, None, [0])
    return out


def _ordered(kind, parts, family):
    """The children in MathML's order, and the kind they make: a lone
    script in a two-script element makes the one-script kind."""
    kids = [p[0] for p in parts]
    if kind in ("msubsup", "munderover", "msup", "msub", "mover", "munder",
                "mroot") and len(parts) >= 2:
        if family.svg:
            placed = [(child, *_placement(child)) for child, _, _ in parts]
            base = next((c for c, scaled, _ in placed if not scaled), placed[0][0])
            rest = [(c, y) for c, scaled, y in placed if c is not base]
            if kind == "mroot":
                return "mroot", [base, rest[0][0]]
            rest.sort(key=lambda item: item[1])        # lowest first
            if len(rest) == 2:
                return kind if kind in ("msubsup", "munderover") else \
                    ("msubsup" if kind in ("msup", "msub") else "munderover"), \
                    [base, rest[0][0], rest[1][0]]
            upper = rest[0][1] > 0
            one = {"msubsup": ("msup", "msub"), "munderover": ("mover", "munder")}
            return (one[kind][0 if upper else 1] if kind in one else kind), \
                [base, rest[0][0]]
        roles = {}
        scripts = sum(1 for p in parts if p[1] == "script")
        for child, role, slot in parts:
            if role == "script":
                # MathJax 3 and 4 put a superscript before its subscript in
                # one script wrapper; alone, a script is the element's own.
                if scripts == 2:
                    role = "sup" if slot == 0 else "sub"
                else:
                    role = "sub" if kind in ("msub", "munder") else "sup"
            roles.setdefault(role, child)
        base = roles.get("base") or roles.get(None) or kids[0]
        if kind == "mroot":
            index = roles.get("root") or next(c for c in kids if c is not base)
            return "mroot", [base, index]
        low = roles.get("sub") or roles.get("under")
        high = roles.get("sup") or roles.get("over")
        if kind in ("msub", "munder") and low is None:
            low = next((c for c in kids if c is not base), None)
        if kind in ("msup", "mover") and high is None:
            high = next((c for c in kids if c is not base), None)
        if low is not None and high is not None:
            return ("munderover" if kind in ("munderover", "mover", "munder")
                    else "msubsup"), [base, low, high]
        script = high if high is not None else low
        over = kind in ("munderover", "mover", "munder")
        if script is None:
            return "mrow", kids
        return (("mover" if over else "msup") if high is not None else
                ("munder" if over else "msub")), [base, script]
    if kind == "mfrac" and len(parts) == 2:
        roles = {role: child for child, role, _ in parts}
        if "num" in roles and "den" in roles:
            return "mfrac", [roles["num"], roles["den"]]
    return kind, kids


def _build_named(element, family, maker):
    kind = family.kind(element)
    if kind in TOKENS:
        node = maker(kind, {})
        node.text = _plain(_trimmed(family.chars(element)), kind)
        return node, 1
    name = "mrow" if kind in ("texatom", "semantics") else kind
    parts = [] if kind == "mspace" else _parts(element, family)
    if name in ("msqrt", "mroot") and family.svg:
        parts = [p for p in parts if not (family.kind(p[0]) == "mo"
                                          and family.chars(p[0]).strip() == "\u221a")]
    name, kids = _ordered(name, parts, family)
    if name in ARITY and len(kids) != ARITY[name]:
        name = "mrow"
    node = maker(name, {})
    side = family.side(element) if name == "mtd" else None
    if side:
        node.set("columnalign", side)
    tokens = 0
    for child in kids:
        built, count = _build_named(child, family, maker)
        _add(node, built)
        tokens += count
    return node, tokens


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

RENDERING_CLASSES = {"MathJax", "MathJax_Display", "mjx-chtml", "MathJax_CHTML",
                     "MJXc-display", "MathJax_SVG", "MathJax_SVG_Display"}
DISPLAY_CLASSES = {"MathJax_Display", "MJXc-display", "MathJax_SVG_Display"}


def _is_rendering(element):
    if not isinstance(element.tag, str):
        return False
    if hp.local(element.tag) == "mjx-container":
        return True
    return bool(RENDERING_CLASSES & set(_classes(element)))


def _find(element, test):
    return next((e for e in element.iter() if isinstance(e.tag, str) and test(e)), None)


def _hidden_mathml(rendering):
    """The <math> MathJax hid in its rendering for screen readers."""
    for holder in rendering.iter():
        if isinstance(holder.tag, str) and (
                "MJX_Assistive_MathML" in _classes(holder)
                or hp.local(holder.tag) == "mjx-assistive-mml"):
            for child in holder:
                if isinstance(child.tag, str) and hp.local(child.tag) == "math":
                    return holder, child
    return None, None


def _tex(rendering):
    """TeX the rendering carries: MathJax 4's data-latex on the formula,
    or an SVG rendering's <title>."""
    latex = _find(rendering, lambda e: hp.local(e.tag) == "mjx-math"
                  and e.get("data-latex"))
    if latex is None:
        latex = _find(rendering, lambda e: e.get("data-mml-node") == "math"
                      and e.get("data-latex"))
    if latex is not None:
        return latex.get("data-latex")
    svg = _find(rendering, lambda e: hp.local(e.tag) == "svg")
    if svg is not None:
        title = next((c for c in svg if isinstance(c.tag, str)
                      and hp.local(c.tag) == "title"), None)
        if title is not None and (title.text or "").strip():
            return title.text.strip()
    return None


def _family(rendering):
    """(family, [the elements holding the formula]) for a rendering this
    can rebuild; (None, None) for one it can't. MathJax 4 breaks a long
    formula's SVG into one <svg> per line, each with its own math group,
    so an SVG formula is every one of them, in order."""
    tops = [e for e in rendering.iter() if isinstance(e.tag, str)
            and e.get("data-mml-node") == "math"]
    if tops:
        return _SVG3(), tops
    top = _find(rendering, lambda e: hp.local(e.tag) == "mjx-math")
    if top is not None:
        return _CommonHTML3(), [top]
    top = _find(rendering, lambda e: "mjx-math" in _classes(e))
    if top is not None:
        return _CommonHTML2(), [top]
    top = _find(rendering, lambda e: "math" in _classes(e)
                and re.match(r"MathJax-Span-\d+$", e.get("id") or ""))
    if top is not None:
        return "html-css", [top]
    return None, None




def _math_in(markup):
    """The first <math> in markup, read as a page's body; None where there's
    none, or where it can't be read whole (htmlparse.Unread)."""
    try:
        body = hp.parse("<body>" + markup + "</body>")
    except hp.Unread:
        return None
    return _find(body, lambda e: hp.local(e.tag) == "math")


def rebuilt(markup):
    """(markup, counts): the page with every MathJax rendering replaced,
    and how many went each way -- tex-follows, mml-follows, hidden-mathml,
    tex, rebuilt, lost. A page that mentions no MathJax is returned
    untouched."""
    counts = {"tex-follows": 0, "mml-follows": 0, "hidden-mathml": 0, "tex": 0,
              "rebuilt": 0, "lost": 0}
    if "MathJax" not in markup and "mjx-" not in markup:
        return markup, counts
    # A page that can't be read whole raises htmlparse.Unread, for the
    # run to say, the page read as it is.
    root = hp.parse(markup)
    parent_of = hp.parents(root)
    # Whether an element is inside a rendering, read in the document's
    # order, a parent before its children: climbing from each would cost
    # a stranger's nesting depth times its renderings.
    inside, renderings = {}, []
    for e in root.iter():
        parent = parent_of.get(e)
        inside[e] = parent is not None and (inside[parent] or _is_rendering(parent))
        if _is_rendering(e) and "MathJax_Preview" not in _classes(e) and not inside[e]:
            renderings.append(e)
    # The element after each, found once: listing a rendering's siblings
    # for each would cost the square of thousands in one paragraph. What
    # takes a child's place is laid out once at the end (changes), which
    # nothing read before then sees: each step reads only its rendering
    # and the element after it, which no other step changes.
    after = {}
    for parent in {id(parent_of[r]): parent_of[r] for r in renderings
                   if parent_of.get(r) is not None}.values():
        elements = [c for c in parent if isinstance(c.tag, str)]
        for this, following in zip(elements, elements[1:] + [None]):
            after[this] = following
    changes = {}

    def _replace(parent, old, new):
        changes.setdefault(parent, {})[old] = new

    for rendering in renderings:
        parent = parent_of.get(rendering)
        if parent is None:
            continue
        maker = rendering.makeelement
        display = (rendering.get("display") == "true"
                   or bool(DISPLAY_CLASSES & set(_classes(rendering))))
        following = after.get(rendering)
        script = (following.get("type") or "") \
            if following is not None and hp.local(following.tag) == "script" else ""
        # A script Pandoc reads, as its reader takes one: a type that
        # begins math/tex (pScriptMath, Readers/HTML.hs).
        if script.startswith("math/tex"):
            _replace(parent, rendering, None)
            counts["tex-follows"] += 1
            continue
        # MathJax 2 keeps a formula written in MathML as its source, in a
        # <script type="math/mml">, which Pandoc doesn't read, so the
        # MathML takes the script's place.
        mml = script.split(";")[0].strip().lower() == "math/mml"
        source = _math_in(following.text or "") if mml else None
        if source is not None:
            if display and not source.get("display"):
                source.set("display", "block")
            _replace(parent, following, source)
            _replace(parent, rendering, None)
            counts["mml-follows"] += 1
            continue
        holder, hidden = _hidden_mathml(rendering)
        if hidden is None:
            framed = _find(rendering, lambda e: e.get("data-mathml"))
            if framed is not None:
                found = _math_in(framed.get("data-mathml"))
                if found is not None:
                    holder, hidden = None, found
        if hidden is not None:
            if holder is not None:
                holder.remove(hidden)
            if display:
                hidden.set("display", "block")
            _replace(parent, rendering, hidden)
            counts["hidden-mathml"] += 1
            continue
        tex = _tex(rendering)
        if tex:
            script = maker("script", {"type": "math/tex; mode=display" if display
                                      else "math/tex"})
            # What XML's text can't hold is a space here, which still
            # parts the words it stood between.
            script.text = NOT_XML.sub(" ", tex)
            _replace(parent, rendering, script)
            counts["tex"] += 1
            continue
        family, tops = _family(rendering)
        formula, tokens = None, 0
        if family is not None:
            attrs = {"xmlns": MATHML}
            if display:
                attrs["display"] = "block"
            formula = maker("math", attrs)
            if family == "html-css":
                children = [c for top in tops for c in _math_children(top)]
                boxes = _Boxes(tops[0])
                build = lambda child: _build(child, maker, boxes)
            else:
                children = [p[0] for top in tops for p in _parts(top, family)]
                build = lambda child: _build_named(child, family, maker)
            for child in children:
                built, count = build(child)
                _add(formula, built)
                tokens += count
        if formula is not None and tokens:
            _replace(parent, rendering, formula)
            counts["rebuilt"] += 1
            continue
        lost = maker("span", {"class": "math-lost"})
        lost.text = "[formula]"
        _replace(parent, rendering, lost)
        counts["lost"] += 1
    for parent, changed in changes.items():
        hp.lay_out(parent, changed)
    if not any(counts.values()):
        return markup, counts
    doctype = "<!DOCTYPE html>\n" if markup.lstrip()[:9].lower() == "<!doctype" else ""
    return doctype + hp.serialize(root), counts

"""
pagestyles -- what a page's own stylesheet says about where a line ends.

A page can set a piece of text on a line of its own from its stylesheet
as well as from the element's style: `.am-stat b {display: block}` puts
a figure over its label ("4" over "modules"), and `.am-lessons li
{display: flex}` makes each child of the item a block of its own, the
lesson's number apart from its title. The unpacker drops the page's
<style>, as every saved page's styles go, and Pandoc's reader would drop
it too, so the line went with it: "4modules" on the page, in Markdown,
and in Word. Here the page's own <style> elements are read for the one
thing that changes what the text says, a display, and each inline
element they set on a line of its own gets `display: block` in its own
style, or a span that says so around it, which html-source.lua turns
into a line break (a colon and a space in a heading). Nothing else a
stylesheet says is kept.

  - Only <style> elements in the page, not a stylesheet it links: the
    page's own styles are its author's, and a site's theme sets block
    display on far more than text (buttons, menus, cards) that a
    profile's chrome may not have taken out. A <style> whose media
    isn't the screen's is passed over, and so is every rule inside an
    at-rule (@media, @supports): what holds under a condition doesn't
    always hold.
  - A selector of compounds (tag, .class, #id, [attr], [attr=value]
    joined: li.am-stat) with descendant and child combinators (.am-stat
    b, .am-stat > span), as htmlparse.matches reads a compound. Any
    other (a pseudo-class or element, *, +, ~) is passed over, so a
    rule that holds only some of the time is never applied always.
  - The cascade as CSS has it for what's here: !important first, then
    specificity, then the later rule; the element's own style wins over
    any of them.
  - Set on a line of its own: an element that's inline unless styled
    (span, a, b, strong, em, i, and the rest of INLINE) given block,
    flex, grid, table, list-item, or flow-root; and such an element
    that is a child of a flex or grid container, by the stylesheet or by
    the container's own style, which a browser lays out as a block
    whatever its display. One taken out of the flow
    (position: absolute or fixed in its own style, as a visually hidden
    label is) is left. A picture, a formula, and a line break are
    never wrapped.

The input is a stranger's page: the stylesheet is read by a scanner
that goes forward only, comments and strings skipped and braces
counted, and its size, its rules, and each rule's selectors are capped
(MAX_CSS, MAX_RULES, MAX_SELECTORS), past which the rest is passed
over. A selector given more than once is read once, at its strongest.
Matching is memoized on (element, compound), so a selector costs no
more than the page's elements times its compounds, however deep the page
nests. A display is worked out only for an element it could set on a
line, an inline element and its parent, and an element is matched
against a compound once, however many selectors end in it. The page's
matching as a whole is capped (MAX_CHECKS), since a few thousand
selectors that all end in `span`, tried on each of a few thousand spans,
would cost their product. Past the cap the elements not yet read keep
their own style alone, and the caller is told.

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

import htmlparse as hp

MAX_CSS = 1 << 20            # characters of a page's <style> text read
MAX_RULES = 4000             # rules with a display kept, a page's
MAX_SELECTORS = 64           # selectors read from one rule
MAX_CHECKS = 500000          # rules tried on elements, and matches worked out, a page's

BLOCK = {"block", "flex", "grid", "table", "list-item", "flow-root"}
CONTAINER = {"flex", "grid", "inline-flex", "inline-grid"}
INLINE = {"span", "a", "b", "strong", "i", "em", "small", "big", "label", "abbr",
          "cite", "code", "mark", "q", "s", "strike", "del", "ins", "sub", "sup",
          "time", "u", "var", "kbd", "samp", "dfn", "bdi", "bdo", "data", "font",
          "tt"}

_DISPLAY = re.compile(r"(?:^|;)\s*display\s*:\s*([a-z-]+)\s*(!\s*important)?", re.I)
_POSITION = re.compile(r"(?:^|;)\s*position\s*:\s*(absolute|fixed)\b", re.I)
# A compound as htmlparse.matches reads one, whose [attr=value] ends at the
# first ], so a quoted value holds none: a selector read here that it
# can't read stopped the unpack with a traceback.
_COMPOUND = re.compile(r"[\w-]+|\.[\w-]+|#[\w-]+|\[[\w-]+(?:=(?:[\w-]+|\"[^\"\s\]]*\"|'[^'\s\]]*'))?\]")
_WHOLE = re.compile(r"(?:[\w-]+)?(?:\.[\w-]+|#[\w-]+|"
                    r"\[[\w-]+(?:=(?:[\w-]+|\"[^\"\s\]]*\"|'[^'\s\]]*'))?\])*\Z")
_SCREEN = {"", "all", "screen"}     # a <style>'s media, stripped and lowered


def _uncommented(css):
    """The stylesheet with each comment a space, a string kept whole."""
    out, i, n = [], 0, len(css)
    while i < n:
        c = css[i]
        if c == "/" and css.startswith("/*", i):
            end = css.find("*/", i + 2)
            out.append(" ")
            i = n if end < 0 else end + 2
        elif c in "\"'":
            j = i + 1
            while j < n and css[j] != c and css[j] != "\n":
                j += 2 if css[j] == "\\" else 1
            out.append(css[i:j + 1])
            i = j + 1
        else:
            j = i
            while j < n and css[j] not in "/\"'":
                j += 1
            if j == i:
                j += 1
            out.append(css[i:j])
            i = j
    return "".join(out)


def _blocks(css):
    """(prelude, body) for each rule at the stylesheet's top level, an
    at-rule's whole block passed over. One pass forward over a sheet
    without comments: a string is skipped whole, braces counted outside
    it."""
    rules, i, n = [], 0, len(css)
    start, depth, body_start, at_rule = 0, 0, 0, False
    while i < n:
        c = css[i]
        if c in "\"'":
            j = i + 1
            while j < n and css[j] != c and css[j] != "\n":
                j += 2 if css[j] == "\\" else 1
            i = j + 1
            continue
        if c == "{":
            if depth == 0:
                prelude = css[start:i].strip()
                at_rule = prelude.startswith("@")
                body_start = i + 1
            depth += 1
        elif c == "}":
            if depth > 0:
                depth -= 1
                if depth == 0:
                    if not at_rule:
                        rules.append((prelude, css[body_start:i]))
                    start = i + 1
        elif c == ";" and depth == 0:
            start = i + 1                       # @import and its kind
        i += 1
    return rules


def _parsed(selector):
    """[(combinator, compound)] from the rightmost compound leftward, each
    with the combinator joining it to the next one left (' ' or '>', None
    for the leftmost); None for a selector not read here."""
    selector = selector.strip()
    if not selector or len(selector) > 512:
        return None
    pieces = re.split(r"(\s*>\s*|\s+)", selector)
    compounds, joins = pieces[0::2], pieces[1::2]
    if not all(c and _WHOLE.match(c) for c in compounds):
        return None
    joins = [">" if ">" in j else " " for j in joins]
    compounds.reverse()
    joins.reverse()
    return [(joins[k] if k < len(joins) else None, compounds[k])
            for k in range(len(compounds))]


def _specificity(compounds):
    ids = classes = tags = 0
    for _, compound in compounds:
        for part in _COMPOUND.findall(compound):
            if part[0] == "#":
                ids += 1
            elif part[0] in ".[":
                classes += 1
            else:
                tags += 1
    return (ids, classes, tags)


def display_rules(css):
    """[(compounds, (important, specificity, order), display)] for each
    selector of each top-level rule that sets a display, read as this
    module's head says."""
    out, at = [], {}
    for order, (prelude, body) in enumerate(_blocks(_uncommented(css[:MAX_CSS]))):
        found = None
        for m in _DISPLAY.finditer(body):
            found = (m.group(1).lower(), bool(m.group(2)))
        if not found:
            continue
        for selector in prelude.split(",")[:MAX_SELECTORS]:
            compounds = _parsed(selector)
            if not compounds:
                continue
            rule = (compounds, (found[1], _specificity(compounds), order), found[0])
            same = tuple(compounds)
            if same in at:                  # given again: the stronger one stands
                if rule[1] > out[at[same]][1]:
                    out[at[same]] = rule
                continue
            at[same] = len(out)
            out.append(rule)
        if len(out) >= MAX_RULES:
            break
    return out


class _Spent(Exception):
    """The page's matching has reached MAX_CHECKS."""


def _matcher(parent_of, spend):
    """match(element, compounds, k): whether the element matches the
    selector from its k-th compound leftward. Memoized on (element,
    compounds, k), and an ancestor's match for a descendant combinator
    found by climbing once (below), so each pair is worked out once; each
    worked out is spent (spend), which raises _Spent past the cap. An
    element is matched against a compound once (fits), however many
    selectors end in it."""
    memo, under, fitted = {}, {}, {}

    def fits(element, compound):
        key = (id(element), compound)
        found = fitted.get(key)
        if found is None:
            found = fitted[key] = hp.matches(element, compound)
        return found

    def below(element, compounds, k):
        # Whether the element or an ancestor matches from compound k.
        chain, found = [], False
        while element is not None:
            key = (id(element), id(compounds), k)
            if key in under:
                found = under[key]
                break
            chain.append(key)
            if match(element, compounds, k):
                found = True
                break
            element = parent_of.get(element)
        for key in chain:
            under[key] = found
        return found

    def match(element, compounds, k):
        key = (id(element), id(compounds), k)
        if key in memo:
            return memo[key]
        combinator, compound = compounds[k]
        result = False
        spend(1)
        if fits(element, compound):
            if k == len(compounds) - 1:
                result = True
            else:
                up = parent_of.get(element)
                if up is None:
                    result = False
                elif combinator == ">":
                    result = match(up, compounds, k + 1)
                else:
                    result = below(up, compounds, k + 1)
        memo[key] = result
        return result
    match.fits = fits
    return match


def page_css(root):
    """The text of the page's <style> elements for the screen, in order."""
    texts, size = [], 0
    for element in root.iter():
        if hp.local(element.tag) != "style":
            continue
        if (element.get("media") or "").strip().lower() not in _SCREEN or \
                (element.get("type") or "text/css").lower() != "text/css":
            continue
        text = "".join(element.itertext())
        texts.append(text[:MAX_CSS - size])
        size += len(texts[-1])
        if size >= MAX_CSS:
            break
    return "\n".join(texts)


def own_lines(root, content, capped=None):
    """Each inline element in content that the page's own <style> sets on
    a line of its own, or that is a child of a flex or grid container by
    the stylesheet or by its own style, given `display: block` (a span)
    or wrapped in a span that has it (anything else); returns how
    many. Where the page's matching reaches MAX_CHECKS, the elements not
    yet read keep their own style alone, and True is appended to capped,
    a list, if one is given."""
    rules = display_rules(page_css(root))
    parent_of = hp.parents(root)
    spent = [0]

    def spend(count):
        spent[0] += count
        if spent[0] > MAX_CHECKS:
            raise _Spent()
    match = _matcher(parent_of, spend)
    # Filed by where the rightmost compound says (_key), then by that
    # compound, so an element that doesn't match it skips every selector
    # ending in it at once.
    indexed = {}
    for rule in rules:
        indexed.setdefault(_key(rule[0][0][1]), {}).setdefault(
            rule[0][0][1], []).append(rule)
    shown, over = {}, []

    def display(element):
        # What the element's own style, else the page's stylesheet, gives
        # it, worked out only for an element that needs it; after the cap,
        # its own style alone.
        if element in shown:
            return shown[element]
        found = _own_display(element)
        if found is None and rules and not over:
            keys = [("any",), ("tag", hp.local(element.tag)), ("id", element.get("id"))]
            keys += [("class", name) for name in (element.get("class") or "").split()]
            best = None
            try:
                for key in keys:
                    for compound, group in indexed.get(key, {}).items():
                        spend(len(group))
                        if not match.fits(element, compound):
                            continue
                        for compounds, rank, value in group:
                            if (best is None or rank > best[0]) and \
                                    match(element, compounds, 0):
                                best = (rank, value)
            except _Spent:
                over.append(True)
                best = None
            found = best[1] if best else None
        shown[element] = found
        return found

    lined = []
    for element in content.iter():
        tag = hp.local(element.tag)
        if tag not in INLINE or _POSITION.search(element.get("style") or ""):
            continue
        if _own_display(element):
            continue                        # html-source.lua reads its own
        parent = parent_of.get(element) if element is not content else None
        if display(element) in BLOCK or (parent is not None
                                         and display(parent) in CONTAINER):
            lined.append(element)
    if over and capped is not None:
        capped.append(True)
    _set_on_lines(lined, parent_of)
    return len(lined)


def _key(compound):
    """Where a rule is filed, by its rightmost compound: its id, else its
    first class, else its tag, else anywhere."""
    parts = _COMPOUND.findall(compound)
    for part in parts:
        if part[0] == "#":
            return ("id", part[1:])
    for part in parts:
        if part[0] == ".":
            return ("class", part[1:])
    if parts and parts[0][0] not in ".#[":
        return ("tag", parts[0].lower())
    return ("any",)


def _own_display(element):
    found = None
    for m in _DISPLAY.finditer(element.get("style") or ""):
        found = m.group(1).lower()
    return found


def _set_on_lines(lined, parent_of):
    """A span given `display: block`; anything else wrapped in a span that
    has it, each parent's children laid out again once, however many of
    them are wrapped: finding and moving each child alone costs the
    square of a stranger's thousands of siblings."""
    wrapped = {}
    for element in lined:
        if hp.local(element.tag) == "span":
            style = (element.get("style") or "").strip().rstrip(";")
            element.set("style", (style + "; " if style else "") + "display: block")
            continue
        parent = parent_of.get(element)
        if parent is not None:
            wrapped.setdefault(parent, set()).add(element)
    for parent, inner in wrapped.items():
        children = list(parent)
        del parent[:]                       # each child's tail goes with it
        for child in children:
            if child in inner:
                wrapper = child.makeelement(_name(child.tag, "span"),
                                            {"style": "display: block"})
                wrapper.tail, child.tail = child.tail, None
                wrapper.append(child)
                parent_of[wrapper] = parent
                parent_of[child] = wrapper
                child = wrapper
            parent.append(child)


def _name(tag, local):
    """local in tag's namespace, if it has one."""
    return tag[:tag.rindex("}") + 1] + local if tag.startswith("{") else local

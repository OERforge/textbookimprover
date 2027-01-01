"""
bookcontents.py -- the book's structure: the contents tree, and the guess
made from filenames when no tree is declared.

Shared by both halves of the pipeline. project.contents is declared once
because a cartridge organization and an EPUB table of contents are the
same structure expressed twice, and the code that reads and guesses it has
to be shared for the same reason: two copies would drift, and then the
two outputs would disagree about the order of the book.

Nothing here reads a page. The packager passes the titles it took from
each page's <title>, the EPUB assembler the ones from each intermediate's
metadata, and the guess uses whatever it is given.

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

import html as html_module
import re
import reprlib


# How a warning shows a contents entry that's neither a page nor a group.
# A list written with aliases reads as up to a hundred thousand values
# (oerconfig.MAX_ALIASED), each level of it an entry of its own, and each
# was written out whole: 596 MB of warnings from a settings file of 663
# bytes, before the loader held it (measured, 2026-12-30). An entry of a
# few short words is shown as it always was.
_SHOWN = reprlib.Repr()
_SHOWN.maxlevel, _SHOWN.maxlist, _SHOWN.maxdict = 3, 6, 6
_SHOWN.maxstring = _SHOWN.maxother = 80


def _brief(entry):
    """An entry as a warning shows it: what Python writes for it, its
    lists and mappings cut at six things and three levels and its words
    at 80 characters, read no further than that, and 300 characters of
    it at most."""
    shown = _SHOWN.repr(entry)
    return shown if len(shown) <= 300 else shown[:300] + "..."


# The order back matter appears in within a chapter. Different books use
# different names for these -- Statistics has "chapter-review" and
# "homework", Economics has "key-concepts-and-summary" and "problems" -- so
# this is the union of both, and anything unrecognized is sorted after the
# names listed here and reported rather than silently misplaced.
#
# Override it in the config with:
#   grouping:
#     back_matter: [key-terms, summary, exercises]
BACK_MATTER_ORDER = [
    "key-terms",
    "chapter-review",
    "key-concepts-and-summary",
    "formula-review",
    "practice",
    "self-check-questions",
    "review-questions",
    "critical-thinking-questions",
    "bringing-it-together-practice",
    "homework",
    "bringing-it-together-homework",
    "problems",
    "references",
    "solutions",
]



# A name page-names.csv may give a page cut from another: what a run
# takes (split-pages.py), and so what an import takes for one.
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


# The marks Pandoc's writers put round a quotation, which it makes of straight
# ones in Markdown, of LaTeX's, and of HTML's <q>; typed curly, they're text.
MARKS = {"DoubleQuote": "\u201c\u201d", "SingleQuote": "\u2018\u2019"}


def quotation(node, text):
    """A Quoted inline as words, in its marks; text makes them of what it
    holds."""
    opens, closes = MARKS[node["c"][0]["t"]]
    return opens + text(node["c"][1]) + closes


def slugify(text):
    """Filename form of an outline title.

    OpenStax names its files after its headings, so "Key Concepts and
    Summary" is "key-concepts-and-summary" and "Self-Check Questions" is
    "self-check-questions". Deriving the name rather than listing known
    headings is what lets one rule serve books that use different words
    for the same sections.
    """
    text = clean_title(text).lower()
    text = re.sub(r"['\u2019\u2018`]", "", text)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def clean_title(text):
    """Unescape entities and drop the invisible characters Word leaves."""
    text = html_module.unescape(text)
    text = re.sub(r"[\u200b\u200c\u200d\ufeff\u00ad]", "", text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return " ".join(text.split())


# What separates a source's name from a piece's in a split page:
# chapter-7--economies-of-scale. Reserved: split-pages.py refuses a source
# whose own name contains it.
PIECE_SEPARATOR = "--"


def piece_source(stem):
    """The source a piece was cut from, judged by its name alone, or None.

    A caller that has read the piece's own provenance -- the source-page
    and page-part metadata every piece carries -- should prefer that; the
    name is the fallback for pages made somewhere else.
    """
    if PIECE_SEPARATOR not in stem:
        return None
    return stem.split(PIECE_SEPARATOR, 1)[0]


def nest_pieces(members, titles):
    """Arrange a source's pieces by the headings above them.

    members are (stem, parents, position) in reading order: parents the
    titles of the cut headings enclosing each, position its place among
    them ("3.2"), which is what keeps two chapters' "Introduction"
    groups apart. A heading that is itself a page --
    the H1 with an introduction under it -- is the first item of the
    group that holds its sections; a heading that is not a page is a
    group all the same, since its sections carry its title.
    """
    root = []
    groups = {}                     # position prefix -> item list
    for stem, parents, position, _ in members:
        container = root
        steps = position.split(".") if position else []
        for depth, title in enumerate(parents):
            path = tuple(steps[:depth + 1])
            if path not in groups:
                group = {"title": title, "items": []}
                # The heading's own page, placed just before, opens it.
                if container and isinstance(container[-1], str) \
                        and titles.get(container[-1]) == title:
                    group["items"].append(container.pop())
                container.append(group)
                groups[path] = group["items"]
            container = groups[path]
        container.append(stem)
    return root


def group_pieces(tree, pieces, titles, roles=None):
    """Replace each source stem in a guessed tree with a group holding the
    source's own page (when it has one) and its pieces, nested by the
    headings above them."""
    out = []
    for node in tree:
        explicit = explicit_type = explicit_audience = None
        if isinstance(node, dict) and "items" not in node:
            # A page entry with a role or a type. If it is a split source,
            # its pieces still belong under it.
            if node.get("page") in pieces:
                explicit, explicit_type, explicit_audience = (
                    node.get("role"), node.get("type"), node.get("audience"))
                node = node["page"]
            else:
                out.append(node)
                continue
        if isinstance(node, dict):
            node = dict(node)
            node["items"] = group_pieces(node["items"], pieces, titles, roles)
            # A chapter whose only page is a split source would nest one
            # group inside another with nothing else in either. Keep the
            # chapter's heading unless it is the bare fallback and the
            # source has a real title.
            only = node["items"][0] if len(node["items"]) == 1 else None
            if (isinstance(only, dict) and len(node.get("items", [])) == 1
                    and only.get("source")):
                if re.match(r"^Chapter \d+$", node.get("title", "")) \
                        and only["source"] in titles:
                    node["title"] = only["title"]
                node["items"] = only["items"]
            out.append(node)
        elif node in pieces:
            source_page, ordered = pieces[node]
            items = ([node] if source_page else []) + \
                nest_pieces(ordered, titles)
            group = {"title": titles.get(node) or stem_title(node),
                     "items": items, "source": node}
            # The source's markers say what part of the book it is; a
            # name that says so is the fallback.
            role = explicit or next((m[3] for m in ordered if m[3]), "") \
                or (roles or {}).get(node, "") or matter_role(node)
            if role in ("front", "appendix", "back"):
                group["role"] = role
            # And what it is: the group stands for the source, its own
            # page and its pieces, as the glossary they make up.
            if explicit_type:
                group["type"] = explicit_type
            # And who it's for: every piece of it.
            if explicit_audience is not None:
                group["audience"] = explicit_audience
            out.append(group)
        else:
            out.append(node)
    return out


def strip_source(tree):
    """Drop the bookkeeping key group_pieces leaves on a group."""
    for node in tree:
        if isinstance(node, dict) and "items" in node:
            node.pop("source", None)
            strip_source(node["items"])
    return tree


def stem_title(stem):
    """A readable title for a page that has none of its own."""
    return stem.replace("-", " ").replace("_", " ").title()


def natural_key(text):
    """Sort key where runs of digits compare numerically.

    Plain sort puts chapter 10 between chapters 1 and 2, which scrambles a
    book. This keeps 1-1, 1-2, 2-1, 10-1 in the order a reader expects.
    """
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", text)]


def chapter_of(stem):
    """Chapter number this page belongs to, or None.

    Two shapes carry it: a numeric prefix ("12-3-...", "12-key-terms") and
    a chapter opener page ("chapter-12"). Everything else -- appendices,
    preface, index -- has no chapter.
    """
    m = re.match(r"^chapter-(\d+)$", stem)
    if m:
        return int(m.group(1))
    m = re.match(r"^(\d+)-", stem)
    if m:
        return int(m.group(1))
    return None


def within_chapter_key(stem, back_matter):
    """Sort key for one page inside its chapter.

    Opener, then introduction, then numbered sections in order, then back
    matter in the configured order, then anything unrecognized.
    """
    if re.match(r"^chapter-\d+$", stem):
        return (0, 0, "")

    tail = re.sub(r"^\d+-", "", stem)

    # "1-introduction" and "1-introduction-to-choice-in-a-world-of-scarcity"
    # are the same thing under different naming conventions.
    if tail == "introduction" or tail.startswith("introduction-to-"):
        return (1, 0, "")

    m = re.match(r"^(\d+)-", tail)
    if m:
        return (2, int(m.group(1)), "")

    if tail in back_matter:
        return (3, back_matter.index(tail), "")

    # Unrecognized: after the known back matter, alphabetically, and
    # reported so the name can be added to the configured order.
    return (4, 0, tail)


def unrecognized_roles(stems, back_matter):
    """Chapter pages whose role name is not in the configured order."""
    found = set()
    for stem in stems:
        if chapter_of(stem) is None:
            continue
        if within_chapter_key(stem, back_matter)[0] == 4:
            found.add(re.sub(r"^\d+-", "", stem))
    return sorted(found)




FRONT_MATTER = ("frontmatter", "front-matter", "preface", "about", "titlepage")
BACK_MATTER_PAGES = ("notes", "index", "references", "bibliography", "glossary",
                     "solutions", "answer-key")
# A word in a file name that says where the page belongs, whatever the
# rest of the name is: "_preamble", "Z1 Glossary", "A3 Appendix Tables".
FRONT_WORDS = {"frontmatter", "preamble", "preface", "foreword", "titlepage",
               "about"}
BACK_WORDS = {"notes", "index", "references", "bibliography", "glossary",
              "solutions", "appendix", "backmatter", "colophon"}



def unrecognised_roles(stems, back_matter):
    """unrecognized_roles() under its old spelling, kept working until
    1.0 so a script that imported it doesn't break; it warns."""
    import warnings
    warnings.warn("unrecognised_roles() is deprecated; use "
                  "unrecognized_roles()", DeprecationWarning, stacklevel=2)
    return unrecognized_roles(stems, back_matter)

def matter_role(stem):
    """front, back, or middle, from the words of a file name. A leading
    underscore is the Pandoc-book convention for a preamble."""
    if stem.startswith("_"):
        return "front"
    words = set(re.split(r"[^a-z0-9]+", stem.lower()))
    if words & FRONT_WORDS:
        return "front"
    if words & BACK_WORDS:
        return "back"
    return "middle"


# Words that stay lowercase inside a derived heading unless they lead it.
MINOR_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of",
               "on", "or", "the", "to", "with", "versus", "vs"}


def title_from_slug(slug):
    """Turn "choice-in-a-world-of-scarcity" into "Choice in a World of
    Scarcity" -- readable enough for a heading you are going to review."""
    words = [w for w in slug.split("-") if w]
    out = []
    for index, word in enumerate(words):
        if index > 0 and word in MINOR_WORDS:
            out.append(word)
        elif len(word) <= 3 and word.isupper():
            out.append(word)
        else:
            out.append(word[:1].upper() + word[1:])
    return " ".join(out)


def chapter_heading(number, pages, titles):
    """Best available heading for a chapter group.

    An introduction page named after its subject gives the chapter's real
    title -- "Introduction to Choice in a World of Scarcity" is chapter 2's
    heading with three words removed. That is preferred over a
    "chapter-12" page, whose title varies by book: sometimes the chapter
    opener, sometimes the answer key for it.
    """
    for page in pages:
        if not re.match(rf"^{number}-introduction", page):
            continue

        # The page's own title when it has a real one.
        m = re.match(r"^introduction to (?:the\s+)?(.+)$",
                     titles.get(page, ""), re.I)
        if m:
            return f"Chapter {number} {m.group(1)}"

        # Otherwise the filename, which carries the same words. Pages whose
        # source has no H1 end up titled after the file, so the title is no
        # better a source than the name itself.
        m = re.match(rf"^{number}-introduction-to-(?:the-)?(.+)$", page)
        if m:
            return f"Chapter {number} {title_from_slug(m.group(1))}"

    opener = next((p for p in pages if re.match(r"^chapter-\d+$", p)), None)
    if opener and titles.get(opener):
        return titles[opener]

    return f"Chapter {number}"


def pieces_by_source(stems, parts=None):
    """(plain, ordered): the stems that are not pieces, and for each split
    source (whether it still has a page of its own, its pieces in reading
    order as (stem, parents, position, role))."""
    parts = parts or {}
    pieces, plain = {}, []
    for stem in stems:
        if stem in parts:
            padded = tuple(parts[stem]) + (None, "", "", "")
            source, number, parents, position = padded[:4]
            role = padded[5] if len(padded) > 5 else ""
        elif piece_source(stem):
            source, number, parents, position, role = (piece_source(stem),
                                                       None, None, "", "")
        else:
            plain.append(stem)
            continue
        pieces.setdefault(source, []).append(
            (number, stem, parents or [], position or "", role or ""))
    ordered = {}
    for source, members in pieces.items():
        members.sort(key=lambda m: (m[0] is None, m[0] or 0,
                                    natural_key(m[1])))
        ordered[source] = (source in plain,
                           [(m[1], m[2], m[3], m[4]) for m in members])
    return plain, ordered


def declared_titles(nodes):
    """{page: title} for each page the contents give a title of their own."""
    found = {}
    for node in nodes or []:
        if isinstance(node, dict):
            if "items" in node:
                found.update(declared_titles(node["items"]))
            elif node.get("page") and node.get("title"):
                page = str(node["page"]).strip()
                found[page[:-5] if page.endswith(".html") else page] = str(node["title"])
    return found


def declared_pages(nodes):
    found = set()
    for node in nodes or []:
        if isinstance(node, str):
            found.add(node)
        elif isinstance(node, dict):
            if "items" in node:
                found |= declared_pages(node["items"])
            elif node.get("page"):
                page = str(node["page"]).strip()
                found.add(page[:-5] if page.endswith(".html") else page)
    return found


def joined_pages(nodes):
    """([(page, the page it's joined to)], problems) of contents' entries
    that say continues: true, a page that goes on with the one the entry
    before it names, or that one goes on with (lib/joinpages.py): a chapter
    a program cut into several files. The two have to be for the same
    readers (audience): joined to a page for everyone, one for instructors
    alone was in the learners' edition, with nothing said. And a page that
    contents names twice is joined where it's named first, or not at all:
    joined twice its words were in the book twice, and one that went on
    with itself was in none of it."""
    joined, problems = [], []
    whole = readers = None      # the last page that isn't one's going on, and who it's for
    named = {}                  # a page's two, where contents names it first
    waiting = [(node, None) for node in reversed(nodes or [])]
    while waiting:
        node, audience = waiting.pop()
        if isinstance(node, str):
            node = {"page": node}
        if not isinstance(node, dict):
            continue
        try:
            own = audience_of(node.get("audience"))
        except ValueError:
            own = None          # audience_problems says so, and the run stops
        audience = own if own is not None else audience
        if isinstance(node.get("items"), list):
            waiting += [(one, audience) for one in reversed(node["items"])]
            continue
        page = str(node.get("page") or "").strip().removesuffix(".html")
        goes_on = node.get("continues", False)
        if not isinstance(goes_on, bool):
            problems.append(f"continues on {page or 'an entry'} is true or false, not {goes_on!r}")
            goes_on = False
        if page in named:       # the book has it where it's named first (walk_contents)
            if goes_on:
                problems.append(f"{page} says it continues a page, and contents names it before, "
                                "so it's where it's named first")
            whole, readers = named[page]
            continue
        if goes_on and not (page and whole):
            problems.append(f"{page or 'an entry with no page'} says it continues a page, and no "
                            "page is before it, so it's one of its own")
            goes_on = False
        if goes_on and audience != readers:
            problems.append(f"{page} says it continues {whole}, and the two aren't for the same "
                            "readers (audience), so it's one of its own")
            goes_on = False
        if goes_on:
            joined.append((page, whole))
        else:
            whole, readers = page or None, audience
        if page:
            named[page] = whole, readers
    return joined, problems


def expand_split_sources(contents, stems, titles=None, parts=None,
                         roles=None):
    """A declared page that the split cut into pieces stands for them:
    the entry becomes a group holding the source's own page, when it
    kept one, and its pieces nested by their headings, exactly as the
    guess arranges them. A book unpacked from a one-file EPUB declares
    that one file, and its chapters are pieces. A source whose pieces
    contents already names is left as declared, since someone arranged
    them."""
    _plain, ordered = pieces_by_source(stems, parts)
    named = declared_pages(contents)
    stand_in = {source: value for source, value in ordered.items()
                if source in named
                and not any(m[0] in named for m in value[1]
                            if m[0] != source)}
    # The page that holds what came before the first cut keeps the
    # source's name and is a piece of it like the rest.
    if not stand_in:
        return contents
    return strip_source(group_pieces(contents, stand_in, titles or {},
                                     roles))


# A page whose title names what it is, in the words books use for it,
# and the type that says so (PAGE_TYPES): a chapter's Key Terms is a
# glossary and its References a bibliography, as OpenStax titles them.
# Only names with one meaning are here. An Introduction or a Conclusion
# is as often a chapter's own section as the book's, a Part or a
# Chapter is said by the contents' groups, and none of them is guessed.
TITLE_TYPES = {
    "preface": "preface", "foreword": "foreword", "dedication": "dedication",
    "epigraph": "epigraph", "acknowledgments": "acknowledgments",
    "acknowledgements": "acknowledgments", "prologue": "prologue",
    "epilogue": "epilogue", "afterword": "afterword", "abstract": "abstract",
    "colophon": "colophon", "copyright": "copyright-page",
    "copyright page": "copyright-page", "title page": "titlepage", "glossary": "glossary",
    "key terms": "glossary", "bibliography": "bibliography",
    "references": "bibliography", "works cited": "bibliography",
    "index": "index",
}


def type_of_title(title):
    """The type a page's title names, or None: one of TITLE_TYPES, or an
    appendix by its title's first word (Appendix A Statistical Tables)."""
    words = " ".join(re.sub(r"[^\w\s-]", " ", str(title or "")).lower().split())
    if words in TITLE_TYPES:
        return TITLE_TYPES[words]
    if words == "appendix" or words.startswith("appendix "):
        return "appendix"
    return None


def typed_by_title(nodes, titles):
    """The contents with a type on each page whose title names one
    (type_of_title), its own title in the contents first and the page's
    otherwise, for a sample to suggest. A page that has a type keeps it;
    a role the type implies is dropped, since the type says it, and one
    it doesn't is kept, since then it says more."""
    out = []
    for node in nodes or []:
        if isinstance(node, dict) and "items" in node:
            node = dict(node, items=typed_by_title(node["items"], titles))
        elif isinstance(node, dict) and node.get("generate"):
            pass
        else:
            stem = node if isinstance(node, str) else str(node.get("page", ""))
            title = (node.get("title") if isinstance(node, dict) else None) \
                or titles.get(stem, "")
            kind = type_of_title(title)
            if kind and not (isinstance(node, dict) and node.get("type")):
                node = dict(node) if isinstance(node, dict) else {"page": node}
                node["type"] = kind
                if node.get("role") == PAGE_TYPES[kind][0]:
                    del node["role"]
        out.append(node)
    return out


def guess_contents(stems, back_matter=None, titles=None, parts=None,
                   roles=None):
    """Best-effort contents tree from filenames alone, each page whose
    title names what it is given that type (typed_by_title).

    parts maps a piece's stem to (source stem, part number, parent
    titles, position) when the caller has read that from the page; otherwise
    pieces are recognized by the separator in their names and ordered by
    name, which is right only by luck. Either way the pieces of a source are grouped under
    it, with the source's own page first when it has one, and the group
    then takes the source's place in whatever chapter grouping applies.

    Chapter grouping only fires when the filenames actually encode it.
    "BC-01".."BC-16" have no internal structure and stay flat; OpenStax
    names like "12-3-the-f-distribution" and "chapter-12" group.

    Detection is by shape, not by vocabulary: anything with a numeric
    chapter prefix belongs to that chapter, whatever the rest of the name
    says. Only the *order* of back matter within a chapter depends on
    knowing the names, and unrecognized ones sort last rather than
    preventing the grouping.
    """
    return typed_by_title(_guessed_order(stems, back_matter, titles, parts,
                                         roles), titles or {})


def _guessed_order(stems, back_matter=None, titles=None, parts=None,
                   roles=None):
    """guess_contents's order, before typed_by_title."""
    back_matter = back_matter or BACK_MATTER_ORDER
    titles = titles or {}
    parts = parts or {}
    roles = roles or {}          # stem -> role, for a page that was not split

    plain, ordered = pieces_by_source(stems, parts)
    if ordered:
        stems = plain + [s for s in ordered if s not in plain]
        tree = strip_source(group_pieces(
            _guessed_order(stems, back_matter, titles, None, roles), ordered,
            titles, roles))
        # A book that is one source is the source: a group for it would
        # only push every page one level down.
        if len(tree) == 1 and isinstance(tree[0], dict) \
                and len(ordered) == 1 and not [s for s in plain
                                               if s not in ordered]:
            return tree[0]["items"]
        return tree

    chapters = {}
    loose = []
    for stem in stems:
        number = chapter_of(stem)
        if number is None:
            loose.append(stem)
        else:
            chapters.setdefault(number, []).append(stem)

    # Not enough structure to be worth grouping: a plain order, with what
    # the names say is front or back matter first and last.
    grouped_pages = sum(len(v) for v in chapters.values())
    if len(chapters) < 2 or grouped_pages < max(3, len(stems) // 4):
        by_role = {"front": [], "middle": [], "back": [], "appendix": []}
        for stem in sorted(stems, key=natural_key):
            by_role[roles.get(stem) or matter_role(stem)].append(stem)
        return ([{"page": s, "role": "front"} for s in by_role["front"]]
                + by_role["middle"]
                + [{"page": s, "role": "appendix"} for s in by_role["appendix"]]
                + [{"page": s, "role": "back"} for s in by_role["back"]])

    def role_for(s):
        return roles.get(s) or matter_role(s)
    front = [s for s in loose if s.lower().startswith(FRONT_MATTER)
             or role_for(s) == "front"]
    tail = [s for s in loose
            if (s.lower().startswith(BACK_MATTER_PAGES)
                or role_for(s) == "back") and s not in front]
    middle = [s for s in loose if s not in front and s not in tail]

    tree = [{"page": s, "role": "front"} for s in sorted(front, key=natural_key)]

    for number in sorted(chapters):
        pages = sorted(chapters[number],
                       key=lambda s: within_chapter_key(s, back_matter))
        # A chapter that is one file is that file, as a book written one
        # file per chapter means it: a group of one would only push the
        # page a level down, under a heading made from the number ("Chapter
        # 1") above the page's own title.
        if len(pages) == 1:
            tree.append(pages[0])
            continue
        tree.append({"title": chapter_heading(number, pages, titles),
                     "items": pages})

    # A page with no chapter number keeps the role it was read with, an
    # appendix's among them.
    tree.extend({"page": s, "role": "appendix"} if role_for(s) == "appendix"
                else s for s in sorted(middle, key=natural_key))
    tree.extend({"page": s, "role": "back"} for s in sorted(tail, key=natural_key))
    return tree




ROLES = ("front", "main", "appendix", "back")
# Who a page or group is for, where it isn't everyone, as the cartridge's
# roles name them; a group's is its pages', a page's own replacing it.
AUDIENCES = ("learners", "instructors", "mentors")
# What a page or group can say it is (type in contents, or its heading's
# epub:type or class), as EPUB's structural semantics name it: the part of
# the book a top-level entry with no role of its own is in, and the
# DPUB-ARIA role its section carries. A type isn't inherited: a chapter
# isn't a glossary because its Key Terms page is one.
PAGE_TYPES = {
    "preface": ("front", "doc-preface"), "foreword": ("front", "doc-foreword"),
    "dedication": ("front", "doc-dedication"), "epigraph": ("front", "doc-epigraph"),
    "acknowledgments": ("front", "doc-acknowledgments"),
    "prologue": ("front", "doc-prologue"), "abstract": ("front", "doc-abstract"),
    "introduction": ("front", "doc-introduction"), "copyright-page": ("front", None),
    "titlepage": ("front", None),
    "part": ("main", "doc-part"), "chapter": ("main", "doc-chapter"),
    "conclusion": ("main", "doc-conclusion"), "epilogue": ("main", "doc-epilogue"),
    "afterword": ("back", "doc-afterword"), "appendix": ("appendix", "doc-appendix"),
    "bibliography": ("back", "doc-bibliography"), "glossary": ("back", "doc-glossary"),
    "index": ("back", "doc-index"), "colophon": ("back", "doc-colophon"),
}
# kind -> (default name, title, the page type it is); a title page and a
# verso are front matter and a colophon back matter, as an author's page
# typed titlepage, copyright-page, or colophon is (lib/colophon.py).
GENERATED = {"toc": ("toc", "Contents", None),
             "title": ("title-page", "Title Page", "titlepage"),
             "verso": ("verso", "Copyright", "copyright-page"),
             "colophon": ("colophon", "Colophon", "colophon")}


class Entry(tuple):
    """A tree record, ("group", title, children) or ("page", stem, title),
    that also carries what a plain tuple could not: its role, its
    number once numbering has run, and what generates it. Unpacking as
    kind, a, b still works everywhere."""

    def __new__(cls, record, role=None, generate=None, kind=None, audience=None,
                own_audience=None, review=False):
        self = tuple.__new__(cls, record)
        self.role = role
        self.generate = generate
        # A generated page's entry asking for the review counts.
        self.review = review
        self.type = kind
        self.number = None
        # Who it's for, as a tuple in AUDIENCES' order, or None for
        # everyone; own_audience is what its own entry says.
        self.audience = audience
        self.own_audience = own_audience
        return self


class _TooDeep(str):
    """A group nested more than three levels deep, said once for all of
    them when the walk ends (_say_too_deep): a book with a group of
    exercises in each chapter's sections has one per chapter."""


def _say_too_deep(problems):
    deep = [p for p in problems if isinstance(p, _TooDeep)]
    if not deep:
        return
    problems[:] = [p for p in problems if not isinstance(p, _TooDeep)]
    titles = list(dict.fromkeys(str(t) for t in deep))
    named = ", ".join(f"'{t}'" for t in titles[:3]) + (
        f", and {len(titles) - 3} more" if len(titles) > 3 else "")
    problems.append(
        f"group {named} nests more than three levels deep; some LMSs "
        "flatten this" if len(deep) == 1 else
        f"{len(deep)} groups nest more than three levels deep ({named}); "
        "some LMSs flatten this")


def audience_of(value):
    """An entry's audience as a tuple in AUDIENCES' order, from one name or
    a list of them; None for none given. Raises ValueError, saying why,
    for a value that isn't one (audience_problems)."""
    if value is None:
        return None
    names = [value] if isinstance(value, str) else value
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        raise ValueError(f"audience {value!r} isn't one of " + ", ".join(AUDIENCES)
                         + " or a list of them")
    wrong = [n for n in names if n not in AUDIENCES]
    if wrong:
        raise ValueError(f"audience {wrong[0]!r} isn't one of " + ", ".join(AUDIENCES))
    return tuple(a for a in AUDIENCES if a in names)


def audience_problems(nodes, where="contents"):
    """What's wrong with each audience in a contents list, a message for
    each: a run stops on any, since a page meant for instructors alone
    that a typing slip left for everyone would be shown to learners."""
    out = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        name = node.get("page") or node.get("deck") or node.get("title") \
            or node.get("generate") or "an entry"
        try:
            audience_of(node.get("audience"))
        except ValueError as error:
            out.append(f"{where}: {name}: {error}")
        if isinstance(node.get("items"), list):
            out += audience_problems(node["items"], where)
    return out


def hidden_from_learners(audience):
    """Whether an audience leaves learners out: one that names others and
    not them."""
    return bool(audience) and "learners" not in audience


def page_audiences(tree):
    """{stem: audience} for every page of a tree, None for everyone."""
    out = {}
    for entry in tree:
        if entry[0] == "group":
            out.update(page_audiences(entry[2]))
        else:
            out[entry[1]] = getattr(entry, "audience", None)
    return out


def walk_contents(nodes, available, used, problems, depth=0,
                  suffix=".html", inherited=None, inherited_audience=None, decks=None):
    """Normalize the configured tree into (kind, ...) records.

    available is the set of page stems that exist; suffix is only used to
    name a missing one in the way the caller's directory would show it,
    since the packager works from .html files and the EPUB assembler from
    the filtered .json intermediates.

    A deck entry (deck: <part>/<deck>) is the packager's, which gives
    decks, a function from what the entry says to the deck's key, or
    raising LookupError with why there's none: its record is ("deck", key,
    title), and a book's own targets, which give none, pass over it.
    """
    out = []
    for node in nodes:
        if isinstance(node, str):
            node = {"page": node}
        if not isinstance(node, dict):
            problems.append(f"contents entry is not a page or a group: {_brief(node)}")
            continue
        if "deck" in node and "items" not in node and "generate" not in node:
            if decks is None:
                continue
            try:
                key = decks(node["deck"])
            except LookupError as why:
                problems.append(f"deck listed in contents but not in the package: "
                                f"{node['deck']!r} ({why.args[0] if why.args else why})")
                continue
            if key in used:
                problems.append(f"deck listed more than once: {key}")
                continue
            used.add(key)
            try:
                own_audience = audience_of(node.get("audience"))
            except ValueError:
                own_audience = None       # audience_problems says so, and the run stops
            role = node.get("role")
            if role is not None and role not in ROLES:
                problems.append(f"role {role!r} is not one of " + ", ".join(ROLES))
                role = None
            out.append(Entry(("deck", key, node.get("title")), role=role or inherited,
                             audience=own_audience if own_audience is not None
                             else inherited_audience, own_audience=own_audience))
            continue

        role = node.get("role")
        if role is not None and role not in ROLES:
            problems.append(f"role {role!r} is not one of "
                            + ", ".join(ROLES))
            role = None
        role = role or inherited          # a page under a front group is front
        try:
            own_audience = audience_of(node.get("audience"))
        except ValueError:
            own_audience = None           # audience_problems says so, and the run stops
        audience = own_audience if own_audience is not None else inherited_audience
        kind = node.get("type")
        if kind is not None and (not isinstance(kind, str) or kind not in PAGE_TYPES):
            problems.append(f"type {kind!r} is not one of " + ", ".join(sorted(PAGE_TYPES)))
            kind = None
        if kind is not None and "generate" in node:
            problems.append(f"a generated page takes no type: {kind!r} is ignored")
            kind = None
        if "generate" in node:
            kind = str(node["generate"])
            if kind not in GENERATED:
                problems.append(f"cannot generate {kind!r}; known: "
                                + ", ".join(GENERATED))
                continue
            name = str(node.get("name") or GENERATED[kind][0])
            if name in used:
                problems.append(f"page listed more than once: {name}")
                continue
            used.add(name)
            review = node.get("review", False)
            if review not in (True, False):
                problems.append(f"review on {name} is true or false, not {review!r}")
                review = False
            elif review and kind not in ("colophon", "verso"):
                problems.append(f"review is for the page that holds the production "
                                f"statement, a colophon or a verso, not {kind}")
                review = False
            out.append(Entry(("page", name,
                              node.get("title") or GENERATED[kind][1]),
                             role=role, generate=kind, kind=GENERATED[kind][2],
                             audience=audience, own_audience=own_audience, review=review))
            continue
        if "items" in node:
            children = walk_contents(node["items"], available, used,
                                     problems, depth + 1, suffix, role, audience, decks)
            if depth >= 2:
                problems.append(_TooDeep(node.get("title", "")))
            out.append(Entry(("group", node.get("title", ""), children),
                             role=role, kind=kind, audience=audience,
                             own_audience=own_audience))
            continue

        stem = str(node.get("page", "")).strip()
        if stem.endswith(".html"):
            stem = stem[:-5]           # a config may name the file, not the stem
        if not stem:
            problems.append("contents entry has no page name")
            continue
        if node.get("continues") is True and stem not in available:
            used.add(stem)          # in the page before it (lib/joinpages.py)
            continue
        if stem not in available:
            problems.append(f"page listed in contents but not on disk: "
                            f"{stem}{suffix}")
            continue
        if stem in used:
            problems.append(f"page listed more than once: {stem}{suffix}")
            continue
        used.add(stem)
        out.append(Entry(("page", stem, node.get("title")), role=role, kind=kind,
                         audience=audience, own_audience=own_audience))
    if depth == 0:
        _say_too_deep(problems)
    return out




def role_of(entry):
    """The part of the book an entry is in: its role, its group's, or with
    neither the part its type implies (a glossary the back matter), the
    main matter otherwise. Read for top-level entries, as numbering and
    the divisions are."""
    kind = getattr(entry, "type", None)
    return getattr(entry, "role", None) or (PAGE_TYPES[kind][0] if kind in PAGE_TYPES
                                            else None) or "main"


def is_generated(entry):
    return getattr(entry, "generate", None)


def generates(tree, kind):
    """Whether the tree has a page generate: kind makes."""
    return any(is_generated(entry) == kind or (entry[0] == "group" and generates(entry[2], kind))
               for entry in tree)


def generated_kinds(tree):
    """The kinds of the pages generate: makes in the tree, as a set."""
    return {is_generated(entry) for entry in generated_entries(tree)}


def review_asked(tree):
    """The kinds of the generated pages whose entry asks for the review
    counts (review: true), as a set."""
    return {is_generated(entry) for entry in generated_entries(tree)
            if getattr(entry, "review", False)}


def generated_entries(tree):
    """Every entry in the tree that a run generates, in reading order."""
    out = []
    for entry in tree:
        if is_generated(entry):
            out.append(entry)
        elif entry[0] == "group":
            out += generated_entries(entry[2])
    return out


def before_groups(tree, kinds):
    """The tree with each page generate: makes of those kinds that opens a
    group set before the group, in its order, and out of every group it
    opens: a title page that leads a group of front matter comes before
    that group's heading, as it would listed before the group. A group
    left with nothing is left out with its heading, and any other keeps
    what it carries (its role, number, and type)."""
    out = []
    for entry in tree:
        if entry[0] == "group":
            held = before_groups(entry[2], kinds)
            first = next((n for n, child in enumerate(held)
                          if is_generated(child) not in kinds), len(held))
            out += held[:first]
            if first and first == len(held):
                continue
            kept = Entry((entry[0], entry[1], held[first:]))
            kept.__dict__.update(entry.__dict__)
            entry = kept
        out.append(entry)
    return out


def leave_out(tree, kind):
    """The tree without the pages generate: kind makes, a group's entry
    kept with what it carries (its role, number, and type)."""
    out = []
    for entry in tree:
        if is_generated(entry) == kind:
            continue
        if entry[0] == "group":
            kept = Entry((entry[0], entry[1], leave_out(entry[2], kind)))
            kept.__dict__.update(entry.__dict__)
            entry = kept
        out.append(entry)
    return out


def passage_audience(spec):
    """A passage's audience attribute (::: {audience="instructors"}), its
    readers separated by spaces or commas, as audience_of gives them.
    Raises ValueError as audience_of does, the attribute named."""
    words = [w for w in re.split(r"[\s,]+", str(spec)) if w]
    try:
        return audience_of(words or str(spec))
    except ValueError as exc:
        raise ValueError(f"a passage's {exc}") from None


def _attribute(item, key):
    attr = item.get("c", [[None, [], []]])[0]
    pairs = attr[2] if isinstance(attr, list) and len(attr) > 2 else []
    return next((v for k, v in pairs if k == key), None)


def passage_problems(node):
    """Each passage audience in a page's Pandoc JSON that isn't one, as
    passage_audience says, once each."""
    found = []

    def walk(item):
        if isinstance(item, dict):
            if item.get("t") in ("Div", "Span"):
                spec = _attribute(item, "audience")
                if spec is not None:
                    try:
                        passage_audience(spec)
                    except ValueError as exc:
                        if str(exc) not in found:
                            found.append(str(exc))
            for value in item.values():
                walk(value)
        elif isinstance(item, list):
            for value in item:
                walk(value)
    walk(node)
    return found


def joined(names):
    """Names as a phrase: "a", "a and b", "a, b, and c"."""
    names = [str(n) for n in names or ()]
    if len(names) < 3:
        return " and ".join(names)
    return ", ".join(names[:-1]) + ", and " + names[-1]


def audience_words(audience):
    """An audience as a phrase: "instructors", "learners and instructors",
    "learners, instructors, and mentors"."""
    return joined(audience)


def kept_in(audience, edition):
    """Whether an edition for edition keeps an entry for audience: one for
    everyone, or for a reader the edition is for."""
    return not audience or not edition or bool(set(audience) & set(edition))


def edition_of(tree, edition):
    """The tree an edition for an audience holds, and the entries it leaves
    out, as (tree, left): each page whose audience shares no reader with
    the edition's, and a group with them once none of its entries is
    left, the group then standing in left for its pages. Entries keep
    what they carry, their numbers too, so an edition is cut from a
    tree already numbered and each page keeps its number in every
    edition. No audience, the tree as it is."""
    if not edition:
        return tree, []
    left = []

    def walk(nodes):
        out = []
        for entry in nodes:
            if entry[0] != "group":
                if kept_in(getattr(entry, "audience", None), edition):
                    out.append(entry)
                else:
                    left.append(entry)
                continue
            mark = len(left)
            children = walk(entry[2])
            if not children and (entry[2] or not kept_in(
                    getattr(entry, "audience", None), edition)):
                del left[mark:]
                left.append(entry)
                continue
            kept = Entry((entry[0], entry[1], children))
            kept.__dict__.update(entry.__dict__)
            out.append(kept)
        return out
    return walk(tree), left


def number_value(number):
    """The count a number's last part stands for: "3" 3, "3.4" 4, "B" 2,
    "AA" 27; what a LaTeX counter holds once it has counted it."""
    last = str(number).rsplit(".", 1)[-1]
    if last.isdigit():
        return int(last)
    value = 0
    for char in last.upper():
        value = value * 26 + ord(char) - 64
    return value


def passage_wants(spec, target):
    """Whether a passage whose targets attribute is spec is kept for the
    target named, as target-blocks.lua's wanted() decides: a name keeps,
    "!name" leaves out, and a list of exclusions alone keeps the rest."""
    keep, plain = False, False
    for word in spec.split():
        if word.startswith("!"):
            if word[1:] == target:
                return False
        else:
            plain = True
            if word == target:
                keep = True
    return keep if plain else True


def links_to(node, stems, target, edition=None):
    """The pages of stems a page links to, as its Pandoc JSON has them
    (<stem>.html or <stem>.html#id), in the order its links first name
    them: a passage the target leaves out (its targets attribute), or the
    edition for edition does (its audience attribute), is passed over, as
    target-blocks.lua drops it."""
    found = []

    def walk(item):
        if isinstance(item, dict):
            kind = item.get("t")
            if kind in ("Div", "Span"):
                spec = _attribute(item, "targets")
                if spec is not None and not passage_wants(str(spec), target):
                    return
                readers = _attribute(item, "audience")
                if readers is not None and edition:
                    try:
                        if not kept_in(passage_audience(readers), edition):
                            return
                    except ValueError:
                        pass
            if kind == "Link":
                url = str(item["c"][2][0])
                stem = url.split("#", 1)[0]
                if stem.endswith(".html") and stem[:-5] in stems and stem[:-5] not in found:
                    found.append(stem[:-5])
            for value in item.values():
                walk(value)
        elif isinstance(item, list):
            for value in item:
                walk(value)
    walk(node)
    return found


def edition_notes(left, titles, name, described):
    """What the target named says it leaves out of the edition it builds
    (described, as editions.described names it; left, edition_of's): one
    line naming the pages, and where any had a number, that its numbering
    skips them, every other page keeping its own."""
    if not left:
        return []
    titles = titles or {}

    def shown(entry):
        title = entry[1] if entry[0] == "group" else (entry[2] or titles.get(entry[1]) or entry[1])
        return numbered_title(entry, title)
    named = [shown(e) for e in left]
    listed = joined(named[:5] + ([f"{len(named) - 5} more"] if len(named) > 5 else []))
    pages = len(list(flatten_pages(left)))
    out = [f"{name}: {described}, leaves out {pages} page(s) the contents give to "
           f"other readers: {listed}."]
    numbers = [e.number for e in left if getattr(e, "number", None)]
    if numbers:
        out.append(f"{name}: its numbering skips {joined(numbers)}, so every "
                   "other page keeps the number it has in the book.")
    return out


def edition_link_note(name, described, page, target_page, titles=None, readers=None):
    """The warning for a link from a page an edition keeps to one it
    leaves out: the link stays as written, and leads to no page of this
    edition. A passage for the linked page's readers (readers, its
    audience) would leave it out of every edition that leaves the page
    out."""
    titles = titles or {}
    passage = " ".join(readers) if readers else "instructors"
    return (f"{name}: {page} links to {target_page} "
            f"({titles.get(target_page) or target_page}), which {described}, leaves out, "
            "so the link leads to no page of it. A passage for that page's readers "
            f"around the link, ::: {{audience=\"{passage}\"}}, leaves it out of every "
            "edition that leaves the page out.")


def letter(n):
    """1 -> A, 26 -> Z, 27 -> AA."""
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def opener_types(tree, titles=None):
    """A group whose first page is its opening page (titled as the group
    is, which the group's heading stands for in every output) is what
    that page's declared type says, when the group says nothing itself:
    `- title: Glossary` over `- page: gloss, type: glossary`. Called where
    a tree is built, before it's numbered or assembled."""
    titles = titles or {}
    for entry in tree:
        if entry[0] != "group":
            continue
        opener_types(entry[2], titles)
        first = entry[2][0] if entry[2] else None
        if first is None or first[0] != "page" or is_generated(first) \
                or getattr(entry, "type", None) or not getattr(first, "type", None):
            continue
        if (first[2] or titles.get(first[1])) == entry[1]:
            entry.type = first.type
    return tree


def number_tree(tree, titles=None):
    """Give each entry its number, the way a printed book counts.

    Top-level groups and pages with the main role count 1, 2, 3 and
    appendices A, B; front and back matter and generated pages get none.
    Inside a numbered group its pages count N.1, N.2, except the group's
    own opening page (titled as the group is, or as the group is with its
    number before it, as the packager reads a numbered page's <title>),
    which takes the group's number. Numbers are set on the entries;
    nothing else changes."""
    titles = titles or {}
    main = appendix = 0
    for entry in tree:
        entry.number = None
        if is_generated(entry) or entry[0] == "deck" or role_of(entry) in ("front", "back"):
            continue
        if role_of(entry) == "appendix":
            appendix += 1
            entry.number = letter(appendix)
        else:
            main += 1
            entry.number = str(main)
        if entry[0] == "group":
            count = 0
            for child in entry[2]:
                child.number = None
                if child[0] != "page" or is_generated(child):
                    continue
                own = (child[2] or titles.get(child[1]))
                if count == 0 and own and own in (entry[1], f"{entry.number} {entry[1]}"):
                    child.number = entry.number      # the opening page
                    continue
                count += 1
                child.number = f"{entry.number}.{count}"
    return tree


def numbered_title(entry, title):
    """The title with its number in front, when it has one. A title that
    already starts with the number (a page's own heading, once the run
    has numbered it) is left as it is."""
    number = getattr(entry, "number", None)
    if not (number and title) or title.startswith(number + " "):
        return title
    return f"{number} {title}"


def titled_pages(tree, titles):
    """[(stem, title)]: the book's own pages in the tree, in order, each
    titled as the contents page titles it (numbered_title); a page the run
    writes (generate:) is none of them."""
    out = []
    for entry in tree:
        kind, a, b = entry
        if kind == "page":
            if not is_generated(entry):
                out.append((a, numbered_title(entry, b or titles.get(a) or a)))
        elif kind == "group":
            out += titled_pages(b, titles)
    return out


def opening_page(entry, titles):
    """The page a group's own line stands for, its first when that page is
    the group's own (its title the group's, or its number), or None."""
    kind, a, b = entry
    if kind == "group" and b and b[0][0] == "page" and not is_generated(b[0]) \
            and (b[0].number == entry.number or (b[0][2] or titles.get(b[0][1])) == a):
        return b[0][1]
    return None


def entry_language(entry, titles, languages):
    """The language an entry's title is in, of those languages gives
    ({stem: language}, the pages in another language than the listing's),
    or None: a page's; a group's, the page its line stands for
    (opening_page), else the one every page in it shares."""
    if not languages:
        return None
    kind, a, b = entry
    if kind == "page":
        return languages.get(a)
    opener = opening_page(entry, titles)
    if opener:
        return languages.get(opener)
    found = {languages.get(stem) for stem in flatten_pages(b)
             if not any(is_generated(e) and e[1] == stem for e in b)}
    return found.pop() if len(found) == 1 else None


def toc_blocks(tree, titles, link_for, languages=None, xml=False):
    """The tree as Pandoc blocks: a nested bullet list of links, one
    entry per page or group, numbered when numbering has run. link_for
    maps a page stem to the target a link should carry for the output
    being written (page.html, #page-stem, page.md); a group with no page
    of its own links to its first page. languages: {stem: language} of
    the pages in another language than the listing's, an entry's link in
    the language of its title (entry_language), lang on it, and xml:lang
    too for an EPUB's XHTML (xml)."""
    def inlines(text):
        out = []
        for index, word in enumerate(text.split()):
            if index:
                out.append({"t": "Space"})
            out.append({"t": "Str", "c": word})
        return out

    def marks(language):
        if not language:
            return []
        return [["lang", language]] + ([["xml:lang", language]] if xml else [])

    def link(text, target, language=None):
        return {"t": "Link", "c": [["", [], marks(language)], inlines(text), [target, ""]]}

    def items(nodes):
        out = []
        for entry in nodes:
            kind, a, b = entry
            language = entry_language(entry, titles, languages)
            if kind == "page":
                if is_generated(entry) and is_generated(entry) == "toc":
                    continue                 # the contents page itself
                text = numbered_title(entry, b or titles.get(a) or a)
                out.append([{"t": "Plain", "c": [link(text, link_for(a), language)]}])
            else:
                first = next((s for s in flatten_pages(b)
                              if not any(is_generated(e) and e[1] == s
                                         for e in b)), None)
                text = numbered_title(entry, a)
                head = [link(text, link_for(first), language)] if first else (
                    [{"t": "Span", "c": [["", [], marks(language)], inlines(text)]}]
                    if language else inlines(text))
                item = [{"t": "Plain", "c": head}]
                # A group's own opening page is the group line; listing it
                # again below would repeat the chapter.
                rest = b[1:] if opening_page(entry, titles) else b
                children = items(rest)
                if children:
                    item.append({"t": "BulletList", "c": children})
                out.append(item)
        return out

    return [{"t": "BulletList", "c": items(tree)}]


def flatten_pages(tree):
    for kind, a, b in tree:
        if kind == "page":
            yield a
        elif kind == "group":
            yield from flatten_pages(b)


def flatten_decks(tree):
    """The key of each deck entry in the tree, in reading order."""
    for kind, a, b in tree:
        if kind == "deck":
            yield a
        elif kind == "group":
            yield from flatten_decks(b)




def contents_from_tree(tree):
    """The YAML shape of a tree, roles and generated pages included."""
    out = []
    for entry in tree:
        kind, a, b = entry
        role = getattr(entry, "role", None)
        generate = getattr(entry, "generate", None)
        if generate:
            node = {"generate": generate}
            if a != GENERATED[generate][0]:
                node["name"] = a
            if b and b != GENERATED[generate][1]:
                node["title"] = b
        elif kind == "deck":
            node = {"deck": a, "title": b} if b else {"deck": a}
        elif kind == "group":
            node = {"title": a, "items": contents_from_tree(b)}
        elif b:
            node = {"page": a, "title": b}
        else:
            node = a
        if role and role != "main":
            if not isinstance(node, dict):
                node = {"page": node}
            node["role"] = role
        if getattr(entry, "type", None) and not generate:
            if not isinstance(node, dict):
                node = {"page": node}
            node["type"] = entry.type
        own = getattr(entry, "own_audience", None)
        if own:
            if not isinstance(node, dict):
                node = {"page": node}
            node["audience"] = own[0] if len(own) == 1 else list(own)
        out.append(node)
    return out


# What a page's head says about it, for tools that read only HTML.
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
# What a page split by split-pages.py says about where it came from.
# A piece's number among its page's, as page-part opens ("3/12"): nine
# digits at most, since Python reads no number of more than 4,300 and a
# page that gave itself a longer one ended a run in a traceback
# (measured, 2026-12-24).
PART_NUMBER = r"(\d{1,9})/"

META_RE = re.compile(r'<meta\s+name="(source-page|source-title|page-part|'
                     r'page-parent|page-position|page-role)"\s+content="([^"]*)"',
                     re.I)


def page_title(path, stem):
    """Title from the page's own <title>, falling back to the filename."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            markup = handle.read(20000)
    except OSError:
        return stem
    m = TITLE_RE.search(markup)
    if m:
        title = clean_title(m.group(1))
        if title:
            return title
    return stem_title(stem)


def page_provenance(path):
    """(source stem, part number, parent titles, position, source title)
    for a page split-pages.py wrote, from the <meta> elements it put in
    the head, or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            markup = handle.read(20000)
    except OSError:
        return None
    found, parents = {}, []
    for name, value in META_RE.findall(markup.split("</head>", 1)[0]):
        value = html_module.unescape(value)
        if name == "page-parent":
            parents.append(value)
        else:
            found[name] = value
    if not found.get("source-page"):
        return None
    m = re.match(PART_NUMBER, found.get("page-part", ""))
    return (found["source-page"], int(m.group(1)) if m else None, parents,
            found.get("page-position", ""), found.get("source-title", ""),
            found.get("page-role", ""))


def page_role(path):
    """A page's own role, from the <meta> the filter wrote when it
    promoted a heading carrying one ({.appendix})."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            markup = handle.read(20000)
    except OSError:
        return ""
    found = dict(META_RE.findall(markup.split("</head>", 1)[0]))
    return found.get("page-role", "")

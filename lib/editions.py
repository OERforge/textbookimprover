"""
editions.py -- a book's editions: the pages each is for, and the
identifier, ISBNs, and DOI it's known by.

project.editions names them, each with an audience, which pages the
book's contents give to its readers (lib/bookcontents.py's audience_of),
a title (Instructor's Edition) for its verso and title page, and its own
identifier, ISBNs, and DOI. The edition named default is the book as
published: its identifier, ISBNs, and DOI are the project's own
(project.identifier, project.isbn, project.doi), its audience learners
unless it says otherwise, and every target that names no edition builds
it. Another edition has no ISBN unless it gives one, since an ISBN names
one product, the book's DOI unless it gives one, since a DOI is a
citation's and an edition is cited as the book is unless it says
otherwise, and the book's identifier with its name after it
(org.example.econ.instructors), since only renditions of the same
content may share an EPUB's identifier and an LMS matches a cartridge's
re-import on its identifier.

A target whose files are the book's sources again (latex, markdown,
asciidoc, source) or a deck keeps every page and builds no edition.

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

import identifiers
from bookcontents import audience_of, audience_words

DEFAULT = "default"
DEFAULT_AUDIENCE = ("learners",)
# The formats a target can build an edition in: the others write the
# book's sources again, or decks.
FORMATS = ("html", "epub3", "pdf", "docx")
# An edition's name: what a target names and its identifier ends in.
NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")
ISBN_KEYS = ("epub", "pdf", "paperback", "hardcover")
KEYS = ("audience", "title", "identifier", "isbn", "doi")
DEFAULT_KEYS = ("audience", "title")
NCNAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9._-]*\Z")
TITLE_LIMIT = 200


class Edition:
    """One edition: name, audience (a tuple, or None for every page),
    title, identifier, isbn (a dict of the ISBN_KEYS given), doi, and
    whether it's the default edition."""

    def __init__(self, name, audience, title, identifier, isbn, doi):
        self.name = name
        self.audience = audience
        self.title = title
        self.identifier = identifier
        self.isbn = isbn
        self.doi = doi

    @property
    def default(self):
        return self.name == DEFAULT

    def __repr__(self):
        return f"Edition({self.name!r}, {self.audience!r})"


def _declared(project):
    value = (project or {}).get("editions")
    return value if isinstance(value, dict) else {}


def problems(project):
    """What's wrong with project.editions, each a sentence: a name that
    isn't one, a block that isn't a mapping, a key it doesn't take, an
    audience, ISBN, DOI, or identifier that isn't one, the default edition
    given numbers of its own, or two editions known by one identifier."""
    value = (project or {}).get("editions")
    if value in (None, {}):
        return []
    if not isinstance(value, dict):
        return ["project.editions is a list or a value, where it's a block of editions "
                "by name (default, instructors)"]
    out, seen = [], {}
    for name, block in value.items():
        where = f"project.editions.{name}"
        if not isinstance(name, str) or not NAME_RE.match(name):
            out.append(f"project.editions has an edition named {str(name)[:40]!r}; a name is "
                       "a lowercase letter, then lowercase letters, digits, and -, at most 40")
            continue
        if block is None:
            block = {}
        if not isinstance(block, dict):
            out.append(f"{where} is a value, where it's a block (audience, title, ...)")
            continue
        allowed = DEFAULT_KEYS if name == DEFAULT else KEYS
        for key in block:
            if key not in allowed:
                out.append(
                    f"{where}.{key} isn't a setting of an edition's"
                    + ("; the default edition's identifier, ISBNs, and DOI are the project's "
                       "own (project.identifier, project.isbn, project.doi)"
                       if name == DEFAULT and key in KEYS else
                       f"; it takes {', '.join(allowed[:-1])}, and {allowed[-1]}"))
        try:
            edition_from(project, name)
        except ValueError as exc:
            out.append(str(exc))
            continue
        made = edition_from(project, name)
        if made.identifier in seen:
            out.append(f"{where} and project.editions.{seen[made.identifier]} are both known "
                       f"by the identifier {made.identifier}, where each edition needs its own")
        seen.setdefault(made.identifier, name)
    return out


def edition_from(project, name):
    """The edition project.editions names (the default where name is
    empty), as an Edition. Raises ValueError for one it doesn't name, or
    one whose settings aren't right."""
    name = str(name or "").strip() or DEFAULT
    declared = _declared(project)
    if name != DEFAULT and name not in declared:
        names = sorted(n for n in declared if n != DEFAULT)
        raise ValueError(
            f"there's no edition named {name[:40]!r} in project.editions"
            + (f"; it names {', '.join(names)}" if names else ", which names none but the "
               "default"))
    block = declared.get(name) or {}
    block = block if isinstance(block, dict) else {}
    where = f"project.editions.{name}"
    if block.get("audience") in (None, "", []):
        audience = DEFAULT_AUDIENCE if name == DEFAULT else None
        if audience is None:
            raise ValueError(f"{where} has no audience, which an edition other than the "
                             "default needs: learners, instructors, or mentors, or a list")
    else:
        try:
            audience = audience_of(block["audience"])
        except ValueError as exc:
            raise ValueError(f"{where}.{exc}") from None
    title = block.get("title")
    if title is None:
        title = ""
    if not isinstance(title, str) or len(title) > TITLE_LIMIT or any(
            ord(c) < 32 for c in title):
        raise ValueError(f"{where}.title is a line of text of at most {TITLE_LIMIT} "
                         "characters")
    book = str((project or {}).get("identifier") or "").strip() or "book"
    if name == DEFAULT:
        return Edition(name, audience, title.strip(), book,
                       dict((project or {}).get("isbn") or {}),
                       str((project or {}).get("doi") or "").strip())
    identifier = block.get("identifier")
    identifier = f"{book}.{name}" if identifier in (None, "") else str(identifier)
    if not NCNAME_RE.match(identifier) or identifier == book:
        raise ValueError(f"{where}.identifier is {identifier[:60]!r}, which isn't one: letters, "
                         "digits, and . - _ only, starting with a letter, and not the book's")
    isbn = block.get("isbn") or {}
    if not isinstance(isbn, dict):
        raise ValueError(f"{where}.isbn is a block of ISBNs by format "
                         f"({', '.join(ISBN_KEYS)}), as project.isbn is")
    checked = {}
    for key, value in isbn.items():
        if key not in ISBN_KEYS:
            raise ValueError(f"{where}.isbn.{str(key)[:20]} isn't a format; the formats are "
                             + ", ".join(ISBN_KEYS))
        if value in (None, ""):
            continue
        try:
            checked[key] = identifiers.isbn_shown(str(value))
        except ValueError as exc:
            raise ValueError(f"{where}.isbn.{key}: {exc}") from None
    for key, value in checked.items():
        if value and identifiers.isbn(value) in {
                identifiers.isbn(str(v)) for v in ((project or {}).get("isbn") or {}).values()
                if str(v or "").strip()}:
            raise ValueError(f"{where}.isbn.{key} is one of the book's own ISBNs, where an "
                             "edition with other pages is another product, with its own")
    doi = block.get("doi")
    if doi in (None, ""):
        doi = str((project or {}).get("doi") or "").strip()
    else:
        try:
            doi = identifiers.doi(str(doi))
        except ValueError as exc:
            raise ValueError(f"{where}.doi: {exc}") from None
    return Edition(name, audience, title.strip(), identifier, checked, doi)


def for_target(project, name, fmt, slides=False):
    """The edition a target builds: the one it names, or the default.
    A target that writes the book's sources again, or a deck, builds none
    and keeps every page: None. Raises ValueError for an edition the
    project doesn't name, or one named on such a target."""
    if slides or fmt not in FORMATS:
        if str(name or "").strip():
            raise ValueError(
                f"names the edition {str(name)[:40]!r}, which a {fmt} target "
                + ("of slides can't build, a deck having no pages to leave out" if slides
                   else "can't build, its files being the book's sources again, which "
                   "would read back without the pages it left out"))
        return None
    return edition_from(project, name)


def view(project, edition):
    """The project as an edition's files describe it: its identifier,
    ISBNs, and DOI in place of the book's. The default edition's are the
    book's, so its view is the project; no edition, the project too."""
    if edition is None or edition.default:
        return project
    out = dict(project)
    out["identifier"] = edition.identifier
    out["isbn"] = dict(edition.isbn)
    out["doi"] = edition.doi
    return out


def shown(edition):
    """What a title page and a verso say of an edition, as a dict (its
    name, title, audience, and whether it's the default), or None for no
    edition. Kept apart from the project's view, which a sample of the
    settings is written from."""
    if edition is None:
        return None
    return {"name": edition.name, "title": edition.title,
            "audience": tuple(edition.audience or ()), "default": edition.default}


def isbn_note(edition, project, key, label):
    """A note for an edition other than the default with no ISBN of its own
    for a format the book has one for (key, project.isbn's; label, the
    format's name), or None: its file carries none, the book's naming the
    default edition's."""
    if edition is None or edition.default or str(edition.isbn.get(key) or "").strip():
        return None
    if not str(((project or {}).get("isbn") or {}).get(key) or "").strip():
        return None
    return (f"the edition {edition.name} has no ISBN for its {label}, so this {label} carries "
            f"none: project.isbn.{key} is the default edition's. Give it its own in "
            f"project.editions.{edition.name}.isbn.{key}.")


def described(edition):
    """An edition as the run names it: "the default edition, for learners",
    "the edition instructors, for instructors"."""
    who = audience_words(edition.audience) if edition.audience else "every reader"
    return (f"the default edition, for {who}" if edition.default
            else f"the edition {edition.name}, for {who}")

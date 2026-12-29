"""
packagedecks.py -- the decks a package holds beside a book's pages.

A package's includes may name targets made from a part of slides: a
`source` or `pptx` target, whose decks go in as their PowerPoint files, a
`pdf` target, as their PDFs, or an `html` target, as their pages. One
target for each part: a deck is one thing in a course, its file or its
page. Each deck's files go in the package under a folder named after its
part (slides/IntroToSoc-Ch01.pptx, slides/media/...), so they can't meet
the book's own, a deck's file under its name (its file's, made safe for a
link, as its page's is), and a `deck: <part>/<deck>` entry in the book's
contents places a deck; those it doesn't place follow the book in a
module of their own.

What the package takes from a target's folder is what this finds there:
a deck's name in contents is only ever looked up among the files found,
never joined to a path, and a file that's a link, or a page's reference
that leads out of its folder, isn't packaged. A target's folder is one
under output/: its name and output_dir are held to a folder's rule, as
the pages' target's are, before anything is read there.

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

import os
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET

import bags
import names
import oerconfig
import pptxparse
from bookcontents import clean_title, natural_key, page_provenance, page_title

# The file a deck target of each format writes for a deck, by its
# extension; an html target's decks are pages.
FILE_FORMATS = {"source": ".pptx", "pptx": ".pptx", "pdf": ".pdf"}
PAGE_FORMATS = ("html",)
# The most of a deck's properties (docProps/core.xml) read for its
# title: a deck's are a few kilobytes.
MOST_CORE = 1 << 20
# The package of a project of decks alone with no packaging.yaml
# (implied_includes), named as a book's cartridge is.
IMPLIED_PACKAGE = "cartridge"


# What a run reads at a part's top as a book's page, and the files a
# repository keeps about itself, which it doesn't: convert.py's
# SOURCE_EXTENSIONS and REPOSITORY_FILES, which the unit suite checks
# these against.
BOOK_SOURCES = (".docx", ".md", ".html", ".adoc", ".asciidoc")
REPOSITORY_FILES = ("readme.md", "license.md", "contributing.md", "changelog.md",
                    "code_of_conduct.md", "security.md")


def folder_is_slides(sources, conversion_path):
    """Whether a part's folder (sources) that no setting gives a kind is
    slides, as a run takes it (convert.py's main): it holds a deck at its
    top, a PowerPoint deck (deckrun.deck_sources) or one a run saves as
    PowerPoint first (decksave.other_decks), and no book's page
    (book_sources) or LaTeX book (latex_book_here). PowerPoint's lock
    files, a reference document conversion.yaml names, and any other file
    beside the decks, a README or a picture, are neither."""
    import decksave
    import latexsource
    try:
        entries = sorted(os.listdir(sources))
    except OSError:
        return False
    top = os.path.dirname(os.path.abspath(conversion_path))
    looks = {os.path.normcase(os.path.abspath(os.path.join(top, str(name))))
             for name in oerconfig.reference_docs(conversion_path)}
    decks = book = False
    for name in entries:
        path = os.path.join(sources, name)
        if not os.path.isfile(path):
            continue
        lower = name.lower()
        if lower.endswith(".pptx") and not name.startswith("~$"):
            decks = decks or os.path.normcase(os.path.abspath(path)) not in looks
        elif lower.endswith(decksave.EXTENSIONS) and not name.startswith("~$"):
            decks = True
        elif lower.endswith(BOOK_SOURCES) and lower not in REPOSITORY_FILES \
                and not name.startswith("."):
            book = True
        elif name.endswith(".tex"):
            try:
                book = book or latexsource.is_master(latexsource.read_text(path))
            except OSError:
                pass
    if not book and os.path.isfile(conversion_path):
        with open(conversion_path, encoding="utf-8", errors="replace") as fh:
            book = latexsource.names_main(fh.read())
    return decks and not book


def part_kinds(project_path, conversion_path, default_part, sources):
    """{part: kind}: those project.yaml's parts give (oerconfig.part_kinds),
    or for a project that names none, its one part's, as a run takes it:
    project.kind where project.yaml's or conversion.yaml's project block
    says it (the later winning), else slides where its folder (sources)
    is (folder_is_slides), else book."""
    kinds = oerconfig.part_kinds(project_path)
    if kinds or not default_part:
        return kinds
    kind = None
    for path in (project_path, conversion_path):
        block = oerconfig.inline_project(path)
        if isinstance(block, dict) and block.get("kind") is not None:
            kind = str(block["kind"])
    if kind is None:
        kind = "slides" if folder_is_slides(sources, conversion_path) else "book"
    return {default_part: kind}


def powerpoint_decks(sources, conversion_path):
    """Whether a part's folder holds PowerPoint decks, as a run takes it
    (convert.py's pptx_decks): a deck at its top, a lock file and a
    reference document conversion.yaml names passed over, or one a run
    saves as PowerPoint first (decksave.other_decks) where no Markdown
    file is beside it, since decks written in Markdown are read alone."""
    import decksave
    try:
        entries = os.listdir(sources)
    except OSError:
        return False
    top = os.path.dirname(os.path.abspath(conversion_path))
    looks = {os.path.normcase(os.path.abspath(os.path.join(top, str(name))))
             for name in oerconfig.reference_docs(conversion_path)}
    pptx = others = markdown = False
    for name in entries:
        path = os.path.join(sources, name)
        lower = name.lower()
        if name.startswith("~$") or not os.path.isfile(path):
            continue
        if lower.endswith(".pptx"):
            pptx = pptx or os.path.normcase(os.path.abspath(path)) not in looks
        elif lower.endswith(decksave.EXTENSIONS):
            others = True
        elif lower.endswith(".md") and lower not in REPOSITORY_FILES \
                and not name.startswith("."):
            markdown = True
    return pptx or (others and not markdown)


def run_targets(conversion_path, kinds, default_part, sources):
    """The targets a run builds, {name: block}: those conversion.yaml
    declares, or, where it declares none, the one a run implies
    (convert.py's load_targets): remediated, format source, where the
    project's part is slides of PowerPoint decks (sources(part) its
    folder), else html."""
    declared = oerconfig.declared_targets(conversion_path)
    if declared:
        return declared
    if kinds.get(default_part) == "slides" \
            and powerpoint_decks(sources(default_part), conversion_path):
        return {"remediated": {"format": "source"}}
    return {"html": {"format": "html"}}


def implied_includes(packaging_path, conversion_path, targets, kinds, default_part, sources):
    """What the package of a project of decks alone with no packaging.yaml
    includes, which a run with --zip builds as a book's cartridge is
    built with none: for each part, all of them slides, in kinds' order,
    the first of targets (run_targets) made from it that a deck goes
    into a package as (deck_targets), a source target only where its
    decks are PowerPoint, since one of decks written in Markdown copies
    the Markdown. [] where packaging.yaml is there, the project has a
    part that isn't slides, or no part has such a target."""
    if os.path.lexists(packaging_path) or not kinds \
            or any(kind != "slides" for kind in kinds.values()):
        return []
    includes = []
    for part in kinds:
        for name, block in targets.items():
            fmt = str(block.get("format") or "")
            if (str(block.get("part") or "").strip() or default_part) != part \
                    or (fmt not in FILE_FORMATS and fmt not in PAGE_FORMATS) \
                    or (fmt == "source"
                        and not powerpoint_decks(sources(part), conversion_path)):
                continue
            includes.append(name)
            break
    return includes


class Problem(Exception):
    """What stops a package that includes decks, said whole."""


class Deck:
    """One deck in a package: its key (<part>/<name>), its title, and its
    files, each (path in its target's folder, path in the package); a
    deck from an html target has pages, each (stem, title), the first
    the deck's own, and a deck from another its one file."""

    __slots__ = ("key", "part", "name", "title", "file", "pages", "files")

    def __init__(self, part, name, title):
        self.key = f"{part}/{name}"
        self.part, self.name, self.title = part, name, title
        self.file = None
        self.pages = []
        self.files = []

    def packaged(self, path):
        """Where a file of this deck's folder goes in the package."""
        return f"{self.part}/{path}"


class DeckTarget:
    """A target a package includes that's made from a part of slides."""

    __slots__ = ("name", "part", "format", "folder")

    def __init__(self, name, part, fmt, folder):
        self.name, self.part, self.format, self.folder = name, part, fmt, folder

    @property
    def as_pages(self):
        return self.format in PAGE_FORMATS


def deck_targets(declared, includes, kinds, default_part, place):
    """The targets includes names that conversion.yaml declares (declared,
    {name: block}) made from a part kinds gives as slides, one for each
    such part, in includes' order, each with its folder (place(name,
    output_dir)). Raises Problem for a part named twice, or a target of a
    format no deck goes into a package as."""
    found, by_part = [], {}
    for wanted in includes or ():
        block = declared.get(str(wanted))
        if not isinstance(block, dict):
            continue
        part = str(block.get("part") or "").strip() or default_part
        if kinds.get(part) != "slides":
            continue
        # Each becomes a folder under output/, as the pages' target's
        # does (oerconfig.pages_target), so one that climbs out of it, or
        # is a full path, is refused before anything is read there.
        output_dir = str(block.get("output_dir") or "")
        for value, what in ((str(wanted), "a target"),
                            (output_dir, f"target {wanted}'s output_dir")):
            problem = oerconfig.name_problem(value, f"conversion.yaml: {what}") \
                if value else None
            if problem:
                raise Problem(problem)
        fmt = str(block.get("format") or "")
        if fmt not in FILE_FORMATS and fmt not in PAGE_FORMATS:
            raise Problem(
                f"includes names {wanted}, a target of the slides part {part} of format {fmt}: a "
                "deck goes into a package as its PowerPoint file (a source or pptx target), "
                "its PDF (pdf), or its page (html), so include one of those.")
        if part in by_part:
            raise Problem(
                f"includes names {by_part[part]} and {wanted}, both made from the slides part "
                f"{part}: a deck is one thing in a course, its file or its page, so include "
                "one of them.")
        by_part[part] = str(wanted)
        found.append(DeckTarget(str(wanted), part, fmt, place(str(wanted), output_dir or None)))
    return found


def _plain_file(folder, name):
    """Whether name in folder is a file of its own: not a link, and in the
    folder once its links are followed."""
    path = os.path.join(folder, name)
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    real = os.path.realpath(path)
    return os.path.dirname(real) == os.path.realpath(folder)


def core_title(path):
    """The title in a PowerPoint file's properties, or "": read from the
    package's own copy, its properties' size bounded and a document type
    refused, as an untrusted deck's are. The part is read as text first,
    as the copy's title was written (pptxparse.part_text,
    pptxremediate.set_core_title), so a part in UTF-16, which OPC allows,
    can't hide its document type from the check."""
    try:
        with zipfile.ZipFile(path) as zf:
            info = None
            for each in zf.infolist():
                if each.filename == "docProps/core.xml":
                    info = each
                    break
            if info is None or info.file_size > MOST_CORE:
                return ""
            data = bags.read_member(zf, info)
    except (KeyError, *bags.UNREAD_ZIP):
        return ""
    try:
        text, _ = pptxparse.part_text(data)
    except (UnicodeDecodeError, ValueError):
        return ""
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return ""
    # Read as text, so its declaration of an encoding is no longer so.
    head = re.match(r"\s*<\?xml[^>]*\?>", text)
    try:
        root = ET.fromstring(text[head.end():] if head else text)
    except ET.ParseError:
        return ""
    for element in root:
        if element.tag == "{http://purl.org/dc/elements/1.1/}title":
            return clean_title(element.text or "")
    return ""


def decks_in(target):
    """{key: Deck} for each deck in a target's folder, its name its page
    name (names.safe_stem of its file's), in name order. Raises Problem
    where the folder isn't there or holds no deck, or two files are one
    name."""
    folder = target.folder
    if not os.path.isdir(folder) or os.path.islink(folder):
        raise Problem(f"includes names {target.name}, a target of the slides part {target.part}, "
                      f"which hasn't been built: output/{os.path.basename(folder)}/ isn't "
                      "there. A run with no --part builds every part.")
    entries = sorted(os.listdir(folder), key=natural_key)
    found = {}
    if not target.as_pages:
        extension = FILE_FORMATS[target.format]
        for entry in entries:
            if not entry.lower().endswith(extension) or not _plain_file(folder, entry):
                continue
            name = names.safe_stem(entry[:-len(extension)])
            title = core_title(os.path.join(folder, entry)) if extension == ".pptx" else ""
            deck = Deck(target.part, name, title or name)
            if deck.key in found:
                raise Problem(f"{target.name} holds {found[deck.key].file} and {entry}, which "
                              f"are one deck's name, {name}: rename one of the decks.")
            deck.file = entry
            # In the package under its name, which is safe for a link
            # whatever the file's own holds.
            deck.files = [(entry, deck.packaged(name + extension))]
            found[deck.key] = deck
        if not found:
            held = [e for e in entries if e.lower().endswith(".md")]
            raise Problem(
                f"includes names {target.name}, a target of the slides part {target.part}, whose "
                f"folder holds no {extension} file"
                + (": a source target of decks written in Markdown copies the Markdown, "
                   "which isn't a deck to a course, so include the decks' pptx, pdf, or "
                   "html target." if held else "."))
        return found
    pieces = {}
    for entry in entries:
        if not entry.endswith(".html") or not _plain_file(folder, entry):
            continue
        stem = entry[:-5]
        origin = page_provenance(os.path.join(folder, entry))
        source = origin[0] if origin else stem
        order = (0 if stem == source else 1, (origin[1] if origin and origin[1] is not None
                                              else 0), natural_key(stem))
        pieces.setdefault(source, []).append((order, stem, origin))
    for source in sorted(pieces, key=natural_key):
        ordered = [(stem, origin) for _, stem, origin in sorted(pieces[source])]
        own = next((stem for stem, _ in ordered if stem == source), None)
        title = (page_title(os.path.join(folder, own + ".html"), own) if own else "") \
            or next((origin[4] for _, origin in ordered if origin and origin[4]), "") \
            or source
        deck = Deck(target.part, source, title)
        deck.pages = [(stem, page_title(os.path.join(folder, stem + ".html"), stem))
                      for stem, _ in ordered]
        found[deck.key] = deck
    if not found:
        raise Problem(f"includes names {target.name}, a target of the slides part {target.part}, "
                      "whose folder holds no page.")
    return found


def lookup(decks):
    """A function from what a deck: entry says to its deck's key in decks
    ({key: Deck}), for bookcontents.walk_contents: <part>/<deck>, the deck by its file's
    name or its page's (names.safe_stem), with or without its extension;
    the deck's name alone where one part's decks are in the package.
    Raises LookupError, saying why, for any other."""
    parts = sorted({deck.part for deck in decks.values()})

    def find(value):
        text = str(value or "").strip()
        part, _, name = text.rpartition("/")
        if not part:
            if len(parts) != 1:
                raise LookupError("give it as <part>/<deck>, the package holding the decks "
                                  "of " + ", ".join(parts))
            part = parts[0]
        if part not in parts:
            raise LookupError(f"the package holds no target of a part {part}")
        stem = re.sub(r"\.(pptx|pdf|html|md)$", "", name, flags=re.I)
        key = f"{part}/{names.safe_stem(stem)}" if stem else ""
        if key not in decks:
            raise LookupError(f"the package's target of the part {part} holds no deck "
                              f"{stem or name!r}")
        return key
    return find


def within(ref, folder):
    """ref, a page's local reference or a setting's file, as a path in
    folder, the one its pages are in, written the short way
    (./media//a.png is media/a.png); or None where it leads out: a full
    path or a drive's, one with .. past the folder's top, one with a
    backslash, which some systems part folders with, or one a link leads
    out by. What a package holds is what's in that folder: a page's
    ../notes.txt was put in the cartridge, under a name with .. in it,
    whatever file it named (measured, 2026-12-29)."""
    clean = posixpath.normpath(ref)
    if ref.startswith("/") or "\\" in ref or re.match(r"^[A-Za-z]:", ref) \
            or clean == ".." or clean.startswith("../"):
        return None
    path, real = os.path.join(folder, *clean.split("/")), os.path.realpath(folder)
    if os.path.lexists(path) and not os.path.realpath(path).startswith(real + os.sep):
        return None
    return clean


def page_files(deck, folder, references, target_pages):
    """For a deck of pages: {stem: [(path in its folder, path in the
    package)]} of the files each page refers to, and the references that
    can't be packaged, as (stem, reference): one that isn't a file in the
    folder, or leads out of it. references(path, folder) lists a page's
    local references, as the packager reads a book's (page_references),
    and within says which lead out of the folder;
    a link to a page of the folder (target_pages, every deck's) is that
    page's own resource, not a file of this one's."""
    out, missing = {}, []
    for stem, _ in deck.pages:
        refs = []
        for ref in references(os.path.join(folder, stem + ".html"), folder):
            clean = within(ref, folder)
            if clean is None:
                missing.append((stem, ref))
                continue
            if clean.endswith(".html") and "/" not in clean and clean[:-5] in target_pages:
                continue
            path = os.path.join(folder, *clean.split("/"))
            if os.path.islink(path) or not os.path.isfile(path):
                missing.append((stem, ref))
                continue
            refs.append((clean, deck.packaged(clean)))
        out[stem] = refs
    return out, missing


def module_title(project, part):
    """The title of the module holding a part's decks that contents
    doesn't place: the part's own (project.parts.<part>.title), or its
    name as a title."""
    block = ((project or {}).get("parts") or {}).get(part)
    title = str(block.get("title") or "").strip() if isinstance(block, dict) else ""
    return title or part.replace("-", " ").replace("_", " ").capitalize()

#!/usr/bin/env python3
"""
build-cartridge.py -- build an IMS Common Cartridge manifest (and
optionally the .imscc archive) from a project's HTML pages.

    build-cartridge.py                     # write imsmanifest.xml
    build-cartridge.py --check             # validate, write nothing
    build-cartridge.py --zip               # also build the archive
    build-cartridge.py --init              # write packaging-sample.yaml and stop
    build-cartridge.py --include-all-html  # adopt unlisted pages

This script is read-only with respect to page content: it never edits an
HTML file, an image, or anything under a media directory. It writes only
the manifest, the file list, the samples, and the archive. That is
what makes it safe to run repeatedly. It reads the pages of a project's
html target, in an output/ a run made.

Configuration lives in packaging.yaml, with the book's own details in
project.yaml. Everything that can be derived
is derived: page titles come from each page's <title>, and the files a
page needs come from the src and href attributes it actually uses.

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

import argparse
import hashlib
import html as html_module
import json
import os
import re
import sys
import zipfile
from datetime import date, datetime, timezone
from urllib.parse import quote, unquote

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is required.  Install it with:\n"
             "    sudo apt install python3-yaml\n"
             "  or: pip3 install pyyaml")

CONFIG_NAME = "packaging.yaml"
PROJECT_NAME = "project.yaml"
SAMPLE_NAME = "packaging-sample.yaml"
# The book's own details -- its name, language, and contents -- written for
# a person to finish and rename to project.yaml, which both halves read.
PROJECT_SAMPLE_NAME = "project-sample.yaml"
LEGACY_NAME = "imsmanifest.yaml"

# The configuration library lives beside bin/. Found by path rather than
# installed, so the project stays clone-and-run.
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
try:
    import oerconfig
except ImportError:
    oerconfig = None
# The contents tree and the filename guess live in the library because the
# EPUB assembler builds its table of contents from the same declaration.
from bookcontents import (  # noqa: E402
    natural_key, chapter_of, within_chapter_key, unrecognized_roles,
    guess_contents, walk_contents, flatten_pages, flatten_decks, contents_from_tree,
    is_generated, generated_kinds,
    leave_out, generated_entries, audience_problems, page_audiences, hidden_from_learners,
    edition_of, audience_words, declared_pages, joined_pages,
    expand_split_sources, page_title, page_provenance, page_role,
    typed_by_title, TITLE_RE, META_RE,
    stem_title, slugify, clean_title, number_tree, numbered_title, opener_types,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import archivedates  # noqa: E402
import education  # noqa: E402
import licenses  # noqa: E402
import lineage  # noqa: E402
import packagedecks  # noqa: E402
import people  # noqa: E402
import projectpaths  # noqa: E402
import tiversion  # noqa: E402
import stamps  # noqa: E402
import editions  # noqa: E402
import texreads  # noqa: E402

P = projectpaths.of
try:
    import importlib
    validate_manifest = importlib.import_module("validate-manifest")
except ImportError:
    validate_manifest = None
FILE_LIST_NAME = "cartridge-files.txt"

CRLF = "\r\n"

# src/href values that are not local files, a scheme in any case
# ("Http://", as a source typed it) compared lowercased.
EXTERNAL = ("http://", "https://", "//", "data:", "mailto:", "tel:", "#",
            "javascript:")

# Inside a tag only: a page may write <img src="/logo.png"> as text, in
# code, where it's escaped as &lt;img and names nothing. Every reference
# a tag holds counts, not just the first.
TAG_RE = re.compile(r'<[a-zA-Z][^<>]*>')
_ATTR_RE = re.compile(r'\b(?:src|href|poster)\s*=\s*"([^"]+)"', re.I)


class _References:
    """SRC_RE's interface, over the references tags hold."""
    def findall(self, text):
        return [m for tag in TAG_RE.findall(text)
                for m in _ATTR_RE.findall(tag)]

    def finditer(self, text):
        for tag in TAG_RE.finditer(text):
            yield from _ATTR_RE.finditer(text, tag.start(), tag.end())


SRC_RE = _References()
REQUIRED = ["identifier", "title"]

# Outline entries that name no page of their own.
TOC_SKIP = {"contents", "table-of-contents", "chapter-objectives",
            "learning-objectives", "about-openstax"}


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def href_of(path):
    """A file path as a manifest href: percent-encoded, then XML-escaped.
    A raw space in an href is not a valid URI reference."""
    return xml_escape(quote(path, safe="/"))


def ncname(text):
    """An identifier IMS types as xs:ID: letters, digits, . - _ only, so
    a page stem with a space or anything else in it is still a name."""
    out = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-")
    return out if out and out[0].isalpha() else "p-" + out


def xml_escape(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))


def page_references(path, base_dir):
    """Local files a page refers to, in document order, deduplicated."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        markup = handle.read()

    found, seen = [], set()
    for raw in SRC_RE.findall(markup):
        ref = html_module.unescape(raw).strip()
        if not ref or ref.lower().startswith(EXTERNAL):
            continue
        # A file name with a space is written %20 in a page, as a link
        # must be; what is on disk, and what goes in the archive, has the
        # space. The manifest encodes it again on the way out (href_of).
        ref = unquote(ref.split("#", 1)[0].split("?", 1)[0])
        if not ref or ref in seen:
            continue
        seen.add(ref)
        found.append(ref)
    return found


# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------

def pdf_outline(path):
    """(depth, title) for each bookmark of a PDF, in order."""
    try:
        from pypdf import PdfReader
    except ImportError:
        sys.exit(projectpaths.lines("Reading a PDF outline needs pypdf. Install it with:",
                                    "    sudo apt install python3-pypdf",
                                    "or, on Ubuntu 22.04, pip3 install --user pypdf"))

    try:
        outline = PdfReader(path).outline
    except Exception as exc:        # pypdf raises what it likes at a damaged PDF
        sys.exit(f"{path} can't be read as a PDF ({exc or type(exc).__name__}).")
    if not outline:
        sys.exit(f"{path} has no bookmarks, so there is no outline to read.")

    entries = []

    def walk(node, depth):
        for item in node:
            if isinstance(item, list):
                walk(item, depth + 1)
            else:
                entries.append((depth, clean_title(str(item.title))))

    walk(outline, 0)
    return entries


def epub_outline(path):
    """(depth, title) for each entry of an EPUB's table of contents: the
    navigation document's toc, or toc.ncx for an EPUB 2. Read by
    lib/epubsource.py, which unpack-epub.py uses too, so the two can't
    disagree about a book's outline."""
    import bags
    import epubsource
    try:
        outline = epubsource.Package(path).outline()
    except bags.Unread as why:
        sys.exit(f"{path} can't be read as an EPUB: {why}.")
    entries = [(depth, clean_title(title)) for depth, title, _target, _fragment in outline]
    if not entries:
        sys.exit(f"{path} has no table of contents to read: no toc nav in "
                 "its navigation document, and no toc.ncx.")
    return entries


def contents_from_outline(path, stems, titles, parts=None):
    """Build a contents tree from a book's own table of contents.

    The outline of a textbook PDF, or the navigation document of its
    EPUB, is its table of contents in the order the book actually uses
    -- which no filename heuristic can match. Pages are found by deriving
    a filename from each heading, so this works for any book whose files
    are named after its headings rather than only for ones whose section
    names are known in advance. OpenStax publishes both, and the EPUB
    needs nothing installed.

    Returns (tree, placed, unmapped). Anything the outline does not cover
    is left for the caller to append as usual.
    """
    if path.lower().endswith(".epub"):
        entries = epub_outline(path)
    else:
        entries = pdf_outline(path)
    parts = parts or {}
    # An entry with no text names nothing; one holding a page's worth of
    # text is a broken navigation document, and is reported rather than
    # matched against every title in the book.
    kept = []
    for depth, title in entries:
        if not title.strip():
            continue
        if len(title) > 200:
            print(f"WARNING: an outline entry is {len(title)} characters "
                  f"long, which is not a heading: {title[:60]!r}...; "
                  "skipped.", file=sys.stderr)
            continue
        kept.append((depth, title))
    entries = kept

    available = set(stems)
    placed, unmapped = set(), []

    # A page is also found by its own title, normalized the way a heading
    # is, so files named BC-01 or cut from a chapter by split_level match
    # the entries that name them. A title two pages share is settled by
    # provenance -- the page from the source the rest of this group came
    # from -- and failing that by reading order, since the outline is in
    # reading order too.
    by_title = {}
    for stem in stems:
        by_title.setdefault(slugify(titles.get(stem, "")), []).append(stem)

    def source_of(stem):
        origin = parts.get(stem)
        return origin[0] if origin else stem

    def order_of(stem):
        origin = parts.get(stem)
        return (natural_key(source_of(stem)),
                origin[1] if origin and origin[1] is not None else 0,
                natural_key(stem))

    group_source = [None]           # the source this top-level entry uses

    def take(*candidates):
        for name in candidates:
            if name and name in available and name not in placed:
                placed.add(name)
                return name
        return None

    def take_title(title):
        hits = [s for s in by_title.get(slugify(title), [])
                if s in available and s not in placed]
        if not hits:
            return None
        if len(hits) > 1 and group_source[0]:
            same = [s for s in hits if source_of(s) == group_source[0]]
            hits = same or hits
        hit = min(hits, key=order_of)
        placed.add(hit)
        if group_source[0] is None:
            group_source[0] = source_of(hit)
        return hit

    def by_prefix(prefix):
        hits = sorted(p for p in available
                      if p.startswith(prefix) and p not in placed)
        if len(hits) == 1:
            placed.add(hits[0])
            return hits[0]
        return None

    def resolve_child(title, chapter):
        slug = slugify(title)
        if slug in TOC_SKIP:
            return None

        # "12.3 The F Distribution and the F-Ratio"
        m = re.match(r"^(\d+)\.(\d+)\b", title)
        if m:
            return by_prefix(f"{m.group(1)}-{m.group(2)}-")

        if chapter is not None:
            # "Introduction" and "Introduction to Demand and Supply" are
            # the same section under two naming conventions.
            if slug == "introduction" or slug.startswith("introduction-to"):
                return (take(f"{chapter}-{slug}", f"{chapter}-introduction")
                        or by_prefix(f"{chapter}-introduction"))
            found = take(f"{chapter}-{slug}")
            if found:
                return found

        return take(slug) or take_title(title)

    tree, i = [], 0
    while i < len(entries):
        depth, title = entries[i]
        i += 1
        if depth != 0:
            continue
        if slugify(title) in TOC_SKIP:
            while i < len(entries) and entries[i][0] > 0:
                i += 1
            continue

        chapter = None
        m = re.match(r"^Chapter\s+(\d+)\b", title)
        if m:
            chapter = m.group(1)

        letter = re.match(r"^Appendix\s+([A-Za-z])\b", title)

        # A top-level entry that is itself a page -- Preface, References,
        # Index, an appendix -- takes the page and its children are
        # sections within it, not separate pages.
        own = None
        group_source[0] = None
        if chapter is None:
            own = take(slugify(title)) or take_title(title)
            if own:
                group_source[0] = source_of(own)
            if own is None and letter:
                own = by_prefix(letter.group(1).lower() + "-")

        # A top-level entry that is itself a page -- Preface, References,
        # an appendix -- takes the page, and its children are headings
        # within it unless they are pages too: a chapter cut into pages
        # by split_level has its own page first and its sections after.
        items = [own] if own else []
        children_unmapped = []
        while i < len(entries) and entries[i][0] > 0:
            child = resolve_child(entries[i][1], chapter)
            if child:
                items.append(child)
            elif slugify(entries[i][1]) not in TOC_SKIP:
                children_unmapped.append(entries[i][1])
            i += 1

        if own and len(items) == 1:
            tree.append(own)            # its children are headings within it
        elif items:
            tree.append({"title": title, "items": items})
            unmapped.extend(children_unmapped)
        else:
            unmapped.extend(children_unmapped)
            if chapter is not None:
                unmapped.append(title)

    return tree, placed, unmapped


def default_config(stems, identifier="course", title="Course"):
    return {
        "manifest": {
            "identifier": identifier,
            "title": title,
            "description": f"{title} converted for import as a Common Cartridge.",
            "keywords": [],
            "version": "1.0",
            "language": "en",
            "cartridge": f"{identifier}.imscc",
        },
        "contents": guess_contents(stems),
    }


# --------------------------------------------------------------------------
# configuration
#
# Everything below the adapter still works from a flat dictionary shaped
# like the v0.1 config, because that is what a thousand lines of manifest
# building already expects. What changed is where that dictionary comes
# from: the library resolves the cascade against a schema, and the
# adapter projects the result back into the old shape. Reading, writing,
# validating, and documenting the settings now all derive from one
# declaration, which is what stops the sample writer from quietly
# dropping keys the reader accepts.
# --------------------------------------------------------------------------

def _schema_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _lib_dir():
    return os.path.join(os.path.dirname(_schema_dir()), "lib")


def load_schemas():
    """The packaging schema and the shared project schema."""
    if oerconfig is None:
        sys.exit("Cannot find the configuration library. It should be in a "
                 "lib/ directory beside bin/.")
    return (oerconfig.load_schema(
                os.path.join(_schema_dir(), "schema-packaging.yaml")),
            oerconfig.load_schema(
                os.path.join(_lib_dir(), "schema-project.yaml")))


def config_documents(base, config_path):
    """The configuration files to read, in increasing precedence.

    A project file is optional: both halves carry a project block inline
    so that a directory holding only one of them still stands alone.
    """
    documents = []
    packaging_schema, project_schema = load_schemas()
    try:
        project_path = P(base).project_file()
        if os.path.isfile(project_path):
            documents.append(
                oerconfig.load_document(project_path, project_schema))
        if os.path.isfile(config_path):
            documents.append(
                oerconfig.load_document(config_path, packaging_schema))
    except oerconfig.ConfigError as exc:
        sys.exit(str(exc))
    return documents


def choose_target(documents, requested):
    """Which package to build.

    With one package defined there is nothing to choose. With several,
    naming one is required rather than guessed, because building the
    wrong archive silently is worse than stopping.
    """
    names = oerconfig.target_names(documents)
    if requested:
        return requested
    if len(names) == 1:
        return names[0]
    if not names:
        return None
    sys.exit("This configuration defines several packages (" +
             ", ".join(names) + "). Choose one with --package.")


# What each package format's archive is called. The configuration library
# fills an unset filename with the target's own name and stops there,
# because it has no business knowing that a Common Cartridge is a .imscc.
# Supplying the extension is this tool's job.
FORMAT_EXTENSIONS = {
    "common-cartridge": ".imscc",
    "zip": ".zip",
}


def archive_name(settings, project, target):
    """The file to write.

    Derived from the book's identifier rather than from the package's
    name, which is what v0.1 did and is the more useful of the two: a
    directory usually holds one book and several ways of packaging it, so
    the identifier is the part worth seeing in the filename. Two packages
    of the same format would collide, and that is reported rather than
    worked around with a naming convention nobody asked for.
    """
    extension = FORMAT_EXTENSIONS.get(settings.get("format"), ".zip")
    name = settings.get("filename") or project.get("identifier") or target
    # Not os.path.splitext: a reverse-DNS identifier such as
    # org.example.dept.course-2e has a dot in it, and splitext would read
    # ".course-2e" as an extension and leave the archive without one.
    # Only an extension this tool actually writes counts as one.
    if any(name.lower().endswith(known)
           for known in FORMAT_EXTENSIONS.values()):
        return name
    return name + extension


def book_keywords(project, settings):
    """The cartridge's keywords: project.keywords, or packaging.yaml's
    where the project has none, as a package's were before."""
    own = [str(k) for k in project.get("keywords") or [] if str(k).strip()]
    return own or [str(k) for k in settings.get("keywords") or [] if str(k).strip()]


def keyword_note(project, settings):
    """The warning for a package's keywords that the project's don't
    replace: where they belong now."""
    if settings.get("keywords") and not project.get("keywords"):
        return ("packaging.yaml's keywords are the cartridge's, as before; they're the "
                "book's now, project.keywords, which the EPUB and the PDF take too: move "
                "them there.")
    return None


def book_version(project, settings):
    """The cartridge's version: project.version, or packaging.yaml's where
    the project has none, as a package's was before, or 1.0."""
    return (str(project.get("version") or "").strip()
            or str(settings.get("version") or "").strip() or "1.0")


def version_note(project, settings):
    """The warning for a package's version: where it belongs now, or that
    the project's replaces it."""
    own = str(project.get("version") or "").strip()
    packaged = str(settings.get("version") or "").strip()
    if packaged and not own:
        return ("packaging.yaml's version is the cartridge's, as before; it's the book's "
                "now, project.version, which the colophon takes too: move it there.")
    if packaged and own and packaged != own:
        return (f"packaging.yaml's version, {packaged}, isn't used: the cartridge takes the "
                f"book's, project.version, {own}. Take it out of packaging.yaml.")
    return None


def cartridge_edition(resolved, name, found):
    """The edition a cartridge is (lib/editions.py), the one the html
    target whose pages it holds builds, as (edition, problem): None where
    the pages aren't a target's; a problem where the target names one the
    project doesn't give, or the project's editions aren't right, for the
    build to stop on. resolved's project becomes the edition's view of the
    book, so the manifest, the file's name, and the DOI are the edition's,
    and an LMS that holds the default edition's cartridge doesn't take
    another edition's for a re-import of it."""
    if not found:
        return None, None
    wrong = editions.problems(resolved.project)
    if wrong:
        return None, "; ".join(wrong[:3])
    try:
        edition = editions.for_target(resolved.project, name, "html")
    except ValueError as exc:
        return None, f"target {found[0]}: {exc}"
    resolved.project = editions.view(resolved.project, edition)
    return edition, None


def legacy_view(resolved, target):
    """Project the resolved configuration into the v0.1 shape.

    A translation layer rather than a rewrite. The manifest building below
    reads config["manifest"]["language"] in a dozen places, and changing
    all of them would be a large edit with nothing to show for it.
    """
    project, settings = resolved.project, resolved.settings
    return {
        "numbering": bool(project["numbering"]),
        "manifest": {
            "identifier": project["identifier"],
            "title": project["title"],
            "description": project["description"],
            "language": project["language"],
            "version": book_version(project, settings),
            "modified": settings["modified"],
            # The project's keywords, or where it has none a package's
            # own, as they were before the project took them (book_keywords).
            "keywords": book_keywords(project, settings),
            "cartridge": archive_name(settings, project, target),
        },
        "contents": project["contents"],
        "common_files": list(settings["common_files"]),
        "grouping": dict(settings["grouping"]),
        "organization": dict(settings.get("organization") or {}),
        "project": dict(project),
        "content_prefix": content_prefix(project,
                                         settings.get("paths") or {}),
    }


def sample_inputs(resolved, documents, target, contents, includes=("html",)):
    """What dump_sample needs: the resolved config with the contents this
    run worked out, and the target blocks to write back: where the file
    declares none, the cartridge a run implies, of includes' targets.

    guess_contents produces an ordering from the filenames when the config
    has none, and putting it in the sample is the whole point of writing
    one -- a user who accepts the guess can adopt it by renaming a file
    rather than by typing out a hundred pages.
    """
    settled = oerconfig.Resolved(dict(resolved.project),
                                 dict(resolved.settings),
                                 resolved.target, resolved.warnings)
    settled.project["contents"] = contents
    targets = {}
    for doc in documents:
        for name, block in doc.targets.items():
            targets[name] = block or {}
    if not targets:
        targets[target or "cartridge"] = {"format": "common-cartridge",
                                          "includes": list(includes)}
    return settled, targets


def dump_sample(config, path, notes, unknown_roles=None,
                schema=None, project_schema=None, resolved=None,
                targets=None, include_project=True):
    """Write a complete sample configuration.

    Complete is the point, and it is why this goes through the schema
    rather than building YAML by hand. The v0.1 version emitted a list of
    keys someone had remembered to add, and that list was missing three of
    them -- captions, grouping, and manifest.modified -- so a run that hit
    any error wrote a "complete" sample without them and told the user to
    rename it over their real config. Deriving the file from the same
    declaration the reader uses removes the possibility rather than
    patching the instance; tests/run-roundtrip-test.py asserts it.
    """
    extra = list(notes)
    if unknown_roles:
        extra.append("These page roles are not in the back-matter order: "
                     + ", ".join(sorted(unknown_roles)) + ". They sort last "
                     "until they are listed under grouping.back_matter.")
    oerconfig.write_config(schema, project_schema, resolved, targets or {},
                           path, notes=extra, include_project=include_project)


def project_sample(project_schema, settled, documents, hint, contents_declared,
                   toc, path, notes):
    """Write project-sample.yaml: the project as settled, contents included,
    and for what no file declares, what convert.py read about the book
    (hint: a master file's title, authors, language, and order, or
    conversion.yaml's project: block), since that is the book's own word on
    it where a guess is only a guess. Returns what the hint gave."""
    values, extra, used = oerconfig.project_sample_values(
        settled.project, oerconfig.declared_project(documents), hint,
        settled.project.get("contents"), not contents_declared and not toc,
        notes)
    oerconfig.write_project(project_schema, values, path, notes=extra)
    return used


def inline_sample_block(inline, contents, hint, contents_declared, toc):
    """The project: block a packaging-sample.yaml carries for a book named
    in packaging.yaml: the block as the file has it, with the contents the
    run worked out (a master's order, when the hint has one and nothing
    else orders the book) when the file declares none."""
    block = dict(inline)
    if not contents_declared:
        block["contents"] = hint["contents"] if hint.get("contents") and not toc \
            else contents
    return block


def sample_commands(base, pages_dir):
    """The commands that write the packaging and conversion samples, for a
    run that wrote only the project's: each program by its path from
    TextbookImprover's folder, as other messages name a tool, and not by
    its whole path, which tells whoever reads a run's output where
    TextbookImprover is installed."""
    where = os.path.relpath(P(base).top())
    return [
        f"  python3 bin/build-cartridge.py -d {where} --init"
        f"    writes {SAMPLE_NAME}",
        f"  python3 bin/read-conversion-config.py -d {where} --init"
        "    writes conversion-sample.yaml",
    ]


def reads_back(text):
    """Whether YAML reads text, written bare, as that text: a chapter
    titled 1984, or Yes, it doesn't."""
    try:
        return yaml.safe_load(text) == text
    except (yaml.YAMLError, ValueError):
        return False


def yaml_scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if text == "":
        return '""'
    if re.search(r'[:#\n"\'{}\[\]&*!|>%@`]', text) or text != text.strip() \
            or not reads_back(text):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def render_contents(nodes, depth):
    pad = "  " * depth
    lines = []
    for node in nodes:
        if isinstance(node, str):
            lines.append(f"{pad}  - {yaml_scalar(node)}")
        elif "items" in node:
            lines.append(f"{pad}  - title: {yaml_scalar(node.get('title', ''))}")
            lines.append(f"{pad}    items:")
            lines += render_contents(node["items"], depth + 2)
        elif "deck" in node:
            lines.append(f"{pad}  - deck: {yaml_scalar(node['deck'])}")
            if node.get("title"):
                lines.append(f"{pad}    title: {yaml_scalar(node['title'])}")
        else:
            lines.append(f"{pad}  - page: {yaml_scalar(node.get('page', ''))}")
            if node.get("title"):
                lines.append(f"{pad}    title: {yaml_scalar(node['title'])}")
    return lines


# --------------------------------------------------------------------------
# contents tree
# --------------------------------------------------------------------------

def chapter_groups(tree, found=None):
    """Map chapter number -> the group node that holds it.

    A group represents a chapter when the pages directly inside it all
    belong to the same one. That is how an already-sorted chapter is
    recognized on a later run, so newly converted pages join it instead of
    starting a second group with the same heading.
    """
    if found is None:
        found = {}
    for kind, a, b in tree:
        if kind != "group":
            continue
        numbers = {chapter_of(stem) for k, stem, _ in b if k == "page"}
        numbers.discard(None)
        if len(numbers) == 1:
            found.setdefault(numbers.pop(), b)
        chapter_groups(b, found)
    return found


def find_group(tree, title, depth=0):
    """Locate a group by its title. Returns (children, depth) or None."""
    for kind, a, b in tree:
        if kind != "group":
            continue
        if a == title:
            return b, depth
        found = find_group(b, title, depth + 1)
        if found:
            return found
    return None


def append_destination(tree, requested):
    """Where newly appended pages should go.

    Named explicitly by grouping.append_to when set. Otherwise, a contents
    tree that is a single group and nothing else is a book container -- the
    shape you get when everything lives under one module -- so append
    inside it rather than beside it. Anything else appends at the top.
    """
    if requested:
        found = find_group(tree, requested)
        if found:
            return found[0], found[1], requested
        return tree, -1, None            # named group not found; report it

    if len(tree) == 1 and tree[0][0] == "group":
        return tree[0][2], 0, tree[0][1]
    return tree, -1, None


# --------------------------------------------------------------------------
# manifest
# --------------------------------------------------------------------------

MANIFEST_HEAD = """<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{identifier}"
  xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"
  xmlns:lom="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/resource"
  xmlns:lomimscc="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1 http://www.imsglobal.org/profile/cc/ccv1p1/ccv1p1_imscp_v1p2_v1p0.xsd http://ltsc.ieee.org/xsd/imsccv1p1/LOM/resource http://www.imsglobal.org/profile/cc/ccv1p1/LOM/ccv1p1_lomresource_v1p0.xsd http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest http://www.imsglobal.org/profile/cc/ccv1p1/LOM/ccv1p1_lommanifest_v1p0.xsd">
  <metadata>
    <schema>IMS Common Cartridge</schema>
    <schemaversion>1.1.0</schemaversion>
    <lomimscc:lom>
      <lomimscc:general>
        <lomimscc:title>
          <lomimscc:string>{title}</lomimscc:string>
        </lomimscc:title>
        <lomimscc:description>
          <lomimscc:string>{description}{version_note}</lomimscc:string>
        </lomimscc:description>
        <lomimscc:language>{language}</lomimscc:language>
{identifiers}{keywords}      </lomimscc:general>
      <lomimscc:lifeCycle>
{contributes}      </lomimscc:lifeCycle>
{educational}{rights}{relations}{classifications}
    </lomimscc:lom>
  </metadata>
  <organizations>
    <organization identifier="org-{identifier}" structure="rooted-hierarchy">
      <item identifier="root">
"""

MANIFEST_TAIL = """      </item>
    </organization>
  </organizations>
  <resources>
{resources}  </resources>
</manifest>
"""


# --------------------------------------------------------------------------
# content prefix
# --------------------------------------------------------------------------

# How much of the title to keep in the prefix. Long enough to be
# recognizable in a file manager, short enough that the longest page name
# plus its media directory stays well inside any path limit.
PREFIX_TITLE_CHARS = 32

# Hex characters of the digest. Ten gives roughly one chance in two
# million of a collision across a thousand books, and one in two hundred
# across a hundred thousand.
PREFIX_DIGEST_CHARS = 10


def content_prefix(project, settings):
    """The directory every file in the package sits under, or "".

    Two halves, doing two jobs. The title makes the folder mean something
    to whoever opens the LMS file manager. The digest makes it unique, and
    it has to be the digest rather than the title because two books can
    perfectly well share a title -- and it is taken over the identifier,
    which IMS asks to be globally unique, because hashing anything less
    would only redistribute the ambiguity rather than remove it.

    The version is deliberately absent. A prefix that changed between
    releases would relocate every file, turning each update into a fresh
    import that the instructor has to reconcile by hand.
    """
    if not settings.get("prefix_content"):
        return ""
    explicit = (settings.get("prefix") or "").strip().strip("/")
    if explicit:
        return explicit

    identifier = str(project.get("identifier") or "")
    digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
    digest = digest[:PREFIX_DIGEST_CHARS]

    readable = re.sub(r"[^A-Za-z0-9._-]+", "-",
                      str(project.get("title") or "")).strip("-._").lower()
    readable = re.sub(r"-{2,}", "-", readable)[:PREFIX_TITLE_CHARS]
    readable = readable.strip("-._")
    return f"{readable}-{digest}" if readable else digest


def under_prefix(prefix, ref):
    """A package-relative path, inside the prefix when there is one."""
    return f"{prefix}/{ref}" if prefix else ref


def wrapper_title(project, settings, manifest):
    """The wrapper module's name, from the template."""
    template = settings.get("module_title") or "{title}"
    values = {"title": project.get("title") or manifest.get("title") or "",
              "version": manifest.get("version") or "",
              "identifier": project.get("identifier") or ""}
    try:
        return template.format(**values).strip()
    except (KeyError, IndexError, ValueError):
        # A template naming something that does not exist should not take
        # the build down; the module still needs a name.
        return str(values["title"])


def render_items(tree, depth, wrapper=None):
    """The organization tree, optionally inside one wrapper module.

    An LMS does not merge an imported organization with one already in the
    course; it appends. So a re-import always leaves a second copy, and
    the only question is how much of one. Wrapped, it is a single module
    to remove; flat, it is one per chapter.
    """
    pad = "  " * (depth + 4)
    lines = []
    counter = [0]
    if wrapper:
        lines.append(f'{pad}<item identifier="group-book">')
        lines.append(f"{pad}  <title>{xml_escape(wrapper)}</title>")
        pad += "  "

    def emit(nodes, pad):
        for entry in nodes:
            kind, a, b = entry
            if kind == "page":
                title = numbered_title(entry, b or TITLES[a])
                lines.append(f'{pad}<item identifier="item-{ncname(a)}" '
                             f'identifierref="res-{ncname(a)}">')
                lines.append(f"{pad}  <title>{xml_escape(title)}</title>")
                lines.append(f"{pad}</item>")
            elif kind == "deck":
                # A deck is an item, its file or its page; a deck cut
                # into pages, a module holding an item for each.
                deck = DECKS[a]
                shown = xml_escape(b or deck.title)
                if len(deck.pages) > 1:
                    lines.append(f'{pad}<item identifier="item-{DECK_IDS[a, None]}">')
                    lines.append(f"{pad}  <title>{shown}</title>")
                    for stem, title in deck.pages:
                        ident = DECK_IDS[a, stem]
                        lines.append(f'{pad}  <item identifier="item-{ident}" '
                                     f'identifierref="res-{ident}">')
                        lines.append(f"{pad}    <title>{xml_escape(title)}</title>")
                        lines.append(f"{pad}  </item>")
                    lines.append(f"{pad}</item>")
                    continue
                ident = DECK_IDS[a, deck.pages[0][0] if deck.pages else None]
                lines.append(f'{pad}<item identifier="item-{ident}" '
                             f'identifierref="res-{ident}">')
                lines.append(f"{pad}  <title>{shown}</title>")
                lines.append(f"{pad}</item>")
            else:
                counter[0] += 1
                lines.append(f'{pad}<item identifier="group-{counter[0]}">')
                lines.append(f"{pad}  <title>"
                             f"{xml_escape(numbered_title(entry, a))}</title>")
                emit(b, pad + "  ")
                lines.append(f"{pad}</item>")

    emit(tree, pad)
    if wrapper:
        lines.append(("  " * (depth + 4)) + "</item>")
    return lines


TITLES = {}
PARTS = {}      # piece stem -> (source stem, part number, parent titles)
ROLES = {}      # page stem -> role, for a page that was not split
DECKS = {}      # deck key (<part>/<deck>) -> packagedecks.Deck, the package's
DECK_IDS = {}   # (deck key, its page's stem or None) -> its item's and resource's name
DECK_FILES = {}  # deck key -> {page stem or None: [(path on disk, path in the package)]}


def deck_identifiers(keys, taken):
    """A name for each deck's item and resource, and for each page of a
    deck cut into pages, none of them a page's (taken)."""
    out, used = {}, set(taken)

    def unique(text):
        name = ncname("deck-" + text)
        while name in used:
            name += "-d"
        used.add(name)
        return name
    for key in keys:
        deck = DECKS[key]
        if len(deck.pages) > 1:
            out[key, None] = unique(key)
            for stem, _ in deck.pages:
                out[key, stem] = unique(f"{deck.part}/{stem}")
        else:
            out[key, deck.pages[0][0] if deck.pages else None] = unique(key)
    return out


def deck_entries(nodes):
    """How many deck: entries a contents list holds, at any depth."""
    count = 0
    for node in nodes or []:
        if isinstance(node, dict):
            if isinstance(node.get("items"), list):
                count += deck_entries(node["items"])
            elif "deck" in node and "generate" not in node:
                count += 1
    return count


def manifest_rights(project):
    """The manifest's rights, where the book gives a license or a
    copyright line: cost no for a Creative Commons license or CC0, which
    cost nothing; copyrightAndOtherRestrictions yes, but no for CC0, which
    asks nothing; and the copyright line and the license as the
    description (lib/licenses.py). Each of the first two is said only
    where the license says it, the profile's vocabularies being yes and
    no alone. Where some pages have a license of their own
    (project.licenses), the description says "except where otherwise
    noted", and the two are said only where every license says them: the
    profile's resource metadata has no rights of its own (CC 1.1's
    resource LOM holds educational alone), so the pages' licenses are in
    their text."""
    license_id = str(project.get("license") or "").strip()
    entries = project.get("licenses") or []
    statement = licenses.statement(project.get("copyright"), license_id,
                                   project.get("published"),
                                   noted=licenses.exceptions(entries, license_id))
    if not statement:
        return ""
    out = "      <lomimscc:rights>\n"
    others = [entry["license"] for entry in entries if entry.get("license")]
    if all(licenses.is_open(each) for each in [license_id, *others]):
        free = all(licenses.known(each)[2] for each in [license_id, *others])
        out += ("        <lomimscc:cost>\n"
                "          <lomimscc:value>no</lomimscc:value>\n"
                "        </lomimscc:cost>\n"
                "        <lomimscc:copyrightAndOtherRestrictions>\n"
                f"          <lomimscc:value>{'no' if free else 'yes'}</lomimscc:value>\n"
                "        </lomimscc:copyrightAndOtherRestrictions>\n")
    out += ("        <lomimscc:description>\n"
            f"          <lomimscc:string>{xml_escape(statement)}</lomimscc:string>\n"
            "        </lomimscc:description>\n"
            "      </lomimscc:rights>\n")
    return out


def contributes(project, modified):
    """The manifest's lifeCycle: a contribute for each kind of the book's
    people, its role one of the fifteen the CC 1.1 profile takes, and each
    person or organization an entity, a vCard (lib/people.py). The
    authors are author; the adapters, then the editors, editor, the
    nearest the profile has for an adapter; and the publisher publisher,
    with the date, the release's (project.published) where it's given and
    otherwise the package's, which a book with no publisher gives a
    contribute of its own, as before. Contributors in other roles have none of the
    profile's that fits, and aren't written."""
    def contribute(role, entities, date=None):
        out = "        <lomimscc:contribute>\n"
        if role:
            out += ("          <lomimscc:role>\n"
                    f"            <lomimscc:value>{role}</lomimscc:value>\n"
                    "          </lomimscc:role>\n")
        for entity in entities:
            out += f"          <lomimscc:entity>{xml_escape(entity)}</lomimscc:entity>\n"
        if date:
            out += ("          <lomimscc:date>\n"
                    f"            <lomimscc:dateTime>{date}</lomimscc:dateTime>\n"
                    "          </lomimscc:date>\n")
        return out + "        </lomimscc:contribute>\n"
    out = ""
    for key, role in (("authors", "author"), ("adapters", "editor"), ("editors", "editor")):
        entities = [people.vcard(person) for person in project.get(key) or []
                    if people.name(person)]
        if entities:
            out += contribute(role, entities)
    publisher = project.get("publisher")
    if people.name(publisher):
        out += contribute("publisher", [people.vcard(publisher, organization=True)], modified)
    else:
        out += contribute(None, [], modified)
    return out


def build_manifest(config, tree, page_files, common_files):
    """Assemble imsmanifest.xml.

    A note on where the version goes. Full LOM puts it in lifeCycle, but
    the CC 1.1 manifest profile restricts LifeCycle.Type to `contribute`
    alone and declares no `version` element anywhere -- so a manifest with
    one does not validate. Until v0.2 this emitted one, and every cartridge
    this project has ever produced was invalid because of it. LMSes accept
    it, which is why nobody noticed.

    There is nowhere legal to put a version, so it is appended to the
    description, which General.Type does permit. Lossy, and visible on
    import, but honest; a silently invalid manifest is neither.
    """
    manifest = config["manifest"]
    keywords = ""
    for word in manifest.get("keywords") or []:
        keywords += ("        <lomimscc:keyword>\n"
                     f"          <lomimscc:string>{xml_escape(str(word))}"
                     "</lomimscc:string>\n"
                     "        </lomimscc:keyword>\n")

    project = config.get("project") or {}
    # The place and the time the book is about, each a coverage of its
    # own, after the keywords.
    for part in ("place", "time"):
        text = str((project.get("coverage") or {}).get(part) or "").strip()
        if text:
            keywords += ("        <lomimscc:coverage>\n"
                         f"          <lomimscc:string>{xml_escape(text)}</lomimscc:string>\n"
                         "        </lomimscc:coverage>\n")
    # The subtitle after the title, the profile's title holding one string.
    subtitle = str(project.get("subtitle") or "").strip()
    title = manifest["title"] + (": " + subtitle if subtitle else "")
    # The book's DOI and address as identifiers, each in its catalog.
    identifiers = ""
    for catalog, entry in (("DOI", project.get("doi")), ("URI", project.get("url"))):
        if str(entry or "").strip():
            identifiers += ("        <lomimscc:identifier>\n"
                            f"          <lomimscc:catalog>{catalog}</lomimscc:catalog>\n"
                            f"          <lomimscc:entry>{xml_escape(str(entry))}</lomimscc:entry>\n"
                            "        </lomimscc:identifier>\n")
    # The series as what the book is part of, the profile's relation
    # taking only a kind and a description of the other resource.
    relations = ""
    series = project.get("series") or {}
    if str(series.get("name") or "").strip():
        named = str(series["name"]).strip() + (
            ", " + str(series["position"]).strip()
            if str(series.get("position") or "").strip() else "")
        relations = ("      <lomimscc:relation>\n"
                     "        <lomimscc:kind>\n"
                     "          <lomimscc:value>ispartof</lomimscc:value>\n"
                     "        </lomimscc:kind>\n"
                     "        <lomimscc:resource>\n"
                     "          <lomimscc:description>\n"
                     f"            <lomimscc:string>{xml_escape(named)}</lomimscc:string>\n"
                     "          </lomimscc:description>\n"
                     "        </lomimscc:resource>\n"
                     "      </lomimscc:relation>\n")
    # Each work the book is adapted from or based on as a relation of the
    # kind isbasedon, its DOI the resource's identifier where it has one
    # and its credit the description (lib/lineage.py), and the credit
    # again after the version in the description, which an import shows.
    credits = []
    for entry in project.get("based_on") or []:
        if not (isinstance(entry, dict) and str(entry.get("title") or "").strip()):
            continue
        credit = lineage.credit_sentence(entry)
        credits.append(credit)
        relations += ("      <lomimscc:relation>\n"
                      "        <lomimscc:kind>\n"
                      "          <lomimscc:value>isbasedon</lomimscc:value>\n"
                      "        </lomimscc:kind>\n"
                      "        <lomimscc:resource>\n")
        if entry.get("doi"):
            relations += ("          <lomimscc:identifier>\n"
                          "            <lomimscc:catalog>DOI</lomimscc:catalog>\n"
                          f"            <lomimscc:entry>{xml_escape(str(entry['doi']))}"
                          "</lomimscc:entry>\n"
                          "          </lomimscc:identifier>\n")
        relations += ("          <lomimscc:description>\n"
                      f"            <lomimscc:string>{xml_escape(credit)}</lomimscc:string>\n"
                      "          </lomimscc:description>\n"
                      "        </lomimscc:resource>\n"
                      "      </lomimscc:relation>\n")
    head = MANIFEST_HEAD.format(
        rights=manifest_rights(project),
        educational=education.manifest_educational(project.get("education")),
        classifications=education.manifest_classifications(project.get("education")),
        identifier=xml_escape(manifest["identifier"]),
        title=xml_escape(title),
        identifiers=identifiers,
        relations=relations,
        version_note=((" (version " + xml_escape(str(manifest.get("version", "")))
                       + ")") if manifest.get("version") else "")
        + "".join(" " + xml_escape(credit) for credit in credits),
        description=xml_escape(manifest.get("description", "")),
        language=xml_escape(manifest.get("language", "en")),
        version=xml_escape(str(manifest.get("version", "1.0"))),
        keywords=keywords,
        contributes=contributes(project, project.get("published") or manifest.get("modified")
                                or build_day()),
    )

    organization = config.get("organization") or {}
    wrapper = (wrapper_title(project, organization, manifest)
               if organization.get("wrap_in_module") else None)
    items = render_items(tree, 0, wrapper)

    # Every href is package-relative, so prefixing them all moves the whole
    # tree together and no relative reference inside a page changes.
    prefix = config.get("content_prefix") or ""

    resources = []
    if common_files:
        resources.append('    <resource identifier="common_files" '
                         'type="webcontent">')
        for ref in common_files:
            resources.append('      <file href="'
                             + href_of(under_prefix(prefix, ref)) + '"/>')
        resources.append("    </resource>")

    audiences = page_audiences(tree)
    for stem in flatten_pages(tree):
        page = href_of(under_prefix(prefix, stem + ".html"))
        resources.append(f'    <resource identifier="res-{ncname(stem)}" '
                         f'type="webcontent" href="{page}">')
        if roles_of(audiences.get(stem)):
            resources.append(resource_roles(audiences.get(stem)))
        resources.append(f'      <file href="{page}"/>')
        for ref in page_files[stem]:
            resources.append('      <file href="'
                             + href_of(under_prefix(prefix, ref)) + '"/>')
        if common_files:
            resources.append('      <dependency identifierref="common_files"/>')
        resources.append("    </resource>")
    # Each deck's resource, its file, or each of its pages with the files
    # it names, under the folder of its part.
    for key in flatten_decks(tree):
        deck = DECKS[key]
        roles = resource_roles(audiences.get(key)) if roles_of(audiences.get(key)) else ""
        for stem, _ in deck.pages or [(None, None)]:
            ident = DECK_IDS[key, stem]
            held = DECK_FILES[key][stem]
            main = href_of(under_prefix(prefix, held[0][1]))
            resources.append(f'    <resource identifier="res-{ident}" '
                             f'type="webcontent" href="{main}">')
            if roles:
                resources.append(roles)
            for _, packaged in held:
                resources.append('      <file href="'
                                 + href_of(under_prefix(prefix, packaged)) + '"/>')
            resources.append("    </resource>")

    # Convert the templates to CRLF *before* substituting, otherwise the
    # already-CRLF item and resource blocks pick up a second carriage
    # return and the file ends up with blank lines everywhere.
    body = CRLF.join(items) + CRLF
    tail = MANIFEST_TAIL.replace("\n", CRLF).format(
        resources=CRLF.join(resources) + CRLF)
    return head.replace("\n", CRLF) + body + tail


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

# The roles a page's audience gives its resource, in the order Canvas and
# Moodle read them, the first alone (Instructor before Mentor).
AUDIENCE_ROLES = (("instructors", "Instructor"), ("mentors", "Mentor"))


def roles_of(audience):
    """The roles a page's resource carries: none for everyone, or for an
    audience with learners in it (an LMS shows a course's pages to its
    instructors in any case, and Brightspace hides a page from learners
    whose roles name another), else Instructor and Mentor as it names
    them."""
    if not hidden_from_learners(audience):
        return []
    return [role for name, role in AUDIENCE_ROLES if name in audience]


def resource_roles(audience):
    """The metadata element giving a resource its roles (CC 1.1's resource
    profile of LOM: one educational, an intendedEndUserRole for each), or
    "" for a resource every user can view."""
    roles = roles_of(audience)
    if not roles:
        return ""
    lines = ["      <metadata>", "        <lom:lom>", "          <lom:educational>"]
    for role in roles:
        lines += ["            <lom:intendedEndUserRole>",
                  "              <lom:source>IMSGLC_CC_Rolesv1p1</lom:source>",
                  f"              <lom:value>{role}</lom:value>",
                  "            </lom:intendedEndUserRole>"]
    lines += ["          </lom:educational>", "        </lom:lom>", "      </metadata>"]
    return CRLF.join(lines)


NAV_RE = re.compile(r'<nav class="book-(menu|pager)"[^>]*>.*?</nav>', re.S)


# Where a picture's address goes, in a page's tags: a data: address there
# is a picture in the page itself. A link's href isn't one.
PICTURE_ATTRIBUTES = {"img": ("src", "srcset"), "source": ("srcset",),
                      "video": ("poster",), "input": ("src",),
                      "image": ("href", "xlink:href")}
_TAG_NAME_RE = re.compile(r"<([a-zA-Z][\w:-]*)")
# An attribute's name is tried only where one starts: tried inside a run of
# a name's characters with no = after it, each place in the run costs the
# rest of it, the square of a stranger's run.
_ANY_ATTR_RE = re.compile(r"""(?<![\w:-])([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def data_pictures_in(markup):
    """How many pictures the tags in markup give as data: addresses."""
    count = 0
    for tag in TAG_RE.findall(markup):
        name = _TAG_NAME_RE.match(tag).group(1).lower()
        wanted = PICTURE_ATTRIBUTES.get(name.rsplit(":", 1)[-1])
        if not wanted:
            continue
        for attribute, double, single in _ANY_ATTR_RE.findall(tag[len(name) + 1:]):
            if attribute.lower() not in wanted:
                continue
            value = html_module.unescape(double or single)
            if attribute.lower() == "srcset":
                count += len(re.findall(r"(?:^|,)\s*data:image/", value, re.I))
            elif value.strip().lower().startswith("data:image/"):
                count += 1
    return count


def data_picture_notes(tree, pages_dir):
    """A warning naming the pages that show a picture by a data: address,
    which Brightspace rewrites as a path in the course when it imports or
    serves the page, so the picture doesn't show (notes/LMS-NOTES.md).
    The page is packaged as it is."""
    found = []
    for stem in flatten_pages(tree):
        path = os.path.join(pages_dir, stem + ".html")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            markup = handle.read()
        count = data_pictures_in(markup)
        if count:
            found.append((stem, count))
    if not found:
        return []
    named = ", ".join(f"{stem}.html ({count})" for stem, count in found[:3]) + \
        (", …" if len(found) > 3 else "")
    return [f"{sum(c for _, c in found)} picture(s) on {len(found)} page(s) are given "
            f"as data: addresses, in the page itself: {named}; Brightspace rewrites "
            "such an address as a path in the course, and the picture doesn't show. "
            "Write each to a file beside the page and name the file "
            "(docs/brightspace.md)."]


def audience_notes(tree, pages_dir):
    """Warnings for a cartridge with pages hidden from learners: a page for
    mentors alone, which Canvas shows learners; and each link from a page
    learners can see to one they can't, which Brightspace, with its default
    settings, opens for them; the links are left as they are. The
    contents page's links, the menu's, and the pager's are
    said once each, since they reach every page or the next one."""
    audiences = page_audiences(tree)
    hidden = {stem for stem, audience in audiences.items() if hidden_from_learners(audience)}
    out = [f"{stem} is for mentors alone, which Canvas shows to learners: give it "
           "instructors too to hide it there." for stem, audience in audiences.items()
           if audience == ("mentors",)]
    if not hidden:
        return out
    contents_pages = {entry[1] for entry in generated_entries(tree)
                      if is_generated(entry) == "toc"}
    menu, pager, linked, listed = set(), [], [], False
    for stem in flatten_pages(tree):
        if stem in hidden:
            continue
        path = os.path.join(pages_dir, stem + ".html")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            markup = handle.read()
        for found in NAV_RE.finditer(markup):
            reached = {ref[:-5] for ref in references_in(found.group(0))} & hidden
            if found.group(1) == "menu":
                menu |= reached
            else:
                pager += [(stem, other) for other in sorted(reached)]
        body = NAV_RE.sub("", markup)
        reached = sorted({ref[:-5] for ref in references_in(body)} & hidden)
        if stem in contents_pages:
            if reached:
                listed = True
                out.append(f"the contents page, {stem}, links to {len(reached)} page(s) "
                           "hidden from learners (" + ", ".join(reached[:3])
                           + (", …" if len(reached) > 3 else "") + ").")
            continue
        linked += [(stem, other) for other in reached]
    for stem, other in linked:
        out.append(f"{stem} links to {other}, which is hidden from learners.")
    if menu:
        out.append(f"every page's menu links to the {len(menu)} page(s) hidden from "
                   "learners.")
    if pager:
        out.append("the pager links to a page hidden from learners from "
                   + ", ".join(f"{a} (to {b})" for a, b in pager[:3])
                   + (", …" if len(pager) > 3 else "") + ".")
    if linked or menu or pager or listed:
        out.append("In Brightspace with its default settings, a learner who follows a "
                   "link to a page hidden from learners can open it: a cartridge keeps "
                   "such pages out of learners' way, not out of their reach "
                   "(docs/brightspace.md).")
    return out


def references_in(markup):
    """The pages (NAME.html) markup links to, by their names on disk."""
    found = set()
    for raw in SRC_RE.findall(markup):
        ref = html_module.unescape(raw).strip()
        if not ref or ref.lower().startswith(EXTERNAL):
            continue
        ref = unquote(ref.split("#", 1)[0].split("?", 1)[0])
        if ref.endswith(".html") and "/" not in ref:
            found.add(ref)
    return found


def package_stamp_path(base, package):
    """Where a package's stamp is kept (lib/stamps.py)."""
    return P(base).stamp_file(stamps.stamp_name("package", P(base).package_name(package)))


def forget_package_stamp(base, package):
    """A run by hand builds whatever it's asked, which its stamp doesn't
    record: the stamp goes, so the next run from convert.py builds the
    package again."""
    if not hasattr(P(base), "stamp_file"):
        return
    path = package_stamp_path(base, package)
    if os.path.isfile(path) and not os.path.islink(path):
        os.remove(path)


def package_stamp(base, package, found, schema, project_schema, resolved, args,
                  deck_targets=()):
    """A package's stamp (lib/stamps.py), and the one recorded at its last
    build or None: its packaging settings; the stamp of the html target
    it's made from, which stands for its pages, with those of the targets
    whose decks it holds; the files it names; the software; and the
    options that change it, the --toc file by its outline, so a PDF
    rebuilt with the same bookmarks changes nothing."""
    root = os.path.abspath(P(base).top())
    held = stamps.read_stamp(P(base).stamp_file(stamps.stamp_name("target", found[0]))) \
        if found else None
    sources = held.digest if held else "none"
    if deck_targets:
        decks = [stamps.read_stamp(P(base).stamp_file(stamps.stamp_name("target", t.name)))
                 for t in deck_targets]
        sources = stamps.text_digest([sources] + [
            [t.name, d.digest if d else "none"] for t, d in zip(deck_targets, decks)])
    toc = None
    if args.toc:
        reader = epub_outline if args.toc.lower().endswith(".epub") else pdf_outline

        def read(path):
            # One that can't be read is said so where the outline's used.
            try:
                return reader(path)
            except SystemExit:
                return [(-1, "no outline")]
        toc = stamps.OutlineCache(P(base).stamp_file("outlines.json"), root).digest(
            args.toc, read) if os.path.isfile(args.toc) else "missing"
    options = {"--toc": toc, "--include-all-html": bool(args.include_all_html),
               "--zip": bool(args.zip), "--no-validate": bool(args.no_validate)}
    stamp = stamps.Stamp(
        settings=stamps.settings_digest(schema, project_schema, resolved, root, "package"),
        sources=sources,
        # What packaging names beside the pages, a thumbnail or a linked
        # document, once it names any.
        top=stamps.named_digest(root, ()),
        software=stamps.software_digest(()),
        options=stamps.options_digest(options))
    return stamp, stamps.read_stamp(package_stamp_path(base, package))


def build_day(environ=None):
    """The day a manifest gives when modified doesn't say one: the day
    SOURCE_DATE_EPOCH names, in UTC, where it's set, so that a book built
    again under it has the same manifest, and otherwise today."""
    import tiversion
    epoch = tiversion.epoch(environ)
    if epoch is not None:
        return datetime.fromtimestamp(epoch, timezone.utc).date().isoformat()
    return date.today().isoformat()


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    # A SOURCE_DATE_EPOCH that names no moment stops it here, before anything
    # is written (tiversion.epoch).
    tiversion.epoch()
    parser = argparse.ArgumentParser(
        description="Build an IMS Common Cartridge manifest from HTML pages.")
    # Taken to say they're gone: a package's pages and its manifest's
    # place aren't the command line's to give.
    parser.add_argument("--pages", default=None, help=argparse.SUPPRESS)
    parser.add_argument("-d", "--dir", default=".",
                        help="the project's folder (default: .)")
    parser.add_argument("-c", "--config", default=None,
                        help=f"config file (default: <dir>/{CONFIG_NAME})")
    parser.add_argument("-o", "--output", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--zip", action="store_true",
                        help="also build the .imscc archive")
    parser.add_argument("--include-all-html", action="store_true",
                        help="append pages that contents doesn't list, "
                             f"and write {PROJECT_SAMPLE_NAME} with them")
    # The option's name before every option of more than one word was
    # hyphenated, kept working, with a warning, until it goes after 1.0.
    parser.add_argument("--includeallhtml", action="store_true",
                        dest="include_all_html_old", help=argparse.SUPPRESS)
    parser.add_argument("--toc", metavar="PDF-OR-EPUB",
                        help="take the order and the headings from this "
                             "PDF's bookmark outline or EPUB's navigation "
                             "document, which is the book's own table of "
                             "contents. Overrides contents in "
                             "the config; the result is written to the "
                             "sample for review.")
    parser.add_argument("--no-validate", action="store_true",
                        help="skip checking the manifest against the "
                             "Common Cartridge schemas")
    parser.add_argument("--package", default=None, metavar="NAME",
                        help="which package to build, when the config "
                             "defines more than one")
    parser.add_argument("--target", default=None, metavar="NAME",
                        help="--package's old name, which goes after 1.0")
    parser.add_argument("--allow-unknown-keys", action="store_true",
                        help="report settings this version does not know "
                             "about instead of refusing them, and keep "
                             "them if the config is rewritten")
    parser.add_argument("--init", action="store_true",
                        help=f"write {SAMPLE_NAME}, and {PROJECT_SAMPLE_NAME} "
                             "when nothing names the book and no run has "
                             "written one, and stop")
    parser.add_argument("--project-hint", metavar="JSON", default=None,
                        help="what convert.py read about the book (a master "
                             "file's title, authors, language, and order), "
                             f"to start {PROJECT_SAMPLE_NAME} from")
    parser.add_argument("--check", action="store_true",
                        help="validate only; write nothing")
    parser.add_argument("--emit-conversion-config", metavar="DIR",
                        # Retired in v0.2: conversion reads its own config
                        # now, so the packaging tool no longer has to be
                        # present for a folder of documents to convert.
                        help="retired in v0.2: stops, naming "
                             "bin/read-conversion-config.py, since convert.py "
                             "reads its own settings")
    projectpaths.add_part_option(parser)
    # From convert.py, in a run that builds each package beside its
    # folder and swaps it in: write it there.
    parser.add_argument("--beside", action="store_true", help=argparse.SUPPRESS)
    # From convert.py's --rebuild: build the package whatever its stamp.
    parser.add_argument("--rebuild", action="store_true", help=argparse.SUPPRESS)
    import limits
    import sandbox
    sandbox.add_options(parser)
    limits.add_options(parser)
    args = parser.parse_args()
    # The presets, and the options they set (lib/presets.py).
    import presets
    settled = presets.settle(args)
    why = projectpaths.not_a_project(args.dir)
    if why:
        sys.exit(f"{why} Nothing was built.")
    projectpaths.name_from_project(args.dir, stdout=True)
    try:
        again = sandbox.started_inside(args)
    except sandbox.Unavailable as exc:
        sys.exit(f"{exc}. Nothing was built.")
    # Run by hand, the limits a run gives its programs, before the project
    # is read, and again inside the sandbox it builds in, where Pandoc is
    # given its heap's (lib/limits.py); --beside is a run's, which has its
    # own.
    limits.by_hand(args, by_run=args.beside, inside=again, undone="Nothing was built.")
    if not args.beside and not again:
        for line in settled.lines():
            print(line, file=sys.stderr)
        # Run by hand: the checks a run makes before it starts this, the
        # lock it holds, and its temporary folder.
        for note in projectpaths.by_hand(args.dir):
            print(note, file=sys.stderr)
        # A release's day, as a run would announce it (projectarchive.dated).
        import projectarchive
        for note in projectarchive.announce_by_hand(args.dir):
            print(note, file=sys.stderr)
        # The ISBNs' hyphens, as a run checks them before it starts this.
        import isbnranges
        lines, stop = isbnranges.checked(projectpaths.of(args.dir))
        for line in lines:
            print(line, file=sys.stderr)
        if stop:
            sys.exit("Stopping: an ISBN's hyphens aren't where its agency puts them, and the "
                     "package's colophon would show them so. Nothing was built.")
    projectpaths.set_part(args.part, args.dir)
    projectpaths.build_beside(args.dir, args.beside)
    if not args.beside:
        # Run by hand, it packages in the sandbox a run of convert.py
        # packages in, started again inside it, as the run is
        # (sandbox.build_by_hand); --beside is convert.py's, which starts it
        # inside its own, or with --no-sandbox. It starts no program, but
        # reads the pages and the book's files with Python alone.
        try:
            code = sandbox.build_by_hand(args.dir, __file__, sys.argv[1:], args,
                                         parser=parser,
                                         paths=("-c", "--config", "--toc", "--project-hint"))
        except (sandbox.Unavailable, ValueError) as exc:
            sys.exit(f"{exc}. Nothing was built.")
        if code is not None:
            return code
    if args.include_all_html_old:
        print("WARNING: --includeallhtml is deprecated and goes after 1.0: use "
              "--include-all-html, the same option.", file=sys.stderr)
        args.include_all_html = True

    if args.target:
        print("WARNING: --target is --package now, the name of a package and not of a "
              "conversion target; --target goes after 1.0.", file=sys.stderr)
        args.package = args.package or args.target

    base = args.dir
    config_path = args.config or P(base).packaging_file()
    # A package's pages are a target's, found by its name in output/, and
    # its files go to its own folder under output/packages/: neither is a
    # path the command line gives.
    package = None
    if args.pages or args.output:
        sys.exit("--pages and -o are no longer taken: a "
                 "package's pages are those of the html target its includes names, "
                 "or the project's first, read from output/<target>/, and its "
                 "manifest is written to output/packages/<package>/.")
    declared = oerconfig.declared_targets(config_path)
    package = args.package or (next(iter(declared)) if len(declared) == 1 else None)
    if package and package not in declared and not args.init:
        sys.exit(f"--package {package}: {CONFIG_NAME} declares "
                 + (", ".join(declared) or "no package") + ".")
    default_part = P(base).default_part()
    includes = (declared.get(package) or {}).get("includes") or []
    includes = includes if isinstance(includes, list) else []
    # A part of slides gives a package decks, not its pages (packagedecks).
    kinds = packagedecks.part_kinds(P(base).project_file(), P(base).config_file(),
                                    default_part, P(base).top("src", default_part))
    deck_parts = {part for part, kind in kinds.items() if kind == "slides"}
    # The targets a run builds, the one it implies among them where
    # conversion.yaml declares none.
    targets_built = packagedecks.run_targets(P(base).config_file(), kinds, default_part,
                                     lambda part: P(base).sources(part))
    implied = [] if args.config or package else packagedecks.implied_includes(
        config_path, P(base).config_file(), targets_built, kinds, default_part,
        lambda part: P(base).sources(part))
    if implied:
        # A project of decks alone with no packaging.yaml: its cartridge
        # holds them, as a book's with none holds its pages, and is named
        # as the book's is, whichever part's run builds it.
        includes, package = implied, packagedecks.IMPLIED_PACKAGE
    try:
        found = oerconfig.pages_target(
            P(base).config_file(), includes,
            projectpaths.run_part() or default_part, default_part, deck_parts)
    except oerconfig.ConfigError as exc:
        sys.exit(str(exc))
    # The decks it holds, beside the pages or alone: those of each target
    # includes names that's made from a part of slides.
    deck_targets = []
    if not args.init:
        try:
            deck_targets = packagedecks.deck_targets(
                targets_built, includes, kinds, default_part, P(base).target_place)
            for deck_target in deck_targets:
                held = stamps.read_stamp(P(base).stamp_file(
                    stamps.stamp_name("target", deck_target.name))) \
                    if hasattr(P(base), "stamp_file") else None
                if held is not None and held.allowed:
                    sys.exit(texreads.not_packaged(
                        f"The package {package}" if package else "The cartridge",
                        deck_target.name, held.allowed, deck_target.part)
                        + " Nothing was packaged.")
                DECKS.update(packagedecks.decks_in(deck_target))
        except packagedecks.Problem as exc:
            sys.exit(f"{exc} Nothing was packaged.")
    # A package whose includes names decks and no book's pages is of the
    # decks alone: a course of them, in the order contents gives.
    decks_alone = found is None and bool(deck_targets)
    if found is None and not decks_alone and not args.init:
        sys.exit("No html target for the package's pages, and no deck: its includes names "
                 "neither, and the part has no html target. A package is made from a "
                 "book's html target's pages, its decks beside them, or from the decks of "
                 "a part of slides alone.")
    if decks_alone and not projectpaths.run_part() \
            and len({t.part for t in deck_targets}) == 1:
        # The decks' part is the package's, its contents, identifier, and
        # title where it has them, as a book's pages' part is.
        projectpaths.set_part(deck_targets[0].part, base)
    # The edition the html target whose pages these are builds: a
    # cartridge of a site for learners is that edition, leaves out the
    # pages the site does, and carries its identifier (cartridge_edition).
    edition_name, edition, edition_problem = None, None, None
    if found:
        block = oerconfig.declared_targets(P(base).config_file()).get(found[0], {})
        edition_name = block.get("edition") if isinstance(block, dict) else None
    if found:
        if not projectpaths.run_part():
            # The pages' part is the package's: its contents, and its
            # own identifier and title where it has them.
            projectpaths.set_part(found[2], base)
        args.pages = P(base).target_place(found[0], found[1] or None)
        # A target built with convert.py's --allow-read read files outside
        # the project, which a package can't hold: its stamp names them.
        held = stamps.read_stamp(P(base).stamp_file(stamps.stamp_name("target", found[0]))) \
            if hasattr(P(base), "stamp_file") else None
        if held is not None and held.allowed and not args.init:
            sys.exit(texreads.not_packaged(f"The package {package}" if package
                                           else "The cartridge", found[0], held.allowed,
                                           found[2]) + " Nothing was packaged.")
    sample_path = P(base).report(SAMPLE_NAME)
    output_path = args.output or P(base).package_file("imsmanifest.xml", package)

    if args.emit_conversion_config:
        sys.exit(projectpaths.lines(
            "--emit-conversion-config was retired in v0.2. Conversion "
            "reads its own configuration:",
            "    python3 bin/read-conversion-config.py -d . DIR"))

    pages_dir = args.pages or P(base).target_place("html")
    # --init writes its samples before a first run has written any pages,
    # and a package of decks alone holds none.
    listed = [] if decks_alone else \
        os.listdir(pages_dir) if os.path.isdir(pages_dir) else []
    stems = sorted((f[:-5] for f in listed if f.endswith(".html")),
                   key=natural_key)
    if not stems and not args.init and not decks_alone:
        # Settings that can't be read are said first: they may be why.
        config_documents(base, config_path)
        sys.exit(f"No .html files in {pages_dir}.")

    for stem in stems:
        path = os.path.join(pages_dir, stem + ".html")
        TITLES[stem] = page_title(path, stem)
        origin = page_provenance(path)
        role = page_role(path)
        if role:
            ROLES[stem] = role
        if origin:
            PARTS[stem] = origin
            # A source with no page of its own still has a title, and its
            # pieces carry it; that is what a group over them is called.
            if origin[4] and origin[0] not in TITLES:
                TITLES[origin[0]] = origin[4]

    # ---- configuration ---------------------------------------------------
    config, notes, fatal = {}, [], []
    schema, project_schema = load_schemas()
    resolved, documents, target = None, [], None

    legacy_path = P(base).top(LEGACY_NAME)
    if os.path.isfile(legacy_path) and not os.path.isfile(config_path):
        sys.exit(projectpaths.lines(
            f"{legacy_path} is the v0.1 configuration and is no longer read.",
            f"Split it into {PROJECT_NAME}, conversion.yaml, and {CONFIG_NAME} with:",
            f"    python3 util/migrate-config.py -d {base}",
            "It reports what it will do first with --dry-run, and never "
            "changes the original."))

    # Read for --init too, so that a sample keeps every value already
    # set, as a run's does, and renaming it loses nothing.
    documents = config_documents(base, config_path)
    if documents:
        # --init writes the defaults as the files give them and every
        # package's block as its own, so it resolves with none chosen: one
        # chosen would write its overrides as everyone's defaults.
        target = None if args.init else choose_target(documents, args.package)
        try:
            resolved = oerconfig.resolve(
                schema, project_schema, documents, target=target,
                allow_unknown=args.allow_unknown_keys)
        except oerconfig.ConfigError as exc:
            sys.exit(str(exc))
        # The release's day, where the run that started this one found the
        # release and project.published isn't set (projectarchive.dated);
        # --init writes the settings as the files give them.
        if not args.init:
            import projectarchive
            projectarchive.dated(resolved.project)
        for warning in resolved.warnings:
            print(f"WARNING: {warning}", file=sys.stderr)
        for note in (keyword_note(resolved.project, resolved.settings),
                     version_note(resolved.project, resolved.settings)):
            if note:
                print(f"WARNING: {note}", file=sys.stderr)
        edition, edition_problem = cartridge_edition(resolved, edition_name, found)
        config = legacy_view(resolved, target)

        # Two packages of the same format both derive the same
        # filename from the identifier. Reporting it costs one loop
        # and saves a build that silently overwrites another.
        names = oerconfig.target_names(documents)
        if len(names) > 1:
            seen = {}
            for other in names:
                try:
                    settled = oerconfig.resolve(
                        schema, project_schema, documents, target=other,
                        allow_unknown=args.allow_unknown_keys)
                except oerconfig.ConfigError:
                    continue
                archive = archive_name(settled.settings,
                                       settled.project, other)
                if archive in seen:
                    fatal.append(
                        f"packages {seen[archive]} and {other} would "
                        f"both be written to {archive}. Give at least "
                        "one of them its own filename.")
                seen[archive] = other
    if args.init:
        notes.append("Generated by --init.")

    # Where the book is named: project.yaml, which both halves read, or a
    # project: block in this file, which only packaging reads. Named in
    # neither, it has no identifier or title, and the run stops for them.
    project_path = P(base).project_file()
    inline = oerconfig.inline_project(config_path)
    has_project_file = os.path.isfile(project_path)
    # A book named in this file, as a book that uses packaging alone may
    # be: its samples are packaging-sample.yaml, the block in it.
    inline_named = bool(inline) and not has_project_file
    unnamed = not args.init and not has_project_file and not inline
    hint = {}
    if args.project_hint and os.path.isfile(args.project_hint):
        with open(args.project_hint, encoding="utf-8") as handle:
            hint = json.load(handle)
    if unnamed:
        fatal.append(f"{project_path} not found, so the "
                     + ("decks have" if decks_alone else "book has") + " no "
                     "identifier or title"
                     + (f" for packaging: {hint['project_source']} names it "
                        "for conversion alone. Name it where packaging reads "
                        f"it too, in {PROJECT_NAME}, which both halves read, or "
                        f"in a project: block in {CONFIG_NAME}."
                        if hint.get("project_source") else "."))
    if not args.init and not unnamed:
        left = [k for k in oerconfig.UNNAMED_DEFAULTS
                if k not in oerconfig.declared_project(documents)]
        if left:
            where = PROJECT_NAME if has_project_file else CONFIG_NAME
            print(f"WARNING: {where} doesn't set the book's "
                  + " or ".join(left) + ", so the package has the default"
                  + (f", \"{oerconfig.UNNAMED_DEFAULTS[left[0]]}\"" if len(left) == 1
                     else "s") + ". An LMS matches a re-import on the "
                  "identifier, so set both.", file=sys.stderr)

    if resolved is None:
        # Nothing to resolve, but the code below still needs the schema's
        # own defaults so that a sample can be written from them.
        resolved = oerconfig.resolve(schema, project_schema, [])
        edition, edition_problem = cartridge_edition(resolved, edition_name, found)
        if not config:
            config = legacy_view(resolved, None)

    # No `or` fallbacks here. The configuration library has already
    # applied the schema's defaults, so an empty value at this point is
    # one somebody chose, and `x or default` would quietly overrule it --
    # which is precisely the bug that used to make `unsorted_title: ""`
    # come out as "Unsorted".
    grouping = config.get("grouping") or {}
    back_matter = [str(r) for r in grouping.get("back_matter", [])]
    unsorted_title = str(grouping.get("unsorted_title", ""))

    # Computed from every page, not only appended ones, so the block lands
    # in the sample whenever the ordering was worked out by the script --
    # which is exactly when knowing about unplaced roles is useful.
    unknown_roles = unrecognized_roles(stems, back_matter)

    manifest = config.get("manifest") or {}
    guessed = default_config(stems)["manifest"]
    for key in REQUIRED:
        if not manifest.get(key):
            # --init is explicitly asking for a starting point, so a missing
            # required value there is expected rather than an error.
            if not args.init:
                fatal.append(f"manifest.{key} is required and has no default.")
            else:
                notes.append(f"manifest.{key} must be filled in by hand.")
            manifest[key] = guessed[key]
    for key, value in guessed.items():
        if key not in manifest or manifest[key] in (None, ""):
            manifest[key] = value
            if key not in REQUIRED:
                notes.append(f"manifest.{key} defaulted to {value!r}.")
    config["manifest"] = manifest

    # ---- what's built: the package's stamp -------------------------------
    # In a run from convert.py, which builds beside, a package whose stamp
    # is its last build's, and whose folder is there, isn't built again;
    # run by hand, it is, and the stamp no longer says what's there.
    stamp = None
    if not (args.check or args.init or fatal):
        if args.beside:
            stamp, old = package_stamp(base, package, found, schema, project_schema,
                                       resolved, args, deck_targets)
            name = P(base).package_name(package)
            place = P(base).package_place(package)
            there = os.path.isfile(os.path.join(place, "imsmanifest.xml")) and (
                not args.zip or os.path.isfile(os.path.join(place, manifest["cartridge"])))
            if not args.rebuild and old is not None and not stamps.changed(old, stamp) \
                    and there and not os.path.islink(place):
                print(f"Package {name}: up to date, and not built (its stamp is its last "
                      "build's; --rebuild builds it anyway).")
                # The folder it would have been built in, made empty above.
                folder = os.path.dirname(output_path)
                while os.path.basename(folder) != "work" and os.path.isdir(folder) \
                        and not os.path.islink(folder) and not os.listdir(folder):
                    os.rmdir(folder)
                    folder = os.path.dirname(folder)
                return 0
            print(f"Package {name}: built, since "
                  + ("--rebuild asks for it" if args.rebuild else
                     stamps.why(old, stamp, "package")) + ".")
        else:
            forget_package_stamp(base, package)

    # ---- contents --------------------------------------------------------
    available = set(stems)
    used, problems = set(), []
    # How the pages not in contents were placed, for the build record
    # (lib/buildrecord.py's write_package).
    placement = {"pages": len(stems)}

    guessed_contents = False
    # An audience that isn't one stops the build: a page meant for
    # instructors alone would otherwise go to learners.
    fatal.extend(audience_problems(config.get("contents")))
    if edition_problem:
        fatal.append(edition_problem)
    # An edition's html target left out the pages its audience doesn't name
    # (edition_of), which contents still lists: they're counted as pages,
    # so each keeps its number, and cut once the book is numbered.
    if edition and config.get("contents"):
        every = walk_contents(
            expand_split_sources(config["contents"], stems, TITLES, PARTS, ROLES),
            available | declared_pages(config["contents"]) - {
                page for page, _whole in joined_pages(config["contents"])[0]}, set(), [])
        available |= set(flatten_pages(edition_of(every, edition.audience)[1]))
    find_deck = packagedecks.lookup(DECKS) if DECKS else None
    if config.get("contents") and not DECKS and deck_entries(config["contents"]):
        print(f"WARNING: contents places {deck_entries(config['contents'])} deck(s), and "
              "this package's includes names no target of a part of slides, so it holds "
              "none.", file=sys.stderr)
    if config.get("contents"):
        tree = walk_contents(
            expand_split_sources(config["contents"], stems, TITLES, PARTS,
                                 ROLES), available, used, problems, decks=find_deck)
    elif args.toc:
        # Nothing curated and an outline to follow: start empty so every
        # page counts as unplaced and the outline orders all of them.
        tree = []
    elif decks_alone:
        # A package of decks alone with no contents holds them in their
        # names' order, which is no guess to check.
        tree = []
    else:
        notes.append("contents was missing, so the order below is a guess "
                     "from the filenames. Check it.")
        problems.append("contents not specified; using guessed order.")
        guessed_contents = True
        tree = walk_contents(guess_contents(stems, back_matter, TITLES, PARTS, ROLES),
                             available, used, problems)

    extra = [s for s in stems if s not in used]
    if args.toc and not extra:
        # The outline orders only pages the config does not place, and the
        # config placed all of them -- usually because the first run's
        # guessed sample was adopted as packaging.yaml before --toc was
        # tried. Saying nothing here left the outline silently unused and
        # the sample looking exactly like the config.
        print(f"WARNING: {os.path.basename(args.toc)} was not used. contents "
              "already places every page, and the outline orders only pages "
              "it does not.", file=sys.stderr)
        holder = CONFIG_NAME if inline and inline.get("contents") \
            else PROJECT_NAME
        print("  To order the whole book from the outline, remove contents "
              f"from {holder} and run --toc again; the sample it writes is "
              "the outline's order, with the book's own chapter titles.",
              file=sys.stderr)
        notes.append(f"{os.path.basename(args.toc)} was not used: contents "
                     "already placed every page. Remove contents and run "
                     "--toc again to order from the outline.")
    if extra:
        if args.toc:
            # The outline supplies the order for pages the config did not
            # already place. What the config placed stays exactly where it
            # was put -- an outline is a source of ordering, not a reason
            # to discard a curated tree.
            destination, dest_depth, dest_title = append_destination(
                tree, grouping.get("append_to"))

            from_pdf, placed, unmapped = contents_from_outline(
                args.toc, extra, TITLES, PARTS)
            # Typed by their titles as a guess is: the outline orders the
            # pages, and doesn't say what a Preface or a Key Terms is.
            from_pdf = typed_by_title(from_pdf, TITLES)
            destination.extend(
                walk_contents(from_pdf, available, used, problems))

            leftover = [s for s in extra if s not in used]
            if leftover:
                destination.extend(walk_contents(
                    [{"title": unsorted_title,
                      "items": guess_contents(leftover, back_matter,
                                              TITLES, PARTS, ROLES)}],
                    available, used, problems))

            placement.update({"not in contents": len(extra), "ordered from the outline":
                              len(placed), "not in the outline": len(leftover),
                              "outline entries matching no page": len(unmapped)})
            print(f"Read {os.path.basename(args.toc)}: {len(placed)} of "
                  f"{len(extra)} unplaced page(s) ordered from the outline.")
            if unmapped:
                print(f"WARNING: {len(unmapped)} outline entry/entries "
                      "matched no page:", file=sys.stderr)
                for entry in unmapped[:20]:
                    print(f"  {entry}", file=sys.stderr)
                if len(unmapped) > 20:
                    print(f"  ... and {len(unmapped) - 20} more",
                          file=sys.stderr)

            where = f" inside \"{dest_title}\"" if dest_title else ""
            note = (f"{len(placed)} page(s) ordered from "
                    f"{os.path.basename(args.toc)}{where}")
            if leftover:
                note += (f"; {len(leftover)} the outline does not mention are "
                         f"under \"{unsorted_title}\"")
            notes.append(note + ".")
        elif args.include_all_html:
            # A page whose filename names its chapter can be placed
            # without guessing, so place it: into the chapter's existing
            # group if there is one, otherwise into a new chapter group at
            # the top level. Only pages with no detectable chapter are left
            # for the reader to sort.
            destination, dest_depth, dest_title = append_destination(
                tree, grouping.get("append_to"))
            if grouping.get("append_to") and dest_title is None:
                problems.append(
                    f"grouping.append_to names \"{grouping['append_to']}\", "
                    "which is not a group in contents; appending at the top "
                    "level instead")
            if dest_depth >= 2:
                problems.append(
                    f"appending into \"{dest_title}\" puts new chapters more "
                    "than three levels deep; some LMSs flatten this")

            existing = chapter_groups(tree)
            joining, created, unplaceable = {}, [], []

            for stem in extra:
                number = chapter_of(stem)
                if number is None:
                    unplaceable.append(stem)
                elif number in existing:
                    joining.setdefault(number, []).append(stem)
                else:
                    created.append(stem)

            joined = 0
            for number, stems_for_chapter in sorted(joining.items()):
                # Ordered among themselves before being appended, so a
                # chapter's back matter still reads in the configured order
                # rather than the order the filenames happened to sort in.
                for stem in sorted(stems_for_chapter,
                                   key=lambda s: within_chapter_key(
                                       s, back_matter)):
                    existing[number].append(("page", stem, None))
                    used.add(stem)
                    joined += 1

            # Pages ordered within each new chapter; the chapter groups
            # themselves land in number order after what is already there.
            if created:
                new_tree = walk_contents(
                    guess_contents(created, back_matter, TITLES, PARTS, ROLES),
                    available, used, problems)
                destination.extend(new_tree)

            if unplaceable:
                destination.extend(walk_contents(
                    [{"title": unsorted_title,
                      "items": sorted(unplaceable, key=natural_key)}],
                    available, used, problems))

            placement.update({"not in contents": len(extra), "added to chapters": joined,
                              "in new chapters": len(created),
                              "under the unsorted group": len(unplaceable)})
            where = f" inside \"{dest_title}\"" if dest_title else ""
            summary = []
            if joined:
                summary.append(f"{joined} added to chapters already in "
                               "contents")
            if created:
                summary.append(f"{len(created)} grouped into new "
                               f"chapters{where}")
            if unplaceable:
                summary.append(f"{len(unplaceable)} under "
                               f"\"{unsorted_title}\"{where} (no chapter in "
                               "the filename)")
            notes.append(f"{len(extra)} page(s) were not listed in contents: "
                         + "; ".join(summary) + ".")
            if unknown_roles:
                print("NOTE: these page roles are not in the configured "
                      "back-matter order, so they sort last within their "
                      "chapter:", file=sys.stderr)
                for role in unknown_roles:
                    print(f"  {role}", file=sys.stderr)
                print(f"  Listed under grouping.back_matter in {CONFIG_NAME}, "
                      "they sort where the list puts them.", file=sys.stderr)
        else:
            placement.update({"not in contents": len(extra), "left out": len(extra)})
            print(f"WARNING: {len(extra)} .html file(s) are not listed in "
                  "contents and were left out:", file=sys.stderr)
            for stem in extra:
                print(f"  {stem}.html", file=sys.stderr)
            print("  Use --include-all-html to append them.", file=sys.stderr)

    # The decks contents doesn't place follow the book, each part's in a
    # module of its own, which isn't numbered (back matter).
    placed = set(flatten_decks(tree))
    for deck_target in deck_targets:
        left = [key for key, deck in DECKS.items()
                if deck.part == deck_target.part and key not in placed]
        if not left:
            continue
        placement[f"decks of {deck_target.part} not in contents"] = len(left)
        if decks_alone:
            # No book to follow: each its own item after those contents
            # places, or the whole course where contents places none.
            tree.extend(walk_contents([{"deck": key} for key in left], available, used,
                                      problems, decks=find_deck))
            if placed:
                print(f"{len(left)} deck(s) of the part {deck_target.part} that contents "
                      "doesn't place follow the ones it does, in their names' order.")
            continue
        title = packagedecks.module_title(config.get("project"), deck_target.part)
        tree.extend(walk_contents([{"title": title, "role": "back",
                                    "items": [{"deck": key} for key in left]}],
                                  available, used, problems, decks=find_deck))
        print(f"{len(left)} deck(s) of the part {deck_target.part} that contents doesn't "
              f"place follow the book, in a module of their own, \"{title}\".")

    # The edition's tree, numbered first so each page keeps its number.
    cut = bool(edition)
    if cut:
        opener_types(tree, TITLES)
        if config.get("numbering"):
            number_tree(tree, TITLES)
        tree, left = edition_of(tree, edition.audience)
        if left:
            # A deck for those readers is left out with them.
            decks_left = len(list(flatten_decks(left)))
            print(f"{len(list(flatten_pages(left)))} page(s)"
                  + (f" and {decks_left} deck(s)" if decks_left else "")
                  + f" the contents give to "
                  f"readers other than {audience_words(edition.audience)} are left out, "
                  f"as the html target {found[0]} leaves them out of "
                  f"{editions.described(edition)}.", file=sys.stderr)
    # A colophon the HTML target leaves out (its colophon: off) isn't in
    # the package either.
    if stems and any(is_generated(entry) == "colophon" and not os.path.exists(
            os.path.join(pages_dir, entry[1] + ".html")) for entry in generated_entries(tree)):
        tree = leave_out(tree, "colophon")
    # A package of decks alone has no page the run writes: those contents
    # place (a contents page, a colophon) are the book's targets'.
    if decks_alone:
        for kind in sorted(generated_kinds(tree)):
            tree = leave_out(tree, kind)

    # Under --init with no pages to read, contents can only fail to match.
    for problem in problems if stems or not args.init else []:
        print(f"WARNING: {problem}", file=sys.stderr)
    for note in audience_notes(tree, pages_dir) if stems else []:
        print(f"WARNING: {note}", file=sys.stderr)
    for note in data_picture_notes(tree, pages_dir) if stems else []:
        print(f"WARNING: {note}", file=sys.stderr)

    # ---- referenced files ------------------------------------------------
    # What the package takes is in the pages' folder, whatever a page or
    # the setting names (packagedecks.within), and each file goes in once.
    common_files = []
    page_files, missing, outside = {}, [], []

    for ref in [str(f) for f in (config.get("common_files") or [])]:
        clean = packagedecks.within(ref, pages_dir)
        if clean is None:
            outside.append(("common_files", ref))
        elif not os.path.isfile(os.path.join(pages_dir, clean)):
            missing.append(("common_files", ref))
        elif clean not in common_files:
            common_files.append(clean)

    for stem in flatten_pages(tree):
        refs = []
        for ref in page_references(os.path.join(pages_dir, stem + ".html"),
                                   pages_dir):
            clean = packagedecks.within(ref, pages_dir)
            if clean is None:
                outside.append((stem, ref))
                continue
            if clean[:-5] in available and clean.endswith(".html"):
                continue        # a link to another page: its own resource
            if clean in common_files:
                continue        # declared once, in the shared resource
            if not os.path.isfile(os.path.join(pages_dir, clean)):
                missing.append((stem, ref))
                continue
            if clean not in refs:
                refs.append(clean)
        page_files[stem] = refs

    # Each deck's files, from its target's folder, under its part's.
    folders = {t.part: t.folder for t in deck_targets}
    for key in flatten_decks(tree):
        deck = DECKS[key]
        folder = folders[deck.part]
        if not deck.pages:
            DECK_FILES[key] = {None: [(os.path.join(folder, path), packaged)
                                      for path, packaged in deck.files]}
            continue
        every = {stem for other in DECKS.values() if other.part == deck.part
                 for stem, _ in other.pages}
        referred, unpackaged = packagedecks.page_files(deck, folder, page_references, every)
        missing.extend((f"{deck.part}/{stem}", ref) for stem, ref in unpackaged)
        DECK_FILES[key] = {stem: [(os.path.join(folder, stem + ".html"),
                                   deck.packaged(stem + ".html"))]
                           + [(os.path.join(folder, path), packaged)
                              for path, packaged in referred[stem]]
                           for stem, _ in deck.pages}
    # A deck's files are under its part's folder in the package, which the
    # book's own can't be.
    clashing = sorted({ref.split("/", 1)[0] for ref in
                       [*common_files, *(r for refs in page_files.values() for r in refs)]
                       if "/" in ref} & set(folders))
    for part in clashing:
        fatal.append(f"the book's pages name files in a folder {part}/, where the package "
                     f"puts the part {part}'s decks.")

    if missing:
        print(f"ERROR: {len(missing)} referenced file(s) are not on disk:",
              file=sys.stderr)
        for stem, ref in missing:
            print(f"  {stem} -> {ref}", file=sys.stderr)
        fatal.append("referenced files are missing.")
    if outside:
        print(f"ERROR: {len(outside)} referenced file(s) are outside the pages' folder "
              f"({projectpaths.placed(pages_dir)}), and a package holds what's in it:",
              file=sys.stderr)
        for stem, ref in outside:
            print(f"  {stem} -> {ref}", file=sys.stderr)
        fatal.append("referenced files are outside the pages' folder.")

    # ---- act on what we found -------------------------------------------
    if fatal or args.init:
        sample = dict(config)
        declared_contents = config.get("contents")
        # The tree already holds the best order available -- the config's,
        # the outline's with leftovers appended, or the guess -- so the
        # sample says what a run would do. Building the guess afresh here
        # threw the outline away on exactly the first run --toc is for.
        # --init keeps declared contents as declared, since walked against
        # no pages, or the wrong ones, they'd come out empty.
        sample["contents"] = declared_contents if args.init and declared_contents \
            else contents_from_tree(tree) if tree else \
            guess_contents(stems, back_matter, TITLES, PARTS, ROLES)
        settled, sample_targets = sample_inputs(
            resolved, documents, target, sample["contents"], implied or ("html",))
        if decks_alone and not oerconfig.part_kinds(P(base).project_file()) \
                and "kind" not in oerconfig.declared_project(documents):
            # A project of decks alone, which project.yaml's kind, the
            # schema's book, would make a book once the sample is moved there.
            settled.project["kind"] = "slides"
        project_sample_path = P(base).report(PROJECT_SAMPLE_NAME)
        # A sample beside the file it stands for is renamed; one among
        # the run's reports is moved to where the settings are read.
        use_project = projectpaths.adopt(project_sample_path, P(base).project_file())
        use_packaging = projectpaths.adopt(sample_path, P(base).packaging_file())
        use_packaging = use_packaging[0].upper() + use_packaging[1:]
        for problem in fatal:
            print(f"ERROR: {problem}", file=sys.stderr)
        if args.init:
            # The project block only as packaging.yaml holds it; the
            # project's own sample only where nothing names the book, and
            # never over one a run wrote, which has what --init can't know:
            # a master's order, an outline's, what you've filled in.
            dump_sample(sample, sample_path, notes, unknown_roles,
                        schema, project_schema, settled, sample_targets,
                        include_project=inline or False)
            print(f"Wrote {sample_path}: every packaging setting but a deprecated one, with its "
                  f"description, your own where you set one. {use_packaging} "
                  "to use it.")
            if not has_project_file and not inline:
                if os.path.exists(project_sample_path):
                    print(f"Kept {project_sample_path}, which a run wrote: "
                          f"edit it and {use_project}.")
                else:
                    project_sample(project_schema, settled, documents, hint,
                                   bool(declared_contents), args.toc,
                                   project_sample_path, notes)
                    print(f"Wrote {project_sample_path}: the book's identifier, "
                          "title, language, and contents, with every other "
                          f"project setting. Edit it and {use_project}.")
        elif unnamed:
            used = project_sample(project_schema, settled, documents, hint,
                                  bool(declared_contents), args.toc,
                                  project_sample_path, notes)
            print(projectpaths.lines(
                "", f"Wrote {project_sample_path}"
                + (f", with {', '.join(used)} from {hint.get('source')}"
                   if used else "") + "."), file=sys.stderr)
            print(f"Edit it, {use_project}, and run again.", file=sys.stderr)
            print("Every project setting is in there with its description, so "
                  "nothing you had set is lost by "
                  f"{projectpaths.adopt(project_sample_path, P(base).project_file(), True)}. "
                  "The packaging "
                  "and conversion settings have samples of their own:",
                  file=sys.stderr)
            for line in sample_commands(base, pages_dir):
                print(line, file=sys.stderr)
        elif inline_named:
            dump_sample(sample, sample_path, notes, unknown_roles,
                        schema, project_schema, settled, sample_targets,
                        include_project=inline_sample_block(
                            inline, sample["contents"], hint,
                            bool(declared_contents), args.toc))
            print(projectpaths.lines("", f"Wrote {sample_path}."), file=sys.stderr)
            print(f"Edit it, {use_packaging[0].lower() + use_packaging[1:]}, and run again.",
                  file=sys.stderr)
            print("Every setting is in there with its description, so nothing "
                  "you had set is lost by "
                  f"{projectpaths.adopt(sample_path, P(base).packaging_file(), True)}.",
                  file=sys.stderr)
        return 0 if args.init else 1

    opener_types(tree, TITLES)
    if config.get("numbering") and not cut:
        number_tree(tree, TITLES)
    in_tree = list(flatten_decks(tree))
    if in_tree:
        placement["decks"] = len(in_tree)
    DECK_IDS.update(deck_identifiers(in_tree, {ncname(stem) for stem in flatten_pages(tree)}))
    xml = build_manifest(config, tree, page_files, common_files)

    prefix = config.get("content_prefix") or ""
    file_list = ["imsmanifest.xml"]
    for ref in common_files:
        file_list.append(ref)
    for stem in flatten_pages(tree):
        file_list.append(stem + ".html")
        file_list.extend(page_files[stem])
    # A deck's files, where each is on disk; its file, or its pages, one
    # each.
    deck_sources, deck_items = {}, 0
    for key in in_tree:
        for held in DECK_FILES[key].values():
            deck_items += 1
            for path, packaged in held:
                deck_sources.setdefault(packaged, path)
    file_list += list(deck_sources)
    # Two pages sharing an image list it twice; the archive holds it once.
    file_list = list(dict.fromkeys(file_list))

    pages = len(list(flatten_pages(tree)))
    assets = len(file_list) - pages - deck_items - 1
    counted = f"{pages} page(s), {assets} asset(s)" + (
        f", and {len(in_tree)} deck(s)" if in_tree else "") if not decks_alone else \
        f"{len(in_tree)} deck(s)" + (f" and {assets} asset(s)" if assets else "")

    if args.check:
        print(f"OK: {counted}. Nothing written.")
        return 0

    with open(output_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(xml)
    list_path = P(base).package_file(FILE_LIST_NAME, package)
    with open(list_path, "w", encoding="utf-8") as handle:
        if prefix:
            # zip -@ names each member after the path it reads, so this
            # list cannot build a prefixed package. Saying so is better
            # than letting someone build a flat one that looks right and
            # collides with every other book on import.
            handle.write(
                "# Every file this package contains, as it sits on disk.\n"
                f"# Inside the package they all go under {prefix}/ "
                "(imsmanifest.xml excepted),\n"
                "# which `zip -@` cannot do: it names each member after "
                "the path it read.\n"
                "# Build the archive with --zip instead.\n")
        if deck_sources:
            # The decks' files are in their targets' folders, not the
            # pages', so they're listed as they sit from there.
            handle.write(
                "# The decks' files are listed from the pages' folder, where they aren't,\n"
                "# so `zip -@` there can't place them under their part's folder.\n"
                + ("" if prefix else "# Build the archive with --zip instead.\n"))
        handle.write("\n".join(
            os.path.relpath(deck_sources[ref], pages_dir) if ref in deck_sources else ref
            for ref in file_list) + "\n")

    print(f"Wrote {projectpaths.placed(output_path)}: {counted}.")
    print(f"Wrote {projectpaths.placed(list_path)}.")

    # Validate before building anything from it. A manifest that does not
    # conform still gets written, so it can be looked at, but the archive
    # is not built from it: shipping an invalid cartridge is the failure
    # this is here to prevent, and every cartridge produced before v0.2
    # was invalid without anyone noticing.
    if not args.no_validate and validate_manifest is not None:
        if not validate_manifest.validate(output_path, quiet=True):
            print("", file=sys.stderr)
            print("The manifest was written so you can inspect it, but no "
                  "archive was built from it.", file=sys.stderr)
            if projectpaths.placed(output_path) != output_path:
                # Built beside the package's folder, which keeps what an
                # earlier run left: say where this one is.
                print(f"  It's {output_path}, until the next run; the package's "
                      "folder is as it was.", file=sys.stderr)
            print("  Re-run with --no-validate to build one anyway.",
                  file=sys.stderr)
            return 1

    if (extra and args.include_all_html) or args.toc or guessed_contents:
        settled, sample_targets = sample_inputs(
            resolved, documents, target, contents_from_tree(tree), implied or ("html",))
        # Contents are the project's, so they go where the book is named.
        if inline_named:
            dump_sample(config, sample_path, notes, unknown_roles,
                        schema, project_schema, settled, sample_targets,
                        include_project=inline_sample_block(
                            inline, contents_from_tree(tree), hint,
                            bool(config.get("contents")), args.toc))
            print(f"Wrote {sample_path} for review.")
        else:
            review = P(base).report(PROJECT_SAMPLE_NAME)
            used = project_sample(project_schema, settled, documents, hint,
                                  bool(config.get("contents")), args.toc,
                                  review, notes)
            print(f"Wrote {review} for review"
                  + (f", with {', '.join(used)} from {hint.get('source')}"
                     if used else "") + ".")

    cartridge = P(base).package_file(config["manifest"]["cartridge"], package)
    if args.zip:
        with zipfile.ZipFile(cartridge, "w", zipfile.ZIP_DEFLATED) as archive:
            # imsmanifest.xml sits at the package root whatever else
            # does; Common Cartridge requires it there.
            # Each member dated SOURCE_DATE_EPOCH's moment where it's
            # set, so a package built again under it is the same bytes.
            archivedates.write_file(archive, output_path, "imsmanifest.xml")
            for ref in file_list[1:]:
                archivedates.write_file(archive, deck_sources.get(ref)
                                        or os.path.join(pages_dir, ref),
                                        under_prefix(prefix, ref))
        size = os.path.getsize(cartridge) / 1048576
        print(f"Wrote {projectpaths.placed(cartridge)} ({size:.1f} MB, "
              f"{len(file_list)} entries).")
    else:
        print(projectpaths.lines("", "To build the cartridge:"))
        # The list is in the package's folder and the pages in their
        # target's, so zip -@ can't be run on it in either.
        print("  re-run this script with --zip")

    # Built beside the package's folder, in a run that does: put in its
    # place whole, now that the build is done.
    P(base).put_package_in_place(package)
    if stamp is not None:
        stamps.write_stamp(package_stamp_path(base, package), stamp)
        record_package(base, package, args, placement)
    return 0


def record_package(base, package, args, placement):
    """What the build record says of this package's build, beside its
    stamp: the outline --toc read, by its path and SHA-256, and how its
    pages were placed (lib/buildrecord.py)."""
    import buildrecord
    values = {"package": P(base).package_name(package), "placed": placement,
              "include all html": bool(args.include_all_html), "zip": bool(args.zip)}
    if args.toc:
        given = os.path.abspath(args.toc)
        top = os.path.realpath(P(base).top())
        real = os.path.realpath(given)
        values["toc"] = {
            "file": os.path.relpath(real, top) if real.startswith(top + os.sep) else given,
            "sha256": buildrecord.digest(given) if os.path.isfile(given) else "missing"}
    try:
        buildrecord.write_package(base, values)
    except OSError as exc:
        print(f"NOTE: the build record won't say how package {values['package']} was "
              f"built: {exc}.", file=sys.stderr)


def shell_quote(value):
    return "'" + str(value).replace("'", "'\\''") + "'"


if __name__ == "__main__":
    # Started by a run: the programs it starts get the run's processor
    # time (lib/limits.py).
    import limits
    limits.inherit()
    try:
        sys.exit(limits.held(main, "The package isn't finished."))
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

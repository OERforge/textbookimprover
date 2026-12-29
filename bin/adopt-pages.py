#!/usr/bin/env python3
"""
adopt-pages.py -- take a converted book's pages as the sources of a new one.

    python3 adopt-pages.py book/html -o book-2
    cd book-2 && python3 convert.py

The split names a piece after its source and its heading, joined by
"--" (chapter-3--supply.html), and "--" in a source's own name is
reserved for that, so pages the split wrote can't be read back as
sources as they stand. This writes a new directory where they can:

  - each page whose name holds "--" is renamed with one hyphen in its
    place (chapter-3-supply.html), numbered when that name is taken;
  - every reference to a renamed page, in every page, follows it, with
    its fragment; nothing else in a page changes but the next item;
  - the split's record of where a page came from (the source-page,
    page-part, page-parent and similar <meta> elements, or the same keys
    in a Markdown page's metadata) is removed, since the page is a
    source now: read back, the record would describe a split that no
    longer applies, and the tools that group pages by it when the order
    is guessed rather than declared would still follow it;
  - a page the book copied from its pass-through directory goes back
    into one, so it stays a page someone finished;
  - everything else in the directory (media, stylesheets) is copied as
    it is, but for a file no unpacker writes into a part: one under a
    name beginning with a dot, a HEAD that would make its folder a
    repository to Git, and a file a coding assistant takes for its
    instructions (CLAUDE.md), each left out and said; a page whose own
    name would be such a file's is written under another, and the
    references to it follow;
  - project.yaml is the book's, with contents naming the pages as they
    are now: the book's own contents, as it resolved, or the order the
    run guessed. The book's sidecars keyed on a table's content or an
    image's path are copied too; page-names.csv isn't, since there are
    no pieces left for it to name.

The pages are HTML from an HTML target, or Markdown from a Markdown
target. The book's directory is the pages' parent unless --book says;
for a target's folder in a project (output/html), it's the project's
folder, and the part is the one the target is made
from. Nothing in the book is changed.

    python3 adopt-pages.py book/output/html -o course

-o names a project's folder, and the pages are written as a part of it,
book unless --part names another: the pages to src/<part>/, a
finished page to src/<part>/_pt/, the sidecars to sidecars/<part>/, and
project.yaml at the top, naming the part. The part's folder must be
missing or empty; a project.yaml or a sidecar already there is left as
it is, and what would have been written is said, as an unpacker does.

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
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import bags  # noqa: E402
import limits  # noqa: E402
import projectpaths  # noqa: E402
import renaming  # noqa: E402
from renaming import new_names, rewrite, strip_provenance, rename_contents  # noqa: E402
import unpacking  # noqa: E402

P = projectpaths.of
try:
    import yaml
    import oerconfig
    import sidecars
    from bookcontents import (guess_contents, walk_contents, declared_pages,
                              contents_from_tree, expand_split_sources,
                              page_title, page_provenance, page_role)
except ImportError as exc:
    sys.exit(f"Cannot find the library ({exc}). It should be in a lib/ "
             "directory beside bin/, and PyYAML must be installed.")

SIDECARS = ("table-headers.csv", "table-captions.csv", "image-alt.csv")


def source_part(book, target):
    """The part a target of a project is made from:
    its part: in conversion.yaml, or the project's own."""
    try:
        with open(P(book).config_file(), encoding="utf-8") as fh:
            block = ((oerconfig.safe_load(fh) or {}).get("targets") or {}).get(target) or {}
    except (OSError, yaml.YAMLError, AttributeError):
        block = {}
    named = str(block.get("part") or "").strip() if isinstance(block, dict) else ""
    return P(book).part(named or P(book).default_part())


def write_whole(out, path, data):
    """data, bytes, written to path in the project out through no link,
    under a name beside it first: this stopped while it writes leaves no
    half of a settings file or a sidecar, which would be kept as the
    person's when the pages are adopted again. The name is one no person
    gives a file, since what's there under it is written over: it's what
    an adoption that was stopped left."""
    beside = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.adopting")
    with projectpaths.open_below(out, beside, "wb") as fh:
        fh.write(data)
    os.replace(beside, path)


def target_files(folder):
    """Every file in a target's folder, by its path from there with /
    between names, through no link: a link isn't copied into a project,
    since code that ran in an earlier run's sandbox could have left one
    in output/."""
    found = []
    for here, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(here, d)))
        for name in sorted(files):
            full = os.path.join(here, name)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            found.append(os.path.relpath(full, folder).replace(os.sep, "/"))
    return found


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Take a converted book's pages as the sources of a new "
                    "one: pieces renamed without '--', links rewritten, "
                    "the split's provenance removed, contents written.")
    parser.add_argument("pages", help="a target's output directory")
    parser.add_argument("-o", "--output", required=True,
                        help="the folder to write the new book's project in")
    parser.add_argument("--book", help="the book's directory (default: the "
                                       "pages' parent, or the project the "
                                       "pages are in)")
    parser.add_argument(
        "--part", metavar="NAME", default="book",
        help="the part of the project to write (default: book). -o names the project's "
             "folder: the pages go to src/NAME/, a finished page to src/NAME/_pt/, the "
             "sidecars to sidecars/NAME/, and project.yaml to the top")
    parser.add_argument("--max-memory", metavar="SIZE",
                        help="the memory this program and each program it starts may use "
                             "(6G, 6000M; 0 for no limit); by default three quarters of the "
                             "machine's")
    parser.add_argument("--max-time", metavar="TIME",
                        help="the processor time each program it starts may use (7200, 90m, "
                             "2h; 0 for no limit); by default 2h")
    parser.add_argument("--max-file-size", metavar="SIZE",
                        help="the largest file each program it starts may write (8G, 500M; "
                             "0 for no limit); by default 8G")
    parser.add_argument("--max-processes", metavar="N",
                        help="how many more processes and threads than you have now its "
                             "programs may start (0 for no limit); by default 2048")
    args = parser.parse_args()
    # The limits first, before anything is read: the pages and the book they came from may come from
    # anyone (lib/limits.py).
    try:
        limits.Limits.given(args.max_memory, args.max_time, None, args.max_file_size,
                            args.max_processes).apply()
    except ValueError as error:
        print(f"{error}. Nothing was written.", file=sys.stderr)
        return 2
    pages_dir = os.path.abspath(args.pages)
    if not os.path.isdir(pages_dir):
        sys.exit(f"{args.pages} isn't a folder; name a target's folder of pages.")
    book = os.path.abspath(args.book or projectpaths.inside_project(pages_dir)
                           or os.path.dirname(pages_dir))
    # The part the pages were made from, where the book has parts.
    try:
        of_part = source_part(book, os.path.basename(pages_dir)) \
            if projectpaths.is_tree(book) else None
    except projectpaths.Refused as exc:
        sys.exit(str(exc))
    out = args.output
    # A part of a project: the rules an unpacker writes one by.
    try:
        placed = unpacking.Placed(out, args.part, adopting=True)
    except SystemExit as exc:
        # Its words are an unpacker's.
        sys.exit(str(exc).replace("unpacking would", "adopting would")
                 .replace("to unpack again", "to adopt again")
                 .replace("Nothing was unpacked", "Nothing was written"))
    html = [f for f in os.listdir(pages_dir) if f.endswith(".html")]
    md = [f for f in os.listdir(pages_dir) if f.endswith(".md")]
    ext = ".html" if html else ".md"
    stems = sorted(f[:-len(ext)] for f in (html or md))
    if not stems:
        sys.exit(f"No pages in {pages_dir}.")
    names = new_names(stems)
    # The folder may be anyone's, so a page is written under no name an
    # unpacker wouldn't write (bags.written_stem): a Markdown target's
    # CLAUDE.md, which a run before 2026-12-19 wrote for a page named
    # CLAUDE.html, or a page whose name begins with a dot. Renamed as a
    # piece is, its references following.
    taken, other, numbers = set(stems) | set(names.values()), {}, {}
    for stem in stems:
        name, why = bags.written_stem(names.get(stem, stem), ext, taken, numbers=numbers)
        if why:
            taken.add(name)
            names[stem] = name
            other[stem] = why

    # The contents, as the book resolved it, before anything is renamed.
    titles, parts, roles = {}, {}, {}
    if ext == ".html":
        for stem in stems:
            path = os.path.join(pages_dir, stem + ext)
            titles[stem] = page_title(path, stem)
            origin = page_provenance(path)
            if origin:
                parts[stem] = origin
            if page_role(path):
                roles[stem] = page_role(path)
    project_path = P(book).project_file()
    document = {}
    if os.path.isfile(project_path):
        try:
            with open(project_path, encoding="utf-8") as fh:
                document = oerconfig.safe_load(fh) or {}
            oerconfig.settle_contents(document, project_path)
        except (OSError, yaml.YAMLError, oerconfig.ConfigError) as exc:
            sys.exit(projectpaths.lines(f"{project_path} can't be read:",
                                        projectpaths.passed_on(f"  {exc}"),
                                        "Nothing was written."))
    project = document.get("project") if isinstance(document, dict) else None
    project = project if isinstance(project, dict) else {}
    # A part's own identifier, title, contents, and numbering are the
    # new book's; the parts themselves were the old project's.
    parts_block = project.pop("parts", None)
    if of_part and isinstance(parts_block, dict) and isinstance(parts_block.get(of_part), dict):
        project.update({key: value for key, value in parts_block[of_part].items()
                        if key in ("identifier", "title", "contents", "numbering")
                        and value is not None})
    project["parts"] = {args.part: {"kind": "book"}}
    declared = project.get("contents")
    # A page a Markdown target wrote under another name (CLAUDE-page.md
    # for the page CLAUDE; convert.py's markdown_file_stems) is the
    # book's page still: the book's contents name it CLAUDE, and the
    # pieces a split cut from its source are named for it (CLAUDE--one).
    # So the contents are read by the pages' own names, and written by
    # their files'. A file the contents name as it is, is a page of that
    # name.
    own = {}
    if ext == ".md":
        have, listed = set(stems), declared_pages(declared) if declared else set()
        for stem in stems:
            page = stem[:-len("-page")] if stem.endswith("-page") else ""
            if page and page not in have and stem not in listed \
                    and bags.written_stem(page, ext)[0] == stem:
                own[page] = stem
    by_page = sorted((set(stems) - set(own.values())) | set(own))
    problems = []
    contents = expand_split_sources(declared, by_page, titles, parts, roles) \
        if declared else guess_contents(by_page, None, titles, parts, roles)
    tree = walk_contents(contents, set(by_page), set(), problems)
    project["contents"] = rename_contents(rename_contents(contents_from_tree(tree), own), names)
    document["project"] = project

    # Every file planned, read through no link and written as a new file
    # through none, its path checked before anything is written.
    sources = os.path.relpath(P(out).sources(), out).replace(os.sep, "/")
    passthrough = str(project.get("passthrough", "_pt") or "")
    pages = {stem + ext for stem in stems}
    planned = renaming.NewFiles(out)
    found = target_files(pages_dir)
    # What an unpacker leaves out of a part, left out here too, since the
    # pages' folder becomes one (unpacking.settings_names): its .envrc,
    # its .git/, a HEAD beside objects and refs, and its CLAUDE.md were
    # each copied into the new book's sources (measured, 2026-12-19).
    left_out = unpacking.settings_names([path for path in found if path not in pages])
    try:
        for path in found:
            if path in left_out:
                continue
            data = renaming.read_below(pages_dir, path)
            if path not in pages:
                planned.add(f"{sources}/{path}", data)
                continue
            stem = path[:-len(ext)]
            text = strip_provenance(rewrite(data.decode("utf-8"), names, ext), ext)
            where = sources
            if passthrough and os.path.isfile(P(book).source(passthrough,
                                                           stem + ext, part=of_part)):
                where = f"{sources}/{passthrough}"
            planned.add(f"{where}/{names.get(stem, stem)}{ext}", text)
        planned.write()
    except (projectpaths.Refused, UnicodeDecodeError) as exc:
        sys.exit(f"{exc}" if isinstance(exc, projectpaths.Refused)
                 else f"A page isn't UTF-8 text ({exc}). Nothing was written.")
    # Named by its folder alone: the file travels with the project,
    # and where the book was kept on this computer isn't its business.
    write_whole(out, placed.settings(projectpaths.PROJECT_NAME),
                ("# Written by adopt-pages.py from "
                 + os.path.basename(os.path.abspath(book)) + ".\n"
                 + yaml.safe_dump(document, sort_keys=False,
                                  allow_unicode=True, width=1000)).encode("utf-8"))
    for name in SIDECARS:
        kept = P(book).sidecar(name, part=of_part)
        if os.path.isfile(kept) and not os.path.islink(kept):
            unread = sidecars.unreadable(kept)
            if unread:
                problems.append(f"{name} isn't copied: {unread}")
                continue
            dest = placed.sidecar(name)
            if dest:
                write_whole(out, dest, renaming.read_below(os.path.dirname(kept), name))
    # The last of the files is written, so the part is whole.
    placed.written()
    # One line for each reason, its first few files named: a folder
    # holding a repository holds thousands under one dot name.
    reasons = {}
    for path in sorted(left_out):
        reasons.setdefault(left_out[path], []).append(path)
    for why, paths in reasons.items():
        if len(paths) == 1:
            problems.append(f"{projectpaths.shown(paths[0])} isn't copied: {why}")
            continue
        problems.append(
            ", ".join(projectpaths.shown(p) for p in paths[:5])
            + (f", and {len(paths) - 5} more" if len(paths) > 5 else "") + " aren't copied: "
            + why.replace("it's under", "each is under").replace("it has", "each has"))
    for stem in sorted(other):
        problems.append(f"{projectpaths.shown(stem + ext)} is {other[stem]}")
    for problem in problems:
        print(f"WARNING: {problem}", file=sys.stderr)
    print(f"{len(stems)} page(s) written to {placed.where}/, "
          f"{len(names)} renamed.")
    for old, new in sorted(names.items()):
        print(f"  {old}{ext} -> {new}{ext}")
    placed.say_kept()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

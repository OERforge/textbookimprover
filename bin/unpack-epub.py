#!/usr/bin/env python3
"""
unpack-epub.py -- turn an EPUB into a directory convert.py can convert.

    python3 unpack-epub.py book.epub            # writes ./book/
    python3 unpack-epub.py book.epub -o ~/books/infosys

The directory gets one .html per content document, named for it and in
no other way changed except that its references point at where things
now are; the book's images and other files at the paths they had beside
the package document; and a project.yaml holding what the package said
about the book and, as contents, what its navigation document said about
the order, every page marked as a source to convert. Then:

    cd book && python3 convert.py

The EPUB is read, never written. What the unpacking noticed and did not
decide is in unpack-report.csv: a file in the spine the navigation never
names, a page that looks like the book's own table of contents, an image
that is not an image, a navigation entry that points inside a page.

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
import csv
import os
import posixpath
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import projectpaths  # noqa: E402

P = projectpaths.of
try:
    import epubsource
    from unpacking import (SETTINGS_NAME, Placed, add_part_option, contents_tree,
                           outside_part, project_yaml, settings_names, sort_people,
                           write_file, write_report, summarize, zip_problem)
    from names import safe_stem
except ImportError:
    sys.exit("Cannot find the library. It should be in a lib/ directory "
             "beside bin/.")

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")


def page_names(package):
    """{archive path: page name} for the spine, the navigation document
    left out. A name is the file's own, made safe for a link; two files
    of one name in different directories take their directory as well."""
    names, taken = {}, set()
    for path, _linear in package.spine:
        if path == package.nav_path:
            continue
        stem = safe_stem(posixpath.splitext(posixpath.basename(path))[0])
        if stem in taken:
            stem = safe_stem(posixpath.splitext(
                posixpath.relpath(path, package.root or "."))[0]
                .replace("/", "-"))
        # Two files of one name but for the extension, in one directory
        # (chapter1.xhtml and chapter1.html), still meet: number them.
        base_stem, n = stem, 2
        while stem in taken:
            stem, n = f"{base_stem}-{n}", n + 1
        taken.add(stem)
        names[path] = stem
    return names


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Unpack an EPUB into HTML sources, its media, and a "
                    "project.yaml with the book's metadata and contents.")
    parser.add_argument("epub", help="the EPUB to unpack")
    parser.add_argument("-o", "--output",
                        help="directory to write (default: the EPUB's name)")
    add_part_option(parser)
    args = parser.parse_args()
    out = args.output or os.path.splitext(os.path.basename(args.epub))[0]
    problem = zip_problem(args.epub)
    if problem:
        sys.exit(f"{problem}, more than an unpacker takes. Nothing was unpacked.")
    package = epubsource.Package(args.epub)
    placed = Placed(out, args.part, args.epub, "epub", from_run=args.from_run)
    os.makedirs(out, exist_ok=True)
    names = page_names(package)
    notes = []                           # (where, check, detail)

    # The pages: text as shipped, references moved.
    links_to_pages = {}
    for path, linear in package.spine:
        if path not in names:
            continue
        markup = package.read(path).decode("utf-8", errors="replace")
        rewritten = epubsource.rewrite_references(markup, path, names,
                                                  package.root)
        links_to_pages[path] = len(set(re.findall(
            r'href="([^"#]+\.html)', rewritten)))
        with open(P(out).source(names[path] + ".html"), "w",
                  encoding="utf-8") as fh:
            fh.write(rewritten)
        if not linear:
            notes.append((names[path] + ".html", "not-linear",
                          "the spine marks this file as outside the reading "
                          "order"))

    # Everything else the manifest names, where it sat, but a name a
    # program run in the part's folder may take for its own settings.
    pages = {p for p, _ in package.spine}
    refused = settings_names([
        posixpath.relpath(path, package.root or ".")
        for path, _kind, _props in package.manifest.values()
        if path not in pages and path not in (package.nav_path, package.ncx_path)])
    for path, kind, _props in package.manifest.values():
        if path in pages or path in (package.nav_path, package.ncx_path):
            continue
        try:
            data = package.read(path)
        except KeyError:
            notes.append((path, "missing-from-archive",
                          "the manifest names a file the archive lacks"))
            continue
        # Where it sat from the package's folder is where it goes in the
        # part's: one the manifest names above that folder, or by a path
        # from the archive's top, would land outside the part.
        relative = posixpath.relpath(path, package.root or ".")
        if outside_part(path) or outside_part(relative):
            notes.append((path, "unsafe-path",
                          "the manifest names it outside the package's folder, "
                          "so it would land outside the part; not written"))
            continue
        if relative in refused:
            notes.append((path, SETTINGS_NAME, refused[relative]))
            continue
        write_file(out, relative, data)
        shown = kind.startswith("image/") or relative.lower().endswith(
            IMAGE_EXTENSIONS) or "/images/" in "/" + relative.lower()
        if shown and epubsource.sniff(data) is None:
            notes.append((relative, "image-is-not-an-image",
                          f"declared {kind or 'nothing'}; begins "
                          + repr(data[:40].decode("latin-1").strip())))

    # The order, from the navigation.
    tree, named = contents_tree(package.outline(), names, notes)
    flagged = {}
    for path, count in links_to_pages.items():
        if len(names) >= 6 and count >= 0.6 * (len(names) - 1):
            flagged[names[path]] = ("links to most of the book: the book's "
                                    "own contents page? generate: toc "
                                    "writes one")
            notes.append((names[path] + ".html", "looks-like-contents",
                          f"links to {count} of {len(names)} pages; if it is "
                          "the book's own table of contents, 'generate: toc' "
                          "in contents replaces it"))
    unnamed = [names[p] for p, _ in package.spine
               if p in names and names[p] not in named]
    for page in unnamed:
        notes.append((page + ".html", "not-in-navigation",
                      "in the spine, named by no navigation entry; listed "
                      "at the end of contents"))

    meta = dict(package.metadata)
    meta["people"] = sort_people(package.people, notes)
    title = (meta["title"] or [os.path.basename(out)])[0]
    placed.write_project(project_yaml("unpack-epub.py from "
                                      + os.path.basename(args.epub), meta, tree,
                                      flagged, unnamed, title))
    write_report(P(out).report("unpack-report.csv"), notes, P(out).top())
    summarize(notes, out, len(names), placed)
    return 0


if __name__ == "__main__":
    # Started by a run: the programs it starts get the run's processor
    # time (lib/limits.py).
    import limits
    limits.inherit()
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

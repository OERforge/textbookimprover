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
import re
import sys
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import projectpaths  # noqa: E402

P = projectpaths.of
try:
    import bags
    import filekinds
    import limits
    import pagebreaks
    import unpacking
    import epubsource
    from unpacking import (SETTINGS_NAME, Placed, add_part_option, contents_tree,
                           generated_contents, going_on, lost_pages, note_unread,
                           outside_part, place_unnamed,
                           project_yaml, say_lost, settings_names, sort_people,
                           write_file, write_report, summarize, zip_problem)
except ImportError:
    sys.exit("Cannot find the library. It should be in a lib/ directory "
             "beside bin/.")

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")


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
    # Run by hand, the limits a run gives its programs, before anything is
    # read: what it's given may be anyone's (lib/limits.py).
    limits.by_hand(args, by_run=args.from_run, inside=unpacking.started_inside(args),
                   undone="Nothing was unpacked.")
    out = args.output or os.path.splitext(os.path.basename(args.epub))[0]
    # A pipe opens, and never ends where nobody writes to it.
    why = filekinds.special(args.epub)
    if why:
        sys.exit(f"{args.epub} can't be read as an EPUB: {why}. Nothing was unpacked.")
    # Read in a sandbox, by hand and in a run (unpacking.confined).
    code = unpacking.confined(__file__, args, [args.epub], out)
    if code is not None:
        return code
    problem = zip_problem(args.epub)
    if problem:
        sys.exit(f"{problem}, more than an unpacker takes. Nothing was unpacked.")
    try:
        package = epubsource.Package(args.epub)
    except bags.Unread as why:
        sys.exit(f"{args.epub} can't be read as an EPUB: {why}. Nothing was unpacked.")
    notes = []                           # (where, check, detail)
    pages = {path for path, _linear in package.spine}
    # A book a store sold with DRM: its pages' bytes are there to be read,
    # and are nobody's words.
    if pages & package.locked():
        sys.exit(f"{args.epub} is locked: its own encryption.xml says that its pages are "
                 "encrypted, as a store's DRM leaves them, so they can't be read. A copy "
                 "without DRM, from the publisher or a store that sells one, can be. Nothing "
                 "was unpacked.")
    # A page the archive lacks, or holds and can't be read, is left out
    # before any page is named or written, so that none links to it.
    lost = lost_pages(package.archive, [path for path, _linear in package.spine
                                        if path != package.nav_path], "the spine", notes)
    package.spine = [(path, linear) for path, linear in package.spine if path not in lost]
    names = epubsource.page_names(package)
    # The navigation document isn't a page: where a reader comes to it, in the
    # reading order or by a page's link, the run writes the book's contents in
    # its place, under a name of its own.
    linked = epubsource.page_names(package, contents=True)
    contents = linked.get(package.nav_path)
    wanted = contents is not None and (package.nav_path, True) in package.spine
    if not names:
        sys.exit(f"{args.epub} has no page that can be read"
                 + (f" ({next(iter(lost.values()))})" if lost else "")
                 + ". Nothing was unpacked.")
    # The order, from the navigation: read before anything's written too.
    unread = []
    outline = package.outline(unread)
    for path, why in unread:
        notes.append((path, "navigation-unread", f"{why}; the pages it doesn't give are in "
                      "contents in the spine's order"))
    placed = Placed(out, args.part, args.epub, "epub", from_run=args.from_run)
    os.makedirs(out, exist_ok=True)

    # The pages: text as shipped, references moved. The places the
    # navigation names in each, for those that aren't where it starts.
    links_to_pages, places, inside, covers, headings = {}, {}, {}, [], {}
    # The places the navigation says a printed page begins at, by page.
    printed = {}
    for called, path, place in package.page_list():
        printed.setdefault(path, []).append((unquote(place), pagebreaks.label(called)))
    unmarked = []
    for _depth, _title, path, fragment in outline:
        if fragment:
            places.setdefault(path, set()).add(fragment)
    for path, linear in package.spine:
        if path not in names:
            continue
        markup, why = epubsource.page_text(package.read(path))
        if why:
            notes.append((names[path] + ".html", *why))
        if path in places:
            found = epubsource.places_inside(markup)
            inside[path] = {place for place in places[path]
                            if place in found or unquote(place) in found}
        headings[names[path]] = epubsource.headings_of(markup)
        if path in printed:
            has = pagebreaks.marks(markup)
            unmarked += [(names[path] + ".html", place, number) for place, number in printed.pop(path)
                         if number and not has.get(place)
                         and (place or number not in has.values())]
        if package.cover and epubsource.shows_only(markup, path, package.cover):
            covers.append(names[path] + ".html")
        rewritten = epubsource.rewrite_references(markup, path, linked, package.root,
                                                  package.outside, package.nav_path)
        wanted = wanted or contents is not None and epubsource.names_page(rewritten, contents)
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
    refused = settings_names([
        epubsource.placed(path, package.root, package.outside)
        for path, _kind, _props in package.manifest.values()
        if path not in pages and path not in (package.nav_path, package.ncx_path)])
    for path, kind, _props in package.manifest.values():
        if path in pages or path in (package.nav_path, package.ncx_path):
            continue
        try:
            data = package.read(path)
        except bags.Unread as why:
            note_unread(package.archive, path, why, "the manifest", notes)
            continue
        # Where it sat from the package's folder is where it goes in the
        # part's, or in a folder of its own there where it sat outside that.
        relative = epubsource.placed(path, package.root, package.outside)
        if outside_part(path) or outside_part(relative):
            notes.append((path, "unsafe-path",
                          "its name would land it outside the part, as Windows reads it; "
                          "not written"))
            continue
        if relative in refused:
            notes.append((path, SETTINGS_NAME, refused[relative]))
            continue
        why = bags.length_problem(relative)
        if why:
            notes.append((path[:200], "name-too-long", f"{why}; not written"))
            continue
        write_file(out, relative, data)
        if relative.startswith(package.outside + "/"):
            notes.append((path, "outside-package",
                          "it isn't in the package document's folder; written as " + relative))
        shown = kind.startswith("image/") or relative.lower().endswith(
            IMAGE_EXTENSIONS) or "/images/" in "/" + relative.lower()
        if shown and epubsource.sniff(data) is None:
            notes.append((relative, "image-is-not-an-image",
                          f"declared {kind or 'nothing'}; begins "
                          + repr(data[:40].decode("latin-1").strip())))

    # A printed page's start that its page doesn't mark, for a run to mark.
    if unmarked and not os.path.lexists(P(out).source(pagebreaks.NAME)):
        write_file(out, pagebreaks.NAME, pagebreaks.written(unmarked))
        notes.append((pagebreaks.NAME, "printed-pages", f"the navigation lists {len(unmarked)} "
                      "printed page(s) at places the pages don't mark; the run marks each in what "
                      "it builds"))
    if printed:
        notes.append(("navigation", "printed-pages-elsewhere",
                      f"{sum(map(len, printed.values()))} printed page(s) are listed at no page of the "
                      "book, or by a kind of address no run follows, and are left out"))

    tree, named = contents_tree(outline, linked if wanted else names, notes,
                                lambda path, place: place in inside.get(path, ()))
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
    inside = {names[path] for path, found in inside.items() if found}
    order = [linked[path] for path, _linear in package.spine if path in names
             or wanted and path == package.nav_path]
    if wanted and contents not in order:
        # A page links to it, and the spine hasn't got it: first, or after
        # the cover.
        order.insert(int(order[0] + ".html" in covers), contents)
    unnamed = place_unnamed(tree, dict.fromkeys(order), named)
    # The rest of a chapter Calibre cut is the chapter's.
    rest = dict(going_on(tree, lambda page, before, first: page not in inside
                         and epubsource.cut_from(page, before, first, headings)))
    notes += [(page + ".html", "cut-from-the-page-before",
               f"Calibre cut it and {before}.html from one file, and the navigation doesn't name it: "
               "contents has it continue that page (continues: true), so they're one again")
              for page, before in rest.items()]
    for page in unnamed:
        if page == contents or page in rest:
            continue
        notes.append((page + ".html", "not-in-navigation",
                      ("in the spine, and the navigation names only places inside it; in "
                       if page in inside else "in the spine, named by no navigation entry; in ")
                      + "contents where the spine has it, with no title"))

    if wanted:
        called = package.contents_title()
        if (called or "").lower() == (package.metadata["title"] or [""])[0].lower():
            called = None
        generated_contents(tree, contents, called)
        notes.append((contents + ".html", "contents-page",
                      "the navigation document, which the book shows or links to as its contents: "
                      "'generate: toc' in contents writes the book's as it now is"))

    # The cover is a page here like any other, and a book built again has one
    # of its own only where a setting names the picture.
    cover = epubsource.placed(package.cover, package.root, package.outside) \
        if package.cover else None
    if cover and os.path.isfile(P(out).source(*cover.split("/"))):
        with open(P(out).source(*cover.split("/")), "rb") as fh:
            drawn = epubsource.sniff(fh.read(filekinds.HEAD)) in ("image/jpeg", "image/png")
        notes.append((cover, "cover", "the package names it as the book's cover: "
                      + (f"cover.image: src/{args.part}/{cover} in conversion.yaml makes it "
                         "the cover of an EPUB or a PDF built again" if drawn else
                         "saved as a JPEG or a PNG, which cover.image in conversion.yaml "
                         "takes, it can be the cover of an EPUB or a PDF built again")))
        notes += [(page, "cover-page", "it shows the cover and nothing else: take it out of "
                   "contents where cover.image is set, or the cover is there twice")
                  for page in covers]

    meta = dict(package.metadata)
    meta["people"] = sort_people(package.people, notes)
    # The numbers an agency gave the book, which an EPUB built again carries
    # as they are; the identifier is the run's own, and an XML name.
    meta.update(package.registered)
    for kind, name in (("isbn", "ISBN"), ("doi", "DOI")):
        if len(meta[kind]) > 1:
            more = len(meta[kind]) - 10
            notes.append(("identifiers", "more-than-one-" + kind,
                          f"the package gives {', '.join(meta[kind][:10])}"
                          + (f", and {more} more" if more > 0 else "")
                          + f"; the first is the book's {name} in project.yaml"))
    for value in package.misnumbered:
        notes.append(("identifiers", "not-what-it-says", f"{value[:200]} isn't an ISBN or a DOI, which "
                      "the package says it is (its form, or its check digit, is wrong), so it isn't "
                      "in project.yaml"))
    title = (meta["title"] or [os.path.basename(out)])[0]
    placed.write_project(project_yaml("unpack-epub.py from "
                                      + os.path.basename(args.epub), meta, tree,
                                      flagged, (), title))
    write_report(P(out).report("unpack-report.csv"), notes, P(out).top())
    say_lost(lost)
    summarize(notes, out, len(names), placed)
    return 0


if __name__ == "__main__":
    # Started by a run: the programs it starts get the run's processor
    # time (lib/limits.py).
    import limits
    limits.inherit()
    try:
        import unpacking
        sys.exit(limits.held(main, unpacking.take_out))
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

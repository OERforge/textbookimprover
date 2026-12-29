#!/usr/bin/env python3
"""
import-pages.py -- take chosen pages of another book into a part of this
project, each named with a prefix, the files they name with them.

    python3 bin/import-pages.py econ-3e.tiproj -d mybook --prefix econ --pages ch03 ch04
    python3 bin/import-pages.py econ-3e.tiproj -d mybook --prefix econ --pages-from pages.txt
    grep supply pages.txt | python3 bin/import-pages.py ../econ -d mybook --prefix econ --pages-from -

SOURCE is the other book: a project archive or a project's folder. Its
part (--from-part, book by default) gives the pages; this project's part
(--part, book by default) takes them. --pages names pages, by their
names (ch03) or their files' (ch03.md), or by a pattern (ch03-*);
--pages-from FILE reads more from a file, one a line, blank lines and
lines beginning with # passed over, and - reads them from standard
input. With neither, every page of the part is imported.

Page ch03 becomes P-ch03, its variants with it, and every file a page
names goes under the folder P/ at its own path. Each page's references
are rewritten as it's copied, a link to a page not imported made its
words, and the page is read back with Pandoc to check that only its
references changed (lib/importpages.py). Markdown, HTML, and Word pages
are imported; a LaTeX or an AsciiDoc page is refused.

The sidecars' rows for the imported pages are appended to the part's
sidecars, keyed for their new names, where the part's sidecar has no row
of that key. project.yaml isn't changed: project-imported.yaml beside it
proposes the book in based_on, the pages at the end of contents, and
their license. What was done is in output/reports/<part>/import-pages.csv.

--list says what would be done and writes nothing. --fetch completes a
thin archive first, as unpack-project.py --fetch does (--store,
--insecure-urls, and --no-sandbox as it takes them). --paranoid takes
the strictest of the options here (--trust-latex no, which is onlymath
for an import, --active-content refuse, the sandbox on, and https:
alone), and --dont-blame-ti the loosest, as convert.py's do
(lib/presets.py).

Pandoc reads the other book's pages as a run's programs run: in a
sandbox that shows it a copy of the page alone (bubblewrap, or else
Landlock; --no-sandbox reads without one, where neither can be had), and
under the limits convert.py gives them (--max-memory, --max-time,
--max-file-size, --max-processes), which this program takes for itself
too. The files copied with the pages are checked for active content in
the same kind of sandbox. A Word page's zip is held to a bag's limits
before Pandoc reads it, and the import to 4 GB in all.
--active-content refuse refuses a page, or a file copied with the pages
(an SVG, a PDF, a file served as a page, as a build checks a target's
files), holding what can run in a reader's browser, which allow, the
default, imports and names. A picture written as raw LaTeX in a form a
run reads as a picture (lib/rawfigure.py) is written into the page as a
Markdown one, and its file copied, each reported. A page's other raw
LaTeX, which a PDF's build runs and which could read your own files
there, and its formulas are held to --trust-latex LEVEL
(lib/latextrust.py, the check a merge and a build make too): onlysafe,
the default, takes formulas held to what math uses and raw LaTeX made of
the layout list's commands in their forms
(lib/latex-layout-commands.txt), each block kept reported; onlymath (or
no) the formulas alone; yes any raw LaTeX, refusing only what reads a
file or builds a command by a name the import knows, which can't be all
the way. A page holding what the level refuses isn't imported, each
named.

A book under a NoDerivatives license, or pages its licenses: entries put
under one, come in only where it's the holder's own work: where its
rights holders are this book's, as both books' settings give them
(lib/lineage.py), or where --holder NAME (the copyright holder you are or
act for) or --permission TEXT (or --permission-file FILE: the holder's
permission, as it should be printed) says so; otherwise the import stops,
naming both books' holders and licenses. The pages keep the other book's
license unless --relicense LICENSE names the one they take here, which
needs --holder or --permission. The statement goes into based_on and the
pages' licenses: entry, and the book prints it with the credit.

Nothing is written until every page, file, and path has been checked;
anything refused stops it with nothing written. Exits 0 when the pages
were imported (or, with --list, could be), 1 when anything was refused,
and 2 when the command line, a project, or a part can't be used.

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

import activecontent  # noqa: E402
import importpages  # noqa: E402
import latextrust  # noqa: E402
import limits  # noqa: E402
import lineage  # noqa: E402
import presets  # noqa: E402
import projectpaths  # noqa: E402

shown = projectpaths.shown


def names_from(path):
    """The page names a file (or standard input, for -) lists."""
    if path == "-":
        lines = sys.stdin.read().splitlines()
    else:
        with open(path, encoding="utf-8-sig") as fh:
            lines = fh.read().splitlines()
    return [line.strip() for line in lines
            if line.strip() and not line.strip().startswith("#")]


def fetcher(args):
    """What completes a thin archive, as unpack-project.py --fetch does,
    or None without --fetch."""
    if not args.fetch:
        return None
    import archives
    import fetching
    store = os.path.abspath(args.store) if args.store else None

    def fetch(data, manifest):
        wanted = fetching.wanted(data, manifest)
        for line in fetching.plan_lines(wanted, store, args.insecure_urls):
            print(line)
        try:
            fetching.complete(data, wanted, store=store, sandboxed=not args.no_sandbox,
                              insecure=args.insecure_urls)
        except fetching.Stop as error:
            raise archives.Stop(str(error))
        print(f"Fetched and checked {len(wanted)} file(s).")
    return fetch


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Take chosen pages of another book into a part of this project, each "
                    "named with a prefix, the files they name with them.")
    parser.add_argument("source", metavar="SOURCE",
                        help="the other book: a project archive or a project's folder")
    parser.add_argument("-d", "--dir", default=".", help="this project's folder (.)")
    parser.add_argument("--prefix", required=True, metavar="P",
                        help="what the imported pages' names begin with (P-ch03), and the "
                             "folder their files go under (P/)")
    parser.add_argument("--from-part", default="book", metavar="NAME",
                        help="the other book's part the pages are taken from (book)")
    parser.add_argument("--part", default="book", metavar="NAME",
                        help="this project's part the pages go into (book)")
    parser.add_argument("--pages", nargs="+", default=[], metavar="NAME",
                        help="the pages to import, by name, file name, or pattern (ch03-*)")
    parser.add_argument("--pages-from", metavar="FILE",
                        help="a file listing pages to import, one a line; - reads standard "
                             "input")
    parser.add_argument("--list", action="store_true",
                        help="say what would be done, and write nothing")
    parser.add_argument("--fetch", action="store_true",
                        help="complete a thin archive first, fetching what it lists by URL")
    parser.add_argument("--store", metavar="FOLDER",
                        help="where fetched files are kept by hash (with --fetch)")
    presets.add_options(parser)
    parser.add_argument("--insecure-urls", action="store_true", default=None,
                        help="take http: addresses and certificates that aren't valid (with "
                             "--fetch); each file is still checked")
    parser.add_argument("--no-sandbox", action="store_true", default=None,
                        help="read the other book's pages, and fetch, where neither "
                             "bubblewrap nor Landlock can keep Pandoc and the download apart")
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
    parser.add_argument("--active-content", choices=("refuse", "allow"), default=None,
                        metavar="HOW",
                        help="refuse a page, or a file copied with the pages, holding what "
                             "can run in a reader's browser; or allow it (the default), each "
                             "named. A build strips it (convert.py --active-content strip)")
    latextrust.add_option(
        parser,
        help="how far a page's LaTeX is taken: onlysafe (the default), formulas held to what "
             "math uses and raw LaTeX the layout list takes (lib/latex-layout-commands.txt); "
             "onlymath, or no, the formulas alone; yes, any raw LaTeX, but what reads a file "
             "or builds a command by a name the import knows, which no check can rule out "
             "all of; a page holding what the level refuses isn't imported")
    parser.add_argument("--relicense", metavar="LICENSE",
                        help="the license the imported pages take in this book, its SPDX "
                             "identifier (CC-BY-4.0); with --holder or --permission")
    parser.add_argument("--holder", metavar="NAME",
                        help="the copyright holder of the other book, whom you are or act "
                             "for: its pages are theirs to adapt and relicense")
    parser.add_argument("--permission", metavar="TEXT",
                        help="the holder's permission to adapt or relicense the pages, as "
                             "it should be printed")
    parser.add_argument("--permission-file", metavar="FILE",
                        help="as --permission, read from FILE")
    args = parser.parse_args()
    settled = presets.settle(args, {"trust_latex": "onlysafe"})
    if (args.store or "insecure_urls" in settled.explicit) and not args.fetch:
        print("--store and --insecure-urls are --fetch's. Nothing was imported.",
              file=sys.stderr)
        return 2
    for line in settled.lines():
        print(line, file=sys.stderr)
    # The limits first, so that every program the import starts has them,
    # Pandoc's reading of the other book's pages among them, and the import
    # itself its memory's (lib/limits.py).
    try:
        limits.Limits.given(args.max_memory, args.max_time, None, args.max_file_size,
                            args.max_processes).apply()
    except ValueError as error:
        print(f"{error}. Nothing was imported.", file=sys.stderr)
        return 2
    try:
        importpages.confine(sandboxed=not args.no_sandbox)
    except importpages.Stop as error:
        print(str(error), file=sys.stderr)
        return 2
    permission = args.permission or ""
    if args.permission_file:
        if args.permission:
            print("--permission and --permission-file both give the permission; give one of "
                  "them. Nothing was imported.", file=sys.stderr)
            return 2
        try:
            with open(args.permission_file, encoding="utf-8-sig") as fh:
                permission = fh.read(1 << 16)
        except (OSError, UnicodeDecodeError) as error:
            print(f"{shown(args.permission_file)} can't be read ({error}). Nothing was "
                  "imported.", file=sys.stderr)
            return 2
    relicense, statement, problems = lineage.rights_statement(
        args.relicense or "", args.holder or "", permission)
    if problems:
        print("; ".join(problems) + ". Nothing was imported.", file=sys.stderr)
        return 2
    why = importpages.prefix_problem(args.prefix)
    for part in (args.part, args.from_part):
        if not projectpaths.PART_NAME.match(part):
            why = why or (f"{shown(part)} isn't a part's name: a lowercase letter, then "
                          "lowercase letters, digits, - and _")
    if why:
        print(f"{why}. Nothing was imported.", file=sys.stderr)
        return 2
    names = list(args.pages)
    if args.pages_from:
        try:
            names += names_from(args.pages_from)
        except (OSError, UnicodeDecodeError) as error:
            print(f"{shown(args.pages_from)} can't be read ({error}). Nothing was imported.",
                  file=sys.stderr)
            return 2
        if not names:
            print(f"{shown(args.pages_from)} names no page. Nothing was imported.",
                  file=sys.stderr)
            return 2

    # This project: what a run checks before it writes (projectpaths.by_hand).
    given = args.dir
    if not os.path.isdir(given):
        print(f"{shown(given)} isn't a folder. Nothing was imported.", file=sys.stderr)
        return 2
    top = os.path.realpath(projectpaths.of(given).top())
    if not projectpaths.is_tree(top):
        print(f"{shown(top)} isn't a project laid out with a folder for each part under src/. "
              "Nothing was imported.", file=sys.stderr)
        return 2
    why = projectpaths.refused_root(top)
    if why:
        print(f"{shown(top)} can't be a project's folder: {why}. Nothing was imported.",
              file=sys.stderr)
        return 2
    why = projectpaths.refused_link(top, [args.part]) or projectpaths.outward_link(top)
    if why:
        print(f"{why}. Nothing was imported.", file=sys.stderr)
        return 1

    try:
        source = importpages.open_source(args.source, fetcher(args))
    except importpages.Stop as error:
        print(str(error), file=sys.stderr)
        return 2
    with source:
        try:
            dest_project = importpages._settings(top, shown(top))
        except importpages.Stop as error:
            print(str(error) + ". Nothing was imported.", file=sys.stderr)
            return 2
        for project, part, whose in ((source.project, args.from_part, source.label),
                                     (dest_project, args.part, "this project")):
            if importpages.part_kind(project, part) != "book":
                print(f"The part {shown(part)} of {whose} isn't a book's (project.parts: kind "
                      "slides); pages are imported from a book's part into a book's. Nothing "
                      "was imported.", file=sys.stderr)
                return 2
        folder = os.path.join(source.top, "src", args.from_part)
        if not os.path.isdir(folder) or os.path.islink(folder):
            print(f"{source.label} has no part {shown(args.from_part)} (src/"
                  f"{shown(args.from_part)}/). Nothing was imported.", file=sys.stderr)
            return 2
        pages = importpages.Pages(folder, importpages.passthrough(source.project))
        try:
            chosen = pages.choose(names)
        except importpages.Stop as error:
            print(str(error), file=sys.stderr)
            return 1
        if not chosen:
            print(f"The part {shown(args.from_part)} of {source.label} has no page. Nothing was "
                  "imported.", file=sys.stderr)
            return 1
        dest_pt = importpages.passthrough(dest_project) or "_pt"
        there = importpages.existing_prefix(top, args.part, args.prefix, dest_pt)
        if there:
            print(f"{shown(os.path.relpath(there, top))} is named with the prefix "
                  f"{shown(args.prefix)} already: an import never mixes its pages with a "
                  "part's own. Choose another prefix. Nothing was imported.", file=sys.stderr)
            return 1
        try:
            made = importpages.plan(source, top, args.from_part, args.part, chosen,
                                    args.prefix, no_active=settled.named(args, "active_content")
                                    if args.active_content == "refuse" else False,
                                    relicense=relicense, permission=statement,
                                    trust=args.trust_latex)
        except importpages.Stop as error:
            said = str(error)
            print(said + ("" if said.endswith((".", ")")) else ".") + " Nothing was imported.",
                  file=sys.stderr)
            return 2
    if made.refused:
        for what, why in made.refused:
            print(f"ERROR: {shown(what)}: {why}.", file=sys.stderr)
        print(f"{len(made.refused)} page(s) or file(s) can't be imported, as above. Leave them "
              "out with --pages, or put them right in the other book. Nothing was imported.",
              file=sys.stderr)
        return 1
    for rel, found in made.active.items():
        rows = [row for row in found if row[0] not in activecontent.NOTICES]
        kept = [row for row in found if row[0] in activecontent.NOTICES]
        if kept:
            print(f"NOTE: {shown(rel)} holds " + ", ".join(
                f"{what} ({count})" for what, count, _ in kept)
                + ", which --active-content refuse and strip list and keep.")
        if not rows:
            continue
        print(f"WARNING: {shown(rel)} {activecontent.holds([row[0] for row in rows])}: "
              + ", ".join(f"{what} ({count})" for what, count, _ in rows)
              + ". Build with --active-content refuse or strip to keep it from readers, or "
              "import with --active-content refuse to refuse it.")
    pages_count = sum(1 for r in made.rows if r[1] == "page imported")
    files_count = len(made.copied)
    rewritten = sum(1 for r in made.rows if r[1] == "reference rewritten")
    unlinked = sum(1 for r in made.rows if r[1] == "link made its words")
    rows_added = sum(len(rows) for _, rows, _ in made.appends.values())
    print(f"{pages_count} page(s) and {files_count} file(s) from {source.label}"
          + (" would be" if args.list else "") + f" imported as {shown(args.prefix)}-…, "
          f"{rewritten} reference(s) rewritten, {unlinked} link(s) to pages not imported made "
          f"their words, {rows_added} sidecar row(s) added.")
    for note in made.notes:
        print(f"NOTE: {note}")
    if args.list:
        for rel, what, before, after, note in made.rows:
            print(f"  {shown(rel)}: {what}: {shown(before)}"
                  + (f" -> {shown(after)}" if after else "") + (f" ({note})" if note else ""))
        if made.proposal is not None:
            print(f"{importpages.PROPOSAL} would be written beside project.yaml.")
        return 0
    try:
        projectpaths.claim_output(top, "Nothing was imported.")
        projectpaths.lock(top, "Nothing was imported.")
        report = importpages.write(made, top, args.part)
    except projectpaths.Refused as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"Written: {shown(os.path.relpath(report, top))}, what was done.")
    if made.proposal is not None:
        print(f"{importpages.PROPOSAL} is project.yaml with the book in based_on, the pages "
              "in contents, and their license where it isn't the project's: look it over, "
              "and put it in place of project.yaml.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

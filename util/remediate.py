#!/usr/bin/env python3
"""Write remediated copies of a book's Word files and hand-maintained HTML
pages, or of PowerPoint decks: the decisions made about each in the
sidecars written back into it, the rest of it left as it was
(lib/docxremediate.py, lib/htmlremediate.py, lib/pptxremediate.py).

    table-headers.py *.docx *.html --sidecar table-headers.csv --new new.csv \\
        --report report.csv --resolved resolved.json --resolved-html resolved-html.json
    remediate.py *.docx *.html --resolved resolved.json \\
        --resolved-html resolved-html.json --alt image-alt.csv \\
        --links bare-links.csv --language en --out remediated

    remediate.py *.pptx --alt image-alt.csv --table-headers table-headers.csv \\
        --slide-titles slide-titles.csv --reading-order reading-order.csv \\
        --language en --out remediated

convert.py does the same for a target with format: source, and holds a
Word file and a deck to the same size, by what its zip says its parts
unpack to (--max-document-size). Tables get
only what the sidecar declares, unless --include-guesses (Word only); a
deck's are read from the table-headers sidecar itself, by their keys.
An HTML page is read with the header pre-pass as convert.py reads it, so
--resolved-html comes from a pre-pass run over the pages' intermediates;
convert.py does that itself. Table captions only a run of convert.py
writes, since they depend on which table the filter gave each one to.

Copyright 2026 Robert Szarka
"""

import argparse
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
import docxremediate  # noqa: E402
import htmlremediate  # noqa: E402
import limits  # noqa: E402
import mdremediate  # noqa: E402
import pptxparse  # noqa: E402
import pptxremediate  # noqa: E402
import projectpaths  # noqa: E402
import bags  # noqa: E402
import sidecars  # noqa: E402

DECORATIVE = "[decorative]"


def word_too_large(path, most):
    """Why the Word file at path is more than a run reads of one, in
    words that follow "'s parts", or "" (limits.document_too_large): asked
    of its zip's directory, before a part is read. Raises what a file
    that isn't a zip Python can read does (bags.UNREAD_ZIP)."""
    with zipfile.ZipFile(path) as archive:
        return limits.document_too_large(archive, most)


def out_of_memory(path):
    """The line for a Word file or a deck whose copy ran out of memory: a
    copy reads every part of its file whole and then writes them, so one
    whose parts come to more than the memory holds ended this in a
    traceback, with no word of which file and no copy of the files after
    it. Said once the exception has ended, which holds the parts until
    then; nothing of the copy is left, a deck's being written beside its
    place and moved there."""
    try:
        with zipfile.ZipFile(path) as archive:
            size = (f", whose parts unpack to {bags.human_size(bags.declared(archive)[0])} "
                    "and are all read for a copy")
    except bags.UNREAD_ZIP:
        size = ""
    # The memory this may use is the limits' own share of the machine's;
    # no option of this tool's sets it.
    within = limits.memory_said().replace(" (--max-memory)", "")
    return f"remediate: {path} wasn't copied: this ran out of memory reading it{size}{within}."


def main(argv=None):
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="+",
                    help="Word files, HTML pages, Markdown files, and PowerPoint decks")
    ap.add_argument("--resolved", help="table-headers.py's --resolved file")
    ap.add_argument("--resolved-html", help="table-headers.py's --resolved-html file")
    ap.add_argument("--language", help="the book's language, for an HTML page with no lang, "
                    "or a deck with no default language")
    ap.add_argument("--alt", help="the image-alt sidecar")
    ap.add_argument("--links", help="the bare-links sidecar")
    ap.add_argument("--table-headers", help="the table-headers sidecar, for a deck's tables")
    ap.add_argument("--slide-titles", help="the slide-titles sidecar, for a deck's slides")
    ap.add_argument("--reading-order", help="the reading-order sidecar, for a deck's slides")
    ap.add_argument("--compat", action="store_true",
                    help="set compatibility mode 15, which Word's Accessibility "
                         "Checker needs according to guides for Word")
    ap.add_argument("--include-guesses", action="store_true",
                    help="write the census's guess for a table with no sidecar row too; "
                         "it then reads back as the file's own declaration")
    ap.add_argument("--repair-equations", action="store_true",
                    help="give Word's and PowerPoint's equations the characters they mean, as "
                         "the pipeline's math.repair_equations does")
    ap.add_argument("--max-document-size", metavar="SIZE",
                    help="what a Word file may unpack to in all, by what its zip says of its "
                         "parts, and a deck that unpacks to more than twice its own size (1G, "
                         "500M; 0 for no limit); by default 256M, as convert.py has it")
    ap.add_argument("--out", required=True, help="folder for the copies")
    args = ap.parse_args(argv)
    # The limits first: what this reads may come from anyone (lib/limits.py).
    try:
        given = limits.Limits.given(max_document_size=args.max_document_size)
    except ValueError as exc:
        sys.exit(f"remediate: {exc}")
    given.apply()
    most = given.document_size
    for path in (args.alt, args.links, args.table_headers, args.slide_titles, args.reading_order):
        said, why = sidecars.rewrite_as_utf8(path) if path else ([], None)
        if why:
            sys.exit(why)
        for line in said:
            print(line, file=sys.stderr)
    resolved, resolved_html = {}, {}
    if args.resolved:
        with open(args.resolved, encoding="utf-8") as fh:
            resolved = json.load(fh)
    if args.resolved_html:
        with open(args.resolved_html, encoding="utf-8") as fh:
            resolved_html = json.load(fh)
    alts, titles = docxremediate.alt_rows(args.alt), docxremediate.link_titles(args.links)
    page_alts, links = htmlremediate.alt_rows(args.alt), htmlremediate.link_rows(args.links)
    deck_alts, deck_tables = pptxremediate.alt_rows(args.alt), pptxremediate.header_rows(
        args.table_headers)
    slide_titles = pptxremediate.title_rows(args.slide_titles)
    deck_links = pptxremediate.link_rows(args.links)
    bad = []
    slide_orders = pptxremediate.order_rows(args.reading_order, bad)
    for key, token in bad:
        print(f"remediate: {args.reading_order}: the order for {key} isn't a list of shape ids "
              f"({token!r} isn't one); its slide is left as it is", file=sys.stderr)
    os.makedirs(args.out, exist_ok=True)
    totals, deck_totals = {}, {}     # every file's counts, and the decks' alone
    failed = 0
    for path in args.files:
        stem, ext = os.path.splitext(os.path.basename(path))
        out = os.path.join(args.out, os.path.basename(path))
        if os.path.abspath(out) == os.path.abspath(path):
            print(f"remediate: {path} would be overwritten; choose another --out", file=sys.stderr)
            return 2
        if ext.lower() == ".docx":
            try:
                large = word_too_large(path, most)
            except bags.UNREAD_ZIP as exc:
                print(f"remediate: {path} can't be read as a Word file: "
                      f"{bags.why_unread(exc)}; not copied",
                      file=sys.stderr)
                failed += 1
                continue
            if large:
                print(f"remediate: {path}'s parts {large} Not copied.", file=sys.stderr)
                failed += 1
                continue
            try:
                counts = docxremediate.remediate(
                    path, out, resolved.get(stem, []), alts.get(stem, {}), titles, args.compat,
                    args.include_guesses, replacements={u: r for u, (r, _) in links.items() if r},
                    language=args.language, equations=args.repair_equations)
            except (ValueError, *bags.UNREAD_ZIP) as exc:
                print(f"remediate: {path} can't be read as a Word file: "
                      f"{bags.why_unread(exc, 'one of its parts')}; not copied",
                      file=sys.stderr)
                failed += 1
                continue
            except MemoryError:
                counts = None       # said below, once what was read is let go
            if counts is None:
                print(out_of_memory(path), file=sys.stderr)
                failed += 1
                continue
        elif ext.lower() in (".html", ".htm", ".md"):
            try:
                if ext.lower() == ".md":
                    counts = mdremediate.remediate(path, out, page_alts, links, [],
                                                   args.language)
                else:
                    counts = htmlremediate.remediate(path, out, resolved_html.get(stem, []),
                                                     page_alts, links, args.language)
            except UnicodeDecodeError as exc:
                print(f"remediate: {path} isn't UTF-8 ({exc}); not copied", file=sys.stderr)
                failed += 1
                continue
        elif ext.lower() == ".pptx":
            problems, counts = [], None
            try:                # as a run reads a deck before it writes its copy
                pptxparse.read(path, most=most)
                read = True
            except pptxparse.TooLarge as exc:
                print(f"remediate: {path}'s parts {exc} Not copied.", file=sys.stderr)
                failed += 1
                continue
            except MemoryError:
                read = False        # said below, once what was read is let go
            except Exception as exc:
                print(f"remediate: {path} can't be read as a PowerPoint deck: {exc}; not copied",
                      file=sys.stderr)
                failed += 1
                continue
            try:
                counts = read and pptxremediate.remediate(
                    path, out, deck_alts, deck_tables, slide_titles, args.language,
                    orders=slide_orders, problems=problems, links=deck_links,
                    equations=args.repair_equations)
            except MemoryError:
                counts = None
            if not read or counts is None:
                print(out_of_memory(path), file=sys.stderr)
                failed += 1
                continue
            for key, why in problems:
                print(f"remediate: the reading order for {key} isn't written: {why}",
                      file=sys.stderr)
            try:                # read back, as a run reads its copies back
                pptxparse.read(out)
            except Exception as exc:
                print(f"remediate: the copy of {path} can't be read back: {exc}", file=sys.stderr)
                failed += 1
        else:
            print(f"remediate: {path} isn't a Word file, an HTML page, Markdown, or a "
                  "PowerPoint deck; left out", file=sys.stderr)
            continue
        for key, n in counts.items():
            totals[key] = totals.get(key, 0) + n
            if ext.lower() == ".pptx":
                deck_totals[key] = deck_totals.get(key, 0) + n
    print("remediate: %d file(s): %d table(s) with header rows, %d with a header column, "
          "%d skipped as not the table the pre-pass saw, %d left to their guess; %d image(s) "
          "described, %d marked decorative; %d link title(s); compatibility mode set in %d."
          % (len(args.files), totals.get("header_rows", 0), totals.get("header_columns", 0),
             totals.get("skipped", 0), totals.get("undecided", 0), totals.get("described", 0),
             totals.get("decorative", 0),
             totals.get("links", 0), totals.get("compat", 0)), file=sys.stderr)
    if totals.get("layout_tables") or totals.get("layout_undone"):
        print("remediate: %d table(s) marked as a layout table, %d layout table(s) made a "
              "data table." % (totals.get("layout_tables", 0), totals.get("layout_undone", 0)),
              file=sys.stderr)
    if totals.get("layout_unwritten"):
        print("remediate: %d layout table decision(s) not written into a Word file: Word "
              "records nothing of a layout table." % totals["layout_unwritten"], file=sys.stderr)
    if any(p.lower().endswith(".pptx") for p in args.files):
        print("remediate: slides: %d slide(s) given the heading they show as their title, in "
              "place, %d title(s) added above their slides, %d slide(s) put in "
              "the reading order given, %d title(s) given in place of one another slide has, "
              "%d deck(s) given the language as their default, %d given a title in the file's "
              "properties; %d bare link(s) given a replacement; %d equation(s) repaired; %d "
              "thing(s) PowerPoint couldn't read put right."
              % (deck_totals.get("titles_in_place", 0), deck_totals.get("titles", 0),
                 deck_totals.get("orders", 0),
                 deck_totals.get("retitled", 0), deck_totals.get("language", 0),
                 deck_totals.get("core_title", 0), deck_totals.get("replaced", 0),
                 deck_totals.get("equations_repaired", 0), deck_totals.get("repaired", 0)),
              file=sys.stderr)
        if deck_totals.get("titles_kept"):
            print("remediate: slides: %d slide-titles row(s) not used: each is for a slide with a "
                  "title of its own that no other slide in its deck has, which the copy keeps."
                  % deck_totals["titles_kept"], file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

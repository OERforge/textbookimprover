#!/usr/bin/env python3
"""
unpack-cnx.py -- turn a book written in CNXML, as OpenStax writes its
books and the Connexions archive keeps its own, into a directory
convert.py can convert.

    python3 unpack-cnx.py osbooks-principles-economics-bundle --list
    python3 unpack-cnx.py osbooks-principles-economics-bundle \\
        --book principles-economics-3e -o ~/books/econ

The repository is a clone of one of OpenStax's osbooks-* repositories or
of a cnx-user-books one, or any directory in their layout. A repository
holding several books (a "bundle") needs --book; --list names them.

What's written:

  - one .html per page of the book as OpenStax publishes it: its sections,
    each chapter's introduction and end-of-chapter pages, the answer key,
    references, and index, named as OpenStax names them, numbered, and
    linked, as their "baking" makes them (see lib/cnx/); a table that
    only lays things out a layout table (role="presentation"), as
    OpenStax's own HTML marks it: a worked example's steps in the
    dev-math books and College Algebra with Corequisite Support, a
    grid of key terms in Physics, and a Key Equations table, a
    formula's name beside it, and a box of one cell in any book; and a
    note headed by its kind and its own title in one heading ("Big
    Picture: A Global Culture?") and, without --no-boxes, made a box
    (class box), which every format draws with a border or rules;
  - the media those pages use, under media/;
  - project.yaml, with the book's title, language, license, and contents;
  - for an OpenStax book, conversion.yaml with the footer OpenStax asks
    every page to carry, in its words, footnotes numbered through each
    chapter, the PDF's page, and the words its captions open with where
    they aren't Figure and Table; and pdf-layout.yaml, that page:
    OpenStax's paper and margins, with 12pt type on lines 1.5 times its
    size apart, set ragged right;
  - table-captions.csv, a description for each table whose caption is
    only its label, from the summary OpenStax wrote for it where it says
    something ("No Summary" doesn't), one that reads the table out named
    in the report, and cnx-table-summaries.csv, every summary;
  - unpack-report.csv, what the unpacking noticed and didn't decide.

A newer OpenStax book keeps many of its exercises (a section's
"Knowledge Check", say) in OpenStax's exercise bank rather than its
repository. They're fetched from the bank's public API
(exercises.openstax.org) the first time a book is unpacked and kept in a
cache, ~/.cache/textbookimprover/cnx-exercises by default, so later runs
need no network; --offline uses the cache alone. An exercise the cache
has isn't fetched again, so a change OpenStax makes to it later isn't
seen until --update-exercises asks the bank for each of the book's
exercises again and writes the newer ones over the cache's copies. Where
the bank keeps an exercise's answers private, its question comes without
them, and the report says so.

It reads the repository in a sandbox with no network, as every unpacker
does, so run by hand it has the exercises fetched first, by a program that
isn't shown the book (in_sandbox).

The repository is read, never written. Needs lxml (python3-lxml).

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
import json
import os
import shlex
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import projectpaths  # noqa: E402

P = projectpaths.of
try:
    import lxml  # noqa: F401
    import limits
except ImportError:
    sys.exit("unpack-cnx.py needs lxml: sudo apt install python3-lxml "
             "(or pip install lxml).")
try:
    from cnx.exercises import TOKEN_VARIABLE, Bank, cache_named, default_cache
    from cnx.repo import PLAIN_NAME, Repo
    from cnx.unpack import unpack
    import bankfetch
    import fetching
    import unpacking
    from unpacking import Placed, add_part_option
except ImportError:
    sys.exit("Cannot find the library. It should be in a lib/ directory "
             "beside bin/.")


def not_cached(args, repo, book, bank):
    """What to say of the exercises and pictures --offline left out because
    the cache hasn't them, and what puts them in; or None. A run always
    gives --offline, and prints only an unpacker's NOTE and WARNING lines,
    so this is one line, and where a run learns it at all. Each is counted
    once, as util/fetch-exercises.py counts what it fetches: an exercise
    or a picture shown in two places is one to fetch. TextbookImprover's
    own programs are named by their paths from its folder, as other
    messages name a tool, and the default cache by the words that find
    it (cache_named): neither by its whole path, which a run's reader has
    no call to learn, and no variable is assumed that a person may not
    have set."""
    exercises = len(bank.failures)
    pictures = len(bank.pictures_lacking)
    if not bank.offline or bank.asked_apart or not (exercises or pictures):
        return None
    top, repository = os.path.realpath(args.output or book.slug), os.path.realpath(args.repository)
    inside = os.path.commonpath([top, repository]) == top
    if args.from_run and not inside:
        # Unpacked again beside the project, to record what its upstream
        # held: the part's own pages aren't these, and aren't to be emptied.
        return None
    left = []
    if exercises:
        left.append(f"{exercises} of the book's exercises, each a sentence saying so on its page")
    if pictures:
        left.append(f"{pictures} of the pictures its exercises show")
    if args.from_run:
        how = ("A run asks nothing of the network. bin/fetch-project.py, run from the project's "
               f"folder, fetches them; then empty src/{args.part}/, keeping the folder itself, "
               "and run again. A change made to a page there goes with it.")
    else:
        given = []
        if len(repo.books) > 1:
            given.append(f"--book={book.slug}")
        if args.exercises_cache:
            given.append(f"--exercises-cache={args.exercises_cache}")
        given.append(args.repository)
        how = ("To put them in, unpack the book into a new folder without --offline, or fetch "
               "them first with util/fetch-exercises.py, given: " + shlex.join(given))
    return ("WARNING: not in the cache of OpenStax's exercise bank "
            f"({cache_named(args.exercises_cache)}), and so left "
            "out of the pages: " + ", and ".join(left) + ". " + how)


def in_sandbox(kind, args):
    """Unpack the book in a sandbox of kind (unpacking.sandbox_for's): the
    exit code. A run names the folder to write and asks nothing of the
    network, so the unpacker is started again inside and that's all. By
    hand, two things of the book are wanted before that, and nothing of
    the repository is read out here for either: the book's name, which
    names the folder where -o doesn't, is read by the unpacker started
    inside for it alone; and the exercises the cache lacks are found in a
    sandbox with no network and fetched in one that isn't shown the book
    (bankfetch.for_book), so that the unpacking takes them from the cache."""
    given, cache = [args.repository], args.exercises_cache or default_cache()
    # Which of the cache's folders is read goes by whether there's a token,
    # which itself is for the bank alone.
    token = {TOKEN_VARIABLE: "one"} if os.environ.get(TOKEN_VARIABLE) else None

    def start(out, *more, also=()):
        return unpacking.start_inside(kind, __file__, given, out, also=[cache, *also],
                                      more=more, variables=token)

    if args.list or args.from_run or args.offline and args.output:
        return start(None if args.list else args.output)
    named, told = (projectpaths.mkdtemp(prefix="textbookimprover-cnx-") for _ in range(2))
    try:
        code = start(named, "--name-to", os.path.join(named, "book"))
        if code:
            return code
        slug = name_read(os.path.join(named, "book"))
        out, more, also = args.output or slug, [], []
        if not args.output:
            unpacking.refuse_folder(out)
            more += ["-o", out]
        unpacking.refuse_occupied(out, args.part)
        if not args.offline:
            try:
                became = bankfetch.for_book(args.repository, slug, args.exercises_cache,
                                            args.update_exercises)
            except fetching.Stop as error:
                sys.exit(f"{error} Nothing was unpacked.")
            also = [os.path.join(told, "exercises.json")]
            with open(also[0], "w", encoding="utf-8") as fh:
                json.dump(became, fh)
            more += ["--fetched", also[0]]
        return start(out, *more, also=also)
    finally:
        for folder in (named, told):
            shutil.rmtree(folder, ignore_errors=True)


def name_read(path):
    """The book's name the unpacker inside wrote (--name-to), itself a file
    and no link, and held to a plain name again: what wrote it had read
    the repository."""
    try:
        with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK),
                  encoding="utf-8") as fh:
            name = fh.read(200)
    except (OSError, ValueError):
        name = ""
    if not PLAIN_NAME.match(name):
        sys.exit("The book's name couldn't be read. Nothing was unpacked.")
    return name


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Unpack a book written in CNXML (an OpenStax osbooks-* "
                    "or cnx-user-books repository) into HTML pages and a "
                    "project.yaml for convert.py.")
    parser.add_argument("repository",
                        help="the repository's directory (a git clone)")
    parser.add_argument("--book", help="the book's slug, when the "
                        "repository holds more than one")
    parser.add_argument("--list", action="store_true",
                        help="list the repository's books and stop")
    parser.add_argument("-o", "--output",
                        help="directory to write (default: the book's slug)")
    parser.add_argument("--exercises-cache", metavar="DIR",
                        help="where exercises from OpenStax's exercise bank "
                        f"are kept (default: {default_cache()})")
    parser.add_argument("--offline", action="store_true",
                        help="don't fetch exercises; use the cache alone")
    parser.add_argument("--update-exercises", action="store_true",
                        help="ask the bank again for each exercise the book "
                        "embeds, which the cache's copy otherwise stands in "
                        "for, and write a newer version over the cache's copy "
                        "(needs the network)")
    parser.add_argument("--no-boxes", action="store_true",
                        help="don't make the book's notes boxes (class box), "
                        "which every format draws with a border or rules")
    # What in_sandbox gives the unpacker it starts: where to write the name
    # of the book, and stop; and what became of the exercises it fetched.
    parser.add_argument("--name-to", metavar="FILE", help=argparse.SUPPRESS)
    parser.add_argument("--fetched", metavar="FILE", help=argparse.SUPPRESS)
    add_part_option(parser)
    args = parser.parse_args()
    # Run by hand, the limits a run gives its programs, before anything is
    # read: what it's given may be anyone's (lib/limits.py).
    limits.by_hand(args, by_run=args.from_run, inside=unpacking.started_inside(args),
                   undone="Nothing was unpacked.")
    if args.offline and args.update_exercises:
        parser.error("--update-exercises asks the bank, which --offline "
                     "doesn't: give one or the other")
    # Read in a sandbox, by hand and in a run (unpacking.confined). Listing
    # a repository's books writes nothing.
    kind = unpacking.sandbox_for(args, [args.repository], None if args.list else args.output)
    if kind is not None:
        return in_sandbox(kind, args)
    try:
        repo = Repo(args.repository)
    except ValueError as exc:
        sys.exit(str(exc))
    if args.list:
        for book in repo.books:
            style = f"  (style: {book.style})" if book.style else ""
            print(f"{book.slug}{style}")
        return 0
    try:
        book = repo.book(args.book)
        book.collection         # read now, before anything's fetched or written
        if args.name_to:
            with open(args.name_to, "w", encoding="utf-8") as fh:
                fh.write(book.slug)
            return 0
    except LookupError as exc:
        # In a run nobody typed the command, so the words say where a
        # project names the book.
        sys.exit(str(exc) + (f". The from of the part {args.part} names one in project.yaml, "
                             "with unpacker: cnx and options: "
                             f"[\"--book={repo.books[0].slug}\"], for the first of them."
                             if args.from_run and repo.books else ""))
    except ValueError as exc:
        sys.exit(str(exc))
    # Fetched as it unpacks (--no-sandbox): said before anything's written.
    link = None if args.offline or args.fetched else bankfetch.linked(
        args.exercises_cache or default_cache())
    if link:
        sys.exit(f"{link} Nothing was unpacked.")
    out = args.output or book.slug
    placed = Placed(out, args.part, args.repository, "cnx",
                    ([f"--book={args.book}"] if args.book else [])
                    + (["--update-exercises"] if args.update_exercises else [])
                    + (["--no-boxes"] if args.no_boxes else []), from_run=args.from_run)
    placed.only_book = book.slug if len(repo.books) == 1 else None
    bank = Bank(cache=args.exercises_cache, offline=args.offline or bool(args.fetched),
                update=args.update_exercises)
    if args.fetched:
        bank.told(args.fetched)
    result = unpack(args.repository, out, book.slug, bank=bank,
                    boxes=not args.no_boxes, placed=placed)
    how = (f"baked as OpenStax bakes style {result.style!r}" if result.baked
           else "not baked: numbered within each page")
    print(f"{result.pages} page(s), {result.media} media file(s), and "
          f"project.yaml written to {placed.where}/ ({how})."
          if not args.part else
          f"{result.pages} page(s) and {result.media} media file(s) written to "
          f"{placed.where}/, a part of the project {out}/ ({how}).")
    if result.boxes:
        print(f"{result.boxes} note(s) made boxes (class box), which every "
              "format draws with a border or rules; --no-boxes leaves them "
              "unboxed.")
    one = result.merged_titles + result.kind_alone + result.title_alone
    if one:
        print(f"{one} note(s) that baking headed by their kind and, under it, "
              "their own title are headed by one heading: "
              f"{result.merged_titles} by both"
              + (f" (\"{result.merged_example}\")"
                 if result.merged_example else "")
              + f", {result.kind_alone} by their kind alone, their "
              f"title only repeating it, and {result.title_alone} by their "
              "title alone, which opens with their kind.")
    if result.exercises or result.exercises_missing:
        print(f"{result.exercises} exercise(s) from OpenStax's exercise bank"
              + (f"; {result.exercises_missing} couldn't be had"
                 if result.exercises_missing else "")
              + f" (cache: {bank.cache}).")
    warning = not_cached(args, repo, book, bank)
    if warning:
        print(warning, file=sys.stderr)
    if args.update_exercises:
        cached = len(bank.updated) + len(bank.unchanged) + len(bank.not_updated)
        missing = len(bank.asked & set(bank.failures))
        fetched = len(bank.asked) - cached - missing
        parts = [f"{len(bank.updated)} newer, written over the cache's copy",
                 f"{len(bank.unchanged)} at the cache's version"]
        if bank.not_updated:
            parts.append(f"{len(bank.not_updated)} not updated, the bank's not "
                         "newer or not to be had (exercise-not-updated in "
                         "unpack-report.csv)")
        line = (f"--update-exercises: {cached} of the book's {len(bank.asked)} "
                "exercise(s) in the cache, asked of the bank again: "
                + "; ".join(parts) + ".")
        if fetched or missing:
            line += (f" {fetched + missing} not in the cache: {fetched} fetched as "
                     f"on a first unpacking, {missing} not to be had.")
        print(line)
    if result.exercise_formulas_rewritten:
        print(f"{result.exercise_formulas_rewritten} of their formulas, "
              "written for MathJax in forms Pandoc's TeX reader doesn't "
              "take ({\\rm km}, \\over, a bare % or $), read once those "
              "were written as LaTeX writes them.")
    if result.prefilled:
        print(f"table-captions.csv: {result.prefilled} description(s) from "
              "the tables' summaries, for tables whose caption is their "
              "label alone or that have none, drafted for review.")
    if result.summaries_read_out:
        print(f"{result.summaries_read_out} of them read the table out, a row or a "
              "cell at a time (\"Two rows and five columns. The first row is "
              "labeled...\"), which a screen reader hears before the table itself: "
              "each is a table-summary-reads-out row of the report, to put what the "
              "table shows in its place in table-captions.csv.")
    if result.empty_summaries:
        print(f"{result.empty_summaries} table summary(ies) say nothing "
              "(\"No Summary\", \".\", and the like), so no description was drafted "
              "from them.")
    if result.formula_steps:
        print(f"{result.formula_steps} formula(s) of a worked example's steps or of lines "
              "labeled in words, each row's words in a column of their own beside its "
              "math, set as layout tables (class formula-steps), the words text that "
              "wraps in its column.")
    if result.layout_tables:
        print(f"{result.layout_tables} table(s) that only lay things out (a worked "
              "example's steps, a Key Equations table, a grid of terms, a box of one "
              "cell, a form of blank lines, pictures with their labels, a matching "
              "exercise, an inquiry organizer) marked as layout tables "
              "(role=\"presentation\"), which ask for no description.")
    counts = {}
    for _where, check, _detail in result.notes:
        counts[check] = counts.get(check, 0) + 1
    for check, count in sorted(counts.items()):
        print(f"  {count:5d}  {check}")
    if result.notes:
        print(f"Details in {P(out).report('unpack-report.csv')}.")
    placed.finish()
    print(f"Next: python3 bin/convert.py -d {shlex.quote(out)} builds it.")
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

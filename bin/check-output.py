#!/usr/bin/env python3
"""
check-output.py -- report what is wrong with the pages, EPUBs, PDFs, and
PowerPoint files a run wrote, using nothing but Python.

    check-output.py --pages LIST --report output-check.csv [--epub FILE ...]
    check-output.py page1.html page2.html ...
    check-output.py --epub book.epub
    check-output.py --pptx deck.pptx

Runs at the end of convert.py over the pages of this run and any EPUB
built from them, and writes the findings to a report beside the other
reports. The run is not stopped by a finding: the output exists, and
the report is the list to work through. With no findings the report is
removed, so the file existing is the signal (notes from --wcag, below,
keep it, though the summary's verdict leaves them out).

The checks are in lib/outputcheck.py: links and fragments that resolve
to nothing, images with no alt attribute, headings that skip a level,
duplicate ids, tables with neither header cells nor a caption, pages
with no language or title, and an EPUB whose manifest, spine, and
archive disagree or whose package document lacks the metadata every
EPUB needs; media set to start by itself, as a note; and a PowerPoint file a deck's pptx target wrote as a
PowerPoint deck is checked (lib/pptxcheck.py). They are not epubcheck,
the Nu HTML checker, or Ace, which know their specifications in full.
epubcheck and the Nu checker are run as well when they are installed --
named by EPUBCHECK_JAR and VNU_JAR, or as commands on the path -- and
their findings go into the same report with the tool's own message id
as the check; --quick skips them, and veraPDF and Ace, and convert.py
--quick passes it on.

--wcag checks against WCAG's machine-testable criteria too, WCAG 2.1 AA
unless --wcag-version and --wcag-level choose another version and level,
and what it finds is a note, never an error, which the summary counts
apart from the verdict:

- each HTML page, presentation, and EPUB's content document, with
  axe-core's rules, in Playwright's Chromium, locked down: off the
  network, sandboxed, nothing served but the folder (or the EPUB), and
  the page's own scripts blocked, except a presentation's that are
  TextbookImprover's own (lib/axecheck.py, lib/lockedbrowser.py).
  --best-practice adds axe-core's best practices. Without Playwright,
  the summary says so, and the rest runs as before.
- each PDF, with veraPDF's WCAG 2.2 machine profile, and the WCAG modules
  its release lacks, from the folder VERAPDF_WCAG names
  (docs/installation.md). The checks are experimental and wrong at
  times, and since veraPDF without the modules passes the profile's own
  rules without checking them, and says nothing of it, a probe of its
  own in the same run says whether they loaded, and the summary warns
  when they didn't. Each rule a PDF fails is one note, with how many of
  its checks failed and on which pages; a rule for a criterion beyond
  the version and level is left out, and counted.
- each EPUB, with DAISY's Ace, when it's installed, named by ACE or a
  command on the path (lib/acecheck.py): its own checks of the package
  and the content documents, each a note; its axe-core results, which
  are the rules above, left out and counted.

--verbose makes each element axe-core names, and each check veraPDF
failed, a note of its own, with what the page or the PDF has there (an
element's markup, a link's address, the line repeated characters are
on), and lists them in the summary. Given nothing to check, --wcag runs
the probes alone, axe-core's, veraPDF's, and Ace's, which checks the
setup.
convert.py and audit.py pass the flags on.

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
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import acecheck  # noqa: E402
import axecheck  # noqa: E402
import filekinds  # noqa: E402
import outputcheck  # noqa: E402
import pdfcheck  # noqa: E402
import playwrightenv  # noqa: E402
import projectpaths  # noqa: E402
import pptxcheck  # noqa: E402
import pptxparse  # noqa: E402
import findings as findings_lib  # noqa: E402
import limits  # noqa: E402
import wcag  # noqa: E402


def stop(why):
    """Say why the check can't run as it was asked to, and end, before a
    report is written or an earlier one taken away."""
    print(f"ERROR: {why} Nothing was checked.", file=sys.stderr)
    sys.exit(2)


def read_named(option, path, read):
    """What read makes of the file an option names, a list or a page's
    document, as text. One that isn't there, or that isn't what the option
    takes, stops the check."""
    if filekinds.special(path):
        # A pipe opens, and never ends where nobody writes to it.
        stop(f"{path}, the file {option} names, can't be read: {filekinds.special(path)}.")
    try:
        with open(path, encoding="utf-8") as fh:
            return read(fh)
    except OSError as error:
        why = f"can't be read ({error.strerror or error})"
    except UnicodeDecodeError:
        why = "isn't UTF-8 text"
    except ValueError as error:
        why = str(error)
    stop(f"{path}, the file {option} names, {why}.")


def documents_of(fh):
    """--documents' file: each page's document, by the page's name."""
    try:
        found = json.load(fh)
    except (json.JSONDecodeError, RecursionError) as error:
        raise ValueError(f"isn't JSON ({error})") from None
    if not isinstance(found, dict) or not all(isinstance(v, str) for v in found.values()):
        raise ValueError("isn't a JSON object of each page's document, {page: name}")
    return found


def refuse_folders(pages, files, report):
    """Stop where a folder is given for a file: the pages, each of files,
    [(its option, its path)], and the report, which would otherwise end the
    check in a traceback, the report's after all of it had run."""
    for path in pages:
        if os.path.isdir(path):
            inside = shlex.quote(path.rstrip(os.sep) or os.sep).rstrip(os.sep) + os.sep
            stop(f"{path} is a folder, and check-output.py checks the files it's given: name "
                 f"its pages ({inside}*.html), or give the folder to audit.py, which checks "
                 "each file in it.")
    for option, path in files:
        if os.path.isdir(path):
            stop(f"{path} is a folder, and {option} names a file.")
    if report and os.path.isdir(report):
        stop(f"{report} is a folder, and --report names the file the findings are written to.")
    if report and not os.path.isdir(os.path.dirname(report) or "."):
        stop(f"The folder of the report --report names, {os.path.dirname(report)}, isn't there.")


def there(paths, said=True):
    """The files of paths that are there and can be opened, each of the
    others with a line saying so: a name mistyped was passed by without a
    word, and its check found nothing. said False: one that isn't there is
    passed by, as a list a run wrote may name a page it left out."""
    out = []
    for path in paths:
        why = outputcheck.unopened(path)
        if why is None:
            out.append(path)
        elif said or os.path.lexists(path):
            print(f"NOTE: {path} isn't checked: {why}.", file=sys.stderr)
    return out


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Check the pages, EPUBs, PDFs, and PowerPoint files a run wrote.")
    parser.add_argument("pages", nargs="*", help="HTML pages to check")
    parser.add_argument("--pages", dest="pages_file",
                        help="a file listing pages, one per line; a "
                             ".filtered.json name stands for its .html")
    parser.add_argument("--epub", action="append", default=[],
                        help="an EPUB to check (repeatable)")
    parser.add_argument("--pdf", action="append", default=[],
                        help="a PDF to check (repeatable)")
    parser.add_argument("--pptx", action="append", default=[],
                        help="a PowerPoint file to check (repeatable)")
    parser.add_argument("--documents",
                        help="a JSON file naming each page's document, {page: name}: one alt "
                             "text on different images is looked for within a document, and "
                             "the pages are one without it")
    parser.add_argument("--authored", action="append", default=[], metavar="FOLDER",
                        help="a folder whose pages and EPUBs are copies of the book's own "
                             "(a source target's), where alt=\"\" is the author's word that a "
                             "picture is decorative (repeatable)")
    parser.add_argument("--report", help="write findings here as CSV")
    parser.add_argument("--quick", action="store_true",
                        help="skip epubcheck, the Nu checker, veraPDF, and Ace "
                             "even if installed")
    parser.add_argument("--wcag", action="store_true",
                        help="check against WCAG's machine-testable criteria too: axe-core "
                             "on each page, presentation, and EPUB's content document, in "
                             "Playwright's Chromium, locked down, veraPDF's WCAG 2.2 "
                             "machine profile on each PDF, with its WCAG modules from "
                             "VERAPDF_WCAG, and DAISY's Ace on each EPUB, when it's "
                             "installed; what they find is a note, never an error; with "
                             "nothing else to check, check the setup")
    wcag.add_choices(parser)
    acecheck.add_option(parser)
    # convert.py's own way of starting the check, which has the run's limits.
    parser.add_argument("--from-run", action="store_true", help=argparse.SUPPRESS)
    limits.add_options(parser)
    parser.add_argument("--verbose", action="store_true",
                        help="with --wcag, a note for each element axe-core names and each "
                             "check veraPDF failed, listed in the summary too, with what the "
                             "page or the PDF has there (an element's markup, a link's "
                             "address), where each rule's are otherwise counted in one")
    args = parser.parse_args()
    projectpaths.name_from_project()
    # Run by hand, the limits a run gives its programs, before anything is
    # read, for the validators and the browser it starts too: what it's
    # given may be anyone's (lib/limits.py).
    limits.by_hand(args, by_run=args.from_run, undone="Nothing was checked.")

    listed = []
    if args.pages_file:
        for line in read_named("--pages", args.pages_file, list):
            line = line.strip()
            if line.endswith(".filtered.json"):
                line = line[:-len(".filtered.json")] + ".html"
            if line:
                listed.append(line)
    pages = args.pages + listed
    refuse_folders(pages, [("--epub", p) for p in args.epub] + [("--pdf", p) for p in args.pdf]
                   + [("--pptx", p) for p in args.pptx], args.report)
    # --wcag's browser is in a virtual environment (lib/playwrightenv.py).
    if args.wcag and not args.quick:
        # Every file it's given, those it reads a list or a page's document
        # from and the one it writes its report to among them: one of them
        # in an environment's folder says the folder may be a book's.
        playwrightenv.restart(__file__, given=[
            *pages, *args.epub, *args.pdf, *args.pptx,
            *filter(None, (args.pages_file, args.documents, args.report))])
    documents = read_named("--documents", args.documents, documents_of) \
        if args.documents else None
    pages = there(args.pages) + there(listed, said=False)
    epubs, pdfs, pptxs = there(args.epub), there(args.pdf), there(args.pptx)
    if (args.pages or args.epub or args.pdf or args.pptx) \
            and not (pages or epubs or pdfs or pptxs):
        # Before the report: with nothing checked, an earlier one's findings
        # still stand.
        print("Nothing to check.", file=sys.stderr)
        return 1
    own = [os.path.realpath(folder) + os.sep for folder in args.authored]
    authored = {path for path in [*pages, *epubs]
                if any(os.path.realpath(path).startswith(folder) for folder in own)}
    findings = []
    if pages:
        findings += outputcheck.check_html_files(pages, documents, authored)
    for path in epubs:
        findings += outputcheck.check_epub(path, path in authored)
    notes = []
    if not args.quick:
        more, notes = outputcheck.run_validators(pages, epubs)
        findings += more
    else:
        # Said, so a summary that found nothing isn't taken for theirs.
        notes.append("epubcheck, the Nu HTML checker, and veraPDF not run "
                     "(--quick).")
    # A PDF's findings are in the full format already: what the file
    # says about itself, then veraPDF's rules when it's installed.
    pdf_findings = []
    for path in pdfs:
        found = pdfcheck.inspect(path)[1]
        command = None if args.quick else outputcheck.find_validator("verapdf")
        if command:
            found = pdfcheck.settle_claims(
                found, pdfcheck.run_verapdf(command, path))
        elif not args.quick:
            notes.append("veraPDF not found (set VERAPDF, or put verapdf on "
                         "the path); skipped.")
        pdf_findings += found
    # The WCAG checks, when asked for: information, never a verdict, so
    # they're counted and summarized apart from the rest, axe-core's on the
    # pages, Ace's on the EPUBs, then veraPDF's on the PDFs, in the
    # verdict's order.
    wcag_findings, wcag_lines = [], []
    if args.verbose and not args.wcag:
        notes.append(pdfcheck.WCAG_ALONE)
    if wcag.choices_given(args) and not args.wcag:
        notes.append(wcag.CHOICES_ALONE)
    if args.ace_unsafe_zip and not args.wcag:
        notes.append(acecheck.UNSAFE_ALONE)
    if args.ace_no_sandbox and not args.wcag:
        notes.append(acecheck.NO_SANDBOX_ALONE)
    if args.wcag:
        version, level, best_practice, experimental = wcag.chosen(args)
        named = bool(args.pages or args.pages_file or args.epub or args.pdf or args.pptx)
        # With nothing named to check, each checks the setup alone; with
        # none of its kind among what's named, it says so, even with
        # --quick, since without it the check wouldn't run either.
        if not (pages or epubs) and named:
            wcag_lines.append(axecheck.NOT_RUN_NO_PAGE)
        elif args.quick:
            wcag_lines.append(axecheck.NOT_RUN_QUICK)
        else:
            wcag_findings, wcag_lines = axecheck.check(
                pages, epubs, version=version, level=level, best_practice=best_practice,
                experimental=experimental, verbose=args.verbose)
        # DAISY's Ace on each EPUB, when it's installed: its own checks,
        # notes as the rest are, and with nothing named, its probe.
        ace, why = (None, "") if args.quick else acecheck.find()
        if not epubs and named:
            wcag_lines.append(acecheck.NOT_RUN_NO_EPUB)
        elif args.quick:
            wcag_lines.append(acecheck.NOT_RUN_QUICK)
        elif not ace:
            wcag_lines.append(why)
        else:
            found, lines = acecheck.check(ace, epubs, unsafe_zip=args.ace_unsafe_zip,
                                          no_sandbox=args.ace_no_sandbox)
            wcag_findings += found
            wcag_lines += lines
        command = None if args.quick else outputcheck.find_validator("verapdf")
        if not pdfs and named:
            wcag_lines.append("veraPDF's WCAG checks not run: no PDF to check.")
        elif args.quick:
            wcag_lines.append("veraPDF's WCAG checks not run (--quick).")
        elif not command:
            wcag_lines.append("veraPDF's WCAG checks not run: veraPDF not found (set "
                              "VERAPDF, or put verapdf on the path).")
        else:
            found, lines = pdfcheck.run_verapdf_wcag(
                command, pdfs, verbose=args.verbose, wcag_version=version, wcag_level=level)
            wcag_findings += found
            wcag_lines += lines
    # A PowerPoint file's, as a PowerPoint deck's are found.
    pptx_findings = []
    for path in pptxs:
        name = os.path.basename(path)
        try:
            deck = pptxparse.read(path)
        except Exception as exc:        # a deck with a password, or no deck at all
            pptx_findings.append(findings_lib.Finding(
                name, "pptx-unreadable", (str(exc) or type(exc).__name__)[:200], file=name,
                kind="pptx"))
            continue
        pptx_findings += pptxcheck.check(deck, name, kind="pptx")

    written = bool(findings or pdf_findings or pptx_findings or wcag_findings)
    unwritten = None
    if args.report:
        try:
            if written:
                # The shared findings format: the first three columns are
                # the ones this report has always had, the rest say more.
                findings_lib.write_csv(args.report, [
                    findings_lib.Finding(
                        f.where, f.check, f.detail,
                        file=f.where.split("#")[0].split("/")[-1],
                        kind=f.kind,
                        tool=("vnu" if f.check.startswith("vnu") else
                              "epubcheck" if f.check.startswith("epubcheck")
                              else "oer"))
                    for f in findings] + pdf_findings + pptx_findings + wcag_findings)
            elif os.path.exists(args.report):
                os.remove(args.report)
        except OSError as error:
            unwritten = error.strerror or str(error)

    parts = [f"{len(pages)} page(s)"] + (
        [f"{len(epubs)} EPUB(s)"] if epubs else []) + (
        [f"{len(pdfs)} PDF(s)"] if pdfs else []) + (
        [f"{len(pptxs)} PowerPoint file(s)"] if pptxs else [])
    checked = parts[0] if len(parts) == 1 else (
        f"{parts[0]} and {parts[1]}" if len(parts) == 2
        else ", ".join(parts[:-1]) + f", and {parts[-1]}")
    for line in summary(checked, notes, findings, pdf_findings, pptx_findings, wcag_lines,
                        args.report if args.report and written and not unwritten else None):
        print(line, file=sys.stderr)
    if unwritten:
        print(f"ERROR: The report, {args.report}, can't be "
              f"{'written' if written else 'taken away'} ({unwritten}).", file=sys.stderr)
        return 1
    return 0


def summary(checked, notes, findings, pdf_findings, pptx_findings, wcag_lines,
            report=None):
    """The run's summary: what didn't run, the verdict and its findings,
    then, outside the verdict's count, what veraPDF's WCAG profile found
    or why it didn't run, and where the report went."""
    lines = [f"  {note}" for note in notes]
    if not findings and not pdf_findings and not pptx_findings:
        lines.append(f"Output check: {checked}, nothing found.")
    else:
        lines.append(f"Output check: {checked}, "
                     f"{len(findings) + len(pdf_findings) + len(pptx_findings)} finding(s):")
        for check, count in outputcheck.summarize(findings):
            lines.append(f"  {count:5}  {check}: "
                         f"{outputcheck.DESCRIPTIONS.get(check) or findings_lib.describe(check)}")
        lines += pdf_summary(pdf_findings) + pdf_summary(pptx_findings, by_file=True)
    lines += [f"  {line}" for line in wcag_lines]
    if report:
        lines.append(f"Written to {report}.")
    return lines


def pdf_summary(pdf_findings, by_file=False):
    """The PDF findings' lines in the run's summary: one for each finding,
    its detail beside it, unless a PDF has the same one more than once,
    as every figure LaTeX gave a placeholder for alt text does (195 on
    GIAM), which is one line with the count and what the check means.
    The report has every one. by_file: the findings are a PowerPoint
    file's, each where on a slide, gathered by the file instead."""
    groups = {}
    for finding in pdf_findings:
        key = finding.file if by_file else finding.where
        groups.setdefault((key, finding.check), []).append(finding)
    lines = []
    for (where, check), found in groups.items():
        if len(found) == 1:
            place = f"{where}, {found[0].where}" if by_file else where
            lines.append(f"  {place}: {check}: {found[0].detail}")
        else:
            lines.append(f"  {where}: {len(found)} {check}: "
                         f"{findings_lib.describe(check)}")
    return lines


if __name__ == "__main__":
    # Started by a run: the programs it starts get the run's processor
    # time (lib/limits.py).
    import limits
    limits.inherit()
    try:
        sys.exit(limits.held(main, "The check isn't finished."))
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

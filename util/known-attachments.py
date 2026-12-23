#!/usr/bin/env python3
"""
known-attachments.py -- add the files the installed LaTeX attaches to a
PDF to the list of files --active-content refuse and --active-content strip
keep, lib/known-attachments.yaml.

    python3 util/known-attachments.py            # add what isn't listed
    python3 util/known-attachments.py --check    # say so, and change nothing

Both options keep a file LaTeX attaches to a PDF's document (tagpdf's
style files for HTML derived from the PDF) or lists for PDF/A-4f only
where its bytes are listed. A new release of LaTeX that changes one of
those files makes every LaTeX-built PDF stop --active-content refuse, and
lose the file under --active-content strip, until it's listed. This
finds out what the installed LaTeX attaches by building a document of
one line with it, in a folder of its own that's deleted after: tagged,
declaring PDF/UA-2 and PDF/A-4f, with nothing of its own attached. Every
file that PDF holds on its document or in its name tree is what this
LaTeX attaches to every book; each one the list doesn't have is added,
named by the releases of tagpdf and the PDF management code the build's
log names.

It reads the installed TeX, never a PDF from elsewhere: a list filled
from a book's own PDF would let that book choose which of its files the
checks keep. --check says what it would add and exits 1 if there's
anything, 0 if not. Either way, 2 where it can't tell, nothing changed.

Needs LuaLaTeX with LaTeX's tagging (TeX Live 2025 or later; the
pdfmanagement and tagpdf packages), pikepdf, and PyYAML.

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
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import knownattachments  # noqa: E402
import projectpaths  # noqa: E402

# A document with nothing of its own attached, declaring what makes
# LaTeX attach its files: tagging (the style files) and PDF/A-4f (the
# note, where nothing else is attached).
PROBE = ("\\DocumentMetadata{lang=en, pdfversion=2.0, pdfstandard={ua-2,a-4f}, "
         "tagging=on}\n"
         "\\documentclass{article}\n"
         "\\begin{document}\n"
         "A line.\n"
         "\\end{document}\n")
# The releases the log names: tagpdf's package line, and the PDF
# management code's file line.
RELEASES = (("tagpdf", re.compile(r"^Package: tagpdf (\d{4}-\d\d-\d\d) v(\S+)", re.M)),
            ("pdfmanagement", re.compile(
                r"^File: pdfmanagement\.ltx (\d{4}-\d\d-\d\d) v(\S+)", re.M)))
# A file bigger than activecontent reads to compare isn't one it keeps.
LIMIT = 64 * 1024
TIMEOUT = 600


def stop(message):
    """Say why to standard error and exit 2."""
    print(message, file=sys.stderr)
    sys.exit(2)


def build(folder):
    """Build PROBE in folder with LuaLaTeX; (the PDF's path, the log's
    text). SystemExit naming what to install, or what LaTeX said, where
    it can't."""
    with open(os.path.join(folder, "probe.tex"), "w", encoding="utf-8") as fh:
        fh.write(PROBE)
    try:
        done = subprocess.run(
            ["lualatex", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error",
             "probe.tex"],
            cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        stop(f"LuaLaTeX took more than {TIMEOUT // 60} minutes; nothing was changed.")
    log = ""
    if os.path.exists(os.path.join(folder, "probe.log")):
        with open(os.path.join(folder, "probe.log"), encoding="utf-8", errors="replace") as fh:
            log = fh.read()
    pdf = os.path.join(folder, "probe.pdf")
    if done.returncode != 0 or not os.path.exists(pdf):
        said = [line for line in log.splitlines() if line.startswith("!")][:5]
        stop(projectpaths.lines(
            "LuaLaTeX didn't build a tagged PDF/A-4f document of one line" + (":" if said else ""),
            *("  " + line for line in said),
            "LaTeX's tagging needs TeX Live 2025 or later; nothing was changed."))
    return pdf, log


def releases(log):
    """"tagpdf 1.0j (2026-11-15), pdfmanagement 0.97d (2026-10-06)", or
    what of it the log names."""
    found = []
    for name, pattern in RELEASES:
        match = pattern.search(log)
        if match:
            found.append(f"{name} {match.group(2)} ({match.group(1)})")
    return ", ".join(found) or "a release the log doesn't name"


def attached(pdf):
    """[(place, name, type, relationship, bytes)] for each file the PDF
    holds on its document's /AF ("document") or in its name tree
    ("names"); SystemExit for one this can't read as a single file."""
    import pikepdf
    import activecontent
    found = []
    with pikepdf.open(pdf) as doc:
        root = doc.Root
        specs = [("document", spec) for spec in activecontent._af_specs(root.get("/AF")) or []]
        if "/Names" in root and "/EmbeddedFiles" in root.Names:
            entries, _ = activecontent._name_entries(root.Names.EmbeddedFiles)
            specs += [("names", spec) for _, spec in entries]
        for place, spec in specs:
            names = {str(spec.get(key)) for key in ("/UF", "/F") if key in spec}
            streams = {}
            for key in (spec.get("/EF") or {}).keys():
                stream = spec.EF[key]
                streams[stream.objgen if stream.is_indirect else key] = stream
            if len(names) != 1 or len(streams) != 1:
                stop(f"The PDF LuaLaTeX built holds a file this can't read as one "
                         f"({sorted(names)}); nothing was changed.")
            stream = next(iter(streams.values()))
            data = stream.read_bytes()
            if len(data) > LIMIT:
                stop(f"The PDF LuaLaTeX built holds {names.pop()}, of {len(data)} bytes, "
                         f"more than the checks read; nothing was changed.")
            found.append((place, names.pop(),
                          str(stream.stream_dict.get("/Subtype", "")).lstrip("/"),
                          str(spec.get("/AFRelationship", "/Unspecified")).lstrip("/"), data))
    return found


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Add the files the installed LaTeX attaches to a PDF to the list "
                    "of files --active-content refuse and --active-content strip keep.")
    parser.add_argument("--check", action="store_true",
                        help="say what would be added, and change nothing; exit 1 if "
                             "anything would be")
    parser.add_argument("--list", metavar="FILE", default=knownattachments.PATH,
                        help="the list (default: TextbookImprover's own, "
                             "lib/known-attachments.yaml)")
    args = parser.parse_args()
    try:
        import pikepdf  # noqa: F401
    except ImportError:
        stop("This needs pikepdf: in TextbookImprover's virtual environment, "
                 "pip install pikepdf. Nothing was changed.")
    if not shutil.which("lualatex"):
        stop("This needs LuaLaTeX on the path, with LaTeX's tagging "
                 "(docs/installation.md, TeX). Nothing was changed.")
    try:
        listed = knownattachments.read(args.list)
    except knownattachments.Problem as exc:
        stop(f"{exc}. Nothing was changed.")
    known = {entry["sha256"]: entry for entry in listed}

    folder = projectpaths.mkdtemp(prefix="known-attachments-")
    try:
        pdf, log = build(folder)
        files = attached(pdf)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    seen_in = releases(log)
    print(f"LuaLaTeX, with {seen_in}, attaches {len(files)} file(s) to a tagged "
          "PDF/A-4f document:")

    new, clash = [], []
    for place, name, kind, relationship, data in files:
        digest = hashlib.sha256(data).hexdigest()
        entry = {"sha256": digest, "name": name, "type": kind,
                 "relationship": relationship, "place": place, "from": seen_in}
        wrong = knownattachments.problems(entry)
        if wrong:
            clash.append(f"{name}: " + "; ".join(wrong))
            print(f"  {name}: can't be listed ({'; '.join(wrong)})")
        elif digest not in known:
            new.append(entry)
            print(f"  {name} ({place}): new, {digest}")
        elif any(known[digest][key] != entry[key]
                 for key in ("name", "type", "relationship", "place")):
            clash.append(f"{name}: its bytes are listed as {known[digest]['name']}, "
                         f"{known[digest]['type']}, {known[digest]['relationship']}, "
                         f"in {known[digest]['place']}")
            print(f"  {name} ({place}): listed otherwise ({clash[-1]})")
        else:
            print(f"  {name} ({place}): listed, {digest}")
    if clash:
        stop(projectpaths.lines("Some files can't be added as they are; nothing was changed:",
                                *("  " + name for name in clash)))
    if not new:
        print("Nothing to add.")
        return 0
    if args.check:
        print(f"{len(new)} file(s) to add; nothing was changed (--check).")
        return 1
    try:
        added = knownattachments.append(new, args.list)
    except (knownattachments.Problem, OSError) as exc:
        stop(f"{exc}. Nothing was changed.")
    print(f"Added {len(added)} file(s) to {args.list}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

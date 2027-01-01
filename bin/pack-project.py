#!/usr/bin/env python3
"""
pack-project.py -- pack a project as a project archive: a zip holding a
BagIt bag whose data/ folder is the project, less what runs write, with
TextbookImprover's manifest and an RO-Crate describing it
(lib/archives.py has what it holds and what it refuses).

    python3 bin/pack-project.py -d PROJECT
    python3 bin/pack-project.py -d PROJECT -o ~/archives/econ-1.2.tiproj
    python3 bin/pack-project.py -d PROJECT --with-upstream --include-restricted
    python3 bin/pack-project.py -d PROJECT --toc textbook.pdf
    python3 bin/pack-project.py -d PROJECT --toc-stub textbook.pdf
    python3 bin/pack-project.py -d PROJECT --with-outputs --built-by "Ann Lee"
    python3 bin/pack-project.py -d PROJECT --with-outputs --built-by "Ann Lee" \
        --built-by-orcid 0000-0002-1825-0097
    python3 bin/pack-project.py -d PROJECT --thin

It writes output/archives/<folder>-<version>.tiproj, or the file -o
names outside the project (a name with no extension given .tiproj), and
replaces only a project archive there, never another file, a folder, or
a link. Packed after a build of the inputs it holds that ended well, the
archive holds the build's record, output/ti-build.yaml, as a copy made
to travel (paths from the project's folder or from ~/). A build whose
pages an outline (--toc) or --include-all-html placed isn't one the
settings describe, and is packed only with the same option, --toc
naming the outline to pack, or --toc-stub naming it to pack a stub of it
(its outline alone, checked to read the same). --require-record stops
where the record would be left out, for an archive that must hold one.
--with-outputs makes an archive with outputs: the build's outputs and
reports too, each the file its record lists, and a crate that describes
the build as a Process Run Crate, naming who ran it only with
--built-by, and knowing them by their ORCID iD with --built-by-orcid. --thin makes a thin archive: each file project.fetch says
where to fetch from is left out and listed by its address, and fetched
first through the fetch step's store to see that the address serves
that very file (lib/fetching.py; --thin-unchecked skips that, for a
machine without the network). It leaves a copy of the archive's manifest, ti-archive.yaml,
at the project's top, which later runs compare the project with. It
reads the project's files and builds nothing; Python and PyYAML are all
it needs, but for --toc-stub's stub of a PDF, which needs pypdf and
pikepdf, and for the warning below, which reads the pages with Pandoc.

Packing a build's record, it warns where that build wouldn't be
replicated as recorded at a replication's defaults (unpack-project.py
--replicate, which builds at --trust-latex onlysafe, or the record's
level where that's stricter, and passes no option that lets a build read
or reach more), and says what it would take: a build at yes that made a
PDF, a latex target, or a LaTeX book, of a project holding what onlysafe
refuses in those parts (what unpack-project.py's report finds there, a
LaTeX book always among it), is replicated with --trust-latex yes, the
level holding nothing else a build makes; one
made with --allow-remote-pictures where a page names a picture by URL,
with --trust-latexmkrc where a LaTeX book holds a .latexmkrc, or with
--sandbox-read or --sandbox-env (or with what --dont-blame-ti set of
these) can't be replicated as recorded. It packs it all the same. It
reads those parts' pages with Pandoc in a sandbox, as the import does
(bubblewrap, or Landlock; --no-sandbox without one), and where that or
Pandoc can't be had, says the pages weren't read for the warning, and
why; a build that made nothing the level holds reads none.

It warns too of a part whose pages were unpacked from another commit, or
with other options, than project.yaml names now, by the record a run
kept of the unpacking (output/work/unpacked/<part>.txt), since the
archive's settings, and for a commit its crate, then say what isn't so
of them.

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
import errno
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import archives  # noqa: E402
import bags  # noqa: E402
import limits  # noqa: E402
import presets  # noqa: E402
import projectarchive  # noqa: E402
import projectpaths  # noqa: E402
import tiversion  # noqa: E402


def thin_options(root, args):
    """archives.pack's thin and check_thin for --thin: the files
    project.fetch covers, each by its address, and a check that fetches
    each through the store, comparing its hash with the project's file."""
    import fetching
    import fetchsettings
    import oerconfig
    try:
        project = projectarchive.settings(root)
    except oerconfig.ConfigError as error:
        raise archives.Stop(projectpaths.lines(error, "Nothing was packed."))
    entries, problems = fetchsettings.entries(project)
    if problems:
        raise archives.Stop(projectpaths.lines(*problems, "Nothing was packed."))
    if not entries:
        raise archives.Stop("--thin leaves out what project.fetch says where to fetch from, "
                            "and the project has no project.fetch (docs/archives.md, \"A thin "
                            "archive\"). Nothing was packed.")

    def thin(paths):
        found = {}
        for path in paths:
            where = fetchsettings.covering(entries, path)
            if where is not None:
                found[path] = tuple(where)
        if not found:
            raise archives.Stop("No file the archive records is one project.fetch covers, so "
                                "--thin would leave nothing out. Nothing was packed.")
        return found

    def check(listed):
        if args.thin_unchecked:
            print(f"NOTE: --thin-unchecked: the {len(listed)} address(es) weren't fetched to see "
                  "that each serves its file.")
            return
        wanted = [fetching.Wanted(e["path"], e["url"], e.get("member"), int(e["size"]),
                                  e["sha256"], e.get("commit")) for e in listed]
        print("Checking that each address serves its file:")
        for line in fetching.plan_lines(wanted, os.devnull, args.insecure_urls):
            print(line)
        try:
            fetching.fetch(wanted, store=args.store, sandboxed=not args.no_sandbox,
                           insecure=args.insecure_urls, again=True)
        except fetching.Stop as error:
            raise archives.Stop(str(error).replace("Nothing was laid out.", "")
                                + "So the archive would list an address that doesn't serve "
                                "the project's file. Nothing was packed.")
        print(f"Each of the {len(wanted)} file(s) is the one its address serves.")
    if args.store:
        args.store = os.path.abspath(args.store)
    return thin, check


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    # A SOURCE_DATE_EPOCH that names no moment stops it here, before anything
    # is written (tiversion.epoch).
    tiversion.epoch()
    parser = argparse.ArgumentParser(
        description="Pack a project as a project archive (.tiproj): a BagIt bag holding the "
                    "project's files, its manifest, and an RO-Crate.")
    parser.add_argument("-d", "--dir", default=".", help="the project's folder (.)")
    parser.add_argument("-o", "--output", default=None,
                        help="the archive to write, outside the project or in its output/ "
                             "(output/archives/<folder>-<version>.tiproj); a name with no "
                             "extension is given .tiproj, and only a project archive there "
                             "is replaced")
    parser.add_argument("--with-upstream", action="store_true",
                        help="pack the parts' upstream files' bytes too, which are otherwise "
                             "recorded by name, size, and hash")
    parser.add_argument("--toc", metavar="FILE", default=None,
                        help="the outline (a PDF or an EPUB) a build ordered pages by with "
                             "--toc, packed beside its build record, its SHA-256 the one the "
                             "record gives")
    parser.add_argument("--toc-stub", metavar="FILE", default=None,
                        help="as --toc, but pack a stub of the outline: as many blank pages "
                             "and the same bookmarks for a PDF, its navigation alone for an "
                             "EPUB, packed only where it reads as the same outline")
    parser.add_argument("--with-outputs", action="store_true",
                        help="an archive with outputs: pack the build's outputs and reports "
                             "too, as its record lists them, and describe the build in the "
                             "crate as a Process Run Crate")
    parser.add_argument("--built-by", metavar="NAME", default=None,
                        help="with --with-outputs, who ran the build, which the crate names "
                             "only when given")
    parser.add_argument("--built-by-orcid", metavar="ORCID", default=None,
                        help="with --built-by, the person's ORCID iD (0000-0002-1825-0097 or "
                             "its address), the crate's identifier for them")
    parser.add_argument("--include-all-html", action="store_true",
                        help="say the archive is of a build that placed pages with "
                             "--include-all-html, as its record does")
    parser.add_argument("--require-record", action="store_true",
                        help="stop where the build record would be left out (there's none, "
                             "or it's of a run that failed or of other inputs), rather than "
                             "pack the project without it")
    parser.add_argument("--include-restricted", action="store_true",
                        help="pack what isn't openly licensed too: a copy of your own, not "
                             "one to share")
    parser.add_argument("--thin", action="store_true",
                        help="leave out what project.fetch says where to fetch from, listing "
                             "each file by its address, checked first")
    parser.add_argument("--thin-unchecked", action="store_true",
                        help="with --thin: don't fetch each file first to see that its address "
                             "serves it")
    parser.add_argument("--store", metavar="FOLDER", default=None,
                        help="with --thin: where fetched files are kept by hash "
                             "(~/.cache/textbookimprover/fetched)")
    presets.add_options(parser)
    parser.add_argument("--insecure-urls", action="store_true", default=None,
                        help="with --thin: take http: addresses and certificates that aren't "
                             "valid when checking; each file is still checked by its hash")
    parser.add_argument("--no-sandbox", action="store_true", default=None,
                        help="check (with --thin), and read the pages for the warning on "
                             "replicating the build, where neither bubblewrap nor Landlock can "
                             "keep the download and Pandoc from the rest of the computer")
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
    settled = presets.settle(args)
    # The limits first, before anything is read: the project may come from
    # anyone (lib/limits.py).
    try:
        limits.Limits.given(args.max_memory, args.max_time, None, args.max_file_size,
                            args.max_processes).apply()
    except ValueError as error:
        print(f"{error}. Nothing was packed.", file=sys.stderr)
        return 2
    for given, name in ((args.thin_unchecked, "--thin-unchecked"), (args.store, "--store"),
                        ("insecure_urls" in settled.explicit, "--insecure-urls")):
        if given and not args.thin:
            print(f"{name} is for --thin; give it with --thin.", file=sys.stderr)
            return 2
    for line in settled.lines():
        print(line, file=sys.stderr)
    root = args.dir
    if not os.path.isdir(root):
        sys.exit(f"{root} isn't a folder. Nothing was packed.")
    try:
        if isinstance(projectpaths.of(root), projectpaths.Tree):
            projectpaths.claim_output(root, "Nothing was packed.")
            projectpaths.lock(root, "Nothing was packed.")
        thin = check_thin = None
        if args.thin:
            thin, check_thin = thin_options(root, args)
        packed = archives.pack(root, args.output, include_restricted=args.include_restricted,
                               with_upstream=args.with_upstream, toc=args.toc,
                               include_all_html=args.include_all_html,
                               require_record=args.require_record, toc_stub=args.toc_stub,
                               with_outputs=args.with_outputs, built_by=args.built_by,
                               built_by_orcid=args.built_by_orcid, thin=thin, check_thin=check_thin,
                               sandboxed=not args.no_sandbox)
    except (archives.Stop, projectpaths.Refused) as error:
        sys.exit(str(error))
    except PermissionError as error:
        # A file or folder of the project's, or where the archive goes.
        if not error.filename:
            raise
        named = os.path.relpath(error.filename, root)
        reads = projectpaths.no_permission(error.filename)
        sys.exit((error.filename if named.startswith(os.pardir) else named)
                 + f" can't be {'read' if reads else 'written'} ({error.strerror}). Give the user "
                 f"running this permission to {'read' if reads else 'write'} it, and pack again. "
                 "Nothing was packed.")
    except OSError as error:
        if error.errno != errno.EFBIG:
            raise
        sys.exit("The archive would be larger than the largest file this program may write "
                 "(--max-file-size, by default 8G). Nothing was packed.")
    for warning in packed.warnings:
        print("WARNING: " + warning)     # one gives lines of its own
    for note in packed.notes:
        print(f"NOTE: {note}")
    shown = os.path.relpath(packed.path) if not os.path.relpath(packed.path).startswith("..") \
        else packed.path
    print(f"Packed {packed.files} file(s) of {packed.manifest['project']['identifier']} "
          f"version {packed.manifest['project']['version']} into {shown} "
          f"({bags.human_size(packed.size)}); {archives.projectarchive.NAME} at the project's "
          "top records them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

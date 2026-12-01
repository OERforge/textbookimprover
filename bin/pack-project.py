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
--built-by. It leaves a copy of the archive's manifest, ti-archive.yaml,
at the project's top, which later runs compare the project with. It
reads the project's files and builds nothing; Python and PyYAML are all
it needs, but for --toc-stub's stub of a PDF, which needs pypdf and
pikepdf.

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
import archives  # noqa: E402
import bags  # noqa: E402
import projectpaths  # noqa: E402
import tiversion  # noqa: E402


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
    args = parser.parse_args()
    root = args.dir
    if not os.path.isdir(root):
        sys.exit(f"{root} isn't a folder. Nothing was packed.")
    try:
        if isinstance(projectpaths.of(root), projectpaths.Tree):
            projectpaths.claim_output(root, "Nothing was packed.")
            projectpaths.lock(root, "Nothing was packed.")
        packed = archives.pack(root, args.output, include_restricted=args.include_restricted,
                               with_upstream=args.with_upstream, toc=args.toc,
                               include_all_html=args.include_all_html,
                               require_record=args.require_record, toc_stub=args.toc_stub,
                               with_outputs=args.with_outputs, built_by=args.built_by)
    except (archives.Stop, projectpaths.Refused) as error:
        sys.exit(str(error))
    for warning in packed.warnings:
        print(f"WARNING: {warning}")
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

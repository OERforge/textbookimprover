"""Where a project's files are.

One object, made from the project's folder, answers every question a
script has about a path in it: where the settings are, where a part's
sources, sidecars, reports, and intermediates are, where a target's or a
package's folder is, where a temporary folder goes, and which folder
Pandoc and LaTeX run in. A script asks; it doesn't put a project's path
together itself, so the layout is written down once, here.

    paths = projectpaths.of(args.dir)
    out_dir = paths.target_dir(name, resolved["output_dir"])
    work = paths.temp_dir("build-epub-")
    subprocess.run(command, cwd=paths.run_dir())

A function that is handed the book's folder asks through of(), which
takes a folder or the object itself, so the same function serves when
its caller has the object to give.

of() gives a Tree for a project: a folder whose src/ holds a folder for
each part and no file, with each part's sidecars in sidecars/<part>/ and
everything a run writes under output/. The tools that build stop on any
other folder (not_a_project). A function handed a plain folder, as a
library call is or a tool given a folder of decks, gets a Project, which
answers every question with that one folder: its sources, sidecars,
reports, and intermediates all in it, and each target's folder beside
them. A path a setting names is read from that folder as a project's is
from its top: never a full path, nothing out of it, and no name
beginning with a dot; a sidecar or a report is the file of its name
there. The suites ask the same object where to look for what a run
wrote.

A part is a book, a set of decks, or another collection with sources of
its own. Every question that depends on one takes it; a plain folder's
answer is the same for all.

Copyright (C) 2026 Robert Szarka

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

import errno
import os
import re
import shutil
import subprocess
import sys
import tempfile

PROJECT_NAME = "project.yaml"
CONFIG_NAME = "conversion.yaml"
PACKAGING_NAME = "packaging.yaml"
# A source's document as Pandoc read it, and as the filters left it.
RAW = ".json"
INTERMEDIATE = ".filtered.json"
BOOK = "book"
# The folders at a project's top that no setting's file is read from:
# what runs write, what was taken out of the sources, the sidecars, and
# the files as a publisher sent them.
NOT_NAMED = ("output", "originals", "sidecars", "upstream")


# A part's name, as the project's schema has it: it's a folder's name
# and goes into the search paths Pandoc and LaTeX are given, where a
# colon would start another folder.
PART_NAME = re.compile(r"[a-z][a-z0-9_-]*\Z")


class Refused(SystemExit):
    """A path the settings give that a run won't read; raised, it stops
    the script with its message, as sys.exit does."""


class Project:
    """A plain folder holding everything, and where each thing in it is:
    what a function handed a folder that isn't a project asks. Tree,
    below, is a project.

    root is kept as it was given, so a path made from "." reads as it
    always has in a message ("./epub/book.epub")."""

    def __init__(self, root="."):
        self.root = root

    def _in(self, *names):
        return os.path.join(self.root, *names)

    # -- the settings ------------------------------------------------------

    def project_file(self):
        return self._in(PROJECT_NAME)

    def config_file(self):
        return self._in(CONFIG_NAME)

    def packaging_file(self):
        return self._in(PACKAGING_NAME)

    def top(self, *names):
        """A file or folder at the project's top that isn't a setting's:
        a configuration from an earlier version, say."""
        return self._in(*names)

    def run_output(self):
        """The folder a run writes, output/, which the sandbox shows
        writable and nothing else of the project (lib/sandbox.py)."""
        return self._in("output")

    def run_work(self, *names):
        """A folder of the run's own under output/work/ that no person
        reads: the sandbox's files, TeX's variable tree, the caches."""
        return self._in("output", "work", *names)

    # The folder a setting's path is read from, as a message names it.
    FOLDER = "the folder given"

    def named(self, value, part=None, setting=None):
        """The file or folder a setting names, from the folder's top; a
        path the settings may not name stops the run (_unnamed)."""
        why = self._unnamed(value, part)
        if why:
            raise Refused(f"{setting or 'A setting'} names {value}, {why}. "
                          + self._kept(part))
        return self._in(str(value))

    def named_file(self, value, part=None):
        """The file a setting names where the setting may be text
        instead (a header's or a footer's): its path when it's a file
        the settings may name, and otherwise None."""
        if self._unnamed(value, part):
            return None
        path = self._in(str(value))
        return path if os.path.isfile(path) else None

    def _kept(self, part=None):
        """Where a file a setting names is kept, for the message that
        refuses one."""
        return ("A file a setting names is kept in the folder given: at its top or in a "
                "folder of its own there (templates/); copy it there and name the copy.")

    def _unnamed(self, value, part=None):
        """Why the settings may not name value, or None when they may.

        A setting's path is read from the folder's top and nowhere else.
        It may not be a full path or lead out of the folder, a link
        followed, and no name in it may begin with a dot, which is where
        a checkout keeps what was never meant for a book. A project holds
        it to its layout too (Tree._unnamed)."""
        return self._from_top(value)[0]

    def _from_top(self, value):
        """Why the settings may not name value wherever it is (above),
        or None, and its names from the folder's top, its links
        followed, when they may."""
        value = str(value)
        if not value.strip() or "\0" in value:
            return "which is no file's name", None
        if os.path.isabs(value) or value.startswith(("\\", "~")) \
                or (len(value) > 1 and value[1] == ":"):
            return f"a full path, where a setting's path is from {self.FOLDER}", None
        root = os.path.realpath(self.root)
        real = os.path.realpath(os.path.join(root, value))
        if real == root or not real.startswith(root.rstrip(os.sep) + os.sep):
            return f"which leads out of {self.FOLDER}", None
        names = os.path.relpath(real, root).split(os.sep)
        written = [n for n in value.replace("\\", "/").split("/") if n not in ("", ".")]
        if any(n.startswith(".") for n in names + written):
            return "which has a name beginning with a dot", None
        return None, names

    def settings_folder(self):
        """The folder a setting's path is read from, for a module that
        still resolves one itself."""
        return self.root

    # -- a part's files ----------------------------------------------------

    def sources(self, part=None):
        """The folder holding a part's sources."""
        return self.root

    def source(self, *names, part=None):
        """A source, a folder of them, or a file a source names, by its
        path from the part's folder; a pattern for glob too."""
        return os.path.join(self.sources(part), *names)

    def source_arg(self, *names, part=None):
        """A source as a program run in run_dir names it: its path from
        that folder, as ./NAME where it would begin with "-" (argument)."""
        return argument(os.path.relpath(self.source(*names, part=part), self.run_dir(part)))

    def sidecar(self, value, part=None):
        """A part's sidecar, by the file's name its setting gives: in the
        folder, as a project's is in sidecars/<part>/, whatever folder the
        setting names with it."""
        return self._in(os.path.basename(str(value)))

    def report(self, value, part=None):
        """A draft or a report of a part's, by the file's name its setting
        gives, in the folder, as a project's is in output/reports/<part>/."""
        return self._in(os.path.basename(str(value)))

    def report_picture(self, key, part=None):
        """A picture a report's row names, where the row's key points
        from the report's folder (a deck's media/...); a key that leads
        out of it stops the run."""
        return self._in(*_picture_names(key))

    def pages(self, part=None, own=None):
        """The folder holding a part's intermediates; own, the folder a
        target was given for its own, where its filters differ."""
        return own or self.root

    def page(self, stem, part=None, own=None, suffix=INTERMEDIATE):
        """One page's intermediate, as the filters left it."""
        return os.path.join(self.pages(part, own), stem + suffix)

    def raw(self, stem, part=None):
        """One source's document as Pandoc read it, before the filters."""
        return os.path.join(self.pages(part), stem + RAW)

    def referenced(self, *names, part=None):
        """The file a page names by a path from its part's folder: a
        picture or a linked file among the sources, or one the run
        extracted or rendered for the part."""
        return os.path.join(self.run_dir(part), *names)

    def media(self, *names, part=None):
        """What a run extracts or renders for a part beside its
        intermediates, by the path a page names it by: a Word file's
        pictures, a LaTeX book's rendered drawings. (A deck saved as
        PowerPoint is kept in run_dir too, under its own name, as the deck
        a run reads in its original's place: decksave.saved_path.)"""
        return os.path.join(self.run_dir(part), *names)

    def work_file(self, name, part=None):
        """A file one step of a run leaves for a later one (the table
        headers as resolved, say), which no person reads."""
        return self._in(name)

    # -- what a run writes -------------------------------------------------

    def target_dir(self, name, output_dir=None):
        """A target's folder: named after it unless output_dir says."""
        return self._in(str(output_dir or name))

    def target_place(self, name, output_dir=None):
        """Where a target's folder is once it's built: target_dir, but in
        the layout that builds a target beside its folder."""
        return self.target_dir(name, output_dir)

    def put_in_place(self, name, output_dir=None):
        """A target's folder as built put where it's kept, and that
        place; nothing to do where it's built there."""
        return self.target_place(name, output_dir)

    def target_pages(self, name, output_dir=None):
        """A target's own intermediates, where its filters differ from
        the first target's."""
        return os.path.join(self.target_dir(name, output_dir), "intermediates")

    def target_file(self, name, filename, output_dir=None):
        return os.path.join(self.target_dir(name, output_dir), filename)

    def package_file(self, name, package=None):
        """A file a package's build writes: its manifest, its list of
        files, the cartridge itself."""
        return self._in(str(name))

    def put_package_in_place(self, package=None):
        """A package's folder as built put where it's kept, and that
        place; nothing to do where it's built there."""
        return self._in()

    def temp_dir(self, prefix="ti-", suffix="", beside=None):
        """A new temporary folder, the caller's to delete; beside, a file
        or folder whose disk it's made on, for what's too large for the
        machine's own temporary folder."""
        return mkdtemp(prefix=prefix, suffix=suffix,
                       dir=os.path.dirname(beside) if beside else None)

    def temp_file(self, prefix="ti-", suffix="", beside=None, text=False):
        """A new temporary file, as tempfile.mkstemp gives it (an open
        handle and a path); beside, a file or folder it must share a disk
        with, so that it can be renamed into place."""
        return mkstemp(prefix=prefix, suffix=suffix, text=text,
                       dir=os.path.dirname(beside) if beside else None)

    def unpack_dir(self, part=None):
        """A new folder to unpack an archive of sources into, on the disk
        the sources are on, so its files can be renamed into place."""
        return mkdtemp(prefix=".unpacking-", dir=self.sources(part))

    def run_dir(self, part=None):
        """The folder Pandoc and LaTeX run in for a part: where a page's
        pictures are found by the paths its intermediate names."""
        return self.root

    def originals(self, part=None):
        """The folders, from run_dir, that a page's pictures are looked
        for in after any copies made of them: Pandoc's resource path's
        last entries."""
        return (".",)

    def reference_folders(self, part=None):
        """The folders a path a page names is looked for in, in order:
        what referenced() goes through."""
        return [self.run_dir(part)]

    def tex_env(self, env=None, part=None):
        """The environment for a LaTeX, BibTeX, or Biber run in run_dir
        that reads the book's own files: env, or the run's own, with the
        sources' folder on the programs' search paths when it isn't the
        folder they run in. The paths a face's file is looked for on are
        among them: fontspec's Path=fonts/ names a folder from where the
        book's files are, and LuaTeX looks from the folder it runs in and
        then on those paths, not on TEXINPUTS."""
        env = dict(os.environ if env is None else env)
        folders = [os.path.abspath(os.path.join(self.run_dir(part), o))
                   for o in self.originals(part) if o != "."]
        if folders:
            for name in ("TEXINPUTS", "BIBINPUTS", "BSTINPUTS") + FONT_PATHS:
                env[name] = os.pathsep.join(["."] + folders + [env.get(name, "")])
        return env

    # -- what a part may read ----------------------------------------------

    def inside(self, path):
        """Whether path, its links followed, is in the project."""
        root = os.path.realpath(self.root)
        real = os.path.realpath(path if os.path.isabs(path) else self._in(path))
        return real == root or real.startswith(root.rstrip(os.sep) + os.sep)



class Tree(Project):
    """A project, with a folder for each part's sources:

        src/<part>/               a part's sources
        sidecars/<part>/          its sidecars, under their standard names
        output/<target>/          a target's folder
        output/packages/<name>/   a package's
        output/reports/<part>/    drafts, reports, and samples
        output/work/parts/<part>/ intermediates and what a run extracts
                                  or renders, where Pandoc and LaTeX run
        output/work/targets/<target>/  a target's own intermediates
        output/work/staging/targets/<target>/  a target being built
        output/work/replaced/<target>/  the folder it replaces, for the
                                  moment of the swap
    """

    def __init__(self, root):
        super().__init__(root)
        # The sources' folder goes into TEXINPUTS and Pandoc's resource
        # path whole, where the separator would begin a folder of the
        # path's own choosing.
        if os.pathsep in os.path.abspath(root):
            raise Refused(f"{os.path.abspath(root)} has a {os.pathsep!r} in its path, which "
                          "the programs a run starts read as the end of a folder's name. "
                          "Move or rename the project's folder.")

    def default_part(self):
        """The part a target is made from when it names none, whose the
        project's contents are: book, or the one folder src/ holds."""
        if not hasattr(self, "_only"):
            try:
                found = sorted(e.name for e in os.scandir(self._in("src")) if e.is_dir())
            except OSError:
                found = []
            self._only = BOOK if BOOK in found or len(found) != 1 else found[0]
        return self._only

    def part(self, part=None):
        """The part meant: the one named, the one this run builds
        (set_part), or the project's own when it has one alone (book, or
        the one folder under src/). A name that isn't a part's stops the
        run: it's a folder's name here and part of a search path for
        Pandoc and LaTeX."""
        if not part:
            part = _PART[0]
        if not part:
            part = self.default_part()
        if not PART_NAME.match(str(part)):
            raise Refused(
                f"src/{part}/ in {os.path.abspath(self.root)} can't be a part of a project: a "
                "part's name is a lowercase letter, then lowercase letters, digits, - and _. "
                "Rename the folder (src/book/ for a book), or, for a book that keeps a src/ "
                "of its own, move it into the new layout with util/move-to-src.py.")
        return part

    def _made(self, *names):
        folder = self._in(*names)
        os.makedirs(folder, exist_ok=True)
        return folder

    def sources(self, part=None):
        part = self.part(part)
        return self._in("src", part)

    def sidecar(self, value, part=None):
        part = self.part(part)
        return self._in("sidecars", part, os.path.basename(str(value)))

    def report(self, value, part=None):
        part = self.part(part)
        return os.path.join(self._made("output", "reports", part),
                            os.path.basename(str(value)))

    def report_picture(self, key, part=None):
        part = self.part(part)
        names = _picture_names(key)
        return os.path.join(self._made("output", "reports", part), *names)

    def pages(self, part=None, own=None):
        part = self.part(part)
        return own or self.run_dir(part)

    def target_pages(self, name, output_dir=None):
        return self._made("output", "work", "targets", name)

    def referenced(self, *names, part=None):
        part = self.part(part)
        made = os.path.join(self.run_dir(part), *names)
        return made if os.path.lexists(made) else self.source(*names, part=part)

    def work_file(self, name, part=None):
        part = self.part(part)
        return os.path.join(self.run_dir(part), name)

    def target_place(self, name, output_dir=None):
        return self._in("output", str(output_dir or name))

    def target_dir(self, name, output_dir=None):
        """Where a target's build writes: its folder, or, in a run that
        builds each target beside its folder (build_beside), the folder
        it's built in, which put_in_place swaps in when the build is
        done."""
        if _BESIDE[0]:
            return self._in(*STAGING, str(output_dir or name))
        return self.target_place(name, output_dir)

    def put_in_place(self, name, output_dir=None):
        """A target's folder as this run built it put in the place of the
        one an earlier run left, whole: a page the book no longer has
        isn't left in it, and a build that stops leaves the earlier
        folder as it was. A folder that isn't empty can't be replaced in
        one step, so it's two: the earlier folder to output/work/replaced/,
        then the new one into its place, and the earlier one deleted (it
        isn't kept: replaced/ holds it for the moment of the swap). A
        run stopped between the two is put right by the next (settle).
        Nothing was built (no folder in staging): nothing is done."""
        folder = str(output_dir or name)
        return _swap(self.root, self._in(*STAGING, folder),
                     self.target_place(name, output_dir), self._in(*REPLACED, folder))

    def _package(self, package=None):
        """The package no file names is the book's cartridge, or another
        part's, named for the part."""
        if not package:
            part = self.part()
            package = "cartridge" if part == BOOK else f"cartridge-{part}"
        return str(package)

    def put_package_in_place(self, package=None):
        """A package's folder as this run built it put in the place of
        the one an earlier run left, as a target's is (put_in_place)."""
        package = self._package(package)
        return _swap(self.root, self._in(*PACKAGE_STAGING, package),
                     self._in("output", "packages", package),
                     self._in(*REPLACED, "packages", package))

    def package_file(self, name, package=None):
        """A file of a package's, in its folder, or, in a run that
        builds beside (build_beside), in the folder it's built in."""
        package = self._package(package)
        if _BESIDE[0]:
            return os.path.join(self._made(*PACKAGE_STAGING, package), str(name))
        return os.path.join(self._made("output", "packages", package), str(name))

    def package_name(self, package=None):
        """The name a package's folder has: the one given, or the part's
        default (cartridge, or cartridge-<part>)."""
        return self._package(package)

    def package_place(self, package=None):
        """Where a package's folder is kept, built or not."""
        return self._in("output", "packages", self._package(package))

    def stamp_file(self, name):
        """Where a target's or a package's stamp is kept, in
        output/work/stamps/ (lib/stamps.py's stamp_name gives the name)."""
        return self._in(*STAMPS, str(name))

    def run_dir(self, part=None):
        part = self.part(part)
        return self._made("output", "work", "parts", part)

    FOLDER = "the project's folder"

    def _unnamed(self, value, part=None):
        """Why the settings may not name value, or None when they may.

        A setting's path is read from the project's top and nowhere else:
        one name is one file, so nothing put among the sources (which may
        be a publisher's package, unpacked) can stand in for a file the
        settings name. It may lead to the top, to a folder of the
        person's own there, or into the sources of the part being built,
        when it says so (src/book/preamble.md). It may not lead out of
        the project, a link followed; into what a run wrote, what was
        taken out of the sources, the sidecars, the publisher's files, or
        another part; or to a name beginning with a dot, which is where
        a checkout keeps what was never meant for a book."""
        why, names = self._from_top(value)
        if why:
            return why
        first = names[0].casefold()
        if first in NOT_NAMED:
            return f"which is in {names[0]}/"
        if first == "src":
            own = self.part(part)
            if len(names) < 3 or names[1] != own:
                return f"which is in src/ and not among the sources of the part built (src/{own}/)"
        return None

    def unreadable(self, path, part=None, allow=()):
        """Why the part may not read path, or None when it may: a part
        reads its own sources (src/<part>/) and what the run extracted or
        rendered for it (output/work/parts/<part>/), each name in them
        not beginning with a dot unless allow has it, every link followed.
        Not the rest of the project (its .git/, another part, what a run
        wrote, originals/), and not outside it. path is a file's as the
        run would open it; it needn't exist."""
        part = self.part(part)
        real = os.path.realpath(path)
        for folder in (self._in("src", part), self._in("output", "work", "parts", part)):
            top = os.path.realpath(folder)
            if real == top or real.startswith(top.rstrip(os.sep) + os.sep):
                names = os.path.relpath(real, top).split(os.sep)
                dotted = [n for n in names if n.startswith(".") and n not in (".", "..")
                          and n not in allow]
                if dotted:
                    return (f"which is a name beginning with a dot ({dotted[0]}), and "
                            "a part doesn't read one")
                return None
        root = os.path.realpath(self.root)
        if real != root and not real.startswith(root.rstrip(os.sep) + os.sep):
            return "which leads out of the project"
        names = os.path.relpath(real, root).split(os.sep)
        if names[0] == "src" and len(names) > 1:
            return f"which is among another part's sources (src/{names[1]}/)"
        return (f"which is in {names[0]}/ and not among the part's sources (src/{part}/)"
                if len(names) > 1 else
                f"which is at the project's top, not among the part's sources (src/{part}/)")

    def _kept(self, part=None):
        return ("A file a setting names is kept in the project's folder: at its top, in a "
                "folder of its own there (templates/), or among the sources of the part being "
                f"built (src/{self.part(part)}/); copy it there and name the copy.")

    def reference_folders(self, part=None):
        part = self.part(part)
        return [self.run_dir(part), self.sources(part)]

    def originals(self, part=None):
        part = self.part(part)
        return (".", os.path.relpath(self.sources(part), self.run_dir(part)))


def no_permission(path):
    """The system's reason, such as "Permission denied", if the user has no
    permission to read the file or folder at path; None otherwise, and for
    a path where nothing is. The caller must not give a pipe or a device,
    which this would open."""
    if os.path.isdir(path):
        # Listing a folder takes one permission, and opening what it holds
        # another.
        return None if os.access(path, os.R_OK | os.X_OK) else os.strerror(errno.EACCES)
    try:
        with open(path, "rb"):
            return None
    except PermissionError as exc:
        return exc.strerror
    except OSError:
        return None


def _picture_names(key):
    """The names a report picture's key gives from the reports' folder,
    each a folder's or the file's; a key that leads out of it, or names
    nothing, stops the run."""
    names = str(key).split("/")
    if any(n in ("", ".", "..") or os.sep in n or (os.altsep and os.altsep in n)
           for n in names):
        raise Refused(f"{key!r} can't be a picture's place among a part's reports: it "
                      "leads out of their folder.")
    return names


# kpathsea's search paths for a face's file, OpenType and TrueType.
FONT_PATHS = ("OPENTYPEFONTS", "TTFONTS")


def is_tree(folder):
    """Whether a folder is a project: it has a src/ that holds at least
    one folder and no file, since a part is a folder there and nothing
    else belongs beside the parts. A book kept in one folder with a src/
    of its own (a course's documents in src/, their shared files in
    folders below) has files there, and isn't one. A dot file isn't
    counted: a .gitkeep or a .DS_Store says nothing of the layout."""
    src = os.path.join(folder, "src")
    try:
        entries = [e for e in os.scandir(src) if not e.name.startswith(".")]
    except OSError:
        return False
    return any(e.is_dir() for e in entries) and all(e.is_dir() for e in entries)


def not_a_project(folder):
    """Why a folder isn't a project and what to do about it, as a
    tool's message less its last sentence, or None for one that is. A
    tool that builds stops on such a folder: it's never read as a book
    kept in one folder, whose every file would be the book's."""
    if is_tree(folder):
        return None
    src = os.path.join(folder, "src")
    try:
        loose = sorted(e.name for e in os.scandir(src)
                       if not e.name.startswith(".") and not e.is_dir())
    except OSError:
        loose = None
    if loose:
        why = ("its src/ holds files of its own (" + ", ".join(loose[:3])
               + (", ..." if len(loose) > 3 else "") + "), and no file belongs beside the "
               "parts' folders there")
    elif loose is None:
        why = "it has no src/"
    else:
        why = "its src/ holds no part's folder"
    return (f"{folder} isn't a project: {why}. A project keeps each part's sources in a "
            "folder of its own under src/ (src/book/ for a book, src/slides/ for decks), "
            "its sidecars in sidecars/<part>/, and its settings files at the top. For a "
            "book kept in one folder, as earlier versions read it, util/move-to-src.py -d "
            f"{folder} moves it into that layout, and with --dry-run says what it would do "
            "first. For a new book, make src/book/ and put its sources there.")


# The variable by which a run tells the tools it starts which folder is
# the project's, for name_from_project. It decides how a path is printed
# and nothing else.
NAMED_FROM = "TEXTBOOKIMPROVER_NAMED_FROM"


# A control character a message would carry: every one but a tab and a
# line break, DEL, and the C1 range, which some terminals act on too; the
# bidirectional embeddings, overrides, and isolates, which reorder the
# text after them on a screen; the line and paragraph separators; and the
# surrogates Python reads a file name's undecodable bytes as, which a
# stream would write back as those bytes (0x9b is C1's control sequence
# introducer) or stop on. And what draws nothing where it can hold words
# no one sees, which a program that reads the message does, a coding
# assistant among them: Unicode's tags, a letter each, with the
# variation selectors beside them, 240 of the 256 that can stand for a
# byte each (U+E0000 to U+E0FFF); and any other character that draws
# nothing (_UNSEEN) where three or more stand together. One or two are
# left as they are, for words need them: a zero-width non-joiner in
# Persian, and the selector and the joiner side by side in an emoji.
# bin/messages.lua has the same rule for what a filter says.
_UNSEEN = ("\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2060-\u2065"
           "\u206a-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb\U0001bca0-\U0001bca3"
           "\U0001d173-\U0001d17a")
_CONTROLS = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069"
                       "\ud800-\udfff\U000e0000-\U000e0fff]|[" + _UNSEEN + "]{3,}")


def _escape(match):
    return "".join(f"\\x{code:02x}" if code < 0x100 else
                   f"\\u{code:04x}" if code < 0x10000 else f"\\U{code:08x}"
                   for code in map(ord, match.group()))


def shown(text):
    """text as a message shows it: each control character but a tab and a
    line break written as its escape (an escape character as \\x1b, a
    right-to-left override as \\u202e, a file name's undecodable byte 0x9b
    as \\udc9b), so that a file's name, a page's words, or a program's
    output can't move the cursor, color the screen, set a terminal's
    title, reach a terminal that lets a sequence fill the clipboard, or
    show its letters in another order than they're in; and so that they
    can't hold words a person doesn't see, in characters that draw nothing
    (a tag as \\U000e0041; _UNSEEN). A message's stream writes a line break
    so too, unless it's the program's own (lines)."""
    return _CONTROLS.sub(_escape, text)


class _Lines(str):
    """A message of several lines, whose line breaks are the program's own
    (lines, passed_on). print, sys.exit, and an exception that carries it
    hand it on as it is, and so does + with more text, whose own line
    breaks are not the program's; in an f-string it's text as any other."""
    __slots__ = ()

    def __str__(self):
        return self

    def __add__(self, more):
        return _Lines(str.__add__(self, _one_line(more)))

    def __radd__(self, before):
        return _Lines(str.__add__(_one_line(before), self))

    def replace(self, old, new, count=-1):
        return _Lines(super().replace(old, _one_line(new), count))


def _one_line(text):
    """text with each line break in it as its escape, unless they're a
    program's own (_Lines)."""
    return text if isinstance(text, _Lines) else text.replace("\n", "\\x0a")


def lines(*parts):
    """A message of several lines, a line for each of parts (text, or an
    exception, which is what it says), as a program says it:

        die(lines("These can't be packed:", *names, "Nothing was packed."))

    A file's name can hold a line break, and so can the name of a part
    inside a file and a setting's. What came after it was a line of its
    own in what a run said, so a file from elsewhere could have the run
    say an error it didn't find, or a command to type (measured,
    2026-12-23). So a message is one line, whatever it holds: a line
    break in it is shown as its escape, \\x0a (_Messages), and a message
    of more lines gives each to this, where one in a part is shown so too.
    A part that is lines itself keeps its own."""
    return _Lines("\n".join(_one_line(str(part)) for part in parts))


def passed_on(text):
    """What another program said, its lines kept, for a message or a part
    of one (lines). What it says of a name is its own: this can't tell a
    line break in one from the program's. What Pandoc said goes through
    pandoc_said, which can."""
    return _Lines(text)


# How a line begins that is a message of its own in what Pandoc says: one
# of its log ([WARNING] ...), or of a filter here ([html-raw] ...,
# markdown-source: ...). Two spaces begin each later line of a warning.
_PANDOC_OWN = ("[", "markdown-source: ", "media-extensions: ")

# Up to the line break that's Pandoc's own in each kind of message of its
# log that has one, what follows it being Pandoc's too (Pandoc 3.15's
# Text.Pandoc.Logging, showLogMessage, and what calls it). A page's words
# before it can hold the same words, so it's the last such break, or the
# one before a last line in fixed words. A failed fetch's own lines, the
# request it made, aren't told from a picture's name that imitates them.
_PANDOC_BREAK = re.compile(
    r"\A\[[A-Z]+\] (?:"
    r"(?!.*, rendering as TeX\n*\Z)Could not convert TeX math .*, rendering as TeX:(?=\n)"
    r"|(?:Could not parse CSS:|Could not highlight code block:"
    r"|Could not load translations for [^\n]*|\[makePDF\] [^\n]*)(?=\n)"
    r"|Could not fetch resource .*(?=\nReplacing image with description\.\Z)"
    r"|Invalid 'lang' value .*(?=\nUse an IETF language tag like 'en-US'\.\Z)"
    r"|Could not deduce format from file extension .*(?=\nDefaulting to \w+\Z))", re.S)
# The file the words Pandoc stops with name, where they begin with it.
_PANDOC_NAMED = re.compile(
    r"(?:Error running Lua:\n)?(?:"
    r"""(?:Error(?: parsing YAML metadata)? at |Error compiling template ')"""
    r'"(.+?)" \(line \d+, column \d+\)'
    r"|(?:Invalid XML in|Error running filter|Error reading bibliography file) '(.+?)':\n"
    r"|(?:Could not find (?:data|metadata) file|File) '(.+)'"
    r"(?: not found in resource path)?\n*\Z)", re.S)


def _pandoc_message(text):
    """A message of Pandoc's log, or a filter's, with one line break or
    more in it, as a run shows it: one line, a line break in a name or a
    page's words shown as its escape, but for the breaks that are Pandoc's
    own (_PANDOC_BREAK). Pandoc writes two spaces before each line of a
    message but the first, whoever's the break is, so taking them away
    gives back what it was."""
    whole = text.replace("\n  ", "\n")
    own = _PANDOC_BREAK.match(whole)
    at = own.end() if own else len(whole)
    return _one_line(whole[:at]) + whole[at:].replace("\n", "\n  ")


def _pandoc_stop(text):
    """The words Pandoc stops with, as a run shows them: each line after
    the first two spaces in, and the file they name on one line. It's
    named as Pandoc was given it, or as the book gives it, and in lines
    that are Pandoc's own: where the reader stopped, and the line there."""
    names = _PANDOC_NAMED.match(text)
    name = next(filter(None, names.groups()), "") if names else ""
    if not name:
        # What the system says of a file, whose name comes first.
        words = text.rstrip("\n")
        at = max(words.rfind(": withBinaryFile: "), words.rfind(": openBinaryFile: "), 0)
        name = "" if "\n" in words[at:] else words[:at]
    if "\n" in name:
        text = text.replace(name, _one_line(name))
    first, *rest = text.split("\n")
    return "\n".join([first] + ["  " + line if line.strip() else line for line in rest])


def _broken_names(command):
    """What finds the names in command (a program's arguments) that hold a
    line break, as Pandoc says them, or None where none does. Pandoc shows
    a byte of a name that isn't UTF-8 as U+FFFD."""
    names = set()
    for given in map(os.fspath, command):
        names.update(name for name in (given, given.partition("=")[2])
                     if "\n" in name and name.strip())
    return re.compile("|".join(
        "".join("\ufffd" if "\ud800" <= c <= "\udfff" else re.escape(c) for c in name)
        for name in sorted(names, key=len, reverse=True))) if names else None


def pandoc_said(text, command):
    """What Pandoc said, for a message or a part of one: a line for each
    message of its log's and each filter's, with the lines Pandoc itself
    gives one two spaces in, and then the words it stopped with, each line
    after their first two spaces in. command is what it was run with.

    Pandoc names a file as it was given it, and a picture as the page
    does. So a line break in the name of a page it warned of broke the
    warning's line, two spaces before what followed, and in the words it
    stops with began a line: a page whose metadata it couldn't read, and
    LaTeX it stopped on, had a run say a line that was all the name's
    (measured, 2026-12-23, Pandoc 3.15). It's shown as its escape here, as
    in any message (lines). Which breaks are Pandoc's own is known by the
    kind of message, and one of a kind not known here is one line. In the
    words it stops with, whose lines are of many kinds, the names are
    looked for: command's, and the one the words begin with. A name found
    in neither way still begins no line, unless it begins as a message
    does and is one Pandoc couldn't find, which only command tells."""
    broken = _broken_names(command)
    if broken:
        text = broken.sub(lambda name: _one_line(name.group()), text)
    said, waiting = [], text.split("\n")
    waiting.reverse()
    while waiting:
        line = waiting.pop()
        if line.startswith(_PANDOC_OWN):
            held = [line]
            while waiting and waiting[-1].startswith("  "):
                held.append(waiting.pop())
            said.append(_pandoc_message("\n".join(held)) if len(held) > 1 else line)
        elif line.strip() and not line.startswith("  "):
            said.append(_pandoc_stop("\n".join([line] + waiting[::-1])))
            break
        else:
            said.append(line)
    return _Lines("\n".join(said))


class PandocSays:
    """What Pandoc says as it runs with command, given to heard a line at a
    time, as pandoc_said gives it: each message once it's whole, which the
    next one's first line tells. The words it stops with are its last, and
    are given whole, by rest, as is the last message; and so is everything
    where command names a file with a line break in it, which a line alone
    can't be told from."""

    def __init__(self, command):
        self._command = command
        self._held = []
        self._to_the_end = _broken_names(command) is not None

    def heard(self, line):
        said = ""
        if line.strip() and not line.startswith("  ") and not self._to_the_end:
            said = self.rest()
            self._to_the_end = not line.startswith(_PANDOC_OWN)
        self._held.append(line)
        return said

    def rest(self):
        said, self._held = "".join(self._held), []
        return pandoc_said(said, self._command)


def log_lines(said):
    """A program's log as a run quotes it in a message: its lines, given
    as a text or a list, each two spaces in, so that none begins a line
    of what the run says and none can be taken for the run's own words.
    A book's LaTeX can write any line to LaTeX's log (an error message of
    its own making, a typeout), and a run that quoted the log's lines as
    they came began a line with a book's words (measured, 2026-12-24). A
    list, for lines(), or for passed_on once joined; an empty line stays
    empty."""
    if isinstance(said, str):
        said = said.split("\n")
    return ["  " + line if line.strip() else "" for line in said]


# What Python before 3.11 writes at once between two exceptions of a
# traceback, itself and not through the traceback module.
_BETWEEN = ("\nThe above exception was the direct cause of the following exception:\n\n",
            "\nDuring handling of the above exception, another exception occurred:\n\n")


def _library_lines(text):
    """text as a message's stream writes it where one of the library's
    modules writes several lines of its own at once, a traceback, a usage
    message, or a warning and the code it's about, or None where the
    caller of the stream's write is none of them (print is no frame of
    its own). The module's own line breaks are kept. One in the words it
    was given is shown as its escape, as in any message: an exception's
    words, a usage error's, and a warning's can each hold a file's name,
    and what came after a line break in one was a line of its own
    (measured, 2026-12-23)."""
    if text in _BETWEEN:
        return text
    try:
        caller = sys._getframe(2)
    except ValueError:      # the interpreter's own, a piece of a line at a time
        return None
    module = caller.f_globals.get("__name__")
    if module == "traceback":
        # A frame's lines begin two spaces in, an exception group's too,
        # and the words between two exceptions begin with a line break.
        # What's left is an exception's kind and what it says.
        if text.startswith(("  ", "\n")):
            return text
    elif module == "argparse":
        # A usage or a help message is the parser's own lines. What error
        # was given, it says through exit, after the usage.
        said_by = caller.f_back
        if said_by is None or said_by.f_code.co_name != "exit":
            return text
    elif module in ("warnings", "_py_warnings"):    # the second from Python 3.14 on
        # The warning, and then the line of code it's about, two spaces in.
        warning, _, code = text[:-1].rpartition("\n")
        if code.startswith("  "):
            return _one_line(warning) + "\n" + code + text[-1]
    else:
        return None
    return _one_line(text[:-1]) + text[-1]


class _Messages:
    """A stream of messages: a control character as its escape (shown), a
    line break inside a message too, unless it's the program's own
    (lines), and, once named, a file of the project's by its path from
    the project's folder (name_from_project)."""

    def __init__(self, stream, line_ends=False):
        self._stream = stream
        self._inside = None
        # A carriage return before a line break, which ends a CSV's row,
        # kept as it is, for a terminal moves to the line's start and then
        # to the next whatever it shows.
        self._line_ends = line_ends

    def name_from(self, roots):
        # A path of the project's: the folder, a separator, and a name
        # after it. The folder itself, and a folder merely beginning with
        # its name, are left as they are.
        self._inside = re.compile(
            "(?:" + "|".join(re.escape(root + os.sep) for root in roots) + r")(?=\.?\w)")

    def write(self, text):
        # Standard output that holds no messages, on a terminal: a list, a
        # table, or a document, whose lines are its own.
        if not self._line_ends and "\n" in text[:-1] and not isinstance(text, _Lines):
            text = _library_lines(text) or _one_line(text[:-1]) + text[-1]
        # A command a run echoes ("+ pandoc ...") is run in another
        # folder, and is printed as it was run.
        if self._inside is not None and not text.startswith("+ "):
            text = self._inside.sub("", text)
        if self._line_ends:
            return self._stream.write("\r\n".join(shown(part) for part in text.split("\r\n")))
        return self._stream.write(shown(text))

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _terminal(stream):
    """Whether stream is a terminal's."""
    try:
        return stream is not None and stream.isatty()
    except (AttributeError, ValueError, OSError):
        return False


def name_from_project(root=None, stdout=False):
    """Have this program's messages name a file of the project's by its
    path from the project's folder (output/reports/book/x.csv), as the
    pages on a project's folders do, and not by its whole path, which is
    longer, differs from one computer to the next, and tells whoever
    reads the messages where on the computer the project is kept. root
    is the project's folder; left out, it's the one the run that started
    this program named (NAMED_FROM), and with neither nothing changes. A
    program that starts others gives root, which they inherit.

    What's written to standard error is a message. Standard output is
    left as it is unless stdout says it holds messages too: a tool whose
    standard output is read by the run that started it (the files
    split-pages.py, build-epub.py, and build-pdf.py wrote, a line each)
    writes whole paths there, which are read from another folder. On a
    terminal, though, a person reads it, so a control character there is
    shown as its escape all the same, its paths kept whole: a book's file
    names reach those lines, and its tables' labels table-census.py's CSV.

    Every message, with a project's folder or without one, shows a
    control character as its escape (shown), and is one line, unless the
    program gives it several (lines): a book's file names and words reach
    the messages, a terminal acts on such characters, and a reader takes
    a line for the program's, so every program a person or a front end
    runs calls this first."""
    # Python 3.13 on colors a traceback on a terminal, and 3.14 a usage
    # message, by the characters that are shown as their escapes here.
    os.environ.setdefault("PYTHON_COLORS", "0")
    streams = []
    for name in ("stderr",) + (("stdout",) if stdout else ()):
        stream = getattr(sys, name)
        if stream is not None and not isinstance(stream, _Messages):
            setattr(sys, name, _Messages(stream))
        if getattr(sys, name) is not None:
            streams.append(getattr(sys, name))
    if not stdout and _terminal(sys.stdout) and not isinstance(sys.stdout, _Messages):
        sys.stdout = _Messages(sys.stdout, line_ends=True)
    if root is not None:
        os.environ[NAMED_FROM] = os.path.abspath(root)
    root = os.environ.get(NAMED_FROM, "")
    if not os.path.isabs(root) or not os.path.isdir(root):
        return
    roots = sorted({os.path.abspath(root), os.path.realpath(root)}, key=len, reverse=True)
    if any(os.path.dirname(one) == one for one in roots):   # the file system's root
        return
    for stream in streams:
        stream.name_from(roots)


# The file in output/ that says a run made the folder, and what it holds:
# a run writes into output/ and replaces what's there, so it takes only a
# folder it made itself.
MARKER = ".textbookimprover"
MARKER_TEXT = ("TextbookImprover writes this folder: everything in it is made from the "
               "project's sources and settings, and deleting it is always safe.\n")
_LOCKS = []


def claim_output(folder, nothing="Nothing was converted."):
    """Make the project's output/ this run's: an output/ that holds
    something and wasn't made by a run stops it, and a new or empty one
    gets the marker. Nothing in a folder that isn't a project, which
    has no output/. nothing is the message's last sentence."""
    project = of(folder)
    if not isinstance(project, Tree):
        return None
    output = project.top("output")
    marker = os.path.join(output, MARKER)
    if os.path.islink(output) or (os.path.lexists(output) and not os.path.isdir(output)):
        raise Refused(f"{output} is a link or a file, where a project keeps the folder a "
                      "run writes. Move it away and run this again.")
    if os.path.isdir(output) and not os.path.isfile(marker) and os.listdir(output):
        raise Refused(
            f"{output} holds files and wasn't made by a run (it has no {MARKER}). A run "
            "writes into output/ and replaces what's there, so it takes only a folder it "
            "made. Move or rename the folder; if an earlier version's run made it, delete "
            f"it. {nothing}")
    os.makedirs(output, exist_ok=True)
    if not os.path.isfile(marker):
        # Through no link: one left at the marker's name since output/ was
        # looked at, just above, would have the marker written wherever it
        # leads.
        with open_below(output, marker, "w", encoding="utf-8") as fh:
            fh.write(MARKER_TEXT)
    return marker


def lock(folder, nothing="Nothing was converted."):
    """Hold the project for this run: a second
    run in the same project stops while the first goes, since both would
    write the same files. The lock is the operating system's on
    output/work/lock, let go when the run ends however it ends; where
    there's no such lock (Windows itself), there's none."""
    project = of(folder)
    if not isinstance(project, Tree):
        return None
    try:
        import fcntl
    except ImportError:
        return None
    work = project.top("output", "work")
    os.makedirs(work, exist_ok=True)
    path = os.path.join(work, "lock")
    handle = open_below(project.root, path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.seek(0)
        holder = handle.read().strip()
        handle.close()
        raise Refused(
            f"Another run is going in this project ({os.path.abspath(project.root)})"
            + (f", process {holder}" if holder.isdigit() else "")
            + f". Wait for it to end, or stop it, and run this again. {nothing}") from None
    handle.seek(0)
    handle.truncate()
    handle.write(f"{os.getpid()}\n")
    handle.flush()
    _LOCKS.append(handle)          # kept open, and so held, until the run ends
    return path


# The folders of a project that a run reads or writes whole. One that is
# a link would take the run wherever it leads, out of the project too: a
# project unpacked with output as a link would have the link's target
# written and emptied, and one with src/book as a link would have another
# folder's files read as the book's.
OWN_FOLDERS = ("src", "sidecars", "output", "originals", "upstream")

# What output/ keeps for itself, which no target's folder is named.
OUTPUT_OWN = ("reports", "work", "packages")


def open_below(top, path, mode="w", **options):
    """path, a file under top, opened as open(path, mode, **options) would
    open it ("w", "wb", or "a+"), but through no link: not the file's own, which
    a run never writes through, and not a folder's on the way from top.
    For a file the run writes before or outside the sandbox, in output/
    say, where a program a run started inside the sandbox could have left
    a link to a file of the person's own. A link on the way stops with
    Refused, naming it. top itself may be a link; a person chose it."""
    flags = {"w": os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
             "wb": os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0),
             "a+": os.O_RDWR | os.O_CREAT | os.O_APPEND}[mode]
    relative = os.path.relpath(os.path.abspath(path), os.path.abspath(top))
    if relative.split(os.sep)[0] == os.pardir:
        # path given by way of top's real path
        top = os.path.realpath(top)
        relative = os.path.relpath(os.path.abspath(path), top)
    parts = relative.split(os.sep)
    if relative == "." or parts[0] == os.pardir or os.path.isabs(relative):
        raise ValueError(f"{path} isn't under {top}")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)

    def refused(at):
        shown = os.path.join(top, *parts[:at + 1])
        target = os.readlink(shown) if os.path.islink(shown) else "something not a folder"
        return Refused(f"{shown} is a link (to {target}), where a run writes a file of its "
                       "own: it would write wherever the link leads. Delete it, and run "
                       "this again.")
    if not (nofollow and directory and os.open in getattr(os, "supports_dir_fd", ())):
        # No opening by folder (Windows): each step looked at, then opened.
        for at in range(len(parts)):
            if os.path.islink(os.path.join(top, *parts[:at + 1])):
                raise refused(at)
        return open(path, mode, **options)
    held = os.open(top, os.O_RDONLY | directory)
    try:
        for at, part in enumerate(parts[:-1]):
            try:
                below = os.open(part, os.O_RDONLY | directory | nofollow, dir_fd=held)
            except OSError as error:
                if os.path.islink(os.path.join(top, *parts[:at + 1])):
                    raise refused(at) from None
                raise error
            os.close(held)
            held = below
        try:
            fd = os.open(parts[-1], flags | nofollow | getattr(os, "O_CLOEXEC", 0), 0o666,
                         dir_fd=held)
        except OSError:
            if os.path.islink(path):
                raise refused(len(parts) - 1) from None
            raise
    finally:
        os.close(held)
    return os.fdopen(fd, mode, **options)


def refused_link(folder, parts=()):
    """The first of a project's own folders that is a link, as a message,
    or None: src/, sidecars/, output/, originals/, and upstream/, a part's
    folder in each of the first two, output/packages/ and
    output/reports/, output/work/, and under it tmp/, staging/ and
    replaced/ and their folders for targets and packages, fetched/,
    where a part's repository is fetched, and source-metadata/ and
    strip-sources/, where a part's files are copied to be stripped."""
    names = list(OWN_FOLDERS) + [os.path.join("output", "packages"),
                                 os.path.join("output", "reports"),
                                 os.path.join("output", "work")] + [
        os.path.join("output", "work", *below)
        for below in (("tmp",), ("staging",), ("staging", "targets"), ("staging", "packages"),
                      ("replaced",), ("replaced", "packages"), ("fetched",),
                      ("source-metadata",), ("strip-sources",))]
    for part in parts:
        names += [os.path.join("src", part), os.path.join("sidecars", part)]
    for name in names:
        path = os.path.join(folder, name)
        if os.path.islink(path):
            return (f"{path} is a link (to {os.readlink(path)}), where a project keeps "
                    "a folder of its own: a run would read or write wherever it leads. Put "
                    "the folder itself there")
    return None


def outward_link(folder):
    """The first link under the project's output/ that leads out of the
    project, as a message, or None. Nothing a run writes there leads out
    (a LaTeX copy's links lead to the book's own files), and the run's own
    work on output/ before and after the sandbox, which can reach what the
    sandbox doesn't show, must follow none: a book whose code ran in the
    sandbox could have left one to have that work write elsewhere. No
    link is followed in looking."""
    project = of(folder)
    if not isinstance(project, Tree):
        return None
    root = os.path.realpath(project.root)
    output = project.top("output")
    if not os.path.isdir(output) or os.path.islink(output):
        return None
    for here, dirs, names in os.walk(output):
        for name in sorted(names) + sorted(dirs):
            path = os.path.join(here, name)
            if not os.path.islink(path):
                continue
            real = os.path.realpath(path)
            if real != root and not real.startswith(root.rstrip(os.sep) + os.sep):
                return (f"{path} is a link that leads out of the project (to "
                        f"{os.readlink(path)}), which no run makes: the run's own work on "
                        "output/ would read or write wherever it leads. Delete it, or the "
                        "folder it's in")
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(here, d)))
    return None


def tex_tree():
    """The TeX tree's folder, where kpsewhich says, or None."""
    kpsewhich = shutil.which("kpsewhich")
    if not kpsewhich:
        return None
    done = subprocess.run([kpsewhich, "-var-value=TEXMFROOT"], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL)
    found = done.stdout.strip()
    return os.path.realpath(found) if found else None


def _holds(folder, path):
    folder, path = os.path.realpath(folder), os.path.realpath(path)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def refused_root(root, home=None, own=None, tex=tex_tree):
    """Why root can't be a project's folder, or None. Everything in a
    project's folder is the project's to read, so a folder that holds
    more than a book (a home folder's keys, another project, the programs
    a run starts) can't be one: a hostile book's ![](.ssh/id_rsa) would
    be inside it. home, own (TextbookImprover's folder), and tex (what
    finds the TeX tree) are given by a check."""
    real = os.path.realpath(root)
    home = os.path.realpath(home or os.path.expanduser("~"))
    own = own or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if real == os.sep:
        return "it's the file system's root"
    if real == home:
        return "it's your home folder; make a folder for the book and run it there"
    if re.match(r"^/mnt/[a-zA-Z](/|$)", real):
        return ("it's on a Windows drive (" + real[:6] + "); WSL reads those slowly and "
                "can't keep their files' permissions. Copy the book into your WSL home")
    if os.pathsep in real:
        return ("its path holds a colon, which TEXINPUTS and Pandoc's resource path take "
                "as a separator")
    if _holds(real, home):
        return "it holds your home folder"
    if _holds(real, own):
        return "it holds TextbookImprover's own folder"
    tree = tex() if tex else None
    if tree and _holds(real, tree):
        return "it holds the TeX tree"
    parent = os.path.dirname(real)
    while parent and parent != os.path.dirname(parent):
        marker = os.path.join(parent, "output", ".textbookimprover")
        if os.path.isfile(marker) or (os.path.isdir(os.path.join(parent, "src")) and any(
                os.path.isfile(os.path.join(parent, name))
                for name in (PROJECT_NAME, CONFIG_NAME, PACKAGING_NAME))):
            return f"it's inside another project, {parent}"
        parent = os.path.dirname(parent)
    return None


def inside_project(folder):
    """The project a folder is in the sources or the outputs of (the
    nearest folder above it named src or output whose own parent holds
    src/ and a settings file, or a marked output/), or None: a tool run
    there is told where the project is, and doesn't adopt it."""
    here = os.path.realpath(folder)
    while here != os.path.dirname(here):
        parent = os.path.dirname(here)
        if os.path.basename(here) in ("src", "output") and (
                os.path.isfile(os.path.join(parent, "output", ".textbookimprover"))
                or (os.path.isdir(os.path.join(parent, "src")) and any(
                    os.path.isfile(os.path.join(parent, name))
                    for name in (PROJECT_NAME, CONFIG_NAME, PACKAGING_NAME)))):
            return parent
        here = parent
    return None


_KNOWN = {}
# The part this run builds, when the driver has said: a run builds one
# part, and every path asked for without a part's name is that part's.
_PART = [None, None]


def settings_not_files(folder):
    """Why one of a project's settings files can't be read as one, as a
    message, or None: project.yaml, conversion.yaml, or packaging.yaml at
    the project's top that is a named pipe, a socket, or a device
    (filekinds.special). A run and a builder each open them several
    times before a page is read, and a pipe nobody writes to never ends:
    each waited for as long as it was left, using no processor time for
    --max-time to count (measured, 2026-12-27). A link to one is
    followed, as opening it would."""
    import filekinds
    for name in (PROJECT_NAME, CONFIG_NAME, PACKAGING_NAME):
        why = filekinds.special(os.path.join(folder, name))
        if why:
            return f"{name} can't be read as a settings file: {why}"
    return None


def by_hand(folder, nothing="Nothing was built."):
    """For a tool that builds, run by hand in a project and not started
    by a run: what a run does before it writes anything, done here. The
    folder is one a project may be (refused_root), none of its own
    folders is a link (refused_link), no link in output/ leads out of the
    project (outward_link), each settings file is one that can be read
    (settings_not_files), output/ is one a run made
    (claim_output), no other run is going (lock), what a stopped run left
    of its builds is put right (settle), and this process's temporary
    files are kept in the project (use_tmp). Stops with the reason,
    nothing its last sentence; returns the notes to print, one for each
    folder put back."""
    root = os.path.abspath(folder)
    why = refused_root(root)
    if why:
        raise Refused(f"{root} can't be a project's folder: {why}. {nothing}")
    try:
        parts = sorted(entry.name for entry in os.scandir(os.path.join(root, "src")))
    except OSError:
        parts = []
    why = refused_link(root, parts) or outward_link(root) or settings_not_files(root)
    if why:
        raise Refused(f"{why}. {nothing}")
    claim_output(root, nothing)
    lock(root, nothing)
    use_tmp(root)
    return [f"NOTE: output/{name}/ is put back as it was: an earlier run stopped while "
            "replacing it." for name in settle(root)]


def set_part(part, folder=None):
    """Make part the one every path is asked of in this run: the driver
    says so once it knows which part it builds, and passes --part to each
    script it starts, which says so too, each with the project's folder."""
    if part is not None and not PART_NAME.match(str(part)):
        raise Refused(f"{part!r} can't be a part's name: a lowercase letter, then lowercase "
                      "letters, digits, - and _.")
    _PART[:] = [str(part) if part else None, folder if part else None]


def run_part():
    """The part this run builds, when the driver has said, or None."""
    return _PART[0]


def contents_apply():
    """Whether the project's contents and numbering are this run's
    part's: they order and number the book's pages, so a run of another
    part (its decks) has neither."""
    if not _PART[0] or _PART[1] is None:
        return True
    project = of(_PART[1])
    return not isinstance(project, Tree) or _PART[0] == project.default_part()


def add_part_option(parser):
    """The --part option of a script the driver starts for one part."""
    parser.add_argument("--part", default=None, metavar="NAME",
                        help="the part of the project to work on, as convert.py passes "
                             "it; the book's when left out")


def of(folder="."):
    """The Project for a folder, the same object each time it's asked
    for; a Project is given back as it is."""
    if isinstance(folder, Project):
        return folder
    if folder not in _KNOWN:
        _KNOWN[folder] = (Tree if is_tree(folder) else Project)(folder)
    return _KNOWN[folder]


def forget(folder):
    """Ask again what layout a folder is in, the next time it's asked
    for: for the run that lays a project out itself, by making its parts'
    folders, after it had asked."""
    _KNOWN.pop(folder, None)


def argument(path):
    """A path as a program is given it: one that begins with "-" as
    ./path, which no program reads as one of its options. Pandoc took a
    page named --lua-filter=notes.md, given bare, for an order to run
    notes.md as a Lua program."""
    path = os.fspath(path)
    return os.path.join(os.curdir, path) if path.startswith("-") else path


# -- a target built beside its folder ----------------------------------------
#
# A run builds each target in output/work/staging/targets/<target>/ and
# puts the folder in output/<target>/'s place when the build is done, so
# that a build that fails or is stopped leaves the last good output, and
# a target's folder holds one build's files and no earlier one's.

STAGING = ("output", "work", "staging", "targets")
PACKAGE_STAGING = ("output", "work", "staging", "packages")
REPLACED = ("output", "work", "replaced")
STAMPS = ("output", "work", "stamps")
_STAGED_IN = ((os.path.join(*STAGING) + os.sep, "output"),
              (os.path.join(*PACKAGE_STAGING) + os.sep, os.path.join("output", "packages")))
_BESIDE = [False]


def build_beside(folder, on=True):
    """Have this process build each target of the project beside its
    folder: target_dir answers the folder under
    output/work/staging/ until put_in_place swaps it in. Said by the run
    and by each builder the run starts; a builder run by hand writes the
    target's folder itself, as it did. Nothing in a folder that isn't a
    project."""
    _BESIDE[0] = bool(on) and isinstance(of(folder), Tree)
    return _BESIDE[0]


def builds_beside():
    """Whether this process builds each target beside its folder."""
    return _BESIDE[0]


def adopt(sample, place, verb=None):
    """What a person does to use a sample a run wrote, as a message says
    it: "rename it to project.yaml" where the sample lies beside the file
    it stands for, and "move it to ./project.yaml" where it's in a folder
    of the run's own, which nothing reads a setting from. verb, the same
    as the message's last words on it ("renaming it", "moving it there")."""
    beside = os.path.dirname(os.path.abspath(sample)) == os.path.dirname(os.path.abspath(place))
    if verb:
        return "renaming it" if beside else "moving it there"
    return f"rename it to {os.path.basename(place)}" if beside else f"move it to {place}"


def placed(path):
    """A path in a target's or a package's folder as a message names it:
    where it will be once the folder is in place, not where it's built."""
    for built, kept in _STAGED_IN:
        head, found, rest = str(path).partition(built)
        if found and (not head or head.endswith(os.sep)):
            return os.path.join(head, kept, rest)
    return path


def linked_above(root, path, itself=False):
    """The first folder from root down to the one that holds path that
    is a link, or None; with itself, path too. root is the project's
    folder, which may be reached through a link of the person's own."""
    root, path = os.path.abspath(root), os.path.abspath(path)
    below = os.path.relpath(path if itself else os.path.dirname(path), root)
    here = root
    for name in below.split(os.sep):
        if name in ("", os.curdir):
            continue
        here = os.path.join(here, name)
        if os.path.islink(here):
            return here
    return None


# Of the project's own folders, those whose folders are looked in too for
# a link (own_links): a part's under src/ and sidecars/, a target's under
# output/, and a part's again in the last two.
OWN_HOLD = (("src",), ("sidecars",), ("upstream",), ("output",), ("output", "work"),
            ("output", "reports"))


def own_links(top):
    """The links among the folders a project keeps its files in, from the
    project's folder top down to a part's or a target's (OWN_HOLD), by
    their paths from top. No program of TextbookImprover's makes one, and
    one that wrote in the project's folder, inside its sandbox, may have
    been taken over by what it read (unpacking.start_inside)."""
    found = set()
    for names in OWN_HOLD:
        folder = os.path.join(top, *names)
        if linked_above(top, folder, itself=True):
            if os.path.islink(folder):
                found.add("/".join(names))
            continue
        try:
            with os.scandir(folder) as entries:
                found.update("/".join(names + (entry.name,)) for entry in entries
                             if entry.is_symlink())
        except OSError:
            pass
    return found


def linked_cache(cache, folders):
    """What to say where one of folders, those of the cache of OpenStax's
    exercises that a fetch writes in, is a link, or is reached through
    one, or None. A cache from someone else can hold one, and what's
    fetched would go wherever it leads; and the unpacker in its sandbox,
    shown the cache alone, would find nothing there. The cache's own
    folder may be reached through one: that's the person's. Here, since
    util/fetch-exercises.py has no PyYAML and lib/bankfetch.py no lxml."""
    top = os.path.realpath(cache)
    for folder in folders:
        link = linked_above(top, os.path.join(top, folder), itself=True)
        if link:
            return (f"In the cache of OpenStax's exercises, {os.path.relpath(link, top)} is a "
                    f"link (to {shown(os.readlink(link))[:200]}), and what's fetched isn't "
                    "written through one, so nothing was fetched. Take the link out; to keep "
                    "the cache elsewhere, make its whole folder a link, and nothing in it.")
    return None


def own_folder(root, path, itself=True, nothing="Nothing more was built."):
    """Stop where path, a place in the project that a run moves, writes,
    or deletes outside the sandbox, is reached through a link: the run
    would do so wherever the link leads, out of the project too. What a
    build writes into output/ is written inside the sandbox, by programs
    run on the book's own files, so a link there is the book's to make,
    and it's looked for each time, not once as the run begins."""
    link = linked_above(root, path, itself)
    if link:
        raise Refused(f"{link} is a link (to {os.readlink(link)}), where a run keeps a "
                      "folder of its own: the run would write or delete wherever it leads. "
                      f"Delete the link and run this again. {nothing}")
    return path


# Left by any process of a run that puts a built folder in place, for the
# run that holds the lock: a run that stops having put nothing in place
# leaves output/ as the last build left it, and so its build record too
# (convert.py's write_record). Taken away as that run starts
# (buildrecord.clear_fragments).
PLACED_MARK = ("output", "work", "record", "placed")


def placed_this_run(root):
    """Whether a process of this run has put a built folder in place."""
    return os.path.isfile(os.path.join(root, *PLACED_MARK))


def _mark_placed(root):
    folder = own_folder(root, os.path.join(root, *PLACED_MARK[:-1]))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, PLACED_MARK[-1])
    if not os.path.isfile(path):
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o644))


def _swap(root, built, place, kept):
    """built put in place's stead by two renames, what was there held in
    kept between them and then deleted, and the run's mark that it put
    something in place left (PLACED_MARK); place. Nothing where nothing was
    built, or the process doesn't build beside. No folder that holds any
    of the three, from the project's folder down, may be a link, nor
    built itself (own_folder)."""
    if not _BESIDE[0] or not os.path.lexists(built):
        return place
    own_folder(root, built)
    for path in (place, kept):
        own_folder(root, path, itself=False)
    if not os.path.isdir(built):
        return place
    try:
        _delete(kept)
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        os.makedirs(os.path.dirname(place), exist_ok=True)
        if os.path.lexists(place):
            os.rename(place, kept)       # a link is moved, never followed
        os.rename(built, place)
        _mark_placed(root)
        _delete(kept)
        for emptied in (os.path.dirname(kept), os.path.dirname(os.path.dirname(kept)),
                        os.path.dirname(built), os.path.dirname(os.path.dirname(built))):
            if os.path.basename(emptied) != "work" and os.path.isdir(emptied) \
                    and not os.listdir(emptied):
                os.rmdir(emptied)
    except OSError as exc:
        raise Refused(f"{place} couldn't be replaced by what this run built ({exc}). "
                      f"What was built is in {built}; an earlier folder, where there "
                      f"was one, is there still or in {kept}, and the next run puts "
                      "it back.") from None
    return place


def _delete(path):
    """A folder and what it holds, or a file or link, no link followed."""
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def settle(folder):
    """Put right what a stopped run left of its builds, in the layout
    with src/, before this run builds anything: a folder in
    output/work/replaced/ goes back to output/ when the target's folder
    is missing there (the run stopped between a swap's two steps), and is
    deleted when it isn't (it stopped after them), a package's folder
    under replaced/packages/ likewise; every unfinished build in
    output/work/staging/ is deleted. The names put back, as a list (a
    package's as packages/<name>).
    The marker and the lock come first, as for the temporary folder; only
    a folder's name that a target's can be is put back."""
    project = of(folder)
    if not isinstance(project, Tree):
        return []
    back = []
    kept = project.top(*REPLACED)
    for path in (kept, project.top("output", "work", "staging"), project.top(*STAMPS)):
        if os.path.islink(path) or (os.path.lexists(path) and not os.path.isdir(path)):
            raise Refused(f"{os.path.abspath(path)} is a link or a file, where a run keeps "
                          "the folders it's building or its stamps. Move it away and run "
                          "this again.")
    def restore(held, place_in, label):
        for name in sorted(os.listdir(held)):
            was = os.path.join(held, name)
            place = project.top(*place_in, name)
            # A folder is put back, or deleted, only where no link leads
            # there: output/packages as a link would have it moved to
            # wherever the link leads.
            for path in (was, place):
                own_folder(project.root, path, itself=False, nothing="Nothing was converted.")
            if PART_NAME.match(name) and len(name) <= 64 and os.path.isdir(was) \
                    and not os.path.islink(was) and not os.path.lexists(place) \
                    and (place_in != ("output",) or name not in OUTPUT_OWN):
                os.makedirs(os.path.dirname(place), exist_ok=True)
                os.rename(was, place)
                back.append(label + name)
            else:
                _delete(was)
    if os.path.isdir(kept):
        packages = os.path.join(kept, "packages")
        if os.path.isdir(packages) and not os.path.islink(packages):
            restore(packages, ("output", "packages"), "packages/")
        restore(kept, ("output",), "")
    _delete(project.top("output", "work", "staging"))
    return back


def outside_links(folder, part=None):
    """Each link among a part's sources and sidecars that leads out of
    its folder, a link to a link followed to its end, as (the link, from
    the project's top; what it says it leads to, as written, which names
    nothing of the machine's the project didn't). A part reads only its own
    folders, so such a link stops a run wherever it's met: one in a
    project unpacked from elsewhere would have a file of the reader's
    machine read as the book's. A link inside the folder is the book's
    own, and a dot name isn't read, so neither is looked into."""
    project = of(folder)
    if not isinstance(project, Tree):
        return []
    part = project.part(part)
    root = os.path.realpath(project.root)
    found = []
    for kept in (project.sources(part), project._in("sidecars", part)):
        top = os.path.realpath(kept)
        if not os.path.isdir(kept):
            continue
        for here, dirs, names in os.walk(kept):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(names) + dirs:
                path = os.path.join(here, name)
                if name.startswith(".") or not os.path.islink(path):
                    continue
                real = os.path.realpath(path)
                if real != top and not real.startswith(top.rstrip(os.sep) + os.sep):
                    found.append((os.path.relpath(path, root).replace(os.sep, "/"),
                                  os.readlink(path)))
            # A linked folder is the link's own matter, above, not walked.
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
    return found


def links_in_copy(folder, copy):
    """Each link in copy, made of folder with its links kept, that leads
    back into folder made to lead to the copy's own file, by a relative
    path. A link written with the folder's whole path, or one that goes
    out of the folder and in again (../book/figures), leads to the
    original from the copy, or nowhere: what's then written into the copy
    was written into the book's own file, or, where the sandbox keeps
    that from being written, ended the run. One that leads elsewhere is
    left as it is: outside_links has refused it, or it was asked for."""
    top, own = os.path.realpath(folder), os.path.realpath(copy)
    for here, dirs, names in os.walk(own):
        for name in names + dirs:
            path = os.path.join(here, name)
            if not os.path.islink(path):
                continue
            real = os.path.realpath(os.path.join(top, os.path.relpath(path, own)))
            if real != top and not real.startswith(top.rstrip(os.sep) + os.sep):
                continue
            wanted = os.path.normpath(os.path.join(own, os.path.relpath(real, top)))
            if os.path.realpath(path) != wanted:
                os.unlink(path)
                os.symlink(os.path.relpath(wanted, here), path)


def clean_output(folder, nothing="Nothing was converted."):
    """Empty the project's output/ for --clean, all but its marker and
    the lock this run holds, and say how many things were in it. Only an
    output/ a run made, with the marker, after claim_output and lock: one
    that's a link, or holds files without the marker, is refused there,
    and here too, so nothing in it is deleted. Nothing is followed through
    a link: a link inside output/ is deleted, not what it points to."""
    project = of(folder)
    if not isinstance(project, Tree):
        raise Refused(f"--clean empties a project's output/, and {os.path.abspath(folder)} "
                      f"isn't laid out as one. {nothing}")
    output = project.top("output")
    if os.path.islink(output) or not os.path.isdir(output) \
            or not os.path.isfile(os.path.join(output, MARKER)) \
            or os.path.islink(os.path.join(output, MARKER)):
        raise Refused(f"--clean empties only an output/ a run made, which has {MARKER}, "
                      f"and {os.path.abspath(output)} is a link or has none. {nothing}")
    emptied = 0
    for entry in sorted(os.listdir(output)):
        path = os.path.join(output, entry)
        if entry == MARKER:
            continue
        if entry == "work" and os.path.isdir(path) and not os.path.islink(path):
            for inner in sorted(os.listdir(path)):
                if inner != "lock":
                    _delete(os.path.join(path, inner))
                    emptied += 1
            continue
        _delete(path)
        emptied += 1
    return emptied


# -- temporary files ---------------------------------------------------------
#
# Every temporary folder and file a script makes is made here, with
# tempfile's own names and arguments, so that where they go is decided in
# one place.

# The temporary folder TMPDIR named before use_tmp named the run's own.
PERSON_TMPDIR = "TEXTBOOKIMPROVER_PERSON_TMPDIR"


def shared_temporary_folders():
    """The temporary folders other programs and the machine's other users
    write in: the one TMPDIR named before a run named its own, /tmp, and
    /var/tmp, by their real paths, those there. The sandbox shows none,
    nor a folder holding one, where what another program left could be
    read."""
    named = os.environ.get(PERSON_TMPDIR, os.environ.get("TMPDIR", ""))
    found = []
    for folder in ([named] if named and os.path.isabs(named) else []) + ["/tmp", "/var/tmp"]:
        real = os.path.realpath(folder)
        if os.path.isdir(real) and real not in found:
            found.append(real)
    return found


def use_tmp(folder, empty=True):
    """Keep this run's temporary files in the project, in
    output/work/tmp/: emptied when a run starts (not for a run of
    one part that a project's run started, which shares its folder), and
    named to this process and every program it starts as the temporary
    folder (TMPDIR). What an interrupted run leaves is then inside the
    project, where the next run clears it, and nothing of a book's is
    written to a folder other users of the machine share. The marker and
    the lock come first: the folder is emptied only in an output/ a run
    made, by the one run that holds it. Nothing in a folder that isn't a
    project."""
    project = of(folder)
    if not isinstance(project, Tree):
        return None
    path = os.path.abspath(project.top("output", "work", "tmp"))
    if os.path.islink(path) or (os.path.lexists(path) and not os.path.isdir(path)):
        raise Refused(f"{path} is a link or a file, where a run keeps its temporary files. "
                      "Move it away and run this again.")
    if empty and os.path.isdir(path):
        shutil.rmtree(path)           # never through a link: rmtree follows none
    os.makedirs(path, exist_ok=True)
    # The person's own, before the first run of a project's set it, for
    # the sandbox to keep out (shared_temporary_folders).
    if PERSON_TMPDIR not in os.environ:
        os.environ[PERSON_TMPDIR] = os.environ.get("TMPDIR", "")
    os.environ["TMPDIR"] = path
    tempfile.tempdir = None           # asked again, now that TMPDIR is set
    return path


def mkdtemp(suffix=None, prefix=None, dir=None):
    return tempfile.mkdtemp(suffix=suffix, prefix=prefix, dir=dir)


def mkstemp(suffix=None, prefix=None, dir=None, text=False):
    return tempfile.mkstemp(suffix=suffix, prefix=prefix, dir=dir, text=text)


def as_written(path):
    """path, a file mkstemp made, given the mode a file written plainly
    would have: what the umask allows of 0o666. mkstemp's is the owner's
    alone (0o600), which an output moved into place would keep, where a
    copy or a target is for handing on."""
    mask = os.umask(0o022)
    os.umask(mask)
    os.chmod(path, 0o666 & ~mask)


def TemporaryDirectory(*args, **kwargs):
    return tempfile.TemporaryDirectory(*args, **kwargs)


def NamedTemporaryFile(*args, **kwargs):
    return tempfile.NamedTemporaryFile(*args, **kwargs)


def SpooledTemporaryFile(*args, **kwargs):
    return tempfile.SpooledTemporaryFile(*args, **kwargs)

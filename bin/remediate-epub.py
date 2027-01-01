#!/usr/bin/env python3
"""
remediate-epub.py -- give an EPUB back remediated, in one step.

    python3 remediate-epub.py book.epub
    python3 remediate-epub.py book.epub --form rebuilt

The EPUB is unpacked into a project of its own (unpack-epub.py), and built
again from it (convert.py):

  - as a copy, the default (a target with format: source): the publisher's
    own EPUB, its pages, styles, fonts, and narration as they were, with
    what's been decided about its pictures, tables, and links written into
    it, and what a reading system needs to be told that the book already
    says: each page's language and title, and in the package document what
    can be counted of its accessibility;
  - rebuilt (a target with format: epub3): the book's text, pictures, and
    formulas in TextbookImprover's own markup and styles, the publisher's
    left behind.

Nothing is decided for you. What the book leaves to decide, a picture with
no description or a table whose headers were guessed, is said at the end,
with where to write the answers (docs/sidecars.md). Write them and run this
again on the same EPUB: its project is found by the file's digest, and by
that of a copy made here before, so the remediated EPUB goes on from the
original it was made from, with everything decided so far.

The projects are kept in --projects, ~/epub-projects unless it says
otherwise, a folder for each EPUB, named after the book. Each is an ordinary
project (docs/layout.md), whose settings are yours to edit.

--front-end is for a program that puts the questions to a person itself, as
the Calibre plug-in does: it takes the EPUB and the person's answers on
standard input, and gives the remediated EPUB, and what's left to decide,
on standard output (lib/frontend.py, docs/calibre.md).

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
import base64
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from urllib.parse import unquote, unquote_to_bytes

BIN = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(BIN, "..", "lib"))
try:
    import filekinds
    import frontend
    import isbnranges
    import limits
    import projectpaths
    import tiversion
except ImportError:
    sys.exit("Cannot find the library. It should be in a lib/ directory beside bin/.")

PROJECTS = "~/epub-projects"
RECORD = "remediate-epub.json"      # at a project's top: which EPUB it's of, and those it made
PART = "book"
# Each form's target: its name, its format, and the settings that make it.
FORMS = {"copy": ("copy", "source"), "rebuilt": ("epub", "epub3")}
SETTINGS = """\
# Written by remediate-epub.py; yours to edit.
defaults:
  media:
    fix_names: true
targets:
  {name}:
    format: {format}
"""
COVER = """\
    cover:
      image: {}
"""
# The line of project.yaml that has a run leave what pictures' files say of the
# people who made them, and how it's known for this program's own.
KEEPING = "{}strip_metadata: report        # by remediate-epub.py\n"
KEPT = re.compile(r"(?m)^ +strip_metadata: report +# by remediate-epub\.py\n")
FINDINGS = ROWS = 1000      # of each check, and of what changed, the most told a front end
# An SVG drawn for a front end: in how many pixels each way at most, and how
# long one may take; and how long all of a book's may, and how many bytes.
DRAWN, DRAWING, DRAWINGS, LARGEST_DRAWN = (1120, 520), 10, 60, 24 * 2 ** 20
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


class Failed(Exception):
    """Why there's no EPUB to give back, in words for a person. told: a
    program that was run said them already, as it failed."""

    def __init__(self, why, told=False):
        super().__init__(why)
        self.told = told


def digest_of(path):
    found = hashlib.sha256()
    with open(path, "rb") as fh:
        for piece in iter(lambda: fh.read(2 ** 20), b""):
            found.update(piece)
    return found.hexdigest()


# --------------------------------------------------------------------------
# an EPUB's project
# --------------------------------------------------------------------------

def record_of(folder):
    """What a project's record says: {"from": the digest of the EPUB it was
    unpacked from, "made": [those of the EPUBs made from it]}, or None."""
    try:
        with open(os.path.join(folder, RECORD), encoding="utf-8") as fh:
            record = json.loads(fh.read(2 ** 20))
        made = [one for one in record["made"] if isinstance(one, str) and DIGEST.match(one)]
        return {"from": record["from"], "made": made} if DIGEST.match(record["from"]) else None
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None


def keep_record(folder, record):
    path = os.path.join(folder, RECORD)
    with projectpaths.open_below(folder, path, encoding="utf-8") as fh:
        json.dump(record, fh, indent=1)
        fh.write("\n")


def project_of(projects, digest):
    """The project an EPUB belongs to, by its digest: the one it was
    unpacked into, else one it was made by; or None."""
    found = []
    if os.path.isdir(projects):
        for entry in sorted(os.scandir(projects), key=lambda entry: entry.name):
            record = record_of(entry.path) if entry.is_dir(follow_symlinks=False) else None
            if record and digest in (record["from"], *record["made"]):
                found.append((digest != record["from"], entry.path))
    return min(found)[1] if found else None


def slug(title):
    """A book's title as a file's name: its words, in ASCII's letters and
    figures, or "book" for one that has none of them."""
    letters = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", letters.lower()).strip("-")[:60].strip("-") or "book"


def new_folder(projects, title, digest):
    """A folder made for a new project, named after the book and the start
    of its file's digest: more of the digest where that's taken. Made here,
    so that of two programs at the same EPUB at once, each has its own."""
    os.makedirs(projects, exist_ok=True)
    stem = slug(title)
    for length in range(8, len(digest) + 1, 8):
        folder = os.path.join(projects, f"{stem}-{digest[:length]}")
        try:
            os.mkdir(folder)
        except FileExistsError:
            continue
        return folder
    raise Failed(f"{folder} is there already, and isn't this EPUB's project")


def held_in(address):
    """The bytes of a picture held in its own address (data:), or b""."""
    said, _comma, held = address.partition(",")
    try:
        return base64.b64decode("".join(unquote(held).split()), validate=True) \
            if said.rstrip().lower().endswith(";base64") else unquote_to_bytes(held)
    except ValueError:
        return b""


# --------------------------------------------------------------------------
# the work
# --------------------------------------------------------------------------

class Job:
    """One EPUB, remediated. tell is given each event, as a front end is
    told of it; lifeline is the front end's input, or None."""

    def __init__(self, projects, tell, lifeline=None):
        self.projects, self.tell, self.lifeline = projects, tell, lifeline
        self.folder, self.work, self.checking, self.warned = None, "", False, []

    def run(self, step, program, *arguments, may_fail=False):
        """Run one of TextbookImprover's own programs, each line it says
        told as it's said. One that fails is Failed, with its last lines."""
        self.tell("step", say=step)
        last, self.checking, self.warned = [], False, []

        def heard(line):
            # Not a warning, how it's sandboxed, a rule of =, or where its
            # record is, none of which says why a run failed.
            if line.startswith("WARNING: "):
                if len(self.warned) < 20:
                    self.warned.append(line[len("WARNING: "):])
            elif line.strip("=") and " in a sandbox (" not in line[:40] \
                    and not line.startswith("Build record: "):
                last.append(line)
                del last[:-6]
            # What a run says of a check it finished, and of outputs it had
            # no need to build again, whose last check still stands.
            self.checking = self.checking or line.startswith(("Output check:", "Up to date, "))
            self.tell("said", line=line)
        code = frontend.attend([sys.executable, os.path.join(BIN, program), *arguments], heard,
                               self.lifeline)
        if code and not may_fail:
            # Its last words, and the EPUB by its name, not where it was put.
            words = "\n".join(last or self.warned).replace(self.work + os.sep, "")
            raise Failed(words or f"{program} ended with {code} and said nothing",
                         told=bool(words))
        return code

    def unpack(self, epub, title, digest, sandbox):
        """The EPUB's project, made where there's none."""
        self.folder = project_of(self.projects, digest)
        if self.folder:
            record = record_of(self.folder)
            self.tell("step", say="Going on with the project it has, "
                      + os.path.basename(self.folder)
                      + (", from the EPUB it was made from" if digest != record["from"] else ""))
            return
        folder = new_folder(self.projects, title, digest)
        try:
            self.run("Unpacking the book", "unpack-epub.py", epub, "-o", folder,
                     *([] if sandbox else ["--no-sandbox"]))
            keep_record(folder, {"from": digest, "made": []})
        except BaseException:
            # Made just now, and holding nothing of anyone's.
            shutil.rmtree(folder, ignore_errors=True)
            raise
        self.folder = folder

    def target(self, form):
        """The name of the target that makes the form asked for, the
        project's settings written for it where they're still this
        program's own."""
        import oerconfig
        path = projectpaths.of(self.folder).config_file()
        name, wanted = FORMS[form]
        ours = {one: SETTINGS.format(name=target, format=kind)
                for one, (target, kind) in FORMS.items()}
        cover, page = self.cover()
        if cover:
            ours["rebuilt"] += COVER.format(json.dumps(cover, ensure_ascii=False))
        said = None
        if os.path.lexists(path):
            with open(path, encoding="utf-8") as fh:
                said = fh.read()
        if said is None or said in ours.values():
            if said != ours[form]:
                with projectpaths.open_below(self.folder, path, encoding="utf-8") as fh:
                    fh.write(ours[form])
                if form == "rebuilt" and cover and page:
                    self.leave_out(page)
            return name
        for target, block in oerconfig.declared_targets(path).items():
            if block.get("format") == wanted:
                return target
        raise Failed(f"{path} has been edited, and none of its targets has format: {wanted}, "
                     f"which is what gives this form of the book. Add one, or delete the file "
                     "and it's written again")

    def metadata(self, keep):
        """Have the run take out of each picture what its file says of the
        people who made it, which it does unless it's told otherwise, or
        leave it there: one line of this program's own in project.yaml. A
        line for it that a person wrote stands, and is said."""
        path = projectpaths.of(self.folder).project_file()
        with open(path, encoding="utf-8") as fh:
            was = fh.read()
        new = KEPT.sub("", was)
        theirs = re.search(r"(?m)^ +strip_metadata:[ \t]*([^\s#]*)", new)
        if theirs:
            self.tell("said", line=f"{path} sets strip_metadata itself, to {theirs[1]}, and "
                      "that's what the run goes by.")
        elif keep:
            # Under project:, as far in as what's there.
            block = re.search(r"(?m)^project:[ \t]*(?:#.*)?\n(?=(?:[ \t]*(?:#.*)?\n)*( +)\S)", new)
            if not block:
                raise Failed(f"{path} has been edited, and has no project: block that a line can "
                             "be written in to keep the pictures' metadata. Add "
                             "strip_metadata: report to it")
            new = new[:block.end()] + KEEPING.format(block[1]) + new[block.end():]
        if new != was:
            with projectpaths.open_below(self.folder, path, encoding="utf-8") as fh:
                fh.write(new)

    def fetches_nothing(self):
        """Whether each of the project's targets makes one of the two forms,
        which name a picture or a sound that's on a server as the EPUB did
        and never fetch it, as a PDF a person adds a target for would."""
        import oerconfig
        kinds = {kind for _target, kind in FORMS.values()}
        return all(block.get("format") in kinds for block in oerconfig.declared_targets(
            projectpaths.of(self.folder).config_file()).values())

    def cover(self):
        """(the cover's picture, as cover.image names it, the page that shows
        it alone), as the unpacker's report has them; each None where there's
        none, or the picture is of a kind cover.image doesn't take."""
        import sidecars
        path = projectpaths.of(self.folder).report("unpack-report.csv", PART)
        picture = page = None
        if os.path.isfile(path):
            with sidecars.opened(path) as fh:
                for where, check, detail in (row for row in sidecars.csv_rows(fh)
                                             if len(row) == 3):
                    if check == "cover" and "cover.image: " in detail:
                        picture = f"src/{PART}/{where}"
                    elif check == "cover-page":
                        page = page or os.path.splitext(where)[0]
        return picture, page

    def leave_out(self, page):
        """The book's own cover page taken out of contents, since the rebuilt
        book has one of its own: its line, as the unpacker wrote it."""
        import unpacking
        path = projectpaths.of(self.folder).project_file()
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        # Its title is on the next line, where it has one, and pages under it
        # would be on the ones after: then it's more than a cover, and stays.
        line = re.escape(unpacking.page_name(page))
        new = re.sub(rf"(?m)^    - page: {line}\n(?:      title: .*\n)?"
                     r"(?=    - |(?! ))", "", text, count=1)
        if new != text and re.search(r"(?m)^    - ", new):
            with projectpaths.open_below(self.folder, path, encoding="utf-8") as fh:
                fh.write(new)

    def made(self, target):
        """The EPUB the target wrote."""
        place = projectpaths.of(self.folder).target_place(target)
        found = sorted(name for name in os.listdir(place) if name.endswith(".epub")) \
            if os.path.isdir(place) else []
        if not found:
            raise Failed("\n".join([f"the run wrote no EPUB in {place}", *self.warned]))
        return os.path.join(place, found[0])

    def checked(self, path):
        """A check's findings, for a front end."""
        import findings
        if not os.path.isfile(path):
            return []
        return [{"where": one.where, "check": one.check, "detail": one.detail[:500],
                 "severity": one.severity, "standard": one.standard}
                for one in findings.read_csv(path)][:FINDINGS]

    def rows(self, path):
        """A report's rows, for a front end: what the copy changed."""
        import sidecars
        if not os.path.isfile(path):
            return []
        with sidecars.opened(path) as fh:
            return [[cell[:500] for cell in (row + ["", ""])[:3]]
                    for row in sidecars.csv_rows(fh) if row][1:ROWS + 1]

    def draw(self, pictures):
        """Give each picture a person's asked about that a front end can't show
        from the EPUB it has "drawn", in base64. An SVG is drawn as a PNG. A
        front end that drew a stranger's would do it in its own process, with
        everything of the person's in reach: here rsvg-convert does, in a
        sandbox of its own that sees the picture's folder and has no network,
        and where there's no such sandbox none is drawn. A picture the EPUB
        holds in a page's own markup, or not where its file's name leads from
        the package document, is sent as the run read it."""
        import epubsource
        import sandbox
        package = epubsource.Package(self.original())
        names = set(package.archive.namelist())
        package.archive.close()
        project = projectpaths.of(self.folder)
        sources, made = (os.path.realpath(folder) + os.sep
                         for folder in (project.sources(PART), project.run_dir(PART)))
        program = shutil.which("rsvg-convert")
        if program and sandbox.apart_kind()[0] is None:
            program = None
        until, left = time.monotonic() + DRAWINGS, LARGEST_DRAWN
        for picture in pictures:
            frontend.still_there(self.lifeline)
            if picture["kind"] != "picture":
                continue
            if picture["file"]:
                path = os.path.realpath(project.referenced(picture["file"], part=PART))
                if not path.startswith((sources, made)) or not os.path.isfile(path):
                    continue
                with open(path, "rb") as fh:
                    data = fh.read(filekinds.HEAD)
            else:
                path, data = None, held_in(picture["key"])
            kind = filekinds.media_type(data[:filekinds.HEAD])
            if kind == "image/svg+xml":
                data = self.drawing(program, path, data) \
                    if program and time.monotonic() < until else b""
            elif path:
                if not kind or epubsource.followed(package.root, picture["file"]) in names \
                        or os.path.getsize(path) > left:
                    continue
                with open(path, "rb") as fh:
                    data = fh.read()
            if kind and data and len(data) <= left:
                picture["drawn"] = base64.b64encode(data).decode("ascii")
                left -= len(data)

    @staticmethod
    def drawing(program, path, data):
        """The PNG rsvg-convert makes of the SVG at path, or, with no path, of
        data; or b"" where it makes none."""
        import sandbox
        place = projectpaths.mkdtemp(prefix="remediate-epub-")
        try:
            if path is None:
                path = os.path.join(os.path.realpath(place), "drawing.svg")
                with open(path, "wb") as fh:
                    fh.write(data)
            done = sandbox.apart(
                [program, "-f", "png", "-a", "-w", str(DRAWN[0]), "-h", str(DRAWN[1]),
                 "-o", "drawn.png", path],
                sandbox.apart_shown([os.path.dirname(path), program]), place,
                {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, DRAWING)
            out = os.path.join(place, "drawn.png")
            if done.returncode or os.path.islink(out) or not os.path.isfile(out) \
                    or os.path.getsize(out) > LARGEST_DRAWN:
                return b""
            with open(out, "rb") as fh:
                drawn = fh.read()
            return drawn if filekinds.media_type(drawn) == "image/png" else b""
        except (subprocess.TimeoutExpired, OSError):
            return b""
        finally:
            shutil.rmtree(place, ignore_errors=True)

    def original(self):
        """The EPUB the project was unpacked from."""
        upstream = os.path.join(self.folder, "upstream")
        for name in sorted(os.listdir(upstream)):
            if name.lower().endswith(".epub"):
                return os.path.join(upstream, name)
        raise Failed(f"{upstream} no longer holds the EPUB the project was made from")

    def check_original(self):
        """What the output check finds in the EPUB as it was, once for each
        project, and what a front end is told of it."""
        import findings
        report = projectpaths.of(self.folder).report("upstream-check.csv", PART)
        if not os.path.isfile(report):
            os.makedirs(os.path.dirname(report), exist_ok=True)
            self.run("Checking the book as it was", "check-output.py", "--authored",
                     os.path.dirname(self.original()), "--epub", self.original(),
                     "--report", report, may_fail=True)
            if not os.path.isfile(report):
                findings.write_csv(report, [])      # nothing found, and that's kept too
        return self.checked(report)

    def remediate(self, epub, title, form="copy", answers=None, by="", active_content=None,
                  sandbox=True, check_original=True, keep_metadata=False):
        """Do it all, and return the EPUB made."""
        import decisions
        self.work, digest = os.path.dirname(epub), digest_of(epub)
        self.unpack(epub, title, digest, sandbox)
        target = self.target(form)
        self.metadata(keep_metadata)
        if answers:
            try:
                count = sum(decisions.answer(answers, by, self.folder, PART).values())
            except ValueError as why:
                raise Failed(f"the answers can't be taken: {why}") from None
            self.tell("step", say=f"{count} answer(s) written into {self.folder}/sidecars/{PART}")
        before = self.check_original() if check_original else None
        # The EPUB may be anyone's, and a project's folder is taken for the
        # person's own work. Neither form runs TeX, so this holds only a
        # target with a PDF that a person adds.
        self.run("Remediating the book", "convert.py", "-d", self.folder, "--quiet",
                 "--trust-latex", "onlysafe", *([] if sandbox else ["--no-sandbox"]),
                 *(["--allow-remote-pictures"] if self.fetches_nothing() else []),
                 *(["--active-content", active_content] if active_content else []))
        made = self.made(target)
        record = record_of(self.folder) or {"from": digest_of(self.original()), "made": []}
        new = digest_of(made)
        if new not in record["made"] and new != record["from"]:
            record["made"] = [*record["made"], new][-100:]
            keep_record(self.folder, record)
        reports, rows = projectpaths.of(self.folder), []
        if form == "copy":
            rows = self.rows(reports.report("epub-copy.csv", PART))
            self.tell("changed", rows=rows)
        if before is not None:
            self.tell("checked", before=before, after=self.checked(
                reports.report("output-check.csv", PART)) if self.checking else None)
        asked = decisions.asked(self.folder, PART)
        named = ["/" + where for where, what, _title in rows if what == "cover-named"] \
            if form == "copy" else ["/" + (self.cover()[0] or "")]
        for picture in asked["pictures"]:
            # Named by the book's title already, so nothing's owed to it.
            picture["cover"] = any(where.endswith("/" + picture["file"]) for where in named)
        if self.lifeline is not None:
            self.draw(asked["pictures"])
        self.tell("asked", **asked)
        return made


def plug_in():
    """The version of the Calibre plug-in that goes with this
    TextbookImprover, from its own file, or "" where it isn't here."""
    try:
        with open(os.path.join(BIN, "..", "integrations", "calibre", "__init__.py"),
                  encoding="utf-8") as fh:
            found = re.search(r"^    version = \((\d+), (\d+), (\d+)\)$", fh.read(), re.M)
    except (OSError, UnicodeDecodeError):
        return ""
    return ".".join(found.groups()) if found else ""


def setup():
    """What a front end's set-up needs told: what's here, and what isn't."""
    import outputcheck
    import pandocversion
    import sandbox
    problems = []
    pandoc = pandocversion.version()
    if not pandoc:
        problems.append("Pandoc isn't on this user's path. Version 3.9 or later is needed.")
    elif pandoc < (3, 9):
        problems.append(f"Pandoc {'.'.join(map(str, pandoc))} is too old: 3.9 or later is "
                        "needed.")
    if importlib.util.find_spec("yaml") is None:
        problems.append(f"PyYAML isn't installed for {sys.executable}.")
    kind, why = sandbox.available()
    if kind is None:
        problems.append(f"There's no sandbox: {why}, and this system has no Landlock. A book "
                        "is converted only where you choose to go without one.")
    return {"version": tiversion.VERSION, "python": ".".join(map(str, sys.version_info[:3])),
            "pandoc": ".".join(map(str, pandoc)), "sandbox": kind or "", "plug_in": plug_in(),
            "epubcheck": bool(outputcheck.find_validator("epubcheck")), "problems": problems}


# --------------------------------------------------------------------------
# a front end
# --------------------------------------------------------------------------

def _chosen(request, name, choices, default):
    value = request.get(name, default)
    if value not in choices:
        raise frontend.Refused(f"{name} is {value!r}, which isn't one of "
                               + ", ".join(repr(one) for one in choices))
    return value


def _words(request, name, longest):
    value = request.get(name, "")
    if not isinstance(value, str) or len(value) > longest:
        raise frontend.Refused(f"{name} isn't text, or is longer than {longest} characters")
    return value


def answer_front_end(projects, incoming, tell):
    """Take one request, and answer it. Returns the program's exit code."""
    work = None
    try:
        # Said before anything's read, so the front end knows it has come
        # through to this program, and not to a shell still starting up,
        # whose own files could read what's meant for it.
        tell("ready", version=tiversion.VERSION)
        request = incoming.request()
        if _chosen(request, "do", ("hello", "remediate"), None) == "hello":
            tell("setup", projects=projects, **setup())
            tell("done")
            return 0
        title, by = _words(request, "title", 1000), _words(request, "by", 200)
        form = _chosen(request, "form", tuple(FORMS), "copy")
        active = _chosen(request, "active_content", ("allow", "strip", "refuse"), "allow")
        sandboxed = _chosen(request, "sandbox", (True, False), True)
        keep = _chosen(request, "metadata", ("strip", "keep"), "strip") == "keep"
        answers = request.get("answers") or {}
        if not isinstance(answers, dict) or not all(
                isinstance(entries, list) and all(isinstance(one, dict) for one in entries)
                for entries in answers.values()):
            raise frontend.Refused("the answers aren't in the form a front end gives them")
        work = projectpaths.mkdtemp(prefix="remediate-epub-")
        epub = os.path.join(work, slug(title) + ".epub")
        incoming.file(request, epub)
        job = Job(projects, tell, incoming.descriptor)
        made = job.remediate(epub, title, form, answers, by, active, sandboxed,
                             keep_metadata=keep)
        tell.file("book", made)
        tell("done", project=job.folder)
        return 0
    except frontend.Stopped:
        return 130
    except (frontend.Refused, Failed, SystemExit, OSError) as why:
        # SystemExit: how a library function ends a program that's run by
        # hand, with a line for the person (projectpaths.Refused).
        tell("failed", why=str(why))
        return 1
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------
# by hand
# --------------------------------------------------------------------------

def said_by_hand(event, **said):
    """An event, for a person at a terminal."""
    if event == "step":
        print(f"== {said['say']}", flush=True)
    elif event == "said":
        print(said["line"], flush=True)
    elif event == "checked":
        if said["after"] is None:
            print("The output check of the book as it is now didn't finish.")
            return
        errors = [sum(one["severity"] == "error" for one in found)
                  for found in (said["before"], said["after"])]
        print(f"The output check found {len(said['before'])} thing(s) in the book as it was, "
              f"{errors[0]} of them errors, and {len(said['after'])} in it now, {errors[1]} of "
              "them errors.")
    elif event == "asked":
        count = {kind: sum(not one.get("cover") for one in said[kind]) + said["more"].get(kind, 0)
                 for kind in ("pictures", "tables", "links")}
        if any(count.values()):
            print("Left to decide: " + ", ".join(
                f"{n} {kind[:-1]}(s)" for kind, n in count.items() if n) + ".")


def by_hand(args):
    epub = os.path.abspath(args.epub)
    why = filekinds.special(epub) if os.path.exists(epub) else "there's no such file"
    if why:
        sys.exit(f"{args.epub} can't be read as an EPUB: {why}. Nothing was unpacked.")
    projects = os.path.abspath(os.path.expanduser(args.projects))
    job = Job(projects, said_by_hand)
    try:
        made = job.remediate(epub, os.path.splitext(os.path.basename(epub))[0], args.form,
                             active_content=args.active_content, sandbox=not args.no_sandbox,
                             keep_metadata=args.keep_metadata)
    except Failed as why:
        # Its first line: a warning after it was shown as it was heard.
        sys.exit(f"{args.epub} isn't remediated"
                 + ("." if why.told else f": {str(why).splitlines()[0]}."))
    reports = projectpaths.of(job.folder).report("", PART)
    print(f"The remediated EPUB is {made}. What's left to decide is in {reports}, and the "
          f"answers go into {os.path.join(job.folder, 'sidecars', PART)}/.")
    if args.output:
        shutil.copyfile(made, args.output)
        print(f"It's at {args.output} too.")
    return 0


def main():
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Unpack an EPUB, remediate it, and give it back: a copy of the publisher's "
                    "own with what's been decided about it written in, or the book rebuilt.")
    parser.add_argument("epub", nargs="?", help="the EPUB to remediate")
    parser.add_argument("-o", "--output", metavar="FILE",
                        help="write the remediated EPUB here too; it's always kept in its "
                             "project")
    parser.add_argument("--form", choices=tuple(FORMS), default="copy",
                        help="copy, the default: the publisher's own EPUB with what's decided "
                             "written into it; rebuilt: the book in TextbookImprover's markup "
                             "and styles")
    parser.add_argument("--projects", metavar="FOLDER", default=PROJECTS,
                        help="where each EPUB's project is kept (default: %(default)s)")
    parser.add_argument("--active-content", choices=("allow", "strip", "refuse"),
                        help="what's done with a script and anything else in the book that can "
                             "run in a reader, as convert.py takes it (default: allow)")
    parser.add_argument("--keep-metadata", action="store_true",
                        help="leave in each picture, video, and sound what its file says of the "
                             "people who made it, such as where a photo was taken; otherwise "
                             "it's taken out, as from every output")
    parser.add_argument("--no-sandbox", action="store_true",
                        help="convert without the sandbox, as convert.py takes it; only for a "
                             "book you trust")
    parser.add_argument("--front-end", action="store_true",
                        help="take one request on standard input and answer it on standard "
                             "output, for a program such as the Calibre plug-in "
                             "(docs/calibre.md)")
    args = parser.parse_args()
    # What this reads itself, a run's reports and the pages it read, is made
    # of the book's words, so it's held to what a run's programs are.
    limits.Limits.given().apply(count_processes=False)
    # A book's ISBN isn't a reason to ask its agency's site where the hyphens
    # go: nothing this does is to reach the network.
    os.environ.setdefault(isbnranges.VARIABLE, "off")
    if args.front_end:
        if args.epub:
            parser.error("--front-end takes the EPUB on standard input, not as an argument")
        tell = frontend.Outgoing(frontend.own_output())
        try:
            return answer_front_end(os.path.abspath(os.path.expanduser(args.projects)),
                                    frontend.Incoming(0), tell)
        except frontend.Stopped:        # nobody's listening any more
            return 130
    if not args.epub:
        parser.error("name an EPUB")
    return by_hand(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

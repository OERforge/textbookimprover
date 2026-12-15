"""
decksave.py -- decks in other formats saved as PowerPoint, through
LibreOffice, for a slides run to read.

A slides run reads PowerPoint decks (.pptx). An OpenDocument presentation
(.odp), which LibreOffice Impress saves and Google Slides exports, and a
PowerPoint 97-2003 deck (.ppt) are saved as PowerPoint by LibreOffice
into the part's work folder (output/work/parts/<part>/), and the
original is left as it is: a run doesn't write among the sources, which
the sandbox shows it read-only (sandbox.py). The PowerPoint file is
what the run reads in the original's place and what the sidecars' rows
name, by its own name (talk.pptx for talk.odp). It's kept, with the
original's SHA-256 in saved-decks.json beside it, and a later run reads
it without saving the original again, unless the original has changed
since, which has it saved anew: a person corrects the original, or the
sidecars, and not the PowerPoint file, which is the run's. A deck whose
PowerPoint file is beside it among the sources already (Google Slides'
other export, or one an earlier version saved there) isn't read, and
the run says so, warning when the original is the newer of the two.

LibreOffice is found as LIBREOFFICE names it, a path or a command on the
path, or as soffice or libreoffice on the path. Each deck is saved with
a profile of its own, so a LibreOffice the person has open doesn't take
the request and do nothing, and into a folder of its own, so a failed
save leaves nothing beside the deck; both are removed after, and a save
that takes too long has LibreOffice's whole process group stopped, since
soffice is a script that starts the program it waits for. A file that
isn't a deck of its kind (an empty one, or an ODP saved with a password)
is said to be before LibreOffice sees it, which would otherwise save an
empty file as a blank deck.

What the save loses, measured with LibreOffice 24.2: an embedded object
has no picture in its PowerPoint file, a PowerPoint 97-2003 deck's
equations (Equation Editor 3.0 and MathType objects, in one real deck)
and an ODP's embedded spreadsheet alike, so the reader leaves it out and
says so, where PowerPoint's own Save As keeps a .ppt's pictures. From the
real ODP decks measured, eight of Google Slides' exports and three of
LibreOffice Impress's, the slides, titles, text, lists, tables, pictures,
links, notes and their links, and hidden slides came through as the ODP
had them, a picture's alt text (svg:desc) as its description, a picture
marked decorative still marked, and the title slide as a title beside a
subtitle, which the reader takes as the title slide when it holds
nothing else (pptxsource.py). Of Google Slides' two exports, its
PowerPoint file serves better: it gives the text its language, which
LibreOffice's save of the ODP export didn't, its titles aren't bold,
where the ODP export makes most of them bold, and its title slide is
PowerPoint's own.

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

import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import zipfile
from xml.etree import ElementTree
import bags
import projectpaths

# What each format is, in a message, by its extension.
FORMATS = {".odp": "an OpenDocument presentation", ".ppt": "a PowerPoint 97-2003 deck"}
EXTENSIONS = tuple(FORMATS)
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
# An OLE compound file's first bytes, which a PowerPoint 97-2003 deck has.
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ODP_TYPE = b"application/vnd.oasis.opendocument.presentation"
# How long one deck may take: LibreOffice saved each of 13 real decks,
# up to 9 MB, in about two seconds.
TIMEOUT = 300
# What LibreOffice says whether it saves a deck or not: its warning that it
# found no Java, which a save doesn't need.
NOT_WHY = re.compile(r"javaldx|java may not function", re.I)
# What each deck saved as PowerPoint was saved from, in the part's work
# folder: {its PowerPoint name: {"from": the deck, "sha256": its digest}}.
RECORD = "saved-decks.json"


class SaveError(Exception):
    """A deck LibreOffice didn't save as PowerPoint, and why."""


def other_decks(base):
    """The decks at the top of a folder that a run saves as PowerPoint
    first, in name order: all but the lock files PowerPoint keeps beside
    a deck it has open (~$NAME). LibreOffice's (.~lock.NAME#) end in #."""
    return [name for name in sorted(os.listdir(projectpaths.of(base).sources()))
            if name.lower().endswith(EXTENSIONS) and not name.startswith("~$")
            and os.path.isfile(projectpaths.of(base).source(name))]


def powerpoint_name(name):
    """The name a deck's PowerPoint file has: its own, as .pptx."""
    return os.path.splitext(name)[0] + ".pptx"


def saved_path(base, target):
    """Where a deck saved as PowerPoint is kept: the part's work folder,
    under its PowerPoint name."""
    return os.path.join(projectpaths.of(base).run_dir(), target)


def digest(path):
    """A file's SHA-256, in hex."""
    found = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            found.update(block)
    return found.hexdigest()


def record(base):
    """What the decks kept in the work folder were saved from (RECORD);
    empty when there's no record, or none that can be read."""
    try:
        with open(os.path.join(projectpaths.of(base).run_dir(), RECORD),
                  encoding="utf-8") as fh:
            found = json.load(fh)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def remember(base, name, target):
    """That the deck kept as target was saved from name as it is now."""
    found = record(base)
    found[target] = {"from": name, "sha256": digest(projectpaths.of(base).source(name))}
    path = os.path.join(projectpaths.of(base).run_dir(), RECORD)
    with open(path + ".new", "w", encoding="utf-8") as fh:
        json.dump(found, fh, indent=1, sort_keys=True)
    os.replace(path + ".new", path)


def current(base, name, target, known=None):
    """Whether the work folder keeps a PowerPoint file saved from the deck
    name as it is now."""
    entry = (record(base) if known is None else known).get(target)
    if not isinstance(entry, dict) or entry.get("from") != name \
            or not os.path.isfile(saved_path(base, target)):
        return False
    try:
        return entry.get("sha256") == digest(projectpaths.of(base).source(name))
    except OSError:
        return False


class Plan:
    """What a run does with each deck in another format, each list in name
    order: to_save, (deck, the name its PowerPoint file will have), again
    naming those of them saved before from what the deck was then; saved,
    (deck, its PowerPoint file in the work folder, saved from the deck as
    it is now, which is read without saving it again); in_place, (deck, its PowerPoint file beside it already, as the folder
    spells it); looks, (deck, the decks' reference document its PowerPoint
    name is); blocked, (deck, something at its PowerPoint name that isn't
    a file, a folder or a link to nothing); clashes, {name: decks} that
    would each be saved under one name (talk.odp and talk.ppt), which none
    is."""

    def __init__(self):
        self.to_save, self.saved, self.in_place, self.looks, self.blocked = [], [], [], [], []
        self.again, self.clashes = set(), {}


def plan(base, looks=()):
    """The Plan for a folder's decks in other formats. looks: the paths
    of the decks' reference documents (slides.reference_doc), which aren't
    decks, so an original whose PowerPoint name is one isn't read."""
    here = {name.lower(): name for name in os.listdir(projectpaths.of(base).sources())}
    looks = {os.path.normcase(os.path.abspath(path)) for path in looks}
    known = record(base)
    result = Plan()
    wanted = {}
    for name in other_decks(base):
        target = powerpoint_name(name)
        existing = here.get(target.lower())
        if existing is None:
            wanted.setdefault(target.lower(), []).append((name, target))
            continue
        path = projectpaths.of(base).source(existing)
        if os.path.normcase(os.path.abspath(path)) in looks:
            result.looks.append((name, existing))
        elif os.path.isfile(path):
            result.in_place.append((name, existing))
        else:
            result.blocked.append((name, existing))
    for pairs in wanted.values():
        if len(pairs) == 1:
            name, target = pairs[0]
            if current(base, name, target, known):
                result.saved.append((name, target))
            else:
                result.to_save.append((name, target))
                if os.path.lexists(saved_path(base, target)):
                    result.again.add(name)
    result.saved.sort()
    result.to_save.sort()
    result.clashes = {pairs[0][1]: [name for name, _ in pairs]
                      for pairs in wanted.values() if len(pairs) > 1}
    return result


def libreoffice():
    """The program to run, as a list, or None: what LIBREOFFICE names, a
    path or a command on the path, which wins; else soffice or
    libreoffice on the path."""
    named = os.environ.get("LIBREOFFICE", "").strip()
    if named:
        if os.sep not in named:
            found = shutil.which(named)
            return [found] if found else None
        return [named] if os.path.isfile(named) and os.access(named, os.X_OK) else None
    found = shutil.which("soffice") or shutil.which("libreoffice")
    return [found] if found else None


def _package(path):
    """(its mimetype, its manifest, whether it's a PowerPoint file) for a
    zip; None for a file that isn't one, or can't be read."""
    if not zipfile.is_zipfile(path):
        return None
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            kind = bags.read_member(archive, "mimetype").strip() if "mimetype" in names else b""
            manifest = (bags.read_member(archive, "META-INF/manifest.xml")
                        if "META-INF/manifest.xml" in names else b"")
            powerpoint = "ppt/presentation.xml" in names
    except (OSError, zipfile.BadZipFile, KeyError):
        return None
    return kind, manifest, powerpoint


def problem(path):
    """Why the file at path isn't a deck LibreOffice can save, in words a
    person can act on, or None: an empty file, an ODP that isn't one or is
    saved with a password, or a .ppt that isn't PowerPoint 97-2003's; one
    that's another kind of deck says so, with the name that reads it."""
    with open(path, "rb") as fh:
        head = fh.read(8)
    if not head:
        return "the file is empty"
    package = _package(path)
    other = ""
    if package and package[2]:
        other = " (it's a PowerPoint file: renamed .pptx, it can be read)"
    elif package and package[0] == ODP_TYPE:
        other = " (it's an OpenDocument presentation: renamed .odp, it can be read)"
    if path.lower().endswith(".odp"):
        if package is None:
            why = "it isn't an OpenDocument presentation (an .odp is a zip, and this isn't one)"
            if head == OLE:
                why += "; it may be a PowerPoint 97-2003 deck: renamed .ppt, it can be read"
            return why
        if package[0] != ODP_TYPE:
            return "it isn't an OpenDocument presentation" + other
        if b"encryption-data" in package[1]:
            return ("it's saved with a password; saved again from LibreOffice Impress without "
                    "one, it can be read")
        return None
    if head != OLE:
        return "it isn't a PowerPoint 97-2003 deck" + other
    return None


# A fresh profile's settings, written before LibreOffice first reads it:
# no macro of a deck's run, whatever a deck says (macro security at its
# highest, Very High, which runs only macros in a trusted place, of which
# there are none, and macros turned off besides).
PROFILE_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" \
xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting">\
<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting">\
<prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
</oor:items>
"""


def seed_profile(profile):
    """Write PROFILE_SETTINGS into the fresh LibreOffice profile at profile."""
    user = os.path.join(profile, "user")
    os.makedirs(user, exist_ok=True)
    with open(os.path.join(user, "registrymodifications.xcu"), "w", encoding="utf-8") as fh:
        fh.write(PROFILE_SETTINGS)


def save(program, path, target):
    """Save the deck at path as the PowerPoint file target, through
    LibreOffice, or raise SaveError saying why it couldn't be."""
    with projectpaths.TemporaryDirectory(prefix="decksave-") as work:
        profile = os.path.join(work, "profile")
        out = os.path.join(work, "out")
        os.makedirs(out)
        seed_profile(profile)
        command = program + ["--headless", "--norestore", "--nologo", "--nolockcheck",
                             "-env:UserInstallation=" + pathlib.Path(profile).as_uri(),
                             "--convert-to", "pptx", "--outdir", out, os.path.abspath(path)]
        try:
            # A session of its own, so that a save that takes too long stops
            # the program soffice starts as well as soffice.
            run = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   stdin=subprocess.DEVNULL, text=True, start_new_session=True)
        except OSError as exc:
            raise SaveError(f"LibreOffice couldn't be run ({exc})")
        try:
            stdout, stderr = run.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(run.pid, signal.SIGKILL)
            except OSError:
                pass
            run.communicate()
            raise SaveError(f"LibreOffice took more than {TIMEOUT} seconds")
        written = os.path.join(out, powerpoint_name(os.path.basename(path)))
        if not os.path.isfile(written) or not zipfile.is_zipfile(written):
            said = [line.strip() for line in (stderr + "\n" + stdout).splitlines()
                    if line.strip()]
            # LibreOffice warns of Java on most machines, saves or not
            # ("failed to launch javaldx"), so what it said besides is
            # what says why, up to three lines of it.
            told = [line for line in said if not NOT_WHY.search(line)]
            why = ([f"exit status {run.returncode}"] if run.returncode else []) \
                + (told or said)[:3]
            hint = ("; a deck saved with a password can't be, and LibreOffice needs its Impress "
                    "(libreoffice-impress) for any" if any("could not be loaded" in line
                                                           for line in said) else "")
            raise SaveError("LibreOffice wrote no PowerPoint file"
                            + (" (" + "; ".join(why) + hint + ")" if why else ""))
        # Into the work folder in one step: a copy beside its place, then
        # renamed over what an earlier run saved there.
        if os.path.isdir(target) and not os.path.islink(target):
            raise SaveError(f"{os.path.basename(target)} is a folder in the work folder "
                            f"({os.path.dirname(target)}), where it's saved")
        shutil.copyfile(written, target + ".new")
        os.replace(target + ".new", target)


def objects_without_pictures(path):
    """How many embedded objects (p:oleObj) a PowerPoint file's slides hold
    with no picture of them, as LibreOffice saves any deck's: what the
    reader leaves out. An object in an mc:Choice is PowerPoint's, whose
    mc:Fallback has the picture."""
    count = 0
    with zipfile.ZipFile(path) as archive:
        for part in archive.namelist():
            if not re.fullmatch(r"ppt/slides/slide\d+\.xml", part):
                continue
            root = ElementTree.fromstring(bags.read_member(archive, part))
            choices = {id(el) for choice in root.iter(MC + "Choice") for el in choice.iter()}
            count += sum(1 for obj in root.iter(P + "oleObj")
                         if id(obj) not in choices and obj.find(P + "pic") is None)
    return count

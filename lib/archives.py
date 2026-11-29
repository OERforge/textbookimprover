"""
archives -- packing a project into a project archive, and checking and
extracting one, or any bag or crate. Python and PyYAML alone: no
Pandoc, TeX, or Java. bin/pack-project.py and bin/unpack-project.py are
its command lines.

    import archives
    packed = archives.pack(root)                 # output/archives/<name>-<version>.tiproj
    checked = archives.check(folder)             # a bag or crate unpacked, or a folder
    archives.extract(path, dest)                 # a working folder, or the bag whole

A PROJECT ARCHIVE

A zip holding one BagIt bag (lib/bags.py), named after the project's
folder and its version, whose data/ folder is the project less output/
and originals/: its settings, sidecars, and sources, the files its
settings name, its files parts, and the files project.include names,
every file at its path, with TextbookImprover's manifest (ti-archive.yaml,
lib/projectarchive.py) and the crate's description (ro-crate-metadata.json,
lib/crate.py) at its top. Packing leaves a copy of the manifest at the
project's top, which later runs compare the folder with.

WHAT PACKING REFUSES

  - the default identifier, book, and a project with no version: an
    archive names one release;
  - inputs changed under the identifier and version a manifest at the
    project's top records, which is that release's: a new version is
    the way on, as convert.py's --new-version proposes;
  - a link that leads to anything but a file inside the project, since
    an archive holds no links;
  - a name Windows can't hold (a character of <>:"|?* or a control
    character, a trailing dot or space, CON and the other reserved
    names), and two names that differ only in case or in Unicode
    normalization, which a folder on Windows or a Mac can't hold both of;
  - a path project.include names that isn't there;
  - a part whose upstream file isn't packed and whose folder is empty,
    which nothing could build;
  - a project, or every part, whose license isn't open, and one whose
    license isn't given, unless --include-restricted: it's then the
    author's own copy, not one to share. A part whose license, or a
    page's, is given and isn't open is left out of an archive packed to
    share, and packing names it.

WHERE IT WRITES

output/archives/<folder>-<version>.tiproj, or the path given, outside
the project or in its output/; a name with no extension is given
.tiproj, and one with another is warned of. It replaces only a project
archive there, never another file, a folder, or a link, and writes
through a new file beside it, so nothing half written is left.

WHAT IT RECORDS AND DOESN'T HOLD

A part's upstream file (upstream/) is recorded in the manifest by its
path, size, and hash, with held: "no", and its bytes are packed only with
--with-upstream; the part's folder, src/<part>/, is packed whole either
way, so the archive builds as it is. The release's day, project.published
where it's set, else the day the version was first packed (kept in the
manifest; SOURCE_DATE_EPOCH's day where it's set), dates the crate,
bag-info.txt's Bagging-Date, and the zip's members, each at midnight UTC,
so the same release packed again, on any day, makes the same bytes.

THE BUILD RECORD

Packed after a build of the inputs the archive holds that ended well,
the archive holds the build's record, ti-build.yaml, beside its
manifest, as a copy made to travel (buildrecord.shareable): a path from
the project's folder or from ~/, --sandbox-read's folders counted, not
named. A record of other inputs (an earlier build's, or the whole
project's where a part is left out) or of a run that failed is left out,
and a note says why. A build in which LaTeX read outside the project
(--allow-read) stops packing, since the archive can't hold what it read;
one whose pages the outline --toc read placed is packed only with --toc
naming that outline, packed as ti-outline.pdf or ti-outline.epub, its
hash the record's, unless the outline is among the project's files; and
one whose pages --include-all-html placed only with --include-all-html
(settled decisions 28, 33, and 50).

CHECKING AND EXTRACTING

check() takes a folder an archive was unpacked into (bags.unpack) or a
bag kept as one: the bag, as RFC 8493 has it; TextbookImprover's
manifest where data/ has one, each file it says the archive holds there
with the hash it gives, nothing in data/ it doesn't list, and nothing
packing never writes there (a name starting with a dot, which a program
run in the folder may take for its own settings, or output/ or
originals/); its build record, where it has one, of the inputs its
manifest gives, and its outline the one the record's build read; and the
crate, where there is one, or a crate without a bag, at the folder's top
or one folder down. extract() makes a working folder of a project
archive, its data/ folder, and of any other bag the bag whole, refusing
a destination that exists and isn't empty, and writes nothing where the
check finds a problem. Another bag's dot names are warned of.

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

import calendar
import collections
import datetime
import hashlib
import os
import re
import shutil
import unicodedata
import zipfile

import bags
import buildrecord
import crate
import inputs
import licenses
import names
import oerconfig
import projectarchive
import projectpaths

SUFFIX = ".tiproj"
OUTLINE = "ti-outline"
OUTLINE_NAMES = (OUTLINE + ".pdf", OUTLINE + ".epub")
OWN = (projectarchive.NAME, crate.NAME, buildrecord.NAME) + OUTLINE_NAMES
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{n}{i}" for n in ("COM", "LPT")
                                                    for i in range(1, 10)}
NOT_ON_WINDOWS = re.compile(r'[<>:"|?*\\\x00-\x1f\x7f]')
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# How many names a stop's message gives.
NAMED = 5


class Stop(Exception):
    """Packing, checking, or extracting stopped: the message says why
    and what to do."""


Packed = collections.namedtuple(
    "Packed", "path files size left_out unheld notes manifest warnings")
Checked = collections.namedtuple(
    "Checked", "kind root problems incomplete warnings manifest unheld")


def _listed(paths):
    shown = [projectarchive.shown(p) for p in paths]
    return ", ".join(shown[:NAMED]) + (f", and {len(shown) - NAMED} more"
                                       if len(shown) > NAMED else "")


def portable_problems(paths):
    """Why the paths can't all be written on Windows and a Mac: a name
    Windows can't hold, and two paths the same but for case or Unicode
    normalization. A message for each."""
    problems, seen = [], {}
    for path in paths:
        for name in path.split("/"):
            stem = name.split(".", 1)[0].upper()
            if NOT_ON_WINDOWS.search(name) or name.endswith((".", " ")) \
                    or stem in WINDOWS_RESERVED:
                problems.append(f"{projectarchive.shown(path)}: Windows can't hold a file or "
                                f"folder named {projectarchive.shown(name)}")
                break
        folded = unicodedata.normalize("NFC", path).casefold()
        if folded in seen and seen[folded] == path:
            problems.append(f"{projectarchive.shown(path)} is the name of two files, written "
                            "in two Unicode forms, which an archive gives as one")
        elif folded in seen:
            problems.append(f"{projectarchive.shown(path)} and "
                            f"{projectarchive.shown(seen[folded])} differ only in case or "
                            "form, and a folder on Windows or a Mac can't hold both")
        seen.setdefault(folded, path)
    return problems


def _today(environ):
    seconds = os.environ.get("SOURCE_DATE_EPOCH") if environ is None else \
        environ.get("SOURCE_DATE_EPOCH")
    if seconds and str(seconds).strip().isdigit():
        moment = datetime.datetime.fromtimestamp(int(seconds), datetime.timezone.utc)
    else:
        moment = datetime.datetime.now(datetime.timezone.utc)
    return moment.strftime("%Y-%m-%d")


def release_day(project, kept, environ=None):
    """The release's day: project.published where it's set, else the day
    the manifest at the project's top records for this identifier and
    version, else today (SOURCE_DATE_EPOCH's day where it's set)."""
    given = str(project.get("published") or "").strip()
    if DAY.fullmatch(given[:10]):
        return given[:10]
    if kept is not None:
        theirs = kept.get("project", {})
        recorded = str(theirs.get("published") or "")
        if theirs.get("identifier") == project.get("identifier") \
                and theirs.get("version") == project.get("version") and DAY.fullmatch(recorded):
            return recorded
    return _today(environ)


def _day_seconds(day):
    return calendar.timegm(datetime.datetime.strptime(day, "%Y-%m-%d").timetuple())


def archive_stem(root, version):
    """The archive's name, without .tiproj, and its bag's folder: the
    project's folder's name and the version, made safe as a file's name."""
    folder = os.path.basename(os.path.abspath(root).rstrip(os.sep)) or "project"
    return names.safe_stem(f"{folder}-{version}")


def _part_of(where):
    """The part a restricted item of licenses.restricted is in, or None
    for the project as a whole."""
    found = re.match(r"parts\.([^'.\s]+)", where)
    return found.group(1) if found else None


def _upstream_of(project):
    """{path from the top: part} of each part's upstream file, as its from
    names it."""
    out = {}
    parts = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    for name, block in parts.items():
        named = block.get("from") if isinstance(block, dict) else None
        if isinstance(named, dict):
            named = named.get("file")
        if named:
            text = "/".join(p for p in str(named).replace("\\", "/").split("/")
                            if p not in ("", "."))
            out[unicodedata.normalize("NFC", text)] = str(name)
    return out


def _settings_or_stop(root):
    try:
        return projectarchive.settings(root)
    except oerconfig.ConfigError as error:
        raise Stop(f"{error}\nNothing was packed.")


SAMPLE = """# A project's settings, for TextbookImprover. Fill in what's yours,
# rename this file project.yaml, and pack again.
project:
  identifier: org.example.your-project    # no other project uses it, ever
  version: "1.0"
  title: Your project's title
  description: What it is, in a sentence or two.
  authors: [Your Name]
  license: CC-BY-4.0                       # or CC0-1.0, or another
"""


def pack(root, target=None, include_restricted=False, with_upstream=False,
         environ=None, toc=None, include_all_html=False, require_record=False):
    """Pack the project at root as a project archive (this module's
    description), at target or output/archives/<name>-<version>.tiproj.
    require_record: stop where the build record would be left out, not
    pack without it. Returns Packed; raises Stop where packing refuses."""
    root = os.path.abspath(root)
    paths = projectpaths.of(root)
    if not isinstance(paths, projectpaths.Tree):
        raise Stop(f"{root} isn't a project laid out with src/ (util/move-to-src.py lays a "
                   "book's folder out as one). Nothing was packed.")
    if not any(os.path.isfile(p) for p in (paths.project_file(), paths.config_file())):
        sample = paths.top("project-sample.yaml")
        if not os.path.lexists(sample):
            with open(sample, "w", encoding="utf-8") as fh:
                fh.write(SAMPLE)
        raise Stop("The project has no project.yaml, which says what an archive holds and "
                   "under what name it's released. project-sample.yaml has what to fill in; "
                   "rename it project.yaml and pack again. Nothing was packed.")
    project = _settings_or_stop(root)
    identifier = str(project.get("identifier") or "")
    version = str(project.get("version") or "").strip()
    if identifier == projectarchive.DEFAULT_IDENTIFIER:
        raise Stop(f"The identifier is the default, {projectarchive.DEFAULT_IDENTIFIER}, which "
                   "names no project of its own, and an archive is known by it. Give the "
                   "project one no other uses, as project.identifier in project.yaml. Nothing "
                   "was packed.")
    if not version:
        raise Stop("The project has no version, and an archive names one release: give it "
                   'one, as project.version in project.yaml (version: "1.0"). Nothing was '
                   "packed.")
    stem = archive_stem(root, version)
    target, warnings = _settle_target(root, paths, target, stem)
    try:
        kept = projectarchive.read(root)
    except projectarchive.Newer as error:
        raise Stop(f"{projectarchive.NAME} at the project's top is in a later version of its "
                   f"format: {error}. Upgrade TextbookImprover to pack it. Nothing was packed.")
    except projectarchive.Problem as error:
        raise Stop(f"{projectarchive.NAME} at the project's top can't be read as its manifest: "
                   f"{error}. Packing writes it; take it out of the project's folder to pack "
                   "without the comparison. Nothing was packed.")
    try:
        now = projectarchive.manifest(root)
    except oerconfig.ConfigError as error:
        raise Stop(f"{error}\nNothing was packed.")
    said = projectarchive.check(kept, now, carries=False)
    if said.state == "changed":
        names_ = [projectarchive.shown(n) for n in
                  list(said.changes[1]) + list(said.changes[0]) + list(said.changes[2])]
        raise Stop(
            f"The project's inputs have changed since {identifier} version {version} was "
            f"recorded in {projectarchive.NAME} ({len(names_)} file(s): {_listed(names_)}), "
            "and a release names one set of inputs. Give it a new version: convert.py "
            "--new-version writes the settings for one to project-revised.yaml, or raise "
            "project.version yourself; if you're adapting someone else's project, convert.py "
            "--new-adapter writes project-adapted.yaml. Nothing was packed.")
    notes = [said.note[len("NOTE: "):] if said.note.startswith("NOTE: ") else said.note] \
        if said.note else []
    inventory = inputs.inventory(root)
    # The manifest gives each path in NFC; the file on disk may be named in
    # another form (macOS writes names decomposed).
    disk = {projectarchive.nfc(e.path): e.path for e in inventory}

    def on_disk(path):
        return os.path.join(root, *disk.get(path, path).split("/"))
    included = [e for e in inventory if e.role == "extra"]
    missing = [e.path for e in included if e.missing]
    if missing:
        raise Stop(f"project.include names {_listed(missing)}, which isn't there. Nothing was "
                   "packed.")
    linked = [f["path"] for f in now["files"] if "link" in f
              and not (os.path.isfile(on_disk(f["path"])) and _inside(on_disk(f["path"]), root))]
    if linked:
        raise Stop(f"{_listed(linked)} is a link to a folder or to something outside the "
                   "project, and an archive holds no links: put the file or folder itself "
                   "there. Nothing was packed.")
    # What isn't openly licensed, by part.
    left_out, restricted_notes = set(), []
    parts_ = inputs.parts(root)
    for where, license_id in licenses.restricted(project):
        part = _part_of(where)
        said_license = license_id or "none given"
        if include_restricted:
            restricted_notes.append(f"{where} ({said_license})")
        elif not license_id:
            raise Stop(f"{where} has no license, so nothing in it says it may be shared. Give "
                       "one (CC-BY-4.0, say) as its license, or pack with --include-restricted "
                       "for a copy of your own, not one to share. Nothing was packed.")
        elif part is None or part not in parts_:
            raise Stop(f"The project's license isn't an open one ({said_license}), so nothing "
                       "in it says it may be shared. Give project.license (CC-BY-4.0, say), or "
                       "pack with --include-restricted for a copy of your own, not one to "
                       "share. Nothing was packed.")
        else:
            left_out.add(part)
            restricted_notes.append(f"{where} ({said_license})")
    built = [p for p, kind in parts_.items()]
    if left_out and set(built) <= left_out:
        raise Stop(f"No part of the project is openly licensed ({'; '.join(restricted_notes)}), "
                   "so there's nothing to pack to share. Pack with --include-restricted for a "
                   "copy of your own. Nothing was packed.")
    upstream_parts = _upstream_of(project)
    kept_files, unheld = [], []
    for entry in now["files"]:
        part = entry.get("part")
        if entry["role"] == "upstream":
            part = upstream_parts.get(entry["path"], part)
        if part in left_out and entry["role"] in ("source", "sidecar", "files", "upstream"):
            continue
        entry = collections.OrderedDict(entry)
        entry.pop("link", None)
        if entry["role"] == "upstream" and not with_upstream:
            entry["held"] = "no"
            unheld.append(entry["path"])
        kept_files.append(entry)
    for name, part in sorted(upstream_parts.items(), key=lambda item: item[1]):
        if part in left_out or with_upstream:
            continue
        if not any(f["role"] == "source" and f.get("part") == part for f in kept_files):
            raise Stop(f"src/{part}/ is empty and its upstream file, {name}, isn't packed "
                       "without --with-upstream, so nothing in the archive would build the "
                       "part. Run convert.py once, which unpacks it, or pack with "
                       "--with-upstream. Nothing was packed.")
    held = [f for f in kept_files if f.get("held") != "no"]
    clash = [f["path"] for f in held if f["path"] in OWN]
    problems = portable_problems([f["path"] for f in held])
    if clash:
        problems.append(f"{_listed(clash)} has a name an archive gives a file of "
                        "TextbookImprover's own")
    if problems:
        raise Stop("The project's files can't all be packed:\n  " + "\n  ".join(problems)
                   + "\nRename them, and the settings that name them. Nothing was packed.")
    day = release_day(project, kept, environ)
    archived = collections.OrderedDict(now)
    archived["project"] = collections.OrderedDict(now["project"], published=day)
    archived["files"] = kept_files
    archived["digests"] = projectarchive.digests(kept_files)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    parts_settings = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    crate_parts = {name: (kind, parts_settings.get(name) or {})
                   for name, kind in parts_.items() if name not in left_out}
    files_only = bool(crate_parts) and all(kind == "files" for kind, _ in crate_parts.values())
    record, outline, record_notes = _record_to_pack(root, paths, archived, now, held, toc,
                                                    include_all_html, require_record)
    notes.extend(record_notes)
    described = [dict(f) for f in held] + [
        {"path": projectarchive.NAME, "size": "0", "role": "manifest"}]
    if record is not None:
        described.append({"path": buildrecord.NAME, "size": str(len(record)),
                          "role": "build record"})
    if outline is not None:
        described.append({"path": outline[0], "size": str(os.path.getsize(outline[1])),
                          "role": "outline"})
    manifest_text = projectarchive.dump(archived).encode("utf-8")
    described[-1]["size"] = str(len(manifest_text))
    graph = crate.build(project, described, crate_parts, day, files_only=files_only)
    for entity in graph["@graph"]:
        if entity.get("@id") == crate.file_id(projectarchive.NAME):
            entity["description"] = ("TextbookImprover's manifest of the project: its files, "
                                     "their hashes and roles, and the release they make.")
    # A link inside the project is packed as the file it leads to, read
    # there; every file is opened without following a link, so one put in
    # a file's place since it was hashed is refused, not read.
    payload = [(f["path"], os.path.realpath(on_disk(f["path"])) if os.path.islink(
        on_disk(f["path"])) else on_disk(f["path"])) for f in held]
    payload += [(projectarchive.NAME, manifest_text),
                (crate.NAME, crate.text(graph).encode("utf-8"))]
    if record is not None:
        payload.append((buildrecord.NAME, record))
    if outline is not None:
        payload.append(outline[:2])
    info = [("Source-Organization", _organization(project)),
            ("External-Identifier", identifier),
            ("External-Description", f"{project.get('title') or 'Untitled'}, version {version}"),
            ("Bagging-Date", day), ("Bag-Software-Agent", projectarchive.WRITER)]
    try:
        hashed = bags.write_zip(target, stem, payload, info, environ, _day_seconds(day))
    except bags.Refused as error:
        raise Stop(f"{error}. Nothing was packed.")
    changed = [f["path"] for f in held if hashed[f["path"]][1]["sha256"] != f["sha256"]]
    if outline is not None and hashed[outline[0]][1]["sha256"] != outline[2]:
        changed.append(toc)
    if changed:
        os.remove(target)
        raise Stop(f"{_listed(changed)} changed while it was being packed. Pack again once "
                   "nothing is writing to the project. Nothing was packed.")
    top = collections.OrderedDict(now)
    top["project"] = archived["project"]
    projectarchive.write(root, top)
    if restricted_notes and include_restricted:
        notes.append("Packed with --include-restricted, so it holds what isn't openly licensed: "
                     + "; ".join(restricted_notes) + ". It's your own copy, not one to share.")
    elif restricted_notes:
        notes.append("Left out, not being openly licensed: " + "; ".join(restricted_notes)
                     + " (--include-restricted packs them in a copy of your own).")
    if unheld:
        notes.append(f"Not packed: {_listed(unheld)}, recorded in the manifest by name, size, "
                     "and hash; --with-upstream packs it.")
    if not str(project.get("license") or "").strip() and include_restricted:
        notes.append("The project has no license, so its crate says none was given.")
    return Packed(target, len(held), os.path.getsize(target), sorted(left_out), unheld, notes,
                  archived, warnings)


def _record_to_pack(root, paths, archived, now, held, toc, include_all_html,
                    require_record=False):
    """(the build record's text to pack or None, (the outline's name in the
    archive, its path, its SHA-256 as recorded) or None, notes) for the record output/ holds. It's
    packed, as a copy made to travel (buildrecord.shareable), where it's of
    a run that ended well and of the inputs the archive holds; otherwise
    left out, and a note says why. Raises Stop where it's packed and the
    project's settings don't describe the build (settled decisions 28, 33,
    and 50): LaTeX read outside the project under --allow-read; pages
    placed by the outline --toc read, without --toc naming that outline
    or the outline among what the archive holds; or pages placed by
    --include-all-html, without --include-all-html. With require_record
    (--require-record), a record that would be left out stops packing."""
    path = os.path.join(paths.run_output(), buildrecord.NAME)
    given = []
    if toc:
        given.append("--toc")
    if include_all_html:
        given.append("--include-all-html")
    if require_record:
        given.append("--require-record")
    unused = (f"{' and '.join(given)} {'is' if len(given) == 1 else 'are'} for packing a "
              "build with its record, and ") if given else ""
    if len(given) > 2:
        unused = (", ".join(given[:-1]) + f", and {given[-1]} are for packing a build with "
                  "its record, and ")
    if not os.path.lexists(path):
        if given:
            raise Stop(f"{unused}output/ holds no build record ({buildrecord.NAME}). Nothing "
                       "was packed.")
        return None, None, []
    left = "output/" + buildrecord.NAME + " wasn't packed: "
    try:
        made = projectarchive.read_yaml(path, "a build record")
    except projectarchive.Problem as error:
        if require_record:
            raise Stop(f"{unused}the build record in output/ can't be read ({error}). Nothing "
                       "was packed.") from None
        return None, None, [left + f"it can't be read ({error})."]
    if not isinstance(made, dict) or made.get("record") != buildrecord.FORMAT:
        if require_record:
            raise Stop(f"{unused}the build record in output/ isn't one this version of "
                       "TextbookImprover writes; build again to pack one. Nothing was packed.")
        return None, None, [left + "it isn't a record this version of TextbookImprover "
                            "writes; build again to pack one."]
    run_ = made.get("run") if isinstance(made.get("run"), dict) else {}
    said = made.get("inputs") if isinstance(made.get("inputs"), dict) else {}
    why = None
    if run_.get("exit status") != "0":
        why = (f"it's of a run that ended with exit status {run_.get('exit status')}; build "
               "again to pack the record of one that ended well.")
    elif said.get("digest") == now["digests"]["inputs"] != archived["digests"]["inputs"]:
        why = ("it's of a build of the whole project, and this archive leaves out what isn't "
               "openly licensed, so the build couldn't be replicated from it.")
    elif said.get("digest") != archived["digests"]["inputs"]:
        why = "it's of other inputs than these, an earlier build's; build again to pack it."
    if why:
        if given:
            raise Stop(f"{unused}the build record in output/ won't be packed: {why} Nothing "
                       "was packed.")
        return None, None, [left + why]
    if buildrecord.allowed_reads(made):
        raise Stop(f"The build output/{buildrecord.NAME} records was made with --allow-read "
                   "or --allow-read-anyway, so LaTeX read files outside the project, which an "
                   "archive can't hold. Build again without it to pack. Nothing was packed.")
    outline, needs = None, []
    held_hashes = {f["path"]: f.get("sha256") for f in held}
    for package, (from_outline, recorded, by_all) in sorted(
            buildrecord.placed_by_options(made).items()):
        if from_outline:
            recorded = recorded or {}
            inside = recorded.get("file")
            if isinstance(inside, str) and held_hashes.get(inside) == recorded.get("sha256"):
                pass
            elif toc:
                ending = os.path.splitext(toc)[1].lower()
                if ending not in (".pdf", ".epub"):
                    raise Stop(f"--toc names {toc}, which isn't a PDF or an EPUB, the outlines "
                               "a build reads. Nothing was packed.")
                if not os.path.isfile(toc) or buildrecord.digest(toc) != recorded.get("sha256"):
                    raise Stop(f"--toc names {toc}, which isn't the outline package {package}'s "
                               "build read: its SHA-256 isn't the one the build record gives. "
                               "Give that file. Nothing was packed.")
                outline = (OUTLINE + ending, os.path.realpath(toc), recorded["sha256"])
            else:
                needs.append(f"package {package}'s build ordered {from_outline} page(s) from "
                             "the outline --toc read; pack with --toc naming that file, so "
                             "the archive holds it")
        if by_all and not include_all_html:
            needs.append(f"package {package}'s build placed {by_all} page(s) with "
                         "--include-all-html; pack with --include-all-html, which says the "
                         "archive is of a build made so")
    if needs:
        raise Stop(f"The build output/{buildrecord.NAME} records isn't one the project's "
                   "settings describe:\n  " + "\n  ".join(needs) + "\nOr give contents the "
                   "order the build wrote to project-sample.yaml in output/reports/ and build "
                   "again. Nothing was packed.")
    if toc and outline is None:
        raise Stop("--toc names an outline, and no package's build ordered pages from one, or "
                   "its outline is among the project's files already. Nothing was packed.")
    if include_all_html and not any(by_all for _, _, by_all in
                                    buildrecord.placed_by_options(made).values()):
        raise Stop("--include-all-html says a build placed pages with it, and no package's "
                   "build did. Nothing was packed.")
    package_of = next((name for name, (count, _, _) in buildrecord.placed_by_options(
        made).items() if count), None)
    copy = buildrecord.shareable(made, root, os.path.expanduser("~"),
                                 (package_of, outline[0]) if outline else None)
    said = ["It holds the build's record, output/" + buildrecord.NAME + ", as a copy made to "
            "travel" + (f", and the outline the build read, as {outline[0]}" if outline else "")
            + "."]
    return buildrecord.text(copy).encode("utf-8"), outline, said


def _settle_target(root, paths, target, stem):
    """(the archive's path, warnings) for -o's target, or the default,
    output/archives/<stem>.tiproj. A name with no extension is given
    .tiproj, and one with another is warned of. Raises Stop for a target
    inside the project outside output/, a folder, a link, or a file there
    already that isn't a project archive, the only file packing replaces."""
    warnings = []
    if target is None:
        projectpaths.claim_output(root, "Nothing was packed.")
        target = os.path.join(paths.run_output(), "archives", stem + SUFFIX)
    elif target.endswith(("/", os.sep)) or os.path.isdir(target):
        raise Stop(f"{target} is a folder; -o names the archive's file (there, for instance, "
                   f"{os.path.join(target, stem + SUFFIX)}). Nothing was packed.")
    else:
        extension = os.path.splitext(os.path.basename(target))[1]
        if not extension:
            target += SUFFIX
        elif extension.lower() != SUFFIX:
            warnings.append(f"{os.path.basename(target)} doesn't end in {SUFFIX}, which is how "
                            "a project archive is told; it's written under the name given.")
    target = os.path.abspath(target)
    if _inside(target, root) and not _inside(target, paths.run_output()):
        raise Stop(f"{target} is inside the project and outside output/, where the next pack "
                   "would take it for one of the project's files. Write it in output/ (the "
                   "default) or outside the project. Nothing was packed.")
    if os.path.islink(target):
        raise Stop(f"{target} is a link, which packing neither follows nor replaces; give the "
                   "archive's own path. Nothing was packed.")
    if os.path.lexists(target) and not is_project_archive(target):
        raise Stop(f"{target} is there already and isn't a project archive, the only file "
                   "packing replaces. Move it, or give another name. Nothing was packed.")
    return target, warnings


def is_project_archive(path):
    """Whether path is a file holding a zip as packing writes one: a single
    folder holding bagit.txt and data/ti-archive.yaml. Only the zip's
    directory is read."""
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    try:
        if not zipfile.is_zipfile(path):
            return False
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except Exception:                 # zipfile.BadZipFile, OSError, and the like
        return False
    tops = {n.split("/", 1)[0] for n in names}
    if len(tops) != 1:
        return False
    top = next(iter(tops))
    return {f"{top}/bagit.txt", f"{top}/data/{projectarchive.NAME}"} <= set(names)


def _organization(project):
    import people
    publisher = people.name(project.get("publisher"))
    if publisher:
        return publisher
    authors = project.get("authors") or []
    return ", ".join(people.names(authors if isinstance(authors, list) else [authors]))


def _inside(path, folder):
    real, top = os.path.realpath(path), os.path.realpath(folder)
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)


# -- checking and extracting ---------------------------------------------------

def _crate_root(folder):
    if os.path.isfile(os.path.join(folder, crate.NAME)):
        return folder
    held = os.listdir(folder) if os.path.isdir(folder) else []
    if len(held) == 1 and os.path.isfile(os.path.join(folder, held[0], crate.NAME)):
        return os.path.join(folder, held[0])
    return None


def check(folder):
    """Checked(kind, root, problems, incomplete, warnings, manifest,
    unheld) for what's in folder: kind is "project" (a bag holding
    TextbookImprover's manifest), "bag", or "crate", and root the bag's
    folder or the crate's. Raises Stop where folder holds neither."""
    root = bags.bag_root(folder)
    if root is None:
        found = _crate_root(folder)
        if found is None:
            raise Stop("It's neither a BagIt bag (it has no bagit.txt) nor an RO-Crate (it "
                       f"has no {crate.NAME}).")
        said = crate.check(found)
        return Checked("crate", found, list(said[0]), [], list(said[1]), None, [])
    found = bags.check(root)
    problems, warnings = list(found.problems), list(found.warnings)
    data = os.path.join(root, "data")
    manifest, unheld = None, []
    kind = "bag"
    if os.path.isfile(os.path.join(data, projectarchive.NAME)) \
            or os.path.islink(os.path.join(data, projectarchive.NAME)):
        kind = "project"
        try:
            manifest = projectarchive.read(data, os.path.join(data, projectarchive.NAME))
        except projectarchive.Newer as error:
            problems.append(f"its {projectarchive.NAME} is in a later version of its format: "
                            f"{error}; upgrade TextbookImprover to read it")
        except projectarchive.Problem as error:
            problems.append(f"its {projectarchive.NAME} can't be read as a manifest: {error}")
        if manifest is not None:
            stored = bags.payload_digests(root, "sha256")
            held = {p[5:] for p in found.payload}
            listed = set()
            for entry in manifest["files"]:
                path = entry["path"]
                listed.add(path)
                if entry.get("held") == "no":
                    unheld.append(path)
                    continue
                if path not in held:
                    problems.append(f"its manifest lists {projectarchive.shown(path)}, which "
                                    "data/ doesn't hold")
                    continue
                digest = stored.get(path) or _sha256(os.path.join(data, *path.split("/")))
                if digest != entry["sha256"]:
                    problems.append(f"{projectarchive.shown(path)} isn't the file its manifest "
                                    "lists: its hash differs")
            extra = sorted(p for p in held if p not in listed and p not in OWN)
            if extra:
                problems.append(f"data/ holds {_listed(extra)}, which its manifest doesn't "
                                "list, and a project archive holds only what its manifest does")
            dotted = sorted(p for p in held | listed if _dot_name(p))
            if dotted:
                problems.append(f"it holds {_listed(dotted)}, under a name starting with a dot, "
                                "which packing never puts in a project archive and which a "
                                "program run in the folder may take for its own settings (Git's "
                                "can name a command to run)")
            problems.extend(_record_problems(data, manifest, held))
            runs = sorted(p for p in held | listed if p.split("/", 1)[0] in inputs.NOT_INCLUDED)
            if runs:
                problems.append(f"it holds {_listed(runs)}, in a folder runs write "
                                f"({' or '.join(f'{n}/' for n in inputs.NOT_INCLUDED)}), which "
                                "packing never puts in a project archive")
    elif kind == "bag":
        dotted = sorted(p[5:] for p in found.payload if _dot_name(p[5:]))
        if dotted:
            warnings.append(f"data/ holds {_listed(dotted)}, under a name starting with a dot; "
                            "a program run in the folder extracted may take it for its own "
                            "settings (Git's can name a command to run)")
    said = crate.check(data) if os.path.isdir(data) else None
    if said is not None:
        problems.extend(f"its crate: {p}" for p in said[0])
        warnings.extend(f"its crate: {w}" for w in said[1])
    elif kind == "project":
        warnings.append(f"it has no {crate.NAME}")
    return Checked(kind, root, problems, list(found.incomplete), warnings, manifest, unheld)


def _record_problems(data, manifest, held):
    """What's wrong with a project archive's build record and outline, in
    data/: a record that can't be read, isn't of the inputs its manifest
    gives, or names folders --allow-read let a build read; an outline
    with no record, or one whose SHA-256 isn't the outline the record's
    build read."""
    problems = []
    outlines = [n for n in OUTLINE_NAMES if n in held]
    if buildrecord.NAME not in held:
        if outlines:
            problems.append(f"it holds {outlines[0]}, an outline a build read, and no build "
                            "record of that build")
        return problems
    try:
        made = projectarchive.read_yaml(os.path.join(data, buildrecord.NAME), "a build record")
    except projectarchive.Problem as error:
        return [f"its {buildrecord.NAME} can't be read as a build record: {error}"]
    if not isinstance(made, dict) or made.get("record") != buildrecord.FORMAT:
        return [f"its {buildrecord.NAME} isn't a build record this version reads"]
    said = made.get("inputs") if isinstance(made.get("inputs"), dict) else {}
    if said.get("digest") != (manifest.get("digests") or {}).get("inputs"):
        problems.append(f"its {buildrecord.NAME} is of other inputs than its manifest gives")
    if buildrecord.allowed_reads(made):
        problems.append(f"its {buildrecord.NAME} is of a build --allow-read let read outside "
                        "the project, which an archive can't hold")
    read_by = {str((outline or {}).get("sha256")) for count, outline, _ in
               buildrecord.placed_by_options(made).values() if count and outline}
    for name in outlines:
        if _sha256(os.path.join(data, name)) not in read_by:
            problems.append(f"its {name} isn't the outline its build record says was read")
    return problems


def _dot_name(path):
    return any(name.startswith(".") for name in path.split("/"))


def _sha256(path):
    one = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            one.update(block)
    return one.hexdigest()


def opened(path, work):
    """The folder to check for path: path itself where it's a folder, or
    where it's a zip or tar, a folder in work it's unpacked into."""
    if os.path.isdir(path):
        return path
    if not os.path.isfile(path):
        raise Stop(f"{path} isn't there.")
    try:
        return bags.unpack(path, os.path.join(work, "unpacked"))
    except bags.Refused as error:
        raise Stop(str(error) + ".")


def extract(path, dest=None, cwd=None):
    """The archive at path checked and extracted (this module's
    description), into dest or a folder named after its bag in cwd.
    Returns (Checked, the folder made). Raises Stop, writing nothing,
    where it can't be."""
    if os.path.isdir(path):
        raise Stop(f"{path} is a folder already; --check checks one.")
    cwd = os.path.abspath(cwd or os.getcwd())
    parent = os.path.dirname(os.path.abspath(dest)) if dest else cwd
    if not os.path.isdir(parent):
        raise Stop(f"{parent} isn't a folder to extract into.")
    work = projectpaths.mkdtemp(prefix=".unpacking-", dir=parent)
    try:
        folder = opened(path, work)
        checked = check(folder)
        if checked.kind == "crate":
            raise Stop("It's an RO-Crate without a bag around it, which has no hashes to "
                       "check its files by; unzip it yourself to use it.")
        if checked.problems:
            raise Stop("It isn't a valid " + ("project archive" if checked.kind == "project"
                                                else "bag") + ":\n  "
                       + "\n  ".join(checked.problems[:20])
                       + (f"\n  and {len(checked.problems) - 20} more" if len(checked.problems)
                          > 20 else "") + "\nNothing was extracted.")
        if checked.incomplete and checked.kind == "project":
            raise Stop(f"It lists {len(checked.incomplete)} file(s) in fetch.txt that it "
                       "doesn't hold, and fetching them isn't built yet. Nothing was extracted.")
        name = os.path.basename(checked.root)
        if dest is None:
            if bags.name_problem(name) or "/" in name or name.startswith((".", "-")):
                raise Stop("The bag's folder has a name that can't be a folder's here; give "
                           "one with -o. Nothing was extracted.")
            dest = os.path.join(cwd, name)
        dest = os.path.abspath(dest)
        if os.path.lexists(dest) and not (os.path.isdir(dest) and not os.path.islink(dest)
                                          and not os.listdir(dest)):
            raise Stop(f"{dest} is there already and isn't an empty folder. Nothing was "
                       "extracted.")
        if os.path.isdir(dest):
            os.rmdir(dest)
        source = os.path.join(checked.root, "data") if checked.kind == "project" \
            else checked.root
        shutil.move(source, dest)
        return checked._replace(root=dest), dest
    finally:
        shutil.rmtree(work, ignore_errors=True)

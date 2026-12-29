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
hash the record's, or with --toc-stub naming it, packed as a stub of it
(lib/outlinestub.py) under the same name, only where the stub reads as
the same outline, the record's copy naming the stub's hash, unless the
outline is among the project's files; and one whose pages
--include-all-html placed only with --include-all-html.

AN ARCHIVE WITH OUTPUTS

With with_outputs (--with-outputs), the archive holds the build's
outputs and reports too: each file the record lists among its outputs,
at its path under output/, with the role output, outside every digest
but the archive's; never output/work/, output/archives/, or a name
starting with a dot. It needs the record packed, and stops where an
output isn't there or isn't the file the build made. Its crate describes
the build as a Process Run Crate (lib/crate.py), naming who ran it only
with built_by (--built-by).

CHECKING AND EXTRACTING

check() takes a folder an archive was unpacked into (bags.unpack) or a
bag kept as one: the bag, as RFC 8493 has it; TextbookImprover's
manifest where data/ has one, each file it says the archive holds there
with the hash it gives, nothing in data/ it doesn't list, and nothing
packing never writes there (a name starting with a dot, which a program
run in the folder may take for its own settings, or output/ or
originals/), but the outputs an archive with outputs holds, each the
file its record lists, under output/ and outside output/work/ and
output/archives/; its build record, where it has one, of the inputs its
manifest gives, naming no output outside output/, and its outline the
one the record's build read, or the stub the record names; and the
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
import bookcontents
import buildrecord
import crate
import fetchsettings
import inputs
import licenses
import names
import oerconfig
import people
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
UNSHOWN = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
# Where a build's outputs are that an archive with outputs never holds:
# the run's own work, and the archives packing wrote, which no build made.
NOT_PACKED_OUTPUTS = ("output/work/", "output/archives/")
# How many names a stop's message gives.
NAMED = 5


class Stop(Exception):
    """Packing, checking, or extracting stopped: the message says why
    and what to do."""


Packed = collections.namedtuple(
    "Packed", "path files size left_out unheld notes manifest warnings")
Checked = collections.namedtuple(
    "Checked", "kind root problems incomplete warnings manifest unheld fetchable")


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
    import tiversion
    seconds = tiversion.epoch(environ)
    if seconds is not None:
        moment = datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc)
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


def _upstreams_described(project, kept_files, crate_parts):
    """What the crate says each part's sources were unpacked from
    (crate.build's upstreams): each upstream file the manifest records,
    with whether the archive holds it and its own address, where the
    manifest lists it by one or project.fetch gives one (a file's or a
    folder's, not an archive's or a repository's, whose address isn't the
    file's); and each part whose from names a repository, with its
    address and commit."""
    entries = fetchsettings.entries(project)[0] if project.get("fetch") else []
    upstream_parts = _upstream_of(project)
    out = []
    for entry in kept_files:
        if entry["role"] != "upstream":
            continue
        part = upstream_parts.get(entry["path"], entry.get("part"))
        if part not in crate_parts:
            continue
        address = entry.get("url") if "member" not in entry else None
        if not address:
            found = fetchsettings.covering(entries, entry["path"])
            address = found.url if found and found.member is None else None
        out.append({"part": part, "path": entry["path"], "size": entry.get("size"),
                    "held": entry.get("held") != "no", "url": address})
    parts = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    for name, block in parts.items():
        named = block.get("from") if isinstance(block, dict) else None
        if isinstance(named, dict) and "address" in named and str(name) in crate_parts:
            out.append({"part": str(name), "repository": str(named["address"]),
                        "commit": str(named.get("commit") or "")})
    return out


def distributions(paths):
    """[(target, url, format)] for each declared target whose url says
    where its output is published, for the crate's distribution."""
    declared = oerconfig.declared_targets(paths.config_file()) or {}
    return [(str(name), str(block["url"]), str(block.get("format") or ""))
            for name, block in declared.items()
            if isinstance(block, dict) and str(block.get("url") or "").strip()]


def _settings_or_stop(root):
    try:
        return projectarchive.settings(root)
    except oerconfig.ConfigError as error:
        raise Stop(projectpaths.lines(error, "Nothing was packed."))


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


def unpacked_warnings(root, project, parts):
    """A warning for each of parts, those whose sources the archive holds,
    unpacked from another commit, or with other options, than its from
    names now (unpacking.unpacked_otherwise): the settings packed, and for
    a commit the crate, then say what isn't so of the pages. It goes by
    the record a run kept of the unpacking, read through no link, and says
    nothing where there's none, or where the record was made again beside
    sources that differ, as a run doesn't (convert.unpack_upstream)."""
    import renaming
    import unpacking
    settings_ = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    out = []
    for part in parts:
        block = settings_.get(part)
        named = block.get("from") if isinstance(block, dict) else None
        if not named:
            continue
        record = os.path.relpath(unpacking.record_path(root, part), root).replace(os.sep, "/")
        try:
            text = renaming.read_below(root, record, 1 << 26).decode("utf-8", "replace")
        except renaming.Refused:
            continue
        head = unpacking.parsed_record(text)[0]
        commit = str(named.get("commit") or "") if isinstance(named, dict) else ""
        was, asked = unpacking.unpacked_otherwise(head, oerconfig.from_options(named), commit)
        if not was or unpacking.MADE_AGAIN in head:
            continue
        other = was[0].startswith("from the commit ")
        out.append(
            f"src/{part}/ was unpacked {' and '.join(was)}, and project.yaml names "
            f"{' and '.join(asked)} (project.parts.{part}.from), so "
            + ("the archive's settings and its crate say the part came from a commit its pages "
               "weren't unpacked from" if other else
               "the archive's settings give options the part's pages weren't unpacked with")
            + ". If the pages are the ones you mean, set project.yaml back to what they were "
            "unpacked by" + (f" (commit: \"{head['commit']}\")" if other else "")
            + "; if project.yaml is right, unpack the part again, or, if you've brought the "
            f"pages up to it by hand, delete {record} (docs/layout.md, \"Unpacking a part from "
            "upstream\"). Then pack it again, as a new version.")
    return out


def pack(root, target=None, include_restricted=False, with_upstream=False,
         environ=None, toc=None, include_all_html=False, require_record=False,
         toc_stub=None, with_outputs=False, built_by=None, thin=None, check_thin=None,
         built_by_orcid=None, sandboxed=True):
    """Pack the project at root as a project archive (this module's
    description), at target or output/archives/<name>-<version>.tiproj.
    require_record: stop where the build record would be left out, not
    pack without it. toc_stub: the outline --toc read, packed as a stub of
    it (outlinestub). with_outputs: an archive with outputs, holding the
    build's outputs and reports, whose crate describes the build as a
    Process Run Crate; built_by, the name it gives as who ran the build,
    and built_by_orcid, their ORCID iD, which it knows them by.
    thin, {path: (url, member or None[, commit])}, or a function giving it
    from the paths of what the archive records that may be listed so: a
    thin archive, each of
    those files left out and listed by URL (projectarchive.FETCHED_ROLES
    alone), in fetch.txt and the manifest, for the fetch step
    (lib/fetching.py); check_thin(entries), given the manifest's entries
    listed so before anything is written, may raise Stop (pack-project.py
    fetches each to see that its address serves it). Where it packs the
    build's record, it warns where that build wouldn't be replicated as
    recorded at a replication's defaults (replication_warnings), each
    page read by Pandoc in a sandbox, or without one where not sandboxed
    (--no-sandbox); and it warns of a part unpacked otherwise than its
    from says (unpacked_warnings).
    Returns Packed; raises Stop where packing refuses."""
    if toc and toc_stub:
        raise Stop("--toc and --toc-stub each pack the outline a build read; give one. "
                   "Nothing was packed.")
    if built_by is not None and not with_outputs:
        raise Stop("--built-by names who ran the build an archive with outputs describes; "
                   "give it with --with-outputs. Nothing was packed.")
    if built_by is not None and (not str(built_by).strip() or UNSHOWN.search(str(built_by))):
        raise Stop("--built-by names a person or an organization, in words with no control "
                   "character. Nothing was packed.")
    if built_by_orcid is not None:
        if built_by is None:
            raise Stop("--built-by-orcid gives the ORCID iD of the person --built-by names; "
                       "give it with --built-by. Nothing was packed.")
        try:
            built_by_orcid = people.orcid(built_by_orcid)
        except ValueError as error:
            raise Stop(f"--built-by-orcid: {error}. Nothing was packed.")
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
    import unpacking
    for part in sorted(os.listdir(paths.top("src"))):
        if not projectpaths.PART_NAME.match(part):
            continue
        adopted = unpacking.half_adopted(root, part)
        if adopted:
            raise Stop(f"{' '.join(adopted)} Nothing was packed.")
        if unpacking.unfinished(root, part) is not None:
            raise Stop(f"src/{part}/ holds part of a book: an unpacker was stopped while it "
                       "wrote it. A run of convert.py unpacks it again. Nothing was packed.")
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
        raise Stop(projectpaths.lines(error, "Nothing was packed."))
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
    original = projectarchive.uncredited(kept, now, said.state)
    if original:
        warnings.append(
            f"project.identifier is {projectarchive.shown(identifier)}, not "
            f"{projectarchive.shown(original)} as {projectarchive.NAME} records, and "
            f"project.based_on doesn't name {projectarchive.shown(original)}, so nothing this "
            "project builds credits the book it came from. If it's an adaptation of someone "
            "else's book, convert.py --new-adapter (or --new-author) writes the settings that "
            "credit it; if it's your own book given a new name, name the old release in "
            "project.based_on.")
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
    warnings.extend(unpacked_warnings(root, project, sorted(
        {f["part"] for f in kept_files if f["role"] == "source" and f.get("part")})))
    if callable(thin):
        thin = thin([f["path"] for f in kept_files if f.get("role")
                     in projectarchive.FETCHED_ROLES])
    thin = dict(thin or {})
    by_path = {f["path"]: f for f in kept_files}
    absent = sorted(p for p in thin if p not in by_path)
    if absent:
        raise Stop(f"{_listed(absent)} is to be listed by URL, and isn't among what the "
                   "archive records. Nothing was packed.")
    seen_urls = {}
    for path, given in sorted(thin.items()):
        url, member, commit = (tuple(given) + (None,))[:3]
        entry = by_path[path]
        if entry.get("held") == "no":
            unheld.remove(path)
        entry["held"] = "no"
        entry["url"] = url
        if member is not None:
            entry["member"] = member
        if commit is not None:
            entry["commit"] = commit
        problem = projectarchive._fetched_problem(entry, path, seen_urls)
        if problem:
            raise Stop(f"{problem}. Nothing was packed.")
    held = [f for f in kept_files if f.get("held") != "no"]
    fetched = [(f["path"], f["url"], on_disk(f["path"])) for f in kept_files
               if f.get("held") == "no" and "url" in f]
    if check_thin is not None and fetched:
        check_thin([f for f in kept_files if f.get("held") == "no" and "url" in f])
    clash = [f["path"] for f in held if f["path"] in OWN]
    problems = portable_problems([f["path"] for f in held])
    # What unpacking would refuse the archive for (check): better said here.
    heads = bags.repository_heads([f["path"] for f in held])
    if heads:
        problems.append(f"{_listed(heads)} has objects and refs beside it, or a commondir: "
                        "Git would take that folder for a repository, so an archive that "
                        "held it would be refused")
    told = sorted(f["path"] for f in kept_files if bags.instruction_file(f["path"]))
    if told:
        problems.append(f"{_listed(told)} has a name a coding assistant takes for its "
                        "instructions, so an archive that held it would be refused")
    if clash:
        problems.append(f"{_listed(clash)} has a name an archive gives a file of "
                        "TextbookImprover's own")
    if problems:
        raise Stop(projectpaths.lines(
            "The project's files can't all be packed:", *("  " + p for p in problems),
            "Rename them, and the settings that name them. Nothing was packed."))
    day = release_day(project, kept, environ)
    archived = collections.OrderedDict()
    for key, value in now.items():
        archived[key] = value
        if key == "project":
            archived["project"] = collections.OrderedDict(value, published=day)
            archived["lineage"] = projectarchive.lineage(kept, now, said.state)
    archived["files"] = kept_files
    archived["digests"] = projectarchive.digests(kept_files)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    parts_settings = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    crate_parts = {name: (kind, parts_settings.get(name) or {})
                   for name, kind in parts_.items() if name not in left_out}
    files_only = bool(crate_parts) and all(kind == "files" for kind, _ in crate_parts.values())
    record, outline, record_notes, made = _record_to_pack(
        root, paths, archived, now, held, toc, include_all_html, require_record, toc_stub,
        with_outputs)
    notes.extend(record_notes)
    if record is not None:
        # What a replication of the build would read: each file the
        # archive holds or lists by URL.
        found, unread = replication_warnings(
            made, [dict(f, held="yes") for f in kept_files
                   if f.get("held") != "no" or "url" in f],
            lambda path: _read_packed(root, disk.get(path, path)), sandboxed,
            _latexmkrc_unlisted(root))
        warnings.extend(found)
        notes.extend(unread)
    run = None
    if with_outputs:
        outputs = _outputs_to_pack(root, made)
        kept_files.extend(outputs)
        held.extend(outputs)
        archived["files"] = kept_files
        archived["digests"] = projectarchive.digests(kept_files)
        run = _run_described(root, made, held, outputs, built_by)
        run["built by orcid"] = built_by_orcid
        notes.append(f"It holds the build's {len(outputs)} output(s) and report(s), and its "
                     "crate describes the build as a Process Run Crate.")
    described = [dict(f) for f in held]
    if record is not None:
        described.append({"path": buildrecord.NAME, "size": str(len(record)),
                          "role": "build record"})
    if outline is not None:
        described.append({"path": outline["name"], "size": str(outline["size"]),
                          "role": "outline stub" if outline["stub"] else "outline"})
    manifest_text = projectarchive.dump(archived).encode("utf-8")
    described.append({"path": projectarchive.NAME, "size": str(len(manifest_text)),
                      "role": "manifest"})
    graph = crate.build(project, described, crate_parts, day, files_only=files_only, run=run,
                        pages=page_licenses(paths, project, outputs) if with_outputs else None,
                        upstreams=_upstreams_described(project, kept_files, crate_parts),
                        distributions=distributions(paths),
                        status="Draft" if with_outputs and drafted(made) else "Published")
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
        payload.append((outline["name"], outline["data"]))
    info = [("Source-Organization", _organization(project)),
            ("External-Identifier", identifier),
            ("External-Description", f"{project.get('title') or 'Untitled'}, version {version}"),
            ("Bagging-Date", day), ("Bag-Software-Agent", projectarchive.WRITER)]
    try:
        hashed = bags.write_zip(target, stem, payload, info, environ, _day_seconds(day),
                                fetched=fetched)
    except bags.Refused as error:
        raise Stop(f"{error}. Nothing was packed.")
    changed = [f["path"] for f in held if hashed[f["path"]][1]["sha256"] != f["sha256"]]
    changed += [path for path, _, _ in fetched
                if hashed[path][1]["sha256"] != by_path[path]["sha256"]]
    if outline is not None and hashed[outline["name"]][1]["sha256"] != outline["sha256"]:
        changed.append(toc or toc_stub)
    if changed:
        os.remove(target)
        raise Stop(f"{_listed(changed)} changed while it was being packed. Pack again once "
                   "nothing is writing to the project. Nothing was packed.")
    top = collections.OrderedDict(archived)
    top["files"], top["digests"] = now["files"], now["digests"]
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
    if fetched:
        notes.append(f"A thin archive: {len(fetched)} file(s) listed by URL, not packed, "
                     "which the fetch step fetches (unpack-project.py --fetch).")
    if not str(project.get("license") or "").strip() and include_restricted:
        notes.append("The project has no license, so its crate says none was given.")
    return Packed(target, len(held), os.path.getsize(target), sorted(left_out), unheld, notes,
                  archived, warnings)


# How many of what a replication's level would refuse a warning names.
REFUSED_NAMED = 10


def _read_packed(root, path):
    """A file of the project at root by its path from there, read as
    the check of a whole project reads one (latextrust.project_refused):
    never through a link, and no more than mergeprojects.MOST_CHECKED."""
    import importpages
    import mergeprojects
    import renaming
    try:
        return renaming.read_below(root, path, mergeprojects.MOST_CHECKED)
    except (renaming.Refused, OSError) as error:
        raise importpages.Stop(f"it can't be read as a file of its own ({error})")


def _latexmkrc_unlisted(root):
    """The paths, from root, of the .latexmkrc files under its parts'
    sources, which a run with --trust-latexmkrc reads and the manifest
    doesn't list, being dot names (lib/inputs.py): found as convert.py
    finds them, in no folder whose name starts with a dot, and never
    through a link."""
    import latextrust
    found = []
    src = os.path.join(root, "src")
    if not os.path.isdir(src) or os.path.islink(src):
        return found
    for here, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and not os.path.islink(os.path.join(here, d)))
        found += [os.path.relpath(os.path.join(here, n), root).replace(os.sep, "/")
                  for n in sorted(files) if n in latextrust.LATEXMKRC and n.startswith(".")]
    return found


def replication_warnings(made, files, read, sandboxed=True, unlisted=()):
    """(warnings, notes) for packing the build record made: where the
    build wouldn't be replicated as recorded at a replication's defaults
    (unpack-project.py --replicate; lib/replicate.py), what it would take.
    Two kinds: a build at a level above a replication's (yes, where a
    replication's is onlysafe) that made something the level holds (a
    PDF, a latex target, a LaTeX book: replicate.tex_parts), of a project
    holding what that level refuses in those parts (latextrust.
    project_refused over files, the manifest's entries of what a
    replication reads, by read(path)), which --trust-latex yes
    replicates; and an option the record names that no replication passes,
    which changed or may have changed what was built
    (replicate.unreplicated), with which it can't be replicated as
    recorded; unlisted, the .latexmkrc files the project holds and
    doesn't list (_latexmkrc_unlisted). A build that made nothing the
    level holds reads no page for it. A note says where pages weren't
    read for the first, and why: a sandbox (sandboxed) or Pandoc that
    can't be had."""
    import importpages
    import latextrust
    import replicate
    recorded, _ = replicate.recorded_trust(made)
    default = replicate.replication_level(recorded)
    warnings, notes = [], []

    def read_or_none(path):
        try:
            return read(path)
        except importpages.Stop:
            return None
    parts = made.get("parts") if isinstance(made.get("parts"), dict) else {}
    paths = [f["path"] for f in files]
    # Only a build at yes ran a LaTeX book's latexmk settings, or made
    # something a replication's level would hold otherwise.
    books = replicate.latex_books(paths, read_or_none, set(map(str, parts))) \
        if recorded == "yes" else set()
    # The latexmk settings a LaTeX book's build may have run.
    latexmkrc = sorted({path for path in paths + list(unlisted)
                        if len(path.split("/")) >= 3 and path.split("/")[0] == "src"
                        and path.split("/")[1] in books
                        and path.rsplit("/", 1)[-1] in latextrust.LATEXMKRC})
    held = replicate.tex_parts(made, books)
    if recorded != default and held:
        found, (count, why) = latextrust.project_refused(
            files, read, default, sandboxed, whose="the project's", parts=held)
        names = [replicate.printable(p) for p in sorted(held)]
        where = names[0] if len(names) == 1 else " and ".join(names) if len(names) == 2 \
            else ", ".join(names[:-1]) + ", and " + names[-1]
        if found:
            lines = latextrust.finding_lines(found, REFUSED_NAMED)
            warnings.append(projectpaths.lines(
                f"The build its record describes ran at {latextrust.OPTION} {recorded}, and a "
                f"replication builds at {latextrust.OPTION} {default} unless told otherwise, "
                "since an archive may be anyone's. That level holds what a PDF, a latex "
                "target, or a LaTeX book takes of the book's LaTeX, and the build made one of "
                f"them in {where}; it refuses {len(found)} thing(s) the archive holds there, "
                "so the build may not be replicated as recorded at that level: "
                f"unpack-project.py --replicate {latextrust.OPTION} {recorded} replicates it, "
                f"for an archive you trust. What {default} refuses:", *lines))
        if why:
            notes.append(f"The {count} page(s) of {where} weren't read for what a replication "
                         f"at {latextrust.OPTION} {default} would refuse there, so the warnings "
                         f"say nothing of their LaTeX: {why}.")
    if replicate.unreplicated(made, latexmkrc):
        warnings.append(_unreplicated_said(made, latexmkrc))
    return warnings, notes


def _unreplicated_said(made, latexmkrc):
    """The warning for what the build was given that no replication
    passes (replicate.unreplicated)."""
    import replicate
    given = replicate.unreplicated(made, latexmkrc)
    return ("The build its record describes was made with what no replication passes, since "
            "an archive may be anyone's, and it changed or may have changed what was built, "
            "so the archive can't be replicated as recorded: "
            + "; ".join(f"{option} ({what})" for option, what in given) + ".")


def _record_to_pack(root, paths, archived, now, held, toc, include_all_html,
                    require_record=False, toc_stub=None, with_outputs=False):
    """(the build record's text to pack or None, the outline to pack or
    None, notes, the record as read or None) for the record output/ holds.
    The outline is {"name": its name in the archive, "data": its path or,
    for a stub, its bytes, "size", "sha256": what's packed, "stub"}. It's
    packed, as a copy made to travel (buildrecord.shareable), where it's of
    a run that ended well and of the inputs the archive holds; otherwise
    left out, and a note says why. Raises Stop where it's packed and the
    project's settings don't describe the build: LaTeX read outside the
    project under --allow-read; pages placed by the outline --toc read,
    without --toc naming that outline or the outline among what the
    archive holds; or pages placed by --include-all-html, without
    --include-all-html. With require_record
    (--require-record), toc_stub (--toc-stub), or with_outputs
    (--with-outputs), a record that would be left out stops packing."""
    path = os.path.join(paths.run_output(), buildrecord.NAME)
    given = []
    if toc:
        given.append("--toc")
    if toc_stub:
        given.append("--toc-stub")
    if include_all_html:
        given.append("--include-all-html")
    if require_record:
        given.append("--require-record")
    if with_outputs:
        given.append("--with-outputs")
    unused = (f"{' and '.join(given)} {'is' if len(given) == 1 else 'are'} for packing a "
              "build with its record, and ") if given else ""
    if len(given) > 2:
        unused = (", ".join(given[:-1]) + f", and {given[-1]} are for packing a build with "
                  "its record, and ")
    if not os.path.lexists(path):
        if given:
            raise Stop(f"{unused}output/ holds no build record ({buildrecord.NAME}). Nothing "
                       "was packed.")
        return None, None, [], None
    left = "output/" + buildrecord.NAME + " wasn't packed: "
    try:
        made = projectarchive.read_yaml(path, "a build record")
    except projectarchive.Problem as error:
        if given:
            raise Stop(f"{unused}the build record in output/ can't be read ({error}). Nothing "
                       "was packed.") from None
        return None, None, [left + f"it can't be read ({error})."], None
    if not isinstance(made, dict) or made.get("record") != buildrecord.FORMAT:
        if given:
            raise Stop(f"{unused}the build record in output/ isn't one this version of "
                       "TextbookImprover writes; build again to pack one. Nothing was packed.")
        return None, None, [left + "it isn't a record this version of TextbookImprover "
                            "writes; build again to pack one."], None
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
        return None, None, [left + why], None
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
            elif toc or toc_stub:
                option, given_path = ("--toc", toc) if toc else ("--toc-stub", toc_stub)
                ending = os.path.splitext(given_path)[1].lower()
                if ending not in (".pdf", ".epub"):
                    raise Stop(f"{option} names {given_path}, which isn't a PDF or an EPUB, the "
                               "outlines a build reads. Nothing was packed.")
                if not os.path.isfile(given_path) \
                        or buildrecord.digest(given_path) != recorded.get("sha256"):
                    raise Stop(f"{option} names {given_path}, which isn't the outline package "
                               f"{package}'s build read: its SHA-256 isn't the one the build "
                               "record gives. Give that file. Nothing was packed.")
                if toc:
                    outline = {"name": OUTLINE + ending, "data": os.path.realpath(toc),
                               "size": os.path.getsize(toc), "sha256": recorded["sha256"],
                               "stub": False}
                else:
                    outline = _stub_of(toc_stub, ending)
            else:
                needs.append(f"package {package}'s build ordered {from_outline} page(s) from "
                             "the outline --toc read; pack with --toc naming that file, so "
                             "the archive holds it, or with --toc-stub naming it, so the "
                             "archive holds its outline alone")
        if by_all and not include_all_html:
            needs.append(f"package {package}'s build placed {by_all} page(s) with "
                         "--include-all-html; pack with --include-all-html, which says the "
                         "archive is of a build made so")
    if needs:
        raise Stop(projectpaths.lines(
            f"The build output/{buildrecord.NAME} records isn't one the project's "
            "settings describe:", *("  " + n for n in needs), "Or give contents the "
            "order the build wrote to project-sample.yaml in output/reports/ and build "
            "again. Nothing was packed."))
    if (toc or toc_stub) and outline is None:
        raise Stop(f"{'--toc' if toc else '--toc-stub'} names an outline, and no package's "
                   "build ordered pages from one, or its outline is among the project's files "
                   "already. Nothing was packed.")
    if include_all_html and not any(by_all for _, _, by_all in
                                    buildrecord.placed_by_options(made).values()):
        raise Stop("--include-all-html says a build placed pages with it, and no package's "
                   "build did. Nothing was packed.")
    package_of = next((name for name, (count, _, _) in buildrecord.placed_by_options(
        made).items() if count), None)
    copy = buildrecord.shareable(
        made, root, os.path.expanduser("~"),
        (package_of, outline["name"], outline["sha256"] if outline["stub"] else None)
        if outline else None)
    said = ["It holds the build's record, output/" + buildrecord.NAME + ", as a copy made to "
            "travel" + ((f", and a stub of the outline the build read, as {outline['name']}"
                         if outline["stub"] else
                         f", and the outline the build read, as {outline['name']}")
                        if outline else "") + "."]
    return buildrecord.text(copy).encode("utf-8"), outline, said, copy


def _outputs_to_pack(root, made):
    """The manifest's entries for an archive with outputs: each file the
    build record lists among its outputs, with the role output, but those
    under a name starting with a dot (the marker a run leaves in output/)
    and those packing never holds (NOT_PACKED_OUTPUTS). Raises Stop where
    one isn't there as a file, or isn't the file the build made."""
    listed = made.get("outputs") if isinstance(made.get("outputs"), dict) else {}
    entries, gone, changed = [], [], []
    for path, recorded in sorted(listed.items()):
        if not isinstance(path, str) or not path.startswith("output/") \
                or path.startswith(NOT_PACKED_OUTPUTS) or _dot_name(path):
            continue
        full = os.path.join(root, *path.split("/"))
        if os.path.islink(full) or not os.path.isfile(full):
            gone.append(path)
            continue
        if _sha256(full) != recorded:
            changed.append(path)
            continue
        entries.append(collections.OrderedDict([
            ("path", path), ("size", str(os.path.getsize(full))), ("sha256", recorded),
            ("role", projectarchive.OUTPUT_ROLE)]))
    if gone or changed:
        said = []
        if gone:
            said.append(f"{_listed(gone)} isn't there")
        if changed:
            said.append(f"{_listed(changed)} isn't the file the build made")
        raise Stop("--with-outputs packs the outputs the build record lists, and "
                   + "; ".join(said) + ". Build again, then pack. Nothing was packed.")
    if not entries:
        raise Stop("--with-outputs packs the outputs the build record lists, and it lists "
                   "none. Nothing was packed.")
    problems = portable_problems([e["path"] for e in entries])
    heads = bags.repository_heads([e["path"] for e in entries])
    if heads:
        problems.append(f"{_listed(heads)} has objects and refs beside it, or a commondir: "
                        "Git would take that folder for a repository, so an archive that "
                        "held it would be refused")
    told = sorted(e["path"] for e in entries if bags.instruction_file(e["path"]))
    if told:
        problems.append(f"{_listed(told)} has a name a coding assistant takes for its "
                        "instructions, so an archive that held it would be refused")
    if problems:
        raise Stop(projectpaths.lines("The build's outputs can't all be packed:",
                                      *("  " + p for p in problems), "Nothing was packed."))
    return entries


def _generated_names(contents, depth=0):
    """The names of the pages a contents list has the run write
    (generate:), its own name or the kind's, in groups 64 deep at most,
    so settings nested deeper can't exhaust Python's stack."""
    import bookcontents
    out = set()
    for node in contents if isinstance(contents, list) and depth < 64 else []:
        if not isinstance(node, dict):
            continue
        kind = node.get("generate")
        if isinstance(kind, str) and kind in bookcontents.GENERATED:
            out.add(str(node.get("name") or bookcontents.GENERATED[kind][0]))
        out |= _generated_names(node.get("items"), depth + 1)
    return out


def _finished(paths, project, part, file_name):
    """Whether a page of this file's name is one copied as someone
    finished it: a file in the part's pass-through folder
    (project.passthrough, where convert.py's hand_pages finds it)."""
    aside = str(project.get("passthrough", "_pt") or "").strip("/")
    try:
        return bool(aside) and os.path.isfile(paths.source(aside, file_name, part=part))
    except projectpaths.Refused:
        return False


def page_licenses(paths, project, outputs):
    """{path: [licenses]} for an archive with outputs' crate (crate.build's
    pages): each page an html target wrote, output/<its folder>/<page>.html,
    given its page's licenses as the run gave its head
    (licenses.page_licenses: the entries of its part's licenses, or the
    project's, naming it, or else its part's license, or the project's).
    A page the run generates (a title page, the verso, the colophon, the
    contents) isn't one, and a file in a folder under the target's isn't.
    A page's licenses are the settings' word, and a page cut from another
    names that one in its head (bookcontents.page_provenance), which is
    the run's word but in a page copied as someone finished it (_finished);
    a source split into pages is under its part's license alone, since
    which pages it holds is known only once it's converted."""
    declared = oerconfig.declared_targets(paths.config_file()) or {"html": {"format": "html"}}
    parts = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    folders = {}
    for name, block in declared.items():
        if str(block.get("format") or "") != "html":
            continue
        folder = str(block.get("output_dir") or name)
        if oerconfig.name_problem(folder, "a target's folder"):
            continue
        part = str(block.get("part") or "").strip() or paths.default_part()
        folders.setdefault(f"output/{folder}/", part)
    out = {}
    for entry in outputs:
        path = entry["path"]
        folder, _, file_name = path.rpartition("/")
        part = folders.get(folder + "/")
        if part is None or not file_name.endswith(".html"):
            continue
        stem = file_name[:-len(".html")]
        own = parts.get(part) if isinstance(parts.get(part), dict) else {}
        if stem in _generated_names(own.get("contents")) | _generated_names(
                project.get("contents")):
            continue
        entries = own.get("licenses") if own.get("licenses") is not None \
            else project.get("licenses")
        entries = licenses.check_entries(entries, "licenses")[0] if entries else []
        default = own.get("license") or project.get("license")
        # A regular file, its hash the build record's (_outputs_to_pack).
        # A page copied as someone finished it has the head they gave it,
        # so what that says it was cut from isn't the run's word.
        cut = None if _finished(paths, project, part, file_name) \
            else bookcontents.page_provenance(paths.top(*path.split("/")))
        found = licenses.page_licenses(entries, [stem], default,
                                       {stem: cut[0]} if cut else None).get(stem)
        if found:
            out[path] = found
    return out


def drafted(made):
    """Whether a build record is of a draft (convert.py --draft), whose
    outputs an archive's crate calls a draft (creativeWorkStatus), not a
    published release."""
    said = made.get("inputs") if isinstance(made, dict) and isinstance(
        made.get("inputs"), dict) else {}
    return said.get("draft") == "yes"


def _run_described(root, made, held, outputs, built_by):
    """What the crate says of the build an archive with outputs holds
    (crate.build's run): from the record's shared copy, which names no
    path outside the project, the inputs the run read, its outputs and
    reports, who ran it where packing was told, and each EPUB's
    accessibility claims, read from its package document."""
    run_ = made.get("run") if isinstance(made.get("run"), dict) else {}
    command = run_.get("command") if isinstance(run_.get("command"), list) else []
    claims = {}
    for entry in outputs:
        if entry["path"].lower().endswith(".epub"):
            found = _accessibility(os.path.join(root, *entry["path"].split("/")))
            if found:
                claims[entry["path"]] = found
    return {"end": str(run_.get("moment, UTC") or ""),
            "command": [str(c) for c in command],
            "textbookimprover": made.get("textbookimprover") or {},
            "python": made.get("python") or {},
            "packages": made.get("packages") or {},
            "tools": made.get("tools") or {},
            "inputs": [f["path"] for f in held if f["role"] in projectarchive.INPUT_ROLES],
            "outputs": [e["path"] for e in outputs],
            "built by": built_by.strip() if built_by else None,
            "accessibility": claims}


# The accessibility properties an EPUB's package document gives that the
# crate repeats on its entity: schema.org's, as EPUB Accessibility uses them.
ACCESSIBILITY = ("accessMode", "accessModeSufficient", "accessibilityFeature",
                 "accessibilityHazard", "accessibilitySummary", "accessibilityAPI",
                 "accessibilityControl")


def _accessibility(path):
    """{schema.org property: [values]} from the EPUB at path's package
    document, for the properties in ACCESSIBILITY; {} where it can't be
    read."""
    import xml.etree.ElementTree as ET
    found = collections.OrderedDict()
    try:
        with zipfile.ZipFile(path) as z:
            container = ET.fromstring(bags.read_member(z, "META-INF/container.xml"))
            rootfile = next((e for e in container.iter() if e.tag.endswith("rootfile")), None)
            opf = ET.fromstring(bags.read_member(z, rootfile.get("full-path")))
    except (LookupError, AttributeError, TypeError, ValueError, ET.ParseError,
            *bags.UNREAD_ZIP):
        return {}
    for meta in opf.iter():
        if not meta.tag.endswith("}meta"):
            continue
        name = (meta.get("property") or "")
        if name.startswith("schema:") and name[7:] in ACCESSIBILITY \
                and " ".join((meta.text or "").split()):
            found.setdefault(name[7:], []).append(" ".join(meta.text.split()))
    return found


def _stub_of(original, ending):
    """The outline to pack for --toc-stub: a stub of original
    (outlinestub), packed only where its outline is the original's.
    Raises Stop where it can't be made or read the same."""
    try:
        import outlinestub
        data = outlinestub.stub(original)
        same = outlinestub.outline_of(data, ending) == outlinestub.outline(original)
    except ImportError as error:
        raise Stop(f"--toc-stub needs {error.name} to make a stub of a "
                   f"{ending[1:].upper()}: install it (docs/installation.md), or pack with "
                   "--toc and the outline itself. Nothing was packed.") from None
    except outlinestub.Unreadable as error:
        raise Stop(f"--toc-stub names {original}, of which no stub could be made: {error}. "
                   "Nothing was packed.") from None
    if not same:
        raise Stop(f"The stub made of {original} doesn't read as the same outline, so it "
                   "wouldn't order the pages as the build did; pack with --toc and the outline "
                   "itself. Nothing was packed.")
    return {"name": OUTLINE + ending, "data": data, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "stub": True}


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
    unheld, fetchable) for what's in folder: kind is "project" (a bag
    holding TextbookImprover's manifest), "bag", or "crate", and root the
    bag's folder or the crate's; unheld, the files a project archive's
    manifest records and doesn't hold (an upstream file not packed);
    fetchable, those a thin one lists by URL and doesn't hold yet. Raises
    Stop where folder holds neither."""
    root = bags.bag_root(folder)
    if root is None:
        found = _crate_root(folder)
        if found is None:
            raise Stop("It's neither a BagIt bag (it has no bagit.txt) nor an RO-Crate (it "
                       f"has no {crate.NAME}).")
        said = crate.check(found)
        return Checked("crate", found, list(said[0]), [], list(said[1]), None, [], [])
    found = bags.check(root)
    problems, warnings = list(found.problems), list(found.warnings)
    data = os.path.join(root, "data")
    manifest, unheld, fetchable = None, [], []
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
            # A thin archive's files listed by URL: each in fetch.txt as the
            # manifest lists it, and in the bag's manifest by its hash.
            said_fetch = {p[5:]: (url, size) for url, size, p in found.fetch
                          if p.startswith("data/")}
            for entry in manifest["files"]:
                path = entry["path"]
                listed.add(path)
                if entry.get("held") == "no" and "url" in entry:
                    said = said_fetch.pop(path, None)
                    if said is None:
                        problems.append(f"its manifest lists {projectarchive.shown(path)} by "
                                        "URL, and its fetch.txt doesn't")
                    elif said != (entry["url"], str(entry["size"])):
                        problems.append(f"its fetch.txt lists {projectarchive.shown(path)} "
                                        "at another address or size than its manifest does")
                    if stored.get(path) != entry["sha256"]:
                        problems.append(f"{projectarchive.shown(path)} has another hash in "
                                        "manifest-sha256.txt than in its manifest")
                    if path in held:
                        if _sha256(os.path.join(data, *path.split("/"))) != entry["sha256"]:
                            problems.append(f"{projectarchive.shown(path)} isn't the file "
                                            "its manifest lists: its hash differs")
                    else:
                        fetchable.append(path)
                    continue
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
            stray = sorted(said_fetch)
            if stray:
                problems.append(f"its fetch.txt lists {_listed(stray)}, which its manifest "
                                "doesn't list by URL, and a project archive fetches only what "
                                "its manifest does")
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
            heads = _repository_heads(data, held | listed)
            if heads:
                problems.append(f"it holds {_listed(heads)} beside objects and refs, or a "
                                "commondir: Git would take that folder for a repository, "
                                "with no name starting with a dot, and its config can name "
                                "a command to run")
            told = sorted(p for p in held | listed if bags.instruction_file(p))
            if told:
                problems.append(f"it holds {_listed(told)}, a name a coding assistant takes "
                                "for its instructions when it opens a file in the folder, "
                                "which packing never puts in a project archive")
            problems.extend(_record_problems(data, manifest, held))
            outputs = {e["path"] for e in manifest["files"]
                       if e.get("role") == projectarchive.OUTPUT_ROLE}
            runs = sorted(p for p in held | listed if p.split("/", 1)[0] in inputs.NOT_INCLUDED
                          and p not in outputs)
            if runs:
                problems.append(f"it holds {_listed(runs)}, in a folder runs write "
                                f"({' or '.join(f'{n}/' for n in inputs.NOT_INCLUDED)}), which "
                                "packing never puts in a project archive")
    elif kind == "bag":
        # Every file it holds, by its path from the bag's top, and not its
        # payload alone: extract() writes such a bag whole, so a tag file
        # beside bagit.txt, which BagIt lets a bag hold under any name,
        # lands at the top of the folder extracted. A bag whose data/ held
        # one page, with CLAUDE.md, .envrc, and a .git/ of four files
        # beside bagit.txt, was extracted with none of them said, where a
        # .git/ makes the whole folder a repository to Git (measured,
        # 2026-12-19; Git wasn't run there).
        dotted = sorted(p for p in found.files if _dot_name(p))
        if dotted:
            warnings.append(f"it holds {_listed(dotted)}, under a name starting with a dot; "
                            "a program run in the folder extracted may take it for its own "
                            "settings (Git's can name a command to run)")
        heads = _repository_heads(root, set(found.files))
        if heads:
            warnings.append(f"it holds {_listed(heads)} beside objects and refs, or a "
                            "commondir: Git would take that folder, once extracted, for a "
                            "repository, and its config can name a command to run")
        told = sorted(p for p in found.files if bags.instruction_file(p))
        if told:
            warnings.append(f"it holds {_listed(told)}, a name a coding assistant takes "
                            "for its instructions when it opens a file in the folder "
                            "extracted")
    said = crate.check(data) if os.path.isdir(data) else None
    if said is not None:
        problems.extend(f"its crate: {p}" for p in said[0])
        warnings.extend(f"its crate: {w}" for w in said[1])
    elif kind == "project":
        warnings.append(f"it has no {crate.NAME}")
    return Checked(kind, root, problems, list(found.incomplete), warnings, manifest, unheld,
                   fetchable)


def _record_problems(data, manifest, held):
    """What's wrong with a project archive's build record and outline, in
    data/: a record that can't be read, isn't of the inputs its manifest
    gives, or names folders --allow-read let a build read; an outline
    with no record, or one whose SHA-256 isn't the outline the record's
    build read."""
    problems = []
    outlines = [n for n in OUTLINE_NAMES if n in held]
    outputs = {e["path"]: e.get("sha256") for e in manifest["files"]
               if e.get("role") == projectarchive.OUTPUT_ROLE}
    misplaced = sorted(p for p in outputs if not p.startswith("output/")
                       or p.startswith(NOT_PACKED_OUTPUTS))
    if misplaced:
        problems.append(f"its manifest lists {_listed(misplaced)} as a build's output, "
                        "outside output/ or in a folder of output/ packing never holds "
                        f"({', '.join(NOT_PACKED_OUTPUTS)})")
    if buildrecord.NAME not in held:
        if outlines:
            problems.append(f"it holds {outlines[0]}, an outline a build read, and no build "
                            "record of that build")
        if outputs:
            problems.append("it holds a build's outputs, and no build record of that build")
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
    read_by = buildrecord.outline_hashes(made)
    for name in outlines:
        if _sha256(os.path.join(data, name)) not in read_by:
            problems.append(f"its {name} isn't the outline its build record says was read")
    made_outputs = made.get("outputs") if isinstance(made.get("outputs"), dict) else {}
    # A path that leads out of output/ (a replication copies the outputs
    # that differ by these); its characters are made printable where shown.
    odd = sorted(str(p) for p in made_outputs if not (
        isinstance(p, str) and p.startswith("output/") and "\\" not in p and "\x00" not in p
        and all(n not in ("", ".", "..") for n in p.split("/"))))
    if odd:
        problems.append(f"its {buildrecord.NAME} lists "
                        f"{_listed([projectarchive.shown(p) for p in odd])} as an output, at "
                        "a path that isn't one from the project's folder under output/")
    unmade = sorted(p for p, sha in outputs.items() if made_outputs.get(p) != sha)
    if unmade:
        problems.append(f"its manifest lists {_listed(unmade)} as an output its build record "
                        "doesn't list as that build's")
    return problems


def _dot_name(path):
    return bags.dot_name(path)


def _repository_heads(data, paths):
    """Those of paths, files from the folder data (an extracted bag's
    data/, or for a bag that isn't a project archive, its top), that Git
    would take their folder for a repository by (bags.repository_heads),
    with the folders it holds counted in: extracting makes a folder a zip
    holds alone, and an empty objects/ and refs/ are all Git asks beside a
    HEAD."""
    folders = []
    for here, dirs, _files in os.walk(data):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(here, d)))
        folders.extend(os.path.relpath(os.path.join(here, d), data).replace(os.sep, "/")
                       for d in dirs)
    return bags.repository_heads(sorted(paths), folders)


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


def extract(path, dest=None, cwd=None, fetch=None, outputs=True, as_sources=None):
    """The archive at path checked and extracted (this module's
    description), into dest or a folder named after its bag in cwd.
    A thin project archive (files listed by URL) is completed first by
    fetch(data, manifest), which lays each into the folder data
    (lib/fetching.py), and checked again whole; without fetch, it's
    refused. outputs=False leaves an archive with outputs' output/
    behind, for a run that makes its own. as_sources, a part's name,
    makes another bag's payload a project's sources, in src/<part>/, in
    place of the bag whole: refused where it's incomplete or holds a name
    beginning with a dot, which a project archive never does. Returns
    (Checked, the folder made). Raises Stop, writing nothing, where it
    can't be."""
    if os.path.isdir(path):
        raise Stop(f"{path} is a folder already; --check checks one.")
    cwd = os.path.abspath(cwd or os.getcwd())
    parent = os.path.dirname(os.path.abspath(dest)) if dest else cwd
    if not os.path.isdir(parent):
        raise Stop(f"{parent} isn't a folder to extract into.")
    try:
        work = projectpaths.mkdtemp(prefix=".unpacking-", dir=parent)
    except OSError as error:
        raise Stop(f"{parent} can't be written in ({error.strerror or error}), so nothing "
                   "can be extracted there.")
    try:
        folder = opened(path, work)
        checked = check(folder)
        if checked.kind == "crate":
            raise Stop("It's an RO-Crate without a bag around it, which has no hashes to "
                       "check its files by; unzip it yourself to use it.")
        if checked.problems:
            more = len(checked.problems) - 20
            raise Stop(projectpaths.lines(
                "It isn't a valid " + ("project archive" if checked.kind == "project"
                                       else "bag") + ":",
                *("  " + p for p in checked.problems[:20]),
                *([f"  and {more} more"] if more > 0 else []), "Nothing was extracted."))
        if checked.kind == "project" and (checked.fetchable or checked.incomplete):
            if fetch is None:
                raise Stop(f"It's a thin archive: {len(checked.fetchable)} of its files are "
                           "listed by URL, to be fetched, and a project needs them all. "
                           "--fetch fetches them, saying from where first. Nothing was "
                           "extracted.")
            fetch(os.path.join(checked.root, "data"), checked.manifest)
            checked = check(folder)
            if checked.problems or checked.incomplete or checked.fetchable:
                raise Stop(projectpaths.lines(
                    "Once fetched, it isn't a whole, valid project archive:",
                    *("  " + p for p in (checked.problems or ["it still lacks files"])[:20]),
                    "Nothing was extracted."))
        if as_sources and checked.kind == "bag":
            data = os.path.join(checked.root, "data")
            if checked.incomplete:
                raise Stop(f"It's a bag that isn't complete: {len(checked.incomplete)} of the "
                           "files its fetch.txt lists aren't in it, and only a project "
                           "archive's are fetched. Nothing was extracted.")
            dotted = sorted(os.path.relpath(os.path.join(here, n), data).replace(os.sep, "/")
                            for here, dirs, files in os.walk(data)
                            for n in dirs + files if n.startswith("."))
            if dotted:
                raise Stop("It's a bag of someone else's whose files would be a project's "
                           "sources, and it holds a name beginning with a dot, which a "
                           "program run in the folder may take for its own settings: "
                           + ", ".join(projectarchive.shown(d) for d in dotted[:5])
                           + ". Nothing was extracted.")
            heads = _repository_heads(data, [
                os.path.relpath(os.path.join(here, n), data).replace(os.sep, "/")
                for here, _dirs, files in os.walk(data) for n in files])
            if heads:
                raise Stop("It's a bag of someone else's whose files would be a project's "
                           "sources, and it holds "
                           + ", ".join(projectarchive.shown(h) for h in heads[:5])
                           + " beside objects and refs, or a commondir: Git would take "
                           "that folder for a repository, and its config can name a command "
                           "to run. Nothing was extracted.")
            told = sorted(os.path.relpath(os.path.join(here, n), data).replace(os.sep, "/")
                          for here, _dirs, files in os.walk(data) for n in files
                          if bags.instruction_file(n))
            if told:
                raise Stop("It's a bag of someone else's whose files would be a project's "
                           "sources, and it holds "
                           + ", ".join(projectarchive.shown(t) for t in told[:5])
                           + ", a name a coding assistant takes for its instructions when "
                           "it opens a file in the folder. Nothing was extracted.")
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
        if checked.kind == "project" and not outputs:
            held = os.path.join(checked.root, "data", "output")
            if os.path.isdir(held) and not os.path.islink(held):
                shutil.rmtree(held)
        if as_sources and checked.kind == "bag":
            laid = os.path.join(work, "laid")
            os.makedirs(os.path.join(laid, "src"))
            shutil.move(os.path.join(checked.root, "data"), os.path.join(laid, "src", as_sources))
            source = laid
        else:
            source = os.path.join(checked.root, "data") if checked.kind == "project" \
                else checked.root
        shutil.move(source, dest)
        return checked._replace(root=dest), dest
    finally:
        shutil.rmtree(work, ignore_errors=True)

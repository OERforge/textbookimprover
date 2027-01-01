"""
compareprojects -- what differs between two versions of a project: two
project archives, an archive and a project's folder, or two folders.
Python and PyYAML alone. bin/compare-projects.py is its command line.

    import compareprojects
    with compareprojects.Opened(path_a) as a, compareprojects.Opened(path_b) as b:
        found = compareprojects.compare(a, b)    # Comparison
        print("\\n".join(compareprojects.lines(found)))
        compareprojects.write_report(found, "changes.csv")

WHAT'S COMPARED

Each side's manifest (lib/projectarchive.py): an archive's own, checked
against what it holds as unpack-project.py --check checks it, or a
folder's as it is now, as packing would make it. So both sides are seen
as TextbookImprover sees a project, the inventory of inputs and the files
parts, and nothing else of a folder (a stray file, output/) is compared.

  - the release each names: identifier, version, title, license, and
    day; and how the two are related, by the manifests' lineage: one a
    revision or an adaptation of the other, both from a third, or
    neither, as far as their lineage says;
  - each file, by its path: added, removed, or changed, a file read as
    text compared by its text, so a change of line ends or a byte-order
    mark alone is said as such; a file an archive records and doesn't
    hold (an upstream file packed without --with-upstream) by its hash;
  - inside a changed file, where its kind allows: a sidecar row by row,
    each row known by its key, the first column, or the first several
    where a sidecar's rows are keyed so (KEY_COLUMNS), and a changed
    row column by column; a settings file key by key, a mapping's keys
    as dotted names, a list as a whole; and other text by how many
    lines one has more of than the other, each way, with diff() giving
    the lines;
  - an archive's build record and outline, and an archive with outputs'
    outputs, each by its hash.

READ AS SOMEONE ELSE'S

Either side may be someone else's. An archive is unpacked and checked as
extracting one is (lib/archives.py), and one that isn't valid is refused,
naming its problems; nothing in it is run, and no path it names is
opened but the files it holds, each without following a link. A file
larger than CONTENT_MOST is compared by its hash alone, a sidecar of more
than MOST_ROWS rows likewise, diff() takes a file of at most DIFF_LINES
lines, so that no file takes long to compare, and a settings file is read as
TextbookImprover's own YAML files are, with no anchor or alias. Each
value a message shows is made printable and cut short; the report holds
them in full, up to LONGEST_CELL characters, each cell guarded against a
spreadsheet taking it for a formula (lib/sidecars.py).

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

import collections
import csv
import io
import os
import shutil
import stat

import archives
import bags
import buildrecord
import linematch
import oerconfig
import projectarchive
import projectpaths
import sidecars

# A file larger than this is compared by its hash alone.
CONTENT_MOST = 8 << 20
# A sidecar of more rows than this likewise. Lines are counted as each
# side has more of a line than the other, which takes time in step with
# the file; diff() lines up a file's lines as diff -u does, within a bound
# (linematch: difflib alone took 49 seconds for 8,000 lines of a
# stranger's, every other one of a hundred kinds alike), and takes files
# of at most DIFF_LINES, more than a person reads.
MOST_ROWS = 200000
DIFF_LINES = 5000
# How much of a value a message shows, and a report's cell holds.
SHOWN = 100
LONGEST_CELL = 2000
# How many of a file's rows or settings a message shows before saying how
# many more the report has.
SHOWN_DETAILS = 10
# The sidecars whose rows are known by more than their first column: the
# kind of math, its page, and the math (math-keep.csv); a page's source,
# its parents, heading, and position (page-names.csv). Every other
# sidecar's rows are known by their first column.
KEY_COLUMNS = {"math-keep.csv": 3, "page-names.csv": 4}
SETTINGS_ENDINGS = (".yaml", ".yml")
# The files of an archive's own compared by their hashes.
OWN_COMPARED = (buildrecord.NAME,) + archives.OUTLINE_NAMES
RELATION_WORDS = {"revision": ("a revision of it", "a revision"),
                  "adaptation": ("an adaptation of it", "an adaptation"),
                  "new-work": ("a new work based on it", "a new work"),
                  "changed": ("changed since it was packed", "changed since")}


class Stop(Exception):
    """A side that can't be compared: the message says why."""


class Opened:
    """One side of a comparison, from a path: a project archive (a .tiproj,
    or any zipped or tarred bag), a bag's folder, or a project's folder.
    Use it in a with statement, which removes what it unpacked. Its
    label names it in messages; folder is where its files are; kind is
    "archive" or "folder"; manifest the manifest of what it holds;
    lineage the releases it came from, nearest first; own the SHA-256 of
    each of an archive's own files it holds (OWN_COMPARED); notes what a
    message should add."""

    def __init__(self, path, label=None):
        self.path = os.path.abspath(path)
        self.label = label or os.path.basename(self.path.rstrip(os.sep)) or self.path
        self.work = None
        self.notes = []
        self.own = {}
        self.kept = None

    def __enter__(self):
        try:
            self._open()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.work:
            shutil.rmtree(self.work, ignore_errors=True)
            self.work = None

    def _open(self):
        path = self.path
        if os.path.isdir(path) and bags.bag_root(path) is None:
            return self._open_folder(path)
        if not os.path.lexists(path):
            raise Stop(f"{self.label} isn't there.")
        self.work = projectpaths.mkdtemp(prefix="comparing-")
        try:
            folder = archives.opened(path, self.work)
            checked = archives.check(folder)
        except archives.Stop as error:
            raise Stop(f"{self.label} can't be read as a project archive: " + str(error))
        if checked.kind != "project":
            raise Stop(f"{self.label} is " + ("an RO-Crate" if checked.kind == "crate" else
                                              "a bag without TextbookImprover's manifest")
                       + ", not a project archive or a project's folder.")
        if checked.problems:
            more = len(checked.problems) - 5
            raise Stop(projectpaths.lines(
                f"{self.label} isn't a valid project archive:",
                *("  " + p for p in checked.problems[:5]),
                *([f"  and {more} more"] if more > 0 else [])))
        self.kind = "archive"
        self.folder = os.path.join(checked.root, "data")
        self.manifest = checked.manifest
        self.lineage = list(self.manifest.get("lineage") or [])
        for name in OWN_COMPARED:
            full = os.path.join(self.folder, name)
            if os.path.isfile(full) and not os.path.islink(full):
                self.own[name] = archives._sha256(full)

    def _open_folder(self, path):
        if not os.path.isdir(os.path.join(path, "src")):
            raise Stop(f"{self.label} is a folder, but neither a project's (it has no src/) "
                       "nor a bag's (it has no bagit.txt).")
        # A link at one of the project's own folders would have its files
        # listed, and their names and hashes read, from wherever it leads.
        why = projectpaths.refused_link(path)
        if not why:
            try:
                parts = sorted(e.name for e in os.scandir(os.path.join(path, "src")))
            except OSError:
                parts = []
            why = projectpaths.refused_link(path, parts)
        if why:
            raise Stop(f"{self.label} can't be compared: {why}.")
        self.kind = "folder"
        self.folder = path
        try:
            now = projectarchive.manifest(path)
        except oerconfig.ConfigError as error:
            raise Stop(f"{self.label}'s settings can't be read: " + str(error))
        except PermissionError as error:
            raise Stop(f"{self.label} can't be compared: {os.path.relpath(error.filename, path)} "
                       f"can't be read ({error.strerror}).")
        try:
            kept = projectarchive.read(path)
        except projectarchive.Problem as error:
            kept = None
            self.notes.append(f"its {projectarchive.NAME} can't be read ({error}), so its "
                              "lineage isn't known")
        self.kept = kept
        said = projectarchive.check(kept, now, carries=False)
        if said.state in ("changed", "draft"):
            # The release it was packed or extracted as, changed since.
            self.lineage = [projectarchive.release_entry(kept, "changed")] + list(
                kept.get("lineage") or [])
        else:
            self.lineage = projectarchive.lineage(kept, now, said.state)
        if said.state == "release":
            now["project"].setdefault("published", (kept["project"].get("published") or ""))
        self.manifest = now


Change = collections.namedtuple("Change", "path role part change key field before after note")
Comparison = collections.namedtuple(
    "Comparison", "a b relation identity changes counts")


def _row(path="", role="", part="", change="", key="", field="", before="", after="",
         note=""):
    return Change(path, role, part, change, key, field, before, after, note)


# -- how two releases are related ------------------------------------------------

def _entry_of(side):
    return projectarchive.release_entry(side.manifest, "revision")


def _path_to(chain, target):
    """The relations from a release to target along chain, its lineage
    (nearest first), or None where target isn't in it."""
    steps = []
    for entry in chain:
        steps.append(entry.get("relation", "revision"))
        if projectarchive._same_release(entry, target):
            return steps
    return None


def _named(entry):
    name = projectarchive.shown(entry.get("identifier") or "(no identifier)")
    version = entry.get("version")
    return f"{name} version {projectarchive.shown(version)}" if version else name


def relation(a, b):
    """How b's release is related to a's, in words, by their manifests'
    lineage."""
    ea, eb = _entry_of(a), _entry_of(b)
    same_name = (ea.get("identifier"), ea.get("version")) == (eb.get("identifier"),
                                                              eb.get("version"))
    if ea["inputs"] == eb["inputs"]:
        return ("They hold the same inputs" + (", under the same identifier and version."
                                               if same_name else f": {_named(ea)} and "
                                               f"{_named(eb)}."))
    forward = _path_to(b.lineage, ea)
    if forward is not None:
        return f"{b.label} came from {a.label}: {_steps(forward)}."
    backward = _path_to(a.lineage, eb)
    if backward is not None:
        return f"{a.label} came from {b.label}: {_steps(backward)}."
    for entry in b.lineage:
        if any(projectarchive._same_release(entry, known) for known in a.lineage):
            return f"Both came from {_named(entry)}, by their lineage."
    if same_name:
        return ("They're released under the same identifier and version and hold different "
                "inputs, so one isn't the release it names.")
    if ea.get("identifier") == eb.get("identifier"):
        return ("They share an identifier, and neither's lineage names the other's release "
                "or one before both.")
    return "Neither's lineage names the other's release, or one they both came from."


def _steps(relations):
    """The relations from the earlier release to the later, in words;
    relations, from the later back to the earlier, as a lineage runs."""
    if len(relations) == 1:
        return RELATION_WORDS.get(relations[0], (relations[0],) * 2)[0]
    words = [RELATION_WORDS.get(r, (r, r))[1] for r in reversed(relations)]
    return ", then ".join(words) + f" ({len(words)} steps)"


# -- files ---------------------------------------------------------------------

def _read(side, entry):
    """A file's bytes as one side holds it, or None where it can't be read
    so: not held, a link, not a regular file, or larger than CONTENT_MOST."""
    if entry.get("held") == "no" or "link" in entry:
        return None
    full = os.path.join(side.folder, *entry["path"].split("/"))
    if not projectarchive._inside(full, side.folder):
        return None
    try:
        fd = os.open(full, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None
    with os.fdopen(fd, "rb") as fh:
        status = os.fstat(fh.fileno())
        if not stat.S_ISREG(status.st_mode) or status.st_size > CONTENT_MOST:
            return None
        return fh.read(CONTENT_MOST + 1)


def _text(data):
    text = projectarchive.text_of(data).decode("utf-8", "replace")
    return text[1:] if text.startswith(sidecars.BOM) else text


def _cell(value):
    value = "" if value is None else str(value)
    return value if len(value) <= LONGEST_CELL else value[:LONGEST_CELL - 1] + "…"


def _sidecar_rows(data, name):
    """(header, {key: [row, ...]}) for a sidecar's text, rows as dicts by
    the header's names, or None where it isn't one to compare by rows."""
    try:
        rows = list(sidecars.csv_rows(io.StringIO(_text(data), newline="")))
    except csv.Error:
        return None
    if not rows or len(rows) > MOST_ROWS + 1:
        return None
    header = [h.strip() for h in rows[0]]
    if not any(header):
        return None
    width = min(KEY_COLUMNS.get(name, 1), len(header))
    first = header[0].lower()
    keyed = collections.OrderedDict()
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        if row and row[0].strip().lower() == first:
            continue
        cells = row + [""] * (len(header) - len(row))
        values = collections.OrderedDict()
        for number, cell in enumerate(cells):
            column = header[number] if number < len(header) and header[number] \
                else f"column {number + 1}"
            values[column] = cell
        key = " | ".join(c.strip() for c in cells[:width])
        keyed.setdefault(key, []).append(values)
    return header, keyed


def _sidecar_changes(entry, old, new):
    name = entry["path"].rsplit("/", 1)[-1]
    before, after = _sidecar_rows(old, name), _sidecar_rows(new, name)
    if before is None or after is None:
        return None
    out = []
    base = dict(path=entry["path"], role=entry["role"], part=entry.get("part", ""))
    if before[0] != after[0]:
        out.append(_row(change="columns changed", before=_cell(", ".join(before[0])),
                        after=_cell(", ".join(after[0])), **base))
    old_rows, new_rows = before[1], after[1]
    for key in list(old_rows) + [k for k in new_rows if k not in old_rows]:
        was, now = old_rows.get(key), new_rows.get(key)
        if was == now:
            continue
        if was is None:
            out.append(_row(change="row added", key=_cell(key),
                            after=_cell(_joined(now)), **base))
        elif now is None:
            out.append(_row(change="row removed", key=_cell(key),
                            before=_cell(_joined(was)), **base))
        elif len(was) == 1 and len(now) == 1:
            for column in list(was[0]) + [c for c in now[0] if c not in was[0]]:
                if was[0].get(column, "") != now[0].get(column, ""):
                    out.append(_row(change="row changed", key=_cell(key), field=_cell(column),
                                    before=_cell(was[0].get(column, "")),
                                    after=_cell(now[0].get(column, "")), **base))
        else:
            out.append(_row(change="rows changed", key=_cell(key),
                            before=_cell(" / ".join(_joined([r]) for r in was)),
                            after=_cell(" / ".join(_joined([r]) for r in now)),
                            note=f"{len(was)} row(s) with this key, now {len(now)}", **base))
    return out


def _joined(rows):
    return "; ".join(f"{k}: {v}" for row in rows for k, v in row.items() if v.strip())


def _flat(value, prefix=""):
    """A settings file's values by dotted name: a mapping's keys taken
    apart, anything else a value."""
    out = collections.OrderedDict()
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            out.update(_flat(inner, f"{prefix}.{key}" if prefix else str(key)))
    else:
        out[prefix or "(the file)"] = value
    return out


def _settings_keys(data):
    """A settings file's values by dotted name, as the file is read: a
    project or defaults block that holds nothing is no block
    (oerconfig.HOLLOW_BLOCKS), where a target's empty block still names
    the target. A file that holds no settings, empty or holding only
    such blocks, gives none."""
    data = oerconfig.without_hollow(data)
    return _flat(data) if data not in (None, {}) else collections.OrderedDict()


def _yaml_value(value):
    if isinstance(value, (dict, list)):
        import yaml
        try:
            return yaml.safe_dump(value, default_flow_style=True, sort_keys=False,
                                  allow_unicode=True, width=10 ** 6).strip()
        except yaml.YAMLError:
            return str(value)
    return "" if value is None else str(value)


def _settings_changes(entry, a, b, ea, eb):
    def load(side, e):
        full = os.path.join(side.folder, *e["path"].split("/"))
        if not projectarchive._inside(full, side.folder):
            return None
        try:
            return projectarchive.read_yaml(full, "a settings file")
        except projectarchive.Problem:
            return None
    old, new = load(a, ea), load(b, eb)
    if old is None or new is None:
        return None
    before, after = _settings_keys(old), _settings_keys(new)
    out = []
    base = dict(path=entry["path"], role=entry["role"], part=entry.get("part", ""))
    for key in list(before) + [k for k in after if k not in before]:
        if key not in after:
            out.append(_row(change="setting removed", key=_cell(key),
                            before=_cell(_yaml_value(before[key])), **base))
        elif key not in before:
            out.append(_row(change="setting added", key=_cell(key),
                            after=_cell(_yaml_value(after[key])), **base))
        elif before[key] != after[key]:
            note = ""
            if isinstance(before[key], list) and isinstance(after[key], list):
                note = f"a list of {len(before[key])}, now {len(after[key])}"
            out.append(_row(change="setting changed", key=_cell(key),
                            before=_cell(_yaml_value(before[key])),
                            after=_cell(_yaml_value(after[key])), note=note, **base))
    return out


def _line_counts(old, new):
    """(added, removed): how many lines the new text has more of than the
    old, each line counted as often as it's there, and the reverse. A
    line moved counts as neither."""
    a = collections.Counter(_text(old).splitlines())
    b = collections.Counter(_text(new).splitlines())
    return sum((b - a).values()), sum((a - b).values())


def diff(a, b, path, context=3):
    """The unified diff of a text file both sides hold at path, as lines,
    or None where either can't be read as text to compare."""
    ea = {f["path"]: f for f in a.manifest["files"]}.get(path)
    eb = {f["path"]: f for f in b.manifest["files"]}.get(path)
    if ea is None and eb is None:
        return None
    old = _read(a, ea) if ea else b""
    new = _read(b, eb) if eb else b""
    if old is None or new is None:
        return None
    if not path.lower().endswith(projectarchive.TEXT_ENDINGS) and (
            (ea and "text" not in ea) or (eb and "text" not in eb)):
        return None
    la, lb = _text(old).splitlines(), _text(new).splitlines()
    if len(la) > DIFF_LINES or len(lb) > DIFF_LINES:
        return None
    return list(linematch.unified_diff(la, lb, f"{a.label}/{path}", f"{b.label}/{path}",
                                       n=context, lineterm=""))


def _file_changes(a, b):
    before = collections.OrderedDict((f["path"], f) for f in a.manifest["files"])
    after = collections.OrderedDict((f["path"], f) for f in b.manifest["files"])
    out = []
    for path in sorted(set(before) | set(after), key=lambda p: p.encode("utf-8")):
        ea, eb = before.get(path), after.get(path)
        entry = eb or ea
        base = dict(path=path, role=entry["role"], part=entry.get("part", ""))
        if ea is None:
            out.append(_row(change="added", after=eb.get("size", ""), note="bytes", **base))
            continue
        if eb is None:
            out.append(_row(change="removed", before=ea.get("size", ""), note="bytes", **base))
            continue
        role_note = (f"its role was {ea['role']}" if ea["role"] != eb["role"] else "")
        if ea.get("text") and eb.get("text"):
            if ea["text"] == eb["text"]:
                if ea["sha256"] != eb["sha256"]:
                    out.append(_row(change="changed", note="only its line ends or byte-order "
                                    "mark", **base))
                elif role_note:
                    out.append(_row(change="role changed", before=ea["role"],
                                    after=eb["role"], **base))
                continue
        elif ea["sha256"] == eb["sha256"]:
            if role_note:
                out.append(_row(change="role changed", before=ea["role"], after=eb["role"],
                                **base))
            continue
        old, new = _read(a, ea), _read(b, eb)
        if old is None or new is None:
            why = ("not held, so compared by its hash" if "no" in (ea.get("held"),
                                                                   eb.get("held"))
                   else "compared by its hash")
            out.append(_row(change="changed", before=ea.get("size", ""),
                            after=eb.get("size", ""), note=_and(why, role_note), **base))
            continue
        textual = bool(ea.get("text") and eb.get("text")) or path.lower().endswith(
            projectarchive.TEXT_ENDINGS)
        if textual and _text(old) == _text(new):
            out.append(_row(change="changed", note=_and("only its line ends or byte-order "
                                                        "mark", role_note), **base))
            continue
        details = None
        if path.lower().endswith(".csv") and entry["role"] == "sidecar":
            details = _sidecar_changes(entry, old, new)
        elif path.lower().endswith(SETTINGS_ENDINGS) and entry["role"] == "settings":
            details = _settings_changes(entry, a, b, ea, eb)
        if details is not None:
            out.append(_row(change="changed", note=_and(
                f"{len(details)} change(s) inside it" if details else
                "nothing inside it as TextbookImprover reads it", role_note), **base))
            out.extend(details)
            continue
        counts = _line_counts(old, new) if textual else None
        if counts is not None:
            out.append(_row(change="changed", field="lines", before=str(counts[1]),
                            after=str(counts[0]),
                            note=_and(f"{counts[0]} line(s) added, {counts[1]} removed",
                                      role_note), **base))
        else:
            out.append(_row(change="changed", before=ea.get("size", ""),
                            after=eb.get("size", ""), note=_and("bytes", role_note), **base))
    return out


def _and(*notes):
    return "; ".join(n for n in notes if n)


def _own_changes(a, b):
    out = []
    if a.kind != "archive" or b.kind != "archive":
        return out
    for name in OWN_COMPARED:
        was, now = a.own.get(name), b.own.get(name)
        if was == now:
            continue
        change = "added" if was is None else "removed" if now is None else "changed"
        out.append(_row(path=name, role="build record" if name == buildrecord.NAME
                        else "outline", change=change))
    return out


IDENTITY = ("identifier", "version", "title", "license", "published")


def compare(a, b):
    """The Comparison of two Opened sides: how they're related, the
    identity fields that differ, and each change, with counts by kind."""
    identity = []
    pa, pb = a.manifest.get("project") or {}, b.manifest.get("project") or {}
    for key in IDENTITY:
        was, now = str(pa.get(key) or ""), str(pb.get(key) or "")
        if was != now:
            identity.append(_row(role="project", change="changed", field=key,
                                 before=_cell(was), after=_cell(now)))
    changes = _file_changes(a, b) + _own_changes(a, b)
    counts = collections.Counter(c.change for c in changes)
    return Comparison(a, b, relation(a, b), identity, changes, counts)


def differs(found):
    return bool(found.identity or found.changes)


# -- what's said ---------------------------------------------------------------

def _side_line(side):
    project = side.manifest.get("project") or {}
    said = _named(projectarchive.release_entry(side.manifest, "revision"))
    day = project.get("published")
    kind = "an archive" if side.kind == "archive" else "a project's folder"
    return (f"{side.label}: {kind}, {said}" + (f", released {projectarchive.shown(day)}"
                                               if day else ""))


def _v(value):
    return '"' + projectarchive.shown(value, SHOWN) + '"'


def lines(found):
    """What compare-projects.py says of a Comparison, as lines."""
    out = [_side_line(found.a), _side_line(found.b), found.relation]
    for side in (found.a, found.b):
        out.extend(f"{side.label}: {note}." for note in side.notes)
    if not differs(found):
        out.append("Nothing differs in their inputs, files, or outputs.")
        return out
    for row in found.identity:
        out.append(f"  project.{row.field}: {_v(row.before)} → {_v(row.after)}")
    files = [c for c in found.changes if c.change in ("added", "removed", "changed",
                                                     "role changed")]
    tally = collections.Counter(c.change for c in files)
    out.append(", ".join(f"{tally[k]} file(s) {k}" for k in ("changed", "added", "removed",
                                                           "role changed") if tally[k])
               + "." if files else "No file differs.")
    shown_inside = collections.Counter()
    for row in found.changes:
        name = projectarchive.shown(row.path)
        where = ", ".join(x for x in (row.role, row.part) if x)
        if row.change in ("added", "removed", "changed", "role changed"):
            note = f": {projectarchive.shown(row.note)}" if row.note and row.note != "bytes" \
                else ""
            if row.change == "role changed":
                note = f": {row.before} → {row.after}"
            out.append(f"  {row.change:8} {name} ({where}){note}")
            continue
        shown_inside[row.path] += 1
        if shown_inside[row.path] > SHOWN_DETAILS:
            if shown_inside[row.path] == SHOWN_DETAILS + 1:
                more = sum(1 for c in found.changes if c.path == row.path
                           and c.change not in ("added", "removed", "changed",
                                                "role changed")) - SHOWN_DETAILS
                out.append(f"      and {more} more, in the report")
            continue
        key = projectarchive.shown(row.key, SHOWN)
        if row.change == "row changed":
            out.append(f"      row {key}: {projectarchive.shown(row.field, SHOWN)} "
                       f"{_v(row.before)} → {_v(row.after)}")
        elif row.change in ("row added", "row removed"):
            out.append(f"      {row.change} {key}: {_v(row.after or row.before)}")
        elif row.change == "rows changed":
            out.append(f"      rows {key}: {projectarchive.shown(row.note)}")
        elif row.change == "columns changed":
            out.append(f"      columns {_v(row.before)} → {_v(row.after)}")
        elif row.change == "setting changed":
            out.append(f"      {key}: {_v(row.before)} → {_v(row.after)}")
        elif row.change in ("setting added", "setting removed"):
            out.append(f"      {row.change} {key}: {_v(row.after or row.before)}")
    return out


REPORT_COLUMNS = ("path", "role", "part", "change", "key", "field", "before", "after", "note")


def write_report(found, path):
    """The comparison as a CSV at path, a row for each difference, through
    a new file beside it; refuses to replace anything but a file."""
    path = os.path.abspath(path)
    if os.path.islink(path) or (os.path.lexists(path) and not os.path.isfile(path)):
        raise Stop(f"{projectarchive.shown(path)} is there and isn't a file; give another "
                   "path for the report.")
    new = path + ".new"
    if os.path.lexists(new):
        os.remove(new)
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                 0o644)
    with os.fdopen(fd, "w", encoding=sidecars.CSV_ENCODING, newline="") as fh:
        writer = sidecars.csv_writer(fh, lineterminator="\n")
        writer.writerow(REPORT_COLUMNS)
        for row in list(found.identity) + list(found.changes):
            writer.writerow(list(row))
    os.replace(new, path)
    return path

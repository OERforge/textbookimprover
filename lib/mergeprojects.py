"""
mergeprojects -- two versions of a project merged into a new folder, with
the release both came from or without it. Python and PyYAML alone.
bin/compare-projects.py --merge is its command line.

    import compareprojects, mergeprojects
    with compareprojects.Opened(ours) as o, compareprojects.Opened(theirs) as t, \\
            compareprojects.Opened(base) as b:
        done = mergeprojects.merge(o, t, b, dest)    # Merged
        print("\\n".join(mergeprojects.lines(done)))

THE SIDES

OURS and THEIRS are the two versions; BASE, where it's given, the release
both came from. Each is an archive, checked as extracting one is, or a
project's folder (lib/compareprojects.py), and each is seen by its
manifest, so only what TextbookImprover reads of a folder is merged.
Nothing given is changed: the merge is written into a new folder, which
must not be there or must be empty. Two sides given by one path stop it,
since that's a slip; two that hold the same files are a release that
didn't change, and the merged folder is then the other side as it is
(SAME).

WHAT MERGES

Each file, by its path, among the inputs, the files parts, the files
project.include names, and the upstream files, compared as the manifest
compares it, by its text where it's read as text:

  - the same on both sides, or changed only on one side (added, changed,
    or removed), is taken from the side that changed it;
  - changed differently on both is merged inside, where its kind allows
    and BASE's copy is there to merge against: a sidecar row by row,
    each row known by its key (compareprojects.KEY_COLUMNS); a settings
    file key by key, spliced into OURS' text so its comments stay
    (lib/yamlsplice.py), project.identifier, version, title, and based_on
    always OURS', which name what the merged project is; other text by
    lines, three ways, as diff3 and git merge-file do (merge3). Anything
    else, a Word file or a picture, is a conflict as a whole.

Where one side's row, key, or stretch of lines changed and the other's
didn't, the change is taken; where both changed it differently, that's a
conflict. A conflict keeps OURS' side in place, never markers in a
source, which a run would build into the book; the merged folder's
merge/ holds THEIRS' copy of each file with a conflict, and BASE's where
there is one, and merge/conflicts.csv a row for each conflict with both
sides' values. No run reads merge/, and packing doesn't hold it. A
project of OURS' with a merge/ of its own stops the merge before
anything is written, where there's a conflict to put there.

WITHOUT BASE

Nothing then says which side changed what, so a file, a row, or a key
only one side has is taken as added, never as removed by the other, and
one both have that differs is a conflict; text isn't merged by lines.
Where a folder given as OURS or THEIRS has a manifest at its top naming
a release the other came from too, as a folder extracted from it does,
that manifest's hashes say which side changed each file, and only a file
both changed is merged so.

THE MERGED FOLDER

Its manifest at the top is OURS' (THEIRS' where the merged folder is
THEIRS as it is), so a run there finds inputs that aren't the release
it names and stops until the project is given a new version
(convert.py --new-version). An adaptation pulling in a new release of
its original (BASE the release it was made from, THEIRS a newer one
under the same identifier) has its based_on entry for BASE's release
made THEIRS': its version, title, and inputs digest. A file the side
taken records without holding it, an upstream file packed without
--with-upstream or one a thin archive lists by URL, is taken from
another side that holds the same file, by its hash; one no side holds
isn't written, and the merge says so.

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
import copy
import io
import os
import shutil
import stat

import bags
import compareprojects
import linematch
import oerconfig
import projectarchive
import projectpaths
import sidecars
import yamlsplice

MERGE_FOLDER = "merge"
CONFLICTS = "conflicts.csv"
MERGED_ROLES = projectarchive.INPUT_ROLES + ("files", "extra", "upstream")
# Settings that name what the merged project is: OURS' always.
OURS_ALWAYS = (("project", "identifier"), ("project", "version"), ("project", "title"),
               ("project", "based_on"))
CONFLICT_COLUMNS = ("path", "role", "part", "kind", "key", "ours", "theirs", "base", "note")
SHOWN_CONFLICTS = 20
# The most of a file the merge's check of THEIRS reads (a Word page with
# its pictures among them).
MOST_CHECKED = 1 << 30


class Stop(Exception):
    """A merge that can't be made: the message says why. Nothing was written."""


Conflict = collections.namedtuple("Conflict", "path role part kind key ours theirs base note")
Merged = collections.namedtuple(
    "Merged", "dest taken merged conflicts notes same three_way")


# -- three ways by lines ---------------------------------------------------------

def _sync_regions(base, a, b):
    """The stretches of base that a and b both keep as they are, as
    (base start, base end, a start, a end, b start, b end), the last an
    empty one at each end."""
    ia = ib = 0
    # Matched within a bound (linematch), a stretch past it taken as
    # changed: difflib had cost up to the cube of a stranger's lines alike.
    amatches = linematch.Matcher(base, a).get_matching_blocks()
    bmatches = linematch.Matcher(base, b).get_matching_blocks()
    regions = []
    while ia < len(amatches) and ib < len(bmatches):
        abase, amatch, alen = amatches[ia]
        bbase, bmatch, blen = bmatches[ib]
        start, end = max(abase, bbase), min(abase + alen, bbase + blen)
        if start < end:
            asub, bsub = amatch + (start - abase), bmatch + (start - bbase)
            regions.append((start, end, asub, asub + end - start, bsub, bsub + end - start))
        if abase + alen < bbase + blen:
            ia += 1
        else:
            ib += 1
    regions.append((len(base), len(base), len(a), len(a), len(b), len(b)))
    return regions


def merge3(base, ours, theirs):
    """(lines, conflicts): ours and theirs merged against base, lists of
    lines each, as diff3 merges them: a stretch only one side changed
    takes that side's lines, one both changed alike is taken once, and
    one both changed differently keeps ours' lines and is a conflict,
    given as (ours' first line, ours' lines, theirs' lines, base's
    lines), the first line counted from 1 in the merged text."""
    out, conflicts = [], []
    iz = ia = ib = 0
    for zmatch, zend, amatch, aend, bmatch, bend in _sync_regions(base, ours, theirs):
        a, b, z = ours[ia:amatch], theirs[ib:bmatch], base[iz:zmatch]
        if a or b:
            if a == b or b == z:
                out.extend(a)
            elif a == z:
                out.extend(b)
            else:
                conflicts.append((len(out) + 1, a, b, z))
                out.extend(a)
        out.extend(base[zmatch:zend])
        iz, ia, ib = zend, aend, bend
    return out, conflicts


# -- the sides' files -----------------------------------------------------------

def _key(entry):
    return entry.get("text") or entry["sha256"] if entry else None


def _table(manifest):
    return {f["path"]: f for f in manifest.get("files") or [] if f.get("role") in MERGED_ROLES}


def _same(one, other):
    """Whether two files are the same, by text where both are read as text."""
    if one is None or other is None:
        return one is other
    if one.get("text") and other.get("text"):
        return one["text"] == other["text"]
    return one["sha256"] == other["sha256"]


def _same_files(a, b):
    ta, tb = _table(a.manifest), _table(b.manifest)
    return set(ta) == set(tb) and all(_same(ta[p], tb[p]) for p in ta)


def _real(side):
    return os.path.realpath(side.path)


def _hash_base(ours, theirs):
    """A table of the release both came from, by its files' hashes alone,
    from the manifest at the top of a folder given as one side whose
    release is in the other's lineage, or is the other; or None."""
    for side, other in ((ours, theirs), (theirs, ours)):
        kept = getattr(side, "kept", None)
        if side.kind != "folder" or not kept:
            continue
        release = projectarchive.release_entry(kept, "revision")
        chain = [projectarchive.release_entry(other.manifest, "revision")] + list(other.lineage)
        if any(projectarchive._same_release(release, entry) for entry in chain):
            return _table(kept), release
    return None, None


# -- inside a file ---------------------------------------------------------------

def _decoded(data):
    """(text, had a byte-order mark), or None where it isn't UTF-8."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if text.startswith(sidecars.BOM):
        return text[1:], True
    return text, False


def _merge_text(path, entry, old, new, base):
    """(bytes, conflicts) for a text file merged by lines, or None where it
    can't be."""
    sides = [_decoded(d) for d in (old, new, base)]
    if any(s is None for s in sides):
        return None
    lines = [s[0].splitlines() for s in sides]
    if any(len(each) > compareprojects.DIFF_LINES for each in lines):
        return None
    merged, found = merge3(lines[2], lines[0], lines[1])
    newline = "\r\n" if "\r\n" in sides[0][0] else "\n"
    ending = newline if sides[0][0].endswith(("\n", "\r")) or not sides[0][0] else ""
    text = newline.join(merged) + (ending if merged else "")
    data = ((sidecars.BOM if sides[0][1] else "") + text).encode("utf-8")
    conflicts = [Conflict(path, entry["role"], entry.get("part", ""), "lines",
                          f"line {first}" + (f" to {first + len(a) - 1}" if len(a) > 1 else ""),
                          compareprojects._cell("\n".join(a)),
                          compareprojects._cell("\n".join(b)),
                          compareprojects._cell("\n".join(z)), "")
                 for first, a, b, z in found]
    return data, conflicts


def _rows(data, name):
    found = compareprojects._sidecar_rows(data, name)
    return found if found else None


def _row_text(rows):
    return compareprojects._cell(" / ".join(compareprojects._joined([r]) for r in rows))


def _three(o, t, b, have_base):
    """Which to take of three values, ours, theirs, and base's (None where
    a side lacks it): ("ours" or "theirs", None), or (None, "conflict")."""
    if o == t:
        return "ours", None
    if have_base:
        if o == b:
            return "theirs", None
        if t == b:
            return "ours", None
        return None, "conflict"
    if o is None:
        return "theirs", None
    if t is None:
        return "ours", None
    return None, "conflict"


def _merge_sidecar(path, entry, old, new, base):
    """(bytes, conflicts) for a sidecar merged row by row, or None where it
    can't be."""
    name = path.rsplit("/", 1)[-1]
    o, t = _rows(old, name), _rows(new, name)
    z = None
    if base is not None:
        z = _rows(base, name) if base else (None, {})
    if o is None or t is None or (base is not None and z is None):
        return None
    pick, trouble = _three(o[0], t[0], z[0] if z else None, base is not None)
    if trouble:
        return None
    header = o[0] if pick == "ours" else t[0]
    conflicts, out = [], collections.OrderedDict()
    keys = list(o[1]) + [k for k in t[1] if k not in o[1]]
    for key in keys:
        ro, rt = o[1].get(key), t[1].get(key)
        rz = z[1].get(key) if z else None
        pick, trouble = _three(ro, rt, rz, base is not None)
        if trouble:
            conflicts.append(Conflict(path, entry["role"], entry.get("part", ""), "row",
                                      compareprojects._cell(key),
                                      _row_text(ro or []), _row_text(rt or []),
                                      _row_text(rz or []), ""))
            pick = "ours"
        rows = ro if pick == "ours" else rt
        if rows:
            out[key] = rows
    buffer = io.StringIO(newline="")
    buffer.write(sidecars.BOM)
    writer = sidecars.csv_writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for rows in out.values():
        for row in rows:
            writer.writerow([row.get(column, "") for column in header])
    return buffer.getvalue().encode("utf-8"), conflicts


def _leaves(value, prefix=()):
    """A settings file's values by their paths of keys, a mapping taken
    apart, anything else a value."""
    out = collections.OrderedDict()
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            out.update(_leaves(inner, prefix + (str(key),)))
    elif prefix:
        out[prefix] = value
    return out


def _load(side, entry):
    full = os.path.join(side.folder, *entry["path"].split("/"))
    if not projectarchive._inside(full, side.folder):
        return None
    try:
        return projectarchive.read_yaml(full, "a settings file")
    except projectarchive.Problem:
        return None


def _merge_settings(path, entry, o, t, z, old):
    """(bytes, conflicts) for a settings file merged key by key into OURS'
    text, or None where it can't be. o, t, z: each side's settings read,
    z None without BASE's."""
    base = z
    if not all(isinstance(v, dict) for v in (o, t) + ((z,) if base is not None else ())):
        return None
    # A project or defaults block that holds nothing is no block, as the
    # settings are read, so it doesn't stand against the keys another side
    # has in it.
    lo, lt = _leaves(oerconfig.without_hollow(o)), _leaves(oerconfig.without_hollow(t))
    lz = _leaves(oerconfig.without_hollow(z)) if base is not None else {}
    every = list(lo) + [k for k in lt if k not in lo] + [k for k in lz if k not in lo
                                                         and k not in lt]
    # A path that's a value on one side and a block on another can't be
    # merged by keys.
    for one in every:
        if any(len(other) > len(one) and other[:len(one)] == one for other in every):
            return None
    missing = object()
    changes, conflicts = [], []
    for key in every:
        if key[:2] in OURS_ALWAYS:
            continue
        vo, vt, vz = lo.get(key, missing), lt.get(key, missing), lz.get(key, missing)
        pick, trouble = _three(None if vo is missing else ("v", vo),
                               None if vt is missing else ("v", vt),
                               None if vz is missing else ("v", vz), base is not None)
        if trouble:
            conflicts.append(Conflict(path, entry["role"], entry.get("part", ""), "setting",
                                      ".".join(key),
                                      "" if vo is missing else compareprojects._yaml_value(vo),
                                      "" if vt is missing else compareprojects._yaml_value(vt),
                                      "" if vz is missing else compareprojects._yaml_value(vz),
                                      ""))
            continue
        if pick == "theirs" and vt is not vo:
            changes.append((key, yamlsplice.DELETE if vt is missing else copy.deepcopy(vt)))
    decoded = _decoded(old)
    if decoded is None:
        return None
    text = decoded[0]
    if changes:
        try:
            text = yamlsplice.edit(text, changes)
        except yamlsplice.Unspliced:
            return None
    return ((sidecars.BOM if decoded[1] else "") + text).encode("utf-8"), conflicts


def _is_settings(path, entry):
    return entry["role"] == "settings" and path.lower().endswith(
        compareprojects.SETTINGS_ENDINGS)


def _merge_inside(path, entry, ours, theirs, base):
    """(bytes, conflicts) for a file both sides changed, merged inside where
    its kind allows, or None where it can't be. ours, theirs: (side,
    entry) pairs; base: BASE's (side, entry), b"" where BASE hasn't the
    file, or None without BASE's copies, which merges two ways."""
    old = compareprojects._read(*ours)
    new = compareprojects._read(*theirs)
    original = base if base is None or isinstance(base, bytes) else compareprojects._read(*base)
    if old is None or new is None or (base is not None and original is None):
        return None
    lower = path.lower()
    if lower.endswith(".csv") and entry["role"] == "sidecar":
        return _merge_sidecar(path, entry, old, new, original)
    if lower.endswith(compareprojects.SETTINGS_ENDINGS) and entry["role"] == "settings":
        o, t = _load(*ours), _load(*theirs)
        z = None if base is None else {} if isinstance(base, bytes) else _load(*base)
        if base is not None and z is None:
            return None
        return _merge_settings(path, entry, o, t, z, old)
    if base is not None and lower.endswith(projectarchive.TEXT_ENDINGS):
        return _merge_text(path, entry, old, new, original)
    return None


# -- the merge -------------------------------------------------------------------

def _based_on_pulled(ours, theirs, base):
    """OURS' settings file and the based_on that names THEIRS' release in
    place of BASE's, where OURS adapts BASE's release and THEIRS is a newer
    release of it; or None."""
    if base is None:
        return None
    pb, pt = base.manifest.get("project") or {}, theirs.manifest.get("project") or {}
    if pb.get("identifier") != pt.get("identifier") \
            or base.manifest["digests"]["inputs"] == theirs.manifest["digests"]["inputs"]:
        return None
    for entry in _table(ours.manifest).values():
        if entry["role"] != "settings" or not entry["path"].lower().endswith(
                compareprojects.SETTINGS_ENDINGS):
            continue
        made = _load(ours, entry)
        listed = ((made or {}).get("project") or {}).get("based_on") if isinstance(
            made, dict) and isinstance(made.get("project"), dict) else None
        if not isinstance(listed, list):
            continue
        for number, original in enumerate(listed):
            if not isinstance(original, dict) or original.get("identifier") != pb.get(
                    "identifier"):
                continue
            if original.get("inputs") not in (None, base.manifest["digests"]["inputs"]) or (
                    original.get("inputs") is None
                    and str(original.get("version")) != str(pb.get("version"))):
                continue
            pulled = copy.deepcopy(listed)
            pulled[number]["version"] = str(pt.get("version") or "")
            pulled[number]["inputs"] = theirs.manifest["digests"]["inputs"]
            if pt.get("title"):
                pulled[number]["title"] = pt["title"]
            return entry, pulled
    return None


def _plan(ours, theirs, base):
    """What the merged folder holds: {path: (side, entry) or bytes}, the
    conflicts, the copies merge/ holds ({path: [(label, side, entry)]}),
    counts, and notes."""
    to = _table(ours.manifest)
    tt = _table(theirs.manifest)
    if base is not None:
        tz, have_base, base_side = _table(base.manifest), True, base
    else:
        tz, release = _hash_base(ours, theirs)
        have_base, base_side = tz is not None, None
    tz = tz or {}
    plan, conflicts, copies = collections.OrderedDict(), [], collections.OrderedDict()
    counts = collections.Counter()
    notes = []
    for path in sorted(set(to) | set(tt) | set(tz), key=lambda p: p.encode("utf-8")):
        eo, et, ez = to.get(path), tt.get(path), tz.get(path)
        entry = eo or et or ez
        if _same(eo, et):
            if eo:
                plan[path] = (ours, eo)
                counts["the same"] += 1
            continue
        if have_base and _same(eo, ez):
            if eo and et and _is_settings(path, entry):
                # THEIRS' changes but OURS' identifier, version, title, and
                # based_on: merged by keys against OURS, which is BASE here.
                inside = _merge_inside(path, entry, (ours, eo), (theirs, et), (ours, eo))
                if inside is not None and not inside[1]:
                    plan[path] = inside[0]
                    counts["taken from THEIRS, OURS' name kept"] += 1
                    continue
            if et:
                plan[path] = (theirs, et)
            counts["taken from THEIRS"] += 1
            continue
        if have_base and _same(et, ez):
            if eo:
                plan[path] = (ours, eo)
            counts["taken from OURS"] += 1
            continue
        if not have_base and (eo is None or et is None):
            plan[path] = (ours, eo) if eo else (theirs, et)
            counts["taken as added" if eo is None else "kept as OURS has it"] += 1
            if eo is None:
                notes.append(f"{projectarchive.shown(path)} is in THEIRS alone, taken as "
                             "added (without BASE, nothing says OURS removed it)")
            continue
        # Changed on both sides, or on one side and removed on the other.
        inside = None
        if eo and et:
            if base_side is not None:
                base_arg = (base_side, ez) if ez else b""
            else:
                base_arg = None
            inside = _merge_inside(path, entry, (ours, eo), (theirs, et), base_arg)
        if inside is not None:
            data, found = inside
            plan[path] = data
            counts["merged inside"] += 1
            if found:
                conflicts.extend(found)
                copies[path] = [("theirs", theirs, et)] + (
                    [("base", base_side, ez)] if base_side is not None and ez else [])
            continue
        if eo:
            plan[path] = (ours, eo)
        what = ("changed on both sides" if eo and et else
                "removed by OURS, changed by THEIRS" if et else
                "changed by OURS, removed by THEIRS")
        conflicts.append(Conflict(path, entry["role"], entry.get("part", ""), "file", "",
                                  "removed" if eo is None else "",
                                  "removed" if et is None else "",
                                  "", what))
        copies[path] = ([("theirs", theirs, et)] if et else []) + (
            [("base", base_side, ez)] if base_side is not None and ez else [])
    if base is None:
        notes.insert(0, "Without BASE, a file, row, or setting only one side has is taken as "
                     "added, one both have and that differs is a conflict, and text isn't "
                     "merged by lines" + (
                         "; files changed on one side alone were told by the hashes of the "
                         f"release both came from, {compareprojects._named(release)}, in a "
                         "folder's manifest" if have_base else ""))
    pulled = _based_on_pulled(ours, theirs, base)
    if pulled is not None:
        entry, listed = pulled
        held = plan.get(entry["path"])
        old = held if isinstance(held, bytes) else compareprojects._read(*held) \
            if held else None
        decoded = _decoded(old) if old is not None else None
        if decoded is not None:
            try:
                text = yamlsplice.edit(decoded[0], [(("project", "based_on"), listed)])
                plan[entry["path"]] = ((sidecars.BOM if decoded[1] else "")
                                       + text).encode("utf-8")
                notes.append("project.based_on now names "
                             + compareprojects._named(projectarchive.release_entry(
                                 theirs.manifest, "revision"))
                             + " in place of "
                             + compareprojects._named(projectarchive.release_entry(
                                 base.manifest, "revision"))
                             + ", with its inputs digest")
            except yamlsplice.Unspliced:
                notes.append("project.based_on names BASE's release still: it couldn't be "
                             "changed keeping the file's comments; change it to THEIRS' by hand")
    return plan, conflicts, copies, counts, notes


def _check_dest(dest):
    dest = os.path.abspath(dest)
    parent = os.path.dirname(dest)
    if not os.path.isdir(parent):
        raise Stop(f"{projectarchive.shown(parent)} isn't a folder to write the merged "
                   "project into.")
    if os.path.islink(dest) or (os.path.lexists(dest) and not (
            os.path.isdir(dest) and not os.listdir(dest))):
        raise Stop(f"{projectarchive.shown(dest)} is there already and isn't an empty folder. "
                   "Nothing was written.")
    return dest


def _opened(side, entry):
    """A file as one side holds it, opened to read, or None where it isn't
    held or can't be opened without following a link."""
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
    fh = os.fdopen(fd, "rb")
    if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
        fh.close()
        return None
    return fh


def _write_from(dest, path, source):
    """A file written from source: bytes, or an open file copied in
    pieces, through a new file that a link can't stand in for."""
    if not projectarchive._safe_path(path):
        raise Stop(f"{projectarchive.shown(path)} isn't a path to write.")
    full = os.path.join(dest, *path.split("/"))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    fd = os.open(full, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                 0o644)
    with os.fdopen(fd, "wb") as out:
        if isinstance(source, bytes):
            out.write(source)
        else:
            with source:
                shutil.copyfileobj(source, out, 1 << 20)


def _manifest_of(side):
    full = os.path.join(side.folder, projectarchive.NAME)
    if os.path.isfile(full) and not os.path.islink(full):
        with open(full, "rb") as fh:
            return fh.read(projectarchive.LONGEST + 1)
    return None


def _brought(ours, theirs, base, plan, level, active="allow", sandboxed=True):
    """What the merge takes from THEIRS, checked: each file THEIRS changed,
    as THEIRS has it (against BASE, by hashes in a folder's manifest, or
    without either against OURS), and each merged file that isn't OURS'
    as OURS has it, for what it holds that OURS' doesn't, the whole
    THEIRS where the merged folder is THEIRS as it is. OURS' own files
    are the person's. Returns (latextrust.files_refused at level, [(path,
    what, count, example)] of what can run in a reader's browser as the
    import finds it (importpages.brought_active), or None where it wasn't
    looked for, notes, and why what can run couldn't be told where active
    refuses it, or None). Each page is read once, by Pandoc in the import's
    sandbox (sandboxed), or without one; where that can't be had, Stop,
    saying why, but at --trust-latex yes with active allow, which reads
    only to name what can run, and says so in a note."""
    import importpages
    import latextrust
    to, tt = _table(ours.manifest), _table(theirs.manifest)
    if base is not None:
        tz = _table(base.manifest)
    else:
        tz, _release = _hash_base(ours, theirs)

    def written(entry):
        # A link the merge names and never copies, or a file a side records
        # without holding, which is written from a side holding the same.
        return "link" not in entry and entry.get("held") != "no"
    changed = [p for p, e in tt.items()
               if written(e) and not _same(e, (tz if tz is not None else to).get(p))]
    added = []
    for path, source in plan.items():
        if isinstance(source, bytes):
            mine = compareprojects._read(ours, to[path]) if path in to else None
            if source != mine:
                added.append(path)
        elif source[0] is not ours and written(source[1]) \
                and not _same(source[1], to.get(path)):
            added.append(path)

    def read(path, side):
        if side == "new":
            source = plan.get(path)
            if isinstance(source, bytes):
                return source
            held, entry = source if source else (None, None)
        else:
            held = {"ours": ours, "theirs": theirs}[side]
            entry = (to if side == "ours" else tt).get(path)
        # Not there, or not written: a link, which the merge names and never
        # copies, or a file the side records without holding.
        if entry is None or entry.get("held") == "no" or "link" in entry:
            return None
        opened = _opened(held, entry)
        if opened is None:
            raise latextrust.importpages.Stop("it isn't held as a file of its own")
        with opened:
            data = opened.read(MOST_CHECKED + 1)
        if len(data) > MOST_CHECKED:
            raise latextrust.importpages.Stop(f"it's larger than {MOST_CHECKED >> 20} MB")
        return data

    def settings_of(side, table, paths):
        out = {}
        for path in paths:
            entry = table.get(path)
            if entry is None or not _is_settings(path, entry):
                continue
            try:
                data = read(path, side) if side != "base" else compareprojects._read(base, entry)
            except latextrust.importpages.Stop:
                data = None
            out[path] = latextrust.settings_data(data) if data is not None else None
        return out
    merged = {}
    for path, source in plan.items():
        entry = source[1] if not isinstance(source, bytes) else (to.get(path) or tt.get(path))
        if entry is not None and _is_settings(path, entry):
            try:
                data = read(path, "new")
            except latextrust.importpages.Stop:
                data = None
            merged[path] = latextrust.settings_data(data) if data is not None else None
    project = (merged.get("project.yaml") or {}) if isinstance(
        merged.get("project.yaml"), dict) else {}
    folder = importpages.passthrough(project.get("project") if isinstance(project, dict)
                                     else None)
    documents = {}

    def document(path, side):
        if (path, side) not in documents:
            data = read(path, side)
            documents[(path, side)] = None if data is None else latextrust.page_document(
                data, path)
        return documents[(path, side)]

    def kind(path):
        return latextrust.page_kind(path, folder)
    brought = sorted(set(changed) | set(added))
    pages = [p for p in brought if kind(p) == "read"]
    notes = []
    # What reads them is had here, or the merge stops before it reads
    # one, in its own words: an import's would name an option this
    # program hasn't, and end as an import does.
    why = None
    if brought:
        why = importpages.pandoc_problem() if pages else None
        if why:
            why = (f"{why}, so the pages THEIRS brings can't be read as the merge checks them: "
                   "install it (docs/installation.md)")
        else:
            try:
                importpages.confine(sandboxed, "THEIRS'", "")
            except importpages.Stop as error:
                why = str(error).strip()
    if why and (level != "yes" and pages or active == "refuse"):
        raise Stop(f"{why}{'' if why.endswith('.') else '.'} --trust-latex yes with "
                   "--active-content allow (or --dont-blame-ti) merges without reading "
                   "them, for a THEIRS you trust. Nothing was written.")
    trusted = latextrust.files_refused(
        level, [(p, "theirs") for p in changed], added, read, merged,
        ours=settings_of("ours", to, to), theirs=settings_of("theirs", tt, changed),
        base=settings_of("base", tz, tz) if base is not None else None,
        passthrough=folder, present=list(plan), document=document)
    if why:
        notes.append("What THEIRS brings wasn't read for what can run in a reader's browser, "
                     f"which --active-content allow names: {why.rstrip('.')}")
        return trusted, None, notes, None
    # A merged file that's THEIRS' own copy as it is is checked whole as
    # THEIRS holds it, and isn't read again for what OURS' doesn't hold.
    whole = set(changed)
    fresh = [p for p in added if p not in whole or isinstance(plan[p], bytes)
             or plan[p][0] is not theirs]
    try:
        running = importpages.brought_active(
            [(p, "theirs") for p in changed], fresh, read, document,
            lambda p: kind(p) if active == "refuse" else (
                None if kind(p) == "unread" else kind(p)))
    except importpages.Stop as error:
        if active == "refuse":
            return trusted, None, notes, str(error)
        notes.append(f"What THEIRS brings wasn't all read for what can run in a reader's "
                     f"browser, which --active-content allow names: {error}")
        running = None
    return trusted, running, notes, None


def merge(ours, theirs, base, dest, trust="onlysafe", active="allow", sandboxed=True,
          said=None):
    """Merge two Opened sides, against base (an Opened side, or None), into
    dest, a new or empty folder, what it takes from THEIRS held to trust,
    --trust-latex's level, and active, --active-content's (refuse or
    allow), each page read in the import's sandbox where sandboxed
    (_brought). said: {"trust": ..., "active": ...}, how the two are said
    where a preset set them (lib/presets.py). Returns Merged; raises
    Stop, having written nothing, where it can't be made, or where trust
    or active refuses what THEIRS brings, naming each."""
    said = dict({"trust": f"--trust-latex {trust}", "active": f"--active-content {active}"},
                **(said or {}))
    named = [("OURS", ours), ("THEIRS", theirs)] + ([("BASE", base)] if base else [])
    for i, (one, a) in enumerate(named):
        for other, b in named[i + 1:]:
            if _real(a) == _real(b):
                raise Stop(f"{one} and {other} are the same, {projectarchive.shown(a.path)}; "
                           "one was meant to be another. BASE is the release both sides came "
                           "from. Nothing was written.")
    dest = _check_dest(dest)
    for _, side in named:
        real = _real(side)
        if real == dest or real.startswith(dest + os.sep) or dest.startswith(
                real.rstrip(os.sep) + os.sep):
            raise Stop(f"{projectarchive.shown(dest)} is inside a side of the merge, or holds "
                       "one; give a folder apart from them. Nothing was written.")
    notes, same = [], None
    if base is not None:
        base_release = projectarchive.release_entry(base.manifest, "revision")
        for label, side in (("OURS", ours), ("THEIRS", theirs)):
            chain = [projectarchive.release_entry(side.manifest, "revision")] + list(
                side.lineage)
            if not any(projectarchive._same_release(base_release, entry) for entry in chain):
                notes.append(f"{label}'s lineage doesn't name BASE's release, "
                             f"{compareprojects._named(base_release)}, as one it came from; "
                             "check BASE is the release both came from")
        if _same_files(ours, base):
            same = ("THEIRS", "OURS holds the same files as BASE, so the merged folder is "
                    "THEIRS as it is")
        elif _same_files(theirs, base):
            same = ("OURS", "THEIRS holds the same files as BASE, adding nothing, so the merged "
                    "folder is OURS as it is")
    if same is None and _same_files(ours, theirs):
        same = ("OURS", "OURS and THEIRS hold the same files, so the merged folder is OURS as "
                "it is")
    if same is not None:
        side = theirs if same[0] == "THEIRS" else ours
        plan = collections.OrderedDict((p, (side, e)) for p, e in _table(side.manifest).items())
        conflicts, copies, counts = [], {}, collections.Counter({"the same": len(plan)})
        notes.append(same[1])
        top = _manifest_of(side)
    else:
        plan, conflicts, copies, counts, more = _plan(ours, theirs, base)
        notes.extend(more)
        top = _manifest_of(ours)
    refused, running, more, untold = _brought(ours, theirs, base, plan, trust, active,
                                              sandboxed)
    notes.extend(more)
    stopping = []
    if refused:
        import latextrust
        stopping += [f"{said['trust']} refuses what THEIRS brings, which a PDF's build "
                     "would run as LaTeX, or a page holds that a build at that level "
                     "refuses:", *latextrust.finding_lines(refused),
                     "Take each out of THEIRS, or give --trust-latex yes where THEIRS "
                     "is a book you trust."]
    import activecontent
    # What a build at refuse lists and keeps, a player of another site's,
    # stops no merge either.
    stops = [row for row in running or () if row[1] not in activecontent.NOTICES]
    kept = [row for row in running or () if row[1] in activecontent.NOTICES]
    if stops and active == "refuse":
        stopping += [f"{said['active']} refuses what THEIRS brings that can run in a "
                     "reader's browser or a document's reader, or can't be read to tell:",
                     *_running_lines(stops),
                     "Take each out of THEIRS, or give --active-content allow where "
                     "THEIRS is a book you trust."]
    if untold:
        stopping.append(f"{said['active']}: {untold}, so what can run in it can't be told. "
                        "Take it out of THEIRS, or give --active-content allow where THEIRS "
                        "is a book you trust.")
    if stopping:
        raise Stop(projectpaths.lines(*stopping) + " Nothing was written.")
    if kept:
        notes.append("THEIRS brings what --active-content refuse and strip list and keep: "
                     + "; ".join(line.strip() for line in _running_lines(kept, 6)))
    if stops:
        notes.append("THEIRS brings what can run in a reader's browser or a document's reader, "
                     "or can't be read to tell, taken at --active-content allow, as an import "
                     "takes it: "
                     + "; ".join(line.strip() for line in _running_lines(stops, 6))
                     + "; a build with --active-content refuse or strip keeps it from readers")
    if conflicts and any(p.split("/", 1)[0] == MERGE_FOLDER for p in plan):
        raise Stop(f"The merged project would hold a {MERGE_FOLDER}/ of its own, where the "
                   "copies of what conflicts go; rename it in OURS first. Nothing was written.")
    # Every file opened, and the paths checked, before anything is written.
    sources, unheld, listed_by_url, linked = collections.OrderedDict(), [], [], []
    tables = [(side, _table(side.manifest)) for side in (ours, theirs, base) if side is not None]
    for path, source in plan.items():
        opened = source if isinstance(source, bytes) else _opened(*source)
        if opened is None and not isinstance(source, bytes):
            # A file the side taken records and doesn't hold (an upstream
            # file packed without --with-upstream, or one a thin archive
            # lists by URL) is the same file another side holds, by hash.
            for side, table in tables:
                twin = table.get(path)
                if twin and twin.get("sha256") == source[1].get("sha256"):
                    opened = _opened(side, twin)
                    if opened is not None:
                        break
        if opened is None:
            (linked if not isinstance(source, bytes) and "link" in source[1]
             else listed_by_url if not isinstance(source, bytes) and "url" in source[1]
             else unheld).append(path)
            continue
        sources[path] = opened
    if conflicts:
        for path, sides_ in copies.items():
            for label, side, entry in sides_:
                opened = _opened(side, entry)
                if opened is not None:
                    sources[f"{MERGE_FOLDER}/{label}/{path}"] = opened
    written = list(sources) + ([projectarchive.NAME] if top is not None else [])
    folders = {"/".join(p.split("/")[:n]) for p in written for n in range(1, p.count("/") + 1)}
    clash = sorted(p for p in written if p in folders or not projectarchive._safe_path(p))
    if clash:
        for source in sources.values():
            if not isinstance(source, bytes):
                source.close()
        raise Stop(f"{projectarchive.shown(clash[0])} would be both a file and a folder in "
                   "the merged project, or isn't a path to write. Nothing was written.")
    # A folder Git would take for a repository is refused in the merged
    # project as it is in an archive (bags.repository_heads): a side that's
    # a folder was never held to an archive's check, and the two sides'
    # files can make the layout between them.
    heads = bags.repository_heads(written)
    if heads:
        for source in sources.values():
            if not isinstance(source, bytes):
                source.close()
        raise Stop(f"{projectarchive.shown(heads[0])} would have objects and refs beside it in "
                   "the merged project, or is a commondir: Git would take that folder for a "
                   "repository, with no name starting with a dot, and its config can name a "
                   "command to run. Take it out of the side that brings it. Nothing was "
                   "written.")
    # A file a coding assistant takes for its instructions, which no
    # unpacker writes and no project archive holds (bags.instruction_file),
    # isn't taken from THEIRS or the base: OURS' own is the person's, and
    # only as OURS has it. The name alone doesn't make it so: where OURS
    # and BASE held the same file and THEIRS had changed it, the merged
    # project held THEIRS' words under OURS' name, "Nothing conflicts"
    # (measured, 2026-12-19).
    own = _table(ours.manifest)

    def as_ours(path):
        mine, source = own.get(path), plan.get(path)
        if mine is None or source is None or isinstance(source, bytes):
            return False        # not OURS', a copy of a conflict's side, or text merged from both
        return source[0] is ours or source[1].get("sha256") == mine.get("sha256")
    told = sorted(p for p in written if bags.instruction_file(p) and not as_ours(p))
    if told:
        for source in sources.values():
            if not isinstance(source, bytes):
                source.close()
        if told[0] in own:
            raise Stop(f"{projectarchive.shown(told[0])} is OURS' own, with a name a coding "
                       "assistant takes for its instructions when it opens a file in the "
                       "folder, and the merged project would hold it as THEIRS changed it: a "
                       "book from someone else doesn't write such a file. Give THEIRS the "
                       "file as OURS has it, or take it out of each side, and merge again. "
                       "Nothing was written.")
        raise Stop(f"{projectarchive.shown(told[0])} has a name a coding assistant takes for its "
                   "instructions when it opens a file in the folder, which a book from someone "
                   "else doesn't put among a project's files. Nothing was written.")
    try:
        os.makedirs(dest, exist_ok=True)
        for path, source in sources.items():
            _write_from(dest, path, source)
        if top is not None:
            _write_from(dest, projectarchive.NAME, top)
        if conflicts:
            buffer = io.StringIO(newline="")
            buffer.write(sidecars.BOM)
            writer = sidecars.csv_writer(buffer, lineterminator="\n")
            writer.writerow(CONFLICT_COLUMNS)
            for conflict in conflicts:
                writer.writerow(list(conflict))
            _write_from(dest, f"{MERGE_FOLDER}/{CONFLICTS}", buffer.getvalue().encode("utf-8"))
    finally:
        for source in sources.values():
            if not isinstance(source, bytes) and not source.closed:
                source.close()
    if unheld:
        listed = ", ".join(projectarchive.shown(p) for p in unheld[:5])
        notes.append(f"Not written, held by neither side: {listed}"
                     + (f", and {len(unheld) - 5} more" if len(unheld) > 5 else "")
                     + " (an upstream file packed without --with-upstream)")
    if linked:
        listed = ", ".join(projectarchive.shown(p) for p in linked[:5])
        notes.append(f"Not written, a link in the side it's taken from: {listed}"
                     + (f", and {len(linked) - 5} more" if len(linked) > 5 else "")
                     + " (no link is followed or copied; put the file itself there)")
    if listed_by_url:
        listed = ", ".join(projectarchive.shown(p) for p in listed_by_url[:5])
        notes.append(f"Not written, listed by URL and held by neither side: {listed}"
                     + (f", and {len(listed_by_url) - 5} more" if len(listed_by_url) > 5
                        else "")
                     + " (a thin archive's; extracting it with unpack-project.py --fetch "
                     "fetches them, and that folder merged holds them)")
    return Merged(dest, counts, counts.get("merged inside", 0), conflicts, notes, same,
                  base is not None)


def _running_lines(running, most=20):
    """Lines that say what can run in each file, the first `most` files."""
    by = collections.OrderedDict()
    for path, what, count, _ in running:
        by.setdefault(path, []).append(f"{what} ({count})")
    out = [f"  {projectarchive.shown(path)}: " + ", ".join(found[:4])
           + (", ..." if len(found) > 4 else "") for path, found in list(by.items())[:most]]
    if len(by) > most:
        out.append(f"  and {len(by) - most} more")
    return out


def lines(done):
    """What compare-projects.py --merge says of a Merged, as lines."""
    out = [f"Merged into {projectarchive.shown(done.dest)}."]
    out.extend(f"{note}." for note in done.notes)
    tally = [f"{n} {k}" for k, n in done.taken.items() if n and k != "the same"]
    if tally:
        out.append("Files: " + ", ".join(tally) + ".")
    if not done.conflicts:
        out.append("Nothing conflicts.")
        return out
    out.append(f"{len(done.conflicts)} conflict(s), OURS' side kept for each; THEIRS' copies "
               f"are in {MERGE_FOLDER}/theirs/" + (f" and BASE's in {MERGE_FOLDER}/base/"
                                                    if done.three_way else "")
               + f", and every conflict in {MERGE_FOLDER}/{CONFLICTS}:")
    for conflict in done.conflicts[:SHOWN_CONFLICTS]:
        where = projectarchive.shown(conflict.path)
        key = f" {conflict.kind} {projectarchive.shown(conflict.key, 80)}" \
            if conflict.key else ""
        what = f": {projectarchive.shown(conflict.note)}" if conflict.note else ""
        if conflict.kind in ("row", "setting"):
            what = (f': OURS "{projectarchive.shown(conflict.ours, 60)}", THEIRS '
                    f'"{projectarchive.shown(conflict.theirs, 60)}"')
        out.append(f"  {where}{key}{what}")
    if len(done.conflicts) > SHOWN_CONFLICTS:
        out.append(f"  and {len(done.conflicts) - SHOWN_CONFLICTS} more, in "
                   f"{MERGE_FOLDER}/{CONFLICTS}")
    out.append("Settle each, then delete merge/.")
    return out

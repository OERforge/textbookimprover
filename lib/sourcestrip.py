"""A part's own sources stripped of their metadata (convert.py
--strip-sources).

What lib/metastrip.py takes out of every output, taken out of the
author's files in src/<part>/ themselves, once, when asked: each file
stripped as a copy in the run's work folder, and only where the copy
differs is the original kept in originals/<part>/, by its path in the
part, and the copy put in its place. Windows' marks of a download
(name:Zone.Identifier, lib/zonemarks.py) are moved there too. Each change
is a row of originals/<part>/strip-record.csv.

A deck's sidecar rows key a picture by the start of its SHA-256
(media/<hash>, lib/pptxremediate.py), which a stripped picture changes:
each such key in the part's sidecars is changed to the new picture's, and
recorded.

The files are parsed in the sandbox, as a run's are: the run copies
them, as bytes, into its work folder (prepare), strips the copies there
in a program of their own inside the sandbox (python3 sourcestrip.py
--inside FOLDER, strip_copies), and then, outside, where the sources
can be written, reads back only regular files it named itself, no link
followed, and puts each changed copy in its source's place (apply). What
the sandboxed program says is checked as text before it's used.

No link is followed and no dot name read; a file that can't be read is
left as it is, and said.
"""

import datetime
import hashlib
import json
import os
import re
import shutil
import zipfile

import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import metastrip  # noqa: E402
import sidecars  # noqa: E402
import stamps  # noqa: E402
import zonemarks  # noqa: E402

RECORD = "strip-record.csv"
FIELDS = ("date", "file", "inside", "what", "sha256 before", "sha256 after")
KEY = re.compile(r"(?<![0-9a-f])media/([0-9a-f]{16})(?![0-9a-f])")
DIGEST = re.compile(r"[0-9a-f]{64}")
JOB, RESULT, COPIES = "job.json", "result.json", "files"


class Stop(Exception):
    """Why the sources can't be stripped, as a sentence."""


def sha256(path=None, data=None):
    digest = hashlib.sha256()
    if data is not None:
        digest.update(data)
    else:
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                digest.update(block)
    return digest.hexdigest()


def within(folder, path):
    folder, path = os.path.realpath(folder), os.path.realpath(path)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def files(sources):
    """[(path from sources, path)] of every file the strip reads, and
    [(path from sources, path)] of every mark of a download, no link and
    no dot name followed, sorted."""
    found, marks = [], []
    for root, dirs, names in os.walk(sources):
        dirs[:] = sorted(d for d in dirs if not stamps.skipped(d, True)
                         and not os.path.islink(os.path.join(root, d)))
        for name in sorted(names):
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            below = os.path.relpath(path, sources).replace(os.sep, "/")
            if name.endswith(zonemarks.SUFFIX) and not name.startswith("."):
                marks.append((below, path))
            elif not stamps.skipped(name) and metastrip.strippable(name):
                found.append((below, path))
    return found, marks


def picture_changes(before, after, name):
    """{old SHA-256: new} of each picture a strip changed: the file's
    own, or each of a zip's pictures."""
    if name.lower().endswith(metastrip.PICTURE_EXTENSIONS):
        return {sha256(data=before): sha256(data=after)}
    changes = {}
    if not name.lower().endswith(metastrip.ZIP_EXTENSIONS):
        return changes
    import io
    import bags
    try:
        with zipfile.ZipFile(io.BytesIO(before)) as old, \
                zipfile.ZipFile(io.BytesIO(after)) as new:
            names = set(new.namelist())
            for info in old.infolist():
                if info.filename in names \
                        and info.filename.lower().endswith(metastrip.PICTURE_EXTENSIONS):
                    a, b = bags.read_member(old, info), bags.read_member(new, info.filename)
                    if a != b:
                        changes[sha256(data=a)] = sha256(data=b)
    except (KeyError, ValueError, *bags.UNREAD_ZIP):
        pass
    return changes


def keep(path, below, originals):
    """A file kept in originals before it changes or moves, under its path
    in the part, a later one beside an earlier one; the copy there
    already when it's the same."""
    kept = os.path.join(originals, *below.split("/"))
    # The nearest folder there is, links followed, inside the originals:
    # a link among them would have the copy written elsewhere.
    there = os.path.dirname(kept)
    while not os.path.lexists(there) and there != os.path.dirname(there):
        there = os.path.dirname(there)
    if not within(originals, there) and not within(there, originals):
        raise Stop(f"{os.path.dirname(kept)} leads out of the part's originals")
    if within(originals, there) and os.path.realpath(there) != os.path.realpath(originals) \
            and not os.path.isdir(there):
        raise Stop(f"{there} isn't a folder")
    number = 1
    while os.path.lexists(kept):
        if os.path.isfile(kept) and not os.path.islink(kept) and sha256(kept) == sha256(path):
            return kept
        number += 1
        kept = os.path.join(originals, *below.split("/")) + f".{number}"
    os.makedirs(os.path.dirname(kept), exist_ok=True)
    if not within(originals, os.path.dirname(kept)):
        raise Stop(f"{os.path.dirname(kept)} leads out of the part's originals")
    shutil.copy2(path, kept)
    return kept


def put(path, data):
    """A source's new bytes, or an open file's, in its place, all at once,
    its mode kept."""
    import projectpaths
    # A name no file has: a link planted under a fixed one would be
    # written through.
    handle, tmp = projectpaths.Project().temp_file(
        prefix="." + os.path.basename(path)[:40] + ".", suffix=".strip", beside=path)
    try:
        with os.fdopen(handle, "wb") as fh:
            if isinstance(data, bytes):
                fh.write(data)
            else:
                data.seek(0)
                shutil.copyfileobj(data, fh, 1 << 20)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)


def rekey(sidecar_folder, changes):
    """Each media/<hash> key in the part's sidecars whose picture the
    strip changed given the new picture's; [(sidecar, old key, new key)],
    and [sidecar] of those that couldn't be read as UTF-8 and were left."""
    short = {old[:16]: new[:16] for old, new in changes.items() if old[:16] != new[:16]}
    done, left = [], []
    if not short or not os.path.isdir(sidecar_folder) or os.path.islink(sidecar_folder):
        return done, left
    for name in sorted(os.listdir(sidecar_folder)):
        path = os.path.join(sidecar_folder, name)
        if not name.lower().endswith(".csv") or name.startswith(".") \
                or os.path.islink(path) or not os.path.isfile(path):
            continue
        with open(path, "rb") as fh:
            data = fh.read()
        bom = data.startswith(b"\xef\xbb\xbf")
        try:
            text = data[3 if bom else 0:].decode("utf-8")
        except UnicodeDecodeError:
            if KEY.search(data.decode("latin-1")):
                left.append(name)
            continue
        found = []

        def swap(m):
            if m.group(1) in short:
                found.append((m.group(0), "media/" + short[m.group(1)]))
                return "media/" + short[m.group(1)]
            return m.group(0)
        new = KEY.sub(swap, text)
        if new != text:
            put(path, (b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8"))
            for old, now in found:
                if (name, old, now) not in done:
                    done.append((name, old, now))
    return done, left


# What the sandboxed program's result may be, and how much larger than
# its original a stripped copy may be (copy_most): the strip takes out;
# saving a PDF again can make it somewhat larger, never this much.
RESULT_MOST = 64 << 20
COPY_SLACK = 16 << 20


def copy_most(original):
    """The most a stripped copy of the file at original is read back as."""
    try:
        return 2 * os.path.getsize(original) + COPY_SLACK
    except OSError:
        return COPY_SLACK


def open_regular(path, folder, most=RESULT_MOST):
    """A file open to read, only when it's a regular file in folder itself,
    no link followed to it or to folder, and no longer than most; None
    otherwise."""
    if os.path.islink(folder) or not os.path.isdir(folder) \
            or os.path.realpath(os.path.dirname(path)) != os.path.realpath(folder):
        return None
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None
    import stat
    status = os.fstat(handle)
    if not stat.S_ISREG(status.st_mode) or status.st_size > most:
        os.close(handle)
        return None
    return os.fdopen(handle, "rb")


def read_regular(path, folder, most=RESULT_MOST):
    """open_regular's file, read whole, or None."""
    fh = open_regular(path, folder, most)
    if fh is None:
        return None
    with fh:
        data = fh.read(most + 1)
    return data if len(data) <= most else None


def digest_of(fh):
    """An open file's SHA-256, read from its start a piece at a time."""
    digest = hashlib.sha256()
    fh.seek(0)
    for block in iter(lambda: fh.read(1 << 20), b""):
        digest.update(block)
    return digest.hexdigest()


def held(work, under):
    """Stop where work isn't its own folder under under (the project's
    output/work/), made where it isn't: a link at work or at any folder
    between, or a real path elsewhere, would have the folder removed and
    written be another, a part's sources among them. With under None,
    work itself is held not to be a link."""
    if under is None:
        if os.path.islink(work):
            raise Stop(f"{work} is a link")
        return
    below = os.path.relpath(work, under)
    if below == os.curdir or below.split(os.sep)[0] == os.pardir or os.path.isabs(below):
        raise Stop(f"{work} isn't a folder of {under}")
    here = under
    for name in [None] + below.split(os.sep):
        here = here if name is None else os.path.join(here, name)
        if os.path.islink(here):
            raise Stop(f"{here} is a link, where the run keeps a folder of its own")
    if os.path.realpath(os.path.dirname(work)) != os.path.join(
            os.path.realpath(under), os.path.dirname(below)).rstrip(os.sep):
        raise Stop(f"{work} isn't inside {under}")


def _removed(work, under):
    """work taken away, once it's held to be its own folder (held)."""
    held(work, under)
    shutil.rmtree(work, ignore_errors=True)


def prepare(sources, work, level, keep_list, under=None, looking=False):
    """The part's files to strip copied, as bytes, into work's files/,
    with the job the sandboxed program reads; [(path from sources, path,
    the copy's name)] and the marks of a download (files). under is the
    folder work must be its own folder in (held), which nothing is removed
    through. looking: nothing is to change, so a video or a sound, which
    may be of any size, isn't copied, but read where it is, as the job
    says ("there")."""
    found, marks = files(sources)
    _removed(work, under)
    copies = os.path.join(work, COPIES)
    os.makedirs(copies)
    listed, there = [], {}
    for number, (below, path) in enumerate(found):
        name = f"{number}{os.path.splitext(path)[1].lower()}"
        if looking and metastrip.is_medium(name):
            there[name] = os.path.abspath(path)
        else:
            shutil.copyfile(path, os.path.join(copies, name), follow_symlinks=False)
        listed.append((below, path, name))
    with open(os.path.join(work, JOB), "w", encoding="utf-8") as fh:
        json.dump({"level": level, "keep": list(keep_list),
                   "files": [name for _b, _p, name in listed], "there": there}, fh)
    return listed, marks


def strip_copies(work):
    """The sandboxed part: each copy the job names stripped in place, and
    what went and which pictures changed written to the result."""
    with open(os.path.join(work, JOB), encoding="utf-8") as fh:
        job = json.load(fh)
    result = {}
    for name in job["files"]:
        path = os.path.join(work, COPIES, os.path.basename(name))
        changes = {}
        if name in job.get("there", {}):
            said = metastrip.strip_file(job["there"][name], "report", job["keep"])
        elif metastrip.is_medium(name):
            said = metastrip.strip_file(path, job["level"], job["keep"])
        else:
            with open(path, "rb") as fh:
                before = fh.read()
            said = metastrip.strip_file(path, job["level"], job["keep"])
            with open(path, "rb") as fh:
                after = fh.read()
            changes = picture_changes(before, after, name) if after != before else {}
        result[name] = {"said": [[member, list(removed)] for member, removed in said],
                        "left": [(f"{member}: " if member else "") + what
                                 for member, removed in said for what in removed
                                 if isinstance(what, metastrip.Left)],
                        "goes": any(not isinstance(what, metastrip.Left)
                                    for _member, removed in said for what in removed),
                        "changes": changes}
    with open(os.path.join(work, RESULT), "w", encoding="utf-8") as fh:
        json.dump(result, fh)


def _text(value, limit=500):
    return "".join(ch for ch in str(value) if ch.isprintable())[:limit]


def _said(entry):
    """What the sandboxed program says of a copy, as text: [(member, [what
    went])], and {old: new} of its pictures' SHA-256."""
    said, changes = [], {}
    if not isinstance(entry, dict):
        return said, changes
    for item in entry.get("said") or []:
        if isinstance(item, list) and len(item) == 2 and isinstance(item[1], list):
            said.append((_text(item[0]), [_text(w) for w in item[1][:50]]))
    found = entry.get("changes")
    if isinstance(found, dict):
        changes = {k: v for k, v in found.items() if isinstance(k, str) and isinstance(v, str)
                   and DIGEST.fullmatch(k) and DIGEST.fullmatch(v)}
    return said, changes


def _left(entry):
    """What the sandboxed program says a copy keeps (metastrip.Left), as
    text."""
    left = entry.get("left") if isinstance(entry, dict) else None
    return [_text(what) for what in left[:50]] if isinstance(left, list) else []


def apply(listed, marks, work, originals, sidecar_folder, under=None):
    """Outside the sandbox: each copy the strip changed put in its
    source's place, the original kept in originals first; each mark of a
    download moved there; the sidecars' keys of a changed picture given
    the new one's; each change a row of the record. A dict of what was
    done: "files" [(path, what went)], "left" [(path, why)], a file in
    both where a part of it keeps what it came with, "marks"
    [path], "keys" [(sidecar, old, new)], "unkeyed" [sidecar]. work is
    taken away after, held under under (prepare)."""
    if os.path.lexists(originals) and (os.path.islink(originals)
                                       or not os.path.isdir(originals)):
        raise Stop(f"{originals} isn't a folder of the project's own")
    copies = os.path.join(work, COPIES)
    raw = read_regular(os.path.join(work, RESULT), work)
    try:
        result = json.loads(raw.decode("utf-8")) if raw is not None else None
    except (UnicodeDecodeError, ValueError):
        result = None
    if not isinstance(result, dict):
        raise Stop("the strip, in the sandbox, left no result to read")
    rows, done, left, moved, changes = [], [], [], [], {}
    today = datetime.date.today().isoformat()
    for below, path, name in listed:
        said, changed = _said(result.get(name))
        after = open_regular(os.path.join(copies, name), copies, copy_most(path))
        if after is None:
            left.append((below, "not stripped: its copy couldn't be read back"))
            continue
        with after:
            kept = _left(result.get(name))
            if kept:
                left.append((below, kept[0] + (f" (and {len(kept) - 1} more)"
                                               if kept[1:] else "")))
            was, now = sha256(path), digest_of(after)
            if now == was:
                continue
            keep(path, below, originals)
            put(path, after)
        changes.update(changed)
        what = []
        for member, removed in said or [("", ["changed"])]:
            what.append((member, "; ".join(removed)))
            rows.append({"date": today, "file": below, "inside": member,
                         "what": "; ".join(removed), "sha256 before": was,
                         "sha256 after": now})
        done.append((below, what))
    for below, path in marks:
        mark = zonemarks.read_mark(path) or {"zone": None, "address": "", "referrer": ""}
        digest = sha256(path)
        keep(path, below, originals)
        os.remove(path)
        moved.append(below)
        what = "Windows' mark of a download, moved here: " + zonemarks.zone_name(mark["zone"]) \
            + (f", from {mark['address']}" if mark["address"] else "")
        rows.append({"date": today, "file": below, "inside": "", "what": what,
                     "sha256 before": digest, "sha256 after": ""})
    keys, unkeyed = rekey(sidecar_folder, changes)
    for name, old, new in keys:
        rows.append({"date": today, "file": "sidecars/" + name, "inside": "",
                     "what": f"key {old} now {new}, its picture stripped",
                     "sha256 before": "", "sha256 after": ""})
    if rows:
        os.makedirs(originals, exist_ok=True)
        record = os.path.join(originals, RECORD)
        if os.path.islink(record):
            raise Stop(f"{record} is a link")
        new = not os.path.exists(record)
        with open(record, "a", encoding="utf-8", newline="") as fh:
            # Guarded against a spreadsheet's formulas, as every CSV a
            # run writes for a person is: a file's name is the book's.
            writer = sidecars.csv_writer(fh)
            if new:
                writer.writerow(FIELDS)
            writer.writerows([row[field] for field in FIELDS] for row in rows)
    _removed(work, under)
    return {"files": done, "left": left, "marks": moved, "keys": keys, "unkeyed": unkeyed}


def would_strip(sources, work, level, keep_list, run=None, under=None):
    """What stripping the part's sources at the level would take out of
    them, nothing changed: [(path from sources, [(member, what would
    go)])], for each file whose copy the strip changed. The copies are
    stripped as strip_sources strips them, in the sandbox where run is
    given, and removed after; under as prepare's. A video or a sound isn't
    copied at private: what it says of itself is read where it is."""
    listed, _marks = prepare(sources, work, level, keep_list, under, looking=level == "private")
    try:
        if run is None:
            strip_copies(work)
        else:
            code = run([sys.executable, os.path.abspath(__file__), "--inside",
                        os.path.realpath(work)])
            if code != 0:
                raise Stop(f"the strip, in the sandbox, stopped (exit status {code})")
        copies = os.path.join(work, COPIES)
        raw = read_regular(os.path.join(work, RESULT), work)
        try:
            result = json.loads(raw.decode("utf-8")) if raw is not None else None
        except (UnicodeDecodeError, ValueError):
            result = None
        if not isinstance(result, dict):
            raise Stop("the strip, in the sandbox, left no result to read")
        found = []
        for below, path, name in listed:
            said, _changed = _said(result.get(name))
            if level == "private" and metastrip.is_medium(name):
                entry = result.get(name)
                if not isinstance(entry, dict) or entry.get("goes") is not True:
                    continue
            else:
                after = open_regular(os.path.join(copies, name), copies, copy_most(path))
                if after is None:
                    continue
                with after:
                    if digest_of(after) == sha256(path):
                        continue
            found.append((below, [(member, "; ".join(removed)) for member, removed in said]
                          or [("", "changed")]))
        return found
    finally:
        _removed(work, under)


def strip_sources(sources, originals, sidecar_folder, work, level, keep_list, run=None,
                  under=None):
    """The part's sources stripped at the level, each original kept in
    originals and each mark of a download moved there (apply's dict). run
    runs the sandboxed program, a command list, and gives its exit code;
    without it the copies are stripped here. under as prepare's."""
    listed, marks = prepare(sources, work, level, keep_list, under)
    if run is None:
        strip_copies(work)
    else:
        code = run([sys.executable, os.path.abspath(__file__), "--inside",
                    os.path.realpath(work)])
        if code != 0:
            raise Stop(f"the strip, in the sandbox, stopped (exit status {code})")
    return apply(listed, marks, work, originals, sidecar_folder, under)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--inside":
        strip_copies(sys.argv[2])
    else:
        sys.exit("sourcestrip.py --inside FOLDER: convert.py --strip-sources runs it.")

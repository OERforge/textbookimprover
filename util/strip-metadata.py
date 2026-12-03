#!/usr/bin/env python3
"""
strip-metadata.py -- take the metadata about the people who made them
out of pictures, PDFs, and Office and OpenDocument files, outside any
project: the strip a run gives a book's outputs (project.strip_metadata,
lib/metastrip.py), for files of your own.

    python3 util/strip-metadata.py --level report photos/       # say what it would take
    python3 util/strip-metadata.py photos/ -o stripped/        # stripped copies
    python3 util/strip-metadata.py cover.jpg talk.pptx --in-place
    python3 util/strip-metadata.py photos/ -o stripped/ --keep gps --level bare

Each PATH is a file or a folder; a folder's files are read below it, no
link followed and no name starting with a dot. Only the files the strip
reads are taken: JPEG, PNG, GIF, WebP, and TIFF pictures (a TIFF is named
and left as it is); PDFs; and Word, PowerPoint, Excel, OpenDocument,
EPUB, and other zip files whose pictures it strips (lib/metastrip.py has
the list). Anything else is passed over.

THE LEVELS

  report   nothing written: what private would take out, listed.
  private  the default: kept are a picture's color profile, orientation,
           and resolution; its rights, license, and credit; its creator;
           and its description and alt text. --keep adds a category
           (gps, software, timestamps, device) or an EXIF field by name,
           as project.keep_metadata does.
  bare     only what a picture needs to be drawn as it is.

A PDF saved by appending to it holds its earlier revisions, which a
reader can recover; at private and bare it's written whole, which leaves
them out, unless it's signed or encrypted, which a rewrite would break:
that's left whole and said.

WHERE IT WRITES

With -o OUT, a copy of each file the strip reads goes into OUT, stripped
or not: a file given by name at OUT's top, and a folder's files at their
paths below OUT/<the folder's name>/. OUT may be there already, but
nothing in it is written over: a name that's there stops it, before
anything is written. With --in-place each file that changed is replaced
by its stripped copy, and nothing else is touched; keep a copy of
anything you might want back. --level report takes neither.

THE SANDBOX

Pictures and documents from elsewhere are untrusted. They're read in a
sandbox, as a run reads a book: copied, as bytes, into a work folder,
stripped there by a program that can write nothing else and reach no
network (bubblewrap, or Landlock where bubblewrap doesn't work), and only
then read back, as regular files the copy named itself. With neither,
it stops, unless --no-sandbox, which strips them in this program.

Prints one line for each file the strip changed, or at report would
change, with what went; exit 0, 1 where any file couldn't be read, or 2
where nothing was stripped (a bad option, a name OUT has, no sandbox).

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

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(os.path.dirname(HERE), "lib")
sys.path.insert(0, LIB)

import metastrip  # noqa: E402
import projectpaths  # noqa: E402
import sandbox  # noqa: E402
import sourcestrip  # noqa: E402
import stamps  # noqa: E402

# How long the sandboxed strip may take, in seconds.
TIMEOUT = 3600


class Stop(Exception):
    """Why nothing was stripped, as a sentence."""


def found(paths):
    """[(name below OUT, path)] of each file the strip reads among paths: a
    file by its own name, a folder's files below the folder's name, no
    link followed and no dot name read. A path that isn't there, is a
    link, or is a file the strip doesn't read stops it."""
    out = []
    for given in paths:
        if os.path.islink(given):
            raise Stop(f"{given} is a link; give the file or folder it leads to.")
        if os.path.isfile(given):
            if not metastrip.strippable(given):
                raise Stop(f"{given} isn't a file the strip reads (a picture, a PDF, or an "
                           "Office, OpenDocument, or other zip file).")
            out.append((os.path.basename(given), given))
        elif os.path.isdir(given):
            top = os.path.basename(os.path.normpath(os.path.abspath(given)))
            for root, dirs, names in os.walk(given):
                dirs[:] = sorted(d for d in dirs if not stamps.skipped(d, True)
                                 and not os.path.islink(os.path.join(root, d)))
                for name in sorted(names):
                    path = os.path.join(root, name)
                    if os.path.islink(path) or not os.path.isfile(path) \
                            or stamps.skipped(name) or not metastrip.strippable(name):
                        continue
                    below = os.path.relpath(path, given).replace(os.sep, "/")
                    out.append((f"{top}/{below}", path))
        else:
            raise Stop(f"{given} isn't a file or a folder.")
    names = {}
    for name, path in out:
        if name in names and os.path.realpath(names[name]) != os.path.realpath(path):
            raise Stop(f"{names[name]} and {path} would both be {name}; strip them apart.")
        names[name] = path
    seen, unique = set(), []
    for name, path in out:
        if name not in seen:
            seen.add(name)
            unique.append((name, path))
    return unique


def prepare(listed, work, level, keep):
    """Each file copied, as bytes, into work's files/, with the job
    sourcestrip.strip_copies reads; [(name, path, the copy's name)]."""
    copies = os.path.join(work, sourcestrip.COPIES)
    os.makedirs(copies)
    out = []
    for number, (name, path) in enumerate(listed):
        copy = f"{number}{os.path.splitext(path)[1].lower()}"
        shutil.copyfile(path, os.path.join(copies, copy), follow_symlinks=False)
        out.append((name, path, copy))
    with open(os.path.join(work, sourcestrip.JOB), "w", encoding="utf-8") as fh:
        json.dump({"level": level, "keep": list(keep), "files": [c for _n, _p, c in out]}, fh)
    return out


def readable():
    """What the strip reads beside the system's: Python's folders, which
    pikepdf is found in, and TextbookImprover's own; never the home folder
    or a folder holding it, nor a temporary folder others write in
    (sandbox.apart_shown)."""
    return sandbox.apart_shown(sandbox.python_folders() + [sandbox.OWN])


def python_path():
    """This Python's path, its first entry (this script's folder) aside,
    as the sandboxed strip's PYTHONPATH: the strip runs under this
    Python's real file, which a virtual environment's name for it leads
    to, so it's given the environment's packages (pikepdf's among them)
    by their folders' real paths, which the sandbox shows
    (sandbox.python_folders), ahead of the base installation's own."""
    return os.pathsep.join(os.path.realpath(p) for p in sys.path[1:]
                           if p and os.path.isabs(p) and os.path.isdir(p))


def strip_in_sandbox(work, sandboxed, command=None, kind=None):
    """Run sourcestrip.strip_copies on work: in bubblewrap, or under
    Landlock, or here with sandboxed false. command, in its place, and
    kind, the sandbox's: the unit suite's probe of the sandbox."""
    if command is None and not sandboxed:
        sourcestrip.strip_copies(work)
        return
    command = command or [os.path.realpath(sys.executable), os.path.join(LIB, "sourcestrip.py"),
                          "--inside", os.path.realpath(work)]
    kind, why = (kind, None) if kind else sandbox.available()
    if kind is None:
        raise Stop("Neither bubblewrap nor Landlock can be used here, so the files can't be "
                   f"kept from the rest of the computer as they're read ({why}); "
                   "--no-sandbox strips them without it.")
    home = os.path.join(work, "home")
    os.makedirs(home, exist_ok=True)
    env = dict(sandbox.kept_environment(), HOME=home, TMPDIR=home, PYTHONPATH=python_path())
    shown = readable()
    try:
        if kind == "bwrap":
            done = sandbox.apart(command, shown, work, env, TIMEOUT)
            code, err = done.returncode, done.stderr
        else:
            read = ["/usr", "/proc", "/dev/urandom", "/dev/random"] \
                + [os.path.join(os.sep, n) for n in sandbox.TOP_SYSTEM] \
                + sandbox.etc_shown() + shown
            writable = [os.path.realpath(work), "/dev/null"]
            process = subprocess.run(
                command, cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                text=True, start_new_session=True, timeout=TIMEOUT,
                preexec_fn=lambda: sandbox.landlock_restrict(read, writable))
            code, err = process.returncode, process.stderr
    except subprocess.TimeoutExpired:
        raise Stop("The strip took longer than it's given, so nothing was written.")
    if code != 0:
        last = [line for line in (err or "").splitlines() if line.strip()][-1:]
        raise Stop(f"The strip, in the sandbox, stopped (exit status {code}"
                   + (f": {sourcestrip._text(last[0], 200)}" if last else "") + "), so nothing "
                   "was written.")


def results(listed, work):
    """[(name, path, the stripped bytes or None where unread, [(member,
    what went)])], each read back as the module's description says."""
    copies = os.path.join(work, sourcestrip.COPIES)
    raw = sourcestrip.read_regular(os.path.join(work, sourcestrip.RESULT), work)
    try:
        result = json.loads(raw.decode("utf-8")) if raw is not None else None
    except (UnicodeDecodeError, ValueError):
        result = None
    if not isinstance(result, dict):
        raise Stop("The strip left no result to read, so nothing was written.")
    out = []
    for name, path, copy in listed:
        said, _changes = sourcestrip._said(result.get(copy))
        out.append((name, path, sourcestrip.read_regular(os.path.join(copies, copy), copies),
                    said))
    return out


def destination_problems(done, out):
    """The names OUT has already, or where it isn't a folder of its own."""
    if os.path.islink(out) or (os.path.exists(out) and not os.path.isdir(out)):
        return [f"{out} isn't a folder"]
    problems = []
    for name, _path, _data, _said in done:
        target = os.path.join(out, *name.split("/"))
        if os.path.lexists(target):
            problems.append(f"{target} is there already")
    return problems


def write_new(path, data):
    """data as a new file at path, its folders made, never a file or link
    that's there written over."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                     0o644)
    with os.fdopen(handle, "wb") as fh:
        fh.write(data)


def replace(path, data):
    """path replaced by data, through a new file beside it, with path's
    permissions."""
    mode = os.stat(path).st_mode & 0o7777
    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)),
                                         prefix=".strip-")
    try:
        with os.fdopen(handle, "wb") as fh:
            fh.write(data)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.remove(temporary)
        raise


def strip(paths, level="private", keep=(), out=None, in_place=False, sandboxed=True,
          say=print):
    """Strip paths as the module's description says; the exit code."""
    if level not in metastrip.LEVELS:
        raise Stop(f"--level is one of {', '.join(metastrip.LEVELS)}.")
    problems = metastrip.check_keep(keep)
    if problems:
        raise Stop("--keep: " + "; ".join(problems) + ".")
    if level == "report" and (out or in_place):
        raise Stop("--level report writes nothing; give neither -o nor --in-place.")
    if level != "report" and bool(out) == bool(in_place):
        raise Stop("Give -o OUT for stripped copies, or --in-place to replace the files "
                   "(or --level report to see what would go).")
    listed = found(paths)
    if not listed:
        say("Nothing here is a file the strip reads.")
        return 0
    work = tempfile.mkdtemp(prefix="ti-strip-")
    try:
        copies = prepare(listed, work, level, keep)
        strip_in_sandbox(work, sandboxed)
        done = results(copies, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if out:
        problems = destination_problems(done, out)
        if problems:
            raise Stop("Nothing was written: " + "; ".join(problems) + ".")
    unread, changed = 0, 0
    for name, path, data, said in done:
        with open(path, "rb") as fh:
            before = fh.read()
        if data is None:
            unread += 1
            say(f"{path}: not read; left as it is")
            continue
        notes = [f"{member + ': ' if member else ''}{'; '.join(went)}"
                 for member, went in said if went]
        if any("not read" in note for note in notes):
            unread += 1
        if level == "report":
            if notes:
                say(f"{path}: " + " | ".join(notes))
            continue
        if data != before:
            changed += 1
            say(f"{path}: " + (" | ".join(notes) or "changed"))
        elif notes:
            say(f"{path}: unchanged; " + " | ".join(notes))
        if out:
            write_new(os.path.join(out, *name.split("/")), data)
        elif data != before:
            replace(path, data)
    if level != "report":
        say(f"{changed} of {len(done)} file(s) changed"
            + (f", each written to {out}" if out else ", each replaced") + ".")
    return 1 if unread else 0


def main(argv=None):
    # A file's name reaches the messages: a control character in it is
    # shown as its escape, not acted on by the terminal.
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Take the metadata about the people who made them out of pictures, PDFs, "
                    "and Office and OpenDocument files, read in a sandbox.")
    parser.add_argument("paths", nargs="+", metavar="PATH", help="a file or a folder")
    parser.add_argument("-o", "--output", metavar="OUT", default=None,
                        help="write a copy of each file into OUT, stripped or not")
    parser.add_argument("--in-place", action="store_true",
                        help="replace each file that changed by its stripped copy")
    parser.add_argument("--level", default="private", choices=metastrip.LEVELS,
                        help="report, private (the default), or bare")
    parser.add_argument("--keep", action="append", default=[], metavar="WHAT",
                        help="with private, keep a category (gps, software, timestamps, "
                             "device) or an EXIF field by name; may be given again")
    parser.add_argument("--no-sandbox", action="store_true",
                        help="read the files in this program, with no sandbox around it")
    args = parser.parse_args(argv)
    try:
        return strip(args.paths, args.level, args.keep, args.output, args.in_place,
                     not args.no_sandbox)
    except Stop as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

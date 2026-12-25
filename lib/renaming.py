"""
renaming -- a book's pages given new names, every reference to them
following, and the files that hold them written: what adopt-pages.py
does to a converted book's pages, kept here for every script that gives
pages new names, since no script in bin/ imports another.

  - new_names(stems): {old: new} for each page whose name holds "--",
    which the split reserves for the pieces it writes;
  - rewrite(text, names, ext): every reference to a renamed page in a
    page's text follows it;
  - strip_provenance(text, ext): the split's record of where a page came
    from taken out of a page made a source;
  - rename_contents(node, names): a contents list naming the pages as
    they're named now;
  - read_below(top, path): a file's bytes read through no link;
  - NewFiles: the files to be written into a folder, each path checked
    before any is written, and each written as a new file through no
    link, so nothing already there is written over or through.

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

import os
import re
import stat
import unicodedata

import projectarchive
from projectpaths import Refused

PROVENANCE = ("source-page", "source-title", "page-part", "page-parent",
              "page-position")
PROVENANCE_META = re.compile(
    r'[ \t]*<meta\s+name="(?:' + "|".join(PROVENANCE) + r')"[^>]*>\s*?\n?',
    re.I)
PROVENANCE_YAML = re.compile(
    r"^(?:" + "|".join(PROVENANCE) + r"):.*\n(?:[ \t]+-.*\n|[ \t]+.*\n)*",
    re.M)
# The largest file read_below reads: a page or a picture of a book, not
# whatever a folder holds.
MOST_BYTES = 1 << 30


def new_names(stems):
    """{old: new} for every page whose name holds "--"."""
    taken, names = set(stems), {}
    for stem in sorted(stems):
        if "--" not in stem:
            continue
        base = re.sub(r"-{2,}", "-", stem)
        name, n = base, 2
        while name in taken:
            name, n = f"{base}-{n}", n + 1
        taken.add(name)
        names[stem] = name
    return names


def rewrite(text, names, ext):
    """References to renamed pages follow them. A name holds "--", so a
    match can't be part of an ordinary word; it must stand alone, before
    .html or .md and then a fragment, a query, or the end of the value."""
    if not names:
        return text
    pattern = re.compile(
        r"(?<![\w.-])(" + "|".join(re.escape(n) for n in
                                   sorted(names, key=len, reverse=True))
        + r")\.(html|md)(?=[#?\"')\s>]|$)")
    return pattern.sub(lambda m: names[m.group(1)] + "." + m.group(2), text)


def strip_provenance(text, ext):
    """The split's record of where a page came from taken out: its
    <meta> elements in an HTML page's head, its keys in a Markdown
    page's metadata."""
    if ext == ".html":
        head, sep, rest = text.partition("</head>")
        return PROVENANCE_META.sub("", head) + sep + rest
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end > 0:
            return "---\n" + PROVENANCE_YAML.sub(
                "", text[4:end + 1]) + text[end + 1:]
    return text


def rename_contents(node, names):
    """A contents list, or an entry of one, with each page renamed."""
    if isinstance(node, str):
        return names.get(node, node)
    if isinstance(node, list):
        return [rename_contents(n, names) for n in node]
    if isinstance(node, dict):
        out = dict(node)
        if "page" in out:
            out["page"] = names.get(str(out["page"]), out["page"])
        if "items" in out:
            out["items"] = rename_contents(out["items"], names)
        return out
    return node


def _key(path):
    """A path as a file system that ignores case, or tells forms of a
    letter apart only by their NFC form, would take it."""
    return unicodedata.normalize("NFC", path).casefold()


def read_below(top, path, most=MOST_BYTES):
    """The bytes of path, a relative path with / between names, under top,
    read through no link: a link on the way or at the file, or anything
    but a regular file, raises Refused, and so does a file over most."""
    if not projectarchive._safe_path(path):
        raise Refused(f"{projectarchive.shown(path)} isn't a path inside {top}.")
    here = top
    for name in path.split("/")[:-1]:
        here = os.path.join(here, name)
        if os.path.islink(here) or not os.path.isdir(here):
            raise Refused(f"{projectarchive.shown(path)} is reached through a link, or "
                          "something that isn't a folder, which isn't followed.")
    full = os.path.join(top, *path.split("/"))
    try:
        fd = os.open(full, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
    except OSError as error:
        raise Refused(f"{projectarchive.shown(path)} can't be read "
                      f"({error.strerror or error}); a link isn't followed.") from None
    # Asked before the file is made of it: fdopen raises for a folder.
    status = os.fstat(fd)
    if not stat.S_ISREG(status.st_mode):
        os.close(fd)
        raise Refused(f"{projectarchive.shown(path)} isn't a file.")
    with os.fdopen(fd, "rb") as fh:
        if status.st_size > most:
            raise Refused(f"{projectarchive.shown(path)} is larger than {most} bytes.")
        # Read by its own size, not most: Python makes room for what read
        # is asked for before it reads, which a memory limit counts.
        data = fh.read(status.st_size + 1)
        if len(data) > status.st_size:
            raise Refused(f"{projectarchive.shown(path)} changed as it was read.")
        return data


class NewFiles:
    """Files to be written under top, a folder: add() each, then write().
    Nothing is written until every path has been checked (problems()):
    each is a safe relative path, no two are one path to a file system
    that ignores case or a letter's form, none is both a file and a
    folder, and none is there already, in any case or form, or reached
    through a link. Each is then written as a new file (O_EXCL and
    O_NOFOLLOW), its folders made through no link, so nothing already
    there is written over or through."""

    def __init__(self, top):
        self.top = top
        self.files = {}

    def add(self, path, data):
        """Plan path, relative to top with / between names, to hold data,
        bytes or text (written as UTF-8)."""
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.files[path] = data

    def __len__(self):
        return len(self.files)

    def problems(self):
        """Why the files can't be written, each a message, or []."""
        found, seen = [], {}
        folders = set()
        for path in self.files:
            if not projectarchive._safe_path(path):
                found.append(f"{projectarchive.shown(path)} isn't a path to write")
                continue
            key = _key(path)
            if key in seen:
                found.append(f"{projectarchive.shown(path)} and "
                             f"{projectarchive.shown(seen[key])} would be one file where "
                             "a file system ignores case or a letter's form")
            seen[key] = path
            names = key.split("/")
            folders.update("/".join(names[:n]) for n in range(1, len(names)))
        for key, path in seen.items():
            if key in folders:
                found.append(f"{projectarchive.shown(path)} would be both a file and a "
                             "folder")
        listed = {}
        for path in sorted(seen.values()):
            here = self.top
            names = path.split("/")
            for at, name in enumerate(names):
                if here not in listed:
                    try:
                        listed[here] = {_key(n): n for n in os.listdir(here)}
                    except FileNotFoundError:
                        listed[here] = None
                    except OSError as error:
                        found.append(f"{projectarchive.shown(here)} can't be read "
                                     f"({error.strerror or error})")
                        listed[here] = None
                held = listed[here]
                if held is None:
                    break
                there = held.get(_key(name))
                below = os.path.join(here, there) if there else None
                if at == len(names) - 1:
                    if there:
                        found.append(f"{projectarchive.shown(path)} is there already"
                                     + ("" if there == name else
                                        f", as {projectarchive.shown(there)}"))
                    break
                if there is None:
                    break
                if os.path.islink(below) or not os.path.isdir(below):
                    found.append(f"{projectarchive.shown(path)} would be written through "
                                 f"{projectarchive.shown(os.path.relpath(below, self.top))},"
                                 " a link or a file")
                    break
                if there != name:
                    found.append(f"{projectarchive.shown(path)} would be written into "
                                 f"{projectarchive.shown(os.path.relpath(below, self.top))},"
                                 " a folder named in another case or form")
                    break
                here = below
        return found

    def write(self, nothing="Nothing was written."):
        """Write every file planned, or none: Refused, naming the first
        problem and how many there are, where any path can't be written.
        Returns how many were written."""
        found = self.problems()
        if found:
            more = f" (and {len(found) - 1} more)" if len(found) > 1 else ""
            raise Refused(f"{found[0]}{more}. {nothing}")
        for path in sorted(self.files):
            here = self.top
            for name in path.split("/")[:-1]:
                here = os.path.join(here, name)
                if os.path.islink(here):
                    raise Refused(f"{projectarchive.shown(path)} would be written through a "
                                  f"link. {nothing}")
                if not os.path.isdir(here):
                    os.mkdir(here)
            full = os.path.join(self.top, *path.split("/"))
            fd = os.open(full, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                         | getattr(os, "O_NOFOLLOW", 0), 0o644)
            with os.fdopen(fd, "wb") as out:
                out.write(self.files[path])
        return len(self.files)

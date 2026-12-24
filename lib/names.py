"""
names.py -- safe names for the files an output holds.

A page's name and an image's path travel into a manifest, an EPUB, and
an LMS as hrefs. Percent-encoding a space is correct and not enough: at
least one LMS takes the href literally and finds no file. So the files
an output holds get names that need no encoding, derived from the
source's names by one rule, applied identically in Python and in the
Lua filter that rewrites a page's references at render time. With
media.lowercase, the names a target copies files under are lowercased
too, the ASCII letters only, as Lua lowercases them.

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
import string

# What may stay: ASCII letters and digits, dot, underscore, hyphen, and
# the slash that separates directories. Everything else -- spaces, %,
# =, parentheses, non-ASCII letters -- becomes a hyphen, runs collapsed.
# safe-media.lua applies the same rule; keep the two together.
UNSAFE = re.compile(r"[^A-Za-z0-9._/-]+")


def _segment(part):
    part = UNSAFE.sub("-", part)
    part = re.sub(r"(?<!-)-+(?=\.)", "", part)      # no hyphen before an extension
    return part.strip("-") or "-"


def safe_path(path):
    """A path with every segment made safe; a directory stays one."""
    return "/".join(_segment(part) for part in path.split("/"))


ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def output_path(path, safe=True, lower=False):
    """The name a file a page names is copied under, beside the page: its
    safe name (safe_path) beside a page, its own beside a Markdown or
    AsciiDoc copy; lower, with media.lowercase, its ASCII letters
    lowercased."""
    path = safe_path(path) if safe else path
    return path.translate(ASCII_LOWER) if lower else path


def safe_stem(stem):
    """A page name: no slashes either."""
    return _segment(stem.replace("/", "-")) if stem.strip("/") else "page"


# The longest name a page or a resource is written under, in UTF-8's
# bytes: a file system takes 255, a run adds its own endings to a page's,
# and a name from an address, an EPUB, or a cartridge can be any length
# (one of 300 characters ended the unpacking in a traceback; measured,
# 2026-12-18 and 2026-12-23).
LONGEST_NAME = 180


def cut_stem(stem, extension, tail=""):
    """A stem cut, with tail put after it so two long names stay apart,
    where it and its extension pass LONGEST_NAME."""
    room = LONGEST_NAME - len(extension.encode("utf-8"))
    if len(stem.encode("utf-8")) <= room:
        return stem
    end = "-" + tail if tail else ""
    return stem.encode("utf-8")[:max(room - len(end), 1)].decode("utf-8", "ignore") + end


def told_apart(stem, taken, numbers, fold=str):
    """stem, or, where it's taken, stem with the first number after it
    that isn't, and taken given it: how the unpackers tell apart two pages
    that come to one name. numbers, {a stem: the number its next search
    begins at}, is kept by the caller with taken, so a stem's number goes
    on from the last one given: begun at 2 each time, thousands of pages
    of one name cost their square (bags.written_stem). fold: what two
    names are compared by, str.lower where case can't tell them apart."""
    n = numbers.get(fold(stem), 2)
    candidate = stem
    while fold(candidate) in taken:
        candidate, n = f"{stem}-{n}", n + 1
    numbers[fold(stem)] = n
    taken.add(fold(candidate))
    return candidate


def is_safe(path):
    return safe_path(path) == path


def case_match(base, path):
    """path, relative to base, found as a file system that ignores case
    finds it (macOS's and Windows's, where a book or a deck was likely
    made), a part at a time, where exactly one entry matches each part;
    or None. Each folder's entries are read once while it's unchanged
    (_listing), where each name looked for had read the folder again and
    compared every entry: a stranger's thousands of pictures that aren't
    there, in a folder of thousands of files, cost their product."""
    found, current = [], base
    for part in os.path.normpath(path).split(os.sep):
        if part in ("", "."):
            continue
        if part != "..":
            listing = _listing(current)
            if listing is None:
                return None
            entries, folded = listing
            if part not in entries:
                matches = folded.get(part.lower(), ())
                if len(matches) != 1:
                    return None
                part = matches[0]
        found.append(part)
        current = os.path.join(current, part)
    return os.path.join(*found) if found and os.path.isfile(current) else None


# _listing's folders, by path: what each was when read (its device, inode,
# times, and size), its entries, and its entries by their lowercase; the
# last 64.
_LISTINGS = {}


def _listing(folder):
    """(folder's entries as a set, {lowercase: [entries]}), read again
    whenever the folder's device, inode, modification or change time, or
    size differs from when it was read; None where it can't be read."""
    try:
        st = os.stat(folder)
    except OSError:
        return None
    seen = (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size)
    held = _LISTINGS.get(folder)
    if held is not None and held[0] == seen:
        return held[1]
    try:
        entries = os.listdir(folder)
    except OSError:
        return None
    folded = {}
    for e in entries:
        folded.setdefault(e.lower(), []).append(e)
    if len(_LISTINGS) >= 64:
        _LISTINGS.clear()
    _LISTINGS[folder] = (seen, (set(entries), folded))
    return _LISTINGS[folder][1]


# The schemes a writer fetches a picture by, // or not.
REMOTE_SCHEMES = ("http", "https", "ftp", "ftps", "sftp")


def by_url(ref):
    """Whether a page names ref by URL: "file" for a file: URL, which
    names a file by its full path; "remote" for one a writer fetches over
    the network (http:, https:, ftp:, and the rest with //, or // alone);
    None for a name of the book's, a drive's path (C:/...), and a URL
    that names no file to fetch (data:, mailto:, #...)."""
    ref = ref.strip()
    if re.match(r"^[a-zA-Z]:[\\/]", ref):
        return None
    if ref.startswith("//"):
        return "remote"
    scheme = re.match(r"^([a-zA-Z][\w+.-]*):", ref)
    if not scheme:
        return None
    name = scheme.group(1).lower()
    if name == "file":
        return "file"
    if name in REMOTE_SCHEMES or ref[len(name) + 1:].startswith("//"):
        return "remote"
    return None

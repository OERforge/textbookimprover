"""
knownattachments.py -- the files LaTeX attaches to a PDF that both
active-content options keep, known by their bytes: reading the list,
lib/known-attachments.yaml, and adding to it.

lib/activecontent.py keeps a file attached to a PDF's document (the
catalog's /AF) or listed in its name tree only where every embedded
file it holds has a digest this list has, under that entry's name,
type, relationship, and place (activecontent._is_known_file). The list
is TextbookImprover's own file, beside this one: it's read once a run,
and a list that doesn't read as one stops the run that needs it rather
than being taken as empty, which would strip LaTeX's own files from
every PDF.

util/known-attachments.py adds the files the installed LaTeX attaches
that aren't listed yet (append). An entry is never taken out.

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

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "known-attachments.yaml")

# Where a file hangs: the document's /AF, or the name tree.
PLACES = ("document", "names")
# The AFRelationship values of ISO 32000-2, 7.11.3.
RELATIONSHIPS = ("Source", "Data", "Alternative", "Supplement", "EncryptedPayload",
                 "FormData", "Schema", "Unspecified")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")
MIME = re.compile(r"[a-z0-9][a-z0-9.+-]{0,63}/[a-z0-9][a-z0-9.+-]{0,63}\Z")
KEYS = ("sha256", "name", "type", "relationship", "place", "from")
# The most of the list that's read.
LIMIT = 1024 * 1024


class Problem(Exception):
    """The list doesn't read as one; the message says where and why."""


def problems(entry):
    """What's wrong with one entry, as phrases; [] for a good one."""
    if not isinstance(entry, dict):
        return ["isn't a mapping"]
    found = []
    unknown = sorted(str(key) for key in entry if key not in KEYS)
    if unknown:
        found.append("has keys the list doesn't take: " + ", ".join(unknown))
    for key, pattern, what in (("sha256", DIGEST, "64 lowercase hexadecimal digits"),
                               ("name", NAME, "a plain file name"),
                               ("type", MIME, "a MIME type, as text/html")):
        value = entry.get(key)
        if not isinstance(value, str) or not pattern.match(value):
            found.append(f"its {key} isn't {what}")
    if entry.get("relationship") not in RELATIONSHIPS:
        found.append("its relationship isn't one of " + ", ".join(RELATIONSHIPS))
    if entry.get("place") not in PLACES:
        found.append("its place isn't document or names")
    if "from" in entry and not isinstance(entry["from"], str):
        found.append("its from isn't text")
    return found


def read(path=None):
    """The list's entries, each a mapping of KEYS, checked; Problem where
    the file can't be read, isn't YAML, has no list of files, or has an
    entry that problems() finds fault with, or a digest twice. path is
    PATH where it's not given."""
    path = path or PATH
    try:
        with open(path, "rb") as fh:
            data = fh.read(LIMIT + 1)
    except OSError as exc:
        raise Problem(f"{path} can't be read ({exc.strerror or exc})") from None
    return _entries(data, path)


def _entries(data, path):
    """read()'s checks, of the list's bytes, data; path names it."""
    import yaml
    if len(data) > LIMIT:
        raise Problem(f"{path} is more than {LIMIT // 1024} KB")
    try:
        document = yaml.load(data.decode("utf-8"), Loader=yaml.SafeLoader)
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise Problem(f"{path} isn't YAML ({exc})") from None
    entries = document.get("files") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise Problem(f"{path} has no list of files under files:")
    seen = set()
    for number, entry in enumerate(entries, 1):
        wrong = problems(entry)
        if not wrong and entry["sha256"] in seen:
            wrong = ["has a digest an earlier entry has"]
        if wrong:
            raise Problem(f"{path}, file {number}: " + "; ".join(wrong))
        seen.add(entry["sha256"])
    return entries


def table(entries):
    """{digest: (name, type, relationship, place)} of entries, type and
    relationship as PDF names (/text/html, /Supplement), as
    activecontent compares them."""
    return {entry["sha256"]: (entry["name"], "/" + entry["type"],
                              "/" + entry["relationship"], entry["place"])
            for entry in entries}


def entry_text(entry):
    """One entry as the list writes it, under files:. Every value is
    checked first (problems), and each is written as a JSON string, which
    YAML reads as the same string."""
    wrong = problems(entry)
    if wrong:
        raise Problem("an entry to add " + "; ".join(wrong))
    lines = []
    for number, key in enumerate(key for key in KEYS if key in entry):
        value = entry[key] if key in ("sha256", "relationship", "place") \
            else json.dumps(entry[key], ensure_ascii=False)
        lines.append(("  - " if number == 0 else "    ") + f"{key}: {value}\n")
    return "".join(lines)


def append(entries, path=None):
    """Add entries whose digests the list doesn't have to its end, its
    text otherwise as it was, and give back those added. The list is
    read and checked first, and written whole to a file beside it that
    then takes its place, so a run reading it meanwhile reads the old
    list or the new. path is PATH where it's not given."""
    import projectpaths
    path = path or PATH
    have = {entry["sha256"] for entry in read(path)}
    new = []
    for entry in entries:
        if entry["sha256"] not in have:
            have.add(entry["sha256"])
            new.append(entry)
    if not new:
        return []
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if text and not text.endswith("\n"):
        text += "\n"
    text += "".join(entry_text(entry) for entry in new)
    # Read back before it takes the list's place: each entry added, under
    # files: (where the list's text ends with another key, it wouldn't be).
    listed = {entry["sha256"] for entry in _entries(text.encode("utf-8"), path)}
    if any(entry["sha256"] not in listed for entry in new):
        raise Problem(f"{path} doesn't end with its list of files, so nothing was added")
    folder = os.path.dirname(os.path.abspath(path))
    handle, temporary = projectpaths.mkstemp(prefix=".known-attachments-", dir=folder)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(temporary, os.stat(path).st_mode & 0o777)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.remove(temporary)
        raise
    return new

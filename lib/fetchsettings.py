"""
fetchsettings -- project.fetch, the setting that says where a project's
files can be fetched from, and which address covers which file; for
packing a thin archive (pack-project.py --thin) and for fetching what a
project of one's own lacks (bin/fetch-project.py). Python and PyYAML
alone.

    import fetchsettings
    entries, problems = fetchsettings.entries(project)   # project.yaml's block
    fetchsettings.covering(entries, "src/book/media/fig1.png")
        # -> Source(url, member, commit), or None

THE SETTING

project.fetch is a list. Each entry names one file or one folder inside
the project, under src/ or upstream/, a book's content alone, and where
it can be fetched from:

  - a file at a URL: path, url, and sha256 where no manifest gives it;
  - a folder at a base address: folder, url ending in /, each file of the
    folder at the address and its path below the folder, the path's
    names percent-encoded (the files are those the project holds, or its
    manifest lists);
  - a folder from an archive at a URL, a zip or a tar: folder, archive,
    within (the folder inside the archive that is the project's folder,
    or nothing for its top), and digest where no manifest gives the
    files' hashes;
  - a folder from a repository at a commit, fetched with git: folder,
    repository (an https: address git fetches from), commit (the full
    hash, 40 or 64 hex digits), and within.

A file is covered by the first entry whose path is it or whose folder
holds it. No hash is needed where the project's manifest lists the file
(packing hashes what the project holds; fetching takes the manifest's
hashes), or for a repository's file, which the commit fixes. digest is
the SHA-256 of lines "<sha256>  <path>\\n", one for each file the
archive gives below within, sorted by path (contents_digest).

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
import hashlib
import os
import re
import unicodedata
import urllib.parse

import projectarchive

# Where an entry may point: a book's content, never the settings,
# sidecars/, or output/.
CONTENT_TOPS = ("src", "upstream")
COMMIT_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
KINDS = {
    "file": ({"path", "url"}, {"sha256"}),
    "folder": ({"folder", "url"}, set()),
    "archive": ({"folder", "archive"}, {"within", "digest"}),
    "repository": ({"folder", "repository", "commit"}, {"within"}),
}

Entry = collections.namedtuple("Entry", "kind where url within commit sha256 digest number")
Source = collections.namedtuple("Source", "url member commit")


def _kind(block):
    if "repository" in block:
        return "repository"
    if "archive" in block:
        return "archive"
    if "path" in block:
        return "file"
    return "folder"


def _inside(value):
    """value as a path from the project's top under CONTENT_TOPS, in NFC
    with / between names, or None where it isn't one."""
    if not isinstance(value, str):
        return None
    text = unicodedata.normalize("NFC", value.replace("\\", "/")).strip("/")
    names = text.split("/")
    if not text or any(n in ("", ".", "..") or n.startswith(".") for n in names) \
            or names[0] not in CONTENT_TOPS or len(names) < 2 \
            or not text.isprintable():
        return None
    return text


def _within(value):
    if value in (None, ""):
        return ""
    if not isinstance(value, str):
        return None
    text = value.replace("\\", "/").strip("/")
    if not text:
        return ""
    return text + "/" if projectarchive._safe_path(text) else None


def entries(project):
    """(entries, problems) for project.fetch in project, the project.yaml
    block: each Entry as the module's description has it, in order."""
    found, problems = [], []
    listed = project.get("fetch") if isinstance(project, dict) else None
    if listed in (None, []):
        return found, problems
    if not isinstance(listed, list):
        return found, ["project.fetch is a list of where the project's files can be fetched "
                       "from."]
    for number, block in enumerate(listed, 1):
        what = f"project.fetch's entry {number}"
        if not isinstance(block, dict):
            problems.append(f"{what} isn't a block (path and url, or folder and url, "
                            "archive, or repository).")
            continue
        kind = _kind(block)
        needed, optional = KINDS[kind]
        missing = sorted(needed - set(block))
        unknown = sorted(set(block) - needed - optional)
        if missing:
            problems.append(f"{what} names no {', '.join(missing)}.")
        if unknown:
            problems.append(f"{what} has {', '.join(map(str, unknown))}, which a "
                            f"{kind} entry doesn't take; it takes "
                            f"{', '.join(sorted(needed | optional))}.")
        if missing or unknown:
            continue
        where = _inside(block["path"] if kind == "file" else block["folder"])
        if where is None:
            problems.append(f"{what}'s {'path' if kind == 'file' else 'folder'} isn't a path "
                            "inside the project under src/ or upstream/, written from its top, "
                            "with no '..' and no name beginning with a dot: only a book's "
                            "content is fetched, never its settings or sidecars.")
            continue
        url = block.get("url") or block.get("archive") or block.get("repository")
        problem = projectarchive.url_problem(url)
        if problem:
            problems.append(f"{what}'s address {problem}.")
            continue
        if kind == "folder" and not url.endswith("/"):
            problems.append(f"{what} is a folder at a base address, which ends in /.")
            continue
        if kind == "repository" and not url.lower().startswith("https://"):
            problems.append(f"{what}'s repository isn't an https: address.")
            continue
        within = _within(block.get("within"))
        if within is None or (kind == "repository" and projectarchive.dashed(within)):
            problems.append(f"{what}'s within isn't a folder's path inside the archive or "
                            "repository, with no '..'"
                            + (" and, in a repository, no name beginning with -" if kind ==
                               "repository" else "") + ".")
            continue
        commit = block.get("commit")
        if kind == "repository" and not (isinstance(commit, str) and COMMIT_RE.match(commit)):
            problems.append(f"{what}'s commit isn't a commit's full hash, 40 or 64 lowercase "
                            "hex digits: a branch or a tag moves, and a short hash isn't "
                            "fetched by git.")
            continue
        sha256 = block.get("sha256")
        if sha256 is not None and not (isinstance(sha256, str) and SHA256_RE.match(sha256)):
            problems.append(f"{what}'s sha256 isn't 64 lowercase hex digits.")
            continue
        digest = block.get("digest")
        if digest is not None and not (isinstance(digest, str) and DIGEST_RE.match(digest)):
            problems.append(f"{what}'s digest isn't sha256: and 64 lowercase hex digits.")
            continue
        found.append(Entry(kind, where if kind == "file" else where + "/", url, within,
                           commit, sha256, digest, number))
    return found, problems


def covers(entry, path):
    """Whether entry covers path, a path from the project's top."""
    return path == entry.where if entry.kind == "file" else path.startswith(entry.where)


def first(entries_, path):
    """The first of entries_ covering path, which it's fetched by, or None."""
    for entry in entries_:
        if covers(entry, path):
            return entry
    return None


def covering(entries_, path):
    """The Source of the first of entries_ covering path, or None."""
    entry = first(entries_, path)
    return None if entry is None else source(entry, path)


def source(entry, path):
    """Where entry fetches path from, as a Source."""
    if entry.kind == "file":
        return Source(entry.url, None, None)
    rest = path[len(entry.where):]
    if entry.kind == "folder":
        return Source(entry.url + urllib.parse.quote(rest, safe="/"), None, None)
    return Source(entry.url, entry.within + rest,
                  entry.commit if entry.kind == "repository" else None)


def path_in_project(entry, member):
    """The project's path for member, a file's path in entry's archive or
    repository, or None where it lies outside within."""
    if not member.startswith(entry.within):
        return None
    return entry.where + member[len(entry.within):]


def contents_digest(files):
    """digest's form: sha256: and the SHA-256 of "<sha256>  <path>\\n"
    for each of files, {path: sha256}, sorted by path's bytes."""
    one = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.encode("utf-8")):
        one.update(f"{files[path]}  {path}\n".encode("utf-8"))
    return "sha256:" + one.hexdigest()


# A part whose from names a repository's address and commit: the commit's
# files, fetched by bin/fetch-project.py, and its record.
FETCHED = ("output", "work", "fetched")

# A commit's full hash.
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def fetched_folder(top, part):
    """Where a part's repository is fetched to: output/work/fetched/<part>/."""
    return os.path.join(top, *FETCHED, part)


def fetched_record(top, part):
    return os.path.join(top, *FETCHED, part + ".yaml")


def _fetched(top, part):
    """What the record of a part's fetch says, a dict, or None where the
    fetch isn't there, or can't be read."""
    record = fetched_record(top, part)
    if not os.path.isfile(record) or os.path.islink(record) \
            or not os.path.isdir(fetched_folder(top, part)) \
            or os.path.islink(fetched_folder(top, part)):
        return None
    try:
        said = projectarchive.read_yaml(record, "a fetch's record")
    except projectarchive.Problem:
        return None
    return said if isinstance(said, dict) else None


def fetched_commit(top, part):
    """The commit output/work/fetched/<part>/ holds, as its record says,
    or None."""
    commit = (_fetched(top, part) or {}).get("commit")
    return commit if isinstance(commit, str) and COMMIT.fullmatch(commit) else None


def repository_current(top, part, address, commit):
    """Whether output/work/fetched/<part>/ holds address's commit, as its
    record says."""
    said = _fetched(top, part)
    return said is not None and said.get("address") == address \
        and said.get("commit") == commit

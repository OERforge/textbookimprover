"""
unpacking -- what unpack-epub.py and unpack-site.py both write: a
project.yaml holding a book's metadata and its outline as contents, and
unpack-report.csv. Standard library only.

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

import sidecars
import projectpaths

P = projectpaths.of


def xml_name(text):
    """A project identifier has to be an XML name with no colon; a
    package's is usually a URL or a UUID."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "-",
                  re.sub(r"^[a-z]+:/*", "", text.strip())).strip("-.")
    return name if re.match(r"[A-Za-z_]", name or "") else "book-" + name


def yaml_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def contents_tree(outline, names, notes):
    """The navigation's entries as a contents tree. An entry that names a
    page is that page; one with entries beneath it is a group, opened by
    its own page when it has one. An entry that points inside a page
    (a fragment, after the page has already been named) is not a page
    and is reported: that is the split's work."""
    tree, stack, seen, inside = [], [], set(), 0
    for depth, title, path, fragment in outline:
        page = names.get(path)
        if page is None or page in seen:
            if page is not None:
                inside += 1
            node = {"title": title, "items": []}
        else:
            seen.add(page)
            node = {"title": title, "page": page, "items": []}
        del stack[depth:]
        (stack[-1]["items"] if stack else tree).append(node)
        stack.append(node)
    if inside:
        notes.append(("navigation", "entries-inside-pages",
                      f"{inside} navigation entries point inside a page "
                      "already named; pages.split_level in conversion.yaml "
                      "cuts a page at its headings"))

    def prune(nodes):
        out = []
        for node in nodes:
            node["items"] = prune(node["items"])
            if "page" in node or node["items"]:
                out.append(node)
        return out
    return prune(tree), seen


def write_contents(nodes, lines, indent, flagged, top=True):
    """No group around the whole book: it would push every page a level
    down in the cartridge and the EPUB's contents. An entry may say its
    role and type, and an entry with generate is a page the run writes
    (a contents page), under name."""
    pad = " " * indent
    for node in nodes:
        page, items = node.get("page"), node.get("items") or []
        extra = [f"{pad}  {key}: {node[key]}" for key in ("role", "type")
                 if node.get(key)]
        if node.get("generate"):
            lines.append(f"{pad}- generate: {node['generate']}")
            if node.get("name"):
                lines.append(f"{pad}  name: {node['name']}")
            lines.append(f"{pad}  title: {yaml_string(node['title'])}")
            lines += extra
        elif items:
            lines.append(f"{pad}- title: {yaml_string(node['title'])}")
            if node.get("role"):
                lines.append(f"{pad}  role: {node['role']}")
            lines.append(f"{pad}  items:")
            if page:
                lines.append(f"{pad}    - page: {page}")
                lines.append(f"{pad}      title: {yaml_string(node['title'])}")
                if node.get("type"):
                    lines.append(f"{pad}      type: {node['type']}")
            write_contents(items, lines, indent + 4, flagged, False)
        else:
            lines.append(f"{pad}- page: {page}" + (
                "        # " + flagged[page] if page in flagged else ""))
            lines.append(f"{pad}  title: {yaml_string(node['title'])}")
            lines += extra


def project_yaml(source, meta, tree, flagged, unnamed, title):
    """project.yaml's text. meta holds lists under title, language,
    creator, identifier, publisher, description."""
    lines = ["# Written by " + source + "; yours to edit.", "project:",
             "  identifier: " + xml_name((meta.get("identifier") or [title])[0]),
             "  title: " + yaml_string(title),
             "  language: " + yaml_string((meta.get("language") or ["en"])[0])]
    for key in ("description", "publisher"):
        if meta.get(key):
            lines.append(f"  {key}: " + yaml_string(meta[key][0]))
    if meta.get("creator"):
        lines.append("  authors:")
        lines += ["    - " + yaml_string(a) for a in meta["creator"]]
    lines += ["  contents:"]
    write_contents(tree, lines, 4, flagged)
    for page in unnamed:
        lines.append(f"    - page: {page}" + (
            "        # " + flagged[page] if page in flagged else ""))
    return "\n".join(lines) + "\n"


def outside_folder(relative):
    """True where relative, a path below the book's folder made from an
    archive's own names (an EPUB's manifest, a cartridge's resources),
    would land outside that folder: an absolute path, a drive, a NUL, or
    a .. among its parts, a backslash read as a slash as Windows reads
    one. The rule convert.py's extract_zip refuses an entry by."""
    name = str(relative).replace("\\", "/")
    return (not name or name.startswith("/") or "\0" in name
            or re.match(r"^[A-Za-z]:", name) is not None
            or ".." in name.split("/"))


def write_file(out, relative, data):
    """data, bytes, written to relative below the book's folder out, the
    file itself opened through no link; returns its path. A path
    outside_folder refuses raises ValueError, so an unpacker that didn't
    ask first writes nothing outside the folder."""
    if outside_folder(relative):
        raise ValueError(f"{relative} would land outside the book's folder")
    dest = P(out).source(*str(relative).split("/"))
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    flags = (os.O_WRONLY | os.O_CREAT | os.O_TRUNC
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(os.open(dest, flags, 0o666), "wb") as fh:
        fh.write(data)
    return dest


# What an unpacker takes from an archive: generous for a book, and short
# of filling a disk or the memory. A zip's member may expand MOST_RATIO
# times its stored size, once it's past RATIO_FROM.
MOST_FILES = 200000
MOST_BYTES = 16 << 30
MOST_RATIO = 1000
RATIO_FROM = 1 << 20


def over_limits(label, files, total):
    """Why an archive of files files and total bytes in all is more than
    an unpacker takes (MOST_FILES, MOST_BYTES), or None."""
    if files > MOST_FILES:
        return f"{label} holds more than {MOST_FILES} files"
    if total > MOST_BYTES:
        return f"{label} holds more than {MOST_BYTES >> 30} GB"
    return None


def zip_problem(path):
    """Why the zip at path is refused before an unpacker reads a member,
    or None: more files or bytes than over_limits takes, or a member that
    expands more than MOST_RATIO times, past RATIO_FROM. Python's zipfile
    reads no more of a member than the size its entry gives, so these are
    what the zip says of its members, checked before any is read. A file
    that isn't a zip that can be read is None, left for the unpacker to
    say so."""
    import zipfile
    label = os.path.basename(path)
    try:
        with zipfile.ZipFile(path) as archive:
            members = [info for info in archive.infolist() if not info.is_dir()]
    except (OSError, zipfile.BadZipFile):
        return None
    problem = over_limits(label, len(members), sum(info.file_size for info in members))
    if problem:
        return problem
    for info in members:
        if info.file_size > RATIO_FROM \
                and info.file_size > MOST_RATIO * max(info.compress_size, 1):
            return (f"{label} holds {info.filename}, which expands more than "
                    f"{MOST_RATIO} times")
    return None


def write_report(path, notes):
    with open(path, "w", newline="", encoding=sidecars.CSV_ENCODING) as fh:
        writer = sidecars.csv_writer(fh)
        writer.writerow(["Where", "Check", "Detail"])
        writer.writerows(notes)


def summarize(notes, out, pages):
    print(f"{pages} page(s) and project.yaml written to {out}/")
    counts = {}
    for _where, check, _detail in notes:
        counts[check] = counts.get(check, 0) + 1
    for check, count in sorted(counts.items()):
        print(f"  {count:5d}  {check}")
    if notes:
        print(f"Details in {P(out).report('unpack-report.csv')}.")

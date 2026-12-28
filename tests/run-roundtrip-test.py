#!/usr/bin/env python3
"""
run-roundtrip-test.py -- prove that writing a configuration and reading it
back changes nothing.

    python3 tests/run-roundtrip-test.py

This is the test that would have caught the bug this schema exists to
prevent. The old sample writer built YAML by hand from a list of keys it
knew about, and that list was missing three of them -- captions, grouping,
and manifest.modified -- so any run that hit a fatal error wrote a
"complete" sample without them and told the user to rename it over their
real config. Nothing failed; the settings just quietly stopped existing.

Rather than checking for those three keys, this walks the schema, sets
every declared setting to a value that is not its default, writes the
file, reads it back, and compares. A setting the writer forgets fails
here whether or not anyone remembered to test for it, and a setting added
later is covered the day it is declared. A deprecated setting is the
one exception, by design: it's read, and the writer leaves it out, so it
reads back as its default.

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
import sys
import tempfile

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lib"))

import oerconfig as oc                               # noqa: E402

from checkprint import print  # noqa: A004,E402

PROJECT_SCHEMA = os.path.join(ROOT, "lib", "schema-project.yaml")
TOOL_SCHEMAS = [os.path.join(ROOT, "bin", "schema-conversion.yaml"),
                os.path.join(ROOT, "bin", "schema-packaging.yaml")]


def unusual(node):
    """A value for this setting that is not its default.

    Deliberately awkward where the type allows it: text that would be read
    as a boolean, a string that looks like a number, a value with a comma
    in it. A writer that quotes carelessly passes on tidy values and fails
    on these.
    """
    kind = node.type
    # A name that becomes a folder or a file follows the naming rule, so
    # its awkward value is one the rule takes: a file's name that YAML
    # would read as a number, and a part named with the word YAML makes a
    # boolean of, which project.parts declares.
    if node.path == "output_dir":
        return "awkward-out"
    if node.path == "filename":
        return "1.10"
    if node.path == "part":
        return "no"
    if node.path == "parts":
        return {"no": {"kind": "files", "from": "sub dir/file, with comma.zip",
                       "license": "1.10"}}
    if node.path == "fetch":
        # Where the project's files are fetched from: a path with a comma,
        # an address with one, and a hash and a commit YAML would read as
        # numbers.
        return [{"path": "src/no/a, b.md", "url": "https://example.edu/a,b?no=1.10",
                 "sha256": "0" * 64},
                {"folder": "upstream/no/", "repository": "https://example.edu/r.git",
                 "commit": "1" * 40, "within": "1.10/"}]
    if kind == "bool":
        return not bool(node.default)
    if kind == "int":
        return int(node.default or 0) + 7
    if kind == "float":
        return float(node.default or 0) + 0.25
    if kind == "enum":
        for value in node.values:
            if value != node.default:
                return value
        return node.default
    # A book's identifiers are checked, so each is one that's valid, in
    # the form it's kept in, an address with a comma in it.
    if kind == "doi":
        return "10.5281/zenodo.1234567"
    if kind == "isbn":
        return "9781234567897"
    if kind == "url":
        return "https://example.edu/a,b?no=1.10"
    if kind == "contact":
        return "no@example.edu"
    if kind == "period":
        return "1865/1900"
    if kind == "worktype":
        return "Poster"
    if kind == "copyright":
        # The copyright's parts: holders YAML would read as a boolean and
        # a number, a range of years with its dash, and text with a comma
        # and a colon.
        return {"holder": ["no", "1.10"], "year": "2024\u20132026", "text": "a, b: c"}
    if kind == "agerange":
        return "18-"
    if kind == "duration":
        return "PT40H"
    if kind == "list" and node.item == "subject":
        # A subject a name, or a mapping whose code YAML would read as a
        # number.
        return [{"name": "a, b", "id": "45.0601", "scheme": "no"}, "1.10"]
    if kind == "list" and node.item == "keptmetadata":
        # What the metadata strip keeps: a category and a field by name.
        return ["gps", "LensModel"]
    if kind == "list" and node.item == "licensing":
        # A page's license: its work's parts, a title YAML would read as a
        # boolean and an author as a number, and a statement with a colon,
        # on each of its pages.
        return [{"pages": ["ch1*", "no"], "title": "no", "author": ["1.10"],
                 "source": "https://example.edu/a,b", "license": "CC-BY-4.0",
                 "changes": "a, b: c"},
                {"pages": ["ch2"], "statement": "Used: a, b.", "each_page": True}]
    if kind == "list" and node.item == "original":
        # What the book is adapted from: a title YAML would read as a
        # boolean, a version as a number, a person by name and as a
        # mapping, a copyright line's parts, changes with a colon, and an
        # original of its own, a new work, inside it.
        return [{"title": "no", "identifier": "org.example.old", "version": "1.10",
                 "authors": ["no", {"name": "1.10", "orcid": "0000-0002-1825-0097"}],
                 "publisher": "a, b", "copyright": {"holder": "no", "year": "2024"},
                 "license": "CC-BY-SA-4.0", "doi": "10.5281/zenodo.1234567",
                 "inputs": "sha256:" + "0" * 64, "changes": "a, b: c",
                 "based_on": [{"title": "1.10", "relation": "new-work"}]}]
    if kind == "list" and node.item == "contributor":
        # A contributor is a mapping with a role, its name the word YAML
        # would make a boolean of.
        return [{"name": "no", "role": "ill"}, {"name": "1.10", "role": "trl"}]
    if kind == "list":
        return ["no", "1.10", "a, b"]
    if kind == "language":
        return "es-MX"
    if kind == "ncname":
        return "org.example.dept.course-2e"
    if kind == "date":
        return "2026-01-02"
    if kind == "path":
        return "sub dir/file, with comma.csv"
    if kind == "opaque":
        return [{"page": "one"}, {"title": "Group", "children": [
            {"page": "two"}]}]
    if kind == "text":
        return "Line one.\nLine two with a colon: here.\n"
    return "no"           # string: the word YAML would make a boolean of


def populate(node, target_only):
    out = {}
    for name, child in node.keys.items():
        if child.is_section:
            out[name] = populate(child, target_only)
        elif bool(child.target_only) == target_only:
            out[name] = unusual(child)
    return out


def deprecated(node, prefix=""):
    """Each deprecated setting's dotted path, and its default."""
    found = {}
    for name, child in node.keys.items():
        if child.is_section:
            found.update(deprecated(child, f"{prefix}{name}."))
        elif child.deprecated:
            found[f"{prefix}{name}"] = child.default
    return found


def flatten(values, prefix=""):
    flat = {}
    for key, value in (values or {}).items():
        if isinstance(value, dict):
            flat.update(flatten(value, f"{prefix}{key}."))
        else:
            flat[f"{prefix}{key}"] = value
    return flat


def check(schema_path):
    schema = oc.load_schema(schema_path)
    project_schema = oc.load_schema(PROJECT_SCHEMA)
    name = os.path.basename(schema_path)

    everything = {
        "project": populate(project_schema.root, target_only=False),
        "defaults": populate(schema.root, target_only=False),
        "targets": {"awkward": populate(schema.root, target_only=True)},
    }

    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        first = os.path.join(tmp, "config.yaml")
        with open(first, "w", encoding="utf-8") as handle:
            import yaml
            yaml.safe_dump(everything, handle, sort_keys=False,
                           allow_unicode=True)

        before = oc.resolve(schema, project_schema,
                            [oc.load_document(first)], target="awkward")

        second = os.path.join(tmp, "written.yaml")
        oc.write_config(schema, project_schema, before,
                        {"awkward": everything["targets"]["awkward"]}, second)

        after = oc.resolve(schema, project_schema,
                           [oc.load_document(second)], target="awkward")
        with open(second, encoding="utf-8") as handle:
            written = handle.read()

    left_out = deprecated(schema.root)
    for key, default in left_out.items():
        last = key.rsplit(".", 1)[-1]
        if re.search(rf"(?m)^\s*{re.escape(last)}:", written):
            problems.append(f"settings.{key} is deprecated, and the writer wrote it")
        if flatten(after.settings).get(key) != default:
            problems.append(f"settings.{key} is deprecated, and didn't read back as "
                            f"its default, {default!r}")
    for layer in ("project", "settings"):
        was = flatten(getattr(before, layer))
        now = flatten(getattr(after, layer))
        for key in sorted(set(was) | set(now)):
            if layer == "settings" and key in left_out:
                continue
            if key not in now:
                problems.append(f"{layer}.{key} was dropped by the writer")
            elif key not in was:
                problems.append(f"{layer}.{key} appeared from nowhere")
            elif was[key] != now[key]:
                problems.append(
                    f"{layer}.{key}: {was[key]!r} became {now[key]!r}")

    declared = len(flatten(before.settings)) + len(flatten(before.project)) - len(left_out)
    return name, declared, len(left_out), problems


def main():
    failed = 0
    for schema_path in TOOL_SCHEMAS:
        name, declared, left_out, problems = check(schema_path)
        if problems:
            failed += 1
            print(f"FAIL  {name} ({declared} settings)")
            for problem in problems:
                print(f"      {problem}")
        else:
            print(f"ok    {name}: {declared} settings survived the "
                  "round trip unchanged"
                  + (f", and {left_out} deprecated one(s) were left out" if left_out else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

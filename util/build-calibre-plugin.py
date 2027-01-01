#!/usr/bin/env python3
"""
build-calibre-plugin.py -- write the Calibre plug-in as the zip Calibre loads.

    python3 util/build-calibre-plugin.py
    python3 util/build-calibre-plugin.py --check
    python3 util/build-calibre-plugin.py -o ~/Downloads

The plug-in's files are in integrations/calibre/, and so is the zip,
textbookimprover-calibre.zip, which holds them as they are and
TextbookImprover's license. Its name is the same for every version, so a
link to it always leads to the one that goes with the rest of the
repository. Run this after changing a file of the plug-in's: the suites
fail where the zip isn't what the files make (--check). The same files
give the same zip, byte for byte, on any computer, since nothing in it is
compressed. docs/calibre.md says how to load it.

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

import argparse
import io
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "integrations", "calibre")
NAME = "textbookimprover-calibre.zip"
sys.path.insert(0, os.path.join(ROOT, "lib"))
import projectpaths  # noqa: E402

# What Calibre reads. The icon's drawing is there for whoever changes it.
KINDS = (".py", ".png", ".txt")


def version():
    """The plug-in's version, from its own __init__.py, which can't be
    imported without Calibre."""
    with open(os.path.join(PLUGIN, "__init__.py"), encoding="utf-8") as fh:
        found = re.search(r"^    version = \((\d+), (\d+), (\d+)\)$", fh.read(), re.M)
    if not found:
        sys.exit("integrations/calibre/__init__.py gives no version. Nothing was built.")
    return ".".join(found.groups())


def members():
    """{a member's name: the file it's from}, in the zip's order."""
    found = {}
    for folder, folders, files in os.walk(PLUGIN):
        folders[:] = sorted(name for name in folders if name != "__pycache__")
        for name in sorted(files):
            if name.endswith(KINDS):
                path = os.path.join(folder, name)
                found[os.path.relpath(path, PLUGIN).replace(os.sep, "/")] = path
    found["LICENSE"] = os.path.join(ROOT, "LICENSE")
    return found


def build(path):
    """Write the zip at path, or to path, a file open for writing."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
        for name, source in members().items():
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            # What made it, which zipfile gives by the computer it's on.
            info.create_system = 3
            info.external_attr = 0o644 << 16
            with open(source, "rb") as fh:
                archive.writestr(info, fh.read())


def up_to_date():
    """Whether the repository's zip is what the plug-in's files make."""
    made = io.BytesIO()
    build(made)
    try:
        with open(os.path.join(PLUGIN, NAME), "rb") as fh:
            return fh.read() == made.getvalue()
    except OSError:
        return False


def main():
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Write the Calibre plug-in as the zip Calibre loads.")
    parser.add_argument("-o", "--output", metavar="FOLDER", default=PLUGIN,
                        help="the folder to write it in (default: the plug-in's own, "
                             "integrations/calibre)")
    parser.add_argument("--check", action="store_true",
                        help="write nothing, and exit 1 if the zip there isn't what the plug-in's "
                             "files make")
    args = parser.parse_args()
    if args.check:
        if not up_to_date():
            sys.exit(f"integrations/calibre/{NAME} isn't what the plug-in's files make: run "
                     "util/build-calibre-plugin.py.")
        print(f"integrations/calibre/{NAME} is what the plug-in's files make.")
        return 0
    os.makedirs(args.output, exist_ok=True)
    path = os.path.join(args.output, NAME)
    build(path)
    print(f"Wrote {path}, version {version()}. In Calibre, Preferences > Plugins > Load plugin "
          "from file takes it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

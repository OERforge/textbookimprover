"""
pandocrun.py -- the command every script starts Pandoc with, so that
no run reads Pandoc's data folders.

Pandoc looks for a data file (a format's default template, the Word
reference document, the EPUB stylesheet, the words it inserts, an
init.lua run before every Lua filter) in the user data folder, or the
folder --data-dir names; then, from Pandoc 3.14, in each folder the
environment variable PANDOC_DATA_DIRS lists; and then in its own
copies. TextbookImprover builds on Pandoc's own copies, so a template a
person keeps in their Pandoc folder for other work, or one a package
installed in a PANDOC_DATA_DIRS folder, would otherwise change every
book they convert, and a book would come out differently on another
machine. So every Pandoc a script starts gets --data-dir naming an
empty folder this module makes the first time it's asked for one
(removed when the process ends), and the variable is taken out of this
process's environment as the module is imported, so that no program
started afterward sees it: pandoc -D, which ignores the user data
folder, reads the variable's folders (Pandoc 3.14).

A book's own template, stylesheet, or reference document is given
with a setting instead (html.template, html.css, epub.css,
docx.reference_doc, pdf.template, slides.reference_doc), a file kept
with the book's configuration. notices() says when Pandoc's folders
hold a file one of those settings would take.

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

import atexit
import os
import re
import shutil
import subprocess
import threading
import projectpaths

# The variable's value as this process found it, before it was taken out.
DATA_DIRS = os.environ.pop("PANDOC_DATA_DIRS", None)

# An empty folder of this process's own, given to every Pandoc as its
# user data folder: made the first time a command asks for it, not as the
# module is imported, so that a program that imports it and starts no
# Pandoc (its --help, a check that stops first) makes none; and removed
# when the process ends.
_EMPTY = []
_MAKING = threading.Lock()


def captured(command, text=None, **options):
    """subprocess.run of a Pandoc command given text, its output and what
    it says captured as text, each line end as Pandoc wrote it. Python's
    own reading of a program's text makes a carriage return a line break,
    so one in a file's name, in what Pandoc says of the file, began a line
    that was the name's (projectpaths.pandoc_said; measured, 2026-12-23)."""
    done = subprocess.run(command, input=None if text is None else text.encode("utf-8"),
                          capture_output=True, **options)
    done.stdout = done.stdout.decode("utf-8", "replace")
    done.stderr = done.stderr.decode("utf-8", "backslashreplace")
    return done


def empty():
    """The empty folder, made now if it isn't yet."""
    with _MAKING:
        if not _EMPTY:
            folder = projectpaths.mkdtemp(prefix="ti-pandoc-data-")
            atexit.register(shutil.rmtree, folder, True)
            _EMPTY.append(folder)
        return _EMPTY[0]


def command(program="pandoc"):
    """The start of a command line that runs Pandoc (program, the one on
    the PATH by default) with no data folder of its own."""
    return [program, "--data-dir", empty()]


def __getattr__(name):
    # PANDOC, command() for the Pandoc on the PATH, and EMPTY, the folder,
    # each made when it's first used (PEP 562).
    if name == "PANDOC":
        return command()
    if name == "EMPTY":
        return empty()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# How deep a source's tree may nest as Pandoc reads it into JSON. Pandoc
# reads a page as deep as it nests (2,000 block quotes in Markdown, JSON
# 4,000 deep), and the run's own readers of its JSON walk it by calling
# themselves at each level, so a kilobyte of 600 block quotes stopped
# convert.py at Python's limit with a traceback (rawfigure.walk). The
# repository's own pages and fixtures nest 20 deep at most.
MAX_JSON_DEPTH = 256


def json_depth(value):
    """How deep a JSON value nests, a list or an object one level and a
    string or a number none, read a level at a time without recursion: 2
    seconds for an 87 MB reading of a 14 MB page, which Pandoc took 23 to
    read."""
    deepest, level = 0, [value]
    while True:
        level = [item for item in level if isinstance(item, (dict, list))]
        if not level:
            return deepest
        deepest += 1
        below = []
        for item in level:
            below.extend(item.values() if isinstance(item, dict) else item)
        level = below


class TooDeep(Exception):
    """Pandoc's reading of a source nests deeper than MAX_JSON_DEPTH, or
    than Python's own reader of JSON goes: under Python 3.11 that reader
    counts against the limit on calls and stops at some 990 levels, which
    600 block quotes pass; under 3.12 and 3.13 here, near 10,000."""


def loads(text):
    """Pandoc's JSON, text, as Python's; TooDeep where it nests deeper than
    MAX_JSON_DEPTH or than json.loads goes. Every reader of a source as
    Pandoc reads it takes the JSON through here, so that its walks, which
    call themselves at each level, never meet Python's limit."""
    import json
    try:
        value = json.loads(text)
    except RecursionError:
        raise TooDeep from None
    if json_depth(value) > MAX_JSON_DEPTH:
        raise TooDeep
    return value


def too_deep(path):
    """Whether the Pandoc JSON at path is too deep for loads(); False where
    there's no JSON there to read, for what reads it next to say."""
    try:
        with open(path, encoding="utf-8") as fh:
            loads(fh.read())
    except TooDeep:
        return True
    except (OSError, ValueError):
        return False
    return False


_API_READS = {}


def reads_api(version):
    """Whether the Pandoc a script starts (PANDOC) reads JSON written in
    pandoc-types' version, a list of numbers as a document's
    pandoc-api-version gives it: Pandoc 3.15 writes 1.24 and reads 1.23,
    and 3.14, which writes 1.23, refuses 1.24 ("Incompatible API
    versions"). Asked of Pandoc itself, with an empty document of that
    version, since its rule isn't written here; once a version a process.
    False for a version that isn't a short list of numbers, None where
    Pandoc couldn't be asked."""
    import json
    if not (isinstance(version, list) and 1 <= len(version) <= 4
            and all(type(n) is int and 0 <= n < 1000000 for n in version)):
        return False
    key = tuple(version)
    if key not in _API_READS:
        try:
            done = subprocess.run([*command(), "-f", "json", "-t", "json"],
                                  input=json.dumps({"pandoc-api-version": version, "meta": {},
                                                    "blocks": []}),
                                  capture_output=True, text=True, timeout=60)
            _API_READS[key] = done.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _API_READS[key] = None
    return _API_READS[key]


def json_reading(command):
    """(source, output) where command runs Pandoc to read a source in
    another format into JSON in a file (-f FORMAT -t json -o FILE), the
    source the command names ('' where it's read from standard input);
    None for any other command."""
    if not command or os.path.basename(command[0]) != "pandoc" or "-t" not in command \
            or "-o" not in command:
        return None
    try:
        to = command[command.index("-t") + 1]
        given = command[command.index("-f") + 1] if "-f" in command else ""
        output = command[command.index("-o") + 1]
    except IndexError:
        return None
    if to != "json" or given == "json" or output == os.devnull:
        return None
    valued = {"-f", "-t", "-o", "--data-dir"}
    sources = [c for k, c in enumerate(command[1:], 1)
               if not c.startswith("-") and command[k - 1] not in valued]
    return (sources[0] if sources else ""), output


def version(program="pandoc"):
    """The command that asks Pandoc (program, the one on the PATH by
    default) its version: --version alone, which reads no data file, as
    a wrapper that answers it for a Pandoc it stands in for expects it."""
    return [program, "--version"]


VERSION = version()

# Files in a Pandoc data folder that change what a run writes, each with
# the setting that gives a book its own.
SETTINGS = (
    ("templates/default.html5", "html.template"),
    ("templates/default.html", "html.template"),
    ("templates/default.latex", "pdf.template"),
    ("templates/styles.html", "html.css"),
    ("epub.css", "epub.css"),
    ("reference.docx", "docx.reference_doc"),
    ("reference.pptx", "slides.reference_doc"),
    ("init.lua", None),
)


def user_folder(program="pandoc"):
    """The user data folder the Pandoc on the PATH would read, as its
    --version says, or None."""
    try:
        done = subprocess.run([program, "--version"], capture_output=True, text=True)
    except OSError:
        return None
    found = re.search(r"^User data directory: (.+)$", done.stdout or "", re.M)
    return found.group(1).strip() if found else None


def notices(program="pandoc"):
    """Lines saying what of Pandoc's data folders a run leaves alone: each
    file in the user data folder or a PANDOC_DATA_DIRS folder that one of
    TextbookImprover's settings would take, with the setting, and that
    the variable is left out when it was set. Empty when there's nothing
    to say."""
    lines = []
    folders = []
    user = user_folder(program)
    if user:
        folders.append(user)
    if DATA_DIRS:
        folders.extend(d for d in DATA_DIRS.split(os.pathsep) if os.path.isabs(d))
        lines.append("NOTE: PANDOC_DATA_DIRS is set; TextbookImprover's runs leave it out, "
                     "as they leave out Pandoc's user data folder, so that a book comes out "
                     "the same on every machine.")
    for folder in folders:
        for name, setting in SETTINGS:
            path = os.path.join(folder, *name.split("/"))
            if not os.path.isfile(path):
                continue
            if setting:
                lines.append(f"NOTE: {path} isn't read: TextbookImprover's runs leave "
                             f"Pandoc's data folders out. To give a book its own, copy "
                             f"the file into a folder beside its configuration, such as "
                             f"templates/, and name it in {setting}.")
            else:
                lines.append(f"NOTE: {path} isn't run: TextbookImprover's runs leave "
                             f"Pandoc's data folders out.")
    return lines

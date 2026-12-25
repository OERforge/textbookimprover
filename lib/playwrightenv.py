"""
playwrightenv.py -- the virtual environment Playwright is in, found where
the Python a program runs under has no Playwright, so that there's none
to activate.

Playwright is the one package TextbookImprover's own programs use that
Ubuntu and Debian don't package, so docs/installation.md puts it in a
virtual environment that sees the system's packages too. --wcag needs it,
on convert.py, check-output.py, and audit.py: each, given --wcag under a
Python without it, starts itself again under the environment's Python
(restart). The whole program, and not the one worker that opens the
browser: what a run shows its sandbox is the folders of the Python it
runs under, and a worker of another Python isn't there to start.
tests/run-all.sh puts the environment first on the PATH for its run,
asking this file, run as a program, which it is.

The environment is looked for in PLACES, in the home folder. ~/venv is a
common name, so one found is used only if it holds Playwright and PyYAML,
which a run can't start without, and its Python is of this Python's
release: a run under another, as for the oldest supported, stays under
it. And it's code that runs, so it's used only if it's the person's own
or root's, isn't open for anyone to write in, and doesn't hold the
project.
TEXTBOOKIMPROVER_VENV names one kept elsewhere, of any release, and set
to nothing has none looked for. No setting of a project's names one: a
project from elsewhere could name a Python of its own.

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

import importlib.util
import os
import stat
import subprocess
import sys

VARIABLE = "TEXTBOOKIMPROVER_VENV"
# Where docs/installation.md makes it, and where textbookimprover-ansible
# does.
PLACES = ("~/venv", "~/.local/opt/textbookimprover-venv")
NEEDS = ("playwright", "yaml")
# What an environment's Python is asked: its release, and which of NEEDS
# it finds. The current folder is taken off its path, so that a folder
# there of either name isn't one.
ASK = """import sys
sys.path = [p for p in sys.path if p]
import importlib.util
print("%d.%d" % sys.version_info[:2],
      *[n for n in sys.argv[1:] if importlib.util.find_spec(n) is not None])"""


class Unusable(ValueError):
    """The environment TEXTBOOKIMPROVER_VENV names can't be used, and why."""


def python_in(folder):
    return os.path.join(folder, "bin", "python3")


def environ(**changed):
    """The environment variables its Python is started with: these without
    PYTHONHOME, which activating one takes away too."""
    return {name: value for name, value in dict(os.environ, **changed).items()
            if name != "PYTHONHOME"}


def ask(folder):
    """What the environment in folder says of itself, as a list of words,
    its release first; [] where it can't be asked."""
    try:
        done = subprocess.run([python_in(folder), "-c", ASK, *NEEDS], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
                              env=environ())
    except (OSError, subprocess.TimeoutExpired):
        return []
    return done.stdout.decode("utf-8", "replace").split()


def trusted(folder):
    """Whether what's in folder is for this person to run: the folder, its
    bin/, and the way in to its Python are theirs or root's, and neither
    folder is open for anyone to write in."""
    try:
        for path in (folder, os.path.join(folder, "bin")):
            found = os.stat(path)
            if found.st_uid not in (0, os.geteuid()) or found.st_mode & stat.S_IWOTH:
                return False
        return os.lstat(python_in(folder)).st_uid in (0, os.geteuid())
    except OSError:
        return False


def holds(folder, path):
    folder, path = os.path.realpath(folder), os.path.realpath(path)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def find(project=None):
    """(folder, name): the environment to use where this Python has no
    Playwright, and how a message names it; (None, None) where this Python
    has it, or there's none to use. project is the folder of the book's
    that a program is given, if it is. Raises Unusable for one the
    variable names that can't be used."""
    if importlib.util.find_spec("playwright") is not None:
        return None, None
    named = os.environ.get(VARIABLE)
    if named is not None:
        if not named.strip():
            return None, None
        folder = os.path.abspath(os.path.expanduser(named))
        has = ask(folder)
        if not has:
            raise Unusable(f"{VARIABLE} names a folder with no Python that runs "
                           "(bin/python3): it's to name the virtual environment "
                           "Playwright is in")
        missing = [name for name in NEEDS if name not in has]
        if missing:
            raise Unusable(f"the virtual environment {VARIABLE} names has no "
                           f"{' and no '.join(missing)}")
        return folder, f"the virtual environment {VARIABLE} names"
    release = "%d.%d" % sys.version_info[:2]
    for place in PLACES:
        folder = os.path.expanduser(place)
        if (os.path.isabs(folder) and trusted(folder)
                and not (project and holds(folder, project))
                and ask(folder) == [release, *NEEDS]):
            return folder, f"the virtual environment at {place}"
    return None, None


def restart(program, arguments=None, project=None, say=print):
    """Start this program again under the environment's Python, with the
    arguments it was given, where this Python has no Playwright and there
    is one; otherwise return. program is the program's own __file__: one
    that's imported, as a check does, isn't started again. arguments is
    sys.argv as the program was started, where it has changed since.
    Called before the program has written anything or started another."""
    if os.path.realpath(sys.argv[0]) != os.path.realpath(program):
        return
    try:
        folder, name = find(project)
    except Unusable as why:
        # Said once, not again by the output check a run starts.
        os.environ[VARIABLE] = ""
        say(f"WARNING: {why}, so --wcag runs without Playwright.")
        return
    if folder is None:
        return
    say(f"--wcag: running under {name}, which has Playwright.")
    sys.stdout.flush()
    sys.stderr.flush()
    # The options Python itself was given go along (sys.orig_argv, Python
    # 3.10 on). Nothing the program starts looks for an environment again.
    given = getattr(sys, "orig_argv", None)
    arguments = (given[1:] if given else
                 (["-I"] if sys.flags.isolated else []) + (arguments or sys.argv))
    python = python_in(folder)
    try:
        os.execve(python, [python, *arguments], environ(**{VARIABLE: ""}))
    except OSError as exc:
        say(f"WARNING: {name} couldn't be started ({exc.strerror}), so --wcag runs "
            "without Playwright.")


if __name__ == "__main__":
    # For run-all.sh: the environment's folder, or nothing.
    try:
        found, _ = find()
    except Unusable as why:
        sys.exit(f"{why}.")
    if found:
        print(found)

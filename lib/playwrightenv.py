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

The environment is looked for in one place in the home folder, PLACE, and
what's there is run, so the place is what says it's the person's: nothing
goes there by chance, and whoever can write under ~/.local has a program
of theirs run already (Ubuntu puts ~/.local/bin on the PATH, and Python
reads its packages under ~/.local/lib). ~/venv, a common name, says
nothing of the kind: an archive extracted in the home folder can hold a
venv/ beside its book, and a repository can be named venv. So one there
is never started, not to be asked what it has either. The person is told
the two ways to have theirs used, each done once: an environment made
anew at PLACE, as the installation page has it, or a link to theirs
there.

One found is used only if it holds Playwright, PyYAML, which a run can't
start without, and each other of PACKAGES that this Python has, since a
run without one leaves something out (without pikepdf, a PDF's metadata),
and its Python is of this Python's release: a run under another, as for
the oldest supported, stays under it. And it's code that runs, so it's
used only if it's the person's own or root's, no one else can write in
it, in what its Python is a link to, or in a folder either is in
(open_to_others), and it neither holds a file or folder the program is
given nor is in one: a link at PLACE can lead to where a book from
elsewhere is, which could hold a Python of its own. One with Playwright
that isn't used is said, with why.
TEXTBOOKIMPROVER_VENV names one kept elsewhere, of any release, and set
to nothing has none looked for. No setting of a project's names one: a
project from elsewhere could name a Python of its own.

Playwright's Chromium isn't in the environment: Playwright keeps its
browsers in a folder of the person's cache, or where a variable of its
own says (sandbox.browsers_folder), and a run starts the one it finds
there, for axe-core's checks and, where PUPPETEER_EXECUTABLE_PATH names
it, for Ace's. So that folder is asked what the environment is
(browsers_unfit): whose it and every file and folder in it are, and who
can write in them and in the folders it's in. One someone else could
have changed isn't started, and the check that wanted it says why.
BROWSERS, set to that folder, is the person's word that it's one to
start all the same, as VARIABLE is for an environment; it vouches for
the folder it names and no other, and doesn't say where Playwright
looks. Neither is for a service that takes books from strangers.

A program looks once, and nothing it starts looks again: the output check
a run starts is given the run's pages, and not the project they're in.
What a program is given is every file and folder its options name, one it
only reads a list from or writes a report into among them: a path in an
environment's folder says the folder isn't only an environment.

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

import contextlib
import errno
import glob
import importlib.util
import os
import stat
import subprocess
import sys

VARIABLE = "TEXTBOOKIMPROVER_VENV"
# Where docs/installation.md and textbookimprover-ansible make it.
PLACE = "~/.local/opt/textbookimprover-venv"
# A common name for one, which is said and never started.
COMMON = "~/venv"
NEEDS = ("playwright", "yaml")
# The packages from elsewhere that the programs import where they're
# installed (docs/installation.md).
PACKAGES = ("html5lib", "lxml", "PIL", "pikepdf", "pypdf")
# What an environment's Python is asked: its release, and which of these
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


def environ():
    """The environment variables its Python is started with: these without
    PYTHONHOME, which activating one takes away too."""
    return {name: value for name, value in os.environ.items() if name != "PYTHONHOME"}


def ask(folder):
    """What the environment in folder says of itself, as a list of words,
    its release first; [] where it can't be asked."""
    try:
        done = subprocess.run([python_in(folder), "-c", ASK, *NEEDS, *PACKAGES],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=60, env=environ())
    except (OSError, subprocess.TimeoutExpired):
        return []
    return done.stdout.decode("utf-8", "replace").split()


def private(group, owner):
    """Whether a group is one person's alone, so that what it may write in
    is no more open than what they may: the primary group of owner, or of
    root, of that one's own name, with no one else listed in it. Ubuntu
    and Debian give each person such a group, and with it folders the group
    may write in (umask 002). A group that everyone has for their primary
    one (users, or staff on macOS) lists none of them, so it's told by its
    name, as pam_umask tells it; someone else given a person's own group
    for their primary one isn't seen."""
    import grp
    import pwd
    try:
        found = grp.getgrgid(group)
    except KeyError:
        return False
    for person in {owner, 0}:
        try:
            who = pwd.getpwuid(person)
        except KeyError:
            continue
        if who.pw_gid == group and who.pw_name == found.gr_name \
                and set(found.gr_mem) <= {who.pw_name, "root"}:
            return True
    return False


def others_write(found):
    """Whether someone but the person and root can write in what os.stat
    found, by its mode: its group can, and isn't theirs alone, or anyone
    can. An access list (setfacl) isn't asked."""
    return bool(found.st_mode & stat.S_IWOTH
                or found.st_mode & stat.S_IWGRP and not private(found.st_gid, os.geteuid()))


def folders_above(folder):
    """The folders that folder is in, as it's named and as its links lead,
    each as far as the home folder, or the top where it isn't in that."""
    home = os.path.expanduser("~")
    for start, last in ((os.path.abspath(folder), os.path.abspath(home)),
                        (os.path.realpath(folder), os.path.realpath(home))):
        while start != last and os.path.dirname(start) != start:
            start = os.path.dirname(start)
            yield start


def led_to(python):
    """The names the system follows from an environment's Python to the
    file it starts, in order: what each link on the way names, first as
    the link is written and then by the folder that's really in. The last
    is the file, or the name of one that isn't there; there's none where
    the Python is a file itself. Raises OSError for links without end."""
    names, here = [], python
    for _ in range(41):
        if not os.path.islink(here):
            return names
        written = os.path.join(os.path.dirname(here), os.readlink(here))
        here = os.path.join(os.path.realpath(os.path.dirname(written)),
                            os.path.basename(written))
        names += [written, here]
    raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), python)


def open_above(name):
    """The folder above name, as far as the home folder or the top, by
    which someone but this person and root could change what name leads
    to, or None: one that's someone else's, a link among them, or that
    others can write in, the sticky bit aside. Where name isn't there,
    the sticky bit is no help to the nearest folder that is, since whoever
    can write in that one can make what's missing."""
    homes = {way(os.path.expanduser("~")) for way in (os.path.abspath, os.path.realpath)}
    here, gone = os.path.abspath(name), not os.path.lexists(name)
    while here not in homes and os.path.dirname(here) != here:
        here = os.path.dirname(here)
        if not os.path.lexists(here):
            continue
        found = os.stat(here)
        if os.lstat(here).st_uid not in (0, os.geteuid()) \
                or found.st_uid not in (0, os.geteuid()) \
                or others_write(found) and (gone or not found.st_mode & stat.S_ISVTX):
            return here
        gone = False
    return None


def within(folder):
    """Each file and folder in an environment, in the same order each
    time, a link given as itself and not followed. A folder this person
    may not go into is given, and nothing in it: no program of theirs can
    open what's there, whoever wrote it, and one root had installed, with
    a folder closed to all but root, was passed over for that folder
    (measured, 2026-12-26). Raises OSError where another folder can't be
    read, unless it's gone since it was listed."""
    def stop(error):
        # One that's gone can't be gone into either.
        if os.access(error.filename, os.X_OK):
            raise error
    for top, folders, files in os.walk(folder, onerror=stop):
        if not os.access(top, os.X_OK):
            continue
        folders.sort()
        for name in sorted(folders + files):
            yield os.path.join(top, name)


def open_within(folder):
    """The first file or folder in folder (within) that's someone else's,
    or that others can write, a link asked whose it is alone; or None. One
    gone since it was listed, as the file Python writes a module's
    bytecode to before giving it its name is, is passed by: runs at once
    each ask, and nothing can be written over where nothing is."""
    for path in within(folder):
        try:
            found = os.lstat(path)
        except FileNotFoundError:
            continue
        if found.st_uid not in (0, os.geteuid()) \
                or not stat.S_ISLNK(found.st_mode) and others_write(found):
            return path
    return None


def open_to_others(folder):
    """The path by which someone but this person and root could put a
    program of theirs where the environment in folder is started, or None:
    one that's someone else's, or that others can write in, among the
    folder, its bin/, its Python, its settings, the folders its packages
    are in, and the folders it's in itself (folders_above), where whoever
    can write can put another in its place. In a folder with the sticky
    bit, as /tmp has, they can't. Its Python is a link to the one the
    environment was made with, and that file is what's started: each name
    on the way to it (led_to) is asked as the environment's own Python is,
    with the folders it's in (open_above), since one closed to others
    whose Python led into a folder anyone could write in was used, and
    what stood there started (measured, 2026-12-26). The folder can be a
    link itself, as one at PLACE to an environment kept elsewhere is, and
    so can a folder above it: whose the link is is asked as well as whose
    the folder it leads to is, since a link that's someone else's, in a
    sticky folder, can be led elsewhere once it's been asked. And every
    file and folder in the environment is asked (within), its packages'
    code among them, since a file a group can write needs no folder's
    leave to be written over: with each folder named here closed, a new
    environment's files were still a shared group's to write, pip's code
    among them, and the environment was used (measured, 2026-12-26). A
    link in it is asked as itself, not what it leads to. Raises OSError
    where one can't be asked."""
    python = python_in(folder)
    found = os.lstat(python)
    if found.st_uid not in (0, os.geteuid()) \
            or not stat.S_ISLNK(found.st_mode) and others_write(found):
        return python
    led = led_to(python)
    for name in led:
        if os.path.lexists(name):
            found = os.lstat(name)
            if found.st_uid not in (0, os.geteuid()) \
                    or not stat.S_ISLNK(found.st_mode) and others_write(found):
                return name
    packages = glob.glob(os.path.join(glob.escape(folder), "lib", "*", "site-packages"))
    if os.lstat(folder).st_uid not in (0, os.geteuid()):
        return folder
    for path in (folder, os.path.dirname(python),
                 *(p for p in (os.path.join(folder, "pyvenv.cfg"), os.path.join(folder, "lib"))
                   if os.path.lexists(p)),
                 *sorted(packages + [os.path.dirname(p) for p in packages])):
        found = os.stat(path)
        if found.st_uid not in (0, os.geteuid()) or others_write(found):
            return path
    inside = open_within(folder)
    if inside is not None:
        return inside
    for path in folders_above(folder):
        found = os.stat(path)
        if os.lstat(path).st_uid not in (0, os.geteuid()) \
                or found.st_uid not in (0, os.geteuid()) \
                or others_write(found) and not found.st_mode & stat.S_ISVTX:
            return path
    for name in led:
        path = open_above(name)
        if path is not None:
            return path
    return None


def named(path):
    """A path as a message names it: from the home folder, as ~, where it's
    in it by its name or by where its links lead, so that what a run says
    doesn't tell where the home folder is; as it is elsewhere."""
    for home in dict.fromkeys(way(os.path.expanduser("~"))
                              for way in (os.path.abspath, os.path.realpath)):
        if home != os.sep and (path == home or path.startswith(home.rstrip(os.sep) + os.sep)):
            return "~" + path[len(home.rstrip(os.sep)):]
    return path


def beside(folder, path):
    """Whether folder holds path or path holds folder, each as it's named
    and as its links lead."""
    def ways(one):
        return {os.path.abspath(one), os.path.realpath(one)}
    return any(os.path.commonpath([a, b]) in (a, b) for a in ways(folder) for b in ways(path))


def lacking(has):
    """The packages this Python has, or a run can't start without, that an
    environment that says it has these (ask) lacks."""
    return [name for name in NEEDS + PACKAGES if name not in has
            and (name in NEEDS or importlib.util.find_spec(name) is not None)]


# Why an environment someone else could put a program in isn't used, before
# the path that says so; and where the lines that close one are.
OPEN = "it's someone else's, or open for anyone to write in, or for a group with others in it"
CLOSES = ("The installation page has the lines that close one to others "
          "(docs/installation.md, Closing the environment to others)")
# The variable that names a folder of Playwright's browsers to start from
# all the same, and the words for it after a line that says one isn't.
BROWSERS = "TEXTBOOKIMPROVER_BROWSERS"
ALL_THE_SAME = (f"{BROWSERS}, set to the folder Playwright keeps its browsers in, has one "
                "started all the same")
# What a run tells the part of it in its sandbox, where the folders above
# the browsers' aren't the machine's own to ask: why Playwright's Chromium
# isn't to be started, for axe-core and for Ace.
BROWSER_LEFT = "TEXTBOOKIMPROVER_BROWSER_LEFT"
ACE_BROWSER_LEFT = "TEXTBOOKIMPROVER_ACE_BROWSER_LEFT"


def closing(why):
    """The sentence that says where the lines that close one are, after a
    space, where why one isn't used is that it's open to others; or ""."""
    return f" {CLOSES}." if why.startswith(OPEN) else ""


def unasked(folder, error):
    """Why the environment or the browsers in folder aren't used where who
    can write in them can't be asked: what couldn't be read, and why."""
    path = named(error.filename or folder)
    return ("who can write in it can't be asked "
            f"({path if path.isprintable() else ascii(path)}: {error.strerror or error})")


def keep_closed():
    """Have what this process writes from now on, and what each program it
    starts writes, closed to a group and to others, and give the umask as
    it was. For a process about to start Playwright, whose driver writes
    a file beside a browser the first time it starts it
    (DEPENDENCIES_VALIDATED), by the umask it was started with: with a
    umask of 002, the first run that started a browser left its folder
    one the person's group could write in, and the next run passed the
    browsers over, naming that file (measured, 2026-12-26)."""
    was = os.umask(0o022)
    os.umask(was | 0o022)
    return was


@contextlib.contextmanager
def kept_closed():
    """keep_closed for as long as this is open, and the umask as it was
    after: for a suite that starts Playwright itself and goes on to other
    checks. The driver keeps the umask it was started with."""
    was = keep_closed()
    try:
        yield
    finally:
        os.umask(was)


def browsers_open_to_others(folder, written=None):
    """The path by which someone but this person and root could change a
    browser in folder, where Playwright keeps them, or None: the folder,
    by its real path and as it's written (a link there has to be the
    person's or root's, as one at PLACE has); a folder either is in, as
    far as the home folder or the top (open_above); and every file and
    folder in it (open_within), the browsers' own libraries among them.
    Raises OSError where one can't be asked."""
    for path in dict.fromkeys(os.path.abspath(p) for p in (written, folder) if p):
        if os.lstat(path).st_uid not in (0, os.geteuid()):
            return path
        found = os.stat(path)
        if found.st_uid not in (0, os.geteuid()) or others_write(found):
            return path
        above = open_above(path)
        if above is not None:
            return above
    return open_within(folder)


def browsers_unfit(folder, written=None):
    """Why Playwright's Chromium, kept in folder, isn't started, with the
    path that says so, from the home folder where it's in it; or None.
    One that can't be asked isn't started either."""
    try:
        path = browsers_open_to_others(folder, written)
    except OSError as error:
        return unasked(written or folder, error)
    if path is None:
        return None
    path = named(path)
    return f"{OPEN} ({path if path.isprintable() else ascii(path)})"


def unfit(folder, given):
    """Why the environment in folder isn't used, None where it is, or ""
    where it has no Playwright, so that there's nothing to say of it. A
    folder with no Python in it, or a link that leads to none, is said as
    that: it's what a link made to the wrong place leaves."""
    if not os.path.lexists(python_in(folder)):
        return ("it's a link to a folder that isn't there"
                if os.path.islink(folder) and not os.path.exists(folder)
                else "there's no Python in it (bin/python3)")
    try:
        path = open_to_others(folder)
    except OSError as error:
        return unasked(folder, error)
    if path is not None:
        path = named(path)
        return f"{OPEN} ({path if path.isprintable() else ascii(path)})"
    if any(beside(folder, path) for path in given):
        return ("it holds what this was given, or is in it, so its programs could have come "
                "with the book")
    has = ask(folder)
    if "playwright" not in has:
        return ""
    release = "%d.%d" % sys.version_info[:2]
    if has[0] != release:
        return f"its Python is {has[0]}, and this one is {release}"
    missing = lacking(has)
    return f"it has no {' and no '.join(missing)}, which this Python has" if missing else None


def find(given=(), notes=None):
    """(folder, name): the environment to use where this Python has no
    Playwright, and how a message names it; (None, None) where this Python
    has it, or there's none to use. given: the files and folders the
    program was given. notes: a list, given a line for each environment
    that isn't used and one for what a named one lacks. Raises Unusable
    for one the variable names that can't be used."""
    notes = [] if notes is None else notes
    if importlib.util.find_spec("playwright") is not None:
        return None, None
    named = os.environ.get(VARIABLE)
    if named is not None:
        if not named.strip():
            return None, None
        folder = os.path.abspath(os.path.expanduser(named))
        name, has = f"the virtual environment {VARIABLE} names", ask(folder)
        if not has:
            raise Unusable(f"{VARIABLE} names a folder with no Python that runs "
                           "(bin/python3): it's to name the virtual environment "
                           "Playwright is in")
        missing = [need for need in NEEDS if need not in has]
        if missing:
            raise Unusable(f"{name} has no {' and no '.join(missing)}")
        missing = lacking(has)
        if missing:
            notes.append(f"WARNING: {name} has no {' and no '.join(missing)}, which this "
                         "Python has, so what needs it is left out.")
        return folder, name
    folder = os.path.expanduser(PLACE)
    if not os.path.isabs(folder):
        return None, None
    if not os.path.lexists(folder):
        if os.path.lexists(python_in(os.path.expanduser(COMMON))):
            notes.append(f"NOTE: {COMMON} isn't used, or started, since a book from elsewhere can "
                         "hold a folder of that name. If it's the virtual environment you made "
                         f"for Playwright, either make one anew at {PLACE} (docs/installation.md, "
                         "Optional: Playwright and its Chromium) or link it there, once: "
                         f"mkdir -p {os.path.dirname(PLACE)} && ln -s {COMMON} {PLACE}")
        return None, None
    why = unfit(folder, given)
    if why is None:
        return folder, f"the virtual environment at {PLACE}"
    if why:
        # The path is the first found of what can be very many, every file
        # of the environment being asked, so the line says where the lines
        # that close them all are.
        notes.append(f"NOTE: the virtual environment at {PLACE} isn't used: {why}.{closing(why)} "
                     f"{VARIABLE} names one to use all the same.")
    return None, None


def restart(program, arguments=None, given=(), say=print):
    """Start this program again under the environment's Python, with the
    arguments it was given, where this Python has no Playwright and there
    is one; otherwise return. program is the program's own __file__: one
    that's imported, as a check does, isn't started again. arguments is
    sys.argv as the program was started, where it has changed since;
    given is find's. Called before the program has written anything or
    started another."""
    if os.path.realpath(sys.argv[0]) != os.path.realpath(program):
        return
    notes = []
    try:
        folder, name = find(given, notes)
    except Unusable as why:
        folder = None
        notes.append(f"WARNING: {why}, so --wcag runs without Playwright.")
    # Nothing the program starts looks for an environment again, found or
    # not: it isn't told what this one was given.
    os.environ[VARIABLE] = ""
    for line in notes:
        say(line)
    if folder is None:
        return
    say(f"--wcag: running under {name}, which has Playwright.")
    sys.stdout.flush()
    sys.stderr.flush()
    # The options Python itself was given go along (sys.orig_argv, Python
    # 3.10 on).
    started = getattr(sys, "orig_argv", None)
    arguments = (started[1:] if started else
                 (["-I"] if sys.flags.isolated else []) + (arguments or sys.argv))
    python = python_in(folder)
    try:
        os.execve(python, [python, *arguments], environ())
    except OSError as exc:
        say(f"WARNING: {name} couldn't be started ({exc.strerror}), so --wcag runs "
            "without Playwright.")


if __name__ == "__main__":
    # For run-all.sh: the environment's folder, or nothing, and to
    # standard error what's said of one.
    said = []
    try:
        found, _ = find(notes=said)
    except Unusable as why:
        sys.exit(f"{why}.")
    for note in said:
        print(note, file=sys.stderr)
    if found:
        print(found)

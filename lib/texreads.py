"""What a book's LaTeX may read: the scan before LaTeX runs, and LaTeX's
own list of what it opened, checked after.

LuaLaTeX opens whatever file the book names, and its Lua whatever file
the person who runs it can: a book's \\input{/home/you/notes.tex}, or Lua's
io.open, puts that file's text in the PDF. Two checks keep a part's LaTeX
to what the part may read (projectpaths.Tree.unreadable), TeX's own
trees, the system's fonts, and TextbookImprover's own folder:

    findings = texreads.scan(text, "src/book/ch1.tex", starts, readable)
    if findings.stops: ...stop, saying texreads.stop_lines(findings.stops)
    for line in texreads.note_lines(findings.notes): ...warn

    outside = texreads.recorded_outside(fls_path, readable)

The scan reads the LaTeX the book supplies (a page's raw LaTeX and
front matter, the PDF settings' files, a LaTeX book's own files) for the
commands that read a file, resolves a name written out as TeX would,
and stops on one that leads outside. A face's file is one such name
where the face is named by where its file is (fontspec's Path, a name
with a folder in it, luaotfload's [file]), in fontspec's and
unicode-math's commands, TeX's \\font, and the faces a metadata file
names (face_files, request_file); a face named by its name alone is the
system's or TeX's, as luaotfload finds it. A name a macro makes, and
Lua, shell escape, and \\openout, it can't follow, so it names them in
a warning instead.

The recorder is LuaLaTeX's -recorder, which lists every file TeX opens in
a .fls file beside the PDF. It caught \\input, \\openin, \\includegraphics,
img.scan, and Lua's io.open, and missed Lua's io.lines and loadfile,
and a face luaotfload sets in HarfBuzz mode, which node mode's reading
of the same face lists, or one node mode takes from luaotfload's cache,
an entry found by the face's file name and kept while its size and time
match, so a first run reads a face and the next doesn't (measured); so
it's a second net, not a wall; a sandbox is the wall. Each run writes
its list afresh, so a build gathers every run's (Runs): a file only an
earlier run read, its words carried on through the .aux, is on no later
list. TeX can write over its own list, as \\openout can name it, so a
list with NUL bytes, no PWD line first, or an OUTPUT line naming itself
is taken for none.

--allow-read FOLDER (allow) lets both accept LaTeX's own files under a
folder of the person's, for one run: a package, a class, a bibliography,
an \\input. Not a picture: one outside the project stops the run whatever
--allow-read says, as a picture a page names does.

TeX's variable tree and its caches are a run's own (tex_environment), a
folder no earlier run wrote: TeX reads that tree as its own, before its
own, so a file a book built at --trust-latex yes left in a shared one
would be read by every later run, below yes too.

Copyright (C) 2026 Robert Szarka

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

import bisect
import json
import os
import re
import subprocess

# TextbookImprover's own folder, whose files its LaTeX may read.
OWN = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# The folders --allow-read gave, as real paths.
ALLOWED = []

# A file LaTeX draws, not reads as TeX: never let in by --allow-read.
PICTURE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".pdf", ".eps", ".ps", ".svg", ".gif",
                      ".tif", ".tiff", ".jbig2", ".jb2", ".bmp", ".webp", ".mps")

# What a LaTeX book's own folder holds that TeX reads as TeX.
TEX_EXTENSIONS = (".tex", ".ltx", ".sty", ".cls", ".clo", ".def", ".cfg", ".fd", ".bbx",
                  ".cbx", ".lbx", ".tikz", ".pgf", ".pdf_tex", ".pstex_t")

# A file larger than this isn't a LaTeX source anyone writes; it's read
# in part.
LARGEST = 8 << 20


# The system's own folders, which hold programs, libraries, devices, and
# the system's settings and state, never a book's files: --allow-read
# refuses each and anything under it. TeX's own trees among them
# (/usr/share/texlive, /var/lib/texmf, /etc/texmf) are read without it.
SYSTEM_FOLDERS = ("bin", "boot", "dev", "etc", "lib", "lib32", "lib64", "libx32", "proc",
                  "run", "sbin", "snap", "sys", "usr", "var")
# root's home folder, refused whoever runs the build, as the home folder
# is: a folder under it may be named.
ROOT_HOME = "/root"
# A Windows drive's own folders, under WSL's /mnt/<drive>/.
WINDOWS_FOLDERS = ("windows", "program files", "program files (x86)", "programdata")


def refused_folder(path, home=None):
    """Why --allow-read refuses path, a real folder, or None: the whole
    file system; a system folder or one under it; a folder of mounts
    (/mnt, /media) or a drive's root under it, or a Windows drive's own
    folders; the home folder, or a folder holding it, and /root; or a folder reached
    through a dot name (~/.ssh, ~/.config), which holds settings and
    keys."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    parts = [p for p in path.split(os.sep) if p]
    if not parts:
        return "that's the whole file system"
    if parts[0] in SYSTEM_FOLDERS:
        return (f"that's the system's /{parts[0]} folder, or in it, which holds programs, "
                "libraries, devices, or the system's settings and state (TeX's own trees "
                "there are read without --allow-read)")
    if parts[0] in ("mnt", "media") and len(parts) <= 2:
        return "that's a folder of drives, or a drive's top"
    if parts[0] == "mnt" and len(parts) >= 3 and parts[2].lower() in WINDOWS_FOLDERS:
        return "that's a Windows drive's own folder, of its programs or settings"
    if _under(home, path):
        return "that's your home folder, or holds it, with your settings and keys"
    if path == ROOT_HOME:
        return "that's root's home folder, with its settings and keys"
    dotted = next((p for p in parts if p.startswith(".")), None)
    if dotted:
        return f"that's behind a dot name ({dotted}), where settings and keys are kept"
    return None


def refused_anyway(path, home=None):
    """Why --allow-read-anyway still refuses path, a real folder, or None:
    the whole file system, or the home folder or a folder holding it,
    which the sandbox never shows (sandbox.shown), and /root."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    if path == os.sep:
        return "that's the whole file system"
    if _under(home, path):
        return "that's your home folder, or holds it, with your settings and keys"
    if path == ROOT_HOME:
        return "that's root's home folder, with its settings and keys"
    return None


# The folders --allow-read-anyway accepted that --allow-read refuses,
# each with the reason it overrode, for the run to warn of.
OVERRIDDEN = {}


def allow(folders, home=None, anyway=()):
    """Accept LaTeX's own files under each of folders (--allow-read) for
    the rest of the run, none behind a dot name below it, and under each
    of anyway (--allow-read-anyway) too, which refused_folder's rules
    don't hold back but refused_anyway's do. Returns the folders as real
    paths; one that isn't a folder, or that its rules refuse, raises
    ValueError, naming it. OVERRIDDEN says which rule each of anyway's
    overrode."""
    real = []
    OVERRIDDEN.clear()
    for option, given in (("--allow-read", folders), ("--allow-read-anyway", anyway)):
        for folder in given or ():
            path = os.path.realpath(os.path.expanduser(str(folder)))
            if not os.path.isdir(path):
                raise ValueError(f"{option} {folder}: there's no folder there")
            why = refused_folder(path, home)
            if option == "--allow-read-anyway":
                hard = refused_anyway(path, home)
                if hard:
                    raise ValueError(f"{option} {folder}: {hard}, which nothing lets LaTeX "
                                     "read. Name the folder the book's files are in")
                if why:
                    OVERRIDDEN[path] = why
            elif why:
                raise ValueError(f"{option} {folder}: {why}. Name the folder the book's "
                                 "files are in, or, with your eyes open, give it as "
                                 "--allow-read-anyway")
            if path not in real:
                real.append(path)
    ALLOWED[:] = real
    return list(real)


def not_packaged(package, target, folders, part):
    """Why a package isn't built from target's pages, built with
    --allow-read's folders, and how to have it built: the lines to say."""
    return (f"{package} isn't packaged: its pages are target {target}'s, whose build ran "
            f"LaTeX with --allow-read, letting it read files outside the project "
            f"({', '.join(folders)}). A package holds only what the project does, so that "
            "it can be built again from the project alone, and nothing from outside it goes "
            "with the package to whoever it's given. To package it, put the files LaTeX "
            f"read into the project (src/{part}/), or a package or class of yours into your "
            "own TeX tree (TEXMFHOME, which LaTeX reads without --allow-read), and run "
            f"again without --allow-read, which builds {target} again.")


def _allowed(path, folder):
    """Whether path is under folder with no dot name between them, a
    folder --allow-read-anyway gave too."""
    if not _under(path, folder):
        return False
    below = os.path.relpath(path, folder)
    return not any(p.startswith(".") for p in below.split(os.sep) if p != ".")


def _under(path, folder):
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


# -- TeX's trees and the fonts ----------------------------------------------

_TREES = []


def tex_trees():
    """The folders of the TeX on the path, as real paths: its texmf trees
    (kpsewhich's $TEXMF), the variable and configuration trees, and the
    folders of its texmf.cnf files. None where there's no kpsewhich."""
    if _TREES:
        return list(_TREES[0])
    found = []

    def ask(*args):
        try:
            done = subprocess.run(["kpsewhich", *args], capture_output=True, text=True,
                                  timeout=60, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return ""
        return done.stdout if done.returncode == 0 else ""

    for variable in ("$TEXMF", "$TEXMFVAR", "$TEXMFSYSVAR", "$TEXMFCONFIG", "$TEXMFSYSCONFIG",
                     "$TEXMFCACHE"):
        for folder in ask(f"--expand-path={variable}").strip().split(os.pathsep):
            folder = folder.strip()
            if folder and os.path.isabs(folder):
                found.append(os.path.realpath(folder))
    for cnf in ask("-all", "texmf.cnf").splitlines():
        if cnf.strip():
            found.append(os.path.dirname(os.path.realpath(cnf.strip())))
    trees = sorted({f for f in found if f != os.sep})
    _TREES.append(trees)
    return list(trees)


def forget_trees():
    """Ask tex_trees again, once TeX's variables have changed."""
    _TREES.clear()


# -- a run's own variable tree ----------------------------------------------

# TeX's variables a run gives values of its own (tex_environment), and the
# variable that keeps the person's own, as they were before any run's.
TEX_VARIABLES = ("TEXMF", "TEXMFDBS", "TEXMFVAR", "TEXMFSYSVAR", "TEXMFCACHE")
PERSON_TEX = "TEXTBOOKIMPROVER_PERSON_TEX"


def person_tex(environ=None):
    """The person's own values of TEX_VARIABLES, those set: as PERSON_TEX
    keeps them once a run has given its own, and otherwise as they are."""
    environ = os.environ if environ is None else environ
    if PERSON_TEX in environ:
        try:
            kept = json.loads(environ[PERSON_TEX])
        except ValueError:
            kept = None
        if isinstance(kept, dict):
            return {k: v for k, v in kept.items()
                    if k in TEX_VARIABLES and isinstance(v, str)}
    return {name: environ[name] for name in TEX_VARIABLES if name in environ}


def tex_environment(folder, environ=None):
    """TeX's variable tree and caches in folder, a run's own, as the
    variables that give them: TEXMFVAR, TEXMFCACHE, and TEXMFSYSVAR name
    it, and TEXMF and TEXMFDBS are the trees TeX searched with the person's
    own values, TEXMFVAR's place taken by folder, so it finds what it found
    in TeX's own variable tree (its formats, its ls-R, its maps) and
    nothing in the person's.

    TeX's variable trees are searched before TeX's own for every kind of
    file, the format among them, luaotfload keeps the caches there that it
    loads and runs as Lua, and LuaTeX lets a page's Lua write a file by its
    full path under TEXMFVAR and TEXMFSYSVAR (kpathsea's
    out_name_ok_extended, openout_any = p), so a tree a run shares with
    earlier runs is one a book built at --trust-latex yes could have filled
    (measured 2026-12-16, TeX Live 2026, luaotfload 3.29). TEXMFSYSVAR
    names folder too, so that a page's Lua can't write TeX's own variable
    tree where the person can (TinyTeX's texmf-var, which is its TEXMFVAR
    as well), which every later LaTeX run reads. Where kpsewhich can't
    give TEXMF and TEXMFDBS, TEXMFSYSVAR is left as it is, since without
    them TeX wouldn't find its formats."""
    environ = os.environ if environ is None else environ
    person = person_tex(environ)
    asked = {k: v for k, v in environ.items() if k not in TEX_VARIABLES}
    asked.update(person, TEXMFVAR=folder)
    found = {PERSON_TEX: json.dumps(person, sort_keys=True),
             "TEXMFVAR": folder, "TEXMFCACHE": folder}
    trees = {}
    for name in ("TEXMF", "TEXMFDBS"):
        try:
            done = subprocess.run(["kpsewhich", f"-var-value={name}"], env=asked,
                                  capture_output=True, text=True, timeout=60,
                                  stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return found
        value = done.stdout.strip()
        if done.returncode != 0 or not value or "$" in value or "\n" in value:
            return found
        trees[name] = value
    found.update(trees, TEXMFSYSVAR=folder)
    return found


_FONTS = []


def font_files():
    """The font files fontconfig knows (fc-list), as real paths."""
    if not _FONTS:
        try:
            done = subprocess.run(["fc-list", "--format", "%{file}\n"], capture_output=True,
                                  text=True, timeout=120, stdin=subprocess.DEVNULL)
            listed = done.stdout.splitlines() if done.returncode == 0 else []
        except (OSError, subprocess.SubprocessError):
            listed = []
        _FONTS.append({os.path.realpath(f) for f in listed if f.strip()})
    return _FONTS[0]


def font_folders():
    """The folders the font files fontconfig knows are in: a Path may
    name one."""
    return {os.path.dirname(f) for f in font_files()}


def font_settings():
    """The folders of fontconfig's settings, which luaotfload reads."""
    home = os.path.expanduser("~")
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    return [os.path.realpath(f) for f in
            ("/etc/fonts", os.path.join(config, "fontconfig"),
             os.path.join(home, ".fonts.conf.d"))] + [
        os.path.realpath(os.path.join(home, ".fonts.conf"))]


def is_picture(path):
    return os.path.splitext(path)[1].lower() in PICTURE_EXTENSIONS


def allowed_elsewhere(path, fonts=True):
    """Whether TeX may read path, a real one, though it isn't the part's:
    TeX's own trees, TextbookImprover's folder, the system's fonts and
    fontconfig's settings, /dev/null, or a folder --allow-read gave, for
    a file that isn't a picture."""
    if path == os.devnull or _under(path, OWN):
        return True
    if any(_under(path, tree) for tree in tex_trees()):
        return True
    if not is_picture(path) and any(_allowed(path, folder) for folder in ALLOWED):
        return True
    if fonts:
        if any(_under(path, folder) for folder in font_settings()):
            return True
        if path in font_files():
            return True
    return False


def why_not(path, readable, fonts=True):
    """Why the part's LaTeX may not read path, or None: readable is the
    part's rule for the project (Tree.unreadable, with the folders this
    build writes), given path as its links lead. A file of the system's
    is taken by the path TeX gives too, where a link of the system's own
    leads elsewhere (fontconfig's /etc/fonts/conf.d/ into
    /usr/share/fontconfig/, Debian's texmf.cnf into /etc/texmf/)."""
    real = os.path.realpath(path)
    if allowed_elsewhere(real, fonts) or allowed_elsewhere(os.path.normpath(path), fonts):
        return None
    return readable(real)


# -- the recorder -----------------------------------------------------------

RECORDER = "-recorder"


def recorded(fls_path):
    """The files a .fls says TeX read, each a full path, in the order
    first read: a name it gives from the folder TeX ran in (its PWD line)
    made whole."""
    return read_list(fls_path)[0]


# Why a list LaTeX left can't be taken for what its run read.
NO_LIST = "LaTeX left no list of the files it read"
NO_RUN_LIST = "LaTeX left no list of the files one of its runs read"
WRITTEN_OVER = "LaTeX's list of the files it read was written over as it ran"

# What a line of a list holds at most: a path, which no system makes
# this long.
LONGEST_LINE = 1 << 16

# The line Runs' latexmk hook (latexbuild.latexmk_runs_rc) writes for a
# run that left no list, which no list of LaTeX's holds.
NO_RUN_LINE = "TI-NO-LIST"


def read_list(fls_path, written=None):
    """(the files the list at fls_path says TeX read, as recorded gives
    them; why the list can't be taken for what the run read, or None).
    The whole list is read, however long: TeX lists a file each time it
    opens it, so a book can make its list as long as it likes before the
    file that matters. A list is LaTeX's only where its first line is a
    PWD line and it holds no NUL byte, and no OUTPUT line names it
    (written, where it's a copy of a list LaTeX wrote there): TeX's
    \\openout can name the list as it's written, emptying what it had
    listed, which comes back as NUL bytes. Read to the first sign of
    that."""
    own = os.path.basename(written or fls_path)
    try:
        fh = open(fls_path, "rb")
    except OSError:
        return [], NO_LIST
    pwd, seen, order, first = None, set(), [], True
    with fh:
        while True:
            raw = fh.readline(LONGEST_LINE)
            if not raw:
                break
            if b"\0" in raw or (not raw.endswith(b"\n") and len(raw) >= LONGEST_LINE):
                return order, WRITTEN_OVER
            line = raw.rstrip(b"\n").decode("utf-8", "surrogateescape")
            if first and not line.startswith("PWD "):
                return order, WRITTEN_OVER
            first = False
            if line == NO_RUN_LINE:
                return order, NO_RUN_LIST
            if line.startswith("PWD "):
                pwd = line[4:]
            elif line.startswith("OUTPUT ") and os.path.basename(line[7:]) == own:
                return order, WRITTEN_OVER
            elif line.startswith("INPUT "):
                name = line[6:]
                if not os.path.isabs(name):
                    name = os.path.join(pwd or os.path.dirname(os.path.abspath(fls_path)), name)
                name = os.path.normpath(name)
                if name not in seen:
                    seen.add(name)
                    order.append(name)
    return order, (NO_LIST if first else None)


class Runs:
    """What TeX read over every run of one build, by LaTeX's own lists.
    Each run writes its list afresh, so the last run's alone misses a file
    only an earlier one read: a first run can carry what it read on to
    the next through the .aux, and luaotfload reads a face on a first run
    and takes it from its cache after. add after each run; outside and
    write after the last."""

    def __init__(self):
        self.read, self._seen, self.problem = [], set(), None

    def add(self, fls_path, written=None):
        """The list at fls_path, the run's own, or the runs' a latexmk
        hook gathered, a copy of the lists LaTeX wrote at written."""
        files, problem = read_list(fls_path, written)
        self.problem = self.problem or problem
        for path in files:
            if path not in self._seen:
                self._seen.add(path)
                self.read.append(path)

    def outside(self, readable):
        """[(file, why)] as recorded_outside gives them, for every run."""
        if self.problem:
            return [(None, self.problem)]
        return [(path, why) for path, why in
                ((p, why_not(p, readable)) for p in self.read) if why]

    def write(self, path):
        """Every run's files as a list recorded reads, for the build
        record (texrecord), at path."""
        with open(path, "w", encoding="utf-8", errors="surrogateescape") as fh:
            fh.write("PWD " + os.sep + "\n" + "".join(f"INPUT {p}\n" for p in self.read))
        return path


# A file LaTeX opens, as its output names it: "(" and the file's full
# path, up to a space, a parenthesis, or the line's end.
OPENED = re.compile(r"\((/[^\s()]+)")


def opened(said, width=79):
    """The files LaTeX's output says it opened, full paths that are
    files, in the order first named: what a build without the recorder
    (Pandoc's own route) leaves to say what was read. TeX breaks its
    output's lines at width (max_print_line), so a line that long is
    read with the next; a file named over more than that, or with a
    space in its name, is missed, so the list can be short. A book's own
    text can write a line of that output (\\typeout), so the list can
    also name a file LaTeX didn't open; texrecord.gather takes only
    files in TeX's tree from it, hashing nothing else."""
    lines, joined = said[:LARGEST * 4].splitlines(), []
    for line in lines:
        if joined and len(joined[-1]) >= width and not joined[-1].endswith(" "):
            joined[-1] += line
        else:
            joined.append(line)
    seen = []
    for line in joined:
        for name in OPENED.findall(line):
            name = os.path.normpath(name)
            if name not in seen and os.path.isfile(name):
                seen.append(name)
    return seen


def recorded_outside(fls_path, readable):
    """[(file, why)] for each file the .fls at fls_path says TeX read and
    the part's LaTeX may not (why_not), for a build of one run. A .fls
    that isn't there, or that TeX wrote over (read_list), gives
    [(None, why)], since then nothing says what was read."""
    runs = Runs()
    runs.add(fls_path)
    return runs.outside(readable)


def recorded_lines(outside, shown_from):
    """What to say of what the recorder found, a line a file. shown_from
    makes a path to show: from the project's folder inside it, and a
    file outside it named by its folder's name alone, so that the
    message doesn't carry the machine's paths."""
    lines = []
    for path, why in outside:
        if path is None:
            lines.append(f"  {why}, so the PDF can't be checked.")
        else:
            lines.append(f"  {shown_from(path)}, {why}.")
    return lines


def recorder_stop(outside, shown_from, what="the PDF", then=None, part=None):
    """The message that stops a build whose LaTeX read files the part
    may not; then, what's said last, by default that what was being built
    wasn't; part, the part's name, or None for a plain folder."""
    own = f"src/{part}/" if part else "the folder"
    return ("Stopping: LaTeX read " + (f"{len(outside)} file(s)" if outside[0][0] else
                                       "something")
            + f" that {what} may not be built from, by LaTeX's own list of what it "
            "opened (its -recorder file):\n" + "\n".join(recorded_lines(outside, shown_from))
            + f"\nA part's LaTeX reads only its own sources ({own}), TeX's own files, "
            f"and the system's fonts. Copy each file into {own}, keeping no link to where "
            "it was, and name the copy there; "
            "a package, class, bibliography, or other file of LaTeX's that's yours and kept "
            "elsewhere can be read for one run with --allow-read FOLDER, which a build to be "
            "packed can't use. " + (then or f"{what[0].upper() + what[1:]} wasn't built, and "
                                    "an earlier one is as it was."))


# -- the scan ---------------------------------------------------------------

# Commands that read a file, by how their name is given:
#   (arguments to skip before it, how to read it, what kind of file)
# "arg" is a braced argument (or, for \input, a name up to a space); a
# number is how many braced arguments come before the name; "list" a
# comma-separated list; "pair" a folder and a file; "paths" \graphicspath's
# groups; "openin" \openin's register then name; "after_cs" a control
# sequence first (expl3's stream); "keywords" pdfTeX's image keywords.
READERS = {
    "input": (0, "input", "tex"), "include": (0, "arg", "tex"),
    "@input": (0, "arg", "tex"), "@iinput": (0, "arg", "tex"), "@@input": (0, "input", "tex"),
    "InputIfFileExists": (0, "arg", "tex"), "IfFileExists": (0, "arg", "tex"),
    "usepackage": (0, "list", "sty"), "RequirePackage": (0, "list", "sty"),
    "RequirePackageWithOptions": (0, "list", "sty"),
    "documentclass": (0, "arg", "cls"), "LoadClass": (0, "arg", "cls"),
    "LoadClassWithOptions": (0, "arg", "cls"),
    "includegraphics": (0, "arg", "picture"), "includepdf": (0, "arg", "picture"),
    "includesvg": (0, "arg", "picture"), "includestandalone": (0, "arg", "tex"),
    "pgfimage": (0, "arg", "picture"), "pgfdeclareimage": (1, "arg", "picture"),
    "pdfximage": (0, "keywords", "picture"), "saveimageresource": (0, "keywords", "picture"),
    "lstinputlisting": (0, "arg", "file"), "verbatiminput": (0, "arg", "file"),
    "VerbatimInput": (0, "arg", "file"), "BVerbatimInput": (0, "arg", "file"),
    "LVerbatimInput": (0, "arg", "file"), "inputminted": (1, "arg", "file"),
    "bibliography": (0, "list", "bib"), "addbibresource": (0, "arg", "file"),
    "addglobalbib": (0, "arg", "file"), "addsectionbib": (0, "arg", "file"),
    "bibliographystyle": (0, "arg", "bst"),
    "import": (0, "pair", "tex"), "subimport": (0, "pair", "tex"),
    "includefrom": (0, "pair", "tex"), "inputfrom": (0, "pair", "tex"),
    "subincludefrom": (0, "pair", "tex"), "subinputfrom": (0, "pair", "tex"),
    "graphicspath": (0, "paths", "folder"),
    "openin": (0, "openin", "file"),
    "embedfile": (0, "arg", "file"), "attachfile": (0, "arg", "file"),
    "textattachfile": (0, "arg", "file"), "noattachfile": (0, "arg", "file"),
    "pgfplotstableread": (0, "arg", "file"), "csvreader": (0, "arg", "file"),
    "csvautotabular": (0, "arg", "file"), "csvautolongtable": (0, "arg", "file"),
    "csvautobooktabular": (0, "arg", "file"), "csvautobooklongtable": (0, "arg", "file"),
    "DTLloaddb": (1, "arg", "file"), "DTLloadrawdb": (1, "arg", "file"),
    "pdf@filedump": (2, "arg", "file"), "pdf@filemdfivesum": (0, "arg", "file"),
    "pdf@filesize": (0, "arg", "file"), "pdf@filemoddate": (0, "arg", "file"),
    "pdffiledump": (0, "keywords", "file"), "pdfmdfivesum": (0, "keywords", "file"),
    "pdffilesize": (0, "arg", "file"), "pdffilemoddate": (0, "arg", "file"),
    "file_input:n": (0, "arg", "tex"), "file_get:nnN": (0, "arg", "file"),
    "file_get:nnNTF": (0, "arg", "file"), "file_if_exist:nTF": (0, "arg", "file"),
    "file_if_exist:nT": (0, "arg", "file"), "file_if_exist:nF": (0, "arg", "file"),
    "file_if_exist_input:n": (0, "arg", "tex"), "file_if_exist_input:nF": (0, "arg", "tex"),
    "file_mdfive_hash:n": (0, "arg", "file"), "file_size:n": (0, "arg", "file"),
    "file_timestamp:n": (0, "arg", "file"), "file_hex_dump:n": (0, "arg", "file"),
    "file_hex_dump:nnn": (0, "arg", "file"), "file_get_full_name:nN": (0, "arg", "file"),
    "ior_open:Nn": (0, "after_cs", "file"), "ior_open:NnTF": (0, "after_cs", "file"),
    "ior_open:NnT": (0, "after_cs", "file"), "ior_open:NnF": (0, "after_cs", "file"),
    # A face: "face" its options and its name, [options]{name}[options];
    # "cs_face" a control sequence first; skip, braced arguments before
    # the name (\babelfont's family); "features" options alone, whose
    # Path the faces after them take; "tex_font" TeX's \font, a control
    # sequence and luaotfload's request. HarfBuzz mode reads a face's
    # file where LaTeX's own list of what it opened doesn't show it.
    "fontspec": (0, "face", "font"), "setmainfont": (0, "face", "font"),
    "setsansfont": (0, "face", "font"), "setmonofont": (0, "face", "font"),
    "setromanfont": (0, "face", "font"), "setmathfont": (0, "face", "font"),
    "setmathrm": (0, "face", "font"), "setmathsf": (0, "face", "font"),
    "setmathtt": (0, "face", "font"), "setboldmathrm": (0, "face", "font"),
    "setmainjfont": (0, "face", "font"), "setsansjfont": (0, "face", "font"),
    "setmonojfont": (0, "face", "font"), "setCJKmainfont": (0, "face", "font"),
    "setCJKsansfont": (0, "face", "font"), "setCJKmonofont": (0, "face", "font"),
    "babelfont": (1, "face", "font"), "setCJKfamilyfont": (1, "face", "font"),
    "newfontfamily": (0, "cs_face", "font"), "renewfontfamily": (0, "cs_face", "font"),
    "providefontfamily": (0, "cs_face", "font"), "setfontfamily": (0, "cs_face", "font"),
    "newfontface": (0, "cs_face", "font"), "renewfontface": (0, "cs_face", "font"),
    "providefontface": (0, "cs_face", "font"), "setfontface": (0, "cs_face", "font"),
    "newjfontfamily": (0, "cs_face", "font"), "newjfontface": (0, "cs_face", "font"),
    "setjfontfamily": (0, "cs_face", "font"), "newCJKfontfamily": (0, "cs_face", "font"),
    "defaultfontfeatures": (0, "features", "font"), "addfontfeatures": (0, "features", "font"),
    "addfontfeature": (0, "features", "font"),
    "font": (0, "tex_font", "font"),
}

# What the scan can't follow, by kind: Lua, which can open any file;
# shell escape, which runs a program; and \openout, which writes one.
UNFOLLOWED = {
    "directlua": "lua", "luaexec": "lua", "luadirect": "lua", "latelua": "lua",
    "luacode": "lua", "luacodestar": "lua", "luafunction": "lua",
    "lateluafunction": "lua",
    "write18": "shell", "ShellEscape": "shell", "sys_shell_now:n": "shell",
    "sys_shell_shipout:n": "shell", "sys_shell_now:e": "shell", "sys_shell_get:nnN": "shell",
    "ior_shell_open:Nn": "shell", "pdfshellescape": None, "immediatewrite18": "shell",
    "openout": "write", "iow_open:Nn": "write",
}
LUA_ENVIRONMENTS = ("luacode", "luacode*", "luacodestar")

# Environments whose text is set as it is written, where a % is no
# comment, and the Lua environments' own. TeX runs a verbatim
# environment's text all the same where an option or a setting says so
# (fancyvrb's commandchars and formatcom, listings' escapechar,
# mathescape, and literate, in \lstset or \fvset too), so it's read.
VERBATIM = ("verbatim", "verbatim*", "Verbatim", "Verbatim*", "BVerbatim", "BVerbatim*",
            "LVerbatim", "LVerbatim*", "lstlisting", "minted", "comment", "luacode",
            "luacode*", "luacodestar")
LONGEST_VERBATIM = max(len(name) for name in VERBATIM)

# Commands whose argument takes a % as written: \verb and its kin, whose
# text runs between two of a character or in braces (_inline_end), and
# an address, url's and hyperref's. Each name whole, so \verbatiminput
# and \VerbatimInput, which read a file, aren't taken for \verb.
INLINE_VERBATIM = ("verb", "spverb", "lstinline", "Verb", "mintinline", "url", "nolinkurl",
                   "path", "href")

# What runnable() looks for: a comment, one of those, or a \begin.
_MARKS = re.compile(r"%|\\(" + "|".join(INLINE_VERBATIM) + r"|begin)(?![A-Za-z@])")
_ARGUMENT_MARK = re.compile(r"[\\%{}\]]")
_BRACE = re.compile(r"[{}]")

# A command's name: expl3's, with its underscores and signature, or
# LaTeX's, with the @ of a package's own.
COMMAND = re.compile(r"\\([A-Za-z@_]+:[A-Za-z]+|[A-Za-z@]+)")

# A name no macro makes: TeX's own characters out of it.
NOT_LITERAL = re.compile(r"[\\#$^~{}%]")

NOTES = {
    "lua": "runs Lua, which can open any file",
    "shell": "runs a program through shell escape",
    "write": "writes a file (\\openout), which TeX keeps to the folder it runs in",
    "made": "names a file by a macro or a variable, which the scan can't follow",
}


class Findings:
    """What the scan found: stops, (where, line, command, name, why) for
    each name leading outside; notes, (where, line, kind, text) for each
    thing it can't follow."""

    def __init__(self):
        self.stops = []
        self.notes = []

    def extend(self, other):
        self.stops.extend(other.stops)
        self.notes.extend(other.notes)
        return self


class _LineEnds:
    """Where the line holding an index ends, kept for the line last asked
    of, since runnable() asks in order: a stranger's thousands of \\verb
    on one line each looked for its end."""

    def __init__(self, text):
        self.text, self.start, self.end = text, 0, -1

    def __call__(self, i):
        if not self.start <= i <= self.end:
            end = self.text.find("\n", i)
            self.start, self.end = i, len(self.text) if end < 0 else end
        return self.end


def _comment(text, i, drop):
    """The end of the line of the comment at i, put in drop."""
    end = text.find("\n", i)
    end = len(text) if end < 0 else end
    drop.append((i, end))
    return end


def _gap(text, i, drop, keep_percent=False):
    """i past what TeX skips before a command's next argument: spaces, a
    line's end but a blank line's, which is a \\par, and a comment, put in
    drop; with keep_percent, i at a %, not past it."""
    n = len(text)
    while i < n:
        c = text[i]
        if c in " \t\r":
            i += 1
        elif c == "\n":
            j = i + 1
            while j < n and text[j] in " \t\r":
                j += 1
            if j < n and text[j] == "\n":
                return i
            i = j
        elif c == "%" and not keep_percent:
            i = _comment(text, i, drop)
        else:
            return i
    return n


def _closing(text, i, drop):
    """The index past the ] or } that closes the argument opening at i,
    as TeX reads one: braces nested, a control symbol (\\], \\}, \\%)
    passed over, a comment put in drop; len(text) where none does."""
    depth, closing = 0, "]" if text[i] == "[" else "}"
    i += 1
    while True:
        m = _ARGUMENT_MARK.search(text, i)
        if not m:
            return len(text)
        c, k = m.group(), m.start()
        if c == "\\":
            i = k + 2
            continue
        if c == "%":
            i = _comment(text, k, drop)
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            if depth == 0:
                return k + 1
            depth -= 1
        elif depth == 0 and closing == "]":
            return k + 1
        i = k + 1


def _balanced(text, i, end):
    """The index past the } that closes the { at i before end, braces
    counted as they're written; end where none does."""
    depth = 0
    for m in _BRACE.finditer(text, i, end):
        depth += 1 if m.group() == "{" else -1
        if depth == 0:
            return m.end()
    return end


def _delimited(text, i, drop, line_end, percent=False):
    """The index past verbatim text whose delimiter TeX takes at i, past
    what it skips (_gap): a { closed by its } on its line, or a
    character by the next of it; where none closes, the line's end.
    percent: a % there is the delimiter where the package reads it so
    (fvextra's \\Verb, an address) and a comment where it doesn't
    (fancyvrb's), so its line is kept whole and read on from for the
    second."""
    n = len(text)
    while True:
        i = _gap(text, i, drop, keep_percent=percent)
        if i >= n or text[i] == "\n":
            return i
        if text[i] != "%":
            break
        i = line_end(i)
    end = line_end(i)
    if text[i] == "{":
        return _balanced(text, i, end)
    if text[i] == "\\":
        return end
    close = text.find(text[i], i + 1, end)
    return close + 1 if close >= 0 else end


def _inline_end(text, i, name, drop, line_end):
    """The index past the text of the inline verbatim command name, its
    name ending at i, as TeX reads it (each package's source, and
    measured): \\verb's and \\spverb's delimiter the next character but
    spaces (a tab is one), a * right after the name a star, and the text
    to that character again on its line, a { too, or the next line whole
    where the line ends first; \\lstinline's, \\Verb's, and \\mintinline's
    options and language read as LaTeX, comments and all, and their
    delimiter, a { closed by its }, past spaces and a line's end (TeX's
    \\@ifnextchar); an address's \\url{...}, \\path|...|, or \\href's
    {...}. Comments TeX skips on the way are put in drop."""
    n = len(text)
    if name in ("verb", "spverb"):
        if i < n and text[i] == "*":
            i += 1
        while i < n and text[i] == " ":
            i += 1
        if i >= n:
            return n
        if text[i] in "\r\n":
            following = text.find("\n", i) + 1
            return line_end(following) if following else n
        end = line_end(i)
        close = text.find(text[i], i + 1, end)
        return close + 1 if close >= 0 else end
    if name in ("url", "nolinkurl", "path"):
        return _delimited(text, i, drop, line_end, percent=True)
    i = _gap(text, i, drop)
    if name == "Verb" and text.startswith("*", i):
        i = _gap(text, i + 1, drop)
    options = text.startswith("[", i)
    if options:
        i = _closing(text, i, drop)
    if name == "href":
        i = _gap(text, i, drop)
        return _balanced(text, i, line_end(i)) if text.startswith("{", i) else i
    if name == "mintinline":
        i = _gap(text, i, drop)
        if text.startswith("{", i):
            i = _closing(text, i, drop)
        elif i < n:
            m = COMMAND.match(text, i)
            i = m.end() if m else i + 1
    # A % after \Verb's options is fvextra's delimiter, fancyvrb's comment;
    # before them it's a comment to both, as \@ifnextchar reads it.
    return _delimited(text, i, drop, line_end,
                      percent=name == "mintinline" or name == "Verb" and options)


def runnable(text):
    """text's lines as TeX may run them, each kept at its number: the
    comments out, as TeX finds one (a % in verbatim text, \\verb's, an
    environment's, or an address, isn't one), and the rest kept,
    verbatim text too, which TeX runs where an option, a setting, or an
    argument says so (fancyvrb's commandchars, listings' escapechar,
    \\textbf{\\verb|...|}); and [(line, environment)] for each Lua
    environment met."""
    drop, lua = [], []
    n, i, counted, line = len(text), 0, 0, 1
    line_end = _LineEnds(text)
    while True:
        m = _MARKS.search(text, i)
        if not m:
            break
        k = m.start()
        if _escaped(text, k):
            i = k + 1
            continue
        name = m.group(1)
        if name is None:
            i = _comment(text, k, drop)
            continue
        if name != "begin":
            i = _inline_end(text, m.end(), name, drop, line_end)
            continue
        i = _gap(text, m.end(), drop)
        close = text.find("}", i + 1, i + 2 + LONGEST_VERBATIM) if text.startswith("{", i) else -1
        environment = text[i + 1:close] if close >= 0 else None
        if environment not in VERBATIM:
            continue
        if environment in LUA_ENVIRONMENTS:
            line += text.count("\n", counted, k)
            counted = k
            lua.append((line, environment))
        end = text.find("\\end{" + environment + "}", close + 1)
        i = n if end < 0 else end + len("\\end{" + environment + "}")
    kept, at = [], 0
    for start, end in drop:
        kept.append(text[at:start])
        at = end
    kept.append(text[at:])
    return "".join(kept).split("\n"), lua


def _skip_space(text, i):
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def _group(text, i, opening="{", closing="}"):
    """The text of the balanced group opening at i, and the index after
    it; (None, i) if none opens there. In a long text read again and
    again, the close looked up (_Pairs), as the scan finds it where the
    opening isn't escaped."""
    if i >= len(text) or text[i] != opening:
        return None, i
    asked = _asked_pairs(text, opening, closing)
    if asked is not None and asked.index is not None and i >= 0 and not _escaped(text, i):
        close = asked.index.close(i)
        return (text[i + 1:close], close + 1) if close >= 0 else (None, i)
    name, after = _scanned_group(text, i, opening, closing)
    if asked is not None:
        asked.read((after if name is not None else len(text)) - i)
    return name, after


def _escaped(text, i):
    """Whether text[i] follows an odd run of backslashes."""
    run = 0
    while i - run - 1 >= 0 and text[i - run - 1] == "\\":
        run += 1
    return run % 2 == 1


class _Pairs:
    """Where each group of one text opening with opening closes, as
    _scanned_group finds it from an opening the scan from the text's start
    doesn't take as escaped: the text's backslash pairs, openings, and
    closings read once, each closing kept by the depth it leaves."""

    def __init__(self, text, opening, closing):
        token = re.compile(r"\\.|" + re.escape(opening) + "|" + re.escape(closing), re.S)
        self.places, self.depths, self.closes = [], [], {}
        depth = 0
        for match in token.finditer(text):
            c = match.group()
            if c == opening:
                depth += 1
            elif c == closing:
                self.closes.setdefault(depth, []).append(match.start())
                depth -= 1
            else:
                continue
            self.places.append(match.start())
            self.depths.append(depth)

    def close(self, i):
        """The index of the closing of the group opening at i, or -1."""
        k = bisect.bisect_right(self.places, i)
        depth = self.depths[k - 1] if k else 0
        found = self.closes.get(depth, [])
        j = bisect.bisect_right(found, i)
        return found[j] if j < len(found) else -1


# How long a text is before _group keeps count of how much of it it reads,
# and the texts it keeps count for, by id and pair, the last 16 asked of.
PAIRS_LONG = 4096
_ASKED_PAIRS = {}


class _AskedPairs:
    """What _group has read of one long text for one pair, and its _Pairs
    once that's twice the text's length: each scan of a stranger's
    thousands of groups never closed, or nested, on one line read on to
    its end or the close of all, and the scan, asking of each, paid the
    square of their number."""

    def __init__(self, text, opening, closing):
        self.text, self.pair, self.spent, self.index = text, (opening, closing), 0, None

    def read(self, length):
        self.spent += length
        if self.index is None and self.spent > 2 * len(self.text):
            self.index = _Pairs(self.text, *self.pair)


def _asked_pairs(text, opening, closing):
    """The _AskedPairs kept for text and the pair, made if need be; None
    for a short text."""
    if len(text) < PAIRS_LONG:
        return None
    key = (id(text), opening)
    asked = _ASKED_PAIRS.get(key)
    if asked is None or asked.text is not text:
        if len(_ASKED_PAIRS) >= 16:
            _ASKED_PAIRS.clear()
        asked = _ASKED_PAIRS[key] = _AskedPairs(text, opening, closing)
    return asked


def _scanned_group(text, i, opening="{", closing="}"):
    """_group's answer, read from i."""
    depth, j = 0, i
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
            continue
        if c == opening:
            depth += 1
        elif c == closing:
            depth -= 1
            if depth == 0:
                return text[i + 1:j], j + 1
        j += 1
    return None, i


def _options(text, i):
    """i past a star and any optional arguments ([...])."""
    i = _skip_space(text, i)
    if i < len(text) and text[i] == "*":
        i = _skip_space(text, i + 1)
    while i < len(text) and text[i] == "[":
        _, after = _group(text, i, "[", "]")
        if after == i:
            break
        i = _skip_space(text, after)
    return i


def _plain_name(text, i):
    """A name given as TeX's \\input takes one without braces: up to a
    space or the end of the line; None where a control sequence or a
    group comes first."""
    i = _skip_space(text, i)
    if i >= len(text) or text[i] in "\\{}":
        return None, i
    j = i
    while j < len(text) and text[j] not in " \t\r\n\\{}":
        j += 1
    return text[i:j], j


def names_at(text, i, how, skip):
    """The names a reading command gives, the command's own name ending at
    i: [(name or None where it can't be read)], by how (READERS)."""
    if how in ("face", "cs_face", "features", "tex_font"):
        return _face_names(text, i, how, skip)
    if how == "input":
        j = _options(text, i)
        if j < len(text) and text[j] == "{":
            name, _ = _group(text, j)
            return [name]
        name, _ = _plain_name(text, j)
        return [name]
    if how == "openin":
        j = _skip_space(text, i)
        match = re.compile(r"\\[A-Za-z@]+|\d+").match(text, j)
        if not match:
            return [None]
        j = _skip_space(text, match.end())
        if j < len(text) and text[j] == "=":
            j = _skip_space(text, j + 1)
        if j < len(text) and text[j] == "{":
            name, _ = _group(text, j)
            return [name]
        name, _ = _plain_name(text, j)
        return [name]
    if how == "keywords":
        j = _skip_space(text, i)
        while j < len(text):
            if text[j] == "{":
                name, _ = _group(text, j)
                return [name]
            if text[j] == "\\" or text[j] == "\n":
                return [None]
            j += 1
        return [None]
    j = _options(text, i)
    if how == "after_cs":
        match = re.compile(r"\\[A-Za-z@_:]+").match(text, j)
        if not match:
            return [None]
        j = _skip_space(text, match.end())
    for _ in range(skip):
        _, after = _group(text, j)
        if after == j:
            return [None]
        j = _options(text, after)
    first, after = _group(text, j)
    if first is None:
        return [None]
    if how == "list":
        return [n.strip() for n in first.split(",") if n.strip()] or []
    if how == "pair":
        second, _ = _group(text, _skip_space(text, after))
        if second is None:
            return [None]
        if NOT_LITERAL.search(first) or NOT_LITERAL.search(second):
            return [None]
        return [os.path.join(first.strip(), second.strip())]
    if how == "paths":
        found, k = [], 0
        while k < len(first):
            k = _skip_space(first, k)
            name, after = _group(first, k)
            if name is None:
                break
            found.append(name)
            k = after
        return found or [first]
    return [first]


EXTENSIONS = {"tex": (".tex",), "sty": (".sty",), "cls": (".cls",), "bib": (".bib",),
              "bst": (".bst",), "picture": (), "file": (), "folder": (), "font": ()}


# -- a face's files ---------------------------------------------------------

# fontspec's options that name a face's other files, each a name, "*" in
# it the face's own (BoldFont=*-Bold).
FACE_KEYS = ("UprightFont", "BoldFont", "ItalicFont", "BoldItalicFont", "SlantedFont",
             "BoldSlantedFont", "SmallCapsFont", "SwashFont", "BoldSwashFont")
# luaotfload's lookups of a file by its name, and of a face by its.
FILE_LOOKUPS = ("file:", "kpse:")
NAME_LOOKUPS = ("name:", "my:")
CONTROL_SEQUENCE = re.compile(r"\\(?:[A-Za-z@]+|.)")


def _split_top(text, at=","):
    """text cut at each of at outside braces."""
    pieces, depth, start = [], 0, 0
    for k, c in enumerate(text):
        if c == "{":
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
        elif c == at and depth == 0:
            pieces.append(text[start:k])
            start = k + 1
    pieces.append(text[start:])
    return pieces


def _unbraced(value):
    """value without one pair of braces around it all."""
    value = value.strip()
    if value.startswith("{") and value.endswith("}"):
        inner, after = _scanned_group(value, 0)
        if inner is not None and after == len(value):
            return inner.strip()
    return value


def font_options(texts):
    """[(key, value or None)] of fontspec's options, each of texts a list
    of them as written (Path=fonts/, BoldFont=*-Bold)."""
    pairs = []
    for text in texts:
        for item in _split_top(str(text)):
            key, equals, value = item.partition("=")
            if key.strip():
                pairs.append((key.strip(), _unbraced(value) if equals else None))
    return pairs


def _by_place(name):
    """Whether a face's name says where its file is: a folder in it."""
    return "/" in name or "\\" in name


def request_file(request):
    """The file luaotfload's request (TeX's \\font, a fallback's entry)
    names by where it is, written out; "" for a face named by its name
    or its file's name alone, which luaotfload finds among the system's
    and TeX's; None where a macro makes it."""
    request = _unbraced(str(request).strip().strip('"').strip())
    if request.startswith("["):
        end = request.find("]")
        name = request[1:end] if end > 0 else request[1:]
    else:
        if request.lower().startswith(NAME_LOOKUPS):
            return ""
        for prefix in FILE_LOOKUPS:
            if request.lower().startswith(prefix):
                request = request[len(prefix):]
                break
        name = re.split(r"[:(]", request, maxsplit=1)[0]
    name = name.strip()
    if NOT_LITERAL.search(name):
        return None
    return name if _by_place(name) else ""


def face_files(name, options=()):
    """The files a face reads that are named by where they are, as
    fontspec finds them: with a Path, the Path, each name (the face's,
    and BoldFont's and the rest, "*" the face's), and the Extension run
    together; without one, a name with a folder in it, or luaotfload's
    [file]. A Path with no face (\\defaultfontfeatures) is its folder.
    None for one a macro makes; [] where the face is named by its name
    alone. name None for options alone; options, texts of them."""
    pairs = font_options(options)
    path = next((v for k, v in reversed(pairs) if k == "Path" and v is not None), None)
    extension = next((v for k, v in reversed(pairs) if k == "Extension" and v), "")
    base = _unbraced(name) if name is not None else ""
    names = [base] if base else []
    for key, value in pairs:
        if key in FACE_KEYS and value:
            names.append(value)
        elif key == "FontFace" and value:
            # {series}{shape}{name}, or {series}{shape}{Font=name, ...}.
            groups, k = [], 0
            while k < len(value):
                k = _skip_space(value, k)
                group, after = _scanned_group(value, k)
                if group is None:
                    break
                groups.append(group)
                k = after
            if len(groups) == 3:
                face = dict(font_options([groups[2]])).get("Font") \
                    if "Font=" in groups[2] else groups[2]
                if face:
                    names.append(face)
    if path is not None:
        if NOT_LITERAL.search(path) or NOT_LITERAL.search(extension):
            return [None]
        if not names:
            return [path]
        return [None if NOT_LITERAL.search(n) else path + n.replace("*", base) + extension
                for n in names]
    files = []
    for n in names:
        n = n.replace("*", base)
        if NOT_LITERAL.search(n):
            files.append(None)
        elif n.startswith("["):
            found = request_file(n)
            if found != "":
                files.append(found)
        elif _by_place(n):
            files.append(n + extension)
    return files


def _bracketed(text, j):
    """The optional arguments ([...]) from j, and the index after them."""
    found = []
    while True:
        k = _skip_space(text, j)
        if k >= len(text) or text[k] != "[":
            return found, j
        group, after = _group(text, k, "[", "]")
        if group is None:
            return found, j
        found.append(group)
        j = after


def _face_names(text, i, how, skip):
    """The files a face's command names by where they are (face_files),
    the command's own name ending at i."""
    if how == "tex_font":
        j = _skip_space(text, i)
        match = CONTROL_SEQUENCE.match(text, j)
        if not match:
            return []       # \font alone, the font in use
        j = _skip_space(text, match.end())
        if j < len(text) and text[j] == "=":
            j = _skip_space(text, j + 1)
        if j >= len(text) or text[j] in "}%":
            return []
        if text[j] == '"':
            end = text.find('"', j + 1)
            request = text[j + 1:end if end > 0 else len(text)]
        elif text[j] == "{":
            request, _ = _group(text, j)
            if request is None:
                return [None]
        elif text[j] == "\\":
            return [None]
        else:
            k = j
            while k < len(text) and text[k] not in " \t\r\n\\{}%":
                k += 1
            request = text[j:k]
        found = request_file(request)
        return [] if found == "" else [found]
    if how == "features":
        _, j = _bracketed(text, i)
        group, _ = _group(text, _skip_space(text, j))
        return [] if group is None else face_files(None, [group])
    j = _skip_space(text, i)
    if how == "cs_face":
        match = CONTROL_SEQUENCE.match(text, j)
        if not match:
            return [None]
        j = match.end()
    options, j = _bracketed(text, j)
    for _ in range(skip):
        k = _skip_space(text, j)
        _, after = _group(text, k)
        if after == k:
            return [None]
        more, j = _bracketed(text, after)
        options += more
    k = _skip_space(text, j)
    name, after = _group(text, k)
    if name is None:
        return [None]
    more, _ = _bracketed(text, after)
    return face_files(name, options + more)


def resolve(name, kind, starts, readable):
    """Why name, written out, may not be read, or None: from each folder
    of starts, as TeX finds a name from the folder it runs in and the
    folders on its paths, and as it is when it's a full path, each with
    the extension TeX adds (EXTENSIONS)."""
    name = name.strip().strip('"')
    if not name:
        return None
    for start in ([None] if os.path.isabs(name) else starts):
        place = os.path.normpath(name if start is None else os.path.join(start, name))
        for candidate in [place] + [place + e for e in EXTENSIONS.get(kind, ())]:
            real = os.path.realpath(candidate)
            if kind == "font" and (allowed_elsewhere(real) or real in font_folders()):
                continue
            if kind not in ("picture", "font") and allowed_elsewhere(real, fonts=False):
                continue
            if kind == "picture" and (_under(real, OWN)
                                      or any(_under(real, t) for t in tex_trees())):
                continue
            why = readable(real)
            if why:
                return why
    return None


def scan(text, where, starts, readable, first_line=1):
    """Findings for text, LaTeX the book supplies, from where (a file's
    path from the project's folder, or a page's raw LaTeX said in
    words): a reading command's name written out that resolves outside
    what readable allows, from any of starts, stops; a name a macro
    makes, Lua, shell escape, and \\openout are noted."""
    found = Findings()
    lines, lua = runnable(text)
    for number, environment in lua:
        found.notes.append((where, number + first_line - 1, "lua",
                            "\\begin{" + environment + "}"))
    for index, line in enumerate(lines):
        number = index + first_line
        # A command's arguments may run on to the next lines.
        tail = "\n".join([line] + lines[index + 1:index + 4])
        for match in COMMAND.finditer(line):
            command = match.group(1)
            if command == "write" and re.match(r"\s*18\b", line[match.end():]):
                found.notes.append((where, number, "shell", "\\write18"))
                continue
            if command in UNFOLLOWED:
                kind = UNFOLLOWED[command]
                if kind:
                    found.notes.append((where, number, kind, "\\" + command))
                continue
            if command not in READERS:
                continue
            skip, how, kind = READERS[command]
            for name in names_at(tail, match.end(), how, skip):
                # A name a macro makes shown to its 200th character: a
                # stranger's thousands nested had each kept the rest.
                shown = "\\" + command + ("{" + (name if len(name) <= 200 else name[:200] + "...")
                                           + "}" if name is not None else "")
                if name is None or NOT_LITERAL.search(name):
                    found.notes.append((where, number, "made", shown))
                    continue
                why = resolve(name, kind, starts, readable)
                if why:
                    found.stops.append((where, number, "\\" + command, name, why))
    return found


def read_names(text):
    """[(command, name, kind)] for each name a reading command (READERS)
    in text, LaTeX, gives written out: what it reads by name, before TeX
    adds an extension (EXTENSIONS). A name a macro makes, Lua, shell
    escape, and \\openout are left out, as scan() notes them."""
    found = []
    lines, _lua = runnable(text)
    for index, line in enumerate(lines):
        tail = "\n".join([line] + lines[index + 1:index + 4])
        for match in COMMAND.finditer(line):
            command = match.group(1)
            if command not in READERS:
                continue
            skip, how, kind = READERS[command]
            for name in names_at(tail, match.end(), how, skip):
                if name is not None and not NOT_LITERAL.search(name) \
                        and name.strip().strip('"'):
                    found.append((command, name.strip().strip('"'), kind))
    return found


def scan_file(path, where, starts, readable):
    """scan() of a file of LaTeX."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read(LARGEST)
    except OSError:
        return Findings()
    return scan(text, where, starts, readable)


def tex_files(folder):
    """The files under folder that TeX reads as TeX (TEX_EXTENSIONS), by
    path from it, in order; a dot name and a linked folder passed over,
    as a part's reading does."""
    found = []
    for top, folders, files in os.walk(folder):
        folders[:] = sorted(f for f in folders if not f.startswith(".")
                            and not os.path.islink(os.path.join(top, f)))
        for name in sorted(files):
            if not name.startswith(".") and os.path.splitext(name)[1].lower() in TEX_EXTENSIONS:
                found.append(os.path.relpath(os.path.join(top, name), folder))
    return found


def raw_latex(node, found=None, page=None, pages=None):
    """[(page, text)] for every raw LaTeX block and inline in a Pandoc
    document's JSON, node, its metadata's too, each with the page it's
    on: the id of the nearest page Div pages names (pages: a set of
    ids), or None."""
    if found is None:
        found = []
    if isinstance(node, dict):
        kind = node.get("t")
        if kind in ("RawBlock", "RawInline"):
            content = node.get("c") or ["", ""]
            if len(content) == 2 and str(content[0]).lower() in ("latex", "tex", "beamer"):
                found.append((page, str(content[1])))
            return found
        if kind == "Div" and pages:
            try:
                ident = node["c"][0][0]
            except (KeyError, IndexError, TypeError):
                ident = None
            if ident in pages:
                page = ident
        for value in node.values():
            if isinstance(value, (dict, list)):
                raw_latex(value, found, page, pages)
    elif isinstance(node, list):
        for value in node:
            raw_latex(value, found, page, pages)
    return found


TEMPLATE_PARTIAL = re.compile(r"\$\{?\s*(?:[\w.-]+:)?([\w.-]+)\(\)")


def template_files(path):
    """A Pandoc template and the partials it names that are beside it,
    as Pandoc looks for them: its folder, the template's extension added
    where the name has none."""
    found, todo = [], [os.path.abspath(path)]
    extension = os.path.splitext(path)[1]
    while todo:
        current = todo.pop(0)
        if current in found or not os.path.isfile(current):
            continue
        found.append(current)
        try:
            with open(current, encoding="utf-8", errors="replace") as fh:
                text = fh.read(LARGEST)
        except OSError:
            continue
        for name in TEMPLATE_PARTIAL.findall(text):
            if "/" in name or name.startswith("."):
                continue
            partial = os.path.join(os.path.dirname(current), name)
            if not os.path.splitext(name)[1]:
                partial += extension
            todo.append(partial)
    return found


def stop_lines(stops):
    """What to say of each name that leads outside, a line each."""
    return [f"  {where}" + (f", line {number}" if number else "")
            + (f": {command}{{{name}}}" if command.startswith("\\") else f": {command} {name}")
            + f", {why}." for where, number, command, name, why in stops]


def part_of(project):
    """The part a run builds, or None for a plain folder."""
    return project.part() if hasattr(project, "part") else None


def stop_message(stops, part, nothing):
    """The message that stops a run whose LaTeX names files outside; part
    None for a plain folder."""
    own = f"src/{part}/" if part else "the folder"
    return (f"Stopping: the book's LaTeX names {len(stops)} file(s) outside what the part "
            f"reads, its own sources ({own}):\n" + "\n".join(stop_lines(stops))
            + f"\nCopy each file into {own}, keeping no link to where it was, and name "
            "the copy there. A package, class, bibliography, or other file of LaTeX's that's "
            "yours and kept elsewhere can be read for one run with --allow-read FOLDER, which "
            "a build to be packed can't use; a picture can't." + (" " + nothing if nothing
                                                                  else ""))


def note_lines(notes, most=3):
    """A warning for what the scan can't follow, a line for each kind,
    with its first places; [] for none."""
    if not notes:
        return []
    kinds = []
    for _w, _n, kind, _t in notes:
        if kind not in kinds:
            kinds.append(kind)
    lines = [f"WARNING: the book's LaTeX does {len(notes)} thing(s) that no check before "
             "LaTeX runs can follow. LaTeX's own list of the files it opened is checked after "
             "it runs, but Lua can read a file that list doesn't name:"]
    for kind in kinds:
        these = [(w, n, t) for w, n, k, t in notes if k == kind]
        places = "; ".join(f"{t} at {w}" + (f", line {n}" if n else "")
                           for w, n, t in these[:most])
        more = f"; and {len(these) - most} more" if len(these) > most else ""
        lines.append(f"  It {NOTES[kind]} ({len(these)}): {places}{more}.")
    # sandbox.INSIDE, which imports this module.
    if os.environ.get("TEXTBOOKIMPROVER_SANDBOX"):
        lines.append("  The run's sandbox keeps it from what's outside the project "
                     "(docs/layout.md, The sandbox).")
    else:
        lines.append("  This run isn't sandboxed (--no-sandbox), so build only a book you trust "
                     "(docs/layout.md, The sandbox).")
    return lines


# -- the part's rule, for a project or a plain folder ----------------------

def rule(project, part=None, also=()):
    """Why a part's LaTeX may not read a path, or None: what the part may
    read (projectpaths.Tree.unreadable), and the folders also names, the
    build's own. project is the path module's object; for a plain folder
    (projectpaths.Project), the folder itself."""
    own = [os.path.realpath(a) for a in also]

    def why(path):
        real = os.path.realpath(path)
        if any(_under(real, folder) for folder in own):
            return None
        if hasattr(project, "unreadable"):
            return project.unreadable(real, part)
        if project.inside(real):
            return None
        return "which leads out of the folder"
    return why


def formulas(node, found=None):
    """[text] of every formula in a Pandoc document's JSON, node, its
    metadata's too. LaTeX sets a formula's TeX as it's written, so it
    runs what raw LaTeX would."""
    if found is None:
        found = []
    if isinstance(node, dict):
        if node.get("t") == "Math":
            content = node.get("c") or [None, ""]
            if len(content) == 2:
                found.append(str(content[1]))
            return found
        for value in node.values():
            if isinstance(value, (dict, list)):
                formulas(value, found)
    elif isinstance(node, list):
        for value in node:
            formulas(value, found)
    return found


def scan_document(document, where, starts, readable, formula_where=None):
    """Findings for a Pandoc document's raw LaTeX and its formulas, its
    metadata's too (header-includes, include-before, and the rest), each
    block said to be in where (a page's raw LaTeX, the PDF's metadata)
    and each formula in formula_where (where, with "raw LaTeX" made
    "formula", when it isn't given)."""
    found = Findings()
    if formula_where is None:
        formula_where = where.replace("raw LaTeX", "formula")
    blocks = [(where, text) for _page, text in raw_latex(document)]
    blocks += [(formula_where, text) for text in formulas(document)]
    for said, text in blocks:
        one = scan(text, said, starts, readable)
        # A block's lines aren't the source's, so none is given.
        found.stops += [(w, None, c, n, y) for w, _n, c, n, y in one.stops]
        found.notes += [(w, None, k, t) for w, _n, k, t in one.notes]
    return found


def scan_files(folder, names, shown, starts, readable):
    """Findings for files of LaTeX: names, paths from folder, each said as
    shown(name) gives it."""
    found = Findings()
    for name in names:
        found.extend(scan_file(os.path.join(folder, name), shown(name), starts, readable))
    return found


def report(findings, say, part, nothing):
    """Say what the scan noted, as one warning; and stop, raising
    SystemExit with the message, if a name leads outside."""
    for line in note_lines(findings.notes):
        say(line)
    if findings.stops:
        raise SystemExit(stop_message(findings.stops, part, nothing))


def shown(top, path):
    """A file's path as a message shows it: from the project's folder,
    top, inside it, and whole outside it, where the person has to find
    it."""
    top = os.path.realpath(top)
    real = os.path.realpath(path)
    return os.path.relpath(real, top) if _under(real, top) and real != top else real

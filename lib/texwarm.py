"""luaotfload's caches built by TextbookImprover alone, and copied into
each run's own TeX folders before anything reads them.

A run gives LaTeX TeX's variable tree and caches of its own
(sandbox.use_own_tex). Empty, they cost every run luaotfload's list of
fonts, which its first LuaLaTeX run builds by opening every font it can
find, and each face's tables: LuaTeX's list of what it opened then names
hundreds of the system's fonts, and the read check after LaTeX
(texreads.why_not) stops the build on any that fontconfig doesn't list,
such as Ubuntu's unifont_sample.ttf (fonts-unifont), as well as
spending several seconds a run. So the run that holds the lock fills its
folders first:

    texwarm.seed([texmf_var, font_lookups])

which copies a warm copy (warm_folder) into each, building the copy
first where there's none for this TeX and these fonts. The copy is built
by luaotfload-tool and a LuaLaTeX page of TextbookImprover's own
(WARM_PAGE), neither reading anything of a book's, in a folder outside
every project, under the person's cache folder
(~/.cache/textbookimprover/tex/, under XDG_CACHE_HOME where it's set),
named for what it was built from (fingerprint): LuaTeX's engines,
luaotfload's files and blacklist, TeX's trees and their ls-R files, the
fonts fontconfig lists, the fontconfig settings luaotfload reads, and
the faces in TEXMFHOME; not the lualatex a PATH finds first, which may be
a script that runs the engine, as a test's is, and would name a copy of
its own for the same caches. A copy is put in place whole (built in a
folder of its own, then renamed), and the newest MOST_KEPT are kept,
the copies taken out only under the lock held alone, and a copy read
only under the lock held shared, so none is taken out as a run reads it.
Where none can be had, or the run's folder holds no list once it's read,
the run's own folder is given luaotfload's list instead (names_into),
built before any LaTeX of the run, so LaTeX still opens no font it
doesn't set.

No run writes the warm copy: it's copied before the sandbox starts, which
doesn't show it, and without the sandbox LuaTeX's rule for a page's Lua
(kpathsea's openout_any = p) takes no path under it, since it isn't under
TEXMFVAR, TEXMFSYSVAR, or TEXMFOUTPUT. It's kept as well as the person's
own cache folder is, as TEXMFHOME's files are, which every run reads too.
Only a copy's regular files are taken: a link or anything else in it is
passed over, so LaTeX's folder holds no link a page's Lua could write
through.

A folder of warm copies that can't be written, as a service keeps one
it built into its image, root's and read-only, is read all the same
(closed): no lock file can be made there, and none is wanted, the lock
being against a copy taken out as it's read, which nobody who can't
write the folder can do. It's read only where nobody but this person
and root could have changed the copy, anything in it, or a folder that
leads to it, since what's in a copy is Lua that LaTeX loads. Nothing is
built there and no copy is taken out: where it has none for this TeX
and these fonts, the run's own folder is given luaotfload's list, as
where no copy can be had at all.
"""

import hashlib
import os
import secrets
import shutil
import stat
import subprocess
import time

try:
    import fcntl
except ImportError:  # not on Windows, where the copy is built without a lock
    fcntl = None

import texreads

# The copies kept: the newest, by when each was last used.
MOST_KEPT = 4
# A folder a build left behind, stopped, taken out once it's this old.
STALE_SECONDS = 3600
# What TEXMFVAR is while the fingerprint asks kpsewhich for TeX's trees,
# so that they name no run's folder.
PLACEHOLDER = os.path.join(os.sep, "nonexistent", "textbookimprover-texmf-var")
# luaotfload's list of fonts, in a folder its caches are in.
NAMES = os.path.join("luatex-cache", "generic", "names")
# Files a walk of TEXMFHOME's fonts reads at most.
MOST_HOME_FONTS = 5000
# What the copy's build is given at most, each step.
BUILD_SECONDS = 600

# The page the copy's LuaLaTeX run sets: the default page's faces, as
# bin/build-pdf.py's FAMILIES, PLEX_SHAPES, and PLEX_MATH name them, each
# where TeX has it, Latin Modern, fontspec's and unicode-math's own, in
# each shape, and a deck's, as bin/ltx-talk.latex sets them, so that their
# tables are in the copy. A deck's had been written into each run's cache
# by its decks' first LaTeX runs, several at once (measured 2026-12-16:
# New Computer Modern Sans in six files, its math, Latin Modern's 6 and 8
# point, DejaVu Sans, and HarfBuzz's two for the fallback).
WARM_PAGE = r"""\documentclass{article}
\usepackage{fontspec}
\usepackage{unicode-math}
\IfFontExistsTF{IBMPlexSerif-Regular.otf}{\setmainfont{IBMPlexSerif}[Extension=.otf,
  UprightFont=*-Regular,BoldFont=*-Bold,ItalicFont=*-Italic,BoldItalicFont=*-BoldItalic]}{}
\IfFontExistsTF{IBMPlexSans-Regular.otf}{\setsansfont{IBMPlexSans}[Extension=.otf,
  UprightFont=*-Regular,BoldFont=*-Bold,ItalicFont=*-Italic,BoldItalicFont=*-BoldItalic]}{}
\IfFontExistsTF{IBMPlexMono-Regular.otf}{\setmonofont{IBMPlexMono}[Extension=.otf,
  UprightFont=*-Regular,BoldFont=*-Bold,ItalicFont=*-Italic,BoldItalicFont=*-BoldItalic]}{}
\IfFontExistsTF{IBMPlexMath-Regular.otf}{\setmathfont{IBMPlexMath-Regular.otf}}{}
\begin{document}
a \textbf{a} \textit{a} \textbf{\textit{a}}
\textsf{a \textbf{a} \textit{a} \textbf{\textit{a}}}
\texttt{a \textbf{a} \textit{a} \textbf{\textit{a}}}
$a+b$
{\fontspec{Latin Modern Roman}a \textbf{a} \textit{a} \textbf{\textit{a}}}
{\fontspec{Latin Modern Sans}a \textbf{a}}
{\fontspec{Latin Modern Mono}a}
\setmathfont{Latin Modern Math}$a+b$
% A deck's faces, as bin/ltx-talk.latex sets them, its fallback's in
% HarfBuzz's mode among them, and the sizes a slide's small text and
% scripts take: without them every deck's first LaTeX run writes their
% tables into the run's cache, several decks of a run at once.
\newcommand\oerwarm[1]{\IfFontExistsTF{#1}{{\font\oerwarmfont={file:#1:mode=node;} at 10pt
  \oerwarmfont a}}{}}
\oerwarm{NewCMSans10-Regular.otf}\oerwarm{NewCMSans10-Bold.otf}
\oerwarm{NewCMSans10-Oblique.otf}\oerwarm{NewCMSans10-BoldOblique.otf}
\oerwarm{NewCMSans08-Regular.otf}\oerwarm{NewCMSans08-Oblique.otf}
\oerwarm{NewCMSansMath-Regular.otf}\oerwarm{lmroman6-regular.otf}\oerwarm{lmroman8-regular.otf}
\IfFontExistsTF{NewCMSans10-Regular.otf}{%
  \IfFontExistsTF{DejaVu Sans}
    {\directlua{luaotfload.add_fallback("oerfallback", {"file:NewCMSans10-Regular.otf:mode=node;", "Latin Modern Math:mode=harf;", "DejaVu Sans:mode=harf;"})}}
    {\directlua{luaotfload.add_fallback("oerfallback", {"file:NewCMSans10-Regular.otf:mode=node;", "Latin Modern Math:mode=harf;"})}}%
  {\fontspec{NewCMSans10-Regular.otf}[RawFeature={fallback=oerfallback}]a}}{}
\end{document}
"""


def root(environ=None):
    """The folder the warm copies are kept in: textbookimprover/tex/ in
    the person's cache folder."""
    environ = os.environ if environ is None else environ
    cache = environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(cache, "textbookimprover", "tex")


def _stat(path):
    try:
        found = os.stat(path)
    except OSError:
        return "-"
    return f"{found.st_size}:{found.st_mtime_ns}"


def _ask(args, env):
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=60, env=env,
                              stdin=subprocess.DEVNULL, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _listing(folder, most=None):
    """Each file under folder with its size and time, in order; at most
    most of them."""
    found = []
    for top, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(top, name)
            found.append(path + "=" + _stat(path))
            if most and len(found) >= most:
                return found
    return found


def fingerprint(environ=None):
    """What a warm copy is built from, as a name for it; None where TeX
    can't be asked (no kpsewhich, or no luaotfload-tool)."""
    environ = os.environ if environ is None else environ
    if not shutil.which("luaotfload-tool", path=environ.get("PATH")):
        return None
    pinned = texreads.tex_environment(PLACEHOLDER, environ)
    if "TEXMF" not in pinned:
        return None
    env = {k: v for k, v in environ.items() if k not in texreads.TEX_VARIABLES}
    env.update(texreads.person_tex(environ))
    env.update(pinned)
    # The page too, so that a page that sets more faces makes a new copy.
    parts = ["TEXMF=" + pinned["TEXMF"], "TEXMFDBS=" + pinned["TEXMFDBS"],
             "page=" + hashlib.sha256(WARM_PAGE.encode("utf-8")).hexdigest()]
    # The engines, not lualatex: a script that runs one (a test's that
    # notes each run) would otherwise name a copy of its own, built in the
    # middle of a run of the suites.
    for program in ("luahbtex", "luatex", "luaotfload-tool", "kpsewhich"):
        found = shutil.which(program, path=environ.get("PATH"))
        real = os.path.realpath(found) if found else "-"
        parts.append(f"{program}={real}={_stat(real)}")
    for tree in _ask(["kpsewhich", "--expand-braces=" + pinned["TEXMFDBS"]], env).split(
            os.pathsep):
        tree = tree.strip().lstrip("!")
        if tree:
            parts.append("ls-R=" + tree + "=" + _stat(os.path.join(tree, "ls-R")))
    for name in ("luaotfload-main.lua", "luaotfload-database.lua", "luaotfload.conf",
                 "luaotfload-blacklist.cnf"):
        path = _ask(["kpsewhich", name], env)
        parts.append(f"{name}={path}={_stat(path) if path else '-'}")
    config = environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    parts.append("luaotfloadrc=" + _stat(os.path.join(config, "luaotfload", "luaotfload.conf")))
    for path in sorted(texreads.font_files()):
        parts.append("font=" + path + "=" + _stat(path))
    for folder in texreads.font_settings():
        if os.path.isdir(folder):
            parts.extend("conf=" + line for line in _listing(folder, 2000))
        else:
            parts.append("conf=" + folder + "=" + _stat(folder))
    home = _ask(["kpsewhich", "-var-value=TEXMFHOME"], env)
    if home and os.path.isdir(os.path.join(home, "fonts")):
        parts.extend("home=" + line
                     for line in _listing(os.path.join(home, "fonts"), MOST_HOME_FONTS))
    return hashlib.sha256("\n".join(parts).encode("utf-8", "surrogateescape")).hexdigest()[:24]


def has_names(folder):
    """Whether folder holds luaotfload's list of fonts."""
    names = os.path.join(folder, NAMES)
    return os.path.isdir(names) and any(
        n.startswith("luaotfload-names.") for n in os.listdir(names))


def tex_env(folder, environ=None):
    """The environment a program of TeX's is given with folder as TeX's
    variable tree and caches (texreads.tex_environment)."""
    environ = os.environ if environ is None else environ
    env = {k: v for k, v in environ.items() if k not in texreads.TEX_VARIABLES}
    env.update(texreads.tex_environment(folder, environ))
    return env


def names_into(folder, environ=None):
    """luaotfload's list of fonts built into folder by luaotfload-tool,
    reading only TeX's and the system's fonts; whether it's there."""
    tool = shutil.which("luaotfload-tool", path=(environ or os.environ).get("PATH"))
    if not tool:
        return False
    os.makedirs(folder, exist_ok=True)
    try:
        subprocess.run([tool, "--update", "--force", "--quiet"], cwd=folder,
                       env=tex_env(folder, environ), capture_output=True,
                       timeout=BUILD_SECONDS, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    return has_names(folder)


def _fresh(where, prefix):
    """A new folder in where, the person's alone, its name prefix and
    sixteen hex digits."""
    while True:
        path = os.path.join(where, prefix + secrets.token_hex(8))
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            continue
        return path


def _build(where, key, environ):
    """A warm copy built in a folder of its own in where, then renamed to
    key; its path, or None."""
    folder = _fresh(where, ".building-")
    try:
        if not names_into(folder, environ):
            return None
        latex = shutil.which("lualatex", path=environ.get("PATH"))
        if latex:
            page = _fresh(where, ".page-")
            try:
                with open(os.path.join(page, "warm.tex"), "w", encoding="utf-8") as fh:
                    fh.write(WARM_PAGE)
                subprocess.run([latex, "-interaction=nonstopmode", "-halt-on-error",
                                "-no-shell-escape", "warm.tex"], cwd=page,
                               env=tex_env(folder, environ), capture_output=True,
                               timeout=BUILD_SECONDS, stdin=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                pass
            finally:
                shutil.rmtree(page, ignore_errors=True)
        final = os.path.join(where, key)
        try:
            os.rename(folder, final)
        except OSError:
            return final if os.path.isdir(final) and not os.path.islink(final) else None
        folder = None
        return final
    finally:
        if folder:
            shutil.rmtree(folder, ignore_errors=True)


def _prune(where, keep):
    """The copies in where but the newest MOST_KEPT, keep among them,
    taken out, and a stopped build's folder once it's STALE_SECONDS old."""
    copies = []
    now = time.time()
    for name in os.listdir(where):
        path = os.path.join(where, name)
        if os.path.islink(path) or not os.path.isdir(path):
            continue
        if name.startswith("."):
            if now - os.lstat(path).st_mtime > STALE_SECONDS:
                shutil.rmtree(path, ignore_errors=True)
            continue
        copies.append((os.lstat(path).st_mtime, path))
    copies.sort(reverse=True)
    for _when, path in copies[MOST_KEPT:]:
        if path != keep:
            shutil.rmtree(path, ignore_errors=True)


def _writable(where):
    """Whether this process could write in where."""
    return os.access(where, os.W_OK)


def closed(where, copy):
    """Whether copy, a warm copy in where, may be read with no lock held:
    it's a folder with luaotfload's list in it, this process can't write
    in where, and nobody but this person and root could have changed the
    copy, anything in it, where, or a folder above (what
    playwrightenv asks of a virtual environment: whose each file and
    folder is, who can write in it, and the folders above, as the copy's
    named and as its links lead, as far as the home folder). A cache built into a service's image is so, and a
    person's own made read-only. One that someone else could have written
    in isn't read at all: a run without a sandbox would load its Lua."""
    import playwrightenv
    try:
        if _writable(where) or os.path.islink(copy) or not os.path.isdir(copy) \
                or not has_names(copy):
            return False
        for folder in (where, copy):
            found = os.lstat(folder)
            if stat.S_ISLNK(found.st_mode) or found.st_uid not in (0, os.geteuid()) \
                    or playwrightenv.others_write(found):
                return False
        # By its real path too: a ~/.cache that's a link is asked about where
        # it leads, and, by the name alone, not the folders that's in.
        return playwrightenv.open_within(copy) is None \
            and playwrightenv.open_above(copy) is None \
            and playwrightenv.open_above(os.path.realpath(copy)) is None
    except OSError:
        return False


def _lock(where, shared=False):
    """The warm copies' lock, held alone to build and take out copies or
    shared to read one; its descriptor, which closing lets go."""
    os.makedirs(where, mode=0o700, exist_ok=True)
    lock = os.open(os.path.join(where, ".lock"),
                   os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    if fcntl:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        except OSError:
            os.close(lock)
            raise
    return lock


def warm_folder(environ=None):
    """The warm copy for this TeX and these fonts, built first where
    there's none; None where it can't be had (no TeX, or a cache folder
    that can't be written and holds none that may be read: closed)."""
    environ = os.environ if environ is None else environ
    key = fingerprint(environ)
    if not key:
        return None
    where = root(environ)
    final = os.path.join(where, key)
    try:
        lock = _lock(where)
    except OSError:
        return final if closed(where, final) else None
    try:
        if not (os.path.isdir(final) and not os.path.islink(final) and has_names(final)):
            if os.path.lexists(final):
                if os.path.islink(final) or not os.path.isdir(final):
                    return None
                shutil.rmtree(final, ignore_errors=True)
            final = _build(where, key, environ)
            if not final:
                return None
        os.utime(final)
        _prune(where, final)
        return final
    except OSError:
        return None
    finally:
        os.close(lock)


def _raise(error):
    raise error


def copy_into(source, folder):
    """Each regular file under source copied into folder, as it's laid out
    there; a link, and anything but a file or a folder, passed over. A
    folder that can't be read raises OSError, where os.walk would pass it
    over."""
    for top, dirs, files in os.walk(source, onerror=_raise):
        target = os.path.normpath(os.path.join(folder, os.path.relpath(top, source)))
        os.makedirs(target, exist_ok=True)
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(top, d))]
        for name in files:
            path = os.path.join(top, name)
            found = os.lstat(path)
            if stat.S_ISREG(found.st_mode):
                shutil.copy2(path, os.path.join(target, name), follow_symlinks=False)
                if not found.st_mode & stat.S_IWUSR:
                    # A file of a cache kept read-only: the run's own copy
                    # is the run's to write, as luaotfload does.
                    os.chmod(os.path.join(target, name),
                             stat.S_IMODE(found.st_mode) | stat.S_IWUSR)


def _copied(warm, folders):
    """Each folder given a copy of warm, read under the lock held shared,
    so that no run takes it out as it's read, or with none where the
    folder it's in can't be written and it may be read so (closed);
    whether the first then holds luaotfload's list."""
    where = os.path.dirname(warm)
    try:
        lock = _lock(where, shared=True)
    except OSError:
        if not closed(where, warm):
            raise
        lock = None
    try:
        if not (os.path.isdir(warm) and not os.path.islink(warm) and has_names(warm)):
            return False
        for folder in folders:
            copy_into(warm, folder)
    finally:
        if lock is not None:
            os.close(lock)
    return has_names(folders[0])


def seed(folders, environ=None):
    """Fill a run's own TeX folders before anything reads them: each a
    copy of the warm copy (warm_folder), or, where none can be had or the
    first holds no list once it's copied, the first given luaotfload's
    list of fonts (names_into) and the others a copy of it. How they were
    filled: "warm", "names", "none" where luaotfload-tool built no list,
    or None where TeX can't be asked."""
    environ = os.environ if environ is None else environ
    if not folders:
        return None
    # Twice: a copy another run took out between finding it and reading
    # it is built again.
    for _ in range(2):
        warm = warm_folder(environ)
        if not warm:
            break
        try:
            if _copied(warm, folders):
                return "warm"
        except OSError:
            pass
    if not shutil.which("luaotfload-tool", path=environ.get("PATH")):
        return None
    if not names_into(folders[0], environ):
        return "none"
    for folder in folders[1:]:
        copy_into(folders[0], folder)
    return "names"

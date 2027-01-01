"""The sandbox a run converts in: what it can see, write, and reach.

A book can make the programs a run starts read files: raw LaTeX's
\\input, Lua's io.open and io.lines, a picture a page names, a writer that
fetches what a page names by URL. The read checks stop what can be found
by reading the book (texreads, convert.py's check_reads); a sandbox is
the wall behind them, for what can't be found that way.

    kind, why = sandbox.available()          # "bwrap", "landlock", or None
    code = sandbox.run(kind, command, base, part, ...)

A run of one part, once it has unpacked the part's upstream file and
made its sidecars UTF-8, starts itself again inside the sandbox and
waits for it (convert.py's enter_sandbox). Inside:

- bubblewrap (bwrap), where it works: the system's programs and
  libraries (/usr), the parts of /etc a run reads (SHOWN_ETC, and of
  /etc/ssl the certificates and OpenSSL's settings alone, SHOWN_SSL), a
  passwd, group, and hosts file of its own, TeX's trees,
  TextbookImprover's folder, its Python, the programs on the path and
  the tools the environment names (program_folders, installed; of a
  folder that keeps a person's secrets, its bin/ alone, keeps_secrets),
  and the links on the way to them (links_made), the person's own fonts,
  and the project, all read-only; output/ writable; /tmp and
  the home folder empty and writable, and gone when the run ends; no
  network; a new session, so it can't type into the terminal it was
  started from.
- Landlock, where bubblewrap doesn't work: the same folders, read-only,
  and output/ writable, but an outside file's name and size are still
  visible, though not its contents, /etc's passwd is the system's, and
  TCP is refused only from Landlock's version 4 (Linux 6.7). /proc is
  shown whole to TextbookImprover's own scripts and the browser, and to
  none of the other programs a run starts (narrow_started).
- With neither, the run stops, unless --no-sandbox.

The environment inside is TextbookImprover's own list (KEPT, KEPT_PREFIXES),
anything else dropped, with --sandbox-env NAME for one more; and
--sandbox-read PATH shows one more file or folder, read-only.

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

import atexit
import ctypes
import json
import os
import re
import shutil
import signal
import subprocess
import sys

import playwrightenv
import projectpaths
import texreads
import texwarm

# The variable a run inside is started with, naming the sandbox; the run
# inside believes it only when the sandbox can be seen (inside()).
INSIDE = "TEXTBOOKIMPROVER_SANDBOX"
# What a run under Landlock shows (landlock_paths), as JSON: what a
# program the run starts is shown to read again, /proc left out
# (narrow_started).
SHOWN_VARIABLE = "TEXTBOOKIMPROVER_SANDBOX_SHOWN"
# The programs a run under Landlock starts with /proc as the run has it:
# the browser that checks pages and what drives it (Playwright's driver,
# a node), which read their own processes' entries there.
KEEP_PROC = ("node", "nodejs", "chrome", "chromium", "chromium-browser", "google-chrome",
             "headless_shell")
OWN = texreads.OWN

# The environment a run keeps inside, by name and by prefix: the locale and
# the clock, the path, Python's, TeX's, Pandoc's, TextbookImprover's own,
# and each tool's (convert.py, outputcheck, pdfcheck, acecheck, axecheck,
# decksave, the reveal.js copy). A token, a key, an agent's socket, the
# display, and a proxy aren't among them.
KEPT = ("PATH", "LANG", "LANGUAGE", "TZ", "TERM", "COLUMNS", "LINES", "NO_COLOR",
        "SOURCE_DATE_EPOCH", "HOME", "USER", "LOGNAME", "TMPDIR",
        "PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONIOENCODING", "PYTHONUTF8",
        "PYTHONHASHSEED", "PYTHONWARNINGS", "VIRTUAL_ENV",
        "JAVACMD", "JAVA_HOME", "JAVA_OPTS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS",
        "EPUBCHECK_JAR", "VNU_JAR", "VERAPDF", "VERAPDF_WCAG", "ACE", "AXE_CORE_DIR",
        "PLAYWRIGHT_BROWSERS_PATH", "REVEALJS_DIR", "LIBREOFFICE", "CLASSPATH_PREFIX",
        "DOWNSAMPLED", "BOOK_LATEX_COLORS", "BOOK_LATEX_LAYOUT",
        "FONTCONFIG_FILE", "FONTCONFIG_PATH", "NODE_PATH", "PUPPETEER_EXECUTABLE_PATH")
KEPT_PREFIXES = ("LC_", "OER_", "TEXTBOOKIMPROVER_", "TEX", "KPSE", "BIBINPUTS", "BSTINPUTS",
                 "PANDOC")
# Variables whose value names a file or folder a program needs to see:
# the tools the environment names, and TeX's and Python's paths.
NAMING = ("EPUBCHECK_JAR", "VNU_JAR", "VERAPDF", "VERAPDF_WCAG", "ACE", "AXE_CORE_DIR",
          "PLAYWRIGHT_BROWSERS_PATH", "REVEALJS_DIR", "LIBREOFFICE", "JAVA_HOME", "JAVACMD",
          "VIRTUAL_ENV", "PYTHONPATH", "NODE_PATH", "TEXMFHOME", "TEXMFLOCAL", "TEXINPUTS",
          "FONTCONFIG_FILE", "FONTCONFIG_PATH", "PUPPETEER_EXECUTABLE_PATH")

# What of /etc a run reads (the traces of three books' builds, and what
# the programs it starts read besides): the dynamic loader's cache, the
# fonts' settings, the paper size, Perl's and latexmk's, TeX's, Java's,
# LibreOffice's, Ghostscript's, ImageMagick's, the XML catalogs, the
# certificates, the time zone, the media types Python's mimetypes reads,
# the links Debian's alternatives make. Inside bubblewrap, passwd, group,
# and hosts are files of the sandbox's own (written()), naming only the
# person running it.
SHOWN_ETC = ("alternatives", "fonts", "ghostscript", "gnutls", "ImageMagick-6",
             "ImageMagick-7", "java", "LatexMk", "ld.so.cache", "ld.so.conf", "ld.so.conf.d",
             "libpaper.d", "libreoffice", "localtime", "magic", "mime.types",
             "nsswitch.conf", "os-release", "papersize", "paperspecs", "perl",
             "texmf", "timezone", "xdg", "xml", "xpdfrc")
ETC_PREFIXES = ("java-", "ImageMagick")
# Of /etc/ssl, the certificates and OpenSSL's settings, and not the folder
# whole: its private/ holds the machine's keys, which the kernel keeps from
# most people but not from a run as root, a container's default, or as a
# member of ssl-cert, and what a book's program reads there can leave in
# its output (a file put there was read inside, as root; measured,
# 2026-12-18). Java's own certificates are under certs/.
SHOWN_SSL = ("certs", "cert.pem", "openssl.cnf")
# The person's own fonts and fontconfig's settings, under the home folder.
HOME_SHOWN = (".fonts", ".fonts.conf", ".fonts.conf.d", os.path.join(".local", "share", "fonts"),
              os.path.join(".config", "fontconfig"))
# The top of the system: shown read-only, or made the links they are.
TOP_SYSTEM = ("bin", "sbin", "lib", "lib32", "lib64", "libx32")


class Unavailable(Exception):
    """Why a sandbox can't be had here."""


# -- what's here --------------------------------------------------------------

def bwrap_works():
    """Whether bubblewrap is here and can make its namespaces: None, or why
    not, in words."""
    program = shutil.which("bwrap")
    if not program:
        return "bubblewrap (bwrap) isn't installed"
    command = [program, "--unshare-all", "--die-with-parent", "--ro-bind", "/usr", "/usr"]
    command += system_links()
    command += ["--proc", "/proc", "--dev", "/dev", "true"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"bubblewrap couldn't be started ({exc})"
    if done.returncode != 0:
        said = (done.stderr.strip().splitlines() or [""])[-1]
        return f"bubblewrap couldn't make its namespaces here ({said or done.returncode})"
    return None


def landlock_version():
    """Landlock's version (ABI) in this kernel, or 0."""
    if not sys.platform.startswith("linux"):
        return 0
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        version = libc.syscall(SYS_CREATE_RULESET, None, ctypes.c_size_t(0),
                               ctypes.c_uint32(1))
    except (OSError, AttributeError):
        return 0
    return version if version > 0 else 0


def available():
    """(kind, why): "bwrap" where bubblewrap works, else "landlock" where
    the kernel has it, else None, with why bubblewrap doesn't work."""
    why = bwrap_works()
    if why is None:
        return "bwrap", None
    if landlock_version():
        return "landlock", why
    return None, why


def landlock_warning(why, what="this run is sandboxed", browser=True):
    """The warning where Landlock stands in for bubblewrap (why, bubblewrap's
    reason), what it is that's sandboxed so: what Landlock doesn't refuse,
    which bubblewrap does. browser: whether what's sandboxed may start the
    browser that checks pages, which alone of what a run starts is shown
    /proc (narrow_started)."""
    version = landlock_version()
    return (f"WARNING: {why or 'bubblewrap is not used here'}, so {what} with Landlock (version {version}), which is weaker: a "
            "file outside what it shows can't be read, but its name and size can be seen"
            + (", and the browser that checks pages (--wcag) can read another program's "
               "command line" if browser else "")
            + (", and the network isn't refused here, Landlock refusing TCP only from its "
               "version 4 (Linux 6.7)" if version < 4 else
               ", and UDP, a DNS lookup among it, isn't refused")
            + "; a connection to a socket file on this machine isn't refused either, "
            "WSL's own among them. bubblewrap does better (sudo apt install bubblewrap).")


def _first_process():
    """What the first process here is called (/proc/1/comm), or None where
    that can't be read: bwrap in bubblewrap's process namespace, whose
    first process bubblewrap is."""
    try:
        with open("/proc/1/comm", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def inside():
    """The sandbox this run is in, or None: what INSIDE says, believed only
    where it shows (in bubblewrap's process namespace the first process is
    bubblewrap; under Landlock, / can't be listed). A run that says it's
    inside and isn't raises Unavailable. bubblewrap was once known by the
    run's own low process number, which a container's first programs have
    as well: with INSIDE set to bwrap there, by whatever starts the job,
    a run took itself for sandboxed and built with no sandbox and no word
    of it (measured, 2026-12-26). The name reads like a setting, and
    isn't one."""
    kind = os.environ.get(INSIDE)
    if not kind:
        return None
    if kind == "bwrap" and _first_process() == "bwrap":
        return kind
    if kind == "landlock":
        try:
            os.listdir("/")
        except PermissionError:
            return kind
    raise Unavailable(f"{INSIDE} says the run is inside {kind}, and it isn't")


def no_network(kind):
    """Whether kind, the sandbox a run is in (inside) or None, keeps what's
    in it from the network: bubblewrap does, and Landlock from its version
    4 (Linux 6.7), the first to refuse TCP."""
    return kind == "bwrap" or kind == "landlock" and landlock_version() >= 4


def within():
    """The sandbox this process is in, a run's or one its programs were
    started in, or None: what INSIDE says, believed only where it shows
    (in bubblewrap's process namespace its first process is bubblewrap;
    under Landlock, / can't be listed). inside() is the run's own test,
    by the same signs, which raises where INSIDE says what isn't so."""
    kind = os.environ.get(INSIDE)
    if kind == "bwrap":
        if _first_process() == "bwrap":
            return kind
    elif kind == "landlock":
        try:
            os.listdir("/")
        except PermissionError:
            return kind
    return None


# -- what's shown -------------------------------------------------------------

def system_links():
    """bubblewrap's arguments for /bin, /lib and the rest: a link where the
    system has one (/bin -> usr/bin), the folder read-only where it has a
    folder."""
    args = []
    for name in TOP_SYSTEM:
        path = os.path.join(os.sep, name)
        if os.path.islink(path):
            args += ["--symlink", os.readlink(path), path]
        elif os.path.isdir(path):
            args += ["--ro-bind", path, path]
    return args


def _under(path, folder):
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def etc_shown():
    """The entries of /etc a run reads, those that are here."""
    try:
        names = os.listdir("/etc")
    except OSError:
        return []
    shown = [os.path.join("/etc", n) for n in names
             if n in SHOWN_ETC or n.startswith(ETC_PREFIXES)]
    shown += [path for path in (os.path.join("/etc", "ssl", n) for n in SHOWN_SSL)
              if os.path.exists(path)]
    return sorted(shown)


# Mounts of another machine's drives: WSL's of Windows' (drvfs, over 9p),
# and a virtual machine's shared folder (9p).
OTHER_DRIVES = ("9p", "v9fs", "drvfs")


def _mounts():
    """(mount point, its file system's type) for each mount, from
    /proc/self/mounts, its octal escapes read; [] where it can't be read."""
    if "mounts" not in _CACHE:
        found = []
        try:
            with open("/proc/self/mounts", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    fields = line.split()
                    if len(fields) >= 3:
                        point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)),
                                       fields[1])
                        found.append((point, fields[2]))
        except OSError:
            pass
        _CACHE["mounts"] = found
    return _CACHE["mounts"]


_CACHE = {}


def on_other_drive(path, mounts=None):
    """Whether a folder is on another drive than the system's: under /mnt
    or /media, where WSL mounts Windows' drives and a desktop a removable
    one, or on a mount of another machine's drive (OTHER_DRIVES). WSL puts
    Windows' own program folders on the path (/mnt/c/Windows/System32 and
    the rest): the sandbox shows none of them, and they leave its path, as
    --allow-read refuses /mnt and /media unless told otherwise."""
    if not path or not os.path.isabs(path):
        return False
    plain = os.path.abspath(path)
    if any(_under(plain, top) for top in ("/mnt", "/media")):
        return True
    real = os.path.realpath(plain)
    if any(_under(real, top) for top in ("/mnt", "/media")):
        return True
    return any(kind in OTHER_DRIVES and point != os.sep and _under(real, point)
               for point, kind in (_mounts() if mounts is None else mounts))


# The programs TextbookImprover starts, and those that TeX and latexmk
# do: of the links in a folder of /usr's on the path, the ones followed
# (program_names).
STARTED = ("ace", "ace-cli", "ace-puppeteer", "biber", "bibtex", "epstopdf", "epubcheck",
           "fc-list", "git", "gs", "java", "kpsewhich", "latexmk", "libreoffice", "lualatex",
           "luaotfload-tool", "luatex", "makeindex", "node", "pandoc", "pdfinfo", "pdfseparate",
           "pdftex", "pdftocairo", "perl", "rsvg-convert", "soffice", "tlmgr", "verapdf", "vnu")


def program_names(mounts=None, system="/usr"):
    """(folder, programs) for each folder on the path that's here: its
    name there, and in it, the name of each program whose files are
    elsewhere or around it. A folder on another drive (on_other_drive)
    isn't one, and isn't looked into, which under WSL would read Windows'
    folders over its slow file system on every run.

    In a folder of the person's own, ~/.local/bin or one in /opt, that's
    every link that leads out of system, and a Java or a LibreOffice.
    In one of system's (/usr/local/bin, /usr/bin) it's the link only of a
    program TextbookImprover starts (STARTED) or a variable names (NAMING;
    LIBREOFFICE takes a command): the links there are the whole machine's,
    and lead into the folders of software a build has no use for, a
    service's in /opt with its settings among them, which a book's own
    code could read and write into its output."""
    named = [value for value in (os.environ.get(name, "").strip() for name in NAMING)
             if value and os.sep not in value]
    found = []
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if not folder or not os.path.isabs(folder) or on_other_drive(folder, mounts) \
                or not os.path.isdir(folder):
            continue
        real = os.path.realpath(folder)
        try:
            entries = sorted({*STARTED, *named}) if _under(real, system) \
                else sorted(os.listdir(real))
        except OSError:
            entries = ()
        programs = []
        for name in entries:
            path = os.path.join(real, name)
            if os.path.islink(path):
                target = os.path.realpath(path)
                if os.path.exists(target) and not on_other_drive(target, mounts) \
                        and not any(_under(target, top) for top in
                                    [system] + [os.path.join(os.sep, n) for n in TOP_SYSTEM]):
                    programs.append(path)
            elif name in ("java", "soffice") and os.path.isfile(path) \
                    and not _under(real, system):
                programs.append(path)
        found.append((folder, programs))
    return found


def installed(program, home=None):
    """What to show for a program by its real file: the folder it's in, or
    the install around that, where the folder is a bin/ or LibreOffice's
    program/, since Java, Node, and LibreOffice read what's beside it;
    but not an install that's the home folder or holds it (a program in
    ~/bin), that holds a temporary folder (projectpaths'
    shared_temporary_folders), or that keeps a person's secrets
    (keeps_secrets). A program loose in the home folder, or in a temporary
    one, is shown alone."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    temporary = projectpaths.shared_temporary_folders()

    def unfit(folder):
        return _under(home, folder) or any(_under(t, folder) for t in temporary)
    folder = os.path.dirname(program)
    install = os.path.dirname(folder)
    if unfit(folder):
        return program
    whole = os.path.basename(folder) == "bin" \
        or os.path.isfile(os.path.join(folder, "soffice.bin"))
    return install if whole and not unfit(install) and not keeps_secrets(install, home) \
        else folder


def program_folders(mounts=None, system="/usr", home=None):
    """What to show of the programs on the path, outside system: each
    folder on it, and what each program there needs that's elsewhere or
    around it (program_names, installed), as a tool in the home folder or
    /opt does that's reached through a link in ~/.local/bin or
    /usr/local/bin."""
    found = []
    for folder, programs in program_names(mounts, system):
        real = os.path.realpath(folder)
        if not _under(real, system):
            found.append(real)
        found += [installed(os.path.realpath(path), home) for path in programs]
    return found


# Names that mark a folder as a working copy, or as one a program keeps
# what a person signed in with in.
SECRET_MARKS = (".git", ".hg", ".svn", ".env", ".netrc", ".npmrc", "credentials.toml")


def keeps_secrets(install, home=None):
    """Whether install, the folder around a linked program's bin/, is one
    whose bin/ alone is shown: a folder of the home folder's own whose name
    begins with a dot (~/.cargo, ~/.local), where a program keeps a
    person's settings, caches, and what it signed in with beside its
    programs, or one that holds a working copy's or a credential's mark
    (SECRET_MARKS). rustup's programs in ~/.cargo/bin are links to one
    another where it can't make hard links, and the folder around them,
    shown whole, held Cargo's credentials.toml (a file beside bin/ was
    read inside; measured, 2026-12-18). A tool that needs more of such a
    folder is given it with --sandbox-read."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    install = os.path.realpath(install)
    if os.path.dirname(install) == home and os.path.basename(install).startswith("."):
        return True
    return any(os.path.lexists(os.path.join(install, mark)) for mark in SECRET_MARKS)


def python_folders():
    """This Python's folders: its prefixes, the folder of the name it was
    started by and of the file that name leads to, and every folder on its
    path."""
    found = [sys.prefix, sys.base_prefix, sys.exec_prefix,
             os.path.dirname(os.path.abspath(sys.executable)),
             os.path.dirname(os.path.realpath(sys.executable))]
    found += [p for p in sys.path if p and os.path.isabs(p)]
    return [os.path.realpath(p) for p in found if os.path.exists(p)]


def link_chain(path):
    """The links a path goes through to its file, each (where the link
    is, what it says), in the order they're met: a Python that uv or pyenv
    keeps under the home folder is often reached by a link to a folder of
    links. Each link's own place is a real path, a .. in what one says
    followed to the folder above."""
    found, seen = [], set()
    todo = [p for p in os.path.abspath(path).split(os.sep) if p]
    here = os.sep
    while todo and len(seen) < 40:
        part = todo.pop(0)
        if part in (os.curdir, os.pardir):
            here = here if part == os.curdir else os.path.dirname(here)
            continue
        here = os.path.join(here, part)
        if os.path.islink(here) and here not in seen:
            seen.add(here)
            said = os.readlink(here)
            found.append((here, said))
            rest = [p for p in said.split(os.sep) if p]
            here = os.sep if os.path.isabs(said) else os.path.dirname(here)
            todo = rest + todo
    return found


def python_links():
    """The links this Python's names go through (link_chain), for the
    sandbox to make where it shows their files."""
    found = []
    for path in (sys.executable, sys.prefix, sys.base_prefix, sys.exec_prefix):
        for link in link_chain(path):
            if link not in found:
                found.append(link)
    return found


def named_links(shown, names=(), mounts=None):
    """The links (link_chain) on the way to each program on the path, to
    each tool a variable names (NAMING), and to each of names, the paths
    a person gave, that's inside: in /usr, or in one of shown. The real
    file is what's shown, and the name isn't, so a program in
    /opt/node/bin, where /opt/node is a link to /opt/node-26, was inside
    and started by nobody: a program on the path wasn't found, or one of
    the same name further along it was, and a jar a variable names wasn't
    there (measured, 2026-12-28)."""
    there = ["/usr"] + list(shown)
    wanted = []
    for folder, programs in program_names(mounts):
        wanted += [folder] + programs
    for name in NAMING:
        wanted += [value.strip() for value in os.environ.get(name, "").split(os.pathsep)]
    found = []
    for path in wanted + list(names):
        if not os.path.isabs(path) \
                or not any(_under(os.path.realpath(path), top) for top in there):
            continue
        for link in link_chain(path):
            if link not in found:
                found.append(link)
    return found


def links_made(shown, links=None, names=()):
    """bubblewrap's arguments that make again, inside, each link this
    Python's names go through (python_links), and the programs', the
    tools', and names' (named_links), or links, that isn't there as it
    stands. One under /usr, under a system folder at the top (/bin),
    under an entry of /etc that's shown, or under a folder that's shown
    (shown) is there. Any other is in a folder the sandbox makes itself
    and leaves empty, and so it's made, wherever it is: in the home
    folder or /tmp, and as much in a folder that's inside only as the way
    to something shown. Made only in the home folder, /tmp, and /run, as
    it was, a virtual environment that's a link to a folder beside it
    was found where the home folder was the link's own, and not where
    HOME named another folder, or where the link was in /opt: the name
    the sandbox starts Python by led nowhere inside, and bubblewrap
    started nothing (measured, 2026-12-27)."""
    there = ["/usr", "/proc", "/dev"] + [os.path.join(os.sep, name) for name in TOP_SYSTEM] \
        + etc_shown() + list(shown)
    args, made = [], set()
    for link, said in (python_links() + named_links(shown, names) if links is None else links):
        if link not in made and not any(_under(link, top) for top in there):
            made.add(link)
            args += ["--symlink", said, link]
    return args


def named_folders(environment):
    """The files and folders the kept environment's variables name, for a
    file the folder it's in, where a jar finds its libraries, or the
    install around that (installed)."""
    found = []
    for name in NAMING:
        for value in environment.get(name, "").split(os.pathsep):
            value = value.strip().rstrip("/") if value.strip() != "/" else ""
            if not value or not os.path.isabs(value):
                continue
            real = os.path.realpath(value)
            if os.path.isfile(real):
                found.append(installed(real))
            elif os.path.isdir(real):
                found.append(real)
    return found


# The variable that names the browser Ace's Puppeteer starts.
ACE_BROWSER = "PUPPETEER_EXECUTABLE_PATH"


def browsers_folder(environ=None, home=None):
    """The folder Playwright keeps its browsers in (docs/installation.md),
    by its real path, which is what shown shows: the one
    PLAYWRIGHT_BROWSERS_PATH names, or else ms-playwright/ in the person's
    cache, XDG_CACHE_HOME's or ~/.cache, as Playwright 1.63's driver looks
    for it; None where there's no such folder, or where the variable is 0,
    which keeps them in Playwright's own. Inside, the cache is a folder of
    the run's own (environment), where Playwright looked, found no
    browser, and had the run say to install the one that was there
    (measured, 2026-12-25)."""
    written = browsers_written(environ, home)
    folder = os.path.realpath(written) if written else None
    return folder if folder and os.path.isdir(folder) else None


def browsers_written(environ=None, home=None):
    """That folder as it's written, a link in it not followed; None where
    the variable is 0."""
    environ = os.environ if environ is None else environ
    named = environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if named == "0":
        return None
    cache = environ.get("XDG_CACHE_HOME") or os.path.join(
        home or os.path.expanduser("~"), ".cache")
    return named or os.path.join(cache, "ms-playwright")


def browsers_left(environ=None, home=None, inside=None):
    """Why a run doesn't start Playwright's Chromium, or None: someone but
    the person and root could have changed it (playwrightenv's
    browsers_unfit, of the folder it's kept in). Inside a run's sandbox
    (within, or inside given) the folders above that one aren't the
    machine's own, and bubblewrap shows root's files as nobody's, so the
    run that made the sandbox has asked, and its answer is in the
    environment it made (environment). Outside, playwrightenv.BROWSERS
    naming that folder has nothing asked of it."""
    environ = os.environ if environ is None else environ
    if within() if inside is None else inside:
        return environ.get(playwrightenv.BROWSER_LEFT) or None
    folder = browsers_folder(environ, home)
    if folder is None:
        return None
    # The person's word for this folder, and for no other.
    vouched = environ.get(playwrightenv.BROWSERS)
    if vouched and os.path.realpath(os.path.expanduser(vouched)) == folder:
        return None
    return playwrightenv.browsers_unfit(folder, browsers_written(environ, home))


def ace_browser_left(environ=None, home=None, inside=None):
    """The same for the browser Ace is given, PUPPETEER_EXECUTABLE_PATH's,
    where that's one in Playwright's folder, as the installation page has
    it; None for any other, which is the person's own naming of a program,
    as one on the path is."""
    environ = os.environ if environ is None else environ
    if within() if inside is None else inside:
        return environ.get(playwrightenv.ACE_BROWSER_LEFT) or None
    named, folder = environ.get(ACE_BROWSER), browsers_folder(environ, home)
    if not named or folder is None:
        return None
    if not (os.path.realpath(named) + os.sep).startswith(folder + os.sep):
        return None
    return browsers_left(environ, home, inside=False)


def tex_folders():
    """TeX's trees and its programs' folder."""
    found = list(texreads.tex_trees())
    program = shutil.which("lualatex") or shutil.which("kpsewhich")
    if program:
        found.append(os.path.dirname(os.path.realpath(program)))
    return found


def home_shown(home):
    return [os.path.join(home, n) for n in HOME_SHOWN if os.path.exists(os.path.join(home, n))]


def shown(base, environment, also=(), home=None):
    """The real paths shown read-only, besides /usr, /etc's, and the
    project: TextbookImprover's folder, Python's, the programs', TeX's, the
    tools the environment names, the fonts' cache, the person's fonts, and
    also (--allow-read's folders, --sandbox-read's paths). None is the root,
    the home folder, or a folder holding it, whose binding would undo the
    empty home folder, or a temporary folder others write in or one
    holding it (projectpaths' shared_temporary_folders), whose binding
    would show what they left; such a one is left out, said in the second
    list (left_why)."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    temporary = projectpaths.shared_temporary_folders()
    root = os.path.realpath(projectpaths.of(base).top())
    wanted = [OWN] + python_folders() + program_folders() + tex_folders() \
        + named_folders(environment) + home_shown(home) + ["/var/cache/fontconfig"] \
        + [os.path.realpath(p) for p in also]
    paths, left = [], []
    for path in wanted:
        if not os.path.exists(path) or _under(path, "/usr") or _under(path, "/etc") \
                or _under(path, root) or _under(path, "/proc") or _under(path, "/dev"):
            continue
        if path == os.sep or _under(home, path) or any(_under(t, path) for t in temporary):
            left.append(path)
            continue
        if path not in paths:
            paths.append(path)
    # A folder inside another shown one needs no binding of its own.
    paths = [p for p in paths if not any(q != p and _under(p, q) for q in paths)]
    return sorted(paths), sorted(set(left))


def left_why(path, home=None):
    """Why shown left path out, in words."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    if path == os.sep:
        return "it's the whole file system"
    if _under(home, path):
        return "it's your home folder, or holds it"
    held = [t for t in projectpaths.shared_temporary_folders() if _under(t, path)]
    return f"it's a temporary folder others write in, or holds one ({held[0]})" if held \
        else "it isn't one the sandbox shows"


# -- the environment ----------------------------------------------------------

def kept_environment(extra=()):
    """The kept variables (KEPT, KEPT_PREFIXES) and extra, the path without
    another drive's folders (on_other_drive)."""
    kept = {k: v for k, v in os.environ.items()
            if k in KEPT or k.startswith(KEPT_PREFIXES) or k in extra}
    if "PATH" in kept:
        kept["PATH"] = os.pathsep.join(p for p in kept["PATH"].split(os.pathsep)
                                       if p and not on_other_drive(p))
    return kept


def environment(base, kind, extra=(), browser=False):
    """The environment inside: the kept variables, and extra
    (--sandbox-env), and INSIDE naming the sandbox; TeX's variable tree
    and the caches in folders of the run's own (own_tex), since TeX's own
    tree is read-only inside and a tree an earlier run wrote isn't to be
    read. browser says the run starts Playwright's Chromium (--wcag): the
    folder it's in (browsers_folder) is named, so that shown shows it;
    unless someone else could have changed it (browsers_left), when it's
    neither named nor shown, and why is, for the checks inside to say."""
    kept = kept_environment(extra)
    kept.update(own_tex(base))
    for name in (playwrightenv.BROWSER_LEFT, playwrightenv.ACE_BROWSER_LEFT):
        kept.pop(name, None)
    folder = browsers_folder() if browser else None
    left = browsers_left(inside=False) if folder else None
    if left:
        kept.pop("PLAYWRIGHT_BROWSERS_PATH", None)
        kept[playwrightenv.BROWSER_LEFT] = left
        if ace_browser_left(inside=False):
            kept.pop(ACE_BROWSER, None)
            kept[playwrightenv.ACE_BROWSER_LEFT] = left
    elif folder:
        kept["PLAYWRIGHT_BROWSERS_PATH"] = folder
    kept["XDG_CACHE_HOME"] = run_folder(base, "cache")
    kept[INSIDE] = kind
    return kept


# -- the run's own TeX folders ------------------------------------------------

# The folders of the run's own that run_folder names.
RUN_FOLDERS = ("texmf-var", "cache", "font-lookups")
_ENDING = []


def run_folder(base, name):
    """A folder of the run's own in its temporary folder, output/work/tmp/,
    which the run takes out when it ends (use_own_tex) and the next run
    empties before anything reads it, where a run stopped first: TeX's
    variable tree (texmf-var), the caches (cache), the faces the build
    record looks up (font-lookups). None is inside another: LuaTeX lets a
    page's Lua write under TEXMFVAR, a folder whose name begins the same
    included.

    Named from the project's own folder, whose real path is taken, and by
    no real path below it: a program in the sandbox can write output/, so
    it can leave a link where output/work/tmp/ was, and a path resolved
    after that would name wherever the link leads (measured, 2026-12-18:
    the run's end took three folders out of a folder outside the
    project). No folder from the project's top down to this one is a link
    when a run starts (projectpaths.refused_link), so the two paths are
    one until something makes them differ."""
    project = projectpaths.of(base)
    top = project.top()
    return os.path.join(os.path.realpath(top),
                        os.path.relpath(project.run_work("tmp"), top), name)


def _through_link(base, path):
    """The first folder from the project's top down to path, path too,
    that is a link, or None (projectpaths.linked_above): where one is,
    what the run does at path outside the sandbox it would do wherever the
    link leads."""
    root = os.path.realpath(projectpaths.of(base).top())
    if os.path.commonpath([root, os.path.abspath(path)]) != root:
        return None
    return projectpaths.linked_above(root, path, itself=True)


def own_tex(base):
    """The variables that give LaTeX TeX's variable tree and caches in the
    run's own texmf-var (texreads.tex_environment)."""
    return texreads.tex_environment(run_folder(base, "texmf-var"))


def use_own_tex(base, ends_here=False):
    """Give this process and every program it starts TeX's variable tree
    and caches in the run's own folder (own_tex), made here: at every
    --trust-latex level, and with the sandbox or without it, so that
    nothing an earlier run wrote there is read as TeX's own. ends_here:
    this process is the run's own, which holds the lock and emptied
    output/work/tmp/: it fills the run's texmf-var and font-lookups with
    luaotfload's caches first (texwarm.seed), and takes the run's folders
    out when it ends, as a run leaves that folder empty; never through a
    link (rmtree follows none, and refuses one where the folder was)."""
    own = own_tex(base)
    os.makedirs(own["TEXMFVAR"], exist_ok=True)
    if ends_here and not _ENDING:
        # Before anything reads them: luaotfload's caches, so that LaTeX
        # builds no list of fonts, opening every one it finds.
        if texwarm.seed([own["TEXMFVAR"], run_folder(base, "font-lookups")]) == "none":
            print("WARNING: luaotfload-tool made no list of fonts for this run, so LaTeX's "
                  "first run makes it, opening every font it finds, and a PDF stops on one "
                  "that fontconfig doesn't list; luaotfload-tool --update says why.",
                  file=sys.stderr)
    os.environ.update(own)
    texreads.forget_trees()
    if ends_here and not _ENDING:
        _ENDING.append(base)
        atexit.register(take_out_own, base)
    return own


def take_out_own(base):
    """Take the run's own folders out of output/work/tmp/ (RUN_FOLDERS),
    through no link: where one of them, or a folder on the way to it, has
    become a link since the run began, which only a program inside the
    sandbox can have made, that folder is left as it is and the link is
    named, once; the next run stops on it (projectpaths.refused_link)."""
    named = set()
    for name in RUN_FOLDERS:
        path = run_folder(base, name)
        link = _through_link(base, path)
        if link:
            if link not in named:
                named.add(link)
                print(f"WARNING: {projectpaths.shown(link)} became a link while the run was "
                      "building, which no run makes, so it was left as it is: taking the "
                      "run's own folders out there would have deleted wherever it leads. "
                      "Delete the link before the next run.", file=sys.stderr)
            continue
        shutil.rmtree(path, ignore_errors=True)


# -- bubblewrap ---------------------------------------------------------------

def written(base, home):
    """The passwd, group, and hosts files the sandbox shows, written into
    output/work/sandbox/: only the person running it, and localhost."""
    folder = projectpaths.of(base).run_work("sandbox")
    os.makedirs(folder, exist_ok=True)
    uid, gid = os.getuid(), os.getgid()
    try:
        import pwd
        name = pwd.getpwuid(uid).pw_name
    except (ImportError, KeyError):
        name = "person"
    files = {"passwd": f"{name}:x:{uid}:{gid}::{home}:/bin/sh\n",
             "group": f"{name}:x:{gid}:\n",
             "hosts": "127.0.0.1 localhost\n::1 localhost\n"}
    made = {}
    for file, text in files.items():
        path = os.path.join(folder, file)
        with projectpaths.open_below(projectpaths.of(base).top(), path,
                                     encoding="utf-8") as fh:
            fh.write(text)
        made[file] = os.path.realpath(path)
    return made


def bwrap_command(base, command, paths, home=None, names=()):
    """The bubblewrap command that runs command, a list, in base inside the
    sandbox, paths shown read-only besides the system's, and names, those
    a person gave by hand, as they were given (named_links)."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    root = os.path.realpath(projectpaths.of(base).top())
    output = os.path.realpath(projectpaths.of(base).run_output())
    args = [shutil.which("bwrap"), "--unshare-all", "--die-with-parent", "--new-session",
            "--cap-drop", "ALL", "--ro-bind", "/usr", "/usr"] + system_links()
    for path in etc_shown():
        args += ["--ro-bind", path, path]
    for file, path in written(base, home).items():
        args += ["--ro-bind", path, os.path.join("/etc", file)]
    args += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run"]
    # The home folder empty and writable, before anything under it is shown.
    if not _under(home, "/tmp") and home != os.sep:
        args += ["--tmpfs", home]
    for path in sorted(paths, key=lambda p: p.count(os.sep)):
        args += ["--ro-bind", path, path]
    # A link on the way to Python, a program, or a tool that isn't inside
    # as it stands, made again where it is; one in a folder that's shown,
    # the project's among them, is there.
    args += links_made(list(paths) + [root], names=names)
    args += ["--ro-bind", root, root, "--bind", output, output, "--chdir", root]
    return args + list(command)


# -- Landlock -----------------------------------------------------------------

SYS_CREATE_RULESET, SYS_ADD_RULE, SYS_RESTRICT_SELF = 444, 445, 446
PR_SET_NO_NEW_PRIVS = 38
RULE_PATH_BENEATH, RULE_NET_PORT = 1, 2
FS = {"execute": 1, "write_file": 2, "read_file": 4, "read_dir": 8, "remove_dir": 16,
      "remove_file": 32, "make_char": 64, "make_dir": 128, "make_reg": 256, "make_sock": 512,
      "make_fifo": 1024, "make_block": 2048, "make_sym": 4096, "refer": 8192,
      "truncate": 16384, "ioctl_dev": 32768}
# What a folder of sockets alone takes: making a socket there and
# removing one, as LibreOffice makes and removes its own in /tmp, which
# it can't be told to put elsewhere.
SOCKETS = FS["make_sock"] | FS["remove_file"]
FILE_RIGHTS = FS["execute"] | FS["write_file"] | FS["read_file"] | FS["truncate"] \
    | FS["ioctl_dev"]
READ = FS["execute"] | FS["read_file"] | FS["read_dir"]


def _handled(version):
    rights = sum(FS.values())
    if version < 2:
        rights &= ~FS["refer"]
    if version < 3:
        rights &= ~FS["truncate"]
    if version < 5:
        rights &= ~FS["ioctl_dev"]
    return rights


class _Ruleset(ctypes.Structure):
    _fields_ = [("fs", ctypes.c_uint64), ("net", ctypes.c_uint64), ("scoped", ctypes.c_uint64)]


class _PathBeneath(ctypes.Structure):
    # Python 3.14 warns on standard error of a _pack_ with no _layout_,
    # among the messages of the program run apart; "ms" is the layout that
    # _pack_ always gave. Python before 3.14 ignores _layout_.
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("allowed", ctypes.c_uint64), ("fd", ctypes.c_int32)]


def landlock_restrict(readable, writable, sockets=(), project=(), network=False):
    """Restrict this process, and every program it starts, to reading
    readable and writing writable, with no TCP where the kernel can refuse
    it (version 4 on; network leaves TCP as it is, for the fetch step's
    downloads, lib/fetching.py) and no reaching another process's abstract socket or
    signalling one outside (version 6 on); in sockets, only making a
    socket and removing one (SOCKETS); and project read but not run.
    Nothing written can be run: a writable folder has every right but
    executing, so a program can't write one there, or find one among the
    project's files, and start it (under WSL, a Windows program, which
    would run outside any sandbox). Raises Unavailable on failure.
    Called in the child before the run inside starts (run's preexec_fn)."""
    version = landlock_version()
    if not version:
        raise Unavailable("the kernel has no Landlock")
    libc = ctypes.CDLL(None, use_errno=True)
    handled = _handled(version)
    attr = _Ruleset(handled, 3 if version >= 4 and not network else 0,
                    3 if version >= 6 else 0)
    size = 24 if version >= 6 else 16 if version >= 4 else 8
    ruleset = libc.syscall(SYS_CREATE_RULESET, ctypes.byref(attr), ctypes.c_size_t(size),
                           ctypes.c_uint32(0))
    if ruleset < 0:
        raise Unavailable(f"Landlock's ruleset: {os.strerror(ctypes.get_errno())}")
    try:
        for paths, rights in ((readable, READ), (writable, handled & ~FS["execute"]),
                              (sockets, SOCKETS), (project, READ & ~FS["execute"])):
            for path in paths:
                try:
                    fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
                except OSError:
                    continue
                try:
                    allowed = rights & handled
                    if not os.path.isdir(path):
                        allowed &= FILE_RIGHTS
                    rule = _PathBeneath(allowed, fd)
                    if libc.syscall(SYS_ADD_RULE, ruleset, RULE_PATH_BENEATH,
                                    ctypes.byref(rule), ctypes.c_uint32(0)) < 0:
                        raise Unavailable(f"Landlock's rule for {path}: "
                                          f"{os.strerror(ctypes.get_errno())}")
                finally:
                    os.close(fd)
        if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
            raise Unavailable("no_new_privs couldn't be set")
        if libc.syscall(SYS_RESTRICT_SELF, ruleset, ctypes.c_uint32(0)) < 0:
            raise Unavailable(f"Landlock's restriction: {os.strerror(ctypes.get_errno())}")
    finally:
        os.close(ruleset)


def landlock_paths(base, paths):
    """(readable, writable, project) for Landlock: the system's, /etc's,
    and the shown paths read-only; output/ and the devices a program
    writes to writable; and the project, read-only, whose files, like
    what's written, can't be run (landlock_restrict)."""
    root = os.path.realpath(projectpaths.of(base).top())
    readable = ["/usr", "/proc"] + [os.path.join(os.sep, n) for n in TOP_SYSTEM] \
        + etc_shown() + ["/etc/passwd", "/etc/group", "/etc/hosts", "/dev/urandom",
                         "/dev/random"] + landlock_reads() \
        + list(paths)
    writable = [os.path.realpath(projectpaths.of(base).run_output()), "/dev/null", "/dev/zero", "/dev/full",
                "/dev/shm", "/dev/tty"]
    return readable, writable, [root]


# What narrow_started made in this process: the function a program it
# starts calls before it runs.
_NARROWED = {}


def narrow_started():
    """In a run under Landlock, keep /proc from every program this process
    starts but TextbookImprover's own scripts (limits.own_script) and the
    browser (KEEP_PROC): each is started under a second layer, which
    shows to read what the run shows (SHOWN_VARIABLE), /proc left out, the
    run's own layer still holding the rest. The run's layer shows /proc
    whole, which its scripts and the browser read their own processes'
    entries in; a program that reads a book's content, a page's Lua in
    LuaLaTeX among them, reads none of it (the traces of a build: Pandoc,
    LaTeX, and latexmk opened nothing there, and the rest only a file of
    their own with a fallback), and would otherwise read every other
    process's command line and the paths of the machine's socket files
    (/proc/net/unix), Landlock leaving connecting to one open.
    subprocess.Popen is replaced by a class that gives such a program the
    layer as it starts (preexec_fn), before what it was given there.
    Done once in a process; nothing where it isn't under Landlock, or
    where the run didn't say what it shows (a run sandbox.run didn't
    start). Raises Unavailable where the layer can't be made."""
    if _NARROWED or within() != "landlock":
        return
    try:
        shown = json.loads(os.environ.get(SHOWN_VARIABLE, ""))
    except ValueError:
        return
    ruleset = _read_layer([p for p in shown if isinstance(p, str)
                           and not _under(os.path.realpath(p), "/proc")])
    syscall = ctypes.CDLL(None, use_errno=True).syscall

    def narrow():
        if syscall(SYS_RESTRICT_SELF, ruleset, ctypes.c_uint32(0)) != 0:
            raise Unavailable("Landlock's second layer: "
                              + os.strerror(ctypes.get_errno()))
    _NARROWED["narrow"] = narrow
    started = subprocess.Popen

    class NarrowedPopen(started):
        _oer_narrowed = True

        def __init__(self, args, *rest, **options):
            executable = rest[1] if len(rest) > 1 else options.get("executable")
            if not _keeps_proc(args, executable):
                if len(rest) > 5:           # preexec_fn given by its place
                    rest = rest[:5] + (_both(narrow, rest[5]),) + rest[6:]
                else:
                    options["preexec_fn"] = _both(narrow, options.get("preexec_fn"))
            super().__init__(args, *rest, **options)

    subprocess.Popen = NarrowedPopen


def _both(first, then):
    """A preexec_fn that calls first, then then where there is one."""
    if then is None:
        return first

    def both():
        first()
        then()
    return both


def _keeps_proc(args, executable=None):
    """Whether a program a run under Landlock starts keeps /proc
    (narrow_started): TextbookImprover's own scripts, and the browser and
    its driver (KEEP_PROC), by the name of what's run. A command given as
    a string (a shell's) never does."""
    import limits
    if limits.own_script(args):
        return True
    if isinstance(args, (str, bytes)) and executable is None:
        return False
    program = executable
    if program is None:
        program = args if isinstance(args, os.PathLike) else (list(args) or [""])[0]
    try:
        return os.path.basename(os.fsdecode(program)) in KEEP_PROC
    except TypeError:
        return False


def _read_layer(paths):
    """A Landlock ruleset, as its file descriptor, that handles reading
    alone and allows it beneath paths: a layer that, over the run's own,
    takes away what paths leave out. Raises Unavailable on failure."""
    libc = ctypes.CDLL(None, use_errno=True)
    handled = FS["read_file"] | FS["read_dir"]
    attr = _Ruleset(handled, 0, 0)
    ruleset = libc.syscall(SYS_CREATE_RULESET, ctypes.byref(attr), ctypes.c_size_t(8),
                           ctypes.c_uint32(0))
    if ruleset < 0:
        raise Unavailable(f"Landlock's ruleset: {os.strerror(ctypes.get_errno())}")
    for path in paths:
        try:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except OSError:
            continue
        try:
            allowed = handled if os.path.isdir(path) else FS["read_file"]
            rule = _PathBeneath(allowed, fd)
            if libc.syscall(SYS_ADD_RULE, ruleset, RULE_PATH_BENEATH, ctypes.byref(rule),
                            ctypes.c_uint32(0)) < 0:
                os.close(ruleset)
                raise Unavailable(f"Landlock's rule for {path}: "
                                  f"{os.strerror(ctypes.get_errno())}")
        finally:
            os.close(fd)
    return ruleset


# What of /var a program reads under Landlock: Debian's LibreOffice keeps
# its shared extensions' cache there, by a link from /usr/lib/libreoffice,
# and stops when it's refused (bubblewrap shows no /var, and LibreOffice
# goes on without what isn't there).
VAR_READ = ("/var/spool/libreoffice",)


def python_startup():
    """The folders of /etc that Debian's and Ubuntu's Python has its
    sitecustomize.py in (/etc/python3.12), which a link in /usr/lib leads
    to, read by any Python started under Landlock. Refused that file, each
    said "Error in sitecustomize" and went on (measured, 2026-12-28),
    wherever Python opens it: where the compiled copy beside the link is
    one Python checks against its source each time, as py_compile makes it
    with SOURCE_DATE_EPOCH set, or is older than the source."""
    try:
        names = sorted(os.listdir("/etc"))
    except OSError:
        names = []
    return [os.path.join("/etc", n) for n in names if re.fullmatch(r"python3\.[0-9]+", n)]


def landlock_reads():
    """What a program reads under Landlock that a link in /usr leads to
    and bubblewrap doesn't show, where such a link leads nowhere and is
    passed over: VAR_READ, and Python's startup file (python_startup)."""
    return [p for p in VAR_READ if os.path.exists(p)] + python_startup()


# Where LibreOffice makes the socket by which a second LibreOffice finds
# the first, a name it can't be given another place for.
LIBREOFFICE_SOCKETS = ("/tmp",)


# -- one program, apart from any project --------------------------------------

def apart_kind():
    """(kind, why) for a program run apart (apart): "bwrap" where bubblewrap
    works, else None, with why not. Not Landlock: a program that drives a
    browser, as Ace does, reaches it over TCP on localhost, which Landlock
    can only refuse with every other connection, or allow on a port to
    every host."""
    why = bwrap_works()
    return ("bwrap", None) if why is None else (None, why)


def apart_shown(paths, home=None):
    """The real paths of paths that exist, to be shown read-only to a
    program run apart, besides /usr and /etc's: none the root, the home
    folder, or a folder holding it, whose binding would undo the empty
    home folder; none a temporary folder others write in, or a folder
    holding one (projectpaths' shared_temporary_folders), where what
    another program left could be read, as shown leaves them out; nor
    one inside another shown."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    temporary = projectpaths.shared_temporary_folders()
    found = []
    for path in paths:
        if not path or not os.path.exists(path):
            continue
        real = os.path.realpath(path)
        if real == os.sep or _under(home, real) or _under(real, "/usr") \
                or _under(real, "/etc") or _under(real, "/proc") or _under(real, "/dev") \
                or any(_under(t, real) for t in temporary):
            continue
        if real not in found:
            found.append(real)
    return sorted(p for p in found if not any(q != p and _under(p, q) for q in found))


def apart(command, readable, work, environment_inside, timeout, network=False):
    """Run command, a list, in bubblewrap, apart from any project, and wait
    up to timeout seconds: a subprocess.CompletedProcess, its output
    captured as text. readable (apart_shown's) is shown read-only besides
    the system's; work, a folder of the caller's own, is the one place it
    can write, and where it starts, with HOME and TMPDIR inside it; it has
    no network but its own localhost, unless network (the fetch step's
    downloads, lib/fetching.py), which shares the machine's and shows
    what names are looked up by (NETWORK_ETC); and a session of its own.
    Raises subprocess.TimeoutExpired after stopping what it started
    (stop)."""
    work = os.path.realpath(work)
    home, tmp, etc = (os.path.join(work, n) for n in ("home", "tmp", "etc"))
    for folder in (home, tmp, etc):
        os.makedirs(folder, exist_ok=True)
    env = dict(environment_inside, HOME=home, TMPDIR=tmp)
    uid, gid = os.getuid(), os.getgid()
    files = {"passwd": f"person:x:{uid}:{gid}::{home}:/bin/sh\n",
             "group": f"person:x:{gid}:\n",
             "hosts": "127.0.0.1 localhost\n::1 localhost\n"}
    args = [shutil.which("bwrap"), "--unshare-all"] + (["--share-net"] if network else []) \
        + ["--die-with-parent", "--new-session", "--cap-drop", "ALL",
           "--ro-bind", "/usr", "/usr"] + system_links()
    for path in etc_shown() + (network_etc() if network else []):
        args += ["--ro-bind", path, path]
    for name, text in files.items():
        path = os.path.join(etc, name)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        args += ["--ro-bind", path, os.path.join("/etc", name)]
    args += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/dev/shm",
             "--tmpfs", "/tmp", "--tmpfs", "/run"]
    real_home = os.path.realpath(os.path.expanduser("~"))
    if not _under(real_home, "/tmp") and real_home != os.sep:
        args += ["--tmpfs", real_home]
    for path in sorted(readable, key=lambda p: p.count(os.sep)):
        args += ["--ro-bind", path, path]
    args += links_made(list(readable) + [work], named_links(readable, command[:1]))
    args += ["--bind", work, work, "--chdir", work]
    process = subprocess.Popen(args + list(command), env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        stop(process, "bwrap", grace=5)
        process.communicate()
        raise
    except KeyboardInterrupt:
        stop(process, "bwrap")
        raise
    return subprocess.CompletedProcess(process.args, process.returncode, out, err)


def python_shown():
    """What a program of TextbookImprover's own run apart reads beside the
    system's: this Python's folders, where its packages are (pikepdf's
    among them), and TextbookImprover's folder, held to apart_shown's
    rules."""
    return apart_shown(python_folders() + [OWN])


def python_path():
    """This Python's path, its first entry (the running script's folder)
    aside, each entry's real path, for the PYTHONPATH of a program run
    apart: it runs under this Python's real file, which a virtual
    environment's name for it leads to, so it's given the environment's
    packages by their folders, which python_shown shows, ahead of the base
    installation's own."""
    return os.pathsep.join(os.path.realpath(p) for p in sys.path[1:]
                           if p and os.path.isabs(p) and os.path.isdir(p))


def python_apart(command, work, kind, timeout, also=()):
    """Run command, a program of TextbookImprover's own started with this
    Python (os.path.realpath(sys.executable)), apart from everything but
    work, the one folder it may write, with no network: in bubblewrap
    (apart) or under Landlock, kind; (exit code, what it wrote to its
    standard error). Its environment is the kept one, with HOME and
    TMPDIR in work and python_path() as PYTHONPATH. also: files or
    folders it reads where they are, shown read-only by apart_shown's
    rules. Under Landlock it's shown no /proc, which it doesn't read, and
    where it would see every other process's command line, and it's
    started by the keeper (said_kept), as bubblewrap's namespace has it:
    it ends with this process, however that ends, and whatever it started
    is ended before this returns, so that what it left in work is all
    there will be. Raises subprocess.TimeoutExpired after timeout
    seconds; its limits are the caller's own, which it inherits."""
    home = os.path.join(work, "home")
    os.makedirs(home, exist_ok=True)
    env = dict(kept_environment(), HOME=home, TMPDIR=home, PYTHONPATH=python_path())
    shown = python_shown() + apart_shown(also)
    if kind == "bwrap":
        done = apart(command, shown, work, env, timeout)
        return done.returncode, done.stderr
    read = ["/usr", "/dev/urandom", "/dev/random"] \
        + [os.path.join(os.sep, n) for n in TOP_SYSTEM] + etc_shown() + python_startup() + shown
    writable = [os.path.realpath(work), "/dev/null"]
    code, _, said = said_kept(command, env, {"cwd": work, "readable": read,
                                             "writable": writable}, timeout)
    return code, said


# What of /etc names are looked up by, beside etc_shown's nsswitch.conf:
# shown to a program given the network (apart's network, and Landlock's
# for the fetch step). hosts is the sandbox's own, naming localhost alone.
NETWORK_ETC = ("resolv.conf", "host.conf", "gai.conf")


def network_etc():
    """The entries of NETWORK_ETC that are here."""
    return [os.path.join("/etc", n) for n in NETWORK_ETC
            if os.path.exists(os.path.join("/etc", n))]


# -- the options, and a builder run by hand -----------------------------------

def env_names(names):
    """--sandbox-env's names, sorted and once each; ValueError naming the
    first that isn't a variable's name."""
    for name in names:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"--sandbox-env {name}: that isn't a variable's name")
    return sorted(set(names))


def read_paths(paths, home=None):
    """--sandbox-read's paths as real paths, each once: each there, and
    none the whole file system, the home folder, or a folder holding it,
    whose showing would undo the sandbox's empty home folder; ValueError
    naming the first that isn't so."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    real = []
    for path in paths:
        found = os.path.realpath(os.path.expanduser(path))
        if not os.path.exists(found):
            raise ValueError(f"--sandbox-read {path}: there's nothing there")
        if found == os.sep or home == found or home.startswith(found.rstrip(os.sep) + os.sep):
            raise ValueError(f"--sandbox-read {path}: that's the whole file system, your home "
                             "folder, or holds it, which the sandbox keeps out; name the file "
                             "or folder the program needs")
        if found not in real:
            real.append(found)
    return real


def add_options(parser):
    """The sandbox's options for a builder run by hand (build-pdf.py,
    build-epub.py, build-cartridge.py), as convert.py takes them, with
    the presets (lib/presets.py), which set --no-sandbox; and
    --locked, hidden, which the builder gives itself when it starts again
    inside, its lock held by the one outside (build_by_hand)."""
    import argparse
    import presets
    presets.add_options(parser)
    # None where not given, so a preset can set it (lib/presets.py).
    parser.add_argument("--no-sandbox", action="store_true", default=None,
                        help="build without the sandbox (bubblewrap, or Landlock) that keeps "
                             "the build to the project, its programs, and output/, with no "
                             "network, as convert.py keeps a run; for a book you trust, on a "
                             "machine where neither works")
    parser.add_argument("--sandbox-env", action="append", default=[], metavar="NAME",
                        help="keep the environment variable NAME inside the sandbox, which "
                             "keeps only TextbookImprover's own list; may be given again")
    parser.add_argument("--sandbox-read", action="append", default=[], metavar="PATH",
                        help="show the file or folder PATH inside the sandbox, read-only, "
                             "for a program that needs it; may be given again")
    parser.add_argument("--locked", action="store_true", help=argparse.SUPPRESS)


def started_inside(args):
    """Whether this builder is the one it started inside the sandbox
    (build_by_hand), which the one outside has checked the folder for and
    holds the lock for: given --locked, and inside, as inside() believes
    it. --locked alone, given by hand, isn't. Raises Unavailable where the
    environment says it's inside and it isn't."""
    return bool(getattr(args, "locked", False)) and inside() is not None


def _option_value(argument, options):
    """(option, value or None) where argument is one of options, alone or
    as --option=value or -xvalue; or None."""
    for option in options:
        if argument == option:
            return option, None
        if option.startswith("--") and argument.startswith(option + "="):
            return option, argument[len(option) + 1:]
        if not option.startswith("--") and argument.startswith(option) \
                and len(argument) > len(option):
            return option, argument[len(option):]
    return None


def arguments_inside(arguments, base, paths):
    """A builder's command line for its run inside: -d the project's
    folder, as a full path, in place of any -d of its own, and each
    option in paths (one naming a file or a folder) given its value as a
    full path, since the run inside starts in the project's folder and not
    where this one was started. Returns (arguments, the full paths)."""
    kept, named, at = ["-d", os.path.realpath(projectpaths.of(base).top())], [], 0
    while at < len(arguments):
        argument = arguments[at]
        directory = _option_value(argument, ("--dir", "-d"))
        if directory:
            at += 1 if directory[1] is not None else 2
            continue
        found = _option_value(argument, paths)
        if found:
            option, value = found
            if value is None:
                if at + 1 >= len(arguments):
                    kept.append(argument)
                    break
                value, at = arguments[at + 1], at + 1
            full = os.path.abspath(os.path.expanduser(value))
            named.append(full)
            kept += [option, full]
        else:
            kept.append(argument)
        at += 1
    return kept, named


def _same_paths(parser, args, command, base, paths):
    """The first option of paths whose value the run inside would read
    otherwise than this one, or None: the command line inside parsed as
    the builder parses it, each value from the project's folder, against
    this one's from where it was started. An option written short
    (--inter for --intermediates), which arguments_inside doesn't make a
    full path, is found so."""
    inside_args = parser.parse_args(command)
    root = os.path.realpath(projectpaths.of(base).top())
    for option in paths:
        action = parser._option_string_actions.get(option)
        if action is None:
            continue
        here, there = getattr(args, action.dest), getattr(inside_args, action.dest)
        here = here if isinstance(here, list) else [] if here is None else [here]
        there = there if isinstance(there, list) else [] if there is None else [there]
        if [os.path.abspath(os.path.expanduser(p)) for p in here] \
                != [os.path.join(root, os.path.expanduser(p)) for p in there]:
            return option
    return None


def build_by_hand(base, script, arguments, args, paths=(), also=(), say=None, parser=None):
    """A builder run by hand, held to what convert.py's run is held to: it
    starts again inside the sandbox, as convert.py's run does
    (enter_sandbox), its lock held here, and waits; its exit code. None to
    go on here: inside already (where the programs it starts see no /proc
    under Landlock), or given --no-sandbox, warned of. script: the
    builder's file; arguments: its command line; args: as parsed, with the
    options add_options gives; paths: its options that name a file or a
    folder, each given its full path inside, and shown there read-only
    where it isn't in the project; also: more to show read-only (the
    folders --allow-read takes); parser: the builder's, to check that the
    run inside reads each path this one names. Raises Unavailable,
    ValueError for an option's value, each its reason in words."""
    say = say or (lambda line: print(line, file=sys.stderr))
    if started_inside(args):
        use_own_tex(base)
        narrow_started()
        return None
    use_own_tex(base, ends_here=True)
    if args.no_sandbox:
        say("WARNING: --no-sandbox: this build isn't sandboxed, so a book's LaTeX, Lua, and "
            "pictures can make the programs it starts read any file you can, and fetch from "
            "the network. Use it only for a book you trust.")
        return None
    names = env_names(args.sandbox_env)
    shown_too = read_paths(args.sandbox_read)
    # --sandbox-read's too, which the build inside reads again.
    paths = tuple(paths) + ("--sandbox-read",)
    command, named = arguments_inside(list(arguments), base, paths)
    differs = _same_paths(parser, args, command, base, paths) if parser else None
    if differs:
        raise ValueError(f"{differs}'s value can't be told for the build inside the "
                         f"sandbox, which starts in the project's folder: write {differs} "
                         "whole, with its value after it")
    kind, why = available()
    if kind is None:
        raise Unavailable(
            f"No sandbox can be had here: {why}, and the kernel has no Landlock. A build "
            "run by hand is sandboxed, as a run of convert.py is, so that a book can't make "
            "the programs it starts read your files or reach the network. Install "
            "bubblewrap (sudo apt install bubblewrap; on Ubuntu 24.04, AppArmor's "
            "bwrap-userns-restrict profile from apparmor-profiles too), or give "
            "--no-sandbox, for a book you trust")
    if kind == "landlock":
        say(landlock_warning(why, "this build is sandboxed", browser=False))
    else:
        say("Building in a sandbox (bubblewrap): the programs the build starts see the "
            "project, the system's programs and fonts, and nothing else of yours, write only "
            "output/, and have no network.")
    for name in names:
        say(f"WARNING: --sandbox-env {name}: kept inside the sandbox"
            + ("" if name in os.environ else ", though it isn't set") + ".")
    for path in shown_too:
        say(f"WARNING: --sandbox-read {path}: shown inside the sandbox, read-only.")
    environment_inside = environment(base, kind, names)
    shown_paths, left = shown(base, environment_inside,
                              also=list(also) + shown_too + [p for p in named
                                                             if os.path.exists(p)])
    for path in left:
        say(f"NOTE: {path} isn't shown inside the sandbox: {left_why(path)}.")
    return run(kind, [sys.executable, os.path.abspath(script), "--locked"] + command, base,
               environment_inside, shown_paths, names=named)


# -- an unpacker ---------------------------------------------------------------

PR_SET_PDEATHSIG = 1


def _end_with_parent(starter):
    """In a child, before its program starts (a preexec_fn): have the
    kernel kill it when the thread that started it ends, however that
    ends. The signal reaches this one process and nothing it has started,
    so it's for a program whose own children end with it, as an unpacker's
    do: bubblewrap by --die-with-parent, and under Landlock by the keeper
    (keep). starter is the starting process's number: where that one is
    gone already, before the kernel was asked, there's nobody left to end
    this with, and it ends here."""
    ctypes.CDLL(None, use_errno=True).prctl(PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0)
    if os.getppid() != starter:
        os.kill(os.getpid(), signal.SIGKILL)


def ends_with_this():
    """For subprocess.run, what has a program this process starts killed
    where this one is killed outright: an unpacker went on writing a
    part's folder after its run was gone, with the lock let go for the
    next run (measured, 2026-12-28). For a program started from the
    process's first thread, which lasts as long as the process: the kernel
    goes by the thread. Nothing where the kernel isn't Linux's."""
    if sys.platform != "linux":
        return {}
    starter = os.getpid()
    return {"preexec_fn": lambda: _end_with_parent(starter)}


def unpacker_shown(given, also=(), home=None):
    """(paths, left) for an unpacker started again inside its sandbox
    (unpack_inside): the real paths it's shown read-only besides /usr and
    /etc's, which are TextbookImprover's folder, this Python's, the
    programs' on the path (Pandoc's), given, the files and folders it's
    to read, and also (a cache it reads); and those of given that can't
    be shown, by the rules shown() keeps: the root, the home folder or a
    folder holding it, whose binding would undo the empty home folder, and
    a temporary folder others write in or one holding it. A path of
    TextbookImprover's own that can't be shown is left out without a
    word, as a run's is said by the run."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    temporary = projectpaths.shared_temporary_folders()

    def unfit(path):
        return path == os.sep or _under(home, path) or any(_under(t, path) for t in temporary)
    paths, left = [], []
    for path in [os.path.realpath(p) for p in given]:
        if not os.path.exists(path):
            continue
        if unfit(path) or _under(path, "/proc") or _under(path, "/dev"):
            left.append(path)
        elif path not in paths and not _under(path, "/usr"):
            paths.append(path)
    for path in [OWN] + python_folders() + program_folders() \
            + [os.path.realpath(p) for p in also]:
        if not os.path.exists(path) or _under(path, "/usr") or _under(path, "/etc") \
                or _under(path, "/proc") or _under(path, "/dev") or unfit(path):
            continue
        if path not in paths:
            paths.append(path)
    paths = [p for p in paths if not any(q != p and _under(p, q) for q in paths)]
    return sorted(paths), sorted(set(left))


def is_shown(name, paths):
    """Whether what name leads to is one of paths (unpacker_shown's), or
    in one."""
    real = os.path.realpath(name)
    return any(_under(real, path) for path in paths)


def unpack_inside(kind, command, out, paths, named=(), variables=None):
    """Run command, an unpacker started again (a list), inside the sandbox
    kind, in the folder this process is in, and wait: its exit code.
    Inside it sees the system's programs and paths (unpacker_shown's),
    read-only; it can write out, the project's folder, which is there
    (None for an unpacker that writes nothing), and a temporary folder of
    its own that's gone when it ends, and nothing else; and it has no
    network (under Landlock, from its version 4). named: each file or
    folder the command names by a path that goes through a link, whose
    links bubblewrap makes inside too (links_made), since the folders
    they're in aren't there. The environment is the kept
    one (kept_environment), with the limits' own variables, which a run
    gave the unpacker, variables (a dictionary), and INSIDE.

    As a run's (run): a session of its own, so the unpacker can't type
    into the terminal and a Ctrl-C there reaches this process alone,
    which stops what it started; under Landlock what the unpacker leaves
    behind is ended with it. Where this process is killed outright, the
    unpacker inside is ended too, and whatever it started: by bubblewrap,
    or under Landlock by the keeper (keep)."""
    import limits
    out = os.path.realpath(out) if out else None
    cwd = os.getcwd()
    home = os.path.realpath(os.path.expanduser("~"))
    env = kept_environment()
    for name in ("GHCRTS", limits.TIME_VARIABLE, "XDG_CACHE_HOME"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    env.update(variables or {})
    env[INSIDE] = kind
    work = projectpaths.mkdtemp(prefix="textbookimprover-unpack-")
    try:
        if kind == "bwrap":
            uid, gid = os.getuid(), os.getgid()
            files = {"passwd": f"person:x:{uid}:{gid}::{home}:/bin/sh\n",
                     "group": f"person:x:{gid}:\n",
                     "hosts": "127.0.0.1 localhost\n::1 localhost\n"}
            args = [shutil.which("bwrap"), "--unshare-all", "--die-with-parent",
                    "--new-session", "--cap-drop", "ALL", "--ro-bind", "/usr", "/usr"] \
                + system_links()
            for path in etc_shown():
                args += ["--ro-bind", path, path]
            for name, text in files.items():
                path = os.path.join(work, name)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
                args += ["--ro-bind", path, os.path.join("/etc", name)]
            args += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/run"]
            # The home folder empty and writable, before anything under it
            # is shown; and the folder the unpacker starts in, empty where
            # nothing shown is there, so that a path it was given from
            # there leads where it led.
            if not _under(home, "/tmp") and home != os.sep:
                args += ["--tmpfs", home]
            if cwd != os.sep and not _under(cwd, "/usr"):
                args += ["--dir", cwd]
            for path in sorted(paths, key=lambda p: p.count(os.sep)):
                args += ["--ro-bind", path, path]
            written_to = [os.path.realpath(out)] if out else []
            args += links_made(list(paths) + written_to, names=named)
            for path in written_to:
                args += ["--bind", path, path]
            args += ["--chdir", cwd]
            env.pop("TMPDIR", None)
            process = subprocess.Popen(args + list(command), env=env, start_new_session=True)
            try:
                return process.wait()
            except KeyboardInterrupt:
                stop(process, kind)
                raise
        scratch = os.path.join(work, "tmp")
        os.makedirs(scratch)
        env["TMPDIR"] = scratch
        readable = ["/usr", "/proc"] + [os.path.join(os.sep, n) for n in TOP_SYSTEM] \
            + etc_shown() + ["/etc/passwd", "/etc/group", "/etc/hosts", "/dev/urandom",
                             "/dev/random"] + landlock_reads() \
            + list(paths)
        writable = ([out] if out else []) + [scratch, "/dev/null", "/dev/zero", "/dev/full",
                                             "/dev/tty"]
        env[SHOWN_VARIABLE] = json.dumps(readable + writable)
        # By way of a keeper, as a run's is: an unpacker killed outright
        # can end nothing, and the one inside went on writing the part's
        # sources with nothing waiting for it.
        return _wait_kept(kind, command, env, {"readable": readable, "writable": writable})
    finally:
        shutil.rmtree(work, ignore_errors=True)


# -- running inside -----------------------------------------------------------

def run(kind, command, base, environment_inside, paths, sockets=(), names=()):
    """Run command, a list, in base inside the sandbox kind, and wait:
    its exit code. It runs in a session of its own (bubblewrap's
    --new-session, and Landlock's start_new_session), so a book's program
    can't type into the terminal (TIOCSTI) and the keyboard's Ctrl-C
    doesn't reach it, nor bubblewrap's own process, which is started in a
    session of its own as well: a run stopped while it waits stops what
    it started (stop), and is stopped itself. sockets: folders where,
    under Landlock, a program may make and remove a socket and nothing
    else (LIBREOFFICE_SOCKETS, for a run that saves a deck through
    LibreOffice); bubblewrap's /tmp is its own already. names: the paths
    among those shown that a person gave, as they were given, for a link
    in one to be inside too (named_links)."""
    root = os.path.realpath(projectpaths.of(base).top())
    # Made outside the sandbox, and a step in a sandbox may have run since
    # the links were looked for (a first run's reading of the sources'
    # metadata), so each is checked again before it's made.
    for own in (environment_inside["TEXMFVAR"], environment_inside["XDG_CACHE_HOME"]):
        if os.path.commonpath([root, os.path.abspath(own)]) == root:
            projectpaths.own_folder(root, own)
        os.makedirs(own, exist_ok=True)
    if kind == "bwrap":
        # bubblewrap's own process in a session of its own too: left in
        # this run's process group, it took a terminal's Ctrl-C, or any
        # signal sent to the group, beside this run and ended at once, and
        # the run inside ended with it, told nothing (measured, 2026-12-21:
        # SIGINT to bubblewrap alone ended a run that was reading a Word
        # file, before it took out what it had written).
        process = subprocess.Popen(bwrap_command(base, command, paths, names=names),
                                   env=environment_inside, start_new_session=True)
        try:
            return process.wait()
        except KeyboardInterrupt:
            stop(process, kind)
            raise
    readable, writable, project = landlock_paths(base, paths)
    environment_inside = dict(environment_inside,
                              **{SHOWN_VARIABLE: json.dumps(readable + writable + project)})
    return _wait_kept(kind, command, environment_inside,
                      {"cwd": root, "readable": readable, "writable": writable,
                       "sockets": list(sockets), "project": project})


def _wait_kept(kind, command, environment_inside, rules):
    """Run command under Landlock's rules (landlock_restrict's arguments by
    name, and cwd) and wait: its exit code. Under Landlock nothing ends
    what a program started once the program has ended, where bubblewrap's
    process namespace does, so two processes take in whatever is left
    behind (child subreapers) and end all of it. The keeper (keep), which
    starts the command, ends it when the command ends or when this
    process is gone, killed outright among the ways; and this process
    ends what's left when the keeper has ended, however that ended, so
    killing either one alone leaves nothing going."""
    before = set(_descendants(os.getpid()))
    reaping = subreaper(True)
    try:
        process, held = _kept(command, dict(rules, environment=environment_inside))
        try:
            return process.wait()
        except KeyboardInterrupt:
            stop(process, kind)
            raise
        finally:
            os.close(held)
            end_left(spare=before)
    finally:
        if reaping:
            subreaper(False)


def said_kept(command, environment_inside, rules, timeout):
    """As _wait_kept, for a program whose words are wanted and whose time
    is counted (python_apart, and the fetch step's, fetching.run_apart):
    (its exit code, what it wrote to its standard output, and to its
    standard error), its standard input empty. Raises
    subprocess.TimeoutExpired after timeout seconds. However it's left,
    the keeper and everything the program started are ended before this
    returns: the caller reads the folder the program wrote next, and a
    process the program had left behind wrote there a second after the
    caller had its answer (measured with a stand-in, 2026-12-28)."""
    before = set(_descendants(os.getpid()))
    reaping = subreaper(True)
    try:
        process, held = _kept(command, dict(rules, environment=environment_inside),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True)
        try:
            out, said = process.communicate(timeout=timeout)
            return process.returncode, out, said
        except BaseException:
            # Out of time, or told to stop: the keeper killed, what it
            # kept is this process's to end, and then nothing holds the
            # keeper's output open.
            process.kill()
            os.close(held)
            held = None
            end_left(spare=before)
            process.communicate()
            raise
        finally:
            if held is not None:
                os.close(held)
            end_left(spare=before)
    finally:
        if reaping:
            subreaper(False)


def _kept(command, rules, **started):
    """Start the keeper of command (keep), in a session of its own and
    with this process's own environment, being outside the sandbox as
    this is: its process, and the writing end of its lifeline, to be
    closed once the keeper has been waited for; started is Popen's, for
    the keeper's standard streams, which what's inside has too. The
    rules, the environment for what's inside among them, are sent down
    the lifeline as one line of JSON, and nothing more is: that end
    closes when this process ends, however it ends, which is all the
    keeper waits to hear of it."""
    lifeline, held = os.pipe()
    try:
        process = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--keep",
                                    str(lifeline), "--"] + list(command),
                                   start_new_session=True, pass_fds=(lifeline,), **started)
    except BaseException:
        os.close(held)
        raise
    finally:
        os.close(lifeline)
    said = json.dumps(rules).encode("utf-8") + b"\n"
    try:
        while said:
            said = said[os.write(held, said):]
    except OSError:
        pass                # the keeper has ended already, and its exit says so
    return process, held


def keep(lifeline, command):
    """The keeper of what runs under Landlock: a process of its own
    between the one that sandboxes (a run, a builder or an unpacker run
    by hand) and the command inside, started as python3 lib/sandbox.py
    --keep. It reads Landlock's rules from lifeline, starts command under
    them, with the environment they give, in a session of its own, takes
    in whatever the command leaves behind (a child subreaper), and ends
    all of it, killed, once the command has ended or the lifeline has
    closed, which it does when the process that holds its other end is
    gone. A run killed outright can end nothing itself, and what it had
    started went on building and writing output/ (measured, 2026-12-28:
    the program inside, a child of it, and a process that had detached
    each wrote a file seven seconds after the run's process, or its
    process group, was killed), where bubblewrap's --die-with-parent ends
    everything in its namespace. So this process is in a session of its
    own, where a signal to the run's process group doesn't reach it, and
    hears the signals a run is stopped by without ending: stop tells the
    command, and waits for this to end after it. It gives each program it
    starts the run's processor time, as the run's own Popen did
    (limits.limit_started), and ends as the command did, by the same
    signal where a signal ended it. Never returns."""
    import select
    import threading
    import limits
    heard = []
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, lambda number, _frame: heard.append(number))
    said = b""
    while not said.endswith(b"\n"):
        piece = os.read(lifeline, 65536)
        if not piece:
            os._exit(1)     # gone before it said what to start
        said += piece
    rules = json.loads(said)
    environment = rules.get("environment")
    try:
        seconds = int((os.environ if environment is None else environment)
                      .get(limits.TIME_VARIABLE, ""))
    except ValueError:
        seconds = 0
    if seconds > 0:
        limits.limit_started(seconds)
    subreaper(True)
    if heard:
        os._exit(128 + heard[0])    # told to stop before anything was started
    try:
        process = subprocess.Popen(
            command, cwd=rules.get("cwd"), env=environment, start_new_session=True,
            preexec_fn=lambda: landlock_restrict(rules["readable"], rules["writable"],
                                                 rules.get("sockets", ()),
                                                 rules.get("project", ()),
                                                 bool(rules.get("network"))))
    except (OSError, subprocess.SubprocessError) as error:
        os.write(2, f"ERROR: nothing was started in the sandbox: {error}\n".encode("utf-8"))
        os._exit(127)
    ended, end = os.pipe()

    def wait():
        process.wait()
        os.write(end, b".")
    threading.Thread(target=wait, daemon=True).start()
    while True:
        ready, _, _ = select.select([lifeline, ended], [], [])
        if ended in ready:
            break
        if not os.read(lifeline, 65536):
            # The process that sandboxes is gone, and nothing waits for
            # what's inside: all of it is ended here.
            end_left()
            os._exit(1)
    end_left()
    code = process.returncode
    if code < 0:
        try:
            signal.signal(-code, signal.SIG_DFL)
        except (OSError, ValueError):
            pass
        os.kill(os.getpid(), -code)
        os._exit(128 - code)
    os._exit(code)


PR_SET_CHILD_SUBREAPER = 36


def subreaper(on):
    """Make this process a child subreaper, or no longer one (Linux's
    prctl): a process its descendants leave behind, whose parent has
    ended, becomes its child, not init's, so it can be ended. Whether it
    could be."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(PR_SET_CHILD_SUBREAPER, 1 if on else 0, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def end_left(spare=(), rounds=100):
    """End every process still descended from this one but those in spare,
    killed and reaped, again until none is left, since one may start
    another as it's being ended: what a run under Landlock left behind,
    which a child subreaper has taken in. The processes ended."""
    import time
    ended = set()
    for _ in range(rounds):
        left = [pid for pid in _descendants(os.getpid()) if pid not in spare]
        if not left:
            break
        for pid in left:
            try:
                os.kill(pid, signal.SIGKILL)
                ended.add(pid)
            except OSError:
                pass
        time.sleep(0.02)
        for pid in left:
            try:
                os.waitpid(pid, os.WNOHANG)
            except OSError:        # not this process's child: its own parent reaps it
                pass
    return sorted(ended)


def stop(process, kind, grace=30):
    """Tell what the sandboxed run started to end (SIGTERM to each of its
    processes but bubblewrap's own, the run inside then ending what it
    started, as a run told alone to end does), wait for it up to grace
    seconds, and then kill it, bubblewrap taking every process in its
    namespace with it. Under Landlock process is the keeper, which ends
    when the run inside has; killed, it leaves what it kept to whoever
    called this, which ends it (end_left)."""
    for pid in _descendants(process.pid):
        try:
            with open(f"/proc/{pid}/comm", encoding="utf-8") as fh:
                if fh.read().strip() == "bwrap":
                    continue
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    try:
        process.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _descendants(root):
    """The processes started from root, at any depth, by /proc."""
    children = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return []
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", encoding="utf-8", errors="replace") as fh:
                parent = int(fh.read().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            continue
        children.setdefault(parent, []).append(int(name))
    out, todo = [], [root]
    while todo:
        for child in children.get(todo.pop(), []):
            out.append(child)
            todo.append(child)
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["--keep"] and sys.argv[3:4] == ["--"] and sys.argv[2].isdigit():
        keep(int(sys.argv[2]), sys.argv[4:])
    sys.exit("sandbox.py is run by what sandboxes a program under Landlock; --keep is its own.")

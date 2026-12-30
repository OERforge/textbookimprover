"""
limits.py -- how much of the machine a run's programs may use.

A run's programs are given limits the person running it sets on the
command line (convert.py's --max-memory, --max-time, and --jobs), never a
project's settings, since a hostile project would raise its own. They're
a net under a runaway or hostile file, set well above what a real book
needs: a whole book's LuaLaTeX run took up to 3.2 GB (notes/LATEX-NOTES.md),
and a 15 MB Markdown page of one word repeated made Pandoc 3.14 use 2.1 GB.
Limits change no output, so a target's stamp doesn't count them.

The defaults scale with the memory Linux reports: MemTotal, or the
cgroup's memory.max where that's lower (under WSL2, the virtual machine's
memory, which .wslconfig's memory= sets).

- Each program may use three quarters of it (--max-memory).
- LaTeX builds side by side: as many as fit at 4 GB each in that three
  quarters, at least one, at most the processors and four; Pandoc
  conversions side by side: as many as fit at 2 GB each, on the same terms
  (--jobs sets both).
- Each program may use two hours of processor time (--max-time, 0 for
  none).
- No file a program writes may be larger than 8 GB (--max-file-size, 0
  for none): a net under a program that writes without end, far above a
  book's largest file. A program that reaches it is told its write
  failed (EFBIG), since Python ignores SIGXFSZ and the programs it
  starts inherit that.
- The person running it may have 2048 more processes and threads than
  they had when the run began (--max-processes, 0 for none): a net under
  a program that starts programs without end. Linux counts every thread
  the person has, a browser's among them, not the run's alone, so the
  limit is what they had plus the margin, counted once, before the
  sandbox, whose own count of processes is its own; the run in the
  sandbox inherits it. Linux doesn't hold root to it.
- A Word file among a book's sources, or a Word or PowerPoint reference
  document, may unpack to 256 MB in all, by what its zip says of its
  members (--max-document-size, 0 for none; bags.declared). This one is
  the run's own to keep, before it reads a member: a zip says what it
  likes of how far it unpacks (a gigabyte of zeros is a megabyte
  packed), the run reads a Word source's parts whole, and Pandoc's
  writers put a reference document's parts into every file they write,
  the Word writer its pictures too. A Word file of a real book's chapter
  is far below it. A deck among a part's sources is held to it only
  where its parts also unpack to more than twice the file's own size
  (deck_too_large): a deck's video and photographs are as large in the
  file as they are unpacked, so a teacher's deck of a gigabyte of them
  is read, and a megabyte's file that says a gigabyte stops the run.
  Any other zip there, a spreadsheet, an EPUB, or a .zip, in a folder of
  the sources too, is held as a deck is, by what the strip of metadata
  reads of it alone, its pictures, videos, sounds, PDFs, and properties
  (read_too_large).

A program a person runs by hand that a run starts too, an unpacker, a
builder, or the output check, gives itself the first four where no run
started it (by_hand), as audit.py and the archives' programs do.

Memory is limited for the run itself, so every program it starts, inside
the sandbox or not, inherits it; processor time only for the programs it
starts, not for TextbookImprover's own Python (convert.py, build-pdf.py,
and the other scripts a run starts), which a limit set low for a big book
would otherwise stop with no word and no build record. An unpacker is the
exception (hold_own_time): it reads what may be anyone's, as Pandoc and
LaTeX do, its work is one part's and not a book's whole run, and where it
stops it says so and takes out what it had begun. RLIMIT_DATA for
memory, which counts what a
program writes and not the address space it reserves (GHC's runtime, the
JVM, and Chromium's V8 reserve far more than they use, and RLIMIT_AS would
stop them on the reservation), and RLIMIT_CPU for time, which stops a loop
such as TeX's \\def\\a{\\a}\\a, the case a time limit is for. Pandoc is also
given its heap's limit (GHCRTS=-M), so it stops with its own message, and
a validator's JVM a heap of half the limit (-Xmx). Measured with Pandoc
3.14 on that page under 300 MB and 1 GB, and LuaLaTeX (TeX Live 2026) growing a Lua
table under 500 MB: each stopped in under 5 s, Pandoc saying "Heap
exhausted" under GHCRTS and "Unable to commit" under RLIMIT_DATA, LuaLaTeX
"not enough memory".

The processor time is given to each program as it starts: subprocess.Popen
is replaced by one that sets the started program's RLIMIT_CPU (prlimit),
unless the program is one of TextbookImprover's own scripts, run by
Python; that script reads the limit from TEXTBOOKIMPROVER_MAX_TIME
(inherit) and gives it to the programs it starts in turn. A program the
started one starts in the moment before its limit is set isn't limited:
the started one's first microseconds, or longer on a busy machine (a
shell that read its limit at once read none in three of six runs while
the suites ran beside it, 2026-11-25). Where Python has no prlimit (not Linux),
the run limits itself, as before.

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

import errno
import os
import re
import signal
import subprocess
import sys

GB = 1 << 30
# What one LaTeX build and one Pandoc conversion are given room for, side
# by side, and the most of either at once.
LATEX_ROOM = 4 * GB
PANDOC_ROOM = 2 * GB
MOST_AT_ONCE = 4
# Below this, a whole book's PDF may not build.
ENOUGH = 4 * GB
DEFAULT_SECONDS = 2 * 3600
# The largest file a program may write, and how many more processes and
# threads than the person had when the run began.
DEFAULT_FILE_SIZE = 8 * GB
DEFAULT_PROCESS_MARGIN = 2048
# What a Word source's zip, or a reference document's, may say its members
# come to, unpacked: every member is read, and a reference document's
# pictures are written into each file made from it.
DEFAULT_DOCUMENT_SIZE = 256 << 20
# How many times its own size a deck's parts may come to before the size
# above holds it (deck_too_large, whose words say twice), or what's read
# of another zip among the sources (read_too_large).
DECK_TIMES = 2
# Seconds past the processor-time limit before the kernel kills a program
# that ignores the signal it's sent first (SIGXCPU).
GRACE = 60
# How a run tells the scripts of its own it starts their processor time,
# which they give the programs they start (inherit).
TIME_VARIABLE = "TEXTBOOKIMPROVER_MAX_TIME"
# TextbookImprover's own folder: a script under it, run by Python, is one
# of its own, which the time limit doesn't reach.
OWN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

UNITS = {"": 1, "b": 1, "k": 1 << 10, "kb": 1 << 10, "m": 1 << 20, "mb": 1 << 20,
         "g": GB, "gb": GB, "t": 1 << 40, "tb": 1 << 40}
TIME_UNITS = {"": 1, "s": 1, "m": 60, "min": 60, "h": 3600}


# The most a limit's value may be: the kernel holds one in 64 bits, and
# Python's setrlimit raises an OverflowError past that, which no program
# caught, so a size of 22 digits ended each in a traceback (measured,
# 2026-12-27). A quarter of that range is more than any machine has.
MOST = 1 << 62
# The digits before a limit's point that MOST has: a number of more is past
# it whatever its unit, and is refused before it's made a number. 400
# digits are infinity to a float, which int() doesn't take (OverflowError),
# so each program given a size or a time of 400 digits ended in a
# traceback, and one given 5,000 for a count ended with Python's own words
# for a number it won't read (measured, 2026-12-28).
DIGITS = len(str(MOST))


def _said(text):
    """A limit as it was given, for a message: cut short where it's long."""
    text = str(text).strip()
    return text if len(text) <= 40 else f"{text[:24]}... ({len(text)} characters)"


def _past(text):
    return ValueError(f"{_said(text)} is more than a limit can hold (0 is for no limit)")


def _within(value, text):
    """value, a limit's as read, or ValueError where the kernel can't hold
    it (MOST)."""
    if value >= MOST:
        raise _past(text)
    return value


def _scaled(number, scale, text):
    """A limit's number as given, with or without a fraction, times its
    unit's scale: ValueError where that's past MOST."""
    if len(number.split(".")[0].lstrip("0")) > DIGITS:
        raise _past(text)
    return _within(int(float(number) * scale), text)


def parse_size(text):
    """Bytes for a size as given (6G, 6000M, 6.5GB, 0 for none), or None
    for none; ValueError for one that isn't a size, or is past MOST."""
    found = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*", str(text))
    if not found or found.group(2).lower() not in UNITS:
        raise ValueError(f"{_said(text)} isn't a size (6G, 6000M)")
    return _scaled(found.group(1), UNITS[found.group(2).lower()], text) or None


def enough(octets):
    """The least size that's octets or more, as an option reads one
    (parse_size): megabytes, 513M, or kilobytes below one."""
    for unit, scale in (("M", 1 << 20), ("K", 1 << 10)):
        if octets >= scale:
            return f"{-(-octets // scale)}{unit}"
    return str(octets)


def document_past(archive, most):
    """What an open zip, a Word source or a reference document, says its
    members unpack to, where that's more than is read of one: (bytes in
    all, the largest member's name, its bytes), or None. What its
    directory says (bags.declared) is past most, --max-document-size's
    bytes (None for no limit). The directory alone is read."""
    if not most:
        return None
    import bags
    total, name, largest = bags.declared(archive)
    if total <= most:
        return None
    return total, name if len(name) <= 120 else name[:117] + "...", largest


def document_too_large(archive, most):
    """Why an open zip, a Word source or a reference document, is more
    than is read of one (document_past), in words that follow "whose
    parts" or "'s parts", or ""."""
    found = document_past(archive, most)
    if not found:
        return ""
    import bags
    total, name, largest = found
    return (f"unpack to {bags.human_size(total)} ({name} alone to "
            f"{bags.human_size(largest)}), more than the {bags.human_size(most)} a run reads of "
            "a Word or PowerPoint file. If you trust the file, run again with "
            f"--max-document-size {enough(total)}, or 0 for no limit.")


def read_too_large(archive, most, wanted):
    """What a run would unpack whole of an open zip, the members whose names
    wanted takes, where that's past most (--max-document-size's bytes,
    None for no limit) and past DECK_TIMES the size of the file itself,
    which the zip has no say in: (bytes in all, the largest member's name,
    its bytes, the file's size), or None. The directory alone is read.
    Both, as a deck is held (deck_too_large), and for its reason: pictures
    hardly pack, so a zip of a book's photographs is nearly as large on
    disk as what's read of it."""
    if not most:
        return None
    import bags
    total, name, largest = bags.declared(archive, wanted)
    packed = os.fstat(archive.fp.fileno()).st_size
    if total <= most or total <= DECK_TIMES * packed:
        return None
    return total, name if len(name) <= 120 else name[:117] + "...", largest, packed


def deck_past(archive, most):
    """What an open zip, a deck among a book's sources, says its members
    unpack to, where that's more than is read of one: (bytes in all, the
    largest member's name, its bytes, the file's size), or None. Its
    members unpack to more than most, by its directory, and to more than
    DECK_TIMES the size of the file itself, which the zip has no say in
    (the archive is one opened from a file). The directory alone is read.

    A deck is held by both where a Word file is held by the first alone,
    since a deck's bulk is video and photographs, which a zip packs
    hardly at all: a recorded lecture's deck passes 256 MB in earnest and
    is nearly as large on disk, where one of 529 KB that says 512 MB is
    padding, and cost a run 1.1 GB of memory, most of it for its copy
    (measured, 2026-12-22, the padding zeros). So what a deck can make a
    run read is at most twice the size of the file the run was given, or
    the limit; a file an archive unpacked is as large as the unpacker's
    own limits let it be."""
    if not most:
        return None
    import bags
    total, name, largest = bags.declared(archive)
    if total <= most:
        return None
    packed = os.fstat(archive.fp.fileno()).st_size
    if total <= DECK_TIMES * packed:
        return None
    return total, name if len(name) <= 120 else name[:117] + "...", largest, packed


def deck_too_large(archive, most):
    """Why an open zip, a deck among a book's sources, is more than is
    read of one (deck_past), in the words a Word file's has, or ""."""
    found = deck_past(archive, most)
    if not found:
        return ""
    import bags
    total, name, largest, packed = found
    return (f"unpack to {bags.human_size(total)} ({name} alone to "
            f"{bags.human_size(largest)}) from a file of {bags.human_size(packed)}, more than "
            f"the {bags.human_size(most)} read of a deck whose parts unpack to more than twice "
            "its size. If you trust the deck, run again with --max-document-size "
            f"{enough(total)}, or 0 for no limit.")


def memory_said():
    """", within the 5.9 GB a program may use (--max-memory)", to end a
    line that says this process ran out of memory, or "" where nothing
    limits it (RLIMIT_DATA, which apply sets, and a run's own scripts
    inherit)."""
    try:
        import resource
        soft = resource.getrlimit(resource.RLIMIT_DATA)[0]
    except (ImportError, AttributeError, OSError, ValueError):
        return ""
    if soft == resource.RLIM_INFINITY:
        return ""
    return f", within the {shown(soft)} a program may use (--max-memory)"


def parse_time(text):
    """Seconds for a time as given (7200, 90m, 2h, 0 for none), or None for
    none; ValueError for one that isn't a time."""
    found = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*", str(text))
    if not found or found.group(2).lower() not in TIME_UNITS:
        raise ValueError(f"{_said(text)} isn't a time (7200, 90m, 2h)")
    return _scaled(found.group(1), TIME_UNITS[found.group(2).lower()], text) or None


def parse_count(text):
    """A whole number of processes as given (2048, 0 for none), or None for
    none; ValueError for one that isn't, or is past MOST."""
    if not re.fullmatch(r"\s*\d+\s*", str(text)):
        raise ValueError(f"{_said(text)} isn't a whole number (2048)")
    if len(str(text).strip().lstrip("0")) > DIGITS:
        raise _past(text)
    return _within(int(text), text) or None


def tasks_now(uid=None):
    """How many processes and threads the user uid (this process's real
    user) has now, as /proc lists them: what RLIMIT_NPROC counts. None
    where there's no /proc to read."""
    uid = os.getuid() if uid is None else uid
    try:
        entries = os.listdir("/proc")
    except OSError:
        return None
    count = 0
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            if os.stat(os.path.join("/proc", entry)).st_uid != uid:
                continue
            count += len(os.listdir(os.path.join("/proc", entry, "task")))
        except OSError:
            continue    # it ended
    return count


def shown(size):
    """A size in words: 5.9 GB, 750 MB."""
    if size >= GB:
        return f"{size / GB:.1f} GB"
    return f"{size / (1 << 20):.0f} MB"


def machine_memory():
    """The memory a run has, in bytes: MemTotal, or its cgroup's limit where
    that's lower (version 2's memory.max, version 1's limit_in_bytes);
    None where Linux doesn't say."""
    total = None
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    total = int(line.split()[1]) * 1024
                    break
    except (OSError, ValueError, IndexError):
        pass
    for limit in _cgroup_limits():
        if limit and (total is None or limit < total):
            total = limit
    return total


def _cgroup_limits():
    """The memory limits of this process's cgroups, in bytes."""
    found = []
    try:
        with open("/proc/self/cgroup", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return found
    for line in lines:
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        hierarchy, controllers, path = parts
        if hierarchy == "0":
            candidates = [os.path.join("/sys/fs/cgroup", path.lstrip("/"), "memory.max")]
        elif "memory" in controllers.split(","):
            candidates = [os.path.join("/sys/fs/cgroup/memory", path.lstrip("/"),
                                       "memory.limit_in_bytes")]
        else:
            continue
        for candidate in candidates:
            try:
                with open(candidate, encoding="utf-8") as fh:
                    value = fh.read().strip()
            except OSError:
                continue
            if value.isdigit() and int(value) < (1 << 60):
                found.append(int(value))
    return found


class Limits:
    """A run's limits: memory, what each program may use, in bytes (None
    for none); seconds, its processor time (None for none); jobs, how many
    of a kind run side by side, as --jobs gives it (None to work out);
    machine, the memory the run has (None where Linux doesn't say);
    document_size, what a Word source's or a reference document's zip may
    say its members unpack to, in bytes (None for none), and a deck's
    that's packed tight (deck_too_large), which the run asks itself and
    apply sets nowhere."""

    def __init__(self, memory=None, seconds=DEFAULT_SECONDS, jobs=None, machine=None,
                 cpus=None, file_size=DEFAULT_FILE_SIZE, processes=DEFAULT_PROCESS_MARGIN,
                 document_size=DEFAULT_DOCUMENT_SIZE):
        self.machine = machine
        self.memory = memory
        self.seconds = seconds
        self.jobs = jobs
        self.cpus = cpus or os.cpu_count() or 1
        self.file_size = file_size
        self.processes = processes
        self.document_size = document_size

    @classmethod
    def given(cls, max_memory=None, max_time=None, jobs=None, max_file_size=None,
              max_processes=None, max_document_size=None):
        """The limits from the command line's values, each None where it
        wasn't given; ValueError for one that doesn't read."""
        machine = machine_memory()
        if max_memory is None:
            memory = machine * 3 // 4 if machine else None
        else:
            memory = parse_size(max_memory)
        seconds = DEFAULT_SECONDS if max_time is None else parse_time(max_time)
        if jobs is not None and jobs < 1:
            raise ValueError(f"--jobs {jobs}: give one or more")
        file_size = DEFAULT_FILE_SIZE if max_file_size is None else parse_size(max_file_size)
        processes = DEFAULT_PROCESS_MARGIN if max_processes is None \
            else parse_count(max_processes)
        document_size = DEFAULT_DOCUMENT_SIZE if max_document_size is None \
            else parse_size(max_document_size)
        return cls(memory, seconds, jobs, machine, file_size=file_size, processes=processes,
                   document_size=document_size)

    def side_by_side(self, room, items):
        """How many of items run at once, each given room bytes."""
        if self.jobs:
            count = self.jobs
        elif self.machine:
            count = max(1, min(self.machine * 3 // 4 // room, self.cpus, MOST_AT_ONCE))
        else:
            count = max(1, min(self.cpus, MOST_AT_ONCE))
        return max(1, min(count, items or 1))

    def latex_jobs(self, items):
        """How many LaTeX builds run at once, of items."""
        return self.side_by_side(LATEX_ROOM, items)

    def pandoc_jobs(self, items):
        """How many Pandoc conversions run at once, of items."""
        return self.side_by_side(PANDOC_ROOM, items)

    def apply(self, environ=None, count_processes=True):
        """Give this process, and so every program it starts, the limits;
        and Pandoc, through environ (os.environ), its heap's.
        count_processes: set the processes' limit from what the person has
        now, which the run does once, outside the sandbox; inside it the
        limit is inherited."""
        import resource
        environ = os.environ if environ is None else environ
        if self.file_size:
            _lower(resource, resource.RLIMIT_FSIZE, self.file_size, self.file_size)
        if self.processes and count_processes and hasattr(resource, "RLIMIT_NPROC"):
            now = tasks_now()
            if now is not None:
                _lower(resource, resource.RLIMIT_NPROC, now + self.processes,
                       now + self.processes)
        if self.memory:
            _lower(resource, resource.RLIMIT_DATA, self.memory, self.memory)
            # Pandoc's heap two thirds of it, so that it stops with its own
            # word, "Heap exhausted" (exit 251): at nine tenths, a 15 MB page
            # under 1 GB reached the limit first, "Unable to commit".
            heap = max(64 << 20, self.memory * 2 // 3) >> 20
            kept = re.sub(r"(^|\s)-M\S*", " ", environ.get("GHCRTS", "")).strip()
            environ["GHCRTS"] = (kept + " " if kept else "") + f"-M{heap}m"
        if self.seconds:
            if hasattr(resource, "prlimit") and sys.platform.startswith("linux"):
                environ[TIME_VARIABLE] = str(self.seconds)
                limit_started(self.seconds)
            else:
                _lower(resource, resource.RLIMIT_CPU, self.seconds, self.seconds + GRACE)
        else:
            environ.pop(TIME_VARIABLE, None)

    def warnings(self):
        """What a run says of its limits before it starts."""
        said = []
        if self.machine and self.machine < ENOUGH:
            said.append(f"WARNING: this run has {shown(self.machine)} of memory (MemTotal, or "
                        "its cgroup's limit), and a whole book's PDF can take 3.2 GB in one "
                        "LuaLaTeX run, so a long book's PDF may not build. Under WSL, "
                        ".wslconfig's memory= gives the machine more.")
        if self.memory and self.machine and self.memory > self.machine:
            said.append(f"WARNING: --max-memory {shown(self.memory)} is more than the "
                        f"{shown(self.machine)} this run has, so it limits nothing.")
        return said

    def why(self, code, program=""):
        """Why a program that ended with code stopped, where a limit says:
        a sentence, or ""."""
        if self.memory and code == 251 and os.path.basename(program).startswith("pandoc"):
            return (f" It ran out of the memory a program may use ({shown(self.memory)}, "
                    "--max-memory).")
        if self.seconds and code in (-signal.SIGXCPU, -signal.SIGKILL,
                                     128 + signal.SIGXCPU, 128 + signal.SIGKILL):
            return (f" It may have used more than its {self.seconds // 60} minute(s) of "
                    "processor time (--max-time), or been killed.")
        if self.file_size and code in (-signal.SIGXFSZ, 128 + signal.SIGXFSZ):
            return (f" It wrote a file larger than the {shown(self.file_size)} a file may "
                    "be (--max-file-size).")
        return ""


def add_options(parser, own_time=False):
    """--max-memory, --max-time, --max-file-size, and --max-processes for a
    program a person runs by hand that a run starts too (by_hand), each
    None where it isn't given, in the words audit.py and the archives'
    programs give theirs. own_time: the program holds itself to the time
    as well (hold_own_time), as an unpacker does, and its help says so."""
    parser.add_argument("--max-memory", metavar="SIZE",
                        help="the memory this program and each program it starts may use "
                             "(6G, 6000M; 0 for no limit); by default three quarters of the "
                             "machine's")
    parser.add_argument("--max-time", metavar="TIME",
                        help=("the processor time this program and each program it starts "
                              "may use" if own_time else
                              "the processor time each program it starts may use")
                        + " (7200, 90m, 2h; 0 for no limit); by default 2h")
    parser.add_argument("--max-file-size", metavar="SIZE",
                        help="the largest file each program it starts may write (8G, 500M; "
                             "0 for no limit); by default 8G")
    parser.add_argument("--max-processes", metavar="N",
                        help="how many more processes and threads than you have now its "
                             "programs may start (0 for no limit); by default 2048")


def by_hand(args, by_run=False, inside=False, undone="Nothing was done."):
    """For a program a person runs by hand that a run starts too (an
    unpacker, a builder, the output check): where no run started it, the
    limits a run gives its programs, from its --max-memory and the rest
    (add_options), before it reads anything, since what it's given may
    be anyone's. by_run: the run's own way of starting it was given
    (--from-run, --beside), and it has the run's limits already
    (inherit); it's asked, not found out from the environment, so that a
    program started some new way is held to the defaults rather than to
    nothing. The defaults aren't given beside a run's, since apply only
    lowers a limit, and they'd lower one the run was told to go without
    (--max-memory 0). inside: in the sandbox a builder run by hand starts
    itself in again, where the limits are given again, Pandoc's heap
    among them, and the processes aren't counted again. A value that
    doesn't read is said, with undone, and ends the program with 2."""
    if by_run:
        return
    try:
        Limits.given(args.max_memory, args.max_time, None, args.max_file_size,
                     args.max_processes).apply(count_processes=not inside)
    except ValueError as error:
        print(f"{error}. {undone}", file=sys.stderr)
        raise SystemExit(2) from None


class OutOfTime(BaseException):
    """This process has used the processor time it holds itself to
    (hold_own_time): the seconds. Not an Exception, so that a program's
    handling of an error in what it reads doesn't take it for one and
    go on, as with a person's Ctrl-C."""


def time_said(seconds):
    """seconds in words: 2 hours, 90 minutes, 45 seconds."""
    for size, name in ((3600, "hour"), (60, "minute"), (1, "second")):
        if seconds % size == 0:
            count = seconds // size
            return f"{count} {name}" + ("" if count == 1 else "s")
    return f"{seconds} seconds"


def _seconds(environ=None):
    """The processor time a run gives each program (TIME_VARIABLE), in
    seconds, or 0 where there's none."""
    environ = os.environ if environ is None else environ
    try:
        return max(0, int(environ.get(TIME_VARIABLE, "")))
    except ValueError:
        return 0


def hold_own_time(environ=None):
    """Hold this process itself to the processor time a run gives each
    program it starts (TIME_VARIABLE): for an unpacker where it does its
    work, in its sandbox or without one. It's one of TextbookImprover's
    own scripts, which are given no such limit, and it reads what may be
    anyone's, so a file made to keep it busy kept it busy until someone
    ended it. At the limit the kernel's signal raises OutOfTime, once,
    which held says in a line; GRACE seconds on, the kernel kills a
    process that hasn't ended, one that's in a library's own loop and
    hears no signal, and whatever waited for it says so
    (ended_by_signal). The seconds, or None where there's no limit or
    none can be set."""
    seconds = _seconds(environ)
    if not seconds:
        return None
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_CPU)

        def lowest(value, now):
            return value if now == resource.RLIM_INFINITY else min(value, now)
        hard = lowest(seconds + GRACE, hard)
        resource.setrlimit(resource.RLIMIT_CPU, (min(lowest(seconds, soft), hard), hard))

        def passed(_number, _frame):
            # The kernel sends it again each second: once is enough, and
            # what follows is the program's ending.
            signal.signal(signal.SIGXCPU, signal.SIG_IGN)
            raise OutOfTime(seconds)
        signal.signal(signal.SIGXCPU, passed)
    except (ImportError, AttributeError, OSError, ValueError):
        return None
    return seconds


def ended_by_signal(code, who, environ=None):
    """For the process that waited for an unpacker at work in its sandbox,
    which ended with code (a signal's number below zero, or bubblewrap's
    128 and the number): words to follow "Stopped: " where a signal ended
    it, or None. SIGKILL is how the kernel ends a program GRACE seconds
    past its processor time (hold_own_time), one that didn't hear the
    signal at the limit, and how it ends one where memory runs out, and
    nothing says which, so both are named. Not a person's Ctrl-C, which
    whatever waited hears itself."""
    number = -code if code < 0 else code - 128 if 128 < code <= 192 else 0
    if not number or number == signal.SIGINT:
        return None
    try:
        name = signal.Signals(number).name
    except ValueError:
        name = f"signal {number}"
    seconds = _seconds(environ)
    if number not in (signal.SIGKILL, signal.SIGXCPU):
        return f"{who} was ended by a signal ({name})"
    return (f"{who} was killed ({name}). The kernel does that to a program that goes on past "
            + (f"the processor time it may use, {time_said(seconds)} here (--max-time), and "
               if seconds else "a limit it's held to, and ")
            + "to one that takes the memory the machine has left")


def reached(error):
    """What error has to do with a limit this process is held to, as words
    to follow "Stopped: ", or None where it's some other error: memory
    (MemoryError, which the limit on a program's memory raises, and a
    machine that has none left), the largest file a program may write
    (EFBIG), or its own processor time (OutOfTime)."""
    if isinstance(error, OutOfTime):
        return (f"it used the {time_said(error.args[0])} of processor time a program may "
                "use (--max-time)")
    if isinstance(error, MemoryError):
        return f"it ran out of memory{memory_said()}"
    if isinstance(error, OSError) and error.errno == errno.EFBIG:
        within = ""
        try:
            import resource
            soft = resource.getrlimit(resource.RLIMIT_FSIZE)[0]
            if soft != resource.RLIM_INFINITY:
                size = (shown(soft) if soft >= 1 << 20 else f"{soft >> 10} KB"
                        if soft >= 1 << 10 else f"{soft} bytes")
                within = f", {size} (--max-file-size)"
        except (ImportError, AttributeError, OSError, ValueError):
            pass
        return f"a file it was writing passed the largest a program may write{within}"
    return None


def held(main, left="It isn't finished."):
    """main() and what it returns, for a program that's held to limits, a
    run's or its own (by_hand). Where it stops for one (reached), a line
    says which, with the option that raises it, then left, a sentence on
    what the program leaves or a function that gives one, and the program
    ends with 1: such a stop was Python's own traceback (OSError: File too
    large; MemoryError; measured by hand, 2026-12-26), which names no
    limit. Any other error is as it was."""
    try:
        return main()
    except (MemoryError, OSError, OutOfTime) as error:
        why = reached(error)
        if why is None:
            raise
    # Past the clause, so that what the stopped program held is let go.
    closing = left() if callable(left) else left
    print(f"ERROR: Stopped: {why}. {closing}", file=sys.stderr)
    return 1


def inherit(environ=None):
    """For a script of TextbookImprover's own that a run starts: give the
    programs it starts the processor time the run gives each
    (TIME_VARIABLE), as the run's own processes are given none; and, in a
    run under Landlock, keep /proc from them, as the run does from the
    programs it starts itself (sandbox.narrow_started)."""
    import sandbox
    try:
        sandbox.narrow_started()
    except sandbox.Unavailable as exc:
        raise SystemExit(f"{exc}: the programs this run starts can't be kept from /proc.")
    environ = os.environ if environ is None else environ
    try:
        seconds = int(environ.get(TIME_VARIABLE, ""))
    except ValueError:
        return
    if seconds > 0:
        limit_started(seconds)


def own_script(args):
    """Whether a command runs one of TextbookImprover's own scripts with
    Python, directly or through a sandbox's launcher before it: a program
    named python..., its options, and a .py file under OWN_ROOT. A
    command given as a string (a shell's) is never one."""
    if isinstance(args, (str, bytes)):
        return False
    try:
        args = [os.fsdecode(a) for a in args]
    except TypeError:
        return False
    for i, arg in enumerate(args):
        if not os.path.basename(arg).startswith("python"):
            continue
        rest = args[i + 1:]
        while rest and rest[0].startswith("-") and rest[0] not in ("-c", "-m", "-"):
            rest = rest[1:]
        if rest and rest[0].endswith(".py"):
            path = os.path.realpath(rest[0])
            return os.path.commonpath([path, os.path.realpath(OWN_ROOT)]) \
                == os.path.realpath(OWN_ROOT)
        return False
    return False


_LIMITED = {}


def limit_started(seconds):
    """Make every program this process starts, but its own scripts, have
    seconds of processor time (and GRACE more before the kernel kills one
    that ignores SIGXCPU): subprocess.Popen replaced by a class that sets
    the started program's RLIMIT_CPU, never higher than it has. A time
    past what the kernel holds for one (MOST) is the most it holds: prlimit
    raises an OverflowError on more, in every program started."""
    _LIMITED["seconds"] = min(seconds, MOST - GRACE - 1)
    if getattr(subprocess.Popen, "_oer_limited", False):
        return
    import resource
    started = subprocess.Popen

    class LimitedPopen(started):
        _oer_limited = True

        def __init__(self, args, *rest, **options):
            super().__init__(args, *rest, **options)
            if own_script(args):
                return
            seconds = _LIMITED["seconds"]
            try:
                now_soft, now_hard = resource.prlimit(self.pid, resource.RLIMIT_CPU)

                def lowest(value, now):
                    return value if now == resource.RLIM_INFINITY else min(value, now)
                hard = lowest(seconds + GRACE, now_hard)
                resource.prlimit(self.pid, resource.RLIMIT_CPU,
                                 (min(lowest(seconds, now_soft), hard), hard))
            except (OSError, ValueError):
                # It has ended already.
                pass

    subprocess.Popen = LimitedPopen


def java_options():
    """A JVM's options under the memory limit this process was given (a
    validator started by the output check, itself started by a run): a
    heap of half of it, so the JVM stops with its own OutOfMemoryError,
    and nothing where there's none."""
    try:
        import resource
        soft, _hard = resource.getrlimit(resource.RLIMIT_DATA)
    except (ImportError, OSError, ValueError):
        return []
    if soft == resource.RLIM_INFINITY or soft <= 0:
        return []
    return [f"-Xmx{max(256, (soft // 2) >> 20)}m"]


# What a JVM is started with that checks a book and ends: compiled once,
# quickly, and collected by one thread. Java's own choices are for a
# server's hours, and spend more of a validator's seconds compiling it a
# second time than that wins back. Measured on Java 21 (2026-12-29), two
# processors, processor seconds: epubcheck on a small EPUB 9.0 and now
# 5.2, on one of 250 chapters 16.9 and 9.5; the Nu checker on a page 2.9
# and 1.5, on one of 6 MB 17.2 and 13.8 (by the clock 12.6 and 13.4, the
# one that got longer); veraPDF 2.4 and 1.2. The stack, since the Nu
# checker's schema overflows Java's own of 1 MB where it's compiled so.
JAVA_QUICK = "-XX:TieredStopAtLevel=1 -XX:+UseSerialGC -Xss4m"

# Where a person may have named options of their own for Java, and what of
# theirs has none of JAVA_QUICK given: Java stops on two collectors.
JAVA_VARIABLES = ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS", "JAVA_OPTS")
JAVA_OWN = re.compile(r"-XX:\+Use\w+GC\b|-XX:[-+]?Tiered|-Xss|-XX:ThreadStackSize")


# The JVM's note of the options it picked up from the environment, which
# it writes before anything else: "Picked up JAVA_TOOL_OPTIONS: ...", or
# "NOTE: Picked up JDK_JAVA_OPTIONS: ...". A program's own words begin
# after it.
JVM_NOTE = re.compile(r"(?:NOTE: )?Picked up ")


def java_environment(environ=None):
    """The environment for a JVM a run starts (epubcheck, the Nu checker,
    veraPDF). JDK_JAVA_OPTIONS is given JAVA_QUICK, then whatever it held,
    where nobody named a collector, a stack, or how much is compiled in
    any of the variables: that one, since Java's launcher makes the
    program's own stack, and reads its size there and not in
    JAVA_TOOL_OPTIONS; a Java older than 9 reads neither it nor these. And
    JAVA_TOOL_OPTIONS is given -Djava.io.tmpdir, the run's own temporary
    folder (TMPDIR, output/work/tmp/), after whatever it held. Java takes
    /tmp whatever TMPDIR says, and the Landlock sandbox doesn't let a run
    write /tmp: epubcheck then calls a picture it can't copy there
    corrupt. The folder isn't given where it's /tmp, or a name a JVM's
    options can't quote, or where TMPDIR isn't set. A copy; the run's own
    environment is left."""
    environment = dict(os.environ if environ is None else environ)
    if not any(JAVA_OWN.search(environment.get(name) or "") for name in JAVA_VARIABLES):
        environment["JDK_JAVA_OPTIONS"] = " ".join(
            filter(None, [JAVA_QUICK, environment.get("JDK_JAVA_OPTIONS", "").strip()]))
    folder = os.environ.get("TMPDIR", "")
    if not folder or not os.path.isabs(folder) or os.path.realpath(folder) == "/tmp" \
            or '"' in folder or "\\" in folder or not folder.isprintable():
        return environment
    said = environment.get("JAVA_TOOL_OPTIONS", "").strip()
    environment["JAVA_TOOL_OPTIONS"] = (said + " " if said else "") \
        + f'"-Djava.io.tmpdir={folder}"'
    return environment


def _lower(resource, which, soft, hard):
    """Set a limit no higher than it is."""
    now_soft, now_hard = resource.getrlimit(which)

    def lowest(value, now):
        return value if now == resource.RLIM_INFINITY else min(value, now)
    hard = lowest(hard, now_hard)
    resource.setrlimit(which, (min(lowest(soft, now_soft), hard), hard))

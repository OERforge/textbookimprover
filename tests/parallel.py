"""
parallel.py -- run a suite's cases side by side, a process each, and
share one count of workers among the suites of a run.

The suites that take long hand their lists of cases here. Each case
writes in a directory of its own and reads nothing another writes, so
with more than one job each runs in a process of its own: a copy of the
suite's process, forked, which has the suite's modules read already; or,
where a process can't be forked (Windows) or shouldn't be (macOS, whose
own libraries may not outlive it), the suite's script again, told which
case by its place in the list. A case's lines are printed whole, in the
list's order, as the cases before it finish, so the output reads as it
does one case at a time.

The default is half the processors this process may use (at least one),
which leaves room for the rest of the machine; -j says otherwise, -j 1
running the cases one after another in the suite's own process.

run-all.sh starts every suite at once, and -j is then the run's count,
not each suite's: OER_TEST_SLOTS names a folder holding a file for each
worker they share, and a case, one of the PDF suite's builds, or the
whole of a suite that does one thing at a time (--slot) holds a lock on
one of them while it runs (slot), waiting while every one is held. The
lock is flock's, which the system drops when the process holding it
ends, however it ends, so a suite that's stopped takes no worker with
it. A file added to the folder later is a worker more. Without the
variable, as when a suite is run by itself, nothing is shared and
nothing waits.

Ctrl-C stops a suite whose cases run side by side: the cases running
take it themselves, and no other is started (stop).

    python3 tests/parallel.py --default-jobs       # the default -j, for run-all.sh
    python3 tests/parallel.py [--slot] SUITE.py [ARG ...]
                                                   # the suite, taking Ctrl-C, and
                                                   # holding a worker to its end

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
import atexit
import concurrent.futures
import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback

try:
    import fcntl
except ImportError:                           # Windows: nothing to share a count with
    fcntl = None

# A process's exit status holds a count of failed checks up to this.
MOST = 125

# Whether a case runs in a fork of its suite's process.
FORKS = hasattr(os, "fork") and sys.platform != "darwin"


def processors():
    """The processors this process may run on."""
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):         # macOS and Windows have no affinity
        return os.cpu_count() or 1


def default_jobs():
    return max(1, processors() // 2)


def add_options(parser):
    """-j, and the option a suite's own process is told its case with."""
    parser.add_argument("-j", "--jobs", type=int, default=default_jobs(), metavar="N",
                        help="run N cases at once (default: half the processors, "
                             f"{default_jobs()} here); -j 1 runs them one after another")
    parser.add_argument("--case-index", type=int, default=None, help=argparse.SUPPRESS)


# The variable naming the folder of slots, one file a worker.
SLOTS = "OER_TEST_SLOTS"

# How long a wait for a slot sleeps between looks, in seconds, and how
# long between looks in the folder for a slot added since.
LOOK = 0.1
LIST = 1.0

# How long, in seconds, a suite sleeps between looks at the cases it
# forked: less than LOOK, since most of the unit suite's take less.
CHILD = 0.02

# And between looks by a suite that does one thing at a time, waiting for
# a worker to hold to its end: less than any other's, so that those are
# begun first, though a freed worker is whoever's looks next. Looking no
# more often than the rest, a suite of five seconds waited past a quarter
# of an hour at -j 2, the run printing nothing for want of it, and the
# longest could be left to run alone at the end.
WHOLE = 0.005

# This process's hold on each slot. flock's lock belongs to the open
# file, which the threads here share, so one thread's lock wouldn't keep
# another's out; a lock of this process's own does, taken first.
_slots = {"lock": threading.Lock(), "folder": None, "names": [], "files": [], "mine": [],
          "listed": None}

# Set when the run is stopped (Ctrl-C): a wait for a slot gives up.
_stopped = threading.Event()


class Stopped(Exception):
    """The run was stopped while this waited for a slot."""


def stop():
    """Nothing more is to start: every wait for a slot ends in Stopped."""
    _stopped.set()


def slots():
    """How many workers the run shares, or 0 when nothing is shared;
    the folder is read again when it was last read LIST seconds ago or
    more, for a slot added since. A folder that was there and is gone is
    a run that's over, however it ended, so nothing more is to start."""
    with _slots["lock"]:
        now = time.monotonic()
        if _slots["listed"] is None:
            _slots["folder"] = os.environ.get(SLOTS) if fcntl is not None else None
        elif now - _slots["listed"] < LIST:
            return len(_slots["files"])
        _slots["listed"] = now
        if _slots["folder"]:
            try:
                names = sorted(os.listdir(_slots["folder"]))
            except OSError:
                names = []
                if _slots["names"]:
                    _stopped.set()
            for name in names:
                if name not in _slots["names"]:
                    try:
                        opened = os.open(os.path.join(_slots["folder"], name), os.O_RDWR)
                    except OSError:
                        continue
                    _slots["names"].append(name)
                    _slots["files"].append(opened)
                    _slots["mine"].append(threading.Lock())
        return len(_slots["files"])


def _take():
    """The place of a free slot, taken; None while every one is held."""
    count = len(_slots["files"])
    # Each thread, and each process, starts its look at a place of its
    # own, so the waiting ones of every suite aren't all after the first
    # file.
    start = threading.get_ident() + os.getpid()
    for step in range(count):
        index = (start + step) % count
        if not _slots["mine"][index].acquire(blocking=False):
            continue
        try:
            fcntl.flock(_slots["files"][index], fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:                       # another process has it
            _slots["mine"][index].release()
            continue
        return index
    return None


def _give_back(index):
    fcntl.flock(_slots["files"][index], fcntl.LOCK_UN)
    _slots["mine"][index].release()


@contextlib.contextmanager
def slot():
    """One of the run's workers, held for as long as the block runs: the
    first free one, looked for again every LOOK seconds while there's
    none. Nothing, at once, when no count is shared. Stopped is raised
    when the run is stopped before the block begins."""
    held = None
    while held is None:
        count = slots()
        if _stopped.is_set():
            raise Stopped()
        if not count:
            break
        held = _take()
        if held is None:
            time.sleep(LOOK)
    try:
        yield
    finally:
        if held is not None:
            _give_back(held)


def side_by_side(function, items, jobs, order=None):
    """function(item) for each of the items, `jobs` at a time, each in a
    thread: yields (item, result) in the items' order, as each is done.
    They're started in `order` (the items' own, without one). Ctrl-C
    while they run stops the rest: nothing more is started, the waits
    for a slot end, and what's left to wait for is what was running,
    whose own processes took the signal too."""
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=jobs)
    try:
        futures = {item: pool.submit(function, item) for item in (order or items)}
        for item in items:
            yield item, futures[item].result()
    except BaseException:
        stop()
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown()


def _fork(function, item, output):
    """The number of a copy of this process that runs function(item) with
    its output in the file `output`, and ends with what it returns, a
    count of failed checks, as its exit status."""
    sys.stdout.flush()
    sys.stderr.flush()
    pid = os.fork()
    if pid:
        return pid
    status = 1
    try:
        # The suite's own things to do as it ends are the suite's; the
        # case's are done here.
        atexit._clear()
        nothing = os.open(os.devnull, os.O_RDONLY)
        os.dup2(nothing, 0)
        os.dup2(output.fileno(), 1)
        os.dup2(output.fileno(), 2)
        # The slots are the suite's to hold and to give back.
        _slots.update(folder=None, names=[], files=[], mine=[], listed=None)
        try:
            status = min(function(item), MOST)
        except SystemExit as exc:
            if isinstance(exc.code, (int, type(None))):
                status = exc.code or 0
            else:
                print(exc.code, file=sys.stderr)
        except KeyboardInterrupt:
            status = None
        except BaseException:
            traceback.print_exc()
        atexit._run_exitfuncs()
        sys.stdout.flush()
        sys.stderr.flush()
        if status is None:                    # as a program ended by Ctrl-C ends
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            os.kill(os.getpid(), signal.SIGINT)
    finally:
        # Never back into the suite that this is a copy of.
        os._exit(1 if status is None else status)


def forked(function, items, jobs, order=None):
    """side_by_side for a function that prints and returns a count of
    failed checks, each run in a fork of this process: yields (item,
    (status, output)) in the items' order. This process has one thread,
    since a fork copies only the thread that made it, and what another
    held stays held in the copy. Stopped is raised, when the cases running
    are done, where the run is over and some haven't been started."""
    waiting = list(order or items)
    running, ended = {}, {}
    try:
        for item in items:
            while item not in ended:
                while waiting and len(running) < jobs:
                    shared = slots()
                    if _stopped.is_set():
                        raise Stopped()
                    held = _take() if shared else None
                    if held is None and shared:
                        break
                    started, output = waiting.pop(0), tempfile.TemporaryFile()
                    running[_fork(function, started, output)] = started, held, output
                for pid in list(running):
                    done, status = os.waitpid(pid, os.WNOHANG)
                    if not done:
                        continue
                    finished, held, output = running.pop(pid)
                    if held is not None:
                        _give_back(held)
                    with output:
                        output.seek(0)
                        said = output.read().decode("utf-8", "replace")
                    ended[finished] = (-os.WTERMSIG(status) if os.WIFSIGNALED(status)
                                       else os.WEXITSTATUS(status)), said
                if item not in ended:
                    time.sleep(CHILD if running else LOOK)
            yield item, ended.pop(item)
    except BaseException:
        # Ctrl-C: the cases running took the signal too, and clean up
        # after themselves; no other is started.
        stop()
        for pid in running:
            os.waitpid(pid, 0)
        raise


def run(script, cases, chosen, jobs, extra=(), first=(), one=None):
    """Run the cases of the list `cases` whose labels are in `chosen`
    (every one when it's empty), `jobs` at a time, each in a process of
    its own; print each one's output in the list's order; return how many
    checks failed. The process is a fork of this one that calls `one`
    with a list of the one case, for how many of its checks failed, where
    that's given and FORKS allows it; else `script` again, given
    --case-index and `extra`. Cases whose labels are in `first` start
    before the rest, so a run isn't left waiting on one long case at its
    end."""
    indexes = [i for i, (label, _) in enumerate(cases) if not chosen or label in chosen]
    order = sorted(indexes, key=lambda i: cases[i][0] not in first)

    def again(index):
        with slot():
            done = subprocess.run([sys.executable, script, "--case-index", str(index)]
                                  + list(extra), stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True,
                                  stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout

    print(f"{len(indexes)} case(s), "
          + ("on the workers the run's suites share" if slots()
             else f"{jobs} at a time (-j 1 for one at a time)"))
    done = forked(lambda index: one([cases[index]]), indexes, jobs, order) if one and FORKS \
        else side_by_side(again, indexes, jobs, order)
    return report(done, lambda index: cases[index][0])


def report(done, names):
    """Print each (item, (status, output)) as it comes, the lines first;
    how many checks failed, one that a signal ended one of them, said by
    its name in names."""
    failed = 0
    for item, (status, output) in done:
        sys.stdout.write(output)
        if status < 0:
            print(f"  ERROR {names(item)}: stopped by signal {-status}")
            failed += 1
        else:
            failed += status
        sys.stdout.flush()
    return failed


def batches(function, items, size, jobs):
    """function, which prints and returns a count of failed checks, called
    with `size` of the list `items` at a time, each time in a fork of this
    process, `jobs` at once; or with the whole list, here, where there's
    one job or no fork: how many checks failed."""
    if jobs < 2 or not FORKS:
        with slot():
            return function(items)
    starts = range(0, len(items), size)
    return report(forked(lambda start: function(items[start:start + size]), starts, jobs),
                  lambda start: f"checks {start + 1} to {min(start + size, len(items))}")


def suite(script, cases, run_cases, description, first=()):
    """The main of a suite that does nothing but run its cases: its
    options read, and the cases asked for run, side by side or one after
    another; how many checks failed, and how many cases were run.
    run_cases is given a list of cases, prints their lines, and returns
    how many of their checks failed."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--case", action="append", default=[], metavar="LABEL",
                        help="run only the case with this label, as the suite's list names "
                             "it; may be given again")
    add_options(parser)
    arguments = parser.parse_args()
    if arguments.case_index is not None:
        # One case, for a run with them side by side: its lines, and how
        # many failed as the exit status.
        sys.exit(min(run_cases([cases[arguments.case_index]]), MOST))
    chosen = [case for case in cases if not arguments.case or case[0] in arguments.case]
    unknown = [label for label in arguments.case if label not in {name for name, _ in cases}]
    if unknown:
        sys.exit("no case is called " + ", ".join(repr(label) for label in unknown))
    if arguments.jobs > 1 and len(chosen) > 1:
        return run(os.path.abspath(script), cases, arguments.case, arguments.jobs,
                   first=first, one=run_cases), len(chosen)
    return run_cases(chosen), len(chosen)


def main():
    """For run-all.sh: the default -j; or a suite started in this
    command's place, taking Ctrl-C, and with --slot holding one of the
    run's workers until it ends."""
    arguments = sys.argv[1:]
    if arguments == ["--default-jobs"]:
        print(default_jobs())
        return 0
    whole = arguments[:1] == ["--slot"]
    if whole:
        del arguments[0]
    if not arguments or arguments[0].startswith("-"):
        sys.exit("usage: parallel.py --default-jobs | [--slot] SUITE.py [ARG ...]")
    # A shell that isn't keeping jobs starts a command it doesn't wait for
    # with Ctrl-C's signal ignored, which the command's own children
    # inherit, and Python leaves an ignored signal ignored: a suite
    # started that way would run on after its run was stopped. Caught
    # here, it's the system's default again in the program started from
    # here, so the suite takes it as it does in the foreground, and
    # cleans up after itself.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    if whole:
        try:
            held = None
            while slots() and held is None:
                if _stopped.is_set():         # the run is over
                    return 130
                held = _take()
                if held is None:
                    time.sleep(WHOLE)
        except KeyboardInterrupt:
            return 130
        if held is not None:
            # The lock is the open file's, so it's the suite's, which is
            # this process still, for as long as the file is open.
            os.set_inheritable(_slots["files"][held], True)
    # -u, as run-all.sh starts every suite: its lines come as it prints
    # them, for the run to show as they do.
    os.execv(sys.executable, [sys.executable, "-u"] + arguments)


if __name__ == "__main__":
    sys.exit(main())

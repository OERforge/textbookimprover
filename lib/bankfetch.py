"""
bankfetch -- the exercises a project's OpenStax books keep in OpenStax's
exercise bank, fetched into the cache unpack-cnx.py reads, as a part of
the fetch step (bin/fetch-project.py), or before the unpacker, run by
hand, unpacks a book in its sandbox. Python alone; what reads a book or an
answer is util/fetch-exercises.py, which needs lxml, run apart.

    import bankfetch
    for part in bankfetch.parts(top, project):          # each whose folder is there
        lacking = bankfetch.lacking(part)               # nothing asked of the network
        print(bankfetch.said(part, lacking))
        bankfetch.fetch(part, lacking)
    bankfetch.for_book(folder, slug, cache, update)     # the same, for one by hand

A run that unpacks a book asks nothing of the network, and leaves out an
exercise the cache lacks. Which exercises a book embeds is known only once
it's put together, so what's lacking is found first, from the part's
folder (a repository fetched for it, or one kept in upstream/), and only
that is asked for.

THE RULES

Both steps run util/fetch-exercises.py in the fetch step's sandbox
(lib/fetching.py), or, with sandboxed False, without one:

  - finding what's lacking puts the book together, which may be anyone's,
    so it has no network, and isn't given the bank's token;
  - the fetch has the network, and sees a list of exercises, and the
    pictures the cache has (its own folder of them, never what a link in
    that folder's place leads to), and not the book: it asks
    exercises.openstax.org
    for each, and for each picture the host the bank's answer names, held to
    cnx.exercises.open_url's rules (no address off the public internet, a
    size, five redirects), and may write one folder;
  - what it wrote is moved into the cache by this module: the answers to
    what was asked, by the names they're kept under, and pictures, by a
    picture's; nothing else, nothing through a link, and nothing over what
    the cache has, but for an answer's file there that can't be read, and,
    where a person asks for newer ones, an answer the fetch says is newer.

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

import collections
import errno
import json
import os
import re
import shutil
import sys
import urllib.parse

import fetching
import fetchsettings
import filekinds
import oerconfig
import projectarchive
import projectpaths
import sandbox

PROGRAM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "util", "fetch-exercises.py")
HOST = "exercises.openstax.org"                 # cnx.exercises.HOST, which needs lxml
TOKEN_VARIABLE = "OPENSTAX_EXERCISES_TOKEN"     # and its TOKEN_VARIABLE
KINDS = ("nickname", "tag")
PICTURE = re.compile(r"[0-9a-f]{16}\.(?:png|jpe?g|gif|svg|webp)")
FINDING = 60 * 60                               # seconds to put a book together

# A book whose exercises are fetched: a project's part, or, unpacked by
# hand, the book itself (kind), its name, the repository's folder, the
# books its options name, and the cache's folder where a person named one.
Part = collections.namedtuple("Part", "name folder books kind cache", defaults=("part", None))
MOST_SAID = 64 << 20                            # bytes of what a fetch says of itself


def cache():
    """The cache's folder, as cnx.exercises.default_cache gives it."""
    caches = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(caches, "textbookimprover", "cnx-exercises")


def cache_named():
    """How a message names the cache's folder, by the words cache finds it
    by and not its whole path, which would tell whoever reads the fetch
    step's lines where a person's files are kept
    (cnx.exercises.cache_named, which needs lxml)."""
    caches = "$XDG_CACHE_HOME" if os.environ.get("XDG_CACHE_HOME") else "~/.cache"
    return caches + "/textbookimprover/cnx-exercises"


def _root():
    return "with-token" if os.environ.get(TOKEN_VARIABLE) else "public"


def _answer(kind, code):
    """Where the cache keeps an exercise's answer (cnx.exercises.Bank.path)."""
    return os.path.join(_root(), kind, urllib.parse.quote(code, safe="") + ".json")


def linked(kept):
    """What to say where one of the folders of the cache kept that a fetch
    writes in is a link, or None. A cache from someone else can hold one,
    and what's fetched would go wherever it leads; and the unpacker in its
    sandbox, shown the cache alone, would find nothing there. The cache's
    own folder may be reached through one: that's the person's."""
    for folder in [os.path.join(_root(), kind) for kind in KINDS] + ["images"]:
        link = filekinds.linked_folder(kept, folder)
        if link:
            leads = projectarchive.shown(os.readlink(os.path.join(kept, link)), 200)
            return (f"In the cache of OpenStax's exercises, {link} is a link (to {leads}), and "
                    "what's fetched isn't written through one, so nothing was fetched. Take "
                    "the link out; to keep the cache elsewhere, make its whole folder a link, "
                    "and nothing in it.")
    return None


def _is_book(folder):
    return os.path.isfile(os.path.join(folder, "META-INF", "books.xml"))


def parts(top, project):
    """The project's parts an OpenStax repository's folder is in place for:
    one fetched at the commit its from names, or one from names in the
    project, each with the book its options name."""
    found, top = [], os.path.realpath(top)
    for name, block in (project.get("parts") or {}).items():
        named = block.get("from") if isinstance(block, dict) else None
        if isinstance(named, str):
            named = {"file": named}
        if not isinstance(named, dict) or named.get("unpacker") not in (None, "cnx") \
                or oerconfig.from_problems(named, "from"):
            continue                            # a run says what's wrong with it
        if "address" in named:
            if not fetchsettings.repository_current(top, str(name), str(named["address"]),
                                                    str(named["commit"])):
                continue
            folder = fetchsettings.fetched_folder(top, str(name))
        else:
            folder = os.path.join(top, *str(named["file"]).replace("\\", "/").split("/"))
        folder = os.path.realpath(folder)
        if not folder.startswith(top + os.sep) or not _is_book(folder):
            continue
        options = named.get("options") or []
        books = [str(o).split("=", 1)[1] for o in
                 (options if isinstance(options, list) else [options])
                 if str(o).startswith("--book=")]
        found.append(Part(str(name), folder, books))
    return found


def _command():
    """What runs util/fetch-exercises.py apart, and what else that reads."""
    return [os.path.realpath(sys.executable), "-s", PROGRAM], []


def _run(arguments, work, environ, sandboxed, timeout, also=(), network=False):
    command, more = _command()
    env = dict(environ, PYTHONPATH=sandbox.python_path())
    if env.get(TOKEN_VARIABLE) and not network:
        # That there's one says which of the cache's folders is read; the
        # token itself is for the bank alone.
        env[TOKEN_VARIABLE] = "one"
    return fetching.run_apart(
        command + list(arguments), work, env, sandboxed, timeout,
        also=sandbox.python_shown() + sandbox.apart_shown(list(also) + list(more)),
        network=network, keep=("PYTHONPATH", TOKEN_VARIABLE))


def _hours(seconds):
    return f"{seconds / 3600:g} hour{'' if seconds == 3600 else 's'}"


def _last(err):
    lines = [line for line in err.strip().splitlines() if line.strip()]
    return projectarchive.shown(lines[-1], 300) if lines else "it ended without saying why"


def lacking(part, environ=None, sandboxed=True, every=False):
    """[(kind, code)] for each exercise of part's book that the cache lacks,
    or lacks a picture of, or, with every, for each it embeds. Raises
    fetching.Stop where the book can't be put together."""
    environ = os.environ if environ is None else environ
    work = projectpaths.mkdtemp(prefix="exercises-lacking-")
    try:
        kept = part.cache or cache()
        listing = os.path.join(work, "lacking.tsv")
        try:
            code, _, err = _run(
                [f"--book={book}" for book in part.books]
                + ([] if every else ["--missing"])
                + [f"--exercises-cache={os.path.realpath(kept)}",
                   f"--write-list={listing}", part.folder],
                work, environ, sandboxed, FINDING, also=[part.folder, kept])
        except fetching.Late:
            code, err = 1, f"putting the book together took more than {_hours(FINDING)}"
        if code != 0 or os.path.islink(listing) or not os.path.isfile(listing):
            raise fetching.Stop(
                f"Which exercises the {part.kind} {part.name} keeps in OpenStax's exercise bank "
                f"couldn't be told: {_last(err).rstrip('.')}. None was fetched.")
        found = []
        with open(listing, encoding="utf-8") as fh:
            for line in fh:
                row = line.rstrip("\n").split("\t")
                if len(row) == 4 and row[2] in KINDS and row[3]:
                    found.append((row[2], row[3]))
        return list(dict.fromkeys(found))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def said(part, wanted):
    """What a fetch of wanted asks, and whom."""
    return (f"Fetching {len(wanted)} exercise(s) of the {part.kind} {part.name}, and the "
            f"pictures they show, from OpenStax's exercise bank ({HOST}) and wherever it keeps "
            f"its pictures, into the cache ({part.cache or cache_named()}).")


def _copy(source, dest):
    """The file at source, itself and no link, at dest, by a rename."""
    fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as fh:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        out, name = projectpaths.mkstemp(dir=os.path.dirname(dest))
        try:
            with os.fdopen(out, "wb") as to:
                shutil.copyfileobj(fh, to)
            projectpaths.as_written(name)
            os.replace(name, dest)
        except BaseException:
            os.remove(name)
            raise


def _plain(path):
    return os.path.isfile(path) and not os.path.islink(path)


def _take(fresh, kept, wanted, newer=()):
    """Move what a fetch left in fresh, its own cache, into kept, the one a
    run reads: (how many of wanted are there now, how many pictures came,
    {why: [what couldn't be put there]}). Those of wanted in newer are
    written over the cache's own. fresh is what a program that had the
    network wrote, so a folder of it that's a link is passed over with
    what it leads to."""
    top, there, came, unkept = os.path.realpath(fresh), 0, 0, collections.OrderedDict()

    def moved(below, dest, name):
        here = os.path.join(top, below)
        if os.path.realpath(os.path.dirname(here)) != os.path.dirname(here):
            return False
        if not (_readable(here) if below.endswith(".json") else _plain(here)):
            return False
        try:
            link = filekinds.linked_folder(kept, os.path.dirname(below))
            if link:
                raise OSError(errno.ELOOP, f"its folder {link} is a link")
            _copy(here, dest)
        except OSError as error:
            unkept.setdefault("it couldn't be kept in the cache: "
                              + (error.strerror or type(error).__name__), []).append(name)
            return False
        return True

    for kind, name in wanted:
        dest = os.path.join(kept, _answer(kind, name))
        if (kind, name) in newer:
            moved(_answer(kind, name), dest, name)
        there += _readable(dest) or moved(_answer(kind, name), dest, name)
    images = os.path.join(top, "images")
    if os.path.isdir(images) and not os.path.islink(images):
        for name in sorted(os.listdir(images)):
            dest = os.path.join(kept, "images", name)
            if PICTURE.fullmatch(name) and not os.path.exists(dest):
                came += moved(os.path.join("images", name), dest, name)
    return there, came, unkept


def _readable(path):
    """Whether path is an answer's file: a file and no link, and of the
    bank's shape, by cnx.exercises.answer's rule, which needs lxml. One in
    the cache that isn't, damaged, is fetched again and written over."""
    if not _plain(path):
        return False
    try:
        with open(path, "rb") as fh:
            data = json.loads(fh.read().decode("utf-8"))
        items = data.get("items") or [] if isinstance(data, dict) else None
        return isinstance(items, list) and all(isinstance(item, dict) for item in items)
    except (OSError, ValueError, RecursionError):
        return False


def _told(path, wanted):
    """What a fetch says of the exercises it asked for, util/fetch-exercises.py
    --say's file, held to its shape and to wanted, since the program that
    wrote it had the network: {what: {(kind, code): [words]}}."""
    told = {what: {} for what in SAID}
    try:
        if not _plain(path) or os.path.getsize(path) > MOST_SAID:
            return told
        with open(path, encoding="utf-8") as fh:
            said = json.load(fh)
        asked = set(wanted)
        for what, words in SAID.items():
            for row in said[what]:
                if len(row) == words + 2 and all(isinstance(one, str) for one in row) \
                        and tuple(row[:2]) in asked:
                    told[what][tuple(row[:2])] = [projectarchive.shown(w, 300) for w in row[2:]]
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        pass                            # what's missing is said by its absence
    return told


# What util/fetch-exercises.py --say writes, each a list of [kind, code]
# and so many words: Bank's own fields (cnx.exercises).
SAID = {"asked": 0, "failures": 1, "updated": 2, "unchanged": 0, "not_updated": 1,
        "unreachable": 0}


def for_book(folder, slug, given=None, update=False):
    """Fetch what the cache (given, or the default) lacks of the exercises
    the book slug of the repository in folder embeds, or, with update, ask
    the bank again for each: for the unpacker run by hand, before it
    unpacks the book in a sandbox that has no network. Says what it
    fetches. Returns what became of each, as SAID has it, for the
    unpacker's report (cnx.exercises.Bank.told). Raises fetching.Stop
    where the book can't be put together."""
    book = Part(slug, os.path.realpath(folder), [slug], "book", given)
    wanted = lacking(book, every=update)
    told = {what: {} for what in SAID}
    if wanted:
        link = linked(given or cache())
        if link:
            raise fetching.Stop(link)
        print(f"Asking OpenStax's exercise bank ({HOST}) for each of the {len(wanted)} "
              f"exercise(s) of the book {slug}, those the cache "
              f"({given or cache_named()}) has among them, and wherever it keeps its pictures "
              "for those the cache lacks." if update else said(book, wanted), flush=True)
        failures = fetch(book, wanted, update=update, told=told)[2]
        whole = next(iter(failures), "the fetch gave no answer for it")
        kept = given or cache()
        for kind, code in wanted:
            why = next((why for why, names in failures.items() if code in names), whole)
            if not _readable(os.path.join(kept, _answer(kind, code))):
                told["failures"].setdefault((kind, code), [why])
            elif update and (kind, code) in told["updated"] and any(
                    code in names for names in failures.values()):
                del told["updated"][(kind, code)]       # not kept, as _take found
                told["not_updated"][(kind, code)] = [why]
            elif update and not any((kind, code) in told[what] for what in SAID):
                told["not_updated"][(kind, code)] = [f"the bank couldn't be asked: {whole}"]
            if update:
                told["asked"][(kind, code)] = []
    return {what: [[*which, *words] for which, words in rows.items()]
            for what, rows in told.items()}


def fetch(part, wanted, environ=None, sandboxed=True, update=False, told=None):
    """Fetch wanted (lacking's) and their pictures into the cache: (how many
    exercises are there now, how many pictures came, {why: [what couldn't be
    had for it]}). With update, each the cache has is asked for again, and
    a newer one written over it. told, a dictionary, is given what the
    fetch says of each (_told). What had come is kept where the time a
    fetch is given runs out, and where a person stops it. Raises
    fetching.Stop where the cache has a link in a folder's place (linked)."""
    environ = os.environ if environ is None else environ
    link = linked(part.cache or cache())
    if link:
        raise fetching.Stop(link)
    work = projectpaths.mkdtemp(prefix="exercises-")
    try:
        kept, fresh = part.cache or cache(), os.path.join(work, "cache")
        listing, saying = os.path.join(work, "lacking.tsv"), os.path.join(work, "said.json")
        with open(listing, "w", encoding="utf-8") as fh:
            for kind, code in wanted:
                fh.write(f"{part.name}\t{part.name}\t{kind}\t{code}\n")
        # One the cache has, a picture of which it lacks, isn't asked for
        # again, but with update: its pictures are its own copy's.
        for kind, code in wanted:
            if _readable(os.path.join(kept, _answer(kind, code))):
                _copy(os.path.join(kept, _answer(kind, code)),
                      os.path.join(fresh, _answer(kind, code)))
        # Nor is a picture the cache has, which the fetch is shown: the
        # cache's own folder of them, not what a link in its place leads
        # to, since what's shown is shown to a program that has the network.
        pictures = os.path.join(os.path.realpath(kept), "images")
        shown = [pictures] if os.path.isdir(pictures) and not os.path.islink(pictures) else []

        def newer():
            said = _told(saying, wanted)
            if not update:
                said["updated"] = {}    # none was asked for, whatever it says
            if told is not None:
                told.update(said)
            return said["updated"]
        late = False
        try:
            code, _, err = _run([f"--list={listing}", f"--exercises-cache={fresh}",
                                 f"--say={saying}"] + [f"--pictures={p}" for p in shown]
                                + (["--update-exercises"] if update else []), work,
                                environ, sandboxed, fetching.DEADLINE, also=shown, network=True)
        except fetching.Late:
            late = True
        except KeyboardInterrupt:
            _take(fresh, kept, wanted, newer())
            raise
        there, came, failures = _take(fresh, kept, wanted, newer())
        report = os.path.join(work, "fetch-failures.tsv")
        if _plain(report):
            with open(report, encoding="utf-8") as fh:
                for line in fh:
                    row = line.rstrip("\n").split("\t")
                    if len(row) == 3:
                        failures.setdefault(row[2], []).append(row[1])
        if late:
            told = {name for names in failures.values() for name in names}
            failures[f"the {_hours(fetching.DEADLINE)} a fetch is given ran out"] = [
                name for kind, name in wanted if name not in told
                and not _readable(os.path.join(kept, _answer(kind, name)))]
        elif code != 0 and not failures:
            failures[_last(err)] = []
        return there, came, failures
    finally:
        shutil.rmtree(work, ignore_errors=True)

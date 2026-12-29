#!/usr/bin/env python3
"""
fetch-project.py -- fetch what a project of one's own lacks and its
settings say where to fetch from: the files project.fetch covers, and a
part's upstream repository that its from names by address and commit.

    python3 bin/fetch-project.py -d PROJECT
    python3 bin/fetch-project.py -d PROJECT --list

A run never fetches; this is the fetch step, asked for by name, before a
run. It says first which hosts it will ask, for how much, and that each
sees this computer's address, then fetches into the fetch step's store
(~/.cache/textbookimprover/fetched/, or --store) and lays each file the
project lacks in at its path, never over one it has.

Each file is taken by a hash it already has: the one the manifest at the
project's top (ti-archive.yaml) gives it; an entry's own sha256 (a file
at a URL) or digest (an archive's files); or a repository's commit, which
fixes every file. A folder at a base address takes its files' names from
the manifest. An entry with nothing to check against is fetched once and
taken nowhere: the run stops, writing project-fetched.yaml beside
project.yaml, its settings with the hash or digest added, to look over
and put in place (exit 1).

A part whose from names a repository's address and commit
(from: {address: …, commit: …, unpacker: cnx}) has that commit fetched
into output/work/fetched/<part>/, which a run unpacks the part from; a
record beside it, output/work/fetched/<part>.yaml, names the address and
commit, and a later fetch of the same commit does nothing.

A part that is an OpenStax book's repository, fetched so or kept in the
project, has the exercises the book keeps in OpenStax's exercise bank
fetched too, with their pictures, into the cache a run unpacks the book's
exercises from: those the cache lacks, found by putting the book together
apart from the network (lib/bankfetch.py).

--list says what it would fetch and fetches nothing. The download runs as
the fetch step's does (lib/fetching.py, lib/fetchnet.py): https: alone,
no private address, limits, in a sandbox; --insecure-urls and
--no-sandbox as unpack-project.py takes them. A repository is fetched
with git, which has to be installed. Before anything is fetched, it
makes the checks a run makes before it writes (projectpaths.by_hand's
links among them), since it's run before a run; a project of settings
alone has its parts' folders made, as its first run would make them,
and output/ is marked as a run's and held while the fetch goes.

Exits 0 when every file is there, 1 when a fetch failed, a proposal was
written, or a link stands where the project keeps a folder of its own,
and 2 when the settings, the project's folder, or the command line can't
be used.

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
import collections
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))

import bankfetch  # noqa: E402
import fetching  # noqa: E402
import fetchsettings  # noqa: E402
import limits  # noqa: E402
import presets  # noqa: E402
import oerconfig  # noqa: E402
import projectarchive  # noqa: E402
import projectpaths  # noqa: E402
import tiversion  # noqa: E402
import unpacking  # noqa: E402
import yaml  # noqa: E402

PROPOSAL = "project-fetched.yaml"
FETCHED = fetchsettings.FETCHED

Plan = collections.namedtuple("Plan", "wanted wholes unpinned repositories notes entries")


def _exists(top, path):
    return os.path.lexists(os.path.join(top, *path.split("/")))


def _listing(store, entry):
    return fetching.listing(store, entry.kind, entry.url, entry.commit, entry.digest,
                            entry.within, fetchsettings.contents_digest)


def _keep_listing(store, entry, whole, digest=None):
    fetching.keep_listing(store, entry.kind, entry.url, entry.commit, digest or entry.digest,
                          entry.within, {inside: (size, sha256) for inside, (_, size, sha256)
                                         in whole.files.items()})


def plan(top, project, manifest, store):
    """What a fetch for the project at top would do: Plan(wanted, files
    whose hash is known and that the project lacks; wholes, entries
    fetched whole, a repository's or an archive's with a digest, whose
    lacking files are laid out; unpinned, entries with nothing to check
    against; repositories, [(part, address, commit, unpacker)] a part's
    from names; notes). A whole entry fetched before, whose files the
    store lists by its commit or digest, is files whose hash is known,
    as the manifest's are."""
    entries, problems = fetchsettings.entries(project)
    for name, block in (project.get("parts") or {}).items():
        named = block.get("from") if isinstance(block, dict) else None
        if isinstance(named, dict) and "address" in named:
            problems.extend(oerconfig.from_problems(named, f"project.parts.{name}.from"))
    if problems:
        raise SystemExit(projectpaths.lines(*problems, "Nothing was fetched."))
    wanted, wholes, unpinned, notes = [], [], [], []
    by_entry = collections.defaultdict(list)
    for one in (manifest or {}).get("files", []):
        if one.get("role") in projectarchive.FETCHED_ROLES:
            entry = fetchsettings.first(entries, one["path"])
            if entry is not None:
                by_entry[entry.number].append(one)
    for entry in entries:
        named = by_entry.get(entry.number)
        if named:
            for one in named:
                if not _exists(top, one["path"]):
                    where = fetchsettings.source(entry, one["path"])
                    wanted.append(fetching.Wanted(one["path"], where.url, where.member,
                                                  int(one["size"]), one["sha256"],
                                                  where.commit))
        elif entry.kind == "file":
            if _exists(top, entry.where):
                continue
            if entry.sha256:
                wanted.append(fetching.Wanted(entry.where, entry.url, None, None, entry.sha256))
            else:
                unpinned.append(entry)
        elif entry.kind == "folder":
            notes.append(f"project.fetch's entry {entry.number}, the folder "
                         f"{projectarchive.shown(entry.where)} at a base address, takes its "
                         "files' names from the manifest at the project's top, which names "
                         "none of them; nothing was fetched for it.")
        elif entry.kind == "repository" or entry.digest:
            known = _listing(store, entry)
            if known is None:
                wholes.append(entry)
                continue
            for inside, (size, sha256) in sorted(known.items()):
                path = fetchsettings.path_in_project(entry, inside)
                if path is not None and not _exists(top, path) \
                        and fetchsettings.first(entries, path) is entry:
                    wanted.append(fetching.Wanted(path, entry.url, inside, size, sha256,
                                                  entry.commit))
        else:
            unpinned.append(entry)
    repositories = []
    for name, block in (project.get("parts") or {}).items():
        named = block.get("from") if isinstance(block, dict) else None
        if isinstance(named, dict) and "address" in named:
            repositories.append((str(name), str(named["address"]), str(named["commit"]),
                                 named.get("unpacker")))
    return Plan(wanted, wholes, unpinned, repositories, notes, entries)


fetched_folder = fetchsettings.fetched_folder
fetched_record = fetchsettings.fetched_record
repository_current = fetchsettings.repository_current


def _say_plan(found, top, store, insecure):
    if found.unpinned:
        # Only these are fetched, until each has its hash or digest.
        found = found._replace(wanted=[], wholes=[], repositories=[])
    lines = fetching.plan_lines(found.wanted, store, insecure) if found.wanted else []
    others = [(e.url, e.kind, e.commit) for e in sorted(found.wholes + found.unpinned,
                                                        key=lambda e: e.number)] + [
        (address, "repository", commit) for part, address, commit, _ in found.repositories
        if not repository_current(top, part, address, commit)]
    for url, kind, commit in others:
        lines.append(f"Fetching {'the commit ' + commit[:12] + ' of ' if commit else ''}"
                     f"{projectarchive.shown(url)} whole"
                     + (" by git" if kind == "repository" else "")
                     + f", at most {fetching.bags.human_size(fetching.MOST_ARCHIVE_BYTES)}.")
    if others and not any("sees this computer's address" in line for line in lines):
        lines.append("Each host sees this computer's address, and when it's asked.")
    for line in lines:
        print(line)
    for note in found.notes:
        print(f"NOTE: {note}")
    return bool(lines)


def _propose(top, entries_hashes):
    """project-fetched.yaml: project.yaml with each of entries_hashes,
    {entry number: (key, value)}, given its sha256 or digest."""
    import yamlsplice
    path = os.path.join(top, "project.yaml")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    data = oerconfig.safe_load(text) or {}
    listed = (data.get("project") or {}).get("fetch") if isinstance(data, dict) else None
    if not isinstance(listed, list):
        raise SystemExit(projectpaths.lines(
            "project.fetch isn't in project.yaml, so no proposal could be written "
            "beside it; add these to its entries yourself:",
            *(f"  entry {n}: {k}: {v}" for n, (k, v) in entries_hashes.items()),
            "Nothing was laid out."))
    for number, (key, value) in entries_hashes.items():
        listed[number - 1][key] = value
    out = yamlsplice.edit(text, [(("project", "fetch"), listed)])
    dest = os.path.join(top, PROPOSAL)
    with projectpaths.open_below(top, dest, "w", encoding="utf-8") as fh:
        fh.write(out)
    return dest


def first_fetch(top, found, options):
    """Fetch each entry with nothing to check against once, and write the
    proposal with its hash or digest. Returns the proposal's path."""
    hashes = collections.OrderedDict()
    for entry in found.unpinned:
        whole = fetching.Whole(entry.url, entry.kind, entry.commit, entry.within, **options)
        try:
            for inside in whole.files:
                whole.keep(options["store"], inside)
            if entry.kind == "file":
                hashes[entry.number] = ("sha256", whole.files[""][2])
                print(f"{projectarchive.shown(entry.url)}: sha256 {whole.files[''][2]}")
            else:
                files = {inside[len(entry.within):]: sha for inside, (_, _, sha)
                         in whole.files.items()}
                digest = fetchsettings.contents_digest(files)
                hashes[entry.number] = ("digest", digest)
                _keep_listing(options["store"], entry, whole, digest)
                print(f"{projectarchive.shown(entry.url)}: {len(files)} file(s) below "
                      f"{entry.within or 'its top'}, digest {digest}")
        finally:
            whole.close()
    return _propose(top, hashes)


def fetch_wholes(top, found, options):
    """Fetch each whole entry and lay out the files the project lacks;
    an archive's files checked against its digest first."""
    laid = 0
    store = options["store"]
    for entry in found.wholes:
        whole = fetching.Whole(entry.url, entry.kind, entry.commit, entry.within, **options)
        try:
            if entry.digest:
                files = {inside[len(entry.within):]: sha for inside, (_, _, sha)
                         in whole.files.items()}
                if fetchsettings.contents_digest(files) != entry.digest:
                    raise fetching.Stop(
                        f"What {projectarchive.shown(entry.url)} holds below "
                        f"{entry.within or 'its top'} isn't what project.fetch's entry "
                        f"{entry.number} says, by its digest: a different set of files, which "
                        "isn't taken. Nothing more was laid out.")
            _keep_listing(store, entry, whole)
            wants = []
            for inside, (_, size, sha256) in sorted(whole.files.items()):
                path = fetchsettings.path_in_project(entry, inside)
                if path is None or _exists(top, path) \
                        or fetchsettings.first(found.entries, path) is not entry:
                    continue
                whole.keep(store, inside)
                wants.append(fetching.Wanted(path, entry.url, inside, size, sha256, entry.commit))
            fetching.lay_out(top, wants, store)
            laid += len(wants)
        finally:
            whole.close()
    return laid


def _fetched_work(top):
    """output/work/fetched/, made where it isn't, and checked to be that
    folder itself: a link at it or above it would have the folder a
    part's repository replaces be one elsewhere, deleted and written."""
    work = os.path.join(top, *FETCHED)
    for depth in range(1, len(FETCHED) + 1):
        here = os.path.join(top, *FETCHED[:depth])
        if os.path.islink(here):
            raise fetching.Stop(f"{here} is a link, where a project keeps "
                                "a folder of its own. Nothing was fetched.")
        if not os.path.isdir(here):
            os.mkdir(here)
    if os.path.realpath(work) != os.path.join(os.path.realpath(top), *FETCHED):
        raise fetching.Stop(f"{work} isn't inside the project. Nothing "
                            "was fetched.")
    return work


def fetch_repositories(top, found, options):
    """Fetch each repository a part's from names into
    output/work/fetched/<part>/, with its record."""
    done = 0
    for part, address, commit, _ in found.repositories:
        if repository_current(top, part, address, commit):
            continue
        whole = fetching.Whole(address, "repository", commit, "", **options)
        fresh = None
        try:
            work = _fetched_work(top)
            fresh = projectpaths.mkdtemp(prefix=f".{part}-", dir=work)
            # Laid out from what git wrote, not kept in the store: a later
            # commit is fetched again by git whatever the store holds. And
            # without what no unpacker writes into a part
            # (unpacking.settings_names): a site's own .envrc, its
            # .github/, and its CLAUDE.md are files of its repository, not
            # of the book, and no unpacker reads one, but laid out here
            # they'd be among the project's files, where a program or a
            # coding assistant at work in the folder takes them for its
            # own (measured on a repository of dummy files, 2026-12-19).
            left_out = unpacking.settings_names(sorted(whole.files))
            kept = [inside for inside in sorted(whole.files) if inside not in left_out]
            whole.lay_out(fresh, [(inside, inside) for inside in kept])
            dest, record = fetched_folder(top, part), fetched_record(top, part)
            if os.path.islink(dest) or os.path.islink(record):
                raise fetching.Stop(f"{os.path.relpath(dest, top)} or its record is a link. "
                                    "Nothing was fetched.")
            # The record first, so that no record names what isn't there.
            if os.path.lexists(record):
                os.remove(record)
            if os.path.isdir(dest):
                shutil.rmtree(dest)
            os.replace(fresh, dest)
            fresh = None
            with projectpaths.open_below(top, record, "w", encoding="utf-8") as fh:
                yaml.safe_dump({"address": address, "commit": commit,
                                "files": len(kept), "fetched_by": tiversion.describe()},
                               fh, sort_keys=False, allow_unicode=True)
            print(f"The part {part}'s repository, at {commit[:12]}: {len(kept)} "
                  f"file(s) in {os.path.relpath(dest, top)}/.")
            if left_out:
                names = sorted(left_out)
                print(f"  Left out, {len(names)} of the commit's files that no unpacker reads "
                      "and that a program or a coding assistant at work in the folder may "
                      "take for its own settings or instructions (a name beginning with a "
                      "dot, a HEAD beside objects and refs, CLAUDE.md, AGENTS.md): "
                      + ", ".join(projectpaths.shown(n) for n in names[:5])
                      + (f", and {len(names) - 5} more" if len(names) > 5 else "") + ".")
            done += 1
        finally:
            whole.close()
            if fresh is not None:
                shutil.rmtree(fresh, ignore_errors=True)
    return done


def exercises_lacking(part, sandboxed):
    """What of part's exercises the cache lacks, or None, said, where that
    can't be told, which stops nothing else from being fetched."""
    try:
        return bankfetch.lacking(part, sandboxed=sandboxed)
    except fetching.Stop as error:
        print(str(error), file=sys.stderr)
        return None


def fetch_exercises(parts, sandboxed, known):
    """The exercises each of parts keeps in OpenStax's exercise bank and
    the cache lacks, fetched into it, each part's said first but for those
    in known, {part's name: what it lacks}, said already. Returns whether
    every one was had."""
    whole = True
    for part in parts:
        wanted = known.get(part.name)
        if wanted is None:
            wanted = exercises_lacking(part, sandboxed)
            whole = whole and wanted is not None
            if wanted:
                print(bankfetch.said(part, wanted), flush=True)
        if not wanted:
            continue
        try:
            there, pictures, failures = bankfetch.fetch(part, wanted, sandboxed=sandboxed)
        except fetching.Stop as error:
            print(f"The part {part.name}'s exercises: {error}", file=sys.stderr)
            whole = False
            continue
        print(f"The part {part.name}'s exercises: {there} of {len(wanted)} in the cache now, with "
              f"{pictures} new picture(s).")
        if failures:
            whole = False
            for why, names in list(failures.items())[:5]:
                print(f"  {len(names) or 'Some'} not had, {projectarchive.shown(why, 300)}"
                      + (": " + ", ".join(projectarchive.shown(n) for n in names[:5])
                         + (f", and {len(names) - 5} more" if len(names) > 5 else "")
                         if names else "") + ".", file=sys.stderr)
            print("  Fetching again asks again for what wasn't had, and keeps the rest.",
                  file=sys.stderr)
    return whole


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Fetch what project.fetch and a part's from say where to fetch from, "
                    "that the project lacks.")
    parser.add_argument("-d", "--dir", default=".", help="the project's folder (.)")
    parser.add_argument("--list", action="store_true",
                        help="say what would be fetched, and fetch nothing")
    parser.add_argument("--store", metavar="FOLDER", default=None,
                        help="where fetched files are kept by hash "
                             "(~/.cache/textbookimprover/fetched)")
    presets.add_options(parser)
    parser.add_argument("--insecure-urls", action="store_true", default=None,
                        help="take http: addresses and certificates that aren't valid; each "
                             "file is still checked")
    parser.add_argument("--no-sandbox", action="store_true", default=None,
                        help="fetch where neither bubblewrap nor Landlock can keep the download "
                             "from the rest of the computer")
    parser.add_argument("--max-memory", metavar="SIZE",
                        help="the memory this program and each program it starts may use "
                             "(6G, 6000M; 0 for no limit); by default three quarters of the "
                             "machine's")
    parser.add_argument("--max-time", metavar="TIME",
                        help="the processor time each program it starts may use (7200, 90m, "
                             "2h; 0 for no limit); by default 2h")
    parser.add_argument("--max-file-size", metavar="SIZE",
                        help="the largest file each program it starts may write (8G, 500M; "
                             "0 for no limit); by default 8G")
    parser.add_argument("--max-processes", metavar="N",
                        help="how many more processes and threads than you have now its "
                             "programs may start (0 for no limit); by default 2048")
    args = parser.parse_args()
    settled = presets.settle(args)
    for line in settled.lines():
        print(line, file=sys.stderr)
    # The limits first, before anything is read: the project and what it fetches may come from
    # anyone (lib/limits.py).
    try:
        limits.Limits.given(args.max_memory, args.max_time, None, args.max_file_size,
                            args.max_processes).apply()
    except ValueError as error:
        print(f"{error}. Nothing was fetched.", file=sys.stderr)
        return 2
    given = args.dir
    if not os.path.isdir(given):
        print(f"{given} isn't a folder. Nothing was fetched.", file=sys.stderr)
        return 2
    top = os.path.realpath(projectpaths.of(given).top())
    store = os.path.abspath(args.store) if args.store else fetching.default_store()
    # What a run checks before it writes anything (projectpaths.by_hand),
    # since this is run before a run: a link at one of the project's own
    # folders, or one under output/ that leads out, which a project from
    # elsewhere or code in an earlier run's sandbox could leave, would
    # have what's fetched be written, and a folder deleted, wherever it
    # leads.
    why = projectpaths.refused_root(top)
    if why:
        print(f"{top} can't be a project's folder: {why}. Nothing was fetched.",
              file=sys.stderr)
        return 2
    try:
        parts = sorted(entry.name for entry in os.scandir(os.path.join(top, "src")))
    except OSError:
        parts = []
    why = projectpaths.refused_link(top, parts) or projectpaths.outward_link(top)
    if why:
        print(f"{why}. Nothing was fetched.", file=sys.stderr)
        return 1
    try:
        project = projectarchive.settings(top)
        manifest = projectarchive.read(top)
    except (oerconfig.ConfigError, projectarchive.Problem) as error:
        print(projectpaths.lines(error, "Nothing was fetched."), file=sys.stderr)
        return 2
    try:
        found = plan(top, project, manifest, store)
    except SystemExit as stop:
        print(stop, file=sys.stderr)
        return 2
    something = _say_plan(found, top, store, args.insecure_urls)
    exercises, untold = {}, False
    if not found.unpinned:
        for part in bankfetch.parts(top, project):
            wanted = exercises_lacking(part, not args.no_sandbox)
            untold = untold or wanted is None
            exercises[part.name] = wanted or []
            if wanted:
                something = True
                print(bankfetch.said(part, wanted) + " Each host sees this computer's address, "
                      "and when it's asked.", flush=True)
        if any(unpacker in (None, "cnx") and not repository_current(top, part, address, commit)
               for part, address, commit, unpacker in found.repositories):
            print("Then, where the repository is an OpenStax book's, the exercises it keeps in "
                  f"OpenStax's exercise bank ({bankfetch.HOST}), with their pictures: how many "
                  "is known once it's here.")
    if not something:
        print("Nothing to fetch: the project has every file its settings say where to fetch "
              "from" + (", but for what the notes above say." if found.notes else
                        ", but for what's said above." if untold else "."))
        return 1 if found.notes or untold else 0
    if args.list:
        return 1 if untold else 0
    options = dict(store=store, sandboxed=not args.no_sandbox, insecure=args.insecure_urls)
    try:
        # A project of settings and a from alone is laid out as its first
        # run lays it out, so that what's fetched goes into an output/
        # marked as a run's, and no run writes it meanwhile.
        unpacking.part_folders(top, "Nothing was fetched.")
        if isinstance(projectpaths.of(top), projectpaths.Tree):
            projectpaths.claim_output(top, "Nothing was fetched.")
            projectpaths.lock(top, "Nothing was fetched.")
        if found.unpinned:
            proposal = first_fetch(top, found, options)
            print(f"{len(found.unpinned)} of project.fetch's entries have nothing to check what "
                  "is fetched against, so each was fetched once and nothing laid out. "
                  f"{os.path.relpath(proposal, top)} is project.yaml with each one's hash or "
                  "digest added: look it over, put it in place of project.yaml, and fetch "
                  "again.")
            return 1
        if found.wanted:
            fetching.complete(top, found.wanted, **options)
        laid = len(found.wanted) + fetch_wholes(top, found, options)
        fetched = fetch_repositories(top, found, options)
        whole = fetch_exercises(bankfetch.parts(top, project), not args.no_sandbox, exercises)
    except (fetching.Stop, projectpaths.Refused) as error:
        print(str(error), file=sys.stderr)
        return 1
    if laid or fetched or not any(exercises.values()):
        print(f"Fetched and checked: {laid} file(s) laid out"
              + (f", {fetched} part's repository" if fetched else "") + ".")
    return 1 if found.notes or untold or not whole else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

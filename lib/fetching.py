"""
fetching -- the fetch step: the files a thin project archive lists by
URL, fetched into a store kept by hash, checked, and laid into the
project's folder at their paths. Python alone; the network side is
lib/fetchnet.py, run in a sandbox of its own.

    import fetching
    wanted = fetching.wanted(folder, manifest)   # what isn't there, by URL
    for line in fetching.plan_lines(wanted): print(line)
    fetching.complete(folder, wanted)            # fetched, checked, laid out

WHAT A THIN ARCHIVE LISTS

A manifest entry with held: "no" and a url is a file the archive leaves
out (lib/projectarchive.py): a file at a URL, its url alone; a file of
an archive at a URL, its url the archive's and member its path in that
archive, a zip or a tar; or a file of a repository at a commit, its url
the repository's, commit the commit's full hash, and member its path
there, fetched with git (lib/fetchnet.py, git_get). Either has its size and SHA-256, and the
file taken is the one with that hash, or none: a file whose hash differs
stops the fetch, with no way past it, since a different file at the same
address is a different input. An archive at a URL is checked by what it
holds, file by file, never by its own bytes, which a host may make again
differently (GitHub's zips of a commit did, in January 2023). Only a
book's content is listed so: a source, a files part's file, an upstream
file, or one project.include names; never settings, sidecars, or what
settings name (templates, filters, fonts).

THE RULES

  - https: alone, unless insecure (--insecure-urls, a command line's
    alone): http: too, and a certificate that isn't valid. Never ftp:,
    file:, or data:;
  - no name or password in an address, no cookie or credential sent, at
    most five redirects, each held to these rules;
  - no host on a loopback, private, link-local, multicast, or reserved
    address, checked on the addresses its name gives and on the one
    connected to (lib/fetchnet.py);
  - limits: a file at a URL no larger than its size; an archive at a URL
    MOST_ARCHIVE_BYTES, unpacked under bags' limits (lib/bags.py: files,
    size, how far a member expands, names); MOST_BYTES fetched in all;
    TIMEOUT seconds a read, DEADLINE the whole fetch;
  - the download runs in a sandbox (lib/sandbox.py): bubblewrap where it
    works, with the machine's network, the system's folders, Python's,
    and lib/ read-only, and nothing writable but the folder it downloads
    into; Landlock where bubblewrap doesn't work, the same; and with
    neither, the fetch stops unless sandboxed is False (--no-sandbox);
  - nothing fetched is read as a file of its kind here: an archive at a
    URL is unpacked by bags.unpack, which reads names and bytes alone;
    what's laid out is checked by a run as any file is (its first bytes,
    lib/filekinds.py).

THE STORE

STORE under XDG_CACHE_HOME (~/.cache/textbookimprover/fetched/): each
file kept under its SHA-256 (sha256/ab/abcd…), so what's there is never
fetched again, and checked again by its hash as it's copied out, a copy
that differs taken out of the store and the fetch stopped. Downloads land
in incoming/ beside it, a folder of their own each time, gone after.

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
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import sysconfig
import urllib.parse

import bags
import projectarchive
import projectpaths
import sandbox

HERE = os.path.dirname(os.path.abspath(__file__))
NETWORK_SIDE = os.path.join(HERE, "fetchnet.py")
MOST_ARCHIVE_BYTES = 4 << 30
MOST_BYTES = bags.MOST_BYTES
TIMEOUT = 60
DEADLINE = 2 * 60 * 60
CHUNK = 1 << 20
# The roles a file may be fetched for: a book's content, never what says
# how it's built (settings, sidecars, the files settings name).
FETCHED_ROLES = projectarchive.FETCHED_ROLES
# The variables the download keeps: the locale, the path, a proxy's, and
# the certificates' (OpenSSL reads SSL_CERT_FILE and SSL_CERT_DIR).
KEPT = ("PATH", "LANG", "LANGUAGE", "TZ", "SSL_CERT_FILE", "SSL_CERT_DIR",
        "https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY", "no_proxy", "NO_PROXY",
        "all_proxy", "ALL_PROXY")

Wanted = collections.namedtuple("Wanted", "path url member size sha256 commit",
                                defaults=(None,))
# A file whose first bytes are these is Git LFS's pointer to a file kept
# elsewhere, which git doesn't fetch with the commit.
LFS_POINTER = b"version https://git-lfs.github.com/spec/"
SHA256 = re.compile(r"[0-9a-f]{64}")


class Stop(Exception):
    """The fetch can't go on; nothing it fetched was laid out."""


class Late(Stop):
    """What was run apart took longer than it's given, and was stopped."""


def default_store(environ=None):
    environ = os.environ if environ is None else environ
    cache = environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(cache, "textbookimprover", "fetched")


def shown_url(url, longest=120):
    return projectarchive.shown(url, longest)


def wanted(folder, manifest):
    """The entries of manifest (a project archive's, read) that are listed
    by URL and aren't in folder, as Wanted."""
    found = []
    for entry in manifest.get("files", []):
        if entry.get("held") != "no" or "url" not in entry:
            continue
        here = os.path.join(folder, *entry["path"].split("/"))
        if os.path.lexists(here):
            continue
        found.append(Wanted(entry["path"], entry["url"], entry.get("member"),
                            int(entry["size"]), entry["sha256"], entry.get("commit")))
    return found


def _host(url):
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def plan_lines(wanted_, store=None, insecure=False):
    """What the fetch will ask of whom, to be said before it starts: each
    host, how many files and how many bytes, an archive's being at most
    MOST_ARCHIVE_BYTES; that each sees the person's address; and what
    the store has already."""
    store = store or default_store()
    have = [w for w in wanted_ if os.path.isfile(_stored(store, w.sha256))]
    lacking = [w for w in wanted_ if w not in have]
    hosts = collections.OrderedDict()
    for want in lacking:
        host = hosts.setdefault(_host(want.url), [0, 0, set()])
        if want.member is None:
            host[0] += 1
            host[1] += want.size or 0
            host.append(want.size is None)
        else:
            host[2].add((want.url, want.commit))
    lines = []
    if have:
        lines.append(f"{len(have)} of the {len(wanted_)} file(s) listed by URL are in the "
                     f"store already ({store}), and aren't fetched again.")
    if hosts:
        lines.append(f"Fetching {len(lacking)} file(s), from {len(hosts)} host(s):")
        for host, (files, size, zips, *unknown) in hosts.items():
            said = []
            if any(unknown):
                said.append(f"{files} file(s), each at most "
                            f"{bags.human_size(MOST_ARCHIVE_BYTES)}")
            elif files:
                said.append(f"{files} file(s), {bags.human_size(size)}")
            repositories = sum(1 for _, commit in zips if commit)
            if len(zips) > repositories:
                said.append(f"{len(zips) - repositories} archive(s), each at most "
                            f"{bags.human_size(MOST_ARCHIVE_BYTES)}")
            if repositories:
                said.append(f"{repositories} repository commit(s), by git, each at most "
                            f"{bags.human_size(MOST_ARCHIVE_BYTES)}")
            lines.append(f"  {projectarchive.shown(host, 80)}: {'; '.join(said)}")
        lines.append("Each host sees this computer's address, and when it's asked.")
        if insecure:
            lines.append("WARNING: --insecure-urls: an http: address, and a certificate that "
                         "isn't valid, are taken, so anyone on the way could answer for a "
                         "host; each file is still checked by its hash.")
    return lines


def _stored(store, sha256):
    return os.path.join(store, "sha256", sha256[:2], sha256)


def _hash(path):
    one, size = hashlib.sha256(), 0
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            one.update(block)
            size += len(block)
    return size, one.hexdigest()


def _keep(store, path, sha256):
    """Move the file at path into the store under sha256, its hash."""
    dest = _stored(store, sha256)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.isfile(dest) and not os.path.islink(dest):
        os.remove(path)
        return dest
    os.replace(path, dest)
    return dest


def _environment(environ, home, keep=()):
    kept = {k: v for k, v in environ.items()
            if k in KEPT or k in keep or k.startswith("LC_")}
    kept["HOME"] = home
    kept["PYTHONDONTWRITEBYTECODE"] = "1"
    return kept


def _readable(environ):
    """What the download reads beside the system's: Python's own library
    and where it's installed (the network side runs with -I and -S, so no
    folder on the caller's path and no site-packages is read), lib/, and
    the certificates' file or folder a variable names; held to
    sandbox.apart_shown's rules, so never the home folder or a folder
    holding it, nor a temporary folder others write in."""
    found = [sysconfig.get_paths()["stdlib"], sysconfig.get_paths()["platstdlib"],
             sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix,
             os.path.dirname(os.path.abspath(sys.executable)),
             os.path.dirname(os.path.realpath(sys.executable)), HERE]
    for name in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
        if environ.get(name):
            found.append(environ[name])
    return sandbox.apart_shown(found)


def _landlock_readable(readable, network=True):
    # No /proc, which neither Python nor Git needs here, and where every
    # other process's command line would be seen (sandbox.narrow_started).
    found = ["/usr", "/dev/urandom", "/dev/random", "/etc/hosts", "/etc/passwd",
             "/etc/group"] + [os.path.join(os.sep, n) for n in sandbox.TOP_SYSTEM] \
        + sandbox.etc_shown() + list(readable)
    # /etc/resolv.conf is often a link into /run (systemd-resolved's), read
    # through it.
    if network:
        found += sandbox.network_etc() + [os.path.realpath(p) for p in sandbox.network_etc()]
    return found


def _run_network_side(spec, work, environ, sandboxed, timeout, command=None):
    """Run lib/fetchnet.py on spec in work, sandboxed as the module's
    description says: (exit code, its output, its errors). command, in
    its place: the unit suite's probe of the sandbox."""
    spec_path = os.path.join(work, "spec.json")
    with open(spec_path, "w", encoding="utf-8") as fh:
        json.dump(spec, fh)
    # Python by its real path: a name on the way to it may be a link in a
    # folder the sandbox empties (uv's, under the home folder), and the
    # network side needs no virtual environment, run with -I and -S.
    command = command or [os.path.realpath(sys.executable), "-I", "-S", NETWORK_SIDE,
                          spec_path]
    return run_apart(command, work, environ, sandboxed, timeout)


def run_apart(command, work, environ, sandboxed, timeout, also=(), network=True, keep=()):
    """Run command in work, the one folder it may write, sandboxed as the
    module's description says, or not: (exit code, its output, its
    errors). also: what it reads besides (sandbox.apart_shown's). network:
    whether it has the machine's. keep: variables it's given besides KEPT.
    Raises Stop where there's no sandbox to be had, and Late past timeout.
    However it's left, a person's Ctrl-C among the ways, nothing it
    started goes on: under Landlock it's started by the keeper
    (sandbox.said_kept), or a process it had left behind, with the
    network, would go on writing in work as what's there is taken
    (measured with a stand-in, 2026-12-29)."""
    home = os.path.join(work, "home")
    os.makedirs(home, exist_ok=True)
    env = _environment(environ, home, keep)
    readable = sorted(set(_readable(environ)) | set(also))
    kind = None
    if sandboxed:
        kind, why = sandbox.available()
        if kind is None:
            raise Stop("Neither bubblewrap nor Landlock can be used here, so the fetch can't "
                       f"be kept from the rest of the computer ({why}); --no-sandbox fetches "
                       "without it. Nothing was fetched.")
    if kind:
        try:
            if kind == "landlock":
                return sandbox.said_kept(command, env, {
                    "cwd": work, "readable": _landlock_readable(readable, network),
                    "writable": [os.path.realpath(work), "/dev/null"], "network": network},
                    timeout)
            done = sandbox.apart(command, readable, work, env, timeout, network=network)
        except subprocess.TimeoutExpired:
            raise Late("The fetch took longer than it's given. Nothing was laid out.") from None
        return done.returncode, done.stdout, done.stderr
    process = subprocess.Popen(command, cwd=work, env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                               start_new_session=True)
    try:
        out, err = process.communicate(timeout=timeout)
    except BaseException as error:
        # It has a session of its own, so a terminal's Ctrl-C doesn't reach
        # it, or the git it started: the whole of it is ended here.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
        process.communicate()
        if isinstance(error, subprocess.TimeoutExpired):
            raise Late("The fetch took longer than it's given. Nothing was laid out.") from None
        raise
    return process.returncode, out, err


def _said(out):
    found = {}
    for line in out.splitlines():
        try:
            one = json.loads(line)
        except ValueError:
            continue
        if isinstance(one, dict) and isinstance(one.get("n"), int):
            found[one["n"]] = one
    return found


def _download(fetches, work, environ, sandboxed, insecure, allowed):
    """fetches, [{"url", "most", and for a repository "commit" and
    "within"}], downloaded into work/incoming/: the path of each, in
    order, a repository's a tar of its commit. Raises Stop at the first
    that can't be."""
    incoming = os.path.join(work, "incoming")
    os.makedirs(incoming)
    spec = {"fetches": list(fetches),
            "into": os.path.realpath(incoming), "insecure": bool(insecure),
            "allowed": list(allowed), "timeout": TIMEOUT, "deadline": DEADLINE,
            "total": MOST_BYTES}
    code, out, err = _run_network_side(spec, work, environ, sandboxed, DEADLINE + 120)
    said = _said(out)
    for number, one in enumerate(fetches):
        url = one["url"]
        line = said.get(number)
        if line is None or "error" in line:
            why = line["error"] if line else (
                "the download ended without saying why"
                + (f": {projectarchive.shown(err.strip().splitlines()[-1], 200)}"
                   if err.strip() else ""))
            raise Stop(f"{shown_url(url)} couldn't be fetched: {why}. Nothing was laid out.")
    if code != 0:
        raise Stop(f"The download ended with {code}. Nothing was laid out.")
    unpinned = sorted({str(line["unpinned"]) for line in said.values() if "unpinned" in line})
    if unpinned:
        print(f"NOTE: Git {projectarchive.shown(unpinned[0], 20)} can't be held to the "
              "addresses its host was checked at, as Git 2.37 or later can, so a name whose "
              "answer changed after the check could lead it to another address. A newer Git "
              "closes that.", file=sys.stderr)
    return [os.path.join(incoming, f"{n}.part") for n in range(len(fetches))]


def _not_lfs(path, shown_path):
    """Stop where path is Git LFS's pointer, not the file."""
    if os.path.getsize(path) <= 1024:
        with open(path, "rb") as fh:
            if fh.read(len(LFS_POINTER)) == LFS_POINTER:
                raise Stop(f"{projectarchive.shown(shown_path)} is Git LFS's pointer to a file "
                           "kept elsewhere, not the file; a repository that keeps files in LFS "
                           "can't be fetched by git alone. Nothing was laid out.")


def _unpacked(path, work, number, url):
    """The archive or repository's tar at path unpacked by bags.unpack
    into a folder of work's: its path."""
    unpacked = os.path.join(work, f"unpacked-{number}")
    try:
        bags.unpack(path, unpacked)
    except bags.Refused as error:
        raise Stop(f"What {shown_url(url)} gave can't be unpacked: {error}. Nothing was laid "
                   "out.")
    return unpacked


def _members(unpacked, wants, url):
    """{sha256: path in unpacked} for each want, a member of the archive at
    url unpacked into unpacked, checked by its hash. Raises Stop where one
    isn't there or isn't the file listed."""
    found = {}
    for want in wants:
        member = projectarchive.nfc(want.member)
        here = os.path.join(unpacked, *member.split("/"))
        if os.path.islink(here) or not os.path.isfile(here):
            raise Stop(f"The archive at {shown_url(url)} doesn't hold "
                       f"{projectarchive.shown(want.member)}, which "
                       f"{projectarchive.shown(want.path)} is listed as. Nothing was laid out.")
        size, sha256 = _hash(here)
        if sha256 != want.sha256:
            raise Stop(f"{projectarchive.shown(want.member)}, in the archive at "
                       f"{shown_url(url)}, isn't the file {projectarchive.shown(want.path)} is "
                       "listed as: its hash differs, so it's a different file, which isn't "
                       "taken. Nothing was laid out.")
        if want.commit:
            _not_lfs(here, want.member)
        found[sha256] = here
    return found


def fetch(wanted_, store=None, environ=None, sandboxed=True, insecure=False, allowed=(),
          again=False):
    """Bring each of wanted_ into the store, fetching what it lacks (each,
    with again: packing's check that each address serves its file), each
    checked by its hash (the module's description). allowed: networks
    taken beside the public internet, for the suites' own server alone.
    Raises Stop; what was kept in the store stays, each file under its
    own hash."""
    environ = dict(os.environ if environ is None else environ)
    store = store or default_store(environ)
    lacking = [w for w in wanted_ if again or not os.path.isfile(_stored(store, w.sha256))]
    if not lacking:
        return
    singles = collections.OrderedDict()
    archives = collections.OrderedDict()
    for want in lacking:
        if want.member is None:
            singles.setdefault(want.url, want)
        else:
            archives.setdefault((want.url, want.commit), []).append(want)
    if sum(w.size or 0 for w in lacking) > MOST_BYTES:
        raise Stop(f"The files listed by URL come to more than {MOST_BYTES >> 30} GB. Nothing "
                   "was fetched.")
    fetches = [{"url": url, "most": want.size if want.size is not None
                else MOST_ARCHIVE_BYTES} for url, want in singles.items()] \
        + [dict({"url": url, "most": MOST_ARCHIVE_BYTES},
                **({"commit": commit, "within": _common_folder(wants)} if commit else {}))
           for (url, commit), wants in archives.items()]
    os.makedirs(os.path.join(store, "incoming"), exist_ok=True)
    work = projectpaths.mkdtemp(prefix="fetch-", dir=os.path.join(store, "incoming"))
    try:
        paths = _download(fetches, work, environ, sandboxed, insecure, allowed)
        kept = []
        for (url, want), path in zip(singles.items(), paths):
            size, sha256 = _hash(path)
            if sha256 != want.sha256:
                raise Stop(f"{shown_url(url)} isn't the file {projectarchive.shown(want.path)} "
                           "is listed as: its hash differs, so it's a different file, which "
                           "isn't taken. Nothing was laid out.")
            kept.append((path, sha256))
        for number, ((url, _), wants) in enumerate(archives.items()):
            unpacked = _unpacked(paths[len(singles) + number], work, number, url)
            kept.extend((p, s) for s, p in _members(unpacked, wants, url).items())
        for path, sha256 in kept:
            _keep(store, path, sha256)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _common_folder(wants):
    """The deepest folder holding every want's member, ending in /, or
    nothing: what git_get takes of a commit."""
    folders = [w.member.split("/")[:-1] for w in wants]
    common = folders[0]
    for names in folders[1:]:
        same = 0
        while same < min(len(common), len(names)) and common[same] == names[same]:
            same += 1
        common = common[:same]
    return "/".join(common) + "/" if common else ""


class Whole:
    """What one source gives whole, for a project of one's own that no
    manifest lists the files of (bin/fetch-project.py): a file at a URL,
    an archive at a URL, or a repository's commit below within; files,
    {path in it: (path here, size, sha256)} (a file at a URL's path is
    ""). Fetched into the store's incoming/; close() takes it away."""

    def __init__(self, url, kind, commit=None, within="", store=None, environ=None,
                 sandboxed=True, insecure=False, allowed=()):
        environ = dict(os.environ if environ is None else environ)
        store = store or default_store(environ)
        os.makedirs(os.path.join(store, "incoming"), exist_ok=True)
        self.work = projectpaths.mkdtemp(prefix="fetch-", dir=os.path.join(store, "incoming"))
        self.files = {}
        try:
            one = {"url": url, "most": MOST_ARCHIVE_BYTES}
            if kind == "repository":
                one.update(commit=commit, within=within)
            path = _download([one], self.work, environ, sandboxed, insecure, allowed)[0]
            if kind == "file":
                size, sha256 = _hash(path)
                self.files[""] = (path, size, sha256)
                return
            unpacked = _unpacked(path, self.work, 0, url)
            for folder, _, names in os.walk(unpacked):
                for name in names:
                    here = os.path.join(folder, name)
                    inside = os.path.relpath(here, unpacked).replace(os.sep, "/")
                    if not inside.startswith(within):
                        continue
                    if kind == "repository":
                        _not_lfs(here, inside)
                    size, sha256 = _hash(here)
                    self.files[projectarchive.nfc(inside)] = (here, size, sha256)
        except BaseException:
            self.close()
            raise

    def keep(self, store, inside):
        """Copy the file at inside into the store under its hash."""
        here, _, sha256 = self.files[inside]
        dest = _stored(store, sha256)
        if not os.path.isfile(dest):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(here, dest + ".part")
            os.replace(dest + ".part", dest)
        return sha256

    def lay_out(self, folder, paths):
        """Copy each file it holds at inside into folder at path, for each
        (inside, path) of paths, as lay_out does from the store."""
        top = os.path.realpath(folder)
        for inside, path in paths:
            here, _, sha256 = self.files[inside]
            if not _copied(here, _made_below(top, path), sha256):
                raise Stop(f"{projectarchive.shown(path)} changed after it was fetched. "
                           "Nothing more was laid out.")

    def close(self):
        shutil.rmtree(self.work, ignore_errors=True)


def _made_below(top, path):
    """The folders of path below top made, through no link: a link on the
    way stops it, and so does a path that would lead out of top."""
    if not projectarchive._safe_path(path):
        raise Stop(f"{projectarchive.shown(path)} isn't a path inside the project. Nothing more "
                   "was laid out.")
    here = top
    for name in path.split("/")[:-1]:
        here = os.path.join(here, name)
        if os.path.islink(here):
            raise Stop(f"{projectarchive.shown(path)} would be laid out through a link, "
                       f"{projectarchive.shown(os.path.relpath(here, top))}. Nothing more was "
                       "laid out.")
        if not os.path.isdir(here):
            os.mkdir(here)
    return os.path.join(top, *path.split("/"))


def _listing_path(store, kind, url, commit, digest, within):
    key = json.dumps([kind, url, commit or "", digest or "", within])
    return os.path.join(store, "listings",
                        hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json")


def keep_listing(store, kind, url, commit, digest, within, files):
    """Keep in the store what a source fetched whole held below within,
    {path in it: (size, sha256)}, by what pins it: a repository's commit
    or an archive's digest. A later fetch takes the files from the store
    by it, and asks the host only for what the store lacks."""
    if not (commit or digest):
        return
    path = _listing_path(store, kind, url, commit, digest, within)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as fh:
        json.dump({"kind": kind, "url": url, "commit": commit, "digest": digest,
                   "within": within, "files": {k: list(v) for k, v in files.items()}},
                  fh, sort_keys=True)
    os.replace(path + ".part", path)


def listing(store, kind, url, commit, digest, within, contents_digest=None):
    """What keep_listing kept for the same source, {path in it: (size,
    sha256)}, or None. An archive's is taken only when its digest,
    worked out again by contents_digest over the paths below within, is
    the one asked for; the store is this computer's own, as git's is."""
    path = _listing_path(store, kind, url, commit, digest, within)
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            said = json.load(fh)
        files = {str(k): (int(v[0]), str(v[1])) for k, v in said["files"].items()}
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None
    if [said.get(k) for k in ("kind", "url", "commit", "digest", "within")] \
            != [kind, url, commit, digest, within] \
            or any(not k.startswith(within) or not projectarchive._safe_path(k)
                   or not SHA256.fullmatch(v[1]) for k, v in files.items()):
        return None
    if digest and (contents_digest is None or contents_digest(
            {k[len(within):]: v[1] for k, v in files.items()}) != digest):
        return None
    return files


def _copied(source, dest, sha256):
    """Copy source to dest, a new file a link can't stand in for, checking
    its hash as it's copied: whether it was sha256 (if not, dest is taken
    away)."""
    one = hashlib.sha256()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    with open(source, "rb") as fh, os.fdopen(os.open(dest, flags, 0o644), "wb") as out:
        for block in iter(lambda: fh.read(CHUNK), b""):
            one.update(block)
            out.write(block)
    if one.hexdigest() != sha256:
        os.remove(dest)
        return False
    return True


def lay_out(folder, wanted_, store=None, environ=None):
    """Copy each of wanted_ from the store into folder at its path, through
    new files a link can't stand in for, each checked by its hash as it's
    copied. Raises Stop where one isn't in the store or differs there (the
    store's copy is then taken out)."""
    environ = os.environ if environ is None else environ
    store = store or default_store(environ)
    top = os.path.realpath(folder)
    for want in wanted_:
        source = _stored(store, want.sha256)
        if os.path.islink(source) or not os.path.isfile(source):
            raise Stop(f"{projectarchive.shown(want.path)} isn't in the store. Nothing more "
                       "was laid out.")
        if not _copied(source, _made_below(top, want.path), want.sha256):
            os.remove(source)
            raise Stop(f"The store's copy of {projectarchive.shown(want.path)} has changed "
                       "since it was fetched, and was taken out of the store; fetch again. "
                       "Nothing more was laid out.")


def complete(folder, wanted_, store=None, environ=None, sandboxed=True, insecure=False,
             allowed=()):
    """fetch, then lay_out: each of wanted_ in folder at its path."""
    fetch(wanted_, store, environ, sandboxed, insecure, allowed)
    lay_out(folder, wanted_, store, environ)

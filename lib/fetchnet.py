"""
fetchnet -- the network side of the fetch step (lib/fetching.py): the
files a thin project archive lists by URL, downloaded into one folder.
Python's standard library alone, since it's run apart from the rest, in a
sandbox of its own with the network and nothing but that folder to write:

    python3 -I -S lib/fetchnet.py SPEC

SPEC is a JSON file the fetch step writes:

    {"fetches": [{"url": "https://…", "most": 20101}, …],
     "into": "/…/incoming", "insecure": false, "allowed": [],
     "deadline": 7200, "timeout": 60, "total": 17179869184}

Each fetch is downloaded to into/<its number>.part, no more than most
bytes and no more than total in all, and said on standard output as a
line of JSON, {"n": 0, "size": 20101, "sha256": "…", "chain": [url, …]}.
A fetch with a commit is a repository's: git fetches that commit alone
into into/<its number>.git, a bare repository, and what the commit holds
below within is written to into/<its number>.part as a tar (git_get);
the first that can't be ends the run, said as {"n": 0, "error": "…"},
with exit 1. Nothing is checked here against what the manifest says: the
fetch step does that, outside the sandbox, before anything is kept.

THE RULES

  - https: alone; insecure (--insecure-urls) takes http: too, and a
    certificate that isn't valid;
  - no name or password in an address, and no cookie or credential sent;
  - at most REDIRECTS redirects, each held to the same rules (so a
    redirect to http: is refused without insecure);
  - no host on a loopback, private, link-local, multicast, or reserved
    address: each address its name gives is checked, and again the one
    connected to, before a byte is sent. Through a proxy (https_proxy and
    its kin), the proxy is connected to, and only the addresses the name
    gives here are checked, where it gives any. allowed (networks, as
    "127.0.0.0/8") is taken too: the suites' own server, never given by a
    command line;
  - each read waits at most timeout seconds, and the whole fetch at most
    deadline;
  - git (a repository's commit) is given https: alone (http: too with
    insecure), no redirect, no hook, no submodule, no credential helper,
    no configuration of the system's or the person's, and a host checked
    as above on the addresses its name gives; git connects itself, so it's
    held to those addresses (http.curloptResolve, Git 2.37 or later, and
    not through a proxy, which looks the name up itself), the address
    connected to not checked again. It fetches the one commit by its full
    hash, depth 1, within read as a path alone, and a commit holding a
    submodule or a link below within is refused. No file it writes is
    larger than most.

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

import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.parse
import urllib.request

REDIRECTS = 5
CHUNK = 1 << 20
AGENT = "TextbookImprover-fetch"


class Refused(Exception):
    """A fetch the rules don't allow, or one that failed."""


# IPv6 addresses that reach the IPv4 address in their last 32 bits, which
# is what's judged: IPv4-mapped (::ffff:0:0/96); IPv4-compatible (::/96,
# deprecated, :: and ::1 among them); and NAT64's well-known prefix
# (64:ff9b::/96), which a NAT64 gateway carries to that IPv4 address,
# though IANA lists the prefix as global.
CARRY_IPV4 = tuple(ipaddress.ip_network(n) for n in ("::ffff:0:0/96", "::ffff:0:0:0/96",
                                                    "::/96", "64:ff9b::/96"))
# Refused whatever a Python's tables say of them, since each can reach an
# address behind it: NAT64's prefix for local use, 6to4, and Teredo.
NEVER = tuple(ipaddress.ip_network(n) for n in ("64:ff9b:1::/48", "2002::/16", "2001::/32"))


def public(address, allowed=()):
    """Whether an address is on the public internet (not this machine, its
    network, a link-local, multicast, or reserved one), or in one of
    allowed's networks. An IPv6 address that carries an IPv4 one
    (CARRY_IPV4) is judged by that. The fetch step's rule, and every
    other fetch's in TextbookImprover."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if any(ip.version == net.version and ip in net for net in allowed):
        return True
    if ip.version == 6 and any(ip in net for net in CARRY_IPV4):
        ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if any(net.version == 4 and ip in net for net in allowed):
            return True
    if any(ip.version == net.version and ip in net for net in NEVER):
        return False
    return ip.is_global and not ip.is_multicast


def _connection(secure, check, through_proxy):
    """An HTTP(S) connection that refuses the address it reached when
    check doesn't take it, before a byte is sent; a proxy's own address,
    the person's, isn't checked."""
    base = http.client.HTTPSConnection if secure else http.client.HTTPConnection

    class Checked(base):
        def connect(self):
            http.client.HTTPConnection.connect(self)
            peer = self.sock.getpeername()[0]
            if not through_proxy and not check(peer):
                self.sock.close()
                raise Refused(f"its server is at {peer}, which isn't on the public internet")
            if secure:
                self.sock = self._context.wrap_socket(
                    self.sock, server_hostname=self._tunnel_host or self.host)
    return Checked


def _context(insecure):
    context = ssl.create_default_context()
    if insecure:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def _split(url):
    """An address's parts and the port it names, or Refused where it can't
    be split (a bracket it never closes in its host) or names no port a
    server can have: a redirect's address is whatever a server says."""
    try:
        parts = urllib.parse.urlsplit(url)
        return parts, parts.port
    except ValueError:
        raise Refused("its address isn't one that can be read") from None


def get(url, out, most, insecure=False, allowed=(), timeout=60, deadline=None,
        chain=None):
    """The bytes at url written to out, a file open for writing: no more
    than most. Returns (size, sha256). Raises Refused on anything the
    rules don't allow, or on a failed fetch. chain, a list, is given each
    URL asked for, the redirects' too."""
    check = lambda address: public(address, allowed)  # noqa: E731
    schemes = ("https", "http") if insecure else ("https",)
    for _ in range(REDIRECTS + 1):
        if chain is not None:
            chain.append(url)
        parts, port = _split(url)
        scheme = parts.scheme.lower()
        if scheme not in schemes:
            raise Refused(f"it's a {scheme or 'relative'}: address, and only "
                          + (" and ".join(s + ":" for s in schemes)) + " is fetched"
                          + ("" if insecure else " (--insecure-urls takes http: too)"))
        if parts.username or parts.password:
            raise Refused("its address holds a name or a password, which isn't sent")
        host = parts.hostname
        if not host:
            raise Refused("its address has no host")
        port = port or (443 if scheme == "https" else 80)
        proxy = None if urllib.request.proxy_bypass(host) \
            else urllib.request.getproxies().get(scheme)
        try:
            addresses = {info[4][0] for info in socket.getaddrinfo(host, port,
                                                                   type=socket.SOCK_STREAM)}
        except socket.gaierror as error:
            if not proxy:
                raise Refused(f"its host {host} isn't found ({error.strerror or error})")
            addresses = set()           # the proxy looks it up
        except UnicodeError:            # a part of the name too long, or empty
            raise Refused(f"its host {host} isn't a name a server can have") from None
        refused = sorted(a for a in addresses if not check(a))
        if refused:
            raise Refused(f"its host {host} is at {refused[0]}, which isn't on the public "
                          "internet")
        connection = _connection(scheme == "https", check, bool(proxy))
        context = _context(insecure) if scheme == "https" else None
        target = (parts.path or "/") + (("?" + parts.query) if parts.query else "")
        if proxy:
            via = urllib.parse.urlsplit(proxy if "//" in proxy else "http://" + proxy)
            if scheme == "https":
                conn = connection(via.hostname, via.port or 8080, timeout=timeout,
                                  context=context)
                conn.set_tunnel(host, port)
            else:
                conn = connection(via.hostname, via.port or 8080, timeout=timeout)
                target = url
        elif scheme == "https":
            conn = connection(host, port, timeout=timeout, context=context)
        else:
            conn = connection(host, port, timeout=timeout)
        try:
            conn.request("GET", target, headers={"User-Agent": AGENT, "Accept": "*/*",
                                                 "Accept-Encoding": "identity"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise Refused(f"it redirects ({response.status}) to nowhere")
                try:
                    url = urllib.parse.urljoin(url, location)
                except ValueError:
                    url = location      # refused above, as one that can't be read
                continue
            if response.status != 200:
                raise Refused(f"its server answered {response.status} "
                              f"{_printable(response.reason)}")
            length = response.getheader("Content-Length")
            if length and length.strip().isdigit() and int(length) > most:
                raise Refused(f"its server says it's {int(length)} bytes, more than the "
                              f"{most} it can be")
            digest, size = hashlib.sha256(), 0
            while True:
                if deadline is not None and time.monotonic() > deadline:
                    raise Refused("the fetch took longer than it's given")
                block = response.read(min(CHUNK, most - size + 1))
                if not block:
                    break
                size += len(block)
                if size > most:
                    raise Refused(f"it's more than the {most} bytes it can be")
                digest.update(block)
                out.write(block)
            return size, digest.hexdigest()
        except (OSError, http.client.HTTPException) as error:
            if isinstance(error, Refused):
                raise
            raise Refused(f"its fetch failed ({_printable(error)})")
        finally:
            conn.close()
    raise Refused(f"it redirects more than {REDIRECTS} times")


GIT_CONFIG = ["-c", "protocol.allow=never", "-c", "protocol.https.allow=always",
              "-c", "http.followRedirects=false", "-c", "core.hooksPath=/dev/null",
              "-c", "fetch.recurseSubmodules=false", "-c", "credential.helper=",
              "-c", "core.askPass=", "-c", "transfer.fsckObjects=true"]


def _git_environment():
    env = {k: v for k, v in os.environ.items()
           if k in ("PATH", "HOME", "LANG", "TZ", "SSL_CERT_FILE", "SSL_CERT_DIR")
           or k.lower() in ("https_proxy", "http_proxy", "no_proxy", "all_proxy")}
    # GIT_LITERAL_PATHSPECS: within is a path and nothing more, read the
    # same way by ls-tree, which checks it, and archive, which writes it.
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_ASKPASS="", SSH_ASKPASS="", GIT_PROTOCOL_FROM_USER="0", LC_ALL="C",
               GIT_LITERAL_PATHSPECS="1")
    if os.environ.get("SSL_CERT_FILE"):
        env["GIT_SSL_CAINFO"] = os.environ["SSL_CERT_FILE"]
    return env


# The first Git that takes http.curloptResolve, which holds it to the
# addresses checked.
PINNED_GIT = (2, 37)


def _git_version():
    """Git's version as a tuple of numbers, or () where it can't be told."""
    import subprocess
    try:
        said = subprocess.run(["git", "--version"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env=_git_environment(),
                              timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ()
    found = re.search(r"(\d+)\.(\d+)", said)
    return tuple(int(n) for n in found.groups()) if found else ()


def _pin(host, port, addresses):
    """http.curloptResolve's value holding git to addresses for host."""
    return f"{host}:{port}:" + ",".join(f"[{a}]" if ":" in a else a for a in sorted(addresses))


def git_get(url, commit, within, repo, out, most, insecure=False, allowed=(), deadline=None,
            notes=None):
    """What the commit holds below within (a folder's path ending in /,
    or nothing), from the repository at url, written to out, a file open
    for writing, as a tar. Raises Refused as get does, and where git
    can't, the commit isn't one, or it holds a submodule or a link below
    within. git is held to the addresses checked (http.curloptResolve),
    where it isn't given a proxy and takes the setting (PINNED_GIT);
    where it doesn't, notes, a dict, is given "unpinned", its version."""
    import resource
    import subprocess
    schemes = ("https", "http") if insecure else ("https",)
    # In ASCII alone: libcurl may convert a name outside it by another
    # rule (IDNA 2008) than the lookup here (IDNA 2003), and look the
    # converted name up itself, past the pin.
    if not url.isascii() or not url.isprintable() or " " in url:
        raise Refused("its address isn't printable ASCII with no space; give a name outside "
                      "ASCII in its xn-- form")
    parts, port = _split(url)
    if parts.scheme.lower() not in schemes:
        raise Refused(f"it's a {parts.scheme or 'relative'}: address, and git is given "
                      + " and ".join(s + ":" for s in schemes) + " alone")
    if parts.username or parts.password:
        raise Refused("its address holds a name or a password, which isn't sent")
    host = parts.hostname
    if not host:
        raise Refused("its address has no host")
    proxy = None if urllib.request.proxy_bypass(host) else urllib.request.getproxies().get(
        parts.scheme.lower())
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(
            host, port or 443, type=socket.SOCK_STREAM)}
    except socket.gaierror as error:
        if not proxy:
            raise Refused(f"its host {host} isn't found ({error.strerror or error})")
        addresses = set()
    except UnicodeError:
        raise Refused(f"its host {host} isn't a name a server can have") from None
    refused = sorted(a for a in addresses if not public(a, allowed))
    if refused:
        raise Refused(f"its host {host} is at {refused[0]}, which isn't on the public "
                      "internet")
    config = list(GIT_CONFIG) + (["-c", "protocol.http.allow=always", "-c",
                                  "http.sslVerify=false"] if insecure else [])
    env = _git_environment()
    # git looks the name up again to connect, and an answer that changed
    # since the check could lead it elsewhere: it's held to the addresses
    # checked. Through a proxy, the proxy looks the name up, so there's
    # nothing here to hold it to; a host given as an address is that one.
    try:
        ipaddress.ip_address(host)
        literal = True
    except ValueError:
        literal = False
    if addresses and not proxy and not literal:
        version = _git_version()
        if version >= PINNED_GIT:
            port = port or (443 if parts.scheme.lower() == "https" else 80)
            config += ["-c", "http.curloptResolve=" + _pin(host, port, addresses)]
        elif notes is not None:
            notes["unpinned"] = ".".join(map(str, version)) or "unknown"

    def limited():
        resource.setrlimit(resource.RLIMIT_FSIZE, (most, most))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    def git(args, stdout=subprocess.PIPE):
        left = None if deadline is None else max(1.0, deadline - time.monotonic())
        try:
            done = subprocess.run(["git"] + config + args, stdout=stdout,
                                  stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, env=env,
                                  timeout=left, preexec_fn=limited)
        except subprocess.TimeoutExpired:
            raise Refused("the fetch took longer than it's given")
        except OSError as error:
            raise Refused(f"git couldn't be started ({_printable(error)}); it's needed to "
                          "fetch a repository")
        if done.returncode != 0:
            said = done.stderr.decode("utf-8", "replace").strip().splitlines()
            doing = next((a for a in args if a in ("init", "fetch", "cat-file", "ls-tree",
                                                    "archive")), "run")
            raise Refused({"init": "git couldn't make a repository to fetch into",
                           "fetch": "git couldn't fetch the commit",
                           "cat-file": "git couldn't read the commit",
                           "ls-tree": "git couldn't list the commit's files",
                           "archive": "git couldn't write the commit's files"}.get(
                               doing, "git couldn't run")
                          + _git_said(said)
                          + ("; git follows no redirect, so give the address it moves to "
                             "(GitLab's ends in .git)" if any(re.search(
                                 r"returned error: 30[1278]\b", line) for line in said)
                             else ""))
        return done.stdout
    form = ["--object-format=sha256"] if len(commit) == 64 else []
    git(["init", "-q", "--bare"] + form + [repo])
    git(["-C", repo, "fetch", "-q", "--depth", "1", "--no-tags", "--", url, commit])
    kind = git(["-C", repo, "cat-file", "-t", commit]).decode("ascii", "replace").strip()
    if kind != "commit":
        raise Refused(f"{commit} is a {kind or 'nothing'} there, not a commit")
    listed = git(["-C", repo, "ls-tree", "-r", "-z", "--full-tree", commit]
                 + (["--", within] if within else []))
    for item in listed.split(b"\0"):
        if not item:
            continue
        mode, _, rest = item.partition(b" ")
        name = rest.partition(b"\t")[2].decode("utf-8", "replace")
        if mode == b"160000":
            raise Refused(f"the commit holds a submodule, {_printable(name)}, whose files "
                          "git doesn't fetch with it")
        if mode == b"120000":
            raise Refused(f"the commit holds a link, {_printable(name)}, which isn't taken")
    git(["-C", repo, "archive", "--format=tar", commit] + (["--", within] if within else []),
        stdout=out)
    out.flush()
    return os.fstat(out.fileno()).st_size


def _git_said(said):
    """What a failed git says, as the end of a message: the first line it
    gives as an error of its own (error: ..., which for a fetch over HTTPS
    names the connection's failure, such as curl 56, a reset) and its
    last, which is all a fetch cut short says otherwise ("fatal:
    fetch-pack: invalid index-pack output"), each printable and bounded.
    A server's own lines, which git prints after remote:, aren't taken as
    the cause."""
    if not said:
        return ""
    cause = next((line for line in said if line.startswith("error:")), None)
    shown = [cause, said[-1]] if cause and cause != said[-1] else [said[-1]]
    return " (" + "; ".join(_printable(line) for line in shown) + ")"


def _printable(value, longest=200):
    text = "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(value))
    return text if len(text) <= longest else text[:longest - 1] + "…"


def _say(line):
    sys.stdout.write(json.dumps(line) + "\n")
    sys.stdout.flush()


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("fetchnet.py takes the path of its spec\n")
        return 2
    with open(argv[1], encoding="utf-8") as fh:
        spec = json.load(fh)
    into = spec["into"]
    allowed = [ipaddress.ip_network(n) for n in spec.get("allowed", ())]
    timeout = float(spec.get("timeout", 60))
    deadline = time.monotonic() + float(spec.get("deadline", 7200))
    left = int(spec.get("total", 16 << 30))
    insecure = bool(spec.get("insecure"))
    for number, fetch in enumerate(spec["fetches"]):
        most = min(int(fetch["most"]), left)
        path = os.path.join(into, f"{number}.part")
        chain, notes = [], {}
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            with os.fdopen(os.open(path, flags, 0o600), "wb") as out:
                if fetch.get("commit"):
                    chain.append(fetch["url"])
                    size = git_get(fetch["url"], fetch["commit"], fetch.get("within", ""),
                                   os.path.join(into, f"{number}.git"), out, most, insecure,
                                   allowed, deadline, notes)
                    sha256 = None
                else:
                    size, sha256 = get(fetch["url"], out, most, insecure, allowed, timeout,
                                       deadline, chain)
        except Refused as error:
            _say({"n": number, "error": str(error), "chain": chain})
            return 1
        except OSError as error:
            _say({"n": number, "error": f"it couldn't be written ({_printable(error)})",
                  "chain": chain})
            return 1
        left -= size
        _say(dict({"n": number, "size": size, "sha256": sha256, "chain": chain}, **notes))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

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
line of JSON, {"n": 0, "size": 20101, "sha256": "…", "chain": [url, …]};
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
    deadline.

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


def public(address, allowed=()):
    """Whether an address is on the public internet (not this machine, its
    network, a link-local, multicast, or reserved one), or in one of
    allowed's networks."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    if any(ip.version == net.version and ip in net for net in allowed):
        return True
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
        parts = urllib.parse.urlsplit(url)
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
        port = parts.port or (443 if scheme == "https" else 80)
        proxy = None if urllib.request.proxy_bypass(host) \
            else urllib.request.getproxies().get(scheme)
        try:
            addresses = {info[4][0] for info in socket.getaddrinfo(host, port,
                                                                   type=socket.SOCK_STREAM)}
        except socket.gaierror as error:
            if not proxy:
                raise Refused(f"its host {host} isn't found ({error.strerror or error})")
            addresses = set()           # the proxy looks it up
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
                url = urllib.parse.urljoin(url, location)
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
        chain = []
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            with os.fdopen(os.open(path, flags, 0o600), "wb") as out:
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
        _say({"n": number, "size": size, "sha256": sha256, "chain": chain})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

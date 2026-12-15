"""
httpsserver -- an HTTPS server on 127.0.0.1 for the suites' checks of the
fetch step (lib/fetching.py, lib/fetchnet.py), serving a folder, with a
certificate made for it by OpenSSL's command line.

    import httpsserver
    server = httpsserver.start(folder, work)   # None where openssl isn't here
    server.url("file.txt")                     # https://127.0.0.1:PORT/file.txt
    server.redirects["/old"] = "https://…"     # a path answered with a 302
    server.repositories["/econ.git"] = folder  # a repository git fetches from
    server.env()                               # the variables a fetch trusts it by
    server.stop()

The fetch step refuses 127.0.0.1, as every loopback address: a check
that fetches from this server gives the library allowed=["127.0.0.0/8"],
which no command line passes.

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

import gzip
import http.server
import os
import shutil
import ssl
import subprocess
import threading
import urllib.parse

ALLOWED = ["127.0.0.0/8"]

# A script run as python3 -c LOOPBACK_DRIVER ROOT SCRIPT ARGUMENT…: the
# script, its fetches given allowed=ALLOWED, which no command line gives,
# so that a script's own run can fetch from this server.
LOOPBACK_DRIVER = r"""
import os, runpy, sys
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
import fetching
fetch, whole = fetching.fetch, fetching.Whole.__init__
fetching.fetch = lambda wanted, *a, **k: fetch(wanted, *a[:4], **dict(
    k, allowed=["127.0.0.0/8"]))
fetching.Whole.__init__ = lambda self, *a, **k: whole(self, *a, **dict(
    k, allowed=["127.0.0.0/8"]))
script = sys.argv[2]
sys.argv = [script] + sys.argv[3:]
runpy.run_path(script, run_name="__main__")
"""


def _packet(text):
    data = text.encode("ascii")
    return b"%04x" % (len(data) + 4) + data


class _Handler(http.server.SimpleHTTPRequestHandler):
    redirects = {}
    asked = []
    repositories = {}

    def _repository(self):
        """(repository's folder, what's asked of it) for a path git asks
        of a repository the server has, or (None, None)."""
        path = urllib.parse.urlsplit(self.path).path
        for prefix, folder in self.repositories.items():
            if path.startswith(prefix + "/"):
                return folder, path[len(prefix) + 1:]
        return None, None

    def _upload_pack(self, arguments, given=b""):
        # git's smart HTTP, as git-http-backend serves it, protocol 0;
        # any commit may be asked for by its hash, as GitHub allows.
        return subprocess.run(["git", "-c", "uploadpack.allowAnySHA1InWant=true",
                               "upload-pack", "--stateless-rpc"] + arguments,
                              input=given, capture_output=True,
                              env=dict(os.environ, GIT_PROTOCOL="")).stdout

    def _send(self, kind, body):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        _Handler.asked.append(self.path)
        folder, asked = self._repository()
        if folder is None or asked != "git-upload-pack":
            self.send_error(404)
            return
        given = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.headers.get("Content-Encoding") == "gzip":
            given = gzip.decompress(given)
        self._send("application/x-git-upload-pack-result", self._upload_pack([folder], given))

    def log_message(self, *args):
        pass

    def do_GET(self):
        _Handler.asked.append(self.path)
        folder, asked = self._repository()
        if folder is not None:
            if asked != "info/refs" or "service=git-upload-pack" not in self.path:
                self.send_error(404)
                return
            body = _packet("# service=git-upload-pack\n") + b"0000" + self._upload_pack(
                ["--advertise-refs", folder])
            self._send("application/x-git-upload-pack-advertisement", body)
            return
        if self.path in self.redirects:
            self.send_response(302)
            self.send_header("Location", self.redirects[self.path])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        super().do_GET()


class Server:
    def __init__(self, httpd, cert):
        self.httpd, self.cert = httpd, cert
        self.port = httpd.server_address[1]
        self.redirects = _Handler.redirects
        self.asked = _Handler.asked
        self.repositories = _Handler.repositories

    def url(self, path):
        return f"https://127.0.0.1:{self.port}/{path}"

    def env(self, base=None):
        """The environment a fetch from it is given: its certificate the
        one trusted, and no proxy."""
        env = dict(os.environ if base is None else base)
        for name in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY", "all_proxy",
                     "ALL_PROXY"):
            env.pop(name, None)
        env.update(SSL_CERT_FILE=self.cert, NO_PROXY="*", no_proxy="*")
        return env

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def start(folder, work):
    """A server for folder, its certificate made in work; None where
    openssl isn't on the path."""
    openssl = shutil.which("openssl")
    if not openssl:
        return None
    os.makedirs(work, exist_ok=True)
    cert, key = os.path.join(work, "cert.pem"), os.path.join(work, "key.pem")
    made = subprocess.run([openssl, "req", "-x509", "-newkey", "ec", "-pkeyopt",
                           "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", key, "-out",
                           cert, "-days", "2", "-subj", "/CN=localhost", "-addext",
                           "subjectAltName=DNS:localhost,IP:127.0.0.1"],
                          capture_output=True, text=True)
    if made.returncode != 0:
        return None
    _Handler.redirects, _Handler.asked, _Handler.repositories = {}, [], {}

    def handler(*args, **kwargs):
        return _Handler(*args, directory=folder, **kwargs)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return Server(httpd, cert)

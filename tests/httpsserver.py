"""
httpsserver -- an HTTPS server on 127.0.0.1 for the suites' checks of the
fetch step (lib/fetching.py, lib/fetchnet.py), serving a folder, with a
certificate made for it by OpenSSL's command line.

    import httpsserver
    server = httpsserver.start(folder, work)   # None where openssl isn't here
    server.url("file.txt")                     # https://127.0.0.1:PORT/file.txt
    server.redirects["/old"] = "https://…"     # a path answered with a 302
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

import http.server
import os
import shutil
import ssl
import subprocess
import threading

ALLOWED = ["127.0.0.0/8"]


class _Handler(http.server.SimpleHTTPRequestHandler):
    redirects = {}
    asked = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        _Handler.asked.append(self.path)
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
    _Handler.redirects, _Handler.asked = {}, []

    def handler(*args, **kwargs):
        return _Handler(*args, directory=folder, **kwargs)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return Server(httpd, cert)

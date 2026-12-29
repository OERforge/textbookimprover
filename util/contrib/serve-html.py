#!/usr/bin/env python3
"""
serve-html.py -- see a folder's web pages in a browser, on this computer.

    cd output/html
    python3 ~/src/textbookimprover/util/contrib/serve-html.py

Its first page lists the pages (.html, .htm, .xhtml) in the folder it's
run in, or in the one named, and in the folders inside it, each by its
title, and links to them. Ctrl-C stops it.

A page opened from a folder (file:///...) isn't what a reader gets from a
website: Chrome and Edge load no captions for its videos, and YouTube's
player, which asks for the address of the page it's on, shows an error.
Python's own server, python3 -m http.server, cures both, but sends a file
from its beginning only, so that a video can't be started in the middle,
or its slider moved, and offers the folder to every computer on the
network unless it's told otherwise. This one sends the part of a file it's
asked for, and answers this computer alone.

What it answers with: the folder's files, but none that is hidden (its
name, or a folder's, starts with a dot), and none that a link in the
folder leads outside it to. A script in a page it shows can read every
one of them and send them to a website, as one in a page opened from the
folder can't. So run it in a folder of built pages, not in your home
folder, and build a book you don't trust with --active-content strip
before you look at it. While this runs, another program on this computer
that learns its address can ask for the files too.

Its address is new each time it's run (pages-1a2b3c4d.localhost, which a
browser takes for this computer). A browser keeps cookies by name, not by
port. At localhost a script in a page could use your sign-in at any other
program on this computer that you open in a browser, and could leave
cookies, or a script of its own, for whatever is shown there next. If
your browser can't find the address, --localhost has this answer at
http://localhost, as other local servers do, and not at a new name.

--open opens the first page in your browser: the one BROWSER names, where
you've set it; under WSL, Windows' own; and otherwise the desktop's.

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
import html
import http.server
import mimetypes
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading
from email.utils import formatdate
from urllib.parse import quote, unquote, urlsplit

PAGES = (".html", ".htm", ".xhtml")
# What each kind of file is sent as, where Python's own table is without
# it, or takes it from the computer's, which can say otherwise. A page says
# its own encoding.
TYPES = {
    ".html": "text/html", ".htm": "text/html", ".xhtml": "application/xhtml+xml",
    ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".json": "application/json",
    ".svg": "image/svg+xml", ".webp": "image/webp", ".avif": "image/avif",
    ".vtt": "text/vtt; charset=utf-8", ".mp4": "video/mp4", ".m4v": "video/mp4",
    ".webm": "video/webm", ".ogv": "video/ogg", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
    ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav",
    ".flac": "audio/flac", ".woff": "font/woff", ".woff2": "font/woff2",
    ".epub": "application/epub+zip", ".md": "text/plain; charset=utf-8",
    ".adoc": "text/plain; charset=utf-8", ".csv": "text/plain; charset=utf-8",
}
FIRST_PORT, PORTS = 8000, 20
MOST_LISTED = 5000
# As far into a page as its <title> is looked for, and as much of a file
# as is held at once while it's sent.
HEAD, PIECE = 1 << 16, 1 << 18
RANGE = re.compile(r"bytes=([0-9]{0,18})-([0-9]{0,18})", re.ASCII)

STYLE = """
body { font: 1.0625rem/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 45rem;
       padding: 0 1rem; color: #1a1a1a; background: #fff; }
h1 { font-size: 1.5rem; line-height: 1.25; overflow-wrap: anywhere; }
h2 { font-size: 1.125rem; margin: 1.5rem 0 0.25rem; overflow-wrap: anywhere; }
ul { margin: 0.25rem 0; padding-left: 1.25rem; }
li { margin: 0.25rem 0; overflow-wrap: anywhere; }
a { color: #0550ae; }
.name { color: #57606a; }
@media (prefers-color-scheme: dark) {
  body { color: #e6e6e6; background: #1b1b1b; } a { color: #8cb8ff; } .name { color: #a8b0b8; }
}
"""


def shown(text):
    """text for the terminal, its control characters written out."""
    return "".join(c if c.isprintable() else "\\x%02x" % ord(c) if ord(c) < 256
                   else "\\u%04x" % ord(c) for c in text)


def title(path):
    """A page's <title>, or "" where it has none in its first part."""
    try:
        with open(path, "rb") as fh:
            text = fh.read(HEAD).decode("utf-8", "replace")
    except OSError:
        return ""
    lower = text.lower()
    start = lower.find("<title")
    start = lower.find(">", start) + 1 if start >= 0 else 0
    end = lower.find("</title", start) if start else -1
    return " ".join(html.unescape(text[start:end]).split())[:200] if end >= 0 else ""


def within(folder, path):
    """The file path leads to, or None: none there, not a file, or, by a
    link, one that's hidden or outside folder."""
    try:
        top, path = os.path.realpath(folder), os.path.realpath(path)
        if os.path.commonpath([top, path]) != top or not stat.S_ISREG(os.stat(path).st_mode):
            return None
        inside = os.path.relpath(path, top).split(os.sep)
    except (OSError, ValueError):       # a name with a NUL in it, too
        return None
    return None if any(part.startswith(".") for part in inside) else path


def pages(folder):
    """[(the folder a page is in, its name)] for each page under folder,
    in order, and whether there are more than are listed. None that isn't
    given out (within), and no link to a folder followed."""
    found = []
    for where, folders, names in os.walk(folder):
        folders[:] = sorted(n for n in folders if not n.startswith("."))
        for name in sorted(names):
            if name.lower().endswith(PAGES) and not name.startswith(".") \
                    and within(folder, os.path.join(where, name)):
                if len(found) == MOST_LISTED:
                    return found, True
                found.append((os.path.relpath(where, folder), name))
    return found, False


def listing(folder):
    """The first page: the folder's pages, by the folder each is in."""
    found, more = pages(folder)
    name = html.escape(os.path.basename(folder) or folder)
    out = ['<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
           '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
           f"<title>Pages in {name}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n<main>\n"
           f"<h1>Pages in {name}</h1>\n"]
    if not found:
        out.append("<p>No web page is in this folder, or in a folder inside it.</p>\n")
    last = None
    for where, page in found:
        if where != last:
            if last is not None:
                out.append("</ul>\n")
            if where != ".":
                out.append(f"<h2>{html.escape(where.replace(os.sep, '/'))}</h2>\n")
            out.append("<ul>\n")
            last = where
        path = page if where == "." else os.path.join(where, page)
        said = title(os.path.join(folder, path))
        text = html.escape(said or page)
        named = f' <span class="name">{html.escape(page)}</span>' if said else ""
        address = quote(path.replace(os.sep, "/"), errors="surrogateescape")
        out.append(f'<li><a href="/{address}">{text}</a>{named}</li>\n')
    if found:
        out.append("</ul>\n")
    if more:
        out.append(f"<p>Only the first {MOST_LISTED} are listed.</p>\n")
    out.append("</main>\n</body>\n</html>\n")
    return "".join(out).encode("utf-8", "replace")


def file_at(folder, address):
    """The file an address names in folder, or None: none there, not a
    file, hidden, or outside the folder, by its name or by a link."""
    try:
        parts = unquote(urlsplit(address).path, errors="surrogateescape").split("/")[1:]
        if parts and parts[-1] == "":
            parts[-1] = "index.html"
        for part in parts:
            if not part or part.startswith(".") or os.name == "nt" and re.search(r"[\\:]", part):
                return None
    except ValueError:
        return None
    return within(folder, os.path.join(folder, *parts))


def part_asked(header, size):
    """(first, last) of the bytes a Range header asks for, None where it
    asks for the whole or for what isn't sent in parts, and False where
    the file has none of them."""
    asked = RANGE.fullmatch((header or "").strip())
    if not asked or not (asked[1] or asked[2]):
        return None
    if not asked[1]:
        first, last = max(size - int(asked[2]), 0), size - 1
    else:
        first, last = int(asked[1]), min(int(asked[2] or size - 1), size - 1)
        if asked[2] and int(asked[2]) < first:
            return None
    return (first, last) if first <= last else False


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60
    folder = None                       # set by server()
    missed = None
    names = ()

    def ours(self):
        """Whether the request names one of the names this answers to. A
        website whose name is made to lead here (DNS rebinding) asks for
        its own, and could read what it's answered with. And a page shown
        at this run's name could open itself again at localhost, where the
        name keeps it from, if this answered there too."""
        host = (self.headers.get("Host") or "").strip().lower()
        return re.sub(r":[0-9]+\Z", "", host) in self.names

    def answer(self, status, kind, length, **headers):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        # Read afresh each time, so a page built again is seen.
        self.send_header("Cache-Control", "no-cache")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()

    def words(self, status, text):
        data = (text + "\n").encode("utf-8")
        self.answer(status, "text/plain; charset=utf-8", len(data))
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        if not self.ours():
            self.words(403, "Open the address serve-html.py gave when it was started.")
            return
        if urlsplit(self.path).path == "/":
            data = listing(self.folder)
            self.answer(200, "text/html; charset=utf-8", len(data),
                        Content_Security_Policy="default-src 'none'; style-src 'unsafe-inline'")
            if self.command != "HEAD":
                self.wfile.write(data)
            return
        path = file_at(self.folder, self.path)
        try:
            fh = open(path, "rb") if path else None
        except OSError:
            fh = None
        if fh is None:
            if self.path not in self.missed and len(self.missed) < 1000:
                self.missed.add(self.path)
                print("Not found: " + shown(unquote(self.path))[:300], flush=True)
            self.words(404, "Not found.")
            return
        with fh:
            self.send_file(fh, os.path.splitext(path)[1].lower())

    do_HEAD = do_GET

    def send_file(self, fh, extension):
        found = os.fstat(fh.fileno())
        kind = TYPES.get(extension) or mimetypes.guess_type("x" + extension)[0] \
            or "application/octet-stream"
        said = {"Accept_Ranges": "bytes",
                "Last_Modified": formatdate(found.st_mtime, usegmt=True)}
        part = part_asked(self.headers.get("Range"), found.st_size)
        if part is False:
            self.answer(416, kind, 0, Content_Range=f"bytes */{found.st_size}")
            return
        if part is None:
            left = found.st_size
            self.answer(200, kind, left, **said)
        else:
            left = part[1] - part[0] + 1
            fh.seek(part[0])
            self.answer(206, kind, left, **said,
                        Content_Range="bytes %d-%d/%d" % (*part, found.st_size))
        while left and self.command != "HEAD":
            data = fh.read(min(left, PIECE))
            if not data:                # cut short while it was being sent
                self.close_connection = True
                break
            self.wfile.write(data)
            left -= len(data)

    def handle(self):
        # A browser leaves a video's file as soon as it has what it wants.
        try:
            super().handle()
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, asking for an address again takes it from a program that
    # has it.
    allow_reuse_address = os.name != "nt"


def server(folder, names, port=None):
    """A server of folder, answering to names, at port, or at the first
    free one from 8000."""
    handler = type("FolderHandler", (Handler,),
                   {"folder": folder, "missed": set(), "names": names})
    tried = [port] if port is not None else range(FIRST_PORT, FIRST_PORT + PORTS)
    for number in tried:
        try:
            return Server(("127.0.0.1", number), handler)
        except OSError as exc:
            problem = exc
    asked = f"port {port}" if port is not None else f"ports {tried[0]} to {tried[-1]}"
    sys.exit(f"serve-html.py: {asked} can't be used: {problem.strerror or problem}. "
             "Name another with --port.")


def windows_opener(environ, release):
    """Under WSL, the command that opens an address in Windows' default
    browser, or None: anywhere else, where BROWSER names another, or where
    Windows' programs aren't to be found. A distribution in WSL has no
    browser of its own unless one is installed there, and xdg-open tries
    a list of them, Lynx among them, which doesn't find a name under
    localhost. release: the kernel's, which says microsoft there."""
    if environ.get("BROWSER") or not (
            environ.get("WSL_DISTRO_NAME") or "microsoft" in release.lower()):
        return None
    program = shutil.which("rundll32.exe", path=environ.get("PATH")) \
        or "/mnt/c/Windows/System32/rundll32.exe"
    return [program, "url.dll,FileProtocolHandler"] if os.path.isfile(program) else None


def open_browser(address):
    """Open address in a browser. Called beside the server, not before it:
    a browser that runs in the terminal is waited for till it's closed."""
    command = windows_opener(os.environ, platform.release())
    if command:
        try:
            subprocess.Popen(command + [address], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:                 # Windows' programs turned off in WSL
            pass
    import webbrowser
    webbrowser.open(address)


def main():
    parser = argparse.ArgumentParser(
        description="Show the web pages in a folder in a browser on this computer, "
                    "with captions and a slider that works for their videos.")
    parser.add_argument("folder", nargs="?", default=".",
                        help="the folder (the one this is run in, unless one is named)")
    parser.add_argument("--port", type=int,
                        help="the port to answer at (the first free one from "
                             f"{FIRST_PORT}, unless one is named)")
    parser.add_argument("--localhost", action="store_true",
                        help="answer at http://localhost, not at a new name, for a browser "
                             "that can't find one; a page's scripts can then reach what "
                             "other programs on this computer keep there")
    parser.add_argument("--open", action="store_true",
                        help="open the list of pages in your browser (under WSL, Windows' own)")
    args = parser.parse_args()
    folder = os.path.realpath(args.folder)
    if not os.path.isdir(folder):
        parser.error(f"{shown(args.folder)} isn't a folder")
    if args.port is not None and not 0 <= args.port <= 65535:
        parser.error("a port is a number up to 65535")
    names = ("localhost", "127.0.0.1") if args.localhost \
        else (f"pages-{secrets.token_hex(4)}.localhost",)
    with server(folder, names, args.port) as serving:
        address = f"http://{names[0]}:{serving.server_address[1]}/"
        print(f"The pages in {shown(folder)}: {address}")
        if not args.localhost:
            print("If your browser can't find that address, use --localhost.")
        print("Ctrl-C stops this.", flush=True)
        if args.open:
            threading.Thread(target=open_browser, args=(address,), daemon=True).start()
        try:
            serving.serve_forever()
        except KeyboardInterrupt:
            print()


if __name__ == "__main__":
    main()

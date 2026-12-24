"""
addresses.py -- urllib's urlsplit, urldefrag, and urljoin, for an address a
stranger wrote.

urllib raises ValueError for an address it can't split: one whose host
opens a bracket it doesn't close (http://[), or holds what isn't an IPv6
address in one. A page can link to such an address, and a web archive or a
cartridge can name a file by one, and a reader that split it stopped there
(measured, 2026-12-23, dummy files). These give it back as an address with
no host: nothing in a book is found at it, a link to it stays as it was
written, and the rest of the file is read.

A program that has to know whether an address is one, before it fetches it
or keeps it as a setting, asks urllib's own and catches the error.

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

import re
import urllib.parse

SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):(.*)", re.S)


def urlsplit(url):
    """urllib's, or, where it can't split url, a scheme if there is one
    and the rest as the path, fragment and query with it."""
    try:
        return urllib.parse.urlsplit(url)
    except ValueError:
        found = SCHEME.match(url)
        scheme, path = found.groups() if found else ("", url)
        return urllib.parse.SplitResult(scheme.lower(), "", path, "", "")


def urldefrag(url):
    """urllib's, or, where it can't split url, what's before its first #
    and what's after."""
    try:
        return urllib.parse.urldefrag(url)
    except ValueError:
        plain, _, fragment = url.partition("#")
        return urllib.parse.DefragResult(plain, fragment)


def urljoin(base, url):
    """urllib's, or url as it is where either can't be split."""
    try:
        return urllib.parse.urljoin(base, url)
    except ValueError:
        return url

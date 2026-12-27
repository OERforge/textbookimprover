"""What a suite's skip adds where Playwright's Chromium doesn't start: where
Playwright looked for it, when a variable says so. And why a suite doesn't
start one a run wouldn't (left).

Playwright keeps its browsers in ms-playwright/ under ~/.cache, or under
XDG_CACHE_HOME where that's set, or in the folder PLAYWRIGHT_BROWSERS_PATH
names, which comes first (read in Playwright 1.63's driver, 2026-12-24:
computeDefaultCacheDirectory and registryDirectory). A Chromium installed
with neither set isn't found once one is, by a suite run from a shell that
sets it, and the skip then read as if nothing were installed.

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

import os
import sys


def closed():
    """What a suite starts Playwright inside, with sync_playwright() or
    async_playwright() in the same statement or under it: the umask has
    others' leave to write taken away while it's open, so the file
    Playwright's driver writes beside a browser it starts for the first
    time doesn't open the browsers' folder to a group
    (playwrightenv.kept_closed)."""
    import playwrightenv
    return playwrightenv.kept_closed()


def left():
    """Why a suite doesn't start Playwright's Chromium, or None: a run
    wouldn't either, someone else being able to change it
    (lib/sandbox.py's browsers_left), so a check that waits on a run's
    browser would fail, and one that starts the browser itself would
    start what a run won't."""
    lib = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import playwrightenv
    import sandbox
    why = sandbox.browsers_left()
    return (f"Playwright's Chromium isn't started: {why}.{playwrightenv.closing(why)} "
            f"{playwrightenv.ALL_THE_SAME}") if why else None


def looked_in(environ=None):
    """A sentence for the skip's line naming the variable that decides
    where Playwright looks, and its value, or "" where neither is set."""
    environ = os.environ if environ is None else environ
    named = environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if named:
        return (f" PLAYWRIGHT_BROWSERS_PATH is set, to {named}, and Playwright looks for its "
                "browsers there alone: one installed without it set isn't found.")
    under = environ.get("XDG_CACHE_HOME")
    if under:
        return (f" XDG_CACHE_HOME is set, to {under}, so Playwright looks for its browsers in "
                "ms-playwright/ under it and not under ~/.cache: one installed without it set "
                "isn't found.")
    return ""

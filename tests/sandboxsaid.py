"""What an unpacker run by hand says of its own sandbox, taken out of what
it wrote to standard error, for the suites that read that as a whole.

An unpacker reads what it's given in a sandbox (unpacking.confined), and
by hand it says so first: one line where the sandbox is bubblewrap, a
warning where it's Landlock, which is weaker, and a warning where it was
told to go without one. A check of what an unpacker says of a package it
can't read ("one line, and nothing is written") is of the lines after
that one, on a machine with either sandbox:

    done = sandboxsaid.without(subprocess.run([...], capture_output=True, text=True))

Copyright (C) 2026 Robert Szarka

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

# The three lines, each whole: unpacking.confined's own words.
OWN = re.compile(
    r"^(?:Unpacking in a sandbox \(bubblewrap\): [^\n]*"
    r"|WARNING: [^\n]*, so this unpacking is sandboxed with Landlock [^\n]*"
    r"|WARNING: --no-sandbox: this unpacking isn't sandboxed[^\n]*)\n?", re.M)


def text(said):
    """said, an unpacker's standard error, without its sandbox's line."""
    return OWN.sub("", said)


def without(done):
    """done, a finished unpacker (subprocess.run's, its output captured as
    text), its standard error without its sandbox's line."""
    done.stderr = text(done.stderr)
    return done

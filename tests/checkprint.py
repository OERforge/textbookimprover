"""
checkprint.py -- print() for the suites, a message's later lines under
its first.

A suite's output is read a line at a time, by run-all.sh and by
progress.py: a check's own line begins with ok, skip, FAIL, or ERROR, at
most two spaces in, and a line at the margin is a case's heading. But a
check that fails says what it got, which can be what a program said, in
many lines. Printed as they come, those at the margin were taken for
headings and left out of what a person sees, the line that names the
cause among them, and one that begins with ERROR was counted as a failed
check of its own. So each suite's print is this one:

    from checkprint import print  # noqa: A004,E402

Every line of what's printed at once, after the first that isn't empty,
is set eight spaces in.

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

import builtins
import re

UNDER = " " * 8


def under(text):
    """text with every line after its first set under it, a line break it
    begins with left as it is, as before a heading, and an empty line
    left empty."""
    body = text.lstrip("\n")
    return text[:len(text) - len(body)] + re.sub(r"\n(?=[^\n])", "\n" + UNDER, body)


def print(*values, sep=" ", **rest):  # noqa: A001
    text = (" " if sep is None else sep).join(map(str, values))
    builtins.print(under(text), **rest)

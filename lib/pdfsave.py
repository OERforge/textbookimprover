"""
pdfsave.py -- a PDF written with an ID made from what it holds.

A PDF's trailer has an ID of two halves, which pikepdf makes from the time
and the file's name unless it's asked otherwise, so a PDF built twice from
the same sources was two files. Its deterministic_id makes the ID from the
content; a PDF that has an ID already keeps its first half. pikepdf 5.0.1,
Ubuntu 22.04's, has no such option, nor has 5.6.1 (6.2.9 has), and each
program that writes a PDF stopped there with a TypeError (measured,
2026-12-23). With such a pikepdf, the same is done here: the PDF is written with qpdf's fixed ID, which is meant
for tests and is the same in every file, and that ID is overwritten with
one made from the bytes.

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
import inspect
import io

# What qpdf writes for the halves of an ID it's asked to fix (static_id),
# in hexadecimal: the digits of pi.
FIXED = b"31415926535897932384626433832795"


def _takes_deterministic(pdf):
    """Whether this pikepdf's save has deterministic_id."""
    try:
        return "deterministic_id" in inspect.signature(pdf.save).parameters
    except (TypeError, ValueError):     # written in C, with no signature to read
        return False


def _identified(data):
    """data, a PDF written with the fixed ID, with one made from its bytes
    in place of each half of its trailer's that's fixed, as long as it was,
    so no offset in the file moves."""
    at = data.rfind(b"/ID ")
    if at < 0:
        return data
    trailer = data[at:at + 200]
    made = hashlib.sha256(data).hexdigest()[:len(FIXED)].encode("ascii")
    return data[:at] + trailer.replace(FIXED, made) + data[at + 200:]


def save(pdf, out, **options):
    """Write pdf, pikepdf's, to out, a path or an open binary file, with an
    ID made from its content; options are pikepdf's own for save."""
    if _takes_deterministic(pdf):
        pdf.save(out, deterministic_id=True, **options)
        return
    whole = io.BytesIO()
    pdf.save(whole, static_id=True, **options)
    data = _identified(whole.getvalue())
    if hasattr(out, "write"):
        out.write(data)
    else:
        with open(out, "wb") as fh:
            fh.write(data)

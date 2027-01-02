"""
book -- what the review window reads of a book's own EPUB: its pictures. And
what the plug-in says of a book, in words. Nothing here is Calibre's or Qt's.

Copyright 2026 Robert Szarka. This program is free software, under version 3
or any later version of the GNU General Public License: see __init__.py.
"""

import base64
import posixpath
import re
import zipfile
from collections import Counter

LARGEST_PICTURE = 64 * 2 ** 20
DECORATIVE = "[decorative]"
CALLED = {"video": "video", "audio": "sound"}      # what's asked about as a picture is, and isn't one
HEADERS = (("", "Not decided"), ("first-row", "The first row"),
           ("first-column", "The first column"), ("both", "The first row and the first column"),
           ("none", "None: it has no headers"),
           ("layout", "None: it only lines things up on the page"))


class Pictures:
    """The pictures in an EPUB, by the path TextbookImprover gives each, which
    is from the folder that holds the book's package document."""

    def __init__(self, path):
        self.path, self.root = path, ""
        try:
            with zipfile.ZipFile(path) as archive:
                info = archive.getinfo("META-INF/container.xml")
                said = archive.read(info) if info.file_size < 2 ** 20 else b""
            named = re.search(rb"""<(?:\w+:)?rootfile\b[^<>]*?\bfull-path\s*=\s*["']([^"']+)""",
                              said)
            self.root = posixpath.dirname(named.group(1).decode("utf-8")) if named else ""
        except (OSError, KeyError, ValueError, RuntimeError, zipfile.BadZipFile):
            pass

    def shown(self, one):
        """The bytes to show for a picture a person's asked about: what
        TextbookImprover drew of it, or its own."""
        try:
            return base64.b64decode(one.get("drawn") or "", validate=True) or self.data(one["file"])
        except (ValueError, TypeError):
            return self.data(one["file"])

    def data(self, file):
        """A picture's bytes, or None where the EPUB has none of that name
        that can be read."""
        try:
            with zipfile.ZipFile(self.path) as archive:
                info = archive.getinfo(posixpath.normpath(posixpath.join(self.root, file)))
                return archive.read(info) if info.file_size <= LARGEST_PICTURE else None
        except (OSError, KeyError, ValueError, RuntimeError, NotImplementedError, EOFError,
                zipfile.BadZipFile):
            return None
        except Exception as error:          # zlib's own, which has no name of its own here
            if type(error).__module__ == "zlib":
                return None
            raise


def called(one):
    """What a picture a person's asked about is: a picture, a video, or a
    sound."""
    return CALLED.get(one.get("kind"), "picture")


def unseen(one, data):
    """What to say of a picture that isn't shown, where data says whether
    the EPUB holds it."""
    what = called(one)
    if "://" in one["file"]:
        return f"This {what} isn't in the EPUB. It's at {one['file']}"
    if what != "picture":
        return f"Open the book to play this {what}."
    return "This picture can't be shown here. Open the book to see it." if data \
        else "The EPUB has no picture there."


def raster(data):
    """What Qt calls the kind of picture this is, of the four drawn here, or
    None for any other, an SVG above all, whatever its name says: that's a
    stranger's markup, and TextbookImprover draws it in its sandbox and sends
    what it drew."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return next((kind for begins, kind in ((b"\x89PNG\r\n\x1a\n", "PNG"), (b"\xff\xd8\xff", "JPG"),
                                           (b"GIF8", "GIF")) if data.startswith(begins)), None)


def counted(n, one, many=None):
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def listed(parts):
    """Parts of a sentence, joined as one lists them."""
    return parts[0] if len(parts) == 1 else " and ".join(parts) if len(parts) == 2 \
        else ", ".join(parts[:-1]) + f", and {parts[-1]}"


def left(asked):
    """What's left to decide, in words, or ""; a cover called by the book's
    title aside, since that will do."""
    count = Counter({one: (asked.get("more") or {}).get(one + "s", 0)
                     for one in ("picture", "video", "sound", "table", "link")})
    for one in asked.get("pictures") or ():
        count[called(one)] += not one.get("cover")
    for one in ("table", "link"):
        count[one] += len(asked.get(one + "s") or ())
    parts = [counted(n, one) for one, n in count.items() if n]
    return listed(parts) if parts else ""


def summary(said):
    """What came of a remediation, a sentence or two for a person, from what
    TextbookImprover said of it."""
    sentences = []
    rows = (said.get("changed") or {}).get("rows") or []
    count = Counter(row[1] for row in rows)
    if rows:
        parts = []
        if count["page-changed"]:
            parts.append(f"{counted(count['page-changed'], 'page')} changed")
        if count["metadata"]:
            parts.append(f"{counted(count['metadata'], 'statement')} written in its metadata")
        if parts:
            sentences.append(listed(parts)[:1].upper() + listed(parts)[1:] + ".")
        kept = [row for row in rows if row[1].endswith("-left-as-it-was")]
        if kept:
            sentences.append(f"{counted(len(kept), 'file')} couldn't be changed and "
                             f"{'is' if len(kept) == 1 else 'are'} as before.")
    checked = said.get("checked")
    if checked and checked.get("after") is None:
        sentences.append("The check of the book as it is now didn't finish: the log says why.")
    elif checked:
        before, after = checked.get("before") or [], checked.get("after") or []
        errors = [sum(one.get("severity") == "error" for one in found) for found in (before, after)]
        sentences.append(
            f"A check found {counted(len(before), 'thing')} wrong or doubtful in the book as it "
            f"was ({counted(errors[0], 'error')}), and "
            f"{counted(len(after), 'thing') if after else 'nothing'} in it now"
            + (f" ({counted(errors[1], 'error')})." if after else "."))
    return " ".join(sentences)


def replacing(has_epub, has_original, keep):
    """What Replace the EPUB does to the book in the library, for a person to
    read before choosing it: has_epub and has_original are whether the book
    has an EPUB and an ORIGINAL_EPUB there now, and keep is whether the
    plug-in saves the first as the second."""
    said = ["Nothing in your library has changed yet."]
    if not has_epub:
        said.append("If you choose Replace the EPUB, the plug-in adds the remediated EPUB to this "
                    "book, which has no EPUB in the library now.")
        return " ".join(said)
    said.append("If you choose Replace the EPUB, the remediated EPUB replaces this book's EPUB.")
    if not keep:
        said.append("The old EPUB isn't kept in the library, because that's turned off in the "
                    "plug-in's settings.")
    elif has_original:
        said.append("The old EPUB isn't kept in the library, because this book already has an "
                    "ORIGINAL_EPUB, which doesn't change.")
    else:
        said.append("Calibre keeps the old EPUB in the same book, as the format ORIGINAL_EPUB.")
    return " ".join(said)


def report(title, said, lines):
    """All of it, as plain text: what changed, what the check finds still,
    and what TextbookImprover's programs said."""
    parts = [title, summary(said)]
    rows = (said.get("changed") or {}).get("rows") or []
    if rows:
        parts.append("What changed\n" + "\n".join(
            f"  {where}: {detail or what.replace('-', ' ')}"
            if what in ("page-changed", "metadata") else
            f"  {where}: {what.replace('-', ' ')}" + (f": {detail}" if detail else "")
            for where, what, detail in rows))
    checked = said.get("checked") or {}
    for name, heading in (("after", "What the check finds in it now"),
                          ("before", "What the check found in it as it was")):
        if checked.get(name):
            parts.append(heading + "\n" + "\n".join(
                f"  {one.get('severity')}: {one.get('where')}: {one.get('check')}: "
                f"{one.get('detail')}" for one in checked[name]))
    project = (said.get("done") or {}).get("project")
    if project:
        parts.append(f"The book's project, with every answer given so far, is {project}")
    if lines:
        parts.append("What TextbookImprover's programs said\n" + "\n".join(
            "  " + line for line in lines))
    return "\n\n".join(part for part in parts if part)

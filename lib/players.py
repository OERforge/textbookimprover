"""A video or a sound in a page Pandoc has read, for the programs that
copy its files, count it, and build a book with it.

bin/players.lua says how a page has one: an Image, as Pandoc's Markdown
reader makes of ![A dot crosses the screen.](clip.mp4), or, with captions
or another file of the same video, a Span of class player that holds the
Image and a Link to each. What's here reads the same shapes from Pandoc's
JSON:

    kind(node)             "video", "audio", or None for a picture
    files(node)            what the node names beside its own file
    each(blocks, target)   [(node, whether it has captions)]
    held(blocks, target)   {"video": 2, "audio": 0, "captioned": 1}
    not_played(blocks, target)   what a PDF has in place of each, or None
    name_of(address)       the name of the file an address names
    on_video_site(address) whether it's a video of YouTube's or Vimeo's
    labels(settings)       bin/players.lua's words before a description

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
import re
from urllib.parse import unquote

from bookcontents import passage_wants

# Each extension's kind, as bin/players.lua's KINDS has it: the media
# lib/filekinds.py knows, but captions.
KINDS = {".mp4": "video", ".m4v": "video", ".mov": "video", ".webm": "video",
         ".mkv": "video", ".ogv": "video",
         ".mp3": "audio", ".m4a": "audio", ".ogg": "audio", ".oga": "audio",
         ".opus": "audio", ".wav": "audio", ".flac": "audio"}
DATA = re.compile(r"\s*data:(video|audio)/", re.I)
REMOTE = re.compile(r"\s*(?:https?:|//)", re.I)
# How a WebVTT file begins, which is what a <track> and PowerPoint play: a
# file of another kind (SubRip's .srt) shows no captions.
WEBVTT = re.compile(rb"(?:\xef\xbb\xbf)?WEBVTT(?:[ \t\r\n]|\Z)")
# What beside the Image a player's Span holds: other files, and captions.
BESIDE = {"source", "track"}
# A video on one of the two sites whose player a page is given in a frame,
# by the address PowerPoint keeps for an online video: the site's own id
# for it, and Vimeo's key to an unlisted one.
YOUTUBE = re.compile(r"(?:https?:)?//(?:www\.|m\.)?(?:(youtube(?:-nocookie)?)\.com/"
                     r"(?:embed/|v/|shorts/|watch\?(?:[^#\s]*&)?v=)|youtu\.be/)"
                     r"([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", re.I | re.A)
VIMEO = re.compile(r"(?:https?:)?//(?:www\.)?(?:player\.vimeo\.com/video|vimeo\.com)/"
                   r"([0-9]{1,12})(?![0-9])(?:/([0-9a-f]{6,20})(?![0-9a-f]))?", re.I | re.A)
# What may follow it in the address: more of its query or a fragment, in
# the characters an address is written in, and nothing more of its path,
# which could lead to another page of the site's (../).
AFTER_VIDEO = re.compile(r"(?:[?&#][!-\[\]-~]*)?")


def kind(node):
    """What an AST's Image is: "video", "audio", or None for a picture."""
    try:
        attributes, address = node["c"][0][2], node["c"][2][0]
        said = next((value for key, value in attributes if key == "player"), None)
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if said in ("video", "audio"):
        return said
    data = DATA.match(address)
    if data:
        return data.group(1).lower()
    return KINDS.get(os.path.splitext(re.split(r"[?#]", address, maxsplit=1)[0])[1].lower())


def beside(node):
    """The Links in a Span of class player."""
    try:
        if node.get("t") == "Span" and "player" in node["c"][0][1]:
            return [inline for inline in node["c"][1]
                    if inline.get("t") == "Link" and BESIDE & set(inline["c"][0][1])]
    except (AttributeError, KeyError, IndexError, TypeError):
        pass
    return []


def files(node):
    """What an AST's node names for a video or a sound beside its own file:
    an Image's poster, and the target of each Link in a player. Each is
    copied, and has to be there, as a picture does, which a link's file
    doesn't."""
    try:
        if node.get("t") == "Image":
            return [value for key, value in node["c"][0][2] if key == "poster"]
        return [link["c"][2][0] for link in beside(node)]
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        return []


def webvtt(path):
    """Whether the file at path begins as a WebVTT file does."""
    with open(path, "rb") as fh:
        return bool(WEBVTT.match(fh.read(10)))


def name_of(address):
    """The name of the file an address names, for a person."""
    if address.lstrip()[:5].lower() == "data:":
        return "data:"
    return unquote(re.split(r"[?#]", address, maxsplit=1)[0].rstrip("/").rsplit("/", 1)[-1])


def on_video_site(address):
    """Whether an address is a video's on YouTube or Vimeo, at https:, and
    nothing else of the site's: one a PowerPoint deck may name as its video
    under --active-content refuse and strip (lib/activecontent.py's
    ONLINE_VIDEOS)."""
    if not address[:8].lower() == "https://":
        return False
    found = YOUTUBE.match(address) or VIMEO.match(address)
    return bool(found and AFTER_VIDEO.fullmatch(address, found.end()))


def captions(link):
    """Whether a Link in a player is its captions: a track, of the kind
    captions, which is what bin/players.lua writes for one that names none
    (an HTML <track> with none, which is subtitles, says so there)."""
    _, classes, attributes = link["c"][0]
    return "track" in classes and next(
        (value for key, value in attributes if key == "kind"), "captions") == "captions"


def each(blocks, target, plays=None):
    """[(Image, whether it has captions)] of every video and sound in a
    page for the target, in order: not one in a passage the target leaves
    out (its targets attribute). plays(address), where given, says whether
    the target can play the captions in the file an address names, and
    ones it can't aren't counted."""
    found, waiting = [], [(blocks, False)]
    while waiting:
        node, captioned = waiting.pop()
        if isinstance(node, list):
            waiting += [(value, captioned) for value in reversed(node)]
        elif isinstance(node, dict):
            content = node.get("c")
            if node.get("t") == "Image" and kind(node):
                found.append((node, captioned))
                continue
            if node.get("t") in ("Div", "Span"):
                spec = next((value for key, value in content[0][2] if key == "targets"), None)
                if spec is not None and not passage_wants(spec, target):
                    continue
                captioned = any(captions(link) and (plays is None or plays(link["c"][2][0]))
                                for link in beside(node))
            waiting += [(value, captioned) for value in node.values()]
    return found


def held(blocks, target, plays=None):
    """How many videos and sounds a target that holds its own files (an
    EPUB) plays, and how many of them have captions it can play (plays, as
    each takes it): not one on another server, which it links to."""
    found = {"video": 0, "audio": 0, "captioned": 0}
    for node, captioned in each(blocks, target, plays):
        if not REMOTE.match(node["c"][2][0]):
            found[kind(node)] += 1
            found["captioned"] += captioned
    return found


def labels(settings):
    """The environment bin/players.lua reads the word before a video's and
    a sound's description from, where a target plays neither: a target's
    settings' media.video_label and media.audio_label."""
    return {"MEDIA_VIDEO_LABEL": str(settings["media.video_label"] or ""),
            "MEDIA_AUDIO_LABEL": str(settings["media.audio_label"] or "")}


def not_played(blocks, target):
    """A warning of what a target whose files can't play a video or a sound
    (a PDF, LaTeX) has in place of each, or None where the book has none. A
    Word file's and an EPUB's are in fidelity.csv, and pptxmedia.py says
    which a PowerPoint file doesn't have."""
    names = [name_of(node["c"][2][0]) for node, _captioned in each(blocks, target)]
    if not names:
        return None
    names = list(dict.fromkeys(names))
    return (f"WARNING: the {target} target can't play a video or a sound: each is its "
            "description there, its title or its file's name where it has none, or a link where "
            "it's on another server: " + ", ".join(names[:5])
            + (f", and {len(names) - 5} more" if len(names) > 5 else "") + ".")

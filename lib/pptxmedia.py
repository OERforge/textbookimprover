"""
pptxmedia.py -- a deck's videos and sounds put in its PowerPoint file, with
their captions.

Pandoc's PowerPoint writer makes a picture of an image and knows no video.
So a video goes through it as a picture, the one shown before it plays,
and is put behind that picture in the file the writer wrote:

- mark() finds each one a page has (players.py) that PowerPoint can play,
  and gives its Image in the deck's JSON a picture to stand for it: its
  poster, or one drawn here (still), a play sign for a video, in the
  video's proportions, and a loudspeaker for a sound;
- bin/target-blocks.lua puts that picture in the Image's place, and
  bin/deck-pptx.lua lays it out as any picture, the video's description
  its alt text, a figure's caption under it, and records which of its
  pictures is which medium. One it can't make a picture of, in a line of
  text, a list, or a table, is its description, as in a PDF;
- as_medium() and timed() make the picture the medium, as PowerPoint
  writes one: p:pic with a:videoFile or a:audioFile and p14:media, each
  naming the file, embedded in the package, and a node in the slide's
  timing that plays it when it's clicked, never by itself.

PowerPoint plays the kinds in PLAYED, by Microsoft's lists for Windows and
for the Mac: an MP4 (H.264 and AAC, it recommends) on both, a WebM on
Windows alone, and an Ogg on neither. So where a player names more than
one file the first that isn't a WebM is taken, and a WebM where there's no
other. Captions are a WebVTT file in the package,
which PowerPoint's own Insert Captions puts there: a Track part, listed in
p14:media's p173:tracksInfo ([MS-PPTX] 2.1.3 and 2.13.3.1), each with the
name and the language its track has on the page.

A video's size and length are read from its MP4 (movie), in the few boxes
that say them, whatever else the file holds.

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

import html
import math
import os
import re
import secrets
import struct
import uuid
import zlib
from urllib.parse import unquote

import downsample
import players
import texreads
from bookcontents import passage_wants

# What PowerPoint plays, of the kinds a page can have (players.KINDS): each
# extension's part's extension and type. An .m4v is an .mp4 by another name.
PLAYED = {".mp4": ("mp4", "video/mp4"), ".m4v": ("mp4", "video/mp4"),
          ".mov": ("mov", "video/quicktime"), ".webm": ("webm", "video/webm"),
          ".mp3": ("mp3", "audio/mpeg"),
          ".m4a": ("m4a", "audio/mp4"), ".wav": ("wav", "audio/wav")}
# The environment's word for the names of the attributes that tell the
# filters of a medium (mark, bin/players.lua's marked).
KEY = "DECK_MEDIA_KEY"
TYPES = {
    "media": "http://schemas.microsoft.com/office/2007/relationships/media",
    "video": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/video",
    "audio": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/audio",
    "track": "http://schemas.microsoft.com/office/2017/04/relationships/track"}
# A sound's picture, in EMU each way: an inch.
SOUND_SIZE = 914400
CAPTIONED = ("captions", "subtitles")
# Why one isn't in the file, in the words of the run's warning.
REMOTE, KIND, INLINE, LARGE = "on another server", "of a kind PowerPoint doesn't play", \
    "in a line of text, a list, or a table", "larger than a gigabyte"
LINKED, IN_NOTES = "in a link, which a click on it follows", "in the speaker notes"
# The largest file put in one: a zip without the longer sizes PowerPoint
# would have to read holds no more than two gigabytes in a part.
LARGEST = 1 << 30


class Medium:
    """A video or a sound of a deck's: its kind, its file's path and part
    in the package, its captions [(label, language, path)], its size and
    length where its file says them, and what the page says of how it's
    played."""

    def __init__(self, name, path, kind):
        self.name, self.path, self.kind = name, path, kind
        self.extension, self.type = PLAYED[os.path.splitext(path)[1].lower()]
        self.tracks, self.size, self.seconds = [], None, None
        self.start = self.end = None
        self.loop = self.muted = False
        self.poster_size = None


# ---------------------------------------------------------------------
# A video's size and length, from its file
# ---------------------------------------------------------------------

def _boxes(fh, start, end, most=4096):
    """(type, where what it holds starts, where it ends) of each box in an
    MP4 from start to end, or of the first most of them."""
    for _ in range(most):
        if start + 8 > end:
            return
        fh.seek(start)
        head = fh.read(16)
        if len(head) < 8:
            return
        size, kind, holds = int.from_bytes(head[:4], "big"), head[4:8], 8
        if size == 1 and len(head) == 16:
            size, holds = int.from_bytes(head[8:], "big"), 16
        elif size == 0:
            size = end - start
        if size < holds or start + size > end:
            return
        yield kind, start + holds, start + size
        start += size


def movie(path):
    """((width, height), seconds) of an MP4 or a QuickTime file as it's
    shown, either None where the file doesn't say: the largest of its
    tracks' sizes, a quarter turn taken into account (a phone's video held
    upright is stored on its side), and the movie header's length."""
    size, seconds = None, None
    try:
        with open(path, "rb") as fh:
            end = os.fstat(fh.fileno()).st_size
            for kind, start, stop in _boxes(fh, 0, end):
                if kind != b"moov":
                    continue
                for inner, at, to in _boxes(fh, start, stop):
                    fh.seek(at)
                    if inner == b"mvhd":
                        data = fh.read(min(to - at, 32))
                        scale, length = struct.unpack(
                            ">IQ" if data[0] == 1 else ">II",
                            data[20:32] if data[0] == 1 else data[12:20])
                        if scale and length not in (0, 2 ** 32 - 1, 2 ** 64 - 1):
                            seconds = length / scale
                    elif inner == b"trak":
                        for each, first, last in _boxes(fh, at, to):
                            if each != b"tkhd":
                                continue
                            fh.seek(first)
                            data = fh.read(min(last - first, 96))
                            matrix = 52 if data[0] == 1 else 40
                            a, b = struct.unpack(">ii", data[matrix:matrix + 8])
                            width, height = (n / 65536 for n in struct.unpack(
                                ">II", data[matrix + 36:matrix + 44]))
                            if a == 0 and b != 0:
                                width, height = height, width
                            if width >= 1 and height >= 1 and (
                                    size is None or width * height > size[0] * size[1]):
                                size = (width, height)
                break
    except (OSError, struct.error, IndexError):
        pass
    return size, seconds


def clock(text):
    """Seconds, of a time as an address has it: 10, 10.5, 1:10, 0:01:10."""
    parts = re.fullmatch(r"(?:(?:([0-9]{1,4}):)?([0-9]{1,4}):)?([0-9]{1,6}(?:\.[0-9]{1,6})?)",
                         text, re.ASCII)
    if not parts:
        return None
    return int(parts[1] or 0) * 3600 + int(parts[2] or 0) * 60 + float(parts[3])


# ---------------------------------------------------------------------
# The picture for one with none of its own
# ---------------------------------------------------------------------

# Shapes in a square a hundred units each way, their points in order.
PLAY = [[(33, 22), (33, 78), (80, 50)]]


def _arc(radius, width, turn=50):
    """A band around (52, 50) from turn degrees above level to turn below."""
    def point(r, degrees):
        return (52 + r * math.cos(math.radians(degrees)),
                50 + r * math.sin(math.radians(degrees)))
    steps = [turn * (n / 12 - 1) for n in range(25)]
    return [point(radius, d) for d in steps] + [point(radius + width, d) for d in reversed(steps)]


SPEAKER = [[(14, 38), (28, 38), (48, 20), (48, 80), (28, 62), (14, 62)],
           _arc(8, 5), _arc(20, 5), _arc(32, 5)]
GROUND, SHAPE = 0x2B, 0xFF


def _covered(shapes, y, width, scale, left, top):
    """How much of each pixel in a row, 0 to 1, the shapes cover: four
    lines across the row, each with its crossings' own ends."""
    row = [0.0] * width
    for line in range(4):
        at = (y + (line + 0.5) / 4 - top) / scale
        for points in shapes:
            crossings = sorted(
                x1 + (at - y1) * (x2 - x1) / (y2 - y1)
                for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1])
                if (y1 <= at) != (y2 <= at))
            for start, end in zip(crossings[::2], crossings[1::2]):
                start = max(0.0, min(width, left + start * scale))
                end = max(0.0, min(width, left + end * scale))
                first, last = int(start), min(int(end), width - 1)
                for x in range(first, last + 1):
                    row[x] += max(0.0, min(end, x + 1) - max(start, x)) / 4
    return row


def still(kind, size, out):
    """A picture for a video or a sound with none, a PNG of grays at out:
    a play sign on a dark ground in the video's proportions, or a
    loudspeaker on a dark square."""
    if kind == "audio":
        width, height, shapes, span = 192, 192, SPEAKER, 0.9
    else:
        across, down = size or (16, 9)
        ratio = min(max(across / down, 0.2), 5)
        width, height = (960, round(960 / ratio)) if ratio >= 1 else (round(960 * ratio), 960)
        shapes, span = PLAY, 0.34
    scale = min(width, height) * span / 100
    left, top = width / 2 - 50 * scale, height / 2 - 50 * scale
    ground, rows = bytes([GROUND]) * width, []
    for y in range(height):
        if top <= y + 1 and y <= top + 100 * scale:
            row = bytes(round(GROUND + (SHAPE - GROUND) * min(part, 1.0)) for part in
                        _covered(shapes, y, width, scale, left, top))
        else:
            row = ground
        rows.append(b"\0" + row)

    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data \
            + struct.pack(">I", zlib.crc32(name + data))
    with open(out, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n"
                 + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))
    return width, height


# ---------------------------------------------------------------------
# Before the writer: which of a deck's media go in its file
# ---------------------------------------------------------------------

def _text(inlines):
    """A caption track's name, of its link's words, as a page's player has
    it (players.lua, by Pandoc's stringify): the words in a quotation, in
    emphasis, or in code too, a quotation's marks with them. Walked with a
    list of what's left to say, and not by calling itself, since a deck may
    nest its words deeper than Python follows."""
    said, waiting = [], [inlines]
    while waiting:
        node = waiting.pop()
        if isinstance(node, str):
            said.append(node)
            continue
        if isinstance(node, list):
            waiting += reversed(node)
            continue
        kind, content = node.get("t"), node.get("c")
        if kind == "Quoted":
            marks = "\u201c\u201d" if content[0]["t"] == "DoubleQuote" else "\u2018\u2019"
            waiting += [marks[1], content[1], marks[0]]
        elif kind in ("Code", "Math", "Span", "Link", "Image", "Cite"):
            waiting.append(content[1])
        elif kind == "Str" or isinstance(content, list) and kind not in ("RawInline", "Note"):
            waiting.append(content)
        elif kind not in ("RawInline", "Note"):
            said.append(" ")
    return " ".join("".join(said).split())


def _attribute(node, name):
    return next((value for key, value in node["c"][0][2] if key == name), None)


def _found(doc, target):
    """(an Image that's a video or a sound, the Links beside it, None) for
    each in a deck's blocks, in order, or (Image, [], why) for one that
    can't be in the file: in its speaker notes, or in a link, which a click
    on it follows. Not one in a passage the target leaves out."""
    waiting = [doc.get("blocks", [])]
    while waiting:
        node = waiting.pop()
        if isinstance(node, list):
            waiting += reversed(node)
        elif isinstance(node, dict):
            kind, content = node.get("t"), node.get("c")
            if kind == "Link" or kind == "Div" and "notes" in content[0][1]:
                for image, _captioned in players.each(content[1], target):
                    yield image, [], LINKED if kind == "Link" else IN_NOTES
                continue
            spec = _attribute(node, "targets") if kind in ("Div", "Span") else None
            if spec is not None and not passage_wants(spec, target):
                continue
            links = players.beside(node)
            image = next((each for each in content[1] if each.get("t") == "Image"
                          and players.kind(each)), None) if links else None
            if image:
                yield image, links, None
            elif kind == "Image" and players.kind(node):
                yield node, [], None
            else:
                waiting += reversed(list(node.values()))


def mark(doc, target, project, out_dir, to_png):
    """Each video and sound in a deck's JSON that PowerPoint can play given
    a picture to stand for it, in out_dir, for the filters to put in its
    place, by attributes of its Image: that picture, which medium it is
    (video-1, audio-2), and its file's name. Their names end in a word no
    page can know, the environment's KEY, so that no page's own attribute
    is taken for one, and with it a picture of any file. Returns
    ({"video-1": Medium}, [(a file's name, why it isn't in the file)], [a
    problem with a poster or a captions file], the environment's word).
    project is the path module's object; to_png(SVG's address, a folder)
    an SVG poster's PNG or None."""
    media, left, problems, unreadable = {}, [], [], texreads.rule(project)
    word = secrets.token_hex(12)

    def local(address):
        if players.REMOTE.match(address) or re.match(r"\s*[a-z][a-z0-9+.-]*:", address, re.I):
            return None
        path = project.referenced(unquote(re.split(r"[?#]", address, maxsplit=1)[0]))
        return path if os.path.isfile(path) and not unreadable(path) else None

    for image, links, why in list(_found(doc, target)):
        kind, address = players.kind(image), image["c"][2][0]
        if why:
            left.append((players.name_of(address), why))
            continue
        addresses = [address] + [link["c"][2][0] for link in links
                                 if "source" in link["c"][0][1]]
        playable = [(each, local(each)) for each in addresses if os.path.splitext(
            re.split(r"[?#]", each, maxsplit=1)[0])[1].lower() in PLAYED]
        path = min((found for _each, found in playable if found),
                   key=lambda found: found.lower().endswith(".webm"), default=None)
        if path is None:
            left.append((players.name_of(address), REMOTE if all(
                players.REMOTE.match(each) for each in addresses) else KIND))
            continue
        if os.path.getsize(path) > LARGEST:
            left.append((players.name_of(address), LARGE))
            continue
        # A player's title is what it's called where nothing describes it
        # (players.lua), as the name PowerPoint keeps for it is.
        called = " ".join(image["c"][2][1].split())
        medium = Medium(called or os.path.splitext(os.path.basename(path))[0], path, kind)
        if medium.extension in ("mp4", "mov", "m4a"):
            medium.size, medium.seconds = movie(path)
        times = (_attribute(image, "time") or "").split(",")
        medium.start = clock(times[0])
        medium.end = clock(times[1]) if len(times) == 2 else None
        medium.loop, medium.muted = (_attribute(image, name) is not None
                                     for name in ("loop", "muted"))
        for link in links:
            said = dict(link["c"][0][2])
            if "track" not in link["c"][0][1] or said.get("kind", "subtitles") not in CAPTIONED:
                continue
            captions = local(link["c"][2][0])
            name = players.name_of(link["c"][2][0])
            if captions is None:
                problems.append(f"{name}, which isn't a file the book may read")
                continue
            if not players.webvtt(captions):
                problems.append(f"{name}, which isn't WebVTT")
                continue
            language = said.get("srclang") or ""
            if not re.fullmatch(r"[A-Za-z0-9-]+", language):    # as a page's player takes one
                language = ""
            medium.tracks.append((_text(link["c"][1]) or language or name, language, captions))
        key = f"{kind}-{len(media) + 1}"
        shown, poster = None, _attribute(image, "poster") if kind == "video" else None
        if poster:
            shown = local(poster)
            if shown and shown.lower().endswith(".svg"):
                shown = to_png(poster, os.path.join(out_dir, key))
            if shown and not shown.lower().endswith((".png", ".jpg", ".jpeg", ".gif")):
                shown = None
            medium.poster_size = downsample.header_size(shown) if shown else None
            if medium.poster_size is None:
                shown = None
                problems.append(f"{players.name_of(poster)}, a picture PowerPoint doesn't show")
        if not shown:
            shown = os.path.join(out_dir, key + ".png")
            medium.poster_size = still(kind, medium.size, shown)
        image["c"][0][2] += [[f"oer-{what}-{word}", value] for what, value in (
            ("still", shown), ("medium", key), ("name", called or players.name_of(address)))]
        media[key] = medium
    return media, left, problems, word


# ---------------------------------------------------------------------
# After it: the picture made the medium
# ---------------------------------------------------------------------

def _escape(text):
    return html.escape(re.sub(r"[\x00-\x1f\x7f\ufffe\uffff\ud800-\udfff]", " ", text), quote=True)


def _milliseconds(seconds):
    return str(int(round(seconds * 1000)))


def _trimmed(medium):
    """p14:trim, where the page plays a part of it: how much of its start,
    and of its end, isn't played."""
    start = medium.start or 0
    after = medium.seconds - medium.end if medium.end and medium.seconds else 0
    if medium.seconds is not None and start >= medium.seconds or medium.end and medium.end <= start:
        return ""
    said = (f' st="{_milliseconds(start)}"' if start else "") \
        + (f' end="{_milliseconds(after)}"' if after > 0.001 else "")
    return f"<p14:trim{said}/>" if said else ""


def as_medium(piece, medium, media_rid, link_rid, track_rids, part):
    """The writer's picture (p:pic) made the medium, by the ids of the
    slide's relationships to it and to its captions; part, the slide's,
    so that each track's id is its own in the file, and the same each time
    the deck is built."""
    start = piece.index("<p:cNvPr")
    end = piece.index(">", start)
    closed = piece[end - 1] == "/"
    head = re.sub(r'\sname="[^"]*"', "", piece[start:end - (1 if closed else 0)]).rstrip()
    head += f' name="{_escape(medium.name)}">' \
        '<a:hlinkClick r:id="" action="ppaction://media"/>' + ("</p:cNvPr>" if closed else "")
    piece = piece[:start] + head + piece[end + 1:]
    tracks = "".join(
        '<p173:track id="{%s}" label="%s" lang="%s" r:embed="%s"/>' % (
            str(uuid.uuid5(uuid.NAMESPACE_URL, f"{part} {rid} {label}")).upper(),
            _escape(label), _escape(language), rid)
        for (label, language, _path), rid in zip(medium.tracks, track_rids))
    if tracks:
        tracks = ('<p14:extLst><p:ext uri="{3AFAAA56-56D3-431D-BCD4-E75A35582382}">'
                  '<p173:tracksInfo xmlns:p173="http://schemas.microsoft.com/office/powerpoint/'
                  '2017/3/main" displayLoc="media"><p173:trackLst>' + tracks
                  + "</p173:trackLst></p173:tracksInfo></p:ext></p14:extLst>")
    inner = (f'<p:nvPr><a:{medium.kind}File r:link="{link_rid}"/><p:extLst>'
             '<p:ext uri="{DAA4B4D4-6D71-4841-9C94-3DE7FCFB9230}"><p14:media xmlns:p14="http://'
             'schemas.microsoft.com/office/powerpoint/2010/main" r:embed="' + media_rid + '">'
             + _trimmed(medium) + tracks + "</p14:media></p:ext></p:extLst></p:nvPr>")
    return re.sub(r"<p:nvPr\s*/>|<p:nvPr>\s*</p:nvPr>", lambda _m: inner, piece, count=1)


def fitted(place, medium):
    """(a place (x, y, cx, cy) for the medium inside the one its picture
    has, how much of the picture to cut from each side so it isn't
    stretched there, or None): a video in its own proportions, and a sound
    an inch square."""
    x, y, cx, cy = place
    if medium.kind == "audio":
        size = min(SOUND_SIZE, cx, cy)
        return (x + (cx - size) // 2, y + (cy - size) // 2, size, size), None
    if not medium.size or not medium.poster_size or not all(medium.poster_size) or cy <= 0:
        return place, None
    wide, own = medium.size[0] / medium.size[1], medium.poster_size[0] / medium.poster_size[1]
    if abs(wide - own) < 0.01 * own:
        return place, None
    width, height = (cx, round(cx / wide)) if cx / cy < wide else (round(cy * wide), cy)
    cut = (1 - wide / own) / 2 if own > wide else (1 - own / wide) / 2
    share = int(cut * 100000)
    return ((x + (cx - width) // 2, y + (cy - height) // 2, width, height),
            f'<a:srcRect l="{share}" r="{share}"/>' if own > wide
            else f'<a:srcRect t="{share}" b="{share}"/>')


ROOT_LIST = re.compile(r'<p:cTn\b[^<>]*?\snodeType="tmRoot"[^<>]*(?<!/)>\s*<p:childTnLst>')


def timed(xml, played):
    """A slide with a node in its timing for each medium on it ([(link's
    relationship id, Medium)]), as PowerPoint gives one: it waits to be
    clicked. After the lists a slide shows a step at a time, whose nodes
    are there already."""
    nodes, free = "", max((int(n) for n in re.findall(r"<p:cTn\b[^<>]*?\sid=\"(\d{1,9})\"", xml)),
                          default=1) + 1
    for rid, medium in played:
        at = xml.find(f'<a:{medium.kind}File r:link="{rid}"/>')
        shape = re.search(r'<p:cNvPr\b[^<>]*?\sid="(\d+)"', xml[xml.rfind("<p:pic>", 0, at):at]) \
            if at >= 0 else None
        if shape is None:
            continue
        nodes += (f'<p:{medium.kind}><p:cMediaNode vol="80000"'
                  + (' mute="1"' if medium.muted else "") + f'><p:cTn id="{free}"'
                  + (' repeatCount="indefinite"' if medium.loop else "")
                  + ' fill="hold" display="0"><p:stCondLst><p:cond delay="indefinite"/>'
                  f'</p:stCondLst></p:cTn><p:tgtEl><p:spTgt spid="{shape[1]}"/></p:tgtEl>'
                  f"</p:cMediaNode></p:{medium.kind}>")
        free += 1
    if not nodes:
        return xml
    root = ROOT_LIST.search(xml)
    if root is None:
        timing = ('<p:timing><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" '
                  'nodeType="tmRoot"><p:childTnLst>' + nodes
                  + "</p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>")
        at = xml.rfind("<p:extLst", xml.rfind("</p:cSld>"))
        at = at if at >= 0 else xml.rfind("</p:sld>")
        return xml[:at] + timing + xml[at:]
    # The root's list ends last of the timing's lists of nodes.
    at = xml.rfind("</p:childTnLst>")
    return xml[:at] + nodes + xml[at:]


def said_left(target, left):
    """The run's warning of the media a target's PowerPoint files don't
    hold, [(a file's name, why)], or None."""
    left = list(dict.fromkeys(left))
    if not left:
        return None
    return (f"WARNING: {len(left)} video(s) or sound(s) aren't in the {target} target's files, "
            "each its description there, its title or its file's name where it has none, or a link "
            "where it's on another server: " + ", ".join(f"{name} ({why})" for name, why in left[:5])
            + (f", and {len(left) - 5} more" if len(left) > 5 else "")
            + (". PowerPoint plays an .mp4, .m4v, .mov, or .webm video and an .mp3, .m4a, or "
               ".wav sound, which a player can name beside another kind"
               if any(why == KIND for _name, why in left) else "") + ".")

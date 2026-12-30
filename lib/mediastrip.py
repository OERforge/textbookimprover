"""What a video's or a sound's file says about the people who made it,
taken out of the copies TextbookImprover writes (lib/metastrip.py, which
does the same for a picture, a PDF, and an Office file).

A phone's video says where it was made, on which phone, and when; an
action camera's has a track of positions, one for each second; a
recording has the recorder's name, the program it was edited in, and
sometimes the person at the keyboard. At private a file keeps what a
picture does and what a player shows: its title, creators, album,
description, words, chapters, rights, license, and language. What's on
no list goes. bare keeps only what playing it needs. The categories of
keep_metadata (gps, software, timestamps, device) are kept as a
picture's are, and so are Make, Model, Software, and CreateDate by name.

    strip(path, level, keep)     what went, the file changed in place

Read are MP4 and QuickTime (.mp4, .m4v, .m4a, .mov), Matroska and WebM,
MP3, Ogg (Vorbis, Opus, Theora, Speex, and FLAC in one), FLAC, and WAV.

Nothing in a file moves. What goes is written over with zeros where it
was, under the name its format has for unused room (MP4's free, a
WebM's Void, a WAV's JUNK, FLAC's PADDING, ID3's own), so every offset a
file holds still leads where it did, the pictures and the sound are the
same bytes, and a second strip changes nothing. Only what follows a
file's end, and the tags an MP3 has after its sound, are cut off. A
track of positions or of a camera's readings goes with its samples, by
the file's own tables, where those lead to nothing another track has.

The sound's and the pictures' own data isn't read, so what an encoder
wrote into the stream itself (x264's settings, LAME's name) stays, as
does what's seen and heard, and the words of a subtitle track that isn't
a camera's.

Everything is read as untrusted: each size and offset is held to what
holds it, a structure read into memory to METADATA_MOST, a file's pieces
to MOST_PIECES, its tags to MOST_TAGS, and what's to change in it, which
is held until all of it is found, to MOST_CHANGES and HELD_MOST; a tag
that can't be read is taken out whole, and a file whose own structure
can't be is left, and said (Unread).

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

import array
import bisect
import collections
import itertools
import os
import re
import struct
import sys
import zlib

import filekinds
import metastrip

# The most of a file's metadata read into memory at once: a cover picture
# is a few megabytes. Past it a structure goes whole, unread. The most of
# one of an MP4's tables of samples, a day of a sound's, and the most runs
# of samples one is followed through, where a camera's readings are told
# from a video's: a run is about a second.
METADATA_MOST = 64 << 20
TABLE_MOST = 32 << 20
MOST_RUNS = 1 << 20
# The most boxes, elements, or pages read of a file: an Ogg video of 16 GB
# is some four million pages, and a file of nothing but empty ones would
# be read for hours.
MOST_PIECES = 1 << 22
# The most changes made to one file, and the most bytes of them that
# aren't zeros. Each is held until all of them are found, so a small file
# of nothing but short things to take out, or a long one of several long
# tags, was held many times over: measured, 2026-12-29, a WebM of 7.8 MB,
# four million empty elements of no known name, took 631 MB and 35 s, and
# an MP3 of 480 MB, eight tags of 60 MB each, 798 MB. A camera's readings
# are a run a second (MOST_RUNS). Past either a file is left, and said.
MOST_CHANGES = 1 << 20
HELD_MOST = METADATA_MOST
# The most things said to have gone from one file, the rest counted.
MOST_SAID = 60
# How many tags are read of a file's, each held apart while they are, and
# how long a name of one is. A real file has a few dozen.
MOST_TAGS = 1 << 17
MOST_NAME = 1000

# The kinds of file read here, by extension, as lib/filekinds.py's first
# bytes give them, and those a book may hold that aren't. The last four of
# the first are what Pandoc calls an .mp4, an .m4a, an .mp3, and a .3gp in
# an EPUB and an Office file (3.15).
EXTENSIONS = {
    ".mp4": ("mp4", "quicktime"), ".m4v": ("mp4", "quicktime"), ".m4a": ("mp4", "quicktime"),
    ".m4b": ("mp4", "quicktime"), ".mov": ("mp4", "quicktime"), ".qt": ("mp4", "quicktime"),
    ".3gp": ("mp4", "quicktime"), ".3g2": ("mp4", "quicktime"),
    ".webm": ("matroska",), ".mkv": ("matroska",), ".mka": ("matroska",),
    ".mp3": ("mp3",), ".ogg": ("ogg",), ".oga": ("ogg",), ".ogv": ("ogg",), ".opus": ("ogg",),
    ".spx": ("ogg",), ".flac": ("flac",), ".wav": ("wav",),
    ".mpg4": ("mp4", "quicktime"), ".mp4a": ("mp4", "quicktime"), ".mpega": ("mp3",),
    ".3gpp": ("mp4", "quicktime")}
NOT_READ = {".avi": "an AVI file", ".wmv": "a Windows Media file", ".wma": "a Windows Media file",
            ".aif": "an AIFF file", ".aiff": "an AIFF file", ".aac": "an AAC file",
            ".mpg": "an MPEG file", ".mpeg": "an MPEG file"}


class Unread(ValueError):
    """Why a file, or a part of one, can't be read, in a few words."""


# ---- which tags stay ----

# What a tag is: KEPT at private, by the list; PLAY, what playing the file
# needs, kept at bare too; a category of keep_metadata's, with the field's
# own name after it where that's one it may give; or GONE.
KEPT, PLAY, GONE = "kept", "play", ""
GPS, MAKE, MODEL, DEVICE = "gps", "device:make", "device:model", "device"
SOFTWARE, DATE = "software:software", "timestamps:createdate"
WORDS_FOR = {"gps": " (location)", "device": " (device)", "software": " (software)",
             "timestamps": " (date)"}

# Tags written as words: a WebM's, Ogg's, FLAC's, QuickTime's, and a tag
# of an MP3's or an MP4's own naming, compared without case, spaces, or
# punctuation, and without the maker's prefix (plain).
NAMED = {}
for _what, _names in (
        (KEPT, "title subtitle artist albumartist albumartists artists performer performers "
               "composer composers author authors writer writtenby lyricist conductor director "
               "producer narrator narratedby creator leadperformer originalartist remixer "
               "arranger editor ensemble album series show season episode part partnumber "
               "totalparts description shortdescription longdescription synopsis summary abstract "
               "subject keywords lyrics unsyncedlyrics syncedlyrics copyright copyrightnotice "
               "rights license licence licenseurl licenceurl termsofuse usageterms credit credits "
               "attribution attributionname attributionurl genre contenttype track tracknumber "
               "tracktotal totaltracks disc discnumber disctotal totaldiscs language chapters"),
        (PLAY, "alphamode stereomode duration bps numberofframes numberofbytes itunsmpb itunnorm "
               "waveformatextensiblechannelmask majorbrand minorversion compatiblebrands"),
        (SOFTWARE, "software encoder encoding encodersettings encodedusing encoderoptions "
                   "encodingtool encodingparams encodingsettings tool writingapp muxingapp "
                   "statisticswritingapp version vendor vendorid handlername creatortool"),
        (DATE, "year originalyear originaldate releasedate recordingdate recordingtime "
               "creationdate creationtime createdate modificationdate modifydate encodedon "
               "taggedon mediacreatetime statisticswritingdateutc time timestamp"),
        (MAKE, "make manufacturer"), (MODEL, "model"),
        (GPS, "xyz coordinates place placeofrecording")):
    NAMED.update(dict.fromkeys(_names.split(), _what))
MAKERS = re.compile(r"^(?:com\.apple\.quicktime\.|com\.android\.|com\.|wm/|xmp[a-z]*:|dc:)")
# What a few names hold, and none on the list does.
ANYWHERE = ((GPS, ("location", "latitude", "longitude", "altitude", "gps")),
            (DEVICE, ("camera", "lens", "device", "serial")))
STARTING = ((PLAY, ("replaygain", "r128")), (DATE, ("date",)))


def plain(name):
    """A tag's name as NAMED has it."""
    return re.sub(r"[^a-z0-9]+", "", MAKERS.sub("", name.strip().lower()))


def named(name):
    """What a tag written as words is."""
    if len(name) > MOST_NAME:
        return GONE
    name = plain(name)
    if name in NAMED:
        return NAMED[name]
    for what, parts in ANYWHERE:
        if any(part in name for part in parts):
            return what
    for what, starts in STARTING:
        if name.startswith(starts):
            return what
    return GONE


def _table(*rows):
    """{a four-letter name: what it is} of (what, "names apart by spaces"),
    a ~ for a space in one."""
    return {name.replace("~", " ").encode("latin-1"): what
            for what, names in rows for name in names.split()}


# What an MP4's user data, and the list iTunes keeps there, hold under
# names of four letters.
MP4_TAGS = _table(
    (KEPT, "©nam titl name tnam ©st3 ©ART aART ©art perf ©prf ©wrt ©com ©aut auth ©dir ©prd ©con "
           "©src ©arg ©nrt ©ard ©cak ©alb albm ©grp ©des desc ldes dscp ©inf sdes ©lyr ©cpy cprt "
           "©gen gnre trkn disk cpil stik rtng hdvd pcst catg keyw tvsh tven tvsn tves tvnn chpl"),
    (PLAY, "tagc kind ludt tsel strk hnti hinf hinv pgap WLOC LOOP SelO AllF ptv~ elng ctry lang"),
    (GPS, "©xyz loci"), (MAKE, "©mak"), (MODEL, "©mod"),
    (SOFTWARE, "©swr ©too ©enc tool vndr"),
    (DATE, "©day yrrc ©ed1 purd"))
# ID3's frames, and in its first version's three letters.
ID3_TAGS = _table(
    (KEPT, "TIT1 TIT2 TIT3 TPE1 TPE2 TPE3 TPE4 TCOM TEXT TOLY TOPE TALB TOAL TCOP WCOP TPRO USER "
           "USLT SYLT TCON TRCK TPOS TLAN TDES TCAT TKWD TSST "
           "TT1 TT2 TT3 TP1 TP2 TP3 TP4 TCM TXT TAL TCR WCP ULT SLT TCO TRK TPA TLA"),
    (PLAY, "TLEN RVA2 RVAD ETCO SYTC MLLT SEEK ASPI TCMP TLE RVA ETC STC MLL"),
    (SOFTWARE, "TSSE TSS"),
    (DATE, "TDRC TDOR TORY TYER TDAT TIME TRDA TDEN TDRL TDTG TYE TDA TIM TRD TOR"))
# RIFF's own list of a WAV's.
WAV_TAGS = _table(
    (KEPT, "INAM IART IPRD ICOP ISBJ IGNR ILNG IPRT ITRK IWRI IMUS ISTR IKEY"),
    (SOFTWARE, "ISFT"), (DATE, "ICRD IDIT IYER"), (GPS, "ILOC"))


class Kept:
    """What the level and keep_metadata keep, asked of what a tag is."""

    def __init__(self, level, keep):
        self.level, self.keep = level, tuple(keep or ())
        self.words = set() if level == "bare" else {str(word).lower() for word in self.keep}

    def __call__(self, what):
        category, _, name = what.partition(":")
        return what == PLAY or self.level != "bare" and what == KEPT \
            or category in self.words or bool(name) and name in self.words


def said_of(form, name, what=GONE):
    """What's said to have gone: its format, its name there, and what it is."""
    if isinstance(name, bytes):
        name = name.decode("latin-1")
    name = name[:MOST_NAME]
    name = "".join(ch if ch.isprintable() else "?" for ch in name).strip()[:80]
    return f"{form} {name}" + WORDS_FOR.get(what.partition(":")[0], "")


# ---- a file, and what's to change in it ----

class File:
    """A file being read, and what's to be written over in it."""

    def __init__(self, fh, end, kept):
        self.fh, self.end, self.kept = fh, end, kept
        self.writes = []            # (where, bytes, how many zeros after them)
        self.cut = None             # the file's new end
        self.said, self.left, self.more, self.pieces, self.tags = [], [], 0, 0, 0
        self.held = 0               # the bytes of writes that aren't zeros at their end

    def read(self, at, count):
        if at < 0 or count < 0 or at + count > self.end:
            raise Unread("it's cut short")
        self.fh.seek(at)
        data = self.fh.read(count)
        if len(data) != count:
            raise Unread("it's cut short")
        return data

    def piece(self):
        self.pieces += 1
        if self.pieces > MOST_PIECES:
            raise Unread(f"it has more than {MOST_PIECES} pieces")

    def tag(self):
        self.tags += 1
        if self.tags > MOST_TAGS:
            raise Unread(f"it has more than {MOST_TAGS} tags")

    def write(self, at, data, zeros=0):
        """data to be written at a place, and zeros after it. The zeros
        at data's own end are counted with those, so what's held is what
        the file keeps there, however much room it had."""
        kept = data.rstrip(b"\0")
        self.held += len(kept)
        if len(self.writes) >= MOST_CHANGES:
            raise Unread(f"it has more than {MOST_CHANGES} things to take out")
        if self.held > HELD_MOST:
            raise Unread("what it keeps of its tags is past what's held at once")
        self.writes.append((at, kept, zeros + len(data) - len(kept)))

    def gone(self, what):
        if what not in self.said:
            if len(self.said) < MOST_SAID:
                self.said.append(what)
            else:
                self.more += 1

    def keeps(self, what, why):
        """Something of the file's that stays, and why."""
        self.left.append(metastrip.Left(what, why))

    def clear(self, at, stop, what):
        """What's from at to stop written over with zeros, and said, where
        it isn't zeros already; whether it was."""
        here = at
        while here < stop:
            data = self.read(here, min(1 << 20, stop - here))
            if data.strip(b"\0"):
                self.write(at, b"", stop - at)
                self.gone(what)
                return True
            here += len(data)
        return False

    def spare(self, at, stop):
        """Room a format marks as unused, which may still hold what a
        program had there."""
        self.clear(at, stop, "what was left in unused room")

    def apply(self):
        """The changes made, in the file."""
        for at, data, zeros in self.writes:
            self.fh.seek(at)
            self.fh.write(data)
            while zeros:
                count = min(zeros, 1 << 20)
                self.fh.write(bytes(count))
                zeros -= count
        if self.cut is not None:
            self.fh.truncate(self.cut)

    def settle(self):
        """The changes in the file's order, none within another."""
        self.writes.sort(key=lambda write: write[0])
        before = 0
        for at, data, zeros in self.writes:
            if at < before:
                raise Unread("parts of it lie over one another")
            before = at + len(data) + zeros
        if before > self.end or self.cut is not None and before > self.cut:
            raise Unread("parts of it lie past its end")

    def xmp(self, at, stop):
        """An XMP packet with only what a picture's keeps (filter_xmp),
        spaces after it to its old length; whether any of it stays."""
        if stop - at > metastrip.XMP_MOST:
            self.gone(metastrip.XMP_LONG)
            return False
        data = self.read(at, stop - at)
        packet, removed = metastrip.filter_xmp(data, self.kept.level, self.kept.keep)
        for what in removed:
            self.gone(what)
        if packet is None or len(packet) > len(data):
            return False
        packet = packet.ljust(len(data))
        if packet != data:
            self.write(at, packet)
        return True


# ---- MP4 and QuickTime ----

Box = collections.namedtuple("Box", "kind at holds stop")
FREE = (b"free", b"skip", b"wide")
# What a movie's file is made of, level by level, and what of it isn't
# looked into; anything else is written over.
TOP_BOXES = {b"ftyp", b"styp", b"moov", b"moof", b"mdat", b"imda", b"mfra", b"sidx", b"ssix",
             b"pdin", b"emsg"}
MOOV_BOXES = {b"mvex", b"iods", b"pssh", b"ctab", b"clip", b"rmra", b"trgr"}
TRAK_BOXES = {b"edts", b"trgr", b"tapt", b"load", b"imap", b"matt", b"clip"}
MDIA_BOXES = {b"elng"}
MINF_BOXES = {b"vmhd", b"smhd", b"hmhd", b"sthd", b"nmhd", b"gmhd"}
# The tracks a player plays, and the ones whose words it shows. Any other
# is a camera's or a program's readings.
PLAYED_TRACKS = {b"vide", b"soun", b"text", b"sbtl", b"subt", b"clcp", b"hint", b"auxv",
                 b"pict", b"sdsm", b"odsm"}
WORD_TRACKS = {b"text", b"sbtl", b"subt"}
XMP_UUID = bytes.fromhex("be7acfcb97a942e89c71999491e3afac")
# How a drone writes its position into a subtitle for each second.
POSITION = re.compile(rb"\bGPS\s*[(:]\s*[-+]?\d|\b(?:latitude|longitude)\s*[:=]\s*[-+]?\d", re.I)

Track = collections.namedtuple("Track", "box number handler parts")


def _boxes_in(data):
    """(kind, where it starts, where what it holds starts, where it ends)
    of each box in data, all of it boxes but for as many as seven bytes."""
    at = 0
    while len(data) - at >= 8:
        size, holds = int.from_bytes(data[at:at + 4], "big"), at + 8
        if size == 1 and len(data) - at >= 16:
            size, holds = int.from_bytes(data[at + 8:at + 16], "big"), at + 16
        elif size == 0:
            size = len(data) - at
        if at + size < holds or at + size > len(data):
            raise Unread("a box longer than what holds it")
        yield data[at + 4:at + 8], at, holds, at + size
        at += size


def _box(kind, body):
    return struct.pack(">I", 8 + len(body)) + kind + body


class Movie:
    """An MP4's or a QuickTime file's changes, found in its boxes."""

    def __init__(self, file):
        self.file, self.kept = file, file.kept
        self.media, self.fragments, self.offsets = [], False, []

    def box(self, at, end):
        self.file.piece()
        head = self.file.read(at, min(16, end - at))
        size, kind, holds = int.from_bytes(head[:4], "big"), head[4:8], at + 8
        if size == 1 and len(head) == 16:
            size, holds = int.from_bytes(head[8:16], "big"), at + 16
        elif size == 0:
            size = end - at
        if len(head) < 8 or at + size < holds or at + size > end:
            raise Unread("a box longer than what holds it")
        return Box(kind, at, holds, at + size)

    def boxes(self, start, end):
        while end - start >= 8:
            box = self.box(start, end)
            yield box
            start = box.stop

    def first(self, holder, kind, skip=0):
        """The first box of a kind in another, or None."""
        return next((box for box in self.boxes(holder.holds + skip, holder.stop)
                     if box.kind == kind), None) if holder else None

    def read(self):
        at, end, movies, over = 0, self.file.end, [], None
        while at < end:
            try:
                box = self.box(at, end)
                if not re.fullmatch(rb"[\xa9\x20-\x7e][\x20-\x7e]{3}", box.kind):
                    raise Unread("a box with no name")
            except Unread:
                # A file cut short in its pictures is played as far as it
                # goes. What follows a whole one is some program's own.
                if end - at >= 8 and self.file.read(at + 4, 4) == b"mdat":
                    self.media.append((at + 8, end))
                    break
                if not movies:
                    raise
                over = at
                break
            if box.kind == b"moov":
                movies.append(box)
            elif box.kind in (b"mdat", b"imda"):
                self.media.append((box.holds, box.stop))
            elif box.kind == b"moof":
                self.fragments = True
            self.other(box, TOP_BOXES)
            at = box.stop
        if not movies:
            raise Unread("there's no movie in it")
        for movie in movies:
            self.movie(movie)
        if over is not None:
            if any(offset >= over for offset in self.offsets):
                raise Unread("its pictures lie past its last box")
            self.file.cut = over
            self.file.gone(f"{end - over} bytes after the file's end")

    def other(self, box, known):
        """A box that's in any level: unused room, tags, an extension of
        someone's own, and one that isn't known there."""
        if box.kind in FREE:
            self.file.spare(box.holds, box.stop)
        elif box.kind in (b"udta", b"meta"):
            self.tags(box)
        elif box.kind == b"uuid":
            self.extension(box)
        elif box.kind not in known:
            self.blank(box, said_of("MP4", box.kind))

    def blank(self, box, what):
        """A box made unused room, its length as it was."""
        self.file.write(box.at + 4, b"free")
        self.file.write(box.holds, b"", box.stop - box.holds)
        self.file.gone(what)

    def extension(self, box):
        if box.stop - box.holds > 16 and self.file.read(box.holds, 16) == XMP_UUID:
            if not self.file.xmp(box.holds + 16, box.stop):
                self.blank(box, "XMP")
            return
        self.blank(box, "MP4 uuid (a program's own data)")

    def dates(self, box):
        """A header's dates made and changed, zeros where they're not said."""
        data = self.file.read(box.holds, min(20, box.stop - box.holds))
        length = 16 if data[:1] == b"\1" else 8
        if data[4:4 + length].strip(b"\0") and not self.kept(DATE):
            self.file.write(box.holds + 4, b"", min(length, len(data) - 4))
            self.file.gone("MP4 dates created and modified (date)")

    # -- tracks --

    def movie(self, movie):
        tracks = []
        for box in self.boxes(movie.holds, movie.stop):
            if box.kind == b"cmov":
                raise Unread("its movie header is compressed")
            if box.kind == b"trak":
                tracks.append(self.track(box))
            elif box.kind == b"mvhd":
                self.dates(box)
            else:
                self.other(box, MOOV_BOXES)
        gone = self.readings(tracks)
        for track in tracks:
            if track.number not in gone:
                self.edit(track, gone)

    def track(self, box):
        """A trak's number, its handler's kind, and the boxes that say
        where its samples are."""
        header, media = self.first(box, b"tkhd"), self.first(box, b"mdia")
        if header is None or media is None:
            raise Unread("a track without a header")
        long = self.file.read(header.holds, 1) == b"\1"
        number = int.from_bytes(self.file.read(header.holds + (20 if long else 12), 4), "big")
        handler = self.first(media, b"hdlr")
        kind = self.file.read(handler.holds + 8, 4) if handler else b"vide"
        table = self.first(self.first(media, b"minf"), b"stbl")
        parts = {each.kind: each for each in self.boxes(table.holds, table.stop)} if table else {}
        track = Track(box, number, kind, parts)
        self.offsets += [max(self.chunks(track), default=0)]
        return track

    def table(self, box, skip):
        """What a table's box holds past its first skip bytes."""
        if box is None:
            raise Unread("a track without a table of its samples")
        if box.stop - box.holds > TABLE_MOST:
            raise Unread("a table of samples past what's read")
        return self.file.read(box.holds, box.stop - box.holds)[skip:]

    @staticmethod
    def numbers(data, count, width="I"):
        """The first count numbers of a table, or as many as there are."""
        found = array.array(width)
        size = found.itemsize
        found.frombytes(data[:min(count, len(data) // size) * size])
        if sys.byteorder == "little":
            found.byteswap()
        return found

    def chunks(self, track):
        """Where each run of a track's samples starts."""
        long = b"co64" in track.parts
        box = track.parts.get(b"co64" if long else b"stco")
        if box is None:
            return array.array("I")
        data = self.table(box, 4)
        return self.numbers(data[4:], int.from_bytes(data[:4], "big"), "Q" if long else "I")

    def samples(self, track, most=None):
        """(start, stop) of each run of a track's samples, or of each of
        its first most samples alone."""
        starts = self.chunks(track)
        if len(starts) > MOST_RUNS:
            raise Unread(f"its samples are in more than {MOST_RUNS} runs")
        if b"stsz" in track.parts:
            data = self.table(track.parts[b"stsz"], 4)
            same, count = struct.unpack(">II", data[:8].ljust(8, b"\0"))
            sizes = None if same else self.numbers(data[8:], count)
        else:
            data = self.table(track.parts.get(b"stz2"), 4)
            width, count = data[3:4], int.from_bytes(data[4:8], "big")
            same, data = 0, data[8:]
            if width == b"\x10":
                sizes = self.numbers(data, count, "H")
            elif width == b"\x08":
                sizes = array.array("B", data[:count])
            else:
                raise Unread("a table of samples of four bits each")
        data = self.table(track.parts.get(b"stsc"), 4)
        runs = self.numbers(data[4:], 3 * int.from_bytes(data[:4], "big"))
        if len(runs) % 3 or not runs and len(starts):
            raise Unread("a table of samples cut short")
        ends = None if sizes is None else array.array("Q", itertools.accumulate(sizes, initial=0))
        given = count if sizes is None else len(sizes)
        found, done = [], 0
        for index in range(0, len(runs), 3):
            begin, each = runs[index] - 1, runs[index + 1]
            stop = runs[index + 3] - 1 if index + 3 < len(runs) else len(starts)
            if begin < 0 or not begin <= stop <= len(starts):
                raise Unread("a table of samples out of order")
            for start in starts[begin:stop]:
                held = min(each, given - done)
                if most is not None:
                    for number in range(done, done + held):
                        size = same if ends is None else ends[number + 1] - ends[number]
                        found.append((start, start + size))
                        start += size
                        if len(found) == most:
                            return found
                elif held:
                    size = same * held if ends is None else ends[done + held] - ends[done]
                    found.append((start, start + size))
                done += held
        return found

    def readings(self, tracks):
        """The numbers of the tracks that hold a camera's or a program's
        readings, each written over with its samples; one whose samples
        can't be told from another's stays, and is said."""
        dropped = {}
        for track in tracks:
            what, said = self.reading(track)
            if said and not self.kept(what):
                dropped[track.number] = (track, said)
        if not dropped:
            return {}
        try:
            if self.fragments:
                raise Unread("it's in a file written in fragments")
            if len({track.number for track in tracks}) != len(tracks):
                raise Unread("two tracks have one number")
            media = sorted(self.media)
            others = sorted(run for track in tracks if track.number not in dropped
                            for run in self.samples(track))
            runs = {number: self.samples(track) for number, (track, _said) in dropped.items()}
            begins, reach = [run[0] for run in media], [run[0] for run in others]
            # How far the runs to each one reach: a long one may hold the
            # next, which would hide it from a look at the nearest alone.
            ends = list(itertools.accumulate((run[1] for run in others), max))
            for start, stop in itertools.chain.from_iterable(runs.values()):
                inside = bisect.bisect_right(begins, start) - 1
                if inside < 0 or stop > media[inside][1]:
                    raise Unread("its samples lie outside the file's media")
                near = bisect.bisect_left(reach, stop) - 1
                if near >= 0 and ends[near] > start:
                    raise Unread("its samples lie over another track's")
        except Unread as why:
            for _track, said in dropped.values():
                self.file.keeps(f"{said} left as it is ({why})",
                                "a track of a camera's readings that can't be taken out")
            return {}
        # Runs one after another, or two the same, are written over once.
        last = None
        for start, stop in sorted(itertools.chain.from_iterable(runs.values())):
            if last and start <= last[1]:
                last[1] = max(last[1], stop)
                continue
            if last:
                self.file.write(last[0], b"", last[1] - last[0])
            last = [start, stop]
        if last:
            self.file.write(last[0], b"", last[1] - last[0])
        for track, said in dropped.values():
            self.blank(track.box, said)
        return dropped

    def reading(self, track):
        """What a track that isn't played is, and what's said of it."""
        if track.handler not in PLAYED_TRACKS:
            if track.handler == b"tmcd":
                return DATE, "MP4 timecode track (date)"
            entries = track.parts.get(b"stsd")
            form = None
            if entries and entries.stop - entries.holds >= 16:
                form = self.file.read(entries.holds + 12, 4)
            return GPS, said_of("MP4 metadata track", form or track.handler) \
                + ", a camera's or a program's readings"
        if track.handler in WORD_TRACKS:
            try:
                words = [self.file.read(start, min(stop - start, 4096))
                         for start, stop in self.samples(track, 3)]
            except Unread:
                return KEPT, None
            if words and all(POSITION.search(text) for text in words):
                return GPS, "MP4 subtitle track of the camera's position (location)"
        return KEPT, None

    def edit(self, track, gone):
        """What goes of a track that's played: its dates, tags, and the
        names of the programs that made it."""
        for box in self.boxes(track.box.holds, track.box.stop):
            if box.kind == b"tkhd":
                self.dates(box)
            elif box.kind == b"mdia":
                self.of_media(box, track.handler)
            elif box.kind == b"tref":
                self.references(box, gone)
            else:
                self.other(box, TRAK_BOXES)

    def references(self, box, gone):
        """A track's references to tracks that are gone, taken out."""
        data = self.file.read(box.holds, min(box.stop - box.holds, 1 << 16))
        if not gone or box.stop - box.holds > len(data):
            return
        out = b""
        for kind, at, holds, stop in _boxes_in(data):
            numbers = list(self.numbers(data[holds:stop], len(data)))
            if any(number in gone for number in numbers):
                left = [0 if number in gone else number for number in numbers]
                if any(left):
                    out += _box(kind, struct.pack(f">{len(left)}I", *left))
                continue
            out += data[at:stop]
        self.fill(box, out or None, len(data))

    def of_media(self, media, handler):
        for box in self.boxes(media.holds, media.stop):
            if box.kind == b"mdhd":
                self.dates(box)
            elif box.kind == b"hdlr":
                self.program(box)
            elif box.kind != b"minf":
                self.other(box, MDIA_BOXES)
            else:
                for inner in self.boxes(box.holds, box.stop):
                    if inner.kind == b"hdlr":
                        self.program(inner)
                    elif inner.kind == b"dinf":
                        self.sources(inner)
                    elif inner.kind == b"stbl":
                        for table in self.boxes(inner.holds, inner.stop):
                            if table.kind == b"stsd" and handler in (b"vide", b"soun"):
                                self.entries(table, handler)
                            elif table.kind in FREE + (b"udta", b"meta", b"uuid"):
                                self.other(table, ())
                    else:
                        self.other(inner, MINF_BOXES)

    def program(self, box):
        """A handler's name, which is the program's that wrote it, and in
        some says when."""
        if box.stop - box.holds > 24 and not self.kept(SOFTWARE):
            self.file.clear(box.holds + 24, box.stop, "MP4 HandlerDescription (software)")

    def sources(self, box):
        """What a file whose media is in itself still says of another: the
        path of the one it was edited from."""
        listed = self.first(box, b"dref")
        for entry in self.boxes(listed.holds + 8, listed.stop) if listed else ():
            if entry.stop - entry.holds > 4 and self.file.read(entry.holds, 4)[3] & 1:
                self.file.clear(entry.holds + 4, entry.stop, "MP4 path of an earlier file")

    def entries(self, box, handler):
        """The encoder's name and its maker's mark in what describes a
        track's samples."""
        if self.kept(SOFTWARE):
            return
        for entry in self.boxes(box.holds + 8, box.stop):
            if entry.stop - entry.holds >= 28:
                self.file.clear(entry.holds + 12, entry.holds + 16, "MP4 VendorID (software)")
            if handler == b"vide" and entry.stop - entry.holds >= 78:
                self.file.clear(entry.holds + 42, entry.holds + 74,
                                "MP4 CompressorName (software)")

    # -- tags --

    def fill(self, box, new, old):
        """A box given new for what it holds, old bytes long before, and
        unused room after it; or made unused room, for None."""
        if new is None:
            self.file.write(box.at + 4, b"free")
            self.file.write(box.holds, b"", box.stop - box.holds)
            return
        if len(new) == old:
            self.file.write(box.holds, new)
            return
        spare = box.stop - box.at - 8 - len(new)
        if 0 < spare < 8 or spare < 0:
            raise Unread("no room left for what it keeps")
        self.file.write(box.at, _box(box.kind, new)
                        + (struct.pack(">I", spare) + b"free" if spare else b""),
                        max(spare - 8, 0))

    def tags(self, box):
        """A udta or a meta with only what's kept."""
        if box.stop - box.holds > METADATA_MOST:
            self.blank(box, said_of("MP4", box.kind) + " (too long to read, taken out whole)")
            return
        data = self.file.read(box.holds, box.stop - box.holds)
        try:
            new = (self.user_data if box.kind == b"udta" else self.listed)(data)
        except (Unread, struct.error, IndexError):
            self.blank(box, said_of("MP4", box.kind) + " (unreadable, taken out whole)")
            return
        if new != data:
            self.fill(box, new, len(data))

    def user_data(self, data):
        """What a udta holds, with only the tags that are kept: data as it
        was where that's all of them, and None where it's none."""
        out, changed = [], False
        for kind, at, holds, stop in _boxes_in(data):
            self.file.tag()
            body, new = data[holds:stop], None
            if kind in FREE:
                if body.strip(b"\0"):
                    self.file.gone("what was left in unused room")
                    changed = True
                continue
            if kind == b"meta":
                new = self.listed(body)
            elif self.kept(MP4_TAGS.get(kind, GONE)):
                new = body
            elif kind == b"XMP_":
                packet, removed = metastrip.filter_xmp(body, self.kept.level, self.kept.keep)
                for what in removed:
                    self.file.gone(what)
                new = None if packet is None or len(packet) > len(body) \
                    else packet.ljust(len(body))
            else:
                self.file.gone(said_of("MP4", kind, MP4_TAGS.get(kind, GONE)))
            if new is not None:
                out.append(data[at:stop] if new == body else _box(kind, new))
            changed = changed or new != body
        if not changed:
            return data
        return b"".join(out) if out else None

    def listed(self, data):
        """What a meta holds, with only the items of its list that are
        kept, as user_data. QuickTime's has no version before its first
        box, and names its items in a table of keys."""
        head = b"" if data[4:8] == b"hdlr" else data[:4]
        inner = data[len(head):]
        boxes, kinds = [], {}
        for kind, at, holds, stop in _boxes_in(inner):
            self.file.tag()
            if kind not in (b"hdlr", b"keys", b"ilst", b"ctry", b"lang"):
                continue
            if kind in kinds:
                raise Unread("two lists in one")
            kinds[kind] = inner[holds:stop]
            boxes.append((kind, inner[at:stop]))
        form = kinds.get(b"hdlr", b"")[8:12]
        if form not in (b"mdir", b"mdta") or b"ilst" not in kinds:
            self.file.gone(said_of("MP4 meta", form or b"unknown"))
            return None
        names = self.keys(kinds.get(b"keys", b"")) if form == b"mdta" else None
        items, new_names, changed = [], [], False
        for kind, _at, holds, stop in _boxes_in(kinds[b"ilst"]):
            self.file.tag()
            body = kinds[b"ilst"][holds:stop]
            if names is None:
                name, what = self.item(kind, body)
            else:
                number = int.from_bytes(kind, "big")
                if not 1 <= number <= len(names):
                    raise Unread("an item with no name")
                name = names[number - 1][4:].decode("utf-8", "replace")
                what = named(name)
            if not self.kept(what):
                self.file.gone(said_of("MP4", name, what))
                changed = True
                continue
            if names is not None:
                new_names.append(names[number - 1])
                kind = struct.pack(">I", len(new_names))
            items.append(_box(kind, body))
        if not changed:
            return data
        if not items:
            return None
        out = head
        for kind, whole in boxes:
            if kind == b"ilst":
                out += _box(kind, b"".join(items))
            elif kind == b"keys" and names is not None:
                out += _box(kind, struct.pack(">II", 0, len(new_names)) + b"".join(
                    struct.pack(">I", 4 + len(name)) + name for name in new_names))
            else:
                out += whole
        return out

    @staticmethod
    def keys(data):
        """A table of keys' names, each with the four letters before it."""
        count, at, found = int.from_bytes(data[4:8], "big"), 8, []
        while len(found) < count:
            size = int.from_bytes(data[at:at + 4], "big")
            if size < 8 or at + size > len(data):
                raise Unread("a table of names cut short")
            found.append(data[at + 4:at + size])
            if len(found) > MOST_TAGS:
                raise Unread("a table of too many names")
            at += size
        return found

    @staticmethod
    def item(kind, body):
        """An item of iTunes' list: its name, and what it is. One of a
        program's own naming (----) has its name in it."""
        if kind != b"----":
            return kind, MP4_TAGS.get(kind, GONE)
        name = next((body[holds + 4:stop] for inner, _at, holds, stop in _boxes_in(body)
                     if inner == b"name"), b"").decode("utf-8", "replace")
        return name, named(name)


# ---- Matroska and WebM ----

EBML, SEGMENT, VOID, CRC = 0x1A45DFA3, 0x18538067, 0xEC, 0xBF
SEEK_HEAD, INFO, TRACKS, CLUSTER = 0x114D9B74, 0x1549A966, 0x1654AE6B, 0x1F43B675
CUES, CHAPTERS, ATTACHMENTS, TAGS = 0x1C53BB6B, 0x1043A770, 0x1941A469, 0x1254C367
LEVEL_ONE = {SEEK_HEAD, INFO, TRACKS, CLUSTER, CUES, CHAPTERS, ATTACHMENTS, TAGS}
# What of a file's Info says how to play it; what of the rest is a name.
INFO_PLAY = {0x2AD7B1, 0x4489}          # the scale of its times, its length
INFO_NAMES = {0x7BA9: ("Title", KEPT), 0x4461: ("DateUTC", DATE), 0x73A4: ("SegmentUID", GONE),
              0x7384: ("SegmentFilename", GONE), 0x3CB923: ("PrevUID", GONE),
              0x3C83AB: ("PrevFilename", GONE), 0x3EB923: ("NextUID", GONE),
              0x3E83BB: ("NextFilename", GONE), 0x4444: ("SegmentFamily", GONE)}
# Two that a file has to have, so they stay, holding nothing.
INFO_APPS = {0x4D80: "MuxingApp", 0x5741: "WritingApp"}
TRACK, TRACK_KIND = 0xAE, 0x83
TRACK_NAMES = {0x536E: ("track Name", KEPT), 0x258688: ("CodecName", SOFTWARE),
               0x3A9697: ("CodecSettings", SOFTWARE), 0x3B4040: ("CodecInfoURL", SOFTWARE),
               0x26B240: ("CodecDownloadURL", SOFTWARE)}
TAG, SIMPLE_TAG, TAG_NAME = 0x7373, 0x67C8, 0x45A3
ATTACHED, ATTACHED_KIND = 0x61A7, 0x4660
SEEK, SEEK_POSITION = 0x4DBB, 0x53AC
FONT = re.compile(rb"font|truetype|opentype", re.I)

Element = collections.namedtuple("Element", "id at holds stop open")


class Matroska:
    """A Matroska or WebM file's changes, found in its elements."""

    def __init__(self, file):
        self.file, self.kept = file, file.kept
        self.voided = set()

    def element(self, at, end):
        self.file.piece()
        head = self.file.read(at, min(12, end - at))
        first = head[0]
        width = 9 - first.bit_length() if first else 9
        if width > 4 or len(head) <= width:
            raise Unread("an element with no name")
        length = 9 - head[width].bit_length() if head[width] else 9
        if length > 8 or len(head) < width + length:
            raise Unread("an element with no length")
        size = int.from_bytes(head[width:width + length], "big") & ((1 << 7 * length) - 1)
        holds, open_ = at + width + length, size == (1 << 7 * length) - 1
        stop = end if open_ else holds + size
        if stop > end:
            raise Unread("an element longer than what holds it")
        return Element(int.from_bytes(head[:width], "big"), at, holds, stop, open_)

    def elements(self, start, end):
        while start < end:
            each = self.element(start, end)
            yield each
            start = each.stop

    def void(self, at, stop, what=None):
        """What's from at to stop made unused room."""
        total = stop - at
        for length in range(1, 9):
            holds = total - 1 - length
            if 0 <= holds < (1 << 7 * length) - 1:
                self.file.write(at, bytes([VOID]) + (1 << 7 * length | holds).to_bytes(
                    length, "big"), holds)
                break
        if what:
            self.file.gone(what)

    def read(self):
        head = self.element(0, self.file.end)
        segment = self.element(head.stop, self.file.end)
        if head.id != EBML or segment.id != SEGMENT:
            raise Unread("there's no movie in it")
        seeks, at = [], segment.holds
        while at < segment.stop:
            try:
                each = self.element(at, segment.stop)
            except Unread:
                if at == segment.holds:
                    raise
                break                       # a recording cut short in its pictures
            if each.id == CLUSTER:
                at = self.after(each) if each.open else each.stop
                continue
            before = len(self.file.writes)
            if each.id == VOID:
                self.file.spare(each.holds, each.stop)
            elif each.id == SEEK_HEAD:
                seeks.append(each)
            elif each.id == INFO:
                self.info(each)
            elif each.id == TRACKS:
                self.tracks(each)
            elif each.id == TAGS:
                self.tags(each)
            elif each.id == ATTACHMENTS:
                self.attachments(each)
            elif each.id not in LEVEL_ONE | {CRC}:
                self.void(each.at, each.stop, f"WebM element 0x{each.id:X}")
            if len(self.file.writes) > before and each.at not in self.voided:
                self.unsum(each)
            at = each.stop
        for each in seeks:
            self.seek_head(each, segment.holds)
        if segment.stop < self.file.end:
            self.file.cut = segment.stop
            self.file.gone(f"{self.file.end - segment.stop} bytes after the file's end")

    def after(self, cluster):
        """Where a cluster of no given length ends: at the next element
        that isn't one of its own."""
        at = cluster.holds
        while at < cluster.stop:
            try:
                each = self.element(at, cluster.stop)
            except Unread:
                return cluster.stop
            if each.id in LEVEL_ONE:
                return at
            at = each.stop
        return at

    def unsum(self, master):
        """The checksum of an element something was taken out of."""
        for each in self.elements(master.holds, master.stop):
            if each.id == CRC:
                self.void(each.at, each.stop)
            break

    def names(self, master, table, other=None):
        """Each element of a master that names something: voided where it
        isn't kept."""
        for each in self.elements(master.holds, master.stop):
            name, what = table.get(each.id, (None, KEPT))
            if name is None and other is not None and each.id not in other | {CRC, VOID}:
                name, what = f"element 0x{each.id:X}", GONE
            if name is not None and not self.kept(what):
                self.void(each.at, each.stop, said_of("WebM", name, what))
            elif each.id == VOID:
                self.file.spare(each.holds, each.stop)

    def info(self, master):
        self.names(master, INFO_NAMES, INFO_PLAY | set(INFO_APPS))
        for each in self.elements(master.holds, master.stop):
            if each.id in INFO_APPS and not self.kept(SOFTWARE):
                self.file.clear(each.holds, each.stop,
                                said_of("WebM", INFO_APPS[each.id], SOFTWARE))

    def tracks(self, master):
        for each in self.elements(master.holds, master.stop):
            if each.id != TRACK:
                continue
            before = len(self.file.writes)
            self.names(each, TRACK_NAMES)
            if len(self.file.writes) > before:
                self.unsum(each)
            for part in self.elements(each.holds, each.stop):
                if part.id == TRACK_KIND and self.file.read(part.holds, part.stop - part.holds) \
                        .lstrip(b"\0") == b"\x21" and not self.kept(GPS):
                    self.file.keeps("a metadata track left as it is",
                                    "a track of a camera's readings that can't be taken out")

    def text(self, master, wanted, most=1024):
        """What the first of a master's elements of one kind says."""
        for each in self.elements(master.holds, master.stop):
            if each.id == wanted:
                return self.file.read(each.holds, min(each.stop - each.holds, most)).rstrip(b"\0")
        return b""

    def simple(self, tag, depth=1):
        """A tag, or what of it isn't kept, voided; whether it stays."""
        name = self.text(tag, TAG_NAME).decode("utf-8", "replace")
        what = named(name)
        if not self.kept(what) or depth > 8:
            self.void(tag.at, tag.stop, said_of("WebM", name or "a tag with no name", what))
            return False
        for each in self.elements(tag.holds, tag.stop):
            if each.id == SIMPLE_TAG:
                self.simple(each, depth + 1)
        return True

    def tags(self, master):
        """The Tags with what isn't kept voided, a Tag left with nothing
        whole, and the Tags the same."""
        start, any_kept = len(self.file.writes), False
        for tag in self.elements(master.holds, master.stop):
            if tag.id != TAG:
                continue
            before = len(self.file.writes)
            stays = [self.simple(each) for each in self.elements(tag.holds, tag.stop)
                     if each.id == SIMPLE_TAG]
            if any(stays):
                any_kept = True
                if len(self.file.writes) > before:
                    self.unsum(tag)
            else:
                del self.file.writes[before:]
                self.void(tag.at, tag.stop)
        if not any_kept:
            del self.file.writes[start:]
            self.void(master.at, master.stop)
            self.voided.add(master.at)

    def attachments(self, master):
        """The files a movie carries, a cover among them, but a font its
        subtitles are drawn in."""
        start, any_kept = len(self.file.writes), False
        for each in self.elements(master.holds, master.stop):
            if each.id != ATTACHED:
                continue
            if FONT.search(self.text(each, ATTACHED_KIND)):
                any_kept = True
                continue
            self.void(each.at, each.stop, "WebM attached file")
        if not any_kept:
            del self.file.writes[start:]
            self.void(master.at, master.stop)
            self.voided.add(master.at)

    def seek_head(self, master, origin):
        """The list of where each part is, without the parts that went."""
        before = len(self.file.writes)
        for seek in self.elements(master.holds, master.stop):
            if seek.id == SEEK and origin + int.from_bytes(
                    self.text(seek, SEEK_POSITION, 8), "big") in self.voided:
                self.void(seek.at, seek.stop)
        if len(self.file.writes) > before:
            self.unsum(master)


# ---- ID3, and what else an MP3 has after its sound ----

FRAME = {3: re.compile(rb"[A-Z][A-Z0-9 ]{3}"), 4: re.compile(rb"[A-Z][A-Z0-9 ]{3}"),
         2: re.compile(rb"[A-Z][A-Z0-9 ]{2}")}


def _synchsafe(data):
    """A length of ID3's, seven bits to a byte."""
    size = 0
    for byte in data:
        size = size << 7 | byte & 0x7F
    return size


class Id3:
    """An ID3 tag with only the frames that are kept."""

    def __init__(self, file):
        self.file, self.kept = file, file.kept

    def filtered(self, data):
        """The tag data, header and all, with what isn't kept taken out
        and zeros after what is, to the length it had."""
        version, flags, body = data[3], data[5], data[10:]
        if version not in FRAME:
            self.file.gone("ID3 (of an unknown version, taken out whole)")
            return self.whole(data, 4, 0, b"")
        if version == 4 and flags & 0x10:
            body = body[:-10]               # a footer, the header again
        try:
            if version == 2 and flags & 0x40:
                raise Unread("compressed")
            if version < 4 and flags & 0x80:
                body = body.replace(b"\xff\x00", b"\xff")
            if version > 2 and flags & 0x40:
                size = _synchsafe(body[:4]) if version == 4 else \
                    int.from_bytes(body[:4], "big") + 4
                body = body[size:]
            frames, changed = self.frames(body, version)
        except Unread:
            self.file.gone("ID3 (unreadable, taken out whole)")
            frames, changed = b"", True
        if not changed:
            return data
        return self.whole(data, version, flags & 0x80 if version == 4 else 0, frames)

    @staticmethod
    def header(room, version, flags):
        return b"ID3" + bytes([version, 0, flags]) \
            + bytes(room >> shift & 0x7F for shift in (21, 14, 7, 0))

    def whole(self, data, version, flags, frames):
        """A tag of frames alone, as long as data was."""
        room = len(data) - 10
        return self.header(room, version, flags) + frames.ljust(room, b"\0")

    def frames(self, body, version, inside=False):
        """The frames of a tag, or of a chapter's, that are kept, and
        whether any went."""
        head, letters = (6, 3) if version == 2 else (10, 4)
        out, at, changed = [], 0, False
        while at + head <= len(body) and body[at]:
            self.file.tag()
            name = body[at:at + letters]
            if not FRAME[version].fullmatch(name):
                raise Unread("a frame with no name")
            size = body[at + letters:at + letters + (3 if version == 2 else 4)]
            # A program that wrote version 4 gave a length in version 3's
            # way: taken for that where what follows is then a frame.
            sizes = [_synchsafe(size), int.from_bytes(size, "big")] \
                if version == 4 else [int.from_bytes(size, "big")]
            stop = next((at + head + size for size in sizes if at + head + size == len(body)
                         or at + head + size < len(body) and (
                             not body[at + head + size]
                             or FRAME[version].match(body, at + head + size))), None)
            if stop is None:
                raise Unread("a frame longer than its tag")
            frame, coded = body[at:stop], version > 2 and body[at + 9] & (
                0x0C if version == 4 else 0xC0)
            new = self.frame(name, frame, head, version, bool(coded), inside)
            changed = changed or new != frame
            out.append(new)
            at = stop
        if body[at:].strip(b"\0"):
            self.file.gone("ID3 what was left in unused room")
            changed = True
        return b"".join(out), changed

    def frame(self, name, frame, head, version, coded, inside):
        """A frame as it's kept, or nothing."""
        what, body, said = ID3_TAGS.get(name, GONE), frame[head:], name
        if name in (b"CHAP", b"CTOC") and not coded and not inside:
            fixed = body.find(b"\0") + 1
            if name == b"CHAP":
                fixed += 16
            else:
                here = fixed + 2
                for _child in range(body[fixed + 1] if len(body) > fixed + 1 else 0):
                    here = body.find(b"\0", here) + 1 or len(body)
                fixed = here
            inner, changed = self.frames(body[fixed:], version, True)
            if not changed:
                return frame
            body = body[:fixed] + inner
            size = bytes(len(body) >> shift & 0x7F for shift in (21, 14, 7, 0)) \
                if version == 4 else struct.pack(">I", len(body))
            return name + size + frame[8:10] + body
        if name in (b"TXXX", b"TXX", b"WXXX", b"WXX", b"COMM", b"COM") and not coded:
            skip = 4 if name.startswith(b"COM") else 1
            # The name ends in a zero, or in two of them, where a letter is two.
            title = body[skip:skip + 4 * MOST_NAME]
            wide = body[:1] in (b"\1", b"\2")
            stop = title.find(b"\0\0" if wide else b"\0")
            while wide and stop > 0 and stop & 1:
                stop = title.find(b"\0\0", stop + 1)
            title = (title if stop < 0 else title[:stop]).decode(
                {b"\1": "utf-16", b"\2": "utf-16-be", b"\3": "utf-8"}.get(
                    body[:1], "latin-1"), "replace")
            what, said = named(title), f"{name.decode()} {title}"
            if name.startswith(b"COM") and what != PLAY:
                what = GONE
        if self.kept(what):
            return frame
        self.file.gone(said_of("ID3", said, what))
        return b""


def _mp3(file):
    """An MP3's tags: ID3's before its sound, and what follows it."""
    at, id3 = 0, Id3(file)
    for _tag in range(8):
        if file.end - at < 10 or file.read(at, 3) != b"ID3":
            break
        head = file.read(at, 10)
        total = 10 + _synchsafe(head[6:10]) + (10 if head[3] == 4 and head[5] & 0x10 else 0)
        if at + total > file.end:
            raise Unread("its ID3 tag is longer than the file")
        if total > METADATA_MOST:
            file.gone("ID3 (too long to read, taken out whole)")
            file.write(at, Id3.header(total - 10, 4, 0), total - 10)
        else:
            data = file.read(at, total)
            new = id3.filtered(data)
            if new != data:
                file.write(at, new)
        at += total
    _after_sound(file, at)


def _after_sound(file, start):
    """The tags that follow a sound: ID3's first version, of which its
    title, creator, album, track, and kind are kept, and any other's,
    which goes whole."""
    end, last, more = file.end, None, True
    if end - start >= 128 and file.read(end - 128, 3) == b"TAG":
        end, last = end - 128, file.read(end - 128, 128)
    while more:
        more = False
        if end - start >= 32 and file.read(end - 32, 8) == b"APETAGEX":
            foot = file.read(end - 32, 32)
            size = int.from_bytes(foot[12:16], "little") + (32 if foot[23] & 0x80 else 0)
            if 32 <= size <= end - start:
                end, more = end - size, True
                file.gone("APE tag")
        elif end - start >= 227 and file.read(end - 227, 4) == b"TAG+":
            end, more = end - 227, True
            file.gone("ID3 enhanced tag")
        elif end - start >= 15 and file.read(end - 9, 9) == b"LYRICS200":
            digits = file.read(end - 15, 6)
            size = int(digits) + 15 if digits.isdigit() else 0
            if 15 < size <= end - start and file.read(end - size, 11) == b"LYRICSBEGIN":
                end, more = end - size, True
                file.gone("Lyrics3 tag")
        elif end - start >= 10 and file.read(end - 10, 3) == b"3DI":
            size = 20 + _synchsafe(file.read(end - 4, 4))
            if size <= end - start and file.read(end - size, 3) == b"ID3":
                end, more = end - size, True
                file.gone("ID3 after the sound")
    if last is not None:
        track = last[125:127] if last[125] == 0 and last[126] else b"\0\0"
        dated, commented = last[93:97].strip(b"\0 "), last[97:125].strip(b"\0 ")
        commented = commented or not last[125] == 0 and last[125:127].strip(b"\0 ")
        dated = dated and not file.kept(DATE)
        if file.kept(KEPT) and (dated or commented):
            new = last[:93] + (b"\0" * 4 if dated else last[93:97]) + b"\0" * 28 + track + last[127:]
        else:
            new = last if file.kept(KEPT) else b""
        if dated:
            file.gone("ID3 year (date)")
        if commented:
            file.gone("ID3 comment")
        if not new:
            file.gone("ID3")
        elif not new[3:93].strip(b"\0 ") and new != last:
            new = b""
        if new and (new != last or end != file.end - 128):
            file.write(end, new)
        end += len(new)
    if end != file.end:
        file.cut = end


# ---- Ogg's and FLAC's comments ----

def comments(file, form, data):
    """A list of Vorbis comments (Ogg's, Opus's, FLAC's) with only those
    kept, and data's own length: what the others took is spaces at the end
    of the maker's name before the list, a length of its own, so what
    follows the list is where it was."""
    def number(at):
        if at + 4 > len(data):
            raise Unread("a list of comments cut short")
        return int.from_bytes(data[at:at + 4], "little")
    size = number(0)
    maker, at = data[4:4 + size].strip(b"\0 "), 4 + size
    count, at, out = number(at), at + 4, []
    for _comment in range(count):
        file.tag()
        size = number(at)
        entry = data[at + 4:at + 4 + size]
        if len(entry) != size:
            raise Unread("a list of comments cut short")
        at += 4 + size
        name = entry[:2 * MOST_NAME].partition(b"=")[0].decode("latin-1")
        what = named(name)
        if name.strip().upper() in ("METADATA_BLOCK_PICTURE", "COVERART"):
            name = "cover picture"
        if file.kept(what):
            out.append(entry)
        else:
            file.gone(said_of(form, name, what))
    if maker and not file.kept(SOFTWARE):
        file.gone(said_of(form, "vendor", SOFTWARE))
    elif len(out) == count:
        return data
    kept = b"".join(struct.pack("<I", len(entry)) + entry for entry in out)
    vendor = (maker if file.kept(SOFTWARE) else b"").ljust(at - 8 - len(kept))
    return struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(out)) + kept + data[at:]


FLAC_KEPT = {0, 3, 5}           # how it's packed, where to seek, the disc's index


def _flac_block(file, form, kind, data):
    """What a block of FLAC's holds as it's kept, and its kind."""
    if kind == 4:
        return 4, comments(file, form, data)
    if kind == 1:
        if data.strip(b"\0"):
            file.gone("what was left in unused room")
        return 1, bytes(len(data))
    if kind in FLAC_KEPT:
        return kind, data
    file.gone(form + (" cover picture" if kind == 6 else " a program's own data"
                      if kind == 2 else f" block {kind}"))
    return 1, bytes(len(data))


def _flac(file):
    at, last = 4, False
    while not last:
        file.piece()
        head = file.read(at, 4)
        last, kind, size = bool(head[0] & 0x80), head[0] & 0x7F, int.from_bytes(head[1:], "big")
        if kind == 127 or at + 4 + size > file.end:
            raise Unread("a block longer than the file")
        data = file.read(at + 4, size)
        new_kind, new = _flac_block(file, "FLAC", kind, data)
        if (new_kind, new) != (kind, data):
            file.write(at, bytes([head[0] & 0x80 | new_kind]) + head[1:] + new)
        at += 4 + size
    _after_sound(file, at)


REVERSED = bytes(int(f"{byte:08b}"[::-1], 2) for byte in range(256))


def ogg_checksum(page):
    """An Ogg page's checksum: zlib's, on bytes and a result turned end
    for end, and started from nothing."""
    turned = zlib.crc32(page.translate(REVERSED), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int(f"{turned:032b}"[::-1], 2)


OGG_KINDS = ((b"\x01vorbis", "vorbis"), (b"OpusHead", "opus"), (b"\x80theora", "theora"),
             (b"\x7fFLAC", "flac"), (b"Speex   ", "speex"), (b"fishead\0", "skeleton"))
# How each begins the packet its comments are in.
OGG_COMMENTS = {"vorbis": b"\x03vorbis", "opus": b"OpusTags", "theora": b"\x81theora",
                "speex": b""}


class Ogg:
    """An Ogg file's changes, made in its pages, whose lengths stay."""

    def __init__(self, file):
        self.file = file
        self.pages, self.streams, self.held = {}, {}, 0

    def read(self):
        file, at = self.file, 0
        while at < file.end:
            file.piece()
            head = file.read(at, min(27, file.end - at))
            if head[:4] != b"OggS" or len(head) < 27:
                if at == 0:
                    raise Unread("there's no page in it")
                file.keeps(f"{file.end - at} bytes after its last page, not read",
                           "what follows its last page isn't read")
                break
            laces = file.read(at + 27, head[26])
            stop = at + 27 + len(laces) + sum(laces)
            if stop > file.end:
                break                       # cut short in its last page
            serial = head[14:18]
            if head[5] & 2:
                self.streams[serial] = {"number": 0, "pieces": [], "kind": None, "long": 0}
            if self.streams.get(serial) is not None:
                self.page(at, laces, serial)
            at = stop
        for start, page in self.pages.items():
            page[22:26] = bytes(4)
            page[22:26] = struct.pack("<I", ogg_checksum(bytes(page)))
            file.write(start, bytes(page))

    def page(self, start, laces, serial):
        """The packets a page holds, or the parts of them, of a stream
        whose comments haven't been read."""
        at, stream = start + 27 + len(laces), self.streams[serial]
        size = 0
        for index, lace in enumerate(laces):
            size += lace
            if lace == 255 and index + 1 < len(laces):
                continue
            stream["pieces"].append((start, at, size))
            # A packet that never ends would have every page's place kept.
            stream["long"] += size
            if stream["long"] > METADATA_MOST:
                raise Unread("one of its first packets is past what's read")
            at, size = at + size, 0
            if lace < 255:
                done = self.packet(stream)
                stream["number"], stream["pieces"], stream["long"] = stream["number"] + 1, [], 0
                if done:
                    self.streams[serial] = None
                    return

    def packet(self, stream):
        """A stream's packet, whole: whether it's the last of interest."""
        pieces, length = stream["pieces"], sum(size for _page, _at, size in stream["pieces"])
        if stream["number"] == 0:
            head = b"".join(self.file.read(at, min(size, 64)) for _page, at, size in pieces[:1])
            stream["kind"] = next((kind for begins, kind in OGG_KINDS
                                   if head.startswith(begins)), None)
            if stream["kind"] == "skeleton" and length >= 64 and not self.file.kept(DATE):
                if length > METADATA_MOST - self.held:
                    raise Unread("one of its first packets is past what's read")
                data = self.data(pieces)
                if data[44:64].strip(b"\0"):
                    self.file.gone("Ogg UTC (date)")
                    self.change(pieces, data[:44] + bytes(20) + data[64:])
            return stream["kind"] in (None, "skeleton")
        if length > METADATA_MOST - self.held:
            raise Unread("its comments are past what's read")
        data = self.data(pieces)
        if stream["kind"] == "flac":
            if len(data) < 4:
                return True
            kind, body = _flac_block(self.file, "Ogg", data[0] & 0x7F, data[4:])
            new = bytes([data[0] & 0x80 | kind]) + data[1:4] + body
        else:
            begins = OGG_COMMENTS[stream["kind"]]
            if not data.startswith(begins):
                raise Unread("its comments aren't where they should be")
            new = begins + comments(self.file, "Ogg", data[len(begins):])
        if new != data:
            self.change(pieces, new)
        return stream["kind"] != "flac" or bool(data[0] & 0x80)

    def data(self, pieces):
        return b"".join(self.file.read(at, size) for _page, at, size in pieces)

    def change(self, pieces, new):
        """A packet's new bytes, put where its old ones are."""
        done = 0
        for start, at, size in pieces:
            if start not in self.pages:
                count = self.file.read(start + 26, 1)[0]
                whole = 27 + count + sum(self.file.read(start + 27, count))
                self.pages[start] = bytearray(self.file.read(start, whole))
                self.held += whole
            self.pages[start][at - start:at - start + size] = new[done:done + size]
            done += size


# ---- WAV ----

WAV_CHUNKS = {b"fmt ", b"data", b"fact", b"cue ", b"plst", b"smpl", b"inst", b"ds64", b"PEAK",
              b"slnt", b"acid", b"chna"}
WAV_SPARE = {b"JUNK", b"junk", b"PAD ", b"FLLR", b"bgcl"}


def _wav(file):
    size = int.from_bytes(file.read(4, 4), "little")
    stop = file.end if size in (0, 0xFFFFFFFF) else min(file.end, 8 + size + (size & 1))
    at, sound, long = 12, False, None
    while at < file.end and file.end - at >= 8:
        if at >= stop and sound:
            break
        file.piece()
        head = file.read(at, 8)
        kind, size = head[:4], int.from_bytes(head[4:], "little")
        if kind == b"ds64" and size >= 16:  # a file past 4 GB says its sound's length here
            long = int.from_bytes(file.read(at + 16, 8), "little")
        elif kind == b"data" and size == 0xFFFFFFFF and long:
            size = long
        holds, end = at + 8, at + 8 + size
        if end > file.end:
            if kind != b"data":
                raise Unread("a chunk longer than the file")
            return                          # a sound as long as the file
        sound = sound or kind == b"data"
        if kind in WAV_SPARE:
            file.spare(holds, end)
        elif kind == b"LIST" and size >= 4:
            _wav_list(file, at, holds, end)
        elif kind.lower() == b"id3 " and 10 <= size <= METADATA_MOST \
                and file.read(holds, 3) == b"ID3":
            data = file.read(holds, size)
            new = Id3(file).filtered(data)
            if new != data:
                file.write(holds, new)
        elif kind not in WAV_CHUNKS:
            file.write(at, b"JUNK")
            file.write(holds, b"", size)
            file.gone(said_of("WAV", kind))
        at = end + (size & 1)
    if file.end - at > 1:
        file.cut = at
        file.gone(f"{file.end - at} bytes after the file's end")


def _wav_list(file, at, holds, end):
    """A LIST of a WAV's tags (INFO) with only what's kept, and unused
    room after it; the names of its cues, in one of another kind, are
    left."""
    if file.read(holds, 4) != b"INFO":
        return
    whole = end + (end - holds & 1)
    try:
        if end - holds > METADATA_MOST:
            raise Unread("too long")
        data, out, here, changed = file.read(holds, end - holds), [b"INFO"], 4, False
        while len(data) - here >= 8:
            file.tag()
            kind, size = data[here:here + 4], int.from_bytes(data[here + 4:here + 8], "little")
            stop = here + 8 + size
            if stop > len(data):
                raise Unread("a tag longer than its list")
            what = WAV_TAGS.get(kind, GONE)
            if file.kept(what):
                out.append(data[here:stop] + (b"\0" if size & 1 else b""))
            else:
                file.gone(said_of("WAV", kind, what))
                changed = True
            here = stop + (size & 1)
    except Unread:
        file.gone("WAV INFO (unreadable, taken out whole)")
        out, changed = [b"INFO"], True
    if not changed:
        return
    out = b"".join(out)
    if len(out) == 4 or whole - holds - len(out) < 8 or whole > file.end:
        file.write(at, b"JUNK")
        file.write(holds, b"", end - holds)
        return
    room = whole - holds - len(out) - 8
    file.write(at, b"LIST" + struct.pack("<I", len(out)) + out + b"JUNK"
               + struct.pack("<I", room), room)


# ---- by kind ----

READERS = {"mp4": lambda file: Movie(file).read(), "quicktime": lambda file: Movie(file).read(),
           "matroska": lambda file: Matroska(file).read(), "mp3": _mp3, "flac": _flac,
           "ogg": lambda file: Ogg(file).read(), "wav": _wav}


def kind_of(name, head):
    """Which of READERS reads a file, by its first bytes, its name
    agreeing, or None."""
    kinds = EXTENSIONS.get(os.path.splitext(name)[1].lower(), ())
    # A WAV past 4 GB, which has another word for RIFF.
    found = "wav" if head[:4] in (b"RF64", b"BW64") and head[8:12] == b"WAVE" \
        else filekinds.sniff(head)
    return found if found in kinds else None


def find(fh, kind, level, keep):
    """The File of what's to change in an open file, or raises Unread."""
    fh.seek(0, os.SEEK_END)
    file = File(fh, fh.tell(), Kept("private" if level == "report" else level, keep))
    try:
        READERS[kind](file)
        file.settle()
    except (struct.error, IndexError, OverflowError, UnicodeError) as error:
        raise Unread(f"it can't be read ({type(error).__name__})") from None
    return file


def strip(path, level="private", keep=(), name=None):
    """What the level takes out of a video's or a sound's file, taken out
    of it in place; at report, what private would. A file that can't be
    read is left as it is, and said (metastrip.Left). name: the file's own,
    where path is a copy under another."""
    name = name or path
    extension = os.path.splitext(name)[1].lower()
    if extension in NOT_READ:
        return [metastrip.Left(f"{NOT_READ[extension]}, not stripped; left as it is",
                               f"{NOT_READ[extension]}, which isn't stripped")]
    with open(path, "rb" if level == "report" else "r+b") as fh:
        kind = kind_of(name, fh.read(filekinds.HEAD))
        if kind is None:
            return []
        try:
            file = find(fh, kind, level, keep)
        except Unread as why:
            return [metastrip.not_read(why)]
        if level != "report":
            file.apply()
    return file.said + ([f"and {file.more} more"] if file.more else []) + file.left

"""
replicate.py -- what replicating a project archive's build takes from the
build record it holds, and how the build made again compares with it.

unpack-project.py --replicate extracts a project archive, builds it again
with convert.py, and says whether each output the record lists came out
the same. This module is the part of that that reads the record:

    options(made, root)       # the command line's options a replication keeps
    recorded_trust(made)      # the level and the preset the recorded build ran at
    replication_level(level)  # the level a replication builds at unless told
    unreplicated(made)        # what the recorded build was given that no replication is
    needs_tex(made)           # what of the recorded build only TeX builds
    tex_parts(made)           # the parts of the recorded build its level held
    latex_books(paths, read)  # the parts holding a LaTeX book
    environment(made)         # the variables standing for a setting, as recorded
    moment(made)              # SOURCE_DATE_EPOCH, the recorded build's moment
    software_differences(old, new)   # what the software was then and is now
    compare_outputs(old, new)        # each output the same, different, or missing

An archive may be someone else's, so a record is data, never a command.
A replication takes from its command line only the options that change
what a build writes and loosen nothing (KEPT), --paranoid among them:
never one that lets a run read or reach more (--no-sandbox,
--allow-read, --allow-read-anyway, --allow-remote-pictures,
--sandbox-env, --sandbox-read, --trust-latexmkrc, --latexmkrc,
--dont-blame-ti),
one that changes the project (--strip-sources, --clean, the proposals'
flags), a limit, or a path; each it leaves out is named. A build that
let LaTeX read outside the project (--allow-read) is refused, since the
archive can't hold what it read (read_outside). --toc is kept
only where the record says the outline placed pages, and only naming a
file inside the extracted project whose SHA-256 is the outline the
record's build read. Of the environment, only the variables that stand
for a setting (stamps.OUTPUT_VARIABLES) and TZ, each a short plain
value, and never one that names a folder. It builds at --trust-latex
onlysafe, or at the recorded build's level where that's stricter
(replication_level), since an archive may be anyone's; --trust-latex is
the replication's own, so the record's isn't passed again.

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

import bags
import buildrecord

# The options a replication passes again, each with whether it takes a
# value: what changes what a build writes, or which of it is built,
# and loosens nothing.
KEPT = {"--include-all-html": False, "--linked-documents": False,
        "--active-content": True, "--zip": False, "--paranoid": False,
        "--draft": False, "--quick": False, "--toc": True, "--part": True}
# --active-content's values a replication passes again: allow, the
# default, needs no passing, but beside --paranoid, which sets refuse.
ACTIVE_KEPT = ("refuse", "strip")
# The options of convert.py and build-cartridge.py that take a value, so
# that the value of one left out isn't taken for an argument of its own.
VALUED = ("-d", "--dir", "--allow-read", "--allow-read-anyway", "--sandbox-env",
          "--trust-latex",
          "--sandbox-read", "--max-memory", "--max-time", "--max-file-size",
          "--max-processes", "--max-document-size", "--jobs", "--new-adapter",
          "--new-author", "--publisher",
          "--editor", "--title", "--wcag-version", "--wcag-level", "-c", "--config", "-o",
          "--output", "--package", "--target", "--project-hint", "--emit-conversion-config",
          "--pages")
# Options said nothing of: where the project is, which the replication
# gives itself, and how much the run says.
UNSAID = ("-d", "--dir", "--quiet", "--verbose", "--locked", "--trust-latex")
# --trust-latex's levels, from the strictest; a replication's own unless
# the record's is stricter (replication_level).
LEVELS = ("no", "onlymath", "onlysafe", "yes")
REPLICATION_LEVEL = "onlysafe"
PRESETS = ("paranoid", "dont-blame-ti")
PART_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
# A value a variable standing for a setting may have to be passed again.
PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.,:+-]{0,63}\Z")
ZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]{0,30}(/[A-Za-z0-9_+-]{1,30}){0,2}\Z")
# What software_differences compares: the record's sections that name
# the software a run used.
SOFTWARE = ("textbookimprover", "python", "packages", "html parser", "tools", "pandoc data",
            "latex")
REPORTS = "output/reports/"
MOST_SAID = 30
# What of a record's text isn't written out as it is, since a record may
# be someone else's: control characters, which a terminal may act on,
# and the characters that reorder text around them.
UNPRINTED = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")
LONGEST_SHOWN = 120


def printable(text):
    """text as it may be written to a terminal: each control or reordering
    character a "?", on one line, cut to LONGEST_SHOWN characters."""
    text = UNPRINTED.sub("?", str(text))
    return text if len(text) <= LONGEST_SHOWN else text[:LONGEST_SHOWN - 1] + "…"


def _outline_ok(value, root, wanted):
    """Why the --toc value can't be passed again, or None: it names a PDF
    or an EPUB inside root, by a path from root with no way out of it,
    whose SHA-256 is one of wanted."""
    if not value or os.path.isabs(value) or value.startswith(("~", "-")) or "\\" in value:
        return "it doesn't name a file in the project"
    parts = value.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return "it doesn't name a file in the project"
    if not value.lower().endswith((".pdf", ".epub")):
        return "it isn't a PDF or an EPUB"
    path = os.path.join(root, *parts)
    real = os.path.realpath(path)
    top = os.path.realpath(root)
    if not real.startswith(top + os.sep) or os.path.islink(path) or not os.path.isfile(path):
        return "the archive doesn't hold it"
    if buildrecord.digest(path) not in wanted:
        return "it isn't the outline the build read"
    return None


def options(made, root):
    """(kept, left, notes) from the record's command line: kept, the
    arguments to pass convert.py again (KEPT); left, each option left
    out, by its name alone; notes, what else was passed over, and why."""
    run_ = made.get("run") if isinstance(made.get("run"), dict) else {}
    command = run_.get("command")
    if not isinstance(command, list) or not command or command[0] != "convert.py":
        return [], [], ["the record has no command line to take options from"]
    outlines = buildrecord.outline_hashes(made)
    kept, left, notes = [], [], []
    args = [str(arg) for arg in command[1:]]
    active = None
    i = 0
    while i < len(args):
        arg = args[i]
        i += 1
        if not arg.startswith("-"):
            notes.append("an argument that isn't an option was passed over")
            continue
        name, equals, value = arg.partition("=")
        if name in KEPT:
            if not KEPT[name]:
                if equals:
                    left.append(name)
                elif name not in kept:
                    kept.append(name)
                continue
            if not equals:
                if i < len(args) and not args[i].startswith("-"):
                    value = args[i]
                    i += 1
                else:
                    notes.append(f"{name} was given no value, and was left out")
                    continue
            if name == "--active-content":
                active = value
                if value in ACTIVE_KEPT and "--active-content" not in kept:
                    kept += ["--active-content", value]
                elif value not in ACTIVE_KEPT + ("allow",):
                    notes.append("--active-content's value isn't refuse, strip, or allow, and "
                                 "was left out")
            elif name == "--part":
                if PART_NAME.match(value):
                    kept += ["--part", value]
                else:
                    notes.append("--part's value isn't a part's name, and was left out")
            elif name == "--toc":
                why = "the outline placed no pages" if not outlines \
                    else _outline_ok(value, root, outlines)
                if why:
                    notes.append(f"--toc was left out: {why}")
                else:
                    kept += ["--toc", value]
            continue
        if not equals and name in VALUED and i < len(args) and not args[i].startswith("-"):
            i += 1
        name = printable(name)
        if name not in UNSAID and name not in left:
            left.append(name)
    # Beside --paranoid, passed again, a recorded allow isn't the default:
    # it's passed too, so the build takes what the record's did, as a
    # replication without the preset would.
    if "--paranoid" in kept and active == "allow" and "--active-content" not in kept:
        kept += ["--active-content", "allow"]
    return kept, left, notes


def _command_trust(command):
    """(the level, the preset) a command line gives: --trust-latex's last
    value, and --paranoid or --dont-blame-ti; each None where it gives
    none."""
    level = preset = None
    args = [str(arg) for arg in command]
    for i, arg in enumerate(args):
        name, equals, value = arg.partition("=")
        if name == "--trust-latex":
            value = value if equals else (args[i + 1] if i + 1 < len(args) else "")
            if value in LEVELS:
                level = value
        elif name in ("--paranoid", "--dont-blame-ti") and not equals:
            preset = name[2:]
    return level, preset


def recorded_trust(made):
    """(level, preset) the recorded build ran at: the record's own "trust
    level" and "preset", or, for a record made before it said them, its
    command line's --trust-latex or preset (--paranoid no, --dont-blame-ti
    yes), and yes where it names none, a project folder's default then.
    preset is None for none."""
    run_ = made.get("run") if isinstance(made.get("run"), dict) else {}
    level, preset = run_.get("trust level"), run_.get("preset")
    if level in LEVELS:
        return level, preset if preset in PRESETS else None
    command = run_.get("command") if isinstance(run_.get("command"), list) else []
    level, preset = _command_trust(command[1:])
    if level is None:
        level = "no" if preset == "paranoid" else "yes"
    return level, preset


def replication_level(recorded):
    """The level a replication builds at unless told otherwise: onlysafe,
    or recorded where that's stricter (onlymath, no)."""
    return recorded if LEVELS.index(recorded) < LEVELS.index(REPLICATION_LEVEL) \
        else REPLICATION_LEVEL


def unreplicated(made, latexmkrc=()):
    """[(option, what it gave)] for what the recorded build was given that
    no replication passes or takes (never any of KEPT), which changed or
    may have changed what it built, so that it can't be replicated as
    recorded: --allow-remote-pictures, where a part's pages named a
    picture or a medium by URL it left as it was, or the record, made
    before parts counted them, doesn't say; --trust-latexmkrc (or
    --latexmkrc), where a LaTeX book's part holds a latexmkrc file
    (latexmkrc, their paths, as latextrust.project_refused finds them in
    the project); --sandbox-read and --sandbox-env, given or as a part's
    record of its sandbox says; and what --dont-blame-ti set of these."""
    run_ = made.get("run") if isinstance(made.get("run"), dict) else {}
    command = [str(a) for a in run_.get("command") or []][1:] \
        if isinstance(run_.get("command"), list) else []
    names = {arg.partition("=")[0] for arg in command}
    level, preset = recorded_trust(made)
    parts = made.get("parts") if isinstance(made.get("parts"), dict) else {}
    found = []
    # A count as a record writes it: digits, no more than a run counts. A
    # record made before parts counted them says nothing of them.
    counts = [int(str(p.get("pictures by URL"))) for p in parts.values()
              if isinstance(p, dict) and re.fullmatch(r"[0-9]{1,9}",
                                                      str(p.get("pictures by URL")))]
    if (sum(counts) or not counts) \
            and ("--allow-remote-pictures" in names or preset == "dont-blame-ti"):
        found.append(("--allow-remote-pictures" if "--allow-remote-pictures" in names
                      else "--dont-blame-ti's --allow-remote-pictures",
                      (f"{sum(counts)} picture(s) or media a page names by URL" if counts
                       else "any picture or medium a page names by URL, which the record, "
                       "an older one, doesn't count")
                      + ", which a Word, PDF, or PowerPoint target fetches as it builds"))
    given = [n for n in ("--trust-latexmkrc", "--latexmkrc") if n in names]
    if latexmkrc and level == "yes" and (given or preset == "dont-blame-ti"):
        found.append((given[0] if given else "--dont-blame-ti's --trust-latexmkrc",
                      f"{printable(latexmkrc[0])}, latexmk's settings, run as Perl as the book "
                      "built" + (", which the archive doesn't hold, being a dot name"
                                 if latexmkrc[0].rsplit("/", 1)[-1].startswith(".") else "")))
    for option, key in (("--sandbox-read", "read"), ("--sandbox-env", "env")):
        given = option in names or any(
            isinstance(p, dict) and isinstance(p.get("sandbox"), dict)
            and p["sandbox"].get(key) not in (None, "", [], "[]")
            for p in parts.values())
        if given:
            found.append((option, "folders of the machine it built on, shown to its sandbox"
                          if key == "read" else "variables of the machine it built on, set "
                          "in its sandbox"))
    return found


# The formats whose build the level holds: a PDF, whose LaTeX TeX runs,
# and a latex target, whose LaTeX is written to be run.
TEX_FORMATS = ("pdf", "latex")


def latex_books(paths, read, parts=None):
    """The parts holding a LaTeX book, as convert.py finds one for its
    stamps (latex_book_here): a whole LaTeX document (\\documentclass and
    \\begin{document}) directly in src/<part>/, or, where the project's
    conversion.yaml gives latex.main (latexsource.names_main), which can
    name masters in a folder below, a .tex file anywhere in the part.
    paths are from the project's top, each read by read(path), its bytes or
    None where it can't be read; parts, where given, the parts to look
    in."""
    import latexsource
    found = set()

    def part_of(segments):
        return segments[1] if len(segments) >= 3 and segments[0] == "src" \
            and segments[-1].endswith(".tex") and PART_NAME.match(segments[1]) \
            and (parts is None or segments[1] in parts) else None
    for path in sorted(paths):
        segments = path.split("/")
        if len(segments) != 3 or part_of(segments) is None or segments[1] in found:
            continue
        data = read(path)
        if data is not None and latexsource.is_master(data.decode("utf-8", "surrogateescape")):
            found.add(segments[1])
    settings = read("conversion.yaml") if "conversion.yaml" in paths else None
    if settings is not None and latexsource.names_main(settings.decode("utf-8", "replace")):
        found.update(part for part in map(part_of, (p.split("/") for p in paths)) if part)
    return found


def tex_parts(made, latex_books=()):
    """The parts of the recorded build that its level held: each with a
    target the level holds (TEX_FORMATS), and each the record names that
    latex_books holds (latex_books()), whose drawings and macros LaTeX
    renders for every target. Below yes, nothing else a build makes
    changes with the level, so a replication at a stricter level builds
    the rest as it was built."""
    parts = made.get("parts") if isinstance(made.get("parts"), dict) else {}
    found = set()
    for part, said in parts.items():
        targets = said.get("targets") if isinstance(said, dict) else None
        if str(part) in latex_books or any(
                isinstance(t, dict) and t.get("format") in TEX_FORMATS
                for t in (targets.values() if isinstance(targets, dict) else ())):
            found.add(str(part))
    return found


def needs_tex(made, latex_books=()):
    """What of the recorded build only TeX builds, as said in a message:
    each part's target of a format only TeX builds (a PDF, a latex
    target), and each part the record names that latex_books holds (the
    parts the project holds a LaTeX book in, whose drawings and macros
    LaTeX renders for every target); [] where nothing."""
    parts = made.get("parts") if isinstance(made.get("parts"), dict) else {}
    found = []
    for part, said in sorted(parts.items(), key=lambda item: str(item[0])):
        if part in latex_books:
            found.append(f"src/{printable(part)}/, a LaTeX book")
            continue
        targets = said.get("targets") if isinstance(said, dict) else None
        for name, target in sorted((targets if isinstance(targets, dict) else {}).items(),
                                   key=lambda item: str(item[0])):
            kind = target.get("format") if isinstance(target, dict) else None
            if kind in TEX_FORMATS:
                found.append(f"{printable(name)}, a {'PDF' if kind == 'pdf' else 'latex'} "
                             "target")
    return found


def read_outside(made):
    """Whether the recorded build let LaTeX read outside the project
    (--allow-read, --allow-read-anyway), by the folders the record gives a
    part or the options its command line names: a build an archive can't
    hold what it read for, which a replication refuses, as packing
    does."""
    if buildrecord.allowed_reads(made):
        return True
    run_ = made.get("run") if isinstance(made.get("run"), dict) else {}
    command = run_.get("command") if isinstance(run_.get("command"), list) else []
    return any(str(arg).partition("=")[0] in ("--allow-read", "--allow-read-anyway")
               for arg in command)


def environment(made):
    """({name: value, or None to unset}, notes): each variable standing for
    a setting (stamps.OUTPUT_VARIABLES), and TZ, as the record gives it,
    every other unset, so that the person's own don't stand in; one that
    names a folder, or whose value isn't plain, is left unset and said."""
    import stamps
    recorded = made.get("environment") if isinstance(made.get("environment"), dict) else {}
    names = sorted({n for found in stamps.OUTPUT_VARIABLES.values() for n in found}) + ["TZ"]
    changes, notes = {}, []
    for name in names:
        value = recorded.get(name)
        changes[name] = None
        if value is None:
            continue
        if name in stamps.FOLDER_VARIABLES:
            notes.append(f"{name} named a folder, which an archive doesn't hold; it wasn't set")
        elif (ZONE if name == "TZ" else PLAIN).match(str(value)):
            changes[name] = str(value)
        else:
            notes.append(f"{name} had a value this doesn't pass again; it wasn't set")
    return changes, notes


def moment(made):
    """The recorded build's moment, as SOURCE_DATE_EPOCH takes it, or None
    where the record gives none that a run takes (tiversion.epoch_problem:
    digits alone, no more than tiversion.MOST_EPOCH)."""
    import tiversion
    run_ = made.get("run") if isinstance(made.get("run"), dict) else {}
    value = str(run_.get("moment", ""))
    return None if tiversion.epoch_problem(value) else value


def _flat(value, prefix=""):
    if isinstance(value, dict):
        found = {}
        for key in sorted(value, key=str):
            found.update(_flat(value[key], f"{prefix}{key}." if prefix or key else ""))
        return found
    if isinstance(value, list):
        return {prefix.rstrip("."): ", ".join(str(v) for v in value)}
    return {prefix.rstrip("."): "" if value is None else str(value)}


# Where a record's LaTeX section names a file it read outside TeX's tree.
OTHER_READ = ".other files read."


def _cache_read(key):
    """Whether a value names a face or fontconfig's settings that LaTeX
    read outside TeX's tree, which a record written before texrecord left
    them out holds, and luaotfload reads or not as its cache has them
    (texrecord._cached)."""
    import texrecord
    return key.startswith("latex.") and OTHER_READ in key \
        and texrecord._cached(key.split(OTHER_READ, 1)[1])


def software_differences(old, new):
    """[(what, then, now)] for each value of the software the two records
    name that differs (SOFTWARE), by its place in the record, a value
    one has and the other doesn't among them, each printable; but a face
    or fontconfig's settings LaTeX read (_cache_read)."""
    found = []
    for section in SOFTWARE:
        then = _flat(old.get(section) or {}, section + ".")
        now = _flat(new.get(section) or {}, section + ".")
        for key in sorted(set(then) | set(now)):
            if then.get(key) != now.get(key) and not _cache_read(key):
                found.append((printable(key), printable(then.get(key, "(none)")),
                              printable(now.get(key, "(none)"))))
    return found


def compare_outputs(old, new):
    """{"same", "different", "missing", "new"}: lists of the paths, under
    output/, of each file the old record lists and the new one has with
    the same SHA-256, another, or none, and of each the new one has that
    the old doesn't."""
    then = old.get("outputs") if isinstance(old.get("outputs"), dict) else {}
    now = new.get("outputs") if isinstance(new.get("outputs"), dict) else {}
    found = {"same": [], "different": [], "missing": [], "new": []}
    for path in sorted(then):
        if path not in now:
            found["missing"].append(path)
        elif now[path] == then[path]:
            found["same"].append(path)
        else:
            found["different"].append(path)
    found["new"] = sorted(p for p in now if p not in then)
    return found


# How a page TextbookImprover writes marks the colophon: the HTML target's
# page, and the EPUB's chapter (bookcontents' doc-colophon role).
COLOPHON_MARKS = (b'class="oer-colophon"', b'role="doc-colophon"')
PAGE_ENDINGS = (".html", ".htm", ".xhtml")
# The most of a file's bytes, or of an EPUB's member's, read to tell
# whether it's the colophon's.
MOST_READ = 64 << 20


def _marked(data):
    return any(mark in data for mark in COLOPHON_MARKS)


def colophon_only(archived, rebuilt):
    """Whether two copies of an output differ only in the colophon, which
    names the software that built it: a page that's the colophon's, or an
    EPUB whose members that differ are each the colophon's page. False
    for any other output, the PDF and the Word file among them, which
    hold the colophon among their other pages."""
    name = archived.lower()
    try:
        if name.endswith(PAGE_ENDINGS):
            with open(archived, "rb") as a, open(rebuilt, "rb") as b:
                return _marked(a.read(MOST_READ)) and _marked(b.read(MOST_READ))
        if name.endswith(".epub"):
            import zipfile
            with zipfile.ZipFile(archived) as a, zipfile.ZipFile(rebuilt) as b:
                names = set(a.namelist()) | set(b.namelist())
                differ = []
                for member in sorted(names):
                    if member not in a.namelist() or member not in b.namelist():
                        return False
                    one, two = a.getinfo(member), b.getinfo(member)
                    if one.file_size > MOST_READ or two.file_size > MOST_READ:
                        return False
                    first, second = bags.read_member(a, member), bags.read_member(b, member)
                    if first != second:
                        differ.append((first, second))
                return bool(differ) and all(_marked(x) and _marked(y) for x, y in differ)
    except Exception:          # a file gone, or a damaged zip (BadZipFile and others)
        return False
    return False


def is_report(path):
    """Whether an output is one of a run's reports, which say how the run
    went (the checkers' versions among it), not what it built."""
    return path.startswith(REPORTS)

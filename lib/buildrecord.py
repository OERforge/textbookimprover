"""
buildrecord.py -- the build record, output/ti-build.yaml: how one run of
convert.py was made, enough to explain a difference when the same book
built again doesn't come out the same, and to replicate the build.

A run writes it when it ends, built or not, beside the outputs it
describes, and a later run replaces it. Each part's run, inside the
sandbox, leaves what only it knows in output/work/record/<part>.json
(write_part): which targets it built and which were up to date, the
sandbox it ran in, the limits it had, and how many pictures and media
its pages name by URL that --allow-remote-pictures left as they were.
The run that holds the project's lock, outside the sandbox, puts those
together with what it asks itself (write): the moment, the command
line, how far it trusted the book (the level of --trust-latex its build
ran at, the preset, and each option given looser than it), the project,
its
inputs (the inputs digest lib/projectarchive.py makes, the files parts'
too where there's a manifest, what the check against it found, and
whether the build is a draft), this copy
of TextbookImprover, Python and its packages, the parser that read saved
web pages (html5lib, or lxml standing in), the programs a target is
built with, Pandoc's data folders, the platform, the variables that stand
for a setting, every target's and package's stamp (lib/stamps.py), and
the SHA-256 of every file the run's outputs hold.

Every value is a string, as YAML writes it quoted, so no reader takes a
version for a number or "no" for false. Paths are the project's, from its
folder; the command line's, a path inside the project from there too. A
record names the folders --allow-read and --sandbox-read let a run see,
as the stamps do, and so is for the machine it was made on; packing
(lib/archives.py) packs a copy made to travel (shareable), and refuses a
build --allow-read let LaTeX read outside the project in (allowed_reads).

What the parts' runs leave is read as data a sandboxed run wrote: a file
that is a link, or too long, is passed over, and the record is written
to a new file that can't be a link someone left in output/.

For each PDF LaTeX built, a deck's among them, and for a LaTeX book's
drawings, what it was built with (lib/texrecord.py): the release, the TeX
Live packages and the fonts, and the files read outside TeX's tree, a file
under --allow-read among them.

Each program a limit may have stopped (lib/limits.py), by the part's
run that started it (write_stop).

For each package, how the pages its contents doesn't name were placed,
and the outline --toc read, by its path and SHA-256, which
build-cartridge.py leaves beside the package's stamp (write_package).

And the versions of the checkers the output check ran, which change the
reports and not the outputs; and a digest of the software alone, to
compare two runs by (software_digest).

A PDF Pandoc builds itself has the files in TeX's tree its LaTeX's
output names, said so, since it leaves no list of what LaTeX read.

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
import json
import os
import platform
import re
import stat
import sys
import time

import projectpaths

NAME = "ti-build.yaml"
FORMAT = "1"
FRAGMENTS = ("output", "work", "record")
PACKAGES = FRAGMENTS + ("packages",)
STOPS = FRAGMENTS + ("stops",)
# What --active-content refuse stopped a run for, or --active-content
# strip took out, part by part (write_active).
ACTIVE = FRAGMENTS + ("active",)
# The most stops a part's run records.
MOST_STOPS = 50
MOST_ACTIVE = 200
# The longest a part's piece may be (bytes): longer, it's passed over.
LONGEST = 1 << 20
# What isn't an output of the run's, under output/: its own files, and
# the record itself.
NOT_OUTPUTS = ("work",)
# What a target may be built with beyond what its stamp asks
# (stamps.COMMON_TOOLS, TEX_TOOLS), by the command that says its version.
OTHER_TOOLS = {
    "bibtex": ["bibtex", "--version"],
    "epstopdf": ["epstopdf", "--version"],
    "kpsewhich": ["kpsewhich", "--version"],
    "pdfseparate": ["pdfseparate", "-v"],
}
# And the Python package that reads a saved web page, which a stamp
# doesn't count: lxml stands in for it where it's missing.
OTHER_PACKAGES = ("html5lib",)


def _strings(value):
    """value with every leaf a string: a mapping's keys and values, a
    list's items; None as ""."""
    if isinstance(value, dict):
        return {str(k): _strings(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_strings(v) for v in value]
    if isinstance(value, bool):
        return "yes" if value else "no"
    return "" if value is None else str(value)


def _write_new(path, text):
    """text written to path + ".new", made afresh (never a link or a file
    already there, which is taken away first), then put at path."""
    new = path + ".new"
    if os.path.lexists(new):
        os.remove(new)
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(new, path)


def _read_small(path):
    """The text of path, a file and not a link, no longer than LONGEST, or
    None."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            return None
        data = fh.read(LONGEST + 1)
    if len(data) > LONGEST:
        return None
    return data.decode("utf-8", "replace")


def digest(path):
    found = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            found.update(block)
    return found.hexdigest()


def fragment_path(base, part):
    return os.path.join(projectpaths.of(base).top(*FRAGMENTS), f"{part}.json")


def clear_fragments(base):
    """Take away what an earlier run's parts left, before this run's
    parts leave theirs, and the mark that a run put something in place
    (projectpaths.PLACED_MARK): done by the run that holds the lock."""
    folder = projectpaths.of(base).top(*FRAGMENTS)
    if os.path.isdir(folder) and not os.path.islink(folder):
        for name in os.listdir(folder):
            if name.endswith(".json") or name == projectpaths.PLACED_MARK[-1]:
                os.remove(os.path.join(folder, name))
    import texrecord
    texrecord.clear(base)
    for kept in (STOPS, ACTIVE):
        folder = projectpaths.of(base).top(*kept)
        if os.path.isdir(folder) and not os.path.islink(folder):
            for name in os.listdir(folder):
                if name.endswith(".json"):
                    os.remove(os.path.join(folder, name))


def left_as_recorded(base):
    """Whether output/ is as the record there says it was made: there's a
    record, and this run, as far as it went, put no target or package in
    place (projectpaths.placed_this_run) and recorded no program a limit
    stopped and no active content (STOPS, ACTIVE), which a record of the
    run would be wanted for. A part's piece alone (FRAGMENTS) says only
    which targets were up to date."""
    record = os.path.join(projectpaths.of(base).run_output(), NAME)
    if not os.path.isfile(record) or os.path.islink(record):
        return False
    if projectpaths.placed_this_run(projectpaths.of(base).top()):
        return False
    for kept in (STOPS, ACTIVE):
        folder = projectpaths.of(base).top(*kept)
        if os.path.isdir(folder) and not os.path.islink(folder) \
                and any(name.endswith(".json") for name in os.listdir(folder)):
            return False
    return True


def sandbox_said():
    """The sandbox this process runs in, by the variable the run sets
    inside (lib/sandbox.py), and its version: bubblewrap's, or Landlock's
    ABI."""
    import sandbox
    kind = os.environ.get(sandbox.INSIDE, "")
    if kind == "bwrap":
        import shutil
        import subprocess
        program = shutil.which("bwrap")
        version = ""
        if program:
            done = subprocess.run([program, "--version"], capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL)
            version = done.stdout.strip()
        return {"kind": "bubblewrap", "version": version}
    if kind == "landlock":
        return {"kind": "Landlock", "version": str(sandbox.landlock_version())}
    return {"kind": "none", "version": ""}


def write_part(base, part, targets, limits=None, sandbox_env=(), sandbox_read=(),
               allowed=(), remote=0):
    """What this part's run knows that the run holding the lock doesn't:
    each target built this run or up to date, the sandbox, the limits,
    and how many pictures or media its pages name by URL that
    --allow-remote-pictures left as they are (remote). Written into
    output/work/record/, which a run inside the sandbox may write."""
    folder = projectpaths.of(base).top(*FRAGMENTS)
    os.makedirs(folder, exist_ok=True)
    values = {
        "part": part,
        "targets": {t.name: {"format": t.format,
                             "built": "up to date" if t.current else "yes" if t.swapped
                             else "no"} for t in targets},
        "sandbox": dict(sandbox_said(), env=list(sandbox_env), read=list(sandbox_read)),
        "allow_read": [str(p) for p in allowed],
        "pictures by URL": int(remote),
    }
    if limits is not None:
        values["limits"] = {"memory": limits.memory, "seconds": limits.seconds,
                            "jobs": limits.jobs, "file size": limits.file_size,
                            "processes": limits.processes,
                            "document size": limits.document_size}
    path = fragment_path(base, part)
    # A part's run may record twice (a slides run's decks and its
    # PowerPoint targets): the targets of each are kept.
    try:
        previous = json.loads(_read_small(path) or "{}")
    except ValueError:
        previous = {}
    if isinstance(previous, dict) and isinstance(previous.get("targets"), dict):
        values["targets"] = dict(previous["targets"], **values["targets"])
    _write_new(path, json.dumps(_strings(values), indent=1, sort_keys=True))


def write_package(base, values):
    """What a package's build said of itself (build-cartridge.py's
    record_package), kept until the package is built again, as its stamp
    is."""
    folder = projectpaths.of(base).top(*PACKAGES)
    os.makedirs(folder, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9._-]", "_", values["package"])[:120]
    _write_new(os.path.join(folder, name + ".json"),
               json.dumps(_strings(values), indent=1, sort_keys=True))


def write_stop(base, part, program, code, why):
    """A program a limit may have stopped (lib/limits.py's why), added to
    its part's list in output/work/record/stops/, for the build record."""
    folder = projectpaths.of(base).top(*STOPS)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", str(part))[:120] + ".json")
    try:
        said = json.loads(_read_small(path) or "[]")
    except ValueError:
        said = []
    if not isinstance(said, list):
        said = []
    if len(said) < MOST_STOPS:
        said.append({"part": str(part), "program": os.path.basename(str(program)),
                     "exit status": str(code), "why": str(why).strip()})
    _write_new(path, json.dumps(said, indent=1))


def _part_file(folder, part):
    return os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", str(part))[:120] + ".json")


def write_active(base, part, option, rows):
    """What the part's run did under --active-content refuse or strip
    (option, --active-content and its value, or None for allow), rows
    [(where, what, count, example, outcome)] as convert.py's
    ACTIVE_OUTCOME, in output/work/record/active/: so the record says a
    page was changed, or a run stopped, and why. Nothing is kept for a
    part at allow with nothing found."""
    folder = projectpaths.of(base).top(*ACTIVE)
    path = _part_file(folder, part)
    if not option and not rows:
        if os.path.isfile(path) and not os.path.islink(path):
            os.remove(path)
        return
    os.makedirs(folder, exist_ok=True)
    found = [{"where": str(where), "what": str(what), "count": str(count),
              "example": str(example), "outcome": str(outcome)}
             for where, what, count, example, outcome in rows[:MOST_ACTIVE]]
    said = {"part": str(part), "option": str(option or ""),
            "stopped the run": "yes" if any(row[4] == "stopped the run" for row in rows)
            else "no",
            "changed": [r for r in found if r["outcome"] != "stopped the run"],
            "found": found, "more": str(max(0, len(rows) - MOST_ACTIVE))}
    _write_new(path, json.dumps(said, indent=1))


def _active(base):
    """[{part, option, stopped the run, changed, found, more}], each part's
    what write_active kept, read as a sandboxed run's data."""
    folder = projectpaths.of(base).top(*ACTIVE)
    found = []
    if not os.path.isdir(folder) or os.path.islink(folder):
        return found
    for name in sorted(os.listdir(folder)):
        try:
            said = json.loads(_read_small(os.path.join(folder, name)) or "null")
        except ValueError:
            continue
        if not isinstance(said, dict):
            continue
        rows = lambda key: [_strings(r) for r in (said.get(key) or [])[:MOST_ACTIVE]
                            if isinstance(r, dict)] if isinstance(said.get(key), list) else []
        found.append({"part": str(said.get("part", "")), "option": str(said.get("option", "")),
                      "stopped the run": "yes" if said.get("stopped the run") == "yes" else "no",
                      "changed": rows("changed"), "found": rows("found"),
                      "more": str(said.get("more", "0"))})
    return found


def _stops(base):
    """[{part, program, exit status, why}] for each program a limit may have
    stopped this run, read as a sandboxed run's data."""
    folder = projectpaths.of(base).top(*STOPS)
    found = []
    if not os.path.isdir(folder) or os.path.islink(folder):
        return found
    for name in sorted(os.listdir(folder)):
        try:
            said = json.loads(_read_small(os.path.join(folder, name)) or "[]")
        except ValueError:
            continue
        if isinstance(said, list):
            found.extend(_strings(s) for s in said[:MOST_STOPS] if isinstance(s, dict))
    return found


def _packages(base):
    """{package: what its build said}, for each package whose stamp is
    there, read as a sandboxed run's data."""
    folder = projectpaths.of(base).top(*PACKAGES)
    stamps_folder = projectpaths.of(base).top(*projectpaths.STAMPS)
    found = {}
    if not os.path.isdir(folder) or os.path.islink(folder):
        return found
    for name in sorted(os.listdir(folder)):
        try:
            values = json.loads(_read_small(os.path.join(folder, name)) or "null")
        except ValueError:
            continue
        if not isinstance(values, dict) or not isinstance(values.get("package"), str):
            continue
        package = values.pop("package")
        if os.path.isfile(os.path.join(stamps_folder, f"package-{package}.json")):
            found[package] = _strings(values)
    return found


def _fragments(base):
    folder = projectpaths.of(base).top(*FRAGMENTS)
    found = {}
    if os.path.isdir(folder) and not os.path.islink(folder):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json"):
                try:
                    values = json.loads(_read_small(os.path.join(folder, name)) or "null")
                except ValueError:
                    continue
                if isinstance(values, dict) and isinstance(values.get("part"), str):
                    found[values.pop("part")] = _strings(values)
    return found


def _project(base):
    import yaml
    import oerconfig
    try:
        with open(projectpaths.of(base).project_file(), encoding="utf-8") as fh:
            values = (oerconfig.safe_load(fh) or {}).get("project") or {}
    except (OSError, yaml.YAMLError, AttributeError):
        values = {}
    if not isinstance(values, dict):
        values = {}
    return {k: values.get(k, "") for k in ("identifier", "version", "title")}


def _command(base, argv):
    """The command line, the project's folder written as ".": a path
    inside the project read from its folder."""
    root = os.path.realpath(projectpaths.of(base).top())
    out = ["convert.py"]
    for arg in argv:
        if os.path.isabs(arg) and (os.path.realpath(arg) == root
                                   or os.path.realpath(arg).startswith(root + os.sep)):
            arg = os.path.relpath(os.path.realpath(arg), root)
        out.append(arg)
    return out


def _pandoc_data():
    """Whether Pandoc's user data folder holds anything, and whether
    PANDOC_DATA_DIRS was set and how many of its folders hold anything:
    never their paths. TextbookImprover's runs read neither (pandocrun)."""
    home = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"),
                                                           ".local", "share")
    folders = [os.path.join(home, "pandoc"), os.path.join(os.path.expanduser("~"), ".pandoc")]
    holds = any(os.path.isdir(f) and os.listdir(f) for f in folders)
    listed = [p for p in os.environ.get("PANDOC_DATA_DIRS", "").split(os.pathsep)
              if p and os.path.isabs(p)]
    return {"user data folder holds files": holds,
            "PANDOC_DATA_DIRS set": "PANDOC_DATA_DIRS" in os.environ,
            "its folders holding files": sum(1 for p in listed
                                              if os.path.isdir(p) and os.listdir(p))}


def _latex(base, targets):
    """What LaTeX built each of targets' PDFs with, this run or the one
    that built what output/ holds (lib/texrecord.py)."""
    import texrecord
    try:
        return texrecord.read(base, targets)
    except OSError:
        return {}


def _platform():
    release = platform.release()
    return {"system": platform.system(), "release": release, "machine": platform.machine(),
            "wsl": "microsoft" in release.lower() or bool(os.environ.get("WSL_DISTRO_NAME"))}


def _stamps(base):
    import stamps
    folder = projectpaths.of(base).top(*projectpaths.STAMPS)
    found = {}
    if os.path.isdir(folder) and not os.path.islink(folder):
        for name in sorted(os.listdir(folder)):
            if os.path.islink(os.path.join(folder, name)):
                continue
            stamp = stamps.read_stamp(os.path.join(folder, name))
            if stamp is not None:
                found[name] = stamp.as_dict()
    return found


def _outputs(base):
    """Each file under output/ the run's outputs hold, by its path from the
    project's folder, and its SHA-256: all but output/work/ and the record."""
    output = projectpaths.of(base).run_output()
    root = projectpaths.of(base).top()
    found = {}
    if not os.path.isdir(output) or os.path.islink(output):
        return found
    for here, dirs, names in os.walk(output):
        if here == output:
            dirs[:] = [d for d in dirs if d not in NOT_OUTPUTS]
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(here, d)))
        for name in sorted(names):
            path = os.path.join(here, name)
            if here == output and name in (NAME, NAME + ".new"):
                continue
            if os.path.isfile(path) and not os.path.islink(path):
                found[os.path.relpath(path, root).replace(os.sep, "/")] = digest(path)
    return found


def _other_tools():
    import shutil
    import subprocess
    found = {}
    for name, command in sorted(OTHER_TOOLS.items()):
        answer = "absent"
        if shutil.which(command[0]):
            try:
                done = subprocess.run(command, capture_output=True, text=True,
                                      stdin=subprocess.DEVNULL, timeout=60)
                lines = (done.stdout.strip() or done.stderr.strip()).splitlines()
                answer = lines[0].strip() if lines else "no answer"
            except (OSError, subprocess.TimeoutExpired):
                answer = "no answer"
        found[name] = answer
    return found


def _first_line(command):
    import subprocess
    try:
        done = subprocess.run(command + ["--version"], capture_output=True, text=True,
                              timeout=120, stdin=subprocess.DEVNULL, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return "no answer"
    lines = [line.strip() for line in (done.stdout or done.stderr).splitlines()
             if line.strip() and not line.startswith("Picked up ")]
    return lines[0] if lines else "no answer"


def _checkers(checks):
    """The versions of the checkers the output check ran (checks: "quick",
    the validators left out, "full", or "wcag", with WCAG's checks too):
    epubcheck, the Nu HTML checker, and veraPDF, by what each's --version
    says, or "not found"; with --wcag, axe-core's version and Ace's, and
    whether veraPDF's WCAG modules were named. They change the reports,
    not the outputs."""
    if checks == "quick":
        return {"validators": "not run (--quick)"}
    import outputcheck
    import pdfcheck
    found = {}
    for name in ("epubcheck", "vnu", "verapdf"):
        command = outputcheck.find_validator(name)
        if not command:
            found[name] = "not found"
        elif name == "verapdf":
            found[name] = (pdfcheck.verapdf_said(command).splitlines() or ["no answer"])[0]
        else:
            found[name] = _first_line(command)
    if checks == "wcag":
        import acecheck
        import axecheck
        path, problem, _note = axecheck.locate_axe()
        found["axe-core"] = axecheck.axe_version(path) if path else f"not used: {problem}"
        command, _why = acecheck.find()
        found["ace"] = (acecheck.version(command) or "no answer") if command else "not found"
        found["verapdf wcag modules"] = "named" if os.environ.get(pdfcheck.WCAG_VARIABLE) \
            else "not named"
    return found


def _html_parser():
    import htmlparse
    return htmlparse.BACKEND or "none"


def _inputs(base, inputs):
    """The inputs' digests and what the check against the manifest found:
    inputs as convert.py's identity check gives it, (state, inputs
    digest, files digest, draft), or the inputs digest alone, made here,
    where it made none, which reads no files part's file."""
    import oerconfig
    import projectarchive
    if inputs is None:
        try:
            inputs = ("none", projectarchive.input_digest(base), None, False)
        except (OSError, ValueError, oerconfig.ConfigError) as exc:
            return {"digest": f"not made: {exc}"}
    state, digest_, files, draft = inputs
    said = {"digest": digest_}
    if files:
        said["files digest"] = files
    said.update({"manifest": MANIFEST_STATES.get(state, state), "draft": bool(draft)})
    return said


# What the identity check found (projectarchive.check), as the record says
# it: none, where the project has no manifest.
MANIFEST_STATES = {"none": "none", "release": "the release it records",
                   "revision": "a revision of the release it records",
                   "adaptation": "an adaptation of the release it records",
                   "draft": "changed under the identifier and version it records"}


def _trust(trust):
    """The run's trust as the record says it: the level its build ran
    at, the preset given, and each option given looser than the preset
    (or than a project archive's level), from trust, {"level", "preset",
    "looser"}, as convert.py settles them (lib/presets.py)."""
    trust = trust or {}
    return {"trust level": trust.get("level") or "yes",
            "preset": trust.get("preset") or "none",
            "looser than the preset": list(trust.get("looser") or [])}


def values(base, argv, moment, moment_from, status, checks="full", inputs=None, trust=None):
    """What the record says, every value a string: trust, how far the run
    trusted the book (_trust)."""
    import stamps
    import tiversion
    tools = sorted(set(stamps.COMMON_TOOLS + stamps.TEX_TOOLS))
    environment = {}
    for fmt in stamps.OUTPUT_VARIABLES:
        environment.update(stamps.environment_values(fmt))
    if os.environ.get("TZ"):
        environment["TZ"] = os.environ["TZ"]
    parts = _fragments(base)
    made = _strings({
        "record": FORMAT,
        "run": {
            "moment": moment,
            "moment, UTC": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(moment))),
            "moment from": moment_from,
            "exit status": status,
            "command": _command(base, argv),
            **_trust(trust),
        },
        "project": _project(base),
        "inputs": _inputs(base, inputs),
        "textbookimprover": tiversion.describe(),
        "python": {"version": sys.version.split()[0],
                   "implementation": platform.python_implementation()},
        "packages": dict(stamps.package_versions(),
                         **stamps.package_versions(OTHER_PACKAGES)),
        "html parser": _html_parser(),
        "checkers": _checkers(checks),
        "tools": dict({name: stamps.tool_version(name) for name in tools}, **_other_tools()),
        "pandoc data": _pandoc_data(),
        "platform": _platform(),
        "environment": environment,
        "parts": parts,
        "packages built": _packages(base),
        "stopped by a limit": _stops(base),
        "active content": _active(base),
        "latex": _latex(base, {t for p in parts.values() if isinstance(p, dict)
                               for t in (p.get("targets") or {})}),
        "stamps": _stamps(base),
        "outputs": _outputs(base),
    })
    made["software digest"] = software_digest(made)
    return made


def software_digest(made):
    """One number for the software a run used, to compare two runs by:
    the SHA-256 of TextbookImprover's version and files' digest, Python,
    its packages and the HTML parser, the programs' versions, Pandoc's
    data folders, and each LaTeX build's engine, release, packages, and
    faces (by package and revision, or a file's SHA-256), with no
    moment, path, or output in it. Two runs with the same inputs, moment,
    command line, and software digest should give the same outputs."""
    import hashlib
    latex = {}
    for build, said in (made.get("latex") or {}).items():
        if not isinstance(said, dict):
            continue
        fonts = said.get("fonts") if isinstance(said.get("fonts"), dict) else {}
        latex[build] = {
            "engine": said.get("engine"), "latex": said.get("latex"),
            "packages": said.get("packages"),
            "fonts": {name: [place.get("package"), place.get("revision"), place.get("sha256")]
                      for name, place in fonts.items() if isinstance(place, dict)}}
    me = made.get("textbookimprover") or {}
    part = {"textbookimprover": [me.get("version"), me.get("digest")],
            "python": made.get("python"), "packages": made.get("packages"),
            "html parser": made.get("html parser"), "tools": made.get("tools"),
            "pandoc data": made.get("pandoc data"), "latex": latex}
    return hashlib.sha256(json.dumps(part, sort_keys=True).encode("utf-8")).hexdigest()


def write(base, argv, moment, moment_from, status, checks="full", inputs=None, trust=None):
    """Write output/ti-build.yaml whole, then put it in place."""
    import yaml
    path = os.path.join(projectpaths.of(base).run_output(), NAME)
    text = ("# How this run of TextbookImprover was made (lib/buildrecord.py).\n"
            + yaml.safe_dump(values(base, argv, moment, moment_from, status, checks, inputs,
                                    trust),
                             default_style='"', sort_keys=False, allow_unicode=True,
                             width=100))
    _write_new(path, text)
    return path


def text(made):
    """made as the record's file holds it."""
    import yaml
    return ("# How this run of TextbookImprover was made (lib/buildrecord.py).\n"
            + yaml.safe_dump(made, default_style='"', sort_keys=False, allow_unicode=True,
                             width=100))


def placed_by_options(made):
    """{package: (pages the outline --toc read placed, the outline's
    record, pages --include-all-html placed)} for each package the record
    says was built, from what record_package wrote: a count of 0 where an
    option placed none."""
    found = {}
    for name, said in (made.get("packages built") or {}).items():
        if not isinstance(said, dict):
            continue
        placed = said.get("placed") if isinstance(said.get("placed"), dict) else {}
        outline = said.get("toc") if isinstance(said.get("toc"), dict) else None
        by_all = 0
        if said.get("include all html") == "yes":
            by_all = sum(_count(placed.get(k)) for k in
                         ("added to chapters", "in new chapters", "under the unsorted group"))
        found[str(name)] = (_count(placed.get("ordered from the outline")), outline, by_all)
    return found


def outline_hashes(made):
    """The SHA-256 an outline packed beside the record may have: of each
    outline a package's build ordered pages by, as read, and of the stub
    packed in its place (pack-project.py --toc-stub), which orders them
    the same."""
    found = set()
    for count, outline, _ in placed_by_options(made).values():
        if count and isinstance(outline, dict):
            found.update(str(outline[key]) for key in ("sha256", "stub") if outline.get(key))
    return found


def _count(value):
    return int(value) if isinstance(value, str) and value.isdigit() else 0


def allowed_reads(made):
    """The folders --allow-read and --allow-read-anyway let LaTeX read,
    in any part's run the record describes."""
    return [str(f) for part in (made.get("parts") or {}).values() if isinstance(part, dict)
            for f in (part.get("allow_read") or []) if f]


# A shared copy's word for a path it doesn't name, outside the project,
# the home folder, and the system's own folders, and for a folder
# --sandbox-read named.
OUTSIDE = "(a path outside the project, not named in a shared copy)"
FOLDER_NOT_NAMED = "(a folder, not named in a shared copy)"
# Folders whose paths say nothing of the person who built: what the
# system installed, for everyone.
SYSTEM_FOLDERS = ("/usr", "/etc", "/lib", "/lib64", "/bin", "/sbin")


def shareable(made, root, home, outline=None):
    """A copy of the record made to travel in an archive: a path inside
    the project from its folder, one under home from ~/, one under the
    system's own folders (SYSTEM_FOLDERS: a TeX tree's, the fonts
    installed for everyone) as it is, and any other not named; the folders
    --sandbox-read named counted and not named, in the command line too;
    and, where outline is (the package's name, the name the archive gives
    the outline it packs, and the SHA-256 of the stub packed in its place,
    or None where it's the outline itself), that package's outline by that
    name, a stub's hash as its "stub". The software digest is the same,
    since it holds no path."""
    root = os.path.realpath(root)
    home = os.path.realpath(home) if home else ""

    def place(value):
        if isinstance(value, str) and value.startswith("-") and "=" in value:
            option, given = value.split("=", 1)
            return option + "=" + place(given)
        if not isinstance(value, str) or not os.path.isabs(value):
            return value
        real = os.path.realpath(value)
        if real == root or real.startswith(root + os.sep):
            return os.path.relpath(real, root).replace(os.sep, "/")
        if home and (value == home or value.startswith(home + os.sep)):
            return "~/" + os.path.relpath(value, home).replace(os.sep, "/")
        if any(value.startswith(folder + "/") for folder in SYSTEM_FOLDERS):
            return value
        return OUTSIDE

    def walk(value):
        if isinstance(value, dict):
            return {place(k): walk(v) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v) for v in value]
        return place(value)
    copy = walk(json.loads(json.dumps(made)))
    command = (copy.get("run") or {}).get("command")
    if isinstance(command, list):
        copy["run"]["command"] = [
            FOLDER_NOT_NAMED if i and command[i - 1] == "--sandbox-read"
            else "--sandbox-read=" + FOLDER_NOT_NAMED if arg.startswith("--sandbox-read=")
            else arg for i, arg in enumerate(command)]
    for part in (copy.get("parts") or {}).values():
        sandbox = part.get("sandbox") if isinstance(part, dict) else None
        if isinstance(sandbox, dict) and sandbox.get("read"):
            sandbox["read"] = f"{len(sandbox['read'])} folder(s), not named in a shared copy"
    if outline:
        package, name, stub = (tuple(outline) + (None,))[:3]
        said = (copy.get("packages built") or {}).get(package) or {}
        if isinstance(said.get("toc"), dict):
            given = said["toc"].get("file")
            said["toc"]["file"] = name
            if stub:
                said["toc"]["stub"] = stub
            command = (copy.get("run") or {}).get("command")
            if isinstance(command, list):
                copy["run"]["command"] = [
                    name if arg == given else "--toc=" + name if arg == f"--toc={given}"
                    else arg for arg in command]
    copy["shared copy"] = ("packed into an archive: paths shown from the project's folder or "
                           "from ~/, or as they are under the system's own folders, any other "
                           "not named, and --sandbox-read's folders counted, not named")
    return copy

#!/usr/bin/env python3
"""
run-archive-tests.py -- check bin/pack-project.py and bin/unpack-project.py:
what a project archive holds and what packing refuses, the bag and the
crate it makes, checking and extracting one, and what extracting refuses
of an archive someone else made.

    python3 tests/run-archive-tests.py

Packing, checking, and extracting need Python and PyYAML alone, and a
case holds the scripts to that. Building an extracted archive needs
Pandoc, and replicating one a sandbox (bubblewrap or Landlock), which
the replication case skips without. Where bagit-python is installed, it checks the bags packing
makes and makes one for extracting; where rocrate-validator is, with its
cache warmed (rocrate-validator cache warm, which needs the network
once), it checks the crates against RO-Crate 1.3, and a crate of a
build against Process Run Crate 0.6 where it knows it (0.14.0 on).
Each skips without them; docs/installation.md (Requirements) says how to install both.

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
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

import yaml

os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
sys.path.insert(0, os.path.join(ROOT, "lib"))
import archives  # noqa: E402
import bags  # noqa: E402
import buildrecord  # noqa: E402
import crate  # noqa: E402

from checkprint import RAISED, print, why  # noqa: A004,E402
import parallel  # noqa: E402

EPOCH = "1764000000"          # 2025-11-24, a moment the suite's packing is dated by
SKIPS = []


def skip(reason):
    SKIPS.append(reason)
    return None


def run(script, *arguments, cwd=None, env=None):
    extra = ["--no-sandbox", "--quick"] if script == "convert.py" else \
        ["--no-sandbox"] if script in ("build-epub.py", "build-pdf.py", "build-cartridge.py") \
        else []
    return subprocess.run([sys.executable, os.path.join(BIN, script)] + extra + list(arguments),
                          capture_output=True, text=True, cwd=cwd, env=env)


def epoch_env(**more):
    env = dict(os.environ, SOURCE_DATE_EPOCH=EPOCH)
    env.update(more)
    return env


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


PROJECT = """project:
  identifier: org.example.econ
  version: "1.2"
  title: Principles of Economics
  description: A short book on markets.
  authors: [{name: Ann Lee, orcid: "0000-0002-1825-0097"}, Bo Chen]
  publisher: {name: Shepherd University}
  license: CC-BY-4.0
  keywords: [economics, markets]
  include: [README.md, "notes/*.txt"]
  parts:
    book: {kind: book}
    data: {kind: files, title: The survey's responses, license: CC0-1.0}
"""


def book(folder, project=PROJECT):
    """A small project: two pages, a sidecar, a files part, and the files
    project.include names."""
    write(os.path.join(folder, "project.yaml"), project)
    write(os.path.join(folder, "src", "book", "01 Intro.md"), "# Intro\n\nHello, **world**.\n")
    write(os.path.join(folder, "src", "book", "02-markets.md"), "# Markets\n\nSupply.\n")
    write(os.path.join(folder, "sidecars", "book", "bare-links.csv"), "Page,Link,Text\n")
    write(os.path.join(folder, "src", "data", "responses.csv"), "id,answer\n1,yes\n")
    write(os.path.join(folder, "README.md"), "Read me.\n")
    write(os.path.join(folder, "notes", "adapting.txt"), "Notes for adapters.\n")
    write(os.path.join(folder, "notes", "draft.md"), "Not a .txt: not included.\n")
    return folder


def archive_of(folder):
    found = os.path.join(folder, "output", "archives")
    names = sorted(os.listdir(found)) if os.path.isdir(found) else []
    return os.path.join(found, names[0]) if len(names) == 1 else None


def members(path):
    with zipfile.ZipFile(path) as z:
        return [i.filename for i in z.infolist()]


def fail(shown):
    """False, with what a check found shown under it, so that a failure
    says why."""
    print("        " + str(shown))
    return False


def but_landlocks(said):
    """said without the warning a packing gives where Landlock stands in for
    bubblewrap (sandbox.landlock_warning), word for word, so that a check
    that a project is packed with no warning holds there too: that one is
    of the machine. Any other warning is left."""
    import sandbox
    kind, why = sandbox.available()
    if kind != "landlock":
        return said
    return said.replace(sandbox.landlock_warning(
        why, "the project's pages and files are read", browser=False), "")


def member(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read(name)


def graph_of(path, top):
    made = json.loads(member(path, f"{top}/data/{crate.NAME}").decode("utf-8"))
    return {e["@id"]: e for e in made["@graph"]}


def bagit_valid(folder):
    try:
        import bagit
    except ImportError:
        return skip("bagit-python not installed (docs/installation.md, Requirements); a bag "
                    "isn't checked by it")
    try:
        bagit.Bag(folder).validate()
        return True
    except Exception as exc:          # bagit's BagValidationError and the rest
        print(f"    bagit-python: {exc}")
        return False


def validator(folder, profile="ro-crate-1.3", rules="RO-Crate 1.3"):
    """rocrate-validator's verdict on the crate in folder, against a
    profile it knows (RO-Crate 1.3 unless told), or None (a skip) where it
    isn't installed, doesn't know the profile, or can't reach the contexts
    it checks with."""
    tool = shutil.which("rocrate-validator")
    if not tool:
        return skip("rocrate-validator not installed (docs/installation.md, Requirements); "
                    f"the crate isn't checked against {rules}'s rules")
    if profile != "ro-crate-1.3":
        listing = subprocess.run([tool, "--disable-color", "profiles", "list"],
                                 capture_output=True, text=True, timeout=600,
                                 env=dict(os.environ, COLUMNS="250"))
        if profile not in listing.stdout:
            return skip(f"this rocrate-validator doesn't know {rules} (0.14.0 and later do); "
                        f"the crate isn't checked against its rules by it")
    done = subprocess.run([tool, "-y", "--disable-color", "validate", "-p", profile,
                           "--skip-availability-check", folder],
                          capture_output=True, text=True, timeout=600)
    said = done.stdout + done.stderr
    if "ProxyError" in said or "ConnectionError" in said or "Max retries" in said:
        return skip("rocrate-validator can't fetch RO-Crate's context here (rocrate-validator "
                    "cache warm, with the network, fills its cache); the crate isn't checked "
                    f"against {rules}'s rules")
    if done.returncode != 0:
        print("    " + "\n    ".join(said.strip().splitlines()[-15:]))
    return done.returncode == 0


def listed(value):
    """A crate's value as a list: RO-Crate 1.3 gives a list of one as its
    value."""
    return value if isinstance(value, list) else [] if value is None else [value]


def unzip(path, into):
    with zipfile.ZipFile(path) as z:
        z.extractall(into)
    return into


# -- cases ---------------------------------------------------------------------

def case_pack_and_extract(work):
    """The usual case: a project packed, its bag and crate, packed again,
    checked, extracted, and built."""
    folder = book(os.path.join(work, "econ"))
    packed = run("pack-project.py", "-d", folder, env=epoch_env())
    path = archive_of(folder)
    names = members(path) if path else []
    top = "econ-1.2"
    loose = unzip(path, os.path.join(work, "loose")) if path else None
    first = digest(path) if path else None
    again = run("pack-project.py", "-d", folder, env=epoch_env())
    second = digest(path) if path else None
    plain = run("pack-project.py", "-d", folder)
    third = digest(path) if path else None
    import yaml
    kept = yaml.safe_load(read(os.path.join(folder, "ti-archive.yaml")))
    inside = yaml.safe_load(member(path, f"{top}/data/ti-archive.yaml")) if path else {}
    graph = graph_of(path, top) if path else {}
    root = graph.get("./", {})
    checked = run("unpack-project.py", "--check", path or "-")
    out = os.path.join(work, "out")
    os.makedirs(out)
    extracted = run("unpack-project.py", path or "-", cwd=out)
    made = os.path.join(out, top)
    twice = run("unpack-project.py", path or "-", cwd=out)
    built = run("convert.py", "-d", made)
    record = read(os.path.join(made, "output", "ti-build.yaml")) \
        if os.path.isfile(os.path.join(made, "output", "ti-build.yaml")) else ""
    return [
        ("pack-project.py packs the project into output/archives/econ-1.2.tiproj",
         lambda: packed.returncode == 0 and path is not None
         and os.path.basename(path) == "econ-1.2.tiproj"),
        ("the archive is one folder named after it, holding a bag: bagit.txt, bag-info.txt, "
         "and SHA-256 and SHA-512 manifests and tag manifests",
         lambda: all(n.startswith(top + "/") for n in names)
         and {f"{top}/{t}" for t in ("bagit.txt", "bag-info.txt", "manifest-sha256.txt",
                                     "manifest-sha512.txt", "tagmanifest-sha256.txt",
                                     "tagmanifest-sha512.txt")} <= set(names)),
        ("its data/ holds the settings, the pages, the sidecar, the files part, the files "
         "project.include names, the manifest, and the crate, and nothing of output/",
         lambda: {f"{top}/data/{n}" for n in (
             "project.yaml", "src/book/01 Intro.md", "src/book/02-markets.md",
             "sidecars/book/bare-links.csv", "src/data/responses.csv", "README.md",
             "notes/adapting.txt", "ti-archive.yaml", crate.NAME)} <= set(names)
         and not any("/data/output/" in n or n.endswith("notes/draft.md") for n in names)),
        ("bagit-python finds the bag valid",
         lambda: bagit_valid(os.path.join(loose, top))),
        ("the project's own check finds the bag valid and the manifest its files'",
         lambda: checked.returncode == 0 and "valid project archive" in checked.stdout),
        ("the manifest at the project's top records what the archive's does, the release's "
         "day among it",
         lambda: kept["digests"]["inputs"] == inside["digests"]["inputs"]
         and kept["project"]["published"] == "2025-11-24"
         and inside["project"]["published"] == "2025-11-24"),
        ("the files project.include names are in the manifest as extra, outside the inputs",
         lambda: {f["path"]: f["role"] for f in inside["files"]}.get("README.md") == "extra"
         and {f["path"]: f["role"] for f in inside["files"]}.get("notes/adapting.txt")
         == "extra"),
        ("packed twice, the archive is the same bytes; without SOURCE_DATE_EPOCH too, the "
         "release's day dating it",
         lambda: again.returncode == 0 and plain.returncode == 0
         and first == second == third),
        ("a list of one is given as its value, as RO-Crate 1.3 recommends",
         lambda: isinstance(root.get("publisher"), dict) and isinstance(root.get("author"), list)),
        ("the crate's root is the book: a Dataset, a LearningResource, and a Book, with its "
         "name, description, day, license's deed, and version",
         lambda: {"Dataset", "LearningResource", "Book"} <= set(root.get("@type", []))
         and root.get("name") == "Principles of Economics"
         and root.get("datePublished") == "2025-11-24"
         and root.get("license") == {"@id": "https://creativecommons.org/licenses/by/4.0/"}
         and root.get("version") == "1.2"),
        ("an author with an ORCID iD is known by it, and the publisher is an Organization",
         lambda: {"@id": "https://orcid.org/0000-0002-1825-0097"} in listed(root.get("author"))
         and graph.get(root.get("publisher", {}).get("@id"), {}).get("@type")
         == "Organization"),
        ("a file is a File, its @id its path percent-encoded, with its type and size",
         lambda: graph.get("src/book/01%20Intro.md", {}).get("@type") == "File"
         and graph["src/book/01%20Intro.md"]["encodingFormat"] == "text/markdown"
         and graph["src/book/01%20Intro.md"]["contentSize"] == "27"),
        ("the files part is a Dataset of its own, with its title, its license, and its files",
         lambda: graph.get("src/data/", {}).get("@type") == "Dataset"
         and graph["src/data/"]["name"] == "The survey's responses"
         and {"@id": "src/data/responses.csv"} in listed(graph["src/data/"]["hasPart"])
         and graph["src/data/"]["license"]["@id"].endswith("/publicdomain/zero/1.0/")),
        ("the crate's own check finds every file it names, and nothing amiss",
         lambda: crate.check(os.path.join(loose, top, "data")) == ([], [])),
        ("rocrate-validator finds the crate conforms to RO-Crate 1.3",
         lambda: validator(os.path.join(loose, top, "data"))),
        ("unpack-project.py extracts the project into a folder named after the archive, "
         "laid out as it was, its manifest at the top",
         lambda: extracted.returncode == 0
         and os.path.isfile(os.path.join(made, "src", "book", "01 Intro.md"))
         and os.path.isfile(os.path.join(made, "ti-archive.yaml"))
         and not os.path.exists(os.path.join(made, "bagit.txt"))),
        ("extracting again over that folder is refused, and changes nothing",
         lambda: twice.returncode == 1 and "isn't an empty folder" in twice.stderr),
        ("the extracted project builds as the release its manifest records",
         lambda: built.returncode == 0 and "the release it records" in record),
    ]


def case_release_day(work):
    """A release's day, recorded when it's first packed, dates each build
    of that release where project.published isn't set, on a later day
    too: the EPUB's date, the cartridge's publisher's date, and the
    copyright line's year, in the EPUB and on the HTML verso; so does
    build-epub.py or build-cartridge.py run by hand. A draft of it and a
    new version are dated by the day they're built."""
    later = "1768435200"            # 2026-01-15
    folder = book(os.path.join(work, "dated"), PROJECT + (
        "  copyright: {holder: Ann Lee}\n"
        "  contents: [{generate: verso}, 01-Intro, 02-markets]\n"))
    write(os.path.join(folder, "conversion.yaml"),
          "targets:\n  html:\n    format: html\n  epub:\n    format: epub3\n")
    write(os.path.join(folder, "packaging.yaml"),
          "targets:\n  cartridge:\n    format: common-cartridge\n")
    packed = run("pack-project.py", "-d", folder, env=epoch_env())

    def build(*arguments):
        done = run("convert.py", "-d", folder, *arguments, env=epoch_env(SOURCE_DATE_EPOCH=later))
        out = os.path.join(folder, "output")
        found = os.path.join(out, "epub")
        made = [n for n in (sorted(os.listdir(found)) if os.path.isdir(found) else [])
                if n.endswith(".epub")]
        opf = ""
        if len(made) == 1:
            with zipfile.ZipFile(os.path.join(found, made[0])) as z:
                opf = z.read("EPUB/content.opf").decode("utf-8")
        date = re.search(r"<dc:date[^>]*>([^<]*)</dc:date>", opf)
        rights = re.search(r"<dc:rights[^>]*>([^<]*)</dc:rights>", opf)
        verso = os.path.join(out, "html", "verso.html")
        line = re.search(r"Copyright[^<]*Ann Lee", read(verso)) if os.path.isfile(verso) else None
        manifest = os.path.join(out, "packages", "cartridge", "imsmanifest.xml")
        dated = re.search(r"<lomimscc:dateTime>([^<]*)<", read(manifest)) \
            if os.path.isfile(manifest) else None
        return (done, date.group(1) if date else "", rights.group(1) if rights else "",
                line.group(0) if line else "", dated.group(1) if dated else "")
    released, released_date, released_rights, released_line, released_lms = build()

    def by_hand():
        """build-epub.py and build-cartridge.py run by hand, on a later day."""
        out = os.path.join(folder, "output")
        for found in (os.path.join(out, "epub"), os.path.join(out, "packages")):
            shutil.rmtree(found, ignore_errors=True)
        epub = run("build-epub.py", "-d", folder, env=epoch_env(SOURCE_DATE_EPOCH=later))
        lms = run("build-cartridge.py", "-d", folder, env=epoch_env(SOURCE_DATE_EPOCH=later))
        found = os.path.join(out, "epub")
        made = [n for n in (sorted(os.listdir(found)) if os.path.isdir(found) else [])
                if n.endswith(".epub")]
        opf, text = "", ""
        if len(made) == 1:
            with zipfile.ZipFile(os.path.join(found, made[0])) as z:
                opf = z.read("EPUB/content.opf").decode("utf-8")
                text = " ".join(z.read(n).decode("utf-8") for n in z.namelist()
                                if n.endswith(".xhtml"))
        date = re.search(r"<dc:date[^>]*>([^<]*)</dc:date>", opf)
        manifest = os.path.join(out, "packages", "cartridge", "imsmanifest.xml")
        dated = re.search(r"<lomimscc:dateTime>([^<]*)<", read(manifest)) \
            if os.path.isfile(manifest) else None
        return (epub, lms, date.group(1) if date else "", dated.group(1) if dated else "",
                "Built from the inputs of the release its manifest records" in text)
    hand_epub, hand_lms, hand_date, hand_dated, hand_named = by_hand()
    drafted, drafted_date, _, drafted_line, drafted_lms = build("--draft")
    with open(os.path.join(folder, "project.yaml"), encoding="utf-8") as fh:
        settings = fh.read()
    write(os.path.join(folder, "project.yaml"), settings.replace('"1.2"', '"1.3"'))
    revised, revised_date, revised_rights, _, revised_lms = build()
    _, _, unreleased_date, unreleased_dated, unreleased_named = by_hand()
    import yaml
    kept = yaml.safe_load(read(os.path.join(folder, "ti-archive.yaml")))
    return [
        ("packed with project.published unset, the manifest records the day first packed",
         lambda: packed.returncode == 0 and kept["project"]["published"] == "2025-11-24"
         or fail(packed.stderr[-400:])),
        ("a build of that release on a later day dates its EPUB and its cartridge's "
         "publisher by the release's day, and the copyright line takes its year, in the "
         "EPUB and on the HTML verso",
         lambda: released.returncode == 0 and released_date.startswith("2025-11-24")
         and released_lms == "2025-11-24"
         and "2025" in released_rights and "2026" not in released_rights
         and released_line == "Copyright 2025 Ann Lee"
         or fail((released.stderr[-400:], released_date, released_lms, released_rights,
                  released_line))),
        ("build-epub.py and build-cartridge.py run by hand on a later day date the "
         "release by its day too, and its production statement names the release's inputs",
         lambda: hand_epub.returncode == 0 and hand_lms.returncode == 0
         and hand_date.startswith("2025-11-24") and hand_dated == "2025-11-24" and hand_named
         or fail((hand_epub.stderr[-400:], hand_lms.stderr[-400:], hand_date, hand_dated,
                  hand_named))),
        ("run by hand on a new version, which no manifest records, they date it by the day "
         "it's built",
         lambda: unreleased_date.startswith("2026-01-15")
         and unreleased_dated.startswith("2026-01-15") and not unreleased_named
         or fail((unreleased_date, unreleased_dated, unreleased_named))),
        ("a draft of it is dated by the day it's built, its copyright line given no year",
         lambda: drafted.returncode == 0 and drafted_date.startswith("2026-01-15")
         and drafted_lms.startswith("2026-01-15") and drafted_line == "Copyright Ann Lee"
         or fail((drafted.stderr[-400:], drafted_date, drafted_lms, drafted_line))),
        ("and so is a new version, which no manifest records",
         lambda: revised.returncode == 0 and revised_date.startswith("2026-01-15")
         and revised_lms.startswith("2026-01-15") and "2025" not in revised_rights
         or fail((revised.stderr[-400:], revised_date, revised_lms, revised_rights))),
        ("the settings are left as they were: published is no setting the run wrote",
         lambda: "published" not in read(os.path.join(folder, "project.yaml"))),
    ]


def case_draft_status(work):
    """A draft build (--draft) says so on the verso where the colophon
    holds the production statement, and once where the verso holds it;
    an archive packed with its outputs calls the book a draft in its
    crate (creativeWorkStatus), and a release's Published."""
    folder = book(os.path.join(work, "status"), PROJECT + (
        "  contents: [{generate: verso}, 01-Intro, 02-markets, {generate: colophon}]\n"))
    write(os.path.join(folder, "conversion.yaml"), "targets:\n  html:\n    format: html\n")
    first = run("pack-project.py", "-d", folder, "-o", os.path.join(work, "first.tiproj"),
                env=epoch_env())
    line = "This copy is a draft, not a release."

    def page(name):
        path = os.path.join(folder, "output", "html", name + ".html")
        return read(path) if os.path.isfile(path) else ""

    def packed(name):
        target = os.path.join(work, name)
        done = run("pack-project.py", "-d", folder, "--with-outputs", "-o", target,
                   env=epoch_env())
        graph = graph_of(target, "status-1.2") if done.returncode == 0 else {}
        return done, graph.get("./", {}).get("creativeWorkStatus")
    drafted = run("convert.py", "-d", folder, "--draft", env=epoch_env())
    draft_verso, draft_colophon = page("verso"), page("colophon")
    draft_pack, draft_status = packed("draft.tiproj")
    released = run("convert.py", "-d", folder, env=epoch_env())
    release_verso = page("verso")
    release_pack, release_status = packed("release.tiproj")
    settings = read(os.path.join(folder, "project.yaml"))
    write(os.path.join(folder, "project.yaml"), settings.replace(", {generate: colophon}", ""))
    alone = run("convert.py", "-d", folder, "--draft", env=epoch_env())
    alone_verso = page("verso")
    return [
        ("packed, then built with --draft and without",
         lambda: first.returncode == drafted.returncode == released.returncode
         == alone.returncode == 0
         or fail((first.stderr + drafted.stderr + released.stderr + alone.stderr)[-1500:])),
        ("a draft's verso says so where the colophon holds the production statement, and "
         "the colophon says it too",
         lambda: line in draft_verso and "A draft, not a release" in draft_colophon
         or fail(draft_verso[-1500:])),
        ("a release's verso doesn't",
         lambda: release_verso and line not in release_verso
         and "draft" not in release_verso.lower() or fail(release_verso[-1500:])),
        ("a verso that holds the production statement says it once, in it",
         lambda: line not in alone_verso and alone_verso.count("A draft, not a release") == 1
         or fail(alone_verso[-1500:])),
        ("packed with its outputs, a draft's crate calls it a Draft and a release's "
         "Published",
         lambda: draft_pack.returncode == release_pack.returncode == 0
         and (draft_status, release_status) == ("Draft", "Published")
         or fail((draft_pack.stderr[-600:], release_pack.stderr[-600:], draft_status,
                  release_status))),
    ]


def case_pack_refusals(work):
    """What packing refuses, and the ways past each."""
    results = {}

    def attempt(label, project=PROJECT, change=None, *arguments):
        folder = book(os.path.join(work, label), project)
        if change:
            change(folder)
        results[label] = (folder, run("pack-project.py", "-d", folder, *arguments,
                                      env=epoch_env()))
    attempt("default", PROJECT.replace("org.example.econ", "book"))
    attempt("unversioned", PROJECT.replace('  version: "1.2"\n', ""))
    attempt("unlicensed", PROJECT.replace("  license: CC-BY-4.0\n", ""))
    attempt("unlicensed-part", PROJECT.replace("  license: CC-BY-4.0\n", "").replace(
        "    book: {kind: book}", "    book: {kind: book, license: CC-BY-4.0}").replace(
        ", license: CC0-1.0}", "}"))
    attempt("unlicensed-own", PROJECT.replace("  license: CC-BY-4.0\n", ""), None,
            "--include-restricted")
    attempt("missing", PROJECT.replace("[README.md,", "[README.md, LICENSE.txt,"))
    attempt("folder-link", PROJECT, lambda f: os.symlink(
        os.path.join(f, "notes"), os.path.join(f, "src", "book", "more")))
    attempt("file-link", PROJECT, lambda f: os.symlink(
        "02-markets.md", os.path.join(f, "src", "book", "03-again.md")))
    attempt("windows", PROJECT, lambda f: write(os.path.join(f, "src", "book", "aux.md"),
                                                "# Aux\n"))
    attempt("case", PROJECT, lambda f: write(os.path.join(f, "src", "book", "02-Markets.md"),
                                             "# Again\n"))
    attempt("inside", PROJECT, None, "-o", os.path.join(work, "inside", "elsewhere.tiproj"))
    attempt("repository", PROJECT, lambda f: [
        write(os.path.join(f, "src", "book", *name.split("/")), "dummy\n")
        for name in ("figs/HEAD", "figs/objects/keep", "figs/refs/keep")])
    attempt("instructions", PROJECT, lambda f: write(
        os.path.join(f, "src", "book", "notes", "CLAUDE.md"), "dummy\n"))
    attempt("decomposed", PROJECT, lambda f: write(
        os.path.join(f, "src", "book", "cafe\u0301.md"), "# Caf\u00e9\n"))
    nothing = os.path.join(work, "nothing")
    os.makedirs(os.path.join(nothing, "src", "book"))
    write(os.path.join(nothing, "src", "book", "a.md"), "# A\n")
    sample = run("pack-project.py", "-d", nothing)
    # A moment that names none stops it before it reads the project: no
    # project-sample.yaml written where there's no project.yaml.
    undated = os.path.join(work, "undated")
    os.makedirs(os.path.join(undated, "src", "book"))
    write(os.path.join(undated, "src", "book", "a.md"), "# A\n")
    soon = run("pack-project.py", "-d", undated, env=epoch_env(SOURCE_DATE_EPOCH="soon"))
    # A release changed under its version, then given a new one.
    folder = book(os.path.join(work, "changed"))
    first = run("pack-project.py", "-d", folder, env=epoch_env())
    write(os.path.join(folder, "src", "book", "02-markets.md"), "# Markets\n\nDemand.\n")
    changed = run("pack-project.py", "-d", folder, env=epoch_env())
    write(os.path.join(folder, "project.yaml"), PROJECT.replace('"1.2"', '"1.3"'))
    raised = run("pack-project.py", "-d", folder, env=epoch_env())

    def stopped(label, *words):
        done = results[label][1]
        return done.returncode != 0 and all(w in done.stderr for w in words) \
            and archive_of(results[label][0]) is None
    return [
        ("the default identifier is refused", lambda: stopped("default", "default, book")),
        ("a project with no version is refused", lambda: stopped("unversioned", "no version")),
        ("a project with no license isn't packed to share",
         lambda: stopped("unlicensed", "has no license", "--include-restricted")),
        ("nor is one whose part, a files part here, has none, rather than leaving it out",
         lambda: stopped("unlicensed-part", "parts.data has no license")),
        ("with --include-restricted it's packed, as a copy of the author's own, and said",
         lambda: results["unlicensed-own"][1].returncode == 0
         and "your own copy" in results["unlicensed-own"][1].stdout),
        ("a file project.include names that isn't there is refused, by name",
         lambda: stopped("missing", "LICENSE.txt", "isn't there")),
        ("a link to a folder is refused, an archive holding no links",
         lambda: stopped("folder-link", "src/book/more", "holds no links")),
        ("a link to a file inside the project is packed as the file",
         lambda: results["file-link"][1].returncode == 0
         and member(archive_of(results["file-link"][0]),
                    "file-link-1.2/data/src/book/03-again.md") == b"# Markets\n\nSupply.\n"),
        ("a name Windows can't hold is refused", lambda: stopped("windows", "aux.md", "Windows")),
        ("two names that differ only in case are refused",
         lambda: stopped("case", "02-Markets.md", "only in case")),
        ("a file named in another Unicode form, as macOS writes names, is packed under its "
         "name in NFC",
         lambda: results["decomposed"][1].returncode == 0
         and member(archive_of(results["decomposed"][0]),
                    "decomposed-1.2/data/src/book/caf\u00e9.md") == "# Caf\u00e9\n".encode()),
        ("an archive written inside the project, outside output/, is refused",
         lambda: stopped("inside", "inside the project")),
        ("a HEAD beside objects and refs, which unpacking would refuse the archive for, is "
         "refused here, by name",
         lambda: stopped("repository", "src/book/figs/HEAD", "repository")
         or fail(results["repository"][1].stderr[-400:])),
        ("a file a coding assistant takes for its instructions, which unpacking would "
         "refuse the archive for, is refused here, by name",
         lambda: stopped("instructions", "src/book/notes/CLAUDE.md", "coding assistant")
         or fail(results["instructions"][1].stderr[-400:])),
        ("a project with no project.yaml is refused, and given project-sample.yaml",
         lambda: sample.returncode != 0 and "project-sample.yaml" in sample.stderr
         and os.path.isfile(os.path.join(nothing, "project-sample.yaml"))),
        ("a SOURCE_DATE_EPOCH that names no moment stops it before it reads the project, "
         "writing nothing",
         lambda: soon.returncode != 0 and "SOURCE_DATE_EPOCH is 'soon'" in soon.stderr
         and sorted(os.listdir(undated)) == ["src"]),
        ("inputs changed under the version its manifest records are refused, naming the "
         "file and --new-version",
         lambda: first.returncode == 0 and changed.returncode != 0
         and "src/book/02-markets.md" in changed.stderr and "--new-version" in changed.stderr),
        ("given a new version, it's packed as a revision",
         lambda: raised.returncode == 0 and "revision" in raised.stdout
         and os.path.isfile(os.path.join(folder, "output", "archives", "changed-1.3.tiproj"))),
    ]


def case_no_permission(work):
    """If the user has no permission to read a file or folder that an
    archive would hold, pack-project.py stops and names it, and so do
    compare-projects.py and write-manifest.py. A run of convert.py prints a
    warning if the user can't read a file in upstream/, which the run has
    no use for. Root can read any file, so as root this case checks
    nothing."""
    if os.geteuid() == 0:
        return []
    folder = book(os.path.join(work, "econ"))
    write(os.path.join(folder, "src", "book", "data", "prices.csv"), "good,price\n")
    write(os.path.join(folder, "upstream", "notes", "letter.txt"), "dummy\n")
    other = book(os.path.join(work, "other"))

    def while_closed(path, *command):
        """(the exit status, standard error, and whether an archive was
        written) of a command run while the user can't open path."""
        path = os.path.join(folder, *path.split("/"))
        mode = os.stat(path).st_mode
        os.chmod(path, 0)
        try:
            done = run(*command, env=epoch_env())
        finally:
            os.chmod(path, mode)
        return done.returncode, done.stderr, archive_of(folder) is not None

    closed = ("src/book/data", "src/book", "sidecars/book", "upstream/notes",
              "src/book/02-markets.md", "sidecars/book/bare-links.csv")
    packed = {path: while_closed(path, "pack-project.py", "-d", folder) for path in closed}
    listed_only = os.path.join(folder, "src", "book", "data")
    os.chmod(listed_only, 0o400)        # its names can be listed, and no file in it opened
    half = run("pack-project.py", "-d", folder, env=epoch_env())
    os.chmod(listed_only, 0o755)
    compared = while_closed("src/book/data", "compare-projects.py", folder, other)
    recorded = while_closed("src/book/data", os.path.join(os.pardir, "util", "write-manifest.py"),
                            "-d", folder)
    shelf = os.path.join(work, "shelf")
    os.makedirs(shelf)
    os.chmod(shelf, 0o500)
    unwritten = run("pack-project.py", "-d", folder, "-o", os.path.join(shelf, "econ.tiproj"),
                    env=epoch_env())
    os.chmod(shelf, 0o755)
    released = run("pack-project.py", "-d", folder, env=epoch_env())
    built = while_closed("upstream/notes", "convert.py", "-d", folder)

    def says(done, path):
        return done[0] != 0 and f"{path} can't be read (Permission denied)" in done[1] \
            and "Traceback" not in done[1]
    return [
        ("if the user can't read a file or a folder that the archive would hold, "
         "pack-project.py stops, names it, and writes no archive",
         lambda: all(says(done, path) and not done[2] for path, done in packed.items())
         or fail(repr({path: (done[0], done[1][-200:], done[2]) for path, done in packed.items()
                       if not says(done, path) or done[2]}))),
        ("so too for a folder whose names the user can list, and none of whose files the user "
         "can open", lambda: half.returncode == 1
         and "src/book/data can't be read (Permission denied)" in half.stderr
         or fail(half.stderr[-300:])),
        ("compare-projects.py and write-manifest.py stop and name it",
         lambda: says(compared, "src/book/data") and says(recorded, "src/book/data")
         or fail(repr((compared, recorded)))),
        ("if the user can't write in the folder for the archive, pack-project.py stops and "
         "names it", lambda: unwritten.returncode == 1 and "Traceback" not in unwritten.stderr
         and "can't be written (Permission denied)" in unwritten.stderr
         or fail(unwritten.stderr[-400:])),
        ("a run of convert.py goes on if the user can't read a folder in upstream/, and warns "
         "that the project's files weren't compared with the ones ti-archive.yaml lists",
         lambda: released.returncode == 0 and built[0] == 0
         and "WARNING: upstream/notes can't be read (Permission denied), so this run didn't "
         "compare the project's files with the ones that ti-archive.yaml lists." in built[1]
         or fail(repr((released.stderr[-200:], built[0], built[1][-600:])))),
    ]


def case_output_path(work):
    """Where -o writes: .tiproj given to a name with no extension, another
    extension warned of, and only a project archive replaced, never
    another file, a folder, or a link."""
    folder = book(os.path.join(work, "econ"))
    away = os.path.join(work, "away")
    os.makedirs(away)
    bare = run("pack-project.py", "-d", folder, "-o", os.path.join(away, "econ"),
               env=epoch_env())
    zipped = run("pack-project.py", "-d", folder, "-o", os.path.join(away, "econ.zip"),
                 env=epoch_env())
    again = run("pack-project.py", "-d", folder, "-o", os.path.join(away, "econ.zip"),
                env=epoch_env())
    os.makedirs(os.path.join(away, "shelf"))
    into_folder = run("pack-project.py", "-d", folder, "-o", os.path.join(away, "shelf"),
                      env=epoch_env())
    slashed = run("pack-project.py", "-d", folder, "-o", os.path.join(away, "new") + "/",
                  env=epoch_env())
    notes = os.path.join(away, "notes.txt")
    write(notes, "Mine.\n")
    over_file = run("pack-project.py", "-d", folder, "-o", notes, env=epoch_env())
    other_zip = os.path.join(away, "photos.zip")
    with zipfile.ZipFile(other_zip, "w") as z:
        z.writestr("photos/a.jpg", b"not really")
    over_zip = run("pack-project.py", "-d", folder, "-o", other_zip, env=epoch_env())
    os.symlink(notes, os.path.join(away, "linked.tiproj"))
    over_link = run("pack-project.py", "-d", folder, "-o", os.path.join(away, "linked.tiproj"),
                    env=epoch_env())

    def refused(done, *words):
        return done.returncode != 0 and all(w in done.stderr for w in words) \
            and "Traceback" not in done.stderr
    return [
        ("a name with no extension is given .tiproj",
         lambda: bare.returncode == 0 and archives.is_project_archive(
             os.path.join(away, "econ.tiproj"))
         and not os.path.exists(os.path.join(away, "econ"))),
        ("one with another extension is written under it, and warned of",
         lambda: zipped.returncode == 0 and "WARNING" in zipped.stdout
         and "doesn't end in .tiproj" in zipped.stdout
         and archives.is_project_archive(os.path.join(away, "econ.zip"))),
        ("a project archive there is replaced",
         lambda: again.returncode == 0
         and archives.is_project_archive(os.path.join(away, "econ.zip"))),
        ("a folder is refused, with a message, nothing written in it",
         lambda: refused(into_folder, "is a folder", "econ-1.2.tiproj")
         and os.listdir(os.path.join(away, "shelf")) == []),
        ("and so is a name ending in a slash, no folder made",
         lambda: refused(slashed, "is a folder")
         and not os.path.exists(os.path.join(away, "new"))),
        ("a file there that isn't a project archive is refused, and left as it was",
         lambda: refused(over_file, "isn't a project archive")
         and open(notes, encoding="utf-8").read() == "Mine.\n"),
        ("a zip that isn't a project archive too",
         lambda: refused(over_zip, "isn't a project archive")
         and member(other_zip, "photos/a.jpg") == b"not really"),
        ("a link is refused, neither followed nor replaced",
         lambda: refused(over_link, "is a link")
         and os.path.islink(os.path.join(away, "linked.tiproj"))
         and open(notes, encoding="utf-8").read() == "Mine.\n"),
        ("and none leaves a file of its own beside the target",
         lambda: not [n for n in os.listdir(away) if n.startswith(".packing-")]),
    ]


def _edit_record(folder, change):
    """The build record in folder's output/ read, changed by change(made),
    and written back as a run writes it."""
    import yaml
    path = os.path.join(folder, "output", "ti-build.yaml")
    with open(path, encoding="utf-8") as fh:
        made = yaml.safe_load(fh)
    change(made)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(buildrecord.text(made))


def case_page_file_replicated(work):
    """A book whose PDF's page is the copy unpack-cnx.py writes for an
    OpenStax book, on A4 with its face named by its files: built at yes,
    packed with no warning of the book's, replicated at a replication's
    default, onlysafe, each output the same, and built from its archive at the
    default, its PDF made; the copy with a field off the page list warned
    of when packed, naming the field, and its replication at the default
    refused, as the warning says it may be."""
    import sandbox
    if sandbox.available()[0] is None:
        return [("a book with a page file, replicated at the default",
                 lambda: skip("no sandbox here (bubblewrap or Landlock), which a "
                              "replication always runs in"))]
    if not shutil.which("lualatex"):
        return [("a book with a page file, replicated at the default",
                 lambda: skip("LuaLaTeX isn't installed, which builds the PDF"))]
    from cnx import project as cnxproject
    os.makedirs(work)
    folder = book(os.path.join(work, "paged"))
    write(os.path.join(folder, "conversion.yaml"),
          "defaults:\n  pdf:\n    metadata: pdf-layout.yaml\n"
          "targets:\n  html: {format: html}\n  pdf: {format: pdf}\n")
    write(os.path.join(folder, "pdf-layout.yaml"),
          cnxproject.openstax_pdf_layout("unpack-cnx.py", "pl-nursing"))
    built = run("convert.py", "-d", folder, env=epoch_env())
    packed = run("pack-project.py", "-d", folder, env=epoch_env())
    archive = archive_of(folder)
    again = run("unpack-project.py", "--replicate", archive, "-o", "paged-again", cwd=work,
                env=epoch_env())
    into = os.path.join(work, "paged-built")
    # The archive's path first, before any option.
    from_archive = subprocess.run(
        [sys.executable, os.path.join(BIN, "convert.py"), archive or "missing.tiproj",
         "--into", into, "--quick"], capture_output=True, text=True, cwd=work, env=epoch_env())
    pdfs = sorted(os.listdir(os.path.join(into, "output", "pdf"))) \
        if os.path.isdir(os.path.join(into, "output", "pdf")) else []
    # The copy with LaTeX of its own, which the page list doesn't take.
    raw = os.path.join(work, "raw")
    shutil.copytree(folder, raw, ignore=shutil.ignore_patterns("output", "ti-archive.yaml"))
    with open(os.path.join(raw, "pdf-layout.yaml"), "a", encoding="utf-8") as fh:
        fh.write("header-includes: '\\usepackage{xcolor}'\n")
    raw_built = run("convert.py", "-d", raw, env=epoch_env())
    raw_packed = run("pack-project.py", "-d", raw, env=epoch_env())
    raw_again = run("unpack-project.py", "--replicate", archive_of(raw), "-o", "raw-again",
                    cwd=work, env=epoch_env())
    said = packed.stdout + packed.stderr
    raw_said = raw_packed.stdout + raw_packed.stderr
    return [
        ("built at yes with its PDF, and packed with no warning",
         lambda: built.returncode == 0 and packed.returncode == 0
         and "WARNING" not in but_landlocks(said)
         and "pdf/org.example.econ.pdf" in read(os.path.join(folder, "output", "ti-build.yaml"))
         or fail(built.stderr[-1500:] + said)),
        ("replicated at onlysafe, the default, each output the PDF among them the same",
         lambda: again.returncode == 0 and "Replicated: each of the" in again.stdout
         and "this one runs at --trust-latex onlysafe, which is stricter" in again.stdout
         or fail(again.stdout[-1500:] + again.stderr[-1500:])),
        ("built from its archive at the default, its PDF made",
         lambda: from_archive.returncode == 0 and pdfs == ["org.example.econ.pdf"]
         or fail(from_archive.stdout[-1000:] + from_archive.stderr[-1500:])),
        ("a copy with a field off the page list warned of when packed, naming the field, and "
         "its replication at the default refused, naming it",
         lambda: raw_built.returncode == 0 and raw_packed.returncode == 0
         and "pdf-layout.yaml: the field header-includes of the file defaults.pdf.metadata "
         "names" in raw_said and raw_again.returncode != 0
         and "the pdf.metadata file pdf-layout.yaml: the field header-includes"
         in raw_again.stdout + raw_again.stderr
         or fail(raw_built.stderr[-800:] + raw_said + raw_again.stdout[-800:]
                 + raw_again.stderr[-800:])),
    ]


def case_replication_trust(work):
    """How far a replication trusts the book's LaTeX, and packing's
    warnings where a build wouldn't be replicated as recorded: the record
    naming the level its build ran at and the preset; a build at yes of a
    book onlysafe takes made again at onlysafe, a replication's default,
    saying it changes nothing that build made, each output the same, and
    so too of an HTML book holding what onlysafe refuses, which packing
    warns of only for a PDF target; one of a LaTeX book, which onlysafe
    refuses, refused at the default and made again with --trust-latex yes,
    named as looser; --paranoid stopping a record with a PDF target, and
    one of a LaTeX book, before anything is built, in words of its own; a
    LaTeX book whose master latex.main names below its part's top warned
    of, and its replication said to be refusable, and refused;
    a record of --paranoid beside --active-content allow made again as it
    was built; packing warning of a level above a replication's where the
    project holds what that refuses, and of each option no replication passes
    (--trust-latexmkrc with a LaTeX book's latexmkrc,
    --allow-remote-pictures with a picture by URL, --sandbox-read), and of
    nothing for a build that replicates at the default; without Pandoc,
    a PDF's pages said to be unread and the archive packed, and an HTML
    book's not read at all; and --trust-latex without --replicate
    refused."""
    import sandbox
    if sandbox.available()[0] is None:
        return [("a replication's level and packing's warnings",
                 lambda: skip("no sandbox here (bubblewrap or Landlock), which a "
                              "replication always runs in"))]
    os.makedirs(work)
    import yaml

    def replicated(archive, *more):
        return run("unpack-project.py", "--replicate", archive, *more, cwd=work,
                   env=epoch_env())

    def record(folder):
        path = os.path.join(folder, "output", "ti-build.yaml")
        return yaml.safe_load(read(path)) or {} if os.path.isfile(path) else {}

    def built(name):
        return os.path.exists(os.path.join(work, name, "output", "html"))
    # A book onlysafe takes, built at yes, made again at the default.
    plain = book(os.path.join(work, "plain"))
    run("convert.py", "-d", plain, env=epoch_env())
    plain_record = record(plain)
    plain_packed = run("pack-project.py", "-d", plain, env=epoch_env())
    plain_again = replicated(archive_of(plain), "-o", "plain-again")
    plain_again_record = record(os.path.join(work, "plain-again"))
    # An HTML book holding what onlysafe refuses, which only TeX would
    # read: a page's raw LaTeX and formula, and a package's name at its
    # part's top. Made again at the default the same; warned of only once
    # its record names a PDF target.
    html = book(os.path.join(work, "html"))
    write(os.path.join(html, "src", "book", "02-markets.md"),
          "# Markets\n\nSupply.\n\n```{=latex}\n\\vspace{3in}\n```\n\n"
          "A formula: $\\mathbin{\\vcenter{x}}$.\n")
    write(os.path.join(html, "src", "book", "upquote.sty"), "\\ProvidesPackage{upquote}\n")
    run("convert.py", "-d", html, env=epoch_env())
    html_packed = run("pack-project.py", "-d", html, env=epoch_env())
    html_again = replicated(archive_of(html), "-o", "html-again")
    _edit_record(html, lambda m: m["parts"]["book"]["targets"].update(
        {"print": {"format": "pdf", "built": "yes"}}))
    html_pdf = run("pack-project.py", "-d", html, "-o", os.path.join(work, "html-pdf.tiproj"),
                   env=epoch_env())
    # A LaTeX book, built with latexmk settings of its own: refused at the
    # default, made again with --trust-latex yes, and stopped by --paranoid.
    texbook = book(os.path.join(work, "texbook"))
    for name in ("01 Intro.md", "02-markets.md"):
        os.remove(os.path.join(texbook, "src", "book", name))
    write(os.path.join(texbook, "src", "book", "book.tex"),
          "\\documentclass{article}\n\\begin{document}\n\\section{Intro}\nHello.\n"
          "\\end{document}\n")
    write(os.path.join(texbook, "src", "book", "latexmkrc"), "$pdf_mode = 4;\n")
    tex_built = run("convert.py", "-d", texbook, "--trust-latexmkrc", env=epoch_env())
    tex_packed = run("pack-project.py", "-d", texbook, env=epoch_env())
    tex_archive = archive_of(texbook)
    tex_refused = replicated(tex_archive, "-o", "tex-refused")
    tex_trusted = replicated(tex_archive, "--trust-latex", "yes", "-o", "tex-trusted")
    tex_paranoid = replicated(tex_archive, "--paranoid", "-o", "tex-paranoid")
    # A LaTeX book whose master latex.main names in a folder below its
    # part's top, built at yes for its HTML alone.
    notes = book(os.path.join(work, "notes"))
    for name in ("01 Intro.md", "02-markets.md"):
        os.remove(os.path.join(notes, "src", "book", name))
    write(os.path.join(notes, "conversion.yaml"), "defaults:\n  latex:\n    main: topics/one.tex\n")
    write(os.path.join(notes, "src", "book", "topics", "one.tex"),
          "\\documentclass{article}\n\\begin{document}\n\\section{One}\nHello.\n"
          "\\end{document}\n")
    notes_built = run("convert.py", "-d", notes, env=epoch_env())
    notes_packed = run("pack-project.py", "-d", notes, env=epoch_env())
    notes_again = replicated(archive_of(notes), "-o", "notes-again")
    # A record with a PDF target, stopped by --paranoid before it's built.
    pdf = book(os.path.join(work, "pdf"))
    run("convert.py", "-d", pdf, env=epoch_env())
    _edit_record(pdf, lambda m: m["parts"]["book"]["targets"].update(
        {"print": {"format": "pdf", "built": "yes"}}))
    run("pack-project.py", "-d", pdf, env=epoch_env())
    pdf_paranoid = replicated(archive_of(pdf), "--paranoid", "-o", "pdf-paranoid")
    # A picture by URL left as it is, and a folder shown to the sandbox.
    remote = book(os.path.join(work, "remote"))
    write(os.path.join(remote, "src", "book", "02-markets.md"),
          "# Markets\n\n![A chart of supply.](https://example.org/chart.png)\n")
    run("convert.py", "-d", remote, "--allow-remote-pictures", env=epoch_env())
    remote_record = record(remote)
    remote_packed = run("pack-project.py", "-d", remote, env=epoch_env())
    shown = book(os.path.join(work, "shown"))
    run("convert.py", "-d", shown, env=epoch_env())
    _edit_record(shown, lambda m: m["run"]["command"].extend(["--sandbox-read", "/srv/fonts"]))
    shown_packed = run("pack-project.py", "-d", shown, env=epoch_env())
    # --paranoid beside --active-content allow, of a page holding a script:
    # the replication passes both again, and refuses it where told to.
    scripted = book(os.path.join(work, "scripted"))
    write(os.path.join(scripted, "src", "book", "02-markets.md"),
          "# Markets\n\nSupply.\n\n```{=html}\n<script>var x = 1;</script>\n```\n")
    scripted_built = run("convert.py", "-d", scripted, "--paranoid", "--active-content", "allow",
                         env=epoch_env())
    run("pack-project.py", "-d", scripted, env=epoch_env())
    scripted_again = replicated(archive_of(scripted), "-o", "scripted-again")
    scripted_refused = replicated(archive_of(scripted), "--active-content", "refuse", "-o",
                                  "scripted-refused")
    # Without Pandoc on the path.
    tools = os.path.join(work, "tools")
    os.makedirs(tools)
    for program in ("bwrap", "true"):
        if shutil.which(program):
            os.symlink(shutil.which(program), os.path.join(tools, program))
    unread_archive = os.path.join(work, "unread.tiproj")
    unread = run("pack-project.py", "-d", html, "-o", unread_archive,
                 env=dict(epoch_env(), PATH=tools))
    html_unread = run("pack-project.py", "-d", plain, "-o", os.path.join(work, "plain.tiproj"),
                      env=dict(epoch_env(), PATH=tools))
    alone = run("unpack-project.py", "--trust-latex", "yes", archive_of(plain), cwd=work)
    tex_said = tex_packed.stdout + tex_packed.stderr
    return [
        ("the record names the level its build ran at, the preset, and the options looser "
         "than it",
         lambda: {k: (plain_record.get("run") or {}).get(k) for k in (
             "trust level", "preset", "looser than the preset")}
         == {"trust level": "yes", "preset": "none", "looser than the preset": []}
         or fail(repr(plain_record.get("run")))),
        ("a build at yes of a book onlysafe takes: no warning packing it, and made again at "
         "onlysafe, said, each output the same",
         lambda: plain_packed.returncode == 0 and "WARNING" not in plain_packed.stdout
         and plain_again.returncode == 0 and "Replicated: each of the" in plain_again.stdout
         and "NOTE: The recorded build ran at --trust-latex yes, and this one runs at "
         "--trust-latex onlysafe, which is stricter; the level holds only a PDF, a latex "
         "target, and a LaTeX book, and the recorded build made none, so it changes nothing "
         "this one builds." in plain_again.stdout
         and "--trust-latex onlysafe" in plain_again.stdout.split("Replicating")[1]
         .splitlines()[0]
         and (plain_again_record.get("run") or {}).get("trust level") == "onlysafe"
         or fail(plain_packed.stdout + plain_again.stdout[-1500:] + plain_again.stderr[-800:])),
        ("an HTML book holding what onlysafe refuses is packed without a warning and made "
         "again at onlysafe, each output the same; with a PDF target in its record, each "
         "thing is named, by its part",
         lambda: html_packed.returncode == 0 and "WARNING" not in html_packed.stdout
         and html_again.returncode == 0 and "Replicated: each of the" in html_again.stdout
         and "the recorded build made none" in html_again.stdout
         and html_pdf.returncode == 0
         and "the build made one of them in book; it refuses 3 thing(s)" in html_pdf.stdout
         and all(f"  src/book/{name}" in html_pdf.stdout
                 for name in ("02-markets.md: raw LaTeX, ", "02-markets.md: a formula, ",
                              "upquote.sty: "))
         or fail(html_packed.stdout + html_again.stdout[-1200:] + html_again.stderr[-600:]
                 + html_pdf.stdout + html_pdf.stderr)),
        ("packing a LaTeX book built at yes warns that onlysafe refuses it, naming its files "
         "and --trust-latex yes, and that its latexmk settings ran, and packs it",
         lambda: tex_built.returncode == 0 and tex_packed.returncode == 0
         and "WARNING: The build its record describes ran at --trust-latex yes" in tex_said
         # Each thing on a line of its own (projectpaths.lines).
         and re.search(r"for an archive you trust\. What onlysafe refuses:\n  \S", tex_said)
         and "unpack-project.py --replicate --trust-latex yes replicates it" in tex_said
         and "  src/book/book.tex: " in tex_said
         and "--trust-latexmkrc (src/book/latexmkrc, latexmk's settings" in tex_said
         or fail(tex_built.stderr[-800:] + tex_said)),
        ("the LaTeX book is refused at a replication's default, as the line at the start says "
         "it may be, and made again with --trust-latex yes, named as looser",
         lambda: tex_refused.returncode == 2
         and "The part is a LaTeX book" in tex_refused.stdout + tex_refused.stderr
         and "which is stricter" in tex_refused.stdout
         and tex_trusted.returncode == 0 and "Replicated: each of the" in tex_trusted.stdout
         and "WARNING: --trust-latex yes loosens a replication's default, which is "
         "--trust-latex onlysafe" in tex_trusted.stderr
         and "which is stricter" not in tex_trusted.stdout
         and "--trust-latexmkrc" in tex_trusted.stdout.split("Left out")[1].splitlines()[0]
         or fail(tex_refused.stdout[-1000:] + tex_refused.stderr[-800:]
                 + tex_trusted.stdout[-1000:] + tex_trusted.stderr[-800:])),
        ("a LaTeX book whose master latex.main names below its part's top, built for its HTML "
         "alone: packing warns that onlysafe refuses it, and a replication says it may be "
         "refused, and is",
         lambda: notes_built.returncode == 0 and notes_packed.returncode == 0
         and "the build made one of them in book;" in notes_packed.stdout
         and "  src/book/topics/one.tex: " in notes_packed.stdout
         and notes_again.returncode == 2
         and "the build is refused, and its outputs may differ" in notes_again.stdout
         and "The part is a LaTeX book (topics/one.tex)" in notes_again.stdout
         + notes_again.stderr
         or fail(notes_built.stderr[-600:] + notes_packed.stdout + notes_again.stdout[-1200:]
                 + notes_again.stderr[-600:])),
        ("--paranoid stops a record with a PDF target, and one of a LaTeX book, before "
         "anything is built, in words of its own",
         lambda: pdf_paranoid.returncode == 2
         and "needs TeX, for print, a PDF target, and --paranoid's --trust-latex no runs "
         "none" in pdf_paranoid.stderr
         and "--trust-latex onlymath or above runs TeX" in pdf_paranoid.stderr
         and "Nothing was built." in pdf_paranoid.stderr
         and "couldn't be made again" not in pdf_paranoid.stderr
         and "Replicating" not in pdf_paranoid.stdout and not built("pdf-paranoid")
         and tex_paranoid.returncode == 2
         and "for src/book/, a LaTeX book" in tex_paranoid.stderr
         and "--trust-latex yes runs a LaTeX book's own LaTeX" in tex_paranoid.stderr
         and not built("tex-paranoid")
         or fail(pdf_paranoid.stdout + pdf_paranoid.stderr + tex_paranoid.stderr)),
        ("the record counts a part's pictures by URL, and packing warns that "
         "--allow-remote-pictures isn't passed, and packs it",
         lambda: str(((remote_record.get("parts") or {}).get("book") or {})
                     .get("pictures by URL")) == "1"
         and remote_packed.returncode == 0
         and "WARNING: The build its record describes was made with what no replication "
         "passes" in remote_packed.stdout
         and "--allow-remote-pictures (1 picture(s) or media a page names by URL"
         in remote_packed.stdout
         and "can't be replicated as recorded" in remote_packed.stdout
         or fail(repr(remote_record.get("parts")) + remote_packed.stdout
                 + remote_packed.stderr)),
        ("a record of --paranoid beside --active-content allow, of a page holding a script, "
         "made again as it was built, and refused where the replication is given "
         "--active-content refuse",
         lambda: scripted_built.returncode == 0 and scripted_again.returncode == 0
         and "Replicated: each of the" in scripted_again.stdout
         and "--paranoid --active-content allow" in scripted_again.stdout.split(
             "Replicating")[1].splitlines()[0]
         and scripted_refused.returncode == 2
         and "hold what can run in a reader's browser" in scripted_refused.stderr
         or fail(scripted_built.stderr[-600:] + scripted_again.stdout[-1200:]
                 + scripted_again.stderr[-800:] + scripted_refused.stderr[-800:])),
        ("--sandbox-read is warned of, its folder never named",
         lambda: shown_packed.returncode == 0
         and "--sandbox-read (folders of the machine it built on" in shown_packed.stdout
         and "/srv/fonts" not in shown_packed.stdout + shown_packed.stderr
         or fail(shown_packed.stdout + shown_packed.stderr)),
        ("without Pandoc, a PDF's pages are said to be unread for the warning, and the "
         "archive packed; an HTML book's aren't read at all",
         lambda: unread.returncode == 0 and os.path.isfile(unread_archive)
         and "NOTE: The 2 page(s) of book weren't read for what a replication at "
         "--trust-latex onlysafe would refuse there" in unread.stdout
         and "Pandoc isn't on the path." in unread.stdout
         and html_unread.returncode == 0 and "weren't read" not in html_unread.stdout
         and "WARNING" not in html_unread.stdout
         or fail(unread.stdout + unread.stderr + html_unread.stdout)),
        ("--trust-latex without --replicate is refused",
         lambda: alone.returncode == 2 and "--trust-latex is for the build --replicate makes"
         in alone.stderr or fail(alone.stderr)),
    ]


def _packed_record(path, top):
    import yaml
    return yaml.safe_load(member(path, f"{top}/data/ti-build.yaml").decode("utf-8"))


def case_build_record(work):
    """The build record packed after a build: a copy made to travel; left
    out, and said, where it's of other inputs or of a run that failed;
    and the stops where the settings don't describe the build, with the
    options past them."""
    import yaml
    fake_home = os.path.join(work, "home")
    os.makedirs(fake_home)

    def project(label, project_text=PROJECT, *build_options):
        folder = book(os.path.join(work, label), project_text)
        done = run("convert.py", "-d", folder, *build_options, env=epoch_env())
        return folder, done
    # A build, its record packed.
    plain, built = project("plain")
    _edit_record(plain, lambda m: (
        m["parts"]["book"]["sandbox"].update(read=[os.path.join(fake_home, "fonts")]),
        m["latex"].update({"pdf": {"other files read": {
            os.path.join(fake_home, ".fonts", "mine.otf"): "ab" * 32,
            "/usr/share/fonts/truetype/a.ttf": "cd" * 32}}}),
        m["environment"].update({"OSFONTDIR": "/srv/rob-books/fonts"}),
        m["run"]["command"].extend(["--sandbox-read", "/srv/rob-books/tex",
                                    "--sandbox-read=/srv/rob-books/more"])))
    packed = run("pack-project.py", "-d", plain, env=epoch_env(HOME=fake_home))
    archive = archive_of(plain)
    checked = run("unpack-project.py", "--check", archive) if archive else None
    record = _packed_record(archive, "plain-1.2") if archive else {}
    record_text = member(archive, "plain-1.2/data/ti-build.yaml").decode("utf-8") \
        if archive else ""
    # A record of other inputs, and of a run that failed.
    stale, _ = project("stale")
    write(os.path.join(stale, "project.yaml"), PROJECT.replace('"1.2"', '"1.3"'))
    write(os.path.join(stale, "src", "book", "02-markets.md"), "# Markets\n\nDemand.\n")
    stale_packed = run("pack-project.py", "-d", stale, env=epoch_env())
    failed, _ = project("failed")
    _edit_record(failed, lambda m: m["run"].update({"exit status": "1"}))
    failed_packed = run("pack-project.py", "-d", failed, env=epoch_env())
    failed_toc = run("pack-project.py", "-d", failed, "--toc", "x.epub", env=epoch_env())
    # --require-record: past a record that's packed, and stopped by one
    # that isn't, and by none.
    failed_required = run("pack-project.py", "-d", failed, "--require-record", env=epoch_env())
    unbuilt = book(os.path.join(work, "unbuilt"), PROJECT)
    unbuilt_required = run("pack-project.py", "-d", unbuilt, "--require-record",
                           env=epoch_env())
    plain_required = run("pack-project.py", "-d", plain, "--require-record",
                         env=epoch_env(HOME=fake_home))
    # A build --allow-read let read outside the project.
    allowed, _ = project("allowed")
    _edit_record(allowed, lambda m: m["parts"]["book"].update(allow_read=["/opt/tex"]))
    allowed_packed = run("pack-project.py", "-d", allowed, env=epoch_env())
    # A build ordered by an outline, without contents.
    outlined, outline_built = project("outlined")
    source = os.path.join(work, "outline.md")
    write(source, "# Markets\n\nx\n\n# Intro\n\ny\n")
    subprocess.run(["pandoc", source, "-o", os.path.join(outlined, "outline.epub"),
                    "--metadata", "title=Outline"], check=True)
    write(os.path.join(work, "other.md"), "# Other\n")
    subprocess.run(["pandoc", os.path.join(work, "other.md"), "-o",
                    os.path.join(work, "other.epub"), "--metadata", "title=Other"], check=True)
    outline_built = run("convert.py", "-d", outlined, "--toc", "outline.epub", env=epoch_env())
    no_toc = run("pack-project.py", "-d", outlined, env=epoch_env())
    wrong_toc = run("pack-project.py", "-d", outlined, "--toc",
                    os.path.join(work, "other.epub"), env=epoch_env())
    with_toc = run("pack-project.py", "-d", outlined, "--toc",
                   os.path.join(outlined, "outline.epub"), env=epoch_env())
    outlined_archive = archive_of(outlined)
    outlined_check = run("unpack-project.py", "--check", outlined_archive) \
        if outlined_archive else None
    outlined_record = _packed_record(outlined_archive, "outlined-1.2") \
        if outlined_archive else {}
    top = "outlined-1.2"
    swapped = _repack(outlined_archive, os.path.join(work, "swapped.tiproj"), lambda n, d: (
        None if n is None else (n, open(os.path.join(work, "other.epub"), "rb").read())
        if n.endswith("ti-outline.epub") else (n, d))) if outlined_archive else None
    swapped = _repack(swapped, os.path.join(work, "swapped-valid.tiproj"),
                      lambda n, d: _rehash(n, d, top, swapped)) if swapped else None
    swapped_check = run("unpack-project.py", "--check", swapped) if swapped else None
    orphan = _repack(outlined_archive, os.path.join(work, "orphan.tiproj"), lambda n, d: (
        None if n is None or n.endswith("ti-build.yaml") else (n, d))) \
        if outlined_archive else None
    orphan = _repack(orphan, os.path.join(work, "orphan-valid.tiproj"),
                     lambda n, d: _rehash(n, d, top, orphan)) if orphan else None
    orphan_check = run("unpack-project.py", "--check", orphan) if orphan else None
    other_inputs = _repack(outlined_archive, os.path.join(work, "other-inputs.tiproj"),
                           lambda n, d: (None if n is None else (n, d.replace(
                               b'"digest": "sha256:', b'"digest": "sha256:0'))
                               if n.endswith("ti-build.yaml") else (n, d))) \
        if outlined_archive else None
    other_inputs = _repack(other_inputs, os.path.join(work, "other-inputs-valid.tiproj"),
                           lambda n, d: _rehash(n, d, top, other_inputs)) \
        if other_inputs else None
    other_inputs_check = run("unpack-project.py", "--check", other_inputs) \
        if other_inputs else None
    # A build --include-all-html placed pages in.
    all_html, _ = project("all-html")
    _edit_record(all_html, lambda m: next(iter(m["packages built"].values())).update(
        {"include all html": "yes", "placed": {"pages": "2", "added to chapters": "1"}}))
    all_without = run("pack-project.py", "-d", all_html, env=epoch_env())
    all_with = run("pack-project.py", "-d", all_html, "--include-all-html", env=epoch_env())
    plain_all = run("pack-project.py", "-d", plain, "--include-all-html", env=epoch_env())
    plain_toc = run("pack-project.py", "-d", plain, "--toc", os.path.join(work, "other.epub"),
                    env=epoch_env())

    def stopped(done, *words):
        return done.returncode != 0 and all(w in done.stderr for w in words) \
            and "Traceback" not in done.stderr
    return [
        ("a build that ended well", lambda: built.returncode == 0),
        ("packed after it, the archive holds its record, and says so",
         lambda: packed.returncode == 0 and "build's record" in packed.stdout
         and record.get("record") == "1"),
        ("the packed record is of the archive's inputs, and the archive checks valid",
         lambda: checked.returncode == 0 and record["inputs"]["digest"] == yaml.safe_load(
             member(archive, "plain-1.2/data/ti-archive.yaml").decode())["digests"]["inputs"]),
        ("in the packed record, a path under the home folder is shown from ~/, and the "
         "home folder is named nowhere",
         lambda: "~/.fonts/mine.otf" in record_text and fake_home not in record_text),
        ("and --sandbox-read's folders are counted, not named",
         lambda: record["parts"]["book"]["sandbox"]["read"].startswith("1 folder(s)")),
        ("nor named in the command line, and a path outside the project, the home folder, "
         "and the system's own folders is named nowhere, one under them as it is",
         lambda: "/srv/rob-books" not in record_text
         and record["run"]["command"][-3:] == [
             "--sandbox-read", buildrecord.FOLDER_NOT_NAMED,
             "--sandbox-read=" + buildrecord.FOLDER_NOT_NAMED]
         and record["environment"]["OSFONTDIR"] == buildrecord.OUTSIDE
         and "/usr/share/fonts/truetype/a.ttf" in record_text),
        ("the record says it's a shared copy, its software digest unchanged",
         lambda: "shared copy" in record and record["software digest"] == yaml.safe_load(
             open(os.path.join(plain, "output", "ti-build.yaml"), encoding="utf-8"))[
                 "software digest"]),
        ("the crate lists the record",
         lambda: "ti-build.yaml" in graph_of(archive, "plain-1.2")),
        ("a record of other inputs isn't packed, and a note says why",
         lambda: stale_packed.returncode == 0 and "other inputs" in stale_packed.stdout
         and "stale-1.3/data/ti-build.yaml" not in members(archive_of(stale))),
        ("nor is one of a run that failed",
         lambda: failed_packed.returncode == 0 and "exit status 1" in failed_packed.stdout
         and "failed-1.2/data/ti-build.yaml" not in members(archive_of(failed))),
        ("--toc with a record that won't be packed stops",
         lambda: stopped(failed_toc, "won't be packed")),
        ("--require-record packs a project whose record is packed",
         lambda: plain_required.returncode == 0 and "build's record" in plain_required.stdout),
        ("and stops one whose record would be left out, saying why",
         lambda: stopped(failed_required, "--require-record", "won't be packed",
                         "exit status 1")),
        ("and one with no record, packing nothing",
         lambda: stopped(unbuilt_required, "--require-record", "holds no build record")
         and archive_of(unbuilt) is None),
        ("a build --allow-read let read outside the project stops packing",
         lambda: stopped(allowed_packed, "--allow-read") and archive_of(allowed) is None),
        ("a build ordered by an outline", lambda: outline_built.returncode == 0),
        ("stops packing without --toc, naming it",
         lambda: stopped(no_toc, "ordered", "--toc") and "Nothing was packed" in no_toc.stderr),
        ("and with --toc naming another file, by its hash",
         lambda: stopped(wrong_toc, "SHA-256")),
        ("with the outline the build read, it's packed as ti-outline.epub, the record's "
         "command line and outline naming it so",
         lambda: with_toc.returncode == 0 and outlined_archive is not None
         and f"{top}/data/ti-outline.epub" in members(outlined_archive)
         and "ti-outline.epub" in outlined_record["run"]["command"]
         and next(iter(outlined_record["packages built"].values()))["toc"]["file"]
         == "ti-outline.epub"),
        ("and the archive checks valid", lambda: outlined_check.returncode == 0),
        ("an outline swapped for another, the bag's hashes made to match, is found",
         lambda: swapped_check.returncode == 1 and "ti-outline.epub" in swapped_check.stdout),
        ("an outline with no build record is found",
         lambda: orphan_check.returncode == 1 and "no build record" in orphan_check.stdout),
        ("a record changed to give other inputs, the bag's hashes made to match, is found",
         lambda: other_inputs_check.returncode == 1
         and "other inputs" in other_inputs_check.stdout),
        ("a build --include-all-html placed pages in stops packing without it",
         lambda: stopped(all_without, "--include-all-html")),
        ("and is packed with it", lambda: all_with.returncode == 0),
        ("--include-all-html where no build placed pages with it stops",
         lambda: stopped(plain_all, "no package's build did")),
        ("and --toc where no build ordered pages from an outline",
         lambda: stopped(plain_toc, "no package's build ordered pages")),
    ]


def _rehash(name, data, top, source):
    """A member of the bag at source rewritten so that its payload
    manifests give each payload file's hashes as it now is, and its tag
    manifests dropped, as a forger would make a changed bag valid."""
    if name is None:
        return []
    for algorithm in ("sha256", "sha512"):
        if name == f"{top}/manifest-{algorithm}.txt":
            lines = []
            with zipfile.ZipFile(source) as z:
                for member_name in sorted(z.namelist()):
                    if member_name.startswith(f"{top}/data/") and not member_name.endswith("/"):
                        content = z.read(member_name)
                        lines.append(f"{hashlib.new(algorithm, content).hexdigest()}  "
                                     f"{member_name[len(top) + 1:]}\n")
            return name, "".join(lines).encode("utf-8")
        if name.startswith(f"{top}/tagmanifest-"):
            return None
    return name, data


def case_replicate(work):
    """unpack-project.py --replicate: a build made again from the record
    its archive holds, in the sandbox, at the record's moment, each output
    the same; an outline's order kept; a record whose outputs or options
    aren't this build's, with the options that loosen what a run may do
    left out and named, and the record's text kept off the terminal as it
    is; an archive with no record, refused; and with --active-content refuse,
    a build made again only where nothing in it can run in a reader's
    browser."""
    import sandbox
    if sandbox.available()[0] is None:
        return [("a build made again from an archive",
                 lambda: skip("no sandbox here (bubblewrap or Landlock), which a "
                              "replication always runs in"))]
    os.makedirs(work)

    def replicated(archive, *more, cwd=work):
        # A moment and a setting of the person's own, which a replication
        # doesn't let stand in for the record's.
        return run("unpack-project.py", "--replicate", archive, *more, cwd=cwd,
                   env=epoch_env(SOURCE_DATE_EPOCH="1", OER_MEASURES="tight"))
    # A build, packed, made again: kept with -o, and in a folder deleted after.
    plain = book(os.path.join(work, "plain"))
    run("convert.py", "-d", plain, env=epoch_env())
    run("pack-project.py", "-d", plain, env=epoch_env())
    archive = archive_of(plain)
    kept = replicated(archive, "-o", "again")
    elsewhere = os.path.join(work, "elsewhere")
    os.makedirs(elsewhere)
    unkept = replicated(archive, cwd=elsewhere)
    import yaml
    again = os.path.join(work, "again", "output", "ti-build.yaml")
    again_record = yaml.safe_load(read(again)) if os.path.isfile(again) else {}
    # A build ordered by an outline.
    outlined = book(os.path.join(work, "outlined"))
    source = os.path.join(work, "outline.md")
    write(source, "# Markets\n\nx\n\n# Intro\n\ny\n")
    subprocess.run(["pandoc", source, "-o", os.path.join(outlined, "outline.epub"),
                    "--metadata", "title=Outline"], check=True)
    run("convert.py", "-d", outlined, "--toc", "outline.epub", env=epoch_env())
    run("pack-project.py", "-d", outlined, "--toc", os.path.join(outlined, "outline.epub"),
        env=epoch_env())
    outline_again = replicated(archive_of(outlined), "-o", "outline-again")
    order = read(os.path.join(work, "outline-again", "output", "packages", "cartridge",
                              "imsmanifest.xml")) if outline_again.returncode == 0 else ""
    # A record whose outputs aren't this build's, naming options that
    # loosen what a run may do, a setting that isn't plain, and software
    # with a terminal's control sequence in its name.
    other = book(os.path.join(work, "other"))
    run("convert.py", "-d", other, env=epoch_env())
    _edit_record(other, lambda m: (
        m["outputs"].update({"output/html/01-Intro.html": "0" * 64,
                             "output/html/gone\x1b[2J.html": "1" * 64}),
        m["run"]["command"].extend(["--sandbox-read", "/etc", "--latexmkrc=evil.rc",
                                    "--sandbox-env", "SSH_AUTH_SOCK", "--clean"]),
        m["environment"].update({"OER_PDF_VIA": "$(touch pwned)"}),
        m["tools"].update({"fake\x1b]0;title\x07": "1"})))
    run("pack-project.py", "-d", other, env=epoch_env())
    differs = replicated(archive_of(other))
    # A record of a build that let LaTeX read outside the project.
    outside = book(os.path.join(work, "outside"))
    run("convert.py", "-d", outside, env=epoch_env())
    _edit_record(outside, lambda m: m["run"]["command"].extend(["--allow-read", "/opt/tex"]))
    run("pack-project.py", "-d", outside, env=epoch_env())
    outside_archive = archive_of(outside)
    read_outside = replicated(outside_archive, "-o", "outside-again") if outside_archive \
        else None
    # No record, and --check with it.
    unbuilt = book(os.path.join(work, "unbuilt"))
    run("pack-project.py", "-d", unbuilt, env=epoch_env())
    no_record = replicated(archive_of(unbuilt))
    both = replicated(archive, "--check")
    # --active-content refuse: the plain build made again with it, and a build
    # whose page holds a script (one that only logs a word), packed without
    # it, refused with it.
    refusing = replicated(archive, "--active-content", "refuse", "-o", "refusing")
    scripted = book(os.path.join(work, "scripted"))
    write(os.path.join(scripted, "src", "book", "02-markets.md"),
          "# Markets\n\nSupply.\n\n```{=html}\n<script>console.log('success')</script>\n```\n")
    run("convert.py", "-d", scripted, env=epoch_env())
    run("pack-project.py", "-d", scripted, env=epoch_env())
    scripted_archive = archive_of(scripted)
    scripted_open = replicated(scripted_archive, "-o", "scripted-open") \
        if scripted_archive else None
    scripted_refused = replicated(scripted_archive, "--active-content", "refuse", "-o",
                                  "scripted-refused") if scripted_archive else None
    alone = run("unpack-project.py", "--active-content", "refuse", archive, cwd=work)
    said = differs.stdout + differs.stderr
    return [
        ("a build is made again from its archive, at the record's moment, in the sandbox, "
         "each output the same",
         lambda: kept.returncode == 0 and "Replicated: each of the" in kept.stdout
         and "at its moment (1764000000)" in kept.stdout
         and re.search(r"Converting in a sandbox|sandboxed with Landlock",
                       kept.stdout + kept.stderr)
         or fail(kept.stdout[-1500:] + kept.stderr[-1500:])),
        ("the option that loosened the recorded run is left out, and named",
         lambda: "Left out, since an archive may be someone else's" in kept.stdout
         and "--no-sandbox" in kept.stdout.split("Left out")[1].splitlines()[0]
         and "--no-sandbox" not in (again_record.get("run") or {}).get("command", [])
         or fail(kept.stdout[:800])),
        ("the person's own variables standing for a setting don't stand in for the record's",
         lambda: "OER_MEASURES" not in (again_record.get("environment") or {})
         or fail(repr(again_record.get("environment")))),
        ("without -o, the build is made in a folder deleted after",
         lambda: unkept.returncode == 0 and os.listdir(elsewhere) == []
         or fail(repr(os.listdir(elsewhere)) + unkept.stderr[-800:])),
        ("an outline's order is kept, from the outline the archive holds",
         lambda: outline_again.returncode == 0 and "--toc ti-outline.epub" in outline_again.stdout
         and order.find("02-markets") < order.find("01-Intro") or fail(
             outline_again.stdout[-1500:] + outline_again.stderr[-800:])),
        ("an output that isn't the record's, and one not built again, are named, and the run "
         "ends 1",
         lambda: differs.returncode == 1
         and "Different from the record's: output/html/01-Intro.html" in said
         and "Not built again: output/html/gone?[2J.html" in said
         and "Replicated in part" in said or fail(said[-2000:])),
        ("the options that loosen what a run may do, or change the project, are named, their "
         "values never",
         lambda: all(o in said for o in ("--sandbox-read", "--latexmkrc", "--sandbox-env",
                                         "--clean"))
         and not any(v in said for v in ("/etc", "evil.rc", "SSH_AUTH_SOCK"))
         and not os.path.exists(os.path.join(work, "pwned"))
         and "OER_PDF_VIA had a value this doesn't pass again" in said or fail(said[:1500])),
        ("the record's text reaches the terminal with no control character",
         lambda: "\x1b" not in said and "\x07" not in said
         and "tools.fake?]0;title?: (none) then, 1 now" not in said
         and "tools.fake?]0;title?: 1 then, (none) now" in said or fail(said[:2000])),
        ("a record of a build in which LaTeX read outside the project is refused, its folder "
         "not named and nothing built",
         lambda: read_outside is not None and read_outside.returncode == 2
         and "read outside the project" in read_outside.stderr
         and "/opt/tex" not in read_outside.stdout + read_outside.stderr
         and not os.path.exists(os.path.join(work, "outside-again", "output", "html"))
         or fail(repr(read_outside and (read_outside.stdout[-800:], read_outside.stderr)))),
        ("an archive with no build record has nothing to replicate",
         lambda: no_record.returncode == 2 and "holds no build record" in no_record.stderr
         or fail(no_record.stderr)),
        ("--check and --replicate together are refused",
         lambda: both.returncode == 2 and "give one" in both.stderr or fail(both.stderr)),
        ("--active-content refuse builds again with that option, and each output of a book with "
         "nothing that can run comes out the same",
         lambda: refusing.returncode == 0 and "--active-content refuse" in refusing.stdout.split(
             "Replicating")[1].splitlines()[0] and "Replicated: each of the" in refusing.stdout
         or fail(refusing.stdout[-1500:] + refusing.stderr[-800:])),
        ("a build whose page holds a script is made again without it, and refused with it, "
         "ending 2",
         lambda: scripted_open is not None and scripted_open.returncode == 0
         and scripted_refused.returncode == 2
         and "couldn't be made again" in scripted_refused.stderr
         and not os.path.exists(os.path.join(work, "scripted-refused", "output", "html",
                                             "02-markets.html"))
         or fail(repr(scripted_open and (scripted_open.returncode,
                                         scripted_refused.stdout[-800:],
                                         scripted_refused.stderr[-1200:])))),
        ("--active-content refuse without --replicate is refused",
         lambda: alone.returncode == 2 and "give it with --replicate" in alone.stderr
         or fail(alone.stderr)),
    ]


OUTPUTS_PROJECT = PROJECT + """  contents:
    - page: 01-Intro
    - page: 02-markets
    - generate: colophon
"""
TARGETS = "targets:\n  html: {format: html}\n  epub: {format: epub3}\n"


def _built(folder):
    """A book with a colophon, its pages and EPUB built."""
    book(folder, OUTPUTS_PROJECT)
    write(os.path.join(folder, "conversion.yaml"), TARGETS)
    run("convert.py", "-d", folder, env=epoch_env())
    return folder


def _outputs_changed(folder, path, software=False):
    """An output of folder's build changed after it, and the record made to
    give its new hash, as a build of other software would have made it;
    software: the record's TextbookImprover digest another too."""
    full = os.path.join(folder, *path.split("/"))
    with open(full, "a", encoding="utf-8") as fh:
        fh.write("<!-- built by other software -->\n")
    _edit_record(folder, lambda m: (
        m["outputs"].update({path: digest(full)}),
        m["textbookimprover"].update({"digest": "0" * 64}) if software else None))


def case_outputs(work):
    """pack-project.py --with-outputs: the build's outputs and reports,
    each the file its record lists, outside the inputs digest, never the
    run's own work or the marker; a crate that describes the build as a
    Process Run Crate, naming who ran it only when given, with the EPUB's
    accessibility claims; refused where an output isn't the build's;
    extracted with its outputs; and replicated, each output that differs
    left as the archive holds it and as built again, the colophon set
    aside where the software differs."""
    import sandbox
    os.makedirs(work)
    plain = _built(os.path.join(work, "plain"))
    run("pack-project.py", "-d", plain, "-o", os.path.join(work, "source.tiproj"),
        env=epoch_env())
    packed = run("pack-project.py", "-d", plain, "--with-outputs", "--built-by", "Ann Lee",
                 "--built-by-orcid", "0000-0002-1825-0097", env=epoch_env())
    archive = archive_of(plain)
    top = "plain-1.2"
    names = members(archive) if archive else []
    import yaml
    manifest = yaml.safe_load(member(archive, f"{top}/data/ti-archive.yaml").decode("utf-8")) \
        if archive else {}
    source = yaml.safe_load(member(os.path.join(work, "source.tiproj"),
                                   f"{top}/data/ti-archive.yaml").decode("utf-8"))
    roles = {f["path"]: f["role"] for f in manifest.get("files", [])}
    graph = graph_of(archive, top) if archive else {}
    action = graph.get("#build", {})
    tool = graph.get((action.get("instrument") or {}).get("@id"), {})
    epub = graph.get("output/epub/org.example.econ.epub", {})
    unpacked = os.path.join(work, "unpacked")
    if archive:
        unzip(archive, unpacked)
    checked = run("unpack-project.py", "--check", archive) if archive else None
    verdict = validator(os.path.join(unpacked, top, "data")) if archive else False
    run_verdict = (validator(os.path.join(unpacked, top, "data"), "process-run-crate-0.6",
                             "Process Run Crate 0.6") if archive else False)
    # Without --built-by, no agent.
    anyone = _built(os.path.join(work, "anyone"))
    run("pack-project.py", "-d", anyone, "--with-outputs", env=epoch_env())
    anyone_graph = graph_of(archive_of(anyone), "anyone-1.2") if archive_of(anyone) else {}
    # Refused: --built-by alone; an output changed since the build; no record.
    alone = run("pack-project.py", "-d", plain, "--built-by", "Ann Lee", "-o",
                os.path.join(work, "alone.tiproj"), env=epoch_env())
    no_name = run("pack-project.py", "-d", plain, "--with-outputs", "--built-by-orcid",
                  "0000-0002-1825-0097", "-o", os.path.join(work, "no-name.tiproj"),
                  env=epoch_env())
    mistyped = run("pack-project.py", "-d", plain, "--with-outputs", "--built-by", "Ann Lee",
                   "--built-by-orcid", "0000-0002-1825-0098", "-o",
                   os.path.join(work, "mistyped.tiproj"), env=epoch_env())
    # Known by name alone without --built-by-orcid, even where it's an
    # author's name.
    named = _built(os.path.join(work, "named"))
    run("pack-project.py", "-d", named, "--with-outputs", "--built-by", "Ann Lee",
        env=epoch_env())
    named_graph = graph_of(archive_of(named), "named-1.2") if archive_of(named) else {}
    changed = _built(os.path.join(work, "changed"))
    with open(os.path.join(changed, "output", "html", "01-Intro.html"), "a") as fh:
        fh.write("<!-- edited -->")
    edited = run("pack-project.py", "-d", changed, "--with-outputs", env=epoch_env())
    unbuilt = book(os.path.join(work, "unbuilt"))
    no_record = run("pack-project.py", "-d", unbuilt, "--with-outputs", env=epoch_env())
    # A forged archive: its outputs, and no record of the build that made them.
    forged = os.path.join(work, "forged.tiproj")
    if archive:
        _repack(archive, forged + ".1", lambda n, d: None if n is None or n.endswith(
            "/data/ti-build.yaml") else (n, d))
        _repack(forged + ".1", forged, lambda n, d: _rehash(n, d, top, forged + ".1"))
    forged_check = run("unpack-project.py", "--check", forged) if archive else None
    # A forged record listing an output outside output/, which a replication
    # would otherwise copy from, or to.
    escaping = os.path.join(work, "escaping.tiproj")
    if archive:
        record = yaml.safe_load(member(archive, f"{top}/data/ti-build.yaml").decode("utf-8"))
        record["outputs"]["output/../../escaped.html"] = "0" * 64
        changed_record = buildrecord.text(record).encode("utf-8")
        _repack(archive, escaping + ".1", lambda n, d: None if n is None else (
            (n, changed_record) if n.endswith("/data/ti-build.yaml") else (n, d)))
        _repack(escaping + ".1", escaping, lambda n, d: _rehash(n, d, top, escaping + ".1"))
    escaping_check = run("unpack-project.py", "--check", escaping) if archive else None
    escaping_again = run("unpack-project.py", "--replicate", escaping, cwd=work) \
        if archive else None
    left_after_escaping = os.listdir(work)
    # Extracted: its outputs in output/, with a word.
    extracted = run("unpack-project.py", archive, "-o", os.path.join(work, "extracted")) \
        if archive else None
    results = [
        ("an archive with outputs holds the build's outputs and reports, with the role output, "
         "and not the run's own work, the marker, or an archive",
         lambda: packed.returncode == 0 and roles.get("output/html/01-Intro.html") == "output"
         and roles.get("output/epub/org.example.econ.epub") == "output"
         and roles.get("output/reports/book/metadata-stripped.csv") == "output"
         and not any(p.startswith(("output/work/", "output/archives/")) or "/." in p
                     for p in roles)
         and f"{top}/data/output/html/colophon.html" in names
         or fail(packed.stdout + packed.stderr + repr(sorted(roles)))),
        ("its inputs digest is a source archive's of the same project",
         lambda: manifest["digests"]["inputs"] == source["digests"]["inputs"]
         and manifest["digests"]["archive"] != source["digests"]["archive"]
         or fail(repr((manifest.get("digests"), source.get("digests"))))),
        ("it's a valid project archive",
         lambda: checked.returncode == 0 or fail(checked.stdout + checked.stderr)),
        ("its crate conforms to Process Run Crate 0.6, whose profile it describes, and "
         "mentions one CreateAction",
         lambda: graph["./"].get("conformsTo") == {"@id": crate.PROCESS}
         and "Profile" in listed(graph.get(crate.PROCESS, {}).get("@type"))
         and graph["./"].get("mentions") == {"@id": "#build"}
         and action.get("@type") == "CreateAction" or fail(repr((graph["./"], action)))),
        ("TextbookImprover is its instrument, by its commit, version, and repository, the "
         "programs it ran its requirements, each with an absolute @id and a version",
         lambda: tool.get("@type") == "SoftwareApplication"
         and tool.get("url") == crate.REPOSITORY and tool.get("version")
         and all(graph[r["@id"]].get("version") and r["@id"].startswith("https://")
                 for r in listed(tool.get("softwareRequirements"))
                 if r["@id"] in ("https://pandoc.org/", "https://pypi.org/project/PyYAML/"
                                 + graph.get(r["@id"], {}).get("version", "") + "/"))
         and any(r["@id"] == "https://pandoc.org/"
                 for r in listed(tool.get("softwareRequirements")))
         or fail(repr(tool))),
        ("the action's object is the inputs the run read, its result the outputs, its end "
         "the record's moment, and its agent who --built-by named",
         lambda: {"@id": "project.yaml"} in listed(action.get("object"))
         and {"@id": "src/book/01%20Intro.md"} in listed(action.get("object"))
         and {"@id": "output/html/01-Intro.html"} in listed(action.get("result"))
         and action.get("endTime") == "2025-11-24T16:00:00+00:00"
         and graph.get((action.get("agent") or {}).get("@id"), {}).get("name") == "Ann Lee"
         and "--no-sandbox" in action.get("description", "") or fail(repr(action))),
        ("with --built-by-orcid the agent is known by the ORCID iD, the one entity the book's "
         "author of that iD is; without it, by a name of its own",
         lambda: action.get("agent") == {"@id": "https://orcid.org/0000-0002-1825-0097"}
         and {"@id": "https://orcid.org/0000-0002-1825-0097"} in listed(graph["./"].get("author"))
         and sum(1 for e in graph.values() if e.get("name") == "Ann Lee") == 1
         and named_graph.get("#build", {}).get("agent") == {"@id": "#built-by"}
         or fail(repr((action.get("agent"), graph["./"].get("author"),
                       named_graph.get("#build"))))),
        ("--built-by-orcid without --built-by, and an iD whose check digit is wrong, are "
         "refused, packing nothing",
         lambda: no_name.returncode != 0 and "--built-by" in no_name.stderr
         and mistyped.returncode != 0 and "check digit" in mistyped.stderr
         and not os.path.exists(os.path.join(work, "no-name.tiproj"))
         and not os.path.exists(os.path.join(work, "mistyped.tiproj"))
         or fail(no_name.stderr + mistyped.stderr)),
        ("without --built-by the action names no agent",
         lambda: anyone_graph and "agent" not in anyone_graph.get("#build", {})
         or fail(repr(anyone_graph.get("#build")))),
        ("the EPUB's entity carries its accessibility claims",
         lambda: epub.get("accessMode") == "textual" and epub.get("accessibilityHazard")
         and listed(epub.get("accessibilityFeature")) or fail(repr(epub))),
        ("rocrate-validator finds its crate valid RO-Crate 1.3",
         lambda: verdict is not False or fail("rocrate-validator found problems")),
        ("and valid Process Run Crate 0.6, where it knows that profile",
         lambda: run_verdict is not False or fail("rocrate-validator found problems")),
        ("--built-by without --with-outputs, an output changed since the build, and a "
         "project with no build are each refused, packing nothing",
         lambda: alone.returncode != 0 and "--with-outputs" in alone.stderr
         and edited.returncode != 0 and "output/html/01-Intro.html" in edited.stderr
         and "isn't the file the build made" in edited.stderr
         and no_record.returncode != 0 and "no build record" in no_record.stderr
         and archive_of(changed) is None and archive_of(unbuilt) is None
         or fail(alone.stderr + edited.stderr + no_record.stderr)),
        ("a forged archive holding outputs and no record of their build isn't valid",
         lambda: forged_check.returncode == 1 and "no build record of that build" in
         forged_check.stdout or fail(forged_check.stdout + forged_check.stderr)),
        ("a forged record listing an output outside output/ isn't valid, and nothing is "
         "built or copied from it",
         lambda: escaping_check.returncode == 1 and "under output/" in escaping_check.stdout
         and escaping_again.returncode == 2 and not os.path.exists(os.path.join(
             os.path.dirname(work), "escaped.html"))
         and not any(n.endswith("-differences") or n.startswith(".replicating-")
                     for n in left_after_escaping)
         or fail(escaping_check.stdout + escaping_again.stderr)),
        ("extracted, its outputs are in output/, and it says a run won't write over them",
         lambda: extracted.returncode == 0 and os.path.isfile(os.path.join(
             work, "extracted", "output", "html", "01-Intro.html"))
         and "won't write over" in extracted.stdout or fail(extracted.stdout + extracted.stderr)),
    ]
    if sandbox.available()[0] is None:
        return results + [("an archive with outputs replicated",
                           lambda: skip("no sandbox here (bubblewrap or Landlock), which a "
                                        "replication always runs in"))]
    again = os.path.join(work, "again")
    os.makedirs(again)
    same = run("unpack-project.py", "--replicate", archive, cwd=again, env=epoch_env())
    left_after_same = os.listdir(again)
    # An output the archive holds as other software built it.
    other = _built(os.path.join(work, "other"))
    _outputs_changed(other, "output/html/01-Intro.html")
    run("pack-project.py", "-d", other, "--with-outputs", env=epoch_env())
    there = os.path.join(work, "there")
    os.makedirs(os.path.join(there, "other-1.2-differences"))
    blocked = run("unpack-project.py", "--replicate", archive_of(other), cwd=there,
                  env=epoch_env())
    differs = run("unpack-project.py", "--replicate", archive_of(other), cwd=again,
                  env=epoch_env())
    found = os.path.join(again, "other-1.2-differences")
    # Newer software: the colophon differs, and is set aside.
    newer = _built(os.path.join(work, "newer"))
    _outputs_changed(newer, "output/html/colophon.html", software=True)
    run("pack-project.py", "-d", newer, "--with-outputs", env=epoch_env())
    colophon = run("unpack-project.py", "--replicate", archive_of(newer), "--differences",
                   os.path.join(work, "newer-differences"), cwd=again, env=epoch_env())
    return results + [
        ("replicated, each output the same, and no copies left",
         lambda: same.returncode == 0 and "Replicated: each of the" in same.stdout
         and left_after_same == []
         or fail(same.stdout[-1500:] + same.stderr[-800:])),
        ("an output that differs is left as the archive holds it and as built again, and the "
         "run ends 1",
         lambda: differs.returncode == 1 and "output/html/01-Intro.html" in differs.stdout
         and "built by other software" in read(os.path.join(found, "archived", "html",
                                                            "01-Intro.html"))
         and "built by other software" not in read(os.path.join(found, "rebuilt", "html",
                                                                "01-Intro.html"))
         and sorted(os.listdir(found)) == ["archived", "rebuilt"]
         or fail(differs.stdout[-1500:] + differs.stderr[-800:])),
        ("a folder for the differences that's there already stops it before anything is built",
         lambda: blocked.returncode == 2 and "is there already" in blocked.stderr
         and "--differences" in blocked.stderr and not any(
             n.startswith(".replicating-") for n in os.listdir(there))
         or fail(blocked.stdout + blocked.stderr)),
        ("with other software the colophon, which names it, is set aside, and the run ends 0",
         lambda: colophon.returncode == 0
         and "Different only in the colophon" in colophon.stdout
         and "output/html/colophon.html" in colophon.stdout
         and "but for the colophon" in colophon.stdout
         and os.path.isfile(os.path.join(work, "newer-differences", "archived", "html",
                                         "colophon.html"))
         or fail(colophon.stdout[-1500:] + colophon.stderr[-800:])),
    ]


PAGE_LICENSES_PROJECT = PROJECT.replace(
    "    book: {kind: book}\n",
    "    book:\n"
    "      kind: book\n"
    "      license: CC-BY-SA-4.0\n"
    "      licenses:\n"
    "        - pages: ['0[12]-*']\n"
    "          title: Two Chapters\n"
    "          author: Cy Diaz\n"
    "          source: https://example.org/two\n"
    "          license: CC0-1.0\n"
    "        - pages: [02-markets]\n"
    "          statement: Markets is Dee Ong's, under CC BY 4.0.\n"
    "          license: CC-BY-4.0\n"
    "        - pages: [04-tariffs]\n"
    "          statement: Tariffs is under the book's license.\n"
    "          license: CC-BY-4.0\n"
    "        - pages: [05-cut]\n"
    "          statement: This chapter is Ed Poe's, dedicated to the public domain.\n"
    "          license: CC0-1.0\n") + """  contents:
    - page: 01-Intro
    - page: 02-markets
    - page: 03-trade
    - page: 04-tariffs
    - page: 05-cut
    - page: 06-done
    - generate: colophon
      name: about
"""


def case_page_licenses(work):
    """An archive with outputs: each page an html target wrote carries its
    page's licenses in the crate, those its head links, a page cut from
    another that one's, a page with two entries both, a page no entry names its part's, a page under the
    project's license alone none of its own; a page copied as someone
    finished it its part's all the same, whatever its head says it was
    cut from; a page the run generates, an
    EPUB, and a source carry none of a page's; an archive with no outputs
    gives a source its part's alone."""
    os.makedirs(work)
    folder = book(os.path.join(work, "pages"), PAGE_LICENSES_PROJECT)
    write(os.path.join(folder, "src", "book", "03-trade.md"), "# Trade\n\nExports.\n")
    write(os.path.join(folder, "src", "book", "04-tariffs.md"), "# Tariffs\n\nDuties.\n")
    write(os.path.join(folder, "src", "book", "05-cut.md"),
          "# Cut\n\nOpening.\n\n## Quotas\n\nLimits.\n")
    write(os.path.join(folder, "src", "book", "_pt", "06-done.html"),
          '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">\n<title>Done</title>\n'
          '<meta name="source-page" content="05-cut">\n<meta name="page-part" content="2/2">\n'
          "</head><body><h1>Done</h1><p>Finished by hand.</p></body></html>\n")
    write(os.path.join(folder, "conversion.yaml"),
          "defaults:\n  pages: {split_level: 2}\n"
          "targets:\n  html: {format: html, output_dir: web}\n  epub: {format: epub3}\n")
    built = run("convert.py", "-d", folder, env=epoch_env())
    packed = run("pack-project.py", "-d", folder, "--with-outputs", env=epoch_env())
    archive = archive_of(folder)
    top = "pages-1.2"
    graph = graph_of(archive, top) if archive else {}
    unpacked = os.path.join(work, "unpacked")
    if archive:
        unzip(archive, unpacked)
    verdict = validator(os.path.join(unpacked, top, "data")) if archive else False
    source_only = run("pack-project.py", "-d", folder, "-o",
                      os.path.join(work, "source.tiproj"), env=epoch_env())
    source_graph = graph_of(os.path.join(work, "source.tiproj"), top) \
        if source_only.returncode == 0 else {}

    def ids(path, of=None):
        return sorted(e["@id"] if isinstance(e, dict) else e
                      for e in listed((of or graph).get(path, {}).get("license")))

    def links(name):
        path = os.path.join(folder, "output", "web", name)
        with open(path, encoding="utf-8") as fh:
            head = fh.read().split("</head>", 1)[0]
        return sorted(re.findall(r'<link rel="license" href="([^"]+)"', head))
    zero = "https://creativecommons.org/publicdomain/zero/1.0/"
    by = "https://creativecommons.org/licenses/by/4.0/"
    by_sa = "https://creativecommons.org/licenses/by-sa/4.0/"
    return [
        ("built and packed with its outputs",
         lambda: built.returncode == 0 and packed.returncode == 0 and archive
         or fail(built.stderr[-1500:] + packed.stdout + packed.stderr)),
        ("a page one entry names carries that entry's license, as its head links it",
         lambda: ids("output/web/01-Intro.html") == [zero] == links("01-Intro.html")
         or fail(repr((graph.get("output/web/01-Intro.html"), links("01-Intro.html"))))),
        ("a page two entries name carries both, as its head links them",
         lambda: ids("output/web/02-markets.html") == sorted([zero, by])
         == links("02-markets.html") or fail(repr(graph.get("output/web/02-markets.html")))),
        ("a page cut from one an entry names carries that entry's, as its head links it",
         lambda: ids("output/web/05-cut--quotas.html") == [zero]
         == links("05-cut--quotas.html") and ids("output/web/05-cut.html") == [zero]
         or fail(repr(graph.get("output/web/05-cut--quotas.html")))),
        ("a page copied as someone finished it, its head saying it was cut from a page an "
         "entry names, carries its part's license all the same, as its head links it",
         lambda: ids("output/web/06-done.html") == [by_sa] == links("06-done.html")
         or fail(repr((graph.get("output/web/06-done.html"), links("06-done.html"))))),
        ("a page no entry names carries its part's license, which isn't the project's",
         lambda: ids("output/web/03-trade.html") == [by_sa] == links("03-trade.html")
         or fail(repr(graph.get("output/web/03-trade.html")))),
        ("a page whose license is the project's alone carries none of its own, as the root "
         "gives it",
         lambda: "output/web/04-tariffs.html" in graph
         and "license" not in graph["output/web/04-tariffs.html"]
         and links("04-tariffs.html") == [by]
         or fail(repr(graph.get("output/web/04-tariffs.html")))),
        ("the page the run generates, named in contents, and the EPUB carry none of a page's",
         lambda: "output/web/about.html" in graph
         and "license" not in graph["output/web/about.html"]
         and "license" not in graph.get("output/epub/org.example.econ.epub", {"license": 1})
         or fail(repr((graph.get("output/web/about.html"),
                       graph.get("output/epub/org.example.econ.epub"))))),
        ("a source carries its part's license, in an archive with outputs or without",
         lambda: ids("src/book/02-markets.md") == [by_sa]
         == ids("src/book/02-markets.md", source_graph)
         and not any(p.startswith("output/") for p in source_graph)
         or fail(repr((graph.get("src/book/02-markets.md"),
                       source_graph.get("src/book/02-markets.md"))))),
        ("each license a page carries is its deed's entity, and the root keeps the project's",
         lambda: all(graph.get(i, {}).get("@type") == "CreativeWork" for i in (zero, by, by_sa))
         and graph["./"].get("license") == {"@id": by} or fail(repr(graph.get("./")))),
        ("rocrate-validator finds its crate valid RO-Crate 1.3",
         lambda: verdict is not False or fail("rocrate-validator found problems")),
    ]


def case_import_piece_licenses(work):
    """import-pages.py and the licenses: entries that name a page the
    other book cuts from an imported one (pages.split_level): proposed
    for the piece where this book cuts its pages alike, by its heading's
    name, a pattern, or the name page-names.csv gives it where a run
    would take that name (a pattern there isn't one), and the run of
    the proposal giving it that license; for the whole page, said, where
    this book cuts them otherwise or has a page of that name; refused
    under NoDerivatives, a piece cut at a heading written as HTML among
    them, or the holder's own recorded; stopped where the
    other book's targets can't be read, so its pieces aren't known; and a
    part's own license and licenses read, and written, in place of the
    project's."""
    entry = ("licenses:\n%s  - {pages: [%s], title: Photos, author: Dee Third, "
             "license: %s}\n")

    def settings(folder, title, more, targets, pages):
        write(os.path.join(folder, "project.yaml"),
              f"project:\n  identifier: org.example.{title.lower()}\n  title: {title}\n"
              "  version: \"1.0\"\n  description: A book.\n  authors: [Ann Lee]\n"
              "  license: CC-BY-4.0\n" + more)
        write(os.path.join(folder, "conversion.yaml"), "targets:\n" + "".join(
            f"  {name}: {{format: {kind}, pages: {{split_level: {level}}}}}\n"
            for name, kind, level in targets))
        for name, text in pages.items():
            write(os.path.join(folder, "src", "book", name + ".md"), text)

    def other(name, more, names, theirs):
        folder = os.path.join(work, "from-" + name)
        settings(folder, "Other", more, theirs, {
            "ch3": "# Three\n\nOpening.\n\n## First\n\nx\n\n## Second\n\nx\n\n## Photos\n\nx\n\n"
                   "<h2>Pen <em>drawings</em></h2>\n\nx\n",
            "ch4": "# Four\n\nOpening.\n\n## Notes\n\nx\n"})
        write(os.path.join(folder, "sidecars", "book", "page-names.csv"),
              "source,parents,heading,position,name\n" + names)
        return folder

    def taken(name, more, targets=(("html", "html", 2),), mine="", pages=(),
              names="ch3,,Second,,scarcity\n", theirs=(("html", "html", 2),)):
        folder = os.path.join(work, "into-" + name)
        settings(folder, "Mine", mine + "  contents: [intro]\n", targets,
                 dict({"intro": "# Intro\n\nHi.\n"}, **{p: "# P\n\nx\n" for p in pages}))
        import sandbox
        unboxed = [] if sandbox.available()[0] else ["--no-sandbox"]
        done = run("import-pages.py", other(name, more, names, theirs), "-d", folder,
                   "--prefix", "ot",
                   "--pages", "ch3", *unboxed)
        path = os.path.join(folder, "project-imported.yaml")
        proposed = yaml.safe_load(read(path))["project"] if os.path.isfile(path) else {}
        return folder, done, proposed

    def one(pages, license_id="CC-BY-SA-4.0"):
        return "  " + entry % ("  ", pages, license_id)

    def named(result):
        return [(e["pages"], e["license"]) for e in result[2].get("licenses") or []]

    def book_part(text):
        return "  parts:\n    book:\n      kind: book\n" + text
    piece = taken("piece", one("ch3--first"))
    pattern = taken("pattern", one("'ch3--*'"))
    renamed = taken("renamed", one("scarcity"))
    ending = taken("ending", one("'*--photos'"))
    elsewhere = taken("elsewhere", one("'*--notes', ch4--notes", "CC-BY-ND-4.0"))
    uncut = taken("uncut", one("ch3--first"), [("html", "html", 2), ("word", "docx", 0)])
    clash = taken("clash", one("scarcity"), pages=["scarcity"])
    refused = [taken(f"nd{n}", one(p, "CC-BY-ND-4.0")) for n, p in enumerate(
        ("ch3--first", "scarcity", "'*--photos'", "'ch3--*'", "'*--pen-drawings'"))]
    worded = taken("worded", one("ch3--first", "CC BY-ND 4.0"))
    unmet = taken("unmet", one("'*--nowhere'", "CC-BY-ND-4.0"))
    unmet_by = taken("unmet-by", one("'*--nowhere'"))
    own = taken("own", one("ch3--first", "CC-BY-ND-4.0").replace("Dee Third", "\"Lee, Ann\""))
    unknown = taken("unknown", one("nowhere"))
    star = taken("star", one("'[*]', ch3--second", "CC0-1.0"), names="ch3,,Second,,*\n")
    unread = taken("unread", one("'*--photos'", "CC-BY-ND-4.0"),
                   theirs=(("html", "html", 2), ("other", "html", "many")))
    part_license = taken("part-license", book_part("      license: CC-BY-ND-4.0\n"))
    part_list = taken("part-list", book_part(
        "      licenses:\n        - {pages: [ch3], title: Photos, author: Dee Third, "
        "license: CC-BY-ND-4.0}\n"))
    into_part = taken("into-part", one("ch3"), mine=book_part(
        "      licenses:\n        - {pages: [intro], statement: Mine.}\n"))
    folder = piece[0]
    if piece[2]:
        os.replace(os.path.join(folder, "project-imported.yaml"),
                   os.path.join(folder, "project.yaml"))
    built = run("convert.py", "-d", folder, env=epoch_env())

    def deed(name):
        path = os.path.join(folder, "output", "html", name + ".html")
        return re.findall(r'rel="license" href="[^"]*/licenses/([^/]+)/', read(path)) \
            if os.path.isfile(path) else None

    def said(result):
        return result[1].stdout + result[1].stderr

    def kept_out(result, *words):
        return result[1].returncode != 0 and all(w in said(result) for w in words) \
            and not os.path.exists(os.path.join(result[0], "src", "book", "ot-ch3.md"))
    return [
        ("an entry for a piece proposed for it here, by its name, a pattern, or its own "
         "heading's pattern under the prefix, and by the name page-names.csv gives it",
         lambda: [named(r) for r in (piece, pattern, renamed, ending)]
         == [[(["ot-ch3--first"], "CC-BY-SA-4.0")], [(["ot-ch3--*"], "CC-BY-SA-4.0")],
             [(["scarcity"], "CC-BY-SA-4.0")], [(["ot-*--photos"], "CC-BY-SA-4.0")]]
         or fail(repr([named(r) for r in (piece, pattern, renamed, ending)]))),
        ("a name page-names.csv gives a piece that a run wouldn't take, a pattern for every "
         "page, isn't proposed: the piece by its heading's name, under the prefix",
         lambda: star[1].returncode == 0 and named(star) == [(["ot-ch3--second"], "CC0-1.0")]
         or fail(repr(named(star)) + said(star))),
        ("and its row isn't added to this book's page-names.csv, the report saying so, where "
         "one a run takes is",
         lambda: not os.path.exists(os.path.join(star[0], "sidecars", "book", "page-names.csv"))
         and 'sidecar row not added,page-names.csv,*,"cut from ot-ch3: not a name a run takes'
         in read(os.path.join(star[0], "output", "reports", "book", "import-pages.csv"))
         and "ot-ch3,,Second,,scarcity"
         in read(os.path.join(renamed[0], "sidecars", "book", "page-names.csv"))
         or fail(read(os.path.join(star[0], "output", "reports", "book", "import-pages.csv")))),
        ("the other book's targets unreadable, so its pieces unknown: stopped, saying which "
         "setting, nothing written",
         lambda: kept_out(unread, "targets can't be read, so what its pages are cut into "
                          "isn't known", "pages.split_level should be a number, not 'many'")
         or fail(said(unread))),
        ("the proposal's run gives the piece that license, and the other pages the book's",
         lambda: built.returncode == 0 and deed("ot-ch3--first") == ["by-sa"]
         and deed("ot-ch3") == deed("ot-ch3--photos") == deed("scarcity") == ["by"]
         or fail(built.stderr[-1500:])),
        ("an entry for a piece of a page not imported left out, NoDerivatives or not",
         lambda: elsewhere[1].returncode == 0 and not named(elsewhere)
         or fail(said(elsewhere))),
        ("proposed for the whole page where a target here cuts it otherwise, and where a page "
         "here has the piece's name, each said with why",
         lambda: named(uncut) == named(clash) == [(["ot-ch3"], "CC-BY-SA-4.0")]
         and "entry for ch3--first, cut from what is ot-ch3 here, is proposed for the whole "
             "page, since this book's targets don't all cut" in said(uncut)
         and "since this book has a page of that name" in said(clash)
         or fail(said(uncut) + said(clash))),
        ("a page whose piece an entry puts under NoDerivatives, named any of those ways: "
         "refused, naming the piece and the holder, nothing written",
         lambda: all(kept_out(r, "ch3.md", f"what's cut from it ({p})", "Dee Third")
                     for r, p in zip(refused, ("ch3--first", "scarcity", "*--photos",
                                               "ch3--*", "*--pen-drawings")))
         or fail("".join(said(r) for r in refused))),
        ("a NoDerivatives license written as Creative Commons writes it, refused so too",
         lambda: kept_out(worded, "what's cut from it (ch3--first) under CC BY-ND 4.0")
         or fail(said(worded))),
        ("a NoDerivatives entry's pattern that takes in no page or piece that can be told: "
         "said; another license's isn't",
         lambda: unmet[1].returncode == unmet_by[1].returncode == 0
         and "entries name *--nowhere, no page" in said(unmet)
         and "*--nowhere" not in said(unmet_by) or fail(said(unmet) + said(unmet_by))),
        ("the same where its holder is this book's: imported, the holder's adaptation "
         "recorded on the piece's entry",
         lambda: own[1].returncode == 0 and [
             (e["pages"], e.get("permission")) for e in own[2]["licenses"]]
         == [(["ot-ch3--first"], "Adapted by its copyright holder, Ann Lee.")]
         or fail(said(own))),
        ("an entry that names no page or piece that can be told: said",
         lambda: unknown[1].returncode == 0 and "entries name nowhere, no page" in said(unknown)
         or fail(said(unknown))),
        ("the other book's part's own licenses read in place of the project's",
         lambda: kept_out(part_list, "ch3.md", "puts it under CC-BY-ND-4.0")
         or fail(said(part_list))),
        ("and its own license, a NoDerivatives one of this book's holder recorded so",
         lambda: part_license[1].returncode == 0 and [
             (e["pages"], e["license"], e.get("permission")) for e
             in part_license[2]["licenses"]]
         == [(["ot-ch3"], "CC-BY-ND-4.0", "Adapted by its copyright holder, Ann Lee.")]
         or fail(said(part_license) + repr(part_license[2]))),
        ("proposed in this book's part's own list where it has one, after what's there",
         lambda: "licenses" not in into_part[2]
         and [e["pages"] for e in into_part[2]["parts"]["book"]["licenses"]]
         == [["intro"], ["ot-ch3"]] or fail(repr(into_part[2]))),
    ]


def case_import_piece_names(work):
    """What import-pages.py takes the other book's pages to be cut into,
    for a licenses: entry whose pattern names a piece by its heading:
    every piece that book's own run makes, its name with the heading above
    it among them, and none for a heading no run cuts at. A Markdown page
    and an HTML one, with headings in HTML: with a line break or a picture
    in it, in a comment, a script, or a quotation, never closed, and empty."""
    import types
    import importpages
    import sandbox
    parent = "## Real\n\nx\n\n### Photos\n\nx\n\n## Other\n\nx\n\n%s\n\n### Photos\n\nx\n"
    shapes = {
        "closed": "<h2>Pen<br>drawings</h2>\n\nx\n\n## Ink<br>drawings\n\nx\n",
        "picture": '<h2><img src="a.svg" alt="Maps"> of Ohio</h2>\n\nx\n',
        "comment": parent % "<!-- <h2>Old</h2> -->",
        "script": parent % "<script>var a = '<h2>Old</h2>';</script>",
        "unclosed": parent % "<h2>Old\n\nx",
        "quoted": parent % "> <h2>Quoted</h2>",
        "fenced": parent % "::: {.a}\n## Fenced\n:::",
        "empty": parent % "## <span></span>"}
    other, stems = os.path.join(work, "names-other"), list(shapes) + ["page"]
    about = ("project:\n  identifier: org.example.%s\n  title: %s\n  version: \"1.0\"\n"
             "  description: A book.\n  authors: [%s]\n  license: CC-BY-4.0\n")
    targets = "targets:\n  html: {format: html, pages: {split_level: 3}}\n"
    write(os.path.join(other, "project.yaml"), about % ("other", "Other", "Dee Third"))
    write(os.path.join(other, "conversion.yaml"), targets)
    for name, text in shapes.items():
        write(os.path.join(other, "src", "book", name + ".md"), "# T\n\nOpening.\n\n" + text)
    write(os.path.join(other, "src", "book", "page.html"),
          "<!DOCTYPE html><html lang=\"en\"><head><title>T</title></head><body><h1>T</h1>"
          "<p>x</p><h2>Real</h2><p>x</p><h3>Pen<br>drawings</h3><p>x</p><section><h2>Other</h2>"
          "<p>x</p></section><!-- <h2>Old</h2> --><div><h2>Boxed</h2></div><section><h3>Pen<br>"
          "drawings</h3><p>x</p></section></body></html>")
    write(os.path.join(other, "src", "book", "a.svg"),
          '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><path d="M0 0h9"/></svg>\n')
    built = run("convert.py", "-d", other, "--quick", env=epoch_env())
    folder = os.path.join(other, "output", "html")
    cut = {n[:-5] for n in os.listdir(folder) if n.endswith(".html")} \
        if os.path.isdir(folder) else set()
    boxed = sandbox.available()[0]
    held, pages = importpages.CONFINED, types.SimpleNamespace(pages=dict.fromkeys(stems))
    importpages.confine(bool(boxed))
    try:
        made = importpages.Cuts(other, "book", pages, {
            stem: [importpages.read_as_cut(os.path.join(other, "src", "book", stem + ext), ext)]
            for stem in stems for ext in [".html" if stem == "page" else ".md"]}).made
    finally:
        importpages.CONFINED = held
    known = set().union(*made.values())

    def taken(name, pattern, page):
        into = os.path.join(work, "names-" + name)
        write(os.path.join(into, "project.yaml"), about % ("mine", "Mine", "Ann Lee"))
        write(os.path.join(into, "conversion.yaml"), targets)
        write(os.path.join(into, "src", "book", "intro.md"), "# Intro\n\nHi.\n")
        write(os.path.join(other, "project.yaml"), about % ("other", "Other", "Dee Third")
              + "  licenses:\n    - {pages: ['%s'], title: Photos, author: Lou Fourth, "
                "license: CC-BY-ND-4.0}\n" % pattern)
        done = run("import-pages.py", other, "-d", into, "--prefix", "ot", "--pages", page,
                   *([] if boxed else ["--no-sandbox"]))
        came = [n for n in os.listdir(os.path.join(into, "src", "book")) if n.startswith("ot-")]
        return done.returncode, came, done.stdout + done.stderr
    refused = [(p, taken(f"nd{n}", p, page)) for n, (p, page) in enumerate((
        ("*--other--photos", "comment"), ("*--pen-drawings", "closed"),
        ("*--ink-drawings", "closed"), ("*--maps-of-ohio", "picture"),
        ("*--other--pen*", "page")))]
    old = taken("old", "*--old", "comment")
    return [
        ("every piece the other book's run makes is known to the import by its name",
         lambda: built.returncode == 0 and len(cut & {
             "closed--pen-drawings", "closed--ink-drawings", "picture--maps-of-ohio",
             "page--other--pen-drawings", *(f"{n}--other--photos" for n in shapes
                                     if n not in ("closed", "picture"))}) == 10
         and cut - set(stems) <= known
         or fail(repr(sorted(cut - set(stems) - known)) + built.stderr[-1500:])),
        ("a heading in a comment or a script, one never closed, and an empty one are none",
         lambda: not [n for n in known if "old" in n or "part" in n]
         or fail(repr(sorted(known)))),
        ("a page with such a piece under NoDerivatives refused, naming the piece",
         lambda: all(code != 0 and not came and f"what's cut from it ({p})" in said
                     for p, (code, came, said) in refused)
         or fail("".join(said for _, (_, _, said) in refused))),
        ("a pattern that only a heading in a comment would meet is said to name nothing",
         lambda: old[0] == 0 and old[1] == ["ot-comment.md"]
         and "entries name *--old, no page" in old[2] or fail(old[2])),
    ]


def case_toc_stub(work):
    """pack-project.py --toc-stub: a stub of the outline a build ordered
    pages by, packed in its place, checked by its own hash in the shared
    record, and replicated as the outline was, or from the original
    outline given (unpack-project.py --replicate --toc), checked by its
    hash; refused beside --toc, for another file, and where no build read
    an outline."""
    import sandbox
    os.makedirs(work)
    outlined = book(os.path.join(work, "outlined"))
    source = os.path.join(work, "outline.md")
    write(source, "# Markets\n\nx\n\n# Intro\n\ny\n")
    original = os.path.join(outlined, "outline.epub")
    subprocess.run(["pandoc", source, "-o", original, "--metadata", "title=Outline"],
                   check=True)
    run("convert.py", "-d", outlined, "--toc", "outline.epub", env=epoch_env())
    kept_outside = os.path.join(work, "outline.epub")
    shutil.move(original, kept_outside)        # the original kept outside the project
    both = run("pack-project.py", "-d", outlined, "--toc", kept_outside, "--toc-stub",
               kept_outside, env=epoch_env())
    other = os.path.join(work, "other.epub")
    subprocess.run(["pandoc", source, "-o", other, "--metadata", "title=Other"], check=True)
    wrong = run("pack-project.py", "-d", outlined, "--toc-stub", other, env=epoch_env())
    packed = run("pack-project.py", "-d", outlined, "--toc-stub", kept_outside,
                 env=epoch_env())
    archive = archive_of(outlined)
    top = "outlined-1.2"
    record = _packed_record(archive, top) if archive else {}
    toc = ((record.get("packages built") or {}).get("cartridge") or {}).get("toc") or {}
    stub = member(archive, f"{top}/data/ti-outline.epub") if archive else b""
    checked = run("unpack-project.py", "--check", archive) if archive else None
    graph = graph_of(archive, top) if archive else {}
    # A forged stub: another file in the stub's place.
    forged = os.path.join(work, "forged.tiproj")
    if archive:
        with open(other, "rb") as fh:
            replacement = fh.read()
        _repack(archive, forged, lambda n, d: None if n is None else (
            (n, replacement) if n == f"{top}/data/ti-outline.epub"
            else _rehash(n, d, top, archive) if "manifest-" in n
            else (n, d)))
        _repack(forged, forged + ".2", lambda n, d: _rehash(n, d, top, forged))
    forged_check = run("unpack-project.py", "--check", forged + ".2") if archive else None
    plain = book(os.path.join(work, "plain"))
    run("convert.py", "-d", plain, env=epoch_env())
    unread = run("pack-project.py", "-d", plain, "--toc-stub", kept_outside, env=epoch_env())
    results = [
        ("--toc and --toc-stub together, and a stub of a file that isn't the outline read, "
         "are refused",
         lambda: both.returncode != 0 and "give one" in both.stderr
         and wrong.returncode != 0 and "isn't the outline" in wrong.stderr
         or fail(both.stderr + wrong.stderr)),
        ("the archive holds a stub of the outline, as ti-outline.epub, its navigation alone",
         lambda: packed.returncode == 0 and "a stub of the outline" in packed.stdout
         and stub and hashlib.sha256(stub).hexdigest() != digest(kept_outside)
         and b"<p>x</p>" not in stub or fail(packed.stdout + packed.stderr)),
        ("the shared record names the outline the build read and the stub's hash",
         lambda: toc.get("file") == "ti-outline.epub"
         and toc.get("sha256") == digest(kept_outside)
         and toc.get("stub") == hashlib.sha256(stub).hexdigest() or fail(repr(toc))),
        ("it's a valid project archive, and its crate says the file is a stub",
         lambda: checked.returncode == 0
         and "stub" in graph.get("ti-outline.epub", {}).get("description", "")
         or fail(checked.stdout + checked.stderr)),
        ("another file in the stub's place isn't valid",
         lambda: forged_check.returncode == 1 and "isn't the outline" in forged_check.stdout
         or fail(forged_check.stdout + forged_check.stderr)),
        ("--toc-stub where no build read an outline is refused",
         lambda: unread.returncode != 0 and "no package's build ordered pages" in unread.stderr
         or fail(unread.stderr)),
    ]
    if sandbox.available()[0] is None:
        return results + [("a build made again from a stub",
                           lambda: skip("no sandbox here (bubblewrap or Landlock), which a "
                                        "replication always runs in"))]
    again = run("unpack-project.py", "--replicate", archive, "-o", "stub-again", cwd=work,
                env=epoch_env())
    order = read(os.path.join(work, "stub-again", "output", "packages", "cartridge",
                              "imsmanifest.xml")) if again.returncode == 0 else ""
    given = run("unpack-project.py", "--replicate", archive, "--toc", kept_outside, "-o",
                "original-again", cwd=work, env=epoch_env())
    used = os.path.join(work, "original-again", "ti-outline.epub")
    given_order = read(os.path.join(work, "original-again", "output", "packages", "cartridge",
                                    "imsmanifest.xml")) if given.returncode == 0 else ""
    not_it = run("unpack-project.py", "--replicate", archive, "--toc", other, "-o",
                 "other-again", cwd=work, env=epoch_env())
    alone = run("unpack-project.py", archive, "--toc", kept_outside, "-o", "alone", cwd=work)
    return results + [
        ("replicated from the stub, the pages in the outline's order, each output the same",
         lambda: again.returncode == 0 and "--toc ti-outline.epub" in again.stdout
         and "Replicated: each of the" in again.stdout
         and order.find("02-markets") < order.find("01-Intro")
         or fail(again.stdout[-1500:] + again.stderr[-800:])),
        ("given the original outline with --toc, replicated from it, as the record's build "
         "was, each output the same",
         lambda: given.returncode == 0 and "in place of the archive's ti-outline.epub" in
         given.stdout and os.path.isfile(used) and digest(used) == digest(kept_outside)
         and "Replicated: each of the" in given.stdout
         and given_order.find("02-markets") < given_order.find("01-Intro")
         or fail(given.stdout[-1500:] + given.stderr[-800:])),
        ("another file given with --toc is refused, and --toc without --replicate",
         lambda: not_it.returncode == 2 and "isn't the outline the build read" in not_it.stderr
         and not os.path.exists(os.path.join(work, "other-again", "output"))
         and alone.returncode == 2 and "give it with --replicate" in alone.stderr
         or fail(not_it.stderr + alone.stderr)),
    ]


RESTRICTED = PROJECT.replace("""    data: {kind: files, title: The survey's responses, license: CC0-1.0}
""", """    data: {kind: files, title: The survey's responses, license: CC0-1.0}
    bank: {kind: book, license: All rights reserved}
""")


def case_restricted_part(work):
    """A part whose license isn't open is left out of an archive packed to
    share, and held in one packed with --include-restricted."""
    shared = book(os.path.join(work, "shared"), RESTRICTED)
    write(os.path.join(shared, "src", "bank", "q1.md"), "# Question 1\n")
    write(os.path.join(shared, "sidecars", "bank", "bare-links.csv"), "Page,Link,Text\n")
    packed = run("pack-project.py", "-d", shared, env=epoch_env())
    names = members(archive_of(shared)) if archive_of(shared) else []
    own = os.path.join(work, "own.tiproj")
    whole = run("pack-project.py", "-d", shared, "--include-restricted", "-o", own,
                env=epoch_env())
    return [
        ("packing names the part it leaves out", lambda: packed.returncode == 0
         and "parts.bank (All rights reserved)" in packed.stdout),
        ("the archive holds neither the part's sources nor its sidecars",
         lambda: names and not any("/src/bank/" in n or "/sidecars/bank/" in n for n in names)
         and "shared-1.2/data/src/book/02-markets.md" in names),
        ("with --include-restricted, outside the project, it holds them, and says so",
         lambda: whole.returncode == 0 and "shared-1.2/data/src/bank/q1.md" in members(own)
         and "not one to share" in whole.stdout),
    ]


UPSTREAM = PROJECT.replace("    book: {kind: book}\n",
                           "    book: {kind: book, from: upstream/book.zip}\n")


def case_upstream(work):
    """A part unpacked from its upstream file: the file recorded and not
    held, the part's folder packed, and the archive built without it."""
    folder = os.path.join(work, "up")
    book(folder, UPSTREAM)
    os.makedirs(os.path.join(folder, "upstream"))
    with zipfile.ZipFile(os.path.join(folder, "upstream", "book.zip"), "w") as z:
        z.writestr("01 Intro.md", "# Intro\n\nHello, **world**.\n")
        z.writestr("02-markets.md", "# Markets\n\nSupply.\n")
    packed = run("pack-project.py", "-d", folder, env=epoch_env())
    path = archive_of(folder)
    names = members(path) if path else []
    import yaml
    inside = yaml.safe_load(member(path, "up-1.2/data/ti-archive.yaml")) if path else {}
    entry = next((f for f in inside.get("files", []) if f["path"] == "upstream/book.zip"), {})
    checked = run("unpack-project.py", "--check", path or "-")
    out = os.path.join(work, "out")
    os.makedirs(out)
    run("unpack-project.py", path or "-", cwd=out)
    built = run("convert.py", "-d", os.path.join(out, "up-1.2"))
    held = os.path.join(work, "held.tiproj")
    with_upstream = run("pack-project.py", "-d", folder, "--with-upstream", "-o", held,
                        env=epoch_env())
    empty = os.path.join(work, "empty")
    book(empty, UPSTREAM)
    shutil.rmtree(os.path.join(empty, "src", "book"))
    os.makedirs(os.path.join(empty, "src", "book"))
    os.makedirs(os.path.join(empty, "upstream"))
    shutil.copy(os.path.join(folder, "upstream", "book.zip"),
                os.path.join(empty, "upstream", "book.zip"))
    unbuildable = run("pack-project.py", "-d", empty, env=epoch_env())
    # Its address, from project.fetch: the crate's isBasedOn, as a work at
    # the address where it isn't held and as the archive's file with its
    # contentUrl where it is.
    zipped = os.path.join(folder, "upstream", "book.zip")
    address = "https://example.org/books/book.zip"
    addressed = os.path.join(work, "addressed")
    book(addressed, UPSTREAM.replace("  parts:\n", f"""  fetch:
    - path: upstream/book.zip
      url: {address}
      sha256: {digest(zipped)}
  parts:
"""))
    os.makedirs(os.path.join(addressed, "upstream"))
    shutil.copy(zipped, os.path.join(addressed, "upstream", "book.zip"))
    unheld = run("pack-project.py", "-d", addressed, "-o", os.path.join(work, "unheld.tiproj"),
                 env=epoch_env())
    holding = run("pack-project.py", "-d", addressed, "--with-upstream", "-o",
                  os.path.join(work, "holding.tiproj"), env=epoch_env())
    graphs = {name: graph_of(os.path.join(work, name + ".tiproj"), "addressed-1.2")
              if os.path.isfile(os.path.join(work, name + ".tiproj")) else {}
              for name in ("unheld", "holding")}
    verdicts = {name: validator(unzip(os.path.join(work, name + ".tiproj"),
                                      os.path.join(work, name + "-loose"))
                                + "/addressed-1.2/data")
                if graphs[name] else False for name in graphs}
    plain_graph = graph_of(path, "up-1.2") if path else {}
    # A part fetched from a repository at a commit: the repository, at it.
    commit = "0123456789abcdef0123456789abcdef01234567"
    fetched = os.path.join(work, "fetched")
    book(fetched, PROJECT.replace("    book: {kind: book}\n", "    book: {kind: book, from: "
                                  "{address: 'https://example.org/book.git', commit: '"
                                  + commit + "', unpacker: jekyll}}\n"))
    repository = run("pack-project.py", "-d", fetched, "-o", os.path.join(work, "repo.tiproj"),
                     env=epoch_env())
    repo_graph = graph_of(os.path.join(work, "repo.tiproj"), "fetched-1.2") \
        if repository.returncode == 0 else {}
    return [
        ("the upstream file isn't packed, and packing says so, naming --with-upstream",
         lambda: packed.returncode == 0 and "up-1.2/data/upstream/book.zip" not in names
         and "--with-upstream" in packed.stdout),
        ("the manifest records it by its size and hash, as not held",
         lambda: entry.get("held") == "no" and entry.get("role") == "upstream"
         and entry.get("sha256") == digest(os.path.join(folder, "upstream", "book.zip"))),
        ("the part's folder is packed whole", lambda: "up-1.2/data/src/book/01 Intro.md" in names),
        ("the check finds it valid and says what it records without holding",
         lambda: checked.returncode == 0 and "aren't in it" in checked.stdout),
        ("the extracted project builds, its part's folder read as it is",
         lambda: built.returncode == 0 and "read as it is" in built.stdout + built.stderr),
        ("with --with-upstream it's packed too",
         lambda: with_upstream.returncode == 0
         and "up-1.2/data/upstream/book.zip" in members(held)),
        ("a part whose folder is empty and whose upstream file isn't packed is refused",
         lambda: unbuildable.returncode != 0 and "src/book/ is empty" in unbuildable.stderr),
        ("with no address, the crate says nothing of an upstream file it doesn't hold",
         lambda: "isBasedOn" not in plain_graph.get("./", {}) or fail(repr(plain_graph["./"]))),
        ("with project.fetch's address, one it doesn't hold is in the crate's isBasedOn as a "
         "work at the address, with its size",
         lambda: unheld.returncode == 0
         and graphs["unheld"]["./"].get("isBasedOn") == {"@id": address}
         and graphs["unheld"][address]["contentSize"] == str(os.path.getsize(zipped))
         and "upstream/book.zip" not in graphs["unheld"]
         or fail(unheld.stdout + unheld.stderr + repr(graphs["unheld"].get("./")))),
        ("one it holds is the archive's file in isBasedOn, given the address as its "
         "contentUrl",
         lambda: holding.returncode == 0
         and graphs["holding"]["./"].get("isBasedOn") == {"@id": "upstream/book.zip"}
         and graphs["holding"]["upstream/book.zip"].get("contentUrl") == address
         and address not in graphs["holding"]
         or fail(holding.stdout + holding.stderr + repr(graphs["holding"].get("./")))),
        ("a part fetched from a repository is based on the repository, at its commit",
         lambda: repo_graph.get("./", {}).get("isBasedOn") == {"@id": "https://example.org/book.git"}
         and repo_graph["https://example.org/book.git"].get("version") == commit
         or fail(repository.stdout + repository.stderr + repr(repo_graph.get("./")))),
        ("rocrate-validator finds both crates valid RO-Crate 1.3",
         lambda: all(v is not False for v in verdicts.values())
         or fail("rocrate-validator found problems")),
    ]


def case_unpacked_otherwise(work):
    """Packing a part whose from names another commit, or other options,
    than its pages were unpacked by, which the archive's settings and
    crate would give for theirs: it's packed with a warning, as a run
    warns, and with none where the record can't say. The commits' files
    are put where fetch-project.py lays them out, with its record."""
    commits = ["1" * 40, "2" * 40]
    folder = os.path.join(work, "site")
    record = os.path.join(folder, "output", "work", "unpacked", "book.txt")
    packs = []

    def settings(source):
        write(os.path.join(folder, "project.yaml"), PROJECT.replace(
            "    book: {kind: book}\n", "    book: {kind: book, from: {" + source + "}}\n"))

    def at(commit):
        return f"address: 'https://example.org/s.git', commit: '{commit}', unpacker: jekyll"

    def fetched(commit):
        top = os.path.join(folder, "output", "work", "fetched")
        write(os.path.join(top, "book", "_config.yml"), "title: S\n")
        write(os.path.join(top, "book", "one.md"),
              f"---\ntitle: One\n---\n\nAt {commit[:4]}.\n")
        write(os.path.join(top, "book.yaml"),
              f"address: https://example.org/s.git\ncommit: '{commit}'\n")

    def pack(*arguments):
        """Pack as a release never packed before; its process, the
        warnings on the part, and the commit the crate gives."""
        if os.path.exists(os.path.join(folder, "ti-archive.yaml")):
            os.remove(os.path.join(folder, "ti-archive.yaml"))
        target = os.path.join(work, f"{len(packs)}.tiproj")
        done = run("pack-project.py", "-d", folder, "-o", target, *arguments, env=epoch_env())
        packs.append(done)
        warned = [line for line in done.stdout.splitlines()
                  if line.startswith("WARNING: src/book/ was unpacked ")]
        graph = graph_of(target, "site-1.2") if done.returncode == 0 else {}
        return done, warned, graph.get("https://example.org/s.git", {}).get("version")

    book(folder)
    shutil.rmtree(os.path.join(folder, "src", "book"))
    os.makedirs(os.path.join(folder, "src", "book"))
    settings(at(commits[0]))
    write(os.path.join(folder, "output", ".textbookimprover"), "Made by a run.\n")
    fetched(commits[0])
    built = run("convert.py", "-d", folder, env=epoch_env())
    kept = read(record) if os.path.exists(record) else ""
    same = pack()
    settings(at(commits[1]))
    moved = pack()
    again = run("pack-project.py", "-d", folder, "-o", os.path.join(work, "again.tiproj"),
                env=epoch_env())
    # Put back once packed, the settings are another release's.
    settings(at(commits[0]))
    released = run("pack-project.py", "-d", folder, "-o", os.path.join(work, "back.tiproj"),
                   env=epoch_env())
    settings(at(commits[1]))
    # A record made again beside pages that differ, one that names no
    # commit, one that's a link, one that's a folder, one past the size
    # that's read (64 MB, a hole in the file but for the record), and none.
    silent = {}
    write(record, kept.replace("# from: ", "# made again: beside others\n# from: "))
    silent["made again"] = pack()
    write(record, kept.replace("# commit: ", "# commit: not one "))
    silent["no commit"] = pack()
    write(os.path.join(work, "elsewhere.txt"), kept)
    os.remove(record)
    os.symlink(os.path.join(work, "elsewhere.txt"), record)
    silent["a link"] = pack()
    os.remove(record)
    os.makedirs(record)
    silent["a folder"] = pack()
    shutil.rmtree(record)
    write(record, kept)
    os.truncate(record, (1 << 26) + 1)
    silent["too large"] = pack()
    os.remove(record)
    silent["none"] = pack()
    # Unpacked again from the commit named.
    shutil.rmtree(os.path.join(folder, "src", "book"))
    os.makedirs(os.path.join(folder, "src", "book"))
    write(record, kept)
    emptied = pack()
    fetched(commits[1])
    os.remove(os.path.join(folder, "ti-archive.yaml"))
    rebuilt = run("convert.py", "-d", folder, env=epoch_env())
    later = pack()
    # Options, of a file; one with a control character, shown as its escape.
    write(record, kept.replace("# options: ", "# options: --linked-documents\x1b[2J")
          .replace(f"# commit: {commits[0]}\n", ""))
    settings("file: upstream/course.imscc, unpacker: cartridge")
    write(os.path.join(folder, "upstream", "course.imscc"), "a cartridge")
    options = pack()
    settings("file: upstream/course.imscc, unpacker: cartridge, options: --linked-documents")
    write(record, "# options: --linked-documents\n")
    alone = pack()
    return [
        ("a part packed from the commit project.yaml names is packed without a word of it",
         lambda: built.returncode == 0 and f"# commit: {commits[0]}\n" in kept
         and same[0].returncode == 0 and not same[1] and same[2] == commits[0]
         or fail(built.stdout + built.stderr + same[0].stdout + same[0].stderr)),
        ("with another commit named since it was unpacked, packing warns, once, naming both, "
         "what the archive says that isn't so, and what puts it right",
         lambda: moved[0].returncode == 0 and moved[2] == commits[1] and len(moved[1]) == 1
         and "was unpacked from the commit 111111111111, and project.yaml names the commit "
             "222222222222 (project.parts.book.from)" in moved[1][0]
         and "the archive's settings and its crate say" in moved[1][0]
         and f'(commit: "{commits[0]}")' in moved[1][0]
         and "output/work/unpacked/book.txt" in moved[1][0]
         and "Packed " in moved[0].stdout or fail(moved[0].stdout + moved[0].stderr)),
        ("and warns again when it's packed again; the setting put back then wants a new "
         "version, as the warning says",
         lambda: again.returncode == 0 and "WARNING: src/book/ was unpacked " in again.stdout
         and "as a new version" in moved[1][0]
         and released.returncode != 0 and "Give it a new version" in released.stderr
         or fail(again.stdout + released.stderr)),
        ("it says nothing on the word of a record made again beside pages that differ, one "
         "that names no commit, a link, a folder, or one past the size that's read, nor "
         "without one",
         lambda: all(done.returncode == 0 and not warned for done, warned, _ in silent.values())
         or fail({name: done.stdout + done.stderr for name, (done, _, _) in silent.items()})),
        ("nor of a part whose folder has been emptied, nor once it's unpacked from the commit "
         "named",
         lambda: not emptied[1] and rebuilt.returncode == 0
         and later[0].returncode == 0 and not later[1] and later[2] == commits[1]
         or fail(emptied[0].stdout + rebuilt.stderr + later[0].stdout + later[0].stderr)),
        ("options changed since are warned of as the settings', not the crate's, a control "
         "character in the record shown as its escape",
         lambda: options[0].returncode == 0 and len(options[1]) == 1
         and "and project.yaml names no options" in options[1][0]
         and "the archive's settings give options" in options[1][0]
         and "crate" not in options[1][0] and "commit" not in options[1][0]
         and "\x1b" not in options[0].stdout and "--linked-documents" in options[1][0]
         or fail(options[0].stdout + options[0].stderr)),
        ("and one option written without a list is the same as the record's",
         lambda: alone[0].returncode == 0 and not alone[1]
         or fail(alone[0].stdout + alone[0].stderr)),
    ]


FILES_ONLY = """project:
  identifier: org.example.survey-2026
  version: "1.0"
  title: Survey of OER adoption, 2026
  description: Responses to the survey, with its codebook.
  authors: [Pat Researcher]
  license: CC-BY-4.0
  parts:
    responses: {kind: files}
    codebook: {kind: files, license: CC0-1.0}
"""


def case_files_only(work):
    """A project of files parts alone packs as a plain bag and crate."""
    folder = os.path.join(work, "survey")
    write(os.path.join(folder, "project.yaml"), FILES_ONLY)
    write(os.path.join(folder, "src", "responses", "2026.csv"), "id,answer\n")
    write(os.path.join(folder, "src", "codebook", "codebook.md"), "# Codebook\n")
    packed = run("pack-project.py", "-d", folder, env=epoch_env())
    path = archive_of(folder)
    graph = graph_of(path, "survey-1.0") if path else {}
    return [
        ("it packs", lambda: packed.returncode == 0 and path is not None),
        ("its crate's root is a Dataset only, holding the two parts as Datasets",
         lambda: graph["./"]["@type"] == ["Dataset"]
         and {"@id": "src/responses/"} in graph["./"]["hasPart"]
         and {"@id": "src/codebook/"} in graph["./"]["hasPart"]),
    ]


FULL = """project:
  identifier: org.example.econ-adapted
  version: "2.0"
  title: Principles of Economics
  subtitle: For a semester
  language: en-US
  doi: 10.5281/zenodo.1234567
  isbn: {epub: "9781234567897"}
  series: {name: Shepherd Open Texts, position: "3"}
  url: https://example.edu/econ
  keywords: [economics]
  authors: [{name: Ann Lee, orcid: "0000-0002-1825-0097", affiliation: {name: Shepherd University, ror: "https://ror.org/00hx57361"}}]
  adapters: [Cy Diaz]
  contributors: [{name: Dee Evans, role: illustrator}]
  publisher: {name: Shepherd University, ror: "https://ror.org/00hx57361"}
  place: {city: Shepherdstown, country: United States}
  contact: econ@example.edu
  funding: [{funder: {name: A Foundation}, award: {number: "G-1", title: Open books}}]
  coverage: {place: United States, time: 1865/1900}
  copyright: {holder: Cy Diaz, year: "2026"}
  license: CC-BY-SA-4.0
  education: {level: Undergraduate, audience: student, subjects: [{name: Economics, id: "45.0601", scheme: CIP}], objectives: [Read a supply curve]}
  based_on:
    - title: Principles of Economics
      version: "1.2"
      authors: [Ann Lee]
      license: CC-BY-SA-4.0
      doi: 10.5281/zenodo.7654321
      changes: Chapter 3 rewritten.
"""


def case_crate_metadata(work):
    """What the crate says of a book with fuller settings."""
    folder = os.path.join(work, "full")
    write(os.path.join(folder, "project.yaml"), FULL)
    write(os.path.join(folder, "src", "book", "a.md"), "# A\n")
    write(os.path.join(folder, "conversion.yaml"),
          "targets:\n  html: {format: html, url: 'https://example.edu/econ/'}\n"
          "  epub: {format: epub3, url: 'https://example.edu/econ/econ.epub'}\n"
          "  pdf: {format: pdf}\n")
    packed = run("pack-project.py", "-d", folder, env=epoch_env())
    path = archive_of(folder)
    graph = graph_of(path, "full-2.0") if path else {}
    root = graph.get("./", {})
    loose = unzip(path, os.path.join(work, "loose")) if path else None
    roles = [graph.get(c["@id"], {}) for c in listed(root.get("contributor"))]
    return [
        ("it packs", lambda: packed.returncode == 0),
        ("the DOI and the project's identifier are PropertyValues, and the DOI is its cite-as",
         lambda: root.get("cite-as") == "https://doi.org/10.5281/zenodo.1234567"
         and graph["https://doi.org/10.5281/zenodo.1234567"]["@type"] == "PropertyValue"),
        ("an adapter and an illustrator are contributors through Roles naming MARC's terms",
         lambda: {(r.get("roleName"), r.get("additionalType", {}).get("@id")) for r in roles}
         == {("adapter", "http://id.loc.gov/vocabulary/relators/adp"),
             ("illustrator", "http://id.loc.gov/vocabulary/relators/ill")}),
        ("the publisher is known by its ROR ID, located where the book's published, and "
         "holds the contact point",
         lambda: root["publisher"] == {"@id": "https://ror.org/00hx57361"}
         and graph["https://ror.org/00hx57361"]["contactPoint"] == {"@id": "#contact"}
         and graph["#publisher-address"]["addressLocality"] == "Shepherdstown"
         and graph["#contact"]["email"] == "econ@example.edu"),
        ("the ISBN is a Book of its format, the series a BookSeries with the position",
         lambda: graph["#isbn-epub"]["isbn"] == "9781234567897"
         and graph[root["isPartOf"]["@id"]]["@type"] == "BookSeries"
         and root["position"] == "3"),
        ("what it's based on is a CreativeWork known by its DOI, with its version, license, "
         "and changes",
         lambda: root["isBasedOn"] == {"@id": "https://doi.org/10.5281/zenodo.7654321"}
         and graph["https://doi.org/10.5281/zenodo.7654321"]["version"] == "1.2"
         and graph["https://doi.org/10.5281/zenodo.7654321"]["description"]
         == "Chapter 3 rewritten."),
        ("the copyright's holder and year, the coverage, the funder and its grant, and the "
         "educational terms are there",
         lambda: root["copyrightYear"] == "2026" and root["temporalCoverage"] == "1865/1900"
         and graph[root["spatialCoverage"]["@id"]]["name"] == "United States"
         and graph[root["funding"]["@id"]]["identifier"] == "G-1"
         and root["educationalLevel"] == "Undergraduate"
         and root["teaches"] == "Read a supply curve"
         and graph[root["about"]["@id"]]["termCode"] == "45.0601"),
        ("each target given a url is a distribution, a DataDownload at it with its format",
         lambda: listed(root.get("distribution")) == [{"@id": "https://example.edu/econ/"},
                                                      {"@id": "https://example.edu/econ/econ.epub"}]
         and graph["https://example.edu/econ/econ.epub"]["@type"] == "DataDownload"
         and graph["https://example.edu/econ/econ.epub"]["contentUrl"]
         == "https://example.edu/econ/econ.epub"
         and graph["https://example.edu/econ/econ.epub"]["encodingFormat"]
         == "application/epub+zip"
         and graph["https://example.edu/econ/"]["encodingFormat"] == "text/html"
         or fail(repr(root.get("distribution")))),
        ("the credit to give names the subtitle, the version, the author, the adapter, and the "
         "license",
         lambda: root["creditText"] == "Principles of Economics: For a semester, version 2.0, "
         "by Ann Lee, adapted by Cy Diaz, licensed under CC BY-SA 4.0."
         or fail(root["creditText"])),
        ("the crate's own check finds nothing amiss",
         lambda: crate.check(os.path.join(loose, "full-2.0", "data")) == ([], [])),
        ("rocrate-validator finds it conforms to RO-Crate 1.3",
         lambda: validator(os.path.join(loose, "full-2.0", "data"))),
    ]


def _zip(path, entries, mode=None):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries:
            info = zipfile.ZipInfo(name)
            if mode is not None and name.endswith("link"):
                info.create_system = 3
                info.external_attr = mode << 16
            z.writestr(info, data)
    return path


def _repack(source, path, change):
    """A copy of the zip at source with change(name, data) applied to each
    member: (name, data) to keep, or None to drop it, and change(None,
    None) giving members to add."""
    with zipfile.ZipFile(source) as z, zipfile.ZipFile(path, "w") as out:
        for info in z.infolist():
            kept = change(info.filename, z.read(info.filename))
            if kept:
                out.writestr(kept[0], kept[1])
        for name, data in change(None, None) or []:
            out.writestr(name, data)
    return path


def _with_manifests(name, data, top, path, content):
    """A member of a bag rewritten so that its manifests list path with
    content's hashes, as a forger would make a bag valid."""
    if name is None:
        return [(f"{top}/data/{path}", content)]
    for algorithm in ("sha256", "sha512"):
        if name == f"{top}/manifest-{algorithm}.txt":
            line = f"{hashlib.new(algorithm, content).hexdigest()}  data/{path}\n"
            return name, data + line.encode("utf-8")
        if name.startswith(f"{top}/tagmanifest-"):
            return None
    return name, data


def case_unsafe_archives(work):
    """What extracting refuses of an archive made by someone else, writing
    nothing; and a bag changed after packing."""
    os.makedirs(work)
    made = {}
    made["dotdot"] = _zip(os.path.join(work, "dotdot.zip"),
                          [("b/bagit.txt", "x"), ("b/../../evil.txt", "evil")])
    made["absolute"] = _zip(os.path.join(work, "absolute.zip"), [("/tmp/evil.txt", "evil")])
    made["link"] = _zip(os.path.join(work, "link.zip"),
                        [("b/bagit.txt", "x"), ("b/data/link", "/etc/passwd")], 0o120777)
    made["twice"] = _zip(os.path.join(work, "twice.zip"),
                         [("b/data/Page.md", "one"), ("b/data/page.md", "two")])
    made["forms"] = _zip(os.path.join(work, "forms.zip"),
                         [("b/data/café.md", "one"), ("b/data/café.md", "two")])
    made["folders"] = _zip(os.path.join(work, "folders.zip"),
                           [("b/data/Pics/a.png", "one"), ("b/data/pics/b.png", "two")])
    made["under-file"] = _zip(os.path.join(work, "under-file.zip"),
                              [("b/data/a", "file"), ("b/data/a/b", "under it")])
    tar_path = os.path.join(work, "link.tar.gz")
    with tarfile.open(tar_path, "w:gz") as t:
        info = tarfile.TarInfo("b/data/link")
        info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
        t.addfile(info)
    made["tar-link"] = tar_path
    outcomes = {}
    for label, path in made.items():
        out = os.path.join(work, "out-" + label)
        os.makedirs(out)
        checked = run("unpack-project.py", "--check", path)
        extracted = run("unpack-project.py", path, cwd=out)
        outcomes[label] = (checked, extracted, os.listdir(out))
    # A bomb, checked in the library with a lower limit than a real one.
    bomb = os.path.join(work, "bomb.zip")
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("b/data/zeros", b"\0" * (4 << 20))
    saved = bags.MOST_RATIO, bags.RATIO_FROM
    bags.MOST_RATIO, bags.RATIO_FROM = 100, 1 << 10
    try:
        bags.unpack(bomb, os.path.join(work, "bomb-out"))
        bombed = None
    except bags.Refused as exc:
        bombed = str(exc)
    finally:
        bags.MOST_RATIO, bags.RATIO_FROM = saved
    # A real archive, then changed.
    folder = book(os.path.join(work, "econ"))
    run("pack-project.py", "-d", folder, env=epoch_env())
    good = archive_of(folder)
    top = "econ-1.2"
    tampered = _repack(good, os.path.join(work, "tampered.tiproj"), lambda n, d: (
        None if n is None else (n, d + b"more" if n.endswith("02-markets.md") else d)))
    smuggled = _repack(good, os.path.join(work, "smuggled.tiproj"),
                       lambda n, d: _with_manifests(n, d, top, "src/book/03-extra.md",
                                                    b"# Not in the manifest\n"))
    dropped = _repack(good, os.path.join(work, "dropped.tiproj"), lambda n, d: (
        None if n is None or n.endswith("02-markets.md") or "manifest-" in n else (n, d)))
    dotted = _repack(good, os.path.join(work, "dotted.tiproj"),
                     lambda n, d: _with_manifests(n, d, top, ".git/config",
                                                  b"[core]\n\tfsmonitor = touch /tmp/owned\n"))
    in_output = _repack(good, os.path.join(work, "in-output.tiproj"),
                        lambda n, d: _with_manifests(n, d, top, "output/.ti-output", b""))
    dotted_out = os.path.join(work, "out-dotted")
    os.makedirs(dotted_out)
    dotted_done = run("unpack-project.py", dotted, cwd=dotted_out)
    # A repository's layout with no dot name: a HEAD beside objects/ and
    # refs/ in a part's folder, each listed in the manifests. A word
    # each, nobody's repository.
    layout = good
    for step, name in enumerate(("HEAD", "objects/keep", "refs/keep")):
        layout = _repack(layout, os.path.join(work, f"layout-{step}.tiproj"),
                         lambda n, d, name=name: _with_manifests(
                             n, d, top, "src/book/" + name, b"dummy\n"))
    layout_out = os.path.join(work, "out-layout")
    os.makedirs(layout_out)
    layout_done = run("unpack-project.py", layout, cwd=layout_out)
    # A file a coding assistant takes for its instructions, in a part's
    # folder and listed in the manifests: a word, no instruction.
    told = _repack(good, os.path.join(work, "told.tiproj"),
                   lambda n, d: _with_manifests(n, d, top, "src/book/notes/Agents.md",
                                                b"dummy\n"))
    told_out = os.path.join(work, "out-told")
    os.makedirs(told_out)
    told_done = run("unpack-project.py", told, cwd=told_out)
    in_output_check = run("unpack-project.py", "--check", in_output)
    tampered_check = run("unpack-project.py", "--check", tampered)
    smuggled_check = run("unpack-project.py", "--check", smuggled)
    dropped_check = run("unpack-project.py", "--check", dropped)
    out = os.path.join(work, "out-tampered")
    os.makedirs(out)
    tampered_out = run("unpack-project.py", tampered, cwd=out)
    # A bag TextbookImprover didn't make, and a crate without a bag.
    other = None
    try:
        import bagit
        plain = os.path.join(work, "plain")
        write(os.path.join(plain, "a.txt"), "a\n")
        bagit.make_bag(plain, {"Source-Organization": "Elsewhere"})
        other = os.path.join(work, "plain.zip")
        with zipfile.ZipFile(other, "w") as z:
            for here, _, files in os.walk(plain):
                for name in files:
                    full = os.path.join(here, name)
                    z.write(full, "plain/" + os.path.relpath(full, plain))
    except ImportError:
        skip("bagit-python not installed; a bag made by another tool isn't extracted")
    dotted_other = None
    try:
        import bagit
        plain = os.path.join(work, "plain-dotted")
        write(os.path.join(plain, "a.txt"), "a\n")
        write(os.path.join(plain, ".hidden", "config"), "x\n")
        bagit.make_bag(plain, {"Source-Organization": "Elsewhere"})
        dotted_other = os.path.join(work, "plain-dotted.zip")
        with zipfile.ZipFile(dotted_other, "w") as z:
            for here, _, files in os.walk(plain):
                for name in files:
                    full = os.path.join(here, name)
                    z.write(full, "plain-dotted/" + os.path.relpath(full, plain))
    except ImportError:
        pass
    dotted_other_out = os.path.join(work, "out-plain-dotted")
    os.makedirs(dotted_other_out)
    dotted_other_done = run("unpack-project.py", dotted_other, cwd=dotted_other_out) \
        if dotted_other else None
    other_out = os.path.join(work, "out-other")
    os.makedirs(other_out)
    other_done = run("unpack-project.py", other, cwd=other_out) if other else None
    lone = os.path.join(work, "lone")
    write(os.path.join(lone, crate.NAME), json.dumps({
        "@context": crate.CONTEXT, "@graph": [
            {"@id": crate.NAME, "@type": "CreativeWork", "about": {"@id": "./"},
             "conformsTo": {"@id": crate.CONFORMS}},
            {"@id": "./", "@type": "Dataset", "name": "n", "description": "d",
             "datePublished": "2026-01-01", "license": "x",
             "hasPart": [{"@id": "gone.txt"}]},
            {"@id": "gone.txt", "@type": "File"}]}))
    lone_check = run("unpack-project.py", "--check", lone)

    def refused(label, *words):
        checked, extracted, left = outcomes[label]
        return checked.returncode == 2 and extracted.returncode == 1 and left == [] \
            and all(w in checked.stderr for w in words)
    return [
        ("a name with .. is refused, and nothing written", lambda: refused("dotdot", "..")),
        ("an absolute name is refused", lambda: refused("absolute", "relative path")),
        ("a link in a zip is refused", lambda: refused("link", "a link")),
        ("a link in a compressed tar is refused", lambda: refused("tar-link", "a link")),
        ("two names the same but for case are refused", lambda: refused("twice", "another case")),
        ("two names the same in another Unicode form are refused, NFC being the one taken",
         lambda: refused("forms", "NFC")),
        ("two folders named the same but for case are refused",
         lambda: refused("folders", "another case")),
        ("a file under a name that's a file is refused", lambda: refused("under-file", "a file")),
        ("a member that expands past the limit is refused",
         lambda: bombed is not None and "expands" in bombed
         and not os.path.exists(os.path.join(work, "bomb-out"))),
        ("a file changed after packing is found, by name", lambda: tampered_check.returncode == 1
         and "02-markets.md" in tampered_check.stdout),
        ("and extracting it writes nothing", lambda: tampered_out.returncode == 1
         and os.listdir(out) == []),
        ("a file added to a bag and its manifests, not to the project's manifest, is found",
         lambda: smuggled_check.returncode == 1
         and "src/book/03-extra.md" in smuggled_check.stdout
         and "doesn't list" in smuggled_check.stdout),
        ("a file the manifest lists and the bag lacks is found",
         lambda: dropped_check.returncode == 1 and "02-markets.md" in dropped_check.stdout),
        ("a project archive holding a name starting with a dot, as .git/config, is refused, "
         "and nothing written",
         lambda: dotted_done.returncode == 1 and "starting with a dot" in dotted_done.stderr
         and os.listdir(dotted_out) == []),
        ("and so is one holding a HEAD beside objects and refs, a repository to Git with no "
         "dot name, and nothing written",
         lambda: layout_done.returncode == 1
         and "src/book/HEAD beside objects and refs" in layout_done.stderr
         and "repository" in layout_done.stderr and os.listdir(layout_out) == []
         or fail(layout_done.stdout[-300:] + layout_done.stderr[-400:])),
        ("and so is one holding a file a coding assistant takes for its instructions, "
         "its name compared without case, and nothing written",
         lambda: told_done.returncode == 1
         and "src/book/notes/Agents.md, a name a coding assistant" in told_done.stderr
         and os.listdir(told_out) == []
         or fail(told_done.stdout[-300:] + told_done.stderr[-400:])),
        ("and so is one holding a file in output/, which runs write",
         lambda: in_output_check.returncode == 1 and "output/.ti-output" in in_output_check.stdout
         and "runs write" in in_output_check.stdout),
        ("a bag another tool made with a dot name in it is extracted, the name warned of",
         lambda: skip("bagit-python not installed") if dotted_other is None else
         dotted_other_done.returncode == 0 and "starting with a dot" in dotted_other_done.stdout
         and ".hidden/config" in dotted_other_done.stdout),
        ("a bag another tool made is extracted whole, still a bag",
         lambda: skip("bagit-python not installed") if other is None else
         other_done.returncode == 0
         and os.path.isfile(os.path.join(other_out, "plain", "bagit.txt"))
         and os.path.isfile(os.path.join(other_out, "plain", "data", "a.txt"))),
        ("a crate without a bag is checked, and a File it doesn't hold found",
         lambda: lone_check.returncode == 1 and "gone.txt" in lone_check.stdout),
    ]


def case_thin(work):
    """A thin archive: a file at a URL and two files of a zip at a URL
    left out, listed in its manifest and fetch.txt; checked as such;
    extracted only with --fetch, which refuses this machine's own address
    from the command line; completed from the suite's server (taken by
    the library alone), the same project as the archive packed whole; a
    file changed on the server never taken; the store used again with the
    server gone; a fetch.txt that differs from the manifest refused; and
    a sidecar not listed by URL."""
    sys.path.insert(0, HERE)
    import httpsserver
    folder = book(os.path.join(work, "econ"))
    site = os.path.join(work, "site")
    os.makedirs(site)
    shutil.copy(os.path.join(folder, "src", "data", "responses.csv"),
                os.path.join(site, "responses.csv"))
    with zipfile.ZipFile(os.path.join(site, "pages.zip"), "w") as z:
        for name in ("01 Intro.md", "02-markets.md"):
            z.write(os.path.join(folder, "src", "book", name), "book/" + name)
    server = httpsserver.start(site, os.path.join(work, "tls"))
    if server is None:
        return [("a thin archive packed, checked, and fetched",
                 lambda: skip("openssl isn't on the path, so the suite has no HTTPS server "
                              "to fetch from"))]
    thin = {"src/data/responses.csv": (server.url("responses.csv"), None),
            "src/book/01 Intro.md": (server.url("pages.zip"), "book/01 Intro.md"),
            "src/book/02-markets.md": (server.url("pages.zip"), "book/02-markets.md")}
    full = archives.pack(folder, os.path.join(work, "full.tiproj"), environ=epoch_env())
    packed = archives.pack(folder, os.path.join(work, "thin.tiproj"), environ=epoch_env(),
                           thin=thin)
    top = "econ-1.2"
    with zipfile.ZipFile(packed.path) as z:
        names = z.namelist()
        fetch_txt = z.read(f"{top}/fetch.txt").decode("utf-8")
        manifest = z.read(f"{top}/data/ti-archive.yaml").decode("utf-8")
    try:
        archives.pack(folder, os.path.join(work, "sidecar.tiproj"), environ=epoch_env(),
                      thin={"sidecars/book/bare-links.csv": (server.url("x.csv"), None)})
        sidecar = None
    except archives.Stop as error:
        sidecar = str(error)
    env = server.env(epoch_env())
    store = os.path.join(work, "store")
    checked = run("unpack-project.py", "--check", packed.path, env=env)
    plain = run("unpack-project.py", packed.path, "-o", os.path.join(work, "plain"), env=env)
    refused = run("unpack-project.py", "--fetch", "--store", store, packed.path, "-o",
                  os.path.join(work, "refused"), env=env)

    def driven(*arguments):
        return subprocess.run([sys.executable, "-c", httpsserver.LOOPBACK_DRIVER, ROOT,
                               os.path.join(BIN, "unpack-project.py")] + list(arguments),
                              capture_output=True, text=True, env=env)
    out = os.path.join(work, "out")
    fetched = driven("--fetch", "--store", store, packed.path, "-o", out)
    compared = run("compare-projects.py", full.path, out, env=env)
    # The same size, so the hash and not the size is what finds it.
    write(os.path.join(site, "responses.csv"), "id,answer\n1,no!\n")
    changed = driven("--fetch", "--store", os.path.join(work, "store2"), packed.path, "-o",
                     os.path.join(work, "changed"))

    def wrong_fetch(data, manifest):
        for entry in manifest["files"]:
            if "url" in entry:
                write(os.path.join(data, *entry["path"].split("/")), "not what was listed\n")
    try:
        archives.extract(packed.path, os.path.join(work, "wrong"), fetch=wrong_fetch)
        wrong = None
    except archives.Stop as error:
        wrong = str(error)
    server.stop()
    again = driven("--fetch", "--store", store, packed.path, "-o", os.path.join(work, "again"))

    def moved(name, data):
        if name is None:
            return []
        if name == f"{top}/fetch.txt":
            return name, data.replace(b"/responses.csv ", b"/other.csv ")
        if name.startswith(f"{top}/tagmanifest-"):
            return None
        return name, data
    elsewhere = run("unpack-project.py", "--check",
                    _repack(packed.path, os.path.join(work, "elsewhere.tiproj"), moved), env=env)
    merged_folder = os.path.join(work, "merged")
    merged = run("compare-projects.py", "--merge", packed.path, full.path, "-o", merged_folder,
                 env=env)
    for done in (fetched, again):
        if done.returncode != 0:
            print("    " + (done.stdout + done.stderr).strip().replace("\n", "\n    "))
    return [
        ("packed thin: the three files left out, each a line of fetch.txt, and in the "
         "manifest by URL, the zip's two by member",
         lambda: not any("/data/src/data/" in n or "Intro.md" in n for n in names)
         and fetch_txt.count(server.url("pages.zip")) == 2
         and "responses.csv 16 data/src/data/responses.csv" in fetch_txt
         and {e["path"]: (e.get("held"), e.get("url"), e.get("member"))
              for e in yaml.safe_load(manifest)["files"]}["src/book/01 Intro.md"]
         == ("no", server.url("pages.zip"), "book/01 Intro.md") or print(names, fetch_txt)),
        ("a sidecar isn't listed by URL, a book's content alone",
         lambda: sidecar is not None and "only a book's content" in sidecar or print(sidecar)),
        ("--check: a valid project archive, said to be thin",
         lambda: checked.returncode == 0 and "thin archive: 3" in checked.stdout
         or print(checked.stdout, checked.stderr)),
        ("extracting without --fetch refused, nothing written",
         lambda: plain.returncode == 1 and "--fetch" in plain.stderr
         and not os.path.exists(os.path.join(work, "plain"))),
        ("--fetch from the command line refuses this machine's own address, nothing written",
         lambda: refused.returncode == 1 and "isn't on the public internet" in refused.stderr
         and not os.path.exists(os.path.join(work, "refused")) or print(refused.stderr)),
        ("completed from the suite's server, saying first whom it asks and that each sees "
         "this computer's address",
         lambda: fetched.returncode == 0 and "Fetching 3 file(s), from 1 host(s)" in fetched.stdout
         and "sees this computer's address" in fetched.stdout
         and os.path.isfile(os.path.join(out, "src", "book", "01 Intro.md"))),
        ("the project completed is the archive packed whole (compare-projects.py)",
         lambda: compared.returncode == 0 or print(compared.stdout, compared.stderr)),
        ("a file changed on the server isn't taken, nothing written",
         lambda: changed.returncode == 1 and "hash differs" in changed.stderr
         and not os.path.exists(os.path.join(work, "changed")) or print(changed.stderr)),
        ("what a fetch lays out checked again with the whole project, a wrong file refused "
         "and nothing extracted",
         lambda: wrong is not None and "Once fetched" in wrong
         and not os.path.exists(os.path.join(work, "wrong")) or print(wrong)),
        ("the store used again with the server gone",
         lambda: again.returncode == 0 and "in the store already" in again.stdout
         and os.path.isfile(os.path.join(work, "again", "src", "data", "responses.csv"))),
        ("merged, OURS a thin archive and THEIRS the same release whole: the files the thin "
         "one lists by URL taken from THEIRS",
         lambda: merged.returncode == 0 and os.path.isfile(
             os.path.join(merged_folder, "src", "book", "01 Intro.md"))
         and os.path.isfile(os.path.join(merged_folder, "src", "data", "responses.csv"))
         or print(merged.stdout, merged.stderr)),
        ("a fetch.txt naming another address than the manifest refused",
         lambda: elsewhere.returncode == 1 and "another address" in elsewhere.stdout
         or print(elsewhere.stdout)),
    ]


IMPORT_GUARD = r"""
import importlib.abc, os, runpy, sys
allowed = set(sys.stdlib_module_names) | {"yaml", "_yaml"}
lib = os.path.join(sys.argv[1], "lib")
own = {n[:-3] for n in os.listdir(lib) if n.endswith(".py")}
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        top = name.split(".")[0]
        if top not in allowed and top not in own:
            raise ImportError(f"the archive scripts need Python and PyYAML alone: {name}")
        return None
sys.meta_path.insert(0, Guard())
script = sys.argv[2]
sys.argv = [script] + sys.argv[3:]
runpy.run_path(script, run_name="__main__")
"""


def _git_repository(folder, files):
    """A Git repository holding files {path: text}: its commit's hash."""
    os.makedirs(folder)
    git = ["git", "-C", folder, "-c", "user.name=T", "-c", "user.email=t@example.org"]
    subprocess.run(git + ["init", "-q"], check=True)
    for path, text in files.items():
        write(os.path.join(folder, *path.split("/")), text)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "one"], check=True)
    return subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()


def case_fetch_project(work):
    """project.fetch: a file at a URL, an archive's files, and a
    repository's commit. pack-project.py --thin lists what it covers by
    address, checking first that each address serves the project's file;
    the archive extracted with --fetch is the project packed whole;
    fetch-project.py fills a copy lacking those files, the same again;
    an address that no longer serves its file stops packing; and an entry
    with nothing to check against is fetched once, laid out nowhere, and
    its hash proposed."""
    sys.path.insert(0, HERE)
    import fetchsettings
    import httpsserver
    if shutil.which("git") is None:
        return [("project.fetch, packed thin and fetched",
                 lambda: skip("git isn't on the path (docs/installation.md, Requirements)"))]
    site = os.path.join(work, "site")
    intro = "# Intro\n\nHello, **world**.\n"
    markets = "# Markets\n\nSupply.\n"
    responses = "id,answer\n1,yes\n"
    write(os.path.join(site, "intro.md"), intro)
    with zipfile.ZipFile(os.path.join(site, "pages.zip"), "w") as z:
        z.writestr("book/01 Intro.md", "the zip's own, which the file's entry before it wins over\n")
        z.writestr("book/02-markets.md", markets)
        z.writestr("README", "outside within: never laid out\n")
    commit = _git_repository(os.path.join(work, "data"), {"responses.csv": responses})
    server = httpsserver.start(site, os.path.join(work, "tls"))
    if server is None:
        return [("project.fetch, packed thin and fetched",
                 lambda: skip("openssl isn't on the path, so the suite has no HTTPS server "
                              "to fetch from"))]
    server.repositories["/data.git"] = os.path.join(work, "data", ".git")
    digest = fetchsettings.contents_digest({
        "01 Intro.md": hashlib.sha256(b"the zip's own, which the file's entry before it wins "
                                      b"over\n").hexdigest(),
        "02-markets.md": hashlib.sha256(markets.encode()).hexdigest()})
    intro_url, pages_url, data_url = (server.url("intro.md"), server.url("pages.zip"),
                                      server.url("data.git"))
    fetch = f"""  fetch:
    - path: src/book/01 Intro.md
      url: {intro_url}
      sha256: {hashlib.sha256(intro.encode()).hexdigest()}
    - folder: src/book/
      archive: {pages_url}
      within: book/
      digest: "{digest}"
    - folder: src/data/
      repository: {data_url}
      commit: "{commit}"
"""
    folder = book(os.path.join(work, "econ"), PROJECT.replace("  parts:\n", fetch + "  parts:\n"))
    env = server.env(epoch_env())
    store = os.path.join(work, "store")

    def driven(script, *arguments):
        return subprocess.run([sys.executable, "-c", httpsserver.LOOPBACK_DRIVER, ROOT,
                               os.path.join(BIN, script)] + list(arguments),
                              capture_output=True, text=True, env=env)
    full = archives.pack(folder, os.path.join(work, "full.tiproj"), environ=epoch_env())
    thin_path = os.path.join(work, "thin.tiproj")
    packed = driven("pack-project.py", "-d", folder, "--thin", "--store", store, "-o", thin_path)
    manifest = {}
    if os.path.isfile(thin_path):
        with zipfile.ZipFile(thin_path) as z:
            manifest = {e["path"]: e for e in yaml.safe_load(
                z.read("econ-1.2/data/ti-archive.yaml"))["files"]}
    out = os.path.join(work, "out")
    extracted = driven("unpack-project.py", "--fetch", "--store", store, thin_path, "-o", out)
    compared = run("compare-projects.py", full.path, out, env=env)
    lacking = os.path.join(work, "lacking")
    shutil.copytree(folder, lacking, ignore=shutil.ignore_patterns("output"))
    for path in ("src/book/01 Intro.md", "src/book/02-markets.md", "src/data/responses.csv"):
        os.remove(os.path.join(lacking, *path.split("/")))
    filled = driven("fetch-project.py", "-d", lacking, "--store", os.path.join(work, "store2"))
    filled_compared = run("compare-projects.py", full.path, lacking, env=env)
    again = driven("fetch-project.py", "-d", lacking, "--store", os.path.join(work, "store2"))
    # The same with no manifest at the project's top: each entry fetched
    # whole, the archive's files checked by its digest; then again from
    # the store's listing of them, asking the server nothing.
    whole = os.path.join(work, "whole")
    shutil.copytree(lacking, whole, ignore=shutil.ignore_patterns("output"))
    for path in ("src/book/01 Intro.md", "src/book/02-markets.md", "src/data/responses.csv",
                 "ti-archive.yaml"):
        os.remove(os.path.join(whole, *path.split("/")))
    whole_filled = driven("fetch-project.py", "-d", whole, "--store", os.path.join(work, "s5"))
    whole_compared = run("compare-projects.py", full.path, whole, env=env)
    os.remove(os.path.join(whole, "src", "book", "02-markets.md"))
    asked_before = len(server.asked)
    from_listing = driven("fetch-project.py", "-d", whole, "--store", os.path.join(work, "s5"))
    asked_after = len(server.asked)
    # An archive's digest that isn't what it holds: nothing of it laid out.
    # No manifest at the project's top, whose hashes would be taken first.
    wrong_digest = os.path.join(work, "wrong-digest")
    shutil.copytree(lacking, wrong_digest, ignore=shutil.ignore_patterns("output"))
    for path in ("src/book/02-markets.md", "src/data/responses.csv", "ti-archive.yaml"):
        os.remove(os.path.join(wrong_digest, *path.split("/")))
    write(os.path.join(wrong_digest, "project.yaml"),
          read(os.path.join(wrong_digest, "project.yaml")).replace(digest, "sha256:" + "0" * 64))
    differs = driven("fetch-project.py", "-d", wrong_digest, "--store", os.path.join(work, "s4"))
    # The same size, so the hash and not the size is what finds it.
    write(os.path.join(site, "intro.md"), intro.replace("world", "WORLD"))
    moved = driven("pack-project.py", "-d", folder, "--thin", "--store", store, "-o",
                   os.path.join(work, "moved.tiproj"))
    unchecked = driven("pack-project.py", "-d", folder, "--thin", "--thin-unchecked", "-o",
                       os.path.join(work, "unchecked.tiproj"))
    plain = run("pack-project.py", "-d", folder, "--store", store, "-o",
                os.path.join(work, "plain.tiproj"), env=env)
    # A file no manifest lists, its entry giving no hash.
    unpinned = os.path.join(work, "unpinned")
    shutil.copytree(lacking, unpinned)
    yaml_then = read(os.path.join(unpinned, "project.yaml"))
    write(os.path.join(unpinned, "project.yaml"), yaml_then.replace("  parts:\n", (
        "    - path: src/data/more.csv\n"
        f"      url: {server.url('more.csv')}\n  parts:\n")))
    write(os.path.join(site, "more.csv"), responses)
    proposed = driven("fetch-project.py", "-d", unpinned, "--store", os.path.join(work, "s3"))
    proposal = os.path.join(unpinned, "project-fetched.yaml")
    proposal_text = read(proposal) if os.path.isfile(proposal) else ""
    server.stop()
    for done in (packed, extracted, filled):
        if done.returncode != 0:
            print("    " + (done.stdout + done.stderr).strip().replace("\n", "\n    "))
    return [
        ("packed --thin: each file project.fetch covers listed by its address, the first "
         "entry covering it winning, the repository's by its commit; each checked first",
         lambda: packed.returncode == 0
         and "Each of the 3 file(s) is the one its address serves" in packed.stdout
         and manifest.get("src/book/01 Intro.md", {}).get("url") == server.url("intro.md")
         and manifest.get("src/book/02-markets.md", {}).get("member") == "book/02-markets.md"
         and manifest.get("src/data/responses.csv", {}).get("commit") == commit
         and manifest.get("src/data/responses.csv", {}).get("member") == "responses.csv"
         and manifest.get("README.md", {}).get("held") != "no"
         or fail(packed.stdout + packed.stderr + str(manifest))),
        ("extracted with --fetch, by git for the repository's: the project packed whole",
         lambda: extracted.returncode == 0 and compared.returncode == 0
         or fail(compared.stdout + compared.stderr)),
        ("fetch-project.py fills a copy lacking them: the project packed whole, nothing "
         "outside an archive's within laid out",
         lambda: filled.returncode == 0 and filled_compared.returncode == 0
         and not os.path.exists(os.path.join(lacking, "src", "book", "README"))
         or fail(filled.stdout + filled.stderr + filled_compared.stdout)),
        ("fetched again, there's nothing to fetch",
         lambda: again.returncode == 0 and "Nothing to fetch" in again.stdout
         or fail(again.stdout + again.stderr)),
        ("with no manifest, each entry fetched whole and laid out, the archive's files by "
         "its digest: the files of the project packed whole",
         lambda: whole_filled.returncode == 0 and "No file differs." in whole_compared.stdout
         or fail(whole_filled.stdout + whole_filled.stderr + whole_compared.stdout)),
        ("a file gone again is laid out from the store's listing of what was fetched, the "
         "server asked nothing",
         lambda: from_listing.returncode == 0 and asked_after == asked_before
         and os.path.isfile(os.path.join(whole, "src", "book", "02-markets.md"))
         or fail(from_listing.stdout + from_listing.stderr)),
        ("an archive that doesn't hold what its digest says isn't taken: nothing of it "
         "laid out",
         lambda: differs.returncode == 1 and "by its digest" in differs.stderr
         and not os.path.exists(os.path.join(wrong_digest, "src", "book", "02-markets.md"))
         or fail(differs.stdout + differs.stderr)),
        ("an address that no longer serves the project's file stops packing, nothing written",
         lambda: moved.returncode != 0 and "hash differs" in moved.stderr
         and "doesn't serve the project's file" in moved.stderr
         and not os.path.exists(os.path.join(work, "moved.tiproj")) or fail(moved.stderr)),
        ("--thin-unchecked packs without asking, and says so; --store without --thin is "
         "refused",
         lambda: unchecked.returncode == 0 and "weren't fetched" in unchecked.stdout
         and plain.returncode == 2 or fail(unchecked.stderr + plain.stderr)),
        ("an entry with nothing to check against is fetched once, laid out nowhere, and its "
         "hash proposed beside project.yaml",
         lambda: proposed.returncode == 1 and "project-fetched.yaml" in proposed.stdout
         and "sha256: " + hashlib.sha256(responses.encode()).hexdigest() in proposal_text
         and read(os.path.join(unpinned, "project.yaml")) != proposal_text
         and not os.path.exists(os.path.join(unpinned, "src", "data", "more.csv"))
         or fail(proposed.stdout + proposed.stderr + proposal_text)),
    ]


def _hand_bag(path, top, files, fetched=None, tags=None):
    """A zipped bag another tool could have made, with no manifest of
    TextbookImprover's: bagit.txt, its SHA-256 manifest, and data/ holding
    files {path: text}; fetched, {path: text} its fetch.txt lists and it
    doesn't hold; tags, {path: text} it holds as tag files, outside data/
    and in no manifest, as BagIt lets a bag hold them."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"{top}/bagit.txt",
                   "BagIt-Version: 1.0\nTag-File-Character-Encoding: UTF-8\n")
        lines = []
        for name, text in dict(files, **(fetched or {})).items():
            if name in files:
                z.writestr(f"{top}/data/{name}", text)
            lines.append(f"{hashlib.sha256(text.encode()).hexdigest()}  data/{name}\n")
        z.writestr(f"{top}/manifest-sha256.txt", "".join(lines))
        for name, text in (tags or {}).items():
            z.writestr(f"{top}/{name}", text)
        if fetched:
            z.writestr(f"{top}/fetch.txt", "".join(
                f"https://example.org/{name} {len(text.encode())} data/{name}\n"
                for name, text in fetched.items()))
    return path


def case_convert_archive(work):
    """convert.py given a project archive first: checked, extracted into a
    folder named after it, and built there as the release its manifest
    records; a folder there already, -d beside it, the extracting options
    without an archive, and an archive given after an option refused; an
    archive with outputs built without them; an archive changed after
    packing refused, nothing written; a thin one refused without --fetch
    and built with it; and another tool's bag built as a part's sources,
    one with a name beginning with a dot refused."""
    sys.path.insert(0, HERE)
    import httpsserver
    folder = book(os.path.join(work, "econ"))
    built = run("convert.py", "-d", folder, env=epoch_env())
    packed = archives.pack(folder, os.path.join(work, "econ-1.2.tiproj"), environ=epoch_env())
    with_outputs = archives.pack(folder, os.path.join(work, "outputs.tiproj"),
                                 environ=epoch_env(), with_outputs=True)

    def convert(*arguments, cwd=work, env=None, driver=False):
        command = [sys.executable] + (["-c", httpsserver.LOOPBACK_DRIVER, ROOT] if driver
                                      else []) + [os.path.join(BIN, "convert.py")]
        return subprocess.run(command + list(arguments) + ["--no-sandbox", "--quick"],
                              capture_output=True, text=True, cwd=cwd,
                              env=env or epoch_env())
    first = convert(packed.path)
    made = os.path.join(work, "econ-1.2")
    record = yaml.safe_load(read(os.path.join(made, "output", "ti-build.yaml"))) \
        if os.path.isfile(os.path.join(made, "output", "ti-build.yaml")) else {}
    again = convert(packed.path)
    into = convert(packed.path, "--into", "elsewhere")
    with_d = convert(packed.path, "-d", folder)
    fetch_alone = convert("-d", folder, "--fetch")
    shortened = convert(packed.path, "--into", "short", "--fet")
    after = subprocess.run([sys.executable, os.path.join(BIN, "convert.py"), "--quick",
                            packed.path], capture_output=True, text=True, cwd=work)
    outputs_run = convert(with_outputs.path, "--into", "from-outputs")
    outputs_made = os.path.join(work, "from-outputs")
    outputs_built = sorted(os.listdir(os.path.join(outputs_made, "output", "html"))) \
        if os.path.isdir(os.path.join(outputs_made, "output", "html")) else []
    tampered = _repack(packed.path, os.path.join(work, "tampered.tiproj"),
                       lambda name, data: [] if name is None else
                       (name, data.replace(b"Supply.", b"Demand.")
                        if name.endswith("02-markets.md") else data))
    tampered_run = convert(tampered, "--into", "tampered")
    # A thin archive, its responses served by the suite's server.
    site = os.path.join(work, "site")
    os.makedirs(site)
    shutil.copy(os.path.join(folder, "src", "data", "responses.csv"),
                os.path.join(site, "responses.csv"))
    server = httpsserver.start(site, os.path.join(work, "tls"))
    thin_plain = thin_fetched = None
    if server is not None:
        thin = archives.pack(folder, os.path.join(work, "thin.tiproj"), environ=epoch_env(),
                             thin={"src/data/responses.csv": (server.url("responses.csv"),
                                                              None)})
        env = server.env(epoch_env())
        thin_plain = convert(thin.path, "--into", "thin-plain", env=env)
        thin_fetched = convert(thin.path, "--into", "thin", "--fetch", "--store",
                               os.path.join(work, "store"), env=env, driver=True)
        server.stop()
    else:
        skip("openssl isn't on the path, so the suite has no HTTPS server; a thin archive "
             "isn't built")
    # Another tool's bag: its payload a part's sources.
    bag = _hand_bag(os.path.join(work, "plain.zip"), "plain",
                    {"01-intro.md": "# Intro\n\nFrom elsewhere.\n"})
    bag_run = convert(bag)
    dotted = _hand_bag(os.path.join(work, "dotted.zip"), "dotted",
                       {"01-intro.md": "# Intro\n", ".git/config": "[core]\n"})
    dotted_run = convert(dotted)
    # A repository's layout with no dot name, a word in each file.
    layout = _hand_bag(os.path.join(work, "layout.zip"), "layout",
                       {"01-intro.md": "# Intro\n", "figs/HEAD": "dummy\n",
                        "figs/objects/keep": "dummy\n", "figs/refs/keep": "dummy\n"})
    layout_run = convert(layout)
    layout_out = os.path.join(work, "out-layout-bag")
    os.makedirs(layout_out)
    layout_extracted = run("unpack-project.py", layout, cwd=layout_out)
    # A file a coding assistant reads in the payload, a word in it.
    telling = _hand_bag(os.path.join(work, "telling.zip"), "telling",
                        {"01-intro.md": "# Intro\n", "notes/Claude.md": "dummy\n"})
    telling_run = convert(telling)
    telling_out = os.path.join(work, "out-telling-bag")
    os.makedirs(telling_out)
    telling_extracted = run("unpack-project.py", telling, cwd=telling_out)
    # And the same three kinds of name among a bag's tag files, beside
    # bagit.txt, which are written when the bag is extracted whole.
    tagged = _hand_bag(os.path.join(work, "tagged.zip"), "tagged", {"01-intro.md": "# Intro\n"},
                       tags={"AGENTS.md": "dummy\n", ".envrc": "dummy\n", "kept/HEAD": "dummy\n",
                             "kept/objects/keep": "dummy\n", "kept/refs/keep": "dummy\n"})
    tagged_checked = run("unpack-project.py", "--check", tagged)
    tagged_out = os.path.join(work, "out-tagged-bag")
    os.makedirs(tagged_out)
    tagged_extracted = run("unpack-project.py", tagged, cwd=tagged_out)
    incomplete = _hand_bag(os.path.join(work, "incomplete.zip"), "incomplete",
                           {"01-intro.md": "# Intro\n"}, fetched={"02-more.md": "# More\n"})
    incomplete_run = convert(incomplete)
    commands = {}
    for name in ("elsewhere", "thin"):
        path = os.path.join(work, name, "output", "ti-build.yaml")
        if os.path.isfile(path):
            commands[name] = (yaml.safe_load(read(path)).get("run") or {}).get("command") or []
    for done in (built, first):
        if done.returncode != 0:
            print("    " + (done.stdout + done.stderr).strip()[-1500:].replace("\n", "\n    "))
    return [
        ("built from the archive in a folder named after it, said, as the release its "
         "manifest records",
         lambda: first.returncode == 0 and "extracted into econ-1.2" in first.stderr
         and os.path.isfile(os.path.join(made, "output", "html", "01-Intro.html"))
         and (record.get("inputs") or {}).get("manifest") == "the release it records"
         or fail(first.stdout[-800:] + first.stderr[-800:] + str(record.get("inputs")))),
        ("a folder of that name there already is refused, nothing converted; --into names "
         "another",
         lambda: again.returncode != 0 and "is there already" in again.stdout + again.stderr
         and into.returncode == 0
         and os.path.isfile(os.path.join(work, "elsewhere", "output", "html", "01-Intro.html"))
         or fail(again.stdout + again.stderr + into.stderr[-500:])),
        ("-d beside an archive, --fetch without one, an archive given after an option, and "
         "an option's start (--fet) refused, nothing extracted",
         lambda: with_d.returncode != 0 and "one or the other" in with_d.stdout + with_d.stderr
         and shortened.returncode != 0 and "give --fetch in full" in shortened.stderr
         and not os.path.exists(os.path.join(work, "short"))
         and fetch_alone.returncode != 0 and "fetch-project.py" in fetch_alone.stdout
         + fetch_alone.stderr
         and after.returncode != 0 and "give it first" in after.stdout + after.stderr
         or fail(with_d.stdout + fetch_alone.stdout + shortened.stderr + after.stdout
                 + after.stderr)),
        ("an archive with outputs is built without extracting them, and says so",
         lambda: outputs_run.returncode == 0 and "weren't extracted" in outputs_run.stderr
         and "01-Intro.html" in outputs_built
         or fail(outputs_run.stdout[-800:] + outputs_run.stderr[-800:])),
        ("an archive changed after packing is refused, nothing written",
         lambda: tampered_run.returncode != 0
         and "isn't a valid project archive" in tampered_run.stdout + tampered_run.stderr
         and not os.path.exists(os.path.join(work, "tampered"))
         or fail(tampered_run.stdout + tampered_run.stderr)),
        ("a thin archive is refused without --fetch, nothing written, and built with it, "
         "fetched from the suite's server",
         lambda: thin_plain is None or (
             thin_plain.returncode != 0 and "--fetch" in thin_plain.stdout + thin_plain.stderr
             and not os.path.exists(os.path.join(work, "thin-plain"))
             and thin_fetched.returncode == 0
             and "sees this computer's address" in thin_fetched.stdout + thin_fetched.stderr
             and os.path.isfile(os.path.join(work, "thin", "src", "data", "responses.csv"))
             and os.path.isfile(os.path.join(work, "thin", "output", "html", "01-Intro.html")))
         or fail(thin_plain.stdout + thin_plain.stderr + thin_fetched.stdout[-800:]
                 + thin_fetched.stderr[-800:])),
        ("another tool's bag is built as the sources of the part book, a project with no "
         "settings yet, whose sample the run writes",
         lambda: "without TextbookImprover's manifest" in bag_run.stderr
         and "project.yaml not found" in bag_run.stdout + bag_run.stderr
         and os.path.isfile(os.path.join(work, "plain", "src", "book", "01-intro.md"))
         and os.path.isfile(os.path.join(work, "plain", "output", "html", "01-intro.html"))
         and not os.path.exists(os.path.join(work, "plain", "bagit.txt"))
         or fail(bag_run.stdout[-800:] + bag_run.stderr[-800:])),
        ("one holding a name beginning with a dot is refused, nothing written, and so is one "
         "that isn't complete",
         lambda: dotted_run.returncode != 0 and ".git" in dotted_run.stdout + dotted_run.stderr
         and not os.path.exists(os.path.join(work, "dotted"))
         and incomplete_run.returncode != 0
         and "isn't complete" in incomplete_run.stdout + incomplete_run.stderr
         and not os.path.exists(os.path.join(work, "incomplete"))
         or fail(dotted_run.stdout + dotted_run.stderr + incomplete_run.stderr)),
        ("one holding a HEAD beside objects and refs, a repository to Git with no dot name, is "
         "refused as sources, nothing written, and extracted as a bag with the HEAD warned of",
         lambda: layout_run.returncode != 0
         and "figs/HEAD" in layout_run.stdout + layout_run.stderr
         and "repository" in layout_run.stdout + layout_run.stderr
         and not os.path.exists(os.path.join(work, "layout"))
         and layout_extracted.returncode == 0 and "figs/HEAD" in layout_extracted.stdout
         and "repository" in layout_extracted.stdout
         or fail(layout_run.stdout[-500:] + layout_run.stderr[-500:]
                 + layout_extracted.stdout[-500:] + layout_extracted.stderr[-500:])),
        ("one holding a file a coding assistant reads is refused as sources, nothing "
         "written, and extracted as a bag with the file warned of",
         lambda: telling_run.returncode != 0
         and "notes/Claude.md" in telling_run.stdout + telling_run.stderr
         and "coding assistant" in telling_run.stdout + telling_run.stderr
         and not os.path.exists(os.path.join(work, "telling"))
         and telling_extracted.returncode == 0
         and "data/notes/Claude.md, a name a coding assistant" in (
             telling_extracted.stdout + telling_extracted.stderr)
         or fail(telling_run.stdout[-500:] + telling_run.stderr[-500:]
                 + telling_extracted.stdout[-500:] + telling_extracted.stderr[-500:])),
        ("a bag's tag files, which extracting writes beside its data/, are warned of as its "
         "payload is: a dot name, a HEAD beside objects and refs, and a file a coding "
         "assistant reads, when it's checked and when it's extracted",
         lambda: all(done.returncode == 0
                     and "it holds .envrc, under a name starting with a dot" in said
                     and "it holds kept/HEAD beside objects and refs" in said
                     and "it holds AGENTS.md, a name a coding assistant" in said
                     for done in (tagged_checked, tagged_extracted)
                     for said in [done.stdout + done.stderr])
         and os.path.isfile(os.path.join(tagged_out, "tagged", "AGENTS.md"))
         or fail(tagged_checked.stdout[-700:] + tagged_checked.stderr[-700:]
                 + tagged_extracted.stdout[-700:] + tagged_extracted.stderr[-700:])),
        ("the build's record names the folder as -d, and none of the options that "
         "extracted the archive",
         lambda: commands.get("elsewhere") and "-d" in commands["elsewhere"]
         and not any(str(a).startswith(("--into", "--fetch", "--store"))
                     for c in commands.values() for a in c)
         and (server is None or "thin" in commands)
         or fail(commands)),
    ]


def case_python_alone(work):
    """Packing, checking, and extracting need Python and PyYAML alone, a
    build's record packed too, whose warning reads a PDF's pages with
    Pandoc, a program, not a module."""
    if not hasattr(sys, "stdlib_module_names"):
        return [("the archive scripts import nothing but Python's and PyYAML",
                 lambda: skip("Python before 3.10 doesn't list its own modules; the archive "
                              "scripts' imports aren't checked"))]
    folder = book(os.path.join(work, "econ"))

    def guarded(script, *arguments):
        return subprocess.run([sys.executable, "-c", IMPORT_GUARD, ROOT,
                               os.path.join(BIN, script)] + list(arguments),
                              capture_output=True, text=True, env=epoch_env())
    packed = guarded("pack-project.py", "-d", folder)
    built = book(os.path.join(work, "built"))
    run("convert.py", "-d", built, env=epoch_env())
    # A PDF target in the record, so the warning reads the pages.
    _edit_record(built, lambda m: m["parts"]["book"]["targets"].update(
        {"print": {"format": "pdf", "built": "yes"}}))
    packed_record = guarded("pack-project.py", "-d", built)
    import sandbox
    readable = sandbox.available()[0] is not None and shutil.which("pandoc")
    path = archive_of(folder)
    checked = guarded("unpack-project.py", "--check", path or "-")
    out = os.path.join(work, "out")
    extracted = guarded("unpack-project.py", path or "-", "-o", out)
    for done in (packed, packed_record, checked, extracted):
        if done.returncode != 0:
            print("    " + done.stderr.strip().replace("\n", "\n    "))
    return [
        ("pack-project.py packs with nothing imported but Python's and PyYAML",
         lambda: packed.returncode == 0),
        ("and packs a build's record so, reading its pages for the warning on replicating it",
         lambda: packed_record.returncode == 0
         and "It holds the build's record" in packed_record.stdout
         and ("weren't read" not in packed_record.stdout or not readable)),
        ("unpack-project.py checks and extracts so too",
         lambda: checked.returncode == 0 and extracted.returncode == 0
         and os.path.isfile(os.path.join(out, "project.yaml"))),
    ]


def _version(folder, version):
    """project.yaml, 1.2's, given another version."""
    write(os.path.join(folder, "project.yaml"),
          PROJECT.replace('version: "1.2"', f'version: "{version}"'))


def _lineage_of(path):
    import yaml
    with zipfile.ZipFile(path) as z:
        name = [n for n in z.namelist() if n.endswith("/data/ti-archive.yaml")][0]
        return yaml.safe_load(z.read(name)) or {}


def case_compare(work):
    """compare-projects.py: two releases, an archive and a folder, an
    adaptation, two releases from one, and what it refuses; the lineage
    packing writes, which says how they're related."""
    folder = book(os.path.join(work, "econ"))
    alt = os.path.join(folder, "sidecars", "book", "image-alt.csv")
    write(alt, "Image,Alt\npic/a.png,A red square\npic/b.png,A blue circle\n"
               "pic/e.png,Plain\npic/f.png,A sum\n")
    first = os.path.join(work, "econ-1.2.tiproj")
    packed_a = run("pack-project.py", "-d", folder, "-o", first, env=epoch_env())
    # The next release: settings, a sidecar's rows, a page, a new page, and
    # a file whose line ends alone changed.
    _version(folder, "1.3")
    write(alt, "Image,Alt\npic/a.png,A red square on white\npic/c.png,[decorative]\n"
               "pic/e.png,\x1b[31mRed\x1b[0m\npic/f.png,=1+2\n")
    write(os.path.join(folder, "src", "book", "02-markets.md"),
          "# Markets\n\nSupply and demand.\n\nMore.\n")
    write(os.path.join(folder, "src", "book", "03-trade.md"), "# Trade\n")
    write(os.path.join(folder, "notes", "adapting.txt"), "Notes for adapters.\r\n")
    second = os.path.join(work, "econ-1.3.tiproj")
    packed_b = run("pack-project.py", "-d", folder, "-o", second, env=epoch_env())
    lineage_b = _lineage_of(second).get("lineage") if packed_b.returncode == 0 else None
    inputs_a = _lineage_of(first).get("digests", {}).get("inputs") \
        if packed_a.returncode == 0 else None
    report = os.path.join(work, "changes.csv")
    compared = run("compare-projects.py", first, second, "--report", report,
                   "--diff", "src/book/02-markets.md")
    rows = []
    if os.path.isfile(report):
        import csv
        with open(report, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
    same = run("compare-projects.py", second, folder)
    write(os.path.join(folder, "src", "book", "01 Intro.md"), "# Intro\n\nHello again.\n")
    edited = run("compare-projects.py", second, folder)
    write(os.path.join(folder, "src", "book", "01 Intro.md"), "# Intro\n\nHello, **world**.\n")
    # An adaptation of 1.3, its original in based_on with 1.3's inputs.
    adapted = os.path.join(work, "adapted")
    shutil.copytree(folder, adapted)
    inputs_b = _lineage_of(second).get("digests", {}).get("inputs") \
        if packed_b.returncode == 0 else ""
    write(os.path.join(adapted, "project.yaml"), PROJECT.replace(
        'version: "1.2"', 'version: "1.0"').replace(
        "identifier: org.example.econ", "identifier: org.example.econ-local") + (
        "  based_on:\n    - title: Principles of Economics\n"
        "      identifier: org.example.econ\n      version: \"1.3\"\n"
        f"      inputs: \"{inputs_b}\"\n"))
    third = os.path.join(work, "econ-local-1.0.tiproj")
    packed_c = run("pack-project.py", "-d", adapted, "-o", third, env=epoch_env())
    across = run("compare-projects.py", first, third)
    # Another release from 1.2: extracted, changed, released as 1.2.1.
    fork = os.path.join(work, "fork")
    extracted = run("unpack-project.py", first, "-o", fork)
    _version(fork, "1.2.1")
    write(os.path.join(fork, "src", "book", "02-markets.md"), "# Markets\n\nDemand.\n")
    fourth = os.path.join(work, "econ-1.2.1.tiproj")
    packed_d = run("pack-project.py", "-d", fork, "-o", fourth, env=epoch_env())
    siblings = run("compare-projects.py", second, fourth)
    # What it refuses: an archive changed after packing, a folder that's
    # no project's, and a path that isn't there.
    broken = os.path.join(work, "broken.tiproj")
    if os.path.isfile(first):
        with zipfile.ZipFile(first) as source, zipfile.ZipFile(broken, "w") as out:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename.endswith("02-markets.md"):
                    data += b"tampered\n"
                out.writestr(info, data)
    tampered = run("compare-projects.py", broken, second)
    os.makedirs(os.path.join(work, "plain"))
    plain = run("compare-projects.py", os.path.join(work, "plain"), second)
    missing = run("compare-projects.py", os.path.join(work, "nothing.tiproj"), second)
    for done in (packed_a, packed_b, packed_c, packed_d, extracted):
        if done.returncode != 0:
            print("    " + (done.stderr or done.stdout).strip().replace("\n", "\n    "))
    said = compared.stdout

    def row(change, key="", field=""):
        return [r for r in rows if r["change"] == change and r["key"] == key
                and r["field"] == field]
    return [
        ("packing a new version writes a lineage naming the release before, by its inputs",
         lambda: isinstance(lineage_b, list) and len(lineage_b) == 1
         and lineage_b[0].get("relation") == "revision"
         and lineage_b[0].get("version") == "1.2" and lineage_b[0].get("inputs") == inputs_a
         or fail(lineage_b)),
        ("compare-projects.py says the second came from the first, a revision, and exits 1",
         lambda: compared.returncode == 1 and "came from econ-1.2.tiproj: a revision of it"
         in said or fail(said + compared.stderr)),
        ("it says the version, a sidecar's rows changed, removed, and added, by their keys",
         lambda: 'project.version: "1.2" → "1.3"' in said
         and 'row pic/a.png: Alt "A red square" → "A red square on white"' in said
         and "row removed pic/b.png" in said and "row added pic/c.png" in said
         or fail(said)),
        ("a page's lines added and removed, a page added, and line ends alone said as such",
         lambda: "src/book/02-markets.md (source, book): 3 line(s) added, 1 removed" in said
         and "added    src/book/03-trade.md" in said
         and "notes/adapting.txt (extra): only its line ends" in said or fail(said)),
        ("--diff gives the page's lines",
         lambda: "-Supply.\n+Supply and demand." in said or fail(said)),
        ("a cell's escape sequence is shown as its escape, never sent to the terminal",
         lambda: "\x1b" not in said and "\\x1b[31mRed" in said or fail(repr(said))),
        ("--report has every difference, a formula-like cell guarded and the escape as it is",
         lambda: row("row changed", "pic/a.png", "Alt")
         and row("row changed", "pic/a.png", "Alt")[0]["after"] == "A red square on white"
         and row("row changed", "pic/f.png", "Alt")[0]["after"] == "'=1+2"
         and row("row changed", "pic/e.png", "Alt")[0]["after"] == "\x1b[31mRed\x1b[0m"
         and any(r["path"] == "src/book/03-trade.md" and r["change"] == "added" for r in rows)
         or fail(rows)),
        ("an archive and the folder it was packed from hold the same inputs: exit 0",
         lambda: same.returncode == 0 and "They hold the same inputs" in same.stdout
         and "Nothing differs" in same.stdout or fail(same.stdout + same.stderr)),
        ("the folder changed since: said so, and the page that changed",
         lambda: edited.returncode == 1 and "came from econ-1.3.tiproj: changed since it was "
         "packed" in edited.stdout and "src/book/01 Intro.md" in edited.stdout
         or fail(edited.stdout + edited.stderr)),
        ("an adaptation of the second, compared with the first: a revision, then an adaptation",
         lambda: across.returncode == 1 and "came from econ-1.2.tiproj: a revision, then an "
         "adaptation (2 steps)" in across.stdout
         and 'project.identifier: "org.example.econ" → "org.example.econ-local"'
         in across.stdout or fail(across.stdout + across.stderr)),
        ("two releases from the first: both came from it",
         lambda: siblings.returncode == 1 and "Both came from org.example.econ version 1.2"
         in siblings.stdout or fail(siblings.stdout + siblings.stderr)),
        ("an archive changed after packing is refused, naming its problem, exit 2",
         lambda: tampered.returncode == 2 and "isn't a valid project archive" in tampered.stderr
         and "02-markets.md" in tampered.stderr or fail(tampered.stderr + tampered.stdout)),
        ("a folder that's no project's, and a path that isn't there, exit 2",
         lambda: plain.returncode == 2 and "neither a project's" in plain.stderr
         and missing.returncode == 2 and "isn't there" in missing.stderr
         or fail(plain.stderr + missing.stderr)),
    ]


def case_merge(work):
    """compare-projects.py --merge: a release, a newer one, and a copy of
    the first changed, merged three ways, cleanly and with conflicts; two
    ways, with and without a folder's manifest to tell files by; a side
    holding what BASE does; an adaptation pulling in its original's new
    release; and what it refuses."""
    env = epoch_env()
    folder = book(os.path.join(work, "econ"))

    def alt(root):
        return os.path.join(root, "sidecars", "book", "image-alt.csv")

    def page(root, name="02-markets.md"):
        return os.path.join(root, "src", "book", name)

    def edit(path, old, new):
        write(path, read(path).replace(old, new))
    write(alt(folder), "Image,Alt\npic/a.png,Red\npic/b.png,Blue\npic/c.png,Green\n")
    write(page(folder), "# Markets\n\nOne.\n\nTwo.\n\nThree.\n\nFour.\n")
    write(os.path.join(folder, "conversion.yaml"),
          "# targets\ndefaults:\n  html:\n    toc_depth: 2   # the contents\n"
          "targets:\n  html: {format: html}\n")
    with open(os.path.join(folder, "src", "book", "chart.png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\nbase")
    base = os.path.join(work, "econ-1.2.tiproj")
    packed = [run("pack-project.py", "-d", folder, "-o", base, env=env)]
    # THEIRS, the next release: a row changed and one added, a line, a new
    # page, a setting, and the picture.
    theirs_folder = os.path.join(work, "theirs")
    shutil.copytree(folder, theirs_folder)
    _version(theirs_folder, "1.3")
    write(alt(theirs_folder), "Image,Alt\npic/a.png,Red\npic/b.png,Blue sky\npic/c.png,Green\n"
                              "pic/d.png,New\n")
    write(page(theirs_folder), "# Markets\n\nOne.\n\nTwo, theirs.\n\nThree.\n\nFour.\n")
    write(page(theirs_folder, "03-trade.md"), "# Trade\n")
    edit(os.path.join(theirs_folder, "conversion.yaml"), "toc_depth: 2", "toc_depth: 3")
    with open(os.path.join(theirs_folder, "src", "book", "chart.png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\ntheirs")
    theirs = os.path.join(work, "econ-1.3.tiproj")
    packed.append(run("pack-project.py", "-d", theirs_folder, "-o", theirs, env=env))
    # OURS, the first extracted and changed elsewhere: another row, another
    # line, and a comment in the settings.
    ours = os.path.join(work, "ours")
    packed.append(run("unpack-project.py", base, "-o", ours))
    write(alt(ours), "Image,Alt\npic/a.png,Red square\npic/b.png,Blue\npic/c.png,Green\n")
    write(page(ours), "# Markets\n\nOne.\n\nTwo.\n\nThree.\n\nFour, ours.\n")
    edit(os.path.join(ours, "conversion.yaml"), "# targets", "# targets, ours")
    clean = os.path.join(work, "clean")
    merged = run("compare-projects.py", "--merge", ours, theirs, "--base", base, "-o", clean)

    def got(root, *names):
        path = os.path.join(root, *names)
        return read(path) if os.path.isfile(path) else ""
    import yaml
    kept = yaml.safe_load(got(clean, "ti-archive.yaml") or "{}") or {}
    sys.path.insert(0, os.path.join(ROOT, "lib"))
    import projectarchive
    stops = projectarchive.check(projectarchive.read(clean), projectarchive.manifest(clean)) \
        if kept else None
    # Conflicts: OURS changes THEIRS' row and line too, and the picture.
    write(alt(ours), "Image,Alt\npic/a.png,Red square\npic/b.png,\x1b[31mBlue ours\n"
                     "pic/c.png,Green\n")
    write(page(ours), "# Markets\n\nOne.\n\nTwo, ours.\n\nThree.\n\nFour, ours.\n")
    with open(os.path.join(ours, "src", "book", "chart.png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\nours")
    torn = os.path.join(work, "torn")
    conflicted = run("compare-projects.py", "--merge", ours, theirs, "--base", base, "-o", torn)
    conflicts = got(torn, "merge", "conflicts.csv")
    # Two ways: two archives, and a folder whose manifest names BASE.
    two = os.path.join(work, "two")
    two_way = run("compare-projects.py", "--merge", theirs, base, "-o", two)
    hashed = os.path.join(work, "hashed")
    by_hashes = run("compare-projects.py", "--merge", ours, theirs, "-o", hashed)
    # A side holding what BASE does: the merged folder is the other.
    ahead = os.path.join(work, "ahead")
    forward = run("compare-projects.py", "--merge", base, theirs, "--base", folder, "-o", ahead)
    # An adaptation of 1.2 pulling in 1.3.
    adapted = os.path.join(work, "adapted")
    packed.append(run("unpack-project.py", base, "-o", adapted))
    inputs_base = (projectarchive.read(adapted) or {}).get("digests", {}).get("inputs", "") \
        if os.path.isdir(adapted) else ""
    write(os.path.join(adapted, "project.yaml"), PROJECT.replace(
        'version: "1.2"', 'version: "1.0"').replace(
        "identifier: org.example.econ", "identifier: org.example.econ-local") + (
        "  based_on:\n    - title: Principles of Economics\n"
        "      identifier: org.example.econ\n      version: \"1.2\"\n"
        f"      inputs: \"{inputs_base}\"\n"))
    pulled = os.path.join(work, "pulled")
    pulling = run("compare-projects.py", "--merge", adapted, theirs, "--base", base, "-o", pulled)
    pulled_settings = yaml.safe_load(got(pulled, "project.yaml") or "{}") or {}
    original = ((pulled_settings.get("project") or {}).get("based_on") or [{}])[0]
    inputs_theirs = ""
    if os.path.isfile(theirs):
        with zipfile.ZipFile(theirs) as z:
            name = [n for n in z.namelist() if n.endswith("/data/ti-archive.yaml")][0]
            inputs_theirs = (yaml.safe_load(z.read(name)) or {}).get("digests", {}).get("inputs")
    # What it refuses.
    same_path = run("compare-projects.py", "--merge", ours, theirs, "--base", ours,
                    "-o", os.path.join(work, "never"))
    os.makedirs(os.path.join(work, "full"))
    write(os.path.join(work, "full", "x.txt"), "x")
    not_empty = run("compare-projects.py", "--merge", ours, theirs, "--base", base,
                    "-o", os.path.join(work, "full"))
    no_output = run("compare-projects.py", "--merge", ours, theirs)
    inside = run("compare-projects.py", "--merge", ours, theirs, "--base", base,
                 "-o", os.path.join(ours, "merged"))
    # A folder side whose src/ is a link out of it: refused, the names in
    # the folder it leads to never listed. A page that is a link: named,
    # never written.
    away = os.path.join(work, "away")
    led = os.path.join(work, "led")
    shutil.copytree(folder, led)
    shutil.move(os.path.join(led, "src"), away)
    write(os.path.join(away, "book", "secret-notes.md"), "# Not the book's\n")
    os.symlink(away, os.path.join(led, "src"))
    led_compared = run("compare-projects.py", base, led)
    led_merged = run("compare-projects.py", "--merge", base, led, "-o",
                     os.path.join(work, "led-merged"))
    linking = os.path.join(work, "linking")
    shutil.copytree(folder, linking)
    write(os.path.join(work, "outside.md"), "# Outside\n")
    os.symlink(os.path.join(work, "outside.md"), page(linking, "04-linked.md"))
    link_merged = os.path.join(work, "link-merged")
    linked_page = run("compare-projects.py", "--merge", base, linking, "-o", link_merged)
    # THEIRS adds a file a coding assistant takes for its instructions, a
    # word in it: refused, nothing written. OURS' own is taken.
    telling = os.path.join(work, "telling")
    shutil.copytree(folder, telling)
    write(page(telling, "notes/Claude.md"), "dummy\n")
    told_merged = run("compare-projects.py", "--merge", base, telling, "-o",
                      os.path.join(work, "told-merged"))
    own_merged = run("compare-projects.py", "--merge", telling, base, "-o",
                     os.path.join(work, "own-merged"))
    # OURS holds such a file of its own, as BASE does, and has changed a
    # page; THEIRS changes the file's word: refused, since the name would
    # be OURS' and the word THEIRS'. Where THEIRS changes another page
    # only, OURS' own is kept as OURS has it.
    ours_own, ours_same, theirs_word, theirs_page = (os.path.join(work, n) for n in (
        "ours-own", "ours-same", "theirs-word", "theirs-page"))
    for copy in (ours_own, ours_same, theirs_word, theirs_page):
        shutil.copytree(telling, copy)
    write(page(ours_own), read(page(ours_own)) + "\nA line of OURS'.\n")
    write(page(theirs_word, "notes/Claude.md"), "dummy, as THEIRS has it\n")
    write(page(theirs_page, "01 Intro.md"), read(page(theirs_page, "01 Intro.md"))
          + "\nA line of THEIRS'.\n")
    word_merged = run("compare-projects.py", "--merge", ours_own, theirs_word, "--base",
                      telling, "-o", os.path.join(work, "word-merged"))
    same_merged = run("compare-projects.py", "--merge", ours_same, theirs_word, "--base",
                      telling, "-o", os.path.join(work, "same-merged"))
    page_merged = run("compare-projects.py", "--merge", ours_own, theirs_page, "--base",
                      telling, "-o", os.path.join(work, "page-merged"))
    for done in packed:
        if done.returncode != 0:
            print("    " + (done.stderr or done.stdout).strip().replace("\n", "\n    "))
    return [
        ("a clean three-way merge: exit 0, and nothing conflicts",
         lambda: merged.returncode == 0 and "Nothing conflicts" in merged.stdout
         and not os.path.exists(os.path.join(clean, "merge")) or fail(merged.stdout
                                                                      + merged.stderr)),
        ("each side's rows merged by key, THEIRS' row added, OURS' and THEIRS' changes kept",
         lambda: got(clean, "sidecars", "book", "image-alt.csv").lstrip("﻿")
         == "Image,Alt\npic/a.png,Red square\npic/b.png,Blue sky\npic/c.png,Green\n"
            "pic/d.png,New\n" or fail(got(clean, "sidecars", "book", "image-alt.csv"))),
        ("a page's lines merged three ways, a new page and the picture taken from THEIRS",
         lambda: got(clean, "src", "book", "02-markets.md")
         == "# Markets\n\nOne.\n\nTwo, theirs.\n\nThree.\n\nFour, ours.\n"
         and got(clean, "src", "book", "03-trade.md") == "# Trade\n"
         and open(os.path.join(clean, "src", "book", "chart.png"), "rb").read().endswith(
             b"theirs") or fail(got(clean, "src", "book", "02-markets.md"))),
        ("settings merged by key into OURS' text, its comments kept, THEIRS' version not",
         lambda: "# targets, ours" in got(clean, "conversion.yaml")
         and "toc_depth: 3   # the contents" in got(clean, "conversion.yaml")
         and 'version: "1.2"' in got(clean, "project.yaml")
         or fail(got(clean, "conversion.yaml") + got(clean, "project.yaml"))),
        ("its manifest OURS', so a run stops on it until it's given a new version",
         lambda: (kept.get("project") or {}).get("version") == "1.2" and stops is not None
         and stops.state == "changed" or fail((kept.get("project"), stops))),
        ("conflicts: exit 1, OURS' side kept, THEIRS' non-conflicting change still taken",
         lambda: conflicted.returncode == 1
         and got(torn, "src", "book", "02-markets.md")
         == "# Markets\n\nOne.\n\nTwo, ours.\n\nThree.\n\nFour, ours.\n"
         and open(os.path.join(torn, "src", "book", "chart.png"), "rb").read().endswith(b"ours")
         and "pic/d.png,New" in got(torn, "sidecars", "book", "image-alt.csv")
         and "pic/b.png,\x1b[31mBlue ours" in got(torn, "sidecars", "book", "image-alt.csv")
         or fail(conflicted.stdout + conflicted.stderr)),
        ("merge/ holds THEIRS' and BASE's copies, and conflicts.csv each conflict",
         lambda: got(torn, "merge", "theirs", "src", "book", "02-markets.md")
         == read(page(theirs_folder))
         and got(torn, "merge", "base", "src", "book", "02-markets.md") == read(page(folder))
         and os.path.isfile(os.path.join(torn, "merge", "theirs", "src", "book", "chart.png"))
         and "row,pic/b.png" in conflicts and "lines,line 5" in conflicts
         and "src/book/chart.png" in conflicts or fail(conflicts)),
        ("a conflicting cell's escape sequence shown as its escape",
         lambda: "\x1b" not in conflicted.stdout and "\\x1b[31mBlue ours" in conflicted.stdout
         or fail(repr(conflicted.stdout))),
        ("two ways: what one side alone has kept, what both have and differs a conflict, "
         "text not merged by lines, and it says so",
         lambda: two_way.returncode == 1 and "Without BASE" in two_way.stdout
         and got(two, "src", "book", "03-trade.md") == "# Trade\n"
         and "src/book/02-markets.md: changed on both sides" in two_way.stdout
         and not os.path.exists(os.path.join(two, "merge", "base"))
         or fail(two_way.stdout + two_way.stderr)),
        ("two ways from a folder whose manifest names BASE: a file one side changed taken by "
         "the hashes",
         lambda: by_hashes.returncode == 1 and "told by the hashes" in by_hashes.stdout
         and got(hashed, "src", "book", "03-trade.md") == "# Trade\n"
         and "toc_depth: 3" not in got(hashed, "conversion.yaml")
         or fail(by_hashes.stdout + by_hashes.stderr)),
        ("OURS holding what BASE does: the merged folder is THEIRS as it is, exit 0",
         lambda: forward.returncode == 0 and "the merged folder is THEIRS as it is"
         in forward.stdout and 'version: "1.3"' in got(ahead, "project.yaml")
         or fail(forward.stdout + forward.stderr)),
        ("an adaptation pulling in its original's new release: based_on names it",
         lambda: pulling.returncode == 0 and original.get("version") == "1.3"
         and original.get("inputs") == inputs_theirs
         and (pulled_settings.get("project") or {}).get("identifier")
         == "org.example.econ-local" or fail(pulling.stdout + pulling.stderr
                                            + repr(original))),
        ("one path as two sides, an -o that isn't empty or is inside a side, and no -o: "
         "refused, exit 2",
         lambda: same_path.returncode == 2 and "OURS and BASE are the same" in same_path.stderr
         and not os.path.exists(os.path.join(work, "never"))
         and not_empty.returncode == 2 and "isn't an empty folder" in not_empty.stderr
         and no_output.returncode == 2 and inside.returncode == 2
         and not os.path.exists(os.path.join(ours, "merged"))
         or fail(same_path.stderr + not_empty.stderr + no_output.stderr + inside.stderr)),
        ("a folder whose src/ is a link is refused, compared or merged, and nothing in "
         "the folder it leads to is named",
         lambda: led_compared.returncode == 2 and led_merged.returncode == 2
         and "can't be compared" in led_compared.stderr and "is a link" in led_compared.stderr
         and "secret-notes" not in led_compared.stdout + led_compared.stderr
         and not os.path.exists(os.path.join(work, "led-merged"))
         or fail(led_compared.stdout + led_compared.stderr + led_merged.stderr)),
        ("a page that is a link is named as one, and not written",
         lambda: linked_page.returncode == 0
         and "a link in the side it's taken from: src/book/04-linked.md" in linked_page.stdout
         and not os.path.lexists(page(link_merged, "04-linked.md"))
         or fail(linked_page.stdout + linked_page.stderr)),
        ("a file a coding assistant takes for its instructions, from THEIRS, is refused, "
         "named, and nothing written; OURS' own is merged",
         lambda: told_merged.returncode == 2
         and "src/book/notes/Claude.md has a name a coding assistant" in told_merged.stderr
         and not os.path.exists(os.path.join(work, "told-merged"))
         and own_merged.returncode == 0
         and os.path.isfile(os.path.join(work, "own-merged", "src", "book", "notes",
                                         "Claude.md"))
         or fail(told_merged.stdout + told_merged.stderr + own_merged.stderr)),
        ("OURS' own file of such a name isn't written as THEIRS changed it, where OURS has "
         "changed other files and where it holds BASE's as they are; nothing is written",
         lambda: all(done.returncode == 2
                     and "src/book/notes/Claude.md is OURS' own" in done.stderr
                     and "as THEIRS changed it" in done.stderr
                     and "Nothing was written" in done.stderr
                     for done in (word_merged, same_merged))
         and not os.path.exists(os.path.join(work, "word-merged"))
         and not os.path.exists(os.path.join(work, "same-merged"))
         or fail(word_merged.stdout + word_merged.stderr + same_merged.stdout
                 + same_merged.stderr)),
        ("and it's kept as OURS has it where THEIRS changes another page",
         lambda: page_merged.returncode == 0
         and read(os.path.join(work, "page-merged", "src", "book", "notes", "Claude.md"))
         == "dummy\n"
         and "A line of THEIRS'." in read(os.path.join(work, "page-merged", "src", "book",
                                                      "01 Intro.md"))
         or fail(page_merged.stdout + page_merged.stderr)),
    ]


def case_merge_ours_reads(work):
    """compare-projects.py --merge refusing below yes a file THEIRS changes
    that OURS' own raw LaTeX reads by its name, \\input{extra/notes.txt},
    which a build at yes runs as OURS' own, saying what reads it; a file no
    LaTeX of OURS' reads taken; and --trust-latex yes taking both."""
    env = epoch_env()
    folder = book(os.path.join(work, "econ"))
    write(os.path.join(folder, "src", "book", "01 Intro.md"),
          "# Intro\n\n```{=latex}\n\\input{extra/notes.txt}\n```\n")
    write(os.path.join(folder, "src", "book", "extra", "notes.txt"), "Words.\n")
    write(os.path.join(folder, "src", "book", "extra", "other.txt"), "Other words.\n")
    base = os.path.join(work, "econ-1.2.tiproj")
    packed = [run("pack-project.py", "-d", folder, "-o", base, env=env)]
    theirs_folder = os.path.join(work, "theirs")
    shutil.copytree(folder, theirs_folder)
    _version(theirs_folder, "1.3")
    write(os.path.join(theirs_folder, "src", "book", "extra", "notes.txt"), "Changed words.\n")
    theirs = os.path.join(work, "econ-1.3.tiproj")
    packed.append(run("pack-project.py", "-d", theirs_folder, "-o", theirs, env=env))
    other_folder = os.path.join(work, "other")
    shutil.copytree(folder, other_folder)
    _version(other_folder, "1.3")
    write(os.path.join(other_folder, "src", "book", "extra", "other.txt"), "Changed words.\n")
    other = os.path.join(work, "econ-1.3b.tiproj")
    packed.append(run("pack-project.py", "-d", other_folder, "-o", other, env=env))
    refused = run("compare-projects.py", "--merge", folder, theirs, "--base", base, "-o",
                  os.path.join(work, "refused"))
    taken_to = os.path.join(work, "taken")
    taken = run("compare-projects.py", "--merge", folder, theirs, "--base", base, "-o",
                taken_to, "--trust-latex", "yes")
    unread_to = os.path.join(work, "unread")
    unread = run("compare-projects.py", "--merge", folder, other, "--base", base, "-o",
                 unread_to)
    notes = os.path.join(taken_to, "src", "book", "extra", "notes.txt")
    return [
        ("the sides packed", lambda: all(p.returncode == 0 for p in packed)
         or fail("\n".join(p.stderr for p in packed if p.returncode))),
        ("at onlysafe, a file THEIRS changes that OURS' raw LaTeX reads is refused, naming "
         "what reads it; nothing written",
         lambda: refused.returncode == 2
         and "src/book/extra/notes.txt: a file: OURS' own LaTeX reads it "
             "(\\input{extra/notes.txt} in src/book/01 Intro.md)" in refused.stderr
         and "Nothing was written" in refused.stderr
         and not os.path.exists(os.path.join(work, "refused", "src"))
         or fail(refused.stdout + refused.stderr)),
        ("at yes, it's taken",
         lambda: taken.returncode == 0 and os.path.isfile(notes)
         and read(notes) == "Changed words.\n" or fail(taken.stdout + taken.stderr)),
        ("a file THEIRS changes that no LaTeX of OURS' reads is taken at onlysafe",
         lambda: unread.returncode == 0
         and read(os.path.join(unread_to, "src", "book", "extra", "other.txt"))
         == "Changed words.\n" or fail(unread.stdout + unread.stderr)),
    ]


def case_merge_trust(work):
    """compare-projects.py --merge held to --trust-latex, onlysafe by
    default: what THEIRS brings refused, each named, nothing written,
    OURS' own LaTeX left to the person; the whole THEIRS where OURS holds
    what BASE does; an environment the merged page begins and doesn't end
    though neither side's page does; and --trust-latex yes taking it."""
    env = epoch_env()
    folder = book(os.path.join(work, "econ"))

    def page(root, name="02-markets.md"):
        return os.path.join(root, "src", "book", name)
    lines = ["# Markets", "", "```{=latex}", "\\begin{center}", "```", "", "Words.", "",
             "```{=latex}", "\\end{center}", "```", "", "After.", "", "Last.", ""]
    write(page(folder), "\n".join(lines))
    write(os.path.join(folder, "conversion.yaml"), "targets:\n  html: {format: html}\n")
    base = os.path.join(work, "econ-1.2.tiproj")
    packed = [run("pack-project.py", "-d", folder, "-o", base, env=env)]
    # THEIRS: a page of its own whose formula runs Lua, a file named as one
    # of TeX's, a setting naming a metadata file, and a page the layout
    # list takes; and at the part's top a face's .fontspec, which fontspec
    # reads as TeX, and a page named as LaTeX names its job's own files,
    # which latex-lab reads as TeX, though both hold words alone.
    theirs_folder = os.path.join(work, "theirs")
    shutil.copytree(folder, theirs_folder)
    _version(theirs_folder, "1.3")
    write(page(theirs_folder, "03-trade.md"), "# Trade\n\n$\\directlua{x}$\n")
    write(page(theirs_folder, "04-plain.md"), "# Plain\n\n```{=latex}\n\\newpage\n```\n")
    write(page(theirs_folder, "upquote.sty"), "\\directlua{x}\n")
    write(page(theirs_folder, "IBMPlexSerif.fontspec"), "Words.\n")
    write(page(theirs_folder, "input-mathml.html"), "<p>Words.</p>\n")
    write(os.path.join(theirs_folder, "conversion.yaml"),
          "targets:\n  html: {format: html}\n  pdf: {format: pdf, pdf: {metadata: meta.yaml}}\n")
    theirs = os.path.join(work, "econ-1.3.tiproj")
    packed.append(run("pack-project.py", "-d", theirs_folder, "-o", theirs, env=env))
    # OURS: 1.2 extracted, its own raw LaTeX in its own page.
    ours = os.path.join(work, "ours")
    packed.append(run("unpack-project.py", base, "-o", ours))
    write(page(ours, "01 Intro.md"), "# Intro\n\n```{=latex}\n\\input{mine}\n```\n")
    refused_to = os.path.join(work, "refused")
    refused = run("compare-projects.py", "--merge", ours, theirs, "--base", base, "-o",
                  refused_to)
    taken_to = os.path.join(work, "taken")
    taken = run("compare-projects.py", "--merge", ours, theirs, "--base", base, "-o", taken_to,
                "--trust-latex", "yes")
    # OURS holding what BASE does: the merged folder is THEIRS as it is.
    whole_to = os.path.join(work, "whole")
    whole = run("compare-projects.py", "--merge", folder, theirs, "--base", base, "-o",
                whole_to)
    # Neither side's page begins an environment it doesn't end; merged, it
    # does: THEIRS moves the end of center past its last line, which OURS
    # changes too, so that stretch keeps OURS' line, and the move's other
    # half, the end taken out, is THEIRS'.
    theirs2_folder = os.path.join(work, "theirs2")
    shutil.copytree(folder, theirs2_folder)
    _version(theirs2_folder, "1.3")
    write(page(theirs2_folder), "\n".join(lines[:8] + lines[12:14] + [
        "Last, theirs.", "", "`\\end{center}`{=latex}", ""]))
    theirs2 = os.path.join(work, "econ-1.3b.tiproj")
    packed.append(run("pack-project.py", "-d", theirs2_folder, "-o", theirs2, env=env))
    ours2 = os.path.join(work, "ours2")
    packed.append(run("unpack-project.py", base, "-o", ours2))
    write(page(ours2), "\n".join(lines[:14] + ["Last, ours.", ""]))
    open_to = os.path.join(work, "open")
    opened = run("compare-projects.py", "--merge", ours2, theirs2, "--base", base, "-o",
                 open_to)
    opened_yes = run("compare-projects.py", "--merge", ours2, theirs2, "--base", base, "-o",
                     os.path.join(work, "open-yes"), "--trust-latex", "yes")
    alone = run("compare-projects.py", "--merge", folder, theirs2, "--base", base, "-o",
                os.path.join(work, "alone"))
    # THEIRS' line in conflict with OURS', so the merged page keeps OURS':
    # THEIRS' page is still checked as THEIRS has it.
    theirs3_folder = os.path.join(work, "theirs3")
    shutil.copytree(folder, theirs3_folder)
    _version(theirs3_folder, "1.3")
    write(page(theirs3_folder), "\n".join(lines[:14] + ["Last, `\\directlua{x}`{=latex}.", ""]))
    theirs3 = os.path.join(work, "econ-1.3c.tiproj")
    packed.append(run("pack-project.py", "-d", theirs3_folder, "-o", theirs3, env=env))
    torn = run("compare-projects.py", "--merge", ours2, theirs3, "--base", base, "-o",
               os.path.join(work, "torn"))
    merged_page = read(page(os.path.join(work, "open-yes"))) \
        if os.path.isfile(page(os.path.join(work, "open-yes"))) else ""
    wrong = run("compare-projects.py", ours, theirs, "--trust-latex", "yes")
    # unpack-project.py's report of what a PDF's build at onlysafe would refuse.
    told = run("unpack-project.py", theirs, "-o", os.path.join(work, "told"))
    checked = run("unpack-project.py", "--check", theirs)
    # And of a book of HTML alone, whose build runs no TeX: what a PDF's
    # build of it would refuse.
    html_alone = run("unpack-project.py", "--check", theirs3)
    return [
        ("unpack-project.py says what a PDF's build at onlysafe would refuse of THEIRS, "
         "extracting or checking it, and extracts it; of 1.2, nothing",
         lambda: told.returncode == 0 and checked.returncode == 0
         and all("At --trust-latex onlysafe, a PDF's build would refuse 5 thing(s) of it, "
                 "whether or not its targets build one; a build of the folder runs its LaTeX "
                 "(yes) where it builds a PDF or a latex target, or holds a LaTeX book" in r.stdout
                 and "src/book/upquote.sty: a file" in r.stdout
                 and "src/book/03-trade.md: a formula" in r.stdout
                 and "targets.pdf.pdf.metadata: meta.yaml" in r.stdout for r in (told, checked))
         and os.path.isfile(page(os.path.join(work, "told"), "upquote.sty"))
         and "a PDF's build would refuse none of its LaTeX" in packed[1].stdout + packed[2].stdout
         or fail(told.stdout + told.stderr + checked.stdout + packed[2].stdout)),
        ("and of a book of HTML alone, what a PDF's build of it would refuse, whether or not "
         "its targets build one",
         lambda: html_alone.returncode == 0
         and "At --trust-latex onlysafe, a PDF's build would refuse 1 thing(s) of it, whether "
         "or not its targets build one" in html_alone.stdout
         and "src/book/02-markets.md: raw LaTeX" in html_alone.stdout
         or fail(html_alone.stdout + html_alone.stderr)),
        ("the sides packed and extracted", lambda: all(p.returncode == 0 for p in packed)
         or fail("\n".join(p.stderr for p in packed if p.returncode))),
        ("at onlysafe, the default, what THEIRS brings refused, each named: its page's "
         "formula, a file named as one of TeX's, a setting naming a metadata file, and at "
         "the part's top a face's .fontspec and a page named as LaTeX's job's own; nothing "
         "written",
         lambda: refused.returncode == 2 and "--trust-latex onlysafe refuses" in refused.stderr
         and "src/book/03-trade.md: a formula, \\directlua{x}" in refused.stderr
         and "src/book/upquote.sty: a file" in refused.stderr
         and "src/book/IBMPlexSerif.fontspec: a file: it's at a part's top" in refused.stderr
         and "src/book/input-mathml.html: a file: it's named as LaTeX" in refused.stderr
         and "conversion.yaml: a setting, targets.pdf.pdf.metadata: meta.yaml" in refused.stderr
         and "Nothing was written" in refused.stderr
         and not os.path.exists(refused_to) or fail(refused.stderr)),
        ("OURS' own raw LaTeX, and THEIRS' page the layout list takes, not named",
         lambda: "\\input{mine}" not in refused.stderr and "04-plain" not in refused.stderr
         or fail(refused.stderr)),
        ("--trust-latex yes takes it",
         lambda: taken.returncode == 0
         and os.path.isfile(page(taken_to, "upquote.sty")) or fail(taken.stderr)),
        ("the whole THEIRS, where OURS holds what BASE does, checked as much",
         lambda: whole.returncode == 2 and "src/book/upquote.sty: a file" in whole.stderr
         and "src/book/03-trade.md" in whole.stderr and not os.path.exists(whole_to)
         or fail(whole.stdout + whole.stderr)),
        ("an environment the merged page begins and doesn't end, neither side's page doing "
         "so, refused; merged at yes, the page has no end of it",
         lambda: opened.returncode == 2
         and "src/book/02-markets.md: an environment, \\begin{center}" in opened.stderr
         and alone.returncode == 0
         and not os.path.exists(open_to)
         and opened_yes.returncode in (0, 1) and "\\end{center}" not in merged_page
         and "\\begin{center}" in merged_page
         or fail(opened.stderr + alone.stderr + opened_yes.stdout + merged_page)),
        ("THEIRS' page checked as THEIRS has it, where the merge keeps OURS' line in its "
         "place",
         lambda: torn.returncode == 2
         and "src/book/02-markets.md: raw LaTeX, \\directlua{x}" in torn.stderr
         or fail(torn.stderr)),
        ("--trust-latex without --merge refused",
         lambda: wrong.returncode == 2 and "are for --merge" in wrong.stderr
         or fail(wrong.stderr)),
    ]


def case_kept_players(work):
    """What a build at --active-content refuse lists and keeps, a deck's
    video of YouTube's and a page file's frame of an https: address, stops
    neither an import nor a merge at refuse: each is taken and named as
    kept. A deck's video at another address stops both, and at allow, the
    default, it's named as what can run, the kept ones apart from it."""
    env = epoch_env()
    folder = book(os.path.join(work, "econ"))
    base = os.path.join(work, "econ-1.2.tiproj")
    packed = [run("pack-project.py", "-d", folder, "-o", base, env=env)]
    ours = os.path.join(work, "ours")
    packed.append(run("unpack-project.py", base, "-o", ours))

    def theirs(name, address):
        """THEIRS, packed: the book with a page that links to a deck whose
        video is at address, and to a page file that holds a frame."""
        other = os.path.join(work, name)
        shutil.copytree(folder, other)
        _version(other, "1.3")
        part = os.path.join(other, "src", "book")
        write(os.path.join(part, "03-talk.md"),
              "# Talk\n\n[The deck](talk.pptx) and [the page](extra/talk.html).\n")
        write(os.path.join(part, "extra", "talk.html"),
              '<html><body><iframe src="https://example.org/talk" title="A talk"></iframe>'
              "</body></html>\n")
        with zipfile.ZipFile(os.path.join(part, "talk.pptx"), "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            z.writestr("ppt/slides/_rels/slide1.xml.rels", (
                '<Relationships><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                f'officeDocument/2006/relationships/video" Target="{address}" '
                'TargetMode="External"/></Relationships>'))
        archive = os.path.join(work, name + ".tiproj")
        packed.append(run("pack-project.py", "-d", other, "-o", archive, env=env))
        return archive
    kept = theirs("kept", "https://www.youtube.com/embed/abcDEF_-123?feature=oembed")
    other = theirs("other", "https://example.net/talk.mp4")

    def merged(name, archive, *options):
        return run("compare-projects.py", "--merge", ours, archive, "--base", base, "-o",
                   os.path.join(work, name), *options)

    def imported(name, archive, *options):
        target = os.path.join(work, name)
        shutil.copytree(ours, target)
        return run("import-pages.py", archive, "-d", target, "--prefix", "new", "--pages",
                   "03-talk", *options), os.path.isfile(
                       os.path.join(target, "src", "book", "new", "talk.pptx"))
    refuse = ("--active-content", "refuse")
    merges = [merged("merge-kept", kept, *refuse), merged("merge-other", other, *refuse),
              merged("merge-allowed", other)]
    imports = [imported("import-kept", kept, *refuse), imported("import-other", other, *refuse),
               imported("import-allowed", other)]
    video = "online videos, at an https: address of YouTube's or Vimeo's (1)"
    frame = "embedded players, frames of an https: or the book's own address (1)"
    return [
        ("the sides packed and extracted", lambda: all(p.returncode == 0 for p in packed)
         or fail("\n".join(p.stderr for p in packed if p.returncode))),
        ("a merge at --active-content refuse takes a deck's YouTube video and a page file's "
         "frame, and names each as kept",
         lambda: merges[0].returncode == 0
         and "THEIRS brings what --active-content refuse and strip list and keep:" in
         merges[0].stdout and f"src/book/talk.pptx: {video}" in merges[0].stdout
         and f"src/book/extra/talk.html: {frame}" in merges[0].stdout
         and "what can run" not in merges[0].stdout
         or fail(merges[0].stdout + merges[0].stderr)),
        ("a deck's video at another address stops it, named alone, and at allow is named as "
         "what can run, the frame apart from it",
         lambda: merges[1].returncode == 2
         and "src/book/talk.pptx: outside video (1)" in merges[1].stderr
         and "talk.html" not in merges[1].stderr
         and merges[2].returncode == 0 and "takes it: src/book/talk.pptx: outside video (1); a "
         "build with" in merges[2].stdout and f"src/book/extra/talk.html: {frame}" in
         merges[2].stdout or fail(merges[1].stderr + merges[2].stdout)),
        ("an import at --active-content refuse takes both, and names each as kept",
         lambda: imports[0][0].returncode == 0 and imports[0][1]
         and f"NOTE: talk.pptx holds {video}, which --active-content refuse and strip list "
         "and keep." in imports[0][0].stdout
         and f"NOTE: extra/talk.html holds {frame}, which" in imports[0][0].stdout
         and "WARNING" not in imports[0][0].stdout
         or fail(imports[0][0].stdout + imports[0][0].stderr)),
        ("a deck's video at another address stops it, and at allow is warned of",
         lambda: imports[1][0].returncode == 1 and not imports[1][1]
         and "talk.pptx: it holds what can run" in imports[1][0].stderr
         and "outside video (1)" in imports[1][0].stderr
         and "talk.html" not in imports[1][0].stderr
         and imports[2][0].returncode == 0 and imports[2][1]
         and "WARNING: talk.pptx holds what can run" in imports[2][0].stdout
         or fail(imports[1][0].stderr + imports[2][0].stdout)),
    ]


def case_merge_presets(work):
    """compare-projects.py --merge's --active-content, as the import has
    it: what THEIRS brings that can run, a page's script and an SVG's,
    refused and named, OURS' own left to the person, or named at allow,
    the default; --paranoid's --trust-latex no and --active-content
    refuse, and an option given looser than it named; tagpdf's style
    file's name at a part's top refused, and an import that would name a
    page so; without Pandoc, the merge's own words, and --dont-blame-ti
    merging with a note; unpack-project.py's report saying its pages
    weren't read, or reading them with --no-sandbox; and convert.py given
    an archive building it at onlysafe, a looser level given named."""
    env = epoch_env()
    folder = book(os.path.join(work, "econ"))

    def page(root, name="02-markets.md"):
        return os.path.join(root, "src", "book", name)
    write(os.path.join(folder, "conversion.yaml"), "targets:\n  html: {format: html}\n")
    base = os.path.join(work, "econ-1.2.tiproj")
    packed = [run("pack-project.py", "-d", folder, "-o", base, env=env)]
    # THEIRS: a page changed, a page with a script, an SVG with one, and a
    # page the layout list takes and onlymath doesn't.
    theirs_folder = os.path.join(work, "theirs")
    shutil.copytree(folder, theirs_folder)
    _version(theirs_folder, "1.3")
    write(page(theirs_folder), "# Markets\n\nSupply, theirs.\n")
    write(page(theirs_folder, "03-quiz.html"),
          "<html><body><h1>Quiz</h1><script>alert(1)</script></body></html>\n")
    write(page(theirs_folder, "pic.svg"), "<svg xmlns=\"http://www.w3.org/2000/svg\">"
          "<script>alert(1)</script></svg>\n")
    write(page(theirs_folder, "04-plain.md"), "# Plain\n\n```{=latex}\n\\newpage\n```\n")
    theirs = os.path.join(work, "econ-1.3.tiproj")
    packed.append(run("pack-project.py", "-d", theirs_folder, "-o", theirs, env=env))
    # OURS: a page of its own with a handler, the person's.
    ours = os.path.join(work, "ours")
    packed.append(run("unpack-project.py", base, "-o", ours))
    write(page(ours, "05-mine.html"),
          "<html><body><h1>Mine</h1><p onclick=\"x()\">Mine.</p></body></html>\n")

    def merge(name, *options, **more):
        return run("compare-projects.py", "--merge", ours, theirs, "--base", base, "-o",
                   os.path.join(work, name), *options, **more)
    refused = merge("refused", "--active-content", "refuse")
    allowed = merge("allowed")
    paranoid = merge("paranoid", "--paranoid")
    loosened = merge("loosened", "--paranoid", "--trust-latex", "yes", "--active-content",
                     "allow")
    # Without Pandoc on the path: the merge's own words, and the report's.
    tools = os.path.join(work, "tools")
    os.makedirs(tools)
    for program in ("bwrap", "true"):
        if shutil.which(program):
            os.symlink(shutil.which(program), os.path.join(tools, program))
    bare = dict(os.environ, PATH=tools)
    no_pandoc = merge("no-pandoc", env=bare)
    blameless = merge("blameless", "--dont-blame-ti", env=bare)
    unread = run("unpack-project.py", theirs, "-o", os.path.join(work, "unread"), env=bare)
    opened = run("unpack-project.py", "--no-sandbox", theirs, "-o", os.path.join(work, "open"))
    wrong = run("compare-projects.py", ours, theirs, "--active-content", "refuse")
    replicating = run("unpack-project.py", "--replicate", "--no-sandbox", theirs)
    # tagpdf's style file at a part's top, and an import that would make one.
    named_folder = os.path.join(work, "named")
    shutil.copytree(folder, named_folder)
    _version(named_folder, "1.3")
    write(page(named_folder, "latex-list-css.html"), "<html><body><h1>Css</h1></body></html>\n")
    write(page(named_folder, "list-css.html"), "<html><body><h1>Css</h1></body></html>\n")
    named = os.path.join(work, "econ-1.3n.tiproj")
    packed.append(run("pack-project.py", "-d", named_folder, "-o", named, env=env))
    tagpdf = run("compare-projects.py", "--merge", ours, named, "--base", base, "-o",
                 os.path.join(work, "tagpdf"), "--active-content", "allow")
    imported = run("import-pages.py", named, "-d", ours, "--prefix", "latex", "--pages",
                   "list-css")

    # convert.py given an archive: onlysafe unless told, a looser level
    # given named.
    def convert(*arguments):
        return subprocess.run([sys.executable, os.path.join(BIN, "convert.py"), base]
                              + list(arguments) + ["--no-sandbox", "--quick"],
                              capture_output=True, text=True, cwd=work, env=env)
    built = convert("--into", os.path.join(work, "built"))
    trusted = convert("--into", os.path.join(work, "trusted"), "--trust-latex", "yes")

    def command(name, key="command"):
        import yaml
        path = os.path.join(work, name, "output", "ti-build.yaml")
        return (yaml.safe_load(read(path)) or {}).get("run", {}).get(key, []) \
            if os.path.isfile(path) else []
    return [
        ("the sides packed and extracted", lambda: all(p.returncode == 0 for p in packed)
         or fail("\n".join(p.stderr for p in packed if p.returncode))),
        ("--active-content refuse: THEIRS' script page and SVG refused, each named, OURS' own "
         "handler not, nothing written",
         lambda: refused.returncode == 2
         and "--active-content refuse refuses what THEIRS brings that can run" in refused.stderr
         and "src/book/03-quiz.html: scripts (1)" in refused.stderr
         and "src/book/pic.svg: scripts (1)" in refused.stderr
         and "05-mine" not in refused.stderr and "Nothing was written" in refused.stderr
         and not os.path.exists(os.path.join(work, "refused")) or fail(refused.stderr)),
        ("at allow, the default, merged, what can run named in a note, OURS' own not",
         lambda: allowed.returncode == 0 and "THEIRS brings what can run" in allowed.stdout
         and "src/book/03-quiz.html: scripts (1)" in allowed.stdout
         and "05-mine" not in allowed.stdout
         or fail(allowed.stdout + allowed.stderr)),
        ("--paranoid: both refused, each naming the preset that set it, the page onlymath "
         "refuses among them",
         lambda: paranoid.returncode == 2
         and "--paranoid's --trust-latex no refuses what THEIRS brings" in paranoid.stderr
         and "src/book/04-plain.md: raw LaTeX" in paranoid.stderr
         and "--paranoid's --active-content refuse refuses" in paranoid.stderr
         or fail(paranoid.stderr)),
        ("an option given looser than --paranoid wins, each named once",
         lambda: loosened.returncode == 0
         and loosened.stderr.count("WARNING: --trust-latex yes loosens --paranoid") == 1
         and loosened.stderr.count("WARNING: --active-content allow loosens --paranoid") == 1
         or fail(loosened.stdout + loosened.stderr)),
        ("without Pandoc, the merge stops in its own words before reading a page",
         lambda: no_pandoc.returncode == 2 and "Pandoc isn't on the path" in no_pandoc.stderr
         and "--dont-blame-ti" in no_pandoc.stderr and "Nothing was written" in no_pandoc.stderr
         and "imported" not in no_pandoc.stderr
         and not os.path.exists(os.path.join(work, "no-pandoc")) or fail(no_pandoc.stderr)),
        ("and --dont-blame-ti merges, saying what it gives up and that nothing was read",
         lambda: blameless.returncode == 0 and "WARNING: --dont-blame-ti:" in blameless.stderr
         and "wasn't read for what can run" in blameless.stdout
         or fail(blameless.stdout + blameless.stderr)),
        ("unpack-project.py's report says the pages weren't read, and why; with --no-sandbox "
         "it reads them",
         lambda: unread.returncode == 0
         and "a PDF's build would refuse none of its LaTeX that was read." in unread.stdout
         and "Its 4 page(s) weren't read, so this says nothing of their LaTeX: Pandoc isn't "
         "on the path." in unread.stdout and "can't be read" not in unread.stdout
         and opened.returncode == 0
         and "a PDF's build would refuse none of its LaTeX." in opened.stdout
         or fail(unread.stdout + unread.stderr + opened.stdout + opened.stderr)),
        ("--active-content without --merge, and --no-sandbox with --replicate and no --fetch, "
         "refused",
         lambda: wrong.returncode == 2 and "are for --merge" in wrong.stderr
         and replicating.returncode == 2 and "--replicate makes no report" in replicating.stderr
         or fail(wrong.stderr + replicating.stderr)),
        ("a page named as tagpdf's style file at a part's top refused at the merge; an import "
         "naming one so, refused",
         lambda: tagpdf.returncode == 2
         and "src/book/latex-list-css.html: a file: it's named as tagpdf names" in tagpdf.stderr
         and imported.returncode == 1 and "latex-list-css.html" in imported.stderr
         and "tagpdf" in imported.stderr or fail(tagpdf.stderr + imported.stderr)),
        ("convert.py given an archive builds it at onlysafe, its record saying so; "
         "--trust-latex yes given is named as looser, at the start and in the record",
         lambda: built.returncode == 0 and command("built")[-2:] == ["--trust-latex", "onlysafe"]
         and trusted.returncode == 0 and (trusted.stdout + trusted.stderr).count(
             "WARNING: --trust-latex yes loosens a project archive's default") == 1
         and "--trust-latex" in command("trusted")
         and command("built", "trust level") == "onlysafe"
         and command("built", "looser than the preset") == []
         and command("trusted", "trust level") == "yes"
         and command("trusted", "looser than the preset") == ["--trust-latex yes"]
         or fail(built.stderr[-600:] + trusted.stderr[-600:] + repr(command("built")))),
    ]


def case_import(work):
    """import-pages.py: chosen pages of another book, from its archive,
    taken into a project's part with a prefix, their references
    rewritten and their files with them, a picture written as raw LaTeX
    made a Markdown picture, the sidecars' rows appended and
    settings proposed; a build of the result; and what it refuses: a
    reference leading out of the pages or the part, a file naming a page,
    a reference it can't rewrite exactly, a LaTeX page, a NoDerivatives
    book, a prefix in use, a part's folder that's a link, and a page
    holding a script where that's refused."""
    env = epoch_env()
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
    other = os.path.join(work, "econ")
    write(os.path.join(other, "project.yaml"), PROJECT.replace(
        "  parts:\n", "  contents: [ch1, ch2, ch3, ch4, scripted]\n  parts:\n"))
    src = os.path.join(other, "src", "book")
    write(os.path.join(src, "ch1.md"),
          "# Supply\n\nSee [demand](ch2.html#d), [trade](ch3.md), and "
          "[the web](https://example.org/).\n\n![A curve](media/a.png)\n\n"
          "<img src=\"media/b.png\" alt=\"Bees\">\n\n![A diagram](media/d.svg)\n\nTable 1.1\n\n| x | y |\n|---|---|\n| 1 | 2 |\n\n"
          "<https://example.org/data>\n")
    write(os.path.join(src, "ch2.html"),
          "<html><head><title>Demand</title></head><body><h1 id=\"d\">Demand</h1><p>"
          "<img src=\"media/c.png\" alt=\"C\"> Back to <a href=\"ch1.md\">supply</a>, on to "
          "<a href=\"ch3.md\">trade</a>.</p></body></html>\n")
    write(os.path.join(src, "ch3.md"), "# Trade\n\nNot imported.\n")
    write(os.path.join(src, "scripted.html"),
          "<html><body><h1>Quiz</h1><script>alert(1)</script>"
          "<p><a href=\"media/old.doc\">Notes</a></p></body></html>\n")
    # An old Office file, which the check for what can run can't read.
    os.makedirs(os.path.join(src, "media"), exist_ok=True)
    with open(os.path.join(src, "media", "old.doc"), "wb") as fh:
        fh.write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 504)
    write(os.path.join(src, "outward.md"), "# Out\n\n![x](../../secret.png)\n")
    write(os.path.join(src, "reflink.md"), "# Ref\n\nSee [trade][t].\n\n[t]: ch3.md\n")
    write(os.path.join(src, "naming.md"), "# Naming\n\n<link rel=\"stylesheet\" "
          "href=\"styles/bad.css\">\n")
    write(os.path.join(src, "styles", "bad.css"), "a { background: url(../ch3.md); }\n")
    write(os.path.join(src, "importing.md"), "# Importing\n\n<link rel=\"stylesheet\" "
          "href=\"styles/imp.css\">\n")
    write(os.path.join(src, "styles", "imp.css"), "@import \"../../../outside.css\";\n")
    write(os.path.join(src, "eqs.tex"), "\\section{Equations}\n")
    # Raw LaTeX, which a PDF's build runs: two forms that read a file, a
    # block that doesn't, a formula that reads one, front matter's; and a
    # page whose files hold scripts.
    write(os.path.join(src, "verb.md"), "# V\n\n```{=latex}\n\\VerbatimInput{dummy.txt}\n```\n")
    write(os.path.join(src, "csn.md"), "# C\n\n```{=latex}\n\\csname input\\endcsname{dummy}\n"
          "```\n")
    write(os.path.join(src, "plainlatex.md"), "# P\n\nText.\n\n```{=latex}\n\\newpage\n```\n")
    write(os.path.join(src, "formula.md"), "# F\n\nSee $\\input{dummy}$.\n")
    write(os.path.join(src, "luaformula.md"), "# G\n\nSee $x \\begincsname input\\endcsname"
          "{dummy}$ and $\\latelua{lfs.link(\"a\",\"b\",true)}$.\n")
    # An environment a comment hides from a check that looks for \begin and
    # braces, and raw LaTeX's \begin{directlua}.
    write(os.path.join(src, "envformula.md"), "# E\n\nSee $\\begin%\n{input}{dummy}\\end%\n"
          "{input}$.\n")
    # \label joining two carets into ^^ in what LaTeX reads back, and an
    # HTML page's table row whose formulas open \label{ in one cell and
    # close it in another, around a code block.
    write(os.path.join(src, "caretlabel.md"), "# C\n\nSee $\\label{^\\label{}^5cinput"
          "^\\label{}^7bdummy^\\label{}^7d}$.\n")
    write(os.path.join(src, "labelrow.html"), "<html><body><h1>R</h1><table><tr>"
          "<td><script type=\"math/tex\">\\label{</script></td>"
          "<td><pre><code>\\input{dummy}</code></pre></td>"
          "<td><script type=\"math/tex\">}</script></td></tr></table></body></html>\n")
    write(os.path.join(src, "luaenv.md"), "# L\n\n```{=latex}\n\\begin{directlua}\n"
          "texio.write_nl(\"success\")\n\\end{directlua}\n```\n")
    # Pictures written as raw LaTeX, made Markdown pictures; one in a form
    # outside them, and one whose text a code block repeats, left raw.
    write(os.path.join(src, "figures.md"), "# Figures\n\n\\includegraphics[width=0.5"
          "\\linewidth]{media/a}\n\n\\begin{figure}\n\\centering\n\\includegraphics[alt="
          "{A bee}]{media/b.png}\n\\caption{Bees \\& more}\\label{fig:bees}\n\\end{figure}\n")
    write(os.path.join(src, "figureoff.md"), "# Off\n\n\\includegraphics[angle=90]{media/a}\n")
    write(os.path.join(src, "figurecode.md"), "# Code\n\n\\includegraphics{media/a.png}\n\n"
          "```\n\\includegraphics{media/a.png}\n```\n")
    write(os.path.join(src, "header.md"), "---\nheader-includes: |\n  ```{=latex}\n"
          "  \\setlength{\\parskip}{0pt}\n  ```\n---\n# H\n\nText.\n")
    write(os.path.join(src, "activepage.md"), "# A\n\n![s](media/s.svg)\n\nSee "
          "[info](extra/info.html).\n")
    write(os.path.join(src, "media", "s.svg"), "<svg xmlns=\"http://www.w3.org/2000/svg\" "
          "width=\"2\" height=\"2\"><script>console.log(\"success\")</script></svg>\n")
    write(os.path.join(src, "extra", "info.html"), "<html><body><p>Info</p><script>"
          "console.log(\"success\")</script></body></html>\n")
    for name in ("a", "b", "c", "bg"):
        with open(_made(os.path.join(src, "media", name + ".png")), "wb") as fh:
            fh.write(png + name.encode())
    write(os.path.join(src, "media", "d.svg"),
          "<svg xmlns=\"http://www.w3.org/2000/svg\" xmlns:xlink=\"http://www.w3.org/1999/xlink\" "
          "width=\"2\" height=\"2\"><image xlink:href=\"bg.png\" width=\"1\" height=\"1\"/>"
          "</svg>\n")
    subprocess.run(["pandoc", "-o", os.path.join(src, "ch4.docx")], check=True, text=True,
                   input="# Elasticity\n\nSee [supply](ch1.md) and [trade](ch3.md).\n")
    write(os.path.join(other, "sidecars", "book", "image-alt.csv"),
          "Image,Alt\nch1/media/a,A supply curve\nch3/media/z,Not imported\n")
    write(os.path.join(other, "sidecars", "book", "table-captions.csv"),
          "Key,Description\nTable 1.1,Prices and quantities\n")
    write(os.path.join(other, "sidecars", "book", "bare-links.csv"),
          "URL,Replacement,Title\nhttps://example.org/data,Their data,\n")
    write(os.path.join(other, "README.md"), "Read me.\n")
    write(os.path.join(other, "notes", "adapting.txt"), "Notes for adapters.\n")
    archive = os.path.join(work, "econ-1.2.tiproj")
    packed = run("pack-project.py", "-d", other, "-o", archive, env=env)

    def mine(name, more=""):
        folder = os.path.join(work, name)
        write(os.path.join(folder, "project.yaml"),
              "# My remix\nproject:\n  identifier: org.example.mine\n  title: My Remix\n"
              "  version: \"1.0\"\n  license: CC-BY-SA-4.0\n" + more
              + "  contents:\n    - intro\n")
        write(os.path.join(folder, "conversion.yaml"), "targets:\n  html: {format: html}\n")
        write(os.path.join(folder, "src", "book", "intro.md"),
              "# Intro\n\n![Mine](media/b.png)\n\nTable 1.1\n\n| a | b |\n|---|---|\n| 3 | 4 |"
              "\n\n<https://example.org/data>\n")
        with open(_made(os.path.join(folder, "src", "book", "media", "b.png")), "wb") as fh:
            fh.write(png + b"mine")
        write(os.path.join(folder, "sidecars", "book", "table-captions.csv"),
              "Key,Description\nTable 1.1,My own table\n")
        write(os.path.join(folder, "sidecars", "book", "bare-links.csv"),
              "URL,Replacement,Title\nhttps://example.org/data,My data,\n")
        return folder

    import sandbox
    # Pandoc reads the pages in a sandbox where one can be had, as by
    # default; elsewhere without, as the suites run convert.py.
    unboxed = [] if sandbox.available()[0] else ["--no-sandbox"]

    def imp(*arguments, stdin=None, env=None):
        return subprocess.run([sys.executable, os.path.join(BIN, "import-pages.py"),
                               *arguments, *unboxed], capture_output=True, text=True,
                              input=stdin, env=env)

    def files(folder):
        return sorted(os.path.relpath(os.path.join(d, f), folder)
                      for d, _, names in os.walk(folder) for f in names)
    chosen = ["--pages", "ch1", "ch2.html", "ch4"]
    listed_folder = mine("listed")
    before = files(listed_folder)
    listed = imp(archive, "-d", listed_folder, "--prefix", "econ", *chosen, "--list")
    folder = mine("mine")
    done = imp(archive, "-d", folder, "--prefix", "econ", *chosen)
    page = lambda name: read(os.path.join(folder, "src", "book", name))  # noqa: E731
    with zipfile.ZipFile(os.path.join(folder, "src", "book", "econ-ch4.docx")) as z:
        rels = z.read("word/_rels/document.xml.rels").decode()
        body = z.read("word/document.xml").decode()
    report = read(os.path.join(folder, "output", "reports", "book", "import-pages.csv"))
    proposed = yaml.safe_load(read(os.path.join(folder, "project-imported.yaml")))["project"]
    again = imp(archive, "-d", folder, "--prefix", "econ", "--pages", "ch3")
    # The result built: each Table 1.1 its own book's caption, the
    # imported picture its alt text, the links to the new names.
    shutil.copy(os.path.join(folder, "project-imported.yaml"),
                os.path.join(folder, "project.yaml"))
    built = run("convert.py", "-d", folder)
    out = os.path.join(folder, "output", "html")
    built_page = lambda name: read(os.path.join(out, name)) \
        if os.path.isfile(os.path.join(out, name)) else ""  # noqa: E731
    # Standard input, a pattern, and a comment.
    piped_folder = mine("piped")
    piped = imp(archive, "-d", piped_folder, "--prefix", "e2", "--pages-from", "-",
                stdin="# the ones on supply and demand\nch[12]\n\n")
    refusals = {}
    for name, arguments in (
            ("outward", ["--pages", "outward"]), ("reflink", ["--pages", "reflink"]),
            ("naming", ["--pages", "naming"]), ("latex", ["--pages", "eqs"]),
            ("importing", ["--pages", "importing"]),
            ("unknown", ["--pages", "ch1", "nope", "ch9*"]),
            ("scripted", ["--pages", "scripted", "--active-content", "refuse"])):
        target = mine("refused-" + name)
        refusals[name] = (imp(archive, "-d", target, "--prefix", "econ", *arguments),
                          files(target) == before)
    scripted_folder = mine("scripted")
    scripted = imp(archive, "-d", scripted_folder, "--prefix", "econ", "--pages", "scripted")
    bad_prefix = imp(archive, "-d", mine("bad-prefix"), "--prefix", "Econ--", "--pages", "ch1")
    nd = os.path.join(work, "nd")
    shutil.copytree(other, nd)
    # Its settings changed since it was packed, so its manifest goes.
    if os.path.exists(os.path.join(nd, "ti-archive.yaml")):
        os.remove(os.path.join(nd, "ti-archive.yaml"))
    write(os.path.join(nd, "project.yaml"), read(os.path.join(nd, "project.yaml")).replace(
        "license: CC-BY-4.0", "license: CC-BY-ND-4.0"))
    nd_target = mine("nd-target", "  authors: [Ann Lee]\n")
    no_derivatives = imp(nd, "-d", nd_target, "--prefix", "econ", "--pages", "ch1")
    # The holder's own: the other book's holders (its authors, Ann Lee
    # with an ORCID iD and Bo Chen) this book's, written another way, or
    # by the ORCID iD under another name.
    def proposed_of(folder):
        path = os.path.join(folder, "project-imported.yaml")
        return (yaml.safe_load(read(path)) or {}).get("project", {}) \
            if os.path.isfile(path) else {}
    by_name = mine("nd-by-name", "  authors: [\"Lee, Ann\", Bo Chen]\n")
    own_by_name = imp(nd, "-d", by_name, "--prefix", "econ", "--pages", "ch1")
    by_orcid = mine("nd-by-orcid", "  authors: [{name: A. Lee, orcid: \"0000-0002-1825-0097\"},"
                    " \"Chen, Bo\"]\n")
    own_by_orcid = imp(nd, "-d", by_orcid, "--prefix", "econ", "--pages", "ch1")
    relicensed = mine("nd-relicensed")
    relicense = imp(nd, "-d", relicensed, "--prefix", "econ", "--pages", "ch1",
                    "--relicense", "CC-BY-SA-4.0", "--holder", "Ann Lee")
    permitted = mine("nd-permitted")
    write(os.path.join(work, "permission.txt"), "Used with permission of Ann Lee,\n"
          "granted 2026-11-30.\n")
    permit = imp(nd, "-d", permitted, "--prefix", "econ", "--pages", "ch1",
                 "--permission-file", os.path.join(work, "permission.txt"))
    bare = mine("nd-bare")
    bare_relicense = imp(nd, "-d", bare, "--prefix", "econ", "--pages", "ch1",
                         "--relicense", "CC-BY-4.0")
    # A page a licenses: entry puts under NoDerivatives, in a book that isn't.
    nd_page = os.path.join(work, "nd-page")
    shutil.copytree(other, nd_page)
    if os.path.exists(os.path.join(nd_page, "ti-archive.yaml")):
        os.remove(os.path.join(nd_page, "ti-archive.yaml"))
    write(os.path.join(nd_page, "project.yaml"), read(os.path.join(nd_page, "project.yaml"))
          .replace("  parts:\n", "  licenses:\n    - pages: [ch2]\n      title: Demand Curves\n"
                   "      author: Dee Third\n      license: CC-BY-ND-4.0\n  parts:\n"))
    page_refused_target = mine("nd-page-refused")
    page_refused = imp(nd_page, "-d", page_refused_target, "--prefix", "econ", "--pages", "ch2")
    page_own_target = mine("nd-page-own", "  authors: [\"Third, Dee\"]\n")
    page_own = imp(nd_page, "-d", page_own_target, "--prefix", "econ", "--pages", "ch2")
    # A part's folder that's a link, in this project and in the other book.
    linked = mine("linked")
    real = os.path.join(work, "linked-real")
    shutil.move(os.path.join(linked, "src", "book"), real)
    os.symlink(real, os.path.join(linked, "src", "book"))
    to_link = imp(archive, "-d", linked, "--prefix", "econ", "--pages", "ch1")
    linked_other = os.path.join(work, "linked-other")
    shutil.copytree(other, linked_other)
    shutil.move(os.path.join(linked_other, "src", "book"), os.path.join(work, "other-real"))
    os.symlink(os.path.join(work, "other-real"), os.path.join(linked_other, "src", "book"))
    from_link_target = mine("from-link")
    from_link = imp(linked_other, "-d", from_link_target, "--prefix", "econ", "--pages", "ch1")
    # Raw LaTeX, and the files copied with the pages.
    vetting = {}
    for name, arguments in (
            ("verb", ["--pages", "verb", "--trust-latex", "yes"]),
            ("csn", ["--pages", "csn", "--trust-latex", "yes"]),
            ("plain", ["--pages", "plainlatex", "--trust-latex", "onlymath"]),
            ("plain-kept", ["--pages", "plainlatex"]),
            ("plain-yes", ["--pages", "plainlatex", "--trust-latex", "yes"]),
            ("input-safe", ["--pages", "verb"]),
            ("formula", ["--pages", "formula", "--trust-latex", "yes"]),
            ("luaformula", ["--pages", "luaformula", "--trust-latex", "yes"]),
            ("envformula", ["--pages", "envformula", "--trust-latex", "yes"]),
            ("luaenv", ["--pages", "luaenv", "--trust-latex", "yes"]),
            ("caretlabel", ["--pages", "caretlabel"]),
            ("labelrow", ["--pages", "labelrow"]),
            ("header", ["--pages", "header"]),
            ("figures", ["--pages", "figures"]),
            ("figureoff", ["--pages", "figureoff"]),
            ("figurecode", ["--pages", "figurecode"]),
            ("active-refused", ["--pages", "activepage", "--active-content", "refuse"]),
            ("active", ["--pages", "activepage"])):
        target = mine("vetting-" + name)
        done_now = imp(archive, "-d", target, "--prefix", "econ", *arguments)
        report_path = os.path.join(target, "output", "reports", "book", "import-pages.csv")
        vetting[name] = (done_now, read(report_path) if os.path.isfile(report_path) else "",
                         files(target) == before)
        if name == "figures":
            made = os.path.join(target, "src", "book", "econ-figures.md")
            figured = (read(made) if os.path.isfile(made) else "", files(target))
    # The limits: Pandoc given the import's memory limit (a stand-in on the
    # path that says it), and a limit that doesn't read refused.
    standin = os.path.join(work, "standin")
    os.makedirs(standin)
    write(os.path.join(standin, "pandoc"), '#!/bin/sh\necho "data limit $(ulimit -d)" >&2\n'
          "exit 1\n")
    os.chmod(os.path.join(standin, "pandoc"), 0o755)
    limited = imp(archive, "-d", mine("limited"), "--prefix", "econ", "--pages", "ch1",
                  "--max-memory", "900M", "--no-sandbox",
                  env=dict(os.environ, PATH=standin + os.pathsep + os.environ["PATH"]))
    bad_limit = imp(archive, "-d", mine("bad-limit"), "--prefix", "econ", "--pages", "ch1",
                    "--max-memory", "lots")
    return [
        ("a picture written as raw LaTeX made a Markdown picture, its extension LaTeX's, "
         "and copied and renamed as one is, each reported",
         lambda: vetting["figures"][0].returncode == 0
         and "![](<econ/media/a.png>){width=50%}" in figured[0]
         and "![Bees \\& more](<econ/media/b.png>){#fig:bees alt=\"A bee\"}" in figured[0]
         and "includegraphics" not in figured[0]
         and os.path.join("src", "book", "econ", "media", "a.png") in figured[1]
         and os.path.join("src", "book", "econ", "media", "b.png") in figured[1]
         and vetting["figures"][1].count("raw figure made a picture") == 2
         or fail((vetting["figures"][0].stderr[-600:], figured[0], vetting["figures"][1]))),
        ("raw LaTeX held to --trust-latex: two forms that read a file refused even at yes, "
         "and by default as off the layout list, a formula that reads one or holds a command "
         "math doesn't use or an environment a comment hides, raw LaTeX's "
         "\\begin{directlua} with it, front matter's by default, a picture in a form outside "
         "a raw figure's or whose text a code block repeats, and at onlymath any raw LaTeX; "
         "the layout list's \\newpage kept by default and at yes, and reported",
         lambda: all(vetting[n][0].returncode == 1 and vetting[n][2]
                     for n in ("verb", "csn", "plain", "formula", "luaformula", "envformula",
                               "luaenv", "caretlabel", "labelrow", "header", "input-safe"))
         and "reads a file or builds a command" in vetting["verb"][0].stderr
         and "reads a file or builds a command" in vetting["csn"][0].stderr
         and "--trust-latex onlymath: --trust-latex onlymath takes no raw LaTeX" in
         vetting["plain"][0].stderr
         and "\\VerbatimInput" in vetting["input-safe"][0].stderr
         and "--trust-latex onlysafe" in vetting["input-safe"][0].stderr
         and "a formula of it" in vetting["formula"][0].stderr
         and "outside math as texmath reads it" in vetting["luaformula"][0].stderr
         and "holds a comment (%)" in vetting["envformula"][0].stderr
         and "reads a file or builds a command" in vetting["luaenv"][0].stderr
         and "\\label, outside math" in vetting["caretlabel"][0].stderr
         and "braces don't balance" in vetting["labelrow"][0].stderr
         and "takes no LaTeX in the front matter" in vetting["header"][0].stderr
         and vetting["plain-kept"][0].returncode == 0
         and "raw LaTeX kept,\\newpage,,taken at --trust-latex onlysafe: on the layout list" in
         vetting["plain-kept"][1]
         and vetting["plain-yes"][0].returncode == 0
         and "raw LaTeX kept,\\newpage,,\"taken at --trust-latex yes: it can still run Lua" in
         vetting["plain-yes"][1]
         and vetting["figureoff"][0].returncode == 1 and vetting["figureoff"][2]
         and "a form a picture isn't read from" in vetting["figureoff"][0].stderr
         and vetting["figurecode"][0].returncode == 1 and vetting["figurecode"][2]
         and "couldn't be written as a Markdown one" in vetting["figurecode"][0].stderr
         or fail({n: v[0].stderr[-300:] for n, v in vetting.items()})),
        ("the files copied with the pages checked: an SVG's and an HTML file's scripts "
         "refused with --active-content refuse, nothing written, and otherwise named and reported",
         lambda: vetting["active-refused"][0].returncode == 1 and vetting["active-refused"][2]
         and "media/s.svg" in vetting["active-refused"][0].stderr
         and "extra/info.html" in vetting["active-refused"][0].stderr
         and vetting["active"][0].returncode == 0
         and "media/s.svg holds what can run" in vetting["active"][0].stdout
         and "extra/info.html holds what can run" in vetting["active"][0].stdout
         and "media/s.svg,active content" in vetting["active"][1]
         and "extra/info.html,active content" in vetting["active"][1]
         or fail((vetting["active-refused"][0].stderr[-600:], vetting["active"][0].stdout[-600:],
                  vetting["active"][1][-600:]))),
        ("Pandoc reads the pages under the import's limits, a limit that doesn't read "
         "refusing it",
         lambda: limited.returncode == 1 and "data limit 921600" in limited.stderr
         and bad_limit.returncode == 2 and "Nothing was imported" in bad_limit.stderr
         or fail(limited.stderr[-500:] + bad_limit.stderr[-300:])),
        ("the other book packed", lambda: packed.returncode == 0 or fail(packed.stderr)),
        ("--list says what it would do and writes nothing",
         lambda: listed.returncode == 0 and "would be imported" in listed.stdout
         and "reference rewritten: media/a.png -> econ/media/a.png" in listed.stdout
         and files(listed_folder) == before or fail(listed.stdout + listed.stderr)),
        ("pages named with the prefix, their files under it, the part's own untouched",
         lambda: done.returncode == 0 and all(os.path.isfile(os.path.join(
             folder, "src", "book", n)) for n in (
             "econ-ch1.md", "econ-ch2.html", "econ-ch4.docx", "econ/media/a.png",
             "econ/media/b.png", "econ/media/c.png", "econ/media/d.svg", "econ/media/bg.png"))
         and not os.path.exists(os.path.join(folder, "src", "book", "econ-ch3.md"))
         and not os.path.exists(os.path.join(folder, "src", "book", "econ", "media", "z.png"))
         or fail(done.stdout + done.stderr)),
        ("imported media sharing a name with the project's: both kept, each as it was",
         lambda: open(os.path.join(folder, "src", "book", "media", "b.png"), "rb").read()
         .endswith(b"mine") and open(os.path.join(folder, "src", "book", "econ", "media",
                                                   "b.png"), "rb").read().endswith(b"b")),
        ("references rewritten: a picture's, raw HTML's, a page's with its fragment, "
         "an address left as it is, a link to a page not imported made its words",
         lambda: "](econ/media/a.png)" in page("econ-ch1.md")
         and 'src="econ/media/b.png"' in page("econ-ch1.md")
         and "](econ/media/d.svg)" in page("econ-ch1.md")
         and "](econ-ch2.html#d)" in page("econ-ch1.md")
         and "](https://example.org/)" in page("econ-ch1.md")
         and "[trade]" not in page("econ-ch1.md") and ", trade, and" in page("econ-ch1.md")
         and 'href="econ-ch1.md"' in page("econ-ch2.html")
         and "on to trade." in page("econ-ch2.html")
         or fail(page("econ-ch1.md") + page("econ-ch2.html"))),
        ("a Word page: a link rewritten in its relationships, one to a page not imported "
         "unwrapped, its words kept",
         lambda: 'Target="econ-ch1.md"' in rels and "ch3.md" not in body + rels.replace(
             'Target="ch3.md"', "") and "trade" in body or fail(rels)),
        ("an SVG's own references kept, the files they name brought",
         lambda: 'xlink:href="bg.png"' in page("econ/media/d.svg")
         and os.path.isfile(os.path.join(folder, "src", "book", "econ", "media", "bg.png"))),
        ("the report lists each page, reference, link made its words, and file",
         lambda: "page imported,ch1.md,econ-ch1.md" in report
         and "reference rewritten,media/a.png,econ/media/a.png" in report
         and "link made its words,ch3.md" in report
         and "file copied,media/bg.png,econ/media/bg.png" in report or fail(report)),
        ("sidecar rows re-keyed and appended; a content-keyed row the project has kept as "
         "it was, and named",
         lambda: read(os.path.join(folder, "sidecars", "book", "image-alt.csv")).count(
             "econ/media/a,A supply curve") == 1
         and "Not imported" not in read(os.path.join(folder, "sidecars", "book",
                                                     "image-alt.csv"))
         and "Table 1.1,My own table\necon-ch1#Table 1.1,Prices and quantities\n" in read(
             os.path.join(folder, "sidecars", "book", "table-captions.csv"))
         and "My data" in read(os.path.join(folder, "sidecars", "book", "bare-links.csv"))
         and "Their data" not in read(os.path.join(folder, "sidecars", "book",
                                                   "bare-links.csv"))
         and "sidecar row kept as it was,bare-links.csv,https://example.org/data" in report
         or fail(report)),
        ("project.yaml unchanged; project-imported.yaml proposes the book in based_on, the "
         "pages in contents, and their license, and keeps the comment",
         lambda: read(os.path.join(work, "listed", "project.yaml")).startswith("# My remix")
         and read(os.path.join(folder, "project-imported.yaml")).startswith("# My remix")
         and proposed["based_on"][0]["identifier"] == "org.example.econ"
         and proposed["based_on"][0]["version"] == "1.2"
         and str(proposed["based_on"][0].get("inputs", "")).startswith("sha256:")
         and proposed["contents"][-1] == {"title": "Principles of Economics",
                                          "items": ["econ-ch1", "econ-ch2", "econ-ch4"]}
         and proposed["licenses"][0]["license"] == "CC-BY-4.0"
         and proposed["licenses"][0]["pages"] == ["econ-ch1", "econ-ch2", "econ-ch4"]
         or fail(repr(proposed))),
        ("a prefix the part already uses: refused, nothing written",
         lambda: again.returncode == 1 and "named with the prefix" in again.stderr
         and not os.path.exists(os.path.join(folder, "src", "book", "econ-ch3.md"))
         or fail(again.stderr)),
        ("the result built: each Table 1.1 its own book's caption, the picture its alt text, "
         "the links to the new pages",
         lambda: built.returncode == 0
         and "Prices and quantities" in built_page("econ-ch1.html")
         and "My own table" not in built_page("econ-ch1.html")
         and "My own table" in built_page("intro.html")
         and 'alt="A supply curve"' in built_page("econ-ch1.html")
         and 'href="econ-ch2.html#d"' in built_page("econ-ch1.html")
         or fail(built.stdout[-3000:] + built.stderr[-3000:])),
        ("--pages-from -: names from standard input, a pattern, a comment passed over",
         lambda: piped.returncode == 0 and os.path.isfile(os.path.join(
             piped_folder, "src", "book", "e2-ch1.md")) and os.path.isfile(os.path.join(
                 piped_folder, "src", "book", "e2-ch2.html"))
         and not os.path.exists(os.path.join(piped_folder, "src", "book", "e2-ch3.md"))
         or fail(piped.stdout + piped.stderr)),
        ("a reference leading out of the part: the page refused, nothing written",
         lambda: refusals["outward"][0].returncode == 1 and refusals["outward"][1]
         and "leads out of the part" in refusals["outward"][0].stderr
         and "secret" in refusals["outward"][0].stderr or fail(refusals["outward"][0].stderr)),
        ("a reference link to a page not imported, which isn't rewritten exactly: refused",
         lambda: refusals["reflink"][0].returncode == 1 and refusals["reflink"][1]
         and "couldn't all be rewritten exactly" in refusals["reflink"][0].stderr
         or fail(refusals["reflink"][0].stderr)),
        ("a stylesheet naming a page: refused, nothing written",
         lambda: refusals["naming"][0].returncode == 1 and refusals["naming"][1]
         and "styles/bad.css" in refusals["naming"][0].stderr
         and "moves apart from it" in refusals["naming"][0].stderr
         or fail(refusals["naming"][0].stderr)),
        ("a stylesheet whose @import, a bare string, leads out of the part: refused",
         lambda: refusals["importing"][0].returncode == 1 and refusals["importing"][1]
         and "styles/imp.css" in refusals["importing"][0].stderr
         and "leads out" in refusals["importing"][0].stderr
         or fail(refusals["importing"][0].stderr)),
        ("a LaTeX page: refused",
         lambda: refusals["latex"][0].returncode == 1 and refusals["latex"][1]
         and "a LaTeX source" in refusals["latex"][0].stderr
         or fail(refusals["latex"][0].stderr)),
        ("names that choose no page: each listed, nothing written",
         lambda: refusals["unknown"][0].returncode == 1 and refusals["unknown"][1]
         and "nope" in refusals["unknown"][0].stderr and "ch9*" in refusals["unknown"][0].stderr
         or fail(refusals["unknown"][0].stderr)),
        ("a page holding a script: imported, named, and in the report; refused with "
         "--active-content refuse",
         lambda: scripted.returncode == 0 and "WARNING: scripted.html holds" in scripted.stdout
         and "active content" in read(os.path.join(scripted_folder, "output", "reports",
                                                   "book", "import-pages.csv"))
         and refusals["scripted"][0].returncode == 1 and refusals["scripted"][1]
         and "--active-content refuse" in refusals["scripted"][0].stderr
         or fail(scripted.stdout + scripted.stderr + refusals["scripted"][0].stderr)),
        ("and an old Office file it links to, which the check can't read, said to be unread, "
         "not to hold what can run",
         lambda: "WARNING: media/old.doc can't be read to tell whether it holds what can run in "
         "a reader's browser: an old binary Office file, " in scripted.stdout
         or fail(scripted.stdout + scripted.stderr)),
        ("a prefix that isn't one: refused, exit 2",
         lambda: bad_prefix.returncode == 2 and "isn't a prefix" in bad_prefix.stderr
         or fail(bad_prefix.stderr)),
        ("a NoDerivatives book whose holders aren't this book's: refused, exit 2, nothing "
         "written, both books' holders and licenses named and --holder and --permission "
         "offered",
         lambda: no_derivatives.returncode == 2 and "NoDerivatives" in no_derivatives.stderr
         and "holders as read: Ann Lee and Bo Chen" in no_derivatives.stderr
         and "license CC-BY-ND-4.0" in no_derivatives.stderr
         and "this book: holders as read: Ann Lee; authors: Ann Lee; license CC-BY-SA-4.0"
         in no_derivatives.stderr and "--holder NAME" in no_derivatives.stderr
         and "--permission TEXT" in no_derivatives.stderr
         and not os.path.exists(os.path.join(nd_target, "src", "book", "econ-ch1.md"))
         or fail(no_derivatives.stderr)),
        ("a NoDerivatives book whose holders are this book's, written another way or by an "
         "ORCID iD under another name: imported, said, and the holder's adaptation recorded "
         "in based_on and the pages' licenses: entry, the license kept",
         lambda: own_by_name.returncode == 0 and own_by_orcid.returncode == 0
         and "its rights holders are this book's" in own_by_name.stdout
         and proposed_of(by_name)["based_on"][0]["permission"]
         == "Adapted by its copyright holders, Lee, Ann and Bo Chen."
         and proposed_of(by_orcid)["based_on"][0]["permission"]
         == "Adapted by its copyright holders, A. Lee and Chen, Bo."
         and proposed_of(by_name)["licenses"][0]["license"] == "CC-BY-ND-4.0"
         and "rights matched" in read(os.path.join(by_name, "output", "reports", "book",
                                                   "import-pages.csv"))
         or fail(own_by_name.stdout + own_by_name.stderr + own_by_orcid.stderr)),
        ("--relicense with --holder: the pages' license changed and the holder's relicensing "
         "recorded; --permission-file's statement on one line; --relicense alone refused, "
         "exit 2, nothing written",
         lambda: relicense.returncode == 0 and permit.returncode == 0
         and proposed_of(relicensed)["licenses"][0]["license"] == "CC-BY-SA-4.0"
         and proposed_of(relicensed)["licenses"][0]["permission"]
         == "Relicensed by its copyright holder, Ann Lee."
         and proposed_of(relicensed)["based_on"][0]["license"] == "CC-BY-ND-4.0"
         and proposed_of(permitted)["based_on"][0]["permission"]
         == "Used with permission of Ann Lee, granted 2026-11-30."
         and bare_relicense.returncode == 2 and "holder's to change" in bare_relicense.stderr
         and not os.path.exists(os.path.join(bare, "src", "book", "econ-ch1.md"))
         or fail(relicense.stderr + permit.stderr + bare_relicense.stderr)),
        ("a page a licenses: entry puts under NoDerivatives: refused naming the entry's "
         "holder where it isn't this book's; imported with the holder's adaptation recorded "
         "where it is",
         lambda: page_refused.returncode == 1 and "Dee Third" in page_refused.stderr
         and "ch2.html" in page_refused.stderr
         and not os.path.exists(os.path.join(page_refused_target, "src", "book",
                                             "econ-ch2.html"))
         and page_own.returncode == 0 and any(
             e.get("permission") == "Adapted by its copyright holder, Third, Dee."
             and e.get("pages") == ["econ-ch2"] for e in proposed_of(page_own_target)["licenses"])
         or fail(page_refused.stderr + page_own.stdout + page_own.stderr)),
        ("a link at src/<part>, in this project or the other book: refused, nothing written "
         "through it",
         lambda: to_link.returncode == 1 and "where a project keeps a folder of its own"
         in to_link.stderr
         and not os.path.exists(os.path.join(real, "econ-ch1.md"))
         and from_link.returncode == 2 and "is a link" in from_link.stderr
         and not os.path.exists(os.path.join(from_link_target, "src", "book", "econ-ch1.md"))
         or fail(to_link.stderr + from_link.stderr)),
    ]


def _made(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def case_identifier_by_hand(work):
    """Packing a project whose identifier was changed by hand, under the
    manifest of the release it came from, warns that nothing credits that
    release unless project.based_on names it, and still packs; a project
    whose based_on names it, and a new version under the same identifier,
    pack without the warning."""
    import shutil
    first = book(os.path.join(work, "first"))
    packed = run("pack-project.py", "-d", first, env=epoch_env())
    copies = {}
    for name in ("renamed", "credited", "revised"):
        copies[name] = os.path.join(work, name)
        shutil.copytree(first, copies[name], ignore=shutil.ignore_patterns("output"))
        write(os.path.join(copies[name], "src", "book", "02-markets.md"),
              "# Markets\n\nSupply and demand.\n")
    write(os.path.join(copies["renamed"], "project.yaml"),
          PROJECT.replace("org.example.econ", "org.example.mine"))
    write(os.path.join(copies["credited"], "project.yaml"),
          PROJECT.replace("org.example.econ", "org.example.mine")
          + "  based_on:\n    - {title: Principles of Economics, identifier: org.example.econ}\n")
    write(os.path.join(copies["revised"], "project.yaml"), PROJECT.replace('"1.2"', '"1.3"'))
    said = {name: run("pack-project.py", "-d", folder, env=epoch_env())
            for name, folder in copies.items()}
    warning = "doesn't name org.example.econ, so nothing this project builds credits"
    return [
        ("an identifier changed by hand: packed, with a warning naming the release and "
         "--new-adapter",
         lambda: packed.returncode == 0 and said["renamed"].returncode == 0
         and warning in said["renamed"].stdout and "--new-adapter" in said["renamed"].stdout
         or fail(said["renamed"].stdout + said["renamed"].stderr)),
        ("based_on naming the release, and a new version, packed without it",
         lambda: said["credited"].returncode == 0 and said["revised"].returncode == 0
         and warning not in said["credited"].stdout and warning not in said["revised"].stdout
         or fail(said["credited"].stdout + said["revised"].stdout + said["credited"].stderr)),
    ]


def case_repository_from_a_folder(work):
    """A folder Git would take for a repository, refused where the other
    book is a project's folder, which no archive's check has read: an
    import whose page names a HEAD, an objects, and a refs, and a merge
    that would hold them, each stop and write nothing; a merge whose two
    sides make the layout between them stops too; and the same files
    without the HEAD are an import's and a merge's as any are."""
    def book(top, identifier, pages):
        write(os.path.join(top, "project.yaml"),
              f"project:\n  identifier: {identifier}\n  title: A Book\n  language: en\n"
              "  license: CC-BY-4.0\n")
        write(os.path.join(top, "conversion.yaml"), "targets:\n  html:\n    format: html\n")
        for name, text in pages.items():
            write(os.path.join(top, "src", "book", name), text)

    links = "[h](repo/HEAD) [c](repo/config) [o](repo/objects/x) [r](repo/refs/y)"
    held = {"repo/HEAD": "ref: refs/heads/main\n", "repo/config": "[core]\n\tbare = false\n",
            "repo/objects/x": "x\n", "repo/refs/y": "y\n"}
    theirs = os.path.join(work, "theirs")
    book(theirs, "org.example.theirs", dict(held, **{"ch1.md": f"# One\n\nTheir words. {links}\n"}))
    plain = os.path.join(work, "plain")
    book(plain, "org.example.theirs", dict(
        {k: v for k, v in held.items() if k != "repo/HEAD"},
        **{"ch1.md": "# One\n\nTheir words. " + links.replace("[h](repo/HEAD) ", "") + "\n"}))
    ours = {}
    for name in ("import", "import-plain", "merge", "merge-plain", "between"):
        ours[name] = os.path.join(work, "ours-" + name)
        book(ours[name], "org.example.theirs", {"own.md": "# Ours\n\nOur words.\n"})
    # OURS holds an objects and a refs of its own; THEIRS brings the HEAD.
    for name in ("repo/objects/x", "repo/refs/y"):
        write(os.path.join(ours["between"], "src", "book", name), "ours\n")
    head_only = os.path.join(work, "head-only")
    book(head_only, "org.example.theirs", {"own.md": "# Ours\n\nOur words.\n",
                                           "repo/HEAD": "ref: refs/heads/main\n"})

    def imported(dest, source):
        return run("import-pages.py", "-d", dest, "--prefix", "imp", "--no-sandbox", source,
                   "--pages", "ch1")

    def merged(dest, source, into):
        return run("compare-projects.py", "--merge", "--no-sandbox", dest, source, "-o", into)

    def below(top):
        return sorted(os.path.relpath(os.path.join(root, name), top).replace(os.sep, "/")
                      for root, _, names in os.walk(top) for name in names)
    refused = imported(ours["import"], theirs)
    taken = imported(ours["import-plain"], plain)
    stopped = merged(ours["merge"], theirs, os.path.join(work, "merged"))
    joined = merged(ours["merge-plain"], plain, os.path.join(work, "merged-plain"))
    between = merged(ours["between"], head_only, os.path.join(work, "merged-between"))
    said = "Git would take"
    return [
        ("an import from a folder whose page names a HEAD beside objects and refs stops, "
         "names the HEAD, and writes nothing",
         lambda: refused.returncode != 0 and said in refused.stdout + refused.stderr
         and "repo/HEAD" in refused.stdout + refused.stderr
         and below(os.path.join(ours["import"], "src")) == ["book/own.md"]
         or fail((refused.stdout + refused.stderr)[-1200:])),
        ("the same files without the HEAD are imported",
         lambda: taken.returncode == 0
         and "book/imp/repo/objects/x" in below(os.path.join(ours["import-plain"], "src"))
         or fail((taken.stdout + taken.stderr)[-1200:])),
        ("a merge that would hold the layout stops, and makes no folder",
         lambda: stopped.returncode != 0 and said in stopped.stdout + stopped.stderr
         and not os.path.exists(os.path.join(work, "merged"))
         or fail((stopped.stdout + stopped.stderr)[-1200:])),
        ("a merge of the same files without the HEAD is made",
         lambda: joined.returncode == 0
         and "src/book/repo/refs/y" in below(os.path.join(work, "merged-plain"))
         or fail((joined.stdout + joined.stderr)[-1200:])),
        ("a merge whose sides make the layout between them, one's HEAD beside the other's "
         "objects and refs, stops",
         lambda: between.returncode != 0 and said in between.stdout + between.stderr
         and not os.path.exists(os.path.join(work, "merged-between"))
         or fail((between.stdout + between.stderr)[-1200:])),
    ]


CASES = [
    ("pack and extract", case_pack_and_extract),
    ("release day", case_release_day),
    ("pack refusals", case_pack_refusals),
    ("files and folders the user can't read", case_no_permission),
    ("an identifier changed by hand", case_identifier_by_hand),
    ("where it writes", case_output_path),
    ("build record", case_build_record),
    ("replicate", case_replicate),
    ("replication's trust", case_replication_trust),
    ("a PDF's page replicated", case_page_file_replicated),
    ("outputs", case_outputs),
    ("page licenses", case_page_licenses),
    ("draft status", case_draft_status),
    ("outline stub", case_toc_stub),
    ("restricted part", case_restricted_part),
    ("upstream", case_upstream),
    ("a part unpacked otherwise than its settings say", case_unpacked_otherwise),
    ("files only", case_files_only),
    ("crate metadata", case_crate_metadata),
    ("unsafe archives", case_unsafe_archives),
    ("compare", case_compare),
    ("merge", case_merge),
    ("import", case_import),
    ("an import and the licenses of what's cut from a page", case_import_piece_licenses),
    ("an import and the names of what's cut from a page", case_import_piece_names),
    ("a repository's layout from a folder, in an import and a merge",
     case_repository_from_a_folder),
    ("merge trust", case_merge_trust),
    ("merge, what OURS' own LaTeX reads", case_merge_ours_reads),
    ("kept players", case_kept_players),
    ("merge presets", case_merge_presets),
    ("thin", case_thin),
    ("fetch", case_fetch_project),
    ("convert.py given an archive", case_convert_archive),
    ("Python alone", case_python_alone),
]


# Started first, so that none is waited on alone at the end.
SLOW = {"a PDF's page replicated",
        "replication's trust",
        "replicate",
        "import",
        "outputs"}


def run_cases(cases):
    """The cases one after another, here: how many checks failed."""
    work = tempfile.mkdtemp(prefix="archive-tests-")
    failed = 0
    try:
        for label, case in cases:
            print(f"\n{label}")
            try:
                checks = case(os.path.join(work, label.replace(" ", "-")))
            except RAISED as exc:
                import traceback
                print("  " + traceback.format_exc().rstrip())
                print(f"  ERROR {label}: {why(exc)}")
                failed += 1
                continue
            for name, predicate in checks:
                before = len(SKIPS)
                try:
                    ok = predicate()
                except RAISED as exc:
                    ok, name = False, f"{name}  ({why(exc)})"
                if ok is None and len(SKIPS) > before:
                    print(f"  skip  {SKIPS[-1]}")
                    continue
                print(("  ok    " if ok else "  FAIL  ") + name)
                failed += not ok
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return failed


def main():
    failed, _ = parallel.suite(__file__, CASES, run_cases,
                               "Check a project's archives: packed, extracted, and built.",
                               first=SLOW)
    print(f"\n{failed} check(s) failed" if failed else "\nall archive checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

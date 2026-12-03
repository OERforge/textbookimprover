#!/usr/bin/env python3
"""What convert.py --new-version, --new-adapter, and --new-author propose:
the project's settings files as they'd be for a new release of the book,
or for an adaptation of it, each written beside the file it would change
(project-revised.yaml, project-adapted.yaml) for the person to read and
copy over it. Nothing is built, and no file of the person's is changed.

A file is changed by splicing (lib/yamlsplice.py), so its comments are
kept; where it can't be, it's written afresh from its settings and the
message says so.

--new-version [V] sets project.version to V, or to the version the
project's manifest records (or, with none, the project's own) with its
last number raised, and takes out project.published and a package's
version and modified, which then follow it. --new-adapter NAME and
--new-author NAME, each given again for each person, make the book an
adaptation: a new identifier, version 1.0 (or --new-version's), the
names as its adapters (the authors kept) or as its authors (the
original's credited as the work's antecedents), the copyright theirs,
--publisher's publisher or none, --title's title or the original's, the
original's license, and the original in project.based_on, from its
manifest where there is one (lib/lineage.py). What named the original
alone goes: its DOI, ISBNs, address, contact, and date. An original under
a NoDerivatives license stops it.

Copyright 2026 Robert Szarka
License: MIT (see LICENSE)
"""

import os
import re
import time
import uuid

import licenses
import lineage
import oerconfig
import people
import projectarchive
import projectpaths
import yamlsplice


class Refused(Exception):
    """What to say instead of proposing anything."""


# What names the original alone, which an adaptation doesn't carry.
ORIGINAL_ONLY = ("doi", "isbn", "url", "contact", "published")
# Where a new key goes in a project block: after the first of these it
# has, as the settings' own order puts it.
AFTER = {
    "version": ("identifier",),
    "adapters": ("authors", "title", "version", "identifier"),
    "editors": ("adapters", "authors", "title"),
    "publisher": ("editors", "adapters", "authors", "title"),
    "copyright": ("publisher", "editors", "adapters", "authors", "title"),
    "based_on": ("license", "copyright", "publisher"),
}
SUFFIX = {"revision": "revised", "adaptation": "adapted"}


def next_version(version):
    """version with its last number raised (1.2 to 1.3, 1.2.3 to 1.2.4,
    1.9 to 1.10), or ValueError where it doesn't end in a number."""
    found = re.search(r"(\d+)(\D*)$", str(version or ""))
    if not found or found.group(2):
        raise ValueError(version)
    return version[:found.start(1)] + str(int(found.group(1)) + 1)


def _read(path):
    """A settings file's text and settings, or (None, {}) where there's
    none. A link isn't read: what's proposed is the project's own."""
    if not os.path.lexists(path):
        return None, {}
    if os.path.islink(path) or not os.path.isfile(path):
        raise Refused(f"{projectpaths.placed(path)} is a link or isn't a file, so nothing "
                      "is proposed in its place")
    with open(path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    data = oerconfig.safe_load(text) or {}
    if not isinstance(data, dict):
        raise Refused(f"{projectpaths.placed(path)} doesn't hold a block of settings")
    return text, data


def _write(path, text):
    """text written to path through a new file that a link can't stand in
    for, put in place over whatever was there (a link included, which is
    replaced and not followed)."""
    if os.path.isdir(path) and not os.path.islink(path):
        raise Refused(f"{projectpaths.placed(path)} is a folder, so the proposal can't be "
                      "written there")
    new = f"{path}.{os.getpid()}.new"
    if os.path.lexists(new):
        os.remove(new)
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                 0o644)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    os.replace(new, path)


class Files:
    """The project's three settings files and the changes to each."""

    def __init__(self, base):
        where = projectpaths.of(base)
        self.paths = [where.project_file(), where.config_file(), where.packaging_file()]
        self.read = {path: _read(path) for path in self.paths}
        self.changes = {path: [] for path in self.paths}

    def project_block(self, path):
        block = self.read[path][1].get("project")
        return block if isinstance(block, dict) else {}

    def sets(self, key):
        return [path for path in self.paths if key in self.project_block(path)]

    def set(self, key, value):
        """project.key made value in each file that sets it, or added to
        project.yaml where none does."""
        for path in self.sets(key) or [self.paths[0]]:
            self.changes[path].append((("project", key), value))

    def drop(self, key):
        for path in self.sets(key):
            self.changes[path].append((("project", key), yamlsplice.DELETE))

    def drop_packaging(self, keys):
        """keys taken out of packaging.yaml's defaults and each package's
        block. Returns the keys found."""
        found = []
        data = self.read[self.paths[2]][1]
        for block, path in [((data.get("defaults") or {}), ("defaults",))] + [
                (target, ("targets", name)) for name, target in
                (data.get("targets") or {}).items() if isinstance(target, dict)]:
            for key in keys:
                if isinstance(block, dict) and key in block:
                    self.changes[self.paths[2]].append((path + (key,), yamlsplice.DELETE))
                    found.append(key)
        return found

    def rename_files(self, old, new):
        """Each target's or package's filename that holds the identifier
        old, given new in its place. Returns the filenames changed."""
        found = []
        for path in self.paths[1:]:
            for name, target in (self.read[path][1].get("targets") or {}).items():
                given = target.get("filename") if isinstance(target, dict) else None
                if isinstance(given, str) and old and old in given:
                    self.changes[path].append((("targets", name, "filename"),
                                               given.replace(old, new)))
                    found.append(given)
        return found

    def write(self, base, kind):
        """Each changed file's proposal written beside it, named for kind.
        Returns [(proposal, original, comments kept)]."""
        out = []
        for path in self.paths:
            changes = self.changes[path]
            if not changes:
                continue
            text, data = self.read[path]
            stem, ending = os.path.splitext(path)
            proposal = f"{stem}-{SUFFIX[kind]}{ending}"
            kept = True
            if text is None:
                text, kept = _fresh({}, changes), None
            else:
                after = {("project", key): keys for key, keys in AFTER.items()}
                try:
                    text = yamlsplice.edit(text, changes, after)
                except yamlsplice.Unspliced:
                    text, kept = _fresh(data, changes), False
            _write(proposal, text)
            out.append((proposal, path, kept))
        return out


def _fresh(data, changes):
    """The settings with the changes made, written afresh."""
    import copy
    import yaml
    made = copy.deepcopy(data)
    for path, value in changes:
        yamlsplice._apply(made, path, value)
    for key in ("project", "defaults", "targets"):
        if made.get(key) == {}:
            del made[key]
    return ("# Proposed by TextbookImprover's convert.py, written afresh from the settings: "
            "the\n# comments of the file it would replace couldn't be kept.\n"
            + yaml.safe_dump(made, sort_keys=False, allow_unicode=True, width=100))


def _settings(base):
    """The project block as the settings files resolve it."""
    import inputs
    schema, project_schema = inputs.schemas()
    documents = inputs._documents(base, schema, project_schema)
    try:
        return oerconfig.resolve(schema, project_schema, documents,
                                 allow_unknown=True).project
    except oerconfig.ConfigError as exc:
        raise Refused(f"the settings can't be read: {exc}")


def _manifest(base):
    try:
        return projectarchive.read(base)
    except projectarchive.Problem as exc:
        raise Refused(f"{projectarchive.NAME} at the project's top can't be read as its "
                      f"manifest: {exc}")


def _year():
    import tiversion
    return time.gmtime(tiversion.epoch()).tm_year


def _listed(written):
    return " and ".join(projectpaths.placed(p) for p, _, _ in written)


def _check_them(written):
    """What to do with the proposals: one, or several."""
    if len(written) == 1:
        return ("Check it, replace the file with it (copy or rename), and run again.")
    return ("Check them, replace each file with its proposal (copy or rename), and run "
            "again.")


def _make(written):
    return "make" if len(written) > 1 else "makes"


def _empties(written):
    """A note for each proposal that holds no settings, its blocks all
    taken out: the file it would replace can go instead."""
    import yaml
    out = []
    for proposal, original, _ in written:
        try:
            with open(proposal, encoding="utf-8-sig") as fh:
                held = oerconfig.without_hollow(oerconfig.safe_load(fh.read()) or {})
        except (OSError, ValueError, yaml.YAMLError):
            continue
        if not held:
            out.append(f" {projectpaths.placed(proposal)} holds no settings, so you can "
                       f"delete {projectpaths.placed(original)} instead of replacing it.")
    return "".join(out)


def _comments(written):
    lost = [projectpaths.placed(original) for _, original, kept in written if kept is False]
    if not lost:
        return ""
    return (" The comments of " + " and ".join(lost) + " couldn't be kept (a block in flow "
            "style, or a key sharing a line), so each proposal is written afresh from its "
            "settings.")


def revise(base, version=""):
    """--new-version: (written, message)."""
    kept = _manifest(base)
    project = _settings(base)
    now = str(project.get("version") or "")
    recorded = str(kept["project"].get("version", "")) if kept else now
    files = Files(base)
    if not recorded and not kept:
        # A book versioned only in packaging.yaml, as before the project
        # took the version: its version is raised, and moves.
        packaged = (files.read[files.paths[2]][1].get("defaults") or {}).get("version")
        recorded = licenses.one_line(packaged) if packaged else ""
    if not version:
        if not recorded:
            raise Refused("the book has no version to raise (project.version is unset"
                          + (f", as {projectarchive.NAME} records it" if kept else "")
                          + "); give the one to make it, --new-version 1.0")
        try:
            version = next_version(recorded)
        except ValueError:
            raise Refused(f"its version, {projectarchive.shown(recorded)}, doesn't end in a "
                          "number to raise; give the one to make it, --new-version V")
    version = licenses.one_line(version)
    if not version or len(version) > 64:
        raise Refused("--new-version's version is empty or longer than 64 characters")
    if kept and version == str(kept["project"].get("version", "")):
        raise Refused(f"{projectarchive.NAME} records version {projectarchive.shown(version)} "
                      "already; a new release needs a version it doesn't")
    files.set("version", version)
    dropped = ["published"] if files.sets("published") else []
    files.drop("published")
    packaged = files.drop_packaging(("version", "modified"))
    written = files.write(base, "revision")
    identifier = licenses.one_line(project.get("identifier"))
    said = [f"Wrote {_listed(written)}, which {_make(written)} this version {version} of "
            f"{identifier}"
            + (f" (was {projectarchive.shown(recorded)})" if recorded else "") + "."]
    if dropped:
        said.append("project.published is taken out, so this version is dated by the day "
                    "it's built until it's packed, and then by the day it was first packed, "
                    "unless you set it again.")
    if packaged:
        said.append(f"packaging.yaml's {' and '.join(sorted(set(packaged)))} "
                    "are taken out, and now follow project.version and the run's day.")
    said.append(_check_them(written) + " Nothing was built." + _comments(written)
                + _empties(written))
    return written, " ".join(said)


def _named(names, flag):
    out = []
    for name in names:
        checked, problems = people.check(name, flag, "person")
        if problems or not isinstance(checked, str):
            raise Refused(problems[0] if problems else f"{flag} takes a name")
        if len(checked) > 200:
            raise Refused(f"{flag}'s name is longer than 200 characters")
        out.append(checked)
    return out


def original(base, kept, project, new_work=False):
    """The based_on entry for the book as it was: from its manifest where
    there is one (and from its settings as they are now for what an older
    manifest doesn't record), with the manifest's inputs digest. Returns
    (entry, said), said what the message should say of where it's from."""
    said = ""
    entry = {}
    source = dict(kept["project"]) if kept else {}
    recorded = kept and any(key in source for key in projectarchive.CREDIT_KEYS)
    for key in ("title", "identifier", "version", "license"):
        value = source.get(key) if kept else project.get(key)
        if licenses.one_line(value):
            entry[key] = licenses.one_line(value)
    for key in ("authors", "adapters", "editors", "publisher", "copyright", "doi", "url",
                "based_on"):
        value = source.get(key) if recorded else project.get(key)
        if value not in (None, "", [], {}):
            entry[key] = value
    if kept and not recorded:
        said = (f" Its people, publisher, and copyright line are taken from the settings as "
                f"they are now, since {projectarchive.NAME} doesn't record them: check them.")
    elif not kept:
        said = (" With no manifest, the original is described by the settings as they are "
                "now, and has no inputs digest: check it.")
    if kept:
        entry["inputs"] = kept["digests"]["inputs"]
    if new_work:
        entry["relation"] = "new-work"
    checked, problems = lineage.check(entry, "the original")
    if problems:
        where = projectarchive.NAME if kept else "the settings"
        raise Refused(f"the original, as {where} describes it, can't be credited: "
                      + "; ".join(problems[:3]))
    return checked, said


def adapt(base, adapters=(), authors=(), editors=(), publisher="", title="", version="",
          relicense="", permission=""):
    """--new-adapter or --new-author: (written, message). relicense and
    permission are --relicense and --holder or --permission as
    lineage.rights_statement makes them: a NoDerivatives original is
    adapted only where its rights holders are the adaptation's (its new
    adapters or authors, whom its copyright line names) or a permission
    is stated, and the adaptation takes relicense in place of the
    original's license where it's given."""
    if adapters and authors:
        raise Refused("--new-adapter and --new-author disagree about who wrote the book; "
                      "give one of them")
    adapters = _named(adapters, "--new-adapter")
    authors = _named(authors, "--new-author")
    editors = _named(editors, "--editor")
    publisher = _named([publisher], "--publisher")[0] if publisher else ""
    title = licenses.one_line(title)
    if len(title) > 500:
        raise Refused("--title is longer than 500 characters")
    kept = _manifest(base)
    project = _settings(base)
    entry, from_where = original(base, kept, project, new_work=bool(authors))
    theirs = entry.get("license", "")
    people_now = adapters or authors
    if permission:
        entry["permission"] = permission
    elif lineage.no_derivatives(theirs):
        pairs = lineage.rights_match(entry, {"authors": people_now})
        if not pairs:
            raise Refused(
                f"the original is under {theirs}, a NoDerivatives license, which doesn't allow "
                "sharing an adaptation of it, and its rights holders aren't the adaptation's "
                "(" + lineage.rights_summary("the original", entry) + "; the adaptation: "
                + licenses.names_joined(people_now) + "). If you hold its copyright (its "
                "holder written another way, say), give --holder NAME; if you have its "
                "holder's permission, --permission TEXT, as it should be printed; with either, "
                "--relicense LICENSE gives the adaptation another license (a reading of the "
                "license, not legal advice)")
        entry["permission"] = lineage.holder_statement([mine for _, mine in pairs])
    version = licenses.one_line(version) or "1.0"
    identifier = "i" + uuid.uuid4().hex
    copyright = f"© {_year()} {licenses.names_joined(people_now)}"
    files = Files(base)
    files.set("identifier", identifier)
    files.set("version", version)
    if adapters:
        files.set("adapters", adapters)
        if editors:
            files.set("editors", list(project.get("editors") or []) + editors)
    else:
        files.set("authors", authors)
        files.drop("adapters")
        if editors:
            files.set("editors", editors)
        else:
            files.drop("editors")
    if publisher:
        files.set("publisher", publisher)
    else:
        files.drop("publisher")
    files.set("copyright", copyright)
    if title:
        files.set("title", title)
    if relicense:
        files.set("license", relicense)
    files.set("based_on", [_plain(entry)])
    gone = [key for key in ORIGINAL_ONLY if files.sets(key)]
    for key in gone:
        files.drop(key)
    packaged = files.drop_packaging(("version", "modified"))
    renamed = files.rename_files(entry.get("identifier", ""), identifier)
    written = files.write(base, "adaptation")
    lines = [f"Wrote {_listed(written)}, which {_make(written)} this book "
             + ("a new work based on " if authors else "an adaptation of ")
             + f"{projectarchive.shown(entry.get('identifier', '') or entry['title'])}"
             + (f" version {projectarchive.shown(entry['version'])}" if entry.get("version")
                else "") + ":",
             f"  identifier  {identifier} (generated; yours to change)",
             f"  version     {version}"]
    if adapters:
        lines += [f"  authors     {licenses.names_joined(people.names(project.get('authors') or [])) or 'none'}, as before",
                  f"  adapters    {licenses.names_joined(adapters)}"]
    else:
        lines.append(f"  authors     {licenses.names_joined(authors)}")
    if editors:
        lines.append(f"  editors     {licenses.names_joined(editors)} added")
    lines += [f"  publisher   {publisher or 'none (give --publisher to set one)'}",
              f"  copyright   {copyright} (yours to change)",
              (f"  license     {relicense} (the original's was {theirs or 'unset'})"
               if relicense else f"  license     {theirs or 'unset'}, the original's")]
    if entry.get("permission"):
        lines.append(f"  permission  {entry['permission']}")
    if title:
        lines.append(f"  title       {title}")
    said = "\n".join(lines)
    more = []
    if gone:
        more.append("Taken out, since they name the original: project."
                    + ", project.".join(gone) + ".")
    if packaged:
        more.append(f"packaging.yaml's {' and '.join(sorted(set(packaged)))} taken out.")
    if renamed:
        more.append("A file name with the original's identifier in it now has the new one.")
    if project.get("editions") or any(isinstance(v, dict) and v.get("identifier")
                                      for v in (project.get("parts") or {}).values()):
        more.append("The editions' and parts' own identifiers, ISBNs, and DOIs are the "
                    "original's: change them too.")
    if project.get("funding") or licenses.one_line((project.get("series") or {}).get("name")):
        more.append("Its funders and series are the original's: keep them only if they "
                    "hold for the adaptation.")
    if lineage.shares_alike(theirs) and not entry.get("permission"):
        more.append(f"{theirs} asks an adaptation to carry the same license or a "
                    "compatible one.")
    more.append("Say what you changed in based_on's changes, for the verso. "
                + _check_them(written) + " Nothing was built." + from_where
                + _comments(written) + _empties(written))
    return written, said + "\n" + " ".join(more)


def _plain(value):
    """A setting's value as YAML writes it: mappings and lists of text."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return str(value)

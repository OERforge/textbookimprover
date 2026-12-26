#!/usr/bin/env python3
"""What a book is adapted from or based on: project.based_on, a list of
the originals, each the book as it was when it was adapted.

An entry is a mapping: the original's title (which an entry needs),
identifier, version, authors, adapters, editors, publisher, copyright line, license,
DOI, address, and inputs digest, as its own settings or its manifest gave
them; relation, adaptation (the default) or new-work; the adapter's
changes, in a sentence or two; permission, a statement of the right to
adapt or relicense it where its license doesn't give it; and the
original's own based_on, so a chain of adaptations keeps every link. convert.py --new-adapter and --new-author
write one; an adapter can write one by hand for an original that came
without a manifest.

The verso credits each original as Creative Commons recommends crediting
a work ("Adapted from" for an adaptation, "Based on" for a new work), an
EPUB credits a new work's original authors and editors as its
antecedents (MARC's ant), and a cartridge's manifest names each original
in a relation of the kind isbasedon.

A NoDerivatives license, or a ShareAlike one other than the book's, binds
everyone but the work's copyright holder, who may adapt and relicense
their own work. So a book's rights holders (its copyright's holders, or
its authors, or its publisher) are matched with the original's
(rights_match): by ORCID iD or ROR ID where both name one, and otherwise
by name, case, accents, punctuation, and order aside. Where they're the
same, or where the person states a permission (rights_statement, for
--holder and --permission), the work is the holder's to adapt, and the
statement is recorded and printed with the credit. Neither is checked
against anything but the settings: they're what the person says, and
the book says it too. A reading of the licenses, not legal advice.

Copyright 2026 Robert Szarka
License: MIT (see LICENSE)
"""

import re
import unicodedata

import licenses
import people

KEYS = ("title", "identifier", "version", "authors", "adapters", "editors", "publisher",
        "copyright",
        "license", "doi", "url", "inputs", "relation", "changes", "permission", "based_on")
# How this book stands to the original: an adaptation of it (convert.py
# --new-adapter), whose verso says "Adapted from", or a new work based on
# it (--new-author), "Based on".
RELATIONS = ("adaptation", "new-work")
TEXT_KEYS = ("title", "identifier", "version", "license", "changes", "permission")
INPUTS = re.compile(r"sha256:[0-9a-f]{64}")
# A chain is as long as the adaptations of adaptations, and each level a
# list a person wrote or a run copied; neither has a reason to be long.
DEEPEST = 8
MOST = 32
LONGEST = 2000


def _text(value, where, key, problems):
    if isinstance(value, (bool, dict, list)):
        problems.append(f"{where}'s {key} is {value!r}; give it as text")
        return None
    text = str(value).strip()
    if licenses.CONTROL.search(text):
        problems.append(f"{where}'s {key} is {text!r}, which holds a control character")
        return None
    if len(text) > LONGEST:
        problems.append(f"{where}'s {key} is longer than {LONGEST} characters")
        return None
    return text or None


def check(value, where, depth=0):
    """An entry of based_on as a setting takes it, and the problems it
    has, each naming where (based_on's first entry)."""
    import identifiers
    if not isinstance(value, dict):
        return None, [f"{where} is {value!r}; give a mapping with the original's title, "
                      "and its authors, publisher, and license as you know them"]
    problems = []
    unknown = sorted(str(k) for k in value if k not in KEYS)
    if unknown:
        problems.append(f"{where} has {', '.join(unknown)}, which it doesn't take; it takes "
                        + ", ".join(KEYS))
    out = {}
    for key in TEXT_KEYS:
        if value.get(key) is not None:
            text = _text(value[key], where, key, problems)
            if text:
                out[key] = text
    if "title" not in out:
        problems.append(f"{where} has no title; give the original's, as its verso or title "
                        "page gives it")
    relation = out.get("relation") or str(value.get("relation") or "").strip()
    if value.get("relation") is not None:
        if relation not in RELATIONS:
            problems.append(f"{where}'s relation is {value['relation']!r}; give adaptation "
                            "(this book adapts it) or new-work (a new work based on it)")
        else:
            out["relation"] = relation
    for key in ("authors", "adapters", "editors"):
        given = value.get(key)
        if given is None:
            continue
        listed = given if isinstance(given, list) else [given]
        if len(listed) > MOST:
            problems.append(f"{where}'s {key} has more than {MOST} entries")
            continue
        kept = []
        for index, person in enumerate(listed, 1):
            checked, more = people.check(person, people.entry(f"{where}'s {key}", index),
                                         "person")
            problems += more
            if checked is not None and not more:
                kept.append(checked)
        if kept:
            out[key] = kept
    if value.get("publisher") not in (None, ""):
        checked, more = people.check(value["publisher"], f"{where}'s publisher",
                                     "organization")
        problems += more
        if checked is not None and not more:
            out["publisher"] = checked
    if value.get("copyright") not in (None, ""):
        checked, more = licenses.check_copyright(value["copyright"], f"{where}'s copyright")
        problems += more
        if not more and checked:
            out["copyright"] = checked
    for key, check_one in (("doi", identifiers.doi), ("url", identifiers.url)):
        if value.get(key) not in (None, ""):
            try:
                out[key] = check_one(value[key])
            except ValueError as exc:
                problems.append(f"{where}'s {key}: {exc}")
    if value.get("inputs") not in (None, ""):
        text = str(value["inputs"]).strip()
        if INPUTS.fullmatch(text):
            out["inputs"] = text
        else:
            problems.append(f"{where}'s inputs is {text[:80]!r}; it's sha256: and 64 "
                            "hexadecimal digits, as the original's manifest gives it")
    if value.get("based_on") not in (None, [], ""):
        earlier, more = check_all(value["based_on"], f"{where}'s based_on", depth + 1)
        problems += more
        if earlier:
            out["based_on"] = earlier
    return out, problems


def check_all(value, where="based_on", depth=0):
    """A list of entries (check), and the problems it has."""
    if depth >= DEEPEST:
        return [], [f"{where} goes deeper than {DEEPEST} adaptations"]
    listed = value if isinstance(value, list) else [value]
    if len(listed) > MOST:
        return [], [f"{where} has more than {MOST} entries"]
    out, problems = [], []
    for index, entry in enumerate(listed, 1):
        checked, more = check(entry, people.entry(where, index), depth)
        problems += more
        if checked and not more:
            out.append(checked)
    return out, problems


def relation(entry):
    return entry.get("relation") or "adaptation"


def ancestors(project):
    """The people a new work's originals name, each author, adapter, and
    editor of an entry whose relation is new-work, for MARC's ant, a
    creator of the work it's based on. An adaptation's original authors
    are the book's own, so they're credited as authors already."""
    out = []
    for entry in project.get("based_on") or []:
        if isinstance(entry, dict) and relation(entry) == "new-work":
            for key in ("authors", "adapters", "editors"):
                out += [person for person in entry.get(key) or [] if people.name(person)]
    return out


def credit_parts(entry):
    """The credit to an original, as runs of (text, kind, address), as
    licenses.tasl_parts gives them: "Adapted from" or "Based on", the
    title (kind "title", linked to its DOI or address), its version, by
    its authors (or its publisher where it names none), edited by its
    editors, published by its publisher (kind "publisher", linked to its
    own address where it gives one), its copyright line, and the
    license (kind "license", linked to its deed), "used under"; then
    "itself adapted from" each of its own originals; then the adapter's
    changes. English, as the verso is."""
    import identifiers

    def address(item):
        if item.get("doi"):
            try:
                return "https://doi.org/" + identifiers.doi(item["doi"])
            except ValueError:
                pass
        return item.get("url") or ""

    def one(item, lead):
        runs = [(lead, "", ""), (licenses.one_line(item.get("title")), "title", address(item))]
        version = licenses.one_line(item.get("version"))
        if version:
            runs.append((", version " + version, "", ""))
        by = people.names(item.get("authors") or [])
        if by:
            runs.append((", by " + licenses.names_joined(by), "", ""))
        adapted = people.names(item.get("adapters") or [])
        if adapted:
            runs.append((", adapted by " + licenses.names_joined(adapted), "", ""))
        edited = people.names(item.get("editors") or [])
        if edited:
            runs.append((", edited by " + licenses.names_joined(edited), "", ""))
        if people.name(item.get("publisher")):
            publisher = item["publisher"]
            site = publisher.get("url") if isinstance(publisher, dict) else ""
            try:
                site = identifiers.url(site) if site else ""
            except ValueError:
                site = ""
            runs += [(", published by ", "", ""),
                     (licenses.one_line(people.name(publisher)), "publisher", site)]
        line = licenses.copyright_line(item.get("copyright"))
        if line:
            runs.append((", " + line.rstrip("."), "", ""))
        if licenses.one_line(item.get("license")):
            found = licenses.known(item.get("license"))
            runs += [(", originally under " if licenses.one_line(item.get("permission"))
                      else ", dedicated to the public domain under " if found and found[2]
                      else ", used under ", "", ""),
                     (licenses.short_name(item["license"]), "license",
                      found[1] if found else "")]
        for earlier in item.get("based_on") or []:
            runs += one(earlier, "; itself adapted from " if relation(earlier) == "adaptation"
                        else "; itself based on ")
        return runs

    runs = one(entry, "Adapted from " if relation(entry) == "adaptation" else "Based on ")
    runs.append((".", "", ""))
    permission = licenses.one_line(entry.get("permission"))
    if permission:
        runs.append((" " + permission + ("" if permission[-1:] in ".!?" else "."), "", ""))
    changes = licenses.one_line(entry.get("changes"))
    if changes:
        runs.append((" " + changes + ("" if changes[-1:] in ".!?" else "."), "", ""))
    return runs


def credit_sentence(entry):
    """The credit as plain text (credit_parts)."""
    return "".join(text for text, _, _ in credit_parts(entry))


def shares_alike(license_id):
    """Whether a license asks an adaptation to carry it, or a compatible
    one (ShareAlike), by its SPDX identifier or in words, as
    no_derivatives reads one."""
    text = licenses.one_line(license_id)
    found = licenses.CC.match(text)
    return found.group(1).upper().endswith("-SA") if found else bool(SHARE_ALIKE.search(text))


# A NoDerivatives license in words: as Creative Commons writes one ("CC
# BY-ND 4.0"), by its name ("Attribution-NoDerivatives", "NoDerivs" before
# 4.0, "No Derivative Works" before 3.0), or by its deed's address. A
# hyphen is one as typed or as typeset: text copied from a page or a
# PDF has U+2010 to U+2015 for it (a hyphen, a non-breaking one, the
# dashes) or the minus sign, and "CC BY-ND" so written was read as a
# license that allows adaptation. After "CC" or "Creative Commons" the
# parts may stand apart by a space, an underscore, or a stroke as well,
# or by a hyphen with spaces about it; without it only by a hyphen,
# since "by ND Press" names no license.
_HYPHEN = r"[-\u2010-\u2015\u2212]"
_BETWEEN = r"(?:\s?" + _HYPHEN + r"\s?|[\s_/])"
NO_DERIVATIVES = re.compile(
    r"\bBY" + _HYPHEN + "(?:NC" + _BETWEEN + r")?ND\b"
    r"|\b(?:CC|Creative Commons)" + _BETWEEN + "BY" + _BETWEEN + "(?:NC" + _BETWEEN
    + r")?ND\b"
    r"|\bNo(?:" + _HYPHEN + r"|\s)?Deriv(?:ative|s\b)", re.I)


def no_derivatives(license_id):
    """Whether a Creative Commons license allows no adaptation to be
    shared (NoDerivatives), by its SPDX identifier or in words: a license
    is given as either, and one read past here is one a book is adapted
    against."""
    text = licenses.one_line(license_id)
    found = licenses.CC.match(text)
    return "-ND" in found.group(1).upper() if found else bool(NO_DERIVATIVES.search(text))


# A ShareAlike license in words, as NO_DERIVATIVES has the other: "CC
# BY-SA 4.0", "Attribution-ShareAlike", or its deed's address.
SHARE_ALIKE = re.compile(
    r"\bBY" + _HYPHEN + "(?:NC" + _BETWEEN + r")?SA\b"
    r"|\b(?:CC|Creative Commons)" + _BETWEEN + "BY" + _BETWEEN + "(?:NC" + _BETWEEN
    + r")?SA\b"
    r"|\bShare(?:" + _HYPHEN + r"|\s)?Alike\b", re.I)
_NONCOMMERCIAL = re.compile(r"\bNC\b|\bNon(?:" + _HYPHEN + r"|\s)?Commercial", re.I)
# Its version, and after it a port's jurisdiction: "3.0 US", "3.0-us",
# "3.0/us/".
_VERSION = re.compile(r"(?<![\d.])([1-4]\.[05])(?![\d.])(?:" + _BETWEEN + r"([a-z]{2,3})\b)?",
                      re.I)


def _share_alike_parts(license_id):
    """A ShareAlike license, however it's written, as (whether it's
    NonCommercial, its version, its port's jurisdiction or ""), or None
    where it names no version, or more than one, so that which license it
    is can't be told."""
    text = licenses.one_line(license_id)
    # 4.0 has no ports, so the word after it is no jurisdiction's.
    versions = {(version, "" if version == "4.0" else port.upper())
                for version, port in _VERSION.findall(text)}
    if not shares_alike(text) or len(versions) != 1:
        return None
    return (bool(_NONCOMMERCIAL.search(text)), *versions.pop())


def same_share_alike(one, other):
    """Whether two ShareAlike licenses are one, each by its identifier or
    in words: "CC BY-SA 4.0" is CC-BY-SA-4.0."""
    if licenses.one_line(one).upper() == licenses.one_line(other).upper():
        return True
    mine = _share_alike_parts(one)
    return mine is not None and mine == _share_alike_parts(other)


def license_problems(project):
    """Warnings for the book's license beside its originals': each
    ShareAlike original whose license differs from the book's, which the
    license asks an adaptation to carry, or a compatible one; and each
    NoDerivatives original, whose license doesn't allow sharing an
    adaptation. An original with a permission, or whose rights holders
    are the book's (rights_match), is the holder's to adapt and isn't
    warned of. A reading of the licenses, not legal advice."""
    out = []
    mine = licenses.one_line(project.get("license"))
    for entry in project.get("based_on") or []:
        if not isinstance(entry, dict) or licenses.one_line(entry.get("permission")) \
                or rights_match(entry, project):
            continue
        theirs = licenses.one_line(entry.get("license"))
        title = licenses.one_line(entry.get("title"))
        if no_derivatives(theirs):
            out.append(f"based_on: {title} is under {theirs}, which doesn't allow an "
                       "adaptation of it to be shared")
        elif shares_alike(theirs) and not same_share_alike(theirs, mine):
            out.append(f"based_on: {title} is under {theirs}, which asks an adaptation to "
                       f"carry the same license or a compatible one, and this book's is "
                       f"{mine or 'unset'}")
    return out


# ---------------------------------------------------------------------------
# Who holds the rights
# ---------------------------------------------------------------------------

LONGEST_HOLDER = 500


def rights_holders(block):
    """Who holds the rights in a book, an original, or a licenses: entry,
    as people and organizations are given: its copyright's holders where
    its copyright gives them as parts, and otherwise its authors, and
    otherwise its publisher (or a licenses: entry's author). A copyright
    written as a line names no one this can read."""
    if not isinstance(block, dict):
        return []
    copyright = block.get("copyright")
    if isinstance(copyright, dict) and copyright.get("holder") not in (None, "", []):
        holder = copyright["holder"]
        return [h for h in (holder if isinstance(holder, list) else [holder])
                if people.name(h)]
    for key in ("authors", "author"):
        given = block.get(key)
        if given not in (None, "", []):
            return [p for p in (given if isinstance(given, list) else [given])
                    if people.name(p)]
    publisher = block.get("publisher")
    return [publisher] if people.name(publisher) else []


def name_key(name):
    """A name as rights_match compares it: its letters and digits, case
    and accents aside, its words in order, so that "Szarka, Robert" is
    "Robert Szarka" and "R. Szarka" isn't."""
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    return tuple(sorted(w for w in re.split(r"[^\w]+", text) if w and w != "_"))


def _ids(person):
    if not isinstance(person, dict):
        return {}
    found = {}
    for key, check_one in (("orcid", people.orcid), ("ror", people.ror)):
        if person.get(key):
            try:
                found[key] = check_one(person[key])
            except ValueError:
                pass
    return found


def same_holder(one, other):
    """Whether two people or organizations, as settings give them, are one:
    by ORCID iD or ROR ID where both give the same kind, else by name."""
    mine, theirs = _ids(one), _ids(other)
    shared = set(mine) & set(theirs)
    if shared:
        return all(mine[k] == theirs[k] for k in shared)
    key = name_key(people.name(one))
    return bool(key) and key == name_key(people.name(other))


def rights_match(theirs, mine):
    """The original's holders each among the book's, as [(theirs, mine)]
    names, or [] where any isn't or either names none (rights_holders)."""
    given, own = rights_holders(theirs), rights_holders(mine)
    if not given or not own:
        return []
    pairs = []
    for holder in given:
        match = next((h for h in own if same_holder(holder, h)), None)
        if match is None:
            return []
        pairs.append((people.name(holder), people.name(match)))
    return pairs


def rights_summary(label, block):
    """A book's or an original's rights in a line, for a message: its
    copyright, its holders as read, its authors, and its license."""
    parts = []
    line = licenses.copyright_line(block.get("copyright")) if isinstance(block, dict) else ""
    if line:
        parts.append(line.rstrip("."))
    holders = people.names(rights_holders(block))
    if holders:
        parts.append("holders as read: " + licenses.names_joined(holders))
    authors = people.names(block.get("authors") or []) if isinstance(block, dict) else []
    if authors:
        parts.append("authors: " + licenses.names_joined(authors))
    parts.append("license " + (licenses.one_line((block or {}).get("license")) or "unset"))
    return f"{label}: " + "; ".join(parts)


def holder_statement(names, relicensed=False):
    """The permission a book's own holder gives: "Adapted by its copyright
    holder, Robert Szarka.", or "Relicensed by …" where its license is
    changed too (names one or more)."""
    names = [licenses.one_line(n) for n in names if licenses.one_line(n)]
    return (("Relicensed" if relicensed else "Adapted") + " by its copyright holder"
            + ("s" if len(names) > 1 else "") + ", " + licenses.names_joined(names) + ".")


def rights_statement(relicense="", holder="", permission=""):
    """--relicense LICENSE with --holder NAME or --permission TEXT, as a
    command takes them: (license, statement, problems). --holder and
    --permission each stand alone, the license kept; --relicense needs one
    of them, since a license is its holder's to change."""
    problems = []
    # Each as given, its line breaks and tabs (a file's) made spaces, so a
    # control character is seen before one_line would drop it.
    relicense, holder, permission = (" ".join(str(v or "").split())
                                     for v in (relicense, holder, permission))
    if holder and permission:
        problems.append("--holder and --permission both say why; give one of them")
    if relicense and not (holder or permission):
        problems.append("--relicense changes a license, which is its holder's to change: "
                        "give --holder NAME, the copyright holder you are or act for, or "
                        "--permission TEXT, the holder's permission as it should be printed")
    for flag, value, most in (("--relicense", relicense, 200), ("--holder", holder,
                                                               LONGEST_HOLDER),
                              ("--permission", permission, LONGEST)):
        if licenses.CONTROL.search(value):
            problems.append(f"{flag} holds a control character")
        elif len(value) > most:
            problems.append(f"{flag} is longer than {most} characters")
    if problems:
        return relicense, "", problems
    statement = holder_statement([holder], bool(relicense)) if holder else permission
    return relicense, statement, []

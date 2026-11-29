#!/usr/bin/env python3
"""What a book is adapted from or based on: project.based_on, a list of
the originals, each the book as it was when it was adapted.

An entry is a mapping: the original's title (which an entry needs),
identifier, version, authors, adapters, editors, publisher, copyright line, license,
DOI, address, and inputs digest, as its own settings or its manifest gave
them; relation, adaptation (the default) or new-work; the adapter's
changes, in a sentence or two; and the original's own based_on, so a chain
of adaptations keeps every link. convert.py --new-adapter and --new-author
write one; an adapter can write one by hand for an original that came
without a manifest.

The verso credits each original as Creative Commons recommends crediting
a work ("Adapted from" for an adaptation, "Based on" for a new work), an
EPUB credits a new work's original authors and editors as its
antecedents (MARC's ant), and a cartridge's manifest names each original
in a relation of the kind isbasedon.

Copyright 2026 Robert Szarka
License: MIT (see LICENSE)
"""

import re

import licenses
import people

KEYS = ("title", "identifier", "version", "authors", "adapters", "editors", "publisher",
        "copyright",
        "license", "doi", "url", "inputs", "relation", "changes", "based_on")
# How this book stands to the original: an adaptation of it (convert.py
# --new-adapter), whose verso says "Adapted from", or a new work based on
# it (--new-author), "Based on".
RELATIONS = ("adaptation", "new-work")
TEXT_KEYS = ("title", "identifier", "version", "license", "changes")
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
    editors, published by its publisher, its copyright line, and the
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
            runs.append((", published by " + licenses.one_line(people.name(item["publisher"])),
                         "", ""))
        line = licenses.copyright_line(item.get("copyright"))
        if line:
            runs.append((", " + line.rstrip("."), "", ""))
        if licenses.one_line(item.get("license")):
            found = licenses.known(item.get("license"))
            runs += [(", dedicated to the public domain under " if found and found[2]
                      else ", used under ", "", ""),
                     (licenses.short_name(item["license"]), "license",
                      found[1] if found else "")]
        for earlier in item.get("based_on") or []:
            runs += one(earlier, "; itself adapted from " if relation(earlier) == "adaptation"
                        else "; itself based on ")
        return runs

    runs = one(entry, "Adapted from " if relation(entry) == "adaptation" else "Based on ")
    runs.append((".", "", ""))
    changes = licenses.one_line(entry.get("changes"))
    if changes:
        runs.append((" " + changes + ("" if changes[-1:] in ".!?" else "."), "", ""))
    return runs


def credit_sentence(entry):
    """The credit as plain text (credit_parts)."""
    return "".join(text for text, _, _ in credit_parts(entry))


def shares_alike(license_id):
    """Whether a Creative Commons license asks an adaptation to carry it,
    or a compatible one (ShareAlike)."""
    found = licenses.CC.match(str(license_id or "").strip())
    return bool(found) and found.group(1).upper().endswith("-SA")


def no_derivatives(license_id):
    """Whether a Creative Commons license allows no adaptation to be
    shared (NoDerivatives)."""
    found = licenses.CC.match(str(license_id or "").strip())
    return bool(found) and "-ND" in found.group(1).upper()


def license_problems(project):
    """Warnings for the book's license beside its originals': each
    ShareAlike original whose license differs from the book's, which the
    license asks an adaptation to carry, or a compatible one; and each
    NoDerivatives original, whose license doesn't allow sharing an
    adaptation. A reading of the licenses, not legal advice."""
    out = []
    mine = licenses.one_line(project.get("license"))
    for entry in project.get("based_on") or []:
        if not isinstance(entry, dict):
            continue
        theirs = licenses.one_line(entry.get("license"))
        title = licenses.one_line(entry.get("title"))
        if no_derivatives(theirs):
            out.append(f"based_on: {title} is under {theirs}, which doesn't allow an "
                       "adaptation of it to be shared")
        elif shares_alike(theirs) and theirs.upper() != mine.upper():
            out.append(f"based_on: {title} is under {theirs}, which asks an adaptation to "
                       f"carry the same license or a compatible one, and this book's is "
                       f"{mine or 'unset'}")
    return out

#!/usr/bin/env python3
"""
build-epub.py -- assemble a book's pages into one EPUB3.

    build-epub.py                  # build every epub3 target in conversion.yaml
    build-epub.py --target epub    # build one of them
    build-epub.py --if-declared    # build them, and be silent if there are none

Reads the filtered intermediates convert.py writes (<page>.filtered.json)
rather than the HTML pages. Pandoc's HTML reader keeps a cell's scope
attribute but not the element, so a row header read back from a page
would arrive as <td scope="row">; the intermediate still has everything
the filter did. It never runs the filter itself: the filter is per-page
by design, and running it over the assembled book would match no sidecar
declaration.

The book's structure comes from project.contents, the same tree the
cartridge organization is built from, or from the packager's filename
guess when there is none. A group -- a chapter, a unit, whatever the
author calls it -- becomes a heading, a page a heading at its depth, and the page's own headings continue below it, so
the table of contents shows ranks -- chapter, section -- at the same
depth whatever file each came from.

The package document's accessibility claims are computed from what this
run found rather than declared once and left to go stale: the EPUB says
its images have alternative text only when they all do, and none of it is
text the run asks a person about (image-alt-missing.csv).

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

import argparse
import collections
from html import escape as html_escape, unescape as html_unescape
import json
import os
import posixpath
import re
import shutil
import zipfile
import subprocess
import sys
import xml.parsers.expat
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))

try:
    import alttext
    import downsample
    import notes as notes_lib
    import oerconfig
except ImportError:
    sys.exit("Cannot find the configuration library. It should be in a "
             "lib/ directory beside bin/.")
import bags  # noqa: E402
from bookcontents import (number_tree, is_generated, generated_kinds, leave_out,  # noqa: E402
                          PAGE_TYPES)
import colophon  # noqa: E402
import coverpage  # noqa: E402
import editions  # noqa: E402
import headercells  # noqa: E402
import highlighting  # noqa: E402
import htmlparse  # noqa: E402
import languages  # noqa: E402
import pagefooter  # noqa: E402
import pandocversion  # noqa: E402
import pandocrun
import education  # noqa: E402
import identifiers  # noqa: E402
import licenses  # noqa: E402
import lineage  # noqa: E402
import pagebreaks  # noqa: E402
import people  # noqa: E402
import players  # noqa: E402
import projectpaths  # noqa: E402
import sidecars  # noqa: E402
import texreads  # noqa: E402
import tiversion  # noqa: E402
from bookassembly import (  # noqa: E402
    INTERMEDIATE, api_problem, page_id, load_page, inlines, header, Assembly, meta_text,
    load_documents, targets_of, plan_book, wants_title_page, formula_texts,
    cut_edition,
    # not used here, but the EPUB tests reach them through this module
    count_images, page_title, prefix_ids, shift_headers,  # noqa: F401
)

PAGE_CSS = os.path.join(HERE, "page.css")

# --------------------------------------------------------------------------
# metadata
# --------------------------------------------------------------------------

def meta_string(text):
    return {"t": "MetaString", "c": str(text)}


def meta_list(items):
    return {"t": "MetaList", "c": [meta_string(i) for i in items]}


# What Pandoc's title page says before a creator's name, by role: its
# template has the role only as a class (<p class="adp">).
CREATOR_LABELS = {"adp": "Adapted by", "edt": "Edited by"}


def creators(project):
    """The book's people as Pandoc's EPUB writer takes them: (creators,
    contributors), each a list of mappings with text, role, and file-as
    where there is one. The authors, the adapters, and the editors are
    creators, in that order, as MARC's aut, adp, and edt; contributors
    are contributors, each in its own role, then each funder, as fnd
    (lib/people.py), and then, for a new work based on another
    (project.based_on), the original's authors and editors as its
    antecedents, ant (lib/lineage.py). An adapter and an editor carry a label, which Pandoc's
    title page shows before the name (chapter_template) and the package
    document leaves out."""
    def entry(person, role):
        fields = {"text": meta_string(people.name(person)), "role": meta_string(role)}
        filed = people.file_as(person)
        if filed:
            fields["file-as"] = meta_string(filed)
        if role in CREATOR_LABELS:
            fields["label"] = meta_string(CREATOR_LABELS[role])
        return {"t": "MetaMap", "c": fields}
    made = [entry(person, role) for key, role in (("authors", "aut"), ("adapters", "adp"),
                                                  ("editors", "edt"))
            for person in project.get(key) or [] if people.name(person)]
    others = [entry(person, people.relator(person.get("role")))
              for person in project.get("contributors") or []
              if isinstance(person, dict) and people.name(person) and people.relator(
                  person.get("role"))]
    others += [entry(funding["funder"], "fnd") for funding in project.get("funding") or []
               if isinstance(funding, dict) and people.name(funding.get("funder"))]
    others += [entry(person, "ant") for person in lineage.ancestors(project)]
    return made, others


def accessibility_claims(found):
    """What the package document may say about this build.

    Pandoc's own defaults assert textual access, sufficient on its own,
    with alternative text present -- for every EPUB it writes. A catalog
    acts on those words, so each is made only when this run can stand
    behind it.
    """
    modes = ["textual"]
    if found["images"]:
        modes.append("visual")
    played = found.get("players") or {}
    videos, sounds = played.get("video", 0), played.get("audio", 0)
    if videos and not found["images"]:
        modes.append("visual")
    if videos or sounds:
        modes.append("auditory")
    # An alt text that's a file's name, or the word "image", isn't an
    # alternative (WCAG's failure F30), and whether one the run asks about
    # is, only a person can say.
    alt_complete = not found["without_alt"] and not found.get("doubted_alt")
    # accessModeSufficient lists sets, one entry each. "textual" alone says
    # a reader who cannot see the page misses nothing, which is true only
    # when every image has been described (or marked decorative), and isn't
    # of a video or a sound, whose description isn't what it says.
    sufficient = ["textual"] if alt_complete else ["textual,visual"]
    if videos or sounds:
        sufficient = [",".join(modes)]
    features = ["structuralNavigation", "tableOfContents", "readingOrder"]
    if found["images"] and alt_complete:
        features.append("alternativeText")
    if found["math"]:
        features.append("MathML")
    if videos and played["captioned"] == videos + sounds:
        features.append("closedCaptions")
    if found.get("pages_listed"):
        features.append("pageNavigation")
    if found.get("page_marks"):
        features.append("pageBreakMarkers")
    return {
        "accessModes": modes,
        "accessModeSufficient": sufficient,
        "accessibilityFeatures": features,
        # Nothing here can tell whether a video flashes or a sound startles.
        "accessibilityHazards": ["unknown" if videos or sounds else "none"],
    }


def derived_summary(found):
    parts = ["Headings and a table of contents for navigation; data tables "
             "carry captions and header cells."]
    if found["images"]:
        parts.append(alttext.counted(
            found["images"], found["without_alt"], found.get("doubted_alt"))
            or f"All {found['images']} images have alternative text or are marked decorative.")
    played = found.get("players") or {}
    counted = [f"{played[kind]} {words[played[kind] != 1]}" for kind, words in (
        ("video", ("video", "videos")), ("audio", ("sound recording", "sound recordings")))
        if played.get(kind)]
    if counted:
        parts.append(f"It plays {' and '.join(counted)}, {played['captioned'] or 'none'} "
                     "with captions.")
    if found["math"]:
        parts.append("Equations are MathML.")
    return " ".join(parts)


def book_metadata(project, resolved, found, paths, edition=None):
    # The book's own identifier rather than a fresh UUID per build, so a
    # reading system recognizes a rebuilt edition as the same book; an
    # edition of other pages has its own, which project, the edition's
    # view of the book (editions.view), carries, as it does its ISBNs and
    # DOI.
    identifier = project["identifier"]
    meta = {
        "title": meta_string(project["title"]),
        "lang": meta_string(project["language"]),
        "identifier": meta_string(identifier),
    }
    subtitle = str(project.get("subtitle") or "").strip()
    if subtitle:
        # A second title, typed subtitle, after the main one.
        meta["title"] = {"t": "MetaList", "c": [
            {"t": "MetaMap", "c": {"type": meta_string("main"),
                                   "text": meta_string(project["title"])}},
            {"t": "MetaMap", "c": {"type": meta_string("subtitle"),
                                   "text": meta_string(subtitle)}}]}
    # The book's other identifiers after its own, which stays the
    # package's unique one: its DOI and the EPUB's ISBN, typed by their
    # ONIX codes (Pandoc's schemeToOnix: DOI 06, ISBN-13 15).
    isbn = (project.get("isbn") or {}).get("epub")
    others = [(scheme, value) for scheme, value in (
        ("DOI", project.get("doi")), ("ISBN-13", isbn))
        if str(value or "").strip()]
    # An ISBN as the URN of its 13 digits, as a PDF has it: EPUB 3.3 asks for
    # an address or a URN, and Calibre takes bare digits for no ISBN. The
    # setting's hyphens are for a reader (the colophon).
    others = [(scheme, "urn:isbn:" + identifiers.isbn(value) if scheme == "ISBN-13" else value)
              for scheme, value in others]
    if others:
        meta["identifier"] = {"t": "MetaList", "c": [meta_string(identifier)] + [
            {"t": "MetaMap", "c": {"scheme": meta_string(scheme), "text": meta_string(value)}}
            for scheme, value in others]}
    series = project.get("series") or {}
    if str(series.get("name") or "").strip():
        meta["belongs-to-collection"] = meta_string(series["name"])
        if str(series.get("position") or "").strip():
            meta["group-position"] = meta_string(series["position"])
    keywords = [str(k).strip() for k in project.get("keywords") or [] if str(k).strip()]
    # Each keyword a subject, and then each subject the book is classed
    # under, its scheme the authority and its code the term, as Pandoc's
    # writer takes a subject's mapping (lib/education.py).
    subjects = [meta_string(k) for k in keywords]
    for entry in (project.get("education") or {}).get("subjects") or []:
        name, code, scheme = education.subject_parts(entry)
        if not name:
            continue
        fields = {"text": meta_string(name)}
        if scheme:
            fields["authority"] = meta_string(scheme)
        if code:
            fields["term"] = meta_string(code)
        subjects.append({"t": "MetaMap", "c": fields} if len(fields) > 1 else fields["text"])
    if subjects:
        meta["subject"] = {"t": "MetaList", "c": subjects}
    # The copyright line and the license, by name and deed, as one
    # statement of the book's rights (lib/licenses.py), and the credit to
    # each work it's adapted from or based on (lib/lineage.py).
    rights = licenses.statement(project.get("copyright"), project.get("license"),
                                project.get("published"), noted=licenses.exceptions(
                                    project.get("licenses"), project.get("license")))
    rights = " ".join([rights] * bool(rights) + [
        lineage.credit_sentence(entry) for entry in project.get("based_on") or []
        if isinstance(entry, dict) and licenses.one_line(entry.get("title"))])
    if rights:
        meta["rights"] = meta_string(rights)
    # The release's date as the book's date, which Pandoc's writer gives
    # as dc:date and shows on its title page; without one, its dc:date is
    # the build's moment, as before.
    if project.get("published"):
        meta["date"] = meta_string(str(project["published"]))
        meta["oer-date-label"] = meta_string("Published")
    # The place and the time the book is about as its one coverage, a
    # semicolon apart: Pandoc's writer takes one string, and writes a
    # list as an empty element (measured with 3.14).
    coverage = "; ".join(t for t in (str((project.get("coverage") or {}).get(k) or "").strip()
                                     for k in ("place", "time")) if t)
    if coverage:
        meta["coverage"] = meta_string(coverage)
    if people.name(project.get("publisher")):
        meta["publisher"] = meta_string(people.name(project["publisher"]))
    if project.get("description"):
        meta["description"] = meta_string(project["description"])
    made, others = creators(project)
    if made:
        meta["creator"] = {"t": "MetaList", "c": made}
    if others:
        meta["contributor"] = {"t": "MetaList", "c": others}
    for key, value in accessibility_claims(found).items():
        meta[key] = meta_list(value)
    summary = str(resolved["epub.accessibility_summary"] or "").strip()
    meta["accessibilitySummary"] = meta_string(summary or
                                               derived_summary(found))
    return meta


# --------------------------------------------------------------------------
# running Pandoc
# --------------------------------------------------------------------------

def pandoc_default(argument):
    return subprocess.run([*pandocrun.PANDOC, argument], capture_output=True,
                          text=True, check=True).stdout


def chapter_template(work):
    """Pandoc's epub3 template with each chapter titled by its heading.

    The writer fills $pagetitle$ with the chapter file's name, so every
    chapter's <title> reads "ch002.xhtml" -- a WCAG 2.4.2 failure that
    Ace reports. The chapter's own title variable holds its heading.
    """
    template = pandoc_default("-Depub3")
    # The chapter <title> is left as the writer fills it -- the file name
    # -- and rewritten from the chapter's heading once the archive
    # exists (retitle_chapters). $title$ here would render a heading's
    # <em> or <sup> inside <title>, which XHTML forbids, and the writer
    # offers no plain-text form of a chapter's heading.
    # The cover is an SVG holding the image, with no text alternative at
    # all: a screen reader meets the book with a silent page. Give the
    # SVG a name, and a title element for readers that look there.
    svg = re.search(r'<svg [^>]*viewBox="0 0 \$cover-image-width\$ '
                    r'\$cover-image-height\$"[^>]*>', template)
    if svg:
        opened = svg.group(0)
        template = template.replace(
            opened,
            opened[:-1] + ' role="img" aria-label="$cover-alt$">'
            "\n<title>$cover-alt$</title>", 1)
    else:
        print("WARNING: Pandoc's epub3 template has changed its cover "
              "page; the cover will have no accessible name.",
              file=sys.stderr)
    # The footer setting, the last thing in every content document but the
    # cover and the navigation document, as a page's is (pagefooter); the
    # writer fills the template for each, the title page among them.
    if "</body>" in template:
        template = template.replace(
            "</body>", "$if(oer-footer)$$if(coverpage)$$elseif(navpage)$$else$\n"
            "$oer-footer$\n$endif$$endif$\n</body>", 1)
    else:
        print("WARNING: Pandoc's epub3 template has no </body>; the footer "
              "setting isn't on the EPUB's pages.", file=sys.stderr)
    # Pandoc's title page, where it's kept: a creator's label before the
    # name (creators), the release's date as published, and no rights
    # where a verso contents places says them (oer-verso), so that the
    # license is said once.
    missing = False
    for line, labeled in (
            ('<p class="$creator.role$">$creator.text$</p>',
             '<p class="$creator.role$">$if(creator.label)$$creator.label$ $endif$'
             '$creator.text$</p>'),
            ('<p class="date">$date$</p>',
             '<p class="date">$if(oer-date-label)$$oer-date-label$ $endif$$date$</p>'),
            ('$if(rights)$\n  <div class="rights">$rights$</div>\n$endif$',
             '$if(oer-verso)$$elseif(rights)$\n  <div class="rights">$rights$</div>\n$endif$')):
        if line in template:
            template = template.replace(line, labeled, 1)
        else:
            missing = True
    if missing:
        print("WARNING: Pandoc's epub3 template has changed its title page, so the EPUB's "
              "may lack the labels before adapters, editors, and the date, or say the rights "
              "a verso says too.", file=sys.stderr)
    path = os.path.join(work, "epub3.template")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(template)
    return path


NOTE = re.compile(r'(<aside epub:type="footnote"[^>]*\bid="fn(\d+)"[^>]*>)'
                  r'(.*?)(</aside>)', re.S)


def number_notes(text):
    """A number at the start of each footnote and a return link at its
    end, as Pandoc's HTML writer gives them.

    The EPUB writer writes each note as an aside with epub:type
    "footnote" and nothing else: a reading system that pops notes up on
    tap needs no number, and one that lists them at the end of the
    section leaves the reader with anonymous paragraphs. Numbers restart
    per chapter file, as the references do.
    """
    count = 0

    def fix(match):
        nonlocal count
        opening, number, body, closing = match.groups()
        if 'class="footnote-number"' in body:
            return match.group(0)
        count += 1
        body = re.sub(r"<p\b([^>]*)>",
                      r'<p\1><span class="footnote-number">%s.</span> ' % number,
                      body, count=1)
        back = (' <a href="#fnref%s" class="footnote-back" '
                'role="doc-backlink" aria-label="Back to reference %s">'
                '\u21a9\ufe0e</a>' % (number, number))
        last = body.rfind("</p>")
        body = body[:last] + back + body[last:] if last >= 0 else body + back
        return opening + body + closing

    return NOTE.sub(fix, text), count


SUBTITLE_HEADING = re.compile(r'<h1 class="subtitle">(.*?)</h1>', re.S)
# A heading, and where one opens and closes (htmlparse.opened_matches).
HEADING = re.compile(r"<h[1-6]\b[^>]*>(.*?)</h[1-6]>", re.S)
HEADING_OPENING, HEADING_CLOSE = re.compile(r"<h[1-6]\b"), re.compile(r"</h[1-6]>")


def retitle_chapters(path, texts=None):
    """Give each chapter file a <title> that is its heading's text, its
    footnotes their numbers, and each empty header cell of its tables a
    data cell's element (lib/headercells.py).

    Pandoc titles every chapter file by its file name ("ch002.xhtml"), a
    WCAG 2.4.2 failure on every page and what Ace reports first. The
    archive is rewritten in place, mimetype first and stored as the
    container rules require. texts: a heading formula's TeX to its text,
    from the pages (title-formulas.lua). Each pattern that reads to a
    closing reads only to the last (htmlparse.to_last), and a heading
    each opening's ">" once (htmlparse.opened_matches): a stranger's run
    of openings with none after cost the square of the run.
    """
    title = re.compile(r"<title>.*?</title>", re.S)
    tex = re.compile(r'<annotation encoding="application/x-tex">(.*?)</annotation>', re.S)
    texts = texts or {}

    def formula(match):
        # A formula as its text, a/b, which the pages noted by the TeX its
        # MathML keeps as an annotation, as it was written, its spaces and
        # all, escaped; where its MathML's text alone was the formula's
        # letters run together ("ab"). A formula they didn't note is its
        # MathML still, made plain below.
        found = tex.search(match.group(0), 0,
                           htmlparse.to_last(match.group(0), "</annotation>"))
        key = html_unescape(found.group(1)) if found else None
        if key in texts:
            return html_escape(texts[key], quote=False)
        return match.group(0)
    tmp = path + ".tmp"
    retitled = 0
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename.endswith(".xhtml") and "/text/" in info.filename:
                text = data.decode("utf-8")
                # The title page's subtitle, which the template's loop over
                # the titles makes a second h1, is the paragraph Pandoc's
                # own subtitle variable makes it (book_metadata).
                cut = htmlparse.to_last(text, "</h1>")
                text = SUBTITLE_HEADING.sub(r'<p class="subtitle">\1</p>', text[:cut]) \
                    + text[cut:]
                found = next(iter(htmlparse.opened_matches(HEADING, text, HEADING_CLOSE,
                                                           HEADING_OPENING)), None)
                if found:
                    # A formula's TeX, kept in its MathML as an annotation,
                    # is no part of the title's text; and the title is put in
                    # as it is, not as a pattern's template, where a
                    # backslash in it (\pmb) was an escape.
                    words = found.group(1)
                    cut = htmlparse.to_last(words, "</math>")
                    words = re.sub(r"<math\b.*?</math>", formula, words[:cut],
                                   flags=re.S) + words[cut:]
                    cut = htmlparse.to_last(words, "</annotation>")
                    words = re.sub(r"<annotation\b.*?</annotation>", "", words[:cut],
                                   flags=re.S) + words[cut:]
                    cut = words.rfind(">") + 1
                    plain = " ".join((re.sub(r"<[^>]+>", "", words[:cut])
                                      + words[cut:]).split())
                    if plain:
                        text = title.sub(lambda m: "<title>" + plain + "</title>",
                                         text, count=1)
                        retitled += 1
                text, _ = number_notes(text)
                text, _ = headercells.empty_as_data(text, marked=True)
                data = text.encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)
    return retitled


ID = re.compile(r'\sid="([^"]+)"')
FRAGMENT_LINK = re.compile(r'(<a\b[^>]*?\shref=")#([^"]+)(")')
LINK_OPENING = re.compile(r"<a\b")
# An XML file's start tags, and what has to be passed over to find them:
# a comment, a CDATA section, a processing instruction, or a DOCTYPE with
# its internal subset, any of which can hold text that looks like a tag.
# Text between tags holds no "<", which XML escapes there, and neither does
# a name or an attribute's value, so a tag is read no further than the next
# "<": read to the next ">" instead, each "<a" that nothing closes cost the
# rest of the file, the square of a run of them, and a picture of 300 KB
# held a build for minutes (measured, 2026-12-18).
SVG_TAG = re.compile(
    rb"""<[A-Za-z_][^\s/<>]*(?:\s+[^\s=/<>]+\s*=\s*(?:"[^"<]*"|'[^'<]*'))*\s*/?>""")
SVG_ATTRIBUTE = re.compile(rb"""\s([^\s=/>]+)\s*=\s*(["'])(.*?)\2""", re.S)
SVG_STYLE_OPENING = re.compile(rb"<(?:[\w.-]+:)?style\b[^<>]*>")
SVG_STYLE_CLOSING = re.compile(rb"</(?:[\w.-]+:)?style\s*>")
SVG_SUBSET_OR_END = re.compile(rb"[\[>]")


def svg_start_tags(data):
    """(where it starts, its bytes) for each start tag of an XML file's
    bytes, in order, read once: what can hold text that looks like a tag
    (SVG_TAG's comment) is passed over, each found by its opening and the
    first end after it, and where one has no end the rest of the file is
    inside it and holds no tag."""
    at = 0
    while True:
        at = data.find(b"<", at)
        if at < 0:
            return
        end = None
        for opening, closing in ((b"<!--", b"-->"), (b"<![CDATA[", b"]]>"), (b"<?", b"?>")):
            if data.startswith(opening, at):
                end = data.find(closing, at + len(opening))
                if end < 0:
                    return
                end += len(closing)
                break
        if end is None and data.startswith(b"<!DOCTYPE", at):
            # To its ">", an internal subset in brackets passed over whole.
            # The nearer of "[" and ">" is found in one search: each looked
            # for alone from the same place, a ">" far past many bracketed
            # groups was searched for again at each group, the square of
            # them (800,000 of "[]", 7 s; 0.2 s now; measured, 2026-12-20).
            end = at + len(b"<!DOCTYPE")
            while True:
                found = SVG_SUBSET_OR_END.search(data, end)
                if found is None:
                    return
                if found.group() == b">":
                    end = found.end()
                    break
                end = data.find(b"]", found.end())
                if end < 0:
                    return
                end += 1
        if end is None:
            tag = SVG_TAG.match(data, at)
            if tag is None:
                at += 1
                continue
            yield at, tag.group()
            end = tag.end()
        at = end


SVG_NAME_RUN = re.compile(rb"[\w-]*")
SVG_WIDER_NAME_RUN = re.compile(rb"[\w\x80-\xff-]*")


def svg_ids_named(styles, ids):
    """Those of ids, bytes, that styles, a style sheet's bytes, names as
    CSS reads a "#": the run of name characters after it is an id's whole
    name. Read at each "#" once, with a look in a set, so in the style
    sheet's length. An id of letters, digits, underscores, and hyphens is
    named by that run of them, whatever comes after, as it always was; one
    with a character past ASCII in it, by the run of those and such
    characters, which CSS takes for a name's too.

    An id holding any other character (a dot, a colon, a space) is never
    named: CSS reads "#a.b" as the id a and a class, and writes such an id
    only with an escape, which isn't read here. Until 2026-12-20 such an
    id was looked for as it's spelled, by each length an id beginning with
    the run has, and a picture whose ids were a., a.., a..., and so on,
    with a style sheet of "#a", cost the "#"s times those lengths (a
    thousand lengths and 130,000 "#a", 1.4 MB, 32 s; 0.09 s now; measured,
    2026-12-20); and it was left repeated where a style sheet spelled it
    out, which styled nothing."""
    plain = {ident for ident in ids if SVG_NAME_RUN.fullmatch(ident)}
    # others: the rest, of which only one of name characters and
    # characters past ASCII can be the run after a "#".
    others = set(ids) - plain
    named, at = set(), styles.find(b"#")
    while at >= 0:
        run = SVG_NAME_RUN.match(styles, at + 1).group()
        if run in plain:
            named.add(run)
        if others:
            run = SVG_WIDER_NAME_RUN.match(styles, at + 1).group()
            if run in others:
                named.add(run)
        at = styles.find(b"#", at + 1)
    return named


def svg_stylesheets(data):
    """The text of each <style> element of an XML file's bytes, joined,
    read once: an opening with no end after it ends the reading, since no
    later one has an end either."""
    found, at = [], 0
    while True:
        opening = SVG_STYLE_OPENING.search(data, at)
        closing = SVG_STYLE_CLOSING.search(data, opening.end()) if opening else None
        if closing is None:
            return b"".join(found)
        found.append(data[opening.end():closing.start()])
        at = closing.end()


def svg_unique_ids(data):
    """An SVG file's bytes with each id an element repeats renamed:
    (the bytes, or None when nothing is renamed; how many were renamed;
    the repeated ids its stylesheet names, which are left). An id is a
    start tag's id attribute, never words in a comment or in text that
    look like one. The first element keeps its id, so whatever refers to
    it, a reference finding the first element with an id, finds the same
    element; each repeat gets a number after it that no id of the file
    has. A stylesheet's #id styles every element with the id, so an id
    one names is left repeated."""
    found = []
    for start, tag in svg_start_tags(data):
        for a in SVG_ATTRIBUTE.finditer(tag):
            if a.group(1) == b"id":
                found.append((start + a.start(3), start + a.end(3), a.group(3)))
    ids = [ident for _, _, ident in found]
    counted = collections.Counter(ids)
    repeated = {ident for ident in ids if counted[ident] > 1}
    if not repeated:
        return None, 0, []
    left = svg_ids_named(svg_stylesheets(data), repeated)
    styled = sorted(left)
    # numbered: the number an id's last repeat got, where the next one's
    # search goes on from, since every number up to it is taken; begun at
    # 2 each time, an id a picture gives sixty thousand elements cost the
    # square of that (more than two minutes for 660 KB; measured,
    # 2026-12-18).
    taken, seen, pieces, last, renamed, numbered = set(ids), set(), [], 0, 0, {}
    for start, end, ident in found:
        if ident not in seen or ident in left:
            seen.add(ident)
            continue
        number = numbered.get(ident, 1) + 1
        while ident + b"-%d" % number in taken:
            number += 1
        numbered[ident] = number
        new = ident + b"-%d" % number
        taken.add(new)
        pieces += [data[last:start], new]
        last = end
        renamed += 1
    styled = [s.decode("utf-8", "replace") for s in styled]
    if not renamed:
        return None, 0, styled
    return b"".join(pieces) + data[last:], renamed, styled


def unique_svg_ids(path):
    """Each SVG picture in the EPUB that holds an id more than once given
    its repeats renamed (svg_unique_ids), which epubcheck requires of a
    picture in an EPUB (RSC-005): (the pictures changed, the ids renamed,
    {picture: ids left because its stylesheet names them}).

    An exporter can repeat one: a Desmos graph gives each expression's
    group of shapes the same id, Algebra 1's Algebra-1_09_12_06_01.svg
    sketch-99cb8af3 three times, which nothing refers to. The picture
    looks as it did."""
    tmp = path + ".tmp"
    changed, renamed, left = {}, 0, {}
    with zipfile.ZipFile(path) as zin:
        for info in zin.infolist():
            if not info.filename.lower().endswith(".svg"):
                continue
            result, count, styled = svg_unique_ids(bags.read_member(zin, info.filename))
            if result is not None:
                changed[info.filename] = result
                renamed += count
            if styled:
                left[info.filename] = styled
    if not changed:
        return 0, 0, left
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            zout.writestr(info, changed.get(info.filename, data))
    os.replace(tmp, path)
    return len(changed), renamed, left


def link_across_chapters(path):
    """A link to an id in another chapter file, given that file's name,
    and the navigation document's mathml property when its entries hold
    a formula. Returns the number of links fixed.

    Pandoc's writer splits the book into chapter files and gives a link
    the file its target is in, but finds only the ids of a Div, a Header,
    a Table, a Span, a Link, an Image, and raw HTML (getBlockIdent and
    getInlineIdent, Text/Pandoc/Chunks.hs, 3.12): a link to a figure's id
    in another chapter kept its bare #fragment, which epubcheck reports
    as RSC-012 (13 on OpenIntro Statistics, whose chapters cite each
    other's figures). And a heading with a formula puts the formula in the
    navigation document too, whose manifest item then lacks the mathml
    property (OPF-014)."""
    tmp = path + ".tmp"
    where, files = {}, {}
    with zipfile.ZipFile(path) as zin:
        for info in zin.infolist():
            if info.filename.endswith(".xhtml"):
                text = bags.read_member(zin, info.filename).decode("utf-8")
                files[info.filename] = text
                for ident in set(ID.findall(text)):
                    # An id in two files (each chapter's fn1) names neither.
                    where[ident] = None if ident in where else info.filename
    fixed = 0
    changed = {}
    for name, text in files.items():

        def fix(m):
            nonlocal fixed
            target = where.get(m.group(2))
            if not target or target == name:
                return m.group(0)
            fixed += 1
            relative = os.path.relpath(target, os.path.dirname(name)).replace(os.sep, "/")
            return m.group(1) + relative + "#" + m.group(2) + m.group(3)
        # Each link read to its ">" once (htmlparse.opened_matches), not
        # from each <a of a stranger's run to the run's end.
        new = htmlparse.opened_sub(FRAGMENT_LINK, fix, text, None, LINK_OPENING)
        if new != text:
            changed[name] = new
    nav_math = any(name.endswith("nav.xhtml") and "<math" in text for name, text in files.items())
    if not changed and not nav_math:
        return 0
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename in changed:
                data = changed[info.filename].encode("utf-8")
            elif nav_math and info.filename.endswith(".opf"):
                data = re.sub(r'(<item\b[^>]*\bproperties=")nav(")', r"\1nav mathml\2",
                              data.decode("utf-8")).encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)
    return fixed


# A heading's formula in the book's contents: the writer copies a
# heading's inlines into the navigation document, a formula as its MathML
# with its TeX as an annotation, and its text into toc.ncx, a formula as
# its TeX. Reading systems show the contents as text, and Thorium, Calibre,
# and SumatraPDF showed the TeX in both (Rob, 2026-11-12), so each formula
# the pages noted (title-formulas.lua) is its text there, as a PDF's
# bookmark has it: x² + y² = r².
NAV_MATH = re.compile(r"<math\b.*?</math>", re.S)
NAV_TEX = re.compile(r'<annotation encoding="application/x-tex">(.*?)</annotation>', re.S)
NCX_LABEL = re.compile(r"(<navLabel>\s*<text>)(.*?)(</text>)", re.S)


def contents_formulas_as_text(path, texts):
    """The navigation document's and toc.ncx's formulas as their text,
    where texts (a heading formula's TeX to its text) has it; a formula it
    hasn't is left as it was. Returns how many were made text."""
    if not texts:
        return 0
    made = 0

    def nav_formula(match):
        nonlocal made
        found = NAV_TEX.search(match.group(0), 0,
                               htmlparse.to_last(match.group(0), "</annotation>"))
        key = html_unescape(found.group(1)) if found else None
        if key not in texts:
            return match.group(0)
        made += 1
        return html_escape(texts[key], quote=False)

    # The longest TeX first, so that a formula holding another's TeX is
    # replaced whole.
    keys = sorted(texts, key=len, reverse=True)

    def ncx_label(match):
        nonlocal made
        label = html_unescape(match.group(2))
        for key in keys:
            if key and key in label:
                made += label.count(key)
                label = label.replace(key, texts[key])
        return match.group(1) + html_escape(label, quote=False) + match.group(3)

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        found = {n: bags.read_member(archive, n).decode("utf-8") for n in names
                 if n.endswith(("nav.xhtml", "toc.ncx"))}
    changed = {}
    for name, text in found.items():
        cut = htmlparse.to_last(text, "</math>")
        new = NAV_MATH.sub(nav_formula, text[:cut]) + text[cut:] if name.endswith("nav.xhtml") \
            else NCX_LABEL.sub(ncx_label, text)
        if new != text:
            changed[name] = new
    if not changed:
        return 0
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename in changed:
                data = changed[info.filename].encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)
    return made


# The empty span target-blocks.lua puts between two notes in a row in a
# heading, which page.css draws a comma in after a note's mark: the
# writer copies the heading's words, notes left out, into the navigation
# document, the span with them, and epubcheck refuses an empty span there
# ("Spans within nav elements must contain text", RSC-005).
NAV_COMMA = re.compile(r'<span class="note-comma"\s*(?:/>|></span>)')
# A picture in a heading, which the writer copies too, under the address
# it has from a chapter's file and not from the navigation document's.
NAV_PICTURE = re.compile(r"""<img\b(?:[^<>"']|"[^"]*"|'[^']*')*>""")
ALT = re.compile(r'\salt="([^"]*)"')


def nav_plain(path):
    """The navigation document without the comma's spans (NAV_COMMA) and
    with each picture's description in its place (NAV_PICTURE), where it
    has any. Returns how many of either there were."""
    with zipfile.ZipFile(path) as archive:
        nav_name = next((n for n in archive.namelist() if n.endswith("nav.xhtml")), None)
        nav = bags.read_member(archive, nav_name).decode("utf-8") if nav_name else ""

    def described(match):
        alt = ALT.search(match.group(0))
        return alt.group(1) if alt else ""
    new_nav, taken = NAV_COMMA.subn("", nav)
    new_nav, pictures = NAV_PICTURE.subn(described, new_nav)
    taken += pictures
    if not taken:
        return 0
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename == nav_name:
                data = new_nav.encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)
    return taken


# A page's division, as the body of its chapter file says it (epub:type),
# from its top-level entry's role in contents; and what a page is (its type
# in contents, or its heading's), with the DPUB-ARIA role, which Ace
# expects beside it (bookcontents.PAGE_TYPES). Only those types, unprefixed
# and naming a whole section, are taken from a heading: an EPUB source's
# headings also carry values like title or z3998:roman, which name the
# heading, and a prefix the package would have to declare.
MATTER = {"front": "frontmatter", "main": "bodymatter", "appendix": "backmatter",
          "back": "backmatter"}
# The pages the landmarks name besides the start of the body and the
# contents, as EPUB's landmarks vocabulary has them.
LANDMARK_TYPES = ("titlepage", "bibliography", "glossary", "index")


def section_type(value):
    """The first of a heading's epub:type values that names a section."""
    return next((v for v in str(value or "").split() if v in PAGE_TYPES), "")


class EpubAssembly(Assembly):
    """The book for the EPUB: as any assembly, and recording where each
    entry of contents starts, with the role contents gives it (its own,
    or its group's) and its type, and what each page's heading says it
    is."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.marks = []           # (index in blocks, depth, role, type, kind of entry)
        self.page_types = {}      # a page's heading id -> the epub:type its heading gave
        self.page_ids = set()     # every page's heading id
        self.contents_id = None   # the generated contents page's heading id
        self.formula_texts = {}   # a heading formula's TeX -> its text, every page's

    def before_entry(self, entry, depth):
        kind = "contents" if is_generated(entry) == "toc" else entry[0]
        self.marks.append((len(self.blocks), depth, getattr(entry, "role", None),
                           getattr(entry, "type", None), kind))

    def mark_notes(self):
        """The Notes chapter, added after contents is placed: back matter."""
        self.marks.append((len(self.blocks), 1, "back", None, "notes"))

    def add_generated(self, entry, depth):
        start = len(self.blocks)
        super().add_generated(entry, depth)
        if entry.generate == "toc" and len(self.blocks) > start:
            self.contents_id = self.blocks[start]["c"][1][0]

    def add_page(self, stem, title_override, depth, heading=True, number=None):
        start = len(self.blocks)
        super().add_page(stem, title_override, depth, heading=heading, number=number)
        self.page_ids.add(page_id(stem))
        doc = load_page(self.base, stem)
        self.formula_texts.update(formula_texts(doc.get("meta", {})))
        kind = section_type(meta_text(doc.get("meta", {}), "page-type"))
        first = self.blocks[start] if len(self.blocks) > start else None
        if not kind and heading and first and first.get("t") == "Header":
            kind = section_type(dict(first["c"][1][2]).get("epub:type"))
        if kind:
            self.page_types[page_id(stem)] = kind

    def add_single_page(self, stem, title_override):
        # A book of one page: its headings' formulas noted too, which its
        # chapter files' titles and the contents take (they had none).
        super().add_single_page(stem, title_override)
        self.formula_texts.update(formula_texts(load_page(self.base, stem).get("meta", {})))

    def divisions(self):
        """heading id -> (body epub:type, the section's epub:type or "")
        for each heading after the first entry starts.

        The division is the top-level entry's, as numbering and the PDF
        read it: its role, or with none the division the type contents
        gives it implies (a book-level glossary is back matter), the
        contents page's the entry's before it, and otherwise the main
        matter; a type from a heading marks the section and no more. Everything
        inside it is in that division whatever it is: a chapter's Key
        Terms page, a glossary, is in the chapter's. An entry's type is
        what contents says, or what its heading said, on its own heading
        only, the first after its mark; the headings after that, the
        page's own sections, which the writer puts in files of their own
        when groups make the split deeper, have no type. A heading that
        carries an epub:type itself is left as the writer made it."""
        out, previous, division = {}, None, None
        marks = list(self.marks)
        current, starting = None, False
        for index, block in enumerate(self.blocks):
            while marks and marks[0][0] <= index:
                _, depth, role, declared, entry_kind = marks.pop(0)
                current, starting = (depth, role, declared, entry_kind), True
            if current is None or block.get("t") != "Header":
                continue
            ident, _, attributes = block["c"][1]
            if not ident or ident in out:
                continue
            if not starting:
                if "epub:type" not in dict(attributes):
                    out[ident] = (division, "")
                continue
            starting = False
            depth, role, declared, entry_kind = current
            kind = declared or self.page_types.get(ident, "")
            if not kind and role == "appendix" and ident in self.page_ids:
                kind = "appendix"
            if depth == 1:
                # Where the entry is in the book is contents' to say, as
                # numbering, the PDF, and the cartridge read it: its role,
                # or the type contents gives it, not one its heading gives.
                if role:
                    division = MATTER.get(role, "bodymatter")
                elif entry_kind == "contents":
                    # The contents, with no role of its own, is in the
                    # division of the entry before it, or the front matter
                    # when it's first.
                    division = previous or "frontmatter"
                elif ident == page_id("notes"):
                    division = "backmatter"
                else:
                    division = MATTER[PAGE_TYPES.get(declared, ("main",))[0]]
                previous = division
            out[ident] = (division, kind)
        return out


def list_pages(path, printed):
    """The navigation document given the list of the printed book's pages,
    [(a mark's id, its page)] (lib/pagebreaks.py), which Pandoc's writer
    has none of. Returns whether it has one."""
    if not printed:
        return False
    with zipfile.ZipFile(path) as archive:
        nav_name = next((n for n in archive.namelist() if n.endswith("nav.xhtml")), None)
        if not nav_name:
            return False
        nav = bags.read_member(archive, nav_name).decode("utf-8")
        pages = pagebreaks.navigation(printed, {
            os.path.relpath(name, os.path.dirname(nav_name)).replace(os.sep, "/"):
            bags.read_member(archive, name).decode("utf-8")
            for name in archive.namelist() if "/text/" in name and name.endswith(".xhtml")})
    at = nav.rfind("</body>")
    if not pages or at < 0:
        return False
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename == nav_name:
                data = (nav[:at] + pages.lstrip("\n") + "\n" + nav[at:]).encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)
    return True


SECTION = re.compile(r'<section\b[^>]*\bid="([^"]+)"[^>]*>')
SECTION_OPENING = re.compile(r"<section\b")
BODY = re.compile(r'<body\b[^>]*>')
TITLE = re.compile(r"<title>(.*?)</title>", re.S)
LANDMARKS = re.compile(r'\s*<nav epub:type="landmarks"[^>]*>.*?</nav>', re.S)


def name_section(text, ident):
    """The section with this id named by its heading (aria-labelledby),
    the heading given an id if it has none. A DPUB-ARIA role makes the
    section a landmark, and NVDA lists an unnamed landmark as a blank line
    in its elements list and says only "landmark" on entering it, where a
    named one is listed and announced by its name (tested, Firefox and
    Chrome). Each <section read to its ">" once (htmlparse.opened_matches)."""
    tag_at = next(iter(htmlparse.opened_matches(
        re.compile(r'<section\b[^>]*\bid="%s"[^>]*>' % re.escape(ident)), text, None,
        SECTION_OPENING)), None)
    if not tag_at or "aria-label" in tag_at.group(0):
        return text
    heading = re.compile(r"<h[1-6]\b([^>]*)>").search(text, tag_at.end())
    if not heading or text[tag_at.end():heading.start()].strip():
        return text                 # not the section's own heading, first
    own = re.search(r'\bid="([^"]+)"', heading.group(1))
    label = own.group(1) if own else ident + "--title"
    if not own:
        if ' id="%s"' % label in text:
            return text
        text = text[:heading.end() - 1] + ' id="%s"' % label + text[heading.end() - 1:]
    tag = tag_at.group(0)
    return text[:tag_at.start()] + tag[:-1] + ' aria-labelledby="%s">' % label \
        + text[tag_at.end():]


def mark_divisions(path, divisions, contents_id):
    """Each chapter file's body says the division its page is in, its
    section what the page is, with the ARIA role; and the landmarks name
    the start of the body, the contents page, and a bibliography,
    glossary, or index. Pandoc's writer calls every chapter bodymatter
    unless its heading has one of the epub:type values it lists, and its
    landmarks hold only the title page and cover, and the navigation
    document's contents when it builds them itself (--toc), which also
    puts that document in the spine; this assembly doesn't, so a landmark
    pointing there would name a file outside the spine (epubcheck's
    RSC-011). Returns the number of chapter files changed."""
    tmp = path + ".tmp"
    marked, landmarks, nav_name = 0, [], None
    changed = {}
    with zipfile.ZipFile(path) as zin:
        for name in [i.filename for i in zin.infolist()]:
            if not name.endswith(".xhtml"):
                continue
            text = bags.read_member(zin, name).decode("utf-8")
            if name.endswith("nav.xhtml"):
                nav_name = name
                continue
            if "/text/" not in name:
                continue
            section = next(iter(htmlparse.opened_matches(SECTION, text, None, SECTION_OPENING)),
                           None)
            if not section:
                continue
            # A file the assembly didn't start (a book of one page, a
            # heading that has an epub:type of its own) keeps the writer's
            # division, and gets the ARIA role its type has.
            matter, kind = divisions.get(section.group(1), (None, ""))
            tag = section.group(0)
            new = text
            if matter:
                new = BODY.sub('<body epub:type="%s">' % matter, new, count=1)
            own = re.search(r'\bepub:type="([^"]*)"', tag)
            retagged = tag
            if own and kind and kind not in own.group(1).split():
                # What contents says the page is outranks its heading.
                retagged = tag.replace(own.group(0), 'epub:type="%s"' % kind, 1)
            elif own:
                kind = section_type(own.group(1))
            extra = ""
            if kind and not own:
                extra += ' epub:type="%s"' % kind
            aria = PAGE_TYPES.get(kind, (None, None))[1] if kind else None
            if aria and " role=" not in tag:
                extra += ' role="%s"' % aria
            if extra or retagged != tag:
                new = new.replace(tag, retagged[:-1] + extra + ">", 1)
            if aria:
                new = name_section(new, section.group(1))
            title = TITLE.search(new)
            label = html_unescape(" ".join(re.sub(r"<[^>]+>", "", title.group(1)).split())) \
                if title else ""
            if matter:
                landmarks.append((name, section.group(1), matter, kind, label))
            if new != text:
                changed[name] = new
                marked += 1
        nav = bags.read_member(zin, nav_name).decode("utf-8") if nav_name else None
    if nav is not None:
        nav_dir = os.path.dirname(nav_name)
        items = []
        existing = LANDMARKS.search(nav)
        if existing:
            items = re.findall(r"<li>\s*(<a\b.*?</a>)\s*</li>", existing.group(0), re.S)
        have = {m for item in items for m in re.findall(r'epub:type="([^"]+)"', item)}

        def link(name, kind, label):
            href = os.path.relpath(name, nav_dir).replace(os.sep, "/")
            return '<a href="%s" epub:type="%s">%s</a>' % (
                html_escape(href), kind, html_escape(label))
        contents = next((entry for entry in landmarks if entry[1] == contents_id), None)
        if contents and "toc" not in have:
            items.append(link(contents[0], "toc", contents[4]))
        body = next((entry for entry in landmarks if entry[2] == "bodymatter"), None)
        if body and "bodymatter" not in have:
            items.append(link(body[0], "bodymatter", body[4]))
        for name, ident, matter, kind, label in landmarks:
            # The book's glossary, not a chapter's Key Terms.
            if kind in LANDMARK_TYPES and kind not in have and matter != "bodymatter":
                items.append(link(name, kind, label))
                have.add(kind)
        if items:
            block = ('\n<nav epub:type="landmarks" id="landmarks" hidden="hidden">\n  <ol>\n'
                     + "".join("    <li>\n      %s\n    </li>\n" % item for item in items)
                     + "  </ol>\n</nav>")
            if existing:
                new_nav = nav[:existing.start()] + block + nav[existing.end():]
            else:
                toc_end = re.search(r'<nav epub:type="toc".*?</nav>', nav, re.S)
                at = toc_end.end() if toc_end else nav.index("</body>")
                new_nav = nav[:at] + block + nav[at:]
            if new_nav != nav:
                changed[nav_name] = new_nav
    if not changed:
        return 0
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename in changed:
                data = changed[info.filename].encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)
    return marked


def arrange_epub_notes(path, assembly, numbering, placement):
    """notes.numbering and notes.placement, applied to the chapter files,
    grouped as the book's tree groups its pages, as the HTML pages are
    (notes.groups).

    Each chapter file opens with the section the writer made of its
    heading, whose id says what it is: page-<stem>, group-N-..., or
    book-notes; a page's own sections cut into files of their own, a
    one-page book's chapters, carry page-<stem>-- and their own ids.
    Links between chapter files are by file name, since they share a
    directory."""
    with zipfile.ZipFile(path) as archive:
        names = sorted(n for n in archive.namelist()
                       if "/text/ch" in n and n.endswith(".xhtml"))
        texts = {n: bags.read_member(archive, n).decode("utf-8") for n in names}
    groups = {stem: (key, title) for stem, key, title
              in notes_lib.groups(assembly.tree, assembly.titles)}
    by_id = {page_id(stem): stem for stem in groups}
    pages, notes_page = [], None
    for name in names:
        text = texts[name]
        first = re.search(r'<section id="([^"]+)"', text)
        ident = first.group(1) if first else ""
        short = name.rsplit("/", 1)[1]
        if ident == page_id("notes"):
            notes_page = notes_lib.Page(short, text, "notes", assembly.notes_title, "xhtml")
            continue
        # The page whose id this is, or the page whose section it is, the
        # longest such: ch1--a's own section is page-ch1--a, not ch1's.
        stem = by_id.get(ident) or max(
            (s for s in groups if ident.startswith(page_id(s) + "--")),
            key=len, default=None)
        if stem is None:
            continue                    # a group heading's own chapter
        key, title = groups[stem]
        # Its page's language, which mark_page_languages gives its root
        # after this; the writer gave every chapter the book's.
        pages.append(notes_lib.Page(short, text, key, title, "xhtml",
                                    assembly.languages.get(stem)))
    changed = notes_lib.arrange(pages, numbering, placement, notes_page, None,
                                notes_lib.title_languages(assembly.tree, assembly.titles,
                                                          assembly.other_languages()))
    if not changed:
        return
    updates = {"EPUB/text/" + p.name: p.text for p in changed}
    for name in names:
        texts[name] = updates.get(name, texts[name])
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename in updates:
                data = updates[info.filename].encode("utf-8")
            elif info.filename.endswith(".opf"):
                # A note that moved may have taken the file's only MathML
                # with it, or brought some; the manifest says per file.
                data = mark_mathml(data.decode("utf-8"), texts).encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)


HTML_ROOT = re.compile(r"<html\b[^>]*>")
ROOT_LANGUAGE = re.compile(r'(\s(?:xml:)?lang=")[^"]*(")')
FOOTER = re.compile(r"<footer>(?=(?:(?!<footer[\s>]).)*</footer>\s*</body>)", re.S)


def chapter_stems(names, texts, stems):
    """{chapter file: the page it holds}, by the id of the section the
    writer opens it with: page-<stem>, or a page's own section cut into a
    file of its own, page-<stem>--<id>, the longest such stem's; a group
    heading's chapter, the Notes chapter, and the title page hold none."""
    by_id = {page_id(stem): stem for stem in stems}
    out = {}
    for name in names:
        first = re.search(r'<section id="([^"]+)"', texts[name])
        ident = first.group(1) if first else ""
        stem = by_id.get(ident) or max(
            (s for s in stems if ident.startswith(page_id(s) + "--")), key=len, default=None)
        if stem is not None:
            out[name] = stem
    return out


NAV_TOC = re.compile(r'<nav\b[^>]*\bepub:type="toc"[^>]*>.*?</nav>', re.S)
NAV_LINK = re.compile(r'<a\b[^>]*\bhref="([^"]*)"[^>]*>')
NAV_OPENING, NAV_CLOSE = re.compile(r"<nav\b"), re.compile(r"</nav>")


def mark_page_languages(path, assembly, book):
    """Each chapter file of a page in another language than the book's
    with that language on its root, lang and xml:lang, where the writer
    gave every chapter the book's (A book has one language, PANDOC-NOTES),
    and the footer setting's footer in it marked in the book's; and each
    entry of the navigation document's contents for such a page, or for a
    group whose title is in another language (assembly.heading_languages),
    marked in that language. Returns the number of files changed, the
    navigation document among them."""
    others = {stem: language for stem, language in assembly.languages.items()
              if not languages.same_tag(language, book)}
    headings = assembly.heading_languages
    if not others and not headings:
        return 0
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if "/text/" in n and n.endswith(".xhtml")]
        texts = {n: bags.read_member(archive, n).decode("utf-8") for n in names}
        nav_name = next((n for n in archive.namelist() if n.endswith("nav.xhtml")), None)
        nav = bags.read_member(archive, nav_name).decode("utf-8") if nav_name else None
    stems = chapter_stems(names, texts, list(assembly.languages))
    changed = {}
    if nav is not None:
        here = posixpath.dirname(nav_name)

        def entry(match):
            if re.search(r"\s(?:xml:)?lang=", match.group(0)):
                return match.group(0)
            target, _, fragment = html_unescape(match.group(1)).partition("#")
            stem = stems.get(posixpath.normpath(posixpath.join(here, target)))
            language = headings.get(fragment) or others.get(stem)
            if not language:
                return match.group(0)
            value = html_escape(language)
            return match.group(0)[:-1] + ' lang="%s" xml:lang="%s">' % (value, value)
        # Each tag read to its ">" once (htmlparse.opened_matches).
        new_nav = htmlparse.opened_sub(
            NAV_TOC, lambda toc: htmlparse.opened_sub(NAV_LINK, entry, toc.group(0), None,
                                                      LINK_OPENING), nav, NAV_CLOSE, NAV_OPENING)
        if new_nav != nav:
            changed[nav_name] = new_nav
    for name, stem in stems.items():
        if stem not in others:
            continue
        text = texts[name]
        root = HTML_ROOT.search(text)
        if not root:
            continue
        language = html_escape(others[stem])
        tag = ROOT_LANGUAGE.sub(lambda m: m.group(1) + language + m.group(2), root.group(0))
        new = text[:root.start()] + tag + text[root.end():]
        marked = html_escape(book)
        new = FOOTER.sub('<footer lang="%s" xml:lang="%s">' % (marked, marked), new, count=1)
        if new != text:
            changed[name] = new
    if not changed:
        return 0
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename in changed:
                data = changed[info.filename].encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)
    return len(changed)


# The namespaces an attribute can be in that Pandoc's template doesn't
# declare (it declares epub's), by the prefix an XHTML page gives each:
# SSML's, by which it says how a word sounds (ssml:ph).
NAMESPACES = {"ssml": "http://www.w3.org/2001/10/synthesis"}
# The vocabularies epub:type takes a value from by a prefix, which a page
# declares with epub:prefix: DAISY's, which the first EPUB 3s used, and
# Standard Ebooks'. EPUB declares two itself.
VOCABULARIES = {"z3998": "http://www.daisy.org/z3998/2012/vocab/structure/#",
                "se": "https://standardebooks.org/vocab/1.0"}
DECLARED_VOCABULARIES = {"msv", "prism"}
START_TAG = re.compile(rb"""<[^\s/>]+(?:[^"'>]|"[^"]*"|'[^']*')*>""")
TAG_ATTRIBUTE = re.compile(rb"""(?<!\s)\s+([^\s=/>]+)\s*=\s*(?:"[^"]*"|'[^']*')""")


def with_prefixes(text):
    """(a chapter's text with each prefix its attributes, and its epub:type
    values, use declared on its <html>, the attributes and values left
    out). A page's declarations are on its own <html>, whose attributes
    Pandoc's reader keeps none of, so what used them came out undeclared: an
    attribute in no namespace anyone said (ssml:ph), which makes a page
    that isn't well-formed XML, and a value of no vocabulary (epub:type
    "z3998:author"), an error to epubcheck (OPF-028). One whose prefix
    isn't known here (NAMESPACES, VOCABULARIES) can't be declared, and is
    left out. A chapter that isn't well-formed otherwise is left as it is,
    for the output check to say so."""
    data = text.encode("utf-8")
    parser = xml.parsers.expat.ParserCreate("utf-8")
    parser.ordered_attributes = True
    # How many of the elements open here declare each prefix, and which each
    # of them does.
    declared, scopes = {"xml": 1, "xmlns": 1}, []
    edits, used, left = [], set(), []

    def start(_name, attributes):
        pairs = list(zip(attributes[::2], attributes[1::2]))
        scopes.append([n[6:] for n, _ in pairs if n.startswith("xmlns:")])
        for prefix in scopes[-1]:
            declared[prefix] = declared.get(prefix, 0) + 1
        gone, types = set(), None
        for name, value in pairs:
            prefix, _, local = name.partition(":")
            if name == "epub:type":
                known = []
                for one in value.split():
                    vocabulary = one.partition(":")[0] if ":" in one else None
                    if vocabulary in VOCABULARIES:
                        used.add(vocabulary)
                    if vocabulary is None or vocabulary in VOCABULARIES \
                            or vocabulary in DECLARED_VOCABULARIES:
                        known.append(one)
                    else:
                        left.append(one)
                if len(known) < len(value.split()):
                    types = " ".join(known)
            elif local and not declared.get(prefix):
                if prefix in NAMESPACES:
                    used.add(prefix)
                else:
                    gone.add(name)
                    left.append(name)
        if gone or types is not None:
            edits.append((parser.CurrentByteIndex, gone, types))

    def end(_name):
        for prefix in scopes.pop():
            declared[prefix] -= 1
    parser.StartElementHandler, parser.EndElementHandler = start, end
    try:
        parser.Parse(data, True)
    except xml.parsers.expat.ExpatError:
        return text, []
    pieces, last = [], 0
    for at, gone, types in edits:

        def kept(match):
            name = match.group(1).decode("utf-8")
            if name in gone or name == "epub:type" and types == "":
                return b""
            if name == "epub:type" and types is not None:
                return b' epub:type="' + html_escape(types).encode("utf-8") + b'"'
            return match.group(0)
        tag = START_TAG.match(data, at)
        pieces += [data[last:at], TAG_ATTRIBUTE.sub(kept, tag.group(0))]
        last = tag.end()
    text = (b"".join(pieces) + data[last:]).decode("utf-8")
    said = "".join(f' xmlns:{prefix}="{NAMESPACES[prefix]}"'
                   for prefix in sorted(used & set(NAMESPACES)))
    vocabularies = ", ".join(f"{prefix}: {VOCABULARIES[prefix]}"
                             for prefix in sorted(used & set(VOCABULARIES)))
    if vocabularies:
        said += f' epub:prefix="{vocabularies}"'
    if said:
        text = HTML_ROOT.sub(lambda root: root.group(0)[:-1] + said + ">", text, count=1)
    return text, left


def declare_prefixes(path):
    """with_prefixes for each page of the EPUB at path, the navigation
    document, which holds the headings' own words, among them. Returns
    {what was left out: how many}."""
    changed, left = {}, {}
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if name.endswith(".xhtml"):
                text = bags.read_member(archive, name).decode("utf-8")
                new, gone = with_prefixes(text)
                for what in gone:
                    left[what] = left.get(what, 0) + 1
                if new != text:
                    changed[name] = new
    if changed:
        tmp = path + ".tmp"
        with zipfile.ZipFile(path) as zin, \
                zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                data = bags.read_member(zin, info.filename)
                if info.filename == "mimetype":
                    zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                    continue
                if info.filename in changed:
                    data = changed[info.filename].encode("utf-8")
                zout.writestr(info, data)
        os.replace(tmp, path)
    return left


def undeclared_said(left):
    """The names declare_prefixes left out, six at most and each cut, since
    a page may give one of any length."""
    return ", ".join(one if len(one) <= 60 else one[:59] + "\u2026"
                     for one in sorted(left)[:6]) + (", ..." if len(left) > 6 else "")


SECTION_ID = re.compile(r'<section id="([^"]+)"')


TRACK = re.compile(r'<track\b[^>]*?\ssrc="([^">]*)"[^>]*>(?:\s*</track>)?')
TRACK_OPENING = re.compile(r"<track\b")
# A player's tag, and in it the time players.lua puts beside its address
# (M.TIME_BESIDE) and the address.
PLAYED = re.compile(r"<(?:video|audio|source)\b[^>]*>")
PLAYED_OPENING = re.compile(r"<(?:video|audio|source)\b")
PLAYED_FROM = ' data-oer-time="'
PLAYED_TIME = re.compile(PLAYED_FROM + '([0-9.:,]+)"')
PLAYED_SRC = re.compile(r'(\ssrc="[^"#]*)"')


def captions_left(address, paths, readable):
    """(the file a <track>'s address names, why it's left out of the EPUB
    or None), by one rule for what add_captions puts in the package and
    what the package says of its captions, which is written first."""
    found = paths.referenced(unquote(address))
    shown = os.path.basename(found)
    if readable(found) or not os.path.isfile(found):
        return found, f"{shown}, which isn't a file the book may read"
    if not players.webvtt(found):
        return found, f"{shown}, which isn't WebVTT"
    return found, None


def add_captions(path, paths):
    """A video's captions (<track>) put in the package beside it: Pandoc's
    writer puts there what a <video>, a <source>, and a poster name, and
    leaves a <track> naming a file that isn't there (RSC-007). One whose
    file can't be read, or isn't WebVTT, which is what a <track> plays, is
    left out, and said so. And the part of a video that's played
    (clip.mp4#t=10,20) put after its file's name, where players.lua wrote
    it beside, the writer looking for a file of the whole name. Returns the
    number of files added."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        texts = {n: bags.read_member(archive, n).decode("utf-8")
                 for n in names if "/text/" in n and n.endswith(".xhtml")}
    if not any("<track" in text or PLAYED_FROM in text for text in texts.values()):
        return 0
    opf = next(n for n in names if n.endswith(".opf"))
    folder = posixpath.dirname(opf)
    readable = texreads.rule(paths)
    added, problems = {}, []               # {address: (name, bytes) or None}

    def read(address):
        found, problem = captions_left(html_unescape(address), paths, readable)
        if problem:
            problems.append(problem)
            return None
        with open(found, "rb") as fh:
            data = fh.read()
        return "media/captions%d.vtt" % sum(1 for each in added.values() if each), data

    def fix(m):
        if m.group(1) not in added:
            added[m.group(1)] = read(m.group(1))
        held = added[m.group(1)]
        if held is None:
            return ""
        return m.group(0).replace('src="' + m.group(1), 'src="../' + held[0], 1)

    def timed(m):
        time = PLAYED_TIME.search(m.group(0))
        if not time:
            return m.group(0)
        tag = m.group(0).replace(time.group(0), "", 1)
        return PLAYED_SRC.sub(r'\1#t=%s"' % time.group(1), tag, count=1)
    changed = {n: htmlparse.opened_sub(PLAYED, timed, htmlparse.opened_sub(
                   TRACK, fix, text, None, TRACK_OPENING), None, PLAYED_OPENING)
               for n, text in texts.items() if "<track" in text or PLAYED_FROM in text}
    for problem in problems:
        print(f"WARNING: a video's captions are left out of the EPUB: {problem}.",
              file=sys.stderr)
    held = [each for each in added.values() if each]
    items = "".join('<item id="%s" href="%s" media-type="text/vtt" />\n' % (
        posixpath.basename(name).replace(".", "_"), name) for name, _ in held)
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename in changed:
                data = changed[info.filename].encode("utf-8")
            elif info.filename == opf:
                data = data.decode("utf-8").replace("</manifest>", items + "</manifest>",
                                                    1).encode("utf-8")
            zout.writestr(info, data)
        for name, data in held:
            # Dated as Pandoc dates what it adds, so that a build of the same
            # book on the same day is the same file.
            zout.writestr(zipfile.ZipInfo(posixpath.join(folder, name), info.date_time), data,
                          compress_type=zipfile.ZIP_DEFLATED)
    os.replace(tmp, path)
    return len(held)


def mark_licenses(path, project, stems, sources=None):
    """Each content document's licenses as links to their deeds in its
    head (<link rel="license">): the licenses of the pages it holds, by
    their sections' ids (licenses.page_licenses), or the book's where it
    holds none of them (the title page, a group's, the notes). sources:
    {page: the page it was cut from}. Returns the number of files
    changed."""
    by_id = {page_id(stem): stem for stem in stems}
    own = licenses.page_licenses(project.get("licenses"), stems, project.get("license"),
                                 sources)
    book = [project["license"]] if licenses.known(project.get("license")) else []
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if "/text/" in n and n.endswith(".xhtml")]
        texts = {n: bags.read_member(archive, n).decode("utf-8") for n in names}
    changed = {}
    for name, text in texts.items():
        held = []
        for ident in SECTION_ID.findall(text):
            stem = by_id.get(ident) or max(
                (s for s in stems if ident.startswith(page_id(s) + "--")), key=len,
                default=None)
            for license_id in own.get(stem, []) if stem else []:
                if license_id not in held:
                    held.append(license_id)
        links = ['<link rel="license" href="%s" />' % html_escape(found[1])
                 for found in (licenses.known(each) for each in held or book) if found]
        if links and "</head>" in text:
            changed[name] = text.replace("</head>", "\n".join(links) + "\n</head>", 1)
    if not changed:
        return 0
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as zin, \
            zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = bags.read_member(zin, info.filename)
            if info.filename == "mimetype":
                zout.writestr(info, data, compress_type=zipfile.ZIP_STORED)
                continue
            if info.filename in changed:
                data = changed[info.filename].encode("utf-8")
            zout.writestr(info, data)
    os.replace(tmp, path)
    return len(changed)


def mark_mathml(opf, texts):
    """The mathml property on each text item, as its content now is."""
    def fix(match):
        tag = match.group(0)
        href = re.search(r'href="([^"]+)"', tag).group(1)
        has_math = "<math" in texts.get("EPUB/" + href, "")
        props = re.search(r'properties="([^"]*)"', tag)
        tokens = props.group(1).split() if props else []
        tokens = [t for t in tokens if t != "mathml"]
        if has_math:
            tokens.append("mathml")
        if props:
            if tokens:
                return tag.replace(props.group(0),
                                   'properties="%s"' % " ".join(tokens))
            return tag.replace(" " + props.group(0), "")
        if tokens:
            return tag.replace("<item ", '<item properties="mathml" ', 1)
        return tag
    return re.sub(r'<item [^>]*href="text/[^"]+\.xhtml"[^>]*/>', fix, opf)


# A link's color in an EPUB, light and dark (WCAG 1.4.6). Pandoc's
# epub.css sets none, nor does page.css, so a reading system's own is
# used: Chromium's in dark mode, #9e9eff, is 6.36:1 on the #232629
# epub.css gives the page there, under AAA's 7:1 (on 591 links of an
# economics draft, axe-core's color-contrast-enhanced). #0000ee is 9.4:1
# on white and #b4b4ff 7.9:1 on #232629, for visited links too, which a
# browser would color apart. A page needn't: Pandoc's stylesheet gives
# its links the text's color, or the book's linkcolor, which this would
# override. :where() gives the rule no weight, so a source's own colors
# win, among them page.css's text for a cell with its own background in
# dark mode. A reading system without light-dark() keeps the first.
EPUB_LINKS = """
/* A link's color, light and dark, from build-epub.py */
:where(a:link, a:visited) {
  color: #0000ee;
  color: light-dark(#0000ee, #b4b4ff);
}
"""

# A definition list as a page has it. Pandoc's epub.css opens by taking
# the margins off every element, dl and dd among them, and gives a list's
# and a quotation's back but not these, so a definition began where its
# term did, and the list right under its heading (3.15). A page's
# stylesheet leaves them to the browser, which sets a definition in 40px,
# 2.5em of its 16px, and keeps an em above and below a list that's in no
# other. In em here, so the indent grows with the reader's text.
EPUB_DEFINITIONS = """
/* A definition list's indent and room, from build-epub.py */
dl {
  margin: 1em 0;
}
dd {
  margin-left: 2.5em;
}
li dl,
dd dl {
  margin: 0;
}
"""


def own_css(paths, resolved):
    """The absolute path of the stylesheet epub.css names, or None; a path
    that doesn't exist stops the build."""
    setting = str(resolved["epub.css"] or "").strip()
    if not setting:
        return None
    path = os.path.abspath(paths.named(setting, setting="epub.css"))
    if not os.path.isfile(path):
        sys.exit(f"epub.css is set to {setting}, which does not exist "
                 f"(looked at {path}).")
    return path


def stylesheet(work, own=None):
    """Pandoc's EPUB stylesheet followed by ours, an EPUB's link colors
    (EPUB_LINKS) and definition lists (EPUB_DEFINITIONS), and last the
    book's own (epub.css), so its rules win.
    --css replaces the default rather than adding to it."""
    path = os.path.join(work, "book.css")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(pandoc_default("--print-default-data-file=epub.css"))
        fh.write("\n\n/* From TextbookImprover's page.css */\n")
        with open(PAGE_CSS, encoding="utf-8") as page_css:
            fh.write(page_css.read())
        fh.write(EPUB_LINKS)
        fh.write(EPUB_DEFINITIONS)
        if own:
            fh.write("\n\n/* From the book's epub.css */\n")
            with open(own, encoding="utf-8") as book_css:
                fh.write(book_css.read())
    return path


def output_name(resolved, project, target):
    """<identifier>.epub unless the target names a file: the identifier of
    the edition project describes (editions.view)."""
    name = str(resolved["filename"] or "").strip() \
        or project["identifier"] or target
    if not name.lower().endswith(".epub"):
        name += ".epub"
    return name


# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------

def epub_targets(schema, project_schema, documents, requested, allow_unknown):
    return targets_of(schema, project_schema, documents, requested,
                      allow_unknown, "epub3")


# --------------------------------------------------------------------------

def build(paths, name, resolved, keep, intermediates=None):
    project = resolved.project
    for warning in resolved.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)

    # Where the filtered intermediates are: the content directory unless
    # a run with several targets put this target's elsewhere. Media paths
    # inside them are relative to the content directory either way.
    pages_dir = paths.pages(own=intermediates)
    tree, titles, placed, numbered, sources = plan_book(pages_dir, resolved, "EPUB")
    withheld = set()
    if str(resolved["colophon"]) == "off":
        withheld = generated_kinds(tree) & {"colophon"}
        tree = leave_out(tree, "colophon")
    if numbered:
        number_tree(tree, titles)
    # The edition the target builds, cut once the book is numbered, and
    # the book as that edition's files describe it.
    tree, placed, edition, _ = cut_edition(pages_dir, tree, titles, resolved, name, placed)
    project = editions.view(project, edition)
    note = editions.isbn_note(edition, resolved.project, "epub", "EPUB")
    if note:
        print(f"NOTE: {note}", file=sys.stderr)
    real = [s for s in placed if os.path.exists(paths.page(s, own=intermediates))]

    assembly = EpubAssembly(pages_dir, placed, tree, titles,
                            notes_title=" ".join(str(resolved["notes.title"] or "").split())
                            or "Notes", book_language=project["language"])
    assembly.withheld = withheld
    assembly.sources = sources
    # What the run that wrote these pages asks about their images, written
    # before it builds this.
    asked = paths.report("image-alt-missing.csv")
    if os.path.isfile(asked):
        with sidecars.opened(asked) as fh:
            assembly.doubted = alttext.doubted(sidecars.csv_rows(fh))
    # A title page, a verso, and a colophon where contents places them:
    # the credits, and how this copy was made (lib/colophon.py).
    if generated_kinds(tree) & set(colophon.KINDS):
        import reviewcounts
        assembly.fill_generated(project, colophon.this_run(), edition=editions.shown(edition),
                                review=reviewcounts.read(paths.work_file(reviewcounts.NAME)))
    if len(tree) == 1 and tree[0][0] == "page":
        assembly.add_single_page(tree[0][1], tree[0][2])
    else:
        assembly.add_tree(tree)
    assembly.finish()
    # The printed book's pages, where the pages mark them.
    pagebreaks.out_of_headings(assembly.blocks)
    assembly.found["page_marks"], printed = pagebreaks.listed(assembly.blocks)
    assembly.found["pages_listed"] = len(printed)
    # The captions the EPUB will hold alone: one left out (add_captions)
    # was claimed all the same, as closedCaptions and in the summary.
    readable = texreads.rule(paths)
    assembly.found["players"] = players.held(
        assembly.blocks, name,
        lambda address: captions_left(address, paths, readable)[1] is None)
    title_page = wants_title_page(str(resolved["title_page"]), tree, assembly)
    numbering = str(resolved["notes.numbering"])
    placement = str(resolved["notes.placement"])
    if placement == "book" and assembly.found["notes"] \
            and not assembly.notes_placed:
        # A chapter of its own for the notes, filled after the writer runs.
        assembly.mark_notes()
        assembly.blocks.append(header(1, inlines(assembly.notes_title), page_id("notes")))

    # Pages a Pandoc newer than this one wrote stop the build here, saying
    # so, where Pandoc would stop it with "Incompatible API versions".
    problem = api_problem(pages_dir, real)
    if problem:
        sys.exit(problem + " Nothing was built.")
    document = {
        "pandoc-api-version": load_page(pages_dir,
                                        real[0])["pandoc-api-version"],
        "meta": dict(book_metadata(project, resolved, assembly.found, paths, edition),
                     **({"oer-verso": {"t": "MetaBool", "c": True}}
                        if "verso" in generated_kinds(tree) else {})),
        "blocks": assembly.blocks,
    }

    out_dir = paths.target_dir(name, resolved["output_dir"])
    os.makedirs(out_dir, exist_ok=True)
    out_path = paths.target_file(name, output_name(resolved, project, name),
                                 resolved["output_dir"])
    toc_depth = int(resolved["epub.toc_depth"])
    own = own_css(paths, resolved)

    # The cover, or why the one named can't be (lib/coverpage.py).
    try:
        cover = coverpage.read(resolved, paths, project["title"], epub=True)
    except coverpage.Unusable as exc:
        sys.exit(str(exc))
    for problem in coverpage.problems(cover) if cover else ():
        print(f"WARNING: {problem}", file=sys.stderr)

    work = paths.temp_dir("build-epub-")
    try:
        if cover:
            picture, said = coverpage.prepare(cover, os.path.join(work, "cover"),
                                              settings=resolved)
            if said:
                print(said, file=sys.stderr)
            document["meta"]["cover-image"] = meta_string(os.path.abspath(picture))
            # Escaped here, quotes too: it's an attribute's value in the
            # cover's page (chapter_template), and Pandoc fills a template
            # with text's quotes as they are, so a title that held one
            # ended the attribute there.
            document["meta"]["cover-alt"] = {"t": "MetaInlines", "c": [
                {"t": "RawInline", "c": ["html", html_escape(cover.alt)]}]}
        book_json = os.path.join(work, "book.json")
        with open(book_json, "w", encoding="utf-8") as fh:
            json.dump(document, fh)
        command = [
            *pandocrun.PANDOC, "-f", "json", "-t", "epub3", book_json,
            "-o", os.path.abspath(out_path), *highlighting.ARGS,
            "--template", chapter_template(work),
            "--css", stylesheet(work, own),
            # One file per page: split at every level a page heading uses.
            f"--split-level={assembly.depth}",
            f"--toc-depth={toc_depth}",
            *pandocversion.mathml(),
            # Without a title page the title is the package's dc:title, and
            # the book's first heading says it (title_page).
            "--epub-title-page=%s" % ("true" if title_page else "false"),
            # A passage for some editions, and the title-block switch,
            # resolved for this target.
            "--lua-filter", os.path.join(HERE, "target-blocks.lua"),
        ]
        footer = pagefooter.xhtml(resolved["footer"], paths.settings_folder())
        if footer:
            command += ["-V", "oer-footer=" + footer]
        environment = dict(os.environ, TARGET_NAME=name,
                           TARGET_AUDIENCE=" ".join(edition.audience or ()) if edition else "",
                           TITLE_BLOCK=str(resolved["title_block"]),
                           **players.labels(resolved))
        # images.downsample and images.compress: smaller copies, which
        # Pandoc finds before the originals, the run's own or made here.
        plan, label = downsample.plan_for(resolved)
        try:
            scaled = downsample.folder_for_build(
                plan, paths.run_dir(), [document], work, lambda line: print(line, file=sys.stderr), label)
        except RuntimeError as exc:
            sys.exit(str(exc))
        command += downsample.resource_args(scaled, originals=paths.originals())
        # Run in the content directory: image paths in the intermediates
        # are relative to it.
        result = pandocrun.captured(command, cwd=paths.run_dir(), env=environment)
        if result.stderr.strip():
            print(projectpaths.pandoc_said(result.stderr.rstrip(), command), file=sys.stderr)
        if result.returncode != 0:
            sys.exit(f"pandoc failed building {projectpaths.placed(out_path)}.")
        retitle_chapters(out_path, assembly.formula_texts)
        # Before the links are fixed, which declares MathML in the
        # navigation document where it still holds a formula's.
        contents_formulas_as_text(out_path, assembly.formula_texts)
        if numbering != "page" or placement != "page":
            arrange_epub_notes(out_path, assembly, numbering, placement)
        link_across_chapters(out_path)
        add_captions(out_path, paths)
        nav_plain(out_path)
        mark_divisions(out_path, assembly.divisions(), assembly.contents_id)
        list_pages(out_path, printed)
        # Last, as it marks the footer the notes are placed before.
        mark_page_languages(out_path, assembly, project["language"])
        mark_licenses(out_path, project, [page[0] for page in assembly.pages],
                      assembly.sources)
        undeclared = declare_prefixes(out_path)
        if undeclared:
            print(f"NOTE: {sum(undeclared.values())} attribute(s) and epub:type value(s) with a "
                  "prefix the page they came from declared, and TextbookImprover doesn't know, "
                  f"are left out of the EPUB: {undeclared_said(undeclared)}.", file=sys.stderr)
        pictures, renamed, left = unique_svg_ids(out_path)
        if pictures:
            print(f"{pictures} SVG picture(s) held an id more than once; the "
                  f"EPUB's copy has the {renamed} repeat(s) renamed, as "
                  "epubcheck requires.", file=sys.stderr)
        for picture, ids in sorted(left.items()):
            print(f"WARNING: {os.path.basename(picture)} holds "
                  + ", ".join(ids) + " more than once, which its own stylesheet "
                  "names (#id) and so styles every element that has it: left "
                  "as it is, which epubcheck reports (RSC-005). Giving each "
                  "element an id of its own, and the stylesheet a rule for "
                  "each, settles it.", file=sys.stderr)
        if keep:
            shutil.copy(book_json, paths.target_file(name, "book.json",
                                                     resolved["output_dir"]))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print(os.path.abspath(out_path))          # for whatever runs next
    found = assembly.found
    claims = accessibility_claims(found)
    print(f"Wrote {projectpaths.placed(out_path)}: {len(assembly.pages)} page(s), "
          f"{found['images']} image(s), {found['without_alt']} without "
          "alternative text.", file=sys.stderr)
    if found["doubted_alt"]:
        print(f"  {found['doubted_alt']} image(s) have alternative text that may not describe "
              f"them, listed in {projectpaths.placed(asked)}, so the EPUB doesn't claim "
              "alternative text for its images.", file=sys.stderr)
    print("  Claims: accessMode " + ", ".join(claims["accessModes"])
          + "; sufficient " + "; ".join(claims["accessModeSufficient"])
          + "; features " + ", ".join(claims["accessibilityFeatures"]) + ".",
          file=sys.stderr)
    return 0


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project()
    # A SOURCE_DATE_EPOCH that names no moment stops it here, before anything
    # is written (tiversion.epoch).
    tiversion.epoch()
    parser = argparse.ArgumentParser(
        description="Assemble the filtered intermediates into an EPUB3.")
    parser.add_argument("-d", "--dir", default=".",
                        help="the project's folder (default: .)")
    parser.add_argument("--target", default=None,
                        help="build this epub3 target only")
    parser.add_argument("--intermediates", default=None,
                        help="read the filtered intermediates from here "
                             "rather than from the part's work folder")
    parser.add_argument("--if-declared", action="store_true",
                        help="exit quietly when no epub3 target is declared")
    parser.add_argument("--keep", action="store_true",
                        help="leave the assembled book.json beside the EPUB")
    parser.add_argument("--allow-unknown-keys", action="store_true",
                        help="report settings this version does not know "
                             "about instead of refusing them")
    parser.add_argument("--title", default=None,
                        help="the book's title when no configuration gives "
                             "one: convert.py passes what it read from the "
                             "sources, a master file's title, and says so")
    projectpaths.add_part_option(parser)
    # From convert.py, in a run that builds each target beside its folder
    # and swaps it in: write it there.
    parser.add_argument("--beside", action="store_true", help=argparse.SUPPRESS)
    import limits
    import sandbox
    sandbox.add_options(parser)
    limits.add_options(parser)
    args = parser.parse_args()
    # The presets, and the options they set (lib/presets.py).
    import presets
    settled = presets.settle(args)
    why = projectpaths.not_a_project(args.dir)
    if why:
        sys.exit(f"{why} Nothing was built.")
    projectpaths.name_from_project(args.dir)
    try:
        again = sandbox.started_inside(args)
    except sandbox.Unavailable as exc:
        sys.exit(f"{exc}. Nothing was built.")
    # Run by hand, the limits a run gives its programs, before the project
    # is read, and again inside the sandbox it builds in, where Pandoc is
    # given its heap's (lib/limits.py); --beside is a run's, which has its
    # own.
    limits.by_hand(args, by_run=args.beside, inside=again, undone="Nothing was built.")
    if not args.beside and not again:
        for line in settled.lines():
            print(line, file=sys.stderr)
        # Run by hand: the checks a run makes before it starts this, the
        # lock it holds, and its temporary folder.
        for note in projectpaths.by_hand(args.dir):
            print(note, file=sys.stderr)
        # A release's day, as a run would announce it (projectarchive.dated).
        import projectarchive
        for note in projectarchive.announce_by_hand(args.dir):
            print(note, file=sys.stderr)
        # The ISBNs' hyphens, as a run checks them before it starts this.
        import isbnranges
        lines, stop = isbnranges.checked(projectpaths.of(args.dir))
        for line in lines:
            print(line, file=sys.stderr)
        if stop:
            sys.exit("Stopping: an ISBN's hyphens aren't where its agency puts them, and a "
                     "colophon would show them so. Nothing was built.")
    projectpaths.set_part(args.part, args.dir)
    projectpaths.build_beside(args.dir, args.beside)
    if shutil.which("pandoc") is None:
        sys.exit("pandoc is not on the path.")

    paths = projectpaths.of(args.dir)
    try:
        schema, project_schema, documents = load_documents(
            paths, args.allow_unknown_keys)
        targets = epub_targets(schema, project_schema, documents,
                               args.target, args.allow_unknown_keys)
    except oerconfig.ConfigError as exc:
        sys.exit(str(exc))

    if not targets:
        if args.if_declared:
            return 0
        print("No target with format: epub3 in conversion.yaml. Declare "
              "one to build an EPUB:", file=sys.stderr)
        print(projectpaths.lines("  targets:", "    epub:", "      format: epub3"),
              file=sys.stderr)
        return 1

    if not args.beside:
        # Run by hand, it builds in the sandbox a run of convert.py builds
        # in, started again inside it, as the run is (sandbox.build_by_hand);
        # --beside is convert.py's, which starts it inside its own, or with
        # --no-sandbox. After the targets are found, so --if-declared stays
        # silent for a book with none.
        try:
            code = sandbox.build_by_hand(args.dir, __file__, sys.argv[1:], args,
                                         parser=parser, paths=("--intermediates",))
        except (sandbox.Unavailable, ValueError) as exc:
            sys.exit(f"{exc}. Nothing was built.")
        if code is not None:
            return code

    status = 0
    for name, resolved in targets:
        if args.title:
            resolved.project["title"] = args.title
        status = build(paths, name, resolved, args.keep,
                       args.intermediates) or status
    return status


if __name__ == "__main__":
    # Started by a run: the programs it starts get the run's processor
    # time (lib/limits.py).
    import limits
    limits.inherit()
    try:
        sys.exit(limits.held(main, "The build isn't finished."))
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback

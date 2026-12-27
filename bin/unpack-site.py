#!/usr/bin/env python3
"""
unpack-site.py -- turn a book saved from the web into a directory
convert.py can convert, or into a copy of the site that works offline.

    python3 unpack-site.py saved-pages/ -o book         # a browser's saves
    python3 unpack-site.py mhtml-dir/ -o book           # .mhtml, one a page
    python3 unpack-site.py saved-pages/ -o site --whole-pages

A book (the default) is each page's content and nothing around it: the
generator is recognized from what the pages say about themselves, and
its profile says where the content is and what inside it is chrome (a
page's own table of contents, a link icon on every heading). A site
(--whole-pages) keeps every page whole, stylesheets and scripts too.
Either way every reference points at what is here: a link between pages
at the page's file, an image or stylesheet at its one copy under
assets/ however many pages saved it, and anything we don't hold at the
URL it had. project.yaml holds the book's title and language and, as
contents, the order its own menus give. unpack-report.csv says what was
missing and what was guessed.

Nothing is fetched. What isn't in the save is reported, not found.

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
import importlib
import os
import re
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import projectpaths  # noqa: E402

P = projectpaths.of
try:
    import bags
    import filekinds
    import limits
    import unpacking
    import htmlparse as hp
    import mathjaxtex
    import pagestyles
    import sitesource
    from addresses import urlsplit
    from unpacking import (Placed, add_part_option, contents_tree, copied_in,
                           project_yaml, write_report, summarize, zip_problem)
except ImportError as exc:
    sys.exit(f"Cannot find the library ({exc}). It should be in a lib/ "
             "directory beside bin/.")

# Hosts that serve other people's frameworks, fonts, and scripts. A page
# that loads jQuery from one of these is expected to, and it isn't
# reported as part of the book we don't hold.
THIRD_PARTY = ("cdnjs.cloudflare.com", "cdn.jsdelivr.net", "unpkg.com",
               "code.jquery.com", "ajax.googleapis.com", "fonts.googleapis.com",
               "fonts.gstatic.com", "cdn.mathjax.org", "polyfill.io",
               "www.googletagmanager.com", "www.google-analytics.com")
SEPARATORS = (" | ", " \u2013 ", " \u2014 ", " - ")
# The folders the copy of a web archive is written in until it's moved
# into the project's upstream/, taken out when the program ends.
TEMPORARY = []


def split_titles(titles):
    """(book title or None, {url: page title}): a suffix every page's
    <title> shares is the site's name, not the page's."""
    for sep in SEPARATORS:
        tails = {t.rsplit(sep, 1)[1].strip() for t in titles.values()
                 if sep in t}
        if len(tails) == 1 and sum(sep in t for t in titles.values()) \
                >= 0.8 * len(titles):
            book = tails.pop()
            return book, {u: t.rsplit(sep, 1)[0].strip() if sep in t else t
                          for u, t in titles.items()}
    return None, titles


def meta_properties(root, names=("og:site_name", "og:title")):
    """{name: content} for each of names a <meta property=name> in the
    page's tree gives, the first with content, read from the tree as
    parsed: a pattern over the page's text read each <meta> to its end and
    past, the square of a stranger's thousands of them."""
    found = {}
    for element in root.iter():
        if hp.local(element.tag) != "meta":
            continue
        name, content = element.get("property"), element.get("content")
        if name in names and name not in found and content:
            found[name] = content.strip()
    return found


def held_warning(held, placed, cut=None):
    """What to say of web archives that hold the recording browser's
    cookies or tokens ({name: sitesource.Held}): how many of each, the
    hosts, and where a copy of the archive went, the copy without them
    (cut, a sitesource.CutDown) or the archive itself, and what of a
    cookie's value the copy's responses repeat in their content. Never a
    value."""
    def listed(hosts):
        return ", ".join(projectpaths.shown(h) for h in hosts[:5]) + (
            ", and others" if len(hosts) > 5 else "")
    names = sorted(held)
    hosts = sorted(set().union(*(held[n].hosts_of() for n in names)))
    shown = listed(hosts)
    counts = "; ".join((f"{projectpaths.shown(n)}, " if len(names) > 1 else "")
                       + held[n].said() for n in names)
    which = " and ".join(projectpaths.shown(n) for n in names)
    many = len(names) > 1
    it = "them" if many else "it"
    text = (f"WARNING: {which} {'hold' if many else 'holds'} the cookies or tokens of the "
            f"browser that recorded {it}, which may let whoever has {it} use that "
            f"browser's sign-ins until they end: {counts}, for {len(hosts)} host(s) "
            f"({shown}). The sources get none of the headers that carry them. ")
    if cut and placed.source:
        copy = projectpaths.shown(placed.source)
        if cut.in_bodies and not cut.blank:
            text += (f"The project's copy, {copy}, holds none of their headers, nor the "
                     f"requests the browser sent, but {cut.in_bodies} of its responses "
                     "repeat the value of one of those cookies in their own content (a "
                     "site's script can hold a session's id), for "
                     f"{len(cut.body_hosts)} host(s) ({listed(sorted(cut.body_hosts))})")
        else:
            text += (f"The project's copy, {copy}, holds none of them, nor the requests "
                     "the browser sent"
                     + (", the value of one of those cookies overwritten in the content of "
                        f"{cut.in_bodies} of its responses (--blank-cookies)"
                        if cut.in_bodies else ""))
        if cut.unsearched:
            text += (f" ({cut.unsearched} of its pages, scripts, style sheets, or data not "
                     "searched for their values: unpack-report.csv)")
        text += (f": keep the copy and {which} to yourself, or take the copy out of "
                 "upstream/ and unpack again with --blank-cookies"
                 if cut.in_bodies and not cut.blank
                 else f": keep {which} itself to yourself")
    elif placed.source:
        text += (f"The part is unpacked from {projectpaths.shown(placed.source)}, which "
                 "holds them too: share the project only as an archive packed without "
                 "--with-upstream")
    else:
        text += f"Keep {it} to yourself"
    return text + (", or record the book again signed out (docs/making-warcs.md, "
                   "Signing in while recording).")


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Unpack pages saved from the web into HTML sources or "
                    "an offline copy, every reference pointing at what is "
                    "here.")
    parser.add_argument("inputs", nargs="+",
                        help="a directory of saved pages or .mhtml files, "
                             ".mhtml files, or web archives (WARC or WACZ "
                             "files)")
    parser.add_argument("-o", "--output", required=True,
                        help="the folder to write the project in")
    parser.add_argument("--whole-pages", action="store_true",
                        help="keep each page whole: an offline copy of the "
                             "site rather than a book's sources")
    parser.add_argument("--third-party", action="append", default=[],
                        metavar="HOST",
                        help="a host serving frameworks or fonts that pages "
                             "may load from where they are (repeatable; "
                             "added to a built-in list)")
    parser.add_argument("--profile", choices=[p["name"] for p in
                                              sitesource.PROFILES],
                        help="the generator's profile, when it isn't "
                             "recognized")
    parser.add_argument("--whole-archive", action="store_true",
                        help="copy a web archive into the project's upstream/ whole, with "
                             "the requests its browser sent and the cookies and tokens its "
                             "records hold, rather than a copy of its responses without "
                             "them")
    parser.add_argument("--blank-cookies", action="store_true",
                        help="in the copy of a web archive the project's upstream/ is "
                             "given, overwrite with x's the value of any of the archive's "
                             "cookies found in a page's, a script's, or data's own content, "
                             "as a site's script can repeat a session's id, rather than "
                             "count it and keep it; that content is written as decoded, "
                             "and a revisit of it is given its new digest unless the revisit "
                             "comes first in the archive")
    add_part_option(parser)
    args = parser.parse_args()
    # Run by hand, the limits a run gives its programs, before anything is
    # read: what it's given may be anyone's (lib/limits.py).
    limits.by_hand(args, by_run=args.from_run, inside=unpacking.started_inside(args),
                   undone="Nothing was unpacked.")
    out = args.output
    options = ((["--whole-pages"] if args.whole_pages else [])
               + ([f"--profile={args.profile}"] if args.profile else [])
               + [f"--third-party={host}" for host in args.third_party])
    backend = hp.require()

    for given in args.inputs:
        # A name that isn't there ended in a traceback, and a pipe is read
        # without end.
        why = filekinds.special(given) if os.path.exists(given) else (
            "it's a link to nothing" if os.path.islink(given)
            else "there's no such file or folder")
        if why:
            sys.exit(f"{given} can't be unpacked: {why}. Nothing was unpacked.")
    # Read in a sandbox, by hand and in a run (unpacking.confined).
    code = unpacking.confined(__file__, args, args.inputs, out)
    if code is not None:
        return code
    for given in args.inputs:
        # A WACZ is a zip, whose entries are checked before a member is read.
        problem = zip_problem(given) if os.path.isfile(given) else None
        if problem:
            sys.exit(f"{problem}, more than an unpacker takes. Nothing was unpacked.")
        if os.path.isfile(given) and zipfile.is_zipfile(given):
            why = bags.zip_unread(given)
            if why:
                sys.exit(f"{given} can't be read: {why}. Nothing was unpacked.")
    # A web archive the project's upstream/ is given is a copy without what
    # its browser's sign-ins can be in, and the part is unpacked from that
    # copy, as a run would unpack it again (sitesource.cut_down). Its
    # resources are written to the same folder as they're read.
    inputs, cut = list(args.inputs), None
    copying = (len(inputs) == 1 and not args.from_run and not args.whole_archive
               and sitesource.is_warc(inputs[0]) and copied_in(out, inputs[0]))
    if args.blank_cookies and not copying:
        sys.exit("--blank-cookies is for the copy of one web archive, given from outside "
                 "the project, that its upstream/ is given, and no such copy is made here"
                 + (" (--whole-archive copies the archive whole)" if args.whole_archive
                    else "") + ". Nothing was unpacked.")
    try:
        work = projectpaths.mkdtemp(prefix="unpack-site-")
    except OSError as exc:
        sys.exit(f"No folder could be made to write in ({exc.strerror or exc}); TMPDIR "
                 "names where it's made. Nothing was unpacked.")
    TEMPORARY.append(work)
    if copying:
        try:
            cut = sitesource.cut_down(inputs[0], work, blank=args.blank_cookies)
        except sitesource.TooMuch as exc:
            sys.exit(f"{exc}, more than an unpacker takes. Nothing was unpacked.")
        except sitesource.Unreadable as exc:
            sys.exit(f"{exc}. Nothing was unpacked.")
        except sitesource.Unwritten as exc:
            sys.exit(f"{exc} (TMPDIR names the folder it's written in before it's moved "
                     "into the project). Nothing was unpacked.")
        inputs = [cut.path]
    try:
        site = sitesource.load(inputs, work)
    except sitesource.TooMuch as exc:
        # A web archive's records are counted as they're read, held to
        # the limits a zip is held to here.
        sys.exit(f"{exc}, more than an unpacker takes. Nothing was unpacked.")
    except sitesource.Unreadable as exc:
        sys.exit(f"{exc}. Nothing was unpacked.")
    except sitesource.Unwritten as exc:
        sys.exit(f"{exc} (TMPDIR names the folder a web archive's resources are written "
                 "in before they're moved into the project). Nothing was unpacked.")
    if not site.pages:
        sys.exit("No saved pages found.")
    for page in site.pages.values():
        try:
            page.root = hp.parse(page.text)
        except hp.Unread as why:
            sys.exit(f"{page.url} can't be read: {why}. Nothing was unpacked.")
        # Before a profile or the menus take anything out of the tree.
        page.properties = meta_properties(page.root)
    placed = Placed(out, args.part, inputs[0] if len(inputs) == 1 else None,
                    "site", options, from_run=args.from_run,
                    made_from=args.inputs[0] if cut else None)
    if cut:
        placed.copy_said = (f"a copy of {projectpaths.shown(args.inputs[0])} without the "
                            "requests its browser sent, the cookies its responses set or "
                            "carried, or a record holding a token"
                            + (", the value of one of its cookies overwritten in the "
                               f"content of {cut.in_bodies} response(s)"
                               if cut.blank and cut.in_bodies else "")
                            + " (unpack-report.csv, upstream-copy)")
    if args.part and len(args.inputs) > 1:
        placed.unrecorded = ("More than one input was given, so the part's from, which "
                             "names one file, isn't written.")
    notes = list(site.notes)
    read_notes = len(site.notes)
    keep_hosts = set(THIRD_PARTY) | set(args.third_party)

    profile = next((p for p in sitesource.PROFILES
                    if p["name"] == args.profile), None) or \
        sitesource.detect_profile([p.text for p in site.pages.values()])
    sitesource.page_names(site, leaf=profile.get("names") == "leaf")
    for url in site.unwrapped:
        if url in site.pages:
            notes.append((site.pages[url].name + ".html", "apps-script",
                          "a Google Apps Script page: the author's own HTML, "
                          "read from the wrapper's goog.script.init"))
    notes.append(("site", "profile",
                  f"{profile['name']}: "
                  + ("named with --profile" if args.profile else
                     "recognized from the pages" if profile["detect"]
                     else "no generator recognized; main, then article, "
                          "then body")
                  + f"; {site.kind}; parsed with {backend}"))

    titles, languages, math_lost = {}, {}, []
    for url, page in site.pages.items():
        title = next((hp.text_of(e) for e in page.root.iter()
                      if hp.local(e.tag) == "title"), "") or page.name
        titles[url] = title
        languages[page.root.get("lang") or ""] = \
            languages.get(page.root.get("lang") or "", 0) + 1
        if re.search(r'class="MathJax(_Display)?"|<mjx-container', page.text) \
                and not re.search(r'type="math/(tex|mml)|<math[\s>]',
                                  page.text):
            math_lost.append(page.name + ".html")
    book_title, titles = split_titles(titles)
    # A title that ends with the site's own name (og:site_name, "OER
    # Commons") loses it: the site isn't the page.
    for url, page in site.pages.items():
        name = page.properties.get("og:site_name")
        if not name:
            continue
        for sep in SEPARATORS:
            if titles[url].endswith(sep + name) and \
                    len(titles[url]) > len(sep + name):
                titles[url] = titles[url][:-len(sep + name)].strip()

    # A profile may read the book itself (its order, the pages its scripts
    # draw, what they do to every page); otherwise the order comes from
    # the menus, so it is read before any is removed.
    book = None
    if profile.get("book") and not args.whole_pages:
        book = importlib.import_module(profile["book"]).read(site, titles, notes)
    if book:
        entries = []
        titles.update(book.titles)
        notes.append(("site", "order", "from the pages' listings, from "
                      f"{site.pages[book.root].name}.html down"))
        for url, kind in book.generated.items():
            notes.append((site.pages[url].name + ".html", "generated",
                          f"drawn by the site's script; the run writes it "
                          f"(generate: {kind})"))
        for url, why in book.left_out.items():
            notes.append((site.pages[url].name + ".html", "left-out", why))
        for url in book.made:
            notes.append((site.pages[url].name + ".html", "made-from-data",
                          "drawn by the site's script; made from the data it "
                          "fetches, which the archive holds"))
        contents = book.contents()
        for url in list(book.left_out) + list(book.generated):
            site.pages.pop(url, None)
    else:
        entries, how = sitesource.order(site, titles)
        notes.append(("site", "order", how))

    # Authors: the profile's element (Scribble writes them as a paragraph
    # on the contents page), else <meta name="author">, from the first
    # page that has either.
    authors = list(book.authors) if book else []
    ordered = [e[2] for e in entries] + list(site.pages)
    for url in ([] if authors else ordered):
        root = site.pages[url].root
        found = [hp.text_of(e) for s in profile.get("authors", [])
                 for e in hp.select(root, s)]
        found += [e.get("content", "") for e in root.iter()
                  if hp.local(e.tag) == "meta"
                  and (e.get("name") or "").lower() == "author"]
        for text in found:
            for name in re.split(r",\s*(?:and\s+)?|(?<!\s)\s+and\s+", text):
                if name.strip() and name.strip() not in authors:
                    authors.append(name.strip())
        if authors:
            break
    for name in math_lost:
        notes.append((name, "math-lost",
                      "equations are here only as MathJax's rendering; the "
                      "TeX they were written in isn't in the save"))

    os.makedirs(out, exist_ok=True)
    used, missing, markup, transformed, formulas = set(), [], {}, {}, 0
    tally = mathjaxtex.Tally(notes)
    lines, capped = {}, []
    for url, page in site.pages.items():
        root = page.root
        if not args.whole_pages:
            content = None
            for selector in profile["content"]:
                found = hp.select(root, selector)
                if found:
                    content = found[0]
                    break
            if content is None:
                content = root
                notes.append((page.name + ".html", "no-content-region",
                              "the profile's content selectors found "
                              "nothing; the whole page is kept"))
            # What the page's own <style> sets on a line of its own,
            # before the <style> goes (lib/pagestyles.py).
            over = []
            lined = pagestyles.own_lines(root, content, over)
            if lined:
                lines[page.name] = lined
            if over:
                capped.append(page.name)
            parent_of = hp.parents(content)
            doomed = [e for selector in profile["chrome"]
                      for e in hp.select(content, selector) if e is not content]
            doomed += [e for e in content.iter()
                       if hp.local(e.tag) in ("style", "link", "noscript")
                       or (hp.local(e.tag) == "script" and not
                           sitesource.MATH_SCRIPT.search(e.get("type") or ""))]
            hp.drop_all(doomed, parent_of)
            # The profile's chapter heading is the page's title.
            if profile.get("title"):
                for heading in hp.select(content, profile["title"])[:1]:
                    heading.tag = "h1"
            if sitesource.USES_MATHJAX.search(page.text):
                formulas += sitesource.mathjax_math(content)
            if profile.get("transform"):
                changed = getattr(sitesource, profile["transform"])(content)
                for kind, count in changed.items():
                    transformed[kind] = transformed.get(kind, 0) + count
            if book:
                book.transform(page, content)
            elif sitesource.USES_MATHJAX.search(page.text):
                # What MathJax reads in a formula and the import doesn't
                # (\label, \ce), as the page's MathJax reads it.
                mathjaxtex.read_page(page.name + ".html", content, tally,
                                     mathjaxtex.tags_of(page.text))
            # <a name="x"> with no href: an anchor Pandoc's reader drops.
            # Ids and fragments take one form (see fragment_id).
            for element in content.iter():
                if hp.local(element.tag) == "a" and element.get("name") \
                        and not element.get("href"):
                    if not element.get("id"):
                        element.set("id", element.get("name"))
                    del element.attrib["name"]
                    element.tag = "span"
                if element.get("id"):
                    element.set("id", sitesource.fragment_id(element.get("id")))
                if (element.get("href") or "").startswith("#"):
                    element.set("href", "#" + sitesource.fragment_href(
                        element.get("href")[1:]))
            page.root = content
        sitesource.rewrite(site, page, keep_hosts, None, used, missing)
        if args.whole_pages:
            markup[url] = "<!DOCTYPE html>\n" + hp.serialize(root)
        else:
            inner = hp.serialize(page.root, inner=True)
            if hp.local(page.root.tag) not in ("main",):
                inner = inner
            language = root.get("lang") or ""
            markup[url] = (
                "<!DOCTYPE html>\n<html" + (f' lang="{language}"' if
                                            language else "") + ">\n"
                "<head>\n<meta charset=\"utf-8\">\n<title>"
                + hp._escape_text(titles[url]) + "</title>\n</head>\n"
                "<body>\n<main>\n" + inner + "\n</main>\n</body>\n</html>\n")

    if formulas:
        notes.append(("site", "mathjax-tex",
                      f"{formulas} formula(s) written as TeX the run reads "
                      "as math; a browser's save has only the rendering"))
    notes += tally.summary()
    for kind, count in sorted(transformed.items()):
        if count:
            notes.append(("site", "table-" + kind,
                          f"{count} {profile['name']} table(s) of this kind "
                          "rewritten as what they are"))
    names = sitesource.resource_names(site, used)
    notes += [n for n in site.notes[read_notes:] if n[1] in (
        "extension-corrected", "data-picture-left", "data-picture-unread", "name-changed")]
    for name, count in sorted(lines.items()):
        notes.append((name + ".html", "stylesheet-line",
                      f"{count} element(s) the page's own styles set on a "
                      "line of its own (its <style>, or a flex or grid "
                      "container's), kept on it"))
    for name in sorted(capped):
        notes.append((name + ".html", "stylesheet-capped",
                      "the page's own styles were matched against its elements "
                      f"until {pagestyles.MAX_CHECKS:,} checks; those after kept "
                      "their own style alone"))
    for name, count in sorted(site.data_pictures.items()):
        notes.append((name + ".html", "data-picture",
                      f"{count} picture(s) given as data: addresses, written "
                      "to assets/ as files"))
    for key, relative in names.items():
        path = P(out).source(*relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        site.write_resource(key, path)
    for url, page in site.pages.items():
        with open(P(out).source(page.name + ".html"), "w",
                  encoding="utf-8") as fh:
            fh.write(sitesource.finish_references(markup[url], names))

    counted = {}
    for where, kind, target in missing:
        counted.setdefault((kind, target), []).append(where)
    for (kind, target), pages in sorted(counted.items()):
        notes.append((pages[0], kind, f"{target} (from {len(pages)} page(s))"))

    by_url = {url: page.name for url, page in site.pages.items()}
    if book:
        tree, named = contents, set()

        def collect(nodes):
            for node in nodes:
                named.add(node.get("page"))
                collect(node.get("items") or [])
        collect(tree)
    else:
        outline = [(depth, title, url, "") for depth, title, url in entries]
        tree, named = contents_tree(outline, by_url, notes)
    unnamed = [p.name for u, p in site.pages.items() if p.name not in named]
    for name in unnamed:
        notes.append((name + ".html", "not-in-menu",
                      "no menu names this page; listed at the end of "
                      "contents"))
    host = urlsplit(next(iter(site.pages))).netloc
    # The book's own name: the suffix every page's title shares, or what
    # the first page says it is (og:title), or the first entry's title.
    og = ""
    for url in [e[2] for e in entries] + list(site.pages):
        if "og:title" in site.pages[url].properties:
            og = site.pages[url].properties["og:title"]
            break
    title = (book.title if book else "") or book_title or og or (
        titles.get(entries[0][2]) if entries else "") or host
    language = max(languages, key=languages.get) or "en"
    meta = {"title": [title], "language": [language], "creator": authors,
            "identifier": [book.identifier if book else host + site.root]}
    if book and book.description:
        meta["description"] = [book.description]
    if book:
        notes += book.summary(profile["name"])
    if not args.whole_pages:
        placed.write_project(project_yaml("unpack-site.py", meta, tree, {}, unnamed,
                                          title))
    # A browser's archive may hold its maker's sign-ins: counted, never
    # copied out (docs/making-warcs.md), and counted in the archive itself
    # where the part was unpacked from a copy without them.
    if cut:
        site.held[cut.label] = cut.held
        notes.append(("upstream/" + cut.name, "upstream-copy", cut.row()))
    held = {name: count for name, count in site.held.items() if count}
    for name in sorted(held):
        notes += held[name].notes(name)
    write_report(P(out).report("unpack-report.csv"), notes, P(out).top())
    summarize(notes, out, len(site.pages), placed)
    print(f"{len(names)} resource(s) under {placed.where}/assets/, each once.")
    if held:
        # On standard error, one line, which a run passes on (convert.py's
        # pass_on) when it unpacks the part on its first run.
        print(held_warning(held, placed, cut), file=sys.stderr)
    return 0


if __name__ == "__main__":
    # Started by a run: the programs it starts get the run's processor
    # time (lib/limits.py).
    import limits
    limits.inherit()
    try:
        import unpacking
        sys.exit(limits.held(main, unpacking.take_out))
    except KeyboardInterrupt:
        sys.exit(130)       # stopped by the person: no traceback
    finally:
        for folder in TEMPORARY:
            shutil.rmtree(folder, ignore_errors=True)

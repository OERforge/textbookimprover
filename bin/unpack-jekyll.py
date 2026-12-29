#!/usr/bin/env python3
"""
unpack-jekyll.py -- turn a Jekyll site's Markdown source into a book
directory convert.py can convert.

    python3 unpack-jekyll.py textbook/ -o cs168-md

A Jekyll book (just-the-docs is the usual theme) keeps a page per .md in
directories of their own, orders them in each page's front matter
(parent, grand_parent, nav_order), and writes a little Markdown Pandoc
reads differently. The directory this writes has:

  - one .md per page, flat, named from its path the way unpack-site.py
    names the saved page for the same URL (end-to-end/dhcp.md is
    end-to-end-dhcp.md, intro/index.md is intro-index.md), so the two
    routes to one book can be compared page by page;
  - in each: the front matter reduced to its title, and the body read
    with Pandoc and written back as Pandoc's Markdown, changed on the
    way through: kramdown's attribute lists ({: .blue}), which Pandoc
    would print, removed before it reads the page, never on a line of a
    code block as Pandoc's own CommonMark reader places them;
    kramdown's inline math ($$x$$ inside a sentence, which Pandoc reads
    as display math) made inline; the paths in links, images, and raw
    HTML, from the site's root (/assets/x.png, /routing/bgp.html) or from
    the page's own folder (dhcp.html, ../index.html, figures/x.png), made
    to lead from the flat directory. Those two are made on Pandoc's
    document tree, where code of every kind (a code span, a fenced block,
    an indented block) is an element neither looks inside: a textbook
    about the web shows <img src="/logo.png"> as an example. A path as
    Jekyll's Liquid gives it ({% link routing/bgp.md %}, {{ "/x.png" |
    relative_url }}, {{ site.baseurl }}/x.png) is put as the path it
    stands for before Pandoc reads the page, outside its code blocks. Raw
    HTML is otherwise left for convert.py, which reads it as HTML when the
    page is read (markdown-html.lua);
  - the files those pages use, where they were;
  - project.yaml: the site's title and language from _config.yml, and
    contents from the front matter's tree.

The source is read, never written.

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
import hashlib
import json
import os
import posixpath
import re
import shutil
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lib"))
import pandocrun  # noqa: E402
import projectpaths  # noqa: E402

P = projectpaths.of
try:
    import yaml
    import filekinds
    import limits
    import unpacking
    from names import cut_stem, safe_stem, told_apart
    from oerconfig import safe_load
    import bags
    from unpacking import (CONTENTS_DEPTH, INSTRUCTION_WHY, SETTINGS_NAME, Placed,
                           add_part_option, say_lost, settings_names, write_file,
                           write_report, summarize)
except ImportError as exc:
    sys.exit(f"Cannot find the library ({exc}). It should be in a lib/ "
             "directory beside bin/, and PyYAML must be installed.")

SKIP_DIRS = {"_site", "_includes", "_layouts", "_sass", "vendor",
             "node_modules", ".git", ".github", ".jekyll-cache"}
SKIP_FILES = {"README.md", "LICENSE.md", "CONTRIBUTING.md", "CHANGELOG.md"}
# The closing --- may end the file: a section's page is often nothing
# but its front matter.
FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
ATTRIBUTE_LIST = re.compile(r"^\s*\{:[^}]*\}\s*$")
RAW_PATH = re.compile(r"""(\b(?:src|href|poster)\s*=\s*["'])([^"']+)(["'])""", re.I)
# An address of its own, with a scheme or a server, not a path in the site.
ELSEWHERE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|//")
# The ways a page gives a path through Jekyll's Liquid: the link tag, with
# a file's path from the site's top; a path through one of its two URL
# filters; and the site's own address before a path.
LINK_TAG = re.compile(r"\{%-?\s*link\s([^%{}\n]+)%\}")
URL_FILTER = re.compile(r"""\{\{-?\s*(["'])([^"'{}|\n]*)\1\s*\|\s*(?:relative|absolute)_url\s*-?\}\}""")
SITE_ADDRESS = re.compile(r"(?:\{\{-?\s*site\.(?:base)?url\s*-?\}\})+(\{[%{]|/?)")


def pandoc(arguments, text):
    result = pandocrun.captured(pandocrun.PANDOC + arguments, text)
    if result.returncode != 0:
        sys.exit("pandoc failed: " + projectpaths.pandoc_said(result.stderr.strip(), result.args))
    return result.stdout


def _text(inlines):
    out = []
    for node in inlines:
        kind = node.get("t")
        if kind == "Str":
            out.append(node["c"])
        elif kind in ("Space", "SoftBreak", "LineBreak"):
            out.append(" ")
        else:
            return None                    # anything else isn't a plain {: }
    return "".join(out)


def tree_of(arguments, text):
    """Pandoc's JSON of text, read with arguments; pandocrun.TooDeep where
    it nests deeper than the walks here go, which call themselves at each
    level: 600 block quotes, a kilobyte, stopped the unpacking at Python's
    limit with a traceback."""
    return pandocrun.loads(pandoc(arguments, text))


def code_lines(text):
    """The lines of text that are code blocks, as Pandoc's CommonMark
    reader places them (with sourcepos, each block carries its own line
    range; an end at column 1 is the start of the line after). Fenced and
    indented blocks alike, in a list or out."""
    doc = tree_of(["-f", "commonmark_x+sourcepos", "-t", "json"], text)
    lines = set()

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "CodeBlock":
                spans = [v for k, v in node["c"][0][2] if k == "data-pos"]
                m = re.match(r"(\d+):\d+-(\d+):(\d+)", spans[-1]) \
                    if spans else None
                if m:
                    first, last, column = map(int, m.groups())
                    lines.update(range(first, last + (column > 1)))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(doc["blocks"])
    return lines


def liquid_paths(line, counts):
    """A line of a page with each path Jekyll's Liquid gives in it put as
    the path from the site's top that it stands for, as Jekyll puts it
    before the page is read as Markdown. A line that says what's in it is
    no Liquid ({% raw %}) is left."""
    if "{" not in line or "raw" in line and re.search(r"\{%-?\s*(?:end)?raw\b", line):
        return line

    def rooted(path):
        counts["liquid"] += 1
        return "/" + path.strip().lstrip("/")
    # The site's address before a tag that gives a path from the root is
    # part of that one path.
    line = SITE_ADDRESS.sub(
        lambda m: m.group(1) if m.group(1).startswith("{") else rooted(""), line)
    line = LINK_TAG.sub(lambda m: rooted(m.group(1).strip().removesuffix("-")), line)
    return URL_FILTER.sub(lambda m: rooted(m.group(2)), line)


def prepared(text, counts):
    """A page's text as Pandoc is given it. kramdown's attribute lists, a
    line of their own each ({: .blue}), are removed before Pandoc reads
    the page. It has to be before: one on the
    line above a blockquote applies to the quote in kramdown, and Pandoc,
    which doesn't know them, reads that line and the quote's > lines as
    one paragraph of text, so the quote is gone from the tree. And a path
    in Jekyll's Liquid is put as what it stands for (liquid_paths), since
    Pandoc reads [a link]({{ "/x.html" | relative_url }}) as words. A line
    inside a code block is never touched."""
    skip = code_lines(text)
    kept = []
    for number, line in enumerate(text.split("\n"), 1):
        if number not in skip and ATTRIBUTE_LIST.match(line):
            counts["attribute-list"] += 1
            continue
        kept.append(line if number in skip else liquid_paths(line, counts))
    return "\n".join(kept)


def fix_tree(node, lead, counts):
    """The kramdown fixes, made on Pandoc's document tree. Code and
    CodeBlock hold strings, not elements, so nothing here reaches into
    code; a Math, a Link, an Image, or raw HTML is never inside one.
    lead(target) is where a link leads from the flat directory."""
    def led(target):
        new = lead(target)
        if new != target:
            counts["path" if target.startswith("/") else "relative-path"] += 1
        return new
    if isinstance(node, list):
        for item in node:
            if isinstance(item, dict) and item.get("t") in ("Para", "Plain"):
                inlines = item["c"]
                if any(n.get("t") not in ("Math", "Space", "SoftBreak")
                       for n in inlines):
                    for n in inlines:
                        if n.get("t") == "Math" and \
                                n["c"][0]["t"] == "DisplayMath":
                            n["c"][0] = {"t": "InlineMath"}
                            counts["inline-math"] += 1
            fix_tree(item, lead, counts)
    elif isinstance(node, dict):
        kind = node.get("t")
        if kind in ("Link", "Image"):
            node["c"][2][0] = led(node["c"][2][0])
        elif kind in ("RawInline", "RawBlock") and node["c"][0] == "html":
            node["c"][1] = RAW_PATH.sub(
                lambda m: m.group(1) + led(m.group(2)) + m.group(3), node["c"][1])
        for value in node.values():
            if isinstance(value, (list, dict)):
                fix_tree(value, lead, counts)


def page_name(relative):
    """The same rule unpack-site.py applies to a page's URL path; one too
    long for a file's name, a page some folders down, is cut, and told
    from another by its path's digest."""
    stem = re.sub(r"\.(md|markdown)$", "", relative).replace("/", "-")
    return cut_stem(safe_stem(stem) or "page", ".md",
                    hashlib.sha256(relative.encode("utf-8", "surrogateescape")).hexdigest()[:8])


class Places:
    """Where each page and file of the site is in the flat directory, for
    a link in one of its pages: pages, each with its path (relative), its
    front matter (meta), and the name it's written under; files, the paths
    of the files that are copied; permalink, the site's own setting."""

    def __init__(self, pages, files, permalink=None):
        self.names = {p["relative"]: p["name"] for p in pages}
        self.files = files
        self.pretty = isinstance(permalink, str) and (
            permalink == "pretty" or permalink.endswith("/"))
        # A page that says its own address is linked by it.
        self.addresses = {}
        for page in pages:
            address = self.address(page)
            if address:
                self.addresses.setdefault(re.sub(r"\.html$", "", address).strip("/"),
                                          page["name"])

    @staticmethod
    def address(page):
        """The address a page's front matter gives it, or None."""
        address = page["meta"].get("permalink")
        return address if isinstance(address, str) and address.startswith("/") \
            and ":" not in address else None

    def folders(self, page):
        """The folders a path in a page may be from: its address's, which
        is what a browser reads it from, and its file's, which is what one
        that names a source (other.md) is from."""
        own = posixpath.dirname(page["relative"])
        address = self.address(page)
        if address:
            first = address.rpartition("/")[0].strip("/")
        elif self.pretty and posixpath.splitext(posixpath.basename(page["relative"]))[0] != "index":
            first = posixpath.splitext(page["relative"])[0]     # /routing/bgp/
        else:
            first = own
        return [first] if first == own else [first, own]

    def page_at(self, path):
        """The name of the page at a path from the site's top, or None."""
        stem = re.sub(r"\.html$", "", path)
        for candidate in (path, *(name + ending
                                  for name in (path, posixpath.join(path, "index"), stem)
                                  for ending in (".md", ".markdown"))):
            if candidate in self.names:
                return self.names[candidate]
        return self.addresses.get(stem)

    def lead(self, target, page):
        """target, a link's or a picture's in page, as it leads from the
        flat directory: a page's flat name, or a file's path from the
        site's top, where it's copied to. One from the site's root that's
        neither keeps its path from there. Anything else is as it was: an
        address elsewhere, and a path that's nothing of the site's, which
        a run names."""
        if ELSEWHERE.match(target):
            return target
        path, hash_, fragment = target.partition("#")
        path, mark, query = path.partition("?")
        tail = mark + query + hash_ + fragment
        if not path:
            return target
        if path.startswith("/"):
            bare = path.strip("/")
            name = self.page_at(bare) or self.page_at(urllib.parse.unquote(bare))
            return (name + ".html" if name else bare or ".") + tail
        for folder in self.folders(page):
            joined = posixpath.normpath(posixpath.join(folder, path))
            joined = "" if joined == "." else joined
            plain = urllib.parse.unquote(joined)
            name = self.page_at(joined) or self.page_at(plain)
            if name:
                return name + ".html" + tail
            if joined in self.files or plain in self.files:
                return joined + tail
        return target


def tree_from_front_matter(pages):
    """just-the-docs' navigation: top-level pages by nav_order, a page's
    children those whose parent is its title (and grand_parent its
    parent's), a page with children a group opened by itself."""
    def order(p):
        n = p["meta"].get("nav_order")
        return (0 if isinstance(n, (int, float)) else 1,
                n if isinstance(n, (int, float)) else 0, p["title"])

    # The pages under each title, found once: looked for among them all
    # for each page, a stranger's thousands cost the square of their number.
    under = {}
    for p in pages:
        parent = p["meta"].get("parent")
        if isinstance(parent, str):
            under.setdefault(parent, []).append(p)

    def children(title, parent=None):
        return sorted((p for p in under.get(title, ()) if parent is None
                       or p["meta"].get("grand_parent") in (None, parent)), key=order)

    # Each page placed once, and no deeper than CONTENTS_DEPTH: a page
    # whose parent is its own title, or many titled alike, made a page its
    # own child, again without end, and front matter can chain pages as
    # deep as it likes. A page not placed is said below, as one no
    # nav_order or parent places.
    placed = set()

    def node(p, parent=None, depth=1):
        placed.add(id(p))
        kids = [k for k in children(p["title"], parent) if id(k) not in placed] \
            if depth < CONTENTS_DEPTH else []
        placed.update(id(k) for k in kids)
        if not kids:
            return {"page": p["name"], "title": p["title"]}
        return {"title": p["title"],
                "items": [{"page": p["name"], "title": p["title"]}]
                + [node(k, p["title"], depth + 1) for k in kids]}
    top = sorted((p for p in pages if not p["meta"].get("parent")
                  and not p["meta"].get("nav_exclude")), key=order)
    return [node(p) for p in top]


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Turn a Jekyll site's Markdown source into a book "
                    "directory: flat pages, relative paths, contents from "
                    "the front matter.")
    parser.add_argument("source", help="the folder of the Jekyll site's sources")
    parser.add_argument("-o", "--output", required=True,
                        help="the folder to write the project in")
    add_part_option(parser)
    args = parser.parse_args()
    # Run by hand, the limits a run gives its programs, before anything is
    # read: what it's given may be anyone's (lib/limits.py).
    limits.by_hand(args, by_run=args.from_run, inside=unpacking.started_inside(args),
                   undone="Nothing was unpacked.")
    src, out = os.path.abspath(args.source), args.output
    if not os.path.isdir(src):
        sys.exit(f"{args.source} isn't a folder: a Jekyll site's sources are one.")
    if os.path.islink(os.path.join(src, "_config.yml")):
        sys.exit(f"{args.source}'s _config.yml is a link, which could lead to "
                 "a file that isn't the site's. Put the file itself there. "
                 "Nothing was unpacked.")
    # Read in a sandbox, by hand and in a run (unpacking.confined).
    code = unpacking.confined(__file__, args, [args.source], out)
    if code is not None:
        return code
    config = {}
    if os.path.isfile(os.path.join(src, "_config.yml")):
        try:
            with open(os.path.join(src, "_config.yml"), encoding="utf-8") as fh:
                config = safe_load(fh) or {}
        except yaml.YAMLError as exc:
            sys.exit(projectpaths.lines(
                f"{args.source}'s _config.yml isn't valid YAML:",
                projectpaths.passed_on(f"  {exc}"), "Nothing was unpacked."))
        except OSError as exc:
            sys.exit(f"{args.source}'s _config.yml can't be read ({exc}). Nothing was "
                     "unpacked.")
        if not isinstance(config, dict):
            config = {}
    placed = Placed(out, args.part, src, "jekyll", from_run=args.from_run)

    pages, notes, unread = [], [], {}
    for directory, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS
                         and not d.startswith("."))
        # A link is never read, a page's or a folder's: it could lead to a
        # file of the machine's that isn't the site's, and the copy kept in
        # upstream/ has none, so a later unpacking wouldn't have it either.
        for name in sorted(files) + dirs:
            if os.path.islink(os.path.join(directory, name)):
                notes.append((os.path.relpath(os.path.join(directory, name), src)
                              .replace(os.sep, "/"), "link",
                              "a link, which could lead outside the site; "
                              "left out"))
        dirs[:] = [d for d in dirs
                   if not os.path.islink(os.path.join(directory, d))]
        # Nor is a pipe or a device, a page's name or any other: a pipe
        # nobody writes to is read without end, and a copy of one stops
        # the copying (filekinds.special).
        for name in sorted(files):
            path = os.path.join(directory, name)
            if not os.path.islink(path) and filekinds.special(path):
                notes.append((os.path.relpath(path, src).replace(os.sep, "/"), "not-a-file",
                              filekinds.special(path).removeprefix("it's ") + "; left out"))
        for name in sorted(files):
            if not name.endswith((".md", ".markdown")) or name in SKIP_FILES:
                continue
            path = os.path.join(directory, name)
            if os.path.islink(path) or filekinds.special(path):
                continue
            relative = os.path.relpath(path, src).replace(os.sep, "/")
            # A page of a name a coding assistant reads (CLAUDE.md) isn't
            # read, as the files a page uses aren't copied (below): it
            # would be written under it at the part's top, and its folder
            # isn't copied to upstream/ with it (unpacking.copy_folder).
            if bags.instruction_file(relative):
                notes.append((relative, SETTINGS_NAME, INSTRUCTION_WHY + "; left out"))
                continue
            try:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeError) as exc:
                unread[relative] = f"{relative} can't be read ({exc})"
                notes.append((relative, "unreadable-page", unread[relative] + "; left out"))
                continue
            m = FRONT.match(text)
            if not m:
                notes.append((relative, "no-front-matter",
                              "not a page of the site; left out"))
                continue
            try:
                meta = safe_load(m.group(1)) or {}
            except yaml.YAMLError:
                meta = None
            if not isinstance(meta, dict):
                notes.append((relative, "front-matter-unread",
                              "its front matter isn't a YAML mapping; left out"))
                continue
            pages.append({"relative": relative, "name": page_name(relative),
                          "meta": meta, "body": text[m.end():],
                          "title": str(meta.get("title") or page_name(relative))})
    # The name each page is written under is made here, from its path, so
    # the rule for a file's name is asked of it too, as it's asked of the
    # path above and of the files a page uses below (bags.written_stem):
    # CLAUDE.markdown, and GEMINI?.md, whose "?" a page's name loses, were
    # each written as one of those names (measured, 2026-12-19). Such a
    # page gets another name, and the links to it follow, where a page
    # whose own file has the name is left out.
    taken, numbers = {p["name"] for p in pages}, {}
    for page in pages:
        name, why = bags.written_stem(page["name"], ".md", taken, numbers=numbers)
        if why:
            notes.append((page["relative"], "name-changed", f"{why}: {name}.md"))
            taken.add(name)
            page["name"] = name
    # Two pages can come to one name (sec/page.md and sec-page.md, or
    # page.md and page.markdown), and the second was written over the first,
    # which was then in the book nowhere (measured, 2026-12-25). The first
    # as the site's folders are read, its top before the rest, keeps the
    # name, and the other gets a number after it, as the other unpackers
    # tell two apart. Compared without case, which a disk may not tell apart.
    given, numbers, owners = set(), {}, {}
    for page in pages:
        name = told_apart(page["name"], given, numbers, fold=str.lower)
        if name != page["name"]:
            notes.append((page["relative"], "name-changed",
                          "written under another name, since "
                          f"{owners[page['name'].lower()]} comes to the same one: {name}.md"))
            page["name"] = name
        owners[name.lower()] = page["relative"]

    # The files the pages use: everything outside the skipped directories
    # that isn't a page or the site's own machinery, or a name a program
    # run in the part's folder may take for its own settings: a dot file,
    # as a dot folder (a .git file names a repository's folder to Git as a
    # .git folder is one), and a HEAD that makes its folder a repository
    # to Git (unpacking.settings_names).
    copies = []
    for directory, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS
                   and not d.startswith(".")
                   and not os.path.islink(os.path.join(directory, d))]
        for name in files:
            if name.startswith(".") or name.endswith(
                    (".md", ".markdown", ".yml", ".yaml", ".gemspec",
                     ".lock")) or name in ("Gemfile", "CNAME"):
                continue
            path = os.path.join(directory, name)
            if os.path.islink(path) or filekinds.special(path):
                continue    # reported above, with the pages
            # A Jekyll page written in HTML (404.html) is the site's, not
            # the book's: it begins with front matter.
            if name.endswith((".html", ".htm")):
                with open(path, "rb") as fh:
                    if fh.read(3) == b"---":
                        continue
            copies.append((path, os.path.relpath(path, src).replace(os.sep, "/")))
    refused = settings_names([relative for _, relative in copies])
    places = Places(pages, {relative for _, relative in copies if relative not in refused},
                    config.get("permalink"))

    counts = {"attribute-list": 0, "inline-math": 0, "path": 0, "relative-path": 0, "liquid": 0}
    # Every page read before anything is written, so a page that can't be
    # read leaves nothing behind.
    bodies = []
    for page in pages:
        try:
            tree = tree_of(["-f", "markdown", "-t", "json"],
                           prepared(page["body"], counts))
        except pandocrun.TooDeep:
            sys.exit(f"{projectpaths.shown(page['relative'])} nests more than "
                     f"{pandocrun.MAX_JSON_DEPTH} levels deep as Pandoc reads it, deeper than a "
                     "book's pages nest and than this unpacker reads. Nothing was unpacked.")
        fix_tree(tree["blocks"], lambda target: places.lead(target, page), counts)
        bodies.append(pandoc(["-f", "json", "-t", "markdown", "--wrap=none"],
                             json.dumps(tree)))
    os.makedirs(out, exist_ok=True)
    for page, body in zip(pages, bodies):
        front = yaml.safe_dump({"title": page["title"]}, allow_unicode=True,
                               sort_keys=False)
        # Through the one way an unpacker writes a part's file, which
        # follows no link and refuses a name the rule above didn't see.
        write_file(out, page["name"] + ".md",
                   ("---\n" + front + "---\n\n" + body).encode("utf-8"))
    for kind, label in (("inline-math", "kramdown inline formula(s) made "
                         "inline"), ("attribute-list", "kramdown attribute "
                         "list(s) removed"), ("path", "root-relative "
                         "path(s) made relative"),
                        ("relative-path", "path(s) from a page's own folder "
                         "made to lead from the part's"),
                        ("liquid", "path(s) in Jekyll's Liquid put as the "
                         "path each stands for")):
        if counts[kind]:
            notes.append(("site", kind, f"{counts[kind]} {label}"))

    for path, relative in copies:
        if relative in refused:
            notes.append((relative, SETTINGS_NAME, refused[relative]))
            continue
        dest = P(out).source(*relative.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(path, dest, follow_symlinks=False)

    tree = tree_from_front_matter(pages)
    project = {"project": {
        "identifier": re.sub(r"[^A-Za-z0-9._-]+", "-",
                             str(config.get("url") or config.get("title")
                                 or "book")).strip("-") or "book",
        "title": str(config.get("title") or os.path.basename(src)),
        "language": str(config.get("lang") or "en"),
        "contents": tree}}
    placed.write_project("# Written by unpack-jekyll.py from " + src + "; yours to "
                         "edit.\n" + yaml.safe_dump(project, allow_unicode=True,
                                                    sort_keys=False, width=1000))
    named = set()

    def collect(nodes):
        for n in nodes:
            if "page" in n:
                named.add(n["page"])
            collect(n.get("items", []))
    collect(tree)
    for page in pages:
        if page["name"] not in named:
            notes.append((page["name"] + ".md", "not-in-navigation",
                          "no nav_order or parent places it"))
    write_report(P(out).report("unpack-report.csv"), notes, P(out).top())
    say_lost(unread)
    summarize(notes, out, len(pages), placed)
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

#!/usr/bin/env python3
"""
man-pages.py -- keep the manual pages' sources current, and build the pages.

    python3 util/man-pages.py                 # rewrite what's generated in man/*.md
    python3 util/man-pages.py --check         # exit 1 if a page is stale or missing
    python3 util/man-pages.py --build DIR     # write DIR/man1/*.1 and DIR/man7/*.7

Each program in bin/ and util/, and tests/run-all.sh, has a manual page
whose source is a Markdown file in man/, textbookimprover-<name>.1.md,
with man/textbookimprover.7.md over them all. The sources are read on
GitHub as they are; the pages man(1) reads are built from them with
Pandoc and aren't kept in the repository.

Two parts of a program's page are written here, from the argument parser
the program itself builds, so a page can't describe an option the program
doesn't take: its SYNOPSIS, and the list under OPTIONS. Each stands
between two comments,

    <!-- generated: options -->
    ...
    <!-- /generated -->

and everything outside them is written by hand and left alone. The list
of pages in man/textbookimprover.7.md is written the same way, from each
page's NAME. A program with no page yet is given one, its NAME and
DESCRIPTION started from the parser's description, to be finished by hand.

A parser is read by starting the program in a process of its own with
parse_args replaced, so nothing past the parser's making runs. A program
that reads its arguments itself (no argparse) has its page written wholly
by hand, and only the page's presence is checked.

--build needs Pandoc. In a source, a
bulleted list whose every item is a first line and at least one more
block is a list of terms and their descriptions, and becomes one in the
built page (a .TP list); a link to another page's source becomes the
page's name alone; and a link to a file in the repository becomes a link
to that file under --docs-url.

Run it after changing a program's options. --check is what run-all.sh
uses to notice when someone forgot; there, a program that stops before
it makes its parser, as one does without a library it needs, has its
page skipped, with a line that says so, where a run that writes stops.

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
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))
import pandocrun  # noqa: E402
import projectpaths  # noqa: E402
import tiversion  # noqa: E402

MAN = os.path.join(ROOT, "man")
PREFIX = "textbookimprover"
OVERVIEW = PREFIX + ".7.md"
DOCS_URL = "https://github.com/OERforge/textbookimprover/blob/main/"

# The folders whose programs have pages, in the order the overview lists
# them, each with the heading it's listed under; and the one program of
# tests/ that has a page.
FOLDERS = [("bin", "Converting, packaging, and checking"),
           ("util", "Utilities"),
           ("tests", "The test suites")]
TESTS = ["run-all.sh"]

OPEN = "<!-- generated: %s -->"
CLOSE = "<!-- /generated -->"
REGION = re.compile(r"<!-- generated: ([a-z]+) -->\n(.*?)<!-- /generated -->", re.S)

# More options than this, and a SYNOPSIS says [options] in their place.
SYNOPSIS_OPTIONS = 8


# ---------------------------------------------------------------- programs

def programs():
    """Every program with a page: (folder, file name), in the overview's
    order."""
    found = []
    for folder, _ in FOLDERS:
        if folder == "tests":
            found += [(folder, name) for name in TESTS]
            continue
        found += [(folder, name) for name in sorted(os.listdir(os.path.join(ROOT, folder)))
                  if name.endswith(".py")]
    return found


def page_name(file_name):
    """The page a program's file has: convert.py's is
    textbookimprover-convert."""
    return PREFIX + "-" + os.path.splitext(file_name)[0]


def source_name(file_name):
    return page_name(file_name) + ".1.md"


# ------------------------------------------------------- reading a parser

class _Parser(Exception):
    """Raised in place of parsing, carrying the parser."""


class Unread(Exception):
    """A program's parser couldn't be read: the program stopped before it
    made one, as one does that lacks a library it needs."""


def _described(path):
    """What the program at PATH's parser takes, as plain data; None for a
    program that builds none. Runs the program's main() as far as its
    first parse_args, so it's called in a process of its own (describe)."""
    with open(path, encoding="utf-8") as handle:
        if "argparse.ArgumentParser(" not in handle.read():
            return None
    import importlib.util

    def stop(self, *args, **kwargs):
        raise _Parser(self)
    argparse.ArgumentParser.parse_args = stop
    argparse.ArgumentParser.parse_known_args = stop
    sys.argv = [path]
    spec = importlib.util.spec_from_file_location("described_program", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.main()
    except _Parser as caught:
        parser = caught.args[0]
    else:
        raise SystemExit("%s: main() returned without parsing its arguments" % path)
    actions = []
    for action in parser._actions:
        if action.help == argparse.SUPPRESS:
            continue
        said = action.help
        if said:
            values = {key: value for key, value in vars(action).items()
                      if value is not argparse.SUPPRESS}
            values["prog"] = parser.prog
            if action.choices is not None:
                values["choices"] = ", ".join(str(choice) for choice in action.choices)
            said = _anywhere(said % values)
        metavar = action.metavar
        if isinstance(metavar, tuple):
            metavar = " ".join(metavar)
        actions.append({
            "options": list(action.option_strings),
            "dest": action.dest,
            "metavar": metavar,
            "nargs": action.nargs,
            "choices": (None if action.choices is None
                        else [str(choice) for choice in action.choices]),
            "required": bool(getattr(action, "required", False)),
            "help": said,
        })
    exclusive = [{"required": bool(group.required),
                  "dests": [action.dest for action in group._group_actions]}
                 for group in parser._mutually_exclusive_groups]
    usage = parser.usage
    if usage:
        usage = usage % {"prog": parser.prog}
    return {"prog": parser.prog, "usage": usage,
            "description": parser.description, "epilog": parser.epilog,
            "actions": actions, "exclusive": exclusive}


def _anywhere(text):
    """TEXT with a path under the home folder written from ~, so a
    default a program makes from it reads the same on every machine."""
    home = os.path.expanduser("~").rstrip(os.sep)
    if not home or home == os.path.dirname(home):
        return text
    return text.replace(home + os.sep, "~" + os.sep)


# What's taken out of a program's environment while its parser is read:
# each says where a person keeps things, and a program may make an
# option's default from it.
PLACES = ("XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME")


def describe(folder, file_name):
    """The parser of a program, read in a process of its own: a program's
    main() may change what it's started in before it parses anything."""
    path = os.path.join(ROOT, folder, file_name)
    if not file_name.endswith(".py"):
        return None
    done = subprocess.run([sys.executable, os.path.abspath(__file__), "--describe", path],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, cwd=ROOT,
                          env={name: value for name, value in os.environ.items()
                               if name not in PLACES
                               and not name.startswith("TEXTBOOKIMPROVER_")})
    marked = [line for line in done.stdout.splitlines() if line.startswith("man-pages: ")]
    if done.returncode != 0 or not marked:
        raise Unread((done.stderr or done.stdout).strip() or "it said nothing")
    return json.loads(marked[-1][len("man-pages: "):])


# ------------------------------------------------------ writing Markdown

def escaped(text):
    """TEXT with the characters Markdown would read as markup escaped, and
    its white space made single spaces."""
    text = " ".join(str(text).split())
    return re.sub(r"([\\`*_\[\]<>&~|])", r"\\\1", text)


def sentence(text):
    """A parser's help as a sentence: a capital first, a period last."""
    text = " ".join(text.split())
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    if text and text[-1] not in ".!?":
        text += "."
    return text


def _value(action):
    """How an action's value is written, in Markdown; "" for a flag."""
    nargs = action["nargs"]
    if nargs == 0:
        return ""
    if action["metavar"]:
        one = "_%s_" % escaped(action["metavar"])
    elif action["choices"]:
        one = "|".join("**%s**" % escaped(choice) for choice in action["choices"])
    else:
        one = "_%s_" % escaped(action["dest"].upper())
    if nargs is None:
        return one
    if nargs == "?":
        return "\\[%s\\]" % one
    if nargs == "*":
        return "\\[%s...\\]" % one
    if nargs == "+":
        return "%s..." % one
    if isinstance(nargs, int):
        return " ".join([one] * nargs)
    return "..."


def term(action):
    """An action as the first line of its entry: every spelling of an
    option with its value, or an argument's name."""
    value = _value(action)
    if not action["options"]:
        return value
    return ", ".join("**%s**%s" % (escaped(option), " " + value if value else "")
                     for option in action["options"])


def _brief(action):
    """An action as SYNOPSIS writes it: one spelling, in brackets unless
    it's required."""
    value = _value(action)
    if not action["options"]:
        return value
    one = "**%s**%s" % (escaped(action["options"][0]), " " + value if value else "")
    return one if action["required"] else "\\[%s\\]" % one


def synopsis(folder, described):
    """The SYNOPSIS of a program, from its parser."""
    name = "**%s/%s**" % (folder, escaped(described["prog"]))
    if described["usage"]:
        rest = described["usage"].split(None, 1)
        if len(rest) < 2:
            return name + "\n"
        # A value's name in capitals, and the word "options", stand for
        # what's typed in their place.
        said = re.sub(r"\b([A-Z][A-Z0-9-]+|options)\b", r"_\1_", escaped(rest[1]))
        return "%s %s\n" % (name, said)
    options = [a for a in described["actions"]
               if a["options"] and a["options"] != ["-h", "--help"]]
    arguments = [a for a in described["actions"] if not a["options"]]
    parts = [name]
    if len(options) > SYNOPSIS_OPTIONS:
        parts += [_brief(a) for a in options if a["required"]]
        parts.append("\\[_options_\\]")
    else:
        grouped = {}
        for group in described["exclusive"]:
            for dest in group["dests"]:
                grouped[dest] = group
        written = set()
        for action in options:
            group = grouped.get(action["dest"])
            if group is None:
                parts.append(_brief(action))
            elif id(group) not in written:
                written.add(id(group))
                among = [a for a in options if a["dest"] in group["dests"]]
                each = " | ".join(_brief(dict(a, required=True)) for a in among)
                parts.append("(%s)" % each if group["required"] else "\\[%s\\]" % each)
    parts += [_brief(a) for a in arguments]
    return " ".join(parts) + "\n"


def options(described):
    """The list under OPTIONS, from a program's parser: its arguments,
    then its options, each a first line and what the parser says of it."""
    actions = described["actions"]
    ordered = [a for a in actions if not a["options"]] + [a for a in actions if a["options"]]
    lines = []
    for action in ordered:
        if action["options"] == ["-h", "--help"]:
            said = "Print the program's own summary of its arguments and options, and stop."
        elif action["help"]:
            said = sentence(escaped(action["help"]))
        else:
            sys.exit("man-pages.py: %s's %s has no help to write its entry from; give it one "
                     "in the program" % (described["prog"],
                                         "/".join(action["options"]) or action["dest"]))
        lines += ["- " + term(action), "", "  " + said, ""]
    if described["epilog"]:
        lines += [sentence(escaped(described["epilog"])), ""]
    return "\n".join(lines)


def started(folder, file_name, described):
    """A page for a program that has none: what can be written from its
    parser, to be finished by hand."""
    name = page_name(file_name)
    said = sentence(escaped(described["description"] or "")) if described else ""
    first = re.split(r"(?<=[.:;]) ", said)[0].rstrip(".:;") if said else "DESCRIBE IN A LINE"
    first = first[0].lower() + first[1:]
    page = ["---", "title: " + name.upper(), "section: 1", "header: TextbookImprover", "---", "",
            "# NAME", "", "%s - %s" % (name, first), "",
            "# SYNOPSIS", ""]
    if described:
        page += [OPEN % "synopsis", CLOSE, ""]
    else:
        page += ["**%s/%s**" % (folder, escaped(file_name)), ""]
    page += ["# DESCRIPTION", "", said or "DESCRIBE.", ""]
    if described:
        page += ["# OPTIONS", "", OPEN % "options", CLOSE, ""]
    page += ["# SEE ALSO", "", "[**%s**(7)](%s)" % (PREFIX, OVERVIEW), ""]
    return "\n".join(page)


# ------------------------------------------------------------- the pages

def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def named(text):
    """What a page's NAME says after its name and hyphen; None where the
    page has no such line."""
    found = re.search(r"^# NAME\n+(\S+) - (.+)$", text, re.M)
    return found.group(2).strip() if found else None


def regenerated(text, parts, where):
    """TEXT with each generated part replaced by parts[its name]."""
    def replace(match):
        if match.group(1) not in parts:
            sys.exit("man-pages.py: %s has a generated part \"%s\", which isn't one this "
                     "program writes there" % (where, match.group(1)))
        return "%s\n%s%s" % (OPEN % match.group(1), parts[match.group(1)], CLOSE)
    return REGION.sub(replace, text)


LINK = re.compile(r"\]\(([^)\s]+)\)")


def dangling(text):
    """The links in a source's text to a file of the repository that
    isn't there: another page's source, or a page of the documentation."""
    missing = []
    for target in LINK.findall(text):
        if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", target) or target.startswith("#"):
            continue
        path = os.path.normpath(os.path.join(MAN, target.partition("#")[0]))
        if not os.path.exists(path) and target not in missing:
            missing.append(target)
    return missing


def overview_list(pages):
    """The list of pages in the overview: under each folder's heading, a
    page's name, linked to its source, and what its NAME says."""
    lines = []
    for folder, heading in FOLDERS:
        lines += ["## " + heading, ""]
        for among, file_name in programs():
            if among != folder:
                continue
            said = named(pages[source_name(file_name)]) or ""
            lines += ["- [**%s**(1)](%s)" % (page_name(file_name), source_name(file_name)), "",
                      "  `%s/%s`: %s." % (folder, file_name, said.rstrip(".")), ""]
    return "\n".join(lines)


def current(lenient=False):
    """Every source as it should be now: {file name: text}, with what's
    wrong that rewriting can't mend, as a list of sentences, the sources
    that aren't there yet, and, when LENIENT, the programs whose parsers
    couldn't be read here, each with why, their sources taken as they
    are; otherwise such a program stops the run."""
    pages, wrong, new, unread = {}, [], [], []
    expected = {OVERVIEW}
    for folder, file_name in programs():
        source = source_name(file_name)
        if source in expected:
            sys.exit("man-pages.py: two programs would share the page %s" % source)
        expected.add(source)
        path = os.path.join(MAN, source)
        try:
            described = describe(folder, file_name)
        except Unread as why:
            if not (lenient and os.path.exists(path)):
                sys.exit(projectpaths.lines(
                    "man-pages.py: couldn't read %s/%s's parser:" % (folder, file_name),
                    projectpaths.passed_on(str(why))))
            unread.append(("%s/%s" % (folder, file_name), str(why).splitlines()[-1]))
            described = None
        if os.path.exists(path):
            text = read(path)
        else:
            text = started(folder, file_name, described)
            new.append(source)
        if described:
            parts = {"synopsis": synopsis(folder, described), "options": options(described)}
            for part in parts:
                if OPEN % part not in text:
                    wrong.append("%s has no generated %s (%s ... %s)"
                                 % (source, part, OPEN % part, CLOSE))
            text = regenerated(text, parts, source)
        if named(text) is None:
            wrong.append("%s has no line under NAME of the form \"%s - what it does\""
                         % (source, page_name(file_name)))
        for heading in ("# NAME", "# SYNOPSIS", "# DESCRIPTION", "# SEE ALSO"):
            if not re.search("^%s$" % re.escape(heading), text, re.M):
                wrong.append("%s has no %s" % (source, heading[2:]))
        if not re.search(r"^title: %s$" % re.escape(page_name(file_name).upper()), text, re.M):
            wrong.append("%s's title isn't %s" % (source, page_name(file_name).upper()))
        pages[source] = text
    overview = os.path.join(MAN, OVERVIEW)
    if os.path.exists(overview):
        text = read(overview)
        if OPEN % "commands" not in text:
            wrong.append("%s has no generated list of pages (%s ... %s)"
                         % (OVERVIEW, OPEN % "commands", CLOSE))
        pages[OVERVIEW] = regenerated(text, {"commands": overview_list(pages)}, OVERVIEW)
    else:
        wrong.append("%s isn't there" % OVERVIEW)
    if os.path.isdir(MAN):
        for name in sorted(os.listdir(MAN)):
            if re.search(r"\.[1-9]\.md$", name) and name not in expected:
                wrong.append("%s is the page of no program in bin/ or util/" % name)
    for name in sorted(pages):
        wrong += ["%s links to %s, which isn't there" % (name, target)
                  for target in dangling(pages[name])]
    return pages, wrong, new, unread


def update(check):
    pages, wrong, new, unread = current(lenient=check)
    stale = [name for name, text in pages.items()
             if not os.path.exists(os.path.join(MAN, name))
             or read(os.path.join(MAN, name)) != text]
    if check:
        for program, why in unread:
            print("  skip  %s's page: its parser can't be read here (%s)" % (program, why))
        for name in stale:
            print("man/%s is %s" % (name, "missing" if name in new else "stale"))
        for sentence_ in wrong:
            print("man/" + sentence_)
        if stale or wrong:
            print("python3 util/man-pages.py writes what it can of them")
            return 1
        return 0
    os.makedirs(MAN, exist_ok=True)
    for name in stale:
        with open(os.path.join(MAN, name), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(pages[name])
        print("wrote man/%s%s" % (name, " (new: finish its NAME and DESCRIPTION by hand)"
                                  if name in new else ""))
    for sentence_ in wrong:
        print("man/" + sentence_, file=sys.stderr)
    return 1 if wrong else 0


# ----------------------------------------------------- building the pages

def _text(inlines):
    """The plain text of a list of Pandoc's inlines."""
    said = []
    for inline in inlines:
        kind, content = inline["t"], inline.get("c")
        if kind == "Str":
            said.append(content)
        elif kind in ("Space", "SoftBreak", "LineBreak"):
            said.append(" ")
        elif kind == "Code":
            said.append(content[1])
        elif kind in ("Emph", "Strong", "Strikeout", "Superscript", "Subscript", "SmallCaps",
                      "Underline"):
            said.append(_text(content))
        elif kind in ("Link", "Image", "Span", "Quoted", "Cite"):
            said.append(_text(content[1]))
    return "".join(said)


def _links(inlines, docs_url):
    """INLINES with each link made what a built page can use: one to
    another page's source, the page's name; one to a file of the
    repository, that file under DOCS_URL; one to a place in the same
    page, its text."""
    made = []
    for inline in inlines:
        kind, content = inline["t"], inline.get("c")
        if kind == "Link":
            attributes, inside, (target, title) = content
            inside = _links(inside, docs_url)
            if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", target):
                made.append({"t": "Link", "c": [attributes, inside, [target, title]]})
            elif target.startswith("#") or re.fullmatch(r"[A-Za-z0-9._-]+\.[1-9]\.md(#.*)?",
                                                        target):
                made += inside
            else:
                path, _, fragment = target.partition("#")
                path = posixpath.normpath(posixpath.join("man", path))
                if path.startswith("../") or path.startswith("/"):
                    made += inside
                else:
                    made.append({"t": "Link", "c": [attributes, inside, [
                        docs_url + path + ("#" + fragment if fragment else ""), title]]})
        elif kind in ("Emph", "Strong", "Strikeout", "Superscript", "Subscript", "SmallCaps",
                      "Underline"):
            made.append({"t": kind, "c": _links(content, docs_url)})
        elif kind in ("Span", "Quoted", "Cite"):
            made.append({"t": kind, "c": [content[0], _links(content[1], docs_url)]})
        else:
            made.append(inline)
    return made


def _blocks(blocks, docs_url):
    """BLOCKS as a built page has them: a bulleted list of first lines
    and descriptions made a definition list, and the links mended."""
    made = []
    for block in blocks:
        kind, content = block["t"], block.get("c")
        if kind in ("Para", "Plain"):
            made.append({"t": kind, "c": _links(content, docs_url)})
        elif kind == "Header":
            made.append({"t": kind, "c": [content[0], content[1], _links(content[2], docs_url)]})
        elif kind == "BulletList":
            items = [_blocks(item, docs_url) for item in content]
            if items and all(len(item) > 1 and item[0]["t"] in ("Para", "Plain")
                             for item in items):
                made.append({"t": "DefinitionList",
                             "c": [[item[0]["c"], [item[1:]]] for item in items]})
            else:
                made.append({"t": kind, "c": items})
        elif kind == "OrderedList":
            made.append({"t": kind, "c": [content[0],
                                          [_blocks(item, docs_url) for item in content[1]]]})
        elif kind == "BlockQuote":
            made.append({"t": kind, "c": _blocks(content, docs_url)})
        elif kind == "RawBlock":
            continue                         # the comments around what's generated
        else:
            made.append(block)
    return made


def pandoc(arguments, given):
    """Pandoc's output for GIVEN: with no data folder of a person's own
    (lib/pandocrun.py), and sandboxed, so it reads no file at all."""
    done = subprocess.run(pandocrun.PANDOC + ["--sandbox"] + arguments, input=given,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode != 0:
        sys.exit(projectpaths.lines(
            "man-pages.py: pandoc %s failed:" % " ".join(arguments),
            projectpaths.passed_on(done.stderr.decode("utf-8", "replace").strip())))
    return done.stdout


def built(text, docs_url, footer):
    """A source's text as the page man(1) reads."""
    document = json.loads(pandoc(["-f", "gfm+yaml_metadata_block", "-t", "json"],
                                 text.encode("utf-8")))
    document["blocks"] = _blocks(document["blocks"], docs_url)
    document["meta"]["footer"] = {"t": "MetaString", "c": footer}
    return pandoc(["-f", "json", "-t", "man", "--standalone"],
                  json.dumps(document).encode("utf-8"))


def build(folder, docs_url):
    if shutil.which("pandoc") is None:
        sys.exit("man-pages.py: --build needs Pandoc, which isn't on the PATH")
    pages, wrong, new, _ = current()
    if wrong or new:
        for sentence_ in wrong:
            print("man/" + sentence_, file=sys.stderr)
        for name in new:
            print("man/%s is missing" % name, file=sys.stderr)
        sys.exit("man-pages.py: nothing built; python3 util/man-pages.py first")
    if not docs_url.endswith("/"):
        docs_url += "/"
    footer = "TextbookImprover " + tiversion.VERSION
    count = 0
    for name in sorted(pages):
        section = name.split(".")[-2]
        into = os.path.join(folder, "man" + section)
        os.makedirs(into, exist_ok=True)
        page = built(pages[name], docs_url, footer)
        # Written beside and moved into place, so a link standing where
        # the page goes is replaced, not written through.
        handle, beside = tempfile.mkstemp(dir=into, prefix=".man-pages-")
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(page)
            os.chmod(beside, 0o644)
            os.replace(beside, os.path.join(into, name[:-len(".md")]))
        except BaseException:
            if os.path.exists(beside):
                os.unlink(beside)
            raise
        count += 1
    print("built %d pages under %s (man -M %s %s reads the first)"
          % (count, folder, folder, PREFIX))
    return 0


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Rewrite what's generated in the manual pages' sources (man/*.md) from "
                    "each program's argument parser; or check that they're current; or "
                    "build the pages man reads from them.")
    parser.add_argument("--check", action="store_true",
                        help="write nothing: say which sources are stale or missing, and "
                             "exit 1 if any is")
    parser.add_argument("--build", metavar="DIR",
                        help="build the pages with Pandoc into DIR/man1 and DIR/man7 "
                             "(~/.local/share/man is where man looks for a person's own), "
                             "from the sources as they'd be if current; nothing in man/ is "
                             "written")
    parser.add_argument("--docs-url", metavar="URL", default=DOCS_URL,
                        help="with --build, where a built page's links to the "
                             "repository's files point: URL and the file's path in the "
                             "repository (default: %(default)s); a file: address of a clone "
                             "makes them local")
    parser.add_argument("--describe", metavar="PROGRAM", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.describe:
        print("man-pages: " + json.dumps(_described(args.describe)))
        return 0
    if args.check and args.build:
        parser.error("--check and --build are two runs")
    if args.build:
        return build(args.build, args.docs_url)
    return update(args.check)


if __name__ == "__main__":
    sys.exit(main())

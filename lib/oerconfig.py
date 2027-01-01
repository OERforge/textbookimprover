#!/usr/bin/env python3
"""
oerconfig -- load, merge, validate, and write the project's YAML
configuration, against a schema that says what every setting is.

Both halves of the project depend on this; neither depends on the other.
The conversion tools pass it the conversion schema, the packaging tools
pass it the packaging schema, and both pass the project schema that ships
here. Adding a conversion setting therefore touches nothing the packaging
side reads.

    import oerconfig
    schema = oerconfig.load_schema("schema-conversion.yaml")
    project = oerconfig.load_schema("schema-project.yaml")
    docs = [oerconfig.load_document(p) for p in paths]
    resolved = oerconfig.resolve(schema, project, docs, target="epub-full")

WHY A SCHEMA AT ALL

The configuration used to be described in three places at once: the code
that read each key, the code that wrote the sample file, and the README.
They drifted, as three hand-maintained lists of the same thing do. The
sample writer knew about six of the eight top-level keys, so a run that
hit any fatal error wrote a "complete" sample missing captions, grouping,
and manifest.modified -- and then told the user to rename it over their
real config. Deriving the reader, the writer, the validator, and the
documentation from one declaration removes the possibility rather than
fixing the instance.

THE MERGE RULES

Five, kept few on purpose. Every configuration system that grows richer
merge semantics ends up with behavior nobody can predict from reading
the file, and this one has to be reimplemented one day in whatever the
web front end is written in.

  1. Four layers, always in this order: the schema's defaults, the
     project block, the file's defaults block, the target's own block.
     The project block is project.yaml's and the file's own merged, and
     where both set a key they must agree: it describes one book.
  2. The schema decides what nests. A node with `keys` is a section and
     merges key by key; anything else is a setting and is replaced whole.
  3. Lists replace. They never append, and never merge element-wise.
  4. An explicit null clears an inherited value, falling back to the
     schema default. An absent key inherits.
  5. No coercion during the merge. Raw values are merged, and each
     resolved value is coerced once at the end against its declared type.

Rule 5 matters more than it looks: coercing early means a value's type
depends on which layer it came from, and two layers can then disagree
about what "false" meant.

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

import datetime
import difflib
import math
import os
import re
import sys

import projectpaths

try:
    import yaml
except ImportError:
    sys.exit(projectpaths.lines("Reading configuration needs PyYAML. Install it with:",
                                "    sudo apt install python3-yaml", "  or",
                                "    pip3 install pyyaml"))

# A BCP 47 tag, loosely: a primary subtag and any number of subtags. Not a
# registry check -- the point is to catch en_US, "English", and the
# boolean YAML makes of an unquoted "no", not to adjudicate rare tags.
LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$")

# The top-level blocks a settings file's reader takes as the block or
# nothing (ConfigFile.project and .defaults), so that one with nothing in
# it is no block. A target's or a package's block is unlike them: there
# an empty block still names the target.
HOLLOW_BLOCKS = ("project", "defaults")


def without_hollow(data):
    """A settings file's top as it's read: data with a block of
    HOLLOW_BLOCKS that holds nothing (an empty value or mapping) left out.
    Anything that isn't a mapping is returned as it is."""
    if not isinstance(data, dict):
        return data
    return {k: v for k, v in data.items()
            if not (k in HOLLOW_BLOCKS and (v is None or v == {}))}


TRUE_WORDS = {"true", "yes", "on", "1"}
FALSE_WORDS = {"false", "no", "off", "0"}

SCALAR_TYPES = ("string", "text", "path", "language", "ncname", "bool",
                "int", "float", "enum", "date", "doi", "isbn", "url", "contact",
                "agerange", "duration", "period", "worktype", "keptmetadata")
# A person, a contributor (a person with a role), an organization, or a
# funder and its award: a name, or a mapping lib/people.py checks. An
# original is a work the book is adapted from (lib/lineage.py).
PEOPLE_TYPES = ("person", "contributor", "organization", "funding")
# The mappings a list's entries may be, each entry named by its place: a
# person's kinds, and a subject the book is classed under
# (lib/education.py).
ENTRY_TYPES = PEOPLE_TYPES + ("subject", "licensing", "original")
# The copyright, the line whole or its parts (lib/licenses.py).
MAPPING_TYPES = ("copyright",)

# An XML NCName: a letter or underscore, then letters, digits, and any of
# . - _ . No colons, and it may not start with a digit. IMS types the
# manifest, organization, item and resource identifiers as xs:ID, which
# derives from NCName, so an identifier that breaks this rule produces a
# manifest no validator will accept -- and the two things people reach for
# after reading "make it globally unique" both break it: a bare UUID
# usually starts with a digit, and urn:uuid: has colons.
NCNAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9._-]*$")

# YYYY-MM-DD. Written unquoted, YAML hands back a date object rather than
# a string, so a setting holding one needs its own type: declaring it a
# string means every config with a bare date is rejected for having the
# wrong type, which is technically true and useless.
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# A name that becomes a folder: a target's, a package's, a part's, and an
# output_dir. Lowercase, so two names can't be one folder on a disk that
# ignores case; no dot, so no ., .., hidden folder, or name like a file's;
# short and plain, since a web interface will put these in addresses. A
# target named ../../escaped wrote its folder two levels above the book,
# and one named /tmp/abs-target wrote there (measured at 401e1d9,
# 2026-11-15), each with no word.
NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")

# What output/ keeps for itself in the layout to come: the reports, the
# run's own work, and the packages, each a folder beside the targets'.
RESERVED_NAMES = ("reports", "work", "packages")

# The names Windows keeps for devices, which can't be a file's or a
# folder's there, with or without an extension (con.epub is con).
DEVICE_NAMES = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"com{n}" for n in range(1, 10)] + [f"lpt{n}" for n in range(1, 10)])

# One file's name, written inside a target's folder: a letter or digit,
# then letters, digits, and . - _. A filename of ../../../fn-escaped.epub
# wrote three levels above the book (measured at 401e1d9, 2026-11-15).
FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

# What a part is. A testbank is reserved for the test banks to come.
PART_KINDS = ("book", "slides", "files", "testbank")

# The unpackers a part's upstream file may name, and the options of each
# that change what it writes. An option that only changes how it works
# (where it caches, whether it lists) isn't the part's to set.
UNPACKERS = {
    "cartridge": ("--linked-documents",),
    "cnx": ("--book", "--update-exercises", "--no-boxes"),
    "epub": (),
    "jekyll": (),
    "site": ("--whole-pages", "--profile", "--third-party"),
    "archive": (),
}

# The one of those a part may give more than once, each naming another
# host. An unpacker takes the last of any other and records that alone.
UNPACKER_REPEATED = ("--third-party",)


class ConfigError(Exception):
    """A problem in a configuration or schema file, phrased for a user."""


def _timestamp(loader, node):
    """A YAML timestamp as PyYAML's safe loader reads it, or, where it has
    a timestamp's shape and isn't a real moment (2026-02-30, 2026-13-01),
    its text, for the setting's own check to name: PyYAML raised
    ValueError, which no reader caught, and the run stopped with a
    traceback."""
    try:
        return yaml.constructor.SafeConstructor.construct_yaml_timestamp(loader, node)
    except ValueError:
        return loader.construct_scalar(node)


# How deep a settings file's mappings and lists may nest. PyYAML reads each
# level by calling itself, so a file nested a few hundred deep, "[[[...]]]"
# in a kilobyte, stopped the run that read it with a traceback. The
# schemas' settings files nest six levels deep at most, and a book's
# contents take two levels for each of theirs, so some thirty levels of
# contents read.
MAX_NESTING = 64


class TooDeep(yaml.composer.ComposerError):
    """A file nested deeper than MAX_NESTING (SafeLoader): YAML that
    can't be read, so a reader that says nothing more of it says it as
    it says any other."""


class NotUTF8(yaml.YAMLError):
    """A file that isn't UTF-8, which every settings file is: YAML that
    can't be read, as TooDeep is. Python's own error for it, raised as the
    file is read, no reader caught, and a program ended in a traceback at
    a project.yaml saved in another encoding (measured, 2026-12-23)."""


def _text(loader, node):
    """A YAML text, each surrogate pair its \\u escapes write as two
    halves made the character it is, as JSON has it. A half alone is
    refused: it's no character, so no name of a file, and no file written
    in UTF-8 can hold it. So is a NUL (\\0), which no program can be given
    in a word, a title for Pandoc among them."""
    text = loader.construct_scalar(node)
    if "\0" in text:
        raise yaml.constructor.ConstructorError(
            None, None, "a NUL (\\0), which no text of a book's can hold", node.start_mark)
    if not re.search("[\ud800-\udfff]", text):
        return text
    try:
        return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
    except UnicodeDecodeError:
        raise yaml.constructor.ConstructorError(
            None, None, "half of a surrogate pair, which is no character",
            node.start_mark) from None


# What YAML takes a word with no quotes for where it doesn't take it for
# text: 0010 for eight, 1.10 for 1.1, 1:30 for ninety, and no for false.
_NOT_WORDS = frozenset("tag:yaml.org,2002:" + kind
                       for kind in ("int", "float", "bool", "timestamp"))


def _word(node):
    """A value, the text it's written as where YAML would take it for a
    number, a day, or yes or no. Another node, not that one changed, since
    an alias elsewhere in the file may name it for the number it is."""
    if isinstance(node, yaml.ScalarNode) and node.tag in _NOT_WORDS:
        return yaml.ScalarNode("tag:yaml.org,2002:str", node.value, node.start_mark,
                               node.end_mark, node.style)
    return node


def _words_as_written(root):
    """A settings file, as composed, with each page it names by the name
    that's written there, and each title in the words: those of the
    project's contents, and of each part's, at any depth, and of an entry
    of licenses. A page called 0010 was eight to every reader, so the book
    lost it, or page 8 took its license; one called 12, with no page:
    before it, was no page at all; and a chapter titled 1.10 was 1.1, and
    one titled 1:30 was 90 (measured, 2026-12-30). A block that aliases
    name in many places is gone through once."""
    seen = set()

    def once(nodes, kind):
        for node in nodes:
            if isinstance(node, kind) and id(node) not in seen:
                seen.add(id(node))
                yield node

    def given(block, *names):
        return [value for key, value in block.value
                if isinstance(key, yaml.ScalarNode) and key.value in names]

    def spell(block, *names):
        """The words a mapping gives under these names, as written."""
        block.value = [(key, _word(value) if isinstance(key, yaml.ScalarNode)
                        and key.value in names else value) for key, value in block.value]

    mapping, sequence = yaml.MappingNode, yaml.SequenceNode
    blocks = [block for top in once([root], mapping)
              for block in once(given(top, "project"), mapping)]
    blocks += [part for block in blocks for parts in once(given(block, "parts"), mapping)
               for part in once([value for _, value in parts.value], mapping)]
    lists = [value for block in blocks for value in given(block, "contents")]
    while lists:
        for listed in once([lists.pop()], sequence):
            listed.value = [_word(entry) for entry in listed.value]
            for entry in once(listed.value, mapping):
                spell(entry, "page", "name", "deck", "title")
                lists += given(entry, "items")
    # A list of entries, or one by itself.
    entries = [value for block in blocks for value in given(block, "licenses")]
    entries += [entry for listed in once(entries, sequence) for entry in listed.value]
    for entry in once(entries, mapping):
        spell(entry, "pages", "title")
        for pages in once(given(entry, "pages"), sequence):
            pages.value = [_word(page) for page in pages.value]
    return root


# The most values a settings file may hold beyond the ones it writes: an
# alias (*name) stands for the block it names, as often as it's written,
# and a list of eight aliases to a list of eight aliases, eight deep, is
# thirty-three million values in a file of 663 bytes. PyYAML builds that
# as nine lists, so reading it costs nothing; a run that walked a book's
# contents so written took 47 s and wrote 596 MB of warnings (measured,
# 2026-12-30). A settings file names a block again for a target's shared
# settings, some tens of values.
MAX_ALIASED = 100_000


class TooMany(yaml.composer.ComposerError):
    """A file whose aliases stand for more than MAX_ALIASED values that
    it doesn't write (SafeLoader): YAML that can't be read, as TooDeep
    is."""


def _as_read(root):
    """A composed settings file, refused where an alias makes it more
    than it writes: nested deeper than MAX_NESTING once each alias is
    read as the block it names (TooDeep), which the count of levels as
    the file is composed can't see, a group's items naming the group
    before 1,500 times having ended a run in a traceback; or holding
    more than MAX_ALIASED values beyond those written (TooMany). Each
    block is measured once, however often it's named, and no call is
    made for a level, so the measuring is bounded by the file's length.
    What's refused is said of the innermost block that's past the
    bound, at the line it's written on."""
    if root is None:
        return root
    ceiling = 1 << 62               # past any bound; keeps the sums small
    held, order, pending = {}, [], [(root, False)]
    while pending:
        node, entered = pending.pop()
        if id(node) in held:
            continue
        if isinstance(node, yaml.MappingNode):
            inside = [one for pair in node.value for one in pair]
        elif isinstance(node, yaml.SequenceNode):
            inside = node.value
        else:
            inside = ()
        if inside and not entered:
            pending.append((node, True))
            pending.extend((one, False) for one in inside if id(one) not in held)
            continue
        sizes = [held.get(id(one), (1, 0)) for one in inside]
        values = min(ceiling, 1 + sum(size for size, _ in sizes))
        depth = 1 + max(deep for _, deep in sizes) if sizes else 0
        if depth >= MAX_NESTING:
            raise TooDeep(
                None, None, "its mappings and lists nest more than %d deep, an alias (*name) "
                "read as the block it names" % MAX_NESTING, node.start_mark)
        held[id(node)] = (values, depth)
        order.append(node)
    most = MAX_ALIASED + len(order)
    for node in order:
        if held[id(node)][0] > most:
            raise TooMany(
                None, None, "its aliases (*name) stand for more than %d values that it "
                "doesn't write, each read as the block it names; write the block out "
                "where it's wanted, or name it fewer times" % MAX_ALIASED, node.start_mark)
    return root


class SafeLoader(yaml.SafeLoader):
    """PyYAML's safe loader, a timestamp that isn't a real moment read as
    its text (_timestamp), a page's name and a title as they're written
    (_words_as_written), and a file nested deeper than MAX_NESTING, as
    it's written or as its aliases make it, one whose aliases stand for
    more than MAX_ALIASED values (_as_read), or one holding half a
    character (_text) or a block inside itself, refused as YAML that
    can't be read."""

    _nesting = 0

    def __init__(self, stream):
        super().__init__(stream)
        self._within = []       # the anchors of the blocks being read
        self._aliased = False   # whether the file names a block again

    def compose_node(self, parent, index):
        # An alias to a block it's in (&a [*a]) makes a list that holds
        # itself, which PyYAML builds and nothing that reads it to its end
        # comes back from.
        if self.check_event(yaml.AliasEvent):
            self._aliased = True
            if self.peek_event().anchor in self._within:
                raise yaml.composer.ComposerError(
                    None, None, "a block that holds itself (*%s)" % self.peek_event().anchor,
                    self.peek_event().start_mark)
        if self._nesting >= MAX_NESTING:
            raise TooDeep(
                None, None, "its mappings and lists nest more than %d deep" % MAX_NESTING,
                self.peek_event().start_mark)
        self._nesting += 1
        self._within.append(getattr(self.peek_event(), "anchor", None))
        try:
            return super().compose_node(parent, index)
        finally:
            self._nesting -= 1
            self._within.pop()

    def get_single_node(self):
        # What yaml.load and yaml.compose both read a file with.
        # A file with no alias is as deep and as long as it's written.
        root = _words_as_written(super().get_single_node())
        return _as_read(root) if self._aliased else root

    def construct_object(self, node, deep=False):
        # A tag written out on a value it doesn't fit (!!int abc, !!bool
        # maybe, !!float x, !!timestamp x, !!int with nothing after it) is
        # turned into what the tag says by PyYAML's own code, which raises
        # whatever that code raises, a ValueError, a KeyError, an
        # AttributeError, or an IndexError: none of them YAML's, so no
        # reader caught it, and the program ended in a traceback
        # (measured, 2026-12-27).
        try:
            return super().construct_object(node, deep=deep)
        except yaml.YAMLError:
            raise
        except (ValueError, KeyError, AttributeError, IndexError, TypeError, OverflowError):
            raise yaml.constructor.ConstructorError(
                None, None, "a value that isn't what its tag, %s, says"
                % node.tag.replace("tag:yaml.org,2002:", "!!"), node.start_mark) from None


SafeLoader.add_constructor("tag:yaml.org,2002:timestamp", _timestamp)
SafeLoader.add_constructor("tag:yaml.org,2002:str", _text)


def safe_load(stream):
    """yaml.safe_load, with SafeLoader: what every reader of a project's
    files uses. A stream that isn't UTF-8 raises NotUTF8, a YAMLError as
    whatever else is wrong with a file is."""
    try:
        return yaml.load(stream, Loader=SafeLoader)
    except UnicodeDecodeError as exc:
        raise NotUTF8(f"it isn't UTF-8 ({exc})") from None


class StrictLoader(SafeLoader):
    """A YAML loader that refuses a mapping with the same key twice.

    PyYAML keeps the last one and says nothing. That is a poor bargain
    here, because a generated configuration already contains every
    setting: a user who adds `footer:` rather than editing the `footer:`
    already in the file gets two, loses the one they wrote, and has
    nothing to go on. The whole point of writing complete files is that a
    setting cannot go missing without being mentioned.
    """


def _no_duplicates(loader, node, deep=False):
    """A mapping, refused where a key is in it twice, each key text: one
    YAML reads as a number, a day, true, or nothing (a target named 3, a
    2026-01-01 at the top) is what the file has there, since a setting's
    name is looked up, joined, and printed as text, and one that wasn't
    ended the run in a traceback (measured, 2026-12-26). A list or a
    mapping for a key is no setting's name, and is refused."""
    mapping = {}
    for key_node, value_node in node.value:
        mark = key_node.start_mark
        if not isinstance(key_node, yaml.ScalarNode):
            raise ConfigError(f"{mark.name}, line {mark.line + 1}: a setting's name is a "
                              "word, not a list or a mapping.")
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str):
            key = key_node.value
        if key in mapping:
            raise ConfigError(
                f"{mark.name}, line {mark.line + 1}: {key!r} is set twice in "
                "the same block. YAML keeps only the last one, so the "
                "earlier setting would be silently discarded. Edit the "
                "existing line rather than adding another.")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicates)


# --------------------------------------------------------------------------
# schema
# --------------------------------------------------------------------------

class Node:
    """One schema entry: a section holding keys, or a single setting."""

    __slots__ = ("name", "path", "description", "type", "default", "values",
                 "item", "target_only", "book_level", "default_from_target", "keys",
                 "stage", "minimum", "maximum", "deprecated")

    def __init__(self, name, path, raw, stage=None):
        self.name = name
        self.path = path
        self.description = " ".join(str(raw.get("description", "")).split())
        self.keys = None
        self.type = None
        self.default = None
        self.values = None
        self.item = None
        # The least and the most a number may be, where the schema says.
        self.minimum = raw.get("minimum")
        self.maximum = raw.get("maximum")
        self.target_only = bool(raw.get("target_only", False))
        self.book_level = bool(raw.get("book_level", False))
        self.default_from_target = bool(raw.get("default_from_target", False))
        # A setting on its way out says why and what to do: it's still
        # read, so a file that gives it doesn't stop a run, and the run
        # says so (resolve); a sample leaves it out (write_config).
        self.deprecated = " ".join(str(raw.get("deprecated") or "").split()) or None
        # Which step of a run a setting changes: filter (the intermediate
        # the filter writes), render (how a target writes its pages),
        # package (a whole-book output), or report. A section's stage is
        # inherited by its keys; unset means filter, the conservative
        # reading, since sharing an intermediate two targets would have
        # filtered differently is the silent failure.
        self.stage = raw.get("stage", stage) or "filter"

        if "keys" in raw:
            self.keys = {}
            for child, child_raw in (raw["keys"] or {}).items():
                child_path = f"{path}.{child}" if path else child
                self.keys[child] = Node(child, child_path, child_raw or {},
                                        self.stage)
            return

        self.type = raw.get("type")
        if self.type is None:
            raise ConfigError(f"schema entry {path!r} has neither keys nor "
                              "a type")
        if self.type not in SCALAR_TYPES + ENTRY_TYPES + MAPPING_TYPES + ("list", "opaque"):
            raise ConfigError(f"schema entry {path!r} has unknown type "
                              f"{self.type!r}")
        if self.type == "enum":
            self.values = [str(v) for v in (raw.get("values") or [])]
            if not self.values:
                raise ConfigError(f"schema entry {path!r} is an enum with "
                                  "no values")
        if self.type == "list":
            self.item = raw.get("item", "string")
        self.default = raw.get("default")

    @property
    def is_section(self):
        return self.keys is not None


class Schema:
    """A parsed schema file."""

    def __init__(self, root, source, noun="target"):
        self.root = root
        self.source = source
        # What a target of this schema is called to a person: a target in
        # conversion.yaml, a package in packaging.yaml.
        self.noun = noun

    @property
    def keys(self):
        return self.root.keys

    def node(self, dotted):
        """Look up a node by dotted path, or None."""
        node = self.root
        for part in dotted.split("."):
            if not node.is_section or part not in node.keys:
                return None
            node = node.keys[part]
        return node

    def defaults(self, include_target_only=True):
        """Every declared setting at its schema default."""
        return _defaults_of(self.root, include_target_only)


def _defaults_of(node, include_target_only):
    out = {}
    for name, child in node.keys.items():
        if child.is_section:
            out[name] = _defaults_of(child, include_target_only)
        elif child.target_only and not include_target_only:
            continue
        else:
            out[name] = child.default
    return out


# PyYAML's safe loader over libyaml, some ten times as fast, where PyYAML
# was built with it, as its wheels and the systems' packages are. For the
# schemas alone, which are TextbookImprover's own: a book's files are read
# with SafeLoader above, whose refusals and messages are written over
# PyYAML's own reader.
SCHEMA_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_schema(path):
    """The schema in the file at path, one of TextbookImprover's own."""
    with open(path, encoding="utf-8") as handle:
        raw = yaml.load(handle, Loader=SCHEMA_LOADER) or {}
    if "keys" not in raw:
        raise ConfigError(f"{path} is not a schema: it has no top-level keys")
    return Schema(Node("", "", raw), path, str(raw.get("target_noun") or "target"))


# --------------------------------------------------------------------------
# documents
# --------------------------------------------------------------------------

class Document:
    """One configuration file, as read, with nothing resolved yet."""

    def __init__(self, data, source):
        self.data = data or {}
        self.source = source

    # project and defaults are read as the block or nothing (HOLLOW_BLOCKS).
    @property
    def project(self):
        return self.data.get("project") or {}

    @property
    def defaults(self):
        return self.data.get("defaults") or {}

    @property
    def targets(self):
        return self.data.get("targets") or {}


def load_document(path, schema=None):
    # A pipe or a device is never opened: a pipe nobody writes to is read
    # without end. A run and a builder ask before they come here
    # (projectpaths.settings_not_files); this is for every other caller.
    import filekinds
    odd = filekinds.special(path)
    if odd:
        raise ConfigError(f"{path} can't be read as a settings file: {odd}")
    try:
        handle = open(path, encoding="utf-8")
    except FileNotFoundError:
        raise
    except OSError as exc:
        # The file exists, but the system won't open it: the user may have
        # no permission to read it. No caller catches OSError, so raise the
        # error that every caller catches.
        raise ConfigError(f"{path} can't be read: {exc.strerror or exc}.") from None
    with handle:
        try:
            data = yaml.load(handle, Loader=StrictLoader)
        except yaml.YAMLError as exc:
            raise ConfigError(projectpaths.lines(f"{path} is not valid YAML:",
                                                 projectpaths.passed_on(f"  {exc}")))
        except UnicodeDecodeError as exc:
            raise ConfigError(f"{path} isn't UTF-8, as a settings file is ({exc}). Save it as "
                              "UTF-8.") from None
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path} does not contain a mapping")
    if os.path.basename(path) == projectpaths.PROJECT_NAME:
        problem = _not_the_books(data, path)
        if problem:
            raise ConfigError(problem)
    unknown = sorted(set(data) - {"project", "defaults", "targets"})
    if unknown:
        # A key that is a real setting at the wrong level is the mistake a
        # v0.1 config invites, because everything used to sit at the top.
        # Saying where it belongs is more use than saying it is unexpected.
        misplaced = [k for k in unknown
                     if schema is not None and k in schema.keys]
        detail = [f"{path} has unexpected top-level key(s): "
                  f"{', '.join(unknown)}. A configuration file holds "
                  "project, defaults, and targets."]
        if misplaced:
            detail.append("  " + ", ".join(misplaced) + " "
                          + ("is a setting" if len(misplaced) == 1
                             else "are settings")
                          + ", so "
                          + ("it belongs" if len(misplaced) == 1
                             else "they belong")
                          + " under defaults: (or inside a target). In v0.1 "
                            "everything sat at the top level; from v0.2 it "
                            "does not.")
        detail += ["  " + _elsewhere(key) + "." for key in unknown
                   if key not in misplaced and _elsewhere(key)]
        raise ConfigError(projectpaths.lines(*detail))
    # Each of the three is a block of names, and each target a block under
    # its name. Written with a dash, or as one word, it is a list or a
    # text, which has no names to look up: say so here, before anything
    # asks it for one. An empty one of any kind says nothing, as before.
    for key in ("project", "defaults", "targets"):
        if data.get(key) and not isinstance(data[key], dict):
            raise ConfigError(_not_a_block(path, key, data[key]))
    for name, block in (data.get("targets") or {}).items():
        if block and not isinstance(block, dict):
            raise ConfigError(_not_a_block(path, f"targets.{name}", block))
    settle_contents(data, path)
    return Document(data, path)


def _not_the_books(data, path):
    """Why project.yaml, read as data, can't be taken, or None. It
    describes the book, for both halves, in its project: block, and holds
    nothing else: what's built is conversion.yaml's to say, and what's
    packaged packaging.yaml's. Both halves read project.yaml, so targets
    there were built by the one and taken for packages by the other, a
    default was a setting to the one and unknown to the other, and
    whatever reads conversion.yaml alone (which part a target is made
    from, whose pages a package holds, a crate's distributions) passed
    them by: a second part's target wasn't built, and the run said that
    none named it (measured, 2026-12-26). An empty block says nothing."""
    said = []
    given = [f"{key}:" for key in ("targets", "defaults") if data.get(key)]
    if given:
        many = len(given) > 1
        said.append(f"{path} has {' and '.join(given)}, which {'don' if many else 'doesn'}'t "
                    "belong there: it describes the book, under project:, and holds nothing "
                    f"else. Move {'them' if many else 'it'} to conversion.yaml, which says "
                    "what's built and how, or to packaging.yaml for a package.")
    unknown = sorted(set(data) - {"project", "defaults", "targets"}, key=str)
    if unknown:
        said.append(f"{path} has unexpected top-level key(s): {', '.join(map(str, unknown))}. "
                    "It holds one block, project:, which describes the book.")
        said += [f"  {_elsewhere(str(key))}." for key in unknown if _elsewhere(str(key))]
    return projectpaths.lines(*said) if said else None


def settle_contents(data, path):
    """The contents a settings file gives the book, and each part, made
    what their readers walk: a list of entries, a group's items one too,
    and every title text, the words written (_words_as_written). A group
    with nothing under items has none. Raises ConfigError for contents or
    items that are no list, and for a title that's a list or a mapping,
    each of which stopped a run in a traceback once something walked it
    (measured, 2026-12-23)."""
    def settle(nodes, where):
        within = where if where.startswith("a group's") else f"a group's items in {where}"
        if not isinstance(nodes, list):
            shown = projectpaths.shown(repr(nodes))
            raise ConfigError(f"{path}: {where} is {shown[:80]}. It should be a list of pages "
                              "and groups, each on a line of its own after a dash.")
        for node in nodes:
            if not isinstance(node, dict):
                continue
            title = node.get("title")
            if isinstance(title, (bool, list, dict, bytes)):
                raise ConfigError(
                    f"{path}: {where} has the title {projectpaths.shown(repr(title)[:80])}, "
                    "which isn't text. Put it in quotes.")
            if title is not None:
                node["title"] = str(title)
            elif "title" in node:
                del node["title"]
            if "items" in node:
                if node["items"] is None:
                    node["items"] = []
                settle(node["items"], within)
    project = data.get("project") if isinstance(data, dict) else None
    if not isinstance(project, dict):
        return
    if project.get("contents"):
        settle(project["contents"], "project.contents")
    parts = project.get("parts")
    for name, block in (parts.items() if isinstance(parts, dict) else ()):
        # Contents of a part that are no list, the settings' check names.
        if isinstance(block, dict) and isinstance(block.get("contents"), list):
            settle(block["contents"], f"project.parts.{name}.contents")


def _not_a_block(path, key, value):
    """What to say of a block, or a target, that isn't written as one."""
    if isinstance(value, list):
        kind, cure = "a list", " Take the dash from before each name."
    elif isinstance(value, bool):
        kind, cure = ("true" if value else "false"), ""
    else:
        kind, cure = repr(value), ""
    if key == "targets":
        shape = ("a block that names each target, each with its settings "
                 "indented under its name.")
        example = ["  targets:", "    name:", "      setting: value"]
    elif key.startswith("targets."):
        shape = ("the target's settings, each on a line of its own "
                 "indented under the target's name.")
        example = ["  targets:", f"    {key[len('targets.'):]}:", "      setting: value"]
    else:
        shape = ("a block of settings, each on a line of its own indented "
                 "under it.")
        example = []
    return projectpaths.lines(f"{path}: {key} is {kind}. It should be {shape}{cure}"
                              + (" For example:" if example else ""), *example)


# --------------------------------------------------------------------------
# merging
# --------------------------------------------------------------------------

def _merge(node, base, override, source, problems, warnings=None, block=""):
    """Rules 2, 3 and 4. Returns a new dict; neither argument is modified.

    When warnings is given, a key the schema does not declare is kept and
    reported rather than refused. Keeping it matters as much as reporting
    it: the reason to tolerate an unknown key is that the config may have
    been written for a newer version of the tools, and a reader that drops
    what it does not understand and then rewrites the file destroys
    exactly the settings it was being lenient about.

    block is where the settings were written (defaults, targets.pdf), so
    that a key unknown there is said to be there, not at the file's top.
    """
    out = dict(base)
    if not isinstance(override, dict):
        problems.append(f"{source}: {node.path or 'the config'} should be a "
                        f"block of settings, not {type(override).__name__}")
        return out

    for key, value in override.items():
        child = node.keys.get(key) if node.is_section else None
        if child is None:
            if warnings is None:
                problems.append(_unknown_key(node, key, source, block))
            else:
                warnings.append(_unknown_key(node, key, source, block)
                                + " (kept, not used)")
                out[key] = value
            continue
        if child.is_section:
            out[key] = _merge(child, base.get(key) or {}, value or {},
                              source, problems, warnings, block)
        elif value is None:
            # Rule 4: an explicit null clears, falling back to the schema
            # default. Distinguishable from an absent key because YAML
            # gives us None for "footer:" and nothing at all for a line
            # that is not there.
            out[key] = child.default
        else:
            out[key] = value
    return out


def _deprecated_given(node, values, prefix=""):
    """Each (dotted path, schema node) of a deprecated setting that values,
    one block of a file as read, gives, whatever its value."""
    found = []
    if not isinstance(values, dict) or not node.is_section:
        return found
    for name, value in values.items():
        child = node.keys.get(name)
        if child is None:
            continue
        if child.deprecated:
            found.append((f"{prefix}{name}", child))
        elif child.is_section:
            found += _deprecated_given(child, value, f"{prefix}{name}.")
    return found


# Settings an earlier version had, and where each went, so a configuration
# written for that version says so, not only that the key is unknown. A
# key is its dotted path within a block (project:, defaults:, a target).
# v0.1's imsmanifest.yaml had no schema; util/migrate-config.py moves one
# whole.
RETIRED = {
    "manifest": "was v0.1's, split in v0.2: identifier, title, language, and "
                "description are under project:, version, modified, and keywords "
                "are packaging.yaml settings, and cartridge is a package's filename "
                "(util/migrate-config.py moves a v0.1 configuration whole)",
    "images.spacer_log": "was v0.1's: a run writes the spacer images it finds to "
                         "output/reports/<part>/spacer-images.csv",
    "reports.table_headers_missing": "was retired in v0.3 with "
                                     "table-headers-missing.csv: what it reported is "
                                     "a needs-source row in table-headers-report.csv",
}

# Where each block's settings are declared, for saying that a key unknown
# in one is a setting of another.
_HERE = os.path.dirname(os.path.abspath(__file__))
_HOMES = (
    (os.path.join(_HERE, "schema-project.yaml"), "project", None),
    (os.path.join(_HERE, "..", "bin", "schema-conversion.yaml"), "conversion.yaml",
     "target"),
    (os.path.join(_HERE, "..", "bin", "schema-packaging.yaml"), "packaging.yaml",
     "package"),
)
_HOME_SCHEMAS = []


def _homes(dotted):
    """The other places a setting by this dotted path is declared, as
    ("conversion.yaml", "under defaults: or a target") pairs, the block
    as the setting's own kind allows: a target-only setting in a target,
    a book-level one under defaults:."""
    if not _HOME_SCHEMAS:
        for path, name, block in _HOMES:
            try:
                _HOME_SCHEMAS.append((load_schema(path), name, block))
            except (OSError, ConfigError, yaml.YAMLError):
                continue
    out = []
    for schema, name, block in _HOME_SCHEMAS:
        if schema.node(dotted) is None:
            continue
        top = schema.node(dotted.split(".")[0])
        where = ("under project:" if block is None
                 else f"in a {block}" if top.target_only
                 else "under defaults:" if top.book_level or schema.node(dotted).book_level
                 else f"under defaults: or a {block}")
        out.append((name, where))
    return out


def _elsewhere(dotted):
    """What to say about a key that isn't a setting here: where it went,
    if a version had it, or where it is a setting; empty if neither."""
    if dotted in RETIRED:
        return f"{dotted} {RETIRED[dotted]}"
    homes = _homes(dotted)
    if not homes:
        return ""
    return (f"{dotted} is a "
            + ", and a ".join(f"{name} setting, {where}" for name, where in homes))


def _unknown_key(node, key, source, block=""):
    known = sorted(node.keys) if node.is_section else []
    where = ".".join(part for part in (block, node.path) if part) or "the top level"
    dotted = f"{node.path}.{key}" if node.path else key
    elsewhere = _elsewhere(dotted)
    if elsewhere:
        return f"{source}: unknown setting {key!r} in {where}: {elsewhere}"
    # A setting of one of this block's sections, written beside them, as
    # metadata for pdf.metadata: saying which is more use than the nearest
    # spelling, which for metadata was media.
    inside = _inside(node, key)
    if inside:
        return (f"{source}: unknown setting {key!r} in {where}: "
                + ", and ".join(f"{key} is a setting of {path} ({path}.{key}), "
                                f"written under {path}:" for path in inside))
    close = difflib.get_close_matches(key, known, n=1, cutoff=0.6)
    hint = f"; did you mean {close[0]}?" if close else ""
    return f"{source}: unknown setting {key!r} in {where}{hint}"


def _inside(node, key):
    """The paths of the sections below node that have a setting named key,
    in the schema's order."""
    found = []
    if not node.is_section:
        return found
    for child in node.keys.values():
        if child.is_section:
            if key in child.keys:
                found.append(child.path)
            found.extend(_inside(child, key))
    return found


# --------------------------------------------------------------------------
# coercion
# --------------------------------------------------------------------------

def _coerce(node, value, where, problems):
    kind = node.type

    if kind == "opaque":
        return value

    if kind == "list":
        if value is None:
            return []
        if not isinstance(value, list):
            # A single value where a list is expected is almost always
            # meant, and rejecting it would be pedantry.
            value = [value]
        if node.item in ENTRY_TYPES:
            # Each entry named by its place, since a list of people is
            # where a mapping's mistake is likeliest.
            out = []
            for index, entry in enumerate(value, 1):
                import people
                item = Node(node.name, people.entry(node.path, index),
                            {"type": node.item, "default": None})
                checked = _coerce(item, entry, where, problems)
                if checked is not None:
                    out.append(checked)
            return out
        item = Node(node.name, node.path,
                    {"type": node.item, "default": None})
        return [_coerce(item, v, where, problems) for v in value]

    if kind == "copyright":
        if value is None or value == "":
            return node.default
        import licenses
        checked, more = licenses.check_copyright(value, node.path)
        problems += [f"{where}: {p}" for p in more]
        return node.default if more else checked

    if kind == "licensing":
        if value is None or value == "":
            return node.default
        import licenses
        checked, more = licenses.check_entry(value, node.path)
        problems += [f"{where}: {p}" for p in more]
        return node.default if more else checked

    if kind == "original":
        if value is None or value == "":
            return node.default
        import lineage
        checked, more = lineage.check(value, node.path)
        problems += [f"{where}: {p}" for p in more]
        return node.default if more else checked

    if kind == "subject":
        if value is None or value == "":
            return node.default
        import education
        checked, more = education.subject(value, node.path)
        problems += [f"{where}: {p}" for p in more]
        return node.default if more else checked

    if kind in PEOPLE_TYPES:
        if value is None or value == "":
            return node.default
        import people
        checked, more = people.check(value, node.path, kind, prefix=f"{where}: ")
        problems += more
        return node.default if more else checked

    if kind == "bool":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in TRUE_WORDS:
            return True
        if text in FALSE_WORDS:
            return False
        problems.append(f"{where}: {node.path} should be true or false, "
                        f"not {value!r}")
        return node.default

    if kind in ("int", "float"):
        caster = int if kind == "int" else float
        if isinstance(value, bool):
            problems.append(f"{where}: {node.path} should be a number, not "
                            f"{str(value).lower()}")
            return node.default
        try:
            number = caster(value)
        except (TypeError, ValueError):
            problems.append(f"{where}: {node.path} should be a number, not "
                            f"{value!r}")
            return node.default
        # YAML's .nan and .inf are floats, and no comparison refuses .nan:
        # it passed its bounds and became code_wrap's least (a review).
        if not math.isfinite(number):
            problems.append(f"{where}: {node.path} should be a number, not "
                            f"{value!r}")
            return node.default
        if (node.minimum is not None and number < node.minimum) or \
                (node.maximum is not None and number > node.maximum):
            bounds = (f"from {node.minimum} to {node.maximum}"
                      if node.minimum is not None and node.maximum is not None
                      else f"at least {node.minimum}" if node.minimum is not None
                      else f"at most {node.maximum}")
            problems.append(f"{where}: {node.path} should be a number {bounds}, "
                            f"not {value!r}")
            return node.default
        return number

    if kind == "date":
        if isinstance(value, datetime.datetime):
            return value.date().isoformat()
        if isinstance(value, datetime.date):
            return value.isoformat()
        text = str(value).strip()
        if text == "":
            return node.default
        try:
            real = DATE_RE.match(text) and datetime.date.fromisoformat(text)
        except ValueError:
            real = None
        if not real:
            problems.append(f"{where}: {node.path} is {value!r}; dates are "
                            "written as YYYY-MM-DD, a day the calendar has")
            return node.default
        return text

    if kind == "enum":
        if isinstance(value, bool):
            # YAML 1.1 reads an unquoted on and off as booleans too, so
            # `menu: on`, as the docs write it, was True, and the run
            # stopped. Where on or off is one of a setting's values, which
            # word was meant is plain; anywhere else it's the Norway problem.
            word = "on" if value else "off"
            for allowed in node.values:
                if allowed.lower() == word:
                    return allowed
            problems.append(
                f"{where}: {node.path} was read as the boolean "
                f"{str(value).lower()} because YAML treats yes, no, on and off "
                "that way. Put it in quotes.")
            return node.default
        text = str(value).strip().lower()
        for allowed in node.values:
            if allowed.lower() == text:
                return allowed
        # An empty value, where it's one of them, is unset, and said so.
        named = ", ".join(v for v in node.values if v) + (
            ", or nothing" if "" in node.values else "")
        problems.append(f"{where}: {node.path} is {value!r}, which is not "
                        f"one of {named}")
        return node.default

    # string, text, path, language
    if isinstance(value, bool):
        # The Norway problem: YAML 1.1 reads an unquoted no, yes, on and
        # off as booleans, so `language: no` means Norwegian to the author
        # and False to the parser. There is no safe way to guess which
        # word was written, so this is an error rather than a coercion.
        problems.append(
            f"{where}: {node.path} was read as the boolean "
            f"{str(value).lower()} because YAML treats yes, no, on and off "
            "that way. Put it in quotes.")
        return node.default
    if value is None:
        return node.default
    if kind == "isbn" and isinstance(value, int):
        # An ISBN written without hyphens is a number to YAML, and a
        # number of 13 digits loses none of them.
        value = str(value)
    if not isinstance(value, str):
        # A bare 1.10 is the number 1.1 by the time it reaches us, and the
        # trailing zero is already gone, so say so rather than pretend.
        problems.append(
            f"{where}: {node.path} is the {type(value).__name__} {value!r} "
            "rather than text; quote it to keep it exactly as written.")
        value = str(value)

    if kind == "ncname" and not NCNAME_RE.match(value):
        hint = ""
        if value[:1].isdigit():
            hint = ("; it starts with a digit, which XML names may not. "
                    "Put a letter in front.")
        elif ":" in value:
            hint = "; XML names may not contain a colon."
        if not hint:
            hint = (". Use letters, digits, and . - _ only, starting with "
                    "a letter.")
        problems.append(
            f"{where}: {node.path} is {value!r}, which is not a valid XML "
            f"name{hint}")
        return node.default

    if kind in ("agerange", "duration") and value.strip():
        # A typical age and a time required, as schema.org takes them.
        import education
        try:
            return education.CHECKS[kind](value)
        except ValueError as exc:
            problems.append(f"{where}: {node.path}: {exc}")
            return node.default

    if kind == "keptmetadata" and value.strip():
        # A category or an EXIF field kept by the metadata strip
        # (lib/metastrip.py).
        import metastrip
        more = metastrip.check_keep([value])
        if more:
            problems.append(f"{where}: {node.path}: {more[0]}")
            return node.default
        return value.strip()

    if kind == "worktype" and value.strip():
        # A work's type, as DataCite names it (lib/worktypes.py).
        import worktypes
        try:
            return worktypes.normalize(value)
        except ValueError as exc:
            problems.append(f"{where}: {node.path}: {exc}")
            return node.default

    if kind in ("doi", "isbn", "url", "contact", "period") and value.strip():
        # The book's identifiers, each checked as lib/identifiers.py says:
        # a DOI and an ISBN kept in the form a record takes them.
        import identifiers
        try:
            return identifiers.CHECKS[kind](value)
        except ValueError as exc:
            problems.append(f"{where}: {node.path}: {exc}")
            return node.default

    if kind == "language" and not LANGUAGE_RE.match(value):
        problems.append(f"{where}: {node.path} is {value!r}, which is not a "
                        "language tag such as en, en-US, or es-MX")
        return node.default
    return value


def _coerce_tree(node, values, where, problems, origin=None, at=()):
    """values checked against node's schema. A problem names where, or,
    given origin (_origin), the file that gave the value its key's path
    from the block, at, leads to."""
    out = {}
    for name, child in node.keys.items():
        present = values.get(name) if isinstance(values, dict) else None
        if child.is_section:
            out[name] = _coerce_tree(child, present or {}, where, problems, origin,
                                     at + (name,))
        else:
            here = origin(at + (name,)) if origin else where
            out[name] = _coerce(child, present, here, problems)
    # Anything the schema does not declare only reaches here when unknown
    # keys were allowed. It is carried through untouched so that writing
    # the config back out does not lose it.
    if isinstance(values, dict):
        for name, value in values.items():
            if name not in node.keys:
                out[name] = value
    return out


def _origin(blocks, fallback):
    """A function of a key's path that names the file whose block gave it
    its value: the last of blocks, [(source, block)] in increasing
    precedence, that holds the path, as _merge takes them; else fallback,
    the value being the schema's default."""
    def origin(path):
        found = fallback
        for source, block in blocks:
            node = block
            for part in path:
                if not isinstance(node, dict) or part not in node:
                    break
                node = node[part]
            else:
                found = source
        return found
    return origin


# --------------------------------------------------------------------------
# resolving
# --------------------------------------------------------------------------

class Resolved:
    """The settled configuration for one target."""

    def __init__(self, project, settings, target, warnings):
        self.project = project
        self.settings = settings
        self.target = target
        self.warnings = warnings

    def __getitem__(self, dotted):
        node = self.settings
        for part in dotted.split("."):
            node = node[part]
        return node


def resolve(schema, project_schema, documents, target=None,
            allow_unknown=False):
    """Settle one target's configuration. Raises ConfigError on any problem.

    documents are in increasing precedence: a project file first, then the
    tool's own file. Either may carry a `project:` block, so a directory
    holding only one of them still stands alone.

    allow_unknown turns an undeclared key from an error into a warning. A
    typo that silently does nothing is the failure this schema exists to
    prevent, so refusing is the default; the flag is for reading a config
    written for a newer version of the tools.
    """
    problems, warnings = [], []
    soft = warnings if allow_unknown else None

    # ---- project layer ---------------------------------------------------
    project_raw = project_schema.defaults()
    # The book is one book whichever file names it: two that say different
    # things about it (two titles, two languages, two orders) stop the run,
    # since either answer would be wrong for someone.
    for key, sources, value, other in project_conflicts(documents):
        problems.append(
            f"project.{key} is {value!r} in {sources[0]} and {other!r} in "
            f"{sources[1]}. A book is described once: give it the same value "
            "in each, or set it in one file only.")
    for doc in documents:
        project_raw = _merge(project_schema.root, project_raw,
                             doc.project, doc.source, problems, soft,
                             "project")

    # ---- settings layers -------------------------------------------------
    settings_raw = schema.defaults()
    for doc in documents:
        settings_raw = _merge(schema.root, settings_raw, doc.defaults,
                              doc.source, problems, soft, "defaults")

    target_block, target_source = None, None
    if target is not None:
        for doc in documents:
            if target in doc.targets:
                target_block = doc.targets[target] or {}
                target_source = doc.source
        if target_block is None:
            available = sorted({t for doc in documents for t in doc.targets})
            listed = ", ".join(available) if available else "none are defined"
            raise ConfigError(f"no target named {target!r} ({listed})")
        settings_raw = _merge(schema.root, settings_raw, target_block,
                              target_source, problems, soft,
                              f"targets.{target}")

    # A target-only setting in the defaults block would apply to every
    # target at once, which is never what it means.
    for name, child in schema.keys.items():
        if not child.target_only:
            continue
        for doc in documents:
            if name in (doc.defaults or {}):
                problems.append(
                    f"{doc.source}: {name} belongs to a target, not to "
                    "defaults, because it has to differ between them")

    # And the reverse: a book-level setting in a target would apply to the
    # whole book or to nothing, depending on the order of the targets, since
    # it's read once, from the first.
    if target_block:
        for name, child in schema.keys.items():
            if child.book_level and target_block.get(name) not in (None, {}, []):
                problems.append(
                    f"{target_source}: {name} belongs to defaults, not to "
                    f"target {target!r}, because the whole book shares it")
                continue
            # A key of a section that's the book's alone (media.fix_names),
            # its section otherwise a target's too.
            given = target_block.get(name)
            for key, grandchild in (child.keys or {}).items():
                if grandchild.book_level and isinstance(given, dict) \
                        and given.get(key) not in (None, {}, []):
                    problems.append(
                        f"{target_source}: {name}.{key} belongs to defaults, not to "
                        f"target {target!r}, because the whole book shares it")

    if problems:
        raise ConfigError(projectpaths.lines(*problems))

    # A deprecated setting is read and does nothing, so a file that gives
    # one is said to, wherever it's given: under defaults, and in the
    # target being settled, or in every target where none is.
    for doc in documents:
        blocks = [("defaults", doc.defaults)]
        if target is None:
            blocks += [(f"targets.{name}", block) for name, block in doc.targets.items()]
        elif target in doc.targets:
            blocks.append((f"targets.{target}", doc.targets[target]))
        for block_name, block in blocks:
            for dotted, node in _deprecated_given(schema.root, block):
                warnings.append(f"{doc.source}: {dotted}, under {block_name}, is "
                                f"deprecated: {node.deprecated}")

    # A problem names the file that gave the value, not the last read.
    where = documents[-1].source if documents else "configuration"
    project = _coerce_tree(project_schema.root, project_raw, where, problems, _origin(
        [(doc.source, doc.project) for doc in documents], where))
    settings = _coerce_tree(schema.root, settings_raw, where, problems, _origin(
        [(doc.source, doc.defaults) for doc in documents]
        + ([(target_source, target_block)] if target_block is not None else []), where))
    if problems:
        raise ConfigError(projectpaths.lines(*problems))

    # A setting marked default_from_target names where this target's work
    # goes, and defaults to the target's own name so that two targets in
    # the same format cannot write over each other. Driven by the schema
    # rather than by a key name, because the conversion and packaging
    # schemas each have such a setting and they are not called the same
    # thing.
    if target is not None:
        for name, child in schema.keys.items():
            if child.default_from_target and not settings.get(name):
                settings[name] = target

    # Every name that becomes a folder or a file follows one rule, since
    # each is joined to the book's folder as it's written.
    what = f"{target_source or where}: {schema.noun} {target!r}"
    if target is not None:
        problem = name_problem(target, f"{target_source or where}: a {schema.noun}")
        if problem:
            problems.append(problem)
        for name, child in schema.keys.items():
            if not child.default_from_target or settings.get(name) == target:
                continue
            value = str(settings.get(name))
            if value in (".", "./") and _laid_out(target_source or where):
                # A project has no such place: the folder it would name
                # is output/ itself, which holds every target and the
                # run's own files.
                problems.append(
                    f"{what} has {name}: {value!r}. Each target is written to a folder "
                    f"of its own under output/: take the setting out, or give it a name "
                    f"({target}, say).")
                continue
            if value in (".", "./"):
                # A book kept in one folder, as versions through 0.10 read
                # it, wrote a target beside its sources this way. No run
                # reads such a folder; util/move-to-src.py, which does,
                # takes the setting out.
                warnings.append(
                    f"{what} has {name}: {value}, which wrote it into the book's own "
                    "folder. Each target is written to a folder of its own now, and "
                    f"util/move-to-src.py takes this setting out; give it a name "
                    f"({target}, say) to choose the folder.")
                continue
            problem = name_problem(value, f"{what}'s {name}")
            if problem:
                problems.append(problem)
        part = settings.get("part") if schema.node("part") is not None else None
        if part:
            declared_parts = project.get("parts") if isinstance(project.get("parts"), dict) else {}
            known = list(declared_parts) or ["book", "slides"]
            if part not in known:
                problems.append(
                    f"{what} has part: {part}, and "
                    + (f"the project's parts are {', '.join(map(str, known))}."
                       if declared_parts else
                       "the project names no parts, so its one part is book, "
                       "or slides for a folder of decks."))
        if schema.node("filename") is not None and settings.get("filename"):
            problem = filename_problem(settings["filename"], f"{what}'s filename")
            if problem:
                problems.append(problem)
    # A file a target writes is named after the identifier when its
    # filename isn't set, so the identifier is held to a file's rule too.
    if project.get("identifier"):
        problem = filename_problem(project["identifier"], f"{where}: project.identifier")
        if problem:
            problems.append(problem)
    more, warned = parts_problems(project, where)
    problems.extend(more)
    warnings.extend(warned)
    if problems:
        raise ConfigError(projectpaths.lines(*problems))

    # A run of one part takes what the part says of its own (PART_OWN) in
    # place of the project's, and the project's where it says nothing.
    # The one exception: the project's contents order a book's pages and
    # its numbering numbers them, so a part that isn't a book (the decks)
    # and sets neither is given neither.
    part = projectpaths.run_part()
    declared = project.get("parts") if isinstance(project.get("parts"), dict) else {}
    own = declared.get(part) if part and isinstance(declared.get(part), dict) else {}
    changes = {key: own[key] for key in PART_OWN if own.get(key) is not None}
    if not projectpaths.contents_apply() and own.get("kind") != "book":
        changes.setdefault("contents", [])
        changes.setdefault("numbering", False)
    # The work's type: the part's, then the project's, and otherwise what
    # the part's kind is taken for, or the project's kind where it names
    # no parts (lib/worktypes.py).
    if changes.get("licenses") is not None:
        import licenses
        changes["licenses"] = licenses.check_entries(changes["licenses"], "licenses")[0]
    import worktypes
    if changes.get("work_type"):
        changes["work_type"] = worktypes.normalize(changes["work_type"])
    elif not project.get("work_type"):
        changes["work_type"] = worktypes.default(own.get("kind") or project.get("kind"))
    if changes:
        project = dict(project, **changes)
    return Resolved(project, settings, target, warnings)


def target_names(documents):
    """Every target defined across the documents, in declaration order."""
    names = []
    for doc in documents:
        for name in doc.targets:
            if name not in names:
                names.append(name)
    return names


# --------------------------------------------------------------------------
# names
# --------------------------------------------------------------------------

def declared_targets(path):
    """The targets a settings file declares, {name: its block}, in the
    file's order, as written and unresolved; {} for a file that isn't
    there, can't be read, or declares none."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        return {}
    declared = data.get("targets") if isinstance(data, dict) else None
    if not isinstance(declared, dict):
        return {}
    return {str(name): (block if isinstance(block, dict) else {})
            for name, block in declared.items()}


def part_kinds(project_path):
    """{part: kind} for each part project.yaml names (project.parts), its
    kind book where it gives none; {} for a project that names none, or a
    file that isn't there or can't be read."""
    try:
        with open(project_path, encoding="utf-8") as fh:
            data = safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        return {}
    block = data.get("project") if isinstance(data, dict) else None
    parts = block.get("parts") if isinstance(block, dict) else None
    if not isinstance(parts, dict):
        return {}
    return {str(name): str((value.get("kind") if isinstance(value, dict) else None)
                           or "book") for name, value in parts.items()}


def pages_target(conversion_path, includes, part, default_part, deck_parts=()):
    """The html target whose pages a package holds, as (its name, its
    output_dir or "", its part), or None when there's none: the first
    target the package's includes names that conversion.yaml declares
    with format html, from whichever part but those of deck_parts, whose
    decks a package holds beside the pages (lib/packagedecks.py); where
    includes names none, the first html target made from part, unless it
    names a target of one of deck_parts, which makes it a package of
    decks alone. With no target declared at all, a run has one implied,
    html, from the project's own part. The name and the output_dir
    become a folder under output/, so each is held to the rule for one
    (ConfigError)."""
    declared = declared_targets(conversion_path) or {"html": {"format": "html"}}

    def made_from(block):
        return str(block.get("part") or "").strip() or default_part
    html = [(name, block) for name, block in declared.items()
            if str(block.get("format") or "") == "html"
            and made_from(block) not in deck_parts]
    chosen = next(((name, block) for wanted in includes or ()
                   for name, block in html if name == str(wanted)), None)
    decks_alone = any(made_from(declared[str(wanted)]) in deck_parts
                      for wanted in includes or () if str(wanted) in declared)
    if chosen is None and not decks_alone:
        chosen = next(((name, block) for name, block in html if made_from(block) == part),
                      None)
    if chosen is None:
        return None
    name, block = chosen
    folder = str(block.get("output_dir") or "")
    for value, what in ((name, "a target"), (folder, f"target {name}'s output_dir")):
        problem = name_problem(value, f"{conversion_path}: {what}") if value else None
        if problem:
            raise ConfigError(problem)
    return name, folder, made_from(block)


def suggest_name(text):
    """A name the rule takes, made from one it doesn't, or "" if none can
    be: lowercase, each run of other characters a hyphen, a letter first."""
    name = re.sub(r"[^a-z0-9_-]+", "-", str(text).lower()).strip("-_")
    name = re.sub(r"^[^a-z]+", "", name)[:64].rstrip("-_")
    if not name or name in RESERVED_NAMES or name in DEVICE_NAMES:
        return ""
    return name


def _laid_out(where):
    """Whether the settings file named is a project's: its folder holds
    a src/ of folders and no file."""
    path = str(where).split(":", 1)[0] if os.path.exists(str(where).split(":", 1)[0]) \
        else str(where)
    if not os.path.isfile(path):
        return False
    return projectpaths.is_tree(os.path.dirname(os.path.abspath(path)))


def name_problem(name, what):
    """Why name can't be the folder of what ("target 'html'", say), or
    None when it can."""
    text = str(name)
    if text in RESERVED_NAMES:
        return (f"{what} is named {text!r}, which output/ keeps for its own "
                f"folder ({', '.join(RESERVED_NAMES)} are kept). Give it "
                "another name.")
    if not NAME_RE.match(text):
        better = suggest_name(text)
        return (f"{what} is named {text!r}, which isn't a name its folder "
                "can have. A name that becomes a folder is a lowercase "
                "letter, then lowercase letters, digits, - and _, 64 "
                "characters at most"
                + (f": {better}, say." if better and better != text else "."))
    if text in DEVICE_NAMES:
        return (f"{what} is named {text!r}, which Windows keeps for a "
                "device, so no folder there can have it. Give it another "
                "name.")
    return None


def filename_problem(value, what):
    """Why value can't be one file's name inside a folder, or None when it
    can. what is the setting, as a person would find it."""
    text = str(value)
    if not FILENAME_RE.match(text) or ".." in text:
        return (f"{what} is {text!r}, which isn't one file's name. It's "
                "written inside its own folder, so it's a letter or digit, "
                "then letters, digits, ., -, and _, with no '..' and no "
                "folders.")
    if text.split(".", 1)[0].lower() in DEVICE_NAMES:
        return (f"{what} is {text!r}, and Windows keeps "
                f"{text.split('.', 1)[0]!r} for a device, whatever follows "
                "the dot, so no file there can have it.")
    return None


def _inside_path_problem(value, what):
    """Why value can't be a path inside the project, or None."""
    text = str(value).replace("\\", "/")
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if not text.strip() or text.startswith("/") or re.match(r"^[A-Za-z]:", text) \
            or ".." in parts or not parts:
        return (f"{what} is {value!r}; it's a path inside the project's "
                "folder, written from there, with no '..'.")
    return None


# What a part may say of its own in place of the project's: a second book
# in a project (an instructor's version) is another course to an LMS and
# has its own order.
PART_OWN = ("identifier", "title", "contents", "numbering", "license", "licenses",
            "work_type")


def parts_problems(project, where):
    """What's wrong with project.parts and project.include, a part's
    license among them, as messages, and what to warn of."""
    problems, warnings = [], []
    parts = project.get("parts")
    if parts in (None, {}, []):
        parts = {}
    if not isinstance(parts, dict):
        problems.append(f"{where}: project.parts is a block of names, one "
                        "for each part (book:, slides:), each with its kind.")
        parts = {}
    for name, block in parts.items():
        what = f"{where}: part {name!r}"
        problem = name_problem(name, f"{where}: a part")
        if problem:
            problems.append(problem)
        if not isinstance(block, dict):
            problems.append(f"{what} is a block holding its kind "
                            f"({', '.join(PART_KINDS)}).")
            continue
        unknown = sorted(set(block) - {"kind", "from", "license", *PART_OWN})
        if unknown:
            problems.append(f"{what} has {', '.join(map(str, unknown))}, which a "
                            "part doesn't have: a part has kind, from, and "
                            "license, and may have an identifier, title, contents, "
                            "numbering, licenses, and work_type of its own.")
        identifier = block.get("identifier")
        if identifier is not None and not (isinstance(identifier, str)
                                           and NCNAME_RE.match(identifier)):
            problems.append(f"{what} has an identifier, {identifier!r}, that isn't one: "
                            "it's formed as the project's is (org.example.course.instructor).")
        title = block.get("title")
        if title is not None and not (isinstance(title, str) and title.strip()):
            problems.append(f"{what} has a title that isn't text.")
        if block.get("numbering") is not None and not isinstance(block["numbering"], bool):
            problems.append(f"{what} has numbering {block['numbering']!r}; it's true or "
                            "false.")
        if block.get("contents") is not None and not isinstance(block["contents"], list):
            problems.append(f"{what} has contents that aren't a list of its pages, as "
                            "project.contents is.")
        kind = block.get("kind")
        if kind not in PART_KINDS:
            problems.append((f"{what} has no kind" if kind is None
                             else f"{what} has kind {kind!r}")
                            + f"; a part's kind is one of {', '.join(PART_KINDS)}.")
        elif kind == "testbank":
            warnings.append(f"{what} has kind testbank, which is kept for the "
                            "test banks to come; nothing is built from it.")
        if block.get("work_type") is not None:
            import worktypes
            try:
                worktypes.normalize(block["work_type"])
            except ValueError as exc:
                problems.append(f"{what}'s work_type: {exc}")
        if block.get("licenses") is not None:
            import licenses
            problems.extend(f"{where}: {p}" for p in licenses.check_entries(
                block["licenses"], f"parts.{name}.licenses")[1])
        license = block.get("license")
        if license is not None and (not isinstance(license, str) or not license.strip()):
            problems.append(f"{what} has a license that isn't text; give its "
                            "SPDX identifier, CC-BY-4.0 say, or its name.")
        source = block.get("from")
        if source is not None:
            problems.extend(_from_problems(source, f"{what}'s from"))
    include = project.get("include")
    if include not in (None, []):
        if not isinstance(include, list):
            include = [include]
        for item in include:
            problem = _inside_path_problem(item, f"{where}: an entry of project.include")
            if problem:
                problems.append(problem)
    if project.get("fetch") not in (None, []):
        import fetchsettings
        problems.extend(f"{where}: {p}" for p in fetchsettings.entries(project)[1])
    return problems, warnings


def from_problems(source, what):
    """What's wrong with a part's from, each problem a sentence naming
    what: the check load gives it, for a run to make before the part is
    unpacked, since an unpacker is given its file and options."""
    return _from_problems(source, what)


def from_options(source):
    """A part's from's options as the list its unpacker is given: one
    alone may be written without a list. from_problems says which it may
    be given, and is asked before any is used."""
    options = source.get("options") if isinstance(source, dict) else None
    return [str(o) for o in (options if isinstance(options, list) else
                             [options] if options else [])]


def _from_problems(source, what):
    """What's wrong with a part's from: a path inside the project, or a
    mapping naming its file and unpacker, or the address and commit a
    repository is fetched from; either mapping with options, held to
    those UNPACKERS lists for its unpacker."""
    if isinstance(source, str):
        problem = _inside_path_problem(source, what)
        return [problem] if problem else []
    if not isinstance(source, dict):
        return [f"{what} is a path to the part's upstream file, or a block "
                "with file and unpacker."]
    problems = []
    if "address" in source:
        allowed = {"address", "commit", "unpacker", "options"}
        if not str(source.get("address") or "").startswith("https://"):
            problems.append(f"{what} has an address that isn't an https:// one.")
        else:
            # The rule a manifest's and project.fetch's addresses keep: in
            # ASCII, so the name checked is the name git looks up.
            import projectarchive
            why = projectarchive.url_problem(source["address"])
            if why:
                problems.append(f"{what} has an address that {why}"
                                + ("; give a name outside ASCII in its xn-- form"
                                   if not source["address"].isascii() else "") + ".")
        if source.get("commit") is not None and not isinstance(source["commit"], str):
            problems.append(f"{what} has a commit YAML reads as a number: put it in "
                            "quotes, as commit: \"…\".")
        elif not str(source.get("commit") or "").strip():
            problems.append(f"{what} names an address and no commit, which "
                            "the repository is fetched at.")
        elif not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", str(source["commit"])):
            problems.append(f"{what} has a commit that isn't a commit's full hash (40 "
                            "or 64 hex digits, as git log shows it): a branch or a tag "
                            "names whatever it's moved to.")
        if source.get("unpacker") not in (None, "cnx", "jekyll"):
            problems.append(f"{what} names a repository, which the cnx or the jekyll "
                            f"unpacker unpacks, not the {source.get('unpacker')} one.")
    else:
        allowed = {"file", "unpacker", "options"}
        if source.get("file") is None:
            problems.append(f"{what} has no file, the path to the part's "
                            "upstream file.")
        else:
            problem = _inside_path_problem(source["file"], f"{what}'s file")
            if problem:
                problems.append(problem)
    unknown = sorted(set(source) - allowed)
    if unknown:
        problems.append(f"{what} has {', '.join(map(str, unknown))}, which it "
                        f"doesn't take; it takes {', '.join(sorted(allowed))}.")
    unpacker = source.get("unpacker")
    if unpacker is not None and unpacker not in UNPACKERS:
        problems.append(f"{what} names the unpacker {unpacker!r}; it's one of "
                        f"{', '.join(UNPACKERS)}.")
    options = source.get("options")
    if options not in (None, []):
        if not isinstance(options, list):
            options = [options]
        if unpacker is None:
            problems.append(f"{what} gives options and no unpacker for them.")
        else:
            takes = UNPACKERS.get(unpacker, ())
            flags = [str(option).split("=", 1)[0] for option in options]
            problems.extend(f"{what} gives {flag} {flags.count(flag)} times in its options; "
                            f"the {unpacker} unpacker takes it once."
                            for flag in takes
                            if flags.count(flag) > 1 and flag not in UNPACKER_REPEATED)
            for option, flag in zip(options, flags):
                if flag not in takes:
                    problems.append(
                        f"{what} gives the option {option!r}, which the {unpacker} "
                        "unpacker doesn't take here"
                        + (f"; it takes {', '.join(takes)}." if takes else
                           "; it takes none."))
    return problems


# --------------------------------------------------------------------------
# writing
# --------------------------------------------------------------------------

# What a string in double quotes can't hold as it is, or a person reading
# it couldn't see: each written by its number, but a NUL and half of a
# surrogate pair, which no reader here takes, as U+FFFD.
_ESCAPED = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff\ud800-\udfff]")


def _numbered(found):
    character = found[0]
    if character in "\n\t":
        return {"\n": "\\n", "\t": "\\t"}[character]
    if character == "\0" or "\ud800" <= character <= "\udfff":
        return "\\uFFFD"
    return ("\\x%02X" if ord(character) < 256 else "\\u%04X") % ord(character)


def _reads_back(text):
    """Whether YAML reads a string written bare as itself, alone and in a
    list. A day is no such string (2026-12-28, with a time or without): it
    reads as a date, whose words are the same, and which a setting that
    takes text refuses (_coerce)."""
    try:
        read = [yaml.load("k: " + text, Loader=SafeLoader)["k"],
                *yaml.load("[" + text + "]", Loader=SafeLoader)]
    except (yaml.YAMLError, KeyError, TypeError):
        return False
    return read == [text, text]


def _scalar(value, kind=None):
    """YAML for one value, quoted whenever leaving it bare would change it;
    kind is the type of the setting it's for, where there's one, since a
    day is written bare for a setting that takes a date, as a person
    writes it there."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_scalar(v) for v in value) + "]"
    if isinstance(value, dict):
        # A person, an organization, or a section of the book's metadata
        # written as a mapping (lib/people.py), each of its values quoted
        # as one on its own is.
        return "{" + ", ".join(f"{_scalar(k)}: {_scalar(v)}" for k, v in value.items()) + "}"
    text = str(value)
    if text == "":
        return '""'
    if kind == "date" and DATE_RE.fullmatch(text):
        return text
    # Quote anything YAML would read as something other than this string:
    # the boolean words, anything that looks numeric, and anything
    # carrying syntax.
    risky = (text.lower() in TRUE_WORDS | FALSE_WORDS | {"null", "~"}
             or re.match(r"^[-+]?[\d.]+([eE][-+]?\d+)?$", text)
             or text[0] in "&*!%@`[]{}>|#,?:-'\""
             # A comma is harmless in a plain scalar and separates items
             # inside a flow sequence, and this is used for both, so it
             # has to be quoted either way.
             or "," in text
             or ": " in text or text != text.strip()
             # And what YAML itself reads as something else or can't read:
             # a colon at its end, " #", which begins a comment, and 1:30,
             # which is ninety.
             or _ESCAPED.search(text) or not _reads_back(text))
    if risky:
        return '"' + _ESCAPED.sub(
            _numbered, text.replace("\\", "\\\\").replace('"', '\\"')) + '"'
    return text


def _wrap_comment(text, indent, width=74):
    out, line = [], f"{indent}#"
    for word in text.split():
        if len(line) + 1 + len(word) > width:
            out.append(line)
            line = f"{indent}#"
        line += " " + word
    if line.strip() != "#":
        out.append(line)
    return out


def _write_tree(node, values, lines, depth, skip_target_only, only=None):
    """Each setting of node at its value, with its description above it;
    only: the names to write, when not all of them."""
    indent = "  " * depth
    extra = [k for k in (values or {}) if k not in node.keys]
    if extra:
        lines.append("")
        lines += _wrap_comment(
            "Not declared by this version's schema, so it was read but not "
            "used. It is written back unchanged in case a newer version "
            "understands it.", indent)
        for name in extra:
            rendered = yaml.safe_dump({name: values[name]},
                                      default_flow_style=False,
                                      sort_keys=False, allow_unicode=True)
            lines += [indent + l for l in rendered.rstrip().splitlines()]
    for name, child in node.keys.items():
        if child.target_only and skip_target_only:
            continue
        if only is not None and name not in only:
            continue
        if child.deprecated:
            continue
        lines.append("")
        if child.description:
            lines += _wrap_comment(child.description, indent)
        if child.is_section:
            lines.append(f"{indent}{name}:")
            _write_tree(child, (values or {}).get(name) or {}, lines,
                        depth + 1, skip_target_only)
        else:
            value = (values or {}).get(name)
            if child.type == "opaque":
                rendered = yaml.safe_dump(
                    {name: value}, default_flow_style=False,
                    sort_keys=False, allow_unicode=True).rstrip()
                lines += [indent + l for l in rendered.splitlines()]
            elif child.type == "text" and isinstance(value, str) \
                    and value.strip():
                # A block scalar for anything with real line breaks, a
                # plain one otherwise. A single line of prose that happens
                # to end in a newline would otherwise be written quoted
                # with the newline inside the quotes -- valid, and
                # miserable to edit, which matters because a footer is the
                # setting people most often change by hand.
                body = value.strip()
                if "\n" in body:
                    lines.append(f"{indent}{name}: |")
                    for l in body.splitlines():
                        lines.append(f"{indent}  {l}")
                else:
                    lines.append(f"{indent}{name}: {_scalar(body)}")
            else:
                lines.append(f"{indent}{name}: {_scalar(value, child.type)}")


def _write_target(node, overrides, target_name, lines, depth):
    """One target block: its own settings in full, its overrides as deltas.

    A setting marked target_only has no other home. It cannot go in the
    defaults block, because a format or an output directory applied to
    every target at once is not a thing anyone means. So it is written
    here complete, with its description, the same way the defaults block
    writes everything else -- otherwise five settings would exist, be
    read, and be documented nowhere a reader would look.

    Everything else is written only where the target differs from the
    defaults. Repeating every inherited setting in every target would
    make the defaults block decorative and the file unreadable.
    """
    indent = "  " * depth
    for name, child in node.keys.items():
        if not child.target_only or child.deprecated:
            continue
        # The declared default, never the value resolving would derive
        # from it. Writing a derived value pins it: a filename worked out
        # from the book's identifier, written into the file as a literal,
        # stops following the identifier the moment either changes. An
        # empty value here re-derives on every run, and the description
        # above it says what it derives to.
        value = overrides[name] if name in overrides else child.default
        lines.append("")
        if child.description:
            lines += _wrap_comment(child.description, indent)
        lines.append(f"{indent}{name}: {_scalar(value, child.type)}")

    rest = {k: v for k, v in overrides.items()
            if k in node.keys and not node.keys[k].target_only
            and not node.keys[k].deprecated}
    if rest:
        lines.append("")
        lines += _wrap_comment(
            "Overrides of the defaults above. Anything not named here is "
            "inherited.", indent)
        _emit_overrides(node, rest, lines, depth)
    elif not any(c.target_only for c in node.keys.values()):
        lines += _wrap_comment("Uses the defaults unchanged.", indent)


def _sample_header(schema, notes):
    """The comment a written configuration opens with: which file it is,
    where its contents come from, and the run's notes."""
    lines = [
        f"# Configuration for {os.path.basename(schema.source)}"
        .replace("schema-", "").replace(".yaml", ""),
        "#",
        "# Written from the schema, so every setting the tools read, but a",
        "# deprecated one, is below with its description. Values are your",
        "# own where you set one and the documented default otherwise.",
    ]
    return lines + [f"# {note}" for note in notes]


def write_project(project_schema, values, path, notes=()):
    """Write a complete project.yaml: the project block alone, every
    setting at its value with its description above it, as write_config
    writes the other two. values: the resolved project, contents included."""
    lines = _sample_header(project_schema, notes)
    lines.append("")
    lines.append("project:")
    _write_tree(project_schema.root, values, lines, 1, skip_target_only=True)
    text = "\n".join(lines).rstrip() + "\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return text


# The two project settings with no useful default: a file that leaves one
# at its default hasn't named the book, whatever it declares.
UNNAMED_DEFAULTS = {"identifier": "book", "title": "Untitled"}


def project_conflicts(documents):
    """Each project setting two files give different values: (key, (first
    file, second file), first value, second value). An explicit null clears
    a setting rather than giving it a value, so it conflicts with nothing."""
    seen, found = {}, []
    for doc in documents:
        for key, value in (doc.project or {}).items():
            if value is None:
                continue
            if key in seen and seen[key][1] != value:
                found.append((key, (seen[key][0], doc.source), seen[key][1], value))
            seen[key] = (doc.source, value)
    return found


def declared_project(documents):
    """The project settings the files declare, keys to values, a later file
    over an earlier one, without an identifier or a title left at its
    default, which names nothing."""
    found = {}
    for doc in documents:
        found.update(doc.project or {})
    return {k: v for k, v in found.items() if UNNAMED_DEFAULTS.get(k) != v}


def project_sample_values(project, declared, hint, contents, hint_contents,
                          notes=()):
    """What project-sample.yaml holds, and the notes at its top: the project
    as settled, with these contents, and for what no file declares, what
    the sources say about the book (hint, from convert.py: another file's
    project: block, which that file's half alone reads, under "project";
    a master file's title, authors, and language; its order as
    "contents", used when hint_contents). Returns (values, notes, used)."""
    values = dict(project)
    values["contents"] = contents
    # A release's day the run gave an unset published (projectarchive.dated)
    # is no setting of the files', and set, it would change the inputs.
    if "published" not in declared:
        values["published"] = ""
    extra = [n for n in notes if not n.startswith("manifest.")]
    used = []
    other = hint.get("project") or {}
    for key, value in other.items():
        if key not in declared:
            values[key] = value
    if other:
        extra.append(f"From {hint.get('project_source') or 'another file'}: "
                     + ", ".join(sorted(other)) + ".")
    for key in ("title", "authors", "language"):
        if hint.get(key) and key not in declared and key not in other:
            values[key] = hint[key]
            used.append(key)
    if hint_contents and hint.get("contents") and "contents" not in other:
        values["contents"] = hint["contents"]
        used.append("contents")
        extra = [n for n in extra if not n.startswith("contents was missing")]
    if used:
        extra.append(f"From {hint.get('source') or 'the sources'}: "
                     + ", ".join(used) + ". Check them.")
    named = {**declared, **other}
    if any(UNNAMED_DEFAULTS.get(k) == values.get(k) or k not in named
           for k in UNNAMED_DEFAULTS):
        extra.append("identifier and title are the two settings with no useful "
                     "default: set them below.")
    return values, extra, used


def inline_project(path):
    """The project: block a packaging.yaml or conversion.yaml holds, or
    None: read leniently, since it's asked only to say where the book is
    named, and the file's own reader reports what's wrong with it."""
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            data = safe_load(handle)
    except (OSError, yaml.YAMLError):
        return None
    block = data.get("project") if isinstance(data, dict) else None
    return block if isinstance(block, dict) and block else None


def _blocks(path):
    """A conversion.yaml's defaults, and {target: its block}, as given:
    read leniently, as inline_project reads, a file that can't be read
    or a block that isn't one an empty one."""
    data = None
    if path and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as handle:
                data = safe_load(handle)
        except (OSError, yaml.YAMLError):
            pass
    data = data if isinstance(data, dict) else {}
    defaults, targets = data.get("defaults"), data.get("targets")
    return defaults if isinstance(defaults, dict) else {}, {
        str(name): block if isinstance(block, dict) else {}
        for name, block in (targets.items() if isinstance(targets, dict) else ())}


def _given(block, setting):
    """The values a block of a conversion.yaml gives a setting (group.name),
    either way it may be written."""
    group, _, name = setting.partition(".")
    nested = block.get(group)
    return [value for value in (nested.get(name) if isinstance(nested, dict) else None,
                                block.get(setting)) if value is not None]


def reference_docs(path):
    """The files slides.reference_doc names in a conversion.yaml, in its
    defaults and its targets, as given (_blocks), for a run to know that a
    PowerPoint file named there isn't a deck."""
    defaults, targets = _blocks(path)
    return [value.strip() for block in [defaults, *targets.values()]
            for value in _given(block, "slides.reference_doc")
            if isinstance(value, str) and value.strip()]


def target_references(path, part, default_part):
    """[(setting, the file it names, target)] of the reference documents a
    run of the part reads, by a conversion.yaml as given (_blocks), for
    the run to ask their sizes before its settings are resolved: each
    target's docx.reference_doc, and a pptx target's slides.reference_doc."""
    defaults, targets = _blocks(path)
    found = []
    for target, block in targets.items():
        if (str(block.get("part") or "").strip() or default_part) != part:
            continue
        for setting in ("docx.reference_doc", "slides.reference_doc"):
            if setting.startswith("slides.") \
                    and (block.get("format") or defaults.get("format")) != "pptx":
                continue
            given = _given(block, setting) or _given(defaults, setting)
            if given and isinstance(given[0], str) and given[0].strip():
                found.append((setting, given[0].strip(), target))
    return found


def write_config(schema, project_schema, resolved_defaults, targets, path,
                 notes=(), include_project=True, omit=()):
    """Write a complete configuration file.

    Complete is the point: every declared setting appears, at its resolved
    value, with its description above it, but a deprecated one, which a
    sample put to use would only have the run warn of. A generated file that omits
    settings is how the old sample writer silently dropped three of them,
    and a web front end that has to round-trip a config cannot work from
    anything less.

    Targets carry only what differs from the defaults, so the defaults
    block keeps meaning something and the file stays readable.

    omit: sections a project's layout gives no say (sidecars and reports,
    where each has its one place), left out of the defaults and of every
    target: a sample put to use is read by a run, which stops at a
    setting it can't follow.
    """
    lines = _sample_header(schema, notes)

    # The project block is written inline only when the file being sampled
    # already holds one, so a directory holding only this file still stands
    # alone and renaming the sample loses nothing. Otherwise it's left to
    # project.yaml, which both halves read: two copies of the same setting
    # means one of them is stale the moment either is edited -- and the one
    # that wins is not the one a reader would expect.
    # include_project: True for every project setting at its resolved value,
    # or the block the file holds, as a mapping, for those settings alone:
    # a sample renamed over the file then declares what the file declared,
    # nothing project.yaml or a default supplies besides.
    if isinstance(include_project, dict):
        lines.append("")
        lines.append("project:")
        _write_tree(project_schema.root, include_project, lines, 1,
                    skip_target_only=True, only=set(include_project))
    elif include_project:
        lines.append("")
        lines.append("project:")
        _write_tree(project_schema.root, resolved_defaults.project, lines, 1,
                    skip_target_only=True)
    else:
        lines.append("")
        lines += _wrap_comment(
            "The book's own details -- its identifier, title, language, "
            "and contents -- are in project.yaml, which both halves read.",
            "")

    lines.append("")
    lines.append("defaults:")
    _write_tree(schema.root, resolved_defaults.settings, lines, 1,
                skip_target_only=True,
                only={k for k in schema.root.keys if k not in omit} if omit else None)

    lines.append("")
    lines.append("targets:")
    if not targets:
        lines += _wrap_comment(
            "No targets defined. A target names one rendering and may "
            "override any default above.", "  ")
    for name, overrides in targets.items():
        lines.append("")
        lines.append(f"  {name}:")
        _write_target(schema.root, {k: v for k, v in (overrides or {}).items()
                                    if k not in omit}, name, lines, 2)

    text = "\n".join(lines).rstrip() + "\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return text


def _flatten(node, values, prefix=""):
    out = {}
    for name, value in (values or {}).items():
        child = node.keys.get(name)
        if child is None:
            continue
        if child.is_section:
            out.update(_flatten(child, value, f"{prefix}{name}."))
        else:
            out[f"{prefix}{name}"] = value
    return out


def _emit_overrides(node, values, lines, depth):
    indent = "  " * depth
    for name, value in (values or {}).items():
        child = node.keys.get(name)
        if child is None or child.deprecated:
            continue
        if child.is_section:
            inner = _flatten(child, value)
            if not inner:
                continue
            lines.append(f"{indent}{name}:")
            _emit_overrides(child, value, lines, depth + 1)
        else:
            lines.append(f"{indent}{name}: {_scalar(value, child.type)}")

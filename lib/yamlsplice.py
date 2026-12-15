#!/usr/bin/env python3
"""Changing a few settings in a YAML file without rewriting it: each value
is spliced into the text where PyYAML's composer says it starts and ends,
a new key is added after the key it belongs beside, and a key taken out
takes its lines with it, every other byte left as it was, comments, a
byte-order mark, and line endings included.

edit(text, changes) returns the new text, or raises Unspliced where the
file can't be changed so: a block in flow style ({...}), a key whose
value shares its line with another key's, or a result that doesn't read
back as the settings intended. The caller then writes the file afresh and
says its comments weren't kept.

A change is (path, value), path a tuple of keys from the top
(("project", "version")), value the new value or DELETE; a new key is
added after the first of its "after" keys the mapping has, or after the
mapping's last key.

A top-level block the reader takes as the block or nothing
(oerconfig.HOLLOW_BLOCKS: project and defaults) is taken out with its
last key, lines and all, rather than left holding nothing; and a key
added to such a block written with nothing in it (defaults: alone) goes
under it. A target's block is left as it is when emptied, since an empty
one still names the target.

Copyright 2026 Robert Szarka
License: MIT (see LICENSE)
"""

import copy

import yaml

import oerconfig

DELETE = object()


class Unspliced(Exception):
    """The text can't be changed by splicing; the reason is the message."""


def _compose(text):
    try:
        return yaml.compose(text, Loader=oerconfig.SafeLoader)
    except yaml.YAMLError as exc:
        raise Unspliced(f"it isn't YAML PyYAML can read ({str(exc).splitlines()[0]})")


def _end(node):
    """Where a value's own text ends: a scalar's or a flow collection's
    end, and a block collection's last child's."""
    if isinstance(node, yaml.ScalarNode) or getattr(node, "flow_style", False):
        return node.end_mark.index
    if isinstance(node, yaml.MappingNode):
        ends = [_end(v) for _, v in node.value] + [k.end_mark.index for k, _ in node.value]
    else:
        ends = [_end(v) for v in node.value]
    return max(ends) if ends else node.start_mark.index


def _line_start(text, index):
    return text.rfind("\n", 0, index) + 1


def _line_end(text, index):
    """The index just past the end of the line index is on, its line end
    included; index itself where it's just past a line end already, as a
    block scalar's end is."""
    if index > 0 and text[index - 1] == "\n":
        return index
    found = text.find("\n", index)
    return len(text) if found < 0 else found + 1


def _find(node, path):
    """The mapping node at path, or None."""
    for key in path:
        if not isinstance(node, yaml.MappingNode):
            return None
        node = next((v for k, v in node.value
                     if isinstance(k, yaml.ScalarNode) and k.value == key), None)
        if node is None:
            return None
    return node


def _flow(value, style=None):
    """value written as YAML on one line, text in the quotes style names
    (" or ') where it's given."""
    text = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True,
                          width=float("inf"), sort_keys=False,
                          default_style=style if isinstance(value, str) and style in ('"', "'")
                          else None)
    if text.endswith("\n...\n"):
        text = text[:-5]
    text = text.rstrip("\n")
    if "\n" in text:
        raise Unspliced("a value would take more than one line")
    return text


def _block(value, indent):
    """value written in block style, each line indented by indent."""
    text = yaml.safe_dump(value, default_flow_style=False, allow_unicode=True,
                          width=100, sort_keys=False, indent=2)
    return "".join(" " * indent + line + "\n" for line in text.splitlines())


def _is_nested(value):
    return isinstance(value, list) and any(isinstance(v, (dict, list)) for v in value) \
        or isinstance(value, dict) and any(isinstance(v, (dict, list)) for v in value.values())


def _lines(key, value, column, newline):
    """A key and its value as lines at column."""
    pad = " " * column
    if _is_nested(value):
        return (pad + _flow(key) + ":" + newline
                + _block(value, column + 2).replace("\n", newline))
    return pad + _flow(key) + ": " + _flow(value) + newline


def _apply(data, path, value):
    """The settings as intended: data with value at path, or without it."""
    node = data
    for key in path[:-1]:
        if isinstance(node, dict) and node.get(key) is None:
            node[key] = {}
        node = node.get(key) if isinstance(node, dict) else None
        if not isinstance(node, dict):
            raise Unspliced("a block holds something other than settings")
    if value is DELETE:
        node.pop(path[-1], None)
    else:
        node[path[-1]] = value


def _settled(value):
    """value with an empty block taken as no block, as YAML reads a key
    whose last setting was taken out."""
    if isinstance(value, dict):
        return {k: _settled(v) for k, v in value.items()} or None
    if isinstance(value, list):
        return [_settled(v) for v in value]
    return value


def edit(text, changes, after=None):
    """text with changes made (see the module's docstring); after maps a
    new key's path to the keys it goes after, in order of preference."""
    after = after or {}
    newline = "\r\n" if "\r\n" in text else "\n"
    expected = copy.deepcopy(oerconfig.safe_load(text) or {})
    for path, value in changes:
        _apply(expected, path, value)
    for path, value in changes:
        root = _compose(text)
        if root is None:
            raise Unspliced("the file is empty")
        mapping = _find(root, path[:-1])
        hollow = len(path) == 2 and path[0] in oerconfig.HOLLOW_BLOCKS \
            and isinstance(root, yaml.MappingNode) and not root.flow_style
        if hollow and isinstance(mapping, yaml.ScalarNode) \
                and mapping.tag == "tag:yaml.org,2002:null" and mapping.value == "":
            # A block written with nothing in it: a key added goes under its
            # line, which keeps any comment on it.
            if value is DELETE:
                continue
            key = next(k for k, v in root.value if v is mapping)
            at = _line_end(text, key.end_mark.index)
            lines = _lines(path[-1], value, key.start_mark.column + 2, newline)
            if at == len(text) and not text.endswith("\n"):
                lines = newline + lines
            text = text[:at] + lines + text[at:]
            continue
        if mapping is None and value is not DELETE and len(path) == 2 \
                and isinstance(root, yaml.MappingNode) and not root.flow_style \
                and _find(root, path[:1]) is None:
            # A block the file doesn't have yet, at its end.
            text += ("" if text.endswith("\n") or not text else newline) \
                + _flow(path[0]) + ":" + newline + _lines(path[-1], value, 2, newline)
            continue
        if mapping is None:
            if value is DELETE:
                continue
            raise Unspliced(f"it has no {'.'.join(path[:-1])} block to add to")
        if not isinstance(mapping, yaml.MappingNode) or mapping.flow_style:
            raise Unspliced(f"its {'.'.join(path[:-1]) or 'top'} is in flow style or isn't "
                            "a block of settings")
        pairs = mapping.value
        index = next((i for i, (k, _) in enumerate(pairs) if k.value == path[-1]), None)
        if index is not None:
            key, old = pairs[index]
            # Another key on the same line is flow style in all but name.
            for other, _ in pairs:
                if other is not key and other.start_mark.line == key.start_mark.line:
                    raise Unspliced(f"{path[-1]} shares its line with another key")
            start = _line_start(text, key.start_mark.index)
            end = _line_end(text, max(_end(old), key.end_mark.index))
            if value is DELETE and hollow and len(pairs) == 1:
                # The block's last key: the block goes with it.
                outer = next(k for k, v in root.value if v is mapping)
                start = _line_start(text, outer.start_mark.index)
            if value is DELETE:
                text = text[:start] + text[end:]
                continue
            inline = (isinstance(old, yaml.ScalarNode) or old.flow_style) \
                and old.start_mark.line == key.start_mark.line \
                and old.end_mark.line == key.start_mark.line \
                and getattr(old, "style", None) not in ("|", ">") and not _is_nested(value)
            if inline and old.end_mark.index > old.start_mark.index:
                text = (text[:old.start_mark.index]
                        + _flow(value, getattr(old, "style", None))
                        + text[old.end_mark.index:])
            else:
                ending = text[start:end]
                lines = _lines(path[-1], value, key.start_mark.column, newline)
                if not ending.endswith("\n"):
                    lines = lines[:-len(newline)]
                text = text[:start] + lines + text[end:]
            continue
        if value is DELETE:
            continue
        if not pairs:
            raise Unspliced(f"its {'.'.join(path[:-1])} block is empty")
        column = pairs[0][0].start_mark.column
        place = None
        for name in after.get(path, ()):
            place = next((i for i, (k, _) in enumerate(pairs) if k.value == name), None)
            if place is not None:
                break
        if place is None:
            place = len(pairs) - 1
        key, old = pairs[place]
        at = _line_end(text, max(_end(old), key.end_mark.index))
        lines = _lines(path[-1], value, column, newline)
        if at == len(text) and not text.endswith("\n"):
            lines = newline + lines
        text = text[:at] + lines + text[at:]
    got = oerconfig.safe_load(text) or {}
    if _settled(oerconfig.without_hollow(got)) != _settled(oerconfig.without_hollow(expected)):
        raise Unspliced("the edited file doesn't read back as the settings intended")
    return text

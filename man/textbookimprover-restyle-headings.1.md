---
title: TEXTBOOKIMPROVER-RESTYLE-HEADINGS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-restyle-headings - report or rewrite the heading styles of a Word file

# SYNOPSIS

<!-- generated: synopsis -->
**util/restyle-headings.py** \[**-o** _OUTPUT_\] \[**--in-place**\] \[**--from-toc** | **--promote** _STYLE_ | **--demote** | **--map** _FROM=TO,..._\] \[**--title** _TEXT_\] \[**--keep-empty**\] _FILE_
<!-- /generated -->

# DESCRIPTION

Pandoc's reader of Word files reads the styles `Heading 1` through `Heading 9` as headings and no others. A book whose top level is styled `Title` loses it: the first `Title` paragraph becomes the document's title and each later one a plain paragraph. `restyle-headings.py` reports the paragraph styles a Word file uses and, given a way to map them, writes a copy whose heading styles are rewritten.

The map is applied to every paragraph at once. `--from-toc` builds it from the levels the document's own table-of-contents field declares; `--promote` makes one style the level-1 heading and moves every heading in use down one level; `--demote` moves every heading in use down one level; and `--map` gives it explicitly, in style ids. With none of them, the program reports and writes nothing. The setting `word.headings` makes the same repair for a whole book in a run.

# OPTIONS

<!-- generated: options -->
- _FILE_

  The Word file (.docx) to read.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  Write the restyled document here.

- **--in-place**

  Overwrite the input (keep a copy yourself).

- **--from-toc**

  Use the levels the document's own TOC field declares.

- **--promote** _STYLE_

  Make STYLE the level-1 heading and move every heading in use down one.

- **--demote**

  Move every heading in use down one.

- **--map** _FROM=TO,..._

  Explicit style-id map, applied all at once.

- **--title** _TEXT_

  Insert a Heading 1 paragraph holding TEXT at the top of the body, and set dc:title to it.

- **--keep-empty**

  Keep empty paragraphs of a remapped style instead of dropping them.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Report the styles a file uses:

```sh
python3 $T/util/restyle-headings.py book.docx
```

Write a copy restyled from its table of contents:

```sh
python3 $T/util/restyle-headings.py book.docx --from-toc -o book-restyled.docx
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-docx-compat**(1)](textbookimprover-docx-compat.1.md), [**textbookimprover-untrack-deletions**(1)](textbookimprover-untrack-deletions.1.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md)

In the documentation: [Utilities](../docs/utilities.md).

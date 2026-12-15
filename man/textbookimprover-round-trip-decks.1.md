---
title: TEXTBOOKIMPROVER-ROUND-TRIP-DECKS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-round-trip-decks - convert PowerPoint decks to Markdown and back, and compare each with the result

# SYNOPSIS

<!-- generated: synopsis -->
**util/round-trip-decks.py** \[**--keep** _DIR_\] _FOLDER_
<!-- /generated -->

# DESCRIPTION

`round-trip-decks.py` converts a folder's PowerPoint decks to Markdown with `convert.py`, converts that Markdown to PowerPoint, and compares each deck with the result slide by slide: its titles, text and formatting, lists, tables, pictures and their alternative text, equations, and notes. It is the check that TextbookImprover's reader of decks is held to.

The folder is a project, or any folder that holds decks and their sidecars. The decks are not changed: the two conversions are made in projects of their own, in a folder of their own, which `--keep` keeps. It needs what converting a deck needs.

# OPTIONS

<!-- generated: options -->
- _FOLDER_

  A folder of PowerPoint decks, with their sidecars.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--keep** _DIR_

  Write the trip in DIR, which must not exist, and keep it.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Check every deck in a folder:

```sh
python3 $T/util/round-trip-decks.py decks/
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-swap-in-pptx**(1)](textbookimprover-swap-in-pptx.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Slides](../docs/slides.md).

---
title: TEXTBOOKIMPROVER-MOVE-TO-SRC
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-move-to-src - move a book kept in one folder into a project

# SYNOPSIS

<!-- generated: synopsis -->
**util/move-to-src.py** \[**-d** _DIR_\] \[**--slides** _PATTERN_\] \[**--dry-run**\]
<!-- /generated -->

# DESCRIPTION

Versions through 0.11 read a book kept in one folder. `convert.py` now reads only a project, and stops in a folder that is not one. `move-to-src.py` moves such a book into a project: each part's sources into `src/`_part_`/`, its sidecars into `sidecars/`_part_`/`, and the settings files, with every file a setting names, left at the top. A folder that holds a book and its decks is split into parts (`--slides` names the decks' sources).

Run it from the book's folder, or give `-d`. `--dry-run` says what the move would do and changes nothing.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The book's folder, which becomes the project's (default: this one).

- **--slides** _PATTERN_

  A pattern matching the file names of decks written in Markdown, in a folder holding a book too ('lecture-\*.md'); may be given again. Without it a folder of Markdown alone is one book, unless project.kind says slides.

- **--dry-run**

  Say what it would do, and do nothing.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Say what would be moved:

```sh
python3 $T/util/move-to-src.py --dry-run
```

Move a book whose decks are the files `lecture-*.md`:

```sh
python3 $T/util/move-to-src.py -d path/to/book --slides 'lecture-*.md'
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-import-files**(1)](textbookimprover-import-files.1.md), [**textbookimprover-migrate-config**(1)](textbookimprover-migrate-config.1.md)

In the documentation: [Utilities](../docs/utilities.md), [The project's layout](../docs/layout.md).

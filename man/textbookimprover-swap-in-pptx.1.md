---
title: TEXTBOOKIMPROVER-SWAP-IN-PPTX
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-swap-in-pptx - make the PowerPoint file a run saved from a deck in another format the deck itself

# SYNOPSIS

<!-- generated: synopsis -->
**util/swap-in-pptx.py** \[**--all**\] \[**-d** _DIR_\] \[**--part** _NAME_\] \[**--from** _FILE_\] \[**--dry-run**\] \[_DECK_...\]
<!-- /generated -->

# DESCRIPTION

A run reads a deck in OpenDocument's format (`.odp`) or PowerPoint 97-2003's (`.ppt`) by saving it as a PowerPoint file, through LibreOffice, into the part's work folder, and saves it again whenever the original changes. The original is therefore the deck, and an edit made to the saved PowerPoint file is lost. `swap-in-pptx.py` makes the PowerPoint file the deck: it moves that file into `src/`_part_`/` and the original into `upstream/`_part_`/`, with a record of each, so that the deck can be edited in PowerPoint from then on.

Run it from the project's folder, or give `-d`. `--from` takes a PowerPoint file of one's own in place of the run's. `--dry-run` says what it would do and changes nothing.

# OPTIONS

<!-- generated: options -->
- \[_DECK_...\]

  A deck in src/\<part\>/ by its name (talk.odp).

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--all**

  Every deck in another format in src/\<part\>/.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (default: this one).

- **--part** _NAME_

  The part of the project to work on, as convert.py passes it; the book's when left out.

- **--from** _FILE_

  A PowerPoint file of your own for the one deck named, in place of the one a run saved.

- **--dry-run**

  Say what it would do, and do nothing.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Say what would be done for one deck:

```sh
python3 $T/util/swap-in-pptx.py --dry-run talk.odp
```

Do it for every such deck of the part `slides`:

```sh
python3 $T/util/swap-in-pptx.py --all --part slides
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-round-trip-decks**(1)](textbookimprover-round-trip-decks.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Slides](../docs/slides.md).

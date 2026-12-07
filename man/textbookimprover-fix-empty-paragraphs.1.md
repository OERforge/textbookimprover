---
title: TEXTBOOKIMPROVER-FIX-EMPTY-PARAGRAPHS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-fix-empty-paragraphs - remove the empty paragraph elements from a tagged PDF

# SYNOPSIS

<!-- generated: synopsis -->
**util/fix-empty-paragraphs.py** \[**--list**\] _INPUT_ \[_OUTPUT_\]
<!-- /generated -->

# DESCRIPTION

LaTeX's tagging leaves paragraph structure elements with no content in a PDF. A `pdf` target removes them from its own PDFs (`pdf.remove_empty_paragraphs`); `fix-empty-paragraphs.py` does the same for a PDF made some other way, such as by a Pandoc command of one's own. `--list` counts them, page by page, and writes nothing. It needs pikepdf.

# OPTIONS

<!-- generated: options -->
- _INPUT_

  The tagged PDF to read.

- \[_OUTPUT_\]

  The PDF to write; needed unless --list is given.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--list**

  Report what would be removed and exit.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Count a PDF's empty paragraph elements:

```sh
python3 $T/util/fix-empty-paragraphs.py book.pdf --list
```

Write a copy without them:

```sh
python3 $T/util/fix-empty-paragraphs.py book.pdf fixed.pdf
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-build-pdf**(1)](textbookimprover-build-pdf.1.md)

In the documentation: [Utilities](../docs/utilities.md).

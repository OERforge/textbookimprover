---
title: TEXTBOOKIMPROVER-CNX-COMPARE-ASSEMBLY
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-cnx-compare-assembly - compare unpack-cnx.py's reading of a book with OpenStax's own assembly of it

# SYNOPSIS

<!-- generated: synopsis -->
**util/cnx-compare-assembly.py** \[**--show** _N_\] _REPOSITORY_ _BOOK_ _ASSEMBLED_
<!-- /generated -->

# DESCRIPTION

OpenStax's `neb assemble` (from openstax/nebuchadnezzar, which is not part of TextbookImprover) reads a repository into one XHTML file for each book, which OpenStax's recipes then process ("bake"). `cnx-compare-assembly.py` bakes that file, and `unpack-cnx.py`'s own reading of the same book, with the same port of the recipe, and compares the two page by page, in order, as words. Since the baking is the same, a difference is a difference in the reading.

It is a check of [**textbookimprover-unpack-cnx**(1)](textbookimprover-unpack-cnx.1.md) for a book that has no Word files to compare with.

# OPTIONS

<!-- generated: options -->
- _REPOSITORY_

  The book's osbooks-… repository.

- _BOOK_

  The book's slug, as --list names it.

- _ASSEMBLED_

  The book as OpenStax's assembly wrote it (\<slug\>.assembled.xhtml).

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--show** _N_

  Show where, up to N places a page.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Compare a book's two readings:

```sh
python3 $T/util/cnx-compare-assembly.py osbooks-principles-of-management principles-management principles-management.assembled.xhtml
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-unpack-cnx**(1)](textbookimprover-unpack-cnx.1.md), [**textbookimprover-cnx-compare-word**(1)](textbookimprover-cnx-compare-word.1.md), [**textbookimprover-cnx-compare-cookbook**(1)](textbookimprover-cnx-compare-cookbook.1.md)

In the documentation: [Utilities](../docs/utilities.md), [A CNXML book as the source](../docs/cnx-input.md).

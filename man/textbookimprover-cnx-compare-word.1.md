---
title: TEXTBOOKIMPROVER-CNX-COMPARE-WORD
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-cnx-compare-word - compare a book unpack-cnx.py wrote with OpenStax's Word files for it

# SYNOPSIS

<!-- generated: synopsis -->
**util/cnx-compare-word.py** \[**--page** _PAGE_\] \[**--below** _BELOW_\] \[**--math**\] \[**--words** _WORDS_\] _PAGES_ _WORD_
<!-- /generated -->

# DESCRIPTION

OpenStax's Word files for a book are its processed ("baked") book, cut into pages. `cnx-compare-word.py` reads each page [**textbookimprover-unpack-cnx**(1)](textbookimprover-unpack-cnx.1.md) wrote and the Word file of the same page as a sequence of words, aligns the two, and lists every page that differs, with how much and where. Names found on one side only are listed first. With `--page`, every difference on that page is shown.

Formulas are left out on both sides unless `--math` is given.

# OPTIONS

<!-- generated: options -->
- _PAGES_

  The directory unpack-cnx.py wrote.

- _WORD_

  A directory of OpenStax's Word files.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--page** _PAGE_

  Show every difference on one page.

- **--below** _BELOW_

  List pages whose similarity is below this (default 0.98).

- **--math**

  Compare the words of formulas too.

- **--words** _WORDS_

  List pages where more words than this are on one side only, order aside (default 4).
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Compare a book with its Word files:

```sh
python3 $T/util/cnx-compare-word.py ~/books/econ ~/corpus/Economics3e_docx
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-unpack-cnx**(1)](textbookimprover-unpack-cnx.1.md), [**textbookimprover-cnx-compare-cookbook**(1)](textbookimprover-cnx-compare-cookbook.1.md), [**textbookimprover-cnx-compare-assembly**(1)](textbookimprover-cnx-compare-assembly.1.md)

In the documentation: [Utilities](../docs/utilities.md), [A CNXML book as the source](../docs/cnx-input.md).

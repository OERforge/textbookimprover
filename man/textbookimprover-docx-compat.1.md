---
title: TEXTBOOKIMPROVER-DOCX-COMPAT
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-docx-compat - read or set the compatibility mode of Word files

# SYNOPSIS

<!-- generated: synopsis -->
**util/docx-compat.py** \[**--set** _MODE_\] \[**-o** _OUTPUT_\] _FILES_...
<!-- /generated -->

# DESCRIPTION

A Word file's `word/settings.xml` says which generation of layout rules Word applies to it: 12 for Word 2007, 14 for Word 2010, and 15 for Word 2013 and later. Below 15, or with no value, Word opens the file in Compatibility Mode and does not run its Accessibility Checker until the document is converted. Pandoc's own Word files declare no value.

`docx-compat.py` reports each file's mode, or sets it with `--set`. It changes nothing but `word/settings.xml`.

# OPTIONS

<!-- generated: options -->
- _FILES_...

  A Word file (.docx) to read or set.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--set** _MODE_

  Compatibility mode to declare, e.g. 15.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  Write here instead of in place (one file only).
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Report the mode of each file:

```sh
python3 $T/util/docx-compat.py book/*.docx
```

Set one file's mode, writing a copy:

```sh
python3 $T/util/docx-compat.py chapter.docx --set 15 -o modern.docx
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-restyle-headings**(1)](textbookimprover-restyle-headings.1.md), [**textbookimprover-remediate**(1)](textbookimprover-remediate.1.md)

In the documentation: [Utilities](../docs/utilities.md).

---
title: TEXTBOOKIMPROVER-UNTRACK-DELETIONS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-untrack-deletions - turn a Word file's tracked deletions into ordinary struck-through text

# SYNOPSIS

<!-- generated: synopsis -->
**util/untrack-deletions.py** \[**-o** _OUTPUT_\] \[**--check**\] _DOCX_
<!-- /generated -->

# DESCRIPTION

Some authors use Word's tracked deletions as content: a table that shows which words to cut from a sentence, for example. Whatever resolves the revisions then removes the content, and Pandoc accepts tracked changes by default. `untrack-deletions.py` rewrites each tracked deletion as ordinary text that is struck through, so that its appearance is kept and its meaning no longer depends on a revision left unresolved.

Only `word/document.xml` is changed; every other part of the file is copied as it is. `--check` reports what would change and writes nothing.

# OPTIONS

<!-- generated: options -->
- _DOCX_

  The Word file (.docx) to read.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  The Word file to write; needed unless --check is given.

- **--check**

  Report what would change; write nothing.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write a repaired copy:

```sh
python3 $T/util/untrack-deletions.py BC-14.docx -o BC-14-fixed.docx
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-restyle-headings**(1)](textbookimprover-restyle-headings.1.md), [**textbookimprover-docx-compat**(1)](textbookimprover-docx-compat.1.md)

In the documentation: [Utilities](../docs/utilities.md).

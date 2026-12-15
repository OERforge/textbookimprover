---
title: TEXTBOOKIMPROVER-SLIM-CORPUS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-slim-corpus - copy a corpus of Word books with only each file's main document part

# SYNOPSIS

**util/slim-corpus.py** _CORPUS-FOLDER_ \[_OUTPUT.zip_\]

# DESCRIPTION

The table census reads nothing of a Word file but `word/document.xml`. `slim-corpus.py` copies a corpus with that part alone in each `.docx`, which leaves out the images that are most of a book's size: nine books, 1,782 files, came to 10.5 MB. A book is a folder of `.docx` files, or a `.zip` archive of them; each keeps a folder of its own in the copy, so [**textbookimprover-table-census**(1)](textbookimprover-table-census.1.md) reports the copy book by book, with the same totals as the originals.

The copy is for moving a corpus to where its tables can be measured. It cannot be converted, and [**textbookimprover-table-samples**(1)](textbookimprover-table-samples.1.md) cannot use it.

# OPTIONS

- _CORPUS-FOLDER_

  The folder that holds the corpus's books.

- _OUTPUT.zip_

  The zip file to write. The default is `corpus-slim.zip` in the current folder.

- **-h**, **--help**

  Print the program's description, and stop.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write a slim copy of a corpus:

```sh
python3 $T/util/slim-corpus.py ~/corpus corpus-slim.zip
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-table-census**(1)](textbookimprover-table-census.1.md), [**textbookimprover-table-samples**(1)](textbookimprover-table-samples.1.md)

In the documentation: [Utilities](../docs/utilities.md).

---
title: TEXTBOOKIMPROVER-TABLE-CENSUS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-table-census - survey the tables in Word files, and guess each table's headers

# SYNOPSIS

**util/table-census.py** \[**--verbose**\] _PATH_...

# DESCRIPTION

`table-census.py` reads `word/document.xml` in each Word file directly, so it needs nothing but Python's standard library. It writes a CSV file to standard output, one row for each table, and a summary to standard error, with each book's totals and the whole run's.

Two columns describe each table. `Kind` is what the file says: `first-row`, `first-column`, `both`, or `none`, and the shapes no sidecar value covers, such as a layout table or a table whose header band is not its first row. `Guess` is the value a table-headers sidecar would be prefilled with: one of the four, or `unknown` where no rule recognizes the table's headers and nothing shows that it has none. The guess reads content as well as formatting.

A folder given is searched for `.docx` files at any depth, Word's `~$` lock files left out. Each file belongs to a book: the subfolder of the argument it is in, or the argument itself, or, for a file named alone, the folder that holds it.

# OPTIONS

- _PATH_...

  A Word file (`.docx`), or a folder searched for them.

- **--verbose**

  Print each table's detail.

- **-h**, **--help**

  Print the program's description, and stop.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Survey every book in a corpus:

```sh
python3 $T/util/table-census.py corpus/ > table-census.csv
```

Print each table of one file:

```sh
python3 $T/util/table-census.py --verbose 1-3-foo.docx
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-table-samples**(1)](textbookimprover-table-samples.1.md), [**textbookimprover-table-headers**(1)](textbookimprover-table-headers.1.md), [**textbookimprover-slim-corpus**(1)](textbookimprover-slim-corpus.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Sidecar reference](../docs/sidecar-reference.md).

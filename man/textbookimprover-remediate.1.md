---
title: TEXTBOOKIMPROVER-REMEDIATE
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-remediate - write remediated copies of Word files, HTML pages, or PowerPoint decks

# SYNOPSIS

<!-- generated: synopsis -->
**util/remediate.py** **--out** _OUT_ \[_options_\] _FILES_...
<!-- /generated -->

# DESCRIPTION

`remediate.py` writes the decisions recorded in a book's sidecars into copies of its Word files and hand-maintained HTML pages, or of PowerPoint decks, and leaves the rest of each file as it was. A target with `format: source` does the same in a run; this program is for doing it by hand.

Tables get their header declarations (for Word and HTML files, from the file `--resolved` or `--resolved-html` names, which [**textbookimprover-table-headers**(1)](textbookimprover-table-headers.1.md) writes); images get their alternative text, or are marked decorative, from the image-alt sidecar; links get their titles and replacements from the bare-links sidecar; a deck's slides get their titles and reading order; and a file that declares no language gets the one `--language` gives.

# OPTIONS

<!-- generated: options -->
- _FILES_...

  Word files, HTML pages, Markdown files, and PowerPoint decks.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--resolved** _RESOLVED_

  Table-headers.py's --resolved file.

- **--resolved-html** _RESOLVED\_HTML_

  Table-headers.py's --resolved-html file.

- **--language** _LANGUAGE_

  The book's language, for an HTML page with no lang, or a deck with no default language.

- **--alt** _ALT_

  The image-alt sidecar.

- **--links** _LINKS_

  The bare-links sidecar.

- **--table-headers** _TABLE\_HEADERS_

  The table-headers sidecar, for a deck's tables.

- **--slide-titles** _SLIDE\_TITLES_

  The slide-titles sidecar, for a deck's slides.

- **--reading-order** _READING\_ORDER_

  The reading-order sidecar, for a deck's slides.

- **--compat**

  Set compatibility mode 15, which Word's Accessibility Checker needs according to guides for Word.

- **--include-guesses**

  Write the census's guess for a table with no sidecar row too; it then reads back as the file's own declaration.

- **--repair-equations**

  Give Word's and PowerPoint's equations the characters they mean, as the pipeline's math.repair\_equations does.

- **--max-document-size** _SIZE_

  What a Word file may unpack to in all, by what its zip says of its parts, and a deck that unpacks to more than twice its own size (1G, 500M; 0 for no limit); by default 256M, as convert.py has it.

- **--out** _OUT_

  Folder for the copies.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Decide the tables' headers, then write remediated copies of a book's Word files:

```sh
python3 $T/bin/table-headers.py *.docx --sidecar table-headers.csv --new new.csv --report report.csv --resolved resolved.json
python3 $T/util/remediate.py *.docx --resolved resolved.json --alt image-alt.csv --links bare-links.csv --out remediated
```

Write remediated copies of decks:

```sh
python3 $T/util/remediate.py *.pptx --alt image-alt.csv --slide-titles slide-titles.csv --language en --out remediated
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-table-headers**(1)](textbookimprover-table-headers.1.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-docx-compat**(1)](textbookimprover-docx-compat.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Sidecar reference](../docs/sidecar-reference.md), [Formats](../docs/formats.md).

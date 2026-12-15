---
title: TEXTBOOKIMPROVER-UNPACK-EPUB
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-unpack-epub - unpack an EPUB into a project's sources

# SYNOPSIS

<!-- generated: synopsis -->
**bin/unpack-epub.py** \[**-o** _OUTPUT_\] \[**--part** _NAME_\] _EPUB_
<!-- /generated -->

# DESCRIPTION

`unpack-epub.py` reads an EPUB and never writes to it. It writes one HTML page for each content document, named for it and changed only so that its references point to where the files now are; the book's images and other files at the paths they had beside the package document; and `project.yaml`, holding what the package document said about the book and, as `contents`, the order the navigation document gives.

`unpack-report.csv` lists, among other things, a file in the spine that the navigation never names, a page that appears to be the book's own table of contents, and a navigation entry that points inside a page.

The project it writes is one [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) builds. What the unpacking noticed and did not decide is listed in `unpack-report.csv`.

# OPTIONS

<!-- generated: options -->
- _EPUB_

  The EPUB to unpack.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  Directory to write (default: the EPUB's name).

- **--part** _NAME_

  The part of the project to write (default: book). -o names the project's folder: the sources go to src/NAME/, a drafted sidecar to sidecars/NAME/, the report to output/reports/NAME/, and project.yaml to the top, with the file this was unpacked from as the part's from.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Unpack an EPUB into `./book/`:

```sh
python3 $T/bin/unpack-epub.py book.epub
```

Unpack it into a folder of another name:

```sh
python3 $T/bin/unpack-epub.py book.epub -o ~/books/infosys
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-build-epub**(1)](textbookimprover-build-epub.1.md)

In the documentation: [An EPUB as the source](../docs/epub-input.md).

---
title: TEXTBOOKIMPROVER-REMEDIATE-EPUB
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-remediate-epub - unpack an EPUB, remediate it, and give it back

# SYNOPSIS

<!-- generated: synopsis -->
**bin/remediate-epub.py** \[**-o** _FILE_\] \[**--form** **copy**|**rebuilt**\] \[**--projects** _FOLDER_\] \[**--active-content** **allow**|**strip**|**refuse**\] \[**--keep-metadata**\] \[**--no-sandbox**\] \[**--front-end**\] \[_EPUB_\]
<!-- /generated -->

# DESCRIPTION

`remediate-epub.py` gives an EPUB back remediated, in one step. It unpacks the EPUB into a project of its own with [**textbookimprover-unpack-epub**(1)](textbookimprover-unpack-epub.1.md), builds it with [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), and says where the new EPUB is and what is left to decide.

The new EPUB is a copy of the publisher's own, with what has been decided about its pictures, tables, and links written into it, and with what the book says of itself (each page's language, a title, what a count of its pages supports of the accessibility metadata) written where a reading system looks for it. Everything else in it is as it was. With `--form rebuilt` it is the book in TextbookImprover's own markup and styles.

Nothing is decided by the program. What is left to decide is in the project's reports, and the answers go into its sidecars. The next run on the same EPUB, or on a copy the program made of it before, finds the project by the file's digest and goes on from the original, with everything decided so far.

Each EPUB's project is a folder in `~/epub-projects`, or in the folder `--projects` names, called after the EPUB and the start of its digest. It is an ordinary project, whose settings and sidecars can be edited. An EPUB may be anyone's, so a PDF target added to it is built with **--trust-latex** **onlysafe**. `remediate-epub.json`, at its top, records which EPUB it is of and which ones were made from it.

With `--front-end` the program takes an EPUB and a person's answers from another program, the Calibre plug-in for one, on its standard input, and gives back the new EPUB and what is left to decide on its standard output. When its input is closed, it stops, with everything it started.

# OPTIONS

<!-- generated: options -->
- \[_EPUB_\]

  The EPUB to remediate.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _FILE_, **--output** _FILE_

  Write the remediated EPUB here too; it's always kept in its project.

- **--form** **copy**|**rebuilt**

  Copy, the default: the publisher's own EPUB with what's decided written into it; rebuilt: the book in TextbookImprover's markup and styles.

- **--projects** _FOLDER_

  Where each EPUB's project is kept (default: \~/epub-projects).

- **--active-content** **allow**|**strip**|**refuse**

  What's done with a script and anything else in the book that can run in a reader, as convert.py takes it (default: allow).

- **--keep-metadata**

  Leave in each picture, video, and sound what its file says of the people who made it, such as where a photo was taken; otherwise it's taken out, as from every output.

- **--no-sandbox**

  Convert without the sandbox, as convert.py takes it; only for a book you trust.

- **--front-end**

  Take one request on standard input and answer it on standard output, for a program such as the Calibre plug-in (docs/calibre.md).
<!-- /generated -->

# EXIT STATUS

0 when the EPUB was made, 1 when it was not, 2 for an option that does not read, and 130 when it was stopped.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Give an EPUB back remediated:

```sh
python3 $T/bin/remediate-epub.py book.epub -o book-remediated.epub
```

Rebuild it in TextbookImprover's markup and styles, without what can run in a reader:

```sh
python3 $T/bin/remediate-epub.py book.epub --form rebuilt --active-content strip
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-unpack-epub**(1)](textbookimprover-unpack-epub.1.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-build-calibre-plugin**(1)](textbookimprover-build-calibre-plugin.1.md)

In the documentation: [The publisher's EPUB, remediated](../docs/epub-input.md#the-publishers-epub-remediated), [Remediating an EPUB from Calibre](../docs/calibre.md).

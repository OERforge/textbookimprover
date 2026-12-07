---
title: TEXTBOOKIMPROVER-UNPACK-CNX
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-unpack-cnx - unpack a book written in CNXML into a project's sources

# SYNOPSIS

<!-- generated: synopsis -->
**bin/unpack-cnx.py** \[**--book** _BOOK_\] \[**--list**\] \[**-o** _OUTPUT_\] \[**--exercises-cache** _DIR_\] \[**--offline**\] \[**--update-exercises**\] \[**--no-boxes**\] \[**--part** _NAME_\] _REPOSITORY_
<!-- /generated -->

# DESCRIPTION

`unpack-cnx.py` reads a book written in CNXML, as OpenStax writes its books and the Connexions archive keeps its own. _REPOSITORY_ is a clone of one of OpenStax's `osbooks-*` repositories or of a `cnx-user-books` one, or a folder in their layout. A repository that holds several books needs `--book`; `--list` names them.

It writes one HTML page for each page of the book as OpenStax publishes it (its sections, each chapter's introduction and end-of-chapter pages, the answer key, the references, and the index), named, numbered, and linked as OpenStax's own processing makes them; the media those pages use; `project.yaml`, with the book's title, language, license, and contents; and, for an OpenStax book, `conversion.yaml` and `pdf-layout.yaml` with the footer and the page OpenStax's books have.

Exercises a book takes from OpenStax's exercise bank are fetched from `exercises.openstax.org` and kept in a cache; `--offline` reads the cache alone.

The project it writes is one [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) builds. What the unpacking noticed and did not decide is listed in `unpack-report.csv`.

# OPTIONS

<!-- generated: options -->
- _REPOSITORY_

  The repository's directory (a git clone).

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--book** _BOOK_

  The book's slug, when the repository holds more than one.

- **--list**

  List the repository's books and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  Directory to write (default: the book's slug).

- **--exercises-cache** _DIR_

  Where exercises from OpenStax's exercise bank are kept (default: /root/.cache/textbookimprover/cnx-exercises).

- **--offline**

  Don't fetch exercises; use the cache alone.

- **--update-exercises**

  Ask the bank again for each exercise the book embeds, which the cache's copy otherwise stands in for, and write a newer version over the cache's copy (needs the network).

- **--no-boxes**

  Don't make the book's notes boxes (class box), which every format draws with a border or rules.

- **--part** _NAME_

  The part of the project to write (default: book). -o names the project's folder: the sources go to src/NAME/, a drafted sidecar to sidecars/NAME/, the report to output/reports/NAME/, and project.yaml to the top, with the file this was unpacked from as the part's from.
<!-- /generated -->

# FILES

- `~/.cache/textbookimprover/cnx-exercises`

  The cache of exercises and their pictures, unless `--exercises-cache` names another.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Name the books a repository holds:

```sh
python3 $T/bin/unpack-cnx.py osbooks-principles-economics-bundle --list
```

Unpack one of them:

```sh
python3 $T/bin/unpack-cnx.py osbooks-principles-economics-bundle --book principles-economics-3e -o ~/books/econ
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-fetch-exercises**(1)](textbookimprover-fetch-exercises.1.md), [**textbookimprover-cnx-compare-word**(1)](textbookimprover-cnx-compare-word.1.md), [**textbookimprover-cnx-compare-cookbook**(1)](textbookimprover-cnx-compare-cookbook.1.md), [**textbookimprover-cnx-compare-assembly**(1)](textbookimprover-cnx-compare-assembly.1.md)

In the documentation: [A CNXML book as the source](../docs/cnx-input.md).

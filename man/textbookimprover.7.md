---
title: TEXTBOOKIMPROVER
section: 7
header: TextbookImprover
---

# NAME

textbookimprover - convert openly licensed textbooks and slides into accessible formats, and package them

# SYNOPSIS

**python3** _T_**/bin/convert.py** \[_ARCHIVE_\] \[_options_\]

**python3** _T_**/bin/**_program_**.py** ...

**python3** _T_**/util/**_program_**.py** ...

**bash** _T_**/tests/run-all.sh** \[**-j** _N_\] \[**--verbose**\]

# DESCRIPTION

TextbookImprover converts a book or a set of slides from the format it was written in (Word, Markdown, HTML, LaTeX, AsciiDoc, CNXML, PowerPoint, an EPUB, a Common Cartridge, or pages saved from the web) into accessible pages in HTML, an EPUB, a tagged PDF, Word and PowerPoint files, and other formats, checks what it wrote, and packages the pages as a Common Cartridge for a learning management system. It is built on Pandoc.

TextbookImprover's programs are Python scripts in three folders (`bin/`, `util/`, and `tests/`) of the folder it is kept in, which these pages and the documentation call _T_. Each is run by its path: `python3 $T/bin/convert.py`. Each program has a manual page named **textbookimprover-** and the program's file name without its extension: `bin/convert.py` is described in **textbookimprover-convert**(1). Every program that takes options prints a summary of them with `--help`.

A book is kept as a project: a folder with the settings files at its top (`project.yaml`, `conversion.yaml`, and `packaging.yaml`), each part's sources in `src/`_part_`/`, and its sidecars, the CSV files that hold a person's decisions about tables, images, and links, in `sidecars/`_part_`/`. Everything a run writes goes under the project's `output/`. A project is built by running `convert.py` in its folder.

Most work with a book uses a few of the programs:

- An unpacker (**textbookimprover-unpack-cnx**(1), **textbookimprover-unpack-epub**(1), **textbookimprover-unpack-site**(1), and the others) turns a book in another form into a project.

- **textbookimprover-convert**(1) builds the project's targets, packages them, and checks them.

- **textbookimprover-audit**(1) reports what is wrong with files without converting them.

- **textbookimprover-pack-project**(1) and **textbookimprover-unpack-project**(1) write and read a project archive, the form in which a project is published, shared, and built again.

The programs in `util/` help before or around a conversion: moving a book from an older layout, repairing a source, surveying the tables of a corpus, comparing two runs. Several serve someone who changes TextbookImprover itself, as `tests/run-all.sh` does.

A file a program reads may come from anyone. A run starts Pandoc, LuaLaTeX, and the other programs it uses in a sandbox, without the network, and under limits on memory, time, and the size of the files they write; the options that loosen these are described on each program's page.

# COMMANDS

<!-- generated: commands -->
## Converting, packaging, and checking

- [**textbookimprover-adopt-pages**(1)](textbookimprover-adopt-pages.1.md)

  `bin/adopt-pages.py`: take a converted book's pages as the sources of a new book.

- [**textbookimprover-audit**(1)](textbookimprover-audit.1.md)

  `bin/audit.py`: report what is wrong with files, without converting them.

- [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md)

  `bin/build-cartridge.py`: write a Common Cartridge manifest, and optionally its archive, for a project's pages.

- [**textbookimprover-build-epub**(1)](textbookimprover-build-epub.1.md)

  `bin/build-epub.py`: assemble a book's pages into an EPUB 3.

- [**textbookimprover-build-pdf**(1)](textbookimprover-build-pdf.1.md)

  `bin/build-pdf.py`: assemble a book's pages into a tagged PDF.

- [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md)

  `bin/check-output.py`: report what is wrong with the pages, EPUBs, PDFs, and PowerPoint files a run wrote.

- [**textbookimprover-compare-projects**(1)](textbookimprover-compare-projects.1.md)

  `bin/compare-projects.py`: report what differs between two versions of a project, or merge them.

- [**textbookimprover-convert**(1)](textbookimprover-convert.1.md)

  `bin/convert.py`: convert a project's sources into its targets, and package them.

- [**textbookimprover-fetch-project**(1)](textbookimprover-fetch-project.1.md)

  `bin/fetch-project.py`: fetch the files a project lacks and its settings say where to fetch.

- [**textbookimprover-import-pages**(1)](textbookimprover-import-pages.1.md)

  `bin/import-pages.py`: take chosen pages of another book into a part of a project.

- [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md)

  `bin/pack-project.py`: pack a project as a project archive.

- [**textbookimprover-read-conversion-config**(1)](textbookimprover-read-conversion-config.1.md)

  `bin/read-conversion-config.py`: write a sample of every conversion setting.

- [**textbookimprover-remediate-epub**(1)](textbookimprover-remediate-epub.1.md)

  `bin/remediate-epub.py`: unpack an EPUB, remediate it, and give it back.

- [**textbookimprover-split-pages**(1)](textbookimprover-split-pages.1.md)

  `bin/split-pages.py`: cut filtered intermediates into one page for each heading.

- [**textbookimprover-table-headers**(1)](textbookimprover-table-headers.1.md)

  `bin/table-headers.py`: decide each table's headers, from the sidecar or a guess, and report them.

- [**textbookimprover-unpack-cartridge**(1)](textbookimprover-unpack-cartridge.1.md)

  `bin/unpack-cartridge.py`: unpack a Common Cartridge into a project's sources.

- [**textbookimprover-unpack-cnx**(1)](textbookimprover-unpack-cnx.1.md)

  `bin/unpack-cnx.py`: unpack a book written in CNXML into a project's sources.

- [**textbookimprover-unpack-epub**(1)](textbookimprover-unpack-epub.1.md)

  `bin/unpack-epub.py`: unpack an EPUB into a project's sources.

- [**textbookimprover-unpack-jekyll**(1)](textbookimprover-unpack-jekyll.1.md)

  `bin/unpack-jekyll.py`: unpack a Jekyll site's Markdown sources into a project's sources.

- [**textbookimprover-unpack-project**(1)](textbookimprover-unpack-project.1.md)

  `bin/unpack-project.py`: check and extract a project archive, or any BagIt bag.

- [**textbookimprover-unpack-site**(1)](textbookimprover-unpack-site.1.md)

  `bin/unpack-site.py`: unpack a book saved from the web into a project's sources, or into an offline copy.

- [**textbookimprover-validate-manifest**(1)](textbookimprover-validate-manifest.1.md)

  `bin/validate-manifest.py`: check a Common Cartridge manifest.

## Utilities

- [**textbookimprover-build-calibre-plugin**(1)](textbookimprover-build-calibre-plugin.1.md)

  `util/build-calibre-plugin.py`: write the Calibre plug-in as the zip Calibre loads.

- [**textbookimprover-check-inputs**(1)](textbookimprover-check-inputs.1.md)

  `util/check-inputs.py`: run a conversion under strace and compare what it read with the inventory of inputs.

- [**textbookimprover-cnx-compare-assembly**(1)](textbookimprover-cnx-compare-assembly.1.md)

  `util/cnx-compare-assembly.py`: compare unpack-cnx.py's reading of a book with OpenStax's own assembly of it.

- [**textbookimprover-cnx-compare-cookbook**(1)](textbookimprover-cnx-compare-cookbook.1.md)

  `util/cnx-compare-cookbook.py`: compare unpack-cnx.py's baking with cookbook's, on cookbook's sample books.

- [**textbookimprover-cnx-compare-word**(1)](textbookimprover-cnx-compare-word.1.md)

  `util/cnx-compare-word.py`: compare a book unpack-cnx.py wrote with OpenStax's Word files for it.

- [**textbookimprover-compare-output**(1)](textbookimprover-compare-output.1.md)

  `util/compare-output.py`: compare two runs of a conversion by what their pages mean.

- [**textbookimprover-docx-compat**(1)](textbookimprover-docx-compat.1.md)

  `util/docx-compat.py`: read or set the compatibility mode of Word files.

- [**textbookimprover-fetch-exercises**(1)](textbookimprover-fetch-exercises.1.md)

  `util/fetch-exercises.py`: fetch exercises from OpenStax's exercise bank into unpack-cnx.py's cache.

- [**textbookimprover-fetch-isbn-ranges**(1)](textbookimprover-fetch-isbn-ranges.1.md)

  `util/fetch-isbn-ranges.py`: fetch the International ISBN Agency's range message into the cache.

- [**textbookimprover-fix-empty-paragraphs**(1)](textbookimprover-fix-empty-paragraphs.1.md)

  `util/fix-empty-paragraphs.py`: remove the empty paragraph elements from a tagged PDF.

- [**textbookimprover-import-files**(1)](textbookimprover-import-files.1.md)

  `util/import-files.py`: bring the files a part's pages name into the part.

- [**textbookimprover-known-attachments**(1)](textbookimprover-known-attachments.1.md)

  `util/known-attachments.py`: add the files the installed LaTeX attaches to a PDF to the list of known attachments.

- [**textbookimprover-make-import-tests**(1)](textbookimprover-make-import-tests.1.md)

  `util/make-import-tests.py`: build three test cartridges that show what an LMS does on a second import.

- [**textbookimprover-make-role-tests**(1)](textbookimprover-make-role-tests.1.md)

  `util/make-role-tests.py`: build test cartridges that show which pages an LMS hides from learners.

- [**textbookimprover-man-pages**(1)](textbookimprover-man-pages.1.md)

  `util/man-pages.py`: keep these manual pages' sources current, and build the pages.

- [**textbookimprover-manifest-to-yaml**(1)](textbookimprover-manifest-to-yaml.1.md)

  `util/manifest-to-yaml.py`: turn a Common Cartridge manifest into project and packaging settings.

- [**textbookimprover-migrate-config**(1)](textbookimprover-migrate-config.1.md)

  `util/migrate-config.py`: split a version 0.1 imsmanifest.yaml into the three settings files.

- [**textbookimprover-move-to-src**(1)](textbookimprover-move-to-src.1.md)

  `util/move-to-src.py`: move a book kept in one folder into a project.

- [**textbookimprover-remediate**(1)](textbookimprover-remediate.1.md)

  `util/remediate.py`: write remediated copies of Word files, HTML pages, or PowerPoint decks.

- [**textbookimprover-restyle-headings**(1)](textbookimprover-restyle-headings.1.md)

  `util/restyle-headings.py`: report or rewrite the heading styles of a Word file.

- [**textbookimprover-round-trip-decks**(1)](textbookimprover-round-trip-decks.1.md)

  `util/round-trip-decks.py`: convert PowerPoint decks to Markdown and back, and compare each with the result.

- [**textbookimprover-settings-reference**(1)](textbookimprover-settings-reference.1.md)

  `util/settings-reference.py`: write the settings reference pages from the schemas.

- [**textbookimprover-shortdoi**(1)](textbookimprover-shortdoi.1.md)

  `util/shortdoi.py`: fill in shortDOIs for the DOIs in a bare-links sidecar.

- [**textbookimprover-slim-corpus**(1)](textbookimprover-slim-corpus.1.md)

  `util/slim-corpus.py`: copy a corpus of Word books with only each file's main document part.

- [**textbookimprover-strip-metadata**(1)](textbookimprover-strip-metadata.1.md)

  `util/strip-metadata.py`: take metadata about their makers out of pictures, videos, sounds, PDFs, and office files.

- [**textbookimprover-swap-in-pptx**(1)](textbookimprover-swap-in-pptx.1.md)

  `util/swap-in-pptx.py`: make the PowerPoint file a run saved from a deck in another format the deck itself.

- [**textbookimprover-table-census**(1)](textbookimprover-table-census.1.md)

  `util/table-census.py`: survey the tables in Word files, and guess each table's headers.

- [**textbookimprover-table-samples**(1)](textbookimprover-table-samples.1.md)

  `util/table-samples.py`: collect one real example of each table shape into one Word file.

- [**textbookimprover-untrack-deletions**(1)](textbookimprover-untrack-deletions.1.md)

  `util/untrack-deletions.py`: turn a Word file's tracked deletions into ordinary struck-through text.

- [**textbookimprover-write-manifest**(1)](textbookimprover-write-manifest.1.md)

  `util/write-manifest.py`: write a project's manifest without packing the project.

## The test suites

- [**textbookimprover-run-all**(1)](textbookimprover-run-all.1.md)

  `tests/run-all.sh`: run every test suite.
<!-- /generated -->

# FILES

- `project.yaml`, `conversion.yaml`, `packaging.yaml`

  A project's settings: what the book is, how it is converted, and how it is packaged.

- `src/`_part_`/`, `sidecars/`_part_`/`, `upstream/`_part_`/`

  A part's sources, its sidecars, and the file its sources were unpacked from.

- `output/`

  Everything a run writes.

- `~/.cache/textbookimprover/`

  What the programs fetch and keep between runs: files fetched for a project, exercises from OpenStax's exercise bank, and the International ISBN Agency's range message.

# SEE ALSO

**pandoc**(1), **lualatex**(1), **bwrap**(1)

The documentation is in the repository's `docs/` folder: [Installation](../docs/installation.md), [First run](../docs/first-run.md), [Configuration](../docs/configuration.md), [The project's layout](../docs/layout.md), [Formats](../docs/formats.md), [Utilities](../docs/utilities.md), and [Testing](../docs/testing.md). [README.md](README.md) in this folder says how these pages are written and built.

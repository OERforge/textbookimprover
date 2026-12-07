---
title: TEXTBOOKIMPROVER-UNPACK-CARTRIDGE
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-unpack-cartridge - unpack a Common Cartridge into a project's sources

# SYNOPSIS

<!-- generated: synopsis -->
**bin/unpack-cartridge.py** **-o** _OUTPUT_ \[**--linked-documents**\] \[**--part** _NAME_\] _CARTRIDGE_
<!-- /generated -->

# DESCRIPTION

`unpack-cartridge.py` reads an IMS Common Cartridge (`.imscc`), such as a course exported from a learning management system or a publisher's course cartridge. It writes each HTML page as a source page and each Word file as a source, keeps every other file at the path the cartridge had it, and writes `project.yaml` with the cartridge's outline as the book's `contents`: a module is a group, and a Canvas text header groups the entries after it.

What a course holds and a book does not (discussions, assignments, web links, quizzes and test banks, tool links) is listed in `unpack-report.csv`, with files the outline names that are not pages, entries that name a resource twice, and pages that only link to another site.

The project it writes is one [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) builds. What the unpacking noticed and did not decide is listed in `unpack-report.csv`.

# OPTIONS

<!-- generated: options -->
- _CARTRIDGE_

  The Common Cartridge (.imscc) to unpack.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  The folder to write the project in.

- **--linked-documents**

  Make each document a page links to, when the pipeline can convert it, a page of the book.

- **--part** _NAME_

  The part of the project to write (default: book). -o names the project's folder: the sources go to src/NAME/, a drafted sidecar to sidecars/NAME/, the report to output/reports/NAME/, and project.yaml to the top, with the file this was unpacked from as the part's from.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Unpack a cartridge into a new project:

```sh
python3 $T/bin/unpack-cartridge.py course.imscc -o ~/books/course
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md)

In the documentation: [A cartridge as the source](../docs/cartridge-input.md).

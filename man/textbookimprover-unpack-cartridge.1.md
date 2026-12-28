---
title: TEXTBOOKIMPROVER-UNPACK-CARTRIDGE
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-unpack-cartridge - unpack a Common Cartridge into a project's sources

# SYNOPSIS

<!-- generated: synopsis -->
**bin/unpack-cartridge.py** **-o** _OUTPUT_ \[**--linked-documents**\] \[**--max-memory** _SIZE_\] \[**--max-time** _TIME_\] \[**--max-file-size** _SIZE_\] \[**--max-processes** _N_\] \[**--no-sandbox**\] \[**--part** _NAME_\] _CARTRIDGE_
<!-- /generated -->

# DESCRIPTION

`unpack-cartridge.py` reads an IMS Common Cartridge (`.imscc`), such as a course exported from a learning management system or a publisher's course cartridge. It writes each HTML page as a source page and each Word file as a source, keeps every other file at the path the cartridge had it, and writes `project.yaml` with the cartridge's outline as the book's `contents`: a module is a group, and a Canvas text header groups the entries after it.

What a course holds and a book does not (discussions, assignments, web links, quizzes and test banks, tool links) is listed in `unpack-report.csv`, with files the outline names that are not pages, entries that name a resource twice, and pages that only link to another site.

The project it writes is one [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) builds. What the unpacking noticed and did not decide is listed in `unpack-report.csv`.

It reads what it is given in a sandbox of its own (bubblewrap, or Landlock where bubblewrap does not work), which shows it that, the system's programs, and TextbookImprover, lets it write the project's folder alone, and has no network. Where neither can be had it stops, unless it is given `--no-sandbox`.

Run by itself, the program holds itself and the programs it starts to the limits a run gives its programs, since a file it reads may come from anyone: `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` set them. Started by a run, it has the run's.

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

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time this program and each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.

- **--no-sandbox**

  Unpack without the sandbox (bubblewrap, or Landlock) that keeps the unpacker and the programs it starts to what it's given and the project's folder, with no network; for a book you trust, on a machine where neither works.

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

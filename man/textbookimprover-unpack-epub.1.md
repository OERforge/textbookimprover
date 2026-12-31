---
title: TEXTBOOKIMPROVER-UNPACK-EPUB
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-unpack-epub - unpack an EPUB into a project's sources

# SYNOPSIS

<!-- generated: synopsis -->
**bin/unpack-epub.py** \[**-o** _OUTPUT_\] \[**--max-memory** _SIZE_\] \[**--max-time** _TIME_\] \[**--max-file-size** _SIZE_\] \[**--max-processes** _N_\] \[**--no-sandbox**\] \[**--part** _NAME_\] _EPUB_
<!-- /generated -->

# DESCRIPTION

`unpack-epub.py` reads an EPUB and never writes to it. It writes one HTML page for each content document, named for it and changed only so that it is in UTF-8 and its references point to where the files now are; the book's images and other files at the paths they had beside the package document, or in `outside/` where they were kept outside its folder; and `project.yaml`, holding what the package document said about the book and, as `contents`, the order the navigation document gives.

`unpack-report.csv` lists, among other things, a file in the spine that the navigation never names, a page that appears to be the book's own table of contents, a navigation entry that points inside a page, and the picture the package names as the cover.

A book whose pages a store's DRM has encrypted is not unpacked, and the program says why.

The project it writes is one [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) builds. What the unpacking noticed and did not decide is listed in `unpack-report.csv`.

It reads what it is given in a sandbox of its own (bubblewrap, or Landlock where bubblewrap does not work), which shows it that, the system's programs, and TextbookImprover, lets it write the project's folder alone, and has no network. Where neither can be had it stops, unless it is given `--no-sandbox`.

Run by itself, the program holds itself and the programs it starts to the limits a run gives its programs, since a file it reads may come from anyone: `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` set them. Started by a run, it has the run's.

# OPTIONS

<!-- generated: options -->
- _EPUB_

  The EPUB to unpack.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  Directory to write (default: the EPUB's name).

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

---
title: TEXTBOOKIMPROVER-BUILD-EPUB
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-build-epub - assemble a book's pages into an EPUB 3

# SYNOPSIS

<!-- generated: synopsis -->
**bin/build-epub.py** \[_options_\]
<!-- /generated -->

# DESCRIPTION

`build-epub.py` builds the `epub3` targets `conversion.yaml` declares, or the one `--target` names. [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) runs it; run by itself, it needs the filtered intermediates a conversion wrote (_page_`.filtered.json`), which it reads in place of the HTML pages.

The book's structure is `project.contents`, the tree the cartridge's organization is built from, or the packager's guess from the files' names where there is none. A group becomes a heading, a page a heading at its depth, and the page's own headings continue below it. The accessibility metadata in the package document is computed from what the run found: the EPUB says its images have alternative text only when every one does, and none of that text is in doubt (`image-alt-missing.csv`).

Run by itself, the program holds itself and the programs it starts to the limits a run gives its programs, since a file it reads may come from anyone: `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` set them. Started by a run, it has the run's.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (default: .).

- **--target** _TARGET_

  Build this epub3 target only.

- **--intermediates** _INTERMEDIATES_

  Read the filtered intermediates from here rather than from the part's work folder.

- **--if-declared**

  Exit quietly when no epub3 target is declared.

- **--keep**

  Leave the assembled book.json beside the EPUB.

- **--allow-unknown-keys**

  Report settings this version does not know about instead of refusing them.

- **--title** _TITLE_

  The book's title when no configuration gives one: convert.py passes what it read from the sources, a master file's title, and says so.

- **--part** _NAME_

  The part of the project to work on, as convert.py passes it; the book's when left out.

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--no-sandbox**

  Build without the sandbox (bubblewrap, or Landlock) that keeps the build to the project, its programs, and output/, with no network, as convert.py keeps a run; for a book you trust, on a machine where neither works.

- **--sandbox-env** _NAME_

  Keep the environment variable NAME inside the sandbox, which keeps only TextbookImprover's own list; may be given again.

- **--sandbox-read** _PATH_

  Show the file or folder PATH inside the sandbox, read-only, for a program that needs it; may be given again.

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Build every `epub3` target of the project in the current folder:

```sh
python3 $T/bin/build-epub.py
```

Build one target:

```sh
python3 $T/bin/build-epub.py --target epub
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-build-pdf**(1)](textbookimprover-build-pdf.1.md), [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md), [**textbookimprover-unpack-epub**(1)](textbookimprover-unpack-epub.1.md)

In the documentation: [EPUB](../docs/epub.md).

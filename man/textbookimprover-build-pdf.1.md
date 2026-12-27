---
title: TEXTBOOKIMPROVER-BUILD-PDF
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-build-pdf - assemble a book's pages into a tagged PDF

# SYNOPSIS

<!-- generated: synopsis -->
**bin/build-pdf.py** \[_options_\]
<!-- /generated -->

# DESCRIPTION

`build-pdf.py` builds the `pdf` targets `conversion.yaml` declares, or the one `--target` names. [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) runs it; run by itself, it needs the filtered intermediates a conversion wrote, and places the pages by the same tree as [**textbookimprover-build-epub**(1)](textbookimprover-build-epub.1.md).

Pandoc's LaTeX writer and LuaLaTeX write the PDF, with LaTeX's tagging switched on by the PDF/UA standard the target declares. LaTeX numbers the book; a page's role becomes the division command it stands for (`\frontmatter`, `\mainmatter`, `\appendix`, `\backmatter`); and a contents page that `project.contents` generates is `\tableofcontents`.

Run by itself, the program holds itself and the programs it starts to the limits a run gives its programs, since a file it reads may come from anyone: `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` set them. Started by a run, it has the run's.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (default: .).

- **--target** _TARGET_

  Build this pdf target only.

- **--intermediates** _INTERMEDIATES_

  Read the filtered intermediates from here rather than from the part's work folder.

- **--if-declared**

  Exit quietly when no pdf target is declared.

- **--keep**

  Leave book.json and book.tex beside the PDF.

- **--latex-only**

  Write book.json and book.tex beside where the PDF would go, and don't make the PDF (LuaLaTeX still measures the page, where it's installed).

- **--latex-target**

  Build the latex targets (format: latex): the book's LaTeX as a master and a file per chapter.

- **--allow-unknown-keys**

  Report settings this version does not know about instead of refusing them.

- **--title** _TITLE_

  The book's title when no configuration gives one: convert.py passes what it read from the sources, a master file's title, and says so.

- **--part** _NAME_

  The part of the project to work on, as convert.py passes it; the book's when left out.

- **--allow-read** _FOLDER_

  Let LaTeX read the book's own LaTeX files (a package, a class, a bibliography, an \\input) in FOLDER, outside the project, for this run; may be given again. Not a picture, nor the system's folders, the home folder, or a dot folder. A build made with it can't be packed.

- **--allow-read-anyway** _FOLDER_

  As --allow-read, for a folder it refuses (a system folder, a drive's, one behind a dot name), with your eyes open: never the whole file system, the home folder or one holding it, nor /root.

- **--trust-latex** _LEVEL_

  How far LaTeX the book supplies is trusted: no, TeX never runs (a PDF, a deck's PDF, a LaTeX book, and a latex target are refused); onlymath, every formula held to what math uses and other LaTeX refused; onlysafe, onlymath and the raw LaTeX the layout list takes (lib/latex-layout-commands.txt); yes, the book's LaTeX runs (the default). Below yes, LaTeX runs without shell escape, never in or from the book's folders, and a pdf.template, front matter's LaTeX, and a LaTeX book are refused, and so is a pdf.metadata file, but for one at onlysafe whose every field is on the page list (docs/configuration.md).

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

Build every `pdf` target of the project in the current folder:

```sh
python3 $T/bin/build-pdf.py
```

Write `book.json` and `book.tex` and stop before LaTeX runs:

```sh
python3 $T/bin/build-pdf.py --latex-only
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-build-epub**(1)](textbookimprover-build-epub.1.md), [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md), [**textbookimprover-fix-empty-paragraphs**(1)](textbookimprover-fix-empty-paragraphs.1.md)

In the documentation: [Formats](../docs/formats.md), [LaTeX](../docs/latex.md).

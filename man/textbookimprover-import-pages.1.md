---
title: TEXTBOOKIMPROVER-IMPORT-PAGES
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-import-pages - take chosen pages of another book into a part of a project

# SYNOPSIS

<!-- generated: synopsis -->
**bin/import-pages.py** **--prefix** _P_ \[_options_\] _SOURCE_
<!-- /generated -->

# DESCRIPTION

`import-pages.py` copies pages from another book, _SOURCE_ (a project archive or a project's folder), into a part of the project `-d` names. `--pages` names the pages, by name, by file name, or by a pattern; `--pages-from` reads more names from a file, or from standard input. With neither, every page of the other book's part is imported.

Each page is named with the prefix `--prefix` gives: with the prefix `P`, page `ch03` becomes `P-ch03`, and every file a page names goes under the folder `P/` at its own path. A page's references are rewritten as it is copied, and a link to a page that is not imported becomes its words. The page is then read back with Pandoc, in a sandbox, to check that only its references changed. Markdown, HTML, and Word pages are imported; a LaTeX or an AsciiDoc page is refused.

The sidecars' rows for the imported pages are appended to the part's sidecars where the part has no row of that key. `project.yaml` is not changed: `project-imported.yaml`, written beside it, proposes the other book in `based_on`, the pages at the end of `contents`, and their license. What was done is recorded in `output/reports/`_part_`/import-pages.csv`. Nothing is written until every page, file, and path has been checked.

# OPTIONS

<!-- generated: options -->
- _SOURCE_

  The other book: a project archive or a project's folder.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  This project's folder (.).

- **--prefix** _P_

  What the imported pages' names begin with (P-ch03), and the folder their files go under (P/).

- **--from-part** _NAME_

  The other book's part the pages are taken from (book).

- **--part** _NAME_

  This project's part the pages go into (book).

- **--pages** _NAME_...

  The pages to import, by name, file name, or pattern (ch03-\*).

- **--pages-from** _FILE_

  A file listing pages to import, one a line; - reads standard input.

- **--list**

  Say what would be done, and write nothing.

- **--fetch**

  Complete a thin archive first, fetching what it lists by URL.

- **--store** _FOLDER_

  Where fetched files are kept by hash (with --fetch).

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--insecure-urls**

  Take http: addresses and certificates that aren't valid (with --fetch); each file is still checked.

- **--no-sandbox**

  Read the other book's pages, and fetch, where neither bubblewrap nor Landlock can keep Pandoc and the download apart.

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.

- **--active-content** _HOW_

  Refuse a page, or a file copied with the pages, holding what can run in a reader's browser; or allow it (the default), each named. A build strips it (convert.py --active-content strip).

- **--trust-latex** _LEVEL_

  How far a page's LaTeX is taken: onlysafe (the default), formulas held to what math uses and raw LaTeX the layout list takes (lib/latex-layout-commands.txt); onlymath, or no, the formulas alone; yes, any raw LaTeX, but what reads a file or builds a command by a name the import knows, which no check can rule out all of; a page holding what the level refuses isn't imported.

- **--relicense** _LICENSE_

  The license the imported pages take in this book, its SPDX identifier (CC-BY-4.0); with --holder or --permission.

- **--holder** _NAME_

  The copyright holder of the other book, whom you are or act for: its pages are theirs to adapt and relicense.

- **--permission** _TEXT_

  The holder's permission to adapt or relicense the pages, as it should be printed.

- **--permission-file** _FILE_

  As --permission, read from FILE.
<!-- /generated -->

# EXIT STATUS

0 when the pages were imported, or with `--list` could be; 1 when anything was refused; 2 when the command line, a project, or a part cannot be used.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Import two chapters of another book:

```sh
python3 $T/bin/import-pages.py econ-3e.tiproj -d mybook --prefix econ --pages ch03 ch04
```

Say what would be imported, and write nothing:

```sh
python3 $T/bin/import-pages.py econ-3e.tiproj -d mybook --prefix econ --list
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-compare-projects**(1)](textbookimprover-compare-projects.1.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-unpack-project**(1)](textbookimprover-unpack-project.1.md)

In the documentation: [Revising and adapting a book](../docs/adapting.md).

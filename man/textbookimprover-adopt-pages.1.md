---
title: TEXTBOOKIMPROVER-ADOPT-PAGES
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-adopt-pages - take a converted book's pages as the sources of a new book

# SYNOPSIS

<!-- generated: synopsis -->
**bin/adopt-pages.py** **-o** _OUTPUT_ \[**--book** _BOOK_\] \[**--part** _NAME_\] \[**--max-memory** _SIZE_\] \[**--max-time** _TIME_\] \[**--max-file-size** _SIZE_\] \[**--max-processes** _N_\] _PAGES_
<!-- /generated -->

# DESCRIPTION

`adopt-pages.py` reads the pages a run wrote for an HTML or a Markdown target and writes a new project whose sources they are. Nothing in the original book is changed.

A run that splits a source names each piece after its source and its heading, joined by `--` (`chapter-3--supply.html`), and `--` in a source's own name is reserved for that. In the new project, each such page is renamed with one hyphen in place of the two, and numbered when that name is taken; every reference to a renamed page follows it; the split's record of where a page came from is removed from each page; a page the book copied from its pass-through folder goes back into one; and the other files of the target's folder are copied as they are, but for those no unpacker writes into a part: a file under a name beginning with a dot, a `HEAD` that would make its folder a repository to Git, and a file a coding assistant takes for its instructions (`CLAUDE.md`), each left out and named in a warning. A page whose own name would be such a file's is written under another, the references to it following. `project.yaml` is the book's, with `contents` naming the pages as they now are. The book's sidecars keyed on a table's content or an image's path are copied; `page-names.csv` is not.

`-o` names the new project's folder. The pages are written as one part of it (`--part`, `book` by default), which must be missing or empty. A `project.yaml` or a sidecar already there is left as it is, and the program says what it would have written.

Until the last page is written, the part's folder holds a hidden file, `.unpacking`. If the program is stopped before then, a run of [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md), and this program itself stop at that folder and say so: empty it, the hidden file too, and run the same command again.

The options `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` limit what the program and the programs it starts may use, since a file it reads may come from anyone.

# OPTIONS

<!-- generated: options -->
- _PAGES_

  A target's output directory.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  The folder to write the new book's project in.

- **--book** _BOOK_

  The book's directory (default: the pages' parent, or the project the pages are in).

- **--part** _NAME_

  The part of the project to write (default: book). -o names the project's folder: the pages go to src/NAME/, a finished page to src/NAME/\_pt/, the sidecars to sidecars/NAME/, and project.yaml to the top.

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

Make a new project, `course`, from a project's HTML target:

```sh
python3 $T/bin/adopt-pages.py book/output/html -o course
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-split-pages**(1)](textbookimprover-split-pages.1.md)

In the documentation: [Splitting](../docs/splitting.md).

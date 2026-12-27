---
title: TEXTBOOKIMPROVER-SPLIT-PAGES
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-split-pages - cut filtered intermediates into one page for each heading

# SYNOPSIS

<!-- generated: synopsis -->
**bin/split-pages.py** **--level** _LEVEL_ \[**--sidecar** _SIDECAR_\] \[**--new** _NEW_\] \[**--report** _REPORT_\] \[**--max-memory** _SIZE_\] \[**--max-time** _TIME_\] \[**--max-file-size** _SIZE_\] \[**--max-processes** _N_\] _FILES_...
<!-- /generated -->

# DESCRIPTION

`split-pages.py` is a step of a conversion, run by [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) between the filter and the rendering where `pages.split_level` is set. It reads the filtered intermediates (_source_`.filtered.json`) and writes one _source_`--`_name_`.filtered.json` for each piece. It prints the pieces' paths on standard output, one on each line, in reading order.

A piece is everything from a top-level heading of the chosen level, or a shallower one, up to the next. The heading becomes the piece's title, its id is kept as an empty anchor at the top of the piece so that links to the section still arrive, and the headings below it move up so that each piece starts at level 2. What precedes the first cut is a piece of its own unless it is empty. The page-names sidecar (`--sidecar`) gives a piece another file name.

# OPTIONS

<!-- generated: options -->
- _FILES_...

  \<page\>.filtered.json.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--level** _LEVEL_

  Cut at headings of this level or shallower; 0 leaves every file whole.

- **--sidecar** _SIDECAR_

  Page-names.csv: source,heading,name.

- **--new** _NEW_

  Where to write prefilled rows for pieces the sidecar does not name.

- **--report** _REPORT_

  Every piece written, with its source and part.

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

Cut a chapter at its level-2 headings:

```sh
python3 $T/bin/split-pages.py --level 2 chapter-7.filtered.json
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-adopt-pages**(1)](textbookimprover-adopt-pages.1.md)

In the documentation: [Splitting](../docs/splitting.md).

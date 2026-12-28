---
title: TEXTBOOKIMPROVER-UNPACK-JEKYLL
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-unpack-jekyll - unpack a Jekyll site's Markdown sources into a project's sources

# SYNOPSIS

<!-- generated: synopsis -->
**bin/unpack-jekyll.py** **-o** _OUTPUT_ \[**--max-memory** _SIZE_\] \[**--max-time** _TIME_\] \[**--max-file-size** _SIZE_\] \[**--max-processes** _N_\] \[**--no-sandbox**\] \[**--part** _NAME_\] _SOURCE_
<!-- /generated -->

# DESCRIPTION

`unpack-jekyll.py` reads the sources of a book kept as a Jekyll site (just-the-docs is the usual theme), which keeps a page in each `.md` file, in folders, and orders the pages by each page's front matter (`parent`, `grand_parent`, `nav_order`).

It writes one Markdown page for each page of the site, named from its path as [**textbookimprover-unpack-site**(1)](textbookimprover-unpack-site.1.md) names the saved page of the same address (`end-to-end/dhcp.md` becomes `end-to-end-dhcp.md`), so that the two routes to one book can be compared page by page. In each page the front matter is reduced to its title, and the body is read with Pandoc and written back as Pandoc's Markdown. `project.yaml` holds the order the front matter gives.

The project it writes is one [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) builds. What the unpacking noticed and did not decide is listed in `unpack-report.csv`.

It reads what it is given in a sandbox of its own (bubblewrap, or Landlock where bubblewrap does not work), which shows it that, the system's programs, and TextbookImprover, lets it write the project's folder alone, and has no network. Where neither can be had it stops, unless it is given `--no-sandbox`.

Run by itself, the program holds itself and the programs it starts to the limits a run gives its programs, since a file it reads may come from anyone: `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` set them. Started by a run, it has the run's.

# OPTIONS

<!-- generated: options -->
- _SOURCE_

  The folder of the Jekyll site's sources.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  The folder to write the project in.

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

Unpack a site's sources:

```sh
python3 $T/bin/unpack-jekyll.py textbook/ -o cs168-md
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-unpack-site**(1)](textbookimprover-unpack-site.1.md)

In the documentation: [A site as the source](../docs/site-input.md).

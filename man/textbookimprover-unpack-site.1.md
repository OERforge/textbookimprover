---
title: TEXTBOOKIMPROVER-UNPACK-SITE
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-unpack-site - unpack a book saved from the web into a project's sources, or into an offline copy

# SYNOPSIS

<!-- generated: synopsis -->
**bin/unpack-site.py** **-o** _OUTPUT_ \[_options_\] _INPUTS_...
<!-- /generated -->

# DESCRIPTION

`unpack-site.py` reads pages saved from the web: a folder of a browser's saved pages or of `.mhtml` files, `.mhtml` files, or a web archive (a WARC or a WACZ file). Nothing is fetched: what the save does not hold is reported, not looked for.

By default it writes a book: each page's content and nothing around it. The program that generated the site is recognized from what the pages say of themselves, and its profile (`--profile`) says where the content is and what inside it belongs to the site, not the book, such as a page's own table of contents. With `--whole-pages` it writes a copy of the site that works offline, each page whole, with its stylesheets and scripts.

In both, every reference points to what the project holds: a link between pages to the page's file, an image or a stylesheet to its one copy under `assets/`, and anything not held to the address it had. `project.yaml` holds the book's title and language and, as `contents`, the order the site's own menus give.

A web archive given from outside the project is copied into the project's `upstream/` as a WARC of its own, holding its responses and revisits alone, without the requests its browser sent, the cookies its responses set or carried, or a record that holds a token, and the part is unpacked from that copy. A cookie's value that a page's, a script's, or data's own content repeats is counted and kept, or with `--blank-cookies` overwritten with x's. With `--whole-archive` the archive is copied whole.

The project it writes is one [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) builds. What the unpacking noticed and did not decide is listed in `unpack-report.csv`.

It reads what it is given in a sandbox of its own (bubblewrap, or Landlock where bubblewrap does not work), which shows it that, the system's programs, and TextbookImprover, lets it write the project's folder alone, and has no network. Where neither can be had it stops, unless it is given `--no-sandbox`.

Run by itself, the program holds itself and the programs it starts to the limits a run gives its programs, since a file it reads may come from anyone: `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` set them. Started by a run, it has the run's.

# OPTIONS

<!-- generated: options -->
- _INPUTS_...

  A directory of saved pages or .mhtml files, .mhtml files, or web archives (WARC or WACZ files).

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  The folder to write the project in.

- **--whole-pages**

  Keep each page whole: an offline copy of the site rather than a book's sources.

- **--third-party** _HOST_

  A host serving frameworks or fonts that pages may load from where they are (repeatable; added to a built-in list).

- **--profile** **just-the-docs**|**scribble**|**oercommons**|**asciidoctor**|**wordpress**|**libretexts**|**generic**

  The generator's profile, when it isn't recognized.

- **--whole-archive**

  Copy a web archive into the project's upstream/ whole, with the requests its browser sent and the cookies and tokens its records hold, rather than a copy of its responses without them.

- **--blank-cookies**

  In the copy of a web archive the project's upstream/ is given, overwrite with x's the value of any of the archive's cookies found in a page's, a script's, or data's own content, as a site's script can repeat a session's id, rather than count it and keep it; that content is written as decoded, and a revisit of it is given its new digest unless the revisit comes first in the archive.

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

Unpack a folder of saved pages as a book:

```sh
python3 $T/bin/unpack-site.py saved-pages/ -o book
```

Write an offline copy of the site:

```sh
python3 $T/bin/unpack-site.py saved-pages/ -o site --whole-pages
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-unpack-jekyll**(1)](textbookimprover-unpack-jekyll.1.md)

In the documentation: [A site as the source](../docs/site-input.md), [Making a WARC](../docs/making-warcs.md).

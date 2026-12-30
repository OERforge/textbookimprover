---
title: TEXTBOOKIMPROVER-CHECK-OUTPUT
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-check-output - report what is wrong with the pages, EPUBs, PDFs, and PowerPoint files a run wrote

# SYNOPSIS

<!-- generated: synopsis -->
**bin/check-output.py** \[_options_\] \[_PAGES_...\]
<!-- /generated -->

# DESCRIPTION

`check-output.py` runs at the end of [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), over the pages of the run and the files built from them, and can be run by itself on any such file. A finding does not stop a run: the output exists, and the report is the list to work through. Where there are no findings the report is removed.

The program checks the files it is given. A folder given for one stops it: name the pages in it, or give the folder to [**textbookimprover-audit**(1)](textbookimprover-audit.1.md). A file that is not there, or that cannot be opened, is named, and the rest are checked.

Its own checks need only Python: a link or a fragment that resolves to nothing, an image with no `alt` attribute, a heading that skips a level, a duplicate id, a table with neither header cells nor a caption, a page with no language or title, an EPUB whose manifest, spine, and archive disagree, and a PowerPoint file a deck's target wrote. epubcheck and the Nu HTML checker are run as well where they are installed, and veraPDF on a PDF; `--quick` leaves them out.

`--wcag` adds checks against WCAG's machine-testable criteria, WCAG 2.1 AA unless `--wcag-version` and `--wcag-level` choose otherwise: axe-core on each page, presentation, and EPUB content document, in Playwright's Chromium, off the network and sandboxed; veraPDF's WCAG profile on each PDF; and DAISY's Ace on each EPUB, where it is installed. What they find is a note, never an error. With `--wcag` and nothing to check, the program runs each tool on a probe of its own and reports whether the setup works.

Run by itself, the program holds itself and the programs it starts to the limits a run gives its programs, since a file it reads may come from anyone: `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` set them. Started by a run, it has the run's.

# OPTIONS

<!-- generated: options -->
- \[_PAGES_...\]

  HTML pages to check.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--pages** _PAGES\_FILE_

  A file listing pages, one per line; a .filtered.json name stands for its .html.

- **--epub** _EPUB_

  An EPUB to check (repeatable).

- **--pdf** _PDF_

  A PDF to check (repeatable).

- **--pptx** _PPTX_

  A PowerPoint file to check (repeatable).

- **--documents** _DOCUMENTS_

  A JSON file naming each page's document, {page: name}: one alt text on different images is looked for within a document, and the pages are one without it.

- **--authored** _FOLDER_

  A folder whose pages and EPUBs are copies of the book's own (a source target's), where alt="" is the author's word that a picture is decorative (repeatable).

- **--report** _REPORT_

  Write findings here as CSV.

- **--quick**

  Skip epubcheck, the Nu checker, veraPDF, and Ace even if installed.

- **--wcag**

  Check against WCAG's machine-testable criteria too: axe-core on each page, presentation, and EPUB's content document, in Playwright's Chromium, locked down, veraPDF's WCAG 2.2 machine profile on each PDF, with its WCAG modules from VERAPDF\_WCAG, and DAISY's Ace on each EPUB, when it's installed; what they find is a note, never an error; with nothing else to check, check the setup.

- **--wcag-version** **2.0**|**2.1**|**2.2**

  With --wcag, the version of WCAG checked against, the criteria of the versions before it among its own (default 2.1).

- **--wcag-level** **AA**|**AAA**

  With --wcag, the level checked to, the levels below it among it (default AA).

- **--best-practice**

  With --wcag, axe-core's best practices on pages too (landmarks, heading order), beyond WCAG's criteria.

- **--experimental**

  With --wcag, axe-core's experimental rules on pages too, those within the version and level (a table's headers, a paragraph styled as a heading), and with --best-practice its experimental best practices; rules axe-core is still trying.

- **--ace-unsafe-zip**

  With --wcag, give DAISY's Ace an EPUB whose ZIP holds a symbolic link, a name given twice, or a name that leads outside its folder, which it otherwise isn't given, since Ace's unpacker may then write outside its own folder; for an EPUB you trust.

- **--ace-no-sandbox**

  With --wcag, run DAISY's Ace without the sandbox it's otherwise run in (bubblewrap), so that an EPUB's scripts run in a browser with the network and your files; for an EPUB you trust, where bubblewrap doesn't work.

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.

- **--verbose**

  With --wcag, a note for each element axe-core names and each check veraPDF failed, listed in the summary too, with what the page or the PDF has there (an element's markup, a link's address), where each rule's are otherwise counted in one.
<!-- /generated -->

# ENVIRONMENT

- `EPUBCHECK_JAR`, `VNU_JAR`

  epubcheck's and the Nu HTML checker's jar files, when they are not commands on the path.

- `VERAPDF`, `VERAPDF_WCAG`

  veraPDF, and the folder that holds its WCAG modules.

- `ACE`

  DAISY's Ace, when it is not a command on the path.

- `TEXTBOOKIMPROVER_VENV`

  The virtual environment Playwright is in, for `--wcag`, when it is not `~/.local/opt/textbookimprover-venv`. Set to nothing, none is looked for.

- `TEXTBOOKIMPROVER_BROWSERS`

  The folder Playwright keeps its browsers in, when its Chromium is to be started for `--wcag` though someone else could have changed it. It is not for a service that takes books from strangers.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Check an EPUB:

```sh
python3 $T/bin/check-output.py --epub book.epub
```

Check two pages against WCAG 2.1 AA as well:

```sh
python3 $T/bin/check-output.py --wcag page1.html page2.html
```

Report whether the `--wcag` tools are installed and work:

```sh
python3 $T/bin/check-output.py --wcag
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-audit**(1)](textbookimprover-audit.1.md)

In the documentation: [Checking](../docs/checking.md), [Installation](../docs/installation.md).

---
title: TEXTBOOKIMPROVER-AUDIT
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-audit - report what is wrong with files, without converting them

# SYNOPSIS

<!-- generated: synopsis -->
**bin/audit.py** \[_options_\] _PATHS_...
<!-- /generated -->

# DESCRIPTION

`audit.py` takes Word and Markdown sources, PowerPoint decks, HTML pages, EPUBs, and PDFs, in any mix, and writes two reports to the output folder (the first folder given, or the one `-o` names): `audit.csv`, one finding in each row, and `audit.md`, the same findings as a report for a person, with each PDF's metadata and claims.

A file that was audited where it is and has not changed since, by its SHA-256, is not read again unless `--force` is given. The program writes over nothing in the output folder that an audit did not write.

Pandoc is needed to read a source. pypdf, epubcheck, the Nu HTML checker, and veraPDF are used where they are installed, each found as the output check finds it, and reported as absent where it is not. `--wcag` adds the checks [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md) makes with the same option; what they find is a note, never an error.

The options `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` limit what the program and the programs it starts may use, since a file it reads may come from anyone.

# OPTIONS

<!-- generated: options -->
- _PATHS_...

  A file to audit, or a directory whose files are audited.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  Directory for audit.csv, audit.md, and the cache (default: the first directory given, else the current one).

- **--force**

  Audit every file, cached or not.

- **--no-cache**

  Neither read nor write the cache.

- **--quick**

  Skip the external validators.

- **--wcag**

  Check against WCAG's machine-testable criteria too: axe-core on the HTML pages and EPUBs, with Playwright, veraPDF's WCAG 2.2 machine profile on each PDF, with its WCAG modules from VERAPDF\_WCAG, and DAISY's Ace on each EPUB, when it's installed; what they find is a note, never an error.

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

- **--verbose**

  With --wcag, a note for each element axe-core names and each check veraPDF failed, listed in the report too, with what the file has there (an element's markup, a link's address), where each rule's are otherwise counted in one.

- **--report-html**

  Also write the report as audit.html.

- **--report-docx**

  Also write the report as audit.docx, in the current Word format so Word's own checker runs on it.

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.
<!-- /generated -->

# ENVIRONMENT

- `EPUBCHECK_JAR`, `VNU_JAR`, `VERAPDF`, `VERAPDF_WCAG`, `ACE`

  Where epubcheck, the Nu HTML checker, veraPDF, veraPDF's WCAG modules, and Ace are, when they are not commands on the path.

- `TEXTBOOKIMPROVER_VENV`

  The virtual environment Playwright is in, for `--wcag`, when it is not `~/.local/opt/textbookimprover-venv`. Set to nothing, none is looked for.

- `TEXTBOOKIMPROVER_BROWSERS`

  The folder Playwright keeps its browsers in, when its Chromium is to be started for `--wcag` though someone else could have changed it. It is not for a service that takes books from strangers.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Audit every file in a folder, the reports written there:

```sh
python3 $T/bin/audit.py ~/books/econ/output/pdf
```

Audit two files, the reports written to another folder:

```sh
python3 $T/bin/audit.py chapter-1.docx book.pdf -o reports
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md)

In the documentation: [Auditing](../docs/auditing.md), [Checking](../docs/checking.md).

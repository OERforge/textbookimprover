---
title: TEXTBOOKIMPROVER-TABLE-HEADERS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-table-headers - decide each table's headers, from the sidecar or a guess, and report them

# SYNOPSIS

<!-- generated: synopsis -->
**bin/table-headers.py** \[_options_\] _FILES_...
<!-- /generated -->

# DESCRIPTION

`table-headers.py` is the table-headers step of a conversion, run by [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) before Pandoc reads the Word files, because the evidence the guess reads (rows marked to repeat, bold text, shading) does not survive Pandoc's reader. For each data table it computes the table's key, reads what a person declared for that key in the sidecar, computes what the file suggests, and records both.

It reads and writes three files. `table-headers.csv` is the sidecar, which a person owns. `table-headers-new.csv` holds one prefilled row for each table the sidecar has no row for; it is written when there are such tables and removed when there are none. `table-headers-report.csv` says what was decided for every table in this run. With `--resolved`, it also writes a JSON file for the filter and for [**textbookimprover-remediate**(1)](textbookimprover-remediate.1.md): for each source, the value in effect for each data table.

# OPTIONS

<!-- generated: options -->
- _FILES_...

  .docx files.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--sidecar** _SIDECAR_

  The sidecar to read (default table-headers.csv).

- **--new** _NEW\_PATH_

  Where prefilled rows for unclaimed tables go.

- **--report** _REPORT_

  Where the per-table report goes.

- **--resolved-html** _RESOLVED\_HTML_

  Where to write the value in effect for each HTML page's tables, with who decided it, for a remediated source.

- **--resolved** _RESOLVED_

  JSON of the value in effect per table, for the filter.

- **--verbose**

  Taken, and changes nothing: nothing reads it.

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.
<!-- /generated -->

# EXIT STATUS

0; 1 when a row of the sidecar matched no table; 2 for a command line that cannot be used, or a sidecar that is not UTF-8 and reads in no code page Excel saves in.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Decide the headers of every table in a folder's Word files:

```sh
python3 $T/bin/table-headers.py *.docx --sidecar table-headers.csv --new table-headers-new.csv --report table-headers-report.csv
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-remediate**(1)](textbookimprover-remediate.1.md), [**textbookimprover-table-census**(1)](textbookimprover-table-census.1.md), [**textbookimprover-table-samples**(1)](textbookimprover-table-samples.1.md)

In the documentation: [Sidecar reference](../docs/sidecar-reference.md).

---
title: TEXTBOOKIMPROVER-COMPARE-OUTPUT
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-compare-output - compare two runs of a conversion by what their pages mean

# SYNOPSIS

<!-- generated: synopsis -->
**util/compare-output.py** \[_options_\] _BASELINE_ \[_CANDIDATE_\]
<!-- /generated -->

# DESCRIPTION

A change to how a document reaches HTML (another version of Pandoc, a filter moved) rewrites nearly every byte of the output while usually changing nothing a reader meets, so a comparison of bytes reports every file. `compare-output.py` reduces each page to what carries meaning (its title, its outline of headings, the shape of each table and its header markup, its lists and block quotations, its figures, and its images with their alternative text) and compares those.

Either side is a folder of output or a JSON file that an earlier comparison saved with `--json`. `--idempotent` expects no difference at all.

# OPTIONS

<!-- generated: options -->
- _BASELINE_

  Directory of output, or a saved --json file.

- \[_CANDIDATE_\]

  Directory of output to compare against it.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--json** _FILE_

  Write the baseline's signatures to FILE and stop, so a run can be archived and compared against later.

- **--ignore** _FIELD_

  Skip a field, e.g. --ignore img\_extensions; repeatable.

- **--examples** _N_

  Examples to print per differing field (default 3).

- **--no-files**

  Skip the file inventory and the reference check, comparing only pages and reports.

- **--no-hash**

  Compare files by size rather than by content, which is faster but cannot tell a renamed file from a rewritten one.

- **--word-tolerance** _PCT_

  How far word counts may drift before being reported, as a percentage (default 2); differences of 5 words or fewer are never reported.

- **--fold-quotes**

  Treat curly quotes, dashes, and ellipses as their ASCII equivalents.

- **--raw-csv**

  Compare report CSVs literally instead of reducing file references to their stems.

- **--idempotent**

  Phrase the summary as an idempotency check.
<!-- /generated -->

# EXIT STATUS

0 when the two runs agree; 1 when they do not.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Compare two folders of output:

```sh
python3 $T/util/compare-output.py before/ after/
```

Compare a folder with a saved run:

```sh
python3 $T/util/compare-output.py baseline.json after/
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-compare-projects**(1)](textbookimprover-compare-projects.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Testing](../docs/testing.md).

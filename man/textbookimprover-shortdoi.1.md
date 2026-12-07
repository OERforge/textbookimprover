---
title: TEXTBOOKIMPROVER-SHORTDOI
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-shortdoi - fill in shortDOIs for the DOIs in a bare-links sidecar

# SYNOPSIS

<!-- generated: synopsis -->
**util/shortdoi.py** \[**--dry-run**\] \[**--min-length** _MIN\_LENGTH_\] \[**--wait** _WAIT_\] \[**--retries** _RETRIES_\] \[**--timeout** _TIMEOUT_\] \[_SIDECAR_\]
<!-- /generated -->

# DESCRIPTION

For each row of a bare-links sidecar whose `Replacement` is empty and whose URL is a DOI at `doi.org` or `dx.doi.org`, `shortdoi.py` asks the International DOI Foundation's shortDOI service (`https://shortdoi.org/`) for the DOI's short form, and writes `https://doi.org/` followed by it as the `Replacement`. A run then makes that the link's address and text. A row that already has a `Replacement` is a decision, and is not changed.

Asking for a DOI that has no shortDOI creates one, so `--dry-run` asks for nothing. The program uses the network.

# OPTIONS

<!-- generated: options -->
- \[_SIDECAR_\]

  The sidecar to fill in (default bare-links.csv).

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--dry-run**

  Say what would be looked up; ask nothing, write nothing.

- **--min-length** _MIN\_LENGTH_

  Look up only DOI addresses at least this long (APA: a long or complex DOI).

- **--wait** _WAIT_

  Seconds between requests (default 1).

- **--retries** _RETRIES_

  How many more times a lookup the service refused or failed is tried (default: 3).

- **--timeout** _TIMEOUT_

  Seconds to wait for the service's answer to a lookup (default: 30.0).
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Say which rows would be filled:

```sh
python3 $T/util/shortdoi.py bare-links.csv --dry-run
```

Fill those whose DOI is 40 characters or longer:

```sh
python3 $T/util/shortdoi.py bare-links.csv --min-length 40
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-remediate**(1)](textbookimprover-remediate.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Bare links](../docs/bare-links.md).

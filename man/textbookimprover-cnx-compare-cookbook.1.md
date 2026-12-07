---
title: TEXTBOOKIMPROVER-CNX-COMPARE-COOKBOOK
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-cnx-compare-cookbook - compare unpack-cnx.py's baking with cookbook's, on cookbook's sample books

# SYNOPSIS

<!-- generated: synopsis -->
**util/cnx-compare-cookbook.py** \[**--show** _N_\] _COOKBOOK_ \[_SAMPLES_...\]
<!-- /generated -->

# DESCRIPTION

openstax/cookbook keeps, for each of its recipes, a sample book as OpenStax's assembly writes one and the same book as the recipe bakes it. `cnx-compare-cookbook.py` bakes each sample with `unpack-cnx.py`'s port of the recipe and compares the result with cookbook's, page by page, as the words of each page in order. Every page that differs is listed.

It is for porting a recipe, or for bringing the ports up to date with a newer cookbook. _COOKBOOK_ is a clone of `https://github.com/openstax/cookbook`.

# OPTIONS

<!-- generated: options -->
- _COOKBOOK_

  A clone of openstax/cookbook.

- \[_SAMPLES_...\]

  Samples to compare (default: every one whose recipe has a port).

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--show** _N_

  Show where, up to N places a page.
<!-- /generated -->

# EXIT STATUS

1 if any page differs.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Compare every sample book:

```sh
python3 $T/util/cnx-compare-cookbook.py cookbook
```

Compare one, showing five differences on each page:

```sh
python3 $T/util/cnx-compare-cookbook.py cookbook statistics --show 5
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-unpack-cnx**(1)](textbookimprover-unpack-cnx.1.md), [**textbookimprover-cnx-compare-word**(1)](textbookimprover-cnx-compare-word.1.md), [**textbookimprover-cnx-compare-assembly**(1)](textbookimprover-cnx-compare-assembly.1.md)

In the documentation: [Utilities](../docs/utilities.md), [A CNXML book as the source](../docs/cnx-input.md).

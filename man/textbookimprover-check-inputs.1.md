---
title: TEXTBOOKIMPROVER-CHECK-INPUTS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-check-inputs - run a conversion under strace and compare what it read with the inventory of inputs

# SYNOPSIS

<!-- generated: synopsis -->
**util/check-inputs.py** \[**-d** _DIR_\] \[_OPTIONS_...\]
<!-- /generated -->

# DESCRIPTION

`check-inputs.py` runs `convert.py` on a project under **strace**(1) and compares the files the run read with the inventory of the project's inputs (`lib/inputs.py`). Each file in the project, outside `output/`, that the run read before writing it must be in the inventory, and each file the inventory lists as a source, a sidecar, a setting, or a named file must have been read. It is a check of TextbookImprover, for someone who changes it, not of a book.

What follows `--` on the command line is passed to `convert.py`. The run is the project's own run, in its sandbox where it has one, and writes `output/` as any run does. It needs Linux and strace, and takes about twice as long as the run alone.

# OPTIONS

<!-- generated: options -->
- \[_OPTIONS_...\]

  After --, options for convert.py.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (default: here).
<!-- /generated -->

# EXIT STATUS

0 when the inventory and the run agree; 1 when they do not; 2 when the run could not be traced or failed.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Check the inventory against a full rebuild:

```sh
python3 $T/util/check-inputs.py -d ~/books/econ -- --rebuild
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-write-manifest**(1)](textbookimprover-write-manifest.1.md)

In the documentation: [Utilities](../docs/utilities.md), [The project's layout](../docs/layout.md).

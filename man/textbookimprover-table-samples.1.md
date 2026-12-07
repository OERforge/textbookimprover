---
title: TEXTBOOKIMPROVER-TABLE-SAMPLES
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-table-samples - collect one real example of each table shape into one Word file

# SYNOPSIS

<!-- generated: synopsis -->
**util/table-samples.py** \[**-o** _OUTPUT_\] \[**--case** _CASE_\] \[**--per-case** _PER\_CASE_\] \[**--random**\] \[**--seed** _SEED_\] \[**--compat** _COMPAT_\] \[**--list-cases**\] \[_FILES_...\]
<!-- /generated -->

# DESCRIPTION

`table-samples.py` reads Word files and writes one Word document that holds an example of each shape of table the census knows. Each table is copied from its source, not built again: its style, its table-look flags, its merged cells, its rows marked to repeat, its direct formatting, and its images and links come with it. The document is for seeing every shape a corpus holds and judging what a conversion would do with each.

`--list-cases` names the shapes; `--case` chooses among them; `--random`, with `--seed`, chooses the examples at random.

# OPTIONS

<!-- generated: options -->
- \[_FILES_...\]

  Source .docx files, or directories to search for them.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  The Word file to write (default: table-samples.docx).

- **--case** _CASE_

  Only this case (repeatable).

- **--per-case** _PER\_CASE_

  Examples per case (default 1).

- **--random**

  Pick a different example of each shape, and print the seed used so the same set can be had again.

- **--seed** _SEED_

  Sample with this seed (implies --random).

- **--compat** _COMPAT_

  CompatibilityMode to declare, or none to omit settings.xml entirely (default 15).

- **--list-cases**

  Print the cases this knows about and exit.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Collect an example of each shape:

```sh
python3 $T/util/table-samples.py book/*.docx -o samples.docx
```

Name the shapes:

```sh
python3 $T/util/table-samples.py --list-cases
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-table-census**(1)](textbookimprover-table-census.1.md), [**textbookimprover-table-headers**(1)](textbookimprover-table-headers.1.md)

In the documentation: [Utilities](../docs/utilities.md).

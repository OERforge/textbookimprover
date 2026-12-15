---
title: TEXTBOOKIMPROVER-MAKE-IMPORT-TESTS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-make-import-tests - build three test cartridges that show what an LMS does on a second import

# SYNOPSIS

<!-- generated: synopsis -->
**util/make-import-tests.py** \[**-o** _OUT\_DIR_\]
<!-- /generated -->

# DESCRIPTION

`make-import-tests.py` builds three Common Cartridges that differ in one way each, with the same manifest identifier, resource identifiers, page titles, and number of pages: `1-flat.imscc`, with chapters at the top level and files at the package's root; `2-wrapped.imscc`, with the same chapters inside one module; and `3-prefixed.imscc`, with the same structure and the files under a folder. Imported into a course in that order, they show what a learning management system does with a cartridge imported again.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUT\_DIR_, **--out-dir** _OUT\_DIR_

  Where to write them (default: .).
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write the three cartridges:

```sh
python3 $T/util/make-import-tests.py -o import-tests
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-make-role-tests**(1)](textbookimprover-make-role-tests.1.md), [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Brightspace](../docs/brightspace.md).

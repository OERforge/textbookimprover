---
title: TEXTBOOKIMPROVER-MAKE-ROLE-TESTS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-make-role-tests - build test cartridges that show which pages an LMS hides from learners

# SYNOPSIS

<!-- generated: synopsis -->
**util/make-role-tests.py** \[**-o** _OUT\_DIR_\]
<!-- /generated -->

# DESCRIPTION

`make-role-tests.py` builds two Common Cartridges, each one module of seven pages, the resource of each page carrying another set of roles, from none to Instructor and Mentor, and the first page linking to the others. `role-test-dot.imscc` differs from `role-test.imscc` in keeping one page's file in a folder whose name begins with a dot. Imported into a course and opened as a learner, they show which roles a learning management system hides and which pages a learner can still open from a link.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUT\_DIR_, **--out-dir** _OUT\_DIR_

  Where to write them (default: .).
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write the two cartridges:

```sh
python3 $T/util/make-role-tests.py -o role-tests
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-make-import-tests**(1)](textbookimprover-make-import-tests.1.md), [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Brightspace](../docs/brightspace.md).

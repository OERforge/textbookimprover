---
title: TEXTBOOKIMPROVER-MIGRATE-CONFIG
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-migrate-config - split a version 0.1 imsmanifest.yaml into the three settings files

# SYNOPSIS

<!-- generated: synopsis -->
**util/migrate-config.py** \[**-d** _DIR_\] \[**--dry-run**\]
<!-- /generated -->

# DESCRIPTION

`migrate-config.py` reads the `imsmanifest.yaml` that version 0.1 used and writes `project.yaml`, `conversion.yaml`, and `packaging.yaml` from it. It is run once for a book. The original file is not changed and not removed, and the program prints what it did. `--dry-run` writes nothing.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  Directory holding the config (default: .).

- **--dry-run**

  Report the split without writing anything.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Say what would be written for a book in another folder:

```sh
python3 $T/util/migrate-config.py -d path/to/book --dry-run
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-manifest-to-yaml**(1)](textbookimprover-manifest-to-yaml.1.md), [**textbookimprover-move-to-src**(1)](textbookimprover-move-to-src.1.md)

In the documentation: [Utilities](../docs/utilities.md).

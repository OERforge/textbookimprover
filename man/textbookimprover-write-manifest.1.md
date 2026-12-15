---
title: TEXTBOOKIMPROVER-WRITE-MANIFEST
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-write-manifest - write a project's manifest without packing the project

# SYNOPSIS

<!-- generated: synopsis -->
**util/write-manifest.py** \[**-d** _DIR_\] \[**--force**\]
<!-- /generated -->

# DESCRIPTION

`write-manifest.py` writes a project's manifest, `ti-archive.yaml`, at the project's top. The manifest records the project's inputs as the release its identifier and version name, and `convert.py` compares later runs with it. [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md) writes the same file as it packs.

It writes nothing where a manifest already records other inputs under the same identifier and version, unless `--force` is given, and nothing for the default identifier, `book`. It reads the project's files and writes that one file.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (.).

- **--force**

  Write it where one records other inputs under the same identifier and version.
<!-- /generated -->

# FILES

- `ti-archive.yaml`

  The manifest, at the project's top.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write the manifest:

```sh
python3 $T/util/write-manifest.py -d ~/books/econ
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-check-inputs**(1)](textbookimprover-check-inputs.1.md)

In the documentation: [Utilities](../docs/utilities.md), [The project's layout](../docs/layout.md).

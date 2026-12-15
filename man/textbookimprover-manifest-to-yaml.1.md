---
title: TEXTBOOKIMPROVER-MANIFEST-TO-YAML
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-manifest-to-yaml - turn a Common Cartridge manifest into project and packaging settings

# SYNOPSIS

<!-- generated: synopsis -->
**util/manifest-to-yaml.py** \[**-d** _DIR_\] _MANIFEST_
<!-- /generated -->

# DESCRIPTION

`manifest-to-yaml.py` reads an existing `imsmanifest.xml` and writes the `project.yaml` and `packaging.yaml` that [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md) reads. It is run once for a book. It keeps what took work to produce (the order and grouping of the pages, and the metadata) and leaves out what is now generated: the `<file>` entries, which `build-cartridge.py` finds from the pages on every run. A title is left out where it matches the page's own `<title>`.

# OPTIONS

<!-- generated: options -->
- _MANIFEST_

  The imsmanifest.xml to read.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  Directory holding the pages; the configs are written here too (default: .).
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write the two settings files in the current folder:

```sh
python3 $T/util/manifest-to-yaml.py imsmanifest.xml -d .
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md), [**textbookimprover-migrate-config**(1)](textbookimprover-migrate-config.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Packaging](../docs/packaging.md).

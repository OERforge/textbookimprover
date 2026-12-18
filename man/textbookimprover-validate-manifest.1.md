---
title: TEXTBOOKIMPROVER-VALIDATE-MANIFEST
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-validate-manifest - check a Common Cartridge manifest

# SYNOPSIS

<!-- generated: synopsis -->
**bin/validate-manifest.py** \[**--quiet**\] \[_MANIFEST_\]
<!-- /generated -->

# DESCRIPTION

`validate-manifest.py` checks an `imsmanifest.xml` against the Common Cartridge 1.1 schemas, or, where the schemas cannot be used, against what can be checked without them. [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md) makes the same check of each manifest it writes; running this program by hand is for a manifest TextbookImprover did not write. Such a manifest is read with nothing it declares put in its text: one that declares a document type (a `DOCTYPE`), which a cartridge's manifest doesn't have and which can declare an entity naming a file to read, is refused, and no file it names is opened.

# OPTIONS

<!-- generated: options -->
- \[_MANIFEST_\]

  The manifest to check (default: imsmanifest.xml).

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--quiet**

  Say nothing when the manifest is valid.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Check a manifest:

```sh
python3 $T/bin/validate-manifest.py imsmanifest.xml
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md)

In the documentation: [Packaging](../docs/packaging.md).

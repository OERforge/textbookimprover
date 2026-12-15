---
title: TEXTBOOKIMPROVER-READ-CONVERSION-CONFIG
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-read-conversion-config - write a sample of every conversion setting

# SYNOPSIS

<!-- generated: synopsis -->
**bin/read-conversion-config.py** \[**--init**\] \[**-d** _DIR_\] \[**--allow-unknown-keys**\]
<!-- /generated -->

# DESCRIPTION

`read-conversion-config.py --init` writes `conversion-sample.yaml` in the project's folder: every conversion setting with its description above it, each at the value `conversion.yaml` gives it or else at its default, and each target in a block of its own. Renamed `conversion.yaml`, the sample loses nothing that was set there. The sample is written from the schema the tools read (`bin/schema-conversion.yaml`), so it describes the settings of the version that wrote it.

`convert.py` reads the settings itself; this program is run by hand, to start or to review a project's `conversion.yaml`.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--init**

  Write conversion-sample.yaml: every setting with its description, at the value conversion.yaml gives it or its default, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (default: .).

- **--allow-unknown-keys**

  Report settings this version does not know about instead of refusing them.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write `conversion-sample.yaml` for the project in the current folder:

```sh
python3 $T/bin/read-conversion-config.py -d . --init
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-settings-reference**(1)](textbookimprover-settings-reference.1.md)

In the documentation: [Configuration](../docs/configuration.md), [Conversion settings](../docs/conversion-settings.md).

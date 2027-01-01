---
title: TEXTBOOKIMPROVER-BUILD-CALIBRE-PLUGIN
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-build-calibre-plugin - write the Calibre plug-in as the zip Calibre loads

# SYNOPSIS

<!-- generated: synopsis -->
**util/build-calibre-plugin.py** \[**-o** _FOLDER_\] \[**--check**\]
<!-- /generated -->

# DESCRIPTION

`build-calibre-plugin.py` packs the files of `integrations/calibre/`, and TextbookImprover's license, into `textbookimprover-calibre.zip`, beside them. Run it after changing one of them, since the zip is kept in the repository. In Calibre, Load plugin from file, under Plugins in Preferences, takes it. The same files give the same zip, byte for byte.

The plug-in holds none of TextbookImprover, which it starts where it is installed.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _FOLDER_, **--output** _FOLDER_

  The folder to write it in (default: the plug-in's own, integrations/calibre).

- **--check**

  Write nothing, and exit 1 if the zip there isn't what the plug-in's files make.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write the zip again, after a change to one of the plug-in's files:

```sh
python3 $T/util/build-calibre-plugin.py
```

Write it into the folder for downloads instead:

```sh
python3 $T/util/build-calibre-plugin.py -o ~/Downloads
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-remediate-epub**(1)](textbookimprover-remediate-epub.1.md)

In the documentation: [Remediating an EPUB from Calibre](../docs/calibre.md).

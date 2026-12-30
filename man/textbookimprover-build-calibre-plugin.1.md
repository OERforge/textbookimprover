---
title: TEXTBOOKIMPROVER-BUILD-CALIBRE-PLUGIN
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-build-calibre-plugin - write the Calibre plug-in as the zip Calibre loads

# SYNOPSIS

<!-- generated: synopsis -->
**util/build-calibre-plugin.py** \[**-o** _FOLDER_\]
<!-- /generated -->

# DESCRIPTION

`build-calibre-plugin.py` packs the files of `plugins/calibre/`, and TextbookImprover's license, into a zip named for the plug-in's version, `textbookimprover-calibre-0.1.0.zip`. In Calibre, Load plugin from file, under Plugins in Preferences, takes it. The same files give the same zip, byte for byte.

The plug-in holds none of TextbookImprover, which it starts where it is installed.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _FOLDER_, **--output** _FOLDER_

  The folder to write it in (default: the current one).
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write the zip into the folder for downloads:

```sh
python3 $T/util/build-calibre-plugin.py -o ~/Downloads
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-remediate-epub**(1)](textbookimprover-remediate-epub.1.md)

In the documentation: [Remediating an EPUB from Calibre](../docs/calibre.md).

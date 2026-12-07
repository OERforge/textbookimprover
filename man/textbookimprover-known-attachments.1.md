---
title: TEXTBOOKIMPROVER-KNOWN-ATTACHMENTS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-known-attachments - add the files the installed LaTeX attaches to a PDF to the list of known attachments

# SYNOPSIS

<!-- generated: synopsis -->
**util/known-attachments.py** \[**--check**\] \[**--list** _FILE_\]
<!-- /generated -->

# DESCRIPTION

`convert.py`'s options `--no-active-content` and `--strip-active-content` keep a file that LaTeX attaches to a PDF only where the file's bytes are listed in `lib/known-attachments.yaml`. A new release of LaTeX that changes one of those files makes every PDF built with it stop a run under `--no-active-content`, until the file is listed.

`known-attachments.py` builds a one-line document with the installed LuaLaTeX, tagged and declaring PDF/UA-2 and PDF/A-4f, in a folder of its own that it deletes afterward, and adds each file that PDF holds and the list lacks. It is for a person who maintains TextbookImprover, after a new release of LaTeX.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--check**

  Say what would be added, and change nothing; exit 1 if anything would be.

- **--list** _FILE_

  The list (default: TextbookImprover's own, lib/known-attachments.yaml).
<!-- /generated -->

# EXIT STATUS

With `--check`, 1 if there is a file to add.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Say what would be added, and change nothing:

```sh
python3 $T/util/known-attachments.py --check
```

Add it:

```sh
python3 $T/util/known-attachments.py
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-build-pdf**(1)](textbookimprover-build-pdf.1.md)

In the documentation: [Utilities](../docs/utilities.md).

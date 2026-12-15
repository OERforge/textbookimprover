---
title: TEXTBOOKIMPROVER-IMPORT-FILES
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-import-files - bring the files a part's pages name into the part

# SYNOPSIS

<!-- generated: synopsis -->
**util/import-files.py** \[**-d** _DIR_\] \[**--part** _NAME_\] \[**--from** _FOLDER_\] \[**--fetch**\] \[**--dry-run**\]
<!-- /generated -->

# DESCRIPTION

`import-files.py` reads a part's Markdown, HTML, and AsciiDoc pages (`src/`_part_`/`) and, for each picture or file a page names, mends what would keep a run from reading it. A path written with a backslash is written with forward slashes, and one in another case than its file's is written in the file's case. A picture of one kind under another kind's extension is mended. A file named outside the part is copied in from the folder `--from` names. With `--fetch`, a picture named by URL is saved into the part.

Run it from the project's folder, or give `-d`. `--dry-run` says what it would do and changes nothing.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (default: this one).

- **--part** _NAME_

  The part of the project to work on, as convert.py passes it; the book's when left out.

- **--from** _FOLDER_

  Copy a file a page names outside the part in from FOLDER, into src/\<part\>/imported/; may be given again. Never a dot name below it.

- **--fetch**

  Fetch each picture a page names by URL into src/\<part\>/remote/, from the public internet alone.

- **--dry-run**

  Say what it would do, and do nothing.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Say what would be done:

```sh
python3 $T/util/import-files.py --dry-run
```

Do it for the part `slides`, copying from another folder and fetching pictures:

```sh
python3 $T/util/import-files.py --part slides --from ../shared --fetch
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-move-to-src**(1)](textbookimprover-move-to-src.1.md), [**textbookimprover-import-pages**(1)](textbookimprover-import-pages.1.md)

In the documentation: [Utilities](../docs/utilities.md), [The project's layout](../docs/layout.md).

---
title: TEXTBOOKIMPROVER-STRIP-METADATA
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-strip-metadata - take metadata about their makers out of pictures, videos, sounds, PDFs, and office files

# SYNOPSIS

<!-- generated: synopsis -->
**util/strip-metadata.py** \[_options_\] _PATH_...
<!-- /generated -->

# DESCRIPTION

`strip-metadata.py` takes the metadata about the people who made them out of pictures, videos, sounds, PDFs, and Office and OpenDocument files that are in no project, as a run does for a book's outputs (`project.strip_metadata`). Each _PATH_ is a file or a folder; a folder's files are read below it, with no link followed and no name that begins with a dot.

`--level` chooses how much is taken. `report` writes nothing and lists what `private` would take. `private`, the default, keeps a picture's color profile, orientation, and resolution; its rights, license, and credit; its creator; and its description and alternative text; and of a video or a sound its title, album, words, and chapters too. `bare` keeps only what a picture needs to be drawn as it is, and what a video or a sound needs to be played. A TIFF picture and an AVI, Windows Media, AIFF, AAC, or MPEG file are named and left as they are. `--keep` adds a category or a field to what is kept.

With `-o`, a copy of each file read goes into the folder named, and nothing there is written over. With `--in-place`, each file that changed is replaced by its stripped copy. The files are read in a sandbox (bubblewrap, or Landlock), since they may come from anyone; where neither can be used, the program stops unless `--no-sandbox` is given.

# OPTIONS

<!-- generated: options -->
- _PATH_...

  A file or a folder.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUT_, **--output** _OUT_

  Write a copy of each file into OUT, stripped or not.

- **--in-place**

  Replace each file that changed by its stripped copy.

- **--level** **report**|**private**|**bare**

  Report, private (the default), or bare.

- **--keep** _WHAT_

  With private, keep a category (gps, software, timestamps, device) or an EXIF field by name; may be given again.

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--no-sandbox**

  Read the files in this program, with no sandbox around it.

- **--max-memory** _SIZE_

  The memory this program and the strip may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time the strip may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file the strip may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now the strip may start (0 for no limit); by default 2048.
<!-- /generated -->

# EXIT STATUS

0; 1 where a file could not be read; 2 where nothing was stripped: an option that cannot be used, a name the output folder already has, or no sandbox.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

List what would be taken from a folder's files:

```sh
python3 $T/util/strip-metadata.py --level report photos/
```

Write stripped copies:

```sh
python3 $T/util/strip-metadata.py photos/ -o stripped/
```

Replace two files with stripped copies:

```sh
python3 $T/util/strip-metadata.py cover.jpg talk.pptx --in-place
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Metadata](../docs/metadata.md).

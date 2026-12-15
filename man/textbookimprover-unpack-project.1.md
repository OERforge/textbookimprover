---
title: TEXTBOOKIMPROVER-UNPACK-PROJECT
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-unpack-project - check and extract a project archive, or any BagIt bag

# SYNOPSIS

<!-- generated: synopsis -->
**bin/unpack-project.py** \[_options_\] _ARCHIVE_
<!-- /generated -->

# DESCRIPTION

`unpack-project.py` checks and extracts a project archive (`.tiproj`), or any BagIt bag, zipped, tarred, or as a folder, and any RO-Crate. A project archive becomes a working folder, the project as it was packed, which [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) builds; any other bag is extracted whole and remains a bag. Nothing is written where the archive or its folder is refused, or where the check finds a problem. Nothing of the archive is run. Python and PyYAML are all it needs.

A thin project archive lists some of its files by address in place of holding them, and is extracted only with `--fetch`. The program says first which hosts it will ask, for how much, and that each sees this computer's address; fetches each file into a store kept by hash; checks it by the hash the manifest gives; and puts it at its path before the project is checked again whole. A file whose hash differs stops the extraction. The download uses `https:` alone, never a private address, and runs in a sandbox.

`--replicate` builds a project archive again from the build record it holds (`ti-build.yaml`). It extracts the archive into a folder of its own, sets `SOURCE_DATE_EPOCH` to the moment the record gives, runs `convert.py` there in its sandbox with those options of the recorded command line that change what a build writes and loosen nothing, and says how the software differs from what is recorded and whether each output the record lists came out the same. Replicating needs what building the book needs.

# OPTIONS

<!-- generated: options -->
- _ARCHIVE_

  A .tiproj, a zipped or tarred bag, or a bag's folder.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-o** _OUTPUT_, **--output** _OUTPUT_

  The folder to extract into, which mustn't hold anything (a folder named after the bag, here).

- **--check**

  Check it; extract nothing.

- **--replicate**

  Build a project archive again from its build record, and say whether each output came out the same (-o keeps the build).

- **--differences** _FOLDER_

  With --replicate, of an archive with outputs: where to leave the archive's copy and the rebuilt copy of each output that differs (\<archive\>-differences, here).

- **--fetch**

  Fetch what a thin archive lists by URL, saying from where first, each file checked by its hash.

- **--store** _FOLDER_

  With --fetch: where fetched files are kept by hash (\~/.cache/textbookimprover/fetched).

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--insecure-urls**

  With --fetch: take http: addresses and certificates that aren't valid; each file is still checked by its hash.

- **--no-sandbox**

  Fetch (with --fetch), and read the pages for the report, where neither bubblewrap nor Landlock can keep the download and Pandoc from the rest of the computer.

- **--toc** _OUTLINE_

  With --replicate: the outline the recorded build read (a PDF or an EPUB), used in place of the stub the archive holds; its SHA-256 must be the record's.

- **--trust-latex** _LEVEL_

  With --replicate: how far the build trusts the book's LaTeX (lib/latextrust.py): onlysafe by default, or the record's level where that's stricter, since an archive may be anyone's; the record's level builds it as it was built, and --paranoid gives no.

- **--active-content** _HOW_

  With --replicate: refuse builds it with --active-content refuse, refusing one whose pages, files, or template hold what can run in a reader's browser, since an archive may be someone else's; allow (the default) as its record has it.

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.
<!-- /generated -->

# EXIT STATUS

0 when the archive is valid and, without `--check`, extracted; 1 when it is not valid; 2 when it cannot be read as a bag or a crate. With `--replicate`: 0 when every output came out the same, the run's reports aside; 1 when one differs or is missing; 2 when the build could not be made again.

# FILES

- `~/.cache/textbookimprover/fetched/`

  The store `--fetch` keeps fetched files in, by hash, unless `--store` names another.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Check an archive and extract it into `./econ-1.2/`:

```sh
python3 $T/bin/unpack-project.py econ-1.2.tiproj
```

Check it and extract nothing:

```sh
python3 $T/bin/unpack-project.py --check econ-1.2.tiproj
```

Build it again and compare the outputs with those recorded:

```sh
python3 $T/bin/unpack-project.py --replicate econ-1.2.tiproj
```

Complete a thin archive:

```sh
python3 $T/bin/unpack-project.py --fetch econ-1.2.tiproj
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md), [**textbookimprover-fetch-project**(1)](textbookimprover-fetch-project.1.md), [**textbookimprover-compare-projects**(1)](textbookimprover-compare-projects.1.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md)

In the documentation: [Project archives](../docs/archives.md).

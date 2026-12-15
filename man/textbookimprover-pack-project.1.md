---
title: TEXTBOOKIMPROVER-PACK-PROJECT
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-pack-project - pack a project as a project archive

# SYNOPSIS

<!-- generated: synopsis -->
**bin/pack-project.py** \[_options_\]
<!-- /generated -->

# DESCRIPTION

`pack-project.py` writes a project archive (`.tiproj`): a zip file holding a BagIt bag whose `data/` folder is the project, without what runs write, with TextbookImprover's manifest and an RO-Crate that describes it. It writes `output/archives/`_folder_`-`_version_`.tiproj`, or the file `-o` names outside the project, and replaces only a project archive there, never another file, a folder, or a link.

Packed after a build of the same inputs that ended well, the archive holds the build's record (`output/ti-build.yaml`), from which [**textbookimprover-unpack-project**(1)](textbookimprover-unpack-project.1.md) `--replicate` can build the book again. `--with-outputs` packs the build's outputs and reports too. `--thin` leaves out each file `project.fetch` says where to fetch, and lists it by its address.

Packing leaves a copy of the archive's manifest, `ti-archive.yaml`, at the project's top, which later runs compare the project with.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (.).

- **-o** _OUTPUT_, **--output** _OUTPUT_

  The archive to write, outside the project or in its output/ (output/archives/\<folder\>-\<version\>.tiproj); a name with no extension is given .tiproj, and only a project archive there is replaced.

- **--with-upstream**

  Pack the parts' upstream files' bytes too, which are otherwise recorded by name, size, and hash.

- **--toc** _FILE_

  The outline (a PDF or an EPUB) a build ordered pages by with --toc, packed beside its build record, its SHA-256 the one the record gives.

- **--toc-stub** _FILE_

  As --toc, but pack a stub of the outline: as many blank pages and the same bookmarks for a PDF, its navigation alone for an EPUB, packed only where it reads as the same outline.

- **--with-outputs**

  An archive with outputs: pack the build's outputs and reports too, as its record lists them, and describe the build in the crate as a Process Run Crate.

- **--built-by** _NAME_

  With --with-outputs, who ran the build, which the crate names only when given.

- **--built-by-orcid** _ORCID_

  With --built-by, the person's ORCID iD (0000-0002-1825-0097 or its address), the crate's identifier for them.

- **--include-all-html**

  Say the archive is of a build that placed pages with --include-all-html, as its record does.

- **--require-record**

  Stop where the build record would be left out (there's none, or it's of a run that failed or of other inputs), rather than pack the project without it.

- **--include-restricted**

  Pack what isn't openly licensed too: a copy of your own, not one to share.

- **--thin**

  Leave out what project.fetch says where to fetch from, listing each file by its address, checked first.

- **--thin-unchecked**

  With --thin: don't fetch each file first to see that its address serves it.

- **--store** _FOLDER_

  With --thin: where fetched files are kept by hash (\~/.cache/textbookimprover/fetched).

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--insecure-urls**

  With --thin: take http: addresses and certificates that aren't valid when checking; each file is still checked by its hash.

- **--no-sandbox**

  Check (with --thin), and read the pages for the warning on replicating the build, where neither bubblewrap nor Landlock can keep the download and Pandoc from the rest of the computer.

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.
<!-- /generated -->

# FILES

- `ti-archive.yaml`

  The manifest, written at the project's top and in the archive.

- `output/ti-build.yaml`

  The record of the last build, packed where it is a build of the inputs the archive holds.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Pack the project, the archive written under its `output/archives/`:

```sh
python3 $T/bin/pack-project.py -d ~/books/econ
```

Pack it to a file elsewhere, with its upstream files:

```sh
python3 $T/bin/pack-project.py -d ~/books/econ --with-upstream -o ~/archives/econ-1.2.tiproj
```

Pack the outputs too, naming who built them:

```sh
python3 $T/bin/pack-project.py -d ~/books/econ --with-outputs --built-by "Ann Lee"
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-unpack-project**(1)](textbookimprover-unpack-project.1.md), [**textbookimprover-compare-projects**(1)](textbookimprover-compare-projects.1.md), [**textbookimprover-fetch-project**(1)](textbookimprover-fetch-project.1.md), [**textbookimprover-write-manifest**(1)](textbookimprover-write-manifest.1.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md)

In the documentation: [Project archives](../docs/archives.md).

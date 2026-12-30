---
title: TEXTBOOKIMPROVER-BUILD-CARTRIDGE
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-build-cartridge - write a Common Cartridge manifest, and optionally its archive, for a project's pages

# SYNOPSIS

<!-- generated: synopsis -->
**bin/build-cartridge.py** \[_options_\]
<!-- /generated -->

# DESCRIPTION

`build-cartridge.py` builds an IMS Common Cartridge manifest (`imsmanifest.xml`) from the pages of a project's `html` target and, with `--zip`, the cartridge's archive (`.imscc`). [**textbookimprover-convert**(1)](textbookimprover-convert.1.md) runs it after the targets are built; run by hand, it needs a project whose `output/` a run made.

It never changes a page, an image, or any other content: it writes only the manifest, the list of files, the sample settings, and the archive. Its settings are in `packaging.yaml`, with the book's own details in `project.yaml`. What can be derived is derived: a page's title is read from its `<title>`, and the files a page needs from the `src` and `href` attributes it uses. Each of those files, and each that `common_files` names, has to be in the folder the pages are in; the program stops at one that is not, and names it. The manifest it writes is checked as [**textbookimprover-validate-manifest**(1)](textbookimprover-validate-manifest.1.md) checks one.

Run by itself, the program holds itself and the programs it starts to the limits a run gives its programs, since a file it reads may come from anyone: `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` set them. Started by a run, it has the run's.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (default: .).

- **-c** _CONFIG_, **--config** _CONFIG_

  Config file (default: \<dir\>/packaging.yaml).

- **--zip**

  Also build the .imscc archive.

- **--include-all-html**

  Append pages that contents doesn't list, and write project-sample.yaml with them.

- **--toc** _PDF-OR-EPUB_

  Take the order and the headings from this PDF's bookmark outline or EPUB's navigation document, which is the book's own table of contents. Overrides contents in the config; the result is written to the sample for review.

- **--no-validate**

  Skip checking the manifest against the Common Cartridge schemas.

- **--package** _NAME_

  Which package to build, when the config defines more than one.

- **--target** _NAME_

  --package's old name, which goes after 1.0.

- **--allow-unknown-keys**

  Report settings this version does not know about instead of refusing them, and keep them if the config is rewritten.

- **--init**

  Write packaging-sample.yaml, and project-sample.yaml when nothing names the book and no run has written one, and stop.

- **--project-hint** _JSON_

  What convert.py read about the book (a master file's title, authors, language, and order), to start project-sample.yaml from.

- **--check**

  Validate only; write nothing.

- **--emit-conversion-config** _DIR_

  Retired in v0.2: stops, naming bin/read-conversion-config.py, since convert.py reads its own settings.

- **--part** _NAME_

  The part of the project to work on, as convert.py passes it; the book's when left out.

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--no-sandbox**

  Build without the sandbox (bubblewrap, or Landlock) that keeps the build to the project, its programs, and output/, with no network, as convert.py keeps a run; for a book you trust, on a machine where neither works.

- **--sandbox-env** _NAME_

  Keep the environment variable NAME inside the sandbox, which keeps only TextbookImprover's own list; may be given again.

- **--sandbox-read** _PATH_

  Show the file or folder PATH inside the sandbox, read-only, for a program that needs it; may be given again.

- **--max-memory** _SIZE_

  The memory this program and each program it starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program it starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program it starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have now its programs may start (0 for no limit); by default 2048.
<!-- /generated -->

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Write `imsmanifest.xml` for the project in the current folder:

```sh
python3 $T/bin/build-cartridge.py
```

Check that a cartridge could be built, and write nothing:

```sh
python3 $T/bin/build-cartridge.py --check
```

Write the manifest and the archive:

```sh
python3 $T/bin/build-cartridge.py --zip
```

Write `packaging-sample.yaml`, every setting with its description, and stop:

```sh
python3 $T/bin/build-cartridge.py --init
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-validate-manifest**(1)](textbookimprover-validate-manifest.1.md), [**textbookimprover-unpack-cartridge**(1)](textbookimprover-unpack-cartridge.1.md)

In the documentation: [Packaging](../docs/packaging.md), [Packaging settings](../docs/packaging-settings.md), [Brightspace](../docs/brightspace.md).

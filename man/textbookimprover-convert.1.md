---
title: TEXTBOOKIMPROVER-CONVERT
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-convert - convert a project's sources into its targets, and package them

# SYNOPSIS

<!-- generated: synopsis -->
**bin/convert.py** \[_ARCHIVE_\] \[_options_\]
<!-- /generated -->

# DESCRIPTION

`convert.py` reads a project and builds every target its `conversion.yaml` declares: pages in HTML, an EPUB, a tagged PDF, Word files, Markdown, AsciiDoc, LaTeX, presentations, and remediated copies of the sources. It then runs the packager, [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md), and the output check, [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md).

Run it in the project's folder, or name that folder with `-d`. A project keeps its settings at its top (`project.yaml`, `conversion.yaml`, `packaging.yaml`), each part's sources in `src/`_part_`/` (`src/book/` for a book), and its sidecars in `sidecars/`_part_`/`. Everything a run writes goes under `output/`, each target in a folder of its own there. A folder that is not a project stops the run; [**textbookimprover-move-to-src**(1)](textbookimprover-move-to-src.1.md) moves a book kept in one folder, as versions through 0.11 read it, into a project.

Given a project archive first (_ARCHIVE_, a `.tiproj` file that [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md) wrote), the run checks the archive as [**textbookimprover-unpack-project**(1)](textbookimprover-unpack-project.1.md) does, extracts it into a new folder named after it, or the folder `--into` names, and builds there. A thin archive is completed only with `--fetch`. The conversion itself never uses the network.

By default the programs a run starts (Pandoc, LuaLaTeX, and the others) run in a sandbox, bubblewrap or Landlock, that shows them the project, their own files, and `output/`, with no network. An option this program does not know is passed to `build-cartridge.py`.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--part** _NAME_

  The part of the project to work on, as convert.py passes it; the book's when left out.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (default: the current one); a path given to another option is then read from DIR.

- **--quiet**

  Don't trace each command as it runs.

- **--into** _FOLDER_

  With a project archive given first, the folder it's extracted into and built in (default: one named after it, in the current folder), which mustn't be there or must be empty.

- **--fetch**

  With a thin project archive given first, fetch the files it lists by URL before anything is built, saying first from where (lib/fetching.py).

- **--store** _FOLDER_

  With --fetch, where fetched files are kept by hash (\~/.cache/textbookimprover/fetched).

- **--insecure-urls**

  With --fetch, take http: addresses and certificates that aren't valid; each file is still checked by its hash.

- **--src-status**

  Say how each part's sources differ from what its upstream file (project.parts.\<part\>.from) unpacks to, the files added, changed, and removed, and stop.

- **--strip-sources** \[_LEVEL_\]

  Take the metadata about its people out of the part's own files in src/\<part\>/ (private, or bare), each original kept in originals/\<part\>/, and move Windows' marks of a download there: once, on a part with no from, before remediating.

- **--check-only**

  Read, gate, pre-pass, filter, and write the reports, then stop: no output directory is written and nothing is packaged.

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--trust-latexmkrc**

  Build a LaTeX book's own PDF with the book's .latexmkrc or latexmkrc, which latexmk runs as Perl: for a book of your own, never one from elsewhere; with --trust-latex yes.

- **--latexmkrc**

  --trust-latexmkrc's old name, kept until after 1.0.

- **--trust-latex** _LEVEL_

  How far LaTeX the book supplies is trusted: no, TeX never runs (a PDF, a deck's PDF, a LaTeX book, and a latex target are refused); onlymath, every formula held to what math uses and other LaTeX refused; onlysafe, onlymath and the raw LaTeX the layout list takes (lib/latex-layout-commands.txt); yes, the book's LaTeX runs (the default, but onlysafe for a project archive given first). Below yes, LaTeX runs without shell escape, never in or from the book's folders, and a pdf.template, front matter's LaTeX, and a LaTeX book are refused, and so is a pdf.metadata file, but for one at onlysafe whose every field is on the page list (docs/configuration.md).

- **--active-content** _HOW_

  What the run does where the book holds what can run in a reader's browser or a document's reader: a script, an event handler, a frame's own page, a script's address, a frame given the camera or more, a page's whole address sent to another site, a link's ping, raw Office markup that fetches or runs, any file the active-content report lists, or an SVG or a PDF in a target once it's built, the run's own PDFs among them. refuse stops the run; strip takes it out of the pages, the header and footer, the template the run writes, and each target's SVGs and PDFs, inside its EPUB, Word, and PowerPoint files too, a WARNING saying what was done with each kind, and stops for a file it copies as it is that holds what it can't take out (an Office file, a deck, one in the pass-through folder); allow (the default) keeps it, the report naming it. refuse or strip for a book from elsewhere.

- **--allow-read** _FOLDER_

  Let a LaTeX book's LaTeX, and the LaTeX a page supplies, read LaTeX's own files (a package, a class, a bibliography, an \\input) in FOLDER, outside the project, for this run; may be given again. Not a picture, nor the system's folders, the home folder, or a dot folder. A build made with it can't be packed.

- **--allow-read-anyway** _FOLDER_

  As --allow-read, for a folder it refuses (a system folder, a drive's, one behind a dot name), with your eyes open: never the whole file system, your home folder or one holding it, nor /root; may be given again.

- **--allow-remote-pictures**

  Leave a picture or a medium a page names by URL as it is, where it otherwise stops the run: a page's readers fetch it as they read, but the sandbox has no network, so a Word file or a PDF comes out without such a picture and a PowerPoint file that has one isn't written, and each has a link to a video or a sound; util/import-files.py --fetch saves each picture into the project instead, for every target.

- **--no-sandbox**

  Convert without the sandbox (bubblewrap, or Landlock) that keeps a run to the project, its programs, and output/, with no network; for a book you trust, on a machine where neither works.

- **--sandbox-env** _NAME_

  Keep the environment variable NAME inside the sandbox, which keeps only TextbookImprover's own list; may be given again.

- **--sandbox-read** _PATH_

  Show the file or folder PATH inside the sandbox, read-only, for a program that needs it; may be given again. The read checks still take only what a part may read, and --allow-read.

- **--max-memory** _SIZE_

  The memory each program the run starts may use (6G, 6000M; 0 for no limit); by default three quarters of the machine's.

- **--max-time** _TIME_

  The processor time each program the run starts may use (7200, 90m, 2h; 0 for no limit); by default 2h.

- **--max-file-size** _SIZE_

  The largest file each program the run starts may write (8G, 500M; 0 for no limit); by default 8G.

- **--max-processes** _N_

  How many more processes and threads than you have when the run begins its programs may start (0 for no limit); by default 2048.

- **--max-document-size** _SIZE_

  What a Word file among the sources, or a Word or PowerPoint reference document, may unpack to in all, by what its zip says of its parts, and a deck among them, or the pictures and PDFs in another zip among them, that unpacks to more than twice the file's own size (1G, 500M; 0 for no limit); by default 256M.

- **--jobs** _N_

  How many LaTeX builds, or Pandoc conversions, run side by side; by default as many as fit in three quarters of the machine's memory, at 4 GB a build and 2 GB a conversion, up to the processors and four.

- **--draft**

  Build where the project's manifest (ti-archive.yaml) would stop the run, its inputs changed under the release it records, and mark the build a draft, not a release, in the build record and the colophon.

- **--new-version** \[_V_\]

  Write project-revised.yaml beside project.yaml, with project.version V or, without V, the manifest's version (or the project's) with its last number raised, and stop: for a new release of your own book.

- **--new-adapter** _NAME_

  Write project-adapted.yaml beside project.yaml, making the book an adaptation with NAME its adapter: a new identifier, the original in project.based\_on, its authors kept; and stop. May be given again; with --publisher, --editor, --title, and --new-version V for the adaptation's own.

- **--new-author** _NAME_

  As --new-adapter, for changes that make a new work: NAME its author in place of the original's, who are credited as the work it's based on.

- **--publisher** _NAME_

  With --new-adapter or --new-author, the adaptation's publisher; without it, none.

- **--editor** _NAME_

  With --new-adapter or --new-author, an editor of the adaptation's; may be given again.

- **--title** _TITLE_

  With --new-adapter or --new-author, the adaptation's title, where it isn't the original's.

- **--relicense** _LICENSE_

  With --new-adapter or --new-author, the adaptation's license in place of the original's; with --holder or --permission.

- **--holder** _NAME_

  With --new-adapter or --new-author, the original's copyright holder, whom you are or act for: it's theirs to adapt and relicense, whatever its license.

- **--permission** _TEXT_

  With --new-adapter or --new-author, the holder's permission to adapt or relicense the original, as it should be printed.

- **--permission-file** _FILE_

  As --permission, read from FILE.

- **--rebuild**

  Build every target and package, whatever its stamp says (as make -B does), keeping the caches in output/work/.

- **--clean**

  Empty output/ first, its caches too, and build everything; only an output/ a run made, never through a link.

- **--allow-unknown-keys**

  Report settings this version does not know about instead of refusing them.

- **--quick**

  Check the output without epubcheck, the Nu HTML checker, and veraPDF, even where they're installed (check-output.py --quick).

- **--wcag**

  Check the output against WCAG's machine-testable criteria too: axe-core on its pages, presentations, and EPUBs, with Playwright, and veraPDF's WCAG 2.2 machine profile on its PDFs, with its WCAG modules from VERAPDF\_WCAG; what they find is a note, never an error (check-output.py --wcag).

- **--wcag-version** **2.0**|**2.1**|**2.2**

  With --wcag, the version of WCAG checked against, the criteria of the versions before it among its own (default 2.1).

- **--wcag-level** **AA**|**AAA**

  With --wcag, the level checked to, the levels below it among it (default AA).

- **--best-practice**

  With --wcag, axe-core's best practices on pages too (landmarks, heading order), beyond WCAG's criteria.

- **--experimental**

  With --wcag, axe-core's experimental rules on pages too, those within the version and level (a table's headers, a paragraph styled as a heading), and with --best-practice its experimental best practices; rules axe-core is still trying.

- **--verbose**

  With --wcag, a note for each element axe-core names and each check veraPDF failed, where each rule's are otherwise counted in one (check-output.py --verbose).

Anything else is passed to build-cartridge.py: --zip, --toc FILE, --check, --include-all-html.
<!-- /generated -->

# ENVIRONMENT

- `SOURCE_DATE_EPOCH`

  The moment every output of the run is dated, in seconds since 1970; without it, the moment the run started.

- `EPUBCHECK_JAR`, `VNU_JAR`, `VERAPDF`, `VERAPDF_WCAG`, `ACE`

  Where the output check finds epubcheck, the Nu HTML checker, veraPDF, veraPDF's WCAG modules, and Ace, when they are not commands on the path.

- `TEXTBOOKIMPROVER_ISBN_RANGES`

  A copy of the International ISBN Agency's range message to read in place of the cached one.

- `TEXTBOOKIMPROVER_VENV`

  The virtual environment Playwright is in, for `--wcag`, when it is not `~/.local/opt/textbookimprover-venv`. Set to nothing, none is looked for.

- `TEXTBOOKIMPROVER_BROWSERS`

  The folder Playwright keeps its browsers in, when its Chromium is to be started for `--wcag` though someone else could have changed it. It is not for a service that takes books from strangers.

# FILES

- `project.yaml`, `conversion.yaml`, `packaging.yaml`

  The project's settings, at its top.

- `src/`_part_`/`, `sidecars/`_part_`/`

  A part's sources and its sidecars.

- `output/`

  Everything a run writes: each target's folder, the reports under `output/reports/`, and the caches under `output/work/`.

- `ti-archive.yaml`

  The project's manifest, which a run compares the project's inputs with.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Build every target the project in the current folder declares:

```sh
python3 $T/bin/convert.py
```

Build the project in another folder, and the cartridge's archive with it:

```sh
python3 $T/bin/convert.py -d ~/books/econ --zip
```

Extract a project archive into `./econ-1.2/` and build it there:

```sh
python3 $T/bin/convert.py econ-1.2.tiproj
```

Read and check the sources and write the reports, without writing a target:

```sh
python3 $T/bin/convert.py --check-only
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-build-cartridge**(1)](textbookimprover-build-cartridge.1.md), [**textbookimprover-build-epub**(1)](textbookimprover-build-epub.1.md), [**textbookimprover-build-pdf**(1)](textbookimprover-build-pdf.1.md), [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md), [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md), [**textbookimprover-unpack-project**(1)](textbookimprover-unpack-project.1.md), [**textbookimprover-move-to-src**(1)](textbookimprover-move-to-src.1.md)

In the documentation: [First run](../docs/first-run.md), [Configuration](../docs/configuration.md), [The project's layout](../docs/layout.md), [Formats](../docs/formats.md).

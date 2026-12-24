---
title: TEXTBOOKIMPROVER-FETCH-PROJECT
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-fetch-project - fetch the files a project lacks and its settings say where to fetch

# SYNOPSIS

<!-- generated: synopsis -->
**bin/fetch-project.py** \[_options_\]
<!-- /generated -->

# DESCRIPTION

A run never fetches anything. `fetch-project.py` is the fetch step, run by name before a run: it fetches the files `project.fetch` covers, and a part's upstream repository where the part's `from` names it by address and commit.

It says first which hosts it will ask, for how much, and that each host sees this computer's address. It then fetches into a store kept by hash (`~/.cache/textbookimprover/fetched/`, or the folder `--store` names) and puts each file the project lacks at its path, never over a file the project has. Each file is accepted by a hash the project already holds: the one the manifest (`ti-archive.yaml`) gives it, an entry's own `sha256` or `digest`, or a repository's commit. An entry with nothing to check against is fetched once and put nowhere: the program writes `project-fetched.yaml` beside `project.yaml`, the settings with the hash added, for a person to read and put in place.

A part that is an OpenStax book's repository, fetched so or kept in the project, has the exercises the book keeps in OpenStax's exercise bank fetched too, with their pictures, from `https://exercises.openstax.org`: those the cache a run unpacks from lacks, found by putting the book together without the network. How many is known once the repository is there, and said before they are asked for. An exercise already in the cache is not asked for again; `util/fetch-exercises.py --update-exercises` does that. This needs lxml.

The download uses `https:` alone (but for a picture an exercise names at an `http:` address), refuses a private address, and runs under limits in a sandbox. A repository is fetched with Git, which has to be installed.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **-d** _DIR_, **--dir** _DIR_

  The project's folder (.).

- **--list**

  Say what would be fetched, and fetch nothing.

- **--store** _FOLDER_

  Where fetched files are kept by hash (\~/.cache/textbookimprover/fetched).

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--insecure-urls**

  Take http: addresses and certificates that aren't valid; each file is still checked.

- **--no-sandbox**

  Fetch where neither bubblewrap nor Landlock can keep the download from the rest of the computer.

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

0 when every file is there; 1 when a fetch failed, an exercise could not be had or a book not put together to find its exercises, a proposal was written, or a link stands where the project keeps a folder of its own; 2 when the settings, the project's folder, or the command line cannot be used.

# FILES

- `~/.cache/textbookimprover/fetched/`

  The store of fetched files, kept by hash.

- `~/.cache/textbookimprover/cnx-exercises/`

  The cache of OpenStax's exercises, which `--store` does not move.

- `output/work/fetched/`_part_`/`

  A part's upstream repository at the commit its `from` names.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Say what would be fetched, and fetch nothing:

```sh
python3 $T/bin/fetch-project.py -d ~/books/econ --list
```

Fetch it:

```sh
python3 $T/bin/fetch-project.py -d ~/books/econ
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md), [**textbookimprover-unpack-project**(1)](textbookimprover-unpack-project.1.md), [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md), [**textbookimprover-fetch-exercises**(1)](textbookimprover-fetch-exercises.1.md)

In the documentation: [Project archives](../docs/archives.md), [Configuration](../docs/configuration.md), [A CNXML book as the source](../docs/cnx-input.md).

---
title: TEXTBOOKIMPROVER-COMPARE-PROJECTS
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-compare-projects - report what differs between two versions of a project, or merge them

# SYNOPSIS

<!-- generated: synopsis -->
**bin/compare-projects.py** \[_options_\] _FIRST_ _SECOND_
<!-- /generated -->

# DESCRIPTION

`compare-projects.py` compares two project archives (`.tiproj`), an archive and a project's folder, or two folders. It says which release each names and how the two are related by their manifests' lineage; then each file added, removed, or changed among the inputs, the files parts, and an archive's outputs; and, inside a changed file, what changed: a sidecar's rows, each known by its key, a settings file's keys, or how many lines of other text. A folder is compared as packing would read it, so only what TextbookImprover reads of it counts. Python and PyYAML are all it needs.

`--merge` writes the two merged into a new folder (`-o`, which must not exist or must be empty). The first, _OURS_, is kept where the two conflict, and the second, _THEIRS_, is merged into it: three ways against `--base`, the release both came from, or two ways without it. Nothing given is changed. A conflict's copies are written to the new folder's `merge/`, and every conflict is listed in `merge/conflicts.csv`.

# OPTIONS

<!-- generated: options -->
- _FIRST_

  A project archive (.tiproj), a bag's folder, or a project's folder.

- _SECOND_

  The same, to compare with the first.

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--report** _FILE_

  Write every difference to this CSV.

- **--diff** _PATH_

  Show the lines that differ in this text file, by its path from the project's folder (repeatable).

- **--merge**

  Merge the second (THEIRS) into the first (OURS), written to -o.

- **--base** _PATH_

  With --merge: the release both came from, an archive or a folder.

- **-o** _FOLDER_, **--output** _FOLDER_

  With --merge: the new folder to write the merged project into, which mustn't hold anything.

- **--paranoid**

  Trust the book as little as this program can: --trust-latex no, --active-content refuse, the sandbox on, no .latexmkrc, no picture by URL, and https: alone, for each of those it has; an option given wins, one looser said. It grows as protections are added, so a book it took may be refused after an upgrade.

- **--dont-blame-ti**

  Trust the book wholly: --trust-latex yes, --trust-latexmkrc, --active-content allow, --no-sandbox, --allow-remote-pictures, and --insecure-urls, for each of those it has, said at the start; an option given wins. For a book you trust, on a machine you don't mind.

- **--trust-latex** _LEVEL_

  With --merge: how far what THEIRS brings is trusted, as import-pages.py's option: onlysafe (the default) takes formulas held to what math uses and raw LaTeX the layout list takes, onlymath (or no) formulas alone, yes everything; below yes, a file LaTeX reads by its name and a setting naming the book's own LaTeX are refused, and what's refused stops the merge, nothing written.

- **--active-content** _HOW_

  With --merge: refuse what THEIRS brings that can run in a reader's browser or a document's reader, as import-pages.py does, stopping the merge with nothing written; or allow it (the default), each named.

- **--no-sandbox**

  With --merge: read the pages and files THEIRS brings where neither bubblewrap nor Landlock can keep Pandoc and the check apart from the rest of the computer.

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

0 when nothing differs, or a merge has no conflict; 1 when something differs, or a merge has a conflict; 2 when a side cannot be compared or merged: it is not there, it is not a valid project archive, its settings cannot be read, both sides are one path, or `-o` names a folder that is not empty.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Compare two releases:

```sh
python3 $T/bin/compare-projects.py econ-1.2.tiproj econ-1.3.tiproj
```

Write every difference to a CSV file:

```sh
python3 $T/bin/compare-projects.py --report changes.csv econ-1.2.tiproj econ-1.3.tiproj
```

Merge a release into a working project, three ways:

```sh
python3 $T/bin/compare-projects.py --merge ~/books/econ econ-1.3.tiproj --base econ-1.2.tiproj -o econ-merged
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-pack-project**(1)](textbookimprover-pack-project.1.md), [**textbookimprover-unpack-project**(1)](textbookimprover-unpack-project.1.md), [**textbookimprover-import-pages**(1)](textbookimprover-import-pages.1.md)

In the documentation: [Project archives](../docs/archives.md), [Revising and adapting a book](../docs/adapting.md).

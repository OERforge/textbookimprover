---
title: TEXTBOOKIMPROVER-MAN-PAGES
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-man-pages - keep these manual pages' sources current, and build the pages

# SYNOPSIS

<!-- generated: synopsis -->
**util/man-pages.py** \[**--check**\] \[**--build** _DIR_\] \[**--docs-url** _URL_\]
<!-- /generated -->

# DESCRIPTION

Each program in `bin/` and `util/`, and `tests/run-all.sh`, has a manual page whose source is a Markdown file in `man/`, with `man/textbookimprover.7.md` as the overview. The sources are read as they are on GitHub. The pages **man**(1) reads are built from them with Pandoc, and are not kept in the repository.

With no option, `man-pages.py` rewrites the parts of the sources that are generated: each page's SYNOPSIS and the list under OPTIONS, from the argument parser the program itself builds, and the overview's list of pages, from each page's NAME. Each generated part stands between the comments `<!-- generated: `_part_` -->` and `<!-- /generated -->`; everything outside them is written by hand and is not changed. A program with no page is given one, started from its parser's description, to be finished by hand.

`--check` writes nothing and reports each source that is stale or missing; `tests/run-all.sh` runs it. Under `--check`, a program that stops before it builds its parser, as one does where a library it needs is not installed, has its page skipped, and a line says so; a run that writes stops there. `--build` writes the built pages into `man1/` and `man7/` under the folder given. It needs Pandoc.

To read a program's parser, `man-pages.py` starts the program in a process of its own, with the parsing replaced, so that nothing after the parser is built runs. A program that reads its arguments without `argparse` has a page written wholly by hand.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--check**

  Write nothing: say which sources are stale or missing, and exit 1 if any is.

- **--build** _DIR_

  Build the pages with Pandoc into DIR/man1 and DIR/man7 (\~/.local/share/man is where man looks for a person's own), from the sources as they'd be if current; nothing in man/ is written.

- **--docs-url** _URL_

  With --build, where a built page's links to the repository's files point: URL and the file's path in the repository (default: https://github.com/OERforge/textbookimprover/blob/main/); a file: address of a clone makes them local.
<!-- /generated -->

# EXIT STATUS

0; 1 where `--check` finds a source stale or missing, or a source lacks a part that cannot be generated.

# FILES

- `man/*.md`

  The sources.

- _DIR_`/man1/`, _DIR_`/man7/`

  The built pages.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Rewrite what is generated, after changing a program's options:

```sh
python3 $T/util/man-pages.py
```

Build the pages where **man**(1) looks for a person's own, and read one:

```sh
python3 $T/util/man-pages.py --build ~/.local/share/man
man textbookimprover-convert
```

Build them with links to a clone's own files:

```sh
python3 $T/util/man-pages.py --build ~/.local/share/man --docs-url file://$T/
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-settings-reference**(1)](textbookimprover-settings-reference.1.md), [**textbookimprover-run-all**(1)](textbookimprover-run-all.1.md)

In the documentation: [Utilities](../docs/utilities.md), [How the sources are written](README.md).

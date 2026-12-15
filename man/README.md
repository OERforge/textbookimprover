# Manual pages

This folder holds the sources of TextbookImprover's manual pages: one Markdown file for each program in `bin/` and `util/`, one for `tests/run-all.sh`, and an overview, [`textbookimprover.7.md`](textbookimprover.7.md), which lists them all. GitHub shows each source as a page. The pages `man` reads are built from the sources and aren't kept in the repository.

## Reading the pages with `man`

Building needs Pandoc, as a conversion does. In these commands, `$T` is the folder TextbookImprover is in.

```sh
python3 $T/util/man-pages.py --build ~/.local/share/man
man textbookimprover
man textbookimprover-convert
```

`--build` writes `man1/` and `man7/` under the folder it's given. `~/.local/share/man` is where `man` looks for a person's own pages on Debian and Ubuntu when `~/.local/bin` is on the path; for another folder, `man -M FOLDER textbookimprover` reads from it. A link in a source to a file in the repository becomes, in the built page, a link to that file on GitHub; `--docs-url file://$T/` makes it a link to the file in the clone.

## How a source is written

A page's file is `textbookimprover-<program>.1.md`, where `<program>` is the program's file name without its extension: `bin/convert.py` has `textbookimprover-convert.1.md`. A source follows a manual page's form:

- It opens with a YAML block that gives the page's `title` (the page's name in capitals), its `section`, and its `header`.
- Its sections are level-1 headings in capitals, in a manual page's usual order: `NAME`, `SYNOPSIS`, `DESCRIPTION`, `OPTIONS`, then `EXIT STATUS`, `ENVIRONMENT`, `FILES`, and `EXAMPLES` where the page has them, and `SEE ALSO`.
- The paragraph under `NAME` is the page's name, a hyphen, and one line that says what the program does.
- What's typed as it stands is bold (`**--zip**`) or code, and what stands for a value is italic (`_DIR_`).
- A list of terms, such as options, is a bulleted list in which each item is the term on its first line and its description in the paragraphs under it. The built page has it as a manual page's list of terms.
- A reference to another page links to its source: `[**textbookimprover-convert**(1)](textbookimprover-convert.1.md)`. The built page has the name alone.

Write in the documentation's style (US spelling, the Oxford comma, one paragraph on each line), and say precisely what is read and written.

## What's generated

Two parts of a program's page are written by `util/man-pages.py` from the argument parser the program itself builds: the line under `SYNOPSIS`, and the list under `OPTIONS`. In the overview, the list of pages is written from each page's `NAME`. Each generated part stands between two comments:

```
<!-- generated: options -->
...
<!-- /generated -->
```

Don't edit between them: change the option's `help` in the program, then run

```sh
python3 $T/util/man-pages.py
```

which rewrites the generated parts and leaves the rest of each source as it is. `python3 $T/util/man-pages.py --check` says which sources are stale and changes nothing; `tests/run-all.sh` runs it, so a program whose options changed without its page fails the suites.

A new program in `bin/` or `util/` is given a page the next time `man-pages.py` runs, with its `NAME` and `DESCRIPTION` started from the parser's description. Finish both by hand, and add the page to the `SEE ALSO` of the pages it belongs with. Every argument and option needs a `help` in the program, since its entry is written from that. A program that reads its arguments without `argparse` has its `SYNOPSIS` and `OPTIONS` written by hand.

[**textbookimprover-man-pages**(1)](textbookimprover-man-pages.1.md) describes the generator.

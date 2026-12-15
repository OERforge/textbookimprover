---
title: TEXTBOOKIMPROVER-RUN-ALL
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-run-all - run every test suite

# SYNOPSIS

**tests/run-all.sh** \[**-j** _N_\] \[**-v** | **--verbose**\]

# DESCRIPTION

`run-all.sh` runs every suite in `tests/` and ends with one summary. Each suite runs even if another failed. Under each suite's heading it prints a letter for each check as the check ends (`P` passed, `S` skipped, `F` failed), then the lines of any check that failed and a count in one form for every suite, such as `60 passed, 0 failed, 0 skipped`. The run ends with the failed and the skipped checks listed, and with `All suites passed.` where none failed.

The suites that need no Pandoc run first: the check that every Python file parses on Python 3.9, the checks that the settings pages and these manual pages' sources are current ([**textbookimprover-settings-reference**(1)](textbookimprover-settings-reference.1.md) and [**textbookimprover-man-pages**(1)](textbookimprover-man-pages.1.md), each with `--check`), and the spelling, configuration, unit, census, check, headers, unpack, slides, site, CNX, and MathJax suites. With Pandoc 3.9 or later on the path, the filter, split, archive, audit, convert, EPUB, LaTeX, decks, and PDF suites follow; without it they are reported as skipped. A check that needs a tool or a library that is not installed (a TeX with the packages a book loads, Playwright, a validator) is skipped and listed, not failed.

A script started as `sh tests/run-all.sh` starts itself again under **bash**(1).

## How the suites are started

Each suite is a program of its own, `tests/run-`_name_`-tests.py`, and can be run by itself. `run-all.sh` passes options to the suites as follows.

- `-j` _N_

  _N_ is how many things run at once in the whole run, not in each suite. Five suites take `-j` themselves and run their cases, or build their books, side by side: `run-convert-tests.py`, `run-epub-tests.py`, `run-latex-tests.py`, `run-decks-tests.py`, and `run-pdf-tests.py`. `run-all.sh` starts each of them with `-j` _N_ and gives them all one count of workers to share, through the environment variable `OER_TEST_SLOTS`: a case or a build holds one worker while it runs. The other suites do one thing at a time, are started with no option, and run in turn as one of the _N_ workers. With `-j 1`, every suite runs in turn and prints as it goes.

- `--verbose`

  It is not passed to a suite: no suite takes it. Each suite always prints a line for each check; without `--verbose`, `run-all.sh` passes those lines through `tests/progress.py`, which prints the letters and keeps the lines of the checks that failed.

- No other option is passed.

  A suite's own options are given by running the suite itself: `--case` _LABEL_ (the convert, LaTeX, and decks suites) runs only the named cases, and `--keep` (the EPUB, LaTeX, and PDF suites) leaves the built output in place. `python3 tests/run-convert-tests.py --help` prints a suite's options. `python3 tests/run-unit-tests.py | python3 tests/progress.py` shows one suite as `run-all.sh` shows it.

`run-all.sh` also sets the suites' environment: it unsets `PANDOC_DATA_DIRS`, and sets `TEXTBOOKIMPROVER_ISBN_RANGES` to the suites' own range message, whose ranges are invented, so that no run fetches the real one.

# OPTIONS

- **-j** _N_, **--jobs** _N_, **--jobs=**_N_

  Run _N_ things at once, 1 or more. The default is half the processors.

- **-v**, **--verbose**

  Print a line for every check, where there is otherwise a letter.

- **-h**, **--help**

  Print a summary of the options, and stop.

# EXIT STATUS

0 when every suite passed; 1 when a suite failed; 2 for an option that cannot be used.

# ENVIRONMENT

- `PATH`

  With `tests/pandoc39` first, the suites run through a stand-in that behaves as Pandoc 3.9 does, and `run-all.sh` says so.

- `PANDOC39_REAL`

  The Pandoc the stand-in runs. `run-all.sh` sets it to the first Pandoc on the path that is not the stand-in, unless it is set.

- `OER_TEST_SLOTS`

  Set by `run-all.sh` for the suites it starts: the folder through which they share one count of workers.

- `EPUBCHECK_JAR`, `VNU_JAR`, `VERAPDF`, `VERAPDF_WCAG`

  Where the suites' checks find the validators, as [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md) finds them.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Run every suite, on half the processors:

```sh
bash $T/tests/run-all.sh
```

Run them four things at a time, a line for each check:

```sh
bash $T/tests/run-all.sh -j 4 --verbose
```

Run them as Pandoc 3.9 would behave, through the stand-in `tests/pandoc39/pandoc`:

```sh
PATH="$T/tests/pandoc39:$PATH" bash $T/tests/run-all.sh
```

Run one case of one suite, by itself:

```sh
python3 $T/tests/run-convert-tests.py --case "a docx target"
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-man-pages**(1)](textbookimprover-man-pages.1.md), [**textbookimprover-settings-reference**(1)](textbookimprover-settings-reference.1.md), [**textbookimprover-check-output**(1)](textbookimprover-check-output.1.md)

In the documentation: [Testing](../docs/testing.md), [Installation](../docs/installation.md).

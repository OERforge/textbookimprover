---
title: TEXTBOOKIMPROVER-FETCH-EXERCISES
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-fetch-exercises - fetch exercises from OpenStax's exercise bank into unpack-cnx.py's cache

# SYNOPSIS

<!-- generated: synopsis -->
**util/fetch-exercises.py** \[**--book** _BOOK_\] \[**--list** _FILE_\] \[**--write-list** _FILE_\] \[**--missing**\] \[**--exercises-cache** _DIR_\] \[**--update-exercises**\] \[**--zip** _FOLDER_\] \[**--zip-size** _MB_\] \[_REPOSITORY_...\]
<!-- /generated -->

# DESCRIPTION

`fetch-exercises.py` fetches the exercises OpenStax's books keep in its exercise bank, and the pictures they show, into the cache [**textbookimprover-unpack-cnx**(1)](textbookimprover-unpack-cnx.1.md) reads. It is for several books at once, or for a machine that has the network and not the books' repositories; [**textbookimprover-fetch-project**(1)](textbookimprover-fetch-project.1.md) fetches a project's own book's.

Given repositories, it assembles each of their books as `unpack-cnx.py` does, to learn which exercises the book embeds, and fetches them from `https://exercises.openstax.org`. `--write-list` writes those exercises to a list and stops, with no use of the network; `--list` reads such a list in place of the repositories. An exercise already in the cache is not asked for again, unless `--update-exercises` is given, and `--write-list` with `--missing` lists only what the cache lacks. `--zip` writes the cache's files for these exercises into zip files, to carry to a machine without the network, and fetches nothing.

What could not be fetched is written to `fetch-failures.tsv` in the current folder, and asked for again on the next run. It needs lxml.

# OPTIONS

<!-- generated: options -->
- \[_REPOSITORY_...\]

  OpenStax osbooks-\* repositories (git clones).

- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--book** _BOOK_

  Only this book, by its slug; may be given again.

- **--list** _FILE_

  Read the exercises from a list --write-list wrote, in place of repositories.

- **--write-list** _FILE_

  Write the repositories' exercises to a list and stop.

- **--missing**

  With --write-list, list only the exercises the cache hasn't, or hasn't a picture of.

- **--exercises-cache** _DIR_, **--cache** _DIR_

  The cache's folder (default: unpack-cnx.py's).

- **--update-exercises**

  Ask the bank again for each exercise the cache has, and write a newer version over the cache's copy.

- **--zip** _FOLDER_

  Write the cache's files for these exercises into zip files here, and fetch nothing.

- **--zip-size** _MB_

  The most each zip file holds before the next begins (default: 450).
<!-- /generated -->

# EXIT STATUS

1 when an exercise could not be fetched or a book could not be assembled.

# FILES

- `~/.cache/textbookimprover/cnx-exercises`

  The cache, unless `--exercises-cache` names another.

- `fetch-failures.tsv`

  What could not be fetched, in the current folder.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Fetch two repositories' exercises:

```sh
python3 $T/util/fetch-exercises.py osbooks-principles-marketing osbooks-contemporary-mathematics
```

Write a list on a machine with the repositories:

```sh
python3 $T/util/fetch-exercises.py --write-list exercises.tsv osbooks-*
```

Fetch from the list on a machine with the network:

```sh
python3 $T/util/fetch-exercises.py --list exercises.tsv
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-unpack-cnx**(1)](textbookimprover-unpack-cnx.1.md)

In the documentation: [Utilities](../docs/utilities.md), [A CNXML book as the source](../docs/cnx-input.md).

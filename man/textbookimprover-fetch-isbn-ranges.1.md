---
title: TEXTBOOKIMPROVER-FETCH-ISBN-RANGES
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-fetch-isbn-ranges - fetch the International ISBN Agency's range message into the cache

# SYNOPSIS

<!-- generated: synopsis -->
**util/fetch-isbn-ranges.py** \[**--output** _FILE_\]
<!-- /generated -->

# DESCRIPTION

The International ISBN Agency's range message says where an ISBN's hyphens go. `convert.py` checks a setting that writes an ISBN with hyphens against it, and fetches the message itself where the cache has none. `fetch-isbn-ranges.py` fetches it beforehand: on a machine with the network, for one without, or to have the newest.

What is in the cache is replaced only by a file that reads as a range message, and the program says the message's date. The message is not kept with TextbookImprover, since it is not TextbookImprover's to republish.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--output** _FILE_

  Where to keep it (default: /root/.cache/textbookimprover/isbn/RangeMessage.xml).
<!-- /generated -->

# ENVIRONMENT

- `TEXTBOOKIMPROVER_ISBN_RANGES`

  The path of a copy of the message for a run to read in place of the cache's.

- `XDG_CACHE_HOME`

  Where the cache is kept, in place of `~/.cache`.

# FILES

- `~/.cache/textbookimprover/isbn/RangeMessage.xml`

  The cached message.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Fetch the message into the cache:

```sh
python3 $T/util/fetch-isbn-ranges.py
```

Fetch it into a file to carry to another machine:

```sh
python3 $T/util/fetch-isbn-ranges.py --output RangeMessage.xml
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-convert**(1)](textbookimprover-convert.1.md)

In the documentation: [Utilities](../docs/utilities.md), [Configuration](../docs/configuration.md).

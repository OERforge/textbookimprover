---
title: TEXTBOOKIMPROVER-SETTINGS-REFERENCE
section: 1
header: TextbookImprover
---

# NAME

textbookimprover-settings-reference - write the settings reference pages from the schemas

# SYNOPSIS

<!-- generated: synopsis -->
**util/settings-reference.py** \[**--check**\]
<!-- /generated -->

# DESCRIPTION

The three schemas (`lib/schema-project.yaml`, `bin/schema-conversion.yaml`, and `bin/schema-packaging.yaml`) hold a description of every setting, and they are what the tools read. `settings-reference.py` writes a Markdown page from each (`docs/project-settings.md`, `docs/conversion-settings.md`, and `docs/packaging-settings.md`): a heading for each group, and an entry for each setting with its type, default, and description.

Run it after changing a schema. `--check` writes nothing and says whether the pages are current; `tests/run-all.sh` runs it.

# OPTIONS

<!-- generated: options -->
- **-h**, **--help**

  Print the program's own summary of its arguments and options, and stop.

- **--check**

  Exit 1 if any page differs from the schema.
<!-- /generated -->

# EXIT STATUS

With `--check`, 1 if a page differs from its schema.

# EXAMPLES

In these commands, `$T` is the folder TextbookImprover is in.

Rewrite the three pages:

```sh
python3 $T/util/settings-reference.py
```

# SEE ALSO

[**textbookimprover**(7)](textbookimprover.7.md), [**textbookimprover-man-pages**(1)](textbookimprover-man-pages.1.md), [**textbookimprover-read-conversion-config**(1)](textbookimprover-read-conversion-config.1.md), [**textbookimprover-run-all**(1)](textbookimprover-run-all.1.md)

In the documentation: [Utilities](../docs/utilities.md).

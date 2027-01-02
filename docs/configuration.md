# Configuration

Three files in the project's root folder control how TextbookImprover converts a book. This page explains what goes in each file, how to declare the outputs that you want, and which value TextbookImprover uses when a setting appears in more than one place.

- [The three settings files](#the-three-settings-files)
- [Where to find a setting](#where-to-find-a-setting)
- [Samples](#samples)
- [Targets](#targets)
- [Which value is used](#which-value-is-used)
- [Values that need quotation marks](#values-that-need-quotation-marks)
- [Name the book in another file](#name-the-book-in-another-file)
- [Files shared by many pages](#files-shared-by-many-pages)
- [Errors in a settings file](#errors-in-a-settings-file)
- [Projects from older versions](#projects-from-older-versions)

[Terms these pages use](glossary.md) explains words such as target, part, and run.

## The three settings files

| File | What it controls |
|---|---|
| `project.yaml` | The book itself: its title, authors, license, language, and table of contents |
| `conversion.yaml` | The outputs that `convert.py` makes from the sources, such as web pages, an EPUB, or a PDF |
| `packaging.yaml` | The course cartridges that `build-cartridge.py` makes from the web pages |

You need only `project.yaml` to start. Without the other two, TextbookImprover makes web pages and prepares a course cartridge from them, with the default settings. To get the cartridge as one file that you can upload, add `--zip` ([Building the cartridge](packaging.md)).

A small project might have these two files:

```yaml
# project.yaml
project:
  identifier: org.example.statistics
  title: Statistics by Example
  authors: [Alex M. Author]
  license: CC-BY-4.0
```

```yaml
# conversion.yaml
targets:
  html:
    format: html
  epub:
    format: epub3
```

Each setting belongs in one file. If you put one in the wrong file, the run stops before it converts anything and prints where the setting belongs.

## Where to find a setting

These pages explain the settings by topic:

| Topic | Page |
|---|---|
| Title, people, ISBNs, license, and credits | [Describe the book](describing-the-book.md) |
| Table of contents, numbering, generated pages, and editions | [Contents and editions](contents.md) |
| Header, footer, cover, fonts, page size, templates, and headings | [How the book looks](appearance.md) |
| Image size, spacers, and the length of alt text | [Images](images.md) |
| Math | [Math repairs](math.md) |
| Private information in images and documents | [Private information in files](file-metadata.md) |
| Cutting long files into pages, and footnotes | [Splitting pages](splitting.md) |
| Slides | [Slides](slides.md) |

These pages list every setting, with its default: [project settings](project-settings.md), [conversion settings](conversion-settings.md), and [packaging settings](packaging-settings.md).

## Samples

TextbookImprover can write a sample of each settings file. A sample contains every setting, with an explanation and the value that you've already set, or else the default. To use a sample, edit it and move it into the project's root folder under the name in the last column.

In these commands, `$T` is TextbookImprover's folder. Run them in the project's root folder:

| Sample | How to get it | Use it as |
|---|---|---|
| `project-sample.yaml` | Convert the book when it has no `project.yaml`, or run `python3 $T/bin/build-cartridge.py -d . --init` | `project.yaml` |
| `conversion-sample.yaml` | `python3 $T/bin/read-conversion-config.py -d . --init` | `conversion.yaml` |
| `packaging-sample.yaml` | `python3 $T/bin/build-cartridge.py -d . --init` | `packaging.yaml` |

TextbookImprover writes the samples in `output/reports/book/`. It never reads settings from that folder.

A run also writes `project-sample.yaml` when it works out the order of the pages itself, so that you can check the order and copy it ([Start from TextbookImprover's guess](contents.md#start-from-textbookimprovers-guess)).

**To see every setting filled in**, read [`samples/project.yaml`](samples/project.yaml) and [`samples/conversion.yaml`](samples/conversion.yaml), which describe a book that doesn't exist. Copy only the lines that you need from them. A run would stop on some of the others, such as the names of files that your project doesn't have.

## Targets

A target is one output. List the targets that you want in `conversion.yaml`, each under a name that you choose:

```yaml
defaults:
  numbering: "on"

targets:
  html:
    format: html
  print:
    format: html
    footer: "Printed edition."
    numbering: "off"
  epub:
    format: epub3
```

- **`format`** is the kind of output: for example, `html`, `epub3`, `pdf`, `docx`, `markdown`, or `latex`. [Formats](formats.md) explains each one.
- **`defaults:`** holds settings for every target.
- **Settings inside a target** apply to that target only. Here, `print` has its own footer and no numbers.

You can have several targets of the same format, such as two sets of web pages with different footers. If you list no targets, TextbookImprover makes one named `html`. For a folder of PowerPoint decks, it makes one named `remediated`, which holds a corrected copy of each deck ([Slides](slides.md)).

`packaging.yaml` works in the same way: `defaults:`, and then `targets:` with the cartridges that you want ([Building the cartridge](packaging.md)).

### Where the output goes

TextbookImprover writes each target in `output/`, in a folder with the target's name: `output/html/`, `output/print/`, and `output/epub/` in the example above. To use another folder name, set `output_dir`. Two targets can't use the same one. [A project's folders](layout.md) explains the other folders.

To pack a target's folder into one file, set `archive: zip` or `archive: tar.gz` in the target. The file goes next to the folder, such as `output/html.zip`.

A course cartridge is made from the web pages of one target. If a package's `includes` setting doesn't name a target, TextbookImprover uses the first `html` target.

### Settings that can't go everywhere

- **Only in a target:** `format`, `output_dir`, and other settings that have to be different for each one.
- **Only under `defaults:`:** settings for reading the sources, such as the `word:` and `latex:` blocks, because TextbookImprover reads the sources once for all targets.

The run stops if one of these is in the wrong place. [Conversion settings](conversion-settings.md) shows where each setting can go.

### Names that you can use

Names become folders and files, so TextbookImprover limits them:

- **Targets, packages, parts, and `output_dir`:** 64 characters at most, beginning with a lowercase letter, and then only lowercase letters, digits, `-`, and `_`. It's never `reports`, `work`, or `packages`, which TextbookImprover uses itself, or a name that Windows reserves, such as `con`.
- **`filename` and the book's `identifier`:** letters, digits, `.`, `-`, and `_`, beginning with a letter or digit, without two periods in a row.

If a name isn't allowed, the run stops and prints the reason.

## Which value is used

If a setting appears in more than one place, TextbookImprover uses the last of these that sets it:

1. the setting's own default;
2. the `project:` block;
3. the `defaults:` block; and
4. the target.

Three rules cover the details:

- **Blocks of settings are combined.** If `defaults:` sets one value under `images:` and a target sets another, the target has both.
- **Lists are replaced.** A target's list doesn't add to the list in `defaults:`.
- **`null` resets a setting** to its own default. Leaving a setting out keeps the value from `defaults:`.

## Values that need quotation marks

YAML, the format of these files, reads some unquoted words and numbers as something else:

| If you type | YAML reads | Type this instead |
|---|---|---|
| `version: 1.10` | The number 1.1 | `version: "1.10"` |
| `language: no` (Norwegian) | The value false | `language: "no"` |
| `id: 45.0600` | The number 45.06 | `id: "45.0600"` |
| `title: Supply: A First Look` | An error | `title: "Supply: A First Look"` |

The run stops if it finds one of these, except in two places where the meaning is clear:

- settings whose choices include `on` and `off`, such as `menu: on`; and
- titles and page names in `contents` and `licenses`, such as `title: 1.10`. A title with a colon and a space still needs quotation marks.

## Name the book in another file

You can describe the book in a `project:` block in `conversion.yaml` or `packaging.yaml` instead of in `project.yaml`. Only the program that uses that file can read the block:

| Where the `project:` block is | What TextbookImprover can make |
|---|---|
| Only in `conversion.yaml` | Every target, but no cartridge |
| Only in `packaging.yaml` | Web pages and a cartridge, but no EPUB, PDF, or LaTeX files |
| In both | Everything |

Use `project.yaml` unless you have a reason not to. If two files give different values for the same setting, the run stops and prints the names of both files.

## Files shared by many pages

If many pages in a course cartridge use the same file, such as a banner or a stylesheet, list it once in `packaging.yaml`:

```yaml
defaults:
  common_files:
    - shared/banner.png
    - shared/course.css
```

Give each path from the folder that holds the web pages, `output/html/`. The file must be in that folder.

List a picture that your header or footer uses here too. You don't need to list other files, because TextbookImprover finds the files that each page uses.

Learning management systems differ in how well they support shared files, so test a small cartridge first. Without `common_files`, TextbookImprover lists the files separately for each page.

## Errors in a settings file

The run checks the settings files before it converts anything, and stops if it finds a mistake. The message gives the setting and, if it can, the line.

- **A setting that doesn't exist** is usually a spelling mistake, and the message suggests the closest name. If the file was written for a newer version of TextbookImprover, `--allow-unknown-keys` makes the run print these settings and ignore them.
- **A file that isn't in UTF-8**, or that contains characters that aren't allowed in text, has to be saved again in UTF-8.
- **A file with too many levels** of lists and blocks inside each other (64) is refused. So is a file whose YAML aliases (`*name`) stand for more than 100,000 values, or that contains itself. These limits protect a computer that converts files from people you don't know.

## Projects from older versions

- **A project with `imsmanifest.yaml`** is from version 0.1. `util/migrate-config.py` converts that file into the three files that this page describes ([Utilities](utilities.md)).
- **A book with its sources, settings, and outputs all in one folder** is from before version 0.12. `util/move-to-src.py` moves it into a project's folders ([Moving a book kept in one folder](layout.md#moving-a-book-kept-in-one-folder)).

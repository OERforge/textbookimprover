# Describe the book

The facts about a book—its title, authors, license, and so on—go in `project.yaml`, in the project's root folder. You enter each fact once, and TextbookImprover writes it in every output that has a place for it: the EPUB, the PDF, the course cartridge, the title page, and the project archive.

This page explains those settings. [Configuration](configuration.md) explains how `project.yaml` works with the other settings files. [Metadata](metadata.md#what-each-output-records) has a table of where each output records each fact. [Project settings](project-settings.md) lists every setting, and [a filled-in sample](samples/project.yaml) shows each one in use.

- [Title, identifier, and version](#title-identifier-and-version)
- [People and the publisher](#people-and-the-publisher)
- [Subtitle, DOI, ISBN, series, address, and keywords](#subtitle-doi-isbn-series-address-and-keywords)
- [Copyright, license, and publication date](#copyright-license-and-publication-date)
- [Pages with a different license](#pages-with-a-different-license)
- [A book adapted from another book](#a-book-adapted-from-another-book)
- [Funding, contact, coverage, and type of work](#funding-contact-coverage-and-type-of-work)
- [Level, subjects, and objectives](#level-subjects-and-objectives)

Every setting on this page goes under `project:`. If a value isn't valid, such as an ISBN with a wrong digit, the run stops before it converts anything and prints the setting's name.

## Title, identifier, and version

```yaml
project:
  identifier: org.example.statistics
  title: Statistics by Example
  version: "2.1"
```

### The title and the identifier are required

`title` and `identifier` are the only settings without a useful default. If you leave them out:

| What's missing | What happens |
|---|---|
| Both, in every settings file | Packaging stops and writes `project-sample.yaml`, a file to start from ([Samples](configuration.md#samples)). |
| Either one, in an existing `project.yaml` | The run prints a warning and uses the default: `book` for the identifier, or `Untitled` for the title. |
| The title, in a book with an EPUB, PDF, or LaTeX target | TextbookImprover looks for a title in the sources. It uses the title in an AsciiDoc or LaTeX book's main file, or the page's own title if the book has only one page. If it finds none, it doesn't build that target. It builds the others, and then the run ends with an error. |

Two kinds of PDF can have a title from somewhere else: a PDF whose [`pdf.metadata` file](appearance.md#the-pdfs-page) gives one, and a LaTeX book's PDF that is built from the book's own files (`pdf.from: book`).

### Choose the identifier carefully

The identifier names the book, in every version. Brightspace uses it to recognize a book that you import again: if the identifier is the same, Brightspace updates the course, and if it's different, Brightspace adds a second copy. So keep it the same for as long as it's the same book.

### Raise the version for each release

The version names one release of the book. If you correct the book, keep its identifier and raise its version. The version appears in the course cartridge and on the [colophon](contents.md#pages-that-textbookimprover-writes). Put it in quotation marks, because YAML reads `1.10` as the number 1.1 ([Values that need quotation marks](configuration.md#values-that-need-quotation-marks)).

If a project has a manifest (`ti-archive.yaml`), an identifier and version can't be used for two different sets of files. If you change the book without raising the version, the run stops. For someone else's book, give your version an identifier of your own. [Revising and adapting a book](adapting.md) explains both cases, and [The manifest](layout.md#the-manifest) explains the file.

## People and the publisher

```yaml
project:
  authors:
    - name: Alex M. Author
      given: Alex M.
      family: Author
      orcid: 0000-0002-1825-0097
      affiliation: {name: Example University, url: https://www.example.edu}
    - Robin Writer
  adapters: [Pat Adapter]
  editors: [Sam Editor]
  contributors:
    - {name: Ira Illustrator, role: illustrator}
    - {name: Example Statistics Society, url: https://society.example.org, role: sponsor}
  publisher: {name: Example University Press, ror: 02mhbdp94, url: https://press.example.edu}
```

There are four lists of people: `authors`, `adapters`, `editors`, and `contributors`, which is for everyone else. You can enter each person in either of two ways:

- **A name alone**, such as `Robin Writer`.
- **A name with details.** `name` is the name as readers should see it. The rest are optional:

| Detail | What it is |
|---|---|
| `given`, `family` | The parts of the name. An EPUB uses them to file the book under "Author, Alex M.". TextbookImprover doesn't work them out from `name`. |
| `orcid` | The person's [ORCID iD](https://orcid.org/), with or without `https://orcid.org/`. |
| `affiliation` | The person's institution: its name, or `name` with `ror`, `url`, or both. |
| `role` | For a contributor, and required there: a [MARC relator](https://www.loc.gov/marc/relators/relaterm.html), either the term (`illustrator`) or its code (`ill`). |

An organization, such as the publisher or a sponsor, is a name alone, or `name` with its [ROR ID](https://ror.org/) (`ror`), its web address (`url`), or both.

**Put a middle name or initial in both `name` and `given`.** If `given` is only `Alex`, the EPUB is filed under "Author, Alex".

**Write a person's name the same way everywhere.** TextbookImprover compares names to find out whether an adapted book and the original have the same copyright holder. It treats "Alex Author" and "Alex M. Author" as two people, unless both have the same ORCID iD.

TextbookImprover checks the form and the check digits of each ORCID iD and ROR ID, and that each address begins with `http://` or `https://`. It never opens the addresses.

## Subtitle, DOI, ISBN, series, address, and keywords

```yaml
project:
  subtitle: An Open Textbook
  doi: 10.5555/statistics-by-example
  isbn: {epub: 978-1-234-56789-7, paperback: 978-1-234-56791-0}
  series: {name: Example Open Textbooks, position: "3"}
  url: https://books.example.org/statistics/
  keywords: [statistics, data analysis, probability]
```

- **`doi`** can be the DOI alone, or its address at `https://doi.org/`.
- **`url`** is the book's web address. It must begin with `http://` or `https://`.
- **`isbn`** lists an ISBN for each format: `epub`, `pdf`, `paperback`, or `hardcover`. TextbookImprover doesn't make printed books, but shows their ISBNs on the colophon.

### How ISBNs are checked

TextbookImprover accepts an ISBN with 13 digits or 10, and checks its last digit, which is calculated from the others. It also makes these checks:

- **The same ISBN for two formats:** the run prints a warning, because each format should have its own. If an [edition](contents.md#editions) has one of the book's own ISBNs, the run stops.
- **Hyphens or spaces in the wrong places:** the run stops and prints where they belong. If you enter an ISBN without hyphens, the run prints the form with hyphens, so that you can copy it into `project.yaml`. Outputs show the ISBN as you entered it.

To check the hyphens, TextbookImprover needs a file of ranges from the International ISBN Agency, which doesn't allow others to distribute it. TextbookImprover downloads the file from [the agency's site](https://www.isbn-international.org/range_file_generation) the first time it's needed, and saves it in `~/.cache/textbookimprover/isbn/`. It downloads the file again only if the saved copy is more than a day old and doesn't cover one of your ISBNs. If it can't download the file, it prints a warning and skips this check.

- To download the file before you convert anything, run `util/fetch-isbn-ranges.py`.
- On a computer without internet access, set the environment variable `TEXTBOOKIMPROVER_ISBN_RANGES` to the path of a copy.
- To turn off the check, set that variable to `off`.

## Copyright, license, and publication date

```yaml
project:
  copyright: © 2026 Alex M. Author
  license: CC-BY-4.0
  published: 2026-08-17
```

### Copyright

You can enter the whole copyright line, as above, or its parts:

```yaml
project:
  copyright:
    holder: [Alex M. Author, Robin Writer]
    year: 2024-2026
    text: Some rights reserved.
```

TextbookImprover then writes "Copyright 2024–2026 Alex M. Author and Robin Writer. Some rights reserved." A holder can be one person or organization, or a list. Enter it in the same way as an author or a publisher. If you leave out `year`, TextbookImprover uses the year in `published`.

### License

Enter the license's [SPDX identifier](https://spdx.org/licenses/), if it has one. For Creative Commons licenses, this is the short name with a hyphen after CC: `CC-BY-4.0`, not `CC BY 4.0`. TextbookImprover then writes the license's full name and links to its deed (the page that summarizes it): "Creative Commons Attribution 4.0 International". The same is true of `CC0-1.0`.

For any other license, enter its name. TextbookImprover writes the name as you entered it, without a link.

If one part of the project has a different license from the rest, such as a test bank for instructors only, set `license` in that part's own settings ([Project settings](project-settings.md)).

### Publication date

`published` is the day this version of the book was released, as YYYY-MM-DD. It isn't the day that you build it.

If you leave it out, the outputs are dated by the day of the build. Once you've packed this version in a [project archive](archives.md), its manifest records that day, and later builds of the same version use it.

## Pages with a different license

Some pages may be adapted from someone else's work, or have a license of their own. Add an entry for each work in `project.licenses`:

```yaml
project:
  license: CC-BY-SA-4.0
  licenses:
    - pages: [ch03]
      title: Principles of Economics 3e
      author: OpenStax
      source: https://openstax.org/details/books/principles-economics-3e
      license: CC-BY-4.0
      changes: Shortened, with new examples.
    - pages: [ch07]
      statement: Figure 7.1 is used with its photographer's permission.
```

For the first entry, TextbookImprover adds this credit at the end of page `ch03`: "Adapted from *Principles of Economics 3e* by OpenStax, licensed under CC BY 4.0. Changes: Shortened, with new examples." The title links to the source, and the license links to its deed. These are the parts of a credit that Creative Commons licenses require.

| Setting | What it holds |
|---|---|
| `pages` | Required. The pages that use the work. |
| `title`, `author`, `source`, `license` | The work's title, its author or a list of authors, its web address, and its license. |
| `changes` | What you changed. |
| `statement` | Your own wording, which replaces the credit that TextbookImprover would write. Use this for a credit in another language, because TextbookImprover writes credits only in English. |
| `permission` | Your right to use the work in a way that its license doesn't allow, such as "Used with the publisher's permission." TextbookImprover adds this after the credit. |
| `each_page` | `true` puts the credit on every page that the entry lists. Otherwise, it's only on the last one. |

### Name the pages

A page's name is its file's name without the extension: `ch03` for `ch03.docx`. You can also use a pattern, such as `ch03-*`, with `*`, `?`, and `[...]`. If an entry matches no page, the run stops, so that you never publish a page without a credit that its license requires.

If two entries name the same page, the page has both licenses. An entry with a `statement` but no `license` doesn't change the page's license.

### What the outputs show

- **Web pages, EPUBs, and presentations:** each page has a machine-readable link to its own license.
- **The book's rights statement** begins with "Except where otherwise noted" if any page has a different license. The [verso or colophon](contents.md#pages-that-textbookimprover-writes) then lists those pages.
- **Course cartridges:** the format has no place for one page's license, so the license appears only in the page's text.
- **PowerPoint decks written in Markdown:** each deck gets its credits on a slide of their own at the end, headed "Credits", with or without `each_page`. To show the license on every slide, use `slides.license_footer` ([Decks written in Markdown](slides.md#decks-written-in-markdown)). A `source` target's copy of a deck doesn't get the slide.
- **Finished HTML pages** in the pass-through folder (`_pt/`) don't get the credit, because TextbookImprover copies them as they are. The run prints a message, so that you can add the credit yourself. TextbookImprover does add the link to the license, unless the page already has one or has no `<head>`.

### Pages cut from a longer file

If [`pages.split_level`](splitting.md) cuts `ch03` into several pages, `pages: [ch03]` applies to all of them.

To give one of those pages a different license, add another entry that names only that page, such as `ch03--intro`, and include a `license`. The entry for `ch03` then no longer applies to `ch03--intro`, and the run prints a message about it. If the page uses both works, name it in both entries. An entry without a `license` only adds its statement.

Two details to watch for:

- **Patterns:** `ch03*` matches `ch03` itself, so it applies to every page cut from it. `ch03-*` doesn't match `ch03`, so it leaves out the opening page, and any page that you renamed in `page-names.csv`. The run prints a warning for each page that it leaves out.
- **Targets that don't cut the file:** if one target cuts `ch03` and another has `split_level: 0`, an entry that names only `ch03--intro` matches nothing in the second target, and the run stops.

### Projects with more than one part

A part can have its own `licenses` list, which replaces the project's for that part. A part without one uses the project's list. An entry in that list can name a page of any part, and the run prints a message when it leaves an entry for another part.

The run stops if a name matches no page in any part. It also stops if the name matches a file in this part that isn't a page, such as `templates/reference.docx`. If two parts have files with the same name, give each part its own list. For a part with no such pages, `licenses: []` removes "Except where otherwise noted" from its rights statement.

## A book adapted from another book

If your book is adapted from another book, or based on one, add an entry for the original in `project.based_on`. If you start from a project archive or another TextbookImprover project, `convert.py --new-adapter` and `--new-author` write the entry for you ([A new version, or an adaptation](layout.md#a-new-version-or-an-adaptation)). Otherwise, write it yourself:

```yaml
project:
  adapters: [Pat Adapter]
  based_on:
    - title: A First Course in Statistics
      version: "3.0"
      authors: [Alex M. Author]
      publisher: Example University Press
      copyright: © 2022 Alex M. Author
      license: CC-BY-4.0
      doi: 10.5555/first-course
      changes: Chapters 1 and 2 rewritten around public data.
```

The verso, or the colophon if there's no verso, then shows: "Adapted from *A First Course in Statistics*, version 3.0, by Alex M. Author, published by Example University Press, © 2022 Alex M. Author, used under CC BY 4.0. Chapters 1 and 2 rewritten around public data." [Metadata](metadata.md#what-each-output-records) lists the other places where outputs credit the original.

Only `title` is required. Enter `authors`, `adapters`, `editors`, `publisher`, `copyright`, `license`, `doi`, and `url` in the same way as for your own book. You can also give:

| Setting | What it holds |
|---|---|
| `identifier`, `version` | The original's own identifier and version. |
| `changes` | What you changed, in a sentence or two. |
| `relation` | `adaptation`, the default, or `new-work` if your changes make it a new book. The credit then begins with "Based on". |
| `permission` | Your right to adapt the work or change its license, such as "Used with permission of OpenStax, granted 2026-11-30." |
| `based_on` | The book that the original was itself adapted from. You can go back as many as eight books. |
| `inputs` | The digest in the original's manifest. `convert.py` writes this. |

### Warnings about the original's license

The run prints a warning in two cases:

- The original has a ShareAlike license, and your book's license is different.
- The original has a NoDerivatives license, which doesn't allow you to share an adaptation.

It doesn't print these warnings if you give a `permission`, or if the two books have the same copyright holder. To compare the holders, TextbookImprover uses the names in `copyright`, or else the authors, or else the publisher. These warnings are only a reading of the licenses, not legal advice.

## Funding, contact, coverage, and type of work

Library catalogs and repositories often ask for these facts:

```yaml
project:
  funding:
    - Example Trust
    - funder: {name: Example Foundation, url: https://foundation.example.org}
      award: OER-2026-17
  contact: statistics@example.edu
  place: {city: Springfield, country: United States}
  coverage: {place: United States, time: 1990/2020}
  work_type: Book
  metadata_license: CC0-1.0
```

| Setting | What it holds |
|---|---|
| `funding` | Each funder: a name alone, or `funder` with an `award`. An award is its number or name, or a mapping with `number`, `title`, and `url`. |
| `contact` | Where readers can report a mistake: an email address or a web address. |
| `place` | The city and country of publication. |
| `coverage` | The place and the period that the book is about. Enter `time` in words (`1865 to 1900`), or as two dates with a slash: `1865/1900`, or `1929-10/1939-09-01`. |
| `work_type` | One of [DataCite's types](https://datacite-metadata-schema.readthedocs.io/en/4.7/appendices/appendix-1/resourceTypeGeneral/), such as `Book`, `Presentation`, or `Dataset`. The default depends on the kind of part: `Book` for a book, `Presentation` for slides, and `Dataset` for a folder of files. A part can have its own. |
| `metadata_license` | The license of the description itself, not of the book. The default is `CC0-1.0`. |

Each target in `conversion.yaml` can also have a `url`: the address where you publish that target's output.

Awards, `contact`, `place`, `metadata_license`, and a target's `url` are recorded in a [project archive](archives.md#what-the-crate-says), and not in the metadata of an EPUB, PDF, or cartridge. The [colophon](contents.md#pages-that-textbookimprover-writes) also shows the contact, the place, and the awards.

## Level, subjects, and objectives

`project.education` describes who the book is for and what it teaches. Catalogs and learning management systems can use it to help people find the book.

```yaml
project:
  education:
    level: Undergraduate, lower division
    context: higher education
    audience: learners
    subjects:
      - {name: "Statistics, General", id: "27.0501", scheme: CIP 2020}
      - {name: Data analysis, url: https://vocabulary.example.org/subjects/data-analysis}
    objectives: [Describe a set of data with graphs and summary statistics]
    prerequisites: [High school algebra]
    resource_type: textbook
    typical_age: 18-
    time_required: PT40H
```

| Setting | What it holds |
|---|---|
| `context` | One of `school`, `higher education`, `training`, or `other`. |
| `subjects` | Each subject: a name alone, or a name with its code (`id`) in a classification (`scheme`), its web address (`url`), or both. Put the code in quotation marks, because YAML reads `45.0600` as the number 45.06. |
| `typical_age` | `18-` for 18 and over, or `18-22` for a range. |
| `time_required` | An ISO 8601 duration: `PT40H` is 40 hours. |
| `level`, `audience`, `objectives`, `prerequisites`, `resource_type` | Your own words. `objectives` and `prerequisites` are lists. |

An EPUB records the subjects. A cartridge records the context, the level, the subjects, the objectives, and the prerequisites, and Brightspace's Learning Object Repository can use them for browsing. Only a [project archive](archives.md#what-the-crate-says) records the audience, the resource type, the typical age, and the time required.

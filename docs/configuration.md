# Configuration

How `packaging.yaml`, `conversion.yaml`, and `project.yaml` fit together, how a value is settled when several files could supply it, and the parts of the configuration that are structure rather than settings. The settings themselves are listed, one per line with its default and description, in three pages generated from the schemas: [project settings](project-settings.md), [conversion settings](conversion-settings.md), and [packaging settings](packaging-settings.md).

## Configuration

Three files, split by what a setting describes rather than by which script reads it. The work has two halves, and these pages call them that: conversion (`convert.py`, which turns the sources into pages, an EPUB, a PDF, and the other outputs) and packaging (`build-cartridge.py`, which turns the pages into a Common Cartridge for an LMS). Each has a file of its own, and one file describes the book for both. [Terms these pages use](glossary.md) explains the other words these pages rely on.

| File | Holds | Read by |
|---|---|---|
| `project.yaml` | Facts about the book: its language, identifier, title, and structure. | both |
| `conversion.yaml` | How the book is rendered into an output format. | conversion |
| `packaging.yaml` | How rendered files are assembled into an archive. | packaging |

Each file holds its own settings and no other's. `project.yaml` holds the one block, `project:`; what's built is declared in `conversion.yaml` and what's packaged in `packaging.yaml`, each under `defaults:` and `targets:` ([Targets](#targets)). A `targets:` or a `defaults:` in `project.yaml` stops a run before it builds anything, saying where to move it.

Every setting is declared in a schema — `lib/schema-project.yaml`, `bin/schema-conversion.yaml`, `bin/schema-packaging.yaml` — which gives its type, its default, and a sentence saying what it means. The schema is the only description: the readers, the validator, the generated sample files, and this document all derive from it, so there's no second list to drift out of step with the first.

### Samples

Each file has a sample written from its schema: every setting with its description, at the value the file gives it or else the default, so a sample moved over its file loses nothing set there. A sample is written among the part's reports, in `output/reports/book/`, where nothing reads a setting from, and the message that writes it gives the path to move it to. With `T` the directory the tools are in, run in the project's folder:

| Sample | Written by | Move it to |
|---|---|---|
| `project-sample.yaml` | a run, when nothing names the book; and `build-cartridge.py -d . --init`, when nothing names the book and no run has written one | `project.yaml` |
| `conversion-sample.yaml` | `python3 $T/bin/read-conversion-config.py -d . --init` | `conversion.yaml` |
| `packaging-sample.yaml` | `python3 $T/bin/build-cartridge.py -d . --init` | `packaging.yaml` |

`conversion-sample.yaml` has no `sidecars` or `reports` section, since a part's sidecars and reports each have one place ([A project's folders](layout.md)).

A sample has each setting at its default, so a setting that holds entries is empty in it: no author, no contents, no part. Two files show those settings filled in, for reading beside the reference pages: [`samples/project.yaml`](samples/project.yaml) and [`samples/conversion.yaml`](samples/conversion.yaml). Each has every setting of its file at a value made up for a book that doesn't exist, with an entry of each form a setting takes (an author as a name and as a mapping, a contents entry with a `role`, a `type`, and an `audience`, a part's `from` in its three forms, a target of each format), and a comment on each that names its choices. They aren't files to copy whole, since no book sets everything: `latex.main`, for one, names the master files of a LaTeX book, and a run stops at a name that isn't among the sources.

A run also writes `project-sample.yaml` for review when it worked out the contents itself: guessed from the file names, taken from a master file's order, read from an outline with `--toc`, or resolved from a page the split cut. For an order the packager works out, guessed or read with `--toc`, a book named in `packaging.yaml`'s own `project:` block gets `packaging-sample.yaml` instead, the contents in its block, since that's where the book is named. [Project settings](project-settings.md), [conversion settings](conversion-settings.md), and [packaging settings](packaging-settings.md) list the same settings.

### Where the book is named

`project.yaml` names the book for both halves: its identifier, title, language, and contents. `conversion.yaml` and `packaging.yaml` may each carry a `project:` block instead, read by that file's half alone, which is all a book that uses one half needs:

- A book named in `packaging.yaml`'s block alone gets its cartridge. An EPUB, a PDF, or a LaTeX target can't see that name, so it isn't written, and the run says to name the book in `project.yaml` or in `conversion.yaml`'s block too.
- A book named in `conversion.yaml`'s block alone gets its EPUB and its pages. With no `packaging.yaml` either, it isn't packaged, and the run says so and isn't an error, unless an option meant for the packager (`--zip`, `--toc`) asks for a package; with that, or with a `packaging.yaml` that doesn't name it, packaging stops, and its `project-sample.yaml` carries the block's values.
- A book named in both blocks gets everything, and the run notes that `project.yaml` would say it once.

However many files describe the book, they have to agree. A setting given two different values, in `project.yaml` and a block or in the two blocks, stops the run before anything is converted, naming both files; a setting given in one file and not another is just given.

### Required settings

Two have no useful default: `project.identifier` and `project.title`. With neither `project.yaml` nor a `project:` block in `packaging.yaml`, packaging writes `project-sample.yaml` and stops; a `project.yaml` that leaves either one at its default (`book`, `Untitled`) is warned about. A target that writes a book, an EPUB, a PDF, or a LaTeX master, needs the title too. With none configured, it takes the title a master file gives, an AsciiDoc master's `=` line or a LaTeX master's `\title` (not the first of several documents `latex.main` lists), or a book of one page takes that page's, and the run says so; a PDF whose `pdf.metadata` file has a title, and a LaTeX book's PDF from its own build (`pdf.from: book`), are titled as those say. With nothing to take it from, or with the title only in `packaging.yaml`, that target isn't written, the run says where the title goes, and it ends in an error once the other targets are written.

`identifier` is worth care. Brightspace matches on it when re-importing, so changing it duplicates a course rather than updating it. Keep it stable across rebuilds, and change it only when the book is genuinely a different book.

`version` names a release of the book, where the identifier names the book: a corrected book keeps its identifier and raises its version, so a re-import still updates the course in place. A cartridge records it in its description and in its wrapper module's name (`packaging.yaml`'s `module_title`), and the colophon shows it after the title. It was a package's setting in `packaging.yaml`, which a cartridge still takes where the project has none, with a warning to move it, and passes over, with a warning, where the project has one; with neither, the cartridge says 1.0, as it did.

Where the project has a manifest, `ti-archive.yaml`, each identifier and version names one set of inputs: a run whose inputs differ from those the manifest records, under its identifier and version, stops, and raising the version (or, for someone else's book, giving it an identifier of your own) is the way on. [The manifest](layout.md#the-manifest) says what it records and what a run does with it, and [A new version, or an adaptation](layout.md#a-new-version-or-an-adaptation) how `convert.py --new-version`, `--new-adapter`, and `--new-author` write the settings for either, which [Revising and adapting a book](adapting.md) walks through.

### The book's people

This section and the four after it are the book's facts, said once in `project.yaml` for every output. [Metadata](metadata.md) follows each of them into the outputs, format by format, with what a page's own source adds and what's taken out.

`project.authors`, `adapters`, and `editors` each list people, and `contributors` lists the others who had a hand in the book, each in a role. A person is a name, as a reader should see it, or a mapping that says more; the publisher is a name, or a mapping with its [ROR ID](https://ror.org/), its own address (`url`), or both. A contributor that's an organization, a sponsor say, is written as the publisher is, with its role. A list of names stays valid as it is.

A middle name or initial goes in `name`, as readers should see it, and in `given`, after the first name: `name: Alex M. Author`, `given: Alex M.`, and `family: Author`, which an EPUB files as "Author, Alex M.". An initial left out of `given` is missing from that name too. Write a person's name the same way each time: where an original's rights holders are compared with the book's ([The book's rights](#the-books-rights)), "Alex Author" and "Alex M. Author" are two people unless both have the same ORCID iD.

```yaml
project:
  authors:
    - A. Writer
    - name: Robert Szarka
      given: Robert                 # the name's parts, which nothing works out for you
      family: Szarka
      orcid: 0000-0002-1825-0097    # bare or as its address
      affiliation: {name: Shepherd University, ror: 00y93ak93}
  adapters: [Ana Adapter]
  editors: [E. Ditor]
  contributors:
    - {name: Ill Ustrator, role: illustrator}   # a MARC relator, its term or its code (ill)
    - {name: A Foundation, url: https://foundation.example.org, role: sponsor}
  publisher: {name: Shepherd University, ror: https://ror.org/00y93ak93, url: https://www.shepherd.edu}
```

An ORCID iD is checked for its check digit, a ROR ID for its checksum, and an organization's `url` as an address that begins `http://` or `https://` and names a host, which is never fetched; a contributor's `role` must be a [MARC relator](https://www.loc.gov/marc/relators/relaterm.html), by its term or its code. A mistake stops the run, naming the entry (`authors' second entry's orcid`). An EPUB records the authors, the adapters, and the editors as its creators, in that order, as `aut`, `adp`, and `edt`, each filed under "family, given" where both are given, and the contributors in their roles; a PDF names the authors as its author, each a `dc:creator` in its XMP. A cartridge's manifest gives each kind its contribute, in the nearest of the fifteen roles the Common Cartridge 1.1 profile takes: the authors `author`, the adapters and then the editors `editor`, and the publisher `publisher`, with the date; each person or organization is a vCard, with the name's parts, the affiliation, and the ORCID iD, or the ROR ID and the organization's address. The contributors, whose roles the profile has no place for, aren't in it.

### The book's identifiers

`project.subtitle`, `doi`, `isbn`, `series`, `url`, and `keywords` say more of the book, each where a format has a place for it:

```yaml
project:
  subtitle: An Open Textbook
  doi: 10.5281/zenodo.1234567           # or its address, or doi:
  isbn: {epub: 978-1-234-56789-7, paperback: 0-306-40615-2}
  series: {name: Shepherd Open Textbooks, position: "3"}
  url: https://example.edu/econ/
  keywords: [economics, microeconomics]
```

A DOI is checked for its form and kept bare; an ISBN, of 13 digits or the older 10, for its check digit, and for hyphens or spaces, where it has them, only between its parts as the ISBN agency gives them (978-0-306-40615-7); an EPUB and a PDF record an ISBN as a URN of its 13 digits (`urn:isbn:9781234567897`), and a colophon shows it as written; and an address must be an `http` or `https` URL with a host. A mistake stops the run, naming the setting. Two settings that give one number, an EPUB's and a PDF's, say, however each is written, are warned of, since each format and each edition is a product with its own ISBN; an edition's that is one of the book's own stops the run. An EPUB records the subtitle as a second title, typed `subtitle`, and on its title page a paragraph under the title; the DOI and the EPUB's own ISBN as identifiers after the book's, which stays the package's unique one, each typed by its ONIX code; the series as the collection it belongs to, with its position; and each keyword as a subject. A PDF sets the subtitle under the title on its title page and gives the keywords as its own; its XMP has the subtitle, the publisher, its own ISBN as a `urn:isbn:`, the DOI, and the address, where it's tagged, as the default page makes it. A cartridge's manifest has the title with the subtitle after a colon, the DOI and the address as identifiers, the series as what the book is part of, and the keywords. The other ISBNs are kept for formats TextbookImprover doesn't make. `keywords` was a package's setting in `packaging.yaml`, which a cartridge still takes where the project has none, with a warning to move them.

An ISBN written with hyphens or spaces is also checked against the ranges the International ISBN Agency publishes, which give each part's length: hyphens anywhere else stop the run, which names the setting and says where they go, and an ISBN in a range the agency hasn't published is warned of. The agency doesn't allow its range message to be republished, so TextbookImprover doesn't include it. A run fetches it from [the agency's site](https://www.isbn-international.org/range_file_generation) the first time a setting hyphenates an ISBN, before the run enters its sandbox, and keeps it in `~/.cache/textbookimprover/isbn/` (under `XDG_CACHE_HOME` where that's set). It's fetched again where it's more than a day old and doesn't define the range of one of the ISBNs, since the agency adds ranges as it assigns them. A run that can't fetch it warns, and goes on without the check. `util/fetch-isbn-ranges.py` fetches it ahead of a run; on a machine without the network, set `TEXTBOOKIMPROVER_ISBN_RANGES` to a copy's path. Set to `off`, it turns the check off, and nothing is fetched. An ISBN written without hyphens is shown as it's written, never hyphenated from the range message, so that a build that has the message and one that doesn't show the same ISBN; where the message gives its parts, the run notes the hyphenated form ("which the International ISBN Agency's ranges hyphenate 978-0-306-40615-7") for you to write into `project.yaml`, fetching the message as it would for a hyphenated one and saying nothing where it can't be had. An edition's ISBNs (`project.editions.<name>.isbn`) are checked as the book's are. `build-epub.py`, `build-pdf.py`, and `build-cartridge.py` run by hand make the same check, and stop alike.

### The book's rights

`project.copyright` is the book's copyright line, as it should read, `project.license` the license it's published under, as its [SPDX identifier](https://spdx.org/licenses/) where it has one, and otherwise as its name, and `project.published` the day this version of the book was published:

```yaml
project:
  copyright: © 2026 Robert Szarka
  license: CC-BY-4.0                    # CC-BY-NC-SA-4.0, CC0-1.0, or a name
  published: 2026-11-14
```

The copyright can be given instead as its parts, from which the line is made:

```yaml
project:
  copyright:
    holder: Robert Szarka               # or a list of them, or {name: ..., ror: ...}
    year: 2024-2026                     # the year of published where it's not given
    text: Some rights reserved.         # words of your own after the line
```

which reads "Copyright 2024–2026 Robert Szarka. Some rights reserved." A holder is a person or an organization as `publisher` is given, a mapping with `ror` or `url` an organization's, its ROR ID and address checked; two holders read "A and B", and more "A, B, and C". `published` is the release's date as YYYY-MM-DD, a day the calendar has, and not the day a copy is built: an EPUB records it as its date and shows it on its title page, as a PDF's title page does, whose XMP has it as its date too; and a cartridge's manifest dates its publisher by it. Unset, it's the day the version was first packed, once it has been: the manifest at the project's top keeps that day ([Project archives](archives.md)), and a build of the release it records is dated by it. Before then, and in a draft or a new version, each output has the build's day.

An SPDX identifier is written as SPDX writes it, CC-BY-4.0, with a hyphen after CC; Creative Commons itself writes its licenses' short names with a space there (CC BY 4.0). TextbookImprover reads the SPDX form, since it's the one the license lists and deposits match, and writes each license's full name, which is the same in both.

A Creative Commons license and CC0 are known by their deed's name and address (CC-BY-4.0 is Creative Commons Attribution 4.0 International, at its deed on creativecommons.org); another license is given as it's written, with no address. An EPUB records the copyright line and then the license, by name and address, as its rights ("© 2026 Robert Szarka. Licensed under Creative Commons Attribution 4.0 International (https://creativecommons.org/licenses/by/4.0/)."). A book's PDF, tagged as the default page makes it, gives the copyright line as its XMP's `dc:rights` and the license's address as its web statement. A cartridge's manifest says a Creative Commons license or CC0 costs nothing, that the book has conditions of use but under CC0, and gives the same statement as its rights' description. The copyright line made from its parts is the one each of them gives. A part's own `license` ([Project settings](project-settings.md)) is its outputs' in place of the project's: a test bank's `LicenseRef-instructors-only`, say, in the cartridge of its pages. `unpack-cnx.py` sets `license` from the deed's address an OpenStax collection names, and `unpack-epub.py` from the first deed's address in an EPUB's rights.

Some pages may have a license of their own, or be adapted from another work, which `project.licenses` says, one entry for each work:

```yaml
project:
  license: CC-BY-SA-4.0
  licenses:
    - pages: [ch03]                     # names as the run gives them, or patterns
      title: Principles of Economics 3e
      author: OpenStax                  # or a list of names
      source: https://openstax.org/details/books/principles-economics-3e
      license: CC-BY-4.0
      changes: Shortened, with new examples.
    - pages: [ch07]
      statement: Figure 7.1 is used with its photographer's permission.
```

From an entry's title, author, source, and license, the parts of the credit Creative Commons asks a reuser to give, and its `changes`, the run writes one sentence at the end of the last of its pages in the book's order: "Adapted from *Principles of Economics 3e* by OpenStax, licensed under CC BY 4.0. Changes: Shortened, with new examples.", the title linked to the source and the license, by the short name Creative Commons gives it, to its deed. `each_page: true` writes it at the end of each page the entry names. In a part of decks, each deck the entry names gets it, with or without `each_page`, since each deck is a file of its own, at the end of the deck's last page where `pages.split_level` cuts it. A deck's credits are a slide of their own at its end, headed "Credits" at its slide level, in a `pptx` target's PowerPoint file, its presentation, its PDF, and its page alike, though not in a `source` target's copy, which keeps the author's slides, and `slides.license_footer` puts its license on every slide ([Decks written in Markdown](slides.md#decks-written-in-markdown)). The sentence's form is English, and is marked English on a page in another language; for other words, give a `statement`, which is written as it is, with a `license` or not. A page is named as the run names it, its file's name without the extension, and a pattern takes `*`, `?`, and `[...]`; an entry that names no page stops the run, since a page without the credit its license asks for is worse than no build. The source must be an `http` or `https` address. An entry's `permission`, the right to use the work so where its license doesn't give it (its holder's own, or a permission obtained, as `import-pages.py` writes it), follows its sentence as it's written.

Where [`pages.split_level`](splitting.md) cuts a page into pieces, the page's name stands for all of them, its opening page and a piece renamed in `page-names.csv` included: with `pages: [ch03]`, every page cut from `ch03` has the entry's license. Only the run's own cut makes a page a piece: one that says in its own metadata that it was cut from `ch03` isn't read as one ([Where the pieces came from](splitting.md#where-the-pieces-came-from)). A piece can be the exception, in an entry of its own that names it (`ch03--intro`, or its new name) and gives a license: that license is then the piece's alone, `ch03`'s entry isn't applied to it, and the run says so. Name a piece in both entries where it uses both works. An entry that names a piece and gives no license, a statement alone, adds its statement and leaves the piece its page's license. A pattern that matches the page's own name, as `ch03*` does, stands for its pieces too; one that doesn't names only what it matches, so `ch03-*` takes in `ch03--intro` and leaves out the opening page, `ch03` itself, and a renamed piece, and the run warns of each page such a pattern leaves with the book's license. A piece is there to be named only where every target of the part cuts the page: beside a target that keeps it whole (`split_level: 0`), an entry that names only a piece names no page of that target's, and stops the run.

A page's license is its entries' (a statement without one leaves it the book's), and otherwise the book's. A page two entries name has both their licenses. An HTML page links to its license's deed in its head (`<link rel="license">`), as a deck's reveal.js presentation does, and each of an EPUB's content documents does for the pages it holds; and where any page's license differs from the book's, the book's rights say so: "Except where otherwise noted, licensed under …" in an EPUB's rights, a cartridge's manifest, and a PDF's XMP, where the copyright line is otherwise alone, and on the verso and the colophon, which then list those pages by their titles, grouped by license ("Licensed otherwise: Markets and Supply, under CC BY-SA 4.0."): the pages each target holds, so an edition that leaves a page out leaves it off the list. A cartridge's manifest says the book costs nothing and asks nothing only where every license says so; Common Cartridge 1.1 gives a page's resource no rights of its own, so its license is in its text. A part may have its own `licenses` ([Project settings](project-settings.md)), in place of the project's. A part with none takes the project's, so in a project of more than one an entry may name another part's page: the run leaves it to that part, by the names of its sources, and says so, and stops at one that names no page of either. One part's run knows another's pages only by its files' names, so an entry that names a file of the part's own that is no page (a `templates/reference.docx` for `reference`, a file a LaTeX book reads by `\input`) is never left to another part: it stops the part's run, which names the file. That stops a run too where an entry for another part's page names a file here as well; lists of the parts' own tell them apart. An entry left to a part no target builds is checked by no run, which the note says. The rights of a part that takes the project's entries say "Except where otherwise noted" though none of its own pages is named; `licenses: []` says it has none. A hand-written HTML page is copied as it is, so it doesn't get the sentence; the run says so. Its copy does link its licenses' deeds in its head, as a converted page does, where it links no license of its own; nothing else of it changes, and a page with no `<head>` is copied untouched, the run saying which link to add.

A book adapted from another, or based on it, says so in `project.based_on`, one entry for each original, which `convert.py --new-adapter` and `--new-author` write ([A new version, or an adaptation](layout.md#a-new-version-or-an-adaptation)) and which you can write by hand for an original that came without a manifest:

```yaml
project:
  adapters: [Pat Adapter]
  based_on:
    - title: Principles of Economics
      identifier: org.szarka.econ
      version: "1.2"
      authors: [Robert Szarka]
      publisher: Shepherd University
      copyright: © 2024 Robert Szarka
      license: CC-BY-NC-4.0
      doi: 10.5281/zenodo.1234567
      changes: Chapter 2 rewritten for Example College's course.
```

An entry needs the original's `title`; the rest is what you know of it: `identifier`, `version`, `authors`, `adapters`, and `editors` (each written as the book's own are), `publisher`, `copyright` (the line, or its parts), `license`, `doi`, `url`, and `inputs` (its manifest's digest). `relation` is `adaptation`, the default, or `new-work`, for a book whose changes make it a new work of its own; `changes` says in a sentence or two what you changed; and an original adapted from another has that one in a `based_on` of its own, so a chain of adaptations keeps every link (at most eight deep). The verso, or the colophon where there's no verso, credits each original as Creative Commons recommends crediting a work: "Adapted from *Principles of Economics*, version 1.2, by Robert Szarka, published by Shepherd University, © 2024 Robert Szarka, used under CC BY-NC 4.0. Chapter 2 rewritten for Example College's course.", "Based on" for a new work, the title linked to its DOI or address and the license to its deed, and "itself adapted from" each original's own originals. A run warns of an original under a ShareAlike license whose license isn't the book's, since the license asks an adaptation to carry it or a compatible one, and of one under a NoDerivatives license, which allows no adaptation to be shared; this is a reading of the licenses, not legal advice. Neither license binds the work's copyright holder, so neither is warned of where the original's rights holders are the book's (the copyright's holders, or else the authors, or else the publisher, matched by ORCID iD or ROR ID, or else by name, case, accents, punctuation, and order aside) or where the entry gives a `permission`: a statement of the right to adapt or relicense it, as `--holder` and `--permission` write it ("Adapted by its copyright holder, Robert Szarka.", or "Used with permission of OpenStax, granted 2026-11-30."). The credit then says the work was "originally under" its license, and gives the permission after it. [Metadata](metadata.md#what-each-output-records) says where else an original is credited.

### The book's other facts

A few settings say what a catalog or a deposit asks of a book, and the formats that have a place for one get it:

```yaml
project:
  funding:
    - Example Trust                     # a funder's name alone
    - funder: {name: Example Foundation, ror: 02mhbdp94}
      award: OER-2026-17                # or {number: ..., title: ..., url: ...}
  coverage: {place: United States, time: 1865 to 1900}   # or time: 1865/1900
  contact: econ-book@example.edu        # or an http or https address
  place: {city: Shepherdstown, country: United States}
  metadata_license: CC0-1.0             # the default
  work_type: Book                       # one of DataCite's types of work
```

and, in a target of `conversion.yaml`, `url`, the address where that target's output is published. A funder's ROR ID is checked for its checksum, and the contact must be an email address or an address. An award is its number or name as the funder gives it, or a mapping with `number`, `title`, and `url` (DataCite's awardNumber, awardTitle, and awardURI), with a number or a title, its `url` checked as an address. The coverage's `time` is a period in words, or an ISO 8601 interval of two dates, each a year, a month, or a day (1865/1900, 1929-10/1939-09-01), which is checked: a time with one slash that begins with a digit is taken for an interval. `work_type` is what kind of work the book is, as one of [DataCite's types](https://datacite-metadata-schema.readthedocs.io/en/4.7/appendices/appendix-1/resourceTypeGeneral/) (Book, Presentation, Poster, Dataset, and the rest), matched without regard to case; where it's not given, a book is a Book, slides a Presentation, and a folder of files a Dataset, and a part may give its own ([Project settings](project-settings.md)), as a poster made from a book or from slides would. A PDF's XMP gives a Book as the aggregation type book and any other type as other; `education.resource_type` stays the kind in your own words. An EPUB records each funder as a contributor in MARC's `fnd` role, and the coverage, its place and time a semicolon apart; a cartridge's manifest has the place and the time each as a coverage. The awards, the contact, the place of publication, and the license for the metadata are recorded in a project archive's crate ([Project archives](archives.md#what-the-crate-says)), and in no other output's metadata; a target's `url` is recorded there too, as a `distribution` of the book, and in no other output.

### The book's use in teaching

`project.education` says who the book is for and what it teaches, for the catalogs and the learning management systems that read a book's educational metadata:

```yaml
project:
  education:
    level: Undergraduate, lower division
    context: higher education           # school, training, or other
    audience: learners
    subjects:
      - {name: "Economics, General", id: "45.0601", scheme: CIP 2020}
      - {name: Trade, url: "https://example.edu/subjects/trade"}
    objectives: [Explain how prices coordinate a market]
    prerequisites: [High school algebra]
    resource_type: textbook
    typical_age: 18-                    # 18 and over; 18-22 for a range
    time_required: PT40H                # an ISO 8601 duration, 40 hours
```

`context` is one of IEEE LOM's four; a subject is a name, or a mapping with its code in a scheme, which should be quoted, since YAML reads `45.0600` as the number 45.06 (the run stops on one it reads as a number), and as you like a `url`, the code's own page, checked as an address, by which a project archive's crate names the subject; `typical_age` is a range as schema.org writes one; and `time_required` an ISO 8601 duration. An EPUB records each subject as a subject, after the keywords, its scheme the authority and its code the term. A cartridge's manifest gives the context as its educational context, beside the one resource type Common Cartridge 1.1 allows, and classifies the book by each subject as a discipline, a classification for each scheme with its description naming the scheme, by the level, and by each objective and prerequisite, which Brightspace's Learning Object Repository can browse by; the manifest stays valid against the profile's schemas. The audience, the resource type, the typical age, and the time required are recorded in a project archive's crate ([Project archives](archives.md#what-the-crate-says)), and in no other output, since Common Cartridge 1.1 has no place for them.

### Targets

Both `conversion.yaml` and `packaging.yaml` have the same shape: a `defaults:` block, then a `targets:` block naming one or more things to build. A target inherits the defaults and overrides what it needs.

```yaml
defaults:
  promote_h1_to_title: always

targets:
  html:
    format: html
```

Every target is built, each into its own `output_dir`, a folder under `output/` named after the target unless it says otherwise: `output/html/` for the one implied when no configuration exists, and several HTML renderings with different headers, footers, or options, an EPUB, and whatever else the schema's `format` lists when they're declared. The sources stay in `src/<part>/` and the sidecars in `sidecars/<part>/`; the intermediates and the reports are written under `output/` too ([A project's folders](layout.md)). A page you finished by hand (an `.html` in the pass-through directory, `_pt/`; one beside the sources is a source like any other: [HTML sources](html.md)) is copied into every HTML target with the local files it refers to, and read into an intermediate so the EPUB has it too. The filtered intermediate is a page after the filter has done its work on it, which every target is written from. Two targets that agree on every setting that changes it (the schema's filter-stage settings: images, tables, captions, the split, the sidecars) share one; a target that differs gets its own, in `output/work/targets/<target>/`. Settings that only change how a target writes (`header`, `footer`, `output_dir`) or assemble a book (`epub.*`) cost nothing to vary. The packager reads the folder of the first `html` target a package's `includes` names, or of the part's first when it names none; a package that holds more than one target's pages is on the roadmap. `output_dir: .` would name `output/` itself, and stops the run: every target is written in a folder of its own. A name that becomes a folder or a file is held to one rule, since it's joined to the book's folder as it's written: a target's, a package's, and a part's name, and `output_dir`, are a lowercase letter, then lowercase letters, digits, `-`, and `_`, 64 characters at most, never `reports`, `work`, or `packages`, which `output/` keeps for itself, nor a name Windows keeps for a device (`con`, `nul`, `com1`); a `filename` is one file's name, and so is the `identifier` a file is named after when there's none: a letter or digit, then letters, digits, `.`, `-`, and `_`, with no `..`. Two targets can't share an `output_dir`. A name outside the rule stops the run, saying what would do.

```yaml
targets:
  html:
    format: html
  print:
    format: html          # shares the intermediate; only the footer differs
    footer: "Printed edition."
    numbering: "off"      # the book is numbered; this edition isn't
  epub:
    format: epub3
    notes:
      placement: book     # every footnote on one Notes chapter
  src:
    format: markdown      # the book as source, one file per document
    pages:
      split_level: 0
```

A target can also decide `title_block`, `numbering`, and the footnote settings for itself; the [conversion settings](conversion-settings.md) reference says which settings are a target's and which are the book's.

`archive: zip` or `archive: tar.gz` packs a target's folder into one file once it's written, beside the folder and named after it (`html.zip`), for handing the output on whole; the cartridge is the packager's (`--zip`). It holds the target's output alone: the intermediates a target keeps when its filter settings differ from the first target's are the run's, in `output/work/targets/<target>/`, not in the target's folder. A folder of PowerPoint decks is slides rather than a book (`project.kind`), and implies a `remediated` target with `format: source` when it declares none ([Slides](slides.md)).

### How values are settled

Four layers, in this order: the schema's default, the `project:` block, the file's `defaults:` block, then the target's own block. Five rules govern the rest, kept few on purpose:

- The schema decides what nests. A section merges key by key; anything else is replaced whole.
- Lists replace. They never append.
- An explicit `null` clears an inherited value back to the schema default. An absent key inherits.
- No coercion happens during the merge; each resolved value is checked once at the end against its declared type.
- An unknown key is an error, with a suggestion if one is close, and where it went if an earlier version had it or where it belongs if it's another block's setting (`version` is packaging.yaml's). Pass `--allow-unknown-keys` to report and ignore them instead, which is for reading a config written for a newer version of the tools.

Two kinds of setting have a place of their own. One that has to differ between targets, such as `format` and `output_dir`, is an error in `defaults:`. One the whole book shares, such as the `word:` and `latex:` blocks, which say how the sources are read, is an error in a target: it's read once, for the whole book, so in a target it would apply everywhere or nowhere depending on the order of the targets. Set it under `defaults:`.

### Two YAML traps

Both bite in this configuration specifically, and both are now caught rather than silently accepted.

**`language: no` is the boolean false.** YAML reads unquoted `no`, `yes`, `on`, and `off` as booleans, so Norwegian becomes `False`. It's refused. Quote it.

A setting with `on` or `off` among its values (`menu`, `title_page`, `merge`, and the rest) is the exception: there the word meant is plain, so `menu: on` is `"on"` and `merge: off` is `"off"`. Any other setting of fixed values refuses a boolean, as `language` does.

A settings file whose mappings and lists nest more than 64 levels deep is refused as YAML that can't be read. The settings themselves nest a few levels deep, and `contents` takes two for each of its own levels, so some thirty levels of contents read; an unpacker writes 16 at most. An alias (`*name`) counts as the block it names, as often as it's written: a file whose aliases nest it deeper than that is refused too, and so is one whose aliases stand for more than 100,000 values that it doesn't write out, a list of eight aliases to a list of eight aliases, six deep, being one. So is a file that isn't UTF-8, a block that holds itself through an anchor (`&a [*a]`), and a text holding a NUL or half of a character (`"\ud800"`): the run stops with a line that says what's wrong and, where YAML can tell, on which line of the file.

**`version: 1.10` is the number 1.1,** its trailing zero gone. It's refused too. Quote it.

In `contents`, and in an entry of `licenses`, a title and a page's name are read as they're written, so one that's a number, a day, or a yes or no needs no quotes ([Contents](#contents)). A title with a colon and a space in it still does.

### Contents

```yaml
# in project.yaml
project:
  contents:
    - BC-01                        # title comes from the page's <title>
    - page: 1-key-terms
      title: Key Terms             # override when <title> is wrong
    - title: Chapter 1 Sampling and Data
      items:
        - 1-introduction
        - 1-1-definitions-of-statistics-probability-and-key-terms
```

A title is the words you write, and a page's name the word, in quotes or not, here and in an entry of `licenses`: `title: 1.10` is "1.10", `title: yes` is "yes", and `- 0010`, `- page: 1.10`, and `- no` name the pages `0010`, `1.10`, and `no`, though to YAML by itself they're 1.1, true, 8, 1.1, and false. `null` and `~` are nothing, as elsewhere, so quote a title or a page called `null`. A title that's a list, or a mapping, is refused with what to do. `contents` and `items` are lists, and anything else in their place stops the run.

A page `contents` names that isn't among the part's pages is named in a warning and left out. Contents that name none of the part's pages stop the run before any target is built, since every target would hold no page of the book and its cartridge none; the message names the pages there are. A second book part with no `contents` of its own takes the project's ([Parts](layout.md#parts)), and so stops in the same way when its pages have other names.

A page entry with `continues: true` is the rest of the page the entry before it names, a chapter a program cut into several files: every target has the two as one page, under that one's name and title, and the book's links to the piece lead to where its words are now. Several in a row continue one page. A page is joined only to one for the same readers: where its `audience`, or its group's, isn't that one's, it's a page of its own, and the run says so. Each file is still a source of its own, so the sidecars' rows and the reports name the one a table or an image is in, and a `source` target gives each back. `unpack-epub.py` writes it for the chapters Calibre cut ([EPUB input](epub-input.md)).

An entry `deck: <part>/<deck>` places a deck of a part of slides, which only a package holding that part's decks reads; the book's own targets pass over it ([Decks beside the book](packaging.md#decks-beside-the-book)).

A group is a container only. In Common Cartridge an item pointing at a page should be a leaf, so a unit with its own introduction lists that page as its first child rather than pointing at it directly. Three levels of nesting are supported; deeper is accepted with a warning, since LMS support for deep hierarchies is uneven.

A group or page can carry a `role`: `front`, `main` (the default), `appendix`, or `back`. It says what part of the book the entry is, which a group's pages inherit. With `numbering: true` on the project, the book counts the way a printed one does: main groups and top-level pages 1, 2, 3 and their pages 1.1, 1.2; appendices A, B and A.1; front and back matter unnumbered, a chapter's own opening page taking the chapter's number. The numbers show in the EPUB's table of contents and headings, the cartridge organization, the generated contents page, and each page's own heading and `<title>`; a target can say `numbering: on` or `off` for itself. A Markdown book written for a Pandoc PDF build declares its parts already, with `\frontmatter`, `\mainmatter`, `\appendix`, `\backmatter`, and `{.appendix}` on a heading, and the guess reads those, so the sample comes out with the roles in place.

A role says where an entry sits in the book, not where it goes: the order is the order of `contents`, and only a top-level entry's role counts, for numbering, the PDF's divisions, and the EPUB's. A page inside a chapter is in the chapter's part of the book whatever its own role.

A group or page can also carry a `type`, what it is: `preface`, `foreword`, `dedication`, `epigraph`, `acknowledgments`, `prologue`, `abstract`, `introduction`, `titlepage`, `copyright-page`, `part`, `chapter`, `conclusion`, `epilogue`, `afterword`, `appendix`, `bibliography`, `glossary`, `index`, or `colophon`, as EPUB's structural semantics name them. The EPUB marks it on the entry's section with its ARIA role and names a book-level bibliography, glossary, or index in its landmarks ([Building an EPUB](epub.md#what-goes-in-and-in-what-order)). A part's footnotes are grouped by its entries, not as a whole, so with `notes.numbering: group` each chapter in it is numbered on its own ([Footnotes across pages](splitting.md#footnotes-across-pages)). A type isn't inherited, since a chapter isn't a glossary because its Key Terms page is one, and a top-level entry with no `role` is in the part of the book its type implies: a glossary page at the end needs `type: glossary` and not `role: back` too, and it's unnumbered as back matter is. The front matter's types are `preface`, `foreword`, `dedication`, `epigraph`, `acknowledgments`, `prologue`, `abstract`, `introduction`, `titlepage`, and `copyright-page`; the main matter's `part`, `chapter`, `conclusion`, and `epilogue`; `appendix` is an appendix; and the rest are back matter, so a book's Introduction chapter typed `introduction` is unnumbered front matter unless it says `role: main` too. Any other type is warned of and ignored. A type on a page that a split cut into pieces, or on a group's opening page (titled as the group is), is the group's: the glossary its pieces make up. A Markdown heading can mark a page the same way (`# Preface {epub:type=preface}`, or `{.glossary}`), which the EPUB marks too, but where the page sits is still what `contents` says, read alike by numbering, the PDF, the cartridge, and the EPUB; a Word heading can't say it at all, which is what `type` is for, and `contents` outranks a heading. A LaTeX book's sample gives the bibliography page the run writes out `type: bibliography`, at the top level after any parts and appendices. A guessed `contents`, and one ordered from an outline with `--toc`, gives a type to each page whose title names what it is: Preface, Foreword, Dedication, Epigraph, Acknowledgments, Prologue, Epilogue, Afterword, Abstract, Colophon, Copyright, and Title Page (`titlepage`); Glossary and Key Terms (`glossary`); Bibliography, References, and Works Cited (`bibliography`); Index; and an Appendix by its title's first word. So an OpenStax chapter's Key Terms is a glossary and its References a bibliography, and the preface and index are front and back matter by their types, with no `role` beside them. An Introduction or a Conclusion is as often a chapter's section as the book's, and isn't guessed; nor is a part or a chapter, which the groups already say.

A group or page can also carry an `audience`, who it's for where that isn't everyone: `learners`, `instructors`, or `mentors`, or a list of them, which a group's pages take unless a page gives its own. A cartridge marks a page hidden from learners, one whose audience names instructors or mentors and not learners, with the roles Common Cartridge gives a page's resource, Instructor before Mentor, so that an LMS shows it to those roles alone; a page whose audience has learners in it, or that has none, gets no roles, since an LMS shows a course's pages to its instructors in any case. Brightspace hides a page with roles from learners, as Moodle does, and Canvas hides one for instructors but shows one for mentors alone to learners, which the build warns of. Hidden isn't protected: in Brightspace with its default settings, a learner who has a hidden page's address or follows a link to it can open it ([Pages for instructors](brightspace.md#pages-for-instructors)), so answer keys and test banks don't belong in a course learners can enter. The build warns of each link from a page learners can see to one hidden from them, and once each where the contents page, the menu, or the pager reaches one, and changes no link. An `audience` that isn't one of the three stops the run before anything is built. Every target but one that writes the book's sources again builds an edition of the book ([Editions](#editions)), the default edition, for learners, unless it names another, so a page for instructors is left out of a site, an EPUB, or a PDF unless its edition is for instructors too; a cartridge that hides such pages from learners is made from a site whose edition keeps them.

An entry `generate: toc` is a page the run writes: the full table of contents as a nested list of links, numbered when the book is, placed wherever it sits in `contents`. It's named `toc` and titled `Contents` unless `name` and `title` say otherwise.

An entry `generate: colophon` is also a page the run writes. It is named `colophon` and titled `Colophon` unless `name` and `title` say otherwise, and is typed `colophon`: back matter, unnumbered, and in the EPUB its own back matter with the `doc-colophon` role. It is written in the `html`, `epub3`, `pdf`, and `docx` targets; the `docx` target writes it as a file of its own, `colophon.docx`, with `merge: groups` too. A target's `colophon: "off"` leaves it out of that target, its contents page, and its menu, and a package built from that target's pages leaves it out as well ([conversion settings](conversion-settings.md)). A `markdown`, `asciidoc`, `latex`, or `source` target never writes one, since a colophon written into the book's source would be read back as a page of the book, out of date; the `source` target's remediated Word files are the author's own. Placed alone, without a title page or a verso, it holds everything below; beside them it holds only what they leave it (below). The credits come from the project's settings ([The book's identifiers](#the-books-identifiers) and [The book's rights](#the-books-rights)): the title and subtitle; the authors ("By"), the adapters ("Adapted by"), the editors ("Edited by"), and each other contributor by the term for their role ("Illustrator:"), each person linked to their ORCID iD and each organization to its own address, or else its ROR ID, where the settings give one, the name shown and never the address; the publisher and its place; the series and the book's number in it; the copyright line and the license by its deed's name, linked to the deed, with "except where otherwise noted" where a page has a license of its own, and the pages licensed otherwise listed after it by their titles and licenses; each ISBN with its format, hyphenated where its setting is; the DOI; the book's address; where to report a mistake; the funders and their awards; and, for a Creative Commons license other than CC0, the credit someone reusing the book should give, its title and subtitle linked to the book's address, or to its DOI where there is no address, and naming the authors, or the publisher where there are none, then the adapters and the editors. A setting that isn't set leaves its line out. How the copy was made is in a `div` of class `oer-colophon`, which `util/compare-output.py` counts separately (`colophon_word_count`, which `--ignore` leaves out of a comparison of two builds made with different software): "Made with TextbookImprover 0.11 (commit c9dff55) and Pandoc 3.14 on 2026-11-26." The commit is the one the [build record](layout.md#what-a-run-writes) names, followed by "with changes" where the checkout had uncommitted changes, and the date is the day of the run's moment in UTC, written as ISO 8601 writes it, so a build made again under the same `SOURCE_DATE_EPOCH` says the same. The PDF's adds "Set with LuaLaTeX from TeX Live 2026 in IBM Plex Serif, IBM Plex Math, and IBM Plex Mono.": the distribution LuaTeX names in its banner, and each family a glyph on the PDF's pages was set in, in the order of first use, which LaTeX counts as it sets the pages and names on its next run, asking for another run where they changed. The words are English, marked as English on a page in another language. A target that is up to date keeps the colophon of the build that made it.

With `review: true` on its entry (`{generate: colophon, review: true}`), the colophon, or the verso where it holds how the copy was made, also says how much of the text added to make the book accessible was drafted by TextbookImprover or a model, and how much of that a person has checked, from the sidecars' `Drafted by` and `Reviewed` columns ([Who drafted a value](sidecar-reference.md#who-drafted-a-value-and-whether-its-been-reviewed)): "Of the text added to make this book accessible, Claude Opus 5.5 drafted the descriptions of 32 images, 20 of them since checked by a person; TextbookImprover drafted the header cells of 41 tables, all checked by a person." It gives counts and the drafter's name as `Drafted by` gives it, never a reviewer's. It's off unless the entry asks, since some authors won't want it printed. The sidecars are inputs, so every build of a release says the same. `review` on any other entry is warned of and passed over.


Two more entries are pages the run writes from the project's settings, for the front matter: `generate: title`, a title page, named `title-page` and titled `Title Page`, typed `titlepage`; and `generate: verso`, the book's credits and rights, named `verso` and titled `Copyright`, typed `copyright-page`. Each is unnumbered, written in the same targets as the colophon and left out of the same ones. A title page's heading is the book's title, and its lines, one each, the subtitle, the version, the edition's title, the people by their roles, the publisher, and the series; its entry in the contents page, the menu, and a cartridge is its own title. In the EPUB and the PDF it takes the place of Pandoc's title page, whatever `title_page` says, and like Pandoc's it's in neither the EPUB's navigation nor the PDF's bookmarks, the EPUB naming it among its landmarks. The PDF's has no page number, and a verso right after it is on its back. The PDF's contents leave the verso out too, and its bookmarks keep it. Where they open `contents` and no `generate: toc` places the PDF's Contents, the Contents follows them, as it follows Pandoc's title page.

Any of the four can be inside a group. In the PDF, a title page, a verso, or a `generate: toc` that opens a group comes before the group's heading, as it would listed before the group, and a group that holds nothing else has no heading there. One that comes after another page of its group stays among the group's pages, on a page of its own, and so does a colophon, under the group's heading where it's the first. (In a LaTeX class with no chapters, `article` say, they share pages, as every heading in it does.) The HTML contents page, the EPUB's navigation, and a cartridge list each in its group.

What each of the three holds depends on which of them `contents` places, so that each line appears once:

- **The title page's lines** are on the title page, or on the verso where there's no title page, or in the colophon where there's neither.
- **The credits and rights**, everything else above, are on the verso, or in the colophon where there's no verso. The verso begins with the edition, where a target builds one other than the default, or the default has a title or an audience other than learners: "Instructor's Edition, for instructors.", or "This edition is for instructors." for one with no title ([Editions](#editions)).
- **How the copy was made** is in the colophon, or on the verso where there's no colophon, in its `oer-colophon` `div` there too.

A target whose `colophon` is `off` leaves out the colophon and what it holds: its verso doesn't take the production statement instead.

Pandoc's title page, where `contents` places no title page of the run's own, gains labels in both formats: "Adapted by" and "Edited by" before the adapters and the editors, and "Published" before the release's date. In the EPUB it leaves the rights to a verso when `contents` places one; in the PDF the labeled lines go in its date (`\date`), which a `pdf.metadata` file's `date` replaces whole. The `latex` target's source keeps its date plain, since it reads back as the book.
```yaml
contents:
  - role: front
    title: Front Matter
    items:
      - _preamble
      - generate: toc
      - _preamble--to-the-instructor
  - 01 BigPicture
  - …
  - role: appendix
    title: Math Review
    items: [A2 Math--fractions, …]
  - page: Z1 Glossary
    type: glossary
numbering: true
```

A page cut by `pages.split_level` is listed by its piece name, `chapter-7--economies-of-scale`; see [Splitting pages](splitting.md).

Omit `contents` and the order is guessed from the filenames — natural sort, so chapter 10 doesn't land between chapters 1 and 2, plus chapter grouping when the filenames encode it. `--include-all-html` groups the pages it appends the same way.

Chapters are detected by shape, not vocabulary: a numeric prefix (`12-3-the-f-distribution`, `12-key-terms`) or a `chapter-12` opener page, whose own `<title>` becomes the group heading. Within a chapter the order is opener, introduction, numbered sections, then back matter in the order set by `grouping.back_matter`. A role name not in that list sorts after the ones that are, and is reported rather than silently misplaced. A chapter that is one file (`01 BigPicture.md`, a book written a file per chapter) is that file, with no group heading over it, and a page read as an appendix keeps that role. The guess is written to `project-sample.yaml` for you to correct. It's a starting point, not a finished book.

### Header and footer

Injected into every page an HTML target writes (a page from the pass-through directory is left as it stands): the header in a `<header>` before the page's own content, and the footer in a `<footer>` after it. A screen reader lists them as the page's banner and content information, landmarks apart from its `<main>`, which holds the page's own content, header or no header. A setting that's a `<header>` or a `<footer>` already is used as it stands. With `menu: on`, the menu goes between the header and `<main>`, and the pager between `<main>` and the footer, each a navigation landmark. A page's own `include-before` and `include-after`, an epigraph in a Markdown source's metadata, say, are inside `<main>`. Either inline Markdown or the name of a Markdown file:

```yaml
# in conversion.yaml
defaults:
  footer: |
    *Your Textbook Here* is licensed
    [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
```

The footer is on every page of the other formats too, in the way each format has of putting something on every page:

- **EPUB**: the last thing in each content document, the title page among them, after the notes a chapter's file ends with; not on the cover or in the navigation document.
- **PDF**, and the PDF a `latex` target's master builds: the foot of every page, the title page and each chapter's first page among them, centered in small type under whatever the page style puts there (a chapter's first page has its page number there), and single-spaced whatever the text's line spacing. LaTeX's tagging marks the foot an artifact, outside the document's structure as a page number is, so a link in it would be a link outside the structure: a link is its words. A `pdf.metadata` file that narrows the bottom margin should leave the footer room: geometry's `footskip` sets how far under the text the page number goes, and the footer goes a small line under that. The PDF target's default page does ([The PDF's page](#the-pdfs-page)).
- **Word**: the footer of every page of every file, a paragraph for each of its paragraphs, in Word's Footer style; a link is its words here too.
- **Markdown and AsciiDoc**: the end of every file's text, a Markdown file's notes after it, in a div of class `oer-footer` (in AsciiDoc, an open block with that role), written as the rest of the file is. Reading the file back as a source takes out a div of that class at its end, whoever wrote it, since the target's own setting puts the footer back.

Outside an HTML page, a picture in the footer is its alternative text, a Creative Commons badge its words, and a link to one of the book's own files is its words too, since a target carries neither file. A heading in the footer is a paragraph, which no contents or bookmarks take in, and an id in it is left out, since the footer is on every page.

The header is on an HTML target's pages alone. A deck's PDF, PowerPoint file, and reveal.js presentation have no footer, and nor does a LaTeX book's PDF built from its own LaTeX (`pdf.from: book`), whose pages are the book's own; a `source` target's copy, the author's own file, has none either.

On an HTML page the fragment is inserted after the Pandoc filter has run, so nothing in it is processed — no alt checking, no spacer rule. Write its markup correctly by hand, and list any images it uses under `common_files`.

### A cover

```yaml
# in conversion.yaml
defaults:
  cover:
    image: cover.jpg       # its path from the project's top
    alt: ""                # its alternative text; empty, the book's title
```

An EPUB and a PDF then open with the picture on a page of its own, ahead of the title page. Set under `defaults:`, it's both formats' cover; a target can name another, or `image: ""` for none.

**The file** goes at the project's top, beside `project.yaml` and `conversion.yaml`, or in a folder of your own there (`image: images/cover.jpg`), as any file a setting names does ([What you keep](layout.md#what-you-keep)). It isn't one of the book's sources, so it needn't be in `src/book/`; where it's there already, as when a page shows it too, name it from the top all the same (`image: src/book/cover.jpg`).

**The picture** is a JPEG or a PNG, told by what's in the file and not by its name, and anything else stops the build. JPEG suits a photograph, and PNG flat color and lettering. What bookstores and reading systems ask for, read on their own pages in December 2026:

- **1,600 by 2,560 pixels, in RGB,** is [the size Amazon calls ideal](https://kdp.amazon.com/en_US/help/topic/G200645690) for a Kindle book, whose least is 625 by 1,000. A run warns of a picture under 1,000 pixels on its longer side. Enlarging a small one adds no detail; go back to the original.
- **At least 1,400 pixels on the shorter side** is [what Apple Books has asked](https://help.apple.com/itc/booksassetguide/en.lproj/itc2ce75bc9c.html) of the picture its store shows, and it takes [no picture inside an EPUB of more than 5.6 million pixels](https://help.apple.com/itc/booksassetguide/en.lproj/itca71ad3c33.html). The first size has 4.1 million; 2,500 by 3,750, which Pressbooks' guides suggest, has 9.4 million.
- **RGB and not CMYK**, a printer's colors, which a screen shows differently and some reading systems may not show; a run warns of a CMYK JPEG.

**Its proportions** decide whether it fills the page. Nothing is cropped or stretched: in a PDF the picture is as large as the page takes, centered, and reaches the paper's edges on the sides it fills. On the default Letter page, one of 1,600 by 2,560 leaves a white band of about 0.8 inch down each side, and one of 1,980 by 2,560 fills the page. For a book going to a bookstore as well, give the EPUB target a `cover` of its own.

**Its alternative text** is the book's title unless `cover.alt` says otherwise. That's enough for a cover that shows the title and decoration; DAISY's [advice on covers](https://kb.daisy.org/publishing/docs/epub/cover.html) is to give the text the cover shows and what else in it matters, such as a subtitle, an edition, or a drawing that means something.

**In the PDF** the cover isn't one of the book's pages: a viewer's page box calls it "Cover", and the pages after it are numbered as they'd be without it. A PDF set for two sides, as the default page is, has a blank page after it, the cover's back, so that a right-hand page stays one when the PDF is printed on both sides or shown as facing pages. Neither has the page number or the footer. A LaTeX book's PDF built from its own LaTeX (`pdf.from: book`) gets the cover too; the LaTeX a `latex` target writes, a deck's PDF, and the other formats don't. For a printer who asks for the cover as a separate file, build the PDF without one.

**The settings that make pictures smaller** (`images.compress` and `images.downsample`, [Images larger than they're shown](#images-larger-than-theyre-shown)) make the cover smaller too, in a copy, so give it at its best and let the target's level decide. It's measured as shown on a Letter page, whole, where the book's other pictures are measured against the column of text, so `print` leaves a cover's pixels alone up to 384 an inch of that page, `screen` 192, and `small` 96. A cover of 1,600 by 2,560 pixels keeps them at `print`, a JPEG saved at a quality over 90 being written again at 90; at `screen` it's scaled to 1,320 by 2,112, at quality 85; and at `small`, to 660 by 1,056, at quality 75. For a bookstore that wants the full size in the file, set the EPUB target's own `images`, or `compress: print`. The run says what it did. At the defaults the cover is used as it's given. A LaTeX book's PDF built from its own LaTeX keeps its cover whole, as it does its other pictures.

`epub.cover_image` and `epub.cover_alt`, the settings an EPUB's cover had before `cover`, still work, and win for an EPUB.

### The PDF's page

Every book's PDF, and the LaTeX a `latex` target writes, is set on the page `bin/pdf-layout.yaml` gives: US Letter with OpenStax's margins, 1 inch at the sides and 0.8 inch at the top and bottom, 12-point type on lines 1.5 times its size apart, and the text set ragged right, a word never broken at a line's end, in IBM Plex Serif, with its formulas in IBM Plex Math ([the faces](#the-faces), below), and its links in blue. The file is the default for every book and the place to read the page's settings. Editing it changes every book's page, but a new version of TextbookImprover brings its own copy, and in a clone `git pull` won't update an edited one, so a copy for a book (below) is the lasting way to change its page:

```yaml
# The PDF target's default page: every book's PDF has it, unless a
# pdf.metadata file says otherwise, a field at a time, or the book is
# LaTeX, whose PDF keeps the book's own layout. To change it for a book,
# copy this file into the project's folder, change what you like, and name
# the copy in conversion.yaml (defaults: pdf: metadata: pdf-layout.yaml).
# A field the copy leaves out keeps its value here.

# OpenStax's paper and margins, which its books' tables were made for,
# with type larger than OpenStax's 9 points: a full line holds about 81
# characters in IBM Plex Serif. Any size works; the book class's own are
# 10pt, 11pt, and 12pt, and another, such as 13.5pt, is set with
# KOMA-Script's scrextend.
fontsize: 12pt
papersize: letter
geometry:
  - left=1in
  - right=1in
  - top=0.8in
  - bottom=0.8in
  # The page number, and the footer setting under it, in the bottom
  # margin: the number this far under the text.
  - footskip=0.3in

# Lines 1.5 times the type's size apart, as OpenStax sets them: 1.25 times
# the book class's own spacing, which is about 1.2 times the type's size.
linestretch: 1.25

# Ragged right, as OpenStax sets its text, and footnotes and captions
# with it, breaking no word at a line's end. TextbookImprover's own
# setting, not Pandoc's: false justifies them, as LaTeX does by itself.
ragged-right: true

# Links in a blue told from the text by its color: 3.3:1 against the
# text's black, as WCAG's G183 asks of a link known by its color alone,
# and 6.4:1 against the page, over the 4.5:1 WCAG 1.4.3 asks of text.
# oerlink is #005AC8, which the build defines unless the book's own LaTeX
# defines a color of that name. Pandoc's own colors are a dark red and a
# pure blue, 2.4:1 against black. The contents' entries, every one a
# link, are in the text's black (toccolor). colorlinks: false gives every
# link in the text's color, as the page had them before.
colorlinks: true
linkcolor: oerlink
urlcolor: oerlink
citecolor: oerlink
filecolor: oerlink
toccolor: black

# The faces: the text in IBM Plex Serif, sans-serif and monospaced type
# in IBM Plex Sans and Mono, and formulas in IBM Plex Math, where TeX has
# them (TeX Live's plex package), and in Latin Modern, with a warning,
# where it hasn't. A face named here sets its family instead: mainfont,
# sansfont, monofont, or mathfont; mainfont with no mathfont sets
# formulas in Latin Modern Math (docs/configuration.md, "The faces").

# WCAG 1.4.8 (AAA) asks for lines of no more than 80 characters, and for
# lines and paragraphs further apart than this page sets them, footnotes
# and captions too: TextbookImprover's bin/pdf-layout-wcag-aaa.yaml is a
# page that gives them, for a longer book (docs/configuration.md, "The
# PDF's page").
```

To change the page for one book, copy the file into the project's folder, change what you like, and name the copy in `conversion.yaml`:

```yaml
# in conversion.yaml
defaults:
  pdf:
    metadata: pdf-layout.yaml
```

A field the copy leaves out keeps the default's value, so a copy can be as short as the one line it changes (`fontsize: 13.5pt`), and a metadata file a book already has, a `_preamble.md` say, changes the page the same way. A file whose own LaTeX sets the margins or the line spacing, loading geometry or setspace in its `header-includes`, or setting `\linespread`, keeps them: the default's `geometry` or `linestretch` gives way. `ragged-right`, `wcag-aaa`, `underline-links`, `paragraph-space`, and `note-spacing` are TextbookImprover's own; the others are [Pandoc's variables for LaTeX](https://pandoc.org/MANUAL.html#variables-for-latex), and any other of those can go in the file too (`documentclass`, `mainfont`, `header-includes`), though a build below `--trust-latex yes` takes only those on its page list ([below](#a-page-file-below---trust-latex-yes)). An empty list clears a field: `geometry: []` gives the class's own margins. A type size or a paper given as a class option, `classoption: [11pt, a4paper]`, replaces the default's `fontsize` or `papersize`, as either field would. These four lines give the book class's own page, Pandoc's default, 10-point type, justified, in the class's margins, but for the contents, which leave room for a page number of four digits ([PDF](formats.md#pdf)):

```yaml
fontsize: 10pt
geometry: []
linestretch: 1
ragged-right: false
```

Pandoc reads the file, and Pandoc 3.13 reads it as YAML 1.2, its changelog says: a setting that's on or off is `true` or `false`, and `yes`, `no`, `on`, and `off` are words, which Pandoc's template takes as set, so `toc: no` gives a contents page and `colorlinks: no` colored links, where an older Pandoc read the four as true and false (measured with 3.12.1 and 3.13). `ragged-right`, which TextbookImprover reads itself, takes `no` and `off` as false with either. A key given twice stops the build, Pandoc saying which and where, where 3.12.1 warned and used the last.

- **Type size.** The book class has 10, 11, and 12 points; another size, `13.5pt` or `14pt`, is set by KOMA-Script's scrextend ([installation](installation.md#what-each-is-for)), with the class's other type sizes and its spacing at that size: a list's spacing and indents, and the space between paragraphs, are what the class and parskip give them at their own sizes. A class other than `book`, `report`, or `article`, which `documentclass` can name, is given `fontsize` as its own option.
- **Ragged right** reaches footnotes and captions as well as the text, which LaTeX would set justified whatever the text around them is, and it turns off microtype's font expansion, which justifies a line by drawing its letters a little narrower or wider and which a ragged line doesn't need. `false` justifies them all, as LaTeX does by itself, breaking a word where it must.
- **Links** are blue, `#005AC8`, which the file names `oerlink`: 3.3:1 against the text's black, over the 3:1 that WCAG's technique [G183](https://www.w3.org/WAI/WCAG22/Techniques/general/G183) asks of a link told from the text around it by its color alone, and 6.4:1 against the page, over the 4.5:1 that 1.4.3 asks of text. That's a link within the book, one out of it, and a note's mark. Pandoc's own colors, which `colorlinks: true` gives alone, are a dark red for a link within the book and pure blue for one out of it, 2.4:1 against black. The contents' entries, each a link, are in the text's black (`toccolor`), on a contents page `project.contents` places (`generate: toc`) as on Pandoc's own. `colorlinks: false` gives every link in the text's color, as the page had them before. The build defines `oerlink` where links are colored, unless the file's own LaTeX defines a color of that name first. No color has both the 7:1 against white that 1.4.6 (AAA) asks of text and 3:1 against black text, so a link held to 1.4.6 needs a cue besides its color: the page for 1.4.8, [below](#wcag-148-aaa), has its links in a darker blue, and underlined. `underline-links: true` underlines them on any page.
- **A LaTeX book** keeps its own layout: its PDF from its pages has the type size, paper, margins, and line spacing its preamble gives, or the class's own page where it gives none ([LaTeX sources](latex.md#the-pdf-target)). A metadata file still changes that a field at a time. A PDF built from the book's own LaTeX is the author's.
- **A face** the file names, `mainfont` for the text, say, has the fallback fonts the default's faces have, for a character it lacks: Latin Modern Math, and DejaVu Sans, New Computer Modern's math font, and Noto Emoji where they're installed. A sans-serif face, the `sansfont` and a `mainfont` whose name says Sans (`NotoSans`, `IBM Plex Sans`), has DejaVu Sans and New Computer Modern Sans first where they're installed, so a symbol it lacks is drawn sans-serif, not in Latin Modern Math's serif design; a face named otherwise (Arial, say) has the serif order. The `monofont` has DejaVu Sans Mono and New Computer Modern Mono first, so a symbol it lacks, IBM Plex Mono's Greek say, takes a character's width and a block of code keeps its columns. A file that gives a face fallbacks of its own (Pandoc's `mainfontfallback`, say) keeps them. A face the file names that isn't installed stops the build, and the run names it, where the default's give way to Latin Modern ([the faces](#the-faces), below). Named by its family, a face can be matched by another of its weights where only some are installed, without a word, as Debian's and Ubuntu's TeX Live has Noto Sans Medium and not its Regular, which `fonts-noto-core` has; named by its files, as an OpenStax book's is (`mainfont: NotoSans`, with `Extension=.ttf`, `UprightFont=*-Regular`, `BoldFont=*-Bold`, `ItalicFont=*-Italic`, and `BoldItalicFont=*-BoldItalic` in `mainfontoptions`), it can't.
- **An OpenStax book** gets a copy of the file in its folder from `unpack-cnx.py`, named in its `conversion.yaml`, on A4 for the two Polish books OpenStax prints on it, and with its text in its design's face, IBM Plex Serif, IBM Plex Sans, or Noto Sans, named by its files ([A CNXML book as the source](cnx-input.md#typefaces)). A copy keeps the values it was made with, whatever the default becomes.

#### A page file below `--trust-latex yes`

A build below `--trust-latex yes`, as a build from a project archive is unless told otherwise ([How far a book's LaTeX is trusted](layout.md#how-far-a-books-latex-is-trusted)), takes the file at `onlysafe` only where every field in it is on the page list below and its value is of the field's form, and refuses it whole otherwise, naming each field it refuses, the PDF unbuilt. Pandoc reads a field's value as Markdown, where `\foo{...}` is raw LaTeX the template writes into the preamble as it stands, and `header-includes` is LaTeX outright, so a value is taken only where it's `true` or `false`, or plain words, nothing Pandoc's reading makes of it but words and the spaces between them, which no form lets hold a backslash, a brace, a bracket, a comma, or a `%`. The value is read as the build reads it, and the build reads the file once, so what it takes is what was checked. The list (`lib/latextrust.py`'s `PAGE_FIELDS`):

- `fontsize`, a size in points from 8 to 20 (`12pt`, `13.5pt`); `papersize`, `letter`, `a4`, `a5`, `b5`, `legal`, or `executive`; and `linestretch`, a number from 1 to 3.
- `geometry`, a list of `key=length`, the key one of geometry's margins and spaces (`left`, `right`, `top`, `bottom`, `inner`, `outer`, `margin`, `hmargin`, `vmargin`, `footskip`, `headsep`, `headheight`, `bindingoffset`, `marginparwidth`, and `marginparsep`) and the length a number with a unit (`pt`, `mm`, `cm`, `in`, `bp`, or `pc`) of at most 3 inches, or an empty list.
- `ragged-right`, `wcag-aaa`, `colorlinks`, and `underline-links`, `true` or `false`, `ragged-right` taking `no` and `off` too; and `linkcolor`, `urlcolor`, `citecolor`, `filecolor`, and `toccolor`, a color's name, letters and digits, as xcolor knows it or as TextbookImprover defines `oerlink` and `oerlinkaaa`.
- `mainfont`, `sansfont`, `monofont`, and `mathfont`, a face by its family, words of letters and digits with a space or a hyphen between two (`TeX Gyre Pagella`, `IBM Plex Sans`), any family TeX or the system has, or one of the faces TextbookImprover names by their files, as an OpenStax book's copy does (`IBMPlexSerif`, `IBMPlexSans`, `IBMPlexMono`, `NotoSans`, `IBMPlexMath-Regular.otf`, and `NotoSansMath-Regular.ttf`); and `mainfontoptions` and its kin beside a face named by its files, items from `Extension=.otf`, `Extension=.ttf`, `UprightFont=*-Regular`, `BoldFont=*-Bold`, `ItalicFont=*-Italic`, and `BoldItalicFont=*-BoldItalic`. Never a `Path`: a face is found where TeX finds its own, in TeX's trees and the fonts the system lists, never in a folder of the book's, and each run's list of fonts is its own ([TeX's variable tree](layout.md#texs-variable-tree)), so no face an earlier run or a copied folder left stands in for it.
- `paragraph-space`, the space between paragraphs, a length as `geometry`'s are, or in ems or exes (`1em`), of at most 3 inches with an em counted at 20 points; and `note-spacing`, footnotes' and captions' line spacing, a number from 1 to 3. Both are TextbookImprover's own, which the page for WCAG 1.4.8 sets ([below](#wcag-148-aaa)), written by the build as LaTeX from a value held to its form at every level.

The default page, the page for WCAG 1.4.8, and every copy `unpack-cnx.py` writes hold nothing else, so a book whose file is a copy of one builds its PDF from its archive, and its build replicates, at `onlysafe`; a copy with a field of another kind added, a `title` or `header-includes`, is built at `yes`. At `onlymath` the file is refused whole, and so is a `pdf.template` at every level below `yes`.

#### The faces

The default's faces are IBM Plex's: Plex Serif for the text, and in its bold for the headings; Plex Sans and Plex Mono for sans-serif and monospaced type, code among it; and IBM Plex Math for formulas, whose letters are Plex Serif's. They're chosen for a reader with low vision. Of a typeface's features, size has the best support in research on reading, measured as the height of a small letter ([Legge and Bigelow, 2011](https://legge.dl8.umn.edu/sites/legge.psych.umn.edu/files/2020-08/Legge%20Bigelow%202011%20Does%20size%20matter%20for%20reading%3F%20A%20review%20of%20findings%20from%20vision%20science%20and%20typography.pdf)): at 12 points, an x is 2.18 mm tall in Plex Serif, over the 2 mm the UK Association for Accessible Formats gives for 12-point clear print ([UKAAF, 2024](https://www.ukaaf.org/wp-content/uploads/2024/12/G003-UKAAF-Creating-clear-print-and-large-print-documents-v4.pdf)), where it's 1.82 mm in Latin Modern, TeX's own design, the default's face before. Of the nine serif faces tried that TeX Live has with a math font made to match, Plex Serif's small letters are the largest. Its thinnest strokes are two and a half times as thick as Latin Modern's, whose thinnest are a third of a pixel wide at 12 points and 100% zoom. And it draws every Greek and Cyrillic letter itself, and each of 16 symbols books use as text, μ, ≤, ≈, and ∞ among them, where Latin Modern has half the Greek, none of the Cyrillic, and half the symbols, the rest drawn from the fallback fonts, in other designs. What it costs is length: its letters are wider, so a full line holds about 81 characters where Latin Modern's held 88, and a book is about 6 percent longer, *Introduction to Sociology 3e* 1,032 pages where it was 975.

Code is in Plex Mono at the text's size: Pandoc's template scales every face but the text's to the text face's small letters, and Plex Mono's are as tall as Plex Serif's. A line of the default page holds 65 characters of code at 12 points, and a block of code with a longer line is set smaller to fit it, as a table too wide for its line is ([PDF](formats.md#pdf)): to three quarters of its size at least, where a line holds 86, and a block with a line too long even then is set at three quarters, its lines too long for their line wrapped, so that no code runs into the margin. `code_wrap` sets how far a block is set smaller first, from 0.5 to 1 of its size: `code_wrap: 1` wraps every line too long for its line at the code's own size ([Conversion settings](conversion-settings.md)). Beside a face the file names for the text, Plex Mono is scaled to that face's small letters.

A face the file names sets its family in place of the default's, and one for sans-serif type, code, or formulas is scaled to the height of the text face's small letters, Plex Serif's where the file names no face for the text, as Pandoc's template scales it, unless its options give it a `Scale` of their own. The formulas are in Plex Math only where the file names no face for the text and none for formulas, since Plex Math's letters are Plex Serif's: a file that names a face for the text alone gets Latin Modern Math, unicode-math's own, which Pandoc's template scales to the text's small letters. A math font the file names that TeX lacks, or that has no math table (OpenType's MATH, which LaTeX sets a formula by), gives way to Latin Modern Math too, and the run warns, saying which and how to fix it, where LaTeX had stopped on a font TeX lacked; the LaTeX a `latex` target writes does the same when it's built. A math font whose `mathfontoptions` give a `Path`, a font file in the book's own folder, say (`Path=fonts/`, the folder among the part's sources in a project laid out with `src/`), is looked for as that file, its path and name run together, as fontspec runs them together to load it. A face's name, its options, and its fallbacks are written into fontspec's commands as the file gives them, so a file or a folder named with an underscore, as a downloaded face's often are (`Path=fonts/Open_Sans/static/`), is found, where Pandoc's writer had made it `\_` and LaTeX had stopped ("Missing \begin{document}"); a brace in an option is as written too (`RawFeature={+smcp}`), where the writer had made it `\{`; and an apostrophe, two or three hyphens, and three periods are as typed, where Pandoc's reading of the file had made them typographer's marks. An OpenStax book in Noto Sans names Noto Sans Math, which needs its version 3.000 ([Installation](installation.md#noto-sans-math)). Where the file's own LaTeX sets a math font, as `\setmathfont[range=\mathcal]{latinmodern-math.otf}` in `header-includes` sets script capitals from Latin Modern Math, the faces are set ahead of the file's LaTeX, since unicode-math takes a range only after the main math font; set after it, they had stopped LaTeX ("No main maths font has been set up yet") or lost the range.

**A face with a STAT table that isn't a variable font** is embedded in the PDF from its own file, as any face is. A variable font is one whose weight or width can be set anywhere along its axes, and its STAT table names them; a face made from one, at one weight, can keep the table, as Noto Sans 2.008's regular and bold do, and TeX Live's Josefin Sans, but not TeX Live's own Noto Sans (2.005) or IBM Plex. luaotfload, which loads a face for LuaLaTeX, takes any face with the table for a variable font, and such a face had been embedded from luaotfload's own copy of its outlines: without its hinting, which keeps small type crisp on a screen, each accented letter drawn as one shape rather than from a letter and an accent, and the letter's and accent's own glyphs, which the PDF's font still holds, filled with others of the face's. Acrobat said it couldn't extract *Introductory Business Statistics 2e*'s Noto Sans so ("Some characters may not display or print correctly"), and didn't name its italics, embedded from their files; built with the setting, the PDF opens in Acrobat without the message. What Acrobat couldn't extract was the space, which a tagged PDF draws between words: luaotfload's copy gives a glyph with nothing to draw an outline of no contours, where a font gives it none, and the book opened without the message with only those emptied, the hinting, the accented letters, and their parts as they were. A variable font is still embedded from luaotfload's copy, without its hinting, but with its empty glyphs written as a font writes them. The setting goes ahead of the faces in a copy of Pandoc's own LaTeX template, since luaotfload settles how a face is embedded as it first loads it, and the template can load one where it sets the faces, before a `header-includes`; where Pandoc's template hasn't the line it goes before, the run warns, and such a face is embedded as before. A deck's PDF has it too, ahead of a deck's own LaTeX, and so does a LaTeX book's tagged copy, just after `\DocumentMetadata`, before its class ([LaTeX sources](latex.md#the-source-target)).

**A variable font whose outlines are CFF2**, the form a variable font with PostScript's outlines takes (Adobe's are, as `SourceSerif4Variable-Roman.otf`; Google's are TrueType), is embedded with its glyphs drawn. luaotfload keeps no outline of some such faces (it stopped on Source Serif 4's), and a page set in one showed no text at all, though its text could still be copied. Such a face's glyphs are written as luaotfload's HarfBuzz mode writes them (`Renderer=HarfBuzz`), each ending as a CFF glyph must, which that mode had left off every glyph of such a face. That mode reads a face with more than one axis wrongly, so its letters aren't drawn at the weight or optical size asked for (Source Serif 4's regular and bold were both drawn as its regular at its smallest optical size), and the run warns where it writes one, naming it: the face's TrueType version (`SourceSerif4Variable-Roman.ttf`), or its static faces, are drawn as they should be. A face with one axis is drawn at the weight, or the named instance, asked for.

**Where TeX lacks Plex**, or any one of the 13 files the default's faces take, the book is set in Latin Modern, as it was before, and the run warns, naming a file LaTeX couldn't find and the package that has them all, TeX Live's `plex` ([installation](installation.md#what-each-is-for)): `tlmgr install plex` for TinyTeX or TeX Live from tug.org, and `sudo apt install texlive-fonts-extra` for Debian's or Ubuntu's texlive packages. A family the file names keeps its face, and only those it doesn't name give way. The LaTeX a `latex` target writes does the same when it's built, LaTeX's log saying so. To keep Latin Modern without the warning, name its faces in the file: `mainfont: Latin Modern Roman`, `sansfont: Latin Modern Sans`, `monofont: Latin Modern Mono`, and `mathfont: Latin Modern Math`. On the page for WCAG 1.4.8 (AAA), below, which Latin Modern's lines are too long for at its size, the warning says the PDF no longer meets the criterion and names the size that would.

#### WCAG 1.4.8 (AAA)

[Visual Presentation](https://www.w3.org/WAI/WCAG22/Understanding/visual-presentation.html) asks for five things a reader can have of a block of text, and lets the means be the reader's own PDF viewer ("the mechanism can be provided by the browser or other user agent"). Two are a viewer's whatever the page: colors the reader chooses, and text enlarged to twice its size without scrolling sideways, as a viewer's reflow of a tagged PDF gives it. The default page gives a third, text that isn't justified, and lines space-and-a-half apart, and misses the rest: its lines average about 81 characters in IBM Plex Serif, spaces counted, where the criterion asks for no more than 80 (Latin Modern's average 88), and its paragraphs are closer together than it asks, its footnotes' and captions' lines too. `bin/pdf-layout-wcag-aaa.yaml` is a page that gives them, for a book that's to meet the criterion, and a book on it is longer: *Introduction to Sociology 3e* runs to 1,139 pages on it in Plex, where the default gives it 1,032. It's the default page with four changes, below. Copy it into a project's folder and name the copy in `conversion.yaml`, as with a copy of the default, or copy it over `bin/pdf-layout.yaml` to make it every book's page:

```yaml
# A page for a book whose PDF is to meet WCAG 1.4.8, Visual Presentation
# (AAA): the PDF target's default page (bin/pdf-layout.yaml) with larger
# type, paragraphs further apart, and footnotes and captions spaced as
# the text is, which makes a book about 10 percent longer. To use it for
# a book, copy it into the project's folder and name the copy in
# conversion.yaml (defaults: pdf: metadata: pdf-layout-wcag-aaa.yaml); to
# make it every book's page, copy it over bin/pdf-layout.yaml.
# docs/configuration.md, "The PDF's page", says what each setting gives.

# Lines of no more than 80 characters, on average: 12.5-point type in
# OpenStax's margins holds about 77 to a full line in IBM Plex Serif,
# the default's face. Latin Modern holds more to a line at a size: a book
# set in it, as the default is where TeX lacks Plex, or as a book's own
# file can name it, needs 13.5-point type (fontsize: 13.5pt), about 78
# to a full line.
fontsize: 12.5pt
papersize: letter
geometry:
  - left=1in
  - right=1in
  - top=0.8in
  - bottom=0.8in
  - footskip=0.3in

# Lines space-and-a-half apart, 1.5 times the type's size, as W3C's
# technique for the criterion (C21) measures it: 1.25 times the book
# class's own spacing, which is about 1.2 times the type's size.
linestretch: 1.25

# Text not justified.
ragged-right: true

# Links in a darker blue than the default's, and underlined; the
# contents in black. oerlinkaaa is #0050B4, which the build defines: it
# has 7.5:1 against the page, over the 7:1 WCAG 1.4.6 (AAA) asks of text,
# where the default's blue has 6.4:1. No color has both that and 3:1
# against black text, which a link known by its color alone needs, so
# the links are underlined too (underline-links, TextbookImprover's own).
colorlinks: true
linkcolor: oerlinkaaa
urlcolor: oerlinkaaa
citecolor: oerlinkaaa
filecolor: oerlinkaaa
toccolor: black
underline-links: true

# TextbookImprover's own: the page is meant to meet the criterion, so a
# book's build on it measures the text's full lines as they're set and
# warns where they average more than 80 characters, as a face that holds
# more to a line at this size can make them: Latin Modern, which the
# default gives way to where TeX lacks IBM Plex, holds about 84.
wcag-aaa: true

# Paragraphs 2.5 times the type's size apart, from the top of one
# paragraph's last line to the top of the next one's first, a space of
# 1em between them at this line spacing (paragraph-space). And footnotes
# and captions spaced as the text is, 1.5 times their type's size, where
# setspace and the caption package would set them single-spaced
# (note-spacing). Both are TextbookImprover's own, which the build writes
# as LaTeX itself, as it does underline-links, so the page holds none, and
# a copy of it is taken below --trust-latex yes.
paragraph-space: 1em
note-spacing: 1.25
```

- **Lines of no more than 80 characters**, which W3C's technique for it reads as an average ([C20](https://www.w3.org/WAI/WCAG22/Techniques/css/C20)): 12.5-point type, whose full lines average about 77 in IBM Plex Serif (73 to 81, at the 10th and 90th percentiles), where the default's average 81 (77 to 85), spaces counted, in *Introduction to Sociology 3e*'s section 1.3 and *College Algebra 2e*'s. Latin Modern's letters are narrower, and a full line of it averages 78 at 13.5 points and 88 at 12: a book set in it, as the default is where TeX lacks Plex, needs `fontsize: 13.5pt`, as the page's comment says. The page says it's meant to meet the criterion (`wcag-aaa: true`), so a book's build on it measures the text's full lines as LaTeX sets them, the lines of a paragraph but its last, in the text's own face and width, not a line a line break ends, as a poem's are, and, where it has 20 such lines at least, warns where they average more than 80 characters, naming the type size, to the half point above, at which they'd hold no more: a book in Latin Modern at 12.5 points, whose full lines hold about 84 (86 in the PDF suite's book), is warned of whether TeX lacked Plex (where the warning of the fallback says so) or the book's own file named Latin Modern. A book whose lines hold no more than 80 gets no word of it. Larger type serves a reader with low vision too, but gives a wide table fewer characters' room: in Latin Modern, the default's face when this page was made, *Introductory Business Statistics 2e* had 81 lines that ran into the margin at 13.5 points, where the default gave it 54. Side margins of 1.1 inches with 12-point type would meet the criterion too, about 78 a line (73 to 82), the text then 0.2 inch narrower than the 6.5 inches OpenStax's tables were made for (`geometry: [left=1.1in, right=1.1in, top=0.8in, bottom=0.8in, footskip=0.3in]`). The two sections, 33 pages on the default page, are 36 on this one, 40 on it in 13.5-point type, and 34 on the default page with the wider margins.
- **Lines space-and-a-half apart**, which W3C's technique for line spacing ([C21](https://www.w3.org/WAI/WCAG22/Techniques/css/C21)) measures from the type's size: the default's lines, 1.5 times the type's size apart, are space-and-a-half already, and the page keeps them.
- **Paragraphs further apart than lines**: "paragraph spacing is at least 1.5 times larger than the line spacing", which W3C's explanation of the criterion measures from the top of one paragraph's last line to the top of the next one's first, 250% of single spacing. Measured from the type's size instead, as C21 measures lines, that's 2.5 times the type's size, a space of 1em between paragraphs at this line spacing (`paragraph-space: 1em`, which the build writes as `\setlength{\parskip}{1em plus 2pt}`, stretching as parskip's space does). The default's paragraphs are 2.1 times the type's size apart, half the class's line apart as parskip sets them (OpenStax's are 2.2).
- **Footnotes and captions spaced as the text is.** setspace sets a footnote single-spaced, 1.2 times its type's size, whatever `linestretch` says, and the caption package does the same to a caption in a book with a table, which every OpenStax book has. `note-spacing: 1.25` gives them the text's spacing, 1.5 times their type's size, which the build writes as setspace's `\SetSinglespace{1.25}`.
- **Links a reader needn't see in color to find.** That isn't 1.4.8's, but another AAA criterion's, 1.4.6 ([Contrast (Enhanced)](https://www.w3.org/WAI/WCAG22/Understanding/contrast-enhanced.html)), which asks 7:1 of text against the page. The links are `#0050B4`, which the file names `oerlinkaaa` and the build defines as it does `oerlink`: 7.5:1 against the page, and 2.8:1 against the text's black, too little for a link known by its color alone. So they're underlined (`underline-links: true`), in the link's color, across a line's end, in a note, a caption, and a table's cell, the second cue WCAG's technique [G182](https://www.w3.org/WAI/WCAG22/Techniques/general/G182) asks for. A note's mark isn't, being told from the text by its place above the line, nor a contents page's entry, nor a picture that's a link. The page's links alone are meant to meet 1.4.6: a book's own colors, highlighted code's, and a picture's are as they are on the default page.

A book's own `pdf.metadata` file changes this page as it does the default, a setting at a time. The page holds no LaTeX, its spacing and its links' lines set by three fields of TextbookImprover's own, so a copy of it is taken below `--trust-latex yes` ([The PDF's page](#the-pdfs-page)), and a file of a book's own that sets `header-includes`, with this page copied over `bin/pdf-layout.yaml`, keeps the page's spacing, where it had replaced the page's two lines of LaTeX. An OpenStax book's own file names its face ([A CNXML book as the source](cnx-input.md#typefaces)), which the page leaves to the default's: to put such a book on this page, make the page's changes in the book's file, or add its face's lines to a copy of the page.

Only the criterion's own words are normative, and they don't say what space-and-a-half is measured from. The technique, one of the criterion's [sufficient techniques](https://www.w3.org/WAI/WCAG22/Understanding/visual-presentation.html#techniques), measures from the type's size, and W3C says of a sufficient technique that [using it meets the criterion](https://www.w3.org/WAI/WCAG22/Understanding/understanding-techniques). Its explanation of the criterion measures from single spacing instead, "the default spacing for the font", which LaTeX makes 1.2 times the type's size, so that space-and-a-half is 1.8 times the type's size and paragraphs 3 times it apart. That reading needs `linestretch: 1.5`, `paragraph-space: 1.2em`, and `note-spacing: 1.5`, and made *Introduction to Sociology 3e* 1,408 pages in Latin Modern.

### A book's own template and stylesheet

A run reads none of Pandoc's data folders: not its user data folder (`~/.local/share/pandoc`, or `~/.pandoc`), and not the folders Pandoc 3.14's `PANDOC_DATA_DIRS` names. A template, stylesheet, reference document, or `init.lua` kept there would change a book on one machine and not on another, so every call to Pandoc names an empty folder of its own as its data folder, and the variable is taken out of the run's environment. Where one of those folders holds a file a setting below would take, the run says so, and names the setting.

A book's own files are named in `conversion.yaml` instead, kept with its configuration, where a copy of the project's folder carries them:

```yaml
# in conversion.yaml
targets:
  html:
    format: html
    html:
      template: templates/page.html   # in place of Pandoc's HTML template
      css: templates/page.css         # after TextbookImprover's stylesheet
  word:
    format: docx
    docx:
      reference_doc: templates/reference.docx
  epub:
    format: epub3
    epub:
      css: templates/epub.css         # last in the EPUB's stylesheet
  pdf:
    format: pdf
    pdf:
      template: templates/book.latex  # the PDF's, and a latex target's master
```

Each is a path from the project's top, where the file is kept, or in a folder of its own there ([What you keep](layout.md#what-you-keep)). A full path stops the run, as does a path that leads out of the project, and a file that doesn't exist. So does a template or reference document among a part's sources with a source's extension (`page.html` or `reference.docx` at the top of `src/book/`, or in its pass-through folder), since the run would read it as a page of the book: keep it at the project's top or in a folder of its own there, such as `templates/`. And so does a reference document a part of which declares a document type (`<!DOCTYPE`), which neither Word nor PowerPoint writes, since Pandoc's writer would put the entities it declares in the files it writes, or copy the part to them as it is, a header, a font, or a picture. An SVG picture may have the document type a drawing program writes, which only says which SVG it is; one that declares an entity stops the run, so save the drawing as a plain SVG or a PNG. A reference document that can't be read as a zip, or a part of which holds more than the zip says, stops the run too, and so does one whose parts unpack to more than a run reads of one, 256 MB in all unless `--max-document-size` gives another ([What a run may use](layout.md#what-a-run-may-use)). A Word reference document is read before anything is converted, and Pandoc is given a copy of either that the run writes from the parts it read.

Start a template from Pandoc's own, as the Pandoc in use prints it: `pandoc -D html5` or `pandoc -D latex`. Keep the variables it fills and the partials it names, since the run puts its stylesheet, a page's header and footer, its menu, the PDF's tagging, and the fonts through them. A partial the template names is read from beside it before Pandoc's own. The run adds its font setting before a LaTeX template's `$fonts.latex()$` line, as it does to Pandoc's, and warns where there's no such line. Most changes to a PDF are smaller in its `pdf.metadata` file ([The PDF's page](#the-pdfs-page)) than in a template of the book's own. Start a Word reference document from Pandoc's too, so that every style Pandoc uses is in it: `pandoc -o custom-reference.docx --print-default-data-file reference.docx`, and change its styles in Word. A deck's look has its own setting, `slides.reference_doc`.

### Headings that skip a level

```yaml
# in conversion.yaml
defaults:
  heading_levels: source    # outline, the default, closes the gaps
```

A heading more than one level below the heading before it skips a level: a screen reader's list of headings, and an EPUB's or a PDF's outline, have a gap there. WCAG's technique for headings asks for headings "properly nested", an `h2` followed by an `h2` or an `h3` ([G141](https://www.w3.org/WAI/WCAG22/Techniques/general/G141), advisory under 1.3.1), and the Nu checker reports a skip as an error. Sites skip levels for the look of a heading's size: LibreTexts sets the legend of each Example, Exercise, or Note box as an `h5`, and a Solution under it as an `h6`, under sections that are `h2`s and `h3`s, and *A Data-Centric Introduction to Computing* (DCIC) sets a page's sections at the third level under its title.

With `heading_levels: outline`, the default, the run lifts each such heading to one level below the heading it's under, and what's under it with it, so nothing skips and every heading keeps its place in the outline. A heading's parent is the nearest heading before it at a shallower level in the source; a page's title, which every output shows as its H1, is above them all, so a page's first headings are H2 at the deepest. A heading that skips nothing keeps its level, and none goes deeper. The run says how many headings it moved, on how many pages, and the first. With `source`, every heading keeps the source's level, and the output check names each skip (`heading-skips-level`).

The headings move in the pages the run writes, and so in every target and in a `markdown` target's copy; a Word file's own copy (`format: source`) keeps its styles. A deck's headings are its slides and sections, and keep their levels. A page cut at its headings (`pages.split_level`) is cut after they've moved, so a page's sections set a level too deep are cut where they now are.

Verified here: on *Instrumental Analysis*, the 136 headings the output check found skipping a level, and the Nu checker's 68 errors, were all box legends and solutions, and none is left (the run moved 139 headings on 45 pages, a solution under its legend among them); the convert suite checks a page with a title and one without, a box's legend, and `source`.

### Caption labels

```yaml
# in conversion.yaml
defaults:
  captions:
    table_prefixes: [Table, Figure, Exhibit]
    figure_prefixes: [Figure]
```

The words that introduce a caption. One book in the test corpus labels every table `Figure 1.1`, and with the default of `Table` alone those tables got no caption. Listing `Figure` under `table_prefixes` is safe: which rule applies is decided by what the table contains, not by the word.

### Shared files

```yaml
# in packaging.yaml
defaults:
  common_files:
    - shared/banner.png
    - shared/course.css
```

Files used by more than one page. They are declared once in a `common_files` resource that every page depends on, instead of being repeated in each page's file list. Each is named by its path in the folder the pages are in (`output/html/`, for the `html` target), and has to be in it: a package holds what's in that folder, and one that names a file outside it, here or in a page, stops the packager.

Files a page references on its own are found automatically and don't belong here. This list is for files you want shared, and for anything reached from the header or footer — the page scan sees those on every page and can't attribute them to one.

Common Cartridge `<dependency>` support varies between systems. Test a small cartridge before relying on it; removing `common_files` falls back to per-page entries.

### Spacer images

Word documents often use a tiny transparent GIF as a bullet. One book in the test corpus had 274 of them across 487 images.

```yaml
# in conversion.yaml
defaults:
  images:
    spacer_below: 0.3       # inches; anything narrower is a spacer, 0 disables
    strip_spacer: true      # true removes them, false marks them decorative
```

What the rule did is recorded in `output/reports/<part>/spacer-images.csv`. With the rule off, suspected spacers are still counted and reported so the setting is discoverable. Images with no readable width can't be judged and are reported separately.

```yaml
# in conversion.yaml
defaults:
  images:
    alt_max_chars: 120
```

Alt text longer than this is reported for shortening. It's a length at which a short equivalent has become a long description, and long descriptions belong in the prose where every reader gets them. Raising it silences the report rather than fixing anything.

### Images larger than they're shown

```yaml
# in conversion.yaml
defaults:
  images:
    compress: screen   # print, screen, or small; none, the default, keeps every image as it is
```

A web page often holds an image much larger than it shows it and leaves the browser to scale it down. *Instrumental Analysis* on LibreTexts shows a photograph 2,150 pixels wide at 180, and 442 of its 483 images are wider in pixels than they're shown, 173 of them more than twice as wide. Every output carries an image whole, so an EPUB, a Word file, or a PDF of such a book weighs what all its originals do: that book's images come to 145 MB, its EPUB was 142 MB, and its zip of Word files 155 MB. A photograph's file can also be larger than its pixels need: OpenStax saved 87 of *Principles of Marketing*'s 110 photographs, JPEGs, at quality 99, the most JPEG has but 100, and the 110 weigh 47.9 MB of its images' 59.6; written again at quality 90, they're 22.9 MB.

**Three levels.** `images.compress` makes the images smaller at a level, each two things: how many times an image may be as wide, in pixels, as it's shown, which an image wider than that is scaled down to; and the highest quality a JPEG keeps, which one saved at a higher quality is written again at, at its own size where it isn't scaled, as is a JPEG scaled down.

- `print`: 4 times as wide, and quality 90, a JPEG keeping its color at the resolution the original has it, where `screen` and `small` write it at half resolution each way (4:2:0), libjpeg's default. In a PDF on the default page, a copy keeps at least 354 pixels an inch, more than the 300 printing is usually said to want.
- `screen`: 2 times, and quality 85: as sharp as a screen that draws two of its pixels for each CSS pixel shows it, and at least 177 pixels an inch in a PDF.
- `small`: 1 time, and quality 75: the smallest files, as a screen that draws a pixel for each CSS pixel shows the image, at least 89 pixels an inch in a PDF.

Measured on *Principles of Marketing*'s PDF, 61.3 MB with every image whole: 36.3 MB at `print`, 23.9 MB at `screen`, and 13.4 MB at `small`. At `print`, no image is more than 4 times as wide as it's shown, so only the 110 JPEGs change, written again at quality 90 (47.9 MB to 22.9); at `screen`, 87 images are scaled down and the other 88 JPEGs written again (56.4 MB to 14.9); and at `small`, 225 are scaled down (59.5 MB to 6.6). veraPDF finds nothing in any of the three.

`images.downsample` is the first of the two alone, a number: the most times an image may be as wide, in pixels, as the width it's shown at. Set beside a level, it replaces the level's limit, and the level's quality stands, so a number larger than any image is wider than it's shown, 100 say, keeps every image's pixels and writes the level's JPEGs again all the same; with `compress` at `none`, it's the only limit, a JPEG it scales is written at quality 90, or at its own where that's lower, and no other JPEG is written again. At 0, its default, the limit is the level's, or with `none` there's none.

```yaml
defaults:
  images:
    downsample: 3      # 0, the default, leaves the limit to images.compress
```

The `html`, `epub3`, `docx`, `pdf`, `revealjs`, and `pptx` targets carry the smaller copy, a cover's among them ([A cover](#a-cover)). The original stays as it is, and so do the copies that `source`, `markdown`, `asciidoc`, and `latex` targets write, since those are the author's files; so does a LaTeX book's PDF built from its own files (`pdf.from: book`), which sets the images as its LaTeX does. The run says how many images it made smaller, what they weighed before and after, and how many of them were drawings given a palette (below). A copy that comes out larger than its original isn't used, and the run counts those too: mostly an image only a little wider than the limit, whose copy has nearly as many pixels as it has.

At 0 and `none`, the defaults, nothing is made smaller, and when an image is wider than it's shown, or a JPEG saved at a quality over 90, the run says so once, with the widest for its size, the highest quality, and where to read about the settings. *Principles of Marketing* gives:

```
WARNING: 225 image(s) are wider in pixels than the pages show them, 87 of them more than twice as wide, up to 3.4 times (media/MKT_Figure_02_01_003.png, 1939 pixels shown 576 wide), and 110 JPEG(s) are saved at a quality over 90, up to 99; the outputs carry them whole, 59.5 MB in all. images.compress makes them smaller, at a level of print, screen, or small, and images.downsample scales an image down to a set number of times the width it's shown at (docs/configuration.md#images-larger-than-theyre-shown).
```

A target can have values of its own, as with any setting, and one left at the defaults beside others that make images smaller is named in the warning.

**The width an image is shown at** is the one its page gives it, in CSS pixels: its `width`, or, failing that, its `height` and the image's own proportions, in pixels or any length CSS converts to pixels, a percentage being one of the column. An image with neither is shown at its own width. Either way, it's no wider than the column the pages set their text in, 36em in Pandoc's stylesheet, which is 576 pixels at a browser's default text size. With `images.responsive` on, as it is unless turned off, a page keeps no image's height, so an image sized by its height alone is shown at its own width, and measured so. Only an image a page shows as an image is measured, and only a raster one (PNG, JPEG, GIF, WebP, BMP, or TIFF): an SVG has no pixels to spare, an animated GIF or PNG is left whole, and a picture in a page's raw HTML isn't seen.

**Choosing a value.** A CSS pixel is 1/96 of an inch ([CSS Values and Units](https://www.w3.org/TR/css-values-4/#absolute-lengths)), and a high-density screen draws two or three of its own pixels for each one, so 2 serves most screens and 3 the densest. A PDF draws an image no wider than its line, which on the PDF target's default page is 6.5 inches, where the pages' column is 6, and an image its page gives no width at its own size, from its resolution: so a copy keeps at least 89 pixels an inch there for each step of 1, 354 at 4, and more where the PDF draws it narrower. *Principles of Marketing*'s chapter openers, 1,750 pixels wide and drawn across the line, have 269 pixels an inch with every image whole, and 177 at `screen`.

**What a copy keeps.** Its format and its file's name, its color profile, a JPEG's EXIF data, and the size it prints at: its resolution in pixels an inch is scaled with it, in a JPEG's EXIF data as well as its header, since LaTeX and Pandoc's Word writer read it there first, so Word and a PDF set it at the original's size. A JPEG scaled down whose EXIF data has its resolution loses the small preview the data may hold, its thumbnail, which Pillow doesn't write again. It's resampled with a Lanczos filter; a JPEG is written at the level's quality, or at 90 without one, or at its own quality where that's lower, and a PNG or GIF that had a palette gets one again, of at most 256 colors. A PNG copy of a drawing in color gets one too: an original in RGB or RGBA of 4,096 colors or fewer, a drawing's or a chart's flat colors, compresses well, but a copy resampled from it holds thousands of colors along its smoothed edges, which compress worse, so without a palette such a copy can come out larger than its original however small it's scaled. The palette is an adaptive one of 256 colors (median cut, or fast octree for a copy with transparency, an alpha channel or a transparent color, which median cut can't keep). A photograph's copy keeps its colors, since a palette speckles a photograph's smooth shades, and so does a copy of an image in shades of gray. A JPEG's quality is read from its file, from the table it was compressed with, as the quality libjpeg makes that table for: it's the one Pillow saved it at, for each quality from 1 to 100, and the one ImageMagick reports for 109 of *Principles of Marketing*'s 110 JPEGs, one less for the other. Making copies needs [Pillow](https://pillow.readthedocs.io/), Python's imaging library ([Installation](installation.md#requirements)); without it, a run with either setting stops before reading a page and says what to install. The warning at the defaults needs nothing to measure the images, and Pillow to read a JPEG's quality.

**Where the copies go.** The run makes them once for each limit and quality its targets use, in a temporary folder it removes when it's done: an `html` or `revealjs` target copies them beside its pages in the originals' place, and Pandoc, writing an EPUB, a Word file, a PDF, or a deck, finds them before the originals on its [resource path](https://pandoc.org/MANUAL.html#option--resource-path). `build-epub.py` and `build-pdf.py`, run on their own, make their own.

**A photograph stored on its side.** A camera or phone often stores a photograph on its side and records in its EXIF data the turn that shows it upright, its orientation. A browser makes the turn, so an `html` target and an EPUB carry the file as it is. LaTeX, Word, and PowerPoint don't, so a `pdf` target built from the pages, a `docx` target, and a deck's `pdf` and `pptx` targets read a copy with its pixels turned and the orientation left out, made from the smaller copy where there's one and kept in the run's temporary folder; a JPEG's copy is written again at the quality it was saved at. The author's file isn't changed. It needs Python's Pillow: without it the picture is drawn as it's stored. A WebP is left as it's stored in every target, since a browser draws a WebP that way whatever its orientation says. A PowerPoint deck's PDF draws such a picture upright too, as the deck's page does, whatever box the deck gave it; what PowerPoint itself shows wasn't tried. A LaTeX book's own PDF, and a PowerPoint deck's remediated copy, still draw such a picture as it's stored.

Measured here, on *Instrumental Analysis*: at 2, 173 of its 483 images are more than twice as wide as they're shown, and every one was scaled, 130.3 MB to 26.7 MB, 135 of them drawings given a palette. Without the palette, 77 of those drawings' copies had come out larger than their originals and were kept, and the other 58 drawings' copies came to 5.4 MB, where they're 1.5 MB now. Against the same copies in full color, the worst is 42.5 dB (PSNR), and three times its size on screen showed no difference. At 4, 65 of 73 were scaled, 89.2 MB to 34.0 MB, 45 of them drawings, and 8 were kept: two photographs and a diagram of more than 4,096 colors, and five drawings less than five times as wide as they're shown, whose copies have nearly as many pixels as they do. At 2, its EPUB came to 41.6 MB, its zip of Word files 47.0 MB, and its PDF 54.2 MB, where they had been 142, 155, and 165 with every image whole. The suites check that an html target, an EPUB, a Word file, and a PDF carry a copy, that a drawing's copy has a palette, its transparency kept, and a photograph's doesn't, that a JPEG is written at a level's quality, scaled or at its own size, and one saved at a lower quality left as it is, and that the original and a `markdown` target's copy don't change.

### What a picture's file says about its people

A photograph carries more than its picture: a camera's position, its make, model, and serial number, the owner's name, the software and the dates of each edit, and sometimes a thumbnail of the picture before it was cropped. A phone's video says as much, and an action camera's or a drone's can hold where it was for each second. Every output the run writes would carry it to readers byte for byte, so the run takes it out of the pictures, videos, and sounds in each target's folder before it puts the folder in place, at `project.strip_metadata`:

```yaml
project:
  strip_metadata: private              # the default; or bare, or report
  keep_metadata: [timestamps]          # what private keeps besides its own list
```

`private` keeps what a picture's reader or reuser needs: the color profile, the orientation, and the resolution; rights, license, and credit, in EXIF, IPTC, and XMP; the creator; and the description, alt text, and extended description. It takes out the rest: the position, the device and its serial numbers, the owner, the software, the dates taken and modified, thumbnails, maker notes, an edit's history and document IDs, a comment, and anything stored after the picture's end. `keep_metadata` adds a category (`gps`, `software`, `timestamps`, `device`) or an EXIF field by the name exiftool gives it (`Make`, `LensModel`, `OwnerName`, and others the settings' check lists). `bare` keeps only what a picture needs to be drawn as it is, its color profile and orientation. `report` changes nothing.

JPEG, PNG, GIF, and WebP files are stripped where they're written: in an `html` target's folder, inside an EPUB, a Word, PowerPoint, or OpenDocument file, or a cartridge, and as a PDF's JPEG pictures. A JPEG's segments, a PNG's chunks, a GIF's extensions, and a WebP's chunks are dropped or rewritten and the compressed picture copied as it is, so the pixels are the same and a second run gives the same bytes. A Word, PowerPoint, or Excel file in an output loses its own properties' last editor, revision count, dates created, modified, and printed, company, manager, template path, editing time, and application (`timestamps` and `software` keep theirs), its title, subject, language, and creator kept, and at `bare` its creator and description too; its custom properties, comments, and tracked changes are never touched. An OpenDocument file loses its last editor, the printer's name and settings, its editing count and time, its template, its dates (`timestamps` keeps them), and the program that saved it (`software`), its author (`initial-creator`), title, and own properties kept. A PDF copied from the sources, a linked document or a figure in an `html` target say, loses its creator, producer, and dates (`software` and `timestamps` keep them), its XMP but its rights, title, language, and PDF/UA and PDF/A identification, and an editor's private data (Illustrator's, say, which can hold the whole drawing), its title, subject, keywords, and author kept. A PDF the run makes keeps its own information, and loses what LuaTeX copied from a PDF figure in it: the figure's information, file name, XMP, and editor's data. A PDF that holds earlier revisions, which a viewer's Save, a form, or a signature leaves in the file by appending its changes, and which a reader can recover whatever the latest one took out, is written whole at `private` and `bare`, which leaves them out, even where nothing else in it changed, and the report says how many; at `report` it's listed. One whose revisions can't be counted, its cross-references not chaining as they should (a reader repairs them), is written whole too, and said: only a PDF that holds none is left as it was. A PDF that's encrypted or signed is left as it is and listed, with its earlier revisions where it holds any, since a rewrite would break its signature. A Word file a `docx` target writes, and a deck's PowerPoint file, keep their dates, which are the run's moment, not an editor's; a `source` target's copy of an author's file loses them. The part's report, `metadata-stripped.csv` in `output/reports/<part>/`, lists each picture and file, the target, and what was taken out, or at `report` what `private` would take out. A file that can't be read is left as it is and listed, and so is a TIFF, whose tags hold the picture's own layout, the report naming what it says of its camera and software. The run counts the files it took something out of, and warns of the others by name, each with why: encrypted, signed, a TIFF, a video or a sound of a kind that isn't stripped (below), or a PDF where pikepdf isn't installed, which it says how to install; the next run then builds the target again. An XMP packet longer than 4 MB isn't read: it's taken out whole, a picture's or a PDF's, and the report says so. A real packet is a few kilobytes, and reading one costs many times its length, so a file can't make a run read a packet of any size; a PDF's is unpacked no further than 4 MB to find out, where it's stored with no filter or with `/FlateDecode` alone, and one stored any other way is taken out as one that can't be read. The sources aren't touched unless you ask.

**A video and a sound** are stripped in the same places: MP4 and QuickTime files (`.mp4`, `.m4v`, `.m4a`, `.mov`), WebM and Matroska, MP3, Ogg (Vorbis, Opus, and Theora), FLAC, and WAV, beside a page and inside an EPUB, a PowerPoint file, a cartridge, or a zip. `private` keeps what a picture's does and what a player shows: the title, the people who made it, the album and track, the description, the words, the chapters, the language, and rights, license, and credit. It takes out where the file was made (`gps`), the phone, camera, or recorder (`device`), the programs that recorded, edited, and packed it (`software`), and every date (`timestamps`); a camera's track of its positions and readings, with what it holds (`gps`), its timecode (`timestamps`), and a drone's position written as a subtitle for each second (`gps`); and a comment, an owner's name or account, a cover picture, an attached file that isn't a font, the path of the file it was edited from, a program's own data, a name on no list, what an editor left in unused room, and what follows the file's end. `keep_metadata` keeps a category, or by name `Make`, `Model`, `Software`, or `CreateDate`. `bare` keeps what playing it needs and nothing else.

What goes is written over where it was, so nothing in the file moves: its pictures and its sound are the same bytes in the same places, it plays as it did, and it's as long as it was but for what followed its end. Nothing is encoded again, and no other program is used. So what an encoder wrote into the stream itself stays (x264 lists its settings there), and so do what's seen and heard and the words of any other subtitle. An AVI, a Windows Media, an AIFF, an AAC, or an MPEG file isn't stripped, which the run says, with any it can't read; `ffmpeg -i clip.avi -map_metadata -1 -c copy clean.avi` writes a copy without its tags. A video is read in pieces, whatever its length. One made of more than a million things to take out, or whose tags hold more than 64 MB of what stays, is left as it is, which the run says: a camera's or an editor's file has a few dozen.

`convert.py --strip-sources` takes the same out of the part's own files in `src/<part>/`, at `private` and `project.keep_metadata`, or with `--strip-sources=bare` at `bare`: its pictures, its videos and sounds, its Office and OpenDocument files and what's inside them, and its PDFs. Use it once, before you remediate, on a part of your own with no `from` (a part unpacked from an upstream file is refused, since its sources would no longer match the file):

```bash
python3 $T/bin/convert.py --strip-sources
```

Each file is stripped as a copy first, parsed in the sandbox as a run's files are, and only where the copy differs is the original kept in `originals/<part>/`, under its path in the part, and the copy put in its place; a second run finds nothing to take out. Windows' marks of a download beside the files ([A file downloaded on Windows](layout.md#a-file-downloaded-on-windows)) are moved there too. A deck's sidecar keys a picture by its content (`media/<hash>`), which a stripped picture changes, so each such key in the part's sidecars is given the stripped picture's. Every change is a row of `originals/<part>/strip-record.csv`: the date, the file, the member inside it, what went, and the SHA-256 before and after. The run says how many files it changed, then builds from them.

`util/strip-metadata.py` takes the same out of files of your own outside any project, at `private` unless `--level` says otherwise, `--keep` adding what `keep_metadata` adds; `--level report` lists what would go and writes nothing:

```bash
python3 $T/util/strip-metadata.py --level report photos/
python3 $T/util/strip-metadata.py photos/ -o stripped/
python3 $T/util/strip-metadata.py cover.jpg talk.pptx --in-place
```

It reads a file or each file of a folder that the strip reads, no link followed and no name starting with a dot, and strips copies of them in the sandbox, as `--strip-sources` does: `-o` writes a copy of each into a folder, stripped where something went, and never writes over a file that's there; `--in-place` replaces each file that changed by its stripped copy, keeping its permissions. Where neither bubblewrap nor Landlock works, it stops unless `--no-sandbox`; where Landlock stands in, it says so, as a run does. It applies the limits a run gives its programs, `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes`, with a run's defaults, before it reads anything, and leaves a zip, an Office or OpenDocument file among them, whose members would expand past an archive's bounds (16 GB in all, or a large one more than a thousandfold) as it is, saying so; a run's strip of its outputs and `--strip-sources` do the same.

A project's first run, before it's ever packed (no `ti-archive.yaml` at its top, and no build record in `output/`), looks for you: it strips copies of each part's own files at `private`, in the sandbox, a video or a sound read where it is, changing nothing, and where any copy differs it lists each file and what would go in `output/reports/<part>/source-metadata.csv` and names `--strip-sources` in a note, since the sources, and an archive packed from them, keep what every output loses. A part with a `from` isn't looked at. A file whose pictures, videos, sounds, and PDFs unpack to more than 256 MB, and to more than twice the file's own size, stops the run first, saying what to do ([What a run may use](layout.md#what-a-run-may-use)).

### Math

Three repairs, each on unless turned off, and each recorded row by row in `math-repaired.csv` (its kind, the page, and the text before and after).

**An equation's characters.** Word's equation editor lets an author type a character that looks right and means something else, and a screen reader reads the one that's there: the micro sign `µ` for the Greek `μ`, the increment sign `∆` for `Δ`, an en dash for a minus (read as "en dash"), a bar over x written as an en dash or a macron set above it, `ŷ` as one precomposed character rather than y with a hat, a middle dot `·` for the product's dot operator `⋅`, and `H` with a slashed `Ø` for the null hypothesis's `H₀`. Each has one right form, and `math.repair_equations` writes it. Text inside an equation (`\text{}` in TeX, normal or literal text in Word's equation editor) gets `μ` and `Δ`, and a minus sign for an en dash where the text is math: a number's sign (`\text{–1}`), a charge's, a difference (`\text{16 – 2P}`, as the economics textbook, a draft written in Markdown, types its equations), and a text that's the dash alone, with space, is the operator itself. An en dash stays a dash between two letters (a bond, `H–Cl`), between two digits (a range), beside another dash, and in a text set under or over something as its mark (`\underset{\text{–}}{x}`). A `ŷ` or a middle dot in text stays as typed, since text can't hold the command that would replace it. A Word source's `format: source` copy decides its equations' text as Pandoc reads it, runs side by side as one text, so the copy reads back as the page does. The statistics textbook, OpenStax's *Introductory Business Statistics 2e*, has several hundred; some of them (µ, ŷ, Ø) are also characters no math font in LaTeX maps, so its PDF had dropped them.

**Math typed as text.** Some books type math as ordinary text rather than as an equation: italic letters, Greek letters, sub- and superscripts, and `=` or `<` between them. It reads right on screen, but a screen reader gets `σ²` as "sigma 2", and a PDF's text font may have no Greek. `math.from_text` makes an equation of it, conservatively:

- an expression needs a relation (`=`, `≠`, `<`, `≤`, `>`, `≥`, `≈`, `~`) with an operand at each end and at least one variable, an italic letter or a Greek one: `μ = 34`, `P(x ≤ 160) = 0.3`, `Z ~ N(0, 1)`. A plain letter is a word and ends the expression, except one right before a parenthesis, a function's name (`P` in `P(x ≤ 160)`), and one right before a sub- or superscript, the letter it's set on (`H` in `H₀: σ₁² = σ₂²`), though that's no symbol on its own (`H₂O` stays text), nor is a formula whose script runs into a letter (`2H₂ + O₂ = 2H₂O`). A comma and a space end it too, outside parentheses, so `μ = 5.51, s = 2.15` is two equations, and so do a colon and a space before any variable, a label's: in `Plan 1: n₁ = 4` the equation is `n₁ = 4`, where in `H₀: μ = 34` the colon is the equation's. A run that stops short of its formula, followed straight away by an opening parenthesis or a letter, stays text: `F = MS(Factor)/MS(Error)` isn't `F = MS` and text, and `x = 3cm` isn't `x = 3`; a picture straight after a run isn't a letter, its description not being in the line. A symbol in such a run is still a symbol on its own (below): in `sₚ = 3cm`, `sₚ` is math and the rest text.
- a letter with a hat or a bar, `ŷ` or `x̄`, typed as the letter and the combining mark or as one precomposed `ŷ`, is a variable, and a symbol on its own; and a script after it typed as TeX types one, `x̄_n`, is its script. A run holding one is math, as no plain letter is, so the plain letters in it, one or two after an operator, a relation, or a number's digits and before an operator, a relation, or the run's end, are variables too: `ŷ = a + bx` and `ŷ = 2x + 1` are equations, where `a + b = c` stays text. A letter with a hat in a word (`crêpe`) is the word's. OpenStax's statistics decks type both in their notes ("the regression line ŷ = a + bx", "the running average (x̄_n)"). Read by NVDA, each is read as it's meant as math, and not as text (checked by hand, 2026-10-24).
- a symbol on its own is a Greek letter (`μ`), a letter with a hat or a bar, or an italic letter with a sub- or superscript (`H₀`, `σ²`).
- left alone: a lone italic letter (outside a statistics book it's mostly emphasis or an initial), numbers with no variable (`3 < 5`, a year range), anything cut off at a relation (`A =` before a set in braces), and an ordinal's superscript (the *th* of *n*th).

Measured before it was written: on the statistics textbook, 1,175 expressions and 457 symbols, and in samples every one was math; on 771 files of six other books from the test corpus, three expressions (nursing's dosage formulas) and two symbols.

**An en dash in text for a minus sign.** OpenStax's books write a negative number, and a subtraction, in running text with an en dash rather than a minus sign: a balance of –$922.0, a slope of –1.5, 1 – 0.05 = 0.95. NVDA doesn't say an en dash at its default punctuation level ("some"; its `symbols.dic` puts the en dash at "most"), so –1.5 is heard as 1.5, and it reads one between two numbers as a range: on section 23.1 of Principles of Economics 3e, NVDA read a subtraction's en dash as a range and said nothing for a negative sign's, and it read a minus sign (U+2212) in text as "minus" (checked by hand, 2026-11-06). `math.minus_in_text` makes an en dash outside an equation a minus sign where a range's dash can't be:

- a sign before a number: at the start of a paragraph or of a superscript (10<sup>–4</sup>); after an opening parenthesis or bracket, a relation or an operator, a currency sign, a quotation mark, or a part's circled letter (`(–3, –2)`, `$–5`, `“–1”`, `ⓒ–8`); after a comma, a semicolon, a colon, or a full stop and a space, as in a list of values or a numbered answer (`{0.2, –4.1, –1.6}`, `75. –66.4 kJ`); or after a word and a space (`a slope of –1.5`), but not after a number or a unit, where it's a range's (`24 °C –29 °C`).
- a dash between two numbers in a run of arithmetic that holds a relation (`=`, `<`, `>`, `≈`, `≠`, `≤`, `≥`), or that "equal to" or "equals" opens: `1 – 0.05 = 0.95`, `df = n – 1 = 5 – 1 = 4`, `P = 48 – 3Q`, `($20 billion – $40 billion) = $3,030`, `is equal to $1,046 – $1,562`; and the sign after a relation or an operator in one, with a space after it or not (`$28–$40= –$12`, `r = – 0.2752`). A run is numbers, operators, relations, currency signs, formulas, a number and the letters it multiplies (`3Q`), a quantity's word (`billion`, `percent`), a number's degree sign (`90° – 23° = 67°`), and a lone letter, a variable (`df = n – 1`, `q = 1 – p`), but not a part's label (`(b)`), up to a comma, a semicolon, a colon, or a full stop that ends a clause; the words before a run's first dash are what it subtracts from (`the number of cells – 1 = 4`).
- left alone: a range, spaced or not (`1990–2000`, `pages 3–5`, `(1943 – 2020)`, `$50,000 – $68,999`, `ages 13 – 55+`), and one of whole numbers, the smaller first, after a relation with nothing after it (`n = 2 – 5`); a dash between primes (`5′–3′`), between a word or a letter and a number (`word–5`, `x–1`), or before a word; a dash with a space after it, past a word, which is a sentence's dash as often as a sign (`False – 50 percent of the data`, `runs from – 5 to 5`); a difference no relation follows (`400 – 320, or 80`); code; and an equation's own text (`\text{}`), which the repairs of an equation leave as a dash.

A picture's description gets the same signs, a screen reader reading it as it reads text. Measured before it was written, on ten OpenStax books (the pages of a Principles of Economics 3e and an Introductory Business Statistics 2e run, and the pages the CNX unpacker makes of Astronomy 2e, Biology 2e, Chemistry 2e, College Algebra 2e, Intermediate Algebra 2e, Physics, Principles of Financial Accounting, and Statistics), it made 2,166 minus signs: 793 in Chemistry 2e, 574 in Statistics, 234 in Physics, 183 in College Algebra 2e, 169 in Principles of Economics 3e, 128 in Introductory Business Statistics 2e, and 8 to 51 in each of the others. Every difference it made written with spaces, 277 distinct ones, was a subtraction. Of the en dashes it left beside a number in text, nearly all are ranges; the signs among them have a space after them, past a word (`the image is – 2.00 cm`), or follow a formula, and the subtractions no relation after them (`n – 1 degrees of freedom`, `($8,000 – $1,500 – $120)`) or an operand a run doesn't take (`(r – 1)(c – 1)`, `(°F – 32)`).

```yaml
# in conversion.yaml, to turn any of them off
defaults:
  math:
    repair_equations: false
    from_text: false
    minus_in_text: false
```

To keep one change from happening, when it isn't the math it looks like, copy its row from `math-repaired.csv` into `math-keep.csv` ([Sidecar reference](sidecar-reference.md#math-kept-as-it-was)); the settings above turn a whole kind off.

For a Word source, `format: source` writes all three into the author's copy. `math.repair_equations` repairs the file's own equations, as Word's equation structures, each the one Pandoc writes for the TeX the pages get, except the bar. Pandoc writes `\bar` as an accent whose character is an overline (U+203E), which Narrator read as nothing in Word, and which LibreOffice 24.2 draws as an acute accent, so a bar is an accent of the macron (U+00AF): Narrator read it as "cap X overbar" and NVDA, with MathCAT, as "X bar", and LibreOffice reads and writes it as its own bar accent. Pandoc's reader takes the macron for `\overline`, so reading a Word file the pipeline gives such an accent the overline first, and the copy reads back as the pages have it, `\bar`; Pandoc alone reads it as `\overline`. `math.from_text` replaces the runs of math typed as text with Word's equation for it, as Pandoc writes one: the filter records each equation's paragraph (its text, with an equation already there as a placeholder), and the copy's paragraph with that text gets it, a run the equation begins or ends inside split with its formatting kept on both sides. What doesn't map exactly is left and counted: a paragraph with a tracked change, a field, or a text box, and an equation that would cross a link's edge or take in a note reference or a picture. `math.minus_in_text` makes each en dash a minus sign in the run of text that holds it, its formatting kept, the paragraph found by its text as for an equation, and in a picture's description, the image-alt sidecar's or its own, the picture found by the file it embeds. On the statistics textbook: 1,641 equations made of text and 5 left, and 443 equations repaired; read back as a book, 168 of the copies' 169 pages give the same HTML as the originals do (the TeX a formula keeps beside its MathML aside), and the other differs only in how a table's headers are guessed, since its header row now holds equations. A PowerPoint deck's copy gets `math.repair_equations` and `math.minus_in_text`, and makes no equation of text ([Slides](slides.md#the-copy)).

## Editions

Two editions of a book usually differ in a page or a passage, not in the book, and neither difference needs a second source directory or a build system.

**A variant file** replaces a page for one target: `about.print.md` stands in for `about.md` when the target named `print` is built, and `about.md` serves every other target. The same works for `.docx` and for `.html`, a source or a page in the pass-through directory. The page keeps its name (`about`), so `contents`, links, and sidecars don't know which file produced it, and a target with a variant gets intermediates of its own. A file named as a variant of a target the project doesn't declare, `about.print.md` beside `about.md` with no target named `print`, stops the run before anything is converted, since it can't be told whether the target is gone or the file is a page of its own: declare the target, or list the file in `contents` (`about.print`) to make it a page, or rename it. A name no target could have (one with a capital or a space, or starting with a digit, like `Chapter 1.Draft` or `1.2`) isn't taken for a variant, and neither is a file beside no page.

**A variant file for an audience** replaces a page in an edition ([Editions for an audience](#editions)) rather than a target: `ch03.instructors.docx` stands in for `ch03.docx` in every edition whose audience names instructors, `ch03.mentors.docx` in every one that names mentors but not instructors, and `ch03.learners.docx`, where there is one, in every one that names learners alone of the three. Where several match, instructors come before mentors and mentors before learners, so an edition for learners and instructors takes the instructors' file, which usually holds the learners' text and more. `ch03.docx` serves the rest. It's the way to give a Word source, which has no markup for a passage, a different chapter for each audience; a LaTeX book's files, read through its master, take no variants. A target's own variant comes before an audience's. A variant that stands in for no page stops the run, since a page in some editions alone is a page with its audience in `contents`. A variant for an audience is never a page of its own, whether or not an edition takes it, and a target can't be named `learners`, `instructors`, or `mentors`. A Word variant's pictures are its own, in a folder named for the file, so `image-alt.csv` names them as `ch03.instructors/media/rId10.png`; one with no row there takes the row of the same picture in `ch03.docx`, matched by its bytes rather than its name, since Word numbers each file's pictures afresh. A variant's tables get their headers as its page's do, from `table-headers.csv`, which knows a table by its cells, or from the run's guess, and their descriptions from `table-captions.csv`, the variant's own rows first and then its page's for the same table ([Sidecar reference](sidecar-reference.md#tables-in-a-variant-file)). A target that writes the book's sources again builds no edition, so it writes the page from `ch03.docx`; a `source` target also writes each variant beside it, a target's own included, remediated from what the conversion found in it, as each page is. An AsciiDoc variant isn't written, as an AsciiDoc page isn't.

**A passage for some targets**, in Markdown, is a fenced div naming them; it is unwrapped where it applies and dropped elsewhere, and the attribute never reaches the output:

```markdown
::: {targets="epub print"}
This edition was checked with epubcheck.
:::

::: {targets="!web"}
Prefer the web edition with a screen reader.
:::
```

Names keep; `!name` excludes; a list of only exclusions keeps by default. A span takes the same attribute for a phrase. An HTML source says the same with `data-targets` on a `<div>` or a `<span>` (`<div data-targets="epub print">`), which Pandoc reads as that attribute, and an AsciiDoc source with the attribute on a block (`[targets="epub"]` before an open block), though not on a phrase, which Pandoc's reader takes for a class. Word sources have no such markup, by design.

**Editions for an audience.** A book can have editions, each for its readers, named in `project.editions`. Every target builds one: the edition it names (`edition`), or the default edition. Without `project.editions` there's only the default, which is for learners, so a book whose `contents` mark no page for an audience builds as it always has.

```yaml
project:
  identifier: org.example.econ
  isbn: {epub: 978-1-111-11111-1}
  editions:
    default:                      # the book as published
      title: Student Edition      # audience: learners
    instructors:
      audience: instructors
      title: Instructor's Edition
      isbn: {epub: 978-2-222-22222-2}
```

```yaml
targets:
  site: {format: html, menu: on}         # the default edition
  teach: {format: epub3, edition: instructors}
```

An edition leaves out each page whose audience in `contents` names none of its readers, and a group whose pages are all left out; a page for everyone, with no audience, is in every edition. A passage or a phrase can be marked for its readers as a page is, `::: {audience="instructors"}` or `[a tip]{audience="instructors"}`, and is kept by every edition whose audience shares a reader with it; in an HTML source it's `data-audience` on a `<div>` or a `<span>`, in AsciiDoc the attribute on a block. A passage's audience that isn't one stops the run. The pages left out are gone from everything the target writes: its pages or files, its contents page, its menu and pager, its EPUB's navigation, and its PDF's bookmarks. The book is numbered before they're left out, so each page keeps its number in every edition and a reference in the text ("see Appendix B") holds in each; the run says which pages an edition leaves out and which numbers it skips. A link from a page an edition keeps to one it leaves out stays as written and leads nowhere in that edition, so the run warns of it, naming both, and suggests a passage for the linked page's readers around it.

The default edition is known by the book's own `identifier`, `isbn`, and `doi`, so `project.editions.default` takes only `audience` and `title`. Another edition needs an `audience`; its identifier is the book's with its name after it (`org.example.econ.instructors`), since only renditions of the same content may share an EPUB's identifier and an LMS matches a cartridge's re-import on its identifier, unless it gives its own; it has no ISBN unless it gives one (`isbn`, by format, as the book's are), since an ISBN names one product, and one of the book's own is refused; and it has the book's DOI unless it gives one, since a DOI is for citing and an edition is cited as the book is unless it says otherwise. Its EPUB, PDF, colophon, and cartridge carry its own, and its EPUB's or PDF's file is named by its identifier where the target names none. An edition's `title` is on its title page and its verso, and its verso says who it's for ([Contents](#contents)). A cartridge is made from an `html` target's pages and is that target's edition, so a cartridge that hides pages for instructors from learners ([Pages for instructors](brightspace.md#pages-for-instructors)) is made from a site whose edition keeps them, `audience: [learners, instructors]`. An edition is built by an `html`, `epub3`, `pdf`, or `docx` target; a `latex`, `markdown`, `asciidoc`, or `source` target writes the book's sources again, so it keeps every page, and every passage as written, and naming an edition there stops the run, as does naming one `project.editions` doesn't give.

**The title block.** A source's opening page carries the document's subtitle, date, abstract, and `include-before`, which the page template renders under its title: that is its title page. `title_block: off` on a target leaves them out, for an author laying the front matter out by hand. A page's title itself is its own H1 in every output ([A page's title](formats.md#a-pages-title)), and an EPUB's or a PDF's title page follows the book's structure (`title_page`).

## Upgrading from v0.4

Two changes alter what a run writes, so a book converted with v0.4 looks different afterward.

**Pages go into a folder of their target's.** Nothing writes beside the sources any more: v0.5 wrote the pages to `html/` in the book's folder, and a run now writes everything under the project's `output/`, the pages to `output/html/` ([A project's folders](layout.md)). A book kept in one folder, as v0.4 kept it, is moved into a project first ([Moving a book kept in one folder](layout.md#moving-a-book-kept-in-one-folder)), its sidecars to `sidecars/<part>/`; the pages and reports an earlier run left beside the sources are yours to delete.

**A page name with a space changes.** `01 BigPicture.docx` used to be the page `01 BigPicture`; it is `01-BigPicture` now, because an LMS takes a link literally and a space in it never resolved. `contents` entries and `page-names.csv` rows naming such pages need the new spelling; nothing else does.

Two things are additive and change nothing unless you ask: `role`, `numbering`, and `generate: toc` in `contents`, and the footnote and edition settings. The `convert.sh` wrapper is gone; `convert.py` takes the same arguments and does the same steps.

## Migrating a v0.1 configuration

`imsmanifest.yaml`, version 0.1's one configuration file, is no longer read. Conversion and packaging both stop with directions rather than ignoring it, because a config that looks live and isn't is worse than none.

```bash
python3 /path/to/tools/util/migrate-config.py -d . --dry-run   # show the plan
python3 /path/to/tools/util/migrate-config.py -d .             # do it
```

It prints where every setting lands, lists anything it has no home for rather than dropping it, refuses to overwrite a file you may have edited, and never touches the original. Check the three new files, then delete the old one. In a book kept in one folder, as version 0.1 read one, `util/move-to-src.py` comes next ([Moving a book kept in one folder](layout.md#moving-a-book-kept-in-one-folder)), and the migration says so.

Two settings change shape rather than moving:

- `images.spacer_log` becomes `reports.spacer_images`, alongside the other report filenames, in a book kept in one folder, where `util/move-to-src.py` reads the names in `sidecars:` and `reports:`, then takes both blocks out. A run stops at either block, since a part's sidecars are in `sidecars/<part>/` and its reports written to `output/reports/<part>/`, under their standard names, so in a folder that's a project already the migration writes neither, nor the `html` target's `output_dir: .`, and says that `spacer_log` isn't carried over.
- `manifest.cartridge` becomes a package's `filename`, because a configuration can now describe more than one package.

Sidecar files need no migration. `image-alt.csv` keys are unchanged, and `table-captions.csv` entries written against a position key such as `2-practice#table-18` still apply even where v0.2 now finds the table's real label.

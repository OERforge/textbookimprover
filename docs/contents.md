# Contents and editions

`project.contents`, in `project.yaml`, lists the book's pages in order and groups them into chapters. TextbookImprover uses it for the table of contents, the menu, the links between pages, the EPUB, the PDF, and the course cartridge.

The second half of this page explains how to make more than one edition from the same book, such as one for students and one for instructors.

- [List the pages](#list-the-pages)
- [Start from TextbookImprover's guess](#start-from-textbookimprovers-guess)
- [Number the chapters](#number-the-chapters)
- [Front matter, appendices, and back matter](#front-matter-appendices-and-back-matter)
- [Prefaces, glossaries, and other types of page](#prefaces-glossaries-and-other-types-of-page)
- [Pages for instructors](#pages-for-instructors)
- [Pages that TextbookImprover writes](#pages-that-textbookimprover-writes)
- [Chapters in several files, and decks](#chapters-in-several-files-and-decks)
- [Editions](#editions)
- [Edition settings](#edition-settings)
- [A different file for one edition or target](#a-different-file-for-one-edition-or-target)
- [A passage for some readers or targets](#a-passage-for-some-readers-or-targets)
- [The title block](#the-title-block)

## List the pages

```yaml
project:
  contents:
    - preface
    - title: Sampling and Data
      items:
        - 1-introduction
        - 1-1-definitions
        - page: 1-key-terms
          title: Key Terms
```

- **A page** is the name of its file without the extension: `preface` for `preface.docx`. Its title comes from the page itself. To use a different title, write `page:` and `title:`, as for `1-key-terms`.
- **A group**, such as a chapter, has a `title` and a list of `items`. A group isn't a page. If a chapter has an opening page, list that page first among its items.

Groups can hold other groups. Three levels are supported. TextbookImprover accepts more and prints a warning, because learning management systems differ in how many levels they show.

If [`pages.split_level`](splitting.md) cuts a file into several pages, list each by its own name: `chapter-7--economies-of-scale`.

Here and in `licenses`, TextbookImprover reads a title or a page's name exactly as you type it, so a title such as `1.10` or `yes` needs no quotation marks. A title that contains a colon and a space does, and so does one that is only the word `null`.

### If the contents and the files don't match

- If `contents` lists a page that doesn't exist, the run prints a warning and leaves it out.
- If none of the listed pages exist, the run stops and prints the names of the pages that it found.
- If a second book part has no `contents` of its own, TextbookImprover uses the project's ([Parts](layout.md#parts)).

## Start from TextbookImprover's guess

If you leave out `contents`, TextbookImprover works out an order from the file names and writes it in `output/reports/book/project-sample.yaml`. Correct it, and copy it into `project.yaml`. It's a starting point, not a finished table of contents.

- **Order:** numbers sort as numbers, so chapter 10 comes after chapter 9.
- **Chapters:** TextbookImprover makes a group for files that begin with the same chapter number, such as `12-3-the-f-distribution` and `12-key-terms`. If there's an opening page named `chapter-12`, its title becomes the group's title. A chapter that is a single file isn't put in a group.
- **Within a chapter:** the opening page, the introduction, the numbered sections, and then pages such as key terms and exercises, in the order set by [`grouping.back_matter`](packaging-settings.md).
- **Types:** TextbookImprover adds a `type` to each page whose title names one, such as Preface, Glossary, Key Terms, References, or Index.
- **Markdown books written for a PDF:** TextbookImprover reads `\frontmatter`, `\mainmatter`, `\appendix`, `\backmatter`, and `{.appendix}`, and adds the matching roles.

## Number the chapters

Set `numbering: true` under `project:`. TextbookImprover then numbers the chapters and their pages as a printed book does:

- Main chapters are 1, 2, 3, and their pages are 1.1, 1.2. A chapter's opening page has the chapter's own number.
- Appendices are A, B, and their pages are A.1, A.2.
- Front matter and back matter have no numbers.

The numbers appear in page headings, page titles, the table of contents, the EPUB, and the cartridge. To turn numbering on or off for one target, set `numbering: on` or `numbering: off` in that target.

## Front matter, appendices, and back matter

Add a `role` to an entry that isn't part of the main text:

```yaml
project:
  numbering: true
  contents:
    - title: Front Matter
      role: front
      items: [preface, to-the-instructor]
    - 01-the-big-picture
    - title: Math Review
      role: appendix
      items: [a2-fractions, a2-graphs]
    - page: glossary
      type: glossary
```

The choices are `front`, `main` (the default), `appendix`, and `back`. The role affects numbering and the divisions of the PDF and the EPUB. It doesn't move anything: pages are always in the order in which you list them.

Only a top-level entry's role counts. Everything inside a group has the group's role.

## Prefaces, glossaries, and other types of page

A `type` identifies what a page or group is. In an EPUB, this helps reading systems and screen readers: for example, a reader can jump to the glossary.

If a top-level entry has a `type` and no `role`, TextbookImprover works out the role from the type:

| Role | Types |
|---|---|
| `front` | `preface`, `foreword`, `dedication`, `epigraph`, `acknowledgments`, `prologue`, `abstract`, `introduction`, `titlepage`, `copyright-page` |
| `main` | `part`, `chapter`, `conclusion`, `epilogue` |
| `appendix` | `appendix` |
| `back` | `afterword`, `bibliography`, `glossary`, `index`, `colophon` |

Some details:

- **An introduction that is a numbered chapter** needs `role: main` as well as `type: introduction`.
- **A group's type isn't passed to its pages.**
- **If a file is cut into several pages**, a type on the file's page applies to the whole group of pages.
- **A part** (`type: part`) groups chapters. With `notes.numbering: group`, footnotes are numbered separately in each chapter, not across the part ([Footnotes across pages](splitting.md#footnotes-across-pages)).
- **In Markdown**, you can mark a heading instead: `# Preface {epub:type=preface}` or `{.glossary}`. This affects only the EPUB, and a `type` in `contents` overrides it.
- **If the type isn't in the table**, the run prints a warning and ignores it.

[Building an EPUB](epub.md#what-goes-in-and-in-what-order) explains what an EPUB does with each type.

## Pages for instructors

Add an `audience` to a page or group that isn't for everyone:

```yaml
    - page: 1-answers
      audience: instructors
```

The choices are `learners`, `instructors`, and `mentors`, or a list of them. A group's audience applies to its pages, unless a page has its own. Any other value stops the run.

What happens to the page depends on the output:

- **Web pages, EPUBs, PDFs, and Word files:** each target makes one [edition](#editions). The default edition is for learners, so a page for instructors is left out of it.
- **Course cartridges:** TextbookImprover makes the cartridge from a web target's pages. If that target's edition includes the page, the cartridge marks it so that the learning management system hides it from learners.
- **Markdown, AsciiDoc, LaTeX, and `source` targets** include every page.

**Don't put answer keys or test banks in a course that learners can enter.** Hiding a page doesn't protect it. In Brightspace, with its default settings, a learner who has the page's address can open it ([Pages for instructors in Brightspace](brightspace.md#pages-for-instructors)). Canvas shows a page for `mentors` alone to learners, and the run prints a warning about that.

When TextbookImprover builds a cartridge, it prints a warning for each link from a page that learners can see to one that is hidden from them. It doesn't change the links.

## Pages that TextbookImprover writes

TextbookImprover can write four pages for you. List each where you want it:

```yaml
project:
  contents:
    - generate: title
    - generate: verso
    - generate: toc
    - 01-the-big-picture
    - generate: colophon
```

| Entry | The page | Its file name and title |
|---|---|---|
| `generate: title` | The title page | `title-page`, "Title Page" |
| `generate: verso` | The copyright page: credits and rights | `verso`, "Copyright" |
| `generate: toc` | The table of contents, with a link to each page | `toc`, "Contents" |
| `generate: colophon` | How this copy was made, and anything that the book has no other page for | `colophon`, "Colophon" |

To change a page's file name or title, add `name` or `title` to its entry.

TextbookImprover writes the title page, the verso, and the colophon from the settings in [Describe the book](describing-the-book.md). It leaves out the line for any setting that you haven't filled in. It writes them only for `html`, `epub3`, `pdf`, and `docx` targets, because in a target that holds the book's source, they would be read back as pages of the book. In a `docx` target, the colophon is always a file of its own.

### What goes on each page

Each line appears only once in the book, on the first of these pages that you've listed:

| What it holds | Where it goes |
|---|---|
| The book's title, subtitle, version, edition, people and their roles, publisher, and series | The title page, or else the verso, or else the colophon |
| Credits and rights | The verso, or else the colophon |
| How the copy was made | The colophon, or else the verso |

**Credits and rights** are the copyright line, the license, the pages with other licenses, the originals that the book was adapted from, each ISBN, the DOI, the book's address, where to report a mistake, and the funders. If the book has a Creative Commons license, they end with the credit that someone who reuses the book should give. Names link to the person's ORCID iD, or to the organization's address or ROR ID.

**How the copy was made** is a line such as "Made with TextbookImprover 0.11 (commit c9dff55) and Pandoc 3.14 on 2026-11-26." A PDF also lists the version of TeX and the fonts. The date is the day of the build, in UTC.

To leave the colophon out of one target, set `colophon: "off"` in that target. The line on how the copy was made is then left out of that target too, even if it has a verso.

These pages are in English. If the book is in another language, TextbookImprover marks their text as English.

### Show how much was drafted by AI

To add a statement about descriptions that weren't written by a person, use `{generate: colophon, review: true}`. TextbookImprover counts the rows in the [sidecars](sidecar-reference.md#who-drafted-a-value-and-whether-its-been-reviewed) and adds a sentence such as: "Of the text added to make this book accessible, Claude Opus 5.5 drafted the descriptions of 32 images, 20 of them since checked by a person; TextbookImprover drafted the header cells of 41 tables, all checked by a person." It never includes the name of a person who checked them.

### In an EPUB or a PDF

- Your title page replaces the one that Pandoc would make, whatever the [`title_page`](conversion-settings.md) setting is. Pandoc's title page also lists the adapters, the editors, and the publication date.
- The title page isn't in the EPUB's navigation or the PDF's bookmarks. In a PDF, it has no page number, and a verso listed right after it is printed on its back.
- A PDF always has a table of contents. If you don't list `generate: toc`, it comes after the title page and the verso.
- These pages can be inside a group. In a PDF, if the group begins with a title page, a verso, or a table of contents, that page comes before the group's heading.

## Chapters in several files, and decks

**If one page is split across several files**, add `continues: true` to each file after the first:

```yaml
    - chapter-4a
    - {page: chapter-4b, continues: true}
```

Every target then has one page, with the first file's name and title, and links to the second file lead to the right place. `unpack-epub.py` writes these entries for chapters that Calibre cut into pieces ([An EPUB as the source](epub-input.md)). Reports and sidecars still use each file's own name. If the files have different audiences, TextbookImprover keeps them as separate pages and prints a message.

**To put a slide deck in the table of contents of a course cartridge**, add an entry such as `deck: slides/week-1`, which is a part's name and a deck's name. Only a cartridge uses it ([Decks beside the book](packaging.md#decks-beside-the-book)).

## Editions

Two editions of a book usually differ in only a few pages or passages, so you don't need two copies of the book. You can make them differ in three ways:

| What differs | How to do it |
|---|---|
| Whole pages that only some readers should have | Add an `audience` to the page in `contents` ([Pages for instructors](#pages-for-instructors)) |
| A page that has two versions | Add a second file ([A different file for one edition or target](#a-different-file-for-one-edition-or-target)) |
| A paragraph or a phrase | Mark it in the source ([A passage for some readers or targets](#a-passage-for-some-readers-or-targets)) |

If every reader gets the same book, you don't need any of this. The book has one edition, which is for learners.

## Edition settings

Name each edition in `project.yaml`, and then choose one in each target:

```yaml
# in project.yaml
project:
  identifier: org.example.statistics
  isbn: {epub: 978-1-234-56789-7}
  editions:
    default:
      title: Student Edition
    instructors:
      audience: [learners, instructors]
      title: Instructor's Edition
      isbn: {epub: 978-1-234-56793-4}
```

```yaml
# in conversion.yaml
targets:
  site: {format: html}
  teach: {format: epub3, edition: instructors}
```

A target that doesn't name an edition makes the default one, which is for learners unless you give it another `audience`. Here, `site` is the student edition.

### What an edition includes

An edition includes every page that has no `audience`, and every page whose audience includes one of the edition's own. So an edition for `instructors` alone leaves out a page marked for `learners`. To include both, list both, as above.

- **Numbers don't change.** A page has the same number in every edition, so "see Appendix B" is always right. The run prints which pages it left out, and which numbers are skipped.
- **Links to a page that was left out** lead nowhere, and the run prints a warning for each. Mark the link's sentence for the same readers as the page.
- **A cartridge** has the edition of the web target that it's made from. To hide instructors' pages from learners in the cartridge, use a web target whose edition is for both.
- **Only `html`, `epub3`, `pdf`, and `docx` targets** make an edition. The run stops if another kind of target names one, or if a target names an edition that isn't in `project.editions`.

### Identifiers, ISBNs, and DOIs

The default edition uses the book's own identifier, ISBNs, and DOI, so you can set only its `audience` and `title`. Every other edition needs an `audience`, and has these:

| Setting | If you leave it out |
|---|---|
| `identifier` | The book's identifier with the edition's name added: `org.example.statistics.instructors`. It has to be different, because a learning management system or an e-reader treats two files with the same identifier as the same book. |
| `isbn` | None. An ISBN is for one product, so the run stops if an edition has one of the book's own. |
| `doi` | The book's DOI. |
| `title` | None. If you give one, it appears on the title page and the verso. |

## A different file for one edition or target

A variant is a file that replaces a page in some outputs. Put it next to the page's own file, and add a word to its name:

| File | Where TextbookImprover uses it |
|---|---|
| `ch03.docx` | Everywhere else |
| `ch03.instructors.docx` | In every edition for instructors |
| `ch03.mentors.docx` | In every edition for mentors, but not instructors |
| `ch03.learners.docx` | In every edition for learners only |
| `ch03.print.docx` | In the target named `print`, whatever its edition |

This works for Word, Markdown, HTML, and AsciiDoc files, and for finished HTML pages in the pass-through folder. It's the only way to change part of a Word file for one edition. A LaTeX book can't have variants.

In `contents`, links, and sidecars, always use the page's own name, `ch03`. [Tables in a variant file](sidecar-reference.md#tables-in-a-variant-file) explains which sidecar rows a variant uses.

The run stops before it converts anything in these cases:

- **The word isn't the name of a target or an audience.** For example, `about.print.md` is next to `about.md`, but there's no target named `print`. Add the target, rename the file, or, if it's a page of its own, list `about.print` in `contents`.
- **There's no page for it to replace**, in the case of an audience: `ch03.instructors.docx` without a `ch03` file. To make a page that only instructors get, give it an ordinary name and an `audience` in `contents`.

A target can't be named `learners`, `instructors`, or `mentors`. If the word couldn't be a target's name, as in `Chapter 1.Draft.docx`, TextbookImprover treats the file as an ordinary page.

A target that writes the book's source, such as `markdown`, uses the page's own file. A `source` target also writes a corrected copy of each variant, except for AsciiDoc files.

## A passage for some readers or targets

In Markdown, put the passage in a fenced div with an `audience` or a `targets` attribute:

```markdown
::: {audience="instructors"}
Students often confuse these two terms.
:::

::: {targets="epub print"}
This edition was checked with EPUBCheck.
:::

::: {targets="!web"}
A screen reader may work better with the web edition.
:::
```

- **`audience`** keeps the passage in every edition for those readers.
- **`targets`** keeps the passage in the targets that you name. An exclamation point leaves it out of a target and keeps it in the others.

TextbookImprover removes the marking itself from the output. For other kinds of sources:

| Source | For a passage | For a phrase |
|---|---|---|
| Markdown | `::: {audience="instructors"}` | `[a tip]{audience="instructors"}` |
| HTML | `data-audience` or `data-targets` on a `<div>` | The same, on a `<span>` |
| AsciiDoc | `[audience="instructors"]` or `[targets="epub"]` before an open block | Not available |
| Word | Not available: use a [variant file](#a-different-file-for-one-edition-or-target) | Not available |

If an `audience` isn't `learners`, `instructors`, or `mentors`, the run stops.

## The title block

If a source file has a subtitle, a date, an abstract, or `include-before` text in its metadata, TextbookImprover shows it under the page's title. To leave this out of a target, for example because you laid out the front matter by hand, set `title_block: off` in that target.

The page's title is always its main heading ([A page's title](formats.md#a-pages-title)).

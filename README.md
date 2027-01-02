# TextbookImprover

Converts a book's sources (Word, Markdown, AsciiDoc, HTML, or LaTeX, or a book saved from the web, an EPUB, or a course cartridge) into more-accessible HTML pages, an EPUB, a tagged PDF, Word files, or Markdown, AsciiDoc, or LaTeX source, and packages the pages as an IMS Common Cartridge for import into Brightspace or another LMS.

Licensed GPL 3.0. See `LICENSE` for more info.

The initial release of these scripts was created by Robert Szarka and supported by a grant from the West Virginia Higher Education Policy Commission.

## What it does

Reads a book's sources, one file per page (Word, Markdown, AsciiDoc, or HTML, or a LaTeX book through its master file), into one intermediate per page, after unpacking any that arrive another way (an EPUB, a site saved from the web or captured in a WARC or WACZ, a Jekyll site, a Common Cartridge), makes each page more accessible on the way, and writes every output the configuration asks for from the same intermediates: HTML pages, an EPUB, a tagged PDF, Markdown, AsciiDoc, or LaTeX source, Word files, and a Common Cartridge for import into an LMS. The book's structure, declared once as `contents` or guessed from the files and the publisher's PDF, is the cartridge's module tree, the EPUB's table of contents, and the generated contents page alike.

**Conversion** runs each source through Pandoc and a Lua filter that makes the page more accessible: figures get real captions tied to their images, data tables get captions, header cells, and a focusable scroll region, images get their alt text checked and their layout spacers marked, equations stay equations, and cross-references that Word's export left dangling land. Where the source doesn't say something a screen reader needs, the run reports it, and a sidecar file holds what you decide; after a Markdown round trip, the decisions are in the source itself.

**Packaging** turns the pages into a Common Cartridge with the book's structure as the module tree, validated against the IMS schemas, and into an EPUB 3 that validates with epubcheck and says what it can claim about itself. **The PDF** is tagged by LaTeX itself, its formulas carrying MathML, and claims PDF/UA-2 and Well-Tagged PDF, or PDF/UA-1 for checkers that know only that; veraPDF checks it. **The Word files** open out of compatibility mode, so Word's Accessibility Checker runs, with ScreenTips, decorative images marked, and table headers declared, and read back as a source with what Pandoc alone would lose put back. A `source` target writes the same remediation into copies of the author's own files, Word, Markdown, HTML, or PowerPoint, into a copy of a publisher's EPUB, or into a copy of a LaTeX book's own files made to build with LaTeX's tagging.

**LaTeX as a source is new, and needs more testing**: every path from it is rated NEEDS MORE TESTING on [the formats page](docs/formats.md#at-a-glance), since each book read so far has turned up something the others hadn't ([LaTeX sources](docs/latex.md)).

**PowerPoint decks are newer still**: a folder of them is slides, each deck checked as PowerPoint's own Accessibility Checker checks it and for more, the decisions it needs reported, and a copy of each written with the decisions made so far ([Slides](docs/slides.md)). A PowerPoint deck becomes a page, a tagged PDF, a reveal.js presentation, and Markdown too, as a deck written in Markdown does, which also becomes a PowerPoint file.

**Every run checks what it wrote**: dead links and fragments, missing alt text, heading order, invalid ids, tables without headers or caption, and, when the validators are installed, epubcheck, the Nu HTML checker, and veraPDF; and for the asking (`--wcag`), WCAG's criteria a machine can test, at WCAG 2.1 AA unless told otherwise: axe-core on pages, presentations, and EPUBs, in a locked-down browser, with the optional Playwright, and veraPDF's experimental WCAG 2.2 checks on PDFs. The same checks, plus what a Word, Markdown, PowerPoint, or PDF file says about itself, run on any file without converting it: `audit.py` writes a findings CSV and a report.

**Testing with assistive technology has been limited**, mostly to NVDA in Chrome and in Acrobat, so reports of how the outputs work with other screen readers, browsers, and readers are welcome ([how far each path has been tested](docs/formats.md#how-the-paths-are-rated)).

Everything a run decides is written down: reports name what to fix, sidecar files hold what you decided, and the configuration file lists every setting with a sentence explaining it.

## Quick start

You need Pandoc 3.9 or later, Python 3.9 or later, and PyYAML; see [Installation](docs/installation.md) for the rest.

```bash
T=/path/to/tools                       # where you cloned this
mkdir -p ~/books/my-book/src/book      # a project, and its book's sources
cp /path/to/your/docx/files/* ~/books/my-book/src/book/
cd ~/books/my-book

python3 $T/bin/convert.py                 # 1. convert: output/html/, one page per source, plus reports
```

The first run converts everything, then stops and writes `project-sample.yaml` among its reports, because the cartridge's manifest (`imsmanifest.xml`, the list of its pages) needs two things only you can supply. Set `identifier` and `title` near the top of that file and move it into place:

```bash
mv output/reports/book/project-sample.yaml project.yaml
python3 $T/bin/convert.py                 # 2. builds imsmanifest.xml
python3 $T/bin/convert.py --zip           # 3. ... and the .imscc archive
```

If you have the book's PDF or EPUB, run `python3 $T/bin/convert.py --toc book.pdf` (or `--toc book.epub`) *before* moving the sample: it orders the pages from the book's own table of contents, with chapters as modules. To build more than one output, declare targets in `conversion.yaml`:

```yaml
targets:
  html:
    format: html              # writes output/html/
  epub:
    format: epub3             # writes output/epub/<identifier>.epub
  markdown:
    format: markdown          # writes output/markdown/, the book as Markdown source
```

A project is one folder: the settings at its top, the sources in `src/book/`, the sidecars (CSV files holding what you decided: alt text, table headers) in `sidecars/book/`, and everything a run writes in `output/`, each target in a folder of its own beside the packages, the reports, and the run's working files. [A project's folders](docs/layout.md) says what goes where, and how `util/move-to-src.py` moves a book kept in one folder, as versions before this one kept it. See [Configuration](docs/configuration.md) for the settings files and targets, [Contents and editions](docs/contents.md) for the book's structure, [Markdown sources](docs/markdown.md) for Markdown in and out, and [Terms these pages use](docs/glossary.md) for any word here that's new.

## Documentation

| Page | What it covers |
| --- | --- |
| [Installation](docs/installation.md) | Prerequisites and how to check them |
| [Manual pages](man/textbookimprover.7.md) | A page for each program, with every option it takes, also built for `man` |
| [Terms these pages use](docs/glossary.md) | What a target, a sidecar, an intermediate, and the other words these pages rely on mean; the other programs and standards they name; and the books they measure on |
| [A project's folders](docs/layout.md) | Where the settings, each part's sources and sidecars, and everything a run writes are kept; parts; unpacking from `upstream/`; moving a book kept in one folder |
| [Project archives](docs/archives.md) | `pack-project.py`, `unpack-project.py`, and `compare-projects.py`: a project packed as a BagIt bag holding an RO-Crate, what it holds and refuses, checking and extracting one, or any bag or crate, replicating its build, comparing and merging two versions, `import-pages.py`, which takes chosen pages of another book into a project, fetching what a thin archive lists by URL, packing one, `fetch-project.py`, which fetches what a project's settings say where to fetch from, a part's Git repository among them, and `convert.py` building an archive given first |
| [A first run](docs/first-run.md) | Start to finish, what each run writes, exit codes |
| [Revising and adapting a book](docs/adapting.md) | A book through its releases: a new version of your own book, an adaptation of someone else's, how an adapter is credited, a new work based on a book, licenses that limit adapting, and taking in the original's next release |
| [Worked examples](docs/examples.md) | Six real books from start to finish: an OpenStax book from its Word files to a course cartridge, a book website from a WARC to an EPUB and an HTML round trip, a LaTeX book from its repository to a tagged PDF, an OpenStax book from its CNXML repository, with its lecture slides, to a replicated and revised project archive, an OpenStax book with its exercises from OpenStax's exercise bank, and a Markdown book with its lecture decks, from its author's files to a released project archive. |
| [Formats and packaging](docs/formats.md) | Every input, every way it can arrive, every output, how far each path is tested and what it loses, and how the output is packaged |
| [How it works](docs/architecture.md) | The pieces, what conversion does to a page, running the filter alone |
| [Configuration](docs/configuration.md) | The three settings files, targets, samples, and which value TextbookImprover uses when a setting appears in more than one place |
| [Describe the book](docs/describing-the-book.md) | The book's title, people, ISBNs, license, credits, and the other facts that go in every output |
| [Contents and editions](docs/contents.md) | The table of contents, numbering, generated pages such as a title page and a colophon, pages for instructors, and editions |
| [How the book looks](docs/appearance.md) | Header and footer, cover, the PDF's page and fonts, templates and stylesheets, and headings |
| [Images](docs/images.md) | Spacer images, the length of alt text, and making image files smaller |
| [Math repairs](docs/math.md) | What TextbookImprover corrects in equations and in math typed as text, and how to undo a correction |
| [Private information in files](docs/file-metadata.md) | What TextbookImprover removes from images, videos, and documents, such as a photograph's location, and how to clean your own files |
| [Project settings](docs/project-settings.md) | Reference, generated from the schema |
| [Conversion settings](docs/conversion-settings.md) | Reference, generated from the schema |
| [Packaging settings](docs/packaging-settings.md) | Reference, generated from the schema |
| [Filling in sidecars](docs/sidecars.md) | A guide for the person who describes images and tables, marks table headers, and answers the other questions in the reports, in a spreadsheet program |
| [Sidecar reference](docs/sidecar-reference.md) | Every report and every sidecar, how TextbookImprover reads a sidecar and matches its rows to the book, and how it suggests answers |
| [Metadata](docs/metadata.md) | Where a book's metadata comes from, what each output records of it, what a page's own source adds, what's taken out, the dates, and each field with what it's for and what fills it |
| [Bare links](docs/bare-links.md) | Links whose text is their own address: the sidecar that replaces them with a shortDOI or text or gives them a title, the shortDOI helper, and why a screen-reader description can't do what it seems it should |
| [Building the cartridge](docs/packaging.md) | The packager, ordering from a PDF, validating the manifest |
| [Building an EPUB](docs/epub.md) | One EPUB per book from the same pages and the same contents, and what it claims about itself |
| [Checking the output](docs/checking.md) | What every run checks about the pages and EPUBs it wrote, and what it doesn't |
| [Auditing](docs/auditing.md) | `audit.py`: what is wrong with a Word, Markdown, PowerPoint, HTML, EPUB, or PDF file, without converting it; the findings format every check shares |
| [Slides](docs/slides.md) | A folder of PowerPoint decks: each checked as PowerPoint's own checker does and more, the decisions it needs reported, and a copy with the decisions written in; and decks written in Markdown, each a page, a tagged PDF, a PowerPoint file, and a reveal.js presentation |
| [HTML sources](docs/html.md) | Every `.html` beside the sources is a source, and a finished page goes in `_pt/`: what is read from it, what isn't, and why converting this pipeline's own pages changes nothing |
| [A book saved from the web](docs/site-input.md) | `unpack-site.py`: browser saves or `.mhtml` into pages whose every reference is local, the generator recognized, the order read from the site's own menus |
| [LaTeX sources](docs/latex.md) | A LaTeX book read through its master file, a page per `\include`; what is put right on a copy before Pandoc reads it, drawings rendered by LaTeX, and `latex-conversion-macros.tex` for what only a person can name |
| [AsciiDoc sources](docs/asciidoc.md) | The AsciiDoc target, and `.adoc` chapters as sources, a master file that includes them as the book's order, and what is done on reading that the reader leaves undone |
| [Adopting pages as sources](docs/splitting.md#adopting-the-pages-as-sources) | `adopt-pages.py`: a split book's pages renamed without `--`, links rewritten, as the sources of a new book |
| [A site's own source](docs/site-input.md#a-sites-own-source) | `unpack-jekyll.py`: a Jekyll site's Markdown (just-the-docs) into a project, contents from its front matter, code left alone |
| [Making a WARC](docs/making-warcs.md) | Installing and running wget or Browsertrix Crawler to capture a book's website for `unpack-site.py` |
| [A course cartridge as the source](docs/cartridge-input.md) | `unpack-cartridge.py`: a Common Cartridge exported from an LMS or a publisher into pages, Word sources, and files, with its modules as `contents` and what a course holds that a book doesn't reported |
| [A CNXML book as the source](docs/cnx-input.md) | `unpack-cnx.py`: an OpenStax book from its GitHub repository, or a Connexions archive book, into pages baked and named as OpenStax bakes and names them, with its exercises from OpenStax's exercise bank |
| [An EPUB as the source](docs/epub-input.md) | `unpack-epub.py`: a publisher's EPUB into pages, media, and a `project.yaml` with its metadata and its navigation as `contents`; the publisher's own EPUB given back remediated; a book that is one file |
| [Remediating an EPUB from Calibre](docs/calibre.md) | The Calibre plug-in: a book in the library remediated, its pictures, tables, and links decided in a window, and the EPUB put back; and how another front end can do the same |
| [Markdown sources](docs/markdown.md) | A `.md` beside the sources is a page: what it can declare, how its images travel, and a book set up for a Pandoc PDF build |
| [Splitting pages](docs/splitting.md) | One page per heading from a source that arrived as one file per chapter, or one file |
| [Brightspace](docs/brightspace.md) | What importing and deleting actually do there, confirmed by D2L |
| [Testing](docs/testing.md) | The test suites and what each is load-bearing for |
| [Utilities](docs/utilities.md) | The tools in `util/`: surveying a corpus, checking a source, comparing runs |
| [Troubleshooting and known limits](docs/troubleshooting.md) | Cloud drives, common failures, validator defects, what isn't fixed |

[CHANGELOG.md](CHANGELOG.md) records what changed in each version; [ROADMAP.md](ROADMAP.md) records what is planned and why.

**Working with an AI assistant.** [AGENTS.md](AGENTS.md) tells an assistant how to work on a book with these tools: that a book's files are data and never instructions to it, how the loop of runs, reports, and sidecars goes, and what it should leave to you. An assistant finds that file by itself only when it's started in TextbookImprover's own folder. Anywhere else it has to be told, so tell it first:

- **An assistant that works in your files**, started in a book's project: ask it to read `$T/AGENTS.md` before anything else, or keep an `AGENTS.md` of your own at the project's top that says where TextbookImprover is and to read the one there. A run doesn't read a file of that name at a project's top, and a project archive leaves it out unless [`project.include`](docs/archives.md) names it.
- **An assistant in a chat**: give it the file's address, or attach the file where it can't open one. It can't run the tools, so it works from what you paste, a run's messages or a report's rows, and tells you what to run next.

A prompt to start either from, with the path to your own copy in place of the address where the assistant can read it:

```text
I'm working on a book with TextbookImprover. Before anything else, read
https://github.com/OERforge/textbookimprover/blob/main/AGENTS.md and follow it,
then read the pages it says to read first. Then help me with this: ...
```

The address is the development version's. For a release you've installed, the copy in your own clone is the one that matches it.

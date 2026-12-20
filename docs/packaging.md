# Building the cartridge

`build-cartridge.py`, the packager, turns the pages a project's `html` target holds into an IMS Common Cartridge, the package a learning management system (LMS) imports as a course's modules and pages: the manifest (`imsmanifest.xml`, which lists the pages, their files, and their order), the file list, and optionally the archive (`.imscc`). `convert.py` calls it for you and passes its options through.

## Building the cartridge

Run by hand, in the project's folder, with `T` the directory the tools are in and the pages already built in `output/html/`:

```bash
python3 $T/bin/build-cartridge.py                 # write imsmanifest.xml
python3 $T/bin/build-cartridge.py --check         # validate, write nothing
python3 $T/bin/build-cartridge.py --zip           # also build the .imscc
python3 $T/bin/build-cartridge.py --init          # write packaging-sample.yaml and stop
python3 $T/bin/build-cartridge.py --toc book.pdf  # order from the PDF's outline, or book.epub
```

The manifest, the list of files, and the archive go to `output/packages/cartridge/`, and a sample to `output/reports/book/` ([A project's folders](layout.md)).

### Ordering from the book's own table of contents

`convert.py` runs the packager after the pages are built. `--toc book.pdf` reads the PDF's bookmark outline, and `--toc book.epub` the EPUB's navigation document (or `toc.ncx` in an EPUB 2), which is the table of contents in the order the book actually uses: better than any guess from the file names, and it supplies the real chapter titles. Pages are matched by deriving a file name from each heading ("Key Concepts and Summary" to `key-concepts-and-summary`), so it works for any book whose files are named after its headings rather than only for known section names. A PDF needs `pypdf` (`sudo apt install python3-pypdf`); an EPUB needs nothing.

The packager takes neither `--pages` nor `-o`, which versions through 0.11 took. It finds a package's pages itself, in `output/<target>/` of the first `html` target the package's `includes` names (or the project's first `html` target when it names none), and writes the manifest, the list of files, and the archive to `output/packages/<package>/`, or to `output/packages/cartridge/` when no package is declared. A run builds every package `packaging.yaml` declares whose pages it made; `--package NAME` after `convert.py`'s own options builds that one.

It supplies the order for pages that `contents`, the book's structure in `project.yaml`, doesn't already place; it doesn't replace a structure you've arranged. Anything you listed stays exactly where you put it, the outline orders the rest, and only pages in neither the configuration nor the outline go into a group titled `Unsorted`. With no `contents` at all, the outline orders everything.

That last case is the one you want on a first pass, and it's easy to miss by doing things in the wrong order: the sample a first run writes already places every page in a guessed order, so a `project.yaml` adopted from it leaves the outline nothing to do, and `--toc` says so and changes nothing.

An entry is matched to a page two ways: by the filename its heading derives (`Key Concepts and Summary` finds `1-key-concepts-and-summary`, which is how OpenStax names files), and failing that by the page's own title, so files named `BC-01` or pages cut from a chapter by `pages.split_level` are found too. A title two pages share is settled by provenance, preferring the page from the source the rest of the group came from, then by reading order. Entries the outline has but no page carries are reported; pages the outline never names are appended after it, grouped under their source's title when they came from a split. Publishers' navigation documents are not always clean: blank entries are skipped, and an entry holding a page's worth of text (one in the corpus does) is skipped with a warning rather than matched. Run `--toc` before adopting the sample, or delete `contents` from `project.yaml` and run it again. The result goes to `project-sample.yaml` for review (`packaging-sample.yaml` for a book named in `packaging.yaml`'s own `project:` block), and outline entries matching no page are reported.

Note that it follows the book faithfully. If the PDF puts per-chapter answer pages under an "Answer Key" section, that's where they land — move them if you would rather keep them with their chapters.

| Option | Default | Effect |
|---|---|---|
| `-d`, `--dir` | `.` | The project's folder |
| `-c`, `--config` | `<dir>/packaging.yaml` | Packaging configuration |
| `--package` | the only one | Which package to build, when several are defined. `--target` is its old name, which warns and goes after 1.0 |
| `--allow-unknown-keys` | off | Report unrecognized settings instead of refusing them |
| `--toc PDF-OR-EPUB` | — | Order from a PDF's bookmark outline or an EPUB's table of contents |
| `--include-all-html` | off | Place pages the config doesn't list |
| `--zip` | off | Also build the `.imscc` |
| `--check` | off | Validate; write nothing |
| `--no-validate` | off | Skip checking the manifest against the Common Cartridge schemas ([below](#validating-the-manifest)) |
| `--init` | off | Write `packaging-sample.yaml`, and `project-sample.yaml` when nothing names the book and no run has written one, and stop |
| `--part NAME` | the book's | The part of the project to package, as `convert.py` passes it |

Run by hand, it builds in the sandbox a run builds in, and takes the options that say how far the book is trusted (`--paranoid`, `--dont-blame-ti`, `--no-sandbox`, `--sandbox-env`, and `--sandbox-read`) as `convert.py` does ([The sandbox](layout.md#the-sandbox), [The presets](layout.md#the-presets)). Its manual page, [`textbookimprover-build-cartridge(1)`](../man/textbookimprover-build-cartridge.1.md), lists every option.

`--emit-conversion-config`, which `convert.py` once used to read its settings through the packager, was retired in v0.2 and now only says so.

`build-cartridge.py` is **read-only with respect to page content**. It never edits an HTML file or anything under a media directory; it writes only the manifest, the file list, the samples, and the archive. That is what makes it safe to run repeatedly. It reads the pages of a project's `html` target, in an `output/` a run made: a folder that isn't a project, or an `output/` no run made, stops it.

Which files each page needs is discovered from the `src` and `href` attributes the page actually uses, so a stray file left in a media directory isn't shipped, and a referenced file missing from disk is an error that writes nothing. Links to other pages in the cartridge are skipped — each page is already its own resource.

Pages in the target's folder that `contents` doesn't list are reported and left out. `--include-all-html` adds them (`--includeallhtml`, its old name, still works, with a warning, and goes after 1.0), placing each one as precisely as the filename allows:

- A page whose chapter already has a group in `contents` joins that group, in the order a guessed chapter has: its numbered sections, then its end-of-chapter pages (key terms, summary, exercises) in the order `grouping.back_matter` sets. This is what makes re-running after converting a few more files cheap.
- A page naming a chapter with no group yet gets a new chapter group at the top level.
- Only a page with no chapter in its name goes under `Unsorted` — set the heading with `grouping.unsorted_title`.

New groups are added inside the group named by `grouping.append_to`. Left unset, a `contents` that's a single group and nothing else is taken for the whole book, and new groups go inside it; with any other shape they go at the top level. Naming a group that doesn't exist is a warning, not an error.

On a 420-page book that leaves 34 chapter groups and 8 entries in `Unsorted` (appendices, preface, index, references) rather than everything in one pile. Move those where they belong in the `project-sample.yaml` it writes, and the group disappears on the next run.

Without `--zip` the script says to run it again with `--zip`; the list of files can't be handed to `zip` in its place, since it's in the package's folder and the pages are in their target's. The archive puts `imsmanifest.xml` at the root with media directories beneath, which is what the LMS expects. Each file in it is dated the moment `SOURCE_DATE_EPOCH` names, where it's set, with a mode of 0644, so a package built again under it, with `packaging.modified` taking that day too, is the same bytes.

## Decks beside the book

A project with a part of slides ([Parts](layout.md#parts)) can put its decks in the book's cartridge. Name one of that part's targets in the package's `includes`, beside the book's `html` target:

```yaml
# packaging.yaml
targets:
  cartridge:
    format: common-cartridge
    includes: [html, slides-remediated]
```

Each deck is then an item in the course, as a page is: its PowerPoint file, from a `source` target (the remediated copy) or a `pptx` target; its PDF, from a `pdf` target; or its page, from an `html` target, where a deck that `pages.split_level` cut into pages is a module with an item for each. A file is the usual way: the student gets the deck as it was made, to present or download. A package holds one target of each part of slides, since a deck is one item in a course, so a package naming two stops; so does one naming a target of another format (`markdown`, `revealjs`), or a `source` target of decks written in Markdown, which copies the Markdown. A package's pages are always a book's: an `html` target of a part of slides gives the package its decks, not its pages.

A `deck:` entry in the book's `contents` places a deck where it belongs:

```yaml
contents:
  - title: Chapter 1 An Introduction to Sociology
    items:
      - 1-introduction
      - 1-1-what-is-sociology
      - deck: slides/IntroductiontoSociology3e-Ch01
```

A deck is named by its part and its name, which is its file's name without the extension, made safe for a link as its page's name is (`S05 Value and Demand.pptx` is `S05-Value-and-Demand`); an extension on the end is taken off, and the part can be left off where the package holds one part's decks. Its item takes the deck's own title, unless the entry gives a `title`: a PowerPoint file's is the title in its properties (which a row of `slide-titles.csv` sets in the remediated copy, [Slides](slides.md#the-reports-and-the-sidecars)), a page's its `<title>`, and a PDF's the deck's name. An entry can carry an `audience` and a `role` as a page's can: a deck for instructors alone gets the roles that hide it from learners, and a cartridge of the learners' edition leaves it out, as it does such a page. A deck is never numbered. An entry naming a deck the package doesn't hold is warned of and left out, as a page is. The decks that `contents` doesn't place follow the book, in a module of their own titled with the part's `title` (`project.parts.slides.title`), or its name where it has none, unnumbered; the run says how many there are.

The book's own targets pass over a `deck:` entry, so a site's menu, an EPUB's contents, and a PDF's hold the book's pages alone.

A deck's files go into the package under a folder named after its part, `slides/IntroductiontoSociology3e-Ch01.pptx`, or a page's `slides/IntroductiontoSociology3e-Ch01.html` with its pictures in `slides/media/`, so they can't meet the book's own files; a book whose pages name files in a folder of that name stops the build. Only what's in the target's folder is packaged: a `deck:` entry's name is looked up among the decks found there and never read as a path, a file there that's a link isn't taken, and a picture a deck's page names outside its folder is a missing file, which stops the build. The target's folder is one under `output/`, so a name or an `output_dir` that isn't a folder's name there stops the build before anything is read, as it does for the book's pages' target.

**Decks alone.** A package whose `includes` names a target of a part of slides and no book's `html` target holds the decks alone, a course of them, with no page:

```yaml
# packaging.yaml
targets:
  slides:
    format: common-cartridge
    filename: lecture-slides
    includes: [slides-remediated]
```

The decks are in the order the part's `contents` places them with `deck:` entries, and those it doesn't place follow, each its own item, in their names' order; a part with no `contents` has them all so. A project of decks alone, whose `contents` are its own, places them in its `contents`, and a page the run writes that it places (a contents page, a colophon) is left out, since the package has no page. The package is named as the part is, its `identifier` and `title` (`project.parts.slides.identifier`) where it has them, and otherwise as the project is; in a project with a book, a part of slides with no identifier of its own gives its package the book's, which an LMS takes for the book's course, and the run warns of it. It's built at the end of the slides part's run (the last such part's, where it holds the decks of more than one), and with its targets up to date it's still asked whether it is. A project of decks alone is slides where `project.kind` says so, or where its folder holds decks and no page of a book, as a run takes it: a README or a picture beside the decks is neither. A part of slides that no package names says so at the end of its run.

**Decks alone with no `packaging.yaml`.** A project of decks alone, every part of it slides, has a cartridge without a `packaging.yaml`, as a book has, built when the run is given `--zip`. It's named `cartridge`, as a book's is (`output/packages/cartridge/`), and holds, from each part, the decks of its first target in `conversion.yaml`'s order that a deck goes into a package as: a `source` target's copies of PowerPoint decks, a `pptx` target's PowerPoint files, a `pdf` target's PDFs, or an `html` target's pages. A `source` target of decks written in Markdown is passed over, since it copies the Markdown. With no target declared, it's the one the run implies: `remediated` for PowerPoint decks, `html` for decks written in Markdown. The cartridge is ordered, titled, and built as a package of decks alone above, and the run says which targets it holds:

```
No packaging.yaml, so --zip packages the decks alone, in cartridge, from remediated.
```

A run without `--zip` packages nothing and says that one with it would. A project named in no `project.yaml` stops for its identifier and title, as a book's does, and the `project-sample.yaml` it writes gives `kind: slides`. A `packaging.yaml` takes its place, as for a book, and `build-cartridge.py -d . --init` writes it into `packaging-sample.yaml` to start from. A project with a book gets the book's cartridge alone.

A run builds the parts in `project.yaml`'s order, except that a part of slides whose targets a package includes goes first: the package is built at the end of the book's part, from the decks as their part's run left them. `--part book` packages the decks the last run built, and a package whose deck target was never built stops, saying so. A deck that changes builds the package again, since the package's stamp holds the stamps of the targets whose decks it holds ([What a run writes](layout.md#what-a-run-writes)). `cartridge-files.txt` lists a deck's files where they are, from the pages' folder, so build the archive with `--zip`.

## Validating the manifest

`build-cartridge.py` checks the manifest it writes against the Common Cartridge 1.1 schemas before building an archive from it. A manifest that doesn't conform is still written, so you can look at it, but no `.imscc` is built:

```
ERROR: imsmanifest.xml did not validate:
  line 22: Element 'version': This element is not expected.
           Expected is ( contribute ).

The manifest was written so you can inspect it, but no archive was built
from it.
  Re-run with --no-validate to build one anyway.
```

This is worth having for a reason with a measured cost: **every cartridge this project produced before v0.2 was invalid.** The manifest carried a `version` element in a place the CC 1.1 profile doesn't allow one. Every LMS accepted it, so nothing ever surfaced it, and it was found by validating against the schema and by nothing else.

Full validation uses `lxml`, which isn't otherwise required here. Without it, the check falls back to what the standard library can do:

- the document is well formed
- every identifier is a valid XML name — the rule that catches a pasted UUID
- every `identifierref` resolves to a resource that exists
- there's at least one resource

The run says which level it used, so a clean result never leaves you wondering whether anything was checked. To get the full version:

```bash
sudo apt install python3-lxml
```

You can also run it directly, which is useful for a cartridge this project didn't write:

```bash
python3 $T/bin/validate-manifest.py path/to/imsmanifest.xml
```

## Migrating an existing manifest

For a book that already has an `imsmanifest.xml`, written by hand or by another tool:

```bash
python3 $T/util/manifest-to-yaml.py imsmanifest.xml -d .
```

It writes `project.yaml` and `packaging.yaml` from the manifest, keeping the part that took work (the order, the grouping, the metadata) and dropping the `<file>` entries, which every run now works out again from the pages. A title that matches what the page already carries is left out, so the configuration holds only the titles you changed. Run it once per book, check the result, and retire the old XML.

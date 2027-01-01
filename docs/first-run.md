# A first run

This page shows how to turn a book's source files into a cartridge: the archive that a learning management system (LMS), such as Brightspace, imports as a course. The source files can be in Word, Markdown, AsciiDoc, HTML, or LaTeX format. The page describes what each step writes and why the order of the steps matters. The [README](../README.md) has a shorter version.

This page uses these terms throughout:

- A **project** is the folder that holds everything related to a book. Your settings files are at the top of the folder, the sources for the book and its other parts (e.g., slides) are under `src/`, and TextbookImprover writes everything it makes to `output/`. See [A project's folders](layout.md).
- A **part** is a book, a set of slides, or another collection of files that belong together. Each part has its own folder under `src/`, such as `src/book/` or `src/slides/`. The project on this page has one part, `book`.
- A **run** is one use of `convert.py` in the project's root folder (the top of the folder, where your settings files are).
- A **target** is one of the outputs that a run builds, such as the HTML pages, an EPUB, or a PDF. Each target has its own folder under `output/`. Until you configure other targets, a run builds only a book's HTML pages, in `output/html/`.
- A **report** is a CSV file, written by a run to `output/reports/`, that lists problems a person needs to fix.
- A **sidecar** is a CSV file, kept in `sidecars/`, where you record your decisions about the book, such as the alt text for each image. Every later run uses what you recorded.

Inside `output/reports/` and `sidecars/`, each part has a folder of its own, such as `output/reports/book/` and `sidecars/book/`.

[Terms these pages use](glossary.md) defines these terms and others.

## Quick start

You don't need to find or copy an example settings file, because the first run writes one for you.

First, make the project's folder and copy the book's source files (DOCX, Markdown, etc.), and any pictures they link to, into `src/book/`:

```bash
T=/path/to/tools                       # where you cloned TextbookImprover
mkdir -p ~/books/my-book/src/book      # the project, and the folder for the book's sources
cp -r /path/to/your/source/files/* ~/books/my-book/src/book/
cd ~/books/my-book
```

Put the source files directly in `src/book/`, not in a folder inside it, because TextbookImprover reads sources only there and doesn't warn you about others. Pictures can be in folders of their own, such as `src/book/images/`. (A LaTeX book can keep its own arrangement of folders. See [LaTeX sources](latex.md).)

Run every command below in the project's root folder (`my-book`), not in `src/book/`.

**1. Convert the book.** You don't need a settings file for this step, because every setting that affects conversion has a default.

```bash
python3 $T/bin/convert.py
```

If you have the book's PDF or EPUB, TextbookImprover can take the order of the pages from it. Add the `--toc` option to this command, as [Where the page order comes from](#where-the-page-order-comes-from) explains.

This run writes:

- one HTML page for each source file, in `output/html/`, along with the page's images;
- reports in `output/reports/book/`, such as `image-alt-missing.csv`, that list what a person still needs to fix; and
- a sample settings file, `output/reports/book/project-sample.yaml`.

The run then stops with an error, which is normal at this point. It can't build the cartridge's manifest (`imsmanifest.xml`, the file that lists the cartridge's pages and their order) until you give the book an identifier and a title.

**2. Name the book, and move the sample settings file into place.** Open `output/reports/book/project-sample.yaml` and change `identifier` and `title`, near the top, from their placeholder values. Check the order of the pages under `contents`, and correct it if necessary. Then move the file to the project's root folder and rename it:

```bash
mv output/reports/book/project-sample.yaml project.yaml
```

The `identifier` must begin with a letter, and can contain only letters, digits, periods, hyphens, and underscores: for example, `org.example.intro-statistics`. Choose it carefully, because you shouldn't change it later. Brightspace uses the identifier to recognize a course that it has imported before. If the identifier changes, Brightspace adds a second copy of the course instead of updating the first.

The sample file lists every project setting with its current value and an explanation, so you can also read it to find out what you can configure. When you edit the file:

- **Change a setting on the line where it already appears.** Don't add a second line for the same setting: if a settings file sets anything twice, `convert.py` stops.
- **Delete any setting that you want to leave at its default.** The next sample file will list it again.

A later run may write a new `project-sample.yaml`. You can safely move it over your `project.yaml`, because TextbookImprover copies the values you've set into the new sample.

**3. Run `convert.py` again.** The first command below builds the manifest. The second also builds the cartridge, a file in `output/packages/cartridge/` whose name ends in `.imscc`.

```bash
python3 $T/bin/convert.py            # builds imsmanifest.xml
python3 $T/bin/convert.py --zip      # also builds the .imscc file
```

## Where the page order comes from

A cartridge lists the book's pages in order, grouped into modules. TextbookImprover can work out the order in three ways, listed here from the most reliable to the least:

1. **From the book's PDF or EPUB.** Copy the file into the project's root folder, then run `convert.py` with `--toc book.pdf` or `--toc book.epub`. TextbookImprover takes the order and the chapter titles from the PDF's bookmarks or the EPUB's table of contents. Reading a PDF requires `pypdf` ([Installation](installation.md#requirements)).
2. **From chapter numbers in the file names**, with `--include-all-html`. For example, TextbookImprover recognizes `3-2-something` as a page of chapter 3. It puts pages with no chapter number in a group named `Unsorted`, for you to move.
3. **By guessing from the file names.** TextbookImprover does this if you use neither option. A comment at the top of the sample settings file states that the order is a guess.

**If you have the book's PDF or EPUB, use `--toc` before you move the sample settings file into place** (step 2 under [Quick start](#quick-start)). The sample file lists every page under `contents`, and `--toc` orders only the pages that `contents` doesn't list. If you've already moved the sample into place, delete `contents` from `project.yaml` and then use `--toc`.

In all three cases, TextbookImprover writes the order it worked out to `output/reports/book/project-sample.yaml` for you to review. (If a `project:` block in `packaging.yaml` names the book, it writes `packaging-sample.yaml` instead.) TextbookImprover never moves a page that you've listed under `contents` yourself. See [Ordering from the book's own table of contents](packaging.md#ordering-from-the-books-own-table-of-contents).

## Settings files

### Where settings live

| File | What it controls | How to get a sample |
|---|---|---|
| `project.yaml` | The book itself: its identifier, title, language, and contents | The first run of `convert.py` writes `project-sample.yaml` |
| `conversion.yaml` | How TextbookImprover turns documents into pages | `read-conversion-config.py -d . --init` writes `conversion-sample.yaml` |
| `packaging.yaml` | How TextbookImprover turns pages into a cartridge | `build-cartridge.py -d . --init` writes `packaging-sample.yaml` |

You need `conversion.yaml` and `packaging.yaml` only if you want to change a default.

Conversion and packaging both use the book's name and details from `project.yaml`. If you only convert or only package a book, you can instead put a `project:` block in `conversion.yaml` or `packaging.yaml`. If two of these files describe the book differently, `convert.py` stops. See [Where the book is named](configuration.md#where-the-book-is-named).

### Changing how conversion or packaging works

The steps under [Quick start](#quick-start) use the default conversion and packaging settings. Those settings control, for example, the pages' language, an attribution footer, the words used in caption labels, the limit on the length of alt text, and the cartridge's version. To change any of them, first write a sample file:

```bash
python3 $T/bin/read-conversion-config.py -d . --init   # writes conversion-sample.yaml
python3 $T/bin/build-cartridge.py -d . --init          # writes packaging-sample.yaml
```

Both commands write their sample file to `output/reports/book/`. Each sample lists every setting with an explanation and its current value: yours if you've set one, or else the default. Move the sample to the project's root folder, rename it `conversion.yaml` or `packaging.yaml`, and edit it there.

## Running the programs

**You don't need to install TextbookImprover itself.** You can run it from wherever you cloned or unpacked it, because `convert.py` finds its other files by their location relative to its own.

**Run the scripts with `python3`, not `bash`.** Every program in `bin/` and `util/` is a Python script. If you run one with `bash`, you'll see a long list of errors, such as `import: command not found`. You may also be able to run a script by its name alone (`$T/bin/convert.py`), but only if the file is still marked as executable, and some ways of copying files remove that mark.

**You can give `convert.py` the options of `build-cartridge.py`**, the program that builds the cartridge. `convert.py` passes along any option that it doesn't recognize. That's why `--zip`, `--check`, `--toc`, and `--include-all-html` all work with `convert.py`. Type `convert.py`'s own options in full: it doesn't accept shortened forms. For example, `--check` is always `build-cartridge.py`'s option, never short for `--check-only`.

**If you use Windows Subsystem for Linux (WSL), keep the project in your Linux home directory**, not on a Windows or cloud-synced drive under `/mnt/c` or `/mnt/h`. [Converting on a cloud-synced drive](troubleshooting.md#converting-on-a-cloud-synced-drive) explains why.

## A book that arrives as an archive

Sometimes a book comes as a single file that holds many others, such as a `.zip` of Word or Markdown files, a cartridge exported from an LMS, or a website saved as a WARC. TextbookImprover can unpack the archive for you:

1. Make a folder named `upstream/` in the project's root folder, and put the archive in it.
2. Name the archive in `project.yaml`, as the book's `from`:

   ```yaml
   project:
     parts:
       book:
         kind: book
         from: upstream/book.zip
   ```

3. Leave `src/book/` empty, or don't create it, and run `convert.py`. It unpacks the archive into `src/book/` and then converts the files.

After that, the files in `src/book/` are the book. Make your corrections there, not in the archive. If the files no longer match the archive, each later run prints how many you've added, changed, or removed, and `convert.py --src-status` lists them.

TextbookImprover can unpack these kinds of archive:

- **A `.zip` or tar archive of source files.** If folders in the archive wrap the whole book, TextbookImprover removes them, so that the sources are at the top of `src/book/`. (A Word download from OpenStax has two such folders: `Book_-_DOCX_Customization/book/`.) The file's name must end in `.zip` for TextbookImprover to treat it as a zip of sources, because Word files, slide decks, and EPUBs are also zip files.
- **A Common Cartridge.** See [A course cartridge as the source](cartridge-input.md).
- **A website saved as a WARC or WACZ.** See [A book saved from the web](site-input.md). To save a website yourself, see [Making a WARC](making-warcs.md).
- **An EPUB.** See [An EPUB as the source](epub-input.md).

**TextbookImprover doesn't unpack files that could be unsafe.** From a `.zip` or tar archive, it skips each of these and lists it in `output/reports/book/unpack-report.csv`:

- a file that would be written outside `src/book/`;
- a link;
- a file or folder whose name begins with a dot, such as `.git/`, except a LaTeX book's `.latexmkrc`, which TextbookImprover uses only if you add `--trust-latexmkrc`;
- files that would make Git treat the folder as a repository; and
- a file that a coding assistant would follow as instructions, such as `CLAUDE.md` or `AGENTS.md`.

It also skips the `__MACOSX` folder and `.DS_Store` files that macOS adds, without listing them. [Unpacking a part from upstream](layout.md#unpacking-a-part-from-upstream) explains these rules.

**TextbookImprover stops if an archive is too large**, and it writes nothing to `src/book/`. The limits are 200,000 files, 16 GB unpacked, and 1,000 times the compressed size (for any one file in a zip, or for a compressed tar as a whole). The same limits apply to a cartridge, a WARC, a WACZ, an EPUB, and a [project archive](archives.md).

If the archive contained settings of its own, TextbookImprover writes them to `project-unpacked.yaml` and `conversion-unpacked.yaml`, among the reports, and doesn't change your settings files. You can also run one of the unpacking programs yourself, in which case it prints the `from` lines to add to `project.yaml`, or writes them if the project has no `project.yaml` yet.

## A first conversion, start to finish

This example repeats the steps under [Quick start](#quick-start). It adds a check of the sources at the start, for a book in Word format, and the work on the reports at the end. Run it in the project's root folder.

```bash
T=/path/to/tools

# 1. If the sources are Word files, look for text that was deleted with
#    Track Changes on. This prints the name of each file that has any.
for f in src/book/*.docx; do python3 $T/util/untrack-deletions.py "$f" --check; done \
  | grep -v ': 0 '

# 2. Convert the book. There is no project.yaml yet, so convert.py writes
#    a sample and stops. Use ONE of these two commands.
#    If you have the book's PDF or EPUB, copy it into the project's root
#    folder and take the page order from it:
python3 $T/bin/convert.py --toc book.pdf
#    Otherwise, let TextbookImprover guess the order from the file names:
#python3 $T/bin/convert.py

# 3. In the sample, set identifier and title, and correct the page order.
#    Then move the sample into place.
mv output/reports/book/project-sample.yaml project.yaml

# 4. Work through the reports. Fill in the empty column of a report, and add
#    its rows to the matching sidecar. For example, add the rows of
#    output/reports/book/image-alt-missing.csv to sidecars/book/image-alt.csv.
#    Then run convert.py again. The reports get shorter each time.
python3 $T/bin/convert.py

# 5. When you've fixed everything you plan to fix, build the cartridge.
python3 $T/bin/convert.py --zip
```

**If step 1 prints any file names**, check whether the author used Track Changes to show readers which words were cut. The converted pages normally leave out deleted text, so an example that shows a sentence before and after editing would lose the words that were cut. [Repairing tracked deletions in the source](utilities.md#repairing-tracked-deletions-in-the-source) explains how to keep them.

You'll spend most of your time on steps 4 and 5, and you'll repeat them. [Sidecars and reports](sidecars.md) explains how to fill in each report and which sidecar its rows belong in. You do the other steps only once for each book.

If you add a page to the book later, either list it under `contents` or run `convert.py` with `--include-all-html`, which places the page by the chapter number in its name.

## What a run creates

This list shows your own files first, and then what a run can write for a book with a page named `1-3-levels-of-measurement`:

```
src/book/1-3-levels-of-measurement.docx        one of your sources, here a Word file
sidecars/book/image-alt.csv                    one of your sidecars
output/html/1-3-levels-of-measurement.html     the page
output/html/1-3-levels-of-measurement/media/   the page's images
output/html/chapter-7--economies-of-scale.html a page cut from chapter-7, if you set pages.split_level
output/html/toc.html                           only if contents has a `generate: toc` entry
output/html/notes.html                         only if notes.placement is set to book
output/epub/course.epub                        only if you declare an epub3 target
output/markdown/1-3-levels-of-measurement.md   only if you declare a markdown target
output/packages/cartridge/imsmanifest.xml      the cartridge's manifest
output/packages/cartridge/cartridge-files.txt  a list of every file the cartridge must contain
output/packages/cartridge/course.imscc         the cartridge, only with --zip
output/reports/book/*-missing.csv              what a person still needs to fix
output/reports/book/output-check.csv           problems found in the finished pages, if any
output/reports/book/project-sample.yaml        only if the run worked out the page order
output/work/parts/book/1-3-levels-of-measurement.json            the source, as Pandoc read it
output/work/parts/book/1-3-levels-of-measurement.filtered.json   the same page, after the accessibility work
output/work/parts/book/1-3-levels-of-measurement/media/          the source's images
```

The EPUB and the cartridge are named after the book's `identifier`, which is `course` in this example.

Everything that a run makes from your sources is under `output/`. You can delete that folder at any time: the next run builds it again. Each target writes to a folder with the target's name. A book with no targets declared has one target, named `html`. See [A project's folders](layout.md).

### Source files

Each source file becomes one page, unless you have TextbookImprover cut it into several ([Splitting pages](splitting.md)). The sources can be Word (`.docx`), Markdown (`.md`), AsciiDoc (`.adoc`), or HTML (`.html`) files, in any combination. A book written in LaTeX works differently: TextbookImprover reads it through its main `.tex` file ([LaTeX sources](latex.md)). See [Formats](formats.md) for what TextbookImprover can read and write.

**To include a finished HTML page without converting it**, put the page in `src/book/_pt/`. TextbookImprover copies the page, and the files it links to, into `output/html/`, and includes the page in the EPUB and the cartridge like any other ([HTML sources](html.md)).

**To use a different version of a page for one target**, add a file named `<page>.<target>.md` (or `.docx` or `.html`). For example, the `epub` target uses `preface.epub.md` in place of `preface.md` ([Editions](configuration.md#editions)).

### Page names

TextbookImprover names a page after its source file, replacing any characters that don't work well in a link: `01 BigPicture.md` becomes the page `01-BigPicture`. If you have TextbookImprover cut a long source into several pages, it names each page after the source and the page's heading. You can rename those pages in `page-names.csv` ([Naming the pages](splitting.md#naming-the-pages)).

### Intermediate files

The two `.json` files for each page are intermediate files, in Pandoc's own document format. The first holds the page as Pandoc read it from the source. The second, whose name ends in `.filtered.json`, holds the page after TextbookImprover's accessibility work, and TextbookImprover writes the HTML pages, the EPUB, and the other converted formats from it.

You don't normally need these files, but the second can help you find the cause of a problem. For example, if a table looks wrong in the finished page, check whether it's already wrong in the intermediate file:

```bash
pandoc -f json -t markdown output/work/parts/book/1-3-levels-of-measurement.filtered.json | less
```

You can delete the `.json` files. TextbookImprover writes them again the next time it builds a target. A run doesn't build a target that's already up to date, so to get the files back at once, run `convert.py --rebuild` ([What a run writes](layout.md#what-a-run-writes)).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The run finished. The reports may still list problems for you to fix. |
| 1 | The run stopped, or it couldn't build one of the outputs. `convert.py` prints the reason. |
| 2 | The command line has an option that TextbookImprover doesn't recognize, or an option with a value it can't use. |

Common reasons for code 1 are that:

- there are no sources;
- a page shows an image that TextbookImprover can't find or identify;
- a page links to a file that isn't there;
- no settings file names the book; or
- the book has no title and a target needs one (an EPUB, a PDF, or a LaTeX book).

The first run of a new project normally ends with code 1, because no settings file names the book yet. By then, the run has already written the HTML pages and `project-sample.yaml`.

## Next steps

[Worked examples](examples.md) takes six real books through these steps, from start to finish:

- an OpenStax book, from its Word files to a course cartridge;
- a book website, from a WARC to an EPUB;
- a LaTeX book, from its repository to a tagged PDF;
- an OpenStax book, from its CNXML repository, with its lecture slides, to a project archive that's then replicated and revised;
- an OpenStax book with exercises from OpenStax's exercise bank; and
- a Markdown book with its lecture decks, from its author's files to a released project archive.

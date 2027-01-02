# Worked examples

Six real books taken from the files their publishers or authors offer to a finished result, one command at a time, with what each command prints. They follow [A first run](first-run.md) on real books, so read that first; the settings it explains aren't explained again here. The output below is from running these steps as written. Your numbers may differ if a publisher has changed its files since.

Each book is a project ([A project's folders](layout.md)): its settings at the top of its folder, its sources in `src/book/`, what its publisher offers in `upstream/`, the sidecars in `sidecars/book/`, and everything a run writes under `output/`. A run names a file of the project's from the project's folder.

The examples use `T` for the directory you unpacked or cloned TextbookImprover into:

```bash
T=/path/to/textbookimprover
```

## An OpenStax book, from Word files to a course cartridge

*Introductory Business Statistics 2e*, from the Word files OpenStax gives instructors to a Common Cartridge an LMS can import.

### Getting the files

OpenStax offers the Word files for its books as an instructor resource. Create a free instructor account at [openstax.org](https://openstax.org), then open the [instructor resources for *Introductory Business Statistics 2e*](https://openstax.org/details/books/introductory-business-statistics-2e?Instructor%20resources) and download the Word files. They arrive as one zip, `Introductory_Business_Statistics_2e_-_DOCX_Customization.zip`. OpenStax puts them behind the instructor account on purpose, so when you point someone else to them, point to the resources page rather than to the file.

The book's PDF is free for anyone: download [*Introductory Business Statistics 2e* as a PDF](https://assets.openstax.org/oscms-prodcms/media/documents/introductory-business-statistics-2e_-_WEB.pdf) too. Its bookmarks are the book's table of contents, which step 2 uses for the order of the pages and the chapters' titles.

### 1. A project of its own, and a first run

Make a folder for the project, put the zip in its `upstream/`, and say in `project.yaml` that the book is unpacked from it:

```bash
mkdir -p ~/books/ibs/upstream && cd ~/books/ibs
mv ~/Downloads/Introductory_Business_Statistics_2e_-_DOCX_Customization.zip upstream/
cat > project.yaml <<'EOF'
project:
  parts:
    book:
      kind: book
      from: upstream/Introductory_Business_Statistics_2e_-_DOCX_Customization.zip
EOF
python3 $T/bin/convert.py
```

Finding `src/book/` empty, `convert.py` extracts the zip there, dropping the two folders OpenStax wraps around the files:

```
upstream/Introductory_Business_Statistics_2e_-_DOCX_Customization.zip unpacked into src/book/ (169 file(s)), which was empty.
```

The 169 Word files in `src/book/` are the book from now on. If one needs correcting, correct it there; the zip isn't unpacked again, and a later run says how many files differ from what it held ([A book that arrives as an archive](first-run.md#a-book-that-arrives-as-an-archive)). A line per file follows, saying how many bookmarks were moved into the paragraphs they precede, which is a repair the conversion needs and nothing you have to act on. Then come the reports, the part of the output that asks for a person:

```
table-headers: 332 data table(s): 11 needs-source, 321 new
table-headers: 319 table(s) have no sidecar row; prefilled rows are in output/reports/book/table-headers-new.csv -- paste them into sidecars/book/table-headers.csv
1604 publisher link(s) now point at pages of this book.
Wrote output/reports/book/table-captions-missing.csv (262 table(s) needing a description).
Wrote output/reports/book/image-alt-missing.csv (214 image(s) needing alt text).
Wrote output/reports/book/bare-links-new.csv (169 bare link(s) with no row in bare-links.csv).
61 page(s) keep their declared title without the number their heading puts before it ("1.1 Definitions of Statistics, Probability, and Key Terms" is titled "Definitions of Statistics, Probability, and Key Terms"), in <title> and in the names a cartridge gives its pages; promote_h1_to_title: always titles them with the number.
Wrote output/reports/book/math-repaired.csv (1751 math repair(s)).
Wrote output/reports/book/ids-renamed.csv (2 id(s) renamed).
Output check: 169 page(s), 83 finding(s):
     42  vnu:warning: the Nu HTML checker reported a warning
     22  table-header-is-formula: a header cell holding only a formula, which NVDA doesn't announce as its column's header
     19  image-alt-shared: one alt text on different images
Written to output/reports/book/output-check.csv.
```

The HTML is already written, one page per Word file, in `output/html/`. The 1,604 links OpenStax's files make to its own website now point at pages of this book. The 1,751 math repairs are equations given the characters they mean, such as the micro sign `µ` where the Greek `μ` was meant, math typed as text made an equation, and an en dash in text made a minus sign; `math-repaired.csv` lists each, in case one shouldn't have changed ([Math repairs](math.md)). The 61 pages are the numbered sections, whose Word files are titled without the number. The output check's 83 findings are in `output-check.csv`, each with its page ([Checking](checking.md)); the 42 warnings are the Nu HTML checker's, which the run uses when it's installed ([Installation](installation.md#optional-the-full-validators)). Among these lines the run also says, once, how much larger the book's pictures are than the pages show them, and what `images.compress` and `images.downsample` would do about it.

The run goes through to packaging, and says there what only you can supply, the book's identifier and title:

```
WARNING: project.yaml doesn't set the book's identifier or title, so the package has the defaults. An LMS matches a re-import on the identifier, so set both.
WARNING: contents not specified; using guessed order.
Wrote output/packages/cartridge/imsmanifest.xml: 169 page(s), 253 asset(s).
Wrote output/packages/cartridge/cartridge-files.txt.
Wrote output/reports/book/project-sample.yaml for review.
```

`project.yaml` holds what's true of the book however it's built, its name, language, and contents, and both the conversion and the packaging read it. `project-sample.yaml` is every project setting with its description, the lines you wrote among them, and the order of the pages as the run guessed it. Nothing else needs a file yet: the conversion and the packaging run on their defaults.

### 2. Order the pages from the book's PDF

Put the PDF in `upstream/` with the zip and run again with `--toc`, which reads its bookmarks:

```bash
mv ~/Downloads/introductory-business-statistics-2e_-_WEB.pdf upstream/
python3 $T/bin/convert.py --toc upstream/introductory-business-statistics-2e_-_WEB.pdf
```

```
Read introductory-business-statistics-2e_-_WEB.pdf: 169 of 169 unplaced page(s) ordered from the outline.
```

The order is in `output/reports/book/project-sample.yaml` under `contents` now, with the book's own chapter titles:

```yaml
  contents:
  - page: preface
    type: preface
  - title: Chapter 1 Sampling and Data
    items:
    - 1-introduction
    - 1-1-definitions-of-statistics-probability-and-key-terms
    - 1-2-data-sampling-and-variation-in-data-and-sampling
    - 1-3-levels-of-measurement
    - 1-4-experimental-design-and-ethics
    - page: 1-key-terms
      type: glossary
    - 1-chapter-review
    - 1-homework
    - page: 1-references
      type: bibliography
    - 1-solutions
  - title: Chapter 2 Descriptive Statistics
```

A page whose title says what it is gets a `type`: each chapter's Key Terms is a glossary and its References a bibliography, which an EPUB marks for a screen reader, and the preface's type makes it front matter ([Contents](contents.md#prefaces-glossaries-and-other-types-of-page)).

Do this before the next step. `--toc` orders only the pages the contents don't place already, and the sample a first run writes places every page, by guessing. So once that sample is `project.yaml`, the PDF has nothing left to order, and `--toc` says so and changes nothing. (If that happens, delete `contents` from `project.yaml` and run it again.) Without a PDF, step 5 is the way to fix the order by hand.

The run still warns at packaging, as the first one did: the book needs a name.

### 3. Name the book

Open `output/reports/book/project-sample.yaml`, and near the top set the book's identifier and title, where the sample has `book` and `Untitled`:

```yaml
  identifier: org.example.introductory-business-statistics
  title: Introductory Business Statistics 2e
```

The identifier is how an LMS recognizes a later import as the same course, so choose one you'll keep; [A first run](first-run.md) says more. The sample keeps the `parts` lines the project began with, so nothing is lost by putting it in `project.yaml`'s place. Do that and run again:

```bash
mv output/reports/book/project-sample.yaml project.yaml
python3 $T/bin/convert.py
```

This time the run has no warning at packaging, and the cartridge's manifest carries the book's own identifier and title.

### 4. Credit OpenStax on every page

OpenStax asks that every page of a book built from its files carry the line "Access for free at openstax.org." A footer does that. It's Markdown, placed at the bottom of every page, and it goes in `conversion.yaml`, at the project's top, which until now the book hasn't needed:

```bash
cat > conversion.yaml <<'EOF'
defaults:
  footer: "Access for free at openstax.org."
EOF
python3 $T/bin/convert.py
```

In `defaults`, it applies to every target the book has: to the HTML in the cartridge now, and to an EPUB, a PDF, or Word files if you add them later, each in its own way of putting something on every page ([Header and footer](appearance.md#header-and-footer)). The address is left as text, not a link, as OpenStax's own PDFs print it: a link whose text is an address, on every page, is what some checkers report as a bare URL. A footer isn't read by the filters the way a page is, so it isn't checked or changed; write it as it should appear.

### 5. Without the PDF: the guessed order

Without step 2, the pages are in an order guessed from their file names. The guesser knows OpenStax's naming, so each chapter's introduction comes first and its end-of-chapter pages last, as in the PDF's order:

```yaml
  contents:
  - page: preface
    type: preface
  - title: Chapter 1
    items:
    - 1-introduction
    - 1-1-definitions-of-statistics-probability-and-key-terms
    - 1-2-data-sampling-and-variation-in-data-and-sampling
    - 1-3-levels-of-measurement
    - 1-4-experimental-design-and-ethics
    - page: 1-key-terms
      type: glossary
    - 1-chapter-review
    - 1-homework
    - page: 1-references
      type: bibliography
    - 1-solutions
```

What it can't know is what the chapters are called. Give each its title from the book's contents, which then shows in the LMS's outline:

```yaml
  - title: Chapter 1 Sampling and Data
```

### 6. Work through the reports

Each report is a CSV file in `output/reports/book/` listing what needs a person, and each decision goes into a sidecar file in `sidecars/book/`, which later runs read. [Filling in sidecars](sidecars.md) explains how to answer each report; this is how the first pass goes.

**Table headers.** `table-headers-new.csv` has a row for each table with a guess in its `headers` column (`first-row`, `first-column`, `both`, or `none`) and the start of the table in `preview`. A table that appears more than once, identical, has one row, which is why there are 319 rows for 332 tables. Read the guesses, correct any that are wrong, and make the file the sidecar:

```bash
mkdir -p sidecars/book
cp output/reports/book/table-headers-new.csv sidecars/book/table-headers.csv
```

Each guess says `TI` in its `drafted-by` column, since TextbookImprover made it. It's used as it stands, and once you've checked a row, your initials in its `reviewed` column say so ([Who drafted a value](sidecar-reference.md#who-drafted-a-value-and-whether-its-been-reviewed)).

**Alt text.** `image-alt-missing.csv` names each image whose description is missing, too long, or says nothing about it, with the reason and the description it has now:

```
Image,Alt,Source,Reason,CurrentAlt,Drafted by,Reviewed
1-2-data-sampling-and-variation-in-data-and-sampling/media/rId100.png,,1-2-data-sampling-and-variation-in-data-and-sampling,too long (185 characters),Bar graph consisting of 8 bars with values matching the given data. …,,
```

Write a shorter description in the `Alt` column and put the row in `sidecars/book/image-alt.csv`. An image that carries no meaning gets `[decorative]` instead:

```
Image,Alt
1-2-data-sampling-and-variation-in-data-and-sampling/media/rId100.png,"Bar graph of the number of students at each level of the survey question, one bar per response."
```

**Table descriptions.** `table-captions-missing.csv` names each table without a description, with its label and the start of its text. Descriptions go in `sidecars/book/table-captions.csv` the same way:

```
Label,Description
Table 1.1,"Speeds at which cars crashed, by the location of the driver."
```

**Bare links.** `bare-links-new.csv` lists the 169 addresses the book shows as link text, 164 of them on the chapters' reference pages, each with the citation before it. A screen reader reads each one aloud. They conform as they are, since the citation gives each link its context, so decide what's worth changing, in `sidecars/book/bare-links.csv`: a Title gives the link a tooltip, and text in the Replacement column replaces the address shown, as [Bare links](bare-links.md) explains:

```
URL,Replacement,Title
http://blog.flurry.com,The Flurry Blog,
```

None of this book's addresses is a DOI, so the shortDOI helper has nothing to do here; for a book whose references cite DOIs, it's the quickest way to shorten them.

Run again, and the reports shrink by what the sidecars now answer:

```bash
python3 $T/bin/convert.py
```

```
table-headers: 332 data table(s): 4 blank, 328 declared
Wrote output/reports/book/table-captions-missing.csv (261 table(s) needing a description).
Wrote output/reports/book/image-alt-missing.csv (213 image(s) needing alt text).
Wrote output/reports/book/bare-links-new.csv (168 bare link(s) with no row in bare-links.csv).
315 value(s) in the sidecars were drafted by TextbookImprover or a model and not yet reviewed (table-headers.csv 315); they're used as they stand. Put a name or initials in a row's Reviewed column once a person has checked it.
```

The four `blank` tables have a sidecar row with nothing in `headers`: the guess was left blank because the file doesn't say enough to guess. Fill theirs in. The 315 drafted values are the rest of the guesses you copied, and the count falls as you fill in `reviewed`. This is the loop you'll spend the most time in: add rows, run again, and watch the reports shrink. Nothing requires them to reach zero before you build, but each row left is a table or image a screen-reader user meets without what it needs.

### 7. Build the cartridge

```bash
python3 $T/bin/convert.py --zip
```

```
Wrote output/packages/cartridge/org.example.introductory-business-statistics.imscc (18.6 MB, 423 entries).
```

Now you have a Common Cartridge file that you can import into your LMS of choice.

## A book website, from a WARC to an EPUB

*A Data-Centric Introduction to Computing* (DCIC) is published as a website, generated by Scribble, with no EPUB or Word files to download. This example captures the site in a WARC, turns it into an EPUB, and then converts the HTML it wrote a second time, to show the pages read back as the same book.

### Getting the files

A WARC is a web archive: every page and file a crawler fetched, stored as it was served. [Making a WARC](making-warcs.md) explains the options; this is the command used for this example, starting at the contents page of the edition dated 2025-08-27:

```bash
mkdir -p ~/warcs/dcic && cd ~/warcs/dcic
wget --recursive --level=inf --no-parent --page-requisites \
     --wait=0.5 --random-wait --no-verbose \
     --warc-file=dcic \
     https://dcic-world.org/2025-08-27/index.html
```

`--wait=0.5 --random-wait` spaces the requests out, which is the courteous way to crawl someone else's site. It writes `dcic.warc.gz`, about 9 MB, beside a copy of the site that can be deleted afterward.

### 1. A project of its own, and a first run

`unpack-site.py` makes the project from the WARC: give it the archive and the folder to make.

```bash
mkdir -p ~/books && cd ~/books
python3 $T/bin/unpack-site.py ~/warcs/dcic/dcic.warc.gz -o dcic
```

```
Unpacking in a sandbox (bubblewrap): the unpacker and the programs it starts see what you gave it, the system's programs, and nothing else of yours, write only the project's folder, and have no network.
80 page(s) written to dcic/src/book/, a part of the project dcic/
...
Details in dcic/output/reports/book/unpack-report.csv.
dcic.warc.gz written to dcic/upstream/, the part's upstream file: a copy of /home/you/warcs/dcic/dcic.warc.gz without the requests its browser sent, the cookies its responses set or carried, or a record holding a token (unpack-report.csv, upstream-copy).
40 resource(s) under dcic/src/book/assets/, each once.
```

The pages are the book from now on, in `src/book/`, and a copy of the archive's responses is kept in `upstream/`, named in `project.yaml` as what the book was unpacked from. Then convert, in the project's folder:

```bash
cd dcic
python3 $T/bin/convert.py
```

```
table-headers: 85 data table(s) and 6 layout table(s): 91 new
table-headers: 56 table(s) have no sidecar row; prefilled rows are in output/reports/book/table-headers-new.csv -- paste them into sidecars/book/table-headers.csv
Wrote output/reports/book/table-captions-missing.csv (85 table(s) needing a description).
Wrote output/reports/book/image-alt-missing.csv (4 image(s) needing alt text).
Wrote output/reports/book/bare-links-new.csv (2 bare link(s) with no row in bare-links.csv).
314 heading(s) on 40 page(s) moved up to close the levels they skipped, each one below the heading it's under (Collections_of_Structured_Data: h3 to h2 (6.2 Collections of Structured Data)); heading_levels: source keeps the source's levels.
Output check: 80 page(s), 4 finding(s):
      4  image-alt-placeholder: an img's alt says nothing: punctuation, a word such as "image", a camera's name for a file, a default name
Written to output/reports/book/output-check.csv.
```

Before the reports, most pages get a line naming the tags the reader dropped, keeping what they held: nearly all are Scribble's `<wbr>`, a hint where a long name may break. A few pages get a line saying an id was moved onto an anchor, so that links to it still land. Neither asks anything of you.

The unpacking recognized Scribble, took its navigation off each page, and made a page of each of the book's 80 pages. Unlike the Word files, the website says what the book is, so the unpacking also wrote `project.yaml` from it: the title, the authors, an identifier made from the address, the archive the book came from, and the order of the pages, taken from the site's own menus.

```yaml
project:
  identifier: dcic-world.org-2025-08-27
  title: "A Data-Centric Introduction to Computing"
  language: "en"
  authors:
    - "Kathi Fisler"
    - "Shriram Krishnamurthi"
    - "Benjamin S. Lerner"
    - "Joe Gibbs Politz"
  parts:
    book:
      kind: book
      from:
        file: "upstream/dcic.warc.gz"
        unpacker: site
  contents:
    - page: index
      title: "A Data-Centric Introduction to Computing"
    - page: booklet_intro
      title: "I Introduction"
    - title: "II Introduction to Programming"
      items:
        - page: booklet_intro-to-programming
          title: "II Introduction to Programming"
```

It's yours to edit. Because it names the book, this first run has no warning at packaging. DCIC's pages are built with a page's title and then its sections at the third level, which a checker reports as headings that skip a level; `heading_levels`, by default, lifts each page's sections to the second level, what's under them with them, and says how many headings it moved ([How the book looks](appearance.md#headings-that-skip-a-level)). The four images the output check names are ones whose alt text on the site says nothing about them. The reports are worked through as in the first example.

### 2. An EPUB

A run with no `conversion.yaml` writes HTML only. To have an EPUB too, name both targets:

```bash
cat > conversion.yaml <<'EOF'
targets:
  html:
    format: html
  epub:
    format: epub3
EOF
python3 $T/bin/convert.py
```

```
Wrote output/epub/dcic-world.org-2025-08-27.epub: 80 page(s), 42 image(s), 0 without alternative text.
  4 image(s) have alternative text that may not describe them, listed in output/reports/book/image-alt-missing.csv, so the EPUB doesn't claim alternative text for its images.
  Claims: accessMode textual, visual; sufficient textual,visual; features structuralNavigation, tableOfContents, readingOrder, MathML.
  epubcheck ran on 1 EPUB(s).
Output check: 80 page(s) and 1 EPUB(s), 8 finding(s):
      8  image-alt-placeholder: an img's alt says nothing: punctuation, a word such as "image", a camera's name for a file, a default name
```

The EPUB is named for the identifier, and the claims are the accessibility metadata it declares, each checked against what the book holds. The EPUB passes [epubcheck](https://www.w3.org/publishing/epubcheck/) with no message at all, which the run checks for itself when epubcheck is installed ([Installation](installation.md#optional-the-full-validators) says how). With an EPUB target, the output check reads the EPUB's pages as well as the HTML, so the four images are counted twice, once in each. Once each has a row in `image-alt.csv`, the EPUB claims `alternativeText`, and that its text alone is sufficient ([What the package document claims](epub.md#what-the-package-document-claims)).

### 3. The round trip

The HTML this pipeline writes is also a source: converting it again should give the same book. `adopt-pages.py` makes a new project of a target's pages, with the book's name and contents, and the new project converts like any other:

```bash
python3 $T/bin/adopt-pages.py output/html -o ../dcic-check
cd ../dcic-check
python3 $T/bin/convert.py
```

```
80 page(s) written to ../dcic-check/src/book/, 0 renamed.
```

Then compare the two runs page by page:

```bash
python3 $T/util/compare-output.py ../dcic/output/html output/html
```

```
Pages: 80 in baseline, 80 in candidate, 80 in both
  80 identical, 0 differing
  …
    page links:        228, all resolve
  …
Runs agree.
```

All 80 pages are identical, and all 228 links between them resolve. So the pages you publish from this conversion are also a source you can keep the book in, edit as HTML, and convert again.

## A LaTeX book, from its repository to a tagged PDF

Joseph E. Fields's [*A Gentle Introduction to the Art of Mathematics*](https://github.com/osj1961/giam) (GIAM) is an open textbook kept as LaTeX on GitHub under the GFDL: nine chapters, each a file the master `\include`-s, with figures drawn in xfig that the book's own Makefile turns into LaTeX. This example converts it to HTML and an EPUB, then writes a copy of its LaTeX that builds a tagged PDF, and has the run make that PDF itself. Besides LaTeX itself, it needs `pdftocairo` for the drawings ([Installation](installation.md)) and, for the book's own build, `fig2dev` (`sudo apt install fig2dev`). The output below is from commit 167696e, with paths shortened to the file's name.

### Getting the files

```bash
mkdir -p ~/books/giam && cd ~/books/giam
git clone https://github.com/osj1961/giam src/book
```

The clone is the project's `src/book/`: the conversion reads it in place, never writes the author's files, and puts what it makes under `output/`. The settings go beside `src/`, at the project's top, outside the author's repository.

### 1. Which file is the book

```bash
python3 $T/bin/convert.py
```

```
3 files here are each a whole LaTeX document: GIAM-hw.tex, GIAM-solutions_manual.tex, GIAM.tex. Set latex.main to the one that is the book, or list them all when each is a part of it.
```

One set of chapters makes the textbook, a workbook, and a solutions manual, each with a master file of its own. Name the textbook's:

```bash
cat > conversion.yaml <<'END'
defaults:
  latex:
    main: GIAM.tex
END
```

### 2. The book's own build

```bash
python3 $T/bin/convert.py
```

```
GIAM.tex reaches 93 file(s) that aren't here: figures/Eratosthenes.tex, figures/if-then_flowchart.tex, figures/div_alg_flowchart.tex, figures/Euc_alg_flowchart.tex, figures/betweenness_example.tex, figures/transistor.tex, figures/series.tex, figures/parallel.tex, .... A book's own build often makes files like these (figures drawn by another program, say), and it has to run before the book is converted, since what it makes is what the conversion reads. Makefiles are here, Makefile, figures/Makefile: run make in the one that makes them. Nothing was converted.
```

The chapters `\input` figures that fig2dev writes from the xfig drawings, and the repository holds only the drawings. The conversion reads LaTeX, so the book's own build comes first:

```bash
(cd src/book/figures && make)
```

### 3. A first run

```bash
python3 $T/bin/convert.py
```

```
GIAM.tex is the book: 11 page(s), one for each file it \include-s, and 2 for what it holds itself, each part or chapter it sets between them a page of its own.
93 of 93 drawing(s) made images by LaTeX, in rendered/, each an SVG for the pages and the PDF LaTeX made of it, which a PDF from the pages and the latex target include.
Read from a copy of the LaTeX: 21 \ifthenelse on a boolean read as a toggle; 1 \cline or \cmidrule read as a whole rule; 50 line break in a minipage read as \newline; 1 space between words a command sets (\hspace, \quad, \hfill) kept as a space, which the reader dropped, running the words together; 10 PDF or EPS image made SVG; 6 image's scale written as the width it gives the image, where the reader dropped it and set the image at its natural size; 8 \ref to an enumerated item written as the item's number; 847 group or number after a command the reader takes whole kept apart from it, so it's read; 755 box (\fbox, \makebox, \resizebox, and the like) read as what it holds, which the reader dropped with it; 17 bibliography entry written out from BibTeX's .bbl, in the book's style, where the bibliography is; 16 citation written as the label LaTeX prints, linked to its entry; 65 reference or counter given the value LaTeX gives it.
Wrote output/reports/book/latex-conversion-macros-sample.tex: 3 macro(s) whose formulas texmath can't make MathML of, with a definition suggested for 2 and 1 for a person to define. Check it, then save it as latex-conversion-macros.tex in the project's folder.
37 LaTeX cross-reference(s) resolved to the section, id, or page they name.
table-headers: 102 data table(s): 4 needs-source, 98 new
table-headers: 95 table(s) have no sidecar row; prefilled rows are in output/reports/book/table-headers-new.csv -- paste them into sidecars/book/table-headers.csv
Wrote output/reports/book/table-captions-missing.csv (98 table(s) needing a description).
Wrote output/reports/book/image-alt-missing.csv (102 image(s) needing alt text).
Wrote output/reports/book/bare-links-new.csv (10 bare link(s) with no row in bare-links.csv).
Output check: 11 page(s), 380 finding(s):
    118  table-header-is-formula: a header cell holding only a formula, which NVDA doesn't announce as its column's header
    104  image-without-alt: an img element has no alt attribute
     62  vnu:error: the Nu HTML checker reported an error
     57  formula-shown-as-tex: a formula Pandoc couldn't convert, shown as its TeX
...
ERROR: project.yaml not found, so the book has no identifier or title.

Wrote output/reports/book/project-sample.yaml, with title, authors, language, contents from the master LaTeX file.
Edit it, move it to project.yaml, and run again.
...
```

LaTeX drew each of the 93 drawings as an SVG, and the pages are in `output/html/`: one for each chapter, one for what the master holds before them (the copyright page and acknowledgments), and one for the bibliography BibTeX made, which comes after them, with the book's 16 citations linked to it. The run stops at packaging, since nothing names the book yet, until step 5 does. The book was read from a copy put right for Pandoc's reader: GIAM's `\ifthenelse` chooses between the textbook and the workbook, which the reader would drop, so each is read as a toggle set as the master sets it. [LaTeX sources](latex.md) lists what is put right and why. Among these lines Pandoc warns 57 times that it couldn't make MathML of a formula and left it as TeX, and the output check finds the 57 on the pages, each by its TeX, as in Pandoc's:

```
[WARNING] Could not convert TeX math \; \rule[-3pt]{.5pt}{13pt} \;, rendering as TeX:
```

### 4. Definitions for the formulas

Those formulas use three of the book's own macros, and `output/reports/book/latex-conversion-macros-sample.tex` says which:

```latex
% \nrelR is used in 3 formula(s). The book has:
%   \newcommand{\nrelR}{\mbox{\raisebox{1pt}{$\not$}\rule{1pt}{0pt}{\textsf R}}}
% Only a person can say what this draws:
% \renewcommand{\nrelR}{}

% \restrict is used in 8 formula(s). The book has:
%   \newcommand{\restrict}[2]{#1 \,\rule[-4pt]{.25pt}{14pt}_{\,#2}}
% Suggested: it draws what this says; check that it means it.
\renewcommand{\restrict}[2]{#1 |_{ #2}}

% \suchthat is used in 49 formula(s). The book has:
%   \newcommand{\suchthat}{\; \rule[-3pt]{.5pt}{13pt} \;}
% Suggested: it draws what this says; check that it means it.
\renewcommand{\suchthat}{\mid}
```

GIAM draws "such that" and a function's restriction as bars made of rules, which say nothing to a screen reader; the suggestions say what they mean. `\nrelR`, "is not related to," is an R with a raised slash, and the sample leaves it to a person. Save the sample as `latex-conversion-macros.tex` at the project's top, beside `conversion.yaml`, with that line filled in:

```latex
\renewcommand{\nrelR}{\mathrel{\not R}}
```

The file is read after the book's preamble, so its definitions win over the book's. The book's own files are never changed; a `source` target, in step 6, writes them into its copy.

### 5. Name the book, and an EPUB

`output/reports/book/project-sample.yaml` holds what the master says about the book, its contents ending with the bibliography's page, named for the master and numbered (`GIAM-1`), with `type: bibliography`, which puts it in the back matter and marks it as a bibliography in the EPUB. Its title reads "A Gentle Introduction to the Art of Mathematics Version 3.2 N", since GIAM's `\title` sets the version below the title, so correct it, give the book an identifier, and move the file to `project.yaml` at the project's top. The values that say something about this book, once edited:

```yaml
project:
  identifier: giam-3.2
  title: A Gentle Introduction to the Art of Mathematics
  authors:
  - Joe Fields
  language: en
  contents:
  - GIAM
  - intro
  - logic
  - proof1
  - sets
  - proof2
  - rel
  - proof3
  - card
  - proof4
  - page: GIAM-1
    type: bibliography
```

Then name an EPUB target beside the HTML:

```bash
cat > conversion.yaml <<'END'
defaults:
  latex:
    main: GIAM.tex
targets:
  html:
    format: html
  epub:
    format: epub3
END
python3 $T/bin/convert.py
```

```
Read from a copy of the LaTeX: 21 \ifthenelse on a boolean read as a toggle; ...; 65 reference or counter given the value LaTeX gives it; the definitions in latex-conversion-macros.tex read after the preamble.
...
Wrote output/epub/giam-3.2.epub: 11 page(s), 104 image(s), 104 without alternative text.
  Claims: accessMode textual, visual; sufficient textual,visual; features structuralNavigation, tableOfContents, readingOrder, MathML.
  epubcheck ran on 1 EPUB(s).
Output check: 11 page(s) and 1 EPUB(s), 592 finding(s):
    242  table-header-is-formula: a header cell holding only a formula, which NVDA doesn't announce as its column's header
    104  image-empty-alt-not-decorative: alt is empty but the image is not marked aria-hidden="true"
    104  image-without-alt: an img element has no alt attribute
     74  table-without-headers-or-caption: a data table with no th and no caption
     62  vnu:error: the Nu HTML checker reported an error
      6  table-without-data-cells: a data table whose every cell is a header (th), with no body
```

No formula is left as TeX now: Pandoc warns about none, and every one in the book is MathML. The EPUB passes epubcheck. What's left is the reports: alt text for the 102 images and drawings, and headers and descriptions for the tables, among them the header cells that hold only a formula, which NVDA doesn't announce as their column's header ([Checking](checking.md), `table-header-is-formula`), worked through as in [the first example](#6-work-through-the-reports). Until then the EPUB doesn't claim `alternativeText`, and the check finds each image twice, once in the HTML and once in the EPUB.

### 6. A copy of the LaTeX that builds a tagged PDF

The book's PDF is LaTeX's to make. A `source` target writes the book's own files back with what the reports decided, and `tagging: "on"` makes them build with LaTeX's tagging, for a PDF a screen reader can follow. Add one:

```bash
cat >> conversion.yaml <<'END'
  tagged:
    format: source
    tagging: "on"
END
python3 $T/bin/convert.py
```

```
tagged: 154 LaTeX file(s) written, 3 of them changed: 0 image(s) and drawing(s) given alt text and 0 marked artifact, as keys LaTeX's tagging reads. 3 definition(s) from latex-conversion-macros.tex written after the preamble, as the conversion reads them. Made to build with LaTeX's tagging, with LuaLaTeX: \DocumentMetadata added, babel given main=english, so its main language is the book's, which it takes from \DocumentMetadata's lang otherwise, 2 pdftex option(s) and 1 pdfTeX setting(s) taken out, luatex85 loaded for LuaLaTeX, so a test for pdfTeX (\ifx\pdfoutput\undefined) takes it for pdfTeX and pdfTeX's commands work, 2 starred theorem(s) defined only when tagging hasn't, \centerline on a line of its own made a centered paragraph, unicode-math loaded, so each formula carries its MathML, with the OpenType Latin Modern fonts (TeX's own design) and a fallback for characters they lack, the PostScript font families the book names (ptm) set in TeX Gyre's OpenType clones, where installed, which the OpenType fonts' encoding has, its drawings in picture mode drawn with paths by pict2e, not a font's glyphs (picture_paths), its line breaks (\\, \newline, \linebreak, and \break) told to leave a space between their lines in the text a screen reader gets, where LaTeX's tagging ran the words on either side together, its parts' and chapters' headings told to leave a space between a heading's number and its title in the text a screen reader gets, where LaTeX's tagging ran them together ("Chapter 1Introduction"), its lists of contents, figures, or tables told to leave a space between an entry's number, its title, and its page number in the text a screen reader gets, where LaTeX's tagging ran them together ("1.1A section3"), 51 figure(s) and table(s) tagged where the text has them, not gathered at the end of the document, and 1 display formula(s) opening a paragraph in a center environment given \leavevmode.
tagged: the book's other master(s) written too, GIAM-hw.tex with 9 file(s) only it reaches, 0 image(s) and drawing(s) given alt text and 0 marked artifact, babel given main=english; GIAM-solutions_manual.tex, which reaches no file the others don't, 0 image(s) and drawing(s) given alt text and 0 marked artifact, babel given main=english, each made to build with LaTeX's tagging as the book's is; luatex85 loaded for LuaLaTeX in GIAM-hw.tex, GIAM-solutions_manual.tex, for a test for pdfTeX (\ifx\pdfoutput\undefined) and pdfTeX's commands.
```

The run also checks GIAM's class and packages against the LaTeX tagging project's status list, from TeX's `latex-tagging-status` package. TinyTeX doesn't install it, and then the run says how (`tlmgr install latex-tagging-status`); with it, the run says:

```
Tagging status of the book's class and packages (2026-09-27): partially compatible: hyperref, amssymb, amsmath, amsthm; unchecked: babel. The list only advises; https://latex3.github.io/tagging-project/tagging-status/ says why, and what to use instead where there's a replacement.
```

None of GIAM's is rated incompatible, and the copy builds clean below.

`output/tagged/` holds every file the master reaches, at the same paths, and the book's two other masters, the workbook and the solutions manual, with the exercise files only the workbook reaches. Both choose their class options with an old test for pdfTeX that LuaLaTeX fails, since LuaTeX has no `\pdfoutput`, and so would take LaTeX with dvips; the copy loads `luatex85` for LuaLaTeX, which gives it pdfTeX's commands, so the test takes LuaLaTeX for pdfTeX, as it does where one of the chapters uses it to choose `.pdf` figures over `.eps`. Lay it over a clean copy of the repository and build it with LuaLaTeX in place of the Makefile's pdfLaTeX, which runs out of memory on a tagged book this size. `latexmk`, which comes with TeX Live, runs BibTeX, makeindex, and as many LuaLaTeX passes as the book needs:

```bash
git clone src/book ../giam-tagged
cp -r output/tagged/. ../giam-tagged/
cd ../giam-tagged
(cd figures && make)
latexmk -lualatex GIAM
```

That's four LuaLaTeX passes, as many as GIAM's own Makefile makes with pdfLaTeX, in about eight minutes; without the MathML it takes four. Tagging's references settle over them too: a link to a figure or a table points at the number tagging gave its structure on the pass before, and until the numbers settle the log warns that some links' destinations have no structure. Settled, the PDF has 434 pages and no error, and its only tagging warnings are one for each of its 195 figures, for the alt text the book doesn't have yet. Each of its 4,521 formulas carries its MathML, both as structure a screen reader can walk and as an attached file, made from unicode-math's fonts, which have GIAM's look. Each figure's tags are where the text has the figure, so a screen reader meets it there, not at the end of the book. The definitions are in it too: `\suchthat` is the relation `\mid`, not a bar drawn with a rule. [veraPDF](https://verapdf.org/) passes it as PDF/UA-2:

```bash
verapdf --flavour ua2 --format text GIAM.pdf
```

```
PASS GIAM.pdf ua2
```

The workbook and the solutions manual build the same way after it, `latexmk -lualatex GIAM-hw` and `latexmk -lualatex GIAM-solutions_manual`, since they take their references to the textbook from its `.aux` (the `xr` package). They have 197 and 160 pages, as many as with pdfLaTeX, and both pass too.

That pass says less than it seems. With nothing in `image-alt.csv`, LaTeX gives each figure a placeholder for its alt text, `picture environment` or the image's file name, and veraPDF can't tell a placeholder from a description. Once the image-alt sidecar has the book's descriptions, the next run writes each into the copy, as `\begin{picture}[alt={...}]` or `\includegraphics[alt={...}]`, and the PDF built from it carries them. 93 of the drawings are in the files fig2dev writes, so their descriptions go into the copy's versions of those files, and running `make` in the copy again would write over them; the run says so. [LaTeX sources](latex.md#the-source-target) says what the copy changes and why.

### 7. The PDF, made by the run

A `pdf` target makes the same PDF in the run, from a copy of the book's sources that the run makes itself, and the output check runs on it with the pages:

```bash
cat >> conversion.yaml <<'END'
  pdf:
    format: pdf
END
python3 $T/bin/convert.py
```

```
Wrote output/pdf/giam-3.2.pdf: 434 page(s), built by LaTeX from the book's own files, made to build with LaTeX's tagging as a source target would make them: 0 image(s) and drawing(s) with alt text and 0 marked artifact, 57 table(s) with a header row and 13 with a header column declared, a person's or the census's, each formula with its MathML, its drawings in picture mode drawn with paths by pict2e, not a font's glyphs (picture_paths), a space between a line break's two lines in the text a screen reader gets, a space between a part's or a chapter's number and its title in the text a screen reader gets, a space between a contents entry's number, its title, and its page number in the text a screen reader gets, its figures and tables tagged where the text has them, and 195 figure(s) LaTeX gave a placeholder for alt text, which image-alt.csv can describe.
...
Output check: 11 page(s), 1 EPUB(s), and 1 PDF(s), 915 finding(s):
    242  table-header-is-formula: a header cell holding only a formula, which NVDA doesn't announce as its column's header
    104  image-empty-alt-not-decorative: alt is empty but the image is not marked aria-hidden="true"
    104  image-without-alt: an img element has no alt attribute
...
  giam-3.2.pdf: 128 pdf-table-header-is-formula: a header cell (TH) holding only a formula: NVDA reads it in the header row but announces no header on moving into its column, where it announces words beside a formula
  giam-3.2.pdf: 186 pdf-figure-alt-is-placeholder: a figure's alternative text in the PDF is the placeholder LaTeX writes for a drawing that has none, or says nothing about the figure otherwise: punctuation, a word such as "image", a camera's name for a file, a default name
  giam-3.2.pdf: 9 pdf-figure-alt-is-file-name: a figure's alternative text in the PDF is a file name, which is what LaTeX writes when an image has none
```

It differs from the `tagged` copy in one way: every table's headers are declared as the pages have them, the run's own guesses included (the output calls the guesser the census), where the copy, which goes back to the author, declares only what a person decided. The run with the other targets takes about nine minutes. The output check finds what veraPDF can't, the placeholders LaTeX gave the 195 figures, so the PDF is done when `image-alt.csv` is. With `pdf.from: pages` the PDF is made from the pages through Pandoc instead, as for a book from any other source: 324 pages, also passing PDF/UA-2, with the bibliography but without the index ([LaTeX sources](latex.md#the-pdf-target)).

## An OpenStax book, from its CNXML repository to a replicated archive

*Introduction to Sociology 3e*, from the CNXML sources OpenStax keeps on GitHub, with its lecture slides as a second part, to HTML, an EPUB, a PDF, a course cartridge, and remediated decks; then packed as a project archive, built again from that archive to the same bytes, revised, and compared. The output below is from a 20-processor desktop running Ubuntu 22.04 under WSL and a two-processor machine running Ubuntu 24.04, with TextbookImprover at commit ea8d4a0 (steps 10 and 11 at 9a7906d, on the two-processor machine alone) and the book at OpenStax's commit 1fb76e6; the two printed the same lines wherever both ran a step, and the times are the desktop's unless they say otherwise. The project's settings credit a sample adaptation made to test these steps, not a release.

### Getting the files

The book's sources are [OpenStax's repository for it](https://github.com/openstax/osbooks-introduction-sociology), which step 2 fetches at a commit, so nothing needs downloading by hand. The lecture slides are an instructor resource: create a free instructor account at [openstax.org](https://openstax.org), open the [instructor resources for *Introduction to Sociology 3e*](https://openstax.org/details/books/introduction-sociology-3e?Instructor%20resources), and download the enhanced lecture slides, which arrive as `Enhanced_Lecture_Slides-Sociology3e.zip`.

### 1. A project of its own

The book is one part, fetched from the repository at a commit and unpacked by the CNX unpacker; the slides are another, unpacked from the zip in `upstream/`:

```bash
mkdir -p ~/books/soc3e/upstream && cd ~/books/soc3e
mv ~/Downloads/Enhanced_Lecture_Slides-Sociology3e.zip upstream/
cat > project.yaml <<'EOF'
project:
  identifier: book-746f171e-0d6a-4ef2-b69d-367880872f4a
  title: Introduction to Sociology 3e
  subtitle: OERforge Edition
  language: en
  version: "1.0"
  license: CC-BY-NC-SA-4.0
  publisher: OERforge
  copyright: "© 2026 OpenStax. Changes © 2026 Robert Szarka."
  authors: [Tonja R. Conerly, Kathleen Holmes, Asha Lal Tamang]
  adapters:
    - name: Robert Szarka
      given: Robert
      family: Szarka
      orcid: 0000-0002-1107-5169
  based_on:
    - title: Introduction to Sociology 3e
      authors: [Tonja R. Conerly, Kathleen Holmes, Asha Lal Tamang]
      publisher: OpenStax
      copyright: © 2026 OpenStax
      license: CC-BY-NC-SA-4.0
      url: https://openstax.org/details/books/introduction-sociology-3e
      changes: Converted from its CNXML sources, with alt text, table headers, and links reviewed for accessibility. Minor corrections.
  parts:
    book:
      kind: book
      from:
        address: https://github.com/openstax/osbooks-introduction-sociology.git
        commit: "1fb76e647756ae883bb4f3867b1c0b61a78461bd"
        unpacker: cnx
    slides:
      kind: slides
      from: upstream/Enhanced_Lecture_Slides-Sociology3e.zip
      licenses:
        - pages: ["*"]
          each_page: true
          title: Introduction to Sociology 3e Enhanced Lecture Slides
          author: [Nicolas Simon, OpenStax]
          source: https://openstax.org/details/books/introduction-sociology-3e
          license: CC-BY-NC-SA-4.0
          changes: Remediated for accessibility.
EOF
```

The identifier is the one the CNX unpacker gives the book, made from OpenStax's own (its collection's UUID), which is fine for trying the steps; a release of the adaptation takes one of its own, once, and keeps it for life ([Project settings](project-settings.md)). The subtitle tells this adaptation from OpenStax's book, and every format records it: the EPUB as a second title, the PDF on its title page and in its XMP, the cartridge after a colon in its title. The book's authors are OpenStax's, and the person who made this copy is its adapter: the title page says "Adapted by", and the credit the verso asks a reuser to give names the title with its subtitle, then the authors, the adapters, and any editors. `copyright` is the whole line as a string; its `text` key is only words after a line made from `holder` and `year`. `based_on` credits the original as Creative Commons asks, with what was changed. The slides' `licenses` entry puts the credit to OpenStax's decks on a slide of its own, headed "Credits", at the end of each deck's page and PDF; in a part of decks, `each_page` changes nothing, since each deck is a file of its own ([Slides](slides.md)).

The commit is the repository's whole state, so the project names exactly the sources it was made from. OpenStax adds commits as it corrects its books; to take one, change the hash and fetch again.

### 2. Fetching

```bash
python3 $T/bin/fetch-project.py --list
python3 $T/bin/fetch-project.py
```

`--list` says what would be fetched and asks nothing:

```
Fetching the commit 1fb76e647756 of https://github.com/openstax/osbooks-introduction-sociology.git whole by git, at most 4.0 GB.
Each host sees this computer's address, and when it's asked.
```

The fetch itself took 3.7 seconds:

```
Fetching the commit 1fb76e647756 of https://github.com/openstax/osbooks-introduction-sociology.git whole by git, at most 4.0 GB.
Each host sees this computer's address, and when it's asked.
NOTE: Git 2.34 can't be held to the addresses its host was checked at, as Git 2.37 or later can, so a name whose answer changed after the check could lead it to another address. A newer Git closes that.
The part book's repository, at 1fb76e647756: 742 file(s) in output/work/fetched/book/.
  Left out, 6 of the commit's files that no unpacker reads and that a program or a coding assistant at work in the folder may take for its own settings or instructions (a name beginning with a dot, a HEAD beside objects and refs, CLAUDE.md, AGENTS.md): .devcontainer/devcontainer.json, .github/settings.yml, .gitignore, .gitpod.yml, .vscode/settings.json, and 1 more.
Fetched and checked: 0 file(s) laid out, 1 part's repository.
```

The NOTE is Ubuntu 22.04's Git, which is older than 2.37 ([Requirements](installation.md#requirements)); with a newer Git it isn't printed. The repository's files are in `output/work/fetched/book/`, which a run unpacks and never changes; the six left out are the repository's own files for the tools its authors use and a `.DS_Store`, none of them the book's. A fetch that fails is often the network rather than the repository: a plain `git fetch` of the same commit, in an empty folder, says which. A run itself never touches the network. This book keeps no exercises in OpenStax's exercise bank; from one that does, the same command fetches them too ([below](#an-openstax-book-that-keeps-its-exercises-in-the-exercise-bank)).

### 3. A first run

```bash
python3 $T/bin/convert.py --quiet
```

It took about two minutes on the two-processor machine. `--quiet` leaves out the commands the run starts, one line each, which it prints by default. Each part is unpacked into its folder in `src/`, then checked:

```
Part book (src/book/):
NOTE: project.yaml is left as it is; the settings unpacking would have written there are in output/reports/book/project-unpacked.yaml, to copy from.
output/work/fetched/book unpacked into src/book/ (487 file(s)), which was empty.
html: built, since nothing records an earlier build of it.
table-headers: 21 data table(s): 21 new
table-headers: 21 table(s) have no sidecar row; prefilled rows are in output/reports/book/table-headers-new.csv -- paste them into sidecars/book/table-headers.csv
[figures-and-tables] data table has no header row and no declaration: Table 11.1 Percentage of Race and Hispanic Origin Population 2019 (Table courtesy of U.S. Census Bureau) (10 rows x 2 columns)
Wrote output/reports/book/image-alt-missing.csv (87 image(s) needing alt text).
Wrote output/reports/book/bare-links-new.csv (776 bare link(s) with no row in bare-links.csv).
1 value(s) in the sidecars were drafted by TextbookImprover or a model and not yet reviewed (table-captions.csv 1); they're used as they stand. Put a name or initials in a row's Reviewed column once a person has checked it.
Output check: 243 page(s), nothing found.
WARNING: contents not specified; using guessed order.
...
Part slides (src/slides/), which no target names: checked, its reports written, nothing built. A target with part: slides builds it.
upstream/Enhanced_Lecture_Slides-Sociology3e.zip unpacked into src/slides/ (22 file(s)), which was empty.
NOTE: 1 file(s) here are left out (OpenStax_Sociology_3e_LectureSlides_Introduction.docx): the part slides is slides (project.kind), and a slides run reads decks, PowerPoint or Markdown.
Checked 21 deck(s): 115 finding(s): 15 errors, 98 warnings, 2 notes.
Wrote output/reports/slides/image-alt-missing.csv (85 picture(s) and object(s) needing alt text).
Wrote output/reports/slides/slide-titles-new.csv (21 slide(s) with no title, or with a title an earlier slide has, and deck(s) whose properties' title isn't their first slide's).
Wrote output/reports/slides/reading-order-new.csv (8 slide(s) read in another order than they're laid out).
```

Among them are 87 lines naming an image whose alt text is longer than 120 characters. OpenStax writes long descriptions, and the 87 are the images `image-alt-missing.csv` lists. The unpacker wrote `conversion.yaml`, with the footer OpenStax asks every page of a copy to carry ("Access for free at openstax.org.") and no targets, so the run built HTML alone; `pdf-layout.yaml`, the PDF's page; and one table's description, Table 7.2's, drafted from the table into `sidecars/book/table-captions.csv`, which is the drafted value the run counts. What it would have put in `project.yaml` is in `output/reports/book/project-unpacked.yaml`, the book's outline among it. The slides part has no target yet, so it's checked and its reports written; the Word file in the zip is OpenStax's notes for instructors, not a deck.

`pdf-layout.yaml` is the PDF target's default page (`bin/pdf-layout.yaml`), copied for this book to change, with the face OpenStax's design for it sets its text in, IBM Plex Serif, which the unpacker knows from the style the repository names ([A CNXML book as the source](cnx-input.md#typefaces)). The copy keeps the values it was made with whatever the default becomes.

### 4. The outline, the credit pages, and the targets

The outline goes into `project.yaml`, with the four pages the run writes itself that the unpacker places around it: a title page and a verso before it, then the contents, and a colophon at the end. The six targets go into `conversion.yaml`:

```bash
sed -n '/^  contents:/,$p' output/reports/book/project-unpacked.yaml >> project.yaml
cat >> conversion.yaml <<'EOF'
targets:
  html:
    format: html
  epub:
    format: epub3
  pdf:
    format: pdf
  slides-remediated:
    part: slides
    format: source
  slides-pages:
    part: slides
    format: html
  slides-pdf:
    part: slides
    format: pdf
EOF
```

The title page reads:

```
Introduction to Sociology 3e
OERforge Edition
Version 1.0
By Tonja R. Conerly, Kathleen Holmes, and Asha Lal Tamang.
Adapted by Robert Szarka.
Published by OERforge.
```

The verso, on its back in the PDF, holds the copyright line and the license, the credit to the original ("Adapted from *Introduction to Sociology 3e*, by Tonja R. Conerly, Kathleen Holmes, and Asha Lal Tamang, published by OpenStax, © 2026 OpenStax, used under CC BY-NC-SA 4.0." and the `changes`), and the credit a reuser should give. Without a verso or a colophon in `contents`, the credit to the original is written nowhere but in the metadata, so place one. `generate: toc` is where the Contents goes; without it, the PDF's would follow the title page and the verso all the same. The colophon says how the copy was made, and with `review: true` how much of the text added to make the book accessible was drafted and how much a person has checked (step 5). [Contents](contents.md#pages-that-textbookimprover-writes) describes all four.

A target with `part: slides` builds the decks: `source` writes each deck back as a remediated PowerPoint file, `html` as a page, and `pdf` as a PDF ([Slides](slides.md)).

### 5. The sidecars

The first run's reports list 21 tables, 87 images, and 776 bare links in the book, and 85 pictures, 21 deck titles, and 8 reading orders in the decks. Each decision goes in a sidecar in `sidecars/book/` or `sidecars/slides/` ([Filling in sidecars](sidecars.md)).

For this example, Claude, Anthropic's model, drafted every row from the reports, each marked `Claude Opus 5.5` in its `Drafted by` column (`drafted-by` in `table-headers.csv`, whose columns are lowercase), so that each is known for a model's until a person has checked it. A drafted value is used as it stands. Copying the reports' rows into the sidecars and filling them in by hand works the same way, with `Drafted by` left blank. What was drafted:

- **`table-headers.csv`:** all 21 tables: 16 with `both` (a header row and a header column); Table 11.1 with `first-column`, since its first column names each row and it has no header row; and 4 with `first-row`, the run's guess, kept and marked `TI`.
- **`table-captions.csv`:** Table 7.2's description, in place of the unpacker's.
- **`image-alt.csv`:** the book's 87 images: 77 described, all but one in 120 characters or fewer, and 10 left blank, which keeps OpenStax's description, for a chart or a diagram whose long description is its content.
- **`bare-links.csv`:** all 776 links: 12 with a replacement address (a university library's proxy address replaced by the source's own, a publisher's page for an article by the article's DOI) and the rest left as they are.
- **`sidecars/slides/image-alt.csv`:** the decks' 85 pictures and objects: 74 described, 10 left blank to keep the description they have, and one marked `[decorative]`, the background picture the layouts of 15 decks repeat, whose alt text was its file name.
- **`sidecars/slides/reading-order.csv`:** one slide, Chapter 1's slide 16, in the order the run drafted from its layout (`Drafted by` is `TI`). The other 7 drafted orders weren't copied in, so those slides are read as they were, and the output check names them.
- **`sidecars/slides/slide-titles.csv`:** each deck's own title, "Introduction to Sociology 3e, Chapter 1: An Introduction to Sociology" and so on, in place of the second edition's titles OpenStax left in the files' properties.

Run again, and the run uses them and counts them:

```bash
python3 $T/bin/convert.py --quiet
```

```
table-headers: 21 data table(s): 21 declared
[figures-and-tables] alt text from …/soc3e/sidecars/book/image-alt.csv is 346 characters (limit 120): media/Soc3e_11_03_03.jpg
111 value(s) in the sidecars were drafted by TextbookImprover or a model and not yet reviewed (image-alt.csv 77, table-captions.csv 1, table-headers.csv 21, bare-links.csv 12); they're used as they stand. Put a name or initials in a row's Reviewed column once a person has checked it.
...
slides-remediated: 21 deck(s) written, 21 of them changed: 74 picture(s) and object(s) given alt text and 15 marked decorative, …, and 21 given a title in the file's properties, from slide-titles.csv.
slides-remediated: 1 slide(s) put in the reading order reading-order.csv gives.
97 value(s) in the sidecars were drafted by TextbookImprover or a model and not yet reviewed (image-alt.csv 75, slide-titles.csv 21, reading-order.csv 1); they're used as they stand. Put a name or initials in a row's Reviewed column once a person has checked it.
```

A row the draft left blank, a link kept as it is or an image keeping OpenStax's description, isn't a value, so it isn't counted. The one description still over the limit is a diagram whose 923 characters were drafted down to 346: a description that long belongs in the page's text, where every reader gets it, which is the change step 10 makes.

**Reviewing the drafts.** Reviewing a row is reading it against what it describes and then saying so in its `Reviewed` column (`reviewed` in `table-headers.csv`), with a name or initials and, if you like, the date. Open the sidecar in a spreadsheet and save it as "CSV UTF-8" ([Use a spreadsheet program](sidecars.md#use-a-spreadsheet-program)), or edit it as text. To accept a draft, fill in `Reviewed` and change nothing else. To change one, write the value you want and fill in `Reviewed`; keep `Drafted by` where you've only touched up what was drafted, and clear it where the value is now yours, which then counts as a person's. File by file:

- **`table-headers.csv`.** Look at the table on its page (`source` names it, `label` and `preview` begin it) and check `headers`. Accepting Table 1.1's `both`:

  ```
  key,headers,split-at,caption-rows,part-captions,source,label,preview,drafted-by,reviewed
  5348c3ed…,both,,,,1-3-theoretical-perspectives-in-sociology.html,Table 1.1 Sociological Theories or Perspectives …,Sociological Theories/Pa | Level of Analysis | Focus,Claude Opus 5.5,RS 2026-12-16
  ```

  Changing one: where a table's first column turns out to be data, not the rows' names, `both` becomes `first-row`, and `drafted-by` is cleared, since that decision is the reviewer's. Never change `key`, which is how the row finds its table.

- **`image-alt.csv`.** Look at the image and read `Alt`, with OpenStax's description in `CurrentAlt` beside it. Accepting one:

  ```
  Image,Alt,Source,Reason,CurrentAlt,Drafted by,Reviewed
  1-1-what-is-sociology/media/CNX_Soc2e_Figure_01_01_002.jpg,"Four hikers, the leader using a wheelchair, walk a path through a dense forest, all with backpacks.",1-1-what-is-sociology,too long (123 characters),…,Claude Opus 5.5,RS
  ```

  Changing one: the draft for the portraits in section 1.2, "Portraits of Plato and Aristotle, Confucius, Khaldun, Voltaire, and Mary Wollstonecraft.", becomes "Portraits of Plato and Aristotle, Confucius, Ibn Khaldun, Voltaire, and Mary Wollstonecraft.", touched up from the draft, so `Drafted by` stays and `Reviewed` is filled in. A blank `Alt` keeps OpenStax's description; `[decorative]` says the image carries no meaning. For Soc3e_11_03_03.jpg, the better change is to move the description into the page's text in `src/book/` and shorten the alt text to say what the diagram is, as step 10 does.

- **`table-captions.csv`.** Read the description against Table 7.2 and accept it, or rewrite it and clear `Drafted by`:

  ```
  Label,Description,Source,Excerpt,Drafted by,Reviewed
  Table 7.2,"Seven theories of deviance in three groups, functionalism, conflict theory, and symbolic interactionism, each with its associated theorist and what it says deviance arises from.",7-2-theoretical-perspectives-on-deviance-and-crime,,Claude Opus 5.5,RS
  ```

- **`bare-links.csv`.** Check that a `Replacement` goes where the original went: the Census Bureau's report at its own address rather than through a university library's proxy, which a reader outside that library can't use. Accept it as above. A row with neither `Replacement` nor `Title` keeps the link as it is, and needs nothing; give it a `Title` to add a tooltip ([Bare links](bare-links.md)).

- **`sidecars/slides/image-alt.csv`.** As the book's, except that a picture's row covers every copy of it in every deck. Accepting `[decorative]` for the background picture each deck's layout repeats, whose alt text was its file name (`medium_covers_Page_2.png`), is filling in `Reviewed`; changing it is writing a description in its place.

- **`sidecars/slides/slide-titles.csv`.** Accept "Introduction to Sociology 3e, Chapter 1: An Introduction to Sociology", or shorten it to "Chapter 1: An Introduction to Sociology" and fill in `Reviewed`. A blank `Title` keeps the title in the deck's properties.

- **`sidecars/slides/reading-order.csv`.** Read the slide in the order `Order` gives (its shapes are listed in `Shapes`) and accept it, or write the order you want, by the shapes' numbers.

Run again: the count of drafted values not yet reviewed falls as `Reviewed` fills, and with `review: true` the colophon says the same in a sentence, as it read for this example, with nothing reviewed yet: "Of the text added to make this book accessible, Claude Opus 5.5 drafted the descriptions of 77 images, none yet checked by a person; … TextbookImprover drafted the header cells of 4 tables, none yet checked by a person; Claude Opus 5.5 drafted the text of 12 links, none yet checked by a person." Until every drafted value is reviewed, the `changes` sentence in `project.yaml` should say no more than has been done.

### 6. Correcting the text

Two mistakes in OpenStax's text turned up while reading the pages: a doubled full stop after a link in the Further Research box of section 5.1 (`…known as the Heinz dilemma.</link>.` in the CNXML), and the words "Skull and Bones Society" in chapter 7's Further Research box linked to the address of the Heinz dilemma's page. Both are in OpenStax's sources, not made by the conversion. The pages in `src/book/` are the book from now on, so correct them there, in `5-further-research.html` and `7-further-research.html`; the repository's files in `output/work/fetched/book/` are left as fetched. Each later run says how many files differ from what the commit unpacks to:

```
src/book/ no longer matches what output/work/fetched/book unpacks to: 0 file(s) added, 2 changed, 0 removed (--src-status lists them). The run reads the folder as it is.
```

Say so in `based_on`'s `changes` ("Minor corrections." here), and consider telling OpenStax.

### 7. The full build

```bash
python3 $T/bin/convert.py --quiet --zip
```

It took 18 minutes. The book's part:

```
html: built, since its settings changed.
epub: built, since its settings changed.
pdf: built, since its settings changed.
Wrote output/epub/book-746f171e-0d6a-4ef2-b69d-367880872f4a.epub: 247 page(s), 244 image(s), 0 without alternative text.
  Claims: accessMode textual, visual; sufficient textual; features structuralNavigation, tableOfContents, readingOrder, alternativeText.
Wrote output/pdf/book-746f171e-0d6a-4ef2-b69d-367880872f4a.pdf: 1033 page(s); the book's 246 page(s) hold 244 image(s), 0 without alternative text.
  epubcheck ran on 1 EPUB(s).
  The Nu HTML checker ran on 247 page(s); 1312 informational message(s) not listed.
Output check: 247 page(s), 1 EPUB(s), and 1 PDF(s), nothing found.
Wrote output/packages/cartridge/book-746f171e-0d6a-4ef2-b69d-367880872f4a.imscc (38.5 MB, 492 entries).
```

and the decks':

```
Output check: 21 deck(s), 26 finding(s): 26 warnings.
  - `pptx-alt-too-long` ×11: alt text longer than images.alt_max_chars
  - `pptx-tab-table` ×8: text laid out in columns with tabs, which is read as a run of words rather than as a table
  - `pptx-reading-order` ×7: a slide whose shapes are read in a different order from how they sit, top to bottom and left to right (Check Reading Order)
Wrote 21 PDF(s) in output/slides-pdf, one for each deck, through ltx-talk: 564 page(s); the slides 16:9 (the default) for 21.
Output check: 21 page(s) and 21 PDF(s), nothing found.
```

The PDF took 10 of the 18 minutes, one LuaLaTeX build, which uses one processor however many the machine has. The decks' PDFs are built side by side, up to four at a time as memory allows ([What a run may use](layout.md#what-a-run-may-use)). The decks' remaining warnings are what a sidecar can't answer: 11 descriptions OpenStax wrote long, which their rows left as they are, 8 slides with columns made of tabs, and the 7 reading orders left as they were (step 5).

A later run builds only what its changes reach: one that changes only a deck's sidecar leaves the book's targets up to date.

### 8. Packing and checking

```bash
python3 $T/bin/pack-project.py --with-outputs --built-by "Robert Szarka" --built-by-orcid 0000-0002-1107-5169
python3 $T/bin/unpack-project.py --check output/archives/soc3e-1.0.tiproj
```

Packing took 27 seconds:

```
NOTE: It holds the build's record, output/ti-build.yaml, as a copy made to travel.
NOTE: It holds the build's 800 output(s) and report(s), and its crate describes the build as a Process Run Crate.
NOTE: Not packed: upstream/Enhanced_Lecture_Slides-Sociology3e.zip, recorded in the manifest by name, size, and hash; --with-upstream packs it.
Packed 1319 file(s) of book-746f171e-0d6a-4ef2-b69d-367880872f4a version 1.0 into output/archives/soc3e-1.0.tiproj (419.6 MB); ti-archive.yaml at the project's top records them.
```

and the check 14:

```
NOTE: 1 file(s) its manifest records aren't in it: upstream/Enhanced_Lecture_Slides-Sociology3e.zip (packed with --with-upstream, an archive holds them).
soc3e-1.0.tiproj is a valid project archive of book-746f171e-0d6a-4ef2-b69d-367880872f4a version 1.0, 1320 file(s).
```

The archive holds the settings, the sidecars, both parts' folders in `src/` (the book's pages with the two corrections, the decks as unpacked), the build's record, and, with `--with-outputs`, everything the build made, so a library or a reader can open the book without building it ([Project archives](archives.md)). It doesn't hold the slides' zip unless `--with-upstream` says to, since `src/slides/` is what builds; nor OpenStax's repository, which no option packs: `project.yaml`, which the archive holds, names its address and commit, and the archive's crate records them, so `fetch-project.py` can fetch it again. `--built-by` names who ran the build in the archive's description of it, its crate, which never takes a name from the computer's user name.

The build ran at `--trust-latex yes`, a project folder's default, and a replication builds at `onlysafe` unless told otherwise, since an archive may be anyone's. Packing says nothing of it: all the LaTeX this book supplies is its formulas and its PDF's page, `pdf-layout.yaml`, every field of which is on the list `onlysafe` takes ([Page settings allowed for a book that you don't trust](appearance.md#page-settings-allowed-for-a-book-that-you-dont-trust)), so the build would be replicated as recorded at that level ([How far a book's LaTeX is trusted](layout.md#how-far-a-books-latex-is-trusted)).

Packing also wrote `ti-archive.yaml` at the project's top. From now on, a run whose inputs differ from what it records under this identifier and version stops (step 10).

### 9. Replicating the build

```bash
cd ~/books
python3 $T/bin/unpack-project.py --replicate soc3e/output/archives/soc3e-1.0.tiproj
```

It extracts the archive into a folder of its own, builds it as its record says it was built, at the moment the record gives, and compares each output with the archive's. It took 15 minutes:

```
NOTE: The recorded build ran at --trust-latex yes, and this one runs at --trust-latex onlysafe, which is stricter: where the archive holds what it refuses, the build is refused, and its outputs may differ from the record's. --trust-latex yes builds it as it was built.
Replicating the build soc3e-1.0.tiproj's record describes, in .replicating-1xzyczif/project/, at its moment (1797397275), with --zip --trust-latex onlysafe.
NOTE: the recorded build had no ti-archive.yaml at the project's top, so the archive's is set aside while it's built again.
NOTE: REVEALJS_DIR named a folder, which an archive doesn't hold; it wasn't set.
...
6 of the run's reports differ from the record's, are new, or are missing; they say how a run went, the checkers' versions among it, and aren't compared.
Replicated: each of the 789 output(s) the record lists, the reports aside, came out the same.
```

It builds at `onlysafe`, a replication's default, stricter than the recorded build's `yes`, as the first line says, and takes all of this book's LaTeX (step 8): every output came out byte for byte the same, and it exits 0. `REVEALJS_DIR` was set in the shell the book was built in, as [Installation](installation.md) suggests for a newer reveal.js; a replication never sets a variable that names a folder, since the archive can't hold the folder, and this book has no `revealjs` target, so it changes nothing. A replication on another machine says, before the reports' line, each value its software has that the record's doesn't, which is how a difference in the outputs is traced to its cause.

### 10. A new version

Step 5 left one description over the limit: figure 11.5's, a diagram of the cycle of implicit bias and structural racism, which Claude drafted down from OpenStax's 923 characters to 346. A description that long belongs in the page's text, where every reader gets it, with alt text that says what the figure is and where its description is. In `src/book/11-3-prejudice-discrimination-and-racism.html`, after the figure (the `</figure>` after its caption, "Implicit Bias and Structural Racialization (Osta and Vasquez 2021)"), add a paragraph:

```html
<p id="figure-11-5-description">Figure 11.5 draws the vicious cycle as three arrows in a circle, each leading to the next, around a center where implicit bias and structural racism each lead to the other. The first arrow is history, policies, and practices: race was created to justify enslaving people from Africa, and policies and practices that consolidate and protect power give people called White unearned economic, cultural, and political advantage, and people of color disadvantage, in voting rights, FHA loans, residential segregation, access to education, green space, resources, safety, and healthcare, and jobs, hiring, and advancement. They lead to the second, inequitable outcomes and racial disparities: outcomes and experiences resulting from policy decisions in health, housing, employment, education, and life expectancy. These lead to the third, priming, associations, and assumptions: dominant narratives about race, coupled with racialized structural arrangements, prime us to believe that people of color are inferior to White people. And those lead back to history, policies, and practices.</p>
```

It's OpenStax's description, read against the figure and written as prose, with two of its slips corrected ("beelove", and "Politics" where the figure has "Policies"). Then, in `sidecars/book/image-alt.csv`, give the figure's row a short `Alt`:

```
11-3-prejudice-discrimination-and-racism/media/Soc3e_11_03_03.jpg,"A cycle of three arrows around implicit bias and structural racism, described in the text after the figure.",…
```

The row keeps `Claude Opus 5.5` in `Drafted by`, since the value is still a draft for a person to review (step 5).

1.0 is packed, so its inputs are settled, and the next run stops:

```bash
cd ~/books/soc3e
python3 $T/bin/convert.py --quiet --zip
```

```
The book's inputs have changed since book-746f171e-0d6a-4ef2-b69d-367880872f4a version 1.0 was recorded in ti-archive.yaml (2 file(s): sidecars/book/image-alt.csv, src/book/11-3-prejudice-discrimination-and-racism.html; all of them in output/reports/archive-changes.csv).
If this is your book, run again with --new-version to make it version 1.1, which writes the settings for it to project-revised.yaml for you to copy in.
If you're adapting someone else's book, run again with your name as its adapter:
    --new-adapter "Your Name" [--publisher "Your Institution"]
or, if your changes make it a new work of your own, with --new-author instead; either writes project-adapted.yaml, with an identifier of its own and the original in project.based_on.
To build it anyway, not as a release, run again with --draft. Nothing was built.
```

This is a new version of the same book:

```bash
python3 $T/bin/convert.py --new-version
mv project-revised.yaml project.yaml
python3 $T/bin/convert.py --quiet --zip
python3 $T/bin/pack-project.py --with-outputs --built-by "Robert Szarka" --built-by-orcid 0000-0002-1107-5169
python3 $T/bin/compare-projects.py output/archives/soc3e-1.0.tiproj output/archives/soc3e-1.1.tiproj
```

`project-revised.yaml` differs from `project.yaml` in its version alone, 1.1. The build, which took 21 minutes on the two-processor machine, begins:

```
NOTE: ti-archive.yaml records book-746f171e-0d6a-4ef2-b69d-367880872f4a version 1.0; this is version 1.1, so it's built as a revision of it.
```

and no longer finds figure 11.5's description over the limit. The comparison, which took 7 seconds and exits 1 because the two differ:

```
soc3e-1.0.tiproj: an archive, book-746f171e-0d6a-4ef2-b69d-367880872f4a version 1.0, released 2026-12-16
soc3e-1.1.tiproj: an archive, book-746f171e-0d6a-4ef2-b69d-367880872f4a version 1.1, released 2026-12-16
soc3e-1.1.tiproj came from soc3e-1.0.tiproj: a revision of it.
  project.version: "1.0" → "1.1"
33 file(s) changed, 1 file(s) added.
  changed  output/epub/book-746f171e-0d6a-4ef2-b69d-367880872f4a.epub (output): compared by its hash
  changed  output/html/11-3-prejudice-discrimination-and-racism.html (output): 18 line(s) added, 1 removed
  changed  output/html/title-page.html (output): 1 line(s) added, 1 removed
  changed  output/html/verso.html (output): 1 line(s) added, 1 removed
  changed  output/packages/cartridge/book-746f171e-0d6a-4ef2-b69d-367880872f4a.imscc (output): compared by its hash
  changed  output/packages/cartridge/imsmanifest.xml (output)
  changed  output/pdf/book-746f171e-0d6a-4ef2-b69d-367880872f4a.pdf (output): compared by its hash
  added    output/reports/archive-changes.csv (output)
  changed  output/reports/book/metadata-stripped.csv (output): 243 line(s) added, 243 removed
  changed  output/slides-pdf/IntroductiontoSociology3e-Ch01.pdf (output)
  ...
  changed  output/slides-pdf/IntroductiontoSociology3e-Ch21.pdf (output)
  changed  project.yaml (settings): 1 change(s) inside it
      project.version: "1.0" → "1.1"
  changed  sidecars/book/image-alt.csv (sidecar, book): 1 change(s) inside it
      row 11-3-prejudice-discrimination-and-racism/media/Soc3e_11_03_03.jpg: Alt "A cycle of three arrows around implicit bias and structural racism: priming, associations, and assu…" → "A cycle of three arrows around implicit bias and structural racism, described in the text after the…"
  changed  src/book/11-3-prejudice-discrimination-and-racism.html (source, book): 1 line(s) added, 0 removed
  changed  ti-build.yaml (build record)
```

The inputs that changed are the page, the sidecar's row, and the version. The page's HTML has the paragraph and the new alt text; the title page and the verso show the version; the EPUB, the PDF, and the cartridge carry all three. The report of the metadata taken out of the PDF's pictures names each picture by its object in the PDF, and the paragraph moved them all. The decks' PDFs were built again, since the project's settings changed, and differ from 1.0's in the date and time in their metadata alone. `--diff src/book/11-3-prejudice-discrimination-and-racism.html` shows the paragraph, and `--report` writes every difference to a CSV ([Comparing two versions](archives.md#comparing-two-versions)).

A correction like this is a new version. A release of this book as someone's own would take an identifier of its own instead, and credit OpenStax's as this one does.

**The PDF's links.** The default page colors a PDF's links blue, `#005AC8`, which it names `oerlink` ([The PDF's page](appearance.md#the-pdfs-page)). This book's `pdf-layout.yaml` was copied before the default did, and a copy keeps the values it was made with, so its links are black. A copy made since has the blue links already. To color an older copy's, add to it:

```yaml

# Links in the default's blue, oerlink, and the contents in black.
colorlinks: true
linkcolor: oerlink
urlcolor: oerlink
citecolor: oerlink
filecolor: oerlink
toccolor: black
```

The build defines `oerlink` wherever links are colored. Like any change to an input, it makes a new version. Don't add the lines to a copy that has them: a key given twice stops the build.

### 11. Building from an archive

An archive can be built straight from, into a folder of its own:

```bash
cd ~/books
python3 $T/bin/convert.py soc3e/output/archives/soc3e-1.1.tiproj --into soc3e-1.1-built --quiet --zip
```

The archive's path comes first, before any option. The build holds the book's LaTeX to `--trust-latex onlysafe`, an archive's default, since an archive may be anyone's, and takes this book's, its formulas and its PDF's page, as step 8 says. It took 20 minutes on the two-processor machine:

```
soc3e/output/archives/soc3e-1.1.tiproj: a project archive of book-746f171e-0d6a-4ef2-b69d-367880872f4a version 1.1, extracted into soc3e-1.1-built/; building it there. Its 795 output(s) weren't extracted, since this run makes its own: unpack-project.py extracts them, and --replicate compares a build with them.
Part book (src/book/):
output/work/fetched/book isn't in the project, so src/book/ is read as it is, its files the part's own (a project archive records the file without holding it).
...
Output check: 247 page(s), 1 EPUB(s), and 1 PDF(s), nothing found.
...
Part slides (src/slides/):
upstream/Enhanced_Lecture_Slides-Sociology3e.zip isn't in the project, so src/slides/ is read as it is, its files the part's own (a project archive records the file without holding it).
...
```

The rest is as step 10's build. `soc3e-1.1-built/` is a project like the one it was packed from, with neither the repository nor the zip, which its folders in `src/` stand in for; a person given the archive builds the book from it without fetching anything. Unlike a replication, it compares nothing with the archive's outputs.

## An OpenStax book that keeps its exercises in the exercise bank

*Principles of Data Science*, from its CNXML repository to HTML and a course cartridge. Its repository holds its pages but not its 136 end-of-chapter exercises, which OpenStax keeps in its exercise bank, so fetching them is part of getting the book. The rest goes as the example above does: its outline, its credits, its sidecars, and its other formats. The output is from Ubuntu 22.04 with Pandoc 3.15 and bubblewrap (2026-12-24), at OpenStax's commit cc5a81d.

### 1. A project of its own

```bash
mkdir -p ~/books/data-science && cd ~/books/data-science
cat > project.yaml <<'YAML'
project:
  title: Principles of Data Science
  language: en
  license: CC-BY-NC-SA-4.0
  parts:
    book:
      kind: book
      from:
        address: https://github.com/openstax/osbooks-principles-data-science.git
        commit: "cc5a81d59c7d9b8b153a2297098e89dfaca7b2d3"
        unpacker: cnx
YAML
```

### 2. Fetching the book and its exercises

```bash
python3 $T/bin/fetch-project.py
```

It says what it will ask for, and of whom, then fetches the repository:

```
Fetching the commit cc5a81d59c7d of https://github.com/openstax/osbooks-principles-data-science.git whole by git, at most 4.0 GB.
Each host sees this computer's address, and when it's asked.
Then, where the repository is an OpenStax book's, the exercises it keeps in OpenStax's exercise bank (exercises.openstax.org), with their pictures: how many is known once it's here.
The part book's repository, at cc5a81d59c7d: 300 file(s) in output/work/fetched/book/.
  Left out, 7 of the commit's files that no unpacker reads and that a program or a coding assistant at work in the folder may take for its own settings or instructions (a name beginning with a dot, a HEAD beside objects and refs, CLAUDE.md, AGENTS.md): .devcontainer/devcontainer.json, .github/settings.yml, .gitignore, .gitpod.yml, .vscode/settings.json, and 2 more.
```

Then it finds which exercises the book embeds, and fetches those the cache lacks:

```
Fetching 136 exercise(s) of the part book, and the pictures they show, from OpenStax's exercise bank (exercises.openstax.org) and wherever it keeps its pictures, into the cache (~/.cache/textbookimprover/cnx-exercises).
The part book's exercises: 136 of 136 in the cache now, with 9 new picture(s).
Fetched and checked: 0 file(s) laid out, 1 part's repository.
```

The 136 answers and nine pictures are 2.7 MB. They're in your cache rather than in the project, so a second project made from the book fetches none of them, and running the command again asks nothing. `--list` says what would be fetched and fetches nothing; before the repository is here, it can't say how many exercises there are.

### 3. A first run

```bash
python3 $T/bin/convert.py --quiet
```

```
output/work/fetched/book unpacked into src/book/ (328 file(s)), which was empty.
...
Output check: 112 page(s), 275 finding(s):
...
Wrote output/packages/cartridge/imsmanifest.xml: 112 page(s), 213 asset(s).
```

No warning about the exercise bank means every exercise is in its place. Without step 2's exercises, the run would name how many are left out, each a sentence saying so on its page, and the command that fetches them ([A book a run unpacks](cnx-input.md#a-book-a-run-unpacks)). It would have to be given an empty `src/book/` to put them in, so fetch before the first run.

### 4. Checking the exercises

`output/reports/book/unpack-report.csv` says what the unpacker couldn't do. A row `exercise-missing` is an exercise the bank didn't give; this book has none. It has 66 rows of `exercise-solutions-not-public`:

```
m00013,exercise-solutions-not-public,"#exercise/DS_Ch01_Sec03_CT1: the bank gives its question, not its answer"
```

Those 66 questions are in the book, and their answers aren't in its answer key: every critical thinking question, 56, and ten of the quantitative problems. The bank makes the other 70 public, the chapter reviews' 44 among them. Chapter 1's pages in `output/html/` show both: `1-chapter-review.html`, whose three questions have their answers in the key, `chapter-1.html`, and `1-critical-thinking.html`, whose questions, numbered with their parts lettered, have none there.

### 5. When OpenStax changes an exercise

The cache isn't brought up to date on its own. To ask the bank whether any of the book's exercises has a newer version:

```bash
python3 $T/util/fetch-exercises.py --update-exercises output/work/fetched/book
```

```
136 exercise(s) of 1 book(s); the cache is /home/you/.cache/textbookimprover/cnx-exercises
  136 of 136 done, 136 asked of the bank in this run
9 picture(s) in them
--update-exercises: 0 newer, written over the cache's copy; 136 at the cache's version.
Done: 136 of 136 exercise(s) and 9 of 9 picture(s) in the cache, which holds 2.7 MB in all.
```

None was newer here, so there's nothing to do. Where some are, the pages change only when the book is unpacked again: empty `src/book/`, keeping the folder, and run `convert.py`. That replaces any correction made to a page there, so in a book you've corrected, compare the exercises that changed and edit their pages instead.

## A Markdown book with its lecture decks, from its author's files to a released archive

*Assets and Ambitions: Financial Literacy for Life*, by Timothy W. Droddy and edited by Robert Szarka, for OERforge: ten chapters and a glossary written in Markdown, with 49 figures, and a PowerPoint deck for each chapter. It goes from the files its author sent to HTML, an EPUB, a PDF, Word files, the decks with their design kept, and a course cartridge holding the pages and the decks, all released as version 1.0 and packed as a project archive. Its files aren't online yet, so the steps show what the files were and what was changed, rather than where to get them. Along the way Claude, Anthropic's model, drafted the sidecars' rows, and the book's editor reviewed them.

Steps 1 to 6 ran on a two-processor machine running Ubuntu 24.04 with Pandoc 3.14, and steps 7 to 10 on a 20-processor desktop running Ubuntu 22.04 under WSL with Pandoc 3.15, both with TextbookImprover at commit 413ee7e (2026-12-31 and 2027-01-01). Each step's times are its own machine's.

### The files as they came

The author's folder was a project already, with its settings at the top and its sources in `src/`:

```
assets-ambitions/
  project.yaml
  conversion.yaml
  src/book/Assets_and_Ambitions_Ch01.md … Assets_and_Ambitions_Ch10.md
  src/book/Assets_and_Ambitions_Ch01_figures/ … Assets_and_Ambitions_Ch10_figures/
  src/book/Assets_and_Ambitions_Glossary.md
  src/slides/Assets_and_Ambitions_Ch01_Slides.pptx … Assets_and_Ambitions_Ch10_Slides.pptx
```

`project.yaml` named the book, its license, its publisher, its funder, the author, and the editor, and made the decks a part of their own:

```yaml
project:
  identifier: com.oerforge.assets-ambitions
  title: Assets and Ambitions
  language: en
  version: "1.0"
  license: CC-BY-4.0
  publisher: {name: OERforge, url: https://oerforge.com/}
  published: 2026-12-17
  copyright: "© 2026 Timothy Droddy."
  funding:
    - funder: {name: West Virginia Higher Education Policy Commission, ror: https://ror.org/01yaers16}
      award: OER Impact Grant
  place: {city: Shepherdstown, country: United States}
  work_type: Book
  education:
    level: Undergraduate, lower division
  authors:
    - name: Timothy Droddy
      given: Timothy
      family: Droddy
      affiliation: {name: Shepherd University, ror: 00y93ak93}
  editors:
    - name: Robert Szarka
      given: Robert
      family: Szarka
      orcid: 0000-0002-1107-5169
      affiliation: {name: Shepherd University, ror: 00y93ak93}
  parts:
    book:
      kind: book
    slides:
      kind: slides
```

and `conversion.yaml` asked for five formats:

```yaml
targets:
  html:
    format: html
  epub:
    format: epub3
  pdf:
    format: pdf
  docx:
    format: docx
  slides:
    part: slides
    format: pptx
```

Each chapter opened with a YAML block, written for a Pandoc command line that builds one chapter at a time:

```markdown
---
title: "Assets and Ambitions"
subtitle: "Financial Literacy for Life"
author: "Timothy Droddy"
editor: "Robert Szarka"
lang: en-US
---

# Chapter 1. Beginning your financial journey
```

and each figure described its picture in Quarto's `fig-alt`, the caption being what the figure shows:

```markdown
![Figure 1.1. Real GDP usually grows 2% to 4% a year. It shrank in only five years between 1980 and 2025.](Assets_and_Ambitions_Ch01_figures/fig1-1_gdp_growth.png){width=6.5in fig-alt="Bar chart of U.S. real GDP growth each year from 1980 to 2025. Most years fall between 2% and 4%. Growth was negative in 1980, 1982, 1991, 2009, and 2020, with the largest drop, −2.6%, in 2009. The highest values were 7.2% in 1984 and 6.3% in 2021. Growth in 2025 was 2.3%."}
```

The decks carried the same descriptions as their charts' alt text.

### 1. A first check

```bash
cd ~/books/assets-ambitions
python3 $T/bin/convert.py --check-only --quiet
```

`--check-only` reads the sources, checks them, and writes the reports, then stops, so nothing is rendered. It took 48 seconds and exited 1:

```
Part book (src/book/):
Converting in a sandbox (bubblewrap): the programs the run starts see the project, the system's programs and fonts, and nothing else of yours, write only output/, and have no network.
NOTE: 49 of the part's own files carry metadata that every output is stripped of, at the default level, private: a camera's position or serial number, an editor's name, and the like (output/reports/book/source-metadata.csv). The sources keep it, and an archive packed from them would hold it; --strip-sources takes it out of them, each original kept in originals/book/. Said on a project's first run, before it's packed.
[figures-and-tables] alt text is 273 characters (limit 120): Assets_and_Ambitions_Ch01_figures/fig1-1_gdp_growth.png
[figures-and-tables] alt text is 331 characters (limit 120): Assets_and_Ambitions_Ch01_figures/fig1-2_cpi_inflation.png
[figures-and-tables] alt text is 327 characters (limit 120): Assets_and_Ambitions_Ch01_figures/fig1-3_fed_funds.png
…
Check only: the reports are written; nothing was rendered or packaged.

Part slides (src/slides/):
Converting in a sandbox (bubblewrap): the programs the run starts see the project, the system's programs and fonts, and nothing else of yours, write only output/, and have no network.
NOTE: 10 of the part's own files carry metadata that every output is stripped of, at the default level, private: a camera's position or serial number, an editor's name, and the like (output/reports/slides/source-metadata.csv). The sources keep it, and an archive packed from them would hold it; --strip-sources takes it out of them, each original kept in originals/slides/. Said on a project's first run, before it's packed.
WARNING: target slides is format pptx, and nothing is written for it: a PowerPoint deck's own PowerPoint file is a format: source target's copy, the deck with the sidecars' decisions written in, which keeps its design. A pptx target rebuilds each deck on a template, which slides.reference_doc names, keeping its text, tables, pictures, equations, and notes, and losing its design (docs/slides.md).
Every target here is format pptx, with no slides.reference_doc to rebuild the decks on; format: source is a copy of each deck with the sidecars' decisions written in, its design kept.
```

Every one of the 49 figures has alt text longer than `images.alt_max_chars`, 120 characters, which is reported so the detail can move into the text around the picture, where every reader has it ([images](conversion-settings.md#images)). The exit is the decks' target, which writes nothing as it stands: the book's part alone exits 0. The metadata the two notes count is taken out of every output, and there's nothing to do about it unless the sources themselves should lose it.

### 2. Fixing the pages and the decks

Three things in the sources were changed, in the sources, since they're the author's words and pictures to get right rather than settings:

- **The YAML blocks came out.** A page's `title` is its title ([A page's title](formats.md#a-pages-title)), so each chapter would have been a page called "Assets and Ambitions" with the subtitle under it and the chapter's heading below that, as a build of the pages as they came shows:

  ```html
  <title>Assets and Ambitions</title>
  <header id="title-block-header"> <h1 class="title">Assets and Ambitions</h1> <p class="subtitle">Financial Literacy for Life</p> </header> <h1 id="chapter-1.-beginning-your-financial-journey">Chapter 1. Beginning your financial journey</h1>
  ```

  With the blocks gone, each chapter's heading is its title, and the book's title, subtitle, people, and language are said once, in `project.yaml` (step 3).

- **Each figure's description moved into the text,** and its alt text became a short one saying what the picture is. A reader who can't see the chart reads the same description as one who can, under the figure, and a screen reader's user hears the short one first:

  ```markdown
  ![Figure 1.1. Real GDP usually grows 2% to 4% a year. It shrank in only five years between 1980 and 2025.](Assets_and_Ambitions_Ch01_figures/fig1-1_gdp_growth.png){width=6.5in alt="Bar chart of U.S. real GDP growth each year, 1980 to 2025."}

  Bar chart of U.S. real GDP growth each year from 1980 to 2025. Most years fall between 2% and 4%. Growth was negative in 1980, 1982, 1991, 2009, and 2020, with the largest drop, −2.6%, in 2009. The highest values were 7.2% in 1984 and 6.3% in 2021. Growth in 2025 was 2.3%.
  ```

  The longest alt text is now 108 characters. A `$` in a description moved into the text is written `\$`, since two of them in a paragraph would otherwise be read as a formula.

- **The decks got the same short alt text,** in PowerPoint (right-click a picture, then View Alt Text), with each long description moved into the slide's speaker notes. Their check counted 51 such pictures as they came (`pptx-alt-too-long` ×51, [What's checked](slides.md#whats-checked)). Each deck's title in its properties (File, then Info) was set to the book's heading for its chapter, "Assets and Ambitions, Chapter 1: Beginning your financial journey" in place of "Assets and Ambitions, Chapter 1: Financial Literacy".

The editor also wrote a foreword and the author a preface, each a page of its own in `src/book/`, `Foreword.md` and `Preface.md`, each opening with its heading (`# Foreword`, `# Preface`).

### 3. The settings, and a first build

`project.yaml` takes what the YAML blocks said, and a description a catalog can show. In place of `language: en`:

```yaml
  subtitle: Financial Literacy for Life
  language: en-US
  description: "An introduction to personal finance for undergraduates or high school students. Developed for FINC 250: Financial Literacy and Well Being at Shepherd University."
```

In `conversion.yaml`, the decks' target becomes `format: source`, a copy of each deck with the sidecars' decisions written in and its design kept ([The copy](slides.md#the-copy)); `images.compress: print` holds every picture to at most 4 times the width it's shown at and a JPEG to quality 90, a level fit to print ([images](conversion-settings.md#images)), which these figures, at most 2.9 times, already meet, as the run says below; and the EPUB and PDF get a cover, a picture at the project's top ([A cover](appearance.md#a-cover)):

```yaml
defaults:
  images:
    compress: print
targets:
  html:
    format: html
  epub:
    format: epub3
    cover:
      image: Assets-and-Ambitions-Path-Refined.png
      alt: "Assets and Ambitions: Financial Literacy for Life"
  pdf:
    format: pdf
    cover:
      image: Assets-and-Ambitions-Path-Refined.png
      alt: "Assets and Ambitions: Financial Literacy for Life"
  docx:
    format: docx
  slides:
    part: slides
    format: source
```

The first build is a draft:

```bash
python3 $T/bin/convert.py --draft --quiet
```

`--draft` says in the build record and on the colophon that this isn't the release, which matters for a book whose `version` and `published` already say 1.0. It took 11 minutes. The book's part, in part:

```
--draft: this build is a draft, not a release; the build record and the colophon say so.
html: built, since nothing records an earlier build of it.
epub: built, since nothing records an earlier build of it.
pdf: built, since nothing records an earlier build of it.
docx: built, since nothing records an earlier build of it.
images.compress print: no image is wider than 4 times the width it's shown at, and no JPEG is saved at a quality over 90.
Wrote output/reports/book/bare-links-new.csv (1 bare link(s) with no row in bare-links.csv).
Copy the rows into sidecars/book/bare-links.csv; fill in a Replacement, a Title, or neither to keep a link as it is.
WARNING: contents not specified; using guessed order. project.yaml's contents is the place to fix it.
images.compress print: cover.image's picture needs nothing done, at 1600 by 2560 pixels.
Wrote output/epub/com.oerforge.assets-ambitions.epub: 13 page(s), 49 image(s), 0 without alternative text.
  Claims: accessMode textual, visual; sufficient textual; features structuralNavigation, tableOfContents, readingOrder, alternativeText, MathML.
Wrote output/pdf/com.oerforge.assets-ambitions.pdf: 474 page(s); the book's 13 page(s) hold 49 image(s), 0 without alternative text.
  epubcheck ran on 1 EPUB(s).
  The Nu HTML checker ran on 13 page(s); 451 informational message(s) not listed.
Output check: 13 page(s), 1 EPUB(s), and 1 PDF(s), nothing found.
Wrote output/reports/book/project-sample.yaml for review.
```

and the decks':

```
Checked 10 deck(s): 1 finding(s): 1 note.
  - `pptx-link-bare-url` ×1: a link whose text is its own address
Wrote output/reports/slides/bare-links-new.csv (1 bare link(s), whose text is their address).
Output check: 10 deck(s), 1 finding(s): 1 note.
  - `pptx-link-bare-url` ×1: a link whose text is its own address
No package includes a target of this part, so its decks aren't packaged; a package whose includes names one holds them, alone or beside a book's pages.
```

No figure is reported now. What's left is the book's order, one page per chapter, the decks' place in the cartridge, and a link, in a chapter and on a slide, whose text is its address.

### 4. The contents

The run guessed the order from the file names, the foreword and preface first and the glossary last, each typed by its name, and wrote it into `project-sample.yaml`, with every other setting the project takes, each explained in a comment, and the values `project.yaml` gives:

```yaml
  contents:
  - page: Foreword
    type: foreword
  - page: Preface
    type: preface
  - Assets_and_Ambitions_Ch01
  - Assets_and_Ambitions_Ch02
  …
  - Assets_and_Ambitions_Ch10
  - page: Assets_and_Ambitions_Glossary
    type: glossary
```

Copying it over `project.yaml` (`cp output/reports/book/project-sample.yaml project.yaml`) gives a settings file that shows what else could be set; the step below edits that copy.

**A page for each section.** A chapter is long to read as one page, so `pages.split_level: 2` in `conversion.yaml` makes each `##` heading a page of its own ([Splitting pages](splitting.md)):

```yaml
defaults:
  images:
    compress: print
  pages:
    split_level: 2
```

That cuts the glossary at each letter too: 26 pages. A heading inside a div doesn't cut ([What a piece is](splitting.md#what-a-piece-is)), so the glossary's letters go in one, from the first letter's heading to the end of the page:

```markdown
# Glossary

This glossary collects the key terms from every chapter. …

::: glossary
## Numbers
…
## Z
…
:::
```

The closing fence is `:::` alone: a fence with a class after it opens another div. A check then says how each chapter is cut, and names every piece:

```bash
python3 $T/bin/convert.py --check-only --quiet
```

```
split-pages: Assets_and_Ambitions_Ch01: 14 page(s)
split-pages: Assets_and_Ambitions_Ch02: 15 page(s)
split-pages: Assets_and_Ambitions_Ch03: 14 page(s)
split-pages: Assets_and_Ambitions_Ch04: 14 page(s)
split-pages: Assets_and_Ambitions_Ch05: 14 page(s)
split-pages: Assets_and_Ambitions_Ch06: 15 page(s)
split-pages: Assets_and_Ambitions_Ch07: 15 page(s)
split-pages: Assets_and_Ambitions_Ch08: 19 page(s)
split-pages: Assets_and_Ambitions_Ch09: 15 page(s)
split-pages: Assets_and_Ambitions_Ch10: 15 page(s)
Wrote output/reports/book/page-names-new.csv (140 page(s) named by their headings). Edit the name column and append the rows to sidecars/book/page-names.csv to keep them.
```

The lines come twice in a build, once for the pages and once for the Word files, which are cut the same way. `page-names-new.csv` lists each piece's name, its source's name and its heading's:

```
source,parents,heading,position,name
Assets_and_Ambitions_Ch01,,1.1 Financial literacy and financial well-being,,Assets_and_Ambitions_Ch01--1-1-financial-literacy-and-financial-well-being
Assets_and_Ambitions_Ch01,,1.2 The economy around you,,Assets_and_Ambitions_Ch01--1-2-the-economy-around-you
Assets_and_Ambitions_Ch01,,1.3 Human capital and social capital,,Assets_and_Ambitions_Ch01--1-3-human-capital-and-social-capital
```

Those names are fine as they are, so there's no `page-names.csv` ([Naming the pages](splitting.md#naming-the-pages)). A chapter's opening piece, its heading and what comes before its first section, keeps the source's name.

**Groups, and the decks beside their chapters.** The contents, in the copy of the sample, puts the foreword and preface in a group of front matter; each chapter in a group of its own, its pieces in order and then its deck; and the glossary in a group of back matter. The run writes a title page, a verso, a table of contents, and a colophon ([Contents](contents.md#pages-that-textbookimprover-writes)):

```yaml
  contents:
  - generate: title
  - generate: verso
  - generate: toc
  - title: Frontmatter
    role: front
    items:
    - page: Foreword
      type: foreword
    - page: Preface
      type: preface
  - title: "Chapter 1. Beginning your financial journey"
    items:
    - Assets_and_Ambitions_Ch01
    - Assets_and_Ambitions_Ch01--1-1-financial-literacy-and-financial-well-being
    - Assets_and_Ambitions_Ch01--1-2-the-economy-around-you
    - Assets_and_Ambitions_Ch01--1-3-human-capital-and-social-capital
    - Assets_and_Ambitions_Ch01--1-4-financial-risk-tolerance
    - Assets_and_Ambitions_Ch01--1-5-financial-goals-and-time-perspective
    - Assets_and_Ambitions_Ch01--1-6-psychology-and-financial-decisions
    - Assets_and_Ambitions_Ch01--chapter-summary
    - Assets_and_Ambitions_Ch01--key-terms
    - Assets_and_Ambitions_Ch01--check-your-understanding
    - Assets_and_Ambitions_Ch01--practice-problems
    - Assets_and_Ambitions_Ch01--try-it
    - Assets_and_Ambitions_Ch01--answers-to-practice-problems
    - Assets_and_Ambitions_Ch01--references
    - deck: slides/Assets_and_Ambitions_Ch01_Slides
  # … a group each for chapters 2 to 10, the same way
  - title: Backmatter
    role: back
    items:
    - page: Assets_and_Ambitions_Glossary
      type: glossary
  - generate: colophon
    review: true
```

A title with a colon and a space in it, as "Chapter 10. Planning for the future: retirement and estate planning" has, must be quoted, or YAML reads it as a key; the chapters' titles are all quoted alike. `role: front` and `role: back` put the two groups in the book's front and back matter, and `type` says what a page is, which the EPUB marks ([The EPUB](epub.md)). `review: true` has the colophon say how much of the text added to make the book accessible a model drafted and a person has checked (step 5). The generated pages are kept out of the groups here, so each comes before or after them.

A `deck:` entry names a deck of the part `slides` by its file's name without `.pptx`. Only a package holding that part's decks reads it, so a `packaging.yaml` at the project's top puts the decks' target beside the pages' in the cartridge ([Decks beside the book](packaging.md#decks-beside-the-book)):

```yaml
targets:
  cartridge:
    format: common-cartridge
    includes: [html, slides]
```

### 5. The sidecars

The one link whose text is its address is the same in chapter 7 and on slide 64 of its deck. The build wrote a row for each, `output/reports/book/bare-links-new.csv`:

```
URL,Replacement,Title,Source,Context,Drafted by,Reviewed
https://reportfraud.ftc.gov/,,,Assets_and_Ambitions_Ch07,"Report it. If you’re scammed, contact your bank right away, and report the scam at",,
```

and `output/reports/slides/bare-links-new.csv`:

```
URL,Replacement,Title,Source,Context,Drafted by,Reviewed
https://reportfraud.ftc.gov/,,,Assets_and_Ambitions_Ch07_Slides.pptx slide 64,Report scams at,,
```

A screen reader reads such a link letter by letter, or as its address, so the row gives it words to be read as: a `Replacement` for its text, and a `Title`, its tooltip, which here is the address as the FTC writes it ([Bare links](bare-links.md)). For this example, Claude was given the two reports and drafted both rows, each marked `Claude Opus 5.5` in its `Drafted by` column, in `sidecars/book/bare-links.csv` and `sidecars/slides/bare-links.csv`:

```
URL,Replacement,Title,Source,Context,Drafted by,Reviewed
https://reportfraud.ftc.gov/,the FTC’s fraud reporting site,ReportFraud.ftc.gov,Assets_and_Ambitions_Ch07,"Report it. If you’re scammed, contact your bank right away, and report the scam at",Claude Opus 5.5,
```

```
URL,Replacement,Title,Source,Context,Drafted by,Reviewed
https://reportfraud.ftc.gov/,the FTC’s fraud reporting site,ReportFraud.ftc.gov,Assets_and_Ambitions_Ch07_Slides.pptx slide 64,Report scams at,Claude Opus 5.5,
```

A drafted value is used as it stands, and every run counts what isn't reviewed yet. A draft build with the contents, `packaging.yaml`, and these two rows took 11 minutes and said so for each part:

```
slides: 1 bare link(s) given a ScreenTip and 1 a replacement, as bare-links.csv says.
1 value(s) in the sidecars were drafted by TextbookImprover or a model and not yet reviewed (bare-links.csv 1); they're used as they stand. Put a name or initials in a row's Reviewed column once a person has checked it.
```

and its colophon: "Of the text added to make this book accessible, Claude Opus 5.5 drafted the text of 1 link, not yet checked by a person."

**Reviewing the drafts.** The editor read each row against its context, the sentence before the link in the chapter and the words before it on the slide: "report the scam at the FTC’s fraud reporting site" and "Report scams at the FTC’s fraud reporting site" both read right. Accepting a draft is filling in `Reviewed`, here with his initials, and changing nothing else ([Who drafted a value](sidecar-reference.md#who-drafted-a-value-and-whether-its-been-reviewed)):

```
URL,Replacement,Title,Source,Context,Drafted by,Reviewed
https://reportfraud.ftc.gov/,the FTC’s fraud reporting site,ReportFraud.ftc.gov,Assets_and_Ambitions_Ch07,"Report it. If you’re scammed, contact your bank right away, and report the scam at",Claude Opus 5.5,RS
```

and the same in the slides' row. A row changed in review keeps `Drafted by` where the draft was only touched up and clears it where the value is now the reviewer's. A sidecar edited in a spreadsheet is saved as "CSV UTF-8" ([Use a spreadsheet program](sidecars.md#use-a-spreadsheet-program)).

### 6. The release's settings

What's left is what only the book's people know, set in `project.yaml` before the release: the author's name as he gives it, in his entry and in the copyright line; the day the book is published; words a catalog finds it by; and where a reader writes about a mistake ([Project settings](project-settings.md)):

```yaml
  keywords: [financial literacy, personal finance]
  contact: "rszarka@shepherd.edu"
  published: 2026-12-31
  copyright: "© 2026 Timothy W. Droddy."
  authors:
    - name: Timothy W. Droddy
      given: Timothy W.
      family: Droddy
      affiliation: {name: Shepherd University, ror: 00y93ak93}
```

The rest is as the sample gave it, among them `metadata_license: CC0-1.0`, which lets a catalog copy the book's record freely, and `numbering: false`, since the chapters' headings carry their own numbers.

### 7. A last check

A build made for the release starts from nothing, so a check first says whether anything would stop it:

```bash
rm -rf output
python3 $T/bin/convert.py --check-only --quiet
```

It took 43 seconds and exited 0. The decks' part checks the decks as they are, before the sidecars' replacement is written into the copies, so the link is still there to see:

```
Checked 10 deck(s): 1 finding(s): 1 note.
  - `pptx-link-bare-url` ×1: a link whose text is its own address
```

The book's part split the chapters as in step 4 and ended "Check only: the reports are written; nothing was rendered or packaged." With both rows reviewed, the decks' part no longer counts a drafted value not yet reviewed, as it did with them blank.

### 8. The release build

```bash
python3 $T/bin/convert.py --wcag --zip --quiet
```

This is the build the archive records, so it has no `--draft`. `--wcag` adds axe-core's checks of each page and the EPUB, Ace's of the EPUB, and veraPDF's of the PDF ([Checking the output](checking.md)); `--zip` writes the cartridge as one file. Nothing needs activating for `--wcag`: the Python the run starts with has no Playwright, so the run starts again under the environment [Installation](installation.md#optional-playwright-and-its-chromium) makes for it, `~/.local/opt/textbookimprover-venv`, and says so. It took 11 minutes, and began:

```
--wcag: running under the virtual environment at ~/.local/opt/textbookimprover-venv, which has Playwright.
```

The decks' part:

```
slides: 10 deck(s) written, 1 of them changed: 0 picture(s) and object(s) given alt text and 0 marked decorative, 0 header row(s) and 0 header column(s) marked, 0 slide(s) given the heading they show as their title, in place, 0 title(s) added above their slides, 0 deck(s) given their language as their default, and 0 given a title in the file's properties, their first slide's.
slides: 1 bare link(s) given a ScreenTip and 1 a replacement, as bare-links.csv says.
Output check: 10 deck(s), nothing found.
The decks are packaged with a book's pages, in cartridge, when that part is built.
```

and the book's:

```
docx: 156 Word file(s), compatibility mode 15; 1 ScreenTip(s), 0 decorative image(s) marked, 0 header column(s) flagged, 570 bookmark(s) no link goes to removed.
Wrote output/epub/com.oerforge.assets-ambitions.epub: 157 page(s), 49 image(s), 0 without alternative text.
  Claims: accessMode textual, visual; sufficient textual; features structuralNavigation, tableOfContents, readingOrder, alternativeText, MathML.
Fitted 4 table(s), formula(s), and block(s) of code too wide for their lines to them: 4 in smaller type, the smallest at 80% of its size.
WARNING: 1 line(s) of the PDF are more than 3 points wider than the text or table column they're set in, so they run into the margin, past the page's edge, or into the next column: 1 line(s) of text; the widest is a line of text on Assets_and_Ambitions_Ch10--references, 46 points too wide; on 1 page(s), widest first: Assets_and_Ambitions_Ch10--references.
Wrote output/pdf/com.oerforge.assets-ambitions.pdf: 473 page(s); the book's 156 page(s) hold 49 image(s), 0 without alternative text.
  epubcheck ran on 1 EPUB(s).
  The Nu HTML checker ran on 157 page(s); 1623 informational message(s) not listed.
Output check: 157 page(s), 1 EPUB(s), and 1 PDF(s), nothing found.
  axe-core 4.14.1 ran its 63 rules for WCAG 2.1 AA on 157 page(s) and 161 content document(s) of 1 EPUB(s), in Playwright 1.63.0's Chromium 153, sandboxed and off the network, with each page's own scripts blocked: what it finds is a note, never a failure.
  328 symbol(s) in formulas on 81 page(s), whose contrast axe-core doesn't measure since they aren't text, are left out: each takes the colors of the text around its formula.
  axe-review:color-contrast, 1.4.3 Contrast (Minimum) (AA): 2 element(s) on 1 page(s) axe-core couldn't decide, for a person to judge, the first in output/html/Assets_and_Ambitions_Ch02--2-5-budgets-and-cash-flow-statements.html at tr:nth-child(5) > td:nth-child(2) > math[display="inline"] > semantics > mrow > mn; 2 because Element's background color could not be determined because it is overlapped by another element
  Each rule's elements are counted, not listed: run again with --verbose for each one, with its markup.
  Ace by DAISY 1.4.6 checked 1 EPUB(s): 0 finding(s) of its own, a note each, as axe-core's are.
  veraPDF 1.30.4's WCAG 2.2 machine checks ran on 1 PDF(s) for WCAG 2.1 AA, with its WCAG modules from /home/you/tools/verapdf-wcag: veraPDF's WCAG checks are experimental and may be wrong, so what they find is a note, never a failure.
  com.oerforge.assets-ambitions.pdf: verapdf-wcag:1.3.1-1, 1.3.1 Info and Relationships (A): 1 failed check(s), page 183: Text should not contain repeated non space characters. https://www.w3.org/WAI/WCAG22/Understanding/info-and-relationships.html
Wrote output/packages/cartridge/imsmanifest.xml: 157 page(s), 49 asset(s), and 10 deck(s).
Wrote output/packages/cartridge/com.oerforge.assets-ambitions.imscc (16.5 MB, 217 entries).
Build record: output/ti-build.yaml.
```

The colophon now reads "Of the text added to make this book accessible, Claude Opus 5.5 drafted the text of 1 link, checked by a person." In the pages, the link reads as its replacement, with its tooltip:

```html
report the scam at <a href="https://reportfraud.ftc.gov/" title="ReportFraud.ftc.gov">the FTC’s fraud reporting site</a>
```

### 9. Reading the notes

What the checks found is a note each, for a person to judge. The PDF's is a line of repeated characters on page 183, which `check-output.py` shows with `--verbose` on that PDF alone (2 minutes 41 seconds on the two-processor machine):

```bash
python3 $T/bin/check-output.py --wcag --verbose --pdf output/pdf/com.oerforge.assets-ambitions.pdf
```

```
    com.oerforge.assets-ambitions.pdf#page=183: Text contains 5 repeated non space characters (on the line "… … … … …")
```

It's the row of section 5.3's loan table that stands for the months the table leaves out, each cell `...`, which a reader takes as meant. axe-core's two contrast notes are numbers in a formula in a table cell of section 2.5, whose background it couldn't find because something overlaps them; a formula takes the colors of the text around it, as the line before says, so a look at the table settles them. The line 46 points too wide is in chapter 10's references, whose longest addresses run past 100 characters, and the PDF's page for it is the place to judge whether it matters.

### 10. Packing and checking

```bash
python3 $T/bin/pack-project.py --with-outputs --built-by "Robert Szarka" --built-by-orcid 0000-0002-1107-5169
python3 $T/bin/unpack-project.py --check output/archives/assets-ambitions-1.0.tiproj
```

Packing took 6 seconds:

```
NOTE: It holds the build's record, output/ti-build.yaml, as a copy made to travel.
NOTE: It holds the build's 385 output(s) and report(s), and its crate describes the build as a Process Run Crate.
Packed 463 file(s) of com.oerforge.assets-ambitions version 1.0 into output/archives/assets-ambitions-1.0.tiproj (77.7 MB); ti-archive.yaml at the project's top records them.
```

and the check 3:

```
assets-ambitions-1.0.tiproj is a valid project archive of com.oerforge.assets-ambitions version 1.0, 463 file(s).
At --trust-latex onlysafe, a PDF's build would refuse none of its LaTeX.
```

The archive holds the settings, the cover, the sidecars, both parts' sources, the build's record, and everything the build made ([Project archives](archives.md)). The book supplies no LaTeX of its own but its formulas, so a replication at `onlysafe`, an archive's default, builds it as recorded. `ti-archive.yaml` at the project's top now fixes version 1.0 to these inputs: a run with any of them changed stops, and a correction is a new version, as [the sociology example](#10-a-new-version) shows. To start over instead, before anyone has the archive, delete `ti-archive.yaml` and `output/` and build again.

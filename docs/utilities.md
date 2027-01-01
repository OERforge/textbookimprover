# Utilities

Tools in `util/` that aren't part of a conversion but help before or around one: surveying a corpus (a collection of books), checking a source, comparing two runs. In the commands below, `T` is the directory the tools are in ([Installation](installation.md#getting-the-tools)).

| Tool | Purpose |
| --- | --- |
| `migrate-config.py` | One-time: splits a v0.1 `imsmanifest.yaml` into the three v0.2 files. |
| `move-to-src.py` | One-time: moves a book kept in one folder, as versions through 0.11 read it, into a project, each part's sources in `src/<part>/` and its sidecars in `sidecars/<part>/`, splitting a folder of a book and its decks; `--dry-run` says what it would do. A run in a folder that isn't a project stops and names it. |
| `import-files.py` | Brings what a part's pages name into the part, so a run reads it: a backslash, a name in another case, and a picture under another kind's extension mended where a Markdown, HTML, or AsciiDoc page writes them; a file outside the part copied in from a folder `--from` names; a picture named by URL fetched with `--fetch`. What changes is kept first in `originals/<part>/`, with a record of each change; `--dry-run` says what it would do ([What a part reads](layout.md#what-a-part-reads)). |
| `swap-in-pptx.py` | Makes the PowerPoint file a run saved from a deck in ODP or `.ppt` the deck itself, in `src/<part>/`, so it can be edited in PowerPoint, moving the original to `upstream/<part>/` with a record of each; `--from` takes a PowerPoint file of your own, `--dry-run` says what it would do ([Decks in other formats](slides.md#editing-such-a-deck-in-powerpoint)). |
| `manifest-to-yaml.py` | One-time: turns an existing `imsmanifest.xml` into `project.yaml` and `packaging.yaml`. |
| `untrack-deletions.py` | One-time source repair: turns Word tracked deletions into ordinary strikethrough. |
| `compare-output.py` | Compares two runs semantically, so a pipeline change can be checked rather than trusted. |
| `table-census.py` | Surveys table structure across a corpus of DOCX files: the command line over `lib/tablecensus.py`. |
| `table-samples.py` | Collects one real example of each table shape into a single Word document, copied from the sources rather than rebuilt. |
| `docx-compat.py` | Reads, and optionally sets, the Word compatibility mode of a DOCX. |
| `restyle-headings.py` | Reports the paragraph styles a DOCX uses, and rewrites its heading styles from a map: the repair a book whose top level is styled `Title` needs before its structure can be seen. |
| `settings-reference.py` | Writes the three settings reference pages under `docs/` from the schemas; `--check` says whether they're current. |
| `man-pages.py` | Rewrites what's generated in the manual pages' sources (`man/*.md`): each program's SYNOPSIS and OPTIONS, from the argument parser the program builds. `--check` says whether the sources are current, and `--build DIR` builds the pages `man` reads into `DIR` with Pandoc ([Manual pages](installation.md#optional-manual-pages)). |
| `remediate.py` | Writes remediated copies of a book's Word files and hand-maintained HTML pages, or of PowerPoint decks: the sidecars' decisions about tables, images, and links (and a deck's slide titles) written into the files themselves, as a `format: source` target does. |
| `build-calibre-plugin.py` | Writes the Calibre plug-in, `integrations/calibre/`, as the zip Calibre loads, `textbookimprover-calibre.zip` beside it, after one of its files has changed; `--check` says whether the zip is what they make ([Remediating an EPUB from Calibre](calibre.md)). |
| `round-trip-decks.py` | Converts a folder's PowerPoint decks to Markdown and back to PowerPoint, and compares each deck with its trip, slide by slide: the check the deck reader is held to ([Slides](slides.md#converting-a-powerpoint-deck)). |
| `strip-metadata.py` | Takes the metadata about the people who made them out of pictures, videos, sounds, PDFs, and Office and OpenDocument files outside any project, as a run does a book's outputs: stripped copies into a folder with `-o`, the files replaced with `--in-place`, or `--level report` to see what would go; read in the sandbox ([What a picture's file says about its people](configuration.md#what-a-pictures-file-says-about-its-people)). |
| `shortdoi.py` | Fills in shortDOIs for the DOIs in a bare-links sidecar ([Bare links](bare-links.md)). |
| `fix-empty-paragraphs.py` | Removes the empty paragraph elements LaTeX's tagging leaves in a PDF made some other way, as the PDF target does for its own (`pdf.remove_empty_paragraphs`). |
| `slim-corpus.py` | Copies a corpus of Word books with nothing but `word/document.xml` in each file, for the table census: nine books, 1,782 files, in 10.5 MB. |
| `cnx-compare-word.py` | Compares the pages `unpack-cnx.py` wrote with OpenStax's Word files for the same book, word for word and page by page, formulas left out: how its baking was checked ([A CNXML book as the source](cnx-input.md)). |
| `cnx-compare-cookbook.py` | Bakes the sample books [openstax/cookbook](https://github.com/openstax/cookbook) tests its recipes with, using `unpack-cnx.py`'s ports of those recipes, and compares each page, word for word, with cookbook's own baking of it; for porting a recipe, or bringing the ports up to a later cookbook ([A CNXML book as the source](cnx-input.md)). |
| `cnx-compare-assembly.py` | Compares `unpack-cnx.py`'s reading of a book with OpenStax's own assembly of it (an `.assembled.xhtml` from their `neb assemble`), both baked by the same port, page by page and word for word: a check of the reading where there are no Word files to compare with ([A CNXML book as the source](cnx-input.md)). |
| `fetch-exercises.py` | Fetches the exercises OpenStax's books keep in its exercise bank, and their pictures, into the cache `unpack-cnx.py` reads: for several repositories' books at once, or from a list of them written where the repositories are, on a machine with the network and not the repositories; and packs the cache into zip files to carry to one without the network ([A CNXML book as the source](cnx-input.md#exercises-from-openstaxs-exercise-bank)). |
| `fetch-isbn-ranges.py` | Fetches the International ISBN Agency's range message into the cache `convert.py` checks a hyphenated ISBN's setting against, ahead of a run, or into a file to copy to a machine without the network ([The book's identifiers](configuration.md#the-books-identifiers)). |
| `check-inputs.py` | Runs `convert.py` on a project under strace and compares the files in the project it reads with the inventory of inputs (`lib/inputs.py`): a file read and not listed, and a listed source, sidecar, setting, or named file not read, are disagreements, and a part of files and `upstream/`, which a run may not read, are reported apart. Exits 0 when they agree, 1 when they don't, and 2 when strace is missing or the run fails. For a test or a contributor, not a run. |
| `known-attachments.py` | Builds a document of one line with the installed LuaLaTeX, tagged and declaring PDF/A-4f, and adds each file LaTeX attaches to it that isn't yet in the list of files `--active-content refuse` and `--active-content strip` keep (`lib/known-attachments.yaml`): for a new release of LaTeX that changes tagpdf's style files or the PDF/A-4f note. Reads the TeX installation, never a PDF; `--check` says what it would add and changes nothing, exiting 1 if there's anything ([What both options keep](layout.md#what-refuse-and-strip-keep)). |
| `write-manifest.py` | Writes a project's manifest, `ti-archive.yaml`, recording its inputs as the release its identifier and version name, for `convert.py` to compare later runs with ([The manifest](layout.md#the-manifest)), without packing the project ([Project archives](archives.md)), which writes it too. Refuses the default identifier, other inputs under a version a manifest already records, and a manifest in a later version of the format, unless `--force`. |
| `make-import-tests.py` | Builds three cartridges that differ in one way each, to find out what an LMS does on re-import ([Brightspace](brightspace.md)). |
| `make-role-tests.py` | Builds two cartridges of seven pages, each page's resource with another set of roles, from none to Instructor and then Mentor, and the first page linking to the others; the second puts one page's file in a folder whose name begins with a dot. Imported into a course and opened as a learner, they show which pages an LMS hides and which a learner can still open from a link ([Pages for instructors](brightspace.md#pages-for-instructors)). |

Each takes `--help`. The census and sample tools read Word files directly and need no Pandoc; `compare-output.py` reads HTML; `round-trip-decks.py` runs `convert.py` twice, and needs what converting a deck needs; `docx-compat.py` touches nothing but `word/settings.xml`; `restyle-headings.py` nothing but the paragraph styles.

`table-census.py`, `table-samples.py`, and `docx-compat.py` are the ones to reach for before converting a book you haven't seen: the census says what shapes its tables take and what the run will guess about each (given a directory, it reads every `.docx` in it and gives each book's totals, a subdirectory being a book, so `table-census.py corpus/` surveys a whole corpus, and the sample generator takes directories the same way), and `slim-corpus.py` makes a copy of a corpus small enough to send somewhere to be measured (each `.docx` reduced to the one part the census reads, a book's folder or zip download kept as its own folder, so the census reports the copy with the same totals; nine books came to 10.5 MB, and a slim copy is no good for converting or for the sample generator, which need the originals), the sample document shows one real example of every shape so you can see what would be lost, and the compatibility check says whether Word will open the sources in Compatibility Mode.

## Repairing heading styles in the source

Pandoc's DOCX reader reads `Heading 1` through `Heading 9` as headings and nothing else. A book whose top level is styled `Title` loses it on the way in: the first `Title` paragraph becomes the document's metadata title and every later one becomes a plain paragraph, so the page split, the contents guess, and the EPUB's table of contents all see sections with no chapters over them. The programming text in the test corpus, a whole book in one Word file, is exactly that, and its own table-of-contents field says so: `TOC \h \z \t "Heading 1,2,Heading 2,3,...,Title,1"`.

```bash
python3 $T/util/restyle-headings.py book.docx              # report the styles in use
python3 $T/util/restyle-headings.py book.docx --from-toc   # what the TOC field declares, and what would change
python3 $T/util/restyle-headings.py book.docx --from-toc -o book-restyled.docx
```

The same repair, decided once for a whole book, is the `word.headings` setting, which applies it to what the conversion reads and to a `source` target's copy ([Word](formats.md#word)); this tool is for one file by hand, and for looking first.

Three ways to say what to do, and they don't chain: the map is applied to every paragraph at once, so `Heading1=Heading2,Heading2=Heading3` does what it says.

- `--from-toc` reads the levels from the document's own TOC field and builds the map from them.
- `--promote STYLE` makes `STYLE` the level-1 heading and moves every heading in use down one.
- `--demote` moves every heading in use down one, for a book with several `Heading 1` sections and nothing over them; `--title "Text"` then inserts a `Heading 1` holding that text at the top of the body and records it as the document's `dc:title` property. One paragraph serves as both title and heading here: `promote_h1_to_title` makes a lone H1 the page's metadata title, and after a split it titles the preamble page and the group.
- `--map FROM=TO,...` is explicit, in style ids (`Title`, `Heading1`).

Empty paragraphs of a remapped style are dropped, since an empty `Title` paragraph would become an empty heading and Word leaves plenty of those (46 in that book); `--keep-empty` keeps them. Every target style has to exist in `word/styles.xml`, which Word writes only once a style has been used, so a shift that needs a `Heading 5` the document has never used is refused with a note saying what to do in Word. Everything else is copied byte for byte.

Restyling removes the `Title` paragraphs, so the converted pages take their titles from their headings and the EPUB takes the book's from `project.title`, which is where it should come from anyway. After restyling, `pages.split_level: 2` gives one page per section with the modules as groups; see [Splitting pages](splitting.md).

## A remediated copy of a Word file

`remediate.py` writes the decisions made about a Word source, or a hand-maintained HTML page, back into a copy of the file, so the author can go on working in their own file from an accessible one. What an HTML page gets is described under [Source](formats.md#source), apart from table captions, which only a run of `convert.py` writes, since they depend on which table the filter gave each description to; what follows is Word's. A target with `format: source` does the same in a run of `convert.py` ([Source](formats.md#source)). It edits the file's XML as text, changing only what it names; every part it doesn't change is copied byte for byte. A Word file or a deck that a run would refuse to read, one that isn't what its name says or a part of which declares a document type, is named with the reason and not copied, and the others are.

```sh
python3 $T/bin/table-headers.py *.docx --sidecar table-headers.csv --new new.csv \
    --report report.csv --resolved resolved.json
python3 $T/util/remediate.py *.docx --resolved resolved.json \
    --alt image-alt.csv --links bare-links.csv --out remediated
```

The first command is the header pre-pass, run by hand: it works out each table's headers, from the sidecar or its own guess, and writes them to `resolved.json` for the second. Run so, it holds itself to the limits a run gives its programs, with `--max-memory`, `--max-time`, `--max-file-size`, and `--max-processes` ([What a run may use](layout.md#what-a-run-may-use)), since a Word file may be anyone's.

- **Tables** get the header declaration from the sidecar, and a table with no sidecar row is left as it is: a guess written into the file would read back as the author's own declaration. `--include-guesses` writes the census's guess too, for trying it out. A header row becomes Word's repeating header row, with any title rows above it, since Word's header rows start at the top of a table. A header column becomes the table style's First Column flag. Either gets a bookmark naming the table's headers, `Title`, `ColumnTitle`, or `RowTitle`, the convention [Freedom Scientific documents for JAWS](https://doccenter.freedomscientific.com/doccenter/archives/training/samplefiles/usethebookmarkfeatureinwordfortableheaders-oldertechnique.htm). Each table is found by its position among the file's tables and changed only when its row count and first cell are what the pre-pass saw; any other is skipped and counted.
- **Images** get their alt text from the image-alt sidecar, as the picture's description, and `[decorative]` gets Word's "Mark as decorative", with no description or title.
- **Links** get their title from the bare-links sidecar, as a ScreenTip, and its replacement: an address (a shortDOI, say) in the link's address and, for a bare link, its text, and anything else in a bare link's text alone.
- **The language**, from `--language`, becomes the document's default when the file declares none.
- **Equations**, with `--repair-equations`, get the characters they mean, as `math.repair_equations` repairs them in the pipeline's pages ([Math](configuration.md#math)): an accent of the macron for a macron or en dash set over a letter, μ for the micro sign, a minus for an en dash, and the rest. An en dash in an equation's normal text is text, and stays. Math typed as text is made an equation only by a run of `convert.py`, since the places come from its filter.
- **Compatibility mode 15** is set only with `--compat`.

A part a decision changes is written as an XML parser reads it, without its comments and processing instructions and with a CDATA section as the text it holds; every other part is copied byte for byte.

Measured on the 169 Word files of the statistics book, OpenStax's *Introductory Business Statistics 2e*, with `--include-guesses`, since the book has no table-headers sidecar: 308 of its 332 data tables got header rows and 229 a header column, none was skipped, and the header pre-pass, run again on the copies, reads every one of the 332 as declared with the same value, from the file's own bookmarks. Only `word/document.xml` changed, and only in the 57 files that have tables; the others are the originals byte for byte. OpenStax's files fail Word's schema check on their own, mostly for a paragraph style out of place, and the copies fail it with exactly the same errors. What Word and screen readers do with the changes is documented, not tested here.

Not yet: bands and table splits have no Word equivalent and are left alone, and anything the pipeline decides in the filter rather than a sidecar isn't written. Table captions a run of `convert.py` writes ([Source](formats.md#source)), since they depend on which table the filter gave each description to.

A PowerPoint deck gets what a slides run's `source` target writes ([The copy](slides.md#the-copy)), from the sidecars named, its tables read straight from the table-headers sidecar by their keys:

```sh
python3 $T/util/remediate.py *.pptx --alt image-alt.csv --table-headers table-headers.csv \
    --slide-titles slide-titles.csv --reading-order reading-order.csv \
    --links bare-links.csv --repair-equations --language en-US --out remediated
```

It reads neither `math-keep.csv` nor the `fonts` settings, so a copy that keeps an equation as it was, or uses another font in a restricted one's place, comes from a run of `convert.py`.

`remediate.py` holds a file to the size a run does, by what its zip says its parts unpack to, before it reads one: a Word file to 256 MB in all, and a deck to the same where that's also more than twice the file's own size. It names a file past that, with the value of `--max-document-size` that reads it, copies nothing of it, goes on to the next, and ends with exit status 1. A Word file or a deck within the size whose copy still runs out of memory, since a copy reads every part of its file whole, is named in a line the same way, with what its parts unpack to and the memory a program may use, and the files after it are copied. So is a file it can't read: a Word file or a deck that's damaged, encrypted, or no zip, and an HTML or a Markdown page that isn't UTF-8. `--max-document-size SIZE` gives another size (`1G`, `500M`; `0` for none), as `convert.py`'s does ([What a run may use](layout.md#what-a-run-may-use)).

## Repairing tracked deletions in the source

Some authors use Word's tracked-deletion mark as *content* — a before-and-after table showing which words to cut from a sentence. That is revision history carrying meaning, and anything that resolves revisions destroys it: Word's own "Accept All Changes", most converters, and Pandoc, which accepts changes by default. A before-and-after example then shows two identical sentences.

```bash
# Scan a directory. --check writes nothing, so -o is not needed.
for f in *.docx; do python3 $T/util/untrack-deletions.py "$f" --check; done

# Repair one file.
python3 $T/util/untrack-deletions.py BC-14.docx -o BC-14-fixed.docx
```

The same repair, decided once for a whole book, is `word.tracked_deletions: strike`, which applies it to what the conversion reads and to a `source` target's copy; by default a run names each file with tracked deletions ([Word](formats.md#word)).

Each `<w:del>` becomes ordinary runs with `<w:strike/>`, so the appearance is unchanged in Word but the meaning no longer depends on a revision being left unresolved. Only `word/document.xml` is touched; every other part of the package is copied through byte for byte. Strikethrough reaches the HTML as `<del>`.

`--track-changes=all` on the Pandoc call is the non-destructive alternative, but it only fixes this pipeline, leaves the document fragile for every other consumer, and emits `<span class="deletion">` needing CSS.

## Contributed tools

`util/contrib/` holds what's useful beside a conversion and no part of one: nothing in a run uses it, and it isn't held to staying the same from one version to the next.

- **`serve-html.py`** shows a folder's web pages in a browser on your own computer, as a website would give them, where a page opened from its folder shows no captions in Chrome and no YouTube video ([Seeing it play on your own computer](formats.md#seeing-it-play-on-your-own-computer)). Run it in the folder, or name the folder after it; its first page lists the pages by their titles, and Ctrl-C stops it. It needs only Python. It answers only the computer it's on, and gives out only the folder's own files, none that's hidden and none a link in the folder leads out to. A script in a page it shows can read all of them, so run it in a folder of built pages, `output/` say, and not in your home folder. Its address is a new name each time (`pages-1a2b3c4d.localhost`), so that such a script can't use your sign-in at another program on your computer, any more than a website's could, or leave anything in the browser for the next book you look at; `--localhost` has it answer at `localhost`, without that, for a browser that can't find the name. While it runs, another program on the computer that learns the address can ask for the files too.
- **`matrix-headers.lua`** and **`link-alt-text.lua`** are Pandoc filters kept for reference, from the textbook this project was built alongside: the first is where the `::: matrix` marker comes from, and the second carries a link's `aria-label` into a PDF.

## Files that aren't documents

A glob of `*.docx` picks up things that aren't documents, and `untrack-deletions.py` skips them by name with a message rather than failing:

| What | Why it appears |
|---|---|
| `~$Name.docx` | Word's owner file, written while a document is open. Not a zip. |
| Empty file | On a cloud-synced drive, usually a placeholder not yet downloaded. |
| No `PK` signature | An older `.doc` renamed to `.docx`. Open it in Word and use Save As. |

Skipping is per file, so one bad file doesn't take the rest down. `convert.py` skips the first and stops on the other two, naming each, since a book without one of its pages isn't what was asked for.

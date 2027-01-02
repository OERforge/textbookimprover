# Sidecar reference

This page is for the person who runs TextbookImprover. It lists every report and every sidecar, and explains how TextbookImprover reads a sidecar, matches its rows to the book, and suggests answers. [Filling in sidecars](sidecars.md) explains how to answer the questions in the reports, for someone who doesn't run the conversion.

A part's reports are in `output/reports/<part>/`, and its sidecars are in `sidecars/<part>/`: for a book, `output/reports/book/` and `sidecars/book/`. [Terms these pages use](glossary.md) defines terms such as part, run, and target.

- [Reports](#reports)
- [Sidecars](#sidecars)
- [Work with someone who only fills in sidecars](#work-with-someone-who-only-fills-in-sidecars)
- [Where to keep sidecars](#where-to-keep-sidecars)
- [How TextbookImprover reads a sidecar](#how-textbookimprover-reads-a-sidecar)
- [A sidecar that isn't UTF-8](#a-sidecar-that-isnt-utf-8)
- [A sidecar that TextbookImprover can't change or read](#a-sidecar-that-textbookimprover-cant-change-or-read)
- [Who drafted a value, and whether it's been reviewed](#who-drafted-a-value-and-whether-its-been-reviewed)
- [Alt text](#alt-text)
- [Table descriptions](#table-descriptions)
- [Table headers](#table-headers)
- [Tables with group rows](#tables-with-group-rows)
- [A page's language](#a-pages-language)
- [Math kept as it was](#math-kept-as-it-was)
- [After a Markdown round trip](#after-a-markdown-round-trip)

## Reports

A run writes a report only if it has something to list, and deletes a report that no longer does. So if one of the first group of reports below exists, a person still has work to do. A run writes a part's reports again only when it builds one of the part's targets ([What a run writes](layout.md#what-a-run-writes)).

### Reports to fill in

Add the rows of each of these reports to its sidecar. The links explain how to answer.

| Report | Sidecar | What it lists |
|---|---|---|
| `image-alt-missing.csv` | `image-alt.csv` | Images whose alt text is missing, too long, or doesn't describe the image ([Describe images](sidecars.md#describe-images)) |
| `table-captions-missing.csv` | `table-captions.csv` | Tables with no description ([Describe tables](sidecars.md#describe-tables)) |
| `table-headers-new.csv` | `table-headers.csv` | Data tables that the sidecar has no row for, each with a suggested answer ([Mark table headers](sidecars.md#mark-table-headers)) |
| `bare-links-new.csv` | `bare-links.csv` | Links whose text is their own address ([Bare links](bare-links.md)) |
| `languages-new.csv` | `languages.csv` | Pages whose own file is marked with another language than the book's ([A page's language](#a-pages-language)) |
| `page-names-new.csv` | `page-names.csv` | Pages cut from a longer source, if `pages.split_level` is on ([Naming the pages](splitting.md#naming-the-pages)) |
| `slide-titles-new.csv` | `slide-titles.csv` | PowerPoint slides with no title, or with an earlier slide's title ([Slides](slides.md#the-reports-and-the-sidecars)) |
| `reading-order-new.csv` | `reading-order.csv` | PowerPoint slides read in a different order than they're laid out ([Slides](slides.md#the-reports-and-the-sidecars)) |
| `drawn-lists-new.csv` | `drawn-lists.csv` | Lists on PowerPoint slides that are drawn with shapes or numbers, not PowerPoint's bullets ([Slides](slides.md#the-reports-and-the-sidecars)) |

### Reports of problems to fix in the book or its settings

| Report | What to do |
|---|---|
| `output-check.csv` | Fix what it lists in the finished files, such as dead links, images with no alt text, and skipped heading levels ([Checking the output](checking.md)). |
| `slides-check.csv` | Fix what it lists in the PowerPoint decks, or through the sidecars ([What's checked](slides.md#whats-checked)). |
| `media-unresolved.csv` | Replace the images it lists. The run stopped because of them, or gave an EPUB back without them ([Troubleshooting](troubleshooting.md#media-references-could-not-be-resolved), [The publisher's EPUB, remediated](epub-input.md#the-publishers-epub-remediated)). |
| `table-headers-unmatched.csv` | Look at each row. It's a row of `table-headers.csv` that matches no table now, because the table's text or shape changed or the table is gone. If the table changed, its new row is in `table-headers-new.csv`. |
| `table-headers-sample.csv` | Check it, and then rename it to `table-headers.csv`. It's your sidecar without the unmatched rows, and with the `drafted-by` and `reviewed` columns if the sidecar had none. |
| `ids-renamed.csv` | Check any link to an id that it lists. Two elements on a page had the same id, so TextbookImprover renamed one. A link to that id leads to the element that kept it. If the link should lead to the other one, give one of them a different id in the source. |

### Reports that only record what happened

| Report | What it records |
|---|---|
| `table-headers-report.csv` | For every data table: what the sidecar declares, what TextbookImprover guessed and why, and a status. |
| `math-repaired.csv` | Each change to an equation's characters, each piece of text made into an equation, and each dash made into a minus sign. To undo one, see [Math kept as it was](#math-kept-as-it-was). |
| `page-names-report.csv` | Every page cut from a longer source, and which piece of the source it is. |
| `spacer-images.csv` | The images that TextbookImprover treated as spacers. |
| `fidelity.csv` | What a target's format can't hold, for each page, so that reading the file back wouldn't restore it ([Word output](formats.md#word-output)). |
| `epub-copy.csv` | What a `source` target changed in a publisher's EPUB. A row that ends in `left-as-it-was`, or is `names-no-file`, needs attention ([The publisher's EPUB, remediated](epub-input.md#the-publishers-epub-remediated)). |

## Sidecars

| Sidecar | What it holds | What a row is matched by |
|---|---|---|
| `image-alt.csv` | Alt text for an image, or that the image is decorative | The image's path ([Alt text](#alt-text)) |
| `table-captions.csv` | A table's description | The table's label, or its position on the page ([Table descriptions](#table-descriptions)) |
| `table-headers.csv` | Which cells of a table are headers, or that it's a layout table | A code computed from the table's content ([Table headers](#table-headers)) |
| `bare-links.csv` | What to do with a link whose text is its address | The address ([Bare links](bare-links.md)) |
| `languages.csv` | A page's language, if it isn't the book's | The page's name ([A page's language](#a-pages-language)) |
| `math-keep.csv` | Math to leave as the author wrote it | The kind of change, the page, and the math ([Math kept as it was](#math-kept-as-it-was)) |
| `page-names.csv` | The name of a page cut from a longer source | The source and its headings ([Naming the pages](splitting.md#naming-the-pages)) |
| `slide-titles.csv`, `reading-order.csv`, `drawn-lists.csv` | A slide's title, its reading order, and its drawn lists | The deck, and the slide or shape ([Slides](slides.md#the-reports-and-the-sidecars)) |

A book with no sidecars converts normally. The reports then list everything that could be decided.

## Work with someone who only fills in sidecars

If someone fills in the reports but doesn't work in the project's folder:

1. Convert the book, and send them these files:
   - the reports to fill in, from `output/reports/<part>/`. For PowerPoint decks, include the `media/` folder next to the reports, which holds the images.
   - the converted pages: the whole `output/html/` folder, so that the images appear.
   - any sidecar that you want them to check.
   - a link to [Filling in sidecars](sidecars.md).
2. When they return a report, look for rows whose answer is blank. In most sidecars, a blank answer means that a person checked the item and it should stay as it is. Ask about a blank `Alt` for an image that has no alt text: TextbookImprover would leave the image without a description and stop listing it.
3. Add the rows to the sidecar. If the sidecar doesn't exist yet, save the returned report under the sidecar's name.
4. Convert the book again. The new reports list what is still undecided.

Don't convert an edited version of the book while someone has the reports, if you can avoid it. If a table changes, its row in `table-headers-new.csv` no longer matches, and if a table is added or removed, the positions in `table-captions-missing.csv` can shift.

## Where to keep sidecars

Keep each sidecar in `sidecars/<part>/` under the name that this page gives. No setting changes that location.

Sidecars are separate from `output/`, which you can delete and build again, and from `src/`, which you replace if the publisher releases a new version. They're the only files in a project that no program can recreate. Once you've put real work into them, keep the project under version control, or at least back up its settings and `sidecars/`.

## How TextbookImprover reads a sidecar

Each sidecar is a CSV file. These rules apply to all of them:

- **Columns are read by position, not by name.** Don't rearrange them. A sidecar written by hand needs no row of column names.
- **A repeated row of column names is skipped**, wherever it is, so you can paste a whole report at the end of a sidecar.
- **If two rows are for the same item, the last one is used.**
- **A sidecar that is a link must lead to a file inside the part's own folders.** Otherwise, the run stops ([What a part reads](layout.md#what-a-part-reads)).

### The byte-order mark

The byte-order mark is three bytes at the start of a UTF-8 file. Excel needs it: [Microsoft documents](https://support.microsoft.com/en-us/excel/opening-csv-utf-8-files-correctly-in-excel) that Excel opens a UTF-8 CSV correctly with the mark. Without it, Excel uses the computer's own character set, and an en dash appears as `â€“`.

TextbookImprover writes the mark in every report. It also adds the mark to any sidecar that lacks it, prints a message, and changes nothing else in the file. It does this even if the sidecar holds only plain English letters, so that a script can treat every sidecar alike. In Python, read a sidecar with the encoding `utf-8-sig`, which drops the mark.

If the sidecar has characters outside ASCII, such as accented letters, TextbookImprover prints those lines when it adds the mark. Check them, because a file in another character set can occasionally look like valid UTF-8: "Gauß’s" saved in Windows-1252 reads as "Gauߒs".

### Cells that look like formulas

Excel and LibreOffice Calc treat a cell that begins with `=`, `+`, `-`, or `@` as a formula. A book's own text could therefore put a formula in a report. To prevent that, TextbookImprover writes an apostrophe before any cell that begins with one of these characters, a tab, a line break, or the full-width form of one of the four, as [OWASP recommends](https://owasp.org/www-community/attacks/CSV_Injection). For example, a report shows `'-40 degrees on a thermometer`. If the cell already begins with apostrophes before such a character, TextbookImprover adds one more.

When TextbookImprover reads a sidecar, it removes that one apostrophe. A script that reads the files with Python's `csv` module sees the apostrophe. The functions `csv_rows` and `dict_rows` in `lib/sidecars.py` remove it.

Excel for Microsoft 365 (version 2610) opens such a file with the apostrophes visible and saves it unchanged as CSV UTF-8 (Rob's test, 2026-11-12). Without the apostrophes, it ran `=1+2` and `=UPPER("abc")` when it opened the file, and saved the results.

## A sidecar that isn't UTF-8

Excel's plain "CSV" format saves a file in the computer's own character set (its code page), not in UTF-8. If such a sidecar holds an accented letter, a dash, or a curly quotation mark, TextbookImprover rewrites it in UTF-8 before converting anything, and prints a warning. The tools that read a sidecar on their own do the same: `table-headers.py`, `split-pages.py`, `util/remediate.py`, `util/round-trip-decks.py`, and `util/shortdoi.py`.

TextbookImprover rewrites the sidecar in these steps:

1. **It works out the code page.** In the US and Western Europe, this is normally Windows-1252 (Excel for Windows, and Excel for Mac since 2016) or Mac OS Roman (older versions of Excel for Mac). This is how others report that Excel saves files; it hasn't been tested here. TextbookImprover reads the lines in both, and chooses the one that puts fewer characters where text wouldn't have them. For example, "don’t" in the wrong code page reads as "donÕt". If the two are equal, it chooses Mac OS Roman if the lines end with a carriage return alone, and Windows-1252 otherwise.
2. **It leaves any line that is already UTF-8 unchanged**, such as rows pasted from a report.
3. **It keeps the original file** beside the sidecar, with the code page in its name: `image-alt.csv.windows-1252` or `image-alt.csv.mac-roman`. It adds `.2` if that name is taken, and never overwrites an earlier copy.
4. **It writes the sidecar in UTF-8 with the byte-order mark.** If writing fails, the original stays in place.
5. **It prints the first ten lines that it converted**, and then the first ten lines with characters outside ASCII that it left unchanged. A character that isn't visible, such as a no-break space, appears as its code: `<U+00A0>`.

### Check the lines in the warning

If a character isn't what the author wrote, TextbookImprover chose the wrong code page. This can happen if:

- the file was saved on a computer set up for Central or Eastern Europe, Greece, Turkey, Russia, or East Asia;
- the file was saved as "CSV (MS-DOS)";
- the file is in Mac OS Roman, but its characters are also plausible in Windows-1252. For example, "señor" reads as "se–or", "Noël" as "No‘l", and "x≤y" as "x²y"; or
- a line in another code page happens to be valid UTF-8 too, so TextbookImprover left it unchanged. For example, "20 Å²" in Windows-1252 reads as "20 Ų".

If *every* line of a file happens to be valid UTF-8, TextbookImprover can't detect the problem and prints no warning about the code page.

### If TextbookImprover stops

TextbookImprover stops, and leaves the sidecar unchanged, if it can't read the lines sensibly in either code page. That's usual for a file in Cyrillic or Greek, and for "CSV (MS-DOS)". It also stops for a file with control characters, and for Excel's "Unicode Text" format, which isn't a CSV file.

### Save the file in UTF-8 yourself

1. If TextbookImprover rewrote the sidecar, delete the rewritten file, and rename the saved original back to the sidecar's name: `image-alt.csv.windows-1252` to `image-alt.csv`.
2. Open the file in Excel on the Windows computer that saved it. Check that a few accented letters and dashes look right.
3. Choose Save As, and choose "CSV UTF-8 (Comma delimited)" as the file type, under the same name.
4. Run `convert.py` again.

On a Mac, use LibreOffice Calc instead, because Excel for Mac is reported to open every such file as Windows-1252. When LibreOffice Calc opens the file, choose its character set in the settings window, such as "Western Europe (Apple Macintosh)". Save the file as "Text CSV" with the character set "Unicode (UTF-8)".

If you know the code page, you can also convert the file in a terminal:

```bash
iconv -f WINDOWS-1250 -t UTF-8 image-alt.csv.windows-1252 > image-alt.csv
```

## A sidecar that TextbookImprover can't change or read

### It can read the sidecar but can't change it

TextbookImprover still uses the sidecar. It leaves the file as it is and prints a warning that gives the reason and what would fix it. (If the sidecar holds only ASCII characters, it prints a note instead, except in the case of another user's file.)

| Reason | What to do |
|---|---|
| The sidecar is read-only, or you don't have permission to change it | Make it writable, or ask its owner for permission |
| You don't have permission to write in its folder, or the disk is read-only | Make the folder writable, or move the project |
| The sidecar has a second name (a hard link), and rewriting it would separate the two | Replace it with a copy of its own |
| Excel has the sidecar open, on Windows | Close it in Excel (Excel is reported to lock an open file; not tested here) |
| The sidecar belongs to another user | See below |

**Another user's sidecar.** TextbookImprover doesn't rewrite another user's sidecar, even if you have permission to change it, because the rewritten file would belong to you. Either ask the owner to save it in UTF-8 with the byte-order mark, or replace it with your own copy that keeps the same permissions:

```bash
cp -p image-alt.csv mine.csv
mv -f mine.csv image-alt.csv
```

In some shared folders, such as `/tmp` on Linux, only a file's owner can replace it. (`ls -ld` shows a `t` or `T` at the end of the folder's permissions.) There, ask the owner.

Don't run the conversion as the other user or as root, because the book's output files would then belong to that user. A run as root does rewrite another user's sidecar, and keeps its owner. If root can't keep the owner, as in some containers, TextbookImprover leaves the sidecar unchanged.

On Windows, TextbookImprover can't find out who owns a file, so it rewrites any sidecar that it has permission to change (not tested here).

On Linux, a rewritten sidecar keeps its owner, permissions, user attributes, access control list, and SELinux label. On macOS, it doesn't keep an access control list (not tested here).

### It can't read the sidecar

- **If you don't have permission to read the sidecar, or it's a link to a file that doesn't exist, or it's a pipe**, the run goes on without it and prints a warning. The book is then missing the decisions in that sidecar.
- **If the system reports an error**, such as a failing disk or a disconnected network drive, the run stops.

[Troubleshooting](troubleshooting.md#reports-and-sidecars) explains how to fix each of these.

## Who drafted a value, and whether it's been reviewed

Most reports to fill in, and so their sidecars, end with two columns. They're named `Drafted by` and `Reviewed`, or `drafted-by` and `reviewed` in `table-headers.csv` and `languages.csv`.

- **`Drafted by`** is `TI` if TextbookImprover suggested the value, a model's name if a model did, and blank if a person wrote it.
- **`Reviewed`** is blank until a person has checked the value. Then it holds their name or initials, and a date if they like. Only a person fills it in.

TextbookImprover uses a drafted value whether or not anyone has reviewed it, because a plausible answer usually serves a reader better than none. At the end of a run, it prints how many drafted values haven't been reviewed, for each sidecar.

A row without these columns counts as written by a person. `table-headers.csv` is the exception, because its rows usually start as TextbookImprover's suggestions. If that sidecar has no `drafted-by` column, the run writes `table-headers-sample.csv`: the same sidecar with the two columns added, and with `TI` in each row that matches the current suggestion. Check it, and rename it to `table-headers.csv`.

## Alt text

### What a value of `Alt` does

| Value | Effect |
|---|---|
| Text | Replaces the source's own alt text. |
| *(blank)* | Keeps the source's alt text, and records that a person checked it. TextbookImprover doesn't list the image again. |
| `[decorative]` | Gives the image an empty alt text, so that screen readers skip it. |
| *(no row)* | The image hasn't been reviewed. TextbookImprover lists it if its alt text is missing, too long, or doesn't describe the image. |

A blank doesn't mean decorative. "The alt text is fine" and "this image tells the reader nothing" are different decisions.

### How rows are matched to images

`image-alt-missing.csv` gives each image's path as TextbookImprover needs it: `chapter-1/media/image1.png` for an image inside `chapter-1.docx`, or the path that the page uses for an image with a file of its own. A space is written as `%20`. An image in the book's own `media/` folder, such as the CNX unpacker writes, is listed under its page's name.

If no image has exactly the row's path, TextbookImprover ignores the extension, because it renames the images in Word files to match their real formats. It doesn't do that if two images in the folder differ only in their extensions: a row for `images/logo.png` doesn't describe `images/logo.svg`.

One row describes an image file everywhere it appears. If the same image appears twice on a page with different alt text in the source, TextbookImprover prints a warning and uses the first.

In a PowerPoint deck, a picture is matched by its content, so one row covers every copy in every deck. The exception is a picture that the slides crop in different ways: each copy that needs a decision has a row of its own. Other objects are matched by deck, slide, and shape ([Slides](slides.md#the-reports-and-the-sidecars)).

### Which alt text doesn't describe the image

TextbookImprover lists an image if its alt text is:

- a file name or extension, such as `chart.png`, or the image's own file name without the extension;
- a camera's or program's name for a file, such as `IMG_2041`;
- only punctuation, or only a word such as "image" or "picture";
- a shape's default name (`Picture 3`), or a clip-art id;
- a description that Office generated ("Description automatically generated"), which Office asks a person to check;
- a web page's title that was copied with the picture (`Marketing Mix Explained | Quizlet`);
- a credit instead of a description (`By Jane Roe - Own work, CC BY-SA 4.0`);
- text that matches a pattern in the `images.alt_placeholders` setting; or
- the same as a different image's alt text. TextbookImprover compares the contents of the image files, so it doesn't list two copies of one image.

The `Reason` column gives the reason. The setting `images.alt_max_chars` sets how long alt text can be: 120 characters by default. The same rules apply to slides ([What's checked](slides.md#whats-checked)).

## Table descriptions

### How rows are matched to tables

- **A table with a label**, such as "Table 2.1", is matched by the label. The label can be in the table's own caption or in a paragraph beside the table.
- **A table with no label** is matched by its page and its position there: `chapter-3#table-2`. The position counts data tables and layout tables, but not a table that holds only an image. It changes if a table is added or removed above this one on the page.
- **A page's name with a label**, `2-practice#Table 2.1`, matches only that page's table. TextbookImprover tries this form before the label alone. `import-pages.py` writes rows of this kind, so that another book's `Table 2.1` doesn't describe your own ([Importing pages from another book](archives.md#importing-pages-from-another-book)).

### Tables in a variant file

A variant file replaces a page for one target or one audience ([Editions](configuration.md#editions)). It uses its page's sidecars. For a table in the variant `ch03.instructors.docx`, TextbookImprover uses the first of these rows that exists:

1. the variant's name and the label: `ch03.instructors#Table 2.1`;
2. the variant's name and the position: `ch03.instructors#table-2`;
3. the label alone: `Table 2.1`; and
4. the position, on the page, of the table with the same words in each cell: `ch03#table-1`.

If there is none, and the page has the same table, TextbookImprover lists the table under the page's name, so that one row serves both. `table-headers.csv` needs none of this, because it matches a table by its content. An image in a Word variant has a path of its own, such as `ch03.instructors/media/rId10.png`. If it has no row, it takes the row of the same image on the page.

### Descriptions in a remediated copy

A `source` target writes each description into the copy of a Markdown file as the table's `Table:` line. It can't do that for a table written in HTML inside a Markdown file. That table gets its description in the pages, the EPUB, and the PDF, but not in the copy ([Formats](formats.md#source)).

## Table headers

### What a value of `headers` does

| Value | Effect |
|---|---|
| `first-row` | The top row's cells are the columns' headers. |
| `first-column` | The first column's cells are the rows' headers. |
| `both`, or `matrix` | Both. |
| `none`, or `grid` | The table has no headers. |
| `layout` | The table isn't a data table ([Layout tables](#layout-tables)). |
| *(blank)*, or any other value | TextbookImprover uses its own guess. |
| `manual`, `list` | Accepted and kept, but they have no effect yet. TextbookImprover converts the table as the source marks it. |

### How rows are matched to tables

The `key` is a code computed from the table's words and shape. You never need to type one. It doesn't change when the table moves, or when you change settings. It does change if someone edits the table in the source.

If a row's key matches no table, the run prints a warning and continues:

- `table-headers-unmatched.csv` lists the row;
- `table-headers-new.csv` has a new row for the table as it is now; and
- `table-headers-sample.csv` is your sidecar without the unmatched rows. Check it, and rename it to `table-headers.csv`.

### When the source already marks the headers

If a source marks a table's headers, TextbookImprover uses them instead of guessing, and `supplier` is `source` in `table-headers-report.csv`. A row in `table-headers.csv` overrides them. A source can mark headers in these ways:

- **HTML:** `<th>` cells. A single cell across the top of the table is a title or a group's name, not a header row.
- **Word:** the bookmarks that [Freedom Scientific documents for JAWS](https://doccenter.freedomscientific.com/doccenter/archives/training/samplefiles/usethebookmarkfeatureinwordfortableheaders-oldertechnique.htm), in one of the table's cells. `Title` marks a header row and a header column, `ColumnTitle` a header row, and `RowTitle` a header column. Anything after the word only keeps the name unique: `ColumnTitle_2`. A `docx` target writes these bookmarks, so a table keeps its headers if you convert the Word file again. Freedom Scientific calls this an older technique, and it hasn't been tested with JAWS here.

### How TextbookImprover guesses

`table-headers-report.csv` gives the guess for each table in `guess`, and explains it in `reason`.

- **`none`** is the guess only if there is evidence that no cell is a header: every cell is a number or an amount, the cells are one list arranged in columns, or a note about the rows above it runs across the middle of the table. It's never the guess if something in the source marks a header row.
- **`unknown`** means that no rule fits. In `table-headers-new.csv`, `headers` is then blank, so a person has to decide. TextbookImprover converts the table as the source marks it. In nine test books, 20 of 1,045 data tables were `unknown`, including payoff matrices, tables laid on their sides, and glossaries of formulas.

If `status` is `needs-source`, no cell in the table could be a header, so no value in the sidecar can help. Add the headers in the source: in Word, or as `<th>` cells in an HTML page.

### Layout tables

A layout table only positions things on the page, such as a picture beside its description or the steps of a worked example beside their results.

**What makes a table a layout table:**

- a row in `table-headers.csv` with the value `layout`;
- `role="presentation"` or `role="none"` on a table in an HTML page;
- `\tagpdfsetup{table/tagging=div}` before a table in a LaTeX book; or
- having only one cell, such as a box around a note, unless the source makes that cell a header or the table has a caption.

Word doesn't record its own "Mark as layout table" command ([Troubleshooting](troubleshooting.md#tables)). So a Word table with more than one cell is a layout table only if the sidecar has a row for it. Tables in PowerPoint decks can't be layout tables.

**What TextbookImprover does with a layout table:**

- It writes no header cells, even if the source marks some.
- HTML pages and EPUBs get `role="presentation"`. On a narrow screen, the cells are stacked.
- A PDF gets a group of paragraphs in place of a table, and a caption becomes a paragraph before it.
- A Markdown target writes the table in HTML with its role, so that it's still a layout table when it's read back.
- TextbookImprover doesn't list the table as needing a description. If `table-captions.csv` has one, TextbookImprover ignores it and prints a message. The table still counts in the positions of the tables after it.
- A `source` target writes the decision into an HTML page or a LaTeX book. It can't write it into a Word file, and prints a message.

If a source marks a table as a layout table and it isn't one, enter its headers, or `none`, in `table-headers.csv`.

## Tables with group rows

A group row, or band, is a row that is one cell across the whole table and names the rows below it. [Mark table headers](sidecars.md#tables-with-a-title-row-or-group-rows) shows an example. TextbookImprover suggests `split-at`, `caption-rows`, and `part-captions` for such a table, whether it comes from Word or HTML. In HTML, a `<tbody>` that begins with a single cell across the table, or with its own row of `<th>` cells, is also a group.

### What the `tables.bands` setting does

Each target's `tables.bands` setting decides how a table with groups is written:

- **`split`**, the default for HTML, EPUB, and PDF, makes one table for each group, with the group's name in its caption.
- **`group`**, the default for Word, Markdown, and AsciiDoc, keeps one table with a section for each group. If you convert that file again, TextbookImprover can still split the table for HTML.
- **`column`**, never a default, keeps one table and puts the groups' names in a new first column. It works only if every group has the same column headers. Otherwise, the table is split.

`split` is the default because it's the form that NVDA reads completely, tested in Chrome and Firefox: NVDA reads each table's caption when the reader reaches it. In one table with groups, NVDA announces a group's name for a data cell only if the names are in a column of their own, and then only when the reader moves down. With `column`, NVDA announced the column headers inconsistently. No other screen reader has been tested.

### How a table is divided

- **Column headers:** a header row above the first group is repeated in each part. If a group has its own header row, name that row in `split-at`, and it heads only its part.
- **Captions:** each part's caption is the table's caption and the group's name. If one group row comes directly after another, both names go into the caption: "Table 3.2: Part Two: Group B".
- **The table's title:** a wide first row is the table's title (`caption-rows`), not a group, if it's followed by a header row that all the groups share, or directly by the first group. If the groups have their own header rows, it's the first group.
- **Notes:** a wide row isn't a group if nothing follows it but other wide rows, or if it ends like a sentence and comes right after a row of data in a table that ends with such a row. It stays in the table. If a table has such a note before its last row, TextbookImprover doesn't guess a header column, because no cell in the note could be a row's header.
- **The table's foot:** an HTML `<tfoot>` goes at the end of the last part.
- **Ids:** the first part keeps the table's id, and the others get a number: `costs-2`. A repeated header row keeps its ids only in the first part. TextbookImprover removes a cell's `headers` attribute if it names a cell in another part, and marks the headers with `scope`.
- **Narrower parts:** if every cell in a part spans two columns, TextbookImprover removes the unused columns, because HTML doesn't allow a column in which no cell begins.

If `split-at` names a row that has no rows of its own below it, or `part-captions` has the wrong number of captions, the run prints a message.

## A page's language

TextbookImprover works out each page's language once, and uses it in every target. It uses the first of these that exists:

1. the page's row in `languages.csv`;
2. the language that the page's own file states, if it's a different language than the project's and not just a different region. (A page in `en-GB` doesn't override a book in `en-US`, because a Word file's language often only reflects the computer that made it.); and
3. the project's language, `project.language`, which is `en` if you haven't set it.

If every page's file is marked with the same other language, the run prints a message that suggests setting `project.language`.

### The `languages.csv` sidecar

```csv
source,language,found,drafted-by,reviewed
chapter-3,es,chapter-3.docx: most of its text,TI,RS 2026-10-23
intro,fr-CA,,,
```

TextbookImprover reads the first two columns: the page's name or its file's name, and a language tag such as `es`, `fr-CA`, or `zh-Hant`. For a PowerPoint deck, use the file's name without `.pptx`. If a row names no page, or its language isn't a valid tag, the run prints a warning and ignores it.

`languages-new.csv` has a row for each page whose own file put it in another language. TextbookImprover uses that language whether or not you add the row to the sidecar. Add it to keep the decision, to correct it, or to record that a person checked it.

TextbookImprover copies a hand-written page in the pass-through folder (`_pt/`) into an HTML target unchanged, including its language. In an EPUB or a PDF, it treats the page like any other.

### Where a file states its language

- **Word:** the language of most of the letters, as Word determines it from the text's own formatting, its styles, and the document's default. If no letter has a language, TextbookImprover uses the one in the document's properties.
- **PowerPoint:** the language of most of the text. If the text has none, TextbookImprover uses the default text style's language, and then the masters'.
- **A Word file or deck from OpenStax:** the custom property `language`, if the custom property `company` is `OpenStax`. OpenStax's Word files mark all text as US English, even in a Spanish book.
- **Markdown:** `lang` in the YAML block.
- **HTML:** the `lang` attribute of `<body>`, or else of `<html>`.
- **AsciiDoc:** the `lang` attribute.
- **LaTeX:** the main language that the preamble gives through babel, polyglossia, or `\DocumentMetadata`.

### What each output gets

A page in another language is marked in every output. The EPUB, the cartridge, and the PDF as a whole keep the book's language.

- **HTML:** the page has its own `lang`. The header, the footer, the menu, and the heading above the notes, which come from the book's settings, are marked in the book's language.
- **EPUB:** each of the page's files has its language, and the footer has the book's.
- **Lists of pages**, such as the table of contents, the menu, and the links to the next and previous pages: each title is marked in its page's language. A group's title takes the language of its opening page, or the language that all its pages share.
- **Notes moved to another page** (`notes.placement`): each note keeps the language of the page it came from.
- **PDF:** the page's text and headings are tagged in its language ([PDF](formats.md#pdf)).
- **Word, Markdown, and AsciiDoc:** the file has the page's language. A Markdown or AsciiDoc file keeps the source's own `lang` if only the region differs, and states no language if the source didn't and the page is in the project's language. If `merge: groups` puts pages in different languages into one file, each is marked inside it.
- **Slides:** the page, the PDF, the PowerPoint file, and the web presentation are in the deck's language.

### What a remediated copy gets

A `source` target's copy gets the page's language if the file states none. If `languages.csv` gives the page a different language than its file states, the copy is changed to match: in a Word file or a deck, every style and piece of text that had the old language; in an HTML page, its `lang`; and in a Markdown file, its `lang`. The same happens if OpenStax's property, or the project, gives a different language. Text that the author marked in a third language keeps it.

**In a LaTeX book's copy,** the main file's `\DocumentMetadata` gets the project's language, if the project states one and the file doesn't. Each page in another language is marked so that LaTeX tags it in that language. This has an effect only if LaTeX's tagging is on, either because the target sets `tagging: "on"` or because the book turns it on. Some details:

- TextbookImprover changes only the main file's preamble. LaTeX sets the language when it begins to read a page's `\include`d file, and resets it at the end.
- A chapter that the main file begins after such a page is marked in the book's language, so that it doesn't inherit the page's.
- In a class without chapters, such as `article`, a section that the main file adds after a page's file is in the book's language.
- A page whose text is in the main file itself, before the first `\include`, can't be marked. The run prints the page's name. To mark it, move the text into a file of its own and `\include` that, or build the PDF with `pdf.from: pages`. A document that `\include`s nothing is marked as a whole.
- The word "Chapter" in a heading is in the language that babel is set to, which is the book's unless the author changes it for that chapter.
- A passage that the author marked with babel is tagged in its language too ([The source target](latex.md#the-source-target)).

## Math kept as it was

`math-keep.csv` lists math that the [math repairs](configuration.md#math) shouldn't change, such as a micro sign that really means micro.

```csv
Kind,Page,Before
equation,chapter-2,5 µm
symbol,,μ
minus,chapter-4,"–1,"
```

Copy rows from `math-repaired.csv`. TextbookImprover reads only the first three columns:

- **`Kind`:** `equation` leaves an equation's characters as they were. `expression` and `symbol` leave a piece of text as text. `minus` leaves the dashes in a piece of text as they were.
- **`Page`:** the page's name, or a deck's file name without `.pptx`. If it's blank, the row applies to every page.
- **`Before`:** the math as the report gives it.

The sidecar also applies to a remediated copy of a Word file or a deck. If a row has no effect, because the book no longer has that math or the repair wouldn't change it, the run prints a warning that lists the row. To turn off a whole kind of repair, use the settings `math.repair_equations`, `math.from_text`, and `math.minus_in_text`.

## After a Markdown round trip

A `markdown` target writes the decisions in the sidecars into the Markdown itself: captions, alt text, `{.decorative}` for a decorative image, and a marker around a table that declares its headers. An `asciidoc` target does the same in AsciiDoc's own forms. If you then use that Markdown as the book's source, it no longer needs sidecars for those decisions.

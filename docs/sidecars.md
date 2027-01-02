# Filling in sidecars

TextbookImprover can fix many accessibility problems in a book or a set of slides by itself, but some need a person's judgment: what an image shows, for example, or whether a link needs a clearer name. This page is for the person who makes those decisions. You don't need to know how to run TextbookImprover. All the work is done in a spreadsheet program, such as Excel or LibreOffice Calc.

If you also run the conversion, [Sidecar reference](sidecar-reference.md) explains how TextbookImprover reads these files and lists every report.

- [What reports and sidecars are](#what-reports-and-sidecars-are)
- [What you need](#what-you-need)
- [The steps](#the-steps)
- [Which report to fill in first](#which-report-to-fill-in-first)
- [Describe images](#describe-images)
- [Describe tables](#describe-tables)
- [Mark table headers](#mark-table-headers)
- [Decide what to do with bare links](#decide-what-to-do-with-bare-links)
- [Check each page's language](#check-each-pages-language)
- [Name pages cut from a longer file](#name-pages-cut-from-a-longer-file)
- [Keep math as it was written](#keep-math-as-it-was-written)
- [Slides](#slides)
- [Check suggested answers](#check-suggested-answers)
- [Use a spreadsheet program](#use-a-spreadsheet-program)
- [Common mistakes](#common-mistakes)

## What reports and sidecars are

Both are CSV files: plain tables that any spreadsheet program can open.

- A **report** is a list of questions. TextbookImprover writes it, with one row for each image, table, link, or slide that needs a decision.
- A **sidecar** is a list of answers. It holds the rows that a person has filled in. TextbookImprover applies these answers every time it converts the book, so you make each decision only once, and the author's original files don't have to change.

Each report has a matching sidecar. For example, `image-alt-missing.csv` is a report that lists images without a usable description, and `image-alt.csv` is the sidecar that holds the descriptions. When you fill in a row of a report and add it to the sidecar, TextbookImprover uses your answer and leaves that row out of the next report.

## What you need

- **The reports**, and any sidecars that already exist.
- **The converted pages**, so that you can see each image and table where it appears. They're web pages: double-click one to open it in your browser.
- **The original book or slides**, if the converted pages don't make something clear.

**If someone sends you the files**, ask them for all three. You'll send back the files that you fill in.

**If you work in the project's folder**, this is where the files are. The folders named `book` are for a book, and a project can have others, such as `slides`:

| Files | Location in the project's folder |
|---|---|
| Reports | `output/reports/book/` |
| Sidecars | `sidecars/book/` |
| Converted pages | `output/html/` |
| The author's original files | `src/book/` |

The rest of this page applies in both situations, except where it states otherwise.

## The steps

1. **Open a report** in your spreadsheet program. ([LibreOffice shows a window of settings first](#libreoffice-calc).)
2. **Fill in the answer column** of each row. The sections below explain each report. Don't change the first column, because TextbookImprover uses it to match your answer to the image, table, link, or slide.
3. **Enter your name or initials in the `Reviewed` column**, with the date if you like: `RS 2026-12-17`.
4. **Delete the rows that you haven't decided.** In most reports, a blank answer means "I checked this, and it should stay as it is", and TextbookImprover doesn't list the item again. A row that you delete appears in the next report.
5. **Save your answers** as a CSV file in UTF-8. In Excel, the file type is "CSV UTF-8 (Comma delimited)", not "CSV (Comma delimited)". See [Use a spreadsheet program](#use-a-spreadsheet-program).

Where you save your answers depends on how you work.

### If someone sent you the files

Save each report under the name it already has, and send it back. The person who runs TextbookImprover adds your rows to the sidecars.

If you were sent a sidecar to check or correct, edit it directly and send it back in the same way.

### If you work in the project's folder

Put your answers in the sidecar, not only in the report: **the next conversion replaces the reports.**

- **If the sidecar doesn't exist yet**, save the filled-in report as the sidecar. For example, save `output/reports/book/image-alt-missing.csv` as `sidecars/book/image-alt.csv`.
- **If the sidecar already exists**, open it, copy the rows that you filled in from the report, and paste them below its last row. You can paste the row of column names too, because TextbookImprover skips it.

Then convert the book again, or ask the person who runs TextbookImprover to do it. The new reports list only what is still undecided. To change an answer later, edit its row in the sidecar. If a sidecar has two rows for the same item, TextbookImprover uses the last one.

## Which report to fill in first

TextbookImprover writes a report only if there's something to decide, so you may not have all of these. They're listed roughly in order of how much they help a reader who uses a screen reader, which is a program that reads a page aloud.

| Report | Sidecar | The question |
|---|---|---|
| `image-alt-missing.csv` | `image-alt.csv` | [What does this image show?](#describe-images) |
| `table-headers-new.csv` | `table-headers.csv` | [Which cells are this table's headers?](#mark-table-headers) |
| `table-captions-missing.csv` | `table-captions.csv` | [What is this table about?](#describe-tables) |
| `slide-titles-new.csv` | `slide-titles.csv` | [What is this slide's title?](#give-slides-titles) |
| `reading-order-new.csv` | `reading-order.csv` | [In what order should this slide be read?](#correct-the-reading-order) |
| `drawn-lists-new.csv` | `drawn-lists.csv` | [Is this group of text boxes a list?](#confirm-lists-drawn-with-shapes) |
| `languages-new.csv` | `languages.csv` | [Is this page in another language?](#check-each-pages-language) |
| `bare-links-new.csv` | `bare-links.csv` | [Should this link's text change?](#decide-what-to-do-with-bare-links) |
| `math-repaired.csv` | `math-keep.csv` | [Did TextbookImprover change math that it shouldn't have?](#keep-math-as-it-was-written) |
| `page-names-new.csv` | `page-names.csv` | [Do you want different file names for these pages?](#name-pages-cut-from-a-longer-file) |

You can ignore a report that isn't in this table. The others are for the person who runs TextbookImprover.

## Describe images

**Report:** `image-alt-missing.csv`. **Sidecar:** `image-alt.csv`.

Alt text is a short description of an image. A screen reader reads it aloud to a person who can't see the image. This report lists each image whose alt text is missing, is too long, or doesn't describe the image.

| Column | What it holds |
|---|---|
| `Image` | The image's file. Don't change it. |
| `Alt` | **Your answer goes here.** |
| `Source` | The page that shows the image. |
| `Reason` | Why the image is listed, such as `missing` or `too long (199 characters)`. |
| `CurrentAlt` | The alt text that the image has now, if any. |

For each row, open the page that `Source` names (`chapter-1` is the file `chapter-1.html`), find the image, and read the text around it. Then fill in `Alt`:

- **If the image tells the reader something**, describe what it tells them, normally in 120 characters or fewer.
- **If the image is only decoration**, enter `[decorative]`, with the brackets. Screen readers then skip the image.
- **If the text in `CurrentAlt` is already right**, leave `Alt` blank. That records that you checked it. Don't do this for an image that has no alt text: TextbookImprover would leave the image without a description and stop listing it.

To write a good description:

- **Describe what the image means on this page**, not everything in it. The same photograph of a factory might illustrate pollution in one chapter and employment in another.
- **For a graph or chart, give its main point**, with the most important numbers.
- **If the image contains words that matter, include them.**
- **Don't begin with "Image of" or "Picture of".** Screen readers already announce that it's an image.
- **Don't repeat the caption or the text next to the image.**
- **If 120 characters aren't enough**, give the main point in `Alt`, and ask the author to put the details in the text, where every reader can use them.

For example, for a line graph in a section on gasoline prices:

| | `Alt` |
|---|---|
| Not useful | graph.png |
| Not useful | A line graph |
| Useful | Gasoline prices rose from $2.17 in 2020 to $3.95 in 2022, then fell to $3.52 in 2023. |

The W3C's [alt decision tree](https://www.w3.org/WAI/tutorials/images/decision-tree/) helps with harder cases, such as an image that is also a link.

## Describe tables

**Report:** `table-captions-missing.csv`. **Sidecar:** `table-captions.csv`.

A caption tells a reader what a table is about before they read it. This report lists each table that has only a number ("Table 2.1"), or no caption at all.

| Column | What it holds |
|---|---|
| `Label` | The table's number, such as `Table 2.1`. If the table has no number, this is the page's name and the table's position on the page: `chapter-3#table-2` is the second table on the page `chapter-3`. Don't change it. |
| `Description` | **Your answer goes here.** |
| `Source` | The page that holds the table. |
| `Excerpt` | The first words in the table, to help you find it. |

Write a short phrase that tells the reader what the table compares or lists. Don't include the table's number, because TextbookImprover adds it. For example:

| `Label` | `Description` |
|---|---|
| `Table 2.1` | Price and quantity demanded of gasoline |
| `chapter-3#table-2` | Chart types and when to use each |

If you leave `Description` blank, the table stays as it is, and TextbookImprover doesn't list it again.

Positions such as `chapter-3#table-2` count only tables of information. A table that holds nothing but an image isn't counted.

## Mark table headers

**Report:** `table-headers-new.csv`. **Sidecar:** `table-headers.csv`.

A header is a cell that names a column or a row, such as "Price" at the top of a column of prices. When a person moves through a table with a screen reader, it announces the headers that apply to each cell, but only if the headers are marked. Many books don't mark them, so TextbookImprover suggests an answer for each table. **Your job is mostly to check the suggestions.**

| Column | What it holds |
|---|---|
| `key` | A long code that identifies the table. Don't change it. |
| `headers` | **The suggested answer. Correct it if it's wrong.** |
| `split-at`, `caption-rows`, `part-captions` | Answers for tables with title or group rows, explained below. |
| `source`, `label` | The file that holds the table, and the table's number if it has one. |
| `preview` | The first row of the table, to help you find it. |
| `drafted-by` | `TI` if TextbookImprover suggested the answer. |
| `reviewed` | **Your name or initials, once you've checked the row.** |

Find the table on its page, and choose the value of `headers` that fits:

| Value | Meaning | Example |
|---|---|---|
| `first-row` | The top row names the columns. | A list of years and prices, with "Year" and "Price" at the top |
| `first-column` | The first column names the rows. | Two columns: terms on the left, definitions on the right |
| `both` | The top row names the columns, and the first column names the rows. | Regions down the side, years across the top |
| `none` | No cell is a header. | A grid of numbers with no labels |
| `layout` | The table doesn't hold information. It only positions things on the page. | A picture beside a paragraph |

Type the value exactly as it appears here, in lowercase. TextbookImprover treats any other value as a blank.

If `headers` is blank, TextbookImprover couldn't work out which cells are headers. If you can't either, delete the row so that the table stays on the list. If a table needs headers that it doesn't have, tell the author: headers must be added in the original file, not here.

### Tables with a title row or group rows

Some tables have a row that is a single wide cell. TextbookImprover suggests what to do with these rows in the next three columns, by row number. Count every row, starting with 1 at the top of the table.

In this table, rows 2 and 5 name groups:

| Row number | First cell | Second cell | Third cell |
|---|---|---|---|
| 1 | Region | 2020 | 2021 |
| 2 | North America (one wide cell) | | |
| 3 | Canada | 10 | 12 |
| 4 | Mexico | 8 | 9 |
| 5 | Europe (one wide cell) | | |
| 6 | France | 7 | 8 |
| 7 | Spain | 6 | 6 |

- **`split-at`** lists the rows that name groups: here, `2,5`. In web pages, EPUBs, and PDFs, TextbookImprover makes a separate table for each group, because NVDA, the screen reader used most in testing, reads that better than one table with groups.
- **`caption-rows`** lists rows at the top that are really the table's title, such as `1`. TextbookImprover moves their words into the caption.
- **`part-captions`** is usually blank, and then TextbookImprover makes each group's caption from the table's caption and the group's name. To write the captions yourself, enter them in order with `|` between them. Give each caption in full, including the table's number: `Table 3.2: Sales in North America|Table 3.2: Sales in Europe`.

If TextbookImprover lists a row that isn't a title or a group, delete that row's number.

## Decide what to do with bare links

**Report:** `bare-links-new.csv`. **Sidecar:** `bare-links.csv`.

A bare link shows its own web address as its text, as in many reference lists. A screen reader reads the whole address aloud, which can take a long time.

| Column | What it holds |
|---|---|
| `URL` | The address. Don't change it. |
| `Replacement` | **Your answer: a shorter address or other text.** |
| `Title` | **Your answer, if you want one: text that appears when the mouse is over the link.** |
| `Source` | The pages that have the link. |
| `Context` | The text just before the link, which is often the citation. |

Choose one of these for each link:

- **To keep the link as it is**, leave both answers blank. This is a good choice for a short address in a reference list.
- **To use a shorter address**, enter it in `Replacement`. TextbookImprover changes both the link's text and where it leads. For an address that begins with `https://doi.org/`, the [shortDOI service](https://shortdoi.org/) gives a short one that leads to the same place, such as `https://doi.org/10/b8xx35`.
- **To show words instead of the address**, enter the words in `Replacement`. The link still leads to the same place. In a reference list, keep an address, because readers of a printed copy need it.

[Bare links](bare-links.md) explains the reasons behind these choices.

## Check each page's language

**Report:** `languages-new.csv`. **Sidecar:** `languages.csv`.

A screen reader needs to know a page's language to pronounce it correctly. This report lists each page whose file is marked with a different language than the rest of the book.

| Column | What it holds |
|---|---|
| `source` | The page. Don't change it. |
| `language` | **The suggested answer. Correct it if it's wrong.** |
| `found` | Where TextbookImprover found the language. |
| `drafted-by`, `reviewed` | See [Check suggested answers](#check-suggested-answers). |

Open the page, and check that it's in the language given. The answer is a language code: `es` for Spanish, `fr` for French, or `fr-CA` for Canadian French. The W3C's [Choosing a language tag](https://www.w3.org/International/questions/qa-choosing-language-tags) explains how to find others. If the page is really in the book's own language, enter that language's code.

TextbookImprover uses the suggested language even if you don't add the row to the sidecar. So the rows that need the most attention are the wrong ones.

If a page is in another language but isn't in the report, you can add a row for it. Enter the page's name in `source` and the code in `language`.

## Name pages cut from a longer file

**Report:** `page-names-new.csv`. **Sidecar:** `page-names.csv`.

If a book has a long file for each chapter, TextbookImprover can cut each one into shorter web pages. This report lists the file name that TextbookImprover gave to each page, such as `chapter-7--economies-of-scale`. The names appear in the pages' web addresses.

Fill in this report only if you want different names. Change `name` in the rows that you want to change, and delete the other rows. A name can contain only letters, digits, periods, underscores, and hyphens. Don't change the other columns.

Decide on names early. Once readers have links to a page, changing its name breaks those links.

## Keep math as it was written

**Report:** `math-repaired.csv`. **Sidecar:** `math-keep.csv`.

There's nothing to fill in here. This report lists the changes that TextbookImprover made so that screen readers read math correctly. For example, it replaces a dash that stands for a minus sign with a real minus sign, and turns math that was typed as text, such as "μ = 34", into an equation.

| Column | What it holds |
|---|---|
| `Kind` | The kind of change: `equation` (a character in an equation was replaced), `expression` or `symbol` (text became an equation), or `minus` (a dash became a minus sign) |
| `Page` | The page with the change |
| `Before`, `After` | The math before and after the change |

Look for changes that are wrong: for example, a micro sign (µ, as in 5 µm) that became the Greek letter mu, or a phrase that isn't math. Some of these characters look alike, so `Before` and `After` can seem identical.

Copy only the rows with wrong changes into `math-keep.csv`, without editing them. TextbookImprover then leaves that math as the author wrote it. If someone sent you the files, save those rows in a new file named `math-keep.csv`, and include the row of column names.

To keep the same math unchanged on every page, delete the page's name from `Page` in that row.

## Slides

Reports about PowerPoint slides are in a folder of their own, usually `output/reports/slides/`, and their sidecars are in `sidecars/slides/`. Images, table headers, bare links, languages, and math work as described above, with these differences:

- **Images:** the `Image` column names a copy of the image, such as `media/91a31086d5a20bcc.png`, that TextbookImprover saves next to the report. Open that file to see the image. One row covers every copy of the image, on every slide, and `Source` lists the slides. If the slides crop the image to show different parts, each copy has its own row.
- **Shapes, charts, and videos:** an entry such as `week1/slide-259/shape-3` has no image file. To find it, use `Source`, which gives the slide's number in PowerPoint: `week1.pptx slide 4`. The number in `slide-259` is PowerPoint's own code for the slide, not its position.
- **Table headers:** `split-at`, `caption-rows`, and `part-captions` have no effect. `layout` isn't available.

### Give slides titles

**Report:** `slide-titles-new.csv`. **Sidecar:** `slide-titles.csv`.

People who use a screen reader often move through a presentation by its slide titles. This report lists each slide that has no title, or that has the same title as an earlier slide.

Check the suggestion in `Title`, and replace it if you have a better one. For example, TextbookImprover suggests `Market Basics (2)` for the second slide titled "Market Basics", but "Market Basics: Supply" tells the reader more. TextbookImprover puts the new title on the slide in place of the repeated one, so everyone sees it. If you leave `Title` blank, the slide stays as it is.

A row with only a presentation's name in the `Slide` column is for the title of the whole presentation.

### Correct the reading order

**Report:** `reading-order-new.csv`. **Sidecar:** `reading-order.csv`.

A screen reader reads the items on a slide in an order that PowerPoint stores, which can differ from how they're arranged. This report lists each slide where the two differ.

| Column | What it holds |
|---|---|
| `Slide` | The slide's code. Don't change it. |
| `Order` | **The suggested order: the items' numbers, in the order they should be read. Correct it if it's wrong.** |
| `Source` | The presentation and the slide's number. |
| `Shapes` | Each item's number, name, and text, in the order they're read now. |
| `Note` | Anything that kept TextbookImprover from suggesting a better order. |

Look at the slide, and decide the order in which you'd read it aloud. For example, suppose that `Shapes` contains `2 TextBox 1 "Why prices move"; 3 TextBox 2 "Lower text"; 4 TextBox 3 "Upper text"`. Then `2 4 3` reads the heading, the upper text, and the lower text. If you leave `Order` blank, the slide stays as it is.

If two items overlap, changing their order can change which one is in front. If `Order` is blank because a background picture is in the way, enter `[decorative]` for that picture in the image report. That usually solves the problem.

### Confirm lists drawn with shapes

**Report:** `drawn-lists-new.csv`. **Sidecar:** `drawn-lists.csv`.

Some slides show a list as separate text boxes with a shape or a number beside each one. A screen reader reads them as separate items, not as a list. This report lists each group that looks like a list. `Items` holds the numbers of the text boxes, from top to bottom, `Kind` is `bulleted` or `numbered`, and `Text` shows the first words.

If the group is a list, and its items are in the right order, leave the row as it is and fill in `Reviewed`. If it isn't a list, clear `Items`.

## Check suggested answers

In some reports, TextbookImprover has already filled in an answer. Another person, or an AI model, may also have drafted answers for you to check. Two columns at the end of each row keep track of this:

- **`Drafted by`** shows who suggested the answer: `TI` for TextbookImprover, the name of an AI model, or blank if a person wrote it. Don't change it, even if you correct the answer.
- **`Reviewed`** is blank until a person has checked the answer. Enter your name or initials, and the date if you like.

TextbookImprover uses a suggested answer even if nobody has reviewed it, and prints how many are still unreviewed. So fill in `Reviewed` only if you've compared the answer with the page. An AI model's description of an image can sound right and still be wrong, especially about numbers and the names of people.

`math-repaired.csv` and `page-names-new.csv` don't have these columns.

## Use a spreadsheet program

### Excel

1. Open the report by double-clicking it.
2. When you save, choose File > Save As, and choose **CSV UTF-8 (Comma delimited)** as the file type.
3. If Excel warns that some features might be lost, keep the CSV format. The warning is about formatting, such as colors and column widths, which these files don't use.

The other type, "CSV (Comma delimited)", can damage accented letters, dashes, and curly quotation marks. TextbookImprover can usually repair such a file, but it's safer not to need that.

### LibreOffice Calc

1. When you open a report, a window of settings appears. Choose **Unicode (UTF-8)** as the character set and **Comma** as the separator.
2. When you save, choose File > Save, and then "Use Text CSV Format!". If you use Save As, choose "Text CSV" as the file type and "Unicode (UTF-8)" as the character set.

### An answer that begins with `=`, `+`, `-`, or `@`

A spreadsheet program treats such a cell as a formula. Type an apostrophe first: `'-40 degrees on a thermometer`. TextbookImprover removes the apostrophe. For the same reason, you may see an apostrophe at the start of some cells in a report. Leave it there.

### Letters or dashes that look wrong

If you see characters such as `â€“` or `Ã©` in a file, the program opened it with the wrong character set. Close the file without saving it. In LibreOffice Calc, open it again and choose "Unicode (UTF-8)". In Excel, use Data > From Text/CSV, and choose "65001: Unicode (UTF-8)" as the file origin.

### A page name that turns into a date

Excel can change a page name such as `3-1` into a date such as `1-Mar`, which TextbookImprover can't match to the page. If you see this, close the file without saving it, and use LibreOffice Calc. In its settings window, select the column and set its type to Text.

## Common mistakes

- **Leaving unfinished rows in the file.** A blank answer means that you checked the item and it should stay as it is. Delete each row that you haven't decided.
- **Changing the first column.** TextbookImprover can't match the row any more, and ignores your answer.
- **Saving as an Excel workbook (`.xlsx`).** TextbookImprover reads only CSV files.
- **Deleting, renaming, or rearranging columns.** Hide the columns that you don't need instead.
- **Editing only the report, if you work in the project's folder.** The next conversion replaces it. Put your answers in the sidecar.
- **Writing `decorative` without brackets.** A screen reader would read the word "decorative" aloud. Enter `[decorative]`.
- **Marking an image as decorative because it's hard to describe.** If the image tells the reader something, it needs a description. Ask the author if you aren't sure what the image shows.

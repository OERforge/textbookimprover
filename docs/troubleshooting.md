# Troubleshooting and known limits

This page explains the messages and problems you're most likely to see, and how to fix each one. The last section, [Known limits](#known-limits), lists what TextbookImprover can't do.

To find a message, search this page for a few of its words. Leave out file names and numbers, because yours will differ from the ones here. A heading in quotation marks is part of a message, word for word. In commands, `$T` is the folder where you cloned TextbookImprover. [Terms these pages use](glossary.md) defines terms such as run, target, and sidecar.

- [Starting the programs](#starting-the-programs)
- [Source files](#source-files)
- [Converting on a cloud-synced drive](#converting-on-a-cloud-synced-drive)
- [Settings](#settings)
- [Reports and sidecars](#reports-and-sidecars)
- [PDFs](#pdfs)
- [Finished pages](#finished-pages)
- [Known limits](#known-limits)

## Starting the programs

### `import: command not found`

You ran a Python script with `bash` or `sh`, which prints this message along with many others. (If ImageMagick is installed, you'll see an error from its `import` program instead.) Every program in `bin/` and `util/` is a Python script, so run it with `python3`:

```bash
python3 $T/bin/convert.py
```

### `/usr/bin/env: 'python3\r': No such file or directory`

You ran a script by its name alone, and its lines end the way Windows ends them (CRLF). This happens if an editor on Windows saved the file, or if Git for Windows cloned the repository with its `core.autocrlf` setting turned on.

To run the script anyway, use `python3 $T/bin/convert.py`. To repair the file, and to keep Git from changing the line endings again:

```bash
sed -i 's/\r$//' $T/bin/convert.py
git config --global core.autocrlf input
```

## Source files

### "These files would each be the same page"

TextbookImprover names a page after its source file. It leaves out the extension and replaces characters that don't work well in a link. Two files whose names become the same page name can't both be used, because one page would overwrite the other. For example, each of these pairs would be one page:

- `ch1.md` and `ch1.adoc`
- `Chapter 1.docx` and `Chapter-1.html`
- `about.docx` and `_pt/about.md`

The message lists the files. Rename one of them, or move the one that isn't part of the book out of `src/book/`, and run `convert.py` again.

`convert.py` also stops if two files replace the same page for the same target, such as `ch1.print.md` and `ch1.print.adoc`. Keep only one of them.

### "A source's name can't begin with a hyphen"

A source file has a name such as `-intro.md` or `--draft.docx`. `convert.py` stops because the programs it starts, such as Pandoc, could read the name as an option instead of a file. Rename the file, and change any setting that names it, such as `latex.main`. Then run `convert.py` again.

### "file(s) aren't what their names say"

The contents of a file don't match its extension. `convert.py` lists each file with the reason, and stops before it converts anything. These are common causes:

- **The file is empty.** A cloud-synced drive may list a file before downloading its contents. Open the file, or set the drive to keep the file on your computer. See [Converting on a cloud-synced drive](#converting-on-a-cloud-synced-drive).
- **The file is an old Word document (`.doc`) that someone renamed to `.docx`.** Open the document in Word and save it as a Word Document (`.docx`).
- **The file is a web page that was saved under a picture's name.** Download the picture again.

### "can't be read as a Word file"

The `.docx` file is damaged or incomplete. Copy or download the file again. If Word can still open the file, save it under a new name from Word and use the new file.

### "media reference(s) could not be resolved"

A page shows an image that isn't on disk, or that's in a format that one of your targets can't show. `convert.py` lists each image in `output/reports/book/media-unresolved.csv`, and doesn't convert anything.

- **If the image isn't on disk**, put the file where the source looks for it, or correct its name in the source.
- **If the image is an EMF or WMF file**, convert it to another format, such as PNG, and use the PNG in its place. Word uses these two formats for some equations, charts, and diagrams, but browsers, EPUB readers, and LaTeX can't show them. To convert an image that's inside a Word document, right-click the image in Word, choose Save as Picture, save it as a PNG, and put the PNG in the document in place of the original. `convert.py` doesn't stop for these images if every target is a Word file, a PowerPoint file, or a `source` target's copy. In a PowerPoint deck that is itself a source, `convert.py` prints a warning instead of stopping.

### "name(s) in the sources don't name their files as every reader would"

A page names an image or another file in a way that works on some computers but not on others, or not in an EPUB. `convert.py` lists each name with one of these reasons:

- the name uses a backslash (`assets\figure.png`), which only Windows understands;
- the name uses different capital letters than the file (`Figure.PNG` for `figure.png`); or
- the extension is for a different kind of image (a PNG image named `figure.jpg`).

There are two ways to fix this:

- **Correct the sources.** Change the name in the source to match the file, or rename a file that has the wrong extension. `util/import-files.py` can do this for Markdown, HTML, and AsciiDoc pages ([Bringing files into a part](layout.md#bringing-files-into-a-part)).
- **Have TextbookImprover work around the names.** Set `media.fix_names: true` under `defaults:` in `conversion.yaml`. TextbookImprover then finds the right file for each name, prints a warning, and leaves your sources as they are.

### "can't be read (Permission denied)"

If the message begins with `WARNING`, the run went on:

- If the message names a sidecar or a folder of sidecars, see ["so this run goes on without it"](#so-this-run-goes-on-without-it).
- If the message mentions `ti-archive.yaml`, TextbookImprover couldn't check whether the project's files have changed since you packed the project. Give yourself permission to read the file or folder that the message names, and the next run makes the check.

Otherwise, you don't have permission to read a source file, a folder in `src/`, a settings file, or a file that a setting names. Give yourself permission to read the file or folder, and run the program again. On Linux or macOS, for example:

```bash
chmod u+r src/book/chapter-1.docx
chmod u+rx src/book/images
```

If the file belongs to someone else, ask its owner to give you permission.

### A source file has no page

Check these causes:

- **The source file is in a folder inside `src/book/`.** TextbookImprover reads source files only directly in `src/book/`, and it doesn't warn you about others. Move the file up into `src/book/`. (A LaTeX book can keep its own arrangement of folders.)
- **Another source has the same name.** If `ch1.docx` and `ch1.md` are both in `src/book/`, TextbookImprover uses `ch1.docx`. It ignores `ch1.md` and prints a note that the file is left over from an earlier version. Likewise, it ignores `ch1.html` and prints a note if there is a `ch1.docx`, `ch1.md`, or `ch1.adoc`. Rename the file if it's a different page.
- **The file is Word's lock file.** While a document is open, Word keeps a small file beside it whose name begins with `~$`. TextbookImprover skips that file.

If the page is in `output/html/` but not in the cartridge, the page isn't listed under `contents` in `project.yaml`. `convert.py` prints a warning that names the page. Add the page to `contents`, or run `convert.py` with `--include-all-html`.

## Converting on a cloud-synced drive

**Keep the project in a folder under your Linux home directory**, and copy the finished files to the cloud-synced drive afterward. Avoid working in a folder that Google Drive, OneDrive, or Dropbox syncs, which Windows Subsystem for Linux (WSL) shows under `/mnt/`. Such a folder can cause two problems:

- **Empty files.** The drive can list a file before it has downloaded the file's contents. `convert.py` stops if a source file or an image is empty, and names the file.
- **Errors that change from one run to the next.** The drive can be slow to show one program a file that another program just wrote. One run fails, the next fails in a different way, and the third succeeds.

A large book also converts noticeably faster under your Linux home directory ([Installation](installation.md#on-windows-wsl-first)).

## Settings

### "project.yaml not found, so the book has no identifier or title"

This is normal the first time you run `convert.py` in a new project. The HTML pages are finished, but TextbookImprover can't build a cartridge until the book has an identifier and a title. Fill them in, in the sample settings file that the run wrote, and move the file into place. [A first run](first-run.md#quick-start) explains how.

### "is set twice in the same block"

A settings file gives the same setting on two lines. The message names the setting and the line of the second one. Delete one of the two. This can happen if you add a setting to a sample file that already lists it.

## Reports and sidecars

### Reports keep listing a problem that you fixed

Compare the first column of your row in the sidecar with the first column of the report. The two must match exactly, because TextbookImprover uses that column to find the image or table:

- **For alt text** (`image-alt.csv`), the first column is the image's path, such as `chapter-3/media/image1.png`. TextbookImprover also accepts the path with a different extension or with none, unless another image in the same folder has the same name.
- **For a table's description** (`table-captions.csv`), the first column is the table's label, such as `Table 2.1`. If the table has no label, the first column is the table's position on the page, such as `chapter-3#table-2`.

### A position such as `chapter-3#table-2` names a different table than you expect

TextbookImprover counts only the data tables on a page, from top to bottom. It doesn't count a table that only holds an image, because it turns that table into a figure. To see which table a row of the report is about, read the row's `Excerpt` column.

### "wasn't UTF-8"

The sidecar wasn't saved in UTF-8, the text encoding that TextbookImprover uses. Excel causes this if you save a file as "CSV" instead of "CSV UTF-8 (Comma delimited)". TextbookImprover worked out the encoding, rewrote the sidecar in UTF-8, and kept a copy of the original beside it, with a name such as `image-alt.csv.windows-1252`.

Check the lines that the warning shows, especially accented letters, dashes, and quotation marks:

- **If every character is right**, you don't need to do anything.
- **If a character is wrong**, TextbookImprover guessed the wrong encoding. Put the copy back in place of the sidecar, open it in Excel, and save it as "CSV UTF-8 (Comma delimited)".

[A sidecar that isn't UTF-8](sidecar-reference.md#a-sidecar-that-isnt-utf-8) has the details.

### "isn't UTF-8, and doesn't read as Windows-1252"

The sidecar wasn't saved in UTF-8, and TextbookImprover couldn't work out which encoding it's in. The run stops and leaves the sidecar unchanged. Open the sidecar in the program that saved it, and save it again in UTF-8. In Excel, choose "CSV UTF-8 (Comma delimited)".

### "can't be rewritten as UTF-8", or "isn't rewritten as UTF-8"

The sidecar isn't in UTF-8, and TextbookImprover was unable to rewrite it, or didn't rewrite it because it belongs to another user. The run still used the sidecar. Check the lines that the warning shows, as for ["wasn't UTF-8"](#wasnt-utf-8).

The simplest fix is to save the sidecar yourself as "CSV UTF-8 (Comma delimited)". Or remove whatever kept TextbookImprover from rewriting the file. The warning gives the reason, and its last line gives the remedy:

| Reason | Remedy |
|---|---|
| The sidecar is read-only, or you don't have permission to change it | Make the sidecar writable |
| You don't have permission to change the folder | Make the folder writable |
| Excel has the sidecar open (on Windows) | Close the sidecar in Excel |
| The sidecar belongs to another user | Ask the owner to save it in UTF-8, or replace it with a copy of your own |

To replace another user's sidecar with your own copy that has the same permissions:

```bash
cp -p image-alt.csv mine.csv
mv -f mine.csv image-alt.csv
```

Don't solve this by running `convert.py` as the other user or as root, because the book's output files would then belong to that user. [Sidecar reference](sidecar-reference.md#a-sidecar-that-textbookimprover-cant-change-or-read) explains each of these cases.

### "has no byte-order mark"

The sidecar is in UTF-8, but it's missing the byte-order mark: three bytes at the start of a file that tell Excel that the file is in UTF-8. TextbookImprover normally adds the mark and prints "had no byte-order mark: one is added". You don't need to do anything.

If the message states that the sidecar "can't be given one" or "isn't given one", TextbookImprover read the sidecar correctly but couldn't change it. Excel may show the wrong characters if you open the sidecar. The remedies are the same as for [a sidecar that can't be rewritten](#cant-be-rewritten-as-utf-8-or-isnt-rewritten-as-utf-8).

### "so this run goes on without it"

The run ignored the sidecar, so the finished book is missing the decisions you recorded there. The warning gives the reason:

- **"Permission denied"**: you don't have permission to read the sidecar. Give yourself permission (on Linux or macOS, `chmod u+r sidecars/book/image-alt.csv`), or ask the sidecar's owner to do so. If the warning names a folder, such as `sidecars/book`, the run ignored every sidecar in it. Give yourself permission to read the folder (`chmod u+rx sidecars/book`).
- **"is a link to …, which isn't there"**: the sidecar is a link to a file that doesn't exist. Put the sidecar itself in place of the link.
- **"isn't a file but a pipe or a device"**: put the sidecar itself in its place.

Then run `convert.py` again.

### "so the run stops rather than go on without what it holds"

The system reported an error, such as `Input/output error`, when TextbookImprover tried to read a sidecar. The cause may be a failing disk or a network drive that has disconnected. Run `convert.py` again once you can open the file. If the disk is failing, first copy the sidecar to another disk.

## PDFs

### "LaTeX stopped on its first run"

LaTeX, the program that makes the PDF, found an error, so TextbookImprover didn't build the PDF. For example:

```text
LaTeX stopped on its first run, at line 4023 of the book's LaTeX, on the page two:
```

1. **Find the page.** The message names the page of the book that caused the error: here, the page `two`.
2. **Read the indented lines.** They're LaTeX's own error message. The last one (`l.4023 …`) shows the text that LaTeX was reading when it stopped.
3. **Check the page for the usual causes:** LaTeX code in a Markdown page, or a formula. If the page isn't at fault, check `header-includes` in the file that the `pdf.metadata` setting names.
4. **Follow any advice at the end of the message.** TextbookImprover adds advice if LaTeX needs a package or a font that isn't installed, or doesn't support the book's language. For a missing package, the advice includes the command that installs it.

If the message begins "LaTeX stopped on its second run", or a later one, look for the cause in a heading or a caption. LaTeX saves their text during one run and reads it back in the next.

For more detail, read LaTeX's log. The message gives the location of the log, `book.log`, and of the LaTeX that TextbookImprover wrote, `book.tex`, whose line numbers the log uses. Both are in `output/work/staging/targets/<target>/` until you next build the target.

### "LuaLaTeX was killed", or "because it was refused memory"

The computer ran out of memory, or reached a limit on memory. The book itself isn't at fault. ("LuaLaTeX was killed" can also mean that LuaLaTeX used all the processor time it's allowed. In that case, the message mentions `--max-time`, the option that sets the limit.)

The message gives the number of pages LaTeX had finished, which shows how close the book came:

- **If only a few dozen pages were left**, close other programs and run `convert.py` again. Don't build other large books at the same time.
- **If most of the book was left**, use a computer with more memory, or raise the memory limit of the container or server that you're using.
- **If the message states that LuaLaTeX was refused memory**, TextbookImprover's own limit may be the cause. Run `convert.py` again with a higher `--max-memory` ([What a run may use](layout.md#what-a-run-may-use)).

### "Error producing PDF."

Pandoc, not TextbookImprover, ran LaTeX. This happens only if the book shows a picture from a web address and you used `--allow-remote-pictures`. LaTeX's error follows the message, but TextbookImprover keeps no log. To get the more detailed message described above, save the picture in `src/book/` and change the page to use the saved copy ([Bringing files into a part](layout.md#bringing-files-into-a-part)).

## Finished pages

### "Up to date, and not built"

TextbookImprover builds a target again only if something that affects it has changed: its settings, its source files, its sidecars, the files that its settings name, the options you used, or the version of a program. It doesn't notice some changes, such as a newly installed font.

If you expected a change and don't see it, build every target again:

```bash
python3 $T/bin/convert.py --rebuild
```

To delete everything in `output/` first, use `--clean`. See [What a run writes](layout.md#what-a-run-writes).

### A page is in the wrong place in the book

Correct the order under `contents` in `project.yaml`. If `project.yaml` has no `contents`, TextbookImprover worked out the order itself and wrote it to `output/reports/book/project-sample.yaml`. Copy `contents` from there into `project.yaml`, and correct it. [Where the page order comes from](first-run.md#where-the-page-order-comes-from) explains how TextbookImprover chooses the order.

### A video shows no captions, or a YouTube video shows an error

This happens if you open a page by double-clicking its file, and it doesn't happen on a website. Chrome and Edge don't load captions for a page opened in that way, and YouTube's player needs the page to have a web address.

To see the pages as they'd appear on a website, run this in the folder that holds them:

```bash
cd output/html
python3 $T/util/contrib/serve-html.py
```

[Seeing it play on your own computer](formats.md#seeing-it-play-on-your-own-computer) explains more.

## Known limits

### Tables

- **TextbookImprover can't write missing table headers.** If no cell in a table could be a header (a grid of measurements, for example), `table-headers-report.csv` lists the table as `needs-source`. Add the headers in the source: in Word, or as `<th>` cells in an HTML page. If the table does have header cells and they just aren't marked as headers, you don't need to change the source. Enter a value in `table-headers.csv` instead ([Sidecar reference](sidecar-reference.md#table-headers)).
- **Tables with several levels of headers are only partly marked.** TextbookImprover marks each header cell as the header of a column or a row. In a table where one header spans several others, a screen reader may need more: a list, in each data cell, of the headers that apply to it (HTML's `headers` and `id` attributes). TextbookImprover doesn't add that list. If you can, divide the table into simpler ones.
- **Strikethrough may not reach a screen reader.** Some screen readers don't announce struck-out text. If a table uses strikethrough to show words that were cut, explain that in the table's caption or a column heading.
- **TextbookImprover can't detect Word's "Mark as layout table".** Word's Accessibility Checker offers this as a fix for a table with no header row. Word then removes the table's style, but records nothing in the file to show that you marked the table. If the shading of a header row came from the style, the row also stops looking like a header row, and TextbookImprover converts the table as if it had no headers. Do this instead:
  - **If the table holds data**, give it a caption, and headers if it needs them. Don't mark it as a layout table.
  - **If the table only arranges things on the page**, enter `layout` for it in `table-headers.csv`. A remediated copy of the Word file can't record this choice. (TextbookImprover already treats a box made from a one-cell table with no caption as a layout table.)

### Images and formulas

- **A formula that's an image stays an image.** A screen reader can read only its alt text. To make the formula itself accessible, write it as an equation in the source: a Word equation, TeX in Markdown or LaTeX, or MathML in an HTML page. TextbookImprover does make one repair to the alt text. If the alt text spells out a name one letter at a time ("upper C u s t o m e r"), TextbookImprover joins the letters into a word.
- **An image that several Word files use is stored once for each page.** TextbookImprover doesn't combine the copies.

### Cartridges

- **Links between pages may not work after you import a cartridge.** TextbookImprover doesn't convert them to the learning management system's own kind of link.
- **A cartridge holds the pages of only one `html` target.** It can also hold slide decks from the same project ([Decks beside the book](packaging.md#decks-beside-the-book)), but not the book's EPUB or PDF.
- **You can't build a cartridge by giving `cartridge-files.txt` to `zip`.** The files it lists are in several folders, and `zip` would store them under the wrong paths. Use `convert.py --zip`.

### PDF checkers

[PAC](https://pac.pdf-accessibility.org), a free Windows program that checks a PDF against the PDF/UA-1 standard, can report two errors that aren't faults in the PDF:

- **"Table header cell has no associated subcells".** The PDF does record what each header cell applies to, but it uses a part of the PDF standard (a `ClassMap`) that PAC doesn't read. veraPDF, another checker, doesn't report this error. The LaTeX developers have decided to keep the current method ([discussion #930](https://github.com/latex3/tagging-project/discussions/930)).
- **"Invalid use of a TR structure element".** If a long table continues on another page, LaTeX repeats the header row and marks the repeated row as an artifact, so that a screen reader skips it. PAC rejects that, although the PDF 2.0 standard (ISO 32000-2, Annex L) allows it ([issue #1583](https://github.com/latex3/tagging-project/issues/1583)). You may never see this error, because TextbookImprover normally removes the repeated row from the table's structure (the `pdf.repair_captions` setting).

### Comparing two runs

`util/compare-output.py` matches tables by their position on the page. If you add a table, it reports every later table on that page as changed. It also reports a `.docx` file and its `.json` intermediate file as a duplicated name, which you can ignore.

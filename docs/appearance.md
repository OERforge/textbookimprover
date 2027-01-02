# How the book looks

This page explains the settings that change the look of web pages, EPUBs, PDFs, and Word files: headers and footers, a cover, the PDF's page and fonts, and your own templates and stylesheets. All of them go in `conversion.yaml`, in the project's root folder. Under `defaults:`, a setting applies to every target. Inside one target, it applies to that target only ([Targets](configuration.md#targets)).

- [Header and footer](#header-and-footer)
- [A cover](#a-cover)
- [The PDF's page](#the-pdfs-page)
- [The PDF's fonts](#the-pdfs-fonts)
- [A PDF that meets WCAG 1.4.8 (AAA)](#a-pdf-that-meets-wcag-148-aaa)
- [Page settings allowed for a book that you don't trust](#page-settings-allowed-for-a-book-that-you-dont-trust)
- [A book's own template and stylesheet](#a-books-own-template-and-stylesheet)
- [Headings that skip a level](#headings-that-skip-a-level)
- [Caption labels](#caption-labels)

## Header and footer

```yaml
defaults:
  footer: |
    *Your Textbook Here* is licensed
    [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
```

Enter `header` and `footer` as Markdown, or as the name of a Markdown file.

**The header** appears only on web pages, above the page's content. **The footer** appears in these places:

| Output | Where the footer appears |
|---|---|
| Web pages | Below each page's content |
| EPUB | At the end of each file in the EPUB, except the cover and the navigation |
| PDF | In small type at the bottom of every page, under the page number |
| Word | In Word's own footer, on every page |
| Markdown and AsciiDoc | At the end of each file. If you convert that file again, TextbookImprover leaves this footer out and adds the one from your settings. |

Slides have no footer. Neither does a PDF built from a LaTeX book's own files (`pdf.from: book`), or the copy that a `source` target makes. Finished HTML pages in the pass-through folder (`_pt/`) don't get a header or footer either.

- **Links and pictures:** in a PDF or a Word file, a link in the footer appears as plain words. Outside web pages, so does a link to one of the book's own files, and a picture appears as its alt text.
- **TextbookImprover doesn't check the header or footer.** Write alt text for any picture yourself. For a course cartridge, also list the picture under [`common_files`](configuration.md#files-shared-by-many-pages).
- **Screen readers** announce the header and the footer as separate areas of the page, and can jump past them.
- **In a PDF with a narrow bottom margin,** leave room for the footer. The `footskip` value in the [page's settings](#the-pdfs-page) sets how far below the text the page number is, and the footer goes below that.

## A cover

```yaml
defaults:
  cover:
    image: images/cover.jpg
    alt: "Statistics by Example: a line of dots rising from left to right"
```

An EPUB and a PDF then open with the picture on a page of its own. Put the file in the project's root folder, or in a folder of your own there, and give its path from the root folder. To use a different cover for one target, set `cover` in that target. For no cover, set `image: ""`.

### Choose the picture

- **Format:** JPEG or PNG. The build stops for anything else. JPEG suits photographs, and PNG suits drawings and lettering.
- **Size:** 1,600 by 2,560 pixels is a good choice. It's [the size that Amazon recommends](https://kdp.amazon.com/en_US/help/topic/G200645690), and it's within Apple Books' limits: at least [1,400 pixels on the shorter side](https://help.apple.com/itc/booksassetguide/en.lproj/itc2ce75bc9c.html), and [no more than 5.6 million pixels in all](https://help.apple.com/itc/booksassetguide/en.lproj/itca71ad3c33.html). The run prints a warning if the longer side is under 1,000 pixels.
- **Color:** RGB. The run prints a warning for a CMYK picture, because some e-readers may not show it correctly.
- **Shape:** TextbookImprover never crops or stretches the picture. On a US Letter page, 1,600 by 2,560 leaves a white band of about 0.8 inch on each side, and 1,980 by 2,560 fills the page. If the book will also be sold in a bookstore, you can give the EPUB a cover of its own.

### Describe the picture

If you leave out `alt`, TextbookImprover uses the book's title. That's enough if the cover shows only the title and decoration. Otherwise, include the other words on the cover and anything in the picture that matters, as [DAISY recommends](https://kb.daisy.org/publishing/docs/epub/cover.html).

### The cover in a PDF

The cover isn't counted in the page numbers, and a PDF viewer shows its page number as "Cover". If the PDF is set up for two-sided printing, as it is by default, a blank page follows the cover. Neither page has a footer. If a printer needs the cover as a separate file, build the PDF without one.

A PDF built from a LaTeX book's own files gets the cover too. Slides, and the files from a `latex` target, don't.

### Make the cover file smaller

The settings that [make images smaller](images.md#make-images-smaller) also apply to the cover, except in a PDF built from a LaTeX book's own files. TextbookImprover makes a smaller copy and doesn't change your file. For a cover of 1,600 by 2,560 pixels:

| `images.compress` | The cover in the output |
|---|---|
| `none` (the default) | Your file |
| `print` | The same number of pixels, with a JPEG quality of 90 at most |
| `screen` | 1,320 by 2,112 pixels, with a quality of 85 at most |
| `small` | 660 by 1,056 pixels, with a quality of 75 at most |

## The PDF's page

By default, a PDF has US Letter pages with margins of 1 inch at the sides and 0.8 inch at the top and bottom. The text is 12-point IBM Plex Serif, aligned on the left only, with lines 1.5 times the type's size apart. Links are blue.

These settings are in the file `bin/pdf-layout.yaml`, in TextbookImprover's folder. To change them for one book:

1. Copy the file into the project's root folder. In this command, `$T` is TextbookImprover's folder:

   ```bash
   cp $T/bin/pdf-layout.yaml .
   ```

2. Change the values that you want to change. You can delete the other lines, because TextbookImprover uses the default for any setting that's missing.
3. Name the copy in `conversion.yaml`:

   ```yaml
   defaults:
     pdf:
       metadata: pdf-layout.yaml
   ```

Don't edit the file in TextbookImprover's folder. An update could replace it, or fail because you changed it.

### The settings

| Setting | Default | What it does |
|---|---|---|
| `fontsize` | `12pt` | The size of the text. Any size works, such as `13.5pt`. |
| `papersize` | `letter` | The paper, such as `a4`. |
| `geometry` | See the file | The margins, and the distance to the page number (`footskip`). An empty list, `[]`, gives LaTeX's own margins. |
| `linestretch` | `1.25` | The space between lines, as a multiple of LaTeX's own. LaTeX's own is about 1.2 times the type's size, so 1.25 gives 1.5 times. |
| `ragged-right` | `true` | `true` aligns text on the left only and doesn't break words at the ends of lines. `false` aligns both sides. |
| `colorlinks` | `true` | `false` gives links the same color as the text. |
| `linkcolor`, `urlcolor`, `citecolor`, `filecolor`, `toccolor` | Blue, but black in the table of contents | The color of each kind of link. |
| `underline-links` | `false` | `true` underlines links. |
| `mainfont`, `sansfont`, `monofont`, `mathfont` | IBM Plex | See [The PDF's fonts](#the-pdfs-fonts). |
| `paragraph-space` | Half a line | The space between paragraphs, such as `1em`. |
| `note-spacing` | Single spacing | The space between lines in footnotes and captions. `1.25` matches the text. |
| `wcag-aaa` | `false` | `true` makes the build check the length of lines ([below](#a-pdf-that-meets-wcag-148-aaa)). |

You can also use any of [Pandoc's variables for LaTeX](https://pandoc.org/MANUAL.html#variables-for-latex), such as `documentclass` or `header-includes`. A `title`, `subtitle`, `author`, or `date` in this file replaces the project's own in the PDF.

Write `true` or `false`, not `yes`, `no`, `on`, or `off`. Recent versions of Pandoc read `no` and `off` as ordinary words, so `colorlinks: no` gives colored links. Don't set anything twice, because Pandoc stops with an error.

### Books with a page of their own

- **Markdown books:** if the book already has a metadata file for Pandoc, such as `_preamble.md`, you can name that file instead. Margins or line spacing set by its own LaTeX replace TextbookImprover's.
- **LaTeX books** keep the type size, paper, margins, and line spacing that the book's preamble sets ([LaTeX sources](latex.md#the-pdf-target)). A `pdf.metadata` file changes only what it lists. A PDF built from the book's own files (`pdf.from: book`) is exactly as the author designed it.
- **OpenStax books:** `unpack-cnx.py` puts a copy of the file in the project, with the fonts of the book's own design ([A CNXML book as the source](cnx-input.md#typefaces)).

### Link colors

The blue (`#005AC8`) was chosen so that readers can tell a link from the text around it by its color. Its contrast is 3.3:1 with the black text, above the 3:1 in WCAG's technique [G183](https://www.w3.org/WAI/WCAG22/Techniques/general/G183), and 6.4:1 with the white page, above the 4.5:1 that WCAG 1.4.3 requires. If you choose another color that doesn't meet both, set `underline-links: true`.

## The PDF's fonts

The default fonts are IBM Plex Serif for text and headings, IBM Plex Mono for code, and IBM Plex Math for formulas. They were chosen for readers with low vision: the lowercase letters are large for their type size, and the thin parts of letters are thicker than in LaTeX's own font.

### Choose other fonts

Name a font in your copy of `pdf-layout.yaml`:

```yaml
mainfont: TeX Gyre Pagella
mathfont: TeX Gyre Pagella Math
```

- **`mainfont`** is for text and headings, **`sansfont`** for sans-serif text, **`monofont`** for code, and **`mathfont`** for formulas.
- **If you change only `mainfont`**, formulas are in Latin Modern Math, because IBM Plex Math is designed to match IBM Plex Serif.
- **TextbookImprover adjusts the size** of the other fonts to match the main one, unless you set a `Scale` in the font's options.
- **If a font doesn't have a character**, such as an arrow or a Greek letter, TextbookImprover takes it from another font.

### If a font is missing

| What's missing | What happens |
|---|---|
| IBM Plex | The PDF uses Latin Modern, and the run prints a warning with the name of the package to install. |
| A font that you chose for text or code | The build stops and prints the font's name. |
| A font that you chose for formulas, or one that isn't made for formulas | The PDF uses Latin Modern Math, and the run prints a warning. |

To install IBM Plex, use `tlmgr install plex` with TinyTeX or TeX Live, or `sudo apt install texlive-fonts-extra` with the TeX packages from Debian or Ubuntu ([Installation](installation.md#what-each-is-for)).

To use Latin Modern without the warning:

```yaml
mainfont: Latin Modern Roman
sansfont: Latin Modern Sans
monofont: Latin Modern Mono
mathfont: Latin Modern Math
```

### Font files

To use a font that isn't installed, keep its files in the part's folder, such as `src/book/fonts/`, and give the path in the font's options. Naming the files also makes sure that you get the right weight: if only some weights of a family are installed, LaTeX can use the wrong one without a warning.

```yaml
mainfont: NotoSans
mainfontoptions:
  - Path=fonts/
  - Extension=.ttf
  - UprightFont=*-Regular
  - BoldFont=*-Bold
  - ItalicFont=*-Italic
  - BoldItalicFont=*-BoldItalic
```

**Variable fonts** are single files that hold every weight. If one contains PostScript outlines (often an `.otf` file, such as `SourceSerif4Variable-Roman.otf`), LaTeX may draw its letters at the wrong weight, and the run prints a warning. Use the `.ttf` version, or separate files for each weight.

### Long lines of code

A line holds 65 characters of code at 12 points. If a block of code has a longer line, TextbookImprover reduces the size of the block, to as little as three quarters, and then wraps any line that still doesn't fit. To wrap lines without reducing the size, set [`code_wrap: 1`](conversion-settings.md).

## A PDF that meets WCAG 1.4.8 (AAA)

[WCAG 1.4.8, Visual Presentation](https://www.w3.org/WAI/WCAG22/Understanding/visual-presentation.html), is at level AAA, the strictest level. The default page doesn't meet it: its lines average about 81 characters, and the criterion allows 80, and its paragraphs are too close together.

For a page that is designed to meet it, copy `bin/pdf-layout-wcag-aaa.yaml` instead of `bin/pdf-layout.yaml`, and name the copy in `conversion.yaml` in the same way. It makes a book about 10 percent longer. It differs from the default page in these ways:

| The criterion asks for | The default page | This page |
|---|---|---|
| Lines of 80 characters or fewer | About 81, on average | About 77 (12.5-point type) |
| Lines at least 1.5 times as far apart as single spacing | Yes | Yes, in footnotes and captions too |
| Paragraphs 1.5 times as far apart as lines | No | Yes |
| Text that isn't aligned on both sides | Yes | Yes |
| Colors that the reader can choose, and text that can be enlarged to twice its size | The reader's PDF viewer provides these | The same |

It also has darker, underlined links, to meet WCAG 1.4.6 for links.

- **The build checks the length of lines.** If they average more than 80 characters, it prints a warning with the type size that would fix it. This happens with narrower fonts: Latin Modern needs 13.5 points.
- **Wide tables have less room** in larger type. If tables run into the margin, you can keep 12-point type and widen the side margins to 1.1 inches instead.
- **OpenStax books** already have a page file that names their fonts. Make the same changes in that file.

**"Single spacing" can be measured in two ways.** This page follows W3C's technique [C21](https://www.w3.org/WAI/WCAG22/Techniques/css/C21), which measures from the type's size. W3C's explanation of the criterion measures from the font's normal line spacing, which is larger. To meet that reading too, set `linestretch: 1.5`, `paragraph-space: 1.2em`, and `note-spacing: 1.5`. The book will be much longer.

## Page settings allowed for a book that you don't trust

LaTeX can run commands, so TextbookImprover limits what a book's own LaTeX can do unless you trust the book ([How far a book's LaTeX is trusted](layout.md#how-far-a-books-latex-is-trusted)). A book from a project archive is built at the level `--trust-latex onlysafe` unless you choose otherwise. At that level, a `pdf.metadata` file can contain only the settings in this table. If it contains anything else, TextbookImprover doesn't build the PDF, and prints the settings that it refused.

| Setting | Allowed values |
|---|---|
| `fontsize` | 8 to 20 points, such as `13.5pt` |
| `papersize` | `letter`, `a4`, `a5`, `b5`, `legal`, or `executive` |
| `linestretch`, `note-spacing` | A number from 1 to 3 |
| `geometry` | An empty list, or a list of these, each with a length of 3 inches at most: `left`, `right`, `top`, `bottom`, `inner`, `outer`, `margin`, `hmargin`, `vmargin`, `footskip`, `headsep`, `headheight`, `bindingoffset`, `marginparwidth`, `marginparsep` |
| `paragraph-space` | A length of 3 inches at most, such as `1em` |
| `ragged-right`, `wcag-aaa`, `colorlinks`, `underline-links` | `true` or `false` |
| `linkcolor`, `urlcolor`, `citecolor`, `filecolor`, `toccolor` | The name of a color |
| `mainfont`, `sansfont`, `monofont`, `mathfont` | The name of a font that is installed |
| `mainfontoptions`, and the same for the other fonts | `Extension=.otf` or `.ttf`, and `UprightFont`, `BoldFont`, `ItalicFont`, and `BoldItalicFont` with their usual endings, for the fonts that `unpack-cnx.py` uses. `Path` is never allowed. |

Lengths use `pt`, `mm`, `cm`, `in`, `bp`, or `pc`. The two page files that come with TextbookImprover, and the ones that `unpack-cnx.py` writes, contain only these settings. A file with a `title` or `header-includes` needs `--trust-latex yes`.

At the level `onlymath`, TextbookImprover refuses the whole file. At every level below `yes`, it refuses a template of the book's own (`pdf.template`).

## A book's own template and stylesheet

Name your own files in `conversion.yaml`, under the target that uses them:

```yaml
targets:
  html:
    format: html
    html:
      template: templates/page.html
      css: templates/page.css
  word:
    format: docx
    docx:
      reference_doc: templates/reference.docx
  epub:
    format: epub3
    epub:
      css: templates/epub.css
  pdf:
    format: pdf
    pdf:
      template: templates/book.latex
```

- **A stylesheet** (`css`) adds to TextbookImprover's own.
- **A template** replaces Pandoc's. The PDF's template is also used for a `latex` target.
- **A reference document** is a Word file whose styles Pandoc uses for the Word files that it makes. For slides, use `slides.reference_doc`.

**Where to keep them:** in the project's root folder, or in a folder of your own there, such as `templates/`. Give each path from the root folder. Don't keep a template or reference document in `src/book/`, because TextbookImprover would treat it as a page of the book. The run stops for that, for a full path, for a path that leads outside the project, and for a file that doesn't exist.

### Make your own

Start from Pandoc's own files:

```bash
pandoc -D html5 > templates/page.html
pandoc -D latex > templates/book.latex
pandoc -o templates/reference.docx --print-default-data-file reference.docx
```

- **Keep the variables** in a template, such as `$body$`. TextbookImprover uses them to add its stylesheet, the header and footer, the menu, the fonts, and the PDF's accessibility tags. The run prints a warning if a LaTeX template doesn't have the line `$fonts.latex()$`.
- **For most changes to a PDF**, the [page's settings](#the-pdfs-page) are simpler than a template.
- **In Word**, change the styles in the reference document, not its text.

### Files in Pandoc's own folders aren't used

Pandoc normally also reads templates and other files from a folder in your home directory (`~/.local/share/pandoc` or `~/.pandoc`). TextbookImprover doesn't, because the book would then look different on another computer. If a file there would have been used, the run prints a message with the setting to use instead.

### Reference documents that stop the run

TextbookImprover checks a reference document before it gives it to Pandoc. It stops if the file is damaged, unpacks to more than 256 MB (`--max-document-size` changes that), or contains XML that Word and PowerPoint don't write. If the message is about an SVG picture, save the drawing again as a plain SVG or a PNG.

## Headings that skip a level

People who use a screen reader often move through a page by its headings. If a level 2 heading is followed by a level 4 heading, it can seem that something is missing. Some websites skip levels only to get a smaller heading.

TextbookImprover corrects this. It raises each heading that skips a level, together with the headings under it, to one level below the heading above it. The run prints how many headings it changed. It never lowers a heading.

To keep the headings as they are in the source:

```yaml
defaults:
  heading_levels: source
```

The [output check](checking.md) then lists each heading that skips a level. The default value is `outline`.

The corrected headings are in every output except a `source` target's copy of a Word file. In slide decks, headings keep their levels. If [`pages.split_level`](splitting.md) cuts files into pages, it uses the corrected levels.

## Caption labels

TextbookImprover recognizes a caption by its first word, such as "Table 2.1". If your book uses other words, list them:

```yaml
defaults:
  captions:
    table_prefixes: [Table, Figure, Exhibit]
    figure_prefixes: [Figure]
```

The same word can be in both lists, for example if the book calls its tables "Figure 1.1". TextbookImprover decides which one it is from what it contains.

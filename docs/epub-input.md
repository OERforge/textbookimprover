# An EPUB as the source

When the cleanest copy of a book is its publisher's EPUB, unpack it and convert what comes out. To keep the EPUB as the publisher made it and write only what a reader needs into it, see [below](#the-publishers-epub-remediated).

```bash
python3 $T/bin/unpack-epub.py book.epub -o ~/books/infosys --part book
cd ~/books/infosys
python3 $T/bin/convert.py
```

`unpack-epub.py` reads the EPUB and never writes to it, and stops, writing nothing, at one of more than 200,000 files or 16 GB, or with a member that expands more than 1,000 times, the limits a [project archive](archives.md) is held to. It stops in the same way at a file that isn't an EPUB it can read, saying why: it isn't a zip, its package document isn't there or isn't XML, or none of its pages can be read. So it does at a book whose pages a store's DRM has encrypted, since only an app with the book's key can read them. `-o` is a project's folder, and the part written is `book` unless `--part` names another: the sources go to `src/book/`, the EPUB is copied to `upstream/` and named in `project.yaml` as the book's `from`, and the report goes to `output/reports/book/` ([A project's folders](layout.md#unpacking-a-part-from-upstream)). The part's folder, `src/book/`, holds:

- **One `.html` per content document**, named for the file it was and made safe for a link. The text is the publisher's, byte for byte, except that it's in UTF-8 whatever it was in, and that its references point at where things now are: a link to another file of the book is a link to that page, fragment kept; an image is at the path it had beside the package document. The navigation document isn't a page. Where a reader comes to it all the same, in the reading order or by a page's link, `contents` has a [`generate: toc`](contents.md#pages-that-textbookimprover-writes) entry where it was, and the link leads to that: the run writes the book's contents there as they now are.
- **The book's other files**, images and stylesheets, where they sat beside the package document, and in `outside/` what the EPUB keeps outside that document's folder, by its path from the EPUB's top (`outside/fonts/serif.otf`).
- **`project.yaml`**, with what the package said about the book (title, language, publisher, description, the people who made it, an identifier made into an XML name, its ISBN as the EPUB's (`isbn.epub`) and its DOI, which an EPUB made from it carries too, and the license, by its SPDX identifier, where its rights name a Creative Commons deed's address) and, as `contents`, what its navigation said about the order. Each `dc:creator` and `dc:contributor` goes where its [MARC relator](https://www.loc.gov/marc/relators/relaterm.html) role puts it, as an EPUB 3 package's `role` refinement or an EPUB 2 package's `opf:role` gives it: `aut` in `authors`, `adp` in `adapters`, `edt` in `editors`, `fnd` in `funding`, and any other role in `contributors`, with that role. A creator with no role is an author and a contributor with none a contributor (`ctb`), as EPUB has it; a role that isn't a relator is taken as none and reported, as is a name holding a control character, which is left out. Names are kept whole, since a program can't split one into its parts safely, so the package's `file-as` isn't read: give `given` and `family` yourself where a catalog should file the person. A navigation entry with entries beneath it is a group, opened by its own page when it has one. There's no group around the whole book, which would push every page a level down in the cartridge and the EPUB's table of contents. The file is yours to edit.
- **`page-list.csv`**, where the navigation lists the printed book's pages at places the pages don't mark: each page's file, the place's id in it, blank for the file as a whole, and the printed page's number ([The printed book's pages](epub.md#the-printed-books-pages)).
- **`unpack-report.csv`**, for what the unpacking noticed and didn't decide.

| Check | What it means |
| --- | --- |
| `printed-pages`, `printed-pages-elsewhere` | The navigation lists printed pages at places the pages don't mark, which are in `page-list.csv`; or at no page of the book, or by an address of a kind no run follows (an EPUB CFI), which are left out. |
| `not-in-navigation` | A file in the spine that no navigation entry names, or none but by a place inside it: a title page, a page between two parts, a book in one file, or a piece of a chapter cut into several files. It's in `contents` where the spine has it, after the page before it and with no title. Where that page is the last of a group, it's in the group if its name goes on from that page's (`ch02`, `ch02b`; `book_split_003`, `book_split_004`) and after the group if not. |
| `cut-from-the-page-before` | The rest of a chapter that Calibre cut into several files, as it does where one is over 260 kB or its styles start a new page: its contents names the first piece alone. `contents` has [`continues: true`](contents.md#chapters-in-several-files-and-decks) on it, so the chapter is one page in everything that's built. A piece that begins with a heading as high as the first one's, or has an `h1`, is a page of its own. |
| `contents-page` | The publisher's navigation document, which the book shows in its reading order or a page links to, and whose place a `generate: toc` entry has in `contents`, by its own heading. |
| `contents-too-deep` | Navigation entries nested more than 16 levels deep. Each is placed at the 16th level of `contents`, after the entry above it. |
| `looks-like-contents` | A page that links to most of the book, which is usually the book's own table of contents. `generate: toc` in `contents` writes one from the book as it now is; the entry carries a comment saying so. |
| `image-is-not-an-image` | A file the pages show as an image whose bytes aren't one. One exporter packaged a web server's `403 Forbidden` page under each of 120 image names and declared them `text/html`; the pictures aren't in that EPUB at all and have to come from the book's site. Converting such a book stops early, where the run checks that every image a page shows is on disk and is an image (the media gate), and `media-unresolved.csv` names each one as an HTML page where an image should be. |
| `entries-inside-pages` | Navigation entries that point inside a page already named, or to a place past the page's heading or its first line or two, which isn't the page's title. A book that arrives as one long file has nothing else. Set `pages.split_level` and the page is cut at its headings. |
| `not-linear` | The spine marks the file as outside the reading order. |
| `missing-from-archive`, `unreadable-in-archive` | The manifest names a file the archive doesn't have, or has and can't be read: damaged, encrypted, or packed in a way Python can't unpack, which the row says. The rest is unpacked. Where the file is one of the book's pages, a warning names it too, and it's in neither `contents` nor any link's page. |
| `encoding-changed` | A page in another encoding than UTF-8: UTF-16, or the one its XML declaration or a `<meta>` names. It's read in that one and written in UTF-8, which it says it's in now. |
| `encoding-not-known`, `not-utf-8` | A page that names an encoding no browser reads, or that isn't in UTF-8 and names nothing else. It's read as UTF-8, with a mark (`�`) where a character couldn't be. |
| `cover` | The picture the package names as the book's cover, and what to write in `conversion.yaml` for an EPUB or a PDF built again to open with it (`cover.image`, which takes a JPEG or a PNG). |
| `cover-page` | A page that shows the cover and nothing else. Take it out of `contents` where `cover.image` is set, or the cover is there twice. |
| `navigation-unread` | The navigation document, or the `.ncx`, isn't in the archive or can't be read, and why. The pages it doesn't give are in the spine's order. |
| `more-than-one-isbn`, `more-than-one-doi` | The package gives several, which the row lists: the first, or the one that's its own identifier, is in `project.yaml`. A publisher may list the printed book's too, so see that it's the EPUB's. |
| `not-what-it-says` | An identifier the package calls an ISBN or a DOI that isn't one: its form, or its check digit, is wrong. It isn't in `project.yaml`, where it would stop the run. |
| `outside-package` | A file the manifest names outside the package document's folder (`../fonts/serif.otf`, or `/fonts/serif.otf`, beside a package in `OEBPS/`). It's written in `outside/`, or `outside-2/` in a book with a folder of that name, and the pages that name it do so there. |
| `unsafe-path` | A file whose name would land it outside the part's folder, as Windows reads it (`..\serif.otf`). It isn't written. |
| `name-too-long` | A file whose name, or whose path, is longer than a file system takes (255 bytes, and 1,024 characters). It isn't written. A page's name is cut to fit instead. |
| `settings-name` | The manifest names a file under a name beginning with a dot (`.git/config`, `.envrc`), a `HEAD` with `objects` and `refs` beside it, which Git takes for a repository, or a file a coding assistant takes for its instructions (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`): a name a program run in the part's folder may take for its own settings ([Unpacking a part from upstream](layout.md#unpacking-a-part-from-upstream)). It isn't written; the files beside it are. |

## The publisher's EPUB, remediated

Converting an EPUB rebuilds the book: it comes out in TextbookImprover's markup, and the publisher's styles, fonts, and narration are left behind. Where the publisher's EPUB is worth keeping, a target with `format: source` gives it back instead, under its own name, with what you've decided written into it:

```yaml
targets:
  remediated:
    format: source
```

Each page goes back where it came from, its references as the publisher wrote them, with your [sidecars'](sidecars.md) decisions in it as in [any HTML page's copy](formats.md#source): a picture's alternative text, a table's header cells and caption, a link's text, a page's language. A page nobody decided anything about is the publisher's byte for byte, and so is every other file but the package document and the pictures' own metadata, which [`strip_metadata`](project-settings.md) takes out of every output (`report` leaves it, and so does `remediate-epub.py --keep-metadata`). A picture you've replaced in `src/book/` is replaced in the EPUB, and one you've added, that a page names, is added. A picture a page shows that the EPUB hasn't got is still missing from the copy: the run says so and goes on, in a project whose targets are all `source`, where it would stop for any other.

Besides what you decide, it writes what the book says already, in the place where a reading system or a checker looks for it:

- **Each page's language**, on its `<html>`, where the page says none: the book's, as the package gives it. An EPUB 2's page gets `xml:lang` alone, since its HTML has no `lang`.
- **A title** for a page that has none, or only its file's name: the navigation's title for it, or else its first heading.
- **The cover's name**, the book's title, where its picture has none.
- **Accessibility metadata** in the package document, for each property the publisher doesn't give: what the book is read with (`accessMode`, `accessModeSufficient`), its features (a table of contents, headings in order, MathML, page breaks, narration, captions, and alternative text), its hazards, `none` only where nothing in it moves or makes a sound and `unknown` otherwise, and a summary that says a program counted them. As in a book rebuilt, what's added claims neither alternative text nor that the text alone is sufficient while `image-alt-missing.csv` lists a picture with none, or with text that may not describe it ([Alternative text in doubt](epub.md#what-the-package-document-claims)), nor while the EPUB has a page that isn't well-formed XML, whose pictures aren't counted. The summary gives each count. It never says the book conforms to a standard. What the publisher says stays, with a feature it doesn't list added, but for `alternativeText` where a picture has no alternative text at all, and, in an EPUB 3, the date the package was last changed (`dcterms:modified`), which is the copy's own. Nothing in `project.yaml` is written there: a title or an author you change is for the book rebuilt.

A page that couldn't be written back, one whose letters can't be read or that would stop being XML, stays as it was, with a warning. So does the package document where it isn't in UTF-8. The report `epub-copy.csv` has a row for everything changed in the copy, added to it, or left: each page, each statement in the package document, that date among them, and each file that metadata, or what can run in a reader, was taken out of. The publisher's own signature of the files (`META-INF/signatures.xml`), if there's one, is left out once any of them changes, since it's no longer of these. With `--active-content strip`, a script and anything else that can run in a reader is taken out of the pages, one the archive holds that its manifest doesn't name among them, and out of every other file in it that's markup or a PDF. Each is read as what the manifest calls it, whatever its name: a drawing listed as an SVG under the name `figure.xml` is a drawing. One the manifest doesn't list is read by its name or, under a name that doesn't say, by its first bytes. A page is read as an EPUB's reader reads it, as XML, in which a `<title>` or a `<style>` can hold markup that a browser takes for text. A script's own file (`.js`) stays, loaded by nothing once the pages have no script, and nothing is looked for inside a picture, a font, or a sound. `--active-content refuse` stops for the same things: at the part's files for those the manifest lists, and at the copy for the rest, which no part holds.

An EPUB 2 works as well, except that its metadata takes another form and its pages get no ARIA attributes. In the 18 IDPF samples tried (2026-12-29), and one EPUB that Calibre made, epubcheck 5.4 found nothing in any copy that it hadn't found in the original.

### In one step

`remediate-epub.py` unpacks the EPUB into a project of its own and gives back the copy, or, with `--form rebuilt`, the book rebuilt, its cover the publisher's:

```bash
python3 $T/bin/remediate-epub.py book.epub -o book-remediated.epub
```

The project is in `~/epub-projects` (`--projects` names another folder), named after the EPUB. What's left to decide is in its reports. Fill in its sidecars, and run the same command again: it goes on with the project the EPUB has, even when what you give it is the remediated copy. The [Calibre plug-in](calibre.md) does the same from Calibre's library, and asks you the questions in a window.

Publishers' books have faults that stop a run of your own, for you to mend, and here they're a stranger's. So the project's settings have [`media.fix_names`](conversion-settings.md) on, and a picture named as another kind than it is, or in another case than its file, is read as its file, and named in the copy as the publisher named it. A picture or a sound that's on a server is left there: the EPUB made names it as the one given does, and nothing fetches it.

An EPUB may be anyone's, so if you add a PDF to the project, it's built with the book's LaTeX held to harmless commands ([`--trust-latex onlysafe`](layout.md#how-far-a-books-latex-is-trusted)). Run `convert.py` on the project yourself to trust it further.

## A book that is one file

Two of the three EPUBs the unpacker was built against hold the whole book in one content document (a content document is one of the XHTML files an EPUB keeps its text in). `contents` then names one page, and that's right: set `pages.split_level` in `conversion.yaml` and the declared page stands for its pieces, grouped under it in reading order exactly as the guess would arrange them. (That holds for any declared page the split cuts, not only one from an EPUB; `contents` that already names the pieces is left as declared.) Links into the file from the book's other pages, its own contents page included, follow their targets to the pieces they moved to.

## Why not Pandoc's EPUB reader

Read from `Readers/EPUB.hs` at 3.11, and in [the Pandoc notes](../notes/PANDOC-NOTES.md): it concatenates the spine into one document, rewrites every id to `<file>_<id>` on some kinds of element and every internal link to match, so a link to a figure or a table dies; it drops each file's own title and language; and it doesn't read the navigation document. Unpacked, each page goes through Pandoc's HTML reader with its ids as the publisher wrote them.

The unpacker parses no content document. One of the three EPUBs isn't well-formed XML (an unclosed `<br>`, which epubcheck calls fatal and reading systems shrug at), so references are rewritten in the text, attribute by attribute.

## What came out, measured

| Book | Their EPUB, epubcheck | Ours from it |
| --- | --- | --- |
| *Information Systems for Business and Beyond* (Pressbooks, 168 files) | 8 errors | 168 pages; 5 errors, each the publisher's own: four malformed URLs and a footnote link to nothing |
| *Computer Systems Security* (Asciidoctor, one file) | 69 errors and a fatal | 16 pages at `split_level: 1`; no errors |

Neither conversion needed a sidecar to get that far. What the run reports is the list to work through next: tables with no header cells, images with no alt text, headings that skip a level.

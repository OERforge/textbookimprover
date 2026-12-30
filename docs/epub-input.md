# An EPUB as the source

When the cleanest copy of a book is its publisher's EPUB, unpack it and convert what comes out:

```bash
python3 $T/bin/unpack-epub.py book.epub -o ~/books/infosys --part book
cd ~/books/infosys
python3 $T/bin/convert.py
```

`unpack-epub.py` reads the EPUB and never writes to it, and stops, writing nothing, at one of more than 200,000 files or 16 GB, or with a member that expands more than 1,000 times, the limits a [project archive](archives.md) is held to. It stops in the same way at a file that isn't an EPUB it can read, saying why: it isn't a zip, its package document isn't there or isn't XML, or none of its pages can be read. So it does at a book whose pages a store's DRM has encrypted, since only an app with the book's key can read them. `-o` is a project's folder, and the part written is `book` unless `--part` names another: the sources go to `src/book/`, the EPUB is copied to `upstream/` and named in `project.yaml` as the book's `from`, and the report goes to `output/reports/book/` ([A project's folders](layout.md#unpacking-a-part-from-upstream)). The part's folder, `src/book/`, holds:

- **One `.html` per content document**, named for the file it was and made safe for a link. The text is the publisher's, byte for byte, except that it's in UTF-8 whatever it was in, and that its references point at where things now are: a link to another file of the book is a link to that page, fragment kept; an image is at the path it had beside the package document. The navigation document isn't a page.
- **The book's other files**, images and stylesheets, where they sat beside the package document, and in `outside/` what the EPUB keeps outside that document's folder, by its path from the EPUB's top (`outside/fonts/serif.otf`).
- **`project.yaml`**, with what the package said about the book (title, language, publisher, description, the people who made it, an identifier made into an XML name, and the license, by its SPDX identifier, where its rights name a Creative Commons deed's address) and, as `contents`, what its navigation said about the order. Each `dc:creator` and `dc:contributor` goes where its [MARC relator](https://www.loc.gov/marc/relators/relaterm.html) role puts it, as an EPUB 3 package's `role` refinement or an EPUB 2 package's `opf:role` gives it: `aut` in `authors`, `adp` in `adapters`, `edt` in `editors`, `fnd` in `funding`, and any other role in `contributors`, with that role. A creator with no role is an author and a contributor with none a contributor (`ctb`), as EPUB has it; a role that isn't a relator is taken as none and reported, as is a name holding a control character, which is left out. Names are kept whole, since a program can't split one into its parts safely, so the package's `file-as` isn't read: give `given` and `family` yourself where a catalog should file the person. A navigation entry with entries beneath it is a group, opened by its own page when it has one. There's no group around the whole book, which would push every page a level down in the cartridge and the EPUB's table of contents. The file is yours to edit.
- **`unpack-report.csv`**, for what the unpacking noticed and didn't decide.

| Check | What it means |
| --- | --- |
| `not-in-navigation` | A file in the spine that no navigation entry names, or none but by a place inside it: a title page, a page between two parts, a book in one file, or the rest of a chapter Calibre cut into several files. It's in `contents` where the spine has it, after the page before it and with no title. Where that page is the last of a group, it's in the group if its name goes on from that page's (`ch02`, `ch02b`; `book_split_003`, `book_split_004`) and after the group if not. |
| `contents-too-deep` | Navigation entries nested more than 16 levels deep. Each is placed at the 16th level of `contents`, after the entry above it. |
| `looks-like-contents` | A page that links to most of the book, which is usually the book's own table of contents. `generate: toc` in `contents` writes one from the book as it now is; the entry carries a comment saying so. |
| `image-is-not-an-image` | A file the pages show as an image whose bytes aren't one. One exporter packaged a web server's `403 Forbidden` page under each of 120 image names and declared them `text/html`; the pictures aren't in that EPUB at all and have to come from the book's site. Converting such a book stops early, where the run checks that every image a page shows is on disk and is an image (the media gate), and `media-unresolved.csv` names each one as an HTML page where an image should be. |
| `entries-inside-pages` | Navigation entries that point inside a page already named, or to a place past the page's heading or its first line or two, which isn't the page's title. A book that arrives as one long file has nothing else. Set `pages.split_level` and the page is cut at its headings. |
| `not-linear` | The spine marks the file as outside the reading order. |
| `missing-from-archive`, `unreadable-in-archive` | The manifest names a file the archive doesn't have, or has and can't be read: damaged, encrypted, or packed in a way Python can't unpack, which the row says. The rest is unpacked. Where the file is one of the book's pages, a warning names it too, and it's in neither `contents` nor any link's page. |
| `encoding-changed` | A page in another encoding than UTF-8: UTF-16, or the one its XML declaration or a `<meta>` names. It's read in that one and written in UTF-8, which it says it's in now. |
| `encoding-not-known`, `not-utf-8` | A page that names an encoding no browser reads, or that isn't in UTF-8 and names nothing else. It's read as UTF-8, with a mark (`�`) where a character couldn't be. |
| `navigation-unread` | The navigation document, or the `.ncx`, isn't in the archive or can't be read, and why. The pages it doesn't give are in the spine's order. |
| `outside-package` | A file the manifest names outside the package document's folder (`../fonts/serif.otf`, or `/fonts/serif.otf`, beside a package in `OEBPS/`). It's written in `outside/`, or `outside-2/` in a book with a folder of that name, and the pages that name it do so there. |
| `unsafe-path` | A file whose name would land it outside the part's folder, as Windows reads it (`..\serif.otf`). It isn't written. |
| `name-too-long` | A file whose name, or whose path, is longer than a file system takes (255 bytes, and 1,024 characters). It isn't written. A page's name is cut to fit instead. |
| `settings-name` | The manifest names a file under a name beginning with a dot (`.git/config`, `.envrc`), a `HEAD` with `objects` and `refs` beside it, which Git takes for a repository, or a file a coding assistant takes for its instructions (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`): a name a program run in the part's folder may take for its own settings ([Unpacking a part from upstream](layout.md#unpacking-a-part-from-upstream)). It isn't written; the files beside it are. |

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

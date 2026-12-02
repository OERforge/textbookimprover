# A project's folders

A project is one folder: the settings at its top, what you write in `src/` and `sidecars/`, and everything a run writes in `output/`. This page says what goes where, what a run does to each folder, and how to bring a book kept the way earlier versions kept it into it.

```
my-book/
  project.yaml            the book's name, title, contents, and parts
  conversion.yaml         targets and conversion settings (optional)
  packaging.yaml          packages (optional)
  cover.png  book.css     files a setting names
  src/
    book/                 a part's sources: Word, Markdown, HTML, LaTeX, pictures
      _pt/                pages finished by hand, copied through as they are
    slides/               another part, if the project has one
  sidecars/
    book/                 the part's sidecars, under their standard names
  upstream/               a publisher's file or folder a part is unpacked from
    slides/               a part's decks swapped for their PowerPoint files
  originals/              what a tool changed in the sources, as it was
  output/                 everything a run writes; safe to delete
    html/  epub/  pdf/    one folder for each target
    packages/cartridge/   one folder for each package
    reports/book/         the part's reports, drafts, and samples
    work/                 a run's own files
```

## What you keep

**The settings** are at the top: [`project.yaml`](project-settings.md), [`conversion.yaml`](conversion-settings.md), and [`packaging.yaml`](packaging-settings.md), each optional but the first, which names the book. [Configuration](configuration.md) says how they fit together.

**A file a setting names** (a cover, a stylesheet, a template, a reference document, `latex-conversion-macros.tex`, a `pdf.metadata` file) is at the top too, or in a folder of your own there, and the setting gives its path from the top. A run stops at a setting whose path is a full path, leads out of the project, begins with a dot, or leads into `output/`, `sidecars/`, `upstream/`, `originals/`, or another part's sources. A path into the sources of the part being built is allowed (`pdf.metadata: src/book/_preamble.md`). A header's or footer's text that isn't such a file is text.

**A part's sources** are in `src/<part>/`, with the pictures and other files they name, at the paths the sources give. Nothing else belongs in `src/`: a file at its top, beside the parts' folders, stops a run, since a folder with one isn't a project. A page finished by hand goes in the part's `_pt/` ([HTML sources](html.md)).

**A part's sidecars** are in `sidecars/<part>/`, each under its standard name (`image-alt.csv`, `table-headers.csv`, and the rest: [Sidecars and reports](sidecars.md)). The `sidecars:` and `reports:` settings name nothing here, and a run stops at either.

**`upstream/`** holds a file or folder as a publisher sent it: a cartridge, an EPUB, a WARC, a CNXML repository. A part whose `from` names one is unpacked from it ([Unpacking](#unpacking-a-part-from-upstream)). `upstream/<part>/` holds a part's decks in ODP or `.ppt` once `util/swap-in-pptx.py` has made each one's PowerPoint file the deck, with a record of each ([Decks in other formats](slides.md#editing-such-a-deck-in-powerpoint)); a run doesn't read it.

**`ti-archive.yaml`**, at the top where there is one, is the project's manifest: what the book is made of, under the identifier and version it's released as ([below](#the-manifest)). It isn't a setting, and a run reads it and never writes it.

**`originals/<part>/`** keeps what a tool changed in a part's sources, as it was, with a record of each change: `util/import-files.py`'s pages and pictures ([below](#bringing-files-into-a-part)), in `import-record.csv`, and the files `convert.py --strip-sources` stripped and the marks of a download it moved ([What a picture's file says about its people](configuration.md#what-a-pictures-file-says-about-its-people)), in `strip-record.csv`. A run doesn't read it.

## Parts

A part is a book, a set of decks, or another collection with sources of its own. A project with one folder under `src/` has one part, a book or slides as `project.kind` or its files say, and needs to say nothing more. A project with more than one names them in `project.yaml`, and a run stops, with the lines to add, when it doesn't:

```yaml
project:
  parts:
    book:
      kind: book
    slides:
      kind: slides
```

Each target is made from one part: the one its `part:` names in `conversion.yaml`, or the part called `book`. A run builds every part that has a target, one after another, and `--part NAME` builds one.

`project.contents` and `project.numbering` are the book's. A part may give its own `identifier`, `title`, `contents`, and `numbering` in its block, which a run of that part uses in the project's place: a student's and an instructor's version kept as two book parts are then two courses to an LMS. A second book part with no identifier of its own gets a warning. A second book part with no `contents` of its own takes the project's, which suits an instructor's copy of the student's pages; where its pages have other names, the project's `contents` name none of them, and the run of that part stops, naming `project.parts.<part>.contents` as the place to give its own, or `contents: []` for the order a book with none is given.

## What a run writes

Everything a run writes is under `output/`, and nothing there is yours to edit: delete the folder and the next run makes it again. (What you decided is in `sidecars/`, never there.)

- **`output/<target>/`**: a target's files, in a folder of the target's name.
- **`output/packages/<package>/`**: a package's files, `cartridge` when `packaging.yaml` names none.
- **`output/reports/<part>/`**: the part's reports (`*-missing.csv`, `output-check.csv`), a sidecar's draft (`*-new.csv`), and the samples.
- **`output/work/`**: the run's own: each page as Pandoc read it, a target's filtered pages, temporary files, a build in progress, the lock.
- **`output/ti-build.yaml`**: the build record, below.

**A sample or a draft is moved, not renamed.** A message that writes one gives the path to move it to: `project-sample.yaml` to `project.yaml` at the top, `table-headers-sample.csv` to `sidecars/<part>/table-headers.csv`. Left in `output/reports/`, it's read by nothing.

**A target is built beside its folder and swapped in whole.** A run builds each target under `output/work/`, and puts the finished folder in the earlier one's place when that target's build is done. So a build that fails, or a run you stop, leaves each target's folder either as it was or new, never half-written. A target built before the one that failed has its new folder. The next run clears what a stopped one left, and says so if it had to put a folder back.

**A target is built again only when what it's built from has changed.** A run records each target's stamp when it's built: a digest of five things, by their content and not by when a file was saved.

- **Its settings,** as they resolve for it, but for the sections of another format's (`html.*` for an EPUB). So a change to one target's settings rebuilds that target, `html.css` rebuilds the pages and a deck's page and not the EPUB or the PDF, a default every target reads rebuilds them all, and a comment rebuilds nothing. `SOURCE_DATE_EPOCH` counts when you set it, and so do `OER_PDF_VIA` and `OER_MEASURES` for a PDF and `REVEALJS_DIR` for a presentation, when they're set. Without it, a run gives every program it starts one moment of its own, its start, as `SOURCE_DATE_EPOCH`, so the EPUB, the Word files, the PDF, and the zips a run writes are dated alike; that moment isn't counted, or every run would build every target again. Under your `SOURCE_DATE_EPOCH` alone, the `latex` target's master names the PDF's ID, as Pandoc's template does, in conditionals that keep Pandoc's LaTeX reader from reading the master back.
- **Its part's sources:** every file under `src/<part>/` but backups (`name~`, `#name#`), Windows' own files, and dot files, which aren't read ([What a part reads](#what-a-part-reads)), but a LaTeX book's `.latexmkrc` with `--latexmkrc`.
- **Its sidecars and the files its settings name:** `sidecars/<part>/`, and a stylesheet, template, reference document, header or footer, or `latex.macros` file. Nothing else at the top counts, so notes or a `.git/` there rebuild nothing, and neither does another part's sidecar.
- **The software:** TextbookImprover itself, Pandoc, and the programs and Python packages that write the target, by version; for a PDF, and every target of a LaTeX book, TeX Live as well.
- **The options that change it:** `--latexmkrc` for a LaTeX book's own PDF; a package's are below.

A run says which targets are up to date, and for each one it builds, what changed ("html: built, since its part's sources changed."). A part with a target to build is read for all its targets, so its reports cover every one, and only the targets that changed are built (a PowerPoint deck's copies are made whenever the part's other targets are, being made as the decks are read). A part whose targets are all up to date isn't read, so its reports aren't written again, but for the output check's when it's asked for with other options (`--wcag` after a run without): its targets' folders are checked as they are. The stamps are in `output/work/stamps/`, recorded once a part's run ends well, so a target whose build failed, and any the run built before it failed, are built again next time. A project copied or checked out elsewhere has the same stamps, and builds nothing.

**A package likewise.** Its stamp is its packaging settings, the stamp of the `html` target it's made from, and the packager's options that change it: `--zip`, `--include-all-html`, `--no-validate`, and `--toc`, by the file's outline (each entry's level and title) rather than its bytes. So a PDF built again with the same bookmarks doesn't make the cartridge again. `build-cartridge.py` run by hand builds the package whatever its stamp, and deletes the stamp, so the next run builds it too.

**`--rebuild`** builds every target and package whatever its stamp, each beside its folder as always, and keeps what's cached under `output/work/` (the pages Pandoc read, rendered drawings). It's for what a stamp can't see: a font installed, or a program the stamp doesn't ask, updated.

**`--clean`** empties `output/` first, its caches too, and then builds everything. It empties only an `output/` a run made, and never through a link: a link in `output/` is deleted, not what it leads to, and a run refuses an `output/` that is a link or holds files without the mark, as it always does.

**The build record, `output/ti-build.yaml`, says how the run made what's there.** A run writes it when it ends, whether it built anything or not, and the next run writes it again; a check-only run (`--check-only`, `--src-status`) leaves it alone. It's for explaining a difference when a book built again doesn't come out the same, and for building it again as it was: the run's moment and where it came from (your `SOURCE_DATE_EPOCH` or the run's start), its exit status and command line; the project's identifier, version, and title; its inputs' digest, as the manifest gives it ([below](#the-manifest)), with the files parts' too where the project has a manifest, what the comparison with it found, and whether the build is a draft (`--draft`); TextbookImprover's version, its commit where it's a checkout and whether that had changes, and its files' digest; Python's version and its packages', and whether html5lib or lxml read the saved web pages; the versions of the programs a target is built with, LaTeX's helpers (`bibtex`, `epstopdf`, `kpsewhich`, `pdfseparate`) among them; whether Pandoc's data folders hold anything (a run reads neither); the platform, and whether it's WSL; the variables that stand for a setting; for each part, which targets it built and which were up to date, the sandbox it ran in, its limits, and the folders `--allow-read` and `--sandbox-read` let it see; each program a limit may have stopped (Pandoc out of the memory `--max-memory` gives it, or Pandoc or LaTeX ended by a signal, as `--max-time` ends one), with its exit status; what `--no-active-content` stopped the run for, or `--strip-active-content` took out, part by part ([What the run says, and keeps](#what-the-run-says-and-keeps-of-what-it-took-out)); every target's and package's stamp; and the SHA-256 of every file under `output/` but `output/work/`. Every value is quoted, so a version is never read as a number. A path inside the project is written from its folder, but the folders `--allow-read` and `--sandbox-read` name are written as you gave them, as the stamps write them, so the record is for your own machine; an archive packed after the build holds a copy made to travel instead ([The build record in an archive](archives.md#the-build-record-in-an-archive)). For each PDF that LaTeX builds (the PDF target, and a LaTeX book's own PDF), it names the LaTeX release; the TeX Live packages holding the files LaTeX read, with their revisions, from TeX Live's own package database (where there's none, as with Debian's and Ubuntu's TeX packages, the files instead), and the files in TeX's tree no package holds, such as luaotfload's cache; each face the PDF embeds, with its package or its file and SHA-256; and every other file LaTeX read outside TeX's tree and the project, by its full path and SHA-256: the system's fonts, fontconfig's settings, a file under `--allow-read`. A PDF up to date keeps what was said of the build that made it. For each package, it says how the pages `contents` doesn't name were placed: with `--include-all-html`, how many joined a chapter, made new chapters, or went under the unsorted group; with `--toc`, the outline's file by its path and SHA-256, how many pages it ordered, how many it doesn't mention, and how many of its entries matched no page; and without either, how many were left out. A package up to date keeps what its build said. And it names the checkers the output check ran, which change the reports and not the outputs: epubcheck's, the Nu HTML checker's, and veraPDF's versions, by what each says, or that one wasn't found, or that `--quick` left them out; with `--wcag`, axe-core's and Ace's too, and whether `VERAPDF_WCAG` named veraPDF's WCAG modules. Last, a `software digest`: the SHA-256 of TextbookImprover's version and files, Python and its packages, the programs' versions, Pandoc's data folders, and each PDF's LaTeX release, packages, and faces, with no moment, path, or output in it. Two runs with the same inputs, moment, command line, and software digest should give the same outputs; when they don't, TextbookImprover has a bug or the record misses something. It doesn't yet name a deck's PDF's or a drawing's LaTeX, or a PDF Pandoc builds itself (`OER_PDF_VIA=pandoc`).

**One run at a time.** A run holds a lock while it goes, and a second run started in the same project stops. `build-epub.py`, `build-pdf.py`, and `build-cartridge.py` run by hand hold the same lock, so none of them writes while a run goes, and each makes the run's checks of the folder first. (There's no lock on Windows itself.)

**An `output/` a run didn't make is left alone.** A run marks the `output/` it makes (`output/.textbookimprover`), and stops at one that holds files and has no mark, since it would otherwise delete folders there.

## What a part reads

A part reads its own sources, in `src/<part>/`, and what a run extracted or rendered for it, and nothing else: not another part, not `sidecars/` or the top by a page's path, not `output/` or `originals/`, not a dot file or folder (a `.git/` among them), and nothing outside the project. A project is read on other people's machines too, and a page that named `../../.ssh/id_rsa` as a picture would otherwise carry that file into its EPUB.

- **A page naming a file outside its part stops the run,** naming each: a picture, a file a link names, and what raw HTML names in `src`, `href`, `srcset`, `data`, and `poster`, or a stylesheet's `url()`. A full path, a `file:` URL, `../` out of the part, a link that leads out, and a dot name are all outside. Every page is checked once Pandoc has read it, before any filter, builder, or writer opens what it names, a variant's and a page finished by hand too.
- **A link among a part's sources or sidecars that leads out of them stops the run** before anything is read, naming the link and what it says it leads to. A link inside the part's own folder is the book's own.
- **An AsciiDoc `include::` and a LaTeX book's `\input`, `\include`, picture, and bibliography database** are checked the same way before they're read; an `include::` of a name made from an attribute stops the run too, since it can't be checked before Pandoc reads it.
- **A LaTeX book's `.latexmkrc`** (or `latexmkrc`, in any of its folders) isn't read unless `--latexmkrc` is given, since latexmk runs it as Perl; give it only for a book of your own. latexmk reads no other rc file either: not a user's own or the system's.
- **A Word file's picture linked to a file outside it,** a relationship the file marks as external, isn't read, and is left out of the page, which the run says, naming each.
- **A file that isn't what its name says stops the run,** before any program opens it: a picture, a medium, or a source whose first bytes are another kind of file (a web page saved under a picture's name, a PDF or PostScript named `.png`, an archive, a program, or bytes no kind matches), whether a page names it or not, and a Word file's own picture as the run extracts it. The programs that open a file trust its name, and some act on what's inside. A picture of another kind of picture, a PNG named `.jpg`, is a naming slip instead (below). A deck is left to its own reading, which names one that isn't a deck of its kind, saying what it is, and converts the rest.
- **A name that doesn't name its file as every reader would stops the run,** once every source is read: a path with a backslash (`assets\figure.png`), which only Windows resolves; a name in another case than its file's (`assets/Figure.PNG` for `assets/figure.png`), which macOS and Windows find and Pandoc doesn't; and a picture of another kind under its name (a PNG named `.jpg`), which a page and an EPUB declare by its name. Each is named with the source and the path. Changing the source is the fix, which `util/import-files.py` makes ([below](#bringing-files-into-a-part)). Or `media.fix_names: true` under `defaults:` has the run read each as its file, with forward slashes, in its file's case, or copied into `output/work/parts/<part>/` under its own kind's extension, and name its copies so, warning of each; the source is left as it is. It's a book's setting, not a target's, since every target reads the same files.
- **A picture or a medium a page names by URL stops the run** (`https://`, `http://`, `ftp://`, or `//` alone), whether Markdown or raw HTML names it, since a Word, PDF, or PowerPoint target fetches it as it builds, from wherever it names, a server on your own network too, and a page keeps it for each reader's browser to fetch (an EPUB links to it). An `<iframe>`'s page and a style's `url()`, which no target fetches, aren't stopped. A link by URL is a link, and isn't stopped. `util/import-files.py --fetch` saves each into the part ([below](#bringing-files-into-a-part)); `--allow-remote-pictures`, on the command line alone, leaves them as they are for that run, warning, and a target built so is built again by a run without it.

No setting or option lets a page read outside its part; copy the file into `src/<part>/` and name it there. A file a setting names is read from the top, as [What you keep](#what-you-keep) says.

### Bringing files into a part

`util/import-files.py` makes the changes the stops above ask for in a part's Markdown, HTML, and AsciiDoc pages, where each page writes the name, code and comments passed over:

```bash
cd /path/to/project
python3 $T/util/import-files.py --dry-run                   # says what it would do
python3 $T/util/import-files.py --from ../shared --fetch    # --part slides for another part
```

- **A naming slip** is mended in the page: a backslash written as a slash, a name in its file's case, and a picture of another kind renamed to its own kind's extension, each page naming it so.
- **A file outside the part** (a full path, a `file:` URL, `../` out of `src/<part>/`, another part's) is copied into `src/<part>/imported/` when it's in a folder `--from` names, and the page names the copy. It must be a kind of file TextbookImprover knows by its name and is what its name says, and no dot name may lead to it below the folder, so `--from` never takes a key or a settings file; `--from` the root, or a folder that holds your home folder, is refused.
- **A picture named by URL** is fetched with `--fetch` into `src/<part>/remote/`, named by the start of its SHA-256 and its own kind's extension, and the page names the copy; a link by URL is left. A fetch is `http:` or `https:` alone, sends no cookie or password, follows up to five redirects, takes no more than 50 MB, waits no more than a minute for each answer, and must be a picture. An address that isn't on the public internet (this machine, its network, a link-local one) is refused, before it connects and again of the address it connected to; through a proxy, the proxy connects, so only the first check is made. A picture fetched over `http:`, at its own address or at a redirect's, is warned of, since anyone on the way could have answered for the server: its kind is checked, and what it shows can't be.
- **What changes is kept first** in `originals/<part>/`, by its path in the part: each page as it was and each picture renamed. Each change is a row of `originals/<part>/import-record.csv`: the page, the name as it was and as it is, what was done, where a copy came from, and its SHA-256. A sidecar row keyed by a name that changed is named, to be keyed by the new one.

What it can't bring in is named and left, and it exits 1. A LaTeX book's names and a Word file's pictures aren't read.

### A file downloaded on Windows

A file saved from a browser on Windows and copied into WSL brings Windows' mark of a download with it: a small file beside it, named after it with `:Zone.Identifier` added, that says which of Windows' security zones the file came from and, for one from the internet, the address it was downloaded from and the page that linked to it. A run never reads a mark as a file of the book's, and no output holds one. Each run lists the part's marked files, and its upstream file when that's marked, in `output/reports/<part>/downloaded-sources.csv`: the file, its zone, the address, and the page that linked to it, each address cut to its scheme, host, port, and path, since a query or a user name in it can carry a token or a name. A note says how many there are, and the report is taken away once none is left; `convert.py --strip-sources` moves the marks to `originals/<part>/`. A mark over 64 KB, or one that doesn't read as one, is listed with its zone `not read`.

### A file that can do more than be read

Each run lists what the part's files can do besides be read in `output/reports/<part>/active-content.csv`, a row for each kind of thing in each file: what it is, how many, an example, and, for a file Windows marks as downloaded, where it came from. A note says how many files there are. The check is TextbookImprover's own, made in the sandbox; it reads each file's structure and runs nothing in it. It isn't a virus scan and doesn't say a file is malicious: it names what a published book has no need of, so you can look at it before the book goes out.

- **A Word, PowerPoint, or Excel file:** macros, Excel 4 macro sheets, embedded objects and controls, a relationship to a file or an address outside it other than a plain link (a template fetched as it opens, a frame, a subdocument), a field that fetches or runs something (DDE, `INCLUDETEXT`, `INCLUDEPICTURE`, its instruction read whole where it's split across runs), and a PowerPoint action that starts a program, a macro, or an embedded object when a shape is clicked. A chart's own workbook, which Word and PowerPoint keep among a file's embedded objects, isn't listed.
- **An OpenDocument file:** macros, event listeners, embedded objects other than a chart, and applets, plug-ins, and frames.
- **A PDF:** an action on opening other than going to a page, actions on the document, a page, a field, or an annotation, JavaScript, attached files, whether in its list of attachments or attached to the document, a page, a tag, or another of its parts (but what LaTeX attaches, below), a form, and launch, submit, import, and remote actions (but a link to another PDF beside it or under it, `other.pdf`, which a book's handout may have and the strip keeps), rich media, movies, sounds, and 3D.
- **An HTML page or an SVG picture:** scripts, event handlers, `javascript:` and other script addresses, frames, objects, and applets, forms, a refresh to another page, an SVG animation that sets a link, an SVG's `foreignObject`, and an SVG that declares entities, which can hold markup no tag shows. So too any file a web server serves as markup a browser runs a script in: one named `.xht`, `.shtml`, `.shtm`, `.xml`, `.xsl`, or `.xslt`, a gzipped SVG (`.svgz`), and, under a name the check doesn't otherwise know (or none), one whose first bytes are a page's, an SVG's, or XML, as a browser takes a file sent with no type. A web archive (`.mht`, `.mhtml`, or MIME's multipart) and an HTML application (`.hta`), which the check can't read, are named as such.
- **An old binary Office file** (`.doc`, `.ppt`, `.xls`) is named as one the check can't read.

Nothing is taken out unless you ask: an output that copies such a file, a linked PDF or an SVG in an `html` target say, holds what it holds. A page's own markup isn't in the report, and an `html` target and an EPUB write it as Pandoc read it: a Markdown page's raw `<script>`, an element's event handler (`onclick`, from Markdown's raw HTML, a fenced division's attributes, or an HTML page's), and a link to a `javascript:` address. Nothing runs as a book is built; it runs in a reader's browser, with whatever the site that serves the page lets a page do. Two options are for a book from elsewhere:

- **`--no-active-content`** stops the run where the report lists any file, and where a page's markup, the header or footer setting, or the book's `html.template` holds a script, an event handler, a frame's own page (`srcdoc`), or a script's address, naming them. A page's markup is its HTML and every raw block or span Pandoc's HTML, slide-show, and EPUB writers write as they are (`html`, `html4`, `html5`, `s5`, `slidy`, `slideous`, `dzslides`, `revealjs`, `epub`, `epub3`, and the rest whose names begin `html` or `epub`), and its raw Office markup (`openxml`), which the Word and PowerPoint writers write as it is: one holding a field that fetches or runs, a DDE link, a part pulled in, an embedded object or control, or an action that starts a program stops the run too. It checks each target as well, once it's built and before it's put in place: an SVG or a PDF in its folder, or inside its EPUB, Word file, or PowerPoint file, and the Word and PowerPoint files themselves, as the report reads them, that hold what can run stop the run, as the list below has it for `--strip-active-content`, and the target isn't put in place. That's where a PDF the run makes is caught: a page's raw LaTeX can write a script or a launch action into it, and a link to a `run:` or `file:` address, which does nothing in a browser, LaTeX writes as an action that starts a program or opens another file. A front end that builds what people upload gives it.
- **`--strip-active-content`** takes what can run out of what the run writes, below, and builds the book without it. A page then isn't what its source would have made: a button that did something does nothing, a frame shows its fallback, a form sends nothing. So the run warns of each kind as it takes it out, and records what it did (below). It stops where the report lists a file it copies as it is: an Office file no page is read from, a deck, a picture other than an SVG, and any file in `_pt/`, which is copied untouched by design.

Either stops the run for an `html.css` that holds `</style`, which in a page's `<style>` would end it and begin markup of its own. Each is counted in a target's stamp, so a target built without it is built again with it. Neither makes a served book safe alone: a service that shows people's books gives each its own origin as well, where a script that's missed can reach no one else's.

#### What `--strip-active-content` does with each kind

In a page's markup (a Markdown page's raw HTML, an element's attributes, an HTML page as Pandoc reads it, a link's or a picture's address), the header and footer, and the book's `html.template`:

- **A script** (`<script>`, an SVG's `<script>`, one under a prefix such as `svg:script`) is taken out with all it holds. A fragment where one opens and isn't closed is cut there.
- **An event handler** (`onclick`, `onload`, and every other `on…` attribute) is taken off its element, which is kept with its other attributes: what it did on a click, a key, or the page's loading no longer happens.
- **A frame's own page** (`srcdoc`) is taken off, and the frame's tags go too.
- **A link to a script's address** (`javascript:`, `vbscript:`, and a `data:` address holding a page or an SVG, however it's spelled with entities and spaces) is taken out and its words kept as text. **A picture at one** is taken out and its description (alt text) kept as text. In raw HTML the address is taken off the element, which is kept. A picture's own `data:image/` address, an SVG's among them, is kept on a picture (an `<img>`, an SVG's `<image>`), which a browser shows without running anything in it.
- **A frame, an object, an embed, an applet, a portal, and a frameset** lose their tags, and what they held, their fallback, is kept as text: what they embedded isn't shown. **A form** loses its tags and keeps its fields, which send nothing. **A `<base>`** is taken out, so the page's links lead from its own address.
- **An SVG's `foreignObject`**, which can hold a page's markup, is taken out with all it holds. **An animation that sets a link** (`<set>` or `<animate>` on `href`) is taken out, the element it animated kept.
- **A refresh that sends the reader elsewhere** is taken out, and the page stays where it is.
- **A fragment that declares entities**, or one that can't be read whole, is taken out whole, since what can run in it can't be told from the rest.
- **A fragment a browser would read otherwise** is taken out whole where, read as a browser reads it, it still holds anything that can run once cleaned (below).

**Markup is read as a browser reads it, too.** The check reads a page's markup, and a file served as a page, with Python's own HTML parser, which reads some markup otherwise than a browser: a `<style>` inside `<svg>` or `<math>`, whose contents a browser parses as markup, so that an `<img>` with a handler breaks out of it live, and a CDATA section (`<![CDATA[`) outside them, which a browser ends at its first `>`. So each fragment and each file served as a page (one named `.html`, `.htm`, `.shtml`, or `.shtm`, or under a name that doesn't say, which a browser sniffs) is also read with html5lib, which builds the tree a browser builds, and what it finds is found too. A CDATA section outside SVG or MathML, and markup inside an SVG's or MathML's `<style>`, are findings of their own; an SVG's `<style>` of plain rules isn't. An SVG, XHTML, or XML file is served as XML, whose parser reads neither form as a page's does. A formula's MathML in a PDF isn't kept with a `<style>` in it, which MathML never needs. Without html5lib (`sudo apt install python3-html5lib`), every raw fragment and every file served as a page is a finding, so neither option passes markup it couldn't read as a browser does.
- **Raw Office markup** (`openxml`) that fetches or runs, as `--no-active-content` names it, is taken out whole, for the same reason: what it set in the Word or PowerPoint file isn't there. Raw Office markup holding none of it, a page break's say, is kept.

Everything else in the markup is written as it was, character for character, an SVG's names in their own case (`viewBox`).

In each target's copies of the book's files, as files and inside its EPUB, Word file, and PowerPoint file, and in the PDFs the run makes (a page's raw LaTeX can give one a script):

- **An SVG** is taken through the same as raw HTML. One that isn't UTF-8, or that declares entities, can't be, and stops the run where it holds what can run. So is another file the report reads as markup (`.xht`, `.shtml`, `.xml`, and the rest, above), as a file of a target's, a gzipped SVG through its compression, written again compressed. A web archive or an HTML application can't be, and stops the run.
- **A Word or PowerPoint file the run writes** isn't stripped as a whole: what's in it came from the pages, whose raw Office markup is taken out, so anything the report would find in it still stops the run.
- **A PDF** loses its action on opening unless that goes to a page, the document's, a page's, a field's, and an annotation's actions, every script, launch, submit, import, media, and remote action wherever it's put (a link's, an outline entry's, one that follows another), its named scripts and attached files, those in its list of attachments and those attached to the document, a page, a tag, or another of its parts, which a viewer doesn't list and a program that unpacks or converts the PDF may still read, its form (the fields' looks kept, as annotations that do nothing), and its media, 3D, and attached-file annotations. Its pages, its links to a page or an address, and its outline are kept. A link to another PDF beside it or under it (`other.pdf`, as LaTeX's `hyperref` writes a page's link to it, by its name or, in a tagged PDF, by a file specification) is kept as a link to that file's address, and `--no-active-content` doesn't stop for it; one to a drive, a server, or another scheme, which could send the reader's login to a Windows share, goes. A PDF that's encrypted, or signed, whose signature this would break, can't be stripped, and stops the run where it holds what can run (one with a password to open it, which the check can't read, always does).

Each file is checked again once it's stripped, and one that still holds what can run stops the run, the target not put in place. The source files are never changed, nor is an Office file or a deck the run copies as it is; the report still lists what's in the source files. A Word or PowerPoint target's file has its SVGs stripped, though Word and PowerPoint show a picture without running anything in it, so that the outcome report has a row for each and the file holds nothing that would run where it's unpacked or opened by another program.

#### What both options keep

What LaTeX attaches to a PDF it builds is kept by both options, and in a part's own PDF too: a formula's MathML, which LaTeX's tagging attaches to the formula's tag for assistive technology (a file named `.xml`, of MathML's type, that holds MathML alone, with nothing in it the check would find); the formula's TeX source beside it (a file named `tag-AFfile` and a number, `.tex`, of TeX's type, attached as its source, with nothing in it the check would find); and a file LaTeX attaches whose bytes are those of a release of LaTeX that TextbookImprover's list has, under that file's name and in its place: the two style files tagging attaches to the document for HTML derived from the PDF (`latex-list-css.html` and `latex-align-css.html`, from tagpdf 0.99o of 2025 to 1.0j of 2026), and the note a PDF/A-4f document with nothing else attached is given (`pdf-A4f.txt`). A file of one of those names with other bytes is counted and taken out as any other, since a book's preamble can attach a file of its own under any name. The list is `lib/known-attachments.yaml`, part of TextbookImprover: each entry gives a file's digest, name, type, relationship, and place, and the releases it was seen in. An entry is never taken out, so a PDF built with an older LaTeX keeps its files too.

A new release of LaTeX that changes one of those files would make every PDF LaTeX builds stop `--no-active-content`, and lose that file under `--strip-active-content`, until its digest is in the list. `util/known-attachments.py` adds it: it builds a document of one line with the installed LuaLaTeX, tagged and declaring PDF/A-4f, with nothing of its own attached, reads the files LaTeX attached to it, and adds each one the list doesn't have, naming the releases of tagpdf and the PDF management code that LaTeX's log names:

```sh
python3 $T/util/known-attachments.py --check   # what it would add, nothing changed
python3 $T/util/known-attachments.py           # add it
```

A PDF/A-4f file holds at least one attached file. So in a PDF that declares PDF/A-4f, a note of the shape LaTeX gives it whose words the list doesn't have, as a new release of LaTeX might word it, is kept by both options where it's plain text: listed as `pdf-A4f.txt` under the key `pdf-A4f`, attached as `Unspecified`, of type `text/plain`, under 4 KB, and text with no `<`, `>`, or control character but a line's end or a tab. Neither option stops for it or changes it; each warns (`a PDF/A-4f note in words the list doesn't have`), and the outcome report has its row. A file of that name that's anything else is an attached file like any other, and a PDF that declares PDF/A-4f and would be left with none gets TextbookImprover's own note in its place under `--strip-active-content`: `pdf-A4f.txt` as LaTeX attaches it, saying "The document was declared to be of type PDF/A-4f but hasn't any attachments. TextbookImprover therefore added this dummy file." The run warns of that too (`a PDF/A-4f note`). It reads the TeX installation and never a PDF, since a list filled from a book's own PDF would let that book choose which of its files the checks keep. The LaTeX suite runs it with `--check` and fails where the installed LaTeX attaches a file the list doesn't have, and the unit suite fails where the installed tagpdf's style files aren't listed. A list that doesn't read stops a run before anything is built, naming the file and the entry.

#### What the run says, and keeps, of what it took out

As it takes something out, the run says so in a line (`--strip-active-content: taken out of 2 page(s): …`), and then warns once for each kind, saying where and what was done with it:

```text
WARNING: --strip-active-content: event handlers (3) in the page(s) one, two: taken off the element, which is kept: what it did on a click, a key, or the page's loading no longer happens.
WARNING: --strip-active-content: an action on opening (1) in html's handout.pdf: taken out: the PDF opens at its first page.
```

What it took out, or stopped for, is kept twice, so a front end can tell its reader that a page isn't what the source would have made, and why a preview looks different:

- **`output/reports/<part>/active-content-outcome.csv`**, a row for each kind in each place: `Where` (a page by its name, `page one`; a target's file, `html: handout.pdf`, with the member of an EPUB after a comma; the header or footer setting; the template), `What`, `Count`, an `Example`, and `Outcome`, what was done with it, or `stopped the run`. It's written under either option, as the run goes, so a run that stopped has one too, and taken away when there's nothing in it.
- **The build record's `active content`**, an entry for each part built with either option: the option, whether it `stopped the run`, `changed`, the rows of what was taken out, and `found`, every row, stopping ones too ([The build record](#what-a-run-writes)). A part with neither has none.

### The LaTeX a book supplies

LaTeX opens whatever file it's told to, and LuaTeX's Lua whatever file you can. So the LaTeX that comes with a book is checked twice: read before LaTeX runs, and LaTeX's own list of the files it opened read after.

- **Before LaTeX runs,** the run reads the LaTeX the book supplies for the commands that read a file (`\input`, `\include`, `\usepackage`, `\documentclass`, `\includegraphics`, `\bibliography`, `\addbibresource`, `\lstinputlisting`, `\openin`, `\graphicspath`, `\import`, expl3's file functions, and their kin). That LaTeX is a page's raw LaTeX and its front matter (`header-includes`), the file `pdf.metadata` names, the book's own `pdf.template` and the partials beside it, a deck's raw LaTeX, and, for a LaTeX book, its masters, every file they reach, its packages and classes, and the `latex.macros` file. A name written out is found as LaTeX finds it, from the folder LaTeX runs in (for a LaTeX book, its master's), and one outside what the part reads stops the run, naming the file, its line, and the name. A comment, `\verb`, and a verbatim environment are passed over.
- **What it can't follow, it warns of:** a name made by a macro or a template's variable, Lua (`\directlua`, `luacode`), shell escape (`\write18`), and `\openout`.
- **After LaTeX runs,** before a PDF is put in place, the list of every file LaTeX opened (LuaLaTeX's `-recorder`) is checked: a file outside the part, TeX's own trees, the system's fonts and fontconfig's settings, and TextbookImprover's own folder stops the build, naming it, and the last good PDF is kept. It catches `\input`, `\openin`, pictures, and Lua's `io.open`, but not every way Lua has to read a file (`io.lines` and `loadfile` aren't listed), so it's a second check, not a wall. It covers a PDF built from the pages, a LaTeX book's own PDF, its drawings, and a deck's PDF; not a PDF Pandoc builds itself (for a picture named by its web address, or with `OER_PDF_VIA=pandoc`), where the first check alone applies.

**`--allow-read FOLDER`,** given to `convert.py` (or `build-pdf.py`) for one run, and again for each folder, lets both checks accept LaTeX's own files in `FOLDER`: a package, a class, or a bibliography you keep outside the project, or a file a page's raw LaTeX inputs. It never lets in a picture, nor a LaTeX book's `\input` files as the pages' text, which the conversion reads from the part alone, nor a file behind a dot name inside `FOLDER`. Some folders are refused outright, since a book's files don't belong in them: the whole file system; the system's own folders and anything in them (`/bin`, `/boot`, `/dev`, `/etc`, `/lib` and its kin, `/proc`, `/run`, `/sbin`, `/snap`, `/sys`, `/usr`, `/var`), whose TeX trees are read without it (`/usr/share/texlive`, `/usr/local/share/texmf`, `/var/lib/texmf`); `/mnt` and `/media` and a drive's top in them (`/mnt/c`), and a Windows drive's `Windows`, `Program Files`, and `ProgramData`; your home folder and any folder holding it, and `/root`, whoever runs the build; and a folder reached through a dot name (`~/.ssh`, `~/.config`). Name the folder the files are in, `~/shared/macros` or `/mnt/c/Users/you/shared` say: a folder under your home folder or `/root` is taken. Where a book's files really are in one of those folders, `--allow-read-anyway FOLDER` takes it, for that run, and the run warns of the rule it overrides; it still refuses the whole file system, your home folder or one holding it, and `/root`, and a file behind a dot name inside `FOLDER`. It's for your own files on your own machine: a project built with it doesn't hold what it read, so the run warns, and a target whose build runs LaTeX (a PDF, a `latex` target, and every target of a LaTeX book, whose drawings LaTeX sets with the book's preamble) can't be packaged until it's built again without it. A package made from such a target's pages isn't built, the run saying why and going on, and `build-cartridge.py` refuses it. The pages of a book in Markdown or Word, whose build runs no LaTeX, are packaged as ever. To package the rest, put what LaTeX read into the project, or a package or class of yours into your own TeX tree (`TEXMFHOME`), which LaTeX reads without `--allow-read`, and run again without it. The same holds after `--allow-read-anyway`. No setting can give either.

Neither check reaches everything Lua can do: Lua's `io.lines` opens a file without LaTeX's list showing it. What stops that is the sandbox, below.

### The sandbox

`convert.py` converts in a sandbox. Once it has unpacked the part and checked it, it starts itself again inside one and waits, so everything the run starts from there runs inside: Pandoc and its filters, LaTeX and its Lua, LibreOffice, `rsvg-convert`, the checks. What they see:

- **The project, read-only, and `output/`, which they write.** Nothing else of the project's can be changed, so the sidecars are made UTF-8 before the sandbox ([Sidecars](sidecars.md)), a deck in another format is saved as PowerPoint into `output/work/` ([Slides](slides.md#decks-in-other-formats)), and `--strip-sources` strips copies of the part's files in a sandbox of their own, putting each in its source's place outside ([What a picture's file says about its people](configuration.md#what-a-pictures-file-says-about-its-people)).
- **The system's programs and libraries** (`/usr` and its links), what of `/etc` they read (fonts, TeX's and Java's settings, certificates, time zones, and a few more), TeX's trees, the fonts fontconfig knows, Python's folders, the tools a variable names (`VNU_JAR`, `EPUBCHECK_JAR`, `LIBREOFFICE`, and the rest), and TextbookImprover's own, read-only. A folder on the path that's on another drive isn't shown, and leaves the path inside: under WSL, Windows' own folders (`/mnt/c/Windows/System32` and the rest, which WSL puts on the path), and anything under `/mnt` or `/media` or on another machine's drive (a `9p` or `drvfs` mount). Name a tool there with its variable or `--sandbox-read` to have it shown. Nor is a folder that holds a temporary folder others write in (`/tmp`, `/var/tmp`, and the one `TMPDIR` named before the run named its own), where what another program left could be read: a tool installed with its temporary folder inside it (`/opt/setups`, with `TMPDIR` at `/opt/setups/tmp`) is shown by its `bin/` folder alone, and a folder named that holds one is left out, the run noting why. `/etc/passwd` and `/etc/hosts` are written for the sandbox, with you alone in one and `localhost` alone in the other.
- **An empty home folder in place of yours,** with your fonts and fontconfig's settings in it, read-only, and nothing else. `/tmp` is empty too, and the run's temporary files are in `output/work/tmp/`, TeX's variable tree (`TEXMFVAR`) and caches in `output/work/`.
- **No network,** neither the internet nor a server on your own machine. The one fetch a run makes, the ISBN agency's ranges for a hyphenated ISBN, is made before the sandbox ([The book's identifiers](configuration.md#the-books-identifiers)).
- **Only the environment variables the tools read,** such as `PATH`, the locale, and TeX's, Pandoc's, and TextbookImprover's own. A token or a password in another variable isn't there.

Measured with LuaTeX 1.24 (TeX Live 2026) and bubblewrap 0.9: a page's Lua that read a file outside the project with `io.lines` printed its text into the PDF with `--no-sandbox`, and couldn't open it in the sandbox. LuaTeX itself refused to write a file by a full path or delete one (`os.remove`) either way, as TeX Live's default `openout_any = p` and its restricted shell escape have it.

Inside, a program's temporary files go to the run's own folder, `output/work/tmp/`, a JVM's too (epubcheck, the Nu checker, and veraPDF are given it, since Java takes `/tmp` whatever `TMPDIR` says). What's inside runs in a session of its own, so a program a book starts can't type into your terminal; a run stopped with Ctrl-C, or told to end, ends what's inside it first.

What's inside can write `output/`, and so can leave a link there. What the run does in `output/` itself, outside the sandbox, before and after it, follows none: a link under `output/` that leads out of the project, which no run makes, stops the next run, naming it, and where the run keeps a folder of its own there, it stops at a link ([Where a run is started](#where-a-run-is-started)).

**bubblewrap is the sandbox** where it works (`sudo apt install bubblewrap`), and the run says so. Where it doesn't, the run uses Landlock, the kernel's own (Linux 5.13 on), and warns that it's weaker: a file outside what it shows can't be opened, but its name and size can be seen; nothing ends what the run started when it ends, as bubblewrap's own process namespace does, so the run takes in whatever a program inside leaves behind and ends it with the run; TCP is refused only from Landlock's version 4 (Linux 6.7), and UDP, a DNS lookup among it, not at all; and a connection to a socket file on the machine isn't refused, WSL's own among them, which WSL uses to start Windows programs. So under Landlock nothing a run writes, and nothing among the project's files, can be run, and a folder on another drive isn't shown, which keeps a Windows program from being started from either. A run whose part holds a deck in another format may also make and remove a socket in `/tmp`, and nothing else there, since LibreOffice makes its own there and can't be told another place. Under WSL, install bubblewrap. With neither, the run stops, saying how to install bubblewrap ([Installation](installation.md#requirements)).

Three options change what's shown, each on the command line alone, for one run, and each warned of:

- **`--sandbox-env NAME`** keeps a variable of yours inside, for a tool that needs one the run doesn't keep; give it again for each.
- **`--sandbox-read PATH`** shows a file or a folder inside, read-only, for a program that reads it. It refuses the whole file system, your home folder, and a folder holding it.
- **`--no-sandbox`** converts without one. Give it only for a book you trust, since a book's LaTeX, Lua, and pictures can then make the programs the run starts read any file you can, and fetch from the network.

A folder `--allow-read` or `--allow-read-anyway` takes is shown too. The other scripts don't sandbox themselves yet, so a script other than `convert.py` that builds a book (`build-pdf.py` run by hand, say) is as safe as the book it's given.

### What a run may use

Each program a run starts is held to limits you give on the command line, never in a project's settings, since a book from elsewhere would raise its own. They're a net under a runaway or hostile file, set well above what a real book needs, and they change nothing a run builds, so a target isn't built again for them.

- **`--max-memory SIZE`** (`6G`, `6000M`; `0` for none): the memory each program may use, by default three quarters of the machine's, which is what Linux reports (`MemTotal`, or the limit of the cgroup the run is in, where that's lower). Pandoc is given a heap of two thirds of it, so it stops with its own message (`Heap exhausted`), which the run follows with the limit it ran into, and a validator's Java half.
- **`--max-time TIME`** (`7200`, `90m`, `2h`; `0` for none): the processor time each program may use, by default two hours. It stops a loop such as TeX's `\def\a{\a}\a`, which runs forever without growing, and the run says the program spent its time. It's for the programs a run starts (Pandoc, LaTeX, LibreOffice, the validators, and the rest), not for TextbookImprover's own scripts, so a limit set low for a big book stops the program that ran on, not the run itself.
- **`--max-file-size SIZE`** (`8G`, `500M`; `0` for none): the largest file each program may write, by default 8 GB, far above a book's largest file. A program that reaches it is told its write failed, and one that stops on it the run names, with the limit.
- **`--max-processes N`** (`0` for none): how many more processes and threads than you have when the run begins its programs may start, by default 2048. It stops a program that starts programs without end. Linux counts every thread you have, your browser's among them, not the run's alone, so the limit is what you had then and the margin; Linux doesn't hold root to it.
- **`--jobs N`**: how many LaTeX builds (a LaTeX book's parts, a deck's PDFs), or Pandoc conversions (decks), run side by side. By default, as many as fit in three quarters of the memory at 4 GB a LaTeX build and 2 GB a conversion, at least one, and at most the processors and four.

What a real book needs, as measured: a whole book's LuaLaTeX run took up to 3.2 GB, and two at once ran out of a machine of 5.8 GB; a 15 MB Markdown page of one word repeated made Pandoc 3.14 use 2.1 GB. Below 4 GB the run warns that a long book's PDF may not build. Under WSL the memory is the Linux machine's, which WSL makes half of Windows' by default; `memory=` in `.wslconfig` gives it more ([WSL's settings](https://learn.microsoft.com/windows/wsl/wsl-config)).

The memory limit is the kernel's `RLIMIT_DATA`, which counts what a program writes, not the address space it reserves, which Pandoc's runtime, Java, and Chromium reserve far beyond what they use. The file size is `RLIMIT_FSIZE`, and the processes `RLIMIT_NPROC`, counted once before the sandbox, whose own count of processes is its own; the run in the sandbox inherits both. The time limit is `RLIMIT_CPU`, processor time, not the clock: a program that waits uses none, and none of the programs a run starts waits on anything but the others. It's set on each program as it starts (`prlimit`), so a program the started one starts in its first moment, before the limit is set, isn't held to it (a moment that a busy machine can make milliseconds: a shell that read its limit at once read none in three of six runs beside the suites); on a system other than Linux the run limits itself and its own scripts too.

## The manifest

`ti-archive.yaml` at the project's top says what the book is: each file a run reads as an input (the settings, each part's sources and sidecars, the files the settings name), each file of a part of kind `files`, and each file in `upstream/`, by its path, size, SHA-256, role, and part; the identifier and version they're released under, with the title and license; and digests over them. For a file TextbookImprover reads as text (a page, a setting, a sidecar, a stylesheet or template a setting names), it gives a second hash too, of the text without a byte-order mark and with LF line ends, so that a book checked out on Windows with CRLF line ends is the same book. A files part's files are compared as stored, since nothing says which are text. Each digest is the SHA-256 of the files' lines in the form of a BagIt manifest (the hash, two spaces, and the path, in Unicode NFC, with `%`, CR, and LF written `%25`, `%0D`, and `%0A`), sorted by path, so it doesn't depend on how the files were copied or zipped: `inputs` over the inputs by their text, `files` over the files parts, `sources`, `sidecars`, `config`, and `upstream` over each role, and `archive` over every file as stored.

Packing a project writes the manifest, into the archive and as a copy at the top, and extracting an archive leaves the archive's ([Project archives](archives.md)). `util/write-manifest.py` writes it without packing ([Utilities](utilities.md)). Neither records other inputs under a version a manifest already records (`write-manifest.py` does with `--force`), or a book under the default identifier, `book`. The manifest also lists the files `project.include` names, with the role `extra`, outside the inputs, and a packed release's day (`published`), which the next packing of that release keeps.

**Where there's a manifest, a run compares the project with it** before any part is read, once a part whose folder is empty has been unpacked from its upstream file:

- **The same inputs** are the release it records, built again: the run builds, and a colophon says the book was built from the release's inputs, giving their digest shortened.
- **Other inputs under a new version** are a revision, and **under a new identifier** an adaptation, or a new work where `based_on` names the release as one's original (`relation: new-work`): the run builds, saying which.
- **Other inputs under its identifier and version** stop the run before anything is built, naming the first three files that differ, with all of them in `output/reports/archive-changes.csv`. For a new release of your own book, `--new-version` writes the settings for it; for someone else's, `--new-adapter` or `--new-author` writes those for an adaptation ([below](#a-new-version-or-an-adaptation)). A file whose line ends alone changed is no difference, except in a files part.
- **The default identifier**, `book`, stops a run whose targets carry it (an EPUB, or an HTML target, whose pages a cartridge is made from), since a book released under it can't be told from any other.

**`--draft`** builds where the comparison would stop the run, and says the build is a draft, not a release, in the build record and the colophon, and on the verso ("This copy is a draft, not a release.") where the colophon holds the production statement; an archive packed with its outputs calls it a draft too (its crate's `creativeWorkStatus`). A run with `--draft` in a project without a manifest is marked a draft too.

**The format's version.** A manifest begins by naming its format, `format: textbookimprover-archive/1`, and the program that wrote it, by its name and version, `written_by` (`TextbookImprover 0.11`, say); another program can write one in the same format. The number stays as it is when a field is added that an older TextbookImprover can pass over, which it does with any field it doesn't know; it's raised when a field comes to mean something else or a digest is made another way. A run that finds a manifest in a later version of the format than it reads stops, `--draft` or not, naming the format's version and the program that wrote it, since its digests could read as every file changed: upgrade TextbookImprover to build the project. `util/write-manifest.py` won't write over such a manifest without `--force`.

Beside the identifier, version, title, and license, a manifest records what an adaptation credits the book with, where the settings give it: the authors, adapters, editors, publisher, copyright line, DOI, address, and `based_on`. A manifest without them, as `util/write-manifest.py` wrote before, reads as before.

A manifest packing writes gives, as `lineage`, the releases the project came from, nearest first, each by its identifier, version, title, day, and inputs digest, and whether the next was a revision of it, an adaptation, or a new work based on it ([Packing](archives.md#packing)). `compare-projects.py` reads it to say how two versions are related. A manifest without it reads as before, and one whose lineage isn't of its form isn't read.

A manifest is read as data the project's sender wrote: one larger than 16 MB, that isn't a file or is a link, that uses a YAML anchor or alias or is nested too deep, that names a path outside the project's folder, not printable or not in NFC, or a file twice, or whose digests aren't those of its own list of files stops the run, saying why. A run never opens a path the manifest names: it hashes the files its own inventory lists and compares the two lists. A message names what the manifest records only made printable and cut short.

## A new version, or an adaptation

`convert.py --new-version`, `--new-adapter`, and `--new-author` each write the settings a project would have, beside the file they'd replace, and stop: nothing is built, and no file of yours is changed. Read what's proposed, replace each file with its proposal (copy or rename), and run again. Each works in a project without a manifest too. [Revising and adapting a book](adapting.md) follows a book through each, with what each prints and what the outputs say.

```bash
python3 $T/bin/convert.py --new-version
python3 $T/bin/convert.py --new-adapter "Pat Adapter" --publisher "Example College"
python3 $T/bin/convert.py --new-author "Sam Writer" --title "Economics for the Health Professions"
```

**`--new-version [V]`**, for a new release of your own book, writes `project-revised.yaml` with `project.version` V or, without V, the version the manifest records (or, with none, the project's) with its last number raised: 1.2 becomes 1.3, 1.2.3 becomes 1.2.4, and 1.9 becomes 1.10. A version that doesn't end in a number needs V, and one the manifest records already is refused. `project.published` is taken out, so the new version is dated by the day it's built until it's packed, and then by the day it was first packed, unless you set it again, and where `packaging.yaml` sets a package's `version` or `modified`, `packaging-revised.yaml` is written without them, so they follow the book's version and the run's day. The identifier stays, so a re-import still updates the course in place.

**`--new-adapter NAME`**, for an existing book reworked for a course, a campus, or readers who need it made accessible, and **`--new-author NAME`**, for changes that make a new work, each given again for each person, write `project-adapted.yaml` for an adaptation:

- **`identifier`**: a new one, an `i` and a UUID's hexadecimal digits, which you may change to a name of your own;
- **`version`**: 1.0, or the one given with `--new-version V`;
- **the people**: with `--new-adapter`, the names as `adapters`, the authors and editors kept and `--editor`'s added; with `--new-author`, the names as `authors`, the adapters gone and `editors` `--editor`'s alone;
- **`publisher`**: `--publisher`'s, or none, since the original's didn't publish the adaptation;
- **`copyright`**: © the year and the names given, yours to change if someone else holds it;
- **`title`**: `--title`'s, or the original's; `license` stays the original's, or is `--relicense`'s;
- **`based_on`**: the original, described as its manifest records it (its people, publisher, copyright line, and DOI where the manifest has them, and otherwise from the settings as they are now, which the message says to check), with its inputs digest, `relation: new-work` after `--new-author`, and its own `based_on` inside it ([The book's rights](configuration.md#the-books-rights));
- **taken out**, since they name the original: `doi`, `isbn`, `url`, `contact`, and `published`.

A `project:` block in `conversion.yaml` or `packaging.yaml` that sets one of these is proposed changed too, as `conversion-adapted.yaml` or `packaging-adapted.yaml`, and `packaging-adapted.yaml` leaves out a package's `version` and `modified` and gives a `filename` holding the original's identifier the new one. The message says what an adaptation may still share with the original and needs looking at: an edition's or a part's own identifier, ISBNs, and DOI, and the funders and series. An original under a NoDerivatives license stops it, since the license allows no adaptation to be shared, unless it's the holder's own: where its rights holders are the adaptation's, its new adapters or authors, whom its copyright line names (the original's copyright's holders, or else its authors, or else its publisher, matched by ORCID iD or ROR ID, or else by name, case, accents, punctuation, and order aside), or where `--holder NAME` (the copyright holder you are or act for) or `--permission TEXT` (or `--permission-file FILE`, the holder's permission as it should be printed) says so. The stop names both sides' holders and the license. The statement goes into `based_on` as its `permission` ("Adapted by its copyright holder, Robert Szarka."), and the verso prints it. `--relicense LICENSE` gives the adaptation another license, with `--holder` or `--permission`, since a license is its holder's to change. One under a ShareAlike license is said to want the same license or a compatible one, unless a permission is stated. These are readings of the licenses, not legal advice. `--new-adapter` and `--new-author` together stop, and `--publisher`, `--editor`, `--title`, `--relicense`, `--holder`, and `--permission` go with one of them. Which to use is the adapter's to decide: `--new-adapter` for the usual case, `--new-author` when the changes make a new work, and, for someone who changed little, neither, but their name added to `editors` or to `contributors` in another role by hand.

**Comments are kept.** A proposal is the file it replaces with the changed values spliced in where PyYAML says each starts and ends, a new key on a line after the one it belongs beside, and a key taken out with its lines, every other byte as it was: comments, a byte-order mark, and line ends. A comment inside a value that's replaced, or on a line that's taken out, goes with it. A file that can't be changed so (a block in flow style, `project: {...}`, or a key sharing a line with another) is written afresh from its settings, and the message says its comments weren't kept. Each proposal is read back and compared with the settings intended before it's written, and written through a new file, so a link in its place is replaced, not followed.

## Where a run is started

Start `convert.py` in the project's folder, or name the folder with `-d`:

```bash
python3 $T/bin/convert.py -d ~/books/my-book
```

Either way, what the run says names a file of the project's from the project's folder (`Wrote output/reports/book/image-alt-missing.csv`), not by its whole path, and so do the tools it starts and those you run by hand with the project's folder. A command it echoes (`+ pandoc ...`) keeps its whole paths, since it runs in a folder of the run's own. Every message, from a run or from a tool by hand, shows a control character in what it prints (a file's name, a page's words, a program's own output it passes on) as its escape, `\x1b` for the escape character and `\u202e` for a right-to-left override, and a tab and a line break as they are: a book's names can hold such characters, and a terminal acts on some, coloring the screen, setting its title, or, in some terminals, putting text on the clipboard, while the bidirectional ones show the letters after them in another order. The files `split-pages.py`, `build-epub.py`, and `build-pdf.py` list on standard output, a line each, for the run to read, are written as they are, and so is the CSV `util/table-census.py` writes there.

Started inside `src/` or `output/`, a run stops and names the project. A run also refuses a project's folder that is the file system's root, your home folder or a folder holding it, a Windows drive, a folder holding TextbookImprover or the TeX installation, a folder inside another project, or one whose path has a colon in it. It stops, too, when `src/`, `sidecars/`, `output/`, `output/work/`, `output/packages/`, `output/reports/`, `upstream/`, `originals/`, or a part's folder is a link. And it looks again each time it moves or deletes a folder of its own in `output/`, which it does outside the sandbox: where a link has taken the place of the folder a target was built in, or of a folder that holds it, the folder it's kept in, or the one an earlier folder is held in for the swap, the run stops and names the link, and nothing is moved or deleted where the link leads. What a build writes in `output/` is written by programs run on the book's own files, so a link there is the book's to make.

## Unpacking a part from upstream

The unpackers (`unpack-cartridge.py`, `unpack-cnx.py`, `unpack-epub.py`, `unpack-jekyll.py`, `unpack-site.py`) write a part of a project, `book` unless `--part` names another:

```bash
python3 $T/bin/unpack-epub.py ~/Downloads/book.epub -o ~/books/my-book
```

The sources go to `src/book/`, a drafted sidecar to `sidecars/book/`, and the report to `output/reports/book/`. A file or folder from outside the project is copied into `upstream/` (a folder without its `.git/`, links, or anything that is neither file nor folder), and named in `project.yaml` as the part's `from`. The part's folder has to be missing or empty, and a `project.yaml` already there is never edited: the lines to add are printed.

A run unpacks for you when a part's `from` names a file and `src/<part>/` holds nothing, so a project can be its settings and `upstream/` alone:

```yaml
project:
  parts:
    book:
      kind: book
      from: upstream/book.epub
```

A `from` block's `options` are given to its `unpacker`, and only those that change what it writes are taken: `--linked-documents` for `cartridge`; `--book`, `--update-exercises` (which a run leaves out, never asking the network), and `--no-boxes` for `cnx`; and `--whole-pages`, `--profile`, and `--third-party` for `site`, one that takes a value given it after `=` (`--book=algebra`). Any other stops the run before anything is unpacked. Each later run compares `src/<part>/` with what was unpacked and says how many files were added, changed, and removed; `convert.py --src-status` lists them and ends. `from` with an address to fetch isn't built yet, and stops the run.

`adopt-pages.py` writes a target's pages as a part the same way ([Adopting the pages as sources](splitting.md#adopting-the-pages-as-sources)).

## Moving a book kept in one folder

Versions through 0.10 kept a book in one folder: its sources beside its settings, and each target's folder beside them. A run in such a folder stops, saying it isn't a project, and so does each builder and unpacker. `util/move-to-src.py` moves the book into the folders above:

```bash
cd /path/to/book
python3 $T/util/move-to-src.py --dry-run     # says what it would do
python3 $T/util/move-to-src.py
```

- **A folder of one kind** goes whole to `src/book/`, or to `src/slides/` for decks alone.
- **A folder holding a book and its decks** is split: a PowerPoint or Impress file is a deck, a Word file the book's, a Markdown or LaTeX file the book's when `contents` names it, and a deck written in Markdown is matched by `--slides 'lecture-*.md'`. If a source is left unplaced, nothing is moved and the unplaced ones are listed. A file both parts' sources name is copied into each.
- **Sidecars** go to `sidecars/<part>/` under their standard names, the `sidecars:` and `reports:` settings taken out.
- **A file a setting names** stays at the top. One that is also a page of the book goes with the book, and the setting is rewritten to say `src/book/…`.

Delete the earlier targets' folders and reports yourself once the first build in the new place looks right: the utility lists what it leaves, and nothing reads the top of a project for them afterward.

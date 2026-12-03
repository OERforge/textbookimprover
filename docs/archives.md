# Project archives

A project archive is a whole project in one file: its settings, each part's sources and sidecars, the files its settings name, its parts of files, and the files `project.include` names, with a manifest of them and a description that libraries and repositories can read. `bin/pack-project.py` makes one, `bin/unpack-project.py` checks one and makes a working folder of it again, and `bin/compare-projects.py` says what differs between two and merges them. Each needs Python and PyYAML alone, so they run on a machine with no Pandoc or TeX. `bin/import-pages.py`, which takes chosen pages of one book into another, reads each page with Pandoc as well.

An archive is a [BagIt](https://www.rfc-editor.org/rfc/rfc8493) bag, zipped, whose `data/` folder holds an [RO-Crate](https://w3id.org/ro/crate/1.3): the standards libraries and repositories use to check and describe what they receive. Its extension is `.tiproj`; a file holding one is one whatever it's named.

## Packing

    python3 bin/pack-project.py -d econ
    python3 bin/pack-project.py -d econ -o ~/archives/econ-1.2.tiproj

This writes `econ/output/archives/econ-1.2.tiproj`, named after the project's folder and its version, or the file `-o` names, outside the project or in its `output/`. A name `-o` gives without an extension is given `.tiproj`, and one with another (`econ.zip`) is written as given, with a warning. Only a project archive there is replaced: another file, a folder, or a link stops packing, and nothing is written. It builds nothing, and changes nothing in the project but the manifest it leaves at the top, `ti-archive.yaml`, which later runs compare the project with ([The manifest](layout.md#the-manifest)). Packing a project that has a manifest compares it first, as a run does.

    econ-1.2.tiproj
      econ-1.2/
        bagit.txt, bag-info.txt
        manifest-sha256.txt, manifest-sha512.txt
        tagmanifest-sha256.txt, tagmanifest-sha512.txt
        data/
          ti-archive.yaml
          ro-crate-metadata.json
          project.yaml
          sidecars/book/image-alt.csv
          src/book/01 BigPicture.md
          README.md

**What it holds:** every file the inventory of inputs lists ([The manifest](layout.md#the-manifest)), at its path: the settings files, every file of each part's folder in `src/` but the names a run passes over (a dot name, a backup, an autosave, Windows' own files), each part's sidecars, the files a target's settings name, and each part of kind `files`; and the files `project.include` names (below).

**What it doesn't hold:** `output/`, which a run writes, and `originals/`, which holds what a tool took out of the sources. Nor, without `--with-upstream`, the bytes of a part's upstream file in `upstream/`: the manifest records it by its path, size, and SHA-256, as not held (`held: "no"`), and the part's folder in `src/` is packed whole, so the archive builds as it is.

**A part that isn't openly licensed,** one whose `license`, or a page's in its `licenses`, is given and is neither a Creative Commons license nor CC0, is left out of an archive packed to share: its sources, its sidecars, and its upstream file. Packing names each part it leaves out. `--include-restricted` packs it too, in a copy that's the author's own and not one to share, and says so. A project, or a part, with no license at all stops packing, since nothing then says it may be shared. An archive with a part left out records only what it holds, so its manifest's inputs differ from the one packing leaves at the project's top.

**`project.include`** names files that travel with the project and that no run reads: a README, a `LICENSE.txt`, a `CITATION.cff`, notes for adapters. Each entry is a path from the project's top, to a file or to a folder whose files it means, or a pattern (`notes/*.txt`, `**/*.cff`: `*`, `?`, and `[...]` within a name, `**` for any folders). Nothing in `output/` or `originals/` is reached, and no name a run passes over. The manifest lists each with the role `extra`, outside the inputs digest, so correcting one changes no release. A path that isn't there stops packing; a pattern that matches nothing doesn't.

**The release's day,** `project.published` where it's set, else the day the version was first packed, which the manifest at the top keeps for the next packing (`SOURCE_DATE_EPOCH`'s day, where that's set, in place of today), dates the crate, `bag-info.txt`'s `Bagging-Date`, and every member of the zip at midnight UTC. So the same release packed again, on any day, is the same bytes. A build of the release the manifest records, its inputs unchanged, is dated by that day too, where `project.published` isn't set: the EPUB's and the PDF's dates, the cartridge's publisher's date, and the copyright line's year. `build-epub.py`, `build-pdf.py`, and `build-cartridge.py` run by hand make the same comparison first, and date the release alike; their production statement then names the release's inputs, as a run's does. A draft (`--draft`) and a new version are dated by the day they're built.

**The releases it came from.** The manifest an archive holds gives, as `lineage`, the releases before it, nearest first: each one's identifier, version, title, day, and inputs digest, and how the next came from it, `revision` (a version raised under the same identifier) or `adaptation` or `new-work` (as `project.based_on` says of an original). Packing takes it from the manifest at the project's top, which names the release packed or extracted before, and adds the originals `based_on` names that aren't in it already. It changes no digest, and an archive packed before it was written has none. [Comparing two versions](#comparing-two-versions) reads it.

## The build record in an archive

    python3 bin/pack-project.py -d econ --toc textbook.pdf

Packed after a build, an archive holds the build's record, `ti-build.yaml`, beside its manifest, so the build can be replicated from it and what it was made with is known ([What a run writes](layout.md#what-a-run-writes)). It's packed only where it's of the inputs the archive holds, its inputs digest the manifest's, and of a run that ended well: a record of an earlier build, of the whole project where the archive leaves out a part that isn't openly licensed, or of a run that failed stays out, and packing says why. `--require-record` stops packing there instead, and where output/ holds no record, for an archive that must hold one: a release whose build is to be replicated, or a service that packs only after its own build. The copy it packs is made to travel: a path inside the project from the project's folder, one under your home folder from `~/` (a font of your own, say), one under the system's own folders (`/usr`, `/etc`, `/lib`, `/bin`, and `/sbin`: a TeX tree's, the fonts installed for everyone) as it is, and any other not named, in a variable's value too; and the folders `--sandbox-read` named counted, not named, in the command line as well. Its software digest is the record's.

Packing stops where the record is of a build the project's settings don't describe:

- **LaTeX read outside the project** under `--allow-read` or `--allow-read-anyway`: the archive can't hold what it read, so build again without it.
- **Pages ordered by the outline `--toc` read:** pack with `--toc` naming the same file, whose SHA-256 must be the one the record gives. It's packed as `ti-outline.pdf` or `ti-outline.epub`, beside the record, which names it so, and the archive is checked by that hash. Or pack with `--toc-stub` naming the same file, for an outline that's large or isn't yours to pass on: it packs a stub made from it under the same name, holding the outline alone, which orders the pages the same. A PDF's stub has as many blank pages as the original, each its size, and the same bookmarks, each pointing at the same page; an EPUB's has its container, its navigation document and `toc.ncx` as they are, and a package document naming only those two. The stub is packed only where it reads as the same outline as the original, and the record names the stub's SHA-256 beside the original's, so the archive is checked by the stub's hash, with Python alone. A replication builds from the stub, or from the original where it's given: `unpack-project.py --replicate --toc textbook.pdf` puts it in the stub's place once its SHA-256 is found to be the record's, and refuses any other file. A stub of a PDF needs pypdf and pikepdf, which a build of one needs already. An outline among the project's own files, unchanged, needs no option.
- **Pages placed by `--include-all-html`:** pack with `--include-all-html`, which says the archive is of a build made so; the record's command line carries it.

The way around either of the last two is to adopt the order the build wrote to `project-sample.yaml` in `output/reports/` as the project's `contents`, and build again. `--toc`, `--toc-stub`, or `--include-all-html` where no build used it stops packing too, and so do `--toc` and `--toc-stub` together.

## An archive with outputs

    python3 bin/pack-project.py -d econ --with-outputs
    python3 bin/pack-project.py -d econ --with-outputs --built-by "Ann Lee"
    python3 bin/pack-project.py -d econ --with-outputs --built-by "Ann Lee" --built-by-orcid 0000-0002-1825-0097

packs the build's outputs and its reports too, so a library or a reader has copies to open without building the book. Each is a file the build record lists, under `output/` at its path, with the role `output` in the manifest, outside the inputs digest, so its inputs digest is a source archive's of the same project; never the run's own work (`output/work/`), the archives packing wrote (`output/archives/`), or a name starting with a dot (the marker a run leaves in `output/`). It needs the build's record to pack, as `--require-record` does, and stops where an output isn't there or isn't the file the build made, its SHA-256 no longer the record's: build again, then pack.

Its crate describes the build as one run, as [Process Run Crate](https://w3id.org/ro/wfrun/process/0.6) 0.6 has it: the root conforms to that profile, and mentions a `CreateAction` whose instrument is TextbookImprover, by its version, its commit, and its repository, with the programs and Python packages the record names as its requirements, each by its version; whose object is the inputs the run read; whose result is the outputs and reports; and whose end is the record's moment. It names who ran the build only when `--built-by` gives a name, never from the computer's user name, and knows them by their ORCID iD where `--built-by-orcid` gives one, checked for its check digit, so that a person the book credits with that iD is one entity in the crate. Each EPUB's entity carries the accessibility claims its package document makes (`accessMode`, `accessibilityFeature`, `accessibilityHazard`, `accessibilitySummary`, and the rest).

Checking an archive with outputs holds each output to the record: listed in its outputs with the same SHA-256, under `output/`, and outside `output/work/` and `output/archives/`; and an archive with outputs and no record isn't valid, nor is one whose record lists an output at a path outside `output/`. Extracted, its outputs are in the working folder's `output/`, which a run won't write over, having no marker of a run's: move that folder away before you build.

## What packing refuses

Each stops packing with a message saying what to do, and writes nothing:

- **The default identifier, `book`,** and a project with no `version`: an archive names one release.
- **Changed inputs under the identifier and version the manifest at the top records,** which are that release's: `convert.py --new-version` writes the settings for a new version, and `--new-adapter` those for an adaptation ([A new version, or an adaptation](layout.md#a-new-version-or-an-adaptation)).
- **A link** to a folder, or to anything outside the project, since an archive holds no links. A link to a file inside the project is packed as that file.
- **A name Windows can't hold** (one with `<>:"\|?*` or a control character, one ending in a dot or a space, `CON`, `NUL`, `COM1`, and the other names Windows reserves, with any extension), and **two names that differ only in case or in Unicode form**, which a folder on Windows or a Mac can't hold both of. A name is packed in Unicode NFC, whatever form it has on disk.
- **A part whose folder is empty and whose upstream file isn't packed**, which nothing in the archive could build: run `convert.py` once, which unpacks it, or pack with `--with-upstream`.
- **An archive written inside the project, outside `output/`**, which the next packing would take for one of the project's files.
- **An `-o` that names a folder, a link, or a file that isn't a project archive**, which packing would otherwise replace.
- **A project with no `project.yaml`:** packing writes `project-sample.yaml`, with what an archive needs (an identifier, a version, a title, a description, the authors, a license), for you to fill in and rename.

One thing packing warns of and packs anyway: **an identifier changed by hand.** Where `project.identifier` isn't the one the manifest at the top records, the project is an adaptation of that release, and where `project.based_on` doesn't name it, nothing the project builds credits it. Packing says so, naming the release, and points to `convert.py --new-adapter` (or `--new-author`), which writes the settings that credit it ([A new version, or an adaptation](layout.md#a-new-version-or-an-adaptation)); for your own book under a new name, name the old release in `based_on`.

## What the crate says

`ro-crate-metadata.json` describes the archive in schema.org's terms, as RO-Crate 1.3 has it. Its root, the book, is a `Dataset`, a `LearningResource`, and a `Book` where `work_type` is one; a project of `files` parts alone is a `Dataset` only. It gives the book's metadata: the title, subtitle, description (made from the title, version, and authors where none is given), the release's day, the license as its deed's address, the version, language, authors, editors, adapters and contributors (each through a `Role` naming MARC's term for what they did, since schema.org has no property for an adapter), the publisher, located where the book is published, the copyright line and its holders and year, the identifier and DOI, an ISBN as a `Book` of its format, the series and the book's place in it, the address, keywords, coverage, funders and their grants, a contact point on the publisher (on the first author where there's none), the educational terms, what it's based on, the credit to give, and its status (`creativeWorkStatus`): `Published`, the release the manifest records, but `Draft` for an archive with outputs whose build was a draft (`convert.py --draft`). A person with an ORCID iD and an organization with a ROR ID are known by them.

What the book is based on includes what each part's sources came from: a part's upstream file at the address `project.fetch` gives it (an entry for the file, or for a folder at a base address; not an archive's or a repository's, whose address isn't the file's), or that a thin archive lists it by, as the archive's own file with the address as its `contentUrl` where the archive holds it, and as a work at the address, with its size, where it doesn't; one with no address isn't there, the manifest recording it by its path, size, and SHA-256. A part whose `from` names a Git repository is based on the repository, at its commit. Each target whose `url` says where its output is published is a `distribution` of the book, a `DataDownload` at that address with its output's media type.

Each file the archive holds is a `File`, by its path, with a line on what it is, its media type, and its size; a `files` part is a `Dataset` of its own, its folder, with its title, its license, and its files; and a part's license, where it isn't the project's, is on each of its files. In an archive with outputs, each page an `html` target wrote (`output/html/02-Markets.html`, or under the target's `output_dir`) carries its page's licenses, as its head links them: those its part's `licenses` entries give it, or the project's, or else its part's license, where they aren't the project's alone; a page two entries name carries both. A source carries its part's license and no page's, since one file may hold several pages, split at its headings, which only a conversion tells apart; an EPUB, a PDF, and a page the run generates (a title page, the verso, the colophon, the contents) carry none of a page's, the pages' own licenses being in their text and on the verso.

## Checking an archive

    python3 bin/unpack-project.py --check econ-1.2.tiproj

checks an archive without extracting it, and takes any BagIt bag, zipped, tarred (compressed or not), or as a folder, and any RO-Crate. It checks what RFC 8493 asks of a bag: `bagit.txt`; each payload manifest and tag manifest in an algorithm Python has, every file each names hashed and compared; every file in `data/` in every payload manifest; `Payload-Oxum`; and the files `fetch.txt` lists, which make a bag incomplete rather than invalid. A bag whose only manifests are MD5 or SHA-1 is said to be one. In a project archive, it also checks the manifest, `data/ti-archive.yaml`: each file it says the archive holds there, with the hash it gives, and no file in `data/` it doesn't list. It checks a crate, in the bag or without one (at the folder's top or one folder down), for what can be checked without the network: that it's JSON, with its metadata descriptor and a root that's a `Dataset` with a name, a description, a day, and a license, and that each `File` and `Dataset` it names by a path is there. It exits 0 for a valid archive, 1 for one that isn't, and 2 for one it can't read as a bag or a crate.

`rocrate-validator` checks a crate against RO-Crate's own rules and profiles, where it's installed ([Installation](installation.md#requirements)); it fetches RO-Crate's context from the network, or from the cache `rocrate-validator cache warm` fills. [bagit-python](https://github.com/LibraryOfCongress/bagit-python) checks a bag (`bagit.py --validate`).

## Extracting an archive

    python3 bin/unpack-project.py econ-1.2.tiproj            # makes ./econ-1.2/
    python3 bin/unpack-project.py econ-1.2.tiproj -o econ    # makes ./econ/

makes a working folder of a project archive, its `data/` folder, laid out as the project was, with its manifest at the top: `convert.py -d econ-1.2` builds it, as the release its manifest records. A part whose upstream file the archive records without holding is read from its folder as it is. Any other bag is extracted whole, still a bag. The folder must not exist, or be empty.

An archive is data someone else made, so nothing is written until every name in it has been read and found to be a relative path of printable names in Unicode NFC, with no `.` or `..` and no backslash, none twice (in case and form alike), and none a file where another is a folder; in a project archive, nothing packing never writes: no name starting with a dot, which a program run in the folder may take for its own settings (Git's can name a command to run), and nothing in `output/` or `originals/`, where a run would take it for its own (another bag's dot names are warned of); with no link, device, or pipe and nothing encrypted; with no more than 200,000 files and 16 GB in all, no member of a zip expanding more than 1,000 times, and no path longer than 1,024 characters or deeper than 64 folders. A tar is read once, as a stream, so a compressed one is never expanded past what its headers say. Any of those refuses the whole archive. It's unpacked into a new folder beside the destination, checked as `--check` checks it, and put in place only when the check finds nothing wrong. A thin archive is extracted only with `--fetch` (below).

## Building from an archive

    python3 bin/convert.py econ-1.2.tiproj                  # extracts ./econ-1.2/ and builds it
    python3 bin/convert.py econ-1.2.tiproj --into econ --zip

`convert.py` given a project archive's path first, before any option, checks and extracts it as `unpack-project.py` does, into a new folder named after it in the current folder or the one `--into` names (which mustn't be there, or must be empty), and builds there, as the release its manifest records, as though given `-d` with that folder; a path given to another option, such as `--toc`, is read from it. The archive comes first so that it's never taken for the value of an option `convert.py` passes to the packager. `convert.py` takes its options only in full, for the same reason: one it doesn't know goes to the packager, so the start of one of its own (`--fet`) is refused, with nothing extracted, and the packager's `--check` reaches it. Everything extracting refuses, the run refuses, with nothing written. An archive with outputs is extracted without them, since the run makes its own, and says so; `unpack-project.py` extracts them, and `--replicate` compares a build with them. A thin archive is completed only with `--fetch` (`--store` and `--insecure-urls` too), which fetches before anything is built and says first from where; the conversion itself never touches the network, and `--no-sandbox` goes for both.

Another tool's bag, one without TextbookImprover's manifest, is read as a folder of sources: its payload becomes the part `book`, in `src/book/` of the new folder, a project with no settings yet, for which the run writes its sample. Since its files will be a project's, a bag that holds a name beginning with a dot is refused, and so is one that isn't complete, whose `fetch.txt` lists files it lacks: only a project archive's are fetched. A bag given as a folder, not a zip or a tar, isn't taken: `-d` names a project's folder.

## A thin archive and the fetch step

A thin archive leaves some of its files out and lists each by address, so it stays small: a file at a URL, such as a picture on a publisher's site or a file of a repository at a commit (`https://raw.githubusercontent.com/OWNER/REPO/COMMIT/PATH`, which doesn't change while the repository keeps the commit), or a file of an archive at a URL, a zip or a tar of a book's files published as one. Its manifest gives each with `held: "no"`, its `url`, its `size` and SHA-256 as for any file, and, for a file of an archive, its `member`, its path in that archive. Only a book's content is listed so: a page or a picture, a `files` part's file, an upstream file, or one `project.include` names; never the settings, a sidecar, or a file a setting names (a template, a filter, a font). Since every archive is a bag, `fetch.txt` lists the same files, each by its URL, size, and path, and the bag's manifests give their hashes, so any BagIt tool says the bag is incomplete. A file of an archive is listed there by the archive's URL, which a BagIt tool can't complete, since what it downloads is the whole archive: only TextbookImprover takes the file out of it.

`--check` checks a thin archive as any other, and that `fetch.txt` lists each file as the manifest does, and says it's thin. Extracting one takes `--fetch`:

    python3 bin/unpack-project.py --fetch econ-1.2.tiproj

which says first which hosts it will ask, for how many files and how many bytes, and that each sees this computer's address and when it's asked; then fetches each file it doesn't have already, checks it by the SHA-256 the manifest gives, lays it into the project at its path, and checks the whole project again before putting it in place. A file whose hash differs is never taken, with no way past it, and nothing is extracted: a different file at the same address is a different input. A file of an archive at a URL is checked by its own hash, never the archive's, which a host may make again with different bytes (GitHub's zips of a commit did in January 2023).

What's fetched is kept by its hash in a store, `~/.cache/textbookimprover/fetched/` (under `XDG_CACHE_HOME`), or the folder `--store` names, and never fetched again while the store has it; each copy is checked by its hash again as it's laid out, and one that has changed there is taken out of the store and the fetch stopped.

**The rules,** since the addresses are someone else's to give:

- `https:` alone; `--insecure-urls` takes `http:` too, and a certificate that isn't valid, from the command line only, each file still checked by its hash. Never `ftp:`, `file:`, or `data:`.
- No name or password in an address, no cookie or credential sent, at most five redirects, each held to the same rules.
- No host on a loopback, private, link-local, multicast, or reserved address, such as a cloud's metadata address, `169.254.169.254`: each address its name gives is checked, and again the one it's connected to, before anything is sent. An IPv6 address that carries an IPv4 one is judged by that one: NAT64's prefix `64:ff9b::/96`, which a NAT64 gateway carries to the IPv4 address in its last 32 bits, and the IPv4-mapped and IPv4-compatible forms. 6to4 (`2002::/16`), Teredo (`2001::/32`), and NAT64's prefix for local use (`64:ff9b:1::/48`) are refused. The CNX exercises' fetch and `util/import-files.py` follow the same rule. Through a proxy (`https_proxy`), the proxy looks the name up, and only the addresses it gives here, where it gives any, are checked.
- A file no larger than its size; an archive at a URL at most 4 GB, unpacked under extracting's rules and limits (no `..`, no link, no more than 200,000 files and 16 GB, no member expanding more than 1,000 times); 16 GB fetched in all; a minute's wait for each read, two hours for the whole fetch.
- The download runs in a sandbox of its own: bubblewrap with the machine's network, the system's folders, Python's own library, and TextbookImprover's `lib/` read-only, an empty home folder, and nothing writable but the folder it downloads into; Landlock where bubblewrap doesn't work, the same. Where neither works, the fetch stops unless `--no-sandbox`. Nothing fetched is opened as a file of its kind until a run checks it as it does any source (its first bytes, among the rest).

`--replicate --fetch` replicates a thin archive's build, fetching its files first.

### Where a project's files are fetched from

`project.fetch` in `project.yaml` says where a project's files can be fetched from, one entry for a file or a folder under `src/` or `upstream/`, never a setting or a sidecar:

```yaml
project:
  fetch:
    - path: src/book/media/cover.jpg              # a file at a URL
      url: https://example.org/econ/cover.jpg
    - folder: src/book/media/                     # a folder at a base address
      url: https://example.org/econ/media/
    - folder: src/data/                           # a folder of a zip or tar at a URL
      archive: https://example.org/econ-data-1.2.zip
      within: data/
    - folder: upstream/econ/                      # a folder of a Git repository's commit
      repository: https://github.com/OWNER/REPO.git
      commit: "0123456789abcdef0123456789abcdef01234567"
      within: modules/
```

A file under a folder is at the folder's address with its path below the folder added, percent-encoded; in an archive or a repository, at `within` and its path below the folder. The first entry that covers a file is the one used. A repository is given by its `https:` address and a commit's full hash, 40 or 64 hex digits as `git log` shows it, quoted so that YAML reads it as text; a branch or a tag names whatever it's moved to, so neither is taken. Git follows no redirect here, and GitLab redirects a repository's address without `.git` at its end, so give it with `.git`.

**Packing thin.** `pack-project.py --thin` packs an archive that lists each file `project.fetch` covers by its address, in its manifest and `fetch.txt`, and holds the rest. A file of a repository is listed by the repository's address, its `member`, and the commit. Before writing anything, packing fetches each address, through the store, and compares what it serves with the project's file; one that doesn't serve it stops packing, since the archive would list an address no one could complete it from. `--thin-unchecked` packs without asking, and says so; `--store`, `--insecure-urls`, and `--no-sandbox` are the fetch step's, and need `--thin`.

**Fetching for a project of one's own.** A project kept without some of its files, say in a repository of its own that doesn't hold the pictures, has them fetched by

    python3 bin/fetch-project.py -d econ
    python3 bin/fetch-project.py -d econ --list     # says what it would fetch, and fetches nothing

which says first whom it will ask, as `--fetch` does, then fetches each file the project lacks and lays it in at its path, never over one it has. Each is taken by a hash it already has: the one the manifest at the project's top gives it; an entry's own `sha256`; for an archive's files, the entry's `digest`, the SHA-256 of a line `<sha256>  <path>` for each file below `within`, sorted by path; or for a repository's, its commit. A folder at a base address takes its files' names from the manifest, since a web server lists none. An entry with nothing to check against is fetched once and laid out nowhere: `fetch-project.py` writes `project-fetched.yaml` beside `project.yaml`, the same settings with each such entry's `sha256` or `digest` added, and exits 1; look it over, put it in place of `project.yaml`, and fetch again. What an archive or a repository held is kept in the store by its digest or commit, so a file gone again is laid out from the store without asking the host. It exits 0 when every file is there, 1 when a fetch failed, a proposal was written, or a link stands where the project keeps a folder of its own, and 2 when the settings, the project's folder, or the command line can't be used.

**A part fetched from a repository.** A part's `from` may name a Git repository's address and commit in place of a file:

```yaml
project:
  parts:
    book:
      kind: book
      from:
        address: https://github.com/openstax/osbooks-introduction-sociology.git
        commit: "ab8839c5c5340cb4dffbc310699da450549deb20"
        unpacker: cnx
```

`fetch-project.py` makes a run's checks first, since it's run before one: a project folder from elsewhere, or code that ran in an earlier run's sandbox, could leave a link at `output/work/fetched` or elsewhere under `output/`, and the folder a commit replaces would be the one it leads to. It fetches the commit into `output/work/fetched/book/`, with a record beside it, `output/work/fetched/book.yaml`, naming the address and commit; a later fetch of the same commit asks nothing, and one of another commit replaces it. A run never fetches: it unpacks the part from that folder as it unpacks a part's upstream folder, its unpacker told from the files where `unpacker` isn't given (`cnx` or `jekyll`), and where the folder isn't the commit named, the run stops, naming `fetch-project.py`, unless the part's folder holds its sources already, as one extracted from an archive does.

**A repository** is fetched by Git itself, which has to be installed ([Installation](installation.md#requirements)): the one commit alone (`git fetch --depth 1`), with no tags, by `https:` alone, following no redirect, with no credential asked for or sent, the user's and the system's Git settings not read, and no hook run, in the same sandbox as any download. Its host is checked as any is, by the addresses its name gives, and since Git makes the connection itself, it's held to those addresses (Git's `http.curloptResolve`), so a name whose answer changes after the check can't lead it elsewhere. That needs Git 2.37 or later (Ubuntu 22.04 has 2.34): an older Git fetches without it, and a note says so. Through a proxy, the proxy looks the name up, as above. The address is held to the rule a manifest's are, printable ASCII with a host and no name or password, so a host's name outside ASCII is given in its `xn--` form: Git's libcurl may convert such a name by another rule than the check's lookup, and look the converted name up itself. A folder in a repository (`within`, or a member of a thin archive's) whose name begins with `-` is refused, and Git reads `within` as a path and nothing more. A commit holding a link, a submodule, whose files Git doesn't fetch with it, or Git LFS's pointer to a file kept elsewhere in place of the file is refused, and nothing of it is laid out; a repository that keeps its files in LFS can't be fetched by Git alone. Its files are then written out of Git (`git archive`) and unpacked under extracting's rules and limits, as an archive at a URL is.

**A file in cloud storage** is listed by its `https:` address, as any file is: an object in a public bucket of Amazon S3, or of a service that works as S3 does, has one, and so does each file of an item at the Internet Archive. Where the bucket keeps versions, an address that names the version (S3's `versionId`) goes on naming the same file after the object is replaced. A presigned address, one with a signature in its query, lasts days at most, so it doesn't belong in an archive. Nothing is fetched by S3's own protocol, which a private bucket would need, with credentials an archive mustn't be able to point anywhere.

## Replicating a build

    python3 bin/unpack-project.py --replicate econ-1.2.tiproj            # builds it in a folder deleted after
    python3 bin/unpack-project.py --replicate econ-1.2.tiproj -o again   # builds it in ./again/, and keeps it
    python3 bin/unpack-project.py --replicate econ-1.2.tiproj --differences diffs   # copies of what differs in ./diffs/
    python3 bin/unpack-project.py --replicate --no-active-content econ-1.2.tiproj  # refuses what can run in a browser

builds a project archive again from the build record it holds and says whether each output came out the same. It extracts the archive as extracting does, refusing what extracting refuses, into the folder `-o` names or a new one in the current folder that's deleted after, and runs `convert.py` there with:

- `SOURCE_DATE_EPOCH` set to the moment the record gives, so every date and every member of a zip is what the recorded build wrote;
- the variables that stand for a setting (`OER_MEASURES` and `OER_PDF_VIA`), and `TZ`, as the record gives them, each a short plain value, and unset where it gives none, so your own don't stand in; `REVEALJS_DIR` names a folder an archive doesn't hold, so it's never set, and a replication says so;
- the options of the recorded command line that change what a build writes, or which of it is built, and loosen nothing: `--include-all-html`, `--toc` (only where the outline placed pages, and only naming the outline the archive holds, by its SHA-256), `--linked-documents`, `--strip-active-content`, `--no-active-content`, `--zip`, `--draft`, `--quick`, and `--part`.

An archive may be someone else's, so its record is read as data, never as a command. Every other option it names is left out, and named, without its value: one that loosens what a run may do (`--no-sandbox`, `--allow-read`, `--allow-read-anyway`, `--allow-remote-pictures`, `--sandbox-env`, `--sandbox-read`, `--latexmkrc`), one that changes the project (`--strip-sources`, `--clean`, `--new-version` and its kin), a limit, or a path. A record of a build in which LaTeX read outside the project (`--allow-read`) is refused, since the archive can't hold what it read, as packing refuses one. The run is always in the sandbox ([The sandbox](layout.md#the-sandbox)). What the record says reaches your terminal with its control characters replaced. Since the record's own build may have let a page's script or a file's through, `--no-active-content` adds that option to the build, which then refuses a book whose pages, files, or template hold what can run in a reader's browser, as `convert.py --no-active-content` does; it changes nothing a build writes, so the outputs are compared as before. Where the record's build was made with `--strip-active-content`, which took such things out, it isn't added, and a replication says so. A moment the record gives that a run doesn't take (past 99999999999, or not digits alone) is passed over, and the build is dated now.

A build made before the project was first packed had no manifest at its top, and the colophon says whether there was one, so where the record says there was none, the archive's manifest is set aside while it's built again, and put back after. An archive packed with `--toc-stub` is built from its stub, which orders the pages as the outline did.

It then says how the software differs from what the record names (TextbookImprover, Python and its packages, the HTML parser, the programs, Pandoc's data files, and LaTeX), value by value, and compares each output's SHA-256 with the record's: those that differ, those not built again, and those built that the record doesn't list. The run's reports, in `output/reports/`, say how a run went, the checkers' versions among it, so they're counted and not compared. It exits 0 when every other output came out the same, 1 when one differs or wasn't built, and 2 when the build couldn't be made again: an archive with no record (one packed without a build, or whose build failed), one that isn't valid, a record of a build that read outside the project, or a run that failed. A replication needs what building the book needs: Pandoc, and LaTeX for a PDF, at the versions the record names for the same bytes.

An archive with outputs holds the outputs themselves, not only their hashes, so a replication of one sets them aside while it builds and then leaves the archive's copy and the rebuilt copy of each output that differs, or wasn't built again, in a folder of their own: `<archive>-differences/` in the current folder, or the one `--differences` names, with `archived/` and `rebuilt/` in it, each at the output's path below `output/`. `util/compare-output.py` says how two pages differ by what carries meaning rather than byte for byte. A folder of that name that's there already stops the replication before anything is built. Where the software differs from the record's, the colophon, which names it, differs too: a page that's the colophon's, and an EPUB whose only differing members are the colophon's page, are named as differing only there, and don't count as differing, so what differs besides is what the new software changed. A PDF and a Word file hold the colophon among their other pages, so they aren't set aside. This is the way to try a new release of Pandoc or TextbookImprover against an old archive.

## Comparing two versions

    python3 bin/compare-projects.py econ-1.2.tiproj econ-1.3.tiproj
    python3 bin/compare-projects.py econ-1.2.tiproj ~/books/econ            # an archive and a folder
    python3 bin/compare-projects.py --report changes.csv econ-1.2.tiproj econ-1.3.tiproj
    python3 bin/compare-projects.py --diff src/book/ch1.md econ-1.2.tiproj econ-1.3.tiproj

says what differs between two versions of a project: two archives, an archive and a project's folder, or two folders. It first names the release each holds and how the two are related, by their lineage: one came from the other (a revision of it, an adaptation of it, or several steps, each named), both came from a third release, or neither lineage says. A folder is seen as packing would see it, its manifest made as it is now and its lineage from the manifest at its top, so a folder changed since it was packed or extracted is said to be, and only what TextbookImprover reads of it counts: a stray file or `output/` isn't compared.

Then each file that differs, by its path, among the inputs, the parts of files, the files `project.include` names, and an archive's outputs, with its role and part: added, removed, or changed. A file read as text is compared by its text, so one whose line ends or byte-order mark alone changed is said to differ only so. Inside a changed file:

- **A sidecar,** row by row, each row known by its key: the first column (an image's path, a table's key, a link's address), or the first three in `math-keep.csv` and the first four in `page-names.csv`. A row added, removed, or changed, and a changed row's columns, each with its value before and after; rows that share a key are compared together. A header row repeated partway, as appending a report leaves one, isn't a row.
- **A settings file,** key by key, a mapping's keys as dotted names (`project.title`, `html.css`), and a list, `contents` among them, as one value. A `project:` or `defaults:` block with nothing in it is no block, as a run reads it, so emptying one isn't a difference; a target's or a package's empty block still names it, and is. Merging reads settings the same way.
- **Other text,** by how many lines were added and removed, a line counted as added where the new text has it more often than the old, so a line moved counts as neither; `--diff` and the file's path shows the lines, as `diff -u` would, for a file of up to 5,000 lines, since lining up longer ones can take minutes.
- **Anything else,** by its size and hash. So is a file an archive records and doesn't hold, an upstream file packed without `--with-upstream`.

Two archives' build records and outlines are compared by their hashes, an archive with outputs' outputs as files. `--report` writes every difference to a CSV, a row each, with its path, role, part, what changed, the row's key or the setting's name, the column, and the value before and after, each cell a spreadsheet would take for a formula written with an apostrophe before it ([Sidecars](sidecars.md#sidecar-files)). It exits 0 when nothing differs, 1 when something does, and 2 when one side can't be compared.

Either side may be someone else's. An archive is unpacked and checked as `unpack-project.py --check` checks it, and one that isn't valid is refused, naming what's wrong, with nothing compared; a folder one of whose own folders is a link (`src/` or a part's, `sidecars/`, `upstream/`) is refused as a run refuses it, so that nothing is listed from wherever the link leads, and a file that is a link is compared by where it points and never copied into a merge; nothing in it is run, and nothing it names is opened but the files it holds. A settings file is read as the manifest is, with no YAML anchor or alias, and one that can't be is compared by its lines. A file over 8 MB and a sidecar of more than 200,000 rows are compared by their hashes alone. What reaches your terminal has its control characters written as escapes; the report holds each value as it is, cut at 2,000 characters.

## Merging two versions

    python3 bin/compare-projects.py --merge ~/books/econ econ-1.3.tiproj --base econ-1.2.tiproj -o econ-merged
    python3 bin/compare-projects.py --merge ~/books/econ econ-1.3.tiproj -o econ-merged    # without BASE

merges two versions of a project into a new folder: the first, OURS, is yours, the one kept where the two conflict; the second, THEIRS, is merged into it; and `--base` names the release both came from, an archive or a folder, against which each change is told apart. Each may be an archive or a project's folder, seen by its manifest as comparing sees it. Nothing given is changed: the merge is written into the folder `-o` names, which mustn't be there or must be empty, and outside the sides.

Each file, by its path, among the inputs, the parts of files, the files `project.include` names, and the upstream files:

- **The same on both sides, or changed on one side alone** (added, changed, or removed) is taken from the side that changed it. A settings file THEIRS changed keeps OURS' `project.identifier`, `version`, `title`, and `based_on`, which name what the merged project is.
- **Changed on both sides** is merged inside where its kind allows: a sidecar row by row, each row known by its key as comparing knows it; a settings file key by key, spliced into OURS' text so its comments stay, those four settings always OURS'; other text by lines, three ways, as `diff3` and `git merge-file` merge, for a file of up to 5,000 lines. Where one side changed a row, a setting, or a stretch of lines and the other didn't, the change is taken; where both changed it alike, it's taken once.
- **A conflict**, a row, setting, or stretch of lines both sides changed differently, keeps OURS' side in place, and so does a Word file, a picture, or any file merged only as a whole that both changed, or one changed on one side and removed on the other. Nothing is marked in a source, since a run would build the markers into the book. The merged folder's `merge/` holds THEIRS' copy of each file with a conflict, and BASE's, and `merge/conflicts.csv` a row for each conflict, with its file, its row's key, setting, or lines, and each side's value; no run reads `merge/`, and packing doesn't hold it. Settle each, then delete `merge/`. It exits 0 where nothing conflicts and 1 where something does.

**The merged folder's manifest** is OURS', so a run there finds inputs that aren't the release it names and stops until you give the project a new version (`convert.py --new-version`), as for any change. **An adaptation pulling in a new release of its original** (BASE the original's release the adaptation was made from, OURS the adaptation, THEIRS the original's newer release) has its `based_on` entry for BASE's release made THEIRS', its version, title, and inputs digest, so the verso and the crate credit the release it now follows. A file a side records without holding it, an upstream file packed without `--with-upstream` or one a thin archive lists by URL, is taken from another side that holds the same file, by its hash; one no side holds isn't written, and the merge says so (a thin archive extracted with `--fetch` holds its files).

**Without `--base`,** nothing says which side changed what: a file, row, or setting only one side has is taken as added, never as removed by the other, so something one side deleted comes back; one both have that differs is a conflict; and text isn't merged by lines. The merge says it was made so. Where a folder given as OURS or THEIRS has a manifest at its top naming a release the other side came from too, as a folder extracted from that release does, its hashes say which side changed each file, so only a file both changed is merged two ways.

**What it refuses,** exit 2, writing nothing: two sides given by one path, which is a slip; an `-o` that isn't an empty folder, or that lies inside a side; and a merged project that would hold a `merge/` of its own where there's a conflict to put there. Two sides that hold the same files aren't a slip: where OURS holds what BASE does, the merged folder is THEIRS as it is, its manifest too; where THEIRS does, or the two hold the same, it's OURS; and the merge says which.

## Importing pages from another book

    python3 bin/import-pages.py econ-3e.tiproj -d mybook --prefix econ --pages ch03 ch04
    python3 bin/import-pages.py econ-3e.tiproj -d mybook --prefix econ --pages-from pages.txt
    grep supply pages.txt | python3 bin/import-pages.py ../econ -d mybook --prefix econ --pages-from -

takes chosen pages of another book into a part of your project, the book `-d` names (the current folder when left out), so that a remix of several books is an ordinary book of one folder. The other book is a project archive or a project's folder, someone else's, opened as comparing opens a side: an archive checked and extracted as `unpack-project.py` extracts one, into a folder of its own that's removed after (`--fetch`, with `--store`, `--insecure-urls`, and `--no-sandbox`, completes a thin one first, as `unpack-project.py --fetch` does), and a folder refused where `src/` or a part's folder in it is a link.

**Which pages:** `--from-part` names the other book's part the pages come from, and `--part` your part they go into, `book` for both when left out; both must be a book's. `--pages` names pages by their names (`ch03`), their files' (`ch03.md`), or a pattern (`ch03-*`, quoted so the shell leaves it alone); `--pages-from FILE` reads more from a file, one a line, blank lines and lines beginning with `#` passed over, and `--pages-from -` reads them from standard input. The two combine. With neither, every page of the part comes in. A name that chooses no page stops the import, naming each such name. A page's variants (`ch03.instructors.md`) come with it.

**Names:** every imported page is named with the prefix (`ch03` is `econ-ch03`, its variant `econ-ch03.instructors`), and every file a page names goes under a folder named for it, at its own path (`media/fig1.png` is `econ/media/fig1.png`), so nothing lands beside your own files or takes a name one of them has. A prefix is a lowercase letter, then lowercase letters and digits with single hyphens between them, 40 characters at most. The import stops where your part already holds a page or anything else named with it.

**References:** each imported page's references are rewritten as it's copied: a picture's or another file's to its new place, a link to another imported page to its new name, a fragment or a query kept, and a link to a page not imported made its words, since the page it led to isn't in your book. An address (`https:`, `mailto:`) is left as it is. A Word page carries its pictures inside it, so only its links are rewritten. Each file a page names comes byte for byte, and the files those files name too (a stylesheet's pictures, an SVG's), with their own references as they are, since the files move together. Each page is read with Pandoc before and after, and the page as read after must be the page as read before with only those references changed; anything else refuses it. A Markdown, HTML, or Word page is imported, and a pass-through page; a LaTeX or an AsciiDoc page, whose `\input` and `include::` make it several files, is refused, and so is a page whose front matter names a file. **Raw LaTeX** in a page, a block or an inline, its front matter's `header-includes` among them, is refused unless `--keep-raw-latex` keeps it, each block listed in the report: a PDF's build runs it, and it could read your own files there, your instructors' variants or notes, and print them, which no check can rule out, since TeX can build a command's name as it runs. Even with it, raw LaTeX or a formula holding a command that reads a file or builds one (`\input`, `\VerbatimInput`, `\csname`, `\catcode`, `\directlua`, and the like) is refused.

**What it refuses,** naming each page or file and writing nothing: a reference leading out of the part's folder (`../`, a full path, `file:`), or to a file that isn't there or is a link; a file whose own references name a page or lead out of the part; a page whose references can't all be rewritten exactly, such as a reference-style link to a page not imported (edit it in the other book, or leave the page out); and, with `--no-active-content`, a page holding what can run in a reader's browser, or a file copied with the pages that does (an SVG, a PDF, a file served as a page, an Office file, checked as a build checks a target's files), which is otherwise imported, named with a warning, and listed in the report. Your project is checked as a run checks it before it writes.

**Sidecars:** the other book's rows for the imported pages are appended to your part's sidecars, keyed for their new names: `image-alt.csv` by the picture's new path, `table-captions.csv` by the page's new name and the table's label (`econ-ch03#Table 3.1`), which describes that page's table and no other of the same label, `languages.csv`, `page-names.csv`, `math-keep.csv`, and `table-headers.csv` by the page's new name. A row keyed by content, a bare link's address or a table's cells, is appended only where your sidecar has no row of that key; where it has one, yours is kept, and the report names the other. Nothing of yours is written over.

**A NoDerivatives book**, or pages its `licenses` entries put under one, is an adaptation once its pages are in your book, which the license doesn't allow to be shared, except by the work's copyright holder, whom the license doesn't bind. So such pages come in only where they're the holder's own (a reading of the licenses, not legal advice):

- **where its rights holders are yours**, as both books' settings give them: the copyright's holders (`copyright: {holder: ...}`), or else the authors, or else the publisher; a `licenses` entry's author for its pages. Each of its holders must be among yours, matched by ORCID iD or ROR ID where both give one, and otherwise by name, case, accents, punctuation, and order aside, so "Szarka, Robert" is "Robert Szarka", but "R. Szarka" isn't. The import says so, and records "Adapted by its copyright holder, Robert Szarka." as the pages' `permission`;
- **where you say so**: `--holder NAME`, the copyright holder you are or act for, which records "Adapted by its copyright holder, NAME."; or `--permission TEXT`, or `--permission-file FILE`, the holder's permission as it should be printed ("Used with permission of OpenStax, granted 2026-11-30."). Nothing checks either against anything but your word, and your book prints it.

Otherwise the import stops, naming both books' holders, authors, and licenses as it reads them, so that one holder written two ways shows; a page whose `licenses` entry's holder isn't yours is refused by name. The pages keep the other book's license unless **`--relicense LICENSE`** gives the one they take in your book, which needs `--holder` or `--permission`, since a license is its holder's to change; `--holder` then records "Relicensed by its copyright holder, NAME." The statement goes into the other book's `based_on` entry and the pages' `licenses` entry as `permission`, and the verso, the pages' credit, the EPUB, the crate, and the cartridge print it ([The book's rights](configuration.md#the-books-rights)). The same rule holds for a ShareAlike book, whose note is left out where the pages are the holder's own or a permission is given, and for `convert.py --new-adapter` ([A new version, or an adaptation](layout.md#a-new-version-or-an-adaptation)).

**Settings** aren't changed: `project-imported.yaml` beside `project.yaml` is it with the other book in `based_on` (from its manifest, its inputs digest with it, through the checks `based_on` gets), the pages as a group titled with its title at the end of `contents` where your contents are declared, and a `licenses` entry for them where their license isn't yours or a permission is stated, with it, the other book's own `licenses` entries for them renamed too; your comments are kept. Look it over and put it in place of `project.yaml`. A ShareAlike license that isn't yours is noted, as a run notes it.

**Pandoc reads the other book's pages as a run's programs run:** a copy of each page in a folder of its own, in a sandbox that shows Pandoc that folder alone besides the system's, its own, and the run's Markdown reader, with no network (bubblewrap, or else Landlock, as the fetch step's downloads are kept apart; `--no-sandbox` reads without one where neither can be had), and under the limits `convert.py` gives its programs (`--max-memory`, `--max-time`, `--max-file-size`, `--max-processes`), which `import-pages.py` takes for itself too. A Word page's zip is held to a bag's limits before Pandoc reads it, and an import to 4 GB of pages and files in all.

`--list` says what would be done and writes nothing. Otherwise `output/reports/<part>/import-pages.csv` lists each page imported, each reference rewritten, each link made its words, each file copied, each sidecar row added or kept as it was, and what can run in a reader's browser. Nothing is written until every page, file, and path has been checked, the paths as `lib/renaming.py` checks them. It exits 0 when the pages were imported (or, with `--list`, could be), 1 when anything was refused, and 2 when the command line, a project, or a part can't be used.

## Not built yet

- Pages imported from several books at once, and from a part that's slides.
- `ftp:` addresses, with `--insecure-urls`.
- A part's upstream file packed in place of the part's folder where the folder is what the file unpacks to.
- A signature over the bag.

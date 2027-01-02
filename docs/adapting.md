# Revising and adapting a book

A book made with TextbookImprover can go on changing after its first release: its author corrects it and releases a new version, and someone else adapts it for their own course, campus, or readers, and later takes in the original's next release. This page follows one small book through each of those steps, one command at a time, with what each command prints and what the outputs say afterward. The reference for each option is [A new version, or an adaptation](layout.md#a-new-version-or-an-adaptation); for `project.based_on`, it's [Describe the book](describing-the-book.md#copyright-license-and-publication-date); and for packing, comparing, and merging, [Project archives](archives.md).

## A book's name and its releases

A book is known by two settings in `project.yaml`. `project.identifier` names the book for as long as it exists: an LMS recognizes a re-imported cartridge as the same course by it, so a new release under the same identifier updates the course in place rather than adding a second copy, and it's the identifier an EPUB gives itself. `project.version` names a release, and can have as many parts as you like (`1.2`, `2026.1`, `1.2.3`).

Packing a project (`pack-project.py`) records which files make up the release, by their hashes, in `ti-archive.yaml` at the project's top ([The manifest](layout.md#the-manifest)). From then on, each run compares the project with that record before building anything:

- **The same files** are the release, built again.
- **Changed files under a new version** are a revision, and **under a new identifier** an adaptation (or a new work, where `based_on` says so). The run builds, and says which.
- **Changed files under the same identifier and version** stop the run, since one release would then name two different books. The stop says how to go on.

`--draft` builds anyway, marking the outputs as a draft rather than a release, for checking work in progress without deciding yet what it is. A project with no `ti-archive.yaml`, never packed or extracted from an archive, has nothing to compare with, and builds.

## The book

Robert Szarka's _Principles of Economics_ is a project in `~/books/econ`, with three Markdown pages in `src/book/`, a verso (the copyright page), and a colophon. Its `project.yaml`:

```yaml
# Principles of Economics: settings for TextbookImprover.
project:
  identifier: org.szarka.econ   # keep for the life of the book
  version: "1.2"
  title: Principles of Economics
  language: en
  authors: [Robert Szarka]
  publisher: Shepherd University
  copyright: © 2024 Robert Szarka
  license: CC-BY-NC-4.0
  keywords: [economics, microeconomics]
  contents:
    - generate: verso
    - about
    - 01-big-picture
    - 02-markets   # rewritten for 1.2
    - generate: colophon
```

Its `conversion.yaml` builds HTML pages and an EPUB, and the cartridge is made from the pages. Its `packaging.yaml` still sets the cartridge's version and date itself, as books set up before `project.version` did:

```yaml
defaults:
  version: "1.2"        # bump for each release
  modified: 2026-11-01
```

Once version 1.2 builds as it should, Robert packs it:

```bash
cd ~/books/econ
python3 $T/bin/convert.py
python3 $T/bin/pack-project.py
```

```
NOTE: It holds the build's record, output/ti-build.yaml, as a copy made to travel.
Packed 6 file(s) of org.szarka.econ version 1.2 into output/archives/econ-1.2.tiproj (9.1 KB); ti-archive.yaml at the project's top records them.
```

The archive, `econ-1.2.tiproj`, is what he shares: it holds the sources, the settings, and the sidecars, so anyone can build the book from it, check it, or adapt it ([Project archives](archives.md)).

## A new version of your own book

Robert adds a sentence to the chapter on markets and runs `convert.py` again. The run stops before building anything:

```
The book's inputs have changed since org.szarka.econ version 1.2 was recorded in ti-archive.yaml (1 file(s): src/book/02-markets.md; all of them in output/reports/archive-changes.csv).
If this is your book, run again with --new-version to make it version 1.3, which writes the settings for it to project-revised.yaml for you to copy in.
If you're adapting someone else's book, run again with your name as its adapter:
    --new-adapter "Your Name" [--publisher "Your Institution"]
or, if your changes make it a new work of your own, with --new-author instead; either writes project-adapted.yaml, with an identifier of its own and the original in project.based_on.
To build it anyway, not as a release, run again with --draft. Nothing was built.
```

It's his book, so:

```bash
python3 $T/bin/convert.py --new-version
```

```
Wrote project-revised.yaml and packaging-revised.yaml, which make this version 1.3 of org.szarka.econ (was 1.2). packaging.yaml's modified and version are taken out, and now follow project.version and the run's day. Check them, replace each file with its proposal (copy or rename), and run again. Nothing was built.
```

`project-revised.yaml` differs from `project.yaml` in one line, `version: "1.3"`, with every comment kept. `packaging-revised.yaml` leaves out the cartridge's own version and date, which would otherwise contradict the new version. Nothing TextbookImprover proposes is put in place for you: read each proposal, then copy or rename it over the file it replaces.

```bash
mv project-revised.yaml project.yaml
mv packaging-revised.yaml packaging.yaml
python3 $T/bin/convert.py
```

```
NOTE: ti-archive.yaml records org.szarka.econ version 1.2; this is version 1.3, so it's built as a revision of it.
```

The identifier hasn't changed, so the cartridge's folder and the EPUB's identifier haven't either, and re-importing the cartridge updates the course in place. The verso, the colophon, and the cartridge's description say 1.3. Until Robert packs 1.3, the record at the top is still 1.2's, so he can go on changing 1.3 without another stop. Packing it records 1.3 as a revision of 1.2, and from then on a change under 1.3 stops the run as before.

Without a version, `--new-version` raises the last number: 1.2 becomes 1.3, 1.2.3 becomes 1.2.4, and 1.9 becomes 1.10. To choose the version yourself, give it: `--new-version 2.0`. A version the record already names is refused.

## Adapting someone else's book

Pat Adapter teaches at Example College and wants Robert's book with examples from Pat's own campus. Pat extracts the archive Robert shared:

```bash
python3 $T/bin/unpack-project.py econ-1.2.tiproj -o econ-example
```

```
econ-1.2.tiproj is a valid project archive of org.szarka.econ version 1.2, 6 file(s).
Extracted into econ-example/, the project as it was packed: python3 bin/convert.py -d econ-example builds it.
```

The archive is checked before anything is written, each file against its hash, and an archive that isn't valid is refused ([Extracting an archive](archives.md#extracting-an-archive)). Built as it is, the folder makes Robert's release 1.2, unchanged. Pat rewrites a paragraph of `02-markets.md`, and the next run stops with the message above. Had Pat first changed the publisher or the authors in `project.yaml`, the stop would have said so and put the advice for an adapter first, since that's what such a change most often means. Pat isn't Robert, so it's Pat's adaptation:

```bash
cd econ-example
python3 $T/bin/convert.py --new-adapter "Pat Adapter" --publisher "Example College"
```

```
Wrote project-adapted.yaml and packaging-adapted.yaml, which make this book an adaptation of org.szarka.econ version 1.2:
  identifier  i6f1f25ee386f4cdd8149d1291b127025 (generated; yours to change)
  version     1.0
  authors     Robert Szarka, as before
  adapters    Pat Adapter
  publisher   Example College
  copyright   © 2026 Pat Adapter (yours to change)
  license     CC-BY-NC-4.0, the original's
packaging.yaml's modified and version taken out. Say what you changed in based_on's changes, for the verso. Check them, replace each file with its proposal (copy or rename), and run again. Nothing was built.
```

The proposed `project-adapted.yaml`:

```yaml
# Principles of Economics: settings for TextbookImprover.
project:
  identifier: i6f1f25ee386f4cdd8149d1291b127025   # keep for the life of the book
  version: "1.0"
  title: Principles of Economics
  language: en
  authors: [Robert Szarka]
  adapters: [Pat Adapter]
  publisher: Example College
  copyright: © 2026 Pat Adapter
  license: CC-BY-NC-4.0
  based_on:
    - title: Principles of Economics
      identifier: org.szarka.econ
      version: '1.2'
      license: CC-BY-NC-4.0
      authors:
      - Robert Szarka
      publisher: Shepherd University
      copyright: © 2024 Robert Szarka
      inputs: sha256:4eaae8c7e2714a99f6cc9e874905b16746f21556cfc87a1b2054ae9a09971038
  keywords: [economics, microeconomics]
  contents:
    - generate: verso
    - about
    - 01-big-picture
    - 02-markets   # rewritten for 1.2
    - generate: colophon
```

What changed, and why:

- **`identifier`** is new, since Pat's book isn't Robert's: an LMS would otherwise take Pat's cartridge for an update of Robert's course. The generated one (an `i` and a UUID's digits) is unique but unmemorable, so replace it with one of your own that no other book uses, such as a reversed domain name: `edu.example.econ`. Choose it before the first release, since changing it later makes the book a different one to every LMS and reading system that has it.
- **`version`** starts again at 1.0, or at the version given with `--new-version V`.
- **The people:** Robert stays the author and Pat is added as the adapter (`--editor NAME` adds an editor too).
- **`publisher`** is the one given, or none: Shepherd University didn't publish Pat's book.
- **`copyright`** names Pat and this year, for Pat to change if someone else, such as an employer, holds it.
- **`license`** stays the original's ([Licenses that limit adapting](#licenses-that-limit-adapting)).
- **`based_on`** describes the original as its record gives it, with the digest of its files, which later lets `compare-projects.py` find what Pat's book and Robert's have in common.
- **Taken out**, since they'd name the original: a DOI, ISBNs, the book's address, its contact, and its release date.

Every comment is kept, including one that no longer fits: `# rewritten for 1.2` describes Robert's release, not Pat's. The message lists what the proposal can't decide and may still name the original, where the settings have any: an edition's or a part's own identifier, ISBNs, and DOI, and the funders and series.

Pat sets the identifier to `edu.example.econ` and says what changed, which the verso prints after the credit:

```yaml
  based_on:
    - title: Principles of Economics
      ...
      changes: Chapter 2's examples rewritten for Example College.
```

Then Pat puts the proposals in place and builds:

```bash
mv project-adapted.yaml project.yaml
mv packaging-adapted.yaml packaging.yaml
python3 $T/bin/convert.py
```

```
NOTE: ti-archive.yaml records org.szarka.econ version 1.2; this is edu.example.econ version 1.0, so it's built as an adaptation of it.
```

The verso reads, each license's name linked to its deed:

> _Principles of Economics_, version 1.0
>
> By Robert Szarka.
>
> Adapted by Pat Adapter.
>
> Published by Example College.
>
> © 2026 Pat Adapter. Licensed under Creative Commons Attribution-NonCommercial 4.0 International.
>
> Adapted from _Principles of Economics_, version 1.2, by Robert Szarka, published by Shepherd University, © 2024 Robert Szarka, used under CC BY-NC 4.0. Chapter 2's examples rewritten for Example College.
>
> To reuse this book, credit it as: _Principles of Economics_, version 1.0, by Robert Szarka, adapted by Pat Adapter, licensed under CC BY-NC 4.0.

The "Adapted from" sentence gives the title, author, source, and license of the original, the parts Creative Commons [asks a reuser to give](https://wiki.creativecommons.org/wiki/Recommended_practices_for_attribution). The EPUB's rights (`dc:rights`) carry the same credit, and its package credits both people, each in their [MARC relator](https://www.loc.gov/marc/relators/relaterm.html) role:

```xml
<dc:identifier id="epub-id-1">edu.example.econ</dc:identifier>
<dc:creator id="epub-creator-1">Robert Szarka</dc:creator>
<meta refines="#epub-creator-1" property="role" scheme="marc:relators">aut</meta>
<dc:creator id="epub-creator-2">Pat Adapter</dc:creator>
<meta refines="#epub-creator-2" property="role" scheme="marc:relators">adp</meta>
<dc:publisher>Example College</dc:publisher>
```

The cartridge's manifest names the original in a `relation` of the kind `isbasedon`, with the credit as its description, and the project's crate (`ro-crate-metadata.json`, in an archive) names it as what the book `isBasedOn`. [Metadata](metadata.md#what-each-output-records) lists everything each output records.

### Which credit is yours

How an adapter is credited is the adapter's decision, not TextbookImprover's. Four choices, from most to least change:

- **As an author, for a new work** (`--new-author`). Where the changes make the book a new work of your own (restructured, largely rewritten, perhaps for a different audience), you're its author, and the original is credited as the work yours is based on. [Below](#a-new-work-based-on-a-book).
- **As an adapter** (`--new-adapter`), the usual case: the original's authors stay the authors, and you're credited as having adapted their book, as Pat is above.
- **As an editor.** Where you selected, arranged, or corrected rather than rewrote, run `--new-adapter`, then move your name in the proposal from `adapters` to `editors`. The verso says "Edited by", and the EPUB gives the role `edt`.
- **As a contributor in another role.** Run `--new-adapter`, then replace your `adapters` entry with a contributor in the role that describes what you did, by a MARC relator's term or code:

  ```yaml
    contributors:
      - name: Pat Adapter
        role: compiler
  ```

  The verso then says "Compiler: Pat Adapter.", and the EPUB lists Pat as a `dc:contributor` with the role `com`.

The last two still go through `--new-adapter` because even a lightly changed copy is a different book from the original: it needs an identifier of its own, and the original needs crediting in `based_on`. Changing the identifier by hand builds too, as an adaptation, but the verso credits no original until `based_on` names one, and packing warns of that.

### A new work based on a book

Sam Writer turns Robert's book into one for nursing students, with a new title. Starting from the same archive:

```bash
python3 $T/bin/convert.py --new-author "Sam Writer" --title "Economics for the Health Professions"
```

```
Wrote project-adapted.yaml and packaging-adapted.yaml, which make this book a new work based on org.szarka.econ version 1.2:
  identifier  iddc7e8d6ce3a4dcb854ff80ce413c151 (generated; yours to change)
  version     1.0
  authors     Sam Writer
  publisher   none (give --publisher to set one)
  copyright   © 2026 Sam Writer (yours to change)
  license     CC-BY-NC-4.0, the original's
  title       Economics for the Health Professions
packaging.yaml's modified and version taken out. Say what you changed in based_on's changes, for the verso. Check them, replace each file with its proposal (copy or rename), and run again. Nothing was built.
```

Sam is now the only author, any adapters are gone, and the `based_on` entry says `relation: new-work`. Built, the verso says "Based on" where Pat's says "Adapted from":

> Based on _Principles of Economics_, version 1.2, by Robert Szarka, published by Shepherd University, © 2024 Robert Szarka, used under CC BY-NC 4.0.

and the EPUB credits Robert as the antecedent (`ant`), a contributor rather than a creator:

```xml
<dc:creator id="epub-creator-1">Sam Writer</dc:creator>
<meta refines="#epub-creator-1" property="role" scheme="marc:relators">aut</meta>
<dc:contributor id="epub-contributor-1">Robert Szarka</dc:contributor>
<meta refines="#epub-contributor-1" property="role" scheme="marc:relators">ant</meta>
```

### An original without a record

A publisher's Word files, or a book unpacked from an LMS or the web, come with no `ti-archive.yaml`. `--new-adapter` and `--new-author` work there too, describing the original from `project.yaml` as it is, so first make it describe the original: its identifier (the publisher's own where it has one), title, authors, license, and address. For an OpenStax book:

```yaml
project:
  identifier: org.openstax.econ3e
  title: Principles of Economics 3e
  authors: [OpenStax]
  license: CC-BY-4.0
  url: https://openstax.org/details/books/principles-economics-3e
```

Then `--new-adapter` proposes the adaptation as above, with the original's address in `based_on` and taken out of the book's own settings. Its message ends: "With no manifest, the original is described by the settings as they are now, and has no inputs digest: check it." Nothing is read from the sources' own properties, so what the settings don't say, the credit leaves out.

You can also write `based_on` by hand, before or after the first run, with what you know of the original: an entry needs only its `title`, and takes the original's `version`, `authors`, `publisher`, `copyright`, `license`, `doi`, `url`, and `changes` ([Describe the book](describing-the-book.md#copyright-license-and-publication-date)). A book adapted from several originals has an entry for each.

### Licenses that limit adapting

Some licenses limit what an adaptation may do, and the flags apply them as TextbookImprover reads them. This is a reading of the licenses, not legal advice.

- **ShareAlike** (`CC-BY-SA-4.0`, say) asks an adaptation to carry the same license or a compatible one. The proposal keeps the original's license, and a run warns where the book's license isn't the original's. Either may be given by its identifier or as people write it: `CC BY-SA 4.0` is `CC-BY-SA-4.0`.
- **NoDerivatives** (`CC-BY-ND-4.0`, however the original writes it) allows no adaptation to be shared, so `--new-adapter` and `--new-author` stop, naming the original's copyright holders and license, unless the adaptation is the holder's own. That's so where each of the original's rights holders (its copyright's holder, where its `copyright` gives one, or else its authors, or else its publisher) is among the names given to `--new-adapter` or `--new-author`, compared by ORCID iD or ROR ID or else by name (so "Szarka, Robert" is "Robert Szarka"); or where you say so, with `--holder NAME`, the holder you are or act for, or `--permission TEXT` (or `--permission-file FILE`), the holder's permission, worded as the verso should print it.
- **Another license** for the adaptation, `--relicense LICENSE`, needs `--holder` or `--permission`, since a license is its holder's to change.

What `--holder` and `--permission` say is recorded in `based_on` as the entry's `permission`, and the verso prints it after the credit, which then says the original was "originally under" its license. Nothing checks it against anything but your word.

## Taking in the original's next release

Robert later packs version 1.3, with a new sentence in the same chapter Pat rewrote. Pat has packed Pat's own 1.0. Two comparisons show who changed what since Robert's 1.2, the release Pat started from:

```bash
python3 $T/bin/compare-projects.py econ-1.2.tiproj econ-example     # what Pat changed
python3 $T/bin/compare-projects.py econ-1.2.tiproj econ-1.3.tiproj  # what Robert changed
```

```
econ-1.2.tiproj: an archive, org.szarka.econ version 1.2, released 2026-12-02
econ-example: a project's folder, edu.example.econ version 1.0, released 2026-12-02
econ-example came from econ-1.2.tiproj: an adaptation of it.
...
  changed  project.yaml (settings): 6 change(s) inside it
      project.identifier: "org.szarka.econ" → "edu.example.econ"
      ...
  changed  src/book/02-markets.md (source, book): 1 line(s) added, 1 removed
```

Each comparison names how the two are related, then each file that differs, a settings file setting by setting and a sidecar row by row; `--diff src/book/02-markets.md` shows a page's lines ([Comparing two versions](archives.md#comparing-two-versions)).

To take Robert's changes into Pat's book, merge 1.3 into it, with 1.2 as the release both came from:

```bash
python3 $T/bin/compare-projects.py --merge econ-example econ-1.3.tiproj --base econ-1.2.tiproj -o econ-example-merged
```

```
Merged into /home/pat/books/econ-example-merged.
project.based_on now names org.szarka.econ version 1.3 in place of org.szarka.econ version 1.2, with its inputs digest.
Files: 2 merged inside.
1 conflict(s), OURS' side kept for each; THEIRS' copies are in merge/theirs/ and BASE's in merge/base/, and every conflict in merge/conflicts.csv:
  src/book/02-markets.md lines line 3
Settle each, then delete merge/.
```

Nothing given is changed; the merge is a new folder. A change only one side made is taken from that side. Pat's identifier, version, title, and `based_on` are always kept, but `based_on` now names Robert's 1.3, so the verso will credit the release Pat's book now follows. Where both sides changed the same lines, as here, Pat's side is kept and the conflict listed. Pat opens `merge/theirs/src/book/02-markets.md` beside the merged page, writes the paragraph to hold both changes, and deletes `merge/`. A conflicting line is never marked in the page itself, since a run would build the markers into the book ([Merging two versions](archives.md#merging-two-versions)).

The merged folder's record is still Pat's 1.0, so its first run stops, and Pat makes the next release:

```bash
cd econ-example-merged
python3 $T/bin/convert.py --new-version
mv project-revised.yaml project.yaml
python3 $T/bin/convert.py
python3 $T/bin/pack-project.py
```

Version 1.1's verso says "Adapted from _Principles of Economics_, version 1.3", and its record lists Pat's 1.0, Robert's 1.2, and Robert's 1.3 among the releases it came from.

## Adapting an adaptation

Pat's archive can be adapted in turn, the same way. Kim Second's adaptation of Pat's 1.0 credits Kim as its adapter, and its `based_on` entry describes Pat's book with Robert's inside it, so its verso gives the chain:

> Adapted from _Principles of Economics_, version 1.0, by Robert Szarka, adapted by Pat Adapter, published by Example College, © 2026 Pat Adapter, used under CC BY-NC 4.0; itself adapted from _Principles of Economics_, version 1.2, by Robert Szarka, published by Shepherd University, © 2024 Robert Szarka, used under CC BY-NC 4.0.

A chain can be up to eight deep.

To take only some pages of another book into yours, rather than the whole book, use `import-pages.py`, which proposes the other book in `based_on` the same way ([Importing pages from another book](archives.md#importing-pages-from-another-book)).

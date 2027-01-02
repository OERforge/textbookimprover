# Project settings

Settings that describe the book rather than any one rendering or package of it, under `project:` in `project.yaml`, which both halves of the pipeline read. A run writes `project-sample.yaml` with every one and its description when nothing names the book, and so does `python3 $T/bin/build-cartridge.py -d . --init` when nothing names the book and no run has written one: edit it and rename it to `project.yaml` (`T` is the directory you cloned the tools into). [Configuration](configuration.md#samples) has the other two samples. [`samples/project.yaml`](samples/project.yaml) is the file filled in, for reading beside this page: every setting at a made-up value, and an entry of each form where a setting holds entries. Generated from `lib/schema-project.yaml` by `util/settings-reference.py`; edit the schema, not this page.

Facts about the book itself, true of every rendering of it.

**`identifier`**—`ncname`; default `book`

A name for this book that no other book anywhere will use. It is what an LMS matches on to recognize a re-import as the same course, it's what the content folder inside a package is named after, and two books sharing one are two books the LMS will treat as one. The IMS schema only requires it to be unique within the package; uniqueness beyond that's your responsibility and nothing will warn you. It also has to be a valid XML name, because IMS types it as xs:ID: start with a letter, then letters, digits, and . - _ only. No colons, and it may not start with a digit—which rules out both obvious ways of generating a unique one, since a bare UUID usually starts with a digit and urn:uuid: has colons. Reverse-DNS is the least error-prone form and reads well as a folder name: org.example.dept.course-code. A UUID works with a letter in front, which you can generate with python3 -c "import uuid; print('i' + uuid.uuid4().hex)". Whichever you choose, keep it for the life of the book. Changing it makes every future import a new course rather than an update.

**`version`**—`string`; default `""` (empty)

This release of the book, as its readers should see it: "1.2", say, which the colophon shows as "version 1.2". The identifier names the book for life, and the version names a release of it, so a corrected book keeps its identifier and raises its version, and a re-import updates the course in place. A cartridge records it in its description and names its wrapper module with it (packaging.yaml's module_title), and the colophon shows it after the title. Quote it: unquoted 1.10 is read as the number 1.1. packaging.yaml's version, where this is empty, is the cartridge's, with a warning to move it here, and where neither is set the cartridge says 1.0. Where the project has a manifest (ti-archive.yaml), a run whose inputs differ from those it records under this identifier and version stops, so that two sets of files can't go out under one name and number.

**`kind`**—one of `book`, `slides`; default `book`

What the folder holds: a book, whose files are its pages, or slides, a set of decks, each a document of its own: PowerPoint decks, each checked and remediated on its own, or decks written in Markdown, in Pandoc's slide Markdown, which only this setting says are decks. A folder of PowerPoint decks with nothing a book is read from (a README.md aside) is slides without saying so here, and the run says so as it starts. PowerPoint decks take format: source targets, which write each deck's decisions into a copy of it, and imply one, remediated, when none is named; html, pdf, revealjs, and markdown targets, which convert each deck; and a pptx target on a template (slides.reference_doc), which rebuilds it. Decks written in Markdown take html (implied when none is named), pdf, pptx, revealjs, markdown, and source targets. A slides folder holding both kinds stops the run; in a book's folder, PowerPoint decks are left out, and the run says so.

**`title`**—`string`; default `Untitled`

The book's title, as it should appear to a reader.

**`subtitle`**—`string`; default `""` (empty)

The book's subtitle, as a reader should see it after the title. An EPUB records it as a second title, typed subtitle; a PDF sets it on its title page, and has it in its XMP; a cartridge's title has it after a colon.

**`language`**—`language`; default `en`

BCP 47 language tag for the book's text. Sets the lang attribute on every page in it (WCAG 3.1.1) and the language declared in any package built from those pages; a page in another language, as its row in the languages sidecar or its own file says, is marked in its own (WCAG 3.1.2; docs/sidecar-reference.md). Quote it: unquoted no, yes, and on are read as booleans by YAML. A PDF of a book in a language other than English needs TeX's support for the language installed, which docs/installation.md says how to add, Spanish's for one.

**`description`**—`text`; default `""` (empty)

A sentence or two about the book, used wherever a package format asks for one.

**`doi`**—`doi`; default `""` (empty)

The book's DOI, bare (10.5281/zenodo.1234567) or as its address, checked for its form and kept bare. An EPUB records it as an identifier typed DOI, after the book's own; a PDF in its XMP; a cartridge's manifest as an identifier in the DOI catalog.

## isbn

The book's ISBNs, one for each format that has its own: each an ISBN-13 or an ISBN-10, checked for its check digit, an ISBN-10 taken as the ISBN-13 it becomes. Write it without hyphens, or with hyphens or spaces between its parts as the ISBN agency gives them (978-0-306-40615-7: the prefix, the registration group, the registrant, the publication, and the check digit); a colophon shows it hyphenated as written, and hyphens anywhere else are refused. Hyphens are also checked against the ISBN agency's ranges, which a run fetches into a cache where it needs them. The EPUB records its own, epub, as an identifier typed ISBN-13, and the PDF its own, pdf, in its XMP, each as a URN of its 13 digits; the others are kept for the formats TextbookImprover doesn't make, and for the book's records.

**`isbn.epub`**—`isbn`; default `""` (empty)

The EPUB's ISBN.

**`isbn.pdf`**—`isbn`; default `""` (empty)

The PDF's ISBN, which its XMP gives as its identifier.

**`isbn.paperback`**—`isbn`; default `""` (empty)

A paperback's ISBN, where the book is printed as one.

**`isbn.hardcover`**—`isbn`; default `""` (empty)

A hardcover's ISBN, where the book is printed as one.

**`editions`**—`opaque`; default `{}`

The book's editions, by name: a name is a lowercase letter, then lowercase letters, digits, and -, at most 40. Each has an audience, the readers whose pages and passages it keeps, as a page's audience in contents names them (learners, instructors, or mentors, or a list); a title (Instructor's Edition) for its verso and title page; and its own identifier, isbn (by format, as the book's are), and doi. The edition named default is the book as published, which every target that names no edition builds: its audience is learners unless it gives another, and its identifier, ISBNs, and DOI are the project's own (identifier, isbn, doi), so it takes only audience and title. Another edition needs an audience; it has no ISBN unless it gives one, since an ISBN names one product, and one of the book's own is refused; it has the book's DOI unless it gives one, since a DOI is for citing and an edition is cited as the book is unless it says otherwise; and its identifier is the book's with its name after it (org.example.econ.instructors) unless it gives one, since only renditions of the same content may share an EPUB's identifier and an LMS matches a cartridge's re-import on its identifier. A target names the edition it builds (its edition). An edition that isn't one stops the run before anything is built.

## series

A series the book is part of, and its place in it. An EPUB records them as the collection it belongs to, a series, and its position; a cartridge's manifest as what it's part of.

**`series.name`**—`string`; default `""` (empty)

The series' name.

**`series.position`**—`string`; default `""` (empty)

The book's place in the series, as a number (3, or 3.5); quote it.

**`url`**—`url`; default `""` (empty)

The book's own address, where readers find it, as an http or https URL. A PDF has it in its XMP, and a cartridge's manifest records it as an identifier in the URI catalog.

**`keywords`**—`list`; default `[]`

Words a catalog can find the book by. An EPUB records each as a subject, a PDF as its keywords, and a cartridge's manifest each as a keyword. Where they're unset, a package's packaging.yaml keywords are its cartridge's, as they were, and the run says to move them here.

**`publisher`**—`organization`; default `""` (empty)

Who published the book: a name, or a mapping with name and, as you like, ror, the organization's ROR ID (https://ror.org/02mhbdp94 or 02mhbdp94), checked for its checksum, and url, its own address (http or https), which is never fetched. The credits link the name to its address, or else its ROR ID. An EPUB records the name as its publisher, as a PDF's XMP does, and a cartridge's manifest the publisher, with the date, the ROR ID and the address in its vCard; a project archive's crate records the publisher by its ROR ID, its url the address.

## place

Where the book is published, where that says something of it. A project archive's crate records it, as the publisher's location.

**`place.city`**—`string`; default `""` (empty)

The city it's published in.

**`place.country`**—`string`; default `""` (empty)

The country it's published in.

**`funding`**—`list`; default `[]`

Who paid for the book, one entry each: the funder's name, or a mapping with funder (a name, or a mapping with name, ror, and url, as the publisher is given) and, as you like, award: the award's number or name as the funder gives it, or a mapping with number, title, and url, as DataCite's awardNumber, awardTitle, and awardURI. An EPUB records each funder as a contributor, a funder (MARC's fnd); a project archive's crate records each funder and its award.

**`contact`**—`contact`; default `""` (empty)

Where a reader writes about the book, to report a mistake say: an email address (econ-book@example.edu) or an http or https URL. A project archive's crate records it, as a contact point.

## coverage

The place and the time the book is about, where it's about one (a history of the United States, say). An EPUB records them as its coverage, and a cartridge's manifest each as a coverage of its own.

**`coverage.place`**—`string`; default `""` (empty)

The place, as a reader would name it (United States).

**`coverage.time`**—`period`; default `""` (empty)

The time, as a reader would name it (1865 to 1900, or the twentieth century), or as an ISO 8601 interval of two dates, each a year, a month, or a day (1865/1900), which is checked.

**`published`**—`date`; default `""` (empty)

The day this version of the book was published, as YYYY-MM-DD: the release's date, not the day a copy is built. An EPUB records it as its date and shows it on its title page, as a PDF does, whose XMP has it as its date too; a cartridge's manifest dates its publisher by it; and the copyright line takes its year from it. Unset, it's the day the version was first packed, which the manifest at the project's top keeps (ti-archive.yaml): a build of the release that manifest records is dated by it, and any other (a draft, a new version, a project never packed) by the day it's built.

**`copyright`**—`copyright`; default `""` (empty)

The book's copyright line, as it should read (© 2026 A. Writer), or its parts: holder, a person, or an organization as the publisher is given (a mapping with ror or url is an organization's), or a list of them; year, a year or a range of years (2024-2026), the year of published where it's not given; and text, words of your own after them. From the parts the line reads "Copyright 2026 A. Writer." and then the text. An EPUB records the line, with the license, as its rights; a PDF as its copyright; a cartridge's manifest in its rights' description.

**`license`**—`string`; default `""` (empty)

The license the book is published under, as its SPDX identifier where it has one (CC-BY-4.0, CC-BY-NC-SA-4.0, CC0-1.0) and otherwise as its name. A Creative Commons license and CC0 are known by name and deed; another is given as it's written. An EPUB records it, after the copyright line, as its rights; a PDF its address as its license's; a cartridge's manifest says it costs nothing where it's Creative Commons' or CC0, that it has conditions but for CC0, and names it in its rights' description. A part may have a license of its own (parts), which its outputs give in its place.

**`licenses`**—`list`; default `[]`

Pages with a license of their own, or adapted from another work, one entry for each work: pages, the pages' names as the run names them (a page pages.split_level cuts standing for every piece of it, but one another entry names itself and gives a license) or patterns (ch0[1-3]), and either the work's parts, title, author (a name or a list), source (its address, checked), license (its SPDX identifier or its name), and changes (what you changed), or a statement in your own words, with a license or not; and permission, the right to use the work so where its license doesn't give it (its holder's own, or a permission obtained), printed after the sentence as written, as import-pages.py writes it. From the parts a sentence is written at the end of the last of its pages in the book's order, or of each with each_page: true (a deck's on a slide of their own at its end, Credits, and each deck it names given it, each_page or not): "Adapted from Title by Author, licensed under CC BY 4.0. Changes: ...", the title linked to the source and the license to its deed, in English. Each page's license is its entries' and otherwise the book's: an HTML page and an EPUB's content document link to its deed (rel=license), and the book's rights say "except where otherwise noted" where any differs. An entry that names no page stops the run, but one that names a page of another part that takes these. A part may have its own list (parts), in place of the project's.

**`based_on`**—`list`; default `[]`

The books this one is adapted from or based on, one entry each, as convert.py --new-adapter and --new-author write it: the original's title, and as you know them its identifier, version, authors, editors (each written as an author is), publisher (written as the book's is, the credit linking its name to its url), copyright line, license, doi, url, and inputs (its manifest's digest); relation, adaptation (the default) or new-work; changes, what you changed, in a sentence or two; permission, the right to adapt or relicense it where its license doesn't give it ("Adapted by its copyright holder, A. Writer.", or a permission obtained), as --holder and --permission write it; and its own based_on, for a chain of adaptations. The verso, or the colophon with no verso, credits each as Creative Commons asks: "Adapted from" or "Based on", the title linked to its DOI or address, its version, its people, publisher, copyright line, and license ("originally under" it where a permission is given), then the permission and the changes. An EPUB records a new work's original authors and editors as its antecedents (MARC's ant) and the credit in its rights; a cartridge's manifest names each in a relation of the kind isbasedon. A ShareAlike original whose license differs from the book's, and a NoDerivatives one, are warned of, unless it has a permission or its rights holders (its copyright's holders, or else its authors, or else its publisher) are the book's, matched by ORCID iD or ROR ID or else by name.

## education

Who the book is for and what it teaches, for the catalogs and the learning management systems that read a book's educational metadata.

**`education.level`**—`string`; default `""` (empty)

The level it's written for, in your own words (Undergraduate, lower division). A cartridge's manifest classifies the book by it, as its educational level.

**`education.context`**—one of ``, `higher education`, `school`, `training`, `other`; default `""` (empty)

Where it's used, as IEEE LOM names the setting: higher education, school, training, or other. A cartridge's manifest gives it as its context, which Common Cartridge's guide calls information only, not meant to change what an LMS does.

**`education.audience`**—`string`; default `""` (empty)

Who reads it, in your own words (learners, instructors). A project archive's crate records it.

**`education.subjects`**—`list`; default `[]`

The subjects the book is classed under, each a name, or a mapping with name, id (its code in a scheme), scheme (the scheme's name), and url (the code's own page, checked as an address): {name: "Economics, General", id: "45.0601", scheme: CIP 2020}. An EPUB records each as a subject, with its scheme as the authority and its code as the term; a cartridge's manifest classifies the book by each as a discipline, the classification's description naming the scheme.

**`education.objectives`**—`list`; default `[]`

What a reader learns from the book, one entry each. A cartridge's manifest classifies the book by each, as an educational objective.

**`education.prerequisites`**—`list`; default `[]`

What a reader should know first, one entry each. A cartridge's manifest classifies the book by each, as a prerequisite.

**`education.resource_type`**—`string`; default `""` (empty)

What kind of resource the book is, in your own words (textbook). A project archive's crate records it; a cartridge takes one value alone, IMS Common Cartridge.

**`education.typical_age`**—`agerange`; default `""` (empty)

Its readers' ages, as a range (18-22, or 18- for 18 and over). A project archive's crate records it.

**`education.time_required`**—`duration`; default `""` (empty)

How long working through it takes, as an ISO 8601 duration (PT40H for 40 hours). A project archive's crate records it.

**`metadata_license`**—`string`; default `CC0-1.0`

The license for the book's metadata, as distinct from the book: CC0-1.0, the default, lets a catalog copy the record freely. An SPDX identifier where it has one. A project archive's crate gives it as the license of its own description.

**`strip_metadata`**—one of `private`, `report`, `bare`; default `private`

What's taken out of the pictures, videos, and sounds in every output the run writes, as each target's folder is put in place: their files' metadata about the people who made them. private, the default, keeps the color profile, orientation, and resolution; rights, license, and credit; the creator; and the description, alt text, and extended description, and takes out the rest: a camera's position, its make, model, and serial number, the owner, the software, the dates taken and modified, thumbnails, maker notes, and an edit's history. bare keeps only what a picture needs to be drawn as it is: its color profile and orientation. report changes nothing. At each level the part's report metadata-stripped.csv lists, picture by picture, what was taken out, or at report what private would take out. JPEG, PNG, GIF, and WebP files are stripped where they're written, in the HTML target's folder and inside an EPUB, a Word, PowerPoint, or OpenDocument file, or a cartridge, and a PDF's JPEG pictures, without their pixels changed (a TIFF is named and left as it is). A video or a sound in any of those (MP4, QuickTime, WebM, MP3, Ogg, FLAC, WAV) loses the same, a camera's track of its positions and its cover picture too, its title, people, album, description, words, chapters, and license kept, and nothing of what's seen or heard changed; bare keeps only what playing it needs (an AVI, a Windows Media, an AIFF, an AAC, or an MPEG file is named and left). A Word, PowerPoint, or Excel file in an output loses its last editor, revision count, dates, company, manager, template path, and editing time, its title, subject, language, creator, and custom properties kept (a docx or pptx target's own file keeps its dates, the run's moment), and an OpenDocument file its last editor, printer, editing count and time, template, dates, and generator; a PDF copied from the sources loses its creator, producer, dates, XMP's history, and an editor's private data, its title, author, and PDF/UA claim kept; and a PDF the run makes, what LuaTeX copied from a PDF figure in it. The source files aren't touched, unless convert.py --strip-sources is given.

**`keep_metadata`**—`list`; default `[]`

What strip_metadata at private keeps besides its own list: a category, gps, software, timestamps, or device (a camera's make, model, lens, and serial numbers), or an EXIF field by the name exiftool gives it (Make, LensModel, OwnerName, and the like). Of a video's or a sound's, a category, or Make, Model, Software, or CreateDate.

**`work_type`**—`worktype`; default `""` (empty)

What kind of work the book is, as one of DataCite's types (resourceTypeGeneral: Book, Presentation, Poster, Dataset, and the rest), matched without regard to case. Where it's not given, a book is a Book, slides a Presentation, and a folder of files a Dataset; a part may give its own (parts). A PDF's XMP gives a Book as a book and anything else as other; education.resource_type stays the kind in your own words.

**`numbering`**—`bool`; default `false`

Number the book's structure the way a printed book does: groups and top-level pages with the main role 1, 2, 3 and their pages 1.1, 1.2; appendices A, B and A.1, A.2; front and back matter unnumbered. The numbers appear in the EPUB's table of contents and headings, the cartridge organization, the generated contents page, and the pages' titles.

**`authors`**—`list`; default `[]`

Who wrote the book, one entry each: a name, as a reader should see it, or a mapping with name and, as you like, given and family (the parts of the name, which nothing works out for you; a middle name or initial goes in name and in given), orcid (an ORCID iD, 0000-0002-1825-0097 or its address, checked for its check digit), and affiliation (a name, or a mapping with name, ror, and url, as the publisher is given). An EPUB records each as a creator, an author, filed under "family, given" where both are given; a PDF names each as its author; a cartridge's manifest gives each, as a vCard, as an author. For an OpenStax book the publisher is usually the right entry.

**`adapters`**—`list`; default `[]`

Who adapted another's book into this one, each written as an author is. An EPUB records each as a creator, an adapter, after the authors; a cartridge's manifest as an editor, the nearest of its roles.

**`editors`**—`list`; default `[]`

Who edited the book, each written as an author is. An EPUB records each as a creator, an editor, after the adapters, and a cartridge's manifest as an editor.

**`contributors`**—`list`; default `[]`

Who else had a hand in the book, each a mapping written as an author's is, with a role: a MARC relator, by its code (ill) or its term (illustrator), from the Library of Congress's list (https://www.loc.gov/marc/relators/relaterm.html). An organization, a sponsor (spn) say, is a mapping with name, ror or url, as the publisher is given, and role. An EPUB records each as a contributor in that role; a project archive's crate records an organization as one; a cartridge's manifest has no place for one.

**`passthrough`**—`path`; default `_pt`

A directory, inside the book's, for pages that aren't converted from the book's sources: an .html here is a page someone finished and is copied into every HTML target as it stands (and read for the EPUB), and an .md here is converted alongside the sources. Its files are treated as though they sat beside the sources, so a reference in _pt/about.html to images/logo.png names the book's images/logo.png. Every .html beside the sources is a source.

**`contents`**—`opaque`; default `[]`

The book's structure as a nested list of pages and groups. This describes the book, not any one package, so a cartridge organization and an EPUB table of contents are both built from it. A group or page may carry a role, front, main, appendix, or back, which says how it counts when numbering is on and where it belongs in the book; the default is main. It may also carry a type, what it is (preface, glossary, index, part, or another of the types EPUB's structural semantics name that docs/configuration.md lists; any other is warned of and ignored), which an EPUB marks for reading systems and screen readers; a top-level entry with no role is in the part of the book its type implies, and a type isn't inherited. A page with "continues: true" is the rest of the page before it, a chapter cut into several files, and the two, where they're for the same audience, are one page in every target but one that gives the sources back. An entry "generate: toc" is a page the run writes, a full table of contents with links, named toc unless "name" says otherwise and titled Contents unless "title" does. "generate: title" is one too, a title page, front matter, named title-page and titled Title Page; "generate: verso" a page of the book's credits and rights, front matter, named verso and titled Copyright; and "generate: colophon" how the copy was made, back matter, named colophon and titled Colophon, each unless "name" and "title" say otherwise. Each holds what the others placed leave to it, the colophon everything where it's the only one. "review: true" on the entry of the page that says how the copy was made, the colophon or else the verso, adds how many of the values the sidecars supply TextbookImprover or a model drafted, and how many of those a person has checked. A title page in contents takes the place of Pandoc's in the EPUB and the PDF. An entry may also carry an audience, learners, instructors, or mentors, or a list of them, which a group's pages take: a cartridge gives a page whose audience leaves learners out the roles that hide it from them in an LMS; the other targets keep every page. Any other value stops the run. An entry "deck: <part>/<deck>" places a deck of a part of slides in a package that holds that part's decks, which the book's own targets pass over (docs/packaging.md). Left empty, tools that need an order guess one and say so.

**`parts`**—`opaque`; default `{}`

What the project is made of, when it's more than one thing: a block of names, each a part with its kind, book, slides, or files (a folder of files that travel with the project and that no target uses; testbank is kept for the test banks to come). A part may name the file it's unpacked from, its from, as a path inside the project (upstream/book.zip) or as a block with file, unpacker (cartridge, cnx, epub, jekyll, site, or archive), and options, the unpacker's options that change what it writes, or as a block with the address and commit of a Git repository (its full hash, quoted; the address an https one in ASCII, a host's name outside it in its xn-- form), unpacker (cnx or jekyll), and options (--book=, which names one of a CNXML repository's books, and --no-boxes, both for cnx), which fetch-project.py fetches into output/work/fetched/<part>/ and a run unpacks from there; and a license, when the part's isn't the book's. A part's name is a lowercase letter, then lowercase letters, digits, - and _. In a project with a folder for each part under src/, a part's kind is what its run takes it for, and a project that names no parts has one, the folder src/ holds; with more than one folder there the run stops and asks for them. A part may have an identifier, title, contents, numbering, licenses, and work_type of its own, which its run takes in place of the project's: a second book in a project (an instructor's version beside the student's) is then another course to an LMS, with its own order. Where a part has none, the project's is used, but for a part that isn't a book (decks), which gets no contents or numbering it doesn't set. An unpacker given --part writes the part's from, and a run unpacks the file it names into the part's folder under src/ when that folder holds nothing, and says afterwards when the folder no longer matches it (convert.py --src-status lists how). A part's license is its run's in place of the project's, so its EPUB, its PDF, and a cartridge of its pages give it as their rights.

**`fetch`**—`opaque`; default `[]`

Where the project's files can be fetched from, so that a thin archive (pack-project.py --thin) lists them by address and a copy of the project without them can fetch them (fetch-project.py): a list of entries, each one file or folder under src/ or upstream/. A file at a URL is path and url (and sha256 where no manifest gives it); a folder at a base address is folder and url ending in /; a folder from a zip or tar at a URL is folder, archive, and within, the folder in it (and digest where no manifest gives the files' hashes); a folder from a repository is folder, repository, commit (its full hash), and within, fetched with git. The first entry covering a file is the one used. A run never fetches (docs/archives.md).

**`include`**—`list`; default `[]`

Files that travel with the project in its archive and that no run reads, a README, a LICENSE.txt, or notes for adapters: each a path from the project's top, to a file or to a folder whose files it means, or a pattern (notes/*.txt; ** for any folders). Nothing in output/ or originals/ is reached. The manifest lists each outside the inputs, so changing one makes no new version (docs/archives.md).

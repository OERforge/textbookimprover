"""
crate -- a project archive's RO-Crate (https://w3id.org/ro/crate/1.3):
ro-crate-metadata.json, written from the project's settings and the
archive's manifest, and the checks that can be made of any crate without
the network. Standard library only.

    import crate
    graph = crate.build(project, files, parts, day)   # the crate, as a dict
    text = crate.text(graph)
    problems, warnings = crate.check(folder)

WHAT IT SAYS

The root, ./, is the book: a Dataset, as RO-Crate asks, a
LearningResource for its educational terms, and a Book where its
work_type is one; a project of files parts alone is a Dataset only. Its
name, description (made from the title, version, and authors where none
is given), datePublished (the release's day), license (its deed's address
where Creative Commons or CC0 names it, else the license in words, and
where none is given, words saying so), and the rest of what "The book's
metadata" maps to RO-Crate: subtitle, version, language, the people by
role (an adapter and a contributor through a Role naming MARC's term,
since schema.org has no property for them), the publisher, copyright,
identifiers and DOI, ISBNs as a Book for each format, the series, the
address, keywords, coverage, funders and their grants, the place of
publication as the publisher's location, a contact point on the
publisher (on the first author where there's none), the
educational terms, what it's based on, the credit to give, and its status
(Published, or Draft for an archive with outputs of a draft build). A person's ORCID iD and an organization's ROR ID are their
entities' @id, as RO-Crate prefers; one without is given a local @id.

Each file the archive holds is a File, its @id its path percent-encoded,
with its name, a line on what it is, its media type, and its size. A
files part is a Dataset of its own, its @id its folder's path ending in
/, holding its files, with its title and license. A part's license, where
it isn't the project's, is on each of its files. In an archive with
outputs, each page an html target wrote carries its page's licenses
(project.licenses, or a part's), where they aren't the project's alone.
A source carries its part's license only, since it may hold several pages
that only a conversion tells apart, and an EPUB or a PDF none of its
own, since it holds the whole book; their pages' licenses are in their
text.

CHECKING

check() reads ro-crate-metadata.json in a folder, no larger than
LONGEST: that it's JSON, an object with @context and a @graph of
objects each with an @id, none twice; that it has its metadata
descriptor, naming the root by about; that the root is a Dataset with a
name, a description, a datePublished, and a license; and that every
File or Dataset whose @id is a path names one in the folder, and none
leads out of it.

Copyright 2026 Robert Szarka

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import collections
import json
import mimetypes
import os
import re
import unicodedata
from urllib.parse import quote, unquote

import identifiers
import licenses
import people
from addresses import urlsplit

NAME = "ro-crate-metadata.json"
VERSION = "1.3"
CONFORMS = f"https://w3id.org/ro/crate/{VERSION}"
CONTEXT = f"https://w3id.org/ro/crate/{VERSION}/context"
MARC = "http://id.loc.gov/vocabulary/relators/"
LONGEST = 64 << 20

# What a file is, by its role in TextbookImprover's manifest.
ROLE_LINES = {
    "settings": "A settings file of the book's, for TextbookImprover.",
    "source": "A source of the book.",
    "files": "A file of the project's that no target builds.",
    "sidecar": "A sidecar: corrections and descriptions the book's builds apply.",
    "named": "A file the book's settings name: a template, a stylesheet, or the like.",
    "upstream": "The file a part's sources were unpacked from.",
    "extra": "A file that travels with the project (project.include).",
    "build record": ("TextbookImprover's record of the build packed after it: the software, "
                     "its versions, and each output's hash, to replicate the build by."),
    "outline": ("The outline the build ordered pages by (--toc), which the project's "
                "settings don't give."),
    "outline stub": ("A stub of the outline the build ordered pages by (--toc), which the "
                     "project's settings don't give: its outline alone, which orders them the "
                     "same."),
    "output": "A file the build made, at its path in the project's output/.",
    "report": "One of the build's reports: what TextbookImprover's checks found.",
    "manifest": ("TextbookImprover's manifest of the project: its files, their hashes and "
                 "roles, and the release they make."),
}
# The profile an archive with outputs conforms to beyond RO-Crate: one run,
# a Process Run Crate.
PROCESS = "https://w3id.org/ro/wfrun/process/0.6"
REPOSITORY = "https://github.com/OERforge/textbookimprover"
# Where the programs and packages a build record names are described, for
# the crate's entities of TextbookImprover's requirements.
TOOL_PAGES = {
    "pandoc": "https://pandoc.org/", "luatex": "https://www.luatex.org/",
    "pdftex": "https://www.tug.org/applications/pdftex/", "texlive": "https://tug.org/texlive/",
    "bibtex": "https://www.ctan.org/pkg/bibtex", "epstopdf": "https://www.ctan.org/pkg/epstopdf",
    "kpsewhich": "https://www.tug.org/kpathsea/", "gs": "https://www.ghostscript.com/",
    "libreoffice": "https://www.libreoffice.org/", "pdftocairo": "https://poppler.freedesktop.org/",
    "pdfseparate": "https://poppler.freedesktop.org/",
    "rsvg-convert": "https://gitlab.gnome.org/GNOME/librsvg",
    "epubcheck": "https://www.w3.org/publishing/epubcheck/",
    "verapdf": "https://verapdf.org/", "vnu": "https://validator.github.io/validator/",
    "python": "https://www.python.org/",
}
# Kinds of file the system's table may not know.
TYPES = {".md": "text/markdown", ".markdown": "text/markdown", ".yaml": "application/yaml",
         ".yml": "application/yaml", ".csv": "text/csv", ".tex": "application/x-tex",
         ".adoc": "text/asciidoc", ".asciidoc": "text/asciidoc", ".bib": "application/x-bibtex",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
         ".epub": "application/epub+zip", ".imscc": "application/zip",
         ".tiproj": "application/zip"}


def media_type(path):
    found = TYPES.get(os.path.splitext(path)[1].lower())
    return found or mimetypes.guess_type(path, strict=False)[0] or "application/octet-stream"


def file_id(path, folder=False):
    """A file's @id: its path from the crate's root, percent-encoded, a
    folder's ending in /."""
    return quote(path, safe="/") + ("/" if folder and not path.endswith("/") else "")


def _text(value):
    return licenses.one_line(value)


class _Graph:
    """The crate's entities, by @id, in the order they're added."""

    def __init__(self):
        self.entities = collections.OrderedDict()
        self.taken = set()

    def add(self, entity):
        if entity["@id"] in self.entities:
            # One entity per @id: what's said again is merged into it.
            kept = self.entities[entity["@id"]]
            for key, value in entity.items():
                kept.setdefault(key, value)
            return {"@id": entity["@id"]}
        self.entities[entity["@id"]] = entity
        return {"@id": entity["@id"]}

    def local(self, prefix, name):
        """A local @id, #prefix-name, made unique."""
        stem = re.sub(r"[^A-Za-z0-9]+", "-", unicodedata.normalize("NFKD", name)
                      .encode("ascii", "ignore").decode()).strip("-").lower() or prefix
        found, number = f"#{prefix}-{stem}", 1
        while found in self.taken:
            number += 1
            found = f"#{prefix}-{stem}-{number}"
        self.taken.add(found)
        return found

    def organization(self, value):
        """An organization, known by its ROR ID where it has one, else by
        an @id of the crate's own, and its url its own address where it
        gives one, else its ROR ID's. Its address isn't its @id: a
        target's url is a distribution's @id, and an organization at the
        same address would have been merged into it."""
        named = people.name(value)
        if not named:
            return None
        mapping = value if isinstance(value, dict) else {}
        entity = {"@type": "Organization", "name": named}
        try:
            entity["@id"] = people.ror(mapping["ror"]) if mapping.get("ror") else None
        except ValueError:
            entity["@id"] = None
        if not entity["@id"]:
            entity["@id"] = self._by_name("Organization", named) or self.local("organization", named)
        address = _address(mapping.get("url"), identifiers.url)
        if address:
            entity["url"] = address
        elif entity["@id"].startswith("https://ror.org/"):
            entity["url"] = entity["@id"]
        return self.add(entity)

    def _by_name(self, kind, named):
        """The @id of the entity of this kind and name already in the
        crate: a book's people and organizations are named once, so the
        original's author named again is the book's."""
        for key, entity in self.entities.items():
            if entity.get("@type") == kind and entity.get("name") == named:
                return key
        return None

    def person(self, value):
        named = people.name(value)
        if not named:
            return None
        mapping = value if isinstance(value, dict) else {}
        entity = {"@type": "Person", "name": named}
        try:
            entity["@id"] = people.orcid(mapping["orcid"]) if mapping.get("orcid") else None
        except ValueError:
            entity["@id"] = None
        if not entity["@id"]:
            entity["@id"] = self._by_name("Person", named) or self.local("person", named)
        elif self._by_name("Person", named) not in (None, entity["@id"]):
            # Named before without the iD (as an original's author): that
            # entity takes it.
            entity["@id"] = self._by_name("Person", named)
        for key, label in (("given", "givenName"), ("family", "familyName")):
            if _text(mapping.get(key)):
                entity[label] = _text(mapping[key])
        if people.name(mapping.get("affiliation")):
            entity["affiliation"] = self.organization(mapping["affiliation"])
        return self.add(entity)

    def role(self, who, code, term):
        """A contributor through a Role, which names MARC's term for what
        they did: schema.org has no property for an adapter. A contributor
        with a ROR ID or an address is an organization."""
        found = self.organization(who) if people.is_organization(who) else self.person(who)
        if found is None:
            return None
        role_id = self.local("role", f"{term} {people.name(who)}")
        return self.add({"@id": role_id, "@type": "Role", "name": f"{people.name(who)}, {term}",
                         "roleName": term, "additionalType": {"@id": MARC + code},
                         "contributor": found})


def _list(value):
    if value in (None, "", []):
        return []
    return value if isinstance(value, list) else [value]


def credit_text(project):
    """The credit to give the book, in words: its title and subtitle,
    version, authors (or publisher), adapters, editors, and license, as
    the verso gives it (colophon.reuse_credit)."""
    title = _text(project.get("title"))
    if title and _text(project.get("subtitle")):
        title += ": " + _text(project["subtitle"])
    by = people.names(_list(project.get("authors"))) or \
        ([people.name(project.get("publisher"))] if people.name(project.get("publisher")) else [])
    words = [title]
    if _text(project.get("version")):
        words.append(f"version {_text(project['version'])}")
    if by:
        words.append("by " + licenses.names_joined(by))
    adapters = people.names(_list(project.get("adapters")))
    if adapters:
        words.append("adapted by " + licenses.names_joined(adapters))
    editors = people.names(_list(project.get("editors")))
    if editors:
        words.append("edited by " + licenses.names_joined(editors))
    license_id = _text(project.get("license"))
    if license_id:
        words.append("licensed under " + licenses.short_name(license_id))
    return ", ".join(w for w in words if w) + "."


def description(project):
    """The book's description, or one made from its title, version, and
    authors where it has none."""
    given = _text(project.get("description"))
    if given:
        return given
    made = _text(project.get("title")) or "A book"
    if _text(project.get("version")):
        made += f", version {_text(project['version'])}"
    by = people.names(_list(project.get("authors")))
    if by:
        made += ", by " + licenses.names_joined(by)
    return made + "."


def _license(graph, license_id):
    """The license as the crate gives it: its deed, an entity, or words."""
    license_id = _text(license_id)
    if not license_id:
        return "No license was given, so nothing says this may be shared."
    found = licenses.known(license_id)
    if not found:
        return license_id
    return graph.add({"@id": found[1], "@type": "CreativeWork", "name": found[0],
                      "identifier": license_id,
                      "description": f"The deed of {found[0]}, which says what it lets "
                                     "anyone do with the work."})


def _address(value, check):
    try:
        return check(value) if _text(value) else ""
    except ValueError:
        return ""


def _based_on(graph, entries):
    out = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        doi = _address(entry.get("doi"), identifiers.doi)
        address = ("https://doi.org/" + doi) if doi else _address(entry.get("url"), identifiers.url)
        work = {"@id": address or graph.local("work", _text(entry.get("title")) or "original"),
                "@type": "CreativeWork", "name": _text(entry.get("title"))}
        if _text(entry.get("version")):
            work["version"] = _text(entry["version"])
        if _text(entry.get("identifier")):
            work["identifier"] = _text(entry["identifier"])
        authors = [graph.person(a) for a in _list(entry.get("authors"))]
        if any(authors):
            work["author"] = [a for a in authors if a]
        if people.name(entry.get("publisher")):
            work["publisher"] = graph.organization(entry["publisher"])
        if _text(entry.get("license")):
            work["license"] = _license(graph, entry["license"])
        described = " ".join(t for t in (_text(entry.get("permission")),
                                         _text(entry.get("changes"))) if t)
        if described:
            work["description"] = described
        earlier = _based_on(graph, entry.get("based_on"))
        if earlier:
            work["isBasedOn"] = earlier
        out.append(graph.add(work))
    return out


def _education(graph, root, education):
    education = education if isinstance(education, dict) else {}
    for key, label in (("level", "educationalLevel"), ("resource_type", "learningResourceType"),
                       ("typical_age", "typicalAgeRange"), ("time_required", "timeRequired")):
        if _text(education.get(key)):
            root[label] = _text(education[key])
    if _text(education.get("audience")):
        root["audience"] = graph.add({"@id": graph.local("audience", education["audience"]),
                                      "@type": "EducationalAudience",
                                      "name": _text(education["audience"]),
                                      "educationalRole": _text(education["audience"])})
    for key, label in (("objectives", "teaches"), ("prerequisites", "competencyRequired")):
        said = [_text(v) for v in _list(education.get(key)) if _text(v)]
        if said:
            root[label] = said
    subjects = []
    for entry in _list(education.get("subjects")):
        named = people.name(entry)
        if not named:
            continue
        mapping = entry if isinstance(entry, dict) else {}
        address = _address(mapping.get("url"), identifiers.url)
        term = {"@id": address or graph.local("subject", named), "@type": "DefinedTerm",
                "name": named}
        if _text(mapping.get("id")):
            term["termCode"] = _text(mapping["id"])
        if _text(mapping.get("scheme")):
            term["inDefinedTermSet"] = _text(mapping["scheme"])
        subjects.append(graph.add(term))
    if subjects:
        root["about"] = subjects


def build(project, files, parts, day, files_only=False, status="Published", run=None,
          pages=None, upstreams=None, distributions=None):
    """The crate as a dict: project, the settled project settings; files,
    the archive's manifest's files it holds (path, size, role, part);
    parts, {name: (kind, its settings' block)}; day, the release's day
    (YYYY-MM-DD); run, for an archive with outputs, what describes the
    build as a Process Run Crate (_run); pages, for one too, {path: its
    licenses} for each page a target wrote (archives.page_licenses);
    upstreams, what each part's sources were unpacked from (_upstreams);
    distributions, [(target, address, format)] for each target whose url
    says where its output is published."""
    graph = _Graph()
    graph.add({"@id": NAME, "@type": "CreativeWork", "conformsTo": {"@id": CONFORMS},
               "about": {"@id": "./"}})
    root = collections.OrderedDict([("@id", "./")])
    work_type = _text(project.get("work_type")) or "Book"
    root["@type"] = ["Dataset"] if files_only else \
        ["Dataset", "LearningResource"] + (["Book"] if work_type == "Book" else [])
    graph.add(root)
    root["name"] = _text(project.get("title")) or "Untitled"
    if _text(project.get("subtitle")):
        root["alternativeHeadline"] = _text(project["subtitle"])
    root["description"] = description(project)
    root["datePublished"] = day
    root["license"] = _license(graph, project.get("license"))
    graph.entities[NAME]["license"] = _license(graph, project.get("metadata_license")
                                               or "CC0-1.0")
    if _text(project.get("version")):
        root["version"] = _text(project["version"])
    if _text(project.get("language")):
        root["inLanguage"] = _text(project["language"])
    doi = _address(project.get("doi"), identifiers.doi)
    if doi:
        # Each as a PropertyValue, as RO-Crate recommends for more than one.
        root["identifier"] = [
            graph.add({"@id": "https://doi.org/" + doi, "@type": "PropertyValue",
                       "name": "DOI " + doi,
                       "propertyID": "https://registry.identifiers.org/registry/doi",
                       "value": "doi:" + doi, "url": "https://doi.org/" + doi}),
            graph.add({"@id": "#identifier", "@type": "PropertyValue",
                       "name": "The project's identifier",
                       "propertyID": "TextbookImprover project.identifier",
                       "value": _text(project.get("identifier"))})]
        root["cite-as"] = "https://doi.org/" + doi
    elif _text(project.get("identifier")):
        root["identifier"] = _text(project["identifier"])
    for key, label in (("authors", "author"), ("editors", "editor")):
        found = [graph.person(p) for p in _list(project.get(key))]
        if any(found):
            root[label] = [f for f in found if f]
    contributors = [graph.role(p, "adp", "adapter") for p in _list(project.get("adapters"))]
    for entry in _list(project.get("contributors")):
        code = people.relator(entry.get("role")) if isinstance(entry, dict) else None
        if code:
            term = next((t for t, c in people.RELATORS.items() if c == code), code)
            contributors.append(graph.role(entry, code, term))
    if any(contributors):
        root["contributor"] = [c for c in contributors if c]
    publisher = graph.organization(project.get("publisher"))
    if publisher:
        root["publisher"] = publisher
        place = project.get("place") if isinstance(project.get("place"), dict) else {}
        city, country = _text(place.get("city")), _text(place.get("country"))
        if city or country:
            address = {"@id": "#publisher-address", "@type": "PostalAddress",
                       "name": ", ".join(p for p in (city, country) if p)}
            if city:
                address["addressLocality"] = city
            if country:
                address["addressCountry"] = country
            graph.entities[publisher["@id"]]["location"] = graph.add(
                {"@id": "#publisher-place", "@type": "Place", "name": address["name"],
                 "address": graph.add(address)})
    line = licenses.copyright_line(project.get("copyright"), project.get("published") or day)
    if line:
        root["copyrightNotice"] = line
    held = project.get("copyright") if isinstance(project.get("copyright"), dict) else {}
    holders = [graph.organization(h) if people.is_organization(h) else graph.person(h)
               for h in _list(held.get("holder"))]
    if any(holders):
        root["copyrightHolder"] = [h for h in holders if h]
    year = _text(held.get("year")) or (str(project.get("published") or day)[:4] if held else "")
    if year:
        root["copyrightYear"] = year
    address = _address(project.get("url"), identifiers.url)
    if address:
        root["url"] = address
    keywords = [_text(k) for k in _list(project.get("keywords")) if _text(k)]
    if keywords:
        root["keywords"] = ", ".join(keywords)
    coverage = project.get("coverage") if isinstance(project.get("coverage"), dict) else {}
    if _text(coverage.get("place")):
        root["spatialCoverage"] = graph.add({"@id": graph.local("place", coverage["place"]),
                                             "@type": "Place", "name": _text(coverage["place"])})
    if _text(coverage.get("time")):
        root["temporalCoverage"] = _text(coverage["time"])
    series = project.get("series") if isinstance(project.get("series"), dict) else {}
    if _text(series.get("name")):
        root["isPartOf"] = graph.add({"@id": graph.local("series", series["name"]),
                                      "@type": "BookSeries", "name": _text(series["name"])})
        if _text(series.get("position")):
            root["position"] = _text(series["position"])
    isbns = project.get("isbn") if isinstance(project.get("isbn"), dict) else {}
    examples = []
    for form, book_format in (("epub", "EBook"), ("pdf", "EBook"), ("paperback", "Paperback"),
                              ("hardcover", "Hardcover")):
        try:
            number = identifiers.isbn(isbns[form]) if _text(isbns.get(form)) else ""
        except ValueError:
            number = ""
        if number:
            kind = graph.add({"@id": "http://schema.org/" + book_format,
                              "@type": "BookFormatType", "name": book_format})
            examples.append(graph.add({"@id": f"#isbn-{form}", "@type": "Book",
                                       "isbn": number, "name": f"{root['name']} ({form})",
                                       "bookFormat": kind}))
    if examples:
        root["workExample"] = examples
    funders, grants = [], []
    for entry in _list(project.get("funding")):
        if not isinstance(entry, dict):
            continue
        funder = graph.organization(entry.get("funder"))
        if funder:
            funders.append(funder)
        award = entry.get("award")
        if award:
            mapping = award if isinstance(award, dict) else {"number": award}
            number, title = _text(mapping.get("number")), _text(mapping.get("title"))
            grant = {"@id": _address(mapping.get("url"), identifiers.url)
                     or graph.local("grant", number or title or "award"), "@type": "Grant"}
            if number:
                grant["identifier"] = number
            if title:
                grant["name"] = title
            if funder:
                grant["funder"] = funder
            grants.append(graph.add(grant))
    if funders:
        root["funder"] = funders
    if grants:
        root["funding"] = grants
    contact = project.get("contact")
    try:
        contact = identifiers.contact(contact) if _text(contact) else ""
    except ValueError:
        contact = ""
    if contact:
        point = {"@id": "#contact", "@type": "ContactPoint", "name": "Corrections",
                 "contactType": "corrections"}
        point["url" if contact.startswith(("http://", "https://")) else "email"] = contact
        holder = publisher or (root.get("author") or [None])[0]
        if holder:
            graph.entities[holder["@id"]]["contactPoint"] = graph.add(point)
    if not files_only:
        _education(graph, root, project.get("education"))
    based = _based_on(graph, project.get("based_on"))
    unpacked_from, addresses = _upstreams(graph, upstreams)
    based += unpacked_from
    if based:
        root["isBasedOn"] = based
    published = []
    for target, address, fmt in distributions or []:
        address = _address(address, identifiers.url)
        if not address:
            continue
        download = {"@id": address, "@type": "DataDownload", "contentUrl": address,
                    "name": f"The {_text(target)} target's output, where it's published"}
        if DOWNLOAD_FORMATS.get(fmt):
            download["encodingFormat"] = DOWNLOAD_FORMATS[fmt]
        published.append(graph.add(download))
    if published:
        root["distribution"] = published
    root["creditText"] = credit_text(project)
    root["creativeWorkStatus"] = status
    root["hasPart"] = []
    project_license = _text(project.get("license"))
    datasets = {}
    for name, (kind, block) in parts.items():
        if kind != "files":
            continue
        folder = f"src/{name}/"
        dataset = {"@id": file_id(folder, True), "@type": "Dataset",
                   "name": _text(block.get("title")) or f"The files part {name}",
                   "hasPart": []}
        if _text(block.get("license")):
            dataset["license"] = _license(graph, block["license"])
        datasets[name] = dataset
    for entry in files:
        path = entry["path"]
        role = entry.get("role")
        if role == "output" and path.startswith("output/reports/"):
            role = "report"
        one = {"@id": file_id(path), "@type": "File", "name": path.rsplit("/", 1)[-1],
               "description": ROLE_LINES.get(role, "A file of the project's."),
               "encodingFormat": media_type(path), "contentSize": str(entry["size"])}
        if path in addresses:
            one["contentUrl"] = addresses[path]
        part = entry.get("part")
        block = parts.get(part, (None, {}))[1] if part else {}
        if part and _text(block.get("license")) and _text(block["license"]) != project_license:
            one["license"] = _license(graph, block["license"])
        own = [_text(v) for v in (pages or {}).get(path) or [] if _text(v)]
        if own and own != [project_license]:
            one["license"] = [_license(graph, v) for v in own]
        if entry.get("role") == "files" and part in datasets:
            datasets[part]["hasPart"].append(graph.add(one))
        else:
            root["hasPart"].append(graph.add(one))
    # A files part whose files are all listed by URL (a thin archive's,
    # lib/archives.py) has no folder in the crate to describe.
    for dataset in datasets.values():
        if dataset["hasPart"]:
            root["hasPart"].append(graph.add(dataset))
    if run:
        _run(graph, root, run)
    # A list of one is given as its value, as RO-Crate 1.3 recommends.
    for entity in graph.entities.values():
        for key, value in list(entity.items()):
            if key != "@type" and isinstance(value, list) and len(value) == 1:
                entity[key] = value[0]
    return collections.OrderedDict([("@context", CONTEXT),
                                    ("@graph", list(graph.entities.values()))])


# The media type of a target's output, by its format, for a distribution.
DOWNLOAD_FORMATS = {
    "html": "text/html", "epub3": "application/epub+zip", "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "markdown": "text/markdown", "asciidoc": "text/asciidoc", "latex": "application/x-tex",
}


def _upstreams(graph, upstreams):
    """What each part's sources were unpacked from, for the root's
    isBasedOn, and {path: address} for the upstream files the archive
    holds whose address is known. Each of upstreams is a dict: part; and
    path, size, and held (whether the archive holds its bytes) for an
    upstream file, with url where project.fetch gives the file's own
    address; or repository and commit for a part whose from names a Git
    repository. A file the archive holds is its own entity, given its
    address as contentUrl; one it doesn't hold is described at its
    address, and with none isn't described (the manifest records it by
    name, size, and SHA-256)."""
    out, addresses = [], {}
    for given in upstreams or []:
        part = _text(given.get("part"))
        repository = _address(given.get("repository"), identifiers.url)
        if repository:
            work = {"@id": repository, "@type": "CreativeWork", "name": repository,
                    "description": f"The Git repository the part {part}'s sources are "
                                   "fetched from, at its commit."}
            if _text(given.get("commit")):
                work["version"] = _text(given["commit"])
            out.append(graph.add(work))
            continue
        path = _text(given.get("path"))
        if not path:
            continue
        address = _address(given.get("url"), identifiers.url)
        if given.get("held"):
            if address:
                addresses[path] = address
            out.append({"@id": file_id(path)})
        elif address:
            out.append(graph.add({
                "@id": address, "@type": "CreativeWork", "name": path.rsplit("/", 1)[-1],
                "encodingFormat": media_type(path), "contentSize": str(given.get("size") or ""),
                "description": f"The file the part {part}'s sources were unpacked from, not "
                               f"held in this archive; ti-archive.yaml gives its SHA-256."}))
    return out, addresses


def _run(graph, root, run):
    """The build an archive with outputs holds, as Process Run Crate
    describes one run: a CreateAction the root mentions, TextbookImprover
    its instrument with the programs and packages the record names as its
    requirements, the inputs the run read its object, the outputs and
    reports its result, its end the record's moment, and its agent only
    where packing was given one; each EPUB's accessibility claims on its
    entity."""
    graph.add({"@id": PROCESS, "@type": ["CreativeWork", "Profile"],
               "name": "Process Run Crate", "version": PROCESS.rsplit("/", 1)[-1]})
    root["conformsTo"] = {"@id": PROCESS}
    made = run.get("textbookimprover") if isinstance(run.get("textbookimprover"), dict) else {}
    commit = _text(made.get("commit"))
    version = _text(made.get("version")) or "unknown"
    requirements = []
    for group, page in (("tools", None), ("packages", "https://pypi.org/project/")):
        for name, value in sorted((run.get(group) or {}).items()):
            name, value = _text(name), _text(value)
            if not name or not value:
                continue
            url = TOOL_PAGES.get(name.lower()) or (page + name + "/" if page else "")
            # An absolute @id, as Process Run Crate recommends: a package's
            # release page, a program's own page (named, where two share
            # one), or a local one for a program it has none for.
            if page and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", value):
                ident = url + value + "/"
            elif url:
                ident = url + ("#" + name if sum(1 for v in TOOL_PAGES.values()
                                                  if v == url) > 1 else "")
            else:
                ident = graph.local(group[:-1], name)
            # version, not softwareVersion: RO-Crate 1.3 asks for it, and
            # Process Run Crate takes either.
            entity = {"@id": ident, "@type": "SoftwareApplication", "name": name,
                      "version": _shown(value)}
            if url:
                entity["url"] = url
            requirements.append(graph.add(entity))
    python = run.get("python") if isinstance(run.get("python"), dict) else {}
    if _text(python.get("version")):
        requirements.append(graph.add({
            "@id": TOOL_PAGES["python"], "@type": "SoftwareApplication",
            "name": _text(python.get("implementation")) or "Python",
            "version": _text(python["version"]), "url": TOOL_PAGES["python"]}))
    tool = {"@id": f"{REPOSITORY}/commit/{commit}" if re.fullmatch(r"[0-9a-f]{40}", commit)
            else REPOSITORY, "@type": "SoftwareApplication", "name": "TextbookImprover",
            "url": REPOSITORY, "version": version,
            "description": "Converts and checks open textbooks"
            + (f"; this build's commit {commit}" if commit else "")
            + ("; with changes not committed" if _text(made.get("changed")) == "yes" else "")
            + "."}
    if requirements:
        tool["softwareRequirements"] = requirements
    graph.add(tool)
    end = _text(run.get("end"))
    action = {"@id": "#build", "@type": "CreateAction",
              "name": f"The build of {root.get('name')}"
                      + (f", version {root['version']}" if root.get("version") else ""),
              "description": "TextbookImprover's run: "
                             + _shown(" ".join(run.get("command") or ["convert.py"]), 500),
              "instrument": {"@id": tool["@id"]}}
    # Only a build that ended well is packed, so no actionStatus: its
    # absence says it completed. The end as ISO 8601 with its offset.
    if end:
        action["endTime"] = end[:-1] + "+00:00" if end.endswith("Z") else end
    if run.get("inputs"):
        action["object"] = [{"@id": file_id(p)} for p in run["inputs"]]
    if run.get("outputs"):
        action["result"] = [{"@id": file_id(p)} for p in run["outputs"]]
    if _text(run.get("built by")):
        # Known by an ORCID iD where packing was given one, as the book's
        # people are, so the same person named twice is one entity.
        who = {"name": _text(run["built by"])}
        if _text(run.get("built by orcid")):
            who["orcid"] = run["built by orcid"]
            action["agent"] = graph.person(who)
        else:
            action["agent"] = graph.add({"@id": "#built-by", "@type": "Person",
                                         "name": who["name"]})
    root["mentions"] = graph.add(action)
    for path, claims in (run.get("accessibility") or {}).items():
        entity = graph.entities.get(file_id(path))
        if entity is None:
            continue
        for key, values in claims.items():
            entity[key] = values if len(values) > 1 else values[0]


def text(made):
    """The crate as ro-crate-metadata.json's text."""
    return json.dumps(made, ensure_ascii=False, indent=2) + "\n"


# -- checking -----------------------------------------------------------------

def _types(entity):
    found = entity.get("@type")
    return found if isinstance(found, list) else [found]


def _shown(text, longest=120):
    text = "".join(c if c.isprintable() else repr(c)[1:-1] for c in str(text))
    return text if len(text) <= longest else text[:longest - 1] + "…"


def check(folder):
    """(problems, warnings) for the crate in folder, as this module's
    description says, or None where folder has no ro-crate-metadata.json."""
    path = os.path.join(folder, NAME)
    if not os.path.lexists(path):
        return None
    problems, warnings = [], []
    if os.path.islink(path) or not os.path.isfile(path):
        return [f"{NAME} isn't a file"], warnings
    if os.path.getsize(path) > LONGEST:
        return [f"{NAME} is larger than {LONGEST >> 20} MB"], warnings
    try:
        with open(path, "rb") as fh:
            made = json.loads(fh.read().decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError) as error:
        return [f"{NAME} isn't JSON ({_shown(error)})"], warnings
    if not isinstance(made, dict) or "@context" not in made \
            or not isinstance(made.get("@graph"), list):
        return [f"{NAME} isn't an object with @context and a @graph list"], warnings
    entities = {}
    for number, entity in enumerate(made["@graph"], 1):
        if not isinstance(entity, dict) or not isinstance(entity.get("@id"), str):
            problems.append(f"entity {number} of the @graph has no @id")
            continue
        if entity["@id"] in entities:
            problems.append(f"{_shown(entity['@id'])} is in the @graph twice")
        entities[entity["@id"]] = entity
    descriptor = entities.get(NAME)
    if descriptor is None:
        problems.append(f"the @graph has no metadata descriptor, {NAME}")
        return problems, warnings
    about = descriptor.get("about")
    root_id = about.get("@id") if isinstance(about, dict) else None
    root = entities.get(root_id) if isinstance(root_id, str) else None
    if root is None:
        problems.append("the metadata descriptor's about names no entity of the @graph")
        return problems, warnings
    if "Dataset" not in _types(root):
        problems.append("the root isn't a Dataset")
    for key in ("name", "description", "datePublished", "license"):
        if root.get(key) in (None, "", []):
            problems.append(f"the root has no {key}")
    conforms = descriptor.get("conformsTo")
    named = [c.get("@id") for c in (conforms if isinstance(conforms, list) else [conforms])
             if isinstance(c, dict)]
    if not any(isinstance(c, str) and c.startswith("https://w3id.org/ro/crate/") for c in named):
        warnings.append("its metadata descriptor doesn't say which RO-Crate it conforms to")
    real = os.path.realpath(folder)
    for key, entity in entities.items():
        kinds = _types(entity)
        if not ("File" in kinds or "Dataset" in kinds) or key in (NAME, root_id) \
                or key.startswith("#") or urlsplit(key).scheme:
            continue
        local = unicodedata.normalize("NFC", unquote(key))
        pieces = [p for p in local.split("/") if p]
        if local.startswith("/") or ".." in pieces or not pieces:
            problems.append(f"{_shown(key)} isn't a path inside the crate")
            continue
        full = os.path.join(folder, *pieces)
        inside = os.path.realpath(full)
        if not (inside == real or inside.startswith(real.rstrip(os.sep) + os.sep)):
            problems.append(f"{_shown(key)} leads out of the crate")
        elif "File" in kinds and not os.path.isfile(full):
            problems.append(f"{_shown(key)} is a File the crate doesn't hold")
        elif "File" not in kinds and not os.path.isdir(full):
            problems.append(f"{_shown(key)} is a Dataset the crate has no folder for")
    return problems, warnings

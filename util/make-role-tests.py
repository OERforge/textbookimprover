#!/usr/bin/env python3
"""
make-role-tests.py -- build Common Cartridges whose pages carry each set of
roles a resource can have, to find out which an LMS hides from learners
and which a learner can still open from a link.

    python3 make-role-tests.py -o /some/directory

Two cartridges, one module of seven pages each, every file under a content
folder as TextbookImprover's packager puts them:

  role-test.imscc        the seven pages, A to G, with the roles below
  role-test-dot.imscc    the same, with page C's file in a folder whose
                         name begins with a dot (.hidden/), for D2L's
                         UseDotPrefixProtection

  Page  Roles, in order        Viewable by, per the specification
  A     none                   everyone
  B     Learner                learners
  C     Instructor             instructors
  D     Mentor                 mentors
  E     Instructor, Learner    instructors and learners
  F     Learner, Instructor    learners and instructors
  G     Instructor, Mentor     instructors and mentors

Page A links to every other page's file. Import a cartridge into a course,
then, signed in as a learner or impersonating one (a view as a learner
can show what a learner wouldn't see), note for each page whether it's
listed in the course and whether A's link to it opens it. Canvas and
Moodle read only a resource's first role, so E and F tell them apart from
an LMS that reads them all; D tells whether Mentor hides a page. Each page
names itself and its roles in its heading, so what opened is plain without
reading the manifest.

TextbookImprover writes roles only where a page's audience leaves learners
out, Instructor before Mentor (build-cartridge.py): pages C, D, and G, and
A for a page for everyone or with learners in its audience. B, E, and F
are here to show what an LMS does with a cartridge another tool wrote.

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

import argparse
import os
import sys
import zipfile
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
import projectpaths  # noqa: E402

IDENTIFIER = "cc-role-test"
TITLE = "Role Test"
PREFIX = "role-test"     # the content folder every file is under

# (letter, roles in order, who the specification lets view it)
PAGES = [
    ("A", (), "everyone"),
    ("B", ("Learner",), "learners"),
    ("C", ("Instructor",), "instructors"),
    ("D", ("Mentor",), "mentors"),
    ("E", ("Instructor", "Learner"), "instructors and learners"),
    ("F", ("Learner", "Instructor"), "learners and instructors"),
    ("G", ("Instructor", "Mentor"), "instructors and mentors"),
]

MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{identifier}"
  xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"
  xmlns:lom="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/resource"
  xmlns:lomimscc="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1 \
http://www.imsglobal.org/profile/cc/ccv1p1/ccv1p1_imscp_v1p2_v1p0.xsd \
http://ltsc.ieee.org/xsd/imsccv1p1/LOM/resource \
http://www.imsglobal.org/profile/cc/ccv1p1/LOM/ccv1p1_lomresource_v1p0.xsd \
http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest \
http://www.imsglobal.org/profile/cc/ccv1p1/LOM/ccv1p1_lommanifest_v1p0.xsd">
  <metadata>
    <schema>IMS Common Cartridge</schema>
    <schemaversion>1.1.0</schemaversion>
    <lomimscc:lom>
      <lomimscc:general>
        <lomimscc:title>
          <lomimscc:string>{title}</lomimscc:string>
        </lomimscc:title>
        <lomimscc:description>
          <lomimscc:string>{description}</lomimscc:string>
        </lomimscc:description>
        <lomimscc:language>en</lomimscc:language>
      </lomimscc:general>
      <lomimscc:lifeCycle>
        <lomimscc:contribute>
          <lomimscc:date>
            <lomimscc:dateTime>2026-11-28</lomimscc:dateTime>
          </lomimscc:date>
        </lomimscc:contribute>
      </lomimscc:lifeCycle>
    </lomimscc:lom>
  </metadata>
  <organizations>
    <organization identifier="org-{identifier}" structure="rooted-hierarchy">
      <item identifier="root">
        <item identifier="group-roles">
          <title>{title}</title>
{items}        </item>
      </item>
    </organization>
  </organizations>
  <resources>
{resources}  </resources>
</manifest>
"""

PAGE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" lang="en" xml:lang="en">
<head>
  <meta charset="utf-8" />
  <title>{title}</title>
</head>
<body>
  <h1>{title}</h1>
  <p>{about}</p>
{links}</body>
</html>
"""


def roles_text(roles):
    return ", ".join(roles) if roles else "no roles"


def title_of(letter, roles):
    return f"Page {letter}: {roles_text(roles)}"


def href_of(letter, dot):
    """Page C's file in a dot folder for the second cartridge; every other
    file, and every file of the first, beside it in the content folder."""
    if dot and letter == "C":
        return f"{PREFIX}/.hidden/page-c.html"
    return f"{PREFIX}/page-{letter.lower()}.html"


def relative(start, target):
    return os.path.relpath(target, os.path.dirname(start)).replace(os.sep, "/")


def page_xml(letter, roles, viewers, dot):
    about = (f"The specification lets {viewers} view this page. Its resource's roles, "
             f"in order: {roles_text(roles)}.")
    links = ""
    if letter == "A":
        here = href_of("A", dot)
        rows = "".join(
            f'    <li><a href="{escape(relative(here, href_of(l, dot)))}">'
            f"{escape(title_of(l, r))}</a> (for {escape(v)})</li>\n"
            for l, r, v in PAGES if l != "A")
        links = ("  <p>Signed in as a learner, open each link and note whether the page "
                 "opens, and whether it's listed in the course.</p>\n"
                 f"  <ul>\n{rows}  </ul>\n")
    return PAGE.format(title=escape(title_of(letter, roles)), about=escape(about),
                       links=links)


def items_xml():
    lines = []
    for letter, roles, _ in PAGES:
        lines.append(f'          <item identifier="item-{letter.lower()}" '
                     f'identifierref="res-{letter.lower()}">')
        lines.append(f"            <title>{escape(title_of(letter, roles))}</title>")
        lines.append("          </item>")
    return "\n".join(lines) + "\n"


def metadata_xml(roles):
    """A resource's roles as build-cartridge.py writes them, in CC 1.1's
    resource profile of LOM, or nothing for a resource with none."""
    if not roles:
        return ""
    lines = ["      <metadata>", "        <lom:lom>", "          <lom:educational>"]
    for role in roles:
        lines += ["            <lom:intendedEndUserRole>",
                  "              <lom:source>IMSGLC_CC_Rolesv1p1</lom:source>",
                  f"              <lom:value>{role}</lom:value>",
                  "            </lom:intendedEndUserRole>"]
    lines += ["          </lom:educational>", "        </lom:lom>", "      </metadata>"]
    return "\n".join(lines) + "\n"


def resources_xml(dot):
    lines = []
    for letter, roles, _ in PAGES:
        href = href_of(letter, dot)
        lines.append(f'    <resource identifier="res-{letter.lower()}" '
                     f'type="webcontent" href="{href}">')
        meta = metadata_xml(roles)
        if meta:
            lines.append(meta.rstrip("\n"))
        lines.append(f'      <file href="{href}"/>')
        lines.append("    </resource>")
    return "\n".join(lines) + "\n"


def build(out_dir, name, dot):
    path = os.path.join(out_dir, name + ".imscc")
    note = ("page C's file in a folder named .hidden" if dot
            else "every page's file in the content folder")
    manifest = MANIFEST.format(
        identifier=IDENTIFIER + ("-dot" if dot else ""), title=TITLE,
        description=f"Role test: seven pages with each set of roles, {note}.",
        items=items_xml(), resources=resources_xml(dot))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("imsmanifest.xml", manifest)
        for letter, roles, viewers in PAGES:
            archive.writestr(href_of(letter, dot), page_xml(letter, roles, viewers, dot))
    return path, note


def main():
    # Every message shows a control character as its escape (projectpaths.shown).
    projectpaths.name_from_project(stdout=True)
    parser = argparse.ArgumentParser(
        description="Build two cartridges for a test of what an LMS does with a "
                    "resource's roles.")
    parser.add_argument("-o", "--out-dir", default=".",
                        help="where to write them (default: .)")
    args = parser.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    for name, dot in (("role-test", False), ("role-test-dot", True)):
        path, note = build(args.out_dir, name, dot)
        print(f"{path}  ({os.path.getsize(path)} bytes)  {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""
A Calibre plug-in that remediates an EPUB with TextbookImprover: the book's
EPUB is given to TextbookImprover's bin/remediate-epub.py, a person answers
what only a person can (what a picture shows, which cells head a table), and
the remediated EPUB replaces the book's EPUB in the library, where Calibre
keeps the old one as the book's ORIGINAL_EPUB.

TextbookImprover isn't inside this plug-in, which can't do without it: it's
installed apart (docs/installation.md), on Windows in WSL. docs/calibre.md
says how to set the two up.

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

from calibre.customize import InterfaceActionBase


class TextbookImproverPlugin(InterfaceActionBase):
    """What Calibre reads of the plug-in before any of its window is wanted,
    from its command-line tools too."""

    name = "TextbookImprover"
    description = ("Remediate an EPUB with TextbookImprover: give its pages the language, titles, "
                   "table headers, and picture descriptions a screen reader needs. Needs "
                   "TextbookImprover itself, installed apart.")
    supported_platforms = ["windows", "osx", "linux"]
    author = "Robert Szarka"
    version = (0, 1, 3)
    minimum_calibre_version = (6, 0, 0)
    actual_plugin = "calibre_plugins.textbookimprover.action:RemediateAction"

    def is_customizable(self):
        return True

    def config_widget(self):
        # Imported here, not above: it needs Calibre's window, which its
        # command-line tools haven't.
        from calibre_plugins.textbookimprover.config import Settings
        return Settings()

    def save_settings(self, config_widget):
        config_widget.save()

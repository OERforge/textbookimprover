"""How much a program trusts a book, in one option: --paranoid and
--dont-blame-ti.

--paranoid sets each option a program has to the strictest it takes:
--trust-latex no, --active-content refuse, the sandbox on, no
.latexmkrc, no picture by URL, and https: alone. --dont-blame-ti sets
each to the loosest, and the program says at its start what's given up.
Neither touches the limits (--max-memory and the rest). An option given
beside a preset wins over it; one looser than the preset is named, and
so is any option that names a folder or a variable (--allow-read,
--sandbox-read) given beside --paranoid, which no preset sets:

    presets.add_options(parser)
    latextrust.add_option(parser)          # default None: given or not
    args = parser.parse_args()
    settled = presets.settle(args, {"trust_latex": "onlysafe"})
    for line in settled.lines():
        print(line, file=sys.stderr)
    if "insecure_urls" in settled.explicit and not args.fetch: ...

A program declares each option a preset sets with default None, so that
one given can be told from one not; settle() then gives each its value:
the one given, else the preset's, else the program's own default. With
no preset, against (convert.py given an archive: --trust-latex onlysafe)
stands for one, so that a looser option given is named all the same.

Copyright (C) 2026 Robert Szarka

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

PARANOID = "paranoid"
DONT_BLAME = "dont-blame-ti"
# Each option a preset sets: its name on the command line, its values
# from the strictest to the loosest (a flag's False, then True), and
# what it means at its loosest, which --dont-blame-ti says it gives up.
SET = collections.OrderedDict([
    ("trust_latex", ("--trust-latex", ("no", "onlymath", "onlysafe", "yes"),
                     "the book's LaTeX runs as it is (--trust-latex yes)")),
    ("trust_latexmkrc", ("--trust-latexmkrc", (False, True),
                         "a LaTeX book's latexmk settings run as Perl (--trust-latexmkrc)")),
    ("active_content", ("--active-content", ("refuse", "strip", "allow"),
                        "what can run in a reader's browser or a document's reader is kept "
                        "(--active-content allow)")),
    ("no_sandbox", ("--no-sandbox", (False, True),
                    "nothing is sandboxed, so what the book makes the programs it starts do "
                    "reaches your files and the network (--no-sandbox)")),
    ("allow_remote_pictures", ("--allow-remote-pictures", (False, True),
                               "a picture a page names by URL is fetched where it's built and "
                               "read (--allow-remote-pictures)")),
    ("insecure_urls", ("--insecure-urls", (False, True),
                       "http: addresses and certificates that aren't valid are taken "
                       "(--insecure-urls)")),
])
# What --paranoid's value of a flag is, in words, for the line that names
# an option given looser than it.
STRICT_WORDS = {
    "trust_latexmkrc": "runs no .latexmkrc",
    "no_sandbox": "keeps the sandbox on",
    "allow_remote_pictures": "refuses a picture by URL",
    "insecure_urls": "takes https: addresses with valid certificates alone",
}
# Options no preset sets, since each names a folder or a variable: given
# beside --paranoid, each loosens it, and what --paranoid keeps instead.
WIDENING = collections.OrderedDict([
    ("allow_read", ("--allow-read", "lets LaTeX read nothing outside the project")),
    ("allow_read_anyway", ("--allow-read-anyway",
                           "lets LaTeX read nothing outside the project")),
    ("sandbox_read", ("--sandbox-read", "shows the sandbox nothing more")),
    ("sandbox_env", ("--sandbox-env", "keeps no more variables in the sandbox")),
])


def add_options(parser):
    """--paranoid and --dont-blame-ti, one or the other, as dest preset."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--paranoid", dest="preset", action="store_const", const=PARANOID,
                       help="trust the book as little as this program can: --trust-latex "
                            "no, --active-content refuse, the sandbox on, no .latexmkrc, no "
                            "picture by URL, and https: alone, for each of those it has; an "
                            "option given wins, one looser said. It grows as protections are "
                            "added, so a book it took may be refused after an upgrade")
    group.add_argument("--dont-blame-ti", dest="preset", action="store_const",
                       const=DONT_BLAME,
                       help="trust the book wholly: --trust-latex yes, --trust-latexmkrc, "
                            "--active-content allow, --no-sandbox, --allow-remote-pictures, "
                            "and --insecure-urls, for each of those it has, said at the "
                            "start; an option given wins. For a book you trust, on a machine "
                            "you don't mind")


def rank(dest, value):
    """How loose value is among dest's values, 0 the strictest."""
    return SET[dest][1].index(value)


def written(dest, value):
    """The option as it's written with value: --trust-latex onlysafe,
    --no-sandbox; a flag's False as STRICT_WORDS says it."""
    name, values, _ = SET[dest]
    if values == (False, True):
        return name if value else STRICT_WORDS.get(dest, f"no {name}")
    return f"{name} {value}"


class Settled:
    """What settle() made of a command line: preset (PARANOID, DONT_BLAME,
    or None); explicit, the dests given; looser, [(dest, value, against)]
    for each given looser than the preset (against None for one of
    WIDENING's); source, what stood for the preset; and args, the
    command line settled, read again when the lines are said, so a value
    the program changed after (a .latexmkrc with no LaTeX book built) is
    said as it is."""

    def __init__(self, preset, explicit, looser, source, args):
        self.preset = preset
        self.explicit = explicit
        self.looser = looser
        self.source = source
        self.args = args

    def named(self, args, dest):
        """dest's value as said in a message: --trust-latex no, and where the
        preset gave it, --paranoid's --trust-latex no."""
        said = written(dest, getattr(args, dest))
        if dest not in self.explicit and self.preset:
            return f"--{self.preset}'s {said}"
        return said

    def looser_written(self):
        """Each option given looser than the preset, as it's written
        (--trust-latex yes, --no-sandbox, --sandbox-read), for the build
        record."""
        return [WIDENING[dest][0] if dest in WIDENING else written(dest, value)
                for dest, value, _ in self.looser]

    def lines(self):
        """The warnings to say at the program's start: --dont-blame-ti's
        what's given up, and each option looser than the preset."""
        out = []
        given_up = [loose for dest, (_, values, loose) in SET.items()
                    if hasattr(self.args, dest) and getattr(self.args, dest) == values[-1]]
        if self.preset == DONT_BLAME and given_up:
            out.append("WARNING: --dont-blame-ti: " + "; ".join(given_up)
                       + ". For a book you trust, on a machine you don't mind: what it does "
                       "then is the book's doing, not TextbookImprover's.")
        wins = "an option given wins over " + ("the preset." if self.preset else "it.")
        for dest, value, against in self.looser:
            if dest in WIDENING:
                name, kept = WIDENING[dest]
                out.append(f"WARNING: {name} loosens {self.source}, which {kept}: {wins}")
            elif SET[dest][1] == (False, True):
                out.append(f"WARNING: {written(dest, value)} loosens {self.source}, which "
                           f"{written(dest, against)}: {wins}")
            else:
                out.append(f"WARNING: {written(dest, value)} loosens {self.source}, which "
                           f"is {written(dest, against)}: {wins}"
                           if not self.preset else
                           f"WARNING: {written(dest, value)} loosens {self.source}, which "
                           f"sets {written(dest, against)}: {wins}")
        return out


def settle(args, defaults=None, against=None, against_source=None):
    """Give each option of SET that args has its value, in place: the one
    given, else the preset's, else defaults' (a flag's False, a valued
    option's its loosest), and return Settled. against: {dest: value}
    standing for a preset where none is given (against_source, its words),
    so a looser option given is named."""
    defaults = defaults or {}
    preset = getattr(args, "preset", None)
    explicit, looser = set(), []
    source = f"--{preset}" if preset else against_source
    for dest, (_, values, _) in SET.items():
        if not hasattr(args, dest):
            continue
        value = getattr(args, dest)
        if value is not None:
            explicit.add(dest)
        elif preset == PARANOID:
            value = values[0]
        elif preset == DONT_BLAME:
            value = values[-1]
        else:
            value = defaults.get(dest, values[0] if values == (False, True) else values[-1])
        setattr(args, dest, value)
        bar = values[0] if preset == PARANOID else (against or {}).get(dest) \
            if not preset else None
        if dest in explicit and bar is not None and rank(dest, value) > rank(dest, bar):
            looser.append((dest, value, bar))
    if preset == PARANOID:
        for dest in WIDENING:
            if getattr(args, dest, None):
                looser.append((dest, getattr(args, dest), None))
    return Settled(preset, explicit, looser, source, args)

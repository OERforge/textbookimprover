"""
linematch.py -- the lines two texts share, matched within a bound.

difflib's SequenceMatcher finds the longest run of lines two texts share,
then does the same on each side of it, and each search weighs every pair
of places a line is in on both sides: lines alike, a stranger's runs of
them or a book's blank lines, cost the square of their number for each
run found, and up to the cube in all. Measured as the merge and the
comparison call it, 8,000 lines, every other one of a hundred kinds
alike, took 49 seconds; and as the stop's place calls it, every line
weighed (autojunk off), 1,000 lines of a stranger's with every other one
changed 10 seconds, and 32,000 of a book's shape 22.

Matcher is difflib's SequenceMatcher with its matching runs found by
blocks(): as difflib finds them where the texts are small enough
(WHOLE_PAIRS); and elsewhere held first at the lines both keep at their
start and end and at those each has once, in an order both keep (as
patience diff holds them), and matched only between those, each stretch
within SEGMENT_PAIRS and all within a share of the texts' length, a
stretch past either left unmatched, as changed. unified_diff() is
difflib's, through it.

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

import bisect
import difflib

# Texts whose lines make at most this many pairs are matched whole, as
# difflib matches them: 316 lines of a stranger's, 0.4 seconds at most.
WHOLE_PAIRS = 100000
# A stretch between two held lines is matched if its lines make at most
# this many pairs, and the stretches matched make at most PAIRS_PER_LINE
# pairs for each line of the two texts, past WHOLE_PAIRS.
SEGMENT_PAIRS = 40000
PAIRS_PER_LINE = 10


def blocks(a, b, autojunk=True):
    """(blocks, unmatched): the runs a and b share, as difflib's
    get_matching_blocks gives them, (i, j, n) ending with (len(a), len(b),
    0); and the stretches (i1, i2, j1, j2) left unmatched for time."""
    if len(a) * len(b) <= WHOLE_PAIRS:
        return difflib.SequenceMatcher(None, a, b, autojunk).get_matching_blocks(), []
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    end = 0
    while end < min(len(a), len(b)) - start and a[len(a) - 1 - end] == b[len(b) - 1 - end]:
        end += 1
    found, unmatched = [(0, 0, start)] if start else [], []
    budget = WHOLE_PAIRS + PAIRS_PER_LINE * (len(a) + len(b))
    previous_i = previous_j = start - 1
    for i, j in held(a, b, start, end) + [(len(a) - end, len(b) - end)]:
        i1, i2, j1, j2 = previous_i + 1, i, previous_j + 1, j
        if i1 < i2 and j1 < j2:
            weight = (i2 - i1) * (j2 - j1)
            if weight <= SEGMENT_PAIRS and weight <= budget:
                budget -= weight
                found += [(i1 + x, j1 + y, n) for x, y, n in difflib.SequenceMatcher(
                    None, a[i1:i2], b[j1:j2], autojunk).get_matching_blocks() if n]
            else:
                unmatched.append((i1, i2, j1, j2))
        if i < len(a) - end:
            found.append((i, j, 1))
        previous_i, previous_j = i, j
    if end:
        found.append((len(a) - end, len(b) - end, end))
    joined = []
    for i, j, n in found:
        if joined and joined[-1][0] + joined[-1][2] == i and joined[-1][1] + joined[-1][2] == j:
            joined[-1] = (joined[-1][0], joined[-1][1], joined[-1][2] + n)
        else:
            joined.append((i, j, n))
    joined.append((len(a), len(b), 0))
    return [difflib.Match(*m) for m in joined], unmatched


def held(a, b, start, end):
    """[(i, j)]: the lines between a's and b's first start and last end
    lines that each has once there, the longest run of them in an order
    both keep (found by bisection), by their places in a and b."""
    counts, firsts = ({}, {}), ({}, {})
    for side, text, (low, high) in ((0, a, (start, len(a) - end)),
                                    (1, b, (start, len(b) - end))):
        for index in range(low, high):
            line = text[index]
            counts[side][line] = counts[side].get(line, 0) + 1
            firsts[side].setdefault(line, index)
    pairs = sorted((firsts[1][line], firsts[0][line]) for line in firsts[1]
                   if counts[1][line] == 1 and counts[0].get(line) == 1)
    tails, tail_at, before = [], [], []
    for n, (_, i) in enumerate(pairs):
        k = bisect.bisect_left(tails, i)
        before.append(tail_at[k - 1] if k else -1)
        if k == len(tails):
            tails.append(i)
            tail_at.append(n)
        else:
            tails[k] = i
            tail_at[k] = n
    run, n = [], tail_at[-1] if tail_at else -1
    while n >= 0:
        j, i = pairs[n]
        run.append((i, j))
        n = before[n]
    run.reverse()
    return run


class Matcher(difflib.SequenceMatcher):
    """difflib's SequenceMatcher of the lists a and b, its matching runs
    found by blocks(); unmatched, once they're asked for, the stretches
    left unmatched for time."""

    def __init__(self, a, b, autojunk=True):
        self.unmatched = []
        super().__init__(None, a, b, autojunk)

    def get_matching_blocks(self):
        if self.matching_blocks is None:
            self.matching_blocks, self.unmatched = blocks(self.a, self.b, self.autojunk)
        return self.matching_blocks


def _range(start, stop):
    # A hunk's range as diff -u writes it (difflib's _format_range_unified).
    beginning, length = start + 1, stop - start
    if length == 1:
        return "%d" % beginning
    if not length:
        beginning -= 1
    return "%d,%d" % (beginning, length)


def unified_diff(a, b, fromfile="", tofile="", n=3, lineterm="\n"):
    """difflib.unified_diff's lines for the lists of lines a and b, their
    runs matched by Matcher."""
    started = False
    for group in Matcher(a, b).get_grouped_opcodes(n):
        if not started:
            started = True
            yield "--- %s%s" % (fromfile, lineterm)
            yield "+++ %s%s" % (tofile, lineterm)
        first, last = group[0], group[-1]
        yield "@@ -%s +%s @@%s" % (_range(first[1], last[2]), _range(first[3], last[4]), lineterm)
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                for line in a[i1:i2]:
                    yield " " + line
                continue
            if tag in ("replace", "delete"):
                for line in a[i1:i2]:
                    yield "-" + line
            if tag in ("replace", "insert"):
                for line in b[j1:j2]:
                    yield "+" + line

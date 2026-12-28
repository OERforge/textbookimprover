#!/usr/bin/env python3
"""Formulas as MathJax drew them, read back: lib/mathjax.py.

The renderings in tests/fixtures/mathjax/renderings.json are what MathJax
2.7, 3.2, and 4.1 themselves produced for three formulas (a sub- and
superscript and a fraction; a square root and a two-case table; a sum with
limits and a cube root), in CommonHTML and SVG, with the MathML they hide
for screen readers and without it. Each is read back and handed to
Pandoc, and the TeX Pandoc gets must match what it gets from MathJax's own
MathML for the formula (or the formula's source, where the TeX itself was
recovered). No real page of these kinds has been read yet, so the path is
rated as needing more testing in docs/formats.md.

The renderings in tests/fixtures/mathjax/tables.json are of six formulas
that turn on how a table's cells are set in their columns, on an operator
MathJax draws nothing for, and on the spaces at the ends of a formula's
text, MathJax 2's HTML-CSS among them, drawn in a browser: what a
rendering names of a cell's place must come back, and each space.

Needs html5lib or lxml, and Pandoc.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

# Pandoc 3.14 looks in the folders PANDOC_DATA_DIRS names for templates,
# init.lua, and its other data files, and --data-dir doesn't stop it. The
# suites check TextbookImprover, not what a machine has put there.
os.environ.pop("PANDOC_DATA_DIRS", None)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, HERE)

from checkprint import print  # noqa: A004,E402
import laidout  # noqa: E402

# Where a project's files are is lib/projectpaths.py's to say.
P = laidout.project


def pandoc_tex(html):
    run = subprocess.run(["pandoc", "-f", "html", "-t", "json"],
                         input="<html><body>" + html + "</body></html>",
                         capture_output=True, text=True)
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("t") == "Math":
                found.append(node["c"][1])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(json.loads(run.stdout)["blocks"])
    return found


def same(a, b):
    def norm(tex):
        # Pandoc writes a brace before a table of two columns set at the
        # left, with nothing to close it, as cases. Which side has that
        # differs: Pandoc 3.15 reads it from MathJax's own MathML, which
        # says it once for the table, and 3.14 and 3.13 don't; every one
        # reads it from a rebuilt cell that says it; and an SVG rendering
        # doesn't say. table_checks() holds each to its own.
        tex = tex.replace("\\begin{cases}", "\\{\\begin{matrix}") \
                 .replace("\\end{cases}", "\\end{matrix}")
        tex = re.sub(r"\\(left|right|limits)", "", tex)
        return re.sub(r"[\s{}.]", "", tex)
    return [norm(x) for x in a] == [norm(x) for x in b]


def variants(samples):
    """{name: (expected route, [three renderings])}."""
    out = {}
    for key, htmls in samples.items():
        if not key.startswith(("mj3", "mj4")):
            continue
        version, jax, hidden = key.split("-")
        if hidden == "mml":
            route = "hidden-mathml"
        elif version == "mj4":
            route = "tex"                  # MathJax 4 writes data-latex
        else:
            route = "rebuilt"
        out[key] = (route, htmls)
        if version == "mj4" and hidden == "bare":
            out[key + "-nolatex"] = ("rebuilt", [
                re.sub(r'\sdata-latex="[^"]*"', "", h) for h in htmls])
    chtml, svg, mml = samples["mj2-chtml"], samples["mj2-svg"], samples["mj2-mml"]
    out["mj2-chtml-bare"] = ("rebuilt", chtml)
    out["mj2-chtml-mml"] = ("hidden-mathml", [
        '<span class="mjx-chtml MathJax_CHTML"><span class="mjx-math" '
        'aria-hidden="true">%s</span><span class="MJX_Assistive_MathML">%s'
        '</span></span>' % (re.sub(r"^<span class=.mjx-chtml[^>]*>|</span>$",
                                   "", h), m) for h, m in zip(chtml, mml)])
    out["mj2-svg-title"] = ("tex", ['<span class="MathJax_SVG">%s</span>' % h
                                    for h in svg])
    out["mj2-svg-bare"] = ("lost", [
        '<span class="MathJax_SVG">%s</span>'
        % re.sub(r"<title[^>]*>.*?</title>", "", h, flags=re.S) for h in svg])
    # A formula written in MathML, as MathJax 2 leaves it: its rendering,
    # then the source in a <script type="math/mml">, which Pandoc doesn't
    # read; the formula had been dropped with the rendering.
    out["mj2-chtml-script"] = ("mml-follows", [
        '%s<script type="math/mml" id="MathJax-Element-%d">%s</script>' % (h, i, m)
        for i, (h, m) in enumerate(zip(chtml, mml), start=1)])
    # A script of a kind Pandoc doesn't read either, AsciiMath's, after a
    # rendering: the rendering is read, where it had been dropped for it.
    out["mj2-chtml-asciimath"] = ("rebuilt", [
        '%s<script type="math/asciimath" id="MathJax-Element-%d">x</script>' % (h, i)
        for i, h in enumerate(chtml, start=1)])
    return out


LABELS = {"mj2": "MathJax 2", "mj3": "MathJax 3", "mj4": "MathJax 4",
          "chtml": "CommonHTML", "svg": "SVG", "mml": "with its hidden MathML",
          "bare": "without hidden MathML", "nolatex": "without data-latex",
          "title": "with a TeX title", "script": "with its math/mml script",
          "asciimath": "with an AsciiMath script"}


def rendering_checks(mathjax, samples):
    refs = [pandoc_tex(m) for m in samples["mj2-mml"]]
    sources = samples["_sources"]
    for name, (route, htmls) in sorted(variants(samples).items()):
        label = " ".join(LABELS.get(part, part) for part in name.split("-"))
        problems = []
        for i, html in enumerate(htmls):
            page, counts = mathjax.rebuilt(
                "<!DOCTYPE html><html><body><p>%s</p></body></html>" % html)
            taken = [k for k, n in counts.items() if n]
            if taken != [route]:
                problems.append("formula %d went %s" % (i + 1, taken))
                continue
            if route == "lost":
                if "[formula]" not in page:
                    problems.append("formula %d has no marker" % (i + 1))
                continue
            body = re.sub(r"^.*?<body>|</body>.*$", "", page, flags=re.S)
            got = pandoc_tex(body)
            if not same(got, [sources[i]] if route == "tex" else refs[i]):
                problems.append("formula %d read as %s" % (i + 1, got))
        yield ("%s: %s" % (label, route.replace("-", " ")), not problems,
               "; ".join(problems))


# The renderings that name how a cell is set in its column: MathJax 2's
# HTML-CSS in the box that places it, every CommonHTML in the cell's style.
NAMED = {"mj2-htmlcss": "MathJax 2 HTML-CSS", "mj2-chtml": "MathJax 2 CommonHTML",
         "mj3-chtml-bare": "MathJax 3 CommonHTML", "mj4-chtml-bare": "MathJax 4 CommonHTML"}
UNNAMED = {"mj3-svg-bare": "MathJax 3 SVG"}


def table_checks(mathjax, tables):
    """Tables and operators drawn as nothing, read back from a rendering's
    structure alone and handed to Pandoc."""
    refs = {name: pandoc_tex(mml) for name, mml in tables["mj2-mml"].items()}

    def read(family, name):
        html = re.sub(r'\sdata-latex="[^"]*"', "", tables[family][name])
        page, counts = mathjax.rebuilt(
            "<!DOCTYPE html><html><body><p>%s</p></body></html>" % html)
        if [k for k, n in counts.items() if n] != ["rebuilt"]:
            return "went %s" % [k for k, n in counts.items() if n]
        return " ".join(pandoc_tex(re.sub(r"^.*?<body>|</body>.*$", "", page,
                                          flags=re.S)))

    def held(families, name, test):
        """(ok, detail): test holds of what each family's rendering of the
        formula reads as."""
        wrong = ["%s read as %s" % (label, got) for label, got in
                 ((label, read(family, name)) for family, label in families.items())
                 if not test(got)]
        return not wrong, "; ".join(wrong)

    everything = dict(NAMED, **UNNAMED)
    yield ("a brace before a table set at the left is cases again, from a rendering "
           "that names how a cell is set",) + held(
               NAMED, "cases", lambda tex: "\\begin{cases}" in tex
               and "\\left" not in tex and "matrix" not in tex)
    yield ("and before a table set at the center it's a brace before a matrix",) + held(
        everything, "brace", lambda tex: "\\left\\{" in tex and "\\begin{matrix}" in tex
        and "\\right." in tex and "cases" not in tex)
    yield ("columns set at the right and the left are aligned again",) + held(
        NAMED, "aligned", lambda tex: "\\begin{aligned}" in tex)
    yield ("and an array keeps each column's place, a null delimiter before it",) + held(
        NAMED, "array", lambda tex: "\\left. \\begin{array}{rcl}" in tex
        and "\\right\\}" in tex)
    yield ("an SVG rendering names no cell's place, and its tables come back "
           "centered",) + held(
               UNNAMED, "cases", lambda tex: "\\left\\{" in tex
               and "\\begin{matrix}" in tex and "\\right." in tex)
    problems = []
    for name in tables["_sources"]:
        ok, detail = held(everything, name, lambda tex: "\\operatorname{}" not in tex)
        if not ok:
            problems.append(detail)
    ok, detail = held(everything, "nothing",
                      lambda tex: [tex] == [" ".join(refs["nothing"])]
                      and "\\sin x" in tex and "\\left. \\frac" in tex)
    if not ok:
        problems.append(detail)
    yield ("an operator drawn as nothing, a null delimiter or MathJax 2's function "
           "application, leaves nothing: no \\operatorname{}, and a formula of both "
           "reads as MathJax's own MathML does", not problems, "; ".join(problems))
    yield ("the space that begins or ends a formula's text, and the space ~ makes, are "
           "kept, each a no-break space in the rendering",) + held(
               everything, "text", lambda tex: [tex] == [" ".join(refs["text"])]
               and "\\text{~and~}" in tex and "y\\ z" in tex)


def pipeline_checks(samples):
    """A saved page with one formula that can be read back and one that
    can't, converted: MathML in the page, and the lost one reported. And
    a page of formulas MathJax 2 drew from MathML, each with its source
    after it, read from the source."""
    work = tempfile.mkdtemp()
    try:
        svg = re.sub(r"<title[^>]*>.*?</title>", "", samples["mj2-svg"][0],
                     flags=re.S)
        with open(P(work).source("saved.html"), "w", encoding="utf-8") as fh:
            fh.write('<!DOCTYPE html><html lang="en"><head><title>Saved</title>'
                     '</head><body><h1>Saved</h1><p>First %s, then '
                     '<span class="MathJax_SVG">%s</span>.</p></body></html>'
                     % (samples["mj3-chtml-bare"][0], svg))
        # MathJax 2's renderings of formulas written in MathML, each with
        # its source after it: one in the text, one displayed, whose source
        # doesn't say so, as where MathJax was told which were displays.
        mml = [re.sub(r"\s*\n\s*", "", m) for m in samples["mj2-mml"]]
        with open(P(work).source("source.html"), "w", encoding="utf-8") as fh:
            fh.write('<!DOCTYPE html><html lang="en"><head><title>Source</title>'
                     '</head><body><h1>Source</h1><p>First %s<script type="math/mml" '
                     'id="MathJax-Element-1">%s</script>, then:</p><div '
                     'class="MathJax_Display">%s</div><script type="math/mml" '
                     'id="MathJax-Element-2">%s</script></body></html>'
                     % (samples["mj2-chtml"][0], mml[0], samples["mj2-chtml"][1],
                        re.sub(r'\s*display="block"', "", mml[1])))
        with open(P(work).config_file(), "w") as fh:
            fh.write("targets:\n  html:\n    format: html\n")
        run = subprocess.run([sys.executable, os.path.join(ROOT, "bin",
                                                           "convert.py"),
                              "--no-sandbox", "--quiet", "--quick"], cwd=work, capture_output=True,
                             text=True, stdin=subprocess.DEVNULL)
        page = ""
        path = P(work).target_file("html", "saved.html")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                page = fh.read()
        report = ""
        path = P(work).report("output-check.csv")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                report = fh.read()
        yield ("converted, a formula that can be read back is MathML",
               page.count("<math") == 1 and "<msubsup>" in page,
               run.stderr[-300:])
        yield ("and one that can't is marked, said on the way, and reported",
               "[formula]" in page and "lost, marked [formula]" in run.stderr
               and "formula-lost" in report, run.stderr[-300:])
        source = ""
        path = P(work).target_file("html", "source.html")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
        yield ("a formula MathJax 2 kept as MathML in a math/mml script is read from it, "
               "once, in the text and displayed, a display's MathML marked as one, and said",
               source.count("<math") == 2 and "<msubsup>" in source and "<msqrt>" in source
               and len(re.findall(r'<math[^>]*display="block"', source)) == 1
               and "mjx-" not in source
               and "2 formula(s) dropped beside the MathML MathJax kept as their source"
               in run.stderr, run.stderr[-300:])
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    if not (importlib.util.find_spec("html5lib") or importlib.util.find_spec("lxml")):
        print("skip  no HTML parser (install html5lib, or lxml)")
        return 0
    if not shutil.which("pandoc"):
        print("skip  Pandoc is not on the path")
        return 0
    import mathjax
    with open(os.path.join(HERE, "fixtures", "mathjax", "renderings.json"),
              encoding="utf-8") as fh:
        samples = json.load(fh)
    with open(os.path.join(HERE, "fixtures", "mathjax", "tables.json"),
              encoding="utf-8") as fh:
        tables = json.load(fh)
    failures = total = 0
    for name, ok, detail in list(rendering_checks(mathjax, samples)) + list(
            table_checks(mathjax, tables)) + list(pipeline_checks(samples)):
        total += 1
        if ok:
            print("  ok    %s" % name)
        else:
            failures += 1
            print("  FAIL  %s" % name)
            if detail:
                print("          %s" % detail)
    if failures:
        print("%d of %d MathJax checks failed." % (failures, total))
        return 1
    print("all %d MathJax checks passed" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())

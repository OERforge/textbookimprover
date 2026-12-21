#!/usr/bin/env python3
"""Made tables.json from make-tables.js's tables-samples.json: run it in
the folder npm installed the three MathJax packages in, after the script.

MathJax 2's HTML-CSS output measures its fonts, so it needs a browser:
each formula is drawn by mathjax-node's own copy of MathJax 2 in Chromium,
through Playwright, and kept as a page saved as .mhtml has it, without
the script that held its TeX. An SVG's glyph outlines are stripped.
"""
import json
import pathlib
import re

from playwright.sync_api import sync_playwright

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<script type="text/x-mathjax-config">
MathJax.Hub.Config({jax: ["input/TeX", "output/HTML-CSS"], extensions: ["tex2jax.js"],
  TeX: {extensions: ["AMSmath.js", "AMSsymbols.js"]},
  "HTML-CSS": {availableFonts: [], webFont: "TeX", imageFont: null},
  showMathMenu: false, messageStyle: "none"});
MathJax.Hub.Queue(function () { window.drawn = true; });
</script>
<script src="node_modules/mathjax/MathJax.js"></script></head><body>
%s
</body></html>"""


def main():
    here = pathlib.Path.cwd()
    samples = json.loads((here / "tables-samples.json").read_text(encoding="utf-8"))
    sources = samples["_sources"]
    escape = lambda tex: tex.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    page = here / "tables-htmlcss.html"
    page.write_text(PAGE % "\n".join('<div id="f-%s">\\[%s\\]</div>' % (name, escape(tex))
                                     for name, tex in sources.items()), encoding="utf-8")
    drawn = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        tab = browser.new_page()
        tab.goto(page.as_uri())
        tab.wait_for_function("window.drawn === true", timeout=60000)
        for name in sources:
            drawn[name] = re.sub(r"<script.*?</script>", "", tab.eval_on_selector(
                "#f-" + name, "e => e.innerHTML"), flags=re.S)
        version = tab.evaluate("MathJax.version")
        browser.close()
    out = {"_made_by": "tests/fixtures/mathjax/make-tables.js and make-tables.py with "
                       "mathjax-node 2.1.1 (MathJax %s), mathjax-full 3.2.1, and "
                       "@mathjax/src 4.1.3; MathJax 2's HTML-CSS drawn in Chromium; "
                       "SVG glyph outlines stripped" % version,
           "_sources": sources, "mj2-htmlcss": drawn}
    for key, value in samples.items():
        if key != "_sources":
            out[key] = {name: re.sub(r'(<path[^>]*?)\sd="[^"]*"', r"\1", html)
                        for name, html in value.items()}
    (here / "tables.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n",
                                      encoding="utf-8")
    print("\n".join("%s: %s" % (key, "/".join(str(len(v)) for v in value.values()))
                    for key, value in out.items() if not key.startswith("_")))


if __name__ == "__main__":
    main()

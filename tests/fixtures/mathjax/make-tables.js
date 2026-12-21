// Made the Node half of tables.json: npm install mathjax-full@3 @mathjax/src@4
// mathjax-node@2, then node make-tables.js, then python3 make-tables.py, which
// adds MathJax 2's HTML-CSS renderings, drawn in a browser, and writes the file.
// Renders formulas that turn on how a table's cells are set in their columns
// on operators MathJax draws nothing for, and on the spaces at the ends of a
// formula's text, with MathJax 2, 3, and 4.
const fs = require('fs');
const FORMULAS = {
  cases: 'f(x) = \\begin{cases} x^2 & x \\ge 0 \\\\ -x & x < 0 \\end{cases}',
  brace: '\\left\\{ \\begin{matrix} 4 & k=0 \\\\ 11 & k>10 \\end{matrix} \\right.',
  aligned: '\\begin{aligned} a &= b + c \\\\ a + d &= e \\end{aligned}',
  array: '\\left. \\begin{array}{rcl} 1 & 22 & 333 \\\\ 333 & 1 & 22 \\end{array} \\right\\}',
  nothing: '\\sin x + \\left. \\frac{a}{b} \\right)',
  text: 'x \\text{ and } y~z',
};
const names = Object.keys(FORMULAS);
const out = {_sources: FORMULAS};
function v3v4(label, base) {
  const {mathjax} = require(base + '/js/mathjax.js');
  const {TeX} = require(base + '/js/input/tex.js');
  let packages;
  try { packages = require(base + '/js/input/tex/AllPackages.js').AllPackages; }
  catch (e) { require(base + '/js/input/tex/ams/AmsConfiguration.js'); packages = ['base', 'ams']; }
  const {CHTML} = require(base + '/js/output/chtml.js');
  const {SVG} = require(base + '/js/output/svg.js');
  const {liteAdaptor} = require(base + '/js/adaptors/liteAdaptor.js');
  const {RegisterHTMLHandler} = require(base + '/js/handlers/html.js');
  for (const jax of (label === 'mj4' ? ['chtml'] : ['chtml', 'svg'])) {  // 4's SVG is 3's, in renderings.json
    const adaptor = liteAdaptor();
    const handler = RegisterHTMLHandler(adaptor);
    const doc = mathjax.document('', {InputJax: new TeX({packages}), OutputJax: jax === 'svg' ? new SVG({fontCache: 'local'}) : new CHTML()});
    const key = `${label}-${jax}-bare`;
    out[key] = {};
    for (const name of names) out[key][name] = adaptor.outerHTML(doc.convert(FORMULAS[name], {display: true}));
    mathjax.handlers.unregister(handler);
  }
}
v3v4('mj3', 'mathjax-full');
v3v4('mj4', '@mathjax/src');
const mj2 = require('mathjax-node');
mj2.start();
const jobs = [];
for (const name of names)
  jobs.push(mj2.typeset({math: FORMULAS[name], format: 'TeX', html: true, mml: true}).then(r => {
    (out['mj2-chtml'] = out['mj2-chtml'] || {})[name] = r.html; (out['mj2-mml'] = out['mj2-mml'] || {})[name] = r.mml; }));
Promise.all(jobs).then(() => { fs.writeFileSync('tables-samples.json', JSON.stringify(out, null, 1)); console.log(Object.keys(out).map(k => `${k}: ${Object.values(out[k]).map(s => (s || '').length).join('/')}`).join('\n')); });

# Math repairs

TextbookImprover corrects three common problems that keep a screen reader from reading math correctly: wrong characters in equations, math typed as ordinary text, and dashes typed for minus signs. All three are on by default.

- [Check the changes](#check-the-changes)
- [Turn a repair off](#turn-a-repair-off)
- [Wrong characters in equations](#wrong-characters-in-equations)
- [Math typed as text](#math-typed-as-text)
- [Dashes typed for minus signs](#dashes-typed-for-minus-signs)
- [Repairs in the author's own files](#repairs-in-the-authors-own-files)

## Check the changes

`output/reports/<part>/math-repaired.csv` lists every change, with the page and the text before and after it.

If a change is wrong, copy its row into the sidecar `math-keep.csv`. TextbookImprover then leaves that math as the author wrote it ([Keep math as it was written](sidecars.md#keep-math-as-it-was-written)).

## Turn a repair off

To turn off a whole kind of repair, set it to `false` in `conversion.yaml`:

```yaml
defaults:
  math:
    repair_equations: false
    from_text: false
    minus_in_text: false
```

| Setting | Repair |
|---|---|
| `repair_equations` | [Wrong characters in equations](#wrong-characters-in-equations) |
| `from_text` | [Math typed as text](#math-typed-as-text) |
| `minus_in_text` | [Dashes typed for minus signs](#dashes-typed-for-minus-signs) |

## Wrong characters in equations

An author can type a character in an equation that looks right but is a different character. A screen reader reads the one that's there, and a PDF may leave it out because the math font doesn't have it. TextbookImprover makes these changes:

| The author typed | TextbookImprover writes |
|---|---|
| The micro sign, `µ` | The Greek letter mu, `μ` |
| The increment sign, `∆` | The Greek letter delta, `Δ` |
| An en dash, `–` | A minus sign |
| An en dash or macron above a letter | A bar over the letter |
| `ŷ` as one character | y with a hat |
| A middle dot, `·` | The multiplication dot, `⋅` |
| H with a slashed `Ø` | `H₀`, the null hypothesis |

In words inside an equation (`\text{}` in LaTeX), TextbookImprover changes only mu, delta, and dashes that are clearly minus signs. It keeps a dash between two letters, as in the bond H–Cl, and between two digits, as in a range.

## Math typed as text

Some books type math as ordinary text, with italic letters and superscripts. It looks right, but a screen reader reads σ² as "sigma 2". TextbookImprover makes an equation from text only if it's clearly math:

| Becomes an equation | Examples |
|---|---|
| A statement with a relation such as `=`, `<`, `≤`, or `~`, and at least one variable (an italic or Greek letter) | μ = 34, P(x ≤ 160) = 0.3, Z ~ N(0, 1) |
| A Greek letter | μ |
| An italic letter with a subscript or superscript | H₀, σ² |
| A letter with a hat or a bar, and a statement that contains one | x̄, ŷ = a + bx |

| Stays as text | Examples |
|---|---|
| A single italic letter, which is often only emphasis | *n* |
| Numbers without a variable | 3 < 5 |
| Plain letters without a hat or a bar | a + b = c |
| Chemical formulas | H₂O, 2H₂ + O₂ = 2H₂O |
| A statement that runs into a letter or an opening parenthesis that isn't part of it | x = 3cm |

Two statements with a comma and a space between them become two equations.

## Dashes typed for minus signs

Many books type an en dash (–) for a minus sign in ordinary text, as in "a slope of –1.5". NVDA, at its usual settings, doesn't read an en dash, so a listener hears "1.5". TextbookImprover changes the dash to a minus sign where it can't be the dash of a range:

| Becomes a minus sign | Examples |
|---|---|
| A dash before a number, at the start of a paragraph or superscript, or after an opening parenthesis, a relation, a currency sign, or punctuation | (–3, –2), $–5, 10⁻⁴ typed with a dash |
| A dash before a number, after a word and a space | a slope of –1.5 |
| A dash between numbers or variables, in arithmetic with a relation or after "equals" or "equal to" | 1 – 0.05 = 0.95, df = n – 1 = 4 |

| Stays a dash | Examples |
|---|---|
| A range | 1990–2000, pages 3–5, $50,000 – $68,999, 24 °C –29 °C |
| A dash between a word or a letter and a number | x–1 |
| A dash with a space after it, following a word | runs from – 5 to 5 |
| A subtraction with no relation | 400 – 320, or 80 |
| Computer code | |

Some real minus signs therefore stay as dashes. TextbookImprover makes the same changes in the alt text of images.

## Repairs in the author's own files

A `source` target makes a corrected copy of each of the author's files:

- **Word files** get all three repairs, as Word equations that the author can edit. TextbookImprover doesn't make an equation from text in a paragraph with a tracked change, a field, or a text box, or if the equation would cut through a link or contain a picture or a note. The run prints how many it left.
- **PowerPoint decks** get the repairs to equations and minus signs. TextbookImprover doesn't make new equations in a deck ([The copy](slides.md#the-copy)).

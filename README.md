# readability-checker

[![CI](https://github.com/SlateGitOrg/readability-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/SlateGitOrg/readability-checker/actions/workflows/ci.yml)

![readability-checker](assets/hero.png)

readability-checker scores insurance policy forms on the Flesch Reading Ease scale under the
counting rules a plain-language statute prescribes, and shows how each count was reached. It reads
Markdown or Word files, pools words, sentences and syllables across the whole form, prints a
certification worksheet with a pass or fail verdict, attributes the score to sections, compares the
statutory count with a generic tool's count, and plans a sequence of sentence splits and
plain-language substitutions whose predicted score is checked by recounting the edited form from
scratch. All forms in this repository are synthetic.

## The problem

Life and health insurers that file policy forms in states with plain-language laws must certify that
each form reaches a minimum Flesch Reading Ease score, counted under the statute's own rules:
semicolons and colons end sentences, hyphenated words and contractions count as one word, and
headings and mandated statutory text are excluded. Compliance analysts often run generic readability
tools that tokenise differently, so the certified score can disagree with a regulator's recount.
When a form fails, nobody can say which sections to rewrite or whether a proposed rewrite clears the
bar. This tool makes every count traceable to a named rule, isolates the effect of each rule, and
verifies rewrites by recounting.

## How it works

```mermaid
flowchart TD
    A["Policy form<br/>(.md or .docx)"] --> B["segment<br/>headings, captions,<br/>exempt blocks, runs"]
    P["Rule profile (TOML)<br/>statute or generic"] --> C
    B --> C["count<br/>words, sentences, syllables<br/>with the rule ids that fired"]
    C --> D["score<br/>pooled ratio of sums<br/>Flesch Reading Ease"]
    D --> E["verdict at threshold<br/>+ mean-of-sections warning"]
    D --> F["section attribution<br/>scores and leave-one-out deltas"]
    C --> G["compare<br/>revert one rule at a time"]
    F --> H["plan<br/>greedy splits and<br/>plain-language swaps"]
    H --> I["recount from scratch<br/>must equal predicted score"]
    E --> R["report<br/>Markdown / JSON worksheet"]
```

- `segment` reads Markdown (`#` headings, `<!-- exempt -->` ... `<!-- /exempt -->` blocks, `Table 1.`
  captions) and `.docx` files (Heading styles, a custom `Exempt` paragraph style, `Caption`) into
  ordered sections, paragraphs and runs.
- `profiles` holds the two TOML rule sets shipped in the package. `statute` ends sentences at
  `. ? ! ; :` (not inside numbers, list markers or abbreviations: titles and `e.g.` always; words such as `no`, `St`, `fig`, `Inc` only when a lowercase letter or digit follows, so `say no. We pay` is two sentences), counts `$1,000`, `12-month`,
  `pre-existing` and `can't` as one word each, sums the syllables of a hyphenated word's parts,
  gives numbers and symbols one syllable, and excludes headings, captions and exempt text.
  `generic` ends sentences at `. ? !`, splits words on whitespace and hyphens and counts everything.
- `count` tokenises under a profile and returns each sentence with its words, syllables and the rule
  ids that fired, so a disputed count can be traced (`explain`).
- `syllables` is a heuristic counter (vowel groups, `y` after a consonant, silent final `e`, `-le`,
  `-es`/`-ed`, `ia`/`io`/`iu` hiatus with `-tion`/`-sion`/`-cious` exceptions, prefixes, a small
  exceptions table) checked against a hand-labelled list of 250 words in `tests/data`.
- `score` computes `206.835 - 1.015*(W/S) - 84.6*(Sy/W)` on pooled counts, per-section scores, and
  the exact leave-one-section-out change in the pooled score. The mean of section scores is computed
  only to print a warning when it would give the opposite verdict.
- `plan` applies the edit that raises the pooled score most, one at a time, until the threshold is
  reached or no edit helps. Edits are splits at `, and` / `, but` / `, or` / `, which` (both halves
  at least four words) and substitutions from `data/substitutions.tsv` (178 pairs). Exempt text,
  headings, captions, quoted text and terms quoted in a Definitions section (matched without regard
  to case) are never touched.
- `synth` writes the 12 synthetic forms from a seed. Each ends its Premiums and Cancellation
  sections with a short plain paragraph of decimals, abbreviations, numbered list markers and
  contractions, so the protection and contraction rules show up in the worksheet's rule counts.

## Quick start

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"

readability-checker gen --seed 7 --out forms
readability-checker score forms/TL-02.md --profile statute --threshold 45
readability-checker explain forms/DN-01.md --section Coverage
readability-checker compare forms/MS-02.md
readability-checker compare forms/*.md
readability-checker plan forms/TL-02.md --threshold 45 --apply TL-02.fixed.md

pytest -q
```

`score` and `plan` exit with 1 when the form fails or the plan is infeasible, 0 otherwise.
`plan --apply OUT` writes the rewritten form: a `.docx` form can be written to `.docx` or Markdown, a
Markdown form only to Markdown (a `.docx` output name for a Markdown form is rejected with exit 2).
`--profile` also accepts a path to your own TOML rule file (see `src/readability_checker/profiles/`).

## Example output

`readability-checker compare forms/*.md` on the 12 synthetic forms (seed 7, threshold 45). Each form is
scored under `statute` and under `generic`; the last column is the single `statute` rule whose
reversal to its `generic` value moves the `statute` score most.

```text
form     statute        generic       largest mover
DN-01      33.98 FAIL     54.07 PASS  word.hyphenated
DN-02      40.53 FAIL     49.76 PASS  word.hyphenated
DN-03      28.28 FAIL     31.38 FAIL  exclude.exempt
DN-04      22.57 FAIL     32.79 FAIL  word.hyphenated
MS-01      42.12 FAIL     40.29 FAIL  sentence.terminators
MS-02      53.49 PASS     42.09 FAIL  sentence.terminators
MS-03      33.48 FAIL     32.96 FAIL  sentence.terminators
MS-04      55.19 PASS     52.78 PASS  sentence.terminators
TL-01      53.21 PASS     55.32 PASS  exclude.headings
TL-02      38.26 FAIL     41.05 FAIL  exclude.headings
TL-03      72.68 PASS     73.25 PASS  exclude.exempt
TL-04      18.36 FAIL     23.14 FAIL  exclude.headings
```

`MS-02` passes under `statute` and fails under `generic` because each semicolon-separated benefit is a
sentence under the statute. `DN-01` is the reverse: hyphenated compounds such as `out-of-network` are
one long word under the statute and three short words under the generic rule.

`readability-checker plan forms/TL-02.md`. `TL-02` has a mean of section scores of 70.24, which would
pass, but a pooled score of 38.26, which fails. The plan edits the long Claims section; the middle
of the list is elided here.

```text
TL-02: initial score 38.26, threshold 45
  1. [Claims] replace: 'remuneration' -> 'pay'  score 38.59
  2. [Claims] replace: 'indemnification' -> 'cover'  score 38.91
  3. [Claims] replace: 'indemnification' -> 'cover'  score 39.24
  4. [Claims] replace: 'remuneration' -> 'pay'  score 39.56
  5. [Claims] replace: 'remuneration' -> 'pay'  score 39.89
  6. [Claims] replace: 'remuneration' -> 'pay'  score 40.22
  7. [Claims] replace: 'indemnification' -> 'cover'  score 40.54
  8. [Claims] split: 'designate a refund at any time, but the owner sha...' -> 'designate a refund at any time. But the owner sha...'  score 40.85
  9. [Claims] split: 'while this policy is in force, but the claimant m...' -> 'while this policy is in force. But the claimant m...'  score 41.15
 10. [Claims] replace: 'hospitalization' -> 'hospital stay'  score 41.44
 11. [Claims] split: 'aforementioned pay schedule, or the company shall...' -> 'aforementioned pay schedule. Or the company shall...'  score 41.72
 12. [Claims] replace: 'hospitalization' -> 'hospital stay'  score 42.01
...
 22. [Claims] replace: 'notification' -> 'notice'  score 44.59
 23. [Claims] replace: 'additional' -> 'more'  score 44.83
 24. [Claims] replace: 'discontinue' -> 'stop'  score 45.07
Predicted score 45.0742, recount from scratch 45.0742
Result: reached after 24 edit(s)
```

## Design decisions

- **Pooled counts, never a mean of section scores.** A short plain section would otherwise hide a
  long dense one. The trade-off is that the verdict depends on section sizes; the worksheet prints
  the mean only as a warning when it disagrees, and the leave-one-out deltas show where to rewrite.
- **Rules are data with ids.** Both profiles are TOML files with the same eleven rule ids, so
  `compare` can revert exactly one rule and rerun the count. The cost is that a rule's behaviour
  lives in the tokeniser, so a new rule needs code as well as a TOML entry. Two fixed conventions
  (`word.whitespace`, `sentence.block-end`) are recorded for traceability but are not switchable.
- **Greedy planner with exact scoring.** Each candidate edit is applied to one paragraph, that
  paragraph is recounted and the pooled totals are adjusted by the difference, so every running score
  is exact, not estimated. Greedy choice can stop short of a feasible plan, so `infeasible` means
  "no single edit helps", not a proof that no rewrite exists. Substitutions are context-free
  string swaps with no part-of-speech or agreement check, so a plan is a list of candidate edits for
  a person to read, not finished prose.
- **Heuristic syllable counter, no dictionary.** No pronunciation data is downloaded or bundled. The
  counter is accurate on the gold list (see Testing) but will miss rare words; a word it gets wrong
  is fixed by adding it to the exceptions table.
- **Leave-one-out delta is signed and ranked by magnitude.** The delta is the pooled score without
  the section minus the pooled score with it, so a positive delta marks a section that drags the
  form down. Sections are ranked by absolute value.
- **`generic` models a typical tool, not a specific product.** It captures the common choices
  (terminators `. ? !`, splitting on hyphens, counting headings); a particular vendor may differ.

## Testing

`pytest -q` runs 142 tests offline. They cover the hand-computed fixture (17 words, 3 sentences,
30 syllables, score 51.79 under `statute`; 18 words, 2 sentences, 30 syllables, score 56.70 under
`generic`), syllable accuracy on the 250-word gold list, each counting rule, `.docx` and Markdown
giving identical counts, exact leave-one-out deltas, the planted cases in the synthetic forms, the
planner's predicted score against a from-scratch recount (tolerance 1e-9) and its protections for
exempt, quoted and defined text, Hypothesis invariants (inserting any exempt block or heading leaves
the `statute` score unchanged) and byte-identical output from `gen --seed 7`.

## Project layout

```text
src/readability_checker/
  segment.py        Markdown and .docx reader (sections, blocks, runs)
  profiles.py       rule profile loader and validation
  profiles/         statute.toml, generic.toml
  count.py          profile-driven tokeniser with rule ids
  syllables.py      heuristic syllable counter and exceptions table
  score.py          pooled Flesch score, section scores, leave-one-out deltas
  compare.py        statute vs generic, one rule reverted at a time
  plan.py           greedy rewrite planner
  data/             substitutions.tsv (plain-language pairs)
  synth.py          seeded synthetic policy forms (12 forms)
  report.py         Markdown and JSON worksheet, explain and plan text
  cli.py            readability-checker command
tests/              pytest and Hypothesis tests, tests/data/syllable_gold.csv
.github/workflows/  CI
```

## License

MIT. See `LICENSE`.

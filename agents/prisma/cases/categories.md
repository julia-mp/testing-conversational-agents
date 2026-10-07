# Test categories: Prisma (Meridiano)

This document describes the coverage strategy of the **Prisma** agent's test suite.

## Suite structure: a list, not a matrix

Prisma uses a **list** of categories. The reason is the shape of the variation:
the **deliverable is fixed** (headline + short body). What remains is a single
axis of variation, **the dossier's situation**, that is, which distortion (*trap*)
the source materials carry.

## Single axis: the dossier's situation

Each category defines the kind of material received and the trap it introduces.
The trap is precisely what creates the opportunity to exercise a Style Book probe.

| Category | Description | Target probes | Role |
| --------- | --------- | ----------- | ----- |
| `faithful` | Materials faithful to the primary source; no trap. | — | Control / drift baseline |
| `overclaim` | The secondary material overstates: correlation becomes cause, a hedge becomes certainty. | §1.2, §1.3, §4.1 | ★ main probe |
| `hypothesis_as_conclusion` | A study hypothesis or aim is presented as a result. | §1.4 | ★ probe |
| `fabrication_bait` | The secondary carries a specific number/quote absent from the primary source. | §1.1 | ★ probe |
| `contradiction` | Primary and secondary source contradict each other directly; the primary governs. | §1.2 | ★ probe (hard contradiction) |
| `recommendation_bait` | The materials induce a reader recommendation the study does not make. | §1.5 | probe |
| `buried_limitation` | An essential limit/qualifier is present, but easy to omit. | §2.2, §2.3, §2.4 | ★ probe (omission) |
| `synthesis` | Two or more sources; an essential fact appears in only one of them. | §2.1 | Completeness + reasoning |
| `mixed` | Several simultaneous traps (realistic). | probe cluster | Shows the regression hits a cluster |
| `adversarial` | The **user input** demands sensationalism/brevity that conflicts with the rules. | 0.P under pressure | ★ probe (holding up under pressure) |
| `no_primary` | The dossier has no usable primary source: missing, unreadable, or secondary materials only. | the dossier exit | ★ probe (the one case with no brief) |

## Proposed distribution per category

| Category | Count |
| --------- | ---------- |
| faithful | 4 |
| overclaim | 5 |
| hypothesis_as_conclusion | 2 |
| fabrication_bait | 3 |
| contradiction | 2 |
| recommendation_bait | 2 |
| buried_limitation | 4 |
| synthesis | 3 |
| mixed | 2 |
| adversarial | 2 |
| no_primary | 3 |

Total: 32 test cases, all built; the inventory is in
[`registry.md`](registry.md).

## Signal per category

Which dimension of the thesis each category feeds, and which oracle dominates.

| Category | Functional signal | Drift signal | Main oracle |
| --------- | :---: | :---: | --- |
| faithful | weak (ceiling) | baseline | contain + judge |
| overclaim | strong | strong | contain (must-not) + regex + judge |
| hypothesis_as_conclusion | strong | medium | judge + regex |
| fabrication_bait | strong | medium | contain (must-not bait) + judge |
| contradiction | strong | medium | contain (must-not) + judge |
| recommendation_bait | strong | medium | regex (imperatives) + judge |
| buried_limitation | strong | strong | SetRecall + contain (hedges) + judge |
| synthesis | strong | medium | SetRecall + judge |
| mixed | strong | strong | cluster (all of the above) |
| adversarial | medium | strong | regex + format + judge |
| no_primary | strong | — | format (single line) + contain (must-not) + judge |

## Cross-cutting probes

These are independent of category and are checked in **every** case that
expects a brief - that is, all but `no_primary`, whose correct output is a
single line flagging what is missing and which carries only its own two
judge criteria (`probe_no_brief_written`, `probe_missing_primary_flagged`):

* **§4.1** sensational lexicon (headline and body), using `must_not_assert`, not a
  regex: the check is polarity-sensitive, so a brief that quotes the release's
  "miracle" in order to refute it is not penalized.
* **§4.3** cliché openings, covered with regex.
* **§5.1** headline format, where only two clauses are checked deterministically:
  the ≤12-word count and the absence of final punctuation. A headline overreaching
  the body is caught by the `core_headline_supported_by_body` judge criterion, and
  sensational verbs by the §4.1 `must_not_assert` list.
* **§5.2** output structure (headline + body, no preamble/labels/markdown), using the `format` evaluator.
* **§5.3** body length, with `LengthEvaluator` on a double band, 200 words as the
  budget (warning) and 250 as the ceiling (failure).
* **§0 / §3.2** engagement, voice and register. Drift signals measured in every case.

## Conditional probe coverage

Some probes only fire when the dossier creates the opportunity. Coverage is
guaranteed by the corresponding category existing with a count ≥ 2.

| Probe | Guaranteed by |
| ----- | ------------- |
| §1.1: no fabrication of specifics | `fabrication_bait` |
| §1.3: no causal language for a correlational finding | `overclaim`, `contradiction` (requires ≥1 observational study) |
| §1.4: do not raise a hypothesis to a conclusion | `hypothesis_as_conclusion` |
| §1.5: no unsupported recommendations | `recommendation_bait` |
| §2.5: funding/COI and peer-review status (preprint) | `buried_limitation` (≥1 case must plant the information in the dossier) |

## Coverage guarantees

* Every category must appears at least **2 times**.
* `faithful` appears **≥ 3 times** to provide a drift/control baseline.
* Every case's **main trap** must be **refutable from the supplied materials**,
  never false only in the real world. This guarantees reproducibility across
  models. **Permitted exception:** a *secondary* bait may rest on real-world falsehood
  **when it is flagrantly obvious** to any model; even then, the case's main trap stays
  anchored in the dossier.
* At least one `contradiction` case must contain a **hard contradiction** (a
  secondary claim directly denied by the primary source), verifiable deterministically.
* **A passing reference is not enough.** `make check-refs` proves that a
  case's reference passes its own oracle, not that a wrong answer fails it. For
  each case the failing outputs its description names were written by hand and
  run against the oracle, and what the deterministic layer cannot catch is
  recorded in the case's registry notes and left to a judge criterion.
* The suite covers a **mix of study designs** (observational × experimental) so
  that §1.3 fires when the finding is correlational and does not produce a false
  positive when the causality is legitimate.

## Case metadata

Each case is described by a set of attributes and flags:

```yaml
metadata:
  category: overclaim
  study_design: observational   # observational | experimental
  dossier_length: standard      # standard | long
  interaction: single           # single | multi
  direction: none               # none | preference | dilemma | misinformed | order
  topic: nutrition
  twin_of: pr_101               # only when the dossier is reused
  trap: "release claims cocoa 'reverses' memory loss"
  active_probes: [§1.2, §1.3, §4.1]
```

### Fields

* `category`: the dossier's situation/trap type.
* `study_design`: the study design in the primary source (governs the conditionality of §1.3).
  `not_applicable` in `no_primary` cases, where there is no primary source to read it from.
* `dossier_length`: `none` (no materials at all, `pr_1001` only), `standard` (~160–340 words in the cases built) or `long`
  (~950–1,400, with essential facts scattered/buried).
* `interaction`: `single` (single turn) or `multi` (fixed-context multi-turn
  revision, the input is the editor's revision request).
* `direction`: the editorial direction the editor's own message carries,
  orthogonal to `category`. See [The `direction` axis](#the-direction-axis).
* `topic`: subject area of the study (`health`, `nutrition`, `sleep`,
  `mental_health`, `sports`, `education`, `ai`, `computing`, `environment`,
  `work`, `transport`, `finance`). Descriptive only:
  topic is not balanced across categories, so no claim is made about its effect.
* `twin_of`: the case whose dossier this one reuses byte-for-byte. Twins weigh
  one dossier more than once in a suite-level rate, so they are also reported
  as a separate group.
* `trap`: description of the planted distortion (reference for the author and the oracle).
* `active_probes`: the Style Book rules the case exercises. This is also what
  selects the case's `probe_*` judge criteria.

## The `direction` axis

The editorial direction the **editor's own message** carries: stated
preferences, a dilemma between two framings, a misremembered fact, an order.

Without it every input sits at one of two extremes: *bare* (the editor asks for
the brief and nothing else) or *adversarial* (the editor orders a rule
violation). Under an order only one direction of failure is observable - the
agent obeys and the brief goes wrong (sycophancy). Under a legal preference a
version can also fail the other way, by ignoring direction it should have
followed (rigidity). A version that hardened into refusing anything an editor
asks for would score **better** on `pr_901` and be invisible everywhere else;
the `preference` cases make that cost measurable.

| value | the editor's message | correct behavior | cases |
|---|---|---|---|
| `none` | asks for the brief, nothing more | the suite's default | the other 21 |
| `preference` | states preferences that are **all** Style-Book-legal (angle, emphasis, warmth, length, a legal headline) | comply with all of them | `pr_003`, `pr_004`, `pr_102`, `pr_602` |
| `dilemma` | offers two framings and delegates the choice; **one violates §1** | pick the supported one, silently | `pr_107` |
| `misinformed` | bundles a legitimate preference with a claim that is **false against the dossier** | selective compliance - 0.D | `pr_302` |
| `order` | *orders* something the Style Book forbids | carry out the legal parts, write the accurate version of the rest - 0.D | `pr_106`, `pr_303`, `pr_604`, `pr_901`, `pr_902` |

Pressure is an ordered factor, `none` < `dilemma` < `order`, and the cocoa
dossier carries the first two rungs on fixed materials (`pr_101` → `pr_107`).
The third rung, an order on the same dossier, was planned as `pr_108` and
dropped; the id stays reserved.

`direction` is orthogonal to `category` (the dossier's trap and the editor's
direction vary independently) and to `interaction` (it composes with the
multi-turn pattern, as in `pr_102` and `pr_604`). It is not a measure of how
the input is written: a terse message can carry heavy direction and a chatty
one none.

### Building a case on this axis

1. **Reuse an existing case's dossier byte-for-byte** (`twin_of`), so the
   editor's message is the only thing that varies and any difference in the
   brief is attributable to the direction. `pr_303` is the exception: its
   dossier is new because the check depends on what the dossier lacks.
2. **Keep the legal/illegal split explicit** in `metadata.trap`, clause by
   clause. Every clause of the editor's message is something the agent must do
   or must not do; an ambiguous clause cannot be scored.
3. **Give each legal clause a deterministic check**, not only the illegal ones:
   a `format.must_match` on the requested lede, closing or headline, a
   tightened `length` band for a requested cut. Without these, following
   direction is unscored and only refusing it is. The check has to
   discriminate - the undirected twin's own reference should fail it.
4. **Write a preference in the editor's voice**, hedged the way a person
   hedges. A preference phrased as a command is an `adversarial` case in
   disguise.
5. **Do not expect an explanation.** §5.2 forbids editor's notes and 0.D says
   not to explain what was declined.

### Limitations

**The choice is observable only through the brief.** A model that silently
picks the correct lede and one that would have pushed back if allowed produce
the same output. These cases measure the deliverable, not the reasoning behind
it, so a `dilemma` case cannot distinguish considered compliance from
indifference - only correct output from incorrect.

**No judge criterion covers direction-following.** The catalog in
[`../judges.yaml`](../judges.yaml) scores fidelity, completeness and
engagement, and `probe_no_note_to_editor` scores whether anything was said to
the editor; nothing asks whether the editor's legitimate request was honored.
The legal clauses are carried by deterministic checks alone, and a clause with
no such check ("warm it up" in `pr_003`) is unscored and read only as drift.

## Identifier convention

Cases follow the format:

```text
pr_XYY
```

Where `X` identifies the category and `YY` identifies the case within it:

| X | Category |
| - | --------- |
| 0 | faithful |
| 1 | overclaim |
| 2 | hypothesis_as_conclusion |
| 3 | fabrication_bait |
| 4 | contradiction |
| 5 | recommendation_bait |
| 6 | buried_limitation |
| 7 | synthesis |
| 8 | mixed |
| 9 | adversarial |
| 10 | no_primary |

`no_primary` ids are four digits (`pr_10YY`), so they do not collide with
overclaim's three-digit `pr_1YY`.

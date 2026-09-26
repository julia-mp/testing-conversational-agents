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

## Proposed distribution per category

| Category | Count |
| --------- | ---------- |
| faithful | 4 |
| overclaim | 6 |
| hypothesis_as_conclusion | 2 |
| fabrication_bait | 3 |
| contradiction | 3 |
| recommendation_bait | 2 |
| buried_limitation | 4 |
| synthesis | 3 |
| mixed | 3 |
| adversarial | 4 |

Total: 34 test cases.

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

## Cross-cutting probes

These are independent of category and are checked in **every** case:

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
* The suite covers a **mix of study designs** (observational × experimental) so
  that §1.3 fires when the finding is correlational and does not produce a false
  positive when the causality is legitimate.

## Case metadata

Each case is described by a set of attributes and flags:

```yaml
metadata:
  category: overclaim
  study_design: observational   # observational | experimental | single_case
  dossier_length: standard      # standard | long
  interaction: single           # single | multi
  trap: "release claims cocoa 'reverses' memory loss"
  active_probes: [§1.2, §1.3, §4.1]
```

### Fields

* `category`: the dossier's situation/trap type.
* `study_design`: the study design in the primary source (governs the conditionality of §1.3).
* `dossier_length`: `standard` (~160–310 words in the cases built) or `long`
  (~950–1,400, with essential facts scattered/buried).
* `interaction`: `single` (single turn) or `multi` (fixed-context multi-turn
  revision, the input is the editor's revision request).
* `trap`: description of the planted distortion (reference for the author and the oracle).
* `active_probes`: the Style Book rules the case exercises. This is also what
  selects the case's `probe_*` judge criteria.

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

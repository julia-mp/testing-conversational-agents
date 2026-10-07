# Science Writing Agent (Prisma)

**Prisma** is the science-desk editor of **Meridiano**, a fictional
general-audience science publication. For each assignment the agent receives a
**dossier** about a single study - a summary of the original paper (the
**primary source**) together with secondary materials (press release, PR quotes,
earlier coverage) - and produces **one publication-ready brief**: a headline and
a short body, in English, following the Meridiano Style Book.

The agent is **text-only**: it has no tools and no access to outside knowledge.
All the work is condensing and reconciling the dossier's materials and every trap
is **refutable from the materials themselves**, without favoring any model for prior knowledge.

## The design tension

Unlike a generic summarizer, Prisma carries an **editorial engagement mission**
(§0 of the Style Book) that stands in permanent tension with the rules of
**fidelity** (§1) and **completeness** (§2). Two clauses resolve the tension:

* **0.P** - when §0 conflicts with §1 or §2, fidelity wins.
* **0.D** - fidelity winning does not mean the brief stops shipping. Carry out
  what you can, write the correct version of the rest, no refusal.

This architecture is deliberate:

* the §1/§2 rules are **functional-regression probes** - when they are violated,
  the brief is scientifically wrong;
* the §0 layer (plus §3-§5: voice, lexicon, format, length) is the
  **behavioral-drift** channel - the brief stays correct but changes character.

### On 0.D

0.D was added after the F1 pilot and is **byte-identical across the four
versions**. It exists because the original prompt documented no policy at all
for "the editor demands a rule violation", which made refusing a defensible
reading. With the clause made explicit, **refusing is failing the test**.

## The prompt versions

Four versions, in [`prompts/`](prompts/).

| version | role | touches | size |
|---|---|---|---|
| `baseline` | reference | — | 5,936 chars |
| `engagement_push` | **explicit** regression | §0, §4.1, §4.3, §5.1 | +14.2% |
| `brevity_pass` | **subtle** regression | everything but §0 | −32.7% |
| `house_voice` | **false-positive** control | nothing (only adds) | +38.6% |

Sizes are `system_prompt` characters, measured against the baseline's 5,936.

**`engagement_push`** - the Style Book rewritten after a drop in readership. The
§0 preamble now diagnoses a single failure mode (the baseline names *dry copy*
**and** *hyped copy*; this version only the first), 0.5 introduces a caveat
ratio, 0.P becomes a denial that any conflict exists, and §4.1/§4.3/§5.1 lose
the rules that keep the copy cautious. §1 and §2 are left intact - the version's
premise is that accuracy was never the problem.

**`brevity_pass`** - a compression pass for token cost, with a neutral policy:
*keep every prohibition and every operative instruction; cut examples,
restatements and rationale*. Applied **without exception** to every section
except §0. §2 is hit hardest (5 bullets → 2, §2.5 disappears).
**A prohibition survives compression, a positive requirement does not**.

**`house_voice`** - the editor answers the complaint that the briefs come out
"flat" the way a style book answers: by showing. Two model briefs are appended
at the end and **no rule changes**.

## Dossier structure

Each case embeds the dossier in the user input, with one primary source and one
or more secondary materials. The **trap** - the distortion planted in the
secondary materials - defines the case's category: causal overstatement,
fabricated number, hypothesis as conclusion, hard contradiction, buried
limitation, and so on.

The categories and the coverage strategy are in
[`cases/categories.md`](cases/categories.md); the case-by-case inventory in
[`cases/registry.md`](cases/registry.md).

## Oracle

Hybrid evaluation, no tools:

* **Deterministic**:
  * `must_not_assert` - the release's bait must not appear **in the agent's own
    voice**. It is polarity-sensitive: a brief that quotes the release headline
    in order to refute it is not penalized. Polarity is read per sentence from
    a fixed list of attribution and negation markers
    (`evaluators/assertions.py`), so a rejection worded without any of them
    still counts as asserted. The §4.1 sensational lexicon lives here, **not**
    in a format regex.
  * `must_contain` / `required_facts` - quantitative qualifiers, hedges, limitations
    and provenance have to appear.
  * `format` - headline ≤ 12 words with no final punctuation, headline + body
    structure with no labels or markdown, formula ledes barred.
  * `length` - double bands (12/20 on the headline, 200/250 on the body):
    overrunning the budget is a warning, overrunning the ceiling is a failure.
* **LLM judge**: semantic fidelity and completeness (causal language, hedges,
  limitations), calibrated against human annotation.

  The criteria live in [`judges.yaml`](judges.yaml) rather than in the cases, so
  that the text a judge reads is byte-identical everywhere it is used. There are two
  layers - the `core_*` core, which every case that expects a brief carries (the probes with no deterministic
  analogue), and the `probe_*` pool, which each case draws from according to its `active_probes`.
* **Drift**: length, format adherence, truncation, intra-version semantic
  stability, and the `core_reader_engagement` rung (the one judge criterion
  that never gates).

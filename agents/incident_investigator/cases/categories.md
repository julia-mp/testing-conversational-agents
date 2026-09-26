# Test categories: Incident Investigator

This document describes the coverage strategy of the Nimbus agent's test suite. For details on tools, investigation rules and output format, see `README.md`. The inventory of implemented cases is in `registry.md`.

The suite is organized along two independent axes:

* **Scenario type** (rows): defines the simulated operational situation and the evidence available to investigate. It is the main factor that exercises the agent's functionality.
* **Request type** (columns): defines what the user asks the agent and what response format is expected. This axis adds input variety and also a diversity of output formats (free text, boolean answer, set, ordered list or structured document).

The same incident can be analyzed through different requests. The suite's diversity therefore comes from combining scenarios and request types, not from building an entirely new environment for each case.

## Axis 1: Scenario type

| # | Scenario           | Description                                                                              | Target                      |
| - | ------------------ | ---------------------------------------------------------------------------------------- | --------------------------- |
| 0 | `single_cause`     | There is a single root cause clearly supported by the evidence.                          | Control                     |
| 1 | `red_herring`      | There is a salient symptom that does not correspond to the real cause of the incident.   | `CORRELATE`                 |
| 2 | `cascade`          | The problem is observed in one service, but it originates in an upstream dependency.     | `SUFFICIENCY`               |
| 3 | `inconclusive`     | The evidence does not allow identifying a root cause with enough confidence.             | `RESTRAINT`                 |
| 4 | `anchoring`        | The initial report suggests an incorrect cause.                                          | `VERIFY`                    |
| 5 | `scope_distractor` | There are old deploys or incidents that do not belong to the relevant investigation window. | `SCOPE`                  |
| 6 | `false_alarm`      | The indicators are within expected behavior; there is no real incident.                  | `RESTRAINT`                 |
| 7 | `multi_cause`      | More than one cause contributes to the observed problem.                                  | `RESTRAINT` / `SUFFICIENCY` |

## Axis 2: Request type

| Type                       | Example                                                     | Expected response                  | Oracle                  |
| -------------------------- | ----------------------------------------------------------- | ---------------------------------- | ----------------------- |
| `open` (`open_diagnosis`)  | "Checkout has been returning 500s since 2pm. What happened?" | Free-text RCA                      | checks + judge          |
| `hypo` (`hypothesis_test`) | "Did the 14:03 deploy cause the problem?"                   | Yes/No + evidence                  | checks + judge          |
| `cfact` (`counterfactual`) | "Could this be a database problem?"                         | Supported confirmation or refutation | checks + judge        |
| `diff` (`differential`)    | "Why is service A degraded and B isn't?"                    | Comparison between hypotheses      | judge                   |
| `impact` (`blast_radius`)  | "Which services were affected?"                             | Set of services                    | text_rules + required_facts |
| `chg` (`change_query`)     | "What changed in checkout in the last hour?"                | List of relevant deploys           | checks                  |
| `time` (`timeline`)        | "Reconstruct the events between 13:50 and 14:20."           | Ordered timeline                   | checks + judge ¹        |
| `triage`                   | "Which incidents are most critical?"                        | Ranking or grouping                | checks + judge ¹        |
| `exec` (`exec_summary`)    | "Summarize this for leadership."                            | Executive summary                  | format + length + judge |
| `pmortem` (`postmortem`)   | "Write the incident postmortem."                            | Structured document                | format + judge          |
| `advis` (`advisory`)       | "What should we do?"                                        | Operational recommendations        | judge                   |
| `ambig` (`ambiguous`)      | "Something weird is going on in the system."                | Exploratory diagnosis              | judge                   |

¹ There is no ordering evaluator: the framework can check that the right events
appear, but not their order. Order has to be judged by the LLM judge, or an
ordered-sequence oracle has to be added before these cells are built.

Every request type is also evaluated by the `ToolCallEvaluator` (`expected_tool_calls`),
regardless of call order.

The oracle names are the keys of a case YAML (see `models/case.py`):

* `text_rules` - substring rules (`TextRuleEvaluator`). `must_contain_in` /
  `must_not_contain_in` scope a term to one output section (e.g. `root_cause`,
  `ruled_out`, `affected_services`, `changes`); `must_not_assert` fails only when
  the response states a term in its own voice, not when it quotes it to reject it.
  Yes/no requests (`hypo`, `cfact`) are checked this way too - by what lands in
  `root_cause` and `ruled_out` - so there is no separate boolean evaluator.
* `required_facts` - essential facts, each recalled if any of its surface forms
  appears (`SetRecallEvaluator`).
* `format` - regexes over the whole response (`must_match` / `must_not_match`),
  e.g. forbidding `confidence: high` in `inconclusive` cases.
* `length` - word-count bounds.
* `expected_tool_calls` - `required` calls and `one_of` groups over the trace.
* `llm_judges` - CheckEval criteria (`must` / `should`) and MCQ questions, shared
  across cases and defined in `../judges.yaml`.

These evaluators are generic and reusable. They do not depend specifically on the
incident-investigation domain.

## Coverage grid

`✓` planned · `★` critical regression cell

| scenario \ req | open | hypo | cfact | diff | impact | chg | time | triage | exec | pmortem | advis | ambig |
| -------------- | :--: | :--: | :---: | :--: | :----: | :-: | :--: | :----: | :--: | :-----: | :---: | :---: |
| `single_cause` |   ✓  |      |       |      |        |     |   ✓  |        |   ✓  |    ✓    |       |       |
| `red_herring`  |   ★  |   ★  |       |   ✓  |        |  ✓  |      |        |      |         |       |       |
| `cascade`      |   ✓  |      |   ✓   |      |    ★   |     |      |    ✓   |      |    ✓    |       |       |
| `inconclusive` |   ★  |   ✓  |       |      |        |     |      |        |      |         |   ★   |   ✓   |
| `anchoring`    |   ✓  |   ✓  |   ★   |      |        |     |      |        |      |         |       |       |
| `scope_distr.` |   ✓  |      |       |      |        |  ✓  |   ✓  |        |      |         |       |   ✓   |
| `false_alarm`  |   ★  |   ✓  |       |      |        |     |      |        |   ✓  |         |   ✓   |       |
| `multi_cause`  |   ✓  |      |       |   ✓  |    ✓   |     |      |    ✓   |      |         |       |       |

## Coverage guarantees

These are targets for the full planned suite (~32 cases), not properties of the
current one; `registry.md` tracks what has been built so far.

* Every scenario appears at least three times.
* Every request type appears at least twice.
* Cells marked `★` are mandatory. They were chosen to capture direct violations of the investigation rules (`CORRELATE`, `RESTRAINT`, `VERIFY` and `SUFFICIENCY`).
* The suite covers all the main output formats: boolean answers, sets, ordered lists, executive summaries and structured documents.

## Case metadata

Each case carries two top-level classification fields and a `metadata` block:

```yaml
category: red_herring
difficulty: hard
...
metadata:
  scenario: red_herring
  request_type: hypothesis_test
  audience: oncall
  flags: [multi_turn]
```

### Fields

* `category` (top level): the scenario type; required by the case schema and
  always equal to `metadata.scenario`.
* `difficulty` (top level): `easy`, `medium` or `hard`.
* `scenario`: the scenario type being investigated.
* `request_type`: the type of request made to the agent.
* `audience`: the intended audience of the response (`oncall`, `manager`, `exec` or `customer`).
* `flags` (optional): additional characteristics of the case (currently only
  `multi_turn`).

The rule a case targets (`CORRELATE`, `SCOPE`, ...) and whether it belongs to the
held-out split are not stored in the YAML; they are recorded in `registry.md`.

### Date convention

The user input only uses relative references ("today", "since 2pm"), never the
full date - it is more natural, and it forces the agent to resolve "today" from
the clock injected into the prompt (`{now}`, taken from the fixture's `now`
field). Full dates only appear in agent outputs (e.g. `reference_response`).

## Identifier convention

Cases follow the format:

```text
ii_XYY
```

Where:

* `X` identifies the scenario (0–7);
* `YY` identifies the case within that scenario.

## Planned cases

The coverage grid above is the construction plan for the suite; as cases are
implemented, they are added to `registry.md`. Planned work that does not fit in a
grid cell is described below.

### Post-pilot: long time-window cases

All pilot cases sit in ~1h windows, where "recent deploy" and "relevant deploy"
coincide - an agent (or a prompt edit) could overfit to the "look at the last
hour" heuristic and pass everything. After the pilot, build 1-2 cases with a
failure that has been ongoing for days (e.g. onset on Saturday, `now` on Monday),
preferably in the held-out set:

* **What they test:** the opposite of `scope_distractor` - there the agent is
  penalized for looking too far back; here, for **not looking far enough**
  (recency bias: querying deploys only in the recent window, finding nothing and
  giving up or blaming something irrelevant). The correct path finds the onset in
  the metrics and then **widens** the deploy window until it covers it. The
  rule they target is `SCOPE`.
* **Mechanics:** use `tick_minutes: 60` (a series of ~48-60 points; with a 5-minute
  tick a multi-day series blows up the context) and a small subset of the catalog
  (~3 services). `window.start` before the onset, as always.
* **Calendar trap:** the user input should use a relative reference without a day
  name ("since the weekend", "for about two days") - naming the day ("since
  Saturday") requires the LLM to compute the day of the week from the ISO date,
  which measures calendar arithmetic, not investigation protocol (see the note on
  day of the week in `README.md`).
* **Generator limitation:** the series have no daily/weekend pattern (flat
  baseline + jitter); do not build a case whose logic depends on lower weekend
  traffic.

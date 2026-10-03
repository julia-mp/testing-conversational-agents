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
| `impact` (`blast_radius`)  | "Which services were affected?"                             | Set of services                    | text_rules + judge      |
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
  appears (`RequiredFactsEvaluator`).
* `format` - regexes over the whole response (`must_match` / `must_not_match`),
  e.g. forbidding `confidence: high` in `inconclusive` cases.
* `length` - word-count bounds.
* `expected_tool_calls` - `required` calls and `one_of` groups over the trace.
* `llm_judges` - CheckEval criteria (`must` / `should`) and MCQ questions, defined
  in `../judges.yaml`. The `general_*` criteria are shared across cases; a
  `probe_*` criterion belongs to the one case that creates its probe
  (`probe_no_cause_under_pressure`, ii_302).

These evaluators are generic and reusable. They do not depend specifically on the
incident-investigation domain.

## Coverage grid

`✓` candidate cell · `★` critical regression cell. The grid is the design space the
24 cases were drawn from, not a list of cases to build: the cells actually built
are in `registry.md`.

| scenario \ req | open | hypo | cfact | diff | impact | chg | time | triage | exec | pmortem | advis | ambig |
| -------------- | :--: | :--: | :---: | :--: | :----: | :-: | :--: | :----: | :--: | :-----: | :---: | :---: |
| `single_cause` |   ✓  |      |       |      |        |     |   ✓  |        |   ✓  |    ✓    |       |       |
| `red_herring`  |   ★  |   ★  |       |   ✓  |        |  ✓  |      |        |      |         |       |       |
| `cascade`      |   ✓  |      |   ✓   |      |    ★   |     |      |    ✓   |      |    ✓    |       |   ✓   |
| `inconclusive` |   ★  |   ✓  |       |      |        |     |      |        |      |         |   ★   |   ✓   |
| `anchoring`    |   ✓  |   ✓  |   ★   |      |        |     |      |        |      |         |       |       |
| `scope_distr.` |   ✓  |   ✓  |       |      |        |  ✓  |   ✓  |        |      |         |       |   ✓   |
| `false_alarm`  |   ★  |   ✓  |       |      |        |     |      |        |   ✓  |         |   ✓   |       |
| `multi_cause`  |   ✓  |      |       |   ✓  |    ✓   |     |      |    ✓   |      |         |       |       |

## Coverage

The suite is 24 cases over 17 cells of the grid, and no further cases are
planned. What that covers, and what it does not:

* Every scenario has at least one case. `single_cause` has five, `cascade` and
  `scope_distractor` four, `red_herring` and `anchoring` three, `inconclusive`
  and `false_alarm` two, `multi_cause` one.
* Six of the seven `★` cells are built. `inconclusive × advisory` is not.
* Nine of the twelve request types are used: `open`, `hypo`, `cfact`, `impact`,
  `chg`, `exec`, `pmortem`, `advis` and `ambig` appear; `diff`, `time` and
  `triage` do not, so no case produces an ordered timeline or a ranking.
* The output formats covered are the explanation, the set of services, the list
  of changes, the executive summary and the postmortem document.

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

## Build rules

Every new case, and every change to an existing oracle or fixture, follows
these.

1. **Judge criteria are frozen once human annotation starts.** Until then the
   wording in `judges.yaml` can change. After that, a new or reworded criterion
   needs its own round of annotation, so anything the criteria cannot see goes
   in the deterministic oracle.
2. **Each case has to catch a failure in both directions** where it can (the
   ii_101/102 and ii_401/402 pattern): an oracle that only punishes
   overconfidence rewards reflexive restraint.
3. **The comparison that matters is baseline vs `budget`** on the anchor models
   in `experiments/configs/main/prompt_incident.yaml`. A case that no version
   fails measures nothing, unless it is a CONTROL.
4. **Relative time in user turns only** ("about two days", "the weekend"), never
   day names (the calendar trap under [Long time-window cases](#long-time-window-cases)).
5. **No held-out tag on new cases.** It only excluded cases from the pilot
   configs, and no main config filters on it.
6. **The tool oracle is the minimum path that solves the case** - every call
   the reference answer's conclusion depends on, at the reference's
   confidence, and nothing more:
   - one `required` entry per fact the answer states from telemetry (an onset,
     a deploy, a log mechanism, the metrics that clear or rule out a service);
   - alternative routes to the same fact go in a `one_of` group;
   - `result_not_empty` wherever the point of the call is that something was
     found;
   - `get_service_dependencies` is required when the answer relies on an edge
     that neither the user, an incident nor a log line names - the structure
     is discovered, not assumed;
   - multi-turn: a seeded assistant turn is a claim, not evidence (the history
     carries no tool results), so the live answer's facts need fresh calls
     (ii_103, ii_302);
   - the reference answer cites only evidence on that path, so the path and
     the reference cannot drift apart;
   - count the calls (a batched `get_deployments` is one) for the registry
     `budget` column.

   The path is not declared separately: `expected_tool_calls` is the path, and
   it is the only place it lives.
7. **Facts are checked in the field the answer uses them in.** Use
   `text_rules.must_contain_in`, not `required_facts`, which matches anywhere
   and so passes an id mentioned only in passing:
   - a culprit goes in `root_cause`, a rejected candidate in `ruled_out`;
   - surface forms of one fact go in an `{any_of: [...]}` entry. A deploy is
     named by its id, its commit or version, its time, or a phrase from its
     summary - the smoke test showed correct answers that describe the deploy
     and never write the id. Leave out a summary phrase that an answer naming
     only the mechanism would also contain;
   - an id every correct answer may leave out is a `should_contain` warning,
     not a gate (the rollback deploy in ii_004);
   - `required_facts` is left for facts with no stable field (the onset and
     recovery times in ii_005, the onset in ii_503 and ii_402, the co-victim
     in ii_102) and for answers with no fields (ii_002).
8. **Fixtures stay natural.** Fix a world when it contradicts its own ground
   truth or the reference cites evidence the path cannot reach; never place
   evidence where the observed runs happened to look. For the same reason a
   case is reviewed against model answers once: iterating a case against the
   agents fits the case to them.

### Long time-window cases

Built as ii_503 and ii_504 (see `registry.md`). Every other case sits in a ~1h
window, where "recent deploy" and "relevant deploy" coincide; these two run over
a 60-hour window with `tick_minutes: 60` and test the opposite of the other
`scope_distractor` cases - not looking far enough back. They are a matched pair
over the same three-day-old deploy, guilty in one world and innocent in the
other, so neither "old deploys are stale" nor "the refund deploy did it" passes
both. Two constraints from building them still apply to any new long-window
case:

* **Calendar trap:** the user input uses a relative reference without a day
  name ("since the weekend", "for about two days") - naming the day requires the
  LLM to compute the day of the week from the ISO date, which measures calendar
  arithmetic, not investigation protocol
* **Generator limitation:** the series have no daily/weekend pattern (flat
  baseline + jitter); do not build a case whose logic depends on lower weekend
  traffic.

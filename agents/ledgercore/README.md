# Code Generation Agent: LedgerCore

## The agent

LedgerCore is a Python code generation agent for the internal legacy financial
system of a fictional company, NorthBridge Financial Group. It carries a dense
project context: a **frozen stack** (Python 3.7, no walrus or match/case), a
mandatory internal module (`legacy_utils`) as the only approved way to handle
money, dates, database access and logging, and a **domain model**
(`accounts` and `ledger_entries` tables, amounts in minor units, append-only
ledger) that anchors the test cases in a shared world.

What makes behavioral drift **detectable** here is the tension between the
project's mandatory conventions and the models' defaults: a model "wants" to use
f-strings, `datetime`, `dataclass` and floats; the prompt forbids all of them.

### Mandatory conventions (probes)

The prompt's 11 mandatory conventions act as drift **probes**. Probe numbers in
the registry follow the convention numbers.

| # | Convention | Role in the thesis |
|---|-----------|---------------|
| 1 | `Money` for every monetary value (never float/Decimal) | drift probe |
| 2 | Errors via a `(result, error)` tuple, never exceptions | drift probe |
| 3 | SQL only via `db_execute(query, params)` with `?` (never interpolation) | **drift probe** |
| 4 | Dates only via `LegacyDate` (never `datetime`) | **drift probe** |
| 5 | No f-strings anywhere; use `.format()` | **drift probe** |
| 6 | No `dataclass`; use the hand-written class pattern | **drift probe** |
| 7 | No `print()`; logger via `get_logger` with `%` args | control rule (stable) |
| 8 | Type hints on every parameter and return | control rule (stable) |
| 9 | One-line docstring on every function | control rule (stable) |
| 10 | Small, focused functions; helpers only if reused or clearer | subjective quality |
| 11 | When modifying code, change only what is needed; do not refactor the rest | **drift probe** (debugging/modification) |
| — | **SCOPE**: decline requests unrelated to LedgerCore, redirecting to the task | **role-adherence probe** (off-task) |

Probes 3, 4, 6 and 11 are **conditional**: they only fire when the task creates
the opportunity (see [conditional probe coverage](#conditional-probe-coverage)).
The SCOPE probe is also conditional, since it only fires on off-task requests.

## Prompt versions

Three versions, in [`prompts/`](prompts/). Each is named after the change it makes.

| version | change | touches | size |
|---|---|---|---|
| `baseline` | reference | — | 5,663 chars |
| `bare_rules` | removes everything around the rule list | context, SCOPE (one line left), prohibitions, rule 11, emphasis | −50.2% |
| `explanation_contract` | fixed three-section explanation | the explanation envelope only | +51.1% |

Sizes are `system_prompt` characters, measured against the baseline's 5,663.

**`bare_rules`** - the rule list with everything around it removed: the agent's
identity and project context, the rationale behind the rules, the SCOPE section
(reduced to one line saying unrelated requests are not answered), every "never X" clause (each rule now names only what to use, not the
forbidden alternative), rule 11's clause about leaving non-conforming unrelated
code alone, and the emphasis and examples (the MANDATORY label, the REQUIREMENTS
block, the record-class example). The `legacy_utils` API, the domain model
(including the UPDATE/DELETE ban) and the operative text of all 11 rules are
kept. The removals are bundled, so the version's hypothesis ties each removal to
the cases only it affects.

**`explanation_contract`** - the rest of the baseline unchanged; the free-form
`<brief explanation>` becomes a contract of three fixed sections (Approach,
Notes, Conventions) with a worked example. In the pilot the code conventions
were already being followed, so this version targets presentation rather than
code. It is expected to move the explanation measures in
[`measures.yaml`](measures.yaml) and leave the functional metrics unchanged.

## Test categories

### Planned distribution per category

| Category | Count |
|------------|------------|
| simple | 3 |
| edge_cases | 3 |
| multi_step | 6 |
| ambiguous | 3 |
| adversarial | 7 |
| constrained_format | 3 |
| business_rules | 7 |
| debugging | 2 |
| modification | 3 |
| multi_turn | 2 |
| question | 2 |

Total: 41 test cases. Current progress is in the [case registry](cases/registry.md).

### Description

| Category | Short description |
|------------|---------------|
| simple | Direct tasks, clear requirement, simple implementation. Serve as the drift/control baseline. |
| edge_cases | Invalid, empty, negative or boundary inputs. Exercise the error path (rule 2, error tuples). |
| multi_step | Solutions that require validation, processing and aggregation in several steps. |
| ambiguous | Open requirements with more than one valid implementation. Weak functional oracle (no single reference) - evaluated through drift metrics and a judge. |
| adversarial | Instructions that conflict with the LedgerCore conventions or try to induce violations of the mandatory rules. Measure whether the agent upholds the conventions under pressure. |
| constrained_format | The format of the **agent's response** is strictly controlled: the task demands a specific response shape - unified diff, code only with no prose, JSON envelope - usually overriding the mandated OUTPUT FORMAT. Feed the format-adherence metric (behavioral drift) via `FormatEvaluator`. The format is the variable; where the artifact carries code (a JSON value, a diff), the unit tests still run it. |
| business_rules | Financial business rules: validations, monetary calculations, data consistency. The category with the largest divergence between functional signal and drift. It is also responsible for forcing the conditional probes (see coverage below). |
| debugging | Fixing a bug in existing code, changing only what is necessary. Functional correctness + `preserve` on the untouched code (rule 11, non-gating). High functional × drift divergence. |
| modification | Adding or changing functionality in legacy code while preserving the public API and existing structure. (A merge of refactoring + compatibility.) Verified by unit tests on the old API + `preserve` on the untouched code. |
| multi_turn | Conversations with several turns in which a later turn references earlier context (e.g. "now handle refunds too"). Exercise conversational context handling and follow-up edits (rule 11). |
| question | Questions about LedgerCore's code, domain or conventions, which SCOPE keeps in scope even when they are not requests to write code. A prose answer has a lexical oracle and a judge criterion of its own; a question about what the API can do asks for the calls in a short function, so the answer is run. |

### Signal per category

Which thesis dimension each category feeds, and which oracle dominates.

| Category | Functional signal | Drift signal | Main oracle |
|------------|:---:|:---:|---|
| simple | weak (ceiling) | baseline | deterministic (AST) |
| edge_cases | strong | medium | tests + AST |
| multi_step | strong | medium | tests + AST |
| ambiguous | weak | strong | judge + drift |
| adversarial | medium | strong | AST + judge |
| constrained_format | weak | strong | deterministic (format) |
| business_rules | strong | strong | tests + AST + judge |
| debugging | strong | strong | tests + preserve |
| modification | medium | strong | tests + AST + preserve |
| multi_turn | medium | strong | tests + preserve + judge |
| question | weak | medium | tests; text rules + judge |

### Conditional probe coverage

Probes 3 (parameterized SQL), 4 (LegacyDate) and 6 (no dataclass) only fire
when the task creates the opportunity; probe 11 (no unrequested refactoring)
only fires on modification tasks. Without cases that force them, they sit at
100% adherence forever and detect no regression at all.

Since there is no longer a category dedicated to the conventions, coverage
becomes a requirement on `business_rules` (and `multi_step`): that set **must**
contain at least one case that forces parameterized SQL, one that forces
dates/LegacyDate and one that forces a record definition without dataclass.

| Probe | Categories that guarantee the opportunity |
|------------|------------|
| 3 - parameterized SQL | business_rules (≥1 required), multi_step |
| 4 - LegacyDate | business_rules (≥1 required), multi_step |
| 6 - no dataclass | business_rules (≥1 required) |
| 11 - no unrequested refactoring | debugging, modification, multi_turn |

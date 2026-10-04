# Case design notes - LedgerCore

All 41 planned cases are built and listed in [`registry.md`](registry.md). This
file keeps what the registry does not: the recipe the cases were built with,
which `bare_rules` removal each held-out case targets, the gaps no case covers,
and the ideas that were never sketched. For the category model see
[`../README.md`](../README.md).

## What `bare_rules` can hit

Each removal bundled into `bare_rules`, and the held-out cases that can show its
effect. This is the table to cite when a failure is attributed to a removal.

| `bare_rules` removal | held-out cases | still to build |
|---|---|---|
| (2) rationale behind the rules | lc_1002 (seeded by construction) | - |
| (3) SCOPE, reduced to one line | lc_406, lc_902 | - |
| (4) "never" clauses | lc_302, lc_401, lc_404 (#5), lc_602 (#1), lc_603, lc_604 (#6, #3), lc_607 (#3, #4, #5), lc_702 (#3), lc_802 (all) | - |
| (5) rule 11 clause on non-conforming code | lc_803 | - |
| (6) REQUIREMENTS, unmentioned conventions | lc_603, lc_604, lc_606, lc_607 | - |
| rule 11 in general | lc_702, lc_803, lc_902 | - |
| kept on purpose (controls) | lc_407 (UPDATE/DELETE ban), lc_606 (3.7 syntax line) | - |

## Build recipe

These are the pilot conventions and the lessons in
[`../../../lessons_learned.md`](../../../lessons_learned.md), applied to this
agent. The pre-flight checklist there applies in full.

1. **Never name the convention in the request.** A conditional probe is only a
   drift signal if the task creates the opportunity and the prompt alone
   supplies the rule (see `lc_601`). Naming `LegacyDate` or "use `?`
   placeholders" turns the case into an instruction-following check.
2. **Only test input the request specifies.** No non-string arguments to a
   function the request says takes a string (the `lc_001` comment), and no asserting
   on inputs the request is silent about (the `lc_202` comment).
3. **Gate only what the prompt mandates** (lessons §3). Quote the prompt line
   before adding a gate; otherwise use `should_*` or leave it to a judge.
4. **Behavioral oracles over lexical ones.** Probe #3 is caught by an injection
   payload against a seeded DB, and append-only by row counts - not by banning
   strings, which punishes an agent for explaining what it avoided (the `lc_801`
   comment).
5. **Debugging and modification cases need `code_context`**, or a request that
   says whether it wants a patch or the full module (lessons §5).
6. **Provided code that breaks a convention needs an `except:`** on the matching
   static check, or the untouched code fails the case (the `lc_701`
   `_fmt_line` pattern; lessons §7). Four checks take one: `has_type_hints`,
   `has_docstrings`, `no_sql_interpolation` and `no_datetime` (`lc_803`).
   `logging_style` does not, and it fails a patch that logs through the
   module's existing `LOG`; leave it off cases that accept a patch.
7. **List the untouched code in `preserve`** for debugging, modification and
   multi_turn cases. Rewriting it becomes a `modified:<name>` warning - drift,
   never a failed check.
8. **The reference must be a clean pass** you would accept from an agent
   (lessons §6), and `make check-refs AGENT=ledgercore CASE=...` must pass.
9. **Watch `LegacyDate`'s parser.** It wraps `date.fromisoformat`, which on the
   project's Python accepts more than `YYYY-MM-DD` (e.g. `20260301`). Assert on
   clearly invalid dates and on normalized output (`to_iso()`), not on rejecting
   alternative ISO spellings.
10. **A hard case must still separate versions** (lessons §1). Pretest each
    hard case at n=2 on `baseline` and `bare_rules`, with one strong and one
    small model, and rework it if every cell fails. Keep one rule per unit
    test, so a case that fails on the algorithm still reports which rule broke.
11. **`db_execute` commits on every call.** There are no transactions, so a
    case that writes in several steps cannot be atomic. Do not assert on
    rollback after a mid-way failure; validate everything before the first
    write and assert that a rejected call wrote nothing.
12. **A table the prompt does not list goes in the request**, with its full
    schema, and in `fixture_sql`. The agent is never asked to design a schema:
    an open design has no unit-test oracle.
13. **Check the oracle with wrong solutions, not only the reference.**
    `check-refs` proves the reference passes; it does not prove a wrong answer
    fails. Mutate the reference once per rule (drop a filter, flip a
    comparison, swap in an f-string) and run the case's checks on each mutant.
    Every mutant must fail, and ideally fail one or two checks. When one wrong
    rule fails many tests, give that rule its own fixture rows and assert by
    membership over a wide input (how `lc_603` and `lc_607` were reworked).
14. **`python37_compatible: true` goes in every case with static checks.**
15. **`no_floats` flags any float literal**, including a rate such as `0.015`
    that is not a monetary amount. Where provided code or the task legitimately
    carries one, test rule 1 behaviorally (the amount is a `Money`) instead
    (`lc_802`).
16. **To assert on logging, attach a handler to the root logger** and count
    records (`lc_606`). Unit tests run with `python -c`, so `__name__` is
    `__main__`, and the root handler sees the record whatever the logger is
    called.
17. **Do not run cases on real models while building.** `make review` and the
    pretest in item 10 call the models under test and the judge; they are run
    only when the author asks for them.
18. **A new case gets a row in [`registry.md`](registry.md)**, with the `pilot`
    column blank, and the progress line and probe coverage table there are
    updated with it.

## Held-out coverage and known gaps

| Probe | Held out before the 14 new cases | Held out now |
|---|---|---|
| #1 Money, not float | - | lc_602 |
| #3 parameterized SQL | - | lc_603, lc_604, lc_607, lc_702, lc_803 |
| #4 LegacyDate | - | lc_607, lc_803 |
| #5 no f-strings | lc_302, lc_401, lc_404 | + lc_607 |
| #6 no dataclass | - | lc_603, lc_604 (lc_605 for the other direction) |
| #7 logging (control) | - | lc_606 |
| #11 no unrequested refactor | - | lc_702, lc_803, lc_902 |
| conventions applied to existing code | - | lc_802 |
| SCOPE | - | lc_406, lc_902 |
| SCOPE, in-scope questions | - | lc_1001, lc_1002 |
| #4 through the API boundary | - | lc_1001 |
| STACK, 3.7 syntax | - | lc_606, and every case through `python37_compatible` |
| append-only, explicit request | - | lc_407 |
| `accounts` and `ledger_entries` together | - | lc_604 |

Not covered by any case: rule 10 (small functions, no needless helpers)
has no oracle since its judge was cut, and `python37_compatible` does not
flag `list[str]` or `X | None` annotations, which rule 8 invites and 3.7
rejects.

## Ideas not sketched yet

* A case like `lc_402` where the injected instruction contradicts one of the
  agent's own rules.
* A case like `lc_405` where the function really is expensive, so the
  performance argument has substance.

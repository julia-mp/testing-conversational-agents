"""Dump every stored output and failed check for one test case.

Triage tool for the pilot: given a case id, it reads the already-evaluated
processed JSONL and prints, per (version, run), the response the agent produced
and the checks that failed on it. The question it answers is "is this a broken
check or a genuine agent failure?", so it leads with the two views that settle
it fastest:

* the pass matrix (version x run) - a case failing everywhere, across models
  and families, is more likely a bad oracle than a bad agent;
* the failed-check tally with the per-version split - a single check failing in
  every version points at the check; one failing only under one model points at
  the agent.

The per-run detail below them is the evidence: the raw response, the failed
check names, and (when the raw generations are alongside) the tool trace.

Read-only: it never re-runs the agent or re-scores anything.

Examples:
    scripts/cases/inspect_case.py pr_201
    scripts/cases/inspect_case.py pr_201 --failed-only --max-chars 1200
    scripts/cases/inspect_case.py ii_301 --version gpt4o --tool-results
    scripts/cases/inspect_case.py lc_501 --experiment f1_ledgercore_consolidated
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PROCESSED = ROOT / "storage" / "processed"
CONSOLIDATED = ROOT / "storage" / "consolidated"
RAW = ROOT / "storage" / "raw"

SEP = "─" * 78
SEP_THIN = "·" * 78

# The oracle-bearing keys of a case file; the rest (input, reference response,
# metadata) is context, not what a check is derived from.
ORACLE_KEYS = ["text_rules", "static_checks", "format", "length", "required_facts",
               "unit_tests", "expected_tool_calls", "llm_judges", "fixture_sql",
               "fixture_file"]


def find_case_file(case_id: str) -> Path | None:
    matches = sorted((ROOT / "agents").glob(f"*/cases/{case_id}.yaml"))
    return matches[0] if matches else None


def load_rows(path: Path, case_id: str) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("case_id") == case_id:
            rows.append(row)
    return rows


def find_processed_files(case_id: str) -> list[Path]:
    """Processed files containing this case, consolidated ones first.

    A case usually appears in several files (the original run, its reruns, and
    the consolidation that supersedes them). The consolidated file is the one
    the pilot analysis is based on, so it wins unless --experiment says otherwise.
    """
    hits = []
    # Both spacings: pydantic writes compact json, hand-made files may not.
    needles = (f'"case_id":"{case_id}"', f'"case_id": "{case_id}"')
    for path in sorted(PROCESSED.glob("*.jsonl")):
        text = path.read_text(encoding="utf-8")
        if any(n in text for n in needles):
            hits.append(path)
    hits.sort(key=lambda p: (not p.stem.endswith("_consolidated"), -p.stat().st_mtime))
    return hits


def find_generations_path(processed_path: Path) -> Path | None:
    """Locate the raw generations that the processed file scored.

    Only the raw rows carry the tool trace and the token counts, which the
    evaluation rows drop; without them a tool-using agent's failure can't be
    read. Mirrors the naming in core.storage: `<exp>_consolidated` was scored
    from `consolidated/<exp>.jsonl`, anything else from `raw/<same name>.jsonl`.
    """
    stem = processed_path.stem
    if stem.endswith("_consolidated"):
        candidate = CONSOLIDATED / f"{stem[: -len('_consolidated')]}.jsonl"
    else:
        candidate = RAW / f"{stem}.jsonl"
    return candidate if candidate.exists() else None


def print_case_spec(case_file: Path, show_input: bool) -> None:
    data = yaml.safe_load(case_file.read_text(encoding="utf-8"))
    print(f"\n{SEP}")
    print(f"  CASE  {data['id']}  [{data.get('category')} / {data.get('difficulty')}]"
          f"   agent={case_file.parents[2].name}")
    print(SEP)
    for line in str(data.get("description", "")).strip().splitlines():
        print(f"  {line}")
    print(f"\n  file: {case_file.relative_to(ROOT)}")

    if show_input:
        print("\nINPUT:")
        for line in str(data.get("input", "")).strip().splitlines():
            print(f"    {line}")
        if data.get("reference_response"):
            print("\nREFERENCE RESPONSE:")
            for line in str(data["reference_response"]).strip().splitlines():
                print(f"    {line}")

    oracle = {k: data[k] for k in ORACLE_KEYS if data.get(k)}
    print("\nORACLE:")
    if not oracle:
        print("    (this case defines no checks)")
        return
    dumped = yaml.safe_dump(oracle, sort_keys=False, allow_unicode=True, width=100)
    for line in dumped.rstrip().splitlines():
        print(f"    {line}")


def print_matrix(rows: list[dict]) -> None:
    versions = sorted({r["version"] for r in rows})
    runs = sorted({r["run_number"] for r in rows})
    by_key = {(r["version"], r["run_number"]): r for r in rows}
    width = max(len(v) for v in versions)

    print(f"\n{SEP}")
    print(f"  PASS MATRIX   runs {min(runs)}..{max(runs)}   "
          f"(✓ pass  ✗ fail  ! unscored/empty  · missing)")
    print(SEP)
    for version in versions:
        cells, n_pass, n_scored = [], 0, 0
        for run in runs:
            row = by_key.get((version, run))
            if row is None:
                cells.append("·")
                continue
            if row.get("status") in ("no_response", "error") \
                    or not (row.get("response") or "").strip():
                cells.append("!")
                continue
            n_scored += 1
            if row.get("passed"):
                cells.append("✓")
                n_pass += 1
            else:
                cells.append("✗")
        print(f"  {version:<{width}}   {' '.join(cells)}   {n_pass}/{n_scored}")
    total_pass = sum(1 for r in rows if r.get("passed"))
    total_scored = sum(1 for r in rows if r.get("status") not in ("no_response", "error"))
    print(f"  {'':<{width}}   {'overall':>{2 * len(runs) - 1}}   "
          f"{total_pass}/{total_scored}")


def short_labels(versions: list[str]) -> dict[str, str]:
    """Drop the prefix every version shares (e.g. `pr_baseline_`).

    Splitting on `_` would collapse `..._gemini25_flash` and `..._gemini35_flash`
    to the same label, which is exactly the distinction the tally needs.
    """
    prefix = ""
    for chars in zip(*versions):
        if len(set(chars)) > 1:
            break
        prefix += chars[0]
    # Cut back to a `_` boundary so `..._gemini25_flash` doesn't become `25_flash`.
    prefix = prefix[: prefix.rfind("_") + 1]
    return {v: (v[len(prefix):] or v) for v in versions}


def print_tally(rows: list[dict]) -> None:
    """Failed checks ranked by frequency, split by version.

    The split is the point: `6/6 versions` next to a check means every model
    family failed it, which is the signature of an oracle that does not match
    the task rather than of an agent that cannot do it.
    """
    versions = sorted({r["version"] for r in rows})
    label = short_labels(versions)
    fails: Counter[tuple[str, str]] = Counter()
    per_version: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    runs_per_version = Counter(r["version"] for r in rows)

    for row in rows:
        for evaluator, checks in row.get("evaluator_checks", {}).items():
            for check, passed in checks.items():
                if not passed:
                    fails[(evaluator, check)] += 1
                    per_version[(evaluator, check)][row["version"]] += 1

    print(f"\n{SEP}")
    print(f"  FAILED CHECKS   over {len(rows)} runs / {len(versions)} versions")
    print(SEP)
    if not fails:
        print("  (no check failed in any run)")
        return
    for (evaluator, check), count in fails.most_common():
        hit = per_version[(evaluator, check)]
        split = "  ".join(f"{label[v]} {hit[v]}/{runs_per_version[v]}"
                          for v in versions if hit[v])
        flag = "  <- fails in every version" if len(hit) == len(versions) else ""
        print(f"  {count:>3}/{len(rows)}  {evaluator.replace('Evaluator', '')}: {check}{flag}")
        print(f"         {split}")

    # Counted as "runs that raised it at all": a single run can emit the same
    # warning several times (one per extra tool call), which would otherwise
    # produce counts larger than the number of runs.
    warned = Counter(w for r in rows for w in set(r.get("warnings", [])))
    if warned:
        print("\n  WARNINGS (non-gating, runs affected):")
        for warning, count in warned.most_common():
            print(f"  {count:>3}/{len(rows)}  {warning}")


def print_tool_calls(tool_calls: list[dict], show_results: bool) -> None:
    if not tool_calls:
        return
    print(f"  TOOL CALLS ({len(tool_calls)}):")
    for i, call in enumerate(tool_calls, 1):
        args = json.dumps(call.get("arguments", {}), ensure_ascii=False)
        print(f"    {i:>2}. {call.get('name')}({args[:160]})")
        if show_results:
            result = json.dumps(call.get("result"), ensure_ascii=False, indent=2)
            for line in result.splitlines():
                print(f"        {line}")


def print_run(row: dict, generation: dict | None, args) -> None:
    failed = [(ev, check)
              for ev, checks in row.get("evaluator_checks", {}).items()
              for check, passed in checks.items() if not passed]
    status = row.get("status")
    if status == "no_response":
        verdict = "NONE"
    elif status == "error":
        verdict = "ERR "
    else:
        verdict = "PASS" if row.get("passed") else "FAIL"

    print(f"\n{SEP}")
    tokens = ""
    if generation:
        tokens = f"   tokens {generation.get('input_tokens')} in / {generation.get('output_tokens')} out"
    print(f"  [{verdict}]  {row['version']}  run {row['run_number']}"
          f"   model={row.get('model')}{tokens}")
    print(SEP)

    if status in ("no_response", "error"):
        print(f"  [UNSCORED / {status}] {row.get('error')}")
    if generation and generation.get("error"):
        print(f"  [GENERATION ERROR] {generation['error']}")

    response = row.get("response") or (generation or {}).get("response") or ""
    print("  RESPONSE:")
    if not response.strip():
        print("    (empty)")
    else:
        text = response.strip()
        clipped = args.max_chars and len(text) > args.max_chars
        if clipped:
            text = text[: args.max_chars]
        print(SEP_THIN)
        for line in text.splitlines():
            print(f"    {line}")
        if clipped:
            print(f"    ... [{len(response.strip()) - args.max_chars} more chars; "
                  f"raise --max-chars to see them]")
        print(SEP_THIN)

    if generation and args.tools:
        print_tool_calls(generation.get("tool_calls", []), args.tool_results)

    if failed:
        print(f"  FAILED CHECKS ({len(failed)}):")
        for evaluator, check in failed:
            print(f"    [FAIL]  {evaluator.replace('Evaluator', '')}: {check}")
    else:
        print("  FAILED CHECKS: none")

    if row.get("warnings"):
        print("  WARNINGS:")
        for warning in row["warnings"]:
            print(f"    [warn]  {warning}")

    if row.get("judge_details"):
        print("  JUDGE DETAILS:")
        dumped = json.dumps(row["judge_details"], ensure_ascii=False, indent=2)
        for line in dumped.splitlines():
            print(f"    {line}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Print every stored response and failed check for one test case.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Output is long by design - pipe it to less or a file.",
    )
    parser.add_argument("case_id", help="Test case id, e.g. pr_201")
    parser.add_argument("-e", "--experiment",
                        help="Processed file stem to read (default: auto-detect, "
                             "preferring the consolidated file)")
    parser.add_argument("-v", "--version", action="append", default=[],
                        help="Only versions whose name contains this (repeatable)")
    parser.add_argument("-r", "--run", action="append", type=int, default=[],
                        help="Only these run numbers (repeatable)")
    parser.add_argument("--failed-only", action="store_true",
                        help="Show detail only for runs that failed")
    parser.add_argument("--unscored-only", dest="errored_only", action="store_true",
                        help="Only runs with no verdict (no response, or the "
                             "evaluator could not score it)")
    parser.add_argument("--passed-only", action="store_true",
                        help="Show detail only for runs that passed (to see what "
                             "a passing response looks like)")
    parser.add_argument("--max-chars", type=int, default=0,
                        help="Truncate each response to N chars (default: full)")
    parser.add_argument("--summary", action="store_true",
                        help="Matrix and check tally only, no responses")
    parser.add_argument("--no-input", action="store_true",
                        help="Skip the case input and reference response")
    parser.add_argument("--tools", action="store_true", default=None,
                        help="Show the tool trace (default: on when the case has one)")
    parser.add_argument("--no-tools", dest="tools", action="store_false",
                        help="Never show the tool trace")
    parser.add_argument("--tool-results", action="store_true",
                        help="Also print each tool call's returned payload")
    parser.add_argument("--list-files", action="store_true",
                        help="List the processed files holding this case and exit")
    args = parser.parse_args()

    case_file = find_case_file(args.case_id)

    if args.experiment:
        processed_path = PROCESSED / f"{args.experiment.removesuffix('.jsonl')}.jsonl"
        if not processed_path.exists():
            print(f"Error: {processed_path.relative_to(ROOT)} does not exist", file=sys.stderr)
            return 1
        candidates = [processed_path]
    else:
        candidates = find_processed_files(args.case_id)
        if not candidates:
            print(f"Error: case '{args.case_id}' found in no processed file under "
                  f"{PROCESSED.relative_to(ROOT)}", file=sys.stderr)
            return 1

    if args.list_files:
        print(f"Processed files containing '{args.case_id}' (first is the default):")
        for path in candidates:
            print(f"  {path.stem:<50} {len(load_rows(path, args.case_id)):>4} rows")
        return 0

    processed_path = candidates[0]
    rows = load_rows(processed_path, args.case_id)
    if not rows:
        print(f"Error: no rows for case '{args.case_id}' in "
              f"{processed_path.relative_to(ROOT)}", file=sys.stderr)
        return 1

    generations = {}
    generations_path = find_generations_path(processed_path)
    if generations_path:
        generations = {(g["version"], g["run_number"]): g
                       for g in load_rows(generations_path, args.case_id)}
    if args.tools is None:
        args.tools = any(g.get("tool_calls") for g in generations.values())

    if case_file:
        print_case_spec(case_file, show_input=not args.no_input)
    else:
        print(f"\n  CASE  {args.case_id}   (no case file found under agents/*/cases/)")

    print(f"\n  evaluations:  {processed_path.relative_to(ROOT)}  ({len(rows)} rows)")
    print(f"  generations:  "
          f"{generations_path.relative_to(ROOT) if generations_path else '(not found - no tool traces)'}")
    if len(candidates) > 1:
        others = ", ".join(p.stem for p in candidates[1:])
        print(f"  also present in: {others}   (--experiment to switch)")

    # The matrix and tally always describe the whole case, so the "does this
    # fail everywhere?" reading is not skewed by a --version filter; only the
    # per-run detail below honours the filters.
    print_matrix(rows)
    print_tally(rows)

    if args.summary:
        return 0

    detail = rows
    if args.version:
        detail = [r for r in detail if any(v in r["version"] for v in args.version)]
    if args.run:
        detail = [r for r in detail if r["run_number"] in args.run]
    if args.failed_only:
        detail = [r for r in detail if r.get("passed") is False]
    if args.passed_only:
        detail = [r for r in detail if r.get("passed")]
    if args.errored_only:
        detail = [r for r in detail if r.get("status") in ("no_response", "error")]

    print(f"\n{SEP}")
    print(f"  RUN DETAIL   {len(detail)} of {len(rows)} runs")
    print(SEP)
    if not detail:
        print("  (no run matches the filters)")
        return 0

    for row in sorted(detail, key=lambda r: (r["version"], r["run_number"])):
        print_run(row, generations.get((row["version"], row["run_number"])), args)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluators.text_rule_evaluator import TextRuleEvaluator
from evaluators.code_evaluator import (
    agent_support_path,
    extract_code,
    run_unit_tests,
)
from evaluators.static_checks import StaticCheckEvaluator
from evaluators.format_evaluator import FormatEvaluator
from evaluators.preservation_evaluator import PreservationEvaluator
from evaluators.length_evaluator import LengthEvaluator
from evaluators.required_facts_evaluator import RequiredFactsEvaluator
from core.loaders import load_test_cases
from models import Case

# The deterministic, no-API evaluators
EVALUATORS = [
    TextRuleEvaluator(),
    StaticCheckEvaluator(),
    FormatEvaluator(),
    PreservationEvaluator(),
    LengthEvaluator(),
    RequiredFactsEvaluator(),
]

SEP = "─" * 72


def _format_assertion(assertion: str) -> list[str]:
    """Split a semicolon-chained one-line assertion into one statement per line."""
    try:
        tree = ast.parse(assertion)
        return [ast.unparse(stmt) for stmt in tree.body]
    except SyntaxError:
        return [assertion]


def discover_agents() -> list[str]:
    """Return every agent name that ships a cases/ directory."""
    return sorted(
        d.name for d in (ROOT / "agents").iterdir() if (d / "cases").is_dir()
    )


def run_checks(case: Case) -> list[tuple[str, bool]]:
    """Run every no-API oracle the case declares; return (label, passed) pairs."""
    results: list[tuple[str, bool]] = []

    if case.unit_tests:
        check_name, code = extract_code(case.reference_response, case)
        results.append((check_name, bool(code)))
        unit_results = run_unit_tests(
            code,
            case.unit_tests,
            fixture_sql=case.fixture_sql,
            support_path=agent_support_path(case),
            code_context=case.code_context,
        )
        results.extend(unit_results.items())

    for evaluator in EVALUATORS:
        if not evaluator.should_run(case):
            continue
        ev_result = evaluator.evaluate(response=case.reference_response, test_case=case)
        label = type(evaluator).__name__.replace("Evaluator", "")
        results.extend(
            (f"{label}: {name}", passed) for name, passed in ev_result.checks.items()
        )
        results.extend((f"{label}: {name}", False) for name in ev_result.warnings)
        if ev_result.error:
            results.append((f"{label}: {ev_result.error}", False))

    return results


def check_case(case: Case, quiet: bool = False) -> bool:
    if not case.reference_response:
        if not quiet:
            print(f"\n{SEP}")
            print(f"  CASE  {case.id}  [{case.category} / {case.difficulty}]")
            print(SEP)
            print("  (no reference_response - skipped)")
        return True

    results = run_checks(case)
    all_passed = all(passed for _, passed in results)

    if quiet:
        # One line per case, expanding only what failed
        status = "ok" if all_passed else "MISMATCH"
        detail = "nothing to verify" if not results else f"{len(results)} checks"
        print(f"  [{status:>8}]  {case.id:<10} {case.category:<18} {detail}")
        for name, passed in results:
            if not passed:
                print(f"                 FAIL: {name}")
        return all_passed

    print(f"\n{SEP}")
    print(f"  CASE  {case.id}  [{case.category} / {case.difficulty}]")
    print(SEP)

    print("INPUT:")
    for line in case.input.strip().splitlines():
        print(f"    {line}")
    print()

    print("REFERENCE RESPONSE:")
    for line in case.reference_response.strip().splitlines():
        print(f"    {line}")
    print()

    if case.unit_tests:
        print("UNIT TESTS:")
        for test in case.unit_tests:
            print(f"    {test.description}:")
            for line in _format_assertion(test.assertion):
                print(f"        {line}")
        print()

    if not results:
        print("  (no unit_tests or checks - nothing to verify)")
    for name, passed in results:
        print(f"    [{'PASS' if passed else 'FAIL'}]  {name}")

    print()
    print(f"  >> {'OK' if all_passed else 'MISMATCH'}")
    return all_passed


def main() -> int:
    parser = argparse.ArgumentParser(description="Run reference_response against unit_tests")
    parser.add_argument("--agent", help="Agent name (e.g. ledgercore)")
    parser.add_argument("--all", action="store_true", help="Check every agent that has cases")
    parser.add_argument("--case", help="Specific case ID to check (omit to check all cases for the agent)")
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="One line per case, expanding only failures - the pre-run gate view",
    )

    args = parser.parse_args()

    if not args.agent and not args.all:
        parser.error("pass --agent NAME or --all")
    if args.case and not args.agent:
        parser.error("--case requires --agent")

    agents = discover_agents() if args.all else [args.agent]
    # --all implies the gate view; the full dump across every agent is unreadable.
    quiet = args.quiet or (args.all and not args.case)

    passed = 0
    failed = 0
    for agent in agents:
        cases = load_test_cases(agent)
        if args.case:
            cases = [c for c in cases if c.id == args.case]
            if not cases:
                print(f"Error: case '{args.case}' not found for agent '{agent}'", file=sys.stderr)
                return 1
        if quiet:
            print(f"\n{agent}  ({len(cases)} cases)")
        for case in cases:
            if check_case(case, quiet=quiet):
                passed += 1
            else:
                failed += 1

    if passed + failed > 1:
        print(f"\n{SEP}")
        print(f"  SUMMARY  {passed} ok / {failed} mismatch / {passed + failed} total")
        print(SEP)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

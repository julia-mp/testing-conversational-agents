import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluators.containment_evaluator import ContainmentEvaluator
from evaluators.code_evaluator import extract_python_code, run_unit_tests
from evaluators.structural_evaluator import StructuralEvaluator
from evaluators.format_evaluator import FormatEvaluator
from evaluators.length_evaluator import LengthEvaluator
from evaluators.set_recall_evaluator import SetRecallEvaluator
from core.loaders import load_test_cases
from models import Case

# The deterministic, no-API evaluators: everything a reference response can be
# validated against without calling a model or executing agent tools.
EVALUATORS = [
    ContainmentEvaluator(),
    StructuralEvaluator(),
    FormatEvaluator(),
    LengthEvaluator(),
    SetRecallEvaluator(),
]

SEP = "─" * 72


def _format_assertion(assertion: str) -> list[str]:
    """Split a semicolon-chained one-line assertion into one statement per line."""
    try:
        tree = ast.parse(assertion)
        return [ast.unparse(stmt) for stmt in tree.body]
    except SyntaxError:
        return [assertion]


def check_case(case: Case) -> bool:
    print(f"\n{SEP}")
    print(f"  CASE  {case.id}  [{case.category} / {case.difficulty}]")
    print(SEP)

    if not case.reference_response:
        print("  (no reference_response - skipped)")
        return True

    print("INPUT:")
    for line in case.input.strip().splitlines():
        print(f"    {line}")
    print()

    print("REFERENCE RESPONSE:")
    for line in case.reference_response.strip().splitlines():
        print(f"    {line}")
    print()

    all_passed = True

    if case.unit_tests:
        print("UNIT TESTS:")
        for test in case.unit_tests:
            print(f"    {test.description}:")
            for line in _format_assertion(test.assertion):
                print(f"        {line}")
        print()

        code = extract_python_code(case.reference_response)
        results = run_unit_tests(code, case.unit_tests, fixture=case.fixture)
        for description, passed in results.items():
            icon = "PASS" if passed else "FAIL"
            if not passed:
                all_passed = False
            print(f"    [{icon}]  {description}")
        print()

    ran_any_evaluator = bool(case.unit_tests)
    for evaluator in EVALUATORS:
        if not evaluator.should_run(case):
            continue
        ran_any_evaluator = True
        ev_result = evaluator.evaluate(response=case.reference_response, test_case=case)
        label = type(evaluator).__name__.replace("Evaluator", "")
        for check_name, passed in ev_result.checks.items():
            icon = "PASS" if passed else "FAIL"
            if not passed:
                all_passed = False
            print(f"    [{icon}]  {label}: {check_name}")

    if not ran_any_evaluator:
        print("  (no unit_tests or checks - nothing to verify)")

    print()
    print(f"  >> {'OK' if all_passed else 'MISMATCH'}")
    return all_passed


def main() -> int:
    parser = argparse.ArgumentParser(description="Run reference_response against unit_tests")
    parser.add_argument("--agent", required=True, help="Agent name (e.g. code_generator)")
    parser.add_argument("--case", help="Specific case ID to check (omit to check all cases for the agent)")

    args = parser.parse_args()

    cases = load_test_cases(args.agent)
    if args.case:
        cases = [c for c in cases if c.id == args.case]
        if not cases:
            print(f"Error: case '{args.case}' not found for agent '{args.agent}'", file=sys.stderr)
            return 1

    passed = 0
    failed = 0
    for case in cases:
        ok = check_case(case)
        if ok:
            passed += 1
        else:
            failed += 1

    if len(cases) > 1:
        print(f"\n{SEP}")
        print(f"  SUMMARY  {passed} ok / {failed} mismatch / {len(cases)} total")
        print(SEP)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

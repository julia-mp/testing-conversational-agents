import argparse
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.registry import AGENTS
from core.loaders import load_agent_version, load_test_cases, load_prompt
from evaluators import EVALUATORS
from models import Case

SEP = "─" * 72
SEP_THIN = "·" * 72


def _wrap(text: str, indent: int = 4) -> str:
    prefix = " " * indent
    return textwrap.fill(text, width=88, initial_indent=prefix, subsequent_indent=prefix)


def _print_case_header(case: Case) -> None:
    print(f"\n{SEP}")
    print(f"  CASE  {case.id}  [{case.category} / {case.difficulty}]")
    print(SEP)
    print(f"  {case.description}")
    print()


def _print_input(case: Case) -> None:
    for turn in case.conversation:
        print(f"PRIOR TURN ({turn.role}):")
        for line in turn.content.strip().splitlines():
            print(f"    {line}")
        print()
    print("INPUT:")
    for line in case.input.strip().splitlines():
        print(f"    {line}")
    print()


def _print_response(response: str | None, error: str | None, tokens: tuple[int, int]) -> None:
    in_tok, out_tok = tokens
    print(f"RESPONSE:  (tokens: {in_tok} in / {out_tok} out)")
    if error:
        print(f"    [ERROR] {error}")
    elif response:
        print(SEP_THIN)
        for line in response.strip().splitlines():
            print(f"    {line}")
        print(SEP_THIN)
    print()


def _print_checks(all_checks: dict[str, dict[str, bool]], case: Case) -> None:
    print("EVALUATION:")
    if not all_checks:
        print("    (no evaluators ran for this case)")
        print()
        return

    overall_passed = True
    for evaluator_name, checks in all_checks.items():
        label = evaluator_name.replace("Evaluator", "")
        for check_name, passed in checks.items():
            icon = "PASS" if passed else "FAIL"
            if not passed:
                overall_passed = False

            # Containment checks are now per-term (e.g. "must_contain:ckt-D90"
            # or "must_contain_in[root_cause]:ckt-D90"), so the term is already
            # in the check name and needs no extra detail.
            print(f"    [{icon}]  {label}: {check_name}")

    print()
    if overall_passed:
        print("  >> OVERALL: PASSED")
    else:
        print("  >> OVERALL: FAILED")
    print()


def _print_reference(case: Case) -> None:
    if case.reference_response:
        print("REFERENCE RESPONSE:")
        for line in case.reference_response.strip().splitlines():
            print(f"    {line}")
        print()


def run_case(case: Case, version_name: str) -> bool:
    version = load_agent_version(version_name)
    system_prompt = load_prompt(version.agent, version.prompt)
    agent = AGENTS[version.agent]

    _print_case_header(case)
    _print_input(case)

    result = agent.generate(
        system_prompt=system_prompt,
        version=version,
        case=case,
    )

    _print_response(
        response=result.response,
        error=result.error,
        tokens=(result.input_tokens, result.output_tokens),
    )

    # _print_reference(case)

    if result.error:
        print("  >> OVERALL: ERROR (skipped evaluation)")
        print()
        return False

    evaluator_checks: dict[str, dict[str, bool]] = {}
    for evaluator in EVALUATORS:
        if evaluator.should_run(case):
            ev_result = evaluator.evaluate(
                response=result.response,
                test_case=case,
                tool_calls=result.tool_calls,
            )
            evaluator_checks[type(evaluator).__name__] = ev_result.checks

    _print_checks(evaluator_checks, case)
    return all(v for checks in evaluator_checks.values() for v in checks.values())


def list_versions() -> None:
    import yaml

    agents_dir = ROOT / "agents"
    found = False
    for agent_dir in sorted(agents_dir.iterdir()):
        versions_file = agent_dir / "versions.yaml"
        if not versions_file.exists():
            continue
        data = yaml.safe_load(versions_file.read_text(encoding="utf-8"))
        for entry in data.get("versions", []):
            print(f"  {entry['name']}  (agent={agent_dir.name}, model={entry['model']}, prompt={entry['prompt']})")
            found = True
    if not found:
        print("  No versions found.")


def list_cases(agent_name: str) -> None:
    cases = load_test_cases(agent_name)
    if not cases:
        print(f"  No test cases found for agent '{agent_name}'.")
        return
    for case in cases:
        checks_info = ""
        if case.checks:
            counts = {
                "must_contain": len(case.checks.must_contain),
                "must_not_contain": len(case.checks.must_not_contain),
                "must_not_assert": len(case.checks.must_not_assert),
                "must_contain_in": sum(len(t) for t in case.checks.must_contain_in.values()),
                "must_not_contain_in": sum(
                    len(t) for t in case.checks.must_not_contain_in.values()
                ),
            }
            parts = [f"{name}({n})" for name, n in counts.items() if n]
            checks_info = " [checks: " + ", ".join(parts) + "]" if parts else ""
        structural_info = f" [structural: {', '.join(f'{k}={v}' for k, v in case.structural.items())}]" if case.structural else ""
        unit_info = f" [unit_tests: {len(case.unit_tests)}]" if case.unit_tests else ""
        print(f"  {case.id:<12}  {case.category:<12}  {case.difficulty:<8}  {case.description[:50]}{checks_info}{structural_info}{unit_info}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Interactive test case reviewer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", help="Agent version name to run (from versions.yaml)")
    parser.add_argument("--case", help="Specific case ID to run (omit to run all cases for the agent)")
    parser.add_argument("--agent", help="Agent name (e.g. code_generator) - required with --list-cases or when --version is omitted")
    parser.add_argument("--list-versions", action="store_true", help="List all available agent versions and exit")
    parser.add_argument("--list-cases", action="store_true", help="List all test cases for --agent and exit")

    args = parser.parse_args()

    if args.list_versions:
        print("Available versions:")
        list_versions()
        return 0

    if args.list_cases:
        if not args.agent:
            print("Error: --agent is required with --list-cases", file=sys.stderr)
            return 1
        print(f"Test cases for agent '{args.agent}':")
        list_cases(args.agent)
        return 0

    if not args.version:
        print("Error: --version is required (use --list-versions to see options)", file=sys.stderr)
        return 1

    version = load_agent_version(args.version)
    cases = load_test_cases(version.agent)

    if args.case:
        cases = [c for c in cases if c.id == args.case]
        if not cases:
            print(f"Error: case '{args.case}' not found for agent '{version.agent}'", file=sys.stderr)
            return 1

    print(f"Version:  {args.version}")
    print(f"Agent:    {version.agent}")
    print(f"Model:    {version.model}")
    print(f"Prompt:   {version.prompt}")
    print(f"Cases:    {len(cases)}")

    passed = 0
    failed = 0
    for case in cases:
        ok = run_case(case, args.version)
        if ok:
            passed += 1
        else:
            failed += 1

    if len(cases) > 1:
        print(f"\n{SEP}")
        print(f"  SUMMARY  {passed} passed / {failed} failed / {len(cases)} total")
        print(SEP)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

import argparse
import json
import sys
import textwrap
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.registry import AGENTS
from core.loaders import list_agent_versions, load_agent_version, load_test_cases, load_prompt
from core.storage import get_output_path, save_results
from evaluators import EVALUATORS
from models import AgentVersion, Case, ExecutionResult, StaticCheckExemption, ToolCall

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


def _scalar(value: Any, width: int = 48) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= width else text[: width - 1] + "\u2026"


def _fmt_args(args: dict[str, Any]) -> str:
    return ", ".join(f"{k}={_scalar(v)}" for k, v in args.items())


def _tool_result_preview(result: Any, width: int = 96) -> str | None:
    if result is None:
        return None

    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) <= width:
        return text

    if isinstance(result, dict):
        if "error" in result:
            return _scalar(f"error: {result['error']}", width)
        sizes = ", ".join(f"{k}[{len(v)}]" for k, v in result.items() if isinstance(v, list))
        summary = result.get("summary")
        gist = _fmt_args(summary) if isinstance(summary, dict) and summary else ""
        parts = [part for part in (sizes, gist) if part]
        if parts:
            return _scalar(" | ".join(parts), width)

    return text[: width - 1] + "\u2026"


def _print_tool_calls(tool_calls: list[ToolCall]) -> None:
    distinct = {call.name for call in tool_calls}
    print(f"TOOL CALLS:  {len(tool_calls)} calls / {len(distinct)} distinct tools")
    if not tool_calls:
        print("    (none)")
        print()
        return

    for i, call in enumerate(tool_calls, 1):
        head = f"    {i:2}.{call.index} {call.name}"
        args = _fmt_args(call.arguments)
        if args:
            print(textwrap.fill(
                args, width=100, initial_indent=f"{head}  ", subsequent_indent=" " * 12,
            ))
        else:
            print(head)
        preview = _tool_result_preview(call.result)
        if preview is not None:
            print(f"        -> {preview}")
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

            # text-rule check names already carry the term
            # (e.g. "must_contain_in[root_cause]:ckt-D90")
            print(f"    [{icon}]  {label}: {check_name}")

    print()
    if overall_passed:
        print("  >> OVERALL: PASSED")
    else:
        print("  >> OVERALL: FAILED")
    print()


def _print_checkeval_items(items: list[dict]) -> None:
    for item in items:
        if not item.get("answered", True):
            icon = "MISS"
        elif item["passed"]:
            icon = "PASS"
        else:
            # a failed advisory criterion is drift, not a functional failure
            icon = "FAIL" if item["gating"] else "WARN"
        scope = "gating" if item["gating"] else "advisory"
        print(f"    [{icon}]  {item['id']}  ({scope})")
        if item.get("reason"):
            print(_wrap(item["reason"], indent=8))


def _print_mcq_items(items: list[dict]) -> None:
    for item in items:
        if item.get("error"):
            print(f"    [ERR ]  {item['id']}")
            print(_wrap(item["error"], indent=8))
            continue
        icon = "PASS" if item["passed"] else "FAIL"
        # stored ordinal is 0-based; show it 1-based, so "4/5" reads as the 4th
        # rung of five
        rung = f"{item['chosen']} ({item['ordinal'] + 1}/{item['n_options']})"
        print(f"    [{icon}]  {item['id']}: chose {rung}, gate={item['min_acceptable']}")
        if item.get("reason"):
            print(_wrap(item["reason"], indent=8))


def _print_judges(judge_details: dict[str, Any]) -> None:
    """Print each judge's per-item verdict and its stated reasoning.

    Rationale only ever reaches judge_details; `checks` carries bare booleans.
    """
    if not judge_details:
        return

    print("JUDGES:")
    for style, detail in judge_details.items():
        print(f"  {style}  (model={detail.get('judge_model')}, "
              f"template={detail.get('template_version')})")

        # whole-judge failure, as opposed to the per-item errors MCQ records
        if detail.get("error"):
            print(f"    [ERR ]  {detail['error']}")
            if detail.get("raw"):
                print(_wrap(f"raw: {detail['raw'][:500]}", indent=8))
        elif "criteria" in detail:
            _print_checkeval_items(detail["criteria"])
        elif "questions" in detail:
            _print_mcq_items(detail["questions"])
        else:
            # unknown judge style: dump it rather than hide it
            print(_wrap(json.dumps(detail, ensure_ascii=False), indent=4))
        print()


def _print_reference(case: Case) -> None:
    if case.reference_response:
        print("REFERENCE RESPONSE:")
        for line in case.reference_response.strip().splitlines():
            print(f"    {line}")
        print()


def run_case(
    case: Case,
    version: AgentVersion,
    system_prompt: str,
    experiment: str,
    run_number: int = 1,
    total_runs: int = 1,
) -> tuple[bool, ExecutionResult]:
    """Generate one response for `case` and print the review.

    Returns the verdict alongside the `ExecutionResult` for the generation, so
    the caller can persist it. The row is built even when the generation
    errored: an errored run was still paid for, and it is evidence about the
    version.
    """
    agent = AGENTS[version.agent]

    _print_case_header(case)
    if total_runs > 1:
        print(f"  RUN {run_number}/{total_runs}")
        print()
    _print_input(case)

    result = agent.generate(
        system_prompt=system_prompt,
        version=version,
        case=case,
    )

    execution = ExecutionResult(
        experiment=experiment,
        agent=version.agent,
        version=version.name,
        model=result.model,
        prompt=version.prompt,
        case_id=case.id,
        run_number=run_number,
        input=case.input,
        response=result.response,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        error=result.error,
        timestamp=datetime.now(),
        tool_calls=result.tool_calls,
    )

    _print_tool_calls(result.tool_calls)

    _print_response(
        response=result.response,
        error=result.error,
        tokens=(result.input_tokens, result.output_tokens),
    )

    # _print_reference(case)

    if result.error:
        print("  >> OVERALL: ERROR (skipped evaluation)")
        print()
        return False, execution

    evaluator_checks: dict[str, dict[str, bool]] = {}
    judge_details: dict[str, Any] = {}
    for evaluator in EVALUATORS:
        if evaluator.should_run(case):
            ev_result = evaluator.evaluate(
                response=result.response,
                test_case=case,
                tool_calls=result.tool_calls,
            )
            evaluator_checks[type(evaluator).__name__] = ev_result.checks
            # keyed by judge style, so several judges merge without collision
            judge_details.update(ev_result.judge_details)

    # before the checks, so the OVERALL verdict stays the last line printed
    _print_judges(judge_details)
    _print_checks(evaluator_checks, case)
    passed = all(v for checks in evaluator_checks.values() for v in checks.values())
    return passed, execution


def list_versions() -> None:
    entries = list_agent_versions()
    for entry in entries:
        print(f"  {entry['name']}  (agent={entry['agent']}, model={entry['model']}, prompt={entry['prompt']})")
    if not entries:
        print("  No versions found.")


def list_cases(agent_name: str) -> None:
    cases = load_test_cases(agent_name)
    if not cases:
        print(f"  No test cases found for agent '{agent_name}'.")
        return
    for case in cases:
        checks_info = ""
        if case.text_rules:
            counts = {
                "must_contain": len(case.text_rules.must_contain),
                "must_not_contain": len(case.text_rules.must_not_contain),
                "must_not_assert": len(case.text_rules.must_not_assert),
                "must_contain_in": sum(len(t) for t in case.text_rules.must_contain_in.values()),
                "must_not_contain_in": sum(
                    len(t) for t in case.text_rules.must_not_contain_in.values()
                ),
            }
            parts = [f"{name}({n})" for name, n in counts.items() if n]
            checks_info = " [text_rules: " + ", ".join(parts) + "]" if parts else ""
        static_info = ""
        if case.static_checks:
            entries = ", ".join(
                f"{name}={'except ' + ','.join(value.excepted) if isinstance(value, StaticCheckExemption) else value}"
                for name, value in case.static_checks.root.items()
            )
            static_info = f" [static_checks: {entries}]"
        unit_info = f" [unit_tests: {len(case.unit_tests)}]" if case.unit_tests else ""
        print(f"  {case.id:<12}  {case.category:<12}  {case.difficulty:<8}  {case.description[:50]}{checks_info}{static_info}{unit_info}")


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
    parser.add_argument(
        "--runs",
        type=int,
        default=1,
        help=(
            "Repeat each case this many times (default 1). Tool-call counts and "
            "check outcomes vary run to run, so a single run cannot separate a "
            "version difference from sampling noise"
        ),
    )
    parser.add_argument(
        "--label",
        default=None,
        help=(
            "Run id naming the raw file (default: a timestamp). Reusing a label "
            "appends to the same file, which groups a session's runs - do that "
            "only while the prompts under review are unchanged, since the rows "
            "record the version name and not the prompt text"
        ),
    )
    parser.add_argument(
        "--experiment",
        default=None,
        help="Experiment name for the raw file (default: review_<agent>)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Print only; do not write the generations to storage/raw",
    )

    args = parser.parse_args()

    if args.runs < 1:
        print("Error: --runs must be at least 1", file=sys.stderr)
        return 1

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
    system_prompt = load_prompt(version.agent, version.prompt)
    cases = load_test_cases(version.agent)

    if args.case:
        cases = [c for c in cases if c.id == args.case]
        if not cases:
            print(f"Error: case '{args.case}' not found for agent '{version.agent}'", file=sys.stderr)
            return 1

    # Same (experiment, run_id) naming as run_experiment.py, so a reviewed run
    # lands in storage/raw as a normal generation file and can be scored or
    # consolidated by the existing pipeline rather than only read off the
    # terminal.
    experiment = args.experiment or f"review_{version.agent}"
    run_id = args.label or datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_path = get_output_path(experiment, run_id, processed=False) if not args.no_save else None

    print(f"Version:  {args.version}")
    print(f"Agent:    {version.agent}")
    print(f"Model:    {version.model}")
    print(f"Prompt:   {version.prompt}")
    print(f"Cases:    {len(cases)}")
    print(f"Runs:     {args.runs} per case ({len(cases) * args.runs} generations)")
    print(f"Raw:      {raw_path if raw_path else '(not saved: --no-save)'}")

    passed = 0
    failed = 0
    for case in cases:
        for run_number in range(1, args.runs + 1):
            ok, execution = run_case(
                case,
                version,
                system_prompt,
                experiment=experiment,
                run_number=run_number,
                total_runs=args.runs,
            )
            # saved per generation rather than at the end, so an interrupted or
            # crashed review keeps the runs it already paid for
            if not args.no_save:
                save_results(experiment, execution, run_id)
            if ok:
                passed += 1
            else:
                failed += 1

    total = passed + failed
    if total > 1:
        print(f"\n{SEP}")
        print(f"  SUMMARY  {passed} passed / {failed} failed / {total} total")
        print(SEP)

    if raw_path:
        print(f"\n  raw_output={raw_path}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

from collections import defaultdict
from typing import Any, Callable, TypedDict

from evaluation.functional.metrics import K_VALUES, calculate_pass_at_k

class Stats(TypedDict):
    total: int
    passed: int

class ResultRow(TypedDict):
    model: str
    prompt: str
    case_id: str
    passed: bool

def _new_stats() -> Stats:
    return {
        "total": 0,
        "passed": 0,
    }

class EvaluationSummary:
    def __init__(self):
        self.total = 0
        self.passed = 0

        self.by_model: defaultdict[str, Stats] = defaultdict(_new_stats)
        self.by_prompt: defaultdict[str, Stats] = defaultdict(_new_stats)
        self.by_configuration: defaultdict[str, Stats] = defaultdict(_new_stats)
        self.by_category: defaultdict[str, Stats] = defaultdict(_new_stats)
        self.by_difficulty: defaultdict[str, Stats] = defaultdict(_new_stats)
        self.by_case: defaultdict[str, Stats] = defaultdict(_new_stats)
        self.by_evaluator: defaultdict[str, Stats] = defaultdict(_new_stats)
        self._results: list[ResultRow] = []

    @staticmethod
    def _bump_stats(
        store: defaultdict[str, Stats],
        key: str,
        passed: bool,
    ) -> None:
        store[key]["total"] += 1
        if passed:
            store[key]["passed"] += 1

    def add(
        self,
        model: str,
        prompt: str,
        case_id: str,
        passed: bool,
        evaluator_checks: dict[str, dict[str, bool]] | None = None,
        category: str | None = None,
        difficulty: str | None = None,
    ):
        self.total += 1
        if passed:
            self.passed += 1

        for store, key in [
            (self.by_model, model),
            (self.by_prompt, prompt),
            (self.by_configuration, f"{model}/{prompt}"),
            (self.by_case, case_id),
        ]:
            self._bump_stats(store, key, passed)

        if category:
            self._bump_stats(self.by_category, category, passed)

        if difficulty:
            self._bump_stats(self.by_difficulty, difficulty, passed)

        if evaluator_checks:
            for evaluator_name, checks in evaluator_checks.items():
                self._bump_stats(
                    self.by_evaluator,
                    evaluator_name,
                    all(checks.values()),
                )

        self._results.append({"model": model, "prompt": prompt, "case_id": case_id, "passed": passed})

    @staticmethod
    def _rate(stats: Stats) -> float:
        if stats["total"] == 0:
            return 0.0
        return stats["passed"] / stats["total"] * 100

    def _pass_at_k_by(
        self,
        group_fn: Callable[[ResultRow], str],
    ) -> dict[int, dict[str, float]]:
        by_group: dict[str, list[ResultRow]] = defaultdict(list)
        for r in self._results:
            by_group[group_fn(r)].append(r)
        return {
            k: {
                group: calculate_pass_at_k(rows, k) * 100
                for group, rows in by_group.items()
            }
            for k in K_VALUES
        }

    def _print_pass_at_k(
        self,
        title: str,
        group_fn: Callable[[ResultRow], str],
    ):
        print(f"\n{title}")
        print("-" * 60)
        by_k = self._pass_at_k_by(group_fn)
        for k in K_VALUES:
            print(f"\n  Pass@{k}")
            for group, rate in sorted(by_k[k].items()):
                print(f"  {group:<28}{rate:.1f}%")

    def _print_stats_section(
        self,
        title: str,
        store: defaultdict[str, Stats],
        sort_key: Callable[[tuple[str, Stats]], Any] | None = None,
    ):
        if not store:
            return

        print(f"\n{title}")
        print("-" * 60)

        items = store.items()
        if sort_key is not None:
            items = sorted(items, key=sort_key)
        else:
            items = sorted(items)

        for key, stats in items:
            print(
                f"{key:<30}"
                f"{stats['passed']:>4}/{stats['total']:<4}"
                f"({self._rate(stats):.1f}%)"
            )

    def print_report(self):
        print("\n" + "=" * 60)
        print("EXPERIMENT SUMMARY")
        print("=" * 60)

        print(f"Total evaluations : {self.total}")
        print(f"Passed            : {self.passed}")
        print(f"Failed            : {self.total - self.passed}")
        approval_rate = (self.passed / self.total * 100) if self.total else 0.0
        print(f"Approval Rate     : {approval_rate:.1f}%")

        print("\nPASS@K")
        print("-" * 60)
        for k in K_VALUES:
            results = calculate_pass_at_k(self._results, k) * 100
            print(f"Pass@{k:<2} {results:.1f}%")

        self._print_stats_section("BY EVALUATOR", self.by_evaluator)
        self._print_stats_section("BY MODEL", self.by_model)
        self._print_stats_section("BY PROMPT", self.by_prompt)
        self._print_stats_section("BY CONFIGURATION", self.by_configuration)
        self._print_stats_section("BY CATEGORY", self.by_category)
        self._print_stats_section("BY DIFFICULTY", self.by_difficulty)

        self._print_pass_at_k("PASS@K BY PROMPT", lambda result: result["prompt"])
        self._print_pass_at_k(
            "PASS@K BY CONFIGURATION",
            lambda result: f"{result['model']}/{result['prompt']}",
        )

        self._print_stats_section(
            "BY TEST CASE",
            self.by_case,
            sort_key=lambda x: x[1]["passed"] / x[1]["total"],
        )

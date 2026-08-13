"""Is intra-cell semantic stability an artefact of the encoder that measured it?

The stability metric reports a cosine similarity, so it inherits whatever the
sentence encoder considers similar. That makes one obvious objection available to
anyone reading the results: the ranking is a property of the embedding model, not
of the agent. This script answers it by recomputing the same metric under several
encoders and reporting whether the conclusions move.

Three things decide that, and they are reported separately because they can
disagree:

* coverage - how much of each response the encoder actually saw. An encoder that
  truncates scores response openings, and drops more from the verbose versions,
  so its bias covaries with the variable under test.
* agreement on cells - Spearman over the per-cell scores, the largest sample
  available and therefore the sensitive test of "same measurement".
* agreement on conclusions - Kendall tau over the version ranking, which is what
  the thesis actually claims. Absolute levels are expected to differ between
  encoders and are not comparable; only the ordering is.

    uv run python scripts/embedding_sensitivity.py
    uv run python scripts/embedding_sensitivity.py --experiment f1_prisma
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from math import isnan
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.report import _common_prefix
from metrics.config import DEFAULT_CONFIG_PATH, load_metrics_config
from metrics.dataset import load_run_records
from metrics.estimators import nanmean
from metrics.similarity import DEFAULT_MODEL, _load_model, cell_semantic_stability, is_local

# The production encoder, and the open-weights model the cross-check runs
# against. The first is the reference every other column is compared to.
DEFAULT_MODELS = (DEFAULT_MODEL, "local:BAAI/bge-m3")

DEFAULT_OUT = ROOT / "storage" / "metrics" / "embedding_sensitivity.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--experiment",
        action="append",
        default=None,
        help="Experiment to analyse; repeatable (default: every experiment)",
    )
    parser.add_argument(
        "--model",
        action="append",
        default=None,
        help=f"Encoder to compare; repeatable (default: {', '.join(DEFAULT_MODELS)})",
    )
    parser.add_argument("--out", default=None, help=f"Output json (default: {DEFAULT_OUT})")
    return parser.parse_args()


def coverage(model_name: str, texts: list[str]) -> dict:
    """Share of responses the encoder sees whole, and how much it drops.

    Only local encoders can be short-changed silently. A hosted one rejects
    input past its window rather than truncating it, so reaching this point at
    all means every response was encoded whole.
    """
    if not is_local(model_name):
        return {"window": None, "responses_whole": 1.0, "mean_share_seen": 1.0}
    model = _load_model(model_name)
    limit = model.max_seq_length
    lengths = [
        len(model.tokenizer.encode(text, add_special_tokens=False)) for text in texts
    ]
    seen = [min(n, limit) / n for n in lengths if n]
    return {
        "window": limit,
        "responses_whole": sum(1 for n in lengths if n <= limit) / len(lengths),
        "mean_share_seen": nanmean(seen),
    }


def by_version(stability: dict) -> dict:
    grouped = defaultdict(list)
    for (version, _), score in stability.items():
        grouped[version].append(score)
    return {version: nanmean(scores) for version, scores in sorted(grouped.items())}


def _paired(a: dict, b: dict) -> tuple[list, list]:
    """Values for the keys both dicts measured, in a shared order."""
    keys = [
        key for key in sorted(a.keys() & b.keys())
        if not (isnan(a[key]) or isnan(b[key]))
    ]
    return [a[key] for key in keys], [b[key] for key in keys]


def correlations(reference: dict, other: dict) -> dict:
    """How far the two encoders agree, on cells and on the version ranking."""
    from scipy.stats import kendalltau, spearmanr

    cells_a, cells_b = _paired(reference, other)
    versions_a, versions_b = _paired(by_version(reference), by_version(other))
    out = {"n_cells": len(cells_a), "n_versions": len(versions_a)}
    if len(cells_a) > 2:
        rho, p = spearmanr(cells_a, cells_b)
        out["cell_spearman"] = float(rho)
        out["cell_spearman_p"] = float(p)
    if len(versions_a) > 2:
        tau, p = kendalltau(versions_a, versions_b)
        out["version_kendall_tau"] = float(tau)
        out["version_kendall_p"] = float(p)
    return out


def analyse(experiment: str, models: list[str], config_path: Path) -> dict:
    config = load_metrics_config(experiment, config_path)
    records = load_run_records(config, allow_incomplete=True)
    texts = [r["response"] for r in records if r.get("response")]

    results = {}
    for model_name in models:
        print(f"[sensitivity] {experiment}: {model_name}")
        stability = cell_semantic_stability(records, model_name)
        results[model_name] = {
            "coverage": coverage(model_name, texts),
            "by_version": by_version(stability),
            "cells": stability,
        }

    reference = results[models[0]]["cells"]
    for model_name, entry in results.items():
        entry["vs_reference"] = correlations(reference, entry["cells"])

    return {"experiment": experiment, "reference_model": models[0], "models": results}


# reporting


def _rank(scores: dict) -> list[str]:
    return [version for version, _ in sorted(scores.items(), key=lambda kv: -kv[1])]


def _short(name: str) -> str:
    return name.split("/")[-1]


def report(analysis: dict) -> None:
    models = analysis["models"]
    reference = analysis["reference_model"]
    versions = sorted({v for entry in models.values() for v in entry["by_version"]})
    prefix_len = len(_common_prefix(versions))

    print(f"\n{'=' * 78}\n{analysis['experiment']}\n{'=' * 78}")

    print(f"\n{'encoder':32}{'window':>8}{'whole':>8}{'seen':>8}"
          f"{'cell rho':>10}{'tau':>7}")
    for name, entry in models.items():
        cov, corr = entry["coverage"], entry["vs_reference"]
        rho = corr.get("cell_spearman")
        tau = corr.get("version_kendall_tau")
        marker = "  (reference)" if name == reference else ""
        print(
            f"{_short(name)[:32]:32}{cov['window'] or 'hosted':>8}"
            f"{cov['responses_whole'] * 100:>7.0f}%{cov['mean_share_seen'] * 100:>7.0f}%"
            f"{'  —' if name == reference else f'{rho:>10.3f}'}"
            f"{'' if name == reference else f'{tau:>7.2f}'}{marker}"
        )
    print("  whole = responses inside the window; seen = mean share of tokens encoded")
    print("  rho = Spearman over cells, tau = Kendall over the version ranking")

    print(f"\n{'version':24}" + "".join(f"{_short(n)[:14]:>16}" for n in models))
    for version in versions:
        row = "".join(f"{models[n]['by_version'].get(version, float('nan')):>16.3f}"
                      for n in models)
        print(f"{version[prefix_len:][:24]:24}{row}")

    print("\nranking (most stable first)")
    for name, entry in models.items():
        order = " > ".join(v[prefix_len:] for v in _rank(entry["by_version"]))
        print(f"  {_short(name)[:30]:32}{order}")


def main() -> None:
    args = parse_args()
    models = args.model or list(DEFAULT_MODELS)
    config_path = DEFAULT_CONFIG_PATH

    if args.experiment:
        experiments = args.experiment
    else:
        import yaml

        with open(config_path, "r", encoding="utf-8") as f:
            experiments = sorted((yaml.safe_load(f).get("experiments") or {}))

    analyses = [analyse(name, models, config_path) for name in experiments]
    for analysis in analyses:
        report(analysis)

    out = Path(args.out) if args.out else DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        {
            **analysis,
            "models": {
                # Cell keys are tuples; json needs them flattened.
                name: {**entry, "cells": {f"{v}/{c}": s for (v, c), s in entry["cells"].items()}}
                for name, entry in analysis["models"].items()
            },
        }
        for analysis in analyses
    ]
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"default_model": DEFAULT_MODEL, "analyses": payload}, f, indent=2)
    print(f"\n[sensitivity] wrote -> {out}")


if __name__ == "__main__":
    main()

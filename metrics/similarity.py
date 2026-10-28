"""Embedding-based similarity: intra-version stability and cross-version similarity.

Both are cosines over response embeddings, produced ahead of time by
`scripts/experiment/embed_responses.py` so that this module only does arithmetic:

* intra-version stability - the mean pairwise cosine over the runs of one
  (version, case_id) cell. How much a version varies against itself.
* cross-version similarity - for one case, the cosine between the centroids
  (mean vectors) of two versions' cells, then averaged over the cases both
  versions ran. How far one version moved from the other.

Comparing centroids rather than averaging every cross-run pair keeps a noisy
version from reading as a drifted one: run-to-run noise averages out of the
centroid instead of lowering every pairwise score. The centroid of n unit
vectors still shrinks as n falls, so the two cells should hold the same number
of runs; the per-case rows carry both counts to make that checkable.

Absolute values are not interpretable on their own: encoders score unrelated
English text well above zero, so a score of 0.7 is only meaningful next to
another version's number produced by the same encoder.
"""

import hashlib
import json
import sys
from collections import defaultdict
from itertools import combinations
from math import nan
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.estimators import nanmean

DEFAULT_MODEL = "text-embedding-3-small"

EMBEDDINGS_DIR = ROOT / "storage" / "embeddings"

RunKey = tuple[str, str, int]  # (version, case_id, run_number)


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def embeddings_path(raw_path: Path, model_name: str = DEFAULT_MODEL) -> Path:
    return EMBEDDINGS_DIR / f"{Path(raw_path).stem}.{model_name}.jsonl"


def load_embeddings(path: Path, records: list[dict]) -> dict[RunKey, np.ndarray]:
    """Vectors for every record with a response, keyed by run.

    Fails rather than skipping: a response without its vector, or whose text no
    longer matches the one that was embedded, would silently shrink or corrupt
    the cells it belongs to.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"No embeddings at {path}. Produce them with "
            "'uv run python scripts/experiment/embed_responses.py <generations.jsonl>'."
        )

    stored = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            stored[(row["version"], row["case_id"], row["run_number"])] = row

    vectors, missing, stale = {}, [], []
    for record in records:
        if not record.get("response"):
            continue
        key = (record["version"], record["case_id"], record["run_number"])
        row = stored.get(key)
        if row is None:
            missing.append(key)
        elif row["text_sha256"] != text_digest(record["response"]):
            stale.append(key)
        else:
            vectors[key] = np.asarray(row["embedding"], dtype=np.float64)

    problems = [
        f"{len(found)} {label}, e.g. {found[0]}"
        for label, found in (("runs have no embedding", missing),
                             ("runs were embedded from a different response", stale))
        if found
    ]
    if problems:
        raise ValueError(
            f"Embeddings in {path} do not match these runs: " + "; ".join(problems)
            + ". Re-run scripts/experiment/embed_responses.py on the current generations."
        )
    return vectors


# the measures


def cosine(a, b) -> float:
    norm = float(np.linalg.norm(a) * np.linalg.norm(b))
    if not norm:
        return nan
    return float(np.dot(a, b) / norm)


def mean_pairwise_cosine(vectors) -> float:
    return nanmean(cosine(a, b) for a, b in combinations(vectors, 2))


def centroid_cosine(vectors_a, vectors_b) -> float:
    """Cosine between the mean vectors of two groups; NaN if either is empty."""
    if not len(vectors_a) or not len(vectors_b):
        return nan
    return cosine(np.mean(vectors_a, axis=0), np.mean(vectors_b, axis=0))


def _cell_vectors(records, vectors) -> dict[tuple[str, str], list]:
    """Vectors grouped by (version, case_id); runs without a response drop out."""
    cells = defaultdict(list)
    for record in records:
        key = (record["version"], record["case_id"], record["run_number"])
        if key in vectors:
            cells[key[:2]].append(vectors[key])
    return cells


def cell_semantic_stability(
    records: list[dict],
    vectors: dict[RunKey, np.ndarray],
) -> dict[tuple[str, str], float]:
    """Intra-version stability, keyed by (version, case_id).

    A cell left with fewer than two responses is omitted rather than scored.
    """
    return {
        key: mean_pairwise_cosine(cell)
        for key, cell in _cell_vectors(records, vectors).items()
        if len(cell) > 1
    }


def cross_version_similarity(
    records: list[dict],
    vectors: dict[RunKey, np.ndarray],
) -> tuple[list[dict], list[dict]]:
    """Centroid cosine for every unordered pair of versions.

    Returns (case rows, pair rows): one row per (pair, shared case), and one row
    per pair averaging its case rows. Pair rows are the comparison; case rows
    are the paired sample a signed-rank test between two pairs needs.
    """
    cells = _cell_vectors(records, vectors)
    labels = {
        record["version"]: {"model": record["model"], "prompt": record["prompt"]}
        for record in records
    }
    cases_of = defaultdict(set)
    for version, case_id in cells:
        cases_of[version].add(case_id)

    case_rows, pair_rows = [], []
    for version_a, version_b in combinations(sorted(cases_of), 2):
        side = {
            "version_a": version_a,
            "model_a": labels[version_a]["model"],
            "prompt_a": labels[version_a]["prompt"],
            "version_b": version_b,
            "model_b": labels[version_b]["model"],
            "prompt_b": labels[version_b]["prompt"],
        }
        rows = [
            {
                **side,
                "case_id": case_id,
                "n_a": len(cells[(version_a, case_id)]),
                "n_b": len(cells[(version_b, case_id)]),
                "cross_version_similarity": centroid_cosine(
                    cells[(version_a, case_id)], cells[(version_b, case_id)]
                ),
            }
            for case_id in sorted(cases_of[version_a] & cases_of[version_b])
        ]
        case_rows.extend(rows)
        pair_rows.append({
            **side,
            "n_cases": len(rows),
            "cross_version_similarity": nanmean(
                row["cross_version_similarity"] for row in rows
            ),
        })
    return case_rows, pair_rows

"""Intra-version stability, cross-version similarity, and the embeddings loader.

No encoder is called here: vectors are written by hand, so the arithmetic and
the cell grouping are tested on their own.
"""

import json
from math import isnan

import numpy as np
from pytest import approx, raises

from metrics.aggregate import cell_table, config_table
from metrics.similarity import (
    cell_semantic_stability,
    centroid_cosine,
    cosine,
    cross_version_similarity,
    load_embeddings,
    mean_pairwise_cosine,
    text_digest,
)

# A and B identical, C orthogonal to both.
A = [1.0, 0.0]
B = [1.0, 0.0]
C = [0.0, 1.0]
VECTORS = {"a": A, "b": B, "c": C}


def run(version="v1", case_id="c1", run_number=1, response="a") -> dict:
    return {
        "version": version, "model": f"m-{version}", "prompt": "baseline",
        "case_id": case_id, "run_number": run_number,
        "passed": True, "checks": {"a": True}, "response": response,
    }


def vectors_for(records) -> dict:
    """Each response text names its vector, as the loader would return it."""
    return {
        (r["version"], r["case_id"], r["run_number"]): np.array(VECTORS[r["response"]])
        for r in records if r.get("response")
    }


# the measures


def test_cosine_endpoints() -> None:
    assert cosine(A, B) == approx(1.0)
    assert cosine(A, C) == approx(0.0)
    assert cosine(A, [-1.0, 0.0]) == approx(-1.0)


def test_cosine_is_nan_against_a_zero_vector() -> None:
    assert isnan(cosine(A, [0.0, 0.0]))


def test_mean_pairwise_cosine_averages_every_pair() -> None:
    # Pairs (A,B)=1, (A,C)=0, (B,C)=0.
    assert mean_pairwise_cosine([A, B, C]) == approx(1 / 3)
    assert mean_pairwise_cosine([A, B]) == approx(1.0)


def test_stability_is_nan_for_a_single_response() -> None:
    # One response is no measurement of stability, not perfect stability.
    assert isnan(mean_pairwise_cosine([A]))
    assert isnan(mean_pairwise_cosine([]))


def test_centroid_cosine_compares_mean_vectors() -> None:
    # Centroid of {A, C} is (0.5, 0.5): 45 degrees from A.
    assert centroid_cosine([A, C], [A]) == approx(1 / np.sqrt(2))
    assert centroid_cosine([A, B], [A]) == approx(1.0)


def test_centroids_absorb_noise_that_pairwise_cross_scores_would_not() -> None:
    noisy = [[1.0, 0.2], [1.0, -0.2]]
    pairwise = np.mean([cosine(a, b) for a in noisy for b in noisy])
    assert pairwise < 1.0
    assert centroid_cosine(noisy, noisy) == approx(1.0)


def test_centroid_cosine_is_nan_when_a_side_is_empty() -> None:
    assert isnan(centroid_cosine([], [A]))


# intra-version stability


def test_each_cell_is_scored_over_its_own_responses() -> None:
    records = [
        run(version="v1", run_number=1, response="a"),
        run(version="v1", run_number=2, response="b"),
        run(version="v2", run_number=1, response="a"),
        run(version="v2", run_number=2, response="c"),
    ]
    stability = cell_semantic_stability(records, vectors_for(records))
    assert stability[("v1", "c1")] == approx(1.0)
    assert stability[("v2", "c1")] == approx(0.0)


def test_cells_are_kept_apart_by_case_as_well_as_version() -> None:
    records = [
        run(case_id="c1", run_number=1, response="a"),
        run(case_id="c1", run_number=2, response="a"),
        run(case_id="c2", run_number=1, response="a"),
        run(case_id="c2", run_number=2, response="c"),
    ]
    stability = cell_semantic_stability(records, vectors_for(records))
    assert stability[("v1", "c1")] == approx(1.0)
    assert stability[("v1", "c2")] == approx(0.0)


def test_empty_responses_are_dropped_not_compared() -> None:
    records = [
        run(run_number=1, response="a"),
        run(run_number=2, response="b"),
        run(run_number=3, response=None),
    ]
    assert cell_semantic_stability(records, vectors_for(records))[("v1", "c1")] == approx(1.0)


def test_cell_with_nothing_to_compare_is_omitted() -> None:
    records = [run(run_number=1, response="a"), run(run_number=2, response=None)]
    assert cell_semantic_stability(records, vectors_for(records)) == {}


# cross-version similarity


def test_pair_score_is_the_mean_over_shared_cases() -> None:
    records = [
        run(version="v1", case_id="c1", run_number=1, response="a"),
        run(version="v1", case_id="c2", run_number=1, response="a"),
        run(version="v2", case_id="c1", run_number=1, response="a"),  # same
        run(version="v2", case_id="c2", run_number=1, response="c"),  # orthogonal
    ]
    case_rows, pair_rows = cross_version_similarity(records, vectors_for(records))

    assert [r["cross_version_similarity"] for r in case_rows] == [approx(1.0), approx(0.0)]
    assert len(pair_rows) == 1
    pair = pair_rows[0]
    assert (pair["version_a"], pair["version_b"]) == ("v1", "v2")
    assert pair["model_a"] == "m-v1" and pair["model_b"] == "m-v2"
    assert pair["n_cases"] == 2
    assert pair["cross_version_similarity"] == approx(0.5)


def test_every_unordered_pair_appears_once() -> None:
    records = [run(version=v) for v in ("v3", "v1", "v2")]
    _, pair_rows = cross_version_similarity(records, vectors_for(records))
    assert [(p["version_a"], p["version_b"]) for p in pair_rows] == [
        ("v1", "v2"), ("v1", "v3"), ("v2", "v3")
    ]


def test_cases_only_one_version_ran_are_left_out() -> None:
    records = [
        run(version="v1", case_id="c1"),
        run(version="v1", case_id="c2"),
        run(version="v2", case_id="c1"),
    ]
    case_rows, pair_rows = cross_version_similarity(records, vectors_for(records))
    assert [r["case_id"] for r in case_rows] == ["c1"]
    assert pair_rows[0]["n_cases"] == 1


def test_case_rows_carry_the_run_counts_of_both_cells() -> None:
    # Centroids shrink with n, so an unequal pair has to be visible.
    records = [
        run(version="v1", run_number=1),
        run(version="v1", run_number=2),
        run(version="v2", run_number=1),
        run(version="v2", run_number=2, response=None),
    ]
    case_rows, _ = cross_version_similarity(records, vectors_for(records))
    assert (case_rows[0]["n_a"], case_rows[0]["n_b"]) == (2, 1)


# loader


def write_embeddings(path, records, **override) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            row = {
                "version": r["version"], "case_id": r["case_id"],
                "run_number": r["run_number"], "model": r["model"],
                "embedding_model": "fake",
                "text_sha256": text_digest(r["response"]),
                "embedding": VECTORS[r["response"]],
            }
            row.update(override)
            f.write(json.dumps(row) + "\n")


def test_loader_keys_vectors_by_run(tmp_path) -> None:
    records = [run(run_number=1, response="a"), run(run_number=2, response="c")]
    path = tmp_path / "e.jsonl"
    write_embeddings(path, records)
    vectors = load_embeddings(path, records)
    assert list(vectors[("v1", "c1", 2)]) == C


def test_loader_skips_runs_without_a_response(tmp_path) -> None:
    path = tmp_path / "e.jsonl"
    write_embeddings(path, [run(run_number=1)])
    vectors = load_embeddings(path, [run(run_number=1), run(run_number=2, response=None)])
    assert list(vectors) == [("v1", "c1", 1)]


def test_loader_fails_on_a_missing_file(tmp_path) -> None:
    with raises(FileNotFoundError, match="embed_responses.py"):
        load_embeddings(tmp_path / "absent.jsonl", [run()])


def test_loader_fails_on_a_run_with_no_vector(tmp_path) -> None:
    path = tmp_path / "e.jsonl"
    write_embeddings(path, [run(run_number=1)])
    with raises(ValueError, match="1 runs have no embedding"):
        load_embeddings(path, [run(run_number=1), run(run_number=2)])


def test_loader_fails_when_the_response_changed_since_embedding(tmp_path) -> None:
    # A regenerated cell must not be scored with its predecessor's vectors.
    path = tmp_path / "e.jsonl"
    write_embeddings(path, [run(response="a")], text_sha256=text_digest("old text"))
    with raises(ValueError, match="different response"):
        load_embeddings(path, [run(response="a")])


# wiring into the aggregates


def test_cell_and_config_carry_the_score() -> None:
    records = [
        run(version=v, run_number=i, response=r)
        for v, responses in (("v1", ["a", "b"]), ("v2", ["a", "c"]))
        for i, r in enumerate(responses, 1)
    ]
    stability = cell_semantic_stability(records, vectors_for(records))
    cells = cell_table(records, None, stability)
    configs = {c["version"]: c for c in config_table(records, cells)}

    assert {c["version"]: c["response_semantic_stability"] for c in cells} == {
        "v1": approx(1.0), "v2": approx(0.0)
    }
    # v1 repeats itself, v2 does not: the drift shows at config level.
    assert configs["v1"]["response_semantic_stability"] == approx(1.0)
    assert configs["v2"]["response_semantic_stability"] == approx(0.0)
    assert configs["v1"]["response_semantic_stability_cells"] == 1


def test_cells_are_nan_when_embeddings_were_skipped() -> None:
    cells = cell_table([run(), run(run_number=2)], None)
    assert isnan(cells[0]["response_semantic_stability"])


def test_config_reports_an_empty_denominator_rather_than_a_score() -> None:
    # Skipping embeddings must not read as "every version is perfectly stable".
    records = [run(run_number=i) for i in (1, 2)]
    config = config_table(records, cell_table(records, None))[0]
    assert isnan(config["response_semantic_stability"])
    assert config["response_semantic_stability_cells"] == 0

"""Intra-cell semantic stability.

The embedding model is never loaded here: `embed` is monkeypatched to a fixed
lookup so the arithmetic and the cell slicing are tested on their own.
"""

import sys
from math import isnan

from pytest import approx, raises

from metrics import similarity
from metrics.aggregate import cell_table, config_table
from metrics.similarity import cell_semantic_stability, cosine, mean_pairwise_cosine

# Three unit vectors: A and B identical, C orthogonal to both.
A = [1.0, 0.0]
B = [1.0, 0.0]
C = [0.0, 1.0]
VECTORS = {"a": A, "b": B, "c": C}


def fake_embed(monkeypatch) -> None:
    monkeypatch.setattr(
        similarity, "embed", lambda texts, model_name=None: [VECTORS[t] for t in texts]
    )


def run(version="v1", case_id="c1", run_number=1, response="a") -> dict:
    return {
        "version": version, "model": "m", "prompt": "baseline",
        "case_id": case_id, "run_number": run_number,
        "passed": True, "checks": {"a": True}, "response": response,
    }


# --- the measure itself ----------------------------------------------------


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


# --- cell slicing ----------------------------------------------------------


def test_each_cell_is_scored_over_its_own_responses(monkeypatch) -> None:
    fake_embed(monkeypatch)
    records = [
        run(version="v1", run_number=1, response="a"),
        run(version="v1", run_number=2, response="b"),
        run(version="v2", run_number=1, response="a"),
        run(version="v2", run_number=2, response="c"),
    ]
    stability = cell_semantic_stability(records)
    assert stability[("v1", "c1")] == approx(1.0)
    assert stability[("v2", "c1")] == approx(0.0)


def test_cells_are_kept_apart_by_case_as_well_as_version(monkeypatch) -> None:
    fake_embed(monkeypatch)
    records = [
        run(case_id="c1", run_number=1, response="a"),
        run(case_id="c1", run_number=2, response="a"),
        run(case_id="c2", run_number=1, response="a"),
        run(case_id="c2", run_number=2, response="c"),
    ]
    stability = cell_semantic_stability(records)
    assert stability[("v1", "c1")] == approx(1.0)
    assert stability[("v1", "c2")] == approx(0.0)


def test_empty_responses_are_dropped_not_compared(monkeypatch) -> None:
    fake_embed(monkeypatch)
    records = [
        run(run_number=1, response="a"),
        run(run_number=2, response="b"),
        run(run_number=3, response=None),
    ]
    # The errored run contributes no text; the other two are still comparable.
    assert cell_semantic_stability(records)[("v1", "c1")] == approx(1.0)


def test_cell_with_nothing_to_compare_is_omitted(monkeypatch) -> None:
    fake_embed(monkeypatch)
    records = [run(run_number=1, response="a"), run(run_number=2, response=None)]
    assert cell_semantic_stability(records) == {}


def test_no_model_is_loaded_when_no_cell_is_comparable(monkeypatch) -> None:
    def explode(texts, model_name=None):
        raise AssertionError("embedded despite having nothing to compare")

    monkeypatch.setattr(similarity, "embed", explode)
    assert cell_semantic_stability([run()]) == {}


# --- the truncation guard --------------------------------------------------


class FakeTokenizer:
    """One token per character, so token counts are readable in the test."""

    def encode(self, text, add_special_tokens=True):
        return list(text)


class FakeModel:
    def __init__(self, window):
        self.max_seq_length = window
        self.tokenizer = FakeTokenizer()


def test_truncation_is_reported_with_its_denominator(capsys) -> None:
    # Silent truncation is the failure mode this guard exists for: the score
    # would describe response openings and say nothing about it.
    similarity._warn_if_truncated(FakeModel(4), "fake-encoder", ["ab", "abcdefg", "xy"])
    out = capsys.readouterr().out
    assert "1/3 responses exceed the 4-token window of fake-encoder" in out
    assert "longest 7" in out


def test_nothing_is_reported_when_every_response_fits(capsys) -> None:
    similarity._warn_if_truncated(FakeModel(100), "fake-encoder", ["ab", "cde"])
    assert capsys.readouterr().out == ""


# --- backend routing and cache ---------------------------------------------


def test_local_prefix_selects_the_sentence_transformers_backend() -> None:
    assert similarity.is_local("local:BAAI/bge-m3")
    assert not similarity.is_local("text-embedding-3-small")


def test_missing_local_stack_names_the_group_that_installs_it(monkeypatch) -> None:
    # The local encoders are a ~2 GB opt-in group, so the common case is asking
    # for one without having it. Say how to get it, and what to use instead.
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    monkeypatch.setattr(similarity, "_models", {})
    with raises(ImportError, match="uv sync --group local-embeddings"):
        similarity._load_model("local:BAAI/bge-m3")


def stub_backend(monkeypatch, tmp_path, calls: list):
    """Route every embed through a recorder, against a throwaway cache dir."""
    monkeypatch.setattr(similarity, "CACHE_DIR", tmp_path / "embeddings")

    def backend(texts, model_name):
        calls.append(list(texts))
        # A distinct unit vector per text, stable across calls.
        return [[float(len(t)), 1.0] for t in texts]

    monkeypatch.setattr(similarity, "_embed_hosted", backend)
    return backend


def test_second_call_is_served_from_disk(monkeypatch, tmp_path) -> None:
    calls = []
    stub_backend(monkeypatch, tmp_path, calls)
    first = similarity.embed(["alpha", "beta"])
    second = similarity.embed(["alpha", "beta"])

    assert len(calls) == 1  # the second call hit the cache
    assert [list(v) for v in first] == [list(v) for v in second]


def test_only_the_new_responses_are_embedded(monkeypatch, tmp_path) -> None:
    calls = []
    stub_backend(monkeypatch, tmp_path, calls)
    similarity.embed(["alpha"])
    similarity.embed(["alpha", "gamma"])
    assert calls == [["alpha"], ["gamma"]]


def test_repeated_responses_are_embedded_once(monkeypatch, tmp_path) -> None:
    # A stable version repeats itself verbatim; that is the case the metric is
    # most interested in and the one it should pay least for.
    calls = []
    stub_backend(monkeypatch, tmp_path, calls)
    vectors = similarity.embed(["same", "same", "same"])
    assert calls == [["same"]]
    assert len(vectors) == 3


def test_vectors_stay_aligned_with_their_texts(monkeypatch, tmp_path) -> None:
    calls = []
    stub_backend(monkeypatch, tmp_path, calls)
    similarity.embed(["four"])  # seed the cache with a hit in the middle
    vectors = similarity.embed(["seventy", "four", "twelve!!!!!!"])
    assert [v[0] for v in vectors] == [7.0, 4.0, 12.0]


def test_the_cache_is_keyed_by_model(monkeypatch, tmp_path) -> None:
    # Scores from two encoders are not comparable, so their vectors must never
    # be served for one another.
    calls = []
    stub_backend(monkeypatch, tmp_path, calls)
    monkeypatch.setattr(similarity, "_embed_local", lambda texts, name: [[9.0, 1.0]])
    similarity.embed(["alpha"], "text-embedding-3-small")
    similarity.embed(["alpha"], "local:BAAI/bge-m3")
    assert calls == [["alpha"]]  # the local call went to the other backend


# --- wiring into the aggregates --------------------------------------------


def test_cell_and_config_carry_the_score(monkeypatch) -> None:
    fake_embed(monkeypatch)
    records = [
        run(version=v, run_number=i, response=r)
        for v, responses in (("v1", ["a", "b"]), ("v2", ["a", "c"]))
        for i, r in enumerate(responses, 1)
    ]
    stability = cell_semantic_stability(records)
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

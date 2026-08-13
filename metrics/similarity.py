"""Embedding-based similarity: intra-cell semantic stability.

The mean pairwise cosine similarity of sentence-embedding vectors
over the responses one (version, case_id) cell produced.

Absolute values are not interpretable on their own: encoders score unrelated
English text well above zero, so a stability of 0.7 is only meaningful next to
another version's number produced by the same encoder.

Two backends, chosen by the model name:

* hosted (default): any litellm embedding model, e.g. `text-embedding-3-small`.
  Its 8k window covers every response whole, and it costs cents per sweep.
* local: `local:` followed by a sentence-transformers id, e.g.
  `local:BAAI/bge-m3`. No API dependency, but full-window models are hours per
  sweep on CPU. Kept for the open-weights cross-check that defends the hosted
  numbers rather than for routine use.

Vectors are cached on disk by (model, response hash), so re-running the metrics
phase after a metric definition changes costs nothing and reproduces exactly.
"""

import hashlib
import json
import sys
from collections import defaultdict
from math import nan, sqrt
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.estimators import nanmean

DEFAULT_MODEL = "text-embedding-3-small"

# Marks a sentence-transformers id: `local:BAAI/bge-m3`
LOCAL_PREFIX = "local:"

CACHE_DIR = ROOT / "storage" / "embeddings"

# Inputs per hosted request
_BATCH = 128


def is_local(model_name: str) -> bool:
    return model_name.startswith(LOCAL_PREFIX)


# disk cache


def _digest(model_name: str, text: str) -> str:
    return hashlib.sha256(f"{model_name}\0{text}".encode("utf-8")).hexdigest()


class _Cache:
    """Vectors for one model: a float32 matrix plus a hash -> row index."""

    def __init__(self, model_name: str):
        slug = model_name.replace("/", "__").replace(":", "__")
        self.dir = CACHE_DIR / slug
        self.index_path = self.dir / "index.json"
        self.vectors_path = self.dir / "vectors.npy"
        self.index: dict[str, int] = {}
        self.vectors: np.ndarray | None = None
        if self.index_path.exists() and self.vectors_path.exists():
            with open(self.index_path, "r", encoding="utf-8") as f:
                self.index = json.load(f)
            self.vectors = np.load(self.vectors_path)

    def get(self, digest: str):
        row = self.index.get(digest)
        return None if row is None else self.vectors[row]

    def add(self, digests: list[str], vectors) -> None:
        if not digests:
            return
        fresh = np.asarray(vectors, dtype=np.float32)
        start = 0 if self.vectors is None else len(self.vectors)
        self.vectors = fresh if self.vectors is None else np.vstack([self.vectors, fresh])
        for offset, digest in enumerate(digests):
            self.index[digest] = start + offset

    def save(self) -> None:
        if self.vectors is None:
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        np.save(self.vectors_path, self.vectors)
        with open(self.index_path, "w", encoding="utf-8") as f:
            json.dump(self.index, f)


# backends


_models: dict = {}


def _load_model(model_name: str):
    """Load a sentence-transformers model once per process; the load dominates."""
    name = model_name.removeprefix(LOCAL_PREFIX)
    if name not in _models:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as error:
            raise ImportError(
                f"'{model_name}' needs the local encoder stack, which is not "
                "installed by default (~2 GB). Install it with "
                "'uv sync --group local-embeddings', or drop the 'local:' "
                f"prefix to use a hosted encoder such as {DEFAULT_MODEL}."
            ) from error

        _models[name] = SentenceTransformer(name)
    return _models[name]


def _warn_if_truncated(model, name: str, texts: list[str]) -> None:
    """Local encoders silently truncate past their context window.

    A truncated comparison scores the opening of a response rather than the
    response, and how much it drops depends on how verbose the version is. 
    Hosted encoders reject over-long input instead of truncating it,
    so they need no equivalent guard.
    """
    limit = model.max_seq_length
    lengths = [
        len(model.tokenizer.encode(text, add_special_tokens=False)) for text in texts
    ]
    over = [n for n in lengths if n > limit]
    if over:
        print(
            f"[similarity][warn] {len(over)}/{len(texts)} responses exceed the "
            f"{limit}-token window of {name} (longest {max(over)}); "
            "similarity is computed on the truncated text"
        )


def _embed_local(texts: list[str], model_name: str) -> list:
    model = _load_model(model_name)
    _warn_if_truncated(model, model_name, texts)
    return list(model.encode(texts))


def _embed_hosted(texts: list[str], model_name: str) -> list:
    import litellm

    vectors = []
    for start in range(0, len(texts), _BATCH):
        batch = texts[start:start + _BATCH]
        response = litellm.embedding(
            model=model_name,
            # Providers reject an empty string; a caller that reaches here with
            # one has already lost the response it meant to measure.
            input=[text or " " for text in batch],
            num_retries=3,
        )
        # Providers may return the batch out of order, so index rather than zip.
        ordered = sorted(response.data, key=lambda item: item["index"])
        vectors.extend(item["embedding"] for item in ordered)
    return vectors


def embed(texts: list[str], model_name: str = DEFAULT_MODEL) -> list:
    """Embed every text, serving what the cache already holds.

    Identical responses are embedded once: repeated runs of a stable version
    produce them often, and they are exactly the runs the metric cares about.
    """
    cache = _Cache(model_name)
    digests = [_digest(model_name, text) for text in texts]

    missing: dict[str, str] = {}
    for digest, text in zip(digests, texts):
        if cache.get(digest) is None:
            missing.setdefault(digest, text)

    if missing:
        pending = list(missing)
        backend = _embed_local if is_local(model_name) else _embed_hosted
        print(
            f"[similarity] embedding {len(pending)} new response(s) with "
            f"{model_name} ({len(texts) - len(pending)} cached)"
        )
        cache.add(pending, backend([missing[d] for d in pending], model_name))
        cache.save()

    return [cache.get(digest) for digest in digests]


# the measure


def cosine(a, b) -> float:
    norm = sqrt(sum(x * x for x in a)) * sqrt(sum(y * y for y in b))
    if not norm:
        return nan
    return float(sum(x * y for x, y in zip(a, b)) / norm)


def mean_pairwise_cosine(vectors) -> float:
    """Mean cosine over all unordered pairs; NaN below two vectors.

    One response is no measurement of stability, not perfect stability.
    """
    if len(vectors) < 2:
        return nan
    return nanmean(
        cosine(vectors[i], vectors[j])
        for i in range(len(vectors))
        for j in range(i + 1, len(vectors))
    )


def cell_semantic_stability(
    records: list[dict],
    model_name: str = DEFAULT_MODEL,
) -> dict[tuple[str, str], float]:
    """Intra-cell response stability, keyed by (version, case_id).

    Empty responses are dropped rather than compared, and a cell left with fewer
    than two is omitted from the result instead of scored.
    """
    grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
    for record in records:
        if record.get("response"):
            grouped[(record["version"], record["case_id"])].append(record["response"])

    comparable = {key: texts for key, texts in grouped.items() if len(texts) > 1}
    if not comparable:
        return {}

    # One embed call for the whole experiment, then sliced back into its cells.
    keys = sorted(comparable)
    vectors = embed([text for key in keys for text in comparable[key]], model_name)

    stability, start = {}, 0
    for key in keys:
        end = start + len(comparable[key])
        stability[key] = mean_pairwise_cosine(vectors[start:end])
        start = end
    return stability


def enrich_with_similarity(
    results: list[dict],
    test_cases_by_id: dict,
    model_name: str = DEFAULT_MODEL,
) -> list[dict]:
    """Returns copies of results with 'similarity_score' added where reference is available."""
    eligible = [
        (i, result["response"], test_cases_by_id[result["case_id"]]["reference_response"])
        for i, result in enumerate(results)
        if result.get("response")
        and result["case_id"] in test_cases_by_id
        and test_cases_by_id[result["case_id"]].get("reference_response")
    ]
    enriched = [dict(r) for r in results]
    if not eligible:
        return enriched

    indices, responses, refs = zip(*eligible)
    n = len(eligible)
    embeddings = embed(list(responses) + list(refs), model_name)

    for j, idx in enumerate(indices):
        enriched[idx]["similarity_score"] = cosine(embeddings[j], embeddings[n + j])
    return enriched


def mean_similarity(results: list[dict]) -> float | None:
    scores = [r["similarity_score"] for r in results if "similarity_score" in r]
    return sum(scores) / len(scores) if scores else None

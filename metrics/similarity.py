MODEL_NAME = "all-MiniLM-L6-v2"


def enrich_with_similarity(
    results: list[dict],
    test_cases_by_id: dict,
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

    from sentence_transformers import SentenceTransformer
    from sentence_transformers.util import cos_sim

    model = SentenceTransformer(MODEL_NAME)
    indices, responses, refs = zip(*eligible)
    n = len(eligible)
    embeddings = model.encode(list(responses) + list(refs))

    for j, idx in enumerate(indices):
        enriched[idx]["similarity_score"] = float(
            cos_sim(embeddings[j], embeddings[n + j])
        )
    return enriched

def mean_similarity(results: list[dict]) -> float | None:
    scores = [r["similarity_score"] for r in results if "similarity_score" in r]
    return sum(scores) / len(scores) if scores else None

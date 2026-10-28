"""Embed every response of a generations file with a hosted OpenAI encoder.
Writes one line per run with a response:

    {"version", "case_id", "run_number", "model", "embedding_model",
     "text_sha256", "embedding"}

`text_sha256` is the hash of the response as embedded; the metrics phase checks
it against the generations it reads and fails on any mismatch.

Re-running against an existing output keeps every vector whose response is
unchanged and embeds only the rest. Hosted encoders are not bit-for-bit
deterministic, so this is what keeps a re-run from moving the numbers.

    uv run python scripts/experiment/embed_responses.py storage/consolidated/model_prisma.jsonl
    uv run python scripts/experiment/embed_responses.py storage/consolidated/model_prisma.jsonl \\
        --model text-embedding-3-large
"""

import argparse
import json
import sys
from pathlib import Path

import tiktoken
from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.similarity import DEFAULT_MODEL, embeddings_path, text_digest

# OpenAI limits for the text-embedding-3 family
MAX_INPUT_TOKENS = 8191
MAX_REQUEST_TOKENS = 300_000
MAX_REQUEST_INPUTS = 2048


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("generations", type=Path, help="Generations JSONL (e.g. storage/consolidated/<experiment>.jsonl)")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"OpenAI embedding model (default: {DEFAULT_MODEL})")
    parser.add_argument("--out", type=Path, default=None, help="Output JSONL (default: storage/embeddings/<stem>.<model>.jsonl)")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def check_lengths(texts: dict[str, str], encoding) -> dict[str, int]:
    """Token count per text; exits listing every text over the input limit.

    Truncating instead would cut more from verbose versions, so the error would
    covary with the variable under test.
    """
    tokens = {digest: len(encoding.encode(text)) for digest, text in texts.items()}
    over = {digest: n for digest, n in tokens.items() if n > MAX_INPUT_TOKENS}
    if over:
        sys.exit(
            f"[embed] {len(over)} response(s) exceed the {MAX_INPUT_TOKENS}-token "
            f"input limit (longest {max(over.values())}); nothing embedded.\n"
            + "\n".join(f"  {digest[:12]}  {n} tokens" for digest, n in over.items())
        )
    return tokens


def batches(digests: list[str], tokens: dict[str, int]):
    """Split into requests under both the per-request token and input caps."""
    batch, batch_tokens = [], 0
    for digest in digests:
        if batch and (batch_tokens + tokens[digest] > MAX_REQUEST_TOKENS
                      or len(batch) == MAX_REQUEST_INPUTS):
            yield batch
            batch, batch_tokens = [], 0
        batch.append(digest)
        batch_tokens += tokens[digest]
    if batch:
        yield batch


def main() -> None:
    args = parse_args()
    out = args.out or embeddings_path(args.generations, args.model)

    runs = [row for row in read_jsonl(args.generations) if row.get("response")]
    texts = {text_digest(row["response"]): row["response"] for row in runs}

    # Vectors already on disk for this encoder, by response hash
    known = {}
    if out.exists():
        for row in read_jsonl(out):
            if row["embedding_model"] == args.model:
                known[row["text_sha256"]] = row["embedding"]

    # Identical responses are embedded once
    pending = {digest: text for digest, text in texts.items() if digest not in known}
    print(
        f"[embed] {len(runs)} run(s) with a response, {len(texts)} distinct; "
        f"{len(texts) - len(pending)} already embedded, {len(pending)} to embed "
        f"with {args.model}"
    )

    if pending:
        tokens = check_lengths(pending, tiktoken.encoding_for_model(args.model))
        print(f"[embed] {sum(tokens.values())} input tokens")
        load_dotenv()
        client = OpenAI()
        for batch in batches(list(pending), tokens):
            response = client.embeddings.create(model=args.model, input=[pending[d] for d in batch])
            # Index rather than zip: the API does not promise to keep order.
            for item in response.data:
                known[batch[item.index]] = item.embedding
            print(f"[embed] {len(known)}/{len(texts)}")

    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in runs:
            digest = text_digest(row["response"])
            f.write(json.dumps({
                "version": row["version"],
                "case_id": row["case_id"],
                "run_number": row["run_number"],
                "model": row["model"],
                "embedding_model": args.model,
                "text_sha256": digest,
                "embedding": known[digest],
            }) + "\n")
    print(f"[embed] wrote {len(runs)} row(s) -> {out}")


if __name__ == "__main__":
    main()

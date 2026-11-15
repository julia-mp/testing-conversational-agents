"""Cross-check of generated numbers against the deep-dive docs.

The docs are never edited to match, nor the generator tuned to match the docs: a divergence is
printed and collected so it can be reported to the user (results-chapter artifact rule).
"""

from __future__ import annotations

DIVERGENCES: list[str] = []


def report(tag, got, doc):
    ok = got == doc
    if not ok and isinstance(got, dict) and isinstance(doc, dict):
        diff = {k: (got.get(k), doc[k]) for k in doc if got.get(k) != doc[k]}
        line = f"{tag}: generated vs doc {diff}"
    else:
        line = f"{tag}: generated {got}, doc {doc}"
    print(("  [ok] " if ok else "  [DIVERGES] ") + line)
    if not ok:
        DIVERGENCES.append(line)

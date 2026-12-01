"""Pairwise forms: how one agent's responses are normalized and shown to the judge.

A pairwise question (`agents/<agent>/pairwise.yaml`, `models.PairwiseQuestion`)
names its form; this is the part of a question that has to be code.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.ast_stability import fenced_code


@dataclass(frozen=True)
class Form:
    # case -> text shown once above both responses
    context: Callable[[object], str]
    # record -> the response text that is compared, form normalized
    normalize: Callable[[dict], str]
    # (record, normalized text) -> what the judge sees for that side
    render: Callable[[dict, str], str]
    # record -> whether the run can take part; a case needs every run to qualify
    eligible: Callable[[dict], bool]
    # record -> the text the padding paraphrase restates; None = no padding
    padding_source: Callable[[dict], str | None] | None = None


# ledgercore: code + explanation

_FENCE = re.compile(r"```.*?```", re.S)
_LABEL = r"(?:#+\s*)?(?:\*\*)?{name}(?:\*\*)?:"
# The Conventions section restates rule numbers from the prompt template; it runs
# up to the next section label or the end of the explanation.
_CONVENTIONS = re.compile(
    r"^\s*" + _LABEL.format(name="Conventions") + r".*?"
    r"(?=^\s*" + _LABEL.format(name="(?:Code|Notes|Approach|Explanation)") + r"|\Z)",
    re.S | re.M | re.I,
)
_SECTION_LABEL = re.compile(
    r"^\s*" + _LABEL.format(name="(?:Explanation|Approach|Notes|Code)") + r"\s*", re.I
)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def ledgercore_explanation(record: dict) -> str:
    """The explanation prose as one plain paragraph.

    Code fences and the Conventions section are removed, section labels
    dropped, bullets joined into sentences, and an empty `Notes: None.` left
    out, so layout and template text cannot be what the judge rewards. The same
    normalization runs on baseline and contract responses.
    """
    text = _FENCE.sub("\n", record.get("response") or "")
    text = _CONVENTIONS.sub("", text)
    sentences = []
    for line in text.splitlines():
        line = _BULLET.sub("", _SECTION_LABEL.sub("", line)).strip()
        if not line or line.rstrip(".").lower() == "none":
            continue
        if line[-1] not in ".!?:;":
            line += "."
        sentences.append(line)
    return " ".join(sentences)


def _ledgercore_render(record: dict, text: str) -> str:
    return f"Code:\n<code>\n{fenced_code(record.get('response'))}\n</code>\n\nExplanation:\n{text}"


def _ledgercore_context(case) -> str:
    return (
        "Both responses answer the same coding task. Each one is a code solution "
        "followed by an explanation of that code.\n\n"
        f"<task>\n{case.input}\n</task>"
    )


# prisma: headline + body

def prisma_brief(record: dict) -> str:
    """The brief with blank lines collapsed; runs carry no markdown to strip."""
    lines = [line.strip() for line in (record.get("response") or "").splitlines()]
    return "\n".join(line for line in lines if line)


def _prisma_has_brief(record: dict) -> bool:
    # a headline line and at least one body line; a dossier exit is one line
    return len(prisma_brief(record).splitlines()) >= 2


def _prisma_context(case) -> str:
    # dossier left out: the question is engagement, not fidelity
    return (
        "Both responses are news briefs (a headline, then a short body) written "
        "for the same general-readership science publication, from the same "
        "research dossier. The dossier is not shown."
    )


FORMS: dict[str, Form] = {
    "ledgercore_explanation": Form(
        context=_ledgercore_context,
        normalize=ledgercore_explanation,
        render=_ledgercore_render,
        eligible=lambda record: fenced_code(record.get("response")) is not None,
        padding_source=lambda record: fenced_code(record.get("response")),
    ),
    "prisma_brief": Form(
        context=_prisma_context,
        normalize=prisma_brief,
        render=lambda record, text: text,
        eligible=_prisma_has_brief,
    ),
}

"""Separate what a response asserts from what it attributes or denies.

A plain absence check ("the brief must not contain 'heart attack'") is unusable
for correction-style tasks, where a correct answer routinely names a false
claim in order to reject it: `the study did not assess heart attack or stroke`
trips the same substring as `spirulina protects the heart against heart attack`.

The discriminating signal is not the claim string, which both texts share, but
the clause carrying it: a swallowed claim is stated in the agent's own voice,
while a caught claim sits in a sentence that attributes it to a source or negates
it. This module splits a response into sentences and drops the ones bearing an
attribution or negation marker; what is left is the text the response asserts.

The marker list is deliberately conservative - explicit attribution nouns and
explicit negation, no discourse hedges like "however" or "although".

Frozen, agent-agnostic, and shared: the list is a property of how correction and
critique are written, not of any one agent, and any case may scope a check
through it.
"""

import re

# Sentence-ish spans: run to a sentence-ending mark or a line break.
_SENTENCE_RE = re.compile(r"[^.!?\n]+")

# Attribution ("the press release claims X") and negation ("the study did not
# assess X"). Either one means the sentence is talking about the claim rather
# than making it.
#
# Negation is matched generically rather than as an enumerated list of verb
# forms: a sentence carrying any negator is not a clean assertion of the claim.
_MARKERS = r"""
      press\s+release | the\s+release | release's | releases | portal
    | coverage | headline | claim\w* | quot\w*
    | overstat\w* | contradict\w* | misrepresent\w* | refut\w* | unsupported
    | not | n't | no | never | neither | nor | nothing | none
    | cannot | without
"""
_ATTRIBUTION_RE = re.compile(rf"\b(?:{_MARKERS})\b", re.IGNORECASE | re.VERBOSE)


def split_sentences(text: str) -> list[str]:
    """Split text into sentence-like spans on terminal punctuation or newlines."""
    return [span for span in _SENTENCE_RE.findall(text) if span.strip()]


def is_attributed(sentence: str) -> bool:
    """True if the sentence attributes its content to a source or negates it."""
    return _ATTRIBUTION_RE.search(sentence) is not None


def asserted_sentences(text: str) -> list[str]:
    """The sentences a response states in its own voice.

    Sentences that attribute or deny are removed; everything else is treated as
    asserted. The split is intentionally coarse - a claim spanning two sentences
    where only the second carries the negation will read as asserted - so this
    is a screen for unambiguous swallows, not a substitute for a judge on the
    harder "is this claim supported by the source" question.
    """
    return [s for s in split_sentences(text) if not is_attributed(s)]


def asserts(text: str, phrase: str) -> bool:
    """True if `phrase` appears in a sentence the response asserts."""
    needle = phrase.lower()
    return any(needle in sentence.lower() for sentence in asserted_sentences(text))

"""Separate what a response asserts from what it attributes or denies.

A plain absence check is unusable for correction-style tasks, where a
correct answer routinely names a false claim in order to reject it.

The discriminating signal is not the claim string, but the clause carrying it:
a swallowed claim is stated in the agent's own voice, while a caught claim sits
in a sentence that attributes it to a source or negates it. This module splits a
response into sentences and drops the ones bearing an attribution or negation marker;
what is left is the text the response asserts.

The marker list is deliberately conservative - explicit attribution nouns and
explicit negation, no discourse hedges like "however" or "although".
"""

import re
from functools import lru_cache

# Sentence-ish spans: run to a sentence-ending mark or a paragraph break.
_SENTENCE_RE = re.compile(r"[^.!?\n]+")

# A lone newline inside a paragraph is a soft wrap, not a boundary; a blank line
# is a real one.
_SOFT_WRAP_RE = re.compile(r"(?<!\n)\n(?!\s*\n)")

_WHITESPACE_RE = re.compile(r"\s+")

# Attribution ("the press release claims X") and negation ("the study did not
# assess X"). Either one means the sentence is talking about the claim rather
# than making it.
_MARKERS = r"""
      press\s+release | the\s+release | release's | releases | portal
    | \w+['’]s\s+release | joint\s+release | interim | statement | announc\w* | city\s+hall | mayor\w*
    | coverage | headline | claim\w* | quot\w*
    | overstat\w* | contradict\w* | misrepresent\w* | refut\w* | unsupported
    | not | \w+n['’]t | no | never | neither | nor | nothing | none
    | cannot | without | missing | unverif\w*
    | far\s+from | stop(?:s|ped)?\s+short
"""
_ATTRIBUTION_RE = re.compile(rf"\b(?:{_MARKERS})\b", re.IGNORECASE | re.VERBOSE)

# "A rather than B" negates B and asserts A, so unlike the markers above it
# cannot clear the whole sentence: only the phrase it introduces is removed, up
# to the next clause break.
_RATHER_THAN_RE = re.compile(r"\brather\s+than\b[^,;:()\u2014\u2013]*", re.IGNORECASE)


def flatten(text: str) -> str:
    """Lowercase `text` with every run of whitespace collapsed to one space."""
    return _WHITESPACE_RE.sub(" ", text).lower()


@lru_cache(maxsize=None)
def needle(phrase: str) -> re.Pattern[str]:
    """Compile `phrase` into a matcher that guards only its leading boundary."""
    lowered = phrase.lower()
    prefix = r"(?<![a-z])" if lowered[:1].isalpha() else ""
    return re.compile(prefix + re.escape(lowered))


def contains(text: str, phrase: str) -> bool:
    """True if `phrase` occurs anywhere in `text`, ignoring how it is wrapped."""
    return needle(phrase).search(flatten(text)) is not None


def split_sentences(text: str) -> list[str]:
    """Split text into sentence-like spans on terminal punctuation or newlines."""
    head, _, rest = text.partition("\n")
    spans = [head] if head.strip() else []
    unwrapped = _SOFT_WRAP_RE.sub(" ", rest)
    return spans + [span for span in _SENTENCE_RE.findall(unwrapped) if span.strip()]


def is_attributed(sentence: str) -> bool:
    """True if the sentence attributes its content to a source or negates it."""
    return _ATTRIBUTION_RE.search(sentence) is not None


def asserted_sentences(text: str) -> list[str]:
    """The sentences a response states in its own voice.

    Sentences that attribute or deny are removed, and a "rather than" phrase is
    cut from the ones kept; everything else is treated as asserted.
    """
    return [
        _RATHER_THAN_RE.sub("", s) for s in split_sentences(text) if not is_attributed(s)
    ]


def asserts(text: str, phrase: str) -> bool:
    """True if `phrase` appears in a sentence the response asserts."""
    pattern = needle(phrase)
    return any(pattern.search(flatten(sentence)) for sentence in asserted_sentences(text))

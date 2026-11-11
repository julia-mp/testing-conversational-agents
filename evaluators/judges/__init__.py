import os

from .checkeval import CheckEvalJudge
from .mcq import MCQJudge

# Frozen across every version and model under test, so the judge cannot covary
# with what it measures. Gemini because no model under test shares its family
JUDGE_MODEL = "gemini/gemini-3.8-flash"

# Sized for a full rubric with a brief reason per criterion
JUDGE_MAX_TOKENS = 8000

# Thinking level, frozen like the model: None leaves the provider default.
JUDGE_REASONING_EFFORT = os.environ.get("JUDGE_REASONING_EFFORT") or "low"
if JUDGE_REASONING_EFFORT == "default":
    JUDGE_REASONING_EFFORT = None
if JUDGE_REASONING_EFFORT not in (None, "minimal", "low", "medium", "high"):
    raise ValueError(f"JUDGE_REASONING_EFFORT={JUDGE_REASONING_EFFORT!r} is not a thinking level")

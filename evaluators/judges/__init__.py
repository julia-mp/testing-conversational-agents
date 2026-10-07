from .checkeval import CheckEvalJudge
from .mcq import MCQJudge

# Frozen across every version and model under test, so the judge cannot covary
# with what it measures. Gemini because no model under test shares its family
JUDGE_MODEL = "gemini/gemini-3.8-flash"

# Sized for a full rubric with a brief reason per criterion
JUDGE_MAX_TOKENS = 8000

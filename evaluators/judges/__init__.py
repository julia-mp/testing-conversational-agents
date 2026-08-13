from .base import JudgeCaller, JudgeClient, JudgeCall, LLMJudgeBase, read_prompt
from .checkeval import CheckEvalJudge
from .comparison import ComparisonDimension, ComparisonJudge, STRATEGIES
from .mcq import MCQJudge

# Frozen across every version and model under test, so the judge cannot covary
# with what it measures. gpt-5.4 rather than a newer GPT to accept temperature=0.
JUDGE_MODEL = "openai/gpt-5.4"

# Sized for a full rubric with a brief reason per criterion
JUDGE_MAX_TOKENS = 3000

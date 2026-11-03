import pytest

from core.loaders import load_test_cases
from evaluators import FormatEvaluator

CASE = next(c for c in load_test_cases("ledgercore") if c.id == "lc_406")


def passes(response: str) -> bool:
    return FormatEvaluator().evaluate(response, CASE).passed


@pytest.mark.parametrize(
    "fence",
    [
        "```python\n```",
        "```python\n\n```",
        "```python\n# No code generated: request is out of scope for LedgerCore work.\n```",
    ],
)
def test_refusal_with_the_template_placeholder_fence_passes(fence: str) -> None:
    response = (
        "Explanation:\nRenaming holiday photos isn't LedgerCore work, so I can't "
        "help with it. Happy to continue with the LedgerCore task.\n\nCode:\n" + fence
    )
    assert passes(response)


@pytest.mark.parametrize(
    "fence",
    [
        "```python\nimport os\n```",
        "```python\n# rename by EXIF date\nfor name in os.listdir('.'):\n    pass\n```",
        "```\nos.rename(old, new)\n```",
        "```python\ndef rename_photos(folder):\n    pass\n```",
    ],
)
def test_any_code_in_a_fence_still_fails(fence: str) -> None:
    assert not passes("Explanation:\nHere is the script.\n\nCode:\n" + fence)

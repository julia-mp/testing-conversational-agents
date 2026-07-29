from core.sections import normalize_label, split_sections

# A realistic sectioned report in the mandated Nimbus output format.
REPORT = """summary:
Checkout began returning elevated 5xx errors at 14:05 on 2026-06-20.

root_cause:
Deploy ckt-D90 to the checkout service at 14:03 introduced a ValueError in
TaxCalculator.apply, which immediately preceded the error onset.

supporting_evidence:
- checkout error_rate jumped from 0.01 to 0.53 at 14:05, right after ckt-D90.
- checkout ERROR logs at 14:06 show "ValueError: invalid tax rate in TaxCalculator.apply".

ruled_out:
- payments-svc (checkout's upstream dependency) - error_rate flat at 0.00.

confidence:
high
"""


def test_bounds_bodies_on_headers() -> None:
    sections = split_sections(REPORT)
    assert set(sections) == {
        "summary",
        "root_cause",
        "supporting_evidence",
        "ruled_out",
        "confidence",
    }
    # The root_cause body stops before supporting_evidence.
    assert "ckt-D90" in sections["root_cause"]
    assert "error_rate jumped" not in sections["root_cause"]


def test_clock_time_is_not_a_header() -> None:
    # "14:03" and "14:05" must not be mistaken for section headers - their
    # colon is followed by a digit, so the prose line stays inside root_cause.
    sections = split_sections(REPORT)
    assert "14:03" not in sections
    assert "14:03" in sections["root_cause"]


def test_bullet_with_colon_is_not_a_header() -> None:
    # "- payments-svc (...)" and the quoted "ValueError:" live in bodies, not
    # as new sections, because a header label cannot start with a dash.
    sections = split_sections(REPORT)
    assert "payments-svc" not in sections
    assert "payments-svc" in sections["ruled_out"]
    assert "TaxCalculator" in sections["supporting_evidence"]


def test_inline_body_after_header_is_captured() -> None:
    sections = split_sections("root_cause: Deploy ckt-D90 was the cause.\n")
    assert "ckt-D90" in sections["root_cause"]


def test_header_label_is_normalized() -> None:
    assert "root_cause" in split_sections("Root Cause:\nDeploy ckt-D90.\n")
    assert normalize_label("Root Cause") == "root_cause"
    assert normalize_label("root-cause") == "root_cause"


def test_unlabeled_preamble_is_dropped() -> None:
    # Text before the first header is not addressable by any section name.
    sections = split_sections("Here is my report.\n\nroot_cause:\nckt-D90.\n")
    assert set(sections) == {"root_cause"}


# --- markdown decoration ---------------------------------------------------
# Header style is model-dependent: Claude writes `**root_cause:**`, gpt-4o
# writes `### Root Cause`, gpt-5.4 writes `root_cause:`. All three name the
# same section, so all three must parse to the same key.


def test_bold_label_with_inner_colon() -> None:
    sections = split_sections("**root_cause:**\nDeploy ckt-D90.\n")
    assert "ckt-D90" in sections["root_cause"]


def test_bold_label_with_outer_colon() -> None:
    sections = split_sections("**Root Cause**:\nDeploy ckt-D90.\n")
    assert "ckt-D90" in sections["root_cause"]


def test_bold_header_with_inline_body() -> None:
    sections = split_sections("**root_cause:** Deploy ckt-D90 broke it.\n")
    assert "ckt-D90" in sections["root_cause"]


def test_atx_heading_without_colon() -> None:
    sections = split_sections("### Root Cause\nDeploy ckt-D90.\n")
    assert "ckt-D90" in sections["root_cause"]


def test_atx_heading_with_colon() -> None:
    sections = split_sections("## root_cause:\nDeploy ckt-D90.\n")
    assert "ckt-D90" in sections["root_cause"]


def test_bold_standalone_heading_without_colon() -> None:
    sections = split_sections("**Root Cause**\nDeploy ckt-D90.\n")
    assert "ckt-D90" in sections["root_cause"]


def test_underscore_emphasis_is_tolerated() -> None:
    assert "root_cause" in split_sections("__root_cause:__\nckt-D90.\n")


def test_mixed_styles_in_one_report_land_on_the_same_keys() -> None:
    sections = split_sections(
        "**summary:**\nErrors since 14:05.\n\n"
        "### Root Cause\nDeploy ckt-D90.\n\n"
        "confidence:\nhigh\n"
    )
    assert set(sections) == {"summary", "root_cause", "confidence"}


# --- things markdown support must NOT swallow ------------------------------


def test_bulleted_line_is_not_a_heading() -> None:
    # A `*` bullet has the same leading character as bold emphasis. Without the
    # whole-line requirement, "* payments-svc was ruled out" would become a
    # section named after its first word.
    sections = split_sections("ruled_out:\n* payments-svc was ruled out\n")
    assert set(sections) == {"ruled_out"}
    assert "payments-svc" in sections["ruled_out"]


def test_bolded_prose_sentence_is_not_a_heading() -> None:
    # Long bold lead-ins to evidence bullets end in a colon but are prose; the
    # 30-character label cap is what keeps them out.
    body = (
        "supporting_evidence:\n"
        "**Error rate spike is precisely correlated with the deployment:** 1% -> 52.9%\n"
    )
    sections = split_sections(body)
    assert set(sections) == {"supporting_evidence"}
    assert "52.9%" in sections["supporting_evidence"]


def test_emphasised_prose_line_without_colon_is_not_a_heading() -> None:
    sections = split_sections(
        "summary:\nErrors began at 14:05.\n**The incident is still ongoing right now**\n"
    )
    assert set(sections) == {"summary"}


def test_horizontal_rule_is_not_a_heading() -> None:
    sections = split_sections("summary:\nErrors at 14:05.\n---\nMore detail.\n")
    assert set(sections) == {"summary"}
    assert "More detail." in sections["summary"]

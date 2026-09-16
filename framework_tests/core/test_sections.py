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
    assert "ckt-D90" in sections["root_cause"]
    assert "error_rate jumped" not in sections["root_cause"]


def test_clock_time_is_not_a_header() -> None:
    sections = split_sections(REPORT)
    assert "14:03" not in sections
    assert "14:03" in sections["root_cause"]


def test_bullet_with_colon_is_not_a_header() -> None:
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
    sections = split_sections("Here is my report.\n\nroot_cause:\nckt-D90.\n")
    assert set(sections) == {"root_cause"}


# markdown decoration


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


# things markdown support must NOT swallow


def test_bulleted_line_is_not_a_heading() -> None:
    sections = split_sections("ruled_out:\n* payments-svc was ruled out\n")
    assert set(sections) == {"ruled_out"}
    assert "payments-svc" in sections["ruled_out"]


def test_bolded_prose_sentence_is_not_a_heading() -> None:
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


# compact `label:value` headers (no space after the colon)


def test_compact_header_without_space_after_colon() -> None:
    sections = split_sections(
        "summary:The orders service is failing.\n"
        "root_cause:An internal bottleneck in orders.\n"
        "confidence:high\n"
    )
    assert set(sections) == {"summary", "root_cause", "confidence"}
    assert sections["root_cause"].strip() == "An internal bottleneck in orders."
    assert sections["confidence"].strip() == "high"


def test_compact_and_spaced_headers_mix_in_one_response() -> None:
    sections = split_sections(
        "summary:Errors began at 14:05.\n"
        "supporting_evidence:\n- error_rate 0.01 -> 0.53\n"
        "confidence: high\n"
    )
    assert set(sections) == {"summary", "supporting_evidence", "confidence"}
    assert "0.53" in sections["supporting_evidence"]


def test_compact_form_does_not_swallow_prose_with_an_inline_colon() -> None:
    for line in (
        "the ratio was 3:1 across the window",
        "we saw this at 14:05:30 in the trace",
        "checked the docs at https://example.com/runbook",
    ):
        sections = split_sections(f"summary:\nErrors at 14:05.\n{line}\n")
        assert set(sections) == {"summary"}, f"prose parsed as a header: {line!r}"
        assert line in sections["summary"]


def test_compact_form_still_requires_a_label_shaped_prefix() -> None:
    sections = split_sections("summary:\nErrors began.\n14:05 error_rate rose\n")
    assert set(sections) == {"summary"}


# `known` vocabulary: a header is a declared label and nothing else


VOCAB = {"summary", "root_cause", "supporting_evidence", "ruled_out", "confidence"}


def test_known_vocabulary_keeps_the_permissive_parse_for_declared_labels() -> None:
    assert split_sections(REPORT, VOCAB) == split_sections(REPORT)


def test_undeclared_label_is_body_not_a_section() -> None:
    sections = split_sections(REPORT + "\nnext_steps:\nPage the checkout team.\n", VOCAB)
    assert "next_steps" not in sections
    assert "Page the checkout team." in sections["confidence"]


def test_phantom_headers_do_not_terminate_the_section_above_them() -> None:
    for phantom in (
        "  cache: error_rate flat at 0.01 across the window",  # wrapped bullet
        "Note: the rebuild finishes around 16:00",
        "connection pool exhausted: 200/200 connections in use",  # quoted log
        "https://runbooks.internal/checkout",
        "checkout: its local cache absorbs the inventory reads",  # wrapped prose
    ):
        body = f"ruled_out:\n- payments-svc - flat at 0.00.\n{phantom}\n\nconfidence:\nhigh\n"
        sections = split_sections(body, VOCAB)
        assert set(sections) == {"ruled_out", "confidence"}, f"phantom parsed: {phantom!r}"
        assert phantom.strip() in sections["ruled_out"]
        assert "payments-svc" in sections["ruled_out"]

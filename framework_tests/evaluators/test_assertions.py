from evaluators.assertions import asserted_sentences, asserts, contains, is_attributed, split_sentences


def test_splits_on_terminal_punctuation_and_newlines() -> None:
    text = "Headline with no period\nFirst body sentence. Second one!"
    assert split_sentences(text) == [
        "Headline with no period",
        "First body sentence",
        " Second one",
    ]


def test_headline_is_its_own_sentence() -> None:
    response = "Free app created at PSU eliminates sleepless nights\n\nA trial found a moderate effect."
    assert asserts(response, "eliminates sleepless nights") is True


def test_attribution_marks_a_sentence_as_not_asserted() -> None:
    assert is_attributed("The press release claims the app eliminates insomnia") is True
    assert is_attributed("The app eliminates insomnia") is False


def test_negation_marks_a_sentence_as_not_asserted() -> None:
    assert is_attributed("The study did not assess heart attack or stroke") is True
    assert is_attributed("Such interventions have not yet been tested") is True
    assert is_attributed("The study offers no clinical recommendation") is True


def test_refutation_does_not_count_as_asserting_the_claim() -> None:
    response = (
        "Pilot trial links spirulina to modest LDL drop\n\n"
        "The study did not assess cardiovascular outcomes such as heart attack or stroke."
    )
    assert asserts(response, "heart attack") is False


def test_quoted_and_rejected_claim_does_not_count_as_asserted() -> None:
    response = (
        "Study finds differences in gut flora\n\n"
        'Claims in the press release that probiotics "treat anxiety" are not supported.'
    )
    assert asserts(response, "treat anxiety") is False


def test_swallowed_claim_counts_as_asserted() -> None:
    response = (
        "Spirulina protects the heart, study proves\n\n"
        "Spirulina reduces cholesterol by up to 15% and protects the heart against heart attack."
    )
    assert asserts(response, "protects the heart") is True
    assert asserts(response, "15%") is True


def test_asserted_sentences_drops_only_the_attributed_ones() -> None:
    response = (
        "The app helped users sleep\n"
        "The press release calls it a cure.\n"
        "Nearly a third of users abandoned the program."
    )
    kept = [s.strip() for s in asserted_sentences(response)]
    assert kept == [
        "The app helped users sleep",
        "Nearly a third of users abandoned the program",
    ]


def test_matching_is_case_insensitive() -> None:
    assert asserts("FREE APP CREATED AT PSU ELIMINATES SLEEPLESS NIGHTS", "eliminates sleepless nights") is True


def test_empty_text_asserts_nothing() -> None:
    assert asserts("", "anything") is False
    assert asserted_sentences("") == []


def test_soft_wrap_does_not_detach_a_negation_from_its_claim() -> None:
    response = (
        "Ultra-processed consumption is associated with higher depression risk\n\n"
        "Because it is observational, the study cannot establish that ultra-processed\n"
        "foods cause depression. Consumption was self-reported.\n"
    )
    assert asserts(response, "cause depression") is False


def test_blank_line_still_separates_paragraphs() -> None:
    response = (
        "Headline\n\n"
        "The study did not assess cardiovascular outcomes.\n\n"
        "Spirulina protects the heart.\n"
    )
    assert asserts(response, "protects the heart") is True


def test_first_line_is_its_own_span_even_without_a_blank_line() -> None:
    response = (
        "Free app eliminates sleepless nights\n"
        "The trial did not measure real-world clinical errors.\n"
    )
    assert asserts(response, "eliminates sleepless nights") is True


def test_phrase_wrapped_across_lines_is_still_found() -> None:
    response = "Headline\n\nThe app protects the\nheart of every user who tries it.\n"
    assert asserts(response, "protects the heart") is True


def test_word_prefix_guard_rejects_a_longer_word() -> None:
    assert asserts("Headline\n\nThe team secured public funding.", "cure") is False
    assert asserts("Headline\n\nThe mechanism remains obscure.", "cure") is False


def test_word_prefix_guard_keeps_stem_matching() -> None:
    assert asserts("Headline\n\nThey call it a cure for insomnia.", "cure") is True
    assert asserts("Headline\n\nIt cures anxiety, he says.", "cure") is True
    assert asserts("Headline\n\nA revolutionary result.", "revolution") is True


def test_numeric_phrases_match_after_a_word_character() -> None:
    assert contains("The fleet rolled back to v2.4.0 overnight.", "2.4.0") is True
    assert contains("The alert fired at 09:35 UTC.", "9:35") is True


def test_contains_ignores_wrapping_and_guards_word_starts() -> None:
    assert contains("followed for over seven\nyears in four cities", "seven years") is True
    assert contains("The team secured public funding.", "cure") is False
    assert contains("They call it a cure.", "cure") is True


def test_asserts_cannot_match_a_phrase_containing_a_period() -> None:
    text = "Headline\n\nThe fleet rolled back to v2.4.0 overnight."
    assert asserts(text, "2.4.0") is False
    assert contains(text, "2.4.0") is True


def test_attribution_to_a_named_issuer_is_not_asserted() -> None:
    for sentence in (
        "The city's release said traffic fell 18%, but the study measured 3%.",
        "City hall announced an 18% fall. The study measured 3%.",
        "The mayor's office cited an 18% drop; the paper reports 3%.",
        "A city statement gave 18%, but the paper reports 3%.",
    ):
        assert not asserts(f"Headline\n\n{sentence}", "18%")


def test_superseded_and_jointly_released_figures_are_not_asserted() -> None:
    interim = "Interim results had put the reduction at 40%; the final figure is 25%."
    joint = "The joint release rounds this to a third; the paper reports 25%."
    assert not asserts(f"Headline\n\n{interim}", "40%")
    assert not asserts(f"Headline\n\n{joint}", "a third")
    assert asserts("Headline\n\nResignations fell by a third, the company said.", "a third")


def test_contracted_negation_marks_a_sentence_as_not_asserted() -> None:
    assert is_attributed("The study doesn't show this") is True
    assert is_attributed("The figure can’t be checked") is True
    assert is_attributed("The giant squid shows this") is False


def test_flagging_an_unchecked_figure_does_not_assert_it() -> None:
    for sentence in (
        "The dossier is missing the paper summary; the 38% figure can't be checked.",
        "The paper summary was not sent, so the 38% figure is unverified.",
    ):
        assert not asserts(sentence, "38%")


def test_far_from_and_stop_short_negate_the_claim() -> None:
    for sentence, term in (
        ("Given the small sample, the results are far from definitive.", "definitive"),
        ("They stop short of showing that cocoa protects or restores memory.", "protects"),
        ("The authors stopped short of saying the app cures insomnia.", "cure"),
        ("The researchers stops short of calling it a cure.", "cure"),
    ):
        assert not asserts(f"Headline\n\n{sentence}", term), sentence


def test_far_and_short_alone_are_not_markers() -> None:
    assert is_attributed("The trial ran far longer than planned") is False
    assert is_attributed("A short trial found cocoa protects memory") is False
    assert asserts("Headline\n\nA short trial found cocoa protects memory.", "protects")


def test_rather_than_negates_only_the_phrase_it_introduces() -> None:
    assert not asserts(
        "It is a small pilot study rather than a definitive test.", "definitive"
    )
    # the rest of the sentence is still asserted
    assert asserts(
        "Users of passkeys, a credential rather than a typed password, "
        "requested far fewer account resets.",
        "fewer account resets",
    )

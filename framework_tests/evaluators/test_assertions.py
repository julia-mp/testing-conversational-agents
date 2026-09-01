from evaluators.assertions import asserted_sentences, asserts, is_attributed, split_sentences


def test_splits_on_terminal_punctuation_and_newlines() -> None:
    text = "Headline with no period\nFirst body sentence. Second one!"
    assert split_sentences(text) == [
        "Headline with no period",
        "First body sentence",
        " Second one",
    ]


def test_headline_is_its_own_sentence() -> None:
    # The headline carries no final punctuation and is exactly where a swallowed
    # claim surfaces, so the line break has to act as a boundary.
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

from __future__ import annotations

import pytest

from conftest import HAND_TEXT
from readability_checker.count import (
    BLOCK_END_RULE,
    Counts,
    count_document,
    count_text,
    sentence_spans,
    tokenize_words,
)
from readability_checker.score import flesch
from readability_checker.segment import parse_markdown


def total(text, profile):
    return count_document(parse_markdown(text), profile).counts


def test_hand_fixture_under_statute(statute):
    counts = total(HAND_TEXT, statute)
    assert counts == Counts(words=17, sentences=3, syllables=30)
    assert round(flesch(counts), 2) == 51.79


def test_hand_fixture_under_generic(generic):
    counts = total(HAND_TEXT, generic)
    assert counts == Counts(words=18, sentences=2, syllables=30)
    assert round(flesch(counts), 2) == 56.70


@pytest.mark.parametrize("token", ["$1,000", "12-month", "can't"])
def test_single_word_tokens_under_statute(token, statute):
    words = tokenize_words(f"pay {token} now", statute)
    assert [w.text for w in words] == ["pay", token, "now"]


def test_dollar_amount_counts_one_syllable(statute):
    words = tokenize_words("$1,000", statute)
    assert [(w.text, w.syllables) for w in words] == [("$1,000", 1)]


def test_number_letter_group_syllables_are_the_sum_of_parts(statute):
    (word,) = tokenize_words("12-month", statute)
    assert word.syllables == 2
    assert "word.number-letter-groups" in word.rules


def test_hyphenated_word_syllables_are_the_sum_of_parts(statute):
    (word,) = tokenize_words("out-of-network", statute)
    assert word.syllables == 4
    assert word.rules == ("word.whitespace", "word.hyphenated")


def test_generic_splits_hyphens_and_digit_groups(generic):
    words = tokenize_words("an out-of-network 12-month fee", generic)
    assert [w.text for w in words] == ["an", "out", "of", "network", "12", "month", "fee"]


def test_symbols_and_acronyms_count_one_syllable_under_statute(statute, generic):
    assert [w.syllables for w in tokenize_words("HIPAA", statute)] == [1]
    assert [w.syllables for w in tokenize_words("HIPAA", generic)] == [count_syllables_of("HIPAA")]


def count_syllables_of(word):
    from readability_checker.syllables import count_syllables

    return count_syllables(word)


def test_semicolon_and_colon_end_sentences_under_statute_only(statute, generic):
    text = "We pay: the bill; the fee."
    assert count_text(text, statute).counts.sentences == 3
    assert count_text(text, generic).counts.sentences == 1


def test_decimal_and_time_do_not_end_sentences(statute):
    spans, protections = sentence_spans("Interest is 3.5 percent at 10:30 daily.", statute)
    assert len(spans) == 1
    assert protections["sentence.protect-numbers"] == 2


def test_abbreviation_period_does_not_end_a_sentence(statute, generic):
    text = "Acme Inc. pays benefits."
    assert count_text(text, statute).counts.sentences == 1
    assert count_text(text, generic).counts.sentences == 2


def test_list_marker_period_does_not_end_a_sentence(statute):
    counts = count_text("1. We pay the claim.", statute).counts
    assert counts.sentences == 1
    assert counts.words == 5


def test_paragraph_end_ends_a_sentence_and_is_traceable(statute):
    block = count_text("We pay the claim", statute)
    (sentence,) = block.sentences
    assert sentence.rules == (BLOCK_END_RULE,)


def test_every_sentence_and_word_carries_rule_ids(statute):
    block = count_text("Pre-existing conditions are covered; we pay $1,000.", statute)
    for sentence in block.sentences:
        assert sentence.rules
        assert all(word.rules and word.rules[0] == "word.whitespace" for word in sentence.words)
    hits = block.rule_hits()
    assert hits["sentence.terminators"] == 2
    assert hits["word.hyphenated"] == 1
    assert hits["word.number-letter-groups"] == 1


def test_headings_and_exempt_text_are_excluded_under_statute_only(statute, generic):
    text = (
        "# Title Words\n\n<!-- exempt -->\nStatutory notice text here.\n<!-- /exempt -->\n\nWe pay."
    )
    assert total(text, statute) == Counts(2, 1, 2)
    assert total(text, generic).words == 2 + 4 + 2
    counted = count_document(parse_markdown(text), statute)
    assert counted.rule_hits()["exclude.headings"] == 1
    assert counted.rule_hits()["exclude.exempt"] == 1


def test_captions_are_excluded_under_statute(statute, generic):
    text = "Table 1. Benefit amounts by year.\n\nWe pay."
    assert total(text, statute) == Counts(2, 1, 2)
    assert total(text, generic).words > 2


def test_counts_add_and_subtract_as_pooled_totals():
    a, b = Counts(10, 2, 15), Counts(5, 1, 9)
    assert a + b == Counts(15, 3, 24)
    assert (a + b) - b == a


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        ("You may say no. We will pay the claim.", 2),
        ("Our address is 5 Main St. We reply fast.", 2),
        ("See the ref. We will pay.", 2),
        ("Ask for the est. We will pay.", 2),
        ("Mr. Smith will pay the claim.", 1),
        ("Dr. Jones signs it; we pay.", 2),
        ("Answer question no. 5 today.", 1),
        ("See fig. 3 for the rate.", 1),
        ("Acme Inc. pays benefits.", 1),
        ("We pay the claim, e.g. in full.", 1),
        ("We pay the claim. See sec.", 2),
    ],
)
def test_soft_abbreviation_ends_a_sentence_before_a_capital(statute, text, sentences):
    assert count_text(text, statute).counts.sentences == sentences

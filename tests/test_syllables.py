from __future__ import annotations

import csv
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from readability_checker.syllables import count_syllables

GOLD = Path(__file__).parent / "data" / "syllable_gold.csv"


def load_gold() -> list[tuple[str, int]]:
    with GOLD.open(encoding="utf-8", newline="") as handle:
        return [(row["word"], int(row["syllables"])) for row in csv.DictReader(handle)]


def test_gold_list_has_250_distinct_words():
    gold = load_gold()
    assert len(gold) == 250
    assert len({word for word, _ in gold}) == 250


def test_gold_list_includes_insurance_vocabulary():
    words = {word for word, _ in load_gold()}
    assert {"premium", "deductible", "indemnity", "coinsurance", "policy"} <= words


def test_accuracy_on_gold_list_is_at_least_95_percent():
    gold = load_gold()
    wrong = [(w, n, count_syllables(w)) for w, n in gold if count_syllables(w) != n]
    accuracy = 1 - len(wrong) / len(gold)
    assert accuracy >= 0.95, wrong


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("premium", 3),
        ("conditions", 3),
        ("covered", 2),
        ("time", 1),
        ("policy", 3),
        ("pre-existing", 4),
        ("cancel", 2),
        ("people", 2),
        ("table", 2),
        ("tables", 2),
        ("jumped", 1),
        ("wanted", 2),
        ("reinstatement", 4),
        ("can't", 1),
        ("doesn't", 2),
    ],
)
def test_exact_counts(word, expected):
    assert count_syllables(word) == expected


def test_hyphenated_form_is_not_split_by_the_counter_itself():
    # The counter ignores the hyphen; summing parts is the tokeniser's job.
    assert count_syllables("pre-existing") == count_syllables("preexisting")


def test_curly_apostrophe_matches_straight():
    assert count_syllables("can’t") == count_syllables("can't")


def test_empty_or_symbol_only_token_counts_one():
    assert count_syllables("$") == 1
    assert count_syllables("") == 1


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=18))
def test_every_word_has_at_least_one_syllable_and_no_more_than_its_letters(word):
    assert 1 <= count_syllables(word) <= len(word)

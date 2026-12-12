from __future__ import annotations

import pytest

from conftest import HAND_TEXT
from readability_checker.compare import compare_document
from readability_checker.count import count_document
from readability_checker.score import score_document
from readability_checker.segment import parse_markdown


def test_ms02_largest_mover_is_the_sentence_terminator_rule(documents, statute, generic):
    comparison = compare_document(documents["MS-02"], statute, generic)
    assert comparison.top is not None
    assert comparison.top.rule_id == "sentence.terminators"
    assert comparison.top.delta < 0


def test_dn01_largest_mover_is_the_hyphenation_rule(documents, statute, generic):
    comparison = compare_document(documents["DN-01"], statute, generic)
    assert comparison.top is not None
    assert comparison.top.rule_id == "word.hyphenated"
    assert comparison.top.delta > 0


def test_each_reversal_changes_exactly_one_rule(documents, statute, generic):
    document = documents["TL-01"]
    comparison = compare_document(document, statute, generic)
    base = comparison.base_score.score
    for reversal in comparison.reversals:
        variant = statute.with_rule(reversal.rule_id, generic.value(reversal.rule_id))
        assert statute.differing_rules(variant) == (reversal.rule_id,)
        recount = score_document(count_document(document, variant)).score
        assert reversal.score == pytest.approx(recount, abs=1e-12)
        assert reversal.delta == pytest.approx(recount - base, abs=1e-12)


def test_reversals_are_sorted_by_absolute_effect(documents, statute, generic):
    comparison = compare_document(documents["DN-02"], statute, generic)
    magnitudes = [abs(r.delta) for r in comparison.reversals]
    assert magnitudes == sorted(magnitudes, reverse=True)


def test_hand_fixture_scores_in_the_comparison(statute, generic):
    comparison = compare_document(parse_markdown(HAND_TEXT), statute, generic)
    assert round(comparison.base_score.score, 2) == 51.79
    assert round(comparison.other_score.score, 2) == 56.70
    assert comparison.top is not None
    assert comparison.top.rule_id == "word.hyphenated"
    assert round(comparison.top.delta, 2) == 7.96
    by_rule = {r.rule_id: r for r in comparison.reversals}
    assert round(by_rule["sentence.terminators"].delta, 2) == -2.88
    assert by_rule["exclude.exempt"].delta == 0.0

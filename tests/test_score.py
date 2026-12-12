from __future__ import annotations

import pytest

from conftest import HAND_TEXT, THRESHOLD, counted_and_scored
from readability_checker.count import Counts, count_document
from readability_checker.score import ScoreError, flesch, rank_by_delta, score_document
from readability_checker.segment import Document, Section, parse_markdown


def test_flesch_formula_on_known_counts():
    assert flesch(Counts(17, 3, 30)) == pytest.approx(206.835 - 1.015 * (17 / 3) - 84.6 * (30 / 17))


def test_empty_text_cannot_be_scored():
    with pytest.raises(ScoreError):
        flesch(Counts(0, 0, 0))


def test_pooled_score_is_a_ratio_of_sums_not_a_mean(statute):
    text = "# A\n\nWe pay.\n\n# B\n\n" + "The administrator shall indemnify the underwriter. " * 3
    counted, scored = counted_and_scored(parse_markdown(text), statute)
    totals = counted.counts
    assert scored.score == pytest.approx(flesch(totals))
    section_scores = [s.score for s in scored.sections if s.score is not None]
    assert scored.mean_of_sections == pytest.approx(sum(section_scores) / len(section_scores))
    assert abs(scored.score - scored.mean_of_sections) > 5


def test_section_counts_add_up_to_the_pooled_counts(documents, statute):
    for document in documents.values():
        counted, scored = counted_and_scored(document, statute)
        pooled = Counts()
        for section in scored.sections:
            pooled = pooled + section.counts
        assert pooled == scored.counts == counted.counts


def test_leave_one_out_is_an_exact_recount_without_the_section(documents, statute):
    document = documents["DN-03"]
    _, scored = counted_and_scored(document, statute)
    for index, section in enumerate(scored.sections):
        rest = Document(tuple(s for i, s in enumerate(document.sections) if i != index))
        recount = score_document(count_document(rest, statute)).score
        assert section.without == pytest.approx(recount, abs=1e-9)
        assert section.delta == pytest.approx(recount - scored.score, abs=1e-9)


def test_section_without_countable_text_has_zero_delta(statute):
    document = Document((Section("Notes", ()),) + parse_markdown("We pay the claim.").sections)
    _, scored = counted_and_scored(document, statute)
    assert scored.sections[0].delta == 0.0
    assert scored.sections[0].score is None


def test_verdict_uses_the_pooled_score(statute):
    _, scored = counted_and_scored(parse_markdown(HAND_TEXT), statute)
    assert scored.verdict(50.0) == "PASS"
    assert scored.verdict(52.0) == "FAIL"


def test_rank_by_delta_orders_by_magnitude_with_name_tie_break(statute):
    _, scored = counted_and_scored(parse_markdown("# B\n\nWe pay.\n\n# A\n\nWe pay.\n"), statute)
    ranked = rank_by_delta(scored.sections)
    assert [s.name for s in ranked] == ["A", "B"]


def test_mean_warning_is_silent_when_verdicts_agree(statute):
    _, scored = counted_and_scored(parse_markdown(HAND_TEXT), statute)
    assert scored.warning(THRESHOLD) is None
    assert scored.warning(70.0) is None


def test_tl02_pooled_fails_while_mean_of_sections_passes(statute_scores):
    scored = statute_scores["TL-02"]
    assert scored.score < THRESHOLD
    assert scored.verdict(THRESHOLD) == "FAIL"
    assert scored.mean_of_sections is not None and scored.mean_of_sections >= THRESHOLD
    warning = scored.warning(THRESHOLD)
    assert warning is not None and "pooled" in warning


def test_dn03_exclusions_dominates_leave_one_out(statute_scores):
    deltas = {s.name: abs(s.delta) for s in statute_scores["DN-03"].sections if s.delta is not None}
    ranked = sorted(deltas.items(), key=lambda item: (-item[1], item[0]))
    assert ranked[0][0] == "Exclusions"
    assert ranked[0][1] > 2 * ranked[1][1]

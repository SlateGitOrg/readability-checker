from __future__ import annotations

import re

import pytest

from conftest import THRESHOLD, counted_and_scored
from readability_checker.plan import (
    TOLERANCE,
    defined_terms,
    load_substitutions,
    plan_rewrite,
    quoted_spans,
)
from readability_checker.score import flesch
from readability_checker.segment import Document, parse_markdown

FAILING = ["DN-01", "DN-02", "DN-03", "DN-04", "MS-01", "MS-03", "TL-02", "TL-04"]


@pytest.fixture(scope="module")
def plans(documents, statute):
    return {fid: plan_rewrite(documents[fid], statute, THRESHOLD) for fid in FAILING}


def test_every_failing_form_is_in_the_failing_list(statute_scores):
    failing = sorted(f for f, s in statute_scores.items() if not s.passes(THRESHOLD))
    assert failing == FAILING


def test_each_plan_reaches_the_threshold_or_reports_infeasible(plans):
    for form_id, plan in plans.items():
        if plan.status == "reached":
            assert plan.predicted_score >= THRESHOLD, form_id
        else:
            assert plan.status == "infeasible", form_id
            assert plan.predicted_score < THRESHOLD, form_id


def test_plans_mix_reached_and_infeasible_outcomes(plans):
    statuses = {plan.status for plan in plans.values()}
    assert statuses == {"reached", "infeasible"}


def test_predicted_score_equals_a_from_scratch_recount(plans, statute):
    for form_id, plan in plans.items():
        reparsed = parse_markdown(plan.document.to_markdown())
        recount = counted_and_scored(reparsed, statute)[1].score
        assert abs(recount - plan.predicted_score) < TOLERANCE, form_id
        assert abs(plan.verified_score - plan.predicted_score) < TOLERANCE, form_id


def test_running_scores_increase_and_end_at_the_prediction(plans):
    for form_id, plan in plans.items():
        scores = [plan.initial_score] + [e.score_after for e in plan.edits]
        assert scores == sorted(scores), form_id
        assert len(set(scores)) == len(scores), form_id
        assert scores[-1] == plan.predicted_score, form_id


def test_each_step_score_is_exact_after_replaying_edits_one_by_one(documents, statute, plans):
    # The planner is greedy and deterministic, so asking for a threshold equal to step k's score
    # stops it after exactly k edits. Each prefix is rebuilt and recounted from scratch.
    plan = plans["TL-02"]
    assert plan.initial_score == pytest.approx(
        counted_and_scored(documents["TL-02"], statute)[1].score, abs=1e-12
    )
    for step in plan.edits:
        prefix = plan_rewrite(documents["TL-02"], statute, step.score_after)
        assert len(prefix.edits) == step.step
        assert prefix.edits[-1] == step
        reparsed = parse_markdown(prefix.document.to_markdown())
        recount = counted_and_scored(reparsed, statute)[1].score
        assert abs(recount - step.score_after) < TOLERANCE, step.step


def quoted(text: str) -> list[str]:
    return [text[s:e] for s, e in quoted_spans(text)]


def test_no_edit_touches_exempt_quoted_or_defined_text(documents, plans):
    for form_id, plan in plans.items():
        before, after = documents[form_id], plan.document
        terms = defined_terms(before)
        assert terms, form_id
        for (_, _, old), (_, _, new) in zip(before.iter_blocks(), after.iter_blocks(), strict=True):
            if old.kind != "paragraph":
                assert new.text == old.text, (form_id, old.kind)
            assert quoted(new.text) == quoted(old.text), form_id
            for term in terms:
                assert new.text.count(term) == old.text.count(term), (form_id, term)


def test_planner_protects_quoted_text_and_defined_terms(statute):
    text = (
        '# Definitions\n\n"Commencement Date" means the day we start to cover you.\n\n'
        "# Claims\n\n"
        'Send the notice titled "Termination of Coverage" prior to the Commencement Date, '
        "and we will utilize your notice to decide the claim.\n"
    )
    document = parse_markdown(text)
    plan = plan_rewrite(document, statute, 200.0)
    final = " ".join(b.text for _, _, b in plan.document.iter_blocks())
    assert '"Termination of Coverage"' in final
    assert "Commencement Date" in final
    assert "utilize" not in final
    assert plan.edits and all(e.kind in ("split", "replace") for e in plan.edits)
    assert plan.status == "infeasible"


def test_split_halves_have_at_least_four_words(statute):
    short = parse_markdown("# A\n\nWe pay, and you sign.\n")
    assert plan_rewrite(short, statute, 200.0).edits == ()
    long_enough = parse_markdown(
        "# A\n\nWe will pay the claim in full, and you will sign the form.\n"
    )
    plan = plan_rewrite(long_enough, statute, 200.0)
    assert [e.kind for e in plan.edits] == ["split"]
    assert plan.document.sections[0].blocks[1].text == (
        "We will pay the claim in full. You will sign the form."
    )


def test_which_clause_split_needs_a_verb_after_which(statute):
    object_relative = parse_markdown(
        "# A\n\nWe will send the notice to the owner, which we wrote.\n"
    )
    assert plan_rewrite(object_relative, statute, 200.0).edits == ()
    subject_relative = parse_markdown(
        "# A\n\nWe will send the notice to the owner, which is shown on your schedule.\n"
    )
    plan = plan_rewrite(subject_relative, statute, 200.0)
    assert plan.document.sections[0].blocks[1].text == (
        "We will send the notice to the owner. This is shown on your schedule."
    )


def test_planner_never_edits_headings_captions_or_exempt_text(statute):
    text = (
        "# Termination of Coverage\n\n<!-- exempt -->\nWe may terminate this policy, and we shall "
        "notify you.\n<!-- /exempt -->\n\nTable 1. Reimbursement terminates prior to the date.\n\n"
        "We may terminate cover when you fail to pay.\n"
    )
    document = parse_markdown(text)
    plan = plan_rewrite(document, statute, 200.0)
    kinds = [(b.kind, b.text) for _, _, b in plan.document.iter_blocks()]
    originals = [(b.kind, b.text) for _, _, b in document.iter_blocks()]
    for new, old in zip(kinds, originals, strict=True):
        if old[0] != "paragraph":
            assert new == old
    assert plan.document.sections[0].blocks[-1].text == "We may end cover when you fail to pay."


def test_passing_form_needs_no_edits(documents, statute):
    plan = plan_rewrite(documents["TL-03"], statute, THRESHOLD)
    assert plan.status == "already-passing"
    assert plan.edits == ()
    assert plan.predicted_score == plan.initial_score


def test_substitution_list_has_about_150_pairs_and_never_cascades():
    pairs = load_substitutions()
    assert len(pairs) >= 150
    assert len({phrase for phrase, _ in pairs}) == len(pairs)
    sources = [re.compile(rf"\b{re.escape(p)}\b", re.IGNORECASE) for p, _ in pairs]
    for phrase, replacement in pairs:
        assert not any(source.search(replacement) for source in sources), (phrase, replacement)


def test_substitutions_never_lower_the_syllable_count():
    from readability_checker.syllables import count_syllables

    def syllables(text: str) -> int:
        return sum(count_syllables(word) for word in text.split())

    assert all(syllables(r) <= syllables(p) for p, r in load_substitutions())


def test_replacement_keeps_sentence_capitalisation(statute):
    document = parse_markdown("# A\n\nTerminate the cover when you fail to pay the bill.\n")
    plan = plan_rewrite(document, statute, 200.0)
    assert (
        plan.document.sections[0].blocks[1].text == "End the cover when you fail to pay the bill."
    )


def test_hyphenated_compounds_are_not_matched_inside(statute):
    document = parse_markdown("# A\n\nThe non-terminating plan covers pre-commencement costs.\n")
    assert plan_rewrite(document, statute, 200.0).edits == ()


def test_final_score_matches_flesch_of_final_counts(plans, statute):
    for plan in plans.values():
        counted, scored = counted_and_scored(plan.document, statute)
        assert scored.score == pytest.approx(flesch(counted.counts), abs=1e-12)


def test_plan_document_is_a_document(plans):
    assert all(isinstance(plan.document, Document) for plan in plans.values())


def test_split_does_not_recase_a_defined_term_after_the_connector(statute):
    text = (
        '# Definitions\n\n"Notice" means a written request sent to us.\n\n'
        "# Claims\n\n"
        "You must send us the form within thirty days of the loss, and Notice of the loss "
        "must reach us before the due date.\n"
    )
    plan = plan_rewrite(parse_markdown(text), statute, 200.0)
    assert not [e for e in plan.edits if e.kind == "split"]
    assert ", and Notice of the loss" in plan.document.to_markdown()


def test_lower_case_use_of_a_defined_term_is_not_substituted(statute):
    text = (
        '# Definitions\n\n"Termination" means the end of this policy.\n\n'
        "# Claims\n\n"
        "We tell you about termination in writing. We also tell you about Termination.\n"
    )
    plan = plan_rewrite(parse_markdown(text), statute, 200.0)
    final = plan.document.to_markdown()
    assert "termination" in final and "Termination" in final

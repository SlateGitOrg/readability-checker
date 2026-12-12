from __future__ import annotations

from conftest import THRESHOLD
from readability_checker.segment import parse_markdown
from readability_checker.synth import SECTION_ORDER, generate_forms, write_forms

EXPECTED_IDS = [f"{kind}-0{n}" for kind in ("TL", "MS", "DN") for n in range(1, 5)]


def test_twelve_forms_three_kinds_four_each(forms):
    assert sorted(forms) == sorted(EXPECTED_IDS)


def test_form_sizes_are_between_700_and_1500_words(forms):
    for form_id, text in forms.items():
        assert 700 <= len(text.split()) <= 1500, form_id


def test_each_form_has_the_six_sections_and_one_exempt_block(documents):
    for form_id, document in documents.items():
        names = [s.name for s in document.sections]
        assert names == ["(front matter)", *SECTION_ORDER], form_id
        exempt = [b for _, _, b in document.iter_blocks() if b.kind == "exempt"]
        assert len(exempt) == 1, form_id


def test_definitions_section_defines_quoted_terms(documents):
    definitions = next(s for s in documents["TL-01"].sections if s.name == "Definitions")
    assert any(" means " in b.text and b.text.startswith('"') for b in definitions.blocks)


def test_generation_is_deterministic_and_seed_dependent():
    assert generate_forms(7) == generate_forms(7)
    assert generate_forms(7)["TL-01"] != generate_forms(8)["TL-01"]


def test_write_forms_creates_byte_identical_files(workdir):
    first = write_forms(workdir / "a", 7)
    second = write_forms(workdir / "b", 7)
    assert sorted(p.name for p in first) == [f"{i}.md" for i in sorted(EXPECTED_IDS)]
    for one, two in zip(first, second, strict=True):
        assert one.read_bytes() == two.read_bytes()


def test_synthetic_text_round_trips_through_markdown(forms):
    for text in forms.values():
        assert parse_markdown(text).to_markdown().count("<!-- exempt -->") == 1


def test_ms02_passes_statute_and_fails_generic(statute_scores, generic_scores):
    assert statute_scores["MS-02"].score >= THRESHOLD
    assert generic_scores["MS-02"].score < THRESHOLD


def test_dn01_passes_generic_and_fails_statute(statute_scores, generic_scores):
    assert generic_scores["DN-01"].score >= THRESHOLD
    assert statute_scores["DN-01"].score < THRESHOLD


def test_forms_cover_both_verdicts_under_statute(statute_scores):
    verdicts = {s.verdict(THRESHOLD) for s in statute_scores.values()}
    assert verdicts == {"PASS", "FAIL"}

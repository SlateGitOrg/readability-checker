from __future__ import annotations

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from conftest import HAND_TEXT, counted_and_scored
from readability_checker.cli import main
from readability_checker.count import Counts
from readability_checker.profiles import load_profile
from readability_checker.segment import load_document, parse_markdown

STATUTE = load_profile("statute")

WORD = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=9)
SENTENCE = st.builds(
    lambda words, end: " ".join(words) + end,
    st.lists(WORD, min_size=1, max_size=12),
    st.sampled_from([".", "?", "!", ";", ":"]),
)
PARAGRAPH = st.lists(SENTENCE, min_size=1, max_size=4).map(" ".join)
FREE_TEXT = st.lists(WORD, min_size=1, max_size=15).map(" ".join)

relaxed = settings(deadline=None, max_examples=60, suppress_health_check=[HealthCheck.too_slow])


def build(paragraphs: list[str], extra: dict[int, str]) -> str:
    parts: list[str] = []
    for index, paragraph in enumerate(paragraphs):
        if index in extra:
            parts.append(extra[index])
        parts.append(paragraph)
    return "\n\n".join(parts) + "\n"


@relaxed
@given(
    paragraphs=st.lists(PARAGRAPH, min_size=1, max_size=5),
    notice=FREE_TEXT,
    position=st.integers(min_value=0, max_value=4),
)
def test_inserting_an_exempt_block_leaves_the_statute_score_unchanged(paragraphs, notice, position):
    plain = build(paragraphs, {})
    block = f"<!-- exempt -->\n{notice}\n<!-- /exempt -->"
    with_block = build(paragraphs, {min(position, len(paragraphs) - 1): block})
    base = counted_and_scored(parse_markdown(plain), STATUTE)[1]
    other = counted_and_scored(parse_markdown(with_block), STATUTE)[1]
    assert other.counts == base.counts
    assert other.score == base.score


@relaxed
@given(
    paragraphs=st.lists(PARAGRAPH, min_size=1, max_size=5),
    heading=FREE_TEXT,
    level=st.integers(min_value=1, max_value=4),
    position=st.integers(min_value=0, max_value=4),
)
def test_inserting_a_heading_leaves_the_statute_score_unchanged(
    paragraphs, heading, level, position
):
    plain = build(paragraphs, {})
    marked = "#" * level + " " + heading
    with_heading = build(paragraphs, {min(position, len(paragraphs) - 1): marked})
    base = counted_and_scored(parse_markdown(plain), STATUTE)[1]
    other = counted_and_scored(parse_markdown(with_heading), STATUTE)[1]
    assert other.counts == base.counts
    assert other.score == base.score


@relaxed
@given(paragraphs=st.lists(PARAGRAPH, min_size=2, max_size=5))
def test_pooled_counts_are_independent_of_how_paragraphs_are_grouped_into_sections(paragraphs):
    flat = parse_markdown(build(paragraphs, {}))
    sectioned = parse_markdown(
        "\n\n".join(f"# S{i}\n\n{p}" for i, p in enumerate(paragraphs)) + "\n"
    )
    assert (
        counted_and_scored(flat, STATUTE)[1].counts
        == counted_and_scored(sectioned, STATUTE)[1].counts
    )


def test_hand_text_counts_are_unchanged_by_wrapping_in_an_exempt_neighbour():
    wrapped = f"<!-- exempt -->\nA statutory notice.\n<!-- /exempt -->\n\n{HAND_TEXT}\n"
    counts = counted_and_scored(parse_markdown(wrapped), STATUTE)[1].counts
    assert counts == Counts(17, 3, 30)


def test_plan_apply_on_a_docx_form_recounts_to_the_prediction(tmp_path, capsys):
    from docx import Document as DocxDocument

    source = tmp_path / "form.docx"
    doc = DocxDocument()
    doc.add_heading("Claims", level=1)
    doc.add_paragraph(
        "The administrator shall terminate the contract, and the underwriter shall notify "
        "the beneficiary, but the claimant may utilize the supplemental indemnification "
        "procedure, or the insurer may commence a verification review."
    )
    doc.save(str(source))
    out = tmp_path / "fixed.docx"
    code = main(["plan", str(source), "--threshold", "200", "--apply", str(out)])
    text = capsys.readouterr().out
    assert code == 1  # 200 is unreachable, so every helpful edit is applied
    before = counted_and_scored(load_document(source), STATUTE)[1]
    after = counted_and_scored(load_document(out), STATUTE)[1]
    assert after.score > before.score
    predicted = float(text.split("Predicted score ")[1].split(",")[0])
    assert abs(after.score - predicted) < 1e-3

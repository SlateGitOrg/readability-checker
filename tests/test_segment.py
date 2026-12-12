from __future__ import annotations

import pytest
from docx import Document as DocxDocument
from docx.enum.style import WD_STYLE_TYPE

from readability_checker.count import count_document
from readability_checker.segment import (
    SegmentError,
    load_document,
    parse_docx,
    parse_markdown,
    write_docx_copy,
)

MARKDOWN = """<!-- exempt -->
This notice is required by state law.
<!-- /exempt -->

# Coverage

We pay the claim; you send the form. Pre-existing conditions are covered.

Table 1. Benefit amounts by year.

# Claims

You must file within 30 days. We reply in writing.
"""


def build_docx(path):
    doc = DocxDocument()
    exempt = doc.styles.add_style("Exempt", WD_STYLE_TYPE.PARAGRAPH)
    exempt.base_style = doc.styles["Normal"]
    doc.add_paragraph("This notice is required by state law.", style="Exempt")
    doc.add_heading("Coverage", level=1)
    paragraph = doc.add_paragraph()
    paragraph.add_run("We pay the claim; you send the form. ")
    paragraph.add_run("Pre-existing conditions are covered.")
    doc.add_paragraph("Table 1. Benefit amounts by year.", style="Caption")
    doc.add_heading("Claims", level=1)
    doc.add_paragraph("You must file within 30 days. We reply in writing.")
    doc.save(str(path))


def test_markdown_sections_and_block_kinds():
    document = parse_markdown(MARKDOWN)
    assert [s.name for s in document.sections] == ["(front matter)", "Coverage", "Claims"]
    front = document.sections[0].blocks
    assert [b.kind for b in front] == ["exempt"]
    coverage = document.sections[1].blocks
    assert [b.kind for b in coverage] == ["heading", "paragraph", "caption"]
    assert coverage[0].level == 1


def test_multiline_paragraph_is_joined():
    document = parse_markdown("# A\n\nfirst line\nsecond line\n")
    assert document.sections[0].blocks[1].text == "first line second line"


def test_inline_exempt_marker_on_one_line():
    document = parse_markdown("# A\n\n<!-- exempt -->Notice text.<!-- /exempt -->\n\nBody text.\n")
    kinds = [b.kind for b in document.sections[0].blocks]
    assert kinds == ["heading", "exempt", "paragraph"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("<!-- exempt -->\ntext\n", "unterminated"),
        ("text\n<!-- /exempt -->\n", "without an opening"),
        ("<!-- exempt -->\n<!-- exempt -->\n", "nested"),
    ],
)
def test_malformed_exempt_markers_are_errors(text, message):
    with pytest.raises(SegmentError, match=message):
        parse_markdown(text)


def test_docx_styles_map_to_block_kinds(workdir):
    path = workdir / "form.docx"
    build_docx(path)
    document = parse_docx(path)
    assert [s.name for s in document.sections] == ["(front matter)", "Coverage", "Claims"]
    assert [b.kind for b in document.sections[0].blocks] == ["exempt"]
    assert [b.kind for b in document.sections[1].blocks] == ["heading", "paragraph", "caption"]
    assert document.source_format == "docx"


def test_docx_runs_are_kept(workdir):
    path = workdir / "form.docx"
    build_docx(path)
    block = parse_docx(path).sections[1].blocks[1]
    assert len(block.runs) == 2
    assert "".join(block.runs) == block.text


def test_docx_and_markdown_give_identical_counts(workdir, statute, generic):
    path = workdir / "form.docx"
    build_docx(path)
    for profile in (statute, generic):
        from_docx = count_document(load_document(path), profile)
        from_md = count_document(parse_markdown(MARKDOWN), profile)
        assert from_docx.counts == from_md.counts
        assert [s.counts for s in from_docx.sections] == [s.counts for s in from_md.sections]
        assert from_docx.rule_hits() == from_md.rule_hits()


def test_load_document_rejects_missing_and_broken_files(workdir):
    with pytest.raises(SegmentError, match="no such file"):
        load_document(workdir / "absent.md")
    broken = workdir / "broken.docx"
    broken.write_bytes(b"not a zip file")
    with pytest.raises(SegmentError, match="cannot read"):
        load_document(broken)


def test_write_docx_copy_applies_changed_paragraphs(workdir):
    source = workdir / "form.docx"
    build_docx(source)
    document = parse_docx(source)
    edited = document.with_block_text(1, 1, "We pay. You send the form.")
    out = workdir / "edited.docx"
    write_docx_copy(source, edited, out)
    again = parse_docx(out)
    assert again.sections[1].blocks[1].text == "We pay. You send the form."
    assert again.sections[2].blocks[1].text == document.sections[2].blocks[1].text
    assert again.sections[0].blocks[0].kind == "exempt"


def test_to_markdown_round_trips_through_the_parser():
    document = parse_markdown(MARKDOWN)
    again = parse_markdown(document.to_markdown())
    assert [(b.kind, b.text) for _, _, b in again.iter_blocks()] == [
        (b.kind, b.text) for _, _, b in document.iter_blocks()
    ]

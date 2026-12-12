from __future__ import annotations

import json

import pytest

from conftest import norm
from readability_checker.cli import main
from readability_checker.segment import parse_markdown


@pytest.fixture(scope="module")
def formdir(tmp_path_factory):
    out = tmp_path_factory.mktemp("forms")
    assert main(["gen", "--seed", "7", "--out", str(out)]) == 0
    return out


def run(capsys, *argv):
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, norm(captured.out), captured.err


def test_gen_writes_twelve_forms(formdir):
    assert sorted(p.name for p in formdir.glob("*.md")) == sorted(
        f"{k}-0{n}.md" for k in ("TL", "MS", "DN") for n in range(1, 5)
    )


def test_gen_twice_gives_byte_identical_files(formdir, tmp_path, capsys):
    other = tmp_path / "again"
    main(["gen", "--seed", "7", "--out", str(other)])
    capsys.readouterr()
    for path in sorted(formdir.glob("*.md")):
        assert path.read_bytes() == (other / path.name).read_bytes()


def test_score_output_is_identical_across_runs(formdir, capsys):
    path = str(formdir / "TL-01.md")
    first = run(capsys, "score", path, "--profile", "statute", "--threshold", "45")
    second = run(capsys, "score", path, "--profile", "statute", "--threshold", "45")
    assert first == second
    assert "Verdict: **PASS**" in first[1]


def test_score_exit_code_follows_the_verdict(formdir, capsys):
    passing, text, _ = run(capsys, "score", str(formdir / "MS-02.md"), "--threshold", "45")
    failing, failing_text, _ = run(
        capsys, "score", str(formdir / "MS-02.md"), "--profile", "generic", "--threshold", "45"
    )
    assert (passing, failing) == (0, 1)
    assert "Verdict: **PASS**" in text and "Verdict: **FAIL**" in failing_text


def test_score_prints_the_mean_warning_for_tl02(formdir, capsys):
    code, text, _ = run(capsys, "score", str(formdir / "TL-02.md"), "--threshold", "45")
    assert code == 1
    assert "WARNING: The mean of section scores" in text
    assert "The pooled score is the certified figure." in text


def test_score_lists_rules_and_sections(formdir, capsys):
    _, text, _ = run(capsys, "score", str(formdir / "DN-03.md"))
    assert "| Exclusions |" in text
    assert "`sentence.terminators`" in text and "`exclude.exempt`" in text


def test_score_json_is_valid_and_matches_counts(formdir, capsys):
    path = formdir / "TL-03.md"
    main(["score", str(path), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["profile"] == "statute"
    assert data["verdict"] == "PASS"
    sections = data["sections"]
    assert sum(s["words"] for s in sections) == data["pooled"]["words"]
    assert {r["id"] for r in data["rules"]} >= {"sentence.terminators", "word.hyphenated"}


def test_hand_text_through_the_cli(tmp_path, capsys):
    path = tmp_path / "hand.md"
    path.write_text(
        "You may cancel this policy at any time; we will refund the premium. "
        "Pre-existing conditions are covered.\n",
        encoding="utf-8",
    )
    _, text, _ = run(capsys, "score", str(path), "--profile", "statute")
    assert "17 words, 3 sentences, 30 syllables" in text
    assert "Pooled Flesch Reading Ease: **51.79**" in text
    _, generic_text, _ = run(capsys, "score", str(path), "--profile", "generic")
    assert "18 words, 2 sentences, 30 syllables" in generic_text
    assert "**56.70**" in generic_text


def test_explain_lists_sentences_with_rule_ids(formdir, capsys):
    _, text, _ = run(capsys, "explain", str(formdir / "DN-01.md"), "--section", "Coverage")
    assert text.startswith("DN-01 under statute:")
    assert "Section Coverage:" in text
    assert "word.hyphenated" in text and "sentence.terminators" in text
    assert "Section Claims:" not in text


def test_explain_shows_excluded_blocks(formdir, capsys):
    _, text, _ = run(capsys, "explain", str(formdir / "TL-01.md"))
    assert "excluded by exclude.exempt (exempt)" in text
    assert "Largest leave-one-out delta:" in text


def test_explain_unknown_section_is_an_error(formdir, capsys):
    code, _, err = run(capsys, "explain", str(formdir / "TL-01.md"), "--section", "Nope")
    assert code == 2
    assert "no section named 'Nope'" in err


def test_compare_names_the_largest_mover(formdir, capsys):
    _, ms, _ = run(capsys, "compare", str(formdir / "MS-02.md"))
    assert "Largest mover: sentence.terminators" in ms
    _, dn, _ = run(capsys, "compare", str(formdir / "DN-01.md"))
    assert "Largest mover: word.hyphenated" in dn


def test_compare_many_prints_one_row_per_form(formdir, capsys):
    files = [str(p) for p in sorted(formdir.glob("*.md"))]
    _, text, _ = run(capsys, "compare", *files)
    assert "MS-02 53.49 PASS 42.09 FAIL sentence.terminators" in text
    assert "DN-01 33.98 FAIL 54.07 PASS word.hyphenated" in text
    assert text.count(" PASS") + text.count(" FAIL") == 24


def test_plan_reports_reached_and_writes_the_rewritten_form(formdir, tmp_path, capsys):
    out = tmp_path / "TL-02.fixed.md"
    code, text, _ = run(capsys, "plan", str(formdir / "TL-02.md"), "--apply", str(out))
    assert code == 0
    assert "Result: reached" in text
    assert "recount from scratch" in text
    again = run(capsys, "score", str(out), "--threshold", "45")
    assert again[0] == 0
    assert parse_markdown(out.read_text(encoding="utf-8")).sections


def test_plan_rejects_docx_output_for_a_markdown_form(formdir, tmp_path, capsys):
    out = tmp_path / "TL-02.fixed.docx"
    code, text, err = run(capsys, "plan", str(formdir / "TL-02.md"), "--apply", str(out))
    assert code == 2
    assert "cannot write TL-02.fixed.docx" in err
    assert not out.exists()
    assert "Wrote" not in text


def test_plan_exit_code_is_one_when_infeasible(formdir, capsys):
    code, text, _ = run(capsys, "plan", str(formdir / "DN-04.md"))
    assert code == 1
    assert "Result: infeasible" in text


def test_missing_file_and_bad_profile_exit_2(formdir, capsys):
    code, _, err = run(capsys, "score", str(formdir / "absent.md"))
    assert code == 2 and "no such file" in err
    code, _, err = run(capsys, "score", str(formdir / "TL-01.md"), "--profile", "lenient")
    assert code == 2 and "unknown profile" in err

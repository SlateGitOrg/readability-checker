from __future__ import annotations

import pytest

from readability_checker.profiles import (
    RULE_IDS,
    ProfileError,
    load_profile,
    parse_profile,
)


def test_both_profiles_define_every_rule_with_a_description(statute, generic):
    for profile in (statute, generic):
        assert tuple(rule.id for rule in profile.rules) == RULE_IDS
        assert all(rule.description for rule in profile.rules)


def test_statute_terminators_include_semicolon_and_colon(statute, generic):
    assert statute.text("sentence.terminators") == ".?!;:"
    assert generic.text("sentence.terminators") == ".?!"


def test_differing_rules_between_profiles(statute, generic):
    assert statute.differing_rules(generic) == (
        "sentence.terminators",
        "sentence.protect-numbers",
        "sentence.protect-abbreviations",
        "sentence.protect-list-markers",
        "word.hyphenated",
        "word.number-letter-groups",
        "syllable.numbers-symbols-one",
        "exclude.headings",
        "exclude.captions",
        "exclude.exempt",
    )


def test_with_rule_changes_one_rule_only(statute):
    changed = statute.with_rule("exclude.headings", False)
    assert changed.flag("exclude.headings") is False
    assert statute.flag("exclude.headings") is True
    assert statute.differing_rules(changed) == ("exclude.headings",)


def test_load_profile_from_a_toml_path(workdir, statute):
    path = workdir / "mine.toml"
    lines = ['name = "mine"']
    for rule in statute.rules:
        value = str(rule.value).lower() if isinstance(rule.value, bool) else f'"{rule.value}"'
        lines += ["[[rule]]", f'id = "{rule.id}"', f"value = {value}"]
    path.write_text("\n".join(lines), encoding="utf-8")
    loaded = load_profile(str(path))
    assert loaded.name == "mine"
    assert loaded.differing_rules(statute) == ()


def test_unknown_profile_name_is_an_error():
    with pytest.raises(ProfileError, match="unknown profile"):
        load_profile("lenient")


def test_unknown_rule_id_is_rejected():
    text = 'name = "x"\n[[rule]]\nid = "word.magic"\nvalue = true\n'
    with pytest.raises(ProfileError, match="unknown rule id"):
        parse_profile(text)


def test_missing_rules_are_listed():
    text = 'name = "x"\n[[rule]]\nid = "exclude.headings"\nvalue = true\n'
    with pytest.raises(ProfileError, match="missing rules"):
        parse_profile(text)


def test_invalid_toml_is_reported():
    with pytest.raises(ProfileError, match="invalid TOML"):
        parse_profile("name = ")


def test_flag_on_a_text_rule_is_an_error(statute):
    with pytest.raises(ProfileError, match="not a flag"):
        statute.flag("sentence.terminators")

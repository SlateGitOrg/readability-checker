"""Counting-rule profiles loaded from TOML files shipped inside the package."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

RuleValue = bool | str

RULE_IDS: tuple[str, ...] = (
    "sentence.terminators",
    "sentence.protect-numbers",
    "sentence.protect-abbreviations",
    "sentence.protect-list-markers",
    "word.hyphenated",
    "word.number-letter-groups",
    "word.contractions",
    "syllable.numbers-symbols-one",
    "exclude.headings",
    "exclude.captions",
    "exclude.exempt",
)

# Rule ids that record fixed counting conventions shared by every profile.
IMPLICIT_RULE_IDS: tuple[str, ...] = ("sentence.block-end", "word.whitespace")

BUILTIN_PROFILES: tuple[str, ...] = ("statute", "generic")


class ProfileError(ValueError):
    """Raised when a profile file is malformed or names an unknown profile."""


@dataclass(frozen=True)
class Rule:
    id: str
    value: RuleValue
    description: str


@dataclass(frozen=True)
class Profile:
    name: str
    description: str
    rules: tuple[Rule, ...]

    def rule(self, rule_id: str) -> Rule:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        raise ProfileError(f"profile {self.name!r} has no rule {rule_id!r}")

    def value(self, rule_id: str) -> RuleValue:
        return self.rule(rule_id).value

    def flag(self, rule_id: str) -> bool:
        value = self.value(rule_id)
        if not isinstance(value, bool):
            raise ProfileError(f"rule {rule_id!r} is not a flag")
        return value

    def text(self, rule_id: str) -> str:
        value = self.value(rule_id)
        if not isinstance(value, str):
            raise ProfileError(f"rule {rule_id!r} is not a text rule")
        return value

    def with_rule(self, rule_id: str, value: RuleValue) -> Profile:
        """Return a copy with one rule's value replaced."""
        self.rule(rule_id)
        rules = tuple(
            Rule(r.id, value, r.description) if r.id == rule_id else r for r in self.rules
        )
        return Profile(self.name, self.description, rules)

    def differing_rules(self, other: Profile) -> tuple[str, ...]:
        """Rule ids whose values differ between this profile and ``other``."""
        return tuple(rid for rid in RULE_IDS if self.value(rid) != other.value(rid))


def parse_profile(text: str, source: str = "profile") -> Profile:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ProfileError(f"{source}: invalid TOML: {exc}") from exc
    name = data.get("name")
    if not isinstance(name, str) or not name:
        raise ProfileError(f"{source}: missing profile name")
    rules: list[Rule] = []
    seen: set[str] = set()
    for entry in data.get("rule", []):
        rule_id = entry.get("id")
        if rule_id not in RULE_IDS:
            raise ProfileError(f"{source}: unknown rule id {rule_id!r}")
        if rule_id in seen:
            raise ProfileError(f"{source}: duplicate rule id {rule_id!r}")
        value = entry.get("value")
        if not isinstance(value, bool | str):
            raise ProfileError(f"{source}: rule {rule_id!r} needs a boolean or string value")
        seen.add(rule_id)
        rules.append(Rule(rule_id, value, str(entry.get("description", ""))))
    missing = [rid for rid in RULE_IDS if rid not in seen]
    if missing:
        raise ProfileError(f"{source}: missing rules {', '.join(missing)}")
    rules.sort(key=lambda r: RULE_IDS.index(r.id))
    return Profile(name, str(data.get("description", "")), tuple(rules))


def load_profile(name_or_path: str) -> Profile:
    """Load a built-in profile by name, or a TOML profile from a file path."""
    if name_or_path in BUILTIN_PROFILES:
        text = (
            resources.files("readability_checker")
            .joinpath("profiles", f"{name_or_path}.toml")
            .read_text(encoding="utf-8")
        )
        return parse_profile(text, f"{name_or_path}.toml")
    path = Path(name_or_path)
    if path.suffix == ".toml" and path.is_file():
        return parse_profile(path.read_text(encoding="utf-8"), str(path))
    raise ProfileError(
        f"unknown profile {name_or_path!r}; use one of {', '.join(BUILTIN_PROFILES)} "
        "or a path to a .toml file"
    )

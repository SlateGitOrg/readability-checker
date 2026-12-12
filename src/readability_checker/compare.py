"""Compare two counting profiles and isolate the effect of each rule that differs."""

from __future__ import annotations

from dataclasses import dataclass

from readability_checker.count import count_document
from readability_checker.profiles import Profile, RuleValue
from readability_checker.score import DocumentScore, score_document
from readability_checker.segment import Document


@dataclass(frozen=True)
class RuleReversal:
    """Score of the base profile when one rule alone takes the other profile's value."""

    rule_id: str
    base_value: RuleValue
    other_value: RuleValue
    score: float
    delta: float


@dataclass(frozen=True)
class Comparison:
    base: Profile
    other: Profile
    base_score: DocumentScore
    other_score: DocumentScore
    reversals: tuple[RuleReversal, ...]

    @property
    def top(self) -> RuleReversal | None:
        """The reversal that moves the score most (first in rule order on a tie)."""
        return self.reversals[0] if self.reversals else None


def compare_document(document: Document, base: Profile, other: Profile) -> Comparison:
    """Score ``document`` under both profiles and revert each differing rule on its own."""
    base_score = score_document(count_document(document, base))
    other_score = score_document(count_document(document, other))
    reversals: list[RuleReversal] = []
    for rule_id in base.differing_rules(other):
        variant = base.with_rule(rule_id, other.value(rule_id))
        score = score_document(count_document(document, variant)).score
        reversals.append(
            RuleReversal(
                rule_id, base.value(rule_id), other.value(rule_id), score, score - base_score.score
            )
        )
    order = {rid: i for i, rid in enumerate(base.differing_rules(other))}
    reversals.sort(key=lambda r: (-abs(r.delta), order[r.rule_id]))
    return Comparison(base, other, base_score, other_score, tuple(reversals))

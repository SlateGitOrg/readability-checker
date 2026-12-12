"""Flesch Reading Ease on pooled counts, with per-section attribution.

``206.835 - 1.015 * (W / S) - 84.6 * (Sy / W)`` is computed from totals (a ratio of sums).
The mean of section scores is only computed to warn when it disagrees with the pooled verdict.
"""

from __future__ import annotations

from dataclasses import dataclass

from readability_checker.count import Counts, DocumentCount

DEFAULT_THRESHOLD = 45.0


class ScoreError(ValueError):
    """Raised when a score is requested for text with no words or no sentences."""


def flesch(counts: Counts) -> float:
    """Flesch Reading Ease for pooled ``counts``."""
    if counts.words <= 0 or counts.sentences <= 0:
        raise ScoreError("cannot score text without any words or sentences")
    return (
        206.835
        - 1.015 * (counts.words / counts.sentences)
        - 84.6 * (counts.syllables / counts.words)
    )


def try_flesch(counts: Counts) -> float | None:
    """Like ``flesch`` but ``None`` when there is nothing to score."""
    if counts.words <= 0 or counts.sentences <= 0:
        return None
    return flesch(counts)


@dataclass(frozen=True)
class SectionScore:
    name: str
    counts: Counts
    score: float | None
    without: float | None
    delta: float | None

    @property
    def scored(self) -> bool:
        return self.score is not None


@dataclass(frozen=True)
class DocumentScore:
    counts: Counts
    score: float
    sections: tuple[SectionScore, ...]
    mean_of_sections: float | None

    def passes(self, threshold: float) -> bool:
        return self.score >= threshold

    def verdict(self, threshold: float) -> str:
        return "PASS" if self.passes(threshold) else "FAIL"

    def mean_disagrees(self, threshold: float) -> bool:
        """True when the mean of section scores would give the opposite verdict."""
        if self.mean_of_sections is None:
            return False
        return (self.mean_of_sections >= threshold) != self.passes(threshold)

    def warning(self, threshold: float) -> str | None:
        if not self.mean_disagrees(threshold) or self.mean_of_sections is None:
            return None
        mean_verdict = "PASS" if self.mean_of_sections >= threshold else "FAIL"
        return (
            f"The mean of section scores ({self.mean_of_sections:.2f}) would give {mean_verdict} "
            f"but the pooled score ({self.score:.2f}) gives {self.verdict(threshold)}. "
            "The pooled score is the certified figure."
        )

    def largest_drag(self) -> SectionScore | None:
        """Section whose removal moves the pooled score most (by absolute delta)."""
        ranked = rank_by_delta(self.sections)
        return ranked[0] if ranked else None


def rank_by_delta(sections: tuple[SectionScore, ...]) -> list[SectionScore]:
    """Sections with a defined delta, largest absolute delta first (name breaks ties)."""
    with_delta = [s for s in sections if s.delta is not None]
    return sorted(with_delta, key=lambda s: (-abs(s.delta or 0.0), s.name))


def score_document(counted: DocumentCount) -> DocumentScore:
    """Score a counted document: pooled score, per-section scores and leave-one-out deltas."""
    total = counted.counts
    pooled = flesch(total)
    sections: list[SectionScore] = []
    section_scores: list[float] = []
    for section in counted.sections:
        counts = section.counts
        own = try_flesch(counts)
        if own is not None:
            section_scores.append(own)
        remaining = total - counts
        without = try_flesch(remaining) if counts != Counts() else pooled
        delta = None if without is None else without - pooled
        sections.append(SectionScore(section.name, counts, own, without, delta))
    mean = sum(section_scores) / len(section_scores) if section_scores else None
    return DocumentScore(total, pooled, tuple(sections), mean)

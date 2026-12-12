"""Greedy rewrite planner: sentence splits and plain-language substitutions, re-scored exactly.

Every candidate edit is applied to one paragraph, that paragraph is recounted from scratch and
the pooled counts are adjusted by the difference, so each step's score is exact. The planner
never edits exempt text, headings, captions, quoted text or terms defined in a Definitions
section, and ends with a recount of the whole edited document.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources

from readability_checker.count import Counts, count_document, count_text, sentence_spans
from readability_checker.profiles import Profile
from readability_checker.score import flesch, score_document
from readability_checker.segment import Document

MIN_HALF_WORDS = 4
TOLERANCE = 1e-9
_SPLIT_CONNECTORS = (", and ", ", but ", ", or ", ", which ")
_WHICH_VERBS = frozenset(
    {
        "is",
        "are",
        "was",
        "were",
        "will",
        "may",
        "can",
        "shall",
        "must",
        "does",
        "do",
        "has",
        "have",
        "applies",
        "means",
        "includes",
        "covers",
        "pays",
        "states",
        "begins",
        "ends",
        "remains",
        "continues",
        "appears",
        "allows",
        "requires",
        "needs",
        "lists",
        "describes",
    }
)
_QUOTE_PAIRS = (('"', '"'), ("“", "”"))
_DEFINED_TERM = re.compile(r"[\"“]([^\"“”]{2,60})[\"”]")


class PlanError(RuntimeError):
    """Raised when a plan's predicted score fails the from-scratch recount."""


@dataclass(frozen=True)
class Edit:
    """One applied edit with the exact pooled score after it."""

    step: int
    section: str
    kind: str
    before: str
    after: str
    score_after: float


@dataclass(frozen=True)
class Plan:
    status: str
    threshold: float
    initial_score: float
    predicted_score: float
    verified_score: float
    edits: tuple[Edit, ...]
    document: Document = field(repr=False)

    @property
    def reached(self) -> bool:
        return self.status in ("already-passing", "reached")


@dataclass(frozen=True)
class _Candidate:
    start: int
    end: int
    kind: str
    replacement: str
    order: tuple[int, int, str]
    pivot: int


@lru_cache(maxsize=1)
def load_substitutions() -> tuple[tuple[str, str], ...]:
    """The committed plain-language list as (phrase, replacement), longest phrase first."""
    text = (
        resources.files("readability_checker")
        .joinpath("data", "substitutions.tsv")
        .read_text(encoding="utf-8")
    )
    pairs: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        phrase, replacement = line.split("\t")
        pairs.append((phrase.strip(), replacement.strip()))
    pairs.sort(key=lambda pair: (-len(pair[0]), pair[0]))
    return tuple(pairs)


@lru_cache(maxsize=1)
def _substitution_pattern() -> re.Pattern[str]:
    alternatives = "|".join(re.escape(p).replace(r"\ ", r"\s+") for p, _ in load_substitutions())
    return re.compile(rf"(?<![\w'’-])(?:{alternatives})(?![\w'’-])", re.IGNORECASE)


def _normalise(phrase: str) -> str:
    return " ".join(phrase.lower().split())


def defined_terms(document: Document) -> frozenset[str]:
    """Quoted terms in sections named Definitions."""
    terms: set[str] = set()
    for section in document.sections:
        if section.name.strip().lower() not in ("definitions", "definition"):
            continue
        for block in section.blocks:
            if block.kind == "paragraph":
                terms.update(m.group(1).strip() for m in _DEFINED_TERM.finditer(block.text))
    return frozenset(terms)


def quoted_spans(text: str) -> list[tuple[int, int]]:
    """Character spans (quotes included) of quoted text."""
    spans: list[tuple[int, int]] = []
    for opener, closer in _QUOTE_PAIRS:
        position = 0
        while True:
            start = text.find(opener, position)
            if start < 0:
                break
            end = text.find(closer, start + 1)
            if end < 0:
                break
            spans.append((start, end + 1))
            position = end + 1
    return spans


def protected_spans(text: str, terms: frozenset[str]) -> list[tuple[int, int]]:
    """Quoted text plus every use of a defined term, matched without regard to case."""
    spans = quoted_spans(text)
    for term in terms:
        for match in re.finditer(re.escape(term), text, re.IGNORECASE):
            spans.append((match.start(), match.end()))
    return spans


def _overlaps(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(start < s_end and s_start < end for s_start, s_end in spans)


def _capitalise_like(original: str, replacement: str) -> str:
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


_LOWERABLE = frozenset({"The", "We", "You", "Your", "A", "An", "Any", "This", "It", "Each"})


def _lower_first(text: str) -> str:
    """Lower-case a leading common word so ``But the owner`` reads naturally."""
    first = text.split(" ", 1)[0]
    return text[:1].lower() + text[1:] if first in _LOWERABLE else text


def _word_total(text: str, profile: Profile) -> int:
    return count_text(text, profile).counts.words


def _split_candidates(
    text: str, profile: Profile, protected: list[tuple[int, int]]
) -> list[_Candidate]:
    found: list[_Candidate] = []
    spans, _ = sentence_spans(text, profile)
    for s_start, s_end, _rules in spans:
        sentence = text[s_start:s_end]
        for connector in _SPLIT_CONNECTORS:
            offset = 0
            while True:
                at = sentence.find(connector, offset)
                if at < 0:
                    break
                offset = at + 1
                start = s_start + at
                end = start + len(connector)
                rest = text[end:s_end]
                if connector == ", which ":
                    first = rest.split(" ", 1)[0].lower().strip(",.;:")
                    if first not in _WHICH_VERBS:
                        continue
                if _overlaps(start, end, protected):
                    continue
                if connector != ", which " and _overlaps(end, end + 1, protected):
                    # The split re-cases the first letter after the connector.
                    continue
                left = text[s_start:start]
                if _word_total(left, profile) < MIN_HALF_WORDS:
                    continue
                if _word_total(rest, profile) < MIN_HALF_WORDS:
                    continue
                lead = {", and ": "", ", but ": "But ", ", or ": "Or ", ", which ": "This "}[
                    connector
                ]
                tail = rest
                if connector in (", but ", ", or "):
                    tail = _lower_first(rest)
                elif connector == ", and ":
                    tail = rest[:1].upper() + rest[1:]
                found.append(
                    _Candidate(start, s_end, "split", f". {lead}{tail}", (start, 0, connector), end)
                )
    return found


def _substitution_candidates(text: str, protected: list[tuple[int, int]]) -> list[_Candidate]:
    table = {_normalise(p): r for p, r in load_substitutions()}
    found: list[_Candidate] = []
    for match in _substitution_pattern().finditer(text):
        if _overlaps(match.start(), match.end(), protected):
            continue
        original = match.group(0)
        replacement = _capitalise_like(original, table[_normalise(original)])
        found.append(
            _Candidate(
                match.start(),
                match.end(),
                "replace",
                replacement,
                (match.start(), 1, original),
                match.end(),
            )
        )
    return found


def _candidates(text: str, profile: Profile, terms: frozenset[str]) -> list[_Candidate]:
    protected = protected_spans(text, terms)
    found = _split_candidates(text, profile, protected)
    found.extend(_substitution_candidates(text, protected))
    return found


def _apply(text: str, candidate: _Candidate) -> str:
    return text[: candidate.start] + candidate.replacement + text[candidate.end :]


def _context(text: str, candidate: _Candidate) -> tuple[str, str]:
    """The changed region before and after, widened to nearby whole words."""
    after_text = _apply(text, candidate)
    delta = len(after_text) - len(text)
    if candidate.kind == "replace":
        return text[candidate.start : candidate.end], after_text[
            candidate.start : candidate.end + delta
        ]
    left = text.rfind(" ", 0, max(candidate.start - 24, 0)) + 1
    right = text.find(" ", min(candidate.pivot + 24, len(text)))
    right = len(text) if right < 0 else right
    return text[left:right].strip(), after_text[left : right + delta].strip()


def _block_total(text: str, profile: Profile) -> Counts:
    return count_text(text, profile).counts


def plan_rewrite(document: Document, profile: Profile, threshold: float) -> Plan:
    """Greedily apply edits until the pooled score reaches ``threshold`` or none helps."""
    counted = count_document(document, profile)
    total = counted.counts
    initial = flesch(total)
    terms = defined_terms(document)

    texts: dict[tuple[int, int], str] = {}
    block_counts: dict[tuple[int, int], Counts] = {}
    options: dict[tuple[int, int], list[tuple[_Candidate, Counts]]] = {}

    def refresh(key: tuple[int, int]) -> None:
        text = texts[key]
        found: list[tuple[_Candidate, Counts]] = []
        for candidate in _candidates(text, profile, terms):
            found.append((candidate, _block_total(_apply(text, candidate), profile)))
        options[key] = found

    for si, bi, block in document.iter_blocks():
        if block.kind != "paragraph":
            continue
        key = (si, bi)
        texts[key] = block.text
        block_counts[key] = counted.sections[si].blocks[bi].counts
        refresh(key)

    edits: list[Edit] = []
    current = initial
    working = document
    while current < threshold:
        best: tuple[float, tuple[int, int], tuple[int, int, str], _Candidate, Counts] | None = None
        for key in sorted(options):
            for candidate, new_counts in options[key]:
                pooled = total - block_counts[key] + new_counts
                if pooled.words <= 0 or pooled.sentences <= 0:
                    continue
                score = flesch(pooled)
                if score <= current + 1e-12:
                    continue
                rank = (-score, key, candidate.order)
                if best is None or rank < (-best[0], best[1], best[2]):
                    best = (score, key, candidate.order, candidate, new_counts)
        if best is None:
            break
        score, key, _order, candidate, new_counts = best
        before, after = _context(texts[key], candidate)
        new_text = _apply(texts[key], candidate)
        total = total - block_counts[key] + new_counts
        block_counts[key] = new_counts
        texts[key] = new_text
        working = working.with_block_text(key[0], key[1], new_text)
        current = flesch(total)
        edits.append(
            Edit(
                len(edits) + 1,
                document.sections[key[0]].name,
                candidate.kind,
                before,
                after,
                current,
            )
        )
        refresh(key)

    verified = score_document(count_document(working, profile)).score
    if abs(verified - current) > TOLERANCE:
        raise PlanError(f"predicted {current!r} but recount gives {verified!r}")
    if current >= threshold:
        status = "already-passing" if not edits else "reached"
    else:
        status = "infeasible"
    return Plan(status, threshold, initial, current, verified, tuple(edits), working)

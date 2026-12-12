"""Profile-driven tokeniser: words, sentences and syllables, each tied to the rules that fired."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from typing import NamedTuple

from readability_checker.profiles import Profile
from readability_checker.segment import Block, Document
from readability_checker.syllables import count_syllables

# Always protected: titles and Latin shorthand that are almost never the last word of a sentence.
ABBREVIATIONS = frozenset({"e.g", "i.e", "mr", "mrs", "ms", "dr", "vs", "u.s", "approx"})
# Ordinary words and business or reference abbreviations ("no", "st", "ref", "sec"): protected
# only when the next non-space character is lowercase or a digit ("No. 5", "Fig. 3", "Inc. and").
# Before a capital letter, or at the end of the text, the full stop ends the sentence
# ("You may say no. We will pay").
SOFT_ABBREVIATIONS = frozenset(
    {
        "inc",
        "co",
        "corp",
        "ltd",
        "no",
        "nos",
        "st",
        "sec",
        "secs",
        "para",
        "dept",
        "est",
        "fig",
        "ref",
    }
)

_CLOSERS = "\"')]”’"
_EDGE = ".,;:!?\"'()[]{}<>*_`“”‘’…-"
_SYMBOLS = "&%§$@#+="
_DASHES = re.compile("[—–]+")
_LIST_MARKER = re.compile(r"^\(?(?:\d{1,3}|[A-Za-z]|[ivxlcdm]{1,6})\)?\.$")
_ACRONYM = re.compile(r"^(?:[A-Z]{2,5}|(?:[A-Za-z]\.)+[A-Za-z])$")

BASE_WORD_RULE = "word.whitespace"
BLOCK_END_RULE = "sentence.block-end"


class Counts(NamedTuple):
    """Pooled counts; adding two ``Counts`` pools them (a ratio of sums, never a mean)."""

    words: int = 0
    sentences: int = 0
    syllables: int = 0

    def __add__(self, other: object) -> Counts:  # type: ignore[override]
        if not isinstance(other, Counts):
            return NotImplemented
        return Counts(
            self.words + other.words,
            self.sentences + other.sentences,
            self.syllables + other.syllables,
        )

    def __sub__(self, other: Counts) -> Counts:
        return Counts(
            self.words - other.words,
            self.sentences - other.sentences,
            self.syllables - other.syllables,
        )


@dataclass(frozen=True)
class Word:
    text: str
    syllables: int
    rules: tuple[str, ...]


@dataclass(frozen=True)
class Sentence:
    start: int
    end: int
    text: str
    words: tuple[Word, ...]
    rules: tuple[str, ...]

    @property
    def syllables(self) -> int:
        return sum(word.syllables for word in self.words)


@dataclass(frozen=True)
class BlockCount:
    sentences: tuple[Sentence, ...]
    protections: dict[str, int] = field(default_factory=dict)

    @property
    def counts(self) -> Counts:
        words = sum(len(s.words) for s in self.sentences)
        syllables = sum(s.syllables for s in self.sentences)
        return Counts(words, len(self.sentences), syllables)

    def rule_hits(self) -> Counter[str]:
        hits: Counter[str] = Counter()
        for sentence in self.sentences:
            hits.update(sentence.rules)
            for word in sentence.words:
                hits.update(word.rules)
        hits.update(self.protections)
        return hits


@dataclass(frozen=True)
class BlockResult:
    section: int
    block: int
    kind: str
    text: str
    excluded_by: str | None
    count: BlockCount | None

    @property
    def counts(self) -> Counts:
        return self.count.counts if self.count is not None else Counts()


@dataclass(frozen=True)
class SectionCount:
    name: str
    blocks: tuple[BlockResult, ...]

    @property
    def counts(self) -> Counts:
        total = Counts()
        for block in self.blocks:
            total = total + block.counts
        return total

    def rule_hits(self) -> Counter[str]:
        hits: Counter[str] = Counter()
        for block in self.blocks:
            if block.excluded_by:
                hits[block.excluded_by] += 1
            elif block.count is not None:
                hits.update(block.count.rule_hits())
        return hits


@dataclass(frozen=True)
class DocumentCount:
    profile: Profile
    sections: tuple[SectionCount, ...]

    @property
    def counts(self) -> Counts:
        total = Counts()
        for section in self.sections:
            total = total + section.counts
        return total

    def rule_hits(self) -> Counter[str]:
        hits: Counter[str] = Counter()
        for section in self.sections:
            hits.update(section.rule_hits())
        return hits


def _token_bounds(text: str, index: int) -> tuple[int, int]:
    start = index
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    end = index
    while end < len(text) and not text[end].isspace():
        end += 1
    return start, end


def _is_abbreviation(token: str, text: str, token_end: int) -> bool:
    cleaned = token.strip("(\"'“‘[").rstrip(".,;:)\"'”’]").lower()
    if cleaned in ABBREVIATIONS:
        return True
    if cleaned not in SOFT_ABBREVIATIONS:
        return False
    rest = text[token_end:].lstrip(" \t\r\n\"'“‘([")
    return bool(rest) and (rest[0].islower() or rest[0].isdigit())


def sentence_spans(
    text: str, profile: Profile
) -> tuple[list[tuple[int, int, tuple[str, ...]]], Counter[str]]:
    """Split ``text`` into sentence spans under ``profile``.

    Returns ``(start, end, rule_ids)`` per span plus a count of terminators that a protection
    rule kept from ending a sentence. Spans without any word are dropped by the caller.
    """
    terminators = profile.text("sentence.terminators")
    protect_numbers = profile.flag("sentence.protect-numbers")
    protect_abbrev = profile.flag("sentence.protect-abbreviations")
    protect_markers = profile.flag("sentence.protect-list-markers")
    spans: list[tuple[int, int, tuple[str, ...]]] = []
    protections: Counter[str] = Counter()
    start = 0
    i = 0
    n = len(text)
    while i < n:
        char = text[i]
        if char not in terminators:
            i += 1
            continue
        if protect_numbers and 0 < i < n - 1 and text[i - 1].isalnum() and text[i + 1].isalnum():
            protections["sentence.protect-numbers"] += 1
            i += 1
            continue
        if char == ".":
            token_start, token_end = _token_bounds(text, i)
            token = text[token_start:token_end]
            if protect_abbrev and _is_abbreviation(token, text, token_end):
                protections["sentence.protect-abbreviations"] += 1
                i += 1
                continue
            if (
                protect_markers
                and token_end - 1 == i
                and _LIST_MARKER.match(token)
                and not text[start:token_start].strip()
            ):
                protections["sentence.protect-list-markers"] += 1
                i += 1
                continue
        j = i + 1
        while j < n and (text[j] in terminators or text[j] in _CLOSERS):
            j += 1
        spans.append((start, j, ("sentence.terminators",)))
        start = j
        i = j
    if start < n:
        spans.append((start, n, (BLOCK_END_RULE,)))
    return spans, protections


def _part_syllables(part: str, numbers_one: bool) -> int:
    if any(ch.isdigit() for ch in part):
        return 1 if numbers_one else count_syllables(part)
    if _ACRONYM.match(part):
        return 1 if numbers_one else count_syllables(part)
    return count_syllables(part)


def _is_wordlike(token: str) -> bool:
    return any(ch.isalnum() or ch in _SYMBOLS for ch in token)


def tokenize_words(text: str, profile: Profile) -> list[Word]:
    """Split sentence text into words under ``profile``."""
    return list(_tokenize(text, profile))


@lru_cache(maxsize=200_000)
def _tokenize(text: str, profile: Profile) -> tuple[Word, ...]:
    hyphen_single = profile.text("word.hyphenated") == "single"
    digit_groups = profile.flag("word.number-letter-groups")
    contractions_single = profile.text("word.contractions") == "single"
    numbers_one = profile.flag("syllable.numbers-symbols-one")
    words: list[Word] = []
    for raw in text.split():
        for piece in _DASHES.split(raw):
            token = (
                piece.strip(_EDGE) if not piece.startswith(tuple(_SYMBOLS)) else piece.rstrip(_EDGE)
            )
            token = token.replace("’", "'")
            if not token or not _is_wordlike(token):
                continue
            has_digit = any(ch.isdigit() for ch in token)
            if "-" in token and token.strip("-"):
                parts = [p for p in token.split("-") if p]
                single = digit_groups if has_digit else hyphen_single
                rule = "word.number-letter-groups" if has_digit else "word.hyphenated"
                if len(parts) > 1:
                    if single:
                        syllables = sum(_part_syllables(p, numbers_one) for p in parts)
                        words.append(Word(token, syllables, (BASE_WORD_RULE, rule)))
                    else:
                        for part in parts:
                            syllables = _part_syllables(part, numbers_one)
                            words.append(Word(part, syllables, (BASE_WORD_RULE, rule)))
                    continue
                token = parts[0]
            if has_digit:
                words.append(
                    Word(
                        token,
                        _part_syllables(token, numbers_one),
                        (
                            BASE_WORD_RULE,
                            "word.number-letter-groups",
                            "syllable.numbers-symbols-one",
                        ),
                    )
                )
            elif "'" in token:
                if contractions_single:
                    words.append(
                        Word(token, count_syllables(token), (BASE_WORD_RULE, "word.contractions"))
                    )
                else:
                    for part in (p for p in token.split("'") if p):
                        words.append(
                            Word(part, count_syllables(part), (BASE_WORD_RULE, "word.contractions"))
                        )
            elif _ACRONYM.match(token) or not any(ch.isalpha() for ch in token):
                words.append(
                    Word(
                        token,
                        _part_syllables(token, numbers_one)
                        if token.isalpha() or not numbers_one
                        else 1,
                        (BASE_WORD_RULE, "syllable.numbers-symbols-one"),
                    )
                )
            else:
                words.append(Word(token, count_syllables(token), (BASE_WORD_RULE,)))
    return tuple(words)


def count_text(text: str, profile: Profile) -> BlockCount:
    """Count one paragraph of text. A paragraph end always ends a sentence."""
    spans, protections = sentence_spans(text, profile)
    sentences: list[Sentence] = []
    for start, end, rules in spans:
        words = tokenize_words(text[start:end], profile)
        if words:
            sentences.append(Sentence(start, end, text[start:end].strip(), tuple(words), rules))
    return BlockCount(tuple(sentences), dict(protections))


_EXCLUSION_RULE = {
    "heading": "exclude.headings",
    "caption": "exclude.captions",
    "exempt": "exclude.exempt",
}


def exclusion_for(block: Block, profile: Profile) -> str | None:
    """Return the id of the exclusion rule that removes ``block`` from the count, if any."""
    rule_id = _EXCLUSION_RULE.get(block.kind)
    if rule_id and profile.flag(rule_id):
        return rule_id
    return None


def count_block(block: Block, profile: Profile, section: int = 0, index: int = 0) -> BlockResult:
    excluded = exclusion_for(block, profile)
    if excluded:
        return BlockResult(section, index, block.kind, block.text, excluded, None)
    return BlockResult(
        section, index, block.kind, block.text, None, count_text(block.text, profile)
    )


def count_document(document: Document, profile: Profile) -> DocumentCount:
    """Count every section of ``document`` under ``profile``."""
    sections: list[SectionCount] = []
    for si, section in enumerate(document.sections):
        blocks = tuple(count_block(b, profile, si, bi) for bi, b in enumerate(section.blocks))
        sections.append(SectionCount(section.name, blocks))
    return DocumentCount(profile, tuple(sections))


def rough_word_count(text: str) -> int:
    """Whitespace tokens that contain a letter or digit (profile-independent)."""
    return sum(1 for token in text.split() if any(ch.isalnum() for ch in token))

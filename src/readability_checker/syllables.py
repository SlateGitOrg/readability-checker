"""Heuristic English syllable counter tuned for insurance vocabulary.

The counter works on vowel groups (``y`` is a vowel after a consonant) and corrects them with
the usual endings (silent ``e``, ``-le``, ``-es``, ``-ed``), vowel hiatus (``ia``, ``io``,
``iu``, ``ua``, ``eo``) with the ``-tion`` / ``-sion`` / ``-cious`` family of exceptions, a
list of common prefixes that end in a vowel, and a small table of exceptions.
"""

from __future__ import annotations

import re
from functools import lru_cache

_VOWELS = "aeiou"
_SIBILANT_ENDINGS = ("s", "x", "z", "ch", "sh", "c", "g")
_NON_ALPHA = re.compile(r"[^a-z']")

# Words the vowel-group rules cannot get right.
EXCEPTIONS: dict[str, int] = {
    "area": 3,
    "idea": 3,
    "being": 2,
    "create": 2,
    "creates": 2,
    "created": 3,
    "creating": 3,
    "creation": 3,
    "business": 2,
    "people": 2,
    "video": 3,
    "theory": 3,
    "quiet": 2,
    "diet": 2,
    "client": 2,
    "clients": 2,
    "science": 2,
    "annuity": 4,
    "annuities": 4,
    "continuity": 5,
    "persuade": 2,
    "lawyer": 2,
    "policyholder": 4,
    "the": 1,
    "doesn": 2,
}

# Prefixes that end in a vowel and are followed by a vowel that opens the stem, so the two
# vowels are separate syllables (re-instate, co-insurance). Matching is on the start of the word.
_PREFIX_HIATUS: tuple[str, ...] = (
    "reinst",
    "reimb",
    "reen",
    "reex",
    "reev",
    "reapp",
    "reass",
    "react",
    "preex",
    "preau",
    "preap",
    "coinsur",
    "cooper",
    "coord",
    "coexist",
    "deact",
)

# Contexts in which a vowel pair is a single syllable although it looks like hiatus.
_NO_HIATUS = {
    "io": (
        "tion",
        "sion",
        "cion",
        "gion",
        "xion",
        "nion",
        "lion",
        "cious",
        "tious",
        "gious",
        "xious",
    ),
    "ia": ("cial", "tial", "cian", "tian", "gian"),
    "eo": ("geon", "peo"),
}
_HIATUS_PAIRS = ("ia", "io", "iu", "ua", "eo")

_E_SUFFIXES = ("ments", "ment", "ness", "less", "ful", "ly")

# Contractions whose "n't" does not add a syllable.
_CONTRACTION_ONE = {"can't", "don't", "won't", "shan't", "ain't", "aren't"}


def _is_vowel(word: str, i: int) -> bool:
    char = word[i]
    if char == "y":
        return i > 0 and word[i - 1] not in _VOWELS
    if char not in _VOWELS:
        return False
    if char == "u" and i > 0:
        if word[i - 1] == "q":
            return False
        if word[i - 1] == "g" and i + 1 < len(word) and word[i + 1] in _VOWELS + "y":
            return False
    return True


def _vowel_groups(word: str) -> list[tuple[int, int]]:
    groups: list[tuple[int, int]] = []
    start = -1
    for i in range(len(word)):
        if _is_vowel(word, i):
            if start < 0:
                start = i
        elif start >= 0:
            groups.append((start, i))
            start = -1
    if start >= 0:
        groups.append((start, len(word)))
    return groups


def _hiatus(word: str, groups: list[tuple[int, int]]) -> int:
    extra = 0
    for start, end in groups:
        group = word[start:end]
        for pair in _HIATUS_PAIRS:
            pos = group.find(pair)
            while pos >= 0:
                absolute = start + pos
                excluded = absolute > 0 and any(
                    word.startswith(sfx, absolute - 1) for sfx in _NO_HIATUS.get(pair, ())
                )
                if not excluded:
                    extra += 1
                pos = group.find(pair, pos + 2)
    if word.endswith(("iety", "ieties")):
        extra += 1
    return extra


def _count_plain(word: str) -> int:
    """Syllables in a lowercase alphabetic word."""
    if word in EXCEPTIONS:
        return EXCEPTIONS[word]
    groups = _vowel_groups(word)
    count = len(groups) + _hiatus(word, groups)
    count += sum(1 for prefix in _PREFIX_HIATUS if word.startswith(prefix))
    n = len(word)
    if n > 2 and count > 1:
        last_is_consonant = not _is_vowel(word, n - 2)
        before_l = n - 3 >= 0 and not _is_vowel(word, n - 3) and word[n - 3] != "l"
        if word.endswith("e") and last_is_consonant:
            if not (word[-2] == "l" and before_l):
                count -= 1
        elif word.endswith("es") and not _is_vowel(word, n - 3):
            stem = word[:-2]
            syllabic_le = word.endswith("les") and n >= 4 and not _is_vowel(word, n - 4)
            syllabic_le = syllabic_le and word[n - 4] != "l"
            if not (stem.endswith(_SIBILANT_ENDINGS) or syllabic_le):
                count -= 1
        elif word.endswith("ed") and not _is_vowel(word, n - 3):
            stem = word[:-2]
            syllabic_led = word.endswith("led") and n >= 4 and not _is_vowel(word, n - 4)
            syllabic_led = syllabic_led and word[n - 4] != "l"
            if not (stem.endswith(("t", "d")) or syllabic_led):
                count -= 1
    count -= _silent_e_before_suffix(word, count)
    return max(count, 1)


def _silent_e_before_suffix(word: str, count: int) -> int:
    """Return 1 when a silent ``e`` precedes ``-ment``, ``-ness``, ``-ly``, ``-ful``, ``-less``."""
    if count < 2:
        return 0
    for suffix in _E_SUFFIXES:
        if not word.endswith(suffix):
            continue
        stem = word[: -len(suffix)]
        if len(stem) < 3 or not stem.endswith("e") or _is_vowel(stem, len(stem) - 2):
            return 0
        syllabic_le = stem.endswith("le") and not _is_vowel(stem, len(stem) - 3)
        return 0 if syllabic_le and stem[-3] != "l" else 1
    return 0


@lru_cache(maxsize=65536)
def count_syllables(word: str) -> int:
    """Return the number of syllables in ``word`` (at least 1).

    Non-letters other than apostrophes are ignored; contractions are counted from their stem
    and suffix.
    """
    cleaned = _NON_ALPHA.sub("", word.lower().replace("’", "'"))
    cleaned = cleaned.strip("'")
    if not cleaned:
        return 1
    if "'" not in cleaned:
        return _count_plain(cleaned)
    stem, _, suffix = cleaned.partition("'")
    if cleaned.endswith("n't"):
        stem = cleaned[:-3]
        base = _count_plain(stem) if stem else 1
        return base if cleaned in _CONTRACTION_ONE else base + 1
    base = _count_plain(stem) if stem else 1
    if suffix == "s" and stem.endswith(_SIBILANT_ENDINGS + ("ce", "se", "ge")):
        return base + 1
    rest = suffix.replace("'", "")
    return base + (_count_plain(rest) if rest not in {"s", "re", "ve", "ll", "d", "m", "t"} else 0)

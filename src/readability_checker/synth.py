"""Seeded generator of synthetic policy forms with planted, recoverable properties.

Twelve forms (term life ``TL``, Medicare-supplement-style ``MS`` and dental ``DN``, four of
each) are assembled from clause templates. Each section has its own sentence-length
distribution and a share of legalese vocabulary. Four forms carry planted cases:

* ``MS-02``: long semicolon-separated benefit lists, so it passes under ``statute`` (each item
  is a sentence) and fails under ``generic`` (the whole list is one sentence).
* ``DN-01``: dense hyphenated compounds, so it passes under ``generic`` (compounds split into
  short words) and fails under ``statute`` (a compound is one long word).
* ``TL-02``: one very long, legalese Claims section and five short plain ones, so the mean of
  section scores clears the threshold while the pooled score does not.
* ``DN-03``: an Exclusions section that is both long and dense, far from the other sections.

Every form also ends its Premiums and Cancellation sections with a short paragraph of plain
sentences carrying decimal numbers, abbreviations, a numbered list marker and contractions, so
the protection and contraction rules fire in the data as well as in the unit tests.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

SECTION_ORDER = ("Definitions", "Coverage", "Exclusions", "Claims", "Premiums", "Cancellation")
DEFAULT_SEED = 7

SUBJECTS_PLAIN = ("We", "You", "The company", "The owner", "Your beneficiary", "The insured")
SUBJECTS_LEGAL = (
    "The insurer",
    "The policyholder",
    "The beneficiary",
    "The claimant",
    "The administrator",
    "The underwriter",
)
MODALS_PLAIN = ("will", "may", "must", "can")
MODALS_LEGAL = ("shall", "may", "will", "shall")
VERBS_PLAIN = (
    "pay",
    "send",
    "keep",
    "give",
    "check",
    "end",
    "start",
    "decide",
    "tell",
    "cover",
    "get",
    "show",
    "repay",
    "choose",
    "change",
)
VERBS_LEGAL = (
    "terminate",
    "commence",
    "utilize",
    "remit",
    "notify",
    "submit",
    "furnish",
    "ascertain",
    "reimburse",
    "indemnify",
    "forfeit",
    "disclose",
    "discontinue",
    "adjudicate",
    "procure",
    "modify",
    "verify",
    "designate",
)
NOUNS_PLAIN = (
    "the claim",
    "the bill",
    "the payment",
    "the form",
    "the notice",
    "the benefit",
    "the fee",
    "the date",
    "proof of loss",
    "the cost",
    "the policy",
    "the balance",
    "a refund",
)
NOUNS_LEGAL = (
    "the beneficiary designation",
    "the contestability period",
    "the reinstatement application",
    "any misrepresentation",
    "the hospitalization expenses",
    "the underwriting determination",
    "the administrative authorization",
    "the indemnification obligation",
    "the remuneration schedule",
    "the aforementioned endorsement",
    "any supplemental coverage",
    "the applicable deductible",
)
QUALIFIERS_PLAIN = (
    "within 30 days",
    "at any time",
    "before the due date",
    "after we get your claim",
    "if you ask us in writing",
    "while this policy is in force",
    "when the form is complete",
    "for each month of cover",
)
QUALIFIERS_LEGAL = (
    "prior to the commencement date",
    "pursuant to the terms herein",
    "in the event that the claim is contested",
    "subsequent to the determination of eligibility",
    "in accordance with applicable regulations",
    "with respect to any pre-existing condition",
    "notwithstanding any prior notification",
    "for the purposes of this provision",
)
WHICH_PLAIN = (
    "which applies to every covered person",
    "which is shown on your schedule page",
    "which includes any rider attached to this policy",
    "which will not change during the term",
)
WHICH_LEGAL = (
    "which constitutes an additional indemnification obligation",
    "which comprises the aforementioned remuneration schedule",
    "which is subject to the applicable contestability provisions",
    "which encompasses any subsequent endorsement or amendment",
)
COMPOUNDS = (
    "out-of-network",
    "non-participating",
    "pre-authorization",
    "in-patient",
    "out-of-pocket",
    "non-forfeiture",
    "co-payment",
    "cost-sharing",
    "pre-certification",
    "non-renewable",
    "day-to-day",
    "long-term",
)
COMPOUND_PHRASES = (
    "{c} charges",
    "{c} providers",
    "{c} care",
    "{c} benefits",
    "the {c} limit",
    "any {c} expense",
    "{c} treatment",
    "{c} services",
)
COMPOUND_QUALIFIERS = (
    "for {c} services",
    "under {c} rules",
    "with {c} providers",
    "because of {c} charges",
    "after any {c} review",
)
LIST_INTROS = {
    "Coverage": ("We pay the following benefits", "The insurer shall indemnify these expenses"),
    "Exclusions": (
        "We do not pay for the following",
        "The insurer shall not reimburse these items",
    ),
    "Claims": ("You must send us these documents", "The claimant shall furnish the following"),
    "Premiums": ("The premium depends on these factors", "The underwriter shall consider these"),
    "Cancellation": (
        "You may cancel for these reasons",
        "The policyholder shall terminate upon these",
    ),
    "Definitions": ("These words have set meanings", "The following terms are defined herein"),
}
LIST_ITEMS_PLAIN = (
    "room and board for each day in the hospital",
    "doctor visits when your plan says they are needed",
    "tests and scans ordered by your doctor",
    "the cost of medicine filled at a pharmacy",
    "care you get at home after a hospital stay",
    "a check sent to your beneficiary",
    "the balance of the loan on the policy",
    "ambulance rides to the nearest hospital",
)
LIST_ITEMS_LEGAL = (
    "hospitalization expenses incurred subsequent to the commencement date",
    "physician consultations deemed medically necessary by the administrator",
    "diagnostic procedures authorized pursuant to the schedule of benefits",
    "pharmaceutical expenses reimbursed in accordance with the formulary",
    "skilled nursing facility confinement following an inpatient admission",
    "supplemental indemnification payable to the designated beneficiary",
    "outstanding indebtedness secured against the cash surrender value",
    "emergency transportation to the nearest qualified institution",
)
DEFINITIONS_PLAIN = (
    ("Policy", "this contract and any pages we add to it"),
    ("Premium", "the money you pay to keep this policy in force"),
    ("Insured", "the person whose life or health this policy covers"),
    ("Claim", "a request that we pay a benefit under this policy"),
    ("Grace Period", "the days after a due date when you can still pay"),
    ("Waiting Period", "the time before a benefit can be paid"),
)
DEFINITIONS_LEGAL = (
    (
        "Commencement Date",
        "the date on which coverage shall commence as stated in the schedule of benefits",
    ),
    (
        "Contestability Period",
        "the interval during which the insurer may ascertain any misrepresentation",
    ),
    (
        "Beneficiary",
        "the person or entity designated to receive any indemnification payable at the death "
        "of the insured",
    ),
    (
        "Medical Necessity",
        "services that a physician determines are required for the diagnosis or treatment "
        "of an illness",
    ),
    (
        "Network Provider",
        "a hospital or physician that has contracted with the insurer to furnish covered services",
    ),
    (
        "Covered Expense",
        "a charge that is eligible for reimbursement subject to the applicable deductible",
    ),
)
NOTICES = {
    "TL": (
        "Notice required by state law. You have ten days after you receive this policy to "
        "return it for a full refund of any premium paid. Read the policy carefully, because "
        "it may not replace other coverage you now own."
    ),
    "MS": (
        "Notice required by state law. This policy is not connected with the federal "
        "government or the Medicare program. Compare the benefits of this policy with other "
        "Medicare supplement policies before you decide to buy."
    ),
    "DN": (
        "Notice required by state law. This dental policy pays only for the services it "
        "lists and does not take the place of a medical plan. Ask the insurer to explain any "
        "limit or waiting period before you sign."
    ),
}
EXTRAS_PREMIUMS = (
    (
        "The rate is 3.5 percent of the premium for each month of cover.",
        "We add 1.5 percent to the premium when you pay by the quarter.",
        "The fee is 2.25 percent of the balance we hold for you.",
    ),
    (
        "Acme Life Inc. will send the bill 30 days before the due date.",
        "The company will tell you, e.g. by mail, when the premium changes.",
        "Dr. Lee will check the form if the insured's age is not clear.",
    ),
)
EXTRAS_CANCELLATION = (
    (
        "1. Send us your request in writing.",
        "2. Give us the date you want the policy to end.",
        "3. Tell us where to send the refund.",
    ),
    (
        "You can't cancel a claim after we pay it.",
        "We won't change the premium during the term.",
        "The insured's request must be signed before we end the policy.",
    ),
)
KIND_TITLES = {
    "TL": "Term Life Insurance Policy",
    "MS": "Medicare Supplement Policy",
    "DN": "Dental Insurance Policy",
}


@dataclass(frozen=True)
class SectionSpec:
    """Target size, sentence-length distribution and vocabulary of one section."""

    words: int
    lengths: tuple[int, int, int]
    legal: float
    style: str = "prose"
    compounds: float = 0.0
    list_rate: float = 0.6


@dataclass(frozen=True)
class FormSpec:
    form_id: str
    kind: str
    sections: dict[str, SectionSpec] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return KIND_TITLES[self.kind]


def _prose(words: int, lengths: tuple[int, int, int], legal: float, compounds: float = 0.0):
    return SectionSpec(words, lengths, legal, "prose", compounds)


def _lists(words: int, lengths: tuple[int, int, int], legal: float, rate: float = 0.6):
    return SectionSpec(words, lengths, legal, "lists", 0.0, rate)


def default_specs() -> tuple[FormSpec, ...]:
    """The twelve form specifications, including the planted cases."""

    def spec(form_id: str, sections: dict[str, SectionSpec]) -> FormSpec:
        return FormSpec(form_id, form_id[:2], sections)

    return (
        spec(
            "TL-01",
            {
                "Definitions": _prose(120, (10, 14, 20), 0.4),
                "Coverage": _prose(170, (12, 18, 28), 0.3),
                "Exclusions": _prose(150, (14, 20, 30), 0.4),
                "Claims": _prose(170, (12, 18, 28), 0.3),
                "Premiums": _prose(130, (10, 15, 22), 0.2),
                "Cancellation": _prose(110, (10, 14, 22), 0.2),
            },
        ),
        spec(
            "TL-02",
            {
                "Definitions": _prose(45, (6, 8, 11), 0.0),
                "Coverage": _prose(50, (6, 8, 11), 0.0),
                "Exclusions": _prose(45, (6, 8, 11), 0.0),
                "Claims": _prose(720, (22, 32, 46), 0.55),
                "Premiums": _prose(45, (6, 8, 11), 0.0),
                "Cancellation": _prose(45, (6, 8, 11), 0.0),
            },
        ),
        spec(
            "TL-03",
            {
                "Definitions": _prose(110, (8, 12, 18), 0.1),
                "Coverage": _prose(180, (9, 13, 19), 0.1),
                "Exclusions": _prose(150, (9, 13, 20), 0.15),
                "Claims": _prose(160, (9, 13, 19), 0.1),
                "Premiums": _prose(120, (8, 12, 17), 0.1),
                "Cancellation": _prose(110, (8, 12, 17), 0.1),
            },
        ),
        spec(
            "TL-04",
            {
                "Definitions": _prose(130, (14, 20, 30), 0.7),
                "Coverage": _prose(220, (18, 26, 38), 0.7),
                "Exclusions": _prose(200, (18, 28, 40), 0.75),
                "Claims": _prose(200, (18, 26, 38), 0.65),
                "Premiums": _prose(150, (14, 20, 30), 0.6),
                "Cancellation": _prose(150, (14, 20, 30), 0.6),
            },
        ),
        spec(
            "MS-01",
            {
                "Definitions": _prose(130, (10, 15, 22), 0.4),
                "Coverage": _lists(220, (28, 36, 48), 0.3),
                "Exclusions": _lists(180, (28, 36, 48), 0.4),
                "Claims": _prose(180, (12, 18, 26), 0.35),
                "Premiums": _prose(130, (10, 16, 24), 0.3),
                "Cancellation": _prose(110, (10, 15, 22), 0.3),
            },
        ),
        spec(
            "MS-02",
            {
                "Definitions": _prose(90, (8, 12, 18), 0.2),
                "Coverage": _lists(380, (44, 58, 78), 0.2, 0.95),
                "Exclusions": _lists(300, (44, 58, 78), 0.2, 0.95),
                "Claims": _prose(140, (8, 12, 18), 0.2),
                "Premiums": _prose(90, (8, 12, 18), 0.2),
                "Cancellation": _prose(90, (8, 12, 18), 0.2),
            },
        ),
        spec(
            "MS-03",
            {
                "Definitions": _prose(140, (12, 18, 26), 0.5),
                "Coverage": _lists(200, (24, 32, 44), 0.5),
                "Exclusions": _prose(190, (16, 24, 34), 0.5),
                "Claims": _prose(190, (14, 20, 30), 0.45),
                "Premiums": _prose(140, (12, 18, 26), 0.4),
                "Cancellation": _prose(120, (12, 16, 24), 0.4),
            },
        ),
        spec(
            "MS-04",
            {
                "Definitions": _prose(120, (9, 13, 19), 0.2),
                "Coverage": _lists(240, (24, 30, 40), 0.2),
                "Exclusions": _prose(170, (10, 15, 22), 0.25),
                "Claims": _prose(170, (10, 14, 20), 0.2),
                "Premiums": _prose(120, (9, 13, 19), 0.15),
                "Cancellation": _prose(100, (9, 13, 19), 0.15),
            },
        ),
        spec(
            "DN-01",
            {
                "Definitions": _prose(100, (10, 14, 20), 0.1, 0.5),
                "Coverage": _prose(220, (12, 15, 20), 0.05, 0.85),
                "Exclusions": _prose(180, (12, 15, 20), 0.05, 0.85),
                "Claims": _prose(180, (12, 15, 20), 0.05, 0.85),
                "Premiums": _prose(120, (10, 14, 18), 0.1, 0.9),
                "Cancellation": _prose(100, (10, 14, 18), 0.1, 0.9),
            },
        ),
        spec(
            "DN-02",
            {
                "Definitions": _prose(120, (10, 15, 22), 0.3, 0.2),
                "Coverage": _prose(190, (12, 18, 26), 0.3, 0.35),
                "Exclusions": _prose(170, (12, 18, 26), 0.35, 0.35),
                "Claims": _prose(170, (12, 18, 26), 0.3, 0.3),
                "Premiums": _prose(120, (10, 15, 22), 0.25, 0.3),
                "Cancellation": _prose(110, (10, 15, 22), 0.25, 0.25),
            },
        ),
        spec(
            "DN-03",
            {
                "Definitions": _prose(90, (8, 12, 17), 0.1),
                "Coverage": _prose(130, (8, 12, 17), 0.1),
                "Exclusions": _prose(560, (30, 44, 62), 0.9),
                "Claims": _prose(130, (8, 12, 17), 0.1),
                "Premiums": _prose(90, (8, 12, 17), 0.1),
                "Cancellation": _prose(90, (8, 12, 17), 0.1),
            },
        ),
        spec(
            "DN-04",
            {
                "Definitions": _prose(130, (12, 18, 26), 0.55, 0.15),
                "Coverage": _prose(210, (14, 22, 32), 0.55, 0.3),
                "Exclusions": _prose(190, (16, 24, 34), 0.6, 0.3),
                "Claims": _prose(190, (14, 22, 32), 0.5, 0.25),
                "Premiums": _prose(140, (12, 18, 26), 0.45, 0.2),
                "Cancellation": _prose(130, (12, 18, 26), 0.45, 0.2),
            },
        ),
    )


class _Voice:
    """Draws words and clauses for one section."""

    def __init__(self, rng: random.Random, legal: float, compounds: float) -> None:
        self.rng = rng
        self.legal = legal
        self.compounds = compounds

    def pick(self, plain: tuple[str, ...], legal: tuple[str, ...]) -> str:
        pool = legal if self.rng.random() < self.legal else plain
        return self.rng.choice(pool)

    def noun_phrase(self) -> str:
        if self.rng.random() < self.compounds:
            template = self.rng.choice(COMPOUND_PHRASES)
            return template.format(c=self.rng.choice(COMPOUNDS))
        return self.pick(NOUNS_PLAIN, NOUNS_LEGAL)

    def clause(self, with_qualifier: bool) -> str:
        subject = self.pick(SUBJECTS_PLAIN, SUBJECTS_LEGAL)
        modal = self.pick(MODALS_PLAIN, MODALS_LEGAL)
        verb = self.pick(VERBS_PLAIN, VERBS_LEGAL)
        parts = [subject, modal, verb, self.noun_phrase()]
        if with_qualifier and self.rng.random() < self.compounds:
            template = self.rng.choice(COMPOUND_QUALIFIERS)
            parts.append(template.format(c=self.rng.choice(COMPOUNDS)))
        elif with_qualifier:
            parts.append(self.pick(QUALIFIERS_PLAIN, QUALIFIERS_LEGAL))
        return " ".join(parts)

    def which_clause(self) -> str:
        return self.pick(WHICH_PLAIN, WHICH_LEGAL)

    def sentence(self, target: int) -> str:
        text = self.clause(with_qualifier=target >= 10)
        while _words(text) < target - 3:
            remaining = target - _words(text)
            roll = self.rng.random()
            if remaining >= 8 and roll < 0.25:
                text += ", " + self.which_clause()
            elif remaining >= 8:
                connector = self.rng.choice((", and ", ", and ", ", but ", ", or "))
                follow = self.clause(with_qualifier=remaining >= 12)
                text += connector + follow[0].lower() + follow[1:]
            else:
                text += " " + self.pick(QUALIFIERS_PLAIN, QUALIFIERS_LEGAL)
        return text[0].upper() + text[1:] + "."

    def list_sentence(self, section: str, target: int) -> str:
        intro = self.rng.choice(LIST_INTROS[section]) + ": "
        items: list[str] = []
        total = _words(intro)
        while total < target - 4 or len(items) < 4:
            item = self.pick(LIST_ITEMS_PLAIN, LIST_ITEMS_LEGAL)
            if item in items:
                continue
            items.append(item)
            total += _words(item)
        items[-1] = "and " + items[-1]
        return intro + "; ".join(items) + "."


def _words(text: str) -> int:
    return len(text.split())


def _definitions(voice: _Voice, budget: int) -> list[str]:
    pool = [d for d in DEFINITIONS_PLAIN] + [d for d in DEFINITIONS_LEGAL]
    voice.rng.shuffle(pool)
    legal_first = sorted(
        pool, key=lambda d: (d in DEFINITIONS_LEGAL) != (voice.rng.random() < voice.legal)
    )
    paragraphs: list[str] = []
    total = 0
    for term, meaning in legal_first:
        if total >= budget:
            break
        sentence = f'"{term}" means {meaning}.'
        paragraphs.append(sentence)
        total += _words(sentence)
    return paragraphs


def _section_paragraphs(name: str, spec: SectionSpec, rng: random.Random) -> list[str]:
    voice = _Voice(rng, spec.legal, spec.compounds)
    if name == "Definitions":
        paragraphs = _definitions(voice, spec.words)
        total = sum(_words(p) for p in paragraphs)
        while total < spec.words * 0.8:
            low, mode, high = spec.lengths
            sentence = voice.sentence(round(rng.triangular(low, high, mode)))
            paragraphs.append(sentence)
            total += _words(sentence)
        return _group(paragraphs, rng)
    sentences: list[str] = []
    total = 0
    while total < spec.words:
        low, mode, high = spec.lengths
        target = round(rng.triangular(low, high, mode))
        if spec.style == "lists" and rng.random() < spec.list_rate:
            sentence = voice.list_sentence(name, target)
        else:
            sentence = voice.sentence(target)
        sentences.append(sentence)
        total += _words(sentence)
    return _group(sentences, rng)


def _group(sentences: list[str], rng: random.Random) -> list[str]:
    """Group sentences into paragraphs of one to four."""
    paragraphs: list[str] = []
    index = 0
    while index < len(sentences):
        size = rng.randint(1, 4)
        paragraphs.append(" ".join(sentences[index : index + size]))
        index += size
    return paragraphs


def _extras(name: str, rng: random.Random) -> list[str]:
    """One short paragraph of plain sentences that exercise the protection rules."""
    pools = {"Premiums": EXTRAS_PREMIUMS, "Cancellation": EXTRAS_CANCELLATION}.get(name)
    if pools is None:
        return []
    return [" ".join(rng.choice(pool) for pool in pools)]


def generate_form(spec: FormSpec, seed: int = DEFAULT_SEED) -> str:
    """Render one synthetic form as Markdown."""
    rng = random.Random(f"{seed}/{spec.form_id}")
    lines = ["<!-- exempt -->", NOTICES[spec.kind], "<!-- /exempt -->", ""]
    for name in SECTION_ORDER:
        lines.append(f"# {name}")
        lines.append("")
        for paragraph in _section_paragraphs(name, spec.sections[name], rng):
            lines.append(paragraph)
            lines.append("")
        for paragraph in _extras(name, random.Random(f"{seed}/{spec.form_id}/extras/{name}")):
            lines.append(paragraph)
            lines.append("")
    return "\n".join(lines)


def generate_forms(seed: int = DEFAULT_SEED) -> dict[str, str]:
    """All twelve forms keyed by form id, in id order."""
    return {spec.form_id: generate_form(spec, seed) for spec in default_specs()}


def write_forms(out: Path, seed: int = DEFAULT_SEED) -> list[Path]:
    """Write every form to ``out`` as ``<id>.md`` and return the paths."""
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for form_id, text in generate_forms(seed).items():
        path = out / f"{form_id}.md"
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written

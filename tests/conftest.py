from __future__ import annotations

import re
from pathlib import Path

import pytest

from readability_checker.count import DocumentCount, count_document
from readability_checker.profiles import Profile, load_profile
from readability_checker.score import DocumentScore, score_document
from readability_checker.segment import Document, parse_markdown
from readability_checker.synth import DEFAULT_SEED, generate_forms

THRESHOLD = 45.0
HAND_TEXT = (
    "You may cancel this policy at any time; we will refund the premium. "
    "Pre-existing conditions are covered."
)
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def pytest_configure(config: pytest.Config) -> None:
    """Create the parent of --basetemp: pytest does not, and .tmp/ is gitignored."""
    (config.rootpath / ".tmp").mkdir(exist_ok=True)


def norm(text: str) -> str:
    """Strip ANSI codes and collapse whitespace for CLI assertions."""
    return " ".join(_ANSI.sub("", text).split())


@pytest.fixture(scope="session")
def statute() -> Profile:
    return load_profile("statute")


@pytest.fixture(scope="session")
def generic() -> Profile:
    return load_profile("generic")


@pytest.fixture(scope="session")
def forms() -> dict[str, str]:
    return generate_forms(DEFAULT_SEED)


@pytest.fixture(scope="session")
def documents(forms: dict[str, str]) -> dict[str, Document]:
    return {form_id: parse_markdown(text) for form_id, text in forms.items()}


def counted_and_scored(document: Document, profile: Profile) -> tuple[DocumentCount, DocumentScore]:
    counted = count_document(document, profile)
    return counted, score_document(counted)


@pytest.fixture(scope="session")
def statute_scores(documents, statute) -> dict[str, DocumentScore]:
    return {fid: counted_and_scored(doc, statute)[1] for fid, doc in documents.items()}


@pytest.fixture(scope="session")
def generic_scores(documents, generic) -> dict[str, DocumentScore]:
    return {fid: counted_and_scored(doc, generic)[1] for fid, doc in documents.items()}


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    return tmp_path

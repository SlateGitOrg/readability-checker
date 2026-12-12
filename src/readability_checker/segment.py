"""Read policy forms (Markdown or Word) into ordered sections, paragraphs and runs.

Markdown conventions: ``#`` headings start a section, ``<!-- exempt -->`` ...
``<!-- /exempt -->`` marks mandated statutory text, and a paragraph that starts with
``Table 3.`` or ``Figure 2:`` is a caption. Word conventions: ``Heading N`` and ``Title``
styles are headings, a custom ``Exempt`` paragraph style is exempt text and ``Caption`` is a
caption. Inline Markdown markup is passed through verbatim.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

BlockKind = Literal["heading", "paragraph", "caption", "exempt"]

EXEMPT_OPEN = "<!-- exempt -->"
EXEMPT_CLOSE = "<!-- /exempt -->"
FRONT_SECTION = "(front matter)"
EXEMPT_STYLE = "Exempt"

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_CAPTION = re.compile(r"^(?:Table|Figure|Exhibit)\s+\d+[.:]", re.IGNORECASE)
_INLINE_EXEMPT = re.compile(r"^<!--\s*exempt\s*-->(.*)<!--\s*/exempt\s*-->$")
_OPEN = re.compile(r"^<!--\s*exempt\s*-->$")
_CLOSE = re.compile(r"^<!--\s*/exempt\s*-->$")


class SegmentError(ValueError):
    """Raised when a form cannot be read."""


@dataclass(frozen=True)
class Block:
    """One paragraph-level unit: a heading, body paragraph, caption or exempt paragraph."""

    kind: BlockKind
    text: str
    runs: tuple[str, ...]
    level: int = 0
    source_index: int = 0


@dataclass(frozen=True)
class Section:
    name: str
    blocks: tuple[Block, ...]


@dataclass(frozen=True)
class Document:
    sections: tuple[Section, ...]
    source_format: Literal["md", "docx"] = "md"

    def iter_blocks(self) -> Iterator[tuple[int, int, Block]]:
        for si, section in enumerate(self.sections):
            for bi, block in enumerate(section.blocks):
                yield si, bi, block

    def with_block_text(self, section: int, block: int, text: str) -> Document:
        """Return a copy in which one block's text is replaced (runs collapse to one run)."""
        sections = list(self.sections)
        blocks = list(sections[section].blocks)
        blocks[block] = replace(blocks[block], text=text, runs=(text,))
        sections[section] = Section(sections[section].name, tuple(blocks))
        return Document(tuple(sections), self.source_format)

    def to_markdown(self) -> str:
        """Render the document back to the Markdown conventions read by ``parse_markdown``."""
        parts: list[str] = []
        for section in self.sections:
            for block in section.blocks:
                if block.kind == "heading":
                    parts.append("#" * max(block.level, 1) + " " + block.text)
                elif block.kind == "exempt":
                    parts.append(f"{EXEMPT_OPEN}\n{block.text}\n{EXEMPT_CLOSE}")
                else:
                    parts.append(block.text)
        return "\n\n".join(parts) + "\n"


def _new_block(kind: BlockKind, text: str, index: int, level: int = 0) -> Block:
    return Block(kind=kind, text=text, runs=(text,), level=level, source_index=index)


def _group_sections(blocks: list[Block]) -> Document:
    sections: list[Section] = []
    name = FRONT_SECTION
    current: list[Block] = []
    for block in blocks:
        if block.kind == "heading":
            if current:
                sections.append(Section(name, tuple(current)))
            name = block.text
            current = [block]
        else:
            current.append(block)
    if current:
        sections.append(Section(name, tuple(current)))
    return Document(tuple(sections))


def parse_markdown(text: str) -> Document:
    """Parse Markdown or plain text into a ``Document``."""
    blocks: list[Block] = []
    paragraph: list[str] = []
    in_exempt = False
    index = 0

    def flush() -> None:
        nonlocal index
        if not paragraph:
            return
        joined = " ".join(line.strip() for line in paragraph)
        paragraph.clear()
        if in_exempt:
            kind: BlockKind = "exempt"
        elif _CAPTION.match(joined):
            kind = "caption"
        else:
            kind = "paragraph"
        blocks.append(_new_block(kind, joined, index))
        index += 1

    for raw in text.splitlines():
        line = raw.strip()
        inline = _INLINE_EXEMPT.match(line)
        if inline and not in_exempt:
            flush()
            body = inline.group(1).strip()
            if body:
                blocks.append(_new_block("exempt", body, index))
                index += 1
        elif _OPEN.match(line):
            if in_exempt:
                raise SegmentError("nested <!-- exempt --> block")
            flush()
            in_exempt = True
        elif _CLOSE.match(line):
            if not in_exempt:
                raise SegmentError("<!-- /exempt --> without an opening marker")
            flush()
            in_exempt = False
        elif not line:
            flush()
        else:
            heading = None if in_exempt else _HEADING.match(line)
            if heading:
                flush()
                blocks.append(_new_block("heading", heading.group(2), index, len(heading.group(1))))
                index += 1
            else:
                paragraph.append(line)
    if in_exempt:
        raise SegmentError("unterminated <!-- exempt --> block")
    flush()
    return _group_sections(blocks)


def parse_docx(path: Path) -> Document:
    """Read a ``.docx`` file; paragraph styles decide each block's kind."""
    from docx import Document as DocxDocument

    try:
        source = DocxDocument(str(path))
    except Exception as exc:  # python-docx raises several unrelated types for bad files
        raise SegmentError(f"cannot read {path}: {exc}") from exc
    blocks: list[Block] = []
    for index, paragraph in enumerate(source.paragraphs):
        runs = tuple(run.text for run in paragraph.runs if run.text)
        text = "".join(runs).strip()
        if not text:
            continue
        style = paragraph.style.name if paragraph.style is not None else ""
        kind: BlockKind
        level = 0
        if style == "Title" or style.startswith("Heading"):
            kind = "heading"
            digits = "".join(ch for ch in style if ch.isdigit())
            level = int(digits) if digits else 1
        elif style == EXEMPT_STYLE:
            kind = "exempt"
        elif style == "Caption":
            kind = "caption"
        else:
            kind = "paragraph"
        blocks.append(Block(kind, text, runs or (text,), level, index))
    document = _group_sections(blocks)
    return Document(document.sections, "docx")


def load_document(path: str | Path) -> Document:
    """Load a form from a ``.docx`` file or a Markdown/plain-text file."""
    target = Path(path)
    if not target.is_file():
        raise SegmentError(f"no such file: {target}")
    if target.suffix.lower() == ".docx":
        return parse_docx(target)
    return parse_markdown(target.read_text(encoding="utf-8"))


def write_docx_copy(source: Path, document: Document, out: Path) -> None:
    """Write ``source`` to ``out`` with every changed paragraph text replaced from ``document``."""
    from docx import Document as DocxDocument

    target = DocxDocument(str(source))
    paragraphs = target.paragraphs
    for _, _, block in document.iter_blocks():
        if block.kind != "paragraph":
            continue
        paragraph = paragraphs[block.source_index]
        if paragraph.text.strip() == block.text:
            continue
        runs = paragraph.runs
        if not runs:
            paragraph.add_run(block.text)
            continue
        runs[0].text = block.text
        for extra in runs[1:]:
            extra.text = ""
    target.save(str(out))

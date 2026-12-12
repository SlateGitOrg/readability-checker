"""Certification worksheet (Markdown and JSON) and the per-sentence explanation."""

from __future__ import annotations

import json
from typing import Any

from readability_checker.compare import Comparison
from readability_checker.count import DocumentCount, SectionCount
from readability_checker.plan import Plan
from readability_checker.score import DocumentScore, rank_by_delta


def _fmt(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def _signed(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.2f}"


def _rule_value(value: bool | str) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    return value


def worksheet_data(
    name: str, counted: DocumentCount, scored: DocumentScore, threshold: float
) -> dict[str, Any]:
    """The worksheet as plain data (the JSON report)."""
    hits = counted.rule_hits()
    return {
        "form": name,
        "profile": counted.profile.name,
        "threshold": threshold,
        "verdict": scored.verdict(threshold),
        "pooled": {
            "words": scored.counts.words,
            "sentences": scored.counts.sentences,
            "syllables": scored.counts.syllables,
            "score": round(scored.score, 4),
        },
        "mean_of_section_scores": None
        if scored.mean_of_sections is None
        else round(scored.mean_of_sections, 4),
        "warning": scored.warning(threshold),
        "sections": [
            {
                "name": s.name,
                "words": s.counts.words,
                "sentences": s.counts.sentences,
                "syllables": s.counts.syllables,
                "score": None if s.score is None else round(s.score, 4),
                "leave_one_out_score": None if s.without is None else round(s.without, 4),
                "leave_one_out_delta": None if s.delta is None else round(s.delta, 4),
            }
            for s in scored.sections
        ],
        "rules": [
            {
                "id": rule.id,
                "value": rule.value,
                "fired": hits.get(rule.id, 0),
                "description": rule.description,
            }
            for rule in counted.profile.rules
        ],
        "implicit_rules": {
            rid: hits.get(rid, 0) for rid in ("sentence.block-end", "word.whitespace")
        },
    }


def worksheet_json(
    name: str, counted: DocumentCount, scored: DocumentScore, threshold: float
) -> str:
    data = worksheet_data(name, counted, scored, threshold)
    return json.dumps(data, indent=2, sort_keys=False) + "\n"


def worksheet_markdown(
    name: str, counted: DocumentCount, scored: DocumentScore, threshold: float
) -> str:
    """Markdown certification worksheet for one form under one profile."""
    hits = counted.rule_hits()
    lines = [
        f"# Readability worksheet: {name}",
        "",
        f"- Profile: `{counted.profile.name}`",
        f"- Threshold: {threshold:g}",
        f"- Pooled counts: {scored.counts.words} words, {scored.counts.sentences} sentences, "
        f"{scored.counts.syllables} syllables",
        f"- Pooled Flesch Reading Ease: **{scored.score:.2f}**",
        f"- Verdict: **{scored.verdict(threshold)}**",
        "",
    ]
    warning = scored.warning(threshold)
    if warning:
        lines += [f"WARNING: {warning}", ""]
    lines += [
        "## Sections",
        "",
        "| Section | Words | Sentences | Syllables | Score | Without section | Delta |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in scored.sections:
        if s.counts.words == 0:
            continue
        lines.append(
            f"| {s.name} | {s.counts.words} | {s.counts.sentences} | {s.counts.syllables} "
            f"| {_fmt(s.score)} | {_fmt(s.without)} | {_signed(s.delta)} |"
        )
    lines += [
        "",
        "Mean of section scores (a warning aid, never the verdict): "
        f"{_fmt(scored.mean_of_sections)}",
        "",
        "## Rules applied",
        "",
        "| Rule | Value | Fired | Effect |",
        "| --- | --- | ---: | --- |",
    ]
    for rule in counted.profile.rules:
        lines.append(
            f"| `{rule.id}` | {_rule_value(rule.value)} | {hits.get(rule.id, 0)} "
            f"| {rule.description} |"
        )
    for rule_id in ("sentence.block-end", "word.whitespace"):
        lines.append(
            f"| `{rule_id}` | fixed | {hits.get(rule_id, 0)} | Applies under every profile. |"
        )
    lines.append("")
    return "\n".join(lines)


def _clip(text: str, width: int = 64) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= width else flat[: width - 3] + "..."


def explain_section(section: SectionCount) -> list[str]:
    """Per-sentence counts and the rules behind them for one section."""
    counts = section.counts
    lines = [
        f"Section {section.name}: {counts.words} words, {counts.sentences} sentences, "
        f"{counts.syllables} syllables"
    ]
    for block in section.blocks:
        if block.excluded_by:
            lines.append(f"  excluded by {block.excluded_by} ({block.kind}): {_clip(block.text)}")
            continue
        if block.count is None:
            continue
        for sentence in block.count.sentences:
            rules = sorted(set(sentence.rules))
            lines.append(
                f"  W={len(sentence.words)} Sy={sentence.syllables} [{', '.join(rules)}] "
                f"{_clip(sentence.text)}"
            )
            for word in sentence.words:
                special = [r for r in word.rules if r != "word.whitespace"]
                if special:
                    lines.append(f"      {word.text} ({word.syllables} syl): {', '.join(special)}")
        for rule_id, hit in sorted(block.count.protections.items()):
            lines.append(f"  {rule_id}: kept {hit} terminator(s) from ending a sentence")
    return lines


def explain_text(
    name: str,
    counted: DocumentCount,
    scored: DocumentScore,
    threshold: float,
    section: str | None = None,
) -> str:
    lines = [
        f"{name} under {counted.profile.name}: {scored.counts.words} words, "
        f"{scored.counts.sentences} sentences, {scored.counts.syllables} syllables, "
        f"score {scored.score:.2f} ({scored.verdict(threshold)} at {threshold:g})"
    ]
    for sec in counted.sections:
        if section is not None and sec.name.lower() != section.lower():
            continue
        lines.extend(explain_section(sec))
    ranked = rank_by_delta(scored.sections)
    if section is None and ranked:
        top = ranked[0]
        lines.append(f"Largest leave-one-out delta: {top.name} ({_signed(top.delta)})")
    return "\n".join(lines) + "\n"


def comparison_text(name: str, comparison: Comparison, threshold: float) -> str:
    """Both profiles' scores plus the single-rule reversal table for one form."""
    a, b = comparison.base, comparison.other
    lines = [
        f"{name}",
        f"  {a.name}: {comparison.base_score.score:.2f} {comparison.base_score.verdict(threshold)}",
        f"  {b.name}: {comparison.other_score.score:.2f} "
        f"{comparison.other_score.verdict(threshold)}",
        f"Reverting one {a.name} rule to its {b.name} value:",
        "  rule                              from -> to          score    change",
    ]
    for r in comparison.reversals:
        values = f"{_rule_value(r.base_value)} -> {_rule_value(r.other_value)}"
        lines.append(f"  {r.rule_id:<33} {values:<18} {r.score:>7.2f} {r.delta:>+8.2f}")
    top = comparison.top
    if top is not None:
        lines.append(f"Largest mover: {top.rule_id} ({top.delta:+.2f})")
    return "\n".join(lines) + "\n"


def plan_text(name: str, plan: Plan) -> str:
    """Transcript of a rewrite plan: each edit, the running score, the re-verified result."""
    lines = [
        f"{name}: initial score {plan.initial_score:.2f}, threshold {plan.threshold:g}",
    ]
    for edit in plan.edits:
        lines.append(
            f"{edit.step:>3}. [{edit.section}] {edit.kind}: {_clip(edit.before, 52)!r} -> "
            f"{_clip(edit.after, 52)!r}  score {edit.score_after:.2f}"
        )
    lines.append(
        f"Predicted score {plan.predicted_score:.4f}, "
        f"recount from scratch {plan.verified_score:.4f}"
    )
    lines.append(f"Result: {plan.status} after {len(plan.edits)} edit(s)")
    return "\n".join(lines) + "\n"

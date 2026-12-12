"""Command-line interface: gen, score, explain, compare and plan."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from readability_checker import __version__
from readability_checker.compare import compare_document
from readability_checker.count import count_document
from readability_checker.plan import plan_rewrite
from readability_checker.profiles import ProfileError, load_profile
from readability_checker.report import (
    comparison_text,
    explain_text,
    plan_text,
    worksheet_json,
    worksheet_markdown,
)
from readability_checker.score import DEFAULT_THRESHOLD, ScoreError, score_document
from readability_checker.segment import SegmentError, load_document, write_docx_copy
from readability_checker.synth import DEFAULT_SEED, write_forms


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="readability-checker",
        description="Flesch reading-ease checks for policy forms under statute-style counting.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("gen", help="write the 12 synthetic policy forms")
    gen.add_argument("--seed", type=int, default=DEFAULT_SEED)
    gen.add_argument("--out", type=Path, required=True)

    score = sub.add_parser("score", help="certification worksheet for one form")
    score.add_argument("form", type=Path)
    score.add_argument("--profile", default="statute")
    score.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    score.add_argument("--json", action="store_true", help="print the worksheet as JSON")

    explain = sub.add_parser("explain", help="per-sentence counts and the rules behind them")
    explain.add_argument("form", type=Path)
    explain.add_argument("--profile", default="statute")
    explain.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    explain.add_argument("--section", default=None)

    compare = sub.add_parser("compare", help="statute against generic, one rule at a time")
    compare.add_argument("forms", type=Path, nargs="+")
    compare.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)

    plan = sub.add_parser("plan", help="plan edits that lift the score to a threshold")
    plan.add_argument("form", type=Path)
    plan.add_argument("--profile", default="statute")
    plan.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    plan.add_argument("--apply", type=Path, default=None, metavar="OUT")
    return parser


def _cmd_gen(args: argparse.Namespace) -> int:
    for path in write_forms(args.out, args.seed):
        print(path)
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    document = load_document(args.form)
    counted = count_document(document, load_profile(args.profile))
    scored = score_document(counted)
    name = args.form.stem
    if args.json:
        sys.stdout.write(worksheet_json(name, counted, scored, args.threshold))
    else:
        sys.stdout.write(worksheet_markdown(name, counted, scored, args.threshold))
    return 0 if scored.passes(args.threshold) else 1


def _cmd_explain(args: argparse.Namespace) -> int:
    document = load_document(args.form)
    counted = count_document(document, load_profile(args.profile))
    scored = score_document(counted)
    if args.section is not None and all(
        s.name.lower() != args.section.lower() for s in counted.sections
    ):
        names = ", ".join(s.name for s in counted.sections)
        raise SegmentError(f"no section named {args.section!r}; sections are: {names}")
    sys.stdout.write(explain_text(args.form.stem, counted, scored, args.threshold, args.section))
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    statute, generic = load_profile("statute"), load_profile("generic")
    results = [
        (path.stem, compare_document(load_document(path), statute, generic)) for path in args.forms
    ]
    if len(results) == 1:
        name, comparison = results[0]
        sys.stdout.write(comparison_text(name, comparison, args.threshold))
        return 0
    header = f"{'form':<7} {'statute':>8} {'':<5} {'generic':>8} {'':<5} largest mover"
    print(header)
    for name, c in results:
        top = c.top.rule_id if c.top else "-"
        print(
            f"{name:<7} {c.base_score.score:>8.2f} {c.base_score.verdict(args.threshold):<5} "
            f"{c.other_score.score:>8.2f} {c.other_score.verdict(args.threshold):<5} {top}"
        )
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    profile = load_profile(args.profile)
    document = load_document(args.form)
    docx_source = args.form.suffix.lower() == ".docx"
    if args.apply is not None and args.apply.suffix.lower() == ".docx" and not docx_source:
        raise SegmentError(
            f"cannot write {args.apply.name}: a Markdown form can only be applied to a "
            "Markdown output; use a .docx form for .docx output"
        )
    result = plan_rewrite(document, profile, args.threshold)
    sys.stdout.write(plan_text(args.form.stem, result))
    if args.apply is not None:
        if docx_source and args.apply.suffix.lower() == ".docx":
            write_docx_copy(args.form, result.document, args.apply)
        else:
            args.apply.write_text(result.document.to_markdown(), encoding="utf-8", newline="\n")
        print(f"Wrote {args.apply}")
    return 0 if result.reached else 1


_COMMANDS = {
    "gen": _cmd_gen,
    "score": _cmd_score,
    "explain": _cmd_explain,
    "compare": _cmd_compare,
    "plan": _cmd_plan,
}


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except (ProfileError, SegmentError, ScoreError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

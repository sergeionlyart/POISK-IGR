"""Command-line entry point for deterministic offline evaluations."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from evals.graders import GradeResult, load_cases, run_cases

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASES = PROJECT_ROOT / "evals" / "cases.jsonl"


def build_parser() -> argparse.ArgumentParser:
    """Build the local eval CLI parser."""

    parser = argparse.ArgumentParser(
        description="Run offline registry agent contract and policy evals."
    )
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional JSON result path (for example evals/results/latest.json).",
    )
    return parser


def result_payload(results: Sequence[GradeResult]) -> dict[str, object]:
    """Return a deterministic, machine-readable evaluation summary."""

    matched = sum(item.matches_expected for item in results)
    return {
        "total": len(results),
        "matched": matched,
        "mismatched": len(results) - matched,
        "results": [item.model_dump(mode="json") for item in results],
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Run all controls and return nonzero on expectation drift."""

    args = build_parser().parse_args(argv)
    cases_path = args.cases.resolve()
    results = run_cases(load_cases(cases_path), PROJECT_ROOT)
    payload = result_payload(results)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    print(rendered)
    if args.output is not None:
        output_path = args.output.resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(f"{rendered}\n", encoding="utf-8")
    return 0 if payload["mismatched"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

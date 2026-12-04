#!/usr/bin/env python3
"""Turn measured arm outputs into a labelled dataset, so the triage heuristic can be checked honestly.

The triage rule was derived by reading eleven cases and its evaluation lived in a markdown table — which
means it could never be re-checked as cases are added. This tool produces the table's source of truth:
one JSON file per measurement date, mapping each case to its arm scores and the resulting verdict.

Usage::

    python3 bench/labels.py --cases bench/cases \
        --arm baseline=out-fix/bench-baseline \
        --arm codex=out-fix/bench-baseline-codex \
        --arm debate=out-fix/bench-debate \
        --write bench/labels/2026-11-29.json

    python3 bench/labels.py --show bench/labels/2026-11-29.json

An arm directory may contain a `scorecard.json` (per-case `flag_rate`) or one `<case>.answer.md` per case;
answers are scored on the fly with the shared scorer, so a re-run of the flag set re-labels everything.

Exit codes: 0 labels written/shown, 1 nothing to label, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_bench  # noqa: E402

TIE_TOLERANCE = 1e-9


def case_titles(cases: Path) -> list[str]:
    return [path.stem for path in sorted(cases.glob("*.md"))]


def score_from_arm(directory: Path, titles: list[str], cases: Path) -> dict[str, float]:
    """Read one arm's scores, either from a scorecard or by scoring the saved answers."""
    scores: dict[str, float] = {}
    scorecard = directory / "scorecard.json"
    if scorecard.is_file():
        try:
            payload = json.loads(scorecard.read_text(encoding="utf-8"))
            for record in payload.get("cases", []):
                if "flag_rate" in record:
                    scores[record["case"]] = float(record["flag_rate"])
        except json.JSONDecodeError:
            pass
    if scores:
        return scores
    for title in titles:
        answer = directory / f"{title}.answer.md"
        case_path = cases / f"{title}.md"
        if answer.is_file() and case_path.is_file():
            case = run_bench.parse_case(case_path)
            scores[title] = run_bench.score_answer(answer.read_text(encoding="utf-8"), case)["flag_rate"]
    return scores


def verdict(delta: float) -> str:
    if delta > TIE_TOLERANCE:
        return "win"
    if delta < -TIE_TOLERANCE:
        return "loss"
    return "tie"


def build(cases: Path, arms: dict[str, Path], holdout: bool = False) -> dict:
    titles = case_titles(cases)
    per_arm = {name: score_from_arm(directory, titles, cases) for name, directory in arms.items()}
    reference = "baseline" if "baseline" in per_arm else next(iter(per_arm))
    if "debate" not in per_arm:
        print("[labels] need a 'debate' arm to compute deltas", file=sys.stderr)
        return {}

    records = []
    for title in titles:
        row = {"case": title}
        for name, scores in per_arm.items():
            if title in scores:
                row[name] = round(scores[title], 3)
        if "debate" in row and reference in row:
            delta = row["debate"] - row[reference]
            row["delta"] = round(delta, 3)
            row["verdict"] = verdict(delta)
        records.append(row)

    labelled = [r for r in records if "verdict" in r]
    return {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cases": len(records),
        "labelled": len(labelled),
        "reference_arm": reference,
        "holdout": holdout,
        "arms": list(per_arm),
        "counts": {v: sum(1 for r in labelled if r["verdict"] == v) for v in ("win", "tie", "loss")},
        "records": records,
    }


def show(path: Path) -> int:
    payload = json.loads(path.read_text(encoding="utf-8"))
    arms = payload.get("arms", [])
    header = "case".ljust(30) + "".join(a.rjust(9) for a in arms) + "   verdict"
    print(f"{path}  ({payload.get('labelled')}/{payload.get('cases')} labelled, reference={payload.get('reference_arm')})")
    print(header)
    for record in payload.get("records", []):
        cells = "".join((f"{record[a]:.2f}".rjust(9) if a in record else "      -  ") for a in arms)
        print(f"{record['case']:30}{cells}   {record.get('verdict', 'unlabelled')}")
    print(f"\n  counts: {payload.get('counts')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or show a labelled bench dataset.")
    parser.add_argument("--cases", default="bench/cases", help="case directory")
    parser.add_argument("--arm", action="append", default=None, help="NAME=output dir (repeatable)")
    parser.add_argument("--write", default=None, help="where to write the labels JSON")
    parser.add_argument("--holdout", action="store_true",
                        help="mark this set as held out: never used to write or tune the rule")
    parser.add_argument("--show", default=None, help="print an existing labels file")
    args = parser.parse_args(argv)

    if args.show:
        return show(Path(args.show))

    if not args.arm:
        print("[labels] pass --arm NAME=DIR at least twice (baseline and debate)", file=sys.stderr)
        return 2
    arms: dict[str, Path] = {}
    for spec in args.arm:
        name, _, raw = spec.partition("=")
        if not name or not raw:
            print(f"[labels] bad --arm spec: {spec!r}", file=sys.stderr)
            return 2
        arms[name] = Path(raw)

    cases = Path(args.cases)
    if not cases.is_dir():
        print(f"[labels] not a directory: {cases}", file=sys.stderr)
        return 2

    payload = build(cases, arms, holdout=args.holdout)
    if not payload:
        return 1

    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.write:
        target = Path(args.write)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"[labels] wrote {target}  ({payload['labelled']}/{payload['cases']} labelled, counts={payload['counts']})")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())

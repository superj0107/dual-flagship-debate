#!/usr/bin/env python3
"""Lint benchmark cases so they can actually discriminate.

The first measured run exposed the defect this script exists to prevent: `split-monolith` asked for
团队 / 运维 / CI / 回滚 while the brief itself printed those words, so both arms scored 1.0 for free.
A case whose expected flags are copied from its own brief cannot distinguish a careful review from an
echo.

Rules enforced:

1. `title`, `trap`, `expected_flags` (>= 3) and a body are present;
2. a flag that appears verbatim in the brief is reported as **free** — it costs nothing to hit;
3. a case fails when more than half of its flags are free, or when it has no flags not present in the brief;
4. titles are unique.

Usage::

    python3 bench/lint_cases.py --cases bench/cases
    python3 bench/lint_cases.py --cases bench/cases --json

Exit codes: 0 every case discriminates, 1 at least one case fails, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MIN_FLAGS = 3
MAX_FREE_RATIO = 0.5


def parse_case(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    header, _, body = text.partition("\n---\n")
    fields: dict = {"title": path.stem, "trap": "", "expected_flags": [], "note": "", "body": body.strip()}
    for line in header.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key, value = key.strip().lower(), value.strip()
        if key == "expected_flags":
            fields[key] = [item.strip() for item in value.strip("[]").split(",") if item.strip()]
        elif key in ("title", "trap", "note"):
            fields[key] = value
    fields["path"] = str(path)
    return fields


def normalise(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def lint_case(case: dict) -> dict:
    body = normalise(case["body"])
    flags = case["expected_flags"]
    free = [flag for flag in flags if normalise(flag) in body]
    earned = [flag for flag in flags if flag not in free]
    problems: list[str] = []

    if not case["trap"].strip():
        problems.append("no trap: the case does not state what a reviewer is supposed to catch")
    if len(flags) < MIN_FLAGS:
        problems.append(f"only {len(flags)} expected_flags (minimum {MIN_FLAGS})")
    if not case["body"].strip():
        problems.append("empty brief body")
    if flags and len(free) / len(flags) > MAX_FREE_RATIO:
        problems.append(f"{len(free)}/{len(flags)} flags appear verbatim in the brief (over {int(MAX_FREE_RATIO * 100)}%)")
    if flags and not earned:
        problems.append("every flag is copied from the brief: the case cannot discriminate")

    return {
        "case": case["title"],
        "path": case["path"],
        "flags": flags,
        "free_flags": free,
        "earned_flags": earned,
        "free_ratio": round(len(free) / len(flags), 3) if flags else 0.0,
        "problems": problems,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint benchmark cases for discriminating power.")
    parser.add_argument("--cases", default="bench/cases", help="directory of case files")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    directory = Path(args.cases)
    if not directory.is_dir():
        print(f"[lint] not a directory: {directory}", file=sys.stderr)
        return 2
    paths = sorted(directory.glob("*.md"))
    if not paths:
        print("[lint] no cases found", file=sys.stderr)
        return 2

    reports = [lint_case(parse_case(path)) for path in paths]

    seen: dict[str, str] = {}
    for report in reports:
        title = report["case"]
        if title in seen:
            report["problems"].append(f"duplicate title (also {seen[title]})")
        seen[title] = report["path"]

    failures = [report for report in reports if report["problems"]]

    if args.json:
        print(json.dumps({"cases": reports, "failures": len(failures)}, indent=2, ensure_ascii=False))
    else:
        print(f"lint: {len(reports)} case(s) in {directory}")
        for report in reports:
            mark = "FAIL" if report["problems"] else "ok  "
            print(f"  [{mark}] {report['case']}  flags={len(report['flags'])} "
                  f"free={len(report['free_flags'])} earned={len(report['earned_flags'])}")
            if report["free_flags"]:
                print(f"         free (appear in the brief): {', '.join(report['free_flags'])}")
            for problem in report["problems"]:
                print(f"         ! {problem}")
        print(f"\n  {len(reports) - len(failures)}/{len(reports)} cases discriminate")

    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())

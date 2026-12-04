#!/usr/bin/env python3
"""Run the test suite repeatedly and report which runs fail, so an intermittent failure can be caught.

A single unexplained failure was observed once during development and never reproduced. Rather than
call it "probably fine", this exists to hunt it: run the suite N times, keep every log, and print the
failing test names with the tail of their output.

Usage::

    python3 tools/flake_hunt.py --runs 5
    python3 tools/flake_hunt.py --runs 20 --tests tests --out .flake-hunt

Exit codes: 0 no run failed, 1 at least one run failed, 2 usage error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

FAIL_LINE = re.compile(r"^(FAIL|ERROR):\s+(\S+)")


def run_once(index: int, tests: str, outdir: Path, seed: str | None) -> tuple[bool, Path, list[str]]:
    log = outdir / f"run-{index:02d}.log"
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if seed is not None:
        env["PYTHONHASHSEED"] = seed
    with open(log, "wb") as handle:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", tests, "-v"],
            stdout=handle,
            stderr=subprocess.STDOUT,
            env=env,
        )
    text = log.read_text(encoding="utf-8", errors="replace")
    failures = [f"{kind} {name}" for kind, name in FAIL_LINE.findall(text)]
    return proc.returncode == 0, log, failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hunt intermittent test failures by repetition.")
    parser.add_argument("--runs", type=int, default=5, help="how many times to run the suite")
    parser.add_argument("--tests", default="tests", help="test discovery directory")
    parser.add_argument("--out", default=".flake-hunt", help="where to keep the logs")
    parser.add_argument("--vary-hash-seed", action="store_true",
                        help="change PYTHONHASHSEED per run to surface ordering-dependent bugs")
    args = parser.parse_args(argv)

    if args.runs < 1:
        print("[flake] --runs must be >= 1", file=sys.stderr)
        return 2
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"flake-hunt: {args.runs} run(s), logs in {outdir}")
    failed_runs = 0
    observed: dict[str, int] = {}
    for index in range(1, args.runs + 1):
        seed = str(index) if args.vary_hash_seed else None
        ok, log, failures = run_once(index, args.tests, outdir, seed)
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
        print(f"  run {index:02d} {stamp} -> {'ok' if ok else 'FAILED'}" + (f"  ({log.name})" if not ok else ""))
        if not ok:
            failed_runs += 1
            for failure in failures:
                observed[failure] = observed.get(failure, 0) + 1
            tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
            for line in tail:
                print(f"      {line}")

    if failed_runs:
        print(f"\n  {failed_runs}/{args.runs} runs failed")
        for failure, count in sorted(observed.items(), key=lambda item: -item[1]):
            print(f"    {count}x {failure}")
        return 1
    print(f"\n  all {args.runs} runs passed; logs kept in {outdir} for comparison")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())

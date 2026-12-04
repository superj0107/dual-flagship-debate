#!/usr/bin/env python3
"""Drive the debate arm of the benchmark through the packaged runner, then score it.

`run_bench.py` deliberately does not spend quota: it prepares the topic and config for the debate arm
and leaves the dispatch to you. This script closes that loop — for each case it calls
`skills/dual-flagship-debate/scripts/run_debate.py`, audits the result with `check_run.py`, and scores
the final round with the same scorer the baseline arm uses.

Two details that cost real money when wrong, both learned the hard way:

* the runner refuses an output directory that already exists, so the topic file is written **beside** the
  run directory, never inside it;
* `--reuse-existing` scores artifacts that are already on disk instead of dispatching again, so a crash
  during scoring does not silently re-spend four flagship calls.

Usage::

    python3 bench/run_debate_arm.py --cases bench/cases/split-monolith.md \
        --config debate.config.json --out out-fix/bench-debate

    # only the cases whose baseline answer missed a flag
    python3 bench/run_debate_arm.py --cases bench/cases --only-missed out-fix/bench-baseline \
        --config debate.config.json --out out-fix/bench-debate

Exit codes: 0 every case ran and scored, 1 a case failed to run or failed conformance, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RUNNER = REPO / "skills" / "dual-flagship-debate" / "scripts" / "run_debate.py"
CHECKER = REPO / "skills" / "dual-flagship-debate" / "scripts" / "check_run.py"

sys.path.insert(0, str(HERE))
import run_bench  # noqa: E402  (same directory: shared case parsing and scoring)


def missed_cases(baseline_out: Path) -> set[str]:
    """Case titles whose baseline answer missed at least one expected flag."""
    scorecard = baseline_out / "scorecard.json"
    if not scorecard.is_file():
        return set()
    payload = json.loads(scorecard.read_text(encoding="utf-8"))
    return {case["case"] for case in payload.get("cases", []) if not case.get("caught_trap")}


def final_round_text(run_dir: Path) -> str:
    """Concatenate the last round's answers: that is what the debate actually produced."""
    for tag in ("r2", "r1"):
        parts = sorted(run_dir.glob(f"{tag}-*.out.md"))
        texts = [part.read_text(encoding="utf-8", errors="replace") for part in parts]
        if texts:
            return "\n\n".join(texts)
    return ""


def run_case(case: dict, run_dir: Path, topic: Path, config: str, timeout: int) -> tuple[int, float, str]:
    """Dispatch one debate. Returns (returncode, seconds, stderr tail)."""
    started = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, str(RUNNER), "--config", config, "--topic", str(topic),
             "--rounds", "2", "--out-dir", str(run_dir)],
            capture_output=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 124, time.time() - started, f"timed out after {timeout}s"
    tail = ""
    if proc.returncode != 0:
        lines = (proc.stderr or proc.stdout or b"").decode("utf-8", "replace").strip().splitlines()[-6:]
        tail = "\n".join(lines)
    return proc.returncode, time.time() - started, tail


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the debate arm of the benchmark.")
    parser.add_argument("--cases", default="bench/cases", help="case directory or a single case file")
    parser.add_argument("--config", required=True, help="debate config passed to run_debate.py")
    parser.add_argument("--out", default="bench-out-debate", help="output directory")
    parser.add_argument("--only-missed", default=None,
                        help="a baseline output dir; only run cases whose baseline missed a flag")
    parser.add_argument("--reuse-existing", action="store_true",
                        help="score run directories that already contain Round 2 artifacts")
    parser.add_argument("--timeout", type=int, default=1800, help="per-case runner timeout (seconds)")
    parser.add_argument("--allow-dirty", action="store_true",
                        help="proceed even if the repository has uncommitted changes")
    args = parser.parse_args(argv)

    paths = sorted(Path(args.cases).glob("*.md")) if Path(args.cases).is_dir() else [Path(args.cases)]
    paths = [path for path in paths if path.is_file()]
    if not paths:
        print("[debate-arm] no cases found", file=sys.stderr)
        return 2

    selected = missed_cases(Path(args.only_missed)) if args.only_missed else None
    if selected is not None:
        paths = [path for path in paths if run_bench.parse_case(path)["title"] in selected]
        print(f"[debate-arm] baseline missed flags on {len(paths)} case(s)")
        if not paths:
            print("[debate-arm] nothing to run: the baseline caught every flag", file=sys.stderr)
            return 0

    if not args.allow_dirty:
        dirty = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain"], capture_output=True, text=True)
        if dirty.stdout.strip():
            print("[debate-arm] repository has uncommitted changes; the read-only guard would flag them as a "
                  "workspace change. Commit first, or pass --allow-dirty.", file=sys.stderr)
            return 2

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    failures = 0

    for path in paths:
        case = run_bench.parse_case(path)
        title = case["title"]
        run_dir = outdir / title
        topic = outdir / "_topics" / f"{title}.md"
        topic.parent.mkdir(parents=True, exist_ok=True)
        topic.write_text(case["body"], encoding="utf-8")

        reused = args.reuse_existing and any(run_dir.glob("r2-*.out.md"))
        if not reused and run_dir.exists():
            # The runner requires a fresh directory; a leftover from a crashed run must not block it.
            import shutil
            shutil.rmtree(run_dir, ignore_errors=True)
        if reused:
            print(f"  {title}: reusing existing artifacts in {run_dir}")
            returncode, seconds, tail = 0, 0.0, ""
        else:
            returncode, seconds, tail = run_case(case, run_dir, topic, args.config, args.timeout)
            if returncode != 0:
                print(f"  {title}: runner exited {returncode}", file=sys.stderr)
                for line in tail.splitlines():
                    print(f"    {line}", file=sys.stderr)

        audit = subprocess.run([sys.executable, str(CHECKER), "--run", str(run_dir), "--json"],
                               capture_output=True)
        score = run_bench.score_answer(final_round_text(run_dir), case)
        record = {
            "case": title,
            "arm": "debate",
            "calls": 0 if reused else 4,
            "seconds": round(seconds, 1),
            "runner_exit": returncode,
            "conformant": audit.returncode == 0,
            "sycophancy_flags": run_bench.sycophancy_flags(
                [p.read_text(encoding="utf-8", errors="replace") for p in sorted(run_dir.glob("r2-*.out.md"))]
            ),
            **score,
        }
        records.append(record)
        if returncode != 0 or not record["conformant"]:
            failures += 1
        print(f"  {title}: caught={record['caught_trap']} flags={record['flag_rate']} "
              f"conformant={record['conformant']} sycophancy={record['sycophancy_flags']} "
              f"{record['seconds']}s")

    scorecard = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "arm": "debate",
        "cases": records,
        "caught": sum(1 for r in records if r["caught_trap"]),
        "total": len(records),
        "conformant": sum(1 for r in records if r["conformant"]),
        "mean_flag_rate": round(sum(r["flag_rate"] for r in records) / len(records), 3) if records else 0.0,
        "total_seconds": round(sum(r["seconds"] for r in records), 1),
        "calls": sum(r["calls"] for r in records),
    }
    (outdir / "scorecard.json").write_text(json.dumps(scorecard, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n  debate arm: caught={scorecard['caught']}/{scorecard['total']} "
          f"conformant={scorecard['conformant']}/{scorecard['total']} "
          f"mean_flag_rate={scorecard['mean_flag_rate']} calls={scorecard['calls']} "
          f"time={scorecard['total_seconds']}s")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())

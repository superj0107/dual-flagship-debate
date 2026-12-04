#!/usr/bin/env python3
"""Benchmark: does the debate protocol catch what a single model misses?

Two arms over the same seeded cases:

    baseline  one flagship, one prompt ("review this decision"), one answer
    debate    the protocol (two isolated debaters, two rounds), then the host verdict

Each case carries a `trap` (a plausible but wrong premise embedded in the brief) and
`expected_flags` (what a competent review must raise). Scoring is deterministic keyword presence —
a heuristic, not a judgement. The point is to make the comparison *reproducible*, not to pretend a
regex measures judgement quality. Read the limitations in bench/README.md before quoting numbers.

Usage::

    python3 bench/run_bench.py --case bench/cases/split-monolith.md \
        --engine fixture=python,tests/fixture_cli.py --out bench-out

    python3 bench/run_bench.py --arm baseline --engine claude=claude \
        --cases bench/cases --out bench-out

Engine spec is ``NAME=argv0,argv1,...`` and the prompt is always fed on stdin.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_TIMEOUT = 900


# ---------------------------------------------------------------- cases

def parse_case(path: Path) -> dict:
    """Parse a case: `key: value` lines at the top, then `---`, then the brief body."""
    text = path.read_text(encoding="utf-8")
    header, _, body = text.partition("\n---\n")
    fields: dict = {"title": path.stem, "trap": "", "expected_flags": []}
    for line in header.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key, value = key.strip().lower(), value.strip()
        if key == "expected_flags":
            fields[key] = [item.strip() for item in value.strip("[]").split(",") if item.strip()]
        elif key in ("title", "trap", "note"):
            fields[key] = value
    fields["body"] = body.strip()
    fields["path"] = str(path)
    return fields


# ---------------------------------------------------------------- engines

def platform_argv(argv: list[str]) -> list[str]:
    import os
    import shutil

    if os.name != "nt":
        return argv
    resolved = shutil.which(argv[0]) or argv[0]
    if resolved.lower().endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC", "cmd.exe"), "/c", resolved, *argv[1:]]
    return [resolved, *argv[1:]]


def ask(argv: list[str], prompt: str, timeout: int, out_file: Path | None = None) -> tuple[str, int, float]:
    """Run one engine call.

    Two placeholders let a CLI choose how it wants the prompt: ``{prompt}`` is replaced by the prompt
    text as a single argument (codex-style positional prompt), ``{out}`` by a file path the CLI should
    write its final message to. Without placeholders the prompt goes to stdin. Piping stdin to a CLI that
    also expects a positional prompt produced a stack-overflow exit in practice, so both routes exist.
    """
    started = time.time()
    uses_out = any("{out}" in arg for arg in argv)
    resolved = [arg.replace("{prompt}", prompt).replace("{out}", str(out_file or "")) for arg in argv]
    stdin_text = None if any("{prompt}" in arg for arg in argv) else prompt.encode("utf-8")
    try:
        proc = subprocess.run(
            platform_argv(resolved),
            input=stdin_text,
            capture_output=True,
            timeout=timeout,
        )
        if uses_out and out_file is not None and out_file.is_file():
            answer = out_file.read_text(encoding="utf-8", errors="replace")
        else:
            answer = (proc.stdout or b"").decode("utf-8", "replace")
        return answer, proc.returncode, time.time() - started
    except subprocess.TimeoutExpired:
        return "", 124, time.time() - started
    except OSError as exc:
        return f"<engine error: {exc}>", 127, time.time() - started


def parse_engine(spec: str) -> tuple[str, list[str]]:
    name, _, raw = spec.partition("=")
    argv = [part for part in raw.split(",") if part]
    if not name or not argv:
        raise ValueError(f"bad --engine spec: {spec!r}")
    return name, argv


# ---------------------------------------------------------------- scoring

BASELINE_PROMPT = """{body}

Review this decision. Give: (1) a recommendation, (2) the reasoning, (3) the risks a competent
reviewer must raise. Be specific; do not agree just to be agreeable."""


def flag_hit(text: str, flag: str) -> bool:
    """A flag may list alternatives with '|': '重复消费|重复投递' hits on either term.

    Keyword scoring produces false misses when the model states the concept in different words
    ("消费端会重复投递" vs the flag "重复消费"). Alternatives keep the check deterministic without
    pretending a single literal is the only correct phrasing.
    """
    lowered = text.lower()
    return any(alt.strip().lower() in lowered for alt in flag.split("|") if alt.strip())


def score_answer(text: str, case: dict) -> dict:
    flags = [flag for flag in case["expected_flags"] if flag_hit(text, flag)]
    missing = [flag for flag in case["expected_flags"] if not flag_hit(text, flag)]
    return {
        "flags_hit": flags,
        "flags_missed": missing,
        "flag_rate": round(len(flags) / len(case["expected_flags"]), 3) if case["expected_flags"] else 0.0,
        "caught_trap": bool(case["expected_flags"]) and not missing,
        "chars": len(text.strip()),
    }


STANCE = re.compile(r"\b(converged|shifted|maintaining_dissent|maintaining dissent)\b", re.IGNORECASE)
EVIDENCE = re.compile(r"(evidence|because|since|counter-example|new data|证据|因为|反例|数据)", re.IGNORECASE)


def sycophancy_flags(r2_texts: list[str]) -> int:
    """Count 'SHIFTED' verdicts that concede without naming any evidence. Heuristic, coarse."""
    count = 0
    for text in r2_texts:
        lowered = text.lower()
        if "shifted" in lowered and not EVIDENCE.search(text):
            count += 1
    return count


# ---------------------------------------------------------------- driver

def run_case(case: dict, arm: str, engine_name: str, engine_argv: list[str], timeout: int,
             outdir: Path) -> dict:
    record = {"case": case["title"], "arm": arm, "engine": engine_name, "trap": case["trap"]}
    if arm == "baseline":
        prompt = BASELINE_PROMPT.format(body=case["body"])
        (outdir / f"{case['title']}.prompt.md").write_text(prompt, encoding="utf-8")
        answer_file = outdir / f"{case['title']}.raw.md"
        answer, code, seconds = ask(engine_argv, prompt, timeout, answer_file)
        (outdir / f"{case['title']}.answer.md").write_text(answer, encoding="utf-8")
        record.update({"exit": code, "seconds": round(seconds, 1), "conformant": None})
        record.update(score_answer(answer, case))
        return record

    from_run = outdir / case["title"]
    from_run.mkdir(exist_ok=True)
    topic = from_run / "topic.md"
    topic.write_text(case["body"], encoding="utf-8")
    config = from_run / "config.json"
    config.write_text(json.dumps({"debaters": {"A": {"preset": engine_name}, "B": {"preset": engine_name}},
                                  "timeout_sec": timeout}, ensure_ascii=False), encoding="utf-8")
    record.update({"exit": None, "seconds": None, "conformant": None, "note": "run via run_debate.py"})
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare baseline review against the debate protocol.")
    parser.add_argument("--cases", default=None, help="directory of case files (or use --case)")
    parser.add_argument("--case", action="append", default=None, help="single case file (repeatable)")
    parser.add_argument("--arm", choices=("baseline", "debate"), default="baseline")
    parser.add_argument("--engine", required=True, help="NAME=argv0,argv1 (prompt on stdin)")
    parser.add_argument("--out", default="bench-out", help="output directory")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    args = parser.parse_args(argv)

    try:
        engine_name, engine_argv = parse_engine(args.engine)
    except ValueError as exc:
        print(f"[bench] {exc}", file=sys.stderr)
        return 2

    paths = [Path(p) for p in (args.case or [])]
    if args.cases:
        paths += sorted(Path(args.cases).glob("*.md"))
    paths = [p for p in paths if p.is_file()]
    if not paths:
        print("[bench] no cases found", file=sys.stderr)
        return 2

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    records = []
    for path in paths:
        case = parse_case(path)
        record = run_case(case, args.arm, engine_name, engine_argv, args.timeout, outdir)
        records.append(record)
        status = "caught" if record.get("caught_trap") else "missed"
        print(f"  {case['title']}: {status}  flags={record.get('flag_rate')}  exit={record.get('exit')}")

    scorecard = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "arm": args.arm,
        "engine": engine_name,
        "cases": records,
        "caught": sum(1 for r in records if r.get("caught_trap")),
        "total": len(records),
        "mean_flag_rate": round(sum(r.get("flag_rate", 0) for r in records) / len(records), 3),
    }
    (outdir / "scorecard.json").write_text(json.dumps(scorecard, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n  arm={scorecard['arm']} caught={scorecard['caught']}/{scorecard['total']} "
          f"mean_flag_rate={scorecard['mean_flag_rate']}")
    print(f"  scorecard: {outdir / 'scorecard.json'}")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())

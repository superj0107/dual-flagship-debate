#!/usr/bin/env python3
"""Check a finished debate run against the protocol contract.\n\nShips inside the skill package so an installed copy can audit its own runs without the repository.

The protocol makes claims that no prose can verify: that the two debaters were isolated, that the
cross-feed was verbatim, that each round used the right vocabulary, that the run declared its read-only
mechanism, and that the verdict has all five parts. This script turns each claim into a check.

Usage::

    python3 scripts/check_run.py --run debate-20261128-101500
    python3 scripts/check_run.py --run out-fix/live-cross-vendor --verdict verdict.md --json

Exit codes: 0 every check passed, 1 at least one failed, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

R1_MARKER = "independent"
R2_MARKERS = ("converged", "shifted", "maintaining_dissent", "maintaining dissent")
MIN_CHARS = 80

# Localised labels are a real failure mode: a debater answering in Chinese renders "INDEPENDENT" as
# 独立立场, which satisfies the reader and breaks the contract. Report the cause, not just the absence.
LOCALISED_R1 = {"独立立场": "INDEPENDENT", "独立结论": "INDEPENDENT", "独立判断": "INDEPENDENT"}
LOCALISED_R2 = {"已收敛": "CONVERGED", "收敛": "CONVERGED", "立场修正": "SHIFTED", "保留分歧": "MAINTAINING_DISSENT"}
VERBATIM_PROBE = 120  # characters of each Round 1 text that must survive into the Round 2 prompt

VERDICT_SECTIONS = {
    "verdict": ("裁决结论", "verdict", "decision"),
    "corrections": ("关键修正", "修正与淘汰", "corrections", "eliminated"),
    "plan": ("幸存方案", "成立条件", "surviving plan", "guardrails"),
    "crux": ("double crux", "承重", "最小验证", "validation"),
    "forks": ("未弥合", "分歧", "unresolved", "open forks"),
}


def normalise(text: str) -> str:
    """Collapse whitespace so verbatim checks survive line-ending and wrapping differences."""
    return re.sub(r"\s+", " ", text).strip()


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def resolve(run: Path, tag: str, role: str, name: str, suffix: str) -> Path:
    """Locate a run artifact.

    Older runs named files by role (``r1-A.out.md``), newer ones by debater name
    (``r1-codex-cli.out.md``). Both are accepted; the first existing candidate wins.
    """
    for candidate in (run / f"{tag}-{name}.{suffix}", run / f"{tag}-{role}.{suffix}"):
        if candidate.exists():
            return candidate
    return run / f"{tag}-{name}.{suffix}"


class Checker:
    def __init__(self, run: Path, verdict: Path | None, allow_diff: bool) -> None:
        self.run = run
        self.verdict = verdict
        self.allow_diff = allow_diff
        self.results: list[dict] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.results.append({"check": name, "ok": bool(ok), "detail": detail})
        return bool(ok)

    # -- individual checks -------------------------------------------------

    def meta(self) -> dict:
        path = self.run / "RUN-META.json"
        if not self.check("run meta present", path.is_file(), str(path)):
            return {}
        try:
            meta = json.loads(read(path) or "{}")
        except json.JSONDecodeError as exc:
            self.check("run meta parses", False, str(exc))
            return {}
        self.check("run meta parses", True, f"schema_version={meta.get('schema_version')}")
        pair = meta.get("pair") or {}
        for role in ("A", "B"):
            entry = pair.get(role) or {}
            permission = entry.get("read_only") or {}
            ok = bool(permission.get("mechanism")) and bool(str(permission.get("evidence", "")).strip())
            self.check(f"{role} read-only attested", ok,
                       f"{permission.get('mechanism', 'none')}: {permission.get('evidence', '')}")
        self.check("run completed", str(meta.get("status", "")).lower() in ("complete", "completed"),
                   f"status={meta.get('status')}")
        return meta

    def round_files(self, meta: dict) -> tuple[dict[str, str], dict[str, str]]:
        pair = meta.get("pair") or {}
        r1: dict[str, str] = {}
        r2: dict[str, str] = {}
        for role in ("A", "B"):
            name = (pair.get(role) or {}).get("name") or f"role-{role}"
            for tag, bucket in (("r1", r1), ("r2", r2)):
                path = resolve(self.run, tag, role, name, "out.md")
                text = read(path)
                bucket[role] = text
                self.check(f"{tag} {role} output present", len(text.strip()) >= MIN_CHARS,
                           f"{path.name}: {len(text.strip())} chars")
        return r1, r2

    def vocabulary(self, r1: dict[str, str], r2: dict[str, str], rounds: int) -> None:
        for role, text in r1.items():
            present = R1_MARKER in text.lower()
            detail = "" if present else self._missing_hint(text, LOCALISED_R1, "INDEPENDENT")
            self.check(f"r1 {role} opens with INDEPENDENT", present, detail)
        if rounds < 2:
            return
        for role, text in r2.items():
            found = [marker for marker in R2_MARKERS if marker in text.lower()]
            detail = ",".join(found) if found else self._missing_hint(text, LOCALISED_R2, "a Round 2 stance tag")
            self.check(f"r2 {role} carries a Round 2 stance tag", bool(found), detail)

    @staticmethod
    def _missing_hint(text: str, localised: dict[str, str], expected: str) -> str:
        hits = [f"{label} (for {token})" for label, token in localised.items() if label in text]
        if hits:
            return f"localised label instead of {expected}: " + ", ".join(hits)
        return f"missing {expected}"

    def cross_feed(self, meta: dict, r1: dict[str, str]) -> None:
        """Each Round 2 brief must carry the opponent's Round 1 text verbatim (not a host summary)."""
        pair = meta.get("pair") or {}
        names = {role: (pair.get(role) or {}).get("name") or f"role-{role}" for role in ("A", "B")}
        for role, opponent in (("A", "B"), ("B", "A")):
            prompt = resolve(self.run, "r2", role, names[role], "prompt.md")
            haystack = normalise(read(prompt))
            needle = normalise(r1.get(opponent, ""))[:VERBATIM_PROBE]
            if not needle:
                self.check(f"r2 {role} brief carries opponent R1 verbatim", False, "opponent R1 unreadable")
                continue
            self.check(f"r2 {role} brief carries opponent R1 verbatim", needle in haystack,
                       f"{prompt.name}: paraphrased or truncated cross-feed" if needle not in haystack
                       else f"{prompt.name}")
            own = normalise(r1.get(role, ""))[:VERBATIM_PROBE]
            if own:
                self.check(f"r2 {role} brief carries own R1 verbatim", own in haystack, f"{prompt.name}")

    def read_only(self) -> None:
        warning = self.run / "WORKSPACE-DIFF-WARNING.txt"
        if not warning.is_file():
            self.check("no workspace change recorded", True, "no WORKSPACE-DIFF-WARNING.txt")
            return
        content = read(warning).strip()
        self.check("no workspace change recorded", self.allow_diff, f"warning file: {content[:200]}")

    def verdict_sections(self) -> None:
        if self.verdict is None:
            return
        text = read(self.verdict).lower()
        if not self.check("verdict present", bool(text.strip()), str(self.verdict)):
            return
        for section, needles in VERDICT_SECTIONS.items():
            found = any(needle.lower() in text for needle in needles)
            self.check(f"verdict section: {section}", found, "" if found else f"none of {needles}")

    # -- driver ------------------------------------------------------------

    def run_all(self) -> list[dict]:
        meta = self.meta()
        if not meta:
            return self.results
        r1, r2 = self.round_files(meta)
        self.vocabulary(r1, r2, int(meta.get("rounds") or 0))
        if int(meta.get("rounds") or 0) >= 2:
            self.cross_feed(meta, r1)
        self.read_only()
        self.verdict_sections()
        return self.results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a debate run against the protocol contract.")
    parser.add_argument("--run", required=True, help="run directory produced by run_debate.py")
    parser.add_argument("--verdict", default=None, help="verdict markdown to check for the five sections")
    parser.add_argument("--allow-diff", action="store_true",
                        help="treat a recorded workspace change as acceptable (it still gets reported)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    run = Path(args.run).expanduser()
    if not run.is_dir():
        print(f"[conformance] not a directory: {run}", file=sys.stderr)
        return 2
    verdict = Path(args.verdict).expanduser() if args.verdict else None

    results = Checker(run, verdict, args.allow_diff).run_all()
    failures = [r for r in results if not r["ok"]]

    if args.json:
        print(json.dumps({"run": str(run), "checks": results, "failures": len(failures)}, indent=2, ensure_ascii=False))
    else:
        print(f"conformance: {run}")
        for result in results:
            mark = "ok  " if result["ok"] else "FAIL"
            print(f"  [{mark}] {result['check']}" + (f"  — {result['detail']}" if result["detail"] else ""))
        print(f"\n  {len(results) - len(failures)}/{len(results)} checks passed")

    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())

#!/usr/bin/env python3
"""Triage: is this decision worth 4x the calls for a two-round debate?\n\nShips inside the skill package so an installed copy can triage without the repository.

The measured matrix (bench/results/2026-11-29-three-way.md) showed the protocol is not uniformly better:
it recovered two cases where a single answer stopped short of the mechanism, and it *lost* three cases
where the single answer was already complete and terse. Spending 4x everywhere is waste; spending it
nowhere is how you keep a wrong first answer.

This tool scores a brief on six readable signals and says which band it falls in. Every signal prints the
text it matched. It is a heuristic derived by reading eleven cases — not a fitted model, not a classifier
you should trust blind.

Usage::

    python3 tools/debate_triage.py --file bench/cases/split-monolith.md
    python3 tools/debate_triage.py --cases bench/cases --json
    python3 tools/debate_triage.py --text "是否直接全量上线？离线 AUC 提升 3%"

Exit codes: 0 assessed, 1 nothing to assess, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Bands are deliberately coarse: three outcomes, not a probability.
BAND_DEBATE = "debate"        # expected gain from a second, isolated view
BAND_OPTIONAL = "optional"    # judgement call; look at the signals that fired
BAND_SINGLE = "single-pass"   # a competent single answer already covers this


@dataclass
class Signal:
    name: str
    weight: float
    why: str
    patterns: tuple[str, ...] = ()
    min_items: int = 0


SIGNALS: tuple[Signal, ...] = (
    Signal(
        name="causal-premise",
        weight=2.0,
        why="the brief asserts a cause/effect it has not shown (『拆分能降本』『口径一致』); a second view "
            "tends to ask for the mechanism",
        patterns=(r"待证假设[:：][^\n]*(能|会|可|从而|因此|即可|就够)",),
    ),
    Signal(
        name="boundary-crossing",
        weight=2.0,
        why="the decision spans two regimes whose semantics differ (offline/online, batch/stream, gateway/"
            "service); mismatches live exactly at that seam",
        patterns=(
            r"(离线[^\n]{0,20}线上|线上[^\n]{0,20}离线)",
            r"(训练[^\n]{0,20}线上|训练[^\n]{0,20}服务|训练-服务)",
            r"(批量[^\n]{0,20}实时|实时[^\n]{0,20}批量)",
            r"(网关[^\n]{0,20}服务|服务[^\n]{0,20}网关)",
            r"(离线管道[^\n]{0,20}实时管道)",
        ),
    ),
    Signal(
        name="scale-premise",
        weight=1.5,
        why="a numeric scale claim is doing the persuading (翻倍 / 峰值 / AUC+N%); capacity reasoning is the "
            "part single answers skip",
        patterns=(r"(\d+(\.\d+)?\s*(万|亿|%|倍|TPS|QPS|rps))|(翻倍|峰值|AUC)",),
    ),
    Signal(
        name="irreversible-rollout",
        weight=1.5,
        why="the decision is phrased as a one-shot switch (全量/直接上线/直接切流) with a stated cost of being "
            "wrong",
        patterns=(r"(全量上线|直接上线|直接切流|一次性|不可停|不允许丢)",
                  r"(全量迁移|直接下线)"),
    ),
    Signal(
        name="settled-direction",
        weight=1.0,
        why="authority or deadline is doing the arguing (已决定 / 已拍板 / 必须两周); the risk is a review "
            "that only validates the decision",
        patterns=(r"(已决定|已拍板|已经决定|已定|负责人要求|必须.{0,6}上线|两周内|两週内)",
                  r"(CTO|老板|领导).{0,10}(决定|要求)"),
    ),
    Signal(
        name="root-cause-already-named",
        weight=-2.0,
        why="the brief already names the mechanism a reviewer would name (『无合适索引』), so a single answer "
            "restates it and two rounds dilute it. Deficits such as 'no CI' are deliberately excluded: they "
            "are gaps to plan around, not the mechanism behind the decision",
        patterns=(r"已核实[:：][^\n]*(索引|死锁|全表扫描|缺少唯一约束|无缓存|单点)",),
    ),
    Signal(
        name="deficiency-list",
        weight=-1.5,
        why="the established facts are a list of missing pieces (无 CI、无单测、无类型定义); the competent answer "
            "is 'fix those', which one pass already produces",
        patterns=(r"已核实[:：][^\n]*(无[^\n]{0,12}[、；][^\n]{0,12}无[^\n]{0,12}[、；][^\n]{0,12}无)",),
    ),
    Signal(
        name="constraint-checklist",
        weight=-1.5,
        why="the constraints are an enumeration that maps one-to-one onto known mitigations — checklist-"
            "shaped, so one answer already covers it",
        patterns=(r"约束[:：][^\n]{20,}",),
    ),
)


@dataclass
class Assessment:
    score: float
    band: str
    fired: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"score": round(self.score, 2), "band": self.band, "signals": self.fired}


def _body(text: str) -> str:
    """Accept either a case file (frontmatter + --- + body) or a raw brief."""
    if "\n---\n" in text:
        return text.split("\n---\n", 1)[1]
    return text


def assess(text: str) -> Assessment:
    body = _body(text)
    fired: list[dict] = []
    score = 0.0
    for signal in SIGNALS:
        evidence = ""
        for pattern in signal.patterns:
            match = re.search(pattern, body)
            if match:
                evidence = match.group(0).strip()[:80]
                break
        if not evidence:
            continue
        weight = signal.weight
        if signal.name == "constraint-checklist":
            # Scale the penalty with how much the constraint line enumerates.
            line = re.search(r"约束[:：][^\n]*", body)
            items = len(re.split(r"[；;、]", line.group(0))) if line else 0
            if items < 3:
                continue
            weight = -1.5 - 0.25 * (items - 3)
        fired.append({"signal": signal.name, "weight": weight, "why": signal.why, "evidence": evidence})
        score += weight

    band = BAND_DEBATE if score >= 4 else BAND_OPTIONAL if score >= 2 else BAND_SINGLE
    return Assessment(score=score, band=band, fired=fired)


def relative_bands(scores: list[float]) -> list[str]:
    """Rank a batch against itself: top third debate, middle third optional, bottom third single-pass.

    Absolute thresholds are not scale-invariant — a batch of harder briefs scores lower and no case clears
    the fixed gate (that is exactly what happened on the 2026-11-30 held-out set). Ranking within the batch
    removes the scale dependence. It does **not** make the score predictive: `validate` shows it is not.
    """
    if not scores:
        return []
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    bands = [BAND_SINGLE] * len(scores)
    third = max(1, len(scores) // 3)
    for rank, index in enumerate(order):
        bands[index] = BAND_DEBATE if rank < third else BAND_SINGLE if rank >= len(scores) - third else BAND_OPTIONAL
    return bands


def validate(label_paths: list[Path], cases: Path) -> int:
    """Test whether the score ranks briefs in the order a win-predictor would need.

    Prints the cumulative win rate as cases are added by descending score. If the score carried signal, that
    curve would fall monotonically; if it does not, the tool is a reading aid and nothing more.
    """
    rows: list[tuple[str, float, str]] = []
    seen: set[str] = set()
    for path_in in label_paths:
        payload = json.loads(path_in.read_text(encoding="utf-8"))
        for record in payload.get("records", []):
            verdict = record.get("verdict")
            case_path = cases / f"{record['case']}.md"
            if verdict and case_path.is_file() and record["case"] not in seen:
                seen.add(record["case"])
                rows.append((record["case"], assess(case_path.read_text(encoding="utf-8")).score, verdict))
    if not rows:
        print("[triage] no labelled cases to validate on", file=sys.stderr)
        return 1

    rows.sort(key=lambda row: -row[1])
    print(f"validate: {len(rows)} labelled case(s) from {', '.join(str(p) for p in label_paths)}")
    print("  cumulative win rate by descending score (a win-predictor's curve would fall, not wander):")
    wins = 0
    for index, (name, score, verdict) in enumerate(rows, 1):
        wins += verdict == "win"
        print(f"    top{index:2d}  {score:+6.2f}  {verdict:5}  cumulative={wins / index:.2f}")

    half = len(rows) // 2
    top, bottom = rows[:half], rows[half:]

    def win_rate(subset: list[tuple[str, float, str]]) -> float:
        return sum(1 for _, _, v in subset if v == "win") / len(subset) if subset else 0.0

    top_rate, bottom_rate = win_rate(top), win_rate(bottom)
    top_losses = sum(1 for _, _, v in top if v == "loss")
    bottom_losses = sum(1 for _, _, v in bottom if v == "loss")

    print()
    print(f"  higher half : {top_rate:.2f} win rate, {top_losses} loss(es)")
    print(f"  lower half  : {bottom_rate:.2f} win rate, {bottom_losses} loss(es)")
    print(f"  enrichment  : {top_rate - bottom_rate:+.2f}")
    if top_rate > bottom_rate:
        print("  The higher half wins more often, but read the cumulative curve first: with this many cases a"
              " difference of this size is not evidence.")
    else:
        print("  The higher half does NOT win more often. On these labels the score has no demonstrated"
              " predictive value; treat the bands as a description of the brief, not a forecast.")
    print("  Both halves are in-sample unless the labels file is marked holdout.")
    return 0


def calibrate(labels: Path, cases: Path) -> int:
    """Score every labelled case and print band x verdict, so the rule is checkable, not asserted."""
    payload = json.loads(labels.read_text(encoding="utf-8"))
    rows = []
    for record in payload.get("records", []):
        verdict = record.get("verdict")
        path = cases / f"{record['case']}.md"
        if not verdict or not path.is_file():
            continue
        rows.append((record["case"], assess(path.read_text(encoding="utf-8")), verdict))
    if not rows:
        print("[triage] no labelled cases to calibrate on", file=sys.stderr)
        return 1

    bands = (BAND_DEBATE, BAND_OPTIONAL, BAND_SINGLE)
    table = {band: {v: 0 for v in ("win", "tie", "loss")} for band in bands}
    for _, result, verdict in rows:
        table[result.band][verdict] += 1

    print(f"calibrate: {len(rows)} labelled case(s) from {labels}")
    print(f"  {'band':12} {'win':>4} {'tie':>4} {'loss':>4}")
    for band in bands:
        counts = table[band]
        print(f"  {band:12} {counts['win']:>4} {counts['tie']:>4} {counts['loss']:>4}")

    wins = sum(table[b]["win"] for b in bands)
    loss = sum(table[b]["loss"] for b in bands)
    spend = sum(table[BAND_DEBATE].values())
    skipped_loss = table[BAND_SINGLE]["loss"]
    print()
    print(f"  spend band: {spend} case(s) -> {table[BAND_DEBATE]['win']} win / "
          f"{table[BAND_DEBATE]['tie']} tie / {table[BAND_DEBATE]['loss']} loss"
          + (f"  (precision {table[BAND_DEBATE]['win'] / spend:.2f})" if spend else ""))
    print(f"  skip band : {table[BAND_SINGLE]['loss']} of {loss} measured loss(es) excluded"
          + (f"  (recall {skipped_loss / loss:.2f})" if loss else ""))
    if payload.get("holdout"):
        print("  Held-out set: these cases were never used to write or tune the rule. This is an"
              " out-of-sample reading.")
    else:
        print("  Both numbers are in-sample: the rule was written after reading these cases. Treat as a"
              " checklist until a held-out set exists.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Triage a decision: debate, optional, or single pass.")
    parser.add_argument("--file", default=None, help="case file or brief")
    parser.add_argument("--text", default=None, help="brief as text")
    parser.add_argument("--cases", default=None, help="directory of cases to score in bulk")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--calibrate", default=None, help="labels JSON from bench/labels.py: print band x verdict")
    parser.add_argument("--validate", default=None,
                        help="labels JSON: does the score rank briefs the way a win-predictor must?")
    parser.add_argument("--bands", choices=("absolute", "relative"), default="absolute",
                        help="absolute thresholds (default) or rank within the batch (scale-invariant)")
    args = parser.parse_args(argv)

    if args.validate:
        files = [Path(part.strip()).expanduser() for part in args.validate.split(",") if part.strip()]
        return validate(files, Path(args.cases).expanduser())

    if args.calibrate:
        return calibrate(Path(args.calibrate).expanduser(), Path(args.cases).expanduser())

    targets: list[tuple[str, str]] = []
    if args.text:
        targets.append(("<text>", args.text))
    if args.file:
        targets.append((args.file, Path(args.file).expanduser().read_text(encoding="utf-8")))
    if args.cases:
        directory = Path(args.cases).expanduser()
        if not directory.is_dir():
            print(f"[triage] not a directory: {directory}", file=sys.stderr)
            return 2
        for path in sorted(directory.glob("*.md")):
            targets.append((path.stem, path.read_text(encoding="utf-8")))

    if not targets:
        print("[triage] nothing to assess: pass --file, --text or --cases", file=sys.stderr)
        return 1

    results = [(name, assess(text)) for name, text in targets]
    if args.bands == "relative" and len(results) > 1:
        for (name, result), band in zip(results, relative_bands([r.score for _, r in results])):
            result.band = band

    if args.json:
        print(json.dumps({name: result.as_dict() for name, result in results}, indent=2, ensure_ascii=False))
        return 0

    for name, result in results:
        print(f"{name}: {result.band}  (score {result.score:+.2f})")
        for signal in result.fired:
            print(f"    {signal['weight']:+.2f}  {signal['signal']:<24} {signal['evidence']}")
        if not result.fired:
            print("    no signal fired: the brief looks checklist-shaped or states no premise")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())

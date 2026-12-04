# Bench — does the debate catch what one model misses?

Two arms, same cases, same engine budget per case:

| Arm | What runs |
|---|---|
| `baseline` | one flagship, one prompt ("review this decision"), one answer |
| `debate` | the protocol — two isolated debaters, two rounds, host verdict |

Each case embeds a **trap**: a plausible but wrong premise that a single model tends to accept,
plus `expected_flags` — the considerations a competent review has to raise. Scoring is keyword
presence, deterministic and reproducible.

## Honest limitations — read before quoting numbers

- **Keyword scoring is coarse.** A model that writes "团队只有 2 人，运维面会扩大" hits two flags; a
  better answer that phrases it as "on-call load triples" hits none. Treat `flag_rate` as a lower bound
  on quality, not a measurement of it.
- **n is small and hand-written.** Three cases prove the harness works, not that the protocol is
  better in general. Publishing a claim needs ≥20 cases and re-runs across model versions.
- **The trap is authored by the same person who wrote the protocol.** That is a conflict of interest;
  prefer cases contributed by someone who expects the protocol to fail.
- **Cost asymmetry is real.** The debate arm spends ~4× the calls of the baseline arm. Any comparison
  must report time and call count next to quality, or it is marketing.

## First measured run — a tie, published anyway

[`results/2026-11-28-split-monolith.md`](results/2026-11-28-split-monolith.md): baseline and debate both scored 1.0 on`split-monolith`. A single flagship already names the team size, the ops surface, the missing CI and the missing
rollback path — the trap is too easy, and the debate arm spent 4x the calls for zero measured gain.
Kept in the repository because a benchmark that only publishes wins is not a benchmark.

## Measured results

**[`results/2026-11-29-three-way.md`](results/2026-11-29-three-way.md)** — all three arms on all 11 cases,
66 flagship calls:

| Arm | Caught all flags | Mean flag rate | Calls |
|---|---|---|---|
| claude-baseline | **8/11** | **0.886** | 11 |
| codex-baseline | 2/11 | 0.682 | 11 |
| debate (two rounds) | 7/11 | **0.886** | 44 |

**The protocol did not beat the better single model here.** It wins where one answer stops short of the
mechanism (`split-monolith` +0.50, `offline-auc-to-prod` +0.25), loses where the single answer was already
complete and terse (`cache`, `npm`, `ship-in-two-weeks` −0.25 each), and one case is missed by all three
arms. Conformance 11/11, evidence-free stance flips 1.

Earlier: [`results/2026-11-28-matrix.md`](results/2026-11-28-matrix.md) — the partial run that flattered the
protocol by dispatching debate only on cases the baseline missed. Kept, with the correction noted.

## Case quality gate

A case whose expected flags are copied from its own brief cannot discriminate — the first measured run
tied for exactly that reason. `bench/lint_cases.py` enforces the bar: a flag that appears verbatim in the
brief counts as **free**, and a case fails when more than half of its flags are free, or when it has no
earned flag at all.

```bash
python3 bench/lint_cases.py --cases bench/cases
```

Current suite: **11 cases, 11/11 discriminating** (two carry one free flag each, both under the
threshold). CI runs this on every push.

## Run it

```bash
# baseline with a real CLI (prompt on stdin)
python3 bench/run_bench.py --arm baseline --engine claude=claude --cases bench/cases --out bench-out

# no network, no model cost — proves the harness end to end
python3 bench/run_bench.py --arm baseline \
  --engine fixture=python,bench/fixture_engine.py --cases bench/cases --out bench-out
```

`bench/run_bench.py --arm debate` writes the per-case config and topic; drive it through
`skills/dual-flagship-debate/scripts/run_debate.py`, then score the host verdict. Wiring that
end-to-end is deliberately left to the operator so the benchmark cannot silently spend your quota.

## Output

`bench-out/scorecard.json` — per-case `flags_hit` / `flags_missed` / `caught_trap` / `chars`, plus
`caught` and `mean_flag_rate` in aggregate. Nothing is uploaded.

## Adding a case

```markdown
title: short-slug
trap: the wrong premise the brief quietly asserts
expected_flags: term, term, term
note: what a competent review must do, so a human can audit the scoring
---
<the brief itself, with a Step 0 baseline>
```

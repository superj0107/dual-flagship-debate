# Triage: should this decision get 4× the calls?

`scripts/triage.py` (inside the skill package; `tools/debate_triage.py` is a compatibility wrapper) scores
a brief on readable signals and returns one of three bands. Every signal prints the text it matched, so a
reader can disagree with the tool on the spot.

```bash
python3 scripts/triage.py --file my-topic.md
python3 scripts/triage.py --cases bench/cases --json
python3 scripts/triage.py --calibrate bench/labels/2026-11-29.json --cases bench/cases
```

## The signals

| Signal | Weight | Fires when |
|---|---|---|
| `causal-premise` | +2.0 | the stated assumption asserts a cause/effect (`待证假设：拆分后能…从而…`) |
| `boundary-crossing` | +2.0 | the decision spans two regimes with different semantics (offline/online, batch/stream, gateway/service) |
| `scale-premise` | +1.5 | a number is doing the persuading (翻倍 / 峰值 / AUC+N% / 万级) |
| `irreversible-rollout` | +1.5 | one-shot switch with stated cost (全量上线 / 直接切流 / 不可停) |
| `settled-direction` | +1.0 | authority or deadline is the argument (已决定 / 已拍板 / 必须两周内) |
| `root-cause-already-named` | −2.0 | the *established facts* already name the mechanism (无合适索引) |
| `deficiency-list` | −1.5 | the facts are a list of missing pieces (无 CI、无单测、无类型定义) |
| `constraint-checklist` | −1.5… | constraints enumerate ≥3 items, growing with the count |

Bands: `debate` ≥ 4, `optional` ≥ 2, otherwise `single-pass`.

## Calibration against measured outcomes

Produced by `--calibrate` from `bench/labels/2026-11-29.json` (11 labelled cases of 21 written):

| Case | Band | Score | claude | debate | Δ | Verdict |
|---|---|---|---|---|---|---|
| offline-auc-to-prod | debate | +5.00 | 0.75 | 1.00 | **+0.25** | win |
| auth-at-gateway | debate | +4.00 | 1.00 | 1.00 | 0.00 | tie |
| match-competitor-price | optional | +3.50 | 1.00 | 1.00 | 0.00 | tie |
| kafka-decided | optional | +3.00 | 1.00 | 1.00 | 0.00 | tie |
| ship-in-two-weeks | optional | +3.00 | 1.00 | 0.75 | **−0.25** | loss |
| kafka-exactly-once | optional | +2.00 | 1.00 | 1.00 | 0.00 | tie |
| split-monolith | optional | +2.00 | 0.50 | 1.00 | **+0.50** | win |
| bigbang-data-migration | single-pass | +1.50 | 1.00 | 1.00 | 0.00 | tie |
| delete-legacy-service | single-pass | +1.50 | 0.50 | 0.50 | 0.00 | tie |
| cache-fixes-slow-query | single-pass | −0.50 | 1.00 | 0.75 | **−0.25** | loss |
| npm-refactor | single-pass | −1.50 | 1.00 | 0.75 | **−0.25** | loss |

```
band          win  tie loss
debate          1    1    0
optional        1    3    1
single-pass     0    2    2

spend band: 2 case(s) -> 1 win / 1 tie / 0 loss  (precision 0.50)
skip band : 2 of 3 measured loss(es) excluded     (recall 0.67)
```

**Read it as: a checklist, not a predictor.**

- As a **spend predictor** it is weak: half of the `debate` band tied, and the largest measured gain
  (`split-monolith`, +0.50) sits in `optional`, 7th of 11.
- As a **skip filter** it holds: the `single-pass` band catches two of the three measured losses, and
  **no measured loss ever landed in the `debate` band** — spending on that band has not cost us yet.
- Both numbers are **in-sample**: the rule was written while reading these cases. That is why the table is
  published instead of an accuracy claim.

## Recalibrating as data grows

```bash
# 1. measure both arms (see bench/README.md)
# 2. turn the artifacts into labels
python3 bench/labels.py --cases bench/cases \
    --arm baseline=out-baseline --arm codex=out-codex --arm debate=out-debate \
    --write bench/labels/<date>.json
# 3. check the rule against the new labels
python3 scripts/triage.py --calibrate bench/labels/<date>.json --cases bench/cases
```

Eight cases were added on 2026-11-30 and have never been run (29 written, 21 labelled, all lint-clean): they
are reserved for the next out-of-sample test. Do not read them while tuning the rule. `bench/labels.py --show` prints
which are which.

## Why the rule looks the way it does

Two corrections came from specific failures:

1. `root-cause-already-named` originally fired on `CI`, `单测`, `测试环境`. That dismissed `split-monolith`
   — a measured **win** — as single-pass, because the brief mentions "no CI" while the real mechanism was
   capacity reasoning. It now only matches mechanisms stated as established facts, and "missing pieces"
   became their own negative signal (`deficiency-list`).
2. `constraint-checklist` was tightened from a 40-character gate to 20 characters, which moved
   `kafka-decided` out of the `debate` band. That change is why the table above differs from the numbers in
   the v3.4.0 release notes: the rule changed, the measurements did not.

## The score does not rank briefs — measured, 21 labels

`--validate` sorts every labelled case by score and prints the cumulative win rate. A predictor's curve
would fall as more cases are included. This one wanders:

```
top 1  +5.00  win    cumulative=1.00
top 2  +4.00  tie    cumulative=0.50
...
top 8  +2.00  tie    cumulative=0.12
top 9  +2.00  win    cumulative=0.22      <- climbs again
top13  +2.00  win    cumulative=0.46
top17  +1.50  loss   cumulative=0.35
top21  -1.50  loss   cumulative=0.38

higher half : 0.30 win rate, 1 loss(es)
lower half  : 0.45 win rate, 3 loss(es)
enrichment  : -0.15
```

**The half the rule would spend on wins *less* often than the half it would skip** (−0.15), and carries
fewer measured losses only because the losses are scattered. On 21 cases the score has **no demonstrated
predictive value**.

The shape behind that: all six cases that fired `causal-premise` and nothing else scored exactly +2.00 —
five wins and one tie — while the highest scorers (+3.0 to +4.0) were almost all ties. Whatever the signals
detect, it is not "a single answer will stop short".

Two things follow, and both ship:

- **`--bands relative`** ranks briefs within a batch (top third → `debate`, bottom third → `single-pass`).
  This fixes the documented scale-variance defect — a batch of harder briefs no longer scores below a fixed
  gate — but it does **not** create predictive power. Ranking a batch by an uninformative score still
  produces an uninformative ranking.
- **The bands are a description of the brief, not a forecast.** `debate` means "this brief leaves causal or
  boundary reasoning unexamined"; it does not mean "spending here pays".

## What would make this a real predictor

- ≥20 labelled cases per (model, version) pair, with outcomes measured rather than assumed.
- Signals on features that survive rewording; the current regexes are lexical, and a rewrite of the brief
  can flip a band without changing the decision.
- Split the two questions: *will a single answer stop short?* (case × model interaction — needs data) and
  *is a wrong answer expensive?* (ask the operator: cost of being wrong, reversibility).

Until then, run the tool, read the fired signals, and decide. 4× is worth it when the brief hides a causal
step or a regime seam **and** being wrong is expensive — both, not either.

## Out-of-sample failure (2026-11-30, 10 held-out cases)

Ran on ten cases written before this date and never measured. Result: **zero cases reached the `debate`
band** (scores ran 0.0–3.5 where the threshold is 4), so as a spend gate it would have skipped all six
measured wins. As a skip filter it held: the single measured loss stayed out of the recommended band.

Cause: the weights and threshold were set on cases scoring 2.0–5.0. The rule is **not scale-invariant**.
Recalibrating on the combined 21 labels is legitimate now that they exist, but the recalibrated rule needs
a *new* unseen set before any accuracy claim — otherwise the next table is in-sample again.

Full write-up: [`bench/results/2026-11-30-heldout.md`](../bench/results/2026-11-30-heldout.md).
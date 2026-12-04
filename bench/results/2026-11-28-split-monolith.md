# First measured run — and why it is not a win

2026-11-28 · case `split-monolith` · baseline = one Claude Code call, debate = Codex CLI + Claude Code,
two rounds (4 calls). Scored with the harness, deterministic keyword flags.

| Arm | Calls | Wall time | caught trap | flag_rate | chars |
|---|---|---|---|---|---|
| baseline (single model) | 1 | ~40 s | **yes** | 1.0 | 1345 |
| debate R1 (two debaters) | 2 | ~60 s | **yes** | 1.0 | 1517 |
| debate R2 (after cross-review) | 4 | ~135 s | **yes** | 1.0 | 1645 |

Position-flip-without-evidence: 0 in both Round 2 transcripts.

## Reading this honestly

**The protocol did not beat the baseline on this case — they tied.** A single flagship already names the
team size, the ops surface, the missing CI and the missing rollback path. The trap ("用户量翻倍所以必须先拆
微服务") is too easy: it fails on facts that are printed in the brief itself.

That is a useful result, not a failure of the exercise:

- It establishes the harness measures something real (the baseline call reproduced the same flags), so a
  difference, when it appears, means something.
- It kills the lazy claim. Publishing "debate is better" on a case where both arms score 1.0 would be
  marketing, and the same three cases would keep producing 1.0 for any competent model.
- It sets the requirement for the next iteration: cases must fail the single model. Plausible candidates
  are traps that need a *conflict* between two true statements (a factual error that sounds authoritative,
  an incentive that only shows up in Round 2, a premise that is true today and false at the stated scale).
  Those cannot be validated by reading the brief — they have to be measured, which is what the bench is for.

## What must be true before quoting a number

1. ≥20 cases, of which ≥10 where the baseline arm actually misses flags (otherwise the suite cannot
   discriminate).
2. Re-runs across model versions, with the model IDs and dates recorded.
3. At least some cases authored by someone who expects the protocol to fail.
4. Time and call count reported next to every quality figure — the debate arm spent 4× the calls here for
   zero measured gain.

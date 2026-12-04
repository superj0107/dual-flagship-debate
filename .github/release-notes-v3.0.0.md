**The protocol stops being prose.** Three additions make its claims executable: a capability probe, a run
conformance checker, and a benchmark harness, plus a SKILL.md rewritten to the skill spec.

## Capability probe — `scripts/probe_host.py`

Step 0 used to say "verify the live catalog", which is an unenforceable sentence. Now it produces a
record per CLI: version, the flags its own `--help` exposes, the read-only mechanism it can offer
(`builtin-sandbox` / `permission-mode` / `tool-allowlist` / `approval-mode` / `none`) with an evidence
string, and whether it can run as an isolated one-shot process. Non-zero exit when a requested CLI is
missing or has no read-only path, so a run cannot start on a hope.

```text
[ok] codex: codex-cli 0.170.0
     read-only : builtin-sandbox (help exposes --sandbox with a read-only mode)
     isolation : process (non-interactive flag 'exec' present in --help)
```

## Run checker — `tools/conformance.py`

After a run, check the contract instead of trusting the transcript: run metadata and both read-only
attestations, Round 1 `INDEPENDENT`, Round 2 stance tags, **verbatim** cross-feed (a host summary fails),
recorded workspace changes, and the five verdict sections.

It earned its place immediately. On the first real run it failed a debater that had answered in Chinese
and rendered the marker as 独立立场 — correct content, wrong identifier, and exactly the kind of drift no
human reviewer catches. That case is written up in
[`examples/case-marker-conformance.md`](https://github.com/superj0107/dual-flagship-debate/blob/main/examples/case-marker-conformance.md),
and the fix was a protocol-level marker clause, not a hand edit. Re-run: **18/18 checks passed**.

## Benchmark — `bench/`

Two arms over seeded cases, each embedding a plausible wrong premise plus the considerations a competent
review must raise: `baseline` (one model, one prompt) and `debate` (the protocol). Deterministic scoring,
an offline fixture engine so the harness costs nothing to exercise — and limitations stated before the
numbers: coarse keyword scoring, n=3, author-written traps, ~4× cost asymmetry.

No performance claims are published yet. The harness exists so a claim *can* be earned; a benchmark whose
author also wrote the protocol needs cases written by someone expecting it to fail.

## SKILL.md

Description reduced to triggering conditions only — a workflow summary in the description makes an agent
follow the summary instead of the body. The body is wired to the two new executable steps: probe in
Step 0, conformance gate before the verdict.

## Verification

- 70 tests locally (Windows 11 / Python 3.12); one POSIX-signal case skipped by design.
- CI matrix: Windows, macOS, Linux × Python 3.10 and 3.13.
- Real cross-vendor run: 2 rounds, 4 child processes, `conformance.py` 18/18.
- `tools/verify_install.py --tag v3.0.0` clean.

MIT.

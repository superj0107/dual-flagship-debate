# Case: the checker caught what a human reviewer would have waved through

A real two-round run on the `split-monolith` bench case, Codex CLI + Claude Code, 2026-11-28.
It is written down because the protocol failed its own contract and the tool caught it — which is the
entire argument for v3.

## 1. Probe first (Step 0, no model spend)

```text
[ok     ] codex: codex-cli 0.170.0
          read-only : builtin-sandbox (help exposes --sandbox with a read-only mode)
          isolation : process (non-interactive flag 'exec' present in --help)
[ok     ] claude: 2.1.327 (Claude Code)
          read-only : permission-mode (help exposes --permission-mode (plan mode restricts tools))
          isolation : process (non-interactive flag '-p' present in --help)
```

Both debaters can run as isolated one-shot processes with a real read-only switch. That is now a record,
not an assumption — and the runner refuses to start without it.

## 2. Run, then check

`run_debate.py` completed 2 rounds, four child processes, ~116 s. `conformance.py` then reported:

```text
[ok  ] r1 A opens with INDEPENDENT
[FAIL] r1 B opens with INDEPENDENT  — missing the Round 1 stance marker
...
17/18 checks passed
```

Debater B's first line, verbatim:

```text
**1. 独立立场**
建议：现在不拆成 3 个独立部署单元。先补 CI、回滚方案和监控……置信度约 80%。
```

**It answered in Chinese and translated the marker.** A human reading that transcript would call it
compliant — the stance, the confidence, the content are all there. The contract says the token is
`INDEPENDENT`; a downstream consumer (an audit, a diff across runs, a scoring script) sees nothing.

This is the failure class that makes prose protocols unauditable: the *shape* was right and the
*identifier* was localised, and no reviewer notices one translated word.

## 3. Fix at the protocol level, not by hand

The runner now carries an explicit marker clause in both rounds:

```text
[MARKERS] Write the stance token INDEPENDENT exactly as spelled here, in English, even when the
answer is in another language. Localised labels (e.g. 独立立场) do not satisfy the contract.
```

The checker also stopped reporting a bare "missing": it now names the cause —
`localised label instead of INDEPENDENT: 独立立场 (for INDEPENDENT)` — so the next operator sees what
happened instead of hunting for an invisible character.

## 4. Re-run

Same case, same pair, 135 s:

```text
r1-A: 1. **INDEPENDENT：暂缓拆成 3 个独立部署单元。置信度：高。**
r1-B: **1. INDEPENDENT 立场与置信度**
r2-A: 1. **CONVERGED：维持暂缓拆分，置信度高。**
r2-B: 1. **CONVERGED（主建议）+ SHIFTED（一处推论）**
```

```text
18/18 checks passed
```

## 5. What this establishes

- Capability claims are probed, not asserted (Step 0 record).
- Isolation is verifiable after the fact: the Round 2 briefs contain both Round 1 texts verbatim.
- Vocabulary drift is caught mechanically, including the sneaky localised variant.
- And the last one matters: **an instruction that a model can follow is not the same as a contract a
  machine can check.** Only the second survives six months of model changes.

Cost: four flagship calls per run. The failure was found on the first run, the fix verified on the
second — eight calls for a protocol bug that would otherwise have sat in the repo indefinitely.

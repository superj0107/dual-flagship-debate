# v3.0.0 roadmap — protocol → verifiable instrument

Goal: stop being "a good prompt" and become an **instrument**: every claim the protocol makes about
capability, isolation, read-only and conformance is produced by something executable, and every run can
be machine-checked after the fact.

## 1. Why this is the gap

Survey of the current landscape (single-model devil's advocate, self-consistency sampling, LLM-as-judge,
multi-agent debate papers) shows the same hole: **the protocol is prose, and prose cannot be audited.**
Nobody can answer "did these two debaters actually stay isolated?" or "was that run read-only?"
from the artifacts. Anything that answers those questions mechanically is ahead of the field.

Our own history proves the point: v1.1.0 shipped while the hosts were silently loading *untagged*
content, and nothing noticed until a human looked. v2.0.0 added `tools/verify_install.py` for the
install side; v3.0.0 closes the run side.

## 2. Four pieces

### 2.1 `scripts/probe_host.py` — capability, measured not assumed

Today Step 0 tells the host to "check the live catalog". That is an unenforceable instruction. The probe
turns it into a record:

- resolve each CLI (`codex`, `claude`, `gemini`, …) including Windows `.cmd` shims;
- capture version, and the flags actually present in `--help`;
- classify the **read-only mechanism** the CLI can offer (`builtin-sandbox`, `tool-allowlist`,
  `permission-mode`, `none`) with the evidence string;
- report **isolation**: can this CLI be run as an independent one-shot process?
- emit one JSON record per CLI, fail loudly when a requested CLI is absent or offers no read-only path.

The runner then *requires* that record (or re-derives it) instead of trusting a hand-written config.

### 2.2 `tools/conformance.py` — the audit nobody else has

Given a run directory, mechanically check the contract:

| Check | What it proves |
|---|---|
| `RUN-META.json` schema, both `read_only` attestations present | the run declared its permissions |
| `r1-*.out.md` opens with `INDEPENDENT` + confidence | R1 used the R1 vocabulary |
| `r2-*.out.md` carries `CONVERGED`/`SHIFTED`/`MAINTAINING_DISSENT` | R2 used the R2 vocabulary |
| `r2-*.prompt.md` contains both R1 texts verbatim (hash substring) | cross-feed was not paraphrased |
| verdict has the five required sections | the deliverable is complete |
| no workspace diff warning, or it is explained | read-only was not silently violated |

Exit non-zero with a per-check report; `--json` for CI.

### 2.3 `bench/` — the number that makes the claim

A small seeded suite of decisions where a single model has a **known failure mode** (a plausible but
wrong premise, a sycophancy trap, a hidden cost). Two arms:

- `baseline`: one flagship, one prompt ("review this decision").
- `debate`: the protocol, two flagships, two rounds.

Score: trap-catch rate, position-flip-without-evidence rate (sycophancy), verdict completeness,
wall time, token cost. Published as a table in the README only when the numbers are real — no invented
figures.

### 2.4 SKILL.md — rewritten to the skill spec

- `description` becomes triggering-only (`Use when …`), no workflow summary — a workflow summary in the
  description makes agents follow the summary instead of the body.
- Body keeps the protocol vocabulary but drops narrative; heavy detail moves to `references/`.

## 3. Acceptance for v3.0.0

- [ ] probe + conformance have unit tests and run in CI on 3 OS × 2 Python
- [ ] a real run in `out-fix/live-cross-vendor`-style form passes `conformance.py`
- [ ] a deliberately broken run (paraphrased cross-feed, missing INDEPENDENT) fails with a precise message
- [ ] bench harness runs end to end on the fixture CLI without network
- [ ] README states only measured facts, each with how it was measured
- [ ] `verify_install.py --tag v3.0.0` passes on this machine

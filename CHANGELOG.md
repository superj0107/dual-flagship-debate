# Changelog

All notable changes to this project. Format loosely follows [Keep a Changelog](https://keepachangelog.com/);
versions use [Semantic Versioning](https://semver.org/).

## [3.5.0] — 2026-11-30

### Added

- `skills/dual-flagship-debate/scripts/triage.py`: the triage heuristic now ships inside the skill package,
  so a host that installed only the skill directory can triage before spending 4×. `tools/debate_triage.py`
  remains as a compatibility wrapper.
- `bench/labels.py` + `bench/labels/2026-11-29.json`: arm artifacts become a labelled dataset (`win` /
  `tie` / `loss` per case) that can be regenerated and re-checked, instead of a hand-written table.
- `triage --calibrate <labels.json>`: prints band × verdict, spend-band precision and skip-band recall, and
  says plainly that the numbers are in-sample.
- Ten new cases (21 total, 21/21 lint-clean): payment retry semantics, train/serve skew, dual-write cutover,
  per-tenant rate limits, batch-to-stream, cache stampede, deletion vs retention, active-active writes,
  online DDL on a large table, alert threshold raising. **Ten are deliberately unmeasured** so the next run
  can be a held-out test rather than another in-sample table.

### Changed

- `constraint-checklist` gate tightened from 40 to 20 characters, which moved `kafka-decided` out of the
  `debate` band. Recalibrated against the shipped labels: `debate` band = 1 win / 1 tie / 0 loss
  (precision 0.50); `single-pass` band catches 2 of 3 measured losses (recall 0.67); no measured loss has
  ever landed in the `debate` band.

## [3.4.0] — 2026-11-29

### Added

- `tools/debate_triage.py`: scores a brief on six readable signals (unshown causal premise, regime seam,
  scale claim, one-shot rollout, settled direction vs. root cause already named, deficiency list,
  constraint checklist), prints the matched text for each, and returns `debate` / `optional` /
  `single-pass`.
- `docs/triage.md`: the heuristic scored against the measured matrix, published with its failures —
  as a spend predictor it is weak (1 of 3 `debate`-band cases gained; the biggest measured gain ranked 7th
  of 11), as a skip filter it holds (the `single-pass` band contains two of the three measured losses and
  no loss at all). Stated plainly: **a checklist, not a predictor.**
- `tests/test_debate_triage.py`: per-signal tests plus regression guards for the two corrections
  (`split-monolith` must not be dismissed as single-pass; the two measured losses must stay out of the
  `debate` band).

### Fixed

- Triage signal `root-cause-already-named` no longer fires on deficits (`no CI`, `no unit tests`). It was
  dismissing a measured win; only mechanisms stated as established facts count now.

## [3.3.0] — 2026-11-29

### Added

- `bench/results/2026-11-29-three-way.md`: full matrix, all three arms on all 11 cases, 66 calls.
  claude-baseline **8/11 (0.886)**, codex-baseline **2/11 (0.682)**, debate **7/11 (0.886)** with
  conformance 11/11 and one evidence-free stance flip. The protocol did not beat the better single model;
  the per-case deltas show where it helps and where two rounds dilute a complete answer.
- Second baseline arm: Codex CLI as a single-model reviewer, via the new `{prompt}` / `{out}` placeholders
  in `run_bench.py` (a CLI that takes a positional prompt and writes to a file no longer needs stdin).

### Fixed

- **The intermittent test failure is identified and fixed.** `flake_hunt.py` caught it twice in six runs:
  `PermissionError: [WinError 32]` while `TemporaryDirectory` cleaned up `…/repo space` — a child process
  still held the directory when teardown ran. Every test now creates its temp directory with
  `ignore_cleanup_errors=True`, which is correct on all platforms and removes the race. Six consecutive
  runs after the fix: clean.

### Changed

- `run_debate_arm.py` refuses to start on a dirty tree (`--allow-dirty` to override). An operator editing
  the repository mid-run is indistinguishable from a debater writing files, and produced a false
  `workspace_changed` audit.
- The 2026-11-28 result keeps its numbers but carries a correction: dispatching debate only on cases the
  baseline missed flatters the protocol.

## [3.2.0] — 2026-11-28

### Added

- `bench/run_debate_arm.py`: dispatches the debate arm through the packaged runner, audits each run with
  `check_run.py`, and scores the final round with the baseline arm's scorer. `--only-missed` restricts the
  arm to cases the baseline failed, and `--reuse-existing` scores artifacts already on disk so a crash
  during scoring cannot silently re-spend calls.
- `bench/results/2026-11-28-matrix.md`: first measured comparison — baseline **8/11 caught (0.886)** over
  11 calls; debate **1/3 caught (0.750)** over 12 calls on the three the baseline missed, with 3/3
  conformance and 0 evidence-free stance flips.
- `expected_flags` accepts alternatives (`重复消费|重复投递`): the literal scorer reported the baseline at
  1/11 when a human read of the same answers gave 8/11. Synonyms were added only after confirming the
  concept was present, and the correction is documented rather than quietly applied.

### Changed

- `bench/README.md` leads with the measured numbers and the correction, before the method.

## [3.1.0] — 2026-11-28

### Added

- `bench/lint_cases.py` plus a CI step: a case fails when more than half its `expected_flags` appear
  verbatim in its own brief, or when it has no earned flag. This encodes the defect that made the first
  measured run tie — the expected answers were copied from the prompt.
- Eight harder cases (11 total, 11/11 discriminating): broker semantics mistaken for end-to-end
  guarantees, cache-as-performance-fix, gateway auth, big-bang migration, a fixed two-week deadline,
  offline metric to production, "no traffic in the logs" decommissioning, competitor-price matching.
- `tools/flake_hunt.py`: runs the suite N times (optionally varying `PYTHONHASHSEED`), keeps every log and
  names the failing tests — so the one unexplained failure observed during development can be caught
  instead of assumed away.
- Every `hosts/*/HOSTS.md` now ends with the same three checkpoints: probe before dispatch, packaged
  runner or native subagents for the rounds, `check_run.py` before the verdict.

## [3.0.0] — 2026-11-28

### Added

- `skills/dual-flagship-debate/scripts/probe_host.py`: capability probing instead of capability
  claims. For each CLI it records the version, the flags its own `--help` exposes, the read-only
  mechanism available (`builtin-sandbox` / `permission-mode` / `tool-allowlist` /
  `approval-mode` / `none`) with an evidence string, and whether it can run as an isolated
  one-shot process. Exits non-zero when a requested CLI is missing or has no read-only path.
- `tools/conformance.py`: machine-checks a finished run — run metadata and read-only attestations,
  Round 1 `INDEPENDENT` marker, Round 2 stance tags, **verbatim** cross-feed (hashes/summaries do not
  pass), recorded workspace changes, and the five verdict sections. Accepts both artifact naming
  schemes (by role letter and by debater name).
- `docs/ROADMAP-v3.md`: what v3 is for, the four pieces, and the acceptance criteria.
- 15 new tests (`test_probe_host.py`, `test_conformance.py`), including the negative cases that
  matter: a paraphrased cross-feed, a missing stance marker, an unattested read-only mechanism, a
  workspace change, and a verdict missing a section.

### Changed

- `SKILL.md`: description rewritten to triggering conditions only (a workflow summary in the
  description makes agents follow the summary instead of the body); body tightened and wired to the
  two new executable steps — probe in Step 0, conformance gate in Step 3.
- Validator requires the new artifacts, so CI fails if the probe, the checker, or their tests vanish.
## [2.0.0] — 2026-11-27

### Breaking

- **R1 vocabulary**: debaters now open with `INDEPENDENT` plus confidence; `CONVERGED` /
  `SHIFTED` / `MAINTAINING_DISSENT` are Round 2 only. Transcripts produced against the 1.x text do
  not satisfy the contract. Matching opening conclusions no longer justify stopping after Round 1.
- **Runner config**: a custom `cmd` now requires a `read_only` declaration
  (`external-sandbox` or `tool-allowlist`) with verification evidence; the `gemini-cli` and
  `aider` presets were removed in favour of verified custom adapters.
- **Runner location**: the canonical runner lives inside the skill directory
  (`skills/dual-flagship-debate/scripts/run_debate.py`); `hosts/portable/run_debate.py` is a
  compatibility shim.

### Added

- `tools/verify_install.py`: verifies that every installed copy is readable (catches broken
  junctions, which still report as existing on Windows), complete (including `scripts/`),
  self-consistent, and — with `--tag` — byte-identical to a released tag. Line endings are
  normalised before hashing, so a CRLF checkout is not mistaken for drift.
- `tests/test_verify_install.py`: eight cases covering consistency, missing files, divergent
  copies, frontmatter/directory mismatch, unreleased content against a tag, and unresolvable tags.### Changed

- R1 now declares `INDEPENDENT` plus confidence. R2 alone declares `CONVERGED`, `SHIFTED`, or
  `MAINTAINING_DISSENT`; matching opening conclusions do not justify early termination.
- Evidence-based agreement is valid. Questions and rebuttals have no conflict quota. Parallel
  isolation is preferred, with explicitly labelled sequential isolation for hosts without concurrency;
  completion events, blocking waits and bounded status checks are valid host primitives.
- Model selection records live capability, accepted effort semantics, isolation and effective tool
  permissions. Names alone do not establish capability. Workspace diffs are observations and
  worktrees limit local losses; neither establishes a read-only execution boundary.
- Original cross-feed is treated as untrusted data, with source, hash, integrity, sharing-scope and
  context-budget checks. The active host retains Step 0 selection and Step 3 fact-checking.
- Installation now includes the canonical `scripts/run_debate.py`, its example config and the
  self-contained `references/hosts.md` inside the skill directory. The outer portable path is a
  compatibility entry point. Minimum Python is 3.10, with Windows/macOS/Linux execution instructions.
- Runtime records use round/role keys, preserve command/cwd and hash metadata, require fresh output
  directories, validate R1 before R2, reject command strings in favor of argv arrays, and expose
  per-process, whole-run and prompt-character budgets. Custom adapters declare read-only evidence.
- Read-only presets constrain tool/integration surfaces; Gemini and Aider use verified custom
  adapters. Native subagent capabilities and official references were refreshed for Codex, Cursor,
  Copilot/VS Code, Gemini and OpenCode.

### Evidence and scope corrections

- Repair validation on 2026-11-27: Windows/Python 3.12 ran 39 tests (38 passed, one POSIX-only
  skip); WSL Linux/Python 3.12 ran 39 tests (32 passed, seven Windows-only skips). A restricted
  Codex CLI + Claude Code two-round smoke run completed on Windows. Native macOS execution
  remains pending; the CI matrix includes macOS alongside Windows and Linux.
- Regression coverage includes same-name role isolation, verbatim BOM/newline preservation,
  failed-round gating, fresh output directories, explicit cwd, bounded capability probes,
  blocked stdin, process-group/Job cleanup, cancellation, content audits, and standalone installs.
- Host pages distinguish vendor documentation recipes from version-specific end-to-end tests.
  Codex native subagents inherit parent sandbox constraints; context isolation alone is insufficient.
- The 2026-11-27 review records a Windows Codex CLI 0.170.0 debate and synthetic runtime probes;
  Claude Code 2.1.327 help and vendor documentation were inspected. This does not certify every host,
  current version, or live macOS model run. The CI matrix targets Windows/macOS/Linux on Python
  3.10 and 3.13 using synthetic processes, separately from live vendor acceptance.
- Historical release notes and the worked transcript below describe the earlier implementation;
  current permissions, status labels and host capabilities are defined by the current skill and
  references, rather than those historical statements.

## [1.1.0] — 2026-11-26

### Added

- `examples/case-install-sync.md`: a full worked case — one real decision, two rounds, both debaters
  changing position, four host-side fact-checks, five-part verdict.
- README "What it looks like" section quoting Round 2 verbatim, in both languages.
- Ecosystem install path: `npx skills add superj0107/dual-flagship-debate -g -y -a <agent>`, verified
  end to end (the CLI reports `Found 1 skill`, installs to `.agents/skills`, then links into the named
  agents), with the current agent-name list documented in both READMEs and `hosts/README.md`.

### Verified

- Directory junctions (`mklink /J`) need no elevation on the tested machine, and all three hosts follow
  them when reading `SKILL.md`: Claude Code lists the skill in the init `slash_commands`, Codex reports
  it present, and Node (the runtime under dsh/Codex) resolves `fs.statSync`/`realpathSync` through the
  link.
- `mklink /D` (directory symlink) also succeeded without elevation on that machine — the "symlinks need
  admin" premise did not hold there.
- `validate_privacy()` does reject host-specific notes placed inside the repository (absolute home
  paths), which is why such notes stay outside it.
## [1.0.0] — 2026-11-26

First public release.

### Protocol (`skills/dual-flagship-debate/`)

- Two-flagship adversarial debate protocol as a host-neutral `SKILL.md` (63 lines, no vendor names,
  no model IDs, no CLI verbs — enforced by the validator).
- Three-tier model parity gate: two flagships at max reasoning → single flagship in two isolated
  sessions labelled `模式：同旗舰双隔离` → hard block when neither is possible.
- Anti-sycophancy contract: isolated Round 1, `CONVERGED` / `SHIFTED` / `MAINTAINING_DISSENT` stance
  tags, no stance change without new evidence, Steelman-before-rebuttal, atomic rebuttals across five
  flaw classes, Pre-Mortem + inversion, Double Crux extraction, two-round cap.
- Four selectable debate modes: blind independent → cross-attack, dual-proposal confrontation,
  dynamic tension axes, advocate vs Pre-Mortem red team.
- Four-step orchestration ending in a five-part decision brief, with a mandatory host-side fact-check
  gate before the verdict.
- `references/models-and-hosts.md`: parity criteria, dated (non-normative) pairing examples, three
  host dispatch patterns, and zero-mutation persistence rules.

### Host adapters (`hosts/`)

- Host matrix answering, per host, how the protocol is loaded, whether isolated read-only subagents
  exist, and how read-only is enforced.
- Recipes for Claude Code, Codex CLI, Gemini CLI, Cursor, GitHub Copilot (VS Code), Cline / Roo Code,
  opencode / Aider / Windsurf / Zed / JetBrains, and dsh (DeepSeek Harness).
- `hosts/rules-snippets/`: one canonical trigger block plus drop-in files for `AGENTS.md`,
  `.cursor/rules/*.mdc`, `.github/copilot-instructions.md`, `.clinerules`, `.windsurfrules`,
  `CONVENTIONS.md` — so rules-file hosts work without native skill support.
- `hosts/portable/run_debate.py`: config-driven runner for any two CLIs on any OS (stdin briefs,
  `{out}` / `{prompt}` / `{workdir}` substitution, Windows `.cmd` shim handling, parallel rounds,
  `git status` read-only guard, presets for codex / claude / gemini / aider).
- `hosts/windows-cli/run-debate.ps1`: the same two rounds with native PowerShell ergonomics.

### Examples & tooling

- `examples/topic-template.md`: Step 0 baseline template separating verified facts from unverified
  assumptions, with the four modes and a "host's own lean" slot.
- `tests/validate_skill.py`: asserts the skill name and directory agree, the frontmatter contract,
  model/host agnosticism of `SKILL.md`, required protocol markers, reference-file freshness, repository
  layout, license completeness, and privacy hygiene (no home paths, private IPs, personal emails or
  token prefixes).
- GitHub Actions workflow running the validator on every push and pull request.

### Verified environments

- Windows 11 + PowerShell 5.1, Codex CLI 0.170.0, Claude Code 2.1.327.
- Round 1 parallel dispatch measured at 29–80 s for two flagship CLIs; a full two-round debate is four
  flagship calls.

### Known limitations

- The Claude Code adapter cannot enforce read-only at the host level; it relies on permission modes or
  a tool allow-list, plus a post-run diff check.
- Rules-file hosts (Cursor, Copilot, Cline, Windsurf, Zed, JetBrains) have no isolated subagent
  primitive in most builds; two chats/tasks are only as blind as the operator keeps them.
- A CLI whose own config defaults to full filesystem access is only read-only if your `cmd` passes its
  read-only flag — the runner cannot verify that.

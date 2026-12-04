# Host recipe — Codex CLI / desktop

Status: documentation recipe, with a historical Windows Codex CLI 0.170.0 two-round run recorded on 2026-11-27. Recheck the installed version; this is not a current-version or macOS live-model acceptance claim.

## Load and inspect

Install the complete skill directory into a root recognized by the current Codex build and invoke `dual-flagship-debate` by name. Existing `~/.codex/skills/` setups and newer shared skill roots must be checked against [Skills](https://developers.openai.com/codex/skills).

Record live model IDs, highest accepted effort values, isolation handles, inherited sandbox/tool settings and context capacity. One available suitable flagship uses two isolated sessions and the verdict label `模式：同旗舰双隔离`; provider configuration does not itself determine how many flagships are available.

## Native agents or CLI processes

Codex has native isolated subagents; see [Subagents](https://developers.openai.com/codex/subagents). They inherit parent sandbox constraints. A parent with broad write access does not become read-only merely by creating an isolated subagent. Use native agents only when the effective debater permissions have been verified; otherwise select a verified separate-process adapter.

The [package runner](../../skills/dual-flagship-debate/references/hosts.md) explicitly sets read-only for the Codex preset and disables MCP/apps/hooks/plugins. Verify the flags accepted by the installed CLI. Each custom `codex exec` invocation must explicitly set `-s read-only --skip-git-repo-check`, constrain remaining integrations and select the intended model/effort. See [Security](https://developers.openai.com/codex/security).

## Rounds and completion

Prefer concurrent isolated agents/processes. If concurrency is absent, keep sequential R1 contexts blind and label that schedule. Use the host's completion or bounded wait primitive. Preserve full fresh outputs and exit status before R2.

Resume original agent IDs when that host supports intact private context. For ephemeral CLI runs, start two new R2 processes with baseline, own R1 and opponent R1. Record source/session/hash metadata and treat opponent text as untrusted data. Do not dismiss permission or MCP errors as harmless noise without verifying the effective boundary.

The host still performs Step 0 discovery and Step 3 fact-checking. Workspace diffs are observations, not sandbox proof.
## v3 checkpoints (probe → run → audit)

1. **Before dispatch**, record what this host can actually do:
   `python3 skills/dual-flagship-debate/scripts/probe_host.py --cli <cli> --json --write probe.json`.
   It reports the CLI version, the flags its own `--help` exposes, the read-only mechanism available, and
   whether it can run as an isolated one-shot process. If it exits non-zero, do not start the run.
2. **Run** either through the packaged runner (`scripts/run_debate.py`) or through this host's native
   subagents, using the two-round contract in `SKILL.md`.
3. **After the run**, audit the artifacts before writing the verdict:
   `python3 skills/dual-flagship-debate/scripts/check_run.py --run <run-dir> --verdict <verdict.md>`.
   It fails on: missing read-only attestations, a Round 1 `INDEPENDENT` marker that is absent or
   localised (e.g. 独立立场), missing Round 2 stance tags, a paraphrased cross-feed, a recorded
   workspace change, or an incomplete five-part verdict.
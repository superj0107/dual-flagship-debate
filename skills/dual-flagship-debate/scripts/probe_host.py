#!/usr/bin/env python3
"""Probe a CLI agent and record what it can actually do.

Step 0 of the protocol says "verify the live capability of each debater". That is not enforceable as a
sentence, so this script makes it a record: for each CLI it captures the version, the flags the CLI
really exposes (parsed from its own ``--help``), the read-only mechanism available, whether it can run
as an independent one-shot process, and a timestamp. The caller can then refuse to start a run whose
record does not satisfy the protocol.

Usage::

    python3 probe_host.py                        # probe the default set found on PATH
    python3 probe_host.py --cli codex --cli claude
    python3 probe_host.py --json --write probe.json
    python3 probe_host.py --cli fake=python,/tmp/fake_cli.py     # NAME=ARGV,ARGV (testing)

Exit codes: 0 every probed CLI is usable, 1 a requested CLI is missing or has no read-only mechanism,
2 usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

DEFAULT_CLIS = ("codex", "claude")
PROBE_TIMEOUT = 30

# Flags whose presence in --help justifies classifying a read-only mechanism. Order matters:
# the first match wins, so the strongest guarantee is listed first.
# Each rule is (mechanism, required groups, evidence). Every group must match; a group matches when
# any of its alternative spellings appears. Order matters: the strongest guarantee is listed first.
READ_ONLY_RULES = (
    ("builtin-sandbox", (("--sandbox",), ("read-only",)), "help exposes --sandbox with a read-only mode"),
    ("permission-mode", (("--permission-mode",),), "help exposes --permission-mode (plan mode restricts tools)"),
    ("tool-allowlist", (("--allowedtools", "--allowed-tools"),), "help exposes an explicit tool allow-list"),
    ("approval-mode", (("--approval-mode",),), "help exposes --approval-mode"),
)

# A non-interactive entry point is what makes an independent one-shot debater possible.
ONE_SHOT_FLAGS = {
    "codex": ("exec",),
    "claude": ("-p", "--print"),
    "gemini": ("-p", "--prompt"),
}

MODEL_FLAGS = ("--model", "-m")


def _platform_argv(argv: list[str]) -> list[str]:
    """Keep ``.cmd``/``.bat`` shims launchable on Windows (CreateProcess cannot run them)."""
    if os.name != "nt":
        return argv
    resolved = shutil.which(argv[0]) or argv[0]
    if resolved.lower().endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC", "cmd.exe"), "/c", resolved, *argv[1:]]
    return [resolved, *argv[1:]]


def run_probe(argv: list[str], timeout: int = PROBE_TIMEOUT) -> tuple[int, str]:
    """Run one probe command; never raises. Returns (exit code, stdout+stderr)."""
    try:
        proc = subprocess.run(
            _platform_argv(argv),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError as exc:  # pragma: no cover - platform specific
        return 126, str(exc)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def classify_read_only(help_text: str) -> tuple[str, str]:
    """Return (mechanism, evidence) from a CLI's own help output."""
    lowered = help_text.lower()
    for mechanism, groups, evidence in READ_ONLY_RULES:
        if all(any(alt in lowered for alt in group) for group in groups):
            return mechanism, evidence
    return "none", "no read-only switch found in --help"


def detect_isolation(help_text: str, name: str) -> tuple[str, str]:
    """How a debater can run in its own process. Returns (kind, evidence)."""
    lowered = help_text.lower()
    for flag in ONE_SHOT_FLAGS.get(name, ("-p", "--print", "exec")):
        if flag in lowered:
            return "process", f"non-interactive flag {flag!r} present in --help"
    return "unknown", "no non-interactive entry point found in --help"


def probe_cli(name: str, argv: list[str]) -> dict:
    """Probe one CLI. ``argv`` is the base command (e.g. ['codex'] or ['python', 'fake.py'])."""
    record: dict = {
        "name": name,
        "command": argv,
        "resolved": shutil.which(argv[0]) or argv[0],
        "probed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "version": None,
        "flags": {},
        "read_only": {"mechanism": "none", "evidence": ""},
        "isolation": {"kind": "unknown", "evidence": ""},
        "problems": [],
    }

    version_rc, version_out = run_probe([*argv, "--version"])
    if version_rc == 0 and version_out.strip():
        record["version"] = version_out.strip().splitlines()[0][:200]
    else:
        record["problems"].append(f"--version failed (exit {version_rc})")

    help_rc, help_out = run_probe([*argv, "--help"])
    if help_rc != 0 or not help_out.strip():
        record["problems"].append(f"--help failed (exit {help_rc}); capability cannot be verified")
        return record

    lowered = help_out.lower()
    record["flags"] = {
        "model": any(flag in lowered for flag in MODEL_FLAGS),
        "one_shot": detect_isolation(help_out, name)[0] == "process",
        "read_only": classify_read_only(help_out)[0] != "none",
    }
    mechanism, evidence = classify_read_only(help_out)
    record["read_only"] = {"mechanism": mechanism, "evidence": evidence}
    kind, isolation_evidence = detect_isolation(help_out, name)
    record["isolation"] = {"kind": kind, "evidence": isolation_evidence}

    if mechanism == "none":
        record["problems"].append("no read-only mechanism: this CLI cannot host a read-only debater")
    if kind != "process":
        record["problems"].append("no non-interactive entry point: cannot run as an isolated debater")
    return record


def parse_cli_spec(spec: str) -> tuple[str, list[str]]:
    """``codex`` or ``name=argv0,argv1,...`` → (name, argv)."""
    if "=" not in spec:
        return spec, [spec]
    name, raw = spec.split("=", 1)
    argv = [part for part in raw.split(",") if part]
    if not name or not argv:
        raise ValueError(f"bad --cli spec: {spec!r}")
    return name, argv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Probe CLI agents for the capability record.")
    parser.add_argument("--cli", action="append", default=None,
                        help="CLI to probe: 'codex', or 'NAME=argv0,argv1' (repeatable)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--write", default=None, help="also write the records to this path")
    parser.add_argument("--allow-none", action="store_true",
                        help="exit 0 even when a CLI lacks a read-only mechanism")
    args = parser.parse_args(argv)

    specs = args.cli or list(DEFAULT_CLIS)
    try:
        pairs = [parse_cli_spec(spec) for spec in specs]
    except ValueError as exc:
        print(f"[probe] {exc}", file=sys.stderr)
        return 2

    records = [probe_cli(name, command) for name, command in pairs]
    failed = [r for r in records if r["problems"]]

    if args.write:
        with open(args.write, "w", encoding="utf-8") as handle:
            json.dump({"schema": "probe/v1", "records": records}, handle, indent=2, ensure_ascii=False)
        print(f"[probe] wrote {args.write}", file=sys.stderr)

    if args.json:
        print(json.dumps({"schema": "probe/v1", "records": records}, indent=2, ensure_ascii=False))
    else:
        for record in records:
            state = "PROBLEM" if record["problems"] else "ok"
            print(f"[{state:7}] {record['name']}: {record['version'] or 'unknown version'}")
            print(f"          read-only : {record['read_only']['mechanism']} ({record['read_only']['evidence']})")
            print(f"          isolation : {record['isolation']['kind']} ({record['isolation']['evidence']})")
            for problem in record["problems"]:
                print(f"          ! {problem}")

    if failed and not args.allow_none:
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())

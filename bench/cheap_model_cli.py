#!/usr/bin/env python3
"""Cheap-model adapter: serve a stdin prompt to an OpenAI-compatible endpoint.

Lets the packaged debate runner drive any model reachable through an OpenAI-compatible
chat-completions API. The prompt arrives on stdin; the final answer goes to stdout.
Reasoning content is dropped: it is not part of the debate contract and would confuse the
stance-marker checks.

Credentials are read from an environment variable (recommended) or an optional local
credential file. They are never read from argv, so no key ends up in RUN-META.json or a
process listing.

    CHEAP_BASE_URL         endpoint, e.g. https://<provider>/v1
    CHEAP_API_KEY          the key itself (highest priority)
    CHEAP_KEY_REF          name of another env var holding the key
    CHEAP_CREDENTIALS_FILE optional YAML file with a top-level "refs" mapping

Usage in a debate config::

    {"name": "cheap-a", "cmd": ["python", "bench/cheap_model_cli.py", "<model-id>"],
     "read_only": {"mechanism": "external-sandbox",
                   "evidence": "chat-completions stdin/stdout only; no filesystem or shell tools exposed"}}
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE = os.environ.get("CHEAP_BASE_URL", "https://api.example.com/v1")
DEFAULT_KEY_REF = os.environ.get("CHEAP_KEY_REF", "CHEAP_API_KEY")


def load_key(ref: str) -> str:
    """Resolve a key without ever putting it on the command line."""
    value = os.environ.get(ref) or os.environ.get("CHEAP_API_KEY")
    if value:
        return value

    credential_file = os.environ.get("CHEAP_CREDENTIALS_FILE")
    if not credential_file:
        raise SystemExit(f"no API key: set ${ref} or $CHEAP_API_KEY "
                         "(or $CHEAP_CREDENTIALS_FILE pointing to a YAML with a 'refs' mapping)")

    try:
        import yaml
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("PyYAML is needed to read $CHEAP_CREDENTIALS_FILE; "
                         "pass the key as an env var instead") from exc

    path = Path(credential_file).expanduser()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SystemExit(f"cannot read credential file: {exc}") from exc
    value = (data.get("refs") or {}).get(ref) if isinstance(data, dict) else None
    if not value:
        raise SystemExit(f"no credential for {ref!r} in {path}")
    return str(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cheap-model CLI adapter for the debate runner.")
    parser.add_argument("model", help="model id understood by your provider")
    parser.add_argument("--base", default=DEFAULT_BASE, help="OpenAI-compatible base URL")
    parser.add_argument("--key-ref", default=DEFAULT_KEY_REF, help="env var name holding the API key")
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args(argv)

    prompt = sys.stdin.read()
    if not prompt.strip():
        print("empty prompt", file=sys.stderr)
        return 2

    payload = json.dumps({
        "model": args.model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": args.max_tokens,
    }).encode("utf-8")
    request = urllib.request.Request(
        args.base.rstrip("/") + "/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {load_key(args.key_ref)}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=args.timeout) as response:
            result = json.load(response)
        answer = result["choices"][0]["message"].get("content") or ""
        credit = (result.get("usage") or {}).get("credit")
        if credit is not None:
            print(f"[cheap-model] {args.model} credit={credit}", file=sys.stderr)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        print(f"[cheap-model] HTTP {exc.code}: {body}", file=sys.stderr)
        return 2
    except Exception as exc:  # network / timeout
        print(f"[cheap-model] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3

    sys.stdout.write(answer)
    if not answer.endswith("\n"):
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

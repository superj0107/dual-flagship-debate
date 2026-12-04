"""Tests for skills/dual-flagship-debate/scripts/probe_host.py."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "dual-flagship-debate" / "scripts" / "probe_host.py"
_spec = importlib.util.spec_from_file_location("probe_host", SCRIPT)
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)  # type: ignore[union-attr]

CODEX_LIKE = """codex-cli 0.170.0
Usage: codex exec [OPTIONS]
  -s, --sandbox <MODE>   sandbox policy: read-only, workspace-write, danger-full-access
      --ephemeral        do not persist the session
  -o, --output-last-message <FILE>
"""

ALLOWLIST_LIKE = """claude 9.9.9
Usage: claude -p [OPTIONS]
  -p, --print
  --allowedTools <tools...>   restrict the tool set
"""

NONE_LIKE = """mystery-cli 1.0
Usage: mystery [OPTIONS]
  --verbose
"""


class ProbeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="probe test 探针 ", ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def fake_cli(self, help_text: str, name: str = "fake_cli.py") -> list[str]:
        path = self.base / name
        path.write_text(
            "import sys\n"
            f"HELP = {help_text!r}\n"
            "arg = sys.argv[-1]\n"
            "if '--version' in sys.argv:\n"
            "    print(HELP.splitlines()[0]); sys.exit(0)\n"
            "if '--help' in sys.argv:\n"
            "    print(HELP); sys.exit(0)\n"
            "sys.exit(0)\n",
            encoding="utf-8",
        )
        return [sys.executable, str(path)]

    def test_codex_like_cli_classifies_builtin_sandbox(self) -> None:
        record = probe.probe_cli("codex", self.fake_cli(CODEX_LIKE))
        self.assertEqual(record["problems"], [])
        self.assertEqual(record["read_only"]["mechanism"], "builtin-sandbox")
        self.assertEqual(record["isolation"]["kind"], "process")  # the help body shows "codex exec"

    def test_allowlist_cli_classifies_tool_allowlist(self) -> None:
        record = probe.probe_cli("claude", self.fake_cli(ALLOWLIST_LIKE))
        self.assertEqual(record["read_only"]["mechanism"], "tool-allowlist")
        self.assertEqual(record["isolation"]["kind"], "process")

    def test_no_read_only_mechanism_is_a_problem(self) -> None:
        record = probe.probe_cli("mystery", self.fake_cli(NONE_LIKE))
        self.assertEqual(record["read_only"]["mechanism"], "none")
        self.assertTrue(any("read-only" in problem for problem in record["problems"]))

    def test_missing_binary_is_reported_not_raised(self) -> None:
        record = probe.probe_cli("ghost", [str(self.base / "does-not-exist")])
        self.assertTrue(record["problems"])

    def test_exit_code_reflects_problems(self) -> None:
        good = self.fake_cli(ALLOWLIST_LIKE, "good.py")
        bad = self.fake_cli(NONE_LIKE, "bad.py")
        with redirect_stdout(StringIO()):
            code = probe.main(["--cli", "good=" + ",".join(good), "--cli", "bad=" + ",".join(bad)])
        self.assertEqual(code, 1)
        with redirect_stdout(StringIO()):
            code = probe.main(["--cli", "good=" + ",".join(good)])
        self.assertEqual(code, 0)

    def test_write_emits_probe_schema(self) -> None:
        good = self.fake_cli(ALLOWLIST_LIKE, "good.py")
        target = self.base / "probe.json"
        with redirect_stdout(StringIO()):
            code = probe.main(["--cli", "good=" + ",".join(good), "--write", str(target)])
        self.assertEqual(code, 0)
        payload = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], "probe/v1")
        self.assertEqual(payload["records"][0]["name"], "good")

    def test_parse_cli_spec(self) -> None:
        self.assertEqual(probe.parse_cli_spec("codex"), ("codex", ["codex"]))
        self.assertEqual(probe.parse_cli_spec("fake=python,-u,fake.py"), ("fake", ["python", "-u", "fake.py"]))
        with self.assertRaises(ValueError):
            probe.parse_cli_spec("broken=")


if __name__ == "__main__":
    unittest.main()

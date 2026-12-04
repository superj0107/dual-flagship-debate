"""Tests for tools/conformance.py — mechanical checking of a finished debate run."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "conformance.py"
_spec = importlib.util.spec_from_file_location("conformance", TOOL)
conformance = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conformance)  # type: ignore[union-attr]

R1_A = "INDEPENDENT, confidence 0.7. " + "Alpha position with premises. " * 6
R1_B = "INDEPENDENT, confidence 0.6. " + "Beta position with premises. " * 6
R2_A = "CONVERGED. " + "Response to the opponent's questions. " * 6
R2_B = "SHIFTED after new evidence. " + "Response to the opponent's questions. " * 6


class ConformanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="conformance test 一致性 ", ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name) / "run"
        self.run_dir.mkdir()
        self.write_run()

    def write_run(self, *, naming: str = "name", rounds: int = 2) -> None:
        meta = {
            "schema_version": 2,
            "status": "complete",
            "rounds": rounds,
            "pair": {
                "A": {"name": "codex-cli", "read_only": {"mechanism": "builtin-sandbox", "evidence": "probe v1"}},
                "B": {"name": "claude-code", "read_only": {"mechanism": "permission-mode", "evidence": "probe v1"}},
            },
        }
        (self.run_dir / "RUN-META.json").write_text(json.dumps(meta), encoding="utf-8")
        suffix = {"name": ("codex-cli", "claude-code"), "role": ("A", "B")}[naming]
        (self.run_dir / f"r1-{suffix[0]}.out.md").write_text(R1_A, encoding="utf-8")
        (self.run_dir / f"r1-{suffix[1]}.out.md").write_text(R1_B, encoding="utf-8")
        if rounds == 2:
            (self.run_dir / f"r2-{suffix[0]}.out.md").write_text(R2_A, encoding="utf-8")
            (self.run_dir / f"r2-{suffix[1]}.out.md").write_text(R2_B, encoding="utf-8")
            (self.run_dir / f"r2-{suffix[0]}.prompt.md").write_text(f"baseline\n\n{R1_A}\n\n{R1_B}", encoding="utf-8")
            (self.run_dir / f"r2-{suffix[1]}.prompt.md").write_text(f"baseline\n\n{R1_B}\n\n{R1_A}", encoding="utf-8")

    def run_tool(self, *extra: str) -> tuple[int, list[dict]]:
        payload = {}
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = conformance.main(["--run", str(self.run_dir), "--json", *extra])
        try:
            payload = json.loads(buffer.getvalue())
        except json.JSONDecodeError:
            pass
        return code, payload.get("checks", [])

    def failing(self, checks: list[dict]) -> list[str]:
        return [check["check"] for check in checks if not check["ok"]]

    def test_complete_run_passes(self) -> None:
        code, checks = self.run_tool()
        self.assertEqual(code, 0, self.failing(checks))

    def test_role_letter_naming_is_accepted(self) -> None:
        self.write_run(naming="role")
        code, checks = self.run_tool()
        self.assertEqual(code, 0, self.failing(checks))

    def test_missing_independent_marker_fails(self) -> None:
        (self.run_dir / "r1-codex-cli.out.md").write_text("MAINTAINING_DISSENT. " + "text " * 40, encoding="utf-8")
        code, checks = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("r1 A opens with INDEPENDENT", self.failing(checks))

    def test_localised_stance_label_is_reported_as_such(self) -> None:
        (self.run_dir / "r1-claude-code.out.md").write_text(
            "**1. 独立立场**\\n建议先补 CI。置信度 0.7。" + " 补充说明。" * 12, encoding="utf-8"
        )
        code, checks = self.run_tool()
        self.assertEqual(code, 1)
        failing = {check["check"]: check["detail"] for check in checks if not check["ok"]}
        self.assertIn("r1 B opens with INDEPENDENT", failing)
        self.assertIn("localised label", failing["r1 B opens with INDEPENDENT"])
        self.assertIn("独立立场", failing["r1 B opens with INDEPENDENT"])

    def test_paraphrased_cross_feed_fails(self) -> None:
        (self.run_dir / "r2-claude-code.prompt.md").write_text("baseline\n\nA short host summary of B.", encoding="utf-8")
        code, checks = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("r2 B brief carries opponent R1 verbatim", self.failing(checks))

    def test_missing_read_only_attestation_fails(self) -> None:
        meta = json.loads((self.run_dir / "RUN-META.json").read_text(encoding="utf-8"))
        meta["pair"]["B"]["read_only"] = {"mechanism": "", "evidence": ""}
        (self.run_dir / "RUN-META.json").write_text(json.dumps(meta), encoding="utf-8")
        code, checks = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("B read-only attested", self.failing(checks))

    def test_workspace_warning_fails_unless_allowed(self) -> None:
        (self.run_dir / "WORKSPACE-DIFF-WARNING.txt").write_text("?? secret.txt\n", encoding="utf-8")
        code, checks = self.run_tool()
        self.assertEqual(code, 1)
        self.assertIn("no workspace change recorded", self.failing(checks))
        code, checks = self.run_tool("--allow-diff")
        self.assertEqual(code, 0, self.failing(checks))

    def test_verdict_requires_all_five_sections(self) -> None:
        verdict = Path(self.temp.name) / "verdict.md"
        verdict.write_text(
            "裁决结论：ship it.\n关键修正：one option eliminated.\n幸存方案与成立条件：plan.\n"
            "Double Crux 与最小验证：test.\n未弥合分歧：none.\n",
            encoding="utf-8",
        )
        code, checks = self.run_tool("--verdict", str(verdict))
        self.assertEqual(code, 0, self.failing(checks))

        verdict.write_text("裁决结论：ship it.\n", encoding="utf-8")
        code, checks = self.run_tool("--verdict", str(verdict))
        self.assertEqual(code, 1)
        self.assertIn("verdict section: crux", self.failing(checks))

    def test_missing_run_directory_is_usage_error(self) -> None:
        buffer = StringIO()
        with redirect_stdout(buffer):
            import contextlib
            import io

            with contextlib.redirect_stderr(io.StringIO()):
                code = conformance.main(["--run", str(Path(self.temp.name) / "nope")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()

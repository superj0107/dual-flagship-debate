"""Tests for bench/run_debate_arm.py — the glue that actually dispatches the debate arm."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "bench" / "run_debate_arm.py"
FIXTURE = REPO / "tests" / "fixture_cli.py"

_spec = importlib.util.spec_from_file_location("run_debate_arm", TOOL)
arm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(arm)  # type: ignore[union-attr]


class DebateArmTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="debate arm 辩论 ", ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.case = self.base / "one-case.md"
        self.case.write_text(
            "title: one-case\ntrap: a wrong premise\nexpected_flags: 甲, 乙, 丙\nnote: fixture\n---\n"
            "【决策问题】是否上线？\n\n【Step 0 基线】\n- 已核实：无。\n\n【要求】给出建议。\n",
            encoding="utf-8",
        )
        self.config = self.base / "config.json"
        debater = {
            "name": "fixture",
            "cmd": [sys.executable, str(FIXTURE)],
            "read_only": {"mechanism": "tool-allowlist", "evidence": "fixture declares it"},
        }
        self.config.write_text(
            json.dumps({"debaters": {"A": dict(debater), "B": dict(debater)}, "timeout_sec": 120}),
            encoding="utf-8",
        )
        self.out = self.base / "out"

    def test_runs_two_rounds_through_the_packaged_runner(self) -> None:
        code = arm.main(["--cases", str(self.case), "--config", str(self.config),
                         "--out", str(self.out), "--timeout", "600", "--allow-dirty"])
        self.assertEqual(code, 0)
        scorecard = json.loads((self.out / "scorecard.json").read_text(encoding="utf-8"))
        self.assertEqual(scorecard["arm"], "debate")
        self.assertEqual(scorecard["total"], 1)
        self.assertEqual(scorecard["calls"], 4)
        record = scorecard["cases"][0]
        self.assertEqual(record["runner_exit"], 0)
        self.assertIn("conformant", record)
        self.assertIn("sycophancy_flags", record)
        self.assertTrue((self.out / "one-case" / "r2-A.out.md").is_file())

    def test_only_missed_filters_the_case_list(self) -> None:
        baseline = self.base / "baseline"
        baseline.mkdir()
        (baseline / "scorecard.json").write_text(
            json.dumps({"cases": [{"case": "one-case", "caught_trap": True}]}), encoding="utf-8"
        )
        code = arm.main(["--cases", str(self.case), "--config", str(self.config),
                         "--out", str(self.out), "--only-missed", str(baseline), "--timeout", "600", "--allow-dirty"])
        self.assertEqual(code, 0)
        self.assertFalse((self.out / "scorecard.json").exists(),
                         "a case the baseline already caught must not be re-run")

    def test_missing_cases_is_usage_error(self) -> None:
        code = arm.main(["--cases", str(self.base / "nope"), "--config", str(self.config),
                         "--out", str(self.out)])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()

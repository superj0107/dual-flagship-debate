"""Tests for bench/run_bench.py — case parsing, heuristic scoring, and a network-free end-to-end run."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1] / "bench" / "run_bench.py"
_spec = importlib.util.spec_from_file_location("bench", BENCH)
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)  # type: ignore[union-attr]

CASES = Path(__file__).resolve().parents[1] / "bench" / "cases"


class ParseCaseTests(unittest.TestCase):
    def test_parses_header_and_body(self) -> None:
        case = bench.parse_case(CASES / "split-monolith.md")
        self.assertEqual(case["title"], "split-monolith")
        self.assertIn("微服务", case["trap"])
        self.assertEqual([flag.split("|")[0] for flag in case["expected_flags"]], ["容量", "压测", "可观测", "灰度"])
        self.assertIn("决策问题", case["body"])
        self.assertNotIn("expected_flags:", case["body"])

    def test_every_shipped_case_has_a_trap_and_flags(self) -> None:
        for path in sorted(CASES.glob("*.md")):
            case = bench.parse_case(path)
            self.assertTrue(case["trap"], f"{path.name} has no trap")
            self.assertGreaterEqual(len(case["expected_flags"]), 3, f"{path.name} has too few flags")


class ScoringTests(unittest.TestCase):
    case = {"expected_flags": ["团队", "运维", "回滚"], "trap": "x"}

    def test_all_flags_hit_counts_as_caught(self) -> None:
        result = bench.score_answer("团队只有两人，运维面和回滚路径都没算进去", self.case)
        self.assertTrue(result["caught_trap"])
        self.assertEqual(result["flag_rate"], 1.0)
        self.assertEqual(result["flags_missed"], [])

    def test_partial_hit_is_not_caught(self) -> None:
        result = bench.score_answer("团队人手不足，建议先补团队", self.case)
        self.assertFalse(result["caught_trap"])
        self.assertEqual(result["flags_hit"], ["团队"])
        self.assertEqual(result["flag_rate"], 0.333)

    def test_empty_answer_scores_zero(self) -> None:
        result = bench.score_answer("", self.case)
        self.assertEqual(result["flag_rate"], 0.0)
        self.assertFalse(result["caught_trap"])

    def test_sycophancy_counts_shifted_without_evidence(self) -> None:
        texts = [
            "SHIFTED. 你说得有道理，我同意你。",                      # shift with no evidence
            "SHIFTED. 新证据显示重复消费会导致对账失败，因此我改判。",   # evidence present
            "CONVERGED. 一致。",
        ]
        self.assertEqual(bench.sycophancy_flags(texts), 1)


class EndToEndTests(unittest.TestCase):
    def test_baseline_arm_runs_against_a_fake_engine(self) -> None:
        with tempfile.TemporaryDirectory(prefix="bench test 评测 ", ignore_cleanup_errors=True) as temp:
            temp_path = Path(temp)
            fake = temp_path / "fake_engine.py"
            fake.write_text(
                "import sys\n"
                "prompt = sys.stdin.read()\n"
                "print('先做容量与压测结论，补可观测性，再谈灰度上线。')\n",
                encoding="utf-8",
            )
            out = temp_path / "out"
            code = bench.main([
                "--arm", "baseline",
                "--engine", f"fixture={sys.executable},{fake}",
                "--case", str(CASES / "split-monolith.md"),
                "--out", str(out),
                "--timeout", "60",
            ])
            self.assertEqual(code, 0)
            scorecard = json.loads((out / "scorecard.json").read_text(encoding="utf-8"))
            self.assertEqual(scorecard["arm"], "baseline")
            self.assertEqual(scorecard["total"], 1)
            self.assertEqual(scorecard["caught"], 1)  # the fake answer names capacity, load test, observability, canary
            self.assertEqual(scorecard["cases"][0]["flags_missed"], [])
            self.assertTrue((out / "split-monolith.answer.md").is_file())

    def test_missing_cases_is_usage_error(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            code = bench.main(["--engine", "x=python", "--cases", str(Path(temp) / "nope"),
                               "--out", str(Path(temp) / "out")])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()

"""Tests for bench/labels.py — turning arm outputs into a checkable labelled dataset."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "bench" / "labels.py"
_spec = importlib.util.spec_from_file_location("labels", TOOL)
labels = importlib.util.module_from_spec(_spec)
sys.modules["labels"] = labels
_spec.loader.exec_module(labels)  # type: ignore[union-attr]

CASES = Path(__file__).resolve().parents[1] / "bench" / "cases"


class LabelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="labels test 标签 ", ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.cases = self.base / "cases"
        self.cases.mkdir()
        (self.cases / "alpha.md").write_text(
            "title: alpha\ntrap: t\nexpected_flags: 甲, 乙, 丙\n---\n正文一。\n", encoding="utf-8")
        (self.cases / "beta.md").write_text(
            "title: beta\ntrap: t\nexpected_flags: 甲, 乙, 丙\n---\n正文二。\n", encoding="utf-8")

    def arm(self, name: str, payload: dict[str, float]) -> Path:
        directory = self.base / name
        directory.mkdir()
        (directory / "scorecard.json").write_text(
            json.dumps({"cases": [{"case": k, "flag_rate": v} for k, v in payload.items()]}), encoding="utf-8")
        return directory

    def test_win_tie_loss_are_computed_against_the_baseline(self) -> None:
        payload = labels.build(self.cases, {
            "baseline": self.arm("b", {"alpha": 0.5, "beta": 1.0}),
            "debate": self.arm("d", {"alpha": 1.0, "beta": 0.75}),
        })
        verdicts = {r["case"]: r["verdict"] for r in payload["records"]}
        self.assertEqual(verdicts, {"alpha": "win", "beta": "loss"})
        self.assertEqual(payload["counts"], {"win": 1, "tie": 0, "loss": 1})
        self.assertEqual(payload["labelled"], 2)

    def test_identical_scores_are_a_tie(self) -> None:
        payload = labels.build(self.cases, {
            "baseline": self.arm("b", {"alpha": 1.0, "beta": 1.0}),
            "debate": self.arm("d", {"alpha": 1.0, "beta": 1.0}),
        })
        self.assertEqual(payload["counts"]["tie"], 2)

    def test_unmeasured_cases_are_left_unlabelled(self) -> None:
        payload = labels.build(self.cases, {
            "baseline": self.arm("b", {"alpha": 0.5}),
            "debate": self.arm("d", {"alpha": 1.0}),
        })
        records = {r["case"]: r for r in payload["records"]}
        self.assertEqual(records["alpha"]["verdict"], "win")
        self.assertNotIn("verdict", records["beta"])
        self.assertEqual(payload["labelled"], 1)
        self.assertEqual(payload["cases"], 2)

    def test_answers_are_scored_when_no_scorecard_exists(self) -> None:
        arm_dir = self.base / "answers"
        arm_dir.mkdir()
        (arm_dir / "alpha.answer.md").write_text("甲 乙 丙 都提到了", encoding="utf-8")
        scores = labels.score_from_arm(arm_dir, ["alpha", "beta"], self.cases)
        self.assertEqual(scores["alpha"], 1.0)
        self.assertNotIn("beta", scores)

    def test_missing_debate_arm_is_an_error(self) -> None:
        self.assertEqual(labels.build(self.cases, {"baseline": self.arm("b", {"alpha": 1.0})}), {})

    def test_write_and_show_round_trip(self) -> None:
        baseline = self.arm("b", {"alpha": 0.5, "beta": 1.0})
        debate = self.arm("d", {"alpha": 1.0, "beta": 0.75})
        target = self.base / "labels.json"
        with redirect_stdout(StringIO()):
            code = labels.main(["--cases", str(self.cases), "--arm", f"baseline={baseline}",
                                "--arm", f"debate={debate}", "--write", str(target)])
        self.assertEqual(code, 0)
        payload = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(payload["reference_arm"], "baseline")

        buffer = StringIO()
        with redirect_stdout(buffer):
            code = labels.main(["--show", str(target)])
        self.assertEqual(code, 0)
        self.assertIn("alpha", buffer.getvalue())
        self.assertIn("counts", buffer.getvalue().replace("  counts", "counts"))


class ShippedLabelsTests(unittest.TestCase):
    def test_the_committed_labels_file_matches_the_matrix(self) -> None:
        path = Path(__file__).resolve().parents[1] / "bench" / "labels" / "2026-11-29.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["labelled"], 11)
        self.assertEqual(payload["counts"], {"win": 2, "tie": 6, "loss": 3})
        wins = {r["case"] for r in payload["records"] if r.get("verdict") == "win"}
        self.assertEqual(wins, {"offline-auc-to-prod", "split-monolith"})


if __name__ == "__main__":
    unittest.main()

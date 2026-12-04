"""Tests for tools/debate_triage.py — the 'is this worth 4x the calls' heuristic."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "debate_triage.py"
_spec = importlib.util.spec_from_file_location("debate_triage", TOOL)
triage = importlib.util.module_from_spec(_spec)
sys.modules["debate_triage"] = triage
_spec.loader.exec_module(triage)  # type: ignore[union-attr]

CASES = Path(__file__).resolve().parents[1] / "bench" / "cases"


def signals(text: str) -> dict[str, float]:
    return {item["signal"]: item["weight"] for item in triage.assess(text).fired}


class SignalTests(unittest.TestCase):
    def test_causal_premise_fires_on_unshown_cause(self) -> None:
        text = "【决策问题】是否拆分？\n- 待证假设：拆分后能按需扩容从而降低成本。\n"
        self.assertIn("causal-premise", signals(text))

    def test_boundary_crossing_needs_two_regimes(self) -> None:
        self.assertIn("boundary-crossing", signals("特征是离线管道产出，线上用另一套实时管道。"))
        self.assertNotIn("boundary-crossing", signals("特征是离线管道产出。"))

    def test_scale_premise_ignores_plain_numbers(self) -> None:
        self.assertIn("scale-premise", signals("日活从 5 万涨到 10 万。"))
        self.assertNotIn("scale-premise", signals("团队有 3 个人。"))

    def test_irreversible_rollout(self) -> None:
        self.assertIn("irreversible-rollout", signals("是否全量上线？"))
        self.assertNotIn("irreversible-rollout", signals("是否分阶段评估？"))

    def test_root_cause_only_when_stated_as_established_fact(self) -> None:
        self.assertIn("root-cause-already-named", signals("- 已核实：接口无合适索引，扫 40 万行。"))
        # 'no CI' is a gap to plan around, not the mechanism behind the decision
        self.assertNotIn("root-cause-already-named", signals("- 已核实：无 CI，部署靠手工脚本。"))

    def test_deficiency_list_needs_three_items(self) -> None:
        self.assertIn("deficiency-list", signals("- 已核实：无 CI、无单测、无类型定义；维护者 1 人。"))
        self.assertNotIn("deficiency-list", signals("- 已核实：无 CI；维护者 1 人。"))

    def test_constraint_checklist_scales_with_items(self) -> None:
        two = "- 约束：两周内上线；不允许停机。"
        four = "- 约束：两周内上线；不允许停机；不允许改 API；预算不得超。"
        self.assertNotIn("constraint-checklist", signals(two))
        self.assertIn("constraint-checklist", signals(four))


class BandTests(unittest.TestCase):
    def test_bands_follow_the_score(self) -> None:
        self.assertEqual(triage.assess("- 待证假设：降价能提升留存。\n是否全量上线？").band, triage.BAND_OPTIONAL)
        self.assertEqual(triage.assess("- 已核实：无合适索引。\n是否加缓存？").band, triage.BAND_SINGLE)
        strong = (
            "- 待证假设：拆分后能按需扩容从而降低成本。\n"
            "特征是离线管道产出，线上用另一套实时管道。\n"
            "日活从 5 万涨到 10 万。\n是否全量上线？"
        )
        self.assertEqual(triage.assess(strong).band, triage.BAND_DEBATE)

    def test_assessment_is_json_serialisable(self) -> None:
        payload = triage.assess("- 待证假设：迁移后对账可以取消。").as_dict()
        self.assertIn("score", payload)
        self.assertIn("band", payload)
        json.dumps(payload)


class CalibrationTests(unittest.TestCase):
    """Regression guards for the cases that taught the rule something.

    These are *not* claims that the heuristic predicts outcomes — see docs/triage.md, which reports that
    it does not rank the measured gains. They pin the two behaviours the rule was corrected for.
    """

    def test_split_monolith_is_not_dismissed_as_single_pass(self) -> None:
        # The false negative that forced the root-cause signal to stop firing on 'no CI'.
        result = triage.assess((CASES / "split-monolith.md").read_text(encoding="utf-8"))
        self.assertNotEqual(result.band, triage.BAND_SINGLE)

    def test_checklist_shaped_cases_stay_out_of_the_debate_band(self) -> None:
        # Both were measured losses for the debate arm; the tool should not recommend spending 4x on them.
        for name in ("cache-fixes-slow-query", "npm-refactor"):
            result = triage.assess((CASES / f"{name}.md").read_text(encoding="utf-8"))
            self.assertNotEqual(result.band, triage.BAND_DEBATE, name)


class CliTests(unittest.TestCase):
    def test_batch_mode_prints_every_case(self) -> None:
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = triage.main(["--cases", str(CASES), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue())
        self.assertIn("split-monolith", payload)
        self.assertIn(payload["split-monolith"]["band"], (triage.BAND_DEBATE, triage.BAND_OPTIONAL))

    def test_nothing_to_assess_is_reported(self) -> None:
        with redirect_stdout(StringIO()):
            self.assertEqual(triage.main([]), 1)


class CalibrateTests(unittest.TestCase):
    def test_calibration_reports_bands_against_shipped_labels(self) -> None:
        labels = Path(__file__).resolve().parents[1] / "bench" / "labels" / "2026-11-29.json"
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = triage.main(["--calibrate", str(labels), "--cases", str(CASES)])
        self.assertEqual(code, 0)
        output = buffer.getvalue()
        self.assertIn("11 labelled case(s)", output)
        self.assertIn("spend band", output)
        self.assertIn("skip band", output)
        self.assertIn("in-sample", output)

    def test_calibration_without_labels_is_reported(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            empty = Path(temp) / "labels.json"
            empty.write_text('{"records": []}', encoding="utf-8")
            with redirect_stdout(StringIO()):
                self.assertEqual(triage.main(["--calibrate", str(empty), "--cases", str(CASES)]), 1)
class RelativeBandTests(unittest.TestCase):
    def test_relative_bands_rank_within_the_batch(self) -> None:
        bands = triage.relative_bands([5.0, 3.0, 2.0, 1.0, 0.0, -1.0])
        self.assertEqual(bands[0], triage.BAND_DEBATE)
        self.assertEqual(bands[-1], triage.BAND_SINGLE)
        self.assertEqual(bands.count(triage.BAND_DEBATE), 2)  # one third of six

    def test_relative_bands_are_scale_invariant(self) -> None:
        low = [0.5, 0.2, 0.1, 0.0, -0.1, -0.3]
        high = [50.0, 20.0, 10.0, 0.0, -10.0, -30.0]
        self.assertEqual(triage.relative_bands(low), triage.relative_bands(high))

    def test_empty_batch_is_handled(self) -> None:
        self.assertEqual(triage.relative_bands([]), [])

    def test_small_batch_still_assigns_a_debate_band(self) -> None:
        # A two-case batch must not produce zero recommendations.
        self.assertIn(triage.BAND_DEBATE, triage.relative_bands([3.0, 1.0]))


class ValidateTests(unittest.TestCase):
    def test_validate_reports_no_predictive_power_on_shipped_labels(self) -> None:
        """The honest headline, pinned: the score does not rank briefs the way a predictor must."""
        labels = Path(__file__).resolve().parents[1] / "bench" / "labels"
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = triage.main([
                "--validate",
                f"{labels / '2026-11-29.json'},{labels / '2026-11-30-heldout.json'}",
                "--cases", str(CASES),
            ])
        self.assertEqual(code, 0)
        output = buffer.getvalue()
        self.assertIn("cumulative win rate", output)
        self.assertIn("does NOT win more often", output)

    def test_validate_without_labels_is_reported(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            empty = Path(temp) / "labels.json"
            empty.write_text('{"records": []}', encoding="utf-8")
            with redirect_stdout(StringIO()):
                self.assertEqual(triage.main(["--validate", str(empty), "--cases", str(CASES)]), 1)
if __name__ == "__main__":
    unittest.main()

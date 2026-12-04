"""Tests for bench/lint_cases.py — the guard against non-discriminating cases."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "bench" / "lint_cases.py"
_spec = importlib.util.spec_from_file_location("lint_cases", TOOL)
lint = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lint)  # type: ignore[union-attr]

CASES = Path(__file__).resolve().parents[1] / "bench" / "cases"


def write_case(directory: Path, name: str, flags: str, body: str, trap: str = "a wrong premise") -> Path:
    path = directory / f"{name}.md"
    path.write_text(
        f"title: {name}\ntrap: {trap}\nexpected_flags: {flags}\nnote: fixture\n---\n{body}\n",
        encoding="utf-8",
    )
    return path


class LintTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="lint test 用例 ", ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def run_lint(self, *extra: str) -> tuple[int, dict]:
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = lint.main(["--cases", str(self.dir), "--json", *extra])
        payload = {}
        try:
            payload = json.loads(buffer.getvalue())
        except json.JSONDecodeError:
            pass
        return code, payload

    def test_case_whose_flags_are_not_in_the_brief_passes(self) -> None:
        write_case(self.dir, "good", "幂等, 重试, 补偿", "评审这个方案：消息投递至少一次。")
        code, payload = self.run_lint()
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["failures"], 0)

    def test_case_whose_flags_are_copied_from_the_brief_fails(self) -> None:
        write_case(self.dir, "echo", "团队, 运维, 回滚", "团队只有两人，运维面大，缺少回滚。")
        code, payload = self.run_lint()
        self.assertEqual(code, 1)
        report = payload["cases"][0]
        self.assertEqual(report["earned_flags"], [])
        self.assertEqual(len(report["free_flags"]), 3)
        self.assertTrue(any("verbatim" in problem for problem in report["problems"]))
        self.assertTrue(any("cannot discriminate" in problem for problem in report["problems"]))

    def test_half_free_threshold_is_enforced(self) -> None:
        write_case(self.dir, "half", "团队, 幂等, 补偿, 重试", "这只是提醒：团队只有两人。")
        code, payload = self.run_lint()
        self.assertEqual(code, 0, payload)  # 1/4 free is acceptable
        write_case(self.dir, "half2", "团队, 运维, 幂等", "团队两人，运维面大。")
        code, payload = self.run_lint()
        self.assertEqual(code, 1)  # 2/3 free is not

    def test_missing_trap_and_too_few_flags_fail(self) -> None:
        write_case(self.dir, "thin", "只有一个", "正文。", trap="")
        code, payload = self.run_lint()
        self.assertEqual(code, 1)
        problems = " ".join(payload["cases"][0]["problems"])
        self.assertIn("no trap", problems)
        self.assertIn("minimum", problems)

    def test_duplicate_titles_fail(self) -> None:
        write_case(self.dir, "dup", "甲, 乙, 丙", "正文一。")
        path = self.dir / "dup-copy.md"
        path.write_text("title: dup\ntrap: t\nexpected_flags: 甲, 乙, 丙\n---\n正文二。\n", encoding="utf-8")
        code, payload = self.run_lint()
        self.assertEqual(code, 1)
        self.assertTrue(any("duplicate title" in " ".join(case["problems"]) for case in payload["cases"]))

    def test_shipped_cases_all_discriminate(self) -> None:
        """The real suite must stay above the bar; this is the regression guard."""
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = lint.main(["--cases", str(CASES)])
        self.assertEqual(code, 0, buffer.getvalue())


if __name__ == "__main__":
    unittest.main()

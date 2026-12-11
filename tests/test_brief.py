#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""brief.py 的单元测试：听众画像、时间/页数预算、问答准备与整链路输出。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))

import brief as BR      # noqa: E402
import paper as P       # noqa: E402
import run_case         # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "ok"


def fixture_doc():
    text = (FIXTURE / "paper.md").read_text(encoding="utf-8")
    return P.parse(text, "paper.md")


class AudienceTest(unittest.TestCase):
    def test_profiles(self):
        self.assertEqual(BR.audience_profile("组会（导师 + 同门）")["profile"], "课题组内行")
        self.assertEqual(BR.audience_profile("答辩评委")["profile"], "答辩评委")
        self.assertEqual(BR.audience_profile("本科生科普讲座")["profile"], "低专业背景听众")
        self.assertEqual(BR.audience_profile("企业合作方")["profile"], "应用/合作方")
        self.assertEqual(BR.audience_profile("跨学科听众")["profile"], "跨学科听众")
        self.assertEqual(BR.audience_profile("未说明")["profile"], "混合学术听众")


class BudgetTest(unittest.TestCase):
    def test_allocate_sums(self):
        for total in (5, 8, 12, 15, 20, 30, 45, 60):
            alloc = BR.allocate(total, [r for _, r in BR.SECTION_PLAN])
            self.assertEqual(sum(alloc), total)
            self.assertTrue(all(x >= 0 for x in alloc))
            if total >= len(BR.SECTION_PLAN):
                self.assertTrue(all(x >= 1 for x in alloc))

    def test_slide_budget_sums(self):
        for cap in (6, 8, 10, 12, 15, 20, 24):
            budget = BR.slide_budget(cap)
            self.assertEqual(budget["cap"], cap)
            self.assertEqual(budget["total_main"], cap)
            self.assertGreaterEqual(budget["main"]["evidence"], 1)
            self.assertGreaterEqual(budget["main"]["backup"], 1)


class BriefTest(unittest.TestCase):
    def test_build_with_audience_and_minutes(self):
        doc = fixture_doc()
        brief, qa, warnings = BR.build(doc, {
            "case_id": "talk-ok",
            "audience": "组会（导师 + 同门 8 人）",
            "minutes": 12,
            "slides": 9,
            "goal": "让导师认可方法与证据边界",
        })
        self.assertEqual(brief["audience"]["profile"], "课题组内行")
        self.assertEqual(brief["time"]["total_minutes"], 12)
        self.assertEqual(sum(s["minutes"] for s in brief["time"]["sections"]), 12)
        self.assertEqual(brief["slides"]["total_main"], 9)
        self.assertTrue(brief["on_stage"])
        self.assertTrue(brief["off_stage"])
        self.assertEqual(len(qa), 6)
        ready = [q for q in qa if q["status"] == "ready"]
        self.assertGreaterEqual(len(ready), 5)
        self.assertTrue(all(q["question"] for q in qa))

    def test_missing_audience_and_minutes_use_defaults(self):
        doc = fixture_doc()
        brief, _, warnings = BR.build(doc, {"case_id": "x", "slides": 10})
        self.assertEqual(brief["audience"]["profile"], "混合学术听众")
        self.assertEqual(brief["time"]["total_minutes"], 15)
        self.assertTrue(any("听众" in w for w in warnings))
        self.assertTrue(any("目标" in w for w in warnings))

    def test_qa_marks_needs_author_without_evidence(self):
        doc = P.parse("# 空材料\n\n## Abstract\n只有一句话。", "empty.md")
        _, qa, warnings = BR.build(doc, {"audience": "组会", "minutes": 10})
        self.assertTrue(any(q["status"] == "needs_author" for q in qa))
        self.assertTrue(any("不替作者编答案" in w for w in warnings))

    def test_slide_hint_for_roles(self):
        brief, _, _ = BR.build(fixture_doc(), {"audience": "答辩评委", "minutes": 12})
        for role in ("title", "problem", "method", "evidence", "limits", "conclusion"):
            self.assertTrue(BR.slide_hint(role, brief))


class IntegrationTest(unittest.TestCase):
    def test_run_case_emits_brief_and_qa(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            res = run_case.run(FIXTURE, out)
            self.assertEqual(res["status"], "ok")
            self.assertIn("brief", res)
            self.assertIn("qa", res)
            self.assertTrue((out / "brief.json").exists())
            self.assertTrue((out / "qa.json").exists())
            self.assertTrue((out / "outline.json").exists())
            qa = json.loads((out / "qa.json").read_text(encoding="utf-8"))
            self.assertEqual(len(qa["questions"]), 6)
            self.assertGreaterEqual(qa["ready"], 5)
            brief = json.loads((out / "brief.json").read_text(encoding="utf-8"))
            self.assertEqual(sum(s["minutes"] for s in brief["time"]["sections"]),
                             brief["time"]["total_minutes"])


if __name__ == "__main__":
    unittest.main()

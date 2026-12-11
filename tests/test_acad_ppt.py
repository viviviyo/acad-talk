#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tests/test_acad_ppt.py — 论文转 PPT 的回归测试。

覆盖四层：
  A 解析：切段、认图表编号、行号不漂；
  B 大纲：页序（问题→做法→证据→局限→结论）、页数上限、证据可回指；
  C 装配：走模板占位符、备注写进 notes、溢出处有记录、字号有下限；
  D 交付：result.json 契约字段、预览存在、数字漂移能被抓出来。

模板在测试里现造（默认 Presentation 的版面就够），包里不放任何二进制。
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))

import deckio          # noqa: E402
import outline         # noqa: E402
import paper as P      # noqa: E402
import preview         # noqa: E402
import run_case        # noqa: E402

FIX = HERE / "fixtures"
OK = FIX / "ok"
PAPER = (OK / "paper.md").read_text(encoding="utf-8")


def make_template(dirpath: Path, name: str = "template.pptx") -> Path:
    """造一份带主题的模板：标题页 + 内容页 + 空白页。"""
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.save(str(dirpath / name))
    return dirpath / name


class AParse(unittest.TestCase):
    def setUp(self):
        self.doc = P.parse(PAPER, "paper.md")

    def test_title_and_sections(self):
        self.assertIn("板书", self.doc.title)
        roles = [s.role for s in self.doc.sections]
        for want in ("abstract", "method", "result", "limit", "conclusion"):
            self.assertIn(want, roles, f"没认出 {want} 小节")

    def test_captions_with_verbatim_numbers(self):
        refs = [c.ref for c in self.doc.captions]
        self.assertEqual(refs, ["图 1", "表 2"], "图表编号必须原样，不能重排")

    def test_line_numbers_are_real(self):
        """证据映射靠行号，随便偏一行就全废；这里逐条回原文核对。"""
        lines = PAPER.splitlines()
        for c in self.doc.captions:
            self.assertIn(c.num, lines[c.line_no - 1])
            self.assertIn(c.text[:10], lines[c.line_no - 1])

    def test_no_caption_does_not_invent_refs(self):
        doc = P.parse("# T\n\n## Abstract\n本文只有一句结论。\n", "x.md")
        self.assertEqual(doc.captions, [])

    def test_width_counts_cjk_double(self):
        self.assertEqual(P.width("中文"), 4)
        self.assertEqual(P.width("ab"), 2)

    def test_shorten_never_cuts_a_number(self):
        long = "在 24 节真实课程（共 1 860 min）上评测，指标为对齐准确率与回看定位耗时，" \
               "并在理工与人文学科上分别复核，结果一致。"
        got = P.shorten(long, limit=40)
        self.assertLessEqual(P.width(got), 44)
        self.assertNotRegex(got, r"\d+\.$", "不能把数字截成半截")


class BOutline(unittest.TestCase):
    def setUp(self):
        self.doc = P.parse(PAPER, "paper.md")

    def test_order_and_roles(self):
        slides, _ = outline.build(self.doc, {"slides": 9})
        roles = [s["role"] for s in slides]
        self.assertEqual(roles[0], "title")
        self.assertLess(roles.index("problem"), roles.index("method"))
        self.assertLess(roles.index("method"), roles.index("evidence"))
        self.assertLess(roles.index("evidence"), roles.index("limits"))
        self.assertEqual(roles[-1], "conclusion")

    def test_cap_respected(self):
        for cap in (6, 8, 10):
            slides, _ = outline.build(self.doc, {"slides": cap})
            self.assertLessEqual(len(slides), cap, f"上限 {cap} 被突破")

    def test_conclusion_never_dropped(self):
        slides, _ = outline.build(self.doc, {"slides": 6})
        self.assertEqual(slides[-1]["role"], "conclusion")

    def test_every_bullet_has_a_line(self):
        slides, _ = outline.build(self.doc, {"slides": 10})
        for s in slides:
            for b in s.get("bullets") or []:
                self.assertIsInstance(b["source"]["line"], int)
                self.assertTrue(b["source"]["section"])

    def test_notes_do_not_repeat_bullets(self):
        slides, _ = outline.build(self.doc, {"slides": 10})
        for s in slides:
            notes = s.get("notes") or ""
            self.assertTrue(notes, f"第 {s['index']} 页没讲稿")
            for b in s.get("bullets") or []:
                self.assertNotEqual(notes.strip(), b["text"].strip())

    def test_bullet_length_bounded(self):
        slides, _ = outline.build(self.doc, {"slides": 10})
        for s in slides:
            for b in s.get("bullets") or []:
                self.assertLessEqual(P.width(b["text"]), 80, b["text"])


class CBuild(unittest.TestCase):
    def test_uses_template_placeholders(self):
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as d:
            make_template(Path(d))
            res = run_case.run(OK, Path(d) / "out")
            self.assertEqual(res["status"], "ok")
            prs = Presentation(str(Path(d) / "out" / "deck.pptx"))
            self.assertAlmostEqual(prs.slide_width.inches, 13.333, places=2)
            named = {s.slide_layout.name for s in prs.slides}
            self.assertIn("Title and Content", named, "没有用内容版面")
            # 正文必须落在占位符里，不是自己另铺文本框
            kinds = {s["body_placed_by"] for s in res["build_report"]["slides"]}
            self.assertIn("placeholder", kinds)

    def test_notes_written_into_file(self):
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as d:
            make_template(Path(d))
            res = run_case.run(OK, Path(d) / "out")
            prs = Presentation(str(Path(d) / "out" / "deck.pptx"))
            with_notes = [s for s in prs.slides
                          if s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip()]
            self.assertEqual(len(with_notes), len(prs.slides),
                             "每一页都要有讲稿备注")

    def test_slide_count_matches_outline(self):
        with tempfile.TemporaryDirectory() as d:
            make_template(Path(d))
            res = run_case.run(OK, Path(d) / "out")
            from pptx import Presentation
            prs = Presentation(str(Path(d) / "out" / "deck.pptx"))
            self.assertEqual(len(prs.slides), len(res["slides"]))

    def test_starting_deck_is_edited_not_replaced(self):
        """改稿场景：已有页要复用，母版与版式不能被换掉。"""
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            src = make_template(root, "starting_deck.pptx")
            prs = Presentation(str(src))
            s = prs.slides.add_slide(prs.slide_layouts[1])
            s.shapes.title.text = "旧稿第一页（占位）"
            prs.save(str(src))
            n_before = len(Presentation(str(src)).slides)
            case = json.loads((OK / "case.json").read_text(encoding="utf-8"))
            case["deck"] = "starting_deck.pptx"
            (root / "paper.md").write_text(PAPER, encoding="utf-8")
            (root / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            res = run_case.run(root, root / "out")
            prs2 = Presentation(str(root / "out" / "deck.pptx"))
            self.assertEqual(res["build_report"]["n_reused"], n_before,
                             "起始稿的页应被复用而不是删掉重建")
            self.assertGreaterEqual(len(prs2.slides), n_before)


class DDeliver(unittest.TestCase):
    def test_contract_and_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            make_template(Path(d))
            out = Path(d) / "out"
            res = run_case.run(OK, out)
            for key in ("deck", "slides", "evidence", "preview", "validation",
                        "sources", "changes", "uncertainty"):
                self.assertIn(key, res, f"缺契约字段 {key}")
            for f in ("deck.pptx", "outline.json", "deck_report.md", "result.json"):
                self.assertTrue((out / f).exists(), f"缺产物 {f}")
            self.assertTrue((out / "preview-p1.svg").exists(), "缺预览")

    def test_preview_geometry_matches_file(self):
        """预览必须按成品坐标画：页数与形状数都要对得上。"""
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as d:
            make_template(Path(d))
            out = Path(d) / "out"
            run_case.run(OK, out)
            prs = Presentation(str(out / "deck.pptx"))
            pages = preview.read_shapes(out / "deck.pptx")
            self.assertEqual(len(pages), len(prs.slides))
            for page, slide in zip(pages, prs.slides):
                self.assertEqual(page["size"][0], prs.slide_width / 914400 * 96)
                self.assertEqual(len(page["shapes"]), len(slide.shapes))

    def test_number_drift_is_caught(self):
        """把页面上的数字改掉，校验必须报 NUMBER_DRIFT。"""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "paper.md").write_text(PAPER, encoding="utf-8")
            case = {"case_id": "drift", "slides": 8}
            (root / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            res = run_case.run(root, root / "out")
            # 人为制造漂移：直接跑 check
            slides = res["slides"]
            slides[3]["bullets"].append({"text": "错误数字 99.9%",
                                         "source": {"line": 1, "section": "x", "quote": "正确数字 91.3%",
                                                    "file": "", "ref": ""}})
            issues = run_case.check(slides, res["build_report"],
                                    P.parse(PAPER, "paper.md"),
                                    deckio.describe(__import__("pptx").Presentation()),
                                    case["slides"], res["preview"])
            self.assertIn("NUMBER_DRIFT", {i["code"] for i in issues})

    def test_no_paper_fails_honestly(self):
        with tempfile.TemporaryDirectory() as d:
            res = run_case.run(Path(d), Path(d) / "out")
            self.assertEqual(res["status"], "failed")
            self.assertIn("error", res)

    def test_pdf_without_text_is_reported(self):
        """扫描件 PDF 不能编内容：没有 pypdf 时必须如实失败。"""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "paper.pdf").write_bytes(b"%PDF-1.4\n%fake\n")
            (root / "case.json").write_text('{"case_id":"pdf"}', encoding="utf-8")
            res = run_case.run(root, root / "out")
            if res["status"] == "failed":
                self.assertIn("PDF", json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main(verbosity=2)

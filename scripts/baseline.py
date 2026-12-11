#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
baseline.py — 确定性「基础 Agent」对照稿。

用途：做使用增益的 A/B 对照时，基线不能靠另一个模型现编。
这里用一段固定规则模拟「不做结构重写」的基础做法：
论文段落直接搬进默认版式，一页一段，不写证据、不写备注、不用模板占位符。

    python scripts/baseline.py <论文.md> <输出目录>

产出 baseline.pptx + baseline_meta.json（含 audit 读数），供 compare.py 对比。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import audit as A  # noqa: E402


def paragraphs(text: str) -> list[str]:
    blocks = [re.sub(r"\s+", " ", b).strip() for b in re.split(r"\n\s*\n", text)]
    return [b for b in blocks if len(b) >= 20]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("paper")
    ap.add_argument("outdir")
    args = ap.parse_args()

    text = Path(args.paper).read_text(encoding="utf-8", errors="ignore")
    blocks = paragraphs(text)[:10]
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "论文汇报"
    if len(title_slide.placeholders) > 1:
        title_slide.placeholders[1].text = "基础对照稿（不做结构重写）"

    for block in blocks:
        slide = prs.slides.add_slide(prs.slide_layouts[6])  # 空白版式
        box = slide.shapes.add_textbox(Inches(0.6), Inches(0.6), Inches(12.1), Inches(6.2))
        frame = box.text_frame
        frame.word_wrap = True
        frame.text = block[:900]
        for paragraph in frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(16)

    deck_path = outdir / "baseline.pptx"
    prs.save(str(deck_path))
    aud = A.audit(deck_path, None, [], outdir)
    summary = aud.get("summary") or {}
    meta = {
        "engine": "baseline-rule",
        "n_slides": aud.get("deck", {}).get("n_slides"),
        "placeholder_text_ratio": summary.get("placeholder_text_ratio"),
        "slides_with_notes": 0,
        "evidence_slides": 0,
        "template": None,
        "method": "段落直搬：一页一段、空白版式、无证据映射、无备注、无模板占位符",
    }
    (outdir / "baseline_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

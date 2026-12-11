#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
compare.py — 把 Skill 稿与基础对照稿的机器可核对差异写成对照表。

    python scripts/compare.py <skill_audit.json> <baseline_meta.json> <输出目录>

只比较能机器核对的项：页数、占位符文字占比、有备注页数、证据页数、
模板继承、图片拉伸。不比较「好看」这类主观项。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    if len(sys.argv) != 4:
        print("用法: python scripts/compare.py <skill_audit.json> <baseline_meta.json> <输出目录>", file=sys.stderr)
        return 2
    audit = load(sys.argv[1])
    baseline = load(sys.argv[2])
    outdir = Path(sys.argv[3])
    outdir.mkdir(parents=True, exist_ok=True)

    summary = audit.get("summary") or {}
    consistency = audit.get("consistency") or {}
    skill = {
        "n_slides": (audit.get("deck") or {}).get("n_slides"),
        "placeholder_text_ratio": summary.get("placeholder_text_ratio"),
        "slides_with_notes": (
            (audit.get("deck") or {}).get("n_slides", 0) - len(summary.get("slides_missing_notes") or [])
            if audit.get("deck") else None),
        "slides_outside_template": len(summary.get("slides_outside_template") or []),
        "stretched_images": len(summary.get("stretched_images") or []),
        "title_top_spread_in": consistency.get("title_top_spread_in"),
    }
    base = {
        "n_slides": baseline.get("n_slides"),
        "placeholder_text_ratio": baseline.get("placeholder_text_ratio"),
        "slides_with_notes": baseline.get("slides_with_notes"),
        "slides_outside_template": None,
        "stretched_images": None,
        "title_top_spread_in": None,
    }

    def fmt(value):
        if value is None:
            return "未测"
        if isinstance(value, float):
            return f"{value:.3f}"
        return str(value)

    rows = [
        ("页数", skill["n_slides"], base["n_slides"]),
        ("文字落在占位符的比例", skill["placeholder_text_ratio"], base["placeholder_text_ratio"]),
        ("有备注的页数", skill["slides_with_notes"], base["slides_with_notes"]),
        ("不在模板版面表内的页数", skill["slides_outside_template"], base["slides_outside_template"]),
        ("图片被拉伸的页数", skill["stretched_images"], base["stretched_images"]),
        ("标题顶部位置极差（英寸）", skill["title_top_spread_in"], base["title_top_spread_in"]),
    ]
    lines = ["# Skill 稿 vs 基础对照稿（机器可核对项）", "",
             "| 指标 | Skill 稿 | 基础稿 | 差异 |", "| --- | --- | --- | --- |"]
    for name, a, b in rows:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            delta = f"{a - b:+.3f}" if isinstance(a, float) or isinstance(b, float) else f"{a - b:+d}"
        else:
            delta = "—"
        lines.append(f"| {name} | {fmt(a)} | {fmt(b)} | {delta} |")
    lines += ["", "复跑方式：`python scripts/run_case.py --input <案例> --out <目录>` 生成 Skill 稿；",
              "`python scripts/baseline.py <论文> <目录>` 生成基础稿；再跑本脚本。",
              "", "说明：基础稿是固定规则的确定性对照，不代表任何具体模型的实际水平；",
              "差异只说明「结构重写 + 证据映射 + 模板占位符」这三项在机器可核对指标上的作用。"]
    (outdir / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

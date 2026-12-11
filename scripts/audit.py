#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
audit.py — 成品 pptx 的模板继承与整册一致性审计。

为什么单独审：题面把「模板是否被真实套用」和「整册是否一致」列为硬判据。
生成时自认为用对了版式不够，要从**成品文件**反读一遍：
每页用了哪个版式、文字是否落在占位符里、标题位置是否一致、
字号阶梯是否收敛、页脚/页码是否在、图片有没有被拉伸。

输出 audit.json；读不到（缺 python-pptx）就如实写 engine=zip 与限制。
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path


def _theme_fonts(path: Path) -> dict:
    """从 theme1.xml 读主题字体（不依赖 python-pptx）。"""
    try:
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n)]
            if not names:
                return {}
            xml = z.read(sorted(names)[0]).decode("utf-8", "ignore")
        major = re.search(r"<a:majorFont>.*?<a:latin typeface=\"([^\"]*)\"", xml, re.S)
        minor = re.search(r"<a:minorFont>.*?<a:latin typeface=\"([^\"]*)\"", xml, re.S)
        return {"major": major.group(1) if major else None,
                "minor": minor.group(1) if minor else None}
    except (OSError, zipfile.BadZipFile):
        return {}


def _zip_fallback(deck_path: Path, outdir: Path) -> dict:
    """没有 python-pptx 时的最小审计：页数、每页文字、是否含占位符标记。"""
    slides = []
    try:
        with zipfile.ZipFile(deck_path) as z:
            names = sorted(n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n))
            for idx, name in enumerate(names, start=1):
                xml = z.read(name).decode("utf-8", "ignore")
                texts = [re.sub(r"<[^>]+>", "", t) for t in re.findall(r"<a:t>(.*?)</a:t>", xml, re.S)]
                slides.append({"slide": idx, "texts": texts,
                               "has_placeholder": "<p:ph" in xml})
    except (OSError, zipfile.BadZipFile) as exc:
        result = {"engine": "none", "error": f"打不开 pptx：{exc}", "limitation": "未做模板继承审计"}
        (outdir / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result
    result = {"engine": "zip", "n_slides": len(slides), "slides": slides,
              "limitation": "缺 python-pptx，只能读页数与文字；占位符继承、字号与位置未审计"}
    (outdir / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def audit(deck_path: Path, template_path: Path | None, outline_slides: list[dict], outdir: Path) -> dict:
    deck_path = Path(deck_path)
    outdir = Path(outdir)
    try:
        from pptx import Presentation
        from pptx.util import Emu
    except ImportError:
        return _zip_fallback(deck_path, outdir)

    prs = Presentation(str(deck_path))
    template_layouts = set()
    if template_path and Path(template_path).exists():
        try:
            tpl = Presentation(str(template_path))
            template_layouts = {lay.name for lay in tpl.slide_layouts}
        except Exception:  # noqa: BLE001
            template_layouts = set()

    def inches(value):
        return round(float(Emu(value).inches), 3) if value is not None else None

    records = []
    title_tops, title_lefts, font_sizes = [], [], []
    placeholder_text = 0
    free_text = 0
    images = []
    for index, slide in enumerate(prs.slides, start=1):
        placeholders, free_boxes = [], 0
        slide_sizes = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                if shape.is_placeholder:
                    placeholder_text += 1
                    placeholders.append({
                        "name": shape.name,
                        "idx": int(shape.placeholder_format.idx),
                        "type": str(shape.placeholder_format.type).split(" ")[0].lower(),
                        "box": [inches(shape.left), inches(shape.top), inches(shape.width), inches(shape.height)],
                    })
                    if (str(shape.placeholder_format.type).split(" ")[0].lower() in ("title", "center_title")
                            and index > 1):
                        title_tops.append(inches(shape.top))
                        title_lefts.append(inches(shape.left))
                else:
                    free_boxes += 1
                    free_text += 1
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.size:
                            slide_sizes.append(round(float(run.font.size.pt), 1))
            if shape.shape_type == 13 or getattr(shape, "image", None):  # PICTURE
                try:
                    img_w, img_h = shape.image.size
                    box_w, box_h = shape.width, shape.height
                    if box_w and box_h:
                        box_ratio = box_w / box_h
                        img_ratio = img_w / img_h
                        distortion = abs(box_ratio - img_ratio) / img_ratio * 100
                        images.append({"slide": index, "shape": shape.name,
                                       "distortion_pct": round(distortion, 2),
                                       "stretched": distortion > 2.0})
                except Exception:  # noqa: BLE001
                    pass
        font_sizes.extend(slide_sizes)
        records.append({
            "slide": index,
            "layout": slide.slide_layout.name,
            "layout_in_template": (slide.slide_layout.name in template_layouts) if template_layouts else None,
            "placeholders": placeholders,
            "free_text_boxes": free_boxes,
            "font_sizes_pt": sorted(set(slide_sizes)),
            "notes_present": bool(slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip()),
        })

    def spread(values):
        values = [v for v in values if v is not None]
        return round(max(values) - min(values), 3) if values else None

    size_counts: dict[str, int] = {}
    for size in font_sizes:
        key = f"{size:g}"
        size_counts[key] = size_counts.get(key, 0) + 1

    total_text = placeholder_text + free_text
    result = {
        "engine": "python-pptx",
        "deck": {"n_slides": len(prs.slides),
                 "size_in": [inches(prs.slide_width), inches(prs.slide_height)]},
        "theme_fonts": _theme_fonts(deck_path),
        "inheritance": records,
        "consistency": {
            "title_top_spread_in": spread(title_tops),
            "title_left_spread_in": spread(title_lefts),
            "font_sizes_pt": sorted({round(s, 1) for s in font_sizes}),
            "font_size_counts": size_counts,
            "footer_present": any(
                any(str(p["type"]) == "footer" for p in r["placeholders"]) for r in records),
            "page_number_present": any(
                any(str(p["type"]).startswith("slide_number") for p in r["placeholders"]) for r in records),
        },
        "images": images,
        "summary": {
            "placeholder_text_ratio": round(placeholder_text / total_text, 3) if total_text else None,
            "slides_with_free_text": sum(1 for r in records if r["free_text_boxes"]),
            "slides_missing_notes": [r["slide"] for r in records if not r["notes_present"]],
            "slides_outside_template": [r["slide"] for r in records if r["layout_in_template"] is False],
            "stretched_images": [i["slide"] for i in images if i["stretched"]],
            "slides_in_outline": len(outline_slides),
        },
    }
    (outdir / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result

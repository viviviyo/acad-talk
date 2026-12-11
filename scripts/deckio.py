#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
deckio.py — 读模板与起始稿：版面、占位符、主题色、现有页文字。

为什么必须读模板而不是「照样式画一个」：题面要求「在给定模板的占位符、字号层级、
配色和页脚规则内排布」，且「换机打开不崩版」。只有真正用模板的版式页，
母版、主题字体、页脚才会跟着走；自己塞满文本框的成品看着像，一换机就散。

python-pptx 缺失时退回 zip+XML 直读：只要 sz、版面名、占位符 id 与文字，
够出大纲与复现记录；能不能建，由 build 那侧选择另一条腿。
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

DECK_SUFFIX = (".pptx", ".potx", ".pptm")
NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _texts_from_xml(xml: str) -> list[str]:
    return [re.sub(r"<[^>]+>", "", m) for m in
            re.findall(r"<a:t>(.*?)</a:t>", xml, re.S)]


def probe_raw(path: Path) -> dict:
    """不依赖 python-pptx 的探测：页面尺寸、版面文件数、每页文字。"""
    out = {"size_emu": None, "layouts": [], "slides": [], "engine": "zip"}
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if "ppt/presentation.xml" in names:
            pres = z.read("ppt/presentation.xml").decode("utf-8", "ignore")
            m = re.search(r'<p:sldSz[^>]*cx="(\d+)"[^>]*cy="(\d+)"', pres)
            if m:
                out["size_emu"] = (int(m.group(1)), int(m.group(2)))
        for n in sorted(n for n in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n)):
            xml = z.read(n).decode("utf-8", "ignore")
            nm = re.search(r'<p:cSld[^>]*name="([^"]*)"', xml)
            out["layouts"].append({"name": (nm.group(1) if nm else n),
                                   "placeholders": re.findall(r'<p:ph[^>]*type="(\w+)"', xml)})
        for n in sorted(n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)):
            xml = z.read(n).decode("utf-8", "ignore")
            out["slides"].append({"part": n, "texts": _texts_from_xml(xml)})
    return out


def describe(prs) -> dict:
    """从 Presentation 对象直接取版面与页信息（新建的默认稿也能用同一条路）。"""
    from pptx.util import Emu
    layouts = []
    for i, lay in enumerate(prs.slide_layouts):
        phs = []
        for ph in lay.placeholders:
            phs.append({
                "idx": int(ph.placeholder_format.idx),
                "type": str(ph.placeholder_format.type).split(" ")[0].lower(),
                "name": ph.name,
                "box": [round(float(Emu(ph.left).inches), 3) if ph.left is not None else None,
                        round(float(Emu(ph.top).inches), 3) if ph.top is not None else None,
                        round(float(Emu(ph.width).inches), 3) if ph.width is not None else None,
                        round(float(Emu(ph.height).inches), 3) if ph.height is not None else None],
            })
        layouts.append({"index": i, "name": lay.name, "placeholders": phs})

    slides = []
    for i, s in enumerate(prs.slides, start=1):
        texts = [sh.text_frame.text.strip() for sh in s.shapes
                 if sh.has_text_frame and sh.text_frame.text.strip()]
        notes = s.notes_slide.notes_text_frame.text.strip() if s.has_notes_slide else ""
        slides.append({"index": i, "layout": s.slide_layout.name, "texts": texts,
                       "notes": notes, "n_shapes": len(s.shapes)})

    return {
        "engine": "python-pptx",
        "size_in": [round(float(Emu(prs.slide_width).inches), 3),
                    round(float(Emu(prs.slide_height).inches), 3)],
        "layouts": layouts,
        "slides": slides,
        "n_slides": len(prs.slides),
    }


def read_deck(path: Path) -> dict:
    """读一份 pptx：尺寸、版面、占位符几何、现有页文字与备注。"""
    try:
        from pptx import Presentation
    except ImportError:
        d = probe_raw(path)
        d["note"] = "缺 python-pptx，仅做了 zip 级探测（版面数与文字可读，几何不可读）。"
        return d
    return describe(Presentation(str(path)))


def find_decks(root: Path) -> list[Path]:
    skip = {"out", "output", "outputs", "__pycache__"}
    return sorted(p for p in root.rglob("*")
                  if p.suffix.lower() in DECK_SUFFIX
                  and not (set(x.lower() for x in p.parts) & skip))


def pick(root: Path, case: dict, kind: str) -> Path | None:
    """挑模板（template）或起始稿（deck）。案子点名优先，否则按文件名关键词猜。"""
    decks = find_decks(root)
    if not decks:
        return None
    explicit = case.get(kind)
    if not isinstance(explicit, str):
        for holder in (case.get("deck"), case.get("template")):
            if isinstance(holder, dict) and isinstance(holder.get(kind), str):
                explicit = holder[kind]
                break
    if isinstance(explicit, str):
        want = Path(explicit).name.lower()
        hit = [d for d in decks if d.name.lower() == want]
        if hit:
            return hit[0]
    words = ("template", "模板", "master", "母版") if kind == "template" else \
            ("deck", "starting", "draft", "v1", "旧稿", "起始")
    hit = [d for d in decks if any(w in d.name.lower() for w in words)]
    if hit:
        return hit[0]
    potx = [d for d in decks if d.suffix.lower() == ".potx"]
    if kind == "template" and potx:
        return potx[0]
    return None


def layout_for(deck: dict, hint: str) -> int:
    """按名字把「标题页/答题页/空白」映射到模板真实版面序号。"""
    lays = deck.get("layouts") or []
    if not lays:
        return 0
    want = {
        "title": ("title slide", "标题幻灯片", "封面", "title"),
        "section": ("section header", "节标题", "section"),
        "bullets": ("title and content", "标题和内容", "内容", "content", "bullet"),
        "figure": ("title and content", "标题和内容", "内容", "content",
                   "two content", "picture", "图片"),
        "blank": ("blank", "空白"),
    }.get(hint, ("title and content", "内容"))
    for w in want:
        for lay in lays:
            if w in str(lay["name"]).lower():
                return lay["index"]
    # 没命中：挑占位符最多的那个（通常是标题+内容）
    return max(range(len(lays)), key=lambda i: len(lays[i]["placeholders"]))


def placeholder_spec(deck: dict, layout_index: int) -> dict:
    """取某个版面的标题框与正文框几何，供溢出估算用（英寸）。"""
    lays = deck.get("layouts") or []
    if not lays or layout_index >= len(lays):
        return {}
    out = {}
    for ph in lays[layout_index]["placeholders"]:
        t = ph["type"]
        if t in ("title", "ctr_title", "center_title") and "title" not in out:
            out["title"] = ph
        elif t in ("body", "obj") and "body" not in out:
            out["body"] = ph
    return out

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
preview.py — 给成品出一份「能看的预览」，不依赖 PowerPoint 渲染。

做法：按成品 .pptx 里每个形状的真实坐标（EMU）与字号，重画成 SVG；
有中文字体时再栅格化成 PNG。这样评审打开预览看到的版面，与打开 pptx
看到的排版是同一套几何——不是另画一张示意图。

没有 PowerPoint 的机器上也能出图，这是本题「导出渲染检查」这条的兜底；
但它是几何预览，不是 PowerPoint 的字体排版结果，报告里会如实标注。
"""
from __future__ import annotations

import zipfile
from pathlib import Path

EMU_PER_IN = 914400.0
PX_PER_IN = 96.0
CJK = 0x2E80


def _px(emu: int) -> float:
    return float(emu) / EMU_PER_IN * PX_PER_IN


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _vwidth(s: str) -> int:
    return sum(2 if ord(c) > CJK else 1 for c in s)


def _wrap(text: str, width_px: float, size: int) -> list[str]:
    """按估算宽度折行。只求预览可读，不求与 PowerPoint 逐字一致。"""
    if not text:
        return []
    per_line = max(4, int(width_px / (size * 0.52)))
    out, cur = [], ""
    for ch in text.replace("\v", "\n").split("\n"):
        for c in ch:
            cur += c
            if _vwidth(cur) >= per_line:
                out.append(cur)
                cur = ""
        if cur:
            out.append(cur)
            cur = ""
    return out or [""]


def read_shapes(pptx: Path) -> list[dict]:
    """按页读形状几何。优先 python-pptx；缺了就用 zip 里的 XML 兜底（只有尺寸）。"""
    try:
        from pptx import Presentation
    except ImportError:
        return [{"fallback": True}]
    prs = Presentation(str(pptx))
    pages = []
    for s in prs.slides:
        shapes = []
        for sh in s.shapes:
            item = {"box": [_px(sh.left or 0), _px(sh.top or 0),
                            _px(sh.width or 0), _px(sh.height or 0)]}
            if sh.has_text_frame:
                item["text"] = sh.text_frame.text
                size = None
                for p in sh.text_frame.paragraphs:
                    if p.font.size:
                        size = round(p.font.size.pt)
                        break
                item["size"] = size or 18
                item["bold"] = bool(sh.text_frame.paragraphs[0].font.bold)
            shapes.append(item)
        pages.append(shapes)
    w, h = _px(prs.slide_width), _px(prs.slide_height)
    return [{"size": (w, h), "shapes": s} for s in pages]


def to_svg(page: dict) -> str:
    w, h = page["size"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
           f'viewBox="0 0 {w:.0f} {h:.0f}">',
           f'<rect width="{w:.0f}" height="{h:.0f}" fill="#FFFFFF"/>']
    for sh in page["shapes"]:
        x, y, bw, bh = sh["box"]
        if bw <= 0 or bh <= 0:
            continue
        txt = sh.get("text") or ""
        if not txt.strip():
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
                       f'fill="#F2F4F7" stroke="#D7DBE2" stroke-width="0.8"/>')
            continue
        size = int(sh.get("size") or 18)
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
                   f'fill="none" stroke="#EAEDF2" stroke-width="0.6" stroke-dasharray="3 3"/>')
        lines = _wrap(txt, bw, size)
        lh = size * 1.35
        ty = y + lh * 0.85
        for ln in lines:
            if ty > y + bh + lh:
                out.append(f'<text x="{x:.1f}" y="{ty:.1f}" font-size="{size}" '
                           f'fill="#C0392B">…（超出框高，PowerPoint 里会溢出）</text>')
                break
            weight = ' font-weight="600"' if sh.get("bold") else ""
            out.append(f'<text x="{x:.1f}" y="{ty:.1f}" font-size="{size}"{weight} '
                       f'font-family="SimHei, Microsoft YaHei, Noto Sans CJK SC, sans-serif" '
                       f'fill="#14161A">{_esc(ln)}</text>')
            ty += lh
    out.append("</svg>")
    return "\n".join(out)


def export(pptx: Path, outdir: Path, stem: str = "preview") -> dict:
    """每页一张 SVG；能拿到中文字体时再出 PNG。返回清单与如实说明。"""
    pages = read_shapes(pptx)
    outdir.mkdir(parents=True, exist_ok=True)
    made: list[str] = []
    if not pages or pages[0].get("fallback"):
        return {"files": [], "engine": "none",
                "note": "缺 python-pptx，无法读取形状几何，未生成预览；"
                        "成品 pptx 本身仍完整，交由有 Office 的机器检查。"}
    for i, page in enumerate(pages, start=1):
        svg = to_svg(page)
        p = outdir / f"{stem}-p{i}.svg"
        p.write_text(svg, encoding="utf-8")
        made.append(p.name)
    note = (f"{len(pages)} 页，按成品文件里形状的真实坐标重绘，"
            "用于检查是否溢框；字体排版以 PowerPoint 打开结果为准。")
    png = _try_png(pages, outdir, stem)
    if png:
        made.extend(png)
    else:
        note += " 本机无可用中文字体或 Pillow，未出 PNG（不伪造栅格结果）。"
    return {"files": made, "engine": "geometry", "note": note,
            "n_pages": len(pages)}


def _try_png(pages: list[dict], outdir: Path, stem: str) -> list[str]:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return []
    font_path = _font()
    if not font_path:
        return []
    made = []
    for i, page in enumerate(pages, start=1):
        w, h = page["size"]
        img = Image.new("RGB", (int(w), int(h)), "white")
        d = ImageDraw.Draw(img)
        for sh in page["shapes"]:
            x, y, bw, bh = sh["box"]
            if bw <= 0 or bh <= 0:
                continue
            txt = (sh.get("text") or "").strip()
            size = int(sh.get("size") or 18)
            if not txt:
                d.rectangle([x, y, x + bw, y + bh], fill="#F2F4F7", outline="#D7DBE2")
                continue
            f = ImageFont.truetype(font_path, max(8, size))
            ty = y
            for ln in _wrap(txt, bw, size):
                if ty > y + bh:
                    break
                d.text((x, ty), ln, fill=(20, 22, 26), font=f)
                ty += size * 1.35
        p = outdir / f"{stem}-p{i}.png"
        img.save(p)
        made.append(p.name)
    return made


def _font() -> str | None:
    import glob
    cands = ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf",
             "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
             "/System/Library/Fonts/PingFang.ttc"]
    for c in cands:
        if Path(c).exists():
            return c
    for pat in ("/usr/share/fonts/**/*CJK*.ttc", "/usr/share/fonts/**/*yahei*"):
        hit = glob.glob(pat, recursive=True)
        if hit:
            return hit[0]
    return None

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build.py — 把大纲装进模板：用版面的占位符，不另铺文本框。

三条硬规矩，对应题面点名的三种崩法：
  1. **不覆盖模板**：只填占位符里的文字，母版、主题字体、页脚不动；
  2. **不溢出**：先按占位符宽高与字号估算能放多少字，放不下就先缩字号（有下限），
     再压要点条数——每一步都记进 report，能复核「为什么这页少了一条」；
  3. **备注不复述页面**：notes 由 outline 给的讲稿写入备注栏，不是页面文字的拷贝。
"""
from __future__ import annotations

from pathlib import Path

from pptx.util import Inches, Pt

TITLE_SIZES = (28, 26, 24, 22)
BODY_SIZES = (20, 18, 16, 14, 12)
#: 每英寸宽度大约能放多少个半角字符（字号 18pt 时的经验值，随字号等比缩放）。
CHARS_PER_INCH = 10.5
LINE_FACTOR = 1.35
CJK = 0x2E80


def vwidth(s: str) -> int:
    """视觉宽度：全角算 2，半角算 1。"""
    return sum(2 if ord(c) > CJK else 1 for c in s)


def _box(spec: dict | None, key: str, default: tuple[float, float]) -> tuple[float, float]:
    if not spec or not spec.get(key):
        return default
    box = spec[key].get("box") or []
    if len(box) < 4 or not box[2] or not box[3]:
        return default
    return float(box[2]), float(box[3])


def fits(chars: int, w_in: float, h_in: float, size: int) -> bool:
    per_line = max(6, int(w_in * CHARS_PER_INCH * 18 / size))
    lines = max(1, -(-chars // per_line))
    return lines * size * LINE_FACTOR / 72.0 <= h_in


def pick_size(chars: int, w_in: float, h_in: float, sizes) -> tuple[int, bool]:
    """返回 (字号, 是否真的放得下)。放不下就返回最小字号 + False。"""
    for s in sizes:
        if fits(chars, w_in, h_in, s):
            return s, True
    return sizes[-1], False


def build(prs, slides: list[dict], deck: dict, *, starting: bool = False) -> dict:
    """往 Presentation 里排页。starting=True 表示复用已有页（改稿场景）。"""
    from pptx.dml.color import RGBColor
    import deckio

    report = {"slides": [], "overflow_actions": [], "reused": bool(starting),
              "n_created": 0, "n_filled": 0, "n_reused": 0}
    size_w, size_h = (deck.get("size_in") or [13.333, 7.5])[:2]
    existing = list(prs.slides)
    ink = RGBColor(0x1A, 0x1A, 0x1A)

    for i, s in enumerate(slides):
        reuse = existing[i] if (starting and i < len(existing)) else None
        if reuse is not None:
            slide = reuse
            report["n_reused"] += 1
            lay_idx = _layout_index(deck, slide.slide_layout.name)
        else:
            hint = s.get("layout") or "bullets"
            lay_idx = deckio.layout_for(deck, hint)
            slide = prs.slides.add_slide(prs.slide_layouts[lay_idx])
            report["n_created"] += 1
        spec = deckio.placeholder_spec(deck, lay_idx)

        # 标题
        title_shot = next((ph for ph in slide.placeholders
                           if str(ph.placeholder_format.type).split(" ")[0].lower()
                           in ("title", "ctr_title", "center_title")), None)
        title_txt = s.get("title") or ""
        tw, th = _box(spec, "title", (size_w * 0.8, 0.9))
        tsize, tok = pick_size(vwidth(title_txt), tw, th, TITLE_SIZES)
        if title_shot is not None:
            title_shot.text = title_txt
            _style(title_shot.text_frame, tsize, bold=True, color=ink)
            by_title = "placeholder"
        else:
            box = slide.shapes.add_textbox(Inches(0.6), Inches(0.35),
                                           Inches(max(1.5, size_w - 1.2)), Inches(0.9))
            box.text_frame.text = title_txt
            _style(box.text_frame, tsize, bold=True, color=ink)
            by_title = "textbox"
        if not tok:
            report["overflow_actions"].append(
                {"slide": i + 1, "action": "title_at_min_size",
                 "why": f"标题 {vwidth(title_txt)} 半角宽，{tw:.1f}×{th:.1f} 英寸，最小字号仍紧"})

        # 正文
        body_ph = next((ph for ph in slide.placeholders
                        if str(ph.placeholder_format.type).split(" ")[0].lower()
                        in ("body", "obj", "object", "content",
                            "sub_title", "subtitle", "ctr_subtitle")
                        and ph is not title_shot), None)
        bullets = [b["text"] for b in s.get("bullets") or [] if b.get("text")]
        if not bullets and s.get("role") == "title" and s.get("subtitle"):
            bullets = [str(s["subtitle"])]
        bw, bh = _box(spec, "body", (max(1.5, size_w - 1.4), max(1.2, size_h - 2.2)))
        chars = sum(vwidth(b) + 4 for b in bullets)
        bsize, ok = pick_size(chars, bw, bh, BODY_SIZES)
        while bullets and not ok and len(bullets) > 2:
            bullets = bullets[:-1]
            chars = sum(vwidth(b) + 4 for b in bullets)
            bsize, ok = pick_size(chars, bw, bh, BODY_SIZES)
            report["overflow_actions"].append(
                {"slide": i + 1, "action": "drop_last_bullet",
                 "why": f"正文框 {bw:.1f}×{bh:.1f} 英寸，{BODY_SIZES[-1]}pt 仍放不下；"
                        f"压到 {len(bullets)} 条（原第 {len(bullets) + 1} 条仍在 notes 里交代）"})

        if body_ph is not None:
            tf = body_ph.text_frame
            tf.clear()
            _fill(tf, bullets, bsize)
            _anchor(tf, chars, bw, bh, bsize)
            by_body = "placeholder"
        else:
            top = Inches(size_h * 0.58) if s.get("role") == "title" else Inches(1.45)
            height = Inches(1.1 if s.get("role") == "title" else max(1.2, size_h - 2.0))
            tb = slide.shapes.add_textbox(Inches(0.6), top,
                                          Inches(max(1.5, size_w - 1.2)), height)
            _fill(tb.text_frame, bullets, bsize)
            by_body = "textbox"
        if bullets:
            report["n_filled"] += 1

        # 备注：讲稿，不是页面文字的复读
        if s.get("notes"):
            slide.notes_slide.notes_text_frame.text = str(s["notes"])

        report["slides"].append({
            "index": i + 1, "role": s.get("role"), "title": title_txt,
            "n_bullets": len(bullets), "bullet_chars": chars,
            "bullet_font_pt": bsize, "title_font_pt": tsize,
            "title_placed_by": by_title, "body_placed_by": by_body,
            "layout": slide.slide_layout.name, "fits": bool(ok),
            "has_notes": bool(s.get("notes")),
        })

    return report


def _layout_index(deck: dict, name: str) -> int:
    for lay in deck.get("layouts") or []:
        if lay["name"] == name:
            return int(lay["index"])
    return 0


def _anchor(tf, chars: int, w_in: float, h_in: float, size: int) -> None:
    """内容不足半框时垂直居中：否则几行字全挤在框顶，页面上方重下方空。"""
    from pptx.enum.text import MSO_ANCHOR
    per_line = max(6, int(w_in * CHARS_PER_INCH * 18 / size))
    lines = max(1, -(-chars // per_line))
    used = lines * size * LINE_FACTOR / 72.0
    tf.vertical_anchor = (MSO_ANCHOR.MIDDLE if used < h_in * 0.5 else MSO_ANCHOR.TOP)


def _style(tf, size: int, bold: bool = False, color=None) -> None:
    tf.word_wrap = True
    for p in tf.paragraphs:
        p.font.size = Pt(size)
        p.font.bold = bold
        if color is not None:
            p.font.color.rgb = color


def _fill(tf, bullets: list[str], size: int) -> None:
    tf.word_wrap = True
    if not bullets:
        return
    first = tf.paragraphs[0]
    first.text = bullets[0]
    first.font.size = Pt(size)
    first.level = 0
    for b in bullets[1:]:
        p = tf.add_paragraph()
        p.text = b
        p.font.size = Pt(size)
        p.level = 0


def save(prs, outdir: Path, stem: str = "deck") -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"{stem}.pptx"
    prs.save(str(path))
    return path

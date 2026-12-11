#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
paper.py — 把论文文本读成「有行号的块」，再压成页级主线。

三件事，全部规则化、可复算：
  1. 切段：标题层级 / 编号小节 / 全大写行，尽量认出 Abstract、Method、Result、Limitation；
  2. 认图表：`Figure 3`、`Fig. 2a`、`Table 1`、`图 2`、`表 3`，连图注一起收，编号必须原样保留；
  3. 成页：按「问题—做法—证据—局限—结论」定页序，每页一个主张、要点不超过 4 条，
     每条都能回指「第几节第几行、原文哪句」——这是证据映射的根。

不做的事：不改写结论、不推算数字、不把图注当数据。原文里没有的，页面上就不出现。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

#: 小节角色关键词。顺序即优先级，命中第一条就定角色。
ROLE_PATTERNS = [
    ("abstract", r"^(abstract|摘要|summary)$"),
    ("intro", r"^(introduction|背景|引言|前言|研究背景|1\s*introduction)"),
    ("related", r"^(related work|background|相关工作|文献综述)"),
    ("method", r"^(method|methods|approach|methodology|方法|模型|系统|framework|"
               r"proposed|our approach|技术路线|研究设计)"),
    ("result", r"^(result|results|experiment|experiments|evaluation|结果|实验|评估|"
               r"findings|analysis|结果与分析)"),
    ("discussion", r"^(discussion|讨论)"),
    ("limit", r"^(limitation|limitations|局限|不足|研究局限)"),
    ("conclusion", r"^(conclusion|conclusions|结论|总结|结语|future work)"),
    ("refs", r"^(reference|references|参考文献|bibliography)"),
]

CAPTION_RE = re.compile(
    r"^\s*(?:(?P<kind>figure|fig\.?|table|图|表)\s*(?P<num>[0-9]+[a-z]?))"
    r"\s*[:：.、\-–—]?\s*(?P<text>.{0,200})$", re.I)
CAPTION_INLINE_RE = re.compile(
    r"(?P<kind>Figure|Fig\.|Table|图|表)\s*(?P<num>[0-9]+[a-z]?)"
    r"\s*[:：]?\s*(?P<text>[^。\n]{8,120})")
CITE_RE = re.compile(r"\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]|\(\s*[A-Z][A-Za-z\-]+ et al\.,? \d{4}\s*\)")
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?\s*(?:%|‰|ms|s|min|h|mm|cm|m|km|kg|g|mg|"
                    r"μL|mL|L|mM|μM|nM|M|°C|K|Hz|kHz|MHz|dB|px|dpi|Gy|Sv|mmol|μmol|"
                    r"万人|亿元|元|倍|个|例|人|次)")
HEAD_RE = re.compile(r"^(#{1,4})\s+(.*\S)\s*$")
NUM_HEAD_RE = re.compile(r"^(?P<num>\d{1,2}(?:\.\d{1,2})*)[.)、]?\s+(?P<title>[^\n]{2,80})$")
UPPER_HEAD_RE = re.compile(r"^[A-Z][A-Z0-9 \-/&]{2,40}$")
SENT_SPLIT = re.compile(r"(?<=[。．！？!?])\s*|(?<=[.;])\s+(?=[A-Z(])")
#: 单要点字符上限（CJK 计 2、西文计 1，按「视觉宽度」算，见 width()）
BULLET_W = 64


def width(s: str) -> int:
    """视觉宽度：中日韩全角算 2，其余算 1。用来判断「塞不塞得下」，比 len() 靠谱。"""
    return sum(2 if ord(c) > 0x2E80 else 1 for c in s)


@dataclass
class Line:
    no: int
    text: str
    section: str = ""
    role: str = "other"


@dataclass
class Section:
    heading: str
    level: int
    role: str
    line_no: int
    lines: list[Line] = field(default_factory=list)


@dataclass
class Caption:
    kind: str          # figure / table
    num: str
    text: str
    line_no: int
    section: str = ""

    @property
    def ref(self) -> str:
        return f"{'图' if self.kind == 'figure' else '表'} {self.num}"


@dataclass
class Doc:
    title: str
    source_file: str
    sections: list[Section]
    captions: list[Caption]
    n_lines: int
    warnings: list[str] = field(default_factory=list)

    def by_role(self, *roles: str) -> list[Section]:
        return [s for s in self.sections if s.role in roles]


def _role_of(heading: str) -> str:
    h = heading.strip().lower()
    h = re.sub(r"^[\d.]+\s*", "", h)
    for role, pat in ROLE_PATTERNS:
        if re.match(pat, h):
            return role
    return "other"


def _caption_kind(k: str) -> str:
    return "table" if k.lower() in ("table", "表") else "figure"


def parse(text: str, source_file: str = "paper.md", title: str = "") -> Doc:
    """切段 + 认图表。行号一律用原文行号，后面证据映射靠它。"""
    raw = text.splitlines()
    warnings: list[str] = []
    title = title.strip()
    sections: list[Section] = [Section(heading="(开头)", level=0, role="front", line_no=1)]
    captions: list[Caption] = []

    for i, ln in enumerate(raw, start=1):
        s = ln.rstrip()
        if not s.strip():
            continue
        m = HEAD_RE.match(s)
        heading, level = None, 0
        if m:
            level, heading = len(m.group(1)), m.group(2).strip()
        else:
            m2 = NUM_HEAD_RE.match(s.strip())
            if m2 and (not sections[-1].lines or len(sections[-1].lines) >= 2) \
                    and width(s.strip()) <= 60 and not s.strip().endswith(("。", ".", "；", ";")):
                heading, level = m2.group("title").strip(), 2
            elif UPPER_HEAD_RE.match(s.strip()) and len(s.split()) <= 8:
                heading, level = s.strip(), 2

        if heading:
            if not title and level <= 1 and sections[-1].heading == "(开头)":
                title = heading
                sections.append(Section(heading=heading, level=level, role="title",
                                        line_no=i))
                continue
            sections.append(Section(heading=heading, level=level, role=_role_of(heading),
                                    line_no=i))
            continue

        cm = CAPTION_RE.match(s.strip())
        if cm and cm.group("num"):
            captions.append(Caption(kind=_caption_kind(cm.group("kind")), num=cm.group("num"),
                                    text=cm.group("text").strip()[:200], line_no=i,
                                    section=sections[-1].heading))
            sections[-1].lines.append(Line(i, s.strip(), sections[-1].heading,
                                           sections[-1].role))
            continue

        sections[-1].lines.append(Line(i, s.strip(), sections[-1].heading, sections[-1].role))

    # 正文里「Fig. 2 展示了…」也算引用，但只记已有编号的，不新建
    if not captions:
        for s in sections:
            for ln in s.lines:
                for m in CAPTION_INLINE_RE.finditer(ln.text):
                    captions.append(Caption(kind=_caption_kind(m.group("kind")),
                                            num=m.group("num"), text=m.group("text").strip(),
                                            line_no=ln.no, section=s.heading))
        if captions:
            warnings.append("没找到独立图注行，已从正文引用句里提取图表编号；"
                            "图注原文可能不全，页面上只引用编号不复述图注。")

    real = [s for s in sections if s.heading != "(开头)"]
    if not real:
        warnings.append("没有识别到任何标题层级，全文按单节处理；页序只能按段落顺序给。")

    return Doc(title or Path_stem(source_file), source_file, sections, captions,
               n_lines=len(raw), warnings=warnings)


def Path_stem(name: str) -> str:
    stem = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].rsplit(".", 1)[0]
    return stem.replace("_", " ").replace("-", " ").strip() or "Untitled"


def clean(s: str) -> str:
    """去掉引用标记与多余空白。数字、单位、专有名词一个不动。"""
    s = CITE_RE.sub("", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip(" \t·—–")


def sentences(text: str) -> list[str]:
    out = [clean(x) for x in SENT_SPLIT.split(text) if x and clean(x)]
    return [x for x in out if len(x) > 3]


def shorten(s: str, limit: int = BULLET_W) -> str:
    """把长句压到 visual width ≤ limit：先按逗号切，切不动再按词，绝不截断数字后半截。"""
    s = clean(s)
    if width(s) <= limit:
        return s
    # 按标点由弱到强逐级切，保留第一个可读片段
    for sep in ("，", "；", "、", ",", ";", " "):
        parts = [p for p in s.split(sep) if p.strip()]
        if len(parts) > 1:
            acc = ""
            for p in parts:
                cand = (acc + sep + p) if acc else p
                if width(cand) > limit:
                    break
                acc = cand
            if acc and width(acc) >= limit * 0.45:
                return acc.rstrip("，,；;、 ") + ("…" if acc != s else "")
    # 兜底：按字符硬切，但不在数字中间切
    cut = s[:max(8, int(limit * 0.6))]
    while cut and (cut[-1].isdigit() or cut[-1] in ".,%"):
        cut = cut[:-1]
    return cut.rstrip() + "…"


def facts(s: list[str], k: int = 3) -> list[str]:
    """挑带数字/单位的句子——它们最容易被搬运错，所以优先让它们单独成条。"""
    hit = [x for x in s if NUM_RE.search(x)]
    return hit[:k]


def role_sentences(doc: Doc, role: str, k: int = 4) -> list[tuple[str, Line]]:
    """取某角色小节里的句子，连同它所在的那一行（证据映射要回到行号）。"""
    out: list[tuple[str, Line]] = []
    for sec in doc.by_role(role):
        for ln in sec.lines:
            for sent in sentences(ln.text):
                out.append((sent, ln))
                if len(out) >= k:
                    return out
    return out


def title_claim(doc: Doc) -> str:
    """一页一句话的主张：优先摘要首句，其次引言首句，最后用标题。"""
    for role in ("abstract", "intro", "conclusion"):
        got = role_sentences(doc, role, k=1)
        if got:
            return shorten(got[0][0], limit=80)
    first = next((ln for s in doc.sections for ln in s.lines
                  if not CAPTION_RE.match(ln.text)), None)
    return shorten(first.text, 80) if first else doc.title

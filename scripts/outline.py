#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
outline.py — 论文 → 页级大纲。每页一条主张、要点可回指原文行号。

页序固定为「问题 → 做法 → 证据 → 局限 → 结论」，这是论文自身的主线，
不是段落顺序的搬运：摘要里说的问题放第 2 页，方法节的做法放第 3 页，
每个图表各占一页（最多 4 页），最后收在局限与结论。

页数受案子给定上限约束；超了就砍证据页（图表多时可合并为「多图对比」一页），
而不是删结论——主线必须完整。
"""
from __future__ import annotations

import paper as P

L = 2  # 中文按两个西文字符计宽，见 paper.width


def _src(sent: str, ln: P.Line, ref: str = "", quote: str = "") -> dict:
    return {"file": "", "line": ln.no, "section": ln.section,
            "quote": quote or sent, "ref": ref}


def _bullet(sent: str, ln: P.Line, limit: int = P.BULLET_W) -> dict:
    return {"text": P.shorten(sent, limit), "source": _src(sent, ln)}


def _notes(role: str, claim: str, refs: list[str], backup: str) -> str:
    """讲稿：不复述页面文字，只交代「讲什么—强调什么—被问什么」。"""
    ptr = ("、".join(refs) if refs else backup)
    table = {
        "title": f"开场先给结论，不要念标题：{claim}。留一句交代汇报范围和时长。",
        "roadmap": "两句话说完路线，让听众知道后面每一页都在回答同一个问题，不要展开。",
        "problem": f"把问题讲到听众能复述：{claim}。若被追问「为什么重要」，"
                   f"回到 {ptr}；不要在这一页给解法。",
        "method": f"只讲做法的主干与关键选择，细节留给提问：{claim}。"
                  f"强调取舍理由，出处见 {ptr}。",
        "evidence": f"先读结论再指图，不要让听众自己找：{claim}。"
                    f"数字与单位按 {ptr} 原样念，不要说「大概」「左右」。",
        "limits": f"主动交代边界，比被问出来可信：{claim}。"
                  f"说明哪些结论受此限制、哪些不受，依据 {ptr}。",
        "conclusion": f"收在一条可带走的话上：{claim}。"
                      f"留 30 秒给提问，备份材料在 {ptr}。",
        "compare": f"对比页只讲差异与原因：{claim}。逐项对齐口径，避免跨条件比较，依据 {ptr}。",
    }
    return table.get(role, f"{claim}。依据 {ptr}。")


def build(doc: P.Doc, case: dict) -> tuple[list[dict], list[str]]:
    """返回 (slides, warnings)。slides 是纯 dict，可直接进 result.json。"""
    warn: list[str] = list(doc.warnings)
    cap = int((case.get("slides") or case.get("max_slides") or (case.get("deck") or {})
               .get("slides") or 10))
    cap = max(6, min(cap, 24))
    slides: list[dict] = []

    # 1 封面
    claim = P.title_claim(doc)
    slides.append({
        "role": "title", "layout": "title", "title": doc.title,
        "subtitle": P.shorten(claim, 90),
        "bullets": [], "figures": [],
        "notes": _notes("title", claim, [], f"{doc.source_file} 摘要"),
    })

    # 2 问题
    prob = P.role_sentences(doc, "abstract", 2) + P.role_sentences(doc, "intro", 4)
    if not prob:
        prob = P.role_sentences(doc, "method", 2)
        warn.append("没找到摘要/引言，问题页改用方法节前两句；主线可能不完整。")
    bullets = [_bullet(s, ln) for s, ln in prob[:3]]
    # 封面副标题已经用过这句话，问题页不要复读
    bullets = [b for b in bullets if b["text"] != P.shorten(claim, 64)] or bullets
    slides.append({
        "role": "problem", "layout": "bullets",
        "title": "研究问题", "claim": claim, "bullets": bullets, "figures": [],
        "notes": _notes("problem", claim, [f"{b['source']['section']}（第 {b['source']['line']} 行）"
                                           for b in bullets[:1]], "摘要"),
    })

    # 3 做法
    meth = P.role_sentences(doc, "method", 5)
    if meth:
        mb = [_bullet(s, ln, limit=P.BULLET_W + 6) for s, ln in meth[:4]]
        slides.append({
            "role": "method", "layout": "bullets", "title": "方法与做法",
            "claim": "这一页回答「怎么做的」", "bullets": mb, "figures": [],
            "notes": _notes("method", "先讲整体流程，再点出关键设计选择",
                            [f"{mb[0]['source']['section']}（第 {mb[0]['source']['line']} 行）"],
                            "方法节"),
        })
    else:
        warn.append("没有可识别的方法节，已跳过「方法与做法」页；页序仍保留问题→证据→结论。")

    # 3.5 路线页：页数有余量时才加，别为了「好看」挤掉证据
    if cap >= 8 and meth:
        refs = "、".join(c.ref for c in doc.captions[:3]) or "结果节数据"
        slides.insert(2, {
            "role": "roadmap", "layout": "bullets", "title": "汇报路线",
            "claim": "一个问题、一套做法、几组证据，最后交代边界",
            "bullets": [
                {"text": "问题：先给结论，再说明为什么难",
                 "source": {"file": "", "line": prob[0][1].no if prob else 1,
                            "section": "摘要/引言", "quote": "（路线页，指向问题页）", "ref": ""}},
                {"text": f"做法：{P.shorten(meth[0][0], 44)}",
                 "source": {"file": "", "line": meth[0][1].no, "section": meth[0][1].section,
                            "quote": meth[0][0], "ref": ""}},
                {"text": f"证据：{refs}",
                 "source": {"file": "", "line": doc.captions[0].line_no if doc.captions else 1,
                            "section": "结果", "quote": "（图表编号清单）", "ref": refs}},
                {"text": "边界：主动交代局限，再收结论",
                 "source": {"file": "", "line": 1, "section": "局限/结论",
                            "quote": "（路线页，指向末两页）", "ref": ""}},
            ],
            "figures": [],
            "notes": "两句话说完路线，让听众知道后面每一页都在回答同一个问题，不要展开。",
        })

    # 4.. 证据页：每个图表一页，上限受页数预算约束
    left = cap - len(slides) - 2                     # 留 2 页给局限、结论
    caps = list(doc.captions)
    evidence: list[dict] = []
    for c in caps[:max(0, min(4, left))]:
        sup = [x for x in P.sentences(_section_text(doc, c.section)) if P.NUM_RE.search(x)][:2]
        # 第一段固定是图注本身：页上先给「这张图在讲什么」，再给数字，避免读者自己猜
        bullets = [{"text": f"{'图注' if c.kind == 'figure' else '表注'}：{P.shorten(c.text, 60)}",
                    "source": {"file": "", "line": c.line_no, "section": c.section,
                               "quote": c.text, "ref": c.ref}}]
        for s in sup:
            ln = next((l for sec in doc.sections for l in sec.lines if s[:12] in l.text), None)
            bullets.append({"text": P.shorten(s, 70),
                            "source": {"file": "", "line": ln.no if ln else c.line_no,
                                       "section": ln.section if ln else c.section,
                                       "quote": s, "ref": c.ref}})
        evidence.append({
            "role": "evidence", "layout": "figure" if c.kind == "figure" else "bullets",
            "title": f"{c.ref}｜{P.shorten(c.text, 34) or '图注'}", "claim": P.shorten(c.text, 70),
            "bullets": bullets,
            "figures": [{"ref": c.ref, "kind": c.kind, "caption": c.text,
                         "line": c.line_no, "section": c.section}],
            "notes": _notes("evidence", f"这一页的证据是 {c.ref}", [c.ref], f"第 {c.line_no} 行图注"),
        })

    if not caps:
        # 没有图表：用结果节里带数字的句子各占一页，保住「证据」这一环
        res = P.role_sentences(doc, "result", 4)
        for s, ln in res[:max(1, min(3, left))]:
            evidence.append({
                "role": "evidence", "layout": "bullets", "title": "关键结果",
                "claim": P.shorten(s, 70), "bullets": [_bullet(s, ln, 70)], "figures": [],
                "notes": _notes("evidence", P.shorten(s, 70),
                                [f"第 {ln.no} 行"], "结果节"),
            })
        if not evidence:
            warn.append("既没有图表也没有带数字的结果句，证据页只能留空并标注缺失。")

    slides.extend(evidence)

    # 局限
    lim = P.role_sentences(doc, "limit", 3) or P.role_sentences(doc, "discussion", 2)
    if lim:
        lb = [_bullet(s, ln) for s, ln in lim[:3]]
        slides.append({
            "role": "limits", "layout": "bullets", "title": "局限与边界",
            "claim": "这一页主动交代边界", "bullets": lb, "figures": [],
            "notes": _notes("limits", "先自陈局限，再说明哪些结论不受影响",
                            [f"第 {lb[0]['source']['line']} 行"], "讨论节"),
        })
    else:
        warn.append("论文没有可识别的局限/讨论段落：局限页未生成，避免替作者编造局限。")

    # 结论
    conc = P.role_sentences(doc, "conclusion", 3) or prob[:1]
    cb = [_bullet(s, ln, 70) for s, ln in conc[:3]]
    slides.append({
        "role": "conclusion", "layout": "bullets", "title": "结论",
        "claim": P.shorten(conc[0][0], 80) if conc else claim,
        "bullets": cb or [_bullet(claim, P.Line(1, claim), 70)], "figures": [],
        "notes": _notes("conclusion", P.shorten(conc[0][0], 80) if conc else claim,
                        ["结论节"], "结论节"),
    })

    # 超过页数上限：合并证据页而不是删结论
    over = len(slides) - cap
    if over > 0:
        ev = [s for s in slides if s["role"] == "evidence"]
        if len(ev) > 1:
            keep = ev[:max(1, len(ev) - over)]
            merged = keep[-1]
            dropped = ev[len(keep):]
            merged["title"] = f"{merged['title']} 等 {len(keep)} 项证据"
            merged["figures"] = merged["figures"] + [f for d in dropped for f in d["figures"]]
            merged["bullets"] = merged["bullets"] + [b for d in dropped for b in d["bullets"]]
            slides = [s for s in slides if s not in dropped]
            warn.append(f"页数上限 {cap}：已把 {len(dropped)} 个证据页并入上一页，未删结论页。")
        while len(slides) > cap:
            victim = next((s for s in reversed(slides) if s["role"] == "evidence"), None)
            if not victim:
                break
            slides.remove(victim)

    for i, s in enumerate(slides, start=1):
        s["index"] = i
        s.setdefault("claim", "")
        s.setdefault("figures", [])
        s.setdefault("bullets", [])
    return slides, warn


def _section_text(doc: P.Doc, heading: str) -> str:
    for s in doc.sections:
        if s.heading == heading:
            return " ".join(ln.text for ln in s.lines)
    return ""

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
brief.py — 按听众、时长与页数预算组织学术汇报：汇报简报 + 问答准备。

三件事：
  1. 听众画像：先验知识、关注点、可能的质疑、术语政策；
  2. 时间与页数预算：开场/问题/方法/证据/局限/结论各分几分钟、几页，留多少提问；
  3. 问答准备：按机制、数据、对照、局限、创新、复现六类，从原文找可引用的回答要点，
     找不到就标 needs_author，不替作者编答案。

输出纯 dict，可直接进 result.json；不生成幻灯片、不改写原文。
"""
from __future__ import annotations

import re

import paper as P

SECTION_PLAN = [
    ("开场与目标", 0.08),
    ("问题与背景", 0.17),
    ("方法与路线", 0.20),
    ("证据与结果", 0.33),
    ("局限与边界", 0.12),
    ("结论与提问", 0.10),
]

QA_CATEGORIES = [
    {
        "key": "mechanism", "label": "机制与原因", "risk": "high",
        "roles": ("method", "discussion", "result"),
        "keywords": ["机制", "因为", "由于", "原因", "解释", "驱动", "导致", "可能",
                     "结果表明", "说明", "反映", "观察到", "意味着"],
        "question": "为什么会出现这个结果？背后的机制是什么？",
        "backup": "备用页：机制与解释",
    },
    {
        "key": "data", "label": "数据与统计", "risk": "high",
        "roles": ("result", "method"),
        "keywords": ["p<", "p=", "CI", "置信区间", "显著", "样本", "效应量", "相关", "回归",
                     "准确率", "耗时", "下降", "提高"],
        "question": "样本量、效应量和统计显著性够不够？",
        "backup": "备用页：样本与统计",
    },
    {
        "key": "compare", "label": "对照与基线", "risk": "medium",
        "roles": ("result", "related", "intro"),
        "keywords": ["相比", "对比", "基线", "baseline", "对照", "优于", "差异", "高于", "低于"],
        "question": "与已有方法或基线相比，差异在哪里？",
        "backup": "备用页：对照与基线",
    },
    {
        "key": "limit", "label": "局限与外推", "risk": "high",
        "roles": ("limit", "discussion"),
        "keywords": ["局限", "限制", "外推", "不能排除", "样本量", "单中心", "随访", "谨慎"],
        "question": "结论能外推到哪些人群或场景？主要局限是什么？",
        "backup": "备用页：局限与边界",
    },
    {
        "key": "novelty", "label": "创新与贡献", "risk": "medium",
        "roles": ("abstract", "intro", "conclusion", "related"),
        "keywords": ["首次", "创新", "贡献", "不同", "已有", "现有", "提出", "新的", "改进", "不同于"],
        "question": "与已有工作相比，这项工作的新意在哪里？",
        "backup": "备用页：与已有工作的区别",
    },
    {
        "key": "reproduce", "label": "复现与参数", "risk": "medium",
        "roles": ("method",),
        "keywords": ["参数", "设置", "配置", "数据", "代码", "模型", "训练", "超参", "流程",
                     "模块", "阈值", "耗时"],
        "question": "如果别人要复现，需要哪些参数、数据和环境？",
        "backup": "备用页：复现信息",
    },
]


def _text(value, default: str = "") -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def _int(value, default: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def audience_profile(raw: str) -> dict:
    text = raw.lower()
    if any(k in raw for k in ("导师", "组会", "同门", "课题组")):
        return {
            "profile": "课题组内行",
            "prior": "熟悉领域背景与常用方法，不需要从零讲起",
            "focus": ["方法与进度", "关键取舍", "局限与下一步"],
            "questions": ["为什么选这个方法？", "结果稳不稳？", "下一步怎么做？"],
            "jargon": "术语可直接用，首次出现给半句解释",
        }
    if any(k in raw for k in ("答辩", "评委", "评审", "专家")):
        return {
            "profile": "答辩评委",
            "prior": "熟悉领域但不熟悉你的具体工作，会追问创新与证据",
            "focus": ["创新点", "证据强度", "边界与不足"],
            "questions": ["与已有工作相比新在哪？", "结论能外推吗？", "样本与统计够不够？"],
            "jargon": "关键术语第一次出现要定义，方法细节留备份",
        }
    if any(k in raw for k in ("本科", "新生", "科普", "公众", "外行")):
        return {
            "profile": "低专业背景听众",
            "prior": "不熟悉领域术语，需要动机与直觉",
            "focus": ["问题为什么重要", "结果意味着什么"],
            "questions": ["这件事和我有什么关系？", "为什么不能直接这样做？"],
            "jargon": "术语第一次出现必须用一句大白话解释，方法细节压缩",
        }
    if any(k in raw for k in ("企业", "合作", "应用", "产业", "临床")):
        return {
            "profile": "应用/合作方",
            "prior": "关心价值与可行性，不关心理论细节",
            "focus": ["能解决什么问题", "成本与可行性", "交付物"],
            "questions": ["现在能用吗？", "需要什么条件？", "风险在哪？"],
            "jargon": "少用术语，多用输入—输出—价值",
        }
    if any(k in raw for k in ("跨学科", "交叉")):
        return {
            "profile": "跨学科听众",
            "prior": "有科研素养但不在本领域",
            "focus": ["问题定义", "方法直觉", "结果意义"],
            "questions": ["为什么这个问题重要？", "这个方法为什么合理？"],
            "jargon": "术语第一次出现解释，方法与结果用类比",
        }
    return {
        "profile": "混合学术听众",
        "prior": "部分熟悉领域，需要问题与方法的衔接",
        "focus": ["问题", "方法", "证据", "边界"],
        "questions": ["结论可靠吗？", "与已有工作相比如何？"],
        "jargon": "术语首次出现给半句解释",
    }


def allocate(total: int, ratios: list[float], minimum: int = 1) -> list[int]:
    total = max(0, total)
    n = len(ratios)
    if total < n * minimum:
        minimum = 0
    norm = sum(ratios) or 1.0
    raw = [total * r / norm for r in ratios]
    alloc = [max(minimum, int(raw[i])) for i in range(n)]
    diff = total - sum(alloc)
    # 按小数部分从大到小补 1，保证总和精确等于给定分钟数
    order = sorted(range(n), key=lambda i: raw[i] - int(raw[i]), reverse=True)
    i = 0
    while diff > 0 and order:
        alloc[order[i % n]] += 1
        diff -= 1
        i += 1
    while diff < 0:
        idx = max(range(n), key=lambda j: alloc[j])
        if alloc[idx] <= minimum:
            break
        alloc[idx] -= 1
        diff += 1
    return alloc


def slide_budget(cap: int) -> dict:
    cap = max(6, min(cap, 24))
    fixed = {"title": 1, "problem": 1, "method": 1, "limits": 1, "conclusion": 1}
    remaining = cap - sum(fixed.values())
    method_extra = 1 if cap >= 10 and remaining >= 2 else 0
    evidence = max(1, remaining - method_extra)
    budget = {
        "title": 1,
        "problem": 1,
        "method": 1 + method_extra,
        "evidence": evidence,
        "limits": 1,
        "conclusion": 1,
        "backup": max(1, cap // 5),
    }
    return {"cap": cap, "main": budget, "total_main": sum(v for k, v in budget.items() if k != "backup")}


def _find_answers(doc: P.Doc, roles: tuple, keywords: list[str], k: int = 2) -> list[dict]:
    hits: list[dict] = []
    for role in roles:
        for sent, line in P.role_sentences(doc, role, k=8):
            if any(kw.lower() in sent.lower() for kw in keywords):
                if any(h["line"] == line.no and h["quote"] == sent for h in hits):
                    continue
                hits.append({
                    "text": P.shorten(sent, 80),
                    "line": line.no,
                    "section": line.section,
                    "quote": sent,
                })
                if len(hits) >= k:
                    return hits
    return hits


def build_qa(doc: P.Doc) -> tuple[list[dict], list[str]]:
    warnings: list[str] = []
    items: list[dict] = []
    for i, cat in enumerate(QA_CATEGORIES, start=1):
        points = _find_answers(doc, cat["roles"], cat["keywords"])
        if not points and cat["key"] == "data":
            # 数据类兜底：结果节里带单位的数字句，比关键词更可靠
            for sent, line in P.role_sentences(doc, "result", k=10):
                if P.NUM_RE.search(sent):
                    points.append({
                        "text": P.shorten(sent, 80),
                        "line": line.no,
                        "section": line.section,
                        "quote": sent,
                    })
                    if len(points) >= 2:
                        break
        status = "ready" if points else "needs_author"
        if not points:
            warnings.append(f"问答准备缺「{cat['label']}」的原文依据；不替作者编答案。")
        items.append({
            "id": f"Q{i}",
            "category": cat["label"],
            "question": cat["question"],
            "answer_points": points,
            "backup": cat["backup"],
            "risk": cat["risk"],
            "status": status,
        })
    return items, warnings


def slide_hint(role: str, brief: dict) -> str:
    profile = brief["audience"]["profile"]
    goal = brief["goal"]
    minutes = brief["time"]["total_minutes"]
    table = {
        "title": f"开场一句话交代目标（{goal}）与时长（{minutes} 分钟）；听众是{profile}，先给结论再展开。",
        "roadmap": f"对{profile}只讲路线与取舍，不逐节报目录。",
        "problem": f"背景只讲到{profile}能理解问题为止；术语第一次出现给一句解释。",
        "method": f"对{profile}先讲输入—输出与关键选择，参数细节留备份页。",
        "evidence": "先读结论再指图；数字与单位按原文，不要说「大概」「左右」。",
        "limits": f"对{profile}主动交代边界；准备好外推、因果与样本量的回答。",
        "conclusion": "收在一条能带走的话上；留出提问时间，按 Q&A 准备回答。",
        "compare": "先对齐比较口径，再讲差异与原因；避免跨条件比较。",
    }
    return table.get(role, "")


def build(doc: P.Doc, case: dict) -> tuple[dict, list[dict], list[str]]:
    warnings: list[str] = []
    audience_raw = _text(case.get("audience") or case.get("listeners") or case.get("auditorium"))
    if not audience_raw:
        audience_raw = "混合学术听众（输入未指定）"
        warnings.append("输入没有给听众信息，按混合学术听众处理；请在 uncertainty 说明。")
    profile = audience_profile(audience_raw)

    minutes = _int(case.get("minutes") or case.get("duration") or case.get("talk_minutes"), 15)
    if minutes < 5:
        warnings.append(f"时长 {minutes} 分钟偏短，按最小 5 分钟排；建议压缩背景与方法细节。")
        minutes = 5
    if minutes > 60:
        warnings.append(f"时长 {minutes} 分钟偏长，按 60 分钟封顶；建议增加证据与问答。")
        minutes = 60
    ratios = [r for _, r in SECTION_PLAN]
    alloc = allocate(minutes, ratios)
    time_sections = []
    for (name, _), mins in zip(SECTION_PLAN, alloc):
        if mins <= 0:
            continue
        time_sections.append({"name": name, "minutes": mins,
                              "share": round(mins / minutes, 2)})
    qa_minutes = max(1, alloc[-1] // 2) if minutes >= 10 else 1

    cap = _int(case.get("slides") or case.get("max_slides")
               or (case.get("deck") or {}).get("slides"), 10)
    sb = slide_budget(cap)
    if sb["cap"] != cap:
        warnings.append(f"页数上限 {cap} 超出 6–24 的范围，已按 {sb['cap']} 处理。")

    goal = _text(case.get("goal") or case.get("report_goal") or case.get("objective"))
    if not goal:
        goal = "让听众认可研究问题、方法与证据边界"
        warnings.append("输入没给汇报目标，按「问题—方法—证据边界」通用目标处理。")

    brief = {
        "case_id": str(case.get("case_id") or case.get("id") or ""),
        "goal": goal,
        "audience": {
            "raw": audience_raw,
            **profile,
        },
        "time": {
            "total_minutes": minutes,
            "qa_minutes": qa_minutes,
            "sections": time_sections,
        },
        "slides": sb,
        "constraints": {
            "template": bool(case.get("template")),
            "starting_deck": bool(case.get("deck")),
            "slide_cap": cap,
        },
        "on_stage": [
            "一句话结论（封面/开场）",
            "问题与为什么难（1 页）",
            "方法主干与关键取舍（1–2 页）",
            "每条证据一页：结论 + 图表编号 + 数字",
            "具体局限与不影响的部分（1 页）",
            "一条可带走的结论（1 页）",
        ],
        "off_stage": [
            "方法参数、超参与环境细节",
            "补充图表与稳健性检查",
            "机制解释与替代解释",
            "样本、统计与效应量细节",
            "与已有工作的逐项对照",
            "复现所需的数据与代码说明",
        ],
    }
    qa, qa_warn = build_qa(doc)
    warnings.extend(qa_warn)
    return brief, qa, warnings

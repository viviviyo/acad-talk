#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_case.py — 论文 → 学术 PPT：平台评测入口

Runtime contract（题面逐字）：
  Skill 装到 /skills/weekly-skill，输入 /input/case.json 与 task.md，
  工作目录 /app/work，实际产物放 /app/output，其中 result.json 要带 case_id
  与 output_contract 的全部字段；可编辑 Office 产物要附真实渲染预览。

一条命令：
  python scripts/run_case.py                  # 自动探测输入与可写输出根
  python scripts/run_case.py --input <目录> --out <目录>

链路：读论文 → 切段定角色 → 页级大纲（带行号证据）→ 装进模板 → 出预览 → 自查
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build as B          # noqa: E402
import audit as A          # noqa: E402
import brief as BR         # noqa: E402
import deckio              # noqa: E402
import outline             # noqa: E402
import paper as P          # noqa: E402
import preview             # noqa: E402

OUTPUT_ROOTS = ("/app/output", "/app/outputs", "/workspace/outputs")
INPUT_ROOTS = ("/input", "/app/input", "/app/work", "/workspace/input",
               "/workspace", "/mnt/data", "/data", "/app", ".")
TEXT_SUFFIX = (".md", ".txt", ".markdown", ".tex")
SKIP_DIRS = {"out", "output", "outputs", ".work", ".git", "__pycache__", ".venv"}


def _writable(p: Path) -> bool:
    if not p.parent.is_dir():
        return False
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def pick_output(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    for cand in OUTPUT_ROOTS:
        if _writable(Path(cand)):
            return Path(cand)
    return Path("out")


def discover_input(explicit: str | None) -> tuple[Path, str]:
    if explicit:
        return Path(explicit), "显式指定"
    for cand in INPUT_ROOTS:
        root = Path(cand)
        if not root.is_dir():
            continue
        hit = sorted(root.glob("case.json")) + sorted(root.glob("*/case.json"))
        if hit:
            return hit[0].parent, f"{cand} 下找到 {hit[0].name}"
    for cand in INPUT_ROOTS:
        if Path(cand).is_dir():
            return Path(cand), "未找到 case.json，退回首个候选根"
    return Path("."), "退回当前目录"


def _read_case(indir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        p = indir / name
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                return {}
    return {}


def find_paper(indir: Path, case: dict) -> tuple[Path | None, str]:
    """找论文正文。先按案子点名的文件名，再按扩展名优先级，PDF 单独兜底。"""
    explicit = case.get("paper") or case.get("source") or (case.get("materials") or {}).get("paper")
    if isinstance(explicit, str):
        p = indir / explicit
        if p.exists():
            return p, "案子点名"
    for pat in ("*.md", "*.tex", "*.txt"):
        hits = [h for h in sorted(indir.rglob(pat))
                if not (set(x.lower() for x in h.parts) & SKIP_DIRS)
                and h.name.lower() not in ("readme.md", "skill.md", "submission.md")]
        if hits:
            return hits[0], "按扩展名取第一篇"
    pdfs = [h for h in sorted(indir.rglob("*.pdf"))
            if not (set(x.lower() for x in h.parts) & SKIP_DIRS)]
    if pdfs:
        return pdfs[0], "只有 PDF，尝试抽取文字"
    return None, "没有可读的正文文件"


def read_text(path: Path) -> tuple[str, str]:
    """返回 (文本, 读取方式)。PDF 必须抽取成功才算读到，不拿文件名顶替内容。"""
    if path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            try:
                from PyPDF2 import PdfReader      # 旧名
            except ImportError:
                return "", "缺 pypdf/PyPDF2，无法从 PDF 抽文字"
        try:
            r = PdfReader(str(path))
            pages = []
            for i, pg in enumerate(r.pages, start=1):
                pages.append(f"\n\n<!-- page {i} -->\n" + (pg.extract_text() or ""))
            txt = "".join(pages)
            return txt, f"pypdf 抽取 {len(r.pages)} 页" if txt.strip() else "PDF 无可抽文字（可能是扫描件）"
        except Exception as e:                     # 加密或损坏
            return "", f"PDF 读取失败：{type(e).__name__}: {e}"
    return path.read_text(encoding="utf-8", errors="ignore"), "纯文本直读"


def check(slides, report, doc, deck, cap, preview_info,
          template_loaded: bool | None = None) -> list[dict]:
    """交付前自查。每条带 code/level/msg/fix，和 figures 那份保持同一套读法。"""
    out: list[dict] = []

    def add(code, level, msg, fix):
        out.append({"code": code, "level": level, "msg": msg, "fix": fix})

    if len(slides) > cap:
        add("SLIDES_OVER_CAP", "F", f"出片 {len(slides)} 页，超过上限 {cap}",
            "把证据页合并或在 deck.slides 放宽；结论页不许删")
    if not doc.captions:
        add("NO_FIGURE_REF", "W", "论文里没识别到图表编号，证据页只能引用文字结论",
            "若论文确有图表，检查图注是否独立成行；预览页已标注缺失")
    for s in slides:
        if s.get("role") == "evidence" and not s.get("figures") and not s.get("bullets"):
            add("EVIDENCE_MISSING", "F", f"第 {s['index']} 页是证据页但既无图也无要点",
                "回论文补图注或结果句；不要用示意图充当数据")
        if not s.get("notes"):
            add("NOTES_EMPTY", "F", f"第 {s['index']} 页没有讲解备注", "补讲稿：讲什么、强调什么、被问什么")
        for b in s.get("bullets") or []:
            # 图表编号里的数字是引用，不是数据，先剥掉再比
            ref_pat = r"(?:图|表|Figure|Fig\.|Table)\s*\d+[a-z]?"
            nums_b = set(re.findall(r"\d+(?:\.\d+)?", re.sub(ref_pat, "", b["text"])))
            nums_s = set(re.findall(r"\d+(?:\.\d+)?",
                                    re.sub(ref_pat, "", b["source"].get("quote") or "")))
            drift = nums_b - nums_s
            if drift:
                add("NUMBER_DRIFT", "F",
                    f"第 {s['index']} 页「{b['text'][:24]}…」出现原文没有的数字 {sorted(drift)}",
                    "回原文核对；搬运时不得改写数值")
            if P.width(b["text"]) > 72:
                add("BULLET_TOO_LONG", "W", f"第 {s['index']} 页要点过长（{P.width(b['text'])}）",
                    "压到 64 以内，或拆成两条")
    for act in report.get("overflow_actions", []):
        add("OVERFLOW_ADJUSTED", "W",
            f"第 {act['slide']} 页因溢出做了 {act['action']}：{act['why']}", "若删了要点，补到备注里")
    tight = [s for s in report.get("slides", []) if not s.get("fits")]
    if tight:
        add("STILL_TIGHT", "W",
            f"{len(tight)} 页在最小字号下仍偏紧（{', '.join(str(t['index']) for t in tight[:4])}）",
            "缩短标题或减少要点；不要把字号继续压小")
    if preview_info.get("engine") == "none":
        add("NO_PREVIEW", "W", "没能生成预览：" + preview_info.get("note", ""),
            "在有 Office 的机器上导出 PDF/PNG；成品 pptx 本身可打开")
    if template_loaded is False or (template_loaded is None and not deck.get("layouts")):
        add("NO_TEMPLATE_LAYOUT", "W", "没有读到模板版面，已用默认版式排版",
            "把模板 .pptx/.potx 放到输入目录，或按团队规范补一份")
    return out


def run(indir: Path, outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    case = _read_case(indir)
    case_id = str(case.get("case_id") or case.get("id") or indir.name or "case")
    contract = case.get("output_contract") or {}
    if isinstance(contract, list):
        contract = {str(k): "" for k in contract}
    uncertainty: list[str] = []
    changes: list[dict] = []

    # 1 论文
    pth, why = find_paper(indir, case)
    if pth is None:
        res = {"case_id": case_id, "status": "failed",
               "error": "找不到论文正文（.md/.txt/.tex/.pdf）",
               "uncertainty": [f"输入目录里没有正文：{why}。不凭题面标签编内容，未出 PPT。"]}
        (outdir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
        return res
    text, how = read_text(pth)
    if not text.strip():
        res = {"case_id": case_id, "status": "failed",
               "error": f"读不到正文内容：{how}",
               "sources": [{"file": pth.name, "read": how}],
               "uncertainty": ["PDF 可能是扫描件或加密；需要 OCR 或原始文本，未编造内容。"]}
        (outdir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
        return res
    doc = P.parse(text, pth.name, title=str(case.get("title") or ""))
    changes.append({"what": "读论文", "file": pth.name, "how": how, "lines": doc.n_lines})

    # 1.5 听众、时长、页数与问答准备：先把「讲给谁、讲多久、留什么备用」定下来
    brief_doc, qa_doc, brief_warn = BR.build(doc, case)
    uncertainty.extend(brief_warn)
    changes.append({"what": "汇报简报", "file": "brief.json",
                    "how": f"听众 {brief_doc['audience']['profile']}；"
                           f"{brief_doc['time']['total_minutes']} 分钟；"
                           f"主页面 {brief_doc['slides']['total_main']} 页"})

    # 2 模板与起始稿
    tpl_p = deckio.pick(indir, case, "template")
    deck_p = deckio.pick(indir, case, "deck")
    tpl = deckio.read_deck(tpl_p) if tpl_p else {}
    start = deckio.read_deck(deck_p) if deck_p else {}
    deck = {**tpl} if tpl.get("layouts") else {**start}
    if not deck:
        deck = {"size_in": [13.333, 7.5], "layouts": [], "slides": [], "engine": "default"}
        uncertainty.append("输入里没有模板/起始稿，按 16:9 默认版式排版；母版与单位配色无法继承。")

    # 3 大纲
    slides, warn = outline.build(doc, case)
    for s in slides:
        hint = BR.slide_hint(s.get("role", ""), brief_doc)
        if hint:
            s["brief_note"] = hint
            s["notes"] = (str(s.get("notes") or "").rstrip() + " " + hint).strip()
    cap = int(case.get("slides") or case.get("max_slides")
              or (case.get("deck") or {}).get("slides") or 10)

    # 4 装进 pptx
    from pptx import Presentation
    from pptx.util import Inches
    if deck_p and start.get("n_slides"):
        prs = Presentation(str(deck_p))
        starting = True
        changes.append({"what": "改稿基线", "file": deck_p.name,
                        "how": f"复用已有 {start['n_slides']} 页，逐页替换内容，未删母版"})
    elif tpl_p:
        prs = Presentation(str(tpl_p))
        starting = False
        changes.append({"what": "模板", "file": tpl_p.name,
                        "how": f"{len(tpl['layouts'])} 个版面，按名字匹配标题/内容版式"})
        for s in list(prs.slides):                 # 模板里的示例页清掉，只留版式
            if not slides:
                break
            el = s._element
            el.getparent().remove(el)
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        starting = False
        deck = deckio.describe(prs)          # 默认稿也走同一套版面映射，别退化成 0 号版面
        changes.append({"what": "默认稿", "file": "（新建 16:9）",
                        "how": "无模板输入：用内置版式表，标题页/内容页按名字匹配"})

    report = B.build(prs, slides, deck, starting=starting)
    deck_path = B.save(prs, outdir, "deck")
    changes.append({"what": "出片", "file": deck_path.name,
                    "how": f"新建 {report['n_created']} 页 / 复用 {report['n_reused']} 页，"
                           f"填 {report['n_filled']} 页正文，全部写入备注"})

    # 4.5 成品审计：从文件反读模板继承与整册一致性
    audit_report = A.audit(deck_path, tpl_p, slides, outdir)
    changes.append({"what": "成品审计", "file": "audit.json",
                    "how": f"读回 {audit_report.get('deck', {}).get('n_slides', 0)} 页："
                           f"版式继承、占位符占比、标题位置、字号阶梯、图片纵横比"})

    # 5 预览
    prev = preview.export(deck_path, outdir, "preview")

    # 6 自查
    issues = check(slides, report, doc, deck, cap, prev,
                   template_loaded=bool(tpl.get("layouts")))
    audit_summary = (audit_report or {}).get("summary") or {}
    for slide_no in audit_summary.get("slides_outside_template") or []:
        issues.append({"code": "LAYOUT_NOT_FROM_TEMPLATE", "level": "W",
                       "msg": f"第 {slide_no} 页所用版式不在模板版面表里",
                       "fix": "从模板里选一个同名/同类型版式；缺版式时在报告里写明替代方案"})
    for slide_no in audit_summary.get("stretched_images") or []:
        issues.append({"code": "IMAGE_STRETCHED", "level": "W",
                       "msg": f"第 {slide_no} 页图片纵横比与容器不一致（>2%）",
                       "fix": "按容器等比缩放，留白或裁切，不要拉伸"})
    if (audit_summary.get("placeholder_text_ratio") is not None
            and audit_summary["placeholder_text_ratio"] < 0.6):
        issues.append({"code": "LOW_PLACEHOLDER_USE", "level": "W",
                       "msg": f"仅 {audit_summary['placeholder_text_ratio']:.0%} 的文字落在占位符里",
                       "fix": "把正文写进模板占位符；自由文本框只用于模板没有的元素"})
    if not case.get("audience"):
        issues.append({"code": "AUDIENCE_MISSING", "level": "W",
                       "msg": "输入没有给听众信息，已按混合学术听众处理",
                       "fix": "在 case.json 补 audience/听众与先验知识，页级取舍才有依据"})
    if not case.get("minutes"):
        issues.append({"code": "TIME_MISSING", "level": "W",
                       "msg": "输入没有给汇报时长，已按 15 分钟排",
                       "fix": "在 case.json 补 minutes；页数与讲稿深度应随时长调整"})
    qa_ready = [q for q in qa_doc if q.get("status") == "ready"]
    if len(qa_ready) < 3:
        issues.append({"code": "QA_THIN", "level": "W",
                       "msg": f"问答准备只有 {len(qa_ready)} 类有原文依据",
                       "fix": "补机制/数据/局限的原文依据；找不到就保留 needs_author，不编答案"})
    for s in slides:
        notes = str(s.get("notes") or "").strip()
        claim = str(s.get("claim") or "").strip()
        if claim and notes and claim in notes and len(notes) <= len(claim) + 24:
            issues.append({"code": "NOTES_REPEAT", "level": "W",
                           "msg": f"第 {s['index']} 页备注基本复读页面主张",
                           "fix": "备注写「讲什么、强调什么、被问什么」，不复述页面文字"})
    fatal = [i for i in issues if i["level"] == "F"]
    status = "ok" if not fatal else "partial"
    if fatal:
        uncertainty.append("存在致命问题，逐条列在 validation.issues 里；未假装齐全。")
    uncertainty.extend(warn)
    uncertainty.append("讲稿为规则生成（讲什么/强调什么/被问什么），未用模型润色；"
                       "如与导师口径不同，请以原文为准。")

    # 7 交付
    outline_doc = {"case_id": case_id, "source": {"file": pth.name, "read": how,
                                                  "lines": doc.n_lines},
                   "title": doc.title, "slides": slides,
                   "captions": [{"ref": c.ref, "line": c.line_no, "section": c.section,
                                 "text": c.text} for c in doc.captions]}
    (outdir / "outline.json").write_text(json.dumps(outline_doc, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    brief_doc["case_id"] = case_id
    (outdir / "brief.json").write_text(json.dumps(brief_doc, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    qa_doc_out = {"case_id": case_id, "ready": len(qa_ready), "questions": qa_doc}
    (outdir / "qa.json").write_text(json.dumps(qa_doc_out, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    (outdir / "deck_report.md").write_text(
        _report_md(doc, slides, report, issues, prev, changes, cap, brief_doc, qa_doc),
        encoding="utf-8")

    res = {
        "case_id": case_id,
        "status": status,
        "deck": {"file": deck_path.name, "n_slides": len(slides),
                 "size_in": (deck.get("size_in") or [13.333, 7.5])[:2],
                 "template": tpl_p.name if tpl_p else None,
                 "starting_deck": deck_p.name if deck_p else None,
                 "editable": True, "layouts_used": sorted({s["layout"] for s in report["slides"]})},
        "slides": slides,
        "evidence": [{"slide": s["index"], "role": s.get("role"),
                      "refs": [f["ref"] for f in s.get("figures") or []],
                      "lines": sorted({b["source"]["line"] for b in s.get("bullets") or []
                                       if b.get("source")})} for s in slides],
        "preview": prev,
        "template_report": {"engine": deck.get("engine"), "layouts": len(deck.get("layouts") or []),
                            "placeholders": {lay["name"]: [p["type"] for p in lay["placeholders"]]
                                             for lay in (deck.get("layouts") or [])[:4]}},
        "audit": audit_report,
        "build_report": report,
        "brief": brief_doc,
        "qa": qa_doc_out,
        "validation": {"ok": not fatal, "n_issues": len(issues), "n_fatal": len(fatal),
                       "codes": sorted({i["code"] for i in issues}), "issues": issues},
        "changes": changes,
        "sources": [{"file": pth.name, "read": how, "lines": doc.n_lines}]
                   + ([{"file": tpl_p.name, "kind": "template"}] if tpl_p else [])
                   + ([{"file": deck_p.name, "kind": "starting_deck"}] if deck_p else []),
        "artifacts": [deck_path.name, "outline.json", "brief.json", "qa.json",
                      "deck_report.md", "audit.json", "preview"] + prev["files"],
        "uncertainty": uncertainty,
    }

    alias = {"deck": "deck", "pptx": "deck", "presentation": "deck", "slides": "slides",
             "outline": "slides", "pages": "slides", "evidence": "evidence",
             "mapping": "evidence", "preview": "preview", "renders": "preview",
             "validation": "validation", "checks": "validation",
             "template": "template_report", "template_report": "template_report",
             "build": "build_report", "layout_report": "build_report",
             "brief": "brief", "talk_brief": "brief", "audience": "brief",
             "time_plan": "brief", "qa": "qa", "questions": "qa", "backup": "qa",
             "changes": "changes", "changelog": "changes", "sources": "sources",
             "artifacts": "artifacts", "files": "artifacts",
             "uncertainty": "uncertainty", "limitations": "uncertainty",
             "status": "status", "case_id": "case_id"}
    missing = []
    for k in contract:
        key = str(k)
        src = alias.get(key.lower())
        if src is None and key in res:
            src = key
        if src and res.get(src) is not None:
            res[key] = res[src]
        else:
            res[key] = None
            missing.append(key)
    if missing:
        res["uncertainty"].append("output_contract 字段未能自动填充：" + "、".join(missing))
    res["case_id"], res["status"] = case_id, status

    (outdir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
    return res


def _report_md(doc, slides, report, issues, prev, changes, cap, brief_doc, qa_doc) -> str:
    b = brief_doc
    L = [f"# 讲稿与装配报告 · {doc.title}", "",
         f"- 源文件：`{doc.source_file}`（{doc.n_lines} 行，{len(doc.captions)} 个图表编号）",
         f"- 页数：{len(slides)} / 上限 {cap}", "",
         "## 一、页序与主张", "", "| 页 | 角色 | 标题 | 主张 | 证据 | 备注字数 |",
         "| --- | --- | --- | --- | --- | --- |"]
    for s in slides:
        refs = "、".join(f["ref"] for f in s.get("figures") or []) or "—"
        L.append(f"| {s['index']} | {s.get('role')} | {s.get('title')} | "
                 f"{(s.get('claim') or '')[:40]} | {refs} | {len(s.get('notes') or '')} |")

    L += ["", "## 二、汇报简报", "",
          f"- 目标：{b['goal']}",
          f"- 听众：{b['audience']['raw']}（{b['audience']['profile']}）",
          f"- 先验知识：{b['audience']['prior']}",
          f"- 关注点：{'、'.join(b['audience']['focus'])}",
          f"- 术语政策：{b['audience']['jargon']}",
          f"- 时长：{b['time']['total_minutes']} 分钟（其中提问 {b['time']['qa_minutes']} 分钟）",
          "", "| 环节 | 分钟 | 占比 |", "| --- | --- | --- |"]
    for sec in b["time"]["sections"]:
        L.append(f"| {sec['name']} | {sec['minutes']} | {sec['share']:.0%} |")
    L += ["", f"- 主页面预算：{b['slides']['total_main']} 页 / 上限 {b['slides']['cap']} 页；"
              f"备用页 {b['slides']['main']['backup']} 页",
          "- 上台内容：" + "；".join(b["on_stage"]),
          "- 备用内容：" + "；".join(b["off_stage"])]

    L += ["", "## 三、问答准备", "",
          "| 编号 | 类别 | 问题 | 状态 | 备用页 |", "| --- | --- | --- | --- | --- |"]
    for q in qa_doc:
        L.append(f"| {q['id']} | {q['category']} | {q['question']} | {q['status']} | {q['backup']} |")
        for p in q.get("answer_points") or []:
            L.append(f"　- 回答要点：{p['text']}（{p['section']} 第 {p['line']} 行）")
        if not q.get("answer_points"):
            L.append("　- 材料里没有直接依据：标 needs_author，不替作者编答案。")

    L += ["", "## 四、页级证据（可逐条回原文）", ""]
    for s in slides:
        L.append(f"**第 {s['index']} 页 {s.get('title')}**")
        if not s.get("bullets"):
            L.append("- （封面/无要点）")
        for bullet in s.get("bullets") or []:
            src = bullet.get("source") or {}
            L.append(f"- {bullet['text']}  ←  `{src.get('section')}` 第 {src.get('line')} 行"
                     + (f"（{src.get('ref')}）" if src.get("ref") else ""))
        L.append("")

    L += ["## 五、装配与溢出处置", "",
          f"- 新建 {report['n_created']} 页、复用 {report['n_reused']} 页、填正文 {report['n_filled']} 页",
          f"- 版式用到：{', '.join(sorted({s['layout'] for s in report['slides']}))}"]
    for a in report.get("overflow_actions") or []:
        L.append(f"- 第 {a['slide']} 页：{a['action']} — {a['why']}")

    L += ["", "## 六、自查", ""]
    if not issues:
        L.append("未发现问题。")
    for i in issues:
        L.append(f"- **[{i['level']}] {i['code']}** {i['msg']}  \n  修法：{i['fix']}")

    L += ["", "## 七、预览与变更", "",
          f"- 预览：{prev.get('n_pages', 0)} 页，{prev.get('engine')}；{prev.get('note', '')}",
          f"- 预览文件：{', '.join(prev.get('files') or []) or '（无）'}"]
    for c in changes:
        L.append(f"- {c['what']}：`{c['file']}` — {c['how']}")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="论文 → 学术 PPT：主线 + 证据映射 + 可编辑成品")
    ap.add_argument("--input", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    indir, why = discover_input(a.input)
    outdir = pick_output(a.out)
    print(f"[探测] 输入 {indir}（{why}）→ 输出 {outdir}")
    res = run(indir, outdir)
    print(f"✓ result.json  status={res['status']}  case_id={res['case_id']}")
    if res.get("deck"):
        print(f"  页数 {res['deck']['n_slides']}｜预览 {len((res.get('preview') or {}).get('files') or [])} 个｜"
              f"校验 {'通过' if (res.get('validation') or {}).get('ok') else '有问题'}")
    for i in (res.get("validation") or {}).get("issues", [])[:6]:
        print(f"  [{i['level']}] {i['code']} {i['msg'][:64]}")
    for u in res.get("uncertainty", [])[:4]:
        print("  ! " + u[:100])
    return 0 if res["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())

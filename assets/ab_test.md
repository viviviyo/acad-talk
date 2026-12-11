# A/B 对照协议（自造案例，不使用平台固定案例答案）

目的：证明「加载本 Skill」相对「不加载」的差异，且对照可被别人复跑。
两边用同一份论文、同一套环境；基础稿是固定规则的确定性产物，不是另一个模型现编。

## 1. 造一个公开案例

```
examples/ab_case/
├── case.json      # case_id / paper / slides / audience
└── paper.md       # 自写或公开论文的正文摘录（不要用平台固定案例）
```

`case.json` 示例：

```json
{"case_id": "ab-demo", "paper": "paper.md", "slides": 8,
 "audience": "组会", "minutes": 10}
```

## 2. 跑两条路径

```bash
# Skill 稿
python scripts/run_case.py --input examples/ab_case --out _ab/skill

# 基础稿（固定规则：段落直搬、空白版式、无证据、无备注）
python scripts/baseline.py examples/ab_case/paper.md _ab/baseline

# 对照表
python scripts/compare.py _ab/skill/audit.json _ab/baseline/baseline_meta.json _ab
```

## 3. 只看机器能核对的项

- 页数
- 文字落在占位符里的比例
- 有备注的页数
- 不在模板版面表内的页数
- 图片被拉伸的页数
- 标题顶部位置极差

不要写「更美观」「更专业」这类无法复核的结论。

## 4. 边界

- 基础稿只代表一种固定的「不重写」做法，不代表任何具体模型的实际水平。
- 自造案例只用于对照验证，不冒充平台固定案例的正式结果。
- 对照输出全部标 `示例`，不提交预制答案。

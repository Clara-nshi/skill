#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 输出评测统计 —— 用法与口径见 ../SKILL.md

单文件统计:  python eval_stats.py cases.jsonl
前后对比  :  python eval_stats.py --compare baseline.jsonl after.jsonl
落盘      :  追加 -o out.md

设计约束（对应 SKILL.md 的铁律）：
- 所有文件读写显式 encoding="utf-8"（Windows 默认 GBK 会静默丢字符，得到假数字）
- id 唯一、verdict 合法为硬校验，不合法直接退出而不是"尽力统计"
- 对比模式强制同一批 id，id 集合不一致直接报错（防止换样本对比）
- unclear 一律单列，绝不悄悄从分母里剔除
- fail 样本可带 stage（失败环节）与 priority（high/medium/low）；
  缺失不报错，但会在统计里提示补齐
"""

import argparse
import collections
import json
import pathlib
import sys

VALID_VERDICTS = ("pass", "fail", "unclear")
VALID_PRIORITIES = ("high", "medium", "low")


def load_cases(path):
    p = pathlib.Path(path)
    if not p.exists():
        sys.exit(f"[ERR] 找不到文件：{p}")

    rows, seen = [], set()
    for lineno, raw in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            sys.exit(f"[ERR] {p.name} 第 {lineno} 行不是合法 JSON：{exc}")

        rid = str(row.get("id", "")).strip()
        if not rid:
            sys.exit(f"[ERR] {p.name} 第 {lineno} 行缺 id")
        if rid in seen:
            sys.exit(f"[ERR] {p.name} 出现重复 id：{rid}（第 {lineno} 行）")

        verdict = str(row.get("verdict", "")).strip().lower()
        if verdict not in VALID_VERDICTS:
            sys.exit(
                f"[ERR] {rid} 的 verdict 非法：{row.get('verdict')!r}"
                f"（只允许 {'/'.join(VALID_VERDICTS)}）"
            )
        priority = str(row.get("priority", "")).strip().lower()
        if priority and priority not in VALID_PRIORITIES:
            sys.exit(
                f"[ERR] {rid} 的 priority 非法：{row.get('priority')!r}"
                f"（只允许 {'/'.join(VALID_PRIORITIES)}）"
            )
        row["verdict"] = verdict
        row["priority"] = priority
        row["stage"] = str(row.get("stage", "")).strip()
        row["id"] = rid
        seen.add(rid)
        rows.append(row)

    if not rows:
        sys.exit(f"[ERR] {p.name} 里没有任何样本")
    return rows


def summarize(rows):
    counts = collections.Counter(r["verdict"] for r in rows)
    n = len(rows)
    passed, failed, unclear = counts["pass"], counts["fail"], counts["unclear"]
    strict = passed / n * 100 if n else 0.0
    mid = passed / (passed + failed) * 100 if (passed + failed) else 0.0
    high_fail = sum(1 for r in rows if r["verdict"] == "fail" and r.get("priority") == "high")
    return {
        "n": n,
        "pass": passed,
        "fail": failed,
        "unclear": unclear,
        "high_fail": high_fail,
        "strict": strict,
        "mid": mid,
        "unclear_ratio": unclear / n * 100 if n else 0.0,
    }


def failure_breakdown(rows):
    buckets = collections.defaultdict(list)
    for r in rows:
        if r["verdict"] != "fail":
            continue
        cat = str(r.get("category", "")).strip() or "未分类"
        buckets[cat].append(r["id"])
    return buckets


def render_stats(rows, title):
    s = summarize(rows)
    out = [f"## {title}", ""]
    out += [
        "| 指标 | 值 |",
        "|---|---|",
        f"| 样本量 N | {s['n']} |",
        f"| pass | {s['pass']} |",
        f"| fail | {s['fail']} |",
        f"| unclear | {s['unclear']} |",
        f"| 准确率（严：unclear 计入未通过） | {s['strict']:.1f}% |",
        f"| 准确率（中：剔除 unclear） | {s['mid']:.1f}% |",
        f"| unclear 占比 | {s['unclear_ratio']:.1f}% |",
        f"| fail 中 high 优先级 | {s['high_fail']} |",
        "",
    ]

    notes = []
    if s["unclear"]:
        notes.append(
            f"unclear 占 {s['unclear_ratio']:.1f}% —— 报告里必须写明采用哪种口径，"
            "两个口径并列给出，不许只报高的那个。"
        )
    if s["unclear_ratio"] > 10:
        notes.append(
            "unclear > 10% ⇒ 结论对口径敏感，先回头修 rubric（Step 0）再谈改进效果。"
        )
    for note in notes:
        out.append(f"> {note}")
    if notes:
        out.append("")

    buckets = failure_breakdown(rows)
    if buckets:
        total_fail = sum(len(v) for v in buckets.values())
        out += ["### 失败分类分布（仅 fail）", "", "| 类别 | 数量 | 占失败 | 样本 id |", "|---|---|---|---|"]
        for cat, ids in sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            share = len(ids) / total_fail * 100
            shown = ", ".join(ids[:6]) + ("…" if len(ids) > 6 else "")
            out.append(f"| {cat} | {len(ids)} | {share:.1f}% | {shown} |")
        out.append("")

        unclassified = buckets.get("未分类", [])
        if unclassified:
            share = len(unclassified) / total_fail * 100
            out.append(
                f"> ⚠️ 「未分类」占失败的 {share:.1f}%"
                + ("（已达 20% 上限，必须再拆类）" if share > 20 else "，尽早给它一个名字。")
            )
            out.append("")

    stage_rows = [r for r in rows if r["verdict"] == "fail"]
    if stage_rows and any(r.get("stage") for r in stage_rows):
        st = collections.Counter(r.get("stage") or "未标注" for r in stage_rows)
        total_fail = sum(st.values())
        out += ["### 失败环节分布（仅 fail）", "", "| 环节 | 数量 | 占失败 | 样本 id |", "|---|---|---|---|"]
        for name, cnt in st.most_common():
            ids = [r["id"] for r in stage_rows if (r.get("stage") or "未标注") == name]
            shown = ", ".join(ids[:6]) + ("…" if len(ids) > 6 else "")
            out.append(f"| {name} | {cnt} | {cnt / total_fail * 100:.1f}% | {shown} |")
        out.append("")

    missing_meta = [
        r["id"] for r in rows
        if r["verdict"] == "fail" and (not r.get("stage") or not r.get("priority"))
    ]
    if missing_meta:
        out.append(
            f"> 提示：{len(missing_meta)} 条 fail 缺 stage 或 priority（{', '.join(missing_meta[:6])}）—— "
            "补齐后才能定位失败环节、排修复顺序。"
        )
        out.append("")

    faint = [r["id"] for r in rows if r["verdict"] == "fail" and not str(r.get("notes", "")).strip()]
    if faint:
        out.append(
            f"> 提示：{len(faint)} 条 fail 没写 notes（{', '.join(faint[:6])}）—— "
            "失败原因写下来才算归因，否则 Step 2 只能靠回忆。"
        )
        out.append("")
    return "\n".join(out)


def render_compare(before, after):
    b_ids = {r["id"] for r in before}
    a_ids = {r["id"] for r in after}
    if b_ids != a_ids:
        only_b = sorted(b_ids - a_ids)[:12]
        only_a = sorted(a_ids - b_ids)[:12]
        sys.exit(
            "[ERR] 两次样本 id 集合不一致，对比无效（铁律 4：必须同一批样本）\n"
            f"  仅 baseline 有：{only_b or '无'}\n"
            f"  仅 after 有   ：{only_a or '无'}"
        )

    b_map = {r["id"]: r for r in before}
    a_map = {r["id"]: r for r in after}
    sb, sa = summarize(before), summarize(after)

    out = ["## 对比（同一批样本）", "", "| 指标 | 改前 | 改后 | 变化 |", "|---|---|---|---|"]
    for label, key in (("pass", "pass"), ("fail", "fail"), ("unclear", "unclear")):
        delta = sa[key] - sb[key]
        out.append(f"| {label} | {sb[key]} | {sa[key]} | {delta:+d} |")
    out.append(f"| 准确率（严） | {sb['strict']:.1f}% | {sa['strict']:.1f}% | {sa['strict'] - sb['strict']:+.1f}pp |")
    out.append(f"| 准确率（中） | {sb['mid']:.1f}% | {sa['mid']:.1f}% | {sa['mid'] - sb['mid']:+.1f}pp |")
    out.append(f"| fail 中 high 优先级 | {sb['high_fail']} | {sa['high_fail']} | {sa['high_fail'] - sb['high_fail']:+d} |")
    out.append("")

    fixed, broke, still, shifted = [], [], [], []
    for rid in sorted(b_ids):
        v0, v1 = b_map[rid]["verdict"], a_map[rid]["verdict"]
        if v0 == v1:
            if v0 == "fail":
                still.append(rid)
        elif v0 == "fail" and v1 == "pass":
            fixed.append(rid)
        elif v0 == "pass" and v1 == "fail":
            broke.append(rid)
        else:
            shifted.append(f"{rid}({v0}→{v1})")

    out += ["### 逐条翻转", ""]
    out.append(f"- 修好（fail → pass）：{len(fixed)} 条" + (f" —— {', '.join(fixed[:12])}" if fixed else ""))
    out.append(f"- **改坏（pass → fail）：{len(broke)} 条**" + (f" —— {', '.join(broke[:12])}" if broke else ""))
    out.append(f"- 没修好（fail → fail）：{len(still)} 条" + (f" —— {', '.join(still[:12])}" if still else ""))
    out.append(f"- 口径变动（涉及 unclear）：{len(shifted)} 条" + (f" —— {', '.join(shifted[:12])}" if shifted else ""))
    out.append("")

    if broke:
        out.append("> ⚠️ 有回归。这条必须写进报告的「代价」一节 —— 只报变好就是自欺。")
        out.append("")

    cat_before = collections.Counter()
    cat_after = collections.Counter()
    for r in before:
        if r["verdict"] == "fail":
            cat_before[str(r.get("category", "")).strip() or "未分类"] += 1
    for r in after:
        if r["verdict"] == "fail":
            cat_after[str(r.get("category", "")).strip() or "未分类"] += 1

    cats = sorted(set(cat_before) | set(cat_after), key=lambda c: (-cat_before[c], c))
    if cats:
        out += ["### 分类级变化", "", "| 类别 | 改前失败数 | 改后失败数 | 变化 |", "|---|---|---|---|"]
        for cat in cats:
            d = cat_after[cat] - cat_before[cat]
            flag = "  ⚠️ 变多" if d > 0 else ""
            out.append(f"| {cat} | {cat_before[cat]} | {cat_after[cat]} | {d:+d}{flag} |")
        out.append("")

    stage_before = collections.Counter(
        r["stage"] for r in before if r["verdict"] == "fail" and r.get("stage")
    )
    stage_after = collections.Counter(
        r["stage"] for r in after if r["verdict"] == "fail" and r.get("stage")
    )
    stage_names = sorted(set(stage_before) | set(stage_after), key=lambda c: (-stage_before[c], c))
    if stage_names:
        out += ["### 环节级变化", "", "| 环节 | 改前失败数 | 改后失败数 | 变化 |", "|---|---|---|---|"]
        for name in stage_names:
            d = stage_after[name] - stage_before[name]
            flag = "  ⚠️ 变多" if d > 0 else ""
            out.append(f"| {name} | {stage_before[name]} | {stage_after[name]} | {d:+d}{flag} |")
        out.append("")
    return "\n".join(out)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="AI 输出评测统计（口径见 SKILL.md）")
    ap.add_argument("cases", nargs="?", help="cases.jsonl 路径")
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="同一批样本的前后对比")
    ap.add_argument("-o", "--out", help="把结果写入文件（终端中文乱码时用这个）")
    args = ap.parse_args()

    if args.compare:
        before, after = load_cases(args.compare[0]), load_cases(args.compare[1])
        report = (
            render_stats(before, "基线")
            + "\n"
            + render_compare(before, after)
            + "\n"
            + render_stats(after, "改后")
        )
    elif args.cases:
        report = render_stats(load_cases(args.cases), "样本统计")
    else:
        ap.print_help()
        sys.exit(2)

    report += (
        "\n---\n收尾自检四问：① 有带数字的结论吗？② 有别人能重跑的东西吗？"
        "③ 能脱稿讲 3 分钟吗？④ 发布门槛 G1–G5 是否逐条有结论？\n"
    )

    if args.out:
        pathlib.Path(args.out).write_text(report, encoding="utf-8")
        print(f"[OK] 已写入 {args.out}")
    else:
        print(report)


if __name__ == "__main__":
    main()

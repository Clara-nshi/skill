"""
文件名：debrief_pack.py
创建时间：2026-07-18
作者：interview-prep-tool contributors
功能描述：复盘骨架生成 CLI。读 agent 填的 debrief_input.json，聚合弱项清单，
         生成 7/14/30 天复习计划骨架和重问建议题单到 reports/debrief_pack_{timestamp}.md。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .common import (
    ensure_reports_dir,
    label_priority,
    label_quality,
    markdown_table,
    read_stdin,
    timestamp_slug,
    write_report_md,
)
from .interview_score import DIMENSION_LABELS as INTERVIEW_DIMENSION_LABELS


MAX_REASK_QUESTIONS = 5


def _label_dim(name: str) -> str:
    """把面试维度英文名转中文名，未知原样返回。

    入参：name  维度英文 key
    出参：中文名或原值
    核心逻辑：查 INTERVIEW_DIMENSION_LABELS，未命中返回原值。
    """
    return INTERVIEW_DIMENSION_LABELS.get(str(name), str(name))


def aggregate_weaknesses(input_data: dict[str, Any]) -> list[dict[str, str]]:
    """聚合简历+面试的弱项成统一清单，按来源打标签。

    入参：input_data  agent 填的输入字典
    出参：弱项列表，每项 {source, description, priority}
    核心逻辑：
        1. 简历 top_issues → [简历] 标签
        2. 面试 weak_dimensions → [面试-技术] 标签
        3. 面试 weak_answers → [面试-技术] 标签
        4. 面试 followup_failures → [面试-项目] 标签
    """
    weaknesses: list[dict[str, str]] = []

    resume = input_data.get("resume_review") or {}
    for issue in resume.get("top_issues", []) or []:
        weaknesses.append({
            "source": "[简历]",
            "description": issue.get("description", ""),
            "priority": issue.get("priority", "medium"),
        })

    interview = input_data.get("interview_report") or {}
    for dim in interview.get("weak_dimensions", []) or []:
        weaknesses.append({
            "source": "[面试-技术]",
            "description": f"维度薄弱：{_label_dim(dim)}",
            "priority": "high",
        })

    for ans in interview.get("weak_answers", []) or []:
        quality_cn = label_quality(ans.get("quality", ""))
        weaknesses.append({
            "source": "[面试-技术]",
            "description": f"弱答（{quality_cn}）：{ans.get('question', '')}（{ans.get('reason', '')}）",
            "priority": "high" if ans.get("quality") == "no_answer" else "medium",
        })

    for fail in interview.get("followup_failures", []) or []:
        weaknesses.append({
            "source": "[面试-项目]",
            "description": f"追问失败：{fail.get('question', '')}（{fail.get('reason', '')}）",
            "priority": "medium",
        })

    return weaknesses


def _collect_reask_questions(interview: dict[str, Any]) -> list[str]:
    """从 weak_answers 收集重问题单，取前 MAX_REASK_QUESTIONS 个。

    入参：interview  面试报告字典
    出参：题目字符串列表（最多 MAX_REASK_QUESTIONS 个）
    核心逻辑：直接取 question 字段，去重，不做智能推导。
    """
    questions: list[str] = []
    for ans in interview.get("weak_answers", []) or []:
        q = str(ans.get("question", "")).strip()
        if q and q not in questions:
            questions.append(q)
        if len(questions) >= MAX_REASK_QUESTIONS:
            break
    return questions


def generate_debrief_pack(input_data: dict[str, Any]) -> dict[str, Any]:
    """生成复盘骨架数据。

    入参：input_data  agent 填的输入字典
    出参：字典，含 position / weaknesses / reask_questions / plan_7d / plan_14d / plan_30d
    核心逻辑：
        1. aggregate_weaknesses 聚合弱项
        2. _collect_reask_questions 收集重问题单
        3. 按 weak_answers / followup_failures / weak_dimensions 分层生成复习计划骨架
    """
    weaknesses = aggregate_weaknesses(input_data)
    interview = input_data.get("interview_report") or {}
    reask = _collect_reask_questions(interview)

    weak_answers = interview.get("weak_answers", []) or []
    followup_failures = interview.get("followup_failures", []) or []
    weak_dimensions = interview.get("weak_dimensions", []) or []

    plan_7d = [
        f"重做题目：{ans.get('question', '')}" for ans in weak_answers
    ]
    plan_14d = [
        f"深挖原理：{fail.get('question', '')}" for fail in followup_failures
    ]
    plan_30d = [
        f"系统补强维度：{_label_dim(dim)}" for dim in weak_dimensions
    ]

    return {
        "position": input_data.get("position", ""),
        "weaknesses": weaknesses,
        "reask_questions": reask,
        "plan_7d": plan_7d,
        "plan_14d": plan_14d,
        "plan_30d": plan_30d,
    }


def render_debrief_markdown(result: dict[str, Any]) -> str:
    """把复盘骨架渲染成 Markdown 报告。

    入参：result  generate_debrief_pack 的返回值
    出参：Markdown 字符串
    核心逻辑：拼装标题、弱项总览表、7/14/30 天计划、重问题单、下一步建议。
    """
    position = result.get("position", "未指定")
    weaknesses = result.get("weaknesses", [])
    reask = result.get("reask_questions", [])
    plan_7d = result.get("plan_7d", [])
    plan_14d = result.get("plan_14d", [])
    plan_30d = result.get("plan_30d", [])

    sections: list[str] = ["# 复盘报告"]

    sections.append(f"- 目标岗位：{position}\n- 弱项总数：{len(weaknesses)}")

    if weaknesses:
        w_rows = [[w["source"], label_priority(w["priority"]), w["description"]] for w in weaknesses]
        sections.append("## 弱项总览\n\n" + markdown_table(
            ["来源", "优先级", "描述"], w_rows
        ))

    plan_7d_text = "\n".join(f"- {item}" for item in plan_7d) or "（无弱答题目）"
    sections.append(f"## 7 天复习计划（针对具体题目）\n{plan_7d_text}")

    plan_14d_text = "\n".join(f"- {item}" for item in plan_14d) or "（无追问失败）"
    sections.append(f"## 14 天复习计划（针对追问失败）\n{plan_14d_text}")

    plan_30d_text = "\n".join(f"- {item}" for item in plan_30d) or "（无薄弱维度）"
    sections.append(f"## 30 天复习计划（针对薄弱维度）\n{plan_30d_text}")

    if reask:
        sections.append("## 重问建议题单\n" + "\n".join(f"- {q}" for q in reask))

    sections.append("""## 下一步行动建议

（agent 根据弱项总数和优先级，给出 1-2 句具体建议）
""")

    return "\n\n".join(sections)


def main(argv: list[str] | None = None) -> int:
    """CLI 入口函数。

    入参：argv  命令行参数列表
    出参：退出码（0 成功，1 失败）
    核心逻辑：解析 --input/--stdin/--output，调 generate_debrief_pack + render_debrief_markdown，
             写入 reports/debrief_pack_{timestamp}.md。
    """
    parser = argparse.ArgumentParser(description="复盘骨架生成")
    parser.add_argument("--input", "-i", help="输入 JSON 文件路径")
    parser.add_argument("--stdin", action="store_true", help="从标准输入读")
    parser.add_argument("--output", "-o", help="输出文件路径（缺省自动命名）")
    args = parser.parse_args(argv)

    if args.stdin:
        text = read_stdin()
    elif args.input:
        text = Path(args.input).read_text(encoding="utf-8")
    else:
        parser.error("必须指定 --input 或 --stdin")

    input_data = json.loads(text)
    result = generate_debrief_pack(input_data)
    md = render_debrief_markdown(result)

    if args.output:
        out_path = Path(args.output)
    else:
        out_dir = ensure_reports_dir()
        out_path = out_dir / f"debrief_pack_{timestamp_slug()}.md"
    write_report_md(out_path, [md])
    print(f"报告已生成：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

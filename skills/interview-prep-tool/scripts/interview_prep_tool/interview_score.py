"""
文件名：interview_score.py
创建时间：2026-07-18
作者：interview-prep-tool contributors
功能描述：面试五维度加权评分 CLI。读 agent 填的 interview_input.json，输出综合分、
         评级、回答质量分布、整体评价骨架到 reports/interview_report_{timestamp}.md。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .common import (
    ensure_reports_dir,
    format_score_band,
    label_quality,
    markdown_table,
    read_stdin,
    renormalize_score,
    timestamp_slug,
    validate_dimensions,
    write_report_md,
)


DIMENSION_WEIGHTS: dict[str, float] = {
    "tech_depth":            0.35,
    "project_experience":    0.25,
    "expression_logic":      0.20,
    "stress_response":       0.10,
    "overall_impression":    0.10,
}

EXPECTED_DIMENSION_NAMES: tuple[str, ...] = tuple(DIMENSION_WEIGHTS.keys())

# 维度名英文 → 中文映射（agent 填 JSON 用英文 key，渲染报告时转中文）
DIMENSION_LABELS: dict[str, str] = {
    "tech_depth":            "技术深度",
    "project_experience":    "项目经验",
    "expression_logic":      "表达逻辑",
    "stress_response":       "抗压反应",
    "overall_impression":    "整体印象",
}

INTERVIEW_BANDS: list[tuple[float, float, str]] = [
    (90.0, 100.0, "远超初级岗位期望"),
    (75.0, 89.99, "达到初级岗位要求"),
    (60.0, 74.99, "基本达标，有明显提升空间"),
    (45.0, 59.99, "差距较大，需系统补强"),
    (0.0, 44.99, "尚未达到申请门槛"),
]

QUALITY_TOLERANCE = 2


def INTERVIEW_SCORE_BANDS(score: float) -> str:
    """返回面试评级文案（兼容测试命名）。

    入参：score 0-100 得分
    出参：评级描述字符串
    核心逻辑：调 format_score_band 按 INTERVIEW_BANDS 分档。
    """
    return format_score_band(score, INTERVIEW_BANDS)


def _validate_answer_qualities(
    qualities: dict[str, int],
    total_turns: int,
) -> list[str]:
    """校验回答质量统计与总轮数偏差。

    入参：
        qualities   {excellent, adequate, weak, no_answer} 各档计数
        total_turns 总轮数
    出参：告警字符串列表（偏差≤2 不告警）
    核心逻辑：abs(sum - total_turns) > TOLERANCE 时加告警。
    """
    warnings: list[str] = []
    if not qualities:
        return warnings
    try:
        total = sum(int(v) for v in qualities.values())
    except (TypeError, ValueError):
        warnings.append("回答质量统计含非数字值")
        return warnings
    diff = abs(total - total_turns)
    if diff > QUALITY_TOLERANCE:
        warnings.append(
            f"回答质量统计与总轮数偏差 {diff} 轮（统计 {total}，total_turns {total_turns}）"
        )
    return warnings


def compute_interview_score(input_data: dict[str, Any]) -> dict[str, Any]:
    """计算面试五维度加权得分并归一化。

    入参：input_data  agent 填的输入字典，含 position / total_turns / dimensions / answer_qualities / question_feedback
    出参：字典，含 overall_score / band / dimensions / answer_qualities / question_feedback / warnings
    核心逻辑：
        1. validate_dimensions 校验 + clamp
        2. renormalize_score 重归一化
        3. _validate_answer_qualities 校验回答质量统计
        4. format_score_band 评级
        5. question_feedback 透传，脚本不算分
    """
    dimensions = input_data.get("dimensions", []) or []
    total_turns = int(input_data.get("total_turns", 0))
    qualities = input_data.get("answer_qualities", {}) or {}
    question_feedback = input_data.get("question_feedback", []) or []

    normalized_dims, dim_warnings = validate_dimensions(
        dimensions, EXPECTED_DIMENSION_NAMES, DIMENSION_WEIGHTS
    )
    quality_warnings = _validate_answer_qualities(qualities, total_turns)
    warnings = dim_warnings + quality_warnings

    overall_score = renormalize_score(normalized_dims, DIMENSION_WEIGHTS)
    band = INTERVIEW_SCORE_BANDS(overall_score)

    return {
        "position": input_data.get("position", ""),
        "total_turns": total_turns,
        "overall_score": overall_score,
        "band": band,
        "dimensions": normalized_dims,
        "answer_qualities": qualities,
        "question_feedback": question_feedback,
        "warnings": warnings,
    }


def render_interview_markdown(result: dict[str, Any]) -> str:
    """把面试评分结果渲染成 Markdown 报告。

    入参：result  compute_interview_score 的返回值
    出参：Markdown 字符串
    核心逻辑：拼装标题、总分、警告、回答质量分布、维度表、整体评价骨架。
    """
    position = result.get("position", "未指定")
    overall = result.get("overall_score", 0)
    band = result.get("band", "未评级")
    dims = result.get("dimensions", [])
    qualities = result.get("answer_qualities", {})
    warnings = result.get("warnings", [])
    total_turns = result.get("total_turns", 0)

    sections: list[str] = ["# 面试评分报告"]

    header_lines = [
        f"- 目标岗位：{position}",
        f"- 总轮数：{total_turns}",
        f"- 综合得分：**{overall} / 100**",
        f"- 评级：**{band}**",
    ]
    if warnings:
        header_lines.append("")
        header_lines.append("> ⚠️ 数据校验：")
        for w in warnings:
            header_lines.append(f"> - {w}")
    sections.append("\n".join(header_lines))

    if qualities:
        q_rows = [[label_quality(k), str(v)] for k, v in qualities.items()]
        sections.append("## 回答质量分布\n\n" + markdown_table(
            ["质量档位", "次数"], q_rows
        ))

    dim_rows = [
        [
            DIMENSION_LABELS.get(d.get("name", ""), d.get("name", "")),
            f"{d.get('score', 0):.1f}",
            d.get("comment", ""),
            "; ".join(d.get("highlights", [])) or "—",
            "; ".join(d.get("weaknesses", [])) or "—",
        ]
        for d in dims
    ]
    sections.append("## 五维度评审\n\n" + markdown_table(
        ["维度", "得分", "评语", "亮点", "薄弱点"], dim_rows
    ))

    # 逐题反馈（question_feedback）
    feedback_list = result.get("question_feedback", []) or []
    if feedback_list:
        fb_parts: list[str] = ["## 逐题反馈"]
        for idx, fb in enumerate(feedback_list, 1):
            quality = label_quality(fb.get("quality", "—"))
            question = fb.get("question", "—")
            candidate_summary = fb.get("candidate_answer_summary", "—")
            missed = fb.get("missed_points", []) or []
            ref_answer = fb.get("reference_answer", []) or []
            suggestion = fb.get("improvement_suggestion", "—")

            block_lines = [
                f"### 题 {idx} [{quality}]",
                f"**问题**：{question}",
                f"**学员回答摘要**：{candidate_summary}",
            ]
            if missed:
                block_lines.append("**漏掉的关键点**：")
                for p in missed:
                    block_lines.append(f"- {p}")
            if ref_answer:
                block_lines.append("**参考答案要点**：")
                for p in ref_answer:
                    block_lines.append(f"- {p}")
            block_lines.append(f"**改进建议**：{suggestion}")
            fb_parts.append("\n".join(block_lines))
        sections.append("\n\n".join(fb_parts))

    sections.append("""## 整体评价骨架

**核心优势（2-3 条）**：
- （根据维度亮点汇总）

**改进方向（2-3 条）**：
- （根据薄弱维度和弱答汇总）

**综合评语**：
- （2-3 句概括）

**建议复习知识点（3-5 个）**：
- （根据弱答和薄弱维度推导）

**下一步备考建议**：
- （1-2 句具体建议）
""")

    return "\n\n".join(sections)


def main(argv: list[str] | None = None) -> int:
    """CLI 入口函数。

    入参：argv  命令行参数列表
    出参：退出码（0 成功，1 失败）
    核心逻辑：解析 --input/--stdin/--output，调 compute_interview_score + render_interview_markdown，
             写入 reports/interview_report_{timestamp}.md。
    """
    parser = argparse.ArgumentParser(description="面试五维度加权评分")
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
    result = compute_interview_score(input_data)
    md = render_interview_markdown(result)

    if args.output:
        out_path = Path(args.output)
    else:
        out_dir = ensure_reports_dir()
        out_path = out_dir / f"interview_report_{timestamp_slug()}.md"
    write_report_md(out_path, [md])
    print(f"报告已生成：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

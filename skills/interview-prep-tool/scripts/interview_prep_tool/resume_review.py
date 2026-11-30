"""
文件名：resume_review.py
创建时间：2026-07-18
作者：interview-prep-tool contributors
功能描述：简历六维度加权评分 CLI。读 agent 填的 resume_input.json，输出归一化总分、
         按优先级排序的问题清单、整体评价骨架到 reports/resume_review_{timestamp}.md。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .common import (
    ensure_reports_dir,
    format_score_band,
    label_priority,
    markdown_table,
    read_stdin,
    renormalize_score,
    sort_issues_by_priority,
    timestamp_slug,
    validate_dimensions,
    write_report_md,
)


DIMENSION_WEIGHTS: dict[str, float] = {
    "project_depth":    0.30,
    "tech_match":       0.25,
    "expression":       0.15,
    "structure":        0.15,
    "quantification":   0.10,
    "authenticity":     0.05,
}

EXPECTED_DIMENSION_NAMES: tuple[str, ...] = tuple(DIMENSION_WEIGHTS.keys())

# 维度名英文 → 中文映射（agent 填 JSON 用英文 key，渲染报告时转中文）
DIMENSION_LABELS: dict[str, str] = {
    "project_depth":    "项目深度",
    "tech_match":       "技术匹配",
    "expression":       "表达能力",
    "structure":        "结构合理",
    "quantification":   "量化程度",
    "authenticity":     "真实可信",
}

RESUME_BANDS: list[tuple[float, float, str]] = [
    (75.0, 100.0, "达标"),
    (60.0, 74.99, "基本达标"),
    (45.0, 59.99, "差距较大"),
    (0.0, 44.99, "不达标"),
]


def RESUME_SCORE_BANDS(score: float) -> str:
    """返回简历评级文案（兼容测试命名）。

    入参：score 0-100 得分
    出参：评级描述字符串
    核心逻辑：调 format_score_band 按 RESUME_BANDS 分档。
    """
    return format_score_band(score, RESUME_BANDS)


def compute_resume_score(input_data: dict[str, Any]) -> dict[str, Any]:
    """计算简历六维度加权得分并归一化。

    入参：input_data  agent 填的输入字典，含 position / resume_summary / dimensions / issues
    出参：字典，含 overall_score / dimensions / sorted_issues / band / warnings
    核心逻辑：
        1. validate_dimensions 校验 + clamp
        2. renormalize_score 重归一化（缺维度自动按已有权重重算）
        3. sort_issues_by_priority 排序问题清单
        4. format_score_band 评级
    """
    dimensions = input_data.get("dimensions", []) or []
    issues = input_data.get("issues", []) or []

    normalized_dims, warnings = validate_dimensions(
        dimensions, EXPECTED_DIMENSION_NAMES, DIMENSION_WEIGHTS
    )
    overall_score = renormalize_score(normalized_dims, DIMENSION_WEIGHTS)
    band = RESUME_SCORE_BANDS(overall_score)
    sorted_issues = sort_issues_by_priority(issues)

    return {
        "position": input_data.get("position", ""),
        "resume_summary": input_data.get("resume_summary", {}),
        "overall_score": overall_score,
        "band": band,
        "dimensions": normalized_dims,
        "sorted_issues": sorted_issues,
        "warnings": warnings,
    }


def render_resume_markdown(result: dict[str, Any]) -> str:
    """把简历审查结果渲染成 Markdown 报告。

    入参：result  compute_resume_score 的返回值
    出参：Markdown 字符串
    核心逻辑：拼装标题、总分、警告、维度表、问题清单、整体评价骨架。
    """
    position = result.get("position", "未指定")
    overall = result.get("overall_score", 0)
    band = result.get("band", "未评级")
    dims = result.get("dimensions", [])
    issues = result.get("sorted_issues", [])
    warnings = result.get("warnings", [])
    summary = result.get("resume_summary", {})

    sections: list[str] = ["# 简历审查报告"]

    header_lines = [
        f"- 目标岗位：{position}",
        f"- 候选人：{summary.get('candidate_name', '未提供')}",
        f"- 综合得分：**{overall} / 100**",
        f"- 评级：**{band}**",
    ]
    if warnings:
        header_lines.append("")
        header_lines.append("> ⚠️ 数据校验：")
        for w in warnings:
            header_lines.append(f"> - {w}")
    sections.append("\n".join(header_lines))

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
    sections.append("## 六维度评审\n\n" + markdown_table(
        ["维度", "得分", "评语", "亮点", "薄弱点"], dim_rows
    ))

    if issues:
        issue_rows = [
            [
                label_priority(i.get("priority", "")),
                DIMENSION_LABELS.get(i.get("dimension", ""), i.get("dimension", "")),
                i.get("description", ""),
                i.get("location", ""),
                i.get("suggestion", ""),
            ]
            for i in issues
        ]
        sections.append("## 问题清单（按优先级排序）\n\n" + markdown_table(
            ["优先级", "维度", "问题描述", "简历位置", "修改建议"], issue_rows
        ))

    sections.append("""## 整体评价骨架

**亮点（2-3 条）**：
- （从六维度亮点中挑真实存在的优势，语气积极正面）

**核心改进（2-3 条）**：
- （提炼最重要的 2-3 个改进方向，优先级为"高"的问题）

**综合评语（1-2 句）**：
- （客观评价整体水平，不过度夸奖也不打击）

**岗位匹配度（1 句）**：
- （基于技术栈和经历，评估与目标岗位的匹配程度）
""")

    return "\n\n".join(sections)


def main(argv: list[str] | None = None) -> int:
    """CLI 入口函数。

    入参：argv  命令行参数列表（None 时读 sys.argv）
    出参：退出码（0 成功，1 失败）
    核心逻辑：解析 --input/--stdin/--output，调 compute_resume_score + render_resume_markdown，
             写入 reports/resume_review_{timestamp}.md。
    """
    parser = argparse.ArgumentParser(description="简历六维度加权评分")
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
    result = compute_resume_score(input_data)
    md = render_resume_markdown(result)

    if args.output:
        out_path = Path(args.output)
    else:
        out_dir = ensure_reports_dir()
        out_path = out_dir / f"resume_review_{timestamp_slug()}.md"
    write_report_md(out_path, [md])
    print(f"报告已生成：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""
文件名：common.py
创建时间：2026-07-18
作者：interview-prep-tool contributors
功能描述：3 个 CLI 脚本共享的工具函数，包括标签归一化、维度校验、归一化评分、
         问题排序、评级分档、Markdown 报告输出、时间戳生成、reports 目录管理。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


def slugify(text: Any) -> str:
    """把任意文本归一化为小写横线连接的 slug。

    入参：text 任意值（会转 str）
    出参：归一化后的字符串（小写、横线连接、去除标点）
    核心逻辑：下划线/加号/斜杠/空格转横线，去除非字母数字中文，合并连续横线。
    """
    raw = str(text or "").strip().lower()
    raw = raw.replace("_", "-").replace("+", "-")
    raw = re.sub(r"[\s/]+", "-", raw)
    raw = re.sub(r"[^a-z0-9.#\-一-鿿]+", "", raw)
    raw = re.sub(r"-+", "-", raw).strip("-")
    return raw


def validate_dimensions(
    dimensions: list[dict[str, Any]],
    expected_names: tuple[str, ...],
    weights: dict[str, float],
) -> tuple[list[dict[str, Any]], list[str]]:
    """校验维度列表完整性 + score 范围。

    入参：
        dimensions   agent 填的维度列表，每项 {name, score, comment, highlights, weaknesses}
        expected_names 期望的维度名元组
        weights      维度名到权重的字典（保留参数，用于未来扩展，当前未使用）
    出参：(dimensions_normalized, warnings)
        dimensions_normalized  归一化后的维度列表（score 已 clamp 到 [0,100]）
        warnings     校验告警字符串列表（维度名不匹配、score 越界等）
    核心逻辑：
        1. 检查每个维度的 name 是否在 expected_names 里
        2. score 越界时 clamp 到 [0,100] 并加告警
        3. 列出"期望名 vs 实际名"帮助 agent 自查
    """
    warnings: list[str] = []
    actual_names = [d.get("name", "") for d in dimensions]
    unknown = [n for n in actual_names if n not in expected_names]
    if unknown:
        warnings.append(
            f"维度名不匹配：期望 {list(expected_names)}，实际含未知 {unknown}"
        )
    missing = [n for n in expected_names if n not in actual_names]
    if missing:
        warnings.append(f"缺失维度：{missing}（将按已有维度重归一化）")

    normalized: list[dict[str, Any]] = []
    for d in dimensions:
        name = d.get("name", "")
        score = d.get("score", 0)
        try:
            score_float = float(score)
        except (TypeError, ValueError):
            score_float = 0.0
            warnings.append(f"维度 {name} 的 score 非数字：{score}，按 0 处理")
        if score_float < 0 or score_float > 100:
            clamped = max(0.0, min(100.0, score_float))
            warnings.append(
                f"维度 {name} 的 score {score} 越界，已 clamp 到 {clamped}"
            )
            score_float = clamped
        normalized.append({**d, "score": score_float})
    return normalized, warnings


def renormalize_score(
    dimensions: list[dict[str, Any]],
    weights: dict[str, float],
) -> float:
    """按已有维度权重重归一化加权得分。

    入参：
        dimensions  已校验过的维度列表
        weights     维度名到权重字典
    出参：归一化到 0-100 的浮点得分
    核心逻辑：sum(score * weight) / sum(weights_present)，四舍五入到 2 位小数。
    """
    total_weight = 0.0
    weighted_sum = 0.0
    for d in dimensions:
        name = d.get("name", "")
        if name in weights:
            total_weight += weights[name]
            weighted_sum += float(d.get("score", 0)) * weights[name]
    if total_weight <= 0:
        return 0.0
    return round(weighted_sum / total_weight, 2)


def sort_issues_by_priority(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 high → medium → low 排序问题清单，同优先级保持原顺序。

    入参：issues  问题列表，每项 {description, priority}
    出参：排序后的新列表（不修改原列表）
    核心逻辑：用稳定排序按优先级权重 high=0/medium=1/low=2 排。
    """
    priority_order = {"high": 0, "medium": 1, "low": 2}
    return sorted(
        issues,
        key=lambda x: priority_order.get(str(x.get("priority", "low")).lower(), 3),
    )


def format_score_band(score: float, bands: list[tuple[float, float, str]]) -> str:
    """按分档表返回评级文案。

    入参：
        score   0-100 得分
        bands   分档列表，每项 (min_score, max_score, 描述)
    出参：命中的分档描述；都不命中返回 "未评级"
    核心逻辑：遍历 bands 找第一个 min_score <= score <= max_score 的分档。
    """
    for min_score, max_score, description in bands:
        if min_score <= score <= max_score:
            return description
    return "未评级"


def timestamp_slug() -> str:
    """返回 YYYYMMDD_HHMMSS 格式的时间戳字符串，用于文件名。"""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def ensure_reports_dir(base: str | Path = ".") -> Path:
    """确保 reports/ 目录存在，返回其 Path。

    入参：base 基目录路径（默认当前目录）
    出参：reports 目录的 Path 对象
    核心逻辑：os.makedirs(reports, exist_ok=True)
    """
    out = Path(base) / "reports"
    out.mkdir(parents=True, exist_ok=True)
    return out


def write_report_md(path: str | Path, sections: list[str]) -> Path:
    """把多个 Markdown 段落写入文件。

    入参：
        path     目标 .md 文件路径
        sections 段落字符串列表，每个元素是一段 Markdown 文本
    出参：写入完成的 Path
    核心逻辑：用空行连接所有段落，末尾加换行。
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    content = "\n\n".join(section.rstrip() for section in sections) + "\n"
    target.write_text(content, encoding="utf-8")
    return target


def load_json(path: str | Path) -> Any:
    """读取 JSON 文件并返回解析后的对象。

    入参：path JSON 文件路径
    出参：解析后的 Python 对象
    """
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_stdin() -> str:
    """从标准输入读取所有文本。

    出参：标准输入的完整文本
    """
    return sys.stdin.read()


def markdown_table(headers: list[str], rows: Iterable[Iterable[Any]]) -> str:
    """生成 Markdown 表格字符串。

    入参：
        headers  表头列表
        rows     行列表，每行是单元格值列表
    出参：Markdown 表格字符串
    核心逻辑：表头加分隔行加数据行，转义 | 和换行。
    """
    def cell(value: Any) -> str:
        text = "" if value is None else str(value)
        return text.replace("|", "\\|").replace("\n", "<br>")

    header = "| " + " | ".join(cell(item) for item in headers) + " |"
    divider = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(cell(item) for item in row) + " |" for row in rows]
    return "\n".join([header, divider, *body])


# 优先级英文 → 中文映射（agent 填 JSON 用英文 key，渲染报告时转中文）
PRIORITY_LABELS: dict[str, str] = {
    "high": "高",
    "medium": "中",
    "low": "低",
}

# 回答质量档位英文 → 中文映射
QUALITY_LABELS: dict[str, str] = {
    "excellent": "优秀",
    "adequate": "合格",
    "weak": "薄弱",
    "no_answer": "未答",
}


def label_priority(priority: str) -> str:
    """把优先级英文 key 转中文显示名，未知值原样返回。

    入参：priority  优先级英文 key（high/medium/low）
    出参：中文名（高/中/低），未知则原样返回
    核心逻辑：查 PRIORITY_LABELS，未命中返回原值。
    """
    return PRIORITY_LABELS.get(str(priority).lower(), str(priority))


def label_quality(quality: str) -> str:
    """把回答质量档位英文 key 转中文显示名，未知值原样返回。

    入参：quality  质量档位英文 key（excellent/adequate/weak/no_answer）
    出参：中文名（优秀/合格/薄弱/未答），未知则原样返回
    核心逻辑：查 QUALITY_LABELS，未命中返回原值。
    """
    return QUALITY_LABELS.get(str(quality).lower(), str(quality))

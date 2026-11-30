"""
文件名：progress_tracker.py
创建时间：2026-07-18
作者：interview-prep-tool contributors
功能描述：用户档案与进步追踪 CLI。维护 user_profile.json 记录历史会话，
         计算分数趋势，渲染进步曲线报告到 reports/progress_report_{timestamp}.md。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .common import (
    ensure_reports_dir,
    markdown_table,
    timestamp_slug,
    write_report_md,
)


USER_PROFILE_PATH = Path("user_profile.json")


def _fmt(value: Any) -> str:
    """格式化统计值，None 显示为 —。

    入参：value  任意统计值（可能是 int/float/None）
    出参：字符串，None 时返回 "—"
    核心逻辑：None → "—"，其他转字符串。
    """
    if value is None:
        return "—"
    return str(value)


def load_profile() -> dict[str, Any]:
    """加载用户档案，不存在则返回空骨架。

    出参：用户档案字典，含 created_at / target_position / history / stats
    核心逻辑：读 user_profile.json，不存在返回初始骨架。
    """
    if not USER_PROFILE_PATH.exists():
        return {
            "created_at": "",
            "target_position": "",
            "history": [],
            "stats": {},
        }
    return json.loads(USER_PROFILE_PATH.read_text(encoding="utf-8"))


def save_profile(profile: dict[str, Any]) -> None:
    """保存用户档案到 user_profile.json。

    入参：profile  用户档案字典
    核心逻辑：json.dump 写入文件，ensure_ascii=False 保留中文。
    """
    USER_PROFILE_PATH.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def compute_stats(history: list[dict[str, Any]]) -> dict[str, Any]:
    """从历史会话列表计算统计指标。

    入参：history  历史会话列表
    出参：统计字典，含 total_sessions / avg / latest / trend
    核心逻辑：
        1. 统计总会话数
        2. 计算简历/面试平均分和最新分
        3. 判断趋势（首次/上升/下降/稳定）
    """
    if not history:
        return {}

    total = len(history)
    resume_scores = [h["resume_score"] for h in history if h.get("resume_score") is not None]
    interview_scores = [h["interview_score"] for h in history if h.get("interview_score") is not None]

    avg_resume = round(sum(resume_scores) / len(resume_scores), 2) if resume_scores else None
    avg_interview = round(sum(interview_scores) / len(interview_scores), 2) if interview_scores else None
    latest_resume = resume_scores[-1] if resume_scores else None
    latest_interview = interview_scores[-1] if interview_scores else None

    # 趋势判断：至少 2 次才有趋势
    trend = "首次"
    if total >= 2 and interview_scores:
        diff = interview_scores[-1] - interview_scores[-2]
        if diff > 2:
            trend = "上升"
        elif diff < -2:
            trend = "下降"
        else:
            trend = "稳定"

    return {
        "total_sessions": total,
        "avg_resume_score": avg_resume,
        "avg_interview_score": avg_interview,
        "latest_resume_score": latest_resume,
        "latest_interview_score": latest_interview,
        "score_trend": trend,
    }


def update_profile(session: dict[str, Any]) -> dict[str, Any]:
    """用一次会话结果更新用户档案。

    入参：session  本次会话摘要，含 session_id / mode / scores / weaknesses
    出参：更新后的用户档案
    核心逻辑：
        1. load_profile 加载现有档案
        2. 追加 session 到 history
        3. compute_stats 重算统计
        4. save_profile 保存
    """
    profile = load_profile()
    if not profile["created_at"]:
        profile["created_at"] = session.get("timestamp", "")
    if not profile["target_position"]:
        profile["target_position"] = session.get("target_position", "")

    history = profile.get("history", [])
    # 去重：相同 session_id 不重复追加
    existing_ids = {h.get("session_id") for h in history}
    if session.get("session_id") not in existing_ids:
        history.append(session)
    profile["history"] = history

    profile["stats"] = compute_stats(history)
    save_profile(profile)
    return profile


def render_progress_markdown(profile: dict[str, Any]) -> str:
    """把用户档案渲染成进步曲线 Markdown 报告。

    入参：profile  用户档案
    出参：Markdown 字符串
    核心逻辑：拼装标题、统计概览、历史会话表、进步曲线描述。
    """
    target = profile.get("target_position", "未指定") or "未指定"
    history = profile.get("history", [])
    stats = profile.get("stats", {})

    sections: list[str] = ["# 进步追踪报告"]

    header_lines = [
        f"- 目标岗位：{target}",
        f"- 总会话数：{stats.get('total_sessions', 0)}",
        f"- 最新简历分：{_fmt(stats.get('latest_resume_score'))}",
        f"- 最新面试分：{_fmt(stats.get('latest_interview_score'))}",
        f"- 平均简历分：{_fmt(stats.get('avg_resume_score'))}",
        f"- 平均面试分：{_fmt(stats.get('avg_interview_score'))}",
        f"- 分数趋势：**{stats.get('score_trend', '—')}**",
    ]
    sections.append("\n".join(header_lines))

    if history:
        rows = []
        for h in history:
            rows.append([
                h.get("session_id", "—"),
                h.get("mode", "—"),
                h.get("timestamp", "—")[:10] if h.get("timestamp") else "—",
                str(h.get("resume_score")) if h.get("resume_score") is not None else "—",
                str(h.get("interview_score")) if h.get("interview_score") is not None else "—",
                str(h.get("total_turns", "—")),
            ])
        sections.append("## 历史会话\n\n" + markdown_table(
            ["会话ID", "模式", "日期", "简历分", "面试分", "总轮数"], rows
        ))

        # 进步曲线描述
        interview_scores = [h["interview_score"] for h in history if h.get("interview_score") is not None]
        if len(interview_scores) >= 2:
            curve_lines = ["## 进步曲线"]
            for i in range(1, len(interview_scores)):
                diff = round(interview_scores[i] - interview_scores[i-1], 2)
                arrow = "↑" if diff > 0 else ("↓" if diff < 0 else "→")
                curve_lines.append(f"- 第 {i} 次 → 第 {i+1} 次：{arrow} {abs(diff)} 分")
            sections.append("\n".join(curve_lines))

    sections.append("""## 下一步建议

（agent 根据 stats.trend 和历史弱项，给出 1-2 句具体建议）
""")

    return "\n\n".join(sections)


def main_update(argv: list[str] | None = None) -> int:
    """ipt-progress-update CLI 入口。

    入参：argv  命令行参数
    出参：退出码
    核心逻辑：读 session_summary.json → update_profile → 打印确认。
    """
    parser = argparse.ArgumentParser(description="更新用户档案")
    parser.add_argument("--input", "-i", required=True, help="会话摘要 JSON 文件路径")
    args = parser.parse_args(argv)

    session = json.loads(Path(args.input).read_text(encoding="utf-8"))
    profile = update_profile(session)
    print(f"用户档案已更新：{USER_PROFILE_PATH}")
    print(f"总会话数：{profile['stats'].get('total_sessions', 0)}")
    print(f"分数趋势：{profile['stats'].get('score_trend', '—')}")
    return 0


def main_report(argv: list[str] | None = None) -> int:
    """ipt-progress-report CLI 入口。

    入参：argv  命令行参数
    出参：退出码
    核心逻辑：load_profile → render_progress_markdown → 写报告。
    """
    parser = argparse.ArgumentParser(description="生成进步追踪报告")
    parser.add_argument("--output", "-o", help="输出文件路径（缺省自动命名）")
    args = parser.parse_args(argv)

    profile = load_profile()
    if not profile.get("history"):
        print("暂无历史会话，无法生成进步报告。请先完成至少一次面试。")
        return 1

    md = render_progress_markdown(profile)
    if args.output:
        out_path = Path(args.output)
    else:
        out_dir = ensure_reports_dir()
        out_path = out_dir / f"progress_report_{timestamp_slug()}.md"
    write_report_md(out_path, [md])
    print(f"报告已生成：{out_path}")
    return 0


if __name__ == "__main__":
    import sys
    # 支持 python -m interview_prep_tool.progress_tracker update/report
    if len(sys.argv) >= 2 and sys.argv[1] in ("update", "report"):
        sub = sys.argv[1]
        sys.argv = [sys.argv[0]] + sys.argv[2:]
        raise SystemExit(main_update() if sub == "update" else main_report())
    raise SystemExit(main_report())

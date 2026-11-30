"""
文件名：mistake_book.py
创建时间：2026-07-18
作者：interview-prep-tool contributors
功能描述：错题本管理 CLI。从面试评分输入提取 weak/no_answer 题目沉淀成错题本，
         支持重考后更新掌握状态，渲染错题本报告到 reports/mistake_book_{timestamp}.md。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .common import (
    ensure_reports_dir,
    label_quality,
    markdown_table,
    timestamp_slug,
    write_report_md,
)


MISTAKE_BOOK_PATH = Path("mistake_book.json")

# 需要沉淀到错题本的质量档位
MISTAKE_QUALITIES = {"weak", "no_answer"}


def load_mistake_book() -> dict[str, Any]:
    """加载错题本，不存在则返回空骨架。

    出参：错题本字典，含 updated_at / mistakes
    核心逻辑：读 mistake_book.json，不存在返回初始骨架。
    """
    if not MISTAKE_BOOK_PATH.exists():
        return {
            "updated_at": "",
            "mistakes": [],
        }
    return json.loads(MISTAKE_BOOK_PATH.read_text(encoding="utf-8"))


def save_mistake_book(book: dict[str, Any]) -> None:
    """保存错题本到 mistake_book.json。

    入参：book  错题本字典
    核心逻辑：json.dump 写入文件，ensure_ascii=False 保留中文。
    """
    MISTAKE_BOOK_PATH.write_text(
        json.dumps(book, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _find_mistake_by_question(mistakes: list[dict[str, Any]], question: str) -> dict[str, Any] | None:
    """按 question 字段查找已有错题。

    入参：
        mistakes  错题列表
        question  题干
    出参：找到的错题字典或 None
    核心逻辑：精确匹配 question 字段。
    """
    for m in mistakes:
        if m.get("question") == question:
            return m
    return None


def add_mistakes_from_interview(
    interview_input: dict[str, Any],
    session_id: str,
) -> list[dict[str, Any]]:
    """从面试评分输入提取 weak/no_answer 题目，追加到错题本。

    入参：
        interview_input  agent 填的面试输入，含 question_feedback
        session_id       本次会话 ID
    出参：本次新增的错题列表
    核心逻辑：
        1. 遍历 question_feedback
        2. quality 为 weak/no_answer 的沉淀为错题
        3. 已存在的题（按 question 匹配）更新 last_weak_session 和 review_status
        4. 新题追加到 mistakes
    """
    book = load_mistake_book()
    mistakes = book.get("mistakes", [])
    new_added: list[dict[str, Any]] = []

    feedback_list = interview_input.get("question_feedback", []) or []
    timestamp = interview_input.get("timestamp", session_id)

    for fb in feedback_list:
        quality = fb.get("quality", "")
        if quality not in MISTAKE_QUALITIES:
            continue

        question = fb.get("question", "")
        existing = _find_mistake_by_question(mistakes, question)

        if existing:
            # 已有错题，更新最近薄弱时间和状态
            existing["last_weak_session"] = session_id
            existing["last_weak_quality"] = quality
            # 如果之前已掌握，重新标记为仍薄弱
            if existing.get("review_status") == "已掌握":
                existing["review_status"] = "仍薄弱"
        else:
            # 新错题
            mistake = {
                "question": question,
                "quality": quality,
                "first_session_id": session_id,
                "last_weak_session": session_id,
                "last_weak_quality": quality,
                "missed_points": fb.get("missed_points", []) or [],
                "reference_answer": fb.get("reference_answer", []) or [],
                "improvement_suggestion": fb.get("improvement_suggestion", ""),
                "last_reviewed": "",
                "review_status": "未重考",
                "review_count": 0,
            }
            mistakes.append(mistake)
            new_added.append(mistake)

    book["mistakes"] = mistakes
    book["updated_at"] = timestamp
    save_mistake_book(book)
    return new_added


def update_mistakes_from_reask(
    reask_input: dict[str, Any],
    session_id: str,
) -> dict[str, str]:
    """根据重考结果更新错题本的 review_status。

    入参：
        reask_input  重考输入，含 question_feedback
        session_id   重考会话 ID
    出参：{question: new_status} 映射
    核心逻辑：
        1. 遍历重考的 question_feedback
        2. 按题干找到错题本中的错题
        3. 根据重考 quality 更新 review_status：
           - excellent/adequate → "已掌握"
           - weak/no_answer → "仍薄弱"，review_count +1
        4. 更新 last_reviewed 时间戳
    """
    book = load_mistake_book()
    mistakes = book.get("mistakes", [])
    updates: dict[str, str] = {}
    timestamp = reask_input.get("timestamp", session_id)

    feedback_list = reask_input.get("question_feedback", []) or []
    for fb in feedback_list:
        question = fb.get("question", "")
        quality = fb.get("quality", "")
        existing = _find_mistake_by_question(mistakes, question)

        if not existing:
            continue

        if quality in ("excellent", "adequate"):
            existing["review_status"] = "已掌握"
        elif quality in ("weak", "no_answer"):
            existing["review_status"] = "仍薄弱"
            existing["review_count"] = int(existing.get("review_count", 0)) + 1

        existing["last_reviewed"] = timestamp
        updates[question] = existing["review_status"]

    book["mistakes"] = mistakes
    book["updated_at"] = timestamp
    save_mistake_book(book)
    return updates


def render_mistake_book_markdown(book: dict[str, Any]) -> str:
    """把错题本渲染成 Markdown 报告。

    入参：book  错题本字典
    出参：Markdown 字符串
    核心逻辑：拼装标题、统计概览、错题列表表。
    """
    mistakes = book.get("mistakes", [])

    sections: list[str] = ["# 错题本"]

    # 统计
    total = len(mistakes)
    not_reviewed = sum(1 for m in mistakes if m.get("review_status") == "未重考")
    still_weak = sum(1 for m in mistakes if m.get("review_status") == "仍薄弱")
    mastered = sum(1 for m in mistakes if m.get("review_status") == "已掌握")

    header_lines = [
        f"- 错题总数：{total}",
        f"- 未重考：{not_reviewed}",
        f"- 仍薄弱：{still_weak}",
        f"- 已掌握：{mastered}",
        f"- 最近更新：{book.get('updated_at', '—') or '—'}",
    ]
    sections.append("\n".join(header_lines))

    if mistakes:
        rows = []
        for idx, m in enumerate(mistakes, 1):
            rows.append([
                str(idx),
                m.get("question", "")[:40] + ("..." if len(m.get("question", "")) > 40 else ""),
                label_quality(m.get("quality", "")),
                m.get("review_status", "—"),
                str(m.get("review_count", 0)),
                m.get("last_reviewed", "—")[:10] if m.get("last_reviewed") else "—",
            ])
        sections.append("## 错题清单\n\n" + markdown_table(
            ["序号", "题干", "最近质量", "重考状态", "重考次数", "最近重考"], rows
        ))

        # 优先重考建议
        priority_mistakes = [
            m for m in mistakes
            if m.get("review_status") in ("未重考", "仍薄弱")
        ]
        if priority_mistakes:
            suggest_lines = ["## 建议优先重考（未重考或仍薄弱）"]
            for m in priority_mistakes[:5]:
                suggest_lines.append(f"- {m.get('question', '')}")
            sections.append("\n".join(suggest_lines))

    sections.append("""## 下一步建议

（agent 根据错题数量和重考状态，建议进入 Mode D 重考或继续系统学习）
""")

    return "\n\n".join(sections)


def main_update(argv: list[str] | None = None) -> int:
    """ipt-mistake-book-update CLI 入口。

    入参：argv  命令行参数
    出参：退出码
    核心逻辑：读 interview/reask 输入 → 按 session-type 调对应更新函数 → 打印确认。
    """
    parser = argparse.ArgumentParser(description="更新错题本")
    parser.add_argument("--input", "-i", required=True, help="面试/重考输入 JSON 文件路径")
    parser.add_argument("--session-id", default="", help="会话 ID（缺省用时间戳）")
    parser.add_argument("--session-type", default="interview", choices=["interview", "reask"],
                        help="会话类型：interview（首次面试）/ reask（重考）")
    args = parser.parse_args(argv)

    input_data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    session_id = args.session_id or timestamp_slug()

    if args.session_type == "interview":
        added = add_mistakes_from_interview(input_data, session_id)
        print(f"错题本已更新：{MISTAKE_BOOK_PATH}")
        print(f"本次新增错题：{len(added)} 道")
    else:
        updates = update_mistakes_from_reask(input_data, session_id)
        print(f"错题本已更新：{MISTAKE_BOOK_PATH}")
        print(f"本次重考更新：{len(updates)} 道")
        for q, s in updates.items():
            print(f"  - {q[:30]}... → {s}")
    return 0


def main_show(argv: list[str] | None = None) -> int:
    """ipt-mistake-book-show CLI 入口。

    入参：argv  命令行参数
    出参：退出码
    核心逻辑：load_mistake_book → render_mistake_book_markdown → 写报告。
    """
    parser = argparse.ArgumentParser(description="生成错题本报告")
    parser.add_argument("--output", "-o", help="输出文件路径（缺省自动命名）")
    args = parser.parse_args(argv)

    book = load_mistake_book()
    if not book.get("mistakes"):
        print("错题本为空。请先完成至少一次面试产生错题。")
        return 1

    md = render_mistake_book_markdown(book)
    if args.output:
        out_path = Path(args.output)
    else:
        out_dir = ensure_reports_dir()
        out_path = out_dir / f"mistake_book_{timestamp_slug()}.md"
    write_report_md(out_path, [md])
    print(f"报告已生成：{out_path}")
    return 0


if __name__ == "__main__":
    import sys
    # 支持 python -m interview_prep_tool.mistake_book update/show
    if len(sys.argv) >= 2 and sys.argv[1] in ("update", "show"):
        sub = sys.argv[1]
        sys.argv = [sys.argv[0]] + sys.argv[2:]
        raise SystemExit(main_update() if sub == "update" else main_show())
    raise SystemExit(main_show())

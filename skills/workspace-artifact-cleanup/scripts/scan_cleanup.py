#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨平台扫描工作区一次性产物。只读，不删除、不移动。

用法：
  python scan_cleanup.py --root <工作区根目录>
  WS=<工作区根目录> python scan_cleanup.py
  python scan_cleanup.py --root <工作区根目录> --all --json

输出三档：
  CANDIDATE  明确符合一次性产物特征，可进入隔离
  REVIEW     疑似但可能含内容型文件/在用文件/嵌套 git 仓库，必须人工确认
  KEEP       默认不列出（--all 时列出）
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

CONTENT_EXT = {".md", ".html", ".htm", ".svg", ".png", ".jpg", ".jpeg", ".pdf"}
CAND_DIR = [
    re.compile(r"^_verify-"),
    re.compile(r"^_probe-"),
    re.compile(r"^_diag$"),
    re.compile(r"^_tmp$"),
    re.compile(r"^\.tmp-"),
    re.compile(r"backup", re.I),
]
CAND_FILE = [
    re.compile(r"^commit-msg-.*\.txt$", re.I),
    re.compile(r"^pr-desc-.*\.txt$", re.I),
    re.compile(r"^_review-.*\.diff$", re.I),
    re.compile(r"^tc_.*\.json$", re.I),
    re.compile(r"^analyze.*\.cjs$", re.I),
    re.compile(r"^probe_.*\.mjs$", re.I),
    re.compile(r".*\.(tmp|bak)$", re.I),
]


def size_of(path):
    if os.path.isfile(path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def has_content_file(path):
    for _, _, files in os.walk(path, followlinks=False):
        if any(os.path.splitext(f)[1].lower() in CONTENT_EXT for f in files):
            return True
    return False


def has_git(path):
    return os.path.isdir(os.path.join(path, ".git"))


def classify(name, path):
    is_dir = os.path.isdir(path)
    if is_dir:
        if name.startswith("_cleanup-trash-"):
            return "REVIEW", "隔离目录本身，确认是否还有待还原内容"
        if name.startswith("_verify-"):
            return "REVIEW", "验证目录可能在用，删除前逐项确认"
        if any(p.search(name) for p in CAND_DIR):
            if has_git(path):
                return "REVIEW", "目录内含 .git，需确认远端是否可复得"
            if has_content_file(path):
                return "REVIEW", "目录内含 md/html/svg 等内容型文件"
            return "CANDIDATE", "一次性目录特征"
        return "KEEP", ""
    if any(p.search(name) for p in CAND_FILE):
        return "CANDIDATE", "一次性文件特征"
    return "KEEP", ""


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f}{unit}" if unit != "B" else f"{n}B"
        n /= 1024.0
    return f"{n:.1f}GB"


def main():
    ap = argparse.ArgumentParser(description="扫描工作区一次性产物（只读，不删除）")
    ap.add_argument("--root", default=os.environ.get("WS", ""),
                    help="工作区根目录；缺省读 WS 环境变量")
    ap.add_argument("--all", action="store_true", help="同时列出 KEEP 项")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    root = os.path.abspath(args.root) if args.root else ""
    if not root:
        print("错误：未设置工作区根目录。请设置 WS 环境变量，或传 --root <目录>。", file=sys.stderr)
        print(r'示例：python scan_cleanup.py --root "D:\work\my-project"', file=sys.stderr)
        return 2
    if not os.path.isdir(root):
        print(f"错误：目录不存在：{root}", file=sys.stderr)
        return 2

    rows = []
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        cls, reason = classify(name, path)
        if cls == "KEEP" and not args.all:
            continue
        try:
            st = os.stat(path, follow_symlinks=False)
        except OSError:
            continue
        rows.append({
            "name": name,
            "type": "DIR" if os.path.isdir(path) else "FILE",
            "class": cls,
            "reason": reason,
            "size": size_of(path),
            "size_human": human(size_of(path)),
            "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
        })

    if args.json:
        print(json.dumps({"root": root, "dry_run": True, "rows": rows},
                         ensure_ascii=False, indent=2))
        return 0

    print(f"工作区: {root}")
    print("模式  : DRY-RUN（只扫描，不删除、不移动）")
    print(f"{'类别':<10}{'类型':<6}{'大小':>9}  {'修改时间':<17}名称 / 理由")
    print("-" * 96)
    for r in rows:
        print(f"{r['class']:<10}{r['type']:<6}{r['size_human']:>9}  "
              f"{r['mtime']:<17}{r['name']}  {r['reason']}")
    cand = sum(1 for r in rows if r["class"] == "CANDIDATE")
    review = sum(1 for r in rows if r["class"] == "REVIEW")
    print("-" * 96)
    print(f"汇总：CANDIDATE {cand} 项，REVIEW {review} 项。下一步只处理列表，禁止通配删除。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

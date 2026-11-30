#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""项目表达教练 · 跨会话缺口台账

台账默认存放在 `~/.local/share/project-expression-coach/ledger.json`，跨会话持久化；
可用环境变量 `PROJECT_EXPRESSION_LEDGER` 指定完整路径，或 `SKILL_DATA_DIR` 改数据根目录。

用法:
    python ledger.py summary                          # 开场：列出所有未闭合缺口
    python ledger.py list [--status open|closed|all]  # 列出台账
    python ledger.py add --project P --feature F --gap "..." [--type understanding]
    python ledger.py close --id G003 [--note "..."]
    python ledger.py touch --id G003 [--note "..."]
    python ledger.py reopen --id G003
    python ledger.py path                             # 打印台账文件路径

type 取值: understanding | expression | fact
status 取值: open | closed
"""

import argparse
import json
import os
import sys
from datetime import datetime

_DEFAULT_DIR = os.path.join(os.path.expanduser("~"), ".local", "share", "project-expression-coach")
LEDGER_PATH = os.environ.get("PROJECT_EXPRESSION_LEDGER") or os.path.join(
    os.environ.get("SKILL_DATA_DIR") or _DEFAULT_DIR, "ledger.json"
)
LEDGER_DIR = os.path.dirname(LEDGER_PATH)

VALID_TYPES = ("understanding", "expression", "fact")
TYPE_LABEL = {
    "understanding": "理解缺口",
    "expression": "表达缺口",
    "fact": "事实待核实",
}
STATUS_LABEL = {"open": "未闭合", "closed": "已闭合"}


# ---------------------------------------------------------------- 存储层

def _empty_ledger():
    return {"version": 1, "next_id": 1, "entries": []}


def load():
    if not os.path.exists(LEDGER_PATH):
        return _empty_ledger()
    try:
        with open(LEDGER_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError) as e:
        print("[warn] 台账文件损坏或无法读取: %s" % e, file=sys.stderr)
        print("[warn] 已回退为空台账，原文件未被覆盖。", file=sys.stderr)
        return _empty_ledger()
    if not isinstance(data, dict) or "entries" not in data:
        print("[warn] 台账结构异常，已回退为空台账。", file=sys.stderr)
        return _empty_ledger()
    data.setdefault("next_id", len(data["entries"]) + 1)
    return data


def save(data):
    os.makedirs(LEDGER_DIR, exist_ok=True)
    tmp = LEDGER_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, LEDGER_PATH)


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def find(entries, gid):
    gid = gid.strip().upper()
    if not gid.startswith("G"):
        gid = "G" + gid.lstrip("G")
    for e in entries:
        if e["id"] == gid:
            return e
    return None


# ---------------------------------------------------------------- 展示层

def fmt_entry(e, verbose=False):
    label = TYPE_LABEL.get(e.get("type", ""), e.get("type", "?"))
    status = STATUS_LABEL.get(e.get("status", "open"), e.get("status", "?"))
    lines = [
        "%s [%s][%s] %s / %s" % (e["id"], status, label, e.get("project", "?"), e.get("feature", "?")),
        "    缺口: %s" % e.get("gap", ""),
    ]
    if e.get("occurrences", 1) > 1:
        lines.append("    重复出现: %d 次" % e["occurrences"])
    if verbose:
        lines.append("    建立: %s   最近更新: %s" % (e.get("created", "?"), e.get("updated", "?")))
        if e.get("notes"):
            for n in e["notes"]:
                lines.append("    备注[%s]: %s" % (n.get("at", "?"), n.get("text", "")))
    return "\n".join(lines)


def cmd_summary(args):
    data = load()
    open_entries = [e for e in data["entries"] if e.get("status") == "open"]
    if not open_entries:
        print("台账为空或所有缺口均已闭合。本次可以从头开始。")
        return 0
    print("未闭合缺口共 %d 条，请逐条问用户本次是否处理：" % len(open_entries))
    print()
    for e in open_entries:
        print(fmt_entry(e, verbose=True))
        print()
    return 0


def cmd_list(args):
    data = load()
    status = args.status
    entries = data["entries"]
    if status != "all":
        entries = [e for e in entries if e.get("status", "open") == status]
    if not entries:
        print("无匹配条目（status=%s）。" % status)
        return 0
    for e in entries:
        print(fmt_entry(e, verbose=args.verbose))
        print()
    print("共 %d 条。" % len(entries))
    return 0


def cmd_add(args):
    data = load()
    gid = "G%03d" % data["next_id"]
    data["next_id"] += 1
    entry = {
        "id": gid,
        "project": args.project,
        "feature": args.feature,
        "gap": args.gap,
        "type": args.type,
        "status": "open",
        "created": now(),
        "updated": now(),
        "occurrences": 1,
        "notes": [],
    }
    data["entries"].append(entry)
    save(data)
    print("已记录 %s: %s / %s —— %s" % (gid, args.project, args.feature, args.gap))
    return 0


def cmd_close(args):
    data = load()
    e = find(data["entries"], args.id)
    if not e:
        print("[error] 找不到条目 %s" % args.id, file=sys.stderr)
        return 1
    e["status"] = "closed"
    e["updated"] = now()
    e["closed_at"] = now()
    if args.note:
        e.setdefault("notes", []).append({"at": now(), "text": args.note})
    save(data)
    print("已闭合 %s: %s" % (e["id"], e.get("gap", "")))
    if args.note:
        print("  依据: %s" % args.note)
    return 0


def cmd_touch(args):
    data = load()
    e = find(data["entries"], args.id)
    if not e:
        print("[error] 找不到条目 %s" % args.id, file=sys.stderr)
        return 1
    e["occurrences"] = e.get("occurrences", 1) + 1
    e["updated"] = now()
    e["status"] = "open"
    if args.note:
        e.setdefault("notes", []).append({"at": now(), "text": args.note})
    save(data)
    print("已更新 %s（本次会话再次出现，累计 %d 次）: %s" % (e["id"], e["occurrences"], e.get("gap", "")))
    return 0


def cmd_reopen(args):
    data = load()
    e = find(data["entries"], args.id)
    if not e:
        print("[error] 找不到条目 %s" % args.id, file=sys.stderr)
        return 1
    e["status"] = "open"
    e["updated"] = now()
    if args.note:
        e.setdefault("notes", []).append({"at": now(), "text": args.note})
    save(data)
    print("已重新打开 %s: %s" % (e["id"], e.get("gap", "")))
    return 0


def cmd_path(args):
    print(LEDGER_PATH)
    return 0


# ---------------------------------------------------------------- 入口

def main(argv=None):
    p = argparse.ArgumentParser(
        prog="ledger.py",
        description="项目表达教练 · 跨会话缺口台账",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = p.add_subparsers(dest="cmd")

    sp = sub.add_parser("summary", help="列出所有未闭合缺口（开场用）")
    sp.set_defaults(func=cmd_summary)

    sp = sub.add_parser("list", help="列出台账")
    sp.add_argument("--status", choices=("open", "closed", "all"), default="open")
    sp.add_argument("--verbose", "-v", action="store_true")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("add", help="新增缺口")
    sp.add_argument("--project", required=True)
    sp.add_argument("--feature", required=True)
    sp.add_argument("--gap", required=True, help="缺口的具体描述，写用户答不上来的那个点")
    sp.add_argument("--type", choices=VALID_TYPES, default="understanding")
    sp.set_defaults(func=cmd_add)

    sp = sub.add_parser("close", help="闭合缺口")
    sp.add_argument("--id", required=True)
    sp.add_argument("--note", help="闭合依据：用户现在能说出什么了")
    sp.set_defaults(func=cmd_close)

    sp = sub.add_parser("touch", help="标记缺口本次会话再次出现")
    sp.add_argument("--id", required=True)
    sp.add_argument("--note")
    sp.set_defaults(func=cmd_touch)

    sp = sub.add_parser("reopen", help="重新打开已闭合缺口")
    sp.add_argument("--id", required=True)
    sp.add_argument("--note")
    sp.set_defaults(func=cmd_reopen)

    sp = sub.add_parser("path", help="打印台账文件路径")
    sp.set_defaults(func=cmd_path)

    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

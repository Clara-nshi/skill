#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码注释「AI 痕迹」审计 —— 见同目录 SKILL.md。

用法:
  python comment-audit.py --repo D:\\path\\to\\repo \\
      --author "you@example.com" --ext .py,.go,.ts,.tsx

支持的注释前缀：// /* * # -- ; % <!-- rem ' ；覆盖 Go/TS/Python/SQL/HTML/VB 等常见形态。
"""
import argparse
import os
import re
import subprocess
import sys
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 「AI 思考过程」候选特征词（解释性 / 推理连接词）
AI_WORDS = ["为什么", "因为", "所以", "注意", "这里", "我们", "背景", "原因", "意图",
            "约定", "前提", "否则", "这样", "从而", "意味着", "本质", "口径", "判据",
            "语义", "边界", "刻意", "过满", "话术", "值得", "必须", "而是",
            # 英文对应
            "however", "because", "therefore", "note that", "we ", "deliberately"]
META = ["本轮", "这一期", "本期", "原文写", "退化成", "下一个客户", "自相矛盾",
        "决定不再", "推迟到", "步骤 1", "步骤1", "话术", "PR ", "review", "评审"]
# 「只有我自己见过的东西」—— 读注释的人必须看过我的排期或文档才看得懂，等于噪声。
# 可在命令行用 --ban 追加（逗号分隔）。
BAN = ["方案", "设计文档", "需求文档", "排期", "步骤 ", "阶段 ", "里程碑", "如设计所述",
       "P0-", "P1-", "P2-", "P0B", "P1a", "P1c", "本轮", "这一期", "本期", "当初", "我实测"]
DECOR = re.compile(r"(\*\*|⇒|→|──|⚠|🔴|✅|❌)")


def sh(*args):
    p = subprocess.run(list(args), capture_output=True)
    return p.stdout.decode("utf-8", errors="replace")


def git(repo, *args):
    return sh("git", "-C", repo, *args)


class Audited:
    def __init__(self, repo, authors, exts):
        self.repo = repo
        self.authors = authors
        self.exts = exts
        self._blame = {}
        self.category = {}      # file -> "NEW"(目标作者新建) / "MOD"

    # ------------------------------------------------------------------ files
    def files(self):
        out = git(self.repo, "log", "--all", "--no-merges", "--name-only",
                  "--format=", "--", *[f"*{e}" for e in self.exts])
        return sorted({f for f in out.split("\n") if f.strip() and
                       any(f.strip().endswith(e) for e in self.exts)})

    def blame(self, path):
        if path in self._blame:
            return self._blame[path]
        out = git(self.repo, "blame", "--line-porcelain", "--", path)
        res, ln = {}, 0
        for line in out.split("\n"):
            if line.startswith("\t"):
                ln += 1
                continue
            if line.startswith("author-mail "):
                res[ln + 1] = line[12:].strip().strip("<>")
        self._blame[path] = res
        return res

    def first_author(self, path):
        out = git(self.repo, "log", "--diff-filter=A", "--format=%ae", "--", path)
        ls = [x for x in out.strip().split("\n") if x]
        return ls[-1] if ls else ""

    def read(self, path):
        p = os.path.join(self.repo, path.replace("/", os.sep))
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8", errors="replace") as fh:
            return fh.read().replace("\r\n", "\n").split("\n")

    def mine(self, path):
        return path in self.category

    def label(self, path):
        return self.category.get(path, "?")


COMMENT_PREFIXES = ("//", "/*", "*", "#", "--", ";", "%", "<!--", "rem ", "'")


def is_comment(s):
    st = s.strip()
    return st.startswith(COMMENT_PREFIXES) or st.lower().startswith("rem ")


# ============================================================ 块 A 包注释长度
def block_a(a):
    rows = []
    for f in a.files():
        src = a.read(f)
        if not src:
            continue
        pi = next((i for i, l in enumerate(src)
                   if re.match(r"^\s*package\s+\w+", l)), None)
        if pi is None or pi == 0:
            continue
        j, n = pi - 1, 0
        while j >= 0 and src[j].strip().startswith(("//", "/*", "*")):
            n += 1
            j -= 1
        if not n:
            continue
        bl = a.blame(f)
        owner = bl.get(j + 2) or bl.get(j + 1)
        rows.append((n, "TARGET" if owner in a.authors else "other", f))
    print("\n" + "=" * 78)
    print("A. 包注释长度（改包前最先被打开的地方，最直观）")
    print("=" * 78)
    for tag, name in (("TARGET", "目标作者"), ("other", "其他作者")):
        g = sorted(x[0] for x in rows if x[1] == tag)
        if not g:
            continue
        print(f"  {name:8} 文件 {len(g):3} 个 | 中位数 {g[len(g)//2]:3} 行 | "
              f"均值 {sum(g)/len(g):5.1f} 行 | 最长 {g[-1]:3} 行")
    tgt = sorted([x for x in rows if x[1] == "TARGET"], reverse=True)
    if tgt:
        print("  -- 目标作者最长 10 个 --")
        for n, _, f in tgt[:10]:
            print(f"     {n:4} 行  {f}")
    oth = sorted([x for x in rows if x[1] == "other"], reverse=True)
    if oth:
        print("  -- 其他作者最长 5 个（对照组）--")
        for n, _, f in oth[:5]:
            print(f"     {n:4} 行  {f}")


# ================================================= B/C/D/E 单文件一遍扫完
def scan(a):
    stats = defaultdict(lambda: defaultdict(
        lambda: {"add": 0, "cmt": 0, "chars": 0, "rat": 0, "meta": 0,
                 "decor": 0, "code": 0, "blocks": []}))
    ban = defaultdict(list)          # 词 -> [(file, line, 原文)]
    for f in a.files():
        src = a.read(f)
        if not src:
            continue
        bl = a.blame(f)
        if a.first_author(f) in a.authors:
            cat = "NEW"
        elif any(v in a.authors for v in bl.values()):
            cat = "MOD"
        else:
            continue
        a.category[f] = cat
        tgt_side = cat
        other_side = "other"
        for i, raw in enumerate(src, 1):
            s = raw.strip()
            if not s:
                continue
            owner = bl.get(i)
            mine = owner in a.authors
            st = stats[tgt_side][f] if mine else stats["other"]["__all__"]
            if is_comment(s):
                st["cmt"] += 1
                st["chars"] += len(s)
                if any(w in s.lower() for w in AI_WORDS if w.islower()) or \
                   any(w in s for w in AI_WORDS if not w.islower()):
                    st["rat"] += 1
                if any(w in s for w in META):
                    st["meta"] += 1
                if DECOR.search(s):
                    st["decor"] += 1
                if mine:
                    for w in BAN:
                        if w in s:
                            ban[w].append((f, i, s))
            else:
                st["code"] += 1
        # 注释块打分（仅目标作者）
        i = 0
        while i < len(src):
            if not is_comment(src[i].strip()):
                i += 1
                continue
            s = i
            buf = []
            while i < len(src) and is_comment(src[i].strip()):
                buf.append(src[i].strip())
                i += 1
            if i - s < 2 or not all(bl.get(x) in a.authors for x in range(s + 1, i + 1)):
                continue
            txt = " ".join(buf)
            sc = (sum(2 for w in AI_WORDS if w in txt)
                  + sum(4 for w in META if w in txt)
                  + len(DECOR.findall(txt)) * 2
                  + max(0, len(buf) - 2) * 3)
            stats[cat][f]["blocks"].append((sc, s + 1, i, len(buf), txt[:200]))
    return stats, ban


def block_b(stats):
    print("\n" + "=" * 78)
    print("B. 注释密度（注释行 / 新增行）")
    print("=" * 78)
    print(f"  {'buckets':14} {'注释行':>7} {'代码行':>7} {'注释占比':>8} "
          f"{'平均行长':>8} {'解释性词':>8} {'元叙述':>7} {'装饰符':>7}")
    for k in ("NEW", "MOD", "other"):
        agg = {"cmt": 0, "code": 0, "chars": 0, "rat": 0, "meta": 0, "decor": 0}
        for f, st in stats.get(k, {}).items():
            for kk in agg:
                agg[kk] += st[kk]
        if not agg["cmt"] and not agg["code"]:
            continue
        name = {"NEW": "新文件(目标)", "MOD": "改老文件(目标)", "other": "其他作者"}[k]
        if agg["cmt"]:
            n = agg["cmt"] + agg["code"]
            print(f"  {name:14} {agg['cmt']:7} {agg['code']:7} "
                  f"{agg['cmt']/max(n,1)*100:7.1f}% {agg['chars']/agg['cmt']:8.1f} "
                  f"{agg['rat']/agg['cmt']*100:7.1f}% {agg['meta']/agg['cmt']*100:6.1f}% "
                  f"{agg['decor']/agg['cmt']*100:6.1f}%")
        else:
            # 作者名下没有注释：仍要显示代码行数，避免「表是空的」被误读成脚本没跑
            print(f"  {name:14} {0:7} {agg['code']:7} {0.0:7.1f}% {'-':>8} "
                  f"{'-':>8} {'-':>7} {'-':>7}")


def block_c(stats):
    print("\n" + "=" * 78)
    print("C. 文件级排行（注释占比）—— 找出「注释比代码还多」的文件")
    print("=" * 78)
    rows = []
    for cat in ("NEW", "MOD"):
        for f, st in stats.get(cat, {}).items():
            tot = st["cmt"] + st["code"]
            if tot < 40:
                continue        # 分母太小会得出「85%」这类误导数字
            rows.append((st["cmt"] / tot * 100, cat, f, st["cmt"], st["code"]))
    print(f"  {'file':56} {'注释':>5} {'代码':>5} {'占比':>7} {'类别':>5}")
    for r, cat, f, c, k in sorted(rows, reverse=True)[:20]:
        print(f"  {f[:55]:56} {c:5} {k:5} {r:6.1f}% {cat:>5}")
    print("  注：占比只看「你名下的行」，MOD 类文件若你只贡献了少量行，"
          "占比会被放大 —— 以行数绝对值判断优先级。")


def block_d(stats):
    print("\n" + "=" * 78)
    print("D. 可疑注释块清单（按痕迹强度打分）")
    print("=" * 78)
    rows = []
    for cat in ("NEW", "MOD"):
        for f, st in stats.get(cat, {}).items():
            for sc, a, b, n, txt in st["blocks"]:
                rows.append((sc, f, a, b, n, txt))
    print(f"  共 {len(rows)} 个（连续 ≥2 行且整段属于目标作者）")
    for sc, f, a, b, n, txt in sorted(rows, reverse=True)[:60]:
        print(f"  [{sc:4}] {f}:{a}-{b} ({n:2}行) {txt}")


def block_e(ban):
    print("\n" + "=" * 78)
    print("E. 「只有我见过的东西」扫描 —— 读注释的人必须看过我的文档才看得懂")
    print("=" * 78)
    if not ban:
        print("  0 命中（这类词在注释里应清零）")
        return
    total = sum(len(v) for v in ban.values())
    print(f"  {'词':14} {'处数':>5}  {'首个位置':52} 原文节选")
    for w, items in sorted(ban.items(), key=lambda kv: -len(kv[1])):
        f, ln, txt = items[0]
        print(f"  {w:14} {len(items):5}  {f + ':' + str(ln):52} {txt[:52]}")
    print(f"  ---- 合计 {total} 处（按词计，一行可能命中多个词）")
    print("  处置：写新代码时这类词一律不写；历史注释按用户决定可不改。")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--author", required=True,
                    help="逗号分隔的全部身份邮箱（含历史别名）")
    ap.add_argument("--ext", default=".go,.ts,.tsx,.py")
    ap.add_argument("--ban", default="",
                    help="追加的禁用词，逗号分隔（会并入内置列表）")
    args = ap.parse_args()

    authors = {x.strip().strip("<>") for x in args.author.split(",") if x.strip()}
    exts = [e.strip() if e.strip().startswith(".") else "." + e.strip()
            for e in args.ext.split(",") if e.strip()]
    if args.ban:
        BAN.extend(w.strip() for w in args.ban.split(",") if w.strip())

    a = Audited(args.repo, authors, exts)
    print(f"repo   : {args.repo}")
    print(f"authors: {sorted(authors)}")
    print("提示：先跑一次 git log --all --format='%an|%ae' | sort | uniq -c | sort -rn")
    print("      确认没有漏掉目标作者的历史邮箱别名。")

    blocks, ban = scan(a)
    block_a(a)
    block_b(blocks)
    block_c(blocks)
    block_d(blocks)
    block_e(ban)


if __name__ == "__main__":
    main()

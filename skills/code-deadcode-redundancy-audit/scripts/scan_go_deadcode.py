"""Go 死代码 / 单引用链扫描。

用法:
    python scan_go_deadcode.py <搜索根目录> <目标文件相对路径>

例:
    python scan_go_deadcode.py . internal/service/example.go

输出:
    1) 死代码：在目标文件中声明、但全仓（含 _test.go）0 引用的函数
    2) 仅 1 处引用：链路末端，属正常，供人工判断是否可内联
    3) 按名字统计若干关键 symbol 的全仓出现次数，用于确认收敛效果
"""
import re
import sys
import glob


def load(root):
    files = [p.replace("\\", "/") for p in glob.glob(root.rstrip("/") + "/**/*.go", recursive=True)]
    # Windows 下 glob 返回反斜杠路径，必须替换后再过滤，否则匹配不上
    files = [p for p in files if "vendor/" not in p and "/.git/" not in p]
    src = {}
    for p in files:
        try:
            src[p] = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            pass
    return src


def scan(src, target_suffix, watch=()):
    key = [p for p in src if p.endswith(target_suffix)]
    if not key:
        print(f"未找到目标文件（suffix={target_suffix}）")
        return
    target = key[0]
    decls = set(re.findall(r"^func (?:\([^)]*\)\s*)?(\w+)\s*\(", src[target], re.M))
    print(f"target: {target} | 扫描 go 文件: {len(src)} | 声明函数: {len(decls)}")

    dead, single = [], []
    for name in sorted(decls):
        total = 0
        for p, text in src.items():
            n = len(re.findall(r"\b" + re.escape(name) + r"\b", text))
            if p == target:
                n -= 1  # 扣掉声明本身
            total += n
        if total <= 0:
            dead.append(name)
        elif total == 1:
            single.append(name)

    print("\n=== 死代码（全仓 0 引用，可删）===")
    print("\n".join("  - " + n for n in dead) if dead else "  (无)")

    print("\n=== 仅 1 处引用（链路末端，人工判断）===")
    print("\n".join("  - " + n for n in single) if single else "  (无)")

    if watch:
        print("\n=== 关键 symbol 出现次数 ===")
        for k in watch:
            total = sum(len(re.findall(r"\b" + re.escape(k) + r"\b", t)) for t in src.values())
            print(f"  {k}: {total}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    root, target = sys.argv[1], sys.argv[2]
    scan(load(root), target, sys.argv[3:])

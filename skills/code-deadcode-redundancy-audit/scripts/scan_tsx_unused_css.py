"""TSX 孤儿 CSS 类扫描。

用法:
    python scan_tsx_unused_css.py <组件.tsx> <样式.css>

输出:
    - CSS 中定义但 TSX 未使用（疑似孤儿，需人工复核）
    - TSX 使用但 CSS 未定义（很可能是真漏了样式）

局限（务必人工过一遍再用）:
    className={`a ${cond ? "b b--x" : "b"}`} / className={cond ? "a b" : "a"}
    这类写法里，不含 __ / -- 的类名（如 "cl-entry"）不会被正则捕获，
    会出现在「疑似孤儿」名单里 —— 那是假阳性，不要直接删。
    判据：在 CSS 里 grep 该类的属性，看它是不是被 --x / __y 变体同组使用。
"""
import re
import sys


def used_in_tsx(tsx: str):
    used = set()
    for m in re.finditer(r'className=\{?"([^"]+)"', tsx):
        used.update(m.group(1).split())
    # 三元 / 模板字符串里的 BEM 变体类名
    for m in re.finditer(r'"([a-zA-Z][\w-]*(?:__|--)[\w-]+)"', tsx):
        used.update(m.group(1).split())
    return used


def defined_in_css(css: str):
    sel = set()
    for m in re.finditer(r"\.([a-zA-Z][\w-]*)", css):
        sel.add(m.group(1))
    return sel


def main(tsx_path, css_path):
    tsx = open(tsx_path, encoding="utf-8").read()
    css = open(css_path, encoding="utf-8").read()
    used, defined = used_in_tsx(tsx), defined_in_css(css)

    print(f"TSX 使用类: {len(used)} | CSS 定义类: {len(defined)}")

    orphan = sorted(c for c in defined if c not in used)
    print("\n=== CSS 定义但 TSX 未使用（疑似孤儿，需人工复核）===")
    print("\n".join("  - " + c for c in orphan) if orphan else "  (无)")

    missing = sorted(c for c in used if c not in defined)
    print("\n=== TSX 使用但 CSS 未定义（疑似漏样式）===")
    print("\n".join("  - " + c for c in missing) if missing else "  (无)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])

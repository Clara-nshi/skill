# -*- coding: utf-8 -*-
"""
build.py — MkDocs Material 站点页面批量生成器

以用户自己提供的一张 MkDocs Material 页面为模板（要求页面里有
`<article class="md-content__inner md-typeset">`），保留其 head / header / 侧栏 /
脚本 / 页脚结构，只替换：
  · <title> 与页头标题
  · 主导航（左侧）
  · 目录（右侧 TOC）
  · <article> 正文
  · 页脚上一页 / 下一页

Markdown 源 → HTML 的渲染规则对齐 MkDocs Material：
  · 标题 id 用 slugify（NFKD → ASCII → 小写 → 去标点），空的用 _1 / _2 递增
  · 代码块输出 <div class="highlight"><pre><span></span><code>...
  · html 代码围栏原样输出（用于内嵌 SVG 架构图）
"""

import html as html_mod
import json
import os
import re
import shutil
import sys
import unicodedata
from urllib.parse import quote

# 路径与站点名全部来自环境变量（没有内置默认站点，避免把别人的目录结构当成约定）：
#   MKDOCS_SRC_ROOT     模板站点根目录（含 assets/ 与你指定的模板页）
#   MKDOCS_OUT_ROOT     输出站点根目录（生成的 HTML 与静态资源写到这里）
#   MKDOCS_TPL_PAGE     模板页相对 SRC_ROOT 的路径，缺省用 index.html
#   MKDOCS_SITE_NAME    新站点名，写进 <title> 与页头
#   MKDOCS_SITE_NAME_OLD 模板里的旧站点名（用于把旧站首页链接改成新站）
SRC_ROOT = os.environ.get("MKDOCS_SRC_ROOT", "").strip()
OUT_ROOT = os.environ.get("MKDOCS_OUT_ROOT", "").strip()
SRC_DIR = os.path.join(OUT_ROOT, "_source")

TPL_REL = os.environ.get("MKDOCS_TPL_PAGE", "").strip()
TPL_PAGE = os.path.join(SRC_ROOT, TPL_REL or "index.html")
SITE_NAME = os.environ.get("MKDOCS_SITE_NAME", "<站点名>")
SITE_NAME_OLD = os.environ.get("MKDOCS_SITE_NAME_OLD", "<旧站点名>")

# ---------------------------------------------------------------- slug 规则

def slugify(text: str) -> str:
    value = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^\w\s-]", "", value).strip().lower()
    return re.sub(r"[-\s]+", "-", value)


class SlugRegistry:
    """复刻 mkdocs-material 的 heading id 分配：空 slug 用 _N，重复也加 _N。"""

    def __init__(self):
        self.used = {}
        self.empty = 0

    def get(self, text: str) -> str:
        base = slugify(text)
        if not base:
            self.empty += 1
            base = "_%d" % self.empty
        n = self.used.get(base, 0) + 1
        self.used[base] = n
        return base if n == 1 else "%s_%d" % (base, n)


# ------------------------------------------------------------ inline 渲染

def render_inline(raw: str) -> str:
    text = html_mod.escape(raw, quote=False)
    slots = []

    def stash(rendered: str) -> str:
        slots.append(rendered)
        return "\x00%d\x00" % (len(slots) - 1)

    # 行内代码优先，避免内部内容被后续规则二次处理
    text = re.sub(r"`([^`]+)`", lambda m: stash("<code>%s</code>" % m.group(1)), text)
    # 链接
    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)\)",
        lambda m: stash('<a href="%s">%s</a>' % (m.group(2), m.group(1))),
        text,
    )
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![*\w])\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)

    for i, rendered in enumerate(slots):
        text = text.replace("\x00%d\x00" % i, rendered)
    return text


# ------------------------------------------------------------- block 渲染

class Renderer:
    def __init__(self):
        self.slugs = SlugRegistry()
        self.toc = []          # [(level, id, text)]
        self.plain = []        # 搜索索引用的纯文本

    def heading(self, level: int, text: str) -> str:
        hid = self.slugs.get(text)
        if level >= 2:
            self.toc.append((level, hid, text))
        self.plain.append(text)
        inner = render_inline(text)
        return (
            '<h%d id="%s">%s<a class="headerlink" href="#%s" title="Permanent link">'
            "&para;</a></h%d>" % (level, hid, inner, hid, level)
        )

    def render(self, md: str) -> str:
        lines = md.replace("\r\n", "\n").split("\n")
        out = []
        i = 0
        n = len(lines)

        while i < n:
            line = lines[i]

            # 围栏代码块
            if line.startswith("```"):
                lang = line[3:].strip()
                i += 1
                buf = []
                while i < n and not lines[i].startswith("```"):
                    buf.append(lines[i])
                    i += 1
                i += 1
                body = "\n".join(buf)
                if lang == "html":
                    out.append(body)
                else:
                    out.append(
                        '<div class="highlight"><pre><span></span><code>%s\n</code></pre></div>'
                        % html_mod.escape(body, quote=False)
                    )
                continue

            # 空行
            if not line.strip():
                i += 1
                continue

            # 标题
            m = re.match(r"^(#{1,6})\s+(.*)$", line)
            if m:
                out.append(self.heading(len(m.group(1)), m.group(2).strip()))
                i += 1
                continue

            # 分隔线
            if re.match(r"^(-{3,}|\*{3,})$", line.strip()):
                out.append("<hr />")
                i += 1
                continue

            # 表格
            if line.lstrip().startswith("|"):
                block = []
                while i < n and lines[i].lstrip().startswith("|"):
                    block.append(lines[i].strip())
                    i += 1
                out.append(self.table(block))
                continue

            # 引用
            if line.lstrip().startswith(">"):
                buf = []
                while i < n and lines[i].lstrip().startswith(">"):
                    buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                    i += 1
                out.append("<blockquote>\n%s\n</blockquote>" % self.render("\n".join(buf)))
                continue

            # 列表
            m = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", line)
            if m:
                block = []
                while i < n and (
                    re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i]) or lines[i].strip() == ""
                ):
                    block.append(lines[i])
                    i += 1
                out.append(self.list_block(block))
                continue

            # 段落
            buf = []
            while i < n and lines[i].strip() and not re.match(
                r"^(#{1,6}\s|```|\s*([-*+]|\d+\.)\s|\||\s*>|---)", lines[i]
            ):
                buf.append(lines[i].strip())
                i += 1
            if buf:
                para = render_inline(" ".join(buf))
                self.plain.append(re.sub(r"<[^>]+>", "", para))
                out.append("<p>%s</p>" % para)
            else:
                i += 1

        return "\n".join(out)

    # -- 表格 ------------------------------------------------------------
    def table(self, rows):
        cells = [r.strip("|").split("|") for r in rows]
        head = [c.strip() for c in cells[0]]
        body = [[c.strip() for c in r] for r in cells[2:]]
        html = ["<table>", "<thead>", "<tr>"]
        html += ["<th>%s</th>" % render_inline(c) for c in head]
        html += ["</tr>", "</thead>", "<tbody>"]
        for r in body:
            html.append("<tr>")
            html += ["<td>%s</td>" % render_inline(c) for c in r]
            html.append("</tr>")
        html += ["</tbody>", "</table>"]
        self.plain.append(" ".join(head))
        return "\n".join(html)

    # -- 列表 ------------------------------------------------------------
    def list_block(self, lines):
        items = []   # (indent, ordered, text)
        for ln in lines:
            m = re.match(r"^(\s*)([-*+]|\d+\.)\s+(.*)$", ln)
            if m:
                items.append((len(m.group(1)), m.group(2).endswith("."), m.group(3).strip()))
            elif items and ln.strip() == "":
                continue
        if not items:
            return ""

        def build(idx, indent):
            if idx >= len(items):
                return "", idx
            ordered = items[idx][0] and items[idx][1] or False
            # 顶层决定有序/无序
            ordered = items[idx][1]
            tag = "ol" if ordered else "ul"
            parts = ["<%s>" % tag]
            while idx < len(items):
                cur_indent, _, text = items[idx]
                if cur_indent < indent:
                    break
                if cur_indent > indent:
                    sub, idx = build(idx, cur_indent)
                    if parts[-1].endswith("</li>"):
                        parts[-1] = parts[-1][: -len("</li>")] + sub + "</li>"
                    continue
                parts.append("<li>%s</li>" % render_inline(text))
                self.plain.append(re.sub(r"<[^>]+>", "", render_inline(text)))
                idx += 1
            parts.append("</%s>" % tag)
            return "\n".join(parts), idx

        result, _ = build(0, items[0][0])
        return result


# --------------------------------------------------------------- 页面组装

def render_toc_nav(toc):
    """生成右侧 md-nav--secondary（h2 + 嵌套 h3）。"""
    lines = [
        '<nav class="md-nav md-nav--secondary" aria-label="目录">',
        "",
        '<label class="md-nav__title" for="__toc">',
        '  <span class="md-nav__icon md-icon"></span>',
        "  目录",
        "</label>",
        '<ul class="md-nav__list" data-md-component="toc" data-md-scrollfix>',
    ]
    i = 0
    while i < len(toc):
        level, hid, text = toc[i]
        if level != 2:
            i += 1
            continue
        children = []
        j = i + 1
        while j < len(toc) and toc[j][0] > level:
            children.append(toc[j])
            j += 1
        if children:
            lines.append('<li class="md-nav__item">')
            lines.append('  <a href="#%s" class="md-nav__link">%s</a>' % (hid, html_mod.escape(text)))
            lines.append('  <nav class="md-nav" aria-label="%s">' % html_mod.escape(text))
            lines.append('    <ul class="md-nav__list">')
            for _, chid, ctext in children:
                lines.append('      <li class="md-nav__item">')
                lines.append('        <a href="#%s" class="md-nav__link">%s</a>' % (chid, html_mod.escape(ctext)))
                lines.append("      </li>")
            lines.append("    </ul>")
            lines.append("  </nav>")
            lines.append("</li>")
        else:
            lines.append('<li class="md-nav__item">')
            lines.append('  <a href="#%s" class="md-nav__link">%s</a>' % (hid, html_mod.escape(text)))
            lines.append("</li>")
        i = j if j > i + 1 else i + 1
    lines += ["</ul>", "</nav>"]
    return "\n".join(lines)


def render_primary_nav(chapters, current_file, toc):
    lines = [
        '<nav class="md-nav md-nav--primary" aria-label="导航栏" data-md-level="0">',
        '  <label class="md-nav__title" for="__drawer">',
        '    <a href="./index.html" title="%s" class="md-nav__button md-logo" '
        'aria-label="%s" data-md-component="logo">' % (SITE_NAME, SITE_NAME),
        '      <img src="./img/logo.png" alt="logo">',
        "    </a>",
        "    %s" % SITE_NAME,
        "  </label>",
        '  <ul class="md-nav__list" data-md-scrollfix>',
    ]
    for ch in chapters:
        if ch["file"] == current_file:
            lines.append('<li class="md-nav__item md-nav__item--active">')
            lines.append('  <input class="md-nav__toggle md-toggle" data-md-toggle="toc" '
                         'type="checkbox" id="__toc">')
            lines.append('  <label class="md-nav__link md-nav__link--active" for="__toc">')
            lines.append("    %s" % html_mod.escape(ch["title"]))
            lines.append('    <span class="md-nav__icon md-icon"></span>')
            lines.append("  </label>")
            lines.append('  <a href="%s" class="md-nav__link md-nav__link--active">%s</a>'
                         % (ch["url"], html_mod.escape(ch["title"])))
            lines.append(render_toc_nav(toc))
            lines.append("</li>")
        else:
            lines.append('<li class="md-nav__item">')
            lines.append('  <a href="%s" class="md-nav__link">%s</a>'
                         % (ch["url"], html_mod.escape(ch["title"])))
            lines.append("</li>")
    lines += ["  </ul>", "</nav>"]
    return "\n".join(lines)


def render_footer_nav(chapters, current_file):
    idx = next(i for i, c in enumerate(chapters) if c["file"] == current_file)
    prev_ch = chapters[idx - 1] if idx > 0 else None
    next_ch = chapters[idx + 1] if idx + 1 < len(chapters) else None
    lines = ['<nav class="md-footer__inner md-grid" aria-label="页脚" >']
    if prev_ch:
        lines += [
            '  <a href="%s" class="md-footer__link md-footer__link--prev" '
            'aria-label="上一页: %s" rel="prev">' % (prev_ch["url"], html_mod.escape(prev_ch["title"])),
            '    <div class="md-footer__button md-icon">',
            '      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path '
            'd="M20 11v2H8l5.5 5.5-1.42 1.42L4.16 12l7.92-7.92L13.5 5.5 8 11h12Z"/></svg>',
            "    </div>",
            '    <div class="md-footer__title">',
            '      <div class="md-ellipsis">',
            '        <span class="md-footer__direction">',
            "          上一页",
            "        </span>",
            "        %s" % html_mod.escape(prev_ch["title"]),
            "      </div>",
            "    </div>",
            "  </a>",
        ]
    if next_ch:
        lines += [
            '  <a href="%s" class="md-footer__link md-footer__link--next" '
            'aria-label="下一页: %s" rel="next">' % (next_ch["url"], html_mod.escape(next_ch["title"])),
            '    <div class="md-footer__title">',
            '      <div class="md-ellipsis">',
            '        <span class="md-footer__direction">',
            "          下一页",
            "        </span>",
            "        %s" % html_mod.escape(next_ch["title"]),
            "      </div>",
            "    </div>",
            '    <div class="md-footer__button md-icon">',
            '      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path '
            'd="M4 11v2h12l-5.5 5.5 1.42 1.42L19.84 12l-7.92-7.92L10.5 5.5 16 11H4Z"/></svg>',
            "    </div>",
            "  </a>",
        ]
    if not prev_ch and not next_ch:
        lines.append('  <a href="./index.html" class="md-footer__link md-footer__link--prev" rel="prev">'
                     '<div class="md-footer__title"><div class="md-ellipsis">'
                     '<span class="md-footer__direction">返回</span>课程首页</div></div></a>')
    lines.append("</nav>")
    return "\n".join(lines)


def splice(tpl: str, start_marker: str, end_marker: str, new_inner: str) -> str:
    """把 [start_marker 起始块, end_marker) 之间的内容换成 new_inner + 原块的尾巴。"""
    i1 = tpl.index(start_marker)
    i2 = tpl.index(end_marker, i1)
    chunk = tpl[i1:i2]
    tail = chunk[chunk.rindex("</nav>") + len("</nav>"):] if "</nav>" in chunk else ""
    return tpl[:i1] + new_inner + tail + tpl[i2:]


def build_page(tpl, chapters, ch, md_text: str):
    r = Renderer()
    body = r.render(md_text)

    page = tpl
    # 标题
    page = re.sub(r"<title>.*?</title>",
                  "<title>%s - %s</title>" % (html_mod.escape(ch["title"]), SITE_NAME),
                  page, flags=re.S)
    page = page.replace(SITE_NAME_OLD, SITE_NAME)
    # 页头当前页标题
    page = re.sub(
        r'(<div class="md-header__topic" data-md-component="header-topic">\s*'
        r'<span class="md-ellipsis">\s*).*?(\s*</span>)',
        lambda m: m.group(1) + html_mod.escape(ch["title"]) + m.group(2),
        page, flags=re.S)
    # skip link
    first_id = r.toc[0][1] if r.toc else "top"
    page = re.sub(r'(<a href="#)[^"]*(" class="md-skip">)', r"\g<1>%s\g<2>" % first_id, page)

    # 主导航
    page = splice(page,
                  '<nav class="md-nav md-nav--primary"',
                  '<div class="md-sidebar md-sidebar--secondary"',
                  render_primary_nav(chapters, ch["file"], r.toc))
    # 目录
    sec = page.index('<div class="md-sidebar md-sidebar--secondary"')
    i1 = page.index('<nav class="md-nav md-nav--secondary"', sec)
    i2 = page.index('<div class="md-content" data-md-component="content">', i1)
    chunk = page[i1:i2]
    tail = chunk[chunk.rindex("</nav>") + len("</nav>"):]
    page = page[:i1] + render_toc_nav(r.toc) + tail + page[i2:]

    # 正文
    a1 = page.index('<article class="md-content__inner md-typeset">') + \
        len('<article class="md-content__inner md-typeset">')
    a2 = page.index("</article>", a1)
    page = page[:a1] + "\n\n" + body + "\n\n" + page[a2:]

    # 页脚导航
    f1 = page.index('<nav class="md-footer__inner md-grid"')
    f2 = page.index("</nav>", f1) + len("</nav>")
    page = page[:f1] + render_footer_nav(chapters, ch["file"]) + page[f2:]

    return page, r


def preflight():
    """--check 专用：只检查前置条件，不写任何文件。返回问题清单（空 = 就绪）。"""
    problems = []
    for name, value in (
        ("MKDOCS_SRC_ROOT", SRC_ROOT),
        ("MKDOCS_OUT_ROOT", OUT_ROOT),
        ("MKDOCS_TPL_PAGE", TPL_REL),
        ("MKDOCS_SITE_NAME", os.environ.get("MKDOCS_SITE_NAME", "").strip()),
        ("MKDOCS_SITE_NAME_OLD", os.environ.get("MKDOCS_SITE_NAME_OLD", "").strip()),
    ):
        if not value:
            problems.append("环境变量未设置：%s" % name)
    if SRC_ROOT and TPL_REL and not os.path.isfile(TPL_PAGE):
        problems.append("模板页不存在：%s" % TPL_PAGE)
    if OUT_ROOT:
        if not os.path.isdir(OUT_ROOT):
            problems.append("输出目录不存在：%s" % OUT_ROOT)
        chapters = os.path.join(SRC_DIR, "chapters.json")
        if not os.path.isfile(chapters):
            problems.append("章节清单不存在：%s" % chapters)
    return problems


def main():
    if "--check" in sys.argv[1:]:
        problems = preflight()
        if problems:
            print("前置检查未通过，共 %d 项待补齐：" % len(problems))
            for item in problems:
                print("  - %s" % item)
            print(
                '示例：MKDOCS_SRC_ROOT=<模板站点根> MKDOCS_OUT_ROOT=<输出根> '
                'MKDOCS_TPL_PAGE=index.html MKDOCS_SITE_NAME="我的站点" '
                'MKDOCS_SITE_NAME_OLD="旧站点名"'
            )
            return 1
        print("前置检查通过：5 个 MKDOCS_* 环境变量、模板页、chapters.json、输出目录均已就绪。")
        return 0

    missing = [
        name for name, value in (
            ("MKDOCS_SRC_ROOT", SRC_ROOT),
            ("MKDOCS_OUT_ROOT", OUT_ROOT),
        ) if not value
    ]
    if missing:
        raise SystemExit(
            "缺少环境变量：%s\n示例：MKDOCS_SRC_ROOT=D:/tpl MKDOCS_OUT_ROOT=D:/out "
            "MKDOCS_TPL_PAGE=index.html MKDOCS_SITE_NAME=\"我的站点\"" % ", ".join(missing)
        )
    if not os.path.isfile(TPL_PAGE):
        raise SystemExit(
            "模板页不存在：%s\n用 MKDOCS_TPL_PAGE 指定它相对 MKDOCS_SRC_ROOT 的路径。" % TPL_PAGE
        )
    with open(TPL_PAGE, "r", encoding="utf-8") as f:
        tpl = f.read()
    # 站内部路径：模板里是 ../assets，输出站点全部平铺在 <OUT_ROOT> 根下
    tpl = tpl.replace('href="../', 'href="./').replace('src="../', 'src="./')
    # JS 里的裸字符串路径（如 search worker）不受 href/src 规则覆盖，单独处理
    for prefix in ("assets", "css", "img", "search"):
        tpl = tpl.replace('"../%s/' % prefix, '"./%s/' % prefix)
    tpl = tpl.replace('new URL("..",location)', 'new URL(".",location)')
    tpl = tpl.replace('href=".." title="%s"' % SITE_NAME_OLD, 'href="./index.html" title="%s"' % SITE_NAME)

    # 静态资源；assets 必需，css/img 缺失时跳过（有的 Material 站点没有这两个目录）
    for d in ("assets", "css", "img"):
        src = os.path.join(SRC_ROOT, d)
        dst = os.path.join(OUT_ROOT, d)
        if not os.path.isdir(src):
            if d == "assets":
                raise SystemExit("模板站点缺少 assets/ 目录：%s" % src)
            continue
        if os.path.exists(dst):
            shutil.rmtree(dst)
        shutil.copytree(src, dst)

    # 章节清单
    manifest = json.load(open(os.path.join(SRC_DIR, "chapters.json"), "r", encoding="utf-8"))
    chapters = []
    for item in manifest:
        chapters.append({
            "file": item["file"],
            "title": item["title"],
            "url": quote(item["file"]),
        })

    search_docs = []
    for ch in chapters:
        md_name = ch["file"][: -len(".html")] + ".md"
        with open(os.path.join(SRC_DIR, md_name), "r", encoding="utf-8") as f:
            md_text = f.read()
        page, r = build_page(tpl, chapters, ch, md_text)
        out_path = os.path.join(OUT_ROOT, ch["file"])
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(page)
        search_docs.append({
            "location": ch["url"],
            "title": ch["title"],
            "text": re.sub(r"\s+", " ", " ".join(r.plain))[:20000],
        })
        print("built:", ch["file"])

    # 首页
    with open(os.path.join(SRC_DIR, "index.md"), "r", encoding="utf-8") as f:
        md_text = f.read()
    home = {"file": "index.html", "title": "课程首页", "url": "index.html"}
    page, r = build_page(tpl, [home] + chapters, home, md_text)
    with open(os.path.join(OUT_ROOT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    search_docs.insert(0, {
        "location": "index.html",
        "title": "课程首页",
        "text": re.sub(r"\s+", " ", " ".join(r.plain))[:20000],
    })
    print("built: index.html")

    # 搜索索引
    os.makedirs(os.path.join(OUT_ROOT, "search"), exist_ok=True)
    with open(os.path.join(OUT_ROOT, "search", "search_index.json"), "w", encoding="utf-8") as f:
        json.dump({
            "config": {
                "indexing": "full",
                "lang": ["en"],
                "min_search_length": 3,
                "prebuild_index": False,
                "separator": "[\\s\\-]+",
            },
            "docs": search_docs,
        }, f, ensure_ascii=False)
    print("built: search/search_index.json")


if __name__ == "__main__":
    sys.exit(main())

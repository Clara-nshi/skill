---
name: mkdocs-material-courseware-builder
description: 基于一套已有的 MkDocs Material 静态站点页面作模板，用 Markdown 源批量生成风格 100% 一致的新课件/文档页（含左侧导航、右侧 TOC、页脚上下页、搜索索引、内嵌 SVG 架构图）。触发词：生成课件、生成文档站、按现有课件风格生成、mkdocs 课件、技术讲解课件。
agent_created: true
---

# MkDocs Material 课件/文档站生成器

## 何时用

用户已有一套 MkDocs Material 生成的静态 HTML 站点（目录里有 `assets/stylesheets/main.*.min.css`、
页面里有 `<article class="md-content__inner md-typeset">`），要求**按同样风格**新增一批页面或生成新课件。
不要手写整页 HTML——直接复用模板页做「标记位替换」。

需要可滚动放映的单文件演示（卡片流、备注折叠、全屏）时，用 `ppt-page`；
本技能产出的是站点内页面，依赖现有 MkDocs 主题、导航与搜索。

## 核心思路：模板缝合

拿站点里任意一页作为模板，只替换 6 处，其余（head、header、脚本、CSS）原样保留：

| 位置 | 起始标记 | 结束标记 |
| --- | --- | --- |
| `<title>` | `<title>` | `</title>` |
| 页头当前页标题 | `<div class="md-header__topic" data-md-component="header-topic">` | 同块内 `</span>` |
| 主导航 | `<nav class="md-nav md-nav--primary"` | `<div class="md-sidebar md-sidebar--secondary"` |
| 右侧 TOC | 上一步之后的 `<nav class="md-nav md-nav--secondary"` | `<div class="md-content" data-md-component="content">` |
| 正文 | `<article class="md-content__inner md-typeset">` | `</article>` |
| 页脚导航 | `<nav class="md-footer__inner md-grid"` | `</nav>` |

`scripts/build.py` 已实现全部逻辑（`splice()` 会保留原块尾部缩进，避免结构错乱）。

## 使用步骤

1. 准备两处目录：**模板站点根目录**（你现有的 MkDocs Material 站点，含 `assets/`）与**输出目录**；把模板站点的 `assets/`、`css/`、`img/` 复制到输出目录根。
2. 在输出目录建 `_source/`，写 `chapters.json`（`[{file, title}]`，file 带 `.html`）与同名 `.md` 源，外加 `index.md`。
3. 用环境变量配置（无内置默认站点）：
   `MKDOCS_SRC_ROOT`=模板站点根，`MKDOCS_OUT_ROOT`=输出根，
   `MKDOCS_TPL_PAGE`=模板页相对路径（缺省 `index.html`），
   `MKDOCS_SITE_NAME`=新站名，`MKDOCS_SITE_NAME_OLD`=模板里的旧站名。
   缺参数时脚本会直接报错并给出示例，不会去猜你的目录。
   **配好后先自检**：`python -B _source/build.py --check` —— 只检查 5 个 `MKDOCS_*` 环境变量、
   模板页、`chapters.json` 与输出目录是否存在，缺项逐条列出并以非 0 退出，不写任何文件。
4. 运行：`python _source/build.py`（把 `build.py` 一起复制进 `_source/`；**先跑上面的 `--check` 全绿再构建**）。

## 路径坑（必做）

模板里资源是 `../assets/...`，若输出平铺在根目录下：

```python
tpl = tpl.replace('href="../', 'href="./').replace('src="../', 'src="./')
for prefix in ("assets", "css", "img", "search"):
    tpl = tpl.replace('"../%s/' % prefix, '"./%s/' % prefix)   # JS 里的裸字符串路径
tpl = tpl.replace('new URL("..",location)', 'new URL(".",location)')
```
最后一条漏了搜索功能会失效；裸字符串那条漏了 search worker 会 404。
另外旧站点名（如 `<a href=".." title="旧站名"`）要一并换成 `./index.html` + 新站名。

## Markdown 源约定

- 以 `html` 标注的代码围栏**原样输出**，用来内嵌手写 SVG 架构图（比贴图清晰、无依赖）。
- 其他围栏输出 `<div class="highlight"><pre><span></span><code>...`，与 Material 一致。
- 标题 id 规则已复刻 mkdocs：NFKD→ASCII→小写→去标点→空格转 `-`；纯中文标题得空 slug，用 `_1`/`_2` 递增（对应「学习目标」「章节总结」这类）。
- 表格用 GFM；`>` 引用转成 `<blockquote>`（老版本 Material 没用 admonition，别生成 `admonition` class，除非确认模板里有）。

## 写作建议（生成内容时）

- 每章固定节奏：`# 一级标题` → `## 学习目标`（要点列表）→ `---` → 若干 `## N.N 小节`（之间用 `---` 分隔）→ `## 章节总结`。
- 优先引用仓库真实代码/配置片段，并标注文件路径；解释「为什么这么设计」而不只描述「做了什么」。
- 关键经验用引用块单独拎出来，讲清踩过的坑。

---
name: ppt-page
description: 把大纲、文章、截图或现成课件转成自包含 HTML 演示画廊（`<标题>.html` + 同目录 `images/`）——单列竖向长图式的幻灯卡片流，卡片下方带可折叠备注，支持整页间距/备注一键切换、全屏放映快捷键。当用户要「做个网页版 PPT」「HTML 幻灯片」「可滚动的演示页」时使用。触发词：网页PPT、HTML 幻灯片、单文件演示、演示画廊、slide deck、滚动播放的 PPT。
agent_created: true
---

# 网页版 PPT（自包含 HTML 演示画廊）

产物是一份 **HTML 入口文件**（`<标题>.html` + 同目录 `images/`，图片用相对路径引用）：幻灯卡片按单列竖向排布，宽度受限，卡片下方是可折叠备注。读者既能滚动通读，也能全屏当 PPT 讲。

以 `assets/template.html` 为起点，交付前用 `scripts/validate-waterfall-deck.mjs` 校验。

## 何时使用

| 适用 | 不适用 |
|---|---|
| 把大纲 / 长文 / 截图转成可滚动的网页演示 | 需要 .pptx 可编辑文件（用 pptx 生成能力） |
| 课件、技术分享、复盘材料 | 纯文档（用文档/站点生成技能） |

## 产出约定

| 项 | 要求 |
|---|---|
| 目录 | 每份演示一个文件夹：`ppt/<标题>/`，内含 `<标题>.html` 与 `images/` |
| 图片 | 相对路径，如 `images/01-cover.jpg`；**不要**共用一个顶层 `ppt/images/` |
| 文件名 | 尽量用演示标题；`/`、`:`、控制字符等要替换掉 |
| 默认交付 | 只交付校验通过的 HTML；**不主动**导出 pptx / pdf |

## 工作流程

1. **只问会改变结构的输入**：受众、语言、素材、卡片数量、备注是短提示还是逐字稿。素材够就直接开工，按合理假设推进并声明假设。
2. **建目录**：`ppt/<标题>/`，把模板复制成 `<标题>.html`。
3. **选视觉风格**：从 `references/style-presets.md` 里选**恰好一种**；用户指定则遵从。替换模板里的 `[TITLE]` 与示例卡片。
4. **不要加**页面级标题、副标题、deck 头部、导航条或水印横幅——除非用户明确要求。
5. **品牌类演示**：优先用用户提供的品牌规范；没有就查官方来源（官网、press kit、logo、设计系统）。仍无法确定时，说明假设并选最接近的内置预设，**不要自创配色**。
6. **先写 Slide Plan** 再写 HTML，一行一张卡：`Slide | 讲什么 | 内容或数据形态 | 版式配方 | 图文证据 | 备注作用`。
7. **逐卡实现**：每张卡 = 一个 `article.deck-card` + 一个 `section.slide-frame` + 一个 `div.page-badge` + 一个固定 `div.slide-stage` + 紧跟其后的 `details.caption`。
8. **公式**：学术、数学、算法类内容要真渲染公式，不要用纯文本近似。
9. **校验**：`node <本技能目录>/scripts/validate-waterfall-deck.mjs path/to/<标题>.html`。人物、产品、影视、地点、事件类且超过 5 页时，追加图片门槛：

```bash
node <本技能目录>/scripts/validate-waterfall-deck.mjs \
  path/to/<标题>.html \
  --min-images=4 --require-local-images --min-image-bytes=10000
```

10. **轻量目检**：单列布局、卡片是否溢出、间距/备注切换、徽标是否悬停才显示、图表非空白、图片路径正确。用户没要求视觉 QA 时不要反复截图。
11. **交付**：给出 HTML 路径 + 全屏用法（`F` 放映、`Space`/`→` 下一页、`←` 上一页、`Esc` 退出），并说明可按需导出 PPTX/PDF。
12. **导出（可选，需自备依赖）**：只在用户明确要求时使用 `scripts/export-waterfall-to-pptx.mjs` / `export-waterfall-to-pdf.mjs`。
    这两个脚本依赖 `playwright`；PDF 另需 `pdf-lib`，PPTX 另需 `@oai/artifact-tool`，仓库不带 `node_modules`。
    先在脚本目录执行 `npm i playwright pdf-lib`（PPTX 再装 `@oai/artifact-tool`），否则命令会直接报模块缺失。
    想要在 PowerPoint 里改内容 → 可编辑 PPTX；要视觉一致 → 栅格化 PPTX；要保真分享 → PDF。

## 参考资料路由

| 文件 | 什么时候读 |
|---|---|
| `references/style-presets.md` | 选风格前必读：配色、字体栈、版式基调 |
| `assets/style-gallery.html` | 需要对比预设的排版与色彩时 |
| `references/design-system.md` | 卡片/画框契约、字号、间距、交互、响应式、导出安全的类名前缀 |
| `references/layout-patterns.md` | 内容职责明确后选版式骨架 |
| `references/content-patterns.md` | 论证、因果链、对比、时间线、政策矩阵等重逻辑内容 |
| `references/data-analysis-charts.md` | 表格/指标/财务/实验类数据页，含图表选型与 QA |
| `references/illustration-system.md` | 图片为主、封面、截图、示意图、生成式配图 |

## 交付前检查

- [ ] 校验脚本通过
- [ ] 全文搜不到 `[TITLE]`、`[SUBTITLE]`、可见的 deck 标题、示例备注文案
- [ ] 每张卡都有 `.slide-frame` / `.page-badge` / `details.caption` 各一个
- [ ] 页码徽标默认隐藏，仅 hover/focus 显示
- [ ] 备注是原生 `<details>`，默认展开，位于 `.slide-frame` 之外，受全局紧凑模式控制
- [ ] 本地图片都在同一 `images/` 目录，相对路径可加载
- [ ] 数据类：图表类型匹配分析目的、单位可见、数值与源数据一致、容器非空白
- [ ] 技术/学术类：公式是真实排版，不是文本近似
- [ ] 图片门槛：人物/产品/事件类超过 5 页时，图片校验必须通过，否则不交付

## 反模式

- 在卡片上方加一层自己的页头，破坏竖向流
- 每页都塞满文字，导致卡片高度跳动、无法一屏一页
- 用生成式图片代替本该是真实截图的内容（真实产品、人物、地点、新闻）
- 未经要求就导出 pptx，交付了一堆用户没要的文件

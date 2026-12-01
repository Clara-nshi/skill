# Agent Skills

一组可复用的 AI Agent 技能，共 **23 个**。每个目录一个技能，入口是 `SKILL.md`：
YAML frontmatter 写 `name` 与 `description`（Agent 靠它判断何时加载），正文写执行流程；
`scripts/`、`references/`、`assets/` 是可选的配套脚本与参考资料。

适配任何读取 `SKILL.md` 约定的 Agent 工具（Claude Code 等客户端），
跨工具通用，不需要改格式。正文里的工具名（读文件 / 写文件 / 执行命令）按你所在客户端的实际能力映射即可；
涉及本机路径、解释器、数据目录的地方都做成了「环境变量可覆盖 + 通用默认值」，见[移植性分级](#移植性分级)。

## 目录

- [怎么用](#怎么用)
- [技能索引](#技能索引)
- [工程实践手册](#工程实践手册)
  - [架构 / 设计流程](#架构--设计流程)
  - [代码质量 / 评审](#代码质量--评审)
  - [前端 / 演示](#前端--演示)
  - [文档 / 汇报](#文档--汇报)
  - [工具](#工具)
  - [个人 / 生活](#个人--生活)
- [写作约定](#写作约定)
- [移植性分级](#移植性分级)
- [许可](#许可)
- [维护方式](#维护方式)

## 怎么用

```bash
# 全部安装到用户级技能目录；AGENT_SKILLS_DIR 换成你所用客户端的技能目录
AGENT_SKILLS_DIR="${AGENT_SKILLS_DIR:-$HOME/.ai-skills}"
REPO="<your-repo-url>"   # 替换成你自己的仓库地址
git clone "$REPO" /tmp/skills-repo
cp -r /tmp/skills-repo/skills/* "$AGENT_SKILLS_DIR/"

# 只要其中一个
cp -r /tmp/skills-repo/skills/code-review "$AGENT_SKILLS_DIR/"
```

> `<your-repo-url>` 是占位符，替换成你自己的仓库地址（你在 Gitee / GitHub 上的 clone URL）。

Windows PowerShell 等价命令：

```powershell
$dst = if ($env:AGENT_SKILLS_DIR) { $env:AGENT_SKILLS_DIR } else { "$env:USERPROFILE\.ai-skills" }
$repo = "<your-repo-url>"   # 替换成你自己的仓库地址
git clone $repo "$env:TEMP\skills-repo"
Copy-Item -Recurse "$env:TEMP\skills-repo\skills\*" -Destination $dst
```

放入即生效，无需注册：Agent 匹配到 `description` 里的触发词时会自动加载对应技能。

常用目录参考：

| 工具 | 用户级技能目录 |
|---|---|
| Claude Code | `~/.claude/skills/` |
| 其他 Agent | 见对应客户端文档，或用 `AGENT_SKILLS_DIR` 指定 |

## 技能索引

### 架构 / 设计流程

| 技能 | 解决什么问题 | 文件 | 体积 |
|---|---|---|---|
| [`arch-design-review`](skills/arch-design-review/SKILL.md) | 对一段架构/方案讨论记录做设计评审，只评审不写代码。当用户贴出与 leader/同事的方案讨论、设计稿、技术选型记录，要求「评审一下这个方案」「这设计有什么问题」「可行不可行」时使用。 | 1 | 9KB |
| [`arch-design-doc-suite`](skills/arch-design-doc-suite/SKILL.md) | 基于已确认的方案结论，一次性产出五份互相自洽的工程文档（ADR 选型取舍、详细设计、接口契约、测试计划、开发任务拆分）以及一张可追溯矩阵。 | 1 | 10KB |
| [`contract-module-impl`](skills/contract-module-impl/SKILL.md) | 严格按已确认的接口契约实现单个模块（含单元测试），不改签名、不扩大范围。当用户给出设计文档/接口契约并说「实现这个模块」「按契约写代码」「落地 XXX」时使用。 | 1 | 7KB |
| [`governed-incremental-impl`](skills/governed-incremental-impl/SKILL.md) | 受控增量实现纪律：一次只推进一个纵向闭环，每次改动前先出「改动清单」等批准，完成后同步文档与可追溯矩阵并输出「验收标准 ↔ 实现 ↔ 测试」对照表。 | 1 | 7KB |

### 代码质量 / 评审

| 技能 | 解决什么问题 | 文件 | 体积 |
|---|---|---|---|
| [`code-review`](skills/code-review/SKILL.md) | 通用缺陷评审专家，原则是「机制优先、静默比误报更危险」。适用于代码审查、配置变更、文档与脚本审核等需要找出真实缺陷的场景。 | 1 | 6KB |
| [`atomic-review`](skills/atomic-review/SKILL.md) | 把同一主题下跨多个仓库的变更当成一个不可分割的评审单元来评审，含跨仓契约一致性与下游影响追踪。当一次变更跨多个仓库、需要同步评审同步合并时使用。 | 1 | 5KB |
| [`code-comment-style`](skills/code-comment-style/SKILL.md) | 写或改代码时的注释规范，默认生效、无需用户确认。当新增或修改任何行内注释、导出符号文档注释（Go godoc / Python docstring / JSDoc 等）、文件头、包说明时使用。 | 1 | 6KB |
| [`code-comment-ai-trace-audit`](skills/code-comment-ai-trace-audit/SKILL.md) | 审计代码注释里的「AI 思考过程」痕迹——量化某个作者写下的注释密度、包注释长度、markdown 装饰符与解释性措辞占比，并与同仓库其他作者做对照。 | 2 | 21KB |
| [`code-deadcode-redundancy-audit`](skills/code-deadcode-redundancy-audit/SKILL.md) | 对一个功能/模块做「死代码 + 冗余」审计并按证据删除，覆盖 Go 与 TypeScript/React 前后端。 | 3 | 18KB |
| [`code-behavior-change-verification`](skills/code-behavior-change-verification/SKILL.md) | 审查一批未提交代码改动时，用探针 + git worktree 新旧对照实验，实证判定每个缺陷/行为变化「是本次引入还是原本就有」，并测出词法/文案层改动的真实产物。 | 1 | 39KB |
| [`ai-output-eval-triage`](skills/ai-output-eval-triage/SKILL.md) | 给一批 AI 生成的真实输出（发布说明、摘要文案、分类结果、RAG 回答、Agent 任务轨迹）建评测集、判对错、做失败归因，产出一份带数字、可复现、可对外讲的报告。 | 5 | 43KB |
| [`workspace-artifact-cleanup`](skills/workspace-artifact-cleanup/SKILL.md) | 清理开发工作区里越积越多的一次性产物（探针脚本、_verify-* 验证目录、_*-backup 备份、临时 json/diff、commit-msg/pr-desc 草稿）… | 2 | 12KB |

### 前端 / 演示

| 技能 | 解决什么问题 | 文件 | 体积 |
|---|---|---|---|
| [`frontend-design`](skills/frontend-design/SKILL.md) | 做出有明确审美主张、可直接运行的前端界面，避免「一眼 AI」的默认样式。当用户要求做网页、落地页、仪表盘、组件、海报或美化任何 Web UI 时使用。 | 2 | 15KB |
| [`ppt-page`](skills/ppt-page/SKILL.md) | 把大纲、文章、截图或现成课件转成自包含 HTML 演示画廊（`<标题>.html` + 同目录 `images/`）——单列竖向长图式的幻灯卡片流，卡片下方带可折叠备注，支持整页间距/备注一键切换、全屏放映快捷键。 | 12 | 213KB |
| [`mkdocs-material-courseware-builder`](skills/mkdocs-material-courseware-builder/SKILL.md) | 基于一套已有的 MkDocs Material 静态站点页面作模板，用 Markdown 源批量生成风格 100% 一致的新课件/文档页（含左侧导航、右侧 TOC、页脚上下页、搜索索引、内嵌 SVG 架构图）。 | 2 | 27KB |

### 文档 / 汇报

| 技能 | 解决什么问题 | 文件 | 体积 |
|---|---|---|---|
| [`daily-report`](skills/daily-report/SKILL.md) | 生成每日工作日报（昨日已完成 + 今日计划）：从当天与 AI 的工作对话中提炼完成项、逐项核对昨天的计划、基于历史日报自动去重并同步进度百分比。 | 1 | 6KB |
| [`project-expression-coach`](skills/project-expression-coach/SKILL.md) | 当用户想练「把自己做的功能/模块讲清楚」——准备汇报、评审答辩、晋升陈述、试用期转正陈述、周会发言，或抱怨「我大概懂但一开口就说不出来 / 一说就散」时使用。 | 5 | 34KB |

### 工具

| 技能 | 解决什么问题 | 文件 | 体积 |
|---|---|---|---|
| [`local-image-ocr`](skills/local-image-ocr/SKILL.md) | 本机离线 OCR：当用户发截图/照片而当前模型不支持读图时，用 rapidocr-onnxruntime 把图里的文字（尤其中文表格、终端输出、命令、报错）提取出来，并按行列还原版式。 | 4 | 21KB |
| [`software-license-audit`](skills/software-license-audit/SKILL.md) | 在 Windows 电脑上做专业收费软件正版化/信创合规自查（Adobe、JetBrains、Office、Navicat、VMware、MathType 等）。 | 1 | 7KB |

### 个人 / 生活

| 技能 | 解决什么问题 | 文件 | 体积 |
|---|---|---|---|
| [`interview-prep-tool`](skills/interview-prep-tool/SKILL.md) | 面试准备全流程工具，四种模式：仅简历审查、仅模拟面试、完整三段（审查+面试+复盘）、错题重考。覆盖简历六维评分、5 阶段模拟面试与追问、错题本沉淀、7/14/30 天改进计划、就绪度三档判定。 | 25 | 147KB |
| [`cn-salary-tax-planner`](skills/cn-salary-tax-planner/SKILL.md) | 中国大陆工资的税后测算与储蓄规划（到手、个税、五险一金、储蓄与涨薪反推）。使用前必须先确认政策年份与城市；缺政策年份或城市时不拒绝估算，但只给公式与区间，绝不给具体金额。 | 1 | 8KB |
| [`bazi-date-selection`](skills/bazi-date-selection/SKILL.md) | 按生辰八字做择日与应期推演，输出八字命盘、日主五行与用神、候选日宜忌与神煞对照、与本命四柱的刑冲合害、推荐时辰、需避开的冲煞日。 | 1 | 37KB |
| [`brand-naming`](skills/brand-naming/SKILL.md) | 品牌/产品/社区命名的完整 SOP。适用于征名投稿、新产品命名、社群命名等场景，输出含重名核验、商标核验、五行配置（可选）、中英对照与可直接复制的投稿语。 | 1 | 6KB |

## 工程实践手册

跨技能的通用工程做法收在 [docs/engineering-principles.md](docs/engineering-principles.md)：
覆盖模型调用的超时与重试、结构化输出失败处置、日志字段与脱敏，文末附原则速查。

## 写作约定

每个 `SKILL.md` 尽量保持同一副骨架，方便人和 Agent 都快读：

| 顺序 | 内容 | 要求 |
|---|---|---|
| 1 | 一句话定位 | 开头三行内说清「这个技能解决什么问题」 |
| 2 | 何时使用 | 表格：适用 / 不适用，并指向相邻技能，避免误用 |
| 3 | 核心原则或流程 | 编号步骤或表格，每步可执行、可判定 |
| 4 | 输出格式 | 给出模板，Agent 直接照填 |
| 5 | 反模式 | 这个技能最常失效的方式 |

几条硬规矩：

- 不写「提升效率」「赋能」这类无法验证的话，写可判定的判据。
- 需要人决策的地方留「待确认」，不要让 Agent 自行拍定。
- 技能之间互相引用的，写清分工边界（谁在什么时候用谁）。

## 移植性分级

外部使用者没有公司内网、内部工具和内部约定。按「装上之后还要改多少」分三档：

### 零改动可用（装上即跑）

`arch-design-review`、`arch-design-doc-suite`、`contract-module-impl`、`governed-incremental-impl`、
`code-review`、`atomic-review`、`code-comment-style`、`code-comment-ai-trace-audit`、
`ai-output-eval-triage`、`daily-report`、`frontend-design`、`brand-naming`、`cn-salary-tax-planner`。

> 前提：`ai-output-eval-triage` 需要 `python3`（3.9+）；`daily-report` 的 `daily-reports/` 是相对当前目录的约定。

### 改一两处可用

| 技能 | 需要做什么 |
|---|---|
| `local-image-ocr` | 装一次依赖：`python3 -m pip install rapidocr-onnxruntime`（首次识别自动下载模型，需联网） |
| `bazi-date-selection` | 装一次依赖：`python3 -m pip install lunar_python cnlunar` |
| `interview-prep-tool` | 在 `scripts/` 下 `pip install -e .`，安装 7 个 `ipt-*` CLI |
| `project-expression-coach` | 默认台账在 `~/.local/share/project-expression-coach/`；要换位置设 `PROJECT_EXPRESSION_LEDGER` 或 `SKILL_DATA_DIR` |
| `workspace-artifact-cleanup` | 设 `WS=<你的项目工作区根目录>` |
| `ppt-page` | 只交付 HTML 时零改动；导出 PPTX/PDF 需在脚本目录 `npm i playwright pdf-lib`（PPTX 另需 `@oai/artifact-tool`） |
| `mkdocs-material-courseware-builder` | 设 `MKDOCS_SRC_ROOT` / `MKDOCS_OUT_ROOT` / `MKDOCS_TPL_PAGE` / `MKDOCS_SITE_NAME` / `MKDOCS_SITE_NAME_OLD` |
| `software-license-audit` | 仅适用于 Windows（依赖注册表路径） |

### 需按你的环境改造

| 技能 | 原因 |
|---|---|
| `code-behavior-change-verification` | 示例里的 `<pkg>`、`<PROJECT>_TEST_POSTGRES_DSN` 要换成你仓库的真实包名与环境变量；还要求有可跑的 Go + Postgres 测试通道 |
| `code-deadcode-redundancy-audit` | 两个扫描脚本假设 Go / TypeScript+React 目录结构；其他技术栈只能复用审计流程，脚本需自己改 |
| `mkdocs-material-courseware-builder` | 必须已经有一套 MkDocs Material 静态站点当模板（含 `assets/` 与 `md-content__inner` 结构） |
| `frontend-design` | 内容与 Anthropic 同名技能同源，安装时注意目录冲突，并保留 `LICENSE.txt` 与来源说明 |

## 许可

除另有说明外，本仓库内容采用 [MIT License](LICENSE)。

`skills/frontend-design/` 与 Anthropic 公开的同名技能同源，按其随附的 [Apache-2.0](skills/frontend-design/LICENSE.txt) 使用；
如果你要再分发该技能，请保留原始许可与来源说明。

## 维护方式

本仓库的 `skills/` 通常是从本机技能目录生成的**脱敏产物**：

```bash
python tools/sanitize.py          # 重新生成 skills/ 与 README.md（需要本机源目录 + rules_local.py）
python tools/sanitize.py --readme-only  # 只按仓库内 skills/ 重生成 README 索引（不需要源目录）
python tools/sanitize.py --check  # 全仓敏感信息扫描（README、tools、skills 全在范围内）
git add -A && git commit -m 'chore: sync skills' && git push
```

**源目录不可用时**：仓库内的 `skills/` 就是当前事实来源，直接改它，再用
`--readme-only` 同步 README 的文件数与体积。不要在没有源目录时跑完整生成。
若之后要恢复「本机源 → 仓库」的工作流，先把仓库 `skills/` 同步回源目录，再重跑完整生成，
否则旧源会把仓库里的修复覆盖掉。

`--check` 从仓库根目录递归扫描所有文本文件（跳过 `.git/`、`tools/rules_local.py`、`__pycache__/`），
并内置「私网 IP、内网域名后缀、带账号的仓库地址」三类兜底规则；`rules_local.py` 里的 `LEAK_PATTERNS`
再补充你所在组织的真实姓名、产品名、域名等。**扫描只覆盖工作树，不覆盖 Git 历史**。

脚本里三处配置决定收录范围：

| 配置 | 位置 | 作用 |
|---|---|---|
| `CATEGORIES` | `tools/sanitize.py` | README 的分类与排序 |
| `EXCLUDE` | `tools/rules_local.py` | 不收录的技能（只服务特定公司/项目的内部流程） |
| `REPLACEMENTS` / `REGEX_REPLACEMENTS` / `LEAK_PATTERNS` | `tools/rules_local.py` | 脱敏替换与残留扫描规则 |

**替换规则不入库**：它为了做替换必须写明真实项目名、域名、IP、人名，
所以放在 `tools/rules_local.py` 并由 `.gitignore` 排除；
仓库里只有格式模板 `tools/rules_local.example.py`。首次使用先复制一份：

```bash
cp tools/rules_local.example.py tools/rules_local.py   # 再按自己环境改里面的值
```

新增技能：先在本机跑通，再加进 `CATEGORIES`（需要改名则同时加 `RENAME`），重跑脚本。

### 历史重写规则（`tools/rewrite-rules.example.txt`）

`sanitize.py` 负责**当前工作树**的替换；`git filter-repo` 负责**已经进入 Git 历史**的内容。两者共用同一套分类：

| 文件 | 作用域 | 是否入库 |
|---|---|---|
| `tools/rules_local.py` | 生成仓库时的字面量/正则替换 + `--check` 扫描词表 | 否（`.gitignore`） |
| `tools/rewrite-rules.example.txt` | `filter-repo --replace-text` 的规则格式与分类模板 | 是（只含占位符） |
| 填好真实值的 `rewrite-rules.txt` / `rewrite-messages.txt` / `mailmap.txt` | 一次性重写历史 | 否（含真实标识符，用完即删） |

用法：

```bash
python -m pip install git-filter-repo
python -m git_filter_repo --force \
  --replace-text <本机规则目录>/rewrite-rules.txt \
  --replace-message <本机规则目录>/rewrite-messages.txt \
  --mailmap <本机规则目录>/mailmap.txt
git for-each-ref --format='%(refname)' | findstr /i replace   # 应为空
rm -rf .git/filter-repo && git reflog expire --expire=now --all && git gc --prune=now
```

> 真实规则文件**不能入库**：它为了匹配历史必须写明真实姓名/IP/域名，提交进去等于再次泄露。
> 这与 `rules_local.py` 的取舍一致。

> 占位约定：`sample-*` 代表你的真实仓库/服务名（如 `sample-server`），`<commit>` 代表提交号，
> `<PROJECT>` / `${WORKSPACE}` / `AGENT_SKILLS_DIR` 等代表你的项目与环境；使用时替换成自己的值。
>
> 本仓库内容已做通用化处理：真实姓名与账号、内网 IP 与域名、内部单号、内部项目名与内部路径
> 均已移除或改为占位符（`${WORKSPACE}`、`${SKILL_DATA_DIR}`、`<PROJECT>`、`git.example.com`、
> `dev@example.com` 等）。本仓库由清洗后的工作树重建为单一初始提交，不含旧历史。公开前请再跑一次
> `python tools/sanitize.py --check` 并人工复核。在自己环境使用前，按实际项目替换这些占位符。

#!/usr/bin/env python3
"""把本机技能目录里的内部版 skill 脱敏成通用版，输出到本仓库 skills/。

用法：
    python tools/sanitize.py            # 生成 skills/ 与 README.md
    python tools/sanitize.py --readme-only  # 只按仓库内 skills/ 重生成 README 索引
    python tools/sanitize.py --check    # 全仓残留敏感信息扫描（README/tools/skills 都在范围内），不写文件

源目录可通过环境变量 AGENT_SKILL_SRC 指定，默认 ~/.ai-skills。

原则：本地 skills 目录是唯一真实来源（保留真实域名/路径/人名），
本仓库只存脱敏产物。改了本地 skill 就重跑一次本脚本再提交。

替换规则（含真实标识符）放在 tools/rules_local.py，不入库；
格式见 tools/rules_local.example.py。

注意：--check 只扫描工作树，不扫描 Git 历史。历史内容用 git filter-repo + tools/rewrite-rules.example.txt 处理。
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

SRC = Path(os.environ.get("AGENT_SKILL_SRC") or (Path.home() / ".ai-skills"))
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "skills"

# --check 的扫描范围：整个仓库（不再只扫 skills/）
SCAN_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv"}
SCAN_SKIP_FILES = {"tools/rules_local.py"}

TEXT_EXT = {".md", ".py", ".sh", ".txt", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".html"}
SKIP_ROOT = {
    ".disable_to_model_invocation_migration.json",
    ".model_invocation_to_override_migration.json",
    ".user_invocable_only_to_off_migration.json",
    "_bm_skillid_migration.json",
}

# 替换规则放在 tools/rules_local.py（含真实标识符，已被 .gitignore 排除）。
# 找不到就报错退出，绝不静默用一份空规则跑出「看似脱敏成功」的产物。
sys.path.insert(0, str(Path(__file__).resolve().parent))

_RULES_MISSING = False
try:
    import rules_local as _rules
except ImportError:
    _rules = None
    _RULES_MISSING = True

if _rules is None:
    # 没有本地规则时仍允许 --check（只跑内置的私网 IP / 内网域名兜底规则）；
    # 生成模式必须要有规则，见 main()。
    EXCLUDE: set[str] = set()
    RENAME: dict[str, str] = {}
    REPLACEMENTS: list[tuple[str, str]] = []
    PATH_REGEX: list[tuple[str, str]] = []
    REGEX_REPLACEMENTS: list[tuple[str, str]] = []
    LEAK_PATTERNS: list[tuple[str, str]] = []
else:
    EXCLUDE = _rules.EXCLUDE
    RENAME = _rules.RENAME
    REPLACEMENTS = _rules.REPLACEMENTS
    PATH_REGEX = _rules.PATH_REGEX
    REGEX_REPLACEMENTS = _rules.REGEX_REPLACEMENTS
    LEAK_PATTERNS = _rules.LEAK_PATTERNS

# 与项目无关的兜底规则：任何仓库都不该带着私网地址或内网域名发布。
# 规则文件只需补充「你所在组织专有的」姓名、产品名、域名。
BUILTIN_LEAK_PATTERNS: list[tuple[str, str]] = [
    (
        r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
        r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
        r"|192\.168\.\d{1,3}\.\d{1,3})\b",
        "私网 IP",
    ),
    (r"\b[a-z0-9][a-z0-9-]*\.(?:internal|intra|corp)\b", "内网域名"),
    (r"(?i)\b(?:ssh|git)://[^\s\"'`) ]+@", "带账号的仓库地址"),
]


CATEGORIES: dict[str, list[str]] = {
    "架构 / 设计流程": [
        "arch-design-review",
        "arch-design-doc-suite",
        "contract-module-impl",
        "governed-incremental-impl",
    ],
    "代码质量 / 评审": [
        "code-review",
        "atomic-review",
        "code-comment-style",
        "code-comment-ai-trace-audit",
        "code-deadcode-redundancy-audit",
        "code-behavior-change-verification",
        "ai-output-eval-triage",
        "workspace-artifact-cleanup",
    ],
    "前端 / 演示": [
        "frontend-design",
        "ppt-page",
        "mkdocs-material-courseware-builder",
    ],
    "文档 / 汇报": [
        "daily-report",
        "project-expression-coach",
    ],
    "工具": [
        "local-image-ocr",
        "software-license-audit",
    ],
    "个人 / 生活": [
        "interview-prep-tool",
        "cn-salary-tax-planner",
        "bazi-date-selection",
        "brand-naming",
    ],
}



def sanitize_text(text: str) -> str:
    for pat, repl in PATH_REGEX:
        text = re.sub(pat, repl, text)
    for old, new in REPLACEMENTS:
        text = text.replace(old, new)
    for pat, repl in REGEX_REPLACEMENTS:
        text = re.sub(pat, repl, text)
    # 统一占位标识符大小写：sample-Server -> sample-server
    text = re.sub(r"\bsample-([A-Za-z0-9-]+)", lambda m: "sample-" + m.group(1).lower(), text)
    return text


def iter_skill_dirs() -> list[Path]:
    return sorted(
        p for p in SRC.iterdir()
        if p.is_dir() and (p / "SKILL.md").exists()
        and not p.name.startswith(".") and p.name not in EXCLUDE
    )


def build_readme(skills: list[dict]) -> str:
    by_name = {s["name"]: s for s in skills}
    total = len(skills)
    lines = [
        "# Agent Skills",
        "",
        f"一组可复用的 AI Agent 技能，共 **{total} 个**。每个目录一个技能，入口是 `SKILL.md`：",
        "YAML frontmatter 写 `name` 与 `description`（Agent 靠它判断何时加载），正文写执行流程；",
        "`scripts/`、`references/`、`assets/` 是可选的配套脚本与参考资料。",
        "",
        "适配任何读取 `SKILL.md` 约定的 Agent 工具（Claude Code 等客户端），",
        "跨工具通用，不需要改格式。正文里的工具名（读文件 / 写文件 / 执行命令）按你所在客户端的实际能力映射即可；",
        "涉及本机路径、解释器、数据目录的地方都做成了「环境变量可覆盖 + 通用默认值」，见[移植性分级](#移植性分级)。",
        "",
        "## 目录",
        "",
    ]
    lines.append("- [怎么用](#怎么用)")
    lines.append("- [技能索引](#技能索引)")
    lines.append("- [工程实践手册](#工程实践手册)")
    for cat in CATEGORIES:
        # 模仿 GitHub 的锚点规则：去掉标点，空格转连字符
        anchor = re.sub(r"[^\w\s\u4e00-\u9fff-]", "", cat.lower()).replace(" ", "-")
        lines.append(f"  - [{cat}](#{anchor})")
    lines += [
        "- [写作约定](#写作约定)",
        "- [移植性分级](#移植性分级)",
        "- [许可](#许可)",
        "- [维护方式](#维护方式)",
        "",
        "## 怎么用",
        "",
        "```bash",
        "# 全部安装到用户级技能目录；AGENT_SKILLS_DIR 换成你所用客户端的技能目录",
        "AGENT_SKILLS_DIR=\"${AGENT_SKILLS_DIR:-$HOME/.ai-skills}\"",
        "REPO=\"<your-repo-url>\"   # 替换成你自己的仓库地址",
        "git clone \"$REPO\" /tmp/skills-repo",
        "cp -r /tmp/skills-repo/skills/* \"$AGENT_SKILLS_DIR/\"",
        "",
        "# 只要其中一个",
        "cp -r /tmp/skills-repo/skills/code-review \"$AGENT_SKILLS_DIR/\"",
        "```",
        "",
        "> `<your-repo-url>` 是占位符，替换成你自己的仓库地址（你在 Gitee / GitHub 上的 clone URL）。",
        "",
        "Windows PowerShell 等价命令：",
        "",
        "```powershell",
        "$dst = if ($env:AGENT_SKILLS_DIR) { $env:AGENT_SKILLS_DIR } else { \"$env:USERPROFILE\\.ai-skills\" }",
        "$repo = \"<your-repo-url>\"   # 替换成你自己的仓库地址",
        "git clone $repo \"$env:TEMP\\skills-repo\"",
        "Copy-Item -Recurse \"$env:TEMP\\skills-repo\\skills\\*\" -Destination $dst",
        "```",
        "",
        "放入即生效，无需注册：Agent 匹配到 `description` 里的触发词时会自动加载对应技能。",
        "",
        "常用目录参考：",
        "",
        "| 工具 | 用户级技能目录 |",
        "|---|---|",
        "| Claude Code | `~/.claude/skills/` |",
        "| 其他 Agent | 见对应客户端文档，或用 `AGENT_SKILLS_DIR` 指定 |",
        "",
        "## 技能索引",
        "",
    ]
    for cat, names in CATEGORIES.items():
        rows = [by_name[n] for n in names if n in by_name]
        if not rows:
            continue
        lines.append(f"### {cat}")
        lines.append("")
        lines.append("| 技能 | 解决什么问题 | 文件 | 体积 |")
        lines.append("|---|---|---|---|")
        for s in rows:
            desc = s["desc"].replace("|", "\\|")
            lines.append(f"| [`{s['name']}`](skills/{s['name']}/SKILL.md) | {desc} | {s['files']} | {s['kb']} |")
        lines.append("")
    rest = [s for s in skills if s["name"] not in {n for v in CATEGORIES.values() for n in v}]
    if rest:
        lines.append("### 未分类")
        lines.append("")
        lines.append("| 技能 | 解决什么问题 | 文件 | 体积 |")
        lines.append("|---|---|---|---|")
        for s in rest:
            lines.append(
                f"| [`{s['name']}`](skills/{s['name']}/SKILL.md) | {s['desc'].replace('|', chr(92) + '|')} | {s['files']} | {s['kb']} |"
            )
        lines.append("")
    lines += [
        "## 工程实践手册",
        "",
        "跨技能的通用工程做法收在 [docs/engineering-principles.md](docs/engineering-principles.md)：",
        "覆盖模型调用的超时与重试、结构化输出失败处置、日志字段与脱敏，文末附原则速查。",
        "",
        "## 写作约定",
        "",
        "每个 `SKILL.md` 尽量保持同一副骨架，方便人和 Agent 都快读：",
        "",
        "| 顺序 | 内容 | 要求 |",
        "|---|---|---|",
        "| 1 | 一句话定位 | 开头三行内说清「这个技能解决什么问题」 |",
        "| 2 | 何时使用 | 表格：适用 / 不适用，并指向相邻技能，避免误用 |",
        "| 3 | 核心原则或流程 | 编号步骤或表格，每步可执行、可判定 |",
        "| 4 | 输出格式 | 给出模板，Agent 直接照填 |",
        "| 5 | 反模式 | 这个技能最常失效的方式 |",
        "",
        "几条硬规矩：",
        "",
        "- 不写「提升效率」「赋能」这类无法验证的话，写可判定的判据。",
        "- 需要人决策的地方留「待确认」，不要让 Agent 自行拍定。",
        "- 技能之间互相引用的，写清分工边界（谁在什么时候用谁）。",
        "",
        "## 移植性分级",
        "",
        "外部使用者没有公司内网、内部工具和内部约定。按「装上之后还要改多少」分三档：",
        "",
        "### 零改动可用（装上即跑）",
        "",
        "`arch-design-review`、`arch-design-doc-suite`、`contract-module-impl`、`governed-incremental-impl`、",
        "`code-review`、`atomic-review`、`code-comment-style`、`code-comment-ai-trace-audit`、",
        "`ai-output-eval-triage`、`daily-report`、`frontend-design`、`brand-naming`、`cn-salary-tax-planner`。",
        "",
        "> 前提：`ai-output-eval-triage` 需要 `python3`（3.9+）；`daily-report` 的 `daily-reports/` 是相对当前目录的约定。",
        "",
        "### 改一两处可用",
        "",
        "| 技能 | 需要做什么 |",
        "|---|---|",
        "| `local-image-ocr` | 装一次依赖：`python3 -m pip install rapidocr-onnxruntime`（首次识别自动下载模型，需联网） |",
        "| `bazi-date-selection` | 装一次依赖：`python3 -m pip install lunar_python cnlunar` |",
        "| `interview-prep-tool` | 在 `scripts/` 下 `pip install -e .`，安装 7 个 `ipt-*` CLI |",
        "| `project-expression-coach` | 默认台账在 `~/.local/share/project-expression-coach/`；要换位置设 `PROJECT_EXPRESSION_LEDGER` 或 `SKILL_DATA_DIR` |",
        "| `workspace-artifact-cleanup` | 设 `WS=<你的项目工作区根目录>` |",
        "| `ppt-page` | 只交付 HTML 时零改动；导出 PPTX/PDF 需在脚本目录 `npm i playwright pdf-lib`（PPTX 另需 `@oai/artifact-tool`） |",
        "| `mkdocs-material-courseware-builder` | 设 `MKDOCS_SRC_ROOT` / `MKDOCS_OUT_ROOT` / `MKDOCS_TPL_PAGE` / `MKDOCS_SITE_NAME` / `MKDOCS_SITE_NAME_OLD` |",
        "| `software-license-audit` | 仅适用于 Windows（依赖注册表路径） |",
        "",
        "### 需按你的环境改造",
        "",
        "| 技能 | 原因 |",
        "|---|---|",
        "| `code-behavior-change-verification` | 示例里的 `<pkg>`、`<PROJECT>_TEST_POSTGRES_DSN` 要换成你仓库的真实包名与环境变量；还要求有可跑的 Go + Postgres 测试通道 |",
        "| `code-deadcode-redundancy-audit` | 两个扫描脚本假设 Go / TypeScript+React 目录结构；其他技术栈只能复用审计流程，脚本需自己改 |",
        "| `mkdocs-material-courseware-builder` | 必须已经有一套 MkDocs Material 静态站点当模板（含 `assets/` 与 `md-content__inner` 结构） |",
        "| `frontend-design` | 内容与 Anthropic 同名技能同源，安装时注意目录冲突，并保留 `LICENSE.txt` 与来源说明 |",
        "",
        "## 许可",
        "",
        "除另有说明外，本仓库内容采用 [MIT License](LICENSE)。",
        "",
        "`skills/frontend-design/` 与 Anthropic 公开的同名技能同源，按其随附的 [Apache-2.0](skills/frontend-design/LICENSE.txt) 使用；",
        "如果你要再分发该技能，请保留原始许可与来源说明。",
        "",
        "## 维护方式",
        "",
        "本仓库的 `skills/` 通常是从本机技能目录生成的**脱敏产物**：",
        "",
        "```bash",
        "python tools/sanitize.py          # 重新生成 skills/ 与 README.md（需要本机源目录 + rules_local.py）",
        "python tools/sanitize.py --readme-only  # 只按仓库内 skills/ 重生成 README 索引（不需要源目录）",
        "python tools/sanitize.py --check  # 全仓敏感信息扫描（README、tools、skills 全在范围内）",
        "git add -A && git commit -m 'chore: sync skills' && git push",
        "```",
        "",
        "**源目录不可用时**：仓库内的 `skills/` 就是当前事实来源，直接改它，再用",
        "`--readme-only` 同步 README 的文件数与体积。不要在没有源目录时跑完整生成。",
        "若之后要恢复「本机源 → 仓库」的工作流，先把仓库 `skills/` 同步回源目录，再重跑完整生成，",
        "否则旧源会把仓库里的修复覆盖掉。",
        "",
        "`--check` 从仓库根目录递归扫描所有文本文件（跳过 `.git/`、`tools/rules_local.py`、`__pycache__/`），",
        "并内置「私网 IP、内网域名后缀、带账号的仓库地址」三类兜底规则；`rules_local.py` 里的 `LEAK_PATTERNS`",
        "再补充你所在组织的真实姓名、产品名、域名等。**扫描只覆盖工作树，不覆盖 Git 历史**。",
        "",
        "脚本里三处配置决定收录范围：",
        "",
        "| 配置 | 位置 | 作用 |",
        "|---|---|---|",
        "| `CATEGORIES` | `tools/sanitize.py` | README 的分类与排序 |",
        "| `EXCLUDE` | `tools/rules_local.py` | 不收录的技能（只服务特定公司/项目的内部流程） |",
        "| `REPLACEMENTS` / `REGEX_REPLACEMENTS` / `LEAK_PATTERNS` | `tools/rules_local.py` | 脱敏替换与残留扫描规则 |",
        "",
        "**替换规则不入库**：它为了做替换必须写明真实项目名、域名、IP、人名，",
        "所以放在 `tools/rules_local.py` 并由 `.gitignore` 排除；",
        "仓库里只有格式模板 `tools/rules_local.example.py`。首次使用先复制一份：",
        "",
        "```bash",
        "cp tools/rules_local.example.py tools/rules_local.py   # 再按自己环境改里面的值",
        "```",
        "",
        "新增技能：先在本机跑通，再加进 `CATEGORIES`（需要改名则同时加 `RENAME`），重跑脚本。",
        "",
        "### 历史重写规则（`tools/rewrite-rules.example.txt`）",
        "",
        "`sanitize.py` 负责**当前工作树**的替换；`git filter-repo` 负责**已经进入 Git 历史**的内容。两者共用同一套分类：",
        "",
        "| 文件 | 作用域 | 是否入库 |",
        "|---|---|---|",
        "| `tools/rules_local.py` | 生成仓库时的字面量/正则替换 + `--check` 扫描词表 | 否（`.gitignore`） |",
        "| `tools/rewrite-rules.example.txt` | `filter-repo --replace-text` 的规则格式与分类模板 | 是（只含占位符） |",
        "| 填好真实值的 `rewrite-rules.txt` / `rewrite-messages.txt` / `mailmap.txt` | 一次性重写历史 | 否（含真实标识符，用完即删） |",
        "",
        "用法：",
        "",
        "```bash",
        "python -m pip install git-filter-repo",
        "python -m git_filter_repo --force \\",
        "  --replace-text <本机规则目录>/rewrite-rules.txt \\",
        "  --replace-message <本机规则目录>/rewrite-messages.txt \\",
        "  --mailmap <本机规则目录>/mailmap.txt",
        "git for-each-ref --format='%(refname)' | findstr /i replace   # 应为空",
        "rm -rf .git/filter-repo && git reflog expire --expire=now --all && git gc --prune=now",
        "```",
        "",
        "> 真实规则文件**不能入库**：它为了匹配历史必须写明真实姓名/IP/域名，提交进去等于再次泄露。",
        "> 这与 `rules_local.py` 的取舍一致。",
        "",
        "> 占位约定：`sample-*` 代表你的真实仓库/服务名（如 `sample-server`），`<commit>` 代表提交号，",
        "> `<PROJECT>` / `${WORKSPACE}` / `AGENT_SKILLS_DIR` 等代表你的项目与环境；使用时替换成自己的值。",
        ">",
        "> 本仓库内容已做通用化处理：真实姓名与账号、内网 IP 与域名、内部单号、内部项目名与内部路径",
        "> 均已移除或改为占位符（`${WORKSPACE}`、`${SKILL_DATA_DIR}`、`<PROJECT>`、`git.example.com`、",
        "> `dev@example.com` 等）。本仓库由清洗后的工作树重建为单一初始提交，不含旧历史。公开前请再跑一次",
        "> `python tools/sanitize.py --check` 并人工复核。在自己环境使用前，按实际项目替换这些占位符。",
        "",
    ]
    return "\n".join(lines)


def shorten_desc(desc: str, target: int = 60, limit: int = 110) -> str:
    """把 frontmatter 的 description 压成一句适合放进 README 表格的话。

    规则：
    - 去掉「触发词：…」这类给 Agent 匹配用的尾巴，它不是给人读的说明。
    - 开头的纯标签句（如「项目表达教练。」）直接丢掉，它不含信息。
    - 按句子累加，直到达到 target 字，避免表格里只剩半句话。
    - 超长时退到最近的标点处截断；断在句末就不加省略号，断在句中才加。
    """
    desc = re.split(r"触发词[：:]", desc)[0].strip()
    if not desc:
        return ""

    sentences = [s.strip() for s in re.split(r"(?<=[。；])", desc) if s.strip()]
    # 丢掉开头的纯标签句：短、且没有逗号（有逗号说明它本身在讲事）
    while len(sentences) > 1 and len(sentences[0]) < 12 and "，" not in sentences[0]:
        sentences.pop(0)

    out = ""
    for s in sentences:
        if out and len(out) >= target:
            break
        out += s
    out = out.rstrip("；，、 ")

    if len(out) <= limit:
        return out if out.endswith("。") else out + "。"

    cut = max(out.rfind(p, 0, limit) for p in "。；，、")
    if cut < target // 2:
        return out[:limit].rstrip("；，、 ") + "…"
    head, mark = out[:cut], out[cut]
    return head + "。" if mark == "。" else head + "…"


def collect_meta(skill_dir: Path) -> dict:
    md = (skill_dir / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    name_m = re.search(r"^name:\s*(.+)$", md, re.M)
    desc_m = re.search(r"^description:\s*(.+)$", md, re.M)
    desc = desc_m.group(1).strip() if desc_m else ""
    desc = shorten_desc(desc)
    files = sum(1 for p in skill_dir.rglob("*") if p.is_file())
    kb = sum(p.stat().st_size for p in skill_dir.rglob("*") if p.is_file()) / 1024
    return {
        "name": name_m.group(1).strip() if name_m else skill_dir.name,
        "desc": desc,
        "files": files,
        "kb": f"{kb:.0f}KB",
    }


def leak_scan(root: Path, patterns: list[tuple[str, str]]) -> int:
    hits = 0
    for p in root.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in TEXT_EXT:
            continue
        rel = p.relative_to(root)
        if SCAN_SKIP_DIRS.intersection(rel.parts):
            continue
        if rel.as_posix() in SCAN_SKIP_FILES:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for pat, label in patterns:
            for m in re.finditer(pat, text, re.I):
                hits += 1
                line_no = text[: m.start()].count("\n") + 1
                print(f"  [残留/{label}] {rel}:{line_no}  {m.group(0)!r}")
    return hits


def write_lf(path: Path, text: str) -> None:
    """按 LF 写文件。Python 3.9 的 Path.write_text 不支持 newline 参数，故用 open 显式指定。"""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def main() -> int:
    patterns = list(LEAK_PATTERNS) + BUILTIN_LEAK_PATTERNS
    if "--readme-only" in sys.argv:
        dirs = sorted(d for d in OUT.iterdir()
                      if d.is_dir() and (d / "SKILL.md").is_file()) if OUT.is_dir() else []
        if not dirs:
            print(f"未找到 skill：{OUT}")
            return 1
        skills = []
        for d in dirs:
            meta = collect_meta(d)
            meta["name"] = d.name
            skills.append(meta)
        skills.sort(key=lambda s: s["name"])
        write_lf(REPO / "README.md", build_readme(skills))
        print(f"已按仓库自身 skills/ 重生成 README：{len(skills)} 个 skill")
        return 0
    if "--check" in sys.argv:
        if _RULES_MISSING:
            print("未找到 tools/rules_local.py，仅执行内置规则（私网 IP / 内网域名 / 带账号的仓库地址）。")
            print("要检查组织专有的姓名与产品名，请先 cp tools/rules_local.example.py tools/rules_local.py 并填写。")
        print(f"扫描 {REPO}")
        hits = leak_scan(REPO, patterns)
        print(f"残留命中 {hits} 处")
        return 1 if hits else 0

    if _RULES_MISSING:
        print(
            "缺少替换规则 tools/rules_local.py，不能生成（否则会把未脱敏内容写进仓库）。\n"
            "做法：cp tools/rules_local.example.py tools/rules_local.py，按自己环境填写后再运行。"
        )
        return 1

    dirs = iter_skill_dirs()
    if not dirs:
        print(f"未找到 skill：{SRC}")
        return 1

    OUT.mkdir(parents=True, exist_ok=True)

    skills: list[dict] = []
    written: set[Path] = set()
    for d in dirs:
        new_name = RENAME.get(d.name, d.name)
        dst_dir = OUT / new_name
        for src_file in d.rglob("*"):
            if not src_file.is_file():
                continue
            rel = src_file.relative_to(d)
            dst = dst_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src_file.suffix.lower() in TEXT_EXT:
                text = src_file.read_text(encoding="utf-8", errors="replace")
                write_lf(dst, sanitize_text(text))
            else:
                shutil.copy2(src_file, dst)
            written.add(dst)
        meta = collect_meta(dst_dir)
        meta["name"] = new_name
        skills.append(meta)

    # 清理上次生成、这次已不存在的文件。
    # 不删整棵 skills/：一是误删代价大，二是 diff 会变成「全删全增」，看不出真实改动。
    for p in sorted(OUT.rglob("*")):
        if p.is_file() and p not in written:
            print(f"  移除过期文件 {p.relative_to(OUT)}")
            p.unlink()

    skills.sort(key=lambda s: s["name"])
    write_lf(REPO / "README.md", build_readme(skills))
    print(f"已生成 {len(skills)} 个 skill -> {OUT}")

    hits = leak_scan(REPO, patterns)
    print(f"残留敏感词命中 {hits} 处")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())

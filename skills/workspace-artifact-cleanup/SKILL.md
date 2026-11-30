---
name: workspace-artifact-cleanup
description: 清理开发工作区里越积越多的一次性产物（探针脚本、_verify-* 验证目录、_*-backup 备份、临时 json/diff、commit-msg/pr-desc 草稿），按「扫描分类 → 同盘隔离 → 出清单 → 用户确认 → 永久删除」五步走，全程可还原、可审计。触发词：清理工作区、清理产物、删掉旧文件、目录太乱、磁盘满了、清理临时文件、cleanup 产物。
agent_created: true
---

# 工作区一次性产物清理

目标目录是 **项目工作区**（如 `${WORKSPACE}`），不是个人目录（桌面/下载/文档）。
个人目录不归本 skill 管，需要时单独确认处置方式，本 skill 不覆盖。

核心原则：**先扫描、后隔离、再确认、最后才删**。中间必须留一个可还原的隔离态，
不允许"扫完直接 rm"。

## 一、扫描：按名称特征分类，mtime 只作参考

```bash
python <本技能目录>/scripts/scan_cleanup.py --root "$WS"
# Windows PowerShell：
# $env:WS = "D:\work\my-project"; python <本技能目录>\scripts\scan_cleanup.py --root $env:WS
# 需要同时看保留项：加 --all；需要机器可读：加 --json
```

脚本是纯 Python、跨平台、**默认 dry-run，只扫描不删除**。输出三档：

- `CANDIDATE`：明确符合一次性产物特征；
- `REVIEW`：疑似但含内容型文件、可能在用的 `_verify-*`、或嵌套 `.git`，必须人工确认；
- `KEEP`：默认不显示，加 `--all` 才列出。

`WS` 未设置且未传 `--root` 时，脚本会直接报「未设置工作区根目录」并退出，不会抛 `KeyError`。

判「这东西还要不要」只问两个问题：

1. **有没有别的脚本/技能还引用它**（`grep -rn -F "<目录名>" --include='*.sh' --include='*.py' --include='*.md' .`，
   排除记忆笔记目录与隔离目录本身——记忆笔记只算留痕，不算引用）
2. **里面有没有远端不可复得的提交**（对每个含 `.git` 的候选仓：
   `git -C <repo> branch -r --contains $(git -C <repo> rev-parse HEAD)`，
   能列出来源分支 ⇒ 可删；无 upstream 且远端无对应 ref ⇒ 先单独问用户）

## 二、分类：按"可复得性"分三档

| 档 | 典型 | 处置 |
|---|---|---|
| 可删（廉价复得） | `_verify-YYYYMMDD/`、`_probe-*/`、`_*-backup-*`、`_diag/`、`.tmp-*`、`analyze*.cjs`、`probe_*.mjs`、`tc_*.json`、`commit-msg-*.txt`、`pr-desc-*.txt`、`_review-*.diff` | 进隔离区 |
| 保留（内容型交付物） | 一切 `.md` / `.html` / `.svg` 报告、手册、架构图、命令单、评审记录 | 不动 |
| 保留（可复用工具） | `demo-*.sh`（演示开关）、`submit-*.sh`、`_deploy_exec.sh`、`sync-*.sh` | 不动 |

判定要点：

- **扩展名不等于性质**：`commit-msg-*.txt` / `pr-desc-*.txt` 是喂给 `git commit -F` 的草稿，可从 git 历史与 PR 页面复得 ⇒ 可删；但 `architect-brief-*.txt` 是内容 ⇒ 留。
- **目录里只有一份 html 的**（如 `_adapter-design/converter-story.html`）⇒ 按内容型保留，整个目录别动。
- **正在用的 `_verify-*/` 要排除**（可能装着当日待粘贴的 PR 描述、脚本）⇒ 删除前对隔离清单逐项再想一次。

## 三、隔离：同盘带日期目录，原名平铺

```bash
T="_cleanup-trash-$(date +%Y%m%d)"; mkdir -p "$T"
# 用 python 搬，别用 bash 循环（见「坑」）
```

理由：用户明确要求"可还原"。平铺原名 ⇒ 搬回即还原。分批时开子目录
（`$T/_postMMDD/`）区分窗口，清单也分开出。

**用 Python 而非 `mv` 循环**，因为文件名可能含空格、全角冒号、私有区字符：

```python
import os, shutil
ROOT = os.environ.get("WS")
if not ROOT:
    raise SystemExit("请先设置 WS 环境变量（项目工作区根目录）")
TRASH = "_cleanup-trash-" + os.environ.get("TRASH_DATE", "20260930")  # 换成实际日期
DEST = os.path.join(ROOT, TRASH, "_post" + os.environ.get("TRASH_DAY", "0930"))
NAMES = ["<目录或文件名>"]               # 显式名单，禁通配
for name in NAMES:
    src = os.path.join(ROOT, name)
    if os.path.exists(src):
        shutil.move(src, os.path.join(DEST, name))
```

## 四、出清单 + 让用户拍板

清单写进项目产物目录（如 `_verify-*/cleanup-manifest-YYYYMMDD*.md`），列
`名称 / 类型 / 体积 / 原路径`，并按"可删除 vs 保留"分段。

给用户的选项要**带体积和风险**，让他一次选到位，例如：
只删一次性目录 / 目录+散落文件 / 连报告文档一起删。推荐项标注 `(推荐)`。

## 五、永久删除

只有拿到用户明确确认（如"永久删除"）才执行，且**只删隔离目录这一个路径**：

```python
import os, shutil
WS = os.environ.get("WS")
if not WS:
    raise SystemExit("请先设置 WS 环境变量（项目工作区根目录）")
TRASH = "_cleanup-trash-" + os.environ.get("TRASH_DATE", "20260930")
target = os.path.join(WS, TRASH)
# 守卫：只允许删工作区内、且目录名以固定前缀开头的隔离目录
assert os.path.basename(target).startswith("_cleanup-trash-"), "拒绝删除非隔离目录"
assert os.path.commonpath([os.path.abspath(target), os.path.abspath(os.environ["WS"])]) \
    == os.path.abspath(os.environ["WS"]), "拒绝删除工作区之外的路径"
shutil.rmtree(target)
```

删完做三件收尾：① `df -h` 报释放量；② 给清单补一行
「状态：已于 <时间> 永久删除，本清单仅作留痕」——否则下一个人会照着清单去还原一个不存在的目录；
③ 工作日志记一笔（工作区里的日志文件，如 `memory/YYYY-MM-DD.md`）。

## 坑

- 🔴 **有些 PowerShell 沙箱禁 `Add-Type`** ⇒ `Microsoft.VisualBasic.FileIO.FileSystem` 的"删到回收站"
  那条路不可用，别白试。用同盘隔离目录替代，别无脑改 `Remove-Item` 直删。
- 🔴 **不要手写 `for x in $(ls -1A)` 或依赖 `find -printf`/`date -r`/`du -sh`**：这些命令在 Windows 原生 shell 下不可用，
  且带空格的文件名会被单词切分。统一用 `scripts/scan_cleanup.py`（`os.scandir`/`os.walk` + `stat`）。
- 🔴 **文件名里的 `**` 可能是私有区字符 `U+F02A`**（Wingdings 星号），肉眼看着像星号，
  按 `**` 匹配必然落空。判真名：`python -c "print(repr(name))"`。
- 🔴 **`ls` 报的体积 ≠ 实际占用**：块对齐会让目录体积偏大；脚本按文件 `stat` 求和，报告里注明口径即可。
- 🔴 清单里写路径时必须转义反斜杠，`newline="\n"` 显式指定，避免 Windows 上写成 CRLF 污染 diff。

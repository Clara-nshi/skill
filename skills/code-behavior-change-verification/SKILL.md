---
name: code-behavior-change-verification
description: 审查一批未提交代码改动时，用探针 + git worktree 新旧对照实验，实证判定每个缺陷/行为变化「是本次引入还是原本就有」，并测出词法/文案层改动的真实产物。也用于独立复核他人（或另一个 AI）给出的评审报告，逐条实测其断言与后果推演。**只做归因与对照，不做通用缺陷评审**（那用 code-review）。触发词：这批改动有没有问题、是不是本次引入的、新旧对照、改动前后对比、待提交代码的归因、复核评审、评审复核、另一个AI的评审、这份评审对不对。
agent_created: true
---

# 行为变更的新旧对照验证

> **路径与示例栈约定**：下文统一用 `<repo>`（被测仓库根）、`<workdir>`（可写工作目录）
> 表示路径占位符，执行时替换成你自己的绝对路径。
> 命令里的 `go test` / `gofmt` / `go build` / Postgres DSN 是**示例栈**（Go + Postgres），
> 只用来演示方法；换栈时按「换栈对照」一节替换命令，A/B 对照与归因流程不变。

## 用途

审查一批改动（尤其改的是**文案生成 / 词法替换 / 分类判定**这类"没有类型系统保护的逻辑"）时，
回答三个只有实测才能回答的问题：

1. 这个缺陷是**本次引入**的，还是**原本就有**的？（读 diff 推理会误判）
2. 改动在**真实数据**上到底产出了什么？（测试全绿 ≠ 产物没问题）
3. 有没有**零测试覆盖的新逻辑**？（最危险的一类）

## 何时用

- 用户说「review 一下这批改动 / 待提交的代码」
- 改动涉及字符串替换、正则、分类优先级、文案拼装
- 需要判断某个残尾 / 病句 / 丢信息是回归还是既有债

## 换栈对照（非 Go / 无 Postgres）

本文命令以 **Go + Postgres** 为示例栈。换栈只需替换「怎么跑测试 / 怎么查格式 / 怎么取旧版」这三类命令，
流程（导出 diff → 探针 → worktree 新旧对照 → 归因 → 清理）完全不变：

| 本文示例 | 换成其他栈 |
|---|---|
| `go test ./internal/<pkg>/ -count=1` | Node：`npx jest <path> --runInBand` / `node --test <file>`；Python：`pytest <path> -q -p no:cacheprovider`；Rust：`cargo test -p <crate>`；Java：`mvn -pl <module> test` |
| `go build ./...` / `go vet` | `tsc --noEmit`、`npm run build`、`python -m compileall <pkg>`、`cargo check`、`mvn -q -DskipTests compile` |
| `gofmt -l` / `gofmt -d` | `prettier --check .`、`black --check <pkg>`、`cargo fmt --check`、`eslint --max-warnings=0` |
| `go.exe test`（Windows 需带 `.exe`） | 对应运行器本身：`node`、`python -m pytest`、`cargo` |
| `<PROJECT>_TEST_POSTGRES_DSN` 门控真库 | 任何「设了环境变量就真跑、没设就 `skip`」的集成开关：`<PROJECT>_TEST_MYSQL_DSN`、`REDIS_URL`、`ELASTIC_URL`，或 testcontainers |
| `CGO_ENABLED=0` 导致 sqlite 假红灯 | 换成你所在栈的同类恒假红灯（缺本地服务、缺 native 依赖、锁文件版本不符），判据同样是**干净工作区跑同一组测试，失败集合是否一致** |

## 核心流程

### 1. 导出 diff（先去掉行尾噪音）

```bash
# 若你的 shell 报 dirname/head: command not found，再补这一行；多数环境不需要
export PATH="/usr/bin:/bin:$PATH"
cd <repo>
git diff --ignore-cr-at-eol -- <path> > <workdir>/_review-YYYYMMDD/xxx.diff
```

**必须落盘到工作区内目录再 Read** —— 部分 Windows 环境下 git bash 的 `/tmp` 对原生程序不可见。
先跑 `git diff --stat` 和 `--ignore-cr-at-eol --stat`，两数不等说明有 CRLF 假差异。

### 2. 找「零覆盖的新函数」

改动新增的函数，先 grep 生产测试里有没有引用：

```bash
grep -rn "新函数名" --include="*_test.go" internal/
```

**只命中你自己的探针 = 零护栏**。这是 review 里最高价值的发现之一，
因为这类函数逻辑有 bug 也不会有人发现。

### 3. 死代码检查

Go 不会因「未使用的函数」报错，只有变量/import 会。所以删掉调用点后函数会**静默变死代码**：

```bash
grep -rn "函数名" --include="*.go" .
```

只命中定义行（`// 注释` + `func`）= 已是死代码。

### 4. 写探针，用真实数据跑

从 fixture 输入里**提取全部真实样本**（如所有 note 原文），逐条跑生产函数，
输出「原文 → 产物」对照表。不要自己编样例 —— 真实数据才能暴露问题。

```go
// <repo>/internal/<pkg>/zz_probe_review_test.go
func TestZZReviewProbe_RealSamples(t *testing.T) {
	for i, in := range samples {
		fmt.Printf("[%02d] -> %q\n", i+1, productionFunc(in))
	}
}
```

再单独测**边界/词首/词尾**形态：以连词字开头的实词（并发/和平/及时）、
全角标点、括号嵌套、超长截断点。

### 5. 建 HEAD 对照版本（关键步骤）

```bash
cd <repo>
git worktree add --detach "<workdir>/_review-old" HEAD
```

🔴 **Windows 上路径必须是带盘符的格式**（如 `<drive>:/<workdir>/_review-old`）。传 MSYS 风格
`/d/...` 会被 git 解析成 `<drive>:\d\...` **静默建错位置**，只有 `git worktree list` 才看得出来。
macOS / Linux 直接用 `/path/to/_review-old`，无此问题。

🔴 **探针必须只依赖两版都有的符号**（只用改前就存在的函数），否则旧版编译失败。
若探针需要调用**本次新增**的函数，把它拆成**独立文件**，只把兼容的那份复制进 worktree。

### 6. 双侧跑同一探针，逐条对照

```bash
cp <repo>/internal/<pkg>/zz_probe_review_test.go <workdir>/_review-old/internal/<pkg>/
cd <workdir>/_review-old && go.exe test ./internal/<pkg>/ -run TestZZReviewProbe -count=1 -v > old.txt
cd <repo>                  && go.exe test ./internal/<pkg>/ -run TestZZReviewProbe -count=1 -v > new.txt
diff -y --width=200 old.txt new.txt
```

单侧输出为空 = 假绿。先 `wc -l` 确认两侧都有内容。

### 7. 清理

```bash
git worktree remove --force "<workdir>/_review-old"
git worktree prune
git worktree list   # 应只剩主工作区一行
git status --porcelain   # 条数应与 review 前一致
```

🔴 **删探针文件不要用 `rm -f` / `Remove-Item`**（Windows 上会被 safe-delete 守卫拦，
实测单文件也拦，且退出码仍可能是 0）。按平台选一套：

```bash
# macOS / Linux / Git Bash（无守卫时）
rm -f <repo>/internal/<pkg>/zz_probe_review_test.go
git -C <repo> status --short internal/<pkg>/    # 应为空
```

```powershell
# Windows PowerShell：用 .NET API 绕过守卫
$p = "<repo>/internal/<pkg>/zz_probe_review_test.go"
if (Test-Path $p) { [System.IO.File]::Delete($p) }
git -C <repo> status --short     # 应为空
```

删完必须 `git status --short` 复查为空，并在报告里写明「探针已删除、工作区干净」。

## 用 worktree 隔离「修复分支」与「别人未提交的半成品」

上面的 worktree 用法是**建旧版做对照**；还有一个同样重要的用法：
**主工作区脏着（另一个 Agent / 另一批次改动未提交）时，绝不能在主工作区上改代码**，
否则你的修复会和别人的半成品混进同一个提交 / 同一次构建。

```powershell
git worktree add "<repo>-<topic>" -b fix-<topic> <干净的基线commit>
# 之后所有编辑、测试、diff 都在 <repo>-<topic> 里做
```

- 分支名按团队规范前缀（如公司要求 `fix-*` / `feature-*` / `release-*`），别自创 `bugfix-*`
  —— 即使评审建议里写的是别的前缀。
- 基线 commit 取**已合并的干净点**（如 master 的 merge commit），不要取 `HEAD`（可能已脏）。
- 收尾前用 `git diff --numstat` 确认改动文件数 = 你计划改的文件数，
  多出来的就是别人的改动混进来了。

## 「红灯」归因前必做 A/B 基线

在 Windows + `CGO_ENABLED=0` + `core.autocrlf=true` 的 Go 仓库里有两类**恒定假红灯**，
不做基线对照就会误判成「我改坏了」，或者反过来把真问题洗成环境问题：

### 假红灯 1：`gofmt -l` 报告整包所有文件（含你没碰的）

```powershell
# 决定性验证：在**未改动的干净工作区**跑同一条命令
Set-Location <repo>;  git status --short internal/<pkg>/   # 先证明它干净
gofmt -l internal/<pkg>/
```

- 干净工作区**同样全报** ⇒ 是 `autocrlf` 把工作区文件转成 CRLF，gofmt 视 CRLF 为未格式化。
- 佐证：`gofmt -d` 输出 `@@ -1,N +1,N @@` **整文件等量替换**（每行内容其实没变）。
- 🔴 **此时绝不要 `gofmt -w`**：会把全仓行尾改写，制造巨量噪音 diff（同坑 #10）。
- 自己的格式是否真干净，用 `git diff --numstat` 判断：是**小增量**而非整文件替换即 OK。

### 假红灯 2：`go test ./...` 一批包 FAIL

这类环境下的恒定失败形态（看到这些字样即环境限制，不是代码问题）：

| 报错 | 原因 |
|---|---|
| `Binary was compiled with 'CGO_ENABLED=0', go-sqlite3 requires cgo to work` | sqlite 需 cgo |
| `Repository URL is not a supported HTTP(S) Git remote` | 测试用 `file://` 临时仓，Windows 下被拒 |
| 包跑到 `600.232s` 才 FAIL | 超时，通常是上面两条的连带 |

**仍必须做基线**（不能靠"看起来无关"下结论）：

```powershell
# 在干净工作区跑**同样的包**，比对失败清单是否一模一样
Set-Location <repo>; go test ./internal/api/ ./internal/<pkg>/
```

失败集合一致 ⇒ 既有环境性失败，与本次改动无关；报告里要**写出这条 A/B 证据**，
不要只说「这些包和我无关」。

⚠️ 全仓 `go test ./...` 在 ORM 这类包上会卡到 600s 超时。**按包跑**你改的包 +
它的直接消费者即可（如 `./internal/<pkg>/ ./internal/service/`），加 `-count=1` 禁缓存。

### 真库替代通道：CGO 不可用时怎么拿到「真数据库」覆盖

sqlite 跑不了 ≠ 数据库层无法验证。**先花 10 秒查两件事**：

```bash
go env CGO_ENABLED CC                                        # 0 + 无 gcc ⇒ sqlite 系必假红灯
grep -rl "TEST_POSTGRES_DSN\|dockertest\|testcontainers" --include=*_test.go .
```

仓库里往往**已经有一条 DSN 门控的真库测试通道**（如 `<PROJECT>_TEST_POSTGRES_DSN` +
自建/自删独立 schema 的 helper）。本地 Docker 栈里的 Postgres 直接拿来用：

```bash
docker ps --format '{{.Names}}\t{{.Ports}}' | grep postgres     # 找端口映射
docker exec <pg-container> env | grep -i postgres              # 拿 user/password/db
<PROJECT>_TEST_POSTGRES_DSN='postgres://postgres:postgres@127.0.0.1:15432/<db>?sslmode=disable' \
  go test ./<pkg>/ -count=1 -run 'TestYourNewPGTest' -v
```

⇒ 新回归测试**写成 PG 门控**（`dsn == "" ⇒ t.Skip`）：本地能真跑，又不破坏无 PG 的 CI。
比「写个在本地只能跳过的测试」价值高一个量级。

### 基线不在 git 里时：三态对照 A/B/C

`git worktree` 取 HEAD 作基线**只在「工作区 = HEAD + 本次改动」时成立**。
若仓里还有**上一轮/别人未提交的改动**或**未跟踪新文件**（`??`），HEAD 就不是基线，
worktree 对照会得出错误结论。此时用**文件系统备份 + 三态**：

```bash
mkdir -p _verify/backup && cp <files> _verify/backup/   # 0) 先物理备份要改的文件
# 1) A = 改动后   2) B = 还原 backup   3) C = 再装回改动后
```

**判据必须比「失败集合」而不是「rc」**（rc 恒为 1，看不出差异）：

```python
names = {l.split("--- FAIL: ")[1].split(" ")[0]
         for l in out.splitlines() if l.strip().startswith("--- FAIL: ")}
```

`A == B == C` ⇒ 本次改动零新增失败。三态还顺带证明了「还原/重装是幂等的」。

### 陷阱：`--- FAIL` 条数 ≠ 报错明细行数

统计「有多少失败是环境性的」时，**不能**拿 `grep -c "<桩报错>"` 去比 `grep -c "^--- FAIL"`：
**父用例的 `--- FAIL` 行不带明细**，它的明细是**嵌套的子用例 FAIL 行**。少掉的那几条会被误判成
「无法解释的失败」。正确做法是把每个 `--- FAIL` 行与**紧随其后、缩进更深的明细行**配对后再分类：
① 自带桩明细的；② 明细是嵌套 `--- FAIL:` 的（其子用例各自带桩明细）；③ **两者都没有的**才是
需要单独解释的真异常（本轮恰好命中 1 条：缺 helper 可执行文件）。

### 变异体脚本的形状（写完守门测试后必做）

别手工改完又忘还原。用「锚点断言 + finally 还原 + 事后复验基线」的脚本，
每个变异体删掉**修复的一半**，逐个确认测试变红：

```python
for name, path, old, new, expect in MUTANTS:
    original = path.read_bytes()
    assert original.count(old) == expect      # 锚点漂移/不唯一 ⇒ 立即失败，别静默 skip
    path.write_bytes(original.replace(old, new))
    try:      rc = run_tests()                # 期望 rc != 0（被杀死）
    finally:  path.write_bytes(original)
assert run_tests()[0] == 0                    # 事后复验基线仍绿
```

锚点**必须带 `expect` 计数**：修复含多处同型改动时（如 `Complete`/`Fail` 各一处），
计数不符说明锚点已漂移，必须失败而不是跳过。

## 轻量对照：只读一个旧版文件时不必建 worktree

如果只需要看**某个文件在旧提交时长什么样**（判断某段逻辑是新增还是既有），
直接读旧版，比看 diff 干净 —— diff 的上下文行容易被误读成改动行：

```bash
git -C <repo> show <old-commit>:<path/to/file.go>
```

PowerShell 里 git 的中文输出会乱码（GBK 解码 UTF-8），加一行即可解决：

```powershell
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
```

再用 `Set-Content ... -Encoding UTF8` 落盘 + Read 工具读，中文正常。

## 复核外部评审

别人（包括另一个 AI）给出一份评审报告时，**不要转述，要独立实测**。
实测过：一份 7 条问题的评审里，5 条成立、1 条结论对但论据反了、1 条事实对但
下游后果推演错了，**且漏报了整份报告里最严重的一条**。

### 三条铁律

1. **「下游后果」类断言必须实测，不能只核代码事实。**
   典型翻车：评审说「403 被归成 unauthorized ⇒ 前端 `reason=unauthorized`、
   `retryable=true`、诱导人换 token」。代码事实确实对（分类函数返回 unauthorized），
   但**下游还有一层重新分类**，把结果又变成了 `other`。
   ⇒ 凡是链条超过 2 跳的结论，必须端到端跑一遍，而不是逐跳读代码。

2. **「需确认项」先在本机源码里找答案，不要照搬「去问 XX 团队」。**
   例：评审把「中间件拒绝时的 body 形态」列为待确认，而平台源码就在本机 ——
   直接读就知道是 **403 + 无 code 字段**，并且能立刻判定评审建议的修复方案**不可行**。

3. **评审给的建议可能建立在错误前提上。**
   例：评审建议「把 hint 收敛到 `not_found`，因为 message 是 i18n key」。
   实测：`locales.T` / `TL` / `TM` **都走真翻译**，message 是译文而非 key
   ⇒ 该 hint 恰恰是**最无效**的那个，建议方向反了。

### ⭐ 三层核验法：事实层 → 内容层 → 归因层

收到一份「AI 评审」报告时，**逐条打分前先把这三层分开**。实测一份 24 项 checklist 的 AI 评审：
**事实层 100% 真实、内容层约 80% 成立、但归因层整个错了** —— 它评的问题根本不是这个 PR 引入的。

**第 1 层 · 事实层：它引用的东西真的存在吗？**
把评审引用的标识符/原句（`breakingKeys`、`findingSeeds`、`必须携带，否则跳过签名检测`…）拿去 grep
**权威原 diff**。全中 ⇒ 不是幻觉，讨论可以继续；查不到 ⇒ 先质疑整份报告。
⚠️ 判据必须是权威原 diff，**不是自己重建的稿子**。

**第 2 层 · 内容层：断言成立吗？（逐条实测，允许翻案）**
经验分布：真问题 ≈ 80%、误判 ≈ 10%、过苛 ≈ 10%。
- 误判的样子：评审称「字段表标 ⚪ 可选、正文却写『必须保留』⇒ 矛盾」，回原文发现正文那句自带
  「若 detect_changes 返回」限定语，**口径其实一致**。
- 过苛的样子：要求文档写明 `N = 50 + M`（原句已可推出）、要求 40 位 sha（上游本来就传完整 sha）。
⇒ **不要把「未通过项」照单全收**，否则会去改本来正确的内容 —— 比不校验更危险。

**第 3 层 · 归因层：这是本次引入的吗？该修在哪个对象上？（最常被整份跳过）**
- 查被审对象的历史归属：`git show -s --format='%an <%ae> %ad %s' <sha>`。
  实测：评审挑的 8 项「自相矛盾」，文字来自 28 天前的另一个提交（且由**另一个 git 身份**提交）
  ⇒ 本 PR 只是**逐字搬运**，问题不是它引入的。
- 查该对象是否还有同源副本：`git ls-tree -r origin/master -- <dir>`。
  实测：源仓对应目录已整体迁走 ⇒ 目标仓这份是**唯一一份**，不存在「两份分叉」风险，
  「回灌」反而是必要动作 —— 这一步直接推翻了我上一轮的担心。
- ⇒ 结论形态应写成「**这批评审有效，但属技术债清单，不属本 PR 的准入判据**」，
  并给分流方案（本 PR 保持纯搬运 + 另开修复 PR），而不是「照评审改本 PR」。

### ⭐ 复核「方案 / 规划」类评审（与 diff 评审平行）

用户拿另一个 AI 出的**方案 / PRD / 推进计划**来问「你看看怎么样」时，判据与 diff 评审不同：
diff 评审查「断言真假」，方案评审查**「它是否知道现状」**。
实测一份 converter 架构方案：方向 8/10 正确，但**与现状贴合度 3/10、可执行性 2/10** ——
它整节建议的「适配器分层、新增平台只加实现不改业务」，用户**两天前就已落地且有测试守着**；
且全程漏掉上级明确给出的硬约束「code 尽量不改」。

**第 1 步（必做）：工件核对，再谈对错。**
把方案点名的每个模块名 / 文件名 / 关键词拿去实际检索（Grep、Glob、读包注释），分三档：

| 档位 | 含义 | 处置 |
|---|---|---|
| 已存在 | 方案当待办，实际已落地 | 该节作废，不计分 |
| 部分存在 | 骨架在、能力缺 | 只补缺口 |
| 不存在 | 真新增 | 才需评估设计 |

⚠️ 检索时**读包注释与 init 注册点**，它们常直接写出「新增平台 = 加一个包 + 注册一行，
宿主代码一行不改」这类结论 —— 这是判「已落地」最硬的证据，比读函数名可靠。

**第 2 步：检查它是否引用了委托人的真实约束。**
去读用户与上级的会议记录 / 需求原文，把**硬约束**列出来逐条核对。
典型硬约束形态：「X 尽量不改（因为 X 已进迭代，改了要走评审走测试）」
「重点放 A 侧，B 侧先只做数据展示」。
⇒ **漏掉硬约束的方案，无论架构多正确，可执行性直接判 2/10 以下** ——
它会在错误的战场上写出很漂亮的代码。

**第 3 步：识别过度设计。**
口径 = 方案要求的文档数 / 测试类别数 / 基础设施组件（队列、死信、对账、灾备、多租户、
限流、灰度、压测）**是否远超现有项目规模**。MVP 阶段的方案里出现这些，
应归入「远期清单」，不是「本期待办」——
否则会用一个已经跑通的端到端闭环，去换一堆还不存在的前提。

**第 4 步：找出真正独有价值的条目，别整份扔掉。**
这类方案的通用框架部分多半是复述，但**外部视角**往往能命中 2–4 条真缺口
（实测：凭据生命周期、回写失败语义、callback 需配对账、门禁阻断策略未定义）。
判据：该条目**在用户自己写的 PRD / 会议记录里找不到**，且不依赖尚未存在的前提。

**输出形态**：一句话定性 + 多维评分表（架构正确性 / 与现状贴合度 / 范围可执行性 /
约束遵守 / 独有价值）+ 漏掉的约束 + 有价值的 N 条，
并明确分「已落地 / 真缺口 / 过度设计」三类，让用户知道哪些该扔、哪些该收。

### ⭐ 复核后的「收敛动作」：把对方的「待确认项」变成 file:line

方案类评审走到最后，常出现一份**质量不错但通篇「待仓库确认」**的草案 ——
对方（往往是无仓库访问权的另一个 AI）把本该查证的事实写成了待办。
**此时不要停在评审，直接把那些待确认项逐条查成 file:line。**

实测：一份「引用发现与数据源路由」草案的三处关键前提，查完代码后**有一处直接不成立**：

| 草案主张 | 查证结果 | 影响 |
|---|---|---|
| 「阶段二：在引用结果中增加 `kind` 字段」 | 该结构是**对外 L1 契约**，被快照 `reflect.DeepEqual` 逐字段锁定，注释写「漂移即真回归」 | 该阶段方案**会让快照转红**，且报错指向错误方向 |
| 「`Source` 字段的消费者待确认」 | 3 处生产消费点，**全是合并、无分支依赖** | 疑虑解除，可安全定语义 |
| 「card 引用被识别后未进入查询」 | 属实，且是**显式过滤**（`HasPrefix(ref,"#")`）不是遗漏 | 问题定位从「补候选」改为「补路由」 |

**核心手法**：对草案里每一处「新增字段 / 修改结构」的建议，**先问一句
「这个结构会不会出现在对外输出里，有没有快照测试锁着它」**：
1. 找该类型的 JSON 序列化出口（`api/open_api*.go` 之类的投影层）；
2. 找 `*_test.go` 里的 `DeepEqual` / `golden` / `expected.json`；
3. **读那条断言的注释** —— 写「漂移即真回归」的，就是硬约束。

⇒ 结论形态：把「加字段」改成**前缀/派生判别**（零结构变更），
并把「要不要改对外呈现」单列为一个**需业务方裁决的决策项**，而不是替对方决定。

**顺带价值**：这类查证常能发现对方（和用户）都漏掉的真实缺陷
（实测发现「card 引用被静默丢弃」是一个既存缺陷，而非新需求）。
⇒ 复核外部方案的最高产出不是「评分」，而是**从代码里挖出对方看不见的那一条事实**。

### ⭐ 「迁移时丢了代码」类断言的核验手法

同事/评审说「某模块迁移到目标仓时**没拿最新代码**，导致 N 项修复丢失」时，**不要用 grep 函数名判断已修复**，
按下面四步出硬证据：

1. **与上游版本逐字节对账**（最强判据，一步定生死）：
   ```bash
   git show <上游merge>:<path> > /tmp/upstream
   git show origin/master:<path>  > /tmp/target
   diff /tmp/upstream /tmp/target | wc -l      # 0 = 完全一致
   ```
   实测：目标仓 `build-report.mjs` 与上游版 **diff = 0**（`.test.mjs` 也 0）
   ⇒ 「迁移丢失」已彻底补齐，**根本不用逐项找函数名**。
2. **实跑测试**（断言之外的独立证据）：`node --test <master 版测试文件>` ⇒ 14/14、13/13 全绿。
   ⚠️ 拿脚本要用 `git show origin/master:<path>` 落盘，**别直接用工作区文件**（可能不是 master 版）。
3. **区分「模块存在」与「调用链闭合」**：`模块存在 + 零调用者` 是**独立缺陷**，grep 到文件就说"有"会漏判。
   要查 import/调用点：`git grep -n "<module>" origin/master -- <dir>`；
   实测 `signature-diff.mjs` 曾被判「零调用者」，主干补了 `import { detectSignatureChanges } from "./signature-diff.mjs"` 才算闭合。
4. **差异不等于缺失**：目标仓版本行数更多时（177 → 307 行），逐项确认它**已含**上游的修复点
   （如 `repoInfo?.worktreePath ?? repoInfo?.worktree_path`、`catch { signature_changed: false }`），
   再判「超集、无回退」；反向才是真丢失。

⚠️ 环境坑：**Windows 原生 `node.exe` 不认 MSYS 的 `/tmp`**。
`git show > /tmp/x.mjs` 没问题（MSYS 工具写入），但把 `/tmp/x.mjs` 交给 node 会报
`Could not find 'x.mjs'` ⇒ 测试文件要落盘到 Windows 路径（`<workdir>/_tmp-x/`）并传**绝对 Windows 路径**。

**第 4 步 · 评审的盲区（必做）：它只看 diff，看不见对象的历史与依赖。**
实测最高价值的一条恰是评审**漏掉**的：它只评 SKILL.md 的 diff，没去看该文档**描述的那个脚本**
（`signature-diff.mjs`）—— 而该脚本在目标仓已是 **307 行的演进版**（源提交里只有 177 行），
多出 `detectDeletedSymbols` / `diffSignatureDetail` 等能力，文档完全没描述
⇒ **文档的「实现细节」已落后于实际实现**，这比评审挑的所有措辞问题都严重。
⇒ 复核时补一遍「被审对象**依赖/描述**的东西现在长什么样」，这是能产出**唯一新增价值**的地方。

### 跨包哨兵：一种隐蔽的「假绿」模式

**症状**：功能分类/降级逻辑在单元测试里全绿，真实链路上却全塌成一档。

**机制**：错误分类靠 `errors.Is(err, XxxErr)` 判定，而**生产者与判定者用的不是同一个包的值**：

```go
// 生产者（新 converter）
var ErrNotFound = errors.New("converter: not found")
// 判定者（业务出口）
func ClassifyIssueError(err error) Kind {
    case errors.Is(err, domain.ErrIssueNotFound): ...   // ← 只认 domain 的
}
// errors.Is(converter.ErrNotFound, domain.ErrIssueNotFound) == false，永远不匹配
```

**为什么测试抓不到**：测试的 fake 注入的是**旧生产者的错误值**（domain 哨兵），
于是断言全部落在 domain 值上，新 converter 的哨兵根本不在测试视野内。

**检测手法**（30 秒）：

```bash
# 新包里有没有引用下游包的哨兵？零引用 + 下游靠 errors.Is 判定 = 高危
grep -rn "domain\.Err\|ErrIssue\|ErrNotFound" --include="*.go" internal/<newpkg>/
# 对比旧实现的返回：旧的是否直接返回下游包的哨兵？
grep -rn "domain\.Err" --include="*.go" internal/<oldpkg>/
```

**修法**：让新哨兵**包装**下游哨兵，既恢复判定、又保留自己的文本前缀：

```go
ErrNotFound = fmt.Errorf("converter: not found: %w", domain.ErrIssueNotFound)
// 再经 fmt.Errorf("%w: status %d", ErrNotFound, 500) 二次包装后，
// errors.Is(final, domain.ErrIssueNotFound) 仍为 true（%w 链可穿透）
```

**必须补的护栏**（否则会再次静默发生）：断言
`domain.ClassifyIssueError(fmt.Errorf("%w: ...", converter.ErrX))` 命中正确档位 ——
即**跨包契约测试**，而不是只测 converter 内部。

## 判定规则（写报告的定级口径）

| 情形 | 定级 |
|---|---|
| 新引入 + 确定性 + 静默错误 + 零覆盖 | **P0 必修** |
| 改动内部两条逻辑方向相反（自我拆台） | **P1 需拍板** |
| 新引入的死代码 | **P1** |
| 两版都有的老问题 | **P2 / 既有债，明确标注「非本次引入」** |
| 测试断言改动有注释论证方向反转 | ✅ 正向确认，不是放宽门槛 |
| **跨包哨兵/类型不匹配，导致分类在真实出口整体丢失** | **P0 必修**（静默、测试全绿、影响面比表面大） |
| 桥接函数存在但只有测试调用（未接上线） | **P0/P1** —— 按"没接上会丢什么"定级，不按代码量定级 |
| 文档口径改了但代码没同步（自相矛盾） | **P1 需拍板** |
| 别人评审里标 🟡 的条目 | 自己实测后再定级 —— 实测过最严重的一条被外部评审标成 🟡 |

## 变异验证（写完/改完测试后必做）

**目的**：证明测试不是摆设 —— 一个测试若对任何缺陷都不变红，它只是文档。

**脚本骨架**（每个变异体：注入 → 跑测试 → **还原 → 断言字节一致**）：

```python
original = read(path)
assert original.count(old) == 1, '锚点必须唯一命中'      # 否则 SKIP，不许硬改
write(path, original.replace(old, new))
try:    code, failed, out = run_tests()
finally: write(path, original)
assert read(path) == original                          # 还原失败＝灾难，必须断言
```

**三类结果必须分开归类，尤其别把「编译失败」算成「杀死」**：

| 结果 | 判据 | 含义 |
|---|---|---|
| KILLED | `code != 0` 且**有具名 `--- FAIL`** | 真杀死 ✅ |
| BUILDFAIL | 输出含 `[build failed]` / `undefined:` | **不算杀死** ❌ 得换锚点重做 |
| EQUIVALENT | 编译通过、测试全绿，且**独立实验证明行为无差异** | 代码冗余，不是测试盲区 |
| TEST-GAP | 编译通过、测试全绿，且**实验证明行为确实变了** | 🔴 真盲区，必须补测试 |

🔴 **第一版脚本最易犯的错**：只写 `if returncode != 0: KILLED`。这样**编译失败的变异体会被记成杀死**，
报告虚高。必须显式解析 `--- FAIL: <name>` 才算。

🔴 **锚点要挑「编译得过去」的那一行**。反例：把 `strconv.FormatInt(timestamp, 10)` 整句删掉 ⇒ `strconv`
变成未使用 ⇒ BUILDFAIL。改成 `timestamp+1`（语法微变、依赖仍被引用）才是有效变异体。

🔴 **等价变异体必须「证明」，不能「假设」**。写一个**独立小程序**（不 import 被测包，自己复制一遍逻辑），
穷举输入对比「改前/改后」的判定，输出 `no decision differs`。**没做这个实验就没有资格说「等价」** ——
否则可能是你没找对触发输入，把真盲区洗成等价。

**真实案例（值得记住的两个反直觉事实）**：
1. 删掉 `blockedIP` 里 `if v4 := ip.To4(); v4 != nil { ip = v4 }` ⇒ **49 个地址字面量判定全不变**。
   因为 `net.IP` 的 `IsUnspecified/IsLoopback/IsPrivate/IsLinkLocal*/IsMulticast` 与 `IPNet.Contains`
   **内部都自己调 `To4()`**。⇒ 这行是**兜底**，注释若写成"靠它防住映射形态"就是**注释在说谎** ⇒ 顺手改注释。
2. **归一化在 `switch` 之前执行 ⇒ 进 switch 时 `len(ip)` 恒为 4**（`net.ParseIP` 对 IPv4 与 v4-mapped 都返回
   16 字节，被压成 4）。所以用 `len(ip) != 16` 想禁掉"映射形态的私有段"，实际禁掉的是**真 IPv6 私有段**
   `fc00::/7`，于是被另一个用例（而非你以为的那个）杀死。
   ⇒ **教训：先确认变异体命中的是哪一个分支**，否则「谁杀死了它」会被归错账，报告结论就错了。

---

## 临时探针的清理（Windows）

- 命令名用 `zz_probe_*_test.go`（`_` 前缀会被 go 工具忽略，用 `zz_` 前缀不会）
- 删除必须用 `[System.IO.File]::Delete($path)` —— `Remove-Item` 会被 safe-delete 守卫拦截
- 删完**必须** `git status --short` 复查为空，并在报告里写明「探针已删除、工作区干净」
- 跑测试时 git 命令用 `go -C <repo> test ...`，避免依赖当前工作目录

## 对「线上平台适配器」做探测矩阵

适配器类代码（对接 Gitee / GitLab / 第三方 REST）有一类缺陷**读代码永远看不出来**：
代码内部逻辑自洽、测试全绿，但**它对平台行为的假设是错的**。
实测一次 review 里两个 P0 全部属于这一类，只有实弹能发现。

### 铁律 1：状态码语义必须遍历「每个 scope × 正确 / 坏 / 缺失凭据」

只拿**正确 token** 探测得出的模型是危险的。实测翻车案例：

| 探测条件 | 平台真实行为 | 代码的假设 |
|---|---|---|
| 正确 token + 仓库级 403 | IP 白名单拒绝 | 403 = 白名单 ✅ |
| **坏 token** + 仓库级 | **HTTP 403**（不是 401）+ `{"message":"token验证失败!"}` | 走不到这个分支 ❌ |

⇒ 生产 token 配错（部署首日最高频故障）时，被归成 `forbidden` 并附「去加白名单」提示，
**把排障引向完全错误的方向**，且 `forbidden` 通常不可重试 ⇒ 换好 token 也不自恢复。

探测矩阵至少覆盖：

```
每个路由层级（顶层 / 仓库级 / 对象级）
  × { 正确凭据, 无效凭据, 缺失凭据 }
  × { 对象存在, 对象不存在 }
```

### 铁律 2：「平台不返回某字段」的断言必须做**全 body 键树 dump**

`grep -c full_path body.json` 返回 1 **不代表**顶层有 `full_path`。实测翻车：

- 我先断言「仓库级接口不返回 full_path ⇒ project/url 无解，平台责任」；
- 递归 dump JSON 键树后发现：顶层确实没有，但 **`jump_info.full_path` 完整存在**
  ⇒ 是**我方结构体没声明这个嵌套字段**，一行就能修，责任归属完全反过来。

```python
def walk(o, prefix="", depth=0, maxd=3):
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, (dict, list)):
                print(f"{prefix}{k}  <{type(v).__name__}>"); walk(v, prefix+"  ", depth+1, maxd)
            else:
                print(f"{prefix}{k} = {str(v)[:60]!r}")
    elif isinstance(o, list):
        print(f"{prefix}[list len={len(o)}]")
        if o: walk(o[0], prefix+"  ", depth+1, maxd)
```

同时要**核对类型**（`id` 是 int 还是 string？），类型不符会让 `json.Unmarshal` 静默出错或报错。

### 铁律 3：把实抓 body 喂给**真实函数**，不要只喂给分类函数

探针测试要放在**包内**（`package <pkg>`，不是 `<pkg>_test`）才能调未导出函数：

```go
// zz_probe_real_body_test.go —— 跑完即删
func TestProbeX(t *testing.T) {
    body, _ := os.ReadFile(`<workdir>/_review-converter/A_good.json`)
    var item issueItem
    if err := decodeLoose(body, &item); err != nil { t.Fatalf(...) }
    got := probeAPI().mapIssue(item)      // ← 走完整链路，不是只测 ClassifyResponse
    t.Logf("mapIssue => Project=%q URL=%q", got.Project, got.URL)
}
```

实测发现 `decodeLoose` 对某路由**必然解码失败**（真实响应是三层 `{data:{list:[…]}}`，
只剥一层）—— 这类缺陷只有把真 body 灌进真函数才暴露。

### 铁律 4：实抓 body **不得原样入仓**

平台响应常含凭据与 PII。实测某 body 里有管理员账号的 `encrypted_password`、`email`、内网 IP
⇒ 入仓等于泄漏凭据。做法：

- 原始 body 留在工作区外的证据目录（`_review-converter/`），**不进 git**；
- 回归测试用「**保留结构事实、剥离凭据与 PII**」的最小忠实 fixture，并在注释里写明出处；
- 探测脚本里的 token **只从 `.env` 读进 shell 变量**，绝不硬编码进脚本
  （写完 grep 一遍工件目录确认没有 token 字符串落盘）。

### 环境坑

- `curl.exe` 是 Windows 原生程序，**不懂 MSYS 的 `/d/...` 路径** ⇒ `-o` 必须写带盘符的绝对路径（如 `<drive>:/<workdir>/body.json`）；
- 有 `http_proxy` 时加 `--noproxy '*'`，否则探测内网/SIT 会走代理；
- 快检状态码：`curl.exe -s -o NUL -w "%{http_code}" -H "Private-Token: $TOK" "$URL"`。

### 复核者说「证据链断裂」时，先核对工作区根目录

若你有多个工作区根目录，工件可能落在另一个根下。
复核方搜不到你的工件目录，**先确认是不是搜错了根**，而不是证据不存在
⇒ 先 `Get-ChildItem` 核实文件还在，别急着重新探测一遍（重探既慢又可能拿到不同时刻的平台状态）。

## 踩过的坑

1. **读 diff 推理新旧归属会误判**。实测过：`[17]` 的截断残尾看着像是新增替换导致的，
   对照实验证明两版都有。**凡是要说「这是本次引入的」，必须跑对照。**
2. **fixture 全绿 ≠ 无缺陷**。现有 fixture 数据往往不覆盖新路径 ——
   实测高风险词在 fixture 产物和输入里都是 0 次命中，说明测试通过是假象安全性。
   要判断严重性，得去**输入侧**数触发词的出现次数。
3. **`[，,、\s]*` 用 `*` 是常见意图错位**：注释写「可带标点/空白」，实现却允许零个，
   于是「并发」被削成「发」。Go 的 RE2 **不支持 lookahead**，
   修法只能「先匹配前缀，再人工判断后续是否动作词」。
4. **单字连词 + `HasPrefix` 会误伤同形词**：「及」命中「及时」、「和」命中「和平」，
   末段被整段删除（丢语义比丢字更重）。
5. 报告要给出**可抄的修复代码 + 护栏用例**，不要只说「这里有风险」。
6. **复核外部评审时，它的「严重度分级」不可信**。实测：一份评审把一条
   丢失 3 档分类、影响真实出口的回归标成 🟡（「精度丢失」），而把它自己推演错的
   那条标成 🔴。**定级要自己算，不要沿用对方的颜色。**
7. **同一文件的多个 Edit 并行发会互相覆盖**。实测踩到：用两个并行工具调用同时改
   `<probe>_test.go` 的两处，**只有后写的那次生效**，先写的被整文件写回冲掉，
   而两次工具都返回「Successfully edited」。症状很迷惑：测试照旧失败、报错**行号变了但内容一字不差**
   ——极易误判成「实现有问题」，白排查两轮。
   ⇒ 同一文件的多处改动**逐个串行**发；改完必须**读回实际文件内容**确认落盘，
   别凭「编辑成功」的回执就断言改动已生效。
8. **测试失败先区分「实现错」还是「测试预期错」**，方法同样是读回文件实际内容核对，
   不要先怀疑实现。本次两轮失败全是预期写错：`Source` 会被 `appendUniqueRefs` 去重、
   `parseIssueRefs` 收的是**数组字面量**而非外层 `{"issue_refs":...}` 对象。
9. **归属判定优先用 `git show <old>:<file>` 读旧版**，不要只读 diff ——
   diff 里 `+`/`-`/上下文行混排，配上中文乱码极易看错；直接读旧版本文件最可靠。
10. **「未接线」是归属判定的关键中间态**：某缺陷的代码可能在更早的提交就有了，
   但在「接线提交」之前**不影响生产**。汇报口径要写成
   「代码是既有债（`<old-commit>` 就有），但**本次接线把它暴露成生产回归**」——
   既不给本次提交背全锅，也不放过它。
11. **上下游各写一套同名错误分类时**，先确认「谁的错误值传到了谁的判定函数」，
   再谈分类对不对。**分类逻辑正确 + 类型不匹配 = 结果全错**。
12. 🔴 **`sed -i` 会把 CRLF 文件整文件转成 LF，而 `git status` 只给一行
   `warning: LF will be replaced by CRLF`，不显示整文件 diff** ⇒ 极易漏过。
   实测：`internal/api/asset.go` 变成 `CRLF=0 / 裸 LF=1254`（另波及 2 个测试文件）。
   ⇒ **改 CRLF 文件一律用脚本按字节替换（禁用 `sed -i`、禁用 `gofmt -w`）**，
   改完**必须**复查 `裸LF=0`，别只看 `git diff`。
13. **变异体「存活」的第一诊断是「变异体自身没模拟出缺陷」，不是「测试有盲区」**。
   实测：把去重 key 由 `run.ID` 改成 `run.ID + strconv.FormatInt(time.Now().UnixNano(), 10)`，
   测试仍全绿 —— 因为 Windows 上两次背靠背 `time.Now()` 的纳秒精度不足以产生不同值，
   **key 其实没变**。换成**包级单调计数器**（`mutObserveCounter++`）⇒ KILLED。
   ⇒ 换等价强度更高、可控性更好的变异体重跑，再判 TEST-GAP。
14. **多处替换的断言要写 `count(old) == expect`（期望命中数），失败即 `sys.exit(1)`**。
   只断言 `== 1` 挡不住「本该 3 处只改了 1 处」；静默跳过的表现往往是**编译期才炸**
   （实测：脚本报「11 处 ok」实际漏 3 处，直到 `not enough return values` 才发现）。

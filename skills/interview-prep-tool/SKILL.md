---
name: interview-prep-tool
description: 面试准备全流程工具，四种模式：仅简历审查、仅模拟面试、完整三段（审查+面试+复盘）、错题重考。覆盖简历六维评分、5 阶段模拟面试与追问、错题本沉淀、7/14/30 天改进计划、就绪度三档判定。当用户要「审简历」「模拟面试」「准备面试」「重考错题」时使用。触发词：面试准备、模拟面试、简历审查、简历优化、mock interview、错题重考、就绪度评估。
---
# 面试准备工具（Interview Prep Tool）

> 一句话定位：把简历和面试准备串成可执行的闭环，支持仅审查 / 仅面试 / 完整三段 / 错题重考四种模式。

## 安装（首次使用前一次）

脚本全部是标准库实现，无第三方依赖。在本技能的 `scripts/` 目录执行一次即可获得 7 个命令：

```bash
cd <skill-dir>/scripts
pip install -e .
```

| 命令 | 作用 |
|---|---|
| `ipt-resume-review` | 简历六维评分 |
| `ipt-interview-score` | 面试五维评分 |
| `ipt-debrief-pack` | 生成复盘包（7/14/30 天计划） |
| `ipt-mistake-book-update` / `-show` | 错题本写入 / 读取 |
| `ipt-progress-update` / `-report` | 用户档案与进步曲线 |

**脚本不调用大模型**：所有语义判断由 Agent 完成，脚本只做校验、统计与落盘。

### 安装后自检（缺 CLI 就停）

安装完先跑一次自检，确认 7 个 `ipt-*` 命令都在 PATH、`reports/` 可写、错题本状态已知：

```bash
python -c "import os,shutil;need=['ipt-resume-review','ipt-interview-score','ipt-debrief-pack','ipt-mistake-book-update','ipt-mistake-book-show','ipt-progress-update','ipt-progress-report'];miss=[n for n in need if not shutil.which(n)];os.makedirs('reports',exist_ok=True);print('CLI 缺失:', miss or '无');print('reports/ 可写:', os.access('reports', os.W_OK));print('错题本:', os.path.exists('mistake_book.json'))"
```

判定规则：

- `CLI 缺失` 非空，或 `reports/ 可写: False` → **立即停止，不得进入任何模式**。先 `cd <skill-dir>/scripts` 重跑 `pip install -e .`，并确认装的是当前执行的同一个 Python（必要时用 `<python> -m pip install -e .`）。
- `错题本: False` 只影响模式 D：模式 D 需要 `mistake_book.json` 且错题 ≥3 道，先走 B/C 产出错题，不要硬跑。

## 何时使用

- 用户想审查简历
- 用户想模拟面试
- 用户想完整准备（审查+面试+复盘）
- 用户想重考之前的错题（验证学习成果）

**不适用**：只想练「把自己做的项目讲清楚」「汇报怎么讲」「模拟提问」，不需要简历评分、
面试评分或错题重考 → 用 `project-expression-coach`。

## 开局 Gate（步骤 0）

**硬约束：只问一次，四选一，不允许多选或跳过。**

请选择模式：

| 模式 | 名称 | 步数 | 适合什么情况 | 前置条件 |
|---|---|---|---|---|
| A | 仅简历审查 | 3 | 只想拿简历改进建议 | 简历文件 |
| B | 仅模拟面试 | 4 | 简历已成熟，直接练面试 | 目标岗位 |
| C | 完整三段 | 8 | 系统性准备：审查 + 面试 + 复盘 | 简历 + 目标岗位 |
| D | 错题重考 | 3 | 验证此前的薄弱点是否补上 | 错题本 ≥ 3 题 |

## 模式 A：仅简历审查（3 步直线）

### A1. 收料（Intake）

- 必选输入：目标岗位（如"Python 后端"/"AI 算法"）
- 必选输入：简历文件（PDF/MD/TXT）
- agent 用工具读取简历文本（PDF 解析留给 agent 工具，脚本不碰）

### A2. 结构化（Structuring）

- agent 按 [resume-review-rubric.md](references/resume-review-rubric.md) 的"结构化抽取字段"章节抽取完整字段
- 必须包含：基本信息（含 target_position）、教育经历（含 gpa）、技能（skills_raw + skills_list 双字段）、项目经历（含 role 和 highlights 量化亮点句子）、工作/实习经历（独立于项目）、证书、个人简介
- 缺失字段填空字符串，不要填"未知"或"无"
- 输出 `resume_structured.json`（agent 填，脚本不算）

### A3. 评审（Review）

- agent 按 [resume-review-rubric.md](references/resume-review-rubric.md) 六维度评审
- agent 填 `resume_input.json`：dimensions（6 维）+ issues
- 调用 `ipt-resume-review --input resume_input.json`
- 产物：`reports/resume_review_{timestamp}.md`
- **流程结束**

## 模式 B：仅模拟面试（4 步直线）

### B1. 收料（Intake）

- 必选输入：目标岗位
- 可选输入：简历文件（有简历则用于 project 阶段深挖，但不走审查流程）
- 可选输入：岗位 JD 文本（贴完整 JD 或关键段落，用于针对性出题）
  - 提供 JD 时：agent 按 [interview-flow-spec.md](references/interview-flow-spec.md) 的"JD 针对性出题"章节提取关键词，题库贴合 JD
  - 未提供 JD 时：按岗位名泛化出题（保持原行为）

### B2. 出题（Setup）

- agent 按 [interview-flow-spec.md](references/interview-flow-spec.md) 生成 8-12 道岗位技术题
- **如果有 JD**：题库必须覆盖 JD 中 80% 以上的核心技术关键词，每题对应 1-2 个 JD 关键词
- **如果无 JD**：按岗位名泛化出题（覆盖该岗位常见技术栈）
- 有简历则抽取项目列表用于 project 阶段深挖；无简历则 project 阶段用通用架构题
- 输出：`interview_questions.json`（含 `jd_keywords` 字段，无 JD 时为空数组）+ `interview_context.json`

### B3. 模拟面试（Mock Interview，5 阶段状态机，纯 prompt 控制）

> **互动硬约束（v2.1 修复，最高优先级，违反则整个流程作废）**：
> 1. **每轮必须等用户回答**：agent 发出一道题/一个追问后，**必须立即停止输出**，等用户回复。严禁 agent 代用户回答、严禁 agent 自行脑补学员答案。
> 2. **一轮 = 1 条 agent 消息 + 1 条用户消息**：agent 的每条消息只能包含"反馈 + 下一题/追问"或"开场白 + 第一题"，绝不能包含多个待答问题。
> 3. **禁止批量出题**：不允许一次性把 8-12 道题全列出来让用户挑，必须一道一道问。脚本 `ipt-interview-score` **只在 B4 阶段调用**，B3 阶段严禁调用任何脚本。
> 4. **停止信号**：agent 输出完一道题后，消息必须以"（等待你的回答）"或类似明确提示结尾，告知用户轮到他了。

- `warmup`（1-4 轮）：开场白 + 自我介绍 → **等用户回答**
- `tech_base`（6-12 轮）：技术题库问答，**每轮：agent 出题 → 等用户答 → agent 按 [interview-flow-spec.md](references/interview-flow-spec.md) 的"追问规则"章节执行 4 档差异化追问（excellent 3 次 / adequate 2 次 / weak 二次机会 1 次 / no_answer 不追问）**
- `project`（2-14 轮）：简历项目深挖，追问策略同 tech_base
- `closing`（2-4 轮）：反问环节，不追问
- `finished`：触发报告生成
- 总轮数上限 40，命中"结束面试"关键词或 total_turns ≥ 38 强制结束
- 追问必须从 5 类方向选（原理深挖/应用场景/横向对比/边界条件/反例陷阱），同题多次追问方向不可重复
- 追问与反馈融合在同一条消息（先反馈再追问，不分两条）

### B4. 评分（Scoring）

- agent 按 [interview-scoring-rubric.md](references/interview-scoring-rubric.md) 五维度评估
- agent 填 `interview_input.json`：dimensions（5 维）+ answer_qualities + total_turns + question_feedback（**每条必含 stage / followup_count / followup_directions，详见"硬约束"章节**）
- 调用 `ipt-interview-score --input interview_input.json`
- 产物：`reports/interview_report_{timestamp}.md`
- **必须执行的后处理（不可跳过，跳过则流程不算完成）**：
  - **必须**调用 `ipt-mistake-book-update --input interview_input.json --session-type interview` 把 weak/no_answer 题目沉淀到错题本（即使本次没有 weak/no_answer 也要执行，脚本会幂等跳过）
  - agent 填 `session_summary.json`（含 mode="B" / scores / weaknesses），**必须**调用 `ipt-progress-update --input session_summary.json` 更新用户档案
- **流程结束前**必须按"产物检查清单"章节逐项确认所有产物存在

## 模式 C：完整三段（8 步直线）

### C1. 收料（Intake）

- 必选输入：目标岗位 + 简历文件（PDF/MD/TXT）
- 可选输入：岗位 JD 文本（贴完整 JD 或关键段落，用于针对性出题）

### C2. 结构化（Structuring）

- agent 按 [resume-review-rubric.md](references/resume-review-rubric.md) 的"结构化抽取字段"章节抽取完整字段
- 必须包含：基本信息（含 target_position）、教育经历（含 gpa）、技能（skills_raw + skills_list 双字段）、项目经历（含 role 和 highlights 量化亮点句子）、工作/实习经历（独立于项目）、证书、个人简介
- 缺失字段填空字符串，不要填"未知"或"无"
- 输出 `resume_structured.json`

### C3. 简历评审（Resume Review）

- agent 按 [resume-review-rubric.md](references/resume-review-rubric.md) 六维度评审
- 调用 `ipt-resume-review --input resume_input.json`
- 产物：`reports/resume_review_{timestamp}.md`
- **不结束，继续往下**

### C4. 面试出题（Interview Setup）

- agent 按 [interview-flow-spec.md](references/interview-flow-spec.md) 生成题库
- **如果有 JD**（C1 收集）：题库必须覆盖 JD 中 80% 以上的核心技术关键词，每题对应 1-2 个 JD 关键词
- 复用 C2 的结构化简历抽取项目列表
- 输出：`interview_questions.json`（含 `jd_keywords` 字段）+ `interview_context.json`

### C5. 模拟面试（Mock Interview）

- **同 B3 的 5 阶段状态机，同样遵守 B3 的"互动硬约束"**（每轮等用户答、禁止批量出题、禁止在 C5 调用 `ipt-interview-score` 脚本，脚本只在 C6 阶段调用）

### C6. 面试评分（Interview Scoring）

- agent 按 [interview-scoring-rubric.md](references/interview-scoring-rubric.md) 五维度评估
- agent 填 `interview_input.json`：dimensions（5 维）+ answer_qualities + total_turns + question_feedback（**每条必含 stage / followup_count / followup_directions，详见"硬约束"章节**）
- 调用 `ipt-interview-score --input interview_input.json`
- 产物：`reports/interview_report_{timestamp}.md`
- **必须执行的后处理（不可跳过）**：
  - **必须**调用 `ipt-mistake-book-update --input interview_input.json --session-type interview` 把 weak/no_answer 题目沉淀到错题本
- **不结束，继续往下**

### C7. 复盘包（Debrief Pack）

- agent 按 [debrief-playbook.md](references/debrief-playbook.md) 抽取关键事件
- agent 填 `debrief_input.json`：**必须含完整 6 字段**（`resume_review` 摘要 + `interview_report` 摘要 + `weak_items` + `plan_7day` + `plan_14day` + `plan_30day` + `reask_suggestions` + `readiness_gate`）
  - `weak_items`：从简历 issues（high 优先级）+ 面试 weak_dimensions + weak/no_answer 题目抽取
  - `plan_7day` / `plan_14day` / `plan_30day`：分别针对弱答/追问失败/维度弱项的分层复习计划，每项含 `content` / `done`（布尔）字段
  - `reask_suggestions`：从 weak/no_answer 题目取题干列表
  - `readiness_gate`：三档结论对象 `{ can_apply: bool, can_interview: bool, can_present: bool, reasons: [...] }`
- 调用 `ipt-debrief-pack --input debrief_input.json`
- 产物：`reports/debrief_pack_{timestamp}.md`

### C8. 就绪度判定（Readiness Gate）

- **严格按阈值综合判定**（严禁"全绿"敷衍）：
  - **能投**：简历分 ≥ 60 **且** 无 high 优先级问题（任一条件不满足 → "不能投" + 具体原因）
  - **能面**：面试分 ≥ 60 **且** 任一维度 ≥ 50（若任一维度 < 50 → "不能面" + 标注致命弱项）
  - **能讲**：复盘完成 **且** 7/14/30 天计划均非空（任一缺失 → "不能讲" + 具体原因）
- **改进路径结构化（v2.3 强化，严禁空话）**：对每个"不能 X"的阻塞项，必须输出一条改进路径对象，含 5 字段：
  - `blocker`：阻塞项具体描述（必须引用简历 issues 中的 description 或面试 weak_dimensions 的 name，不允许泛化）
  - `action`：可执行的改进动作（必须是具体动作，如"把技能栏改成'熟练掌握 Python/PyTorch，了解 LangChain/LangGraph'"，严禁"加强学习""多练习""需要复习"等空话）
  - `verification`：验证标准（怎么知道改好了，如"每个技能都有熟练度标注"或"能口述 ReAct 的 Thought-Action-Observation 闭环"）
  - `priority`：优先级（high/medium/low）
  - `estimated_hours`：预计耗时（小时数，如 0.5 / 2 / 8，必须是数字）
- 输出最终结论 + 结构化改进路径列表（**每档"不能 X"至少 1 条，建议 3-5 条覆盖全部阻塞项**）；即使三档全绿，也要给出"保持/提升"建议
- **必须执行的后处理（不可跳过）**：
  - agent 填 `session_summary.json`（含 mode="C" / scores / weaknesses / improvement_plan），**必须**调用 `ipt-progress-update --input session_summary.json` 更新用户档案
  - 推荐调用 `ipt-progress-report` 查看进步曲线
- **流程结束前**必须按"产物检查清单"章节逐项确认所有产物存在

## 模式 D：错题重考（3 步直线）

> 前置条件：错题本 `mistake_book.json` 存在且含至少 3 道错题。若无错题本或错题不足，agent 应提示用户先走 B/C 模式产生错题。

### D1. 读取错题本（Load Mistake Book）

- agent 调用 `ipt-mistake-book-show` 读取错题本
- agent 筛选 `review_status` 为"未重考"或"仍薄弱"的错题，按 priority 排序
- 必选输入：重考题数（3-10 题，默认 5 题）
- 输出：`reask_questions.json`（含筛选后的错题列表，保留原 reference_answer 和 missed_points 供评估对照）

### D2. 重考提问（Re-ask Interview）

- agent 按 [interview-flow-spec.md](references/interview-flow-spec.md) 的"重考模式规则"章节执行
- 每道题：先问原题 → 评估 → 按 4 档反馈规则给反馈（同 B3）
- 重考不计入 answer_qualities 统计，但每题都填 question_feedback
- 总轮数 = 重考题数 ×（1 问 + 1 评估反馈），无 warmup/project/closing 阶段
- 输出：`reask_input.json`（含 question_feedback 列表）

### D3. 评分与更新（Scoring & Update）

- agent 调用 `ipt-interview-score --input reask_input.json` 生成重考报告
- agent 调用 `ipt-mistake-book-update --input reask_input.json --session-type reask` 更新错题本：
  - 每题根据重考 quality 更新 `review_status`：
    - excellent/adequate → "已掌握"
    - weak → "仍薄弱"，`review_count` +1
    - no_answer → "仍薄弱"，`review_count` +1
  - 更新 `last_reviewed` 时间戳
- 产物：`reports/reask_report_{timestamp}.md` + 更新后的 `mistake_book.json`
- **流程结束**

## 硬约束

- 开局必须四选一，不允许多选或跳过
- 5 阶段状态机必须按 warmup→tech_base→project→closing→finished 顺序推进
- **B3/C5 模拟面试阶段必须和用户互动**：每轮 agent 出题后必须立即停止输出等用户回答，严禁 agent 代用户回答或批量出题，严禁在 B3/C5 阶段调用 `ipt-interview-score` 脚本（脚本只在 B4/C6 评分阶段调用）
- agent 必须按 references 规则评审，不得自行编造维度名
- 脚本不调 LLM，所有语义判断由 agent 完成
- 脚本输出文件必须落 reports/ 目录，文件名含时间戳
- 5 阶段状态机推进前必须检查 min/max 轮数条件
- 模式 D 必须先有错题本（mistake_book.json），否则不允许进入
- **严禁 agent 从零自造评分/渲染脚本**：必须使用本项目 `pyproject.toml` 注册的 7 个 `ipt-*` CLI（`ipt-resume-review` / `ipt-interview-score` / `ipt-debrief-pack` / `ipt-mistake-book-update` / `ipt-mistake-book-show` / `ipt-progress-update` / `ipt-progress-report`）。若 CLI 不可用，必须先 `pip install -e .` 安装本项目，不允许在 `interview_prep_tool/` 包里另起炉灶
- **`reports/` 与 `mistake_book.json` / `user_profile.json` 都落在执行 CLI 时的当前目录**（`common.py` 只做 `mkdir -p reports`）；批量运行前先 `cd` 到期望的数据目录，别把产物散落到技能源码目录
- **question_feedback 每条必含完整字段**：`question` / `quality` / `candidate_answer_summary` / `missed_points` / `reference_answer` / `improvement_suggestion` / **`stage`**（warmup/tech_base/project/closing）/ **`followup_count`**（该题被追问次数，未追问为 0）/ **`followup_directions`**（用过的追问方向数组，未追问为 `[]`，可选值：principle/application/comparison/boundary/counterexample）。schema 详见 [interview-scoring-rubric.md](references/interview-scoring-rubric.md)

## 产物检查清单（流程结束前必须逐项确认，缺一不可）

agent 在宣告流程结束前，必须检查下列文件全部存在且非空；缺任一产物则**流程不算完成**，必须补齐后才能结束。

| 模式 | 必须产物 |
|---|---|
| A 仅审查 | `reports/resume_review_{timestamp}.md` |
| B 仅面试 | `reports/interview_report_{timestamp}.md` + `mistake_book.json`（若面试产生 weak/no_answer） + `user_profile.json` |
| C 完整三段 | `reports/resume_review_{timestamp}.md` + `reports/interview_report_{timestamp}.md` + `reports/debrief_pack_{timestamp}.md` + `mistake_book.json` + `user_profile.json` |
| D 错题重考 | `reports/reask_report_{timestamp}.md` + 更新后的 `mistake_book.json` |

**额外校验**：
- C 模式 `debrief_input.json` 必须含完整字段：`weak_items` / `plan_7day` / `plan_14day` / `plan_30day` / `reask_suggestions` / `readiness_gate`（6 个字段缺一不可）
- C8 就绪度判定必须严格按阈值：简历含 high 优先级问题 → "不能投"；面试任一维度 < 50 → "不能面"；复盘计划不完整 → "不能讲"。严禁"全绿"敷衍结论
- C8 改进路径必须结构化：`session_summary.json` 的 `improvement_plan` 字段必须是数组，每条含 5 字段（`blocker` / `action` / `verification` / `priority` / `estimated_hours`），每档"不能 X"至少 1 条
- B/C 模式面试总轮数必须 ≥ 11（warmup 1 + tech_base 6 + project 2 + closing 2），否则视为面试不完整

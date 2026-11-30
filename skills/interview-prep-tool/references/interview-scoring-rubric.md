# 面试评分规则（Interview Scoring Rubric）

> 文档用途：agent 按本规则评审面试表现，填写 interview_input.json 的 dimensions 和 answer_qualities 字段。

## 五维度定义

| 维度名 | 权重 | 含义 |
| --- | --- | --- |
| tech_depth | 0.35 | 技术深度：知识掌握、概念理解、原理解释 |
| project_experience | 0.25 | 项目经验：贡献清晰度、选型理由、难点解决 |
| expression_logic | 0.20 | 表达逻辑：条理性、STAR 结构、语言清晰度 |
| stress_response | 0.10 | 抗压反应：不会的问题如何应对、思路调整 |
| overall_impression | 0.10 | 整体印象：积极性、学习态度、岗位准备度 |

## 每维度 0-100 分档标准（5 档）

- **90-100**：远超初级岗位期望
- **75-89**：达到初级岗位要求
- **60-74**：基本达标，有明显提升空间
- **45-59**：差距较大，需系统补强
- **0-44**：尚未达到申请门槛

## highlights / weaknesses 填写指引

每维度的 highlights 和 weaknesses 各填 0-3 条，每条一句话。

**示例（tech_depth）**：
- highlights: ["清楚 async/await 机制", "能解释 GIL 原理"]
- weaknesses: ["对事件循环理解不深"]

## strengths / improvements / recommended_topics / next_step_advice 填写模板

agent 在调用脚本后，根据脚本输出补充：

- **strengths（2-3 条）**：从五维度 highlights 中挑面试中真实表现出的优势
- **improvements（2-3 条）**：从 weaknesses 和 weak_answers 中挑最重要的改进方向
- **recommended_topics（3-5 个）**：根据薄弱维度和弱答推导需重点复习的知识点
- **next_step_advice（1-2 句）**：具体可执行的下一步备考建议

## answer_qualities 统计规则

agent 从对话记录中统计 4 档回答数量：
- 遍历每道技术题和项目追问，按 4 档定义打标签
- 统计 excellent / adequate / weak / no_answer 各档总数
- 总和应接近 total_turns（偏差 ≤ 2 才算一致）

## question_feedback 逐题反馈（核心优化）

agent 填 interview_input.json 时，**必须为每道技术题和项目追问填写逐题反馈**，让报告从"五维度聚合"细化到"每题逐项反馈"：

```json
{
  "question": "RNN 和 LSTM 的主要区别是什么？LSTM 如何解决梯度消失问题？",
  "quality": "weak",
  "candidate_answer_summary": "学员只列举了 RNN 和 LSTM 的名字，没有展开区别",
  "missed_points": [
    "RNN 梯度消失的根因（链式乘法 W^(t-k)）",
    "LSTM 细胞状态的加法更新 c_t = f_t·c_{t-1} + i_t·c̃_t",
    "三个门的作用（输入门/遗忘门/输出门）"
  ],
  "reference_answer": [
    "RNN 隐藏状态 h_t = tanh(W·[h_{t-1}, x_t] + b)，梯度反向传播涉及 W^(t-k) 连乘，长程依赖时梯度消失",
    "LSTM 引入细胞状态 c_t = f_t·c_{t-1} + i_t·c̃_t，加法更新而非乘法，梯度 ∂c_t/∂c_{t-1} = f_t 可直接流回",
    "三个门（输入门 i_t、遗忘门 f_t、输出门 o_t）都是 sigmoid，控制信息保留/遗忘/输出比例"
  ],
  "improvement_suggestion": "从'梯度流路径'角度重新理解：RNN 梯度走 W 的乘法链会消失，LSTM 梯度走 c_t 的加法链可保留"
}
```

### 字段填写要求

- **question**：原题题干
- **quality**：该题回答质量档位（excellent / adequate / weak / no_answer）
- **candidate_answer_summary**：学员回答的 1 句话摘要（客观陈述，不评判）
- **missed_points**：学员漏掉的关键知识点列表（对照题库 key_points 判断），excellent 可为空
- **reference_answer**：该题的参考答案要点列表（直接引用题库的 reference_answer）
- **improvement_suggestion**：针对该题的具体改进建议（1-2 句），excellent 可写"已掌握，可深化 X 方向"

### 逐题反馈数量

- 每道技术题 1 条
- 每次项目追问 1 条
- 总数应与 answer_qualities 各档之和一致

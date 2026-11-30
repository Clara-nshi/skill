# 复盘规则（Debrief Playbook）

> 文档用途：agent 按本规则抽取关键事件，填写 debrief_input.json 的字段。

## 弱项来源标签

| 来源 | 标签 | 数据源 |
| --- | --- | --- |
| 简历 | [简历] | resume_review.top_issues |
| 面试技术 | [面试-技术] | interview_report.weak_dimensions + weak_answers |
| 面试项目 | [面试-项目] | interview_report.followup_failures |

## 7 天复习计划填写规则

针对 weak_answers 里的具体题目：
- 重做该题目（写出更完整的答案）
- 查资料补全知识点
- 复述一遍加深记忆

## 14 天复习计划填写规则

针对 followup_failures：
- 深挖该题涉及的原理（读源码/看文档）
- 写一篇总结笔记
- 找类似题目练习

## 30 天复习计划填写规则

针对 weak_dimensions：
- 系统补该维度的知识体系（看书/上课）
- 做一个小项目验证掌握程度
- 找人 mock 一次只考该维度

## 重问建议题单

直接从 weak_answers 的 question 字段收集，取前 3-5 个。
脚本不做任何智能推导，agent 也不应自行编造，只取实际弱答的题干。

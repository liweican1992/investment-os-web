# 行动型晨报 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将网页生成的晨报从全量审计叙述收敛为开盘前可快速执行的优先级简报，同时保留完整研究来源与运行留痕。

**Architecture:** 不改写已完成的分析档案，也不削弱联网核验。仅调整新晨报的网页 Prompt：Skill 继续调查并向 `research-sources.md` 写全量来源、时间和失败；`result.md` 只消费其中会改变持仓、观察池或当日验证顺序的证据。

**Tech Stack:** Python 3 标准库服务、Markdown 任务归档、Codex CLI Skill 执行。

---

### Task 1: 确立晨报的阅读层与审计层

**Files:**
- Modify: `docs/sdd/PRD.md`
- Modify: `docs/sdd/backlog.md`

**Step 1:** 定义 MB-01：正文以三项优先级、行动卡、少量日历/观察池例外为限。

**Step 2:** 明确原始来源、失败与完整市场调查只归档到旁路文件，不在正文重复。

### Task 2: 收紧网页晨报 Prompt

**Files:**
- Modify: `server.py: create_prompt()`

**Step 1:** 删除固定九章节、每项事实/判断/待验证标签和工作流记录的正文要求。

**Step 2:** 定义固定的紧凑章节、篇幅上限、事件进入正文的门槛与“无新动作时合并”的规则。

**Step 3:** 保持对完整联网检索和 `research-sources.md` 记录的要求，确保不以删正文替代核验。

### Task 3: 验证与发布

**Files:**
- Modify: `CHANGELOG.md`
- Modify: `README.md`
- Modify: `VERSION`

**Step 1:** 运行 `python3 -m py_compile server.py` 和 `git diff --check`。

**Step 2:** 以当前美股晨报的冻结输入调用 `create_prompt()` 进行只读文本检查；确认新 Prompt 同时出现行动预算与 `research-sources.md` 完整留痕契约。

**Step 3:** 不重跑、不修改 `dc8e45ff6841` 的既有归档；用户下次主动生成晨报时验证新输出。

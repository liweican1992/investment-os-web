# 标的档案与股票雷达 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 为持仓和观察池中的股票提供可追溯的标的档案，并在用户显式确认后用一次深度研究生成结构化雷达缓存。

**Architecture:** 以 `market:canonical_symbol` 为稳定标识，服务端从现有组合、流水和不可变分析档案聚合只读档案。新的档案研究仍走现有任务队列；Skill 在任务目录写入报告和 `stock-profile.json`，服务端校验后供前端渲染，绝不从 Markdown 推断评分。

**Tech Stack:** Python 标准库 HTTP 服务、JSON 文件工作区、Vanilla JavaScript、SVG、CSS。

---

### Task 1: 建立标的与档案缓存契约

**Files:**
- Modify: `docs/sdd/PRD.md`
- Modify: `docs/sdd/architecture.md`
- Modify: `docs/sdd/backlog.md`

**Step 1:** 定义 canonical symbol、`InstrumentKey`、`stock-profile.json` 的必填字段与缺失处理。

**Step 2:** 明确档案只读不自动联网，研究必须用户确认，ETF 不显示股票雷达。

### Task 2: 实现档案聚合 API 与研究任务入口

**Files:**
- Modify: `server.py`

**Step 1:** 增加 symbol 规范化、研究缓存校验和跨 Portfolio/Watchlist/Journal/Analysis 的聚合函数。

**Step 2:** 增加 `GET /api/instruments/<market>/<symbol>`，返回当前状态、行情、流水、任务、缓存和数据缺口。

**Step 3:** 增加需 `confirmed: true` 的研究创建接口；复用现有 `research/deep` 队列、冻结输入和执行日志。

**Step 4:** 在档案研究提示词中要求写入严格的结构化 JSON；任务完成时校验并记录缓存状态，但不因缓存不可用丢弃完整报告。

### Task 3: 实现档案页与组合入口

**Files:**
- Modify: `index.html`
- Modify: `app.js`
- Modify: `styles.css`

**Step 1:** 在持仓表和观察池卡加入“档案”入口，打开同一隐藏视图。

**Step 2:** 实现行情、身份标签、研究摘要、SVG 五维雷达、证据/数据缺口、交易与研究关联列表。

**Step 3:** 研究按钮先弹出确认，再创建任务；页面不在打开或刷新时自动调用 Skill。

### Task 4: 验证与交付

**Files:**
- Modify: `CHANGELOG.md`
- Modify: `VERSION`
- Modify: `README.md`

**Step 1:** 运行 `python3 -m py_compile server.py` 和 `node --check app.js`。

**Step 2:** 在不触发真实研究的前提下启动服务，检查空档案 API、持仓档案 API 和前端页面。

**Step 3:** 审核 Git diff，确认个人工作区、分析档案和行情缓存未进入版本库。

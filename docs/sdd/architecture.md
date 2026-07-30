# Investment OS Web 架构规格

**状态：** 已确认基线；研究记忆中枢为待实施设计  
**关联需求：** [PRD.md](PRD.md)（RM-01 至 RM-06）

## 1. 当前系统边界

```text
浏览器（Vanilla JS）
    ↕ HTTP / 本机回环地址
Python 本地服务（server.py）
    ├── 用户工作区（Documents/InvestmentOS，事实与档案）
    ├── 本机 Codex CLI（Skill 运行器）
    └── 可选行情/OpenBB 探测（非用户事实源）
```

服务只监听本机地址。程序仓库不包含用户持仓、报告、工作区日志或 API 密钥；用户工作区为运行时数据位置。

## 2. 数据域与不可变性

| 数据域 | 位置 | 可变性 | 责任 |
| --- | --- | --- | --- |
| Portfolio | `portfolios/` | 当前状态可更新 | 持仓与观察池唯一事实 |
| Journal | `journal/transactions.jsonl` | 追加；删除进入审计文件 | 交易行为与持仓变更依据 |
| Analysis archive | `analyses/YYYY-MM-DD/<run-id>/` | 完成后不可改写 | 输入、提示词、来源、日志和报告审计 |
| Market cache | `market-data/` | 可刷新 | 网页展示/复盘冻结的候选行情，不是晨报事实 |
| Research memory（计划） | `research-memory/` | 追加、版本化 | 标的索引、洞见、决策卡、上下文清单 |

## 3. 研究记忆中枢的数据模型

所有对象以稳定 ID 关联，不依赖展示名称。

```text
InstrumentKey = market + ":" + canonical_symbol

instrument-index.json
  └── InstrumentKey
        ├── portfolio_refs[]
        ├── watchlist_refs[]
        ├── transaction_refs[]
        ├── analysis_refs[]
        ├── insight_refs[]
        └── decision_refs[]

analyses/<date>/<run-id>/
  ├── context.json                 # 本次冻结用户事实及明确选择的上下文清单
  ├── result.md | result.html       # 原始不可变报告
  ├── research-sources.md           # 本次联网研究来源
  └── insights.json                 # 可选，结构化结果与解析状态

research-memory/decisions/<id>.json # 用户创建的追加式决策卡
```

`insights.json` 是原报告的索引，不替代原报告。建议字段：`schema`、`analysis_id`、`instrument_keys`、`created_at`、`parse_status`、`conclusion`、`thesis_points[]`、`risks[]`、`conditions[]`、`verification_items[]`、`source_refs[]`。未知值必须是缺失/待解析，不能由服务端补造。

## 4. 上下文装配协议

1. 用户选定市场、标的、任务类型与研究方式。
2. 服务从 Portfolio/Journal 获取当前用户事实；从标的索引获得相关历史候选项。
3. 网页展示候选上下文并让用户勾选可选项；当前真实持仓和目标标的是协议要求的必要内容。
4. 服务将选择写入本次 `context.json` 的 `context_manifest`，记录对象 ID、版本/时间、摘要、是否必选及选择来源。
5. Prompt 只引用 `context_manifest` 内的对象。Skill 仍可联网取得研究事实，但不得用其覆盖用户事实。
6. 任务完成后，生成洞见索引、更新标的索引；若失败则仅保留运行档案，不创建伪洞见。

## 5. API 与 UI 原则

- API 以资源为中心：`/api/instruments`、`/api/instruments/<key>`、`/api/analyses`、`/api/decisions`、`/api/context-preview`。实现时定义 JSON Schema/契约测试，再实现路由。
- 首页是“今日工作台”，分析记录是“审计列表”，标的档案是“纵向研究入口”；相同状态只由一个主视图负责展示。
- 删除档案不应删除 Journal/Portfolio；应同步移除索引引用，并保留必要的删除审计或提示。
- 所有导出都按用户显式选择的标的和对象白名单生成。

## 6. 非功能要求

1. 本地优先：无云端依赖、无额外模型 API Key；本机 Codex CLI 是研究执行入口。
2. 可追溯：任何结论可回到报告、输入、来源和执行记录。
3. 隐私最小化：提示词仅携带完成任务所需的用户事实与用户选中的历史摘要。
4. 可恢复：流水撤销、删除和索引更新须有失败保护；索引可由现存档案重建。
5. 兼容性：不破坏 v0.6.7 工作区；新索引可懒生成，旧档案可逐步回填。


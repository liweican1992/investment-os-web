# Spec-Driven Development（SDD）

本目录是 Investment OS Web 的产品与工程事实来源。它不保存用户的持仓、交易、分析报告或任何运行日志；那些数据只属于用户本机的 `InvestmentOS` 工作区。

## 目标

让每一项功能从“一个聊天需求”变成可追溯的产品闭环：需求、约束、设计、实施任务、验收证据与版本记录相互关联。代码、PRD 和实际行为发生冲突时，先记录偏差，再更新规格或修复实现；不静默让文档失效。

## 文档层级

| 文档 | 作用 | 何时更新 |
| --- | --- | --- |
| [PRD.md](PRD.md) | 用户问题、产品目标、范围、需求和验收标准 | 功能目标、优先级或范围变更时 |
| [architecture.md](architecture.md) | 系统边界、数据域、核心对象与非功能约束 | 数据模型、执行链路或安全边界变更时 |
| [backlog.md](backlog.md) | 已确认需求的状态、优先级和版本归属 | 开始、完成、暂停或废弃工作时 |
| `../plans/YYYY-MM-DD-*.md` | 某一规格的可执行实施计划 | 开始实现前；完成后补充验收证据 |
| `../decisions/ADR-*.md`（按需新增） | 不易逆转的架构或数据决策 | 需要记录备选方案和取舍时 |

## 变更流程

```text
用户痛点 / 反馈
  → PRD：确认需求与验收标准
  → Architecture：确认数据边界与影响面
  → Backlog：分配优先级和目标版本
  → Plan：拆成可验证实施任务
  → Code + tests + 视觉走查
  → 更新验收证据、CHANGELOG、版本号与 Git tag
```

## 工作规则

1. 先区分三类数据：用户事实（持仓、流水、观察池）、联网研究事实（行情、新闻、公告）与模型判断（结论、条件、待验证项）。三者不得互相无痕覆盖。
2. 每个新增功能必须在 PRD 或 Backlog 中有唯一编号；代码提交信息应引用该编号，例如 `feat(RM-01): add instrument dossier index`。
3. 每个可见功能都要有可观察的验收方式：接口/单元测试、归档文件检查或浏览器走查，至少一种；高风险数据写入同时需要恢复或审计验证。
4. 任务档案与用户数据默认不可重写。修正研究结论应新建任务或追加更正，不修改已完成档案。
5. 每次发布前，核对 `VERSION`、`CHANGELOG.md`、相关 PRD/Backlog 状态和自动化/手工验收结果；随后创建对应 Git tag。

## 当前迭代

- 基线版本：`v0.8.1`
- 本地分发基础：`DIST-01` 已于 v0.7.1 验收，计划见 [2026-07-30-local-distribution-foundation.md](../plans/2026-07-30-local-distribution-foundation.md)
- 当前产品主题：研究记忆中枢（`RM-01` 至 `RM-06`），其中 `RM-01`／`RM-02`／`RM-04` 为 `partial`，缺口见 [backlog.md](backlog.md) 的「未闭合项说明」
- 实施计划：[2026-07-30-research-memory-hub.md](../plans/2026-07-30-research-memory-hub.md)
- 云端前置决策：[ADR-0001](decisions/ADR-0001-portable-core-and-isolated-execution.md)
- 同事云端部署草案：[ADR-0002](decisions/ADR-0002-colleague-cloud-hosting.md)（Proposed，6 项 Open Decisions 未收敛）

---
name: portfolio-intelligence-hub
description: 统一个人投资工作流：整理每日晨报、真实持仓、观察池、收盘复盘、决策台账与个股深度研究。用于用户要求运行投资日程、查看组合仪表盘、复盘持仓、追踪投资论文、研究标的或生成本地投资数据快照时；协调现有的 a-share-portfolio-close-review、daily-decision-review、investment-research、uzi、news-pulse、portfolio-review 等技能。
---

# 投资研究中枢

将输入拆成四类事实：晨报、真实持仓、观察池、研究/决策记录。真实成交和持仓档案优先级最高；研究结论不得改写事实。

## 先做

1. 确认工作区与输入模式。若任务给出网页 `context.json`，先读取它，并把其中的持仓、观察池和行情快照作为本次事实；不要被外部旧报告覆盖。
2. 仅在用户要求验证旧判断且当前工作区存在时，读取 `decision_journal/decisions.csv` 与 `decision_journal/daily_reviews.csv`。
3. Web 仪表盘的分析档案使用 `analyses/YYYY-MM-DD/<run-id>/context.json` 与 `result.md`；不假定存在 `export_dashboard_data.py`。
4. 标记每项资料的日期、来源和性质：`事实`、`判断`、`待验证`。缺少数据时明确写出，不补造数值。

## 路由

| 用户目标 | 调用/遵循的技能 | 产出 |
|---|---|---|
| 开盘前晨报、今日纪律 | `$news-pulse`（有异动时） + `$portfolio-review` | 三条以内条件化行动、风险日历、待核验事项 |
| 收盘后的真实持仓复盘 | `$a-share-portfolio-close-review` | 以冻结快照为准的收盘报告、条件纪律与不可覆盖的网页分析档案 |
| 单只股票的完整研究 | `$investment-research`；需结构化深度报告时 `$uzi` | 研究备忘录、估值证据、买入/暂停条件 |
| 财报或重大公告 | `$earnings-review` / `$thesis-tracker` | 论文变化、待验证假设 |
| 价格急涨急跌 | `$news-pulse` | 事件时间线、是否重审论文 |
| 组合层面再平衡 | `$portfolio-review` | 集中度、相关性、机会成本与仓位边界 |

若技能不可用，保持相同的输出结构，不假装已调用。

## 每日操作节奏

### 晨报

1. 收集隔夜宏观、持仓公告、财报日历和观察池触发价；先写来源与时间。
2. 对持仓和观察池分别列出：`事件`、`影响`、`今天要验证什么`、`禁止做什么`。
3. 输出最多三条条件化纪律。禁止给出不带条件的“直接买入/卖出”指令。

### 收盘复盘

1. 用冻结的收盘行情重新计算权益市值、账面浮盈亏与真实仓位；观察池不计入权益仓位。
2. 按 `$a-share-portfolio-close-review` 完成市场、持仓、观察池与数据完整性复核。
3. 网页工作台默认把 `context.json` 与 `result.md` 作为不可覆盖档案，不自动写入外部 `decision_journal`。
4. 只有用户明确要求维护外部决策台账时，才按 `$daily-decision-review` 追加日度快照或决策；禁止以旧台账覆盖当前持仓事实。

### 深度研究

1. 用 `$investment-research` 的多源数据与估值验算流程；与当前组合的机会成本比较。
2. 将结论拆为：核心论点、反面论点、关键变量、估值区间、首笔条件、加仓条件、暂停条件。
3. 未经用户确认，不把研究建议写成成交，也不修改真实持仓。

## 输出契约

固定按以下顺序输出：

1. 一句话结论
2. 事实快照（数据日期、来源、不确定性）
3. 持仓与观察池（明确区分）
4. 决策台账验证
5. 下一步纪律（最多三条）
6. 记录状态（已写入/未写入何处）

对任何投资判断附上“仅供个人研究，不构成投资建议”。

## 资源

- 用 `scripts/export_dashboard_data.py` 将本地 `decision_journal` 与 Markdown 研究报告导出为仪表盘数据。
- 字段与输入约定见 `references/data-contract.md`。

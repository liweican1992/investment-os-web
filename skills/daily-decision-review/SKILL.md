---
name: daily-decision-review
description: "每日盘面决策记录、日度快照与复盘：把 ai-berkshire 的收盘事实和可验证判断分别固化为日度日志与跨股票台账，并在1/3/5个交易日后验证价格表现。"
---

# 每日盘面决策记录与复盘

用于用户每天用 ai-berkshire 分析股票走势后，把收盘事实与主观结论拆开保存，避免事后改写或把重复判断误当成大量样本。

## 适用场景

- 用户说“记录今天判断”“加入复盘台账”“以后验证这个结论”
- 用户在多个对话中分析多只股票，需要集中记录
- 用户要求“复盘前几天的结论是否被验证”
- 用户要求“检查 open decisions / 待复盘记录”

## A股真实持仓上下文（条件必读）

当记录或复盘 A股、A股 ETF 的盘面或交易判断时，先读取：

```text
网页任务提供的 `context.json`；非网页任务中由用户明确提供的组合文件
```

该文件是用户真实 A股持仓的唯一事实来源。记录决策前确认标的是已持仓、空仓观察池还是忽略项（如新标准券逆回购），并在台账中明确区分“开第一笔”和“已有仓位的加/减仓”。研究判断不能自动覆盖持仓档案，只有用户确认后的真实交易或持仓变动才能更新它。

工作目录：

```bash
export INVESTMENT_OS_DECISION_JOURNAL="${INVESTMENT_OS_DECISION_JOURNAL:-$HOME/Documents/InvestmentOS/decision-journal}"
export SKILL_DIR="${CODEX_HOME:-$HOME/.codex}/skills/daily-decision-review"
```

网页任务不运行本段旧 CSV 工具：网页的交易流水和未来决策卡必须通过工作台 API 写入，以维持对象引用链。仅在直接使用本 Skill 且用户明确要求独立台账时运行以下工具。

主表：

```bash
$INVESTMENT_OS_DECISION_JOURNAL/decisions.csv
```

日度快照：

```text
$INVESTMENT_OS_DECISION_JOURNAL/daily_reviews.csv
```

工具：

```bash
rtk python3 $SKILL_DIR/scripts/journal.py
rtk python3 $SKILL_DIR/scripts/daily_review.py
```

## 工作流

### 1. 每个交易日先固化不可覆盖的收盘快照

先新增当日有实质变化的决策，再用 `daily_review.py append` 记录一次收盘快照。字段包括真实权益市值、权益仓位、当日估算盈亏、指数/风格、持仓与观察池收盘价、观察池触发项及动作摘要。

- 每个交易日只保留一条最终快照；同日重复复盘不改写原记录。
- 快照不等于交易，不修改真实持仓，也不计入决策样本数。
- 用 `daily_review.py summary` 查看组合按市值计算的连续表现。

### 2. 只把新的或变化的判断固化为可验证假设

不要把每天重复的“持有/等待/不追”追加成多个相同决策。仅在以下情况新增台账：动作、价格区、暂停条件或基本面假设发生实质变化。

记录字段：

- `symbol`：股票代码
- `name`：股票名
- `price`：做出判断时价格
- `action`：`buy_watch` / `wait` / `no_chase` / `wait_confirm` / `wait_etf_preferred` / `add` / `reduce` / `sell`
- `position`：建议仓位
- `buy_zone`：买入区
- `add_zone`：加仓区
- `stop_rule`：暂停/止损/重新评估条件
- `thesis`：一句话投资假设
- `horizon`：复盘窗口，默认 `1d,3d,5d`

追加记录示例：

```bash
rtk python3 $SKILL_DIR/scripts/journal.py add \
  --symbol 000034 \
  --name 神州数码 \
  --price 28.01 \
  --action buy_watch \
  --position '0.3%-0.5%' \
  --buy-zone '27.5-28.2' \
  --add-zone '26.0-27.0' \
  --stop-rule '跌破27.5且继续放量下杀则暂停' \
  --thesis '国产算力订单兑现期权，回到可买区但只买第一笔' \
  --horizon '1d,3d,5d'
```

### 3. 复盘开放决策

查看所有待复盘记录：

```bash
rtk python3 $SKILL_DIR/scripts/journal.py due
```

拉当前行情并计算开放记录的当前收益：

```bash
rtk python3 $SKILL_DIR/scripts/journal.py check
```

只看某只股票：

```bash
rtk python3 $SKILL_DIR/scripts/journal.py check --symbol 000034
```

再用收盘快照给出固定的交易日后价格证据：

```bash
rtk python3 $SKILL_DIR/scripts/daily_review.py decision-score --horizons 1,3,5
```

`decision-score` 只对“决策当日已有收盘快照”的记录，显示决策价到之后第1/3/5个已记录交易日收盘价的变化；它不自动断言“等待”或“不追”正确，最终状态仍需结合原纪律人工判定。

### 4. 人工判定验证结果

复盘后更新状态：

```bash
rtk python3 $SKILL_DIR/scripts/journal.py update \
  --id 1 \
  --status validated \
  --notes '1日后从28.01涨至28.80，买入区判断有效'
```

状态：

- `open`：待验证
- `validated`：判断被验证
- `invalidated`：判断被证伪
- `mixed`：部分验证
- `closed`：不再跟踪

## 与 ai-berkshire 的关系

ai-berkshire 已有：

- `thesis-tracker`：买入论文季度跟踪
- `thesis-drift`：论文漂移检测
- `momentum_backtest.py`：偏量化策略回测
- `report_audit.py`：报告数据抽检

日度快照负责防止事后改写；决策台账负责避免重复样本；两者结合后，才能把每日主观判断接回 ai-berkshire 的投研体系。

## 输出要求

回答用户时要明确区分：

- 今日盘面判断
- 已追加的日度快照日期和动作摘要
- 已记录到台账的可验证假设
- 未来复盘窗口
- 当前 open decisions 的验证状态

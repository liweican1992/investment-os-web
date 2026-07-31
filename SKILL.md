---
name: investment-os-web
description: "本机投资工作台：用网页维护 A 股/美股持仓与观察池，冻结分析快照，并通过本机 Codex 调用已安装的投资研究 Skills。"
---

# Investment OS Web

当用户要在网页中维护投资组合、手动生成晨报/收盘复盘/单股研究，或查看历史分析记录时使用。

## 启动

在本 Skill 目录执行：

```bash
python3 server.py
```

默认只监听 `127.0.0.1:8766`，工作区为 `Documents/InvestmentOS`。如用户明确指定位置，可改用：

```bash
python3 server.py --workspace /absolute/path/to/InvestmentOS
```

打开 `http://127.0.0.1:8766`。

## 工作区原则

- Skill 目录只保存程序；用户的数据只保存在选定工作区。
- `portfolios/*.yaml` 与 `portfolios/watchlists/*.yaml` 是组合事实来源；网页修改后以原子写入保存。
- 日常买卖通过网页“记录买卖”追加到 `journal/transactions.jsonl`，再自动更新对应的当前持仓；不要用编辑表格替代交易流水。
- 每次分析在 `analyses/YYYY-MM-DD/<run-id>/` 下保存 `context.json`、`record.json`、`result.md`，后续任务不得覆盖其输入快照。
- 这些 `.yaml` 文件采用 JSON 语法，兼容 YAML 1.2，因此不要求安装额外 Python 依赖。

## 规格驱动开发（SDD）

- 项目的需求、架构、优先级和实施计划分别维护在 `docs/sdd/PRD.md`、`docs/sdd/architecture.md`、`docs/sdd/backlog.md` 与 `docs/plans/`；完整流程见 `docs/sdd/README.md`。
- 新功能或行为变更先找到或新增 Backlog 编号，明确验收标准和数据边界，再修改实现；完成后回写验证证据、版本记录和 Changelog。
- 研究记忆、报告洞见和决策卡均是可追溯的辅助层，不能覆盖 `portfolios/` 与 `journal/` 中的用户事实，也不能修改已经完成的分析档案。
- 所有功能的数据必须可联动：标的、持仓/观察池、交易流水、分析任务、来源、洞见、决策和验证用稳定 ID 相互引用；禁止创建脱离原始证据的页面专属副本。具体契约见 `docs/sdd/PRD.md` 的“数据联动原则”和 `docs/sdd/architecture.md` 的“引用完整性”。
- 分发时只包含源码、Skill、示例和版本清单；不包含用户工作区、持仓、报告、日志、OpenBB 缓存或 Codex 登录态。云端演进必须遵循 `docs/sdd/decisions/ADR-0001-portable-core-and-isolated-execution.md` 的存储、执行器与租户隔离边界。

## 分析运行

网页任务先展示预检确认，再运行本机已登录的 `codex exec`。晨报固定先遵循仓库内置的 `$investment-os-morning-brief`：只冻结组合、成本、观察池和研究条件；由 Skill 自主联网获取行情、隔夜市场、逐项持仓新闻/公告、财报日历和观察池事件，显著异动按 `$news-pulse` 归因。外部来源、时间与核验状态必须写入该次任务的 `research-sources.md`，联网市场事实不可覆盖冻结的仓位、成本或观察池条件。A 股“收盘复盘”固定路由到已安装的 `$a-share-portfolio-close-review`：以本次 `context.json` 的持仓、观察池与行情为唯一事实，不读取旧报告覆盖快照，不自动写入外部决策台账。其他任务优先调用 `$portfolio-intelligence-hub` 和相关研究 Skills。没有 `codex` 命令时，任务会保留为待处理，不伪造结果。

### 行情职责

- A 股收盘复盘在用户点击运行时，由网页服务自动调用行情适配器刷新持仓、观察池和大盘指数；随后预检展示刚刚获取、将被冻结的最终报价。晨报中的网页行情只用于工作台显示，分析用行情由 Skill 在执行中联网获取并留痕。
- 已开始运行的复盘 Skill 不主动重新拉取行情，只能使用 `context.json` 的冻结事实。这样报告可以被复核，且不会在执行中因为报价更新改变结论依据。

不执行交易，不在未获用户同意时将工作区暴露到局域网或公网，不将密钥写入工作区。

# Investment OS Web

当前版本：`0.7.5`

本机优先的投资工作台。网页维护 A 股和美股的持仓/观察池；每一次手动分析都会冻结输入快照，再使用本机已登录的 Codex 调用现有投资研究 Skills。

## 运行

```bash
python3 server.py
```

访问 [http://127.0.0.1:8766](http://127.0.0.1:8766)。默认个人工作区是 `Documents/InvestmentOS`，可改为：

```bash
python3 server.py --workspace /absolute/path/to/InvestmentOS
```

### 本地服务安全边界（SEC-01）

v0.7.5 仅支持 `127.0.0.1`、`localhost` 和 `::1` 回环地址；服务启动前会拒绝 `0.0.0.0`、局域网/公网地址及其他主机名。浏览器应访问本机回环 URL；不要通过反向代理、端口转发或公开绑定把此进程暴露到网络。

本版本不提供认证、租户隔离或云端就绪保证。未来的公网服务必须按 CLOUD-01/CLOUD-02 单独设计认证、租户工作区、隔离执行器和 secrets 边界，不能直接暴露本地进程。

## 快速安装与启动

仓库内提供本地安装、环境检查和启动入口；详见 [docs/INSTALL.md](docs/INSTALL.md)。克隆仓库后运行：

```bash
./scripts/investment-os setup --with-openbb
./scripts/investment-os serve
```

安装器在用户自己的 `Documents/InvestmentOS` 创建工作区并安装内置 Skills；`--with-openbb` 会先验证本机已有 OpenBB SDK/API，验证通过即复用且绝不修改该环境；未发现可用运行时时，才在应用目录的 `.runtime/openbb` 创建受管环境。`--force-managed-openbb` 可显式跳过复用。安装器不会引用开发者电脑路径、覆盖已有安装目录，或复制任何持仓、报告、密钥和 Codex 登录态。OpenBB 需要 Python 3.10+；普通网页服务仍支持 Python 3.9+。`./scripts/investment-os doctor` 可在不写入数据的前提下检查本机环境。

## 安装内置投研 Skills

仓库已经纳入网页使用的晨报、复盘、深度研究及其框架依赖。首次使用或要让网页改用本仓库维护的晨报 Skill 时，先显式安装到当前用户的 Codex Skills 目录：

```bash
python3 scripts/install-bundled-skills.py --dry-run
python3 scripts/install-bundled-skills.py
```

安装器默认拒绝覆盖同名 Skill；确认以仓库版本替换时才使用：

```bash
python3 scripts/install-bundled-skills.py --replace
```

当前电脑若只需让网页切换到新晨报契约、又不希望改动其他已安装 Skills，可只安装该入口：

```bash
python3 scripts/install-bundled-skills.py --only investment-os-morning-brief
```

也可指定自定义 Codex Skills 目录：`python3 scripts/install-bundled-skills.py --target /path/to/skills`。安装过程只复制 `skills/manifest.json` 声明的 Skill 定义与必要脚本，绝不复制持仓、分析档案、行情缓存、`.env`、密钥或 Codex 登录态。

程序只监听本机回环地址。首次启动会创建：

```text
InvestmentOS/
├── portfolios/                 # A 股 / 美股真实持仓与观察池
├── analyses/                   # 每次运行的输入快照、状态、Markdown 结果
├── research-memory/             # 标的/决策等可追溯研究索引（按版本逐步启用）
├── market-data/                # 后续行情与公告原始快照
├── journal/                    # 活跃流水与删除审计：transactions.jsonl / deleted-transactions.jsonl
├── reports/ backtests/
└── exports/ backups/ logs/
```

首次运行时，如本机保留有旧的 `data.json`，会仅用其中的 A 股快照初始化新工作区；该迁移文件包含个人数据，不纳入 Git。之后工作区独立保存。美股持仓与观察池可直接从网页添加。

## 版本库范围

- 程序与 Web Skill：本仓库根目录。
- 内置投研 Skills 源码与安装清单：`skills/`（其中 `$investment-os-morning-brief`、`$investment-os-intraday-analysis`、`$a-share-portfolio-close-review` 与 `$us-portfolio-close-review` 是网页分析的固定契约）。
- 交互评审记录：`docs/`。
- 本机个人工作区 `Documents/InvestmentOS`、行情快照、分析报告与生成的 `dist/` 安装包不纳入 Git。

发布前更新 `VERSION` 与 `CHANGELOG.md`，提交后创建对应 Git tag，例如 `v0.1.0`。内置 Skill 的运行副本位于 `~/.codex/skills/`；发布时从仓库中的版本生成安装包并按需安装。

## SDD 项目管理

项目以 [docs/sdd/README.md](docs/sdd/README.md) 管理需求、架构、Backlog 与实施计划。产品需求见 [docs/sdd/PRD.md](docs/sdd/PRD.md)：先完成可分发的大 Skill/Git 仓库，再在任务与数据契约稳定后演进云端隔离执行。对应计划为 [本地分发基础](docs/plans/2026-07-30-local-distribution-foundation.md) 和 [研究记忆中枢](docs/plans/2026-07-30-research-memory-hub.md)。后续功能应先更新对应规格和验收标准，再进入实现；用户个人工作区始终不纳入版本库。

## 当前范围

- 已实现：网页编辑、文件优先工作区、可审计交易流水、A 股/美股观察池、模式化分析预检、冻结研究数据包、默认双 worker 的 Codex CLI 任务队列、调用日志与渲染后的分析档案。每个 worker 同时只执行一个任务，任务目录和冻结输入彼此隔离；如本机资源有限，可在启动前设置 `INVESTMENT_OS_ANALYSIS_CONCURRENCY=1`，上限为 4。A 股交易按 100 股起、100 股递增；成交价可由最近保存的快照带入后再手动修改。若误记方向或数量，只能删除同一标的最新一笔流水并恢复交易前持仓；删除内容会留存在本机审计文件。
- 已归档、失败、待处理或已取消的分析任务可在“分析记录”详情中删除；删除会移除该任务目录，不影响当前组合、交易流水、市场数据或其他分析档案。
- 晨报与单股研究会以 `workspace-write`、自动批准、命令联网和实时网页检索启动本机 Codex。晨报按内置 `$investment-os-morning-brief` 自主联网抓取市场行情、隔夜驱动、逐项持仓新闻/公告、财报日历和观察池事件；明显异动按 `$news-pulse` 追溯原因。所有联网资料及失败尝试都写入任务目录的 `research-sources.md`，且不会覆盖组合事实。A 股与美股收盘复盘默认只使用刷新后冻结的市场快照；用户可显式启用“联网补充复盘”，仅补充会改变行动的公告、新闻与行业背景。美股复盘使用项目内置 `$us-portfolio-close-review`。任务失败可查看原始事件流，并且可用同一冻结输入安全重试一次。
- 晨报正文是开盘前行动简报：优先展示今天三项需要核验/避免的事项与仅有变化的持仓行动卡；全量行情、URL、失败请求和调查过程只保留在同一任务的 `research-sources.md` 与执行档案中。
- 盘中分析适用于组合级异动核验：网页会先刷新并冻结所选市场的指数、真实持仓和观察池行情；`$investment-os-intraday-analysis` 再联网核验会改变纪律的异动、公告、新闻与行业驱动。报告展示市场与组合日内变动、全部持仓行动卡、观察池例外、收盘前验证和明确不做项；不会修改交易、持仓、成本或观察条件。持仓行可维护“盘中纪律 / 收盘前验证”，规则会随任务冻结；未填写时报告明确显示缺口，不从历史报告猜测。
- A 股在常规收盘后、美股在纽约时间 16:00 后发起盘中分析时，必须选择切换为对应市场收盘复盘或明确继续盘中任务。此提示按市场时区和常规工作日计算，不替代交易所假期日历或实际行情快照。
- 美股个股与指数的日涨跌幅统一由同一 Yahoo 日线响应中的相邻两个有效收盘价计算，不再将 `regularMarketPrice` 与可能跨交易日的 `regularMarketPreviousClose` 混用；行情源缺少相邻日线时会明确降级标注。
- 美股行情在本机 OpenBB API 运行时优先通过其 `yfinance` provider 获取；OpenBB 或单项请求失败才降级直连 Yahoo Finance。快照会保留实际 provider、相邻日线涨跌基准和降级原因；A 股仍使用已验证的公开行情适配器。
- “数据与工作区”页展示本机 OpenBB SDK/API 的就绪状态，并可启动或停止由本工作台创建的 `127.0.0.1:6900` API。为兼容当前本机 CFTC 插件的证书错误，网页启动时会禁用 API 生命周期钩子；日志保存在 `logs/openbb-api.log`。
- 标的档案：从持仓和观察池打开同一标的的纵向档案，查看行情、当前持有/观察条件、流水、研究雷达和分析历史。分析历史只按目标任务、冻结持仓/观察池或结构化洞见索引关联，并可按任务类型与关联方式筛选；不会扫描报告正文猜测提及，也不会修改历史档案。打开档案不会调用联网或 Codex；股票雷达仅由用户确认后创建的完整研究任务写入的、可校验的 `stock-profile.json` 渲染。ETF 当前不展示股票雷达；结构化缓存失败不会隐藏原始报告。
- 股票真实持仓的标的档案可发起“交易纪律生成器”：用户先选择持仓定位、加仓／减仓态度与特别要求，系统再冻结偏好、行情和可用研究摘要，生成“持有／加仓／减仓／暂停／收盘验证”五项候选行动卡。A 股任务会额外冻结近期日线及 5／20／60 日价格区间、财务摘要与公告状态（东方财富优先、临时失败时新浪降级，并保留实际口径与来源），让模型基于可回溯事实提出候选价带；服务端不生成买卖信号。新版每项都显示价格区间和触发条件，不能只给抽象原则；依据与来源保存在草案档案；只有用户明确采用，五项规则才写入当前盘中纪律并留下版本记录。若 CLI 只写入了有效结构化行动卡，网站会透明地渲染为归档报告，不会将其伪装成完整模型正文。
- 下一步：结构化决策记录、可选择的历史上下文与规则回测。

研究工具不执行交易，分析内容不构成投资建议。

## 工作流说明页

用于介绍设计思路、数据边界和可实现能力的单页说明在 [docs/investment-os-workflow-overview.html](docs/investment-os-workflow-overview.html)。浏览器直接打开即可演示，不依赖运行中的服务或个人数据。

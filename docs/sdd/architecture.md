# Investment OS Web 架构规格

**状态：** 已确认基线；研究记忆中枢、可分发与云端适配为待实施设计
**关联需求：** [PRD.md](PRD.md)（DIST-01、RM-01 至 RM-06、CLOUD-01 至 CLOUD-02）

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

### 本地服务安全边界（SEC-01）

v0.7.5 的服务边界是回环地址（`127.0.0.1`、`localhost`、`::1`）。静态 HTTP 表面采用显式 allowlist，只服务 `/`、`/index.html`、`/app.js`、`/styles.css`、`/report-links.css` 和 `/market-snapshot.css`；不会回退到 `SimpleHTTPRequestHandler` 的仓库目录服务，因此源码、`.git`、隐藏文件、README、Skill 清单和编码/普通路径遍历都返回 `404`。报告与日志不属于静态文件表面，只能通过各自已校验的分析路由访问。

所有带 `Origin` 的 `POST`、`DELETE` 和 `OPTIONS` 请求先经过请求守卫：缺少 `Origin` 有意保留给同机 CLI/测试客户端；存在 `Origin` 时必须是无凭据的 HTTP(S) 同源请求，并与请求 `Host` 精确匹配。`null`、格式错误和外部来源在读取请求体或触碰工作区前拒绝。JSON 请求体有大小、编码、根类型、嵌套、字符串和集合上限，拒绝不会产生工作区副作用。

重试与完整报告重生成共享同一份可重放字段契约：从源记录深拷贝市场、分析类型、研究方式、研究 bundle、网络补充、执行 profile、标的、备注、标的 key、profile/纪律草案请求和生成偏好；生命周期字段与端点关系字段重新生成。存在且非空的原始 `execution_profile` 原样保留，只有缺少该字段的旧记录才使用分析类型与网络补充计算兼容回退。两类端点都保留源任务冻结的 `context.json`，仅替换 `context.request` 并写入已有审计时间和源运行 ID。

SEC-01 只加固本地产品边界，不增加认证或云端能力声明。公网/反向代理、多租户授权、租户工作区、隔离执行器和云端 secrets 模型仍属于 CLOUD-01/CLOUD-02，不能通过公开绑定此进程提前实现。

### 本机执行并发（OPS-01）

`ANALYSIS_QUEUE` 是进程内待领取队列；服务启动时默认启动两个独立的 daemon worker。每个 worker 从队列领取一项后，才调用一个 Codex CLI 子进程，因此同一任务不会被重复执行；短暂的 `record.json` 状态写入仍由 `WRITE_LOCK` 保护。`INVESTMENT_OS_ANALYSIS_CONCURRENCY` 可在启动前配置为 1–4，缺失或无效值回退为 2。`queue_depth` 仅指尚未领取的项目，`analysis_concurrency` 指当前进程配置的 worker 容量。

任务之间不共享工作目录：每次运行继续只写入 `analyses/YYYY-MM-DD/<run-id>/` 下的 `context.json`、执行日志、来源和报告。未来托管版可将这一并发容量替换为租户级配额和分布式 worker，但不得改变单个 `AnalysisJob` 的目录隔离与归档契约。

### 可替换分析执行器（AX-01）

分析业务层只负责冻结输入、生成 Prompt、维护 `record.json` / `execution.json`、校验结构化输出和归档最终报告；进程启动、超时、终止、原始 stdout/stderr 与 Codex 事件保存属于 `AnalysisExecutor`。第一阶段提供三个稳定角色：

```text
AnalysisExecutor
├── LocalCodexCliExecutor   # 生产默认；保持现有 codex exec 行为
├── FakeAnalysisExecutor    # 确定性测试，不访问模型或网络
└── CodexSdkExecutor        # Python 3.11 候选运行时；仅 discipline-draft 灰度
```

`ExecutionSpec` 只能引用当前工作区和本次 `run_dir` 下的允许输出路径；用户模型密钥仅以内存环境传入执行器，不得出现在对象 repr、Prompt、命令归档、事件或任务文件中。`ExecutionResult` 只返回状态、退出码、耗时和非敏感错误摘要。CLI 抽象完成后，现有 Prompt、Skill、`context.json`、`result.md`、超时和错误分类必须保持兼容。

### Codex SDK 单类型灰度（M3）

vm04 使用 `/disk1/liwc/venvs/investment-os-py311` 作为独立候选运行时，固定 `openai-codex==0.147.0`。生产进程仍以 `INVESTMENT_OS_ANALYSIS_EXECUTOR=cli` 为默认执行器，只有 `INVESTMENT_OS_SDK_ANALYSIS_TYPES=discipline-draft` 命中的任务通过 `CodexSdkExecutor`；allowlist 在代码中再次收敛，其他类型即使环境变量误填也继续走 CLI。

SDK 适配器惰性导入 `openai_codex`，用 `CodexConfig`、`ApprovalMode.deny_all`、`Sandbox.workspace_write` 和 ephemeral Thread 创建 TurnHandle。SDK 初始化、Thread 创建或 TurnHandle 返回前的异常可以回退一次 CLI；TurnHandle 返回后不回退，避免重复模型调用。`stream()` 的原始通知写入 `codex-events.jsonl`，经环境值、API Key 字段和敏感模式递归脱敏；内部 `execution-events.jsonl` 只保存统一事件。取消和超时由后台监控调用 `TurnHandle.interrupt()`。

M3 切换由 `scripts/vm04-investment-os-service.sh` 的四道门禁控制：Python/依赖候选验证、回环影子服务、人工构造且不含用户数据的真实 SDK 生命周期、应用树备份。任何门禁或健康检查失败都不切换；已切换服务可由脚本回滚至 Python 3.9 + `INVESTMENT_OS_ANALYSIS_EXECUTOR=cli` + 空 SDK allowlist。生产工作区与密钥路径只作为既有启动参数引用，不参与验证输入。

### 统一执行事件与取消（AX-02）

原始 `codex-events.jsonl` 继续作为后端专属审计记录；业务和网页只依赖新增的 `execution-events.jsonl`。内部事件采用 `investment-os/execution-event-v1`，以单调 `sequence` 支持 `after` 游标增量读取，首版事件类型限定为运行开始/完成/失败/取消、工具开始/完成和截断说明。原始命令、工具参数和环境变量不进入内部事件；未知但符合 schema 的未来事件可被读取，损坏 JSONL 行被局部忽略。

运行中取消使用进程内活跃注册表，键为 `(workspace_root, run_id)`，值为当前执行的取消 Event。状态机为 `queued → cancelled` 与 `running → cancelling → cancelled`；终态和 `cancelling` 拒绝重复取消。CLI 执行器在轮询期间观察 Event，对整个进程组先发 SIGTERM，宽限期后再发 SIGKILL。服务重启无法恢复原子进程，因此 `cancelling` 直接归档为 `cancelled` 并写入 `run.cancelled`，不得重新排队。

问答与投研执行保持双轨：`ConversationService` 只能通过服务端白名单只读工具读取当前用户事实；M4 首版以每条消息一个只读 SDK Turn、用户工作区会话档案和服务端轮询/取消实现，不使用共享常驻 app-server。需要长时间联网研究时必须显式创建现有 `AnalysisJob`。浏览器不得直接连接 Codex SDK/app-server，共享多用户凭证、跨工作区工具和由问答自动写 Portfolio/Journal 均被禁止。完整决策见 [ADR-0003](decisions/ADR-0003-codex-runtime-and-conversation-routing.md)。

## 2. 可携带的核心与可替换适配器

当前实现是轻量单体服务，适合本地分发和快速迭代；不提前拆微服务。为支持两个阶段目标，后续功能必须依赖稳定的领域对象和任务档案契约，而不是浏览器、本机路径或 `subprocess` 的细节。

```text
                ┌── 本机 Web（当前） ──┐
浏览器 / API ───┤                     ├── WorkspaceStore ── 本地文件 / 租户存储
                └── 托管 Web（未来） ──┘
                              │
                         AnalysisJob 契约
                              │
                ┌── LocalCodexExecutor（当前）
                └── IsolatedRemoteExecutor（未来）
```

`AnalysisJob`、`context.json`、`record.json`、`result.*`、`research-sources.md` 与未来的 `insights.json` 是跨部署形态的可移植契约。执行器只接收任务目录的显式输入并写回受限的任务输出；它不能直接读取其他工作区或未经选择的用户文件。

### 盘中分析任务（IA-01）

`analysis_type=intraday` 复用同一个 `AnalysisJob` 和队列契约。确认前，A 股使用既有公开行情适配器、美股使用 OpenBB 优先/Yahoo 降级适配器刷新本市场的指数、持仓与观察池；所得快照被写入当前 portfolio/watchlist 后立即冻结进任务 `context.json`。A 股快照可保留适配器提供的开盘、日内高低、成交量和成交额。`intraday_action_context` 仅由同次冻结的持仓、观察池和行情派生出组合日内变动、全持仓行动卡输入与来源时间，不能作为新的行情事实回写。

持仓上的 `intraday_plan` 是用户编辑、可随任务冻结的纪律事实；它不由模型、历史报告或刷新适配器写入。Skill 必须覆盖所有真实持仓，并在规则缺失时明确缺口，而不是猜测价格线。执行器可以联网取得解释异动的公开资料，但只能写入该任务的 `research-sources.md` 与 `result.md`，不得写入交易、持仓、成本或观察条件。

未来云端执行器应在租户限定的任务目录内沿用这一顺序：刷新适配器 → 冻结输入 → 隔离运行 `$investment-os-intraday-analysis` → 归档允许输出。实时推送、自动盯盘和交易执行不属于 IA-01。

### 收盘时段路由保护（IA-02）

`market_session_state` 是服务端的纯函数，使用 `Asia/Shanghai` 与 `America/New_York`（含夏令时）给预检返回常规交易时段提示。它不是交易所假期日历，周末/非时段只给出提示；行情是否实际更新仍由市场适配器决定。A 股交易日 15:00 后、美股交易日 16:00 后的 `intraday` 预检均返回 `requires_intraday_confirmation=true` 和 `recommended_analysis_type=close-review`；服务端只在 `after_close_confirmed=true` 时允许继续创建盘中任务，防止绕过网页静默误路由。前端可将任务切换至对应市场的收盘复盘；两者都不生成中间任务或改写原始事实。

### 美股收盘复盘（CR-02）

`analysis_type=close-review, market=us` 在创建 `AnalysisJob` 前调用 `refresh_us_market_indexes`，再将刷新后的指数、真实持仓、观察池及其 `last_quote_refresh` 冻结入 `context.json`。执行器在隔离任务目录中调用项目随附的 `$us-portfolio-close-review`，归档 `result.md`、执行日志与可选 `research-sources.md`。默认仅使用冻结事实；用户显式启用联网补充时，Skill 可核验 SEC/IR、交易所披露和新闻，但只能写进任务档案，不能改写市场快照、Portfolio 或 Journal。

未来云端执行器复用相同的 `AnalysisJob` 输入/输出契约：将刷新适配器置于租户范围、冻结输入后在受限工作目录执行，并只归档允许输出。

## 3. 数据域与不可变性

| 数据域 | 位置 | 可变性 | 责任 |
| --- | --- | --- | --- |
| Portfolio | `portfolios/` | 当前状态可更新 | 持仓与观察池唯一事实 |
| Journal | `journal/transactions.jsonl` | 追加；删除进入审计文件 | 交易行为与持仓变更依据 |
| Analysis archive | `analyses/YYYY-MM-DD/<run-id>/` | 完成后不可改写 | 输入、提示词、来源、日志和报告审计 |
| Market cache | `market-data/` | 可刷新 | 网页展示/复盘冻结的候选行情，不是晨报事实 |
| Research memory（计划） | `research-memory/` | 追加、版本化 | 标的索引、洞见、决策卡、上下文清单 |

### 宏观上下文适配器（MC-01）

宏观行情不写入任一市场的 Portfolio。`MacroContextAdapter` 将中美国债收益率与跨市场行情适配为 `investment-os/macro-context-v1`，写入 `market-data/macro/latest.json`，并在每次显式刷新时额外保存按日期和时间命名的不可覆盖快照。单项指标包含稳定 key、分组、值、单位、当日/相邻数据变化、数据日期、provider、status 与可选 fallback/error；聚合状态由指标状态计算，规则化 headline 只依赖当前结构化值。

首页 `GET /api/dashboard` 只返回已缓存快照，`POST /api/macro/refresh` 才可联网刷新。刷新采用按指标合并语义：本次成功值覆盖旧值；本次失败且存在旧值时复制旧值并标记 stale，同时记录本次错误；两者都不存在时记录 missing。分析任务创建路径只读取 `latest.json` 并深拷贝到顶层 `macro_context`，不因创建任务隐式联网。重试与重生成保留源 `context.json`，因此宏观事实与其他冻结输入具有相同审计语义。

## 4. 研究记忆中枢的数据模型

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

### IP-01 首版档案缓存

首版不引入会与原始档案失同步的页面数据库。读取端用 `InstrumentKey` 扫描当前 Portfolio、Watchlist、Journal 和 Analysis archive；单股研究在其不可变任务目录中可选写入 `stock-profile.json`，作为该次研究的结构化缓存。读取端选择同一标的最新、校验通过的缓存，并始终保留 `analysis_id` 回链。

```text
analyses/<date>/<run-id>/
  ├── record.json                 # profile_requested / InstrumentKey
  ├── result.md                   # 完整、不可变研究正文
  └── stock-profile.json          # 可选；只由本次 Skill 写入，服务端校验
```

`stock-profile.json` 的 schema 是 `investment-os/stock-profile-v1`。必须有 `instrument_key`、`analysis_id`、`as_of`、`summary`、`dimensions[]`；五个固定维度均需带 `score`（0–100）、`evidence[]`、`source_refs[]` 和 `data_status`。任何缺失、超界或标的/任务不匹配都会标为不可用，绝不能由服务端或前端补分。缓存有效期为展示提示，不触发自动研究。

`insights.json` 是原报告的索引，不替代原报告。建议字段：`schema`、`analysis_id`、`instrument_keys`、`created_at`、`parse_status`、`conclusion`、`thesis_points[]`、`risks[]`、`conditions[]`、`verification_items[]`、`source_refs[]`。未知值必须是缺失/待解析，不能由服务端补造。

### AH-01 分析历史关联

档案读取端以 `InstrumentKey` 扫描不可变的 `record.json`、`context.json` 与可选 `insights.json`，按下列优先级建立只读关联：直接研究目标、`insights.instrument_keys[]`、冻结持仓、冻结观察池。关联行保存的只是任务 ID、类型、时间、状态、关联方式和报告存在性；报告正文不参与关键词匹配，也不被复制或写回。缺少或损坏 `context.json` 的非目标任务不关联。

### 引用完整性（DL-01）

所有新增对象都必须携带自己的 `id`、`schema`、`created_at` 与上游 `refs[]`。引用仅存 ID 和必要的显示摘要，不能复制并当作新的事实来源：

| 对象 | 必需上游引用 |
| --- | --- |
| 交易流水 | `instrument_key`、交易前后持仓状态 |
| 分析任务 | 冻结组合/观察池、交易上下文、所选历史对象 |
| 洞见 | `analysis_id`、`source_refs`、`instrument_keys` |
| 决策卡 | `instrument_key`、`analysis_id` / 洞见 ID、用户确认时间 |
| 验证/回测 | 决策卡/规则 ID、数据快照/行情版本、计算版本 |

服务端在写入时校验引用对象是否存在且属于同一工作区（未来云端还须属于同一 `tenant_id`）。删除/撤销后不篡改已完成档案：保留失效引用的 ID 与删除状态，读取端显示数据不可用原因。

## 5. 上下文装配协议

1. 用户选定市场、标的、任务类型与研究方式。
2. 服务从 Portfolio/Journal 获取当前用户事实；从标的索引获得相关历史候选项。
3. 网页展示候选上下文并让用户勾选可选项；当前真实持仓和目标标的是协议要求的必要内容。
4. 服务将选择写入本次 `context.json` 的 `context_manifest`，记录对象 ID、版本/时间、摘要、是否必选及选择来源。
5. Prompt 只引用 `context_manifest` 内的对象。Skill 仍可联网取得研究事实，但不得用其覆盖用户事实。
6. 任务完成后，生成洞见索引、更新标的索引；若失败则仅保留运行档案，不创建伪洞见。

## 6. API 与 UI 原则

- API 以资源为中心：`/api/instruments`、`/api/instruments/<key>`、`/api/analyses`、`/api/decisions`、`/api/context-preview`。实现时定义 JSON Schema/契约测试，再实现路由。
- 首页是“今日工作台”，分析记录是“审计列表”，标的档案是“纵向研究入口”；相同状态只由一个主视图负责展示。
- 删除档案不应删除 Journal/Portfolio；应同步移除索引引用，并保留必要的删除审计或提示。
- 所有导出都按用户显式选择的标的和对象白名单生成。

## 7. 分发与托管边界

### 本地发行（DIST-01）

- 仓库/大 Skill 包应包含应用源码、子 Skills、版本清单、安装/诊断脚本、示例工作区和文档；`Documents/InvestmentOS` 等真实工作区必须始终在包外。
- `skills/manifest.json` 是内置投研 Skill 的安装白名单；`scripts/install-bundled-skills.py` 只安装清单中的目录，默认拒绝覆盖同名 Skill，只有显式 `--replace` 才能替换。Skill 包不得用软链接或绝对路径指向开发机的 `~/.codex`、`ai-berkshire` 或工作区。
- 网页晨报以 `$investment-os-morning-brief` 为稳定正文与来源契约；其他 bundled Skills 是显式依赖，不依靠安装者机器中恰好存在的未版本化 Skill。安装器仅复制定义和运行资源，不复制任何 workspace、报告、缓存、`.env` 或 Codex 登录态。
- 将工作区路径、端口、可选行情适配器等放入用户本机配置，不能硬编码开发者路径或机器状态。`scripts/setup-local.py --with-openbb` 先对显式路径、用户已有配置、运行中的本机 OpenBB API、`openbb` 命令和常见 Python 做导入验证；有效运行时只被引用、绝不修改，无可用运行时时才在应用目录的 `.runtime/openbb` 创建受管运行时并把路径写入安装者自己的 `workspace.yaml`。发现过程不扫描用户目录，也不从旧开发机路径猜测 OpenBB。
- 安装诊断只检查 Python、Codex CLI、登录可用性和可选依赖；不能上传配置或读取/复制用户持仓。
- 同一 `AnalysisJob` 格式必须能从一台电脑安全导出、导入或在测试目录重放。

### 托管执行（CLOUD-01 / CLOUD-02）

- 服务端由 API 网关、身份/授权层、任务队列、无状态 Web/API 服务、隔离工作执行器、租户存储和审计/观测组成。初期保持模块化单体 + 单独 worker，不需要微服务网格。
- 每个任务使用租户限定的临时工作目录、最小权限文件系统、受控网络出口、资源/时长上限和独立日志；完成后仅归档允许的输出。
- `WorkspaceStore` 在本地实现为文件系统；云端实现必须在每个读写操作中要求 `tenant_id`，并将其作为存储键/授权条件的一部分，而不是 UI 层过滤。
- `AnalysisExecutor` 在本地实现为已登录的 Codex CLI；云端真实实现需单独确认供应商支持的服务端授权方式。禁止复制个人 `~/.codex`、OAuth token、浏览器 Cookie 或桌面登录会话至服务器。
- 未确认真实模型执行前，云端开发只使用 fake executor/受控测试任务，验证任务生命周期、隔离和档案契约。

## 8. 非功能要求

1. 本地优先（本地形态）：无云端依赖、无额外模型 API Key；本机 Codex CLI 是研究执行入口。云端形态下用户自带模型 API Key，边界见 ADR-0002。
2. 可追溯：任何结论可回到报告、输入、来源和执行记录。
3. 隐私最小化：提示词仅携带完成任务所需的用户事实与用户选中的历史摘要。
4. 可恢复：流水撤销、删除和索引更新须有失败保护；索引可由现存档案重建。
5. 兼容性：不破坏 v0.6.7 及之后版本创建的工作区；新索引可懒生成，旧档案可逐步回填。
6. 可分发：干净安装不需要开发者机器路径、个人数据或自建 API Key；升级不覆盖工作区。
7. 多租户安全（云端目标）：所有 API/存储/队列/日志以 `tenant_id` 授权；默认拒绝跨租户访问，敏感字段静态与传输加密，任务输出进行大小/类型限制。
8. 可运维（云端目标）：记录结构化任务日志、执行耗时、资源/成本、失败分类和审计事件；先定义每租户并发、任务时长、存储保留和恢复目标，再选择托管基础设施。

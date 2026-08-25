# Codex Harness 与大模型问答升级实施计划

> **For Codex:** 实施时使用 `executing-plans`，按任务逐项执行并在每个阶段等待验收。不得自动提交、推送或部署。

**Goal:** 在不改变现有认证、用户数据和分析档案契约的前提下，抽象 Codex 执行层、增加统一事件与运行中取消、灰度接入 Codex SDK，并为后续大模型问答建立独立且可委派投研任务的架构。

**Architecture:** 保留当前模块化单体和进程内队列。分析业务继续创建并冻结 `AnalysisJob`，`AnalysisExecutor` 只负责受限运行及事件；普通问答由独立 `ConversationService` 负责，复杂研究通过现有分析任务接口委派给 Codex。CLI 始终保留为默认回退，app-server 仅在持续交互需求成熟后评估。

**Tech Stack:** Python 标准库 HTTP 服务、原生 JavaScript、Firebase Auth、Codex CLI、可选 Python Codex SDK、JSONL 事件与本地文件工作区。

---

## 范围与非目标

本计划包含：

- `AnalysisExecutor`、`ExecutionSpec`、`ExecutionResult`、统一执行事件；
- CLI 执行器等价迁移；
- Fake 执行器与依赖注入；
- 运行中取消和增量事件读取；
- vm04 Python 3.11 资格验证；
- Codex SDK 单类型灰度；
- 问答后端边界和只读工具 MVP。

本计划暂不包含：

- 拆分微服务或引入 Kubernetes；
- 浏览器直连 Codex/app-server；
- 共享多用户 app-server；
- 自动交易或由问答直接修改持仓；
- 第一阶段就替换全部 CLI 任务；
- 公网 WebSocket。

## 非功能验收

- CLI 模式下现有 Prompt、Skill、结果文件和错误文案保持兼容。
- 任一执行器只能访问当前用户工作区及本次任务目录。
- API Key 不得出现在 `record.json`、`execution.json`、事件、Prompt、stdout 或 stderr。
- vm04 继续限制总并发为 4；后续增加每用户排队上限前不得提高。
- 运行中取消请求应在 5 秒内向子进程发送终止信号。
- SDK 灰度失败可通过环境变量恢复 CLI，不改档案格式。
- 对话 MVP 默认只读，不提供交易、持仓或观察池写工具。

---

### Task 0: 固定基线与实施边界

**Files:**

- Review: `server.py:4114-4405`
- Review: `server.py:5134-5150`
- Review: `auth.py`
- Review: `scripts/vm04-investment-os-service.sh`
- Review: `tests/test_analysis_timeout.py`
- Review: `tests/test_analysis_replay.py`

**Step 1: 核对工作区状态**

Run:

```bash
rtk git status --short
```

Expected: 明确列出当前观察池纪律功能等既有未提交修改；不得自动 stash、reset 或覆盖。

**Step 2: 选择实施基线**

由用户确认当前未提交修改如何归档后，再创建 `codex/` 前缀的实施分支或独立 worktree。计划阶段不替用户提交。

**Step 3: 跑现有执行相关测试**

Run:

```bash
rtk python3 tests/test_analysis_timeout.py
rtk python3 tests/test_analysis_concurrency.py
rtk python3 tests/test_analysis_replay.py
rtk python3 tests/test_firebase_auth.py
```

Expected: 全部通过，作为行为等价基线。

---

### Task 1: 确认架构决策与规格编号

**Files:**

- Review/accept: `docs/sdd/decisions/ADR-0003-codex-runtime-and-conversation-routing.md`
- Modify: `docs/sdd/architecture.md`
- Modify: `docs/sdd/backlog.md`
- Modify: `docs/sdd/PRD.md`

**Step 1: 在 backlog 增加需求项**

建议编号：

- `AX-01`：可替换分析执行器和 Fake 执行器；
- `AX-02`：统一事件和运行中取消；
- `AX-03`：Codex SDK 灰度与 CLI 回退；
- `QA-01`：只读大模型问答与分析任务委派。

**Step 2: 在架构规格写清双轨边界**

```text
ConversationService ── 普通问答 / 只读工具
        │
        └── 显式创建 AnalysisJob
                    │
             AnalysisExecutor
             ├── LocalCodexCliExecutor
             ├── CodexSdkExecutor
             └── FakeAnalysisExecutor
```

**Step 3: 记录安全约束**

明确共享用户凭证、跨工作区工具、浏览器直连执行器和自动写组合均为禁止项。

**Manual checkpoint:** 用户审阅 ADR 后再开始代码改造。

---

### Task 2: 定义执行器契约

**Files:**

- Create: `analysis_executor.py`
- Create: `tests/test_analysis_executor.py`

**Step 1: 写契约测试**

覆盖：

- `ExecutionSpec` 不在 `repr` 中显示环境变量；
- `ExecutionResult` 支持 completed、failed、timed_out、cancelled、blocked；
- 事件必须包含 schema、run_id、sequence、type、created_at；
- 不接受跨出任务目录的 stdout/stderr/event 路径。

**Step 2: 运行测试确认失败**

```bash
rtk python3 tests/test_analysis_executor.py
```

Expected: FAIL，模块尚不存在。

**Step 3: 实现最小契约**

建议接口：

```python
@dataclass(frozen=True)
class ExecutionSpec:
    run_id: str
    workspace: Path
    run_dir: Path
    command: tuple[str, ...]
    environment: Mapping[str, str] = field(repr=False)
    timeout_seconds: int = 1800


@dataclass(frozen=True)
class ExecutionResult:
    status: str
    exit_code: int | None
    duration_seconds: float
    error: str = ""


class AnalysisExecutor(Protocol):
    def execute(
        self,
        spec: ExecutionSpec,
        emit: Callable[[dict[str, Any]], None],
        cancelled: Callable[[], bool],
    ) -> ExecutionResult: ...
```

`environment` 只存在于内存，不允许被 `asdict()` 后写入档案。

**Step 4: 运行契约测试**

Expected: PASS。

---

### Task 3: 抽出 LocalCodexCliExecutor，保持现有行为

**Files:**

- Modify: `analysis_executor.py`
- Modify: `server.py:4210-4405`
- Modify: `tests/test_analysis_timeout.py`
- Create: `tests/test_local_codex_cli_executor.py`

**Step 1: 为现有 CLI 行为写失败测试**

覆盖：

- 命令仍使用 `codex exec --json --skip-git-repo-check`；
- 联网任务仍使用 `workspace-write`、`approval_policy=never` 和实时搜索；
- 子进程仍使用独立进程组；
- 超时先 SIGTERM，5 秒后才 SIGKILL；
- stdout、stderr 和原始 Codex JSON事件路径不变；
- API Key 不进入执行档案中的 command。

**Step 2: 将进程生命周期移动到执行器**

`server.execute_analysis()` 继续负责：

- 创建 Prompt；
- 写 `record.json` 和 `execution.json`；
- 校验 `result.md`、`stock-profile.json` 和纪律草案；
- 报告归一化与最终状态文案。

`LocalCodexCliExecutor` 只负责：

- 启动进程；
- 保存原始输出；
- 超时/取消；
- 返回 `ExecutionResult`；
- 发出执行事件。

**Step 3: 让 `execute_analysis()` 接受可选 executor**

```python
def execute_analysis(paths, run_dir, record, executor=None):
    executor = executor or default_analysis_executor()
```

队列和 HTTP API 暂不改变。

**Step 4: 运行等价回归**

```bash
rtk python3 tests/test_local_codex_cli_executor.py
rtk python3 tests/test_analysis_timeout.py
rtk python3 tests/test_analysis_replay.py
rtk python3 tests/test_discipline_drafts.py
rtk python3 tests/test_intraday_analysis.py
```

Expected: 全部通过，现有任务档案无 schema 破坏。

**Manual commit checkpoint:** 用户确认后再提交，建议提交信息 `refactor: extract codex analysis executor`。

---

### Task 4: 增加 FakeAnalysisExecutor 与依赖注入

**Files:**

- Modify: `analysis_executor.py`
- Modify: `server.py:4132-4160`
- Modify: `server.py:5504-5575`
- Create: `tests/test_fake_analysis_executor.py`

**Step 1: 定义 Fake 场景**

- success：写入合法 `result.md`；
- failure：返回错误，不生成报告；
- timeout：保留部分事件；
- cancelled：停止后不进入 completed；
- missing-result：执行成功但缺少输出；
- malformed-events：业务层忽略未知事件但保留原始记录。

**Step 2: 增加执行器选择器**

```text
INVESTMENT_OS_ANALYSIS_EXECUTOR=cli|fake|sdk
```

生产默认必须为 `cli`。`fake` 只允许测试或显式开发环境使用。

**Step 3: 注入 Worker**

Worker 从执行器工厂取得实例，不在路由中直接构造 SDK/CLI。

**Step 4: 跑无真实 Codex 的生命周期测试**

验证创建、运行、失败、重试、恢复和结果缺失都不启动外部模型进程。

---

### Task 5: 增加统一事件模型和增量读取 API

**Files:**

- Modify: `analysis_executor.py`
- Modify: `server.py:4250-4405`
- Modify: `server.py:4770-4830`
- Modify: `app.js:1070-1135`
- Create: `tests/test_analysis_events.py`
- Create: `tests/test_analysis_events_ui.js`

**Step 1: 保留原始事件并新增内部事件文件**

不要重定义 `codex-events.jsonl`。新增：

```text
execution-events.jsonl
```

内部事件 schema：

```json
{
  "schema": "investment-os/execution-event-v1",
  "run_id": "abc123",
  "sequence": 7,
  "type": "message.delta",
  "created_at": "2026-08-21 18:00:00 CST",
  "payload": {}
}
```

首版支持：`run.started`、`message.delta`、`tool.started`、`tool.completed`、`run.completed`、`run.failed`、`run.cancelled`。

**Step 2: 增加只读增量端点**

```text
GET /api/analyses/{run_id}/events?after={sequence}
```

只返回当前用户工作区中的任务，单次最多 200 条；首版用前端轮询，不上 SSE。

**Step 3: 前端展示轻量进度**

分析详情仅展示阶段、最新工具和最近一条说明；完整原始事件仍在过程记录中，避免把研究过程全部暴露成噪音。

**Step 4: 测试未知事件与损坏行**

损坏行不得使整个分析详情接口失败。

---

### Task 6: 支持运行中取消

**Files:**

- Modify: `analysis_executor.py`
- Modify: `server.py:118-125`
- Modify: `server.py:4132-4160`
- Modify: `server.py:5134-5150`
- Modify: `app.js:1105-1128`
- Create: `tests/test_analysis_cancellation.py`

**Step 1: 建立活跃任务注册表**

键必须使用：

```text
(workspace_root, run_id)
```

不能只用 `run_id`，避免多用户碰撞。

**Step 2: 扩展取消状态机**

```text
queued → cancelled
running → cancelling → cancelled
completed/failed/blocked/cancelled → 拒绝重复取消
```

**Step 3: 执行器响应取消**

CLI 执行器向进程组发送 SIGTERM；SDK 执行器后续映射到 interrupt。取消后保留冻结输入、部分日志和事件，不生成伪造完成报告。

**Step 4: 前端开放运行中取消按钮**

确认文案必须说明任务档案和已产生日志仍会保留。

**Step 5: 回归服务重启恢复**

`cancelling` 在服务重启后归档为 cancelled/failed 的明确状态，不能重新入队重复执行。

---

### Task 7: vm04 Python 3.11 资格验证

**Files:**

- Create: `requirements-codex-sdk.txt`
- Modify: `scripts/vm04-investment-os-service.sh`
- Modify: `docs/HANDOFF.md`

**Step 1: 不修改现有 Python 3.9 环境**

在 vm04 新建独立候选环境，例如：

```text
/disk1/liwc/venvs/investment-os-py311
```

安装现有 `requirements.txt`，再安装固定版本的 `openai-codex`。版本必须在实施时根据官方稳定版确认，不在计划中猜测。

**Step 2: 候选环境跑全量测试**

```bash
/disk1/liwc/venvs/investment-os-py311/bin/python -m unittest discover -s tests -p 'test_*.py'
```

**Step 3: 使用备用端口启动影子服务**

在不改生产数据的临时工作区、回环地址和备用端口运行，只验证健康、认证配置加载与 Fake 执行器。

**Step 4: 定义回滚**

服务脚本保留原 Python 路径备份；切换失败立即恢复 Python 3.9 与 CLI 执行器。

**Gate:** Python 3.11、Firebase、cryptography、pypdf、候选专项和回环影子服务通过后，运行无密钥且不发真实模型/网络请求的 SDK 用户上下文合约测试；合约门禁成功并建立应用备份后才进入 SDK 灰度。marker 使用 `network=not-used`，仅记录合约测试未使用网络，不表示 OS 级网络隔离。预部署阶段不要求服务器全局 `COMPANY_API_KEY`，也不发真实模型请求。

---

### Task 8: 实现 CodexSdkExecutor 灰度

**Files:**

- Modify: `analysis_executor.py`
- Modify: `requirements-codex-sdk.txt`
- Modify: `server.py:4210-4405`
- Modify: `scripts/vm04-investment-os-service.sh`
- Create: `tests/test_codex_sdk_executor.py`

**Step 1: 使用惰性导入**

CLI 模式没有安装 SDK 时仍必须可以启动。

**Step 2: 映射 SDK 事件到内部事件**

业务层不得直接读取 SDK 对象或官方事件名。

**Step 3: 保存执行器身份**

`execution.json` 增加非敏感字段：

```json
{
  "executor": "codex-sdk",
  "executor_version": "实际检测值"
}
```

**Step 4: 严格定义回退条件**

- SDK 在线程/turn 创建前初始化失败：允许回退 CLI；
- SDK 已接受 turn：禁止自动回退，防止同一任务执行两次；
- 结果缺失：按现有失败契约处理，不偷偷再跑 CLI。

**Step 5: 单类型灰度**

建议先灰度 `discipline-draft`，因为输出结构明确、任务范围小且必须人工采用。

```text
INVESTMENT_OS_ANALYSIS_EXECUTOR=cli
INVESTMENT_OS_SDK_ANALYSIS_TYPES=discipline-draft
```

**Step 6: 对比验收**

比较 CLI/SDK 的：报告存在率、结构化草案通过率、平均耗时、失败分类、取消延迟和密钥泄漏扫描。

部署后先由已登录用户主动发起一轮 discipline-draft canary，确认 `server.analysis_environment()` 从该用户 vault 临时注入 `COMPANY_API_KEY`，再根据结果评估是否扩大到 intraday/research。Sol 不读取明文 Key；预部署合约测试不替代这次用户上下文 canary。2026-08-24 canary `6c285b7d0789` 已由 `codex-sdk 0.147.0` 完成，运行约 76 秒，生成有效五项草案；事件、归档和敏感模式扫描通过，未采用草案，也未扩大灰度范围。

---

### Task 9: 建立只读 ConversationService

**Files:**

- Create: `conversation_service.py`
- Create: `tests/test_conversation_service.py`
- Modify: `server.py`
- Modify: `PUBLIC_ASSETS` in `server.py`
- Create: `chat.js`
- Create: `chat.css`
- Modify: `index.html`

**Step 1: 定义问答与分析的路由规则**

```text
解释概念/读取现有事实 → ConversationService
需要联网核验、Skill、长报告 → 创建 AnalysisJob
任何写组合/交易请求 → 拒绝或要求进入现有显式操作流程
```

**Step 2: 首版只提供白名单只读工具**

- 当前持仓摘要；
- 观察池及正式条件；
- 最近分析列表；
- 用户明确选中的报告摘要/正文片段；
- 冻结行情缓存状态。

工具调用必须经过服务端函数，不能给模型任意文件路径或 shell。

**Step 3: 保存最小会话档案**

建议目录：

```text
conversations/YYYY-MM/<conversation-id>/
├── conversation.json
└── messages.jsonl
```

记录 user/workspace 归属、模型、消息、工具摘要和创建时间；不记录 API Key。

**Step 4: 实现后端接口**

```text
POST /api/conversations
GET  /api/conversations/{id}
POST /api/conversations/{id}/messages
```

首版可用普通 JSON 响应；流式输出另行评估，不与 SDK 灰度同一发布。

**Step 5: 委派复杂任务**

问答层只返回“建议创建深度研究”的结构化提议。用户确认后，前端调用现有分析预检与创建接口，继续使用冻结和归档流程。

---

### Task 10: app-server 决策门槛

**Files:**

- Modify: `docs/sdd/decisions/ADR-0003-codex-runtime-and-conversation-routing.md`
- Optional create: `docs/sdd/decisions/ADR-0004-codex-app-server-lifecycle.md`

只有出现至少两项已确认需求时才实施 app-server：

- 同一 Codex 研究 Thread 连续追问；
- 执行中追加要求；
- 前端低延迟流式工具事件；
- 人工审批后继续同一 turn；
- 多轮 Thread 恢复/分支。

实施前必须验证：

- 每用户或每任务的凭证与 Thread 隔离方案；
- 服务重启后的 Thread 恢复；
- app-server 版本/schema 兼容；
- 只使用 stdio/Unix socket 或回环地址；
- 不依赖实验性公网 WebSocket。

---

### Task 11: 发布、灰度与回滚

**Files:**

- Modify: `scripts/vm04-investment-os-service.sh`
- Modify: `docs/HANDOFF.md`
- Modify: `CHANGELOG.md`

**Step 1: 发布顺序**

1. CLI 执行器抽象但仍默认 CLI；
2. Fake/事件/运行中取消；
3. Python 3.11 运行时；
4. SDK 单类型灰度；
5. 只读问答 MVP；
6. 按指标决定是否继续 app-server。

**Step 2: 每阶段健康验证**

- `/api/health` 返回 executor、版本、队列深度与并发；
- CLI 模式至少完成一项分析；
- 取消任务不会留下运行进程；
- 不同用户不能读取对方事件、会话或报告；
- 日志扫描不出现用户 API Key。

**Step 3: 回滚方式**

```text
SDK 异常 → 关闭 SDK 分析类型开关 → CLI
Python 3.11 异常 → 恢复服务脚本 Python 3.9 路径
问答异常 → 隐藏聊天入口，不影响 AnalysisJob
事件 UI 异常 → 停止轮询，原始任务详情仍可使用
```

部署、Git commit、push 和版本发布均需用户单独确认。

---

## 建议里程碑

| 里程碑 | 内容 | 预计工程量 | 生产风险 |
|---|---|---:|---|
| M1 | ADR、执行器契约、CLI 等价迁移、Fake | 3–5 人日 | 低 |
| M2 | 统一事件、运行中取消、前端进度 | 3–5 人日 | 中低 |
| M3 | Python 3.11 资格验证、SDK 单类型灰度 | 4–7 人日 | 中 |
| M4 | 只读问答后端与最小 UI | 5–8 人日 | 中 |
| M5 | app-server（满足门槛后） | 另行评估 | 中高 |

推荐先完成 M1 并验收，再决定是否连续实施 M2；M3 与 M4 不应并行上线。

## M3 实际执行记录（2026-08-24）

本次只执行 M3，不启动 M4 ConversationService/app-server，不扩大 SDK 类型范围，也不提交、推送或打标签。

已实现：

- `ExecutionSpec` 安全承载 Prompt、model、analysis type、network access；Prompt 和 environment 不进入 `repr`、`archive_metadata` 或 `execution.json`。
- `CodexSdkExecutor` 惰性导入真实 `openai_codex==0.147.0` API；初始化/Thread/TurnHandle 接受前仅一次 CLI fallback，接受后禁止重复执行。
- SDK 通知映射到内部运行/消息/工具事件，原始通知写入 `codex-events.jsonl` 并递归脱敏；取消和超时调用 `TurnHandle.interrupt()`。
- `execution.json` 保存实际 executor、executor_version、model、analysis_type、network_access；服务端错误路径统一脱敏。
- SDK allowlist 在配置和代码两层收敛为 `discipline-draft`；其他分析保持 CLI。
- `requirements-codex-sdk.txt` 固定 `openai-codex==0.147.0`；vm04 服务脚本增加独立 Python 路径、候选/影子/不发真实模型/网络请求且无密钥的 SDK 用户上下文合约/备份门禁、健康检查和 Python 3.9 + 纯 CLI 回滚；SDK marker 绑定候选 Python/SDK 版本与 M3 代码指纹，记录 `network=not-used`，不能手工 `passed` 复用。

部署门槛：候选专项、全量回归（允许记录既知的 `test_http_security.py` 部署策略冲突）、回环临时工作区影子服务、不发真实模型/网络请求且无密钥的 SDK 用户上下文合约、备份均通过后才执行 vm04 切换。2026-08-24 四道门禁均通过，vm04 已切换 Python 3.11.16；默认执行器保持 CLI，仅 discipline-draft 进入 SDK allowlist。已登录用户 canary 正常走该用户 vault 的临时 Key 注入链路，并以 `codex-sdk 0.147.0` 完成。此前脱离用户上下文的真实 SDK 尝试不构成有效验收结果；全程未读取或复制明文 Key。用户最终验收仍是独立状态。

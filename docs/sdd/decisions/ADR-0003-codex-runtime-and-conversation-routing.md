# ADR-0003: 分离对话编排与 Codex 投研执行

## Status

M3 implementation reviewed locally; pre-deployment SDK contract gate is keyless and local-only. Production switch, post-deployment user canary, user acceptance and any wider rollout remain pending.

## Context

Investment OS 当前通过 `codex exec --json` 执行晨报、盘中分析、收盘复盘、深度研究和纪律草案。系统已具备冻结输入、进程内队列、并发限制、超时、进程组终止、用户凭证隔离、任务归档和结果校验，但 CLI 进程管理、任务状态与结果处理仍集中在 `server.py` 的 `execute_analysis()` 中。

产品后续还需要大模型问答。普通问答与长时间投研任务的延迟、工具权限、状态保存和输出契约不同：普通问答需要快速、只读和连续交流；投研任务需要沙箱、Skill、联网核验、文件输出和不可变档案。若把两者都直接绑定到同一个 Codex app-server 或同一个共享 Agent 进程，会增加多用户凭证、工作区和 Thread 隔离风险。

官方 Codex 集成层的定位是：`codex exec` 用于有界后台任务，Codex SDK 用于程序化启动、恢复和流式运行，app-server 用于产品内持续会话、事件、中断和审批。当前 vm04 Web 服务运行 Python 3.9，而官方 Python Codex SDK 要求 Python 3.10 以上，因此不能在未经运行时验证的情况下直接切换生产执行器。

## Decision

1. 保留模块化单体、现有用户认证、用户工作区、分析队列及任务档案契约。
2. 在业务任务层与 Codex 运行方式之间引入 `AnalysisExecutor`，首个生产实现仍是 `LocalCodexCliExecutor`。
3. 增加 `FakeAnalysisExecutor`，用确定性事件和结果覆盖成功、失败、超时、取消及输出缺失测试。
4. 保留原始 `codex-events.jsonl`，另增项目内部统一事件流；不直接让业务代码依赖 Codex 原始事件名。
5. Codex SDK 通过显式功能开关按分析类型灰度；默认与回退执行器始终是 CLI。SDK 已接受任务后不得自动回退并重复执行。
6. 大模型问答使用独立 `ConversationService`。普通问答使用 Responses API 或 Agents SDK；需要长时间研究时，由对话层创建现有 `AnalysisJob`，不绕过冻结、审批与归档流程。
7. app-server 暂不作为共享常驻多用户服务。只有持续 Codex Thread、执行中 steering、细粒度审批或低延迟事件成为已确认需求时，才单独立项；优先使用本地 stdio/Unix socket，不使用实验性公网 WebSocket。
8. 所有运行仍绑定当前用户工作区与 `run_id`。用户 API Key 只存在于当前执行内存/子进程环境，不进入 Prompt、任务档案、事件或日志。

## Consequences

### Positive

- 现有任务行为可在抽象过程中保持不变，并可随时切回 CLI。
- 执行器、业务状态、报告校验和前端呈现可以独立演进。
- Fake 执行器使超时、取消、事件异常与结果缺失可确定性测试。
- 普通问答不会承担 Codex 重型沙箱和文件任务的延迟与成本。
- 后续可增加 SDK、独立 Worker 或远程执行器，而不改写认证和任务档案。

### Negative

- 短期同时维护 CLI 和 SDK 两个执行后端。
- vm04 需要先验证 Python 3.11 运行环境，增加一次受控运行时迁移。
- 统一事件与运行中取消需要维护活跃任务注册表。
- 对话记录与分析档案成为两个相关但不同的数据域。

### Neutral

- Prompt、Skill、`context.json`、`record.json`、`result.md` 和来源契约保持不变。
- 第一阶段不会新增聊天 UI，也不会自动修改持仓、观察池或交易流水。

## Alternatives Considered

### 继续只用 `codex exec`，问答另行直连模型

- 优点：改造最少。
- 未作为长期方案：`execute_analysis()` 的进程、事件和状态耦合继续扩大，运行中取消和后端替换难以测试。

### 立即把全部任务迁移到共享 app-server

- 优点：一次获得 Thread、事件、取消和审批能力。
- 拒绝：迁移面过大，当前 Python 运行时不满足 SDK 要求，共享进程还会弱化用户凭证和工作区的现有隔离边界。

### 所有问答与投研统一使用 Agents SDK

- 优点：统一 Agent 编排表面。
- 未采纳：现有投研依赖 Codex CLI、Skills、沙箱和文件输出；普通问答与不可变分析档案也不应共用同一生命周期。

## References

- [Codex as a platform: build on the open agent harness](https://learn.chatgpt.com/blog/codex-as-a-platform)
- [Codex SDK](https://learn.chatgpt.com/docs/codex-sdk)
- [Codex App Server](https://learn.chatgpt.com/docs/app-server)
- [ADR-0001](ADR-0001-portable-core-and-isolated-execution.md)

## M3 implementation record (2026-08-24)

- Candidate runtime: `/disk1/liwc/venvs/investment-os-py311`, Python 3.11, `openai-codex==0.147.0`; production fallback remains the existing Python 3.9 + CLI runtime.
- Routing: `INVESTMENT_OS_ANALYSIS_EXECUTOR=cli`; only the code-enforced `discipline-draft` allowlist may construct `CodexSdkExecutor`. `intraday`, `research`, `close-review` and `morning` remain on CLI.
- SDK boundary: lazy import; `CodexConfig`, `ApprovalMode.deny_all`, `Sandbox.workspace_write`, ephemeral Thread and `TurnHandle.stream/interrupt`. Failure before TurnHandle acceptance may fall back once; all failures after acceptance stay SDK failures.
- Archive boundary: raw SDK notifications remain in `codex-events.jsonl` after recursive secret redaction; business code consumes only internal execution events. `execution.json` records actual executor/version and excludes Prompt/environment values.
- Release gate: the vm04 service script requires candidate, loopback shadow, keyless `per-user-sdk-contract` and application backup markers before `switch-to-py311`; the SDK marker records the contract test set, candidate Python/SDK versions, `network=not-used`, `key=not-required` and the M3 code fingerprint. `network=not-used` means the reviewed contract tests do not make real model/network requests; it is not an OS-level network isolation claim. Failed startup/health checks automatically restore Python 3.9 + pure CLI. On 2026-08-24 all four gates passed and vm04 switched to Python 3.11.16 with CLI as the default executor and only discipline-draft on the SDK allowlist. A logged-in user's discipline-draft canary (`6c285b7d0789`) used the normal vault injection path and completed with `codex-sdk 0.147.0`, producing a valid five-item draft without automatic adoption; archived events and logs passed the sensitive-pattern scan. No server-global Key was used or read. Commit, push, tag and M4 work remain out of scope until user acceptance.

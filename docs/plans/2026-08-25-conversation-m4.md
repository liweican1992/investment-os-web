# Investment Q&A Lifecycle and Archive Implementation Plan

> **For Codex:** 按任务逐项执行；不得自动提交、推送或部署。

**Goal:** 为每个用户隔离的只读投资问答补齐提交反馈、失败恢复、取消终态、会话归档与恢复，同时保持原始终态和冻结上下文可追溯。

**Architecture:** 服务端继续使用当前用户工作区下的 JSON 会话记录与后台短生命周期 SDK Turn。`status` 只保存业务状态（`idle`、`running`、`cancelling`、`completed`、`failed`、`cancelled`）；`archived`/`archived_at` 是独立元数据，不覆盖终态。旧记录在读取时补默认字段，重试复用已有 `context.json`，不重新采集工作区事实。前端的 `submitting` 和 `connection_lost` 只存在内存中，轮询错误不会修改服务端状态。分析任务仍由现有 CLI/SDK 执行器处理。

**Tech Stack:** Python 标准库、`openai-codex`（延迟导入）、原生 JavaScript、JSON 文件、现有 Firebase 用户工作区与 CredentialVault。

---

### Task 1: 会话服务契约

**Files:**
- Create: `conversation_service.py`
- Create: `tests/test_conversation_service.py`

覆盖会话 ID 校验、消息长度限制、用户工作区路径隔离、密钥/环境变量不归档、状态和取消语义。

### Task 2: 后端 API 与 SDK 运行器

**Files:**
- Modify: `server.py`
- Modify: `tests/test_http_security.py`

新增会话列表、创建、详情、发送消息和取消 API。消息在后台线程执行；SDK 采用只读 sandbox、拒绝审批、当前用户环境，SDK 接受 Turn 后不回退执行，所有事件和错误先脱敏再归档。

### Task 3: 问答页面

**Files:**
- Modify: `index.html`
- Modify: `app.js`
- Modify: `styles.css`
- Create: `tests/test_conversation_ui.js`

增加“投资问答”导航、会话列表、消息流、发送/取消按钮和状态轮询。前端不保存 Key，不把工作区绝对路径展示给模型或浏览器。

### Task 4: 验证

运行会话单测、HTTP 安全回归、既有分析执行器测试和 JavaScript UI 测试；使用 Fake runner 验证成功、失败、取消、并发和消息归档。

### M4 状态与 API 契约补充

会话记录新增或兼容读取以下字段：

- `archived`、`archived_at`：归档元数据；归档不改写 `status`、消息或 context。
- `attempt_count`：当前问题的执行尝试次数，首次提交为 1，失败/取消重试递增；编辑后形成新用户消息并从 1 开始。
- `failed_at`、`cancelled_at`、`completed_at`：终态时间；失败继续保留脱敏 `error`。
- `active_message_id`：失败/取消重试时定位原始用户问题，重试不追加相同 user message。

旧 `conversation-v1` 记录读取时只在内存补默认值；下一次合法写操作才按新字段保存，不需要迁移脚本。

客户端瞬态为 `submitting`、`polling` 和 `connection_lost`。`connection_lost` 保留服务端业务状态并继续轮询，恢复后清除提示，不把网络错误伪造成 `failed`。

API：

- `GET /api/conversations?archived=false|true`：默认只返回未归档项。
- `POST /api/conversations/{id}/retry`：仅 `failed`/`cancelled` 可用；复用原 user message 和已有 context，递增 `attempt_count`。
- `POST /api/conversations/{id}/archive`：只允许 `idle` 或终态；`running`/`cancelling` 明确拒绝。
- `POST /api/conversations/{id}/restore`：清除归档元数据，恢复原始 `status`。

归档会话的发送、取消、重试均拒绝；问答仍只读，不修改持仓、观察池、交易流水、纪律或分析档案。所有接口继续绑定当前用户工作区，响应不返回 Key、环境变量、内部 Prompt 或绝对路径。

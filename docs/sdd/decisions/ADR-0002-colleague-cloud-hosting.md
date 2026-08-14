# ADR-0002: 面向同事的多租户云端部署方案

## Status

Proposed（2026-08-14）；已记录当前确认项，待完成数据存储、密钥托管和部署验收设计后转为 Accepted。

## Context

Investment OS 当前是仅监听回环地址的本地单用户应用。下一阶段希望部署到一台 Ubuntu 服务器，供少量同事通过浏览器使用，同时保留本地安装版本和现有研究档案语义。

同事使用公司内部固定域名的大模型 API。每位用户持有自己的 API Key；服务器不提供公共 Key 兜底。服务器只需安装一份 Codex CLI，但必须保证不同用户的数据、密钥、任务目录和执行记录互相隔离。

## Confirmed Product Decisions

1. 第一阶段只面向少量同事，不以公众 SaaS 的规模设计。
2. 使用 Google 登录，不设置首次登录人工审批。
3. 未配置并验证公司模型 API Key 的用户可以管理自己的数据，但不能生成模型分析。
4. 公司模型 API 域名和 Codex 自定义 Provider 由服务器固定配置；用户不能填写或修改 API 域名。
5. 每位用户配置自己的 API Key，服务器不使用开发者个人 ChatGPT/Codex 登录态，也不提供公共 Key 兜底。
6. 一台服务器安装一份 Codex CLI；每个分析任务启动独立的 `codex exec` 进程，并仅向该进程注入当前用户的凭证。
7. 初期全站最多并发 4 个分析任务、单用户最多并发 1 个，其余任务进入队列；并发数必须是运维配置，不能写死在业务逻辑中。

## Proposed Architecture

```text
Browser
  -> HTTPS reverse proxy
  -> Investment OS Web/API (modular monolith)
       -> Google identity verification
       -> tenant-aware authorization
       -> PostgreSQL / object storage
       -> analysis job queue
  -> isolated Codex worker
       -> per-job temporary workspace
       -> fixed company model endpoint
       -> per-user API key injected for one process only
```

第一版使用一台 Ubuntu 主机和 Docker Compose。应用保持“模块化单体 + 独立 Worker”，不引入 Kubernetes、服务网格或多套微服务。

## Identity and Tenant Isolation

- 后端必须验证 Google/Firebase ID Token，并从验证结果生成内部 `user_id` / `tenant_id`；不能信任浏览器提交的用户 ID。
- 任何持仓、交易、观察池、纪律、报告、任务和对象存储路径都必须绑定 `tenant_id`。
- 跨租户访问默认拒绝，不能只依赖前端过滤或文件夹名称。
- 即使不做登录审批，也需要登录/API 限流、单用户任务配额、异常账号禁用和审计日志。

## Model Credential Boundary

- 用户页面只允许录入 API Key，不允许修改模型 API 域名。
- API Key 必须加密保存，读取时只向 Worker 提供；不写入提示词、报告、普通日志或 Git 仓库。
- Worker 使用最小环境启动子进程，并为用户或任务设置隔离的 `CODEX_HOME` 与临时工作目录。
- 每次执行完成后清理明文凭证和临时目录，只归档允许的任务输入、输出与审计信息。

## Repository Strategy

当前阶段继续使用同一个 Git 仓库，不创建一套复制的云端仓库，也不维护永久 `cloud` 分支。

推荐方式：

1. `main` 同时保存可移植核心、本地适配器和经过验收的云端适配器。
2. 云端工作使用短生命周期功能分支，例如 `feat/cloud-01-foundation`；每个可验收功能单独合并。
3. 通过目录和接口隔离运行形态，而不是复制代码：共享领域模型、任务契约、Skills 和测试；分别提供本地文件存储/本机执行器与云端租户存储/隔离执行器。
4. 部署文件放入独立目录（建议 `deploy/` 或 `infra/`），不得改变本地默认启动和回环安全边界。

只有未来需要将本地版开源、云端商业代码保持私有，或两个版本拥有不同发布权限时，才考虑拆为“公共核心仓库 + 私有云端仓库”。届时应通过版本化包共享核心，不能复制粘贴源码。

## Alternatives Considered

### 新建一套云端仓库

暂不采用。会立即复制业务逻辑、Skills 和数据契约，后续修复需要在两套仓库重复同步。

### 维护永久 `cloud` 分支

不采用。长期分支会持续与 `main` 冲突，版本、数据库迁移和功能修复难以追踪。

### 同仓库、短生命周期功能分支

推荐。能够共享核心能力，同时让云端基础设施和本地运行入口保持清晰边界。

## Open Decisions

1. 云端事实来源采用自管 PostgreSQL，还是 Supabase 托管 PostgreSQL 与对象存储。
2. Google 登录采用 Firebase Auth，还是由同一托管平台统一提供 Auth。
3. API Key 的加密托管方式、轮换与删除流程。
4. 本地工作区与云端账户之间的导入、导出和冲突处理规则。
5. Worker 的容器隔离、网络白名单、资源上限、任务超时和失败重试策略。
6. 备份、恢复、日志保留和管理员运维入口。

## Implementation Gate

在真实云端 Worker 上线前，必须先通过：

- 两个测试租户的跨租户访问测试；
- API Key 不进入日志、报告和任务档案的检查；
- 固定模型域名与受控网络出口测试；
- 队列并发、单用户配额、超时和取消测试；
- 本地版启动方式与回环安全边界的回归测试。

## References

- [ADR-0001: 保持可移植的本地核心，并以隔离执行器演进至云端](ADR-0001-portable-core-and-isolated-execution.md)
- [产品需求](../PRD.md)
- [架构规格](../architecture.md)
- [需求队列](../backlog.md)

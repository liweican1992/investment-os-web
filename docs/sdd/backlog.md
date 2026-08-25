# SDD Backlog

**状态说明：** `confirmed` 已入规格；`planned` 已有实施计划；`in-progress` 正在开发；`partial` 已有部分实现但未走完验收；`verified` 已验收；`deferred` 暂缓。

**基线：** 本表状态对齐 `VERSION` = 0.8.1、`CHANGELOG.md` 与 v0.8.1 tag（校准记录见 SDD-SYNC-01）。

| ID | 需求 | 优先级 | 目标版本 | 状态 | 依赖 |
| --- | --- | --- | --- | --- | --- |
| DIST-01 | 可分发 Git 本地安装：setup／doctor／serve、OpenBB 自动复用／受管安装与独立工作区 | P0 | v0.7.1 | verified | 可携带工作区契约 |
| SEC-01 | 本地服务安全边界：公共静态资源 allowlist、同源写请求、JSON 限制、重放语义与回环绑定 | P0 | v0.7.5 | verified | DIST-01、AnalysisJob 档案契约 |
| DIST-02 | 内置投研 Skill 包、可审计安装器与网页晨报契约 | P0 | v0.6.12 | verified | DIST-01、MB-01 |
| OPS-01 | 本机 Codex 双 worker 分析执行与可配置并发上限 | P1 | v0.6.14 | verified | AnalysisJob 档案隔离 |
| OPS-02 | 深度研究独立超时与超时前执行日志保留 | P1 | v0.8.0 | verified | OPS-01、分析归档 |
| AX-01 | 可替换 AnalysisExecutor、CLI 等价适配器与 Fake 执行器 | P0 | v0.9 | verified | OPS-01、OPS-02、ADR-0003 |
| AX-02 | 统一执行事件、增量读取与运行中取消 | P1 | v0.9 | partial | AX-01 |
| AX-03 | Codex SDK 灰度、CLI 回退与 Python 3.11 运行时验证 | P1 | v0.9 | partial | AX-01、AX-02 |
| QA-01 | 只读大模型问答、白名单工具与分析任务委派 | P1 | v0.9 | partial | AX-01、RM-01、RM-02、ADR-0003 |
| DL-01 | 全功能数据联动、稳定 ID 与可追溯引用链 | P0 | v0.7 | confirmed | 工作区对象契约 |
| MD-01 | 可追溯行情源适配器：OpenBB 优先、Yahoo 降级 | P1 | v0.6.9 | verified | OpenBB 本机 API、行情快照契约 |
| MC-01 | 首页宏观温度板与可冻结宏观快照（本地缓存、显式刷新、缺失／过期状态） | P1 | v0.8.0 | verified | 行情快照契约、DL-01 |
| CR-01 | A 股行动型收盘复盘与冻结交易纪律校验 | P0 | v0.6.8 | verified | 冻结快照、交易流水 |
| CR-02 | 美股行动型收盘复盘：冻结日线、独立 Skill 与可选联网补充 | P0 | v0.7.4 | verified | CR-01、DIST-02、MD-01 |
| MB-01 | 行动型开盘晨报：三项优先级与旁路审计留痕 | P0 | v0.6.11 | verified | 晨报联网来源契约 |
| IA-01 | 组合级盘中异动分析：刷新冻结、来源留痕与行动清单 | P1 | v0.6.15 | verified | 行情快照、分析归档、DIST-02 |
| IA-02 | 收盘时段的盘中分析保护：两市场切换/确认 | P1 | v0.6.16 | verified | IA-01、CR-01、CR-02 |
| IA-03 | 盘中行动报告：全持仓行动卡、纪律快照与日内派生事实 | P0 | v0.6.17 | verified | IA-01、DL-01、行情快照 |
| DP-01 | 模型纪律草案、人工采用与持仓规则版本留痕 | P0 | v0.6.18 | verified | IA-03、RM-01、分析归档 |
| DP-02 | 交易纪律生成器：偏好冻结、五项价格行动卡、价格事实数据包与人工采用 | P0 | v0.6.22 | verified | DP-01、IA-03、MD-01 |
| RM-01 | 统一持仓与观察池的标的档案与索引 | P0 | v0.7 | partial | canonical symbol 规范 |
| IP-01 | 股票标的档案、结构化研究缓存与五维雷达（RM-01 首个切片） | P0 | v0.6.10 | verified | RM-01、分析归档 |
| AH-01 | 标的分析历史：按任务冻结输入的关联时间线与筛选 | P0 | v0.6.13 | verified | RM-01、分析归档 |
| RM-02 | 分析报告的结构化洞见与可追溯来源 | P0 | v0.7 | partial | RM-01、任务归档 |
| RM-04 | 可见、可选择的 Skill 上下文装配器 | P0 | v0.7 | partial | RM-01、RM-02 |
| RM-03 | 决策卡、失效/验证/替代状态 | P1 | v0.8 | confirmed | RM-02、RM-04 |
| RM-05 | 今日工作台重构 | P1 | v0.8 | confirmed | RM-03（可先做只读版） |
| RM-06 | 跨档案搜索与最小化研究包导出 | P1 | v0.8 | confirmed | RM-01、RM-02 |
| CLOUD-01 | 云端执行身份、隔离和运行模型的设计验证 | P1 | v0.9 | confirmed | ADR-0001、DIST-01、ADR-0002 |
| CLOUD-02 | 多租户 Web/API、队列与隔离执行器 | P1 | v1.0+ | deferred | CLOUD-01、稳定任务契约 |
| BT-01 | 条件提醒与规则回测 | P2 | v0.9+ | deferred | RM-03、长期价格快照 |

## 未闭合项说明

`partial` 表示实现已存在但尚未满足下方「完成定义」，必须在标 `verified` 前补齐缺口。

| ID | 已实现部分 | 未闭合缺口 |
| --- | --- | --- |
| RM-01 | 标的档案页、分析历史关联、canonical symbol 解析已交付（v0.6.10／v0.6.13／v0.8.0 修复关联范围） | `research-memory/` 仅在 `server.py` 声明目录常量，实施计划要求的 `rebuild_instrument_index()` 与可重建索引尚未实现 |
| RM-02 | 服务端已读取并校验 `insights.json` 的 `parse_status`（`server.py`） | 洞见 schema 未写入架构规格；解析失败降级路径与网页呈现未走验收；无专项测试 |
| RM-04 | 任务归档已写入 `context_manifest`（`server.py`） | 用户可见、可选择的上下文装配 UI 未交付；PRD 验收条件未逐条走查 |
| AX-02 | `execution-events.jsonl`、增量事件 API、轻量进度 UI、排队/运行中取消与重启恢复已部署 vm04；专项测试、隔离 HTTP 取消流程和生产页面走查通过 | 待 Git 提交、版本与发布记录闭合后标记 `verified` |
| AX-03 | SDK 执行器、真实 0.147.0 API 适配、严格回退、事件/取消/脱敏、`execution.json` 身份和 vm04 四道切换门禁已实现；候选、无密钥 `per-user-sdk-contract`、回环影子服务和应用备份门禁均通过，vm04 已切换 Python 3.11.16；登录用户 discipline-draft canary 由 `codex-sdk 0.147.0` 完成并生成有效五项草案，未自动采用 | 默认执行器仍为 CLI，SDK 仅灰度 discipline-draft；待用户最终验收及 Git 提交、版本与发布记录闭合后标记 `verified` |

## 完成定义

一条需求只能在以下条件全部满足后标为 `verified`：

1. PRD 验收条件有对应实现与测试/走查记录。
2. 数据边界、失败处理和删除/恢复行为已在架构规格或 ADR 中明确。
3. `README.md`、`CHANGELOG.md` 和版本号按发布范围更新。
4. Git 提交信息包含需求 ID；发布提交附有对应 tag。

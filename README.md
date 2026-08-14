# Investment OS Web

本机优先的 A 股 / 美股投资工作台：用持仓、观察池和交易流水组织可回溯的投研任务，个人数据与代码仓库分离。

## 核心能力

- 管理 A 股和美股的真实持仓、观察池与当前研究条件。
- 记录买卖流水，并保留本机审计信息。
- 运行晨报、盘中分析、收盘复盘和单股深度研究。
- 为真实持仓生成待人工确认的交易纪律草案，不自动执行交易。
- 首页宏观温度板展示利率、风险偏好和跨市场指标。
- 每次分析冻结输入快照，归档结果、来源、日志，并在分析历史中回看。
- 文件优先保存本地数据；OpenBB 可选，行情来源和降级状态会如实记录。

## 快速开始

环境前提：Git、Python 3.9+、Codex CLI。需要运行研究任务时，请先在本机完成：

```bash
codex login
```

从仓库启动：

```bash
git clone https://github.com/liweican1992/investment-os-web.git
cd investment-os-web
./scripts/investment-os setup
./scripts/investment-os serve
```

浏览器访问 <http://127.0.0.1:8766>。`setup` 会初始化默认工作区 `~/Documents/InvestmentOS`，并安装仓库声明的内置 Skills。

如果要使用其他工作区，安装和启动时都传入同一个路径：

```bash
./scripts/investment-os setup --workspace /path/to/InvestmentOS
./scripts/investment-os serve --workspace /path/to/InvestmentOS
```

可用 `doctor` 检查本机依赖和端口状态：

```bash
./scripts/investment-os doctor
```

## 可选安装 OpenBB

OpenBB 是可选的行情增强，不是启动网页的必要条件：

```bash
./scripts/investment-os setup --with-openbb
```

`--with-openbb` 会优先复用本机已验证的 OpenBB 运行时；OpenBB 未启用或不可用时，支持的美股行情会降级到 Yahoo Finance。网页仍通过本机 Codex CLI 执行研究任务。

## 更新已有安装

仓库目前没有独立的 `update` 子命令。对于由 Git 管理的 checkout，先停止正在运行的服务，再执行：

```bash
cd /path/to/investment-os-web
git pull --ff-only
./scripts/investment-os setup
./scripts/investment-os serve
```

`git pull --ff-only` 不会覆盖本地改动；如果工作树有未处理的修改，请先按自己的版本管理流程处理。

## 单独安装 Sol × Luna 协作 Skill

仓库中的 `skills/sol-luna-sdd-workflow` 可以不安装完整网站而单独使用。把下面这句话发送给本机 Codex：

> 请使用 `$skill-installer` 从 `https://github.com/liweican1992/investment-os-web/tree/main/skills/sol-luna-sdd-workflow` 安装 `sol-luna-sdd-workflow`。安装完成后告诉我，并在下一次使用时先要求我提供 Luna Task ID/对话 ID。

该 Skill 不包含持仓、分析报告、API Key 或 Codex 登录态。安装后在下一轮对话中生效。

## 数据与隐私

- 源码 checkout 与个人工作区分开保存；默认工作区是 `~/Documents/InvestmentOS`。
- 持仓、观察池、交易流水、分析报告、行情缓存、密钥和 Codex 登录态不进入 Git，也不会随仓库复制。
- 服务只监听 `127.0.0.1`、`localhost` 或 `::1`，不提供认证、租户隔离或云端部署能力。不要用公网绑定、反向代理或端口转发公开它。
- 分析是只读研究流程，不直接执行买卖；生成内容不构成投资建议。

## 项目文档

- [安装指南](docs/INSTALL.md)
- [SDD 文档](docs/sdd/README.md)
- [工作流说明页](docs/investment-os-workflow-overview.html)
- [更新日志](CHANGELOG.md)

## 免责声明

Investment OS Web 仅提供研究与记录工具，不构成任何投资、买卖或收益保证建议。

# 本地安装指南

Investment OS 是本机优先应用：程序、内置 Skills 和可选 OpenBB 运行时安装在当前设备；持仓、交易流水、分析档案、密钥和 Codex 登录态都不会随仓库复制。

## 推荐：从 Git 仓库安装

先确保已经安装 Git、Python 3.9+ 和 Codex CLI。研究任务还需要在本机完成 `codex login`。

```bash
git clone --branch v0.7.7 https://github.com/liweican1992/investment-os-web.git
cd investment-os-web
./scripts/investment-os setup --with-openbb
```

以上命令会创建 `~/Documents/InvestmentOS` 作为独立工作区并安装仓库声明的内置 Skills。若加上 `--with-openbb`，安装器会先检测并实际导入校验本机已有的 OpenBB SDK/API（依次检查显式路径、环境变量、已有工作区配置、项目受管环境、当前虚拟环境、正在运行的 OpenBB API、`openbb` 命令和常见 Python）。校验通过就只写入这台电脑的工作区配置，**不会修改、升级或重装**已有环境；没有可用环境时，才在仓库的 `.runtime/openbb/` 新建受管环境。

OpenBB 需要 Python 3.10+；若系统只有 Python 3.9，请先安装 Python 3.10/3.11，再指定它：

```bash
./scripts/investment-os setup --with-openbb --openbb-python "$(command -v python3.11)"
```

若希望忽略已发现的外部 OpenBB，只使用当前仓库自己的受管环境：

```bash
./scripts/investment-os setup --with-openbb --force-managed-openbb
```

安装完成后启动：

```bash
./scripts/investment-os serve
```

浏览器访问 <http://127.0.0.1:8766>。本地服务只支持 `127.0.0.1`、`localhost` 和 `::1`；启动参数中的其他地址会在创建工作区、启动 worker 或恢复任务之前被拒绝。不要使用 `--host 0.0.0.0`、局域网地址、反向代理或端口转发公开服务。若不需要 OpenBB，删除 `--with-openbb` 即可；美股行情会降级至 Yahoo。

## 本地与云端边界

v0.7.7 是本机优先服务，不提供认证、租户隔离或云端就绪保证。未来公网/托管版本必须在 CLOUD-01/CLOUD-02 范围内另行加入认证授权、租户限定工作区、隔离执行器和 secrets 模型；不要通过公开绑定当前进程来替代这些边界。

## 一条 Bootstrap 命令

公开仓库使用者或已配置 Git 凭据的环境可下载固定版本的 bootstrap 脚本：

```bash
curl -fsSL https://raw.githubusercontent.com/liweican1992/investment-os-web/v0.7.7/scripts/bootstrap.sh | sh -s -- --with-openbb
```

它会把 `v0.7.7` 克隆到 `~/Applications/InvestmentOS` 后执行相同设置。已存在的安装目录会被拒绝，绝不覆盖。私有仓库若无法访问 GitHub Raw，请使用上面的 Git clone 方式。

## 诊断与更新

```bash
./scripts/investment-os doctor
./scripts/investment-os setup --dry-run
```

`doctor` 只显示 Python、Codex CLI、端口与 OpenBB 就绪状态，以及是否发现可复用的 OpenBB 运行时；不读取持仓或上传数据。首次安装成功并不代表 Codex 已登录；请在本机终端执行 `codex login`。

若内置 Skills 与本机已有同名 Skill 冲突，安装会安全停止。确认需要以此仓库版本替换时，才添加 `--replace-skills`。

## 交给 Codex 安装

也可将下面的文字发送给本机 Codex：

> 请从 `https://github.com/liweican1992/investment-os-web.git` 的 `v0.7.7` 安装 Investment OS。先阅读 `docs/INSTALL.md`，然后执行 `./scripts/investment-os setup --with-openbb`。先校验并复用已有 OpenBB；只有没有可用运行时才创建项目受管环境。不要复制任何持仓、分析档案、API key 或 Codex 登录态；安装后运行 doctor 并报告缺少的本机依赖。

Codex 会使用当前设备上的 Git 权限、Python 环境与登录授权；不会也不能使用其他设备或开发者的授权。

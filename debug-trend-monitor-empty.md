# Debug Session: trend monitor empty

- Session ID: `trend-monitor-empty`
- Status: `[OPEN]`
- Symptom: 线上趋势纪律板显示“趋势缓存尚未建立”，但页面提示刷新后应展示趋势状态。
- Expected: 刷新后展示趋势记录卡片。

## Hypotheses

1. `/api/trend-monitor` 返回空 `records`。
2. 接口返回有数据，但前端未正确渲染或请求被鉴权失败覆盖。
3. 刷新接口只更新服务端缓存，没有更新前端状态。
4. 线上前后端资源版本不一致。

## Evidence

- 线上已加载与本地完全一致的 `app.js` 和 `trend-monitor.css`，排除静态资源版本不一致。
- 线上 `GET /api/trend-monitor` 与 `POST /api/trend-monitor/refresh` 均返回 HTTP 200。
- 用户缓存文件已写入，`cacheStatus=refreshed`，但 `records=0`、`failures=6`。
- SPY、QQQ、IWM、GLD、AAPL、DAO 全部失败，错误均为 `HTTP Error 403: Forbidden`。
- 在 vm04 直接请求 Yahoo Chart API，携带浏览器请求头仍返回 HTTP 403；不携带时返回 HTTP 429。
- 腾讯财经接口 `https://web.ifzq.gtimg.cn/appstock/app/fqkline/get` 可返回 130 根美股日线；vm04 实测 SPY、QQQ、IWM、GLD 均可用。

## Analysis

- 假设 1 确认：接口返回空 `records`。
- 假设 2 驳回：前端正确接收到空记录并按现有逻辑展示空状态。
- 假设 3 驳回：刷新接口确实更新了缓存和前端状态，只是数据源全部失败。
- 假设 4 驳回：线上静态资源哈希与本地一致。
- 根因：vm04 出口访问 Yahoo Finance Chart API 被 Yahoo 拒绝，刷新接口仍以 HTTP 200 保存全失败的空快照，前端因此提示“已刷新”但无数据。

## Resolution

- `server.py` 保留 Yahoo Finance 为主数据源，并在请求失败时自动降级到腾讯财经美股日线。
- 腾讯代码使用实际交易所后缀（如 `SPY.AM`、`QQQ.OQ`），转换为现有趋势模型所需的 OHLC rows。
- 全部标的失败时不再写入“refreshed”空缓存，而是抛出明确错误，避免前端误报刷新成功。
- vm04 刷新验证：`cacheStatus=refreshed`、`records=4`、`failures=0`、`provider=Tencent Finance`。
- SPY、QQQ、IWM、GLD 每个标的均生成 71 个图表点；vm04 网络地址和正式域名均返回 HTTP 200。

Pending user UI confirmation before closing this debug session.

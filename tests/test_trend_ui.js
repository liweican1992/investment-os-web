"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const css = fs.readFileSync(path.join(root, "trend-monitor.css"), "utf8");

assert.match(html, /trend-monitor\.css/, "首页必须加载趋势样式");
assert.match(html, /id="macro-board"[\s\S]*id="trend-monitor"/, "趋势板必须位于宏观温度板之后");
assert.match(html, /id="trend-monitor"[\s\S]*NEXT ACTION/, "趋势板必须位于 NEXT ACTION 之前");
assert.match(app, /function renderTrendMonitor\(/, "前端必须有趋势板渲染函数");
assert.match(app, /api\("\/api\/trend-monitor"\)/, "首页必须读取趋势缓存 API");
assert.match(app, /api\("\/api\/trend-monitor\/refresh"/, "刷新必须调用趋势刷新 API");
assert.match(app, /refresh-trend/, "趋势板必须提供显式刷新按钮");
assert.match(app, /趋势偏强/, "必须显示趋势偏强标签");
assert.match(app, /缓冲观察/, "必须显示缓冲观察标签");
assert.match(app, /风险收缩/, "必须显示风险收缩标签");
assert.match(app, /纪律观察|不参与交易执行/, "必须明确趋势板不是交易执行器");
assert.match(app, /Yahoo Finance/, "必须显示趋势数据来源");
assert.match(app, /缓存时间/, "必须显示缓存时间");
assert.match(html, /id="view-trends"/, "必须提供趋势全景视图");
assert.match(app, /进入趋势全景/, "首页必须提供趋势全景入口");
assert.match(app, /function renderTrendPanorama\(/, "必须渲染趋势全景列表");
assert.match(app, /data-trend-filter/, "趋势全景必须支持状态筛选");
assert.match(app, /趋势偏强[\s\S]*缓冲观察[\s\S]*风险收缩/, "趋势全景必须覆盖三种状态筛选");
assert.match(css, /\.trend-panorama-row/);
assert.match(css, /\.trend-filter\.active/);
assert.match(app, /function renderTrendChart\(/, "趋势全景必须提供价格与均线图表");
assert.match(app, /价格[\s\S]*MA20[\s\S]*MA60[\s\S]*缓冲边界/, "图表必须解释价格、均线与缓冲边界");
assert.match(app, /data-trend-symbol/, "趋势列表必须支持打开标的详情");
assert.match(app, /item\.source\s*===\s*"position"/, "首页必须保留个人持仓分组");
assert.match(app, /item\.source\s*===\s*"watchlist"/, "首页必须保留个人观察池分组");
assert.match(app, /aria-selected/, "趋势筛选必须暴露当前选择状态");
assert.match(app, /event\.key === "Escape"/, "趋势详情必须支持 Escape 关闭");
assert.match(css, /\.trend-chart-panel/);
assert.match(css, /\.trend-chart-svg/);
assert.match(css, /\.trend-summary/);
assert.match(css, /\.trend-grid/);
assert.match(css, /@media\(max-width:1050px\)/);
assert.match(css, /@media\(max-width:720px\)/);

console.log("trend UI contract tests passed");

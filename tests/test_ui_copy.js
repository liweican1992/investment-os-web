"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.join(__dirname, "..");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");

const helperStart = app.indexOf("const marketLabel");
const helperEnd = app.indexOf("\nconst localDateTime");
assert.ok(helperStart >= 0 && helperEnd > helperStart, "找不到用户可见文案辅助逻辑");
const context = {};
vm.runInNewContext([
  app.slice(helperStart, helperEnd),
  "globalThis.statusLabel = statusLabel;",
  "globalThis.researchModeLabel = researchModeLabel;",
  "globalThis.analysisOutputMessage = analysisOutputMessage;",
].join("\n"), context);

assert.equal(context.statusLabel.completed, "已完成");
assert.notEqual(context.statusLabel.completed, "已归档");
assert.equal(context.statusLabel.running, "正在分析");
assert.equal(context.statusLabel.blocked, "需要处理");
assert.equal(context.researchModeLabel({ research_mode: "thesis" }), "投资逻辑复核");
assert.equal(
  context.analysisOutputMessage({ status: "running" }),
  "正在分析，完成后会在这里显示报告。",
);
assert.equal(
  context.analysisOutputMessage({ status: "completed" }, ""),
  "分析已完成，但暂时没有可打开的报告；请查看分析记录。",
);
assert.equal(
  context.analysisOutputMessage({ status: "queued" }),
  "正在排队，轮到后会自动开始分析。",
);

assert.match(html, /最近完成的报告/);
assert.doesNotMatch(html, /最近归档报告/);
assert.match(html, /正在进行的分析/);
assert.doesNotMatch(html, /归档 Markdown 与结构化元数据/);
assert.match(html, /交易记录只保存在本机/);
assert.doesNotMatch(html, /journal\/transactions\.jsonl/);
assert.match(html, /yfinance 数据源/);
assert.doesNotMatch(html, /yfinance provider/);
assert.match(app, /确认本次分析使用的数据/);
assert.match(app, /不会修改持仓/);
assert.match(app, /点击“生成完整研究”后，系统会保存本次研究结果并生成股票雷达；不会修改持仓或交易记录。/);
assert.doesNotMatch(app, /从旧报告正文猜测分数|可追溯缓存/);
assert.doesNotMatch(html, /已安装的投资 Skills/);

const transactionMatch = app.match(/(function showTransactionModal[\s\S]*?\n})\n\nasync function submitTransaction/);
assert.ok(transactionMatch, "找不到交易弹窗逻辑");
assert.match(transactionMatch[1], /最近保存的价格/);
assert.match(transactionMatch[1], /行情价格/);
assert.doesNotMatch(transactionMatch[1], /最新价快照|行情快照/);

const preflightMatch = app.match(/(function preflightFacts\([\s\S]*?\n})\n\nfunction showPreflight/);
assert.ok(preflightMatch, "找不到预检文案函数");
const preflightContext = {};
vm.runInNewContext([
  'const escapeHtml = (value = "") => String(value);',
  'const number = (value) => new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(Number(value || 0));',
  'const signedPercent = (value) => { const numeric = Number(value); if (!Number.isFinite(numeric)) return "—"; return `${numeric > 0 ? "+" : ""}${numeric.toFixed(2)}%`; };',
  'const providerLabel = (provider) => provider ? "公开数据来源" : "来源未记录";',
  'const userFacingNotices = (items, tone) => (items || []).map(() => `<li class="${tone}">${tone === "error" ? "部分必要数据尚未准备好，请稍后重试。" : "部分数据暂未获取，分析会按现有数据继续。"}</li>`).join("");',
  preflightMatch[1],
  "globalThis.preflightFacts = preflightFacts;",
].join("\n"), preflightContext);
const preflightHtml = preflightContext.preflightFacts({
  quote_refresh: null,
  live_market_research: false,
  quotes_refreshed: false,
  refresh_before_freeze: true,
  errors: [],
  warnings: [],
  preview: { indexes: [], positions: [], watchlist: [] },
  positions_count: 2,
  watchlist_count: 1,
  codex_found: true,
}, "morning");
assert.doesNotMatch(preflightHtml, /冻结/);
assert.doesNotMatch(preflightHtml, /worker|结构化元数据|\bSkills?\b/i);

const profileMatch = app.match(/(function renderInstrumentProfile\([\s\S]*?\n})\n\nasync function openInstrument/);
assert.ok(profileMatch, "找不到标的档案渲染函数");
assert.match(profileMatch[1], /报告中提到/);
assert.match(profileMatch[1], /当时的持仓/);
assert.match(profileMatch[1], /当时的观察池/);
assert.doesNotMatch(profileMatch[1], /结构化提及/);

console.log("user-facing UI copy tests passed");

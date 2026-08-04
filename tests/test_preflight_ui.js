"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8");

function extractFunction(pattern, description) {
  const match = source.match(pattern);
  assert.ok(match, `找不到 ${description} 函数`);
  return match[1];
}

const preflightFactsSource = extractFunction(
  /(function preflightFacts\([\s\S]*?\n})\n\nfunction showPreflight/,
  "preflightFacts",
);
const context = {};
vm.runInNewContext([
  'const escapeHtml = (value = "") => String(value);',
  'const number = (value) => new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(Number(value || 0));',
  'const signedPercent = (value) => { const numeric = Number(value); if (!Number.isFinite(numeric)) return "—"; return `${numeric > 0 ? "+" : ""}${numeric.toFixed(2)}%`; };',
  preflightFactsSource,
  "globalThis.preflightFacts = preflightFacts;",
].join("\n"), context);

const preflight = {
  quote_refresh: { provider: "test", fetched_at: "now" },
  live_market_research: false,
  quotes_refreshed: false,
  refresh_before_freeze: false,
  errors: [],
  warnings: [],
  preview: { indexes: [], positions: [], watchlist: [] },
  market_session: { notice: "A 股常规交易已收盘；建议切换为收盘复盘。" },
  positions_count: 0,
  watchlist_count: 0,
  codex_found: true,
};

const closeReviewHtml = context.preflightFacts(preflight, "close-review");
assert.doesNotMatch(closeReviewHtml, /建议切换为收盘复盘/, "close-review 不应展示盘中时段提示");

const intradayHtml = context.preflightFacts(preflight, "intraday");
assert.match(intradayHtml, /建议切换为收盘复盘/, "intraday 应展示盘中时段提示");

const showPreflightSource = extractFunction(
  /(function showPreflight\([\s\S]*?\n})\n\nasync function refreshPreflightQuotes/,
  "showPreflight",
);
assert.match(showPreflightSource, /preflightFacts\(preflight,\s*payload\.analysis_type\)/, "showPreflight 必须传入 analysis_type");

const intradayChoiceSource = extractFunction(
  /(function showIntradaySessionChoice\([\s\S]*?\n})\n\nasync function startAnalysis/,
  "showIntradaySessionChoice",
);
assert.match(intradayChoiceSource, /preflight\.market_session\?\.notice/, "盘中收盘保护弹窗必须继续使用服务端 notice");

console.log("preflight UI regression tests passed");

"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8");
const styles = fs.readFileSync(path.join(__dirname, "..", "styles.css"), "utf8");

assert.match(styles, /\.analysis-form \.primary-button\.large\{/, "分析页主提交按钮必须使用限定选择器");
assert.match(styles, /\.analysis-form \.primary-button\.large\{[^}]*align-items:center[^}]*\}/, "分析页主提交按钮内容必须垂直居中");
assert.match(styles, /\.analysis-form \.primary-button\.large\{[^}]*align-self:start[^}]*\}/, "分析页主提交按钮不能被表单 grid 拉伸");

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
  'const providerLabel = (provider) => provider ? "公开数据来源" : "来源未记录";',
  'const userFacingNotices = (items, tone) => (items || []).map(() => `<li class="${tone}">${tone === "error" ? "部分必要数据尚未准备好，请稍后重试。" : "部分数据暂未获取，分析会按现有数据继续。"}</li>`).join("");',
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

const closeReviewChoiceSource = extractFunction(
  /(function showCloseReviewSessionChoice\([\s\S]*?\n})\n\nfunction showIntradaySessionChoice/,
  "showCloseReviewSessionChoice",
);
assert.match(closeReviewChoiceSource, /当前正在交易/, "收盘复盘建议弹窗必须明确当前正在交易");
assert.match(closeReviewChoiceSource, /切换为盘中分析/, "收盘复盘建议弹窗必须提供切换盘中分析按钮");
assert.match(closeReviewChoiceSource, /仍按收盘复盘/, "收盘复盘建议弹窗必须保留继续收盘复盘按钮");
assert.match(closeReviewChoiceSource, /preflight\.market_session\?\.notice/, "收盘复盘建议弹窗必须使用服务端 notice");
assert.match(closeReviewChoiceSource, /analysis-type[\s\S]*?intraday/, "切换路径必须更新分析类型为 intraday");
assert.ok(
  closeReviewChoiceSource.indexOf("仍按收盘复盘") < closeReviewChoiceSource.indexOf("切换为盘中分析"),
  "收盘复盘建议弹窗必须将次操作放在左侧、推荐操作放在右侧",
);
assert.ok(
  (closeReviewChoiceSource.match(/loadAnalysisPreflight\([^\n]+, true\)/g) || []).length >= 2,
  "收盘复盘建议弹窗的两个选择都必须刷新预检",
);

const startAnalysisSource = extractFunction(
  /(async function startAnalysis\([\s\S]*?\n})\n\nasync function runAnalysis/,
  "startAnalysis",
);
assert.match(startAnalysisSource, /analysisType === "close-review"/, "建议只应从 close-review 发起");
assert.match(startAnalysisSource, /recommended_analysis_type\?\.===?\s*["']intraday["']|recommended_analysis_type\s*===\s*["']intraday["']/, "建议必须由服务端 intraday recommendation 触发");
assert.match(startAnalysisSource, /showCloseReviewSessionChoice\(payload,\s*sessionPreflight\)/, "close-review 应在刷新行情前打开建议弹窗");
assert.ok(
  startAnalysisSource.indexOf("showCloseReviewSessionChoice") < startAnalysisSource.indexOf("const refreshQuotes"),
  "建议弹窗必须发生在正常行情刷新预检之前",
);

console.log("preflight UI regression tests passed");

"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8");
const helperStart = source.indexOf("const marketLabel");
const helperEnd = source.indexOf("\nconst analysisOutputMessage");
assert.ok(helperStart >= 0 && helperEnd > helperStart, "找不到分析方式辅助逻辑");
const context = {};
vm.runInNewContext([
  source.slice(helperStart, helperEnd),
  "globalThis.analysisTitle = analysisTitle;",
  "globalThis.analysisKicker = analysisKicker;",
  "globalThis.userVisibleAnalysisLabel = userVisibleAnalysisLabel;",
  "globalThis.researchModeLabel = researchModeLabel;",
].join("\n"), context);

assert.equal(
  context.analysisTitle({ analysis_type: "research", research_mode: "buy-check", target: "META / Meta Platforms, Inc." }),
  "买入前检查 · META / Meta Platforms, Inc.",
);
assert.equal(
  context.analysisTitle({ analysis_type: "research", research_mode: "buy-check", research_mode_label: "自定义研究方式", target: "META" }),
  "自定义研究方式 · META",
);
assert.equal(
  context.analysisTitle({ analysis_type: "research", research_mode: "earnings", target: "NVDA" }),
  "财报／公告解读 · NVDA",
);
assert.equal(
  context.analysisTitle({ analysis_type: "research", research_mode: "deep", target: "AAPL" }),
  "完整深度研究 · AAPL",
);
assert.equal(
  context.analysisKicker({ market: "us", analysis_type: "research", research_mode: "buy-check" }),
  "美股 / 买入前检查",
);
assert.equal(
  context.analysisTitle({ market: "a-share", analysis_type: "morning", target: "" }),
  "A 股晨报",
);
assert.equal(
  context.userVisibleAnalysisLabel({ analysis_type: "close-review" }),
  "收盘复盘",
);
assert.equal(
  context.researchModeLabel({ research_mode: "thesis", research_mode_label: "投资论文追踪" }),
  "投资逻辑复核",
);

assert.match(source, /analysisTitle\(record\)/, "任务列表和执行队列必须使用统一标题 helper");
assert.match(source, /analysisKicker\(record\)/, "分析详情必须使用统一 kicker helper");
assert.match(source, /title="\$\{escapeHtml\(analysisTitle\(record\)\)\} 报告"/, "报告 iframe 必须使用统一标题 helper");

console.log("research mode UI tests passed");
assert.match(source, /userVisibleAnalysisLabel\(payload\)/, "预检弹窗必须显示具体研究方式");
assert.match(source, /researchModeLabel\(\{ \.\.\.payload, research_mode_label: preflight\.research_mode_label/, "预检弹窗必须使用统一的研究方式显示标签");

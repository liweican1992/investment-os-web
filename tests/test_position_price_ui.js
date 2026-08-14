"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "..", "app.js"), "utf8");
const helperStart = source.indexOf("const positionMoneyFields");
const rowStart = source.indexOf("function positionRow");
const watchStart = source.indexOf("\n\nfunction watchCard", rowStart);
assert.ok(helperStart >= 0, "必须提供持仓价格展示辅助逻辑");
assert.ok(rowStart > helperStart && watchStart > rowStart, "找不到持仓行渲染边界");

const helperSource = source.slice(helperStart, rowStart);
const positionRowSource = source.slice(rowStart, watchStart);
const collectSource = source.slice(source.indexOf("function collectMarketEditor"), source.indexOf("\n\nfunction saveMarket"));
const context = { state: { market: "us" } };
vm.runInNewContext([
  'const escapeHtml = (value = "") => String(value).replace(/[&<>\'\"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\'": "&#039;", "\\\"": "&quot;" })[char]);',
  helperSource,
  positionRowSource,
  collectSource,
  "globalThis.positionInputDisplayValue = positionInputDisplayValue;",
  "globalThis.collectPositionFieldValue = collectPositionFieldValue;",
  "globalThis.positionRow = positionRow;",
].join("\n"), context);

assert.equal(context.positionInputDisplayValue(718.4500122070312, "close", "us"), "718.45");
assert.equal(context.positionInputDisplayValue(503.80999755859375, "close", "us"), "503.81");
assert.equal(context.positionInputDisplayValue(10.123456, "close", "a-share"), "10.123456");

const qqqRow = context.positionRow({ symbol: "QQQ", name: "Invesco QQQ", quantity: 1, cost: 700, close: 718.4500122070312, market_value: 718.4500122070312 }, 0);
assert.match(qqqRow, /data-field="close" value="718\.45"/);
assert.match(qqqRow, /data-field="market_value" value="718\.45"/);

const msftRow = context.positionRow({ symbol: "MSFT", name: "Microsoft", quantity: 1, cost: 500, close: 503.80999755859375, market_value: 503.80999755859375 }, 0);
assert.match(msftRow, /data-field="close" value="503\.81"/);

context.state.market = "a-share";
const ashareRow = context.positionRow({ symbol: "600690", name: "海尔智家", quantity: 100, cost: 25.123456, close: 26.123456, market_value: 2612.3456 }, 0);
assert.match(ashareRow, /data-field="close" value="26\.123456"/);
context.state.market = "us";

const loadingRow = context.positionRow({ symbol: "QQQ", name: "Invesco QQQ", close: "", quote_loading: true }, 0);
assert.match(loadingRow, /data-field="close" value=""/);
assert.doesNotMatch(loadingRow, /data-field="close" value="(?:0\.00|NaN)"/);

const rawClose = 718.4500122070312;
const untouchedInput = { value: "718.45", dataset: { preserveRaw: "true", originalValue: String(rawClose) } };
assert.equal(context.collectPositionFieldValue(untouchedInput, rawClose), rawClose, "未编辑的美元价格必须保留原始值");

const editedInput = { value: "719.10", dataset: { preserveRaw: "true", originalValue: String(rawClose), userEdited: "true" } };
assert.equal(context.collectPositionFieldValue(editedInput, rawClose), "719.10", "主动编辑后的美元价格必须采用用户输入");

assert.match(source, /input\.dataset\.userEdited\s*=\s*["']true["']/, "持仓字段输入时必须记录用户编辑状态");
assert.match(collectSource, /collectPositionFieldValue\(input,\s*stored\[input\.dataset\.field\]\)/, "收集持仓时必须经过原始值保护逻辑");

console.log("position price UI tests passed");

"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const css = fs.readFileSync(path.join(root, "macro-context.css"), "utf8");
const manifest = JSON.parse(fs.readFileSync(path.join(root, "skills", "manifest.json"), "utf8"));

assert.match(html, /macro-context\.css/, "首页必须加载独立宏观样式");
assert.match(html, /id="macro-board"/, "首页必须有宏观温度板根节点");
assert.match(app, /function renderMacroBoard\(/, "前端必须有宏观温度板渲染函数");
assert.match(app, /流动性|LIQUIDITY/, "必须渲染流动性分组");
assert.match(app, /风险偏好|RISK APPETITE/, "必须渲染风险偏好分组");
assert.match(app, /跨市场|CROSS-MARKET/, "必须渲染跨市场分组");
assert.match(app, /stale|旧缓存|过期/, "必须向用户解释 stale 状态");
assert.match(app, /missing|数据缺失|缺失/, "必须向用户解释 missing 状态");
assert.match(app, /倒挂/, "必须显示负利差倒挂标签");
assert.match(app, /api\("\/api\/macro\/refresh"|api\('\/api\/macro\/refresh'/, "刷新必须调用显式宏观刷新 API");
assert.match(app, /data-refresh-macro/, "刷新按钮必须使用显式点击绑定");
assert.match(app, /macro_context/, "页面必须从 dashboard 的 macro_context 读取缓存");
assert.match(css, /macro-board/);
assert.match(css, /@media\(max-width:620px\)/);

const macroSkill = fs.existsSync(path.join(root, "skills", "investment-os-macro-context", "SKILL.md"));
assert.equal(macroSkill, true, "必须提供 bundled macro context skill");
const entry = manifest.skills.find((item) => item.name === "investment-os-macro-context");
assert.ok(entry, "manifest 必须声明宏观 skill");
for (const analysisType of ["morning", "intraday", "close-review", "research", "discipline-draft"]) {
  assert.ok(entry.required_by.includes(analysisType), `manifest 必须覆盖 ${analysisType}`);
}

console.log("macro UI contract tests passed");

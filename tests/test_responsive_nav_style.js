"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const source = fs.readFileSync(path.join(__dirname, "..", "styles.css"), "utf8");
const responsiveStart = source.indexOf("@media(max-width:950px){");
const mobileStart = source.indexOf("@media(max-width:620px){", responsiveStart);
assert.ok(responsiveStart >= 0, "找不到 950px 响应式样式块");
assert.ok(mobileStart > responsiveStart, "找不到 620px 样式块边界");

const base = source.slice(0, responsiveStart);
const responsive = source.slice(responsiveStart, mobileStart);

assert.match(base, /\.nav-item\{[^}]*border-left:2px solid transparent/);
assert.match(base, /\.nav-item\.active,\.nav-item:hover\{[^}]*border-left-color:var\(--lime\)/);
assert.match(responsive, /\.nav-item\{[^}]*position:relative/);
assert.match(responsive, /\.nav-item\{[^}]*border-left:0/);
assert.match(responsive, /\.nav-item\.active:after\{[^}]*height:2px/);
assert.match(responsive, /\.nav-item\.active:after\{[^}]*background:var\(--lime\)/);
assert.doesNotMatch(responsive, /\.nav-item:hover:after/);

console.log("responsive navigation style tests passed");

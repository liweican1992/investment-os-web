const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");

assert.match(html, /data-view="conversation"/);
assert.match(html, /id="conversation-form"/);
assert.match(html, /只读问答/);
assert.match(html, /未验证问答/);
assert.match(app, /\/api\/conversations/);
assert.match(app, /startConversationPolling/);
assert.match(app, /cancelConversation/);
assert.match(app, /connection_lost/);
assert.match(app, /提交中/);
assert.match(app, /retry-conversation/);
assert.match(app, /archiveConversation/);
assert.match(app, /restoreConversation/);
assert.match(app, /archived=\$\{archived/);
assert.match(app, /潜在冲突 · 待验证/);
assert.match(html, /不自动执行交易/);
assert.match(html, /当前会话/);
assert.match(html, /已归档/);

console.log("conversation UI tests passed");

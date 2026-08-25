const fs = require("fs");
const assert = require("assert");

const source = fs.readFileSync("app.js", "utf8");

assert(source.includes("execution-events.jsonl"), "analysis logs should expose internal execution events");
assert(source.includes("/events?after="), "analysis detail should incrementally poll execution events");
assert(source.includes("data-analysis-progress"), "analysis detail should render a lightweight progress panel");
assert(source.includes("最新工具"), "progress panel should show the latest tool");
assert(source.includes("任务档案和已产生日志仍会保留"), "running cancellation confirmation should describe retained files");
assert(source.includes('record.status === "running"') && source.includes('record.status === "cancelling"'), "running and cancelling states should be handled explicitly");

console.log("analysis event UI tests passed");

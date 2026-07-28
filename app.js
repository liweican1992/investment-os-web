if (window.location.protocol === "file:") {
  // The static file cannot read the file-first workspace or invoke Codex.
  // Always use the local server, which owns the workspace APIs.
  window.location.replace("http://127.0.0.1:8766/");
}

const state = { dashboard: null, health: null, market: "a-share", marketData: null, analyses: [], selectedAnalysis: null };
const marketLabel = { "a-share": "A 股", us: "美股" };
const analysisLabel = { morning: "晨报", "close-review": "收盘复盘", research: "单股深度研究" };
const statusLabel = { queued: "等待分析", running: "分析中", completed: "已完成", failed: "失败", blocked: "待处理" };

const $ = (selector) => document.querySelector(selector);
const escapeHtml = (value = "") => String(value).replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#039;", '"': "&quot;" })[char]);
const number = (value) => new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(Number(value || 0));
const signedPercent = (value) => {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "—";
  return `${numeric > 0 ? "+" : ""}${numeric.toFixed(2)}%`;
};
const analysisTitle = (record) => record.target || `${marketLabel[record.market] || ""}${analysisLabel[record.analysis_type] || "分析"}`;

async function api(path, options = {}) {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "本机服务请求失败");
  return data;
}

function toast(message) { const root = $("#toast"); root.textContent = message; root.classList.add("show"); setTimeout(() => root.classList.remove("show"), 2800); }

function showView(view) {
  document.querySelectorAll(".view").forEach((node) => node.classList.toggle("active", node.id === `view-${view}`));
  document.querySelectorAll("[data-view]").forEach((node) => node.classList.toggle("active", node.dataset.view === view));
  if (view === "portfolio") loadMarket();
  if (view === "history") renderHistory();
  if (view === "studio") renderLiveAnalyses();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function renderStatus() {
  const target = $("#codex-status");
  const ready = state.health?.codex_found;
  target.textContent = ready ? "Codex 已就绪" : "未检测到 Codex";
  target.className = `codex-status ${ready ? "ready" : "missing"}`;
  $("#workspace-label").textContent = state.health?.workspace || "本机工作区不可用";
  $("#workspace-path").textContent = state.health?.workspace || "—";
}

function renderOverview() {
  const markets = state.dashboard?.markets || {};
  $("#market-pulse").innerHTML = ["a-share", "us"].map((market) => {
    const item = markets[market] || {};
    const value = item.market_value ? `${market === "a-share" ? "¥" : "$"}${number(item.market_value)}` : "尚未录入";
    return `<article class="pulse-card ${market === "us" ? "us" : ""}"><div class="pulse-top"><span>${marketLabel[market].toUpperCase()} PORTFOLIO</span><span>LOCAL</span></div><h2>${value}</h2><p>真实持仓估值（由最近保存的价格计算）</p><div class="stat-line"><span>${item.positions || 0} 个持仓</span><span>${item.watchlist_count || 0} 个观察标的</span></div></article>`;
  }).join("");
  renderMarketSnapshot("#index-strip", "a-share", markets["a-share"]?.last_quote_refresh);
  renderMarketSnapshot("#us-index-strip", "us", markets.us?.last_quote_refresh);
  document.querySelectorAll("[data-refresh-market]").forEach((button) => button.addEventListener("click", () => refreshMarketQuotes(button.dataset.refreshMarket)));
  renderAnalysisRows($("#overview-analyses"), state.dashboard?.recent_analyses || [], false);
}

function renderMarketSnapshot(root, market, refresh) {
  const isAshare = market === "a-share";
  const marketName = isAshare ? "A-SHARE" : "US MARKET";
  const title = isAshare ? "今日盘面" : "美股隔夜盘面";
  const refreshLabel = isAshare ? "刷新盘面" : "刷新美股盘面";
  const indexes = refresh?.indexes || {};
  const indexItems = Object.entries(indexes);
  $(root).innerHTML = indexItems.length
    ? `<div class="index-strip-head"><div><p class="kicker">${marketName} SNAPSHOT</p><h2>${title}</h2></div><div class="snapshot-actions"><span>来源：${escapeHtml(refresh.provider || "—")} · ${escapeHtml(refresh.fetched_at || "—")}</span><button class="snapshot-refresh" data-refresh-market="${market}">${refreshLabel} <b>↻</b></button></div></div><div class="index-grid">${indexItems.map(([name, item]) => {
        const change = Number(item.change_pct);
        const direction = change > 0 ? "up" : change < 0 ? "down" : "flat";
        return `<article class="index-card"><span>${escapeHtml(name)}</span><b>${number(item.close)}</b><em class="${direction}">${signedPercent(change)}</em></article>`;
      }).join("")}</div>`
    : `<div class="index-empty"><div><p class="kicker">${marketName} SNAPSHOT</p><h2>${title}尚未刷新</h2><p>${isAshare ? "点击刷新按钮，或直接开始 A 股收盘复盘；系统会在冻结快照前自动拉取指数与持仓行情。" : "点击刷新按钮，或生成美股晨报；系统会保存标普、纳斯达克与道琼斯的盘面快照。"}</p></div><button class="outline-button" data-refresh-market="${market}">${refreshLabel}</button></div>`;
}

function renderAnalysisRows(root, records, selectable) {
  if (!records.length) { root.innerHTML = `<div class="analysis-row"><div class="analysis-meta">尚无记录</div><div class="analysis-title">第一次分析会从这里开始</div><span class="status-badge">准备就绪</span></div>`; return; }
  root.innerHTML = records.map((record) => {
    const directFile = record.status === "completed" && !selectable;
    const tag = directFile ? "a" : "button";
    const fileAttributes = directFile ? `href="/reports/${encodeURIComponent(record.id)}"` : "";
    return `<${tag} class="analysis-row ${state.selectedAnalysis === record.id ? "selected" : ""}" data-analysis-id="${escapeHtml(record.id)}" ${fileAttributes}><div class="analysis-meta">${marketLabel[record.market] || record.market}<br />${escapeHtml(record.created_at || "")}</div><div><div class="analysis-title">${escapeHtml(analysisTitle(record))}</div><div class="analysis-note">${escapeHtml(record.status_detail || "等待执行")}</div></div><span class="status-badge ${escapeHtml(record.status)}">${statusLabel[record.status] || record.status}</span></${tag}>`;
  }).join("");
  root.querySelectorAll("[data-analysis-id]").forEach((button) => button.addEventListener("click", () => {
    if (selectable) showAnalysis(button.dataset.analysisId);
  }));
}

function positionRow(item, index) {
  const columns = [["symbol", "代码"], ["name", "名称"], ["quantity", "数量"], ["cost", "成本"], ["close", "最新价"], ["market_value", "市值"]];
  return `<tr data-index="${index}">${columns.map(([key, label]) => `<td><input aria-label="${label}" data-field="${key}" value="${escapeHtml(item[key] ?? "")}" /></td>`).join("")}<td><button class="remove-button" data-remove-position="${index}" title="删除持仓">×</button></td></tr>`;
}

function watchCard(item, index) {
  return `<article class="watch-card" data-watch-index="${index}"><button class="remove-button" data-remove-watch="${index}" title="删除观察标的">×</button><h3><input data-watch-field="name" value="${escapeHtml(item.name || "未命名标的")}" /><span><input data-watch-field="symbol" value="${escapeHtml(item.symbol || "代码")}" /></span></h3><label>研究假设<textarea data-watch-field="thesis">${escapeHtml(item.thesis || "")}</textarea></label><label>首笔 / 触发条件<input data-watch-field="entry_condition" value="${escapeHtml(item.entry_condition || "")}" /></label><label>暂停 / 重审条件<input data-watch-field="pause_condition" value="${escapeHtml(item.pause_condition || "")}" /></label><label>状态<input data-watch-field="status" value="${escapeHtml(item.status || "watch")}" /></label></article>`;
}

async function loadMarket() {
  try {
    state.marketData = await api(`/api/market?market=${encodeURIComponent(state.market)}`);
    renderMarketEditor();
  } catch (error) { toast(error.message); }
}

function renderMarketEditor() {
  const positions = state.marketData?.positions || [];
  const watchlist = state.marketData?.watchlist || [];
  const refresh = state.marketData?.last_quote_refresh;
  $("#position-count").textContent = `${positions.length} 项`;
  $("#market-updated").textContent = refresh ? `${marketLabel[state.market]} · 行情：${refresh.provider} · ${refresh.fetched_at} · ${Object.keys(refresh.indexes || {}).length} 个指数` : `${marketLabel[state.market]} · 仅保存到本机文件工作区`;
  $("#watch-heading").textContent = `${marketLabel[state.market]}观察池与条件`;
  $("#watch-help").textContent = `${marketLabel[state.market]}观察池只记录未持有但持续研究的标的；保存后会进入该市场的晨报和复盘。`;
  $("#position-editor").innerHTML = positions.length ? positions.map(positionRow).join("") : `<tr><td colspan="7">尚无持仓。点击“新增持仓”开始维护。</td></tr>`;
  $("#watch-editor").innerHTML = watchlist.length ? watchlist.map(watchCard).join("") : `<article class="watch-card"><h3>观察池为空</h3><p>添加你想持续跟踪、但尚未持有的标的及其条件。</p></article>`;
  document.querySelectorAll("[data-remove-position]").forEach((button) => button.addEventListener("click", () => { state.marketData.positions.splice(Number(button.dataset.removePosition), 1); renderMarketEditor(); }));
  document.querySelectorAll("[data-remove-watch]").forEach((button) => button.addEventListener("click", () => { state.marketData.watchlist.splice(Number(button.dataset.removeWatch), 1); renderMarketEditor(); }));
}

function collectMarketEditor() {
  const positions = [...document.querySelectorAll("#position-editor tr[data-index]")].map((row) => Object.fromEntries([...row.querySelectorAll("[data-field]")].map((input) => [input.dataset.field, input.value.trim()]))).filter((item) => item.symbol || item.name);
  const watchlist = [...document.querySelectorAll(".watch-card[data-watch-index]")].map((card) => Object.fromEntries([...card.querySelectorAll("[data-watch-field]")].map((input) => [input.dataset.watchField, input.value.trim()]))).filter((item) => item.symbol || item.name);
  return { positions, watchlist };
}

async function saveMarket() {
  try {
    const data = collectMarketEditor();
    await api("/api/market", { method: "POST", body: JSON.stringify({ market: state.market, ...data }) });
    state.marketData = { market: state.market, ...data };
    toast("组合与观察池已写入本机工作区");
    await loadAll();
    await loadMarket();
  } catch (error) { toast(error.message); }
}

async function refreshMarketQuotes(market) {
  const controls = [...document.querySelectorAll(`[data-refresh-market="${market}"]`)];
  controls.forEach((button) => { button.disabled = true; if (button.classList.contains("snapshot-refresh")) button.innerHTML = "正在刷新 <b>↻</b>"; });
  try {
    const result = await api("/api/market/refresh-quotes", { method: "POST", body: JSON.stringify({ market }) });
    const indexCount = Object.keys(result.snapshot?.indexes || {}).length;
    const failures = result.snapshot?.errors?.length || 0;
    toast(`${marketLabel[market]}行情已刷新：${indexCount} 个指数${failures ? `，${failures} 项待复核` : ""}`);
    await loadAll();
    if (state.market === market) await loadMarket();
  } catch (error) { toast(`行情刷新失败：${error.message}`); }
  finally { controls.forEach((button) => { button.disabled = false; }); }
}

function refreshAQuotes() { return refreshMarketQuotes("a-share"); }

async function startAnalysis(event) {
  event.preventDefault();
  try {
    const payload = { market: $("#analysis-market").value, analysis_type: $("#analysis-type").value, target: $("#analysis-target").value.trim(), notes: $("#analysis-notes").value.trim() };
    const result = await api("/api/analyze", { method: "POST", body: JSON.stringify(payload) });
    state.analyses.unshift(result.record);
    const indexCount = Object.keys(result.quote_refresh?.indexes || {}).length;
    toast(result.quote_refresh ? `已刷新 ${indexCount} 个大盘指数并冻结快照，任务已交给本机 Codex` : "已冻结快照，任务已交给本机 Codex");
    renderLiveAnalyses();
    setTimeout(loadAll, 1200);
  } catch (error) { toast(error.message); }
}

function renderLiveAnalyses() { renderAnalysisRows($("#live-analyses"), state.analyses.slice(0, 7), false); }

function renderHistory() {
  const market = $("#history-market").value;
  const status = $("#history-status").value;
  const filtered = state.analyses.filter((record) => (market === "all" || record.market === market) && (status === "all" || record.status === status));
  renderAnalysisRows($("#history-analyses"), filtered, true);
}

async function showAnalysis(id) {
  try {
    state.selectedAnalysis = id;
    const data = await api(`/api/analyses/${encodeURIComponent(id)}`);
    const record = data.record;
    const openFile = data.has_result ? `<a class="open-file" href="/reports/${encodeURIComponent(record.id)}" target="_blank" rel="noopener">${record.status === "completed" ? "打开归档报告" : "预览已生成报告"} ↗</a>` : "";
    const liveNote = record.status === "running" ? "分析仍在进行中；以下为当前可用内容。" : "";
    $("#analysis-detail").innerHTML = `<div class="detail-head"><p class="kicker">${marketLabel[record.market]} / ${analysisLabel[record.analysis_type]}</p><h2>${escapeHtml(analysisTitle(record))}</h2><div class="detail-code">${escapeHtml(record.created_at || "")} · ${escapeHtml(record.id || "")}</div>${openFile}</div><p class="detail-result">${escapeHtml(liveNote ? `${liveNote}\n\n${data.result || record.status_detail}` : data.result || record.status_detail || "尚未生成研究结果。").replace(/\n/g, "<br />")}</p>`;
    renderHistory();
  } catch (error) { toast(error.message); }
}

async function loadAll() {
  try {
    [state.health, state.dashboard, { items: state.analyses }] = await Promise.all([api("/api/health"), api("/api/dashboard"), api("/api/analyses")]);
    renderStatus(); renderOverview(); renderLiveAnalyses(); renderHistory();
  } catch (error) { toast(`无法连接本机服务：${error.message}`); }
}

document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
document.querySelectorAll(".market-tab").forEach((button) => button.addEventListener("click", () => { state.market = button.dataset.market; document.querySelectorAll(".market-tab").forEach((node) => node.classList.toggle("active", node === button)); loadMarket(); }));
$("#add-position").addEventListener("click", () => { state.marketData.positions.push({ symbol: "", name: "", quantity: "", cost: "", close: "", market_value: "" }); renderMarketEditor(); });
$("#add-watch").addEventListener("click", () => { state.marketData.watchlist.push({ symbol: "", name: "未命名标的", thesis: "", entry_condition: "", pause_condition: "", status: "watch" }); renderMarketEditor(); });
$("#save-market").addEventListener("click", saveMarket);
$("#analysis-form").addEventListener("submit", startAnalysis);
$("#poll-runs").addEventListener("click", loadAll);
$("#refresh-all").addEventListener("click", refreshAQuotes);
$("#history-market").addEventListener("change", renderHistory);
$("#history-status").addEventListener("change", renderHistory);
document.querySelectorAll("[data-quick]").forEach((button) => button.addEventListener("click", () => { const [market, type] = button.dataset.quick.split(":"); $("#analysis-market").value = market; $("#analysis-type").value = type; showView("studio"); }));
loadAll();
setInterval(() => { if (["studio", "history"].some((view) => $(`#view-${view}`).classList.contains("active"))) loadAll(); }, 10000);

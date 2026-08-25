if (window.location.protocol === "file:") {
  // The static file cannot read the file-first workspace or invoke Codex.
  // Always use the local server, which owns the workspace APIs.
  window.location.replace("http://127.0.0.1:8766/");
}

const state = { dashboard: null, health: null, trendMonitor: null, trendFilter: "ALL", trendSymbol: null, market: "us", marketData: null, analyses: [], selectedAnalysis: null, historyPage: 1, instrument: null, instrumentSearch: null, auth: null, conversations: [], conversation: null, conversationFilter: "active", conversationClientState: "idle", conversationPollingErrorShown: false };
const marketLabel = { "a-share": "A 股", us: "美股" };
const analysisLabel = { morning: "晨报", intraday: "盘中分析", "close-review": "收盘复盘", research: "单股深度研究", "discipline-draft": "交易纪律" };
const statusLabel = { queued: "排队中", running: "正在分析", cancelling: "正在取消", completed: "已完成", failed: "分析失败", blocked: "需要处理", cancelled: "已取消" };
const executionStatusLabel = { queued: "排队中", running: "正在分析", cancelling: "正在取消", completed: "已完成", failed: "分析失败", timed_out: "已超时", blocked: "需要处理", cancelled: "已取消" };
let marketSaveQueue = Promise.resolve();
let trendDetailReturnFocus = null;
let analysisProgressTimer = null;
let analysisProgressRunId = null;
let conversationPollTimer = null;
const researchModes = {
  deep: { label: "完整深度研究", skill: "$investment-research + $uzi", summary: "商业模式、估值、风险与建仓条件的完整研究。", targetLabel: "目标标的", targetPlaceholder: { "a-share": "例如：600350 / 山东高速", us: "例如：NVDA / 英伟达" }, searchable: true },
  "buy-check": { label: "买入前检查", skill: "$investment-checklist", summary: "在首笔买入或加仓前，逐项核验质量、估值与风险。", targetLabel: "待检查标的", targetPlaceholder: { "a-share": "例如：601398 / 工商银行", us: "例如：AAPL / Apple" }, searchable: true },
  industry: { label: "行业与产业链", skill: "$industry-research", summary: "验证主题逻辑、梳理产业链，并筛选潜在受益标的。", targetLabel: "行业／主题", targetPlaceholder: "例如：AI 推理算力 / 高股息银行", searchable: false },
  earnings: { label: "财报／公告解读", skill: "$earnings-review", summary: "聚焦最新财报、业绩预告或重大公告对投资论点的影响。", targetLabel: "公司／公告主体", targetPlaceholder: { "a-share": "例如：600660 / 福耀玻璃", us: "例如：NVDA / 英伟达" }, searchable: true },
  news: { label: "异动与新闻归因", skill: "$news-pulse", summary: "梳理事件时间线，判断股价异动是否触发论文重审。", targetLabel: "异动标的", targetPlaceholder: { "a-share": "例如：600519 / 贵州茅台", us: "例如：AAPL / Apple" }, searchable: true },
  management: { label: "管理层研究", skill: "$management-deep-dive", summary: "研究管理层能力、激励、治理与资本配置记录。", targetLabel: "目标公司", targetPlaceholder: { "a-share": "例如：600036 / 招商银行", us: "例如：MSFT / Microsoft" }, searchable: true },
  quality: { label: "质量初筛", skill: "$quality-screen", summary: "用质量指标快速排除不符合长期投资标准的标的。", targetLabel: "待筛选标的", targetPlaceholder: { "a-share": "例如：600519 / 贵州茅台", us: "例如：COST / Costco" }, searchable: true },
  thesis: { label: "投资逻辑复核", skill: "$thesis-tracker", summary: "复核已持仓或已研究标的的核心逻辑是否仍然成立。", targetLabel: "已研究／持仓标的", targetPlaceholder: { "a-share": "例如：601398 / 工商银行", us: "例如：QQQ / 纳斯达克 100 ETF" }, searchable: true },
  "dividend-bank": { label: "A 股红利／银行专项", skill: "$a-share-dividend-bank", summary: "适用于银行及高分红标的：红利风格、除权填息与仓位纪律。", targetLabel: "A 股银行／红利标的", targetPlaceholder: "例如：601398 / 工商银行", searchable: true, aShareOnly: true },
};

const $ = (selector) => document.querySelector(selector);
const escapeHtml = (value = "") => String(value).replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#039;", '"': "&quot;" })[char]);
const number = (value) => new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(Number(value || 0));
const signedPercent = (value) => {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "—";
  return `${numeric > 0 ? "+" : ""}${numeric.toFixed(2)}%`;
};
const researchModeLabel = (record) => {
  const mode = researchModes[record.research_mode || "deep"] || researchModes.deep;
  if (record.research_mode === "thesis" && (!record.research_mode_label || record.research_mode_label === "投资论文追踪")) return "投资逻辑复核";
  return record.research_mode_label || mode.label;
};
const userVisibleAnalysisLabel = (record) => record.analysis_type === "research"
  ? researchModeLabel(record)
  : analysisLabel[record.analysis_type] || "分析";
const analysisTitle = (record) => {
  if (record.analysis_type === "research") {
    const target = String(record.target || "").trim();
    return target ? researchModeLabel(record) + " · " + target : researchModeLabel(record);
  }
  return record.target || `${marketLabel[record.market] || ""}${analysisLabel[record.analysis_type] || "分析"}`;
};
const analysisKicker = (record) => (marketLabel[record.market] || record.market || "市场") + " / " + userVisibleAnalysisLabel(record);
const analysisStatusDetail = (record) => {
  if (record.status === "queued") return "正在排队，轮到后会自动开始分析。";
  if (record.status === "running") return "正在分析，完成后会显示结果。";
  if (record.status === "cancelling") return "正在停止分析，任务档案和已产生日志仍会保留。";
  if (record.status === "completed") return "分析已完成，可打开查看结果。";
  if (record.status === "cancelled") return "任务已取消。";
  if (record.status === "failed") return "分析未完成，可打开记录查看处理建议。";
  if (record.status === "blocked") return "任务需要处理，可打开记录查看下一步。";
  return "等待执行";
};
const analysisOutputMessage = (record, result) => {
  if (record.status === "queued") return "正在排队，轮到后会自动开始分析。";
  if (record.status === "running") return "正在分析，完成后会在这里显示报告。";
  if (record.status === "cancelling") return "正在取消运行中的分析；已产生日志仍会保留。";
  if (record.status === "completed") return result || "分析已完成，但暂时没有可打开的报告；请查看分析记录。";
  return result || analysisStatusDetail(record) || "当前没有可展示的分析结果。";
};
const localDateTime = () => {
  const date = new Date();
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
};

async function api(path, options = {}) {
  // 认证头由登录层按需提供：未开启登录时为空对象，行为与改造前完全一致。
  const authHeaders = window.InvestmentAuth ? await window.InvestmentAuth.authHeaders() : {};
  const headers = { "Content-Type": "application/json", ...(options.headers || {}), ...authHeaders };
  const response = await fetch(path, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    window.InvestmentAuth?.handleUnauthorized();
    throw new Error(data.error || "登录状态已失效，请重新登录");
  }
  if (!response.ok) throw new Error(data.error || "本机服务请求失败");
  return data;
}

function toast(message) { const root = $("#toast"); root.textContent = message; root.classList.add("show"); setTimeout(() => root.classList.remove("show"), 2800); }

const providerLabels = {
  sina: "新浪财经",
  tencent: "腾讯财经",
  "tencent-finance": "腾讯财经",
  eastmoney: "东方财富",
  "yahoo-finance": "Yahoo Finance",
  "frankfurter-dxy-calculated": "公开汇率数据",
  "openbb/yfinance": "公开行情来源",
  mixed: "多个公开行情来源",
  unavailable: "暂无可用行情来源",
};

function providerLabel(provider) {
  const value = String(provider || "").trim();
  return providerLabels[value] || (value ? "公开数据来源" : "来源未记录");
}

function userFacingError(error, fallback = "操作未完成，请稍后重试") {
  const message = String(error?.message || "");
  if (/登录状态|unauthorized|\b401\b/i.test(message)) return "登录状态已失效，请重新登录";
  if (/timeout|timed out|超时/i.test(message)) return "数据请求超时，请稍后重试";
  if (/network|connection|连接|fetch/i.test(message)) return "暂时无法连接数据服务，请稍后重试";
  return fallback;
}

function fallbackItems(refresh) {
  const names = (refresh?.fallbacks || []).map((item) => String(item).split(/[：:]/)[0]).filter(Boolean);
  return [...new Set(names)].map((name) => `${name}：已自动切换备用行情来源`);
}

const sourceStatusLabels = {
  ready: "已获取",
  partial: "部分获取",
  missing: "暂无数据",
  error: "获取失败",
};

function sourceStatusLabel(status) {
  return sourceStatusLabels[String(status || "missing")] || "状态未记录";
}

function userFacingNotices(items, tone) {
  return (items || []).map(() => `<li class="${tone}">${tone === "error" ? "部分必要数据尚未准备好，请稍后重试。" : "部分数据暂未获取，分析会按现有数据继续。"}</li>`).join("");
}

function activeView() {
  return document.querySelector(".view.active")?.id?.replace("view-", "") || "overview";
}

function updateGlobalRefreshControl(view = activeView()) {
  const button = $("#refresh-all");
  const isHistory = view === "history";
  const label = isHistory ? "刷新分析任务状态" : "刷新美股和 A 股行情并重新载入数据";
  button.title = label;
  button.setAttribute("aria-label", label);
}

function showView(view) {
  if (view !== "history") stopAnalysisProgressPolling();
  if (view !== "conversation") stopConversationPolling();
  document.querySelectorAll(".view").forEach((node) => node.classList.toggle("active", node.id === `view-${view}`));
  document.querySelectorAll("[data-view]").forEach((node) => node.classList.toggle("active", node.dataset.view === view));
  updateGlobalRefreshControl(view);
  if (view === "portfolio") loadMarket();
  if (view === "trends") renderTrendPanorama();
  if (view === "history") renderHistory();
  if (view === "studio") renderLiveAnalyses();
  if (view === "conversation") loadConversations();
  if (view === "instrument" && state.instrument) renderInstrumentProfile();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function conversationStatusLabel(status, archived = false) {
  const label = ({ idle: "准备就绪", running: "正在回答", cancelling: "正在取消", completed: "已完成", failed: "回答失败", cancelled: "已取消" })[status] || "未选择";
  return archived ? `已归档 · ${label}` : label;
}

function stopConversationPolling() {
  if (conversationPollTimer) clearInterval(conversationPollTimer);
  conversationPollTimer = null;
}

function renderConversationList() {
  const root = $("#conversation-list");
  if (!root) return;
  document.querySelectorAll("[data-conversation-filter]").forEach((button) => button.classList.toggle("active", button.dataset.conversationFilter === state.conversationFilter));
  if (!state.conversations.length) {
    root.innerHTML = `<p class="empty-state compact">${state.conversationFilter === "archived" ? "还没有归档问答。" : "还没有问答记录。"}</p>`;
    return;
  }
  root.innerHTML = state.conversations.map((item) => `<button class="conversation-row ${state.conversation?.id === item.id ? "selected" : ""}" data-conversation-id="${escapeHtml(item.id)}" type="button"><b>${escapeHtml(item.title || "新的投资问答")}</b><span>${conversationStatusLabel(item.status, item.archived)} · ${item.message_count || 0} 条消息${item.attempt_count ? ` · 第 ${item.attempt_count} 次尝试` : ""}</span></button>`).join("");
  root.querySelectorAll("[data-conversation-id]").forEach((button) => button.addEventListener("click", () => selectConversation(button.dataset.conversationId)));
}

function renderConversation() {
  const record = state.conversation;
  const title = $("#conversation-title");
  const status = $("#conversation-status");
  const messages = $("#conversation-messages");
  const input = $("#conversation-input");
  const send = $("#conversation-form button[type=submit]");
  const cancel = $("#cancel-conversation");
  const headActions = $("#conversation-head-actions");
  if (!title || !status || !messages || !input || !send || !cancel) return;
  title.textContent = record?.title || "选择一个会话";
  const clientStatus = state.conversationClientState === "submitting" ? "提交中…" : conversationStatusLabel(record?.status, record?.archived);
  const connectionNote = state.conversationClientState === "connection_lost" ? " · 状态刷新中断，正在重试" : "";
  status.textContent = `${clientStatus}${connectionNote}`;
  status.className = `status-badge ${record?.status || ""} ${state.conversationClientState === "connection_lost" ? "connection-lost" : ""}`;
  if (headActions) {
    const busy = record?.status === "running" || record?.status === "cancelling" || state.conversationClientState === "submitting";
    const retryable = ["failed", "cancelled"].includes(record?.status);
    if (!record) headActions.innerHTML = "";
    else if (record.archived) headActions.innerHTML = `<button class="outline-button compact" id="restore-conversation" type="button">恢复会话</button>`;
    else if (busy) headActions.innerHTML = "";
    else headActions.innerHTML = `${retryable ? `<button class="outline-button compact" id="retry-conversation" type="button">重新提交</button><button class="outline-button compact" id="edit-conversation" type="button">编辑后提问</button>` : ""}<button class="outline-button compact" id="archive-conversation" type="button">归档</button>`;
    $("#archive-conversation")?.addEventListener("click", archiveConversation);
    $("#restore-conversation")?.addEventListener("click", restoreConversation);
    $("#retry-conversation")?.addEventListener("click", retryConversation);
    $("#edit-conversation")?.addEventListener("click", editConversation);
  }
  if (!record) {
    messages.innerHTML = `<p class="empty-state">从左侧新建会话，开始询问一只股票、一个投资假设或一份已有报告。</p>`;
  } else if (!(record.messages || []).length) {
    messages.innerHTML = `<p class="empty-state">会话已创建。你可以先问：当前组合最需要验证什么？</p>`;
  } else {
    messages.innerHTML = record.messages.map((message) => {
      const content = String(message.content || "");
      const conflict = message.role === "assistant" && /^潜在冲突/.test(content.trim());
      const unverified = message.role === "assistant" && message.metadata?.verified === false;
      const badge = unverified ? `<em class="conversation-message-badge ${conflict ? "conflict" : ""}">${conflict ? "潜在冲突 · 待验证" : "未验证"}</em>` : "";
      return `<div class="conversation-message ${message.role === "user" ? "user" : "assistant"} ${conflict ? "conflict" : ""}"><span>${message.role === "user" ? "你" : "Codex"}</span>${badge}<p>${escapeHtml(content).replace(/\n/g, "<br />")}</p></div>`;
    }).join("");
    messages.scrollTop = messages.scrollHeight;
  }
  const busy = record?.status === "running" || record?.status === "cancelling";
  const readOnly = !record || record.archived;
  input.disabled = readOnly || busy || state.conversationClientState === "submitting";
  send.disabled = readOnly || busy || state.conversationClientState === "submitting";
  cancel.disabled = !record || record.archived || !busy || state.conversationClientState === "submitting";
  if (record?.error) {
    const failureTime = record.failed_at ? ` · ${escapeHtml(record.failed_at)}` : "";
    messages.insertAdjacentHTML("beforeend", `<p class="conversation-error"><b>回答失败</b>${failureTime}<br />${escapeHtml(record.error)}</p>`);
  } else if (record?.status === "cancelled") {
    messages.insertAdjacentHTML("beforeend", `<p class="conversation-cancelled">本次回答已取消；没有追加回答内容，可以重新提交。</p>`);
  }
  if (state.conversationClientState === "submitting" || busy) {
    const loadingText = record?.status === "cancelling" ? "正在取消…" : state.conversationClientState === "submitting" ? "提交中…" : "正在回答…";
    messages.insertAdjacentHTML("beforeend", `<div class="conversation-loading" aria-live="polite"><span class="loading-dots">•••</span>${loadingText}</div>`);
  }
  renderConversationList();
}

async function loadConversations() {
  try {
    const archived = state.conversationFilter === "archived";
    const result = await api(`/api/conversations?archived=${archived ? "true" : "false"}`);
    state.conversations = result.items || [];
    if (state.conversation && !state.conversations.some((item) => item.id === state.conversation.id)) {
      stopConversationPolling();
      state.conversation = null;
      state.conversationClientState = "idle";
    }
    renderConversationList();
    renderConversation();
    if (!archived && state.conversation && ["running", "cancelling"].includes(state.conversation.status)) startConversationPolling();
    if (!archived && !state.conversation) {
      const active = state.conversations.find((item) => ["running", "cancelling"].includes(item.status));
      if (active) await selectConversation(active.id);
    }
  } catch (error) { toast(userFacingError(error, "问答记录暂时无法读取，请稍后重试")); }
}

async function selectConversation(conversationId) {
  stopConversationPolling();
  state.conversationClientState = "idle";
  state.conversationPollingErrorShown = false;
  try {
    const result = await api(`/api/conversations/${encodeURIComponent(conversationId)}`);
    state.conversation = result.conversation;
    renderConversation();
    if (state.conversation.status === "running" || state.conversation.status === "cancelling") startConversationPolling();
  } catch (error) { toast(userFacingError(error, "会话暂时无法打开，请稍后重试")); }
}

async function createConversation() {
  try {
    state.conversationFilter = "active";
    const result = await api("/api/conversations", { method: "POST", body: JSON.stringify({ title: "新的投资问答" }) });
    state.conversation = result.conversation;
    await loadConversations();
    renderConversation();
    $("#conversation-input")?.focus();
  } catch (error) { toast(userFacingError(error, "新建问答暂时失败，请稍后重试")); }
}

function startConversationPolling() {
  stopConversationPolling();
  if (!state.conversation || state.conversation.archived) return;
  state.conversationClientState = "polling";
  let pollInFlight = false;
  conversationPollTimer = setInterval(async () => {
    if (!state.conversation) return;
    if (pollInFlight) return;
    pollInFlight = true;
    try {
      const result = await api(`/api/conversations/${encodeURIComponent(state.conversation.id)}`);
      state.conversation = result.conversation;
      state.conversationClientState = "polling";
      state.conversationPollingErrorShown = false;
      renderConversation();
      if (!["running", "cancelling"].includes(state.conversation.status)) { stopConversationPolling(); state.conversationClientState = "idle"; await loadConversations(); }
    } catch (error) {
      state.conversationClientState = "connection_lost";
      renderConversation();
      if (!state.conversationPollingErrorShown) {
        state.conversationPollingErrorShown = true;
        toast(userFacingError(error, "问答状态刷新中断，正在自动重试"));
      }
    } finally { pollInFlight = false; }
  }, 900);
}

async function sendConversationMessage(event) {
  event.preventDefault();
  if (!state.conversation || state.conversation.archived || ["running", "cancelling"].includes(state.conversation.status) || state.conversationClientState === "submitting") return;
  const input = $("#conversation-input");
  const content = input.value.trim();
  if (!content) return;
  const model = state.auth?.credentials?.model || "gpt-5.6-terra";
  input.value = "";
  state.conversationClientState = "submitting";
  renderConversation();
  try {
    const result = await api(`/api/conversations/${encodeURIComponent(state.conversation.id)}/messages`, { method: "POST", body: JSON.stringify({ content, model }) });
    state.conversation = result.conversation;
    state.conversationClientState = "polling";
    renderConversation();
    startConversationPolling();
  } catch (error) { input.value = content; state.conversationClientState = "idle"; renderConversation(); toast(userFacingError(error, "问题暂时无法发送，请稍后重试")); }
}

async function cancelConversation() {
  if (!state.conversation || state.conversation.archived || !["running"].includes(state.conversation.status)) return;
  try {
    const result = await api(`/api/conversations/${encodeURIComponent(state.conversation.id)}/cancel`, { method: "POST", body: "{}" });
    state.conversation = result.conversation;
    renderConversation();
    startConversationPolling();
  } catch (error) { toast(userFacingError(error, "取消问答暂时失败，请稍后重试")); }
}

function latestConversationQuestion() {
  return [...(state.conversation?.messages || [])].reverse().find((message) => message.role === "user")?.content || "";
}

async function retryConversation() {
  if (!state.conversation || state.conversation.archived || !["failed", "cancelled"].includes(state.conversation.status)) return;
  const model = state.auth?.credentials?.model || state.conversation.model || "gpt-5.6-terra";
  state.conversationClientState = "submitting";
  renderConversation();
  try {
    const result = await api(`/api/conversations/${encodeURIComponent(state.conversation.id)}/retry`, { method: "POST", body: JSON.stringify({ model }) });
    state.conversation = result.conversation;
    state.conversationClientState = "polling";
    renderConversation();
    startConversationPolling();
  } catch (error) { state.conversationClientState = "idle"; renderConversation(); toast(userFacingError(error, "重新提交暂时失败，请稍后重试")); }
}

function editConversation() {
  if (!state.conversation || state.conversation.archived || !["failed", "cancelled"].includes(state.conversation.status)) return;
  const input = $("#conversation-input");
  if (!input) return;
  input.value = latestConversationQuestion();
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}

async function archiveConversation() {
  if (!state.conversation || state.conversation.archived || ["running", "cancelling"].includes(state.conversation.status)) return;
  try {
    const result = await api(`/api/conversations/${encodeURIComponent(state.conversation.id)}/archive`, { method: "POST", body: "{}" });
    state.conversation = result.conversation;
    if (state.conversationFilter === "active") {
      state.conversation = null;
      await loadConversations();
    } else renderConversation();
  } catch (error) { toast(userFacingError(error, "归档会话暂时失败，请稍后重试")); }
}

async function restoreConversation() {
  if (!state.conversation?.archived) return;
  try {
    const result = await api(`/api/conversations/${encodeURIComponent(state.conversation.id)}/restore`, { method: "POST", body: "{}" });
    state.conversation = result.conversation;
    if (state.conversationFilter === "archived") {
      state.conversation = null;
      await loadConversations();
    } else renderConversation();
  } catch (error) { toast(userFacingError(error, "恢复会话暂时失败，请稍后重试")); }
}

async function switchConversationFilter(filter) {
  if (!["active", "archived"].includes(filter) || state.conversationFilter === filter) return;
  stopConversationPolling();
  state.conversationFilter = filter;
  state.conversation = null;
  state.conversationClientState = "idle";
  await loadConversations();
}

function renderStatus() {
  const target = $("#codex-status");
  const ready = state.health?.codex_found;
  target.textContent = ready ? "Codex 已就绪" : "未检测到 Codex";
  target.className = `codex-status ${ready ? "ready" : "missing"}`;
  $("#workspace-label").textContent = state.health?.workspace || "本机工作区不可用";
  $("#workspace-path").textContent = state.health?.workspace || "—";
  renderOpenBBStatus(state.health?.openbb);
}

function renderOpenBBStatus(status) {
  const root = $("#openbb-service");
  if (!root) return;
  if (!status) {
    root.innerHTML = `<article class="openbb-card loading"><p class="kicker">OPENBB LOCAL API</p><h2>正在检测本机 OpenBB…</h2></article>`;
    return;
  }
  const config = status.config || {};
  const running = status.state === "running";
  const action = running
    ? status.can_stop ? `<button id="openbb-toggle" class="outline-button">停止 API</button>` : `<button class="outline-button" disabled>由外部进程运行</button>`
    : `<button id="openbb-toggle" class="primary-button" ${status.can_start ? "" : "disabled"}>启动 API</button>`;
  const compatibilityNote = config.startup_mode === "compatibility-no-lifespan" ? "当前以兼容模式启动，跳过会因本机证书失败的 CFTC 初始化钩子。" : "";
  const message = running
    ? `${escapeHtml(status.api_title || "OpenBB Platform API")}${status.api_version ? ` · ${escapeHtml(status.api_version)}` : ""}`
    : status.runtime_ready ? "API 未常驻；可按需启动，停止后不影响已保存的行情快照。" : "当前未找到可用的行情扩展环境。";
  root.innerHTML = `<article class="openbb-card ${escapeHtml(status.state)}"><div class="openbb-card-head"><div><p class="kicker">OPENBB LOCAL API</p><h2>${escapeHtml(status.label || "检测中")}</h2></div><span class="service-state ${escapeHtml(status.state)}">${running ? "RUNNING" : status.state === "stopped" ? "READY" : "MISSING"}</span></div><p>${message}</p><div class="openbb-config"><span>地址：<code>${escapeHtml(config.url || "—")}</code></span><span>运行时：<code>${escapeHtml(config.python || "—")}</code></span></div><div class="openbb-actions">${action}<button id="openbb-refresh" class="outline-button">刷新状态 ↻</button></div><small>${running && !status.managed ? "检测到外部启动的 API；为保护其他任务，网页不会提供停止操作。" : `${compatibilityNote} 启动日志会保存在本机 logs/openbb-api.log。`}</small></article>`;
  $("#openbb-toggle")?.addEventListener("click", () => toggleOpenBB(running));
  $("#openbb-refresh")?.addEventListener("click", refreshOpenBB);
}

async function refreshOpenBB() {
  try {
    const status = await api("/api/openbb/status");
    state.health = { ...(state.health || {}), openbb: status };
    renderOpenBBStatus(status);
  } catch (error) { toast(userFacingError(error, "行情服务状态暂时无法检查，请稍后重试")); }
}

async function toggleOpenBB(running) {
  const button = $("#openbb-toggle");
  if (button) { button.disabled = true; button.textContent = running ? "正在停止…" : "正在启动…"; }
  try {
    const result = await api(running ? "/api/openbb/stop" : "/api/openbb/start", { method: "POST", body: "{}" });
    state.health = { ...(state.health || {}), openbb: result.openbb };
    renderOpenBBStatus(result.openbb);
    toast(running ? "OpenBB API 已停止" : "OpenBB API 已启动并通过本机健康检查");
  } catch (error) {
    toast(userFacingError(error, "行情服务操作未完成，请稍后重试"));
    await refreshOpenBB();
  }
}

function renderOverview() {
  const markets = state.dashboard?.markets || {};
  $("#market-pulse").innerHTML = ["us", "a-share"].map((market) => {
    const item = markets[market] || {};
    const value = item.market_value ? `${market === "a-share" ? "¥" : "$"}${number(item.market_value)}` : "尚未录入";
    return `<article class="pulse-card ${market === "us" ? "us" : ""}"><div class="pulse-top"><span>${marketLabel[market].toUpperCase()} PORTFOLIO</span><span>LOCAL</span></div><h2>${value}</h2><p>真实持仓估值（由最近保存的价格计算）</p><div class="stat-line"><span>${item.positions || 0} 个持仓</span><span>${item.watchlist_count || 0} 个观察标的</span></div></article>`;
  }).join("");
  renderMarketSnapshot("#us-index-strip", "us", markets.us?.last_quote_refresh);
  renderMarketSnapshot("#index-strip", "a-share", markets["a-share"]?.last_quote_refresh);
  renderMacroBoard(state.dashboard?.macro_context);
  renderTrendMonitor(state.trendMonitor);
  document.querySelectorAll("[data-refresh-market]").forEach((button) => button.addEventListener("click", () => refreshMarketQuotes(button.dataset.refreshMarket)));
  renderAnalysisRows($("#overview-analyses"), state.analyses.filter((record) => record.status === "completed").slice(0, 5), false);
}

const macroGroupLabels = { liquidity: "流动性", risk: "风险偏好", "cross-market": "跨市场" };
const macroStatusLabels = { valid: "当前", stale: "旧缓存 / 过期", missing: "数据缺失" };

function renderMacroBoard(snapshot) {
  const root = $("#macro-board");
  if (!root) return;
  const indicators = snapshot?.indicators || {};
  const groups = ["liquidity", "risk", "cross-market"];
  const cards = groups.map((group) => {
    const items = Object.values(indicators).filter((item) => item.group === group);
    return `<section class="macro-group"><div class="macro-group-head"><p class="kicker">${macroGroupLabels[group].toUpperCase()}</p><h3>${macroGroupLabels[group]}</h3></div><div class="macro-card-grid">${items.map((item) => {
      const change = item.change_pct === null || item.change_pct === undefined ? item.change : item.change_pct;
      const isSpread = item.key === "us10y2y";
      const status = item.status || "missing";
      const direction = Number(change) > 0 ? "up" : Number(change) < 0 ? "down" : "flat";
      const staleNote = status === "stale" ? "；本次刷新失败，沿用上一份有效值" : status === "missing" ? "；暂无可用数据" : "";
      return `<article class="macro-card ${status}"><div class="macro-card-top"><span>${escapeHtml(item.label || item.key)}</span><em class="macro-status ${status}">${macroStatusLabels[status] || status}</em></div><div class="macro-value-row"><b>${item.value === null || item.value === undefined ? "—" : number(item.value)}</b><small>${escapeHtml(item.unit || "")}</small>${item.value !== null && Number.isFinite(Number(change)) ? `<em class="${direction}">${isSpread ? `${Number(change) >= 0 ? "+" : ""}${number(change)}` : signedPercent(change)}</em>` : ""}</div>${isSpread && Number(item.value) < 0 ? `<span class="macro-inverted">倒挂</span>` : ""}<small class="macro-meta">${escapeHtml(item.as_of || "日期未记录")} · ${escapeHtml(providerLabel(item.provider))}${staleNote}</small></article>`;
    }).join("")}</div></section>`;
  }).join("");
  const headline = snapshot?.headline?.text || "宏观数据尚未刷新";
  const refreshed = snapshot?.refreshed_at || "尚未刷新";
  root.innerHTML = `<div class="macro-board-head"><div><p class="kicker">MACRO TEMPERATURE</p><h2>宏观温度板</h2><p class="macro-headline">${escapeHtml(headline)}</p><small>缓存时间：${escapeHtml(refreshed)} · 页面加载不会自动联网</small></div><button id="refresh-macro" class="outline-button" data-refresh-macro>刷新宏观数据 ↻</button></div>${cards || `<p class="macro-empty">暂无宏观缓存；点击刷新按钮获取八项指标。</p>`}`;
  $("#refresh-macro")?.addEventListener("click", refreshMacroContext);
}

async function refreshMacroContext() {
  const button = $("#refresh-macro");
  if (button) { button.disabled = true; button.textContent = "正在刷新…"; }
  try {
    const result = await api("/api/macro/refresh", { method: "POST", body: "{}" });
    state.dashboard = { ...(state.dashboard || {}), macro_context: result.macro_context };
    renderMacroBoard(result.macro_context);
    toast("宏观温度板已刷新并保存本机数据");
  } catch (error) {
    toast(userFacingError(error, "宏观数据暂时无法刷新，请稍后重试"));
  } finally {
    if (button) button.disabled = false;
  }
}

const trendSignalLabels = { YES: "趋势偏强", NEUTRAL: "缓冲观察", NO: "风险收缩" };
const trendActionLabels = { BUY_HOLD: "强势持有", REBOUND: "反弹观察", HOLD_WATCH: "持有观察", DEFENSIVE_WATCH: "防守观察", REDUCE: "考虑收缩", SELL_DEFENSIVE: "防守状态" };

function trendChartPath(points, key, width, height, padding, min, max) {
  return points.map((point, index) => {
    const x = padding.left + (index / Math.max(points.length - 1, 1)) * (width - padding.left - padding.right);
    const value = Number(point[key]);
    const y = padding.top + ((max - value) / Math.max(max - min, 0.01)) * (height - padding.top - padding.bottom);
    return `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
}

function renderTrendChart(item) {
  const points = item.chart || [];
  if (points.length < 2) return `<div class="trend-chart-empty">当前标的暂时没有足够的历史曲线。</div>`;
  const width = 760;
  const height = 330;
  const padding = { top: 22, right: 64, bottom: 40, left: 58 };
  const values = points.flatMap((point) => [point.close, point.ma20, point.ma60, point.upper, point.lower].map(Number)).filter(Number.isFinite);
  if (!values.length) return `<div class="trend-chart-empty">当前标的暂时没有可绘制的历史价格。</div>`;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = Math.max(max - min, 0.01);
  const xAt = (index) => padding.left + (index / Math.max(points.length - 1, 1)) * (width - padding.left - padding.right);
  const yAt = (value) => padding.top + ((max - Number(value)) / range) * (height - padding.top - padding.bottom);
  const path = (key) => trendChartPath(points, key, width, height, padding, min, max);
  const latest = points[points.length - 1];
  const latestX = xAt(points.length - 1);
  const latestY = yAt(latest.close);
  const tickCount = 5;
  const yTicks = Array.from({ length: tickCount }, (_, index) => {
    const value = max - (range * index / (tickCount - 1));
    const y = yAt(value);
    return `<line class="trend-chart-grid-line" x1="${padding.left}" y1="${y.toFixed(1)}" x2="${(width - padding.right).toFixed(1)}" y2="${y.toFixed(1)}"/><text class="trend-chart-axis-label y" x="${padding.left - 10}" y="${(y + 3).toFixed(1)}" text-anchor="end">${escapeHtml(number(value))}</text>`;
  }).join("");
  const xTickIndexes = [...new Set([0, Math.floor((points.length - 1) / 3), Math.floor((points.length - 1) * 2 / 3), points.length - 1])];
  const xTicks = xTickIndexes.map((index) => {
    const point = points[index];
    const timestamp = Number(point.timestamp);
    const storedDate = point.date || point.as_of || point.trading_date;
    const date = storedDate
      ? String(storedDate).slice(0, 10)
      : Number.isFinite(timestamp) ? new Date(timestamp * 1000).toISOString().slice(0, 10) : `第${index + 1}日`;
    return `<line class="trend-chart-grid-line vertical" x1="${xAt(index).toFixed(1)}" y1="${padding.top}" x2="${xAt(index).toFixed(1)}" y2="${height - padding.bottom}"/><text class="trend-chart-axis-label x" x="${xAt(index).toFixed(1)}" y="${height - 14}" text-anchor="middle">${escapeHtml(date)}</text>`;
  }).join("");
  const bandPoints = `${points.map((point, index) => `${xAt(index).toFixed(1)},${yAt(point.upper).toFixed(1)}`).join(" ")} ${points.slice().reverse().map((point, reverseIndex) => { const index = points.length - 1 - reverseIndex; return `${xAt(index).toFixed(1)},${yAt(point.lower).toFixed(1)}`; }).join(" ")}`;
  const labelWidth = 94;
  const labelX = Math.min(latestX + 10, width - labelWidth - 6);
  const labelY = Math.max(padding.top + 14, Math.min(latestY - 8, height - padding.bottom - 8));
  return `<div class="trend-chart-wrap"><svg class="trend-chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(item.symbol)} 价格、MA20、MA60 和 ATR 缓冲边界趋势图"><g class="trend-chart-grid">${yTicks}${xTicks}</g><path class="trend-chart-band" d="M${bandPoints.replace(/ /, " L")} Z"/><path class="trend-chart-bound" d="${path("upper")}"/><path class="trend-chart-bound" d="${path("lower")}"/><path class="trend-chart-line ma60" d="${path("ma60")}"/><path class="trend-chart-line ma20" d="${path("ma20")}"/><path class="trend-chart-line close" d="${path("close")}"/><line class="trend-chart-latest-line" x1="${latestX.toFixed(1)}" y1="${padding.top}" x2="${latestX.toFixed(1)}" y2="${height - padding.bottom}"/><circle class="trend-chart-dot" cx="${latestX.toFixed(1)}" cy="${latestY.toFixed(1)}" r="4.5"/><g class="trend-chart-latest-label" transform="translate(${labelX.toFixed(1)} ${labelY.toFixed(1)})"><rect width="${labelWidth}" height="22" rx="2"/><text x="8" y="15">最新 ${escapeHtml(number(latest.close))}</text></g></svg><div class="trend-chart-axis"><span>近 ${points.length} 个交易日</span><b>ATR20 ${number(item.atr20)}</b></div></div>`;
}

function closeTrendDetail() {
  const root = $("#trend-detail-root");
  if (!root) return;
  root.innerHTML = "";
  document.body.style.overflow = "";
  state.trendSymbol = null;
  trendDetailReturnFocus?.focus();
  trendDetailReturnFocus = null;
}

function openTrendDetail(symbol) {
  const item = (state.trendMonitor?.records || []).find((record) => record.symbol === symbol);
  if (!item) return;
  trendDetailReturnFocus = document.activeElement;
  state.trendSymbol = symbol;
  const aboveMa60 = Number(item.price) >= Number(item.ma60);
  $("#trend-detail-root").innerHTML = `<div class="trend-detail-backdrop" data-close-trend-detail><aside class="trend-detail-panel" role="dialog" aria-modal="true" aria-labelledby="trend-detail-title" tabindex="-1"><button class="trend-detail-close" type="button" data-close-trend-detail aria-label="关闭趋势详情">×</button><p class="kicker">TREND DETAIL / ${escapeHtml(item.symbol)}</p><h2 id="trend-detail-title">${escapeHtml(item.name || item.symbol)}</h2><div class="trend-detail-status"><b>${trendSignalLabels[item.signal] || "观察"}</b><span>${trendActionLabels[item.actionSignal] || "纪律观察"}</span></div><div class="trend-detail-price"><strong>${number(item.price)}</strong><span class="${Number(item.changePct) > 0 ? "up" : Number(item.changePct) < 0 ? "down" : "flat"}">${signedPercent(item.changePct)} 日变动</span></div><div class="trend-chart-panel"><div class="trend-chart-title"><b>价格趋势与规则边界</b><span>价格 · MA20 · MA60 · ATR 缓冲区</span></div>${renderTrendChart(item)}<div class="trend-chart-legend"><span class="close">价格</span><span class="ma20">MA20</span><span class="ma60">MA60</span><span class="bound">ATR 缓冲边界</span></div></div><div class="trend-detail-grid"><div><span>MA20</span><b>${number(item.ma20)}</b></div><div><span>MA60</span><b>${number(item.ma60)}</b></div><div><span>ATR20</span><b>${number(item.atr20)}</b></div><div><span>缓冲带</span><b>±${number(item.buffer)}</b></div><div><span>MA20 偏离</span><b>${signedPercent(item.deviationPct)}</b></div><div><span>信号持续</span><b>${item.durationDays || 0} 个交易日</b></div></div><div class="trend-detail-reading"><h3>当前信号依据</h3><p>现价 <b>${number(item.price)}</b> ${item.signal === "YES" ? "高于" : item.signal === "NO" ? "低于" : "位于"} MA20 ${item.signal === "NEUTRAL" ? "缓冲区内" : `与缓冲边界的距离为 ${signedPercent(item.deviationPct)}`}。</p><p>现价位于 MA60 <b>${aboveMa60 ? "上方" : "下方"}</b>，因此当前被归类为“${trendActionLabels[item.actionSignal] || "纪律观察"}”。这只是规则化观察，不是交易指令。</p></div></aside></div>`;
  document.body.style.overflow = "hidden";
  const panel = $("#trend-detail-root .trend-detail-panel");
  panel?.focus();
  $("#trend-detail-root").querySelectorAll("[data-close-trend-detail]").forEach((node) => node.addEventListener("click", (event) => {
    if (event.target === node || event.target.dataset.closeTrendDetail !== undefined) closeTrendDetail();
  }));
}

function renderTrendMonitor(snapshot) {
  const root = $("#trend-monitor");
  if (!root) return;
  const records = snapshot?.records || [];
  const summary = snapshot?.summary || {};
  const core = records.filter((item) => item.isCore);
  const positions = records.filter((item) => item.source === "position");
  const watchlist = records.filter((item) => item.source === "watchlist");
  const generated = snapshot?.generatedAt ? new Date(snapshot.generatedAt).toLocaleString("zh-CN", { hour12: false }) : "尚未刷新";
  const summaryCards = [
    ["YES", summary.yes || 0, "趋势偏强"],
    ["NEUTRAL", summary.neutral || 0, "缓冲观察"],
    ["NO", summary.no || 0, "风险收缩"]
  ].map(([signal, value, label]) => `<article class="trend-summary-card ${signal.toLowerCase()}"><span>${label}</span><b>${value}</b><small>共 ${summary.total || 0} 个有效标的</small></article>`).join("");
  const card = (item) => `<button class="trend-card ${String(item.signal || "NEUTRAL").toLowerCase()}" type="button" data-trend-symbol="${escapeHtml(item.symbol)}"><div class="trend-card-head"><div><b>${escapeHtml(item.symbol)}</b><span>${escapeHtml(item.name || item.symbol)}</span></div><em>${trendSignalLabels[item.signal] || "观察"}</em></div><div class="trend-price"><b>${number(item.price)}</b><span class="${Number(item.changePct) > 0 ? "up" : Number(item.changePct) < 0 ? "down" : "flat"}">${signedPercent(item.changePct)}</span></div><dl><div><dt>MA20 偏离</dt><dd>${signedPercent(item.deviationPct)}</dd></div><div><dt>趋势强度</dt><dd>${item.trendScore ?? "—"}</dd></div><div><dt>持续</dt><dd>${item.durationDays || 0} 日</dd></div></dl><small>${trendActionLabels[item.actionSignal] || "纪律观察"} · MA60 ${Number(item.price) >= Number(item.ma60) ? "上方" : "下方"}</small><span class="trend-card-hint">点击查看价格曲线 →</span></button>`;
  const failures = snapshot?.failures || [];
  root.innerHTML = `<div class="trend-monitor-head"><div><p class="kicker">RULE-BASED TREND MONITOR</p><h2>趋势纪律板</h2><p>MA20 + ATR 缓冲判断短期状态，MA60 只作慢趋势确认；规则确定、可复核，不参与交易执行。</p><small>来源：Yahoo Finance 日线 · 缓存时间：${escapeHtml(generated)}</small></div><div class="trend-monitor-actions"><button id="open-trend-panorama" class="quiet-button" type="button">进入趋势全景 →</button><button id="refresh-trend" class="outline-button" type="button">刷新趋势数据 ↻</button></div></div>${records.length ? `<div class="trend-summary">${summaryCards}</div><section class="trend-group"><div class="trend-group-head"><h3>核心资产</h3><span>${summary.coreYes || 0} / ${summary.coreTotal || 0} 偏强</span></div><div class="trend-grid">${core.map(card).join("")}</div></section>${positions.length ? `<section class="trend-group"><div class="trend-group-head"><h3>我的持仓</h3><span>${positions.length} 个有效标的</span></div><div class="trend-grid personal">${positions.map(card).join("")}</div></section>` : ""}${watchlist.length ? `<section class="trend-group"><div class="trend-group-head"><h3>我的观察池</h3><span>${watchlist.length} 个有效标的</span></div><div class="trend-grid personal">${watchlist.map(card).join("")}</div></section>` : ""}${failures.length ? `<p class="trend-failures">${failures.length} 个标的暂未取得完整日线，不影响其他结果。</p>` : ""}` : `<div class="trend-empty"><div><h3>趋势缓存尚未建立</h3><p>点击刷新后，将计算核心资产及你当前美股持仓、观察池的趋势状态。</p></div></div>`}`;
  $("#open-trend-panorama")?.addEventListener("click", () => showView("trends"));
  $("#refresh-trend")?.addEventListener("click", refreshTrendMonitor);
  root.querySelectorAll("[data-trend-symbol]").forEach((card) => card.addEventListener("click", () => openTrendDetail(card.dataset.trendSymbol)));
}

function renderTrendPanorama() {
  const root = $("#trend-panorama");
  if (!root) return;
  const snapshot = state.trendMonitor || {};
  const records = snapshot.records || [];
  const filtered = state.trendFilter === "ALL"
    ? records
    : records.filter((item) => item.signal === state.trendFilter);
  const generated = snapshot.generatedAt
    ? new Date(snapshot.generatedAt).toLocaleString("zh-CN", { hour12: false })
    : "尚未刷新";
  const filters = [["ALL", "全部"], ["YES", "趋势偏强"], ["NEUTRAL", "缓冲观察"], ["NO", "风险收缩"]]
    .map(([value, label]) => `<button class="trend-filter ${state.trendFilter === value ? "active" : ""}" role="tab" aria-selected="${state.trendFilter === value}" data-trend-filter="${value}">${label}<b>${value === "ALL" ? records.length : records.filter((item) => item.signal === value).length}</b></button>`)
    .join("");
  const rows = filtered.map((item) => `<button class="trend-panorama-row ${String(item.signal || "NEUTRAL").toLowerCase()}" type="button" data-trend-symbol="${escapeHtml(item.symbol)}"><div class="trend-panorama-symbol"><b>${escapeHtml(item.symbol)}</b><span>${escapeHtml(item.name || item.symbol)}</span></div><span class="trend-panorama-source">${item.isCore ? "核心资产" : item.source === "position" ? "我的持仓" : "我的观察池"}</span><span class="trend-panorama-signal">${trendSignalLabels[item.signal] || "观察"}</span><strong>${number(item.price)}</strong><span class="${Number(item.changePct) > 0 ? "up" : Number(item.changePct) < 0 ? "down" : "flat"}">${signedPercent(item.changePct)}</span><span>MA20 ${signedPercent(item.deviationPct)}</span><span>持续 ${item.durationDays || 0} 日</span><span>${trendActionLabels[item.actionSignal] || "纪律观察"}</span></button>`).join("");
  root.innerHTML = `<div class="page-heading"><div><p class="kicker">TREND PANORAMA / FULL UNIVERSE</p><h1>趋势<em>全景</em></h1></div><p class="lead">查看本次趋势刷新得到的完整标的列表，并按规则状态筛选。趋势信号仅用于纪律观察，不作为交易执行指令。</p></div><div class="trend-panorama-toolbar"><div class="trend-filters" role="tablist" aria-label="趋势状态筛选">${filters}</div><div class="trend-panorama-meta">来源：${escapeHtml(snapshot.provider || "Yahoo Finance") } · 缓存时间：${escapeHtml(generated)} · ${records.length} 个有效标的</div></div>${records.length ? `<div class="trend-panorama-table"><div class="trend-panorama-header"><span>标的</span><span>范围</span><span>状态</span><span>价格</span><span>日变动</span><span>MA20</span><span>持续</span><span>纪律动作</span></div>${rows || `<p class="trend-empty">当前筛选条件下没有标的。</p>`}</div>` : `<div class="trend-empty"><h3>趋势缓存尚未建立</h3><p>返回首页点击“刷新趋势数据”，再进入趋势全景查看列表。</p></div>`}`;
  root.querySelectorAll("[data-trend-filter]").forEach((button) => button.addEventListener("click", () => {
    state.trendFilter = button.dataset.trendFilter;
    renderTrendPanorama();
  }));
  root.querySelectorAll("[data-trend-symbol]").forEach((row) => row.addEventListener("click", () => openTrendDetail(row.dataset.trendSymbol)));
}

window.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && state.trendSymbol) closeTrendDetail();
});

async function refreshTrendMonitor() {
  const button = $("#refresh-trend");
  if (button) { button.disabled = true; button.textContent = "正在计算…"; }
  try {
    const result = await api("/api/trend-monitor/refresh", { method: "POST", body: "{}" });
    state.trendMonitor = result.trend_monitor;
    renderTrendMonitor(state.trendMonitor);
    if (activeView() === "trends") renderTrendPanorama();
    toast("趋势纪律板已刷新并保存到个人工作区");
  } catch (error) {
    toast(userFacingError(error, "趋势数据暂时无法刷新，请稍后重试"));
  } finally {
    if (button && document.body.contains(button)) button.disabled = false;
  }
}

function renderMarketSnapshot(root, market, refresh) {
  const isAshare = market === "a-share";
  const marketName = isAshare ? "A-SHARE" : "US MARKET";
  const title = isAshare ? "今日盘面" : "美股隔夜盘面";
  const refreshLabel = isAshare ? "刷新盘面" : "刷新美股盘面";
  const indexes = refresh?.indexes || {};
  const indexItems = Object.entries(indexes);
  const fallbackNote = (refresh?.fallbacks || []).length
    ? `<details class="source-fallback"><summary>部分数据源暂不可用，已自动切换备用来源，当前行情可正常使用 <span>查看详情</span></summary><ul>${fallbackItems(refresh).map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></details>`
    : "";
  $(root).innerHTML = indexItems.length
    ? `<div class="index-strip-head"><div><p class="kicker">${marketName} SNAPSHOT</p><h2>${title}</h2></div><div class="snapshot-actions"><span>来源：${escapeHtml(providerLabel(refresh.provider))} · ${escapeHtml(refresh.fetched_at || "—")}</span>${fallbackNote}<button class="snapshot-refresh" data-refresh-market="${market}">${refreshLabel} <b>↻</b></button></div></div><div class="index-grid">${indexItems.map(([name, item]) => {
        const change = Number(item.change_pct);
        const direction = change > 0 ? "up" : change < 0 ? "down" : "flat";
        return `<article class="index-card"><span>${escapeHtml(name)}</span><b>${number(item.close)}</b><em class="${direction}">${signedPercent(change)}</em></article>`;
      }).join("")}</div>`
    : `<div class="index-empty"><div><p class="kicker">${marketName} SNAPSHOT</p><h2>${title}尚未刷新</h2><p>${isAshare ? "点击刷新按钮，或直接开始 A 股收盘复盘；开始前会更新指数与持仓行情。" : "点击刷新按钮，或生成美股晨报；系统会保存标普、纳斯达克与道琼斯的盘面数据。"}</p></div><button class="outline-button" data-refresh-market="${market}">${refreshLabel}</button></div>`;
}

function renderAnalysisRows(root, records, selectable) {
  if (!records.length) { root.innerHTML = `<div class="analysis-row"><div class="analysis-meta">尚无记录</div><div class="analysis-title">第一次分析会从这里开始</div><span class="status-badge">准备就绪</span></div>`; return; }
  root.innerHTML = records.map((record) => {
    const directFile = record.status === "completed" && !selectable;
    const tag = directFile ? "a" : "button";
    const fileAttributes = directFile ? `href="/reports/${encodeURIComponent(record.id)}" target="_blank" rel="noopener"` : "";
    return `<${tag} class="analysis-row ${state.selectedAnalysis === record.id ? "selected" : ""}" data-analysis-id="${escapeHtml(record.id)}" ${fileAttributes}><div class="analysis-meta">${marketLabel[record.market] || record.market}<br />${escapeHtml(record.created_at || "")}</div><div class="analysis-copy"><div class="analysis-title">${escapeHtml(analysisTitle(record))}</div><div class="analysis-note">${escapeHtml(analysisStatusDetail(record))}</div></div><span class="status-badge ${escapeHtml(record.status)}">${statusLabel[record.status] || record.status}</span></${tag}>`;
  }).join("");
  root.querySelectorAll("[data-analysis-id]").forEach((button) => button.addEventListener("click", () => {
    if (selectable) showAnalysis(button.dataset.analysisId);
  }));
}

const positionMoneyFields = new Set(["cost", "close", "market_value"]);

function positionInputDisplayValue(value, key, market) {
  if (value === null || value === undefined || value === "") return "";
  if ((typeof value === "number" && !Number.isFinite(value)) || ["NaN", "Infinity", "-Infinity"].includes(String(value).trim())) return "";
  if (market !== "us" || !positionMoneyFields.has(key)) return String(value);
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric.toFixed(2) : String(value);
}

function collectPositionFieldValue(input, storedValue) {
  if (input.dataset.preserveRaw === "true" && input.dataset.userEdited !== "true") return storedValue ?? input.dataset.originalValue ?? "";
  return input.value.trim();
}

function positionRow(item, index) {
  const columns = [["symbol", "代码"], ["name", "名称"], ["quantity", "数量"], ["cost", "成本"], ["close", "最新价"], ["market_value", "市值"]];
  const currency = state.market === "us" ? "$" : "¥";
  const planState = item.intraday_plan ? "已设置" : "未设置";
  return `<tr data-index="${index}">${columns.map(([key, label]) => {
    const loadingQuote = key === "close" && item.quote_loading;
    const rawValue = item[key] ?? "";
    const displayValue = positionInputDisplayValue(rawValue, key, state.market);
    const preserveRaw = state.market === "us" && positionMoneyFields.has(key) && rawValue !== "" && rawValue !== null && rawValue !== undefined;
    const rawAttributes = preserveRaw ? ` data-preserve-raw="true" data-original-value="${escapeHtml(rawValue)}"` : "";
    const input = `<input aria-label="${label}" data-field="${key}" value="${escapeHtml(displayValue)}"${rawAttributes}${loadingQuote ? " disabled placeholder=\"正在获取…\"" : ""} />`;
    return positionMoneyFields.has(key) ? `<td class="money-cell"><span class="currency-prefix" aria-hidden="true">${currency}</span>${input}</td>` : `<td>${input}</td>`;
  }).join("")}<td class="position-actions"><button class="profile-link" data-open-instrument="${escapeHtml(item.symbol || "")}" title="打开标的档案">档案 ↗</button><button class="remove-button" data-remove-position="${index}" title="删除持仓">×</button></td></tr><tr class="position-plan-row"><td colspan="7"><details><summary>盘中纪律 / 收盘前验证 <span class="position-plan-state ${item.intraday_plan ? "configured" : "missing"}">${planState}</span></summary><label><textarea aria-label="盘中纪律 / 收盘前验证" data-position-plan-index="${index}" placeholder="例如：跌至研究区只观察；收回某价位并确认量能后再复核">${escapeHtml(item.intraday_plan || "")}</textarea><small>这是你维护的决策条件，会按每次盘中分析当时的记录使用；系统不会从历史报告猜测或覆盖它。</small></label></details></td></tr>`;
}

function watchCard(item, index) {
  const marketTag = state.market === "a-share" ? "A 股" : "US";
  const quote = Number(item.close);
  const hasQuote = item.close !== "" && item.close !== null && item.close !== undefined && Number.isFinite(quote);
  const change = Number(item.change_pct);
  const currency = state.market === "us" ? "$" : "¥";
  const quoteSummary = hasQuote
    ? `<div class="watch-quote"><span>最新价</span><b>${currency}${number(quote)}</b>${Number.isFinite(change) ? `<em class="${change >= 0 ? "up" : "down"}">${signedPercent(change)}</em>` : ""}<small>${escapeHtml(providerLabel(item.quote_provider))} · ${escapeHtml(item.quote_asof || "时间未记录")}</small></div>`
    : `<div class="watch-quote missing"><span>尚未获取报价</span><small>点击“刷新${marketLabel[state.market]}盘面”后同步观察池</small></div>`;
  return `<article class="watch-card" data-watch-index="${index}"><header class="watch-card-header"><div class="watch-identity"><input class="watch-name-input" aria-label="股票名称" data-watch-field="name" value="${escapeHtml(item.name || "未命名标的")}" /><button class="profile-link" data-open-instrument="${escapeHtml(item.symbol || "")}" title="打开标的档案">打开档案 <span>↗</span></button></div><div class="watch-card-tools"><label class="watch-symbol-chip"><span>${marketTag}</span><input aria-label="证券代码" data-watch-field="symbol" value="${escapeHtml(item.symbol || "代码")}" /></label><button class="remove-button watch-remove-button" data-remove-watch="${index}" title="移出观察池" aria-label="移出观察池">移出观察池</button></div></header>${quoteSummary}<label>研究假设<textarea data-watch-field="thesis">${escapeHtml(item.thesis || "")}</textarea></label><label>首笔 / 触发条件<input data-watch-field="entry_condition" value="${escapeHtml(item.entry_condition || "")}" /></label><label>暂停 / 重审条件<input data-watch-field="pause_condition" value="${escapeHtml(item.pause_condition || "")}" /></label><label>状态<input data-watch-field="status" value="${escapeHtml(item.status || "watch")}" /></label></article>`;
}

function transactionRow(item) {
  const isBuy = item.side === "buy";
  const direction = isBuy ? "买入" : "卖出";
  const realized = Number(item.realized_pnl);
  const realizedText = Number.isFinite(realized) ? `已实现 ${realized >= 0 ? "+" : ""}${number(realized)}` : "更新持仓成本";
  const reverseAction = item.can_reverse ? `<button class="transaction-reverse" data-reverse-transaction="${escapeHtml(item.id)}">删除并恢复持仓</button>` : "";
  return `<article class="transaction-row ${isBuy ? "buy" : "sell"}"><div class="transaction-side">${direction}</div><div><b>${escapeHtml(item.name || item.symbol || "未命名标的")}</b><span>${escapeHtml(item.symbol || "—")} · ${escapeHtml(item.traded_at || item.recorded_at || "—")}</span></div><div class="transaction-numbers"><b>${number(item.quantity)} × ${number(item.price)}</b><span>${escapeHtml(realizedText)}${item.note ? ` · ${escapeHtml(item.note)}` : ""}</span>${reverseAction}</div></article>`;
}

async function loadMarket() {
  try {
    state.marketData = await api(`/api/market?market=${encodeURIComponent(state.market)}`);
    renderMarketEditor();
  } catch (error) { toast(userFacingError(error, "组合数据暂时无法读取，请稍后重试")); }
}

function renderMarketEditor() {
  const positions = state.marketData?.positions || [];
  const watchlist = state.marketData?.watchlist || [];
  const refresh = state.marketData?.last_quote_refresh;
  $("#position-count").textContent = `${positions.length} 项`;
  const currencyLabel = state.market === "us" ? "美元" : "元";
  document.querySelectorAll("[data-money-heading]").forEach((heading) => { heading.textContent = `${heading.dataset.moneyHeading === "market_value" ? "市值" : heading.dataset.moneyHeading === "close" ? "最新价" : "成本"}（${currencyLabel}）`; });
  const fallbackNote = refresh?.fallbacks?.length ? " · 部分来源已自动切换" : "";
  $("#market-updated").textContent = refresh ? `${marketLabel[state.market]} · 行情来源：${providerLabel(refresh.provider)} · ${refresh.fetched_at} · ${Object.keys(refresh.indexes || {}).length} 个指数${fallbackNote}` : `${marketLabel[state.market]} · 仅保存到本机文件工作区`;
  $("#watch-heading").textContent = `${marketLabel[state.market]}观察池与条件`;
  $("#watch-help").textContent = `${marketLabel[state.market]}观察池只记录未持有但持续研究的标的；变更会自动保存并进入该市场的晨报和复盘。`;
  $("#position-editor").innerHTML = positions.length ? positions.map(positionRow).join("") : `<tr><td colspan="7">尚无持仓。点击“新增持仓”开始维护。</td></tr>`;
  $("#watch-editor").innerHTML = watchlist.length ? watchlist.map(watchCard).join("") : `<article class="watch-card"><h3>观察池为空</h3><p>添加你想持续跟踪、但尚未持有的标的及其条件。</p></article>`;
  const trades = state.marketData?.recent_transactions || [];
  $("#transaction-feed").innerHTML = trades.length ? trades.map(transactionRow).join("") : `<div class="transaction-empty">尚无交易流水。记录第一笔买卖后，系统会自动同步真实持仓数量与成本。</div>`;
  document.querySelectorAll("[data-reverse-transaction]").forEach((button) => button.addEventListener("click", () => reverseTransaction(button.dataset.reverseTransaction)));
  document.querySelectorAll("[data-remove-position]").forEach((button) => button.addEventListener("click", () => {
    const removed = state.marketData.positions.splice(Number(button.dataset.removePosition), 1)[0];
    renderMarketEditor();
    void saveMarket({ successMessage: `${removed?.name || removed?.symbol || "持仓"} 已从真实持仓删除` });
  }));
  document.querySelectorAll("[data-remove-watch]").forEach((button) => button.addEventListener("click", () => {
    const removed = state.marketData.watchlist.splice(Number(button.dataset.removeWatch), 1)[0];
    renderMarketEditor();
    void saveMarket({ successMessage: `${removed?.name || removed?.symbol || "标的"} 已从观察池删除` });
  }));
  document.querySelectorAll("[data-open-instrument]").forEach((button) => button.addEventListener("click", () => {
    const symbol = String(button.dataset.openInstrument || "").trim();
    if (symbol) void openInstrument(state.market, symbol);
  }));
  document.querySelectorAll("#position-editor [data-field], #position-editor [data-position-plan-index], #watch-editor [data-watch-field]").forEach((input) => {
    input.addEventListener("input", () => { if (input.dataset.preserveRaw === "true") input.dataset.userEdited = "true"; });
    input.addEventListener("change", () => { void saveMarket({ silent: true, refresh: false }); });
  });
}

function collectMarketEditor() {
  const positions = [...document.querySelectorAll("#position-editor tr[data-index]")].map((row, index) => {
    const { quote_loading, quote_error, ...stored } = state.marketData?.positions?.[index] || {};
    return { ...stored, ...Object.fromEntries([...row.querySelectorAll("[data-field]")].map((input) => [input.dataset.field, collectPositionFieldValue(input, stored[input.dataset.field])])), intraday_plan: document.querySelector(`[data-position-plan-index="${index}"]`)?.value.trim() || "" };
  }).filter((item) => item.symbol || item.name);
  const watchlist = [...document.querySelectorAll(".watch-card[data-watch-index]")].map((card, index) => ({ ...(state.marketData?.watchlist?.[index] || {}), ...Object.fromEntries([...card.querySelectorAll("[data-watch-field]")].map((input) => [input.dataset.watchField, input.value.trim()]) ) })).filter((item) => item.symbol || item.name);
  return { positions, watchlist };
}

function saveMarket({ successMessage = "已自动保存到本机工作区", silent = false, refresh = true } = {}) {
  const market = state.market;
  const data = collectMarketEditor();
  const save = async () => {
    try {
      await api("/api/market", { method: "POST", body: JSON.stringify({ market, ...data }) });
      if (state.market === market) state.marketData = { market, ...data };
      if (!silent) toast(successMessage);
      if (refresh) {
        await loadAll();
        if (state.market === market) await loadMarket();
      }
      return true;
    } catch (error) { toast(userFacingError(error, "组合变更暂时无法保存，请稍后重试")); return false; }
  };
  const pending = marketSaveQueue.catch(() => undefined).then(save);
  marketSaveQueue = pending.catch(() => undefined);
  return pending;
}

async function refreshMarketQuotes(market, { reload = true, notify = true } = {}) {
  const controls = [...document.querySelectorAll(`[data-refresh-market="${market}"]`)];
  controls.forEach((button) => { button.disabled = true; if (button.classList.contains("snapshot-refresh")) button.innerHTML = "正在刷新 <b>↻</b>"; });
  try {
    const result = await api("/api/market/refresh-quotes", { method: "POST", body: JSON.stringify({ market }) });
    const indexCount = Object.keys(result.snapshot?.indexes || {}).length;
    const failures = result.snapshot?.errors?.length || 0;
    const instruments = Number(result.quoted_instruments || 0);
    if (notify) toast(`${marketLabel[market]}行情已刷新：${indexCount} 个指数，${instruments} 个持仓/观察标的${failures ? `，${failures} 项待复核` : ""}`);
    if (reload) {
      await loadAll();
      if (state.market === market) await loadMarket();
    }
    return { market, result };
  } catch (error) {
    if (notify) toast(userFacingError(error, `${marketLabel[market]}行情暂时无法刷新，请稍后重试`));
    return { market, error };
  }
  finally { controls.forEach((button) => { button.disabled = false; }); }
}

async function refreshAllMarketQuotes() {
  const button = $("#refresh-all");
  button.disabled = true;
  button.textContent = "…";
  try {
    const outcomes = await Promise.all(["us", "a-share"].map((market) => refreshMarketQuotes(market, { reload: false, notify: false })));
    const refreshed = outcomes.filter((item) => item?.result);
    const failed = outcomes.filter((item) => item?.error);
    await loadAll();
    if ($("#view-portfolio").classList.contains("active")) await loadMarket();
    toast(failed.length
      ? `已刷新 ${refreshed.map((item) => marketLabel[item.market]).join("、") || "部分市场"}；${failed.map((item) => marketLabel[item.market]).join("、")}待重试`
      : "美股和 A 股行情已刷新");
  } finally {
    button.disabled = false;
    button.textContent = "↻";
  }
}

async function refreshAnalysisStatus() {
  const button = $("#refresh-all");
  button.disabled = true;
  button.textContent = "…";
  try {
    await loadAll();
    if (state.selectedAnalysis) await showAnalysis(state.selectedAnalysis);
    toast("分析任务状态已刷新");
  } finally {
    button.disabled = false;
    button.textContent = "↻";
  }
}

function refreshGlobalControl() {
  return activeView() === "history" ? refreshAnalysisStatus() : refreshAllMarketQuotes();
}

function updateAnalysisForm() {
  const type = $("#analysis-type").value;
  const isResearch = type === "research";
  const isIntraday = type === "intraday";
  const isCloseReview = type === "close-review";
  document.querySelectorAll("[data-analysis-input]").forEach((node) => {
    node.hidden = node.dataset.analysisInput === "close-review-network" ? !isCloseReview : !isResearch;
  });
  const market = $("#analysis-market").value;
  const modeSelect = $("#research-mode");
  [...modeSelect.options].forEach((option) => { option.disabled = option.dataset.aShareOnly === "true" && market !== "a-share"; });
  if (modeSelect.selectedOptions[0]?.disabled) modeSelect.value = "deep";
  modeSelect.disabled = !isResearch;
  const mode = researchModes[modeSelect.value] || researchModes.deep;
  $("#analysis-target").required = isResearch;
  $("#analysis-target").disabled = !isResearch;
  $("#analysis-notes").disabled = !isResearch;
  $("#analysis-target-label").textContent = mode.targetLabel;
  const targetPlaceholder = typeof mode.targetPlaceholder === "object"
    ? mode.targetPlaceholder[market] || mode.targetPlaceholder["a-share"]
    : mode.targetPlaceholder;
  $("#analysis-target").placeholder = targetPlaceholder;
  $("#search-analysis-target").hidden = !mode.searchable;
  $("#analysis-target-help").textContent = mode.searchable ? "可按股票名称或代码搜索，选中后自动填写。" : "请填写行业、主题或产业链方向；该模式不需要选择单只股票。";
  $("#research-mode-note").textContent = mode.summary;
  const copy = isResearch
    ? "填写目标与特别关注点后，系统会记录本次使用的组合与观察池数据。"
    : type === "close-review"
      ? `确认后会更新 ${marketLabel[market]}收盘行情，并记录当时的持仓、观察池和指数数据后开始复盘。${$("#close-review-network").checked ? " 已启用联网补充，外部资料不会替换这些数据。" : ""}`
      : isIntraday
        ? "确认后会更新当前盘中行情，并记录当时的持仓、观察池和指数数据；Codex 只核验会改变纪律的异动、公告、新闻与行业驱动。"
      : "晨报会记录当时的持仓、成本、观察池及研究条件；本机 Codex 会联网获取行情、新闻、公告与财报日历，并保存来源。";
  const label = isResearch ? "开始深度研究" : type === "intraday" ? "刷新行情并开始盘中分析" : type === "close-review" ? "刷新行情并开始复盘" : "联网生成晨报";
  $("#analysis-form-note").innerHTML = `<span>◎</span> ${copy}`;
  $("#analysis-submit-label").textContent = label;
}

function closeModal() { $("#modal-root").innerHTML = ""; }

function openModal(content) {
  $("#modal-root").innerHTML = `<div class="modal-backdrop" data-close-modal><section class="modal-card" role="dialog" aria-modal="true">${content}</section></div>`;
  $("[data-close-modal]").addEventListener("click", (event) => { if (event.target.dataset.closeModal !== undefined) closeModal(); });
  $("[data-modal-cancel]")?.addEventListener("click", closeModal);
}

function instrumentSearchCopy(market, mode) {
  const source = market === "a-share"
    ? "按股票名称、拼音或六码代码搜索。结果来自公开证券目录。"
    : "按公司名称或代码搜索。结果来自公开证券目录。";
  if (mode === "research") return `${source} 选中后会填入本次深度研究，不会修改组合或观察池。`;
  if (mode === "position") return `${source} 选中后会带入真实持仓编辑行；请再填写数量和成本，字段修改后自动保存。`;
  if (mode === "transaction") return `${source} 选中后会带回当前交易表单，保留已经填写的数量、价格和备注。`;
  return `${source} 选中后会立即加入并保存至当前观察池。`;
}

function isExistingInstrument(symbol) {
  const normalized = String(symbol || "").trim().toUpperCase();
  const inWatchlist = (state.marketData?.watchlist || []).some((item) => String(item.symbol || "").trim().toUpperCase() === normalized);
  const inPositions = (state.marketData?.positions || []).some((item) => String(item.symbol || "").trim().toUpperCase() === normalized);
  return { inWatchlist, inPositions };
}

async function addWatchInstrument(item) {
  const existing = isExistingInstrument(item.symbol);
  if (existing.inPositions) { toast(`${item.symbol} 已在真实持仓中，不能重复加入观察池`); return; }
  if (existing.inWatchlist) { toast(`${item.symbol} 已在当前观察池中`); return; }
  state.marketData.watchlist.push({ symbol: item.symbol, name: item.name, thesis: "", entry_condition: "", pause_condition: "", status: "watch" });
  closeModal();
  renderMarketEditor();
  await saveMarket({ successMessage: `${item.name} 已加入并保存至${marketLabel[state.market]}观察池` });
}

async function addPositionInstrument(item) {
  const existing = isExistingInstrument(item.symbol);
  if (existing.inPositions) { toast(`${item.symbol} 已在真实持仓中`); return; }
  closeModal();
  const position = { symbol: item.symbol, name: item.name, quantity: "", cost: "", close: "", market_value: "", intraday_plan: "", quote_loading: true };
  state.marketData.positions.push(position);
  renderMarketEditor();
  try {
    const result = await api(`/api/instruments/${encodeURIComponent(state.market)}/${encodeURIComponent(item.symbol)}/quote`);
    const quote = result.quote || {};
    position.close = quote.close ?? "";
    position.quote_asof = quote.as_of || "";
    position.quote_provider = quote.provider || "";
    position.name = item.name || result.name || item.symbol;
    delete position.quote_loading;
    renderMarketEditor();
    document.querySelector(`#position-editor tr[data-index="${state.marketData.positions.length - 1}"] [data-field="quantity"]`)?.focus();
    toast(`已带入 ${position.name}（${item.symbol}）及最新价 ${number(position.close)}；请填写数量和成本`);
  } catch (error) {
    delete position.quote_loading;
    position.quote_error = true;
    renderMarketEditor();
    document.querySelector(`#position-editor tr[data-index="${state.marketData.positions.length - 1}"] [data-field="quantity"]`)?.focus();
    toast(`已带入 ${item.name}（${item.symbol}），但最新价暂未获取；你可以手动填写`);
  }
}

function selectResearchInstrument(item) {
  $("#analysis-target").value = `${item.symbol} / ${item.name}`;
  closeModal();
  toast(`已选择 ${item.name}（${item.symbol}）作为研究标的`);
}

async function selectTransactionInstrument(item, transactionDraft = {}) {
  const draft = { ...transactionDraft, existing_symbol: "", symbol: item.symbol, name: item.name };
  showTransactionModal(draft);
  const form = $("#transaction-form");
  const price = form?.elements.price;
  if (!price || Number(price.value) > 0) return;
  price.placeholder = "正在获取最新价…";
  try {
    const result = await api(`/api/instruments/${encodeURIComponent(state.market)}/${encodeURIComponent(item.symbol)}/quote`);
    const latest = Number(result.quote?.close);
    if (Number.isFinite(latest) && latest > 0) {
      price.value = String(latest);
      toast(`已带入 ${item.name}（${item.symbol}）及最新价 ${number(latest)}`);
    }
  } catch (error) {
    price.placeholder = "最新价暂未获取，可手动填写";
    toast(`已带入 ${item.name}（${item.symbol}），但最新价暂未获取；你可以手动填写`);
  }
}

async function selectInstrument(mode, item, context = {}) {
  if (mode === "research") selectResearchInstrument(item);
  else if (mode === "position") await addPositionInstrument(item);
  else if (mode === "transaction") selectTransactionInstrument(item, context.transactionDraft);
  else await addWatchInstrument(item);
}

function renderInstrumentResults(results, provider, mode, context = {}) {
  const target = $("#instrument-search-results");
  if (!results.length) {
    target.innerHTML = `<div class="instrument-search-empty">没有找到匹配标的。可尝试完整名称、代码，或改为手动填写。</div>`;
    return;
  }
  const action = mode === "research" ? "选择为研究标的" : mode === "position" ? "选择一个标的填入真实持仓" : mode === "transaction" ? "选择一个标的带回交易表单" : "选择一个标的加入观察池";
  target.innerHTML = `<p class="instrument-search-source">${escapeHtml(provider)} · ${action}</p>${results.map((item) => `<button type="button" class="instrument-result" data-instrument-symbol="${escapeHtml(item.symbol)}" data-instrument-name="${escapeHtml(item.name)}"><span><b>${escapeHtml(item.name)}</b><small>${escapeHtml(item.exchange || "—")}</small></span><code>${escapeHtml(item.symbol)}</code><i>${mode === "research" ? "→" : "+"}</i></button>`).join("")}`;
  target.querySelectorAll("[data-instrument-symbol]").forEach((button) => button.addEventListener("click", () => { void selectInstrument(mode, { symbol: button.dataset.instrumentSymbol, name: button.dataset.instrumentName }, context); }));
}

async function submitInstrumentSearch(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const term = form.elements.query.value.trim();
  if (!term) { toast("请输入股票名称或代码"); return; }
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  submit.textContent = "搜索中…";
  $("#instrument-search-results").innerHTML = `<div class="instrument-search-empty">正在查询本地配置的数据源…</div>`;
  try {
    const market = form.dataset.market || state.market;
    const mode = form.dataset.mode || "watch";
    const result = await api(`/api/instruments/search?market=${encodeURIComponent(market)}&q=${encodeURIComponent(term)}`);
    const source = result.fallback ? "主证券目录暂不可用，已自动切换备用目录" : `来自${providerLabel(result.provider)}`;
    renderInstrumentResults(result.results || [], source, mode, state.instrumentSearch || {});
  } catch (error) {
    $("#instrument-search-results").innerHTML = `<div class="instrument-search-empty error">证券目录暂时无法查询。你仍可手动填写。</div>`;
  } finally {
    submit.disabled = false;
    submit.textContent = "搜索";
  }
}

function showManualInstrumentForm(mode, market, context = {}) {
  const action = mode === "research" ? "设为研究标的" : mode === "position" ? "填入真实持仓" : mode === "transaction" ? "带回交易表单" : "加入编辑区";
  $("#instrument-search-body").innerHTML = `<form id="manual-instrument-form" class="modal-form"><label>代码<input name="symbol" required placeholder="${market === "a-share" ? "例如：601398" : "例如：AAPL"}" /></label><label>名称<input name="name" required placeholder="例如：工商银行 / Apple Inc." /></label><p class="modal-footnote full">手动录入不会校验证券代码；请确认市场和代码正确。</p><div class="modal-actions"><button type="button" class="outline-button" id="back-to-search">返回搜索</button><button class="primary-button" type="submit">${action}</button></div></form>`;
  $("#back-to-search").addEventListener("click", () => showInstrumentSearchModal({ mode, market, transactionDraft: context.transactionDraft }));
  $("#manual-instrument-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    selectInstrument(mode, { symbol: String(data.symbol).trim().toUpperCase(), name: String(data.name).trim() }, context);
  });
}

function showInstrumentSearchModal({ mode = "watch", market = state.market, transactionDraft = null } = {}) {
  const marketName = marketLabel[market];
  const title = mode === "research" ? `选择${marketName}研究标的` : mode === "position" ? `新增${marketName}真实持仓` : mode === "transaction" ? `查询${marketName}交易标的` : `添加${marketName}观察标的`;
  const placeholder = market === "a-share" ? "例如：工商银行、GSYH、601398" : "例如：Apple、AAPL";
  state.instrumentSearch = { mode, market, transactionDraft };
  openModal(`<div class="modal-head"><p class="kicker">INSTRUMENT LOOKUP</p><h2>${title}</h2><p>${instrumentSearchCopy(market, mode)}</p></div><div id="instrument-search-body"><form id="instrument-search-form" class="instrument-search-form" data-mode="${mode}" data-market="${market}"><input name="query" autocomplete="off" autofocus placeholder="${placeholder}" /><button class="primary-button" type="submit">搜索</button></form><div id="instrument-search-results" class="instrument-search-results"><div class="instrument-search-empty">输入名称或代码开始搜索。</div></div><div class="modal-actions"><button type="button" class="outline-button" id="manual-instrument">手动填写</button><button type="button" class="outline-button" data-modal-cancel>取消</button></div></div>`);
  $("#instrument-search-form").addEventListener("submit", submitInstrumentSearch);
  $("#manual-instrument").addEventListener("click", () => showManualInstrumentForm(mode, market, state.instrumentSearch || {}));
  $("#instrument-search-form").elements.query.focus();
}

function showTransactionModal(draft = {}) {
  const existing = state.marketData?.positions || [];
  const selectedExisting = String(draft.existing_symbol || "").trim().toUpperCase();
  const options = existing.map((position) => {
    const symbol = String(position.symbol || "").trim().toUpperCase();
    return `<option value="${escapeHtml(position.symbol || "")}" data-name="${escapeHtml(position.name || "")}"${symbol === selectedExisting ? " selected" : ""}>${escapeHtml(position.symbol || "")} · ${escapeHtml(position.name || "")}</option>`;
  }).join("");
  const isAShare = state.market === "a-share";
  const quantityMin = isAShare ? "100" : "1";
  const quantityStep = isAShare ? "100" : "1";
  const quantityHelp = isAShare ? "A 股每笔按 100 股起、100 股递增" : "美股按整股记录";
  const priceStep = isAShare ? "0.001" : "0.01";
  openModal(`<div class="modal-head"><p class="kicker">TRADE JOURNAL</p><h2>记录一笔真实交易</h2><p>写入不可覆盖的本机流水，并自动更新当前持仓。卖出会记录已实现盈亏。</p></div><form id="transaction-form" class="modal-form"><label>方向<select name="side"><option value="buy"${draft.side === "buy" || !draft.side ? " selected" : ""}>买入</option><option value="sell"${draft.side === "sell" ? " selected" : ""}>卖出</option></select></label><label>市场<input value="${marketLabel[state.market]}" disabled /></label><label class="full">已有持仓（可选）<select id="transaction-existing" name="existing_symbol"><option value="">手动填写新标的</option>${options}</select><small>选择已有持仓会带入最近保存的价格；选择“手动填写”后可直接输入，或点击下方“查询标的”。</small></label><label>代码<span class="input-with-action"><input name="symbol" required value="${escapeHtml(draft.symbol || "")}" placeholder="例如：601398 / AAPL" /><button id="search-transaction-instrument" class="outline-button compact" type="button">查询标的</button></span></label><label>名称<input name="name" value="${escapeHtml(draft.name || "")}" placeholder="例如：工商银行" /></label><label>成交数量<input name="quantity" type="number" min="${quantityMin}" step="${quantityStep}" value="${escapeHtml(draft.quantity || "")}" placeholder="${quantityMin}" required /><small>${quantityHelp}</small></label><label>成交价<input name="price" type="number" min="${priceStep}" step="${priceStep}" value="${escapeHtml(draft.price || "")}" placeholder="选择标的后自动带入" required /><small>取最近保存的行情价格，可手动修改。</small></label><label>手续费<input name="fees" type="number" min="0" step="0.01" value="${escapeHtml(draft.fees ?? "0")}" /></label><label>成交时间<input name="traded_at" type="datetime-local" value="${escapeHtml(draft.traded_at || localDateTime())}" /></label><label class="full">备注<input name="note" value="${escapeHtml(draft.note || "")}" placeholder="例如：按既定首笔条件买入" /></label><div class="modal-actions"><button type="button" class="outline-button" data-modal-cancel>取消</button><button class="primary-button" type="submit">写入交易流水</button></div></form>`);
  const fillLatestPrice = (symbol) => {
    const normalized = String(symbol || "").trim().toUpperCase();
    if (!normalized) return;
    const snapshotQuote = state.marketData?.last_quote_refresh?.quotes?.[normalized];
    const position = existing.find((item) => String(item.symbol || "").trim().toUpperCase() === normalized);
    const watch = (state.marketData?.watchlist || []).find((item) => String(item.symbol || "").trim().toUpperCase() === normalized);
    const latest = Number(snapshotQuote?.close ?? position?.close ?? watch?.close);
    if (Number.isFinite(latest) && latest > 0) $("#transaction-form").elements.price.value = String(latest);
  };
  $("#transaction-existing").addEventListener("change", (event) => {
    const option = event.target.selectedOptions[0];
    const form = $("#transaction-form");
    if (!option?.value) {
      form.elements.symbol.value = "";
      form.elements.name.value = "";
      form.elements.symbol.focus();
      return;
    }
    form.elements.symbol.value = option.value;
    form.elements.name.value = option.dataset.name || "";
    fillLatestPrice(option.value);
  });
  $("#search-transaction-instrument").addEventListener("click", () => {
    const transactionDraft = Object.fromEntries(new FormData($("#transaction-form")).entries());
    showInstrumentSearchModal({ mode: "transaction", market: state.market, transactionDraft });
  });
  $("#transaction-form").elements.symbol.addEventListener("change", (event) => fillLatestPrice(event.target.value));
  $("#transaction-form").addEventListener("submit", submitTransaction);
}

async function submitTransaction(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form));
  delete payload.existing_symbol;
  payload.market = state.market;
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const result = await api("/api/transactions", { method: "POST", body: JSON.stringify(payload) });
    closeModal();
    toast(`${result.trade.side === "buy" ? "买入" : "卖出"}已记入本机交易流水，真实持仓已同步`);
    await loadAll();
    await loadMarket();
  } catch (error) {
    toast(userFacingError(error, "交易记录暂时无法保存，请检查填写内容后重试"));
    submit.disabled = false;
  }
}

async function reverseTransaction(id) {
  const trade = (state.marketData?.recent_transactions || []).find((item) => item.id === id);
  if (!trade) return;
  const direction = trade.side === "buy" ? "买入" : "卖出";
  const confirmed = window.confirm(`确定删除这笔“${direction} ${trade.name || trade.symbol} ${number(trade.quantity)}”的流水吗？\n\n系统会把该标的真实持仓恢复到这笔交易前的数量与成本。仅可处理该标的最新一笔流水；原始内容会保留在本机删除审计记录中。`);
  if (!confirmed) return;
  const button = document.querySelector(`[data-reverse-transaction="${CSS.escape(id)}"]`);
  if (button) { button.disabled = true; button.textContent = "正在恢复…"; }
  try {
    const result = await api(`/api/transactions/${encodeURIComponent(id)}`, { method: "DELETE" });
    const quantity = result.restored_position?.quantity ?? 0;
    toast(`流水已删除，真实持仓已恢复为 ${number(quantity)} 股`);
    await loadMarket();
  } catch (error) {
    if (button) { button.disabled = false; button.textContent = "删除并恢复持仓"; }
    toast(userFacingError(error, "这笔交易暂时无法撤销，请稍后重试"));
  }
}

function preflightFacts(preflight, analysisType) {
  const quote = preflight.quote_refresh;
  const refreshText = preflight.live_market_research
    ? "由晨报联网获取；页面行情仅供参考"
    : preflight.quotes_refreshed
    ? `已更新：${escapeHtml(providerLabel(quote?.provider))} · ${escapeHtml(quote?.fetched_at || "—")}；确认后使用这份数据`
    : preflight.refresh_before_freeze
    ? "确认后会先更新行情，再开始分析"
    : quote ? `使用最近保存的行情：${escapeHtml(providerLabel(quote.provider))} · ${escapeHtml(quote.fetched_at || "—")}` : "使用当前组合；尚无已保存的行情数据";
  const notices = userFacingNotices(preflight.errors, "error") + userFacingNotices(preflight.warnings, "warning");
  const price = (item) => item.close === undefined || item.close === null ? "—" : number(item.close);
  const change = (item) => Number.isFinite(Number(item.change_pct)) ? `<em class="${Number(item.change_pct) >= 0 ? "up" : "down"}">${signedPercent(item.change_pct)}</em>` : "";
  const instruments = (items, kind) => items.length ? items.map((item) => `<li><div><b>${escapeHtml(item.name || item.symbol || "—")}</b><span>${escapeHtml(item.symbol || "—")}${kind === "position" ? ` · ${number(item.quantity)} 份` : ""}</span></div><div class="preflight-price"><b>${price(item)}</b>${change(item)}</div></li>`).join("") : `<li class="empty">无</li>`;
  const indexes = (preflight.preview?.indexes || []).length ? preflight.preview.indexes.map((item) => `<li><div><b>${escapeHtml(item.name || "—")}</b><span>${escapeHtml(providerLabel(item.provider || quote?.provider))}</span></div><div class="preflight-price"><b>${price(item)}</b>${change(item)}</div></li>`).join("") : `<li class="empty">尚无已保存指数快照</li>`;
  const detailsLabel = preflight.live_market_research ? "查看网页已保存行情（仅供界面参考）" : preflight.quotes_refreshed ? "查看刚刚获取、将用于分析的行情明细" : preflight.refresh_before_freeze ? "查看当前已保存行情（确认后会再更新）" : "查看本次分析使用的行情明细";
  const detailState = preflight.live_market_research ? " · 晨报会自行联网获取并记录来源" : preflight.quotes_refreshed ? " · 确认后不再重复抓取" : preflight.refresh_before_freeze ? " · 开始前会再次获取" : "";
  const detail = `<details class="preflight-details"><summary>${detailsLabel}<span>展开</span></summary><div class="preflight-detail-note">来源：${escapeHtml(providerLabel(quote?.provider))} · 抓取时间：${escapeHtml(quote?.fetched_at || "—")}${detailState}</div><div class="preflight-detail-grid"><section><h3>大盘指数</h3><ul>${indexes}</ul></section><section><h3>真实持仓</h3><ul>${instruments(preflight.preview?.positions || [], "position")}</ul></section><section><h3>观察池</h3><ul>${instruments(preflight.preview?.watchlist || [], "watch")}</ul></section></div></details>`;
  const sessionNotice = analysisType === "intraday" && preflight.market_session?.notice ? `<p class="preflight-session-note">${escapeHtml(preflight.market_session.notice)}</p>` : "";
  return `<div class="preflight-grid"><div><span>真实持仓</span><b>${preflight.positions_count} 项</b></div><div><span>观察池</span><b>${preflight.watchlist_count} 项</b></div><div><span>行情处理</span><b>${refreshText}</b></div><div><span>分析服务</span><b>${preflight.codex_found ? "本机 Codex 已就绪" : "未检测到 Codex；分析会暂时停留在待处理"}</b></div></div>${sessionNotice}${detail}${notices ? `<ul class="preflight-notices">${notices}</ul>` : ""}`;
}

function showPreflight(payload, preflight) {
  const blocked = !preflight.can_start;
  const frozenNote = payload.analysis_type === "research" ? "本次会使用当前组合、观察池和网页行情；Codex 会联网补齐公司公开资料，并把外部来源保存到本次分析记录。不会修改持仓或交易流水。" : payload.analysis_type === "morning" ? "本次会使用当时的持仓、成本、观察池和研究条件。Codex 会联网获取行情、指数、新闻、公告与财报日历，并保存来源；这些资料不会改写组合事实。不会修改持仓。" : payload.analysis_type === "intraday" ? "本次会使用刚更新的盘中行情、持仓和观察池数据。Codex 只核验解释异动所需的公告、新闻和行业资料；不会修改价格、持仓、成本或观察条件。" : payload.network_supplement ? "本次会使用刚更新的收盘行情、持仓、观察池和指数数据。Codex 可联网补充公告、新闻和行业资料并记录来源；不会修改持仓、成本、价格、市值或指数。" : preflight.quotes_refreshed ? "这份行情刚刚由网页获取，确认后会原样用于本次分析；不会再次抓取或改写它。" : preflight.refresh_before_freeze ? "确认后会先获取最新行情，再开始本次分析；不会修改持仓或交易流水。" : "确认后会使用当前组合数据开始本次分析；不会修改持仓或交易流水。";
 const mode = payload.analysis_type === "research" ? researchModes[payload.research_mode] : null;
  const visibleTypeLabel = payload.analysis_type === "research" ? researchModeLabel({ ...payload, research_mode_label: preflight.research_mode_label || payload.research_mode_label }) : userVisibleAnalysisLabel(payload);
  const modeNote = mode ? `<p class="preflight-mode">研究方式：<b>${escapeHtml(visibleTypeLabel)}</b><span>${escapeHtml(mode.summary)}</span></p>` : "";
  const refreshButton = !["research", "morning"].includes(payload.analysis_type) && !preflight.quotes_refreshed ? `<button id="refresh-preflight-quotes" class="outline-button">刷新最新行情</button>` : "";
  openModal(`<div class="modal-head"><p class="kicker">ANALYSIS PREFLIGHT</p><h2>确认本次分析使用的数据</h2><p>${marketLabel[payload.market]} · ${escapeHtml(visibleTypeLabel)}${payload.target ? ` · ${escapeHtml(payload.target)}` : ""}</p>${modeNote}</div>${preflightFacts(preflight, payload.analysis_type)}<p class="modal-footnote">${frozenNote}</p><div class="modal-actions"><button type="button" class="outline-button" data-modal-cancel>返回修改</button>${refreshButton}<button id="confirm-analysis" class="primary-button" ${blocked ? "disabled" : ""}>${blocked ? "请先处理问题" : "确认并开始分析"}</button></div>`);
  $("#refresh-preflight-quotes")?.addEventListener("click", () => refreshPreflightQuotes(payload));
  $("#confirm-analysis")?.addEventListener("click", () => runAnalysis(payload));
}

async function refreshPreflightQuotes(payload) {
  const button = $("#refresh-preflight-quotes");
  if (button) { button.disabled = true; button.textContent = "正在刷新行情…"; }
  try {
    const preflight = await api("/api/analysis-preflight", { method: "POST", body: JSON.stringify({ ...payload, refresh_quotes: true }) });
    if (preflight.quotes_refreshed) payload.use_preflight_quotes = true;
    showPreflight(payload, preflight);
  } catch (error) {
    toast(userFacingError(error, "行情暂时无法刷新，请稍后重试"));
    if (button) { button.disabled = false; button.textContent = "刷新最新行情"; }
  }
}

async function loadAnalysisPreflight(payload, refreshQuotes) {
  const prepareResearchData = payload.analysis_type === "research" && !payload.research_bundle_id;
  const preflight = await api("/api/analysis-preflight", { method: "POST", body: JSON.stringify({ ...payload, refresh_quotes: refreshQuotes, ...(prepareResearchData ? { prepare_research_data: true } : {}) }) });
  if (preflight.quotes_refreshed) payload.use_preflight_quotes = true;
  if (prepareResearchData && preflight.research_data?.id) payload.research_bundle_id = preflight.research_data.id;
  showPreflight(payload, preflight);
}

function showCloseReviewSessionChoice(payload, preflight) {
  const market = payload.market;
  const label = marketLabel[market] || market;
  const notice = escapeHtml(preflight.market_session?.notice || `${label}处于常规交易时段；如需判断当前持仓异动，建议使用盘中分析。`);
  openModal(`<div class="modal-head"><p class="kicker">MARKET SESSION</p><h2>${label}当前正在交易</h2><p>${notice}</p></div><p class="modal-footnote">盘中分析更适合判断当前持仓异动；如果你仍需要收盘复盘，可以继续，系统不会阻止你的选择。选择后才会刷新行情。</p><div class="modal-actions"><button id="continue-close-review" class="outline-button">仍按收盘复盘</button><button id="switch-to-intraday" class="primary-button">切换为盘中分析</button></div>`);
  $("#switch-to-intraday").addEventListener("click", () => {
    $("#analysis-type").value = "intraday";
    updateAnalysisForm();
    const intradayPayload = { ...payload, analysis_type: "intraday", network_supplement: false };
    closeModal();
    void loadAnalysisPreflight(intradayPayload, true).catch((error) => toast(userFacingError(error, "分析数据暂时无法准备，请稍后重试")));
  });
  $("#continue-close-review").addEventListener("click", () => {
    closeModal();
    void loadAnalysisPreflight(payload, true).catch((error) => toast(userFacingError(error, "分析数据暂时无法准备，请稍后重试")));
  });
}

function showIntradaySessionChoice(payload, preflight) {
  const market = payload.market;
  const label = marketLabel[market] || market;
  const notice = escapeHtml(preflight.market_session?.notice || `${label}常规交易已收盘；建议使用收盘复盘。`);
  openModal(`<div class="modal-head"><p class="kicker">MARKET SESSION</p><h2>${label}已收盘</h2><p>${notice}</p></div><p class="modal-footnote">收盘复盘会更新并记录收盘行情，再按真实交易流水、持仓纪律和下一交易日验证项完成复核。若仍选择盘中分析，任务只按异动核验逻辑记录，不会替代收盘复盘。</p><div class="modal-actions"><button id="continue-intraday" class="outline-button">仍按盘中分析</button><button id="switch-to-close-review" class="primary-button">切换至收盘复盘</button></div>`);
  $("#continue-intraday").addEventListener("click", () => {
    payload.after_close_confirmed = true;
    closeModal();
    void loadAnalysisPreflight(payload, true).catch((error) => toast(userFacingError(error, "分析数据暂时无法准备，请稍后重试")));
  });
  $("#switch-to-close-review").addEventListener("click", () => {
    $("#analysis-type").value = "close-review";
    updateAnalysisForm();
    const closeReviewPayload = { ...payload, analysis_type: "close-review", network_supplement: $("#close-review-network").checked, after_close_confirmed: false };
    closeModal();
    void loadAnalysisPreflight(closeReviewPayload, true).catch((error) => toast(userFacingError(error, "分析数据暂时无法准备，请稍后重试")));
  });
}

async function startAnalysis(event) {
  event.preventDefault();
  const submit = event.currentTarget.querySelector('button[type="submit"]');
  try {
    const analysisType = $("#analysis-type").value;
    const isResearch = analysisType === "research";
    const payload = { market: $("#analysis-market").value, analysis_type: analysisType, target: isResearch ? $("#analysis-target").value.trim() : "", notes: isResearch ? $("#analysis-notes").value.trim() : "", research_mode: isResearch ? $("#research-mode").value : "", network_supplement: analysisType === "close-review" && $("#close-review-network").checked };
    if (analysisType === "close-review") {
      const sessionPreflight = await api("/api/analysis-preflight", { method: "POST", body: JSON.stringify(payload) });
      if (sessionPreflight.market_session?.recommended_analysis_type === "intraday") {
        showCloseReviewSessionChoice(payload, sessionPreflight);
        return;
      }
    }
    if (analysisType === "intraday") {
      const sessionPreflight = await api("/api/analysis-preflight", { method: "POST", body: JSON.stringify(payload) });
      if (sessionPreflight.market_session?.requires_intraday_confirmation) {
        showIntradaySessionChoice(payload, sessionPreflight);
        return;
      }
    }
    const refreshQuotes = isResearch || analysisType === "intraday" || analysisType === "close-review";
    if (refreshQuotes) { submit.disabled = true; $("#analysis-submit-label").textContent = isResearch ? "正在获取最新行情…" : analysisType === "intraday" ? "正在获取最新盘中行情…" : "正在获取最新收盘行情…"; }
    await loadAnalysisPreflight(payload, refreshQuotes);
  } catch (error) { toast(userFacingError(error, "分析数据暂时无法准备，请稍后重试")); }
  finally { submit.disabled = false; updateAnalysisForm(); }
}

async function runAnalysis(payload) {
  const confirm = $("#confirm-analysis");
  if (confirm) { confirm.disabled = true; confirm.textContent = "正在准备分析数据…"; }
  try {
    const result = await api("/api/analyze", { method: "POST", body: JSON.stringify(payload) });
    closeModal();
    state.analyses.unshift(result.record);
    const indexCount = Object.keys(result.quote_refresh?.indexes || {}).length;
    toast(result.quote_refresh ? `已刷新 ${indexCount} 个大盘指数并保存本次数据，分析已排队` : "本次分析数据已准备好，分析已排队");
    renderLiveAnalyses();
    setTimeout(loadAll, 1200);
  } catch (error) { toast(userFacingError(error, "分析任务暂时无法创建，请稍后重试")); }
}

function renderLiveAnalyses() {
  const root = $("#live-analyses");
  const active = state.analyses.filter((record) => ["queued", "running", "cancelling", "failed", "blocked"].includes(record.status));
  if (!active.length) {
    root.innerHTML = `<div class="queue-empty"><div><b>当前没有正在进行的分析。</b><span>已完成的报告会保存在分析记录中。</span></div><button class="quiet-button" data-open-history>打开分析记录 →</button></div>`;
    root.querySelector("[data-open-history]")?.addEventListener("click", () => showView("history"));
    return;
  }
  root.innerHTML = active.map((record) => `<button class="analysis-row" data-open-analysis="${escapeHtml(record.id)}"><div class="analysis-meta">${marketLabel[record.market] || record.market}<br />${escapeHtml(record.created_at || "")}</div><div class="analysis-copy"><div class="analysis-title">${escapeHtml(analysisTitle(record))}</div><div class="analysis-note">${escapeHtml(analysisStatusDetail(record))}</div></div><span class="status-badge ${escapeHtml(record.status)}">${statusLabel[record.status] || record.status}</span></button>`).join("");
  root.querySelectorAll("[data-open-analysis]").forEach((button) => button.addEventListener("click", () => {
    state.selectedAnalysis = button.dataset.openAnalysis;
    showView("history");
  }));
}

function renderHistory() {
  const market = $("#history-market").value;
  const status = $("#history-status").value;
  const filtered = state.analyses.filter((record) => (market === "all" || record.market === market) && (status === "all" || record.status === status));
  const pageSize = 8;
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  state.historyPage = Math.min(Math.max(state.historyPage, 1), pageCount);
  const start = (state.historyPage - 1) * pageSize;
  const pageRecords = filtered.slice(start, start + pageSize);
  renderAnalysisRows($("#history-analyses"), pageRecords, true);
  const pagination = $("#history-pagination");
  pagination.innerHTML = filtered.length
    ? `<button class="outline-button" data-history-page="prev" ${state.historyPage === 1 ? "disabled" : ""}>← 上一页</button><span>第 ${state.historyPage} / ${pageCount} 页 · 共 ${filtered.length} 条</span><button class="outline-button" data-history-page="next" ${state.historyPage === pageCount ? "disabled" : ""}>下一页 →</button>`
    : "";
  pagination.querySelectorAll("[data-history-page]").forEach((button) => button.addEventListener("click", () => {
    state.historyPage += button.dataset.historyPage === "next" ? 1 : -1;
    state.selectedAnalysis = null;
    renderHistory();
  }));
  if (!pageRecords.some((record) => record.id === state.selectedAnalysis)) {
    state.selectedAnalysis = null;
    if (pageRecords.length) {
      showAnalysis(pageRecords[0].id);
    } else {
      $("#analysis-detail").innerHTML = `<p class="empty-state">当前筛选条件下没有分析记录。</p>`;
    }
  }
}

async function loadReportPreview(iframe, analysisId) {
  if (!iframe) return;
  try {
    const authHeaders = window.InvestmentAuth ? await window.InvestmentAuth.authHeaders() : {};
    const response = await fetch(`/reports/${encodeURIComponent(analysisId)}?embed=1`, { headers: authHeaders });
    if (response.status === 401) {
      window.InvestmentAuth?.handleUnauthorized();
      throw new Error("登录状态已失效，请重新登录");
    }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || "报告加载失败");
    }
    iframe.srcdoc = await response.text();
  } catch (error) {
    const message = userFacingError(error, "报告暂时无法打开，请稍后重试。");
    iframe.srcdoc = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><style>body{margin:0;padding:28px;background:#f7f3ea;color:#8b3a24;font:14px/1.7 ui-monospace,monospace}</style><p>${escapeHtml(message)}</p></html>`;
  }
}

function stopAnalysisProgressPolling() {
  if (analysisProgressTimer) window.clearTimeout(analysisProgressTimer);
  analysisProgressTimer = null;
  analysisProgressRunId = null;
}

function applyAnalysisProgressEvent(event) {
  const root = $("[data-analysis-progress]");
  if (!root) return;
  const phase = root.querySelector("[data-progress-phase]");
  const tool = root.querySelector("[data-progress-tool]");
  const message = root.querySelector("[data-progress-message]");
  const payload = event.payload || {};
  if (event.type === "run.started" && phase) phase.textContent = "执行器已启动";
  if (event.type === "tool.started") {
    if (phase) phase.textContent = "正在调用工具";
    if (tool) tool.textContent = payload.name || "工具调用";
  }
  if (event.type === "tool.completed") {
    if (phase) phase.textContent = "工具步骤已完成";
    if (tool) tool.textContent = `${payload.name || "工具调用"} · 已完成`;
  }
  if (event.type === "message.delta" && payload.text && message) message.textContent = payload.text;
  if (event.type === "run.completed" && phase) phase.textContent = "正在归档结果";
  if (event.type === "run.failed" && phase) phase.textContent = "执行未完成";
  if (event.type === "run.cancelled" && phase) phase.textContent = "已取消";
}

function startAnalysisProgressPolling(id) {
  stopAnalysisProgressPolling();
  analysisProgressRunId = id;
  let cursor = -1;
  const poll = async () => {
    if (analysisProgressRunId !== id || state.selectedAnalysis !== id || !$("[data-analysis-progress]")) return;
    try {
      const payload = await api(`/api/analyses/${encodeURIComponent(id)}/events?after=${cursor}`);
      (payload.events || []).forEach(applyAnalysisProgressEvent);
      cursor = Number.isInteger(payload.next_sequence) ? payload.next_sequence : cursor;
      const phase = $("[data-progress-phase]");
      if (payload.status === "cancelling" && phase) phase.textContent = "正在取消";
      if (payload.terminal) {
        stopAnalysisProgressPolling();
        await loadAll();
        if (state.selectedAnalysis === id) await showAnalysis(id);
        return;
      }
    } catch (error) {
      const message = $("[data-progress-message]");
      if (message) message.textContent = "实时进度暂时不可用，任务仍会在后台继续；可稍后刷新详情。";
    }
    if (analysisProgressRunId === id) analysisProgressTimer = window.setTimeout(poll, 1200);
  };
  poll();
}

async function showAnalysis(id) {
  stopAnalysisProgressPolling();
  try {
    state.selectedAnalysis = id;
    const data = await api(`/api/analyses/${encodeURIComponent(id)}`);
    const record = data.record;
    const openFile = data.has_archived_report ? `<button class="open-file" data-open-report="${escapeHtml(record.id)}">打开报告 ↗</button>` : "";
    const execution = data.execution || {};
    const resultMeta = data.result_meta || {};
    const researchData = data.research_data || {};
    const elapsed = Number.isFinite(Number(execution.duration_seconds)) ? `${number(execution.duration_seconds)} 秒` : ["running", "cancelling"].includes(record.status) ? "尚未完成" : "未记录（旧任务）";
    const logLabels = { "context.json": "本次使用的数据", "prompt.md": "分析说明", "execution.json": "执行摘要", "result-meta.json": "结果记录", "research-sources.md": "来源记录", "summary.md": "执行摘要（简版）", "execution-events.jsonl": "轻量进度事件", "codex-events.jsonl": "过程记录", "stdout.log": "输出记录", "stderr.log": "错误记录" };
    const logLinks = (data.logs || []).map((name) => `<a class="log-link-button" href="/api/analyses/${encodeURIComponent(record.id)}/logs/${encodeURIComponent(name)}" target="_blank" rel="noopener">${logLabels[name] || name} ↗</a>`).join("");
    const profile = resultMeta.execution_profile || execution.profile || record.execution_profile || {};
    const sources = resultMeta.research_sources || researchData.sources || {};
    const sourceSummary = Object.entries(sources).map(([key, item]) => `<span>${escapeHtml(key)}：${escapeHtml(sourceStatusLabel(item.status))}${item.provider ? ` · ${escapeHtml(providerLabel(item.provider))}` : ""}</span>`).join("");
    const errorSummary = resultMeta.error_summary || record.error_summary || {};
    const errorPanel = errorSummary.code && errorSummary.code !== "none" ? `<div class="task-error"><b>${escapeHtml(errorSummary.label || "执行问题")}</b><span>${escapeHtml(errorSummary.next_step || "请查看执行日志。")}</span></div>` : "";
    const executionPanel = data.logs?.length ? `<details class="execution-history"><summary>分析过程 <span>${escapeHtml(executionStatusLabel[execution.status] || "状态未知")}</span></summary><div class="execution-meta"><span>开始：${escapeHtml(execution.started_at || record.started_at || "—")}</span><span>结束：${escapeHtml(execution.completed_at || "—")}</span><span>耗时：${elapsed}</span><span>退出码：${execution.exit_code ?? "—"}</span></div><div class="execution-profile"><span>入口：${escapeHtml(profile.runner || "codex exec")}</span><span>模型：${escapeHtml(profile.model || "—")}</span><span>沙箱：${escapeHtml(profile.sandbox || "—")}</span>${record.research_bundle_id ? `<span>数据包：${escapeHtml(record.research_bundle_id)}</span>` : ""}</div>${sourceSummary ? `<div class="execution-sources">${sourceSummary}</div>` : ""}<div class="execution-links">${logLinks}</div></details>` : `<p class="execution-history empty">这条记录没有保存分析过程日志。</p>`;
    const recoveryNotice = data.report_is_summary ? `<div class="task-error"><b>完整报告未保存</b><span>这条旧任务只保留了执行摘要。可用同一份原始数据重新生成完整报告，不会刷新或修改组合事实。</span></div>` : "";
    const isRunning = record.status === "running";
    const isCancelling = record.status === "cancelling";
    const progressPanel = isRunning || isCancelling ? `<section class="analysis-progress" data-analysis-progress><p class="kicker">LIVE PROGRESS</p><div class="analysis-progress-grid"><div><span>当前阶段</span><b data-progress-phase>${isCancelling ? "正在取消" : "正在执行"}</b></div><div><span>最新工具</span><b data-progress-tool>等待工具事件</b></div></div><p data-progress-message>${escapeHtml(record.status_detail || "正在读取执行进度…")}</p></section>` : "";
    const recoveryAction = record.status === "queued" || isRunning ? `<button class="outline-button" data-cancel-analysis="${escapeHtml(record.id)}">${isRunning ? "取消运行任务" : "取消排队任务"}</button>` : isCancelling ? `<button class="outline-button" disabled>正在取消…</button>` : data.report_is_summary ? `<button class="primary-button" data-regenerate-analysis="${escapeHtml(record.id)}">重新生成完整报告</button>` : ["failed", "blocked"].includes(record.status) ? `<button class="primary-button" data-retry-analysis="${escapeHtml(record.id)}" ${Number(record.retry_count || 0) >= 1 ? "disabled" : ""}>${Number(record.retry_count || 0) >= 1 ? "已用完安全重试" : "使用原始数据重试"}</button>` : "";
    const deleteAction = ["completed", "failed", "blocked", "cancelled"].includes(record.status) ? `<button class="danger-button" data-delete-analysis="${escapeHtml(record.id)}">删除本条记录</button>` : "";
    const taskActions = recoveryAction || deleteAction ? `<div class="task-actions">${recoveryAction}${deleteAction}</div>` : "";
    const content = data.has_archived_report && !data.report_is_summary ? `<iframe class="report-preview" title="${escapeHtml(analysisTitle(record))} 报告" sandbox="allow-popups allow-popups-to-escape-sandbox"></iframe>` : `<p class="detail-result">${escapeHtml(analysisOutputMessage(record, data.result)).replace(/\n/g, "<br />")}</p>`;
    $("#analysis-detail").innerHTML = `<div class="detail-head"><p class="kicker">${escapeHtml(analysisKicker(record))}</p><h2>${escapeHtml(record.target || analysisTitle(record))}</h2><div class="detail-code">${escapeHtml(record.created_at || "")} · ${escapeHtml(record.id || "")}</div>${openFile}</div>${errorPanel}${recoveryNotice}${taskActions}${progressPanel}${executionPanel}${content}`;
    if (data.has_archived_report && !data.report_is_summary) loadReportPreview($(".report-preview"), record.id);
    $("[data-open-report]")?.addEventListener("click", () => {
      window.open(`/reports/${encodeURIComponent(record.id)}`, "_blank", "noopener");
    });
    $("[data-cancel-analysis]")?.addEventListener("click", () => cancelAnalysis(record.id));
    $("[data-retry-analysis]")?.addEventListener("click", () => retryAnalysis(record.id));
    $("[data-regenerate-analysis]")?.addEventListener("click", () => regenerateAnalysis(record.id));
    $("[data-delete-analysis]")?.addEventListener("click", () => deleteAnalysis(record.id));
    renderHistory();
    if (isRunning || isCancelling) startAnalysisProgressPolling(record.id);
  } catch (error) { toast(userFacingError(error, "分析详情暂时无法读取，请稍后重试")); }
}

async function cancelAnalysis(id) {
  const confirmed = window.confirm("确定取消这项分析吗？\n\n任务档案和已产生日志仍会保留。");
  if (!confirmed) return;
  try {
    await api(`/api/analyses/${encodeURIComponent(id)}/cancel`, { method: "POST", body: "{}" });
    toast("取消请求已提交；任务档案和已产生日志仍会保留");
    await loadAll();
    await showAnalysis(id);
  } catch (error) { toast(userFacingError(error, "任务暂时无法取消，请稍后重试")); }
}

async function retryAnalysis(id) {
  try {
    const result = await api(`/api/analyses/${encodeURIComponent(id)}/retry`, { method: "POST", body: "{}" });
    toast("已使用原始数据创建一次安全重试");
    await loadAll();
    await showAnalysis(result.record.id);
  } catch (error) { toast(userFacingError(error, "任务暂时无法重试，请稍后再试")); }
}

async function regenerateAnalysis(id) {
  try {
    const result = await api(`/api/analyses/${encodeURIComponent(id)}/regenerate`, { method: "POST", body: "{}" });
    toast("已使用原始数据创建完整报告重生成任务");
    await loadAll();
    await showAnalysis(result.record.id);
  } catch (error) { toast(userFacingError(error, "完整报告暂时无法重新生成，请稍后再试")); }
}

async function deleteAnalysis(id) {
  const record = state.analyses.find((item) => item.id === id);
  const title = record ? analysisTitle(record) : id;
  const confirmed = window.confirm(`确定删除“${title}”这条分析记录吗？\n\n将永久删除本次使用的数据、报告、分析过程和来源记录；不会影响当前持仓、观察池、交易流水或行情数据。`);
  if (!confirmed) return;
  const button = $("[data-delete-analysis]");
  if (button) { button.disabled = true; button.textContent = "正在删除…"; }
  try {
    await api(`/api/analyses/${encodeURIComponent(id)}`, { method: "DELETE" });
    state.selectedAnalysis = null;
    await loadAll();
    toast("分析记录及相关文件已删除");
  } catch (error) {
    if (button) { button.disabled = false; button.textContent = "删除本条记录"; }
    toast(userFacingError(error, "分析记录暂时无法删除，请稍后重试"));
  }
}

const quoteNumber = (value, digits = 2) => {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 0, maximumFractionDigits: digits }).format(numeric) : "—";
};

function profileRadarSvg(dimensions) {
  const center = 142;
  const radius = 94;
  const count = dimensions.length;
  const point = (index, scale = 1) => {
    const angle = -Math.PI / 2 + (Math.PI * 2 * index / count);
    return [center + Math.cos(angle) * radius * scale, center + Math.sin(angle) * radius * scale];
  };
  const polygon = (scale) => dimensions.map((_, index) => point(index, scale).map((value) => value.toFixed(1)).join(",")).join(" ");
  const scores = dimensions.map((item, index) => point(index, Math.max(0, Math.min(100, Number(item.score))) / 100).map((value) => value.toFixed(1)).join(",")).join(" ");
  const labels = dimensions.map((item, index) => {
    const [x, y] = point(index, 1.23);
    return `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="middle" dominant-baseline="middle">${escapeHtml(item.label)}</text>`;
  }).join("");
  return `<svg class="profile-radar" viewBox="0 0 284 284" role="img" aria-label="股票研究五维雷达图"><polygon class="radar-grid outer" points="${polygon(1)}"/><polygon class="radar-grid" points="${polygon(.66)}"/><polygon class="radar-grid" points="${polygon(.33)}"/>${dimensions.map((_, index) => { const [x, y] = point(index); return `<line x1="${center}" y1="${center}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}"/>`; }).join("")}<polygon class="radar-value" points="${scores}"/>${labels}</svg>`;
}

function instrumentStatusLabel(status) {
  return ({ held: "真实持有", watching: "观察中", historical: "历史记录" })[status] || status;
}

function renderDisciplinePanel(data) {
  const instrument = data.instrument || {};
  const discipline = data.discipline || {};
  const active = String(discipline.active_plan || "").trim();
  const versions = Array.isArray(discipline.versions) ? discipline.versions : [];
  const drafts = Array.isArray(discipline.drafts) ? discipline.drafts : [];
  const draft = drafts.find((item) => !item.invalid) || null;
  const pending = discipline.pending || null;
  const activeSource = versions.length ? versions[versions.length - 1].source : null;
  const watchMode = Boolean(discipline.watch_mode);
  const activeMeta = versions.length ? (activeSource?.kind === "discipline-draft" ? `来自纪律草案 ${escapeHtml(activeSource.analysis_id || "—")}` : active ? (watchMode ? "观察池纪律；修改会留下版本记录" : "手动维护；修改会留下版本记录") : "尚未设置正式纪律") : watchMode ? (active ? "观察池纪律；修改会自动保存" : "尚未设置建仓纪律") : (activeSource?.kind === "discipline-draft" ? `来自纪律草案 ${escapeHtml(activeSource.analysis_id || "—")}` : active ? "手动维护；修改会留下版本记录" : "尚未设置正式纪律");
  const current = `<article class="discipline-current"><p class="kicker">CURRENT DISCIPLINE</p><h2>${watchMode ? "当前建仓纪律" : "当前已确认纪律"}</h2><p class="discipline-plan ${active ? "configured" : "missing"}">${escapeHtml(active || (watchMode ? "尚未设置。先生成候选行动卡，审阅后用于建仓观察。" : "尚未设置。盘中分析会如实提示缺口，不从价格自动反推动作。"))}</p><small>${activeMeta} · 共 ${versions.length} 个版本</small></article>`;
  if (!data.position && !watchMode) {
    return `<section class="discipline-panel unsupported">${current}<div><p>该标的当前不在持仓或观察池中，暂不能生成纪律。</p></div></section>`;
  }
  if (!discipline.can_generate) {
    return `<section class="discipline-panel">${current}<article class="discipline-draft-state"><p class="kicker">MODEL DRAFT</p><h2>ETF 暂不自动生成</h2><p>请在组合页手动维护盘中纪律；后续将扩展 ETF 的跟踪指数和基金规则模板。</p></article></section>`;
  }
  if (!draft) {
    if (pending) {
      const pendingLabel = pending.status === "running" ? "正在生成交易纪律" : "交易纪律正在排队";
      return `<section class="discipline-panel">${current}<article class="discipline-draft-state"><p class="kicker">ACTION CARD · ${escapeHtml(pending.status || "queued").toUpperCase()}</p><h2>${pendingLabel}</h2><p>${escapeHtml(pending.status_detail || "本机 Codex 正在依据本次行情、你的偏好和必要公开资料生成五项行动卡；完成后会显示在这里。")}</p><small>任务 ${escapeHtml(pending.id || "—")} · 生成期间不会修改当前纪律。</small></article></section>`;
    }
  const draftTitle = watchMode ? "生成建仓纪律" : "生成交易纪律";
  const draftDescription = watchMode ? "先生成候选五项建仓行动卡；只有你之后点击“采用”才会写入观察池纪律，不会自动建仓或修改持仓。" : "先选择持仓定位与加减仓态度，再由本机 Codex 生成一张五项行动卡。生成与审阅都不会修改当前规则。";
  return `<section class="discipline-panel">${current}<article class="discipline-draft-state"><p class="kicker">ACTION CARD</p><h2>还没有${watchMode ? "建仓纪律" : "交易纪律"}</h2><p>${draftDescription}</p><button class="primary-button" id="start-discipline-draft">${draftTitle} →</button></article></section>`;
  }
  const adopted = Boolean(active && (
    (activeSource?.kind === "discipline-draft" && activeSource.analysis_id === draft.analysis_id)
    || (watchMode && active === String(draft.proposed_intraday_plan || "").trim())
  ));
  const rationale = (draft.rationale || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  const validation = (draft.next_validation || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  const gaps = (draft.data_gaps || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  const actionCard = Array.isArray(draft.action_card) && draft.action_card.length
    ? `<div class="discipline-action-card">${draft.action_card.map((item) => `<article><b>${escapeHtml(item.label || item.key || "规则")}</b>${item.price_zone ? `<strong>${escapeHtml(item.price_zone)}</strong>` : ""}<p>${escapeHtml(item.rule || "")}</p></article>`).join("")}</div>`
    : `<p class="discipline-plan proposed">${escapeHtml(draft.proposed_intraday_plan)}</p>`;
  const report = draft.has_archived_report ? `<a class="outline-button" href="/reports/${encodeURIComponent(draft.analysis_id)}" target="_blank" rel="noopener">查看草案报告 ↗</a>` : "";
  const needsWatchConditionSync = watchMode && (
    !String(data.watch?.entry_condition || "").trim()
    || !String(data.watch?.pause_condition || "").trim()
  );
  const syncWatchConditions = adopted && needsWatchConditionSync
    ? `<button class="primary-button" id="apply-discipline-draft" data-discipline-draft="${escapeHtml(draft.analysis_id)}">从行动卡补充观察条件</button>`
    : "";
  return `<section class="discipline-panel">${current}<article class="discipline-draft-state ready"><div class="discipline-draft-head"><div><p class="kicker">ACTION CARD · ${adopted ? "ADOPTED" : "PENDING REVIEW"}</p><h2>${adopted ? "当前纪律已采用此行动卡" : "候选行动卡，等待你确认"}</h2></div><span>${escapeHtml(draft.generated_at || "—")}</span></div>${actionCard}<details class="discipline-evidence"><summary>查看生成依据、验证项与资料缺口</summary><div><b>生成依据</b><ul>${rationale}</ul></div><div><b>下一验证</b><ul>${validation}</ul></div>${gaps ? `<div><b>资料缺口</b><ul>${gaps}</ul></div>` : ""}<small>来源：${escapeHtml((draft.source_refs || []).join(" · "))}</small></details><div class="discipline-actions">${report}${adopted ? `${syncWatchConditions}<button class="outline-button" id="start-discipline-draft">生成新版行动卡</button>` : `<><button class="outline-button" id="start-discipline-draft">重新生成</button><button class="primary-button" id="apply-discipline-draft" data-discipline-draft="${escapeHtml(draft.analysis_id)}">采用这份纪律</button></>`}</div></article></section>`;
}

function renderInstrumentProfile() {
  const root = $("#instrument-profile");
  const data = state.instrument;
  if (!data) { root.innerHTML = `<p class="empty-state">请选择持仓或观察池中的标的。</p>`; return; }
  const instrument = data.instrument || {};
  const currency = instrument.market === "us" ? "$" : "¥";
  const quote = data.quote || {};
  const change = Number(quote.change_pct);
  const hasPrice = Number.isFinite(Number(quote.close));
  const profile = data.profile;
  const stale = profile?.as_of && !Number.isNaN(Date.parse(profile.as_of)) && (Date.now() - Date.parse(profile.as_of)) > Number(data.profile_freshness_days || 30) * 86400000;
  const reportAction = profile ? `<a class="outline-button" href="/reports/${encodeURIComponent(profile.analysis_id)}" target="_blank" rel="noopener">打开完整研究 ↗</a>` : "";
  const researchAction = instrument.radar_supported
    ? `<button class="primary-button" id="start-instrument-research">${profile ? stale ? "更新研究（缓存已过期）" : "更新完整研究" : "生成完整研究"} →</button>`
    : `<span class="profile-action-note">ETF 暂不生成股票雷达；可在“手动分析”中做普通研究。</span>`;
  const identity = `<div class="instrument-identity"><button class="quiet-button" id="back-to-portfolio">← 返回组合</button><p class="kicker">INSTRUMENT DOSSIER · ${escapeHtml(instrument.key || "—")}</p><div class="instrument-title-row"><div><h1>${escapeHtml(instrument.name || instrument.symbol || "标的档案")}</h1><p><code>${escapeHtml(instrument.symbol || "—")}</code><span class="instrument-status ${escapeHtml(instrument.status || "")}">${escapeHtml(instrumentStatusLabel(instrument.status))}</span></p></div><div class="instrument-actions"><button class="outline-button" id="refresh-instrument-quote">刷新行情 ↻</button>${reportAction}${researchAction}</div></div></div>`;
  const priceCard = `<section class="instrument-quote-card"><div><p class="kicker">LATEST SAVED QUOTE</p><b>${hasPrice ? `${currency}${quoteNumber(quote.close, 3)}` : "暂无行情"}</b><em class="${change > 0 ? "up" : change < 0 ? "down" : "flat"}">${Number.isFinite(change) ? signedPercent(change) : "—"}</em></div><p>来源：${escapeHtml(providerLabel(quote.provider))}<br />时间：${escapeHtml(quote.as_of || "未刷新")}</p></section>`;
  const holding = data.position
    ? `<section class="dossier-fact"><p class="kicker">POSITION FACT</p><h2>真实持仓</h2><dl><div><dt>数量</dt><dd>${quoteNumber(data.position.quantity, 4)}</dd></div><div><dt>成本</dt><dd>${currency}${quoteNumber(data.position.cost, 3)}</dd></div><div><dt>市值</dt><dd>${currency}${quoteNumber(data.position.market_value, 2)}</dd></div></dl></section>`
    : `<section class="dossier-fact watch"><p class="kicker">WATCH CONDITIONS</p><h2>观察条件</h2><dl><div><dt>观察池研究假设</dt><dd>${escapeHtml(data.watch?.thesis || "未填写")}</dd></div><div><dt>首笔条件</dt><dd>${escapeHtml(data.watch?.entry_condition || "未填写")}</dd></div><div><dt>暂停条件</dt><dd>${escapeHtml(data.watch?.pause_condition || "未填写")}</dd></div></dl></section>`;
  const disciplinePanel = renderDisciplinePanel(data);
  const radar = profile && instrument.radar_supported
    ? `<section class="radar-section"><div class="section-heading compact"><div><p class="kicker">RESEARCH RADAR</p><h2>研究视角，而非投资评分</h2><p class="muted-copy">缓存：${escapeHtml(profile.as_of)} · 来源任务：${escapeHtml(profile.analysis_id)}${stale ? " · 已超过建议 30 天更新周期" : ""}</p></div></div><div class="radar-layout"><div>${profileRadarSvg(profile.dimensions || [])}<p class="radar-note">“研究置信度”只表示资料与来源充分度，不代表上涨概率。</p></div><div class="radar-evidence">${(profile.dimensions || []).map((item) => `<article><div><b>${escapeHtml(item.label)}</b><strong>${quoteNumber(item.score, 0)}</strong><span class="data-status ${escapeHtml(item.data_status)}">${escapeHtml(item.data_status === "verified" ? "已核验" : item.data_status === "partial" ? "部分核验" : "资料缺口")}</span></div><p>${escapeHtml((item.evidence || []).join("；"))}</p><small>来源：${escapeHtml((item.source_refs || []).join(" · "))}</small></article>`).join("")}</div></div><div class="profile-summary"><b>研究摘要</b><p>${escapeHtml(profile.summary)}</p><div><span>主要风险：${escapeHtml((profile.key_risks || []).join("；") || "暂未整理")}</span><span>下一验证：${escapeHtml((profile.next_validation || []).join("；") || "暂未整理")}</span></div></div></section>`
    : `<section class="profile-empty"><p class="kicker">RESEARCH RADAR</p><h2>${instrument.radar_supported ? "尚无可用的研究雷达" : "此标的暂不显示股票雷达"}</h2><p>${instrument.radar_supported ? escapeHtml(data.profile_error || "点击“生成完整研究”后，系统会保存本次研究结果并生成股票雷达；不会修改持仓或交易记录。") : "第一版只支持股票雷达，ETF 的研究报告、行情与历史关联仍可从工作台查看。"}</p></section>`;
  const transactionRows = (data.transactions || []).length ? data.transactions.map((item) => `<li><b>${item.side === "buy" ? "买入" : "卖出"}</b><span>${quoteNumber(item.quantity, 4)} × ${currency}${quoteNumber(item.price, 3)} · ${escapeHtml(item.traded_at || item.recorded_at || "—")}</span></li>`).join("") : `<li class="empty">尚无该标的的本机交易流水。</li>`;
  const analyses = data.analyses || [];
  const analysisRows = analyses.length ? analyses.map((item) => {
    const mode = item.analysis_type === "research" ? userVisibleAnalysisLabel(item) : "";
    const detail = analysisStatusDetail(item);
    return `<article class="instrument-analysis-row" data-analysis-history-type="${escapeHtml(item.analysis_type || "other")}" data-analysis-history-association="${escapeHtml(item.association || "unknown")}"><button data-open-instrument-analysis="${escapeHtml(item.id)}"><div class="analysis-history-row-top"><span class="association-badge ${escapeHtml(item.association || "unknown")}">${escapeHtml(item.association_label || "关联任务")}</span><span class="analysis-history-time">${escapeHtml(item.created_at || "—")}</span></div><b>${escapeHtml(mode || analysisLabel[item.analysis_type] || item.analysis_type || "分析")}</b><span class="analysis-history-meta">${escapeHtml(statusLabel[item.status] || item.status || "—")}</span><small>${escapeHtml(detail)}</small></button>${item.has_archived_report ? `<a href="/reports/${encodeURIComponent(item.id)}" target="_blank" rel="noopener">报告 ↗</a>` : ""}</article>`;
  }).join("") : `<p class="empty-state compact">尚无关联分析任务。后续研究、晨报或复盘使用该标的时会自动出现在这里。</p>`;
  const analysisHistory = `<section class="instrument-analysis-history"><div class="instrument-analysis-heading"><div><p class="kicker">ANALYSIS HISTORY</p><h2>分析历史</h2><p>按当时使用的数据关联；“目标研究”是直接研究该标的，“报告中提到”来自报告内容索引。</p></div><strong id="instrument-analysis-history-count">${analyses.length} 条</strong></div>${analyses.length ? `<div class="instrument-analysis-filters"><label>类型<select id="instrument-analysis-type-filter"><option value="all">全部类型</option><option value="research">个股研究</option><option value="morning">晨报</option><option value="intraday">盘中分析</option><option value="close-review">收盘复盘</option></select></label><label>关联方式<select id="instrument-analysis-association-filter"><option value="all">全部关联</option><option value="target">目标研究</option><option value="insight">报告中提到</option><option value="position">当时的持仓</option><option value="watchlist">当时的观察池</option></select></label></div><div class="instrument-analysis-timeline">${analysisRows}</div><p id="instrument-analysis-history-empty" class="empty-state compact" hidden>没有符合当前筛选条件的关联分析。</p>` : analysisRows}</section>`;
  root.innerHTML = `${identity}<div class="instrument-top-grid">${priceCard}${holding}</div>${disciplinePanel}${radar}<section class="instrument-history"><article><p class="kicker">TRADE TRAIL</p><h2>关联交易</h2><ul>${transactionRows}</ul></article></section>${analysisHistory}`;
  $("#back-to-portfolio")?.addEventListener("click", () => showView("portfolio"));
  $("#refresh-instrument-quote")?.addEventListener("click", () => void refreshInstrumentQuote());
  $("#start-instrument-research")?.addEventListener("click", () => void startInstrumentResearch());
  $("#start-discipline-draft")?.addEventListener("click", () => void startDisciplineDraft());
  $("#apply-discipline-draft")?.addEventListener("click", (event) => void applyDisciplineDraft(event.currentTarget.dataset.disciplineDraft));
  root.querySelectorAll("[data-open-instrument-analysis]").forEach((button) => button.addEventListener("click", () => {
    state.selectedAnalysis = button.dataset.openInstrumentAnalysis;
    showView("history");
  }));
  const analysisTypeFilter = $("#instrument-analysis-type-filter");
  const associationFilter = $("#instrument-analysis-association-filter");
  const applyAnalysisHistoryFilter = () => {
    const selectedType = analysisTypeFilter?.value || "all";
    const selectedAssociation = associationFilter?.value || "all";
    const rows = Array.from(root.querySelectorAll(".instrument-analysis-row"));
    const visible = rows.filter((row) => {
      const typeMatch = selectedType === "all" || row.dataset.analysisHistoryType === selectedType;
      const associationMatch = selectedAssociation === "all" || row.dataset.analysisHistoryAssociation === selectedAssociation;
      row.hidden = !(typeMatch && associationMatch);
      return typeMatch && associationMatch;
    });
    const count = $("#instrument-analysis-history-count");
    if (count) count.textContent = visible.length === rows.length ? `${rows.length} 条` : `${visible.length} / ${rows.length} 条`;
    const empty = $("#instrument-analysis-history-empty");
    if (empty) empty.hidden = visible.length > 0;
  };
  analysisTypeFilter?.addEventListener("change", applyAnalysisHistoryFilter);
  associationFilter?.addEventListener("change", applyAnalysisHistoryFilter);
}

async function openInstrument(market, symbol) {
  const normalized = String(symbol || "").trim().toUpperCase();
  if (!normalized) { toast("请先填写有效证券代码"); return; }
  state.market = market;
  document.querySelectorAll(".market-tab").forEach((node) => node.classList.toggle("active", node.dataset.market === market));
  state.instrument = null;
  showView("instrument");
  $("#instrument-profile").innerHTML = `<p class="empty-state">正在读取 ${escapeHtml(normalized)} 的本机档案…</p>`;
  try {
    state.instrument = await api(`/api/instruments/${encodeURIComponent(market)}/${encodeURIComponent(normalized)}`);
    renderInstrumentProfile();
  } catch (error) {
    $("#instrument-profile").innerHTML = `<p class="empty-state">标的档案暂时无法打开，请稍后重试。</p>`;
  }
}

async function refreshInstrumentQuote() {
  const market = state.instrument?.instrument?.market;
  const symbol = state.instrument?.instrument?.symbol;
  if (!market || !symbol) return;
  await refreshMarketQuotes(market, { reload: false, notify: true });
  await openInstrument(market, symbol);
}

async function startInstrumentResearch() {
  const instrument = state.instrument?.instrument;
  if (!instrument) return;
  const confirmed = window.confirm(`确认使用本机 Codex 对 ${instrument.name}（${instrument.symbol}）生成完整深度研究吗？\n\n系统会使用当前${marketLabel[instrument.market]}组合与观察池数据，并保存完整报告、来源记录及可校验的股票雷达缓存。不会修改持仓、成本或交易流水。`);
  if (!confirmed) return;
  const button = $("#start-instrument-research");
  if (button) { button.disabled = true; button.textContent = "正在创建研究…"; }
  try {
    const result = await api(`/api/instruments/${encodeURIComponent(instrument.market)}/${encodeURIComponent(instrument.symbol)}/research`, { method: "POST", body: JSON.stringify({ confirmed: true }) });
    toast("标的研究已创建；完成后请刷新档案查看报告与研究雷达");
    await loadAll();
    await openInstrument(instrument.market, instrument.symbol);
    if (result.record?.id) state.selectedAnalysis = result.record.id;
  } catch (error) {
    if (button) { button.disabled = false; button.textContent = "生成完整研究 →"; }
    toast(userFacingError(error, "标的研究任务暂时无法创建，请稍后重试"));
  }
}

async function startDisciplineDraft() {
  const instrument = state.instrument?.instrument;
  if (!instrument) return;
  const watchMode = Boolean(state.instrument?.discipline?.watch_mode);
  openModal(`<div class="modal-head"><p class="kicker">TRADING DISCIPLINE</p><h2>${watchMode ? "生成建仓纪律" : "生成交易纪律"}</h2><p>为 ${escapeHtml(instrument.name)}（${escapeHtml(instrument.symbol)}）选择你的偏好。系统会生成候选五项行动卡；只有你之后点击“采用”才会${watchMode ? "写入观察池纪律，不会自动建仓" : "改写当前纪律"}。</p></div><form id="discipline-generator-form" class="modal-form"><label>持仓定位<select name="position_intent"><option value="长期核心">长期核心</option><option value="条件持有">条件持有</option><option value="波段或待确认">波段或待确认</option></select></label><label>加仓态度<select name="add_policy"><option value="只给观察条件">只给观察条件（推荐）</option><option value="条件满足时允许加仓">条件满足时允许加仓</option><option value="暂不加仓">暂不加仓</option></select></label><label>减仓态度<select name="reduce_policy"><option value="估值或仓位过重时复核">估值或仓位过重时复核</option><option value="仅基本面恶化时复核">仅基本面恶化时复核</option></select></label><label class="full">特别要求（可选）<textarea name="special_request" maxlength="500" placeholder="例如：我更看重安全边际；不要把单日波动当成加仓信号。"></textarea><small>会随本次任务保存；最多 500 字。</small></label><p class="modal-footnote full">模型只生成持有、加仓、减仓、暂停、收盘验证五项行动规则。研究依据和来源保留在草案报告中。</p><div class="modal-actions"><button class="outline-button" type="button" data-modal-cancel>取消</button><button class="primary-button" type="submit">生成候选行动卡 →</button></div></form>`);
  const form = $("#discipline-generator-form");
  form?.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form).entries());
    void createDisciplineDraft(instrument, values);
  });
}

async function createDisciplineDraft(instrument, generatorPreferences) {
  const submit = $("#discipline-generator-form button[type=submit]");
  if (submit) { submit.disabled = true; submit.textContent = "正在创建…"; }
  try {
    const result = await api(`/api/instruments/${encodeURIComponent(instrument.market)}/${encodeURIComponent(instrument.symbol)}/discipline-drafts`, { method: "POST", body: JSON.stringify({ confirmed: true, generator_preferences: generatorPreferences, notes: generatorPreferences.special_request || "" }) });
    closeModal();
    toast("交易纪律任务已创建；完成后回到此档案审阅并决定是否采用");
    await loadAll();
    await openInstrument(instrument.market, instrument.symbol);
    if (result.record?.id) state.selectedAnalysis = result.record.id;
  } catch (error) {
    if (submit) { submit.disabled = false; submit.textContent = "生成候选行动卡 →"; }
    toast(userFacingError(error, "交易纪律暂时无法生成，请稍后重试"));
  }
}

async function applyDisciplineDraft(analysisId) {
  const instrument = state.instrument?.instrument;
  if (!instrument || !analysisId) return;
  const watchMode = Boolean(state.instrument?.discipline?.watch_mode);
  const confirmed = window.confirm(watchMode
    ? "确认采用这份建仓纪律吗？\n\n采用后会写入观察池纪律；若首笔条件或暂停条件仍为空，还会从行动卡自动补充。不会覆盖已有人工内容，不会自动建仓或修改交易流水。"
    : "确认采用这份候选纪律吗？\n\n采用后会写入当前持仓的盘中纪律，并保留来源任务与版本记录；它不会改变数量、成本或交易流水。");
  if (!confirmed) return;
  const button = $("#apply-discipline-draft");
  if (button) { button.disabled = true; button.textContent = "正在采用…"; }
  try {
    const result = await api(`/api/instruments/${encodeURIComponent(instrument.market)}/${encodeURIComponent(instrument.symbol)}/discipline-drafts/${encodeURIComponent(analysisId)}/apply`, { method: "POST", body: JSON.stringify({ confirmed: true }) });
    const filledCount = Object.keys(result.filled_conditions || {}).length;
    toast(watchMode
      ? (filledCount ? "已采用建仓纪律；空缺的观察条件已按行动卡补充" : "已采用建仓纪律；已有观察条件保持不变")
      : "已采用候选纪律；后续盘中分析会使用这一已确认版本");
    await loadAll();
    await openInstrument(instrument.market, instrument.symbol);
  } catch (error) {
    if (button) { button.disabled = false; button.textContent = "采用这份草案"; }
    toast(userFacingError(error, "候选纪律暂时无法采用，请稍后重试"));
  }
}

function renderAuthIdentity() {
  const root = $("#auth-identity");
  const nav = $("#nav-settings");
  if (!root) return;
  const user = window.InvestmentAuth?.currentUser?.();
  if (!window.InvestmentAuth?.isRequired?.() || !user) {
    root.hidden = true;
    root.innerHTML = "";
    if (nav) nav.hidden = true;
    return;
  }
  if (nav) nav.hidden = false;
  const name = user.name || user.email || "已登录用户";
  const avatar = user.picture ? `<img src="${escapeHtml(user.picture)}" alt="" referrerpolicy="no-referrer" />` : "";
  root.innerHTML = `${avatar}<b title="${escapeHtml(user.email || name)}">${escapeHtml(name)}</b><button class="auth-sign-out" type="button">退出登录</button>`;
  root.hidden = false;
  root.querySelector(".auth-sign-out")?.addEventListener("click", async () => {
    try { await window.InvestmentAuth.signOut(); } catch (error) { toast(userFacingError(error, "退出登录未完成，请稍后重试")); }
  });
}

function renderCredentialState(credentials) {
  const badge = $("#credential-state");
  const endpoint = $("#credential-endpoint");
  const modelSelect = $("#model-select");
  if (!badge) return;
  const configured = Boolean(credentials?.configured);
  badge.textContent = configured ? "已配置模型密钥" : "尚未配置";
  badge.className = `credential-state ${configured ? "configured" : "missing"}`;
  if (endpoint) endpoint.textContent = credentials?.model_base_url || window.InvestmentAuth?.modelBaseUrl?.() || "—";
  if (modelSelect && credentials?.model) modelSelect.value = credentials.model;
}

async function loadSession() {
  if (!window.InvestmentAuth?.isRequired?.()) return;
  try {
    state.auth = await api("/api/auth/session");
    renderCredentialState(state.auth.credentials);
    ensureCredentialGate();
  } catch (error) {
    toast("无法读取账号信息，请稍后重试");
  }
}

function ensureCredentialGate() {
  const configured = Boolean(state.auth?.credentials?.configured);
  const existing = document.getElementById("credential-gate-backdrop");
  if (configured) {
    if (existing) existing.remove();
    return;
  }
  if (existing) return;
  const backdrop = document.createElement("div");
  backdrop.id = "credential-gate-backdrop";
  backdrop.className = "modal-backdrop";
  backdrop.innerHTML = `<section class="modal-card" role="dialog" aria-modal="true">
    <h2>首次使用，请先配置模型密钥</h2>
    <p>模型密钥加密保存在你的个人工作区，只在执行分析时注入进程，不会返回浏览器。未配置密钥时无法发起任何分析。</p>
    <div class="credential-form">
      <input id="credential-gate-input" type="password" autocomplete="off" placeholder="粘贴你的模型 API Key" />
      <button class="primary-button" id="credential-gate-save" type="button">保存并开始使用</button>
    </div>
    <small>密钥不写入报告、日志与 Git；保存后仅显示尾号。后续可在「密钥」页修改或清除。</small>
  </section>`;
  document.body.appendChild(backdrop);
  const input = backdrop.querySelector("#credential-gate-input");
  const button = backdrop.querySelector("#credential-gate-save");
  const submit = async () => {
    const value = input.value.trim();
    if (!value) { toast("请先填写模型 API Key"); return; }
    button.disabled = true;
    try {
      const result = await api("/api/auth/credentials", { method: "POST", body: JSON.stringify({ model_api_key: value }) });
      state.auth = state.auth || {};
      state.auth.credentials = { configured: result.configured, model_base_url: result.model_base_url };
      renderCredentialState(state.auth.credentials);
      backdrop.remove();
      toast(`模型密钥已保存（${result.hint}）`);
    } catch (error) {
      toast(userFacingError(error, "模型密钥暂时无法保存，请稍后重试"));
    } finally {
      button.disabled = false;
    }
  };
  button.addEventListener("click", submit);
  input.addEventListener("keydown", (event) => { if (event.key === "Enter") submit(); });
}

async function submitCredential(apiKey) {
  const save = $("#credential-save");
  const clear = $("#credential-clear");
  [save, clear].forEach((button) => { if (button) button.disabled = true; });
  try {
    const payload = { model_api_key: apiKey };
    const modelSelect = $("#model-select");
    if (modelSelect && apiKey !== null) payload.model = modelSelect.value;
    const result = await api("/api/auth/credentials", { method: "POST", body: JSON.stringify(payload) });
    $("#credential-input").value = "";
    state.auth = state.auth || {};
    state.auth.credentials = { configured: result.configured, model_base_url: result.model_base_url, model: result.model };
    renderCredentialState(state.auth.credentials);
    ensureCredentialGate();
    toast(result.configured ? `模型密钥已保存（${result.hint}）` : "模型密钥已清除");
  } catch (error) {
    toast(userFacingError(error, "模型密钥暂时无法保存，请稍后重试"));
  } finally {
    [save, clear].forEach((button) => { if (button) button.disabled = false; });
  }
}

async function submitModelSelection() {
  const modelSelect = $("#model-select");
  if (!modelSelect) return;
  try {
    const result = await api("/api/auth/credentials", { method: "POST", body: JSON.stringify({ model: modelSelect.value }) });
    state.auth = state.auth || {};
    state.auth.credentials = { ...state.auth.credentials, model: result.model };
    renderCredentialState(state.auth.credentials);
    toast(`已切换到 ${result.model}`);
  } catch (error) {
    toast(userFacingError(error, "模型切换暂时无法保存，请稍后重试"));
  }
}

async function loadAll() {
  try {
    [state.health, state.dashboard, state.trendMonitor, { items: state.analyses }] = await Promise.all([api("/api/health"), api("/api/dashboard"), api("/api/trend-monitor"), api("/api/analyses")]);
    renderStatus(); renderOverview(); renderLiveAnalyses(); renderHistory();
  } catch (error) { toast("无法连接本机服务，请确认服务已启动后刷新页面"); }
}

document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
document.querySelectorAll(".market-tab").forEach((button) => button.addEventListener("click", () => { state.market = button.dataset.market; document.querySelectorAll(".market-tab").forEach((node) => node.classList.toggle("active", node === button)); loadMarket(); }));
$("#add-position").addEventListener("click", () => showInstrumentSearchModal({ mode: "position", market: state.market }));
$("#add-watch").addEventListener("click", showInstrumentSearchModal);
$("#record-transaction").addEventListener("click", showTransactionModal);
$("#analysis-form").addEventListener("submit", startAnalysis);
$("#search-analysis-target").addEventListener("click", () => showInstrumentSearchModal({ mode: "research", market: $("#analysis-market").value }));
$("#analysis-type").addEventListener("change", updateAnalysisForm);
$("#analysis-market").addEventListener("change", updateAnalysisForm);
$("#research-mode").addEventListener("change", updateAnalysisForm);
$("#close-review-network").addEventListener("change", updateAnalysisForm);
$("#poll-runs").addEventListener("click", loadAll);
$("#new-conversation")?.addEventListener("click", createConversation);
$("#conversation-form")?.addEventListener("submit", sendConversationMessage);
$("#cancel-conversation")?.addEventListener("click", cancelConversation);
document.querySelectorAll("[data-conversation-filter]").forEach((button) => button.addEventListener("click", () => switchConversationFilter(button.dataset.conversationFilter)));
$("#refresh-all").addEventListener("click", refreshGlobalControl);
[$("#history-market"), $("#history-status")].forEach((control) => control.addEventListener("change", () => {
  state.historyPage = 1;
  state.selectedAnalysis = null;
  renderHistory();
}));
document.querySelectorAll("[data-quick]").forEach((button) => button.addEventListener("click", () => { const [market, type] = button.dataset.quick.split(":"); $("#analysis-market").value = market; $("#analysis-type").value = type; updateAnalysisForm(); showView("studio"); }));
$("#credential-save")?.addEventListener("click", () => {
  const value = $("#credential-input").value.trim();
  if (!value) { toast("请先填写模型 API Key"); return; }
  submitCredential(value);
});
$("#credential-clear")?.addEventListener("click", () => submitCredential(null));
$("#model-select")?.addEventListener("change", submitModelSelection);

let booted = false;

async function boot() {
  const reportMatch = window.location.hash.match(/^#report=([^&]+)$/);
  if (reportMatch) {
    // 兜底入口：未登录访问 /reports/<id> 时服务端 302 跳到 /#report=<id>。
    // 登录后这里直接导航到 /reports/<id>，由服务端渲染完整报告 HTML，避免 SPA loading。
    window.location.replace(`/reports/${decodeURIComponent(reportMatch[1])}`);
    return;
  }
  renderAuthIdentity();
  if (!booted) {
    booted = true;
    updateAnalysisForm();
    updateGlobalRefreshControl();
    setInterval(() => { if (["studio", "history"].some((view) => $(`#view-${view}`).classList.contains("active"))) loadAll(); }, 10000);
  }
  await loadSession();
  await loadAll();
}

if (window.InvestmentAuth) {
  window.InvestmentAuth.start(boot);
} else {
  boot();
}

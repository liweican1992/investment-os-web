# Intraday Portfolio Analysis Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a combination-level intraday analysis that refreshes and freezes current market data, investigates only material intraday changes, and archives an action-focused report for A-share and US portfolios.

**Architecture:** Add `intraday` as a first-class `AnalysisJob` type. It uses the current market adapter to refresh the selected market before preflight confirmation, freezes positions/watchlist/indexes in the existing `context.json`, and invokes Codex with public-network access to verify material moves, company/ETF events, and industry drivers. It writes to the existing per-run archive only and never changes portfolio facts, trades, or watchlist conditions.

**Tech Stack:** Python 3 standard library HTTP server, file-first workspace archives, local Codex CLI, Vanilla JavaScript and CSS.

---

### Task 1: Define the intraday job contract and focused tests

**Files:**
- Create: `tests/test_intraday_analysis.py`
- Modify: `server.py:885-951`

**Step 1: Write failing tests**

Assert that `analysis_preflight(..., "intraday")` accepts A-share and US markets, marks a quote refresh before freeze, and does not enable any portfolio mutation path.

**Step 2: Run the focused test**

Run: `rtk python3 tests/test_intraday_analysis.py`

Expected: FAIL because `intraday` is not a supported analysis type.

**Step 3: Implement the minimal contract**

Accept `intraday`; set `refresh_before_freeze` for both markets; retain existing duplicate detection, preview and immutable context behavior.

**Step 4: Re-run focused test**

Run: `rtk python3 tests/test_intraday_analysis.py`

Expected: PASS.

### Task 2: Route refresh, freeze and Codex execution

**Files:**
- Modify: `server.py:1543-1815`
- Modify: `server.py:2369-2450`
- Create: `skills/investment-os-intraday-analysis/SKILL.md`
- Modify: `skills/manifest.json`

**Step 1: Extend server request routing**

On preflight and confirmed execution, refresh A-share through `refresh_a_share_quotes` and US through `refresh_us_market_indexes`; reuse a successful preflight refresh rather than fetching twice.

**Step 2: Add the intraday Codex prompt contract**

Require the bundled `$investment-os-intraday-analysis` contract before public-network verification of material moves/news/announcements/industry drivers. Keep frozen positions, costs, watchlist conditions and snapshot prices as the only portfolio facts. Require a concise report with intraday conclusion, only material action cards, observation-pool exceptions, items to verify before close, actions not to take, and a source trail.

**Step 3: Grant only the existing approved network profile**

Treat intraday like morning/research for `codex exec` sandbox configuration. Preserve the 15-minute timeout, execution logs and task directory isolation.

**Step 4: Run focused tests and syntax checks**

Run: `rtk python3 tests/test_intraday_analysis.py && rtk python3 -m py_compile server.py`

Expected: PASS.

### Task 3: Add the manual-desk interaction

**Files:**
- Modify: `index.html:64`
- Modify: `app.js:9-10,327-356,547-577,772-776`

**Step 1: Add an analysis type option**

Add `盘中分析` after the morning option. It exposes no deep-research inputs and does not show the close-review network checkbox.

**Step 2: Align copy and preflight behavior**

Explain that the action refreshes current market data and freezes it; submit copy says `刷新行情并开始盘中分析`; preflight shows a refresh action and only calls a market refresh for intraday/research/close-review as appropriate.

**Step 3: Surface intraday in all labels and history filters**

Add the same label mapping used by task details, history and instrument analysis history; filters accept it without changing archive association behavior.

**Step 4: Run browser syntax check**

Run: `rtk node --check app.js`

Expected: PASS.

### Task 4: Record SDD, release and verify the local server

**Files:**
- Modify: `docs/sdd/PRD.md`
- Modify: `docs/sdd/backlog.md`
- Modify: `docs/sdd/architecture.md`
- Modify: `README.md`
- Modify: `VERSION`
- Modify: `CHANGELOG.md`

**Step 1: Document IA-01**

Record that the task consumes a refreshed market snapshot plus portfolio/watchlist files, produces a normal immutable analysis archive and source trail, and never produces a trade, position or watchlist mutation. State that future cloud workers preserve the same `AnalysisJob` contract.

**Step 2: Run all verification**

Run: `rtk python3 -m unittest discover -s tests -v && rtk python3 -m py_compile server.py && rtk node --check app.js && rtk git diff --check`.

**Step 3: Safely restart and inspect**

Only after confirming no queued/running tasks, restart the local service and verify `/api/analysis-preflight` accepts an A-share and a US intraday payload without creating an analysis archive.

**Step 4: Commit**

Run: `rtk git commit -m "feat(IA-01): add intraday portfolio analysis"`.

## Scope guardrails

- No automatic scheduled monitoring, alerts, live streaming quotes, or trade execution.
- No full intraday charting or new market-data provider.
- No report body keyword scanning for historical association; existing archive-based history rules stay unchanged.

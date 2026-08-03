# Market Session Intraday Guard Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Prevent an A-share intraday analysis initiated after the regular close from silently bypassing the dedicated close-review workflow, while keeping US post-close analysis on the intraday route with clear copy.

**Architecture:** The local server derives a market-session state from the market's IANA timezone and regular session hours. `analysis_preflight` returns that state; A-share intraday work after a weekday 15:00 China close requires an explicit confirmation flag before a job can be created. The browser presents either a one-click switch to A-share close review or an explicit continuation; US after 16:00 New York time remains an intraday task labelled as post-close analysis.

**Tech Stack:** Python 3 standard library (`zoneinfo`), file-first `AnalysisJob` API, Vanilla JavaScript.

---

### Task 1: Define session state and confirmation tests

**Files:**
- Create: `tests/test_market_session_guard.py`
- Modify: `server.py:80-110,885-965`

1. Write failing tests for Friday 15:00 Asia/Shanghai and Friday 16:00 America/New_York session states.
2. Add a pure, timezone-aware session helper. It distinguishes regular, post-close and non-trading weekday/weekend states without claiming to be an exchange holiday calendar.
3. Extend intraday preflight with an A-share post-close confirmation requirement and test that confirmed continuation succeeds.
4. Run `rtk python3 tests/test_market_session_guard.py`.

### Task 2: Add the preflight choice UI

**Files:**
- Modify: `app.js:515-600`

1. For intraday requests, fetch unrefreshed preflight session state before market refresh.
2. When A-share post-close needs confirmation, show a modal with “切换至收盘复盘” and “仍按盘中分析”. The switch changes the current form selection; continuation adds the explicit confirmation flag.
3. For US post-close, retain the intraday route and surface a preflight notice that it is a post-close analysis rather than an A-share review.
4. Run `rtk node --check app.js`.

### Task 3: Document and release

**Files:**
- Modify: `docs/sdd/PRD.md`
- Modify: `docs/sdd/backlog.md`
- Modify: `docs/sdd/architecture.md`
- Modify: `README.md`
- Modify: `VERSION`
- Modify: `CHANGELOG.md`

1. Record IA-02's market-specific guardrail, data boundary and future cloud portability.
2. Run full tests, Python/JS syntax validation and `rtk git diff --check`.
3. With no active analyses, restart the local server and verify preflight returns market-session state without creating an archive.
4. Commit with `feat(IA-02): guide intraday analysis at market close`.

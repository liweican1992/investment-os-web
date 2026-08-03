# Intraday Action Report Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Turn the web intraday report into a complete portfolio action brief that preserves user-maintained holding rules, adds usable intraday market facts, and keeps each conclusion auditable.

**Architecture:** The market refresh normalizes available intraday quote fields (open/high/low/volume) into the immutable snapshot. A pure server helper derives portfolio day value change from only that snapshot, while user-maintained `intraday_plan` text stays on the position and is frozen as policy context. The bundled intraday skill and server prompt require an all-holdings action card and a short, exception-only watchlist section.

**Tech Stack:** Python 3 standard library, Sina quote feed, Vanilla JavaScript, Markdown-based Codex Skill, unittest.

---

### Task 1: Freeze richer intraday facts and position policy

**Files:**
- Modify: `server.py:1200-1370,2191-2215`
- Modify: `app.js:170-250`
- Modify: `styles.css`
- Test: `tests/test_intraday_analysis.py`

1. Add a failing test for normalized A-share quote fields and a pure intraday portfolio summary using adjacent previous closes.
2. Extend `fetch_a_share_market` with open, high, low, volume and turnover when supplied by Sina; preserve all existing quote fields.
3. Add `intraday_action_context(data)` which derives total current value, previous-close value, day change/value percent, per-position contribution and rules from frozen positions/quotes without reading an old report.
4. Persist a user-editable `intraday_plan` with each position. Render it as an expandable “盘中纪律 / 收盘前验证” field below the normal holding row; auto-save it with the existing editor.
5. Run `rtk python3 -m unittest tests/test_intraday_analysis.py -v`.

### Task 2: Require the action-oriented report contract

**Files:**
- Modify: `skills/investment-os-intraday-analysis/SKILL.md`
- Modify: `server.py:1672-1700`
- Modify: `tests/test_intraday_analysis.py`

1. Add a failing prompt assertion for the frozen `intraday_action_context` and complete holdings coverage.
2. Replace the three-item-only contract with: conclusion, market/portfolio move, all-holdings action table, exception-only watchlist, explicit non-actions, and data note.
3. Require each holding to state snapshot, user rule or an explicit “rule not configured” gap, current discipline and a closing verification item. Do not infer user rules from old reports.
4. Keep news/announcement investigation and `research-sources.md` requirements for material moves, but prevent unknown causes from displacing the portfolio action card.
5. Run `rtk python3 -m unittest tests/test_intraday_analysis.py -v`.

### Task 3: Document, release, and review a real run

**Files:**
- Modify: `docs/sdd/PRD.md`
- Modify: `docs/sdd/backlog.md`
- Modify: `docs/sdd/architecture.md`
- Modify: `README.md`
- Modify: `VERSION`
- Modify: `CHANGELOG.md`

1. Record the action-report data contract: policy is user-maintained fact; day move is a frozen derived fact; source research is explanatory only.
2. Run all tests, Python/JS syntax checks, and `rtk git diff --check`.
3. Start a real A-share intraday task through the local API, poll it to completion, and inspect its report, frozen context, and sources. Do not alter transactions or positions apart from the newly added policy field if the user explicitly supplies one.
4. Fix any report-contract or archive regression found in that review; rerun verification.
5. Commit the code and documentation with a version/tag after the reviewed report is accepted.

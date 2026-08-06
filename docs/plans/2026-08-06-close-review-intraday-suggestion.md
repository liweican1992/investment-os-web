# Close Review Intraday Suggestion Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** When A-share or US regular trading is in progress and the user selects close review, suggest switching to intraday analysis without blocking an intentional close review.

**Architecture:** Reuse the existing server-side `market_session_state()` as the single time-zone-aware source of session hints. Mark regular sessions with `recommended_analysis_type: "intraday"`; the frontend performs one no-refresh preflight before a close-review run, opens a two-choice modal when that recommendation is present, and only refreshes/freeze quotes after the user chooses. No analysis task is created before that choice.

**Tech Stack:** Python 3 standard library HTTP server, vanilla JavaScript, `unittest`, Node.js assertion tests.

---

## Scope and acceptance criteria

- Applies to both `a-share` and `us`.
- Only applies when `market_session_state().phase == "regular"`.
- Selecting `close-review` during a regular session opens a modal before quote refresh or task creation.
- Primary action: `切换为盘中分析`; updates the form selection and opens the intraday preflight with a fresh quote request.
- Secondary action: `仍按收盘复盘`; keeps the close-review selection and opens the close-review preflight with a fresh quote request.
- Lunch break, pre-market, post-close, weekends and other off-hours do not show this prompt.
- Existing post-close intraday guard remains unchanged.
- This is a suggestion only: server-side close-review remains allowed during a regular session.
- Do not create a real analysis task, modify `/Users/cc/Documents/InvestmentOS`, push, tag or change the version.

### Task 1: Define the session recommendation contract

**Files:**
- Modify: `server.py:146-190`
- Test: `tests/test_market_session_guard.py`

**Step 1: Write failing tests**

Add tests proving:

```python
def test_a_share_regular_session_recommends_intraday(self):
    session = server.market_session_state(
        "a-share",
        datetime(2026, 8, 6, 10, 30, tzinfo=ZoneInfo("Asia/Shanghai")),
    )
    self.assertEqual(session["phase"], "regular")
    self.assertEqual(session["recommended_analysis_type"], "intraday")

def test_us_regular_session_recommends_intraday(self):
    session = server.market_session_state(
        "us",
        datetime(2026, 8, 5, 11, 0, tzinfo=ZoneInfo("America/New_York")),
    )
    self.assertEqual(session["recommended_analysis_type"], "intraday")

def test_a_share_lunch_break_does_not_recommend_intraday(self):
    session = server.market_session_state(
        "a-share",
        datetime(2026, 8, 6, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
    )
    self.assertIsNone(session["recommended_analysis_type"])
```

Keep the existing post-close recommendation tests.

**Step 2: Run the focused test and verify failure**

Run:

```bash
rtk python3 -m unittest discover -s tests -p 'test_market_session_guard.py'
```

Expected: regular-session recommendation assertions fail because the field is currently `None`.

**Step 3: Implement the minimal server contract**

For the `regular` branch of `market_session_state()`, return:

```python
{
    **base,
    "phase": "regular",
    "is_regular_session": True,
    "recommended_analysis_type": "intraday",
    "notice": f"{config['label']}处于常规交易时段；如需判断当前持仓异动，建议使用盘中分析。",
}
```

Do not add a backend error or confirmation field for close review.

**Step 4: Run focused tests**

Expected: all market-session tests pass, including the existing post-close intraday guard.

### Task 2: Add the non-blocking frontend choice

**Files:**
- Modify: `app.js:635-675`
- Test: `tests/test_preflight_ui.js`

**Step 1: Write failing UI contract tests**

Extend the Node regression test to assert that the new choice function:

- renders `当前正在交易`;
- renders buttons `切换为盘中分析` and `仍按收盘复盘`;
- uses `preflight.market_session.notice`;
- changes `#analysis-type` to `intraday` only on the switch path;
- calls `loadAnalysisPreflight(..., true)` after either choice;
- is invoked from `startAnalysis()` only when the selected type is `close-review` and `recommended_analysis_type === "intraday"`.

**Step 2: Run the Node test and verify failure**

Run:

```bash
rtk node tests/test_preflight_ui.js
```

Expected: failure because the close-review session choice does not exist.

**Step 3: Implement the choice modal**

Add a focused function such as:

```javascript
function showCloseReviewSessionChoice(payload, preflight) {
  const label = marketLabel[payload.market] || payload.market;
  const notice = escapeHtml(preflight.market_session?.notice || `${label}处于常规交易时段；建议使用盘中分析。`);
  openModal(`...`);

  $("#continue-close-review").addEventListener("click", () => {
    closeModal();
    void loadAnalysisPreflight(payload, true).catch((error) => toast(error.message));
  });

  $("#switch-to-intraday").addEventListener("click", () => {
    $("#analysis-type").value = "intraday";
    updateAnalysisForm();
    const intradayPayload = { ...payload, analysis_type: "intraday", network_supplement: false };
    closeModal();
    void loadAnalysisPreflight(intradayPayload, true).catch((error) => toast(error.message));
  });
}
```

In `startAnalysis()`, before the normal quote-refresh preflight:

```javascript
if (analysisType === "close-review") {
  const sessionPreflight = await api("/api/analysis-preflight", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (sessionPreflight.market_session?.recommended_analysis_type === "intraday") {
    showCloseReviewSessionChoice(payload, sessionPreflight);
    return;
  }
}
```

Preserve the existing `intraday` post-close branch exactly in behavior.

**Step 4: Run focused UI tests**

Expected: `preflight UI regression tests passed`.

### Task 3: Regression verification and commit

**Files:**
- Review: `server.py`
- Review: `app.js`
- Review: `tests/test_market_session_guard.py`
- Review: `tests/test_preflight_ui.js`
- Include: `docs/plans/2026-08-06-close-review-intraday-suggestion.md`

**Step 1: Run focused tests**

```bash
rtk python3 -m unittest discover -s tests -p 'test_market_session_guard.py'
rtk node tests/test_preflight_ui.js
```

**Step 2: Run the full verification matrix**

```bash
rtk python3 -m unittest discover -s tests -p 'test*.py'
rtk python3 -m py_compile server.py
rtk node --check app.js
rtk git diff --check
```

Expected: all commands pass.

**Step 3: Inspect the final diff**

Confirm no report-generation Skill, workspace data, task archive, version file or unrelated feature changed.

**Step 4: Commit once**

```bash
rtk git add server.py app.js tests/test_market_session_guard.py tests/test_preflight_ui.js docs/plans/2026-08-06-close-review-intraday-suggestion.md
rtk git commit -m "feat(ui): suggest intraday analysis during market hours"
```

Stop after the commit. Do not deploy, restart, push or tag; Sol performs independent review and deployment.

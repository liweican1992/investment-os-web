# Instrument Analysis History Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Turn the instrument dossier's single “related analysis” row into a reliable, filterable analysis timeline that distinguishes frozen-input association from an explicit target research task.

**Architecture:** Build the timeline by scanning immutable analysis `record.json` and `context.json` archives; no separate page database or NLP extraction is introduced. A task is associated when the instrument is the direct research target, appears in frozen positions, appears in the frozen watchlist, or is declared in a future `insights.json`. The API returns association metadata and compact display summaries; the browser filters locally and always links back to the original task/report.

**Tech Stack:** Python 3 standard library, immutable JSON task archives, Vanilla JavaScript, CSS.

**Specification:** `docs/sdd/PRD.md` (RM-01, RM-02, DL-01), `docs/sdd/architecture.md` (Analysis archive and reference integrity).

---

### Task 1: Define and test archive association rules

**Files:**
- Create: `tests/test_instrument_analysis_history.py`
- Modify: `server.py`

1. Write failing tests using a temporary workspace with direct-target, frozen-position, frozen-watchlist and unrelated analysis records.
2. Add a pure server-side association reader that uses `market + canonical_symbol` and returns a stable association type and human-readable label.
3. Include completed, failed and archived entries without reading or changing report bodies; missing/corrupt context is represented as unknown, not guessed.
4. Run `rtk python3 tests/test_instrument_analysis_history.py` and confirm direct target sorts before same-time input associations.
5. Commit: `test(RM-02): cover instrument analysis associations`.

### Task 2: Extend the dossier API and timeline UI

**Files:**
- Modify: `server.py`
- Modify: `app.js`
- Modify: `styles.css`

1. Return chronological analysis entries with association type, analysis type, research mode, status, compact status detail and archival link state.
2. Replace the two-column “关联分析” mini-list with a dedicated full-width “分析历史” section, count, type filters and empty states.
3. Render a direct-target/冻结持仓/冻结观察池/结构化提及 label on every row; keep report opening and analysis-record navigation.
4. Filter only the fetched dossier history; do not start new tasks, refresh market data or mutate archive data.
5. Run `rtk python3 -m py_compile server.py`, `rtk node --check app.js` and manually inspect the dossier at desktop and mobile widths.
6. Commit: `feat(RM-02): add filterable instrument analysis history`.

### Task 3: Document the provenance contract and release

**Files:**
- Modify: `docs/sdd/PRD.md`
- Modify: `docs/sdd/architecture.md`
- Modify: `docs/sdd/backlog.md`
- Modify: `README.md`
- Modify: `VERSION`
- Modify: `CHANGELOG.md`

1. Record that first-version history is archive-input association, while future `insights.json` enables an exact “explicitly discussed” relationship.
2. Make clear that reports remain immutable and are never keyword-scanned or rewritten for association.
3. Run focused tests, full syntax checks, `rtk git diff --check`, and verify unrelated personal workspace files are unmodified.
4. Update the version/changelog and mark the first slice verified only after the checks pass.
5. Commit: `docs(RM-02): record analysis-history verification`.

# Research Memory Hub Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make historical research reusable by adding a local, auditable instrument dossier and explicit context manifest without weakening existing portfolio and analysis-archive boundaries.

**Architecture:** Keep the Python standard-library server, vanilla browser client and filesystem workspace. Build a rebuildable `research-memory/` index from immutable analysis archives plus live portfolio/journal references; generate optional structured insights beside each completed run; require user-visible context selection before a new single-instrument research task.

**Tech Stack:** Python 3 standard library HTTP server, filesystem JSON/JSONL/Markdown artifacts, vanilla JavaScript/CSS, Codex CLI.

**Specification:** `docs/sdd/PRD.md` (RM-01, RM-02, RM-04) and `docs/sdd/architecture.md`.

---

### Task 1: Establish the research-memory file contract

**Files:**
- Modify: `server.py`
- Create: `tests/test_research_memory.py`
- Modify: `docs/sdd/architecture.md`

1. Write failing tests for canonical A-share and US symbols, stable `InstrumentKey`, and a no-data instrument index.
2. Run `rtk python3 -m unittest tests/test_research_memory.py -v`; confirm the helpers are absent/failing.
3. Add minimal `canonical_symbol()`, `instrument_key()`, `research_memory_paths()` and atomic JSON write/read helpers.
4. Re-run the focused tests; expect pass. Add malformed JSON and unsupported-market cases.
5. Commit: `git add server.py tests/test_research_memory.py docs/sdd/architecture.md && git commit -m "feat(RM-01): define research memory contract"`.

### Task 2: Build a rebuildable instrument index

**Files:**
- Modify: `server.py`
- Modify: `tests/test_research_memory.py`

1. Write failing fixtures containing portfolios, journal records and two analysis archives for one instrument.
2. Implement `rebuild_instrument_index(paths)` to derive references rather than storing copied portfolio values; ignore unreadable/deleted archives safely.
3. Implement `GET /api/instruments` and `GET /api/instruments/<instrument-key>` with market/status filters and deterministic reverse-time ordering.
4. Test that deleting an archive removes its reference after rebuild and never changes the Journal/Portfolio fixture.
5. Run `rtk python3 -m unittest tests/test_research_memory.py -v`; commit `feat(RM-01): add rebuildable instrument dossier index`.

### Task 3: Persist safe structured insights after completed analysis

**Files:**
- Modify: `server.py`
- Modify: `tests/test_research_memory.py`
- Modify: `docs/sdd/PRD.md`

1. Write failing tests for valid JSON fenced in `result.md`, no structured block, invalid JSON and source-reference preservation.
2. Add an explicit report output contract for `insights.json`; parse only a bounded, schema-validated block written by the Skill. Set `parse_status` to `unavailable`/`invalid` instead of inferring fields from prose.
3. Write `insights.json` in the completed run directory and update/rebuild the index. Do not modify historical reports that lack the block.
4. Test an archive with no insights remains readable and a bad block cannot create fabricated conditions or decisions.
5. Run focused tests plus `rtk python3 -m py_compile server.py`; commit `feat(RM-02): archive structured research insights`.

### Task 4: Add context-preview and context-manifest contracts

**Files:**
- Modify: `server.py`
- Modify: `tests/test_research_memory.py`
- Modify: `docs/sdd/architecture.md`

1. Write failing tests for `POST /api/context-preview`: target facts are required, only same-instrument recent insights are candidates, and unselected records are excluded.
2. Implement a strict candidate limit (for example, 5 recent completed insights and 5 open decisions) and return source run IDs, timestamps and concise summaries—not full report text.
3. Extend analysis creation to accept selected candidate IDs and persist `context_manifest` inside the new immutable `context.json`.
4. Reject IDs not returned for the selected instrument/market, duplicate IDs and stale/missing archives with clear user-facing errors.
5. Run tests and commit `feat(RM-04): persist explicit skill context manifests`.

### Task 5: Add the instrument dossier and context-selection UI

**Files:**
- Modify: `index.html`
- Modify: `app.js`
- Modify: `styles.css`
- Modify: `report-links.css`

1. Add a failing/manual browser acceptance checklist to `docs/sdd/backlog.md`: open dossier from a holding, watchlist item and report; all paths resolve to the same screen.
2. Add an “标的档案” entry point and dossier screen with current state, research timeline, insights, source/analysis links and empty/error states.
3. Before deep research confirmation, show selected context items, their source/date/summary and individual removal controls. Keep user facts visibly separate from optional history.
4. Ensure responsive layout: report preview retains readable width; task status remains owned by analysis records rather than duplicated by dossier cards.
5. Run `rtk node --check app.js`, visually test desktop and a narrow viewport, then commit `feat(RM-01): add instrument dossier and context picker`.

### Task 6: Regression, migration and release

**Files:**
- Modify: `README.md`
- Modify: `CHANGELOG.md`
- Modify: `VERSION`
- Modify: `docs/sdd/backlog.md`

1. Add regression tests for old workspaces with no `research-memory/`, old archives with no insights, and archive deletion/retry behavior.
2. Run `rtk python3 -m unittest discover -v`, `rtk python3 -m py_compile server.py`, `rtk node --check app.js`, and `rtk git diff --check`.
3. Run a no-write local API smoke test for instrument listing/context preview. Create no live market-research task without user confirmation.
4. Update changelog, version and Backlog status with actual verification commands/results; do not claim a test that did not run.
5. Commit the release and create the version tag after user acceptance.


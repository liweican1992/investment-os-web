# Research Task Service Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Turn the local analysis runner into an observable, mode-aware research task service with preflight capability checks, frozen research data bundles, serialized execution, structured metadata, and actionable errors.

**Architecture:** Keep the existing local-first Python server and filesystem workspace. Add a preflight data-preparation layer that persists a data bundle beside each run, then enqueue the immutable run for a single local worker. The worker invokes Codex with a mode-specific contract, records execution metadata and source status, and the UI presents readiness, task status, and failure summaries.

**Tech Stack:** Python 3 standard library HTTP server and queue, filesystem JSON/Markdown artifacts, vanilla JavaScript/CSS, Codex CLI.

---

### Task 1: Define research-mode contracts and execution profile

**Files:**
- Modify: `server.py`
- Test: `tests/test_server.py`

1. Add explicit per-mode required data categories, primary Skills, output sections, and market restrictions.
2. Add an execution profile containing model selection, read-only intent, CLI version, and source policy; persist it with every run.
3. Test invalid mode/market combinations and the generated mode contract.

### Task 2: Add capability probe and frozen research data bundle

**Files:**
- Modify: `server.py`
- Test: `tests/test_server.py`

1. Probe local Codex/OpenBB availability and configured public-source reachability without requiring API keys.
2. Build a mode-aware research bundle that contains target quote, current market snapshot, source status, fundamentals/announcement placeholders or data, and explicit gaps.
3. Persist `research-data.json` before queueing and attach its readiness state to preflight.
4. Test that preflight reports unavailable required categories instead of allowing silent degradation.

### Task 3: Serialize jobs and expose task lifecycle

**Files:**
- Modify: `server.py`
- Test: `tests/test_server.py`

1. Replace one-thread-per-request execution with a single local queue.
2. Add queued/running/cancel-requested/completed/failed lifecycle fields and retry metadata.
3. Permit cancellation of queued tasks and one safe retry of failed tasks from immutable inputs.
4. Persist structured execution/error summaries.

### Task 4: Make prompts and artifacts mode-aware

**Files:**
- Modify: `server.py`
- Test: `tests/test_server.py`

1. Pass the frozen research bundle and explicit mode output contract to Codex.
2. Require a source table and a structured end-of-report decision block.
3. Save `result-meta.json` with Skill, sources, capability state, model/profile, and normalized outcome.

### Task 5: Surface readiness, logs, and metadata in the UI

**Files:**
- Modify: `index.html`
- Modify: `app.js`
- Modify: `styles.css`, `report-links.css`

1. Show a mode-specific data-readiness card before confirmation.
2. Add queue status, cancel/retry actions, and concise error classification to the analysis archive.
3. Extend CLI history with the effective profile, frozen data bundle, source status, and result metadata links.
4. Verify desktop and mobile views with the local browser.

### Task 6: Verify and release

**Files:**
- Modify: `README.md`, `CHANGELOG.md`, `VERSION`

1. Run Python unit tests, syntax checks, and diff validation.
2. Run a no-write preflight for each research mode and inspect a queued test task without dispatching a market order.
3. Visually verify the studio and analysis-history flows.
4. Commit and tag the release.

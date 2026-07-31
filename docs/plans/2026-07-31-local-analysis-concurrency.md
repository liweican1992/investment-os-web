# Local Analysis Concurrency Implementation Plan

**Goal:** Let the local Investment OS run two independent Codex analysis jobs by default without weakening task archive isolation, and provide a bounded configuration path for lower- or higher-capacity machines.

**Architecture:** Keep the existing in-process `queue.Queue` and immutable per-run directories. At server start, create a bounded number of daemon consumers; every consumer retrieves exactly one queue item and runs the existing executor, so the executor and archive contract do not change. The capacity is controlled by `INVESTMENT_OS_ANALYSIS_CONCURRENCY` with a default of 2 and a hard 1–4 range.

**Specification:** `docs/sdd/PRD.md` (OPS-01) and `docs/sdd/architecture.md` (local execution concurrency).

## Tasks

1. Add a pure configuration reader with default/fallback/clamping behavior and tests for it.
2. Start one uniquely named worker per configured capacity; preserve the existing start lock and one-task-per-worker queue semantics.
3. Surface capacity alongside waiting queue depth in health/dashboard APIs and use accurate task status copy.
4. Document the operational boundary, update release notes, and run focused tests, syntax checks and whitespace validation.

## Verification

- `rtk python3 tests/test_analysis_concurrency.py`
- `rtk python3 tests/test_instrument_analysis_history.py`
- `rtk python3 -m py_compile server.py`
- `rtk node --check app.js`
- `rtk git diff --check`

## Result

Completed in v0.6.14. The default local capacity is two; individual analysis archives remain isolated and users can set capacity to 1–4 before starting the service.

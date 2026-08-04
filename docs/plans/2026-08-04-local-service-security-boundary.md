# Local Service Security Boundary Implementation Plan

> **For Luna (gpt-5.6-luna, xhigh):** REQUIRED SUB-SKILL: use `executing-plans` to implement this plan task-by-task and stop at the review checkpoints.

**Goal:** Ship v0.7.5 as a local-only security hardening release that prevents repository/source disclosure, rejects unsafe cross-origin mutations and oversized payloads, and makes retry/regeneration preserve the original analysis execution semantics.

**Architecture:** Keep the existing standard-library HTTP server and file-based workspace. Replace `SimpleHTTPRequestHandler`'s implicit project-root fallback with an explicit public-asset allowlist, add a small HTTP request guard layer, and centralize replayable analysis fields so retry/regeneration clone frozen execution intent rather than reconstructing it ad hoc. Do not add authentication or claim cloud readiness; non-loopback serving remains outside the local product boundary and belongs to CLOUD-01/CLOUD-02.

**Tech Stack:** Python 3 standard library (`http.server`, `urllib`, `threading`, `unittest`), vanilla JavaScript/CSS, JSON workspace files, SDD Markdown.

**Working rules:**

- Work in `/Users/cc/Desktop/CodeX/investment-os-web` on the current checkout.
- Read `/Users/cc/.codex/RTK.md`; every shell command must begin with `rtk`.
- Use `apply_patch` for source/document edits.
- Preserve user workspace data. Tests must use `tempfile.TemporaryDirectory()` and ephemeral port `0`.
- Do not start real Codex analyses, alter `/Users/cc/Documents/InvestmentOS`, push, or create a git tag.
- Commit each completed task with the requirement ID `SEC-01` in the message.

---

## SDD decisions

1. **Local trust boundary:** v0.7.5 is supported only on loopback hosts (`127.0.0.1`, `localhost`, `::1`). Public/cloud serving requires a separate authenticated gateway, tenant-scoped workspace, isolated executor, and secrets model.
2. **Public web surface:** only `/`, `/index.html`, `/app.js`, `/styles.css`, `/report-links.css`, and `/market-snapshot.css` are public static files. Reports and logs remain available only through their existing validated routes. Everything else returns `404`; path traversal and hidden/source paths never fall through to filesystem serving.
3. **Mutation origin:** `POST`, `DELETE`, and `OPTIONS` requests carrying an `Origin` header are accepted only when the origin host/port matches the request `Host`. Requests without `Origin` remain available to same-machine CLI/tests. `Origin: null`, malformed origins, and foreign origins return `403` before reading or mutating workspace data.
4. **Payload limits:** JSON request bodies are capped at 1 MiB. Invalid/missing/negative `Content-Length`, non-JSON bodies, invalid UTF-8/JSON, non-object roots, excessive nesting, oversized strings, and excessive collection sizes return deterministic `400` or `413` responses without mutation.
5. **Replay semantics:** retry/regeneration reuse the original frozen `context.json` and copy every execution-intent field from the source record, including network/profile/discipline preferences. Lifecycle fields (`id`, timestamps, status, retry/regeneration relationships) are freshly generated. The execution profile is preserved exactly when present and only recomputed for legacy records that lack it.

### Task 1: Record SEC-01 in the SDD

**Files:**

- Modify: `docs/sdd/PRD.md`
- Modify: `docs/sdd/architecture.md`
- Modify: `docs/sdd/backlog.md`

**Step 1: Add the requirement and acceptance criteria**

Add `SEC-01 本地服务安全边界` to the PRD and backlog with priority P0, target v0.7.5, status `in-progress`. The PRD acceptance criteria must explicitly cover:

- project/source/hidden/traversal paths are not served;
- only the six public assets above are reachable through static serving;
- foreign browser origins cannot mutate local data;
- oversized/malformed JSON is rejected before mutation;
- retry and full-report regeneration preserve original execution intent;
- non-loopback bind is refused in this release;
- no authentication/cloud-readiness claim is introduced.

**Step 2: Update the architecture boundary**

Document the allowlisted HTTP surface, request guards, replay-field contract, and the boundary between SEC-01 and CLOUD-01/CLOUD-02. State that missing `Origin` is intentionally accepted for local non-browser clients, while a present origin must be same-origin.

**Step 3: Check the documents**

Run:

```bash
rtk rg -n "SEC-01|静态|Origin|重试|非回环" docs/sdd
rtk git diff --check
```

Expected: SEC-01 appears in all three SDD files; no whitespace errors.

**Step 4: Commit**

```bash
rtk git add docs/sdd/PRD.md docs/sdd/architecture.md docs/sdd/backlog.md
rtk git commit -m "docs(SEC-01): define local service security boundary"
```

### Task 2: Add reusable HTTP integration-test infrastructure

**Files:**

- Create: `tests/test_http_security.py`
- Modify: `server.py`

**Step 1: Write the failing server-lifecycle test**

Create a `unittest.TestCase` helper that:

- creates a temporary workspace;
- calls a new `server.create_http_server(workspace, "127.0.0.1", 0)` factory;
- runs `serve_forever()` in a daemon thread;
- exposes `base_url` from `server.server_address`;
- shuts down and joins in cleanup.

First test `GET /api/health` and assert `200` plus `status == "ok"`.

**Step 2: Verify it fails**

Run:

```bash
rtk python3 -m unittest tests.test_http_security.HttpSecurityTests.test_health_endpoint_works_on_ephemeral_server -v
```

Expected: FAIL because `create_http_server` does not exist.

**Step 3: Add the minimal server factory**

In `server.py`, add:

```python
def create_http_server(workspace: Path, host: str, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(
        (host, port),
        lambda *handler_args, **kwargs: InvestmentHandler(
            *handler_args,
            directory=str(APP_ROOT),
            **kwargs,
        ),
    )
    server.paths = workspace_paths(workspace)  # type: ignore[attr-defined]
    return server
```

Use this factory from `main()` after `ensure_workspace()` and recovery. Do not start analysis workers from tests.

**Step 4: Verify it passes**

Run the single test again. Expected: PASS.

**Step 5: Commit**

```bash
rtk git add server.py tests/test_http_security.py
rtk git commit -m "test(SEC-01): add ephemeral HTTP server harness"
```

### Task 3: Replace implicit filesystem serving with a public-asset allowlist

**Files:**

- Modify: `server.py`
- Modify: `tests/test_http_security.py`

**Step 1: Write failing allowlist and disclosure tests**

Add tests asserting:

- `/`, `/index.html`, `/app.js`, `/styles.css`, `/report-links.css`, `/market-snapshot.css` return `200` with appropriate content types;
- `/.git/config`, `/server.py`, `/../server.py`, `/%2e%2e/server.py`, `/README.md`, `/skills/manifest.json`, and an unknown path do not return file contents and return `404`;
- query strings on allowed assets still work;
- `HEAD /server.py` is not an alternate disclosure path.

Use `urllib.request` and capture `HTTPError.code`; never inspect the developer's real `.git` file in the test.

**Step 2: Verify the disclosure test fails**

Run:

```bash
rtk python3 -m unittest tests.test_http_security.HttpSecurityTests.test_private_project_files_are_not_served -v
```

Expected: FAIL because the current `super().do_GET()` serves project files.

**Step 3: Implement explicit static serving**

Add immutable constants near `APP_ROOT`:

```python
PUBLIC_ASSETS = {
    "/": (APP_ROOT / "index.html", "text/html; charset=utf-8"),
    "/index.html": (APP_ROOT / "index.html", "text/html; charset=utf-8"),
    "/app.js": (APP_ROOT / "app.js", "text/javascript; charset=utf-8"),
    "/styles.css": (APP_ROOT / "styles.css", "text/css; charset=utf-8"),
    "/report-links.css": (APP_ROOT / "report-links.css", "text/css; charset=utf-8"),
    "/market-snapshot.css": (APP_ROOT / "market-snapshot.css", "text/css; charset=utf-8"),
}
```

Add `send_public_asset(path)` that reads only the mapped path, sets `Content-Type`, `Content-Length`, `X-Content-Type-Options: nosniff`, and sends `404` JSON when missing. At the end of `do_GET`, call it only for an exact `parsed.path` match and otherwise send `404`. Never call `super().do_GET()`.

Override `do_HEAD` with the same allowlist semantics and no response body. Do not expose reports/logs through HEAD in this release.

**Step 4: Run the security tests**

```bash
rtk python3 -m unittest tests.test_http_security -v
```

Expected: all allowlist/disclosure tests PASS.

**Step 5: Commit**

```bash
rtk git add server.py tests/test_http_security.py
rtk git commit -m "fix(SEC-01): allowlist public web assets"
```

### Task 4: Add same-origin mutation checks and JSON payload limits

**Files:**

- Modify: `server.py`
- Modify: `tests/test_http_security.py`

**Step 1: Write failing request-guard tests**

Add tests for:

- same-origin `POST /api/analysis-preflight` reaches normal validation;
- foreign `Origin`, `Origin: null`, and malformed origins return `403`;
- a foreign-origin request does not create files in the temporary workspace;
- missing `Origin` remains accepted for local API clients;
- body size `1_048_577` returns `413` without waiting for or reading the full body;
- invalid/negative/non-numeric `Content-Length`, invalid JSON, invalid UTF-8, JSON array root, excessive nesting, a string longer than 64 KiB, and a list longer than 10,000 items return `400` or `413` as specified;
- `OPTIONS` from a foreign origin returns `403` and does not emit permissive CORS headers.

For the declared oversized-body test, send only a small payload with the oversized `Content-Length`; the server must reject from the header before reading.

**Step 2: Verify representative tests fail**

```bash
rtk python3 -m unittest tests.test_http_security.HttpSecurityTests.test_foreign_origin_cannot_mutate_workspace tests.test_http_security.HttpSecurityTests.test_oversized_body_is_rejected_before_read -v
```

Expected: FAIL on the current server.

**Step 3: Implement request guards**

Add constants:

```python
MAX_REQUEST_BODY_BYTES = 1024 * 1024
MAX_JSON_DEPTH = 12
MAX_JSON_STRING_CHARS = 64 * 1024
MAX_JSON_COLLECTION_ITEMS = 10_000
```

Add dedicated exceptions for forbidden origin and oversized payload. Implement helpers that:

- parse `Origin` and `Host` with `urllib.parse`;
- allow no `Origin`;
- require an HTTP(S) origin with no credentials and exact normalized host/port match when present;
- validate JSON recursively without accepting booleans as collection sizes or silently truncating values.

Call the origin guard at the start of `do_POST`, `do_DELETE`, and `do_OPTIONS`, before `read_body()` or mutations. `do_OPTIONS` may return `204` for same-origin/local requests but must not add `Access-Control-Allow-Origin: *`.

Change `read_body()` to:

- require a valid integer `Content-Length` in `[0, MAX_REQUEST_BODY_BYTES]`;
- require `application/json` when a non-empty body is present;
- read exactly the declared size;
- decode UTF-8 and parse an object;
- apply structural limits.

Map forbidden origin to `403`, oversized body to `413`, and validation/JSON errors to `400` with concise Chinese error messages.

**Step 4: Run the HTTP security suite**

```bash
rtk python3 -m unittest tests.test_http_security -v
```

Expected: all tests PASS and no workspace mutations from rejected requests.

**Step 5: Commit**

```bash
rtk git add server.py tests/test_http_security.py
rtk git commit -m "fix(SEC-01): guard local API mutations and payloads"
```

### Task 5: Preserve analysis execution intent on retry and regeneration

**Files:**

- Modify: `server.py`
- Create: `tests/test_analysis_replay.py`

**Step 1: Write failing replay-contract tests**

Create unit tests for a new pure helper `replay_analysis_record(source_record, run_id, relation, source_id)`.

The source fixture must include:

```python
{
    "market": "us",
    "analysis_type": "close-review",
    "research_mode": "deep",
    "research_mode_label": "完整深度研究",
    "research_bundle_id": "bundle-1",
    "network_supplement": True,
    "execution_profile": {"sandbox": "workspace-write", "network": True},
    "target": "NVDA",
    "notes": "keep me",
    "instrument_key": "us:NVDA",
    "profile_requested": True,
    "discipline_draft_requested": True,
    "generator_preferences": {"position_role": "core"},
    "created_at": "old",
    "status": "failed",
}
```

Assert all execution-intent fields are copied deeply; lifecycle/status fields are new; mutating the new preferences/profile does not mutate the source. Add a legacy test proving a missing execution profile is recomputed once from `analysis_type` and `network_supplement`.

Add an HTTP retry test with a temporary failed archive, patch `enqueue_analysis`, invoke `/api/analyses/<id>/retry`, and assert both new `record.json` and `context.json.request` retain the fixture fields. Add the equivalent regeneration assertion for the existing regenerate endpoint.

**Step 2: Verify the helper test fails**

```bash
rtk python3 -m unittest tests.test_analysis_replay -v
```

Expected: FAIL because the helper does not exist and current retry drops fields.

**Step 3: Implement the replay contract**

Define a single tuple `REPLAYABLE_ANALYSIS_FIELDS` containing:

```text
market, analysis_type, research_mode, research_mode_label,
research_bundle_id, network_supplement, execution_profile,
target, notes, instrument_key, profile_requested,
discipline_draft_requested, generator_preferences
```

Implement the pure helper with `copy.deepcopy`. It must:

- copy only the declared execution-intent fields;
- preserve the exact original `execution_profile` when it is a non-empty object;
- compute a legacy fallback with `execution_profile(analysis_type, network_supplement)`;
- set new id/timestamps/queued status/status detail in the endpoint layer;
- add only the endpoint-specific relationship (`retry_of`/`retry_count` or `regenerated_from`).

Refactor both retry and full-report regeneration to use it. Preserve the original frozen context and replace only `context.request`, plus the audit timestamps and source run ID already used by each endpoint.

**Step 4: Run replay and existing analysis suites**

```bash
rtk python3 -m unittest tests.test_analysis_replay -v
rtk python3 -m unittest discover -s tests -v
```

Expected: replay tests PASS; all existing tests remain green.

**Step 5: Commit**

```bash
rtk git add server.py tests/test_analysis_replay.py
rtk git commit -m "fix(SEC-01): preserve analysis replay semantics"
```

### Task 6: Enforce the local-only bind boundary

**Files:**

- Modify: `server.py`
- Modify: `tests/test_http_security.py`
- Modify: `README.md`
- Modify: `docs/INSTALL.md`

**Step 1: Write failing host-policy tests**

Add pure-function tests for `validate_bind_host(host)`:

- accepts `127.0.0.1`, `localhost`, and `::1`;
- rejects `0.0.0.0`, `::`, LAN addresses, public addresses, and arbitrary hostnames with a clear message mentioning CLOUD-01.

**Step 2: Verify the tests fail**

```bash
rtk python3 -m unittest tests.test_http_security.HttpSecurityTests.test_non_loopback_bind_is_rejected -v
```

Expected: FAIL because the validation helper does not exist.

**Step 3: Implement and wire the policy**

Implement `validate_bind_host()` using `ipaddress.ip_address(...).is_loopback` plus the exact hostname `localhost`. Call it in `main()` before workspace creation, worker startup, or recovery, and surface rejection through `parser.error()` so the process exits non-zero without side effects.

Do not add an `--allow-remote` escape hatch in v0.7.5.

**Step 4: Document the boundary**

Update README and installation docs:

- local browser URL and loopback-only support;
- no authentication or tenant isolation yet;
- reverse proxy/public bind is unsupported;
- future cloud service must use CLOUD-01/CLOUD-02 rather than exposing this process.

**Step 5: Verify**

```bash
rtk python3 -m unittest tests.test_http_security -v
rtk python3 server.py --host 0.0.0.0 --workspace /tmp/investment-os-bind-policy-check
```

Expected: tests PASS; the command exits non-zero before creating the workspace and prints the local-only error. Do not use an existing workspace path.

**Step 6: Commit**

```bash
rtk git add server.py tests/test_http_security.py README.md docs/INSTALL.md
rtk git commit -m "fix(SEC-01): enforce loopback-only serving"
```

### Task 7: Release metadata and full verification

**Files:**

- Modify: `VERSION`
- Modify: `manifest.json`
- Modify: `scripts/bootstrap.sh`
- Modify: `CHANGELOG.md`
- Modify: `docs/sdd/backlog.md`

**Step 1: Update release metadata**

Set the version/reference to `0.7.5` / `v0.7.5` consistently. Add a concise changelog entry covering the public-asset allowlist, same-origin/payload guards, replay semantics, loopback-only boundary, and HTTP integration tests. Mark SEC-01 `verified` only after every verification below succeeds.

**Step 2: Run the full verification matrix**

```bash
rtk python3 -m unittest discover -s tests -v
rtk python3 -m py_compile server.py scripts/setup-local.py scripts/install-bundled-skills.py
rtk node --check app.js
rtk sh -n scripts/bootstrap.sh scripts/investment-os
rtk python3 tests/test_distribution.py
rtk git diff --check
```

Expected: all tests pass; Python/JavaScript/shell syntax checks pass; distribution test passes; no whitespace errors.

**Step 3: Perform a read-only local smoke test**

Start the service against a fresh temporary workspace on an unused loopback port, then verify:

- `/api/health` is `200`;
- `/` is `200`;
- `/.git/config`, `/server.py`, and `/../server.py` are `404`;
- a foreign-origin POST is `403`;
- the process remains healthy after rejected requests.

Stop only the temporary process you started. Do not touch the user's running port 8766 service.

**Step 4: Commit, but do not tag or push**

```bash
rtk git add VERSION manifest.json scripts/bootstrap.sh CHANGELOG.md docs/sdd/backlog.md
rtk git commit -m "chore(SEC-01): prepare v0.7.5 security release"
rtk git status --short --branch
rtk git log -7 --oneline
```

Expected: clean working tree with the SEC-01 commits visible. Stop and report the commit list, full verification result, and any deviations. Do not push or create `v0.7.5`; Sol performs final review first.

## Sol review gate

Luna must stop after Task 7. Sol will independently review:

- every changed file and commit;
- static disclosure behavior including encoded traversal and HEAD;
- request rejection before mutation/read;
- replay-field completeness and deep-copy behavior;
- preservation of all 44+ previous tests;
- documentation accuracy and the local/cloud boundary;
- whether release/tag/push is safe to authorize.


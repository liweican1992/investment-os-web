# Local Distribution Foundation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Package Investment OS Web as a shareable Git repository and installable large Skill that any colleague can run locally with an independent workspace and their own Codex CLI login.

**Architecture:** Preserve the existing local-first Python/vanilla-JS application and external workspace design. Add a versioned distribution manifest, non-destructive initializer and diagnostics layer; publish only application/Skill assets, never a developer workspace or authentication state. The resulting task/archive contract remains usable by a future remote executor.

**Tech Stack:** Git, Python 3 standard library, shell launcher/diagnostic script, Codex CLI, filesystem JSON/Markdown.

**Specification:** `docs/sdd/PRD.md` (DIST-01), `docs/sdd/architecture.md` and `docs/sdd/decisions/ADR-0001-portable-core-and-isolated-execution.md`.

---

### Task 1: Audit the distribution boundary

**Files:**
- Modify: `.gitignore`
- Create: `docs/distribution-audit.md`
- Test: `tests/test_distribution.py`

1. Write a failing test that inspects the planned release manifest and rejects excluded paths: `Documents/InvestmentOS`, `analyses/`, `journal/`, `.codex/`, token/config files and local logs.
2. Inventory every path currently assumed by `server.py`, `SKILL.md`, README and launch scripts. Classify it as repository asset, user configuration, generated state or personal data.
3. Extend `.gitignore` and the audit document with explicit exclusions and rationale; do not add broad ignore rules that hide source files.
4. Run `rtk python3 -m unittest tests/test_distribution.py -v`; expect only repository assets are eligible.
5. Commit: `git add .gitignore docs/distribution-audit.md tests/test_distribution.py && git commit -m "test(DIST-01): define distribution boundary"`.

### Task 2: Introduce an explicit distribution manifest and config contract

**Files:**
- Create: `manifest.json`
- Create: `config.example.json`
- Modify: `server.py`
- Modify: `tests/test_distribution.py`

1. Write failing tests for manifest schema/version, required Python/Codex capabilities, default loopback host/port and an unconfigured workspace.
2. Define a manifest with app version, compatible workspace schema, included Skills, installation entry points and a source-file allowlist.
3. Add configuration resolution with this precedence: explicit CLI argument, user-owned config file, safe default under the user's documents directory. Never read a developer-specific absolute path.
4. Test that a missing config creates no personal data until initialization is explicitly invoked, and that an invalid workspace path returns a safe diagnostic.
5. Run focused tests and `rtk python3 -m py_compile server.py`; commit `feat(DIST-01): add portable manifest and config contract`.

### Task 3: Implement non-destructive initialization and diagnostics

**Files:**
- Create: `scripts/investment-os`
- Create: `scripts/diagnose.py`
- Modify: `server.py`
- Modify: `tests/test_distribution.py`

1. Write failing tests for `init` and `doctor`: initialization creates only expected directories/example files; a non-empty incompatible path is rejected without overwrite.
2. Implement commands: `init --workspace <path>`, `doctor`, and `serve`. Ensure `doctor` reports Python, Codex CLI presence/login capability, port availability and optional OpenBB status without exposing secrets.
3. Require an explicit `--workspace` for any destructive/reinitialize action; provide a clear recovery message rather than deleting state.
4. Test a temporary clean workspace, rerun `init`, and verify idempotency/no overwrite.
5. Commit `feat(DIST-01): add local initializer and diagnostics`.

### Task 4: Assemble the large Skill package

**Files:**
- Modify: `SKILL.md`
- Create: `docs/INSTALL.md`
- Create: `scripts/build-skill-package.py`
- Modify: `tests/test_distribution.py`

1. Write a failing packaging test that builds to a temporary `dist/` path and asserts the package contains only manifest, application assets, main Skill, included sub-Skills and documentation.
2. Update `SKILL.md` with install prerequisites, command entry point, independent workspace initialization and explicit prohibition on bundling user data/CLI credentials.
3. Implement a deterministic package builder that generates a checksum/contents list and refuses forbidden paths.
4. Write an install guide for Git clone and skill-package installation; distinguish Codex CLI login from model/API configuration and do not promise an unsupported server login mode.
5. Build in a temporary directory, inspect the contents manifest, run `rtk git status --short`, then commit `feat(DIST-01): package portable investment os skill`.

### Task 5: Verify a clean-machine simulation and release

**Files:**
- Modify: `README.md`
- Modify: `CHANGELOG.md`
- Modify: `VERSION`
- Modify: `docs/sdd/backlog.md`

1. Create a temporary directory outside the repository; copy/extract the release artifact and initialize a workspace there.
2. Run `doctor`, launch the server against only that temporary workspace, and smoke-test the health/config endpoints. Do not run a real networked research task without user confirmation.
3. Confirm `git status --short` is clean after the release build and no personal paths/portfolio symbols appear in the artifact's content manifest.
4. Run `rtk python3 -m unittest discover -v`, `rtk python3 -m py_compile server.py`, `rtk node --check app.js`, and `rtk git diff --check`.
5. Update the Backlog to `verified` only after a fresh-machine simulation passes; update version/changelog, commit and tag after user acceptance.

### Task 6: Reuse a validated local OpenBB runtime

**Files:**
- Modify: `scripts/setup-local.py`
- Modify: `tests/test_distribution.py`
- Modify: `docs/INSTALL.md`, `README.md`, `docs/sdd/PRD.md`, `docs/sdd/architecture.md`

1. Before provisioning `.runtime/openbb`, conservatively discover candidate runtimes from explicit configuration, the user workspace, an active local API, the `openbb` command and common Python executables; never crawl the user's home directory.
2. Validate every candidate by importing both `openbb` and `openbb_platform_api`. A valid external runtime is only referenced in the user's workspace config and must never be installed into, upgraded or stopped by the application.
3. If no candidate is valid, retain the existing managed-runtime path. Provide `--force-managed-openbb` so a user can deliberately bypass reuse.
4. Extend `doctor` with a non-sensitive discovery result and test valid reuse, invalid configured paths, external-runtime metadata, force-managed declaration and macOS process paths containing spaces.
5. Run distribution tests, Python compilation, a real `--dry-run` discovery check, and `git diff --check` before release.

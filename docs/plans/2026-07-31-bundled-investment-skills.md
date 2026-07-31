# Bundled Investment Skills Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Bring the investment Skills used by Investment OS Web into this repository, add a web-specific morning-brief Skill, and make the set safely installable on another Codex machine without carrying personal data or credentials.

**Architecture:** Treat `skills/manifest.json` as the source of truth for the distributable Skill bundle. Keep the application and user workspace separate: the manifest and an explicit installer copy only audited Skill folders into a user-selected Codex Skills directory. The web server names the bundled morning Skill in its task prompt; all Skills continue to receive user facts only through the per-task `context.json` contract.

**Tech Stack:** Python 3 standard library, Codex Skills (`SKILL.md`/`agents/openai.yaml`), JSON, Git.

**Specification:** `docs/sdd/PRD.md` (DIST-01, MB-01), `docs/sdd/architecture.md` (distribution and execution boundaries).

---

### Task 1: Define the bundled-Skill boundary

**Files:**
- Modify: `docs/sdd/PRD.md`
- Modify: `docs/sdd/backlog.md`
- Modify: `docs/sdd/architecture.md`
- Create: `skills/manifest.json`

1. Record `DIST-02` with a list of web-routed Skills, their supporting framework Skills and the standalone morning-brief overlay.
2. Define exclusions for workspaces, reports, logs, caches, credentials, `.env` files, Git metadata and developer-specific absolute paths.
3. Make the manifest the only declared install set and include role/dependency metadata without any developer path.
4. Verify the manifest parses as JSON and every listed folder contains `SKILL.md`.
5. Commit: `docs(DIST-02): specify bundled investment skills`.

### Task 2: Create the web morning-brief Skill

**Files:**
- Create: `skills/investment-os-morning-brief/SKILL.md`
- Create: `skills/investment-os-morning-brief/agents/openai.yaml`
- Modify: `server.py`

1. Initialize the Skill with the Skill Creator utility and create its UI metadata.
2. Define the required action-first report contract, context/fact boundary, network source trail and no-trading constraints.
3. Change web morning jobs to route first through `$investment-os-morning-brief`, not the mutable globally installed hub text.
4. Validate Skill frontmatter and compile `server.py`.
5. Commit: `feat(MB-01): bundle web morning brief skill`.

### Task 3: Vendor and normalize the supporting Skills

**Files:**
- Create: `skills/<investment-skill>/...`
- Modify: bundled `SKILL.md` files that contain developer paths
- Create: `tools/` only if a referenced executable is actually needed for portable operation

1. Copy the audited investment Skill set while preserving required `SKILL.md`, `agents`, scripts, references, assets and applicable licenses.
2. Retain the repository version of `a-share-portfolio-close-review` as the authoritative web variant.
3. Replace developer-specific data paths with task `context.json`, a user-supplied workspace, or an explicit optional-tool condition; never silently require `/Users/cc/...` or `~/ai-berkshire`.
4. Exclude generated reports, caches, `.env`, `__pycache__`, `.git` and other local state.
5. Validate every bundled root Skill with `quick_validate.py`.
6. Commit: `feat(DIST-02): vendor portable investment skills`.

### Task 4: Provide non-destructive installation and documentation

**Files:**
- Create: `scripts/install-bundled-skills.py`
- Modify: `README.md`
- Modify: `SKILL.md`
- Modify: `.gitignore` if required

1. Implement `--target`, `--dry-run` and explicit `--replace`; reject malformed manifests and unsafe targets.
2. Ensure a normal install never overwrites an existing same-name Skill and never reads a user workspace or authentication state.
3. Add the installation, upgrade and validation commands to the repository documentation.
4. Run an install into a temporary Skills directory, test conflict handling and compare the copied set to the manifest.
5. Commit: `feat(DIST-02): add bundled skill installer`.

### Task 5: Verify and release the portable bundle

**Files:**
- Modify: `VERSION`
- Modify: `CHANGELOG.md`
- Modify: `docs/sdd/backlog.md`

1. Scan tracked bundle content for forbidden personal paths and credential files.
2. Run the installer dry run and temporary-target install, all Skill validators, `python3 -m py_compile server.py`, `node --check app.js`, `git diff --check` and the existing tests if present.
3. Review Git status to confirm the user workspace and generated archives remain excluded.
4. Record the validation evidence, update version/changelog and commit using `DIST-02`.

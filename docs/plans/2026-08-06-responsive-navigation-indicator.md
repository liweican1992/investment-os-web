# Responsive Navigation Indicator Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Keep the left active indicator in the desktop vertical sidebar, but use a stable bottom underline when navigation becomes horizontal at 950px and below.

**Architecture:** Preserve the existing base `.nav-item` desktop rules. Inside the existing `@media(max-width:950px)` block, remove the visible left border and draw the active underline with an absolutely positioned pseudo-element so selection does not change layout height; hover changes text color only.

**Tech Stack:** CSS, Node.js assertion test.

---

## Scope and acceptance criteria

- Desktop vertical sidebar above 950px keeps the current lime left indicator.
- Horizontal navigation at 950px and below has no visible left indicator.
- Its active item has a 2px lime line along the bottom, inset from the item edges.
- Hover does not show the bottom active indicator.
- The underline uses a pseudo-element and does not change navigation height or cause layout movement.
- Existing colors, typography, navigation behavior and mobile horizontal scrolling remain unchanged.
- Do not modify unrelated UI, user data, version files, service configuration or report generation.

### Task 1: Add the responsive CSS contract test

**Files:**
- Create: `tests/test_responsive_nav_style.js`
- Modify: `styles.css`

**Step 1: Write the failing test**

Create a Node assertion test that reads `styles.css`, isolates the CSS between `@media(max-width:950px)` and `@media(max-width:620px)`, and asserts:

```javascript
assert.match(responsive, /\.nav-item\{[^}]*position:relative/);
assert.match(responsive, /\.nav-item\{[^}]*border-left:0/);
assert.match(responsive, /\.nav-item\.active:after\{[^}]*height:2px/);
assert.match(responsive, /\.nav-item\.active:after\{[^}]*background:var\(--lime\)/);
assert.doesNotMatch(responsive, /\.nav-item:hover:after/);
```

Also assert the base CSS before the responsive block still contains `border-left:2px solid transparent` and the desktop active/hover rule still uses `border-left-color:var(--lime)`.

**Step 2: Run the test and verify failure**

```bash
rtk node tests/test_responsive_nav_style.js
```

Expected: failure because the responsive underline does not exist.

### Task 2: Implement the responsive indicator

**Files:**
- Modify: `styles.css` inside `@media(max-width:950px)` only
- Test: `tests/test_responsive_nav_style.js`

**Step 1: Add minimal CSS**

Extend the existing responsive `.nav-item` rule and add the active pseudo-element:

```css
.nav-item {
  position: relative;
  white-space: nowrap;
  padding: 8px;
  border-left: 0;
}

.nav-item.active:after {
  content: "";
  position: absolute;
  left: 8px;
  right: 8px;
  bottom: 0;
  height: 2px;
  background: var(--lime);
}
```

Do not add `.nav-item:hover:after`; hover continues to use the existing text-color state only.

**Step 2: Run focused tests**

```bash
rtk node tests/test_responsive_nav_style.js
```

Expected: PASS.

### Task 3: Verify and commit

**Files:**
- Review: `styles.css`
- Review: `tests/test_responsive_nav_style.js`
- Include: `docs/plans/2026-08-06-responsive-navigation-indicator.md`

**Step 1: Run verification**

```bash
rtk node tests/test_responsive_nav_style.js
rtk node tests/test_preflight_ui.js
rtk node --check app.js
rtk python3 -m unittest discover -s tests -p 'test*.py'
rtk git diff --check
```

Expected: all commands pass.

**Step 2: Inspect scope**

Confirm only the responsive navigation CSS, its regression test and this plan document changed.

**Step 3: Commit once**

```bash
rtk git add styles.css tests/test_responsive_nav_style.js docs/plans/2026-08-06-responsive-navigation-indicator.md
rtk git commit -m "fix(ui): adapt navigation indicator to layout"
```

Stop after the commit. Do not deploy, restart, push, tag or change the version; Sol will review and deploy.

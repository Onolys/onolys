---
status: done
summary: Task 7b wires native real-stack Playwright into CI and the nightly browser matrix, and closes the API-only PR browser-gate skip gap; hosted execution remains pending.
date: 2026-11-29
---
# Code Run — 08 Task 7b: real-stack CI wiring

Branch: `refactor/revamp`. Start/base: `f334c7d2`. Scope: `.github/workflows/{ci,nightly}.yml` and `scripts/ci/{required_gate,test_required_gate}.py`, following PRD R5 and Task 7. Builds on Task 7a `1f5979e4`; no Task 6 browser/config changes or TASKS edits.

## Changes

- `web-e2e` selects API **or** web changes. It retains Node 22, Firebase 15.37.0 and Task 7a's shared Java 21/cached Firebase setup. Added cached `setup-uv`, cached FFmpeg and `uv sync --frozen --package onolys-api` with explicit repository-root working directory, overriding the job's `web` default.
- PRs invoke `npm run e2e -- --config tests/e2e/playwright.smoke.config.cjs --trace off`. All other events invoke `npm run e2e -- --trace off`. Removed the outer Auth-only `firebase emulators:exec`: Task 6's native Playwright configuration owns `dev.sh` plus Auth/Firestore and shutdown.
- Required gate selects `web-e2e` for API changes too. API-only PRs fail if browser results are absent, skipped, failed or cancelled. The existing API image PR exception and 290-second execution plus 10-second reserve boundary are preserved.
- Nightly's existing exactly-`firefox,webkit` matrix receives shared emulator setup/Firebase pin, cached uv/FFmpeg and root API dependency sync. Existing browser installation with dependencies, `timeout 420s` native full command, traces off and seven-day artifact output remain unchanged.
- CI Chromium/browser caching, browser artifact output, workflow job topology and timeouts are unchanged. Other nightly lanes, CI jobs, PR preview and deploy workflows are unchanged.

## Local verification

Test first, using the existing pytest environment without dependency sync:

```sh
uv run --no-sync --package onolys-engine pytest scripts/ci/test_required_gate.py -q
```

Before the gate change: **1 failed, 7 passed**; `test_api_only_pr_requires_browser_success[skipped]` reproduced API-only PR acceptance when the browser check was skipped. After the gate change: **8 passed in 0.03s**. The one parametrized regression covers absent/skipped/failure/cancelled browser results and first proves browser success is accepted with web and PR image checks skipped. Existing tests retain the 290s pass/290.1s fail budget proof. Existing pytest-asyncio fixture-scope deprecation warning remains.

```sh
/root/.local/bin/actionlint .github/workflows/ci.yml .github/workflows/nightly.yml
/root/.local/bin/actionlint
git diff --check
```

All exited 0 with no diagnostics. PyYAML 6.0.1 parsed the actual workflow structures and compared them to `git show f334c7d2:<path>`:

```text
PASS: CI API-or-web selection, native PR smoke/full commands, root API sync and stack setup
PASS: Node 22/Firebase 15.37.0/shared Java 21, Chromium browser cache and artifact preserved
PASS: nightly exactly firefox+webkit; dependency install/timeout/traces/artifacts and all other lanes unchanged
```

The structural comparison asserts the exact conditional shell command; inserted uv/FFmpeg/sync steps including root working directory; Node-before-shared-action ordering; Firebase/Java pins; then removes only these permitted changes and compares the remaining parsed documents for full equality with the base. This checks actual YAML values/step nesting rather than grepping for command strings.

## Boundaries and pending evidence

No browser/emulator starts, package installation, network/provider calls, Kane CLI, branch/worktree creation, push, PR, deploy or tags. No root checkout source changes. Only the five named implementation/evidence paths are committed.

This subset is local wiring/required-gate evidence, **not** hosted runtime evidence or complete Task 7 acceptance. Task 6 owns final native default selection and smoke/full worker settings (two smoke, three full); this change supplies no worker overrides, suite splits, test removals or timing-gate changes. Task 5's two-case proof and Task 6's browser proofs are documented in their own artifacts and were not rerun here. Hosted cache hit/miss behavior, complete PR path/job timing under five minutes, and hosted Firefox/WebKit execution remain pending. Existing workflow timeouts and PR timing enforcement are preserved without claiming those pending measurements passed.

Parent orchestrator retains Task 6 integration, aggregate review, TASKS reconciliation and any later authorized hosted verification. No owner-only action is required to inspect this local subset.

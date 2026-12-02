---
status: in-progress
summary: 14 tasks to delete the API-key feature, OpenAPI quickstart, `v*` release trigger and WIF tag clause, combos add-on, eval ffmpeg and local leftovers, then run agent-owned post-merge ops. No behaviour change.
date: 2026-12-02
---

# Tasks: 01-cleanup (Part 1 of repo restructure)

Source of truth: [PRD.md](PRD.md). Pure-deletion PR (tasks 1-10), then ordered post-merge ops (tasks 11-14) run by the agent. All PRD questions are `[RESOLVED]`; no `[OPEN]` items. Owner preference: delete outright, no compat shims. Local checks are typecheck/lint plus impacted tests only; the full suite runs in CI. Existing CI already covers every touched area, so no new CI task.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Remove API-key feature from API backend (R1, D1) | none | done |
| 2 | Remove OpenAPI quickstart (R6, D2) | 1 | done |
| 3 | Drop API-key wording in web, legal text, docs (R1, D6) | 1 | done |
| 4 | Regenerate contracts and web schema (R1, R6) | 1, 2, 3 | done |
| 5 | Remove `v*` release trigger from CI (R2) | none | done |
| 6 | Tighten Terraform WIF to dispatch-on-main (R2, D3) | 5 | done |
| 7 | Remove combos add-on path and bump engine (R3) | none | done |
| 8 | Remove dead path filter and eval ffmpeg (R4) | none | done |
| 9 | Fix tokens comment and dead `futures.md` links (R4, R5) | none | done |
| 10 | Pre-merge gate and tag record for PR body (AC, D7) | 1-9 | in-progress |
| 11 | Post-merge: delete env policy, apply WIF (staging, prod) (R2, D3) | 10, merged | todo |
| 12 | Post-merge: delete 8 tags (R2, D7) | 11 | todo |
| 13 | Post-merge: delete Firestore `api_keys` docs (D4) | 11 | todo |
| 14 | Post-merge: delete root untracked leftovers (R4) | 10, merged | todo |

## Task 1 — Remove API-key feature from API backend
What it is: The unused account API-key auth (3 routes, `api_keys` collection, `X-API-Key` header, CORS entry, `auth_kind` field). Bearer auth stays.
What changes at a high level: Delete the key module, key routes and their three test files. Reduce the auth dependencies to bearer-only (`Authenticator` loses its api-key parameter; drop `current_user_token_only`, `AuthKind`/`auth_kind`). Update the app router, constants, error text (403 only `email_unverified`), CORS headers and the `auth_kind` log field. Update dependent tests; the email auth probe switches from `/v1/api-key` to `/v1/sessions`. Eval is untouched (it uses only verifiers).
Done when: Impacted API tests pass (`test_deps`, `test_isolation`, `test_logs`, `test_healthz_cors`, `test_service_modes`, `test_combined_integration`, emails and data tests); ruff and typecheck clean; grep for `api_keys|X-API-Key|ApiKey|/api-key|current_user_token_only|auth_kind` in `onolys/api` and `eval` returns 0 (excluding unrelated `resend_api_key`).

## Task 2 — Remove OpenAPI quickstart
What it is: The curl quickstart that only demoed the deleted key header (Decision 2).
What changes at a high level: Delete `test_quickstart.py` (and `tests/tools/` if empty), the `QUICKSTART` constant and its use in the API description (intro sentences stay), the contract-test case for it, the `dev.sh --quickstart` mode and its jq/ffmpeg need, and the matching dev-script test. Remove the `api-nightly` job and `nightly` marker (only if no other nightly-marked test exists at implementation time; otherwise edit the comment only), including any `needs`/summary references. Edit quickstart text in `local-setup.md`, `testing/README.md` and `onolys/api/README.md`.
Done when: Remaining `test_dev_script_and_image.py` and `test_public_contract.py` tests pass; `dev.sh` accepts only `--check`; workflow YAML lint clean; `grep -rIni quickstart` (excluding node_modules, agent_files, .git) returns 0 apart from CHANGELOG history.

## Task 3 — Drop API-key wording in web, legal text, docs
What it is: User-facing and doc mentions of API keys (Decision 6: data is no longer collected).
What changes at a high level: Remove API-key wording from Privacy Policy and Terms pages, the Settings and legal tests, and the "Account key" row in `public-api.md`. Optionally tidy the `/API key/` regexes in four e2e specs.
Done when: Impacted vitest files (`Settings.test`, `legal.test`) pass; web lint and typecheck clean; grep for API-key wording in `onolys/web/src` and `docs/onolys/reference` returns 0. Owner eyeballs the Terms/Privacy diff (manual step).

## Task 4 — Regenerate contracts and web schema
What it is: Generated artifacts that carry key routes and the quickstart description.
What changes at a high level: Run the contracts generator (`openapi.json`, `docs/contracts/public`; expect no contracts diff) and `gen:api` for `schema.d.ts`. Commit results only.
Done when: `gen_contracts.py --check` and `npm run check:api` pass; `openapi.json` and `schema.d.ts` contain no key routes or quickstart text.

## Task 5 — Remove `v*` release trigger from CI
What it is: A tag-push release trigger nobody uses; no `v*` tags exist.
What changes at a high level: In the prod deploy workflow, drop the `push: tags: v*` trigger, the tag-push branch of "Pick the commit" and related header comments. Change `hosting_release.py` to expect only `("branch","main")` for both roles and update its tests. Remove "version-tag triggers" from `infra.md`. Keep `engine-vN` CHANGELOG headings and `prod-*` tags.
Done when: `test_hosting_release.py` passes; `grep -rIn 'v\*' .github scripts` returns 0 tag refs; workflow lint clean.

## Task 6 — Tighten Terraform WIF to dispatch-on-main
What it is: The prod deployer and resolver WIF conditions also admit the `v*` tag push (missed by the brief).
What changes at a high level: Remove the `refs/tags/v` clauses in `deployer.tf` and `resolver.tf` so only dispatch-on-main is admitted; update the expectations in `environment.tftest.hcl`. Eval infra has none.
Done when: `terraform test` (tf test) for the infra module passes; `grep -rIn 'refs/tags' onolys/infra` shows no `v` tag clauses; terraform fmt/validate clean.

## Task 7 — Remove combos add-on path and bump engine
What it is: The add-on mechanism where every `combos.yaml` row is `addon: none`.
What changes at a high level: Remove `Combo.addon`/`addon_path` and row validation, `addon:` keys in `combos.yaml`, `NO_ADDON`, add-on matching in the loader (match on segment and coder only; `ResolvedCombo` loses add-on fields), state/engine add-on handling, `with_addon` and its callers in the oneshot and llm_code steps. Update the add-on tests. Per core-rules R1, bump engine 0.22.0 to 0.23.0 (including `uv.lock`) and add an `## engine-v23` `[Engine]` line ("add-on removed; behaviour unchanged"). Names stay `combos`.
Done when: Impacted engine tests pass (`test_combos`, `test_loader_combo`, `test_llm_code`, `test_part_examples`, `test_changelog`); ruff/typecheck clean; `grep -rIiE "addon|add-on|NO_ADDON|with_addon" onolys eval docs` returns 0 (CHANGELOG history aside).

## Task 8 — Remove dead path filter and eval ffmpeg
What it is: A stale path-filter entry and ffmpeg in an eval image that never calls it.
What changes at a high level: Remove the dead entry in `path-filters.yml` and its matching case in `path_filters_cases.json`. Remove ffmpeg from the eval backend Dockerfile. Relax `check_image_advisories.py` so the eval image check requires Debian packages plus `/opt/venv` Python packages instead of ffmpeg (product image keeps ffmpeg).
Done when: Path-filter and advisories script tests pass (including a case proving no-ffmpeg passes); eval-ci image scan logic verified by those tests; grep for ffmpeg in `eval/backend/Dockerfile` returns 0.

## Task 9 — Fix tokens comment and dead `futures.md` links
What it is: A wrong script name in token headers and two dead links that would break `repo-docs-links` on this PR.
What changes at a high level: Change `tokens:generate` to `gen:tokens` in `tokens.ts` comments and regenerate `tokens.css`. In `docs/futures.md` remove the two links to the deleted audit report (keep the sentence).
Done when: Web lint/typecheck pass and `gen:tokens` output matches committed `tokens.css`; `repo-docs-links` check passes locally; no `agent_files` link in `futures.md`.

## Task 10 — Pre-merge gate and tag record
What it is: Final acceptance sweep before pushing, plus the tag-to-SHA record the PR body needs (Decision 7).
What changes at a high level: No source changes beyond fixing leftovers. Run the PRD acceptance greps (keys, quickstart, add-on, `v*`), the generators' check modes, ruff, `npm run lint`/typecheck. Capture the table of tags (`engine-v0..v5`, `engine-v7`, `iaudit-archive`) with SHAs, noting `engine-v0` is not an ancestor of main, and note the PR body must include it.
Done when: All grep gates return 0 as specified; `gen_contracts.py --check`, `npm run check:api`, `tf test` pass; tag table recorded in the handoff for the PR body. CI on the pushed branch is green (run in CI, not locally).

## Task 11 — Post-merge: delete env policy, apply WIF
What it is: Agent-run ops right after merge. Old code needs the `v*` branch policy, new code forbids it, so this runs immediately and no prod release happens in between.
What changes at a high level: Delete the GitHub `production` environment deployment-branch policy `67595459` (`v*`). Run `tf.sh staging plan`, confirm only the WIF `attribute_condition` changes, apply; repeat for prod.
Done when: The deployment-branch-policies API lists only `main`; both plans showed only the WIF diff before apply; follow-up plans show no changes.

## Task 12 — Post-merge: delete 8 tags
What it is: Removal of `engine-v0..v5`, `engine-v7`, `iaudit-archive` (Decision 7); `prod-*` stay.
What changes at a high level: Push deletes of each tag to origin, then delete locally.
Done when: `git tag -l 'engine-v*' iaudit-archive` is empty and `git ls-remote --tags origin` shows only `prod-*`.

## Task 13 — Post-merge: delete Firestore `api_keys` docs
What it is: One-off data cleanup (Decision 4); no script in repo; staging and prod only.
What changes at a high level: Run `gcloud firestore bulk-delete` for `api_keys` on `onolys-staging`, then prod `onolys`. Verify with a throwaway snippet kept out of git.
Done when: The `api_keys` collection query returns empty in both environments.

## Task 14 — Post-merge: delete root untracked leftovers
What it is: Untracked `engine/ engines/ frontend/ web/ infra/` in the primary checkout (including `frontend/.env.local`); owner confirmed no copies needed.
What changes at a high level: Delete them outright without listing contents. Not part of the PR.
Done when: `ls frontend web infra engine engines` finds none and primary checkout `git status` is clean.

## Manual steps (owner)
- Eyeball the Terms/Privacy diff from task 3. No other owner steps; tasks 11-14 are agent-run.

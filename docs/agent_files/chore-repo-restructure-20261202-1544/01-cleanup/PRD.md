---
status: approved
summary: Delete the API-key feature, the OpenAPI quickstart (script, test, nightly job, docs), dead tags and `v*` release trigger (incl. Terraform WIF + GitHub env policy), combos add-on path, eval ffmpeg and local leftovers. No behaviour change.
date: 2026-12-02
---

# PRD: 01-cleanup (Part 1 of repo restructure)

Repo/branch: `Onolys/onolys`, `chore/repo-restructure` (worktree `.worktrees/chore/repo-restructure`, base `origin/main` 9171792) · Depends on: nothing; ships first · Owns: `onolys/api/{src/onolys_api/{auth,api_docs,app,constants,errors,http,logs}.py,tests,openapi.json,scripts/dev.sh,pyproject.toml (nightly marker),README.md (quickstart lines only)}`, `docs/contracts/`, `onolys/web/{src/api/schema.d.ts,src/features/legal,tests}`, `onolys/engine/{src,tests,pyproject.toml}` (add-on path only), `.github/{workflows/{prod-deploy-prod,prod-nightly}.yml,path-filters.yml}`, `scripts/ci/{hosting_release.py,test_hosting_release.py,path_filters_cases.json,check_image_advisories.py}`, `onolys/infra/{deployer.tf,resolver.tf,tests/environment.tftest.hcl}`, `eval/backend/Dockerfile`, `onolys/web/src/design-system/tokens/`, `docs/onolys/reference/{public-api,infra}.md`, `docs/onolys/testing/{local-setup.md,README.md}` (quickstart text only), `docs/futures.md` (2 dead links only). `docs/onolys/implementation/container-images.md` is owned by 04.

## TL;DR
Pure deletion PR, no behaviour change. Brief's bullets hold, but grep found misses: the `v*` trigger is also baked into two Terraform WIF conditions; the eval image scan *requires* ffmpeg; there is no Firestore rules entry for `api_keys`; the OpenAPI quickstart (owner decision: delete) spans `api_docs.py`, `dev.sh --quickstart`, `tools/test_quickstart.py`, a nightly test and 3 docs. Plus post-merge ops (delete GitHub env policy, tags, Firestore docs, `terraform apply`), all run by the agent.

## Problem
Dead features/config mislead readers: unused API-key auth (3 routes, collection, header, CORS entry, legal text), a `v*` release trigger nobody uses, 8 stale tags, an add-on path where every table row is `none`, a quickstart that exists only to demo the deleted key header, ffmpeg in an image that never calls it, and untracked root folders.

## Goals / Non-Goals
- Goals: remove all of the above with grep-zero evidence; keep CI green; regenerate generated files.
- Non-goals: any path moves/renames (Part 2), comments (3), docs rewrite (4); no new API auth method; no behaviour change to bearer auth, engine results or prod deploy-by-dispatch.

## Requirements

**R1 API-key feature** (all verified by grep; line numbers current)
| Action | Files |
|---|---|
| Delete | `auth/api_keys.py`, `auth/routes.py`, `tests/auth/{test_keys,test_key_routes,test_key_activity}.py` |
| Gut `auth/deps.py` | keep `Authenticator` (bearer), `current_user`, `current_user_unverified_ok`, `AuthUser`; drop key models/funcs, `_api_key` scheme, `current_user_token_only` (only user = `auth/routes.py`, `__init__.py:7,23`), `AuthKind`/`auth_kind` |
| Edit | `auth/__init__.py` (docstring, exports), `app.py:18,81` (router), `constants.py:45,138-141`, `api_docs.py:9-10,15,89-91` (key wording; the whole quickstart goes in R6), `errors.py:143` (403 text → only `email_unverified`), `http.py:237` (CORS `X-API-Key`), `http.py:125` + `logs.py:36` (`auth_kind` log field) |
| Tests edit | `auth/test_deps.py` (key + `auth_kind` parts), `test_isolation.py:107-115`, `test_logs.py:81,119,247`, `test_healthz_cors.py:20`, `test_service_modes.py:43`, `test_combined_integration.py:54`, `emails/test_auth_dependency.py:33-38` (uses `/v1/api-key` as probe: switch to `/v1/sessions`), `emails/test_routes.py:96`, `data/test_documents.py:6,39` |
| Web | `Settings.test.tsx:37-53`, `legal.test.tsx:46-51`, `PrivacyPolicy.tsx:30`, `Terms.tsx:27` (drop API-key wording); optional: `/API key/` regex in e2e `journeys:57`, `shell-csp:54`, `session-flow:57`, `signed-out:34` |
| Docs | `docs/onolys/reference/public-api.md:14` (row "Account key") |
| Regenerate | `python onolys/api/tools/gen_contracts.py` (writes `openapi.json` + `docs/contracts/public`; expect no contracts diff, `docs/contracts` has 0 key matches), `npm --prefix onolys/web run gen:api` (`schema.d.ts`) |
- `Authenticator.authenticate(bearer, api_key, ...)` loses its 2nd param; all callers are in `auth/deps.py` and `test_deps.py` [verified: grep '\.authenticate(' → only those].
- Eval untouched: no key use [verified: grep -i 'api_key|X-API-Key' eval/backend/src → 0]; it imports `onolys_api.auth` only for verifiers, which stay.
- Firestore rules: **no `api_keys` entry exists** [verified: grep -i 'api_key|api-key' onolys/firebase eval/firebase → 0]; catch-all deny covers it. Brief's "rules entry" item dropped.

**R2 Tags / `v*`**
- Tags (local = remote): `engine-v0..v5`, `engine-v7` (**no v6**), `iaudit-archive`. No `v*` tags exist [verified: `git tag -l 'v*'` → 0; `gh api .../tags` → 0 `v*`]. `prod-*` tags stay (active ruleset `prod-tags` covers only `refs/tags/prod-*`, so deletion is not blocked).
- `engine-v0` is **not** an ancestor of main (`7b8fbc03`); the rest are. PR body records tag→SHA table.
- Remove: `prod-deploy-prod.yml` `push: tags: v*` (:37-39), tag-push branch in "Pick the commit" (`REF_TYPE`, `TAG_SHA`, :94-114, :99-100), header comments (:4,14,16); `hosting_release.py:62` → `{("branch","main")}` both roles; `test_hosting_release.py:182,206`; `docs/onolys/reference/infra.md:11` ("version-tag triggers").
- **Missed by brief:** Terraform WIF also admits the tag push: `onolys/infra/deployer.tf:6` (prod deployer condition), `resolver.tf:5,34` (`startsWith(...@refs/tags/v)`), tests `environment.tftest.hcl:296-298,661-662`. Tighten all to dispatch-on-main. Eval infra has none [verified: grep 'refs/tags' eval/infra → 0].
- Keep `engine-vN` CHANGELOG headings (parsed by `public.py:61`).

**R3 Combos add-on** (every `combos.yaml` row has `addon: none`; no pipeline YAML sets `addon` [verified: grep -i addon *.yaml → only combos.yaml])
- Remove: `combos/__init__.py` (`Combo.addon`, `addon_path`, row validation), `combos.yaml` `addon:` keys, `constants.py:11` `NO_ADDON`, `loader.py:14-15,143-168` (match on `(segment, coder)` only; `ResolvedCombo` loses `addon_text/addon_file`), `state.py:58-61`, `engine.py:102-104`, `steps/prompt.py:40-45` `with_addon`, its calls (`oneshot.py:23,39`, `llm_code.py:31,57,91,447`).
- Tests: `test_combos.py` (add-on cases), `test_loader_combo.py`, `steps/test_llm_code.py:542-590,698`, `steps/test_part_examples.py` add-on assertions.
- core-rules R1: engine code change ⇒ bump `pyproject` 0.22.0→0.23.0 and add `## engine-v23` `[Engine]` line ("add-on removed; behaviour unchanged"). Names stay `combos` (renamed in Part 2).

**R4 Small items**
- `.github/path-filters.yml:17` and its case `scripts/ci/path_filters_cases.json:37` (missed by brief; table must match). `onolys/infra/modules/hosting-publisher/` is absent [verified: ls modules → no such dir].
- `eval/backend/Dockerfile:31` ffmpeg. Eval never calls it [verified: grep -rl 'ffmpeg|ffprobe' eval/*/src eval/core → 0; `onolys_api.audio` is banned for eval, `pyproject.toml:55`]. **Missed:** `scripts/ci/check_image_advisories.py:62-76` (run by `eval-ci.yml:194`) raises unless a Debian `ffmpeg` is in the image; relax to "has Debian packages + `/opt/venv` Python packages" (product image keeps ffmpeg).
- `tokens:generate` comment: real script is `gen:tokens` (`package.json:10`). Fix `tokens.ts:1,219`, regenerate `tokens.css` (`npm run gen:tokens`); no test pins the header [verified: grep 'tokens:generate' web/tests → 0].
- Primary checkout (not in PR; agent does it post-merge): delete untracked `engine/ engines/ frontend/ web/ infra/` outright, without listing contents (owner: everything needed is in the repo; no local copies kept). Includes `infra/{terraform.tfvars,*.auto.tfvars,prod/live.tfvars,.terraform}` and `frontend/.env.local`.

**R5 Docs link fix.** `docs/futures.md:9` links to the deleted `agent_files/chore-audit-20261201-0350/report.md` (2 links: the F-059 anchor + path); remove both, keep the sentence, so `repo-docs-links` stays green on this PR. 04 adds the feature-flags note.

**R6 Quickstart removal** (owner decision: delete; found by `grep -rIni quickstart`, excl. `agent_files`)
| Action | Where |
|---|---|
| Delete | `onolys/api/tests/tools/test_quickstart.py` (whole file; delete `tests/tools/` if it then holds nothing else) |
| Delete | `api_docs.py`: the `QUICKSTART` constant (:5-~58) and its use in `DESCRIPTION` (:72); `DESCRIPTION` keeps the intro sentences; module docstring (:1) drops "with curl quickstart" |
| Delete | `test_public_contract.py:107-109` `test_quickstart_in_openapi_description` |
| Delete | `onolys/api/scripts/dev.sh`: `--quickstart` flag (:4,6,19,21), `MODE=quickstart`, `jq ffmpeg` need (:26), quickstart extraction + run (:95-118, `quickstart@example.org` account); `--check` and the plain dev server stay |
| Delete | `tests/scripts/test_dev_script_and_image.py:69-100` `test_dev_script_checks_and_runs_combined_quickstart` (the other tests in the file stay) |
| Delete | Nightly: this is the only test with marker `nightly` [verified: grep `mark.nightly` onolys/api -> 1], so remove the `api-nightly` job in `.github/workflows/prod-nightly.yml:20-38` (its comment :22 names the quickstart) plus any `needs`/summary reference to it, and the `nightly` marker line `onolys/api/pyproject.toml:117`. If another test with the marker exists at implementation time, keep the job and marker and edit the comment only |
| Edit | `docs/onolys/testing/local-setup.md:9` (drop "The quickstart also needs jq" and, if nothing else needs it, jq; ffmpeg stays for audio tests), `:33-39` (delete the "API quickstart" section and the `dev.sh --quickstart` command; keep the preflight `--check` text), `docs/onolys/testing/README.md:7` (row text: drop "and the API quickstart"), `onolys/api/README.md:42,44,58` (drop `--quickstart` mentions) |
| Regenerate | `gen_contracts.py` (`openapi.json` `info.description` shrinks; `docs/contracts` has no quickstart text), `npm --prefix onolys/web run gen:api` (`schema.d.ts` carries the description) |
Gate: `grep -rIni quickstart . --exclude-dir=node_modules --exclude-dir=agent_files --exclude-dir=.git` -> 0 (CHANGELOG history aside).

## Architecture
One PR, then ordered post-merge ops (agent, via `gh`/`gcloud`/`tf.sh`):
1. Merge PR → staging auto-deploys.
2. **Immediately** `gh api -X DELETE repos/Onolys/onolys/environments/production/deployment-branch-policies/67595459` (`v*` tag policy; eval env already main-only). Old code needs it, new code forbids it (`!=` check), so no prod release between merge and this step.
3. Agent runs `onolys/infra/tf.sh staging plan` (check: only the WIF `attribute_condition` changes), then `apply`; then the same for `prod` (deployer). Staging first, plan always read before apply.
4. Delete tags local + remote: `git push origin :refs/tags/<t>` ×8, `git tag -d`.
5. Delete Firestore `api_keys` docs per env (below; agent, gcloud is available).
6. Delete the untracked root leftovers in the primary checkout (R4).

**Firestore `api_keys`:** agent deletes the docs on staging and prod (gcloud available; no owner step). `gcloud firestore bulk-delete --collection-ids=api_keys --database='(default)' --project=onolys-staging`, then `--project=onolys` (prod). Envs: staging + prod only (eval has no key code). One-off, no script in repo. Verify with a throwaway `uv run` snippet (`db.collection('api_keys').limit(1).get()` empty), kept out of git. Idempotent.


## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | `auth_kind` | Remove entirely (type, `request.state`, log field) | Keep constant `"token"` | Would be dead after keys go; no infra reads it [verified: grep auth_kind infra → 0] |
| 2 | Quickstart | Delete entirely (R6): `test_quickstart.py`, `api_docs.py` quickstart, `dev.sh --quickstart`, nightly test/job, docs | Keep bearer-only | Owner decision (matches brief); it demoed the key header and nothing else needs it |
| 3 | WIF tag clause | Remove in same PR; agent applies staging then prod, plan checked first | Leave in TF | Dead permission widening; user said remove `v*` |
| 4 | Firestore delete | Agent runs `gcloud firestore bulk-delete` on staging + prod, after merge | Repo script | One-time, no reuse |
| 5 | Login-persistence check | Removed from scope | Emulator + real-site check | Owner decision; not part of this restructure |
| 6 | Legal text | Drop API-key wording | Leave | Data no longer collected |
| 7 | engine-v0 | Delete, SHA in PR body | Archive branch | Locked: delete |

## Manual steps
- Owner: eyeball Terms/Privacy diff.
- No other owner steps: Firestore delete, `terraform apply` and root-leftover deletion are agent-run.

## Risks / Open Questions
- [RESOLVED: DELETE quickstart: `test_quickstart.py`, `api_docs.py` quickstart, `dev.sh --quickstart`, the nightly test/job, docs mentions (R6)]
- [RESOLVED: agent deletes the Firestore `api_keys` docs on staging and prod (gcloud available)]
- [RESOLVED: agent runs `terraform apply` of the WIF tightening, staging then prod, plan checked first]
- [RESOLVED: delete root untracked `engine/ engines/ frontend/ web/ infra/` (incl. `frontend/.env.local`) without listing; owner: everything needed is in the repo, no local copies kept]
- [RESOLVED: login-persistence check REMOVED from scope entirely]
- [RESOLVED: bump engine to 0.23.0 / engine-v23, core-rules R1] 
- [RESOLVED: `engine-v0` unreachable commit accepted; SHAs recorded]
- [DEFERRED] `combos` → `allowed_pipelines.yaml` rename, `auth/cache.py` → `http.py` (Part 2).

## Acceptance Criteria
- `grep -rIiE 'api_keys|X-API-Key|ApiKey|/api-key|current_user_token_only|auth_kind' onolys eval docs scripts .github` (excl. `agent_files`, node_modules) → 0, apart from unrelated `resend_api_key`/Firebase web key hits.
- `grep -rIni quickstart . --exclude-dir=node_modules --exclude-dir=agent_files --exclude-dir=.git` → 0; `test_quickstart.py` gone; `dev.sh` accepts only `--check`; `prod-nightly.yml` has no quickstart step/job; `docs/futures.md` has no link to `agent_files`.
- `grep -rIiE "addon|add-on|NO_ADDON|with_addon" onolys eval docs` → 0 (CHANGELOG history lines aside).
- `grep -rIn "v\*" .github scripts onolys/infra` → 0 `v*` tag refs; `hosting_release.py` expects only `main`.
- `git tag -l 'engine-v*' iaudit-archive` and `git ls-remote --tags origin` show only `prod-*`; `gh api .../environments/production/deployment-branch-policies` lists only `main`.
- `gen_contracts.py --check` (openapi description regenerated without quickstart), `npm run check:api`, `tf test`, impacted pytest/vitest, ruff, `npm run lint`/typecheck pass; eval-ci image scan passes without ffmpeg; engine `test_changelog` passes.
- `terraform plan` staging/prod: only WIF condition diffs. Firestore `api_keys` empty in both envs.
- Primary checkout `git status` clean; `ls frontend web infra engine engines` → none.

---
status: approved
summary: Index of the 8 sub-project PRDs (clinician auto-detect + access/limits): order, dependencies, shared files, resolved decisions
date: 2026-12-05
---
# Clinician auto-detect + access and limits: design index

Brief: [brainstorm.md](brainstorm.md) (approved, 31 locked decisions).

## Sub-projects
| # | Name | One-line scope | Depends on | PR order | Status | PRD |
|---|---|---|---|---|---|---|
| 01 | Tips | Engine `keep` 5 to 7, new `show: 3`; product `getReport` trims at serve time, eval untouched | none | 1 (Phase 1) | approved | [PRD](01-tips/PRD.md) |
| 02 | Report text | Delete "N utterances, M from the practitioner..." line (section + dialog) and its dead code | none | 2 (Phase 1) | approved | [PRD](02-report-text/PRD.md) |
| 03 | Access flags | Flag model `{enabled, memberOf}` per doc, all flags OFF by default (no code defaults); `app_access` email allowlist gate in `Authenticator`, `coding_miti` flag, web no-access view | none | 3 (Phase 1) | approved | [PRD](03-access-flags/PRD.md) |
| 04 | Monthly caps | UTC month caps (upload 10, interview 5), charge at submit, one refund hook, day-cap code deleted | none; must merge before 05 | 4 (Phase 2) | approved | [PRD](04-monthly-caps/PRD.md) |
| 05 | Run queue | New `queued` ("Waiting") state, auto-start on every run release, sweep backup, delete `POST /sessions/{id}/runs` + Start button | 04 | 5 (Phase 2) | approved | [PRD](05-run-queue/PRD.md) |
| 06 | Credits alert | `provider_credits_exhausted` permanent code (no retry, refunded) + prod alert policy with one-line code list (owns the list) | none (refund via 04) | 6 (Phase 1, own small PR) | approved | [PRD](06-credits-alert/PRD.md) |
| 07 | Clinician detect | `Engine.detect_clinician` on first 10 turns; transcribe/upload paths call it then `maybe_start_first_run`; picker, endpoints, `speaker_confirmed` deleted | 04, 05 | 7 (Phase 3) | approved | [PRD](07-clinician-detect/PRD.md) |
| 08 | Eval detect metric | Eval "Detection" run kind, role-blind cells, `clinician_detection_accuracy` report, incl. Jev | 07 | 8 (Phase 4) | approved | [PRD](08-eval-detect-metric/PRD.md) |
| 09 | Usage module | `usage/` restructured: `allowance.py` (`Usage` class bound to the txn: one call per charge/refund site, uploads + interviews), `slots.py` (run slots + one open interview), `limits.py`, `docs.py`; `usage/charge.py` deleted; new `concepts/usage.md` | 04 (same branch, lands in PR #208) | 4 (with 04) | approved | [PRD](09-usage-module/PRD.md) |

## Dependency graph
```mermaid
graph LR
  SP04 --> SP05 --> SP07 --> SP08
  SP04 --> SP09
  SP04 -. refund rule .-> SP07
  SP04 -. refund rule .-> SP06
  SP01 ~~~ SP02
  SP03 ~~~ SP06
```
- Chain: 04 -> 05 -> 07 -> 08. 05 after 04 (same files, rebases on it). 07 rebases last among product PRs (SP04/SP05 shared files). 08 needs 07's engine function.
- Independent: 01, 02, 03, 06 (06 only soft-links to 04: refund is automatic once 04 lands; 07 adds `clinician_detection_failed` to 06's alert list, one line).

## Shared-file merge points
| File | SPs | Note |
|---|---|---|
| `pipeline/{start,reservations,run}.py` | 04, 05, 07 | 04 first; 05 rebases; 07 (`start.py`: `maybe_start_first_run` caller) last |
| `sessions/sweep.py` | 04, 05 | 04 first |
| `sessions/{inputs,lifecycle}.py` | 04, 05, 07 | 07 rebases after 04/05 |
| `sessions/state.py` | 04, 05, 07 | same chain |
| `routes/runs.py` | 01, 03, 04, 05 | 01 `get_report`; 05 deletes `POST /sessions/{id}/runs` (03 gate on it goes away) |
| `routes/sessions.py` | 03, 04, 05, 07 | 03 `require_flag` on create |
| `routes/transcript.py` | 04, 07 | 04 `PUT /transcript` charge; 07 detection |
| `pipeline/engine.py` | 01, 07 | additive, trivial merge (`Engine.tips_show`, detection call) |
| `tasks/runner.py` | 04, 05 | |
| `tasks/errors.py` | 06, 07 | 07 adds `clinician_detection_failed` (permanent) |
| `utils/constants.py`, `utils/errors.py` | 03, 04, 05, 06, 07 | append-only: 03 flags/`no_access`, 04 renames `daily_cap_reached`, 05 drops `concurrent_runs`, 06 `provider_credits_exhausted`, 07 `clinician_detection_failed` |
| `utils/config.py` | 04, 05 | |
| `features/session/SessionPage.tsx`, `timeline.ts` | 04, 05, 07 | 04 first, 05 then 07 |
| `web/src/api/errors.ts` | 03, 04, 05, 06, 07 | message map, append/remove entries |
| `app/analytics/reasonForError.ts` | 03, 04, 05, 06 | |
| `features/dashboard/NewSessionChooser.tsx` | 03, 04 | 03 hides cards/no-types note; 04 usage copy |
| `app/routes.tsx` | 03, 07 | 07 removes speaker routes |
| `infra/modules/environment/alerts.tf` | 06 (owns list), 07 (one line) | |
| `infra/modules/environment/services.tf`, `variables.tf` | 04 | |
| Generated: `openapi.json`, `docs/contracts/public/`, `web/src/api/schema.d.ts` | 03, 04, 05, 06, 07 | regenerate in every PR; expect conflicts, regen last |
| Docs `public-api.md`, `data-model.md`, `session-lifecycle.md` | 01, 03, 04, 05, 07 | |
| `usage/{charge→allowance,slots}.py` | 04, 05, 09 | 09 lands in PR #208; 05 must call `usage.slots` (release, auto-start) and `Usage.charge` (queued retry) instead of `usage/charge.*` |

No overlap: 02 (web report files), 08 (eval only).

## Locked decisions and cross-cutting interfaces
- Decision log: [brainstorm.md](brainstorm.md) #1-#31 (all locked). PRDs cite their numbers.
- **SP04 refund helper:** one helper called inside the failing transaction on every failure path; any failure whose kind is not `user_file` refunds automatically with no extra wiring; `transcription_failed` is reclassified as a system failure (refunded) and upload file-check discards refund inside `discard_failed_upload` (owner). Used by SP06 `provider_credits_exhausted` and SP07 `clinician_detection_failed`.
- **SP05 `start_run` / `start_next_queued`:** single start transaction (run or `queued`); `start_next_queued(db, queue, settings, uid)` runs post-commit on every release. SP07 reaches it via `maybe_start_first_run` (post-commit, never inside the detect/advance txn).
- **SP07 `Engine.detect_clinician(turns, *, llm, model="cheap", metrics=None, deadline=None) -> ClinicianDetection`:** used by API transcribe/upload paths and by SP08 eval cells (Jev via `llm.decide`).

## Resolved Questions (all closed; none open)
Owner decisions:
- [RESOLVED: `transcription_failed` is refunded (owner)] SP04.
- [RESOLVED: upload file-check failures (`audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long`) are refunded in the discard transaction; docstring/docs fixed (owner)] SP04.
- [RESOLVED: `clinician_detection_failed` added to the immediate-alert list in `alerts.tf`; SP07 adds the one line, SP06 owns the list (owner)] Cross-cutting (SP06, SP07).
- [RESOLVED: one LLM call (~1-3 s) on `PUT /transcript` accepted, 30 s deadline (owner)] SP07.
- [RESOLVED: flag model is one doc per flag `{enabled, memberOf}` (old override fields removed); every flag OFF unless `enabled: true`, no code defaults (API `FLAG_DEFAULTS` -> name-only registry, web deleted); owner creates docs after deploy, product closed until then (owner); dev/emulator/e2e seeds turn all three on; `/me` failure shows no-access state, accepted risk (owner)] SP03.
- [RESOLVED: Anthropic credit-balance fixture is a temporary placeholder (SDK exception class + remembered text); real body will be reported by the owner when hit (owner)] SP06. [DEFERRED] replace with the real body.
Defaults taken:
- [RESOLVED: default - signature param plus load-time check for `show`] SP01.
- [RESOLVED: default - accept prompt-only best-first order] SP01.
- [RESOLVED: default - `aria-describedby={undefined}` on `DialogContent`; verify during implementation, omit if no warning] SP02.
- [RESOLVED: default - usage/upload-limits gate follows from R2; verify during implementation no unauthenticated page calls them] SP03.
- [RESOLVED: default - owner lists exact verified addresses before deploy] SP03.
- [RESOLVED: default - reuse `not_allowed` analytics bucket] SP03.
- [RESOLVED: verify during implementation (grep); default - delete dead `decide_start`/concurrency helpers] SP05.
- [RESOLVED: default - accept stale settle on read paths waiting for sweep (<=15 min)] SP05.
- [RESOLVED: default - `max_active_runs` configurable; loop starts as many queued sessions as slots allow] SP05.
- [RESOLVED: default - Gemini prepay depletion not detected] SP06.
- [RESOLVED: verify during implementation on pinned litellm; default - else read `exc.response.json()`] SP06.
- [RESOLVED: default - Anthropic discriminated by body message match, not blanket 400] SP06.
- [RESOLVED: default - neutral A/B labels; real-label comparison later via SP08] SP07.
- [RESOLVED: default - uploads run only the 2-speaker rule] SP07.
- [RESOLVED: verify during implementation with one real call; default - Jev accepts arbitrary prompt with choices clinician/client] SP08.
- [RESOLVED: default - `engine="clinician-detect"` reserved value, `task` derived] SP08.
- [RESOLVED: default - thin separate detection loader] SP08.
- [RESOLVED: default - sessions with <2 speakers are n/a] SP08.
- [RESOLVED: default - correct iff equals the pinned speaker] SP08.

## Manual steps (owner-only)
- SP03 (AFTER PR 3 deploys; every flag is off until its doc says `enabled: true`, so the product is closed for everyone until then, accepted): in prod Firestore create `feature_flags/app_access` (`enabled: true`; add lowercase emails in `memberOf` incl. owner only to restrict to a list), `feature_flags/coding_miti` (`enabled: true`) and `feature_flags/ai_interview` (`enabled: true`).
- SP03: staging gets the same three docs after its deploy.
- SP03: tick the PR-description checklist; verify a listed account loads `/new` with both cards and an unlisted one sees the no-access view. Later: add email to `app_access.memberOf` (~1-2 min lag); switch a feature off via its doc `enabled: false`.
- SP04: if any environment sets a `session_cap_day` Terraform override, rename to `session_cap_month` before apply (none found in repo).
- SP06: no manual capture step (placeholder fixture; owner reports the real Anthropic body when hit).

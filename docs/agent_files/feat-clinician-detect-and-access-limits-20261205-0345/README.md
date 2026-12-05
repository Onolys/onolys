---
status: draft
summary: Index of the 8 sub-project PRDs (clinician auto-detect + access/limits): order, dependencies, shared files, open questions
date: 2026-12-05
---
# Clinician auto-detect + access and limits: design index

Brief: [brainstorm.md](brainstorm.md) (approved, 31 locked decisions).

## Sub-projects
| # | Name | One-line scope | Depends on | PR order | Status | PRD |
|---|---|---|---|---|---|---|
| 01 | Tips | Engine `keep` 5 to 7, new `show: 3`; product `getReport` trims at serve time, eval untouched | none | 1 (Phase 1) | draft | [PRD](01-tips/PRD.md) |
| 02 | Report text | Delete "N utterances, M from the practitioner..." line (section + dialog) and its dead code | none | 2 (Phase 1) | draft | [PRD](02-report-text/PRD.md) |
| 03 | Access flags | `app_access` (closed default, email allowlist) gate in `Authenticator`, `coding_miti` flag, web no-access view | none | 3 (Phase 1) | draft | [PRD](03-access-flags/PRD.md) |
| 04 | Monthly caps | UTC month caps (upload 10, interview 5), charge at submit, one refund hook, day-cap code deleted | none; must merge before 05 | 4 (Phase 2) | draft | [PRD](04-monthly-caps/PRD.md) |
| 05 | Run queue | New `queued` ("Waiting") state, auto-start on every run release, sweep backup, delete `POST /sessions/{id}/runs` + Start button | 04 | 5 (Phase 2) | draft | [PRD](05-run-queue/PRD.md) |
| 06 | Credits alert | `provider_credits_exhausted` permanent code (no retry, refunded) + prod alert policy with one-line code list | none (refund via 04) | 6 (Phase 1, own small PR) | draft | [PRD](06-credits-alert/PRD.md) |
| 07 | Clinician detect | `Engine.detect_clinician` on first 10 turns; transcribe/upload paths call it then `maybe_start_first_run`; picker, endpoints, `speaker_confirmed` deleted | 04, 05 | 7 (Phase 3) | draft | [PRD](07-clinician-detect/PRD.md) |
| 08 | Eval detect metric | Eval "Detection" run kind, role-blind cells, `clinician_detection_accuracy` report, incl. Jev | 07 | 8 (Phase 4) | draft | [PRD](08-eval-detect-metric/PRD.md) |

## Dependency graph
```mermaid
graph LR
  SP04 --> SP05 --> SP07 --> SP08
  SP04 -. refund rule .-> SP07
  SP04 -. refund rule .-> SP06
  SP01 ~~~ SP02
  SP03 ~~~ SP06
```
- Chain: 04 -> 05 -> 07 -> 08. 05 after 04 (same files, rebases on it). 07 rebases last among product PRs (SP04/SP05 shared files). 08 needs 07's engine function.
- Independent: 01, 02, 03, 06 (06 only soft-links to 04: refund is automatic once 04 lands; 07 adds its code to 06's alert list only if that open item is accepted).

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
| `infra/modules/environment/alerts.tf` | 06 (07 maybe one line) | |
| `infra/modules/environment/services.tf`, `variables.tf` | 04 | |
| Generated: `openapi.json`, `docs/contracts/public/`, `web/src/api/schema.d.ts` | 03, 04, 05, 06, 07 | regenerate in every PR; expect conflicts, regen last |
| Docs `public-api.md`, `data-model.md`, `session-lifecycle.md` | 01, 03, 04, 05, 07 | |

No overlap: 02 (web report files), 08 (eval only).

## Locked decisions and cross-cutting interfaces
- Decision log: [brainstorm.md](brainstorm.md) #1-#31 (all locked). PRDs cite their numbers.
- **SP04 refund helper:** one helper called inside the failing transaction on every failure path; any failure whose kind is not `user_file` (permanent system-kind codes) refunds automatically with no extra wiring. Used by SP06 `provider_credits_exhausted` and SP07 `clinician_detection_failed`.
- **SP05 `start_run` / `start_next_queued`:** single start transaction (run or `queued`); `start_next_queued(db, queue, settings, uid)` runs post-commit on every release. SP07 reaches it via `maybe_start_first_run` (post-commit, never inside the detect/advance txn).
- **SP07 `Engine.detect_clinician(turns, *, llm, model="cheap", metrics=None, deadline=None) -> ClinicianDetection`:** used by API transcribe/upload paths and by SP08 eval cells (Jev via `llm.decide`).

## Risks / Open Questions
- [OPEN] SP01: Cleanest hook for `show`: step-signature param vs loader-level extraction. Default: signature param plus load-time check.
- [OPEN] SP01: "Best-first" tip order is a prompt instruction only. Default: accept; SP08 eval shows all kept tips.
- [OPEN] SP02: Radix Dialog dev warning without Description. Default: `aria-describedby={undefined}` on `DialogContent`; omit if no warning appears.
- [OPEN] SP03: Gate on `usage`/`upload-limits` GETs follows from R2; confirm no unauthenticated landing page calls them.
- [OPEN] SP03: Owner's account must be a verified email on a listed address; confirm exact addresses before step 1.
- [OPEN] SP03: Should `no_access` get its own analytics REASONS bucket? Default: reuse `not_allowed`.
- [OPEN] SP04: `transcription_failed` is `user_file` kind so not refunded; arguably a system failure. Default: follow kind (no refund).
- [OPEN] SP04: Upload file-check failures (`audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long`) now cost a unit under #13; recommend refund. Default: follow #13 (no refund), fix docstring/docs.
- [OPEN] SP05: Post-04 `usage/limits.py` may hold dead `decide_start`/concurrency helpers; delete what has no caller (grep at implementation).
- [OPEN] SP05: Stale settle on read paths has no queue; queued session waits for sweep (<=15 min). Default: accept.
- [OPEN] SP05: `max_active_runs` is configurable (default 1); loop starts as many queued sessions as slots allow.
- [OPEN] SP06: Real provider error payloads needed for fixtures (owner/Anthropic console for one real "credit balance too low" body); build from SDK exception classes meanwhile.
- [OPEN] SP06: Gemini prepay depletion 429 not distinguishable from rate limit. Default: not detected.
- [OPEN] SP06: Does litellm preserve `body`/`code` for OpenAI `insufficient_quota`? Verify on pinned `litellm>=1.111.0`; else read `exc.response.json()`.
- [OPEN] SP06: Anthropic has no machine code; discriminate by body message match (helper), not blanket 400.
- [OPEN] SP07: Do real labels (`Counselor`, `Dr X`) improve accuracy enough to show them? Default: A/B; SP08 can compare.
- [OPEN] SP07: Uploads with <2 speakers get 422 `speakers_not_separated`; vs full `check_transcript` on uploads. Default: only the 2-speaker rule.
- [OPEN] SP07: `PUT /transcript` latency now includes one LLM call (~1-3 s). Default: acceptable, deadline 30 s.
- [OPEN] SP08: Does the existing Jev deployment accept an arbitrary prompt with choices clinician/client? Check with one real call before building the UI.
- [OPEN] SP08: Cell/run docs shape (`task` on `EvalCell.engine`, dup-check). Default: `engine="clinician-detect"` reserved value, `task` derived.
- [OPEN] SP08: Compare loader is coding-shaped. Default: thin separate detection loader.
- [OPEN] SP08: Datasets may use one name for both roles or role-only labels; sessions with <2 speakers are n/a.
- [OPEN] SP08: Several `clinician_labels` per session in manifest. Default: correct iff equals the pinned speaker.
- [OPEN] Cross-cutting: SP06 suggests adding `clinician_detection_failed` to the immediate-alert list; brief #20 scopes the list to provider-credit codes. Default: credits only.

## Manual steps (owner-only)
- SP03 (before merge/deploy; default is closed): prod Firestore `feature_flags/app_access` with `enabled: false` and lowercase emails in `users_on` (incl. owner); never `enabled: true` in prod.
- SP03: staging `feature_flags/app_access` with `enabled: true` (or a `users_on` list) before staging deploys.
- SP03: tick the PR-description checklist; verify listed account loads `/new`, unlisted sees no-access view. Later: add email to `users_on` (~1-2 min lag); switch off uploads via `feature_flags/coding_miti` `enabled: false`.
- SP04: if any environment sets a `session_cap_day` Terraform override, rename to `session_cap_month` before apply (none found in repo).
- SP06: capture one real Anthropic "credit balance too low" error body (console) for fixtures.

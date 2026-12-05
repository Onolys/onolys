---
status: done
summary: 6 violations, 6 fixed
date: 2026-12-05
---

# Analytics compliance audit: PR #202

Scope: `git diff origin/feat/billing-analytics-flags...HEAD` plus every existing product feature in `onolys/web/src`, checked against `docs/rules/analytics-rules.md`. Paths are under `onolys/web/` unless stated. Line numbers are from before the fixes.

## Violations found and fixed

| # | Rule | Evidence | Fix commit |
|---|---|---|---|
| V1 | 5, 7 | `src/app/analytics/withAnalytics.ts:47,49,50` wrapped `refreshUser` (silent refresh on window focus, `VerifyEmail.tsx:73-77`), `checkEmailVerificationCode` (ownership probe on load, `AuthAction.tsx:91`) and `verifyPasswordResetCode` (code check on load, `AuthAction.tsx:198`) with a step, so silent calls emitted `auth_error`. Now passed through with `bind`. | f1154f21 |
| V2 | 1, 5 | `confirmPasswordReset` (`withAnalytics.ts:51`) tracked only its error path. `applyEmailChange` (`withAnalytics.ts:53`), a user click (`AuthAction.tsx:277`), was not observed. Added `password_reset_completed`, `email_change_applied` and the `email_change` step. | 3d56b600 |
| V3 | 6 | `src/app/analytics/reasonForError.ts:4-35` missed user-visible codes from `src/api/errors.ts` `MESSAGES` and `src/design-system/auth/errors.ts` `mapAuthError` (for example `rating_invalid`, `concurrent_runs`, `rate_limited`, `unauthenticated`, `auth/too-many-requests`, `auth/expired-action-code`), so they fell into `other`. Mapped to existing buckets, adding `invalid_input`, `invalid_state`, `not_allowed` and `browser_blocked` where none fit. | 368d04dd |
| V4 | 1 | `speaker_confirm` (`SpeakerGate.tsx:62`) and `interview_finish` (`InterviewPage.tsx:213,224`) can fail but sent no `reason`. | e50e0c65 |
| V5 | 1 | "Cancel upload", "Retry upload" and "Resume upload" (`src/features/upload/UploadSlot.tsx:30-37,126,136`) sent nothing. Added `upload_cancel` and `upload_retry`. Retry and resume are tracked when the restarted run settles as done or failed. Automatic retries stay silent. | 91e8f6fe |
| V6 | 1 | "Continue" on the change goal recovery form (`src/features/session/SetupFallback.tsx:53`) submits a save with an outcome and sent nothing. Added `goal_save`. | ffdfc20c |

Each fix commit also updates the event table in `docs/onolys/implementation/web-analytics.md` (rule 14) and adds payload assertions at the call site (rule 13).

## Per-rule result

| Rule | Status | Evidence | Fix commit |
|---|---|---|---|
| 1 Track outcomes | Violation, fixed | V2, V4, V5, V6. Session create, coding start/retry, cancel, delete, interview create/finish and speaker confirm already track both paths. | 3d56b600, e50e0c65, 91e8f6fe, ffdfc20c |
| 2 Entry points | Compliant | `data-track` on new session, start interview, upload different, interview begin, coded transcript, footer links, theme toggle. All values are in `CLICK_TARGETS`. Other links are listed under judgment calls. | none |
| 3 Routes | Compliant | All 17 `ROUTES` in `src/constants.ts:39-57` are routed in `src/app/routes.tsx` and titled in `PAGES` in `src/app/routeTitle.tsx`. No feature calls `page_view`. | none |
| 4 Views | Compliant | `report_section_view` in `ReportSections.tsx:60`. No other section clearly needs a view event. | none |
| 5 AuthService mapping | Violation, fixed | V1, V2. Every `AuthService` method in `src/design-system/auth/types.ts:28-60` appears in `withAnalytics.ts`. | f1154f21, 3d56b600 |
| 6 Error codes | Violation, fixed | V3 | 368d04dd |
| 7 Silent calls | Violation, fixed | V1. The interview unload `end` call (`InterviewPage.tsx:264`), polling and `getToken` send nothing. | f1154f21 |
| 8 Catalogue literals | Compliant | Every `track` call passes literals or `reasonForError()`. `sanitizeParams` in `track.ts:102-110` drops anything else. | none |
| 9 Identity and campaign | Compliant | Only `identifyAnalyticsUser` sets the user, hashed in `userId.ts`. The query allowlist in `routeTemplate.ts:8-16` holds `utm_*` and `ref` only. | none |
| 10 One path, consent | Compliant | Only `gtag.ts` touches `gtag` or `dataLayer`. `track.ts:77,114` checks consent. | none |
| 11 CSP | Compliant | GA hosts are in `firebase.json:30` and asserted in `tests/hosting.test.ts:13-22` and `scripts/ci/tests/test_hosting_release.py:144-158`. | none |
| 12 Privacy policy | Compliant | "Analytics and cookies" in `PrivacyPolicy.tsx:57-72` covers the `_ga` cookies, consent storage and hashed ID. The new events add no new data category. | none |
| 13 Payload tests | Compliant | Exact payloads are asserted for every event, including the new ones. | with each fix |
| 14 Event table | Compliant | The table matches `EVENTS` after the fixes. | with each fix |

## Judgment calls (not fixed, owner to decide)

1. **Events on `/auth/action` use `/not-found` metadata.** `track.ts:129-130` gives events there `page_location=/not-found` and the title "Page not found · Onolys". The route is registered, so rule 3 holds. The neutral labelling is intended: `tests/app/analytics/eventTracking.test.ts:101-117` asserts it, and PRD test 3 says `/auth/action` is never sent. To change it, send the `/auth/action` template with the title "Account".
2. **A network `TypeError` maps to `other`.** In `reasonForError.ts:38-44`, a failed API `fetch` has no error code, so rule 6 does not apply. Mapping `TypeError` to `network` would match what `uploader.ts` already does.
3. **The outcome of "Start talking" is not tracked.** `InterviewPage.tsx:145` sends only `ui_click interview_begin`. Mic start and the relay connection fail separately, so the owner needs to define what counts as success.
4. **"Test microphone" is not tracked.** `NewInterviewPage.tsx:148` is a check with an outcome.
5. **Mobile Google sign-in success is not tracked.** `signInWithRedirect` never resolves, and `consumeRedirectError` returns `undefined` both after a successful redirect and when there was none. Fixing this needs a change to `@ds/auth`.
6. **`applyEmailVerification` success is missed when signed out.** `email_verified` fires only on an in-session flip (`AnalyticsEffects.tsx:39`). Adding an `onSuccess` event would count signed-in users twice.
7. **Failures of the manual "I've verified" check are no longer tracked.** It shares `refreshUser` with the silent focus refresh. Rule 7 says to track at the user action, but rule 5 forbids auth tracking in components. Success is still covered by `email_verified`.
8. **The first recording upload's outcome is not tracked.** `session_create` succeeds once the upload is prepared (`NewSessionPage.tsx:125`). The byte transfer runs as a background job, and its success or failure is not tracked.
9. **Some links have no `data-track`.** These are the "Start a new session" links (`SessionsPage.tsx:75`, `SessionPage.tsx:149,278`, `InterviewPage.tsx:329`, `NewInterviewPage.tsx:164`), the header nav (`Layout.tsx:42-50`) and the auth page links in `@ds`. The PRD says nav clicks are covered by page views.
10. **An interview that ends on time emits `interview_finish` without a click.** `InterviewPage.tsx:250` finishes when the relay ends the interview. The user's interview did end, so this was kept.
11. **The PRD lists fewer reasons and events than the code now has.** Its reason enum and event catalogue predate V2 to V6. GA needs no admin change: the new values belong to the existing `reason`, `step` and `outcome` dimensions.

## Checks run

- `npm run typecheck` passed. `npm run lint` passed.
- Changed tests, with the Auth and Firestore emulators: `withAnalytics`, `reasonForError`, `SpeakerGate`, `Interview`, `SessionPage`, and `UploadSlot.analytics`, `.resume` and `.fraction`. 8 files, 216 tests passed.

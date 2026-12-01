# A3 audit partial: onolys/web (incl. shared `src/design-system/`)

- Agent: A3
- Area: `onolys/web` (app + `src/design-system/`, which `eval/web` imports through `@ds`)
- Date: 2026-12-01
- Worktree / branch: `.worktrees/chore/audit` / `chore/audit`
- Inputs read: `docs/mission.md`, `docs/rules/{coding,core,infra,design,docs}-rules.md`, `AGENTS.md`, `objective.md`; all of `onolys/web/src` (not the generated `*.d.ts` bodies), configs, scripts, selected tests.

## Tools run

| Command | Result |
|---|---|
| `npx tsc --noEmit -p .` (onolys/web) | exit 0, no errors |
| `npx eslint .` (onolys/web) | 0 errors, 1 warning: `src/design-system/auth/pages/Login.tsx:30` react-hooks/exhaustive-deps (`form`) |
| `npm audit --omit=dev` / `npm audit` | 0 vulnerabilities / 0 vulnerabilities |
| `jscpd@4.0.5 --min-lines 10 --min-tokens 80` on `onolys/web/src` + `eval/web/src` | 3 clones: Login.tsx 44-66 vs Signup.tsx 34-56 (22 lines); `rating/miti-items.ts` 66-77 vs `report/sample.ts` 141-152 (11 lines); 1 in `eval/web/src/Runs.test.tsx` (not my area) |
| Python export scan (scratchpad `dead.py`): every named export in `onolys/web/src`, counted in `onolys/web/src` + `eval/web/src` (and separately in tests) | list of exports used nowhere / only in own file / only in tests; feeds A3-01, A3-02 |
| `grep` usage of every `design-system/index.ts` export in both apps | feeds A3-02 |
| `grep` of `catch`, `legacy/compat/no longer`, `VITE_*` in src + workflows | feeds D6/D4 findings |
| Unit tests (`npm test`) | NOT run: script needs Firebase emulators (unavailable) and infra rule 2 forbids local emulator-backed suites |

## Findings

| id | severity | confidence | dimension | area | rule/mission ref | evidence file:line | proposed fix | fix-PR group |
|---|---|---|---|---|---|---|---|---|
| A3-01 | S3 | high | D4 | web | coding 16, 17 | `src/api/types.ts:12,18,23,24,27` (AuditClaim/AuditEvidence/RunStats/ClaimVerdict/EvidenceRole/ReportBody aliases used nowhere); `src/features/report/chips.ts:16` (`diffChip`, tests only); `src/features/report/codedRows.ts:75` (`countsFromRows`, tests only); `src/api/errors.ts:49` (`ERROR_CODES`, tests only); `src/features/session/timeline.ts:43` (`STEP_LABELS`, tests only); `src/features/session/useSessionStatus.ts:21,182` (`runStartedAt` computed, never read by the app); `src/api/statusListener.ts:34` (`has_rating`, never read); `src/app/placeholders.tsx:12` (default "This page is a placeholder." unreachable; only `NotFound` remains) | Delete the dead exports/fields and their tests; rename `placeholders.tsx` to `NotFound.tsx` and drop the unreachable default | Dead |
| A3-02 | S3 | high | D4 | web | coding 16; brief: DS exports unused by both apps are dead | `src/design-system/index.ts:10,24,53,54,69,90,95,101` and the matching defs: never used by `onolys/web` or `eval/web`: AlertDialogAction, AlertDialogMedia, AlertDialogTrigger, AlertTitle, CardAction, CardTitle, DialogClose, DialogTrigger, DropdownMenuCheckboxItem, DropdownMenuGroup, DropdownMenuPortal, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuShortcut, DropdownMenuSub, DropdownMenuSubTrigger, DropdownMenuSubContent, TableCaption, TableFooter, `ThemePreference`; re-exports used only inside the DS: applyTheme/nextTheme/readTheme/saveTheme, useSlowPending, HEADER_CENTER_NAV, SLOW_START_MS, THEME_STORAGE_KEY, badgeVariants, buttonVariants, `cn`, *Props types; `src/design-system/styles/base.css:68-69` (`.ui-row-warning`, `.ui-row-success` used by neither app) | Delete unused components and CSS rules; trim `index.ts` to what the two apps import; drop their tests (`tests/design-system/ui/ui.test.tsx`, `overlays.test.tsx`) parts | Dead |
| A3-03 | S3 | high | D4 | web | coding 16; mission "no users" brief | `src/features/report/GlobalComment.tsx:16-18` ("Only legacy tN tokens" are parsed inline; others print `[reference unavailable]` at :29) | Decide one reference format with the engine; delete the `tN` parser and link only `global.onolys.evidence` | Dead |
| A3-04 | S3 | high | D4 | web | coding 16 | `src/features/rating/SetupFallback.tsx:2-3` ("a session that never got its change goal (created before this build ...)"); `src/constants.ts:34` + `src/app/routes.tsx:56` (`/sample-report` redirect alias kept for old links) | Remove the pre-build branch of the doc/behaviour (keep only the interview-PUT-failed case if still needed); delete the `/sample-report` alias and update `docs/reference/staging-e2e.md:252` in the same PR (docs rule 9) | Dead |
| A3-05 | S3 | high | D4/D2 | web | coding 17 ("Don't add guards or branches for settings prod never sets"); mission Non-goals ("Scoring a clinician's own rating card. The rating card is stored but a run does not use it") | `src/config.ts:13` `ratingEnabled()`; never set by any deploy (`.github/workflows/prod-deploy-prod.yml:300-307`, `prod-deploy-staging.yml:276-284` set no `VITE_RATING_ENABLED`); only e2e sets it (`tests/e2e/playwright.config.cjs:68`). Gated code: `src/features/session/slots.tsx:20`, `rating/RatingCard.tsx`, `rating/autosave.ts`, `rating/miti-items.ts`, `session/timeline.ts:85`, `dashboard/SessionsPage.tsx:73` (copy "shows you where it agrees with your own rating, line by line", a comparison the mission rules out) | Owner decision D-1. Default: delete the flag and the whole rating-card UI (RatingCard, autosave, rating parts of card.ts/miti-items, e2e `rating` project); keep only the change-goal field | Mission |
| A3-06 | S3 | high | D1/D7 | web | coding 19 ("same value in two files"), coding 11; `precheck.ts:3` claims served limits are "the only source of numbers" | `src/api/errors.ts:13,14,17-21` (hard-coded "1 MB", "50 words", "20 minutes", "300 MB", "mp3, wav, m4a, webm or ogg"); `src/features/upload/NewSessionPage.tsx:189,196,197` (accept list, extension list, "up to 1 MB"); `src/features/upload/precheck.ts:93` (`MAX_TRANSCRIPT_BYTES`); `src/features/rating/miti-items.ts:17` (`LIMITS` 1000/3000 = API values). API says real audio max is per STT provider (`onolys/api/src/onolys_api/constants.py:122`), so "20 minutes" can be wrong | Build every limit message from `GET /upload-limits` (extend it with transcript bytes/min words/text caps); drop the literals | Rules |
| A3-07 | S3 | high | D1 | web | coding 11, 18 | MITI item labels/groups written 6 times: `src/features/report/codeMeta.ts:9`, `src/features/report/reportText.ts:5` (GLOBAL_LABEL) and `:45` (GROUPS, same group names as codeMeta:3-6), `src/features/rating/miti-items.ts:19,66`, `src/features/report/sample.ts:141` (jscpd clone of miti-items 66-77); `codeMeta.ts:1` says "The report carries ids only" but `ReportSections.tsx:76` already prefers the report's `scorecard[].label` | One web module for MITI item ids/labels/groups (ideally generated from `protocols/miti-4.2.1` or taken from the report); sample and rating import it; fix the misleading comment | Duplicates |
| A3-08 | S3 | high | D1 | web | design 1 ("No horizontal scroll ... Don't let a table overflow sideways") | `src/design-system/ui/table.tsx:8` (default wrapper `overflow-x-auto`), `:62`, `:75` (`whitespace-nowrap` on every head/cell). Used by both apps | Make the DS Table wrap by default (no `overflow-x-auto`, `whitespace-normal`, stacked layout under a breakpoint) | Rules |
| A3-09 | S3 | high | D7 | web | coding 15, 18; design 1 | Three table systems: DS `Table` (scrolls, A3-08); eval-only DataTable/Disclosure/ToggleChip CSS living in the DS (`src/design-system/styles/base.css:43-86`, comment :50) while the components are `eval/web/src/ui/DataTable.tsx`, `Disclosure.tsx`; a third hand-rolled stacked table in `src/features/report/CodedTranscriptDialog.tsx:32` | Move DataTable + Disclosure into `src/design-system` (with their CSS) and use one table component in both apps; delete the duplicate stacking classes | Duplicates |
| A3-10 | S3 | high | D2 | web | mission Non-goals ("The not-official notice and the manual citation are carried by the landing page and terms") | `src/features/legal/Terms.tsx:11` has the not-official line but no MITI manual citation anywhere in Terms (grep "Moyers"/"manual" in `src/features/legal/` = 0 hits) | Add the MITI 4.2.1 manual citation to Terms | Mission |
| A3-11 | S3 | medium | D2 | web | mission "What it does" (coded_span; "longer portions require a narrower coded_span") | No UI to set `coded_span` anywhere (`src/features/rating/SetupFields.tsx:4` "The coded span is never sent"); `session_too_long` copy (`src/api/errors.ts:15`) only says upload something shorter | Owner decision D-2. Default: add an optional coded-span field (start/end mm:ss) on New session, sent as `coded_span` ms | Mission |
| A3-12 | S3 | medium | D6 | web | mission Principle 1 ("Every code ... points to transcript lines") | `src/features/report/codedRows.ts:47` silently drops any instance whose turn is missing or whose span is invalid; counts table (`ReportSections.tsx` Counts) still shows the engine count, so count and visible coded lines can disagree with no notice | Count dropped instances and show a Notes line ("k coded lines could not be placed"), or fail loudly in dev | Rules |
| A3-13 | S3 | medium | D6 | web | judgement (errors turned into generic result) | `src/features/upload/uploader.ts:127` `catch {}` discards the error of `requestTarget()`/PUT, retries even non-retryable 4xx ApiErrors, then sets `phase: "failed"` with no error (`:131`); UI falls back to "The upload didn't finish." (`UploadSlot.tsx:125`) | Keep the last error (`describeError`), stop retrying on 4xx ApiError, show its message | Rules |
| A3-14 | S4 | high | D1 | web | coding 10 (limits/constants in one `constants.ts`) | `src/design-system/auth/errors.ts:3` (MIN_PASSWORD_LENGTH), `src/design-system/auth/pages/VerifyEmail.tsx:11` (RESEND_COOLDOWN_SECONDS), `src/features/report/CodedTranscriptDialog.tsx:33` (HIGHLIGHT_MS, duplicated as `5s` in `src/styles/index.css:10`), `src/features/report/ReportPage.tsx:20` (SUPPORTED_MAJOR), `src/features/upload/NewSessionPage.tsx` title `maxLength={200}`, `src/features/session/SessionPage.tsx` goal truncation `20` | Move to `src/constants.ts` / `src/design-system/constants.ts`; drive the CSS duration from one value | Rules |
| A3-15 | S4 | high | D7 | web | coding 15 ("generic helpers (`format`) live in design-system"), 18 | Four m:ss formatters: `src/design-system/lib/format.ts:2` (formatElapsed), `src/features/interview/capText.ts:11` (clock), `src/features/rating/card.ts:34` (formatClock), `src/features/report/reportText.ts` `mmss` | Keep one in `design-system/lib/format.ts`, delete the rest | Duplicates |
| A3-16 | S4 | high | D7 | web | coding 15, 18 | `src/app/placeholders.tsx:6,8` re-declares `LINK` and a `Page` (DS has both); `src/features/report/ReportSections.tsx:29` own `Section` (DS exports `Section`); `src/features/report/CodedTranscriptDialog.tsx:28-29` re-declare `TH`/`CELL` from `reportText.ts:25,27`; jscpd clone `src/design-system/auth/pages/Login.tsx:44-66` vs `Signup.tsx:34-56` | Import the DS/`reportText` versions; extract the shared submit/error block of Login/Signup into `pages/parts.tsx` | Duplicates |
| A3-17 | S4 | medium | D7 | web | coding 18 (two near-identical components) | Three usage views over the same data: `src/features/usage/UsageBar.tsx`, `UsageCount.tsx`, `UsageLeft.tsx` | Keep one component with a `variant` prop | Duplicates |
| A3-18 | S4 | high | D7 | web | judgement (misleading names) | "Rating" used for the MITI coding run, colliding with the clinician rating card: `src/features/dashboard/chips.ts:19` ("Rating"), `src/api/errors.ts:30,63`, `src/features/settings/Settings.tsx:28` ("Ratings:"), `src/features/dashboard/NewSessionChooser.tsx:60` ("Rate a recording"); type names shadow DS names: `dashboard/chips.ts:6` `StatusChip` interface, `report/chips.ts:3` `ChipTone`; `interview/capText.ts:11,17` file named for cap text holds `clock` and `recordingFile` (coding 2) | Use "coding"/"run" wording; rename the types; move `clock`/`recordingFile` to the files that own them | Rules |
| A3-19 | S4 | medium | D7 | web | coding 1 (feature, not layer), README dependency rule | `src/features/session/ErrorCard.tsx:6` is a generic error card imported by dashboard, report, settings, speakers, upload, interview; `rating/SetupFields` imported by upload and interview; `report/codepoints` imported by session | Move ErrorCard to an app-level shared spot (or DS with a message prop); move `saveGoal` and code-point helpers to a shared module | Rules |
| A3-20 | S4 | medium | D6 | web | judgement (silent defaults) | `src/api/statusListener.ts:54` (`progress` -> 0), `:60` (`updated_at` -> epoch 0) on malformed docs; `src/features/interview/live/controller.ts:140` malformed relay JSON ignored; `src/features/rating/SetupFallback.tsx:30` any GET error (5xx too) treated as "no draft"; `src/features/report/ReportIdDetails.tsx:8` clipboard rejection unhandled; `src/design-system/auth/pages/Login.tsx:26-30` `consumeRedirectError()` promise has no catch (also the eslint warning); `src/features/report/codedDialogContext.ts:9` default `open` is a silent no-op | Log/surface these; add `.catch` with a user note; make the context default throw in dev | Rules |
| A3-21 | S4 | medium | D4 | web | coding 16 (version branches / compat) | `src/features/report/ReportPage.tsx:20,101,108` "made by a newer version" schema-major check; `src/features/upload/uploader.ts:236` `e.returnValue = ""` "legacy browsers" shim (also `InterviewPage.tsx:133`); `src/features/report/ReportSections.tsx:162,167` re-test `tips.length > 0` after the early return | Owner decision D-4 for the version check (default delete); drop the shim if target browsers allow; delete the dead ternaries | Dead |
| A3-22 | S4 | medium | D7 | web | coding 16 ("delete ... guard tests"); judgement (tests on source text) | Legacy-copy guards: `tests/features/report/ReportView.test.tsx:33` ("none of the old parts"), `tests/features/session/timeline.test.ts:247`; source-text scans: `tests/features/usage/singleConsumer.test.ts`, `tests/features/upload/precheck.test.ts:19`, `tests/features/session/SessionPage.test.tsx:1081` | Delete the old-copy guards; replace source scans with behaviour tests or an eslint rule | Dead |
| A3-23 | S4 | high | D1 | web | coding 12 (no planning ids), 14 (tests mirror source) | Planning ids in test names: `tests/features/session/SessionPage.test.tsx:304,312` (E21), `tests/design-system/auth/pages/AuthAction.flows.test.tsx:121` (LM-12), `tests/features/upload/uploader.test.ts:190` (LM-14), `tests/features/speakers/SpeakerGate.test.tsx:107` (LM-16), `tests/design-system/lib/format.test.ts:5` (E23); mirror breaks: `tests/app/legal.test.tsx` (source `src/features/legal`); test helper in shipped tree `src/design-system/auth/testing.ts` (rule 14 "shared helpers in tests/helpers") | Strip ids; move legal test to `tests/features/legal/`; owner decision whether `auth/testing.ts` moves out of `src` (eval imports it) | Rules |
| A3-24 | S4 | high | D7 | web | judgement (stale docs); docs 1 spirit (one docs tree) | `onolys/web/README.md` and `onolys/web/tests/e2e/README.md:10,12,22-26,35,40` use pre-merge paths `npm --prefix web ...`, `cd web`, `bash api/scripts/dev.sh` (real paths are `onolys/web`, `onolys/api/scripts/dev.sh`); content overlaps `docs/testing/local-setup.md`; `src/design-system/constants.ts:3` cites non-existent `scripts/theme-init.template.js` | Fix paths or replace the READMEs with a link to `docs/testing/`; fix the comment to point at `src/design-system/theme-init.js` | Rules |
| A3-25 | S4 | medium | D4 | web | coding 19, 16 | Deploy sets web env vars the app never reads: `VITE_FIREBASE_STORAGE_BUCKET`, `VITE_FIREBASE_MESSAGING_SENDER_ID` (`.github/workflows/prod-deploy-prod.yml:305-306`, `prod-deploy-staging.yml`); `DEFAULT_APP_HOSTS` (`src/constants.ts:13`) restates hosts also in workflow `VITE_APP_HOSTS` and `.firebaserc`; `onolys/web/firebase.json` repeats the full CSP/header block for `app` and `app-staging` | Drop the unused vars; keep hosts in one place; generate both hosting blocks from one template (or one target with per-project rewrite) | Dead |
| A3-26 | S4 | medium | D1 | web | design 6 ("Buttons show actions, not data") | `src/features/usage/UsageCount.tsx:21-23` a `<button>` whose label is data (`left/cap`) | Render as text with a tooltip on a non-button element, or label the button with a verb | Rules |
| A3-27 | S4 | low | D2 | web | mission "The report" ("Notes carry method and limits only") | `src/features/report/ReportSections.tsx:314` adds a "Coded span" line to Notes; `src/features/report/ReportView.tsx:79-80` shows Protocol/Coded span/Date header only for the sample (no `reportId`), so real reports carry span only in Notes | Show the meta line on real reports too and drop the Notes duplicate. Confirm with owner that warnings count as "limits" | Mission |
| A3-28 | Info | high | D5 | web | (security auditor) | `src/constants.ts:10` personal Gmail address is the shipped fallback for `CONTACT_EMAIL` (`src/config.ts:7`); prod sets it only if optional var `PROD_VITE_CONTACT_EMAIL` exists | Owner decision D-5 | Security |
| A3-29 | Info | medium | D2 | web | mission scope | Terms/Privacy mention user API keys (`src/features/legal/Terms.tsx:19`, `PrivacyPolicy.tsx:30`) but the web has no API-key UI (API has `auth/routes`); change goal is stored via the rating-card endpoint (`rating/SetupFields.tsx` `saveGoal`), so goal handling depends on rating-card code | Cross-check with API auditor; consider a dedicated goal field/endpoint once A3-05 is decided | Mission |
| A3-30 | Info | medium | D2 | web | mission Non-goals | App footer shows "Not official MITI coding" on every page including reports (`src/app/Footer.tsx:6`); mission says that line lives on landing + terms, not the report | Owner decision D-3 | Mission |

Counts: S1 0, S2 0, S3 13, S4 14, Info 3.

## Owner decision candidates

| id | decision | default | consequence of default |
|---|---|---|---|
| D-1 (A3-05) | Keep the clinician rating-card UI behind `VITE_RATING_ENABLED` (never set in prod)? | Delete flag + rating-card UI; keep the change-goal field | ~700 lines of src and their tests/e2e project go; no way to enter own MITI ratings in the web; API rating endpoint still stores the goal |
| D-2 (A3-11) | Expose `coded_span` in the UI? | Add optional start/end field on New session | Long transcripts (>6,000 words) become codable instead of dead-ending on `session_too_long` |
| D-3 (A3-30) | Keep "Not official MITI coding" in the global footer on report pages? | Keep (footer is site chrome, not report content) | None; if owner reads mission strictly, hide footer notices on report routes |
| D-4 (A3-21) | Keep the report-schema "newer version" notice? | Delete (no users, web and engine ship together) | A stale tab opening a newer report renders without the hint |
| D-5 (A3-28) | Personal Gmail as fallback contact in the bundle? | Make `VITE_CONTACT_EMAIL` required in deploys, remove the default | Build fails if the var is missing; no personal address in shipped JS |
| D-6 (A3-09) | Where do DataTable/Disclosure live? | Move components into `src/design-system`, used by both apps | Eval imports change; onolys report tables get the no-scroll table |
| D-7 (A3-23) | `src/design-system/auth/testing.ts` (test helper, imported by eval `src/testAuth.ts`) | Keep in DS but exclude from app builds (it is tree-shaken today) | None; alternative is moving it to a shared tests path both apps import |

## Owner checks (live-only)

- Does the landing page (outside this repo) link to `/sample-report`? If yes, update it before deleting the alias (A3-04).
- Is `PROD_VITE_CONTACT_EMAIL` / `STAGING_VITE_CONTACT_EMAIL` set in GitHub vars? (A3-28)
- Does the landing page carry the MITI manual citation and not-official line? (A3-10, A3-30)
- Does any live `session_status` doc still lack `role` on transcript turns (the `t.role == null` fallback at `src/features/report/codedRows.ts:59`)? If never, that fallback is dead too.

## Rule tick-list

- coding-rules rule 1: checked, 1 finding (A3-19)
- coding-rules rule 2: checked, 1 finding (A3-18, capText.ts)
- coding-rules rule 3: n/a to area (engine YAML pipelines)
- coding-rules rule 4: n/a to area
- coding-rules rule 5: checked, 0 findings (web imports only generated public schemas)
- coding-rules rule 6: checked, 0 findings (no dev tools in web src; test helper covered under rule 14)
- coding-rules rule 7: checked, 0 findings
- coding-rules rule 8: checked, 0 findings (`DeleteDialog`, `useUsage` wrappers are thin)
- coding-rules rule 9: checked, 0 findings (tests use MSW + Auth emulator; no parallel fakes in src)
- coding-rules rule 10: checked, 1 finding (A3-14)
- coding-rules rule 11: checked, 2 findings (A3-06, A3-07)
- coding-rules rule 12: checked, 1 finding (A3-23; src docstrings clean)
- coding-rules rule 13: n/a (Defer)
- coding-rules rule 14: checked, 1 finding (A3-23)
- coding-rules rule 15: checked, 3 findings (A3-09, A3-15, A3-16)
- coding-rules rule 16: checked, 6 findings (A3-01, A3-02, A3-03, A3-04, A3-21, A3-22)
- coding-rules rule 17: checked, 1 finding (A3-05)
- coding-rules rule 18: checked, 4 findings (A3-07, A3-15, A3-16, A3-17)
- coding-rules rule 19: checked, 2 findings (A3-06, A3-25)
- core-rules rule 1: n/a to area (no engine/protocol code in web)
- core-rules rule 2: n/a to area (no dataset items)
- infra-rules rule 1: n/a to area (CI job timing)
- infra-rules rule 2: checked, 0 findings (only tsc/eslint/jscpd/audit run locally)
- design-rules rule 1: checked, 2 findings (A3-08, A3-09)
- design-rules rule 2: checked, 0 findings (no config surfaces in onolys/web; theme toggle is a single control)
- design-rules rule 3: checked, 0 findings
- design-rules rule 4: checked, 0 findings (no sortable headers in onolys/web; DS `TableHead` is a plain cell)
- design-rules rule 5: checked, 0 findings (report Notes and footnotes use muted small text)
- design-rules rule 6: checked, 1 finding (A3-26)
- docs-rules rule 1: checked, 1 finding (A3-24, READMEs outside `docs/` duplicating it)
- docs-rules rule 2: n/a to area (no `docs/` pages owned)
- docs-rules rule 3: n/a to area
- docs-rules rule 4: n/a to area
- docs-rules rule 5: n/a to area
- docs-rules rule 6: n/a to area
- docs-rules rule 7: n/a to area
- docs-rules rule 8: n/a to area
- docs-rules rule 9: checked, 0 findings now (note in A3-04: alias removal must update `docs/reference/staging-e2e.md`)

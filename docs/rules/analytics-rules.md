# Analytics rules

**Audience:** contributors and coding agents.

Apply to the product web app, `onolys/web/`. The eval site (`eval/web/`) has no analytics; do not add any. Read before adding or changing a product feature. Numbers are stable; PRDs and reviews cite "rule N". How the tracker works is in [Web analytics](../onolys/implementation/web-analytics.md).

Enforcement: the reviewer reads these rules against the diff. **Block** = a feature diff without it is incomplete and must be fixed; **Flag** = convention, raise it. Task specs say "follow `docs/rules/analytics-rules.md`".

Example: a PR adds a "Duplicate session" button. It needs a `session_duplicate` event with `track(...)` on success and error (rule 1), and a `CLICK_TARGETS` entry plus `data-track` on the button if it starts a flow from a link or button that matters (rule 2).

## What to add, and when

1. **Track each user-initiated action that has an outcome.** (Block)
   - When: the user starts an action that ends in success or failure on the server or in the browser: create, submit, delete, cancel, retry, start, finish, confirm.
   - Do: add a snake_case event to `EVENTS` in [`events.ts`](../../onolys/web/src/app/analytics/events.ts), with `outcome: OUTCOMES` (and `reason: REASONS` if it can fail). Call `track(name, { outcome: "success" })` where the action succeeds and `track(name, { outcome: "error", reason: reasonForError(err) })` where it fails. Import both from `app/analytics`.
   - Don't: call `track` before the outcome is known, or track only the success path.

2. **Mark each primary entry point.** (Block)
   - When: a new button or link starts a flow or navigates into a feature (such as "New session" or "Start AI Interview").
   - Do: add a fixed name to `CLICK_TARGETS` in [`events.ts`](../../onolys/web/src/app/analytics/events.ts) and set `data-track="<name>"` on the interactive element. The delegated listener in `track.ts` sends `ui_click`.
   - Don't: add a `track("ui_click", ...)` call or an `onClick` just for analytics. Don't annotate every button; only entry points and footer or navigation links that matter.

3. **Register every new route.** (Block)
   - When: a new page.
   - Do: add its path to `ROUTES` in [`constants.ts`](../../onolys/web/src/constants.ts). `routeTemplate.ts` builds its templates from `ROUTES`, so a path missing there reports as `/not-found`. Also add a `[ROUTES.<name>, "<Title>"]` row to `PAGES` in [`routeTitle.tsx`](../../onolys/web/src/app/routeTitle.tsx); without one the title reads "Page not found · Onolys". Titles are fixed text, never an ID or user data. Page views then send themselves.
   - Don't: call `track("page_view", ...)` or `trackPageView` from a feature. Don't write a path string outside `ROUTES`.

4. **Track a distinct view when its usage matters.** (Block)
   - When: a section, tab or panel inside a page whose use you need to know, such as the report sections.
   - Do: add a view event with the section names as literal values, as `report_section_view` does (`section: [...]`), and call `track` when the section is shown.
   - Don't: track a view for every collapsible or purely visual change.

5. **Map every new `AuthService` method in `withAnalytics.ts`.** (Block)
   - Do: in [`withAnalytics.ts`](../../onolys/web/src/app/analytics/withAnalytics.ts), wrap a user-initiated method with `observe(service.<method>, "<step>", onSuccess)`, adding the step to `auth_error.step` in `EVENTS` when it is new. Pass a silent or background method (token reads, state listeners, code checks) through with `service.<method>.bind(service)`. `AuthService` and the returned object must stay in step.
   - Don't: track auth from components. Auth instrumentation lives only in this decorator.

6. **Map every user-visible error code to a reason.** (Block)
   - When: a new error code can reach the user (API error, auth error, upload error).
   - Do: add the code to `reasonsByCode` in [`reasonForError.ts`](../../onolys/web/src/app/analytics/reasonForError.ts) under an existing `REASONS` bucket. Add a bucket to `REASONS` only when no existing one fits.
   - Don't: leave a known code to fall into `other`, and never pass the raw code or message on.

## Not tracked

7. **Skip what is not product use; silent calls never emit errors.** (Block)
   - Do not add events for: refactors, styling, copy changes, background polling, silent refreshes and probes, internal or admin tools, and the eval site.
   - Do: for a silent or background call, track nothing. If it shares code with a user action, track at the user action, not in the shared function.
   - Don't: let a silent or background call emit a `*_error` event.

## Privacy

8. **Event parameters are catalogue literals only.** (Block)
   - Do: pass only values listed in `EVENTS`, `CLICK_TARGETS` and `REASONS`. Map errors through `reasonForError()`.
   - Don't: send user text, emails, names, session, account or interview IDs, file names, raw error codes or messages, or URLs. The tracker drops values outside the catalogue, but the call site must not try.

9. **Identity and campaign data stay narrow.** (Block)
   - Do: identify users only through `identifyAnalyticsUser`, which sends the hashed account ID. Keep `utm_*` and `ref` for campaign and referral data.
   - Don't: send the raw account ID, put user data in `utm_*` or `ref`, or widen the query allowlist in `routeTemplate.ts` without a privacy-policy update (rule 12).

10. **One path to Google Analytics, behind consent.** (Block)
    - Do: send every event through `track` from `app/analytics`. Only [`gtag.ts`](../../onolys/web/src/app/analytics/gtag.ts) touches `gtag` or `window.dataLayer`.
    - Don't: call `gtag` or `window.dataLayer` from a feature, or add tracking that runs before or around the consent logic in `consent.ts`.

## Collateral changes

11. **A new third-party host updates the CSP and its tests.** (Block)
    - When: analytics or any new feature loads scripts, images or connections from a new host.
    - Do: update the Content-Security-Policy in [`firebase.json`](../../onolys/web/firebase.json), and the expected strings in [`hosting.test.ts`](../../onolys/web/tests/hosting.test.ts) and [`test_hosting_release.py`](../../scripts/ci/tests/test_hosting_release.py).

12. **New data collected, a cookie or a storage key updates the privacy policy.** (Block)
    - Do: update [`PrivacyPolicy.tsx`](../../onolys/web/src/features/legal/PrivacyPolicy.tsx) and [`legal.test.tsx`](../../onolys/web/tests/features/legal/legal.test.tsx) in the same PR.

## Tests and docs

13. **Test the exact payload at the call site.** (Flag)
    - Do: assert the event name and exact parameters, as in [`eventTracking.test.ts`](../../onolys/web/tests/app/analytics/eventTracking.test.ts). For auth, extend [`withAnalytics.test.ts`](../../onolys/web/tests/app/analytics/withAnalytics.test.ts). For a new error code, extend [`reasonForError.test.ts`](../../onolys/web/tests/app/analytics/reasonForError.test.ts).

14. **Keep the event table current.** (Flag)
    - Do: update the event catalogue table in [Web analytics](../onolys/implementation/web-analytics.md) in the same PR, per [docs rule 9](docs-rules.md).

## Checklist for a new feature

Before you finish a feature diff, answer each line. A "yes" with nothing added means the diff is incomplete.

- [ ] Does the user start an action with an outcome? Add the event and `track` success and error (rule 1).
- [ ] Is there a new entry button or link? Add a `CLICK_TARGETS` entry and `data-track` (rule 2).
- [ ] Is there a new route? Add `ROUTES` and `PAGES` entries (rule 3).
- [ ] Is there a new section or tab worth measuring? Add a view event (rule 4).
- [ ] New `AuthService` method? Map it in `withAnalytics.ts` (rule 5).
- [ ] New error code shown to users? Map it in `reasonsByCode` (rule 6).
- [ ] Are all parameters catalogue literals, with no user data (rules 8 and 9)?
- [ ] New host, cookie, storage key or collected data? Update the CSP or privacy policy and their tests (rules 11 and 12).
- [ ] Payload test and event table updated (rules 13 and 14)?

Step by step for the code: [Add an event](../onolys/implementation/web-analytics.md#add-an-event).

# Web analytics

**Audience:** maintainers and coding agents.

The product web app uses Google Analytics 4 for page views, feature outcomes and selected clicks. With a valid measurement ID, the app loads `gtag.js` when collection is allowed and the router has supplied safe page metadata. Without an ID, the app shows no consent controls and sends no analytics. [Web configuration](../reference/configuration.md#web-analytics) · [Google tag loader](../../../onolys/web/src/app/analytics/gtag.ts)

## Consent and identity

Collection is on while the bottom-of-page banner is unanswered. **Accept** keeps collection on. **Decline** stops sends, clears the analytics user ID and expires `_ga*` cookies. A saved decline also prevents the tag from loading on the next visit. Users can change their choice with the **Google Analytics** switch under **Settings → Privacy**. Turning collection back on records a view of the current page. The app records `consent_accept` for acceptance in the banner or Settings. [Consent banner](../../../onolys/web/src/app/analytics/ConsentBanner.tsx) · [Settings](../../../onolys/web/src/features/settings/Settings.tsx) · [Page tracking](../../../onolys/web/src/app/analytics/AnalyticsEffects.tsx)

The app saves `accepted` or `declined` under `onolys-analytics-consent` in local storage and syncs changes across tabs. If storage is unavailable, the active tab keeps the choice in memory. Ad storage, ad user data, ad personalization and Google signals are disabled in the tag configuration. [Consent store](../../../onolys/web/src/app/analytics/consent.ts) · [Google tag loader](../../../onolys/web/src/app/analytics/gtag.ts)

For signed-in users, the only account identifier sent is a SHA-256 hash of the account ID with a fixed prefix, computed using the browser's Web Crypto API. Sign-out clears the identifier. When hashing is unavailable, events omit the identifier. [Account hashing](../../../onolys/web/src/app/analytics/userId.ts) · [Tracking pipeline](../../../onolys/web/src/app/analytics/track.ts)

## Page data

For `/sessions/abc123/reports/2?utm_source=newsletter&next=abc123`, the page path is `/sessions/:id/reports/:version`. The page location combines the site origin, that template and `?utm_source=newsletter`. Titles come from fixed route labels. Unmatched paths become `/not-found`. [Route templates](../../../onolys/web/src/app/analytics/routeTemplate.ts) · [Route titles](../../../onolys/web/src/app/routeTitle.tsx)

The query allowlist is `utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content`, `utm_id` and `ref`. Values for those keys are carried through, so use them only for campaign and referral data. The app drops every other key, including `next`, `from` and `oobCode`, and excludes URL fragments. The first counted page view keeps allowlisted values dropped by the home redirect and sends only the origin of the referrer. Later views use an empty referrer. [Route templates](../../../onolys/web/src/app/analytics/routeTemplate.ts) · [Tracking pipeline](../../../onolys/web/src/app/analytics/track.ts) · [Page tracking](../../../onolys/web/src/app/analytics/AnalyticsEffects.tsx)

The router emits one page view per settled pathname change after auth loads. It skips views for `/` and `/auth/action`. Search and hash changes alone do not send a page view. The app disables automatic page views in the tag configuration and attaches the cleaned page location and title to every application event. App error events omit query parameters. [Page tracking](../../../onolys/web/src/app/analytics/AnalyticsEffects.tsx) · [Google tag loader](../../../onolys/web/src/app/analytics/gtag.ts) · [Tracking pipeline](../../../onolys/web/src/app/analytics/track.ts)

## Event catalogue

The catalogue defines the allowed names and parameter values. It includes these events and fields in addition to the page context supplied by the tracker. [Event catalogue](../../../onolys/web/src/app/analytics/events.ts)

| Events | Parameters |
| --- | --- |
| `page_view` | `page_location`, `page_path`, `page_title`, `page_referrer` from the router |
| `sign_up`, `login` | `method` (`email`, or `google` for login) |
| `auth_error` | `step` (`sign_up`, `login`, `google`, `password_reset`, `verification_email`, `email_change`) and `reason` |
| `password_reset_requested`, `password_reset_completed`, `verification_email_sent`, `email_verified`, `email_change_applied`, `logout` | No event-specific parameters |
| `ui_click` | `target` from `CLICK_TARGETS`, covering the new-session and interview actions, upload replacement, coded transcript, footer links and theme toggle |
| `session_create` | `outcome` and `reason` on error |
| `upload_transfer`, `upload_complete` | `outcome` and `reason` on error |
| `session_cancel`, `session_delete`, `upload_retry`, `goal_save`, `interview_create` | `outcome` and `reason` on error |
| `upload_cancel` | `outcome` |
| `report_section_view` | `section` (`glance`, `feedback`, `counts`, `transcript`) |
| `interview_finish` | `action` (`evaluate`, `discard`), `outcome`, and `reason` on error |
| `consent_accept` | `source` (`banner`, `settings`) |
| `app_error` | `kind` (`render`, `route`) |

`outcome` is `success` or `error`. `reasonForError()` maps known error codes to the fixed categories in `REASONS` and uses `other` for unknown errors. The tracker ignores unknown events and drops fields or values outside the catalogue. [Error categories](../../../onolys/web/src/app/analytics/reasonForError.ts) · [Tracking pipeline](../../../onolys/web/src/app/analytics/track.ts)

A new file session records `session_create` when the create request returns and `goal_save` when the change goal save settles. `upload_transfer` covers the signed upload through its final transfer result, including automatic retries. `upload_complete` reports whether the confirmation request queues validation. It reports `cap_reached` when another run uses the last unit before confirmation. A missing final change goal at completion reports `invalid_input`. Manual retries on the session page report `upload_retry`. An interview with a missing or invalid change goal reports `interview_finish` with `action: evaluate`, `outcome: error` and `reason: invalid_input` before requesting the recording upload. [New session](../../../onolys/web/src/features/upload/NewSessionPage.tsx) · [Uploader](../../../onolys/web/src/features/upload/uploader.ts)

## Add an event

1. Add a snake_case name to `EVENTS` and list the allowed literal values for each field. Use `{}` for an event with no additional fields. [Event catalogue](../../../onolys/web/src/app/analytics/events.ts)
2. Import `track` from `app/analytics` and call it where the outcome is known. For example, `track("session_create", { outcome: "success" })`. Use `reasonForError()` where the event includes a failure reason. Keep user-entered text, session and account IDs, file names and raw error messages out of event parameters. Put auth instrumentation in the product auth decorator. [Analytics entry point](../../../onolys/web/src/app/analytics/index.ts) · [Upload example](../../../onolys/web/src/features/upload/NewSessionPage.tsx) · [Auth decorator](../../../onolys/web/src/app/analytics/withAnalytics.ts)
3. For a click, add a fixed target to `CLICK_TARGETS` and set `data-track` on the interactive element. The delegated listener emits `ui_click` for the nearest annotated element. [Event catalogue](../../../onolys/web/src/app/analytics/events.ts) · [Click examples](../../../onolys/web/src/app/Footer.tsx)
4. Cover the event at its call site and verify that the payload contains only the approved values. [Event tracking tests](../../../onolys/web/tests/app/analytics/eventTracking.test.ts) · [Browser coverage](../../../onolys/web/tests/e2e/README.md#projects-and-evidence)

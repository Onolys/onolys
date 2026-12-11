# Eval web

The allowlisted MITI 4.2.1 evaluation app. This independent Vite + React + TypeScript app uses the product design system’s sign-in code through `@ds/auth`. React and Firebase resolve to one copy. Every route, including Compare deep links, requires sign-in and a successful backend access check before it loads evaluation data. There is no auth bypass.

Set these public build settings in `.env.local` in this directory or export them in the shell. Run `npm ci`, then `npm run dev`. The dev server and build validate the settings before starting.

| Setting | Value |
| --- | --- |
| `VITE_EVAL_API_URL` | Eval backend origin. Use HTTPS, an HTTP loopback origin, or `/` for same-origin API routing through a development proxy or a Hosting preview. |
| `VITE_FIREBASE_API_KEY` | Eval Firebase web app API key |
| `VITE_FIREBASE_AUTH_DOMAIN` | Eval Firebase web app auth hostname |
| `VITE_FIREBASE_PROJECT_ID` | Eval Firebase project ID |
| `VITE_FIREBASE_APP_ID` | Eval Firebase web app ID |
| `VITE_EVAL_LOG_PROJECT` | Google Cloud project ID for the worker's logs |
| `VITE_EVAL_WORKER_SERVICE` | Cloud Run worker service name for the log links |

Sign-up, email verification and password reset happen in the prod app (https://app.onolys.com). Accounts need a verified email and a spot on the eval access list; a 403 shows “No access” with sign out.

New run creates one saved run for each evaluation and model combination. History and run detail
poll active runs. Cancel requires confirmation and keeps completed results while in-flight cells
finish. Partial badges show saved scheduler progress.

History compares up to four finished runs with any saved results and the same session set. Compare
uses `?view=compare&runs=<id>,<id>&tab=overview|deep-dive|more-analysis|lines`. Filters and
drill-down selections remain in the URL. The frontend renders reports and drill-downs from the
authenticated `/v1/compare/*` endpoints. Compare uses `header.progress` for the Partial badge and
shows the paired session count when some sessions lack results.

Charts use SVG/CSS without a chart dependency. Each has a “How to read” caption and a semantic table twin. Wide tables have labelled keyboard-focusable scroll regions, and heatmap row labels stay sticky. The leaderboard stacks below 760 px. Transcript text, rationale and evidence come from saved data; absent labels and withheld reasoning retain their explicit states.

Run the static checks from this directory.

```sh
npm run typecheck
npm run lint
```

The eval web CI job runs the tests with the Firebase Auth emulator and builds the app with synthetic settings. Tests use [synthetic response fixtures](tests/fixtures/README.md) and make no paid provider calls. Coverage includes cancellation and focus return, tab keyboard navigation, URL drill-downs, missing/partial/skipped states, popup text preservation, chart captions/table twins, and structural CSS/scroll checks for 320, 768 and 1,280 px. jsdom cannot verify layout, visual clipping or screen-reader output. The owner records the browser check at those widths after deployment and runs the first real eval. Agents do not deploy or run live evaluations.

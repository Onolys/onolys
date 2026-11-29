# 08 Tasks 9–10 and local default corrections

Branch `refactor/revamp`, existing worktree, start `6f7f8d47`. Native tools only. The parent authorized the two focused corrections after independent review identified the gaps. This batch groups the local setup, its browser proof and matching READMEs because they describe the same runnable flow.

## Local wiring and documentation

Read `.env.stack` directly. Its API and emulator endpoints use `127.0.0.1`, its Auth domain is loopback and its Firebase identifiers are public dummy values. Read `.env.example` directly. Both optional emulator fields are blank and the API base remains `/v1`. `dev:local` remains `vite --mode stack` and `dev:live` remains `vite --mode live`. No additional env guard or test was added.

The two web READMEs now give dependency prerequisites, repository-root commands, the two-terminal local flow, strict unit MSW helpers with real emulator Auth, native headed Playwright, all six required ports, exact suite projects, 104 full and 11 smoke cases, CSP and axe behavior and separate evidence locations. The docs remove stale browser preinstallation assumptions, nine-case smoke counts, obsolete action-code exclusions and unsupported axe waiver instructions. No frozen product document changed.

## Default CORS correction

An unmodified `dev.sh` with `CORS_ORIGINS` and `APP_BASE_URL` unset returned HTTP 400 to an OPTIONS request for `/v1/sessions` with origin `http://localhost:5173`. Its JSON error was `cors_rejected` and it sent no allow-origin header. The API default is an empty origin list, so the documented two-terminal app could not call it.

`dev.sh` now exports `CORS_ORIGINS="${CORS_ORIGINS-$APP_BASE_URL}"` after setting the app URL. This defaults to the local web origin and preserves an explicit origin list or explicit empty override.

With both variables unset, the same OPTIONS request now returns HTTP 200 and `access-control-allow-origin` equal to `http://localhost:5173`. A native Playwright browser then used the same running `bash api/scripts/dev.sh` and `npm --prefix web run dev:local -- --port 5173 --strictPort` pair to sign up, follow a real Auth-emulator OOB action, upload audio, confirm the clinician, display the report, assert the actual API session status `report_ready`, open `/sample` and open its transcript dialog. It passed in **23.426 seconds** with zero page errors. Screenshots and the result JSON remain under the manual evidence directory. No extra repository test was added.

## Stack voice CSP correction

The existing voice scenario now runs in the `csp` project and uses the existing `watchCsp` collector with a final zero-unexpected-violations assertion. It remains one case and retains the real 30-second billing threshold, authenticated native WebSocket, audio both ways, session link and usage assertions.

Before changing the policy, this scenario failed while expecting `Listening` after eight seconds and remained at `Connecting…`. The native trace console explicitly reported the `ws://127.0.0.1:8000/v1/voice/…` connection blocked by `connect-src`. The policy allowed HTTP on that port but omitted WebSocket. It never reached the 30-second phase.

Stack-mode preview now adds exactly `ws://127.0.0.1:8000` to `connect-src`. The production hosting file and the non-stack policy path are unchanged. The final full suite supplies the voice green proof without a duplicate long scenario or retries.

## Evidence and verification boundaries

Independent root `/tmp/onolys-web-final-7q_26jig/` preserves all prior ignored repository results. `focused/cors-red-{headers,body}.txt` records the original preflight failure. `focused/csp-red-{results.json,console.json,log,time}` and its native trace record the expected voice failure. `manual/` contains the default-stack commands, API/web logs, preflight green headers, browser result and report/sample screenshots. `before-corrections/` retains the first successful 891-case coverage and static lane. Final-tree acceptance logs and final browser evidence are recorded separately in the Task 11 artifact.

`bash -n api/scripts/dev.sh`, production hosting byte comparison and whitespace checks pass. No provider, cloud, deploy, push, PR, tag, dependency, generated contract or production UI edit occurred. Task 7 records local CI wiring complete with hosted execution pending. Task 11 retains hosted CI and the owner's visual screenshot glance as pending evidence.

Final-tree static checks after both corrections all passed. `WEB_TEST_COVERAGE=1 npm test` used the real Auth emulator and passed **891 cases in 60 files**. `npm run typecheck`, `npm run lint`, `npm run build` and `npm run check:api` exited 0. The Task 11 artifact records final timings and browser results. The subsequent final full run passed the existing voice case under built CSP in 34.1 seconds. [Final Task 11 evidence](code-2026-11-29-task11-final-local-acceptance.md) records the complete green result.

---
status: draft
summary: Index for the local dev + local eval design artifacts.
date: 2026-12-04
---

# feat/local-dev-eval design artifacts

| Sub-project | Scope | Status |
| --- | --- | --- |
| [01-local-dev](01-local-dev/PRD.md) | Launcher, API reload/real adapters, eval local run, `[local] ` run marker, skill, docs, tests | draft |

Brief and decision log: [brainstorm.md](brainstorm.md).

## Locked decisions

- Eval runs against real `onolys-eval` (Firebase, Firestore, datasets bucket); `ENV=local` gives in-process queue and local blobs.
- App keeps Auth/Firestore emulators, `ADAPTERS=real`, real STT via ADC, uvicorn `--reload`.
- Keys: repo-root `.env.local`, else Secret Manager `onolys-eval`; error if neither; never stub fallback.
- Ports: app API 8000, app web 5173, eval backend 8001, eval web 5174. Eval backend has no reload.
- Local runs marked by `[local] ` name prefix; `GIT_SHA` unset.
- Cut: eval emulators, local worker, infra changes.

## Cross-cutting risks and open questions

- Real STT needs a real `gs://` session bucket (see PRD [OPEN] 1); this is the one place the app writes to cloud.
- STT project/quota project on ADC ([OPEN] 2).
- Missing `ALLOWED_EMAILS` / `UID_HMAC_KEY` behaviour ([OPEN] 3).
- Local eval runs share the real eval Firestore.

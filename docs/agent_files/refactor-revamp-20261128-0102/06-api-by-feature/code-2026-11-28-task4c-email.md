# Code Run — 2026-11-28 — Task 4c email

Branch: `refactor/revamp` · Starting commit: `c66af9be` · Scope: Task 4 email / R10 only

## Completed

- Removed the email limiter, Firestore counter/store factory, app wiring, limiter-only tests, unused email counter collection constant, client-IP setting and validation, env example line, and entrypoint proxy flags. The pre-removal source grep found no other request-client or forwarded-IP consumer. `UID_HMAC_KEY` and uid hashing for logs remain.
- Kept verification authentication, account-owned recipients, already-verified responses and send-error 503 behavior. Repeated verification requests send independently.
- Kept reset's generic 202 for known, repeated, unknown, disabled and failed deliveries, durable enqueue before response, one worker retry and background fallback after an enqueue failure.
- Removed the second throttle implicit in reset task naming: every logical HTTP request now receives a fresh opaque UUID delivery key. The payload retains its existing fields and task-name format (`reset-{key}-{n}`); new payloads use `n=0`. The exact serialized payload and name survive retries and ambiguous enqueue fallback. Existing queued payloads keep their original names and provider idempotency keys. Neither recipient, address-derived key nor token enters new task names or logs.
- Consolidated existing link construction, Firebase link adapter, recording/Resend/unconfigured senders and reset worker into the existing `email/service.py` (293 lines), preserving existing vendor and preview behavior. Existing active email templates remain unchanged. Moved email tests to `api/tests/email/`, extracted their shared route fixture into `tests/helpers/email.py`, and moved only reset-email cases from the mixed durability test into `email/test_delivery.py`.
- Updated only the approved stale email/client-IP reference passages and regenerated the two auth-email descriptions. No TASKS changes.

## Test-first evidence

Before implementation:

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_t10_durability.py -k independent_reset -q
```

**1 failed, 18 deselected in 0.30s**: three independent reset requests produced one shared time-window task name (`1 == 3`).

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 \
uv run --no-sync --package onolys-api pytest api/tests/test_auth_email_routes.py \
  api/tests/test_t10_durability.py -k 'verify_repeated or two_resets_inside' -q --tb=short
```

**2 failed, 30 deselected in 2.02s**: second verification returned 429; two reset requests enqueued only one payload. The retained regression now also replays each independent reset payload through the real in-process queue and proves one send per logical request, checks old payload acceptance, stable retry keys, and ambiguous enqueue fallback keys.

## Validation

Local emulators:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

Final focused auth/email/worker and preview gate:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 \
uv run --no-sync --package onolys-api pytest api/tests/email api/tests/auth \
  api/tests/test_auth.py api/tests/test_auth_emulator.py api/tests/test_worker.py \
  api/tests/test_t10_durability.py api/tests/test_config.py api/tests/test_factory.py \
  api/tests/test_combined_integration.py api/tests/test_acceptance_flow.py -q --tb=short
```

**247 passed, 4 existing websocket deprecation warnings in 17.00s**. Log: `/tmp/task4c-targeted.log`.

Relevant isolated unit and generated-contract checks:

```bash
uv run --no-sync --package onolys-api pytest api/tests/email api/tests/test_config.py \
  api/tests/test_factory.py api/tests/test_adapters.py api/tests/test_openapi.py \
  api/tests/test_contracts_cli.py api/tests/test_public_contract.py \
  -m 'not firestore and not live and not flaky and not nightly' -q --tb=short
```

**165 passed, 49 deselected in 3.24s**. Log: `/tmp/task4c-unit.log`.

- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **1 kept, 0 broken** (352 files, 2073 dependencies).
- `git diff --check`: passed.
- No workflow changed, so actionlint was not needed.
- Both API generators ran: `uv run --no-sync --package onolys-api python -m onolys_api.openapi` and `... python -m onolys_api.contracts`. Web declarations regenerated only by `npm run gen:api --prefix web`.
- Exact byte allowlist against both starting HEAD and T0 `9267a759`: replacing only the two approved description fragments produces the generated OpenAPI bytes exactly; replacing only the corresponding two comment fragments produces `web/src/api/schema.d.ts` exactly. All **20** `docs/contracts/public/**` schema files remain byte equal. The generated `web/src/api/report.d.ts` is byte equal. No public model, schema data, operation, method or path changed.
- R10 source/docs/web grep is empty outside history; its only remaining infrastructure matches are the Terraform TTL resource and collection in `infra/modules/environment/main.tf`, owned by 09. Source/entrypoint grep for `request.client`, `.client.host`, `x-forwarded-for`, `proxy-headers` and `forwarded-allow-ips` is empty.

## Scope and follow-ups

No new restriction or replacement throttle. The UUID request key is the necessary removal of the pre-existing implicit ten-minute queue throttle. Updating the generated web description comments is the approved consequence of regeneration; no web implementation changed. 09 retains Terraform TTL cleanup, and 08 retains web remnants. No cloud, live email, push, PR or deploy operation ran. Full shipping gates and project-wide independent review remain the orchestrator's later stages.

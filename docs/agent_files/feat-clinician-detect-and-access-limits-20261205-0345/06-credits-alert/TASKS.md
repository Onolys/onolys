---
status: draft
summary: 3 tasks - engine credits detection (never retried), API/contract/web mapping with refund check, Terraform immediate alert policy and infra doc
date: 2026-12-05
---
# Tasks: Provider-credits alert (SP06)
Source of truth: 06-credits-alert/PRD.md. No dependencies; SP04 refunds the new code automatically and SP07 later appends one line to the alert list. CI already runs engine, API, web and `terraform fmt/validate/test` (prod-ci.yml), so no CI task. Each task test-first, one commit each.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Engine: detect credits exhausted, never retry | - | todo |
| 2 | API, contract, web: `provider_credits_exhausted` | 1 | todo |
| 3 | Terraform immediate alert policy + infra doc | 2 | todo |

## Task 1 — Engine detection, never retried
What it is / what it means: Credit errors from Anthropic or OpenAI get their own error class instead of a generic bug or a retried 429 (R1, R2, D1, D2).
What changes at a high level: Add `_is_credits_exhausted(exc)` in `map_provider_error` before the rate-limit branch (HTTP 402; OpenAI body `insufficient_quota`, reading `exc.response.json()` if litellm drops the body; Anthropic 400 whose message names the credit balance). New `LLMCreditsExhausted(LLMError)`, exported in `llm/__init__.py` and `public.py`; `is_transient` treats it as permanent; confirm `litellm_client.py` retry loop skips it. Fixtures under `engine/tests/implementation/llm/fixtures/` from SDK exception classes; the Anthropic body is a placeholder with a comment marking it TEMPORARY.
Done when: `test_errors.py`: Anthropic 400 credit body, OpenAI 429 `insufficient_quota`, HTTP 402 -> `LLMCreditsExhausted`, `is_transient` False; plain OpenAI `rate_limit_exceeded` stays `LLMRateLimited`; Anthropic non-credit 400 stays `LLMUnavailable`. Client test: raises after one call, no retry/backoff.

## Task 2 — API, contract, web mapping
What it is / what it means: The new error becomes a permanent public code with generic user copy, refunded by SP04 with no extra wiring (R3, R4, R5, D4).
What changes at a high level: `_classify_llm` maps `LLMCreditsExhausted` to `provider_credits_exhausted`; add to `KIND_BY_CODE` (`FAILURE_PERMANENT`), `PUBLIC_MESSAGES`, `ERROR_CODES`, contract schema enum; regenerate `openapi.json` and `schema.d.ts`. Web `MESSAGES[...] = GENERIC_MESSAGE`; `reasonForError` maps it with server-side codes.
Done when: `tests/tasks/test_errors.py`: `classify` -> `Failure("provider_credits_exhausted", permanent)`, also via `AllRunsFailed` cause; runner records `failed` with no retry; `kind_for_code` permanent. SP04 refund test also covers this code (stored kind asserted). Web `errors.test.ts` generic copy; `check:api` passes.

## Task 3 — Terraform immediate alert + docs
What it is / what it means: One prod log-match alert emails the owner at once on listed codes; SP07 adds a code with one line (R6, D3, D5).
What changes at a high level: In `infra/modules/environment/alerts.tf` add `locals { immediate_alert_codes = ["provider_credits_exhausted"] }` and one policy gated `alerts_enabled ? 1 : 0`, filter on cloud_run_revision services `onolys-api-${env}`/`onolys-worker-${env}`, `jsonPayload.status="failed"`, `jsonPayload.error_code` in the joined list; rate limit 300s, auto_close 1800s, owner channel, distinct title. Existing `failed` policy untouched (two emails accepted). Add third row to the alert table in `docs/onolys/reference/infra.md`.
Done when: `environment.tftest.hcl`: `alerts_enabled=true` has the policy with the code in its filter and owner channel; `false` (staging) has none; `terraform fmt -check` and `validate` pass.

Owner-only: none (no Manual steps; the real Anthropic credit-error body is DEFERRED until the owner reports it).

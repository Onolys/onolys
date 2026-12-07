---
status: approved
summary: Credit/billing errors from LLM providers get their own permanent code provider_credits_exhausted (never retried, refunded via SP04, generic user copy) and one prod alert policy with a one-line code list emails the owner at once
date: 2026-12-05
---
# PRD: Provider-credits alert (SP06)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (own small PR, Phase 1)
**Depends on:** none. SP04 refunds it automatically (below). SP06 owns the immediate-alert code list; SP07 adds `clinician_detection_failed` to it with one line (owner confirmed).
**Owns:**
- Engine: `engine/src/onolys_engine/implementation/llm/errors.py` (+ export in `llm/__init__.py`, `public.py`), tests in `engine/tests/implementation/llm/test_errors.py`
- API: `api/src/onolys_api/tasks/errors.py`, `utils/errors.py` (`ERROR_CODES`), `openapi.json`
- Contract/web: `docs/contracts/public/errors/public-error-response.schema.json`, `web/src/api/{errors.ts,schema.d.ts}`, `web/src/app/analytics/reasonForError.ts`
- Infra: `infra/modules/environment/alerts.tf`, `infra/tests/environment.tftest.hcl`, `docs/onolys/reference/infra.md`

## TL;DR
When Anthropic/OpenAI/Gemini say "no credits", today it is either a generic permanent `internal_error` (Anthropic 400) or, worse, a retried transient 429 (OpenAI `insufficient_quota`). Detect it in the engine mapper, give it code `provider_credits_exhausted`, and add one prod log-match alert whose filter lists immediate-alert codes.

## Problem
- OpenAI quota exhaustion arrives as HTTP 429, so `_is_rate_limit` -> `LLMRateLimited` -> `is_transient` True: retried until attempts run out `[verified: llm/errors.py _is_rate_limit; TRANSIENT_STATUSES has 429]`.
- Anthropic "credit balance is too low" is HTTP 400 -> `LLMUnavailable` with `http_status=400` -> permanent `internal_error`, indistinguishable from a bug `[verified: errors.py map_provider_error; tasks/errors.py _classify_llm]`.
- The only alert today is `jsonPayload.status="failed"` for every failure; the owner cannot tell "out of credits" from noise `[verified: alerts.tf "failed"]`.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| One new internal code, permanent, never retried | Balance polling or proactive low-credit warnings |
| Owner email on first occurrence in prod | New notification channel or app-side `alert` field (#20) |
| Adding a later code (SP07) = one line | User-visible "we are out of credits" copy (user sees generic text) |
| Refund with zero extra wiring | Speech-to-text / voice credit detection (see Scope) |

## Scope: providers actually used
| Provider | Used for | Credit failure shape | In scope |
|---|---|---|---|
| Anthropic | prod text routes `[verified: infra/prod/routes.yaml litellm_id anthropic/claude-sonnet-5-5]` | HTTP 400 `invalid_request_error`, message "Your credit balance is too low..." | Yes |
| OpenAI | in `models.yaml` `[verified: provider: openai]` | HTTP 429, body code `insufficient_quota` | Yes |
| Gemini (API key, `gemini/` via litellm) | base routes `[verified: routes-base.yaml]` | HTTP 429 `RESOURCE_EXHAUSTED` for both rate and prepay depletion | Not detected for now `[RESOLVED: default - not detected, stays transient]` |
| Google Cloud Speech (Chirp) | STT | Billed to the GCP project, no prepaid credits; billing lapse is `PermissionDenied`, not "credits" `[verified: google-cloud-speech, ADC]` | No `[DEFERRED]` |
| Gemini Live on Vertex | voice relay | Same: ADC/project billing, not a credit balance | No `[DEFERRED]` |
| "Jev" | none | Only an eval pipeline name (`tests/evaluations/miti_jev`), not a provider | n/a |

## Requirements
**R1 Detection (engine).** In `map_provider_error`, before the rate-limit branch, a single helper `_is_credits_exhausted(exc)` returns True for: HTTP 402; OpenAI body `error.code == "insufficient_quota"`; Anthropic 400 whose body error message names the credit balance. It raises new `LLMCreditsExhausted(LLMError)` (sanitized fields via `record_provider_error` as today).
**R2 Never retried.** `is_transient` treats `LLMCreditsExhausted` as permanent (join `LLMBadOutput, FixtureMiss`). The litellm client's retry/backoff loop must not retry it (check `litellm_client.py` retry branch on `LLMRateLimited`/transient only).
**R3 Public mapping (API).** `_classify_llm`: `LLMCreditsExhausted` -> `_failure("provider_credits_exhausted")`. Add to `KIND_BY_CODE` as `FAILURE_PERMANENT`, `PUBLIC_MESSAGES`, `ERROR_CODES`, contract schema enum, regenerated `openapi.json`/`schema.d.ts`. The `AllRunsFailed` wrapper path already reuses `_classify_llm` via `_llm_cause` `[verified]`.
**R4 User copy.** Web `MESSAGES["provider_credits_exhausted"] = GENERIC_MESSAGE`, same as `output_invalid`; `reasonForError` maps it with other server-side codes. Unknown codes already fall back to generic `[verified: errors.ts messageForCode !isKnown -> GENERIC_MESSAGE]`.
**R5 Refund.** None needed. SP04 R5 refunds every failure whose kind is not `user_file`; this is `FAILURE_PERMANENT` `[verified: 04 PRD R5 line 48; KIND_BY_CODE]`. Test asserts the stored kind.
**R6 Alert.** See Architecture.

## Architecture
```
litellm exc -> map_provider_error -> LLMCreditsExhausted
  -> classify -> PermanentError("provider_credits_exhausted") (retryable=False, 2xx to Cloud Tasks)
  -> runner._fail -> log.failed(...)  => jsonPayload.status="failed", jsonPayload.error_code=<code>
  -> alerts.tf policy (log match) -> owner_email channel
```
Log field: `error_code` is in `API_FIELDS` and written by `log.failed` on every failed step/run `[verified: utils/log.py:34,125; tasks/runner.py:403,411]`.

`alerts.tf` additions (one list, one policy):
```hcl
locals { immediate_alert_codes = ["provider_credits_exhausted"] }  # SP07 appends "clinician_detection_failed" (one line, owner confirmed)
# policy "immediate": count = var.alerts_enabled ? 1 : 0
# filter: resource.type="cloud_run_revision"
#   resource.labels.service_name=("onolys-api-${var.env}" OR "onolys-worker-${var.env}")
#   jsonPayload.status="failed"
#   jsonPayload.error_code=("${join("\" OR \"", local.immediate_alert_codes)}")
# alert_strategy: notification_rate_limit 300s, auto_close 1800s; notification_channels = var.notification_channel_ids
```
Prod only: gated by `alerts_enabled` (prod true, staging false) and the email channel exists only when `local.is_prod` `[verified: prod tfvars:57, staging tfvars:53, main.tf:56]`. The existing `failed` policy also matches these lines, so the owner gets two emails for the same event; the new one has a distinct title.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| D1 | Where detected | Engine `map_provider_error`, new `LLMCreditsExhausted` | API-side text sniffing; litellm callback | Engine owns provider shapes and already maps 429 |
| D2 | Anthropic discriminator | Body error message match, one helper | Treat every 400 as credits | Anthropic has no machine code; a blanket 400 would mis-flag bad requests `[RESOLVED: default - message match]` |
| D3 | Alert trigger | Log filter on `error_code` list in Terraform | App-side `alert: immediate` field (rejected #20); log metric + threshold | One list, no new app field, immediate |
| D4 | Kind | Permanent (not `user_file`) | New kind | Gets SP04 refund and no-retry with no wiring |
| D5 | Duplicate email | Accept two emails | Exclude codes from `failed` policy | Not asked; avoids touching existing policy |

## Risks / Open Questions
- [RESOLVED: Anthropic "credit balance is too low" fixture is a placeholder body built from the SDK exception class (`anthropic.BadRequestError`) plus the remembered message text, with a test comment marking it TEMPORARY; OpenAI/litellm fixtures built from `openai.RateLimitError`, `litellm.exceptions.{BadRequestError,RateLimitError}` with the documented JSON; fixtures under `engine/tests/implementation/llm/fixtures/` (owner)] No manual capture step.
- [DEFERRED] Replace the placeholder Anthropic body with the real one; the owner will report it when it is hit in practice.
- [RESOLVED: default - Gemini prepay depletion not detected (stays transient, bounded by attempts); add when a real payload is captured]
- [RESOLVED: verify during implementation on pinned `litellm>=1.111.0` whether `body`/`code` survive for OpenAI `insufficient_quota`; default - if not, read `exc.response.json()`]
- [RESOLVED: log field] Filter uses `jsonPayload.error_code`; `status="failed"` alone would match every failure.
- [DEFERRED] STT/voice billing-lapse alert (GCP-billed; use budget alerts instead).

## Acceptance Criteria
- Engine unit tests with real-shaped fixtures (Anthropic body is a temporary placeholder, commented as such): Anthropic 400 credit body, OpenAI 429 `insufficient_quota`, HTTP 402 -> `LLMCreditsExhausted`, `is_transient` False. Plain OpenAI 429 rate limit (`rate_limit_exceeded`) and Anthropic 400 non-credit body stay `LLMRateLimited` / `LLMUnavailable` respectively.
- Client test: credits error raises after one call (no retry/backoff).
- API test (`tests/tasks/test_errors.py`): `classify` -> `Failure("provider_credits_exhausted", permanent)`, also through `AllRunsFailed` cause; runner records `failed` with no retry; `kind_for_code` permanent.
- SP04 refund test (stand-in generic permanent code) also covers this code.
- Web `errors.test.ts`: code maps to generic copy; contract/openapi/schema checks (`check:api`) pass.
- `terraform test`: with `alerts_enabled=true` the new policy exists with the code in its filter and the owner channel; staging (`false`) has none. `terraform fmt`/`validate` pass.
- `docs/onolys/reference/infra.md` alert table lists the third policy.

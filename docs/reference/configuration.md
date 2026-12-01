# Configuration

Defaults for the api tunables below live only in `Settings`; Terraform omits them unless an environment overrides one. Environment variables for the api and the MITI engine. Sources: `onolys/api/src/onolys_api/config.py` (`Settings.from_env`), `onolys/api/.env.example`, `onolys/engine/src/onolys_engine/llm/routes.py`.

**Audience:** users.

Provider keys are the standard variables LiteLLM reads, for example `GEMINI_API_KEY`. They are never logged. A route whose `api_key_env` is unset stops startup with an error naming the variable.

## Api and worker

| Variable | Default | Meaning |
|---|---|---|
| `ENV` | none (required) | `local`, `test`, `staging` or `prod`. `local` and `test` are refused on Cloud Run. |
| `SERVICE_MODE` | `combined` for local/test, `api` for staging/prod | Selects the API, worker, voice relay or combined mode. Combined mode is for local/test. |
| `AUTH_MODE` | `fake` locally, else `idp` | `fake` (`Bearer test:<uid>`, only `local`/`test`) or `idp` (Identity Platform). |
| `ADAPTERS` | `stub` locally, else `real` | `stub` or `real` STT and LLM adapters. |
| `GCP_PROJECT`, `REGION`, `AUTH_PROJECT` | empty | Project, region, and the project whose ID tokens are accepted. |
| `FIRESTORE_DATABASE` | `(default)` | Database name. |
| `AUDIO_BUCKET` | empty | Cloud Storage bucket for audio. |
| `CORS_ORIGINS` | empty | Comma-separated exact origins. |
| `TASKS_QUEUE`, `TASKS_SA`, `WORKER_URL` | empty | Short Cloud Tasks queue name such as `steps-staging`, its service account, and the worker URL. |
| `ROUTES_FILE`, `DEFAULT_PRESET` | empty | Model routes file (required to run the engine) and preset; see [llm-client.md](../implementation/llm-client.md). |
| `ENABLED_EXTRA_PRESETS` | empty | Presets besides the default that users may pick. |
| `MAX_ACTIVE_RUNS` | `1` | Runs in flight per user. |
| `SESSION_CAP_DAY`, `AI_CAP_DAY` | `10`, `5` | Daily run and AI-interview caps per user. |
| `STT_CAP_FACTOR`, `STT_CAP_MIN_S`, `STT_TIME_LIMIT_S` | `3`, `300`, `1200` | STT poll cap is the factor times the audio seconds, clamped to the min and max. |
| `GIT_SHA` | `dev` | Version stamp. |
| `UID_HMAC_KEY` | empty | Keys the `uid_hash` log field. Required in staging and prod (Secret Manager `uid-hmac-key-{env}`). |
| `VOICE_URL` | `ws://localhost:8081` locally, else empty | Voice relay base URL. |
| `AI_MAX_SECONDS`, `AI_WARN_SECONDS`, `AI_MIN_SECONDS` | `600`, `480`, `300` | AI interview hard cap, user warning time, shortest recording sent on. |
| `AI_MISMATCH_MIN_SECONDS`, `AI_MISMATCH_PCT` | `60`, `15` | Relay vs upload duration: tolerated up to the larger of the seconds and the percent of the relay duration; beyond it the session fails as our error (`internal_error`, never counted, data kept). |
| `AI_TOLERANCE_SECONDS`, `AI_ABANDON_COUNT_SECONDS`, `AI_REFUNDS_PER_DAY` | `30`, `30`, `3` | Interview ceiling tolerance, the abandon threshold for a refund, and refunds per day. |
| `AI_RECONNECT_SECONDS`, `AI_MIC_GATE` | `60`, `false` | Relay wait for a dropped client; mic gate. |
| `AI_MAX_FRAME_BYTES`, `AI_MAX_AUDIO_BYTES_PER_S`, `AI_MAX_CONNECTS` | `65536`, `128000`, `30` | Relay abuse caps. |

Local API and worker modes use an in-process queue if Cloud Tasks is unconfigured.
Combined mode always dispatches its tasks in process. In `ENV=test`, callers can drain the
queue explicitly.

STT and voice providers come from `config/stt_providers.yaml` and `voice_providers.yaml` in the image (one copy each, from `onolys/infra/`), not from environment variables.

## MITI engine

| Variable | Default | Meaning |
|---|---|---|
| `MITI_MODEL_CHEAP`, `MITI_MODEL_MID`, `MITI_MODEL_STRONG` | from the routes file | LiteLLM model id for that route. Applied before a preset's overrides. |
| `LLM_PROVIDER`, `LLM_MODEL` | unset | Both or neither. Use the exact lowercase provider and tier id of a chat model from `config/models.yaml`. Override the text routes after `MITI_MODEL_*`. Presets apply last. |
| `LLM_EFFORT` | from the routes file | Optional exact lowercase effort supported by every effective text tier in `config/models.yaml` (e.g. `none`, `low`, `medium`, `high`, `xhigh`, `max` where supported). Overrides `extra_params.reasoning_effort` before presets. Can be used alone with the routes' effective models. Empty preserves route defaults; does not change token caps. |
| `MITI_LIVE_PRESET` | unset | Route preset for the live checks. |

Routes used by the engine: `cheap`, `mid`, `strong`. Details: [onolys/engine/README.md](../../onolys/engine/README.md).

Staging accepts these LLM settings as GitHub repository variables and passes them to both the API and worker. A predeployment check uses the runtime route loader and the checked-out model capabilities before cloud authentication, image publishing or any deployment. Invalid pairs, unsupported efforts, and values containing whitespace, newlines or env separators fail the build; only validated outputs reach Cloud Run. Production deployment does not consume these repository variables.

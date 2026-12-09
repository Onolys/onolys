# Product configuration

**Audience:** maintainers and coding agents.

Start with the [API environment example](../../../onolys/api/.env.example) and [web environment example](../../../onolys/web/.env.example). The typed [API Settings](../../../onolys/api/src/onolys_api/utils/config.py) define runtime defaults and validation. The [local stack](../testing/local-setup.md) uses the emulators and fixture providers.

| Setting | Purpose |
| --- | --- |
| `ENV` | Explicitly select `local`, `test`, `staging` or `prod`. Cloud Run rejects local and test modes. |
| `SERVICE_MODE` | Serve HTTP as `api`, handle background work as `worker`, relay interviews as `voice`, or run `combined` in a local or test process. |
| `ADAPTERS` | Local and test defaults to `stub`. Staging and production default to `real`. |
| `GCP_PROJECT`, `REGION`, `AUTH_PROJECT` | Resource project, deployment region and project that issues authentication tokens. |
| `SESSION_BUCKET`, `TASKS_QUEUE`, `TASKS_SA`, `WORKER_URL` | Blob storage and task dispatch settings for deployed API and worker roles. |
| `CORS_ORIGINS`, `VOICE_URL` | Allowed browser origins and the base URL for the interview relay. Deployed relay URLs use `wss://`. |
| `APP_BASE_URL`, `EMAIL_FROM`, `RESEND_API_KEY` | Settings for verification and password-reset email. |
| `SESSION_CAP_MONTH`, `AI_CAP_MONTH` | Monthly allowance per user for coding sessions (default 10) and practice interviews (default 5), counted per UTC month. A user document can override each with `limits.<kind>.month`. |
| `AI_ABANDON_COUNT_SECONDS` | An interview that ends or is abandoned in fewer seconds than this is refunded (default 30). |
| `UID_HMAC_KEY` | Secret key that pseudonymizes user identifiers in logs. Required in staging and production. |

## Where config lives

| Place | Holds | Example |
| --- | --- | --- |
| GitHub repository variables | Deploy and web-build values, prefixed `PROD_`, `STAGING_` or `EVAL_`. There are no GitHub secrets: workflows sign in to Google with Workload Identity Federation. | `PROD_DEPLOYER_SA`, `STAGING_GCP_PROJECT`, `EVAL_VITE_FIREBASE_API_KEY` |
| Cloud Run environment variables | Seeded by Terraform from the environment's `terraform.tfvars` when a service is created, then owned by the deploy workflows. | `SESSION_BUCKET`, `TASKS_QUEUE`, `CORS_ORIGINS` |
| Secret Manager | Secret values. [Secrets](infra.md#secrets) | `uid-hmac-key-prod` |
| Local files | [`dev.sh`](../../../onolys/api/scripts/dev.sh) for the API, [`.env.stack`](../../../onolys/web/.env.stack) and `.env.local` for the web app. | `GCP_PROJECT=demo-onolys` |

The API reads settings from the process environment only ([`config.py`](../../../onolys/api/src/onolys_api/utils/config.py)); it does not load a `.env` file. The `.env.example` files are templates to copy values from.

## Model and provider configuration

The engine resolves route data from `ROUTES_FILE`. The checked-in [staging routes](../../../onolys/infra/staging/routes.yaml) and [production routes](../../../onolys/infra/prod/routes.yaml) extend the [shared route file](../../../onolys/infra/routes-base.yaml). A preset can override routes and select a speech provider. `DEFAULT_PRESET` and `ENABLED_EXTRA_PRESETS` control the product choices. Use the [model client guide](../implementation/llm-client.md) for override order and the [speech-to-text provider map](../../../onolys/infra/stt_providers.yaml) for recording limits.

## Web configuration

The web build reads public Firebase identifiers and `VITE_API_BASE_URL`. Hosted builds use the same-origin `/v1` API route. Stack mode reads the loopback API, Auth and Firestore settings from [the stack environment](../../../onolys/web/.env.stack). Set `VITE_CONTACT_EMAIL` to the designated public support address when building for deployment. [Build configuration](../../../onolys/web/src/config.ts)

### Web analytics

`VITE_GA_MEASUREMENT_ID` is an optional public build setting for Google Analytics 4. A valid ID starts with `G-` followed by at least six uppercase letters or digits. An empty or invalid value disables collection and hides the consent controls. The production web build reads this setting from the optional GitHub repository variable `PROD_VITE_GA_MEASUREMENT_ID`. Staging and eval deploys leave analytics off. [Web configuration code](../../../onolys/web/src/config.ts) · [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Web analytics guide](../implementation/web-analytics.md)

## Feature flags

Feature flags are not environment variables. They live in Firestore, in the `feature_flags` collection, so the owner can change them without a deploy. The [data model](data-model.md#feature-flags) describes the document and the rules. The registered flags are `app_access` (can sign in), `coding_miti` (can start coding sessions and runs) and `ai_interview` (practice interview). The default is closed: with no document, a flag is off. A new environment needs `app_access` on before anyone can use it, so the dev launcher (`onolys/api/scripts/dev.sh`) seeds all three flags on in the Firestore emulator.

Open the staging or production Firebase console, go to Firestore Database, and create or edit the document `feature_flags/<flag>`:

- **On for everyone:** a boolean field `enabled` set to `true`, and no `memberOf` field (or an empty list).
- **On for a list:** `enabled` set to `true` and a list field `memberOf` of lowercase emails. Only those users get the flag.
- **Off:** set `enabled` to `false`, or delete the document. `memberOf` is ignored while the flag is off.

Changes are not instant. Each API instance caches a flag for about 60 seconds, and the web app refetches `/v1/me` with a 60 second stale time, so allow a couple of minutes. [Cache settings](../../../onolys/api/src/onolys_api/utils/constants.py) · [Web refetch](../../../onolys/web/src/features/flags/useFlags.ts)

# Contracts

Audience: API and web contributors.

Machine-readable schemas for the public `/v1` API live in [public/](public/). Nothing else is kept here.

- The api generates them from its request and response models: `uv run --frozen --package onolys-api python onolys/api/tools/gen_contracts.py` (`--check` verifies them). The error schema, `public-error-response.schema.json`, is hand-written. CI fails if `onolys/api/openapi.json` or `public/` drift from the code.
- The web app generates its client types from `onolys/api/openapi.json` (`npm run gen:api` in `onolys/web/`, output `onolys/web/src/api/schema.d.ts`), and the report types from the MITI report schema.
- The MITI report schema ships with the engine: `onolys/engine/src/onolys_engine/evaluations/shared/schemas/report.schema.json` ([engine README](../../onolys/engine/README.md)).

Rules and behavior (auth, errors, idempotency): [reference/public-api.md](../reference/public-api.md). Why: [architecture, Decisions](../architecture.md#decisions).

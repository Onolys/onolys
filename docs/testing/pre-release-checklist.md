# Pre-release checklist

**Audience:** contributors.

1. CI is green on the exact commit: `engine`, `api-unit`, `api-emulator`, `api-coverage`, `api-rules`, `web`, `web-e2e`, `infra` (tests run in CI, not locally: [infra rules](../rules/infra-rules.md)).
2. One live run with the owner's key: `uv run --package onolys-engine python onolys/engine/tools/live_check.py --preset <p>` passes its thresholds (`tests/fixtures/miti/thresholds.yaml`). Note the estimated cost.
3. Regenerate golden fixtures offline if prompts changed (`onolys/engine/tools/regen_goldens.py`), then check the `engine` CI job passes the replay.
4. `onolys/api/openapi.json` and `docs/contracts/public/` are regenerated and unchanged (`uv run --package onolys-api python onolys/api/tools/gen_contracts.py`; the `api-unit` CI job checks this with `git diff --exit-code`).
5. Sample the logs from a run: ids, counts and durations only, no transcript text ([logging-and-phi.md](../implementation/logging-and-phi.md)).
6. `CORS_ORIGINS` (api) holds the deployed origins.

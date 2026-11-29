# Running the tests

**Audience:** contributors.

Test suites run in CI, not on your machine ([infra rules](../rules/infra-rules.md), rule 2). Push the branch, let CI run, read the results (`gh run list`, `gh run view`). Locally, run only fast static checks:

```bash
uv sync --frozen --package onolys-engine
uv run --package onolys-engine ruff check engine
(cd web && npm run typecheck && npm run lint)
```

| Where | What | CI job (`.github/workflows/ci.yml`) |
|---|---|---|
| `engine/tests/` | The engine: evaluations, steps, scoring, LLM clients, report, golden and equivalence replays. Offline, no API key (`-m "not live"`). | `engine` |
| `api/tests/` | The api, without the emulator: routes, auth, jobs, error map, public contract. | `api-unit` |
| `api/tests/` (`firestore` marker) | Emulator-backed api tests. See [reference/testing.md](../reference/testing.md#firestore-emulator). | `api-emulator`; coverage gate in `api-coverage` |
| `firebase/rules-test` | Firestore security rules. | `api-rules` |
| `web/src` and `web/tests` | The web app (vitest, Auth emulator). | `web` |
| `web/tests/e2e` | Playwright browser e2e. | `web-e2e` (full browser matrix in nightly `browser-matrix`) |

Long and cross-version runs are nightly only (`.github/workflows/nightly.yml`: `api-nightly`, `api-emulator-matrix`, `browser-matrix`).

Golden fixtures that fail with `FixtureMiss` after a prompt change need a re-record, a deliberate manual run with provider keys (CI has no keys): [engine/README.md](../../engine/README.md#tests-and-checks). Live checks: [local-setup.md](local-setup.md#owner-live-checks). Property and mutation runs: [fuzz-and-mutation.md](fuzz-and-mutation.md).

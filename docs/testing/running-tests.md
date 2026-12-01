# Running the tests

**Audience:** contributors.

Test suites run in CI, not on your machine ([infra rules](../rules/infra-rules.md), rule 2). Push the branch, let CI run, read the results (`gh run list`, `gh run view`). Locally, run only fast static checks:

```bash
uv sync --frozen --package onolys-engine
uv run --package onolys-engine ruff check onolys/engine
(cd onolys/web && npm run typecheck && npm run lint)
```

| Where | What | CI job (`.github/workflows/ci.yml`) |
|---|---|---|
| `onolys/engine/tests/` | The engine: evaluations, steps, scoring, LLM clients, report, golden and equivalence replays. Offline, no API key (`-m "not live"`). | `engine` |
| `onolys/api/tests/` | The api, without the emulator: routes, auth, jobs, error map, public contract. | `api-unit` |
| `onolys/api/tests/` (`firestore` marker) | Emulator-backed api tests. See [reference/testing.md](../reference/testing.md#firestore-emulator). | `api-emulator`; coverage gate in `api-coverage` |
| `onolys/firebase/rules-test` | Firestore security rules. | `api-rules` |
| `onolys/web/src` and `onolys/web/tests` | The web app (vitest, Auth emulator). | `web` |
| `onolys/web/tests/e2e` | Playwright browser e2e. | `web-e2e` (full browser matrix in nightly `browser-matrix`) |

Long and cross-version runs are nightly only (`.github/workflows/nightly.yml`: `api-nightly`, `api-emulator-matrix`, `browser-matrix`).

The [shared repository checks](../../.github/workflows/repo-checks.yml) scan all four npm lockfiles and the Python workspace's `uv.lock` on every pull request and push to `main`. npm uses the public npm advisory service, and OSV-Scanner checks the Python lockfile. Both jobs feed `repo-required`. The job log identifies the affected ecosystem and distinguishes advisory findings from scanner failures.

Golden fixtures that fail with `FixtureMiss` after a prompt change need a re-record, a deliberate manual run with provider keys (CI has no keys): [onolys/engine/README.md](../../onolys/engine/README.md#tests-and-checks). Live checks: [local-setup.md](local-setup.md#owner-live-checks). Property and mutation runs: [fuzz-and-mutation.md](fuzz-and-mutation.md).

# Running product tests

**Audience:** contributors.

Product test suites run in GitHub CI. Use the workflow job output for failures and the static check commands below for quick feedback while editing. [Infra rules](../../rules/infra-rules.md)

| Check | Coverage |
| --- | --- |
| `prod-engine` | Engine steps, scoring, validation and offline model replays. |
| `prod-api-unit`, `prod-api-emulator` | Routes, task behavior, persistence and contract checks. The emulator job uses Auth and Firestore. |
| `prod-api-coverage`, `prod-api-rules` | Combined API coverage and security rules under the emulator. |
| `prod-web`, `prod-web-e2e` | Web types, lint, browser behavior, and full-stack journeys with fixture services. Pull requests run the Playwright smoke selection. |
| `prod-api-image-build`, `prod-api-image`, `prod-infra` | Candidate image checks and Terraform verification. |

The [product CI workflow](../../../.github/workflows/prod-ci.yml) defines and runs these checks. [Product nightly CI](../../../.github/workflows/prod-nightly.yml) covers the full offline suite, the emulator matrix and additional browser coverage. The [repository gate](../../../.github/workflows/repo-checks.yml) checks imports, duplication, links, workflows and dependency advisories.

From the repository root after installing package dependencies, use the lint and typecheck scripts for fast local checks.

```sh
uv run --frozen --package onolys-engine ruff check onolys/engine
(cd onolys/web && npm run typecheck && npm run lint)
```

For browser fixtures and Playwright output, see the [browser tests guide](../../../onolys/web/tests/e2e/README.md). Start the web and API by following [local setup](local-setup.md). The [pre-release checklist](pre-release-checklist.md) covers the owner’s staging checks separately from PR CI.

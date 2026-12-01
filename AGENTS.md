# Agent instructions

`docs/mission.md` is the governing mission statement. Read it before any work. It wins over other docs when they conflict.

The scope is MITI 4.2.1 coding of a session plus a report and basic tips. Do not build outside that scope (diagnosis, clinical-correctness judgement, scoring other protocols, or claiming official MITI status) without the user's explicit approval.

Never invent quotations, speaker identities, or timestamps.

## Where docs go

| Path | Purpose | Audience |
|---|---|---|
| `docs/mission.md` | Governing mission and scope | Everyone |
| `docs/architecture.md` | High-level design: how the system fits together | Everyone |
| `docs/concepts/` | How should I think about this? Behavior that crosses components | Users and contributors |
| `docs/implementation/` | How is this implemented? Private implementation details | Maintainers and coding agents |
| `docs/reference/` | What exactly is supported? Precise, lookup-oriented facts | Users |
| `docs/testing/` | How to test, and what to verify before a release | Contributors |
| `docs/specs/` | Normative behavior contracts with acceptance criteria | Contributors and coding agents |
| `docs/contracts/` | Pointer to the generated public API schemas (`public/`) | Web, api, and coding agents |
| `docs/rules/` | Coding rules for all code; design rules for UI; infra rules for CI and tests; docs rules for `docs/` | Contributors and coding agents |
| `docs/agent_files/` | Branch-scoped agent artifacts, one folder per branch | Coding agents |

The [MITI engine](onolys/engine/README.md) lives in `onolys/engine/` (`evaluations/miti`, `protocols/miti-4.2.1`). The product API, web app, infrastructure, and Firebase files live under `onolys/api/`, `onolys/web/`, `onolys/infra/`, and `onolys/firebase/`.

## Eval

The scope of `eval/` is the MITI evaluation site. It contains the CLI and metrics (`eval/core/`), FastAPI backend (`eval/backend/`), React app (`eval/web/`), datasets (`eval/datasets/`), and fixtures (`eval/fixtures/`).

- Read the [core rules](docs/rules/core-rules.md) before changing protocol or dataset items.
- See the [eval site](docs/eval/reference/eval-site.md), [backend API](docs/eval/reference/backend-api.md), [datasets](docs/eval/reference/eval-datasets.md), and [isolated environment](docs/eval/implementation/isolated-environments.md).
- Eval's [Firestore rules](eval/firebase/firestore.rules) deny all client access. The backend uses the Admin SDK. [Eval's Firebase config](eval/firebase/firebase.json) holds only Firestore rules, indexes and emulators for the default database. Its Hosting policy derives from `onolys/web/firebase.json` in `scripts/ci/hosting_release.py`.

## Rules

All agents must read and follow `docs/rules/coding-rules.md` every time, before changing code.

Agents working on UI (`onolys/web/`, `eval/web/`, any UI) must also read and follow `docs/rules/design-rules.md`.

Agents changing CI, workflows, or infra, or running tests, must also read and follow `docs/rules/infra-rules.md`.

All agents must also read and follow `docs/rules/core-rules.md` every time, before changing engine code, protocol, or dataset items.

Anyone writing or changing anything under `docs/` (except `docs/agent_files/`) must also read and follow `docs/rules/docs-rules.md`.

## Agent-generated files

All agent-generated, branch-related files (PRDs, task lists, reviews, plans, notes) go under `docs/agent_files/<branch-name-timestamp>/`.

Replace `/` in the branch name with `-`. Create that folder once per branch and reuse it.

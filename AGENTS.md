# Agent instructions

`docs/mission.md` is the governing mission statement. Read it before any work. It wins over other docs when they conflict.

The scope is MITI 4.2.1 coding of a session plus a report and basic tips. Do not build outside that scope (diagnosis, clinical-correctness judgement, scoring other protocols, or claiming official MITI status) without the user's explicit approval.

Never invent quotations, speaker identities, or timestamps.

## Where docs go

| Path | Purpose | Audience |
|---|---|---|
| `docs/mission.md` | Governing mission and scope | Everyone |
| `docs/architecture.md` | Product and eval design, how they fit | Everyone |
| `docs/onolys/{concepts,implementation,reference,testing}/` | Product docs by kind | Users, contributors, agents |
| `docs/eval/{concepts,implementation,reference}/` | Eval-site docs by kind | Contributors, agents |
| `docs/contracts/` | Generated API schemas | Contributors, agents |
| `docs/rules/` | Coding, core, design, infra, and docs rules | Contributors, agents |
| `docs/agent_files/` | Branch-scoped agent artifacts | Coding agents |

The [MITI engine](onolys/engine/README.md) lives in `onolys/engine/` (`config/evaluations/miti`, `config/protocols/miti-4.2.1`). The product API, web app, infrastructure, and Firebase files live under `onolys/api/`, `onolys/web/`, `onolys/infra/`, and `onolys/firebase/`.

## Eval

The scope of `eval/` is the MITI evaluation site. It contains the CLI and metrics (`eval/core/`), FastAPI backend (`eval/backend/`), React app (`eval/web/`), datasets (`eval/datasets/`), and fixtures (`eval/fixtures/`).

- Read the [core rules](docs/rules/core-rules.md) before changing protocol or dataset items.
- See the [eval site](docs/eval/reference/eval-site.md), [backend API](docs/eval/reference/backend-api.md), [datasets](docs/eval/reference/eval-datasets.md), and [eval infrastructure](docs/eval/implementation/eval-infrastructure.md).
- Eval's [Firestore rules](eval/firebase/firestore.rules) deny all client access. The backend uses the Admin SDK. [Eval's Firebase config](eval/firebase/firebase.json) holds only Firestore rules, indexes and emulators for the default database. Its Hosting policy derives from `onolys/web/firebase.json` in `scripts/ci/hosting_release.py`.

## Rules

All agents must read and follow `docs/rules/coding-rules.md` every time, before changing code.

Agents working on UI (`onolys/web/`, `eval/web/`, any UI) must also read and follow `docs/rules/design-rules.md`.

Agents adding or changing product features in `onolys/web/` must also read and follow `docs/rules/analytics-rules.md`.

Agents changing CI, workflows, or infra, or running tests, must also read and follow `docs/rules/infra-rules.md`.

All agents must also read and follow `docs/rules/core-rules.md` every time, before changing engine code, protocol, or dataset items.

Anyone writing or changing anything under `docs/` (except `docs/agent_files/`) must also read and follow `docs/rules/docs-rules.md`.

## Agent-generated files

All agent-generated, branch-related files (PRDs, task lists, reviews, plans, notes) go under `docs/agent_files/<branch-name-timestamp>/`.

Replace `/` in the branch name with `-`. Create that folder once per branch and reuse it.

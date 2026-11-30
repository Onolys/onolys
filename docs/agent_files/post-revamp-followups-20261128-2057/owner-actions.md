---
status: draft
summary: Every step only the owner can do across SP00-SP06b, with exact steps, the SP/step that needs it, and what it blocks. Agents do everything else themselves.
date: 2026-11-29
---
# Owner actions (only what agents cannot do)

Rule: agents do as much as they can on their own (code, Terraform plan/apply, `gh` variables/secrets, deploys, cloud cleanup, screenshots, test runs). Only rows below are for the owner. Rows marked FALLBACK are owner-only only if the agent's own attempt fails; the agent tries first and records the result here.

| ID | Action | Needed by (SP, step) | Blocks what | Status (todo/done) | How (exact steps) |
|---|---|---|---|---|---|
| OA1 | FALLBACK: Create Resend account, verify sender domain `onolys.com` (only if the agent lacks DNS access) | SP06a R8 (prod auth mail) | SP06a R8 apply + smoke; prod reset/verification/change-email mail | done (2026-11-30: owner confirmed `onolys.com` shows "Verified" in Resend) | Prod Firebase sends through `smtp.resend.com:587` as `noreply@onolys.com`. |
| OA2 | Create a sending-only Resend API key and store it as secret `resend-api-key-prod` | SP06a R8(b) | Same as OA1 | done (2026-11-30: `resend-api-key-prod` v1 ENABLED in `onolys`; `resend-api-key-staging` v1 ENABLED in `onolys-staging`, same key) | Owner pastes it into Secret Manager (key never in chat). Resend -> API Keys -> Create, permission "Sending access", domain `onolys.com`. Then on any machine with gcloud: `read -rs RESEND_KEY && printf %s "$RESEND_KEY" \| gcloud secrets versions add resend-api-key-prod --project onolys --data-file=-` (the secret shell already exists in Terraform; if it says NOT_FOUND, tell the agent, it applies infra first). Agent then continues alone (`resend_secret_wired`, apply, smoke). Staging key: agent reuses the same key via `seed-secrets.py --env staging` only if the owner says so in chat; otherwise staging stays app-sent-mail only. |
| OA3 | Add the TypeSafe API key to secret `typesafe-api-key-eval` in project `onolys-eval` | SP05d R12 (eval wiring) | SP05d eval PR deploy and its staging run | todo (2026-11-30: owner created the TypeSafe account and was notified that the precreated secret has zero versions) | Terraform appends `-eval` to the base ID `typesafe-api-key`. The secret shell stays outside Terraform state until the agent imports it at SP05d T12. From a machine with `gcloud`, run `read -rs TS_KEY && printf %s "$TS_KEY" \| gcloud secrets versions add typesafe-api-key-eval --project onolys-eval --data-file=-`. Tell the agent "typesafe key added". |
| OA4 | Approve the exact SP06a `production` deployment | SP06a R8 and production release verification | Five production deployment jobs | todo (2026-11-30: the resolver passed and run 46359226290 is waiting for production approval. The owner asked the agent to pause at this step.) | Open the run, select "Review deployments", tick `production`, and approve. One approval covers all five waiting jobs. [Run 46359226290](https://github.com/Onolys/onolys/actions/runs/46359226290) |
| OA5 | FALLBACK: provide GCP credentials / run Terraform apply | SP00 R2/R3 (staging+prod apply), SP06a, SP06b | Terraform applies | todo (only if needed) | Agent tests `infra/tf.sh staging init && plan` and `prod` with the ADC file already on the machine. Only if it gets permission denied: owner runs `gcloud auth application-default login` as a user with access to `onolys`, `onolys-staging` and the state buckets (copy the resulting `application_default_credentials.json` to the machine, path `~/.config/gcloud/`), or runs `terraform apply` per `infra/README.md`. |
| OA6 | FALLBACK: delete DNS record `admin.onolys.com` | SP06a R11 (admin retirement), after hosting sites deleted | Nothing blocking; dangling record only | todo (only if needed) | Agent checks where DNS lives. If Cloud DNS/Terraform: agent deletes it. If at a registrar: owner removes the `admin` CNAME/A record in the DNS dashboard. |
| OA7 | (moved to agent) Investigate Firebase Auth change-email and recovery links | SP06a R8(c) | Change-email and recovery action links | agent (2026-11-30: owner tried the Firebase console and could not change the action URL) | Staging and production Firebase Auth use `smtp.resend.com` and retain the hosted Firebase callback. The app already sends its verification and password-reset links through Resend. Firebase handles change-email and recover-email actions. |
| OA8 | Open the Claude artifacts from the owner workspace and use the document’s "Start chat" action or grant access | SP06a R12 | Claude docs rename/delete | blocked on access (2026-11-30: owner authorization is recorded. The authenticated connector denied reads for both artifact IDs and offers no title search. Both documents are unchanged.) | Rename the first artifact to "Onolys revamp: rules and changes" and delete "Onolys MITI engine: redesign notes" once access is available. [Rename target](https://claude.ai/artifact/Y3U9taxgT4XKUXANc6wqTa), [delete target](https://claude.ai/artifact/9sZFGVKh6VqUfzXC2iauZd). |
| OA9 | (moved to agent) inbox check of the three mails | SP06a R8(d) | - | agent | Agent triggers reset + verification + change-email for a test user and reads the test mailbox via the Gmail connector available to the orchestrator, or sends to an agent-readable inbox. No owner step. |

## Moved out of owner actions (agent does these)

| Old owner item | Now | Where |
|---|---|---|
| SP00 08 visual screenshot glance | Agent opens the light/dark artifacts from the green `web-e2e` run and reviews them | SP00 R5 |
| Remove `admin.onolys.com`, `onolys-admin.web.app`, `onolys-admin-staging.web.app` from `infra/identity.tf` authorized domains + `terraform apply` (from `docs/agent_files/owner-follow-ups.md`) | Agent edits and applies, before deleting the sites | SP06a R11 |
| Delete Firebase Hosting sites `onolys-admin`, `onolys-admin-staging` | Agent via Firebase Hosting API with ADC (after the domain removal applied) | SP06a R11 |
| Rename/delete the two Claude docs | Agent tries first (OA8 is only the fallback) | SP06a R12 |
| `miti-parts` / `miti-jev` staging click-through | Agent starts a run through the eval API on a staged session and checks completion and usage | SP05c, SP05d |
| Seeding `resend-api-key-prod` via `seed-secrets.py` | Replaced by OA2 (owner pastes the key itself; agent does everything else) | SP06a |
| Rename `config/staging/` decision (SP06b O4) | Resolved default: no rename | SP06b |
| Confirm ranking key (SP02 O1) | Resolved by owner 2026-11-29 | SP02 |

## Scan of all 11 PRDs

Manual-steps sections: SP00 (OA4, OA5, screenshots -> agent), SP01 none (agent pushes tag), SP02 none, SP03 none (agent purges data), SP04 none, SP05a none, SP05b none, SP05c (click-through -> agent), SP05d (OA3, click-through -> agent), SP06a (OA1 fallback, OA2, OA4, OA7), SP06b none.

---
status: draft
summary: Every step only the owner can do across SP00-SP06b, with exact steps, the SP/step that needs it, and what it blocks. Agents do everything else themselves.
date: 2026-11-29
---
# Owner actions (only what agents cannot do)

Rule: agents do as much as they can on their own (code, Terraform plan/apply, `gh` variables/secrets, deploys, cloud cleanup, screenshots, test runs). Only rows below are for the owner. Rows marked FALLBACK are owner-only only if the agent's own attempt fails; the agent tries first and records the result here.

| ID | Action | Needed by (SP, step) | Blocks what | Status (todo/done) | How (exact steps) |
|---|---|---|---|---|---|
| OA1 | FALLBACK: Create Resend account, verify sender domain `onolys.com` (only if the agent lacks DNS access) | SP06a R8 (prod auth mail) | SP06a R8 apply + smoke; prod reset/verification/change-email mail | todo | Agent first checks where `onolys.com` DNS lives (host and records) and whether it can edit them (Cloud DNS/Terraform or an API with a credential on this machine). Owner then only: 1. resend.com -> sign up (account creation is owner-only). 2. Domains -> Add Domain `onolys.com`. 3. If the agent cannot edit DNS: add the SPF + DKIM records Resend shows at the DNS host (otherwise the agent adds them). 4. Click Verify (agent verifies by API if it holds the key); wait for "Verified". 5. Tell the agent "resend domain verified". |
| OA2 | Create a sending-only Resend API key and store it as secret `resend-api-key-prod` | SP06a R8(b) | Same as OA1 | todo | Owner pastes it into Secret Manager (key never in chat). Resend -> API Keys -> Create, permission "Sending access", domain `onolys.com`. Then on any machine with gcloud: `read -rs RESEND_KEY && printf %s "$RESEND_KEY" \| gcloud secrets versions add resend-api-key-prod --project onolys --data-file=-` (the secret shell already exists in Terraform; if it says NOT_FOUND, tell the agent, it applies infra first). Agent then continues alone (`resend_secret_wired`, apply, smoke). Staging key: agent reuses the same key via `seed-secrets.py --env staging` only if the owner says so in chat; otherwise staging stays app-sent-mail only. |
| OA3 | Create TypeSafe account and API key, store as secret `typesafe-api-key` (eval environment) | SP05d R12 (eval wiring) | SP05d eval PR deploy and its staging run | todo | 1. Sign up at typesafe.ai, create an API key. 2. Agent first creates the empty secret shell via Terraform (`llm_secrets` map in `onolys-eval/infra/isolated-environment`) and tells you the project id. 3. Owner: `read -rs TS_KEY && printf %s "$TS_KEY" \| gcloud secrets versions add typesafe-api-key --project <eval-project-id> --data-file=-`. 4. Tell the agent "typesafe key added"; agent applies, deploys and runs the staging check itself. |
| OA4 | Approve the `production` environment run of `deploy-prod` (required reviewer = Tejit) | SP00 R4; again SP01, SP06a (any prod deploy carrying product changes) | Prod = main; SP06a resolver verification | todo | Agent dispatches `gh workflow run deploy-prod` and posts the run URL. Owner: open it, "Review deployments" -> tick `production` -> Approve. One click per run (all five prod jobs share one approval). Agent first checks via `gh api repos/Onolys/onolys/environments/production` whether its token may approve (`gh api -X POST .../actions/runs/<id>/pending_deployments`); if GitHub allows it, this row is dropped. Eval repo `eval` environment has no reviewer expectation; agent confirms with `gh api` and records. |
| OA5 | FALLBACK: provide GCP credentials / run Terraform apply | SP00 R2/R3 (staging+prod apply), SP06a, SP06b | Terraform applies | todo (only if needed) | Agent tests `infra/tf.sh staging init && plan` and `prod` with the ADC file already on the machine. Only if it gets permission denied: owner runs `gcloud auth application-default login` as a user with access to `onolys`, `onolys-staging` and the state buckets (copy the resulting `application_default_credentials.json` to the machine, path `~/.config/gcloud/`), or runs `terraform apply` per `infra/README.md`. |
| OA6 | FALLBACK: delete DNS record `admin.onolys.com` | SP06a R11 (admin retirement), after hosting sites deleted | Nothing blocking; dangling record only | todo (only if needed) | Agent checks where DNS lives. If Cloud DNS/Terraform: agent deletes it. If at a registrar: owner removes the `admin` CNAME/A record in the DNS dashboard. |
| OA7 | FALLBACK: set the Firebase Auth email sender in the console | SP06a R8(c) | `callbackUri` patch for prod | todo (only if needed) | Only if the agent's `CUSTOM_SMTP` PATCH is rejected on staging: Firebase console -> Authentication -> Templates -> SMTP settings -> `smtp.resend.com`, port 465, user `resend`, password = the Resend key (paste in console only), sender `no-reply@onolys.com`; then tell the agent. |
| OA8 | FALLBACK: Claude docs rename/delete | SP06a R12 | Nothing | todo (only if needed) | Agent tries the Claude Docs tools first (`update` to rename "Onolys code structure: rules draft" -> "Onolys revamp: rules and changes"; `delete` "Onolys MITI engine: redesign notes"). If refused: owner does both in claude.ai (Artifacts / docs list). |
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

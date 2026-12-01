# Cutover evidence (2026-12-01)

This records prior operations and read-only observations. Sections E and F record earlier stopped plans. Sections H and I record the subsequent eval WIF and targeted staging resolver applies. See the [runbook](cutover-runbook.md#deferred-owner-follow-ups) for the remaining owner checks.

## A. Old eval run data (project onolys-eval)
- Firestore (default): 0 collections / 0 docs found (`eval_runs`, `eval_cells`, `eval_sessions`, `eval_slots`, `eval_uploads` all empty). Nothing to delete or backfill.
- GCS `onolys-eval-audio`: deleted `eval/` (26 objects, old per-run artifacts) and `gold/` (12 pinned gold objects). Bucket now empty.

## B. Indexes (eval/firestore.indexes.json)
- File no longer has an endpoint index (D08). Created composites with gcloud: `eval_runs (owner_uid ASC, created_at DESC)` and `eval_runs (share_reference ASC, created_at DESC)`. Both READY.

## C. Non-English datasets
- Deleted `datasets/midas-es/` and `datasets/phac-fr/` in `onolys-eval-datasets`. No Firestore dataset docs exist.

## D. Datasets re-converted and re-uploaded
Source: public fetch into `~/.cache/onolys-eval` (no prior cache), `onolys-eval convert`, `onolys-eval upload` (PDF sets need `--extra convert`). Manifests have no `endpoint` key (D08 removed it; none expected). Read back every `manifest.json` and every session `gold.json` from the bucket: 0 mismatches vs local converted gold. Aggregate gold hash = sha256 over per-session gold sha256 digests, first 16 hex.

| dataset | sessions | objects | aggregate gold hash |
|---|---|---|---|
| annomi | 133 | 267 | 3e16c95f83952950 |
| annosum-mi | 131 | 263 | 04d7baa0ae4435ef |
| automisc-human | 20 | 41 | 752ad098213f78c2 |
| casaa-miti-practice | 12 | 49 | 52f07b70bbbe20b0 |
| casaa-miti421-video2013 | 8 | 33 | 41f18c3a1c7bf3be |
| hlqc | 258 | 517 | 36b5d98c264a9776 |
| mi-tags-sample | 2 | 5 | 8084155da897d89a |
| phac-en | 4 | 9 | 8158e59d016c9ab8 |
| welivita-mi | 2000 | 4001 | 98156f9e7254473d |

## E. Eval WIF Terraform: NOT APPLIED (stopped per rule)
Full plan (`eval/infra/isolated-environment`, versions pinned to current latest secret versions): 10 add, 3 change, 3 destroy. Expected: provider condition in-place, `deployer_wif` replace. Also wanted: destroy `google_project_iam_member.deployer["roles/firebasehosting.admin"]`, new `module.hosting_publisher` (pool, provider, SA, 3 IAM members, WIF binding), new custom role `sign_blob` plus replace of `sign_as_self` (moved from `api_self_token_creator`), in-place updates of backend and worker Cloud Run (secret refs `latest` -> numbered, env drift). A targeted plan is impossible without also targeting those moved resources. Needs owner decision for a full apply.
Notes: root needs `TF_VAR_secret_versions` (no default); live services still use `latest`. Script path: `python3 onolys/infra/scripts/live-tfvars.py eval`.

## F. Staging resolver WIF: NOT APPLIED (stopped)
Targeted plan must include moved resources and then shows 6 add, 1 change, 5 destroy: resolver provider in-place, `release_resolver_wif` replace (expected), plus replaces of `auth_email` custom role, `auth_email["api"]`/`["worker"]` project IAM members, `sign_as_self`, and new `sign_blob` role (product API/worker auth IAM). Untargeted plan also destroys pr_preview resources. Not applied.

## G. GitHub
- Environment `eval` created; deployment branch policies: `["main"]` only (custom policies, protected_branches=false).
- Repo variable `GCP_REGION=us-central1` set on Onolys/onolys.

## H. Live applies (2026-12-01, owner-authorized; re-planned on origin/main a0675951 after U07 #153)
Pinned secret versions (numbers only): eval UID_HMAC_KEY=1, ALLOWED_EMAILS=2, GEMINI/ANTHROPIC/OPENAI/TYPESAFE_API_KEY=1. Staging UID_HMAC_KEY/RESEND/GEMINI/ANTHROPIC/OPENAI=1.

### Eval (onolys-eval): PARTIALLY APPLIED
- Plan 10 add / 3 change / 3 destroy, exactly the set in section E (only moves + IAM/WIF/role/hosting_publisher; no data resources destroyed). Applied.
- IAM/WIF part succeeded: provider condition now `... workflow_ref == eval-deploy.yml@refs/heads/main && event_name in ['workflow_run','workflow_dispatch'] && environment == 'eval'`; `deployer-eval` policy has only `attribute.workflow_file/Onolys/onolys/.github/workflows/eval-deploy.yml` (old repo binding gone). hosting_publisher, sign_blob role, sign_as_self applied.
- Cloud Run backend + worker in-place updates FAILED to start new revisions (00025 / 00027): the live image (a02d1aca...) requires env `SERVICE_URL`, which Terraform config does not set (deploy-owned env dropped by the update). Traffic stays 100% on previous revisions 00024 / 00026 (serving). Post-apply plan: No changes (state matches config). Next merged `eval-deploy` ships a new image and should replace the failed latest revisions.

### Staging: NOT APPLIED (stopped per rule)
- Targeted plan needs all moved-resource targets (Terraform error) and then shows 6 add / 4 change / 5 destroy: the section F IAM/role set plus in-place updates of Cloud Run api, voice, worker that drop deploy-owned env (AI_*, SESSION_CAP_DAY, PR_PREVIEW, UID_HMAC_KEY/RESEND secret refs `latest`, template revision/name). Same hazard that broke the eval revisions, so not applied.

### Remaining drift (read-only, -lock=false)
- Full staging: 8 add / 5 change / 17 destroy. Full prod: 11 add / 4 change / 4 destroy (prod plan used staging's pinned versions of 1; recheck before real use).

## I. Terraform Cloud Run ownership fix and staging resolver apply (2026-12-01)
- Fix merged: PR #161 (067550ad). Terraform ignores `template[0].containers[0].env` (plus image) on all Cloud Run services; deploys own env and secret refs after first create. `git_sha`/`llm_*` mirroring and `live-tfvars.py` removed. `PR_PREVIEW` is read nowhere (stale in live env only).
- Read-only plans after fix: staging 8/4/17, prod 11/2/4, eval No changes. No env/secret removals on any Cloud Run service (staging api: template revision/name drift only; worker ingress ALL -> INTERNAL_ONLY).
- Staging targeted apply (resolver + 55 required moved targets, secret versions all 1): 6 added, 3 changed, 5 destroyed. Only IAM/role/WIF changes plus Cloud Run api (revision/name null, new revision 00116 Ready, env intact incl. AI_*, SESSION_CAP_DAY, UID_HMAC_KEY, RESEND_API_KEY) and worker (ingress internal-only, 00029 Ready).
- Verify: `github-resolver` attributeCondition lists prod-deploy-prod.yml on main and refs/tags/v; `release_resolver_wif` bound to prod-deploy-prod.yml. api traffic stays on its pinned revision (Ready).
- Eval: Terraform now reports no changes; no apply needed. Traffic 100% on Ready revisions backend 00024 / worker 00026; failed 00025 / 00027 remain latest-created until the next eval-deploy ships a new revision.

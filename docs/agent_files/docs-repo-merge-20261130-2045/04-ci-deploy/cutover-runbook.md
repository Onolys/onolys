# Task 5 cutover runbook (deferred live steps)

Run after the Terraform commit is on the PR, BEFORE the first merged `eval-deploy`. Use `/root/google-cloud-sdk/bin/gcloud`.
Order: 0 -> 1 -> 2 -> 3. Step 1 and 2 must precede merge-triggered deploy (WIF auth fails otherwise).

## 0. Live data (before the first merged eval deploy) - DONE 2026-12-01 (see cutover-evidence.md)
Commands and rationale: 03-config-endpoint/TASKS.md Task 5. Checklist:
- Runs backfill: every `eval_runs` doc has `endpoint`.
- Deploy `eval/firestore.indexes.json`; wait until composite index (endpoint ASC, created_at DESC) is READY:
  `/root/google-cloud-sdk/bin/gcloud firestore indexes composite list --project onolys-eval`
- Re-upload manifests with `endpoint` (`eval upload <id>`).
- Delete `gs://onolys-eval-datasets/datasets/midas-es/` and `datasets/phac-fr/` (owner decision: non-English dropped).

## Read-only findings (2026-12-01)
- `eval-*.yml` reads: EVAL_GCP_PROJECT, EVAL_WIF_PROVIDER, EVAL_DEPLOYER_SA, EVAL_HOSTING_SITE, EVAL_VITE_FIREBASE_{API_KEY,AUTH_DOMAIN,APP_ID}, GCP_REGION (optional).
- All EVAL_* exist on Onolys/onolys. GCP_REGION absent (fallback us-central1). No action needed.
- Environment `eval` absent (only copilot, production, staging).
- Unprefixed `WIF_PROVIDER` is prod's; eval workflows do not read it.
- Plans (read-only, -lock=false) clean: eval = 1 provider condition in-place + 1 deployer_wif IAM member replace. Staging = resolver provider condition in-place + release_resolver_wif replace; plus unrelated api Cloud Run drift (`revision`/`name` -> null, noise).

## 1. Eval WIF (project onolys-eval) - APPLIED 2026-12-01, WIF verified; Cloud Run revisions failed to start (SERVICE_URL), old revisions serving, next eval-deploy fixes (see cutover-evidence.md H). Script path is now `python3 onolys/infra/scripts/live-tfvars.py eval`; `TF_VAR_secret_versions` is required.
```sh
cd eval/infra/isolated-environment
cp examples/backend-eval.hcl.example backend-eval.hcl
cp examples/environment-eval.tfvars.example environment-eval.tfvars   # github_repository already Onolys/onolys
terraform init -input=false -backend-config=backend-eval.hcl
python3 ../scripts/live-tfvars.py        # writes live.tfvars (GIT_SHA)
terraform plan  -var-file=environment-eval.tfvars -var-file=live.tfvars   # expect 1 add, 1 change, 1 destroy
# plan must parse the extract('{file}@') mapping (workflow_file attribute); a parse error here blocks apply
terraform apply -var-file=environment-eval.tfvars -var-file=live.tfvars
```
Verify:
```sh
gcloud iam workload-identity-pools providers describe github --workload-identity-pool=github --location=global --project=onolys-eval --format='value(attributeCondition)'
# expect: assertion.repository=='Onolys/onolys' && assertion.ref=='refs/heads/main' && assertion.workflow_ref=='Onolys/onolys/.github/workflows/eval-deploy.yml@refs/heads/main'
gcloud iam service-accounts get-iam-policy deployer-eval@onolys-eval.iam.gserviceaccount.com --project=onolys-eval | grep -E 'attribute.(repository|workflow_file)'
# expect: .../attribute.repository/Onolys/onolys and .../attribute.workflow_file/eval-deploy.yml (old Onolys/onolys-eval gone; PRD: no back-compat)
# only eval-deploy.yml on main may impersonate deployer-eval; other workflows (eval-ci) get no GCP auth
```

## 2. Resolver WIF (project onolys-staging; renamed workflow file) - APPLIED 2026-12-01 after PR #161 (Terraform no longer touches Cloud Run env); see cutover-evidence.md I. The targeted plan/apply also needs all moved-resource targets (Terraform prints them).
Staging plan also shows unrelated api service drift; target only the resolver resources.
```sh
cd onolys/infra
./tf.sh staging init
./tf.sh staging plan -target='google_iam_workload_identity_pool_provider.github_resolver[0]' -target='google_service_account_iam_member.release_resolver_wif[0]'
./tf.sh staging apply -target='google_iam_workload_identity_pool_provider.github_resolver[0]' -target='google_service_account_iam_member.release_resolver_wif[0]'
```
Verify:
```sh
gcloud iam workload-identity-pools providers describe github-resolver --workload-identity-pool=github-resolver --location=global --project=onolys-staging --format='value(attributeCondition)'
# expect prod-deploy-prod.yml in both branches
```
Prod root has no resolver (resolver_enabled = !is_prod); nothing to apply there.

## 3. GitHub environment `eval` (main only) - DONE 2026-12-01
```sh
gh api -X PUT repos/Onolys/onolys/environments/eval \
  -F 'deployment_branch_policy[protected_branches]=false' \
  -F 'deployment_branch_policy[custom_branch_policies]=true'
gh api -X POST repos/Onolys/onolys/environments/eval/deployment-branch-policies \
  -f name=main -f type=branch
gh api repos/Onolys/onolys/environments/eval/deployment-branch-policies   # expect only main
```
Do not touch required checks or rulesets.

## 4. Vars - DONE 2026-12-01 (GCP_REGION=us-central1)
All EVAL_* present. Optional (default us-central1 applies if skipped):
```sh
gh variable set GCP_REGION -R Onolys/onolys --body us-central1
```

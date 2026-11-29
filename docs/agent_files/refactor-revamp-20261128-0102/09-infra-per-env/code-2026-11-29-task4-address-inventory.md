---
status: done
summary: Offline source inventory and exact address mapping for one root, preserving distinct prod/staging state, IAM, WIF and resource values; live state and plan gates remain outstanding.
date: 2026-11-29
---
# Task 4 — Source inventory and address mapping

Scope: 09 / Task 4 (R2, R3), branch `refactor/revamp`, source snapshot `d9dd49d6` (Task 3). This is an implementation handover, not proof of live state. Only this task log changes. No state, ADC, backend, provider, cloud, deployment, Kane CLI, tag, push, PR, branch or worktree action occurred. `git diff d9dd49d6 -- infra` was empty when inspected. Task 3 evidence: `code-2026-11-29-0321-task3.md`. No state list was available within this offline authorization.

## Binding decisions and notation

One `infra/` root with partial `backend "gcs" {}`; two states remain distinct. Exact existing prod backend is `bucket = "onolys-tfstate"`, `prefix = "infra"` (`infra/versions.tf`); staging is `bucket = "onolys-staging-tfstate"`, `prefix = "environment"` (`infra/isolated-environment/examples/backend-staging.hcl.example`). Neither resource identities nor backend prefixes are renamed. Versions remain Terraform `~> 1.9.8`, google and google-beta `~> 6.50`; both providers retain project/region, `user_project_override = true`, `billing_project = var.project`.

Tables use addresses relative to their old root. A cell `same` means the target address is unchanged, with no moved block. `—` means absent. Each explicit `old → new` is one required moved block, except data moves, which are optional cache-address moves. `{api,worker,voice}` and other enumerated key sets mean every exact key listed, not a wildcard Terraform address. One central production flag gates all production-only resources; staging Firebase initialization uses the inverse. Per-env differences are values, preserving permissions, metadata and punctuation; no IAM convergence. Preserve existing preview gate and keys.

## Complete root address table

| Prod source address | Staging source address | Unified target address | Gate / values / moved block |
|---|---|---|---|
| `module.prod` | `module.environment` | `module.environment` | Both; prod `module.prod → module.environment`, including every descendant below. |
| `google_project_service.api[service]` | same | same | Exact per-env API sets below; no key changes. |
| `google_artifact_registry_repository.onolys` | same | same | Both; preserve per-env description. |
| `google_firebase_hosting_site.app` | `google_firebase_hosting_site.this` | `google_firebase_hosting_site.this` | Both; prod `.app → .this`; preserve site ids. |
| — | `google_firebase_project.this` | `google_firebase_project.this[0]` | Staging only; `.this → .this[0]`. |
| `google_identity_platform_config.default` | `google_identity_platform_config.this[0]` | `google_identity_platform_config.this` | Both unconditional; prod `.default → .this`; staging `.this[0] → .this`. |
| `google_firebase_web_app.app` | `google_firebase_web_app.this[0]` | `google_firebase_web_app.this` | Both unconditional; prod `.app → .this`; staging `.this[0] → .this`. |
| `data.google_firebase_web_app_config.app` | `data.google_firebase_web_app_config.this[0]` | `data.google_firebase_web_app_config.this` | Both unconditional; optional moves `.app → .this` and `.this[0] → .this`; re-read is not resource recreation. |
| `terraform_data.identity_policy` | — | `terraform_data.identity_policy` | Unconditional; prod same (hash-trigger replace expected in Task 6), staging add. Pass actual project and callback explicitly. |
| — | `terraform_data.state_identity` | removed | Staging-only expected local state-resource retirement; no move/replacement in prod. Existing prevent_destroy must be accounted for when retiring; never restore this guard in unified root. |
| `google_iam_workload_identity_pool.github` | same | same | Both; pool id/display name unchanged. |
| `google_iam_workload_identity_pool_provider.github` | same | same | Both; preserve exact per-env condition, mappings and optional display name. |
| `google_service_account.deployer_prod` | `google_service_account.deployer` | `google_service_account.deployer` | Both; prod `.deployer_prod → .deployer`; preserve account id and display name. |
| `google_service_account_iam_member.deployer_prod_wif` | `google_service_account_iam_member.deployer_wif` | `google_service_account_iam_member.deployer_wif` | Both; prod `.deployer_prod_wif → .deployer_wif`; prod production principal, stage repository principal. |
| `google_cloud_run_v2_service_iam_member.deployer_prod_developer[k]` | `google_cloud_run_v2_service_iam_member.deployer[k]` | `google_cloud_run_v2_service_iam_member.deployer[k]` | Both; move whole prod resource `.deployer_prod_developer → .deployer`, retaining exact keys `api`, `worker`, `voice`; role `roles/run.developer`. |
| `google_service_account_iam_member.deployer_prod_runtime_user[k]` | `google_service_account_iam_member.deployer_runtime[k]` | `google_service_account_iam_member.deployer_runtime[k]` | Both; move whole prod resource `.deployer_prod_runtime_user → .deployer_runtime`, exact keys `api`, `worker`, `voice`; role `roles/iam.serviceAccountUser`. |
| `google_artifact_registry_repository_iam_member.deployer_prod_reader` | `google_artifact_registry_repository_iam_member.writer` | `google_artifact_registry_repository_iam_member.deployer` | Both old addresses move to `.deployer`; prod role `roles/artifactregistry.reader`, stage `roles/artifactregistry.writer`. |
| `google_project_iam_custom_role.firebase_project_get` | same | same | Both; preserve title/description variants below. |
| `google_project_iam_member.deployer_prod_firebase_project_get` | `google_project_iam_member.deployer_firebase_project_get` | `google_project_iam_member.deployer_firebase_project_get` | Both; prod old → target; role references unchanged custom-role identity. |
| `google_project_iam_member.deployer_prod_usage` | `google_project_iam_member.deployer["roles/serviceusage.serviceUsageConsumer"]` | `google_project_iam_member.deployer["roles/serviceusage.serviceUsageConsumer"]` | Both; prod old → exact keyed target. |
| `google_project_iam_member.deployer_prod_hosting` | `google_project_iam_member.deployer["roles/firebasehosting.admin"]` | `google_project_iam_member.deployer["roles/firebasehosting.admin"]` | Both; prod old → exact keyed target. |
| `google_project_iam_member.deployer_prod_rules_admin` | `google_project_iam_member.deployer["roles/firebaserules.admin"]` | `google_project_iam_member.deployer["roles/firebaserules.admin"]` | Both; prod old → exact keyed target. |
| `google_project_iam_member.deployer_prod_index_admin` | `google_project_iam_member.deployer_indexes` | `google_project_iam_member.deployer_indexes` | Both; prod old → target; preserve condition title/description/quote style, stage database target changes under R6b only. |
| — | `data.google_project.this` | `data.google_project.this` | Both for known WIF pool-root construction; new prod data lookup, no managed-resource move. |
| — | `google_artifact_registry_repository_iam_member.reader[member]` | same | Staging exact three member keys below; prod empty set. |
| — | `google_cloud_run_v2_service_iam_member.provenance_reader[service:member]` | same | Staging exact three keys below; prod empty set. |
| `google_service_account.deployer_staging` | — | `google_service_account.deployer_staging[0]` | Prod flag only; old → `[0]`; retained legacy provenance resolver identity. |
| `google_service_account_iam_member.deployer_staging_wif` | — | `google_service_account_iam_member.deployer_staging_wif[0]` | Prod flag only; old → `[0]`; repository principal and workloadIdentityUser unchanged. |
| `google_project_iam_member.deployer_staging_usage` | — | `google_project_iam_member.deployer_staging_usage[0]` | Prod flag only; old → `[0]`; serviceUsageConsumer unchanged. |
| `google_firebase_hosting_custom_domain.app` | — | `google_firebase_hosting_custom_domain.app[0]` | Prod flag only; old → `[0]`; app.onolys.com, wait_dns_verification=false. |
| `google_monitoring_notification_channel.owner_email` | — | `google_monitoring_notification_channel.owner_email[0]` | Prod flag only; old → `[0]`; display_name `Onolys owner email`, type `email`, label email from preserved alert_email. |
| — | `google_service_account.pr_preview[0]` | same | Existing preview gate; no move. |
| — | `google_iam_workload_identity_pool.github_pr[0]` | same | Existing preview gate; no move. |
| — | `google_iam_workload_identity_pool_provider.github_pr[0]` | same | Existing preview gate; no move. |
| — | `google_service_account_iam_member.pr_preview_wif[0]` | same | Existing preview gate; no move. |
| — | `google_cloud_run_v2_service_iam_member.pr_preview_api[0]` | same | Existing preview gate; no move. |
| — | `google_service_account_iam_member.pr_preview_runtime[0]` | same | Existing preview gate; no move. |
| — | `google_artifact_registry_repository_iam_member.pr_preview_writer[0]` | same | Existing preview gate; no move. |
| — | `google_project_iam_member.pr_preview_firebase_project_get[0]` | same | Existing preview gate; no move. |
| — | `google_project_iam_member.pr_preview["roles/serviceusage.serviceUsageConsumer"]` | same | Existing preview gate; no move. |
| — | `google_project_iam_member.pr_preview["roles/firebasehosting.admin"]` | same | Existing preview gate; no move. |

Prod existing `removed { from = google_secret_manager_secret.provider; lifecycle { destroy = false } }` and equivalent `google_billing_budget.monthly` block remain state-only retirement instructions until authorized state checks prove both absent. They are not module secret shells or new managed resources; no destroy/import or cross-state transfer. In staging these from-addresses are absent. Task 12 removes the temporary blocks after evidence. The old domains list and `app_staging_site_id` remain prod-only inputs until the separate authorized dry-run proves no PATCH needed.

## Complete child-module inventory and moves

All rows below exist in the shared child source after Task 3. Prefix old prod addresses with `module.prod.`, staging with `module.environment.`, new addresses with `module.environment.`. All retain module-relative addresses except the eight historical `[0]` instances listed separately. The root move alone carries unchanged descendants. Gates and exact key sets are preserved. No eval-tool resource returns.

| Module-relative resource/data address | Unified relative target | Existing gate / keys / change |
|---|---|---|
| `google_logging_metric.api_5xx` | same | unconditional; preserve existing configuration |
| `google_monitoring_alert_policy.failed` | same | count = alerts_enabled ? 1 : 0; prod `[0]`, staging absent |
| `google_monitoring_alert_policy.api_5xx` | same | count = alerts_enabled ? 1 : 0; prod `[0]`, staging absent |
| `data.google_project.this` | same | unconditional; preserve existing configuration |
| `google_firestore_database.db` | same | unconditional; R6b staging name replacement; preserve delete protection (see risk) |
| `google_storage_bucket.audio` | same | unconditional; preserve existing configuration |
| `google_cloud_tasks_queue.steps` | same | unconditional; preserve existing configuration |
| `google_cloud_scheduler_job.sweep` | same | unconditional; preserve existing configuration |
| `google_service_account.api` | same | unconditional; preserve existing configuration |
| `google_service_account.worker` | same | unconditional; preserve existing configuration |
| `google_service_account.tasks_invoker` | same | unconditional; preserve existing configuration |
| `google_project_iam_member.datastore_user` | same | for_each keys `api`, `worker`; database IAM condition target changes only staging under R6b |
| `google_storage_bucket_iam_member.object_admin` | same | for_each keys `api`, `worker` |
| `google_cloud_tasks_queue_iam_member.enqueuer` | same | for_each keys `api`, `worker` |
| `google_service_account_iam_member.tasks_invoker_user` | same | for_each keys `api`, `worker` |
| `google_service_account_iam_member.api_self_token_creator` | same | unconditional; preserve existing configuration |
| `google_project_iam_member.api_firebaseauth_admin` | same | count = resend_secret_wired ? 1 : 0; remains `[0]` when enabled |
| `google_project_iam_custom_role.worker_auth_email` | same | count = resend_secret_wired ? 1 : 0; remains `[0]` when enabled |
| `google_project_iam_member.worker_auth_email` | same | count = resend_secret_wired ? 1 : 0; remains `[0]` when enabled |
| `google_firestore_field.email_rate_ttl` | removed | R6c removes TTL policy in both; expected destroy, no target/move |
| `google_firestore_field.session_status_ttl` | same | unconditional; staging database reference changes under R6b |
| `google_project_iam_member.worker_speech_client` | same | unconditional; preserve existing configuration |
| `google_project_service_identity.speech` | same | unconditional; preserve existing configuration |
| `google_storage_bucket_iam_member.stt_agent_viewer` | same | unconditional; preserve existing configuration |
| `google_secret_manager_secret.uid_hmac` | same | unconditional; preserve existing configuration |
| `google_secret_manager_secret.provider` | same | for_each merge(llm_secrets, stt_secrets): exact base map below |
| `google_secret_manager_secret.resend` | same | unconditional; preserve existing configuration |
| `google_secret_manager_secret_iam_member.resend_api` | same | unconditional; preserve existing configuration |
| `google_secret_manager_secret_iam_member.resend_worker` | same | count = resend_secret_wired ? 1 : 0; remains `[0]` when enabled |
| `google_secret_manager_secret_iam_member.hmac` | same | for_each keys `api`, `worker` |
| `google_secret_manager_secret_iam_member.worker_provider` | same | same provider env-var keys as provider shells |
| `google_cloud_run_v2_service.api` | same | unconditional; preserve existing configuration |
| `google_cloud_run_v2_service.worker` | same | unconditional; preserve existing configuration |
| `google_cloud_run_v2_service_iam_member.api_public` | same | unconditional; preserve existing configuration |
| `google_cloud_run_v2_service_iam_member.worker_tasks_invoker` | same | unconditional; preserve existing configuration |
| `google_service_account.voice` | same | unconditional; preserve existing configuration |
| `google_project_iam_member.voice_aiplatform_user` | same | unconditional; preserve existing configuration |
| `google_project_iam_member.voice_datastore_user` | same | unconditional after Task 3; staging IAM database condition changes under R6b |
| `google_secret_manager_secret_iam_member.voice_hmac` | same | unconditional; preserve existing configuration |
| `google_cloud_run_v2_service.voice` | same | unconditional; preserve existing configuration |
| `google_cloud_run_v2_service_iam_member.voice_public` | same | unconditional; preserve existing configuration |

Required child-module moved blocks (placed inside `infra/modules/environment/`, composing with `module.prod → module.environment`):

| Historical module-relative state address | New module-relative address |
|---|---|
| `google_cloud_run_v2_service.api[0]` | `google_cloud_run_v2_service.api` |
| `google_cloud_run_v2_service_iam_member.api_public[0]` | `google_cloud_run_v2_service_iam_member.api_public` |
| `google_service_account.voice[0]` | `google_service_account.voice` |
| `google_project_iam_member.voice_aiplatform_user[0]` | `google_project_iam_member.voice_aiplatform_user` |
| `google_project_iam_member.voice_datastore_user[0]` | `google_project_iam_member.voice_datastore_user` |
| `google_secret_manager_secret_iam_member.voice_hmac[0]` | `google_secret_manager_secret_iam_member.voice_hmac` |
| `google_cloud_run_v2_service.voice[0]` | `google_cloud_run_v2_service.voice` |
| `google_cloud_run_v2_service_iam_member.voice_public[0]` | `google_cloud_run_v2_service_iam_member.voice_public` |

Task 3 removed the opposite singleton-to-counted moves because their destinations no longer exist. Historical live state may still contain `[0]`; source singleton declarations do not prove its address has already moved. These eight reverse moves are all required, even though the current source is already singleton.

## Exact environment values to carry into tfvars

Values below are the actual source defaults/caller arguments/example values, not an assertion about deployed drift. Preserve all existing operator overrides separately; no real tfvars, backend state, deployed git SHA or live LLM value was read. Do not invent live values. Prod's old map-shaped `git_sha["prod"]` and `resend_secret_wired["prod"]` become equivalent scalar env values, preserving actual overrides.

| Setting | Prod | Staging |
|---|---|---|
| environment / project / region | `prod` / `onolys` / `us-central1` | `staging` / `onolys-staging` / `us-central1` (root default) |
| hosting site | `onolys-app` (`app_site_id`) | `onolys-staging-app` (`hosting_site_id`) |
| registry id / format / description | `onolys` / `DOCKER` / `Onolys api/worker images` | `onolys` / `DOCKER` / `Onolys staging images` |
| audio bucket | `onolys-audio-prod` (module fallback) | `onolys-staging-audio` (explicit example) |
| auth issuer | own project (`null` fallback) | explicit `onolys-staging`; manage_identity=true in staging example; both roots actually manage own identity |
| app_base_url | `https://app.onolys.com` | `https://onolys-staging-app.web.app` |
| cors_origins, including bucket/voice values | `["https://app.onolys.com"]` | `["https://onolys-staging-app.web.app", "http://localhost:5173"]` |
| database baseline → target | `(default)` → `(default)` | `staging` → `(default)` (R6b) |
| database protection | `true`: ENABLED / ABANDON | `true`: ENABLED / ABANDON (not unprotected) |
| worker concurrency / max instances | `2` / `3` (operator-configurable) | `2` / `3` (caller constants) |
| api min / max instances | `1` / `10` | `0` / `3` (module default max) |
| alerts / channel ids | true / existing owner_email channel id | false / `[]` |
| alert_email (prod-only channel) | `tejitpabari99@gmail.com` default, preserve operator override | no channel |
| default_preset / eval_cap_day / ai_cap_day | `default` / `10` / `5` | `default` / `10` / `5` |
| git_sha baseline | map prod=`unset`, reduce to scalar preserving live value | scalar `unset`, preserve live value |
| llm_provider / llm_model / llm_effort baseline | `""` / `""` / `""` | `null` / `null` / `null` |
| resend_secret_wired baseline | map prod=false → scalar false, preserve override | false (example); root validation requires app_base_url and local auth when enabled |
| placeholder_image | module default `us-docker.pkg.dev/cloudrun/container/hello` | same root default, preserve override |
| github_repository | `Onolys/onolys` | `Onolys/onolys` |
| deployer SA account / display name | `deployer-prod` / `Onolys GitHub deployer (prod)` | `deployer-staging` / `Onolys staging deployer` |
| registry deployer IAM role | `roles/artifactregistry.reader` | `roles/artifactregistry.writer` |
| Firebase project-get role id / permissions | `firebaseProjectGet` / `["firebase.projects.get"]` | same |
| Firebase project-get role title / description | `Firebase project get (deployers)` / `Read the Firebase project; required by firebase-tools deploy.` | `Firebase project get (deployer)` / omitted (retain absence) |
| WIF pool id / display name | `github` / `GitHub Actions` | same |
| WIF provider id / display name | `github` / `GitHub OIDC` | `github` / omitted (retain absence) |
| enable_pr_previews | false / absent | true (example), existing combined staging gate |
| identity web-app display name / deletion_policy | `onolys-app` / `DELETE` | `onolys-staging` / `DELETE` |
| identity_policy callback | `https://app.onolys.com/auth/action` | `https://onolys-staging-app.web.app/auth/action` (planned addition) |

`llm_* = ""` is materially different from `null`: the shared module emits env entries for every non-null value. Do not normalize prod empty strings to staging nulls. Existing deployed values belong in ignored `infra/<env>/live.tfvars` and need authorized observation later.

Exact provider-secret map in both defaults: `GEMINI_API_KEY = "gemini-api-key"`, `ANTHROPIC_API_KEY = "anthropic-api-key"`, `OPENAI_API_KEY = "openai-api-key"`; `stt_secrets = {}`. All actual map overrides must survive. Shell ids remain `<base>-<env>`; uid/resend secret ids remain `uid-hmac-key-<env>` and `resend-api-key-<env>`. There are no secret versions in this Terraform. No API/voice provider-key grants are added. Keep product `eval_cap_day`; root `prod_engine="miti"` has no caller/reference outside declaration and requires no compatibility input.

Unchanged shared defaults (neither root overrides): `voice_max_instances=3`, `ai_max_seconds=600`, `ai_warn_seconds=480`, `ai_min_seconds=300`, `ai_tolerance_seconds=30`, `ai_mismatch_min_seconds=60`, `ai_mismatch_pct=15`, `ai_abandon_count_seconds=30`, `ai_reconnect_seconds=60`, `ai_mic_gate=false`, `email_from="Onolys <no-reply@onolys.com>"`. Keep runtime `ENV=<env>`, image paths `ROUTES_FILE=config/<env>/routes.yaml` and `VOICE_PROVIDERS_FILE=config/<env>/voice_providers.yaml`; remove only the database env entries under R6b. Cloud Run image/revision/CI-label ignore_changes and current resources/cpu_idle/timeouts remain unchanged. Queue dispatch concurrency stays `2*3=6`, dispatch/sec=5, attempts=2; scheduler `*/15 * * * *`, UTC, attempt_deadline=180s. Bucket keeps force_destroy=false, uniform access, public prevention, soft-delete=0, one-day uploads lifecycle and existing CORS.

### API keys (exact for_each state keys)

Both enable: `serviceusage.googleapis.com`, `cloudresourcemanager.googleapis.com`, `iam.googleapis.com`, `iamcredentials.googleapis.com`, `sts.googleapis.com`, `run.googleapis.com`, `artifactregistry.googleapis.com`, `firestore.googleapis.com`, `cloudtasks.googleapis.com`, `cloudscheduler.googleapis.com`, `secretmanager.googleapis.com`, `identitytoolkit.googleapis.com`, `firebase.googleapis.com`, `firebasehosting.googleapis.com`, `firebaserules.googleapis.com`, `speech.googleapis.com`, `aiplatform.googleapis.com`, `logging.googleapis.com`, `monitoring.googleapis.com`.

Prod additionally enables exactly `storage.googleapis.com`, `cloudbilling.googleapis.com`, `billingbudgets.googleapis.com`, `policytroubleshooter.googleapis.com`. Staging additionally enables exactly `generativelanguage.googleapis.com`. All use `disable_on_destroy=false`; do not union the lists or disable APIs as a cleanup.

### WIF conditions and mappings (literal source text)

Prod condition: `assertion.repository=='${var.github_repository}'`.
Staging condition: `assertion.repository=='${var.github_repository}' && assertion.ref=='refs/heads/main'`.

Both mappings: `google.subject = assertion.sub`, `attribute.repository = assertion.repository`, `attribute.ref = assertion.ref`. Prod alone also has `attribute.environment = assertion.environment`, `attribute.workflow_ref = assertion.job_workflow_ref`, `attribute.repository_owner = assertion.repository_owner`. Issuer stays `https://token.actions.githubusercontent.com`.

Prod deployer member suffix is exactly `/attribute.environment/production`; staging is `/attribute.repository/${var.github_repository}`. Both use `principalSet://iam.googleapis.com/projects/<actual project number>/locations/global/workloadIdentityPools/github` as prefix and `roles/iam.workloadIdentityUser`. Building that same prefix from `data.google_project.this.number` is a textual expression change, not permission widening. Legacy prod `deployer_staging[0]` retains repository-suffix binding, account id `deployer-staging`, display name `Onolys GitHub deployer (staging + PR previews)`, and only its existing serviceUsageConsumer grant in this prod project. Do not substitute staging's main-only provider for this tag-capable resolver.

### Cross-project exact keyed grants

Staging `reader` uses each complete member string as its for_each key/value, role `roles/artifactregistry.reader` on staging repository:

- `serviceAccount:deployer-staging@onolys.iam.gserviceaccount.com`
- `serviceAccount:deployer-prod@onolys.iam.gserviceaccount.com`
- `serviceAccount:service-1054076260967@serverless-robot-prod.iam.gserviceaccount.com`

Staging `cloud_run_reader_members` is exactly `["serviceAccount:deployer-staging@onolys.iam.gserviceaccount.com"]`. `provenance_reader` has role `roles/run.viewer` and exact keys `api:serviceAccount:deployer-staging@onolys.iam.gserviceaccount.com`, `worker:serviceAccount:deployer-staging@onolys.iam.gserviceaccount.com`, `voice:serviceAccount:deployer-staging@onolys.iam.gserviceaccount.com`; names point to the corresponding staging services. Prod reader sets are empty. No grants are broadened to project level.

### Existing preview scope (all addresses and gates retained)

Gate is `var.enable_pr_previews && var.environment == "staging"`; all counted rows remain `[0]`, role rows remain keyed by `roles/serviceusage.serviceUsageConsumer` and `roles/firebasehosting.admin`. SA account id `pr-preview-staging`, display name `Onolys staging PR preview`; pool and provider ids `github-pr`, both display name `GitHub PR previews`. Provider condition exactly `assertion.repository == '${var.github_repository}' && assertion.event_name == 'pull_request'`; mappings exactly subject/repository/event_name/ref to matching assertion fields. Same OIDC issuer as above. It remains a separate pool. WIF principal suffix is repository on that preview pool, role workloadIdentityUser. Scope remains staging API run.developer + API runtime actAs only, staging repo writer, existing Firebase custom-role member, Hosting admin and service usage. No worker/voice/Firestore-rules/index grants.

### Identity and IAM condition preservation

Prod authorized domains, in order: `localhost`, `onolys.firebaseapp.com`, `onolys.web.app`, `app.onolys.com`, `onolys-app.web.app` (distinct). Staging: `localhost`, `onolys-staging.firebaseapp.com`, `onolys-staging.web.app`, `onolys-staging-app.web.app`. Prod ignores authorized_domains changes; staging currently does not. Parent architecture resolves the unified declaration to the existing prod `lifecycle { ignore_changes = [authorized_domains] }` for both states. Initial creation still receives each exact per-env baseline list. The new staging identity provisioner explicitly manages additions while preserving preview domains; Terraform must no longer overwrite staging’s list. This is an explicit staging ownership change, not a measured live no-op. Both set allow_duplicate_emails=false, email enabled/password_required=true, phone disabled, multi_tenant.allow_tenants=false. Prod additionally has client.permissions disabled_user_signup=false and disabled_user_deletion=false plus mfa.state=DISABLED; staging omits these blocks. Preserve those precise defaults; do not manufacture a client/MFA convergence.

Prod retired domains, until checked and retired separately: `onolys-app-staging.web.app`, `eval.onolys.com`, `onolys-eval-staging.web.app`, `onolys-eval-app.web.app`, `admin.onolys.com`, `onolys-admin.web.app`, `onolys-admin-staging.web.app`. Staging removes none by default. Both provisioners must use actual project + explicit callback. The current script hardcodes `PROJECT="onolys"`, BASE GET/PATCH URL, x-goog-user-project and default protected_domains/sync_domains/main_with project, so merely adding the provisioner to staging would patch prod. Task 6 must thread project through GET, PATCH, quota header, domain-protection defaults and all CLI paths, and test staging targeting; callback flag already exists. Preserve policy min length 8, ENFORCE, improved-email privacy, explicit removal-only domain rules and current immutable-callback handling. No live script execution is authorized now.

Prod deployer_indexes: title `firestore-prod-only`; description `Only the (default) database`; expression source `"resource.name.startsWith(\"${module.prod.firestore_db_resource}\")"` (double quotes inside IAM expression). New module name changes expression interpolation only; actual prod expression stays identical.

Staging deployer_indexes: title `environment-database-only`; description `Only this isolated environment database`; expression source `"resource.name.startsWith('${module.environment.firestore_db_resource}')"` (single quotes inside IAM expression). R6b deliberately changes target from `projects/onolys-staging/databases/staging` to `projects/onolys-staging/databases/(default)`; this is a live condition transition, not a no-op/move or IAM convergence. Keep title, description and quote style. Shared runtime `datastore_user["api"]`, `["worker"]` and `voice_datastore_user` likewise retain their own title `firestore-staging-only` and double-quoted equality style, with description changing `Only the staging database` → `Only the (default) database` and target changing under R6b. Prod corresponding runtime conditions stay identical. Task 10 must explicitly account for all of these staging condition updates.

## Output readers and unified export handover

Repository search of `.github/`, `scripts/`, infra README and tracked source found no automated `terraform output` invocation. Deployment reads GitHub vars and Cloud Run APIs, with comments/error messages naming outputs as provisioning interfaces. Preserve reader-used names or map explicitly in the permitted unified outputs/infra README, without duplicate compatibility outputs/shims. Existing general docs remain frozen.

| Existing export | Observed reader / use | Unified export handover |
|---|---|---|
| `wif_provider` (both roots) | `_deploy-cloudrun.yml` comment; GitHub WIF_PROVIDER / staging-specific workflow inputs | Keep `wif_provider`, preserving per-env provider identity. |
| prod `deployer_prod_email`, staging `deployer_email` | `_deploy-cloudrun.yml` comment names prod export for DEPLOYER_PROD_SA; staging workflows use configured staging SA | Canonical `deployer_email`; README explicitly maps old prod name to `deployer_email` → DEPLOYER_PROD_SA and stage → its staging deployer variable. |
| prod `deployer_staging_email` | `_deploy-cloudrun.yml` comment fallback DEPLOYER_STAGING_SA; prod resolve uses legacy prod-project staging identity | Keep `deployer_staging_email` prod-only/null staging; do not alias to stage's own deployer. |
| prod `web_env_prod`, staging `web_env` | deploy-prod.yml comment names web_env_prod → PROD_VITE_FIREBASE_*; deploy-staging/pr-preview + release_target.py use STAGING_ISOLATED_VITE_* GitHub vars | Canonical `web_env`; README maps old prod export to same PROD_VITE_* vars, stage to STAGING_ISOLATED_VITE_*; remove database key under R6b. Preserve public Firebase values; include prod VITE_VOICE_URL semantics or explicitly map to voice_url conversion. |
| `pr_preview_wif_provider`, `pr_preview_service_account` | release_target.py error and pr-preview.yml comments name both; STAGING_PREVIEW_WIF_PROVIDER / STAGING_PREVIEW_SA | Keep both names and null when gate off. |
| prod `voice_url_prod`, staging `voice_url` | no direct output reader; deploy-staging uses Cloud Run describe, pr-preview reads API VOICE_URL | Canonical `voice_url`; README map old prod name; https value, browser wss conversion unchanged. |
| `required_dns_updates`, `custom_domain_status` | operator-facing existing outputs; no automated reader | Preserve both names; prod-only domain-derived values, empty staging. |
| staging `project`, `region`, `auth_project`, `hosting_site_id`, `artifact_registry_repository`, `image_repository`, `audio_bucket`, `api_service_name`, `worker_service_name`, `voice_service_name`, `api_url`, `worker_url`, `firebase_web_config` | no direct automated Terraform-output reader found | Retain useful unified names and exact per-env values; firebase_web_config unconditional local-identity config. |
| root/module `database_id`, module `firestore_db_resource` | root web_env/database output and root IAM/module internal references | database setting/export retired with R6b; keep necessary internal fixed-default database-resource reference under a name consistent with acceptance scope. No compatibility output. |
| module `bucket_name`, `queue_name`, `queue_id`, `api_sa_email`, `worker_sa_email`, `tasks_invoker_sa_email`, `stt_service_agent_email`, `api_url`, `worker_url`, `api_service_name`, `worker_service_name`, `voice_url`, `voice_service_name`, `voice_sa_email` | root module/IAM/output consumers (queue and some identity outputs currently no root reader) | Preserve values and all needed root references; no root resource address migration for outputs. |

## Offline contradictions and post-merge gates

1. **R6b deletion is not established by replacement.** Both actual callers set delete_protection=true and the module maps this to DELETE_PROTECTION_ENABLED plus deletion_policy=ABANDON. Staging is protected today despite the module variable comment only mentioning prod. Replacing its Terraform resource could leave the old named database abandoned rather than deleted. The post-merge execution design/plan must explicitly show how the authorized named-database retirement handles existing protection/ABANDON and proves its absence, while retaining protection on the new `(default)` DB. No invented backup/export/migration step; owner authorized data discard. No cloud actions here.
2. **R6b also changes IAM**, including root staging index-admin condition and three runtime database grants, and the remaining session_status TTL database reference; these are expected explicit transitions. The PRD's generic “any other google_* change: stop” must not hide these or pretend address moves make them no-op. No `google_firestore_index` resources exist in the actual module/root source at this snapshot; indexes are Firebase CLI JSON, so do not invent Terraform index moves. email_rate_ttl removal is one TTL-policy destroy per env under R6c.
3. **Staging guard retirement is a real local state action**, not “no resource change at all”: state_identity currently exists in source and is prevent_destroy protected. It must disappear, without creating a corresponding prod resource.
4. **Identity lifecycle difference resolved by parent.** Terraform lifecycle ignore_changes is static, so the parent selected existing prod `ignore_changes=[authorized_domains]` for both states. Staging gains explicit script ownership of additions and preview-domain preservation; initial baseline values remain exact. Prod-only client/MFA block variants remain per-env values and staging retains its exact omitted defaults. This is a recorded architecture decision; no identity implementation or live measurement occurs here.
5. **No authoritative live tfvars/state inspection** took place. New committed tfvars may encode current source/example defaults but must not overwrite operator/live overrides. Plans must use actual git_sha/llm_* later. Moves are source-derived proposals until verified in each existing separate state.
6. **Scope timing:** manual prechecks, live plans, apply, named-database deletion, deploy, GitHub variable deletion and temporary-move removal remain later separately authorized post-merge work. A docs-only source inventory does not satisfy these gates. Frozen non-owned docs remain untouched.

## Validation

Documentation-only change: no implementation tests added/run. Checked all 97 root/shared-module resource/data declarations for inventory address coverage against `git show d9dd49d6:<path>` for both root sets and all shared module `.tf` files, historical eight-address handover, output-reader search, and `git diff --check`. No Terraform command ran. Exact-address rows cover every managed/data block in both old roots; every shared module managed/data declaration appears once above. TASKS.md is parent-owned and untouched.

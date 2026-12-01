# Assertions use mocked plans: no backend or real provider calls.
# Terraform 1.9 needs mocked child-only setup applies for computed SA emails.
# That child module has no provisioners; the unified root always uses command = plan.
# These explicit fixtures keep staging/prod regression scenarios independent of CLI inputs.
mock_provider "google" {
  mock_data "google_project" {
    defaults = { number = "904020682480" }
  }
}
mock_provider "google-beta" {}

variables {
  environment       = "staging"
  project           = "onolys-staging"
  region            = "us-central1"
  hosting_site_id   = "onolys-staging-app"
  audio_bucket_name = "onolys-staging-audio"
  auth_project      = "onolys-staging"
  app_base_url      = "https://onolys-staging-app.web.app"
  cors_origins = [
    "https://onolys-staging-app.web.app",
    "http://localhost:5173",
  ]
  apis = [
    "serviceusage.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "firestore.googleapis.com",
    "cloudtasks.googleapis.com",
    "cloudscheduler.googleapis.com",
    "secretmanager.googleapis.com",
    "identitytoolkit.googleapis.com",
    "firebase.googleapis.com",
    "firebasehosting.googleapis.com",
    "firebaserules.googleapis.com",
    "speech.googleapis.com",
    "aiplatform.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "generativelanguage.googleapis.com",
  ]
  registry_description             = "Onolys staging images"
  wif_attribute_condition          = "assertion.repository=='%s' && assertion.ref=='refs/heads/main'"
  wif_provider_display_name        = null
  deployer_display_name            = "Onolys staging deployer"
  deployer_wif_principal           = "attribute.repository/{repository}"
  deployer_registry_role           = "roles/artifactregistry.writer"
  firebase_project_get_title       = "Firebase project get (deployer)"
  firebase_project_get_description = null
  authorized_domains = [
    "localhost",
    "onolys-staging.firebaseapp.com",
    "onolys-staging.web.app",
    "onolys-staging-app.web.app",
  ]
  identity_client_defaults      = false
  firebase_web_app_display_name = "onolys-staging"
  worker_concurrency            = 2
  worker_max_instances          = 3
  api_min_instances             = 0
  api_max_instances             = 3
  alerts_enabled                = false
  enable_pr_previews            = false
  resend_secret_wired           = false
  git_sha                       = "unset"
  llm_provider                  = null
  llm_model                     = null
  llm_effort                    = null
  wif_attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.ref"        = "assertion.ref"
  }
  deployer_indexes_condition = {
    title       = "environment-database-only"
    description = "Only this isolated environment database"
    quote       = "'"
  }
  cloud_run_reader_members         = []
  artifact_registry_reader_members = []
  llm_secrets = {
    GEMINI_API_KEY    = "gemini-api-key"
    ANTHROPIC_API_KEY = "anthropic-api-key"
    OPENAI_API_KEY    = "openai-api-key"
  }
}

run "staging_project_isolation" {
  command = plan
  # Real 403 regression: Firebase project-get and rules deployment must be unconditional project grants.
  # Root role.name / SA email references are unknown in a fresh Terraform 1.9 plan.
  assert {
    condition     = google_project_iam_custom_role.firebase_project_get.project == var.project && google_project_iam_custom_role.firebase_project_get.role_id == "firebaseProjectGet" && toset(google_project_iam_custom_role.firebase_project_get.permissions) == toset(["firebase.projects.get"])
    error_message = "The Firebase custom role must contain exactly firebase.projects.get in this project."
  }
  assert {
    condition     = google_project_iam_member.deployer_firebase_project_get.project == var.project && length(google_project_iam_member.deployer_firebase_project_get.condition) == 0
    error_message = "The deployer must read its Firebase project unconditionally."
  }
  assert {
    condition     = google_project_iam_member.deployer["roles/firebaserules.admin"].project == var.project && google_project_iam_member.deployer["roles/firebaserules.admin"].role == "roles/firebaserules.admin" && length(google_project_iam_member.deployer["roles/firebaserules.admin"].condition) == 0
    error_message = "Rules deployment needs unconditional project access; resource-name conditions caused a real 403."
  }

  assert {
    condition     = output.project == "onolys-staging" && output.auth_project == "onolys-staging"
    error_message = "Staging runtime and default identity must use the staging project."
  }
  assert {
    condition     = output.audio_bucket == "onolys-staging-audio" && module.environment.firestore_db_resource == "projects/onolys-staging/databases/(default)"
    error_message = "Staging must own its unique bucket and use its project's default database."
  }
  assert {
    condition     = output.api_service_name == "onolys-api-staging" && output.worker_service_name == "onolys-worker-staging" && output.voice_service_name == "onolys-voice-staging"
    error_message = "Staging keeps the production-shaped API/worker/voice service topology."
  }
  assert {
    condition     = length(google_artifact_registry_repository_iam_member.reader) == 0
    error_message = "External image readers must be explicitly opted into."
  }
}

run "promotion_readers_are_explicit" {
  command = plan
  variables {
    artifact_registry_reader_members = [
      "serviceAccount:deployer-prod@onolys.iam.gserviceaccount.com",
      "serviceAccount:service-1054076260967@serverless-robot-prod.iam.gserviceaccount.com",
    ]
  }
  assert {
    condition     = length(google_cloud_run_v2_service_iam_member.provenance_reader) == 0
    error_message = "The staging resolver owns release provenance reads."
  }
  assert {
    condition = toset(keys(google_artifact_registry_repository_iam_member.reader)) == toset([
      "serviceAccount:deployer-prod@onolys.iam.gserviceaccount.com",
      "serviceAccount:service-1054076260967@serverless-robot-prod.iam.gserviceaccount.com",
    ])
    error_message = "Only the production deployer and Cloud Run service agent need external staging image access."
  }
}

run "reject_production_project" {
  command = plan
  variables {
    project = "onolys"
  }
  expect_failures = [var.project]
}

run "never_manage_external_identity" {
  command = plan
  variables {
    environment  = "staging"
    project      = "onolys-staging"
    auth_project = "onolys"
  }
  expect_failures = [var.auth_project]
}

run "previews_disabled_by_default" {
  command = plan
  assert {
    condition     = length(google_service_account.pr_preview) == 0 && length(google_iam_workload_identity_pool_provider.github_pr) == 0 && length(google_iam_workload_identity_pool.github_pr) == 0 && output.pr_preview_service_account == null && output.pr_preview_wif_provider == null
    error_message = "Preview identity must be opt-in."
  }
}

run "staging_previews_limited_identity" {
  command = plan
  variables {
    enable_pr_previews = true
  }
  assert {
    condition     = length(google_service_account.pr_preview) == 1 && google_service_account.pr_preview[0].account_id == "pr-preview-staging"
    error_message = "Enabled staging creates the dedicated preview service account."
  }
  assert {
    condition     = google_iam_workload_identity_pool_provider.github_pr[0].attribute_condition == "assertion.repository == 'Onolys/onolys' && assertion.event_name == 'pull_request'"
    error_message = "Preview provider must admit only same-repo pull_request events."
  }
  assert {
    condition     = google_iam_workload_identity_pool_provider.github.attribute_condition == "assertion.repository=='Onolys/onolys' && assertion.ref=='refs/heads/main'"
    error_message = "The deployer provider must stay main-only."
  }
  assert {
    condition     = google_cloud_run_v2_service_iam_member.pr_preview_api[0].name == "onolys-api-staging" && google_cloud_run_v2_service_iam_member.pr_preview_api[0].role == "roles/run.developer" && google_service_account_iam_member.pr_preview_runtime[0].role == "roles/iam.serviceAccountUser"
    error_message = "Run developer only on the api service; actAs only the api runtime SA."
  }
  assert {
    condition     = toset(keys(google_project_iam_member.pr_preview)) == toset(["roles/serviceusage.serviceUsageConsumer", "roles/firebasehosting.admin"])
    error_message = "Project-level preview roles are limited to Hosting and API usage."
  }
}

run "preview_and_deployer_identities_use_separate_pools" {
  command = plan
  variables {
    enable_pr_previews = true
  }
  assert {
    condition     = google_service_account_iam_member.deployer_wif.member == "principalSet://iam.googleapis.com/projects/904020682480/locations/global/workloadIdentityPools/github/attribute.repository/Onolys/onolys"
    error_message = "The deployer binding must match only the main-only pool."
  }
  assert {
    condition     = google_service_account_iam_member.pr_preview_wif[0].member == "principalSet://iam.googleapis.com/projects/904020682480/locations/global/workloadIdentityPools/github-pr/attribute.repository/Onolys/onolys"
    error_message = "The preview binding must match only the preview pool."
  }
  assert {
    condition     = google_iam_workload_identity_pool_provider.github.workload_identity_pool_id == "github" && google_iam_workload_identity_pool_provider.github_pr[0].workload_identity_pool_id == "github-pr"
    error_message = "A pool principalSet matches every provider in its pool: previews and the deployer must not share a pool."
  }
}

run "staging_has_no_custom_domain" {
  command = plan
  assert {
    condition     = length(google_identity_platform_config.this.client) == 0
    error_message = "Staging keeps open sign-up (no client permissions block)."
  }
  assert {
    condition     = length(google_firebase_hosting_custom_domain.app) == 0 && length(google_monitoring_notification_channel.owner_email) == 0 && length(google_firebase_project.this) == 1
    error_message = "Staging must initialize its Firebase project without prod's domain or notifications."
  }
}

run "production_project_and_deployer_isolation" {
  command = plan
  variables {
    environment       = "prod"
    project           = "onolys"
    region            = "us-central1"
    hosting_site_id   = "onolys-app"
    audio_bucket_name = "onolys-audio-prod"
    auth_project      = "onolys"
    app_base_url      = "https://app.onolys.com"
    custom_domain     = "app.onolys.com"
    cors_origins = [
      "https://app.onolys.com",
    ]
    apis = [
      "serviceusage.googleapis.com",
      "cloudresourcemanager.googleapis.com",
      "iam.googleapis.com",
      "iamcredentials.googleapis.com",
      "sts.googleapis.com",
      "run.googleapis.com",
      "artifactregistry.googleapis.com",
      "firestore.googleapis.com",
      "cloudtasks.googleapis.com",
      "cloudscheduler.googleapis.com",
      "secretmanager.googleapis.com",
      "identitytoolkit.googleapis.com",
      "firebase.googleapis.com",
      "firebasehosting.googleapis.com",
      "firebaserules.googleapis.com",
      "speech.googleapis.com",
      "aiplatform.googleapis.com",
      "logging.googleapis.com",
      "monitoring.googleapis.com",
      "storage.googleapis.com",
      "cloudbilling.googleapis.com",
      "billingbudgets.googleapis.com",
      "policytroubleshooter.googleapis.com",
    ]
    registry_description             = "Onolys api/worker images"
    wif_attribute_condition          = "assertion.repository=='%s'"
    wif_provider_display_name        = "GitHub OIDC"
    deployer_display_name            = "Onolys GitHub deployer (prod)"
    deployer_wif_principal           = "attribute.environment/production"
    deployer_registry_role           = "roles/artifactregistry.reader"
    firebase_project_get_title       = "Firebase project get (deployers)"
    firebase_project_get_description = "Read the Firebase project; required by firebase-tools deploy."
    authorized_domains = [
      "localhost",
      "onolys.firebaseapp.com",
      "onolys.web.app",
      "app.onolys.com",
      "onolys-app.web.app",
    ]
    identity_client_defaults      = true
    firebase_web_app_display_name = "onolys-app"
    worker_concurrency            = 2
    worker_max_instances          = 3
    api_min_instances             = 1
    api_max_instances             = 10
    alerts_enabled                = true
    resend_secret_wired           = false
    git_sha                       = "unset"
    llm_provider                  = ""
    llm_model                     = ""
    llm_effort                    = ""
    wif_attribute_mapping = {
      "google.subject"             = "assertion.sub"
      "attribute.repository"       = "assertion.repository"
      "attribute.ref"              = "assertion.ref"
      "attribute.environment"      = "assertion.environment"
      "attribute.workflow_ref"     = "assertion.job_workflow_ref"
      "attribute.repository_owner" = "assertion.repository_owner"
    }
    deployer_indexes_condition = {
      title       = "firestore-prod-only"
      description = "Only the (default) database"
      quote       = "\""
    }
    # Even an explicit opt-in cannot create previews in prod.
    enable_pr_previews = true
  }
  override_data {
    target = data.google_project.this
    values = { number = "1054076260967" }
  }
  override_data {
    target = module.environment.data.google_project.this
    values = { number = "1054076260967" }
  }
  assert {
    condition     = output.project == "onolys" && output.auth_project == "onolys" && output.audio_bucket == "onolys-audio-prod" && module.environment.firestore_db_resource == "projects/onolys/databases/(default)"
    error_message = "Production must use its own project, identity, audio bucket and default database."
  }
  assert {
    condition     = output.api_service_name == "onolys-api-prod" && output.worker_service_name == "onolys-worker-prod" && output.voice_service_name == "onolys-voice-prod"
    error_message = "Production must keep its API/worker/voice topology."
  }
  assert {
    condition     = google_service_account_iam_member.deployer_wif.member == "principalSet://iam.googleapis.com/projects/1054076260967/locations/global/workloadIdentityPools/github/attribute.environment/production" && google_service_account_iam_member.deployer_wif.role == "roles/iam.workloadIdentityUser"
    error_message = "The prod deployer must admit exactly the production environment principal in its own pool."
  }
  assert {
    condition     = google_iam_workload_identity_pool_provider.github.attribute_condition == "assertion.repository=='Onolys/onolys'" && google_iam_workload_identity_pool_provider.github.attribute_mapping["attribute.environment"] == "assertion.environment"
    error_message = "Production federation must preserve the repository filter and environment attribute."
  }
  assert {
    condition     = length(google_service_account.pr_preview) == 0 && length(google_iam_workload_identity_pool.github_pr) == 0 && length(google_iam_workload_identity_pool_provider.github_pr) == 0 && length(google_project_iam_member.pr_preview) == 0 && output.pr_preview_service_account == null && output.pr_preview_wif_provider == null
    error_message = "Production must never create preview identities or grants."
  }
  assert {
    condition     = length(google_service_account.release_resolver) == 0 && length(google_iam_workload_identity_pool_provider.github_resolver) == 0 && length(google_firebase_project.this) == 0 && length(google_firebase_hosting_custom_domain.app) == 1 && google_firebase_hosting_custom_domain.app[0].custom_domain == "app.onolys.com" && length(google_monitoring_notification_channel.owner_email) == 1 && length(google_identity_platform_config.this.client) == 1
    error_message = "Production preserves its existing Firebase, domain, notification and identity gates."
  }
  # Real 403 regression: Firebase project-get and rules deployment must be unconditional project grants.
  # Root role.name / SA email references are unknown in a fresh Terraform 1.9 plan.
  assert {
    condition     = google_project_iam_custom_role.firebase_project_get.project == var.project && google_project_iam_custom_role.firebase_project_get.role_id == "firebaseProjectGet" && toset(google_project_iam_custom_role.firebase_project_get.permissions) == toset(["firebase.projects.get"])
    error_message = "The Firebase custom role must contain exactly firebase.projects.get in this project."
  }
  assert {
    condition     = google_project_iam_member.deployer_firebase_project_get.project == var.project && length(google_project_iam_member.deployer_firebase_project_get.condition) == 0
    error_message = "The deployer must read its Firebase project unconditionally."
  }
  assert {
    condition     = google_project_iam_member.deployer["roles/firebaserules.admin"].project == var.project && google_project_iam_member.deployer["roles/firebaserules.admin"].role == "roles/firebaserules.admin" && length(google_project_iam_member.deployer["roles/firebaserules.admin"].condition) == 0
    error_message = "Rules deployment needs unconditional project access; resource-name conditions caused a real 403."
  }
}

run "voice_computed_fixtures_staging" {
  command = apply
  override_resource {
    target = google_service_account.api
    values = { email = "api@example.invalid", name = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_service_account.worker
    values = { email = "worker@example.invalid", name = "projects/onolys-test/serviceAccounts/worker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_service_account.tasks_invoker
    values = { email = "tasks_invoker@example.invalid", name = "projects/onolys-test/serviceAccounts/tasks-invoker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_project_service_identity.speech
    values = { email = "speech@example.invalid" }
  }
  module {
    source = "./modules/environment"
  }
  variables {
    project             = "onolys-staging"
    env                 = "staging"
    auth_project        = "onolys-staging"
    resend_secret_wired = true
    stt_secrets         = { DEEPGRAM_API_KEY = "deepgram-api-key" }
  }
  override_resource {
    target = google_service_account.voice
    values = { email = "voice@example.invalid", name = "projects/onolys-test/serviceAccounts/voice@onolys-test.iam.gserviceaccount.com" }
  }
}

run "voice_least_privilege_staging" {
  command = plan
  override_resource {
    target = google_service_account.api
    values = { email = "api@example.invalid", name = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_service_account.worker
    values = { email = "worker@example.invalid", name = "projects/onolys-test/serviceAccounts/worker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_service_account.tasks_invoker
    values = { email = "tasks_invoker@example.invalid", name = "projects/onolys-test/serviceAccounts/tasks-invoker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_project_service_identity.speech
    values = { email = "speech@example.invalid" }
  }
  module {
    source = "./modules/environment"
  }
  variables {
    project             = "onolys-staging"
    env                 = "staging"
    auth_project        = "onolys-staging"
    resend_secret_wired = true
    stt_secrets         = { DEEPGRAM_API_KEY = "deepgram-api-key" }
  }
  override_resource {
    target = google_service_account.voice
    values = { email = "voice@example.invalid", name = "projects/onolys-test/serviceAccounts/voice@onolys-test.iam.gserviceaccount.com" }
  }
  assert {
    condition     = google_project_iam_member.voice_aiplatform_user.project == var.project && google_project_iam_member.voice_aiplatform_user.role == "roles/aiplatform.user" && google_project_iam_member.voice_aiplatform_user.member == "serviceAccount:voice@example.invalid" && length(google_project_iam_member.voice_aiplatform_user.condition) == 0
    error_message = "Voice needs only the expected unconditional Vertex project grant."
  }
  assert {
    condition     = google_firestore_database.db.name == "(default)" && google_firestore_database.db.project == var.project && google_project_iam_member.voice_datastore_user.project == var.project && google_project_iam_member.voice_datastore_user.role == "roles/datastore.user" && google_project_iam_member.voice_datastore_user.member == "serviceAccount:voice@example.invalid" && length(google_project_iam_member.voice_datastore_user.condition) == 1 && google_project_iam_member.voice_datastore_user.condition[0].expression == "resource.name == \"projects/${var.project}/databases/(default)\""
    error_message = "Voice Firestore access must be restricted to this project's exact default database."
  }
  assert {
    condition     = google_secret_manager_secret_iam_member.voice_hmac.project == var.project && google_secret_manager_secret_iam_member.voice_hmac.secret_id == "uid-hmac-key-${var.env}" && google_secret_manager_secret_iam_member.voice_hmac.role == "roles/secretmanager.secretAccessor" && google_secret_manager_secret_iam_member.voice_hmac.member == "serviceAccount:voice@example.invalid" && length(google_secret_manager_secret_iam_member.voice_hmac.condition) == 0
    error_message = "Voice may read only its environment's UID HMAC secret."
  }
  # Terraform 1.9 has no reflection over every resource of a type: inspect all existing
  # grant collections in this module, including optional email and provider-secret grants.
  assert {
    condition = alltrue([for grant in concat(
      values(google_project_iam_member.datastore_user),
      google_project_iam_member.api_firebaseauth_admin,
      google_project_iam_member.worker_auth_email,
      [google_project_iam_member.worker_speech_client],
      values(google_storage_bucket_iam_member.object_admin),
      [google_storage_bucket_iam_member.stt_agent_viewer],
      values(google_cloud_tasks_queue_iam_member.enqueuer),
      values(google_service_account_iam_member.tasks_invoker_user),
      [google_service_account_iam_member.api_self_token_creator],
      [google_secret_manager_secret_iam_member.resend_api],
      google_secret_manager_secret_iam_member.resend_worker,
      values(google_secret_manager_secret_iam_member.hmac),
      values(google_secret_manager_secret_iam_member.worker_provider),
      [google_cloud_run_v2_service_iam_member.api_public, google_cloud_run_v2_service_iam_member.worker_tasks_invoker, google_cloud_run_v2_service_iam_member.voice_public]
    ) : grant.member != "serviceAccount:voice@example.invalid"])
    error_message = "Voice must not acquire API/worker, provider-key, Resend, storage, queue, impersonation or other service grants."
  }
}

run "voice_computed_fixtures_prod" {
  command = apply
  override_resource {
    target = google_service_account.api
    values = { email = "api@example.invalid", name = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_service_account.worker
    values = { email = "worker@example.invalid", name = "projects/onolys-test/serviceAccounts/worker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_service_account.tasks_invoker
    values = { email = "tasks_invoker@example.invalid", name = "projects/onolys-test/serviceAccounts/tasks-invoker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_project_service_identity.speech
    values = { email = "speech@example.invalid" }
  }
  module {
    source = "./modules/environment"
  }
  variables {
    project             = "onolys"
    env                 = "prod"
    auth_project        = "onolys"
    resend_secret_wired = true
    stt_secrets         = { DEEPGRAM_API_KEY = "deepgram-api-key" }
  }
  override_resource {
    target = google_service_account.voice
    values = { email = "voice@example.invalid", name = "projects/onolys-test/serviceAccounts/voice@onolys-test.iam.gserviceaccount.com" }
  }
}

run "voice_least_privilege_prod" {
  command = plan
  override_resource {
    target = google_service_account.api
    values = { email = "api@example.invalid", name = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_service_account.worker
    values = { email = "worker@example.invalid", name = "projects/onolys-test/serviceAccounts/worker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_service_account.tasks_invoker
    values = { email = "tasks_invoker@example.invalid", name = "projects/onolys-test/serviceAccounts/tasks-invoker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = google_project_service_identity.speech
    values = { email = "speech@example.invalid" }
  }
  module {
    source = "./modules/environment"
  }
  variables {
    project             = "onolys"
    env                 = "prod"
    auth_project        = "onolys"
    resend_secret_wired = true
    stt_secrets         = { DEEPGRAM_API_KEY = "deepgram-api-key" }
  }
  override_resource {
    target = google_service_account.voice
    values = { email = "voice@example.invalid", name = "projects/onolys-test/serviceAccounts/voice@onolys-test.iam.gserviceaccount.com" }
  }
  assert {
    condition     = google_project_iam_member.voice_aiplatform_user.project == var.project && google_project_iam_member.voice_aiplatform_user.role == "roles/aiplatform.user" && google_project_iam_member.voice_aiplatform_user.member == "serviceAccount:voice@example.invalid" && length(google_project_iam_member.voice_aiplatform_user.condition) == 0
    error_message = "Voice needs only the expected unconditional Vertex project grant."
  }
  assert {
    condition     = google_firestore_database.db.name == "(default)" && google_firestore_database.db.project == var.project && google_project_iam_member.voice_datastore_user.project == var.project && google_project_iam_member.voice_datastore_user.role == "roles/datastore.user" && google_project_iam_member.voice_datastore_user.member == "serviceAccount:voice@example.invalid" && length(google_project_iam_member.voice_datastore_user.condition) == 1 && google_project_iam_member.voice_datastore_user.condition[0].expression == "resource.name == \"projects/${var.project}/databases/(default)\""
    error_message = "Voice Firestore access must be restricted to this project's exact default database."
  }
  assert {
    condition     = google_secret_manager_secret_iam_member.voice_hmac.project == var.project && google_secret_manager_secret_iam_member.voice_hmac.secret_id == "uid-hmac-key-${var.env}" && google_secret_manager_secret_iam_member.voice_hmac.role == "roles/secretmanager.secretAccessor" && google_secret_manager_secret_iam_member.voice_hmac.member == "serviceAccount:voice@example.invalid" && length(google_secret_manager_secret_iam_member.voice_hmac.condition) == 0
    error_message = "Voice may read only its environment's UID HMAC secret."
  }
  # Terraform 1.9 has no reflection over every resource of a type: inspect all existing
  # grant collections in this module, including optional email and provider-secret grants.
  assert {
    condition = alltrue([for grant in concat(
      values(google_project_iam_member.datastore_user),
      google_project_iam_member.api_firebaseauth_admin,
      google_project_iam_member.worker_auth_email,
      [google_project_iam_member.worker_speech_client],
      values(google_storage_bucket_iam_member.object_admin),
      [google_storage_bucket_iam_member.stt_agent_viewer],
      values(google_cloud_tasks_queue_iam_member.enqueuer),
      values(google_service_account_iam_member.tasks_invoker_user),
      [google_service_account_iam_member.api_self_token_creator],
      [google_secret_manager_secret_iam_member.resend_api],
      google_secret_manager_secret_iam_member.resend_worker,
      values(google_secret_manager_secret_iam_member.hmac),
      values(google_secret_manager_secret_iam_member.worker_provider),
      [google_cloud_run_v2_service_iam_member.api_public, google_cloud_run_v2_service_iam_member.worker_tasks_invoker, google_cloud_run_v2_service_iam_member.voice_public]
    ) : grant.member != "serviceAccount:voice@example.invalid"])
    error_message = "Voice must not acquire API/worker, provider-key, Resend, storage, queue, impersonation or other service grants."
  }
}

run "staging_release_resolver_is_read_only" {
  command = plan
  assert {
    condition = toset(concat(
      [for m in google_cloud_run_v2_service_iam_member.release_resolver_viewer : m.role],
      [for m in google_artifact_registry_repository_iam_member.release_resolver_reader : m.role],
      [for m in google_project_iam_member.release_resolver_usage : m.role],
    )) == toset(["roles/run.viewer", "roles/artifactregistry.reader", "roles/serviceusage.serviceUsageConsumer"]) && length(google_cloud_run_v2_service_iam_member.release_resolver_viewer) == 3
    error_message = "The release resolver holds exactly run.viewer (three services), Artifact Registry reader and serviceUsageConsumer."
  }
  assert {
    condition     = google_iam_workload_identity_pool_provider.github_resolver[0].attribute_condition == "assertion.repository == 'Onolys/onolys' && (assertion.job_workflow_ref == 'Onolys/onolys/.github/workflows/prod-deploy-prod.yml@refs/heads/main' || assertion.job_workflow_ref.startsWith('Onolys/onolys/.github/workflows/prod-deploy-prod.yml@refs/tags/v'))"
    error_message = "The resolver provider admits only prod-deploy-prod.yml on main or a v* tag."
  }
  assert {
    condition     = !contains(keys(google_iam_workload_identity_pool_provider.github_resolver[0].attribute_mapping), "attribute.repository") && google_iam_workload_identity_pool_provider.github_resolver[0].workload_identity_pool_id == "github-resolver" && google_service_account_iam_member.release_resolver_wif[0].member == "principalSet://iam.googleapis.com/projects/904020682480/locations/global/workloadIdentityPools/github-resolver/attribute.workflow_file/Onolys/onolys/.github/workflows/prod-deploy-prod.yml"
    error_message = "The resolver uses its own pool, maps no repository attribute, and binds only the deploy-prod workflow file."
  }
}

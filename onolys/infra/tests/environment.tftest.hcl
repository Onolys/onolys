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
  wif_provider_display_name        = null
  deployer_display_name            = "Onolys staging deployer"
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
  resend_secret_wired           = false
  git_sha                       = "unset"
  llm_provider                  = null
  llm_model                     = null
  llm_effort                    = null
  deployer_indexes_condition = {
    title       = "environment-database-only"
    description = "Only this isolated environment database"
    quote       = "'"
  }
  cloud_run_reader_members         = []
  artifact_registry_reader_members = []
  secret_versions = {
    UID_HMAC_KEY      = "11"
    GEMINI_API_KEY    = "12"
    ANTHROPIC_API_KEY = "13"
    OPENAI_API_KEY    = "14"
  }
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

run "staging_deployer_trusts_only_main_release_workflow" {
  command = plan
  assert {
    condition = google_iam_workload_identity_pool_provider.github.attribute_condition == join(" && ", [
      "assertion.repository == 'Onolys/onolys'",
      "assertion.workflow_ref == 'Onolys/onolys/.github/workflows/prod-deploy-staging.yml@' + assertion.ref",
      "assertion.ref == 'refs/heads/main'",
      "assertion.event_name in ['workflow_run', 'workflow_dispatch']",
    ])
    error_message = "The staging deployer must accept only the top-level staging release workflow on main after CI or manual dispatch."
  }
  assert {
    condition = (
      google_iam_workload_identity_pool_provider.github.attribute_mapping["attribute.workflow_file"] == "assertion.workflow_ref.extract('{file}@')" &&
      google_service_account_iam_member.deployer_wif.member == "principalSet://iam.googleapis.com/projects/904020682480/locations/global/workloadIdentityPools/github/attribute.workflow_file/Onolys/onolys/.github/workflows/prod-deploy-staging.yml" &&
      google_service_account_iam_member.deployer_wif.role == "roles/iam.workloadIdentityUser"
    )
    error_message = "The staging deployer binding must identify the top-level staging release workflow in its own pool."
  }
  assert {
    condition     = length(module.hosting_publisher) == 0 && contains(keys(google_project_iam_member.deployer), "roles/firebasehosting.admin")
    error_message = "The staging release continues to use its own staging deployer for Hosting."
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
    wif_provider_display_name        = "GitHub OIDC"
    deployer_display_name            = "Onolys GitHub deployer (prod)"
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
    deployer_indexes_condition = {
      title       = "firestore-prod-only"
      description = "Only the (default) database"
      quote       = "\""
    }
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
    condition = (
      google_iam_workload_identity_pool_provider.github.attribute_mapping["attribute.workflow_file"] == "assertion.workflow_ref.extract('{file}@')" &&
      google_service_account_iam_member.deployer_wif.member == "principalSet://iam.googleapis.com/projects/1054076260967/locations/global/workloadIdentityPools/github/attribute.workflow_file/Onolys/onolys/.github/workflows/prod-deploy-prod.yml" &&
      google_service_account_iam_member.deployer_wif.role == "roles/iam.workloadIdentityUser"
    )
    error_message = "The prod deployer binding must identify the top-level production release workflow in its own pool."
  }
  assert {
    condition = google_iam_workload_identity_pool_provider.github.attribute_condition == join(" && ", [
      "assertion.repository == 'Onolys/onolys'",
      "assertion.workflow_ref == 'Onolys/onolys/.github/workflows/prod-deploy-prod.yml@' + assertion.ref",
      "assertion.environment == 'production'",
      "((assertion.event_name == 'workflow_dispatch' && assertion.ref == 'refs/heads/main') || (assertion.event_name == 'push' && assertion.ref.matches('^refs/tags/v[^/]*$')))",
    ])
    error_message = "Production must require its top-level release workflow, the production environment, and either dispatch on main or a v* tag push."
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
  assert {
    condition     = length(module.hosting_publisher) == 1 && !contains(keys(google_project_iam_member.deployer), "roles/firebasehosting.admin")
    error_message = "Only the dedicated publisher should have permission to update production Hosting."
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
    secret_versions = {
      UID_HMAC_KEY      = "21"
      GEMINI_API_KEY    = "22"
      ANTHROPIC_API_KEY = "23"
      OPENAI_API_KEY    = "24"
      RESEND_API_KEY    = "25"
      DEEPGRAM_API_KEY  = "26"
    }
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
    secret_versions = {
      UID_HMAC_KEY      = "21"
      GEMINI_API_KEY    = "22"
      ANTHROPIC_API_KEY = "23"
      OPENAI_API_KEY    = "24"
      RESEND_API_KEY    = "25"
      DEEPGRAM_API_KEY  = "26"
    }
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
  assert {
    condition = (
      toset(google_project_iam_custom_role.auth_email[0].permissions) == toset(["firebaseauth.users.get", "firebaseauth.users.sendEmail"]) &&
      google_project_iam_custom_role.auth_email[0].project == var.auth_project &&
      toset([for grant in google_project_iam_member.auth_email : grant.member]) == toset(["serviceAccount:api@example.invalid", "serviceAccount:worker@example.invalid"]) &&
      alltrue([for grant in google_project_iam_member.auth_email : grant.project == var.auth_project && grant.role == google_project_iam_custom_role.auth_email[0].name])
    )
    error_message = "Only the email-enabled API and reset worker need account lookup and action-link permissions in this Auth project."
  }
  assert {
    condition     = module.api_signed_url.member == "serviceAccount:api@example.invalid"
    error_message = "Only the product API runtime signs URLs."
  }
  assert {
    condition = (
      google_cloud_run_v2_service.worker.ingress == "INGRESS_TRAFFIC_INTERNAL_ONLY" &&
      google_cloud_run_v2_service.worker.invoker_iam_disabled != true &&
      google_cloud_run_v2_service.worker.project == google_cloud_tasks_queue.steps.project &&
      google_cloud_run_v2_service.worker.project == google_cloud_scheduler_job.sweep.project &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.name == google_cloud_run_v2_service.worker.name &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.role == "roles/run.invoker" &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.member == "serviceAccount:tasks_invoker@example.invalid" &&
      google_cloud_scheduler_job.sweep.http_target[0].uri == "https://onolys-worker-staging-904020682480.${var.region}.run.app/tasks/sweep" &&
      google_cloud_scheduler_job.sweep.http_target[0].oidc_token[0].audience == trimsuffix(google_cloud_scheduler_job.sweep.http_target[0].uri, "/tasks/sweep") &&
      google_cloud_scheduler_job.sweep.http_target[0].oidc_token[0].service_account_email == "tasks_invoker@example.invalid" &&
      one([for setting in google_cloud_run_v2_service.api.template[0].containers[0].env : setting.value if setting.name == "WORKER_URL"]) == google_cloud_scheduler_job.sweep.http_target[0].oidc_token[0].audience &&
      google_cloud_run_v2_service.api.ingress == "INGRESS_TRAFFIC_ALL" &&
      length([for entry in google_cloud_run_v2_service.api.template[0].containers[0].env : entry.name if entry.name == "SESSION_CAP_DAY" || startswith(entry.name, "AI_")]) == 0
    )
    error_message = "The worker requires same-project delivery to its default URL, internal ingress and the dedicated OIDC invoker. The API needs public ingress."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.api.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "21", RESEND_API_KEY = "25" }
    error_message = "The API must pin the HMAC and Resend versions."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.worker.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "21", RESEND_API_KEY = "25", GEMINI_API_KEY = "22", ANTHROPIC_API_KEY = "23", OPENAI_API_KEY = "24", DEEPGRAM_API_KEY = "26" }
    error_message = "The worker must share the API's pins and pin each enabled LLM and STT key."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.voice.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "21" }
    error_message = "The voice relay must use the same HMAC version as the API and worker."
  }
  # Terraform 1.9 has no reflection over every resource of a type: inspect all existing
  # grant collections in this module, including optional email and provider-secret grants.
  assert {
    condition = alltrue([for grant in concat(
      values(google_project_iam_member.datastore_user),
      values(google_project_iam_member.auth_email),
      [google_project_iam_member.worker_speech_client],
      values(google_storage_bucket_iam_member.object_admin),
      [google_storage_bucket_iam_member.stt_agent_viewer],
      values(google_cloud_tasks_queue_iam_member.enqueuer),
      values(google_service_account_iam_member.tasks_invoker_user),
      [google_secret_manager_secret_iam_member.resend_api],
      google_secret_manager_secret_iam_member.resend_worker,
      values(google_secret_manager_secret_iam_member.hmac),
      values(google_secret_manager_secret_iam_member.worker_provider),
      [google_cloud_run_v2_service_iam_member.api_public, google_cloud_run_v2_service_iam_member.worker_tasks_invoker, google_cloud_run_v2_service_iam_member.voice_public]
    ) : grant.member != "serviceAccount:voice@example.invalid"]) && module.api_signed_url.member != "serviceAccount:voice@example.invalid"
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
    secret_versions = {
      UID_HMAC_KEY      = "21"
      GEMINI_API_KEY    = "22"
      ANTHROPIC_API_KEY = "23"
      OPENAI_API_KEY    = "24"
      RESEND_API_KEY    = "25"
      DEEPGRAM_API_KEY  = "26"
    }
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
    secret_versions = {
      UID_HMAC_KEY      = "21"
      GEMINI_API_KEY    = "22"
      ANTHROPIC_API_KEY = "23"
      OPENAI_API_KEY    = "24"
      RESEND_API_KEY    = "25"
      DEEPGRAM_API_KEY  = "26"
    }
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
      values(google_project_iam_member.auth_email),
      [google_project_iam_member.worker_speech_client],
      values(google_storage_bucket_iam_member.object_admin),
      [google_storage_bucket_iam_member.stt_agent_viewer],
      values(google_cloud_tasks_queue_iam_member.enqueuer),
      values(google_service_account_iam_member.tasks_invoker_user),
      [google_secret_manager_secret_iam_member.resend_api],
      google_secret_manager_secret_iam_member.resend_worker,
      values(google_secret_manager_secret_iam_member.hmac),
      values(google_secret_manager_secret_iam_member.worker_provider),
      [google_cloud_run_v2_service_iam_member.api_public, google_cloud_run_v2_service_iam_member.worker_tasks_invoker, google_cloud_run_v2_service_iam_member.voice_public]
    ) : grant.member != "serviceAccount:voice@example.invalid"]) && module.api_signed_url.member != "serviceAccount:voice@example.invalid"
    error_message = "Voice must not acquire API/worker, provider-key, Resend, storage, queue, impersonation or other service grants."
  }
}

run "product_without_resend_has_no_auth_email_grants" {
  command = plan
  module {
    source = "./modules/environment"
  }
  variables {
    project             = "onolys"
    env                 = "prod"
    auth_project        = "onolys"
    resend_secret_wired = false
  }
  assert {
    condition     = length(google_project_iam_custom_role.auth_email) == 0 && length(google_project_iam_member.auth_email) == 0
    error_message = "A runtime without Resend must have zero Auth email grants."
  }
  assert {
    condition = alltrue([
      for service in [google_cloud_run_v2_service.api, google_cloud_run_v2_service.worker] :
      !contains([for entry in service.template[0].containers[0].env : entry.name], "RESEND_API_KEY")
    ])
    error_message = "Product must plan without a Resend version or reference when the feature is disabled."
  }
}

run "product_rejects_missing_enabled_resend_pin" {
  command = plan
  module {
    source = "./modules/environment"
  }
  variables {
    project             = "onolys-staging"
    env                 = "staging"
    resend_secret_wired = true
  }
  expect_failures = [var.secret_versions]
}

run "product_rejects_unpinned_hmac" {
  command = plan
  module {
    source = "./modules/environment"
  }
  variables {
    env             = "staging"
    llm_secrets     = {}
    secret_versions = { UID_HMAC_KEY = "latest" }
  }
  expect_failures = [var.secret_versions]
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

run "api_signer_has_only_self_blob_signing" {
  command = apply

  module {
    source = "./modules/api-signed-url"
  }

  variables {
    project = "onolys-test"
    service_account = {
      name  = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com"
      email = "test-api@onolys-test.iam.gserviceaccount.com"
    }
  }

  assert {
    condition = (
      google_project_iam_custom_role.sign_blob.project == var.project &&
      toset(google_project_iam_custom_role.sign_blob.permissions) == toset(["iam.serviceAccounts.signBlob"]) &&
      google_service_account_iam_member.sign_as_self.role == google_project_iam_custom_role.sign_blob.name &&
      google_service_account_iam_member.sign_as_self.service_account_id == var.service_account.name &&
      google_service_account_iam_member.sign_as_self.member == "serviceAccount:${var.service_account.email}"
    )
    error_message = "V4 URL signing must grant only signBlob on the API service account to that same account."
  }
}

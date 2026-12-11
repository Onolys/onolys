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
  environment         = "staging"
  project             = "onolys-staging"
  region              = "us-central1"
  hosting_site_id     = "onolys-staging-app"
  session_bucket_name = "onolys-staging-sessions"
  auth_project        = "onolys-staging"
  app_base_url        = "https://onolys-staging-app.web.app"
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
    condition     = module.deployer_access.firebase_project_get_role.project == var.project && module.deployer_access.firebase_project_get_role.role_id == "firebaseProjectGet" && toset(module.deployer_access.firebase_project_get_role.permissions) == toset(["firebase.projects.get"])
    error_message = "The Firebase custom role must contain exactly firebase.projects.get in this project."
  }
  assert {
    condition     = module.deployer_access.firebase_project_get_grant.project == var.project && length(module.deployer_access.firebase_project_get_grant.condition) == 0
    error_message = "The deployer must read its Firebase project unconditionally."
  }
  assert {
    condition     = module.deployer_access.project_grants["roles/firebaserules.admin"].project == var.project && module.deployer_access.project_grants["roles/firebaserules.admin"].role == "roles/firebaserules.admin" && length(module.deployer_access.project_grants["roles/firebaserules.admin"].condition) == 0
    error_message = "Rules deployment needs unconditional project access; resource-name conditions caused a real 403."
  }

  assert {
    condition     = output.project == "onolys-staging" && output.auth_project == "onolys-staging"
    error_message = "Staging runtime and default identity must use the staging project."
  }
  assert {
    condition     = output.session_bucket == "onolys-staging-sessions" && module.environment.firestore_db_resource == "projects/onolys-staging/databases/(default)"
    error_message = "Staging must own its session bucket and use its project's default database."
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
    condition = toset(keys(module.deployer_access.project_grants)) == toset([
      "roles/firebasehosting.admin",
      "roles/firebaserules.admin",
      "roles/serviceusage.serviceUsageConsumer",
    ])
    error_message = "The staging deployer keeps its existing project role grants."
  }
}

run "staging_preview_deployer_is_hosting_only" {
  command = plan
  assert {
    condition = (
      google_iam_workload_identity_pool_provider.github_preview[0].project == "onolys-staging" &&
      google_iam_workload_identity_pool_provider.github_preview[0].workload_identity_pool_id == "github" &&
      google_iam_workload_identity_pool_provider.github_preview[0].workload_identity_pool_provider_id == "github-preview" &&
      one(google_iam_workload_identity_pool_provider.github_preview[0].oidc).issuer_uri == "https://token.actions.githubusercontent.com"
    )
    error_message = "The preview deployer uses a dedicated OIDC provider in the staging GitHub pool."
  }
  assert {
    condition = google_iam_workload_identity_pool_provider.github_preview[0].attribute_condition == join(" && ", [
      "assertion.repository == 'Onolys/onolys'",
      "assertion.ref == 'refs/heads/main'",
      "assertion.workflow_ref == 'Onolys/onolys/.github/workflows/prod-preview-staging.yml@refs/heads/main'",
      "assertion.event_name == 'workflow_run'",
      "assertion.environment == 'staging'",
    ])
    error_message = "Only trusted staging preview jobs triggered by workflow_run on main can federate."
  }
  assert {
    condition = google_iam_workload_identity_pool_provider.github_preview[0].attribute_mapping == tomap({
      "google.subject"          = "'preview:' + assertion.sub"
      "attribute.workflow_file" = "assertion.workflow_ref.extract('{file}@')"
    })
    error_message = "Preview subjects have a separate namespace and only the workflow file is mapped for the IAM binding."
  }
  assert {
    condition = (
      google_service_account.preview_deployer[0].project == "onolys-staging" &&
      google_service_account.preview_deployer[0].account_id == "deployer-staging-preview" &&
      google_service_account_iam_member.preview_deployer_wif[0].service_account_id == "projects/onolys-staging/serviceAccounts/deployer-staging-preview@onolys-staging.iam.gserviceaccount.com" &&
      google_service_account_iam_member.preview_deployer_wif[0].member == "principalSet://iam.googleapis.com/projects/904020682480/locations/global/workloadIdentityPools/github/attribute.workflow_file/Onolys/onolys/.github/workflows/prod-preview-staging.yml" &&
      google_service_account_iam_member.preview_deployer_wif[0].role == "roles/iam.workloadIdentityUser"
    )
    error_message = "Only the staging preview workflow can impersonate the dedicated preview deployer."
  }
  assert {
    condition = (
      toset(keys(google_project_iam_member.preview_deployer)) == toset([
        "roles/firebasehosting.admin",
        "roles/serviceusage.apiKeysViewer",
        "roles/serviceusage.serviceUsageConsumer",
      ]) &&
      alltrue([
        for role, grant in google_project_iam_member.preview_deployer :
        grant.project == "onolys-staging" && grant.member == "serviceAccount:deployer-staging-preview@onolys-staging.iam.gserviceaccount.com" && grant.role == role && length(grant.condition) == 0
      ])
    )
    error_message = "The preview deployer has exactly the staging Hosting and CLI support roles."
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
  assert {
    condition     = length(module.environment.immediate_alert_policies) == 0
    error_message = "Staging (alerts disabled) must not create the immediate alert policy."
  }
}

run "production_project_and_deployer_isolation" {
  command = plan
  variables {
    environment         = "prod"
    project             = "onolys"
    region              = "us-central1"
    hosting_site_id     = "onolys-app"
    session_bucket_name = "onolys-prod-sessions"
    auth_project        = "onolys"
    app_base_url        = "https://app.onolys.com"
    custom_domain       = "app.onolys.com"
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
    condition     = output.project == "onolys" && output.auth_project == "onolys" && output.session_bucket == "onolys-prod-sessions" && module.environment.firestore_db_resource == "projects/onolys/databases/(default)"
    error_message = "Production must use its own project, identity, session bucket and default database."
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
      "assertion.event_name == 'workflow_dispatch'",
      "assertion.ref == 'refs/heads/main'",
    ])
    error_message = "Production must require its top-level release workflow, the production environment, and manual dispatch on main."
  }
  assert {
    condition = (
      length(google_iam_workload_identity_pool_provider.github_preview) == 0 &&
      length(google_service_account.preview_deployer) == 0 &&
      length(google_service_account_iam_member.preview_deployer_wif) == 0 &&
      length(google_project_iam_member.preview_deployer) == 0
    )
    error_message = "Production must not create preview deployer resources."
  }
  assert {
    condition     = length(google_service_account.release_resolver) == 0 && length(google_iam_workload_identity_pool_provider.github_resolver) == 0 && length(google_firebase_project.this) == 0 && length(google_firebase_hosting_custom_domain.app) == 1 && google_firebase_hosting_custom_domain.app[0].custom_domain == "app.onolys.com" && length(google_monitoring_notification_channel.owner_email) == 1 && length(google_identity_platform_config.this.client) == 1
    error_message = "Production preserves its existing Firebase, domain, notification and identity gates."
  }
  assert {
    condition     = length(module.environment.immediate_alert_policies) == 1 && strcontains(module.environment.immediate_alert_policies[0].filter, "provider_credits_exhausted") && strcontains(module.environment.immediate_alert_policies[0].filter, "clinician_detection_failed") && strcontains(module.environment.immediate_alert_policies[0].filter, "jsonPayload.status=\"failed\"") && length(module.environment.immediate_alert_policies[0].notification_channels) == 1
    error_message = "Prod must have the immediate alert on provider_credits_exhausted and clinician_detection_failed, emailing the owner channel."
  }
  # Real 403 regression: Firebase project-get and rules deployment must be unconditional project grants.
  # Root role.name / SA email references are unknown in a fresh Terraform 1.9 plan.
  assert {
    condition     = module.deployer_access.firebase_project_get_role.project == var.project && module.deployer_access.firebase_project_get_role.role_id == "firebaseProjectGet" && toset(module.deployer_access.firebase_project_get_role.permissions) == toset(["firebase.projects.get"])
    error_message = "The Firebase custom role must contain exactly firebase.projects.get in this project."
  }
  assert {
    condition     = module.deployer_access.firebase_project_get_grant.project == var.project && length(module.deployer_access.firebase_project_get_grant.condition) == 0
    error_message = "The deployer must read its Firebase project unconditionally."
  }
  assert {
    condition     = module.deployer_access.project_grants["roles/firebaserules.admin"].project == var.project && module.deployer_access.project_grants["roles/firebaserules.admin"].role == "roles/firebaserules.admin" && length(module.deployer_access.project_grants["roles/firebaserules.admin"].condition) == 0
    error_message = "Rules deployment needs unconditional project access; resource-name conditions caused a real 403."
  }
  assert {
    condition = toset(keys(module.deployer_access.project_grants)) == toset([
      "roles/firebasehosting.admin",
      "roles/firebaserules.admin",
      "roles/serviceusage.apiKeysViewer",
      "roles/serviceusage.serviceUsageConsumer",
    ])
    error_message = "The production deployer must have the project roles for Firestore and Hosting releases."
  }
}

# Keep before any apply run: env is deploy-owned (ignore_changes), so an already-applied service keeps its seeded env.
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
    session_bucket_name = "onolys-prod-sessions"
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

run "monthly_caps_set_env_vars" {
  command = plan
  module {
    source = "./modules/environment"
  }
  variables {
    project             = "onolys"
    env                 = "prod"
    auth_project        = "onolys"
    resend_secret_wired = false
    session_bucket_name = "onolys-prod-sessions"
    session_cap_month   = 12
    ai_cap_month        = 7
  }
  assert {
    condition = alltrue([
      for service in [google_cloud_run_v2_service.api, google_cloud_run_v2_service.worker] :
      one([for entry in service.template[0].containers[0].env : entry.value if entry.name == "SESSION_CAP_MONTH"]) == "12" &&
      one([for entry in service.template[0].containers[0].env : entry.value if entry.name == "AI_CAP_MONTH"]) == "7"
    ])
    error_message = "Monthly cap variables must set SESSION_CAP_MONTH and AI_CAP_MONTH on the API and worker."
  }
}

run "monthly_caps_null_omits_env_vars" {
  command = plan
  module {
    source = "./modules/environment"
  }
  variables {
    project             = "onolys"
    env                 = "prod"
    auth_project        = "onolys"
    resend_secret_wired = false
    session_bucket_name = "onolys-prod-sessions"
  }
  assert {
    condition = alltrue([
      for service in [google_cloud_run_v2_service.api, google_cloud_run_v2_service.worker] :
      !contains([for entry in service.template[0].containers[0].env : entry.name], "SESSION_CAP_MONTH") &&
      !contains([for entry in service.template[0].containers[0].env : entry.name], "AI_CAP_MONTH")
    ])
    error_message = "Null monthly caps must omit SESSION_CAP_MONTH and AI_CAP_MONTH."
  }
}

run "voice_computed_fixtures_staging" {
  command = apply
  override_resource {
    target = module.core.google_service_account.api
    values = { email = "api@example.invalid", name = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_service_account.worker
    values = { email = "worker@example.invalid", name = "projects/onolys-test/serviceAccounts/worker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_service_account.tasks_invoker
    values = { email = "tasks_invoker@example.invalid", name = "projects/onolys-test/serviceAccounts/tasks-invoker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_project_service_identity.speech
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
    target = module.core.google_service_account.api
    values = { email = "api@example.invalid", name = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_service_account.worker
    values = { email = "worker@example.invalid", name = "projects/onolys-test/serviceAccounts/worker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_service_account.tasks_invoker
    values = { email = "tasks_invoker@example.invalid", name = "projects/onolys-test/serviceAccounts/tasks-invoker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_project_service_identity.speech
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
    condition     = module.core.database.name == "(default)" && module.core.database.project == var.project && google_project_iam_member.voice_datastore_user.project == var.project && google_project_iam_member.voice_datastore_user.role == "roles/datastore.user" && google_project_iam_member.voice_datastore_user.member == "serviceAccount:voice@example.invalid" && length(google_project_iam_member.voice_datastore_user.condition) == 1 && google_project_iam_member.voice_datastore_user.condition[0].expression == "resource.name == \"projects/${var.project}/databases/(default)\""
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
    condition     = module.core.api_signed_url_member == "serviceAccount:api@example.invalid"
    error_message = "Only the product API runtime signs URLs."
  }
  assert {
    condition = (
      module.core.sessions.project == var.project &&
      upper(module.core.sessions.location) == upper(var.region) &&
      module.core.sessions.uniform_bucket_level_access &&
      module.core.sessions.public_access_prevention == "enforced" &&
      module.core.sessions.force_destroy == false &&
      one(module.core.sessions.versioning).enabled == false &&
      one(module.core.sessions.soft_delete_policy).retention_duration_seconds == 0 &&
      one(one(module.core.sessions.lifecycle_rule).action).type == "Delete" &&
      one(one(module.core.sessions.lifecycle_rule).condition).age == 1 &&
      toset(one(one(module.core.sessions.lifecycle_rule).condition).matches_prefix) == toset(["uploads/"]) &&
      toset(one(module.core.sessions.cors).origin) == toset(var.cors_origins) &&
      toset(one(module.core.sessions.cors).method) == toset(["PUT", "HEAD"]) &&
      toset(one(module.core.sessions.cors).response_header) == toset(["Content-Type", "x-goog-content-length-range"]) &&
      one(module.core.sessions.cors).max_age_seconds == 3600
    )
    error_message = "Product session storage must preserve private access, upload expiry and signed browser uploads."
  }
  assert {
    condition = (
      toset([for grant in module.core.grants : grant.member if try(grant.bucket == var.session_bucket_name, false) && grant.role == "roles/storage.objectAdmin"]) ==
      toset(["serviceAccount:api@example.invalid", "serviceAccount:worker@example.invalid"]) &&
      length([
        for grant in module.core.grants : grant if try(grant.bucket == var.session_bucket_name, false) && grant.role == "roles/storage.objectViewer" &&
        grant.member == "serviceAccount:speech@example.invalid" && try(length(grant.condition), -1) == 0
      ]) == 1
    )
    error_message = "The API and worker administer session objects and the Speech agent can read them."
  }
  assert {
    condition = alltrue([
      for service in [google_cloud_run_v2_service.api, google_cloud_run_v2_service.worker, google_cloud_run_v2_service.voice] :
      one([for entry in service.template[0].containers[0].env : entry.value if entry.name == "SESSION_BUCKET"]) == var.session_bucket_name
    ])
    error_message = "New API, worker and voice services must receive the session bucket name."
  }
  assert {
    condition = (
      google_cloud_run_v2_service.worker.ingress == "INGRESS_TRAFFIC_INTERNAL_ONLY" &&
      google_cloud_run_v2_service.worker.invoker_iam_disabled != true &&
      google_cloud_run_v2_service.worker.project == module.core.queue.project &&
      google_cloud_run_v2_service.worker.project == module.core.sweep_job.project &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.name == google_cloud_run_v2_service.worker.name &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.role == "roles/run.invoker" &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.member == "serviceAccount:tasks_invoker@example.invalid" &&
      module.core.sweep_job.http_target[0].uri == "https://onolys-worker-staging-904020682480.${var.region}.run.app/tasks/sweep" &&
      module.core.sweep_job.http_target[0].oidc_token[0].audience == trimsuffix(module.core.sweep_job.http_target[0].uri, "/tasks/sweep") &&
      module.core.sweep_job.http_target[0].oidc_token[0].service_account_email == "tasks_invoker@example.invalid" &&
      one([for setting in google_cloud_run_v2_service.api.template[0].containers[0].env : setting.value if setting.name == "WORKER_URL"]) == module.core.sweep_job.http_target[0].oidc_token[0].audience &&
      google_cloud_run_v2_service.api.ingress == "INGRESS_TRAFFIC_ALL" &&
      length([for entry in google_cloud_run_v2_service.api.template[0].containers[0].env : entry.name if entry.name == "SESSION_CAP_MONTH" || startswith(entry.name, "AI_")]) == 0
    )
    error_message = "The worker requires same-project delivery to its default URL, internal ingress and the dedicated OIDC invoker. The API needs public ingress."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.api.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "latest", RESEND_API_KEY = "latest" }
    error_message = "The API must use the latest HMAC and Resend versions."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.worker.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "latest", RESEND_API_KEY = "latest", GEMINI_API_KEY = "latest", ANTHROPIC_API_KEY = "latest", OPENAI_API_KEY = "latest", DEEPGRAM_API_KEY = "latest" }
    error_message = "The worker must use the latest HMAC, Resend and enabled LLM and STT secret versions."
  }
  assert {
    condition = (
      module.secrets.provider_secret_ids["TYPESAFE_API_KEY"] == "typesafe-api-key-${var.env}" &&
      toset([
        for grant in module.secrets.grants : grant.member
        if grant.secret_id == module.secrets.provider_secret_ids["TYPESAFE_API_KEY"] &&
        grant.role == "roles/secretmanager.secretAccessor"
      ]) == toset(["serviceAccount:worker@example.invalid"])
    )
    error_message = "The TypeSafe secret shell must exist and grant only the worker access. Enrollment binds the secret afterward."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.voice.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "latest" }
    error_message = "The voice relay must use the latest HMAC version."
  }
  # Terraform 1.9 has no reflection over every resource of a type: inspect all existing
  # grant collections in this module, including optional email and provider-secret grants.
  assert {
    condition = alltrue([for grant in concat(
      module.core.grants,
      values(google_project_iam_member.auth_email),
      [google_secret_manager_secret_iam_member.resend_api],
      google_secret_manager_secret_iam_member.resend_worker,
      module.secrets.grants,
      [google_cloud_run_v2_service_iam_member.api_public, google_cloud_run_v2_service_iam_member.worker_tasks_invoker, google_cloud_run_v2_service_iam_member.voice_public]
    ) : grant.member != "serviceAccount:voice@example.invalid"]) && module.core.api_signed_url_member != "serviceAccount:voice@example.invalid"
    error_message = "Voice must not acquire API/worker, provider-key, Resend, storage, queue, impersonation or other service grants."
  }
}

run "voice_computed_fixtures_prod" {
  command = apply
  override_resource {
    target = module.core.google_service_account.api
    values = { email = "api@example.invalid", name = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_service_account.worker
    values = { email = "worker@example.invalid", name = "projects/onolys-test/serviceAccounts/worker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_service_account.tasks_invoker
    values = { email = "tasks_invoker@example.invalid", name = "projects/onolys-test/serviceAccounts/tasks-invoker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_project_service_identity.speech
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
    session_bucket_name = "onolys-prod-sessions"
  }
  override_resource {
    target = google_service_account.voice
    values = { email = "voice@example.invalid", name = "projects/onolys-test/serviceAccounts/voice@onolys-test.iam.gserviceaccount.com" }
  }
}

run "voice_least_privilege_prod" {
  command = plan
  override_resource {
    target = module.core.google_service_account.api
    values = { email = "api@example.invalid", name = "projects/onolys-test/serviceAccounts/test-api@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_service_account.worker
    values = { email = "worker@example.invalid", name = "projects/onolys-test/serviceAccounts/worker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_service_account.tasks_invoker
    values = { email = "tasks_invoker@example.invalid", name = "projects/onolys-test/serviceAccounts/tasks-invoker@onolys-test.iam.gserviceaccount.com" }
  }
  override_resource {
    target = module.core.google_project_service_identity.speech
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
    session_bucket_name = "onolys-prod-sessions"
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
    condition     = module.core.database.name == "(default)" && module.core.database.project == var.project && google_project_iam_member.voice_datastore_user.project == var.project && google_project_iam_member.voice_datastore_user.role == "roles/datastore.user" && google_project_iam_member.voice_datastore_user.member == "serviceAccount:voice@example.invalid" && length(google_project_iam_member.voice_datastore_user.condition) == 1 && google_project_iam_member.voice_datastore_user.condition[0].expression == "resource.name == \"projects/${var.project}/databases/(default)\""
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
      module.core.grants,
      values(google_project_iam_member.auth_email),
      [google_secret_manager_secret_iam_member.resend_api],
      google_secret_manager_secret_iam_member.resend_worker,
      module.secrets.grants,
      [google_cloud_run_v2_service_iam_member.api_public, google_cloud_run_v2_service_iam_member.worker_tasks_invoker, google_cloud_run_v2_service_iam_member.voice_public]
    ) : grant.member != "serviceAccount:voice@example.invalid"]) && module.core.api_signed_url_member != "serviceAccount:voice@example.invalid"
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
    condition = google_iam_workload_identity_pool_provider.github_resolver[0].attribute_condition == join(" && ", [
      "assertion.repository == 'Onolys/onolys'",
      "assertion.job_workflow_ref == 'Onolys/onolys/.github/workflows/prod-deploy-prod.yml@refs/heads/main'",
      "assertion.event_name == 'workflow_dispatch'",
      "assertion.ref == 'refs/heads/main'",
    ])
    error_message = "The resolver provider admits only manual dispatch of prod-deploy-prod.yml on main."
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

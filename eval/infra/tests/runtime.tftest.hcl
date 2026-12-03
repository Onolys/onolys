# Offline test of the worker and API runtime in the isolated eval project.
mock_provider "google" {
  mock_data "google_project" {
    defaults = { number = "976672392004" }
  }
}
mock_provider "google-beta" {}

variables {
  project               = "onolys-eval"
  region                = "us-central1"
  database_id           = "(default)"
  auth_project          = "onolys-eval"
  audio_bucket_name     = "onolys-eval-audio"
  session_bucket_name   = "onolys-eval-sessions"
  datasets_bucket       = "onolys-eval-datasets"
  speech_object_prefix  = "eval-uploads/"
  cors_origins          = ["https://eval.onolys.com"]
  worker_concurrency    = 2
  worker_max_instances  = 4
  llm_secrets           = { OPENAI_API_KEY = "openai-api-key" }
  stt_secrets           = { DEEPGRAM_API_KEY = "deepgram-api-key" }
  eval_max_per_provider = 2
}

# A mocked apply makes computed service-account emails available for the wiring assertions.
run "eval_worker_runtime_boundary" {
  command = apply
  module {
    source = "./modules/environment"
  }
  override_resource {
    target = module.core.google_service_account.api
    values = {
      name  = "projects/onolys-eval/serviceAccounts/test-api@onolys-eval.iam.gserviceaccount.com"
      email = "test-api@onolys-eval.iam.gserviceaccount.com"
    }
  }
  override_resource {
    target = module.core.google_service_account.tasks_invoker
    values = {
      name  = "projects/onolys-eval/serviceAccounts/test-tasks-invoker@onolys-eval.iam.gserviceaccount.com"
      email = "test-tasks-invoker@onolys-eval.iam.gserviceaccount.com"
    }
  }
  assert {
    condition     = module.core.api_signed_url_member == "serviceAccount:test-api@onolys-eval.iam.gserviceaccount.com"
    error_message = "Only the eval backend runtime signs URLs."
  }
  assert {
    condition = (
      toset(one(module.core.sessions.cors).origin) == toset(var.cors_origins) &&
      toset(one(module.core.sessions.cors).response_header) == toset(["Content-Type", "x-goog-content-length-range", "x-goog-if-generation-match"])
    )
    error_message = "Eval session storage must expose the generation-match response header."
  }
  assert {
    condition = one([
      for grant in module.core.grants : try(one(grant.condition).expression, "") if
      try(grant.bucket == var.session_bucket_name, false) && grant.role == "roles/storage.objectViewer" &&
      grant.member == "serviceAccount:${module.core.stt_service_agent_email}"
    ]) == "resource.name.startsWith('projects/_/buckets/${var.session_bucket_name}/objects/eval-uploads/')"
    error_message = "The Speech agent must read only the configured eval upload prefix in the session bucket."
  }
  assert {
    condition = alltrue([
      for service in [google_cloud_run_v2_service.eval_backend, google_cloud_run_v2_service.worker] :
      one([for entry in service.template[0].containers[0].env : entry.value if entry.name == "SESSION_BUCKET"]) == var.session_bucket_name
    ])
    error_message = "New eval backend and worker services must receive the session bucket name."
  }
  assert {
    condition = (
      google_cloud_run_v2_service.worker.ingress == "INGRESS_TRAFFIC_INTERNAL_ONLY" &&
      google_cloud_run_v2_service.worker.invoker_iam_disabled != true &&
      google_cloud_run_v2_service.worker.project == module.core.queue.project &&
      google_cloud_run_v2_service.worker.project == module.core.sweep_job.project &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.name == google_cloud_run_v2_service.worker.name &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.role == "roles/run.invoker" &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.member == "serviceAccount:test-tasks-invoker@onolys-eval.iam.gserviceaccount.com" &&
      module.core.sweep_job.http_target[0].uri == "https://onolys-worker-eval-976672392004.us-central1.run.app/tasks/sweep" &&
      module.core.sweep_job.http_target[0].oidc_token[0].audience == trimsuffix(module.core.sweep_job.http_target[0].uri, "/tasks/sweep") &&
      module.core.sweep_job.http_target[0].oidc_token[0].service_account_email == "test-tasks-invoker@onolys-eval.iam.gserviceaccount.com" &&
      one([for setting in google_cloud_run_v2_service.eval_backend.template[0].containers[0].env : setting.value if setting.name == "WORKER_URL"]) == module.core.sweep_job.http_target[0].oidc_token[0].audience &&
      google_cloud_run_v2_service.eval_backend.ingress == "INGRESS_TRAFFIC_ALL"
    )
    error_message = "The eval worker requires same-project delivery to its default URL, internal ingress and the dedicated OIDC invoker. Its public frontend uses the backend."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.eval_backend.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "latest", ALLOWED_EMAILS = "latest" }
    error_message = "The eval backend must use the latest HMAC and allowlist versions."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.worker.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "latest", ALLOWED_EMAILS = "latest", OPENAI_API_KEY = "latest", DEEPGRAM_API_KEY = "latest" }
    error_message = "The eval worker must use the latest HMAC, allowlist and enabled provider key versions."
  }
}

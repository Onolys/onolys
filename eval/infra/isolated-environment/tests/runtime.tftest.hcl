# Offline test of the worker and API runtime in the isolated eval project.
mock_provider "google" {
  mock_data "google_project" {
    defaults = { number = "976672392004" }
  }
}
mock_provider "google-beta" {}

variables {
  project              = "onolys-eval"
  region               = "us-central1"
  database_id          = "(default)"
  auth_project         = "onolys-eval"
  audio_bucket_name    = "onolys-eval-audio"
  datasets_bucket      = "onolys-eval-datasets"
  speech_object_prefix = "eval-uploads/"
  cors_origins         = ["https://eval.onolys.com"]
  worker_concurrency   = 2
  worker_max_instances = 4
  llm_secrets          = { OPENAI_API_KEY = "openai-api-key" }
  stt_secrets          = { DEEPGRAM_API_KEY = "deepgram-api-key" }
  secret_versions = {
    UID_HMAC_KEY     = "31"
    ALLOWED_EMAILS   = "32"
    OPENAI_API_KEY   = "33"
    DEEPGRAM_API_KEY = "34"
  }
  eval_max_per_provider = 2
}

# A mocked apply makes computed service-account emails available for the wiring assertions.
run "eval_worker_runtime_boundary" {
  command = apply
  module {
    source = "../modules/environment"
  }
  override_resource {
    target = google_service_account.api
    values = {
      name  = "projects/onolys-eval/serviceAccounts/test-api@onolys-eval.iam.gserviceaccount.com"
      email = "test-api@onolys-eval.iam.gserviceaccount.com"
    }
  }
  override_resource {
    target = google_service_account.tasks_invoker
    values = {
      name  = "projects/onolys-eval/serviceAccounts/test-tasks-invoker@onolys-eval.iam.gserviceaccount.com"
      email = "test-tasks-invoker@onolys-eval.iam.gserviceaccount.com"
    }
  }
  assert {
    condition     = module.api_signed_url.member == "serviceAccount:test-api@onolys-eval.iam.gserviceaccount.com"
    error_message = "Only the eval backend runtime signs URLs."
  }
  assert {
    condition = (
      google_cloud_run_v2_service.worker.ingress == "INGRESS_TRAFFIC_INTERNAL_ONLY" &&
      google_cloud_run_v2_service.worker.invoker_iam_disabled != true &&
      google_cloud_run_v2_service.worker.project == google_cloud_tasks_queue.steps.project &&
      google_cloud_run_v2_service.worker.project == google_cloud_scheduler_job.sweep.project &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.name == google_cloud_run_v2_service.worker.name &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.role == "roles/run.invoker" &&
      google_cloud_run_v2_service_iam_member.worker_tasks_invoker.member == "serviceAccount:test-tasks-invoker@onolys-eval.iam.gserviceaccount.com" &&
      google_cloud_scheduler_job.sweep.http_target[0].uri == "https://onolys-worker-eval-976672392004.us-central1.run.app/tasks/sweep" &&
      google_cloud_scheduler_job.sweep.http_target[0].oidc_token[0].audience == trimsuffix(google_cloud_scheduler_job.sweep.http_target[0].uri, "/tasks/sweep") &&
      google_cloud_scheduler_job.sweep.http_target[0].oidc_token[0].service_account_email == "test-tasks-invoker@onolys-eval.iam.gserviceaccount.com" &&
      one([for setting in google_cloud_run_v2_service.eval_backend.template[0].containers[0].env : setting.value if setting.name == "WORKER_URL"]) == google_cloud_scheduler_job.sweep.http_target[0].oidc_token[0].audience &&
      google_cloud_run_v2_service.eval_backend.ingress == "INGRESS_TRAFFIC_ALL"
    )
    error_message = "The eval worker requires same-project delivery to its default URL, internal ingress and the dedicated OIDC invoker. Its public frontend uses the backend."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.eval_backend.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "31", ALLOWED_EMAILS = "32" }
    error_message = "The eval backend must pin the HMAC and allowlist versions."
  }
  assert {
    condition = {
      for entry in google_cloud_run_v2_service.worker.template[0].containers[0].env :
      entry.name => entry.value_source[0].secret_key_ref[0].version if length(entry.value_source) > 0
    } == { UID_HMAC_KEY = "31", ALLOWED_EMAILS = "32", OPENAI_API_KEY = "33", DEEPGRAM_API_KEY = "34" }
    error_message = "The eval worker must share the backend's pins and pin each enabled provider key."
  }
}

run "eval_rejects_missing_provider_pin" {
  command = plan
  module {
    source = "../modules/environment"
  }
  variables {
    secret_versions = { UID_HMAC_KEY = "31", ALLOWED_EMAILS = "32", OPENAI_API_KEY = "33" }
  }
  expect_failures = [var.secret_versions]
}

run "eval_rejects_nonpositive_allowlist_pin" {
  command = plan
  module {
    source = "../modules/environment"
  }
  variables {
    secret_versions = { UID_HMAC_KEY = "31", ALLOWED_EMAILS = "0", OPENAI_API_KEY = "33", DEEPGRAM_API_KEY = "34" }
  }
  expect_failures = [var.secret_versions]
}

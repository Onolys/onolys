# Offline test of the worker and API runtime in the isolated eval project.
mock_provider "google" {
  mock_data "google_project" {
    defaults = { number = "976672392004" }
  }
}
mock_provider "google-beta" {}

# A mocked apply makes computed service-account emails available for the wiring assertions.
run "eval_worker_runtime_boundary" {
  command = apply
  module {
    source = "../modules/environment"
  }
  variables {
    project               = "onolys-eval"
    region                = "us-central1"
    database_id           = "(default)"
    auth_project          = "onolys-eval"
    audio_bucket_name     = "onolys-eval-audio"
    datasets_bucket       = "onolys-eval-datasets"
    speech_object_prefix  = "eval-uploads/"
    cors_origins          = ["https://eval.onolys.com"]
    worker_concurrency    = 2
    worker_max_instances  = 4
    llm_secrets           = {}
    eval_max_per_provider = 2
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
}

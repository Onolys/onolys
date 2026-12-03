# Terraform resources for the eval backend and worker in the eval project.
data "google_project" "this" {
  project_id = var.project
}

locals {
  worker_provider_secrets = merge(var.llm_secrets, var.stt_secrets)
}

# Firestore, audio bucket, queue, sweep job, runtime service accounts and their data-plane IAM.
# Eval inputs: its own database id, the extra CORS header and a prefix-limited Speech agent grant.
module "core" {
  source = "../../../../onolys/infra/modules/runtime-core"

  project                 = var.project
  region                  = var.region
  env                     = "eval"
  database_id             = var.database_id
  delete_protection       = var.delete_protection
  audio_bucket_name       = var.audio_bucket_name
  session_bucket_name     = var.session_bucket_name
  cors_origins            = var.cors_origins
  cors_response_headers   = ["Content-Type", "x-goog-content-length-range", "x-goog-if-generation-match"]
  worker_concurrency      = var.worker_concurrency
  worker_max_instances    = var.worker_max_instances
  worker_url              = local.worker_url
  worker_invoker_grant_id = google_cloud_run_v2_service_iam_member.worker_tasks_invoker.id
  speech_object_prefix    = var.speech_object_prefix
}

# Eval backend starts and polls transcription before it schedules coding runs.
resource "google_project_iam_member" "eval_backend_speech_client" {
  project = var.project
  role    = "roles/speech.client"
  member  = "serviceAccount:${module.core.api_sa_email}"
}

# Resource addresses that moved into the shared modules; state is relocated, not recreated.
moved {
  from = google_firestore_database.db
  to   = module.core.google_firestore_database.db
}

moved {
  from = google_storage_bucket.audio
  to   = module.core.google_storage_bucket.audio
}

moved {
  from = google_cloud_tasks_queue.steps
  to   = module.core.google_cloud_tasks_queue.steps
}

moved {
  from = google_cloud_scheduler_job.sweep
  to   = module.core.google_cloud_scheduler_job.sweep
}

moved {
  from = google_service_account.api
  to   = module.core.google_service_account.api
}

moved {
  from = google_service_account.worker
  to   = module.core.google_service_account.worker
}

moved {
  from = google_service_account.tasks_invoker
  to   = module.core.google_service_account.tasks_invoker
}

moved {
  from = google_project_iam_member.datastore_user
  to   = module.core.google_project_iam_member.datastore_user
}

moved {
  from = google_storage_bucket_iam_member.object_admin
  to   = module.core.google_storage_bucket_iam_member.object_admin
}

moved {
  from = google_cloud_tasks_queue_iam_member.enqueuer
  to   = module.core.google_cloud_tasks_queue_iam_member.enqueuer
}

moved {
  from = google_service_account_iam_member.tasks_invoker_user
  to   = module.core.google_service_account_iam_member.tasks_invoker_user
}

moved {
  from = google_firestore_field.session_status_ttl
  to   = module.core.google_firestore_field.session_status_ttl
}

moved {
  from = google_project_iam_member.worker_speech_client
  to   = module.core.google_project_iam_member.worker_speech_client
}

moved {
  from = google_project_service_identity.speech
  to   = module.core.google_project_service_identity.speech
}

moved {
  from = google_storage_bucket_iam_member.stt_agent_viewer
  to   = module.core.google_storage_bucket_iam_member.stt_agent_viewer
}

moved {
  from = google_service_account_iam_member.api_self_token_creator
  to   = module.core.module.api_signed_url.google_service_account_iam_member.sign_as_self
}

moved {
  from = module.api_signed_url
  to   = module.core.module.api_signed_url
}

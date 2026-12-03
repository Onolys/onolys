# Terraform resources shared by the product staging and production environments.
data "google_project" "this" {
  project_id = var.project
}

locals {
  worker_provider_secrets = merge(var.llm_secrets, var.stt_secrets)
}

# Firestore, audio bucket, queue, sweep job, runtime service accounts and their data-plane IAM.
module "core" {
  source = "../runtime-core"

  project                 = var.project
  region                  = var.region
  env                     = var.env
  delete_protection       = var.delete_protection
  audio_bucket_name       = var.audio_bucket_name
  session_bucket_name     = var.session_bucket_name
  cors_origins            = var.cors_origins
  worker_concurrency      = var.worker_concurrency
  worker_max_instances    = var.worker_max_instances
  worker_url              = local.worker_url
  worker_invoker_grant_id = google_cloud_run_v2_service_iam_member.worker_tasks_invoker.id
}

# The API verifies account status and issues action links. The queued reset
# handler uses the same adapter to check whether the account is disabled.
resource "google_project_iam_custom_role" "auth_email" {
  count       = var.resend_secret_wired ? 1 : 0
  project     = var.project
  role_id     = "authEmail_${var.env}"
  title       = "Firebase account lookup and action links (${var.env})"
  permissions = ["firebaseauth.users.get", "firebaseauth.users.sendEmail"]

  lifecycle {
    create_before_destroy = true
  }
}

moved {
  from = google_project_iam_custom_role.worker_auth_email[0]
  to   = google_project_iam_custom_role.auth_email[0]
}

resource "google_project_iam_member" "auth_email" {
  for_each = var.resend_secret_wired ? module.core.runtime_sas : {}
  project  = var.project
  role     = google_project_iam_custom_role.auth_email[0].name
  member   = "serviceAccount:${each.value}"

  lifecycle {
    create_before_destroy = true
  }
}

moved {
  from = google_project_iam_member.api_firebaseauth_admin[0]
  to   = google_project_iam_member.auth_email["api"]
}

moved {
  from = google_project_iam_member.worker_auth_email[0]
  to   = google_project_iam_member.auth_email["worker"]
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

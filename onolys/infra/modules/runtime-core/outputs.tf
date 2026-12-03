output "database_id" {
  value = google_firestore_database.db.name
}

output "firestore_db_resource" {
  value = local.firestore_db_resource
}

# Temporary during the switch to the session bucket.
output "bucket_name" {
  value = google_storage_bucket.audio.name
}

output "session_bucket_name" {
  value = google_storage_bucket.sessions.name
}

output "queue_name" {
  value = google_cloud_tasks_queue.steps.name
}

output "queue_id" {
  value = google_cloud_tasks_queue.steps.id
}

output "api_sa_email" {
  value = google_service_account.api.email
}

output "worker_sa_email" {
  value = google_service_account.worker.email
}

output "tasks_invoker_sa_email" {
  value = google_service_account.tasks_invoker.email
}

output "runtime_sas" {
  description = "Runtime service account emails keyed api and worker."
  value       = local.runtime_sas
}

output "stt_service_agent_email" {
  value = google_project_service_identity.speech.email
}

output "api_signed_url_member" {
  value = module.api_signed_url.member
}

# Resource objects for plan assertions and audits of the data plane.
output "database" {
  value = google_firestore_database.db
}

output "sessions" {
  value = google_storage_bucket.sessions
}

output "queue" {
  value = google_cloud_tasks_queue.steps
}

output "sweep_job" {
  value = google_cloud_scheduler_job.sweep
}

output "grants" {
  description = "Every IAM member resource this module creates, for permission audits."
  value = concat(
    values(google_project_iam_member.datastore_user),
    [google_project_iam_member.worker_speech_client],
    values(google_storage_bucket_iam_member.object_admin),
    [google_storage_bucket_iam_member.stt_agent_viewer],
    values(google_storage_bucket_iam_member.session_object_admin),
    [google_storage_bucket_iam_member.session_stt_agent_viewer],
    values(google_cloud_tasks_queue_iam_member.enqueuer),
    values(google_service_account_iam_member.tasks_invoker_user),
  )
}

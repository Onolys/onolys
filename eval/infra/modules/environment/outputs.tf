output "database_id" {
  value = module.core.database_id
}

# Temporary during the switch to the session bucket.
output "bucket_name" {
  value = module.core.bucket_name
}

output "session_bucket_name" {
  value = module.core.session_bucket_name
}

output "queue_name" {
  value = module.core.queue_name
}

output "queue_id" {
  value = module.core.queue_id
}

output "api_sa_email" {
  value = module.core.api_sa_email
}

output "worker_sa_email" {
  value = module.core.worker_sa_email
}

output "tasks_invoker_sa_email" {
  value = module.core.tasks_invoker_sa_email
}

output "stt_service_agent_email" {
  value = module.core.stt_service_agent_email
}

output "worker_url" {
  value = google_cloud_run_v2_service.worker.uri
}

output "worker_service_name" {
  value = google_cloud_run_v2_service.worker.name
}

output "firestore_db_resource" {
  value = module.core.firestore_db_resource
}

output "eval_backend_url" {
  value = google_cloud_run_v2_service.eval_backend.uri
}

output "eval_backend_service_name" {
  value = google_cloud_run_v2_service.eval_backend.name
}

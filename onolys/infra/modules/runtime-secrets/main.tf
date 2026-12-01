# Secret shells only; values are written by onolys/infra/scripts/seed-secrets.py so they never enter state.
# Provider-key shells are per environment: `<base>-<env>`.

variable "project" {
  type = string
}

variable "env" {
  description = "Environment name; suffix of every secret id."
  type        = string
}

variable "runtime_sas" {
  description = "Runtime service account emails (api, worker) that read the UID HMAC key."
  type        = map(string)
}

variable "worker_sa_email" {
  description = "Worker runtime account; the only reader of provider keys."
  type        = string
}

variable "provider_secrets" {
  description = "Env-var name to BASE secret id for provider keys (LLM and STT); the module creates `<base>-<env>`."
  type        = map(string)
}

resource "google_secret_manager_secret" "uid_hmac" {
  project   = var.project
  secret_id = "uid-hmac-key-${var.env}"

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret" "provider" {
  for_each  = var.provider_secrets
  project   = var.project
  secret_id = "${each.value}-${var.env}"

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_iam_member" "hmac" {
  for_each  = var.runtime_sas
  project   = var.project
  secret_id = google_secret_manager_secret.uid_hmac.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${each.value}"
}

resource "google_secret_manager_secret_iam_member" "worker_provider" {
  for_each  = var.provider_secrets
  project   = var.project
  secret_id = google_secret_manager_secret.provider[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${var.worker_sa_email}"
}

output "uid_hmac_secret_id" {
  value = google_secret_manager_secret.uid_hmac.secret_id
}

output "provider_secret_ids" {
  description = "Secret ids keyed by env-var name."
  value       = { for name, secret in google_secret_manager_secret.provider : name => secret.secret_id }
}

output "grants" {
  description = "Every IAM member resource this module creates, for permission audits."
  value = concat(
    values(google_secret_manager_secret_iam_member.hmac),
    values(google_secret_manager_secret_iam_member.worker_provider),
  )
}

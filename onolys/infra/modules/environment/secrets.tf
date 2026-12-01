# Secret shells only; values are written by onolys/infra/scripts/seed-secrets.py so they never enter state.
# Provider-key shells (llm_secrets/stt_secrets) are per environment: `<base>-<env>` (owner decision 2026-11-20).

module "secrets" {
  source = "../runtime-secrets"

  project          = var.project
  env              = var.env
  runtime_sas      = module.core.runtime_sas
  worker_sa_email  = module.core.worker_sa_email
  provider_secrets = local.worker_provider_secrets
}

locals {
  required_secret_versions = concat(["UID_HMAC_KEY"], var.resend_secret_wired ? ["RESEND_API_KEY"] : [], keys(local.worker_provider_secrets))
}

# Resend API key shell (auth emails). The value is seeded by the owner (infra/scripts/seed-secrets.py or console).
resource "google_secret_manager_secret" "resend" {
  project   = var.project
  secret_id = "resend-api-key-${var.env}"

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_iam_member" "resend_api" {
  project   = var.project
  secret_id = google_secret_manager_secret.resend.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.core.api_sa_email}"
}

# The reset-email worker needs only this environment's Resend key, after activation.
resource "google_secret_manager_secret_iam_member" "resend_worker" {
  count     = var.resend_secret_wired ? 1 : 0
  project   = var.project
  secret_id = google_secret_manager_secret.resend.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.core.worker_sa_email}"
}

moved {
  from = google_secret_manager_secret.uid_hmac
  to   = module.secrets.google_secret_manager_secret.uid_hmac
}

moved {
  from = google_secret_manager_secret.provider
  to   = module.secrets.google_secret_manager_secret.provider
}

moved {
  from = google_secret_manager_secret_iam_member.hmac
  to   = module.secrets.google_secret_manager_secret_iam_member.hmac
}

moved {
  from = google_secret_manager_secret_iam_member.worker_provider
  to   = module.secrets.google_secret_manager_secret_iam_member.worker_provider
}

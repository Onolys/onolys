# Secret shells only; values are written by onolys/infra/scripts/seed-secrets.py so they never enter state.
# Provider-key shells (llm_secrets/stt_secrets) are per environment: `<base>-eval`.

module "secrets" {
  source = "../../../../onolys/infra/modules/runtime-secrets"

  project          = var.project
  env              = "eval"
  runtime_sas      = module.core.runtime_sas
  worker_sa_email  = module.core.worker_sa_email
  provider_secrets = local.worker_provider_secrets
}

# Eval allowlist: shell only, value copied out of band / onolys/infra/scripts/seed-secrets.py --env eval --allowlist.
resource "google_secret_manager_secret" "eval_allowed_emails" {
  project   = var.project
  secret_id = "eval-allowed-emails-eval"

  replication {
    auto {}
  }
}

# The eval-backend (api SA) reads only the HMAC key and the allowlist; provider keys stay worker-only.
resource "google_secret_manager_secret_iam_member" "eval_allowed_emails" {
  project   = var.project
  secret_id = google_secret_manager_secret.eval_allowed_emails.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.core.api_sa_email}"
}

# The private worker runs the same allowlisted app without any public invoker grant.
resource "google_secret_manager_secret_iam_member" "eval_worker_allowed_emails" {
  project   = var.project
  secret_id = google_secret_manager_secret.eval_allowed_emails.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${module.core.worker_sa_email}"
}

locals {
  required_secret_versions = concat(["UID_HMAC_KEY", "ALLOWED_EMAILS"], keys(local.worker_provider_secrets))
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

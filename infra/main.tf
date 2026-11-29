locals {
  is_prod = var.environment == "prod"
}

resource "google_project_service" "api" {
  for_each           = var.apis
  project            = var.project
  service            = each.value
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "onolys" {
  project       = var.project
  location      = var.region
  repository_id = "onolys"
  format        = "DOCKER"
  description   = var.registry_description
  depends_on    = [google_project_service.api]
}

resource "google_firebase_project" "this" {
  count      = local.is_prod ? 0 : 1
  provider   = google-beta
  project    = var.project
  depends_on = [google_project_service.api]
}

resource "google_firebase_hosting_site" "this" {
  provider   = google-beta
  project    = var.project
  site_id    = var.hosting_site_id
  depends_on = [google_project_service.api, google_firebase_project.this]
}

# Forget only the retired shared shell, preserving live revisions until cleanup.
removed {
  from = google_secret_manager_secret.provider
  lifecycle {
    destroy = false
  }
}

module "environment" {
  source = "./modules/environment"

  project                  = var.project
  region                   = var.region
  env                      = var.environment
  delete_protection        = true
  audio_bucket_name        = var.audio_bucket_name
  auth_project             = var.auth_project
  default_preset           = var.default_preset
  worker_concurrency       = var.worker_concurrency
  worker_max_instances     = var.worker_max_instances
  api_min_instances        = var.api_min_instances
  api_max_instances        = var.api_max_instances
  eval_cap_day             = var.eval_cap_day
  llm_secrets              = var.llm_secrets
  stt_secrets              = var.stt_secrets
  git_sha                  = var.git_sha
  llm_provider             = var.llm_provider
  llm_model                = var.llm_model
  llm_effort               = var.llm_effort
  placeholder_image        = var.placeholder_image
  app_base_url             = var.app_base_url
  resend_secret_wired      = var.resend_secret_wired
  alerts_enabled           = var.alerts_enabled
  notification_channel_ids = local.is_prod ? [google_monitoring_notification_channel.owner_email[0].id] : []
  cors_origins             = var.cors_origins

  depends_on = [google_project_service.api]
}

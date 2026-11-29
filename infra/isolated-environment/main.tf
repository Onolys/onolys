locals {
  auth_project = coalesce(var.auth_project, var.project)
  site_origin  = "https://${var.hosting_site_id}.web.app"
  apis = toset(concat([
    "serviceusage.googleapis.com", "cloudresourcemanager.googleapis.com", "iam.googleapis.com",
    "iamcredentials.googleapis.com", "sts.googleapis.com", "run.googleapis.com",
    "artifactregistry.googleapis.com", "firestore.googleapis.com",
    "cloudtasks.googleapis.com", "cloudscheduler.googleapis.com", "secretmanager.googleapis.com",
    "identitytoolkit.googleapis.com", "firebase.googleapis.com", "firebasehosting.googleapis.com",
    "generativelanguage.googleapis.com",
    "firebaserules.googleapis.com", "speech.googleapis.com",
    "logging.googleapis.com", "monitoring.googleapis.com",
  ], var.environment == "staging" ? ["aiplatform.googleapis.com"] : []))
}

# Reusing an initialized state for another project/environment requires replacing this
# protected identity, so a mixed-up backend fails the plan rather than moving resources.
resource "terraform_data" "state_identity" {
  input            = { project = var.project, environment = var.environment }
  triggers_replace = [var.project, var.environment]
  lifecycle {
    prevent_destroy = true
  }
}

resource "google_project_service" "api" {
  for_each           = local.apis
  project            = var.project
  service            = each.value
  disable_on_destroy = false
}

resource "google_firebase_project" "this" {
  provider   = google-beta
  project    = var.project
  depends_on = [google_project_service.api]
}

resource "google_artifact_registry_repository" "onolys" {
  project       = var.project
  location      = var.region
  repository_id = "onolys"
  format        = "DOCKER"
  description   = "Onolys ${var.environment} images"
  depends_on    = [google_project_service.api]
}

resource "google_firebase_hosting_site" "this" {
  provider   = google-beta
  project    = var.project
  site_id    = var.hosting_site_id
  depends_on = [google_firebase_project.this]
}

module "environment" {
  source = "../modules/environment"

  project              = var.project
  region               = var.region
  env                  = var.environment
  database_id          = var.environment
  delete_protection    = true
  audio_bucket_name    = coalesce(var.audio_bucket_name, "${var.project}-audio")
  auth_project         = local.auth_project
  cors_origins         = [local.site_origin, "http://localhost:5173"]
  app_base_url         = var.app_base_url
  worker_concurrency   = 2
  worker_max_instances = 3
  llm_secrets          = var.llm_secrets
  stt_secrets          = var.stt_secrets
  git_sha              = var.git_sha
  llm_provider         = var.llm_provider
  llm_model            = var.llm_model
  llm_effort           = var.llm_effort
  placeholder_image    = var.placeholder_image
  # Warm api instance in prod only (staging stays at 0).
  api_min_instances = var.environment == "prod" ? 1 : 0
  eval_cap_day      = 10
  # Auth email stays off: cross-project email permissions are not granted implicitly.
  resend_secret_wired = var.resend_secret_wired

  depends_on = [google_project_service.api, terraform_data.state_identity]
}

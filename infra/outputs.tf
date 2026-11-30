output "project" {
  value = var.project
}

output "region" {
  value = var.region
}

output "auth_project" {
  value = coalesce(var.auth_project, var.project)
}

output "wif_provider" {
  value = google_iam_workload_identity_pool_provider.github.name
}

output "pr_preview_wif_provider" {
  value = local.preview_enabled ? google_iam_workload_identity_pool_provider.github_pr[0].name : null
}

output "pr_preview_service_account" {
  value = local.preview_enabled ? google_service_account.pr_preview[0].email : null
}

output "deployer_email" {
  description = "Canonical deployer output (formerly deployer_prod_email in prod); feeds PROD_DEPLOYER_SA or the staging deployer variable."
  value       = google_service_account.deployer.email
}

output "deployer_staging_email" {
  value = local.is_prod ? google_service_account.deployer_staging[0].email : null
}

output "hosting_site_id" {
  value = google_firebase_hosting_site.this.site_id
}

output "artifact_registry_repository" {
  value = google_artifact_registry_repository.onolys.id
}

output "image_repository" {
  value = "${var.region}-docker.pkg.dev/${var.project}/onolys"
}

output "audio_bucket" {
  value = module.environment.bucket_name
}

output "api_service_name" {
  value = module.environment.api_service_name
}

output "worker_service_name" {
  value = module.environment.worker_service_name
}

output "voice_service_name" {
  value = module.environment.voice_service_name
}

output "api_url" {
  value = module.environment.api_url
}

output "worker_url" {
  value = module.environment.worker_url
}

output "voice_url" {
  description = "Environment voice URL (formerly voice_url_prod in prod); use wss:// in the browser."
  value       = module.environment.voice_url
}

output "firebase_web_config" {
  description = "Public Firebase SDK identifiers for this environment's own identity project."
  value = {
    project_id          = var.project
    app_id              = google_firebase_web_app.this.app_id
    api_key             = data.google_firebase_web_app_config.this.api_key
    auth_domain         = data.google_firebase_web_app_config.this.auth_domain
    storage_bucket      = data.google_firebase_web_app_config.this.storage_bucket
    messaging_sender_id = data.google_firebase_web_app_config.this.messaging_sender_id
  }
}

output "web_env" {
  description = "Canonical web_env (formerly web_env_prod in prod); feeds PROD_VITE_* or STAGING_ISOLATED_VITE_*."
  value = {
    VITE_FIREBASE_API_KEY             = data.google_firebase_web_app_config.this.api_key
    VITE_FIREBASE_AUTH_DOMAIN         = data.google_firebase_web_app_config.this.auth_domain
    VITE_FIREBASE_PROJECT_ID          = var.project
    VITE_FIREBASE_APP_ID              = google_firebase_web_app.this.app_id
    VITE_FIREBASE_STORAGE_BUCKET      = data.google_firebase_web_app_config.this.storage_bucket
    VITE_FIREBASE_MESSAGING_SENDER_ID = data.google_firebase_web_app_config.this.messaging_sender_id
    VITE_VOICE_URL                    = replace(module.environment.voice_url, "https://", "wss://")
  }
}

output "release_resolver_wif_provider" {
  description = "GitHub var STAGING_RESOLVER_WIF_PROVIDER (deploy-prod resolve job)."
  value       = local.resolver_enabled ? google_iam_workload_identity_pool_provider.github_resolver[0].name : null
}

output "release_resolver_email" {
  description = "GitHub var STAGING_RESOLVER_SA (deploy-prod resolve job)."
  value       = local.resolver_enabled ? google_service_account.release_resolver[0].email : null
}

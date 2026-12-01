terraform {
  required_providers {
    google = {
      source = "hashicorp/google"
    }
  }
}

variable "project" { type = string }
variable "project_number" { type = string }
variable "github_repository" { type = string }
variable "production" { type = bool }

locals {
  github_environment = var.production ? "production-hosting" : "eval-hosting"
  caller             = var.production ? "prod-deploy-prod.yml" : "eval-deploy.yml"
  release_workflow   = "${var.github_repository}/.github/workflows/${local.caller}"
  publish_workflow   = "${var.github_repository}/.github/workflows/_deploy-hosting.yml"
  release_trigger = var.production ? (
    "((assertion.event_name == 'workflow_dispatch' && assertion.ref == 'refs/heads/main') || (assertion.event_name == 'push' && assertion.ref.matches('^refs/tags/v[^/]*$')))"
    ) : (
    "(assertion.ref == 'refs/heads/main' && assertion.event_name in ['workflow_run', 'workflow_dispatch'])"
  )
}

# A principalSet spans every provider in its pool. Separate it from the broader deployment identities.
resource "google_iam_workload_identity_pool" "hosting" {
  project                   = var.project
  workload_identity_pool_id = "github-hosting"
  display_name              = "GitHub Hosting publisher"
}

resource "google_iam_workload_identity_pool_provider" "hosting" {
  project                            = var.project
  workload_identity_pool_id          = google_iam_workload_identity_pool.hosting.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-hosting"
  display_name                       = "GitHub Hosting publisher"
  attribute_condition = join(" && ", [
    "assertion.repository == '${var.github_repository}'",
    "assertion.environment == '${local.github_environment}'",
    "assertion.workflow_ref == '${local.release_workflow}@' + assertion.ref",
    "assertion.job_workflow_ref == '${local.publish_workflow}@' + assertion.ref",
    local.release_trigger,
  ])
  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.workflow_file" = "assertion.job_workflow_ref.extract('{file}@')"
  }
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "hosting" {
  project      = var.project
  account_id   = "hosting-publisher"
  display_name = "Onolys Hosting publisher"
}

resource "google_service_account_iam_member" "hosting_wif" {
  service_account_id = google_service_account.hosting.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/projects/${var.project_number}/locations/global/workloadIdentityPools/${google_iam_workload_identity_pool.hosting.workload_identity_pool_id}/attribute.workflow_file/${local.publish_workflow}"
}

# Firebase Hosting requires predefined roles. API Keys Viewer is a Firebase CLI prerequisite.
resource "google_project_iam_member" "hosting_publish" {
  for_each = toset([
    "roles/firebasehosting.admin",
    "roles/serviceusage.apiKeysViewer",
    "roles/serviceusage.serviceUsageConsumer",
  ])
  project = var.project
  role    = each.value
  member  = "serviceAccount:${google_service_account.hosting.email}"
}

output "wif_provider" {
  value = google_iam_workload_identity_pool_provider.hosting.name
}

output "service_account" {
  value = google_service_account.hosting.email
}

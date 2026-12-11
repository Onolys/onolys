locals {
  preview_enabled  = var.environment == "staging"
  preview_workflow = "${var.github_repository}/.github/workflows/prod-preview-staging.yml"
  # Build the email from known values so the exact IAM target can be checked on a fresh plan.
  preview_deployer_email = local.preview_enabled ? "${google_service_account.preview_deployer[0].account_id}@${var.project}.iam.gserviceaccount.com" : null
}

resource "google_iam_workload_identity_pool_provider" "github_preview" {
  count                              = local.preview_enabled ? 1 : 0
  project                            = var.project
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-preview"
  attribute_condition = join(" && ", [
    "assertion.repository == '${var.github_repository}'",
    "assertion.ref == 'refs/heads/main'",
    "assertion.workflow_ref == '${local.preview_workflow}@refs/heads/main'",
    "assertion.event_name == 'workflow_run'",
    "assertion.environment == 'staging'",
  ])
  # Subject names are shared across providers in the same pool.
  attribute_mapping = {
    "google.subject"          = "'preview:' + assertion.sub"
    "attribute.workflow_file" = "assertion.workflow_ref.extract('{file}@')"
  }
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "preview_deployer" {
  count        = local.preview_enabled ? 1 : 0
  project      = var.project
  account_id   = "deployer-staging-preview"
  display_name = "Onolys staging preview deployer"
  depends_on   = [google_project_service.api]
}

resource "google_service_account_iam_member" "preview_deployer_wif" {
  count              = local.preview_enabled ? 1 : 0
  service_account_id = "projects/${var.project}/serviceAccounts/${local.preview_deployer_email}"
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${local.wif_pool_root}/${google_iam_workload_identity_pool.github.workload_identity_pool_id}/attribute.workflow_file/${local.preview_workflow}"
  depends_on         = [google_iam_workload_identity_pool_provider.github_preview]
}

resource "google_project_iam_member" "preview_deployer" {
  # Hosting Admin includes live publishing. WIF limits access to the trusted main-branch preview workflow.
  for_each = local.preview_enabled ? toset([
    "roles/firebasehosting.admin",
    "roles/serviceusage.apiKeysViewer",
    "roles/serviceusage.serviceUsageConsumer",
  ]) : toset([])
  project = var.project
  role    = each.key
  member  = "serviceAccount:${local.preview_deployer_email}"
}

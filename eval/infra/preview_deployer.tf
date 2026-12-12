locals {
  preview_workflow       = "${var.github_repository}/.github/workflows/eval-preview.yml"
  preview_deployer_email = "${google_service_account.preview_deployer.account_id}@${var.project}.iam.gserviceaccount.com"
}

resource "google_iam_workload_identity_pool_provider" "github_preview" {
  project                            = var.project
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-preview"
  attribute_condition = join(" && ", [
    "assertion.repository == '${var.github_repository}'",
    "assertion.ref == 'refs/heads/main'",
    "assertion.workflow_ref == '${local.preview_workflow}@refs/heads/main'",
    "assertion.event_name == 'workflow_run'",
    "assertion.environment == 'eval'",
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
  project      = var.project
  account_id   = "deployer-eval-preview"
  display_name = "Onolys Eval preview deployer"
  depends_on   = [google_project_service.api]
}

resource "google_service_account_iam_member" "preview_deployer_wif" {
  service_account_id = "projects/${var.project}/serviceAccounts/${local.preview_deployer_email}"
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${local.wif_pool_root}/${google_iam_workload_identity_pool.github.workload_identity_pool_id}/attribute.workflow_file/${local.preview_workflow}"
  depends_on         = [google_iam_workload_identity_pool_provider.github_preview]
}

resource "google_project_iam_member" "preview_deployer" {
  # Hosting IAM requires a predefined role. Hosting Admin includes live publishing,
  # so the WIF provider admits only the trusted main-branch preview workflow.
  # https://firebase.google.com/docs/projects/iam/permissions#firebase-hosting-permissions
  for_each = toset([
    "roles/firebasehosting.admin",
    "roles/serviceusage.apiKeysViewer",
    "roles/serviceusage.serviceUsageConsumer",
  ])
  project = var.project
  role    = each.key
  member  = "serviceAccount:${local.preview_deployer_email}"
}

# Firebase Hosting validates the Cloud Run service in the preview's API rewrite.
resource "google_cloud_run_v2_service_iam_member" "preview_backend_viewer" {
  project  = var.project
  location = var.region
  name     = module.environment.eval_backend_service_name
  role     = "roles/run.viewer"
  member   = "serviceAccount:${local.preview_deployer_email}"
}

# Release resolver (staging only): a read-only identity for prod-deploy-prod's `resolve` job. It reads staging provenance (Cloud Run
# revisions) and the staging image repository before the prod approval gate. Own WIF POOL + provider, because a principalSet
# binds every provider in its pool: sharing the deployer pool would let the resolver token reach the deployer, and the reverse.
# The provider maps no attribute.repository, so a resolver token can match only the workflow_file binding below (the file part of job_workflow_ref). It admits only
# the prod-deploy-prod.yml workflow file on main (dispatch) or a v* tag (the workflow's tag trigger), never another workflow or branch.
locals {
  resolver_enabled  = !local.is_prod
  resolver_workflow = "${var.github_repository}/.github/workflows/prod-deploy-prod.yml"
  resolver_member   = local.resolver_enabled ? "serviceAccount:${google_service_account.release_resolver[0].email}" : null
}

resource "google_service_account" "release_resolver" {
  count        = local.resolver_enabled ? 1 : 0
  project      = var.project
  account_id   = "release-resolver"
  display_name = "Onolys release resolver (read-only)"
  depends_on   = [google_project_service.api]
}

resource "google_iam_workload_identity_pool" "github_resolver" {
  count                     = local.resolver_enabled ? 1 : 0
  project                   = var.project
  workload_identity_pool_id = "github-resolver"
  display_name              = "GitHub release resolver"
  depends_on                = [google_project_service.api]
}

resource "google_iam_workload_identity_pool_provider" "github_resolver" {
  count                              = local.resolver_enabled ? 1 : 0
  project                            = var.project
  workload_identity_pool_id          = google_iam_workload_identity_pool.github_resolver[0].workload_identity_pool_id
  workload_identity_pool_provider_id = "github-resolver"
  display_name                       = "GitHub release resolver"
  attribute_condition                = "assertion.repository == '${var.github_repository}' && (assertion.job_workflow_ref == '${local.resolver_workflow}@refs/heads/main' || assertion.job_workflow_ref.startsWith('${local.resolver_workflow}@refs/tags/v'))"
  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.workflow_file" = "assertion.job_workflow_ref.extract('{file}@')"
  }
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "release_resolver_wif" {
  count              = local.resolver_enabled ? 1 : 0
  service_account_id = google_service_account.release_resolver[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${local.wif_pool_root}/${google_iam_workload_identity_pool.github_resolver[0].workload_identity_pool_id}/attribute.workflow_file/${local.resolver_workflow}"
}

resource "google_cloud_run_v2_service_iam_member" "release_resolver_viewer" {
  for_each = local.resolver_enabled ? local.services : {}
  project  = var.project
  location = var.region
  name     = each.value
  role     = "roles/run.viewer"
  member   = local.resolver_member
}

resource "google_artifact_registry_repository_iam_member" "release_resolver_reader" {
  count      = local.resolver_enabled ? 1 : 0
  project    = var.project
  location   = var.region
  repository = google_artifact_registry_repository.onolys.repository_id
  role       = "roles/artifactregistry.reader"
  member     = local.resolver_member
}

resource "google_project_iam_member" "release_resolver_usage" {
  count   = local.resolver_enabled ? 1 : 0
  project = var.project
  role    = "roles/serviceusage.serviceUsageConsumer"
  member  = local.resolver_member
}

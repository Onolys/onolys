resource "google_iam_workload_identity_pool" "github" {
  project                   = var.project
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.api]
}

locals {
  # Only the eval deploy workflow, run from main, may impersonate the deployer. `workflow_ref` is the top-level
  # (caller) workflow, so jobs in the reusable _deploy-cloudrun.yml it calls match too, while any other workflow does not.
  deploy_workflow = "${var.github_repository}/.github/workflows/eval-deploy.yml"
}

resource "google_iam_workload_identity_pool_provider" "github" {
  project                            = var.project
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  attribute_condition = join(" && ", [
    "assertion.repository == '${var.github_repository}'",
    "assertion.ref == 'refs/heads/main'",
    "assertion.workflow_ref == '${local.deploy_workflow}@refs/heads/main'",
    "assertion.event_name in ['workflow_run', 'workflow_dispatch']",
    "assertion.environment == 'eval'",
  ])
  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository"    = "assertion.repository"
    "attribute.ref"           = "assertion.ref"
    "attribute.workflow_file" = "assertion.workflow_ref.extract('{file}@')"
  }
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deployer" {
  project      = var.project
  account_id   = "deployer-eval"
  display_name = "Onolys eval deployer"
  depends_on   = [google_project_service.api]
}

data "google_project" "this" {
  project_id = var.project
}

locals {
  # Pool resource prefix built from known values (not the computed pool .name) so the bindings are assertable in offline plans.
  wif_pool_root = "projects/${data.google_project.this.number}/locations/global/workloadIdentityPools"
}

resource "google_service_account_iam_member" "deployer_wif" {
  service_account_id = google_service_account.deployer.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${local.wif_pool_root}/${google_iam_workload_identity_pool.github.workload_identity_pool_id}/attribute.workflow_file/${local.deploy_workflow}"
}

locals {
  deployer_member = "serviceAccount:${google_service_account.deployer.email}"
  services = {
    worker  = module.environment.worker_service_name
    backend = module.environment.eval_backend_service_name
  }
  runtime_sas = {
    api    = module.environment.api_sa_email
    worker = module.environment.worker_sa_email
  }
}

module "deployer_access" {
  source = "../../../onolys/infra/modules/deployer-access"

  project                    = var.project
  region                     = var.region
  deployer_member            = local.deployer_member
  services                   = local.services
  runtime_sas                = local.runtime_sas
  firebase_project_get_title = "Firebase project get (deployer)"
  indexes_condition = {
    title       = "environment-database-only"
    description = "Only this isolated environment database"
    expression  = "resource.name.startsWith('${module.environment.firestore_db_resource}')"
  }

  depends_on = [google_project_service.api]
}

resource "google_artifact_registry_repository_iam_member" "writer" {
  project    = var.project
  location   = var.region
  repository = google_artifact_registry_repository.onolys.repository_id
  role       = "roles/artifactregistry.writer"
  member     = local.deployer_member
}

# Deployer grants moved into the shared deployer-access module; state is relocated, not recreated.
moved {
  from = google_cloud_run_v2_service_iam_member.deployer
  to   = module.deployer_access.google_cloud_run_v2_service_iam_member.deployer
}

moved {
  from = google_service_account_iam_member.deployer_runtime
  to   = module.deployer_access.google_service_account_iam_member.deployer_runtime
}

moved {
  from = google_project_iam_custom_role.firebase_project_get
  to   = module.deployer_access.google_project_iam_custom_role.firebase_project_get
}

moved {
  from = google_project_iam_member.deployer_firebase_project_get
  to   = module.deployer_access.google_project_iam_member.deployer_firebase_project_get
}

moved {
  from = google_project_iam_member.deployer
  to   = module.deployer_access.google_project_iam_member.deployer
}

moved {
  from = google_project_iam_member.deployer_indexes
  to   = module.deployer_access.google_project_iam_member.deployer_indexes
}

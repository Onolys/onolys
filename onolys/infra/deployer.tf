locals {
  deploy_workflow_name = local.is_prod ? "prod-deploy-prod.yml" : "prod-deploy-staging.yml"
  deploy_workflow      = "${var.github_repository}/.github/workflows/${local.deploy_workflow_name}"
  deploy_trigger = local.is_prod ? [
    "assertion.environment == 'production'",
    "((assertion.event_name == 'workflow_dispatch' && assertion.ref == 'refs/heads/main') || (assertion.event_name == 'push' && assertion.ref.matches('^refs/tags/v[^/]*$')))",
    ] : [
    "assertion.ref == 'refs/heads/main'",
    "assertion.event_name in ['workflow_run', 'workflow_dispatch']",
  ]
  # workflow_ref identifies the top-level release for both direct jobs and reusable Cloud Run jobs.
  deploy_condition = join(" && ", concat([
    "assertion.repository == '${var.github_repository}'",
    "assertion.workflow_ref == '${local.deploy_workflow}@' + assertion.ref",
  ], local.deploy_trigger))
}

resource "google_iam_workload_identity_pool" "github" {
  project                   = var.project
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
  depends_on                = [google_project_service.api]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  project                            = var.project
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  display_name                       = var.wif_provider_display_name
  attribute_condition                = local.deploy_condition
  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.workflow_file" = "assertion.workflow_ref.extract('{file}@')"
  }
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deployer" {
  project      = var.project
  account_id   = "deployer-${var.environment}"
  display_name = var.deployer_display_name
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
    api    = module.environment.api_service_name
    worker = module.environment.worker_service_name
    voice  = module.environment.voice_service_name
  }
  runtime_sas = {
    api    = module.environment.api_sa_email
    worker = module.environment.worker_sa_email
    voice  = module.environment.voice_sa_email
  }
}

module "deployer_access" {
  source = "./modules/deployer-access"

  project                          = var.project
  region                           = var.region
  deployer_member                  = local.deployer_member
  services                         = local.services
  runtime_sas                      = local.runtime_sas
  extra_project_roles              = local.is_prod ? [] : ["roles/firebasehosting.admin"]
  firebase_project_get_title       = var.firebase_project_get_title
  firebase_project_get_description = var.firebase_project_get_description
  indexes_condition = {
    title       = var.deployer_indexes_condition.title
    description = var.deployer_indexes_condition.description
    expression  = "resource.name.startsWith(${var.deployer_indexes_condition.quote}${module.environment.firestore_db_resource}${var.deployer_indexes_condition.quote})"
  }

  depends_on = [google_project_service.api]
}

resource "google_artifact_registry_repository_iam_member" "deployer" {
  project    = var.project
  location   = var.region
  repository = google_artifact_registry_repository.onolys.repository_id
  role       = var.deployer_registry_role
  member     = local.deployer_member
}

resource "google_artifact_registry_repository_iam_member" "reader" {
  for_each   = var.artifact_registry_reader_members
  project    = var.project
  location   = var.region
  repository = google_artifact_registry_repository.onolys.repository_id
  role       = "roles/artifactregistry.reader"
  member     = each.value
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

locals {
  service_readers = {
    for pair in setproduct(keys(local.services), var.cloud_run_reader_members) :
    "${pair[0]}:${pair[1]}" => { service = local.services[pair[0]], member = pair[1] }
  }
}

resource "google_cloud_run_v2_service_iam_member" "provenance_reader" {
  for_each = local.service_readers
  project  = var.project
  location = var.region
  name     = each.value.service
  role     = "roles/run.viewer"
  member   = each.value.member
}

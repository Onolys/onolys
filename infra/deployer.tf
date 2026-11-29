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
  attribute_condition                = format(var.wif_attribute_condition, var.github_repository)
  attribute_mapping                  = var.wif_attribute_mapping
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
  member             = "principalSet://iam.googleapis.com/${local.wif_pool_root}/${google_iam_workload_identity_pool.github.workload_identity_pool_id}/${replace(var.deployer_wif_principal, "{repository}", var.github_repository)}"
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

resource "google_cloud_run_v2_service_iam_member" "deployer" {
  for_each = local.services
  project  = var.project
  location = var.region
  name     = each.value
  role     = "roles/run.developer"
  member   = local.deployer_member
}

resource "google_service_account_iam_member" "deployer_runtime" {
  for_each           = local.runtime_sas
  service_account_id = "projects/${var.project}/serviceAccounts/${each.value}"
  role               = "roles/iam.serviceAccountUser"
  member             = local.deployer_member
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

resource "google_project_iam_custom_role" "firebase_project_get" {
  project     = var.project
  role_id     = "firebaseProjectGet"
  title       = var.firebase_project_get_title
  description = var.firebase_project_get_description
  permissions = ["firebase.projects.get"]
  depends_on  = [google_project_service.api]
}

resource "google_project_iam_member" "deployer_firebase_project_get" {
  project = var.project
  role    = google_project_iam_custom_role.firebase_project_get.name
  member  = local.deployer_member
}

resource "google_project_iam_member" "deployer" {
  for_each = toset([
    "roles/serviceusage.serviceUsageConsumer",
    "roles/firebasehosting.admin",
    "roles/firebaserules.admin",
  ])
  project = var.project
  role    = each.value
  member  = local.deployer_member
}

resource "google_project_iam_member" "deployer_indexes" {
  project = var.project
  role    = "roles/datastore.indexAdmin"
  member  = local.deployer_member
  condition {
    title       = var.deployer_indexes_condition.title
    description = var.deployer_indexes_condition.description
    expression  = "resource.name.startsWith(${var.deployer_indexes_condition.quote}${module.environment.firestore_db_resource}${var.deployer_indexes_condition.quote})"
  }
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

# Production keeps this tag-capable identity for the staging provenance resolver.
resource "google_service_account" "deployer_staging" {
  count        = local.is_prod ? 1 : 0
  project      = var.project
  account_id   = "deployer-staging"
  display_name = "Onolys GitHub deployer (staging + PR previews)"
}

resource "google_service_account_iam_member" "deployer_staging_wif" {
  count              = local.is_prod ? 1 : 0
  service_account_id = google_service_account.deployer_staging[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${local.wif_pool_root}/${google_iam_workload_identity_pool.github.workload_identity_pool_id}/attribute.repository/${var.github_repository}"
}

resource "google_project_iam_member" "deployer_staging_usage" {
  count   = local.is_prod ? 1 : 0
  project = var.project
  role    = "roles/serviceusage.serviceUsageConsumer"
  member  = "serviceAccount:${google_service_account.deployer_staging[0].email}"
}

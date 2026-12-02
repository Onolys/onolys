# Deployer service-account permissions shared by the product and eval roots. The caller owns the
# deployer account, workload identity and registry grants, and passes names and conditions explicitly.

variable "project" {
  type = string
}

variable "region" {
  type = string
}

variable "deployer_member" {
  description = "IAM member string of the deployer service account."
  type        = string
}

variable "services" {
  description = "Cloud Run service names the deployer may update, keyed by role."
  type        = map(string)
}

variable "runtime_sas" {
  description = "Runtime service account emails the deployer may act as, keyed by role."
  type        = map(string)
}

variable "hosting_api_keys_viewer" {
  description = "Grant the API Keys Viewer role required by the verified Hosting publish job."
  type        = bool
  default     = false
}

variable "firebase_project_get_title" {
  type = string
}

variable "firebase_project_get_description" {
  type    = string
  default = null
}

variable "indexes_condition" {
  description = "IAM condition limiting index administration to the environment's database."
  type        = object({ title = string, description = string, expression = string })
}

resource "google_cloud_run_v2_service_iam_member" "deployer" {
  for_each = var.services
  project  = var.project
  location = var.region
  name     = each.value
  role     = "roles/run.developer"
  member   = var.deployer_member
}

resource "google_service_account_iam_member" "deployer_runtime" {
  for_each           = var.runtime_sas
  service_account_id = "projects/${var.project}/serviceAccounts/${each.value}"
  role               = "roles/iam.serviceAccountUser"
  member             = var.deployer_member
}

resource "google_project_iam_custom_role" "firebase_project_get" {
  project     = var.project
  role_id     = "firebaseProjectGet"
  title       = var.firebase_project_get_title
  description = var.firebase_project_get_description
  permissions = ["firebase.projects.get"]
}

resource "google_project_iam_member" "deployer_firebase_project_get" {
  project = var.project
  role    = google_project_iam_custom_role.firebase_project_get.name
  member  = var.deployer_member
}

resource "google_project_iam_member" "deployer" {
  for_each = toset(concat([
    "roles/firebasehosting.admin",
    "roles/serviceusage.serviceUsageConsumer",
    "roles/firebaserules.admin",
  ], var.hosting_api_keys_viewer ? ["roles/serviceusage.apiKeysViewer"] : []))
  project = var.project
  role    = each.value
  member  = var.deployer_member
}

resource "google_project_iam_member" "deployer_indexes" {
  project = var.project
  role    = "roles/datastore.indexAdmin"
  member  = var.deployer_member

  condition {
    title       = var.indexes_condition.title
    description = var.indexes_condition.description
    expression  = var.indexes_condition.expression
  }
}

# Resource objects for plan assertions and permission audits.
output "firebase_project_get_role" {
  value = google_project_iam_custom_role.firebase_project_get
}

output "firebase_project_get_grant" {
  value = google_project_iam_member.deployer_firebase_project_get
}

output "project_grants" {
  description = "Project role grants keyed by role."
  value       = google_project_iam_member.deployer
}

output "indexes_grant" {
  value = google_project_iam_member.deployer_indexes
}

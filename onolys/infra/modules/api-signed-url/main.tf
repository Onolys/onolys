variable "project" {
  description = "Project that owns the API runtime service account."
  type        = string
}

variable "service_account" {
  description = "API runtime account that signs Cloud Storage V4 URLs as itself."
  type = object({
    name  = string
    email = string
  })
}

resource "google_project_iam_custom_role" "sign_blob" {
  project     = var.project
  role_id     = "apiSignedUrl"
  title       = "API signed URL creation"
  permissions = ["iam.serviceAccounts.signBlob"]
}

resource "google_service_account_iam_member" "sign_as_self" {
  service_account_id = var.service_account.name
  role               = google_project_iam_custom_role.sign_blob.name
  member             = "serviceAccount:${var.service_account.email}"

  lifecycle {
    create_before_destroy = true
  }
}

output "member" {
  description = "API runtime principal with the self-signing grant."
  value       = google_service_account_iam_member.sign_as_self.member
}

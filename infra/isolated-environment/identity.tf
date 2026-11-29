# Per-project staging identity (manage_identity = true).
# An external issuer is only referenced in AUTH_PROJECT and never changed by this root.
# Google sign-in (OAuth client) cannot be created by API: owner console step, see docs/implementation/isolated-environments.md.
locals {
  authorized_domains = ["localhost", "${var.project}.firebaseapp.com", "${var.project}.web.app", "${var.hosting_site_id}.web.app"]
}

resource "google_identity_platform_config" "this" {
  count              = var.manage_identity ? 1 : 0
  project            = var.project
  authorized_domains = local.authorized_domains
  sign_in {
    allow_duplicate_emails = false
    email {
      enabled           = true
      password_required = true
    }
    # Declared to match the API's defaults, otherwise every plan wants to remove them.
    phone_number {
      enabled = false
    }
  }
  multi_tenant {
    allow_tenants = false
  }
  depends_on = [google_firebase_project.this]
}

resource "google_firebase_web_app" "this" {
  count           = var.manage_identity ? 1 : 0
  provider        = google-beta
  project         = var.project
  display_name    = "onolys-${var.environment}"
  deletion_policy = "DELETE"
  depends_on      = [google_firebase_project.this]
}

data "google_firebase_web_app_config" "this" {
  count      = var.manage_identity ? 1 : 0
  provider   = google-beta
  project    = var.project
  web_app_id = google_firebase_web_app.this[0].app_id
}

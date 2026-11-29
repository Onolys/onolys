locals {
  authorized_domains    = var.authorized_domains
  identity_callback_uri = "${var.app_base_url}/auth/action"
  identity_policy_arguments = concat(
    ["python3", "${path.module}/scripts/identity-config.py", "--project", var.project, "--callback-uri", local.identity_callback_uri],
    flatten([for domain in local.authorized_domains : ["--add-domain", domain]]),
    flatten([for domain in local.retired_authorized_domains : ["--remove-domain", domain]]),
  )
  # Quote every argument so environment URLs/domains remain literal shell arguments.
  identity_policy_command = join(" ", [for arg in local.identity_policy_arguments : "'${replace(arg, "'", "'\\''")}'"])
  retired_authorized_domains = local.is_prod ? [
    "${var.app_staging_site_id}.web.app",
    "eval.onolys.com",
    "onolys-eval-staging.web.app",
    "onolys-eval-app.web.app",
    "admin.onolys.com",
    "onolys-admin.web.app",
    "onolys-admin-staging.web.app",
  ] : []
}

resource "google_identity_platform_config" "this" {
  project            = var.project
  authorized_domains = local.authorized_domains

  # The identity script preserves preview hosts while managing explicit additions/removals.
  lifecycle {
    ignore_changes = [authorized_domains]
  }

  sign_in {
    allow_duplicate_emails = false
    email {
      enabled           = true
      password_required = true
    }
    phone_number {
      enabled = false
    }
  }

  multi_tenant {
    allow_tenants = false
  }

  dynamic "client" {
    for_each = var.identity_client_defaults ? [1] : []
    content {
      permissions {
        disabled_user_signup   = false
        disabled_user_deletion = false
      }
    }
  }

  dynamic "mfa" {
    for_each = var.identity_client_defaults ? [1] : []
    content {
      state = "DISABLED"
    }
  }

  depends_on = [google_project_service.api, google_firebase_project.this]
}

resource "terraform_data" "identity_policy" {
  triggers_replace = [
    filesha256("${path.module}/scripts/identity-config.py"),
    google_identity_platform_config.this.id,
    join(",", local.authorized_domains),
    join(",", local.retired_authorized_domains),
    var.project,
    local.identity_callback_uri,
  ]

  provisioner "local-exec" {
    command = local.identity_policy_command
  }
}

resource "google_firebase_web_app" "this" {
  provider        = google-beta
  project         = var.project
  display_name    = var.firebase_web_app_display_name
  deletion_policy = "DELETE"
  depends_on      = [google_project_service.api, google_firebase_project.this]
}

data "google_firebase_web_app_config" "this" {
  provider   = google-beta
  project    = var.project
  web_app_id = google_firebase_web_app.this.app_id
}

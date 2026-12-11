locals {
  # Existing product secrets were enrolled before Terraform took ownership.
  typesafe_imports = var.adopt_typesafe_secret ? {
    TYPESAFE_API_KEY = "projects/${var.project}/secrets/typesafe-api-key-${var.environment}"
  } : {}
}

import {
  for_each = local.typesafe_imports
  to       = module.environment.module.secrets.google_secret_manager_secret.provider[each.key]
  id       = each.value
}

import {
  for_each = local.typesafe_imports
  to       = module.environment.module.secrets.google_secret_manager_secret_iam_member.worker_provider[each.key]
  id       = "${each.value} roles/secretmanager.secretAccessor serviceAccount:worker-${var.environment}@${var.project}.iam.gserviceaccount.com"
}

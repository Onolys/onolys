# Cloud Run shells. Terraform owns the shell, IAM and scaling; the deploy workflows own the image and, after first
# create, the container env and secret refs (ignore_changes). The env blocks below only seed a new service. Provider v6
# models `env` as a SET, so single entries cannot be ignored; the whole block is. Change live env or secret refs with
# a deploy (env_vars/flags) or `gcloud run services update`, not Terraform (see docs/reference/infra.md "Cloud Run ownership").

locals {
  # The product API uses ENV=staging for non-production deployments. Eval loads its routes
  # and STT providers from config/staging/.
  product_env = "staging"
  # Same-project Cloud Tasks and Scheduler reach internal ingress via the default run.app URL.
  worker_url = "https://onolys-worker-eval-${data.google_project.this.number}.${var.region}.run.app"
  # Deterministic run.app URL (same pattern as worker_url); the backend verifies Cloud Tasks OIDC against it.
  routes_env = [
    { name = "ROUTES_FILE", value = "config/${local.product_env}/routes.yaml" },
    # Names the "(prod)" default combo only; runs execute on ROUTES_FILE.
    { name = "PROD_ROUTES_FILE", value = "config/prod/routes.yaml" },
    { name = "DEFAULT_PRESET", value = var.default_preset },
  ]
  # Both eval services run the same app. Every queued task targets the private worker.
  shared_env = [
    { name = "ENV", value = local.product_env },
    { name = "GCP_PROJECT", value = var.project },
    { name = "REGION", value = var.region },
    { name = "AUTH_PROJECT", value = var.auth_project },
    { name = "AUDIO_BUCKET", value = module.core.bucket_name },
    { name = "DATASETS_BUCKET", value = var.datasets_bucket },
    { name = "TASKS_QUEUE", value = module.core.queue_name },
    { name = "TASKS_SA", value = module.core.tasks_invoker_sa_email },
    { name = "WORKER_URL", value = local.worker_url },
    { name = "TASKS_OIDC_AUDIENCE", value = local.worker_url },
    { name = "CORS_ORIGINS", value = join(",", var.cors_origins) },
    { name = "MAX_PER_PROVIDER", value = tostring(var.eval_max_per_provider) },
  ]
}

resource "google_cloud_run_v2_service" "worker" {
  project             = var.project
  location            = var.region
  name                = "onolys-worker-eval"
  ingress             = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  deletion_protection = false

  template {
    service_account                  = module.core.worker_sa_email
    timeout                          = "900s"
    max_instance_request_concurrency = var.worker_concurrency

    scaling {
      min_instance_count = 0
      max_instance_count = var.worker_max_instances
    }

    containers {
      image = var.placeholder_image

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }
        cpu_idle = true
      }

      env {
        name = "UID_HMAC_KEY"
        value_source {
          secret_key_ref {
            secret  = module.secrets.uid_hmac_secret_id
            version = var.secret_versions["UID_HMAC_KEY"]
          }
        }
      }
      env {
        name = "ALLOWED_EMAILS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.eval_allowed_emails.secret_id
            version = var.secret_versions["ALLOWED_EMAILS"]
          }
        }
      }
      dynamic "env" {
        for_each = local.shared_env
        content {
          name  = env.value.name
          value = env.value.value
        }
      }
      dynamic "env" {
        for_each = local.routes_env
        content {
          name  = env.value.name
          value = env.value.value
        }
      }
      dynamic "env" {
        for_each = local.worker_provider_secrets
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = module.secrets.provider_secret_ids[env.key]
              version = var.secret_versions[env.key]
            }
          }
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      template[0].containers[0].env, # deploy-owned: env and secret refs (provider v6 models env as a set, so it is ignored whole)
      template[0].revision,
      client,
      scaling, # service-level block the API fills with zeros (perpetual diff); per-revision scaling is set in template
      client_version,
      labels["commit-sha"], # set by CI (google-github-actions/deploy-cloudrun)
      labels["managed-by"], # set by CI
      template[0].labels["commit-sha"],
      template[0].labels["managed-by"],
      template[0].labels["goog-terraform-provisioned"],
    ]
  }

  depends_on = [
    module.secrets,
    google_secret_manager_secret_iam_member.eval_worker_allowed_emails,
  ]
}

resource "google_cloud_run_v2_service" "eval_backend" {
  project             = var.project
  location            = var.region
  name                = "onolys-eval-backend-eval"
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false

  template {
    # Same SA as the module's api (identical grants by construction).
    service_account                  = module.core.api_sa_email
    timeout                          = "60s"
    max_instance_request_concurrency = 20

    scaling {
      min_instance_count = 0 # Cloud Tasks wakes it
      max_instance_count = var.api_max_instances
    }

    containers {
      image = var.placeholder_image

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
        cpu_idle = true
      }

      env {
        name = "UID_HMAC_KEY"
        value_source {
          secret_key_ref {
            secret  = module.secrets.uid_hmac_secret_id
            version = var.secret_versions["UID_HMAC_KEY"]
          }
        }
      }
      env {
        name  = "BLOB_SIGNER_EMAIL"
        value = module.core.api_sa_email
      }
      env {
        name = "ALLOWED_EMAILS"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.eval_allowed_emails.secret_id
            version = var.secret_versions["ALLOWED_EMAILS"]
          }
        }
      }
      dynamic "env" {
        for_each = local.shared_env
        content {
          name  = env.value.name
          value = env.value.value
        }
      }
      dynamic "env" {
        for_each = local.routes_env
        content {
          name  = env.value.name
          value = env.value.value
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image,
      template[0].containers[0].env, # deploy-owned: env and secret refs (provider v6 models env as a set, so it is ignored whole)
      template[0].revision,
      client,
      scaling,
      client_version,
      labels["commit-sha"],
      labels["managed-by"],
      template[0].labels["commit-sha"],
      template[0].labels["managed-by"],
      template[0].labels["goog-terraform-provisioned"],
    ]
  }

  depends_on = [
    module.secrets,
    google_secret_manager_secret_iam_member.eval_allowed_emails,
  ]
}

# --- invokers ---
resource "google_cloud_run_v2_service_iam_member" "worker_tasks_invoker" {
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.worker.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${module.core.tasks_invoker_sa_email}"
}

# Auth is in-app (Firebase ID token + allowlist).
resource "google_cloud_run_v2_service_iam_member" "eval_backend_public" {
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.eval_backend.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

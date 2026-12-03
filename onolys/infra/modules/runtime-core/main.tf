# Runtime data plane shared by the product and eval environments: Firestore database, audio bucket,
# Cloud Tasks queue, server sweep, runtime service accounts and their data-plane IAM. Each caller passes
# its own project, names and CORS settings, so every environment keeps its own state and resources.

locals {
  firestore_db_resource = "projects/${google_firestore_database.db.project}/databases/${google_firestore_database.db.name}"
}

# --- Firestore (native, location is permanent; PITR off, no backups) ---
resource "google_firestore_database" "db" {
  project                           = var.project
  name                              = var.database_id
  location_id                       = var.region
  type                              = "FIRESTORE_NATIVE"
  point_in_time_recovery_enablement = "POINT_IN_TIME_RECOVERY_DISABLED"
  delete_protection_state           = var.delete_protection ? "DELETE_PROTECTION_ENABLED" : "DELETE_PROTECTION_DISABLED"
  deletion_policy                   = var.delete_protection ? "ABANDON" : "DELETE"
}

# Keep the audio bucket and its grants until the session bucket cutover.
resource "google_storage_bucket" "audio" {
  project                     = var.project
  name                        = var.audio_bucket_name
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  versioning {
    enabled = false
  }

  soft_delete_policy {
    retention_duration_seconds = 0
  }

  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      age            = 1
      matches_prefix = ["uploads/"]
    }
  }

  cors {
    origin          = var.cors_origins
    method          = ["PUT", "HEAD"]
    response_header = var.cors_response_headers
    max_age_seconds = 3600
  }
}

resource "google_storage_bucket" "sessions" {
  project                     = var.project
  name                        = var.session_bucket_name
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false

  versioning {
    enabled = false
  }

  soft_delete_policy {
    retention_duration_seconds = 0
  }

  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      age            = 1
      matches_prefix = ["uploads/"]
    }
  }

  cors {
    origin          = var.cors_origins
    method          = ["PUT", "HEAD"]
    response_header = var.cors_response_headers
    max_age_seconds = 3600
  }
}

# --- Cloud Tasks queue ---
resource "google_cloud_tasks_queue" "steps" {
  project  = var.project
  location = var.region
  name     = "steps-${var.env}"

  rate_limits {
    max_dispatches_per_second = 5
    max_concurrent_dispatches = var.worker_concurrency * var.worker_max_instances
  }

  retry_config {
    max_attempts = 2
    min_backoff  = "5s"
    max_backoff  = "30s"
  }
}

# --- Server sweep ---
# Settles stale sessions, resumes stuck deletions and repairs leaked run slots without anyone
# reading the page. Same OIDC as Cloud Tasks (tasks-invoker SA, audience = worker URL); the SA
# already holds run.invoker on the worker. Idempotent and bounded: a missed or doubled tick is
# harmless. Needs cloudscheduler.googleapis.com in the caller's root.
resource "google_cloud_scheduler_job" "sweep" {
  project          = var.project
  region           = var.region
  name             = "sweep-${var.env}"
  description      = "Onolys server sweep: stale sessions, stuck deletes, leaked run slots"
  schedule         = "*/15 * * * *"
  time_zone        = "Etc/UTC"
  attempt_deadline = "180s"

  retry_config {
    retry_count = 1
  }

  http_target {
    http_method = "POST"
    uri         = "${var.worker_url}/tasks/sweep"

    oidc_token {
      service_account_email = google_service_account.tasks_invoker.email
      audience              = var.worker_url
    }
  }

  # Ordering only: the invoker grant lives with the worker service in the caller.
  lifecycle {
    precondition {
      condition     = var.worker_invoker_grant_id != ""
      error_message = "The worker invoker grant id must not be empty."
    }
  }
}

# --- Service accounts ---
resource "google_service_account" "api" {
  project      = var.project
  account_id   = "api-${var.env}"
  display_name = "Onolys api (${var.env})"
}

resource "google_service_account" "worker" {
  project      = var.project
  account_id   = "worker-${var.env}"
  display_name = "Onolys worker (${var.env})"
}

resource "google_service_account" "tasks_invoker" {
  project      = var.project
  account_id   = "tasks-invoker-${var.env}"
  display_name = "Onolys Cloud Tasks invoker (${var.env})"
}

locals {
  runtime_sas = {
    api    = google_service_account.api.email
    worker = google_service_account.worker.email
  }
}

# datastore.user limited to this env's database by IAM condition on the resource name.
resource "google_project_iam_member" "datastore_user" {
  for_each = local.runtime_sas
  project  = var.project
  role     = "roles/datastore.user"
  member   = "serviceAccount:${each.value}"

  condition {
    title       = "firestore-${var.env}-only"
    description = "Only the ${var.database_id} database"
    expression  = "resource.name == \"${local.firestore_db_resource}\""
  }
}

resource "google_storage_bucket_iam_member" "object_admin" {
  for_each = local.runtime_sas
  bucket   = google_storage_bucket.audio.name
  role     = "roles/storage.objectAdmin"
  member   = "serviceAccount:${each.value}"
}

resource "google_storage_bucket_iam_member" "session_object_admin" {
  for_each = local.runtime_sas
  bucket   = google_storage_bucket.sessions.name
  role     = "roles/storage.objectAdmin"
  member   = "serviceAccount:${each.value}"
}

resource "google_cloud_tasks_queue_iam_member" "enqueuer" {
  for_each = local.runtime_sas
  project  = var.project
  location = var.region
  name     = google_cloud_tasks_queue.steps.name
  role     = "roles/cloudtasks.enqueuer"
  member   = "serviceAccount:${each.value}"
}

resource "google_service_account_iam_member" "tasks_invoker_user" {
  for_each           = local.runtime_sas
  service_account_id = google_service_account.tasks_invoker.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${each.value}"
}

module "api_signed_url" {
  source = "../api-signed-url"

  project         = var.project
  service_account = google_service_account.api
}

# Status stubs of discarded uploads expire 7 days after the failure via Firestore TTL on `expire_at`;
# other status docs never set it.
resource "google_firestore_field" "session_status_ttl" {
  project    = var.project
  database   = google_firestore_database.db.name
  collection = "session_status"
  field      = "expire_at"

  ttl_config {}
}

resource "google_project_iam_member" "worker_speech_client" {
  project = var.project
  role    = "roles/speech.client"
  member  = "serviceAccount:${google_service_account.worker.email}"
}

# Speech-to-Text service agent reads audio from the bucket.
resource "google_project_service_identity" "speech" {
  provider = google-beta
  project  = var.project
  service  = "speech.googleapis.com"
}

resource "google_storage_bucket_iam_member" "stt_agent_viewer" {
  bucket = google_storage_bucket.audio.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_project_service_identity.speech.email}"

  dynamic "condition" {
    for_each = var.speech_object_prefix == null ? [] : [var.speech_object_prefix]
    content {
      title       = "speech-audio-prefix"
      description = "Speech reads only this environment's configured upload prefix"
      expression  = "resource.name.startsWith('projects/_/buckets/${google_storage_bucket.audio.name}/objects/${condition.value}')"
    }
  }
}

resource "google_storage_bucket_iam_member" "session_stt_agent_viewer" {
  bucket = google_storage_bucket.sessions.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_project_service_identity.speech.email}"

  dynamic "condition" {
    for_each = var.speech_object_prefix == null ? [] : [var.speech_object_prefix]
    content {
      title       = "speech-session-prefix"
      description = "Speech reads only this environment's configured upload prefix"
      expression  = "resource.name.startsWith('projects/_/buckets/${google_storage_bucket.sessions.name}/objects/${condition.value}')"
    }
  }
}

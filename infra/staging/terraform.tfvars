# Non-secret source values. Keep deployed git_sha/llm_* overrides in ignored live.tfvars.
environment       = "staging"
project           = "onolys-staging"
region            = "us-central1"
hosting_site_id   = "onolys-staging-app"
audio_bucket_name = "onolys-staging-audio"
auth_project      = "onolys-staging"
app_base_url      = "https://onolys-staging-app.web.app"
cors_origins = [
  "https://onolys-staging-app.web.app",
  "http://localhost:5173",
]
apis = [
  "serviceusage.googleapis.com",
  "cloudresourcemanager.googleapis.com",
  "iam.googleapis.com",
  "iamcredentials.googleapis.com",
  "sts.googleapis.com",
  "run.googleapis.com",
  "artifactregistry.googleapis.com",
  "firestore.googleapis.com",
  "cloudtasks.googleapis.com",
  "cloudscheduler.googleapis.com",
  "secretmanager.googleapis.com",
  "identitytoolkit.googleapis.com",
  "firebase.googleapis.com",
  "firebasehosting.googleapis.com",
  "firebaserules.googleapis.com",
  "speech.googleapis.com",
  "aiplatform.googleapis.com",
  "logging.googleapis.com",
  "monitoring.googleapis.com",
  "generativelanguage.googleapis.com",
]
registry_description             = "Onolys staging images"
wif_attribute_condition          = "assertion.repository=='%s' && assertion.ref=='refs/heads/main'"
wif_provider_display_name        = null
deployer_display_name            = "Onolys staging deployer"
deployer_wif_principal           = "attribute.repository/{repository}"
deployer_registry_role           = "roles/artifactregistry.writer"
firebase_project_get_title       = "Firebase project get (deployer)"
firebase_project_get_description = null
authorized_domains = [
  "localhost",
  "onolys-staging.firebaseapp.com",
  "onolys-staging.web.app",
  "onolys-staging-app.web.app",
]
identity_client_defaults      = false
firebase_web_app_display_name = "onolys-staging"
worker_concurrency            = 2
worker_max_instances          = 3
api_min_instances             = 0
api_max_instances             = 3
alerts_enabled                = false
enable_pr_previews            = true
resend_secret_wired           = false
git_sha                       = "unset"
llm_provider                  = null
llm_model                     = null
llm_effort                    = null
wif_attribute_mapping = {
  "google.subject"       = "assertion.sub"
  "attribute.repository" = "assertion.repository"
  "attribute.ref"        = "assertion.ref"
}
deployer_indexes_condition = {
  title       = "environment-database-only"
  description = "Only this isolated environment database"
  quote       = "'"
}
cloud_run_reader_members = ["serviceAccount:deployer-staging@onolys.iam.gserviceaccount.com"]
artifact_registry_reader_members = [
  "serviceAccount:deployer-staging@onolys.iam.gserviceaccount.com",
  "serviceAccount:deployer-prod@onolys.iam.gserviceaccount.com",
  "serviceAccount:service-1054076260967@serverless-robot-prod.iam.gserviceaccount.com",
]

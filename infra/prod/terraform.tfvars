# Non-secret source values. Keep deployed git_sha/llm_* overrides in ignored live.tfvars.
environment       = "prod"
project           = "onolys"
region            = "us-central1"
hosting_site_id   = "onolys-app"
audio_bucket_name = "onolys-audio-prod"
auth_project      = "onolys"
app_base_url      = "https://app.onolys.com"
custom_domain     = "app.onolys.com"
cors_origins = [
  "https://app.onolys.com",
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
  "storage.googleapis.com",
  "cloudbilling.googleapis.com",
  "billingbudgets.googleapis.com",
  "policytroubleshooter.googleapis.com",
]
registry_description             = "Onolys api/worker images"
wif_attribute_condition          = "assertion.repository=='%s'"
wif_provider_display_name        = "GitHub OIDC"
deployer_display_name            = "Onolys GitHub deployer (prod)"
deployer_wif_principal           = "attribute.environment/production"
deployer_registry_role           = "roles/artifactregistry.reader"
firebase_project_get_title       = "Firebase project get (deployers)"
firebase_project_get_description = "Read the Firebase project; required by firebase-tools deploy."
authorized_domains = [
  "localhost",
  "onolys.firebaseapp.com",
  "onolys.web.app",
  "app.onolys.com",
  "onolys-app.web.app",
]
identity_client_defaults      = true
firebase_web_app_display_name = "onolys-app"
worker_concurrency            = 2
worker_max_instances          = 3
api_min_instances             = 1
api_max_instances             = 10
alerts_enabled                = true
enable_pr_previews            = false
resend_secret_wired           = false
git_sha                       = "unset"
llm_provider                  = ""
llm_model                     = ""
llm_effort                    = ""
wif_attribute_mapping = {
  "google.subject"             = "assertion.sub"
  "attribute.repository"       = "assertion.repository"
  "attribute.ref"              = "assertion.ref"
  "attribute.environment"      = "assertion.environment"
  "attribute.workflow_ref"     = "assertion.job_workflow_ref"
  "attribute.repository_owner" = "assertion.repository_owner"
}
deployer_indexes_condition = {
  title       = "firestore-prod-only"
  description = "Only the (default) database"
  quote       = "\""
}

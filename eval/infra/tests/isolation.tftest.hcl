# Offline plans only: mocked provider responses never contact GCP or a backend.
mock_provider "google" {}
mock_provider "google-beta" {}

override_data {
  target = module.environment.data.google_project.this
  values = { number = "976672392004" }
}

override_data {
  target = data.google_project.this
  values = { number = "976672392004" }
}

variables {
  project             = "onolys-eval"
  hosting_site_id     = "onolys-eval-app"
  session_bucket_name = "onolys-eval-sessions"
}

run "eval_project_with_own_identity" {
  command = plan
  assert {
    condition     = output.project == "onolys-eval" && output.auth_project == "onolys-eval"
    error_message = "Eval signs in through its own project, never the production onolys project."
  }
  assert {
    condition     = output.eval_backend_service_name == "onolys-eval-backend-eval" && output.worker_service_name == "onolys-worker-eval"
    error_message = "Eval creates only its backend and worker services."
  }
  assert {
    condition     = output.database_id == "(default)"
    error_message = "Eval uses only the default Firestore database."
  }
  assert {
    condition     = output.audio_bucket == "onolys-eval-audio" && output.datasets_bucket == "onolys-eval-datasets"
    error_message = "Default eval buckets must be newly owned by the eval project."
  }
  assert {
    condition     = output.session_bucket == "onolys-eval-sessions"
    error_message = "Eval must expose its own session bucket."
  }
  assert {
    condition = google_iam_workload_identity_pool_provider.github.attribute_condition == join(" && ", [
      "assertion.repository == 'Onolys/onolys'",
      "assertion.ref == 'refs/heads/main'",
      "assertion.workflow_ref == 'Onolys/onolys/.github/workflows/eval-deploy.yml@refs/heads/main'",
      "assertion.event_name in ['workflow_run', 'workflow_dispatch']",
      "assertion.environment == 'eval'",
    ])
    error_message = "The general deployer trusts only eval jobs from the eval release workflow on main."
  }
  assert {
    condition     = endswith(google_service_account_iam_member.deployer_wif.member, "/attribute.workflow_file/Onolys/onolys/.github/workflows/eval-deploy.yml")
    error_message = "Only the eval-deploy workflow may impersonate the deployer, not every workflow in the repository."
  }
  assert {
    condition = toset(keys(module.deployer_access.project_grants)) == toset([
      "roles/firebasehosting.admin",
      "roles/firebaserules.admin",
      "roles/serviceusage.apiKeysViewer",
      "roles/serviceusage.serviceUsageConsumer",
    ])
    error_message = "The eval deployer must have the project roles for Firestore and Hosting releases."
  }
}

run "external_datasets_are_reference_only" {
  command = plan
  variables {
    datasets_source_bucket = "onolys-eval-data-external"
  }
  assert {
    condition     = length(google_storage_bucket.datasets) == 0 && length(google_storage_bucket_iam_member.datasets_reader) == 0 && output.datasets_bucket == "onolys-eval-data-external"
    error_message = "External dataset ownership/IAM must stay outside this state."
  }
}

run "reject_other_projects" {
  command = plan
  variables {
    project = "onolys"
  }
  expect_failures = [var.project]
}

run "never_manage_external_identity" {
  command = plan
  variables {
    auth_project    = "onolys"
    manage_identity = true
  }
  expect_failures = [var.manage_identity]
}

run "eval_manages_its_own_identity_and_domain" {
  command = plan
  variables {
    manage_identity = true
  }
  assert {
    condition     = length(google_identity_platform_config.this) == 1 && length(google_firebase_web_app.this) == 1
    error_message = "Eval creates its own Identity Platform config and Firebase web app."
  }
  assert {
    condition     = contains(google_identity_platform_config.this[0].authorized_domains, "eval.onolys.com") && contains(google_identity_platform_config.this[0].authorized_domains, "onolys-eval-app.web.app")
    error_message = "Eval authorizes its own site and eval.onolys.com."
  }
  assert {
    condition     = length(google_identity_platform_config.this[0].client) == 1 && google_identity_platform_config.this[0].client[0].permissions[0].disabled_user_signup == true
    error_message = "Eval disables self sign-up; accounts are created by the operator script."
  }
  assert {
    condition     = google_firebase_hosting_custom_domain.eval.custom_domain == "eval.onolys.com"
    error_message = "eval.onolys.com is a custom domain of the eval site."
  }
  assert {
    condition     = contains(output.eval_cors_origins, "https://eval.onolys.com") && contains(output.eval_cors_origins, "https://onolys-eval-app.web.app")
    error_message = "Eval backend CORS must allow the eval custom domain and the Hosting site."
  }
}

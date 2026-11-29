# Temporary state address handover for both existing environment states.
# Remove only after separately authorized plans/applies verify both migrations.

moved {
  from = module.prod
  to   = module.environment
}

moved {
  from = google_firebase_hosting_site.app
  to   = google_firebase_hosting_site.this
}

moved {
  from = google_firebase_project.this
  to   = google_firebase_project.this[0]
}

moved {
  from = google_identity_platform_config.default
  to   = google_identity_platform_config.this[0]
}

moved {
  from = google_identity_platform_config.this[0]
  to   = google_identity_platform_config.this
}

moved {
  from = google_firebase_web_app.app
  to   = google_firebase_web_app.this[0]
}

moved {
  from = google_firebase_web_app.this[0]
  to   = google_firebase_web_app.this
}

moved {
  from = google_service_account.deployer_prod
  to   = google_service_account.deployer
}

moved {
  from = google_service_account_iam_member.deployer_prod_wif
  to   = google_service_account_iam_member.deployer_wif
}

moved {
  from = google_cloud_run_v2_service_iam_member.deployer_prod_developer
  to   = google_cloud_run_v2_service_iam_member.deployer
}

moved {
  from = google_service_account_iam_member.deployer_prod_runtime_user
  to   = google_service_account_iam_member.deployer_runtime
}

moved {
  from = google_artifact_registry_repository_iam_member.deployer_prod_reader
  to   = google_artifact_registry_repository_iam_member.writer
}

moved {
  from = google_artifact_registry_repository_iam_member.writer
  to   = google_artifact_registry_repository_iam_member.deployer
}

moved {
  from = google_project_iam_member.deployer_prod_firebase_project_get
  to   = google_project_iam_member.deployer_firebase_project_get
}

moved {
  from = google_project_iam_member.deployer_prod_usage
  to   = google_project_iam_member.deployer["roles/serviceusage.serviceUsageConsumer"]
}

moved {
  from = google_project_iam_member.deployer_prod_hosting
  to   = google_project_iam_member.deployer["roles/firebasehosting.admin"]
}

moved {
  from = google_project_iam_member.deployer_prod_rules_admin
  to   = google_project_iam_member.deployer["roles/firebaserules.admin"]
}

moved {
  from = google_project_iam_member.deployer_prod_index_admin
  to   = google_project_iam_member.deployer_indexes
}

moved {
  from = google_service_account.deployer_staging
  to   = google_service_account.deployer_staging[0]
}

moved {
  from = google_service_account_iam_member.deployer_staging_wif
  to   = google_service_account_iam_member.deployer_staging_wif[0]
}

moved {
  from = google_project_iam_member.deployer_staging_usage
  to   = google_project_iam_member.deployer_staging_usage[0]
}

moved {
  from = google_firebase_hosting_custom_domain.app
  to   = google_firebase_hosting_custom_domain.app[0]
}

moved {
  from = google_monitoring_notification_channel.owner_email
  to   = google_monitoring_notification_channel.owner_email[0]
}

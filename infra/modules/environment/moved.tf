# Historical optional service instances became unconditional singletons.
# These compose with the root module.prod -> module.environment move.

moved {
  from = google_cloud_run_v2_service.api[0]
  to   = google_cloud_run_v2_service.api
}

moved {
  from = google_cloud_run_v2_service_iam_member.api_public[0]
  to   = google_cloud_run_v2_service_iam_member.api_public
}

moved {
  from = google_service_account.voice[0]
  to   = google_service_account.voice
}

moved {
  from = google_project_iam_member.voice_aiplatform_user[0]
  to   = google_project_iam_member.voice_aiplatform_user
}

moved {
  from = google_project_iam_member.voice_datastore_user[0]
  to   = google_project_iam_member.voice_datastore_user
}

moved {
  from = google_secret_manager_secret_iam_member.voice_hmac[0]
  to   = google_secret_manager_secret_iam_member.voice_hmac
}

moved {
  from = google_cloud_run_v2_service.voice[0]
  to   = google_cloud_run_v2_service.voice
}

moved {
  from = google_cloud_run_v2_service_iam_member.voice_public[0]
  to   = google_cloud_run_v2_service_iam_member.voice_public
}

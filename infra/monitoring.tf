# Owner notification channel: needs a one-time verification click in the owner's mailbox.
resource "google_monitoring_notification_channel" "owner_email" {
  count        = local.is_prod ? 1 : 0
  project      = var.project
  display_name = "Onolys owner email"
  type         = "email"

  labels = {
    email_address = var.alert_email
  }

  depends_on = [google_project_service.api]
}

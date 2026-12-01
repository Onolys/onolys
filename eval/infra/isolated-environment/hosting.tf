module "hosting_publisher" {
  source            = "../../../onolys/infra/modules/hosting-publisher"
  project           = var.project
  project_number    = data.google_project.this.number
  github_repository = var.github_repository
  production        = false

  depends_on = [google_project_service.api]
}

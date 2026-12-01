module "hosting_publisher" {
  count             = local.is_prod ? 1 : 0
  source            = "./modules/hosting-publisher"
  project           = var.project
  project_number    = data.google_project.this.number
  github_repository = var.github_repository
  production        = true

  depends_on = [google_project_service.api]
}

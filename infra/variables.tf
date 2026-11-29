variable "environment" {
  type = string
  validation {
    condition     = contains(["prod", "staging"], var.environment)
    error_message = "Environment must be prod or staging."
  }
}

variable "project" {
  type = string
  validation {
    condition     = var.project == (var.environment == "prod" ? "onolys" : "onolys-staging")
    error_message = "Project must match environment: onolys for prod, onolys-staging for staging."
  }
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "hosting_site_id" {
  type = string
}

variable "audio_bucket_name" {
  type = string
}

variable "auth_project" {
  type = string
  validation {
    condition     = coalesce(var.auth_project, var.project) == var.project
    error_message = "Identity management requires auth_project to equal this runtime project."
  }
}

variable "app_base_url" {
  type = string
}

variable "cors_origins" {
  type = list(string)
}

variable "apis" {
  type = set(string)
}

variable "registry_description" {
  type = string
}

variable "github_repository" {
  type    = string
  default = "Onolys/onolys"
}

variable "wif_attribute_condition" {
  type = string
}

variable "wif_attribute_mapping" {
  type = map(string)
}

variable "wif_provider_display_name" {
  type    = string
  default = null
}

variable "deployer_display_name" {
  type = string
}

variable "deployer_wif_principal" {
  type = string
}

variable "deployer_registry_role" {
  type = string
}

variable "firebase_project_get_title" {
  type = string
}

variable "firebase_project_get_description" {
  type    = string
  default = null
}

variable "deployer_indexes_condition" {
  type = object({ title = string, description = string, quote = string })
}

variable "custom_domain" {
  description = "Custom Hosting domain for the app; null means none."
  type        = string
  default     = null
}

variable "authorized_domains" {
  type = list(string)
}

variable "identity_client_defaults" {
  type    = bool
  default = false
}

variable "firebase_web_app_display_name" {
  type = string
}

variable "worker_concurrency" {
  type    = number
  default = 2
}

variable "worker_max_instances" {
  type    = number
  default = 3
}

variable "api_min_instances" {
  type    = number
  default = 0
}

variable "api_max_instances" {
  type    = number
  default = 3
}

variable "default_preset" {
  type    = string
  default = "default"
}

variable "eval_cap_day" {
  type    = number
  default = 10
}

variable "alerts_enabled" {
  type    = bool
  default = false
}

variable "alert_email" {
  type    = string
  default = "tejitpabari99@gmail.com"
}

variable "app_staging_site_id" {
  type    = string
  default = "onolys-app-staging"
}

variable "artifact_registry_reader_members" {
  type    = set(string)
  default = []
}

variable "cloud_run_reader_members" {
  type    = set(string)
  default = []
}

variable "enable_pr_previews" {
  type    = bool
  default = false
}

variable "placeholder_image" {
  type    = string
  default = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "git_sha" {
  type    = string
  default = "unset"
}

variable "llm_provider" {
  type    = string
  default = null
}

variable "llm_model" {
  type    = string
  default = null
}

variable "llm_effort" {
  type    = string
  default = null
}

variable "stt_secrets" {
  type    = map(string)
  default = {}
}

variable "llm_secrets" {
  type = map(string)
  default = {
    GEMINI_API_KEY    = "gemini-api-key"
    ANTHROPIC_API_KEY = "anthropic-api-key"
    OPENAI_API_KEY    = "openai-api-key"
  }
}

variable "resend_secret_wired" {
  type    = bool
  default = false
  validation {
    condition     = !var.resend_secret_wired || (var.app_base_url != "" && coalesce(var.auth_project, var.project) == var.project)
    error_message = "Auth email requires app_base_url and identity in this runtime project."
  }
}

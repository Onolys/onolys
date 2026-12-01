variable "project" {
  type = string
}

variable "region" {
  type = string
}

variable "env" {
  description = "Environment name: staging or prod."
  type        = string
  validation {
    condition     = contains(["staging", "prod"], var.env)
    error_message = "env must be staging or prod."
  }
}

variable "delete_protection" {
  description = "Firestore delete protection (on for prod)."
  type        = bool
  default     = false
}

variable "cors_origins" {
  description = "Browser origins allowed to PUT to the audio bucket via signed URLs."
  type        = list(string)
}

variable "worker_concurrency" {
  type = number
}

variable "worker_max_instances" {
  description = "Queue max_concurrent_dispatches = worker_concurrency x worker_max_instances."
  type        = number
}

variable "secret_versions" {
  description = "Secret Manager version numbers keyed by the Cloud Run environment variable name."
  type        = map(string)
  nullable    = false
  validation {
    condition     = alltrue([for version in values(var.secret_versions) : can(regex("^[1-9][0-9]*$", version))])
    error_message = "Secret Manager versions must be positive integer version IDs."
  }
  validation {
    condition     = length(setsubtract(local.required_secret_versions, keys(var.secret_versions))) == 0
    error_message = "Provide a Secret Manager version for each wired secret. Missing: ${join(", ", sort(tolist(setsubtract(local.required_secret_versions, keys(var.secret_versions)))))}."
  }
}

variable "llm_secrets" {
  description = "Env-var name to BASE secret id for LLM provider keys; the module creates `<base>-<env>`."
  type        = map(string)
}

variable "stt_secrets" {
  description = "Env-var name to BASE secret id for STT provider keys (worker only); the module creates `<base>-<env>`."
  type        = map(string)
  default     = {}
}

variable "placeholder_image" {
  description = "Public image used until CI deploys the real one (image is ignored after create)."
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "api_min_instances" {
  description = "Min instances for the public api Cloud Run service (0 = scale to zero). Prod sets 1 to avoid cold starts."
  type        = number
  default     = 0
}

variable "api_max_instances" {
  type    = number
  default = 3
}

variable "session_cap_day" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "ai_cap_day" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "default_preset" {
  description = "Default preset name in the routes file."
  type        = string
  default     = "default"
}

variable "git_sha" {
  description = "Initial GIT_SHA env value; CI overwrites it at deploy."
  type        = string
  default     = "unset"
}

variable "llm_provider" {
  description = "LLM_PROVIDER env on api and worker; CI (deploy workflows) sets it on every deploy, so pass the live value to keep plans quiet. null omits the env var."
  type        = string
  default     = null
}

variable "llm_model" {
  description = "LLM_MODEL env on api and worker (see llm_provider). null omits the env var."
  type        = string
  default     = null
}

variable "llm_effort" {
  description = "LLM_EFFORT env on api and worker (see llm_provider). null omits the env var."
  type        = string
  default     = null
}

variable "alerts_enabled" {
  description = "Create the failure alert policies (prod true; staging via staging_alerts)."
  type        = bool
  default     = false
}

variable "notification_channel_ids" {
  description = "Monitoring notification channel ids for the failure alerts."
  type        = list(string)
  default     = []
}

variable "voice_max_instances" {
  description = "Voice relay max instances (concurrency 10 each)."
  type        = number
  default     = 3
}

variable "ai_max_seconds" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "ai_warn_seconds" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "ai_min_seconds" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "ai_tolerance_seconds" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "ai_mismatch_min_seconds" {
  description = "Relay/upload duration mismatch tolerated up to max(this, ai_mismatch_pct % of the relay duration); beyond it the session stops as our error. Null omits the env var (Settings default)."
  type        = number
  default     = null
}

variable "ai_mismatch_pct" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "ai_abandon_count_seconds" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "ai_reconnect_seconds" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = number
  default     = null
}

variable "ai_mic_gate" {
  description = "Override of the app default (Settings); null omits the env var."
  type        = bool
  default     = null
}

variable "app_base_url" {
  description = "Public web app origin used in auth-email links by the api and activated reset-email worker."
  type        = string
}

variable "email_from" {
  description = "From header for auth emails (api and activated worker EMAIL_FROM)."
  type        = string
  default     = "Onolys <no-reply@onolys.com>"
}

variable "resend_secret_wired" {
  description = "Wire RESEND_API_KEY on the api and worker via secret_key_ref, plus worker email settings and IAM. Keep false until the owner has seeded a version of resend-api-key-<env> (a revision fails to start if the secret has no version)."
  type        = bool
  default     = false
}

variable "audio_bucket_name" {
  description = "Globally unique audio bucket name."
  type        = string
}

variable "auth_project" {
  description = "Firebase identity project for ID-token verification; null preserves the runtime project. Auth-email IAM remains local to the runtime project."
  type        = string
  default     = null
}

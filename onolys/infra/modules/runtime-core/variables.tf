variable "project" {
  type = string
}

variable "region" {
  type = string
}

variable "env" {
  description = "Environment name; suffix of the queue, sweep job, service accounts and IAM condition titles."
  type        = string
}

variable "database_id" {
  description = "Firestore database id."
  type        = string
  default     = "(default)"
}

variable "delete_protection" {
  description = "Firestore deletion protection; protected databases are abandoned on removal."
  type        = bool
  default     = false
}

variable "audio_bucket_name" {
  description = "Globally unique audio bucket name."
  type        = string
}

variable "session_bucket_name" {
  description = "Globally unique session storage bucket name."
  type        = string
}

variable "cors_origins" {
  description = "Browser origins allowed to PUT to the audio bucket via signed URLs."
  type        = list(string)
}

variable "cors_response_headers" {
  description = "Response headers the audio bucket CORS rule exposes."
  type        = list(string)
  default     = ["Content-Type", "x-goog-content-length-range"]
}

variable "worker_concurrency" {
  type = number
}

variable "worker_max_instances" {
  description = "Queue max_concurrent_dispatches = worker_concurrency x worker_max_instances."
  type        = number
}

variable "worker_url" {
  description = "Deterministic run.app URL of the private worker: the sweep job target and OIDC audience."
  type        = string
}

variable "worker_invoker_grant_id" {
  description = "Id of the run.invoker grant for the tasks-invoker account on the worker. The sweep job is created only after it exists."
  type        = string
  default     = null
}

variable "speech_object_prefix" {
  description = "Audio-object prefix readable by the Speech service agent; null grants the whole bucket."
  type        = string
  default     = null
}

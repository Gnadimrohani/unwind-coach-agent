variable "project_id" {
  description = "Google Cloud project ID for deploying Unwind Coach Agent (use a sandbox/demo project)."
  type        = string
}

variable "region" {
  description = "Google Cloud region for Cloud Run, Artifact Registry, and Vertex AI."
  type        = string
  default     = "us-central1"
}

variable "service_name" {
  description = "Cloud Run service and Artifact Registry identifier."
  type        = string
  default     = "unwind-coach-agent"
}

variable "container_image" {
  description = "Container image URI pushed to Artifact Registry."
  type        = string
  default     = "us-central1-docker.pkg.dev/example-project/unwind-coach-agent/unwind-coach-agent:latest"
}

variable "use_vertex_ai" {
  description = "When true, uses Vertex AI via ADC instead of a Gemini API key."
  type        = bool
  default     = true
}

variable "fast_model" {
  description = "Gemini model for fast routing, First Gear mapping, and RAIN guidance."
  type        = string
  default     = "gemini-3.5-flash"
}

variable "reasoning_model" {
  description = "Gemini model for Second Gear disenchantment and longitudinal reflection."
  type        = string
  default     = "gemini-3.1-pro-preview"
}

variable "enable_cloud_dlp" {
  description = "Enable Google Cloud DLP API for PII redaction in logs and memory."
  type        = bool
  default     = true
}

variable "enable_cloud_trace" {
  description = "Enable Google Cloud Trace OpenTelemetry span export."
  type        = bool
  default     = true
}

resource "google_artifact_registry_repository" "agent_repo" {
  location      = var.region
  repository_id = var.service_name
  description   = "Container registry for Unwind Coach Agent builds"
  format        = "DOCKER"
  project       = var.project_id

  depends_on = [google_project_service.enabled_apis]
}

resource "google_cloud_run_v2_service" "unwind_coach" {
  name     = var.service_name
  location = var.region
  project  = var.project_id
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.agent_runtime.email

    scaling {
      min_instance_count = 0
      max_instance_count = 5
    }

    containers {
      image = var.container_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "1Gi"
        }
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }
      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = var.use_vertex_ai ? "TRUE" : "FALSE"
      }
      env {
        name  = "GOOGLE_GENAI_USE_ENTERPRISE"
        value = var.use_vertex_ai ? "TRUE" : "FALSE"
      }
      env {
        name  = "UNWIND_FAST_MODEL"
        value = var.fast_model
      }
      env {
        name  = "UNWIND_REASONING_MODEL"
        value = var.reasoning_model
      }
      env {
        name  = "UNWIND_USE_SECRET_MANAGER"
        value = "true"
      }
      env {
        name  = "UNWIND_API_KEY_SECRET_NAME"
        value = google_secret_manager_secret.gemini_api_key.secret_id
      }
      env {
        name  = "UNWIND_USE_CLOUD_DLP"
        value = var.enable_cloud_dlp ? "true" : "false"
      }
      env {
        name  = "UNWIND_ENABLE_CLOUD_TRACE"
        value = var.enable_cloud_trace ? "true" : "false"
      }
      env {
        name  = "UNWIND_ENV"
        value = "production"
      }
    }
  }

  depends_on = [
    google_project_service.enabled_apis,
    google_secret_manager_secret_iam_member.agent_secret_accessor,
  ]
}

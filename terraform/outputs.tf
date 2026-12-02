output "cloud_run_service_url" {
  description = "HTTPS endpoint for the deployed Unwind Coach Cloud Run service."
  value       = google_cloud_run_v2_service.unwind_coach.uri
}

output "runtime_service_account_email" {
  description = "Least-privilege service account email assigned to the agent runtime."
  value       = google_service_account.agent_runtime.email
}

output "artifact_registry_repository" {
  description = "Docker Artifact Registry path for pushing container builds."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.agent_repo.repository_id}"
}

output "gemini_api_key_secret_id" {
  description = "Secret Manager resource ID for optional Gemini API key injection."
  value       = google_secret_manager_secret.gemini_api_key.id
}

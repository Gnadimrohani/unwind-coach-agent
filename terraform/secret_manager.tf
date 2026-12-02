resource "google_secret_manager_secret" "gemini_api_key" {
  secret_id = "unwind-coach-gemini-api-key"
  project   = var.project_id

  replication {
    auto {}
  }

  labels = {
    app        = var.service_name
    managed_by = "terraform"
  }

  depends_on = [google_project_service.enabled_apis]
}

# Least-privilege secret access scoped strictly to the agent runtime service account.
# Populate secret versions out-of-band via `gcloud secrets versions add` (never in git).
resource "google_secret_manager_secret_iam_member" "agent_secret_accessor" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.gemini_api_key.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent_runtime.email}"
}

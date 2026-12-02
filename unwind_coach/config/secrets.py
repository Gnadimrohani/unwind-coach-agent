"""Secure Secret Management and Dual Auth Runtime Configuration.

Supports both:
  1. Google Cloud Secret Manager (production / Cloud Run / Vertex AI)
  2. Local `.env` / environment variable injection (local development)

Supports both Google AI Studio (API Key) and Vertex AI (ADC + GCP Project).
No secrets are hardcoded or logged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv


@dataclass(frozen=True)
class SecretManagerConfig:
    """Configuration for resolving runtime secrets safely."""

    use_secret_manager: bool
    gcp_project_id: str | None
    use_vertex_ai: bool
    gcp_location: str
    api_key_secret_name: str

    @classmethod
    def from_env(cls) -> SecretManagerConfig:
        """Load non-secret runtime settings from environment variables."""
        load_dotenv(override=False)
        use_vertex = (
            os.getenv("GOOGLE_GENAI_USE_ENTERPRISE", "").lower() == "true"
            or os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() == "true"
        )
        return cls(
            use_secret_manager=os.getenv("UNWIND_USE_SECRET_MANAGER", "false").lower() == "true",
            gcp_project_id=os.getenv("GOOGLE_CLOUD_PROJECT") or None,
            use_vertex_ai=use_vertex,
            gcp_location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
            api_key_secret_name=os.getenv(
                "UNWIND_API_KEY_SECRET_NAME", "unwind-coach-gemini-api-key"
            ),
        )


class SecretProvider:
    """Fetches secrets from Google Cloud Secret Manager with env fallback."""

    def __init__(
        self,
        config: SecretManagerConfig | None = None,
        sm_client: Any | None = None,
    ) -> None:
        self._config = config or SecretManagerConfig.from_env()
        self._sm_client = sm_client
        self._cache: dict[str, str] = {}

    def _get_sm_client(self) -> Any:
        if self._sm_client is None:
            from google.cloud import secretmanager

            self._sm_client = secretmanager.SecretManagerServiceClient()
        return self._sm_client

    def get_secret(
        self,
        secret_name: str,
        *,
        env_var: str | None = None,
        version: str = "latest",
        required: bool = False,
    ) -> str | None:
        """Resolve a secret from Secret Manager (on GCP) or an env var locally.

        Args:
            secret_name: Secret ID in Google Cloud Secret Manager.
            env_var: Fallback environment variable name for local development.
            version: Secret Manager version (default: ``latest``).
            required: If True, raises ``RuntimeError`` when secret is missing.

        Returns:
            The resolved secret string, or ``None`` if optional and unavailable.
        """
        cache_key = f"{secret_name}:{version}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        value: str | None = None

        if self._config.use_secret_manager:
            if not self._config.gcp_project_id:
                raise RuntimeError(
                    "UNWIND_USE_SECRET_MANAGER=true requires GOOGLE_CLOUD_PROJECT to be set."
                )
            resource_name = (
                f"projects/{self._config.gcp_project_id}"
                f"/secrets/{secret_name}/versions/{version}"
            )
            client = self._get_sm_client()
            response = client.access_secret_version(request={"name": resource_name})
            value = response.payload.data.decode("utf-8").strip()
        elif env_var:
            value = os.getenv(env_var)

        if value:
            self._cache[cache_key] = value
            return value

        if required:
            hint = (
                f"Secret Manager secret '{secret_name}'"
                if self._config.use_secret_manager
                else f"environment variable '{env_var}'"
            )
            raise RuntimeError(
                f"Missing required credential from {hint}. "
                "See .env.example or terraform/secret_manager.tf for setup."
            )
        return None


def configure_genai_runtime(provider: SecretProvider | None = None) -> dict[str, str | bool]:
    """Bootstrap Gemini API Key or Vertex AI ADC runtime settings.

    Supports both Google AI Studio and Vertex AI seamlessly:
      - In Vertex AI mode, ensures both ``GOOGLE_GENAI_USE_VERTEXAI`` and
        ``GOOGLE_GENAI_USE_ENTERPRISE`` are aligned and uses ADC.
      - In AI Studio mode, loads ``GOOGLE_API_KEY`` from Secret Manager when
        enabled, falling back to local environment injection.

    Returns:
        Non-sensitive diagnostic metadata describing the active auth mode.
    """
    config = SecretManagerConfig.from_env()
    secret_provider = provider or SecretProvider(config=config)

    if config.use_vertex_ai:
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
        os.environ.setdefault("GOOGLE_GENAI_USE_ENTERPRISE", "TRUE")
        os.environ.setdefault("GOOGLE_CLOUD_LOCATION", config.gcp_location)
        return {
            "auth_mode": "vertex_ai_adc",
            "gcp_project_configured": bool(config.gcp_project_id),
            "gcp_location": config.gcp_location,
            "secret_manager_enabled": config.use_secret_manager,
        }

    if not os.getenv("GOOGLE_API_KEY") and config.use_secret_manager:
        api_key = secret_provider.get_secret(
            config.api_key_secret_name,
            env_var="GOOGLE_API_KEY",
            required=False,
        )
        if api_key:
            os.environ["GOOGLE_API_KEY"] = api_key

    return {
        "auth_mode": "google_ai_studio_api_key",
        "api_key_present": bool(os.getenv("GOOGLE_API_KEY")),
        "secret_manager_enabled": config.use_secret_manager,
    }

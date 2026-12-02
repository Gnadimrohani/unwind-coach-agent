"""PII Redaction Middleware for Logging and Long-Term Memory Pipelines.

Actively scrubs sensitive personal information (emails, phone numbers, SSNs,
credit cards, API keys/tokens, and self-identified personal names) before data
is emitted to structured JSON logs or persisted into async coaching memory.

Uses Google Cloud Sensitive Data Protection (Cloud DLP API) when enabled via
``UNWIND_USE_CLOUD_DLP=true`` + ``GOOGLE_CLOUD_PROJECT``, with a deterministic
local regex scrubber always applied as a defense-in-depth / offline fallback.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Any

_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "[REDACTED_EMAIL]",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "[REDACTED_SSN]",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    ),
    (
        "[REDACTED_CREDIT_CARD]",
        re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
    ),
    (
        "[REDACTED_PHONE]",
        re.compile(
            r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)"
        ),
    ),
    (
        "[REDACTED_API_KEY]",
        re.compile(r"\b(?:AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,})\b"),
    ),
    (
        "[REDACTED_BEARER_TOKEN]",
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*"),
    ),
]

# Detects explicit self-introductions like "my name is Alex Rivera" or "call me Sarah Connor"
_SELF_NAME_PATTERN = re.compile(
    r"(?i)\b(my name is|call me|my boss is|my manager is|my partner is)\s+"
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"
)

_SENSITIVE_KEY_NAMES = frozenset(
    {
        "api_key",
        "authorization",
        "email",
        "password",
        "phone",
        "phone_number",
        "secret",
        "ssn",
        "token",
    }
)


class PIIRedactor:
    """Scrubs sensitive PII from text and nested dictionaries.

    Supports Google Cloud DLP for enterprise deployments and a fast local regex
    scrubber for offline development, testing, and defense-in-depth.
    """

    DLP_INFO_TYPES: tuple[str, ...] = (
        "EMAIL_ADDRESS",
        "PHONE_NUMBER",
        "PERSON_NAME",
        "US_SOCIAL_SECURITY_NUMBER",
        "CREDIT_CARD_NUMBER",
        "STREET_ADDRESS",
    )

    def __init__(
        self,
        *,
        use_cloud_dlp: bool | None = None,
        gcp_project_id: str | None = None,
        dlp_client: Any | None = None,
    ) -> None:
        self._use_cloud_dlp = (
            use_cloud_dlp
            if use_cloud_dlp is not None
            else os.getenv("UNWIND_USE_CLOUD_DLP", "false").lower() == "true"
        )
        self._gcp_project_id = gcp_project_id or os.getenv("GOOGLE_CLOUD_PROJECT")
        self._dlp_client = dlp_client

    def _get_dlp_client(self) -> Any:
        if self._dlp_client is None:
            from google.cloud import dlp_v2

            self._dlp_client = dlp_v2.DlpServiceClient()
        return self._dlp_client

    def _redact_with_cloud_dlp(self, text: str) -> str:
        """Invoke Google Cloud DLP deidentify_content API."""
        client = self._get_dlp_client()
        parent = f"projects/{self._gcp_project_id}/locations/global"
        inspect_config = {
            "info_types": [{"name": info_type} for info_type in self.DLP_INFO_TYPES]
        }
        deidentify_config = {
            "info_type_transformations": {
                "transformations": [
                    {
                        "primitive_transformation": {
                            "replace_with_info_type_config": {}
                        }
                    }
                ]
            }
        }
        response = client.deidentify_content(
            request={
                "parent": parent,
                "deidentify_config": deidentify_config,
                "inspect_config": inspect_config,
                "item": {"value": text},
            }
        )
        return str(response.item.value)

    def redact_text(self, text: str) -> str:
        """Redact sensitive PII from a plain string.

        Args:
            text: Input text that may contain personal identifiers or secrets.

        Returns:
            Scrubbed string with sensitive tokens replaced by placeholders.
        """
        if not text:
            return text

        scrubbed = text
        if self._use_cloud_dlp and self._gcp_project_id:
            try:
                scrubbed = self._redact_with_cloud_dlp(scrubbed)
            except Exception:
                # Fail-safe: fall back to deterministic regex scrubbing rather
                # than leaking raw PII if Cloud DLP is unreachable.
                scrubbed = text

        for replacement, pattern in _PII_PATTERNS:
            scrubbed = pattern.sub(replacement, scrubbed)

        scrubbed = _SELF_NAME_PATTERN.sub(r"\1 [REDACTED_PERSON]", scrubbed)
        return scrubbed

    def redact_value(self, value: Any, *, key_name: str | None = None) -> Any:
        """Recursively scrub strings, lists, tuples, and dictionaries."""
        if key_name and key_name.lower() in _SENSITIVE_KEY_NAMES:
            return "[REDACTED_FIELD]"
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, dict):
            return {
                k: self.redact_value(v, key_name=str(k))
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [self.redact_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.redact_value(item) for item in value)
        return value


@lru_cache(maxsize=1)
def get_pii_redactor() -> PIIRedactor:
    """Return a cached singleton ``PIIRedactor``."""
    return PIIRedactor()

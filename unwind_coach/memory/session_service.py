"""Persistent ADK Session Service Factory.

Provides multi-turn session persistence across restarts using:
  - ``DatabaseSessionService`` (SQLite locally via ``aiosqlite``, or Cloud SQL
    PostgreSQL via ``UNWIND_SESSION_DB_URL``)
  - ``VertexAiSessionService`` when deployed on Vertex AI Agent Engine
    (``UNWIND_SESSION_BACKEND=vertex_ai``)
  - ``InMemorySessionService`` for ephemeral unit tests when explicitly requested
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from unwind_coach.observability.logging import get_logger

logger = get_logger("unwind_coach.memory.session_service")


def create_session_service(
    *,
    backend: str | None = None,
    db_url: str | None = None,
) -> Any:
    """Instantiate the configured ADK session service.

    Args:
        backend: One of ``database`` (default), ``vertex_ai``, or ``memory``.
        db_url: SQLAlchemy async connection URL when using ``database`` backend.

    Returns:
        An ADK ``BaseSessionService`` instance.
    """
    selected_backend = (backend or os.getenv("UNWIND_SESSION_BACKEND", "database")).lower()

    if selected_backend == "memory":
        from google.adk.sessions import InMemorySessionService

        return InMemorySessionService()

    if selected_backend == "vertex_ai":
        from google.adk.sessions import VertexAiSessionService

        project = os.getenv("GOOGLE_CLOUD_PROJECT")
        location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
        if not project:
            raise RuntimeError(
                "UNWIND_SESSION_BACKEND=vertex_ai requires GOOGLE_CLOUD_PROJECT to be set."
            )
        logger.info("session_service_initialized", backend="vertex_ai", location=location)
        return VertexAiSessionService(project=project, location=location)

    resolved_url = db_url or os.getenv(
        "UNWIND_SESSION_DB_URL", "sqlite+aiosqlite:///./data/adk_sessions.db"
    )
    if resolved_url.startswith("sqlite"):
        # Ensure parent directory exists for SQLite session files.
        sqlite_path = resolved_url.split("///", maxsplit=1)[-1]
        if sqlite_path and sqlite_path != ":memory:":
            Path(sqlite_path).parent.mkdir(parents=True, exist_ok=True)

    from google.adk.sessions import DatabaseSessionService

    logger.info("session_service_initialized", backend="database")
    return DatabaseSessionService(db_url=resolved_url)

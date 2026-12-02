"""Shared pytest fixtures isolating persistent storage and caches per test."""

from __future__ import annotations

from pathlib import Path

import pytest

from unwind_coach.config.models import get_model_router
from unwind_coach.memory.async_consolidator import get_memory_consolidator
from unwind_coach.memory.db import get_repository
from unwind_coach.memory.vector_store import get_vector_store
from unwind_coach.security.pii_redactor import get_pii_redactor


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point SQLite DB and Vector Store to a fresh temp directory for each test."""
    db_file = tmp_path / "test_unwind_coach.db"
    vec_file = tmp_path / "test_bbo_index.json"
    session_db = tmp_path / "test_sessions.db"

    monkeypatch.setenv("UNWIND_DB_PATH", str(db_file))
    monkeypatch.setenv("UNWIND_VECTOR_STORE_PATH", str(vec_file))
    monkeypatch.setenv("UNWIND_SESSION_DB_URL", f"sqlite+aiosqlite:///{session_db}")
    monkeypatch.setenv("UNWIND_USE_CLOUD_DLP", "false")
    monkeypatch.setenv("UNWIND_USE_SECRET_MANAGER", "false")

    get_repository.cache_clear()
    get_vector_store.cache_clear()
    get_memory_consolidator.cache_clear()
    get_pii_redactor.cache_clear()
    get_model_router.cache_clear()

    yield tmp_path

    get_repository.cache_clear()
    get_vector_store.cache_clear()
    get_memory_consolidator.cache_clear()
    get_pii_redactor.cache_clear()
    get_model_router.cache_clear()

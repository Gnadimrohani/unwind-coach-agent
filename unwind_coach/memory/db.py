"""Persistent relational storage for habit loops, RAIN sessions, and memories.

Uses SQLite locally (zero external infrastructure required for quickstart/CI)
and is designed to map directly onto Cloud SQL / PostgreSQL in production.
All consolidated memory writes pass through ``PIIRedactor`` before storage.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from unwind_coach.observability.tracing import traced_span
from unwind_coach.security.pii_redactor import get_pii_redactor


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class CoachingRepository:
    """Thread-safe SQLite repository for persistent coaching records."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        raw_path = db_path or os.getenv("UNWIND_DB_PATH", "./data/unwind_coach.db")
        self._db_path = Path(raw_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._redactor = get_pii_redactor()
        self._init_schema()

    @property
    def db_path(self) -> Path:
        """Filesystem path to the backing SQLite database."""
        return self._db_path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self._db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS habit_loops (
                    loop_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    habit_category TEXT NOT NULL,
                    trigger_description TEXT NOT NULL,
                    habit_behavior TEXT NOT NULL,
                    perceived_reward TEXT NOT NULL,
                    somatic_sensations_json TEXT NOT NULL DEFAULT '[]',
                    initial_reward_rating INTEGER NOT NULL,
                    current_reward_rating INTEGER NOT NULL,
                    disenchantment_notes TEXT NOT NULL DEFAULT '',
                    is_disenchanted INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_habit_loops_user
                    ON habit_loops(user_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS rain_practices (
                    practice_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    loop_id TEXT,
                    recognized_state TEXT NOT NULL,
                    allowed_experience TEXT NOT NULL,
                    investigated_body_sensations TEXT NOT NULL,
                    noted_labels_json TEXT NOT NULL DEFAULT '[]',
                    chosen_bbo TEXT NOT NULL DEFAULT '',
                    pre_tension_1_to_10 INTEGER NOT NULL,
                    post_tension_1_to_10 INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_rain_practices_user
                    ON rain_practices(user_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS consolidated_memories (
                    memory_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    insight_type TEXT NOT NULL,
                    scrubbed_summary TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.8,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_memories_user
                    ON consolidated_memories(user_id, created_at DESC);
                """
            )

    # ------------------------------------------------------------------
    # First Gear & Second Gear: Habit Loops
    # ------------------------------------------------------------------

    def create_habit_loop(
        self,
        *,
        user_id: str,
        habit_category: str,
        trigger_description: str,
        habit_behavior: str,
        perceived_reward: str,
        somatic_sensations: list[str],
        initial_reward_rating: int,
    ) -> dict[str, Any]:
        """Persist a newly mapped First Gear anxiety habit loop."""
        with traced_span("db.create_habit_loop", attributes={"habit_category": habit_category}):
            loop_id = f"loop-{uuid.uuid4().hex[:8]}"
            now = _utc_now()
            record = {
                "loop_id": loop_id,
                "user_id": user_id,
                "habit_category": habit_category,
                "trigger_description": self._redactor.redact_text(trigger_description),
                "habit_behavior": self._redactor.redact_text(habit_behavior),
                "perceived_reward": self._redactor.redact_text(perceived_reward),
                "somatic_sensations": [self._redactor.redact_text(s) for s in somatic_sensations],
                "initial_reward_rating": initial_reward_rating,
                "current_reward_rating": initial_reward_rating,
                "disenchantment_notes": "",
                "is_disenchanted": False,
                "created_at": now,
                "updated_at": now,
            }
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO habit_loops (
                        loop_id, user_id, habit_category, trigger_description,
                        habit_behavior, perceived_reward, somatic_sensations_json,
                        initial_reward_rating, current_reward_rating,
                        disenchantment_notes, is_disenchanted, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record["loop_id"],
                        record["user_id"],
                        record["habit_category"],
                        record["trigger_description"],
                        record["habit_behavior"],
                        record["perceived_reward"],
                        json.dumps(record["somatic_sensations"]),
                        record["initial_reward_rating"],
                        record["current_reward_rating"],
                        record["disenchantment_notes"],
                        0,
                        record["created_at"],
                        record["updated_at"],
                    ),
                )
            return record

    def get_habit_loop(self, loop_id: str, *, user_id: str | None = None) -> dict[str, Any] | None:
        """Fetch a single habit loop by ID (optionally scoped to user_id)."""
        query = "SELECT * FROM habit_loops WHERE loop_id = ?"
        params: list[Any] = [loop_id]
        if user_id is not None:
            query += " AND user_id = ?"
            params.append(user_id)
        with self._connect() as conn:
            row = conn.execute(query, params).fetchone()
        return self._row_to_loop(row) if row else None

    def list_habit_loops(self, user_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """List a user's mapped habit loops ordered by most recently updated."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM habit_loops
                WHERE user_id = ?
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [self._row_to_loop(r) for r in rows]

    def update_habit_disenchantment(
        self,
        *,
        loop_id: str,
        user_id: str,
        updated_reward_rating: int,
        somatic_sensations: list[str],
        disenchantment_notes: str,
        is_disenchanted: bool,
    ) -> dict[str, Any] | None:
        """Update a habit loop's Second Gear reward value and somatic observations."""
        with traced_span("db.update_habit_disenchantment", attributes={"loop_id": loop_id}):
            existing = self.get_habit_loop(loop_id, user_id=user_id)
            if not existing:
                return None

            merged_sensations = sorted(
                set(
                    existing["somatic_sensations"]
                    + [self._redactor.redact_text(s) for s in somatic_sensations]
                )
            )
            now = _utc_now()
            scrubbed_notes = self._redactor.redact_text(disenchantment_notes)

            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE habit_loops
                    SET current_reward_rating = ?,
                        somatic_sensations_json = ?,
                        disenchantment_notes = ?,
                        is_disenchanted = ?,
                        updated_at = ?
                    WHERE loop_id = ? AND user_id = ?
                    """,
                    (
                        updated_reward_rating,
                        json.dumps(merged_sensations),
                        scrubbed_notes,
                        1 if is_disenchanted else 0,
                        now,
                        loop_id,
                        user_id,
                    ),
                )
            return self.get_habit_loop(loop_id, user_id=user_id)

    # ------------------------------------------------------------------
    # Third Gear: RAIN & Mental Noting Practices
    # ------------------------------------------------------------------

    def record_rain_practice(
        self,
        *,
        user_id: str,
        loop_id: str | None,
        recognized_state: str,
        allowed_experience: str,
        investigated_body_sensations: str,
        noted_labels: list[str],
        chosen_bbo: str,
        pre_tension_1_to_10: int,
        post_tension_1_to_10: int,
    ) -> dict[str, Any]:
        """Store a completed RAIN micro-practice and tension shift."""
        with traced_span("db.record_rain_practice"):
            practice_id = f"rain-{uuid.uuid4().hex[:8]}"
            now = _utc_now()
            record = {
                "practice_id": practice_id,
                "user_id": user_id,
                "loop_id": loop_id,
                "recognized_state": self._redactor.redact_text(recognized_state),
                "allowed_experience": self._redactor.redact_text(allowed_experience),
                "investigated_body_sensations": self._redactor.redact_text(
                    investigated_body_sensations
                ),
                "noted_labels": [self._redactor.redact_text(lbl) for lbl in noted_labels],
                "chosen_bbo": self._redactor.redact_text(chosen_bbo),
                "pre_tension_1_to_10": pre_tension_1_to_10,
                "post_tension_1_to_10": post_tension_1_to_10,
                "tension_delta": post_tension_1_to_10 - pre_tension_1_to_10,
                "created_at": now,
            }
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO rain_practices (
                        practice_id, user_id, loop_id, recognized_state,
                        allowed_experience, investigated_body_sensations,
                        noted_labels_json, chosen_bbo, pre_tension_1_to_10,
                        post_tension_1_to_10, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record["practice_id"],
                        record["user_id"],
                        record["loop_id"],
                        record["recognized_state"],
                        record["allowed_experience"],
                        record["investigated_body_sensations"],
                        json.dumps(record["noted_labels"]),
                        record["chosen_bbo"],
                        record["pre_tension_1_to_10"],
                        record["post_tension_1_to_10"],
                        record["created_at"],
                    ),
                )
            return record

    def list_rain_practices(self, user_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """List recent RAIN practices for a user."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM rain_practices
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [
            {
                "practice_id": r["practice_id"],
                "user_id": r["user_id"],
                "loop_id": r["loop_id"],
                "recognized_state": r["recognized_state"],
                "allowed_experience": r["allowed_experience"],
                "investigated_body_sensations": r["investigated_body_sensations"],
                "noted_labels": json.loads(r["noted_labels_json"]),
                "chosen_bbo": r["chosen_bbo"],
                "pre_tension_1_to_10": r["pre_tension_1_to_10"],
                "post_tension_1_to_10": r["post_tension_1_to_10"],
                "tension_delta": r["post_tension_1_to_10"] - r["pre_tension_1_to_10"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Consolidated Long-Term Memories (PII-scrubbed)
    # ------------------------------------------------------------------

    def save_consolidated_memory(
        self,
        *,
        user_id: str,
        session_id: str,
        insight_type: str,
        summary: str,
        confidence: float = 0.85,
    ) -> dict[str, Any]:
        """Persist a PII-scrubbed long-term coaching memory."""
        scrubbed = self._redactor.redact_text(summary)
        memory_id = f"mem-{uuid.uuid4().hex[:8]}"
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO consolidated_memories (
                    memory_id, user_id, session_id, insight_type,
                    scrubbed_summary, confidence, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (memory_id, user_id, session_id, insight_type, scrubbed, confidence, now),
            )
        return {
            "memory_id": memory_id,
            "user_id": user_id,
            "session_id": session_id,
            "insight_type": insight_type,
            "scrubbed_summary": scrubbed,
            "confidence": confidence,
            "created_at": now,
        }

    def list_consolidated_memories(self, user_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """Retrieve recent PII-scrubbed long-term coaching insights."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM consolidated_memories
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_user_history(self, user_id: str) -> dict[str, int]:
        """Permanently delete all coaching records belonging to a user."""
        with traced_span("db.delete_user_history"):
            with self._connect() as conn:
                loops_deleted = conn.execute(
                    "DELETE FROM habit_loops WHERE user_id = ?", (user_id,)
                ).rowcount
                rain_deleted = conn.execute(
                    "DELETE FROM rain_practices WHERE user_id = ?", (user_id,)
                ).rowcount
                mem_deleted = conn.execute(
                    "DELETE FROM consolidated_memories WHERE user_id = ?", (user_id,)
                ).rowcount
            return {
                "habit_loops_deleted": loops_deleted,
                "rain_practices_deleted": rain_deleted,
                "memories_deleted": mem_deleted,
            }

    @staticmethod
    def _row_to_loop(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "loop_id": row["loop_id"],
            "user_id": row["user_id"],
            "habit_category": row["habit_category"],
            "trigger_description": row["trigger_description"],
            "habit_behavior": row["habit_behavior"],
            "perceived_reward": row["perceived_reward"],
            "somatic_sensations": json.loads(row["somatic_sensations_json"]),
            "initial_reward_rating": row["initial_reward_rating"],
            "current_reward_rating": row["current_reward_rating"],
            "disenchantment_notes": row["disenchantment_notes"],
            "is_disenchanted": bool(row["is_disenchanted"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


@lru_cache(maxsize=1)
def get_repository() -> CoachingRepository:
    """Return a cached singleton ``CoachingRepository``."""
    return CoachingRepository()

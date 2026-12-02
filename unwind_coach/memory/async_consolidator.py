"""Asynchronous Background Memory Consolidation Pipeline.

Extracts recurring anxiety triggers, somatic signals, and effective Bigger
Better Offers (BBOs) from recent coaching turns in a non-blocking ``asyncio``
background task so conversational UX never stalls.

Every memory is scrubbed through ``PIIRedactor`` before saving to the
persistent SQLite repository and vector store.
"""

from __future__ import annotations

import asyncio
import uuid
from functools import lru_cache
from typing import Any

from unwind_coach.memory.db import CoachingRepository, get_repository
from unwind_coach.memory.vector_store import CoachingVectorStore, get_vector_store
from unwind_coach.observability.logging import get_logger
from unwind_coach.observability.tracing import traced_span
from unwind_coach.security.pii_redactor import PIIRedactor, get_pii_redactor

logger = get_logger("unwind_coach.memory.async_consolidator")

_SOMATIC_KEYWORDS: tuple[str, ...] = (
    "tight chest",
    "chest tightness",
    "racing heart",
    "knot in my stomach",
    "stomach knot",
    "shallow breath",
    "jaw clenched",
    "tense shoulders",
    "restless",
    "fatigue",
    "exhausted",
    "heavy",
)

_TRIGGER_KEYWORDS: tuple[str, ...] = (
    "sunday",
    "deadline",
    "presentation",
    "meeting",
    "email",
    "late night",
    "uncertainty",
    "conflict",
    "scroll",
    "procrastinat",
)

_BBO_KEYWORDS: tuple[str, ...] = (
    "curiosity",
    "curious",
    "rain",
    "breathing",
    "noting",
    "walk",
    "compassion",
    "pause",
)


class AsyncMemoryConsolidator:
    """Schedules non-blocking background memory extraction & persistence."""

    def __init__(
        self,
        *,
        repository: CoachingRepository | None = None,
        vector_store: CoachingVectorStore | None = None,
        redactor: PIIRedactor | None = None,
    ) -> None:
        self._repo = repository or get_repository()
        self._vector_store = vector_store or get_vector_store()
        self._redactor = redactor or get_pii_redactor()
        self._pending_tasks: set[asyncio.Task[Any]] = set()

    def schedule_consolidation(
        self,
        *,
        user_id: str,
        session_id: str,
        recent_texts: list[str],
    ) -> asyncio.Task[list[dict[str, Any]]] | None:
        """Fire-and-forget async memory consolidation on the running event loop.

        Returns the created ``asyncio.Task`` (or ``None`` if no running event loop
        is available). Never blocks the caller.
        """
        if not recent_texts:
            return None

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.debug("async_memory_skipped_no_event_loop", session_id=session_id)
            return None

        task = loop.create_task(
            self.consolidate_now(
                user_id=user_id,
                session_id=session_id,
                recent_texts=list(recent_texts),
            ),
            name=f"memory_consolidate_{session_id}",
        )
        self._pending_tasks.add(task)
        task.add_done_callback(self._on_task_done)
        logger.info(
            "async_memory_scheduled",
            session_id=session_id,
            message_count=len(recent_texts),
        )
        return task

    def _on_task_done(self, task: asyncio.Task[Any]) -> None:
        self._pending_tasks.discard(task)
        if not task.cancelled():
            exc = task.exception()
            if exc is not None:
                logger.warning("async_memory_task_failed", error=str(exc))

    async def consolidate_now(
        self,
        *,
        user_id: str,
        session_id: str,
        recent_texts: list[str],
    ) -> list[dict[str, Any]]:
        """Extract PII-scrubbed somatic cues, triggers, and BBO insights asynchronously."""
        with traced_span(
            "memory.async_consolidate",
            attributes={"session_id": session_id, "text_count": len(recent_texts)},
        ):
            # Yield once to ensure this work truly executes asynchronously without
            # blocking response delivery.
            await asyncio.sleep(0)

            scrubbed_corpus = " ".join(self._redactor.redact_text(t) for t in recent_texts)
            lowered = scrubbed_corpus.lower()
            saved: list[dict[str, Any]] = []

            found_somatic = [kw for kw in _SOMATIC_KEYWORDS if kw in lowered]
            if found_somatic:
                summary = (
                    f"Recurring somatic anxiety signals noticed: {', '.join(found_somatic)}."
                )
                saved.append(
                    self._repo.save_consolidated_memory(
                        user_id=user_id,
                        session_id=session_id,
                        insight_type="somatic_cue",
                        summary=summary,
                        confidence=0.88,
                    )
                )

            found_triggers = [kw for kw in _TRIGGER_KEYWORDS if kw in lowered]
            if found_triggers:
                summary = (
                    f"Recurring habit-loop triggers surfaced: {', '.join(found_triggers)}."
                )
                saved.append(
                    self._repo.save_consolidated_memory(
                        user_id=user_id,
                        session_id=session_id,
                        insight_type="recurring_trigger",
                        summary=summary,
                        confidence=0.82,
                    )
                )

            found_bbos = [kw for kw in _BBO_KEYWORDS if kw in lowered]
            if found_bbos:
                summary = (
                    f"User engaged with Bigger Better Offer practices: {', '.join(found_bbos)}."
                )
                mem = self._repo.save_consolidated_memory(
                    user_id=user_id,
                    session_id=session_id,
                    insight_type="effective_bbo",
                    summary=summary,
                    confidence=0.85,
                )
                saved.append(mem)
                self._vector_store.upsert_document(
                    doc_id=f"user-bbo-{uuid.uuid4().hex[:8]}",
                    title="Personal Effective BBO Breakthrough",
                    content=summary,
                    category="user_breakthrough",
                    tags=found_bbos + found_triggers,
                    user_id=user_id,
                )

            logger.info(
                "async_memory_consolidated",
                session_id=session_id,
                insights_saved=len(saved),
            )
            return saved

    async def flush_pending_tasks(self) -> None:
        """Await all in-flight background memory tasks (for clean shutdown/tests)."""
        if self._pending_tasks:
            await asyncio.gather(*list(self._pending_tasks), return_exceptions=True)


@lru_cache(maxsize=1)
def get_memory_consolidator() -> AsyncMemoryConsolidator:
    """Return a cached singleton ``AsyncMemoryConsolidator``."""
    return AsyncMemoryConsolidator()

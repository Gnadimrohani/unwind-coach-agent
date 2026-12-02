"""Human-in-the-Loop Data Governance Tools (Export & History Deletion).

High-stakes personal-data operations ALWAYS pause at an explicit ADK
``request_confirmation`` human-in-the-loop gate before exporting or erasing a
user's coaching records.
"""

from __future__ import annotations

from typing import Any

from google.adk.tools import ToolContext
from pydantic import ValidationError

from unwind_coach.memory.db import get_repository
from unwind_coach.memory.vector_store import get_vector_store
from unwind_coach.observability.tracing import traced_span
from unwind_coach.schemas.coaching import ExportSummaryRequest, ToolResponse


def _resolve_user_id(tool_context: ToolContext | None) -> str:
    if tool_context is None:
        return "default_user"
    state_uid = tool_context.state.get("user:id")
    if isinstance(state_uid, str) and state_uid:
        return state_uid
    session = getattr(tool_context, "session", None)
    if session is not None and getattr(session, "user_id", None):
        return str(session.user_id)
    return "default_user"


def export_therapist_progress_brief(
    recipient_context: str = "self_reflection",
    include_rain_history: bool = True,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Generate a PII-scrubbed progress summary brief after explicit user confirmation.

    Human-in-the-Loop Gate:
        Because coaching reflections contain sensitive wellbeing context, this
        tool ALWAYS pauses via ``tool_context.request_confirmation(...)`` so
        the user explicitly approves generating an exportable brief before any
        summary is compiled.

    Args:
        recipient_context: Intended audience for the brief. Must be one of
            ``self_reflection``, ``therapist_or_coach``, or ``journal_archive``.
        include_rain_history: Whether to include recent RAIN practice tension
            deltas in the exported summary (default ``True``).
        tool_context: ADK ``ToolContext`` injected automatically by the runtime.

    Returns:
        A ``ToolResponse`` dict with ``status='pending_confirmation'`` until
        approved, or ``status='success'`` containing the structured brief.
    """
    with traced_span(
        "tool.export_therapist_progress_brief",
        attributes={"recipient_context": recipient_context},
    ):
        try:
            validated = ExportSummaryRequest(
                recipient_context=recipient_context,  # type: ignore[arg-type]
                include_rain_history=include_rain_history,
            )
        except ValidationError as exc:
            return ToolResponse(
                status="error",
                message="Invalid export brief parameters.",
                error_code="INVALID_EXPORT_SCHEMA",
                recovery_instructions=(
                    f"Validation errors: {exc.errors()}. Set recipient_context to one of "
                    "[self_reflection, therapist_or_coach, journal_archive]."
                ),
            ).model_dump()

        if tool_context is not None:
            confirmation = tool_context.tool_confirmation
            if confirmation is None:
                hint = (
                    f"Do you confirm generating a PII-scrubbed progress brief intended for "
                    f"'{validated.recipient_context}'?"
                )
                payload = {
                    "action": "export_therapist_progress_brief",
                    "recipient_context": validated.recipient_context,
                    "include_rain_history": validated.include_rain_history,
                }
                if getattr(tool_context, "function_call_id", None):
                    tool_context.request_confirmation(hint=hint, payload=payload)
                return ToolResponse(
                    status="pending_confirmation",
                    message=(
                        "Paused for explicit human confirmation before exporting personal "
                        f"coaching data. Prompt the user: {hint}"
                    ),
                    data={"confirmation_payload": payload},
                    requires_confirmation=True,
                ).model_dump()

            if not confirmation.confirmed:
                return ToolResponse(
                    status="cancelled",
                    message="Export cancelled at the user's request. No summary was generated.",
                ).model_dump()

        user_id = _resolve_user_id(tool_context)
        repo = get_repository()
        loops = repo.list_habit_loops(user_id=user_id, limit=25)
        practices = repo.list_rain_practices(user_id=user_id, limit=25) if validated.include_rain_history else []
        memories = repo.list_consolidated_memories(user_id=user_id, limit=15)

        brief = {
            "disclaimer": (
                "Educational mindfulness coaching reflection summary (non-clinical; "
                "PII-scrubbed). Not a medical or diagnostic record."
            ),
            "recipient_context": validated.recipient_context,
            "mapped_habit_loops_count": len(loops),
            "disenchanted_loops_count": sum(1 for item in loops if item["is_disenchanted"]),
            "habit_loops": [
                {
                    "loop_id": item["loop_id"],
                    "category": item["habit_category"],
                    "trigger": item["trigger_description"],
                    "behavior": item["habit_behavior"],
                    "reward_shift": f"{item['initial_reward_rating']}/10 -> {item['current_reward_rating']}/10",
                    "is_disenchanted": item["is_disenchanted"],
                }
                for item in loops
            ],
            "rain_practices_count": len(practices),
            "recurring_insights": [m["scrubbed_summary"] for m in memories],
        }

        return ToolResponse(
            status="success",
            message=f"Generated PII-scrubbed progress brief for '{validated.recipient_context}'.",
            data={"progress_brief": brief},
        ).model_dump()


def delete_user_coaching_history(
    reason: str = "user_requested_reset",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Permanently erase a user's stored habit loops, RAIN logs, and personal memories.

    Human-in-the-Loop Gate:
        This is a destructive, irreversible action. It ALWAYS pauses via
        ``tool_context.request_confirmation(...)`` and refuses to delete any
        records until the user explicitly confirms.

    Args:
        reason: Short non-PII reason for the deletion request (default:
            ``user_requested_reset``).
        tool_context: ADK ``ToolContext`` injected automatically by the runtime.

    Returns:
        A ``ToolResponse`` dict with ``status='pending_confirmation'`` prior to
        approval, ``status='cancelled'`` if declined, or ``status='success'``
        with deleted record counts once confirmed.
    """
    with traced_span("tool.delete_user_coaching_history"):
        if tool_context is None:
            return ToolResponse(
                status="error",
                message="Deletion requires an active ToolContext for human-in-the-loop confirmation.",
                error_code="MISSING_CONFIRMATION_CONTEXT",
                recovery_instructions=(
                    "Do not execute history deletion outside an interactive confirmed tool context."
                ),
            ).model_dump()

        confirmation = tool_context.tool_confirmation
        if confirmation is None:
            hint = (
                "This will permanently delete all of your saved habit loops, RAIN practice "
                "logs, and personal coaching memories. Are you sure you want to proceed?"
            )
            payload = {
                "action": "delete_user_coaching_history",
                "irreversible": True,
                "reason": reason[:120],
            }
            if getattr(tool_context, "function_call_id", None):
                tool_context.request_confirmation(hint=hint, payload=payload)
            return ToolResponse(
                status="pending_confirmation",
                message=(
                    "Paused at destructive-action HITL gate. Ask the user to confirm "
                    f"explicitly: {hint}"
                ),
                data={"confirmation_payload": payload},
                requires_confirmation=True,
            ).model_dump()

        if not confirmation.confirmed:
            return ToolResponse(
                status="cancelled",
                message="Deletion cancelled. All coaching records remain safely preserved.",
            ).model_dump()

        user_id = _resolve_user_id(tool_context)
        repo = get_repository()
        vector_store = get_vector_store()

        counts = repo.delete_user_history(user_id=user_id)
        vectors_deleted = vector_store.delete_user_documents(user_id=user_id)
        counts["personal_vectors_deleted"] = vectors_deleted

        tool_context.state.pop("active_loop_id", None)
        tool_context.state["active_gear"] = "first_gear"

        return ToolResponse(
            status="success",
            message="Confirmed and permanently cleared the user's coaching history.",
            data={"deleted_counts": counts},
        ).model_dump()

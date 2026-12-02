"""First Gear & Second Gear Coaching Tools with Schema Validation and HITL Gates.

Implements:
  - ``map_anxiety_habit_loop`` (First Gear: map Trigger -> Behavior -> Reward)
  - ``record_somatic_disenchantment_check`` (Second Gear: update basal-ganglia
    reward value with explicit Human-in-the-Loop confirmation on high-stakes
    disenchantment transitions)
  - ``retrieve_longitudinal_habit_patterns`` (Cross-session pattern lookup)
"""

from __future__ import annotations

from typing import Any

from google.adk.tools import ToolContext
from pydantic import ValidationError

from unwind_coach.memory.db import get_repository
from unwind_coach.observability.tracing import traced_span
from unwind_coach.schemas.coaching import (
    DisenchantmentCheckRequest,
    MapHabitLoopRequest,
    ToolResponse,
)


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


def map_anxiety_habit_loop(
    habit_category: str,
    trigger_description: str,
    habit_behavior: str,
    perceived_reward: str,
    initial_reward_rating: int,
    somatic_sensations: list[str] | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Map and persist a user's anxiety habit loop in First Gear.

    Call this tool once the user has identified a Trigger, a habitual Behavior
    (such as worrying, doomscrolling, procrastinating, or stress eating), and
    a perceived Reward. Persists the structured loop to the relational store
    and records ``active_loop_id`` in session state for follow-up Second Gear
    disenchantment inquiry.

    Args:
        habit_category: Specific loop category. Must be one of
            ``worry_rumination``, ``doomscrolling``, ``procrastination``,
            ``stress_eating``, ``avoidance``, ``perfectionism``, or ``other``.
        trigger_description: The unpleasant thought, emotion, uncertainty, or
            cue that initiates the habit loop (3-400 characters).
        habit_behavior: The repetitive mental or physical behavior triggered
            (3-400 characters).
        perceived_reward: What the brain anticipates getting from the behavior,
            such as temporary distraction or an illusion of control (3-300 chars).
        initial_reward_rating: Current felt reward value on an integer scale
            from 1 (not rewarding) to 10 (strongly rewarding).
        somatic_sensations: Optional list of physical sensations noticed during
            the loop (for example ``["tight chest", "shallow breathing"]``).
        tool_context: ADK ``ToolContext`` injected automatically by the runtime.

    Returns:
        A ``ToolResponse`` dict containing ``status``, ``message``, and ``data``
        with the persisted ``habit_loop`` (including ``loop_id``), or guided
        ``recovery_instructions`` if validation fails.
    """
    with traced_span("tool.map_anxiety_habit_loop", attributes={"habit_category": habit_category}):
        try:
            validated = MapHabitLoopRequest(
                habit_category=habit_category,  # type: ignore[arg-type]
                trigger_description=trigger_description,
                habit_behavior=habit_behavior,
                perceived_reward=perceived_reward,
                somatic_sensations=somatic_sensations or [],
                initial_reward_rating=initial_reward_rating,
            )
        except ValidationError as exc:
            return ToolResponse(
                status="error",
                message="Could not map the habit loop because one or more arguments are invalid.",
                error_code="INVALID_HABIT_LOOP_SCHEMA",
                recovery_instructions=(
                    f"Validation errors: {exc.errors()}. Ensure habit_category is one of "
                    "[worry_rumination, doomscrolling, procrastination, stress_eating, "
                    "avoidance, perfectionism, other], initial_reward_rating is an integer "
                    "between 1 and 10, and trigger/behavior/reward are descriptive strings. "
                    "Ask the user a brief clarifying coaching question if any field is missing."
                ),
            ).model_dump()

        user_id = _resolve_user_id(tool_context)
        repo = get_repository()
        loop = repo.create_habit_loop(
            user_id=user_id,
            habit_category=validated.habit_category,
            trigger_description=validated.trigger_description,
            habit_behavior=validated.habit_behavior,
            perceived_reward=validated.perceived_reward,
            somatic_sensations=validated.somatic_sensations,
            initial_reward_rating=validated.initial_reward_rating,
        )

        if tool_context is not None:
            tool_context.state["active_loop_id"] = loop["loop_id"]
            tool_context.state["active_gear"] = "first_gear"
            tool_context.state["last_habit_category"] = validated.habit_category

        return ToolResponse(
            status="success",
            message=(
                f"Mapped First Gear habit loop '{loop['loop_id']}' "
                f"({validated.habit_category}). Ready to explore what else is "
                "present or gently transition to Second Gear somatic awareness."
            ),
            data={"habit_loop": loop},
        ).model_dump()


def record_somatic_disenchantment_check(
    loop_id: str,
    updated_reward_rating: int,
    somatic_sensations: list[str],
    disenchantment_notes: str,
    mark_as_disenchanted: bool = False,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Update a habit loop's Second Gear somatic observations and reward value.

    Call this tool after guiding the user to pay close, non-judgmental
    attention to what worrying or the habit actually feels like in their body
    right now ('What am I getting from this?').

    Human-in-the-Loop Gate:
        When ``mark_as_disenchanted`` is ``True`` or the reward rating drops by
        4+ points from its previous baseline, this tool pauses execution via
        ``tool_context.request_confirmation(...)`` so the user explicitly
        confirms the permanent update to their habit map before saving.

    Args:
        loop_id: Existing habit loop ID (must start with ``loop-``). If
            unknown, call ``retrieve_longitudinal_habit_patterns`` first.
        updated_reward_rating: User's updated experiential reward value (1-10).
        somatic_sensations: Non-empty list of body sensations observed right
            now (for example ``["chest tightness", "mental exhaustion"]``).
        disenchantment_notes: User's own words describing what they noticed
            about what the habit actually gives them.
        mark_as_disenchanted: Set ``True`` only when the user genuinely feels
            disenchanted with the old habit loop and ready for Third Gear.
        tool_context: ADK ``ToolContext`` injected automatically by the runtime.

    Returns:
        A ``ToolResponse`` dict with ``status`` in
        ``{"success", "pending_confirmation", "cancelled", "error"}``.
    """
    with traced_span(
        "tool.record_somatic_disenchantment_check",
        attributes={"loop_id": loop_id, "mark_as_disenchanted": mark_as_disenchanted},
    ):
        try:
            validated = DisenchantmentCheckRequest(
                loop_id=loop_id,
                updated_reward_rating=updated_reward_rating,
                somatic_sensations=somatic_sensations,
                disenchantment_notes=disenchantment_notes,
                mark_as_disenchanted=mark_as_disenchanted,
            )
        except ValidationError as exc:
            return ToolResponse(
                status="error",
                message="Invalid Second Gear disenchantment payload.",
                error_code="INVALID_DISENCHANTMENT_SCHEMA",
                recovery_instructions=(
                    f"Validation errors: {exc.errors()}. Provide a valid loop_id starting with "
                    "'loop-', updated_reward_rating (1-10), at least one somatic sensation, "
                    "and a short reflection note. If you do not have loop_id, call "
                    "retrieve_longitudinal_habit_patterns first."
                ),
            ).model_dump()

        user_id = _resolve_user_id(tool_context)
        repo = get_repository()
        existing = repo.get_habit_loop(validated.loop_id, user_id=user_id)
        if existing is None:
            return ToolResponse(
                status="error",
                message=f"Habit loop '{validated.loop_id}' was not found for this user.",
                error_code="HABIT_LOOP_NOT_FOUND",
                recovery_instructions=(
                    "Call retrieve_longitudinal_habit_patterns to inspect this user's "
                    "existing loop_ids, or call map_anxiety_habit_loop first if no loop "
                    "has been mapped yet."
                ),
            ).model_dump()

        reward_drop = existing["current_reward_rating"] - validated.updated_reward_rating
        high_stakes_transition = validated.mark_as_disenchanted or reward_drop >= 4

        # Explicit Human-in-the-Loop confirmation gate for significant habit-map updates.
        if high_stakes_transition and tool_context is not None:
            confirmation = tool_context.tool_confirmation
            if confirmation is None:
                hint = (
                    f"Confirm updating habit loop '{validated.loop_id}' reward value from "
                    f"{existing['current_reward_rating']}/10 to "
                    f"{validated.updated_reward_rating}/10"
                    + (" and marking it disenchanted (ready for Third Gear BBO)?"
                       if validated.mark_as_disenchanted
                       else "?")
                )
                payload = {
                    "action": "update_habit_disenchantment",
                    "loop_id": validated.loop_id,
                    "previous_rating": existing["current_reward_rating"],
                    "updated_rating": validated.updated_reward_rating,
                    "mark_as_disenchanted": validated.mark_as_disenchanted,
                }
                if getattr(tool_context, "function_call_id", None):
                    tool_context.request_confirmation(hint=hint, payload=payload)
                return ToolResponse(
                    status="pending_confirmation",
                    message=(
                        "Paused for human confirmation before updating the user's habit map. "
                        f"Ask the user gently: {hint}"
                    ),
                    data={"confirmation_payload": payload},
                    requires_confirmation=True,
                ).model_dump()

            if not confirmation.confirmed:
                return ToolResponse(
                    status="cancelled",
                    message=(
                        "User declined to update the disenchantment status right now. "
                        "Honor their pace with self-compassion and keep exploring gently."
                    ),
                    data={"loop_id": validated.loop_id},
                ).model_dump()

        updated = repo.update_habit_disenchantment(
            loop_id=validated.loop_id,
            user_id=user_id,
            updated_reward_rating=validated.updated_reward_rating,
            somatic_sensations=validated.somatic_sensations,
            disenchantment_notes=validated.disenchantment_notes,
            is_disenchanted=validated.mark_as_disenchanted,
        )

        if tool_context is not None:
            tool_context.state["active_loop_id"] = validated.loop_id
            tool_context.state["active_gear"] = (
                "third_gear" if validated.mark_as_disenchanted else "second_gear"
            )

        return ToolResponse(
            status="success",
            message=(
                f"Updated habit loop '{validated.loop_id}' reward rating from "
                f"{existing['current_reward_rating']}/10 to "
                f"{validated.updated_reward_rating}/10."
            ),
            data={
                "habit_loop": updated,
                "reward_delta": validated.updated_reward_rating - existing["current_reward_rating"],
            },
        ).model_dump()


def retrieve_longitudinal_habit_patterns(
    limit: int = 10,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Retrieve the user's persisted habit loops, RAIN sessions, and memories.

    Call this tool when the user asks about recurring anxiety patterns,
    progress over time, previous triggers, or when you need an existing
    ``loop_id`` before recording a Second Gear disenchantment check.

    Args:
        limit: Maximum number of recent records per category (1 to 50).
        tool_context: ADK ``ToolContext`` injected automatically by the runtime.

    Returns:
        A ``ToolResponse`` dict containing ``habit_loops``, ``rain_practices``,
        ``consolidated_memories``, and aggregate ``stats``.
    """
    with traced_span("tool.retrieve_longitudinal_habit_patterns", attributes={"limit": limit}):
        if not isinstance(limit, int) or limit < 1 or limit > 50:
            return ToolResponse(
                status="error",
                message=f"Invalid limit={limit}. Expected an integer between 1 and 50.",
                error_code="INVALID_LIMIT",
                recovery_instructions="Retry retrieve_longitudinal_habit_patterns with limit=10.",
            ).model_dump()

        user_id = _resolve_user_id(tool_context)
        repo = get_repository()
        loops = repo.list_habit_loops(user_id=user_id, limit=limit)
        practices = repo.list_rain_practices(user_id=user_id, limit=limit)
        memories = repo.list_consolidated_memories(user_id=user_id, limit=limit)

        disenchanted_count = sum(1 for item in loops if item["is_disenchanted"])
        avg_tension_drop = (
            round(
                sum(p["pre_tension_1_to_10"] - p["post_tension_1_to_10"] for p in practices)
                / len(practices),
                2,
            )
            if practices
            else 0.0
        )

        return ToolResponse(
            status="success",
            message=(
                f"Retrieved {len(loops)} habit loops, {len(practices)} RAIN practices, "
                f"and {len(memories)} consolidated coaching memories."
            ),
            data={
                "habit_loops": loops,
                "rain_practices": practices,
                "consolidated_memories": memories,
                "stats": {
                    "total_loops": len(loops),
                    "disenchanted_loops": disenchanted_count,
                    "total_rain_practices": len(practices),
                    "avg_rain_tension_reduction": avg_tension_drop,
                },
            },
        ).model_dump()

"""Third Gear Tools: RAIN Micro-Practice Logging and BBO Vector Retrieval."""

from __future__ import annotations

from typing import Any

from google.adk.tools import ToolContext
from pydantic import ValidationError

from unwind_coach.memory.db import get_repository
from unwind_coach.memory.vector_store import get_vector_store
from unwind_coach.observability.tracing import traced_span
from unwind_coach.schemas.coaching import (
    BboSearchRequest,
    RainPracticeRequest,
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


def log_rain_micro_practice(
    recognized_state: str,
    allowed_experience: str,
    investigated_body_sensations: str,
    noted_labels: list[str],
    pre_tension_1_to_10: int,
    post_tension_1_to_10: int,
    chosen_bbo: str = "Interest-based somatic curiosity",
    loop_id: str | None = None,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Persist a completed four-step RAIN micro-practice and tension shift.

    Call this tool after guiding the user through Recognize, Allow, Investigate,
    and Note (RAIN) during an acute anxiety trigger or craving. If the practice
    meaningfully lowers tension, it also indexes the anonymized breakthrough
    into the user's persistent vector store so Third Gear recommendations grow
    more personalized over time.

    Args:
        recognized_state: R (Recognize) — the trigger, thought, or emotion
            named by the user.
        allowed_experience: A (Allow) — how the user allowed the feeling to
            exist without trying to suppress or logically argue it away.
        investigated_body_sensations: I (Investigate) — physical sensations
            explored with gentle curiosity (e.g., warmth, tightness, buzzing).
        noted_labels: N (Note) — 1 to 10 short neutral Mental Noting labels
            used in real time (e.g., ``["worrying", "tightness", "restless"]``).
        pre_tension_1_to_10: Felt anxiety/tension before RAIN (1 to 10).
        post_tension_1_to_10: Felt anxiety/tension after RAIN (1 to 10).
        chosen_bbo: Bigger Better Offer practiced alongside RAIN.
        loop_id: Optional linked habit loop ID. Defaults to ``active_loop_id``
            in session state when omitted.
        tool_context: ADK ``ToolContext`` injected automatically by the runtime.

    Returns:
        A ``ToolResponse`` dict containing the persisted ``rain_practice`` and
        ``tension_delta``, or guided ``recovery_instructions`` on error.
    """
    with traced_span("tool.log_rain_micro_practice"):
        resolved_loop_id = loop_id
        if resolved_loop_id is None and tool_context is not None:
            active_id = tool_context.state.get("active_loop_id")
            if isinstance(active_id, str) and active_id.startswith("loop-"):
                resolved_loop_id = active_id

        try:
            validated = RainPracticeRequest(
                recognized_state=recognized_state,
                allowed_experience=allowed_experience,
                investigated_body_sensations=investigated_body_sensations,
                noted_labels=noted_labels,
                chosen_bbo=chosen_bbo,
                pre_tension_1_to_10=pre_tension_1_to_10,
                post_tension_1_to_10=post_tension_1_to_10,
                loop_id=resolved_loop_id,
            )
        except ValidationError as exc:
            return ToolResponse(
                status="error",
                message="Could not log the RAIN practice due to invalid input fields.",
                error_code="INVALID_RAIN_SCHEMA",
                recovery_instructions=(
                    f"Validation errors: {exc.errors()}. Confirm pre_tension_1_to_10 and "
                    "post_tension_1_to_10 are integers from 1 to 10, noted_labels is a "
                    "non-empty list of short labels, and each RAIN step is filled in."
                ),
            ).model_dump()

        user_id = _resolve_user_id(tool_context)
        repo = get_repository()
        practice = repo.record_rain_practice(
            user_id=user_id,
            loop_id=validated.loop_id,
            recognized_state=validated.recognized_state,
            allowed_experience=validated.allowed_experience,
            investigated_body_sensations=validated.investigated_body_sensations,
            noted_labels=validated.noted_labels,
            chosen_bbo=validated.chosen_bbo,
            pre_tension_1_to_10=validated.pre_tension_1_to_10,
            post_tension_1_to_10=validated.post_tension_1_to_10,
        )

        # Index effective personal breakthroughs into the persistent vector store.
        if validated.post_tension_1_to_10 < validated.pre_tension_1_to_10:
            vector_store = get_vector_store()
            vector_store.upsert_document(
                doc_id=f"breakthrough-{practice['practice_id']}",
                title=f"Effective RAIN + BBO ({validated.chosen_bbo})",
                content=(
                    f"When noticing '{validated.recognized_state}' with sensations "
                    f"'{validated.investigated_body_sensations}', practicing "
                    f"'{validated.chosen_bbo}' and noting {', '.join(validated.noted_labels)} "
                    f"shifted tension from {validated.pre_tension_1_to_10}/10 to "
                    f"{validated.post_tension_1_to_10}/10."
                ),
                category="user_breakthrough",
                tags=validated.noted_labels + ["rain", "bbo"],
                user_id=user_id,
            )

        if tool_context is not None:
            tool_context.state["active_gear"] = "third_gear"

        return ToolResponse(
            status="success",
            message=(
                f"Logged RAIN practice '{practice['practice_id']}'. "
                f"Tension shifted from {validated.pre_tension_1_to_10}/10 to "
                f"{validated.post_tension_1_to_10}/10."
            ),
            data={"rain_practice": practice},
        ).model_dump()


def search_curiosity_bbo_library(
    query: str,
    category: str | None = None,
    top_k: int = 3,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Search the persistent vector store for Bigger Better Offers and RAIN scripts.

    Call this tool in Third Gear (or during an acute trigger) to retrieve
    curated interest-based curiosity prompts, Mental Noting anchors, RAIN
    micro-practices, self-compassion reminders, and the user's own past
    high-impact breakthroughs.

    Args:
        query: Natural-language description of the trigger, urge, or physical
            sensation (e.g., ``"midnight doomscrolling restless chest"``).
        category: Optional category filter: ``bbo_curiosity``, ``rain_script``,
            ``mental_noting``, ``self_compassion``, or ``user_breakthrough``.
        top_k: Number of matches to return (integer 1 to 8, default 3).
        tool_context: ADK ``ToolContext`` injected automatically by the runtime.

    Returns:
        A ``ToolResponse`` dict containing ranked ``recommendations`` from the
        persistent vector store, or guided ``recovery_instructions`` on error.
    """
    with traced_span("tool.search_curiosity_bbo_library", attributes={"category": category or "all"}):
        try:
            validated = BboSearchRequest(
                query=query,
                category=category,  # type: ignore[arg-type]
                top_k=top_k,
            )
        except ValidationError as exc:
            return ToolResponse(
                status="error",
                message="Invalid search parameters for curiosity BBO library.",
                error_code="INVALID_BBO_SEARCH",
                recovery_instructions=(
                    f"Validation errors: {exc.errors()}. Pass a non-empty query, top_k "
                    "between 1 and 8, and optionally category in [bbo_curiosity, "
                    "rain_script, mental_noting, self_compassion, user_breakthrough]."
                ),
            ).model_dump()

        user_id = _resolve_user_id(tool_context)
        vector_store = get_vector_store()
        hits = vector_store.search(
            validated.query,
            user_id=user_id,
            category=validated.category,
            top_k=validated.top_k,
        )

        return ToolResponse(
            status="success",
            message=f"Found {len(hits)} relevant curiosity / BBO practices.",
            data={"recommendations": hits},
        ).model_dump()

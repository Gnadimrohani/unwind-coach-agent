"""Unit tests for strict Pydantic schemas, coaching tools, and guided error recovery."""

from __future__ import annotations

from types import SimpleNamespace

from unwind_coach.tools.habit_loop_tools import (
    map_anxiety_habit_loop,
    record_somatic_disenchantment_check,
    retrieve_longitudinal_habit_patterns,
)
from unwind_coach.tools.practice_tools import (
    log_rain_micro_practice,
    search_curiosity_bbo_library,
)


def _make_fake_tool_context(user_id: str = "test_user", state: dict | None = None):
    return SimpleNamespace(
        state=state if state is not None else {"user:id": user_id},
        session=SimpleNamespace(id="sess-123", user_id=user_id),
        function_call_id="fc-001",
        tool_confirmation=None,
        request_confirmation=lambda **kwargs: None,
    )


def test_map_anxiety_habit_loop_success_and_state_update() -> None:
    ctx = _make_fake_tool_context()
    result = map_anxiety_habit_loop(
        habit_category="doomscrolling",
        trigger_description="Late-night worry about Monday deliverables",
        habit_behavior="Scrolling news feeds in bed for 45 minutes",
        perceived_reward="Temporary distraction from uncertainty",
        initial_reward_rating=8,
        somatic_sensations=["tight chest", "eye fatigue"],
        tool_context=ctx,
    )

    assert result["status"] == "success"
    loop = result["data"]["habit_loop"]
    assert loop["loop_id"].startswith("loop-")
    assert loop["habit_category"] == "doomscrolling"
    assert ctx.state["active_loop_id"] == loop["loop_id"]
    assert ctx.state["active_gear"] == "first_gear"


def test_map_anxiety_habit_loop_guided_error_on_invalid_schema() -> None:
    ctx = _make_fake_tool_context()
    result = map_anxiety_habit_loop(
        habit_category="invalid_category_name",
        trigger_description="x",
        habit_behavior="scrolling",
        perceived_reward="relief",
        initial_reward_rating=99,
        tool_context=ctx,
    )

    assert result["status"] == "error"
    assert result["error_code"] == "INVALID_HABIT_LOOP_SCHEMA"
    assert "Validation errors" in result["recovery_instructions"]
    assert "between 1 and 10" in result["recovery_instructions"]


def test_disenchantment_check_returns_guided_recovery_for_unknown_loop() -> None:
    ctx = _make_fake_tool_context()
    result = record_somatic_disenchantment_check(
        loop_id="loop-doesnotexist",
        updated_reward_rating=3,
        somatic_sensations=["heavy chest"],
        disenchantment_notes="Worrying only leaves me more exhausted.",
        mark_as_disenchanted=False,
        tool_context=ctx,
    )

    assert result["status"] == "error"
    assert result["error_code"] == "HABIT_LOOP_NOT_FOUND"
    assert "retrieve_longitudinal_habit_patterns" in result["recovery_instructions"]


def test_rain_practice_logs_and_indexes_personal_breakthrough() -> None:
    ctx = _make_fake_tool_context(user_id="rain_user")
    mapped = map_anxiety_habit_loop(
        habit_category="worry_rumination",
        trigger_description="Upcoming presentation Q&A",
        habit_behavior="Rehearsing worst-case questions repeatedly",
        perceived_reward="Illusion of preparedness",
        initial_reward_rating=7,
        tool_context=ctx,
    )
    assert mapped["status"] == "success"

    rain_result = log_rain_micro_practice(
        recognized_state="Anticipatory presentation worry",
        allowed_experience="Let the nerves exist without forcing calm",
        investigated_body_sensations="Warm tightness across upper chest and jaw",
        noted_labels=["worrying", "tightness", "planning"],
        pre_tension_1_to_10=8,
        post_tension_1_to_10=4,
        chosen_bbo="Interest-based somatic curiosity",
        tool_context=ctx,
    )

    assert rain_result["status"] == "success"
    practice = rain_result["data"]["rain_practice"]
    assert practice["tension_delta"] == -4
    assert practice["loop_id"] == mapped["data"]["habit_loop"]["loop_id"]

    # Confirm the personal breakthrough is searchable via vector retrieval.
    search_result = search_curiosity_bbo_library(
        query="presentation worry tightness curiosity",
        category="user_breakthrough",
        top_k=3,
        tool_context=ctx,
    )
    assert search_result["status"] == "success"
    recs = search_result["data"]["recommendations"]
    assert len(recs) >= 1
    assert "Effective RAIN + BBO" in recs[0]["title"]


def test_retrieve_longitudinal_patterns_aggregates_stats() -> None:
    ctx = _make_fake_tool_context(user_id="stats_user")
    map_anxiety_habit_loop(
        habit_category="procrastination",
        trigger_description="Unclear project requirements",
        habit_behavior="Checking chat messages instead of starting",
        perceived_reward="Brief avoidance of discomfort",
        initial_reward_rating=6,
        tool_context=ctx,
    )
    patterns = retrieve_longitudinal_habit_patterns(limit=10, tool_context=ctx)

    assert patterns["status"] == "success"
    assert patterns["data"]["stats"]["total_loops"] == 1

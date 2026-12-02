"""Unit tests for Human-in-the-Loop (HITL) confirmation hooks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from unwind_coach.tools.data_governance_tools import (
    delete_user_coaching_history,
    export_therapist_progress_brief,
)
from unwind_coach.tools.habit_loop_tools import (
    map_anxiety_habit_loop,
    record_somatic_disenchantment_check,
    retrieve_longitudinal_habit_patterns,
)


@dataclass
class _StubConfirmation:
    confirmed: bool
    hint: str = ""
    payload: Any = None


@dataclass
class _StubToolContext:
    user_id: str = "hitl_user"
    state: dict[str, Any] = field(default_factory=dict)
    function_call_id: str = "fc-hitl-1"
    tool_confirmation: _StubConfirmation | None = None
    requested_confirmations: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.state.setdefault("user:id", self.user_id)
        self.session = type("Sess", (), {"id": "sess-hitl", "user_id": self.user_id})()

    def request_confirmation(self, *, hint: str | None = None, payload: Any = None) -> None:
        self.requested_confirmations.append({"hint": hint, "payload": payload})


def test_disenchantment_hitl_pause_decline_and_confirm() -> None:
    ctx = _StubToolContext()
    mapped = map_anxiety_habit_loop(
        habit_category="worry_rumination",
        trigger_description="Uncertainty about a big decision",
        habit_behavior="Looping through worst-case outcomes at 2am",
        perceived_reward="Feels like problem solving",
        initial_reward_rating=8,
        tool_context=ctx,
    )
    loop_id = mapped["data"]["habit_loop"]["loop_id"]

    # 1. First call pauses for human confirmation
    paused = record_somatic_disenchantment_check(
        loop_id=loop_id,
        updated_reward_rating=2,
        somatic_sensations=["exhaustion", "jaw tension"],
        disenchantment_notes="Worrying at 2am solves nothing and leaves me drained.",
        mark_as_disenchanted=True,
        tool_context=ctx,
    )
    assert paused["status"] == "pending_confirmation"
    assert paused["requires_confirmation"] is True
    assert len(ctx.requested_confirmations) == 1

    # 2. User declines -> no DB mutation
    ctx.tool_confirmation = _StubConfirmation(confirmed=False)
    declined = record_somatic_disenchantment_check(
        loop_id=loop_id,
        updated_reward_rating=2,
        somatic_sensations=["exhaustion", "jaw tension"],
        disenchantment_notes="Worrying at 2am solves nothing and leaves me drained.",
        mark_as_disenchanted=True,
        tool_context=ctx,
    )
    assert declined["status"] == "cancelled"

    # 3. User confirms -> DB updated and active gear advances to Third Gear
    ctx.tool_confirmation = _StubConfirmation(confirmed=True)
    confirmed = record_somatic_disenchantment_check(
        loop_id=loop_id,
        updated_reward_rating=2,
        somatic_sensations=["exhaustion", "jaw tension"],
        disenchantment_notes="Worrying at 2am solves nothing and leaves me drained.",
        mark_as_disenchanted=True,
        tool_context=ctx,
    )
    assert confirmed["status"] == "success"
    assert confirmed["data"]["habit_loop"]["is_disenchanted"] is True
    assert confirmed["data"]["habit_loop"]["current_reward_rating"] == 2
    assert ctx.state["active_gear"] == "third_gear"


def test_export_brief_and_delete_history_enforce_hitl() -> None:
    ctx = _StubToolContext(user_id="gov_user")
    map_anxiety_habit_loop(
        habit_category="stress_eating",
        trigger_description="Afternoon fatigue and stress",
        habit_behavior="Snacking mindlessly while answering emails",
        perceived_reward="Quick comfort spike",
        initial_reward_rating=6,
        tool_context=ctx,
    )

    # Export pauses without confirmation
    export_paused = export_therapist_progress_brief(
        recipient_context="therapist_or_coach",
        tool_context=ctx,
    )
    assert export_paused["status"] == "pending_confirmation"
    assert export_paused["requires_confirmation"] is True

    # Export succeeds after approval
    ctx.tool_confirmation = _StubConfirmation(confirmed=True)
    export_ok = export_therapist_progress_brief(
        recipient_context="therapist_or_coach",
        tool_context=ctx,
    )
    assert export_ok["status"] == "success"
    assert export_ok["data"]["progress_brief"]["mapped_habit_loops_count"] == 1

    # Delete pauses without fresh confirmation
    ctx.tool_confirmation = None
    del_paused = delete_user_coaching_history(tool_context=ctx)
    assert del_paused["status"] == "pending_confirmation"

    # Delete executes after confirmation
    ctx.tool_confirmation = _StubConfirmation(confirmed=True)
    del_ok = delete_user_coaching_history(tool_context=ctx)
    assert del_ok["status"] == "success"
    assert del_ok["data"]["deleted_counts"]["habit_loops_deleted"] == 1

    patterns = retrieve_longitudinal_habit_patterns(tool_context=ctx)
    assert patterns["data"]["stats"]["total_loops"] == 0

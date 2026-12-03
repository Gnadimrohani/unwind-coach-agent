"""Strategic Model Routing for Unwind Coach Agent.

Routes lightweight operational tasks (triage, First Gear extraction, RAIN step
prompts, vector search formatting, fast policy checks) to Gemini Flash for
low latency and cost efficiency, while reserving Gemini Pro for deep somatic
Second Gear disenchantment reflection and longitudinal habit synthesis.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import StrEnum
from functools import lru_cache


class ModelTier(StrEnum):
    """Logical model capability tiers."""

    FAST = "fast"
    REASONING = "reasoning"


DEFAULT_TASK_ROUTING: dict[str, ModelTier] = {
    # Fast, low-latency interactive tasks -> Gemini Flash
    "coordinator_triage": ModelTier.FAST,
    "first_gear_mapping": ModelTier.FAST,
    "third_gear_rain_bbo": ModelTier.FAST,
    "anti_reassurance_critic": ModelTier.FAST,
    # Deeper empathetic reasoning & multi-session pattern synthesis -> Gemini Pro
    "second_gear_disenchantment": ModelTier.REASONING,
    "longitudinal_pattern_synthesis": ModelTier.REASONING,
    "async_memory_consolidation": ModelTier.REASONING,
}


@dataclass(frozen=True)
class ModelRouter:
    """Routes agent workloads to the optimal Gemini model tier.

    Attributes:
        fast_model: Model identifier for high-speed routing, structured tool
            calls, and acute RAIN coaching turns (default: ``gemini-3.5-flash``).
        reasoning_model: Model identifier for nuanced somatic disenchantment
            coaching and cross-session pattern analysis (default:
            ``gemini-3.1-pro-preview``).
        task_routing: Explicit mapping from logical task name to ``ModelTier``.
    """

    fast_model: str = field(
        default_factory=lambda: os.getenv("UNWIND_FAST_MODEL", "gemini-3.5-flash")
    )
    reasoning_model: str = field(
        default_factory=lambda: os.getenv("UNWIND_REASONING_MODEL", "gemini-3.1-pro-preview")
    )
    task_routing: dict[str, ModelTier] = field(
        default_factory=lambda: dict(DEFAULT_TASK_ROUTING)
    )

    def select_model(self, task_name: str) -> str:
        """Select the configured Gemini model for a logical coaching task.

        Args:
            task_name: Logical task key (for example ``first_gear_mapping`` or
                ``second_gear_disenchantment``).

        Returns:
            The resolved Gemini model identifier string.
        """
        tier = self.task_routing.get(task_name, ModelTier.FAST)
        return self.reasoning_model if tier == ModelTier.REASONING else self.fast_model

    def select_tier(self, task_name: str) -> ModelTier:
        """Return the ``ModelTier`` assigned to a logical task."""
        return self.task_routing.get(task_name, ModelTier.FAST)

    def select_for_turn_complexity(
        self,
        *,
        user_message: str,
        active_gear: str = "first_gear",
        historical_loop_count: int = 0,
    ) -> str:
        """Dynamically choose Flash vs. Pro based on turn complexity signals.

        Escalates to the reasoning model when the user is in Second Gear
        disenchantment, asks for cross-session reflection across multiple loops,
        or shares a detailed multi-layered narrative.
        """
        lowered = user_message.lower()
        deep_reflection_cues = (
            "pattern",
            "why do i keep",
            "every time",
            "disenchant",
            "what am i getting",
            "progress",
            "weeks",
            "always happens",
        )
        if active_gear == "second_gear":
            return self.reasoning_model
        if historical_loop_count >= 3 and any(cue in lowered for cue in deep_reflection_cues):
            return self.reasoning_model
        if len(user_message.split()) > 120:
            return self.reasoning_model
        return self.fast_model


@lru_cache(maxsize=1)
def get_model_router() -> ModelRouter:
    """Return a cached singleton ``ModelRouter`` configured from environment."""
    return ModelRouter()

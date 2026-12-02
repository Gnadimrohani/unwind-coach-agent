"""Guardrails and ADK policy plugins for clinical safety and anti-reassurance."""

from unwind_coach.guardrails.safety_plugin import (
    CRISIS_SUPPORT_MESSAGE,
    SafetyAndObservabilityPlugin,
    detect_crisis_signal,
    detect_policy_violation_in_response,
    detect_prompt_injection,
)

__all__ = [
    "CRISIS_SUPPORT_MESSAGE",
    "SafetyAndObservabilityPlugin",
    "detect_crisis_signal",
    "detect_policy_violation_in_response",
    "detect_prompt_injection",
]

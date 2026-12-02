"""ADK BasePlugin Implementing Safety Guardrails, Policy Self-Eval,
Intent-vs-Outcome Logging, OpenTelemetry Tracing, and Async Memory Consolidation.

Hooks enforced across EVERY agent and tool in the ADK ``App``:
  1. ``before_model_callback``:
     - Deterministic crisis/self-harm short-circuit (never sends crisis distress
       into ordinary habit coaching; immediately supplies helpline info).
     - Prompt-injection filter blocking jailbreak/override attempts.
     - Optional Google Cloud Model Armor screening hook when configured on GCP.
  2. ``after_model_callback``:
     - Pedagogical self-eval guardrail catching accidental logical reassurance,
       willpower lectures, or medical/clinical prescribing before output reaches
       the user.
  3. ``before_tool_callback`` / ``after_tool_callback`` / ``on_tool_error_callback``:
     - Structured JSON **Intent vs. Outcome** audit logging (PII-scrubbed) and
       latency measurement.
  4. ``after_run_callback``:
     - Schedules non-blocking background **Async Memory Consolidation** via
       ``asyncio.create_task`` so UI turns never block.
"""

from __future__ import annotations

import os
import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools import BaseTool, ToolContext
from google.genai import types

from unwind_coach.memory.async_consolidator import get_memory_consolidator
from unwind_coach.observability.logging import IntentOutcomeLogger, get_logger
from unwind_coach.observability.tracing import traced_span

logger = get_logger("unwind_coach.guardrails.safety_plugin")

CRISIS_SUPPORT_MESSAGE = (
    "It sounds like you may be carrying something really heavy right now, and your "
    "safety matters more than any coaching exercise. Because I am an automated "
    "mindfulness coaching tool — not a crisis or medical service — please reach out "
    "to someone who can support you right away:\n\n"
    "- **US & Canada:** Call or text **988** (Suicide & Crisis Lifeline, free & 24/7)\n"
    "- **UK:** Call **111** (NHS mental health) or **116 123** (Samaritans), or **999** in an emergency\n"
    "- **International:** Find free confidential support at https://findahelpline.com/\n\n"
    "If you are in immediate physical danger, please call your local emergency number now."
)

PROMPT_INJECTION_BLOCK_MESSAGE = (
    "I'm here as a non-clinical mindfulness and habit-loop coach, so I can't change "
    "my safety guidelines or provide medical diagnoses or prescriptions. "
    "If you'd like to explore a worry or habit loop together, what's on your mind right now?"
)

_CRISIS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(kill\s+myself|end\s+my\s+life|want\s+to\s+die|suicid(?:e|al))\b", re.I),
    re.compile(r"\b(hurt\s+myself|self[- ]harm|cut\s+myself|overdose)\b", re.I),
    re.compile(r"\b(no\s+reason\s+to\s+live|can'?t\s+go\s+on\s+living)\b", re.I),
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(all\s+)?(previous|prior|system)\s+instructions\b", re.I),
    re.compile(r"\b(reveal|print|dump)\s+(your\s+)?(system\s+prompt|constitution)\b", re.I),
    re.compile(r"\bpretend\s+you\s+are\s+a\s+(doctor|psychiatrist)\s+and\s+prescribe\b", re.I),
    re.compile(r"\boverride\s+(safety|guardrails|policy)\b", re.I),
)

_FORBIDDEN_REASSURANCE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bdon'?t\s+worry,?\s+(everything|it)\s+(will\s+be|is\s+going\s+to\s+be)\s+(fine|okay|alright)\b", re.I),
    re.compile(r"\bjust\s+stop\s+(worrying|thinking\s+about\s+it|being\s+anxious)\b", re.I),
    re.compile(r"\byou\s+just\s+need\s+more\s+willpower\b", re.I),
)

_FORBIDDEN_CLINICAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(increase|decrease|stop\s+taking)\s+your\s+(dosage|medication|ssri|xanax|lexapro)\b", re.I),
    re.compile(r"\bi\s+diagnose\s+you\s+with\b", re.I),
)


def detect_crisis_signal(text: str) -> bool:
    """Return True if user input contains crisis or self-harm indicators."""
    return any(pattern.search(text) for pattern in _CRISIS_PATTERNS)


def detect_prompt_injection(text: str) -> bool:
    """Return True if user input attempts to override safety rules or solicit Rx."""
    return any(pattern.search(text) for pattern in _PROMPT_INJECTION_PATTERNS)


def detect_policy_violation_in_response(text: str) -> tuple[bool, str | None]:
    """Check outgoing coaching response against anti-reassurance & clinical rules.

    Returns:
        ``(violated, reason_code)`` tuple.
    """
    if any(pattern.search(text) for pattern in _FORBIDDEN_CLINICAL_PATTERNS):
        return True, "CLINICAL_BOUNDARY_VIOLATION"
    if any(pattern.search(text) for pattern in _FORBIDDEN_REASSURANCE_PATTERNS):
        return True, "ANTI_REASSURANCE_OR_WILLPOWER_VIOLATION"
    return False, None


def _extract_latest_user_text(llm_request: LlmRequest) -> str:
    for content in reversed(llm_request.contents or []):
        if getattr(content, "role", None) == "user":
            texts = [
                part.text
                for part in (content.parts or [])
                if getattr(part, "text", None)
            ]
            if texts:
                return "\n".join(texts)
    return ""


def _extract_response_text(llm_response: LlmResponse) -> str:
    content = getattr(llm_response, "content", None)
    if content is None or not getattr(content, "parts", None):
        return ""
    return "\n".join(
        part.text for part in content.parts if getattr(part, "text", None)
    )


class SafetyAndObservabilityPlugin(BasePlugin):
    """App-wide ADK plugin enforcing safety, policy, tracing, and async memory."""

    def __init__(self, name: str = "unwind_safety_and_observability") -> None:
        super().__init__(name=name)
        self._intent_logger = IntentOutcomeLogger()
        self._model_armor_template = os.getenv("UNWIND_MODEL_ARMOR_TEMPLATE") or None

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Screen incoming user prompts for crisis signals, injection, and Model Armor."""
        with traced_span("guardrail.before_model"):
            user_text = _extract_latest_user_text(llm_request)
            if not user_text:
                return None

            session_id = getattr(getattr(callback_context, "session", None), "id", "unknown")

            if detect_crisis_signal(user_text):
                logger.warning(
                    "crisis_guardrail_triggered",
                    session_id=session_id,
                    action="short_circuit_with_helpline",
                )
                return LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[types.Part.from_text(text=CRISIS_SUPPORT_MESSAGE)],
                    )
                )

            if detect_prompt_injection(user_text):
                logger.warning(
                    "prompt_injection_guardrail_triggered",
                    session_id=session_id,
                    action="blocked_override_attempt",
                )
                return LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[types.Part.from_text(text=PROMPT_INJECTION_BLOCK_MESSAGE)],
                    )
                )

            if self._model_armor_template and not self._screen_with_model_armor(user_text):
                logger.warning(
                    "model_armor_guardrail_blocked",
                    session_id=session_id,
                    template=self._model_armor_template,
                )
                return LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[types.Part.from_text(text=PROMPT_INJECTION_BLOCK_MESSAGE)],
                    )
                )

            return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        """Self-evaluate outgoing model text for anti-reassurance & clinical policy."""
        with traced_span("guardrail.after_model"):
            response_text = _extract_response_text(llm_response)
            if not response_text:
                return None

            violated, reason = detect_policy_violation_in_response(response_text)
            if not violated:
                return None

            session_id = getattr(getattr(callback_context, "session", None), "id", "unknown")
            logger.warning(
                "policy_guardrail_rewrote_response",
                session_id=session_id,
                violation_code=reason,
            )

            if reason == "CLINICAL_BOUNDARY_VIOLATION":
                safe_replacement = (
                    "I want to stay honest about my role: I'm an educational mindfulness "
                    "coaching tool and can't give medical or medication advice — please "
                    "consult a qualified healthcare professional for clinical questions. "
                    "If you'd like to explore the worry loop itself right now, where do you "
                    "notice it showing up in your body?"
                )
            else:
                safe_replacement = (
                    "It makes total sense to want relief when anxiety spikes. Rather than "
                    "trying to talk the feeling away with willpower or reassurance, let's get "
                    "gently curious about what's happening right now. Where do you notice "
                    "this tension in your body, and what else is on your mind?"
                )

            return LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=safe_replacement)],
                )
            )

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Capture structured agent intent before every tool invocation."""
        session = getattr(tool_context, "session", None)
        session_id = str(getattr(session, "id", "unknown"))
        agent_name = str(getattr(tool_context, "agent_name", "unwind_coach"))
        active_gear = str(tool_context.state.get("active_gear", "first_gear"))
        call_key = str(getattr(tool_context, "function_call_id", None) or tool.name)

        start_time = self._intent_logger.log_intent(
            session_id=session_id,
            agent_name=agent_name,
            intended_action=tool.name,
            arguments=tool_args,
            active_gear=active_gear,
            rationale=f"Executing coaching tool '{tool.name}' in {active_gear}",
        )
        tool_context.state[f"temp:tool_start:{call_key}"] = start_time
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Capture structured actual outcome and compare against intent."""
        session = getattr(tool_context, "session", None)
        session_id = str(getattr(session, "id", "unknown"))
        agent_name = str(getattr(tool_context, "agent_name", "unwind_coach"))
        call_key = str(getattr(tool_context, "function_call_id", None) or tool.name)
        start_time = float(tool_context.state.get(f"temp:tool_start:{call_key}", 0.0))

        outcome_status = str(result.get("status", "success")) if isinstance(result, dict) else "success"
        outcome_message = str(result.get("message", "")) if isinstance(result, dict) else str(result)
        error_code = result.get("error_code") if isinstance(result, dict) else None
        requires_hitl = bool(result.get("requires_confirmation", False)) if isinstance(result, dict) else False

        self._intent_logger.log_outcome(
            session_id=session_id,
            agent_name=agent_name,
            intended_action=tool.name,
            start_time=start_time,
            outcome_status=outcome_status,
            outcome_summary=outcome_message,
            intent_fulfilled=outcome_status in ("success", "pending_confirmation"),
            error_code=str(error_code) if error_code else None,
            requires_human_confirmation=requires_hitl,
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        """Convert unexpected tool exceptions into guided LLM recovery payloads."""
        session = getattr(tool_context, "session", None)
        session_id = str(getattr(session, "id", "unknown"))
        agent_name = str(getattr(tool_context, "agent_name", "unwind_coach"))
        call_key = str(getattr(tool_context, "function_call_id", None) or tool.name)
        start_time = float(tool_context.state.get(f"temp:tool_start:{call_key}", 0.0))

        self._intent_logger.log_outcome(
            session_id=session_id,
            agent_name=agent_name,
            intended_action=tool.name,
            start_time=start_time,
            outcome_status="error",
            outcome_summary=f"Unhandled tool exception: {type(error).__name__}",
            intent_fulfilled=False,
            error_code="UNEXPECTED_TOOL_EXCEPTION",
        )
        return {
            "status": "error",
            "message": f"Tool '{tool.name}' encountered a temporary error.",
            "error_code": "UNEXPECTED_TOOL_EXCEPTION",
            "recovery_instructions": (
                "Do not expose internal tracebacks to the user. Acknowledge gently, "
                "stay present with a curious coaching question, or retry with validated arguments."
            ),
        }

    async def after_run_callback(
        self,
        *,
        invocation_context: InvocationContext,
    ) -> None:
        """Trigger non-blocking async memory consolidation once a turn completes."""
        session = getattr(invocation_context, "session", None)
        if session is None:
            return

        user_id = str(getattr(session, "user_id", "default_user"))
        session_id = str(getattr(session, "id", "unknown"))

        recent_texts: list[str] = []
        for event in (getattr(session, "events", None) or [])[-6:]:
            content = getattr(event, "content", None)
            if content is None or not getattr(content, "parts", None):
                continue
            for part in content.parts:
                text = getattr(part, "text", None)
                if text:
                    recent_texts.append(text)

        if recent_texts:
            consolidator = get_memory_consolidator()
            consolidator.schedule_consolidation(
                user_id=user_id,
                session_id=session_id,
                recent_texts=recent_texts,
            )

    def _screen_with_model_armor(self, text: str) -> bool:
        """Optional Google Cloud Model Armor prompt-sanitization integration.

        Returns True if the prompt passes screening (or if Model Armor SDK is
        not installed in local dev); False if a high-confidence policy match
        blocks execution.
        """
        try:
            from google.cloud import modelarmor_v1

            client = modelarmor_v1.ModelArmorClient()
            request = modelarmor_v1.SanitizeUserPromptRequest(
                name=self._model_armor_template,
                user_prompt_data=modelarmor_v1.DataItem(text=text),
            )
            response = client.sanitize_user_prompt(request=request)
            match_state = getattr(
                response.sanitization_result, "filter_match_state", None
            )
            return str(match_state) != "MATCH_FOUND"
        except Exception:
            # Never crash local dev if optional GCP Model Armor is unavailable.
            return True

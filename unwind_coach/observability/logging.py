"""Structured JSON Logging with PII Scrubbing and Intent-vs-Outcome Capture.

Uses ``structlog`` with JSON rendering compatible with Google Cloud Logging.
Every log record automatically:
  1. Injects active OpenTelemetry ``trace_id`` and ``span_id``.
  2. Runs all string and nested dict fields through ``PIIRedactor`` before emission.
  3. Supports explicit ``tool_intent`` (pre-execution) vs. ``tool_outcome``
     (post-execution) audit records for AgentOps observability.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from typing import Any

import structlog

from unwind_coach.observability.tracing import get_current_span_id, get_current_trace_id
from unwind_coach.security.pii_redactor import get_pii_redactor

_LOGGING_CONFIGURED = False


def _inject_otel_context(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Attach active OpenTelemetry trace_id and span_id to every JSON log line."""
    trace_id = get_current_trace_id()
    span_id = get_current_span_id()
    if trace_id:
        event_dict["trace_id"] = trace_id
    if span_id:
        event_dict["span_id"] = span_id
    return event_dict


def _redact_pii_processor(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Scrub PII from all log event payloads before rendering JSON."""
    redactor = get_pii_redactor()
    return redactor.redact_value(event_dict)


def configure_structured_logging(level: str | None = None) -> None:
    """Configure structlog to emit strict, PII-scrubbed JSON log lines."""
    global _LOGGING_CONFIGURED

    log_level_name = (level or os.getenv("UNWIND_LOG_LEVEL", "INFO")).upper()
    log_level = getattr(logging, log_level_name, logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
        force=True,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _inject_otel_context,
            _redact_pii_processor,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )
    _LOGGING_CONFIGURED = True


def get_logger(name: str = "unwind_coach") -> Any:
    """Return a structured JSON logger bound with component metadata."""
    if not _LOGGING_CONFIGURED:
        configure_structured_logging()
    return structlog.get_logger(name).bind(component=name)


class IntentOutcomeLogger:
    """Captures paired agent intent (before action) and actual outcome (after action).

    This directly supports AgentOps root-cause debugging by comparing what the
    agent *intended* to execute against what actually happened, along with
    execution latency and redacted summaries.
    """

    def __init__(self, logger: Any | None = None) -> None:
        self._logger = logger or get_logger("unwind_coach.intent_outcome")
        self._redactor = get_pii_redactor()

    def log_intent(
        self,
        *,
        session_id: str,
        agent_name: str,
        intended_action: str,
        arguments: dict[str, Any],
        active_gear: str = "unknown",
        rationale: str = "",
    ) -> float:
        """Emit a structured ``agent_intent`` record prior to tool execution.

        Returns:
            Monotonic timestamp to pass into ``log_outcome`` for latency tracking.
        """
        start_time = time.perf_counter()
        self._logger.info(
            "agent_intent",
            record_type="intent",
            session_id=session_id,
            agent_name=agent_name,
            intended_action=intended_action,
            active_gear=active_gear,
            arguments=self._redactor.redact_value(arguments),
            rationale=self._redactor.redact_text(rationale),
        )
        return start_time

    def log_outcome(
        self,
        *,
        session_id: str,
        agent_name: str,
        intended_action: str,
        start_time: float,
        outcome_status: str,
        outcome_summary: str,
        intent_fulfilled: bool,
        error_code: str | None = None,
        requires_human_confirmation: bool = False,
    ) -> None:
        """Emit a structured ``agent_outcome`` record after tool execution."""
        latency_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
        log_method = self._logger.info if intent_fulfilled else self._logger.warning
        log_method(
            "agent_outcome",
            record_type="outcome",
            session_id=session_id,
            agent_name=agent_name,
            intended_action=intended_action,
            outcome_status=outcome_status,
            outcome_summary=self._redactor.redact_text(outcome_summary),
            intent_fulfilled=intent_fulfilled,
            error_code=error_code,
            requires_human_confirmation=requires_human_confirmation,
            latency_ms=latency_ms,
        )

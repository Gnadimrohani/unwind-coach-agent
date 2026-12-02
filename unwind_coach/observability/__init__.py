"""Observability package: OpenTelemetry tracing and structured JSON logging."""

from unwind_coach.observability.logging import (
    IntentOutcomeLogger,
    configure_structured_logging,
    get_logger,
)
from unwind_coach.observability.tracing import (
    configure_tracing,
    get_current_span_id,
    get_current_trace_id,
    get_tracer,
    traced_span,
)

__all__ = [
    "IntentOutcomeLogger",
    "configure_structured_logging",
    "configure_tracing",
    "get_current_span_id",
    "get_current_trace_id",
    "get_logger",
    "get_tracer",
    "traced_span",
]

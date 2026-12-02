"""OpenTelemetry Distributed Tracing Setup for Unwind Coach Agent.

Links spans end-to-end across user query -> safety guardrails -> coordinator
routing -> specialist gear agent -> tool execution -> PII scrubbing -> async
memory consolidation.

Supports Google Cloud Trace exporter in GCP and Console / InMemory exporters
locally and in automated tests.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.trace import Span, Status, StatusCode, Tracer

SERVICE_NAME = "unwind-coach-agent"
SERVICE_VERSION = "1.0.0"

_TRACING_CONFIGURED = False


def configure_tracing(
    *,
    exporter: SpanExporter | None = None,
    enable_cloud_trace: bool | None = None,
    console_export: bool | None = None,
) -> TracerProvider:
    """Initialize OpenTelemetry tracing provider and span processors.

    Args:
        exporter: Optional explicit SpanExporter (useful for unit tests with
            ``InMemorySpanExporter``).
        enable_cloud_trace: Override ``UNWIND_ENABLE_CLOUD_TRACE`` env flag.
        console_export: Override ``UNWIND_OTEL_CONSOLE_EXPORT`` env flag.

    Returns:
        The configured ``TracerProvider``.
    """
    global _TRACING_CONFIGURED

    current = trace.get_tracer_provider()
    if isinstance(current, TracerProvider):
        if exporter is not None:
            current.add_span_processor(SimpleSpanProcessor(exporter))
        _TRACING_CONFIGURED = True
        return current

    resource = Resource.create(
        {
            "service.name": SERVICE_NAME,
            "service.version": SERVICE_VERSION,
            "deployment.environment": os.getenv("UNWIND_ENV", "local"),
        }
    )
    provider = TracerProvider(resource=resource)

    use_cloud_trace = (
        enable_cloud_trace
        if enable_cloud_trace is not None
        else os.getenv("UNWIND_ENABLE_CLOUD_TRACE", "false").lower() == "true"
    )
    use_console = (
        console_export
        if console_export is not None
        else os.getenv("UNWIND_OTEL_CONSOLE_EXPORT", "false").lower() == "true"
    )

    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    else:
        if use_cloud_trace and os.getenv("GOOGLE_CLOUD_PROJECT"):
            try:
                from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter

                cloud_exporter = CloudTraceSpanExporter(
                    project_id=os.getenv("GOOGLE_CLOUD_PROJECT")
                )
                provider.add_span_processor(BatchSpanProcessor(cloud_exporter))
            except Exception as exc:
                # Fall back cleanly if GCP credentials are unavailable locally.
                import logging

                logging.getLogger(__name__).debug("Cloud Trace exporter skipped: %s", exc)

        if use_console:
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(provider)
    _TRACING_CONFIGURED = True
    return provider


def get_tracer(name: str = SERVICE_NAME) -> Tracer:
    """Return an OpenTelemetry tracer, auto-configuring tracing if needed."""
    if not _TRACING_CONFIGURED:
        configure_tracing()
    return trace.get_tracer(name)


def get_current_trace_id() -> str | None:
    """Return the active OpenTelemetry trace ID as a 32-char hex string."""
    span = trace.get_current_span()
    ctx = span.get_span_context() if span is not None else None
    if ctx and ctx.is_valid:
        return f"{ctx.trace_id:032x}"
    return None


def get_current_span_id() -> str | None:
    """Return the active OpenTelemetry span ID as a 16-char hex string."""
    span = trace.get_current_span()
    ctx = span.get_span_context() if span is not None else None
    if ctx and ctx.is_valid:
        return f"{ctx.span_id:016x}"
    return None


@contextmanager
def traced_span(
    span_name: str,
    *,
    attributes: dict[str, Any] | None = None,
    tracer_name: str = SERVICE_NAME,
) -> Iterator[Span]:
    """Context manager that emits a linked OpenTelemetry span with error status.

    Args:
        span_name: Descriptive span name (e.g., ``tool.map_anxiety_habit_loop``).
        attributes: Non-PII span attributes for trace filtering.
        tracer_name: Instrumentation scope name.
    """
    tracer = get_tracer(tracer_name)
    with tracer.start_as_current_span(span_name) as span:
        if attributes:
            for key, value in attributes.items():
                if value is not None:
                    span.set_attribute(key, str(value) if not isinstance(value, (bool, int, float)) else value)
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            raise

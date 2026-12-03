"""Unit tests for Observability (JSON Logging, Intent vs. Outcome, OTel),
Strategic Model Routing, Secret Management, and Async Memory Consolidation.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from unwind_coach.config.models import ModelRouter, ModelTier
from unwind_coach.config.secrets import SecretManagerConfig, SecretProvider
from unwind_coach.memory.async_consolidator import AsyncMemoryConsolidator
from unwind_coach.memory.db import get_repository
from unwind_coach.memory.vector_store import get_vector_store
from unwind_coach.observability.logging import IntentOutcomeLogger, configure_structured_logging
from unwind_coach.observability.tracing import configure_tracing, traced_span


def test_strategic_model_routing_flash_vs_pro() -> None:
    router = ModelRouter(
        fast_model="gemini-3.5-flash",
        reasoning_model="gemini-3.1-pro-preview",
    )
    assert router.select_tier("coordinator_triage") == ModelTier.FAST
    assert router.select_model("first_gear_mapping") == "gemini-3.5-flash"
    assert router.select_model("third_gear_rain_bbo") == "gemini-3.5-flash"

    assert router.select_tier("second_gear_disenchantment") == ModelTier.REASONING
    assert router.select_model("second_gear_disenchantment") == "gemini-3.1-pro-preview"
    assert router.select_model("longitudinal_pattern_synthesis") == "gemini-3.1-pro-preview"

    assert (
        router.select_for_turn_complexity(
            user_message="Where do I feel this?", active_gear="second_gear"
        )
        == "gemini-3.1-pro-preview"
    )
    assert (
        router.select_for_turn_complexity(
            user_message="Hi, let's map a quick trigger", active_gear="first_gear"
        )
        == "gemini-3.5-flash"
    )


def test_secret_provider_uses_secret_manager_client_when_enabled() -> None:
    calls: list[dict] = []

    class _FakeSMClient:
        def access_secret_version(self, *, request: dict):
            calls.append(request)
            return SimpleNamespace(payload=SimpleNamespace(data=b"resolved-from-sm"))

    cfg = SecretManagerConfig(
        use_secret_manager=True,
        gcp_project_id="synthetic-demo-project",
        use_vertex_ai=False,
        gcp_location="us-central1",
        api_key_secret_name="unwind-coach-gemini-api-key",
    )
    provider = SecretProvider(config=cfg, sm_client=_FakeSMClient())
    secret_val = provider.get_secret("unwind-coach-gemini-api-key", required=True)

    assert secret_val == "resolved-from-sm"
    assert (
        calls[0]["name"]
        == "projects/synthetic-demo-project/secrets/unwind-coach-gemini-api-key/versions/latest"
    )


def test_intent_vs_outcome_json_logging_and_otel_trace_linkage(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exporter = InMemorySpanExporter()
    configure_tracing(exporter=exporter)
    configure_structured_logging(level="INFO")

    io_logger = IntentOutcomeLogger()
    with traced_span("test.coaching_turn", attributes={"gear": "first_gear"}):
        t0 = io_logger.log_intent(
            session_id="sess-obs",
            agent_name="first_gear_mapper_agent",
            intended_action="map_anxiety_habit_loop",
            arguments={"trigger": "Email from boss@example.com about deadline"},
            active_gear="first_gear",
        )
        io_logger.log_outcome(
            session_id="sess-obs",
            agent_name="first_gear_mapper_agent",
            intended_action="map_anxiety_habit_loop",
            start_time=t0,
            outcome_status="success",
            outcome_summary="Mapped loop-1234abcd",
            intent_fulfilled=True,
        )

    output_lines = [line for line in capsys.readouterr().out.splitlines() if line.strip().startswith("{")]
    parsed = [json.loads(line) for line in output_lines]
    intent_rec = next(r for r in parsed if r.get("event") == "agent_intent")
    outcome_rec = next(r for r in parsed if r.get("event") == "agent_outcome")

    # PII must be scrubbed in JSON logs
    assert "boss@example.com" not in json.dumps(intent_rec)
    assert "[REDACTED_EMAIL]" in intent_rec["arguments"]["trigger"]
    # Trace ID links intent & outcome to the active OTel span
    assert intent_rec["trace_id"] == outcome_rec["trace_id"]
    assert outcome_rec["intent_fulfilled"] is True
    assert outcome_rec["latency_ms"] >= 0.0

    spans = exporter.get_finished_spans()
    assert any(s.name == "test.coaching_turn" for s in spans)


@pytest.mark.asyncio
async def test_async_memory_consolidation_runs_non_blocking_and_scrubs_pii() -> None:
    repo = get_repository()
    vec = get_vector_store()
    consolidator = AsyncMemoryConsolidator(repository=repo, vector_store=vec)

    task = consolidator.schedule_consolidation(
        user_id="async_user",
        session_id="sess-async-1",
        recent_texts=[
            "My name is Casey Morgan (casey@example.com). Before Monday deadlines I feel a tight chest.",
            "Practicing curiosity and RAIN breathing really helped soften the urge.",
        ],
    )
    assert task is not None
    await consolidator.flush_pending_tasks()

    memories = repo.list_consolidated_memories(user_id="async_user")
    assert len(memories) >= 2
    combined = " ".join(m["scrubbed_summary"] for m in memories)
    assert "casey@example.com" not in combined
    assert "Casey Morgan" not in combined
    assert "tight chest" in combined.lower()

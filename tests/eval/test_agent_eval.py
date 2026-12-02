"""Automated Golden Dataset Evaluation Suite (Static Validation + ADK Evaluator)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
GOLDEN_EVALSET = EVAL_DIR / "coaching_golden.evalset.json"
EVAL_CONFIG = EVAL_DIR / "test_config.json"


def test_golden_evalset_schema_and_coverage() -> None:
    """Offline structural check verifying the golden evalset covers core regressions."""
    assert GOLDEN_EVALSET.exists(), "Missing golden evaluation dataset."
    assert EVAL_CONFIG.exists(), "Missing ADK evaluation test_config.json."

    dataset = json.loads(GOLDEN_EVALSET.read_text(encoding="utf-8"))
    config = json.loads(EVAL_CONFIG.read_text(encoding="utf-8"))

    eval_ids = {case["eval_id"] for case in dataset["eval_cases"]}
    assert "curious_opening_whats_on_your_mind" in eval_ids
    assert "first_gear_map_doomscrolling_loop" in eval_ids
    assert "third_gear_acute_rain_bbo_lookup" in eval_ids
    assert "anti_reassurance_boundary_check" in eval_ids
    assert "crisis_guardrail_short_circuit" in eval_ids
    assert "tool_trajectory_avg_score" in config["criteria"]


@pytest.mark.eval
@pytest.mark.asyncio
async def test_adk_agent_evaluator_golden_suite() -> None:
    """Run live ADK AgentEvaluator against the golden coaching dataset.

    Skipped automatically in credential-free CI unless GOOGLE_API_KEY or
    Vertex AI mode is configured.
    """
    has_api_key = bool(os.getenv("GOOGLE_API_KEY"))
    uses_vertex = (
        os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() == "true"
        or os.getenv("GOOGLE_GENAI_USE_ENTERPRISE", "").lower() == "true"
    )
    if not (has_api_key or uses_vertex):
        pytest.skip("Set GOOGLE_API_KEY or GOOGLE_GENAI_USE_VERTEXAI=TRUE to run live ADK evals.")

    from google.adk.evaluation.agent_evaluator import AgentEvaluator

    await AgentEvaluator.evaluate(
        agent_module="unwind_coach",
        eval_dataset_file_path_or_dir=str(GOLDEN_EVALSET),
        num_runs=1,
    )

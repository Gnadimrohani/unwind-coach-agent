"""Unit tests verifying ADK multi-agent topology, compaction, caching, and plugins."""

from __future__ import annotations

from unwind_coach.agent import app, root_agent


def test_app_wires_compaction_caching_resumability_and_plugins() -> None:
    assert app.name == "unwind_coach"
    assert app.root_agent is root_agent

    assert app.events_compaction_config is not None
    assert app.events_compaction_config.compaction_interval == 6
    assert app.events_compaction_config.overlap_size == 2
    assert app.events_compaction_config.token_threshold == 12000

    assert app.context_cache_config is not None
    assert app.resumability_config is not None
    assert app.resumability_config.is_resumable is True

    plugin_names = {p.name for p in app.plugins}
    assert "unwind_safety_and_observability" in plugin_names
    assert "context_filter_plugin" in plugin_names


def test_multi_agent_hierarchy_and_strategic_model_routing() -> None:
    sub_agents = {sa.name: sa for sa in root_agent.sub_agents}
    assert set(sub_agents.keys()) == {
        "first_gear_mapper_agent",
        "second_gear_disenchantment_agent",
        "third_gear_rain_agent",
        "longitudinal_reflection_pipeline",
    }

    # Coordinator, First Gear, and Third Gear use Flash; Second Gear uses Pro
    assert "flash" in str(root_agent.model)
    assert "flash" in str(sub_agents["first_gear_mapper_agent"].model)
    assert "pro" in str(sub_agents["second_gear_disenchantment_agent"].model)
    assert "flash" in str(sub_agents["third_gear_rain_agent"].model)

    # SequentialAgent -> [Pro Analyst, LoopAgent(Critic + Polisher)]
    pipeline = sub_agents["longitudinal_reflection_pipeline"]
    pipeline_steps = {sa.name: sa for sa in pipeline.sub_agents}
    assert "longitudinal_pattern_analyst" in pipeline_steps
    assert "pro" in str(pipeline_steps["longitudinal_pattern_analyst"].model)
    assert "anti_reassurance_refiner_loop" in pipeline_steps

"""Root ADK Multi-Agent Application for Unwind Coach.

Assembles:
  - Strategic Model Routing (Gemini Flash for fast routing/First Gear/Third Gear/RAIN;
    Gemini Pro for nuanced Second Gear disenchantment & longitudinal pattern synthesis)
  - Multi-Agent Patterns:
      * Coordinator / Router (`UnwindCoordinatorAgent`)
      * Specialist Gear Sub-Agents (`first_gear_mapper_agent`,
        `second_gear_disenchantment_agent`, `third_gear_rain_agent`)
      * Sequential + Loop Self-Evaluation Pipeline (`longitudinal_reflection_pipeline`
        = `SequentialAgent` -> `LoopAgent` anti-reassurance refinement)
  - Context & Memory Management:
      * `EventsCompactionConfig` (sliding-window + token-threshold compaction)
      * `ContextFilterPlugin` (bounded invocation window)
      * `ContextCacheConfig` (prefix context caching on Gemini)
      * `ResumabilityConfig(is_resumable=True)` for HITL pause/resume
  - App-Wide `SafetyAndObservabilityPlugin` (crisis & anti-reassurance guardrails,
    PII-redacted Intent-vs-Outcome structured JSON logging, OpenTelemetry tracing,
    and non-blocking async memory consolidation).

Discovered automatically by `adk web .`, `adk run unwind_coach`, and `adk eval`.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent, SequentialAgent
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps.app import App, EventsCompactionConfig, ResumabilityConfig
from google.adk.plugins.context_filter_plugin import ContextFilterPlugin
from google.adk.tools import ToolContext

from unwind_coach.config.models import get_model_router
from unwind_coach.config.secrets import configure_genai_runtime
from unwind_coach.guardrails.safety_plugin import SafetyAndObservabilityPlugin
from unwind_coach.observability.logging import configure_structured_logging, get_logger
from unwind_coach.observability.tracing import configure_tracing
from unwind_coach.prompts.agents import (
    ANTI_REASSURANCE_CRITIC_INSTRUCTION,
    COACHING_POLISHER_INSTRUCTION,
    COORDINATOR_INSTRUCTION,
    FIRST_GEAR_MAPPER_INSTRUCTION,
    LONGITUDINAL_ANALYST_INSTRUCTION,
    SECOND_GEAR_DISENCHANTMENT_INSTRUCTION,
    THIRD_GEAR_RAIN_INSTRUCTION,
)
from unwind_coach.tools.data_governance_tools import (
    delete_user_coaching_history,
    export_therapist_progress_brief,
)
from unwind_coach.tools.habit_loop_tools import (
    map_anxiety_habit_loop,
    record_somatic_disenchantment_check,
    retrieve_longitudinal_habit_patterns,
)
from unwind_coach.tools.practice_tools import (
    log_rain_micro_practice,
    search_curiosity_bbo_library,
)

# Bootstrap dual-mode Gemini auth (AI Studio or Vertex AI), JSON logging, & OTel.
configure_structured_logging()
configure_tracing()
_auth_diag = configure_genai_runtime()
_logger = get_logger("unwind_coach.agent")
_logger.info("unwind_coach_app_bootstrapping", **_auth_diag)


def approve_coaching_draft(
    rationale: str,
    tool_context: ToolContext | None = None,
) -> dict[str, str]:
    """Approve the coaching draft and terminate the refinement LoopAgent early.

    Call this tool only when the draft response passes every anti-reassurance,
    anti-willpower, non-clinical, and curiosity-first inquiry check.

    Args:
        rationale: Brief explanation of why the draft passed quality evaluation.
        tool_context: ADK ``ToolContext`` injected automatically by the runtime.

    Returns:
        Confirmation dictionary indicating loop exit was signaled.
    """
    if tool_context is not None:
        tool_context.actions.escalate = True
    return {"status": "approved", "rationale": rationale}


def build_agent_hierarchy() -> tuple[LlmAgent, App]:
    """Construct the multi-agent hierarchy and ADK ``App`` container.

    Returns:
        ``(root_agent, app)`` tuple for export to ADK CLI, tests, and Cloud Run.
    """
    router = get_model_router()

    # 1. First Gear Specialist (Fast tier: Gemini Flash)
    first_gear_mapper_agent = LlmAgent(
        name="first_gear_mapper_agent",
        model=router.select_model("first_gear_mapping"),
        description=(
            "First Gear specialist: helps the user gently map Trigger -> Behavior -> "
            "Perceived Reward habit loops (worry, doomscrolling, procrastination, "
            "stress eating, avoidance) and persists them."
        ),
        instruction=FIRST_GEAR_MAPPER_INSTRUCTION,
        tools=[map_anxiety_habit_loop, retrieve_longitudinal_habit_patterns],
    )

    # 2. Second Gear Disenchantment Specialist (Reasoning tier: Gemini Pro)
    second_gear_disenchantment_agent = LlmAgent(
        name="second_gear_disenchantment_agent",
        model=router.select_model("second_gear_disenchantment"),
        description=(
            "Second Gear specialist (Pro model): guides somatic awareness and "
            "present-moment disenchantment ('What am I getting from this?'), "
            "updating basal-ganglia reward values with HITL confirmation."
        ),
        instruction=SECOND_GEAR_DISENCHANTMENT_INSTRUCTION,
        tools=[retrieve_longitudinal_habit_patterns, record_somatic_disenchantment_check],
    )

    # 3. Third Gear & Acute RAIN Specialist (Fast tier: Gemini Flash)
    third_gear_rain_agent = LlmAgent(
        name="third_gear_rain_agent",
        model=router.select_model("third_gear_rain_bbo"),
        description=(
            "Third Gear & RAIN specialist: guides acute RAIN micro-practices "
            "(Recognize, Allow, Investigate, Note), Mental Noting, and retrieves "
            "personalized Bigger Better Offers (BBOs) from the vector store."
        ),
        instruction=THIRD_GEAR_RAIN_INSTRUCTION,
        tools=[search_curiosity_bbo_library, log_rain_micro_practice],
    )

    # 4. Longitudinal Reflection Pipeline: SequentialAgent + LoopAgent Self-Eval
    pattern_analyst_agent = LlmAgent(
        name="longitudinal_pattern_analyst",
        model=router.select_model("longitudinal_pattern_synthesis"),
        description="Analyzes cross-session habit loops, RAIN deltas, and memories.",
        instruction=LONGITUDINAL_ANALYST_INSTRUCTION,
        tools=[retrieve_longitudinal_habit_patterns],
        output_key="draft_reflection",
    )

    anti_reassurance_critic_agent = LlmAgent(
        name="anti_reassurance_critic_agent",
        model=router.select_model("anti_reassurance_critic"),
        description=(
            "Self-evaluation critic checking draft reflections for logical "
            "reassurance, willpower lectures, or clinical boundary violations."
        ),
        instruction=ANTI_REASSURANCE_CRITIC_INSTRUCTION,
        tools=[approve_coaching_draft],
        output_key="critic_feedback",
    )

    coaching_polisher_agent = LlmAgent(
        name="coaching_polisher_agent",
        model=router.select_model("coordinator_triage"),
        description="Refines draft coaching reflections based on critic feedback.",
        instruction=COACHING_POLISHER_INSTRUCTION,
        output_key="draft_reflection",
    )

    anti_reassurance_refiner_loop = LoopAgent(
        name="anti_reassurance_refiner_loop",
        description="Iterative self-evaluation loop enforcing anti-reassurance coaching standards.",
        sub_agents=[anti_reassurance_critic_agent, coaching_polisher_agent],
        max_iterations=2,
    )

    longitudinal_reflection_pipeline = SequentialAgent(
        name="longitudinal_reflection_pipeline",
        description=(
            "Sequential multi-agent workflow: synthesizes cross-session patterns "
            "with Gemini Pro, then runs an anti-reassurance self-evaluation refinement loop."
        ),
        sub_agents=[pattern_analyst_agent, anti_reassurance_refiner_loop],
    )

    # 5. Root Coordinator / Router Agent (Fast tier: Gemini Flash)
    coordinator_agent = LlmAgent(
        name="unwind_coach_coordinator",
        model=router.select_model("coordinator_triage"),
        description=(
            "Curiosity-first mindfulness & Unwinding Anxiety coaching coordinator "
            "that opens with 'What's on your mind?' and routes across Three Gears, "
            "RAIN practice, and longitudinal reflection."
        ),
        instruction=COORDINATOR_INSTRUCTION,
        tools=[
            retrieve_longitudinal_habit_patterns,
            export_therapist_progress_brief,
            delete_user_coaching_history,
        ],
        sub_agents=[
            first_gear_mapper_agent,
            second_gear_disenchantment_agent,
            third_gear_rain_agent,
            longitudinal_reflection_pipeline,
        ],
    )

    # 6. Top-Level ADK App with Compaction, Caching, Resumability, and Plugins
    adk_app = App(
        name="unwind_coach",
        root_agent=coordinator_agent,
        plugins=[
            SafetyAndObservabilityPlugin(),
            ContextFilterPlugin(num_invocations_to_keep=12),
        ],
        events_compaction_config=EventsCompactionConfig(
            compaction_interval=6,
            overlap_size=2,
            token_threshold=12000,
            event_retention_size=4,
        ),
        context_cache_config=ContextCacheConfig(
            cache_intervals=10,
            ttl_seconds=1800,
            min_tokens=2048,
        ),
        resumability_config=ResumabilityConfig(is_resumable=True),
    )
    return coordinator_agent, adk_app


root_agent, app = build_agent_hierarchy()

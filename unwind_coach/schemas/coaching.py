"""Strict Pydantic v2 JSON Schemas constraining tool arguments and outputs.

Every tool validates inputs against a strict ``BaseModel`` (``extra='forbid'``)
and returns a standardized ``ToolResponse`` envelope so the LLM always receives
predictable data or actionable recovery instructions.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

HabitCategory = Literal[
    "worry_rumination",
    "doomscrolling",
    "procrastination",
    "stress_eating",
    "avoidance",
    "perfectionism",
    "other",
]

CoachingGear = Literal[
    "first_gear",
    "second_gear",
    "third_gear",
    "rain_practice",
]

BboCategory = Literal[
    "bbo_curiosity",
    "rain_script",
    "mental_noting",
    "self_compassion",
    "user_breakthrough",
]


class MapHabitLoopRequest(BaseModel):
    """Input schema for First Gear habit-loop mapping."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    habit_category: HabitCategory = Field(
        description=(
            "Category of the anxiety habit loop. Must be one of: worry_rumination, "
            "doomscrolling, procrastination, stress_eating, avoidance, perfectionism, other."
        )
    )
    trigger_description: str = Field(
        min_length=3,
        max_length=400,
        description="The unpleasant thought, emotion, situation, or uncertainty that starts the loop.",
    )
    habit_behavior: str = Field(
        min_length=3,
        max_length=400,
        description="The habitual reaction (e.g., worrying, doomscrolling, avoiding a task).",
    )
    perceived_reward: str = Field(
        min_length=3,
        max_length=300,
        description="What the brain expects to get (e.g., temporary distraction, illusion of control).",
    )
    somatic_sensations: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Body sensations noticed in the loop (e.g., 'tight chest', 'restless jaw').",
    )
    initial_reward_rating: int = Field(
        ge=1,
        le=10,
        description="How rewarding the habit feels right now on a 1 (not rewarding) to 10 (very rewarding) scale.",
    )


class DisenchantmentCheckRequest(BaseModel):
    """Input schema for Second Gear somatic disenchantment reflection."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    loop_id: str = Field(
        min_length=5,
        max_length=64,
        description="Existing habit loop ID (e.g., 'loop-a1b2c3d4') returned by mapping or pattern lookup.",
    )
    updated_reward_rating: int = Field(
        ge=1,
        le=10,
        description="Updated experiential reward value (1-10) after noticing what the habit actually feels like.",
    )
    somatic_sensations: list[str] = Field(
        min_length=1,
        max_length=10,
        description="Concrete body sensations noticed right now (e.g., 'exhausted', 'tight shoulders').",
    )
    disenchantment_notes: str = Field(
        min_length=5,
        max_length=600,
        description="User's reflection on 'What am I actually getting from this habit right now?'.",
    )
    mark_as_disenchanted: bool = Field(
        default=False,
        description=(
            "Set True when the user clearly recognizes the habit no longer feels rewarding. "
            "Triggers human-in-the-loop confirmation before marking disenchanted."
        ),
    )

    @field_validator("loop_id")
    @classmethod
    def _validate_loop_id_prefix(cls, value: str) -> str:
        if not value.startswith("loop-"):
            raise ValueError("loop_id must start with 'loop-' (for example, 'loop-1a2b3c4d').")
        return value


class RainPracticeRequest(BaseModel):
    """Input schema for logging a RAIN four-step micro-practice."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    recognized_state: str = Field(
        min_length=2,
        max_length=300,
        description="R (Recognize): Named emotion, thought, or trigger arising right now.",
    )
    allowed_experience: str = Field(
        min_length=2,
        max_length=300,
        description="A (Allow): How the user let the experience be present without fighting or suppressing it.",
    )
    investigated_body_sensations: str = Field(
        min_length=2,
        max_length=400,
        description="I (Investigate): Gentle somatic observations in the body (location, texture, temperature).",
    )
    noted_labels: list[str] = Field(
        min_length=1,
        max_length=10,
        description="N (Note): Short neutral Mental Noting labels (e.g., ['worrying', 'tightness', 'thinking']).",
    )
    chosen_bbo: str = Field(
        default="Interest-based somatic curiosity",
        max_length=300,
        description="Bigger Better Offer practiced (e.g., curiosity, five-finger breathing, self-compassion).",
    )
    pre_tension_1_to_10: int = Field(
        ge=1,
        le=10,
        description="Tension/anxiety intensity before RAIN (1 = calm, 10 = intense).",
    )
    post_tension_1_to_10: int = Field(
        ge=1,
        le=10,
        description="Tension/anxiety intensity after RAIN (1 = calm, 10 = intense).",
    )
    loop_id: str | None = Field(
        default=None,
        description="Optional linked habit loop ID if this practice addressed a mapped loop.",
    )


class BboSearchRequest(BaseModel):
    """Input schema for semantic Bigger Better Offer (BBO) & practice retrieval."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(
        min_length=2,
        max_length=300,
        description="Natural-language description of the trigger, body sensation, or habit urge.",
    )
    category: BboCategory | None = Field(
        default=None,
        description="Optional filter: bbo_curiosity, rain_script, mental_noting, self_compassion, or user_breakthrough.",
    )
    top_k: int = Field(
        default=3,
        ge=1,
        le=8,
        description="Number of relevant curiosity prompts or past breakthroughs to return.",
    )


class ExportSummaryRequest(BaseModel):
    """Input schema for exporting a coaching reflection brief (HITL-gated)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    recipient_context: Literal["self_reflection", "therapist_or_coach", "journal_archive"] = Field(
        default="self_reflection",
        description="Intended audience for the exported progress summary.",
    )
    include_rain_history: bool = Field(
        default=True,
        description="Whether to include recent RAIN tension-shift summaries.",
    )


class HabitLoopRecord(BaseModel):
    """Structured output representation of a persisted habit loop."""

    loop_id: str
    user_id: str
    habit_category: str
    trigger_description: str
    habit_behavior: str
    perceived_reward: str
    somatic_sensations: list[str]
    initial_reward_rating: int
    current_reward_rating: int
    disenchantment_notes: str
    is_disenchanted: bool
    created_at: str
    updated_at: str


class RainPracticeRecord(BaseModel):
    """Structured output representation of a logged RAIN micro-practice."""

    practice_id: str
    user_id: str
    loop_id: str | None
    recognized_state: str
    allowed_experience: str
    investigated_body_sensations: str
    noted_labels: list[str]
    chosen_bbo: str
    pre_tension_1_to_10: int
    post_tension_1_to_10: int
    tension_delta: int
    created_at: str


class ToolResponse(BaseModel):
    """Standardized output schema returned by all Unwind Coach tools."""

    status: Literal["success", "error", "pending_confirmation", "cancelled"] = Field(
        description="Execution status of the tool call."
    )
    message: str = Field(description="Human- and LLM-readable outcome summary.")
    data: dict[str, Any] = Field(default_factory=dict, description="Structured result payload.")
    error_code: str | None = Field(
        default=None, description="Machine-readable error code when status='error'."
    )
    recovery_instructions: str | None = Field(
        default=None,
        description="Actionable recovery steps telling the LLM how to self-correct.",
    )
    requires_confirmation: bool = Field(
        default=False,
        description="True when execution paused at a human-in-the-loop confirmation gate.",
    )


class CriticEvaluationResult(BaseModel):
    """Structured output schema for the Anti-Reassurance & Safety Critic Agent."""

    model_config = ConfigDict(extra="forbid")

    approved: bool = Field(
        description="True if the draft response strictly follows Unwinding Anxiety coaching standards."
    )
    violates_anti_reassurance: bool = Field(
        description="True if the draft gives logical reassurance ('Don't worry, it will be fine')."
    )
    uses_willpower_lecture: bool = Field(
        description="True if the draft urges brute-force willpower ('Just stop thinking about it')."
    )
    gives_clinical_advice: bool = Field(
        description="True if the draft diagnoses a disorder or recommends medication."
    )
    asks_open_coaching_question: bool = Field(
        description="True if the draft uses curious, spacious coaching inquiry (e.g., 'What else?', somatic curiosity)."
    )
    feedback: str = Field(description="Brief critique explaining any needed revision.")
    revised_response: str = Field(
        description="Final coaching response ready to deliver to the user."
    )

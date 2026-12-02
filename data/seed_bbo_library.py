"""Seed script for the synthetic Unwinding Anxiety BBO library and demo data.

Creates 100% synthetic sample habit loops and curated curiosity/RAIN prompts so
you can test longitudinal insights and vector search immediately in `adk web`.
"""

from __future__ import annotations

from unwind_coach.memory.db import CoachingRepository
from unwind_coach.memory.vector_store import CoachingVectorStore
from unwind_coach.observability.logging import configure_structured_logging, get_logger


def seed_all() -> None:
    """Populate the default BBO vector index and synthetic demo records."""
    configure_structured_logging()
    logger = get_logger("unwind_coach.seed")

    vector_store = CoachingVectorStore()
    seeded_docs = vector_store.seed_defaults()

    repo = CoachingRepository()
    existing_demo = repo.list_habit_loops(user_id="demo_user", limit=5)
    created_loops = 0
    if not existing_demo:
        loop = repo.create_habit_loop(
            user_id="demo_user",
            habit_category="doomscrolling",
            trigger_description="Sunday evening uncertainty about Monday priorities",
            habit_behavior="Scrolling news feeds in bed for 45 minutes",
            perceived_reward="Temporary distraction from dread",
            somatic_sensations=["tight chest", "eye fatigue", "restless mind"],
            initial_reward_rating=7,
        )
        repo.record_rain_practice(
            user_id="demo_user",
            loop_id=loop["loop_id"],
            recognized_state="Anticipatory worry about the upcoming week",
            allowed_experience="Let the restlessness sit without grabbing the phone",
            investigated_body_sensations="Warm tension across chest and clenched jaw",
            noted_labels=["worrying", "tightness", "urge"],
            chosen_bbo="Interest-based somatic curiosity + five-finger breathing",
            pre_tension_1_to_10=8,
            post_tension_1_to_10=4,
        )
        created_loops = 1

    logger.info(
        "seed_completed",
        bbo_documents_seeded=seeded_docs,
        synthetic_demo_loops_created=created_loops,
    )


if __name__ == "__main__":
    seed_all()

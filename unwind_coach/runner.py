"""Programmatic ADK Runner with Persistent DatabaseSessionService.

Demonstrates multi-turn persistent session management across restarts using
``DatabaseSessionService`` (SQLite locally, Cloud SQL or Vertex AI Sessions on
GCP) paired with the full ``App`` (compaction, caching, resumability, and
``SafetyAndObservabilityPlugin``).

Usage:
    python -m unwind_coach.runner --user-id demo_user
"""

from __future__ import annotations

import argparse
import asyncio

from google.adk.runners import Runner
from google.genai import types

from unwind_coach.agent import app
from unwind_coach.memory.async_consolidator import get_memory_consolidator
from unwind_coach.memory.session_service import create_session_service
from unwind_coach.observability.logging import get_logger
from unwind_coach.observability.tracing import traced_span

logger = get_logger("unwind_coach.runner")


async def run_interactive_cli(*, user_id: str, session_id: str | None = None) -> None:
    """Run an interactive coaching conversation backed by persistent sessions."""
    session_service = create_session_service()
    runner = Runner(app=app, session_service=session_service)

    session = None
    if session_id:
        session = await session_service.get_session(
            app_name=app.name, user_id=user_id, session_id=session_id
        )
    if session is None:
        session = await session_service.create_session(
            app_name=app.name,
            user_id=user_id,
            state={"user:id": user_id, "active_gear": "first_gear"},
        )

    logger.info("interactive_session_ready", user_id=user_id, session_id=session.id)

    try:
        while True:
            try:
                user_text = input("\nYou: ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not user_text or user_text.lower() in {"quit", "exit"}:
                break

            message = types.Content(
                role="user", parts=[types.Part.from_text(text=user_text)]
            )
            with traced_span("cli.user_turn", attributes={"session_id": session.id}):
                async for event in runner.run_async(
                    user_id=user_id, session_id=session.id, new_message=message
                ):
                    if event.content and event.content.parts:
                        text = "".join(
                            p.text for p in event.content.parts if getattr(p, "text", None)
                        )
                        if text:
                            # Interactive terminal output for CLI users.
                            sys_out = f"\nUnwind Coach ({event.author}): {text}\n"
                            import sys

                            sys.stdout.write(sys_out)
                            sys.stdout.flush()
    finally:
        await get_memory_consolidator().flush_pending_tasks()


def main() -> None:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(description="Unwind Coach persistent CLI runner.")
    parser.add_argument("--user-id", default="demo_user", help="Logical user identifier.")
    parser.add_argument("--session-id", default=None, help="Existing session ID to resume.")
    args = parser.parse_args()
    asyncio.run(run_interactive_cli(user_id=args.user_id, session_id=args.session_id))


if __name__ == "__main__":
    main()

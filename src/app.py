# Agentic Core Observability - Application Entry Point
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# Main entry point for the Agentic Core Observability platform.
# - cli() / main(): interactive loop for local development.
# - invoke():       single-request handler; src/runtime.py serves it on
#                   Amazon Bedrock AgentCore Runtime.

from __future__ import annotations

import argparse
import json
import logging
import os
from functools import lru_cache
from typing import Any

from src.agents.supervisor import DEFAULT_MODEL_ID, DEFAULT_REGION, SupervisorAgent

logger = logging.getLogger(__name__)


def _configure_logging() -> None:
    """Configure root logging once, honouring the LOG_LEVEL environment variable."""
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )


MAX_CACHED_SESSIONS = 128


@lru_cache(maxsize=MAX_CACHED_SESSIONS)
def _get_supervisor(user_id: str, session_id: str) -> SupervisorAgent:
    """One Supervisor per (user, session), reused across that session's turns.

    Keeping them separate means one user's conversation history and code
    sandbox are never visible to another user.
    """
    return SupervisorAgent(
        model_id=DEFAULT_MODEL_ID,
        region=DEFAULT_REGION,
        user_id=user_id,
        session_id=session_id,
    )


def invoke(payload: dict[str, Any], session_id: str | None = None) -> dict[str, Any]:
    """Handle one request.

    Expects ``{"prompt": "...", "user_id": "..."}``. AgentCore Runtime passes
    its runtime session ID as ``session_id``; local callers can put
    ``"session_id"`` in the payload instead. Returns the Supervisor's result.
    """
    prompt = str(payload.get("prompt", "")).strip()
    if not prompt:
        return {"error": "Payload must include a non-empty 'prompt'."}

    user_id = str(payload.get("user_id") or "default")
    session = str(session_id or payload.get("session_id") or f"{user_id}-session")
    return _get_supervisor(user_id, session).run(prompt)


def main(
    model_id: str = DEFAULT_MODEL_ID,
    region: str = DEFAULT_REGION,
    user_id: str = "default",
) -> None:
    """Start the Supervisor agent and enter an interactive session."""
    _configure_logging()
    logger.info("Initializing Agentic Core Observability...")
    logger.info("Model: %s | Region: %s", model_id, region)

    supervisor = SupervisorAgent(model_id=model_id, region=region, user_id=user_id)
    logger.info("Supervisor agent ready. Session: %s", supervisor.session_id)

    print("\n=== Agentic Core Observability ===")
    print("Type your request below. Type 'quit' to exit, 'trace' to view execution trace.\n")

    while True:
        try:
            user_input = input("You > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        if not user_input:
            continue

        command = user_input.lower()
        if command in {"quit", "exit"}:
            print("Goodbye.")
            break

        if command == "trace":
            print(json.dumps(supervisor.get_trace(), indent=2, default=str))
            continue

        try:
            result = supervisor.run(user_input)
        except Exception as exc:  # keep the session alive on throttling/network errors
            logger.exception("Request failed")
            print(f"\n[ERROR] {exc}\n")
            continue

        if result["loop_detected"]:
            print(f"\n[LOOP DETECTED] {result['response']}\n")
        else:
            print(f"\nAgent > {result['response']}\n")

    supervisor.close()


def cli() -> None:
    """Parse CLI arguments and launch the application."""
    parser = argparse.ArgumentParser(
        description="Agentic Core Observability - Hybrid Agentic Workflow",
    )
    parser.add_argument(
        "--model-id",
        default=DEFAULT_MODEL_ID,
        help="Bedrock model or inference profile ID (env: BEDROCK_MODEL_ID)",
    )
    parser.add_argument(
        "--region",
        default=DEFAULT_REGION,
        help="AWS region for Bedrock and AgentCore services (env: AWS_REGION)",
    )
    parser.add_argument(
        "--user-id",
        default="default",
        help="User ID for semantic memory personalization",
    )
    args = parser.parse_args()
    main(model_id=args.model_id, region=args.region, user_id=args.user_id)


if __name__ == "__main__":
    cli()

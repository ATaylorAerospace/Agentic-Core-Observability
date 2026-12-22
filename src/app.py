# Agentic Core Observability - Application Entry Point
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# Main entry point for the Agentic Core Observability platform.
# - cli() / main(): interactive loop for local development.
# - invoke():       single-request handler that AgentCore Runtime calls, as
#                   configured in .agentcore/config.yaml.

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


@lru_cache(maxsize=8)
def _get_supervisor(model_id: str, region: str) -> SupervisorAgent:
    """Build a Supervisor once per (model, region) and reuse it across invocations."""
    return SupervisorAgent(model_id=model_id, region=region)


def invoke(payload: dict[str, Any]) -> dict[str, Any]:
    """Handle one request from AgentCore Runtime.

    Expects ``{"prompt": "...", "user_id": "..."}``; ``model_id`` and ``region``
    are optional overrides. Returns the Supervisor's result dict.
    """
    prompt = str(payload.get("prompt", "")).strip()
    if not prompt:
        return {"error": "Payload must include a non-empty 'prompt'."}

    supervisor = _get_supervisor(
        payload.get("model_id", DEFAULT_MODEL_ID),
        payload.get("region", DEFAULT_REGION),
    )
    return supervisor.run(prompt, user_id=str(payload.get("user_id", "default")))


def main(
    model_id: str = DEFAULT_MODEL_ID,
    region: str = DEFAULT_REGION,
    user_id: str = "default",
) -> None:
    """Start the Supervisor agent and enter an interactive session."""
    _configure_logging()
    logger.info("Initializing Agentic Core Observability...")
    logger.info("Model: %s | Region: %s", model_id, region)

    supervisor = SupervisorAgent(model_id=model_id, region=region)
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
            result = supervisor.run(user_input, user_id=user_id)
        except Exception as exc:  # keep the session alive on throttling/network errors
            logger.exception("Request failed")
            print(f"\n[ERROR] {exc}\n")
            continue

        if result["loop_detected"]:
            print(f"\n[LOOP DETECTED] {result['response']}\n")
        else:
            print(f"\nAgent > {result['response']}\n")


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

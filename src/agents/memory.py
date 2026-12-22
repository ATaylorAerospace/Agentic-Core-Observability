# Agentic Core Observability - AgentCore Memory integration
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# Long-term memory through Amazon Bedrock AgentCore Memory, attached to the
# Supervisor with a Strands MemoryManager: relevant memories are injected into
# context automatically, and conversation turns are sent to AgentCore for
# server-side extraction. The namespaces below must match the strategies on
# the memory resource (cdk/agent_stack.py).

from __future__ import annotations

import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

MEMORY_ID_ENV = "AGENTCORE_MEMORY_ID"
FACTS_NAMESPACE = "/facts/{actorId}"              # semantic strategy
PREFERENCES_NAMESPACE = "/preferences/{actorId}"  # user-preference strategy
PREFERENCE_MIN_SCORE = 0.5

_INVALID_ID_CHARS = re.compile(r"[^a-zA-Z0-9_-]")


def safe_id(value: str, fallback: str = "default") -> str:
    """Make a user or session ID valid for AgentCore (letters, digits, - and _)."""
    cleaned = _INVALID_ID_CHARS.sub("-", value.strip())[:100].strip("-_")
    return cleaned or fallback


def build_memory_manager(actor_id: str, session_id: str, region: str) -> Any | None:
    """Return a MemoryManager for this user session, or None when memory is not configured.

    Memory is optional so the agent still runs locally without a memory
    resource: set AGENTCORE_MEMORY_ID (the CDK stack output) to enable it.
    """
    memory_id = os.environ.get(MEMORY_ID_ENV, "").strip()
    if not memory_id:
        logger.info("%s not set; running without long-term memory", MEMORY_ID_ENV)
        return None

    from bedrock_agentcore.memory.integrations.strands.memorystore import (
        create_agentcore_memory_stores,
    )
    from strands.memory import MemoryManager

    stores = create_agentcore_memory_stores(
        memory_id=memory_id,
        actor_id=safe_id(actor_id),
        session_id=safe_id(session_id, fallback="session"),
        namespaces=[
            {"namespace": FACTS_NAMESPACE, "writable": True},
            {"namespace": PREFERENCES_NAMESPACE, "min_score": PREFERENCE_MIN_SCORE},
        ],
        extraction=True,
        region_name=region,
    )
    return MemoryManager(stores=stores)

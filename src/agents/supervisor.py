# Agentic Core Observability - Supervisor / Orchestrator Agent
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# This module implements the Strands SDK-based Supervisor agent that routes
# incoming tasks to specialized Researcher and Analyst sub-agents, tracks
# execution traces, and enforces hallucination loop detection.

from __future__ import annotations

import datetime
import logging
import math
import os
import uuid
from collections import deque
from collections.abc import Sequence
from itertools import islice
from typing import Any

from strands import Agent, tool
from strands.models.bedrock import BedrockModel

try:  # strands-agents now ships http_request itself ...
    from strands.vended_tools import http_request
except ImportError:  # ... older releases only had it in strands-agents-tools (< 0.9)
    from strands_tools import http_request

from src.agents.tools import (
    analysis_tool,
    memory_recall_tool,
    memory_store_tool,
    research_tool,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Defaults (overridable through the environment)
# ---------------------------------------------------------------------------
DEFAULT_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-5-6")
DEFAULT_REGION = os.environ.get("AWS_REGION", "us-east-1")
MEMORY_NAMESPACE = "agentic-observability"

# ---------------------------------------------------------------------------
# Hallucination-loop guard
# ---------------------------------------------------------------------------
MAX_ROUTING_ITERATIONS = 5
CONFIDENCE_FLOOR = 0.85
MAX_TRACE_ENTRIES = 1000
PREVIEW_CHARS = 200

LOOP_DETECTED_MESSAGE = (
    "I detected a repetitive pattern in my reasoning and stopped "
    "to avoid producing unreliable output. Please rephrase your "
    "request or provide additional context."
)
DELEGATION_BLOCKED_MESSAGE = (
    "LOOP DETECTED: this exact delegation has repeated without progress. "
    "Do not delegate again; answer with what you have and state any uncertainty."
)


def _check_hallucination_loop(
    trace: Sequence[dict],
    threshold: int = MAX_ROUTING_ITERATIONS,
) -> bool:
    """Return True if the agent has entered a repetitive routing loop.

    A loop is the same action with the same input repeated ``threshold``
    times in a row. Comparing the input as well as the action means a user
    sending several *different* requests is never mistaken for a loop.
    Works on any reversible sequence (list or deque).
    """
    if threshold <= 0 or len(trace) < threshold:
        return False

    recent = list(islice(reversed(trace), threshold))
    signatures = {(entry.get("action"), entry.get("input_preview")) for entry in recent}
    if len(signatures) <= 1:
        logger.warning(
            "Hallucination loop detected: %d identical actions '%s'",
            threshold,
            recent[0].get("action"),
        )
        return True
    return False


def _is_low_confidence(confidence: float, floor: float = CONFIDENCE_FLOOR) -> bool:
    """Return True if a tool or agent confidence score falls below the configured floor."""
    if math.isnan(confidence) or math.isnan(floor):
        return True
    return confidence < floor


def _utc_now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat()


# ---------------------------------------------------------------------------
# Researcher Agent
# ---------------------------------------------------------------------------
def build_researcher_agent(model: BedrockModel) -> Agent:
    """Construct a Researcher agent with web browsing and retrieval tools."""

    system_prompt = (
        "You are a Senior Research Specialist. Your role is to gather, validate, "
        "and summarize information from authoritative sources. Always cite your "
        "sources and flag any uncertainty. Never fabricate references."
    )

    return Agent(
        model=model,
        system_prompt=system_prompt,
        tools=[research_tool, http_request],
        callback_handler=None,
    )


# ---------------------------------------------------------------------------
# Analyst Agent
# ---------------------------------------------------------------------------
def build_analyst_agent(model: BedrockModel) -> Agent:
    """Construct an Analyst agent for data processing and trend analysis."""

    system_prompt = (
        "You are a Senior Data Analyst. Your role is to interpret datasets, "
        "identify trends, and produce concise analytical summaries. Always "
        "ground your conclusions in the data provided. Flag low-confidence "
        "findings explicitly."
    )

    return Agent(
        model=model,
        system_prompt=system_prompt,
        tools=[analysis_tool],
        callback_handler=None,
    )


# ---------------------------------------------------------------------------
# Supervisor / Orchestrator Agent
# ---------------------------------------------------------------------------
class SupervisorAgent:
    """Strands-based orchestrator that routes tasks to sub-agents.

    The Supervisor inspects each incoming request, classifies the intent,
    and delegates to the appropriate specialist agent through the
    ``delegate_research`` / ``delegate_analysis`` tools. It maintains an
    execution trace used for hallucination-loop detection and observability.
    """

    def __init__(
        self,
        model_id: str = DEFAULT_MODEL_ID,
        region: str = DEFAULT_REGION,
    ) -> None:
        self.model = BedrockModel(
            model_id=model_id,
            region_name=region,
        )
        self.researcher = build_researcher_agent(self.model)
        self.analyst = build_analyst_agent(self.model)

        self._trace: deque[dict] = deque(maxlen=MAX_TRACE_ENTRIES)
        self._session_id: str = str(uuid.uuid4())
        self._loop_tripped = False

        # Delegation tools let the Supervisor model actually hand work to the
        # specialist agents (previously the sub-agents were never reachable).
        @tool
        def delegate_research(query: str) -> str:
            """Hand a RESEARCH request to the specialist Researcher agent.

            Args:
                query: The complete, self-contained research question.

            Returns:
                The Researcher agent's sourced findings.
            """
            return self.delegate_research(query)

        @tool
        def delegate_analysis(query: str) -> str:
            """Hand an ANALYSIS request to the specialist Analyst agent.

            Args:
                query: The complete analysis task, including the data to analyse.

            Returns:
                The Analyst agent's findings.
            """
            return self.delegate_analysis(query)

        self.supervisor = Agent(
            model=self.model,
            system_prompt=self._supervisor_prompt(),
            tools=[
                delegate_research,
                delegate_analysis,
                memory_store_tool,
                memory_recall_tool,
            ],
            callback_handler=None,
        )

    # ----- public API -----

    @property
    def session_id(self) -> str:
        """Return the unique identifier for the current supervisor session."""
        return self._session_id

    def reset_trace(self) -> None:
        """Clear the execution trace (e.g. after recovering from a routing loop)."""
        self._trace.clear()
        self._loop_tripped = False

    def run(self, user_input: str, user_id: str = "default") -> dict[str, Any]:
        """Process a user request through the orchestration pipeline.

        Returns a dict with keys: response, trace, session_id, loop_detected.
        """
        logger.info("Session %s | Processing: %s", self._session_id, user_input[:120])
        self._loop_tripped = False

        # Recall user preferences from semantic memory
        preferences = self._recall_preferences(user_id)

        # Route through the supervisor agent (may call the delegation tools)
        enriched_input = self._enrich_input(user_input, preferences)
        result = self.supervisor(enriched_input)

        self._record("supervisor_response", user_input, user_id=user_id)

        loop_detected = self._loop_tripped or _check_hallucination_loop(self._trace)
        if loop_detected:
            logger.error("Breaking hallucination loop for session %s", self._session_id)

        return {
            "response": LOOP_DETECTED_MESSAGE if loop_detected else str(result),
            "trace": self.get_trace(),
            "session_id": self._session_id,
            "loop_detected": loop_detected,
        }

    def get_trace(self) -> list[dict]:
        """Return the full execution trace for observability dashboards."""
        return list(self._trace)

    def delegate_research(self, query: str) -> str:
        """Delegate a research task to the Researcher agent."""
        return self._delegate(self.researcher, "delegate_research", query)

    def delegate_analysis(self, query: str) -> str:
        """Delegate an analysis task to the Analyst agent."""
        return self._delegate(self.analyst, "delegate_analysis", query)

    # ----- internal helpers -----

    def _record(self, action: str, text: str, **extra: Any) -> None:
        self._trace.append({
            "action": action,
            "input_preview": text[:PREVIEW_CHARS],
            "session_id": self._session_id,
            **extra,
            "timestamp": _utc_now(),
        })

    def _delegate(self, agent: Agent, action: str, query: str) -> str:
        """Record the delegation, then run the sub-agent unless it is looping.

        The trace entry is written *before* the sub-agent runs, so a loop is
        caught before more tokens are spent on it.
        """
        logger.info("%s: %s", action, query[:80])
        self._record(action, query)

        if self._loop_tripped or _check_hallucination_loop(self._trace):
            self._loop_tripped = True
            return DELEGATION_BLOCKED_MESSAGE

        # Each delegation is a self-contained task: start the sub-agent from an
        # empty history instead of re-sending every earlier delegation.
        agent.messages.clear()
        return str(agent(query))

    def _recall_preferences(self, user_id: str) -> str:
        """Retrieve stored user preferences from AgentCore semantic memory."""
        try:
            recall_result = memory_recall_tool(
                query=f"report preferences for user {user_id}",
                namespace=MEMORY_NAMESPACE,
            )
            if isinstance(recall_result, dict):
                results = recall_result.get("results")
                if not results:
                    return ""
                return ", ".join(str(item) for item in results)
            return str(recall_result) if recall_result else ""
        except Exception:
            logger.debug(
                "Could not recall preferences for user %s",
                user_id,
                exc_info=True,
            )
            return ""

    @staticmethod
    def _enrich_input(user_input: str, preferences: str) -> str:
        if not preferences:
            return user_input
        return (
            f"{user_input}\n\n"
            f"[User Preferences from Memory]: {preferences}"
        )

    @staticmethod
    def _supervisor_prompt() -> str:
        return (
            "You are the Supervisor Agent for Agentic Core Observability. "
            "Your job is to:\n"
            "1. Classify incoming requests as RESEARCH, ANALYSIS, or GENERAL.\n"
            "2. Hand RESEARCH tasks to the Researcher agent with the delegate_research tool.\n"
            "3. Hand ANALYSIS tasks to the Analyst agent with the delegate_analysis tool.\n"
            "4. Handle GENERAL tasks directly.\n"
            "5. Store useful user preferences to semantic memory for future recall.\n"
            "6. Always ground responses in retrieved data. If uncertain, say so.\n\n"
            "Never fabricate data. If a source cannot be verified, state that clearly. "
            "If a tool reports LOOP DETECTED, stop delegating and answer with what you have."
        )

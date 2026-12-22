# Agentic Core Observability - AgentCore Runtime server
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# Serves the agent on Amazon Bedrock AgentCore Runtime: POST /invocations and
# GET /ping on port 8080. The container starts it under ADOT
# (`opentelemetry-instrument python -m src.runtime`) so model calls, tool calls
# and agent spans flow to CloudWatch GenAI Observability.

from __future__ import annotations

from typing import Any

from bedrock_agentcore.runtime import BedrockAgentCoreApp

from src.app import _configure_logging, invoke

app = BedrockAgentCoreApp()


@app.entrypoint
def handler(payload: dict[str, Any], context: Any) -> dict[str, Any]:
    """AgentCore entrypoint: scope each request to the runtime session."""
    return invoke(payload, session_id=getattr(context, "session_id", None))


if __name__ == "__main__":
    _configure_logging()
    app.run()

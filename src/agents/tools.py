# Agentic Core Observability - Tool Definitions
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# Strands tools backed by Amazon Bedrock AgentCore built-in tools:
#   - web_search:        AgentCore Web Search (live, cited web results)
#   - run_code (factory): AgentCore Code Interpreter (sandboxed execution)
# Long-term memory is not a tool any more: AgentCore Memory is attached to the
# Supervisor through a Strands MemoryManager (see src/agents/memory.py).

from __future__ import annotations

import logging
import os
import threading
from functools import lru_cache
from typing import Any

from strands import tool

logger = logging.getLogger(__name__)

MAX_SEARCH_RESULTS = 25          # AgentCore Web Search upper bound
MAX_SNIPPET_CHARS = 1_000        # keep tool results small: they are re-sent as tokens
MAX_OUTPUT_CHARS = 20_000
CODE_LANGUAGES = ("python", "javascript", "typescript")
DEFAULT_CODE_INTERPRETER_ID = "aws.codeinterpreter.v1"   # AWS-managed sandbox
CODE_SESSION_TIMEOUT_SECONDS = 900


def aws_region() -> str:
    """Region for AgentCore calls (AgentCore Runtime sets AWS_REGION)."""
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n... [truncated {len(text) - limit} characters]"


# ---------------------------------------------------------------------------
# AgentCore Web Search
# ---------------------------------------------------------------------------
@lru_cache(maxsize=4)
def _web_search_client(region: str) -> Any:
    """One reusable Web Search client per region (connection pooling)."""
    from bedrock_agentcore.tools import WebSearchClient

    return WebSearchClient(region=region)


@tool
def web_search(query: str, max_results: int = 5, include_domains: str = "") -> dict[str, Any]:
    """Search the live web with AgentCore Web Search and return cited results.

    Args:
        query: The search query.
        max_results: Number of results to return (1-25).
        include_domains: Optional comma-separated domains to restrict results to,
                         e.g. 'arxiv.org,aws.amazon.com'.

    Returns:
        A dict with status, results (title, url, snippet, published_at) and result_count.
    """
    query = query.strip()
    if not query:
        return {"status": "error", "error": "query must not be empty"}

    max_results = min(max(int(max_results), 1), MAX_SEARCH_RESULTS)
    domains = [d.strip() for d in include_domains.split(",") if d.strip()]
    logger.info("web_search | query='%s' max_results=%d domains=%s", query, max_results, domains)

    try:
        response = _web_search_client(aws_region()).search(
            query,
            max_results=max_results,
            include_domains=domains or None,
        )
    except Exception as exc:  # surface the failure to the model instead of crashing the turn
        logger.warning("web_search failed: %s", exc, exc_info=True)
        return {"status": "error", "error": str(exc)}

    results = [
        {
            "title": r.title,
            "url": r.url,
            "snippet": (r.text or "")[:MAX_SNIPPET_CHARS],
            "published_at": str(r.published_at) if r.published_at else None,
        }
        for r in response.results
    ]
    return {"status": "ok", "query": query, "results": results, "result_count": len(results)}


# ---------------------------------------------------------------------------
# AgentCore Code Interpreter
# ---------------------------------------------------------------------------
def _collect_output(response: dict[str, Any]) -> dict[str, Any]:
    """Flatten an InvokeCodeInterpreter event stream into stdout / stderr / error."""
    stdout: list[str] = []
    stderr: list[str] = []
    is_error = False
    for event in response.get("stream", []):
        result = event.get("result") or {}
        is_error = is_error or bool(result.get("isError"))
        structured = result.get("structuredContent") or {}
        if structured:
            stdout.append(structured.get("stdout") or "")
            stderr.append(structured.get("stderr") or "")
        else:
            stdout.extend(
                block.get("text", "")
                for block in result.get("content", [])
                if block.get("type") == "text"
            )
    return {
        "status": "error" if is_error else "ok",
        "stdout": _truncate("".join(stdout)),
        "stderr": _truncate("".join(stderr)),
    }


class CodeSandbox:
    """One AgentCore Code Interpreter session, owned by one user session.

    Variables persist between calls (like a notebook), so a sandbox is never
    shared across users. The session starts lazily on first use and is
    restarted once if it has expired.
    """

    def __init__(self, region: str | None = None, identifier: str | None = None) -> None:
        self.region = region or aws_region()
        self.identifier = identifier or os.environ.get(
            "CODE_INTERPRETER_ID", DEFAULT_CODE_INTERPRETER_ID
        )
        self._client: Any = None
        self._lock = threading.Lock()

    def _start(self) -> Any:
        from bedrock_agentcore.tools.code_interpreter_client import CodeInterpreter

        client = CodeInterpreter(region=self.region)
        client.start(
            identifier=self.identifier,
            session_timeout_seconds=CODE_SESSION_TIMEOUT_SECONDS,
        )
        return client

    def execute(self, code: str, language: str = "python") -> dict[str, Any]:
        with self._lock:
            for attempt in (1, 2):
                try:
                    if self._client is None:
                        self._client = self._start()
                    return _collect_output(self._client.execute_code(code, language=language))
                except Exception:
                    self._close_locked()
                    if attempt == 2:
                        raise
                    logger.info("Code Interpreter session failed; starting a new one")
        raise RuntimeError("unreachable")

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def _close_locked(self) -> None:
        if self._client is not None:
            try:
                self._client.stop()
            except Exception:
                logger.debug("Ignoring error while stopping code session", exc_info=True)
            self._client = None


def make_run_code_tool(sandbox: CodeSandbox):
    """Build a run_code tool bound to one user session's sandbox."""

    @tool
    def run_code(code: str, language: str = "python") -> dict[str, Any]:
        """Execute code in a secure AgentCore Code Interpreter sandbox.

        Use it for calculations, data analysis and charts instead of reasoning
        about numbers in your head. Variables persist between calls.

        Args:
            code: The code to run. Print the values you need to see.
            language: 'python' (default), 'javascript' or 'typescript'.

        Returns:
            A dict with status, stdout and stderr.
        """
        language = language.strip().lower()
        if language not in CODE_LANGUAGES:
            return {"status": "error", "error": f"language must be one of {', '.join(CODE_LANGUAGES)}"}
        if not code.strip():
            return {"status": "error", "error": "code must not be empty"}

        logger.info("run_code | language=%s code_len=%d", language, len(code))
        try:
            return sandbox.execute(code, language=language)
        except Exception as exc:
            logger.warning("run_code failed: %s", exc, exc_info=True)
            return {"status": "error", "error": str(exc)}

    return run_code

# Agentic Core Observability - AgentCore integration tests
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# Offline tests for the AgentCore-backed tools, memory wiring, runtime
# entrypoint and CDK stack. AWS clients are replaced with fakes, so no
# credentials are needed. Run with: pytest tests/test_agentcore.py -v

from __future__ import annotations

from types import SimpleNamespace

import pytest

import src.agents.tools as tools_mod
from src.agents.memory import build_memory_manager, safe_id
from src.agents.tools import CodeSandbox, _collect_output, make_run_code_tool, web_search


# ---------------------------------------------------------------------------
# AgentCore Web Search
# ---------------------------------------------------------------------------
class FakeSearchClient:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls = []

    def search(self, query, *, max_results=None, include_domains=None):
        self.calls.append((query, max_results, include_domains))
        if self.fail:
            raise RuntimeError("throttled")
        result = SimpleNamespace(title="T", url="https://arxiv.org/x", text="x" * 5000,
                                 published_at="2026-12-01")
        return SimpleNamespace(results=[result])


@pytest.fixture
def search_client(monkeypatch):
    client = FakeSearchClient()
    monkeypatch.setattr(tools_mod, "_web_search_client", lambda region: client)
    return client


def test_web_search_returns_cited_trimmed_results(search_client):
    out = web_search(query=" photonics ", max_results=99, include_domains=" arxiv.org , ")
    assert out["status"] == "ok"
    assert out["results"][0]["url"] == "https://arxiv.org/x"
    assert len(out["results"][0]["snippet"]) == tools_mod.MAX_SNIPPET_CHARS
    assert search_client.calls == [("photonics", tools_mod.MAX_SEARCH_RESULTS, ["arxiv.org"])]


def test_web_search_rejects_empty_query(search_client):
    assert web_search(query="   ")["status"] == "error"
    assert search_client.calls == []


def test_web_search_reports_errors_instead_of_raising(monkeypatch):
    monkeypatch.setattr(tools_mod, "_web_search_client", lambda region: FakeSearchClient(fail=True))
    out = web_search(query="q")
    assert out == {"status": "error", "error": "throttled"}


# ---------------------------------------------------------------------------
# AgentCore Code Interpreter
# ---------------------------------------------------------------------------
def test_collect_output_reads_structured_content_and_errors():
    response = {"stream": [
        {"result": {"structuredContent": {"stdout": "4\n", "stderr": ""}}},
        {"result": {"isError": True, "structuredContent": {"stdout": "", "stderr": "boom"}}},
    ]}
    assert _collect_output(response) == {"status": "error", "stdout": "4\n", "stderr": "boom"}


def test_collect_output_falls_back_to_text_content():
    response = {"stream": [{"result": {"content": [{"type": "text", "text": "hi"}]}}]}
    assert _collect_output(response)["stdout"] == "hi"


class FakeInterpreter:
    def __init__(self, fail_times: int = 0):
        self.fail_times = fail_times
        self.stopped = False

    def execute_code(self, code, language="python"):
        if self.fail_times:
            self.fail_times -= 1
            raise RuntimeError("session expired")
        return {"stream": [{"result": {"structuredContent": {"stdout": f"ran {language}"}}}]}

    def stop(self):
        self.stopped = True


def test_sandbox_restarts_an_expired_session_once(monkeypatch):
    started = [FakeInterpreter(fail_times=1), FakeInterpreter()]
    sandbox = CodeSandbox(region="us-east-1")
    monkeypatch.setattr(sandbox, "_start", lambda: started.pop(0))
    assert sandbox.execute("print(1)")["stdout"] == "ran python"
    assert started == []  # a second session was started after the first failed


def test_run_code_validates_input_and_reports_failures(monkeypatch):
    sandbox = CodeSandbox(region="us-east-1")
    run_code = make_run_code_tool(sandbox)
    assert run_code(code="1", language="ruby")["status"] == "error"
    assert run_code(code="  ")["status"] == "error"

    monkeypatch.setattr(sandbox, "_start", lambda: FakeInterpreter(fail_times=2))
    assert run_code(code="print(1)")["status"] == "error"


def test_each_supervisor_gets_its_own_sandbox():
    from src.agents.supervisor import SupervisorAgent

    a, b = SupervisorAgent(user_id="a"), SupervisorAgent(user_id="b")
    assert a.sandbox is not b.sandbox


# ---------------------------------------------------------------------------
# AgentCore Memory
# ---------------------------------------------------------------------------
def test_memory_is_optional(monkeypatch):
    monkeypatch.delenv("AGENTCORE_MEMORY_ID", raising=False)
    assert build_memory_manager("u", "s", "us-east-1") is None


def test_memory_manager_built_when_configured(monkeypatch):
    monkeypatch.setenv("AGENTCORE_MEMORY_ID", "mem-test123")
    manager = build_memory_manager("alice@example.com", "s-1", "us-east-1")
    assert manager is not None


def test_safe_id_sanitizes_identifiers():
    assert safe_id("alice@example.com") == "alice-example-com"
    assert safe_id("  ") == "default"


# ---------------------------------------------------------------------------
# AgentCore Runtime entrypoint
# ---------------------------------------------------------------------------
def test_runtime_handler_scopes_requests_to_the_runtime_session(monkeypatch):
    import src.runtime as runtime_mod

    seen = {}
    monkeypatch.setattr(runtime_mod, "invoke",
                        lambda payload, session_id=None: seen.update(session=session_id) or {})
    runtime_mod.handler({"prompt": "hi"}, SimpleNamespace(session_id="rt-session-1"))
    assert seen["session"] == "rt-session-1"


# ---------------------------------------------------------------------------
# Infrastructure
# ---------------------------------------------------------------------------
def test_stack_uses_agentcore_not_bedrock_agents():
    cdk = pytest.importorskip("aws_cdk")
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cdk"))
    from agent_stack import AgenticCoreObservabilityStack

    app = cdk.App()
    stack = AgenticCoreObservabilityStack(
        app, "Test", env=cdk.Environment(account="123456789012", region="us-east-1")
    )
    template = cdk.assertions.Template.from_stack(stack)
    resources = template.to_json()["Resources"].values()
    types = {r["Type"] for r in resources}

    assert "AWS::Bedrock::Agent" not in types
    assert "AWS::Bedrock::AgentAlias" not in types
    template.resource_count_is("AWS::BedrockAgentCore::Runtime", 1)
    template.resource_count_is("AWS::BedrockAgentCore::Memory", 1)

    role = next(r for r in resources if r["Type"] == "AWS::IAM::Role")
    trust = role["Properties"]["AssumeRolePolicyDocument"]["Statement"][0]
    assert trust["Principal"] == {"Service": "bedrock-agentcore.amazonaws.com"}
    assert trust["Condition"]["StringEquals"] == {"aws:SourceAccount": "123456789012"}

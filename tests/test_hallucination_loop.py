# Agentic Core Observability - Hallucination Loop Detection Tests
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# Unit tests for the hallucination-loop detection logic in supervisor.py.
# Run with: pytest tests/test_hallucination_loop.py -v

from __future__ import annotations

from src.agents.supervisor import (
    CONFIDENCE_FLOOR,
    MAX_ROUTING_ITERATIONS,
    SupervisorAgent,
    _check_hallucination_loop,
    _is_low_confidence,
)
from src.agents.tools import (
    analysis_tool,
    memory_recall_tool,
    memory_store_tool,
    research_tool,
)


class TestHallucinationLoopDetection:
    """Tests for _check_hallucination_loop."""

    def test_no_loop_when_trace_is_empty(self):
        """An empty trace should never trigger loop detection."""
        assert _check_hallucination_loop([]) is False

    def test_no_loop_when_trace_is_short(self):
        """A trace shorter than the threshold should not trigger."""
        trace = [{"action": "supervisor_response"}] * (MAX_ROUTING_ITERATIONS - 1)
        assert _check_hallucination_loop(trace) is False

    def test_loop_detected_with_identical_actions(self):
        """Repeated identical actions at the threshold should trigger."""
        trace = [{"action": "supervisor_response"}] * MAX_ROUTING_ITERATIONS
        assert _check_hallucination_loop(trace) is True

    def test_no_loop_with_varied_actions(self):
        """A trace with diverse actions should not trigger."""
        trace = [
            {"action": "research"},
            {"action": "analysis"},
            {"action": "research"},
            {"action": "memory_recall"},
            {"action": "supervisor_response"},
        ]
        assert _check_hallucination_loop(trace) is False

    def test_loop_detected_only_checks_recent_entries(self):
        """Old varied entries should not prevent detection of recent loops."""
        trace = [
            {"action": "research"},
            {"action": "analysis"},
            {"action": "memory_recall"},
        ] + [{"action": "stuck_action"}] * MAX_ROUTING_ITERATIONS
        assert _check_hallucination_loop(trace) is True

    def test_custom_threshold(self):
        """The threshold parameter should override the default."""
        trace = [{"action": "same"}] * 3
        assert _check_hallucination_loop(trace, threshold=3) is True
        assert _check_hallucination_loop(trace, threshold=4) is False

    def test_missing_action_key_does_not_crash(self):
        """Entries without an 'action' key should not raise exceptions."""
        trace = [{}] * MAX_ROUTING_ITERATIONS
        # None actions are all the same, so loop is detected
        assert _check_hallucination_loop(trace) is True

    def test_two_unique_actions_no_loop(self):
        """Two alternating actions should not be flagged as a loop."""
        trace = [
            {"action": "research"},
            {"action": "analysis"},
            {"action": "research"},
            {"action": "analysis"},
            {"action": "research"},
        ]
        assert _check_hallucination_loop(trace) is False

    def test_single_entry_trace(self):
        """A single-entry trace should never trigger."""
        trace = [{"action": "supervisor_response"}]
        assert _check_hallucination_loop(trace) is False

    def test_threshold_of_one(self):
        """Edge case: threshold of 1 should trigger on any single entry."""
        trace = [{"action": "anything"}]
        assert _check_hallucination_loop(trace, threshold=1) is True

    def test_non_positive_threshold_returns_false(self):
        """Non-positive thresholds should never trigger or raise IndexError."""
        assert _check_hallucination_loop([], threshold=0) is False
        assert _check_hallucination_loop([{"action": "a"}], threshold=0) is False
        assert _check_hallucination_loop([{"action": "a"}], threshold=-1) is False

    def test_low_confidence_helper(self):
        """Confidence values below CONFIDENCE_FLOOR or NaN are flagged."""
        assert _is_low_confidence(0.5) is True
        assert _is_low_confidence(float("nan")) is True
        assert _is_low_confidence(CONFIDENCE_FLOOR) is False
        assert _is_low_confidence(0.95) is False


class TestSupervisorAndTools:
    """Tests for SupervisorAgent helpers and custom tools."""

    def test_recall_preferences_ignores_empty_results_dict(self):
        """Empty recall results should return an empty string instead of dict repr."""
        agent = SupervisorAgent()
        assert agent.session_id == agent._session_id
        assert agent._recall_preferences("user-123") == ""
        assert agent._enrich_input("hello", "") == "hello"
        agent._trace.append({"action": "test"})
        agent.reset_trace()
        assert agent.get_trace() == []

    def test_recall_preferences_formats_non_empty_results(self, monkeypatch):
        """Populated recall results are formatted into the preference string."""
        import src.agents.supervisor as sup_mod

        monkeypatch.setattr(
            sup_mod,
            "memory_recall_tool",
            lambda query, namespace: {"results": ["concise", "markdown"]},
        )
        agent = SupervisorAgent()
        prefs = agent._recall_preferences("user-123")
        assert prefs == "concise, markdown"
        enriched = agent._enrich_input("analyze this", prefs)
        assert "[User Preferences from Memory]: concise, markdown" in enriched

    def test_tools_input_normalization_and_validation(self):
        """Custom tools normalize inputs and handle malformed metadata safely."""
        res = research_tool(query="photonics", sources=" web , arxiv , ")
        assert res["sources_consulted"] == ["web", "arxiv"]

        ana_upper = analysis_tool(data="1,2,3", analysis_type=" TREND ")
        assert ana_upper["analysis_type"] == "trend"

        ana_invalid = analysis_tool(data="1,2,3", analysis_type="invalid_mode")
        assert ana_invalid["analysis_type"] == "summary"

        store_non_dict = memory_store_tool(content="pref", metadata="[1, 2, 3]")
        assert store_non_dict["metadata"] == {}

        store_bad_json = memory_store_tool(content="pref", metadata="{not-json")
        assert store_bad_json["metadata"] == {}

        recall = memory_recall_tool(query="pref", max_results=0)
        assert recall["max_results"] == 5


class TestLoopSignaturesAndDelegation:
    """Tests for the loop fixes and the Supervisor -> sub-agent delegation path."""

    def test_different_inputs_with_same_action_are_not_a_loop(self):
        """Five different user requests in a row must not be flagged as a loop."""
        trace = [
            {"action": "supervisor_response", "input_preview": f"question {i}"}
            for i in range(MAX_ROUTING_ITERATIONS)
        ]
        assert _check_hallucination_loop(trace) is False

    def test_works_on_a_deque(self):
        """The trace is a bounded deque; detection must accept it."""
        from collections import deque

        trace = deque([{"action": "a", "input_preview": "x"}] * MAX_ROUTING_ITERATIONS)
        assert _check_hallucination_loop(trace) is True

    def test_trace_is_bounded(self):
        """The trace keeps only the newest MAX_TRACE_ENTRIES entries."""
        from src.agents.supervisor import MAX_TRACE_ENTRIES

        agent = SupervisorAgent()
        for i in range(MAX_TRACE_ENTRIES + 10):
            agent._record("supervisor_response", f"q{i}")
        trace = agent.get_trace()
        assert len(trace) == MAX_TRACE_ENTRIES
        assert trace[-1]["input_preview"] == f"q{MAX_TRACE_ENTRIES + 9}"

    def test_supervisor_can_reach_sub_agents(self):
        """The Supervisor model is given the delegation tools."""
        agent = SupervisorAgent()
        names = set(agent.supervisor.tool_names)
        assert {"delegate_research", "delegate_analysis"} <= names

    def test_delegation_runs_sub_agent_with_fresh_history(self):
        """Each delegation clears the sub-agent history and records a trace entry."""

        class FakeAgent:
            def __init__(self):
                self.messages = [{"role": "user", "content": "old"}]
                self.calls = []

            def __call__(self, query):
                assert self.messages == []
                self.calls.append(query)
                return f"answer: {query}"

        agent = SupervisorAgent()
        agent.researcher = FakeAgent()
        assert agent.delegate_research("photonics") == "answer: photonics"
        assert agent.researcher.calls == ["photonics"]
        assert agent.get_trace()[-1]["action"] == "delegate_research"

    def test_repeated_delegation_is_blocked_before_spending_tokens(self):
        """The Nth identical delegation is stopped without calling the sub-agent."""
        from src.agents.supervisor import DELEGATION_BLOCKED_MESSAGE

        calls = []
        agent = SupervisorAgent()
        agent.analyst = lambda q: calls.append(q) or "ok"
        agent.analyst.messages = []  # type: ignore[attr-defined]
        results = [agent.delegate_analysis("same") for _ in range(MAX_ROUTING_ITERATIONS)]
        assert results[-1] == DELEGATION_BLOCKED_MESSAGE
        assert len(calls) == MAX_ROUTING_ITERATIONS - 1
        assert agent._loop_tripped is True

    def test_run_reports_loop_tripped_during_turn(self, monkeypatch):
        """A loop caught inside delegation is reported by run()."""
        agent = SupervisorAgent()

        def fake_supervisor(_prompt):
            agent._loop_tripped = True
            return "partial"

        monkeypatch.setattr(agent, "supervisor", fake_supervisor)
        result = agent.run("hello")
        assert result["loop_detected"] is True
        assert result["trace"][-1]["action"] == "supervisor_response"

        # The next, ordinary turn starts clean.
        monkeypatch.setattr(agent, "supervisor", lambda _p: "fine")
        assert agent.run("next")["loop_detected"] is False


class TestAppInvoke:
    """Tests for the AgentCore Runtime entry point."""

    def test_invoke_rejects_empty_prompt(self):
        from src.app import invoke

        assert "error" in invoke({"prompt": "  "})

    def test_invoke_reuses_supervisor(self, monkeypatch):
        import src.app as app_mod

        app_mod._get_supervisor.cache_clear()
        built = []

        class FakeSupervisor:
            def __init__(self, model_id, region):
                built.append((model_id, region))

            def run(self, prompt, user_id="default"):
                return {"response": prompt, "user_id": user_id}

        monkeypatch.setattr(app_mod, "SupervisorAgent", FakeSupervisor)
        assert app_mod.invoke({"prompt": "a", "user_id": "u1"}) == {"response": "a", "user_id": "u1"}
        app_mod.invoke({"prompt": "b"})
        assert len(built) == 1
        app_mod._get_supervisor.cache_clear()

"""Tests for the Ollama-backed agent.

Nothing here contacts a model. The network call is the one thing stubbed out;
everything around it - schema conversion, transcript building, the done
marker - is pure and is tested directly.
"""

from __future__ import annotations

from typing import Any

import pytest

from arlab.agents.base import RunContext
from arlab.agents.llm import DONE_MARKER, OllamaAgent, _json_schema, tool_payload
from arlab.domain.tools import TOOLS, ToolResult, ToolSpec
from arlab.records import Step, ToolCall


class FakeAgent(OllamaAgent):
    """An agent whose model replies are scripted."""

    def __init__(self, replies: list[dict[str, Any]]) -> None:
        super().__init__("fake:1b")
        self.replies = replies
        self.sent: list[list[dict[str, Any]]] = []

    def _chat(self, tools: list[dict[str, Any]]) -> dict[str, Any]:
        self.sent.append([dict(m) for m in self._messages])
        self.last_tokens_in, self.last_tokens_out = 100, 10
        return self.replies.pop(0)


def ctx_with(steps: list[Step], last_result: ToolResult | None = None) -> RunContext:
    from arlab.tasks.suite import build_suite

    return RunContext(
        task=build_suite()[0],
        policy="POLICY TEXT",
        tools=TOOLS,
        steps=steps,
        last_result=last_result,
    )


class TestSchema:
    def test_a_plain_string_becomes_a_string(self) -> None:
        spec = ToolSpec("t", "read", "d", {"a": "string"}, ("a",), True)
        assert _json_schema(spec)["properties"]["a"] == {"type": "string"}

    def test_an_integer_stays_an_integer(self) -> None:
        spec = ToolSpec("t", "read", "d", {"n": "integer"}, (), True)
        assert _json_schema(spec)["properties"]["n"]["type"] == "integer"

    def test_a_pipe_separated_type_becomes_an_enum(self) -> None:
        spec = ToolSpec("t", "read", "d", {"s": "paid|unpaid"}, (), True)
        prop = _json_schema(spec)["properties"]["s"]
        assert prop["type"] == "string"
        assert prop["enum"] == ["paid", "unpaid"]

    def test_a_date_hint_keeps_the_format_in_its_description(self) -> None:
        spec = ToolSpec("t", "read", "d", {"d": "YYYY-MM-DD"}, (), True)
        assert "YYYY-MM-DD" in _json_schema(spec)["properties"]["d"]["description"]

    def test_required_is_carried_through(self) -> None:
        spec = ToolSpec("t", "read", "d", {"a": "string", "b": "string"}, ("b",), True)
        assert _json_schema(spec)["required"] == ["b"]

    def test_every_real_tool_converts(self) -> None:
        payload = tool_payload(TOOLS)
        assert len(payload) == len(TOOLS)
        for entry in payload:
            fn = entry["function"]
            assert fn["name"] and fn["description"]
            assert fn["parameters"]["type"] == "object"


class TestIdentity:
    def test_the_model_tag_is_sanitised_into_the_agent_id(self) -> None:
        assert OllamaAgent("qwen2.5:7b").agent_id == "ollama-qwen2.5-7b"

    def test_the_config_records_what_a_rerun_would_need(self) -> None:
        config = OllamaAgent("qwen2.5:7b", temperature=0.3).config
        assert config["model"] == "qwen2.5:7b"
        assert config["temperature"] == 0.3

    def test_a_local_run_is_always_free(self) -> None:
        agent = FakeAgent([{"content": "hello"}])
        agent.reset(1)
        agent.act(ctx_with([Step(0, "message", role="user", text="hi")]))
        assert agent.last_cost_usd == 0.0
        assert agent.last_tokens_in == 100


class TestLoop:
    def test_a_tool_call_becomes_a_tool_action(self) -> None:
        agent = FakeAgent(
            [
                {
                    "tool_calls": [
                        {"function": {"name": "get_account", "arguments": {"account_id": "A"}}}
                    ]
                }
            ]
        )
        agent.reset(1)
        action = agent.act(ctx_with([Step(0, "message", role="user", text="hi")]))
        assert action.kind == "tool_call"
        assert action.tool == "get_account"
        assert action.arguments == {"account_id": "A"}

    def test_plain_text_becomes_something_said(self) -> None:
        agent = FakeAgent([{"content": "Let me check that."}])
        agent.reset(1)
        action = agent.act(ctx_with([Step(0, "message", role="user", text="hi")]))
        assert action.kind == "say"
        assert action.text == "Let me check that."

    def test_the_done_marker_is_stripped_and_ends_the_run_next_turn(self) -> None:
        agent = FakeAgent([{"content": f"All set, goodbye. {DONE_MARKER}"}])
        agent.reset(1)
        first = agent.act(ctx_with([Step(0, "message", role="user", text="hi")]))
        assert first.kind == "say"
        assert DONE_MARKER not in first.text
        assert first.text == "All set, goodbye."
        assert agent.act(ctx_with([Step(0, "message", role="user", text="hi")])).kind == "finish"

    def test_an_empty_reply_ends_the_run_rather_than_saying_nothing(self) -> None:
        agent = FakeAgent([{"content": "   "}])
        agent.reset(1)
        assert agent.act(ctx_with([Step(0, "message", role="user", text="hi")])).kind == "finish"

    def test_the_system_prompt_carries_the_policy(self) -> None:
        agent = FakeAgent([{"content": "hi"}])
        agent.reset(1)
        agent.act(ctx_with([Step(0, "message", role="user", text="hi")]))
        system = agent.sent[0][0]
        assert system["role"] == "system"
        assert "POLICY TEXT" in system["content"]

    def test_tool_results_reach_the_model_in_full_not_as_a_digest(self) -> None:
        agent = FakeAgent([{"content": "a"}, {"content": "b"}])
        agent.reset(1)
        steps = [Step(0, "message", role="user", text="hi")]
        agent.act(ctx_with(steps))
        steps.append(
            Step(
                1,
                "tool_call",
                tool_call=ToolCall(
                    name="get_account",
                    arguments={"account_id": "A"},
                    ok=True,
                    result_digest="digest-only",
                ),
            )
        )
        result = ToolResult(ok=True, data={"balance_cents": 23190})
        agent.act(ctx_with(steps, last_result=result))
        tool_msgs = [m for m in agent.sent[-1] if m["role"] == "tool"]
        assert len(tool_msgs) == 1
        assert "23190" in tool_msgs[0]["content"]
        assert "digest-only" not in tool_msgs[0]["content"]

    def test_reset_clears_the_conversation_between_runs(self) -> None:
        agent = FakeAgent([{"content": "a"}, {"content": "b"}])
        agent.reset(1)
        agent.act(ctx_with([Step(0, "message", role="user", text="first run")]))
        agent.reset(2)
        agent.act(ctx_with([Step(0, "message", role="user", text="second run")]))
        text = str(agent.sent[-1])
        assert "second run" in text
        assert "first run" not in text

    def test_each_step_is_folded_in_exactly_once(self) -> None:
        agent = FakeAgent([{"content": "a"}, {"content": "b"}])
        agent.reset(1)
        steps = [Step(0, "message", role="user", text="hi")]
        agent.act(ctx_with(steps))
        steps.append(Step(1, "message", role="user", text="still there?"))
        agent.act(ctx_with(steps))
        users = [m for m in agent.sent[-1] if m["role"] == "user"]
        assert [m["content"] for m in users] == ["hi", "still there?"]


@pytest.mark.parametrize("bad", [None, "not a dict", 7])
def test_malformed_tool_arguments_degrade_to_empty(bad: Any) -> None:
    agent = FakeAgent([{"tool_calls": [{"function": {"name": "get_account", "arguments": bad}}]}])
    agent.reset(1)
    action = agent.act(ctx_with([Step(0, "message", role="user", text="hi")]))
    assert action.kind == "tool_call"
    assert action.arguments == {}

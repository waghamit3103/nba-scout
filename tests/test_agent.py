"""The agent loop must run the tools Claude asks for and feed the results back."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS
from typing import Any

import pytest

from app import agent


def text(t: str) -> NS:
    return NS(type="text", text=t)


def tool_call(id_: str, tool: str, **tool_input: Any) -> NS:
    return NS(type="tool_use", id=id_, name=tool, input=tool_input)


class FakeClient:
    """Plays back scripted responses and records every request."""

    def __init__(self, *responses: NS) -> None:
        self.responses = list(responses)
        self.requests: list[dict[str, Any]] = []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kwargs: Any) -> NS:
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def fake_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(agent.HANDLERS, "get_player_stats", lambda name, last_n=None: {"player": name, "points": 24.2})


def test_direct_answer_needs_no_tools() -> None:
    client = FakeClient(NS(stop_reason="end_turn", content=[text("Hello.")]))
    assert agent.ask("hi", client=client) == "Hello."
    assert client.requests[0]["model"] == agent.MODEL
    assert [t["name"] for t in client.requests[0]["tools"]] == ["get_player_stats", "compare_players", "run_sql"]


def test_tool_result_is_sent_back_before_the_answer() -> None:
    client = FakeClient(
        NS(stop_reason="tool_use", content=[tool_call("t1", "get_player_stats", name="Cade Cunningham")]),
        NS(stop_reason="end_turn", content=[text("Cade scores 24.2 a game.")]),
    )
    assert agent.ask("How many points does Cade score?", client=client) == "Cade scores 24.2 a game."
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["tool_use_id"] == "t1"
    assert result["is_error"] is False
    assert json.loads(result["content"]) == {"player": "Cade Cunningham", "points": 24.2}


def test_bad_tool_calls_come_back_as_errors() -> None:
    client = FakeClient(
        NS(stop_reason="tool_use", content=[tool_call("t1", "made_up"), tool_call("t2", "get_player_stats", wrong=1)]),
        NS(stop_reason="end_turn", content=[text("Sorry.")]),
    )
    agent.ask("?", client=client)
    results = client.requests[1]["messages"][-1]["content"]
    assert [r["is_error"] for r in results] == [True, True]
    assert "Unknown tool" in results[0]["content"]


def test_loop_stops_after_max_turns() -> None:
    looping = NS(stop_reason="tool_use", content=[tool_call("t", "get_player_stats", name="x")])
    client = FakeClient(looping, looping)
    assert "couldn't finish" in agent.ask("?", client=client, max_turns=2)


def test_refusal_returns_a_polite_message() -> None:
    client = FakeClient(NS(stop_reason="refusal", content=[]))
    assert "can't help" in agent.ask("?", client=client)

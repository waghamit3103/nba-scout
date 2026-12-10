"""The scouting agent: a Claude tool-use loop over the NBA stats tools."""

from __future__ import annotations

import json
import sys
from typing import Any, Callable

import anthropic

from app.tools import (
    COMPARE_PLAYERS_TOOL,
    GET_PLAYER_STATS_TOOL,
    RUN_SQL_TOOL,
    compare_players,
    get_player_stats,
    run_sql,
)

MODEL = "claude-opus-5-5"
MAX_TURNS = 10

SYSTEM_PROMPT = """You are an NBA scout answering questions about the current regular season.
Answer only from what the tools return; never use stats from memory. Prefer get_player_stats and
compare_players for one or a few named players, and run_sql for rankings, filters or team questions.
When a player has played only a few games, say so before drawing conclusions. If a tool returns
candidate names, pick the one the question clearly means or ask which player was meant.
Answer like an analyst: lead with the answer, then the numbers behind it, in a few sentences."""

TOOLS: list[dict[str, Any]] = [GET_PLAYER_STATS_TOOL, COMPARE_PLAYERS_TOOL, RUN_SQL_TOOL]

HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "get_player_stats": get_player_stats,
    "compare_players": compare_players,
    "run_sql": run_sql,
}


def run_tool(name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
    """Run one tool call and return (JSON result, is_error)."""
    handler = HANDLERS.get(name)
    if handler is None:
        return json.dumps({"error": f"Unknown tool: {name}"}), True
    try:
        result = handler(**tool_input)
    except TypeError as exc:  # wrong or missing arguments
        return json.dumps({"error": f"Bad arguments for {name}: {exc}"}), True
    return json.dumps(result), "error" in result


def ask(question: str, client: Any | None = None, max_turns: int = MAX_TURNS) -> str:
    """Answer a question, letting Claude call the stats tools until it has what it needs."""
    client = client or anthropic.Anthropic()
    messages: list[dict[str, Any]] = [{"role": "user", "content": question}]

    for _ in range(max_turns):
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            return "Sorry, I can't help with that question."

        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            return "".join(b.text for b in response.content if b.type == "text").strip()

        results = []
        for block in response.content:
            if block.type == "tool_use":
                content, is_error = run_tool(block.name, block.input)
                results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": content, "is_error": is_error}
                )
        messages.append({"role": "user", "content": results})

    return f"I couldn't finish within {max_turns} steps; try a narrower question."


def main() -> None:
    question = " ".join(sys.argv[1:]) or input("Question: ")
    print(ask(question))


if __name__ == "__main__":
    main()

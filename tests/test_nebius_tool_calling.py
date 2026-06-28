"""Live smoke test: confirm the app can call a Nebius model and use tools.

This test makes a real API call, so it is **skipped automatically** unless
``NEBIUS_API_KEY`` is set (in the repo-root ``.env`` or the environment). Once
you have filled in your key, run just this test with:

    uv run pytest tests/test_nebius_tool_calling.py -v -s

Override the model under test with the NEBIUS_MODEL env var; it defaults to a
tool-calling-capable chat model from the Nebius catalog.
"""

import json
import os
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv

# Make `src/` importable and load the repo-root .env.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
load_dotenv()

from agent.nebius_model import create_model  # noqa: E402

# Default to a tool-calling model; override via NEBIUS_MODEL.
TEST_MODEL = os.environ.get("NEBIUS_MODEL", "meta-llama/Llama-3.3-70B-Instruct")

pytestmark = pytest.mark.skipif(
    not os.environ.get("NEBIUS_API_KEY"),
    reason="NEBIUS_API_KEY not set — fill in .env to run the live Nebius test.",
)

# A trivial tool the model can choose to call.
WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_current_weather",
        "description": "Get the current weather for a city.",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "City name, e.g. 'Paris'."}
            },
            "required": ["city"],
        },
    },
}


def _fake_weather(city: str) -> str:
    return f"It is 21°C and sunny in {city}."


def test_nebius_chat_basic():
    """The model responds to a plain chat message."""
    model = create_model(TEST_MODEL, temperature=0)
    resp = model.chat([{"role": "user", "content": "Reply with exactly: pong"}])
    content = resp.choices[0].message.content
    print(f"\n[chat] model={TEST_MODEL} -> {content!r}")
    assert content and content.strip(), "Expected a non-empty reply"


def test_nebius_tool_calling_round_trip():
    """The model requests the tool, we run it, and it uses the result."""
    model = create_model(TEST_MODEL, temperature=0)
    messages = [
        {"role": "user", "content": "What's the weather in Tokyo? Use the tool."}
    ]

    # 1) First turn — expect a tool call.
    first = model.chat(messages, tools=[WEATHER_TOOL], tool_choice="auto")
    msg = first.choices[0].message
    assert msg.tool_calls, "Model did not request a tool call"
    call = msg.tool_calls[0]
    args = json.loads(call.function.arguments)
    print(f"\n[tool] requested {call.function.name}({args})")
    assert call.function.name == "get_current_weather"
    assert "city" in args

    # 2) Run the tool and feed the result back.
    result = _fake_weather(args["city"])
    messages.extend(
        [
            msg.model_dump(),
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": result,
            },
        ]
    )
    # Don't re-offer the tool, so the model answers from the result instead of
    # calling it again.
    second = model.chat(messages)
    final = second.choices[0].message.content
    print(f"[tool] final answer -> {final!r}")
    assert final and ("21" in final or "sunny" in final.lower()), (
        "Model did not incorporate the tool result"
    )

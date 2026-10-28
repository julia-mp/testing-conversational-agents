from types import SimpleNamespace

import pytest

import core.client as client_module
from core.client import LiteLLMClient

TOOLS = [{"type": "function", "function": {"name": "peek", "parameters": {}}}]


def _tool_call(call_id: str = "c1"):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name="peek", arguments="{}"),
    )


def _response(*, content=None, tool_calls=None, finish_reason="stop"):
    return SimpleNamespace(
        model="stub/model",
        usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tool_calls),
                finish_reason=finish_reason,
            )
        ],
    )


def _run(monkeypatch, completions, **kwargs):
    """Drive one generation over a scripted sequence of provider responses."""
    calls = iter(completions)

    def fake_completion(**_):
        return next(calls)

    monkeypatch.setattr(client_module.litellm, "completion", fake_completion)
    return LiteLLMClient().generate(
        system_prompt="s",
        user_message="u",
        model="stub/model",
        tools=TOOLS,
        tool_dispatcher=lambda name, args: {"ok": True},
        **kwargs,
    )


def test_agent_that_stops_on_its_own_is_not_flagged(monkeypatch):
    result = _run(
        monkeypatch,
        [
            _response(tool_calls=[_tool_call()]),
            _response(content="done"),
        ],
        max_tool_steps=4,
    )
    assert result.response == "done"
    assert result.tool_steps_exhausted is False
    assert result.max_tool_steps == 4
    assert len(result.tool_calls) == 1


def test_run_cut_off_by_the_turn_cap_is_flagged(monkeypatch):
    result = _run(
        monkeypatch,
        [
            _response(tool_calls=[_tool_call()]),
            _response(tool_calls=[_tool_call()]),
            _response(content="forced answer"),
        ],
        max_tool_steps=2,
    )
    assert result.response == "forced answer"
    assert result.error is None
    assert result.tool_steps_exhausted is True
    assert result.max_tool_steps == 2
    assert len(result.tool_calls) == 2


def test_parallel_calls_share_one_turn_index(monkeypatch):
    result = _run(
        monkeypatch,
        [
            _response(tool_calls=[_tool_call("a"), _tool_call("b"), _tool_call("c")]),
            _response(content="done"),
        ],
        max_tool_steps=4,
    )
    assert [call.index for call in result.tool_calls] == [0, 0, 0]
    assert result.tool_steps_exhausted is False


@pytest.mark.parametrize(
    "model, routed",
    [
        ("openai/gpt-6-sol", "openai/responses/gpt-6-sol"),
        ("openai/gpt-6-luna", "openai/responses/gpt-6-luna"),
        ("openai/responses/gpt-6-sol", "openai/responses/gpt-6-sol"),
        ("openai/gpt-5.4", "openai/gpt-5.4"),
        ("anthropic/claude-sonnet-5", "anthropic/claude-sonnet-5"),
        ("dashscope/qwen3.8-27b", "dashscope/qwen3.8-27b"),
    ],
)
def test_responses_api_routing_follows_model(model, routed):
    assert client_module._route(model) == routed


def test_dashscope_calls_are_streamed_and_reassembled(monkeypatch):
    from litellm.types.utils import Delta, ModelResponseStream, StreamingChoices, Usage

    def chunk(delta=None, finish_reason=None, usage=None):
        choices = [] if usage else [
            StreamingChoices(index=0, delta=Delta(**(delta or {})), finish_reason=finish_reason)
        ]
        made = ModelResponseStream(id="x", model="qwen3.8-27b", choices=choices)
        if usage:
            made.usage = usage
        return made

    seen = {}

    def fake_completion(**kwargs):
        seen.update(kwargs)
        return iter([
            chunk({"role": "assistant", "reasoning_content": "thinking"}),
            chunk({"content": "Hello "}),
            chunk({"content": "world"}),
            chunk(finish_reason="stop"),
            chunk(usage=Usage(prompt_tokens=100, completion_tokens=5000, total_tokens=5100)),
        ])

    monkeypatch.setattr(client_module.litellm, "completion", fake_completion)
    result = LiteLLMClient().generate(
        system_prompt="s", user_message="u", model="dashscope/qwen3.8-27b"
    )
    assert seen["stream"] is True
    assert result.response == "Hello world"
    assert result.finish_reason == "stop"
    assert (result.input_tokens, result.output_tokens) == (100, 5000)
    assert result.error is None


def test_other_providers_are_not_streamed(monkeypatch):
    seen = {}

    def fake_completion(**kwargs):
        seen.update(kwargs)
        return _response(content="done")

    monkeypatch.setattr(client_module.litellm, "completion", fake_completion)
    LiteLLMClient().generate(system_prompt="s", user_message="u", model="anthropic/claude-sonnet-5")
    assert "stream" not in seen


@pytest.mark.parametrize(
    "model, streamed",
    [
        ("dashscope/qwen3.8-27b", True),
        ("openrouter/qwen/qwen3.8-27b", True),
        ("openrouter/openai/gpt-6-sol", False),
        ("anthropic/claude-sonnet-5", False),
    ],
)
def test_qwen_is_streamed_on_every_provider(model, streamed):
    assert client_module._streams(model) is streamed


def test_extra_body_is_sent_with_every_call(monkeypatch):
    sent = []

    def fake_completion(**kwargs):
        sent.append(kwargs)
        return _response(content="done")

    monkeypatch.setattr(client_module.litellm, "completion", fake_completion)
    pin = {"provider": {"order": ["alibaba"], "allow_fallbacks": False}}
    LiteLLMClient().generate(
        system_prompt="s", user_message="u", model="anthropic/claude-sonnet-5", extra_body=pin
    )
    assert sent[0]["extra_body"] == pin


def test_no_extra_body_when_unset(monkeypatch):
    seen = {}

    def fake_completion(**kwargs):
        seen.update(kwargs)
        return _response(content="done")

    monkeypatch.setattr(client_module.litellm, "completion", fake_completion)
    LiteLLMClient().generate(system_prompt="s", user_message="u", model="anthropic/claude-sonnet-5")
    assert "extra_body" not in seen


@pytest.mark.parametrize("effort", [None, "low"])
def test_reasoning_effort_is_sent_only_when_set(monkeypatch, effort):
    sent = []

    def fake_completion(**kwargs):
        sent.append(kwargs)
        return _response(content="done")

    monkeypatch.setattr(client_module.litellm, "completion", fake_completion)
    LiteLLMClient().generate(
        system_prompt="s", user_message="u", model="stub/model", reasoning_effort=effort
    )
    assert sent[0].get("reasoning_effort") == effort
    assert ("reasoning_effort" in sent[0]) is (effort is not None)

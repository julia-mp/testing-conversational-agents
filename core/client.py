import json
import os
import re

import litellm

from typing import Any, Callable, Optional
from dotenv import load_dotenv

from models import (
    AgentResponse,
    ToolCall,
)

load_dotenv()


def _bare_model(model: str) -> str:
    """Strip the litellm ``provider/`` prefix, e.g. ``openai/gpt-6-sol`` -> ``gpt-6-sol``."""
    return model.split("/")[-1]


# Retries for transient API failures (429 / 5xx / timeouts) only; litellm backs
# off between attempts.
NUM_RETRIES = 3

# Hard cap for a single provider call (seconds). Without this, a stuck provider
# request can block one case indefinitely and stall the whole serial run.
COMPLETION_TIMEOUT_S = float(os.getenv("LITELLM_COMPLETION_TIMEOUT_S", "180"))


_GPT6_PLUS_RE = re.compile(r"^gpt-([6-9]|\d{2,})")


def _uses_responses_api(model: str) -> bool:
    """GPT-6+ rejects function tools on /chat/completions unless reasoning is turned off,
    so tool runs would lose reasoning . These models go through the Responses API instead,
    which takes tools at the default effort."""
    return _GPT6_PLUS_RE.match(_bare_model(model)) is not None


def _route(model: str) -> str:
    """litellm model string for the call: ``openai/responses/<id>`` makes
    litellm bridge the chat-shaped request to the Responses API, mapping
    ``max_tokens`` to ``max_output_tokens`` on the way."""
    if _uses_responses_api(model) and "responses/" not in model:
        return f"openai/responses/{_bare_model(model)}"
    return model


def _streams(model: str) -> bool:
    return model.startswith(("dashscope/", "openrouter/qwen/"))


def _complete(**kwargs: Any) -> Any:
    """One provider call. Qwen (DashScope or OpenRouter) is streamed and reassembled into the
    same response object: its thinking can run for many minutes before the first
    answer token, and a non-streaming call sends nothing back until the end, so
    the whole reasoning time counted against COMPLETION_TIMEOUT_S and long calls
    were cut off and restarted."""
    if not _streams(kwargs["model"]):
        return litellm.completion(**kwargs)
    chunks = list(litellm.completion(**kwargs, stream=True, stream_options={"include_usage": True}))
    return litellm.stream_chunk_builder(chunks, messages=kwargs["messages"])


def _is_anthropic(model: str) -> bool:
    return model.startswith("anthropic/") or _bare_model(model).startswith("claude-")


def _system_message(system_prompt: str, model: str) -> dict:
    """Build the system turn, marking it for prompt caching on Anthropic."""
    if not _is_anthropic(model):
        return {"role": "system", "content": system_prompt}
    return {
        "role": "system",
        "content": [
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }
        ],
    }

class LiteLLMClient:
    """
    LiteLLMClient is a thin wrapper around the litellm library, providing a structured interface
    for generating responses from a language model. It supports both single-shot and tool-calling
    interactions. All experimental variables (model, prompt) are explicit parameters
    """

    def generate(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float | None = None,
        max_tokens: int = 1024,
        conversation_history: Optional[list] = None,
        tools: Optional[list] = None,
        tool_dispatcher: Optional[Callable[[str, dict], Any]] = None,
        max_tool_steps: int = 40,
        extra_body: Optional[dict] = None,
        reasoning_effort: Optional[str] = None,
    ) -> AgentResponse:
        """
        Call the LLM and return a structured response model.

        If `tools` and a `tool_dispatcher`
        callable are provided, runs a tool-calling loop: each tool the model
        requests is dispatched via `tool_dispatcher(name, arguments) -> result`,
        the result is fed back, and every call is recorded in
        `AgentResponse.tool_calls`. Without tools, behaviour is single-shot.

        `extra_body` is sent verbatim with every call (models.yaml carries it,
        e.g. OpenRouter provider pinning). `reasoning_effort` is sent only when
        set; agents under test never set it, so they think at provider default.
        """
        messages = [_system_message(system_prompt, model)]

        if conversation_history:
            messages.extend(conversation_history)

        messages.append({"role": "user", "content": user_message})

        use_tools = bool(tools) and tool_dispatcher is not None
        tool_calls: list[ToolCall] = []
        final_answer_errors: list[str] = []
        tool_steps_exhausted = False
        input_tokens = 0
        output_tokens = 0
        final_text: str | None = None
        finish_reason: str | None = None
        model_name = model

        try:
            for i in range(max_tool_steps):
                completion_kwargs: dict[str, Any] = {
                    "model": _route(model),
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "num_retries": NUM_RETRIES,
                    "timeout": COMPLETION_TIMEOUT_S,
                }
                # Sent only when a caller sets one; a model that rejects it 400s
                if temperature is not None:
                    completion_kwargs["temperature"] = temperature
                if extra_body:
                    completion_kwargs["extra_body"] = extra_body
                if reasoning_effort is not None:
                    completion_kwargs["reasoning_effort"] = reasoning_effort
                if use_tools:
                    completion_kwargs["tools"] = tools
                    completion_kwargs["tool_choice"] = "auto"

                response = _complete(**completion_kwargs)

                model_name = response.model
                if response.usage:
                    input_tokens += response.usage.prompt_tokens
                    output_tokens += response.usage.completion_tokens

                msg = response.choices[0].message
                finish_reason = response.choices[0].finish_reason
                requested = msg.tool_calls if use_tools else None

                # Re-append the assistant turn in a provider-agnostic shape.
                assistant_msg: dict = {"role": "assistant", "content": msg.content or ""}
                if requested:
                    assistant_msg["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in requested
                    ]
                reasoning_items = getattr(msg, "reasoning_items", None)
                if reasoning_items:
                    assistant_msg["reasoning_items"] = reasoning_items
                messages.append(assistant_msg)

                if not requested:
                    final_text = msg.content
                    break

                for tc in requested:
                    name = tc.function.name
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    result = tool_dispatcher(name, args)
                    tool_calls.append(ToolCall(name=name, arguments=args, result=result, index=i))
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": name,
                            "content": json.dumps(result, ensure_ascii=False),
                        }
                    )

            # Tool budget exhausted mid-investigation: force a final text
            # answer from the evidence gathered so far
            if final_text is None and use_tools and messages[-1]["role"] == "tool":
                tool_steps_exhausted = True
                final_messages = messages + [
                    {
                        "role": "user",
                        "content": (
                            "Stop investigating. Based only on the evidence you "
                            "have already gathered, write your final answer now. "
                            "Do not call any more tools."
                        ),
                    }
                ]
                for final_kwargs in ({"tools": tools, "tool_choice": "none"}, {}):
                    completion_kwargs = {
                        "model": _route(model),
                        "messages": final_messages,
                        "max_tokens": max_tokens,
                        "num_retries": NUM_RETRIES,
                        "timeout": COMPLETION_TIMEOUT_S,
                        **final_kwargs,
                    }
                    if temperature is not None:
                        completion_kwargs["temperature"] = temperature
                    if extra_body:
                        completion_kwargs["extra_body"] = extra_body
                    try:
                        response = _complete(**completion_kwargs)
                    except Exception as e:
                        final_answer_errors.append(f"{type(e).__name__}: {e}")
                        continue
                    model_name = response.model
                    if response.usage:
                        input_tokens += response.usage.prompt_tokens
                        output_tokens += response.usage.completion_tokens
                    final_text = response.choices[0].message.content
                    finish_reason = response.choices[0].finish_reason
                    if final_text:
                        break

            # Never hand downstream code a successful-looking result with no text.
            error: str | None = None
            error_kind: str | None = None
            if not final_text:
                error_kind = "model"
                error = (
                    f"model returned no text (finish_reason={finish_reason}); "
                    f"if finish_reason is 'length', max_tokens={max_tokens} was "
                    "likely exhausted by reasoning tokens"
                )
                if use_tools and len(tool_calls) >= max_tool_steps:
                    error += (
                        f"; tool budget exhausted ({len(tool_calls)} calls, "
                        f"max_tool_steps={max_tool_steps})"
                    )
                if final_answer_errors:
                    error += "; forced-answer attempts failed: " + " | ".join(
                        final_answer_errors
                    )

            return AgentResponse(
                response=final_text,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model=model_name,
                error=error,
                error_kind=error_kind,
                tool_calls=tool_calls,
                tool_steps_exhausted=tool_steps_exhausted,
                max_tool_steps=max_tool_steps if use_tools else None,
                finish_reason=finish_reason,
            )
        except Exception as e:
            return AgentResponse(
                response=None,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model=model,
                error=f"{type(e).__name__}: {e}",
                # The call never came back
                error_kind="transport",
                tool_calls=tool_calls,
                tool_steps_exhausted=tool_steps_exhausted,
                max_tool_steps=max_tool_steps if use_tools else None,
            )

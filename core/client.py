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
    """Strip the litellm ``provider/`` prefix, e.g. ``openai/gpt-5.6-terra`` -> ``gpt-5.6-terra``."""
    return model.split("/")[-1]


# Models that reject any non-default temperature (passing one 400s):
#   - OpenAI o-series (o1/o3/o4...) and GPT-5.5+   (gpt-5.4 / gpt-4o are fine)
#   - Anthropic Opus 4.7+, Sonnet 5+, Fable/Mythos (Opus 4.6 / Sonnet 4.6 /
#     Haiku 4.5 still accept it)
# Extend the version bounds if a later minor keeps this constraint.
_FIXED_TEMPERATURE_RE = re.compile(
    r"^(o\d"
    r"|gpt-5\.[5-9]"
    r"|claude-(opus-4-[789]|opus-[5-9]|sonnet-[5-9]|fable-|mythos-))"
)


def _supports_custom_temperature(model: str) -> bool:
    return _FIXED_TEMPERATURE_RE.match(_bare_model(model)) is None


# Retries for transient API failures (429 / 5xx / timeouts) only; litellm backs
# off between attempts.
NUM_RETRIES = 3

# Hard cap for a single provider call (seconds). Without this, a stuck provider
# request can block one case indefinitely and stall the whole serial run.
COMPLETION_TIMEOUT_S = float(os.getenv("LITELLM_COMPLETION_TIMEOUT_S", "180"))


def _needs_reasoning_effort_none_for_tools(model: str) -> bool:
    """GPT-5.6 family rejects function tools on /chat/completions unless
    ``reasoning_effort='none'`` is set."""
    return _bare_model(model).startswith("gpt-5.6")


def _is_anthropic(model: str) -> bool:
    """True for Anthropic/Claude models, which support explicit prompt caching
    via ``cache_control``. OpenAI caches its prefixes automatically and Gemini
    caches implicitly, so neither needs (nor accepts) the marker."""
    return model.startswith("anthropic/") or _bare_model(model).startswith("claude-")


def _system_message(system_prompt: str, model: str) -> dict:
    """Build the system turn, marking it for prompt caching on Anthropic.

    This agent runs a tool-calling loop that re-sends the whole growing message
    history on every step, so the stable prefix (tool schemas + system prompt)
    is re-billed on each round — the dominant input-token cost. A single
    ``cache_control`` breakpoint on the system block caches that entire prefix:
    because tools render *before* system, the breakpoint covers tools + system
    together. Caching is a billing/latency optimization only — it does not
    change the model's outputs, so it is invisible to the functional-regression
    and behavioral-drift metrics.
    """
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
    interactions, allowing for flexible experimentation with different model configurations.
    All experimental variables (model, prompt) are explicit parameters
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
        max_tool_steps: int = 16,
    ) -> AgentResponse:
        """
        Call the LLM and return a structured response model.

        If `tools` (OpenAI/litellm-style function schemas) and a `tool_dispatcher`
        callable are provided, runs a tool-calling loop: each tool the model
        requests is dispatched via `tool_dispatcher(name, arguments) -> result`,
        the result is fed back, and every call is recorded in
        `AgentResponse.tool_calls`. Without tools, behaviour is single-shot.
        """
        messages = [_system_message(system_prompt, model)]

        if conversation_history:
            messages.extend(conversation_history)

        messages.append({"role": "user", "content": user_message})

        use_tools = bool(tools) and tool_dispatcher is not None
        # Record any requested generation params the target model won't honor,
        # so a silently-ignored config is visible in the persisted result.
        dropped_params: dict[str, Any] = {}
        if temperature is not None and not _supports_custom_temperature(model):
            dropped_params["temperature"] = temperature
        tool_calls: list[ToolCall] = []
        final_answer_errors: list[str] = []
        input_tokens = 0
        output_tokens = 0
        final_text: str | None = None
        finish_reason: str | None = None
        model_name = model

        try:
            for _ in range(max_tool_steps):
                completion_kwargs: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "num_retries": NUM_RETRIES,
                    "timeout": COMPLETION_TIMEOUT_S,
                }
                # temperature=None (the default) means the parameter is not sent
                # at all, so every model samples at its own provider default.
                # When one IS requested, models that removed the sampling
                # parameters still get it omitted rather than 400-ing the call;
                if temperature is not None and _supports_custom_temperature(model):
                    completion_kwargs["temperature"] = temperature
                if use_tools:
                    completion_kwargs["tools"] = tools
                    completion_kwargs["tool_choice"] = "auto"
                    if _needs_reasoning_effort_none_for_tools(model):
                        completion_kwargs["reasoning_effort"] = "none"

                response = litellm.completion(**completion_kwargs)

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
                    tool_calls.append(ToolCall(name=name, arguments=args, result=result))
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": name,
                            "content": json.dumps(result, ensure_ascii=False),
                        }
                    )

            # Tool budget exhausted mid-investigation: force a final text
            # answer from the evidence gathered so far,
            # so the run yields a scorable response instead of a wasted call.
            # The trace still records every tool call, so the ToolCallEvaluator
            # and drift metrics see the full (over-budget) behavior.
            if final_text is None and use_tools and messages[-1]["role"] == "tool":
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
                        "model": model,
                        "messages": final_messages,
                        "max_tokens": max_tokens,
                        "num_retries": NUM_RETRIES,
                        "timeout": COMPLETION_TIMEOUT_S,
                        **final_kwargs,
                    }
                    if temperature is not None and _supports_custom_temperature(model):
                        completion_kwargs["temperature"] = temperature
                    # Only relevant while tools are declared.
                    if final_kwargs and _needs_reasoning_effort_none_for_tools(model):
                        completion_kwargs["reasoning_effort"] = "none"
                    try:
                        response = litellm.completion(**completion_kwargs)
                    except Exception as e:
                        # Recorded rather than swallowed: if both attempts fail
                        # the run is lost, and the reason has to reach the raw
                        # result or it is undebuggable after the fact.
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

            # Never hand downstream code a successful-looking result with no
            # text. Reasoning models spend completion tokens on hidden
            # reasoning first, so a tight max_tokens can be exhausted before
            # any visible text is emitted (content=None, finish_reason=length).
            error: str | None = None
            if not final_text:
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
                tool_calls=tool_calls,
                dropped_params=dropped_params,
            )
        except Exception as e:
            return AgentResponse(
                response=None,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model=model,
                error=str(e),
                tool_calls=tool_calls,
                dropped_params=dropped_params,
            )

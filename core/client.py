import json

import litellm

from typing import Any, Callable, Optional
from dotenv import load_dotenv

from models import (
    AgentResponse,
    ToolCall,
)

load_dotenv()

class LiteLLMClient:
    """
    LiteLLMClient is a thin wrapper around the litellm library, providing a structured interface
    for generating responses from a language model. It supports both single-shot and tool-calling
    interactions, allowing for flexible experimentation with different model configurations.
    All experimental variables (model, prompt, temperature) are explicit parameters
    """

    def generate(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        conversation_history: Optional[list] = None,
        tools: Optional[list] = None,
        tool_dispatcher: Optional[Callable[[str, dict], Any]] = None,
        max_tool_steps: int = 8,
    ) -> AgentResponse:
        """
        Call the LLM and return a structured response model.

        If `tools` (OpenAI/litellm-style function schemas) and a `tool_dispatcher`
        callable are provided, runs a tool-calling loop: each tool the model
        requests is dispatched via `tool_dispatcher(name, arguments) -> result`,
        the result is fed back, and every call is recorded in
        `AgentResponse.tool_calls`. Without tools, behaviour is single-shot.
        """
        messages = [{"role": "system", "content": system_prompt}]

        if conversation_history:
            messages.extend(conversation_history)

        messages.append({"role": "user", "content": user_message})

        use_tools = bool(tools) and tool_dispatcher is not None
        tool_calls: list[ToolCall] = []
        input_tokens = 0
        output_tokens = 0
        final_text: str | None = None
        model_name = model

        try:
            for _ in range(max_tool_steps):
                completion_kwargs: dict[str, Any] = {
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                if use_tools:
                    completion_kwargs["tools"] = tools
                    completion_kwargs["tool_choice"] = "auto"

                response = litellm.completion(**completion_kwargs)

                model_name = response.model
                if response.usage:
                    input_tokens += response.usage.prompt_tokens
                    output_tokens += response.usage.completion_tokens

                msg = response.choices[0].message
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

            return AgentResponse(
                response=final_text,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model=model_name,
                error=None,
                tool_calls=tool_calls,
            )
        except Exception as e:
            return AgentResponse(
                response=None,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model=model,
                error=str(e),
                tool_calls=tool_calls,
            )

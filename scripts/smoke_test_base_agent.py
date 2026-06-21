#!/usr/bin/env python3
"""Quick smoke test for BaseAgent -> LiteLLM call path."""

from agents.base_agent import BaseAgent

# ---- Edit this config block for your smoke test ----
# Use gemini/... to avoid Vertex routing when testing with Gemini API key.
MODEL = "gemini/gemini-2.5-flash"
SYSTEM_PROMPT = "You are a concise assistant."
USER_MESSAGE = "Reply with exactly: pong"
TEMPERATURE = 0.0
MAX_TOKENS = 32
CONVERSATION_HISTORY = None


def main() -> int:
    agent = BaseAgent()
    result = agent.generate(
        system_prompt=SYSTEM_PROMPT,
        user_message=USER_MESSAGE,
        model=MODEL,
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        conversation_history=CONVERSATION_HISTORY,
    )

    print("=== BaseAgent Smoke Test ===")
    print(f"error: {result.error}")
    print(f"model: {result.model}")
    print(f"input_tokens: {result.input_tokens}")
    print(f"output_tokens: {result.output_tokens}")
    print(f"response: {result.response}")

    return 0 if result.error is None else 1


if __name__ == "__main__":
    raise SystemExit(main())

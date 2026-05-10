from openai import OpenAI
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

client = OpenAI()

class BaseAgent:
    """
    Minimal agent wrapper around the OpenAI SDK
    All experimental variables (model, prompt, temperature) are explicit parameters
    """
    # TODO: drop open ai direct calls and call litellm instead (easier to swap out models)
    # TODO: add support for tool calls

    def generate(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        conversation_history: Optional[list] = None,
    ) -> dict:
        """
        Call the LLM and return a structured result dict.

        Returns:
            {
                "response": str,
                "input_tokens": int,
                "output_tokens": int,
                "model": str,
                "error": str | None
            }
        """
        messages = [{"role": "system", "content": system_prompt}]

        if conversation_history:
            messages.extend(conversation_history)

        messages.append({"role": "user", "content": user_message})

        try:
            completion = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return {
                "response": completion.choices[0].message.content,
                "input_tokens": completion.usage.prompt_tokens,
                "output_tokens": completion.usage.completion_tokens,
                "model": completion.model,
                "error": None,
            }
        except Exception as e:
            return {
                "response": None,
                "input_tokens": 0,
                "output_tokens": 0,
                "model": model,
                "error": str(e),
            }

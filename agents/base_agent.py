import litellm

from typing import Optional
from dotenv import load_dotenv

from models.agent_response import (
    AgentResponse,
)

load_dotenv()

class BaseAgent:
    """
    Minimal agent wrapper around litellm
    All experimental variables (model, prompt, temperature) are explicit parameters
    """
    # TODO: add support for tool calls

    def generate(
        self,
        system_prompt: str,
        user_message: str,
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
        conversation_history: Optional[list] = None,
    ) -> AgentResponse:
        """
        Call the LLM and return a structured response model.
        """
        messages = [{"role": "system", "content": system_prompt}]

        if conversation_history:
            messages.extend(conversation_history)

        messages.append({"role": "user", "content": user_message})

        try:
            response = litellm.completion(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return AgentResponse(
                response=response.choices[0].message.content,
                input_tokens=response.usage.prompt_tokens,
                output_tokens=response.usage.completion_tokens,
                model=response.model,
                error=None,
            )
        except Exception as e:
            return AgentResponse(
                response=None,
                input_tokens=0,
                output_tokens=0,
                model=model,
                error=str(e),
            )

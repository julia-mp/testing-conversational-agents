"""Smoke test for the Incident Investigator (Nimbus) agent.

Runs ONE case end-to-end with a real tool-calling loop and prints what the agent
did: every tool call it made, in order, and the final report. No evaluators, no
case YAML, no persistence - this is just to *watch the agent behave* and gauge
whether the design is too complex.

The framework's BaseAgent is single-shot (no tools yet), so this script carries
its own minimal tool-calling loop. If something here proves worth keeping, it can
later be promoted into the framework.

Usage:
    uv run python scripts/cases/smoke_incident.py
    uv run python scripts/cases/smoke_incident.py --fixture red_herring.yaml
    uv run python scripts/cases/smoke_incident.py --model GPT54 --max-steps 10

Requires an API key for the chosen model in your .env (GPT-5.4 by default).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import litellm
import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.incident_investigator.tools import (  # noqa: E402
    IncidentInvestigatorToolset,
    TOOL_SCHEMAS,
)
from core.loaders import load_prompt  # noqa: E402

load_dotenv()

FIXTURES_DIR = ROOT / "agents" / "incident_investigator" / "cases" / "fixtures"
MODELS_PATH = ROOT / "experiments" / "models.yaml"

DEFAULT_INPUT = (
    "We're seeing elevated 5xx on checkout since around 2pm. "
    "Can you investigate and tell me the most likely root cause?"
)


def resolve_model(tag_or_name: str) -> str:
    """Map a models.yaml tag (e.g. SONNET46) to a litellm model string; pass through otherwise."""
    registry = yaml.safe_load(MODELS_PATH.read_text(encoding="utf-8"))["models"]
    if tag_or_name in registry:
        return registry[tag_or_name]["model"]
    return tag_or_name


def _short(value, limit: int = 240) -> str:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text if len(text) <= limit else text[:limit] + " …"


def run(model: str, fixture: str, user_input: str, max_steps: int, temperature: float) -> None:
    system_prompt = load_prompt("incident_investigator", "baseline")
    toolset = IncidentInvestigatorToolset.from_fixture(FIXTURES_DIR / fixture)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_input},
    ]

    print(f"\n=== smoke: incident_investigator ===")
    print(f"model={model}  fixture={fixture}  max_steps={max_steps}")
    print(f"user: {user_input}\n")

    final_text = None
    for step in range(1, max_steps + 1):
        response = litellm.completion(
            model=model,
            messages=messages,
            tools=TOOL_SCHEMAS,
            tool_choice="auto",
            temperature=temperature,
        )
        msg = response.choices[0].message

        # Re-append the assistant turn in a provider-agnostic shape.
        assistant_msg: dict = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            assistant_msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in msg.tool_calls
            ]
        messages.append(assistant_msg)

        if not msg.tool_calls:
            final_text = msg.content
            break

        for tc in msg.tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = toolset.dispatch(name, args)
            print(f"[step {step}] -> {name}({_short(args, 120)})")
            print(f"           = {_short(result)}")
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
    else:
        print(f"\n[!] reached max_steps={max_steps} without a final answer.")

    print("\n=== final report ===")
    print(final_text or "(no final text produced)")

    print(f"\n=== trace ({len(toolset.trace)} tool call(s)) ===")
    for entry in toolset.trace:
        print(f"  {entry['step']:>2}. {entry['name']}({_short(entry['arguments'], 100)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="GPT54", help="models.yaml tag or raw litellm model string")
    parser.add_argument("--fixture", default="single_cause.yaml", help="fixture file under cases/fixtures/")
    parser.add_argument("--input", default=DEFAULT_INPUT, help="the user's question to the agent")
    parser.add_argument("--max-steps", type=int, default=8, help="max tool-calling rounds before giving up")
    parser.add_argument("--temperature", type=float, default=0.3)
    args = parser.parse_args()

    run(
        model=resolve_model(args.model),
        fixture=args.fixture,
        user_input=args.input,
        max_steps=args.max_steps,
        temperature=args.temperature,
    )


if __name__ == "__main__":
    main()

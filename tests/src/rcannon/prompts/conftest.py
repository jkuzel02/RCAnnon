from collections.abc import Iterator
import json
import os
from pathlib import Path

from openai import OpenAI
import pytest


REPO = Path(__file__).resolve().parents[4]
PROMPTS_DIR = REPO / "src/rcannon/prompts"


@pytest.fixture(scope="session")
def complete_prompt() -> Iterator:
    """Fixture for LLM prompt completion (LLM inference)"""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        pytest.skip("Set OPENAI_API_KEY to run the prompt tests.")

    base_url = (
        os.getenv("OPENAI_BASE_URL", "").strip()
        or "https://api.openai.com/v1"
    )
    model = os.getenv("OPENAI_MODEL", "").strip() or "gpt-4o-mini"

    print("=== Inference Settings ===")
    print("Inference base URL:", base_url)
    print("Inference model:", model)

    with OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=90.0,
        max_retries=0,
    ) as client:
        def complete(
            prompt_file: str,
            context_payload: dict,
            temperature: float | None = None
        ) -> str:
            system_message = (
                PROMPTS_DIR / prompt_file
            ).read_text(encoding="utf-8")

            user_message = json.dumps(context_payload, indent=2)

            print()
            print("=== Prompt ===")
            print()
            print(system_message.rstrip())
            print()
            print(user_message)

            options = (
                {} if temperature is None
                else {"temperature": temperature}
            )

            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": user_message},
                ],
                **options,
            )

            assert response.choices, "The API returned no completion choices."
            choice = response.choices[0]

            assert choice.finish_reason == "stop", choice.finish_reason
            content = choice.message.content

            assert content and content.strip(), "The model returned no text."

            print()
            print("=== Content of LLM Response ===")
            print()
            print(content)

            return content

        yield complete


@pytest.fixture
def incident_context() -> dict:
    """Load the synthetic incident context for the prompt tests."""
    path = Path(__file__).with_name("fixtures") / "fake_incident.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def mas_context() -> dict:
    """
    Load the synthetic configuration context for the MAS prompt tests.
    """
    path = Path(__file__).with_name("fixtures") / "mas" / "fake_incident.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def mas_agent_reports() -> list[dict[str, object]]:
    """Load hand-written specialist reports for the synthesizer test."""
    directory = Path(__file__).with_name("fixtures") / "mas"
    path = directory / "fake_agent_reports.json"
    return json.loads(path.read_text(encoding="utf-8"))

from collections.abc import Iterator
import json
import os
from pathlib import Path

from openai import OpenAI
import pytest


REPO = Path(__file__).resolve().parents[4]
PROMPTS_DIR = REPO / "src/rcannon/prompts"
FIXTURES_DIR = REPO / "tests/src/rcannon/prompts/fixtures"
# Normalize Unicode hyphens/dashes (e.g. U+2011 non-breaking hyphen)
# to ASCII '-' so substring checks match Kubernetes resource names.
_UNICODE_HYPHENS = str.maketrans({
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
})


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

    print(f"""
===============================================================================

===== LLM Inference Settings =====

OpenAI API base URL: {base_url}
OpenAI API model: {model}
""")

    with OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=90.0,
        max_retries=0,
    ) as openai_api_client:
        def complete(
            prompt_file: str,
            incident_snapshot: dict,
            temperature: float | None = None
        ) -> str:
            system_message = (
                PROMPTS_DIR / prompt_file
            ).read_text(encoding="utf-8")

            # Keep each prompt's expected JSON structure.
            user_message = json.dumps(incident_snapshot, indent=2)

            print(f"""
===== Prompt (Passed in System Message) =====

{system_message.rstrip()}


===== Prompt Context (Passed in User Message) =====

{user_message}
""")

            options = (
                {} if temperature is None
                else {"temperature": temperature}
            )

            response = openai_api_client.chat.completions.create(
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

            print(f"""
===== Content of LLM Response =====

{content}
""")

            return content.translate(_UNICODE_HYPHENS)

        yield complete


@pytest.fixture
def incident_context() -> dict:
    """
    Load the shared synthetic incident
    for all prompt tests.
    """
    path = FIXTURES_DIR / "fake_incident.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def mas_agent_reports() -> list[dict[str, object]]:
    """
    Load synthetic specialist reports
    for the synthesizer test.
    """
    path = FIXTURES_DIR / "fake_agent_reports.json"
    return json.loads(path.read_text(encoding="utf-8"))

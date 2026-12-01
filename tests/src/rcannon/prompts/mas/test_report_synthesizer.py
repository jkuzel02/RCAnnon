from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import RCA_SCHEMA


def test_report_synthesizer_analyzes_reported_incident(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
    mas_agent_reports: list[dict[str, object]],
) -> None:
    """Check the Synthesizer schema and supporting evidence terms."""
    response = complete_prompt(
        prompt_file="mas/report-synthesizer.md",
        incident_snapshot={
            "context": incident_context,
            "agent_reports": mas_agent_reports,
        },
        temperature=0.0,
    )
    report = json.loads(response)

    print("\n===== Report Synthesizer Agent Prompt Test Results =====\n")

    validate(report, RCA_SCHEMA)

    print("✅ The response is a single valid JSON object.")

    # Search all evidence entries together. Accept "Config Map" and
    # typographic hyphens in resource and key names.
    supporting_evidence_text = (
        "\n".join(report['supporting_evidence']).casefold()
        .replace("config map", "configmap")
        .replace("\u2010", "-")
        .replace("\u2011", "-")
    )

    expected_terms = (
        "configmap",
        "invoice-settings",
        "invoice-worker",
        "invoice-layout",
        "output_format",
    )

    for term in expected_terms:
        assert term in supporting_evidence_text, (
            f"Missing expected term in supporting_evidence section: {term}"
        )

    print(f"""✅ Found all expected terms in supporting_evidence
   section of the JSON object:
     - {"\n     - ".join(expected_terms)}""")

    print("""

===============================================================================
""")

from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import RCA_SCHEMA


def test_report_synthesizer_analyzes_reported_incident(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
    mas_agent_reports: list[dict[str, object]],
) -> None:
    """Check the RCA for the reported worker startup failure."""
    response = complete_prompt(
        prompt_file="mas/report-synthesizer.md",
        incident_snapshot={
            "context": incident_context,
            "agent_reports": mas_agent_reports,
        },
        temperature=0.0,
    )
    report = json.loads(response)

    print()
    print("=== Test Results ===")

    # Check the response format before reading the RCA fields.
    validate(report, RCA_SCHEMA)

    print()
    print("✅ JSON schema is valid.")

    # The worker's key reference and the ConfigMap data can be cited
    # in separate entries.
    evidence_text = (
        "\n".join(report["supporting_evidence"]).casefold()
        .replace("\u2010", "-")
        .replace("\u2011", "-")
    )
    expected_terms = ("invoice-worker", "invoice-settings", "invoice-layout")
    for expected_term in expected_terms:
        assert expected_term in evidence_text, f"Missing {expected_term}"

    print(f"✅ Found all expected evidence terms: {', '.join(expected_terms)}.")

from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import RCA_SCHEMA


def test_optimal_returns_expected_rca(
    complete_prompt: Callable[[str, dict[str, object]], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Optimal schema and supporting evidence terms."""
    response = complete_prompt(
        prompt_file="optimal.md",
        incident_snapshot={"context": incident_context},
        temperature=0.0,
    )
    report = json.loads(response)

    print("\n=== Optimal Prompt Test Results ===\n")

    # Validate the report before treating the evidence as a string list.
    validate(report, RCA_SCHEMA)
    print("✅ The response is a single valid JSON object.")

    # Search all evidence entries together. Accept "Config Map" and
    # typographic hyphens in resource and key names.
    supporting_evidence_text = (
        "\n".join(report["supporting_evidence"]).casefold()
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

    for expected_term in expected_terms:
        assert expected_term in supporting_evidence_text, (
            f"Missing expected term in supporting_evidence: {expected_term}"
        )

        expected_term = f"'{expected_term}'"

    print(f"""✅ Found all expected terms in 'supporting_evidence'
   section of the JSON object:
     - {"\n     - ".join(expected_terms)}""")

    print("""
=======================================================================""")

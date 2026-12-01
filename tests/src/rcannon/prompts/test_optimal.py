from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import RCA_SCHEMA


def test_optimal_returns_expected_rca(
    complete_prompt: Callable[[str, dict[str, object]], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Optimal prompt's RCA for the synthetic incident.

    Validate the response schema and check that the cause identifies
    the missing invoice-layout key in the invoice-settings ConfigMap.
    """
    # Send the same synthetic incident used by the Baseline test.
    response = complete_prompt(
        prompt_file="optimal.md",
        context_payload={"context": incident_context},
        temperature=0.0
    )
    report = json.loads(response)

    print()
    print("=== Test Results ===")

    # Check the response format before reading the cause.
    validate(report, RCA_SCHEMA)

    print()
    print("✅ JSON schema is valid.")

    # Check that the cause itself names the expected ConfigMap and key.
    diagnosis = report["cause"].casefold().replace("config map", "configmap")

    assert "configmap" in diagnosis
    assert "invoice-settings" in diagnosis
    assert "invoice-layout" in diagnosis

    # Match common ways to say the key is missing.
    missing_phrases = (
        "missing",
        "not found",
        "does not exist",
        "doesn't exist",
        "non-existent",
        "absent",
        "lacks",
        "does not contain",
        "does not define",
        "not present",
    )
    matches = [phrase for phrase in missing_phrases if phrase in diagnosis]
    assert matches, report["cause"]

    print()
    print("✅ Identified the missing invoice-layout key in invoice-settings.")
    print(f"   Cause: {report['cause']}")
    print("   Matched phrases:")
    for match in matches:
        print(f"   - {match}")

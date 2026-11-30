from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import RCA_SCHEMA


def test_optimal_returns_expected_rca(
    complete_prompt: Callable[[str, dict[str, object]], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Optimal prompt's RCA for the synthetic incident.

    Validate the response schema and check that the cause names the
    checkout-settings ConfigMap and says it is missing.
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

    # Check that the cause itself names the expected ConfigMap.
    diagnosis = report["cause"].casefold().replace("config map", "configmap")

    assert "configmap" in diagnosis
    assert "checkout-settings" in diagnosis

    # Match common ways to say the ConfigMap does not exist.
    missing_phrases = (
        "missing",
        "not found",
        "does not exist",
        "doesn't exist",
        "non-existent"
    )
    matches = [phrase for phrase in missing_phrases if phrase in diagnosis]
    assert matches, report["cause"]

    print()
    print("✅ Identified the missing checkout-settings ConfigMap.")
    print(f"   Cause: {report['cause']}")
    print("   Matched phrases:")
    for match in matches:
        print(f"   - {match}")

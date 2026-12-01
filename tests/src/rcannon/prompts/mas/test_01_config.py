from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import CONFIG_AGENT_RESPONSE_SCHEMA


def test_configuration_identifies_missing_volume_key(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Configuration schema, incident terms, and scope."""
    response = complete_prompt(
        prompt_file="mas/01-config.md",
        incident_snapshot=incident_context,
        temperature=0.0,
    )
    report = json.loads(response)

    print("\n===== Configuration Agent Prompt Test Results =====\n")

    validate(report, CONFIG_AGENT_RESPONSE_SCHEMA)

    print("✅ The response is a single valid JSON object.")

    # Check that the report identifies the Configuration agent.
    assert report['agent'] == "configuration", report['agent']

    print("✅ The agent field value is 'configuration'.")

    # Search all anomalies together. Accept "Config Map" and
    # typographic hyphens in resource and key names.
    anomalies_text = (
        json.dumps(
            report['anomalies'],
            ensure_ascii=False
        ).casefold().replace("config map", "configmap")
                    .replace("\u2010", "-")
                    .replace("\u2011", "-")
    )

    expected_terms = (
        "configmap",
        "invoice-settings",
        "invoice-worker",
        "invoice-layout",
    )

    for term in expected_terms:
        assert term in anomalies_text, (
            f"Missing expected term in anomalies section: {term}"
        )

    print(f"""✅ Found all expected terms in anomalies
   section of the JSON object:
     - {"\n     - ".join(expected_terms)}""")

    # Check the whole report for evidence from other specialists.
    # For telemetry, match the measured rate because an audit of
    # declared resource limits can mention throttling as a risk,
    # which is correctly identified as a misconfiguration.
    report_text = (
        json.dumps(report, ensure_ascii=False).casefold()
        .replace("\u2010", "-")
        .replace("\u2011", "-")
    )

    out_of_scope_terms = (
        "targetport",
        "target port",
        "9090",
        "legacy-export",
        "invoice-exporter",
        "35%", "35 %",
    )

    for detail in out_of_scope_terms:
        assert detail not in report_text, (
            f"Unexpected out-of-scope term in the response: {detail}"
        )

    print("✅ Configuration report stayed within its scope.")

    print("""

===============================================================================
""")

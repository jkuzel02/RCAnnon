from collections.abc import Callable
import json
import re

from jsonschema import validate

from response_json_schemas import TELEMETRY_AGENT_RESPONSE_SCHEMA


def test_telemetry_identifies_cpu_throttling(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Telemetry schema, findings, evidence, and scope."""
    response = complete_prompt(
        prompt_file="mas/04-telemetry.md",
        incident_snapshot=incident_context,
        temperature=0.0,
    )
    report = json.loads(response)

    print("\n===== Telemetry Agent Prompt Test Results =====\n")

    validate(report, TELEMETRY_AGENT_RESPONSE_SCHEMA)

    print("✅ The response is a single valid JSON object.")

    # Check that the report identifies the Telemetry agent.
    assert report['agent'] == "telemetry", report['agent']

    print("✅ The agent field value is 'telemetry'.")

    # Look for the api container and CPU throttling in the findings.
    findings_text = json.dumps(
        report['resource_findings'], ensure_ascii=False
    ).casefold()

    expected_terms = ("api", "cpu", "throttl")

    for term in expected_terms:
        assert term in findings_text, (
            f"Missing expected term in resource_findings section: {term}"
        )

    print(f"""✅ Found all expected terms in resource_findings
   section of the JSON object:
     - {"\n     - ".join(expected_terms)}""")

    # Check the throttling flag and the reported measurement.
    # Accept a decimal number or spacing followed by a percent sign.
    assert report['throttling_detected'] is True, (
        "Expected throttling_detected to be true."
    )

    report_text = (
        json.dumps(report, ensure_ascii=False).casefold()
        .replace("\u2010", "-")
        .replace("\u2011", "-")
    )

    assert re.search(r"(?<![\d.])35(?:\.0+)?\s*%", report_text), (
        "Missing evidence of 35% throttled periods."
    )

    print("✅ Detected throttling and cited the measured rate of 35%.")

    # Check the whole report for evidence from other specialists.
    out_of_scope_terms = (
        "invoice-layout",
        "invoice-settings",
        "targetport",
        "target port",
        "9090",
        "legacy-export",
        "invoice-exporter",
    )

    for detail in out_of_scope_terms:
        assert detail not in report_text, (
            f"Unexpected out-of-scope term in the response: {detail}"
        )

    print("✅ Telemetry report stayed within its scope.")

    print("""

===============================================================================
""")

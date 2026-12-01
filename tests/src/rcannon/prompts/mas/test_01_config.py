from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import CONFIG_AGENT_RESPONSE_SCHEMA


def test_configuration_identifies_missing_volume_key(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Configuration Specialist's report on the full incident.

    Validate the response schema and check that the report identifies
    the invoice-worker volume field that references the missing
    invoice-layout key in invoice-settings. Require high severity for
    that finding and check the full report for out-of-scope findings.
    """
    # Send the full incident, including evidence from other domains.
    response = complete_prompt(
        prompt_file="mas/01-config.md",
        incident_snapshot=incident_context,
        temperature=0.0
    )
    report = json.loads(response)

    print()
    print("=== Test Results ===")

    # Check the response format before reading individual findings.
    validate(report, CONFIG_AGENT_RESPONSE_SCHEMA)

    print()
    print("✅ JSON schema is valid.")

    # Match the invoice-worker volume field and the missing key it
    # references in the invoice-settings ConfigMap.
    matches = [
        finding
        for finding in report['anomalies']
        if "invoice-worker" in finding['resource']
        and all(
            part in finding['field'].casefold()
            for part in ("volumes", "configmap", "items", "key")
        )
        and "invoice-settings" in finding['issue']
        and "invoice-layout" in finding['issue']
    ]
    assert matches, report

    print()
    print("✅ Matched missing ConfigMap key; LLM response contents:")

    for finding in matches:
        print(f"   Resource: {finding['resource']}")
        print(f"   Field: {finding['field']})")
        print(f"   Issue: {finding['issue']}")

    # Check the whole report for out-of-scope evidence, including the
    # Service port mismatch, exporter error, and CPU throttling.
    report_text = json.dumps(report).casefold()
    for detail in ("targetport", "9090", "legacy-export", "throttl", "35%"):
        assert detail not in report_text, (
            f"Configuration report included an out-of-scope detail: "
            f"{detail!r}\n{report_text}"
        )

    print()
    print("✅ Configuration report stayed in scope.")

    # Check for high severity because the missing key prevents the
    # required volume from mounting and blocks Pod startup.
    severities = [finding['severity'] for finding in matches]
    assert all(severity == "high" for severity in severities), (
        f"Expected `high` severity for the missing ConfigMap key, "
        f"got {severities}"
    )

    print()
    print("✅ Missing ConfigMap key correctly reported as high severity.")

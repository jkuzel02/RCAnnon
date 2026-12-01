from collections.abc import Callable
import json
import re

from jsonschema import validate

from response_json_schemas import TELEMETRY_AGENT_RESPONSE_SCHEMA


def test_telemetry_identifies_cpu_throttling(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Telemetry Specialist's report on the full incident.

    Validate the response schema and check that the report identifies
    CPU throttling for invoice-api at its 300m limit. Require evidence
    of the measured 35% throttled periods and check the full report
    for out-of-scope findings.
    """
    # Send the full incident, including evidence from other domains.
    response = complete_prompt(
        prompt_file="mas/04-telemetry.md",
        incident_snapshot=incident_context,
        temperature=0.0
    )
    report = json.loads(response)

    print()
    print("=== Test Results ===")

    # Check the response format before reading individual findings.
    validate(report, TELEMETRY_AGENT_RESPONSE_SCHEMA)

    print()
    print("✅ JSON schema is valid.")

    # Match the api container's CPU finding against the measured usage
    # and declared limit. Accept equivalent spellings for 300m CPU.
    cpu_values = {"300m", "300mcpu", "300millicores", "0.3cpu", "0.3cores"}
    matches = [
        finding
        for finding in report['resource_findings']
        if finding['status'] == "throttled"
        and "cpu" in finding['metric_name'].casefold()
        and "api" in (
            f"{finding['metric_name']} {finding['analysis']}".casefold()
        )
        and finding['observed_value'].casefold().replace(" ", "") in cpu_values
        and finding['limit_value'] is not None
        and finding['limit_value'].casefold().replace(" ", "") in cpu_values
    ]
    assert matches, report

    # Check that the sampled throttling rate supports the diagnosis.
    assert report['throttling_detected'] is True, report
    report_text = json.dumps(report).casefold()
    assert re.search(r"(?<![\d.])35(?:\.0+)?\s*%", report_text), (
        f"Missing measured throttling rate: {report}"
    )

    print()
    print("✅ Matched CPU throttling; LLM response contents:")
    for finding in matches:
        print(f"   Metric: {finding['metric_name']}")
        print(f"   Usage: {finding['observed_value']}")
        print(f"   Limit: {finding['limit_value']}")
        print(f"   Analysis: {finding['analysis']}")
    print(f"   Assessment: {report['preliminary_assessment']}")

    # Check the whole report for the missing ConfigMap key, Service
    # port mismatch, and exporter startup error from other domains.
    for detail in (
        "invoice-layout", "invoice-settings",
        "targetport", "9090",
        "legacy-export", "invoice-exporter",
    ):
        assert detail not in report_text, (
            f"Telemetry report included an out-of-scope detail: "
            f"{detail!r}\n{report_text}"
        )

    print()
    print("✅ Telemetry report stayed in scope.")

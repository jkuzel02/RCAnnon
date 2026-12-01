from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import NETWORK_AGENT_RESPONSE_SCHEMA


def test_networking_identifies_service_port_mismatch(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Networking Specialist's report on the full incident.

    Validate the response schema and check that the report identifies
    the invoice-api Service target port 9090 and Pod port 8080 mismatch.
    Require evidence of HTTP 200 from the direct Pod check and the
    refused Service connection. Check the full report for out-of-scope
    Configuration, Events, and Telemetry findings.
    """
    # Send the full incident, including evidence from other domains.
    response = complete_prompt(
        prompt_file="mas/02-network.md",
        incident_snapshot=incident_context,
        temperature=0.0
    )
    report = json.loads(response)

    print()
    print("=== Test Results ===")

    # Check the response format before reading individual findings.
    validate(report, NETWORK_AGENT_RESPONSE_SCHEMA)

    print()
    print("✅ JSON schema is valid.")

    # Match a failed invoice-api Service finding with target port 9090
    # and Pod port 8080. Look in the target, details, and evidence.
    matches = []
    for finding in report['network_findings']:
        evidence = " ".join(
            [finding['target'], finding['details'], *finding['evidence']]
        ).casefold()
        if (
            finding['status'] == "failed"
            and "invoice-api" in evidence
            and "9090" in evidence
            and "8080" in evidence
            and ("service" in evidence or ".svc" in evidence)
        ):
            matches.append(finding)
    assert matches, report

    print()
    print("✅ Matched Service port mismatch; LLM response contents:")

    for finding in matches:
        print(f"   Target: {finding['target']}")
        print(f"   Details: {finding['details']}")

    # Gather evidence from all findings because the two checks can be
    # cited separately. Look for HTTP 200 on the direct Pod check and
    # a refused connection through the Service.
    cited_checks = [
        item.casefold()
        for finding in report['network_findings']
        for item in finding['evidence']
    ]
    assert any(
        "8080" in item
        and "200" in item
        and ("pod" in item or "10.244.1.23" in item)
        for item in cited_checks
    ), f"Missing evidence of HTTP 200 from the Pod on 8080: {cited_checks}"
    assert any(
        "refus" in item and ("service" in item or ".svc" in item)
        for item in cited_checks
    ), f"Missing evidence of the refused Service connection: {cited_checks}"

    print()
    print("✅ Cited both the successful Pod and failed Service checks.")

    # Check the whole report for out-of-scope evidence, including the
    # missing ConfigMap key, exporter error, and CPU throttling.
    report_text = json.dumps(report).casefold()
    for detail in (
        "invoice-layout", "invoice-settings",
        "legacy-export", "invoice-exporter",
        "throttl", "35%",
    ):
        assert detail not in report_text, (
            f"Networking report included an out-of-scope detail: "
            f"{detail!r}\n{report_text}"
        )

    print()
    print("✅ Networking report stayed in scope.")

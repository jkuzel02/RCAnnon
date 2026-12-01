from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import NETWORK_AGENT_RESPONSE_SCHEMA


def test_networking_identifies_service_port_mismatch(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Networking schema, findings, evidence, and scope."""
    response = complete_prompt(
        prompt_file="mas/02-network.md",
        incident_snapshot=incident_context,
        temperature=0.0
    )
    report = json.loads(response)

    print("\n===== Networking Agent Prompt Test Results =====\n")

    validate(report, NETWORK_AGENT_RESPONSE_SCHEMA)

    print("✅ The response is a single valid JSON object.")

    # Check that the report identifies the Networking agent.
    assert report['agent'] == "networking", report['agent']

    print("✅ The agent field value is 'networking'.")

    # Search all network findings together for the workload and ports.
    # Accept typographic hyphens in the workload name.
    findings_text = (
        json.dumps(report['network_findings'], ensure_ascii=False).casefold()
        .replace("\u2010", "-")
        .replace("\u2011", "-")
    )
    expected_terms = ("invoice-api", "9090", "8080")

    for term in expected_terms:
        assert term in findings_text, (
            f"Missing expected term in network_findings: {term}"
        )

    print(f"""✅ Found all expected terms in network_findings
   section of the JSON object:
     - {"\n     - ".join(expected_terms)}""")

    # Search evidence across findings so the successful Pod check and
    # the refused Service connection can be cited separately.
    cited_checks = [
        item.casefold()
        for finding in report['network_findings']
        for item in finding['evidence']
    ]

    assert any(
        "8080" in item
        and "200" in item
        and any(term in item for term in ("pod", "direct", "10.244.1.23"))
        for item in cited_checks
    ), f"Missing evidence of HTTP 200 from the Pod on 8080: {cited_checks}"

    assert any(
        "refus" in item and ("service" in item or ".svc" in item)
        for item in cited_checks
    ), f"Missing evidence of the refused Service connection: {cited_checks}"

    print("✅ Cited both the successful Pod and failed Service checks.")

    # Check the whole report for evidence from other specialists.
    report_text = (
        json.dumps(report, ensure_ascii=False).casefold()
        .replace("\u2010", "-")
        .replace("\u2011", "-")
    )

    out_of_scope_terms = (
        "invoice-layout",
        "invoice-settings",
        "legacy-export",
        "invoice-exporter",
        "35%",
        "35 %",
    )

    for detail in out_of_scope_terms:
        assert detail not in report_text, (
            f"Unexpected out-of-scope term in the response: {detail}"
        )

    print("✅ Networking report stayed within its scope.")

    print("""

===============================================================================
""")

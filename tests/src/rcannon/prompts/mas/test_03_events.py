from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import EVENTS_AGENT_RESPONSE_SCHEMA


def test_events_identifies_exporter_startup_failure(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Events schema, log and event terms, and scope."""
    response = complete_prompt(
        prompt_file="mas/03-events.md",
        incident_snapshot=incident_context,
        temperature=0.0,
    )
    report = json.loads(response)

    print("\n===== Events Agent Prompt Test Results =====\n")

    validate(report, EVENTS_AGENT_RESPONSE_SCHEMA)

    print("✅ The response is a single valid JSON object.")

    # Check that the report identifies the Events agent.
    assert report['agent'] == "events", report['agent']

    print("✅ The agent field value is 'events'.")

    # Look for the exporter flag in the logs and restart backoff in
    # the events. Accept typographic hyphens and spellings of BackOff.
    expected_terms_by_field = {
        "log_findings": ("invoice-exporter", "legacy-export"),
        "significant_events": ("invoice-exporter", "backoff", "restart"),
    }

    for field, expected_terms in expected_terms_by_field.items():
        field_text = (
            json.dumps(report[field], ensure_ascii=False).casefold()
            .replace("\u2010", "-")
            .replace("\u2011", "-")
            .replace("back-off", "backoff")
            .replace("back off", "backoff")
        )

        for term in expected_terms:
            assert term in field_text, (
                f"Missing expected term in {field} section: {term}"
            )

        print(f"""✅ Found all expected terms in {field}
   section of the JSON object:
     - {"\n     - ".join(expected_terms)}""")

    # Check the whole report for evidence from other specialists.
    report_text = (
        json.dumps(report, ensure_ascii=False).casefold()
        .replace("\u2010", "-")
        .replace("\u2011", "-")
    )

    out_of_scope_terms = (
        "invoice-layout",
        "invoice-settings",
        "targetport",
        "target port",
        "9090",
        "35%",
        "35 %",
    )

    for detail in out_of_scope_terms:
        assert detail not in report_text, (
            f"Unexpected out-of-scope term in the response: {detail}"
        )

    print("✅ Events report stayed within its scope.")

    print("""

===============================================================================
""")

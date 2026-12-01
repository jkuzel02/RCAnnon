from collections.abc import Callable
import json

from jsonschema import validate

from response_json_schemas import EVENTS_AGENT_RESPONSE_SCHEMA


def test_events_identifies_exporter_startup_failure(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    incident_context: dict[str, object],
) -> None:
    """Check the Events Specialist's report on the full incident.

    Validate the response schema and check for the invoice-exporter
    startup error naming --legacy-export and the same Pod's BackOff
    event with a message about restarting the container. Check that
    the summary describes the startup failure and restart backoff,
    and scan the report for out-of-scope findings.
    """
    # Send the full incident, including evidence from other domains.
    response = complete_prompt(
        prompt_file="mas/03-events.md",
        incident_snapshot=incident_context,
        temperature=0.0
    )
    report = json.loads(response)

    print()
    print("=== Test Results ===")
    # Check the response format before reading individual findings.
    validate(report, EVENTS_AGENT_RESPONSE_SCHEMA)
    print()
    print("✅ JSON schema is valid.")

    # Match an error-level log finding for the invoice-exporter Pod
    # that names the unrecognized --legacy-export flag.
    assert any(
        "invoice-exporter" in finding['source'].casefold()
        and finding['level'] == "error"
        and "legacy-export" in finding['summary'].casefold()
        for finding in report['log_findings']
    ), report

    # Match the BackOff event for the same Pod and check that its
    # message refers to container restarts.
    assert any(
        "invoice-exporter" in event['involved_object'].casefold()
        and event['reason'].casefold() == "backoff"
        and "restart" in event['message'].casefold()
        for event in report['significant_events']
    ), f"Missing restart backoff: {report['significant_events']}"

    # Check the failure mode and assessment together for both startup
    # failure and restart backoff. Either field can mention each point.
    assessment = report['preliminary_assessment']
    timeline = f"{report['runtime_failure_mode']} {assessment}".casefold()
    assert any(
        term in timeline for term in ("legacy-export", "startup", "start-up")
    ), timeline
    assert any(
        term in timeline for term in ("restart", "backoff", "back-off")
    ), timeline

    print()
    print("✅ Matched the exporter startup error and BackOff event.")
    print(f"   Failure mode: {report['runtime_failure_mode']}")
    print(f"   Assessment: {assessment}")

    # Check the whole report for out-of-scope evidence, including the
    # missing ConfigMap key, Service port mismatch, and CPU throttling.
    report_text = json.dumps(report).casefold()
    for detail in (
        "invoice-layout", "invoice-settings",
        "targetport", "9090",
        "throttl", "35%",
    ):
        assert detail not in report_text, (
            f"Events report included an out-of-scope detail: "
            f"{detail!r}\n{report_text}"
        )

    print()
    print("✅ Events report stayed in scope.")

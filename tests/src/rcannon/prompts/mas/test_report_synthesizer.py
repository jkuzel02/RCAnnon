from collections.abc import Callable
import json

from jsonschema import validate
import pytest

from response_json_schemas import RCA_SCHEMA


@pytest.mark.parametrize(
    ("question", "cause_terms", "chain_terms", "evidence_groups"),
    [
        pytest.param(
            "Why can't invoice-worker start?",
            ("invoice-settings", "invoice-layout"),
            ("mount", "start"),
            (
                ("invoice-worker", "invoice-layout"),
                ("invoice-settings", "output_format"),
            ),
            id="worker-startup",
        ),
        pytest.param(
            "Is the invoice-api application down, or is the failure in "
            "the Service path?",
            ("invoice-api", "port"),
            ("service", "port"),
            (
                ("8080", "200"),
                ("service", "refus"),
            ),
            id="service-path",
        ),
        pytest.param(
            "Did the observed CPU throttling cause invoice-exporter "
            "to restart?",
            ("invoice-exporter", "legacy-export"),
            ("restart",),
            (
                ("invoice-exporter", "legacy-export"),
                ("invoice-api", "throttl"),
            ),
            id="exporter-restart",
        ),
    ],
)
def test_report_synthesizer_answers_incident_question(
    complete_prompt: Callable[[str, dict[str, object], float], str],
    mas_context: dict[str, object],
    mas_agent_reports: list[dict[str, object]],
    question: str,
    cause_terms: tuple[str, ...],
    chain_terms: tuple[str, ...],
    evidence_groups: tuple[tuple[str, ...], ...],
) -> None:
    """Check that each question gets a valid, evidence-based RCA.

    Ask about worker startup, the Service path, or exporter restarts
    with the same incident and specialist reports. Validate each
    response and check that it explains the fault asked about.
    """
    # Keep the evidence fixed so only the question changes.
    response = complete_prompt(
        prompt_file="mas/report-synthesizer.md",
        context_payload={
            "question": question,
            "context": mas_context,
            "agent_reports": mas_agent_reports,
        },
        temperature=0.0
    )
    report = json.loads(response)

    print()
    print("=== Test Results ===")

    # Check the response format before reading the RCA fields.
    validate(report, RCA_SCHEMA)

    print()
    print("✅ JSON schema is valid.")

    # Check that the cause and chain answer this question.
    cause = report["cause"].casefold()
    chain = report["causal_chain"].casefold()
    assert all(term in cause for term in cause_terms), (
        f"Expected {cause_terms} in the cause: {report['cause']}"
    )
    assert all(term in chain for term in chain_terms), (
        f"Expected {chain_terms} in the causal chain: {report['causal_chain']}"
    )

    print()
    print("✅ Matched the cause and causal chain for the question.")
    print(f"   Question: {question}")
    print(f"   Cause: {report['cause']}")
    print(f"   Causal chain: {report['causal_chain']}")

    # Match each group in one citation so the observation is tied to
    # the correct workload or network path.
    evidence = [item.casefold() for item in report["supporting_evidence"]]
    for terms in evidence_groups:
        assert any(
            all(term in item for term in terms) for item in evidence
        ), f"Missing evidence for {terms}: {evidence}"

    print()
    print("✅ Cited the evidence needed to answer the question.")
    for item in report["supporting_evidence"]:
        print(f"   - {item}")

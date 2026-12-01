from collections.abc import Callable
import json

from jsonschema import validate
import pytest

from response_json_schemas import RCA_SCHEMA


@pytest.mark.parametrize(
    (
        "question",
        "cause_terms",
        "causal_chain_term_groups",
        "supporting_evidence_term_groups",
    ),
    [
        pytest.param(
            "Why can't invoice-worker start?",
            ("invoice-settings", "invoice-layout"),
            (
                ("volume mount", "volume setup", "mount the volume",
                 "mounting the volume", "prepare the volume", "mounted"),
                ("start", "initializ", "initialis", "launch"),
            ),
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
            (
                ("service", ".svc", "clusterip", "cluster ip"),
                ("port", "9090", "8080", "listener", "listening"),
            ),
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
            (
                ("restart", "backoff", "back-off", "back off",
                 "crashloop", "crash loop"),
            ),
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
    incident_context: dict[str, object],
    mas_agent_reports: list[dict[str, object]],
    question: str,
    cause_terms: tuple[str, ...],
    causal_chain_term_groups: tuple[tuple[str, ...], ...],
    supporting_evidence_term_groups: tuple[tuple[str, ...], ...],
) -> None:
    """Check that each question gets a valid, evidence-based RCA.

    Ask about worker startup, the Service path, or exporter restarts
    with the same incident and specialist reports. Validate each
    response and check that it explains the cause.
    """
    # Keep the evidence fixed so only the question changes.
    response = complete_prompt(
        prompt_file="mas/report-synthesizer.md",
        context_payload={
            "question": question,
            "context": incident_context,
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

    # Check the cause and causal chain for this question.
    cause = report["cause"].casefold()
    causal_chain = report["causal_chain"].casefold()
    assert all(term in cause for term in cause_terms), (
        f"Expected {cause_terms} in the cause: {report['cause']}"
    )
    # Each group represents one required idea in the causal chain.
    # At least one phrase from every group must appear in the response.
    assert all(
        any(term in causal_chain for term in group)
        for group in causal_chain_term_groups
    ), (
        f"Expected one term from each of {causal_chain_term_groups}: "
        f"{report['causal_chain']}"
    )

    print()
    print("✅ Matched the cause and causal chain.")
    print(f"   Question: {question}")
    print(f"   Cause: {report['cause']}")
    print(f"   Causal chain: {report['causal_chain']}")

    # Match each group in one citation so the observation is tied to
    # the correct workload or network path.
    # Treat a .svc DNS name as a reference to a Kubernetes Service.
    evidence = [
        item.casefold().replace(".svc", " service")
        for item in report["supporting_evidence"]
    ]
    for terms in supporting_evidence_term_groups:
        assert any(
            all(term in item for term in terms) for item in evidence
        ), f"Missing evidence for {terms}: {evidence}"

    print()
    print("✅ Cited the evidence needed to answer the question.")
    for item in report["supporting_evidence"]:
        print(f"   - {item}")

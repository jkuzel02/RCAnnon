import asyncio
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from openai import APITimeoutError

from rcannon.config import Settings
from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.workflows import (
    AnalysisService,
    WorkflowExecutionError,
)


FIXTURES_DIR = Path(__file__).resolve().parents[1] / "prompts" / "fixtures"


def _load_incident() -> IncidentContext:
    raw = json.loads(
        (FIXTURES_DIR / "fake_incident.json").read_text(encoding="utf-8")
    )
    return IncidentContext.model_validate(raw)


def _load_agent_reports() -> dict[str, dict[str, object]]:
    reports = json.loads(
        (FIXTURES_DIR / "fake_agent_reports.json").read_text(encoding="utf-8")
    )
    return {report["agent"]: report for report in reports}


def _valid_rca_payload(cause: str = "Missing ConfigMap key") -> str:
    return json.dumps(
        {
            "cause": cause,
            "causal_chain": "Pod mounts missing key -> crash",
            "supporting_evidence": ["ConfigMap invoice-settings missing key"],
            "remediation": "Add the missing key to invoice-settings",
            "recovery_check": "Verify pod invoice-worker is Ready",
        }
    )


def _settings(default_workflow: Workflow = Workflow.BALANCED) -> Settings:
    return Settings(
        openai_api_key="sk-test-secret",
        openai_base_url="https://example.invalid/v1",
        openai_model="test-model",
        default_workflow=default_workflow,
    )


class FakeChatCompletions:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: list[dict[str, object]] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        content, finish_reason = await self._handler(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason=finish_reason,
                    message=SimpleNamespace(content=content),
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
            ),
        )


class FakeOpenAIClient:
    def __init__(self, handler) -> None:
        self.chat = SimpleNamespace(completions=FakeChatCompletions(handler))
        self.closed = False

    async def close(self) -> None:
        self.closed = True


def test_invalid_workflow_rejected_before_sending() -> None:
    async def handler(kwargs):
        raise AssertionError("Provider should not be called for invalid mode")

    fake_client = FakeOpenAIClient(handler)
    service = AnalysisService(_settings(), client=fake_client)

    with pytest.raises(ValueError):
        asyncio.run(service.analyze(_load_incident(), workflow="invalid"))

    assert fake_client.chat.completions.calls == []


def test_baseline_default_mode_and_payload() -> None:
    async def handler(kwargs):
        return (
            "ConfigMap invoice-settings is missing key invoice-layout.",
            "stop",
        )

    fake_client = FakeOpenAIClient(handler)
    service = AnalysisService(
        _settings(default_workflow=Workflow.QUICK), client=fake_client
    )
    incident = _load_incident()

    result = asyncio.run(service.analyze(incident))

    assert isinstance(result, str)
    assert "invoice-settings" in result
    assert len(fake_client.chat.completions.calls) == 1
    messages = fake_client.chat.completions.calls[0]["messages"]
    payload = json.loads(messages[1]["content"])
    assert list(payload.keys()) == ["context"]
    assert payload["context"]["incident"] == incident.incident


def test_optimal_override_and_strict_report() -> None:
    async def handler(kwargs):
        return _valid_rca_payload(), "stop"

    fake_client = FakeOpenAIClient(handler)
    service = AnalysisService(
        _settings(default_workflow=Workflow.QUICK), client=fake_client
    )

    result = asyncio.run(
        service.analyze(_load_incident(), workflow=Workflow.BALANCED)
    )

    assert isinstance(result, RCAReport)
    assert result.cause == "Missing ConfigMap key"
    messages = fake_client.chat.completions.calls[0]["messages"]
    payload = json.loads(messages[1]["content"])
    assert list(payload.keys()) == ["context"]


def test_optimal_malformed_json_raises_execution_error() -> None:
    async def handler(kwargs):
        return "{not valid json", "stop"

    fake_client = FakeOpenAIClient(handler)
    service = AnalysisService(_settings(), client=fake_client)

    with pytest.raises(WorkflowExecutionError):
        asyncio.run(
            service.analyze(_load_incident(), workflow=Workflow.BALANCED)
        )


def test_mas_parallel_specialists_slices_and_single_synthesizer() -> None:
    reports = _load_agent_reports()
    specialist_barrier = asyncio.Barrier(4)
    seen_specialist_keys: dict[str, set[str]] = {}
    synthesizer_calls: list[dict[str, object]] = []

    async def handler(kwargs):
        system_prompt = kwargs["messages"][0]["content"]
        user_payload = json.loads(kwargs["messages"][1]["content"])

        if "You are the Kubernetes Configuration Specialist" in system_prompt:
            seen_specialist_keys["configuration"] = set(user_payload.keys())
            await asyncio.wait_for(specialist_barrier.wait(), timeout=2.0)
            return json.dumps(reports["configuration"]), "stop"
        if "You are the Kubernetes Networking Specialist" in system_prompt:
            seen_specialist_keys["networking"] = set(user_payload.keys())
            await asyncio.wait_for(specialist_barrier.wait(), timeout=2.0)
            return json.dumps(reports["networking"]), "stop"
        if "You are the Kubernetes Events Specialist" in system_prompt:
            seen_specialist_keys["events"] = set(user_payload.keys())
            await asyncio.wait_for(specialist_barrier.wait(), timeout=2.0)
            return json.dumps(reports["events"]), "stop"
        if "You are the Kubernetes Telemetry Specialist" in system_prompt:
            seen_specialist_keys["telemetry"] = set(user_payload.keys())
            await asyncio.wait_for(specialist_barrier.wait(), timeout=2.0)
            return json.dumps(reports["telemetry"]), "stop"

        synthesizer_calls.append(user_payload)
        return _valid_rca_payload("MAS synthesized cause"), "stop"

    fake_client = FakeOpenAIClient(handler)
    service = AnalysisService(_settings(), client=fake_client)

    result = asyncio.run(
        service.analyze(_load_incident(), workflow=Workflow.DEEP)
    )

    assert isinstance(result, RCAReport)
    assert result.cause == "MAS synthesized cause"
    assert seen_specialist_keys == {
        "configuration": {"resources"},
        "networking": {"resources", "checks", "flow_logs"},
        "events": {"logs", "events"},
        "telemetry": {"metrics", "time_window", "resource_limits"},
    }
    assert len(synthesizer_calls) == 1
    synth_payload = synthesizer_calls[0]
    assert set(synth_payload.keys()) == {"context", "agent_reports"}
    assert [r["agent"] for r in synth_payload["agent_reports"]] == [
        "configuration",
        "networking",
        "events",
        "telemetry",
    ]


def test_mas_omits_malformed_or_unavailable_specialists() -> None:
    reports = _load_agent_reports()
    synthesizer_calls: list[dict[str, object]] = []

    async def handler(kwargs):
        system_prompt = kwargs["messages"][0]["content"]
        user_payload = json.loads(kwargs["messages"][1]["content"])

        if "You are the Kubernetes Configuration Specialist" in system_prompt:
            return "{malformed", "stop"
        if "You are the Kubernetes Networking Specialist" in system_prompt:
            wrong_agent = dict(reports["networking"])
            wrong_agent["agent"] = "events"
            return json.dumps(wrong_agent), "stop"
        if "You are the Kubernetes Events Specialist" in system_prompt:
            raise APITimeoutError(
                request=httpx.Request(
                    "POST", "https://example.invalid/v1/chat/completions"
                )
            )
        if "You are the Kubernetes Telemetry Specialist" in system_prompt:
            return json.dumps(reports["telemetry"]), "stop"

        synthesizer_calls.append(user_payload)
        return _valid_rca_payload("Partial MAS cause"), "stop"

    fake_client = FakeOpenAIClient(handler)
    service = AnalysisService(_settings(), client=fake_client)

    result = asyncio.run(
        service.analyze(_load_incident(), workflow=Workflow.DEEP)
    )

    assert isinstance(result, RCAReport)
    assert result.cause == "Partial MAS cause"
    assert len(synthesizer_calls) == 1
    assert [
        r["agent"] for r in synthesizer_calls[0]["agent_reports"]
    ] == ["telemetry"]


def test_concurrent_calls_have_no_cross_request_state() -> None:
    async def handler(kwargs):
        user_payload = json.loads(kwargs["messages"][1]["content"])
        incident_text = user_payload["context"]["incident"]
        await asyncio.sleep(0.01)
        return _valid_rca_payload(cause=f"Cause for {incident_text}"), "stop"

    fake_client = FakeOpenAIClient(handler)
    service = AnalysisService(_settings(), client=fake_client)
    base_incident = _load_incident()
    inc1 = base_incident.model_copy(update={"incident": "incident-one"})
    inc2 = base_incident.model_copy(update={"incident": "incident-two"})

    async def run() -> tuple[RCAReport, RCAReport]:
        r1, r2 = await asyncio.gather(
            service.analyze(inc1, workflow=Workflow.BALANCED),
            service.analyze(inc2, workflow=Workflow.BALANCED),
        )
        assert isinstance(r1, RCAReport)
        assert isinstance(r2, RCAReport)
        return r1, r2

    r1, r2 = asyncio.run(run())
    assert r1.cause == "Cause for incident-one"
    assert r2.cause == "Cause for incident-two"


def test_workflow_logging_execution_specialist_omission_and_redaction(
    caplog: pytest.LogCaptureFixture,
) -> None:
    reports = _load_agent_reports()
    incident_canary = "workflow-incident-canary"
    output_canary = "workflow-output-canary"
    bad_workflow_canary = "bad-workflow-secret-canary"

    async def handler(kwargs):
        system_prompt = kwargs["messages"][0]["content"]
        if "You are the Kubernetes Configuration Specialist" in system_prompt:
            return "{malformed", "stop"
        if "You are the Kubernetes Networking Specialist" in system_prompt:
            return json.dumps(reports["networking"]), "stop"
        if "You are the Kubernetes Events Specialist" in system_prompt:
            return json.dumps(reports["events"]), "stop"
        if "You are the Kubernetes Telemetry Specialist" in system_prompt:
            return json.dumps(reports["telemetry"]), "stop"
        if "Report Synthesizer" in system_prompt:
            return _valid_rca_payload(output_canary), "stop"
        return "{not-json", "stop"

    service = AnalysisService(_settings(), client=FakeOpenAIClient(handler))
    incident = _load_incident().model_copy(
        update={"incident": incident_canary}
    )

    with caplog.at_level(logging.INFO, logger="rcannon"):
        result = asyncio.run(service.analyze(incident, workflow=Workflow.DEEP))
        assert isinstance(result, RCAReport)

        with pytest.raises(ValueError):
            asyncio.run(
                service.analyze(incident, workflow=bad_workflow_canary)
            )

        with pytest.raises(WorkflowExecutionError):
            asyncio.run(service.analyze(incident, workflow=Workflow.BALANCED))

    rcannon_records = [
        r for r in caplog.records if r.name.startswith("rcannon")
    ]
    for record in rcannon_records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in rcannon_records)

    assert "RCA workflow started workflow=deep" in joined
    assert "MAS specialist omitted specialist=configuration" in joined
    assert "RCA workflow completed workflow=deep" in joined
    assert "duration_ms=" in joined
    assert "RCA workflow rejected reason=invalid_workflow" in joined
    assert "RCA workflow failed workflow=balanced" in joined

    for forbidden in (
        "sk-test-secret",
        incident_canary,
        output_canary,
        bad_workflow_canary,
        "{malformed",
        "{not-json",
        "Traceback",
    ):
        assert forbidden not in joined


def test_workflow_logging_partial_mas_and_report_parse_failures(
    caplog: pytest.LogCaptureFixture,
) -> None:
    reports = _load_agent_reports()
    malformed_canary = "malformed-model-canary-321"

    async def handler(kwargs):
        system_prompt = kwargs["messages"][0]["content"]
        if "You are the Kubernetes Configuration Specialist" in system_prompt:
            return "{malformed", "stop"
        if "You are the Kubernetes Networking Specialist" in system_prompt:
            return json.dumps(reports["networking"]), "stop"
        if "You are the Kubernetes Events Specialist" in system_prompt:
            return json.dumps(reports["events"]), "stop"
        if "You are the Kubernetes Telemetry Specialist" in system_prompt:
            return json.dumps(reports["telemetry"]), "stop"
        if "Report Synthesizer" in system_prompt:
            return _valid_rca_payload("Partial MAS result"), "stop"
        return json.dumps({"cause": malformed_canary}), "stop"

    service = AnalysisService(_settings(), client=FakeOpenAIClient(handler))
    incident = _load_incident()

    with caplog.at_level(logging.INFO, logger="rcannon"):
        result = asyncio.run(service.analyze(incident, workflow=Workflow.DEEP))
        assert isinstance(result, RCAReport)

        with pytest.raises(WorkflowExecutionError):
            asyncio.run(service.analyze(incident, workflow=Workflow.BALANCED))

    async def bad_json_handler(kwargs):
        return f"not-json-{malformed_canary}", "stop"

    bad_json_service = AnalysisService(
        _settings(), client=FakeOpenAIClient(bad_json_handler)
    )
    with caplog.at_level(logging.INFO, logger="rcannon"):
        with pytest.raises(WorkflowExecutionError):
            asyncio.run(
                bad_json_service.analyze(incident, workflow=Workflow.BALANCED)
            )

    records = [r for r in caplog.records if r.name.startswith("rcannon")]
    for record in records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in records)

    assert (
        "MAS synthesizer running with partial specialists included=3 total=4"
    ) in joined
    assert (
        "RCA report validation failed stage=optimal error_count="
    ) in joined
    assert "RCA report parse failed stage=optimal reason=invalid_json" in (
        joined
    )
    assert malformed_canary not in joined


def test_mas_fails_fast_on_model_selection_error_without_synthesizer(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from rcannon.workflows import WorkflowModelSelectionError

    secret = "sk-mas-model-secret-canary"
    raw_canary = "raw-mas-model-error-canary"
    seen_prompts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_prompts.append(body["messages"][0]["content"])
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": (
                        "Invalid model name passed in model=oss-gpt-120b. "
                        f"{secret} {raw_canary}"
                    ),
                    "type": "None",
                    "param": "None",
                    "code": "400",
                }
            },
        )

    async def run() -> None:
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        settings = Settings(
            openai_api_key=secret,
            openai_base_url="https://example.invalid/v1",
            openai_model="oss-gpt-120b",
        )
        async with AnalysisService(
            settings, http_client=http_client
        ) as service:
            with pytest.raises(WorkflowModelSelectionError) as exc_info:
                await service.analyze(_load_incident(), workflow=Workflow.DEEP)
            assert secret not in str(exc_info.value)
            assert raw_canary not in str(exc_info.value)
        await http_client.aclose()

    with caplog.at_level(logging.INFO, logger="rcannon"):
        asyncio.run(run())

    assert all("Report Synthesizer" not in p for p in seen_prompts)
    records = [r for r in caplog.records if r.name.startswith("rcannon")]
    joined = "\n".join(r.getMessage() for r in records)
    assert "RCA workflow failed workflow=deep reason=invalid_model" in joined
    for forbidden in (secret, raw_canary, "oss-gpt-120b", "Traceback"):
        assert forbidden not in joined

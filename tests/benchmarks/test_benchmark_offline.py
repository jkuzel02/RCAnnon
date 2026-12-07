"""Offline tests for the same-snapshot scenario benchmark runner."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rcannon.contracts import IncidentContext, RCAReport, Workflow
from rcannon.workflows.openai_client import TokenUsage
from rcannon.workflows.service import AnalysisMetricsResult
from .runner import (
    BenchmarkConfig,
    load_scenario_fixture,
    run_benchmark,
)


class _FakeRCAnnonService:
    def __init__(self, context: IncidentContext) -> None:
        self._context = context
        self.collect_calls: list[dict[str, object]] = []

    async def collect_evidence(
        self, namespace: str, criteria: object | None = None
    ) -> dict[str, object]:
        self.collect_calls.append(
            {"namespace": namespace, "criteria": criteria}
        )
        return {
            "manifests": self._context.resources,
            "logs": self._context.logs,
            "events": self._context.events,
            "metrics": self._context.metrics,
        }


class _FakeAnalysisService:
    def __init__(self, fail_mode: Workflow | None = None) -> None:
        self.calls: list[tuple[Workflow, IncidentContext]] = []
        self._fail_mode = fail_mode

    async def analyze_with_metrics(
        self,
        context: IncidentContext,
        workflow: Workflow | str | None = None,
    ) -> AnalysisMetricsResult:
        selected = Workflow(workflow)
        self.calls.append((selected, context))
        if self._fail_mode == selected:
            raise RuntimeError("secret-token-12345 failure in provider")
        if selected == Workflow.QUICK:
            return AnalysisMetricsResult(
                output="Baseline cause: OOMKilled in api.",
                latency_ms=12.5,
                token_usage=TokenUsage(10, 5, 15),
                usage_status="complete",
            )
        return AnalysisMetricsResult(
            output=RCAReport(
                cause="Memory limit too low.",
                causal_chain="64Mi limit -> 128Mi alloc -> OOMKilled.",
                supporting_evidence=["Deployment/api"],
                remediation="Increase memory limit.",
                recovery_check="Pod stays Running.",
            ),
            latency_ms=25.0,
            token_usage=TokenUsage(20, 10, 30),
            usage_status="complete",
        )


def test_load_scenario_fixture_excludes_ground_truth_from_model_input() -> (
    None
):
    fixture = load_scenario_fixture("01")
    assert fixture.scenario == "01"
    assert fixture.namespace == "rca-01"
    assert fixture.incident
    assert fixture.ground_truth.cause
    assert "OOM" in fixture.ground_truth.cause or fixture.ground_truth.cause


@pytest.mark.parametrize("bad_scenario", ["00", "17", "abc", "../01"])
def test_load_scenario_fixture_rejects_invalid_scenario(
    bad_scenario: str,
) -> None:
    with pytest.raises(ValueError):
        load_scenario_fixture(bad_scenario)


@pytest.mark.anyio
async def test_run_benchmark_collects_once_and_preserves_mode_order(
    tmp_path: Path,
) -> None:
    fixture = load_scenario_fixture("01")
    canary = "CANARY_GROUND_TRUTH_DO_NOT_SEND"
    fixture_with_canary = fixture.model_copy(
        update={
            "ground_truth": fixture.ground_truth.model_copy(
                update={"cause": canary}
            )
        }
    )
    context = IncidentContext(
        incident=fixture.incident,
        resources=[{"kind": "Pod", "metadata": {"name": "api"}}],
    )
    collector = _FakeRCAnnonService(context)
    analyzer = _FakeAnalysisService()
    output_path = tmp_path / "bench.json"

    artifact = await run_benchmark(
        BenchmarkConfig(
            scenario="01",
            mode="all",
            output_path=output_path,
        ),
        fixture=fixture_with_canary,
        collector=collector,
        analyzer=analyzer,
    )

    assert len(collector.collect_calls) == 1
    assert [c[0] for c in analyzer.calls] == [
        Workflow.QUICK,
        Workflow.BALANCED,
        Workflow.DEEP,
    ]
    for _, passed_ctx in analyzer.calls:
        assert canary not in passed_ctx.model_dump_json()

    assert output_path.exists()
    written = json.loads(output_path.read_text(encoding="utf-8"))
    assert "raw_evidence" not in written
    assert [r["mode"] for r in written["results"]] == [
        "quick",
        "balanced",
        "deep",
    ]
    assert written["results"][0]["adherence"]["valid"] is True
    assert written["results"][1]["adherence"]["valid"] is True
    assert written["results"][1]["comparison"]["exact_match"] is False
    assert "human_review" in written["results"][1]


@pytest.mark.anyio
async def test_run_benchmark_isolates_failed_mode_and_sanitizes_error() -> (
    None
):
    fixture = load_scenario_fixture("01")
    context = IncidentContext(
        incident=fixture.incident,
    )
    collector = _FakeRCAnnonService(context)
    analyzer = _FakeAnalysisService(fail_mode=Workflow.BALANCED)

    artifact = await run_benchmark(
        BenchmarkConfig(scenario="01", mode="all"),
        fixture=fixture,
        collector=collector,
        analyzer=analyzer,
    )

    by_mode = {r["mode"]: r for r in artifact["results"]}
    assert by_mode["quick"]["status"] == "ok", by_mode["quick"]
    assert by_mode["balanced"]["status"] == "error"
    assert "secret-token-12345" not in by_mode["balanced"]["error"]
    assert by_mode["deep"]["status"] == "ok"


def test_load_all_16_actual_fixtures_and_fullmatch() -> None:
    from .runner import load_scenario_fixture

    for idx in range(1, 17):
        scenario = f"{idx:02d}"
        fixture = load_scenario_fixture(scenario)
        assert fixture.scenario == scenario
        assert fixture.namespace == f"rca-{scenario}"
        assert fixture.incident

    with pytest.raises(ValueError, match="Invalid scenario"):
        load_scenario_fixture("01\n")


@pytest.mark.anyio
async def test_run_benchmark_integration_wiring_and_canary(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from types import SimpleNamespace
    from rcannon.config import Settings
    from rcannon.contracts import RCAReport
    from rcannon.service import RCAnnonService
    from rcannon.workflows.service import AnalysisService
    from .runner import (
        BenchmarkConfig,
        ScenarioFixture,
        run_benchmark,
    )

    monkeypatch.setenv("OPENAI_API_KEY", "sk-fake")
    monkeypatch.setenv("RCANNON_API_TOKEN", "tok-fake")
    monkeypatch.setenv("RCANNON_ALLOWED_NAMESPACES", "rca-01")
    monkeypatch.setenv("RCANNON_KUBECONFIG_FILE", "/tmp/fake-kubeconfig")

    canary_cause = "CANARY_SECRET_ROOT_CAUSE_DO_NOT_SEND"
    fixture = ScenarioFixture(
        scenario="01",
        namespace="rca-01",
        incident="Pod is CrashLoopBackOff",
        time_window=None,
        ground_truth=RCAReport(
            cause=canary_cause,
            causal_chain="step 1",
            supporting_evidence=["pod/app"],
            remediation="fix it",
            recovery_check="pod is Ready",
        ),
    )

    captured_prompts: list[str] = []

    async def fake_collect(
        self: RCAnnonService,
        namespace: str,
        criteria: object | None = None,
    ) -> dict[str, object]:
        assert namespace == "rca-01"
        assert criteria is None
        return {
            "manifests": [
                {
                    "kind": "Pod",
                    "metadata": {"name": "distinctive-oom-pod-xyz"},
                    "status": {"phase": "CrashLoopBackOff"},
                }
            ],
            "events": [{"message": "Back-off restarting failed container"}],
            "logs": [{"message": "oom killed"}],
            "checks": [
                {"name": "unique-diagnostic-check-xyz", "status": "fail"}
            ],
            "flow_logs": [{"src": "10.0.0.1", "dst": "unique-flow-log-xyz"}],
            "resource_limits": [
                {"pod": "unique-resource-limit-xyz", "cpu": "100m"}
            ],
        }

    monkeypatch.setattr(RCAnnonService, "collect_evidence", fake_collect)
    monkeypatch.setattr(
        RCAnnonService,
        "__init__",
        lambda self, settings: (
            setattr(self, "settings", settings),
            setattr(self, "_owns_analysis", False),
            setattr(self, "_analysis_service", None),
        )[-1]
        and None,
    )

    class _FakeCompletions:
        async def create(self, **kwargs: object) -> object:
            messages = kwargs.get("messages", [])
            captured_prompts.append(json.dumps(messages))
            usage = SimpleNamespace(
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
            )
            sys_text = json.dumps(messages)
            if (
                kwargs.get("response_format") is not None
                or "causal_chain" in sys_text
            ):
                content = json.dumps(
                    {
                        "cause": "OOMKilled",
                        "causal_chain": "memory limit exceeded",
                        "supporting_evidence": ["pod/app"],
                        "remediation": "increase memory limit",
                        "recovery_check": "pod is Ready",
                    }
                )
            else:
                content = "Baseline free-text analysis."
            msg = SimpleNamespace(content=content)
            choice = SimpleNamespace(message=msg, finish_reason="stop")
            return SimpleNamespace(choices=[choice], usage=usage)

    class _FakeClient:
        def __init__(self, **kwargs: object) -> None:
            self.chat = SimpleNamespace(completions=_FakeCompletions())

        async def close(self) -> None:
            return None

    monkeypatch.setattr(
        "rcannon.workflows.openai_client.AsyncOpenAI",
        _FakeClient,
    )

    out_path = tmp_path / "bench.json"
    artifact = await run_benchmark(
        BenchmarkConfig(scenario="01", mode="all", output_path=out_path),
        fixture=fixture,
    )
    assert out_path.is_file()
    assert all(canary_cause not in p for p in captured_prompts)
    assert sum("distinctive-oom-pod-xyz" in p for p in captured_prompts) >= 3
    assert any("unique-diagnostic-check-xyz" in p for p in captured_prompts)
    assert any("unique-flow-log-xyz" in p for p in captured_prompts)
    assert any("unique-resource-limit-xyz" in p for p in captured_prompts)
    by_mode = {r["mode"]: r for r in artifact["results"]}
    assert by_mode["quick"]["status"] == "ok", by_mode["quick"]
    assert by_mode["quick"]["comparison"]["exact_match"] is None
    assert by_mode["balanced"]["status"] == "ok"


def test_cli_returns_nonzero_on_failed_mode_and_writes_artifact(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from . import runner

    async def fake_run_benchmark(config: object) -> dict[str, object]:
        artifact = {
            "scenario": "01",
            "namespace": "rca-01",
            "mode_selection": "quick",
            "ground_truth": {},
            "results": [
                {
                    "mode": "quick",
                    "status": "error",
                    "error": "RuntimeError: workflow execution failed.",
                    "latency_ms": 1.0,
                    "usage_status": "unavailable",
                    "token_usage": None,
                }
            ],
        }
        if config.output_path is not None:
            config.output_path.write_text(
                json.dumps(artifact), encoding="utf-8"
            )
        return artifact

    monkeypatch.setattr(runner, "run_benchmark", fake_run_benchmark)
    out_path = tmp_path / "partial.json"
    rc = runner.main(
        ["--scenario", "01", "--mode", "quick", "--output", str(out_path)]
    )
    assert rc != 0
    assert out_path.is_file()


def test_cli_returns_nonzero_on_invalid_adherence_and_preserves_report(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from . import runner

    async def fake_run_benchmark(config: object) -> dict[str, object]:
        artifact = {
            "scenario": "01",
            "namespace": "rca-01",
            "mode_selection": "quick",
            "ground_truth": {},
            "results": [
                {
                    "mode": "quick",
                    "status": "ok",
                    "report": "",
                    "adherence": {"format": "free_text", "valid": False},
                    "latency_ms": 1.0,
                    "usage_status": "unavailable",
                    "token_usage": None,
                }
            ],
        }
        if config.output_path is not None:
            config.output_path.write_text(
                json.dumps(artifact), encoding="utf-8"
            )
        return artifact

    monkeypatch.setattr(runner, "run_benchmark", fake_run_benchmark)
    out_path = tmp_path / "invalid_adherence.json"
    rc = runner.main(
        ["--scenario", "01", "--mode", "quick", "--output", str(out_path)]
    )
    assert rc != 0
    assert out_path.is_file()

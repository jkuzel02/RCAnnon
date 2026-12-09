"""Opt-in same-snapshot benchmark runner for scenarios 01..16."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
import inspect
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Literal

from pydantic import BaseModel

from rcannon.config import Settings
from rcannon.contracts import (
    EvidenceSnapshot,
    IncidentContext,
    RCAReport,
    TimeWindow,
    Workflow,
)
from rcannon.observability import Telemetry, safe_model
from rcannon.service import RCAnnonService
from rcannon.workflows.service import AnalysisService

_SCENARIO_RE = re.compile(r"^(0[1-9]|1[0-6])$")
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCENARIOS_DIR = _REPO_ROOT / "examples" / "scenarios"
logger = logging.getLogger(__name__)


class ScenarioFixture(BaseModel):
    """Scenario metadata and ground truth loaded from rca.json."""

    scenario: str
    namespace: str
    incident: str
    time_window: TimeWindow | None = None
    ground_truth: RCAReport


@dataclass(frozen=True)
class BenchmarkConfig:
    """Configuration for a same-snapshot benchmark run."""

    scenario: str
    mode: Literal["quick", "balanced", "deep", "all"] = "all"
    output_path: Path | None = None


def load_scenario_fixture(
    scenario: str,
    scenarios_dir: Path = _SCENARIOS_DIR,
) -> ScenarioFixture:
    """Load incident context metadata and ground truth (01..16)."""
    if not _SCENARIO_RE.fullmatch(scenario):
        raise ValueError(
            f"Invalid scenario {scenario!r}; expected '01'..'16'."
        )
    rca_path = scenarios_dir / scenario / "rca.json"
    if not rca_path.is_file():
        raise FileNotFoundError(f"Scenario fixture not found: {rca_path}")
    data = json.loads(rca_path.read_text(encoding="utf-8"))
    context_data = data["context"]
    raw_incident = context_data.get("incident")
    if not isinstance(raw_incident, str) or not raw_incident.strip():
        raise ValueError(f"Invalid incident in {rca_path}")
    incident = raw_incident.strip()
    raw_window = context_data.get("time_window")
    time_window = (
        TimeWindow.model_validate(raw_window)
        if raw_window is not None
        else None
    )
    namespace = f"rca-{scenario}"
    ground_truth = RCAReport.model_validate(data["root-cause"])
    return ScenarioFixture(
        scenario=scenario,
        namespace=namespace,
        incident=incident,
        time_window=time_window,
        ground_truth=ground_truth,
    )


def _select_workflows(mode: str) -> list[Workflow]:
    if mode == "all":
        return [Workflow.QUICK, Workflow.BALANCED, Workflow.DEEP]
    return [Workflow(mode)]


def _sanitize_error(exc: Exception) -> str:
    return f"{type(exc).__name__}: workflow execution failed."


def _citation_scores(
    output: str | RCAReport, snapshot: dict[str, Any],
) -> dict[str, float | int]:
    if not isinstance(output, RCAReport) or not output.supporting_evidence:
        return {}
    records = [
        " ".join(json.dumps(record, ensure_ascii=False).casefold().split())
        for records in snapshot.values()
        for record in records
    ]
    unsupported = sum(
        not any(" ".join(citation.casefold().split()) in record
                for record in records)
        for citation in output.supporting_evidence
    )
    rate = unsupported / len(output.supporting_evidence)
    return {
        "reasoning_quality": 1 - rate,
        "unsupported_claims_count": unsupported,
        "unsupported_claims_rate": rate,
    }


def _export_evaluation(artifact: dict[str, Any], model: str | None) -> None:
    telemetry = Telemetry.from_env(service_name="rcannon-eval")
    if telemetry is None:
        return
    try:
        meter = telemetry.metrics.get_meter("rcannon.evaluation")
        score_names = (
            "diagnostic_accuracy", "reasoning_quality",
            "unsupported_claims_count", "unsupported_claims_rate",
        )
        gauges = {
            name: meter.create_gauge(f"rcannon.eval.{name}")
            for name in score_names
        }
        duration = meter.create_histogram(
            "rcannon.eval.response_time", unit="s",
        )
        tokens = meter.create_histogram("rcannon.eval.token_usage")
        for result in artifact["results"]:
            if result["status"] != "ok":
                continue
            attrs = {
                "eval.scenario": artifact["scenario"],
                "rcannon.workflow": result["mode"],
                "eval.suite": "kind",
            }
            if model is not None:
                attrs["gen_ai.request.model"] = model
            for name, value in result["scores"].items():
                gauges[name].set(value, attrs)
            duration.record(result["latency_ms"] / 1000, attrs)
            usage = result["token_usage"]
            if usage is not None:
                for kind, field in (
                    ("input", "prompt_tokens"),
                    ("output", "completion_tokens"),
                ):
                    tokens.record(
                        usage[field], {**attrs, "gen_ai.token.type": kind},
                    )
        if not telemetry.metrics.force_flush(timeout_millis=2_000):
            logger.warning("Evaluation metric export did not finish")
    except Exception:
        logger.warning("Evaluation metric export failed")
    finally:
        telemetry.close()


def _score_result(
    mode: Workflow,
    output: str | RCAReport,
    ground_truth: RCAReport,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if mode == Workflow.QUICK:
        valid = isinstance(output, str) and bool(output.strip())
        adherence = {"format": "free_text", "valid": valid}
        comparison = {
            "exact_match": None,
            "note": (
                "Baseline outputs free text; exact_match is not applicable."
            ),
        }
        return adherence, comparison

    valid = isinstance(output, RCAReport)
    adherence = {"format": "rca_report", "valid": valid}
    exact_match = (
        output.cause.strip() == ground_truth.cause.strip()
        if valid
        else False
    )
    comparison = {
        "exact_match": exact_match,
        "note": (
            "Deterministic cause string exact-match only; "
            "not semantic correctness."
        ),
    }
    return adherence, comparison


async def run_benchmark(
    config: BenchmarkConfig,
    *,
    fixture: ScenarioFixture | None = None,
    collector: Any | None = None,
    analyzer: Any | None = None,
) -> dict[str, Any]:
    """Collect one snapshot and run selected modes on one context."""
    loaded = fixture or load_scenario_fixture(config.scenario)
    workflows = _select_workflows(config.mode)

    owns_collector = collector is None
    owns_analyzer = analyzer is None
    settings = (
        Settings.from_env() if (owns_collector or owns_analyzer) else None
    )

    async def _close_service(svc: Any) -> None:
        close_fn = getattr(svc, "close", None) or getattr(svc, "aclose", None)
        if close_fn is None:
            return
        res = close_fn()
        if inspect.isawaitable(res):
            await res

    async with AsyncExitStack() as stack:
        active_collector = collector or RCAnnonService(settings)
        if owns_collector:
            stack.push_async_callback(_close_service, active_collector)
        active_analyzer = analyzer or AnalysisService(settings)
        if owns_analyzer:
            stack.push_async_callback(_close_service, active_analyzer)

        raw_snapshot = await active_collector.collect_evidence(
            loaded.namespace
        )
        snapshot = EvidenceSnapshot.model_validate(raw_snapshot)
        validated_context = IncidentContext(
            incident=loaded.incident,
            time_window=loaded.time_window,
            **snapshot.model_dump(),
        )

        results: list[dict[str, Any]] = []
        snapshot_payload = snapshot.model_dump()
        for wf in workflows:
            started = time.perf_counter()
            try:
                metrics = await active_analyzer.analyze_with_metrics(
                    validated_context,
                    workflow=wf,
                )
                adherence, comparison = _score_result(
                    wf, metrics.output, loaded.ground_truth
                )
                scores = _citation_scores(metrics.output, snapshot_payload)
                if comparison["exact_match"] is not None:
                    scores["diagnostic_accuracy"] = int(
                        comparison["exact_match"],
                    )
                report_payload: Any = (
                    metrics.output.model_dump(mode="json")
                    if isinstance(metrics.output, RCAReport)
                    else metrics.output
                )
                results.append(
                    {
                        "mode": wf.value,
                        "status": "ok",
                        "report": report_payload,
                        "adherence": adherence,
                        "latency_ms": metrics.latency_ms,
                        "usage_status": metrics.usage_status,
                        "token_usage": (
                            asdict(metrics.token_usage)
                            if metrics.token_usage is not None
                            else None
                        ),
                        "comparison": comparison,
                        "scores": scores,
                        "human_review": {
                            "root_cause_accuracy": None,
                            "evidence_correctness": None,
                            "notes": "",
                        },
                    }
                )
            except Exception as exc:
                elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
                results.append(
                    {
                        "mode": wf.value,
                        "status": "error",
                        "error": _sanitize_error(exc),
                        "latency_ms": elapsed_ms,
                        "usage_status": "unavailable",
                        "token_usage": None,
                    }
                )

    artifact: dict[str, Any] = {
        "scenario": loaded.scenario,
        "namespace": loaded.namespace,
        "mode_selection": config.mode,
        "ground_truth": loaded.ground_truth.model_dump(mode="json"),
        "results": results,
    }
    if config.output_path is not None:
        config.output_path.parent.mkdir(parents=True, exist_ok=True)
        config.output_path.write_text(
            json.dumps(artifact, indent=2) + "\n",
            encoding="utf-8",
        )
    if settings is not None:
        await asyncio.to_thread(_export_evaluation, artifact, safe_model(
            settings.openai_model, settings.openai_api_key,
            settings.rcannon_api_token,
        ))
    return artifact


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for the opt-in scenario benchmark."""
    parser = argparse.ArgumentParser(
        description="Run same-snapshot RCA benchmark for one scenario."
    )
    parser.add_argument(
        "--scenario",
        required=True,
        help="Scenario number '01'..'16'.",
    )
    parser.add_argument(
        "--mode",
        choices=["quick", "balanced", "deep", "all"],
        default="all",
        help="Workflow mode or 'all' (default: all).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional JSON output path (prints to stdout if omitted).",
    )
    args = parser.parse_args(argv)
    artifact = asyncio.run(
        run_benchmark(
            BenchmarkConfig(
                scenario=args.scenario,
                mode=args.mode,
                output_path=args.output,
            )
        )
    )
    if args.output is None:
        print(json.dumps(artifact, indent=2))
    failed = any(
        r.get("status") != "ok"
        or not bool((r.get("adherence") or {}).get("valid"))
        for r in artifact["results"]
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

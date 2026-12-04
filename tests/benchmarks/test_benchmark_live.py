"""Opt-in live benchmark pytest entry (skipped unless env var set)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from .runner import BenchmarkConfig, run_benchmark

_SCENARIO = os.environ.get("RCANNON_BENCHMARK_SCENARIO")


@pytest.mark.anyio
@pytest.mark.skipif(
    not _SCENARIO,
    reason="Set RCANNON_BENCHMARK_SCENARIO=01..16 to run live benchmark.",
)
async def test_live_scenario_benchmark() -> None:
    mode = os.environ.get("RCANNON_BENCHMARK_MODE", "all")
    output = os.environ.get("RCANNON_BENCHMARK_OUTPUT")
    artifact = await run_benchmark(
        BenchmarkConfig(
            scenario=str(_SCENARIO),
            mode=mode,  # type: ignore[arg-type]
            output_path=Path(output) if output else None,
        )
    )
    if not output:
        print(json.dumps(artifact, indent=2))
    assert artifact["scenario"] == _SCENARIO
    assert len(artifact["results"]) >= 1
    assert all(
        r.get("status") == "ok"
        and bool((r.get("adherence") or {}).get("valid"))
        for r in artifact["results"]
    )

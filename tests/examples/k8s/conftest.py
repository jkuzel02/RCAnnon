from collections.abc import Iterator
from pathlib import Path
import subprocess
from uuid import uuid4

from pytest import CaptureFixture, fixture


@fixture
def kind_kubeconfig(
    tmp_path: Path,
    capfd: CaptureFixture[str],
) -> Iterator[Path]:
    """Yield the kubeconfig for a temporary Kind cluster."""
    config = (
        Path(__file__).resolve().parents[3]
        / "examples/k8s/kind/local.yaml"
    )
    kubeconfig = tmp_path / "kubeconfig"
    cluster_args = [
        "--name", f"rcannon-test-{uuid4().hex[:8]}",
        "--kubeconfig", kubeconfig,
    ]

    try:
        with capfd.disabled():
            subprocess.run(
                [
                    "kind", "create", "cluster",
                    *cluster_args, "--config", config,
                    "--wait", "90s",
                ],
                check=True,
                timeout=180,
            )
        yield kubeconfig

    finally:
        with capfd.disabled():
            subprocess.run(
                ["kind", "delete", "cluster", *cluster_args],
                check=True,
                timeout=60,
            )

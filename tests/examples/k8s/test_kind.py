from pathlib import Path
import subprocess

from pytest import CaptureFixture


def test_kind_cluster_starts(
    kind_kubeconfig: Path,
    capfd: CaptureFixture[str],
) -> None:
    """Check that kubectl can reach a Ready node."""
    with capfd.disabled():
        subprocess.run(
            [
                "kubectl", "--kubeconfig", kind_kubeconfig,
                "wait", "--for=condition=Ready", "nodes", "--all",
                "--timeout=30s",
            ],
            check=True,
            timeout=45,
        )

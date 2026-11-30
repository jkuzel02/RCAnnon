from pathlib import Path
import subprocess
from uuid import uuid4

from pytest import CaptureFixture


def test_scenarios_apply_and_clean_up(
    tmp_path: Path,
    capfd: CaptureFixture[str],
) -> None:
    """Apply each scenario and verify namespace cleanup."""
    examples = Path(__file__).resolve().parents[3] / "examples"
    kind_config = examples / "k8s/kind/local.yaml"
    kubeconfig = tmp_path / "kubeconfig"
    cluster = f"rcannon-scenarios-{uuid4().hex[:8]}"
    cluster_args = ["--name", cluster, "--kubeconfig", str(kubeconfig)]
    kubectl = ["kubectl", "--kubeconfig", str(kubeconfig)]

    with capfd.disabled():
        try:
            subprocess.run(
                [
                    "kind", "create", "cluster",
                    *cluster_args, "--config", kind_config, "--wait", "60s",
                ],
                check=True,
                timeout=180,
            )

            namespace_args = []
            for number in range(1, 17):
                manifests = (
                    examples / "scenarios" / f"{number:02d}" / "manifest"
                )

                namespaces = list(manifests.glob("*-namespace.yaml"))
                assert len(namespaces) == 1, (
                    f"Expected one namespace manifest in {manifests}"
                )

                namespace = namespaces[0]

                # Apply the namespace before its resources.
                subprocess.run(
                    [*kubectl, "apply", "-f", namespace],
                    check=True,
                    timeout=60,
                )

                subprocess.run(
                    [*kubectl, "apply", "-f", manifests],
                    check=True,
                    timeout=60,
                )

                subprocess.run(
                    [*kubectl, "delete", "-f", namespace, "--wait=false"],
                    check=True,
                    timeout=60,
                )
                namespace_args.extend(["-f", namespace])

            # Let deletions overlap, then wait for all namespaces
            # to be gone.
            subprocess.run(
                [
                    *kubectl, "wait",
                    "--for=delete", *namespace_args,
                    "--timeout=90s",
                ],
                check=True,
                timeout=105,
            )

        finally:
            subprocess.run(
                ["kind", "delete", "cluster", *cluster_args],
                check=True,
                timeout=60,
            )

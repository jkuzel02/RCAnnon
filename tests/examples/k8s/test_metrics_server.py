from pathlib import Path
import subprocess
from time import monotonic, sleep

from pytest import CaptureFixture, fail


def test_metrics_server_reports_node_usage(
    kind_kubeconfig: Path,
    capfd: CaptureFixture[str],
) -> None:
    overlay = (
        Path(__file__).resolve().parents[3]
        / "examples/k8s/metrics-server"
    )
    kubectl = ["kubectl", "--kubeconfig", kind_kubeconfig]

    with capfd.disabled():
        subprocess.run(
            [*kubectl, "apply", "-k", overlay],
            check=True,
            timeout=90,
        )
        subprocess.run(
            [
                *kubectl, "-n", "kube-system", "rollout", "status",
                "deployment/metrics-server", "--timeout=120s",
            ],
            check=True,
            timeout=135,
        )

        # The first metrics sample can arrive after the rollout
        # completes.
        deadline = monotonic() + 60

        while True:
            result = subprocess.run(
                [
                    *kubectl, "top", "nodes",
                    "--no-headers",
                    "--request-timeout=5s",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            usage = result.stdout.strip()

            if result.returncode == 0 and usage and "<unknown>" not in usage:
                print(usage)
                return

            if monotonic() >= deadline:
                detail = result.stderr.strip() or usage or "empty output"
                fail(
                    "metrics-server did not report node CPU and memory usage: "
                    f"{detail}"
                )

            sleep(2)

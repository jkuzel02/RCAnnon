from pathlib import Path
import subprocess

from pytest import CaptureFixture


def test_collector_rbac_is_read_only(
    kind_kubeconfig: Path,
    capfd: CaptureFixture[str],
) -> None:
    """Test whether the RCAnnon collector SA is RO"""
    manifest = (
        Path(__file__).resolve().parents[3]
        / "examples/k8s/rbac/manifest.yaml"
    )
    kubectl = ["kubectl", "--kubeconfig", kind_kubeconfig]
    collector = "system:serviceaccount:rcannon-system:rcannon-collector"

    with capfd.disabled():
        for namespace in ("rcannon-system", "demo"):
            subprocess.run(
                [*kubectl, "create", "namespace", namespace],
                check=True,
                timeout=30,
            )
        subprocess.run(
            [*kubectl, "apply", "-f", manifest],
            check=True,
            timeout=60,
        )
        subprocess.run(
            [
                *kubectl, "-n", "rcannon-system",
                "get", "serviceaccount", "rcannon-collector",
            ],
            check=True,
            timeout=30,
        )

    # Check the permissions Kubernetes grants to the collector.
    checks = (
        ("yes", "list", "pods", "-n", "demo"),
        ("yes", "get", "pods", "--subresource=log", "-n", "demo"),
        ("yes", "list", "storageclasses"),
        ("no", "list", "pods", "-n", "default"),
        ("no", "get", "secrets", "-n", "demo"),
        ("no", "create", "pods", "--subresource=exec", "-n", "demo"),
        ("no", "create", "pods", "-n", "demo"),
        ("no", "delete", "storageclasses"),
    )

    for expected, *permission in checks:
        result = subprocess.run(
            [*kubectl, "--as", collector, "auth", "can-i", *permission],
            capture_output=True,
            text=True,
            timeout=30,
        )

        expected_status = 0 if expected == "yes" else 1

        assert (
            result.returncode,
            result.stdout.strip(),
        ) == (expected_status, expected), (
            f"Expected {' '.join(permission)} to return {expected}. "
            f"Got exit status {result.returncode}: "
            f"{result.stdout}{result.stderr}"
        )
